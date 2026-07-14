"""LAW 1 invariant — a deterministic ORACLE can never be overridden by the LLM Standard.

The gate runs every deterministic oracle (grounded / stateful / property / capability / adversarial) BEFORE
Phase 3's Standard, short-circuiting to grounded_fail/refuted on any failure. So a `.keel/standard.json`
that says pass=true must NOT be able to rescue work that fails a real oracle. This locks that ordering so a
future refactor can't accidentally place the taste/LLM Standard ahead of a machine-anchored oracle.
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
ACC = "def test_add():\n    import sol\n    assert sol.add(2, 3) == 5\n"
WRONG = "def add(a, b):\n    return a * b\n"   # fails the acceptance oracle (2*3 != 5)


def _run_verify(project: str):
    env = dict(os.environ, PYTHONPATH=REPO)
    p = subprocess.run([PY, "-m", "keel.cli", "verify"], cwd=project, env=env,
                       capture_output=True, text=True, timeout=120)
    return p.returncode, p.stderr


def main():
    d = tempfile.mkdtemp(prefix="keel_oracle_")
    (Path(d) / "sol.py").write_text(WRONG)
    (Path(d) / "test_acc.py").write_text(ACC)
    save_spec(d, Acceptance(
        goal="Implement add(a, b).",
        checks=[f"{PY} -m pytest -x -q test_acc.py"],
        spec="add(a, b) returns the integer sum.",
        allow_adversarial=False,
        standard={"enabled": True},
    ))
    # A Standard verdict that PASSES (and is fresh) — it must NOT rescue oracle-failing work.
    (Path(d) / ".keel").mkdir(exist_ok=True)
    (Path(d) / ".keel" / "standard.json").write_text(json.dumps(
        {"pass": True, "redline_hits": [], "ceiling_gaps": [], "why": "looks great"}))

    rc, err = _run_verify(d)
    head = err.strip().splitlines()[0] if err.strip() else ""
    print(f"  oracle FAILS + Standard PASSES -> exit {rc}  ({head})")
    assert rc == 2, "a failing deterministic oracle must block, regardless of the Standard verdict"
    assert "grounded" in err.lower() or "NOT DONE" in err, "must fail on the oracle, not certify"
    assert "CERTIFIED" not in err, "the LLM Standard must never rescue oracle-failing work"

    print("\nORACLE-FIRST: PASS — a passing Standard cannot override a failing deterministic oracle.")


def test_oracle_beats_standard():
    """Pytest entry so the invariant is guarded in the automated suite, not only on a manual run."""
    main()


if __name__ == "__main__":
    main()
