"""Schemas for local exercise contracts, capture windows, and detector exports."""

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any

Scalar = str | int | float | bool | None


class InputError(ValueError):
    """Unusable exercise input."""


@dataclass(frozen=True)
class Interval:
    start: int
    end: int

    def shift(self, offset: int) -> "Interval":
        return Interval(self.start + offset, self.end + offset)


@dataclass(frozen=True)
class Source:
    offset: int
    coverage: tuple[Interval, ...]

    def complete(self, window: Interval) -> bool:
        return any(span.start <= window.start and window.end <= span.end for span in self.coverage)


@dataclass(frozen=True)
class Record:
    id: str
    source: str
    category: str
    local_ms: int
    at_ms: int
    fields: dict[str, Scalar]


@dataclass(frozen=True)
class Capture:
    label: str
    sources: dict[str, Source]
    records: tuple[Record, ...]


@dataclass(frozen=True)
class Reference:
    name: str


@dataclass(frozen=True)
class EvidenceStep:
    source: str
    kind: str
    where: dict[str, Scalar | Reference]
    bind: dict[str, str]


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    stream: str
    rule: str
    expect: str
    delay: Interval
    where: dict[str, Scalar | Reference]
    max_increase: int | None


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    window: Interval
    context: dict[str, Scalar]
    evidence: tuple[EvidenceStep, ...]
    checks: tuple[Check, ...]


@dataclass(frozen=True)
class Exercise:
    title: str
    cases: tuple[Case, ...]


def object_at(value: Any, path: str) -> dict:
    if not isinstance(value, dict):
        raise InputError(f"{path} must be an object")
    return value


def array_at(value: Any, path: str) -> list:
    if not isinstance(value, list):
        raise InputError(f"{path} must be an array")
    return value


