"""Resolve evidence anchors and joins in inert, recorded telemetry."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass

from .model import Capture, Case, Interval, Record, Reference, Scalar


class Index:
    def __init__(self, capture: Capture):
        partitions = defaultdict(list)
        for record in capture.records:
            partitions[(record.source, record.category)].append(record)
        self.records = dict(partitions)
        self.times = {key: [record.at_ms for record in rows] for key, rows in self.records.items()}

    def window(self, source: str, category: str, window: Interval) -> list[Record]:
        key = source, category
        if key not in self.records:
            return []
        times = self.times[key]
        return self.records[key][bisect_left(times, window.start):bisect_right(times, window.end)]


@dataclass(frozen=True)
class Evidence:
    status: str
    reason: str
    events: tuple[Record, ...] = ()
    bindings: dict[str, Scalar] | None = None
    explored: int = 0
    competing_anchors: tuple[Record, ...] = ()

    @property
    def anchor(self) -> int | None:
        return self.events[-1].at_ms if self.status == "verified" else None


def same(left: Scalar, right: Scalar) -> bool:
    # Booleans and numbers are distinct in JSON even when Python equates them.
    return isinstance(left, bool) == isinstance(right, bool) and left == right


def matches(fields: dict[str, Scalar], where: dict[str, Scalar | Reference], bindings: dict[str, Scalar]) -> bool:
    for field, condition in where.items():
        expected = bindings[condition.name] if isinstance(condition, Reference) else condition
        if field not in fields or not same(fields[field], expected):
            return False
    return True


def bind(record: Record, names: dict[str, str], variables: dict[str, Scalar]) -> dict[str, Scalar] | None:
    if not names:
        return variables
    updated = variables.copy()
    for alias, field in names.items():
        if field not in record.fields or (alias in updated and not same(updated[alias], record.fields[field])):
            return None
        updated[alias] = record.fields[field]
    return updated


def locate(case: Case, capture: Capture, indexed: Index, budget: int) -> Evidence:
    for name in dict.fromkeys(step.source for step in case.evidence):
        source = capture.sources.get(name)
        if source is None or not source.complete(case.window):
            return Evidence("telemetry_gap", f"{name} has no complete capture for this evidence window.")

    candidates = [indexed.window(step.source, step.kind, case.window) for step in case.evidence]
    if any(not rows for rows in candidates):
        return Evidence("evidence_missing", "At least one evidence step has no records in the case window.")

    count = 0
    witness: tuple[Record, ...] = ()
    values = None
    # Keep iterators on the stack so a wide evidence step does not eagerly
    # allocate every possible prefix before the budget is accounted for.
    stack = [(iter(candidates[0]), (), case.context)]
    while stack:
        records, prefix, known = stack[-1]
        record = next(records, None)
        if record is None:
            stack.pop()
            continue
        if count >= budget:
            return Evidence("budget_exhausted", "The evidence search reached its candidate budget.", explored=count)
        count += 1
        if prefix and record.at_ms <= prefix[-1].at_ms:
            continue

        stage = case.evidence[len(prefix)]
        if not matches(record.fields, stage.where, known):
            continue
        updated = bind(record, stage.bind, known)
        if updated is None:
            continue

        chain = (*prefix, record)
        if len(chain) == len(candidates):
            if values is None:
                witness, values = chain, updated
            elif record.id != witness[-1].id or any(not same(value, values[key]) for key, value in updated.items()):
                return Evidence("ambiguous_anchor", "Multiple evidence anchors or bound values fit this case.",
                                explored=count, competing_anchors=(witness[-1], record))
            continue
        stack.append((iter(candidates[len(chain)]), chain, updated))

    if values is None:
        return Evidence("evidence_missing", "No ordered chain satisfies the evidence filters and joins.", explored=count)
    return Evidence("verified", "The evidence identifies one anchor and one set of joined values.", witness, values, count)
