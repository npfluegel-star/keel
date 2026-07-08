# Pillar composition — real-workload test

**Status: draft finding.** A one-off experiment, not a production change. No pillar module, the
leaf verifier, or the gate integration was modified. Harness scripts live in
`scripts/pillar_composition_test.py` (S1/S2/S4) and `scripts/pillar_composition_judge_leaf.py`
(S3 + leaf + comparison).

## The question

Quorum's 4-pillar model is wired into the gate structurally, but the adversarial pillars weren't
enforcing anything. The open question: **is there a real workload where the full composition
(S1 rederive → S2 elicit → S3 judge → S4 verdict) surfaces something the leaf verifier misses —
or is this architecture in search of a workload?**

Answer, up front: **yes, there is a regime where it earns its keep — and this test found a genuine
bug in that regime that the leaf structurally cannot catch.** But the value is narrow, and two of
the composition's mechanisms behaved worse than their design claims. Both findings below.

## The task

A CLI `ledger.py`: read signed transaction amounts from stdin (one per non-blank line, integer or
decimal), compute the running balance from 0, print JSON `{final_balance, overdrawn}`, exit 0.

Chosen because it is **non-leaf-eligible** in the way that matters: it is I/O (stdin/stdout,
subprocess, exit codes, parsing, error handling), not a pure function, so Keel's formal ladder
(`crosshair` over a typed postcondition) cannot touch it — it collapses to "run the acceptance
checks." And the spec is **deliberately under-specified** the way a real ticket is: it never says
whether `overdrawn` means *ever dipped below zero* or *final balance is negative*, whether hitting
exactly 0 counts, whether `1e3` is a valid amount, or what to do with a non-number. Genuine
ambiguity is the fuel S1/S2 run on.

### Method (faithful to the mechanism, not the transport)

