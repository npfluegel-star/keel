"""Stage 3 — the planner. Vague goal → an execution-checkable contract (`.keel/spec.json`).

Un-gameable like the rest of Keel: it does NOT take the LLM's proposed checks on faith. A genuine
acceptance check for new work must be **red now** — it must FAIL on the current code and would go green
once the work is done. A check that already passes covers nothing (the classic "assert True"). So the
planner writes the proposed tests, runs them, and keeps only the checks that are currently red, with a
baseline that is currently green.

Combined with the Stop-hook gate, this closes the loop: red-at-plan-time + green-at-verify-time proves a
check actually covers the delta between "not built" and "done" — the LLM never gets to define "done".
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from keel import exec as _exec
from keel.spec import Acceptance, save_spec

PLAN_SYSTEM = (
    "You turn a vague coding goal into an EXECUTION-CHECKABLE contract. Output ONLY JSON (no prose):\n"
    '{"spec": "<precise statement of correct behavior>",\n'
    ' "baseline_cmd": "<command that runs the EXISTING test suite, or empty>",\n'
    ' "tests": {"<path>": "<pytest file content that a correct solution must pass>"},\n'
    ' "checks": ["<command that runs each test, e.g. python -m pytest -x -q path>"]}\n'
    "Each check MUST currently FAIL on the unbuilt code (it tests behavior that doesn't exist yet) and "
    "pass once the goal is met. Do not write trivially-passing tests. The checks must together cover the goal."
)


@dataclass
class PlanReport:
    kept: list = field(default_factory=list)       # checks validated as red-now (they cover unbuilt behavior)
    rejected: list = field(default_factory=list)   # (check, reason) — e.g. already-green = covers nothing
    baseline_ok: bool = True                       # the existing suite passes now


def _parse_json(raw: str) -> dict:
    s = raw.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s
        if s.rstrip().endswith("```"):
            s = s.rstrip()[:-3]
    if "{" in s and "}" in s:                      # be forgiving of stray prose around the JSON
        s = s[s.index("{"): s.rindex("}") + 1]
    return json.loads(s)


def validate_contract(project_dir: str, acceptance: Acceptance) -> PlanReport:
    """Ground the contract in execution: baseline must be green now; every check must be red now."""
    report = PlanReport()
    if acceptance.baseline_cmd:
        report.baseline_ok = _exec.run(project_dir, acceptance.baseline_cmd).ok
    for cmd in acceptance.checks:
        r = _exec.run(project_dir, cmd)
        if r.ok:
            report.rejected.append((cmd, "already passes on the current code — it covers nothing"))
        else:
            report.kept.append(cmd)
    return report


def plan(goal: str, project_dir: str, llm, save: bool = True) -> tuple:
    """LLM proposes tests + checks; the planner validates them by execution and keeps only red-now checks."""
    listing = ", ".join(sorted(os.listdir(project_dir))[:40])
    raw = llm.complete(PLAN_SYSTEM, f"GOAL:\n{goal}\n\nFiles in the project: {listing}")
    d = _parse_json(raw)

    for path, content in (d.get("tests") or {}).items():
        full = os.path.join(project_dir, path)
        os.makedirs(os.path.dirname(full) or project_dir, exist_ok=True)
        with open(full, "w") as f:
            f.write(content)

    from keel.gate import reset_refutations
    reset_refutations(project_dir)                 # a new contract invalidates old refutations

    proposed = Acceptance(goal=goal, spec=d.get("spec", ""),
                          baseline_cmd=d.get("baseline_cmd", ""), checks=list(d.get("checks") or []))
    report = validate_contract(project_dir, proposed)

    # the enforced contract keeps only the execution-validated (red-now) checks
    validated = Acceptance(goal=goal, spec=proposed.spec, baseline_cmd=proposed.baseline_cmd,
                           checks=report.kept)
    if save:
        save_spec(project_dir, validated)
    return validated, report
