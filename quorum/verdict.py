"""S4 — compose the three pillars into a justified verdict.

The verdict is never a bare pass/fail; it carries its CONFIDENCE BASIS (how many independent derivations
agreed, which human-confirmed examples it matches, which adversarial probes it survived). Three outcomes:

  REFUTED   — the judge found a shared defect, or the best candidate violates a confirmed golden.
  ESCALATE  — divergences remain that only a human can resolve (a precise question, not a guess).
  CERTIFIED — independent derivations agree ∧ match confirmed intent ∧ survive the adversarial judge.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from quorum import differential, elicit, judge


@dataclass
class Verdict:
    status: str
    winner: str | None
    basis: dict = field(default_factory=dict)
    questions: list = field(default_factory=list)     # unresolved (ESCALATE)
    reason: str = ""
    binary_scores: dict | None = None                 # BINEVAL diagnostic layer: {dimension: score, overall}
    diagnostic: list | None = None                    # individual failed binary questions + explanations


def decide(candidates, consensus, goldens, unresolved, rescore, judge_result,
           agreement_floor: float = 0.6) -> Verdict:
    """Pure composition — takes the outputs of the three pillars and returns a justified verdict."""
    n = len(candidates)
    aligned = [c for c in candidates if rescore.get(c.id, {}).get("aligned", True)]
    ranked = sorted(aligned, key=lambda c: consensus.agreement.get(c.id, 0), reverse=True)
    winner = ranked[0] if ranked else None
    basis = {
        "solvers": n,
        "top_agreement": round(max(consensus.agreement.values()), 2) if consensus.agreement else 0,
        "scenarios": len(consensus.results),
        "consensus_fraction": round(len(consensus.agreed) / max(1, len(consensus.results)), 2),
        "goldens_confirmed": len(goldens),
        "judge": judge_result.verdict if judge_result else "not-run",
        "judge_teeth": judge_result.toothy if judge_result else 0,
    }
    if judge_result and judge_result.refuted:
        return Verdict("REFUTED", None, basis, [], f"adversarial judge found a shared defect: {judge_result.detail}")
    if not winner:
        return Verdict("REFUTED", None, basis, [], "no candidate satisfies the human-confirmed examples")
    if unresolved:
        return Verdict("ESCALATE", winner.id, basis, list(unresolved),
                       f"{len(unresolved)} divergence(s) need a human decision before certifying")
    if basis["top_agreement"] < agreement_floor:
        return Verdict("ESCALATE", winner.id, basis, [],
                       f"agreement too weak ({basis['top_agreement']}) — independent derivations don't converge")
    return Verdict("CERTIFIED", winner.id, basis, [],
                   f"{n} independent derivations agree, match {len(goldens)} confirmed example(s), and "
                   f"survived the judge ({basis['judge']})")


def verify(project_dir: str, acceptance, llm=None, n_refuters: int = 0):
    """The PRIMARY top-level verification entry — the grounded/key-free path.

    Routes the declared acceptance checks + baseline guard through Keel's execution-grounded verifier, now
    demoted to the LEAF (`quorum.leaf.grounded_leaf`). Returns a `keel.verifier.Verdict` (carries
    `.passed`, `.reason`, `.evidence`). `keel.gate.run_gate` composes Quorum's adversarial pillars around
    this call, so the whole gate routes THROUGH Quorum while the grounded proof stays exactly Keel's crown.
    """
    from quorum import leaf
    return leaf.grounded_leaf(project_dir, acceptance, llm=llm, n_refuters=n_refuters)


def run(task: dict, scenarios: list = None, candidates: list = None, answer_fn=None, n_judges: int = 0,
        claude: str = "claude", timeout: int = 60, *, n_solvers: int = None, judges: int = None,
        models: list = None, binary_eval_llm=None):
    """Orchestrate pillars 1→3. Two calling conventions:

    - Legacy (scoreboard): `run(task, scenarios, candidates, answer_fn=..., n_judges=...)` over
      already-derived candidates. Returns the 3-tuple `(Verdict, consensus, goldens)`.
    - Autonomous (Goal-2 one-liner): `run(task, n_solvers=3, judges=1)` derives the N independent solvers
      (S1 rederive) and divergence-hunting scenarios itself, then returns a single justified `Verdict`.
      This path spawns real `claude -p` solvers — it is never reached by the scoreboard tests, which
      always inject candidates + scenarios and take the legacy tuple form.
    """
    if candidates is None and (n_solvers is not None or judges is not None):
        from quorum import explore, rederive
        candidates = [c for c in rederive.rederive(task, n=n_solvers or 3, models=models, claude=claude)
                      if c.solved]
        if scenarios is None:
            scenarios = explore.llm_propose(task, [c.dir for c in candidates], claude=claude)
        v, _con, _goldens = _compose(task, scenarios, candidates, answer_fn, judges or 0, claude, timeout,
                                     binary_eval_llm=binary_eval_llm)
        return v
    return _compose(task, scenarios or [], candidates or [], answer_fn, n_judges, claude, timeout,
                    binary_eval_llm=binary_eval_llm)


def _attach_binary_eval(v: Verdict, task: dict, candidates: list, binary_eval_llm) -> Verdict:
    """BINEVAL diagnostic layer — additive, never overriding. After the pillars have spoken, decompose the
    task into atomic yes/no questions and answer each against the WINNING candidate (grounded by execution).
    Attaches per-dimension scores + failed-question diagnostics to the verdict. The grounded status
    (CERTIFIED/ESCALATE/REFUTED) is left exactly as the pillars decided it — this only annotates it.
    A no-op unless a `binary_eval_llm` is supplied, so existing key-free callers are unaffected."""
    if binary_eval_llm is None or not v.winner:
        return v
    cand = next((c for c in candidates if c.id == v.winner), None)
    if cand is None or not getattr(cand, "dir", None):
        return v
    from quorum import binary_eval as _be
    res = _be.evaluate(task, cand.dir, llm=binary_eval_llm)
    v.binary_scores = res["binary_scores"]
    v.diagnostic = res["diagnostic"]
    return v


def _compose(task: dict, scenarios: list, candidates: list, answer_fn, n_judges: int,
             claude: str, timeout: int, binary_eval_llm=None) -> tuple:
    """Shared pillar 1→3 composition. Returns (Verdict, consensus, goldens)."""
    results = differential.cross_execute(candidates, scenarios, timeout)
    consensus = differential.analyze(candidates, results)

    questions = elicit.questions_from_divergences(consensus)
    if answer_fn and questions:
        answers = answer_fn(questions)                       # {scenario: chosen_label}
        goldens = [elicit.golden_from_answer(q, answers[q.scenario]) for q in questions if q.scenario in answers]
        unresolved = [q.scenario for q in questions if q.scenario not in answers]
    else:
        goldens, unresolved = elicit.autonomous_goldens(consensus)   # consensus-as-golden + flag the rest

    rescore = elicit.rescore(candidates, goldens, timeout) if goldens else {}

    jres = None
    if n_judges and consensus.ranked_candidates:
        winner_id = consensus.ranked_candidates[0][0]
        winner = next(c for c in candidates if c.id == winner_id)
        jres = judge.judge_consensus(winner.dir, judge.llm_judges(task, winner.dir, n_judges, claude))

    v = decide(candidates, consensus, goldens, unresolved, rescore, jres)
    v = _attach_binary_eval(v, task, candidates, binary_eval_llm)
    return v, consensus, goldens
