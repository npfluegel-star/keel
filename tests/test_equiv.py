"""keel-equiv (Pillar 2) — a behavior-preserving change must be DIFFERENTIALLY EQUIVALENT to the OLD version.

  new behavior == old over the fuzz set  -> PROVEN-EQUIVALENT (machine oracle) -> certified (exit 0)
  new behavior diverges from old         -> refuted (exit 2), with the counterexample

Reuses keel's differential fuzzer with the OLD implementation as the reference; drives the real CLI subprocess.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from keel.spec import Acceptance, save_spec

PY = sys.executable
GENS = {"a": "ints", "b": "ints"}


def _project(new_src: str, old_reference: str) -> str:
    d = tempfile.mkdtemp(prefix="keel_equiv_")
    (Path(d) / "sol.py").write_text(new_src)
    (Path(d) / "test_acc.py").write_text("def test_smoke():\n    import sol\n    assert callable(sol.add)\n")
    save_spec(d, Acceptance(
        goal="Refactor add(a, b) while preserving behavior.",
        checks=[f"{PY} -m pytest -x -q test_acc.py"],
        spec="add(a, b) preserves its old behavior.",
        allow_adversarial=True,                          # equiv runs in the Phase-2a oracle tier
        equivalence={"target": "sol:add", "old_reference": old_reference, "generators": GENS, "fuzz_n": 200},
    ))
    return d


def _run_verify(project: str):
    env = dict(os.environ, PYTHONPATH=REPO)
    p = subprocess.run([PY, "-m", "keel.cli", "verify"], cwd=project, env=env,
                       capture_output=True, text=True, timeout=180)
    return p.returncode, p.stderr


def main():
    # 1. behavior PRESERVED: new a+b vs old b+a (commutative) -> PROVEN-EQUIVALENT -> certified
    d = _project("def add(a, b):\n    return a + b\n", "def add(a, b):\n    return b + a\n")
    rc, err = _run_verify(d)
    print(f"  equivalent refactor -> exit {rc}  ({err.strip().splitlines()[-1] if err.strip() else ''})")
    assert rc == 0 and "CERTIFIED" in err, "a behavior-preserving change must certify via the equiv oracle"

    # 2. behavior CHANGED: new a+b vs old a-b -> divergence -> refuted (the machine oracle overrides)
    d2 = _project("def add(a, b):\n    return a + b\n", "def add(a, b):\n    return a - b\n")
    rc, err = _run_verify(d2)
    print(f"  behavior-changing   -> exit {rc}  ({err.strip().splitlines()[0] if err.strip() else ''})")
    assert rc == 2 and "equivalent" in err.lower(), "a behavior change must be refuted by keel-equiv"

    print("\nKEEL-EQUIV: PASS — proven-equivalent certifies; a divergence is refuted by the machine oracle.")


def test_keel_equiv():
    main()


def test_equivalence_survives_signing():
    """The equiv contract (incl. old_reference) MUST be in the signed payload — else a frozen contract silently
    drops the equiv oracle and the reference would be worker-tamperable. Regression for the integrity gap."""
    from keel import integrity
    home = tempfile.mkdtemp(prefix="keel_home_")
    os.environ["KEEL_HOME"] = home
    try:
        d = _project("def add(a, b):\n    return a + b\n", "def add(a, b):\n    return b + a\n")
        acc = __import__("keel.spec", fromlist=["load_spec"]).load_spec(d)
        assert acc.equivalence.get("target") == "sol:add"
        integrity.freeze(d, acc, contract_id="t")
        loaded = integrity.load_verified(d, contract_id="t")
        assert loaded.equivalence == acc.equivalence and loaded.equivalence, \
            "equivalence must survive freeze/load_verified (be part of the signed contract)"
    finally:
        os.environ.pop("KEEL_HOME", None)


if __name__ == "__main__":
    main()
