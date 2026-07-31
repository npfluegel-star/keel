# Installing Keel in Claude Code (never yet done by anyone)

Keel is a local Claude Code plugin. The gate (`keel verify`) needs **no API key** — it just runs your
shell commands. Only `keel plan` (the LLM planner) needs `anthropic` + a key; the gate never does.

Every command below assumes the repo is at `$HOME/keel`. If you cloned it somewhere else, set
`KEEL_DIR` to that path first and the snippets work as-is:

```bash
export KEEL_DIR="$HOME/keel"   # adjust if you cloned elsewhere
```

**Prerequisite:** `python3` (3.9+) with the `cryptography` package — the contract-integrity module
imports it at startup, so the gate exits 1 with `ModuleNotFoundError` without it.

```bash
python3 -m pip install cryptography      # or: python3 -m pip install -r "$KEEL_DIR/requirements.txt"
```

Alternatively, create a venv at `$KEEL_DIR/.venv` — the `bin/keel` launcher (which the Stop hook
calls) prefers it automatically over the ambient `python3`.

## Fastest: session-scoped (no install)

```bash
cd ~/your-project
claude --plugin-dir "$KEEL_DIR"
```
The `Stop` hook is active for that session. Confirm with `/hooks` — you should see
`"${CLAUDE_PLUGIN_ROOT}/bin/keel" verify` under **Stop**.

## Persistent dev install (edit-in-place)

Add to `~/.claude/settings.json` (JSON has no variable expansion — write the **absolute** path to
your clone here, e.g. `/Users/you/keel`):
```json
{
  "extraKnownMarketplaces": {
    "keel-dev": { "source": { "source": "directory", "path": "<ABSOLUTE_PATH_TO>/keel" }, "autoUpdate": false }
  }
}
```
Then:
```bash
claude plugin install keel@keel-dev
```
Edits to the clone apply after `/reload-plugins`. (Or the interactive flow: `/plugin marketplace add
"$KEEL_DIR"` → `/plugin install keel@keel-marketplace`.)

## Try it in 60 seconds (the demo)

```bash
cd "$KEEL_DIR/examples/demo"
```
Open Claude Code here and say **"implement add"**. `add()` is missing, so when Claude Code tries to
finish, the Keel `Stop` hook runs `keel verify`, sees the acceptance check fail, **exits 2 and feeds the
failure back** — Claude Code keeps working and can only stop once `add` actually passes. Then look at
`.keel/ledger.jsonl` for the evidence trail.

To feel the block yourself first (no LLM):
```bash
cd "$KEEL_DIR/examples/demo"
PYTHONPATH="$KEEL_DIR" python3 -m keel.cli verify   # exit 2: NOT DONE (add missing)
```
Then implement `add(a, b)` in `sol.py` and re-run — exit 0: `CERTIFIED`. (Verified working
2026-07-20.) Reset the demo afterwards with `git checkout examples/demo && rm -f examples/demo/.keel/ledger.jsonl`.

## Gating your own project

```bash
cd ~/your-project
# either hand-write the contract:
PYTHONPATH="$KEEL_DIR" python3 -m keel.cli init \
  --goal "add a --json flag to the CLI" \
  --baseline "python -m pytest -q" \
  --check "python -m pytest tests/test_json_flag.py -q"
# …or, in a Claude Code session with the plugin active, just run  /keel <your vague goal>
```
Each `--check` must be **red now** (fail on the current code) — `keel init` warns about checks that
already pass ("covers nothing"). From then on, Claude Code can't stop in this project until `keel verify`
passes. `keel status` shows the contract + verdict history.

## Notes / limits

- Hooks fire in interactive **and background** Claude Code. **Claude Cowork** doesn't fire plugin hooks
  yet (upstream issue #27398) — use interactive/background CC for now.
- Adversarial refutation (`allow_adversarial: true`) makes the gate demand a `keel-refuter` run before
  certifying; that subagent runs in-session (subscription, no key).
