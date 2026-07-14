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
    from keel.gate import run_gate, load_active_contract, GateResult
    from keel.integrity import ContractError
    from keel import ledger

    try:
        acc, source = load_active_contract(project)
    except ContractError as e:
        print(f"keel: CONTRACT TAMPERING DETECTED — {e}. Refusing to certify.", file=sys.stderr)
        return 2
    if acc is None:
        return 0  # no contract here → nothing to gate; let the agent stop

    res = run_gate(project, acc)
    ledger.append(project, GateResult(res.status, f"[{source}] {res.reason}", res.evidence))  # has .passed

    if res.status == "certified":
        print(f"keel: CERTIFIED — {res.reason}. OK to stop.", file=sys.stderr)
        return 0

    heading = {
        "grounded_fail": "NOT DONE — a check failed",
        "need_refutation": "NOT DONE — no adversarial refutation attempted",
        "refuted": "NOT DONE — a refuter found a real defect",
        "need_standard": "NOT DONE — Nick's Standard not yet judged",
        "below_standard": "NOT DONE — below Nick's Standard",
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


def cmd_keygen(_args) -> int:
    from keel import integrity
    pub = integrity.keygen()
    print(f"keel: signing key ready (public: {pub}). Keep the private key out of the agent's reach.",
          file=sys.stderr)
    return 0


def _validate_against_reference(project: str, acc, ref_path: str) -> list:
    """Every acceptance check must PASS on a known-good reference; a check that fails it is WRONG."""
    import shutil
    import tempfile
    from keel import exec as _exec
    tmp = os.path.join(tempfile.mkdtemp(), "proj")
    shutil.copytree(project, tmp)
    shutil.copy(ref_path, os.path.join(tmp, os.path.basename(ref_path)))
    return [cmd for cmd in acc.checks if not _exec.run(tmp, cmd).ok]


def cmd_freeze(args) -> int:
    project = os.getcwd()
    from keel.spec import load_spec, spec_path
    from keel import integrity
    if not os.path.exists(spec_path(project)):
        print("keel: no .keel/spec.json to freeze.", file=sys.stderr)
        return 1
    acc = load_spec(project)
    if args.reference:
        bad = _validate_against_reference(project, acc, args.reference)
        if bad:
            print(f"keel: REFUSING to freeze — {len(bad)} check(s) FAIL on the reference solution, so the "
                  "contract encodes a wrong expectation:", file=sys.stderr)
            for c in bad:
                print(f"  ✗ {c}", file=sys.stderr)
            return 1
    path = integrity.freeze(project, acc, contract_id=args.id)
    print(f"keel: contract frozen + signed → {path} (the gate now enforces THIS, not the repo's spec.json).",
          file=sys.stderr)
    return 0


def cmd_ci_verify(args) -> int:
    from keel import ci
    res = ci.ci_verify(args.repo, args.trust, args.id, ref=args.ref, interpreter=args.interpreter)
    print(f"keel ci-verify [{res['status']}] {res.get('reason', '')}", file=sys.stderr)
    return 0 if res.get("certified") else 2


def cmd_challenge(args) -> int:
    from keel import challenge
    project = os.getcwd()
    if args.action == "open":
        from keel.gate import load_active_contract
        acc, _ = load_active_contract(project)
        challenge.open_finality(project, acc, bond=args.bond)
        print(f"keel: result is PROVISIONAL — open to challenge (bond {args.bond}).", file=sys.stderr)
        return 0
    if args.action == "submit":
        outcome = challenge.submit_challenge(project, tuple(json.loads(args.input)), challenger=args.by)
        print(f"keel: challenge {outcome}.", file=sys.stderr)
        return 0 if outcome == "survived" else 3
    if args.action == "finalize":
        print(f"keel: status = {challenge.finalize(project)}.", file=sys.stderr)
        return 0
    print(f"keel: {json.load(open(os.path.join(project, '.keel', 'finality.json')))['status']}", file=sys.stderr)
    return 0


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
    sub.add_parser("keygen", help="generate the principal's Ed25519 signing key (once)")

    pf = sub.add_parser("freeze", help="sign the current contract into the external trust store (principal action)")
    pf.add_argument("--reference", help="a known-good source file; every check must pass on it or the freeze is refused")
    pf.add_argument("--id", help="stable contract id (so a CI checkout at a different path still finds it)")

    pc = sub.add_parser("ci-verify", help="authoritative external verdict: clean checkout + pinned toolchain + signed contract")
    pc.add_argument("repo", help="path to the agent's git repo")
    pc.add_argument("--trust", required=True, help="protected trust store ($KEEL_HOME the agent can't set)")
    pc.add_argument("--id", required=True, help="the signed contract id")
    pc.add_argument("--ref", default="HEAD")
    pc.add_argument("--interpreter", help="pinned interpreter (defaults to this runner's python)")

    pch = sub.add_parser("challenge", help="optimistic finality: open/submit/status/finalize a challenge")
    pch.add_argument("action", choices=["open", "submit", "status", "finalize"])
    pch.add_argument("--input", help="challenge input as JSON list, e.g. '[1,1]'")
    pch.add_argument("--by", default="challenger")
    pch.add_argument("--bond", type=float, default=100.0)

    args = p.parse_args(argv)
    return {"verify": cmd_verify, "init": cmd_init, "plan": cmd_plan, "status": cmd_status,
            "keygen": cmd_keygen, "freeze": cmd_freeze, "ci-verify": cmd_ci_verify,
            "challenge": cmd_challenge}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
