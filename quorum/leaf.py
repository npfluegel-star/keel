"""The formal ladder as a LEAF, not the trunk.

Quorum handles the messy 95% (multi-file, I/O, ambiguous) via independent agreement + human intent. But when
a consensus target genuinely IS a pure function, Keel's ladder is the best-in-class accelerator — a proof
over ALL inputs beats behavioral sampling. This is the thin bridge: hand a pure target to Keel and take the
strongest guarantee available. Nothing from Keel is wasted; it's demoted to where it's actually strongest.
"""

from __future__ import annotations

from keel import formal as _formal
from keel import property as _property


def prove_pure(candidate_dir: str, target: str, reference: str = None,
               postcondition: str = None, params: dict = None):
    """Route a pure-function target to Keel. Returns (level, detail):
      - formal proof (crosshair, unbounded) if a postcondition is given,
      - differential fuzz if a reference is given,
      - else skipped (not a formalizable target — Quorum's behavioral pillars carry it)."""
    props = {"target": target}
    if postcondition:
        props["formal"] = {"backend": "crosshair", "postcondition": postcondition,
                           "params": params or {"x": "int"}}
        ok, detail = _formal.formal_verify(candidate_dir, props)
        return ("PROVED (all inputs)" if ok else "REFUTED"), detail
    if reference:
        props["reference"] = reference
        props["generators"] = params or {}
        ok, detail = _property.fuzz_refute(candidate_dir, props)
        return ("passed differential fuzz" if ok else "REFUTED"), detail
    return "skipped", "no formal target — behavioral pillars carry this task"
