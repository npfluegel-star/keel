"""T5 / Layer 4 scoreboard — bounded-exhaustive proof: total coverage over a finite domain.

Enumerating every point (not sampling) certifies correct code with a proof-level guarantee and refutes the
overfit absolutely — there is no input in the domain it doesn't check.
"""

import sys
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, save_spec
from keel.gate import run_gate

PY = sys.executable
PROPS = {"target": "sol:add", "reference": "def reference(a, b): return a + b",
         "proof_domain": {"a": [-32, 32], "b": [-32, 32]}}     # 65*65 = 4225 points, all checked


def _proj(sol_src) -> str:
    d = tempfile.mkdtemp(prefix="keel_proof_")
    Path(d, "sol.py").write_text(sol_src)
    save_spec(d, Acceptance(goal="add", checks=[f'{PY} -c "import sol; assert sol.add(2,3)==5"'],
                            properties=PROPS, allow_adversarial=True))
    return d


def main():
    from keel.spec import load_spec
    overfit = _proj("def add(a, b):\n    return {(2, 3): 5}.get((a, b), 0)\n")
    r = run_gate(overfit, load_spec(overfit))
    print(f"  overfit -> {r.status}  ({r.reason[:55]})")
    assert r.status == "refuted", "bounded-exhaustive proof must refute overfit"

    good = _proj("def add(a, b):\n    return a + b\n")
    r = run_gate(good, load_spec(good))
    ev = [e for e in r.evidence if e.kind == "proof"]
    print(f"  correct -> {r.status}  (proof: {ev[0].detail.strip() if ev else '—'})")
    assert r.status == "certified" and ev and "PROVED" in ev[0].detail, "must certify with a proof over the domain"

    print("\nT5 (Layer 4): PASS — bounded-exhaustive proof gives total coverage over the domain: "
          "overfit refuted, correct code certified with a proof-level guarantee.")


if __name__ == "__main__":
    main()
