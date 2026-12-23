"""Terminal, HTML, and CI reports for the same replay result."""

from html import escape
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from .review import Comparison, Outcome, PASS, Review

STATUS = {
    "matched": "Matched",
    "silent": "Silent as expected",
    "unexpected": "Unexpected alert",
    "missed": "Missed",
    "contested": "Contested alert",
    "unverifiable": "Unverifiable",
}

TRANSITION = {
    "regressed": "Regression",
    "latency_regression": "Latency regression",
    "visibility_lost": "Visibility lost",
    "visibility_restored": "Visibility restored",
    "improved": "Improved",
    "persistent_failure": "Persistent failure",
    "unverifiable": "Unverifiable",
    "stable": "Stable",
}


def needs_review(item: Comparison) -> bool:
    return item.candidate.status not in PASS or item.transition == "latency_regression"


def terminal(result: Review) -> str:
    lines = [
        f"Signal Ledger · {result.title}",
        f"{result.baseline} → {result.candidate}",
        f"{len(result.comparisons)} checks · {sum(needs_review(item) for item in result.comparisons)} need review",
        "",
    ]
    for item in result.comparisons:
        delta = f" · {item.delta_ms:+d} ms" if item.delta_ms is not None else ""
        lines.append(f"{item.case_id}/{item.check.id}  {STATUS[item.baseline.status]} → {STATUS[item.candidate.status]}"
                     f"  [{TRANSITION[item.transition]}{delta}]")
        if needs_review(item):
            lines.append(f"  {item.candidate.reason}")
            if item.candidate.claimed_by:
                lines.append("  Claimed by " + ", ".join(item.candidate.claimed_by))
            if item.transition == "latency_regression":
                lines.append(f"  Increase exceeds the {item.check.max_increase} ms budget.")
    lines.extend([
        "",
        f"Unique alert credits  baseline {result.baseline_attributed}/{result.baseline_alerts} · "
        f"candidate {result.candidate_attributed}/{result.candidate_alerts}",
    ])
    return "\n".join(lines)


def xml_text(text: str) -> str:
    return "".join(char if char in "\t\n\r" or 32 <= ord(char) <= 0xD7FF or
                   0xE000 <= ord(char) <= 0xFFFD or 0x10000 <= ord(char) <= 0x10FFFF else "\uFFFD" for char in text)


def junit(result: Review) -> str:
    failures = sum(needs_review(item) and item.candidate.status != "unverifiable" for item in result.comparisons)
    errors = sum(item.candidate.status == "unverifiable" for item in result.comparisons)
    suite = ET.Element("testsuite", {"name": xml_text(result.title), "tests": str(len(result.comparisons)),
                                    "failures": str(failures), "errors": str(errors)})
    for item in result.comparisons:
        case = ET.SubElement(suite, "testcase", {"classname": xml_text(item.case_id), "name": xml_text(item.check.id)})
        if needs_review(item):
            kind = "error" if item.candidate.status == "unverifiable" else "failure"
            failure = ET.SubElement(case, kind, {"message": TRANSITION[item.transition]})
            text = item.candidate.reason
            if item.delta_ms is not None:
                text += f" Response time changed by {item.delta_ms:+d} ms."
            failure.text = xml_text(text)
        extra = ET.SubElement(case, "system-out")
        extra.text = xml_text(f"{STATUS[item.baseline.status]} → {STATUS[item.candidate.status]}")
    ET.indent(suite)
    return ET.tostring(suite, encoding="unicode", xml_declaration=True)


def outcome(label: str, item: Outcome, max_delay: int) -> str:
    timing = ""
    if item.delay_ms is not None:
        fill = min(100, item.delay_ms / max(1, max_delay) * 100)
        timing = f"<span class='lag'>{item.delay_ms} ms</span><span class='meter' aria-hidden='true'><i style='--fill:{fill:.2f}%'></i></span>"
    window = ""
    if item.window:
        window = f"<span>Capture window {item.window.start}–{item.window.end} ms</span>"
    alert = f"<span>Alert <code>{escape(item.alert.id)}</code></span>" if item.alert else ""
    candidates = ""
    if item.candidate_ids:
        ids = ", ".join(item.candidate_ids)
        candidates = f"<span>Matching alerts <code>{escape(ids)}</code></span>"
    owners = ""
    if item.claimed_by:
        owners = f"<span>Attributed to <code>{escape(', '.join(item.claimed_by))}</code></span>"
    return (
        f"<article class='outcome' data-state='{item.status}'><header><h3>{escape(label)}</h3>"
        f"<strong>{STATUS[item.status]}</strong></header><p>{escape(item.reason)}</p>"
        f"{timing}<div class='outcome-info'>{window}{alert}{candidates}{owners}</div></article>"
    )


