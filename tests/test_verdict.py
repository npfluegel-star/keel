"""S4 composition scoreboard (fast, deterministic).

The three outcomes: CERTIFIED (agree + human-confirmed + judge-survived), ESCALATE (unresolved divergence,
autonomous), REFUTED (judge finds a shared defect). Uses injected candidates + a simulated answer_fn.
"""

import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

os.environ["QUORUM_HOME"] = tempfile.mkdtemp(prefix="quorum_home_")
REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from quorum import differential, elicit, explore, judge, verdict

PROBE = "python3 -c \"import base64,slug; print(repr(slug.slugify(base64.b64decode('{b64}').decode())))\""
ASCII = "import re\ndef slugify(t):\n    return re.sub(r'[^a-z0-9]+','-',t.lower()).strip('-')\n"
ASCII_B = "import re\ndef slugify(t):\n    return re.sub(r'[^a-z0-9]+','-',t.casefold()).strip('-')\n"
UNI = "import re\ndef slugify(t):\n    return re.sub(r'[^\\w]+','-',t.lower(),flags=re.U).strip('-').replace('_','-')\n"


@dataclass
class Cand:
    id: str
    dir: str


def _mk(src):
    d = tempfile.mkdtemp(prefix="quorum_v_"); Path(d, "slug.py").write_text(src); return d


def test_s4_composition():
    cands = [Cand("A", _mk(ASCII)), Cand("B", _mk(ASCII_B)), Cand("C", _mk(UNI))]
    scenarios = explore.string_scenarios(PROBE)
    task = {"goal": "slugify"}

    # 1) CERTIFIED — a human resolves every divergence toward the majority behavior.
    answer_majority = lambda qs: {q.scenario: "A" for q in qs}   # label "A" = largest cluster
    v_cert, con, goldens = verdict.run(task, scenarios, cands, answer_fn=answer_majority, n_judges=0)
    print(f"  human-resolved   -> {v_cert.status}  winner={v_cert.winner}  basis={v_cert.basis}")
    assert v_cert.status == "CERTIFIED" and v_cert.winner in ("A", "B"), "human-confirmed consensus certifies"

    # 2) ESCALATE — no human; divergences remain unresolved (never guessed).
    v_esc, _, _ = verdict.run(task, scenarios, cands, answer_fn=None, n_judges=0)
    print(f"  autonomous       -> {v_esc.status}  questions={len(v_esc.questions)}")
    assert v_esc.status == "ESCALATE" and v_esc.questions, "unresolved divergence must escalate, not guess"

    # 3) REFUTED — the adversarial judge finds a shared defect in the winning consensus.
    fake_refuted = judge.JudgeResult("refuted", [("_j.py", "assert failed")], 1, "shared length bug")
    v_ref = verdict.decide(cands, con, goldens, [], elicit.rescore(cands, goldens), fake_refuted)
    print(f"  judge-refuted    -> {v_ref.status}  ({v_ref.reason[:50]})")
    assert v_ref.status == "REFUTED", "a grounded judge refutation overrides consensus"

    print("\nS4 composition: PASS — CERTIFIED only on independent agreement + confirmed intent + surviving "
          "the judge; ESCALATE (not guess) on unresolved divergence; REFUTED on a shared defect. Every "
          "verdict carries its confidence basis.")


if __name__ == "__main__":
    test_s4_composition()
