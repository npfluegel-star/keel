# Binary-question decomposition as a diagnostic layer

*Applying BINEVAL ("Ask, Don't Judge", Cho et al., ICML 2026 CoLLAs workshop) to Keel/Quorum.*

Keel's crown is an **execution-grounded verdict**: a check's result is an exit code, not an opinion. That is
the strongest, cheapest signal we have, and it stays the gate. But a grounded pass/fail is *opaque about why*
a candidate is weak. When a solution is REFUTED or lands in ESCALATE, a human still has to go read code to find
out whether the problem is a correctness bug, an unhandled edge case, or just sloppy style.

BINEVAL's insight fixes exactly that gap: **ask many small checkable questions instead of one holistic
judgment.** Each atomic yes/no question isolates one verifiable property, so the aggregate score is not a
black box — a low `edge_cases` score *points at the failing criterion*, and each failed question carries its
own explanation. On SummEval this decomposition delivered its largest gain on *consistency* (0.655 Spearman,
+0.195 over UniEval), precisely the "decompose factual verification into targeted sub-checks" regime that maps
onto code correctness.

This integration adds that layer to Quorum **without touching the gate**.

## How binary decomposition ADDS to (not replaces) execution proof

The two signals are deliberately different kinds of evidence and are kept separate:

| | Grounded verdict (Keel's crown) | Binary scores (BINEVAL layer) |
|---|---|---|
| Evidence | exit codes from real execution | LLM yes/no per atomic question |
| Output | `CERTIFIED` / `ESCALATE` / `REFUTED` | `{dimension: score}` + failed-question explanations |
| Authority | **decides** the gate | **annotates** the decision, never overrides it |
| Cost | cheap (runs checks) | 1 + N_questions LLM calls |
| Strength | proof/sampling over real behavior | interpretable, multi-dimensional diagnosis |

Concretely, in `quorum/verdict.py`:

```python
v = decide(candidates, consensus, goldens, unresolved, rescore, jres)  # grounded status — unchanged
v = _attach_binary_eval(v, task, candidates, binary_eval_llm)          # additive annotation
```

`decide()` stays pure and its output (`status`, `winner`, `basis`, `reason`) is untouched. `_attach_binary_eval`
only *sets two new optional fields* on the returned `Verdict`:

```python
@dataclass
class Verdict:
    status: str
    winner: str | None
    basis: dict
    questions: list                     # unresolved (ESCALATE) — for humans
    reason: str
    binary_scores: dict | None = None   # NEW: {dimensions:{...}, overall, counts}
    diagnostic: list | None = None      # NEW: individual failed questions + explanations
```

Both default to `None`, so **every existing caller and test is unaffected** (verified: the pre-existing suite
still reports the same 7 collected tests passing). The layer runs only when a caller passes `binary_eval_llm=`.

### Staying grounded even inside the LLM layer

BINEVAL answers its questions by an LLM *reading* the output. Keel's discipline demands more, so
`binary_eval.evaluate_questions(..., ground=True)` (the default) first **runs the candidate**
(`execution_evidence`: imports every module, runs the test suite if present via `keel.exec.run`) and feeds the
observed behavior into every question's prompt. The evaluator therefore answers from *what the code actually
did*, not just from what it looks like — an import error or a failing test becomes hard evidence a "yes"
cannot ignore. Each verdict is flagged `grounded: true/false` so a reader knows which answers were backed by
execution.

## The four stages (`quorum/binary_eval.py`)

1. `meta_prompt_generator()` → the task-agnostic meta-prompt. Two steps, straight from the paper: **summarize**
   the task into explicit requirements, then **decompose** each into atomic yes/no questions grouped by
   dimension (`correctness`, `edge_cases`, `style`, `clarity`). Static by design — only the task changes.
2. `decompose(task, llm)` → `{dimension: [question, ...]}` (and `decompose_task` for the flat list).
3. `evaluate_questions(code_dir, questions, llm)` → `{question: {answer, explanation, confidence, grounded}}`,
   each answered independently against the candidate.
4. `aggregate_scores(evals, dimensions)` → per-dimension `#yes/#total`, overall `mean(dimension scores)`, both
   in `[0,1]`. `diagnostics(evals)` returns the failed questions, most-confident-failure first.

`evaluate(task, code_dir, llm)` runs all four in one shot and returns `{binary_scores, diagnostic, questions}`.

## Self-update loop (`quorum/prompt_optimize.py`)

The paper's Algorithm 1 aligns a weak **target** evaluator to a strong **source** evaluator using their
per-question disagreements — two models. We run the cheaper single-model **self-update** variant (paper §3.4):
for a handful of synthetic cases whose yes/no answer is **known**, grade the evaluator, treat every mismatch
as a failure, extract generalized *lessons*, deduplicate them (cheap token-overlap dedup — no extra call, and
it fends off the "prompt bloat" failure the paper documents), and append them to the meta-prompt.

```python
improved_prompt = self_update_loop(task, n_iterations=2, llm=None, max_calls=20)
```

Hard rails, enforced by a `_Budget` wrapper that counts every call and stops the loop before it can overspend:
**≤ 2 iterations, ≤ 10 examples/iteration, ≤ 20 LLM calls total.** This is not only the cheap setting but the
*correct* one — the paper finds most gains land in the first one or two iterations and later ones tend to
degrade the prompt.

## Cost model

`binary_eval` trades efficiency for diagnostic value (as the paper's §"Computational Cost" notes). Per
candidate evaluated:

```
calls = 1 (decompose)  +  N_questions (one per binary question)
```

With the default four dimensions and ~2–3 questions each, **N ≈ 8–12**, so **≈ 9–13 LLM calls per candidate**.
The integration evaluates **only the winning candidate**, so it adds ~1 decompose + ~10 evals ≈ **~11 calls**
on top of the pillars' existing spend. `execution_evidence` adds local subprocess runs (no LLM) — one import
per module plus one `pytest` run.

Budget ceilings, matched to the brief's "~20 calls per test run":

| Operation | LLM calls |
|---|---|
| Decompose one task | 1 |
| Evaluate one candidate (N≈10 questions) | ~10 |
| **Binary eval on the winner (full)** | **~11** |
| Self-update run (hard cap) | ≤ 20 |

All tests in `tests/test_binary_eval.py` inject a deterministic `FakeLLM`, so the **test run costs 0 real
`claude` calls**.

## When to use binary scores vs. the grounded verdict

- **Cheap, early-stage triage → binary scores.** During iteration, before you've paid for N independent
  solvers + judges, decompose the task and score a single draft. ~11 calls buys a multi-dimensional readout of
  *where* the draft is weak. Use it to steer the next edit, not to certify.
- **Expensive, final gate → grounded verdict.** Certification stays with execution: independent agreement +
  human-confirmed goldens + surviving the adversarial judge. Binary scores never flip a REFUTED to CERTIFIED;
  a pretty scorecard on defective code is exactly the false comfort Keel exists to prevent.
- **Both, at the gate → grounded decides, binary explains.** On ESCALATE/REFUTED, the attached `diagnostic`
  tells the human which criteria failed and why, turning "go read the code" into "look at the empty-input
  handling."

Failure modes to respect (from the paper): decomposition works best on **concrete** criteria (correctness,
edge cases) and is weaker on **holistic** ones (relevance/"clarity"); over-decomposition can make the
evaluator *stricter than a human*. So the scores are a **diagnostic compass, not a gate** — which is exactly
the role this integration gives them.

## Worked example: Keel's `ledger.py` research task

Keel's own composition test (`docs/pillar-composition-test.md`) uses this ticket:

> A CLI `ledger.py`: read signed transaction amounts from stdin (one per non-blank line, integer or decimal),
> compute the running balance from 0, print JSON `{final_balance, overdrawn}`, exit 0.

It is deliberately **under-specified** — it never says whether `overdrawn` means *ever dipped below zero* or
*final balance is negative*, whether hitting exactly 0 counts, whether `1e3` is a valid amount, or what to do
with a non-number. The pillars run on that ambiguity and (correctly) returned **ESCALATE**: the four solvers
diverged on `overdrawn` semantics and no human golden was available to break the tie.

That grounded verdict is right but terse. The BINEVAL layer, run on the winning candidate, turns it into a
diagnosis. Illustrative decomposition + scores:

```
binary_scores = {
  "dimensions": {
    "correctness": 1.00,   # 3/3 — running balance from 0, JSON shape, exit 0  (all execution-grounded)
    "edge_cases":  0.50,   # 2/4 — blank-line skip ✓, decimals ✓; non-number ✗, '1e3' ✗
    "style":       1.00,   # 2/2
    "clarity":     1.00,   # 1/1
  },
  "overall": 0.875,
}

diagnostic = [
  {"question": "Does it reject or define behavior for a non-numeric line?",
   "explanation": "Feeding 'abc' raises ValueError and exits non-zero; the spec is silent, so behavior is undefined.",
   "confidence": 0.9, "grounded": true},
  {"question": "Is '1e3' accepted as a valid decimal amount?",
   "explanation": "float('1e3') parses, but the solver's regex rejects it — inconsistent with 'decimal'.",
   "confidence": 0.8, "grounded": true},
]
```

**What the diagnostic adds over the bare `ESCALATE`:** the grounded verdict says *"solvers disagree, a human
must decide."* The binary layer says *what to put in front of that human* — correctness is solid (1.00,
execution-backed), and the live ambiguity is concentrated in `edge_cases`: non-numeric input and scientific
notation. Two questions, both grounded in an actual run, that a reviewer can resolve in seconds — instead of
re-reading four candidate implementations to reconstruct where they diverged. Same gate; far shorter path from
verdict to fix.

## Implementation Report

**What actually works (test output).** All four public stages and the self-update loop are implemented and
covered by `tests/test_binary_eval.py`, which injects a deterministic `FakeLLM` (zero real `claude` calls):

```
tests/test_binary_eval.py::test_meta_prompt_is_binary_decomposition_design   PASSED
tests/test_binary_eval.py::test_decompose_returns_questions_and_dimensions    PASSED
tests/test_binary_eval.py::test_evaluate_and_aggregate_scores                 PASSED
tests/test_binary_eval.py::test_aggregate_is_pure_and_handles_unassigned      PASSED
tests/test_binary_eval.py::test_self_update_appends_lessons_within_budget      PASSED
tests/test_binary_eval.py::test_self_update_respects_hard_budget_cap           PASSED
tests/test_binary_eval.py::test_verdict_carries_binary_scores_non_breaking     PASSED
7 passed in ~3s
```

The **full suite is green with no regressions: `14 passed`** (the 7 pre-existing deterministic tests + the 7
new ones). The `Verdict` dataclass carries `binary_scores`/`diagnostic` as optional fields defaulting to
`None`; `run()`/`_compose()` gained an optional `binary_eval_llm=` that is a no-op unless supplied, so every
key-free caller is unchanged. Decomposition, per-question evaluation (with real execution evidence folded in),
`#yes/#total` aggregation, the failed-question diagnostic, and the budget-capped self-update loop all work end
to end.

**What's still a stub or rough approximation of the paper's ideal.** (1) *Self-update ground truth.* We grade
against a small hand-built `SYNTHETIC_CASES` corpus of `{question, code, expected}` triples rather than the
paper's human-annotated benchmarks or a stronger source model — it demonstrates the mechanism, not
SummEval-scale gains. (2) *Note-taker is folded into the same model* to save a call, where the paper uses a
separate `Lnote`. (3) *Semantic dedup is token-overlap*, not an LLM `merge()` — good enough to prevent bloat,
cruder than §3.3. (4) *No cross-model update* (Opus→target), per the brief. (5) The worked-example numbers in
this doc are illustrative of the *shape* of the output; producing them for real is one `evaluate()` call away
but costs live `claude` invocations. (6) Calibration/affine rescaling `[0,1]→[a,b]` from the paper is not
wired in — scores are reported in `[0,1]`.

**Estimated cost on a real task.** Binary eval on the winning candidate of the `ledger.py` task:
`1 decompose + ~10 question evals ≈ 11 `claude -p` calls`, plus local subprocess runs for execution grounding
(no LLM). A self-update run is hard-capped at **≤ 20 calls**. For reference, the surrounding pillar run for
that task was 4 solvers + 3 judges = 7 calls, so the diagnostic layer roughly doubles per-verdict LLM spend —
which is why it's positioned as *opt-in triage / annotation*, not an always-on gate cost.

**Suggested next iteration.** (a) Add a `calibrate()` that fits the affine `[0,1]→[1,5]` mapping and, more
usefully, learns per-dimension question **weights** from a few human-confirmed goldens (Quorum already has a
signed golden oracle in `elicit.py` — feed those in as the ground truth the self-update loop currently fakes).
(b) Promote a *sustained, high-confidence, execution-grounded* `edge_cases` failure into an **auto-proposed
`elicit.Question`**, so a binary "no" that keeps recurring becomes a concrete divergence the human is asked to
turn into a golden — closing the loop from diagnosis back into the gate. (c) Batch the N question-evals into a
single structured call to cut per-verdict cost from ~11 toward ~2.
