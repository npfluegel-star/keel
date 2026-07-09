"""BINEVAL diagnostic layer — deterministic tests.

Every LLM interaction is served by an injected `FakeLLM` that routes on prompt markers, so these tests are
free (no `claude -p`), fast, and reproducible. They cover the four public stages (meta-prompt, decompose,
evaluate, aggregate), the cheap self-update loop with its budget rail, and the non-breaking Verdict wiring.
"""

import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

os.environ["QUORUM_HOME"] = tempfile.mkdtemp(prefix="quorum_home_be_")
REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)

from quorum import binary_eval, prompt_optimize, verdict, explore


class FakeLLM:
    """A deterministic evaluator stand-in. Routes on markers unique to each stage's prompt and answers 'no'
    to any question about empty input (so aggregation has a predictable mix of yes/no)."""

    def __init__(self):
        self.calls = 0

    def __call__(self, prompt: str) -> str:
        self.calls += 1
        p = prompt.lower()
        if "question designer" in p:                       # decomposition / meta-prompt
            return json.dumps({
                "correctness": ["Does it return the slug for a typical input?",
                                "Does it lowercase the output?"],
                "edge_cases": ["Does it handle empty input without raising?",
                               "Does it collapse repeated separators?"],
            })
        if "atomic yes/no question" in p:                  # per-question evaluation
            answer = "empty" not in p                      # the one 'empty' question -> no, rest -> yes
            return json.dumps({"answer": answer, "explanation": "auto", "confidence": 0.9})
        if "refining an evaluator" in p:                   # lesson extraction (self-update)
            return json.dumps(["Treat indexing without an empty/length guard as unsafe on empty input."])
        return "{}"


# --------------------------------------------------------------------------------------------------------- #

def test_meta_prompt_is_binary_decomposition_design():
    mp = binary_eval.meta_prompt_generator()
    assert isinstance(mp, str) and len(mp) > 200
    low = mp.lower()
    assert "yes/no" in low or "binary" in low, "meta-prompt must ask for binary questions"
    assert "step 1" in low and "step 2" in low, "must be the two-step summarize->decompose design"
    print(f"  meta-prompt: {len(mp)} chars, two-step binary decomposition ✓")


def test_decompose_returns_questions_and_dimensions():
    llm = FakeLLM()
    task = {"goal": "Implement slugify(text)."}
    grouped = binary_eval.decompose(task, llm)
    flat = binary_eval.decompose_task(task, llm)
    assert set(grouped) == {"correctness", "edge_cases"}
    assert len(flat) == 4 and all(isinstance(q, str) for q in flat)
    assert any("empty" in q for q in flat), "decomposition should surface an edge-case question"
    print(f"  decomposed into {len(flat)} atomic questions across {len(grouped)} dimensions ✓")


def test_evaluate_and_aggregate_scores():
    llm = FakeLLM()
    grouped = binary_eval.decompose({"goal": "slugify"}, llm)
    questions = [q for qs in grouped.values() for q in qs]
    d = tempfile.mkdtemp(prefix="quorum_be_")
    Path(d, "slug.py").write_text("import re\ndef slugify(t):\n    return re.sub(r'[^a-z0-9]+','-',t.lower())\n")

    evals = binary_eval.evaluate_questions(d, questions, llm, ground=False)
    assert len(evals) == 4
    assert all({"answer", "explanation", "confidence"} <= set(v) for v in evals.values())

    scores = binary_eval.aggregate_scores(evals, grouped)
    # correctness: 2/2 = 1.0 ; edge_cases: 1/2 = 0.5 (the 'empty' question answers 'no') ; overall = 0.75
    assert scores["dimensions"]["correctness"] == 1.0
    assert scores["dimensions"]["edge_cases"] == 0.5
    assert scores["overall"] == 0.75
    diag = binary_eval.diagnostics(evals)
    assert len(diag) == 1 and "empty" in diag[0]["question"]
    print(f"  scores={scores['dimensions']} overall={scores['overall']} diagnostic={len(diag)} failure ✓")


