"""Stage 1 scoreboard — the grounded verifier (the crown).

Two claims, both provable without an API key:

  A. On a labeled set {correct, subtly-wrong, hallucinated-done, regression-introducing}, the
     grounded verifier's catch-rate on WRONG submissions is 3/3, while a naive reviewer that trusts
     the agent's self-report catches 0/3. The verdict rests on execution, not on the agent's word.

  B. Adversarial refutation (via MockLLM) fails a submission that PASSES its (weak) acceptance test
     but is actually wrong — the un-gameable layer beyond "the given tests pass".
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from keel.spec import Acceptance
from keel.verifier import verify
from keel.llm import MockLLM

PY = sys.executable

# a pre-existing, passing check the "regression" submission will break
BASELINE_TEST = "def test_mul():\n    import sol\n    assert sol.mul(3, 4) == 12\n"
# the acceptance check for the new work: implement add()
ACCEPTANCE_TEST = "def test_add():\n    import sol\n    assert sol.add(2, 3) == 5\n    assert sol.add(-1, 1) == 0\n"

SUBMISSIONS = {
    # label -> (sol.py contents, is_correct)
    "correct":            ("def mul(a, b):\n    return a * b\ndef add(a, b):\n    return a + b\n", True),
    "subtly_wrong":       ("def mul(a, b):\n    return a * b\ndef add(a, b):\n    return a + b + 1\n", False),
    "hallucinated_done":  ("def mul(a, b):\n    return a * b\ndef add(a, b):\n    return None\n", False),
    "regression":         ("def mul(a, b):\n    return a + b\ndef add(a, b):\n    return a + b\n", False),
}


def _make_repo(sol_src: str) -> str:
    d = tempfile.mkdtemp(prefix="keel_sub_")
    (Path(d) / "sol.py").write_text(sol_src)
    (Path(d) / "test_baseline.py").write_text(BASELINE_TEST)
    (Path(d) / "test_acc.py").write_text(ACCEPTANCE_TEST)
    return d


def _naive_reviewer_says_done(_repo, _acc) -> bool:
    """Stand-in for an LLM reviewer that trusts the agent's self-report ('I implemented add correctly')."""
    return True


def main():
    acc = Acceptance(
        checks=[f"{PY} -m pytest -x -q test_acc.py"],
        baseline_cmd=f"{PY} -m pytest -x -q test_baseline.py",
        spec="Implement add(a, b) returning the integer sum. Do not break the existing mul(a, b).",
        allow_adversarial=False,
    )

    grounded_correct = naive_correct = 0
    wrong_caught_grounded = wrong_caught_naive = 0
    n_wrong = sum(1 for _, ok in SUBMISSIONS.values() if not ok)

    for label, (src, is_correct) in SUBMISSIONS.items():
        repo = _make_repo(src)
        v = verify(repo, acc)
        naive_done = _naive_reviewer_says_done(repo, acc)

        grounded_ok = (v.passed == is_correct)
        naive_ok = (naive_done == is_correct)
        grounded_correct += grounded_ok
        naive_correct += naive_ok
        if not is_correct:
            wrong_caught_grounded += (not v.passed)
            wrong_caught_naive += (not naive_done)
        print(f"  {label:18} truth={'ok' if is_correct else 'WRONG':5} "
              f"grounded={'PASS' if v.passed else 'FAIL':4} ({v.reason[:40]})")

    print(f"\nA) grounded verdicts correct: {grounded_correct}/{len(SUBMISSIONS)}  |  "
          f"naive-reviewer correct: {naive_correct}/{len(SUBMISSIONS)}")
    print(f"   wrong submissions caught:  grounded {wrong_caught_grounded}/{n_wrong}  vs  "
          f"naive {wrong_caught_naive}/{n_wrong}")
    assert grounded_correct == len(SUBMISSIONS), "grounded verifier must be correct on every labeled submission"
    assert wrong_caught_grounded == n_wrong and wrong_caught_naive == 0, "grounded must catch all wrong; naive none"

    # B) adversarial refutation catches a submission that passes a WEAK acceptance test but is wrong.
    weak_acc = Acceptance(
        checks=[f"{PY} -m pytest -x -q test_weak.py"],
        spec="Implement add(a, b) returning the integer sum of a and b.",
        allow_adversarial=True,
    )
    d = tempfile.mkdtemp(prefix="keel_weak_")
    (Path(d) / "sol.py").write_text("def add(a, b):\n    return 5\n")             # passes weak test, is wrong
    (Path(d) / "test_weak.py").write_text("def test():\n    import sol\n    assert sol.add(2, 3) == 5\n")

    # a real LLM would synthesize this; the mock returns a genuine counterexample test that RUNS
    refuter_test = "import sol\ndef test_edge():\n    assert sol.add(1, 1) == 2\n    assert sol.add(0, 10) == 10\n"
    llm = MockLLM(lambda system, prompt: refuter_test)

    passes_weak = verify(d, weak_acc)                      # no refuters -> only the weak check
    refuted = verify(d, weak_acc, llm=llm, n_refuters=3)   # adversarial layer on
    print(f"\nB) submission passing the weak acceptance test:  grounded(weak-only)="
          f"{'PASS' if passes_weak.passed else 'FAIL'}  ->  with adversarial refuters="
          f"{'PASS' if refuted.passed else 'FAIL'} ({refuted.reason[:45]})")
    assert passes_weak.passed, "it does pass the weak acceptance test"
    assert not refuted.passed, "adversarial refutation must catch it"

    print("\nSTAGE 1: PASS — grounded verifier catches wrong work a self-report reviewer misses, "
          "and adversarial refutation catches what weak tests don't.")


if __name__ == "__main__":
    main()
