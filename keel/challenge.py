"""Layer 5 — optimistic finality + symbolic bonds. The residual backstop.

No upfront oracle is complete (Rice). So instead of "prove correct before accepting", accept optimistically
and make being-wrong *catchable and costly*: a certified result is PROVISIONAL for a challenge window; any
independent challenger can submit a counterexample and, if it exposes a real defect, win a bond and flip the
result to REFUTED. Finality requires surviving the window + N independent challenge rounds. This is how
optimistic rollups / TrueBit / bug bounties verify what can't be fully re-checked upfront.

v1 uses a SYMBOLIC bond (accounting in a ledger) behind an `Escrow` interface, so a real escrow (crypto /
payments) drops in later. Challenges are differential: a challenger submits an input; it's a valid defect
iff target(input) != reference(input) — un-gameable, no trust in the challenger's own test.
"""

from __future__ import annotations

import json
import os
import sys
import time

from keel import exec as _exec
from keel.spec import KEEL_DIR

_STATE = "finality.json"


class Escrow:
    def stake(self, party: str, amount: float): ...
    def award(self, winner: str, amount: float): ...


class LedgerEscrow(Escrow):
    """Symbolic bond: credits/debits in a JSON ledger. Swap for a real escrow later (same interface)."""

    def __init__(self, path: str):
        self.path = path
        self.bal = json.load(open(path)) if os.path.exists(path) else {}

    def _save(self):
        with open(self.path, "w") as f:
            json.dump(self.bal, f)

    def stake(self, party, amount):
        self.bal[party] = self.bal.get(party, 0.0) - amount
        self.bal["_pool"] = self.bal.get("_pool", 0.0) + amount
        self._save()

    def award(self, winner, amount):
        self.bal["_pool"] = self.bal.get("_pool", 0.0) - amount
        self.bal[winner] = self.bal.get(winner, 0.0) + amount
        self._save()


def _state_path(project_dir):
    return os.path.join(project_dir, KEEL_DIR, _STATE)


def _load(project_dir):
    return json.load(open(_state_path(project_dir)))


def _save(project_dir, s):
    os.makedirs(os.path.join(project_dir, KEEL_DIR), exist_ok=True)
    with open(_state_path(project_dir), "w") as f:
        json.dump(s, f, indent=2)


def open_finality(project_dir, acc, submitter="agent", bond=100.0, now=None):
    fin = getattr(acc, "finality", None) or {}
    escrow = LedgerEscrow(os.path.join(project_dir, KEEL_DIR, "bonds.json"))
    escrow.stake(submitter, bond)                              # the submitter backs the claim with a bond
    s = {"status": "provisional", "opened_at": now if now is not None else time.time(),
         "window_s": fin.get("challenge_window_s", 86400),
         "min_surviving_rounds": fin.get("min_surviving_rounds", 2),
         "rounds_survived": 0, "bond": bond, "submitter": submitter,
         "target": (acc.properties or {}).get("target"), "reference": (acc.properties or {}).get("reference"),
         "properties": acc.properties or {}, "challenges": []}
    _save(project_dir, s)
    return s


def _differential(project_dir, target, reference, args):
    mod, fn = target.split(":")
    driver = (f"import importlib\n_m=importlib.import_module('{mod}')\n_fn=getattr(_m,'{fn}')\n"
              f"_ns={{}}\nexec({reference!r},_ns)\n_ref=_ns.get('reference') or next(v for v in _ns.values() if callable(v))\n"
              f"import sys\nsys.exit(0 if _fn(*{args!r})==_ref(*{args!r}) else 1)\n")
    path = os.path.join(project_dir, "_keel_challenge.py")
    with open(path, "w") as f:
        f.write(driver)
    try:
        r = _exec.run(project_dir, f"{sys.executable} {os.path.basename(path)}")
    finally:
        os.remove(path)
    return r.ok   # True => fn == reference (no defect); False => defect exposed


def submit_challenge(project_dir, args, challenger="challenger"):
    s = _load(project_dir)
    if s["status"] != "provisional":
        return s["status"]
    no_defect = _differential(project_dir, s["target"], s["reference"], list(args))
    if not no_defect:                                          # counterexample exposed a real defect
        s["status"] = "refuted"
        s["challenges"].append({"by": challenger, "args": list(args), "result": "won"})
        LedgerEscrow(os.path.join(project_dir, KEEL_DIR, "bonds.json")).award(challenger, s["bond"])
        _save(project_dir, s)
        return "won"
    # only INDEPENDENT challengers count toward finality — the submitter can't Sybil its way to final (6E).
    independent = challenger != s["submitter"]
    if independent:
        s["rounds_survived"] += 1
    s["challenges"].append({"by": challenger, "args": list(args), "result": "survived",
                            "counts": independent})
    _save(project_dir, s)
    return "survived"


def finalize(project_dir, now=None):
    s = _load(project_dir)
    if s["status"] != "provisional":
        return s["status"]
    # Finality requires surviving an INDEPENDENT adversarial fuzz the submitter didn't choose (6E). Even if
    # the agent self-dealt passing challenges, an independent fuzzer probes the whole space here.
    if s.get("properties", {}).get("target"):
        from keel import property as _property
        ok, detail = _property.fuzz_refute(project_dir, s["properties"])
        if not ok:
            s["status"] = "refuted"
            s["challenges"].append({"by": "independent-fuzz", "result": "won", "detail": detail.strip()[-120:]})
            _save(project_dir, s)
            return "refuted"
    now = now if now is not None else time.time()
    if now - s["opened_at"] >= s["window_s"] and s["rounds_survived"] >= s["min_surviving_rounds"]:
        s["status"] = "final"
        _save(project_dir, s)
    return s["status"]
