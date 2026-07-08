# Keel — the trust-convergence architecture

Two red-team rounds broke the single-oracle gate 6 ways. The fix isn't a patch — it's a reframe:

> **Trust is not a binary you prove; it's a probability you drive toward 1 by stacking independent,
> adversarial, and economic layers, with the human trust-root shrunk to a small, reviewable spec.**

Certainty on *arbitrary* code is impossible (Rice's theorem). False-certify probability below any ε is very
achievable — and that's how correctness is achieved everywhere real (audits, fuzzing, formal cores, bug
bounties, optimistic rollups). Keel composes those battle-tested mechanisms.

## The layers (each multiplies the residual down)

| Layer | Mechanism | Module | Closes | Status |
|---|---|---|---|---|
| **0** Spec as trust-root | a small **signed** spec (properties/reference/invariants), not code or point-tests | `integrity`, `spec` | "who watches the tests" | ✅ |
| **2** Coverage | property + **differential** + **metamorphic** fuzz over the input space + seeded **repeats** | `property` | **5E** overfit, **5F** flaky | ✅ tested |
| **1** Isolation | CI/external runner: clean checkout, **signed contract from a protected store**, **pinned toolchain** | `ci` + `.github/workflows/keel.yml` | **5A** self-freeze, **5B** `KEEL_HOME` hijack, **5D** PATH shim | ✅ tested |
| **4** Proof for the core | **bounded-exhaustive** — enumerate the whole finite domain vs a reference (total coverage) | `proof` | Root C *absolutely*, over the domain | ✅ tested |
| **5** Optimistic finality | provisional→final only by surviving a challenge window; a counterexample wins a **bond** | `challenge` | the irreducible residual | ✅ tested (symbolic bond) |
| **3** Independence | N-version: grounded + fuzz + proof + diverse refuters + static must **agree** | `ensemble` | correlated blind spots | ▶ next |

Each layer maps to the arc: **Layer 1 = Veil** (isolation/attestation), **Layer 4 = Cloak** (proof). Keel is
where they compose.

## How a verdict is earned

```
principal:  keel freeze --id <repo>          # sign the small spec into a protected store (offline key)
agent:      … writes code (Claude Code) …
CI gate:    keel ci-verify <repo> --trust <secret> --id <repo>
              Layer 1  clean checkout + pinned toolchain + signed contract   (5A/5B/5D can't touch it)
              Layer 0  enforce the SIGNED spec, not the repo's
              grounded checks ×repeats                                        (5F dies)
              Layer 2/4  property/differential fuzz — or exhaustive proof     (5E dies)
              → CERTIFIED (provisional)
            keel challenge open … submit … finalize
              Layer 5  survive the window + N challenge rounds → FINAL         (residual backstop)
```

## The honest residual (stated, not hidden)

- **Arbitrary-code certainty is impossible** (Rice). Everything here drives ε→0; nothing reaches 0 for
  unbounded inputs. Bounded-exhaustive proof reaches 0 *for its finite domain*; formal-proof artifacts
  (Dafny/Lean, a `proof` hook) extend that to unbounded — for the slice worth the cost.
- **Key custody at the CI boundary.** Layer 1 is tamper-proof only if the agent can't reach the trust
  store/key/runner. That's true in CI (secret + offline signing); the local hook remains tamper-*evident*.
- **Oracle quality is the ceiling.** A signed *wrong* reference faithfully certifies the wrong thing. The
  gate inherits, and cannot exceed, the correctness of its spec — which is why the trust-root is kept small
  and human-reviewed.
- **Mutation/fuzz are heuristics; challenge is economic, not logical.** They raise the bar sharply and make
  wrongness catchable and costly; they are not proofs. The proof layer is the only logical guarantee.

## The one-line claim

**Keel drives false-certify probability arbitrarily low by composing a small signed spec, isolated
execution, fuzz/differential coverage, bounded proof for the core, and an optimistic economic backstop for
the residual — un-gameable against honest mistakes, tamper-proof against an adversary in CI, and bounded
only by the same oracle limit every verifier on earth has.**
