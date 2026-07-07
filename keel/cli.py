"""keel CLI.

`keel verify` is the linchpin: it's what the Claude Code `Stop` hook runs. It reads the task contract
from `.keel/spec.json`, runs the grounded verifier, appends evidence to the ledger, and — this is the
whole trick — **exits 2 with the failing evidence on stderr when the work isn't actually done**, which
Claude Code feeds back to the model so it keeps working. Exit 0 = certified, the agent may stop.

`keel init` writes a spec by hand (used in tests / manual setup). `keel plan` (Stage 3) will synthesize
the spec from a vague goal via the in-session model.
"""

from __future__ import annotations

import argparse
import os
import sys


def cmd_verify(_args) -> int:
    project = os.getcwd()
    from keel.spec import load_spec, spec_path
    from keel.verifier import verify
    from keel import ledger

    if not os.path.exists(spec_path(project)):
        return 0  # no Keel contract here → nothing to gate; let the agent stop

    acc = load_spec(project)
    # The pure gate runs execution-grounded checks only (no key). Adversarial refutation is added by the
    # in-session refuter subagent (Stage 4); when an LLM is wired, pass llm=..., n_refuters=N.
    verdict = verify(project, acc, llm=None, n_refuters=0)
    ledger.append(project, verdict)

    if verdict.passed:
        print("keel: certified — every grounded check passed. OK to stop.", file=sys.stderr)
        return 0

    failing = [e for e in verdict.evidence if not e.passed]
    out = [f"keel: NOT DONE — {verdict.reason}.", "The task is not complete. Failing checks:"]
    for e in failing:
        out.append(f"  • [{e.kind}] {e.name}")
        if e.detail.strip():
            out.append("    " + e.detail.strip().replace("\n", "\n    "))
    out.append("Fix these and continue — do not stop until `keel verify` passes.")
    print("\n".join(out), file=sys.stderr)
    return 2


def cmd_init(args) -> int:
    from keel.spec import Acceptance, save_spec
    acc = Acceptance(
        goal=args.goal or "",
        checks=args.check or [],
        baseline_cmd=args.baseline or "",
        spec=args.spec or "",
    )
    path = save_spec(os.getcwd(), acc)
    print(f"wrote {path}", file=sys.stderr)
    if not args.no_validate and acc.checks:
        from keel.planner import validate_contract
        rep = validate_contract(os.getcwd(), acc)
        if acc.baseline_cmd and not rep.baseline_ok:
            print("  ⚠ baseline does not pass on the current code — fix the repo before gating.", file=sys.stderr)
        for cmd, why in rep.rejected:
            print(f"  ⚠ weak check ({why}): {cmd}", file=sys.stderr)
        print(f"  {len(rep.kept)}/{len(acc.checks)} checks are execution-checkable (red now → green when done).",
              file=sys.stderr)
    return 0


def cmd_plan(args) -> int:
    from keel.planner import plan
    from keel.llm import AnthropicLLM
    acc, rep = plan(args.goal, os.getcwd(), AnthropicLLM())
    for cmd, why in rep.rejected:
        print(f"  dropped weak check ({why}): {cmd}", file=sys.stderr)
    print(f"keel plan: wrote .keel/spec.json — {len(acc.checks)} execution-validated criteria "
          f"(baseline_ok={rep.baseline_ok}).", file=sys.stderr)
    return 0 if acc.checks else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="keel", description="Execution-grounded verification gate for coding agents.")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("verify", help="run the grounded gate (the Stop-hook command); exit 2 if not done")

    pi = sub.add_parser("init", help="write a .keel/spec.json contract by hand")
    pi.add_argument("--goal")
    pi.add_argument("--check", action="append", help="an acceptance command that must succeed (repeatable)")
    pi.add_argument("--baseline", help="the pre-existing suite command that must not regress")
    pi.add_argument("--spec", help="natural-language spec (drives adversarial refutation)")
    pi.add_argument("--no-validate", action="store_true", help="skip the execution grounding of the contract")

    pp = sub.add_parser("plan", help="(Stage 3) synthesize + execution-validate a spec from a vague goal")
    pp.add_argument("goal")

    args = p.parse_args(argv)
    return {"verify": cmd_verify, "init": cmd_init, "plan": cmd_plan}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
