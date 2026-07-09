"""BINEVAL as a DIAGNOSTIC layer over Keel's grounded verdict — ask, don't judge.

Keel's crown is an execution-grounded pass/fail: a check's verdict is an exit code, not an opinion. That is
the strongest signal and it stays the gate. But a bare pass/fail is opaque when it comes to *why* a candidate
is weak — is it correctness, edge cases, or style? BINEVAL (Cho et al., 2026, "Ask, Don't Judge") answers this
by decomposing a holistic judgment into many small, checkable yes/no questions and aggregating the verdicts
into interpretable, multi-dimensional scores. Each question isolates one verifiable property, so a low score
points at the exact failing criterion instead of returning a black-box number.

This module is that layer, applied to CODE evaluation and kept honest by execution:

  1. `meta_prompt_generator` — the task-agnostic meta-prompt (two-step: summarize requirements → decompose
     each into atomic binary questions, one violation example per question).
  2. `decompose_task` — run the meta-prompt to turn a task into atomic yes/no questions, grouped by dimension.
  3. `evaluate_questions` — answer each question independently against the candidate code, with a
     natural-language explanation and a confidence. Where a question is checkable by RUNNING the code, real
     execution evidence is fed into the answer so the verdict is grounded, not just a reading.
  4. `aggregate_scores` — per-dimension score = #yes / #questions_in_dim, overall = mean(dimension scores).

The layer is additive: it never overrides the grounded verdict, it annotates it. A REFUTED verdict stays
REFUTED even if binary scores look pretty; the scores tell a human *where* to look.

The `llm` argument is a callable `llm(prompt: str) -> str`. Passing None falls back to `claude -p` on the
subscription (no API key), matching the rest of Quorum. Injecting a callable keeps every function testable
and free.
"""

from __future__ import annotations

import json
import os
import subprocess

# The four dimensions BINEVAL uses for text carry over cleanly to code review. `correctness` and `edge_cases`
# are the concrete, decomposition-friendly criteria (the paper's "consistency" — its largest gain); `style`
# and `clarity` are the softer, more holistic ones where decomposition helps less. Callers may override.
DEFAULT_DIMENSIONS = ["correctness", "edge_cases", "style", "clarity"]

_MAX_CODE_CHARS = 12000          # keep the candidate excerpt bounded so a prompt stays cheap
_SOURCE_EXTS = (".py", ".js", ".ts", ".go", ".java", ".rs", ".rb", ".c", ".cpp", ".h")


# --------------------------------------------------------------------------------------------------------- #
# LLM plumbing — injectable callable, default to the subscription CLI.
# --------------------------------------------------------------------------------------------------------- #

def default_llm(prompt: str, claude: str = "claude", timeout: int = 180) -> str:
    """The real backend: one `claude -p` turn on the Max plan (rate-limited, not dollar-billed)."""
    r = subprocess.run([claude, "-p", prompt, "--output-format", "text"],
                       capture_output=True, text=True, timeout=timeout)
    return r.stdout or ""


def _call(llm, prompt: str) -> str:
    return (llm or default_llm)(prompt)


def _extract_json(text: str):
    """Tolerantly pull the first JSON object/array out of an LLM response (handles ``` fences and prose)."""
    if not text:
        return None
    if "```" in text:
        # take the fenced block body, dropping an optional `json` language tag
        seg = text.split("```")[1]
        text = seg[4:] if seg.lstrip().lower().startswith("json") else seg
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = text.find(opener), text.rfind(closer)
        if 0 <= i < j:
            try:
                return json.loads(text[i:j + 1])
            except json.JSONDecodeError:
                continue
    return None


# --------------------------------------------------------------------------------------------------------- #
# 1. The meta-prompt — this IS BINEVAL's design, applied to code.
# --------------------------------------------------------------------------------------------------------- #

