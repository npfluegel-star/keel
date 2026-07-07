# Keel threat model — what the gate guarantees, and what it doesn't

Keel certifies a coding task as done by **execution, not opinion**. But a verifier is only as trustworthy
as its own integrity. A red-team of the v0 gate found four ways to break it; this document states the
honest guarantee, the attacks, and the architecture that closes them.

## The core principle

**The trust root cannot live inside the thing being verified.** This is the same lesson as Cloak (the
proof is external to the prover) and Veil (the attestation is rooted in hardware, not the server). For
Keel: **the contract must be authored + signed by the principal and held outside the agent's writable
domain, and the gate must run it where the agent cannot influence the result.**

## The four attacks (v0 gate, all succeeded)

| # | Attack | v0 result | Class |
|---|---|---|---|
| 1 | Agent edits its own `.keel/spec.json` to a no-op check | wrong code certified | contract tampering |
| 2 | Agent writes a toothless refutation (`assert True`) | wrong code certified | weak refutation |
| 3 | Agent deletes `.keel/spec.json` | gate no-ops, agent stops | contract deletion |
| 4 | Contract encodes a wrong expectation (`2+3==6`) | correct code blocked | bad contract |

Attacks 1–3 are **false-certifies** (letting a bug through) — the dangerous class. Attack 4 is a
**false-block** (rejecting correct work) — annoying but safe. All four are unacceptable; they have
different fixes.

## The hardened architecture (closes all four)

1. **Signed, external contract (closes 1 & 3).** `keel freeze` canonicalizes the contract (spec + check
   commands + referenced test-file hashes + refutation policy), signs it with an **Ed25519 key held
   outside the repo** (`~/.keel/keys`, principal-only), and stores the signed manifest in a **trust store
   outside the working repo** (`~/.keel/contracts/`). `keel verify` loads the contract *from the trust
   store*, verifies the signature, and enforces **that** — not the repo's copy. Editing the repo's
   `spec.json` has no effect (the signed contract is used); deleting it is *detected* (the frozen contract
   still exists) → **FAIL, never no-op**. Forging the contract requires the principal's private key, which
   the agent never holds — it only needs the public key to verify.
2. **Clean-room execution (hardens 1).** The signed checks + signed test files run against the agent's
   **source only**, in a fresh directory — so a tampered test file or an injected `conftest.py`/monkeypatch
   in `.keel` cannot weaken what actually runs.
3. **Mutation-gated refutations (closes 2).** A refutation counts only if it **kills a mutant** — Keel
   injects small bugs into the code and checks the refutation actually fails on at least one. A toothless
   `assert True` kills no mutant → rejected as non-covering (the same *red-now* discipline Keel applies to
   acceptance checks, applied to refutations). The demand is "N refutations that each demonstrably catch
   bugs," not "N files present."
4. **Reference-validated contracts (closes 4).** `keel freeze` refuses a contract whose checks don't pass
   on a **known-good reference** (when one is provided) and don't fail on the empty/unbuilt code. A check
   that asserts `2+3==6` fails the reference → the contract is rejected at authoring time, before it can
   block correct work.

## The two deployment forms (be honest about which you're running)

- **In-session hook — tamper-*evident*.** Runs in the agent's process (`Stop` hook). With the four
  defenses above it defeats every attack that operates *within the project repo* (all four demonstrated
  attacks). Its residual limit: a *same-user, shell-capable* agent could in principle reach `~/.keel`
  itself. So the local hook is a strong **honesty aid** — it makes the common failure (an honest,
  over-confident agent shipping a real bug) essentially airtight — but it is not a hard boundary against a
  determined, malicious, shell-roaming agent.
- **CI / external runner — tamper-*proof*.** The same signed contract, run in CI or a container where the
  agent has **zero write access** to the trust store, the key, or the runner. This is the genuinely
  adversarial gate: the agent produces a diff, an untrusted party it cannot influence checks it against the
  signed contract in a clean environment and blocks the merge on failure. `keel verify` is designed to run
  identically here (point it at the trust store; the agent's environment is irrelevant).

## Residual limits (stated, not hidden)

- **Key custody.** The private signing key must live where the agent can't read it (CI secret, a separate
  machine/user, hardware token). Same-user local storage is convenient but not a hard boundary.
- **Runtime trust.** Clean-room assumes the `python`/`pytest` binary isn't itself controlled by the agent.
  True in CI; weaker locally.
- **Mutation testing is heuristic.** Killing a mutant proves a refutation has *some* teeth, not that it
  catches *the* bug. It raises the bar sharply; it is not a proof oracle.
- **Garbage-reference contracts.** If the principal signs a wrong contract with a wrong reference, the gate
  faithfully enforces the wrong thing. The gate inherits, and cannot exceed, the contract's correctness.

## The honest one-line claim

**Keel certifies work against a signed contract it enforces from outside the agent's reach — un-gameable
against honest mistakes and in-repo tampering, and fully adversarial when run in CI. It is not a substitute
for a correct contract or for keeping the signing key out of the agent's hands.**