- **S1 solvers** were 4 independent subagents, each in its own isolated dir with a fresh context and
  one approach hint drawn from `rederive.VARIATIONS` ("implement directly", "test-first / enumerate
  edge cases", "use a different internal approach", "be rigorous about boundaries"). This is exactly
  what `quorum.rederive` does via `claude -p`; I used the Agent tool instead for control and speed.
- **S1/S2/S4 machinery** is the **real, unmodified** pipeline: `differential.cross_execute` /
  `analyze`, `elicit.questions_from_divergences` / `autonomous_goldens` / `rescore`, `verdict.decide`.
- **S3 judge** is the real `judge.judge_consensus` (writes probes into the winner dir, runs pytest,
  checks teeth via mutation). The probes were written by 3 independent adversarial judge subagents —
  the mechanism `judge.llm_judges` uses, again via the Agent tool rather than `claude -p`.
- **Leaf** is the real `quorum.leaf.grounded_leaf` → `keel.verifier.verify`, run on the same winner
  with a realistic acceptance suite (the common-case checks a normal author would write).

The one substitution is the solver/judge *transport* (Agent tool vs `claude -p` subprocess). Both
produce independent implementations from fresh contexts, which is all S1/S3 require.

## What each pillar surfaced

### S1 rederive — 13/15 unanimous; the divergence is a scientific-notation split

| | result |
|---|---|
| candidates | 4 |
| scenarios | 15 (common cases + edge inputs) |
| unanimous | 13 |
| divergences | 2 — both the *same* underlying question |
| agreement | cand0 = cand2 = cand3 = 1.00, cand1 = 0.87 |

The two divergence witnesses were `1e3` and `1E1`: **cand0/cand2/cand3 accept scientific notation**
(via `Decimal`, → 1000 / 10), **cand1 rejects it** with exit 1 (its "enumerate edge cases" hint led it
to explicitly ban `e`-notation). A 3-1 split on a defensible reading of "integer or decimal".

The more interesting S1 result is what it *didn't* split on. All four independent solvers converged on:
`Decimal` internally, `overdrawn` = *ever* `< 0` (not final), exactly-0 is *not* overdrawn, and
integral balances rendered as JSON ints. **Convergence is not proof — it can be a shared blind spot.**
That is the correlated-bias residual S1 explicitly cannot resolve, and it sets up S3.

### S2 elicit — one question, escalated not guessed

Both divergences reduced to one confirmed-intent question:

> **Is a scientific-notation amount like `1e3` / `1E1` a valid transaction?**
> [A] yes → 1000 / 10 (cand0, cand2, cand3)  [B] no → reject, exit 1 (cand1)

With no human answer available, `autonomous_goldens` took the 13 unanimous scenarios as provisional
goldens and **flagged the 2 divergences as unresolved** — surfaced as a precise question, never
silently resolved to the majority. This is the intended S2 behavior and it worked cleanly.

### S3 judge — three shared defects refuted, but only one is unambiguously real

Three independent adversarial judges attacked the consensus winner (cand0). All three produced
**grounded, failing** probes, so `judge.judge_consensus` returned **`refuted`**:

1. **Float precision loss (judge 0) — a real, correlated correctness bug.** On input
   `9007199254740992` then `0.5`, the true balance is `9007199254740992.5`; **all four candidates
   emit `9007199254740992.0`**, silently dropping the `0.5`. Every solver did exact `Decimal`
   arithmetic and then threw the precision away converting to `float` for JSON output. This is the
   crown-jewel result: an objective bug that (a) all four independent solvers *share*, so S1
   consensus endorses it; (b) the leaf's realistic checks miss entirely; (c) only a runnable
   adversarial probe caught. **This is direct evidence the composition surfaces what the leaf cannot.**
2. **NaN/Infinity crash (judge 2) — defensible robustness defect.** `Decimal` silently accepts `NaN`
   / `Infinity`, then the code dies with an uncaught traceback (exit 1) rather than a clean
   diagnostic. Shared by all four. Real-ish, but the "must not show a traceback" bar is the judge's
   own addition; the spec didn't require graceful handling of non-numbers.
3. **`overdrawn` ever-vs-final (judge 1) — an *intent disagreement*, arguably a false refutation.**
   The probe asserts `overdrawn == (final_balance < 0)` and fails because the consensus chose "ever".
   The winner is not *wrong* — it picked a defensible reading. See the limitation below.

### S4 verdict — the composition and the leaf disagree on the same artifact

| verdict path | outcome | why |
|---|---|---|
| **Leaf only** | **CERTIFIED / PASS** | winner passes all common-case acceptance checks |
| **Pillars S1+S2** (autonomous) | **ESCALATE** | unresolved scientific-notation divergence — refuses to guess |
| **Pillars +S3 judge** | **REFUTED** | 3 grounded refutations of shared defects |

The leaf says *ship it*; the full composition says *don't*. On the same code. That gap is the entire
value proposition, made concrete.

## Does the composition beat the leaf? Where, and where not.

**Where it wins.** The float-precision bug is the honest, unarguable win. A spec author writing
acceptance checks encodes the common case (deposit/withdraw, empty, decimals, exactly-zero) and moves
on — they will not think to check `2^53 + 0.5`. The leaf runs exactly those checks and certifies. The
pillar composition found the bug *without the author anticipating it*: independent re-derivation
established the consensus, and the adversarial judge, prompted only to break it, probed the float
boundary. This is the one thing a single execution-grounded gate structurally cannot do — it has no
mechanism to generate the adversarial input the author didn't write.

**Where it doesn't.** Three caveats, all observed in this run, not hypothesized:

1. **The composition needs a canonical observable, which realistic ambiguous tasks lack.** The
   behavioral key is *exact stdout* (`behavior.Behavior.key`). This test only produced meaningful
   consensus because I constrained the output to a strict JSON schema and drove it through a fixed
   base64-stdin harness. Leave the output format free (as the original ticket would), and four
   semantically-identical solvers diverge on *formatting* — the differential drowns in noise and
   every scenario looks like a divergence. The pillar composition is only as good as the canonical
   observable you can impose, and the ambiguous tasks it's sold for are exactly the ones that resist
   one. I engineered the observable in; a real workload won't hand it to you.
2. **S3's grounding does not separate a shared bug from a different-but-valid interpretation.** The
   design claim is "a refutation counts only when a runnable probe actually fails." True — but a probe
   fails just as reliably when the judge *assumed the opposite reading* (judge 1's `overdrawn`
   probe). S3 reported `REFUTED` on a mix of one real bug, one robustness nit, and one intent
   dispute, with no way to tell them apart. In practice a `REFUTED` from S3 still needs human triage
   to sort real defects from interpretation — which collapses back toward S2's escalate-to-human. The
   teeth check (mutation sensitivity) guards against *toothless* probes, not against *misdirected*
   ones.
3. **The guarantee is "as good as your adversary."** The float bug was caught because a judge subagent
   was sharp enough to probe `2^53 + 0.5`. A weaker adversary never generates that input and the bug
   ships. There is no floor here the way a formal proof gives a floor; S3 is best-effort refutation.

## Cost

For one task: **4 solver subagents + 3 judge subagents = 7 LLM invocations** plus orchestration,
minutes of wall-clock, and the complexity of the whole differential/elicit/judge/verdict stack. The
leaf path is **0 LLM calls** — pure execution of the author's checks, sub-second. Roughly an
order of magnitude more expensive in both tokens and latency.

## Verdict on the architecture

**Not an architecture in search of a workload — but its workload is narrow.** The composition earns
its cost precisely when three conditions hold together:

- the spec is **genuinely ambiguous or the correct behavior is non-obvious** (so independent
  derivation and intent elicitation have something to find), **and**
- a **shared blind spot is expensive** (a silent float error in a real ledger is lost money — worth 7
  LLM calls to catch), **and**
- the task exposes a **canonical observable** you can cluster on (a strict output contract, an API
  response, a test command).

Miss any one and the leaf dominates: pure/clear-spec targets belong on Keel's formal ladder (cheaper,
*stronger* — a proof over all inputs beats sampled refutation), and free-format or low-stakes tasks
don't repay the cost. The 4-pillar model is a **high-assurance mode for ambiguous, high-stakes work**,
not a default gate. Wiring it in as the always-on trunk (as the gate currently routes) over-charges
the common case; it should be *selected* when the three conditions hold, with the leaf as the default.

The single most useful artifact from this test is the float-precision bug: concrete proof that
independent agreement + adversarial grounding catches a correlated defect that a competent
execution gate, run against a competent author's checks, certifies as done.
