# Keel — a trusted, long-horizon, self-verifying autonomous coding agent

You give a vague coding goal; Keel plans it, executes it over hours, and returns a **verified**
result with an evidence ledger you can trust — because every "done" rests on **execution, not an
LLM's word**. Completes the throughline: Cloak (trust a computation you didn't run) → Veil/TEE
(trust an execution you didn't see) → **Keel (trust autonomous work you didn't verify).**

## The hard core (not prompting)

The LLM writes code and proposes plans; the trust comes from **systems**:

- **`keel/verifier.py`** — the crown. A subtask is done iff (1) its acceptance checks run green,
  (2) the baseline still passes (no regression), and (3) no *independent* adversarial refuter can
  produce a **runnable failing counterexample**. The verdict is an exit code, not a consensus.
- **`keel/controller.py`** *(Stage 3)* — durable long-horizon control loop: checkpoint, drift
  detection, failure recovery, convergence.
- **`keel/planner.py`** *(Stage 2)* — vague goal → a verifiable task DAG with executable
  acceptance criteria.
- **`keel/ledger.py`** — the trust artifact: per-subtask verdict + evidence.

## Status

- **Stage 0** — landscape + honest scoping ([`docs/stage0-landscape.md`](docs/stage0-landscape.md)):
  the wall is *compound reliability* (85%/step → ~20% end-to-end over 10 steps); the field's answer
  is "run tests + human checkpoints"; Keel's edge is an **un-gameable** verifier. GREEN-LIGHT.
- **Stage 1** — grounded verifier **DONE + tested**: on labeled submissions it gets 4/4 verdicts
  right and catches 3/3 wrong where a self-report reviewer catches 0/3; adversarial refutation
  catches a submission that passes its weak test but is wrong. (`tests/test_verifier.py`, no API key.)

Live agent runs (executor / planner / real refuters writing code) need `ANTHROPIC_API_KEY` — the
ToS-sanctioned programmatic path, not a Max subscription. The grounded core is validated without it.
