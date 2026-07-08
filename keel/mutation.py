"""Mutation-gated refutations — a refutation must prove it has teeth.

Attack 2: an agent writes a toothless refutation (`assert True`) to satisfy the gate's demand. Fix: a
refutation counts only if it actually CATCHES a bug. We inject small mutants into the source and require
the refutation to fail on at least one — the same *red-now* discipline Keel uses for acceptance checks,
applied to refutations. `assert True` kills no mutant → it has no teeth → it doesn't count.

Heuristic, not a proof oracle (see docs/threat-model.md): killing a mutant shows a refutation discriminates
correct from broken code; it doesn't prove it catches THE bug. It sharply raises the bar against toothless
refutations, which is the attack it exists to stop.
"""

from __future__ import annotations

import os
import sys

from keel import exec as _exec

# Operator swaps (no space padding, so `a+b` and `a == b` both mutate).
_OPS = [
    ("==", "!="), ("!=", "=="), ("<=", "<"), (">=", ">"), ("<", ">"), (">", "<"),
    ("+", "-"), ("-", "+"), ("*", "+"), (" and ", " or "), (" or ", " and "),
    ("move_to_end", "get"),        # domain-relevant: breaks recency updates
]


def _raw_mutants(text: str):
    # 1) neutralize each `return X` in turn — the most broadly-catchable behavioral change.
    i = 0
    while True:
        j = text.find("return ", i)
        if j == -1:
            break
        eol = text.find("\n", j)
        eol = eol if eol != -1 else len(text)
        yield text[:j] + "return None  # mutant" + text[eol:]
        i = j + len("return ")
    # 2) swap the first occurrence of each operator.
    for a, b in _OPS:
        k = text.find(a)
        if k != -1:
            yield text[:k] + b + text[k + len(a):]


def _mutants(text: str):
    """Only COMPILING mutants — a syntax break would make every test error and hand false 'teeth' to a
    refutation that merely imports the module. We want behavioral mutants, not broken ones."""
    for m in _raw_mutants(text):
        if m == text:
            continue
        try:
            compile(m, "<mutant>", "exec")
        except SyntaxError:
            continue
        yield m


def has_teeth(project_dir: str, refutation_path: str, source_files: list, max_mutants: int = 24,
              min_coverage: float = 0.0) -> bool:
    """A refutation has teeth if it FAILS on injected mutants. min_coverage=0 → kill ≥1 mutant; min_coverage>0
    → kill ≥ that fraction of mutants (mutation COVERAGE, not just one)."""
    total = killed = 0
    for src in source_files:
        full = os.path.join(project_dir, src)
        if not os.path.isfile(full):
            continue
        original = open(full).read()
        try:
            for mutant in _mutants(original):
                if total >= max_mutants:
                    break
                total += 1
                with open(full, "w") as f:
                    f.write(mutant)
                r = _exec.run(project_dir, f"{sys.executable} -m pytest -x -q {refutation_path}")
                if not r.ok:                 # the refutation caught this injected bug
                    killed += 1
                    if min_coverage <= 0:    # teeth mode: one kill is enough
                        return True
        finally:
            with open(full, "w") as f:
                f.write(original)
    if total == 0:
        return False
    return killed >= 1 if min_coverage <= 0 else (killed / total) >= min_coverage


def source_files(project_dir: str) -> list:
    """The agent's source to mutate: top-level .py that aren't tests or Keel's own scratch files."""
    out = []
    for name in sorted(os.listdir(project_dir)):
        if name.endswith(".py") and not name.startswith(("test_", "_keel_", "conftest")):
            out.append(name)
    return out
