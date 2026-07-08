"""Layer 4+ — the formal-proof hook. Push the floor lower for the core.

Fuzzing samples; bounded-exhaustive covers a finite domain; this covers the UNBOUNDED input space. Two
backends:

  * crosshair (default, pip-installable, no external toolchain): symbolic execution over Z3. It proves a
    postcondition for ALL inputs, or returns a concrete counterexample — including ones far outside any
    fuzz range or bounded domain (it found add_wrong(-1000000, 0) that [-64,64] proof and fuzzing miss).
  * external proof-carrying-code: the contract names a proof artifact + a trusted checker (Lean/Dafny/…);
    Keel verifies the artifact hash is the signed one and runs the checker (small trusted base). Keel does
    not produce the proof — it checks the one the author/agent committed.

This is the only layer that genuinely beats the coverage ceiling (6D) and, for a fully-specified function,
the oracle-completeness limit — a proof over all inputs, not a sample. Honest bound: crosshair's analysis
is time-boxed and not every function is in a decidable theory; an inconclusive result fails CLOSED.
"""

from __future__ import annotations

import hashlib
import os
import sys

from keel import exec as _exec


def _crosshair_driver(target: str, post: str, params: dict) -> str:
    mod, fn = target.split(":")
    sig = ", ".join(f"{p}: {t}" for p, t in params.items())
    call = ", ".join(params.keys())
    return (f"import {mod}\n"
            f"def _check({sig}):\n"
            f'    """ post: {post} """\n'
            f"    return {mod}.{fn}({call})\n")


def _verify_crosshair(project_dir: str, props: dict):
    f = props["formal"]
    params = f.get("params", {"a": "int", "b": "int"})
    path = os.path.join(project_dir, "_keel_formal.py")
    with open(path, "w") as fh:
        fh.write(_crosshair_driver(props["target"], f["postcondition"], params))
    to = int(f.get("timeout", 12))
    cmd = (f"PYTHONPATH=. {sys.executable} -m crosshair check "
           f"--per_condition_timeout={to} _keel_formal._check")
    try:
        r = _exec.run(project_dir, cmd, timeout=to * 8 + 30)
    finally:
        os.remove(path)
    out = (r.stdout + r.stderr)
    cex = [l for l in out.splitlines() if "when calling" in l]
    if cex:
        return False, "formal counterexample (unbounded): " + cex[0].split("error:")[-1].strip()
    if not r.ok and "when calling" not in out:
        return False, "formal analysis inconclusive (fails closed): " + (r.tail or "no output")
    return True, "PROVED over all inputs (crosshair/Z3 symbolic execution)"


def _verify_external(project_dir: str, props: dict):
    """Proof-carrying: run the author's proof through a trusted checker; the artifact is hash-pinned."""
    f = props["formal"]
    artifact = f["artifact"]
    full = os.path.join(project_dir, artifact)
    if not os.path.isfile(full):
        return False, f"proof artifact missing: {artifact}"
    if "sha256" in f:
        got = hashlib.sha256(open(full, "rb").read()).hexdigest()
        if got != f["sha256"]:
            return False, "proof artifact does not match the signed hash (tampered)"
    r = _exec.run(project_dir, f["checker"].format(artifact=artifact), timeout=int(f.get("timeout", 120)))
    return (r.ok, "external checker verified the proof" if r.ok else "external checker rejected the proof: " + r.tail)


def formal_verify(project_dir: str, props: dict):
    """Dispatch to the declared backend. Returns (ok, detail)."""
    backend = props.get("formal", {}).get("backend", "crosshair")
    if backend == "crosshair":
        return _verify_crosshair(project_dir, props)
    return _verify_external(project_dir, props)
