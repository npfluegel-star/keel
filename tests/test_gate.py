"""Stage 2 scoreboard — the gate.

Proves the Claude Code `Stop`-hook contract end to end: `keel verify`, run in a project with a
`.keel/spec.json` contract, exits 2 with the failing evidence when the work isn't actually done
(so Claude Code keeps working), and exits 0 only when execution certifies it. No API key.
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

PY = sys.executable
BASELINE = "def test_mul():\n    import sol\n    assert sol.mul(3, 4) == 12\n"
ACC = "def test_add():\n    import sol\n    assert sol.add(2, 3) == 5\n    assert sol.add(-1, 1) == 0\n"


def _project(sol_src: str, with_spec: bool = True) -> str:
    d = tempfile.mkdtemp(prefix="keel_proj_")
    (Path(d) / "sol.py").write_text(sol_src)
    (Path(d) / "test_baseline.py").write_text(BASELINE)
    (Path(d) / "test_acc.py").write_text(ACC)
    if with_spec:
        save_spec(d, Acceptance(
            goal="Implement add(a, b) without breaking mul(a, b).",
            checks=[f"{PY} -m pytest -x -q test_acc.py"],
            baseline_cmd=f"{PY} -m pytest -x -q test_baseline.py",
            spec="add(a, b) returns the integer sum; mul must keep working.",
            allow_adversarial=False,   # Stage 2 exercises the grounded gate; refutation is Stage 4
        ))
    return d


def _run_verify(project: str):
    env = dict(os.environ, PYTHONPATH=REPO)
    p = subprocess.run([PY, "-m", "keel.cli", "verify"], cwd=project, env=env,
                       capture_output=True, text=True, timeout=120)
    return p.returncode, p.stderr


def main():
    # 1. correct code -> gate certifies (exit 0)
    ok = _project("def mul(a, b):\n    return a * b\ndef add(a, b):\n    return a + b\n")
    rc, err = _run_verify(ok)
    print(f"  correct code      -> exit {rc}  ({err.strip().splitlines()[0] if err.strip() else ''})")
    assert rc == 0, "correct code must certify (exit 0)"

    # 2. subtly-wrong code -> gate BLOCKS the stop (exit 2) with the failing check
    bad = _project("def mul(a, b):\n    return a * b\ndef add(a, b):\n    return a + b + 1\n")
    rc, err = _run_verify(bad)
    print(f"  subtly-wrong code -> exit {rc}  ({err.strip().splitlines()[0] if err.strip() else ''})")
    assert rc == 2, "wrong code must block the stop (exit 2)"
    assert "NOT DONE" in err and "test_acc.py" in err, "must feed back the failing check as the reason"

    # 3. regression (breaks the baseline) -> gate BLOCKS
    reg = _project("def mul(a, b):\n    return a + b\ndef add(a, b):\n    return a + b\n")
    rc, err = _run_verify(reg)
    print(f"  regression code   -> exit {rc}  ({err.strip().splitlines()[0] if err.strip() else ''})")
    assert rc == 2 and "baseline" in err.lower(), "a regression must block the stop"

    # 4. the ledger recorded the blocked attempt as durable evidence
    ledger = Path(bad) / ".keel" / "ledger.jsonl"
    entries = [json.loads(l) for l in ledger.read_text().splitlines()]
    assert entries and entries[-1]["passed"] is False and entries[-1]["evidence"], "ledger must record evidence"
    print(f"  ledger recorded   -> {len(entries)} entry(ies), last passed={entries[-1]['passed']}")

    # 5. no contract -> nothing to gate (exit 0)
    nospec = _project("def mul(a, b):\n    return a * b\ndef add(a, b):\n    return a + b\n", with_spec=False)
    rc, _ = _run_verify(nospec)
    print(f"  no .keel contract -> exit {rc}")
    assert rc == 0, "with no contract there's nothing to gate"

    print("\nSTAGE 2: PASS — the Stop-hook gate blocks a false 'done' with grounded evidence, "
          "certifies real completion, and records a durable ledger.")


if __name__ == "__main__":
    main()
