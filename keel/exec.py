"""Run commands in a repo and capture the result. This is the ground truth: a check's verdict is
an exit code, not an opinion."""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass


@dataclass
class RunResult:
    cmd: str
    ok: bool
    exit_code: int
    stdout: str
    stderr: str
    seconds: float

    @property
    def tail(self) -> str:
        out = (self.stdout + self.stderr).strip().splitlines()
        return "\n".join(out[-12:])


def run(repo_dir: str, cmd: str, timeout: int = 120) -> RunResult:
    t = time.time()
    # Never trust cached bytecode: source files change fast (mutation testing, an agent iterating), and a
    # stale .pyc keyed to the same wall-clock second would run old code. Always recompile from source.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    try:
        p = subprocess.run(cmd, shell=True, cwd=repo_dir, capture_output=True, text=True, timeout=timeout, env=env)
        return RunResult(cmd, p.returncode == 0, p.returncode, p.stdout, p.stderr, round(time.time() - t, 2))
    except subprocess.TimeoutExpired as e:
        return RunResult(cmd, False, -1, e.stdout or "", f"timed out after {timeout}s", round(time.time() - t, 2))
    except Exception as e:  # noqa: BLE001
        return RunResult(cmd, False, -2, "", str(e)[:400], round(time.time() - t, 2))
