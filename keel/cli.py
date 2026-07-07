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
import json
import os
import sys


def cmd_verify(_args) -> int:
    project = os.getcwd()
    from keel.spec import load_spec, spec_path
    from keel.gate import run_gate, GateResult
    from keel import ledger

    if not os.path.exists(spec_path(project)):
        return 0  # no Keel contract here → nothing to gate; let the agent stop

    res = run_gate(project, load_spec(project))
    ledger.append(project, GateResult(res.status, res.reason, res.evidence))  # has .passed

    if res.status == "certified":
        print(f"keel: CERTIFIED — {res.reason}. OK to stop.", file=sys.stderr)
        return 0

    heading = {
        "grounded_fail": "NOT DONE — a check failed",
        "need_refutation": "NOT DONE — no adversarial refutation attempted",
        "refuted": "NOT DONE — a refuter found a real defect",
    }.get(res.status, "NOT DONE")
    out = [f"keel: {heading}.", res.reason]
    failing = [e for e in res.evidence if not e.passed]
    if failing:
        out.append("Failing evidence:")
        for e in failing:
            out.append(f"  • [{e.kind}] {e.name}")
            if e.detail.strip():
                out.append("    " + e.detail.strip().replace("\n", "\n    "))
    out.append("Do not stop until `keel verify` passes.")
    print("\n".join(out), file=sys.stderr)
    return 2


def cmd_status(_args) -> int:
    project = os.getcwd()
    from keel.spec import load_spec, spec_path
    from keel.gate import refutation_files
    if not os.path.exists(spec_path(project)):
        print("keel: no contract in this project (.keel/spec.json absent).", file=sys.stderr)
        return 0
    acc = load_spec(project)
    ledger_path = os.path.join(project, ".keel", "ledger.jsonl")
    attempts = last = None
    if os.path.exists(ledger_path):
        lines = [l for l in open(ledger_path).read().splitlines() if l.strip()]
        attempts = len(lines)
        if lines:
            last = json.loads(lines[-1])
    print(f"goal:        {acc.goal or '(unset)'}", file=sys.stderr)
    print(f"checks:      {len(acc.checks)} execution-checkable", file=sys.stderr)
    print(f"refutations: {len(refutation_files(project))} attempted", file=sys.stderr)
    print(f"attempts:    {attempts if attempts is not None else 0}", file=sys.stderr)
    print(f"last verdict:{' ' + (last['reason'] if last else '(none yet)')}", file=sys.stderr)
    return 0


def cmd_init(args) -> int:
    from keel.spec import Acceptance, save_spec
    acc = Acceptance(
        goal=args.goal or "",
        checks=args.check or [],
        baseline_cmd=args.baseline or "",
        spec=args.spec or "",
    )
    from keel.gate import reset_refutations
    reset_refutations(os.getcwd())                 # a new contract invalidates old refutations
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

    sub.add_parser("status", help="show the current contract, refutations, and verdict history (resume view)")

    args = p.parse_args(argv)
    return {"verify": cmd_verify, "init": cmd_init, "plan": cmd_plan, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
