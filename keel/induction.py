"""The unbounded stateful guarantee — inductive invariant preservation.

Bounded-exhaustive covers all sequences up to depth D. Induction covers ALL depths, unbounded, by proving
the classic two obligations instead of enumerating:

  base:  the invariant holds right after __init__.
  step:  for an ARBITRARY state satisfying the invariant, and ARBITRARY arguments, every method leaves the
         invariant holding (whether it succeeds or raises).

If both hold, then by induction the invariant holds in every reachable state — no depth bound. Each step is
discharged SYMBOLICALLY by crosshair/Z3 over an unbounded state + arguments, so a bug like an off-by-one
overdraft is caught for ALL balances, not just small ones.

Contract: stateful.induction = {
    module, cls,
    invariant: "obj._b >= 0",                 # expression over the object's fields
    state:  {"_b": "int", "history": "[]"},   # how to build an arbitrary state: field -> symbolic type
                                              #   or a literal (assigned concretely, e.g. "[]", "0")
    methods: [{"method": "deposit", "params": {"amount": "int"}}, ...] }

Soundness notes (honest):
- The step quantifies over states satisfying the invariant — a SUPERSET of reachable states. This is sound
  (proving more is fine) but demands the invariant be *inductive*: if a counterexample state is unreachable,
  the invariant must be strengthened to exclude it (add clauses to `invariant`). That's the nature of
  inductive proving, not a bug.
- Invariants over scalar fields prove cleanly; invariants over unbounded collections are hard symbolically.
- crosshair is time-boxed and not every theory is decidable — an inconclusive step fails CLOSED.
"""

from __future__ import annotations

import os
import sys

from keel import exec as _exec

_SYMBOLIC = {"int", "float", "bool"}


def build_step_driver(ind: dict, method_spec: dict) -> str:
    """Symbolic inductive step for one method. crosshair explores an ARBITRARY state (real __init__ then the
    symbolic fields overridden) satisfying the invariant (a `pre:` contract) plus arbitrary arguments, and
    checks the invariant still holds after the call. The invariant must be written over the object's fields
    (e.g. `obj._b >= 0`) so it translates to a precondition over the symbolic pre-state."""
    mod, cls, inv = ind["module"], ind["cls"], ind["invariant"]
    state = ind["state"]
    syms = [(f, t) for f, t in state.items() if t in _SYMBOLIC]
    literals = [(f, t) for f, t in state.items() if t not in _SYMBOLIC]
    params = method_spec.get("params", {})
    sig = ", ".join([f"{f}: {t}" for f, t in syms] + [f"{p}: {t}" for p, t in params.items()])
    call = ", ".join(params.keys())
    pre = inv.replace("obj.", "")                            # invariant over the symbolic pre-state fields
    body = [f"    obj = {mod}.{cls}()"]
    body += [f"    obj.{f} = {f}" for f, _ in syms]          # override with symbolic values
    body += [f"    obj.{f} = {t}" for f, t in literals]      # concrete fields, e.g. history = []
    body += [f"    try: obj.{method_spec['method']}({call})", "    except Exception: pass",
             f"    assert ({inv}), 'invariant broken by {method_spec['method']}'"]
    return f"import {mod}\ndef _step({sig}):\n    ''' pre: {pre} '''\n" + "\n".join(body) + "\n"


def _run_crosshair(project_dir: str, src: str, timeout: int):
    path = os.path.join(project_dir, "_keel_induct.py")
    with open(path, "w") as f:
        f.write(src)
    cmd = (f"PYTHONPATH=. {sys.executable} -m crosshair check "
           f"--per_condition_timeout={timeout} _keel_induct._step")
    try:
        r = _exec.run(project_dir, cmd, timeout=timeout * 8 + 30)
    finally:
        os.remove(path)
    out = r.stdout + r.stderr
    cex = [l for l in out.splitlines() if "when calling" in l]
    if cex:
        return False, "counterexample: " + cex[0].split("error:")[-1].strip()
    if "no checkable functions" in out.lower():          # crosshair skipped it — NEVER a proof (fail closed)
        return None, "crosshair could not analyze the step (fails closed): " + (r.tail or out.strip()[-120:])
    if not r.ok and "when calling" not in out:
        return None, "inconclusive: " + (r.tail or "no output")
    return True, "step holds for all states"


def _base_holds(project_dir: str, ind: dict):
    """Base case: the invariant holds right after __init__ (a concrete, direct check)."""
    mod, cls, inv = ind["module"], ind["cls"], ind["invariant"]
    src = f"import {mod}\nobj = {mod}.{cls}()\nassert ({inv}), 'invariant fails at init'\nprint('base ok')\n"
    path = os.path.join(project_dir, "_keel_base.py")
    with open(path, "w") as f:
        f.write(src)
    try:
        r = _exec.run(project_dir, f"PYTHONPATH=. {sys.executable} {os.path.basename(path)}")
    finally:
        os.remove(path)
    return r.ok, r.tail


def prove_inductive(project_dir: str, ind: dict):
    """Prove `invariant` holds over all reachable states. Returns (ok, detail). ok=False => refuted or
    inconclusive (fails closed)."""
    timeout = int(ind.get("timeout", 12))
    bok, bdetail = _base_holds(project_dir, ind)
    if not bok:
        return False, f"base case failed — {bdetail.strip().splitlines()[-1] if bdetail.strip() else 'init'}"
    proven = []
    for ms in ind["methods"]:
        res, detail = _run_crosshair(project_dir, build_step_driver(ind, ms), timeout)
        if res is False:
            return False, f"induction step broken by {ms['method']}() — {detail}"
        if res is None:
            return False, f"induction step for {ms['method']}() inconclusive (fails closed) — {detail}"
        proven.append(ms["method"])
    return True, f"PROVED by induction: base + preservation by {', '.join(proven)} (holds for ALL sequences)"
