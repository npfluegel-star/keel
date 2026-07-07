"""The grounded verifier — Keel's crown.

A subtask is done iff EXECUTION says so:
  1. baseline-guard — the pre-existing suite still passes (no regression),
  2. acceptance checks — every declared check command exits 0,
  3. adversarial refutation — N *independent* skeptic LLMs each write a counterexample test that a
     correct solution must pass; the verdict rests on whether that test *runs green*, not on the
     LLM's opinion. A refuter can't fail a submission by asserting it's wrong — only by producing a
     runnable test that actually fails.

The verdict rests on exit codes, not LLM agreement. That is what makes "trust" real, and what a
single LLM reviewer (which reads the diff and forms an opinion) cannot give you.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from keel import exec as _exec
from keel.spec import Acceptance

_LENSES = [
    "edge cases and boundary inputs (empty, zero, negative, very large)",
    "spec violations — requirements the solution might skip or misread",
    "invalid inputs and error handling",
    "off-by-one, type coercion, and identity vs equality mistakes",
    "ordering, state, and idempotency",
]


@dataclass
class Evidence:
    kind: str          # "baseline" | "check" | "adversarial"
    name: str
    passed: bool       # True = this piece of evidence supports "done"
    detail: str


@dataclass
class Verdict:
    passed: bool
    reason: str
    evidence: list = field(default_factory=list)


def _strip_fences(code: str) -> str:
    s = code.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s
        if s.rstrip().endswith("```"):
            s = s.rstrip()[:-3]
    return s.strip() + "\n"


def adversarial_refute(repo_dir: str, acceptance: Acceptance, llm, n_refuters: int) -> list:
    """Each refuter writes one pytest file targeting a distinct lens; only a FAILING run refutes."""
    out = []
    for i in range(n_refuters):
        lens = _LENSES[i % len(_LENSES)]
        system = (
            "You are an adversarial verifier trying to prove a solution WRONG. Write exactly ONE "
            "pytest test file that a CORRECT solution to the spec must pass, focusing on " + lens +
            ". Import the solution as `import sol`. Output ONLY Python code — no prose, no markdown."
        )
        prompt = f"SPEC:\n{acceptance.spec}\n\nWrite one pytest test targeting: {lens}."
        code = _strip_fences(llm.complete(system, prompt))
        path = os.path.join(repo_dir, f"_keel_refute_{i}.py")
        with open(path, "w") as f:
            f.write(code)
        try:
            r = _exec.run(repo_dir, f"python -m pytest -x -q {os.path.basename(path)}")
        finally:
            os.remove(path)
        # r.ok == True  -> counterexample passed -> submission SURVIVES this refuter
        # r.ok == False -> counterexample failed -> submission is REFUTED
        out.append(Evidence("adversarial", f"refuter:{lens.split(' ')[0]}", r.ok, r.tail))
    return out


def verify(repo_dir: str, acceptance: Acceptance, llm=None, n_refuters: int = 0) -> Verdict:
    ev = []

    if acceptance.baseline_cmd:
        r = _exec.run(repo_dir, acceptance.baseline_cmd)
        ev.append(Evidence("baseline", acceptance.baseline_cmd, r.ok, r.tail))
        if not r.ok:
            return Verdict(False, "baseline regressed — a previously-passing check now fails", ev)

    for cmd in acceptance.checks:
        r = _exec.run(repo_dir, cmd)
        ev.append(Evidence("check", cmd, r.ok, r.tail))
        if not r.ok:
            return Verdict(False, f"acceptance check failed: {cmd}", ev)

    if llm is not None and acceptance.allow_adversarial and n_refuters > 0:
        for ref in adversarial_refute(repo_dir, acceptance, llm, n_refuters):
            ev.append(ref)
            if not ref.passed:
                return Verdict(False, f"adversarial counterexample failed ({ref.name})", ev)

    return Verdict(True, "all grounded checks passed", ev)
