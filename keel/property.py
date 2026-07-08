"""Layer 2 — coverage. Property / differential / metamorphic fuzz refutation.

The point-refuter checks hand-picked inputs, so overfit code (hardcoding the tested cases) and flaky code
slip through. This checks the SIGNED spec's properties over the input SPACE instead:
  - differential: fn(args) must equal a signed reference implementation on fuzzed inputs,
  - metamorphic:  signed relations (e.g. fn(a,b)==fn(b,a), fn(a,0)==a) must hold on fuzzed inputs.
The reference, relations, and generators live in the signed contract, so the agent can't weaken them; and
the driver runs in a subprocess (never importing untrusted code into the gate). A counterexample =
refutation, with the shrunk failing input as evidence.
"""

from __future__ import annotations

import os
import sys

from keel import exec as _exec

_STRATS = {
    "ints": "st.integers()",
    "lists_ints": "st.lists(st.integers())",
    "text": "st.text()",
    "floats": "st.floats(allow_nan=False, allow_infinity=False, width=32)",
}


def _strategy(spec: str) -> str:
    spec = (spec or "").strip()
    if spec.startswith("ints(") and spec.endswith(")"):
        lo, hi = spec[5:-1].split(",")
        return f"st.integers({int(lo)}, {int(hi)})"
    return _STRATS.get(spec, "st.integers()")


def build_driver(props: dict) -> str:
    target = props["target"]                         # "module:function"
    mod, fn = target.split(":")
    gens = props.get("generators") or {}
    params = list(gens.keys()) or ["a", "b"]
    given = ", ".join(f"{p}={_strategy(gens.get(p, 'ints'))}" for p in params)
    sig = ", ".join(params)
    n = int(props.get("fuzz_n", 2000))
    settings = (f"@settings(max_examples={n}, derandomize=True, deadline=None, "
                "suppress_health_check=list(HealthCheck))")

    lines = [
        "import importlib",
        "from hypothesis import given, settings, HealthCheck",
        "import hypothesis.strategies as st",
        f"_mod = importlib.import_module('{mod}')",
        f"_fn = getattr(_mod, '{fn}')",
    ]
    tests = []
    if props.get("reference"):
        lines += ["_ns = {}", f"exec({props['reference']!r}, _ns)",
                  "reference = _ns.get('reference') or next(v for v in _ns.values() if callable(v))"]
        lines += [settings, f"@given({given})", f"def _diff({sig}):",
                  f"    assert _fn({sig}) == reference({sig}), 'differential mismatch at ' + repr(({sig},))"]
        tests.append("_diff()")
    for i, expr in enumerate(props.get("metamorphic") or []):
        lines += [settings, f"@given({given})", f"def _meta{i}({sig}):", "    fn = _fn",
                  f"    assert ({expr}), 'metamorphic violated: {expr} at ' + repr(({sig},))"]
        tests.append(f"_meta{i}()")
    lines += ["if __name__ == '__main__':"] + [f"    {t}" for t in tests] + ["    print('PROPERTIES OK')"]
    return "\n".join(lines) + "\n"


def fuzz_refute(project_dir: str, props: dict):
    """Run the property driver in a subprocess. Returns (ok, detail). ok=False => a counterexample."""
    if not props or not props.get("target"):
        return True, "no properties declared"
    path = os.path.join(project_dir, "_keel_fuzz.py")
    with open(path, "w") as f:
        f.write(build_driver(props))
    try:
        r = _exec.run(project_dir, f"{sys.executable} {os.path.basename(path)}", timeout=180)
    finally:
        os.remove(path)
    return r.ok, r.tail