def details(result: Review, item: Comparison) -> str:
    evidence = result.cases[item.case_id]
    witness = "".join(
        f"<li><time>{event.at_ms} ms</time><code>{escape(event.id)}</code>"
        f"<span>{escape(event.source)} · {escape(event.category)}"
        f"{f' · local {event.local_ms} ms' if event.local_ms != event.at_ms else ''}</span></li>"
        for event in evidence.events
    )
    chain = f"<ol class='chain'>{witness}</ol>" if witness else f"<p>{escape(evidence.reason)}</p>"
    if evidence.competing_anchors:
        alternatives = ", ".join(f"{record.id} at {record.at_ms} ms" for record in evidence.competing_anchors)
        chain += f"<p>Candidate anchors <code>{escape(alternatives)}</code></p>"
    if evidence.bindings:
        values = ", ".join(f"{key}={json.dumps(value, ensure_ascii=False)}" for key, value in evidence.bindings.items())
        chain += f"<p>Joined values <code>{escape(values)}</code></p>"
    timing = f" · {item.delta_ms:+d} ms" if item.delta_ms is not None else ""
    flag = "review" if needs_review(item) else "passing"
    return f"""
    <details class="reading" data-filter-group="{flag}">
      <summary>
        <span><b>{escape(item.check.title)}</b><small>{escape(item.case_title)}</small></span>
        <span class="transition">{TRANSITION[item.transition]}{timing}</span>
      </summary>
      <div class="reading-body">
        <p class="contract"><code>{escape(item.check.stream)}/{escape(item.check.rule)}</code> · Expected {item.check.expect} · {item.check.delay.start}–{item.check.delay.end} ms after anchor</p>
        <div class="outcomes">{outcome(result.baseline, item.baseline, item.check.delay.end)}
        {outcome(result.candidate, item.candidate, item.check.delay.end)}</div>
        <div class="evidence"><h3>Telemetry evidence</h3>{chain}</div>
      </div>
    </details>"""


def html(result: Review) -> str:
    assets = Path(__file__).parent
    css = (assets / "report.css").read_text(encoding="utf-8")
    js = (assets / "report.js").read_text(encoding="utf-8")
    title = escape(result.title)
    mark = "Review required" if result.blocked else "All checks passed"
    failing = sum(needs_review(item) for item in result.comparisons)
    known = len(result.comparisons) - result.candidate_counts.get("unverifiable", 0)
    readings = "".join(details(result, item) for item in result.comparisons)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#191e27">
<title>Signal Ledger · {title}</title>
<style>{css}</style>
</head>
<body>
<header class="topbar"><div class="shell"><i aria-hidden="true"></i>Signal Ledger</div></header>
<main class="shell">
  <section class="intro" aria-labelledby="title">
    <p class="eyebrow">{mark}</p>
    <h1 id="title">{title}</h1>
    <p>{escape(result.baseline)} → {escape(result.candidate)} · {escape(result.telemetry)}</p>
    <div class="metrics">
      <div><strong>{len(result.comparisons)}</strong><span>Checks</span></div>
      <div><strong>{failing}</strong><span>Need review</span></div>
      <div><strong>{known}</strong><span>Measurable candidate checks</span></div>
      <div><strong>{result.candidate_attributed}/{result.candidate_alerts}</strong><span>Candidate alerts credited</span></div>
    </div>
  </section>
  <section aria-labelledby="comparisons">
    <header class="compare-header">
      <h2 id="comparisons">Check results</h2>
      <nav class="filters" aria-label="Filter checks" hidden>
        <button data-filter="all" type="button" aria-pressed="true">All</button>
        <button data-filter="review" type="button" aria-pressed="false">Needs review</button>
        <button data-filter="passing" type="button" aria-pressed="false">Passing</button>
      </nav>
    </header>
    <p class="empty" id="empty" hidden>No checks in this view.</p>
    {readings}
  </section>
  <footer>One alert can satisfy one presence check per capture. The timestamps shown in this report share the exercise's millisecond time base.</footer>
</main>
<script>{js}</script>
</body>
</html>
"""
