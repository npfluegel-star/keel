"""keel-equiv (Deeper Dream, Pillar 2) — bounded EQUIVALENCE checking of a behavior-preserving change.

The direction Nick named: make a deterministic artifact outrank the model's opinion. For the huge class of
work that is refactor / port / optimize — where an OLD behavior already exists — the strongest possible check
isn't "does an LLM think the rewrite is right?", it's "does the NEW code produce the SAME result as the OLD on
every input we can throw at it?" That's a machine oracle. A PROVEN-EQUIVALENT verdict (no counterexample over a
strong fuzz set) certifies correctness deterministically and OUTRANKS any LLM correctness objection; a single
divergence is a hard refutation with the shrunk counterexample as evidence.

Implementation reuses keel's existing differential fuzzer verbatim — keel-equiv is simply `property.fuzz_refute`
with the OLD implementation as the `reference`. The old source lives in the SIGNED contract
(Acceptance.equivalence), captured at contract-write time, so the agent can't weaken it. Bounded (fuzzed, not a
full symbolic proof) — an honest "equivalent over N inputs," the deployable-today rung of the equivalence ladder.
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
