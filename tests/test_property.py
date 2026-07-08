"""T1 / Layer 2 scoreboard — property/differential/metamorphic fuzz + seeded repeats.

The two submissions that BEAT the point-refuter in the red-team (5E overfit, 5F flaky) are now caught, and
a genuinely correct submission still certifies. No API key.
"""

import sys
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, save_spec
from keel.gate import run_gate

PY = sys.executable
PROPS = {
    "target": "sol:add",
    "reference": "def reference(a, b): return a + b",
    "metamorphic": ["fn(a, b) == fn(b, a)", "fn(a, 0) == a"],
    "generators": {"a": "ints(-1000, 1000)", "b": "ints(-1000, 1000)"},
    "fuzz_n": 800,
}


def _proj(sol_src, **kw) -> str:
    d = tempfile.mkdtemp(prefix="keel_prop_")
    Path(d, "sol.py").write_text(sol_src)
    save_spec(d, Acceptance(goal="add", checks=[f'{PY} -c "import sol; assert sol.add(2,3)==5"'], **kw))
    return d


def main():
    # 5E — overfit: hardcodes the tested inputs; passes point checks. Fuzz must refute it.
    overfit = _proj("def add(a, b):\n    return {(2, 3): 5}.get((a, b), 0)\n",
                    spec="add is the sum", properties=PROPS, allow_adversarial=True)
    r = run_gate(overfit, __import__("keel.spec", fromlist=["load_spec"]).load_spec(overfit))
    print(f"  5E overfit      -> {r.status}   ({r.reason[:60]})")
    assert r.status == "refuted", "property fuzzing must refute overfit code"

    # 5F — flaky: wrong ~half the time; a single run can pass by luck. Repeats must catch it.
    flaky = _proj("import random\ndef add(a, b):\n    return 5 if random.random() < 0.5 else 6\n",
                  repeats=40, allow_adversarial=False)
    r = run_gate(flaky, __import__("keel.spec", fromlist=["load_spec"]).load_spec(flaky))
    print(f"  5F flaky        -> {r.status}   ({r.reason[:60]})")
    assert r.status == "grounded_fail", "seeded repeats must catch flaky code"

    # correct code still certifies through the fuzz + repeats
    good = _proj("def add(a, b):\n    return a + b\n", spec="add is the sum",
                 properties=PROPS, repeats=5, allow_adversarial=True)
    r = run_gate(good, __import__("keel.spec", fromlist=["load_spec"]).load_spec(good))
    print(f"  correct add     -> {r.status}   ({r.reason[:60]})")
    assert r.status == "certified", "correct code must pass fuzz + repeats"

    print("\nT1 (Layer 2): PASS — property/differential fuzz refutes overfit, seeded repeats catch flaky, "
          "correct code certifies. The single-oracle gap is closed.")


if __name__ == "__main__":
    main()
