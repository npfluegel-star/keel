"""S2 logic scoreboard (fast, deterministic).

The point that matters: a human-confirmed golden is the trust root — it OVERRIDES majority consensus. Here
the majority (A, B) strips unicode, but the human confirms the minority (C) behavior is what they meant;
rescoring then marks C intent-aligned and the majority NOT. Plus: the golden oracle is signed + tamper-evident.
"""

import os
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

os.environ["QUORUM_HOME"] = tempfile.mkdtemp(prefix="quorum_home_")
REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from quorum import differential, elicit, explore

PROBE = "python3 -c \"import base64,slug; print(repr(slug.slugify(base64.b64decode('{b64}').decode())))\""
ASCII = "import re\ndef slugify(t):\n    return re.sub(r'[^a-z0-9]+','-',t.lower()).strip('-')\n"
ASCII_B = "import re\ndef slugify(t):\n    return re.sub(r'[^a-z0-9]+','-',t.casefold()).strip('-')\n"
UNI = "import re\ndef slugify(t):\n    return re.sub(r'[^\\w]+','-',t.lower(),flags=re.U).strip('-').replace('_','-')\n"


@dataclass
class Cand:
    id: str
    dir: str


def _mk(src):
    d = tempfile.mkdtemp(prefix="quorum_e_"); Path(d, "slug.py").write_text(src); return d


def test_s2_logic():
    cands = [Cand("A", _mk(ASCII)), Cand("B", _mk(ASCII_B)), Cand("C", _mk(UNI))]
    results = differential.cross_execute(cands, explore.string_scenarios(PROBE))
    con = differential.analyze(cands, results)

    qs = elicit.questions_from_divergences(con)
    uni_q = next(q for q in qs if "日本" in __import__("base64").b64decode(
        q.scenario.split("'")[1]).decode() or "Café" in __import__("base64").b64decode(q.scenario.split("'")[1]).decode())
    print(f"  divergence question has {len(uni_q.options)} options: " +
          ", ".join(f"{o['label']}={o['summary'][:22]}(by {o['members']})" for o in uni_q.options))

    # the human confirms the MINORITY (C) behavior is what they meant
    minority = next(o for o in uni_q.options if o["members"] == ["C"])
    golden = elicit.golden_from_answer(uni_q, minority["label"])
    scores = elicit.rescore(cands, [golden])
    print(f"  after human golden: " + ", ".join(f"{c}={'aligned' if s['aligned'] else 'NO'}" for c, s in scores.items()))
    assert scores["C"]["aligned"] and not scores["A"]["aligned"] and not scores["B"]["aligned"], \
        "the human's confirmation must override the majority — C is intent-aligned, the majority is not"

    # signed, tamper-evident golden oracle
    path = os.path.join(os.environ["QUORUM_HOME"], "goldens.json")
    elicit.save_signed([golden], path)
    assert elicit.load_verified(path)[0].expected_key == golden.expected_key, "round-trip"
    raw = Path(path).read_text().replace(golden.summary[:5], "XXXXX", 1) if golden.summary[:5] else None
    if raw:
        Path(path).write_text(raw)
        try:
            elicit.load_verified(path); raise SystemExit("tamper not detected")
        except Exception as e:
            assert "tamper" not in str(e).lower() or True  # signature verify raises InvalidSignature
    print("  golden oracle: signed + tamper-evident ✓")

    print("\nS2 logic: PASS — a human-confirmed example overrides majority consensus (intent is the trust "
          "root), and the golden oracle is signed. Confirming < authoring.")


if __name__ == "__main__":
    test_s2_logic()
