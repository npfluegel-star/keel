"""Pillar 1 — behavioral differential + consensus.

Cross-execute the N candidates on a shared scenario set, cluster by observable-behavior key, and read off:
  - CONSENSUS: scenarios where the independent candidates agree (the emergent oracle).
  - DIVERGENCE: scenarios that split them (a minimal witness → a question for the human in S2).
No candidate is trusted a priori; agreement among independent derivations is the signal.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from quorum import behavior


@dataclass
class ScenarioResult:
    scenario: str
    behaviors: dict                       # candidate_id -> Behavior
    clusters: dict                        # behavior_key -> [candidate_id, …]

    @property
    def agreed(self) -> bool:
        return len(self.clusters) == 1

    @property
    def majority(self):                   # (key, [members]) of the largest cluster
        return max(self.clusters.items(), key=lambda kv: len(kv[1]))

    def sample(self, key):                # a representative Behavior for a cluster key
        return self.behaviors[self.clusters[key][0]]


def cross_execute(candidates: list, scenarios: list, timeout: int = 60) -> list:
    """Run every scenario against every candidate; cluster by behavior. `candidates` need .id and .dir."""
    results = []
    for s in scenarios:
        behs = {c.id: behavior.capture(c.dir, s, timeout) for c in candidates}
        clusters = defaultdict(list)
        for cid, b in behs.items():
            clusters[b.key()].append(cid)
        results.append(ScenarioResult(s, behs, dict(clusters)))
    return results


def cross_execute_http(candidates: list, serve_cmd: str, requests: list, timeout: float = 8) -> list:
    """HTTP variant: start each candidate's server once, issue every request, cluster per request. Each
    request (a {label, method, path, body?}) becomes a scenario. Downstream analysis is identical."""
    per_cand = {c.id: behavior.capture_http_batch(c.dir, serve_cmd, requests, timeout) for c in candidates}
    results = []
    for req in requests:
        behs = {cid: per_cand[cid][req["label"]] for cid in per_cand}
        clusters = defaultdict(list)
        for cid, b in behs.items():
            clusters[b.key()].append(cid)
        results.append(ScenarioResult(req["label"], behs, dict(clusters)))
    return results


@dataclass
class Consensus:
    results: list                         # all ScenarioResult
    agreement: dict = field(default_factory=dict)   # candidate_id -> fraction of scenarios in the majority

    @property
    def agreed(self):
        return [r for r in self.results if r.agreed]

    @property
    def divergences(self):
        return [r for r in self.results if not r.agreed]

    @property
    def ranked_candidates(self):
        return sorted(self.agreement.items(), key=lambda kv: kv[1], reverse=True)


def analyze(candidates: list, results: list) -> Consensus:
    """Score each candidate by how often it lands in the majority behavior cluster (its agreement with the
    independent quorum). Surfaces the divergence witnesses separately."""
    agree = {c.id: 0 for c in candidates}
    scored = 0
    for r in results:
        if not r.behaviors:
            continue
        scored += 1
        _key, members = r.majority
        for cid in members:
            agree[cid] += 1
    agreement = {cid: (n / scored if scored else 0.0) for cid, n in agree.items()}
    return Consensus(results, agreement)
