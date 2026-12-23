# Signal Ledger

Signal Ledger is an offline purple-team exercise validator. It compares two detector exports against the same recorded telemetry and shows where a proposed detector revision gained, lost, slowed, or could no longer demonstrate coverage. The tool reads local files and never connects to any target or service.

It uses the Python 3.10+ standard library.

## Try the recorded exercise

Run this from the project directory.

```sh
python3 -m signal_ledger \
  --exercise examples/exercise.json \
  --telemetry examples/telemetry.json \
  --baseline examples/baseline.json \
  --candidate examples/candidate.json \
  --html examples/review.html \
  --junit /tmp/signal-ledger.xml
```

Open [the sample report](examples/review.html) and expand a check to see the baseline and candidate alerts, telemetry witness, and joined values. The seven synthetic checks include a contested alert, an unexpected alert, a 140 ms latency regression, incomplete export coverage, a new detection, and an unchanged detection.

Use `--json` for the full machine-readable result. Exit status 0 means every candidate check passes, with any configured latency budget enforced. Exit status 1 means at least one check failed or could not be verified. Exit status 2 means an input or output was invalid. JUnit reports unverifiable checks as errors and verified regressions as failures.

## Input files

| Input | Fields |
| --- | --- |
| Telemetry capture | `label`, `sources`, and `events`. Each event has an `id`, `source`, `kind`, `atMs`, and optional scalar `fields`. |
| Alert capture | `label`, `sources`, and `alerts`. Alert records have the same shape as events with a `rule` field in place of `kind`. |
| Source clock and coverage | Each key in `sources` names a source. Its value contains inclusive `coverage` intervals and an optional `offsetMs`. Add the offset to the local timestamp and local coverage intervals to get exercise time. |
| Exercise case | Declare an `id`, `title`, inclusive telemetry `window`, optional scalar `context`, ordered `evidence` steps, and `checks`. |
| Evidence step | Provide a `source` and `kind`. The optional `where` object filters fields. The optional `bind` object maps an alias to a field name. Reusing an alias requires equality with the value already bound. |
| Check | Provide an `id`, `stream`, `rule`, `expect` of `present` or `absent`, and inclusive `delayMs` window relative to the evidence anchor. Optional `where` filters restrict matching alerts. A presence check can set `maxLatencyIncreaseMs`. |

Use JSON scalar values for field conditions. To compare a field with a case value or a value captured by an earlier evidence step, use an object such as `{"ref": "ticket"}`. The complete exercise and capture examples are in [examples](examples).

## How decisions are made

Evidence steps must match on increasing corrected timestamps. The last record anchors the check windows. If more than one anchor or set of joined values fits, the check is unverifiable. Cases also remain unverifiable when an evidence source or alert stream lacks complete declared coverage of its relevant window. Capture coverage is provided by the export owner. The tool validates intervals and uses them as evidence supplied with the export.

An alert can satisfy a single presence expectation per revision. The attribution solver first maximizes the number of fulfilled expectations, then minimizes the total alert delay across those assignments. Receipts list the eligible alerts and identify the check that received credit when alerts were contested. An alert can independently disprove a silence expectation.

The verdict covers the declared cases and imported records. Apply offsets and coverage intervals consistently across the two revisions, and use the same exercise telemetry for both.

## Verify

```sh
python3 -m unittest discover -s tests -v
```

The tests compare alert attribution with exhaustive search and cover evidence joins, clock corrections, ambiguity, partial exports, latency budgets, CI output, and report escaping.
