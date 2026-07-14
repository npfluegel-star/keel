"""The full gate — grounded checks, then adversarial refutation, key-free.

`keel verify` must stay LLM-free (it runs inside a Stop hook, no API key). So the adversarial layer is
wired by *artifact*, not by calling a model: the gate refuses to certify until an independent refuter
has written counterexample tests to `.keel/refutations/`, and it certifies only if every one of them
runs green. The refuter itself (agents/keel-refuter.md) runs in-session on the subscription and produces
those files — so the whole thing, refutation included, needs no key.

Four outcomes:
  grounded_fail   — a baseline/acceptance check failed → keep working
  need_refutation — grounded checks pass but no refutation attempted → spawn the refuter, then re-verify
  refuted         — a refuter's counterexample test actually failed → real defect, fix it
  certified       — grounded checks pass AND every refutation survived → OK to stop
"""

from __future__ import annotations

import glob
import json
import os
import sys
from dataclasses import dataclass, field

from keel import exec as _exec
from keel import mutation
from keel.spec import KEEL_DIR
from keel.verifier import Evidence, verify  # `verify` re-exported for back-compat (now the leaf; see below)

REFUTATIONS_DIR = os.path.join(KEEL_DIR, "refutations")
STANDARD_FILE = os.path.join(KEEL_DIR, "standard.json")


def load_active_contract(project_dir: str, contract_id: str = None):
    """Return (acceptance, source) where source is 'signed' | 'unsigned' | None.

    A frozen (signed) contract in the external trust store is authoritative — the repo's own spec.json is
    ignored. Tampering/deletion of a frozen contract raises integrity.ContractError (a hard FAIL)."""
    from keel import integrity
    from keel.spec import load_spec, spec_path
    frozen = integrity.load_verified(project_dir, contract_id)   # raises ContractError on tamper/untrusted key
    if frozen is not None:
        return frozen, "signed"
    if os.path.exists(spec_path(project_dir)):
        return load_spec(project_dir), "unsigned"
    return None, None


@dataclass
class GateResult:
    status: str
    reason: str
    evidence: list = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == "certified"


def refutation_files(project_dir: str) -> list:
    return sorted(glob.glob(os.path.join(project_dir, REFUTATIONS_DIR, "*.py")))


_STALE_SKIP_DIRS = {".git", "__pycache__", ".keel", ".venv", "venv", "env",
                    "node_modules", ".mypy_cache", ".pytest_cache", ".tox"}


def _source_changed_after(project_dir: str, art_mtime: float) -> bool:
    """Is ANY .py source anywhere under project_dir newer than art_mtime? RECURSIVE on purpose —
    mutation.source_files() is top-level-only (correct for what it MUTATES), but staleness must see
    nested packages too: a stale verdict that misses a nested edit would certify code the Standard never
    judged (the dangerous direction). Over-invalidating is safe — it just forces a re-judge. Skips
    VCS/cache/venv and the .keel/ artifact dir; a stat error on a vanishing file is ignored, not fatal."""
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = [d for d in dirs if d not in _STALE_SKIP_DIRS]
        for name in files:
            if name.endswith(".py"):
                try:
                    if os.path.getmtime(os.path.join(root, name)) > art_mtime:
                        return True
                except OSError:
                    continue
    return False


def read_standard(project_dir: str):
    """Read `.keel/standard.json` — the Standard verdict an in-session subagent wrote after running
    `/Users/nick/ambient/bin/standard` and judging the current work against it.

    Returns the parsed dict, or None if the artifact is MISSING or STALE. Stale = any source file is
    newer than the artifact, i.e. the code changed after the Standard was judged, so the verdict no
    longer describes the current work. This mirrors Keel's by-artifact discipline: the gate stays
    LLM/MCP-free — it only READS the file, it never runs or judges the Standard itself (a Stop hook has
    no key). The JUDGING is the subagent's job; the gate just ENFORCES its verdict."""
    path = os.path.join(project_dir, STANDARD_FILE)
    if not os.path.isfile(path):
        return None
    art_mtime = os.path.getmtime(path)
    if _source_changed_after(project_dir, art_mtime):
        return None  # code (top-level OR nested) changed since the Standard was judged → stale
    try:
        with open(path) as f:
            return json.load(f)
    except (ValueError, OSError):
        return None  # unreadable/corrupt → treat as unjudged


