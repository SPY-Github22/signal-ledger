from itertools import product
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from signal_ledger import InputError, compare, parse_capture, parse_exercise
from signal_ledger.assignment import attribute
from signal_ledger.evidence import Index, locate, matches
from signal_ledger.model import Interval, read_json
from signal_ledger.report import html, junit

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def example_inputs():
    return [read_json(EXAMPLES / f"{name}.json") for name in ("exercise", "telemetry", "baseline", "candidate")]


def example_report():
    exercise, telemetry, baseline, candidate = example_inputs()
    return compare(parse_exercise(exercise), parse_capture(telemetry),
                   parse_capture(baseline, True), parse_capture(candidate, True))


class AssignmentTests(unittest.TestCase):
    def test_reassigns_first_choice_to_maximize_coverage(self):
        self.assertEqual(attribute([[("shared", 2), ("fallback", 9)], [("shared", 1)]]),
                         {0: "fallback", 1: "shared"})

    def test_matches_minimum_cost_and_cardinality_from_exhaustive_search(self):
        rng = Random(421)
        for case in range(65):
            rows = [[(name, rng.randrange(20)) for name in "abcd" if rng.random() < .5] for _ in range(4)]
            optimum = None
            for choice in product(*([None, *row] for row in rows)):
                used = [item for item in choice if item is not None]
                if len({name for name, _ in used}) != len(used):
                    continue
                objective = (-len(used), sum(cost for _, cost in used))
                if optimum is None or objective < optimum:
                    optimum = objective

            actual = attribute(rows)
            self.assertEqual(len(set(actual.values())), len(actual))
            objective = (-len(actual), sum(dict(rows[index])[alert] for index, alert in actual.items()))
            with self.subTest(case=case):
                self.assertEqual(objective, optimum)


class EvidenceTests(unittest.TestCase):
    def test_joins_records_preserving_calibrated_time_and_typed_values(self):
        exercise, telemetry, *_ = example_inputs()
        contract = parse_exercise(exercise).cases[0]
        source = parse_capture(telemetry)
        result = locate(contract, source, Index(source), 1000)
        self.assertEqual(result.anchor, 1090)
        self.assertEqual(result.events[-1].local_ms, 1110)
        self.assertEqual(result.bindings["ticket"], "DRY-21")
        self.assertFalse(matches({"field": True}, {"field": 1}, {}))
        self.assertFalse(matches({}, {"field": None}, {}))
        self.assertTrue(matches({"field": None}, {"field": None}, {}))

    def test_ambiguous_anchor_and_budget_withhold_certainty(self):
        exercise, telemetry, *_ = example_inputs()
        telemetry["events"].append({"id": "repeat-a", "source": "directory", "kind": "role-recorded",
                                    "atMs": 1111, "fields": {"account": "fixture-operator", "ticket": "DRY-21"}})
        contract = parse_exercise(exercise).cases[0]
        source = parse_capture(telemetry)
        self.assertEqual(locate(contract, source, Index(source), 1).status, "budget_exhausted")
        result = locate(contract, source, Index(source), 1000)
        self.assertEqual(result.status, "ambiguous_anchor")
        self.assertEqual({record.id for record in result.competing_anchors}, {"change-a", "repeat-a"})
        self.assertIsNone(result.anchor)

    def test_same_tick_does_not_establish_order_and_coverage_is_inclusive(self):
        exercise, telemetry, *_ = example_inputs()
        telemetry["events"][1]["atMs"] = 1070  # 1050 after clock correction, same as the approval.
        telemetry["sources"]["directory"]["coverage"] = [[1040, 1090], [1091, 1120]]
        contract = parse_exercise(exercise).cases[0]
        source = parse_capture(telemetry)
        self.assertTrue(source.sources["directory"].complete(Interval(1020, 1100)))
        self.assertEqual(locate(contract, source, Index(source), 1000).status, "evidence_missing")


