"""S4 capstone — the whole frame, end to end, on a real ambiguous task.

Phase 1 (no --answers): re-derive N independent solvers for `truncate`, cross-execute, save state, and print
the real divergences as human questions.
Phase 2 (--answers '<json>'): apply the human's confirmed answers -> goldens -> rescore -> adversarial judge
(grounded length-bound probe) -> a justified verdict with its confidence basis.

A verdict Keel's frame structurally cannot produce: no formal oracle, a real multi-answer task, intent
resolved by a cheap human confirmation, correctness backed by independent agreement + a grounded judge.
"""

import base64
import json
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quorum import differential, elicit, judge, rederive, verdict

STATE = Path(__file__).resolve().parents[1] / ".capstone.json"
GOAL = ("Implement `truncate(text, n)` in `tr.py`: shorten `text` to at most `n` characters, adding an "
        "ellipsis if it had to shorten. Return a str.")
CASES = [("Hello, world!", 8), ("Hello, world!", 5), ("edge", 1), ("edge", 3),
         ("The quick brown fox", 10), ("abcdefg", 6), ("Hi", 8), ("", 5)]

LEN_PROBE = textwrap.dedent('''
    import tr
    def test_len_bound():
        for t, n in [("Hello, world!", 5), ("abcdefg", 6), ("The quick brown fox", 10), ("edge", 1), ("x"*50, 7)]:
            r = tr.truncate(t, n)
            assert len(r) <= n, f"truncate({t!r},{n}) -> {r!r} len {len(r)} > {n}"
''')


@dataclass
class Cand:
    id: str
    dir: str


def scn(text, n):
    b = base64.b64encode(text.encode()).decode()
    return f"python3 -c \"import base64,tr; print(repr(tr.truncate(base64.b64decode('{b}').decode(), {n})))\""


def phase1():
    task_dir = tempfile.mkdtemp(prefix="quorum_cap_")
    Path(task_dir, "tr.py").write_text("def truncate(text, n):\n    raise NotImplementedError\n")
    print("re-deriving 3 independent solvers for truncate…")
    cands = [c for c in rederive.rederive({"goal": GOAL, "repo_dir": task_dir, "timeout": 240}, n=3) if c.solved]
    label = {scn(t, n): f"truncate({t!r}, {n})" for t, n in CASES}
    scenarios = [scn(t, n) for t, n in CASES]
    results = differential.cross_execute(cands, scenarios)
    con = differential.analyze(cands, results)
    qs = elicit.questions_from_divergences(con)
    STATE.write_text(json.dumps({
        "candidates": [{"id": c.id, "dir": c.dir} for c in cands],
        "questions": [{"scenario": q.scenario, "label": label[q.scenario],
                       "options": q.options} for q in qs]}, indent=2))
    print(f"\n{len(cands)} solvers agreed on {len(con.agreed)}/{len(results)} scenarios. "
          f"{len(qs)} divergence(s) need a human decision:\n")
    for i, q in enumerate(qs):
        print(f"  Q{i+1}: {label[q.scenario]}")
        for o in q.options:
            print(f"       {o['label']}) {o['summary']}   (produced by {o['members']})")
    print(f"\nstate saved to {STATE}. Run phase 2 with --answers to certify.")


def phase2(answers: dict):
    st = json.loads(STATE.read_text())
    cands = [Cand(c["id"], c["dir"]) for c in st["candidates"]]
    qmap = {q["scenario"]: q for q in st["questions"]}
    goldens = []
    for scenario, label in answers.items():
        q = qmap[scenario]
        opt = next(o for o in q["options"] if o["label"] == label)
        goldens.append(elicit.Golden(scenario, opt["key"], opt["summary"], source="human"))
    unresolved = [q["scenario"] for q in st["questions"] if q["scenario"] not in answers]
    rescore = elicit.rescore(cands, goldens)
    # sign the human-confirmed oracle (durable, tamper-evident)
    elicit.save_signed(goldens, str(STATE.parent / ".capstone_goldens.json"))

    # rebuild a minimal consensus over just the golden scenarios to score agreement + run the judge on winner
    results = differential.cross_execute(cands, [g.scenario for g in goldens]) if goldens else []
    con = differential.analyze(cands, results)
    winner = max((c for c in cands if rescore.get(c.id, {}).get("aligned", True)),
                 key=lambda c: con.agreement.get(c.id, 0), default=cands[0])
    jres = judge.judge_consensus(winner.dir, {"_judge_len.py": LEN_PROBE})
    v = verdict.decide(cands, con, goldens, unresolved, rescore, jres)
    print(f"\nVERDICT: {v.status}   winner={v.winner}")
    print(f"  reason: {v.reason}")
    print(f"  confidence basis: {v.basis}")
    print(f"  aligned with human intent: " +
          ", ".join(f"{c}={'yes' if s['aligned'] else 'NO'}" for c, s in rescore.items()))
    if v.questions:
        print(f"  still open (escalated): {len(v.questions)}")


if __name__ == "__main__":
    if "--answers" in sys.argv:
        phase2(json.loads(sys.argv[sys.argv.index("--answers") + 1]))
    else:
        phase1()
