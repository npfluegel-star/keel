# Quorum — design

## Why not Keel

Keel is a good execution-grounded *gate*, but its frame — *prove a final artifact against a human-authored
formal oracle* — has three pitfalls no extra rung can fix:

- **The oracle is the whole game, and a human authors it.** Keel's `reference`/`model`/`invariant`/
  `postcondition` are hand-written by the same agent whose code is gated, trusted only via human review of a
  small signed spec. It didn't remove the human from verification — it moved them from *reviewing code* to
  *authoring formal specs* (harder).
- **The distinctive machinery only fits toy targets.** Keel's whole upper ladder is gated behind a
  `module:function` or a zero-arg class. On any multi-file / I/O / refactor task it collapses to "run the
  test suite + some LLM tests."
- **It hardened the rare threat.** Four red-teams, all on *tampering*. The common failure — an honest agent
  that builds the wrong thing because intent wasn't captured — is untouched.

## The reframe

Stop requiring a trustworthy oracle to *exist*. **Manufacture justified confidence from structure**, on
**observable behavior** of arbitrary programs (target-agnostic by construction):

| Pillar | Mechanism | Kills |
|---|---|---|
| **1 · Independent re-derivation** (trunk) | N independent solvers; cross-execute; **agreement is the emergent oracle**, divergence is a witness | oracle-authoring + toy-only |
| **2 · Confirmed-example intent** (human root) | divergences → concrete yes/no questions → **signed golden examples** (confirming ≪ authoring) | oracle-authoring + intent gap |
| **3 · Grounded adversarial judge** (scale) | a panel attacks the consensus; only a **runnable failing probe** counts | correlated shared bugs |

**Composed verdict** — never a bare pass/fail; it carries its **confidence basis**:
- **CERTIFIED** — independent derivations agree ∧ match confirmed intent ∧ survive the judge.
- **ESCALATE** — divergences only a human can resolve (a precise question, never a guess).
- **REFUTED** — the judge found a shared defect, or the best candidate violates a confirmed golden.

Keel's formal ladder is demoted to a **leaf** (`leaf.py`): when a consensus sub-target genuinely is a pure
function, route it to Keel for a proof over all inputs — best-in-class where it applies, not the trunk.

## Modules

```
rederive.py     N independent Claude Code solvers in isolated copies (diversified approach hints)
behavior.py     observable behavior of a candidate on a scenario (exit/stdout/fs-delta) — the comparison unit
differential.py cross-execute; cluster by behavior; consensus + divergence witnesses + agreement scores
explore.py      divergence-maximizing scenario search (structured edges + an LLM proposer)
elicit.py       divergences -> human yes/no -> signed, tamper-evident golden oracle; rescore vs intent
judge.py        adversarial judge panel; grounded (a probe must actually fail); teeth-gated (Keel mutation)
verdict.py      compose the three pillars -> CERTIFIED / ESCALATE / REFUTED + confidence basis
leaf.py         bridge a pure sub-target to Keel's ladder (proof over all inputs)
cli.py          `quorum run <repo> --goal ...`
```

Everything model-calling runs **in-session via `claude -p`** — subscription, no API key (the same
orchestration used to test Keel).

## The honest residual — correlated model bias

Independent re-derivation's oracle is *agreement*. But N runs of the *same base model* share training, so
they can share a blind spot: they agree because they were taught the same wrong thing, not because it's
correct. This is Quorum's oracle ceiling — softer than Keel's, because:

1. **It degrades gracefully and escalates.** Where independent solvers *disagree*, that's surfaced, not
   guessed. The failure mode is "over-confident agreement," which the other two pillars specifically attack.
2. **Pillar 3 exists for exactly this.** The adversarial judge's whole job is to break a consensus that N
   solvers share — a correlated bug is its target.
3. **Pillar 2 is a human root.** A confirmed example overrides consensus, so shared bias that contradicts
   intent is caught the moment the human sees the behavior.
4. **Diversity is a lever.** Diversify prompts/approaches/decompositions now; diverse *models* when a key is
   available (true N-version) — the more independent the derivations, the more meaningful the agreement.

The residual that remains: a shared bug that (a) all diversified solvers make, (b) no adversarial judge
finds, and (c) no human example covers. That is real — but it is the *same* residual all of software
verification has (you cannot certify what nobody, human or machine, knows to check), reached only after
three independent lines of defense, and it **escalates rather than silently certifies**.

## The claim

For real, messy, multi-file tasks where no formal oracle exists, Quorum manufactures justified confidence
from independent agreement + cheaply-confirmed human intent + grounded adversarial judging, escalating only
the minimal disagreements — the thing Keel's frame structurally cannot do.
