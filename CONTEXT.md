# Signal Ledger — Context & Checks

One job: validate baseline vs candidate detector alert exports against shared recorded telemetry with exact attribution receipts and JUnit/HTML output.

## Inputs
- Project rules: [AGENTS.md](AGENTS.md)
- Public usage: [README.md](README.md)
- Sample inputs: [examples/exercise.json](examples/exercise.json), [examples/telemetry.json](examples/telemetry.json), [examples/baseline.json](examples/baseline.json), [examples/candidate.json](examples/candidate.json)

Do NOT load: `__pycache__/`, unrelated repos, or parent project directories.

## Architecture Invariants
- Offline Python 3.10+ standard library only; never connects to any target or service.
- Each alert satisfies at most one presence check per revision; attribution maximizes fulfilled checks, then minimizes total alert delay.
- Ambiguous evidence anchors/joins or incomplete declared coverage produce `unverifiable` (JUnit error), never a false pass.
- Exit status: `0` all candidate checks pass, `1` regression/failure/unverifiable check, `2` invalid input or output.

## Verification Checks
```bash
python3 -m unittest discover -s tests -v
```
All tests must pass before committing changes.
