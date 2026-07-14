"""Subtasks and their EXECUTABLE acceptance criteria — the contract the verifier grounds against.

The whole point: a subtask isn't "done because the agent says so"; it's done iff its checks pass when
run, its baseline still passes, and no adversarial counterexample fails. Every criterion is executable."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field

KEEL_DIR = ".keel"
SPEC_FILE = "spec.json"


@dataclass
class Acceptance:
    checks: list = field(default_factory=list)      # commands that MUST succeed (e.g. "pytest test_x.py")
    baseline_cmd: str = ""                            # the pre-existing suite that must NOT regress
    spec: str = ""                                    # natural-language spec (drives adversarial refutation)
    allow_adversarial: bool = True                    # let independent refuters hunt for a failing counterexample
    goal: str = ""                                    # the vague goal this contract certifies
    # --- Layer 2 (coverage): the richer, signed spec ---
    properties: dict = field(default_factory=dict)   # {target, reference, metamorphic[], generators{}, fuzz_n}
    equivalence: dict = field(default_factory=dict)  # keel-equiv: {target, old_reference, generators, fuzz_n} —
    #   a behavior-preserving change (refactor/port/optimize) must be DIFFERENTIALLY EQUIVALENT to the OLD
    #   version over the fuzzed input space. A PROVEN-EQUIVALENT verdict is a MACHINE oracle: it outranks any
    #   LLM correctness objection (oracle > model); a divergence is a hard `refuted`.
    repeats: int = 1                                  # run each acceptance check N times (kills flaky "done")
    min_mutation_coverage: float = 0.0               # a refutation must kill >= this fraction of mutants
    ensemble: list = field(default_factory=list)     # Layer 3: independent methods that must agree
    finality: dict = field(default_factory=dict)     # Layer 5: {challenge_window_s, min_surviving_rounds}
    capabilities: dict = field(default_factory=dict) # Layer 6: allowed effects (default {} = pure)
    stateful: dict = field(default_factory=dict)     # Layer 2@scale: {module,cls,rules,invariants} fuzz
    standard: dict = field(default_factory=dict)     # Nick's Standard: opt-in taste/ambition bar, by-artifact


@dataclass
class Subtask:
    id: str
    goal: str                                         # what this subtask should achieve
    acceptance: Acceptance
    deps: list = field(default_factory=list)          # subtask ids that must finish first


def spec_path(project_dir: str) -> str:
    return os.path.join(project_dir, KEEL_DIR, SPEC_FILE)


def save_spec(project_dir: str, acceptance: Acceptance) -> str:
    os.makedirs(os.path.join(project_dir, KEEL_DIR), exist_ok=True)
    path = spec_path(project_dir)
    with open(path, "w") as f:
        json.dump(asdict(acceptance), f, indent=2)
    return path


def load_spec(project_dir: str) -> Acceptance:
    with open(spec_path(project_dir)) as f:
        d = json.load(f)
    return Acceptance(**{k: d[k] for k in d if k in Acceptance.__dataclass_fields__})
