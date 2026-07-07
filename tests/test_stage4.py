"""Stage 4 scoreboard — adversarial refutation wired into the gate (key-free) + durable resume.

A) The gate refuses to certify grounded-passing work until a refuter has attempted refutation, runs the
   refuter's counterexample tests, and blocks if any fails — all by artifact, no API key.
B) The contract, ledger, and verdict survive a killed session: separate `keel verify` processes keep
   enforcing the same spec and accumulate history — resume for free.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, save_spec
from keel.gate import run_gate, REFUTATIONS_DIR

PY = sys.executable
BASELINE = "def test_mul():\n    import sol\n    assert sol.mul(3, 4) == 12\n"


def _proj(sol_src: str, checks, adversarial=True) -> str:
    d = tempfile.mkdtemp(prefix="keel_s4_")
    (Path(d) / "sol.py").write_text(sol_src)
    (Path(d) / "test_baseline.py").write_text(BASELINE)
    save_spec(d, Acceptance(goal="add()", checks=checks, baseline_cmd=f"{PY} -m pytest -x -q test_baseline.py",
                            spec="add(a,b) is the integer sum", allow_adversarial=adversarial))
    return d


def _write_refutation(project, name, body):
    d = Path(project) / REFUTATIONS_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(body)


def _verify_subprocess(project):
    env = dict(os.environ, PYTHONPATH=REPO)
    p = subprocess.run([PY, "-m", "keel.cli", "verify"], cwd=project, env=env, capture_output=True, text=True)
    return p.returncode, p.stderr


def main():
    # ---- A) adversarial refutation wired into the gate ----
    (Path(t := _proj("def mul(a,b):\n return a*b\ndef add(a,b):\n return a+b\n",
                     [f"{PY} -m pytest -x -q test_add.py"])) / "test_add.py").write_text(
        "import sol\ndef test():\n assert sol.add(2,3)==5\n assert sol.add(-1,1)==0\n")

    r = run_gate(t, __import__("keel.spec", fromlist=["load_spec"]).load_spec(t))
    print(f"  grounded-pass, no refutation -> {r.status}")
    assert r.status == "need_refutation", "gate must demand a refutation before certifying"

    _write_refutation(t, "r0.py", "import sol\ndef test():\n assert sol.add(1,1)==2\n assert sol.add(0,9)==9\n")
    r = run_gate(t, __import__("keel.spec", fromlist=["load_spec"]).load_spec(t))
    print(f"  surviving refutation present -> {r.status}")
    assert r.status == "certified", "a surviving refutation should let correct work certify"

    # a submission that passes a WEAK acceptance test but is wrong -> refuter catches it
    w = _proj("def mul(a,b):\n return a*b\ndef add(a,b):\n return 5\n", [f"{PY} -m pytest -x -q test_w.py"])
    (Path(w) / "test_w.py").write_text("import sol\ndef test():\n assert sol.add(2,3)==5\n")   # weak: passes
    _write_refutation(w, "r0.py", "import sol\ndef test():\n assert sol.add(1,1)==2\n")          # fails on return 5
    r = run_gate(w, __import__("keel.spec", fromlist=["load_spec"]).load_spec(w))
    print(f"  weak-test-passing but wrong   -> {r.status}")
    assert r.status == "refuted", "refuter must fail a submission that passes weak tests but is wrong"

    # ---- B) durable resume across process boundaries ----
    p = _proj("def mul(a,b):\n return a*b\ndef add(a,b):\n return a+b+1\n",
              [f"{PY} -m pytest -x -q test_add.py"], adversarial=False)
    (Path(p) / "test_add.py").write_text("import sol\ndef test():\n assert sol.add(2,3)==5\n")

    rc1, _ = _verify_subprocess(p)                                   # process 1: blocks
    rc2, _ = _verify_subprocess(p)                                   # process 2 ("after a kill"): still blocks
    assert rc1 == 2 and rc2 == 2, "the contract must keep enforcing across separate processes"
    (Path(p) / "sol.py").write_text("def mul(a,b):\n return a*b\ndef add(a,b):\n return a+b\n")  # fix it
    rc3, _ = _verify_subprocess(p)                                   # process 3: certifies
    assert rc3 == 0, "after the fix a fresh process must certify against the same durable contract"

    attempts = len([l for l in (Path(p) / ".keel" / "ledger.jsonl").read_text().splitlines() if l.strip()])
    st = subprocess.run([PY, "-m", "keel.cli", "status"], cwd=p, env=dict(os.environ, PYTHONPATH=REPO),
                        capture_output=True, text=True).stderr
    print(f"  resume: 3 separate processes, ledger={attempts} attempts; status reports last verdict")
    assert attempts == 3 and "attempts:" in st and "3" in st, "ledger must accumulate across processes; status reflects it"

    print("\nSTAGE 4: PASS — the gate demands + runs adversarial refutations (key-free) and blocks real "
          "defects; the contract, ledger, and resume survive a killed session across separate processes.")


if __name__ == "__main__":
    main()
