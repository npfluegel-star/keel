"""Pillar 1 (trunk) — independent re-derivation.

Spawn N Claude Code solvers, each on its own isolated copy of the task, with a different approach hint so
they fail *differently*. Their agreement becomes the emergent oracle; their divergence becomes a witness to
escalate. Runs in-session on the subscription (`claude -p`) — no API key.

A Task is just {goal, repo_dir}: repo_dir is the starting state (a stub, or a real repo to modify). The
candidate dir after the solver runs IS the solution — no formal spec required.
"""

from __future__ import annotations

import concurrent.futures
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

# Approach hints that push solvers toward genuinely different implementations (diversity => meaningful
# agreement). Correlated model bias is the residual (S5); diverse *models* help when a key is available.
VARIATIONS = [
    "Implement it directly and simply.",
    "Think test-first: enumerate the edge cases explicitly, then implement to cover them.",
    "Use a different internal approach than the most obvious one.",
    "Be rigorous about boundary conditions, empty/degenerate inputs, and unusual data.",
    "Prioritize matching a careful reading of the spec's wording exactly.",
]


@dataclass
class Candidate:
    id: str
    dir: str
    variation: str
    solved: bool          # the solver process exited cleanly
    log: str = ""


def _copy_task(repo_dir: str, dest: str) -> None:
    for item in os.listdir(repo_dir):
        if item in (".git", ".venv", "__pycache__"):
            continue
        src, dst = os.path.join(repo_dir, item), os.path.join(dest, item)
        shutil.copytree(src, dst) if os.path.isdir(src) else shutil.copy2(src, dst)


def _solve(task: dict, i: int, variation: str, model: str | None, claude: str) -> Candidate:
    cdir = tempfile.mkdtemp(prefix=f"quorum_cand{i}_")
    _copy_task(task["repo_dir"], cdir)
    prompt = f"{task['goal']}\n\n{variation}\n\nWhen the task is complete, stop."
    cmd = [claude, "-p", prompt, "--permission-mode", "acceptEdits", "--output-format", "text"]
    if model:
        cmd += ["--model", model]
    try:
        r = subprocess.run(cmd, cwd=cdir, capture_output=True, text=True, timeout=task.get("timeout", 300))
        return Candidate(f"cand{i}", cdir, variation, r.returncode == 0, (r.stdout or "")[-500:])
    except subprocess.TimeoutExpired:
        return Candidate(f"cand{i}", cdir, variation, False, "timeout")


def rederive(task: dict, n: int = 3, models: list | None = None, claude: str = "claude") -> list:
    """Produce n independent candidate solutions. Returns a list of Candidate. Runs the solvers concurrently."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=n) as ex:
        futs = [ex.submit(_solve, task, i, VARIATIONS[i % len(VARIATIONS)],
                          (models[i % len(models)] if models else None), claude)
                for i in range(n)]
        return [f.result() for f in futs]
