# Signal Ledger

Offline purple-team detection validator comparing baseline and candidate alert exports against recorded telemetry.

## Where things live

| Path | What it holds |
|---|---|
| `signal_ledger/` | Python 3.10+ stdlib package (`model.py`, `evidence.py`, `assignment.py`, `review.py`, `report.py`, `__main__.py`) plus `report.js` and `report.css` |
| `examples/` | Sample `exercise.json`, `telemetry.json`, `baseline.json`, `candidate.json`, and generated `review.html` |
| `tests/` | Unit tests (`test_signal_ledger.py`) covering attribution, joins, coverage, latency, CI JUnit, and escaping |
| [CONTEXT.md](CONTEXT.md) | Inputs, architecture invariants, and verification checks |
| [README.md](README.md) | CLI usage, input schema, and decision rules |

## Route by task

| If | Go to | Then stop at |
|---|---|---|
| Editing capture/exercise parsing | `signal_ledger/model.py` | `python3 -m unittest discover -s tests -v` |
| Editing evidence matching or clock joins | `signal_ledger/evidence.py` | `python3 -m unittest discover -s tests -v` |
| Editing optimal alert attribution | `signal_ledger/assignment.py` | `python3 -m unittest discover -s tests -v` |
| Editing check evaluation or verdicts | `signal_ledger/review.py` | `python3 -m unittest discover -s tests -v` |
| Editing HTML/JUnit reports or CLI | `signal_ledger/report.py`, `report.js`, `report.css`, `__main__.py` | unittest + regenerate example report |
| Checking invariants or rules | [CONTEXT.md](CONTEXT.md) | all checks pass |

## The one rule

Keep validation strictly offline on Python 3.10+ stdlib only; ambiguous anchors or incomplete coverage must report unverifiable, never pass.
