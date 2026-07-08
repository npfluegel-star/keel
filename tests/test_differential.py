"""S1 logic scoreboard (fast, deterministic — injected candidates, no subagents).

Three candidates: A and B are behaviorally identical (ASCII slug); C keeps unicode. Consensus must find
agreement on ASCII inputs, flag the unicode input as a divergence, and rank A/B (the majority) above C.
"""

import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from quorum import differential, explore

PROBE = "python3 -c \"import base64,slug; print(repr(slug.slugify(base64.b64decode('{b64}').decode())))\""

ASCII_SLUG = textwrap.dedent('''
    import re
    def slugify(text):
        return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')
''')
ASCII_SLUG_B = textwrap.dedent('''
    import re
    def slugify(text):
        s = text.lower()
        s = ''.join(ch if (ch.isascii() and ch.isalnum()) else '-' for ch in s)
        return re.sub(r'-+', '-', s).strip('-')
''')
UNICODE_SLUG = textwrap.dedent('''
    import re
    def slugify(text):
        return re.sub(r'[^\\w]+', '-', text.lower(), flags=re.UNICODE).strip('-').replace('_', '-')
''')


@dataclass
class Cand:
    id: str
    dir: str


def _mk(src):
    d = tempfile.mkdtemp(prefix="quorum_t_")
    Path(d, "slug.py").write_text(src)
    return d


def test_s1_logic():
    cands = [Cand("A", _mk(ASCII_SLUG)), Cand("B", _mk(ASCII_SLUG_B)), Cand("C", _mk(UNICODE_SLUG))]
    scenarios = explore.string_scenarios(PROBE)
    results = differential.cross_execute(cands, scenarios)
    con = differential.analyze(cands, results)

    print(f"  scenarios: {len(results)}   agreed: {len(con.agreed)}   divergences: {len(con.divergences)}")
    print(f"  agreement: " + ", ".join(f"{cid}={v:.2f}" for cid, v in con.ranked_candidates))
    div = explore.rank_divergences(con)
    for r in div[:3]:
        outs = {tuple(v)[0]: r.behaviors[tuple(v)[0]].stdout.strip() for k, v in r.clusters.items()}
        print(f"  ▲ divergence: {[r.behaviors[m].stdout.strip() for m in r.behaviors]}")

    assert len(con.agreed) >= len(results) - 3, "most scenarios should reach consensus"
    assert con.divergences, "the unicode input must produce a divergence"
    assert con.agreement["A"] == 1.0 and con.agreement["B"] == 1.0, "A and B are the agreeing majority"
    assert con.agreement["C"] < 1.0, "C (unicode) must be a minority somewhere"
    assert any(len(r.clusters) == 2 for r in div), "at least one clean 2-way split"

    print("\nS1 logic: PASS — behavioral consensus found; the divergence witness is surfaced; the agreeing "
          "majority is ranked above the outlier. No human-authored oracle used.")


if __name__ == "__main__":
    test_s1_logic()
