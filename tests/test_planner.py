"""Stage 3 scoreboard — the planner grounds its own contract in execution.

The LLM proposes two checks: one that genuinely covers the goal (fails on the unbuilt code) and one
that's trivial (passes already). The planner runs them and keeps ONLY the red-now check — the LLM
doesn't get to define "done". Then we show the full loop: implementing the goal turns the kept check
green (red-now → green-when-done), which is exactly what the Stop-hook gate later certifies. No API key.
"""

import json
import sys
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.planner import plan
from keel.verifier import verify
from keel.spec import load_spec
from keel.llm import MockLLM
from keel import exec as _exec

PY = sys.executable


def _project() -> str:
    d = tempfile.mkdtemp(prefix="keel_plan_")
    (Path(d) / "sol.py").write_text("def mul(a, b):\n    return a * b\n")            # add() not built yet
    (Path(d) / "test_baseline.py").write_text("def test_mul():\n    import sol\n    assert sol.mul(3, 4) == 12\n")
    return d


def main():
    d = _project()

    # the LLM proposes a covering check (red now) AND a trivial one (green now)
    proposal = {
        "spec": "Implement add(a, b) returning the integer sum, without breaking mul.",
        "baseline_cmd": f"{PY} -m pytest -x -q test_baseline.py",
        "tests": {
            "test_add.py": "import sol\ndef test_add():\n    assert sol.add(2, 3) == 5\n    assert sol.add(-1, 1) == 0\n",
            "test_trivial.py": "def test_trivial():\n    assert True\n",
        },
        "checks": [f"{PY} -m pytest -x -q test_add.py", f"{PY} -m pytest -x -q test_trivial.py"],
    }
    llm = MockLLM(lambda system, prompt: json.dumps(proposal))

    acc, report = plan("make add() work", d, llm)

    print(f"  proposed checks: 2   kept (red-now): {len(report.kept)}   rejected: {len(report.rejected)}")
    for cmd, why in report.rejected:
        print(f"    rejected: …{cmd.split()[-1]} — {why}")
    assert report.baseline_ok, "baseline must pass on current code"
    assert len(acc.checks) == 1 and "test_add.py" in acc.checks[0], "keep only the covering (red-now) check"
    assert any("test_trivial.py" in c for c, _ in report.rejected), "trivial check must be rejected as non-covering"

    # the saved contract is exactly the validated one
    saved = load_spec(d)
    assert saved.checks == acc.checks

    # full loop: the kept check is RED now, and GREEN once the goal is implemented
    assert not _exec.run(d, acc.checks[0]).ok, "kept check must be red before the work is done"
    (Path(d) / "sol.py").write_text("def mul(a, b):\n    return a * b\ndef add(a, b):\n    return a + b\n")
    assert _exec.run(d, acc.checks[0]).ok, "kept check must go green once the goal is met"

    # and the gate now certifies it end-to-end
    v = verify(d, saved)
    print(f"  after implementing add(): kept check green, gate verdict = {'PASS' if v.passed else 'FAIL'}")
    assert v.passed, "the Stop-hook gate must certify the completed work against the planned contract"

    print("\nSTAGE 3: PASS — the planner keeps only execution-validated (red-now) checks, rejects "
          "trivial ones, and the contract it writes certifies real completion through the gate.")


if __name__ == "__main__":
    main()
