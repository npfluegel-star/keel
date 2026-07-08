"""Pillar 3 — execution-grounded adversarial judge.

Consensus can be a SHARED bug: N independent runs of the same base model can make the same mistake
(correlated bias), so agreement alone isn't proof. An adversarial judge panel attacks the consensus — but
it can't just *opine*: a refutation counts only when a **runnable probe actually fails** on the consensus
code (a crash on a valid input, or a violated correctness property the judge argues from the spec). Grounded
(artifact-backed), adversarial (prompted to break, not bless), ensembled (N judges), and — like Keel — a
"survived" verdict requires the probes to have TEETH (kill a mutant), else coverage is declared insufficient
rather than clean.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field

from keel import exec as _exec
from keel import mutation


@dataclass
class JudgeResult:
    verdict: str                       # refuted | survived | insufficient
    refutations: list = field(default_factory=list)   # [(probe_name, tail)] that actually failed
    toothy: int = 0                    # probes with teeth (sensitive to a real mutation)
    detail: str = ""

    @property
    def refuted(self):
        return self.verdict == "refuted"


def _run_probe(candidate_dir: str, probe_path: str):
    r = _exec.run(candidate_dir, f"{sys.executable} -m pytest -x -q {probe_path}")
    return r.ok, r.tail


def judge_consensus(candidate_dir: str, probes: dict, min_teeth: int = 1) -> JudgeResult:
    """`probes` = {name: pytest_source}. Writes each into the candidate dir, runs it: a FAILING probe is a
    grounded refutation of the consensus. If none fail, require ≥min_teeth probes with teeth to 'survive'."""
    srcs = mutation.source_files(candidate_dir)
    refutations, toothy = [], 0
    written = []
    for name, source in probes.items():
        p = os.path.join(candidate_dir, name)
        with open(p, "w") as f:
            f.write(source)
        written.append(p)
    try:
        for p in written:
            ok, tail = _run_probe(candidate_dir, os.path.basename(p))
            if not ok:
                refutations.append((os.path.basename(p), tail.strip()[-160:]))
            elif mutation.has_teeth(candidate_dir, p, srcs):
                toothy += 1
    finally:
        for p in written:
            if os.path.exists(p):
                os.remove(p)
    if refutations:
        return JudgeResult("refuted", refutations, toothy,
                           f"{len(refutations)} grounded refutation(s) — consensus has a shared defect")
    if toothy < min_teeth:
        return JudgeResult("insufficient", [], toothy,
                           f"no refutation, but only {toothy} probe(s) with teeth (need {min_teeth})")
    return JudgeResult("survived", [], toothy,
                       f"survived {toothy} probe(s) with teeth — no shared defect found")


# ---- the real judge panel: Claude subagents write adversarial probes -------------------------------------

_JUDGE_SYS = (
    "You are an adversarial code judge. You are shown ONE solution that a panel of independent solvers all "
    "AGREED on — which means any bug here is a SHARED blind spot. Your job: find a case where this solution "
    "is WRONG per a careful reading of the task. Write a single pytest test (a Python file) that imports the "
    "solution and ASSERTS the correct behavior on that case — designed to FAIL if the bug is real. Only a "
    "test that actually runs and fails counts. Return ONLY the Python file contents.")


def llm_judges(task: dict, candidate_dir: str, n: int = 3, claude: str = "claude") -> dict:
    """Spawn n adversarial judge subagents; each returns a probe (pytest source). General/target-agnostic."""
    import subprocess
    probes = {}
    prompt = (f"Task:\n{task['goal']}\n\nThe agreed solution is in this directory ({candidate_dir}). Read it, "
              f"then write one pytest file that catches a case where it is wrong. Return only the file body.")
    for i in range(n):
        try:
            r = subprocess.run([claude, "-p", f"{_JUDGE_SYS}\n\n{prompt}", "--permission-mode", "acceptEdits",
                                "--output-format", "text"], cwd=candidate_dir, capture_output=True,
                               text=True, timeout=180)
            body = r.stdout
            if "```" in body:                       # strip a fenced block if present
                body = body.split("```")[1].lstrip("python").lstrip("\n")
            if "def test" in body or "assert" in body:
                probes[f"_judge_{i}.py"] = body
        except Exception:
            pass
    return probes
