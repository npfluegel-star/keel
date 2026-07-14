"""keel-equiv (Deeper Dream, Pillar 2) — bounded EQUIVALENCE checking of a behavior-preserving change.

The direction Nick named: make a deterministic artifact outrank the model's opinion. For the huge class of
work that is refactor / port / optimize — where an OLD behavior already exists — a stronger check than "does an
LLM think the rewrite is right?" is "does the NEW code produce the SAME result as the OLD on every input we
throw at it?" A no-counterexample result over a strong fuzz set is stronger evidence of behavior-preservation
than any LLM opinion, so it outranks the LLM's correctness objection; a single divergence is a hard refutation
with the shrunk counterexample as evidence.

HONEST SCOPE (do NOT overclaim): this is BOUNDED differential fuzzing, not a proof. A verdict means "equivalent
over N fuzzed inputs" — a divergence at an untested input/edge/type would pass. It also ASSUMES a deterministic,
pure function (randomness/time/I/O/global-state give spurious agree-or-diverge). It's the deployable-today rung
of the equivalence ladder (Kani/CBMC/Alive2 symbolic proofs are the higher, language-specific rungs — future).

Implementation reuses keel's differential fuzzer verbatim — keel-equiv is `property.fuzz_refute` with the OLD
implementation as the `reference`. Acceptance.equivalence (incl. old_reference) IS covered by the signed
contract (integrity._canonical), so on a frozen contract the agent can't weaken the reference.
"""

from __future__ import annotations


def check_equivalence(project_dir: str, equiv: dict):
    """Differential-fuzz the NEW `target` against the OLD `old_reference`. Returns (equivalent, detail):
    equivalent=True => no counterexample found over the fuzz set (behavior preserved, bounded); False => a
    concrete input where new != old (the change altered behavior). A no-op True when no equivalence contract."""
    from keel import property as _property

    if not equiv or not equiv.get("target") or not equiv.get("old_reference"):
        return True, "no equivalence contract"
    props = {
        "target": equiv["target"],
        "reference": equiv["old_reference"],          # the OLD impl becomes the differential reference
        "generators": equiv.get("generators", {}),
        "fuzz_n": equiv.get("fuzz_n", 1000),
    }
    return _property.fuzz_refute(project_dir, props)
