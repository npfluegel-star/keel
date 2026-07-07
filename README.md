# Keel — an execution-grounded verification gate for Claude Code

Claude Code writes the code and iterates — it's great at that. But it still decides *"done"* on its own
say-so. **Keel is the plugin that doesn't let it.** A `Stop` hook refuses to let Claude Code finish a
coding task until execution *certifies* it: the acceptance tests pass, the baseline hasn't regressed, and
no adversarial refuter can produce a runnable failing counterexample. The verdict is an **exit code, not
an opinion.**

Completes the throughline: Cloak (trust a computation you didn't run) → Veil/TEE (trust an execution you
didn't see) → **Keel (trust autonomous work you didn't verify).**

## Why it's not just "run tests in a hook"

- **Un-gameable, not corroborated.** Reviewer-LLMs form opinions; Keel's adversarial refuter can only fail
  your work by *manufacturing a test that actually fails*. Certified, not corroborated.
- **A gate, not an agent.** Keel never owns the loop or writes the code — Claude Code does. Keel only
  gates "done." (Explicit non-goal: no orchestration engine.)
- **Ships on your subscription.** It runs in-session as a plugin — ToS-clean, **no API key**.

## How it works

```
/keel <vague goal>     →  writes .keel/spec.json  (an execution-checkable contract for the goal)
  … Claude Code works the task normally …
Stop hook → `keel verify`:
    baseline-guard  +  acceptance checks  +  adversarial refutation
    ├─ not done → exit 2, feed the failing evidence back → Claude Code keeps working
    └─ done     → exit 0 → allowed to stop; evidence appended to .keel/ledger.jsonl
```

That block-until-certified loop *is* the reliability control loop — convergence, drift-catching, and (via
`.keel/` state + background Claude Code) long-horizon resume — without Keel ever orchestrating anything.

## Layout

```
.claude-plugin/plugin.json   plugin manifest        keel/verifier.py   the crown: grounded verdict
hooks/hooks.json             Stop → keel verify      keel/cli.py        `keel verify` (the hook) + init/plan
skills/keel/SKILL.md         /keel planner           keel/spec.py       executable Acceptance contract
agents/keel-refuter.md       adversarial refuter     keel/ledger.py     .keel/ledger.jsonl evidence trail
bin/keel                     launcher                keel/exec.py       run cmd → verdict is an exit code
```

## Status

- **Stage 0** — scoping ([`docs/stage0-landscape.md`](docs/stage0-landscape.md)): the wall is *compound
  reliability*; the field's answer is "tests + a human checkpoint"; Keel's edge is an un-gameable gate.
- **Stage 1** — grounded verifier (crown) **DONE + tested**: 4/4 labeled verdicts; catches 3/3 wrong where
  a self-report reviewer catches 0/3; adversarial refutation catches a submission passing a weak test.
- **Stage 2** — the gate **DONE + tested**: the `Stop`-hook contract blocks a false "done" with evidence,
  certifies real completion, records a durable ledger. (`tests/`, no API key.)
- **Stage 3** — the planner **DONE + tested**: vague goal → `.keel/spec.json`, but it grounds its own
  contract in execution — a check is kept only if it's **red now** (fails on the unbuilt code); trivial
  always-green checks are rejected. red-now → green-when-done is the whole contract. (`tests/`, no key.)
- **Stage 4** — adversarial refutation + durable resume **DONE + tested**: the gate won't certify
  grounded-passing work until an in-session refuter has written counterexample tests to
  `.keel/refutations/`; it runs them (key-free) and blocks on a real defect. The contract, ledger, and
  verdict survive a killed session — separate `keel verify` processes keep enforcing the same spec.
  (`tests/test_stage4.py`, no key.)
- **Stage 5** — the eval **DONE**: across labeled tasks, **Keel catches 6/6 false-"done"s (naive
  trust-the-agent 0/6) with 0 false blocks** — and one is caught only by adversarial refutation, which the
  weak acceptance test missed. Reproducible: `python -m keel.eval` → [`docs/eval.md`](docs/eval.md).

**Install it and try it live: [`INSTALL.md`](INSTALL.md)** (session-scoped `claude --plugin-dir` or a
persistent dev install; a 60-second demo in [`examples/demo`](examples/demo)).

## Not cub

cub is autonomous orchestration that *corroborates* its own work (LLM reviewers) and is ToS-paused. Keel is
an execution-grounded certification **gate** that refuses to trust Claude Code's work until a counterexample
can't be produced — different mechanism (execution vs consensus), different category (gate vs engine),
different status (ships on the subscription vs blocked).
