"""S0 scoreboard — the substrate on a real task.

Produces N independent solutions to `slugify` (edge-case-rich, so independent solvers diverge) and captures
each one's observable behavior on a set of scenarios. Proves: re-derivation yields candidates + behavior is
captured and comparable. (The consensus/divergence analysis is S1 — but you can already see it here.)
"""

import base64
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quorum import behavior, rederive

GOAL = ("Implement a function `slugify(text)` in a file `slug.py` that converts an arbitrary string into a "
        "URL slug: lowercase, words separated by single hyphens, no leading/trailing hyphens. Return a str.")

SCENARIOS = ["Hello World!", "  Multiple   Spaces  ", "Café Münchén", "already-a-slug", "",
             "C++ & Python 3.11", "___under___scores___"]


def scn(text):
    b = base64.b64encode(text.encode()).decode()
    return (f'python3 -c "import base64,slug; '
            f"print(repr(slug.slugify(base64.b64decode('{b}').decode())))\"")


def main():
    task_dir = tempfile.mkdtemp(prefix="quorum_task_")
    Path(task_dir, "slug.py").write_text("def slugify(text):\n    raise NotImplementedError\n")
    print(f"task: slugify  (starting repo: {task_dir})\nspawning 3 independent solvers…\n")

    cands = rederive.rederive({"goal": GOAL, "repo_dir": task_dir, "timeout": 240}, n=3)
    for c in cands:
        print(f"  {c.id}: solved={c.solved}  ({c.variation[:40]}…)  dir={c.dir}")

    print("\nbehavior on each scenario (▲ = candidates disagree):")
    for text in SCENARIOS:
        behs = [behavior.capture(c.dir, scn(text)) for c in cands]
        keys = {b.key() for b in behs}
        flag = "▲" if len(keys) > 1 else " "
        outs = " | ".join(b.stdout.strip() or f"ERR{b.exit_code}" for b in behs)
        print(f"  {flag} {text!r:28} -> {outs}")

    print("\nS0: substrate works — N independent candidates produced, observable behavior captured + "
          "comparable. Divergences (▲) are the raw material for S1 consensus + S2 human questions.")


if __name__ == "__main__":
    main()
