import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from itertools import zip_longest
from typing import get_args

from faultbook.api.evidence_projection import evidence_path, safe_text
from faultbook.api.trace import preview_call, resolved_trace
from faultbook.comparison.batches import (
    Batch,
    Run,
    current_labels,
    observed_item,
    runs,
    selected_batches,
)
from faultbook.comparison.models import (
    Attempt,
    Change,
    Compare,
    Comparison,
    Difference,
    InspectPair,
    Pair,
)
from faultbook.ingest.jsonl import ADAPTER
from faultbook.ingest.otlp.summary import SpanEvidence
from faultbook.ingest.otlp.values import RESULT
from faultbook.ingest.policy import expose_totals
from faultbook.ingest.records import canonical
from faultbook.review.session import ReviewError

_PAGE_SIZE = 25


def _change(left: list[Attempt], right: list[Attempt]) -> Change:
    if not left or not right:
        return "unpaired" if all(a.state != "unresolved" for a in left + right) else "unresolved"
    a = next((i for i in left if i.selected), None)
    b = next((i for i in right if i.selected), None)
    if not a or not b or "unresolved" in (a.state, b.state):
        return "unresolved"
    if a.key == b.key:
        return "same_run"
    if "missing" in (a.state, b.state):
        return "incomplete"
    if a.state == "response":
        return "both_completed" if b.state == "response" else "regressed"
    return "recovered" if b.state == "response" else "both_failed"


def _choose(attempts: list[Attempt], selected: set[str]) -> None:
    choices = [a for a in attempts if a.key in selected]
    if len(choices) > 1:
        raise ReviewError("Choose one attempt per input and batch.")
    if len(attempts) == 1:
        attempts[0].selected = True
    elif choices:
        choices[0].selected = True


def compare(db: sqlite3.Connection, spec: Compare) -> Comparison:
    before, after = selected_batches(db, spec)
    labels = current_labels(db)
    left, right = runs(db, before, labels), runs(db, after, labels)
    pairs: dict[str, tuple[list[Attempt], list[Attempt]]] = {}
    for index, batch in enumerate((left, right)):
        for run in batch.values():
            # Missing IDs stay separate even if prompt text and execution ID match.
            identity = run.input_id or f"?{index}{run.item}"
            pairs.setdefault(identity, ([], []))[index].append(run.attempt)
    earlier = {p.key for p in spec.choices if p.side == "before"}
    later = {p.key for p in spec.choices if p.side == "after"}
    if earlier - left.keys() or later - right.keys():
        raise ReviewError("The chosen attempts are unavailable. Reload the batches.")
    counts: Counter[Change] = Counter()
    start = (spec.page - 1) * _PAGE_SIZE
    rows: list[Pair] = []
    total = 0
    for identity, (a, b) in pairs.items():
        _choose(a, earlier)
        _choose(b, later)
        change = _change(a, b)
        counts[change] += 1
        if spec.filter and spec.filter != change:
            continue
        if start <= total < start + _PAGE_SIZE:
            for attempt in a + b:
                (left.get(attempt.key) or right[attempt.key]).expose(db)
            rows.append(
                Pair(
                    input_id=None if identity.startswith("?") else identity,
                    change=change,
                    before=a,
                    after=b,
                )
            )
        total += 1
    expose_totals(db, {run.group for batch in (left, right) for run in batch.values()})
    return Comparison(
        counts={key: counts[key] for key in get_args(Change.__value__)},
        comparable=sum(
            counts[k] for k in ("both_completed", "both_failed", "regressed", "recovered")
        ),
        before_completed=counts["both_completed"] + counts["regressed"],
        after_completed=counts["both_completed"] + counts["recovered"],
        total=total,
        more=total > start + _PAGE_SIZE,
        rows=rows,
    )


@dataclass(frozen=True)
class Entry:
    value: str
    call: SpanEvidence | None = field(default=None, compare=False)


def _results(db: sqlite3.Connection, batch: Batch, run: Run) -> list[Entry] | None:
    item = observed_item(db, batch.number, run.item)
    if item is None:
        return None
    if batch.adapter == ADAPTER:
        parts: dict[int, str] = {}
        for fact in item.facts:
            if path := evidence_path(fact.field):
                value = fact.value
                if not isinstance(value, dict) or value.get("truncated"):
                    return None
                position = int(path.rpartition("/")[2])
                if position in parts:
                    return None
                parts[position] = canonical(value["value"])
        return [Entry(parts[i]) for i in sorted(parts)]
    _, spans, conflicts = resolved_trace(item)
    tools = [span for span, _ in spans if span.operation == "tool"]
    if conflicts is not False or any(
        span.start_ns is None or "truncated" in span.tool_flags or "missing" in span.tool_flags
        for span in tools
    ):
        return None
    return [
        Entry(
            canonical(
                {
                    "tool": span.fields.get("gen_ai.tool.name", span.name),
                    "result": span.fields.get(RESULT),
                    "failed": "failed" in span.tool_flags,
                }
            ),
            span,
        )
        for span in tools
    ]


def inspect(db: sqlite3.Connection, spec: InspectPair) -> Difference:
    before, after = selected_batches(db, spec)
    left = runs(db, before, {}, item_key=spec.left).get(spec.left)
    right = runs(db, after, {}, item_key=spec.right).get(spec.right)
    if (
        not left
        or not right
        or not left.input_id
        or left.input_id != right.input_id
        or left.item == right.item
    ):
        raise ReviewError("Choose two distinct attempts for the same input.")
    left.expose(db)
    right.expose(db)
    if before.adapter != after.adapter or "unresolved" in (left.attempt.state, right.attempt.state):
        return Difference(kind="unavailable")
    a, b = _results(db, before, left), _results(db, after, right)
    if a is None or b is None or not (a or b):
        return Difference(kind="unavailable")
    for position, (x, y) in enumerate(zip_longest(a, b), 1):
        if x != y:
            first, short_x = preview_call(x.call) if x and x.call else (None, False)
            second, short_y = preview_call(y.call) if y and y.call else (None, False)
            return Difference(
                kind="evidence" if before.adapter == ADAPTER else "tool",
                position=position,
                before=safe_text(x.value, limit=4096) if x else None,
                after=safe_text(y.value, limit=4096) if y else None,
                before_call=first,
                after_call=second,
                shortened=short_x
                or short_y
                or any(entry and not entry.call and len(entry.value) > 4096 for entry in (x, y)),
            )
    return Difference(kind="unchanged")
