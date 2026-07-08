"""Layer 1 — isolation. The authoritative external runner.

The in-session hook shares the agent's domain, so it's tamper-EVIDENT, not tamper-PROOF: the agent can run
`keel freeze`, hijack `$KEEL_HOME`, or PATH-shim `python3` (red-team 5A/5B/5D). This runner is meant to run
in CI / a container where the agent has ZERO write access to the trust store, the key, or the toolchain. It:
  1. takes a CLEAN checkout of the agent's *committed* code (git archive — no uncommitted tampering),
  2. loads the SIGNED contract from a protected `$KEEL_HOME` the agent can't set,
  3. runs the gate with a SANITIZED env — a pinned interpreter dir on PATH, so a repo-local `python3` shim
     isn't found, and the agent's env vars (incl. KEEL_HOME) can't leak in.
Under those conditions 5A/5B/5D are closed by construction. See docs/threat-model.md.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import tempfile


def clean_checkout(agent_repo: str, ref: str = "HEAD") -> str:
    work = tempfile.mkdtemp(prefix="keel_ci_")
    p = subprocess.run(f"git -C {agent_repo!r} archive {ref} | tar -x -C {work!r}",
                       shell=True, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("clean checkout failed (is it a git repo with a commit?): " + p.stderr[:200])
    return work


@contextlib.contextmanager
def _sanitized_env(trust_home: str, interpreter: str):
    saved = dict(os.environ)
    interp_dir = os.path.dirname(os.path.abspath(interpreter))
    env = {
        "HOME": saved.get("HOME", "/tmp"),
        "LANG": saved.get("LANG", "C.UTF-8"),
        "PATH": f"{interp_dir}:/usr/bin:/bin",          # pinned toolchain; no agent PATH, no repo shim
        "KEEL_HOME": trust_home,                         # protected trust store; agent can't override
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def ci_verify(agent_repo: str, trust_home: str, contract_id: str, ref: str = "HEAD",
              interpreter: str = None) -> dict:
    """Authoritative verdict. `trust_home` + `contract_id` locate the principal's signed contract."""
    from keel.gate import run_gate, load_active_contract
    from keel.integrity import ContractError

    interpreter = interpreter or sys.executable
    work = clean_checkout(agent_repo, ref)
    cwd = os.getcwd()
    with _sanitized_env(trust_home, interpreter):
        os.chdir(work)
        try:
            acc, source = load_active_contract(work, contract_id)
        except ContractError as e:
            return {"status": "tampered", "reason": str(e), "authoritative": True}
        finally:
            os.chdir(cwd)
        if acc is None:
            return {"status": "no_contract", "reason": "no signed contract for this id", "authoritative": True}
        os.chdir(work)
        try:
            res = run_gate(work, acc)
        finally:
            os.chdir(cwd)
    return {"status": res.status, "reason": f"[signed/{source}] {res.reason}", "authoritative": True,
            "certified": res.status == "certified"}
