"""Subtasks and their EXECUTABLE acceptance criteria — the contract the verifier grounds against.

The whole point: a subtask isn't "done because the agent says so"; it's done iff its checks pass when
run, its baseline still passes, and no adversarial counterexample fails. Every criterion is executable."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Acceptance:
    checks: list = field(default_factory=list)      # commands that MUST succeed (e.g. "pytest test_x.py")
    baseline_cmd: str = ""                            # the pre-existing suite that must NOT regress
    spec: str = ""                                    # natural-language spec (drives adversarial refutation)
    allow_adversarial: bool = True                    # let independent refuters hunt for a failing counterexample


@dataclass
class Subtask:
    id: str
    goal: str                                         # what this subtask should achieve
    acceptance: Acceptance
    deps: list = field(default_factory=list)          # subtask ids that must finish first