def meta_prompt_generator(llm=None) -> str:
    """Return the task-agnostic meta-prompt that instructs an LLM to decompose a task into atomic binary
    questions. Static by design (the paper's M is fixed; only the task T changes), so `llm` is unused —
    it is accepted for signature symmetry with the other stages and to leave room for a future
    self-optimized meta-prompt (see `quorum.prompt_optimize`)."""
    return (
        "You are a code-evaluation question designer. Given a coding TASK, decompose the criteria for a good "
        "solution into ATOMIC yes/no questions. Do NOT judge any code yet — only produce the questions.\n\n"
        "Work in two steps:\n"
        "  Step 1 — Summarize. Restate the task as an explicit list of requirements (a key behavior, an "
        "edge case that must be handled, a formatting/quality constraint). Form a full picture first.\n"
        "  Step 2 — Decompose. Turn each requirement into one or more binary questions where 'yes' means the "
        "solution satisfies it and 'no' means it violates it. Split any requirement that hides multiple "
        "sub-checks into separate questions. Each question must isolate ONE verifiable property and be "
        "answerable by reading or running the code.\n\n"
        "Group the questions under evaluation dimensions. Prefer these dimensions when they apply: "
        f"{', '.join(DEFAULT_DIMENSIONS)}. Favor CONCRETE, execution-checkable questions (does it handle "
        "empty input? does f(0) return 1?) over vague ones (is the code elegant?), because concrete "
        "questions decompose reliably and vague ones do not.\n\n"
        "Return ONLY a JSON object mapping each dimension to a list of question strings, e.g.:\n"
        '{\n  "correctness": ["Does the function return the documented value for a typical input?"],\n'
        '  "edge_cases": ["Does it handle empty input without raising?"],\n'
        '  "style": ["Are all variables named meaningfully?"]\n}'
    )


# --------------------------------------------------------------------------------------------------------- #
# 2. Decompose a task into atomic binary questions.
# --------------------------------------------------------------------------------------------------------- #

def decompose(task: dict, llm=None, meta_prompt: str | None = None) -> dict:
    """Structured decomposition: return {dimension: [question, ...]}. The dimension grouping is what
    `aggregate_scores` consumes. `decompose_task` is the flat view of this."""
    mp = meta_prompt or meta_prompt_generator(llm)
    goal = task.get("goal") or task.get("spec") or json.dumps(task)
    prompt = f"{mp}\n\nTASK:\n{goal}\n"
    parsed = _extract_json(_call(llm, prompt))
    if isinstance(parsed, dict):
        # keep only {str: [str,...]} shape; coerce stray scalars into singleton lists
        out = {}
        for dim, qs in parsed.items():
            if isinstance(qs, list):
                out[str(dim)] = [str(q) for q in qs if str(q).strip()]
            elif str(qs).strip():
                out[str(dim)] = [str(qs)]
        if out:
            return out
    if isinstance(parsed, list):                       # a flat list came back — bucket it as correctness
        return {"correctness": [str(q) for q in parsed if str(q).strip()]}
    return {}                                          # LLM produced nothing usable


def decompose_task(task: dict, llm=None) -> list:
    """Generate atomic yes/no questions for a task (flat list, per the public contract).
    Use `decompose` when you also need the dimension grouping."""
    grouped = decompose(task, llm)
    return [q for qs in grouped.values() for q in qs]


# --------------------------------------------------------------------------------------------------------- #
# 3. Answer each question against the candidate — grounded by execution where possible.
# --------------------------------------------------------------------------------------------------------- #

