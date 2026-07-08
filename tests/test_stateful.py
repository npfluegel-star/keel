"""Redline @ scale — a point-test suite is a leaky oracle for stateful code; stateful fuzz plugs it.

The buggy Account has an off-by-one overdraft (`amount > balance + 1`) that lets you withdraw exactly one
more than you have. It PASSES the whole hand-written point-test suite — the tests never try
withdraw(balance+1). Fuzzing random operation sequences against the invariant `balance >= 0` finds it.
"""

import sys
import tempfile
import textwrap
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, save_spec, load_spec
from keel.gate import run_gate

PY = sys.executable

BUGGY = textwrap.dedent('''
    class Account:
        def __init__(self): self._b = 0; self.history = []
        @property
        def balance(self): return self._b
        def deposit(self, amount):
            self._v(amount); self._b += amount; self.history.append(("deposit", amount))
        def withdraw(self, amount):
            self._v(amount)
            if amount > self._b + 1:               # OFF-BY-ONE: allows withdrawing balance + 1
                raise ValueError("insufficient")
            self._b -= amount; self.history.append(("withdraw", amount))
        @staticmethod
        def _v(a):
            if type(a) is not int or a <= 0: raise ValueError("positive int")
''')
CORRECT = BUGGY.replace("self._b + 1", "self._b")

POINT_TESTS = textwrap.dedent('''
    import pytest, account
    def test_ops():
        a = account.Account(); a.deposit(100); a.withdraw(40)
        assert a.balance == 60 and a.history == [("deposit", 100), ("withdraw", 40)]
    def test_overdraft_big():
        a = account.Account(); a.deposit(50)
        with pytest.raises(ValueError): a.withdraw(80)
        assert a.balance == 50
    def test_reject_nonpos():
        a = account.Account()
        with pytest.raises(ValueError): a.deposit(0)
''')

STATEFUL = {"module": "account", "cls": "Account", "init_model": {"dep": 0, "wd": 0},
    "rules": [
        {"method": "deposit", "strategies": ["st.integers(1, 1000)"], "on_success": "m['dep'] += a0"},
        {"method": "withdraw", "strategies": ["st.integers(1, 1000)"], "on_success": "m['wd'] += a0",
         "catch": "ValueError"}],
    "invariants": ["obj.balance == m['dep'] - m['wd']", "obj.balance >= 0"],
    "max_examples": 300, "steps": 15}


def _proj(src, with_stateful):
    d = tempfile.mkdtemp(prefix="keel_sf_")
    Path(d, "account.py").write_text(src)
    Path(d, "test_pts.py").write_text(POINT_TESTS)
    save_spec(d, Acceptance(goal="account", checks=[f"{PY} -m pytest -x -q test_pts.py"],
                            stateful=STATEFUL if with_stateful else {}, allow_adversarial=False))
    return d


def main():
    # The buggy Account PASSES the point-test suite — the leaky oracle certifies it.
    b0 = _proj(BUGGY, with_stateful=False)
    r0 = run_gate(b0, load_spec(b0))
    print(f"  buggy + point-tests only  -> {r0.status}   (the hand-written suite misses the off-by-one)")
    assert r0.status == "certified", "the point-test suite alone certifies the buggy account — that's the gap"

    # Turn on stateful fuzzing: random operation sequences find withdraw(balance+1) -> balance < 0.
    b1 = _proj(BUGGY, with_stateful=True)
    r1 = run_gate(b1, load_spec(b1))
    sf = [e for e in r1.evidence if e.kind == "stateful"]
    print(f"  buggy + stateful fuzz     -> {r1.status}   (invariant balance>=0 violated)")
    assert r1.status == "refuted" and sf and not sf[0].passed, "stateful fuzz must catch the off-by-one"

    # The correct Account survives the same fuzzing.
    g = _proj(CORRECT, with_stateful=True)
    rg = run_gate(g, load_spec(g))
    print(f"  correct + stateful fuzz   -> {rg.status}")
    assert rg.status == "certified", "correct account must survive stateful fuzzing"

    print("\nSTATEFUL (Layer 2 @ scale): PASS — a point-test suite is a leaky oracle for stateful code; "
          "fuzzing operation sequences against signed invariants catches what hand-picked tests miss.")


if __name__ == "__main__":
    main()
