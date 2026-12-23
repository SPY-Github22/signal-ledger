"""Run the local purple-team exercise validator."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from .model import InputError, parse_capture, parse_exercise, read_json
from .report import html, junit, terminal
from .review import compare


def positive(value: str) -> int:
    try:
        limit = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("use a positive integer") from error
    if limit < 1:
        raise argparse.ArgumentTypeError("use a positive integer")
    return limit


def main(argv: list[str] | None = None) -> int:
    cli = argparse.ArgumentParser(
        prog="python -m signal_ledger",
        description="Validate defensive detection outcomes from local exercise and alert exports.",
    )
    cli.add_argument("--exercise", required=True, type=Path, help="exercise cases and expected outcomes in JSON")
    cli.add_argument("--telemetry", required=True, type=Path, help="recorded telemetry in JSON")
    cli.add_argument("--baseline", required=True, type=Path, help="baseline alert export in JSON")
    cli.add_argument("--candidate", required=True, type=Path, help="candidate alert export in JSON")
    cli.add_argument("--evidence-budget", type=positive, default=25_000, metavar="RECORDS",
                     help="maximum evidence candidates inspected per case (default: %(default)s)")
    cli.add_argument("--json", action="store_true", help="print the full review in JSON")
    cli.add_argument("--html", type=Path, metavar="REPORT", help="write a standalone review report")
    cli.add_argument("--junit", type=Path, metavar="XML", help="write results for a CI test reporter")
    args = cli.parse_args(argv)

    try:
        inputs = (args.exercise, args.telemetry, args.baseline, args.candidate)
        outputs = tuple(path for path in (args.html, args.junit) if path is not None)
        resolved = {path.resolve() for path in outputs}
        if len(resolved) != len(outputs) or resolved.intersection(path.resolve() for path in inputs):
            raise InputError("each report needs its own output path, separate from the inputs")
        exercise, telemetry, baseline, candidate = (read_json(path) for path in inputs)
        result = compare(parse_exercise(exercise), parse_capture(telemetry),
                         parse_capture(baseline, alert=True), parse_capture(candidate, alert=True), args.evidence_budget)
        if args.html:
            args.html.write_text(html(result), encoding="utf-8")
        if args.junit:
            args.junit.write_text(junit(result), encoding="utf-8")
    except (InputError, OSError) as error:
        cli.exit(2, f"signal-ledger: {error}\n")

    if args.json:
        print(json.dumps({**asdict(result), "blocked": result.blocked}, indent=2, allow_nan=False))
    else:
        print(terminal(result))
        for output in outputs:
            print(f"Report  {output}")
    return int(result.blocked)


if __name__ == "__main__":
    sys.exit(main())
