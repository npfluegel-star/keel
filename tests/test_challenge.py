"""T4 / Layer 5 scoreboard — optimistic finality + symbolic bonds.

A certified-but-wrong result is caught by a challenger who wins the bond; a genuinely-correct result
survives its challenges and finalizes. Time is injected so the window is deterministic.
"""

import json
import sys
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, KEEL_DIR
from keel import challenge

PROPS = {"target": "sol:add", "reference": "def reference(a, b): return a + b"}
FIN = {"challenge_window_s": 100, "min_surviving_rounds": 2}


def _proj(sol_src) -> str:
    d = tempfile.mkdtemp(prefix="keel_chal_")
    Path(d, "sol.py").write_text(sol_src)
    Path(d, KEEL_DIR).mkdir()
    return d


def _bal(d):
    return json.load(open(Path(d, KEEL_DIR, "bonds.json")))


def main():
    acc = Acceptance(goal="add", properties=PROPS)
    acc.finality = FIN

    # 1) certified-but-WRONG (overfit): a challenger finds the defect and wins the bond
    wrong = _proj("def add(a, b):\n    return {(2, 3): 5}.get((a, b), 0)\n")
    challenge.open_finality(wrong, acc, submitter="agent", bond=100, now=0)
    outcome = challenge.submit_challenge(wrong, (1, 1), challenger="alice")   # add(1,1)=0, ref=2 -> defect
    st = challenge.finalize(wrong, now=1000)
    print(f"  wrong code: challenge={outcome}, status={st}, bonds={_bal(wrong)}")
    assert outcome == "won" and st == "refuted", "a valid counterexample must flip provisional -> refuted"
    assert _bal(wrong)["alice"] == 100 and _bal(wrong)["agent"] == -100, "the challenger wins the bond"

    # 2) genuinely CORRECT: challenges all survive, and it finalizes after the window + rounds
    ok = _proj("def add(a, b):\n    return a + b\n")
    challenge.open_finality(ok, acc, submitter="agent", bond=100, now=0)
    r1 = challenge.submit_challenge(ok, (1, 1), challenger="alice")
    r2 = challenge.submit_challenge(ok, (7, -3), challenger="bob")
    before = challenge.finalize(ok, now=50)      # window not elapsed yet
    after = challenge.finalize(ok, now=1000)     # window elapsed + 2 rounds survived
    print(f"  correct code: challenges=({r1},{r2}), before-window={before}, after-window={after}")
    assert r1 == "survived" and r2 == "survived", "no-defect challenges are surviving rounds"
    assert before == "provisional" and after == "final", "final only after window + min surviving rounds"

    print("\nT4 (Layer 5): PASS — provisional results finalize only by surviving the challenge window; "
          "a real counterexample wins the bond and reverts the verdict. Optimistic verification works.")


if __name__ == "__main__":
    main()
