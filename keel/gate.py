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
import os
import sys
from dataclasses import dataclass, field

from keel import exec as _exec
from keel import mutation
from keel.spec import KEEL_DIR
from keel.verifier import Evidence, verify

REFUTATIONS_DIR = os.path.join(KEEL_DIR, "refutations")


def load_active_contract(project_dir: str):
    """Return (acceptance, source) where source is 'signed' | 'unsigned' | None.

    A frozen (signed) contract in the external trust store is authoritative — the repo's own spec.json is
    ignored. Tampering/deletion of a frozen contract raises integrity.ContractError (a hard FAIL)."""
    from keel import integrity
    from keel.spec import load_spec, spec_path
    frozen = integrity.load_verified(project_dir)          # raises ContractError on tamper/untrusted key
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


def run_gate(project_dir: str, acceptance, min_refutations: int = 1) -> GateResult:
    # Phase 1 — grounded (baseline-guard + acceptance checks). No LLM.
    v = verify(project_dir, acceptance, llm=None, n_refuters=0)
    if not v.passed:
        return GateResult("grounded_fail", v.reason, list(v.evidence))
    ev = list(v.evidence)

    if not acceptance.allow_adversarial:
        return GateResult("certified", "grounded checks passed (adversarial disabled)", ev)

    # Phase 2 — adversarial refutation, by artifact. A refutation counts only if it has TEETH
    # (kills a mutant); a toothless `assert True` is ignored, so it can't satisfy the demand.
    srcs = mutation.source_files(project_dir)
    toothy, toothless = [], []
    for path in refutation_files(project_dir):
        (toothy if mutation.has_teeth(project_dir, path, srcs) else toothless).append(path)

    if len(toothy) < min_refutations:
        tl = ", ".join(os.path.basename(p) for p in toothless)
        return GateResult(
            "need_refutation",
            f"grounded checks pass, but only {len(toothy)}/{min_refutations} adversarial refutations have "
            f"TEETH (must fail on an injected bug){' — toothless: ' + tl if tl else ''}. Spawn the "
            f"`keel-refuter` subagent to write independent counterexample tests to {REFUTATIONS_DIR}/ that "
            "actually catch a defect, then stop again.",
            ev,
        )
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
    return GateResult("certified", f"grounded checks + {len(toothy)} adversarial refutation(s) with teeth all passed", ev)


def reset_refutations(project_dir: str) -> None:
    """Clear stale refutations when a new contract is written (they belong to a specific spec)."""
    d = os.path.join(project_dir, REFUTATIONS_DIR)
    if os.path.isdir(d):
        for f in glob.glob(os.path.join(d, "*.py")):
            os.remove(f)
