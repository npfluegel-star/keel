"""quorum — verify autonomous coding work by independent agreement + human intent.

  quorum run <repo_dir> --goal "<task>" [-n 3] [--judges 2]

Autonomous by default: re-derives N independent solutions, has a Claude subagent propose divergence-hunting
scenarios, cross-executes them, and reports a justified verdict (CERTIFIED / ESCALATE / REFUTED) with its
confidence basis. Unresolved divergences are ESCALATED as concrete questions — never silently guessed.
Runs in-session on the subscription (`claude -p`); no API key.
"""

from __future__ import annotations

import argparse
import sys

from quorum import differential, explore, rederive, verdict


def cmd_run(args) -> int:
    task = {"goal": args.goal, "repo_dir": args.repo, "timeout": args.timeout}
    print(f"re-deriving {args.n} independent solutions…", file=sys.stderr)
    cands = [c for c in rederive.rederive(task, n=args.n, claude=args.claude) if c.solved]
    if len(cands) < 2:
        print("quorum: fewer than 2 solvers succeeded — cannot form a quorum.", file=sys.stderr)
        return 2
    print("proposing divergence-hunting scenarios…", file=sys.stderr)
    scenarios = explore.llm_propose(task, [c.dir for c in cands], n=args.scenarios, claude=args.claude)
    if not scenarios:
        print("quorum: no scenarios proposed — supply a probe set for this task.", file=sys.stderr)
        return 2
    v, con, goldens = verdict.run(task, scenarios, cands, answer_fn=None, n_judges=args.judges, claude=args.claude)
    print(f"\nVERDICT: {v.status}   winner={v.winner}\n  {v.reason}\n  basis: {v.basis}")
    if v.questions:
        print(f"  escalated ({len(v.questions)} divergence(s) need your decision):")
        for q in v.questions[:8]:
            print(f"    - {q}")
    return {"CERTIFIED": 0, "ESCALATE": 3, "REFUTED": 1}.get(v.status, 1)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="quorum")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="verify a task by independent agreement")
    r.add_argument("repo", help="starting repo/dir the solvers work in")
    r.add_argument("--goal", required=True)
    r.add_argument("-n", type=int, default=3, help="number of independent solvers")
    r.add_argument("--scenarios", type=int, default=12)
    r.add_argument("--judges", type=int, default=0)
    r.add_argument("--timeout", type=int, default=300)
    r.add_argument("--claude", default="claude")
    args = p.parse_args(argv)
    return {"run": cmd_run}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
