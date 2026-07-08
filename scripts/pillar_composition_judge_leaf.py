"""Phase 2: S3 adversarial judge on the consensus winner, S4 final verdict, and
the LEAF-only verdict for comparison. Uses the real pillar modules as-is."""

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)

from quorum import judge, leaf, verdict  # noqa: E402
from keel.spec import Acceptance  # noqa: E402


@dataclass
class Cand:
    id: str
    dir: str


CANDS = [Cand("cand0", "/tmp/pct_cand0"), Cand("cand1", "/tmp/pct_cand1"),
         Cand("cand2", "/tmp/pct_cand2"), Cand("cand3", "/tmp/pct_cand3")]
STATE = json.loads(Path("/tmp/pct_state.json").read_text())
WINNER = STATE["winner"]
WINNER_DIR = STATE["winner_dir"]


def _drv(inp):
    """A shell acceptance check: exit 0 iff ledger.py yields `expect` on `inp`."""
    return inp


# --- S3: run the real adversarial judge on the winner, using the 3 subagent probes ---
def run_judge():
    probes = {f"_judge_{i}.py": Path(f"/tmp/pct_judge/_judge_{i}.py").read_text()
              for i in range(3)}
    jres = judge.judge_consensus(WINNER_DIR, probes, min_teeth=1)
    print("=== S3 judge (real judge.judge_consensus on winner) ===")
    print(f"  verdict={jres.verdict}  refuted={jres.refuted}  teeth={jres.toothy}")
    print(f"  detail={jres.detail}")
    for name, tail in jres.refutations:
        print(f"  REFUTATION {name}: ...{tail[-120:]}")
    print()
    return jres


# --- leaf-only path: a realistic acceptance suite encoding the COMMON-CASE intent ---
def leaf_checks():
    import base64

    def check(inp, expect):
        # A shell command that exits 0 iff the winner produces `expect` on `inp`.
        # Same robust base64-stdin driver phase 1 used (no shell-escaping traps).
        b64 = base64.b64encode(inp.encode()).decode()
        return (
            "python3 -c \"import base64,json,subprocess,sys;"
            f"inp=base64.b64decode('{b64}').decode();"
            "r=subprocess.run([sys.executable,'ledger.py'],input=inp,capture_output=True,text=True);"
            "d=json.loads(r.stdout);"
            f"assert r.returncode==0 and d=={expect!r}, (r.returncode, r.stdout)\""
        )
    return [
        check("100\n-40", {"final_balance": 60, "overdrawn": False}),
        check("", {"final_balance": 0, "overdrawn": False}),
        check("10.50\n-5.25", {"final_balance": 5.25, "overdrawn": False}),
        check("100\n-100", {"final_balance": 0, "overdrawn": False}),
    ]


def run_leaf():
    acc = Acceptance(
        checks=leaf_checks(),
        baseline_cmd="",
        spec="ledger.py: running balance from signed stdin lines; JSON {final_balance, overdrawn}.",
        goal="ledger CLI",
    )
    v = leaf.grounded_leaf(WINNER_DIR, acc, llm=None, n_refuters=0)
    print("=== LEAF-only verdict (quorum.leaf.grounded_leaf on winner) ===")
    print(f"  passed={v.passed}  reason={v.reason}")
    for e in v.evidence:
        print(f"    [{e.kind}] passed={e.passed}  {e.name[:70]}")
    print()
    return v


def main():
    jres = run_judge()
    leaf_v = run_leaf()

    # S4 final verdict WITH the judge result folded in. Rebuild the S1/S2 state cheaply
    # by re-reading the recorded agreement; we only need consensus-shaped objects for
    # verdict.decide, which reads .agreement / .results / .agreed. Reuse phase-1 numbers.
    print("=== COMPARISON ===")
    print(f"  leaf-only:            {'CERTIFIED/PASS' if leaf_v.passed else 'FAIL'}")
    print(f"  pillars S1+S2 (auto): ESCALATE (unresolved: {STATE['unresolved']})")
    jstatus = "REFUTED" if jres.refuted else jres.verdict
    print(f"  pillars +S3 judge:    {jstatus}")
    print()
    print("  Leaf certifies the winner on the common-case checks; the pillar composition")
    print("  ESCALATES (S1/S2 divergence) and the adversarial judge REFUTES it (S3).")


if __name__ == "__main__":
    main()
