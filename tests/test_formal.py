"""Layer 4+ scoreboard — the formal-proof hook proves over UNBOUNDED inputs.

The headline: a function correct on [-64,64] but wrong at 10^6 is CERTIFIED by bounded-exhaustive proof
(its domain is clean) yet REFUTED by the formal hook — symbolic execution finds the far-out counterexample
no sample or bounded domain reaches. And a genuinely correct function is PROVED for all inputs.
"""

import sys
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, save_spec, load_spec
from keel.gate import run_gate

PY = sys.executable
WRONG = "def add(a, b):\n    return a + b if abs(a) < 10**6 else 0\n"     # correct in [-64,64], wrong far out
FORMAL = {"target": "sol:add", "formal": {"backend": "crosshair",
          "postcondition": "__return__ == a + b", "params": {"a": "int", "b": "int"}, "timeout": 10}}


def _proj(sol, props):
    d = tempfile.mkdtemp(prefix="keel_formal_")
    Path(d, "sol.py").write_text(sol)
    save_spec(d, Acceptance(goal="add", checks=[f'{PY} -c "import sol; assert sol.add(2,3)==5"'],
                            properties=props, allow_adversarial=True))
    return d


def main():
    # bounded-exhaustive over [-64,64] MISSES the far-out bug -> certifies wrong code
    b = _proj(WRONG, {"target": "sol:add", "reference": "def reference(a,b): return a+b",
                      "proof_domain": {"a": [-64, 64], "b": [-64, 64]}})
    rb = run_gate(b, load_spec(b))
    print(f"  add_wrong + bounded-proof[-64,64] -> {rb.status}  (bounded proof is blind past its domain)")
    assert rb.status == "certified", "bounded proof passes over its (clean) domain — that's the gap"

    # the FORMAL hook catches it over unbounded inputs
    f = _proj(WRONG, FORMAL)
    rf = run_gate(f, load_spec(f))
    ev = [e for e in rf.evidence if e.kind == "formal"]
    print(f"  add_wrong + FORMAL (unbounded)    -> {rf.status}  ({ev[0].detail[:60] if ev else ''})")
    assert rf.status == "refuted", "formal/symbolic must catch the far-out counterexample bounded proof misses"

    # correct code is PROVED for all inputs
    g = _proj("def add(a, b):\n    return a + b\n", FORMAL)
    rg = run_gate(g, load_spec(g))
    ev = [e for e in rg.evidence if e.kind == "formal"]
    print(f"  correct add + FORMAL              -> {rg.status}  ({ev[0].detail[:55] if ev else ''})")
    assert rg.status == "certified" and ev and "PROVED" in ev[0].detail, "correct code must be proved over all inputs"

    print("\nFORMAL HOOK: PASS — symbolic proof certifies over UNBOUNDED inputs and refutes a bug that "
          "bounded-exhaustive proof certifies. This is the layer that beats the coverage ceiling.")


if __name__ == "__main__":
    main()
