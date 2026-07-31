# Keel — an execution-grounded verification gate for Claude Code

Claude Code writes the code and iterates — it's great at that. But it still decides *"done"* on its own
say-so. **Keel is the plugin that doesn't let it.** A `Stop` hook refuses to let Claude Code finish a coding
task until execution *certifies* it: the tests pass, the baseline hasn't regressed, and no adversarial check
can produce a runnable failing counterexample. **The verdict is an exit code, not an opinion.**

Completes the throughline: **Cloak** (trust a computation you didn't run) → **Veil/TEE** (trust an execution
you didn't see) → **Keel** (trust autonomous work you didn't verify).

## It caught real Claude Code in a headless run, and made it fix itself

A live, headless run. The contract secretly required a business rule — discounts capped at 50% — that the
prompt never mentioned:

```
you:  "Implement final_price(price, discount_pct): apply a percent discount, rounded to 2 decimals."
CC:   writes the natural discount and tries to finish
      ▶ Stop hook → BLOCK: final_price(100, 80) == 50.0 failed — "discounts are capped at 50%"
CC:   reads the failing evidence, adds `discount_pct = min(discount_pct, 50)`, re-verifies
      ▶ Stop hook → CERTIFIED
```

The agent **self-corrected from execution-grounded feedback**, no human in the loop. Across six real runs,
competent agents write correct code first-try on textbook tasks (Keel certifies with a *proof*, not a vibe);
the gate's teeth show exactly where they should — on a requirement the agent couldn't guess.

## Why it's not just "run tests in a hook"

- **Un-gameable, not corroborated.** Reviewer-LLMs form opinions; Keel can only fail your work by *running
  something that actually fails* — a counterexample, a diverging model, a broken proof. Certified, not
  corroborated.
- **A gate, not an agent.** Keel never owns the loop or writes code — Claude Code does. Keel only gates
  "done." (Explicit non-goal: no orchestration engine.)
- **Ships on your subscription.** Runs in-session as a plugin — ToS-clean, **no API key**.

## Two axes, and a verdict needs both

Keel separates *how completely a thing is checked* from *how un-gameably that check is enforced*.

### 1. The verification ladder — oracle strength → [`docs/verification-ladder.md`](docs/verification-ladder.md)

For any target you climb as far as the target and budget allow; the gate auto-selects the highest rung the
signed contract declares. Pure functions and stateful classes get the **same** escalation:

| Rung | Pure function | Stateful class | Guarantee |
|---|---|---|---|
| **Sample** | property / differential / metamorphic fuzz | model-based differential fuzz (vs a signed model) | high-probability |
| **Prove — finite** | bounded-exhaustive over a finite domain | bounded-exhaustive over all sequences ≤ D | **proof** over the box |
| **Prove — unbounded** | formal / symbolic (crosshair·Z3) or proof-carrying | inductive invariant preservation (crosshair·Z3) | **proof** over all inputs / all reachable states |

A function correct on `[-64,64]` but wrong at 10⁶? Bounded proof certifies it; the **formal** rung refutes it
over unbounded inputs. A class that passes its whole test suite but has an off-by-one overdraft? Point tests
certify it; **model-based** fuzz and **induction** refute it for *every* balance.

### 2. The trust-convergence layers — enforcement → [`docs/trust-architecture.md`](docs/trust-architecture.md)

Four red-teams broke the naïve gate ~15 ways. The fix wasn't a patch — it was stacking independent layers so
false-certify probability → 0, with the human trust-root shrunk to a small signed spec:

**0** signed spec (Ed25519, trust store outside the repo) · **1** isolated CI runner (clean checkout, pinned
toolchain) · **2** fuzz/differential coverage · **3** N-version ensemble (methods must agree) · **4** proof
for the core · **5** optimistic finality + bonds · **6** capability confinement (declared effects, default
pure). Every attack is closed or **honestly bounded** — the residuals (oracle ceiling, Trusting-Trust,
decidability) are the floor every verifier on earth stands on, named not hidden.

## Quickstart

```bash
# session-scoped, no config change (see INSTALL.md for the persistent install)
cd your-project
claude --plugin-dir /path/to/keel        #  /hooks should now show "…/bin/keel" verify under Stop

/keel <your goal>        # writes .keel/spec.json — an execution-checkable contract, grounded red-now
…  Claude Code works the task normally  …
# on Stop → `keel verify`:  baseline-guard + acceptance checks + the ladder + capability
#   not done → exit 2, failing evidence fed back → Claude Code keeps working
#   done     → exit 0 → allowed to stop; evidence appended to .keel/ledger.jsonl
```