def text(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{path} must be a nonempty string")
    return value


def integer(value: Any, path: str) -> int:
    if type(value) is not int:
        raise InputError(f"{path} must be an integer millisecond value")
    return value


def scalar(value: Any, path: str) -> Scalar:
    if value is not None and type(value) not in (str, int, float, bool):
        raise InputError(f"{path} must be a JSON scalar")
    if isinstance(value, float) and not math.isfinite(value):
        raise InputError(f"{path} must be finite")
    return value


def unique(values: list[str], path: str) -> None:
    if len(set(values)) != len(values):
        raise InputError(f"{path} contains duplicate identifiers")


def allowed(source: dict, fields: set[str], path: str) -> None:
    extra = source.keys() - fields
    if extra:
        raise InputError(f"{path} contains unknown keys: {', '.join(sorted(extra))}")


def interval(value: Any, path: str) -> Interval:
    endpoints = array_at(value, path)
    if len(endpoints) != 2:
        raise InputError(f"{path} must contain a start and end time")
    start, end = (integer(point, path) for point in endpoints)
    if start > end:
        raise InputError(f"{path} ends before it starts")
    return Interval(start, end)


def merge_coverage(windows: list[Interval]) -> tuple[Interval, ...]:
    spans: list[Interval] = []
    for window in sorted(windows, key=lambda span: span.start):
        if spans and window.start <= spans[-1].end + 1:
            previous = spans.pop()
            spans.append(Interval(previous.start, max(previous.end, window.end)))
        else:
            spans.append(window)
    return tuple(spans)


def scalar_fields(value: Any, path: str) -> dict[str, Scalar]:
    return {text(key, path): scalar(item, f"{path}.{key}") for key, item in object_at(value, path).items()}


def parse_capture(value: Any, alert: bool = False) -> Capture:
    noun, category = ("alerts", "rule") if alert else ("events", "kind")
    capture = object_at(value, "capture")
    allowed(capture, {"label", "sources", noun}, "capture")
    label = text(capture.get("label"), "capture.label")

    sources = {}
    for name, item in object_at(capture.get("sources"), "capture.sources").items():
        path = f"capture.sources.{name}"
        text(name, path)
        raw = object_at(item, path)
        allowed(raw, {"offsetMs", "coverage"}, path)
        offset = integer(raw.get("offsetMs", 0), f"{path}.offsetMs")
        windows = [interval(piece, f"{path}.coverage[{i}]").shift(offset)
                   for i, piece in enumerate(array_at(raw.get("coverage"), f"{path}.coverage"))]
        sources[name] = Source(offset, merge_coverage(windows))

    records = []
    for i, item in enumerate(array_at(capture.get(noun), f"capture.{noun}")):
        path = f"capture.{noun}[{i}]"
        record = object_at(item, path)
        allowed(record, {"id", "source", category, "atMs", "fields"}, path)
        origin = text(record.get("source"), f"{path}.source")
        if origin not in sources:
            raise InputError(f"{path} refers to undeclared source {origin!r}")
        local = integer(record.get("atMs"), f"{path}.atMs")
        records.append(Record(text(record.get("id"), f"{path}.id"), origin,
                              text(record.get(category), f"{path}.{category}"), local,
                              local + sources[origin].offset, scalar_fields(record.get("fields", {}), f"{path}.fields")))
    unique([entry.id for entry in records], f"capture.{noun}")
    return Capture(label, sources, tuple(sorted(records, key=lambda item: (item.at_ms, item.id))))


def conditions(value: Any, path: str, available: set[str]) -> dict[str, Scalar | Reference]:
    parsed = {}
    for key, wanted in object_at(value, path).items():
        text(key, path)
        if isinstance(wanted, dict):
            allowed(wanted, {"ref"}, f"{path}.{key}")
            name = text(wanted.get("ref"), f"{path}.{key}.ref")
            if name not in available:
                raise InputError(f"{path}.{key} references {name!r} before it is bound")
            parsed[key] = Reference(name)
        else:
            parsed[key] = scalar(wanted, f"{path}.{key}")
    return parsed


def parse_exercise(value: Any) -> Exercise:
    raw = object_at(value, "exercise")
    allowed(raw, {"title", "cases"}, "exercise")
    cases = []
    for i, item in enumerate(array_at(raw.get("cases"), "exercise.cases")):
        path = f"exercise.cases[{i}]"
        entry = object_at(item, path)
        allowed(entry, {"id", "title", "window", "context", "evidence", "checks"}, path)
        name = text(entry.get("id"), f"{path}.id")
        context = scalar_fields(entry.get("context", {}), f"{path}.context")
        available = set(context)
        evidence = []
        for j, item in enumerate(array_at(entry.get("evidence"), f"{path}.evidence")):
            step = f"{path}.evidence[{j}]"
            part = object_at(item, step)
            allowed(part, {"source", "kind", "where", "bind"}, step)
            bindings = {text(alias, step): text(field, f"{step}.bind.{alias}")
                        for alias, field in object_at(part.get("bind", {}), f"{step}.bind").items()}
            evidence.append(EvidenceStep(text(part.get("source"), f"{step}.source"),
                                         text(part.get("kind"), f"{step}.kind"),
                                         conditions(part.get("where", {}), f"{step}.where", available), bindings))
            available.update(bindings)

        checks = []
        for j, item in enumerate(array_at(entry.get("checks"), f"{path}.checks")):
            step = f"{path}.checks[{j}]"
            part = object_at(item, step)
            allowed(part, {"id", "title", "stream", "rule", "expect", "delayMs", "where", "maxLatencyIncreaseMs"}, step)
            check_id = text(part.get("id"), f"{step}.id")
            goal = part.get("expect")
            if goal not in ("present", "absent"):
                raise InputError(f"{step}.expect must be present or absent")
            delay = interval(part.get("delayMs"), f"{step}.delayMs")
            if delay.start < 0:
                raise InputError(f"{step}.delayMs must begin at or after the evidence anchor")
            max_increase = None
            if "maxLatencyIncreaseMs" in part:
                max_increase = integer(part["maxLatencyIncreaseMs"], f"{step}.maxLatencyIncreaseMs")
                if max_increase < 0 or goal != "present":
                    raise InputError(f"{step}.maxLatencyIncreaseMs requires a nonnegative budget on a presence check")
            checks.append(Check(check_id, text(part.get("title", check_id), f"{step}.title"),
                                text(part.get("stream"), f"{step}.stream"), text(part.get("rule"), f"{step}.rule"),
                                goal, delay, conditions(part.get("where", {}), f"{step}.where", available), max_increase))
        unique([check.id for check in checks], f"{path}.checks")
        if not evidence or not checks:
            raise InputError(f"{path} needs at least one evidence step and one check")
        cases.append(Case(name, text(entry.get("title", name), f"{path}.title"), interval(entry.get("window"), f"{path}.window"),
                          context, tuple(evidence), tuple(checks)))
    unique([case.id for case in cases], "exercise.cases")
    if not cases:
        raise InputError("exercise must contain at least one case")
    return Exercise(text(raw.get("title"), "exercise.title"), tuple(cases))


def duplicate_keys(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=duplicate_keys)
    except (OSError, ValueError) as error:
        raise InputError(f"{path}: {error}") from error
