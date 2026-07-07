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
from keel.spec import KEEL_DIR
from keel.verifier import Evidence, verify

REFUTATIONS_DIR = os.path.join(KEEL_DIR, "refutations")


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

    # Phase 2 — adversarial refutation, by artifact.
    refs = refutation_files(project_dir)
    if len(refs) < min_refutations:
        return GateResult(
            "need_refutation",
            f"grounded checks pass, but only {len(refs)}/{min_refutations} adversarial refutations have "
            "been attempted. Spawn the `keel-refuter` subagent to write independent counterexample tests "
            f"to {REFUTATIONS_DIR}/ (each must be red only if the code is actually wrong), then stop again.",
            ev,
        )
    for path in refs:
        r = _exec.run(project_dir, f"{sys.executable} -m pytest -x -q {path}")
        ev.append(Evidence("adversarial", os.path.basename(path), r.ok, r.tail))
        if not r.ok:
            return GateResult(
                "refuted",
                f"an adversarial refuter produced a FAILING counterexample: {os.path.basename(path)}. "
                "The work has a real defect — fix it, don't delete the test.",
                ev,
            )
    return GateResult("certified", f"grounded checks + {len(refs)} adversarial refutation(s) all passed", ev)


def reset_refutations(project_dir: str) -> None:
    """Clear stale refutations when a new contract is written (they belong to a specific spec)."""
    d = os.path.join(project_dir, REFUTATIONS_DIR)
    if os.path.isdir(d):
        for f in glob.glob(os.path.join(d, "*.py")):
            os.remove(f)
