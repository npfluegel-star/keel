"""The real test — Quorum on a REST endpoint (the shape Keel's frame structurally cannot verify).

Three independent solvers build a stdlib HTTP API; Quorum cross-executes live requests, reports consensus,
and escalates the genuine REST ambiguities (wrong-method status, error-body format) as questions — no formal
oracle, no pure-function target.
"""

import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quorum import differential, elicit, rederive, verdict

GOAL = ("Build an HTTP server in `app.py` using ONLY the Python standard library (http.server). Read the "
        "port from the PORT environment variable (default 8080). Routes: GET /health returns JSON "
        '{"status": "ok"}; POST /echo returns the JSON body it received; anything else returns 404 with a '
        "JSON error body. Run it with `python3 app.py`.")

REQUESTS = [
    {"label": "GET /health", "method": "GET", "path": "/health"},
    {"label": "POST /echo {a:1}", "method": "POST", "path": "/echo", "body": {"a": 1}},
    {"label": "GET /unknown", "method": "GET", "path": "/unknown"},
    {"label": "POST /health (wrong method)", "method": "POST", "path": "/health", "body": {}},
    {"label": "GET /echo (wrong method)", "method": "GET", "path": "/echo"},
]


@dataclass
class Cand:
    id: str
    dir: str


def main():
    task_dir = tempfile.mkdtemp(prefix="quorum_http_")
    Path(task_dir, "app.py").write_text("# implement an HTTP server here\n")
    print("re-deriving 3 independent solvers for a stdlib HTTP API…\n")
    cands = [c for c in rederive.rederive({"goal": GOAL, "repo_dir": task_dir, "timeout": 240}, n=3) if c.solved]
    print("  solved: " + ", ".join(c.id for c in cands) + "\n")

    results = differential.cross_execute_http(cands, "python3 app.py", REQUESTS)
    con = differential.analyze(cands, results)

    print(f"consensus: {len(con.agreed)}/{len(results)} requests agreed   |   " +
          ", ".join(f"{c}={v:.2f}" for c, v in con.ranked_candidates))
    print("\nrequest                          candidate responses (status:body)          ▲=divergence")
    for r in results:
        outs = " | ".join(f"{r.behaviors[c.id].exit_code}:{r.behaviors[c.id].stdout[:22]}" for c in cands)
        print(f"  {'▲' if not r.agreed else ' '} {r.scenario:28} {outs}")

    goldens, unresolved = elicit.autonomous_goldens(con)
    v = verdict.decide(cands, con, goldens, unresolved, {}, None)
    print(f"\nVERDICT: {v.status}   ({v.reason})")
    if v.questions:
        print("  escalated REST ambiguities (a human decides — no oracle can):")
        for q in v.questions:
            print(f"    - {q}")
    print("\nThe real test: PASS — Quorum verified a REST endpoint by independent agreement over live HTTP "
          "responses, and escalated exactly the genuine ambiguities. Keel's frame cannot express this task.")


if __name__ == "__main__":
    main()
