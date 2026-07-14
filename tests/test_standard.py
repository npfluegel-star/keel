"""Nick's Standard phase of the gate — the taste/ambition bar, enforced BY ARTIFACT.

Proves the opt-in `standard` phase composes correctly ALONGSIDE tests/baseline/refutation, and that the
gate stays LLM-free (it only READS `.keel/standard.json`, never runs or judges the Standard itself):

  standard opted-in, artifact ABSENT      -> need_standard   (exit 2) — spawn keel-standard, re-verify
  artifact present, pass=false            -> below_standard  (exit 2) — with the redline/ceiling reasons
  artifact present, pass=true             -> certified       (exit 0) — tests AND Standard both cleared
  artifact present but STALE (code newer) -> need_standard   (exit 2) — re-judge the changed work
    ...incl. a NESTED source edit (regression: staleness was top-level-only and missed subpackages)
  no `standard` field                     -> unaffected      (exit 0) — the bar is strictly opt-in
"""

import json
import os
import subprocess
import sys
import time
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, save_spec

PY = sys.executable
ACC = "def test_add():\n    import sol\n    assert sol.add(2, 3) == 5\n"
GOOD = "def add(a, b):\n    return a + b\n"


def _project(with_standard: bool) -> str:
    d = tempfile.mkdtemp(prefix="keel_std_")
    (Path(d) / "sol.py").write_text(GOOD)
    (Path(d) / "test_acc.py").write_text(ACC)
    save_spec(d, Acceptance(
        goal="Implement add(a, b).",
        checks=[f"{PY} -m pytest -x -q test_acc.py"],
        spec="add(a, b) returns the integer sum.",
        allow_adversarial=False,            # isolate the Standard phase from refutation
        standard={"enabled": True} if with_standard else {},
    ))
    return d


def _write_standard(project: str, payload: dict) -> None:
    p = Path(project) / ".keel" / "standard.json"
    p.write_text(json.dumps(payload))


def _run_verify(project: str):
    env = dict(os.environ, PYTHONPATH=REPO)
    p = subprocess.run([PY, "-m", "keel.cli", "verify"], cwd=project, env=env,
                       capture_output=True, text=True, timeout=120)
    return p.returncode, p.stderr


def main():
    # 1. standard opted-in but no artifact -> need_standard (exit 2)
    d = _project(with_standard=True)
    rc, err = _run_verify(d)
    print(f"  opted-in, no artifact -> exit {rc}  ({err.strip().splitlines()[0]})")
    assert rc == 2 and "Nick's Standard not yet judged" in err, "must ask for the Standard when tests pass but it's unjudged"

    # 2. artifact says pass=false -> below_standard (exit 2), surfacing the reasons
    _write_standard(d, {"pass": False, "redline_hits": ["AI-slop design shipped as done"],
                        "ceiling_gaps": ["should have fanned out to parallel subagents"],
                        "why": "flat UI + one-thread brute force"})
    rc, err = _run_verify(d)
    print(f"  artifact pass=false   -> exit {rc}  ({err.strip().splitlines()[0]})")
    assert rc == 2 and "below Nick's Standard" in err, "pass=false must block as below_standard"
    assert "AI-slop" in err and "fanned out" in err, "must feed back the redline + ceiling reasons"

    # 3. artifact says pass=true -> certified (exit 0): tests AND Standard both cleared
    _write_standard(d, {"pass": True, "redline_hits": [], "ceiling_gaps": [], "why": "clears the bar"})
    rc, err = _run_verify(d)
    print(f"  artifact pass=true    -> exit {rc}  ({err.strip().splitlines()[0]})")
    assert rc == 0 and "CERTIFIED" in err, "tests + Standard both passing must certify"

    # 4. edit a source file AFTER the pass=true verdict -> artifact is STALE -> need_standard again
    time.sleep(0.01)
    (Path(d) / "sol.py").write_text(GOOD + "# touched\n")
    rc, err = _run_verify(d)
    print(f"  code newer (stale)    -> exit {rc}  ({err.strip().splitlines()[0]})")
    assert rc == 2 and "Nick's Standard not yet judged" in err, "a stale verdict must force a re-judge"

    # 4b. a NESTED source edit must ALSO stale the verdict (regression: staleness was top-level-only, so
    #     an edit in a subpackage read as fresh and certified code the Standard never judged).
    d3 = _project(with_standard=True)
    pkg = Path(d3) / "app" / "core"
    pkg.mkdir(parents=True)
    (pkg / "engine.py").write_text("def run():\n    return 1\n")
    _write_standard(d3, {"pass": True, "redline_hits": [], "ceiling_gaps": [], "why": "clears the bar"})
    rc, err = _run_verify(d3)                              # fresh verdict, nothing edited since -> certified
    print(f"  nested, fresh verdict -> exit {rc}  ({err.strip().splitlines()[0]})")
    assert rc == 0 and "CERTIFIED" in err, "a fresh verdict over a nested tree must still certify"
    time.sleep(0.01)
    (pkg / "engine.py").write_text("def run():\n    return 2\n")   # edit the NESTED file after the verdict
    rc, err = _run_verify(d3)
    print(f"  nested edit (stale)   -> exit {rc}  ({err.strip().splitlines()[0]})")
    assert rc == 2 and "Nick's Standard not yet judged" in err, "a nested source edit must stale the verdict too"

    # 5. contract WITHOUT the standard field is unaffected (opt-in), certifies on tests alone
    d2 = _project(with_standard=False)
    rc, err = _run_verify(d2)
    print(f"  no standard field     -> exit {rc}  ({err.strip().splitlines()[0]})")
    assert rc == 0 and "CERTIFIED" in err, "the Standard is strictly opt-in"

    print("\nSTANDARD PHASE: PASS — the gate enforces Nick's Standard by-artifact (need_standard / "
          "below_standard / certified), detects a stale verdict, stays opt-in, and never runs an LLM.")


if __name__ == "__main__":
    main()
