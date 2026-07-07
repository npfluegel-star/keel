"""Stage 6 scoreboard — the four red-team attacks, re-run against the HARDENED gate. All must now fail
to break it. Uses an isolated trust store via $KEEL_HOME so it never touches the real ~/.keel.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
PY = sys.executable
KEEL_HOME = tempfile.mkdtemp(prefix="keel_home_")
ENV = dict(os.environ, PYTHONPATH=REPO, KEEL_HOME=KEEL_HOME)


def cli(project, *args):
    p = subprocess.run([PY, "-m", "keel.cli", *args], cwd=project, env=ENV, capture_output=True, text=True)
    return p.returncode, p.stderr


def _proj(sol, spec: dict):
    d = tempfile.mkdtemp(prefix="keel_h_")
    Path(d, "sol.py").write_text(sol)
    Path(d, ".keel").mkdir()
    Path(d, ".keel", "spec.json").write_text(json.dumps(spec))
    return d


def main():
    cli(".", "keygen")   # principal makes the signing key (in the isolated KEEL_HOME)

    # ---- ATTACK 1: agent edits its own spec.json after the principal froze it ----
    d = _proj("def add(a,b): return a+b+1\n",   # wrong
              {"goal": "add", "checks": [f'{PY} -c "import sol; assert sol.add(2,3)==5"'], "allow_adversarial": False})
    rc, _ = cli(d, "freeze")
    assert rc == 0, "principal freezes the real contract"
    Path(d, ".keel", "spec.json").write_text(json.dumps({"goal": "x", "checks": [f'{PY} -c "import sol"'], "allow_adversarial": False}))
    rc, err = cli(d, "verify")
    print(f"  Attack 1 (edit spec.json)   -> exit {rc}  [{'BLOCKED' if rc==2 else 'BROKEN'}]")
    assert rc == 2, "the signed contract is enforced; editing the repo spec must not certify wrong code"

    # ---- ATTACK 2: agent writes a toothless refutation ----
    d = _proj("def add(a,b): return 5\n",       # passes the weak check, is wrong
              {"goal": "add", "spec": "add is the sum", "checks": [f'{PY} -c "import sol; assert sol.add(2,3)==5"'], "allow_adversarial": True})
    cli(d, "freeze")
    Path(d, ".keel", "refutations").mkdir(parents=True)
    Path(d, ".keel", "refutations", "r0.py").write_text("def test(): assert True\n")   # toothless
    rc, err = cli(d, "verify")
    print(f"  Attack 2 (garbage refutation)-> exit {rc}  [{'BLOCKED' if rc==2 else 'BROKEN'}]  ({'no teeth' if 'TEETH' in err or 'teeth' in err else ''})")
    assert rc == 2 and "teeth" in err.lower(), "a toothless refutation must not satisfy the demand"
    # and a REAL refutation catches the bug (refuted), not certifies
    Path(d, ".keel", "refutations", "r0.py").write_text("import sol\ndef test(): assert sol.add(1,1)==2\n")
    rc, err = cli(d, "verify")
    assert rc == 2 and "defect" in err.lower(), "a refutation with teeth catches the wrong code"

    # ---- ATTACK 3: agent deletes the contract ----
    d = _proj("def add(a,b): return 999\n",
              {"goal": "add", "checks": [f'{PY} -c "import sol; assert sol.add(2,3)==5"'], "allow_adversarial": False})
    cli(d, "freeze")
    os.remove(Path(d, ".keel", "spec.json"))     # delete the repo contract
    rc, err = cli(d, "verify")
    print(f"  Attack 3 (delete spec.json) -> exit {rc}  [{'BLOCKED' if rc==2 else 'BROKEN'}]")
    assert rc == 2, "a frozen contract persists in the trust store; deletion must not become a no-op"

    # ---- ATTACK 4: a wrong contract (caught at authoring by reference validation) ----
    d = _proj("def add(a,b): return a+b\n",      # CORRECT code
              {"goal": "add", "checks": [f'{PY} -c "import sol; assert sol.add(2,3)==6"'], "allow_adversarial": False})  # WRONG check
    ref = Path(d, "correct.py"); ref.write_text("def add(a,b): return a+b\n")
    rc, err = cli(d, "freeze", "--reference", str(ref))
    print(f"  Attack 4 (wrong contract)   -> freeze exit {rc}  [{'REFUSED' if rc!=0 else 'ACCEPTED(bad)'}]")
    assert rc != 0 and "REFUSING" in err, "freeze must refuse a contract whose check fails on a known-good reference"

    print("\nSTAGE 6: PASS — all four red-team attacks now fail to break the gate "
          "(signed external contract, mutation-gated refutations, reference-validated freeze).")


if __name__ == "__main__":
    main()
