# Keel demo — watch the gate block a false "done"

This project has a Keel contract (`.keel/spec.json`) for a goal that isn't done yet: `add(a, b)` is
missing from `sol.py`.

## Manual (no install needed)
Requires `python3` with the `cryptography` package installed (see `INSTALL.md`).

```bash
export KEEL_DIR="$HOME/keel"        # path to this repo
cd "$KEEL_DIR/examples/demo"
PYTHONPATH="$KEEL_DIR" python3 -m keel.cli verify   # -> exit 2: NOT DONE, add() missing
# implement add(a, b) in sol.py, then:
PYTHONPATH="$KEEL_DIR" python3 -m keel.cli verify   # -> exit 0: CERTIFIED
```

`PYTHONPATH` is required — without it `python3 -m keel.cli` fails with `No module named 'keel'`.
(Or just call the launcher, which sets it for you: `"$KEEL_DIR/bin/keel" verify`.)

Reset afterwards: `git checkout examples/demo && rm -f examples/demo/.keel/ledger.jsonl`

## Live in Claude Code (with the plugin installed)
Open Claude Code in this directory and ask it to *"implement add"*. When it tries to finish, the Keel
`Stop` hook runs `keel verify`; because `add` is wrong/missing it **exits 2 and feeds the failure back**,
so Claude Code keeps working — and can only stop once `add` actually passes the contract. Check
`.keel/ledger.jsonl` afterward for the evidence trail.