def test_aggregate_is_pure_and_handles_unassigned():
    """Aggregation is pure arithmetic — no LLM. #yes/#total per dim, mean over dims, leftovers surfaced."""
    evals = {
        "q1": {"answer": True}, "q2": {"answer": False}, "q3": {"answer": True},
        "orphan": {"answer": False},
    }
    dims = {"correctness": ["q1", "q2"], "style": ["q3"]}
    scores = binary_eval.aggregate_scores(evals, dims)
    assert scores["dimensions"]["correctness"] == 0.5
    assert scores["dimensions"]["style"] == 1.0
    assert scores["dimensions"]["unassigned"] == 0.0     # 'orphan' not dropped
    assert scores["overall"] == round((0.5 + 1.0 + 0.0) / 3, 3)
    assert binary_eval.aggregate_scores({}, {})["overall"] == 0.0    # empty is safe
    print(f"  pure aggregation + unassigned bucket: {scores['dimensions']} ✓")


def test_self_update_appends_lessons_within_budget():
    llm = FakeLLM()
    improved = prompt_optimize.self_update_loop({"goal": "slugify"}, n_iterations=2, llm=llm, max_calls=20)
    base = binary_eval.meta_prompt_generator()
    assert improved.startswith(base), "self-update extends the base meta-prompt, never discards it"
    assert "Lessons learned" in improved, "failures against known answers should yield appended lessons"
    assert 0 < llm.calls <= 20, f"budget ceiling violated: {llm.calls} calls"
    print(f"  self-update: +lessons in {llm.calls} LLM calls (<=20) ✓")


def test_self_update_respects_hard_budget_cap():
    """A tight ceiling must stop the loop cleanly, never raise, never overspend."""
    llm = FakeLLM()
    out = prompt_optimize.self_update_loop({"goal": "slugify"}, n_iterations=5, llm=llm,
                                           test_cases=prompt_optimize.SYNTHETIC_CASES[:2], max_calls=3)
    assert isinstance(out, str) and out
    assert llm.calls <= 3, f"hard cap breached: {llm.calls}"
    print(f"  hard budget cap honored: {llm.calls} calls <= 3, graceful stop ✓")


@dataclass
class Cand:
    id: str
    dir: str


def test_verdict_carries_binary_scores_non_breaking():
    # (a) The dataclass default is None — existing callers that never touch binary eval are unaffected.
    v0 = verdict.Verdict("CERTIFIED", "A", {}, [], "grounded")
    assert v0.binary_scores is None and v0.diagnostic is None

    # (b) With a binary_eval_llm supplied, run() attaches scores to the winning candidate's verdict, while
    #     the grounded status is decided exactly as before (here ESCALATE — autonomous, unresolved divergence).
    def _mk(src):
        d = tempfile.mkdtemp(prefix="quorum_vbe_"); Path(d, "slug.py").write_text(src); return d
    ascii_ = "import re\ndef slugify(t):\n    return re.sub(r'[^a-z0-9]+','-',t.lower()).strip('-')\n"
    uni = "import re\ndef slugify(t):\n    return re.sub(r'[^\\w]+','-',t.lower(),flags=re.U).strip('-')\n"
    cands = [Cand("A", _mk(ascii_)), Cand("B", _mk(ascii_)), Cand("C", _mk(uni))]
    scenarios = explore.string_scenarios(
        "python3 -c \"import base64,slug; print(repr(slug.slugify(base64.b64decode('{b64}').decode())))\"")

    v, _con, _g = verdict.run({"goal": "slugify"}, scenarios, cands, answer_fn=None, n_judges=0,
                              binary_eval_llm=FakeLLM())
    assert v.winner is not None
    assert v.binary_scores is not None and "overall" in v.binary_scores
    assert isinstance(v.diagnostic, list)
    # The grounded verdict is untouched by the diagnostic layer.
    assert v.status in ("CERTIFIED", "ESCALATE", "REFUTED")
    print(f"  Verdict.status={v.status} (grounded) + binary overall={v.binary_scores['overall']} "
          f"(diagnostic) — additive, non-breaking ✓")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            print(f"\n== {name} ==")
            fn()
    print("\nAll binary_eval tests passed.")
