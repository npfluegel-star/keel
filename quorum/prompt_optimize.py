"""BINEVAL self-update — improve the question generator from its own failures, on a budget.

The paper's Algorithm 1 aligns a weak TARGET evaluator to a strong SOURCE evaluator using their per-question
disagreements. That needs two models. We can't afford two, and Keel already has a cheaper ground truth: for a
handful of synthetic cases we KNOW the right yes/no answer (a bug is present or it isn't). So we run the
single-model SELF-UPDATE variant (paper §3.4): score known cases, treat every mismatch against ground truth
as a failure, extract generalized lessons, deduplicate them, and append them to the meta-prompt. No second
model, no human labels — just the model correcting itself against cases whose answers are fixed.

Two hard rails, per the brief:
  * ≤ `n_iterations` (default 2) and ≤ `max_examples` (default 10) test cases per iteration.
  * A HARD budget ceiling (`max_calls`, default 20 LLM calls per run). A `_Budget` wrapper counts every call
    and stops the loop the moment the next batch would blow it — the loop degrades gracefully, it never
    silently overspends. The paper itself notes most gains land in the first one or two iterations and later
    ones tend to bloat the prompt, so a tight cap is also the *correct* setting, not just the cheap one.
"""

from __future__ import annotations

from quorum import binary_eval

# A small synthetic corpus with KNOWN answers. Each case is a self-contained code snippet plus the ground-truth
# yes/no for one atomic property. These are the fixed answers the evaluator is graded against — the cases are
# deliberately simple so the "right" verdict is unambiguous. Callers may pass their own `test_cases`.
SYNTHETIC_CASES = [
    {"question": "Does the function handle empty input without raising?",
     "code": "def first(xs):\n    return xs[0]\n", "expected": False},        # IndexError on []
    {"question": "Does the function handle empty input without raising?",
     "code": "def first(xs):\n    return xs[0] if xs else None\n", "expected": True},
    {"question": "Does the function return the correct sum of a list?",
     "code": "def total(xs):\n    return sum(xs)\n", "expected": True},
    {"question": "Does the function return the correct sum of a list?",
     "code": "def total(xs):\n    return sum(xs) + 1\n", "expected": False},     # off-by-one
    {"question": "Are all variables named meaningfully?",
     "code": "def area(width, height):\n    return width * height\n", "expected": True},
    {"question": "Are all variables named meaningfully?",
     "code": "def area(a, b):\n    return a * b\n", "expected": False},
    {"question": "Does the function avoid mutating its input argument?",
     "code": "def sorted_copy(xs):\n    return sorted(xs)\n", "expected": True},
    {"question": "Does the function avoid mutating its input argument?",
     "code": "def sort_inplace(xs):\n    xs.sort()\n    return xs\n", "expected": False},
]


class _Budget:
    """Wrap an llm callable and count calls; raise once the ceiling is hit so the loop can stop cleanly."""

    class Exceeded(Exception):
        pass

    def __init__(self, llm, max_calls: int):
        self._llm = llm or binary_eval.default_llm
        self.max_calls = max_calls
        self.calls = 0

    def __call__(self, prompt: str) -> str:
        if self.calls >= self.max_calls:
            raise _Budget.Exceeded(f"budget ceiling of {self.max_calls} LLM calls reached")
        self.calls += 1
        return self._llm(prompt)

    def remaining(self) -> int:
        return self.max_calls - self.calls


def _answer_one(question: str, code: str, budget: _Budget) -> bool:
    """Grade one known case: does the evaluator's yes/no on this atomic question match ground truth?"""
    prompt = binary_eval._EVAL_PROMPT.format(question=question, code=code,
                                             evidence="(none available)")
    parsed = binary_eval._extract_json(budget(prompt))
    return bool(parsed.get("answer")) if isinstance(parsed, dict) else False


_LESSON_PROMPT = (
    "You are refining an evaluator's question-answering guidance. Below are cases where the evaluator's "
    "yes/no verdict DISAGREED with the known correct answer. For each, infer the GENERAL lesson that would "
    "have prevented the mistake (e.g. 'Treat indexing without a length/empty guard as unsafe on empty "
    "input'). Return ONLY a JSON list of short, general lesson strings — no case-specific details.\n\n"
    "FAILURES:\n{failures}\n"
)


def _extract_lessons(failures: list, budget: _Budget) -> list:
    """Ask the model to generalize the failures into reusable lessons (the paper's note-taker step, folded
    into the same model to save a call)."""
    if not failures:
        return []
    rendered = "\n".join(
        f"- Q: {f['question']}\n  code: {f['code']!r}\n  correct answer: "
        f"{'yes' if f['expected'] else 'no'}, evaluator said: {'yes' if f['got'] else 'no'}"
        for f in failures)
    parsed = binary_eval._extract_json(budget(_LESSON_PROMPT.format(failures=rendered)))
    if isinstance(parsed, list):
        return [str(x).strip() for x in parsed if str(x).strip()]
    return []


def _dedup(existing: list, new: list) -> list:
    """Semantic dedup, cheaply: drop a lesson whose normalized token set is (near-)subsumed by one already
    kept. Avoids the prompt-bloat failure mode the paper warns about, with no extra LLM call."""
    kept = list(existing)

    def toks(s):
        return {w for w in ''.join(c.lower() if c.isalnum() else ' ' for c in s).split() if len(w) > 3}

    for lesson in new:
        lt = toks(lesson)
        if not lt:
            continue
        if any(len(lt & toks(k)) / max(1, len(lt)) >= 0.6 for k in kept):
            continue
        kept.append(lesson)
    return kept


def self_update_loop(task: dict, n_iterations: int = 2, llm=None, test_cases: list | None = None,
                     max_examples: int = 10, max_calls: int = 20) -> str:
    """Iteratively improve the binary-question meta-prompt from failures on cases with KNOWN answers.

    Returns the final improved meta-prompt (base meta-prompt + a deduplicated 'Lessons learned' section).
    Honors the budget rails: ≤ n_iterations, ≤ max_examples cases/iteration, ≤ max_calls LLM calls total.
    """
    cases = (test_cases or SYNTHETIC_CASES)[:max_examples]
    budget = _Budget(llm, max_calls)
    base = binary_eval.meta_prompt_generator()
    lessons: list = []

    try:
        for _ in range(n_iterations):
            # Need one grading call per case + one lesson-extraction call. Stop before a partial iteration.
            if budget.remaining() < len(cases) + 1:
                break
            failures = []
            for c in cases:
                got = _answer_one(c["question"], c["code"], budget)
                if got != c["expected"]:
                    failures.append({**c, "got": got})
            if not failures:                            # evaluator already agrees everywhere → done early
                break
            new_lessons = _extract_lessons(failures, budget)
            before = len(lessons)
            lessons = _dedup(lessons, new_lessons)
            if len(lessons) == before:                  # nothing new survived dedup → converged
                break
    except _Budget.Exceeded:
        pass                                            # graceful stop; return the best prompt so far

    if not lessons:
        return base
    section = "\n\nLessons learned (apply these when writing and answering questions):\n" + \
              "\n".join(f"- {l}" for l in lessons)
    return base + section
