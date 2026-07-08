"""Pillar 2 — confirmed-example intent capture.

A divergence from Pillar 1 is either a bug or an ambiguity in the intent. Either way the resolution is the
same: show the human the concrete disagreement and let them CONFIRM the right behavior (confirming ≪
authoring a spec). The confirmed answer becomes a GOLDEN EXAMPLE — a durable, human-rooted, signed test.
Goldens (a) pick the intent-aligned candidate, and (b) accumulate into the trustworthy oracle Keel made a
human hand-author. Autonomous fallback: strong consensus can stand in as a golden; unresolved divergences
are flagged "human decision needed", never silently guessed.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from quorum import behavior


def _norm(key):
    """JSON-canonical form of a behavior key (tuples -> lists) so in-memory == round-tripped."""
    return json.loads(json.dumps(list(key)))


@dataclass
class Question:
    scenario: str
    options: list          # [{label, summary, key (list form), members}]


@dataclass
class Golden:
    scenario: str
    expected_key: list     # behavior key (json-safe: [exit, stdout, [[path,hash],…]])
    summary: str
    source: str = "human"


def questions_from_divergences(consensus) -> list:
    """One question per divergence witness — options are the distinct observed behaviors + who produced them."""
    qs = []
    for r in consensus.divergences:
        opts = []
        for i, (key, members) in enumerate(sorted(r.clusters.items(), key=lambda kv: -len(kv[1]))):
            b = r.sample(key)
            opts.append({"label": chr(65 + i), "summary": b.summary(),
                         "key": _norm(key), "members": members})
        qs.append(Question(r.scenario, opts))
    return qs


def golden_from_answer(question: Question, chosen_label: str) -> Golden:
    opt = next(o for o in question.options if o["label"] == chosen_label)
    return Golden(question.scenario, opt["key"], opt["summary"], source="human")


def autonomous_goldens(consensus, min_fraction: float = 1.0):
    """No human available: take unanimous (or ≥min_fraction) consensus as provisional goldens; return the
    unresolved divergences separately (flagged, never guessed)."""
    goldens, unresolved = [], []
    n = len(consensus.agreement) or 1
    for r in consensus.results:
        key, members = r.majority
        if len(members) / n >= min_fraction:
            goldens.append(Golden(r.scenario, _norm(key), r.sample(key).summary(), source="consensus"))
        elif not r.agreed:
            unresolved.append(r.scenario)
    return goldens, unresolved


def satisfies(candidate, golden: Golden, timeout: int = 60) -> bool:
    return _norm(behavior.capture(candidate.dir, golden.scenario, timeout).key()) == golden.expected_key


def rescore(candidates: list, goldens: list, timeout: int = 60) -> dict:
    """For each candidate, how many confirmed goldens it satisfies. A candidate that violates a human-
    confirmed golden is NOT intent-aligned, regardless of consensus."""
    out = {}
    for c in candidates:
        hits = [satisfies(c, g, timeout) for g in goldens]
        out[c.id] = {"pass": sum(hits), "of": len(goldens), "aligned": all(hits)}
    return out


# ---- durable, signed golden oracle (trust root lives outside the repo, like Keel's integrity) -------------

def _home() -> str:
    d = os.environ.get("QUORUM_HOME", os.path.expanduser("~/.quorum"))
    os.makedirs(d, exist_ok=True)
    return d


def _key() -> Ed25519PrivateKey:
    path = os.path.join(_home(), "golden_key")
    if not os.path.exists(path):
        k = Ed25519PrivateKey.generate()
        with open(path, "wb") as f:
            f.write(k.private_bytes_raw())
        os.chmod(path, 0o600)
    return Ed25519PrivateKey.from_private_bytes(open(path, "rb").read())


def _canonical(goldens: list) -> bytes:
    return json.dumps([g.__dict__ for g in goldens], sort_keys=True).encode()


def save_signed(goldens: list, path: str) -> None:
    k = _key()
    body = _canonical(goldens)
    manifest = {"goldens": [g.__dict__ for g in goldens],
                "pub": k.public_key().public_bytes_raw().hex(),
                "sig": k.sign(body).hex()}
    with open(path, "w") as f:
        json.dump(manifest, f, indent=2)


def load_verified(path: str) -> list:
    """Load goldens only if the signature matches — a tampered/forged oracle raises."""
    m = json.load(open(path))
    goldens = [Golden(**g) for g in m["goldens"]]
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(m["pub"])).verify(
        bytes.fromhex(m["sig"]), _canonical(goldens))
    if bytes.fromhex(m["pub"]) != _key().public_key().public_bytes_raw():
        raise ValueError("golden oracle signed by an untrusted key")
    return goldens