Prefer the CLI? `pip install -e .` gives a `keel` command (`verify` · `freeze` · `ci-verify` · `challenge`).
The tamper-*proof* form signs the contract offline and gates in CI where the agent can't reach the key:
[`.github/workflows/keel.yml`](.github/workflows/keel.yml).

## Status

- **Exercised in headless runs on real Claude Code** (never installed as a plugin by anyone) — 6 headless runs across Opus + Haiku; the full stack (grounded
  + formal proof + capability) gates live output; the block→fix loop above is a real transcript.
- **Both verification ladders complete** — sample → prove-finite → prove-unbounded, symmetric across pure and
  stateful (`property` · `proof` · `formal` · `stateful` · `induction`).
- **Seven trust layers, four red-teams survived** — plus a fifth on the stateful layer itself (invariants are
  safety-only and gameable → rebuilt to model-based differential testing) and a caught false-pass in the
  induction driver (crosshair silently skipping a step was being read as a proof → now fails closed).
- **15 tests green, deterministic, zero API spend.**

## Docs

| | |
|---|---|
| [`INSTALL.md`](INSTALL.md) | install it and try the 60-second demo ([`examples/demo`](examples/demo)) |
| [`docs/verification-ladder.md`](docs/verification-ladder.md) | oracle strength — every rung, the contract to declare it, its residual |
| [`docs/trust-architecture.md`](docs/trust-architecture.md) | enforcement — the layers, which closes which attack, the honest floor |
| [`docs/threat-model.md`](docs/threat-model.md) | the attacks + the tamper-proof CI form |
| [`docs/stage0-landscape.md`](docs/stage0-landscape.md) · [`docs/eval.md`](docs/eval.md) | why (compound reliability) + the eval (catches 6/6 false-"done"s, naïve trust 0/6) |
| [`docs/quorum-design.md`](docs/quorum-design.md) | **Quorum** — the redesign built on top of Keel (below) |

## Quorum — the redesign (`quorum/`)

Keel proves a final artifact against a **human-authored formal oracle** — which only exists for pure
functions and small stateful classes, and just moves the human from reviewing code to authoring specs.
Red-teaming that *frame* (not the code) surfaced three structural pitfalls no extra rung can fix: the oracle
is load-bearing and a human writes it; the distinctive ladder collapses to "run the tests" on real
multi-file/I/O tasks; and the hardening targeted adversarial tampering, not the common failure (honest
intent gaps).

**Quorum** (the `quorum/` package here) is the answer: it **removes the oracle requirement** and manufactures
justified confidence from *structure*, on the **observable behavior** of arbitrary programs —

1. **Independent re-derivation** — N independent Claude Code solvers; cross-execute them; **agreement is the
   emergent oracle**, divergence is a witness (`rederive` · `behavior` · `differential` · `explore`).
2. **Confirmed-example intent** — divergences become concrete yes/no questions; the human *confirms* → a
   signed golden oracle rooted in intent (`elicit`).
3. **Grounded adversarial judge** — a panel attacks the consensus; only a runnable failing probe counts —
   catches the shared/correlated bug agreement can't (`judge`, reusing Keel's mutation teeth).

Verdict: **CERTIFIED / ESCALATE / REFUTED** with a confidence basis (`verdict`). **Keel is demoted to a
leaf** (`leaf.py`) — best-in-class where a target really is a pure function. Behavior capture works over
CLI, a JSON/sqlite store (DB), and **live HTTP** — proven on real Claude Code: a `truncate` task → CERTIFIED
(human-resolved), a REST endpoint → ESCALATE (real API ambiguities) — verdicts Keel's frame cannot express.
Runs in-session via `claude -p`, no API key. `quorum run <repo> --goal …`. See
[`docs/quorum-design.md`](docs/quorum-design.md) for the honest residual (correlated model bias).

## Not cub

cub is autonomous orchestration that *corroborates* its own work (LLM reviewers) and is ToS-paused. Keel is
an execution-grounded certification **gate** that refuses to trust Claude Code's work until a counterexample
can't be produced — different mechanism (execution vs consensus), different category (gate vs engine),
different status (ships on the subscription vs blocked).

> **The core principle:** the trust root can't live inside the thing being verified. In-repo, the gate is a
> strong *honesty aid*; with a signed contract run in CI where the agent can't reach it, it's a genuinely
> adversarial gate. Same lesson as Cloak (external proof) and Veil (hardware attestation).
