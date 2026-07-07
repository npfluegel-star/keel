"""The trust ledger — the artifact a human audits instead of taking the agent's word.

Every verify attempt appends its grounded verdict + evidence to `.keel/ledger.jsonl`. The output of a
Keel-gated run is not just "done" — it's a durable, append-only record of the execution evidence that
earned each "done". Trust by proof, not by assertion."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict

from keel.spec import KEEL_DIR


def append(project_dir: str, verdict) -> None:
    os.makedirs(os.path.join(project_dir, KEEL_DIR), exist_ok=True)
    entry = {
        "ts": time.time(),
        "passed": verdict.passed,
        "reason": verdict.reason,
        "evidence": [asdict(e) for e in verdict.evidence],
    }
    with open(os.path.join(project_dir, KEEL_DIR, "ledger.jsonl"), "a") as f:
        f.write(json.dumps(entry) + "\n")
