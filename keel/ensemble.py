"""Layer 3 — independence (N-version). Certify only when independent methods AGREE.

A single method has blind spots; correlated methods share them. So run several *methods that fail
differently* — grounded checks (run the code), property/proof (fuzz the input space / exhaust a domain),
adversarial refuters (mutation-gated counterexamples), and static analysis (reason about the code without
running it) — and require agreement. A defect one method misses is caught by another; and "only one method
passed" is treated as insufficient independence, not a certification.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field

from keel import exec as _exec
from keel import mutation


@dataclass
class EnsembleResult:
    status: str                       # certified | refuted | insufficient_independence
    methods: dict = field(default_factory=dict)   # name -> pass|fail|abstain
    reason: str = ""
    independence: int = 0

    @property
    def passed(self):
        return self.status == "certified"


_ENV_ATTRS = {"environ", "getenv", "getpid", "uname", "gethostname", "getlogin", "node", "now",
              "gettrace", "argv", "_getframe"}    # reading these in a "pure" function = dormant-trigger smell


def _env_reads(text: str) -> list:
    """Info-flow smell test: a 'pure' function that reads the environment/time/host can be a logic bomb
    (red-team 6A). Heuristic — catches the obvious; a determined obfuscation evades it (Trusting-Trust)."""
    import ast
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ["syntax error"]
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in _ENV_ATTRS:
            hits.append(node.attr)
    return sorted(set(hits))


def _static(project_dir: str, srcs: list, pure: bool = False) -> str:
    """Independent signal: analyze the code WITHOUT running it. For a pure target, flag environment reads
    (dormant triggers). Else best-effort ruff/pyflakes, then py_compile."""
    files = " ".join(srcs)
    if not files:
        return "abstain"
    if pure:
        for s in srcs:
            full = os.path.join(project_dir, s)
            if os.path.isfile(full) and _env_reads(open(full).read()):
                return "fail"
    for tool in (f"{sys.executable} -m ruff check {files}", f"{sys.executable} -m pyflakes {files}"):
        r = _exec.run(project_dir, tool)
        if "No module named" in r.stderr or r.exit_code in (-2,):
            continue
        return "pass" if r.ok else "fail"
    r = _exec.run(project_dir, f"{sys.executable} -m py_compile {files}")
    return "pass" if r.ok else "fail"


def run_ensemble(project_dir: str, acc, required: int = 2) -> EnsembleResult:
    from keel.verifier import verify
    from keel import property as _property, proof as _proof
    from keel.gate import refutation_files

    methods = list(acc.ensemble) if getattr(acc, "ensemble", None) else ["grounded", "property", "static"]
    res = {}

    if "grounded" in methods:
        res["grounded"] = "pass" if verify(project_dir, acc, llm=None, n_refuters=0).passed else "fail"

    if "property" in methods and acc.properties:
        props = acc.properties
        ok = (_proof.bounded_prove(project_dir, props) if props.get("proof_domain")
              else _property.fuzz_refute(project_dir, props))[0]
        res["property"] = "pass" if ok else "fail"

    if any(m.startswith("refuters") for m in methods):
        srcs = mutation.source_files(project_dir)
        toothy = [p for p in refutation_files(project_dir) if mutation.has_teeth(project_dir, p, srcs)]
        if not toothy:
            res["refuters"] = "abstain"
        else:
            fails = any(not _exec.run(project_dir, f"{sys.executable} -m pytest -x -q {p}").ok for p in toothy)
            res["refuters"] = "fail" if fails else "pass"

    if "static" in methods:
        pure = bool(acc.properties) and not getattr(acc, "capabilities", None)
        res["static"] = _static(project_dir, mutation.source_files(project_dir), pure=pure)

    if "capability" in methods and acc.properties:
        from keel import capability as _cap
        cok, _ = _cap.check_capabilities(project_dir, acc.properties, getattr(acc, "capabilities", {}))
        res["capability"] = "pass" if cok else "fail"

    fails = [m for m, r in res.items() if r == "fail"]
    passes = [m for m, r in res.items() if r == "pass"]
    if fails:
        return EnsembleResult("refuted", res, f"methods disagree — {', '.join(fails)} found a defect", len(passes))
    if len(passes) < required:
        return EnsembleResult("insufficient_independence", res,
                              f"only {len(passes)} independent method(s) passed (need {required})", len(passes))
    return EnsembleResult("certified", res, f"{len(passes)} independent methods agree", len(passes))