def _standard_gate(project_dir: str, acceptance, ev: list):
    """Nick's Standard (taste + ambition), BY ARTIFACT — a bar ALONGSIDE tests/baseline/refutation, NOT a
    replacement. Opt-in via `acceptance.standard`. Returns a blocking GateResult (need_standard /
    below_standard) or None if the work clears the Standard (or the field is unset). LLM-FREE: only READS
    the verdict an in-session `keel-standard` subagent wrote — it never calls the Standard or an LLM."""
    if not getattr(acceptance, "standard", None):
        return None
    sres = read_standard(project_dir)
    if sres is None:
        return GateResult(
            "need_standard",
            "grounded checks pass, but Nick's Standard has not been judged (the "
            f"{STANDARD_FILE} artifact is missing or stale). Call Nick's Standard: spawn the "
            "`keel-standard` subagent — it runs `/Users/nick/ambient/bin/standard`, judges THIS work "
            f"against the FLOOR (redline) + CEILING, and writes {STANDARD_FILE} — then run "
            "`keel verify` again.",
            ev,
        )
    if not sres.get("pass", False):
        reasons = [f"redline: {r}" for r in sres.get("redline_hits", [])]
        reasons += [f"go bigger: {g}" for g in sres.get("ceiling_gaps", [])]
        if sres.get("why"):
            reasons.append(sres["why"])
        ev.append(Evidence("standard", "nick", False, "\n".join(str(r) for r in reasons)))
        return GateResult(
            "below_standard",
            "below Nick's Standard — " + (sres.get("why") or "a redline pattern matched; raise the bar, "
            "don't ship the safe/small version"),
            ev,
        )
    ev.append(Evidence("standard", "nick", True, sres.get("why", "clears Nick's Standard")))
    return None


