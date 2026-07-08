"""HTTP behavior capture (fast, deterministic — injected stdlib servers, no subagents).

Three servers: A and B respond identically; C diverges on /health. cross_execute_http must find agreement on
/echo and /missing and flag /health as the divergence — the same consensus machinery, now on a REST endpoint
(the exact shape Keel's frame cannot verify).
"""

import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
from quorum import differential

BASE = textwrap.dedent('''
    import os, json
    from http.server import BaseHTTPRequestHandler, HTTPServer
    HEALTH = {health!r}
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            self._send(200, HEALTH) if self.path == "/health" else self._send(404, {{"error": "not found"}})
        def do_POST(self):
            if self.path == "/echo":
                n = int(self.headers.get("Content-Length", 0))
                try: data = json.loads(self.rfile.read(n))
                except Exception: data = None
                self._send(200, data)
            else:
                self._send(404, {{"error": "not found"}})
    HTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8080"))), H).serve_forever()
''')

REQUESTS = [{"label": "GET /health", "method": "GET", "path": "/health"},
            {"label": "POST /echo", "method": "POST", "path": "/echo", "body": {"msg": "hi"}},
            {"label": "GET /missing", "method": "GET", "path": "/nope"}]


@dataclass
class Cand:
    id: str
    dir: str


def _mk(health):
    d = tempfile.mkdtemp(prefix="quorum_h_")
    Path(d, "app.py").write_text(BASE.format(health=health))
    return d


def test_http_behavior():
    cands = [Cand("A", _mk({"status": "ok"})), Cand("B", _mk({"status": "ok"})),
             Cand("C", _mk({"status": "healthy"}))]
    results = differential.cross_execute_http(cands, "python3 app.py", REQUESTS)
    con = differential.analyze(cands, results)

    for r in results:
        outs = " | ".join(f"{r.behaviors[c.id].exit_code}:{r.behaviors[c.id].stdout}" for c in cands)
        print(f"  {'▲' if not r.agreed else ' '} {r.scenario:14} {outs}")
    print("  agreement: " + ", ".join(f"{c}={v:.2f}" for c, v in con.ranked_candidates))

    health = next(r for r in results if r.scenario == "GET /health")
    echo = next(r for r in results if r.scenario == "POST /echo")
    assert not health.agreed and len(health.clusters) == 2, "/health must be a 2-way divergence"
    assert echo.agreed, "/echo must reach consensus"
    assert con.agreement["A"] == 1.0 and con.agreement["B"] == 1.0 and con.agreement["C"] < 1.0
    print("HTTP behavior: PASS")


if __name__ == "__main__":
    test_http_behavior()
    print("\nHTTP behavior: PASS — consensus + divergence over live HTTP responses (status + JSON-normalized "
          "body). The same frame that verified pure functions now verifies a REST endpoint.")
