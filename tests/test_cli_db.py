"""CLI + DB behavior capture (fast, deterministic).

A stateful todo CLI: `add` writes a JSON store (the 'DB'), `list` prints it. Behavior capture records both
stdout (CLI) and the persisted file via fs_delta (DB). Two candidates agree; one diverges on BOTH storage
format and list output — and cross_execute surfaces each. Scenarios run in order, so DB state persists.
"""

import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from quorum import differential

# A/B: store as a JSON list, print numbered.  C: store as {"items": [...]}, print bulleted.
LIST_STORE = textwrap.dedent('''
    import sys, json, os
    P = "todos.json"
    def load():
        return json.load(open(P)) if os.path.exists(P) else []
    def save(x): json.dump(x, open(P, "w"))
    cmd = sys.argv[1]
    if cmd == "add":
        t = load(); t.append(sys.argv[2]); save(t); print("added")
    elif cmd == "list":
        for i, x in enumerate(load(), 1): print(f"{i}. {x}")
''')
LIST_STORE_B = LIST_STORE.replace('print("added")', 'print("added")  # variant B, same behavior')
DICT_STORE = textwrap.dedent('''
    import sys, json, os
    P = "todos.json"
    def load():
        return json.load(open(P))["items"] if os.path.exists(P) else []
    def save(x): json.dump({"items": x}, open(P, "w"))
    cmd = sys.argv[1]
    if cmd == "add":
        t = load(); t.append(sys.argv[2]); save(t); print("added")
    elif cmd == "list":
        for x in load(): print(f"- {x}")
''')

SCENARIOS = ['python3 todo.py add "buy milk"', 'python3 todo.py add "call bob"', "python3 todo.py list"]


@dataclass
class Cand:
    id: str
    dir: str


def _mk(src):
    d = tempfile.mkdtemp(prefix="quorum_cli_"); Path(d, "todo.py").write_text(src); return d


def test_cli_db_behavior():
    cands = [Cand("A", _mk(LIST_STORE)), Cand("B", _mk(LIST_STORE_B)), Cand("C", _mk(DICT_STORE))]
    results = differential.cross_execute(cands, SCENARIOS)
    con = differential.analyze(cands, results)

    for r in results:
        outs = " | ".join((r.behaviors[c.id].stdout.strip().replace("\n", ",") or "-") +
                          ("+db" if r.behaviors[c.id].fs_delta else "") for c in cands)
        print(f"  {'▲' if not r.agreed else ' '} {r.scenario:32} {outs}")
    print("  agreement: " + ", ".join(f"{c}={v:.2f}" for c, v in con.ranked_candidates))

    add1 = results[0]     # first add: A/B write the same file; C writes {"items":[...]} -> DB divergence
    listing = results[2]  # list output: numbered vs bulleted -> CLI divergence
    assert any(b.fs_delta for b in add1.behaviors.values()), "the JSON store (DB) is captured via fs_delta"
    assert not add1.agreed, "C's different storage format is a DB-state divergence"
    assert not listing.agreed, "C's different list format is a CLI-output divergence"
    assert con.agreement["A"] == 1.0 and con.agreement["C"] < 1.0

    print("\nCLI + DB behavior: PASS — stdout AND persisted-file (DB) behavior captured and diffed; the "
          "storage-format and output-format divergences both surface. Same frame, no oracle.")


if __name__ == "__main__":
    test_cli_db_behavior()
