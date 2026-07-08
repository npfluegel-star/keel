"""Layer 2 at feature scale — stateful property testing.

Per-function fuzz/proof don't apply to a stateful class (Account, cache, parser…). But the same idea
scales: fuzz random OPERATION SEQUENCES against INVARIANTS that must always hold. A point-test suite
checks a handful of hand-picked sequences; this checks thousands of random ones, so a state bug on an
untested path (e.g. an off-by-one overdraft that only shows up on withdraw(balance+1)) is caught.

Built on hypothesis's RuleBasedStateMachine. The contract declares the class, the operations (method +
argument strategies + how they update a reference model), and the invariants — all Ed25519-signed, so the
agent can't weaken them.
"""

from __future__ import annotations

import os
import sys

from keel import exec as _exec


def build_driver(spec: dict) -> str:
    mod, cls = spec["module"], spec["cls"]
    lines = [
        "from hypothesis.stateful import RuleBasedStateMachine, rule, invariant",
        "from hypothesis import strategies as st, settings",
        f"import {mod}",
        "class _M(RuleBasedStateMachine):",
        "    def __init__(self):",
        f"        super().__init__(); self.obj = {mod}.{cls}(); self.m = {spec.get('init_model', {})!r}",
    ]
    for i, r in enumerate(spec["rules"]):
        names = [f"a{j}" for j in range(len(r["strategies"]))]
        given = ", ".join(f"{n}={s}" for n, s in zip(names, r["strategies"]))
        lines += [
            f"    @rule({given})",
            f"    def rule_{i}(self, {', '.join(names)}):",
            f"        a = ({', '.join(names)},)",
            f"        try:",
            f"            self.obj.{r['method']}(*a)",
        ]
        if r.get("catch"):
            lines += [f"        except {r['catch']}:", "            return"]
        else:
            lines += ["        except Exception:", "            raise"]
        on_ok = r.get("on_success", "pass")
        lines += ["        else:", f"            m = self.m; {on_ok}"]
    for j, inv in enumerate(spec["invariants"]):
        lines += ["    @invariant()", f"    def inv_{j}(self):",
                  "        obj = self.obj; m = self.m", f"        assert ({inv}), {inv!r}"]
    lines += [
        f"_M.TestCase.settings = settings(max_examples={spec.get('max_examples', 100)}, "
        f"stateful_step_count={spec.get('steps', 20)}, deadline=None)",
        "Test_M = _M.TestCase",
    ]
    return "\n".join(lines) + "\n"


def stateful_refute(project_dir: str, spec: dict):
    """Run the stateful property test. Returns (ok, detail). ok=False => an invariant was violated."""
    if not spec or not spec.get("module"):
        return True, "no stateful spec"
    path = os.path.join(project_dir, "_keel_stateful.py")
    with open(path, "w") as f:
        f.write(build_driver(spec))
    try:
        r = _exec.run(project_dir, f"{sys.executable} -m pytest -x -q {os.path.basename(path)}", timeout=180)
    finally:
        os.remove(path)
    return r.ok, r.tail
