"""One-off experiment: force a real, non-leaf-eligible task through the FULL Quorum
4-pillar composition and compare the verdict to the leaf verifier alone.

Task: a stdin/stdout CLI `ledger.py` (I/O + parsing + error handling + a policy-
ambiguous "overdrawn" flag) — deliberately NOT a pure function, so Keel's formal
ladder cannot touch it. Candidates were produced by 4 INDEPENDENT solver subagents
(fresh contexts, one approach hint each), faithful to quorum.rederive's mechanism.

This script does NOT modify any pillar module. It calls them as-is:
  differential.cross_execute / analyze  (S1)
  elicit.questions_from_divergences / autonomous_goldens / rescore  (S2)
  judge.judge_consensus  (S3)
  verdict.decide  (S4)
and quorum.leaf.grounded_leaf (the leaf) for the comparison.
"""

import base64
import json
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)

from quorum import differential, elicit, verdict  # noqa: E402


@dataclass
class Cand:
    id: str
    dir: str


CANDS = [Cand("cand0", "/tmp/pct_cand0"), Cand("cand1", "/tmp/pct_cand1"),
         Cand("cand2", "/tmp/pct_cand2"), Cand("cand3", "/tmp/pct_cand3")]

# Drive the CLI over stdin and print "<returncode>|<stdout>" so behavior.capture
# clusters candidates by the CLI's observable (exit, output). No files are written,
# so fs_delta stays empty and does not pollute the behavior key.
DRIVER = (
    "python3 -c \"import base64,subprocess,sys;"
    "inp=base64.b64decode('{b64}').decode();"
    "r=subprocess.run([sys.executable,'ledger.py'],input=inp,capture_output=True,text=True);"
    "sys.stdout.write(str(r.returncode)+'|'+r.stdout.strip())\""
)

# (label, stdin) — a mix of common cases (should reach consensus) and edge cases
# (should split independent implementations).
INPUTS = [
    ("common_deposit_withdraw", "100\n-40"),
    ("empty_input", ""),
    ("exactly_zero", "100\n-100"),
    ("dip_then_recover", "-50\n100"),        # final>0 but was negative en route
    ("decimals", "10.50\n-5.25"),
    ("leading_plus_zero", "+12\n-12"),
    ("blank_line_middle", "100\n\n-40"),
    ("negative_zero", "-0.0"),
    ("whitespace_pad", "  100  \n  -40 "),
    ("big_number", "99999999999999999999"),
    ("scientific_lower", "1e3"),             # edge: is 1e3 a valid amount?
    ("scientific_upper", "1E1"),             # edge
    ("nan_token", "nan"),                    # edge: NaN
    ("infinity_token", "Infinity"),          # edge
    ("malformed_word", "abc"),               # edge: not a number
]


_LABELS = {}   # exact scenario-command -> label (commands are unique per input)


def scenarios():
    out = []
    for label, text in INPUTS:
        b64 = base64.b64encode(text.encode()).decode()
        cmd = DRIVER.replace("{b64}", b64)
        _LABELS[cmd] = label
        out.append(cmd)
    return out


def label_of(scenario_cmd):
    return _LABELS.get(scenario_cmd, "?")


def main():
    scen = scenarios()
    results = differential.cross_execute(CANDS, scen, timeout=30)
    con = differential.analyze(CANDS, results)

    print("=== S1 rederive + differential ===")
    print(f"candidates: {len(CANDS)}   scenarios: {len(results)}   "
          f"agreed: {len(con.agreed)}   divergences: {len(con.divergences)}")
    print("agreement: " + ", ".join(f"{cid}={v:.2f}" for cid, v in con.ranked_candidates))
    print()
    print("per-scenario behavior (exit|stdout):")
    for r in results:
        lab = label_of(r.scenario)
        tag = "AGREE " if r.agreed else "SPLIT "
        cells = " | ".join(f"{cid}:{r.behaviors[cid].stdout.strip()!r}" for cid in
                            [c.id for c in CANDS])
        print(f"  {tag}{lab:24s} {cells}")
    print()

    print("=== S2 elicit — divergence witnesses become questions ===")
    qs = elicit.questions_from_divergences(con)
    for q in qs:
        print(f"  ? {label_of(q.scenario)}:")
        for o in q.options:
            print(f"      [{o['label']}] {o['summary']}  (candidates {o['members']})")
    print()

    # Autonomous fallback (no human): consensus-as-golden + flag the unresolved.
    goldens, unresolved = elicit.autonomous_goldens(con)
    print(f"autonomous goldens (unanimous scenarios): {len(goldens)}")
    print(f"unresolved divergences (would ESCALATE): {[label_of(s) for s in unresolved]}")
    print()

    rescore = elicit.rescore(CANDS, goldens, timeout=30) if goldens else {}

    # S4 — autonomous verdict (no human answers, no judge yet).
    v_auto = verdict.decide(CANDS, con, goldens, unresolved, rescore, judge_result=None)
    print("=== S4 verdict (autonomous, no human, no judge) ===")
    print(f"  status={v_auto.status}  winner={v_auto.winner}")
    print(f"  reason={v_auto.reason}")
    print(f"  basis={json.dumps(v_auto.basis)}")
    print(f"  escalated questions={[label_of(s) for s in v_auto.questions]}")
    print()

    # Save state the judge phase needs.
    top = con.ranked_candidates[0][0]
    print(f"consensus winner (highest agreement): {top}")
    Path("/tmp/pct_state.json").write_text(json.dumps({
        "winner": top,
        "winner_dir": next(c.dir for c in CANDS if c.id == top),
        "unresolved": [label_of(s) for s in unresolved],
        "agreement": dict(con.ranked_candidates),
    }))


if __name__ == "__main__":
    main()
