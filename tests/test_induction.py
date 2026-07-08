"""The unbounded stateful guarantee — inductive invariant preservation via crosshair.

Bounded-exhaustive caught the off-by-one within depth 4; induction catches it for ALL balances (unbounded),
and PROVES the correct account's `balance >= 0` holds after every reachable sequence — no depth bound.
"""

import sys
import tempfile
import textwrap
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel import induction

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
            if not isinstance(a, int) or a <= 0: raise ValueError("positive int")
''')
OFF_BY_ONE = CORRECT.replace("if amount > self._b:", "if amount > self._b + 1:")

IND = {"module": "account", "cls": "Account", "invariant": "obj._b >= 0",
       "state": {"_b": "int", "history": "[]"},
       "methods": [{"method": "deposit", "params": {"amount": "int"}},
                   {"method": "withdraw", "params": {"amount": "int"}}], "timeout": 12}


def _prove(src):
    d = tempfile.mkdtemp(prefix="keel_ind_")
    Path(d, "account.py").write_text(src)
    return induction.prove_inductive(d, IND)


def main():
    okc, detc = _prove(CORRECT)
    print(f"  correct account   -> {'PROVED' if okc else 'refuted'}   ({detc[:70]})")
    assert okc and "PROVED" in detc, "induction must prove balance>=0 holds for all sequences"

    okb, detb = _prove(OFF_BY_ONE)
    print(f"  off-by-one account -> {'REFUTED' if not okb else 'MISSED (HOLE!)'}   ({detb[:80]})")
    assert not okb and "withdraw" in detb, "induction must refute the off-by-one for ALL balances (unbounded)"

    print("\nINDUCTION: PASS — the invariant is PROVED by induction (base + per-method preservation, "
          "discharged symbolically) for UNBOUNDED sequences; the off-by-one is refuted for every balance, "
          "not just the depth-bounded ones. The stateful ladder now has an unbounded proof.")


if __name__ == "__main__":
    main()
