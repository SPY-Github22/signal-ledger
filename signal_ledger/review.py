"""Evaluate exercise expectations against imported alert captures."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from .assignment import attribute
from .evidence import Evidence, Index, locate, matches
from .model import Capture, Check, Exercise, Interval, Record

PASS = {"matched", "silent"}


@dataclass(frozen=True)
class Outcome:
    status: str
    reason: str
    window: Interval | None = None
    alert: Record | None = None
    delay_ms: int | None = None
    candidate_ids: tuple[str, ...] = ()
    claimed_by: tuple[str, ...] = ()


@dataclass(frozen=True)
class Comparison:
    case_id: str
    case_title: str
    check: Check
    baseline: Outcome
    candidate: Outcome
    transition: str
    delta_ms: int | None


@dataclass(frozen=True)
class Review:
    title: str
    telemetry: str
    baseline: str
    candidate: str
    cases: dict[str, Evidence]
    comparisons: tuple[Comparison, ...]
    baseline_counts: dict[str, int]
    candidate_counts: dict[str, int]
    transitions: dict[str, int]
    baseline_attributed: int
    candidate_attributed: int
    baseline_alerts: int
    candidate_alerts: int

    @property
    def blocked(self) -> bool:
        return any(item.candidate.status not in PASS or item.transition == "latency_regression"
                   for item in self.comparisons)


@dataclass(frozen=True)
class Candidate:
    case_id: str
    check_id: str
    anchor: int
    window: Interval
    alerts: tuple[Record, ...]


def evaluate(exercise: Exercise, proofs: dict[str, Evidence], capture: Capture) -> dict[tuple[str, str], Outcome]:
    indexed = Index(capture)
    results = {}
    positives = defaultdict(list)

    for case in exercise.cases:
        evidence = proofs[case.id]
        for check in case.checks:
            key = case.id, check.id
            if evidence.anchor is None:
                results[key] = Outcome("unverifiable", evidence.reason)
                continue
            window = check.delay.shift(evidence.anchor)
            stream = capture.sources.get(check.stream)
            if stream is None or not stream.complete(window):
                results[key] = Outcome("unverifiable", f"{check.stream} has no complete alert capture for this window.", window)
                continue

            assert evidence.bindings is not None
            alerts = tuple(record for record in indexed.window(check.stream, check.rule, window)
                           if matches(record.fields, check.where, evidence.bindings))
            if check.expect == "present":
                positives[check.stream, check.rule].append(Candidate(case.id, check.id, evidence.anchor, window, alerts))
            elif alerts:
                results[key] = Outcome("unexpected", "A matching alert appeared during a silence check.", window,
                                       alerts[0], alerts[0].at_ms - evidence.anchor, tuple(alert.id for alert in alerts))
            else:
                results[key] = Outcome("silent", "No matching alert appeared in the complete capture window.", window)

    for candidates in positives.values():
        options = [[(alert.id, alert.at_ms - item.anchor) for alert in item.alerts] for item in candidates]
        assigned = attribute(options)
        owners = {alert: f"{candidates[index].case_id}/{candidates[index].check_id}" for index, alert in assigned.items()}

        for index, item in enumerate(candidates):
            key = item.case_id, item.check_id
            ids = tuple(alert.id for alert in item.alerts)
            if index in assigned:
                winner = next(alert for alert in item.alerts if alert.id == assigned[index])
                results[key] = Outcome("matched", "One alert was attributed to this check.", item.window,
                                       winner, winner.at_ms - item.anchor, ids)
            elif item.alerts:
                claims = tuple(dict.fromkeys(owners[alert] for alert in ids if alert in owners))
                results[key] = Outcome("contested", "The matching alerts were attributed to other checks.",
                                       item.window, candidate_ids=ids, claimed_by=claims)
            else:
                results[key] = Outcome("missed", "No matching alert was recorded in the complete capture window.", item.window)
    return results


def classify(old: Outcome, new: Outcome, check: Check) -> tuple[str, int | None]:
    if old.status == "unverifiable" and new.status == "unverifiable":
        return "unverifiable", None
    if old.status == "unverifiable":
        return "visibility_restored", None
    if new.status == "unverifiable":
        return "visibility_lost", None
    if old.status in PASS and new.status not in PASS:
        return "regressed", None
    if old.status not in PASS and new.status in PASS:
        return "improved", None
    if new.status not in PASS:
        return "persistent_failure", None
    if old.delay_ms is not None and new.delay_ms is not None:
        delta = new.delay_ms - old.delay_ms
        if check.max_increase is not None and delta > check.max_increase:
            return "latency_regression", delta
        return "stable", delta
    return "stable", None


def compare(exercise: Exercise, telemetry: Capture, baseline: Capture, candidate: Capture,
            evidence_budget: int = 25_000) -> Review:
    if evidence_budget < 1:
        raise ValueError("evidence budget must be positive")
    indexed = Index(telemetry)
    proofs = {case.id: locate(case, telemetry, indexed, evidence_budget) for case in exercise.cases}
    before = evaluate(exercise, proofs, baseline)
    after = evaluate(exercise, proofs, candidate)
    items = []

    for case in exercise.cases:
        for check in case.checks:
            key = case.id, check.id
            transition, delta = classify(before[key], after[key], check)
            items.append(Comparison(case.id, case.title, check, before[key], after[key], transition, delta))

    return Review(exercise.title, telemetry.label, baseline.label, candidate.label, proofs, tuple(items),
                  dict(Counter(item.baseline.status for item in items)),
                  dict(Counter(item.candidate.status for item in items)),
                  dict(Counter(item.transition for item in items)),
                  sum(item.baseline.status == "matched" for item in items),
                  sum(item.candidate.status == "matched" for item in items),
                  len(baseline.records), len(candidate.records))
