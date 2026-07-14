---
name: keel
description: Use when the user gives a vague coding goal they want done and TRUSTED. Turns the goal into an execution-checkable contract (.keel/spec.json) so the Keel Stop-hook can gate "done" on real tests, not the agent's say-so.
---

# Keel — plan a vague goal into a verifiable contract

When the user hands you a vague coding goal ("add X", "make Y work", "build Z") and wants it done
*reliably*, don't just start coding. First turn the goal into a **contract Keel can enforce**, so you
literally cannot declare the task done until execution proves it.

## Steps

1. **Clarify only if a wrong assumption is expensive.** Ask at most one question, and only when getting
   it wrong would waste real work. Otherwise state your assumption and proceed.

2. **Write the contract to `.keel/spec.json`** in the project root, via:
   ```
   keel init --goal "<the goal>" \
             --spec "<precise natural-language spec: what correct behavior IS>" \
             --baseline "<command that runs the pre-existing test suite, e.g. 'python -m pytest -q'>" \
             --check "<a command that must pass for this goal to be done, e.g. 'python -m pytest tests/test_feature.py -q'>"
   ```
   Every `--check` must be **executable** (a command whose exit code decides pass/fail). If a needed
   check doesn't exist yet, your first job is to write that test — the contract comes before the code.
   The `--check` set must **cover** the goal: if all checks pass, the goal is genuinely met.

   **Each check must be RED right now** — it must fail on the current, unbuilt code, proving it tests
   behavior that doesn't exist yet. `keel init` runs your checks and warns about any that already pass
   ("covers nothing"). A check that's green before you start the work is worthless. Red now → green
   when done is the whole contract.

3. **Do the work.** Implement against the contract in the normal Claude Code loop.

4. **Let the gate certify it.** When you try to finish, the Keel `Stop` hook runs `keel verify`. If any
   check fails, the baseline regressed, or an adversarial refuter produces a failing counterexample, it
   blocks with the evidence and you keep going. You are done only when `keel verify` passes — and the
   result carries an evidence ledger in `.keel/ledger.jsonl`.

5. **Clear Nick's Standard (if the contract opts in).** If the contract carries a `standard` field,
   `keel verify` will not certify until the work also clears Nick's Standard — his taste (FLOOR: no
   half-measures, AI slop, unproven "it works", wrong approach) and ambition (CEILING: frontier moves he
   under-executes, esp. wider fan-out). The gate is LLM-free, so it judges this by **artifact**:
   - When `keel verify` reports **`need_standard`**, spawn the **`keel-standard`** subagent. It runs
     `/Users/nick/ambient/bin/standard`, judges the current work against the FLOOR + CEILING, and writes
     `.keel/standard.json`. Then run `keel verify` again.
   - When it reports **`below_standard`**, the subagent found a genuine redline (or a severe go-bigger
     gap): fix the work to Nick's bar — don't ship the safe/small version, and don't delete the artifact —
     then re-judge and re-verify.
   - Editing any source file after a judgment makes `.keel/standard.json` **stale**; the gate will ask for
     a fresh judgment, so run the subagent again after changes.

The point: "done" is not your judgment call. It's an exit code — and it now encodes Nick's taste, not
just "it runs".
