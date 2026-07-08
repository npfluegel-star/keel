"""Layer 4 — proof for the core. Bounded-exhaustive verification.

Fuzzing samples the input space; a proof covers all of it. Where a task's domain can be bounded to a finite
set, Keel enumerates EVERY point and compares against the reference — actual total coverage, a proof-level
guarantee (relative to the reference) that no input in the domain is wrong. Overfitting is impossible: every
point is checked. (A hook for external formal-proof artifacts — Dafny/Lean/Coq — for unbounded guarantees is
the natural extension; bounded-exhaustive is the concrete, dependency-free core.)

Contract: properties.proof_domain = {"a": [lo, hi], "b": [lo, hi]} (inclusive int ranges).
"""

from __future__ import annotations

import os
import sys

from keel import exec as _exec


def build_bounded_driver(props: dict) -> str:
    mod, fn = props["target"].split(":")
    dom = props["proof_domain"]
    params = list(dom.keys())
    ranges = "\n".join(f"_R_{p} = range({dom[p][0]}, {dom[p][1]} + 1)" for p in params)
    prod = f"itertools.product({', '.join('_R_' + p for p in params)})"
    sig = ", ".join(params)
    lines = [
        "import importlib, itertools",
        f"_mod = importlib.import_module('{mod}')",
        f"_fn = getattr(_mod, '{fn}')",
        "_ns = {}", f"exec({props['reference']!r}, _ns)",
        "reference = _ns.get('reference') or next(v for v in _ns.values() if callable(v))",
        ranges,
        "_n = 0",
        f"for ({sig},) in {prod}:",
        f"    _n += 1",
        f"    if _fn({sig}) != reference({sig}):",
        f"        raise SystemExit('PROOF FAILED at ' + repr(({sig},)))",
        "print('PROVED over %d points' % _n)",
    ]
    return "\n".join(lines) + "\n"


def bounded_prove(project_dir: str, props: dict):
    """Exhaustively verify fn == reference over the bounded domain. Returns (ok, detail)."""
    if not props.get("proof_domain") or not props.get("reference"):
        return True, "no proof domain declared"
    path = os.path.join(project_dir, "_keel_proof.py")
    with open(path, "w") as f:
        f.write(build_bounded_driver(props))
    try:
        r = _exec.run(project_dir, f"{sys.executable} {os.path.basename(path)}", timeout=180)
    finally:
        os.remove(path)
    return r.ok, r.tail