def run_gate(project_dir: str, acceptance, min_refutations: int = 1) -> GateResult:
    from keel import property as _property

    # Phase 1 — grounded (baseline-guard + acceptance checks), run `repeats` times so flaky "done" fails.
    # Routed through Quorum's top-level entry: `quorum.verdict.verify` composes the pillars around Keel's
    # grounded verifier, which is now the LEAF (`quorum.leaf.grounded_leaf` -> `keel.verifier.verify`).
    from quorum import verdict as _quorum
    reps = max(1, getattr(acceptance, "repeats", 1))
    v = None
    for _ in range(reps):
        v = _quorum.verify(project_dir, acceptance, llm=None, n_refuters=0)
        if not v.passed:
            return GateResult("grounded_fail", v.reason + (f" (failed on 1 of {reps} runs)" if reps > 1 else ""),
                              list(v.evidence))
    ev = list(v.evidence)

    # Layer 2 @ feature scale — stateful property testing: fuzz random operation sequences against the
    # signed invariants. Catches state bugs a hand-picked point-test suite misses (e.g. an off-by-one
    # overdraft that only shows up on withdraw(balance+1)).
    if getattr(acceptance, "stateful", None):
        from keel import stateful as _stateful
        sok, sdetail = _stateful.stateful_refute(project_dir, acceptance.stateful)
        ev.append(Evidence("stateful", acceptance.stateful.get("cls", "invariants"), sok, sdetail))
        if not sok:
            head = sdetail.strip().splitlines()[-1] if sdetail.strip() else "invariant violated"
            return GateResult("refuted", f"stateful invariant violated — {head}", ev)

    if not acceptance.allow_adversarial:
        # Nick's Standard still gates "done" even with the adversarial layer off (a bar alongside tests).
        blocked = _standard_gate(project_dir, acceptance, ev)
        if blocked is not None:
            return blocked
        return GateResult("certified", "grounded checks passed (adversarial disabled)", ev)

    # Phase 2a — property / differential / metamorphic FUZZ over the input space (Layer 2). A passing fuzz
    # satisfies the adversarial demand on its own; a counterexample refutes overfit/flaky code the point
    # checks miss.
    adversarial_satisfied = False
    if acceptance.properties:
        props = acceptance.properties
        if props.get("formal"):                           # Layer 4+: unbounded symbolic / proof-carrying
            from keel import formal as _formal
            ok, detail = _formal.formal_verify(project_dir, props)
            kind = "formal"
        elif props.get("proof_domain"):                   # Layer 4: exhaustive over a bounded domain
            from keel import proof as _proof
            ok, detail = _proof.bounded_prove(project_dir, props)
            kind = "proof"
        else:                                             # Layer 2: fuzz the property/reference
            ok, detail = _property.fuzz_refute(project_dir, props)
            kind = "property"
        ev.append(Evidence(kind, props.get("target", "fuzz"), ok, detail))
        if not ok:
            head = detail.strip().splitlines()[-1] if detail.strip() else "counterexample found"
            return GateResult("refuted", f"{kind} check found a counterexample — {head}", ev)
        adversarial_satisfied = True

        # Layer 6 — capability confinement: the code must produce no effect outside the signed allowance.
        from keel import capability as _cap
        cok, cdetail = _cap.check_capabilities(project_dir, props, getattr(acceptance, "capabilities", {}))
        ev.append(Evidence("capability", props.get("target", "effects"), cok, cdetail))
        if not cok:
            head = cdetail.strip().splitlines()[-1] if cdetail.strip() else "undeclared effect"
            return GateResult("refuted", f"capability violation — {head}", ev)

    # Phase 2a-equiv — keel-equiv (Pillar 2): for a behavior-preserving change, DIFFERENTIALLY prove the new
    # code equals the OLD version over the fuzzed input space. PROVEN-EQUIVALENT is a MACHINE oracle that
    # outranks any LLM correctness objection (oracle > model); a divergence is a hard refutation.
    if getattr(acceptance, "equivalence", None):
        from keel import equiv as _equiv
        eok, edetail = _equiv.check_equivalence(project_dir, acceptance.equivalence)
        tgt = acceptance.equivalence.get("target", "fn")
        ev.append(Evidence("equiv", tgt, eok,
                           "EQUIVALENT over the fuzzed input space (bounded differential vs the pre-change "
                           "version — not a full proof; assumes a deterministic fn)" if eok else edetail))
        if not eok:
            head = edetail.strip().splitlines()[-1] if edetail.strip() else "divergence found"
            return GateResult(
                "refuted",
                f"NOT behaviorally equivalent to the pre-change version — {head}. The change altered behavior; "
                "fix it to preserve the old behavior (or update the contract if the change is intentional).", ev)
        adversarial_satisfied = True

    # Phase 2b — adversarial refutation, by artifact. A refutation counts only if it has TEETH
    # (kills a mutant); a toothless `assert True` is ignored, so it can't satisfy the demand.
    srcs = mutation.source_files(project_dir)
    min_cov = getattr(acceptance, "min_mutation_coverage", 0.0)
    toothy, toothless = [], []
    for path in refutation_files(project_dir):
        (toothy if mutation.has_teeth(project_dir, path, srcs, min_coverage=min_cov) else toothless).append(path)

    # run every present refutation on the real code — a failing one refutes regardless of the demand.
    for path in toothy:
        r = _exec.run(project_dir, f"{sys.executable} -m pytest -x -q {path}")
        ev.append(Evidence("adversarial", os.path.basename(path), r.ok, r.tail))
        if not r.ok:
            return GateResult(
                "refuted",
                f"an adversarial refuter produced a FAILING counterexample: {os.path.basename(path)}. "
                "The work has a real defect — fix it, don't delete the test.",
                ev,
            )

    if not adversarial_satisfied and len(toothy) < min_refutations:
        tl = ", ".join(os.path.basename(p) for p in toothless)
        return GateResult(
            "need_refutation",
            f"grounded checks pass, but adversarial coverage is insufficient: {len(toothy)}/{min_refutations} "
            f"refutations with teeth and no property fuzzer{' — toothless: ' + tl if tl else ''}. Add signed "
            f"`properties` (differential/metamorphic) or spawn the `keel-refuter` subagent to write "
            f"counterexample tests to {REFUTATIONS_DIR}/, then stop again.",
            ev,
        )
    # Phase 3 — Nick's Standard (taste + ambition), BY ARTIFACT, just before certifying. A bar ALONGSIDE
    # tests/baseline/refutation: tests prove "it runs"; the Standard proves it clears Nick's FLOOR and
    # reaches for his CEILING. LLM-free (reads the subagent's verdict artifact only). See _standard_gate.
    blocked = _standard_gate(project_dir, acceptance, ev)
    if blocked is not None:
        return blocked

    detail = " + ".join(filter(None, ["property fuzz" if adversarial_satisfied else "",
                                       f"{len(toothy)} refutation(s) with teeth" if toothy else "",
                                       "Nick's Standard" if getattr(acceptance, "standard", None) else ""]))
    return GateResult("certified", f"grounded checks + adversarial ({detail or 'none required'}) all passed", ev)


def reset_refutations(project_dir: str) -> None:
    """Clear stale refutations when a new contract is written (they belong to a specific spec)."""
    d = os.path.join(project_dir, REFUTATIONS_DIR)
    if os.path.isdir(d):
        for f in glob.glob(os.path.join(d, "*.py")):
            os.remove(f)
