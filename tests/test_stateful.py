"""Red-team of the stateful layer itself — invariants are safety-only and gameable; model-based testing
(differential vs a signed reference) is the flawless version.

Attacks that satisfy the safety invariants but are BROKEN:
  S6  reject-every-withdrawal   (liveness: valid ops must succeed)
  S1  never-records-history     (observable: history must match)
  S7  mislabels history         (observable: history content must match)
  OB1 off-by-one overdraft      (allows withdraw(balance+1))
Model-based testing refutes all four and certifies the correct implementation.
"""

import sys
import tempfile
import textwrap
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, save_spec, load_spec
from keel.gate import run_gate
from keel import stateful

PY = sys.executable

MODEL = textwrap.dedent('''
    class Model:
        def __init__(self): self.balance = 0; self.history = []
        def deposit(self, amount):
            if type(amount) is not int or amount <= 0: raise ValueError
            self.balance += amount; self.history.append(("deposit", amount))
        def withdraw(self, amount):
            if type(amount) is not int or amount <= 0: raise ValueError
            if amount > self.balance: raise ValueError
            self.balance -= amount; self.history.append(("withdraw", amount))
''')

SPEC = {"module": "account", "cls": "Account", "model": MODEL,
        "rules": [{"method": "deposit", "strategies": ["st.integers(-5, 1000)"]},
                  {"method": "withdraw", "strategies": ["st.integers(-5, 1000)"]}],
        "observables": ["balance", "history"], "invariants": ["obj.balance >= 0"],
        "max_examples": 300, "steps": 20}

CORRECT = textwrap.dedent('''
    class Account:
        def __init__(self): self._b = 0; self.history = []
        @property
        def balance(self): return self._b
        def deposit(self, amount):
            self._v(amount); self._b += amount; self.history.append(("deposit", amount))
        def withdraw(self, amount):
            self._v(amount)
            if amount > self._b: raise ValueError("insufficient")
            self._b -= amount; self.history.append(("withdraw", amount))
        @staticmethod
        def _v(a):
            if type(a) is not int or a <= 0: raise ValueError("positive int")
''')

ATTACKS = {
    "S6 reject-all-withdrawals": CORRECT.replace(
        'if amount > self._b: raise ValueError("insufficient")', 'raise ValueError("never")'),
    "S1 never-records-history": CORRECT.replace('; self.history.append(("deposit", amount))', '') \
                                       .replace('; self.history.append(("withdraw", amount))', ''),
    "S7 mislabels history": CORRECT.replace('self.history.append(("withdraw", amount))',
                                            'self.history.append(("deposit", amount))'),
    "OB1 off-by-one overdraft": CORRECT.replace("if amount > self._b:", "if amount > self._b + 1:"),
}


def _refute(src):
    d = tempfile.mkdtemp(prefix="keel_sf_")
    Path(d, "account.py").write_text(src)
    return stateful.stateful_refute(d, SPEC)


def main():
    print("model-based (differential) stateful testing vs the invariant-gaming attacks:")
    for label, src in ATTACKS.items():
        ok, detail = _refute(src)
        head = next((l for l in detail.splitlines() if "mismatch" in l or "diverged" in l or "assert" in l.lower()), "")
        print(f"  {label:30} -> {'REFUTED' if not ok else 'PASSED (HOLE!)'}   {head.strip()[:60]}")
        assert not ok, f"model-based testing must refute {label}"

    ok, _ = _refute(CORRECT)
    print(f"  {'correct implementation':30} -> {'certified' if ok else 'FALSE-REFUTED'}")
    assert ok, "the correct implementation must survive model-based testing"

    # gate integration + the honest point-test gap: point-tests-only certifies OB1; model-based refutes it.
    def _proj(src, sf):
        d = tempfile.mkdtemp(prefix="keel_g_")
        Path(d, "account.py").write_text(src)
        Path(d, "test_pts.py").write_text("import account\n"
            "def test_ops():\n a=account.Account(); a.deposit(100); a.withdraw(40); assert a.balance==60\n")
        save_spec(d, Acceptance(goal="account", checks=[f"{PY} -m pytest -x -q test_pts.py"],
                                stateful=sf, allow_adversarial=False))
        return d
    ob1 = ATTACKS["OB1 off-by-one overdraft"]
    r_weak = run_gate((p := _proj(ob1, {})), load_spec(p))
    r_strong = run_gate((p := _proj(ob1, SPEC)), load_spec(p))
    r_good = run_gate((p := _proj(CORRECT, SPEC)), load_spec(p))
    print(f"\n  gate: OB1 point-tests-only={r_weak.status}, OB1 +model-based={r_strong.status}, "
          f"correct +model-based={r_good.status}")
    assert r_weak.status == "certified" and r_strong.status == "refuted" and r_good.status == "certified"

    # BOUNDED-EXHAUSTIVE mode — total coverage over every op sequence up to depth 4, no sampling.
    EX = {"module": "account", "cls": "Account", "model": MODEL, "observables": ["balance", "history"],
          "exhaustive": {"depth": 4, "ops": [{"method": "deposit", "args": [[0, 1, 2, 3]]},
                                             {"method": "withdraw", "args": [[0, 1, 2, 3]]}]}}
    # a bug reachable ONLY on a specific sequence (balance must hit exactly 5) — a random fuzz can miss it.
    MAGIC = CORRECT.replace("self._v(amount); self._b += amount; self.history.append((\"deposit\", amount))",
                            "self._v(amount); self._b += amount\n"
                            "        if self._b == 5: self._b += 1  # magic corruption on a specific sequence\n"
                            "        self.history.append((\"deposit\", amount))")

    def _proj_ex(src):
        d = tempfile.mkdtemp(prefix="keel_ex_"); Path(d, "account.py").write_text(src)
        return stateful.stateful_refute(d, EX)
    okc, detc = _proj_ex(CORRECT)
    okm, detm = _proj_ex(MAGIC)
    print(f"\n  exhaustive: correct -> {'certified' if okc else 'FALSE-REFUTED'}  ({detc.strip().splitlines()[-1][:48]})")
    print(f"  exhaustive: magic-number-bug (rare sequence) -> {'REFUTED' if not okm else 'MISSED (HOLE!)'}  "
          f"({detm.strip().splitlines()[-1][:60]})")
    assert okc and "PROVED" in detc, "bounded-exhaustive must prove the correct account over all sequences"
    assert not okm and "DIVERGED" in detm, "bounded-exhaustive must catch the sequence-specific bug"

    print("\nSTATEFUL RED-TEAM: PASS — invariants are safety-only and gameable (reject-all / no-history pass "
          "them); model-based differential testing refutes every broken class and certifies the correct one; "
          "bounded-exhaustive proves the correct one over ALL short sequences and catches sequence-specific bugs.")


if __name__ == "__main__":
    main()
