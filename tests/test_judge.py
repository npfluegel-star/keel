"""S3 logic scoreboard (fast, deterministic).

The judge catches a bug the CONSENSUS shares — here a length-bound violation (truncate appends '...' after
cutting to n, so the result exceeds n). A grounded probe that actually fails refutes it; a correct solution
survives (probe has teeth); a toothless probe yields 'insufficient', never a false 'survived'.
"""

import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from quorum import judge

BUGGY = "def truncate(t, n):\n    return t if len(t) <= n else t[:n] + '...'\n"   # len can exceed n
CORRECT = "def truncate(t, n):\n    return t if len(t) <= n else (t[:max(0, n - 1)] + '…')\n"

LEN_PROBE = textwrap.dedent('''
    import tr
    def test_length_bound():
        for t, n in [("Hello, world!", 5), ("abcdefg", 6), ("x" * 20, 4), ("edge", 3)]:
            r = tr.truncate(t, n)
            assert len(r) <= n, f"truncate({t!r},{n}) -> {r!r} has len {len(r)} > {n}"
''')
TRIVIAL_PROBE = "def test_ok():\n    assert True\n"


@dataclass
class Cand:
    id: str
    dir: str


def _mk(src):
    d = tempfile.mkdtemp(prefix="quorum_j_"); Path(d, "tr.py").write_text(src); return d


def test_s3_logic():
    buggy = _mk(BUGGY)
    r1 = judge.judge_consensus(buggy, {"_judge_len.py": LEN_PROBE})
    print(f"  buggy consensus  + length probe -> {r1.verdict}   ({r1.detail})")
    assert r1.refuted, "the judge must refute a consensus that shares a length-bound bug"

    good = _mk(CORRECT)
    r2 = judge.judge_consensus(good, {"_judge_len.py": LEN_PROBE})
    print(f"  correct solution + length probe -> {r2.verdict}   (teeth={r2.toothy})")
    assert r2.verdict == "survived" and r2.toothy >= 1, "correct solution survives a probe WITH teeth"

    r3 = judge.judge_consensus(good, {"_judge_triv.py": TRIVIAL_PROBE})
    print(f"  correct solution + trivial probe -> {r3.verdict}")
    assert r3.verdict == "insufficient", "a toothless probe must not yield a false 'survived'"

    print("\nS3 logic: PASS — the adversarial judge refutes a shared (correlated) bug with a grounded probe, "
          "a correct solution survives a probe with teeth, and toothless coverage is flagged, not certified.")


if __name__ == "__main__":
    test_s3_logic()
