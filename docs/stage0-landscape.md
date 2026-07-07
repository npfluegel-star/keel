# Stage 0 — Landscape & honest scoping (the gate)

**Verdict: GREEN-LIGHT.** The problem is real, the gap is real, and the hard core is un-gameable grounded
verification — which is LLM-independent and buildable/testable now (no API key needed for the crown).

## The problem, quantified

Long-horizon autonomy dies to **compound reliability**: at 85% per-step accuracy a 10-step task succeeds
end-to-end only ~20% of the time; at 90%, ~35%. More steps → exponentially more failure. So the lever is
not "a smarter model" — it's **catching each step's errors reliably**, which multiplies through.
- https://ancaonuta.medium.com/what-ai-agents-can-actually-run-unsupervised-and-what-they-cant-f7756504d270
- https://www.agentik-os.com/blog/autonomous-coding-agents-complete-guide

## What everyone does today (the gap)

- **Frameworks (OpenHands, Cursor, Claude Code, Codex, Cline):** self-correction = run tests, iterate,
  then a **human review checkpoint**. Verification ≈ "tests pass" (but tests can be wrong or hallucinated)
  + a human. Reliability leans on the human.
- **Nick's cub / Reviewer-v3:** worker→reviewer separation + a looped/independent verify pass — better,
  and it *honestly* refuses to certify on LLM-agreement alone ("corroborated, not certified"). Still
  fundamentally an LLM judging an LLM.
- **Nobody** ships an **un-gameable, execution-anchored** verifier whose verdict a human can trust without
  re-checking — the thing that would actually break the compound-reliability curve.

## Keel's differentiation (the hard core)

A verifier whose verdict **rests on execution, not consensus**: synthesize + run tests, execute, guard the
baseline (nothing that passed now fails), and add adversarial *independent* refuters that try to falsify —
with independence accounting so agreement isn't double-counted. It **catches what a single LLM reviewer
misses** (measured), and emits a **trust ledger** (evidence, not "trust me"). Plus a real reliability
control loop (durable, drift/recovery/convergence) and vague-goal → verifiable-DAG planning cub doesn't do.

Because the crown (grounded verification) is anchored in execution, **it needs no LLM to be tested** — the
executor/refuters are mockable. So the hard, differentiated core is validatable immediately.

## Decision → Stage 1

Proceed. Build the **grounded verifier** first (the crown) and prove — with a labeled set of
{correct, subtly-wrong, hallucinated-done, regression} submissions — that its execution-anchored catch-rate
beats a single-LLM-reviewer baseline and never certifies a wrong submission on agreement alone.

**Live runs need `ANTHROPIC_API_KEY`** (the ToS-sanctioned programmatic path, not subscription). The
verifier's grounded core is testable without it; the executor/planner/refuters wire the real client when a
key is present.
