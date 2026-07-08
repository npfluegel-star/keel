"""Pillar 1 — divergence-maximizing exploration.

Consensus is only as informative as the scenarios you probe. This hunts for scenarios that SPLIT the
candidates — the highest-value inputs, because a divergence is either a bug in some candidate or an
ambiguity in the intent (a question for the human in S2). Two engines:

  - structured: a generic edge-input generator for scalar/string tasks (cheap, no model).
  - llm_propose: a Claude subagent reads the N candidate implementations and proposes scenario COMMANDS it
    predicts will diverge (general / target-agnostic — works for CLIs, endpoints, etc.).
"""

from __future__ import annotations

import base64
import json
import subprocess

# generic edge inputs — where independent string implementations most often disagree.
EDGE_STRINGS = ["", " ", "   ", "\t", "a", "A", "Hello World", "  lead/trail  ", "MiXeD CaSe",
                "unicode: Café Münchén 日本", "punct!@#$%^&*()", "multi   spaces", "--dashes--",
                "___under___", "a" * 200, "123 456", "already-a-slug"]


def rank_divergences(consensus) -> list:
    """The divergence witnesses, most-split first (a scenario producing k behavior clusters is a k-way split)."""
    return sorted(consensus.divergences, key=lambda r: len(r.clusters), reverse=True)


def string_scenarios(probe_template: str, inputs=None) -> list:
    """Turn string inputs into shell-safe scenario commands via a probe template containing `{b64}`
    (base64 of the input, decoded inside the probe). Example template:
      python3 -c "import base64,slug; print(repr(slug.slugify(base64.b64decode('{b64}').decode())))"
    """
    out = []
    for text in (inputs or EDGE_STRINGS):
        b = base64.b64encode(text.encode()).decode()
        out.append(probe_template.replace("{b64}", b))
    return out


_PROPOSE_SYS = (
    "You are a differential test explorer. You are given several independent implementations of the SAME "
    "task. Propose shell scenario COMMANDS that exercise them and print observable output, chosen to MAXIMIZE "
    "the chance the implementations disagree (focus on edge cases, boundaries, unusual inputs). Each command "
    "must run inside a candidate's directory and print to stdout. Return ONLY a JSON list of command strings."
)


def llm_propose(task: dict, candidate_dirs: list, n: int = 12, claude: str = "claude") -> list:
    """Ask a Claude subagent to propose divergence-hunting scenario commands. General/target-agnostic."""
    listing = "\n\n".join(f"# candidate {i} at {d}" for i, d in enumerate(candidate_dirs))
    prompt = (f"Task goal:\n{task['goal']}\n\nThere are {len(candidate_dirs)} independent implementations in "
              f"these dirs:\n{listing}\n\nRead them and propose {n} scenario commands (JSON list of strings) "
              f"most likely to make the implementations disagree. Each command runs in a candidate dir.")
    try:
        r = subprocess.run([claude, "-p", f"{_PROPOSE_SYS}\n\n{prompt}", "--permission-mode", "acceptEdits",
                            "--output-format", "text"], cwd=candidate_dirs[0], capture_output=True,
                           text=True, timeout=180)
        s = r.stdout
        start, end = s.find("["), s.rfind("]")
        return json.loads(s[start:end + 1]) if start >= 0 and end > start else []
    except Exception:
        return []
