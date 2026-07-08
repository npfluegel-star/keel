# Keel — the verification ladder

Keel's verdict is **execution-grounded**: a task is "done" only when a check *runs* and certifies it, never
because a model says so. But "a check runs" spans a huge range of strength — from "one example passed" to "proved
for all inputs." The **ladder** is that range, made explicit. You climb as far as the target and the budget allow;
every rung is a real, running artifact.

Two things are orthogonal, and this doc is about the first:

- **This ladder — oracle *strength*.** For a given target, how completely is it checked? (one example → sample →
  proof over a finite domain → proof over all inputs.)
- **The [trust layers](trust-architecture.md) — enforcement *un-gameability*.** Who watches the checks? (a signed
  spec, isolated execution, an N-version ensemble, capability confinement, an economic challenge.)

A verdict is only as good as **both**: a proof enforced by a tamperable gate is worthless, and a perfectly isolated
gate running one weak example is worthless. Keel composes them.

---

## The two ladders

Pure functions and stateful objects each get the same escalation — sample → prove-finite → prove-unbounded — so the
two halves are symmetric.

| Rung | Pure function | Stateful class | Guarantee |
|---|---|---|---|
| **1 · Point** | acceptance `checks` (examples) | acceptance `checks` (a test suite) | the examples pass |
| **2 · Sample** | property / differential / metamorphic fuzz — `property.py` | model-based differential fuzz — `stateful.py` | high-probability correct; not a proof |
| **3 · Prove (finite)** | bounded-exhaustive over a finite domain — `proof.py` | bounded-exhaustive over all op sequences ≤ D — `stateful.py` | **proof** over the bounded box |
| **4 · Prove (unbounded)** | formal / symbolic (crosshair·Z3) or proof-carrying — `formal.py` | inductive invariant preservation (crosshair·Z3) — `induction.py` | **proof** over all inputs / all reachable states |

The gate auto-selects the highest rung the contract declares (pure: `formal` > `proof_domain` > `property`;
stateful: `induction` > `exhaustive` > `model` > `invariants`). All rung fields live in the **Ed25519-signed**
contract, so an agent can't weaken them.

---

## Rung by rung — what to declare, what it proves, what it doesn't

### Pure functions

**2 · Sample — `properties`** (`keel/property.py`)
```json
"properties": { "target": "sol:add",
                "reference": "def reference(a, b): return a + b",
                "metamorphic": ["fn(a,b) == fn(b,a)"],
                "generators": {"a": "ints", "b": "ints"}, "fuzz_n": 500 }
```
Fuzzes the input space, differential vs a signed reference + metamorphic relations. Catches overfit/flaky code the
point checks miss. *Residual:* sampling — a bug on a rare input can escape. Use **unbounded** generators + range-
independent metamorphic relations to shrink it.

**3 · Prove (finite) — `properties.proof_domain`** (`keel/proof.py`)
```json
"properties": { "target": "sol:add", "reference": "def reference(a,b): return a+b",
                "proof_domain": {"a": [-64, 64], "b": [-64, 64]} }
```
Enumerates **every** point of a finite domain vs the reference — total coverage, no sampling. *Residual:* only
inside the box; a bug at 10⁶ is invisible to a `[-64,64]` proof.

**4 · Prove (unbounded) — `properties.formal`** (`keel/formal.py`)
```json
"properties": { "target": "sol:add",
                "formal": {"backend": "crosshair",
                           "postcondition": "__return__ == a + b", "params": {"a": "int", "b": "int"}} }
```
Symbolic execution proves the postcondition for **all** inputs, or returns a concrete counterexample far outside any
fuzz range (it found `add_wrong(-1000000, 0)`). A second backend runs an external, hash-pinned proof artifact through
a trusted checker (Lean/Dafny). *Residual:* crosshair is time-boxed and not every theory is decidable — **inconclusive
fails closed**; the postcondition is the oracle (see the ceiling below).

### Stateful classes

**Safety only — `stateful.invariants`** (weak, and honestly *gameable*)
```json
"stateful": { "module": "account", "cls": "Account",
              "rules": [{"method": "deposit", "strategies": ["st.integers(1,1000)"]}],
              "invariants": ["obj.balance >= 0"] }
```
Fuzzes operation sequences against invariants. But invariants capture **safety** ("nothing bad happens"), not
**liveness/correctness** — a class that rejects every withdrawal, or never records history, satisfies them while being
useless. Prefer model-based. (Kept as a fallback for specs that genuinely only have a safety property.)

