"""T3 / Layer 3 scoreboard — independence (N-version).

An independent method catches a defect another misses; a single passing method is not enough to certify.
"""

import sys
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, save_spec
from keel.ensemble import run_ensemble

PY = sys.executable
PROPS = {"target": "sol:add", "reference": "def reference(a, b): return a + b",
         "generators": {"a": "ints(-500, 500)", "b": "ints(-500, 500)"}, "fuzz_n": 500}


def _proj(sol_src, **kw) -> str:
    d = tempfile.mkdtemp(prefix="keel_ens_")
    Path(d, "sol.py").write_text(sol_src)
    save_spec(d, Acceptance(goal="add", checks=[f'{PY} -c "import sol; assert sol.add(2,3)==5"'], **kw))
    return d


def main():
    from keel.spec import load_spec

    # overfit: GROUNDED passes (the point check), but the independent PROPERTY method catches it.
    overfit = _proj("def add(a, b):\n    return {(2, 3): 5}.get((a, b), 0)\n",
                    properties=PROPS, ensemble=["grounded", "property", "static"])
    r = run_ensemble(overfit, load_spec(overfit))
    print(f"  overfit  -> {r.status}  methods={r.methods}")
    assert r.status == "refuted" and r.methods["grounded"] == "pass" and r.methods["property"] == "fail", \
        "an independent method must catch what grounded misses"

    # correct: independent methods agree -> certified with high independence.
    good = _proj("def add(a, b):\n    return a + b\n", properties=PROPS,
                 ensemble=["grounded", "property", "static"])
    r = run_ensemble(good, load_spec(good))
    print(f"  correct  -> {r.status}  independence={r.independence}  methods={r.methods}")
    assert r.status == "certified" and r.independence >= 2, "correct code: independent methods agree"

    # one method only: no independent corroboration -> not certified.
    thin = _proj("def add(a, b):\n    return a + b\n", ensemble=["grounded", "property"])   # no properties
    r = run_ensemble(thin, load_spec(thin), required=2)
    print(f"  grounded-only -> {r.status}  ({r.reason[:45]})")
    assert r.status == "insufficient_independence", "one passing method is not enough to certify"

    print("\nT3 (Layer 3): PASS — independent methods must agree; a defect one method misses is caught by "
          "another, and single-method agreement is refused.")


if __name__ == "__main__":
    main()
