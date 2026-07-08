"""S1 scoreboard — the trunk on a real, AMBIGUOUS task.

`truncate(text, n)` is deliberately under-specified: does n include the ellipsis? cut on a word boundary?
"…" or "..."? Independent solvers will genuinely diverge — and Quorum surfaces the exact scenarios where
they do, with no human-authored oracle. Those divergences are the questions S2 will ask the human.
"""

import base64
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quorum import differential, explore, rederive

GOAL = ("Implement a function `truncate(text, n)` in a file `tr.py` that shortens `text` so it is at most "
        "`n` characters long, adding an ellipsis if it had to shorten. Return a str.")

# (text, n) scenarios that probe the ambiguities
CASES = [("Hello, world!", 8), ("Hi", 8), ("Hello, world!", 5), ("abcdef", 6), ("abcdefg", 6),
         ("The quick brown fox", 10), ("edge", 1), ("edge", 3), ("", 5)]


def scn(text, n):
    b = base64.b64encode(text.encode()).decode()
    return (f'python3 -c "import base64,tr; '
            f"print(repr(tr.truncate(base64.b64decode('{b}').decode(), {n})))\"")


def main():
    task_dir = tempfile.mkdtemp(prefix="quorum_tr_")
    Path(task_dir, "tr.py").write_text("def truncate(text, n):\n    raise NotImplementedError\n")
    print("task: truncate(text, n)  — deliberately ambiguous\nspawning 3 independent solvers…\n")

    cands = rederive.rederive({"goal": GOAL, "repo_dir": task_dir, "timeout": 240}, n=3)
    cands = [c for c in cands if c.solved]
    print("  solved: " + ", ".join(c.id for c in cands) + "\n")

    scenarios = [scn(t, n) for t, n in CASES]
    results = differential.cross_execute(cands, scenarios)
    con = differential.analyze(cands, results)

    print(f"consensus: {len(con.agreed)}/{len(results)} scenarios agreed   |   "
          f"agreement " + ", ".join(f"{c}={v:.2f}" for c, v in con.ranked_candidates))
    print("\n(text, n)                     candidate outputs        ▲=divergence (a question for S2)")
    for (t, n), r in zip(CASES, results):
        outs = " | ".join(r.behaviors[c.id].stdout.strip() or "ERR" for c in cands)
        flag = "▲" if not r.agreed else " "
        print(f"  {flag} {(t, n)!s:26} {outs}")

    div = explore.rank_divergences(con)
    print(f"\nS1: PASS — {len(div)} divergence witness(es) found on a real task with NO oracle. Each ▲ is a "
          "genuine intent ambiguity the independent quorum couldn't resolve — exactly what S2 asks the human.")


if __name__ == "__main__":
    main()