**2 · Sample — `stateful.model`** (`keel/stateful.py`, model-based/differential)
```json
"stateful": { "module": "account", "cls": "Account",
              "model": "class Model: ...  # a small, reviewed correct impl",
              "rules": [{"method": "deposit", "strategies": ["st.integers(-5,1000)"]},
                        {"method": "withdraw", "strategies": ["st.integers(-5,1000)"]}],
              "observables": ["balance", "history"] }
```
Applies each random operation to **both the object and a signed reference model**, asserting success/failure parity +
every observable matches. Refutes do-nothing, reject-everything, and history-blind impls that bare invariants pass.
Deterministic (`derandomize=True`) so the gate never flip-flops. *Residual:* sampling over sequences; the reference
model and the observable set are the oracle.

**3 · Prove (finite) — `stateful.exhaustive`** (`keel/stateful.py`)
```json
"stateful": { "module": "account", "cls": "Account", "model": "class Model: ...",
              "observables": ["balance", "history"],
              "exhaustive": {"depth": 4, "ops": [{"method": "deposit", "args": [[0,1,2,3]]},
                                                 {"method": "withdraw", "args": [[0,1,2,3]]}]} }
```
Enumerates **every** operation sequence up to depth D over a finite arg domain vs the model — "PROVED over 4681
sequences (depth≤4)", and on failure the **minimal** diverging sequence (e.g. `deposit(2), deposit(3)`). *Residual:*
only sequences ≤ D over the finite domain.

**4 · Prove (unbounded) — `stateful.induction`** (`keel/induction.py`)
```json
"stateful": { "induction": { "module": "account", "cls": "Account",
                             "invariant": "obj._b >= 0",
                             "state": {"_b": "int", "history": "[]"},
                             "methods": [{"method": "deposit", "params": {"amount": "int"}},
                                         {"method": "withdraw", "params": {"amount": "int"}}] } }
```
Proves the invariant holds over **all reachable states, no depth bound**, by discharging the two induction
obligations: **base** (invariant after `__init__`) + **step** (for an *arbitrary* state satisfying the invariant and
*arbitrary* args, every method preserves it — discharged symbolically by crosshair over unbounded state + args).
Induction gives every sequence for free. Refutes the off-by-one for **every** balance, not just the depth-bounded
ones. *Residual:* the invariant must be **inductive** — if crosshair flags an unreachable state, strengthen the
invariant (this is the nature of inductive proving, as in Dafny/TLA⁺, not a bug); scalar-field invariants prove
cleanly, unbounded collections are hard; crosshair decidability, **inconclusive fails closed**.

---

## The honest residual (the floor, named not hidden)

Climbing the ladder drives false-certify probability toward zero, but three limits are fundamental and apply at the
top rung:

- **The oracle ceiling.** Every rung is checked *against something* — a reference, a postcondition, a model, an
  invariant. A verifier cannot exceed its oracle: a signed *wrong* reference faithfully certifies the wrong thing.
  Mitigation, not elimination: keep the oracle **small and human-reviewed** (a 3-line reference, a 10-line model, a
  one-clause invariant) — that's the whole point of shrinking the trust root.
- **Trusting-Trust.** Code can behave correctly *when observed* and differently in production (a dormant trigger).
  Execution can't test what it doesn't fire; symbolic execution explores the branch (a real dent), static info-flow
  flags the obvious, but a determined hidden trigger is irreducible. See [trust-architecture](trust-architecture.md).
- **Decidability / analysis budget.** Rung 4 is time-boxed and theory-bounded; an inconclusive proof **fails closed**
  (never certifies on silence — including the "no checkable functions" trap, which is treated as failure).

Everything above these is closed or provable. These three are the same floor every verifier on earth stands on — and
Keel states them rather than pretending they aren't there.

---

## One-line summary

**For any target, Keel climbs from "an example ran" to "proved for all inputs / all reachable states," picks the
highest rung the contract declares, and enforces it with a signed spec, isolated execution, an independent ensemble,
capability confinement, and an economic backstop — bounded only by the correctness of a small, human-reviewed oracle.**
