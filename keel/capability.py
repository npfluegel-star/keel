"""Layer 6 — capability confinement. Close the side-effect blind spot (red-team 6B).

The property/proof oracles check RETURN VALUES; code can return the right value and still write a file,
hit the network, or spawn a process. This runs the target under a PEP-578 audit hook that records
forbidden effects while it executes; the SIGNED contract declares the allowed capabilities (default:
PURE — none). Any undeclared effect → refuted.

Honest scope: an audit hook observes Python-level events (detection), not OS-level containment — a real
deployment pairs it with a sandbox (seccomp / container / gVisor). It closes the demonstrated
return-value blindness and forces effects to be declared, not hidden.
"""

from __future__ import annotations

import os
import sys

from keel import exec as _exec


def build_effect_driver(target: str, inputs: list, allowed: dict) -> str:
    mod, fn = target.split(":")
    return f'''import sys, importlib
_V = []; _on = [False]; _ALLOW = {allowed!r}
def _h(ev, a):
    if not _on[0]:
        return
    if ev == "open":
        m = a[1] if len(a) > 1 and a[1] else ""
        if m and any(c in m for c in "wax+") and not _ALLOW.get("fs_write"):
            _V.append(("fs_write", str(a[0])))
    elif ev in ("socket.connect", "socket.getaddrinfo", "urllib.Request") and not _ALLOW.get("network"):
        _V.append(("network", ev))
    elif ev in ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn") and not _ALLOW.get("exec"):
        _V.append(("exec", ev))
    elif ev in ("os.remove", "os.rename", "os.unlink", "os.mkdir", "os.rmdir", "shutil.rmtree", "os.chmod") and not _ALLOW.get("fs_write"):
        _V.append(("fs_mutate", ev))
sys.addaudithook(_h)
_on[0] = True
_m = importlib.import_module({mod!r}); _fn = getattr(_m, {fn!r})
for args in {inputs!r}:
    try:
        _fn(*args)
    except Exception:
        pass
_on[0] = False
if _V:
    print("CAPABILITY VIOLATION", _V[:5]); sys.exit(1)
print("effects OK")
'''


def check_capabilities(project_dir: str, props: dict, allowed: dict, inputs: list = None):
    """Returns (ok, detail). ok=False => the code produced an effect not in `allowed`."""
    if not props or not props.get("target"):
        return True, "no target"
    inputs = inputs or [(2, 3), (0, 0), (-1, 1), (123, 456)]
    path = os.path.join(project_dir, "_keel_cap.py")
    with open(path, "w") as f:
        f.write(build_effect_driver(props["target"], inputs, allowed or {}))
    try:
        r = _exec.run(project_dir, f"{sys.executable} {os.path.basename(path)}")
    finally:
        os.remove(path)
    return r.ok, r.tail