class ReportTests(unittest.TestCase):
    def test_baseline_vs_candidate_recognizes_collisions_gaps_and_latency(self):
        result = example_report()
        by_id = {(item.case_id, item.check.id): item for item in result.comparisons}
        first = by_id["directory-a", "notice"]
        second = by_id["directory-b", "notice"]
        self.assertEqual(first.baseline.alert.id, "base-later")
        self.assertEqual(second.baseline.alert.id, "base-shared")
        self.assertEqual(first.candidate.status, "contested")
        self.assertEqual(first.candidate.claimed_by, ("directory-b/notice",))
        self.assertEqual(by_id["directory-a", "quiet"].candidate.status, "unexpected")
        self.assertEqual(by_id["archive", "freshness"].transition, "latency_regression")
        self.assertEqual(by_id["archive", "freshness"].delta_ms, 140)
        self.assertEqual(by_id["decision", "notice"].transition, "visibility_lost")
        self.assertEqual(by_id["missing", "notice"].candidate.status, "unverifiable")
        self.assertEqual(by_id["backup", "notice"].transition, "improved")
        self.assertTrue(result.blocked)

    def test_parse_rejects_unbound_fields_and_duplicate_record_ids(self):
        exercise, telemetry, *_ = example_inputs()
        exercise["cases"][0]["evidence"][0]["where"]["account"] = {"ref": "missing"}
        with self.assertRaisesRegex(InputError, "before it is bound"):
            parse_exercise(exercise)
        telemetry["events"].append(telemetry["events"][0])
        with self.assertRaisesRegex(InputError, "duplicate"):
            parse_capture(telemetry)

    def test_html_escapes_export_labels_and_junit_tracks_errors(self):
        exercise, telemetry, baseline, candidate = example_inputs()
        exercise["title"] = "<Exercise>"
        telemetry["events"][0]["id"] = "<img src=x>"
        result = compare(parse_exercise(exercise), parse_capture(telemetry),
                         parse_capture(baseline, True), parse_capture(candidate, True))
        markup = html(result)
        self.assertIn("&lt;Exercise&gt;", markup)
        self.assertIn("&lt;img src=x&gt;", markup)
        self.assertNotIn("<img src=x>", markup)
        suite = ET.fromstring(junit(result))
        self.assertEqual(suite.get("tests"), "7")
        self.assertEqual(len(suite.findall("./testcase/error")), 2)
        self.assertEqual(len(suite.findall("./testcase/failure")), 3)

    def test_cli_json_html_junit_and_exit_codes(self):
        command = [sys.executable, "-m", "signal_ledger"]
        for name in ("exercise", "telemetry", "baseline", "candidate"):
            command.extend((f"--{name}", str(EXAMPLES / f"{name}.json")))
        with TemporaryDirectory() as directory:
            report = Path(directory) / "report.html"
            results = Path(directory) / "test.xml"
            done = subprocess.run([*command, "--json", "--html", str(report), "--junit", str(results)],
                                  cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(done.returncode, 1, done.stderr)
            self.assertTrue(json.loads(done.stdout)["blocked"])
            self.assertIn("Review required", report.read_text(encoding="utf-8"))
            self.assertEqual(ET.parse(results).getroot().get("tests"), "7")
            refused = subprocess.run([*command, "--html", str(EXAMPLES / "exercise.json")],
                                     cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(refused.returncode, 2, refused.stderr)

            exercise, _, baseline, _ = example_inputs()
            exercise["cases"] = [exercise["cases"][0]]
            exercise["cases"][0]["checks"] = [exercise["cases"][0]["checks"][0]]
            contract_path = Path(directory) / "contract.json"
            contract_path.write_text(json.dumps(exercise), encoding="utf-8")
            revision_path = Path(directory) / "revision.json"
            revision_path.write_text(json.dumps(baseline), encoding="utf-8")
            command[command.index("--exercise") + 1] = str(contract_path)
            command[command.index("--candidate") + 1] = str(revision_path)
            clean = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(clean.returncode, 0, clean.stderr)


if __name__ == "__main__":
    unittest.main()
