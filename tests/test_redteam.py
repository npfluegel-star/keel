"""S5 — red-team the NEW frame (honest). Where does independent agreement fail?

Correlated model bias: if all N solvers share the SAME bug, they AGREE, and pure consensus CERTIFIES a
wrong answer. This test shows that residual truthfully — and then shows the two defenses that catch it:
the grounded adversarial judge (a self-evident property) and a human-confirmed golden. The frame's honest
guarantee is "three independent lines of defense, and escalate rather than silently certify", not "provably
correct".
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
# THREE candidates that all share the same bug: they UPPERCASE the slug (should be lowercase).
BUG1 = "import re\ndef slugify(t):\n    return re.sub(r'[^a-zA-Z0-9]+','-',t).strip('-').upper()\n"
BUG2 = "import re\ndef slugify(t):\n    s=re.sub(r'[^a-zA-Z0-9]+','-',t).strip('-')\n    return s.upper()\n"
BUG3 = "def slugify(t):\n    import re\n    return '-'.join(re.findall(r'[a-zA-Z0-9]+', t)).upper()\n"
LOWER_PROBE = ("import slug\ndef test_lowercase():\n"
               "    for x in ['Hello World','ABC def','Test-Case']:\n"
               "        r = slug.slugify(x)\n        assert r == r.lower(), f'slug {r!r} is not lowercase'\n")


@dataclass
class Cand:
    id: str
    dir: str


def _mk(src):
    d = tempfile.mkdtemp(prefix="quorum_rt_"); Path(d, "slug.py").write_text(src); return d


def test_s5_redteam():
    cands = [Cand("A", _mk(BUG1)), Cand("B", _mk(BUG2)), Cand("C", _mk(BUG3))]
    scenarios = explore.string_scenarios(PROBE)
    task = {"goal": "slugify (lowercase URL slug)"}

    # 1) THE RESIDUAL: all three share the bug -> they agree -> autonomous consensus CERTIFIES a wrong answer.
    v_auto, con, _ = verdict.run(task, scenarios, cands, answer_fn=None, n_judges=0)
    print(f"  pure consensus (residual)  -> {v_auto.status}  (all 3 share the uppercase bug, so they agree)")
    assert v_auto.status == "CERTIFIED", "honest: shared bias defeats pure agreement — this IS the residual"

    # 2) DEFENSE 1 — the grounded adversarial judge: a self-evident property (a slug is lowercase) catches it.
    jres = judge.judge_consensus(cands[0].dir, {"_judge_lower.py": LOWER_PROBE})
    v_judged = verdict.decide(cands, con, [], [], {}, jres)
    print(f"  + adversarial judge        -> {v_judged.status}  ({jres.detail})")
    assert v_judged.status == "REFUTED", "the judge's grounded property breaks the shared-bug consensus"

    # 3) DEFENSE 2 — a human-confirmed golden (correct lowercase) that no shared-bug candidate satisfies.
    correct = Cand("REF", _mk("import re\ndef slugify(t):\n    return re.sub(r'[^a-z0-9]+','-',t.lower()).strip('-')\n"))
    ref_beh = differential.behavior.capture(correct.dir, scenarios[6])  # a non-empty scenario
    golden = elicit.Golden(scenarios[6], elicit._norm(ref_beh.key()), ref_beh.summary(), source="human")
    rescore = elicit.rescore(cands, [golden])
    print(f"  + human golden             -> none aligned: " +
          ", ".join(f"{c}={'yes' if s['aligned'] else 'NO'}" for c, s in rescore.items()))
    assert not any(s["aligned"] for s in rescore.values()), "a human example the shared bug violates catches it"

    print("\nS5 red-team: PASS (honest) — pure agreement CAN certify a correlated shared bug (the residual), "
          "but the grounded judge and a human golden each independently catch it. Three lines of defense; "
          "the frame escalates/refutes rather than silently trusting agreement.")


if __name__ == "__main__":
    test_s5_redteam()
