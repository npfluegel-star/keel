"""Layer 2 at feature scale — stateful testing, model-based.

Per-function fuzz/proof don't apply to a stateful class (Account, cache, parser…). The scale-appropriate
analog is to fuzz random OPERATION SEQUENCES. But *invariants alone are not enough*: they capture safety
("balance never negative"), not liveness/correctness ("a valid withdraw actually succeeds and updates
state"). A class that rejects every withdrawal, or never records history, satisfies the safety invariants
while being useless — a real red-team hole.

So the strong mode is MODEL-BASED (differential): the signed contract ships a small reference `model` (a
correct implementation), and for every random operation Keel applies it to BOTH the object under test and
the model, then asserts they agree on (a) success-vs-failure and (b) every declared observable. Plus any
extra invariants. This is a differential test of a stateful API — the stateful analog of the per-function
differential fuzz. It catches do-nothing/reject-everything/history-blind impls that bare invariants miss.

Contract:
  stateful.model       = source defining `class Model` (the reference; kept small + human-reviewed)
  stateful.observables = ["balance", "history", …]  (public state compared after every op)
  stateful.rules       = [{method, strategies:[...]}]  (args drawn from hypothesis strategies)
  stateful.invariants  = ["obj.balance >= 0", …]       (extra safety checks; optional)
If no `model` is given it falls back to invariant-only mode (weaker — safety only).
"""

from __future__ import annotations

import os
import sys

from keel import exec as _exec


def _rule_block_model(i: int, r: dict) -> list:
    names = [f"a{j}" for j in range(len(r["strategies"]))]
    given = ", ".join(f"{n}={s}" for n, s in zip(names, r["strategies"]))
    m = r["method"]
    return [
        f"    @rule({given})",
        f"    def rule_{i}(self, {', '.join(names)}):",
        f"        args = ({', '.join(names)},)",
        "        m_exc = o_exc = None",
        f"        try: self.model.{m}(*args)",
        "        except Exception as e: m_exc = type(e).__name__",
        f"        try: self.obj.{m}(*args)",
        "        except Exception as e: o_exc = type(e).__name__",
        f"        assert (o_exc is None) == (m_exc is None), \\",
        f"            f'success mismatch on {m}{{args}}: obj raised {{o_exc}}, model raised {{m_exc}}'",
    ]


def _rule_block_inv(i: int, r: dict) -> list:
    names = [f"a{j}" for j in range(len(r["strategies"]))]
    given = ", ".join(f"{n}={s}" for n, s in zip(names, r["strategies"]))
    lines = [f"    @rule({given})", f"    def rule_{i}(self, {', '.join(names)}):",
             f"        a = ({', '.join(names)},)", "        try:", f"            self.obj.{r['method']}(*a)"]
    if r.get("catch"):
        lines += [f"        except {r['catch']}:", "            return"]
    else:
        lines += ["        except Exception:", "            raise"]
    lines += ["        else:", f"            m = self.m; {r.get('on_success', 'pass')}"]
    return lines


def build_driver(spec: dict) -> str:
    mod, cls = spec["module"], spec["cls"]
    model_based = bool(spec.get("model"))
    lines = [
        "from hypothesis.stateful import RuleBasedStateMachine, rule, invariant",
        "from hypothesis import strategies as st, settings",
        f"import {mod}",
    ]
    if model_based:
        lines += [spec["model"], "class _M(RuleBasedStateMachine):", "    def __init__(self):",
                  f"        super().__init__(); self.obj = {mod}.{cls}(); self.model = Model()"]
        for i, r in enumerate(spec["rules"]):
            lines += _rule_block_model(i, r)
        lines += ["    @invariant()", "    def _observables(self):", "        obj = self.obj; model = self.model"]
        for name in spec.get("observables", []):
            lines += [f"        assert obj.{name} == model.{name}, \\",
                      f"            f'{name} diverged: {{obj.{name}!r}} != {{model.{name}!r}}'"]
    else:
        lines += ["class _M(RuleBasedStateMachine):", "    def __init__(self):",
                  f"        super().__init__(); self.obj = {mod}.{cls}(); self.m = {spec.get('init_model', {})!r}"]
        for i, r in enumerate(spec["rules"]):
            lines += _rule_block_inv(i, r)
    for j, inv in enumerate(spec.get("invariants", [])):
        lines += ["    @invariant()", f"    def inv_{j}(self):", "        obj = self.obj; m = getattr(self, 'm', None)",
                  f"        assert ({inv}), {inv!r}"]
    lines += [
        # derandomize => a deterministic seed: the gate gives the SAME verdict every run (no flaky 5F).
        f"_M.TestCase.settings = settings(max_examples={spec.get('max_examples', 300)}, "
        f"stateful_step_count={spec.get('steps', 25)}, deadline=None, derandomize=True)",
        "Test_M = _M.TestCase",
    ]
    return "\n".join(lines) + "\n"


def stateful_refute(project_dir: str, spec: dict):
    """Run the stateful test. Returns (ok, detail). ok=False => the object diverged from the model or an
    invariant was violated."""
    if not spec or not spec.get("module"):
        return True, "no stateful spec"
    path = os.path.join(project_dir, "_keel_stateful.py")
    with open(path, "w") as f:
        f.write(build_driver(spec))
    try:
        r = _exec.run(project_dir, f"{sys.executable} -m pytest -x -q {os.path.basename(path)}", timeout=240)
    finally:
        os.remove(path)
    return r.ok, r.tail