def _read_code(code_dir: str) -> str:
    """Concatenate the candidate's source files into a bounded excerpt for the eval prompt."""
    chunks = []
    for root, dirs, files in os.walk(code_dir):
        dirs[:] = [d for d in dirs if d not in (".git", ".venv", "__pycache__", "node_modules")]
        for name in sorted(files):
            if name.endswith(_SOURCE_EXTS):
                path = os.path.join(root, name)
                try:
                    body = open(path, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                rel = os.path.relpath(path, code_dir)
                chunks.append(f"# ---- {rel} ----\n{body}")
    blob = "\n\n".join(chunks)
    return blob[:_MAX_CODE_CHARS] + ("\n...[truncated]" if len(blob) > _MAX_CODE_CHARS else "")


def execution_evidence(code_dir: str, timeout: int = 60) -> str:
    """Stay grounded: actually RUN the candidate and report observed behavior, so the evaluator answers from
    execution, not just from reading. We import every Python module (catches syntax/import errors) and run the
    test suite if one is present. Returns a short evidence tail; empty string if nothing was runnable."""
    try:
        from keel import exec as _exec
    except Exception:
        return ""
    lines = []
    pyfiles = [f for f in sorted(os.listdir(code_dir)) if f.endswith(".py") and not f.startswith("test")]
    for f in pyfiles:
        mod = f[:-3]
        r = _exec.run(code_dir, f"python -c 'import {mod}'", timeout=timeout)
        lines.append(f"import {mod}: {'OK' if r.ok else 'FAILED — ' + r.tail}")
    has_tests = any(f.startswith("test") and f.endswith(".py") for f in os.listdir(code_dir))
    if has_tests:
        r = _exec.run(code_dir, "python -m pytest -q", timeout=timeout)
        lines.append(f"pytest: {'passed' if r.ok else 'failures — ' + r.tail}")
    return "\n".join(lines)


_EVAL_PROMPT = (
    "You are answering ONE atomic yes/no question about a candidate solution. Answer it independently, using "
    "the code and any execution evidence provided. Be strict: answer 'yes' only if the property clearly "
    "holds. Give a one-sentence explanation and a confidence in [0,1].\n\n"
    "Return ONLY JSON: {{\"answer\": true|false, \"explanation\": \"...\", \"confidence\": 0.0}}\n\n"
    "QUESTION: {question}\n\n"
    "CANDIDATE CODE:\n{code}\n\n"
    "EXECUTION EVIDENCE (ground truth from actually running the code):\n{evidence}\n"
)


def evaluate_questions(code_dir: str, questions: list, llm=None, ground: bool = True) -> dict:
    """Answer each binary question against the candidate. Returns
    {question: {answer: bool, explanation: str, confidence: float, grounded: bool}}.

    `ground=True` runs the candidate once and feeds real execution behavior into every question's prompt,
    keeping Keel's execution-grounded discipline: the LLM reads the code AND sees what it actually did."""
    code = _read_code(code_dir)
    evidence = execution_evidence(code_dir) if ground else ""
    out = {}
    for q in questions:
        prompt = _EVAL_PROMPT.format(question=q, code=code, evidence=evidence or "(none available)")
        parsed = _extract_json(_call(llm, prompt))
        if isinstance(parsed, dict) and "answer" in parsed:
            out[q] = {
                "answer": bool(parsed.get("answer")),
                "explanation": str(parsed.get("explanation", "")).strip(),
                "confidence": float(parsed.get("confidence", 0.5) or 0.5),
                "grounded": bool(evidence),
            }
        else:                                          # unparseable → abstain 'no' at zero confidence, flagged
            out[q] = {"answer": False, "explanation": "evaluator produced no parseable verdict",
                      "confidence": 0.0, "grounded": bool(evidence)}
    return out


# --------------------------------------------------------------------------------------------------------- #
# 4. Aggregate binary verdicts into interpretable, multi-dimensional scores.
# --------------------------------------------------------------------------------------------------------- #

def aggregate_scores(evals: dict, dimensions: dict) -> dict:
    """Group question verdicts into dimensions and aggregate.

    `evals`      = {question: {answer: bool, ...}}  (output of `evaluate_questions`)
    `dimensions` = {dimension: [question, ...]}     (output of `decompose`)

    Per-dimension score = (# 'yes') / (# questions in that dimension), overall = mean of dimension scores.
    Both lie in [0, 1] where 1 = every criterion satisfied. Questions present in `evals` but in no dimension
    are collected under 'unassigned' so nothing is silently dropped."""
    assigned = {q for qs in dimensions.values() for q in qs}
    dims = dict(dimensions)
    leftover = [q for q in evals if q not in assigned]
    if leftover:
        dims = {**dims, "unassigned": leftover}

    per_dim, counts = {}, {}
    for dim, qs in dims.items():
        answered = [evals[q] for q in qs if q in evals]
        if not answered:
            continue
        yes = sum(1 for e in answered if e.get("answer"))
        per_dim[dim] = round(yes / len(answered), 3)
        counts[dim] = {"yes": yes, "total": len(answered)}

    overall = round(sum(per_dim.values()) / len(per_dim), 3) if per_dim else 0.0
    return {"dimensions": per_dim, "overall": overall, "counts": counts, "n_questions": len(evals)}


def diagnostics(evals: dict) -> list:
    """Human-facing residue: the individual questions answered 'no', with their explanation — the diagnostic
    the paper's decomposition buys over a single scalar. Sorted most-confident-failure first."""
    failed = [{"question": q, "explanation": e.get("explanation", ""), "confidence": e.get("confidence", 0.0),
               "grounded": e.get("grounded", False)}
              for q, e in evals.items() if not e.get("answer")]
    return sorted(failed, key=lambda d: -d["confidence"])


# --------------------------------------------------------------------------------------------------------- #
# One-shot convenience: task + candidate dir -> {binary_scores, diagnostic}.
# --------------------------------------------------------------------------------------------------------- #

def evaluate(task: dict, code_dir: str, llm=None, ground: bool = True) -> dict:
    """Full pass used by the verdict integration: decompose the task, answer every question against the
    candidate (grounded), aggregate. Returns {"binary_scores": {...}, "diagnostic": [...], "questions": {...}}.
    Cost = 1 decomposition call + 1 call per question (see docs/binary-eval-integration.md)."""
    grouped = decompose(task, llm)
    questions = [q for qs in grouped.values() for q in qs]
    evals = evaluate_questions(code_dir, questions, llm, ground=ground) if questions else {}
    return {"binary_scores": aggregate_scores(evals, grouped),
            "diagnostic": diagnostics(evals),
            "questions": evals}
