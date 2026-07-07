# Installing Keel in Claude Code (live)

Keel is a local Claude Code plugin. The gate (`keel verify`) is **stdlib-only** — no venv, no API key,
any `python3` works. Only `keel plan` (the LLM planner) needs `anthropic` + a key; the gate never does.

## Fastest: session-scoped (no install)

```bash
cd ~/your-project
claude --plugin-dir /Users/nick/keel
```
The `Stop` hook is active for that session. Confirm with `/hooks` — you should see
`"${CLAUDE_PLUGIN_ROOT}/bin/keel" verify` under **Stop**.

## Persistent dev install (edit-in-place)

Add to `~/.claude/settings.json`:
```json
{
  "extraKnownMarketplaces": {
    "keel-dev": { "source": { "source": "directory", "path": "/Users/nick/keel" }, "autoUpdate": false }
  }
}
```
Then:
```bash
claude plugin install keel@keel-dev
```
Edits to `~/keel` apply after `/reload-plugins`. (Or the interactive flow: `/plugin marketplace add
/Users/nick/keel` → `/plugin install keel@keel-marketplace`.)

## Try it in 60 seconds (the demo)

```bash
cd /Users/nick/keel/examples/demo
```
Open Claude Code here and say **"implement add"**. `add()` is missing, so when Claude Code tries to
finish, the Keel `Stop` hook runs `keel verify`, sees the acceptance check fail, **exits 2 and feeds the
failure back** — Claude Code keeps working and can only stop once `add` actually passes. Then look at
`.keel/ledger.jsonl` for the evidence trail.

To feel the block yourself first (no LLM):
```bash
cd /Users/nick/keel/examples/demo
PYTHONPATH=/Users/nick/keel python3 -m keel.cli verify   # exit 2: NOT DONE (add missing)
```

## Gating your own project

```bash
cd ~/your-project
# either hand-write the contract:
PYTHONPATH=/Users/nick/keel python3 -m keel.cli init \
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
