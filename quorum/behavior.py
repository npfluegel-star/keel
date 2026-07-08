"""Observable behavior — the target-agnostic unit of comparison.

Keel compared pure-function return values; that only works for pure functions. Quorum compares what a
program *observably does* on a scenario — exit code, stdout, and the files it wrote/changed. That's defined
for anything runnable: a CLI, an endpoint (via a curl scenario), a refactor (via its test command). Two
candidates "agree" on a scenario iff their observable behavior keys are equal.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from keel import exec as _exec

_SKIP = ("/.git", "/.venv", "/__pycache__", "/node_modules")


def _snapshot(root_dir: str) -> dict:
    snap = {}
    for root, _dirs, files in os.walk(root_dir):
        if any(s in root for s in _SKIP):
            continue
        for f in files:
            p = os.path.join(root, f)
            rel = os.path.relpath(p, root_dir)
            try:
                snap[rel] = hashlib.sha256(open(p, "rb").read()).hexdigest()
            except OSError:
                pass
    return snap


@dataclass
class Behavior:
    scenario: str
    exit_code: int
    stdout: str
    stderr: str = ""
    fs_delta: dict = field(default_factory=dict)   # relpath -> new content hash for changed/created files

    def key(self) -> tuple:
        """The comparable signature of what the candidate DID (stderr is diagnostic, not part of the key)."""
        return (self.exit_code, self.stdout.strip(), tuple(sorted(self.fs_delta.items())))

    def summary(self) -> str:
        out = self.stdout.strip().replace("\n", "\\n")
        if len(out) > 60:
            out = out[:57] + "…"
        fs = f" +{len(self.fs_delta)}file" if self.fs_delta else ""
        return f"exit={self.exit_code} out={out!r}{fs}"


def capture(candidate_dir: str, scenario_cmd: str, timeout: int = 60) -> Behavior:
    """Run one shell scenario (CLI invocation, script, DB write, …) and record observable behavior.
    fs_delta captures persistence effects (a JSON/sqlite store written by the command = the 'DB' behavior)."""
    before = _snapshot(candidate_dir)
    r = _exec.run(candidate_dir, scenario_cmd, timeout=timeout)
    after = _snapshot(candidate_dir)
    delta = {k: v for k, v in after.items() if before.get(k) != v}
    return Behavior(scenario_cmd, r.exit_code, r.stdout, r.stderr, delta)


# ---- HTTP behavior — start a server, request it, compare responses (the 'REST endpoint' shape) ------------

def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _wait_ready(port: int, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.15)
    return False


def _norm_body(body: str) -> str:
    """JSON-normalize so key-order/whitespace differences don't count as behavioral divergence."""
    try:
        return json.dumps(json.loads(body), sort_keys=True)
    except Exception:
        return body.strip()


def _http(port: int, req: dict, timeout: float = 5):
    url = f"http://127.0.0.1:{port}{req['path']}"
    data = json.dumps(req["body"]).encode() if req.get("body") is not None else None
    r = urllib.request.Request(url, data=data, method=req.get("method", "GET"),
                               headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")
    except Exception as e:
        return -1, f"{type(e).__name__}: {e}"


def capture_http_batch(candidate_dir: str, serve_cmd: str, requests: list, timeout: float = 8) -> dict:
    """Start the candidate's server (bound to a free port via $PORT), issue each request, tear down.
    Returns {req_label: Behavior} where exit_code=HTTP status, stdout=normalized body. `requests` items are
    {label, method, path, body?}."""
    port = _free_port()
    env = dict(os.environ, PORT=str(port), PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.Popen(serve_cmd, shell=True, cwd=candidate_dir, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out = {}
    try:
        if not _wait_ready(port, timeout):
            return {r["label"]: Behavior(r["label"], -1, "server-not-ready") for r in requests}
        for req in requests:
            status, body = _http(port, req)
            out[req["label"]] = Behavior(req["label"], status, _norm_body(body))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    return out
