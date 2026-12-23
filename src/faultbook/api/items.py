from faultbook.api.evidence_projection import evidence_path, longest_shown, observed_value
from faultbook.api.models import (
    DevelopmentItem,
    EvidenceFact,
    ItemKey,
    Items,
    Outcome,
    ValueKind,
    value_kind,
)
from faultbook.api.trace import trace_of
from faultbook.ingest.evidence import Fact
from faultbook.ingest.project import Item, Project
from faultbook.ingest.records import Json, canonical
from faultbook.ingest.ui_evidence import (
    EvidenceUnavailable,
    development_keys,
    item_key,
    visible_item,
)

_MAX_TEXT = 2 * 1024**2


def list_items(project: Project) -> Items:
    with project.ui_database.read_connection() as db:
        return Items(items=[ItemKey(id=key) for key in development_keys(db)])


def read_item(project: Project, scope: str, key: str) -> DevelopmentItem | None:
    with project.ui_database.read_connection() as db:
        try:
            number = visible_item(db, key).id
        except EvidenceUnavailable:
            number = _legacy_number(scope, key)
    if number is None:
        return None
    item = project.read_for_display(number)
    if item is None:
        return None
    with project.ui_database.read_connection() as db:
        try:
            opaque = item_key(db, number)
        except EvidenceUnavailable:
            return None
    return _present_item(item, opaque)


def _legacy_number(scope: str, key: str) -> int | None:
    prefix, _, suffix = key.rpartition("-")
    if (
        prefix != f"{scope}-item"
        or not suffix.isascii()
        or not suffix.isdecimal()
        or len(suffix) > 19
    ):
        return None
    number = int(suffix)
    if not 0 < number <= 2**63 - 1 or key != f"{scope}-item-{number}":
        return None
    return number


def _present_item(item: Item, key: str) -> DevelopmentItem:
    input_text, input_kind = _text(item, "input")
    reference, reference_kind = _text(item, "reference")
    trace, trace_conflicting = trace_of(item)
    trace_unavailable = trace_conflicting is None
    conflicting = True if item.conflicting else trace_conflicting
    return DevelopmentItem(
        id=key,
        source=_render(item.source),
        execution_id=_render(item.execution_id) if item.execution_id is not None else None,
        execution_id_kind=(
            "integer"
            if isinstance(item.execution_id, int)
            else "string"
            if item.execution_id is not None
            else None
        ),
        input=input_text,
        input_kind=input_kind,
        reference=reference,
        reference_kind=reference_kind,
        evidence=_ordered_evidence(item),
        outcome=_outcome(item),
        conflicting=conflicting,
        unresolved=item.provisional
        or item.ambiguous
        or conflicting is True
        or item.retired
        or trace_unavailable,
        trace=trace,
        trace_unavailable=trace_unavailable,
    )


def _ordered_evidence(item: Item) -> list[EvidenceFact]:
    parts: dict[str, Fact | None] = {}
    for fact in item.facts:
        if path := evidence_path(fact.field):
            parts[path] = None if path in parts else fact
    for choice, _ in item.resolutions:
        if path := evidence_path(choice.field):
            parts[path] = choice
    # Array indices are decimal, so sort by digit count before comparing text.
    ordered = sorted(parts, key=lambda p: (p.rpartition("/")[0], len(p), p))
    entries = [(path, part) for path in ordered if (part := parts[path]) is not None]
    values = [observed_value(part.field, part.value, limit=_MAX_TEXT) for _, part in entries]
    sizes = [len(value.text) for value in values]
    if sum(sizes) > _MAX_TEXT:
        limit = longest_shown(sizes, _MAX_TEXT)
        values = [observed_value(part.field, part.value, limit=limit) for _, part in entries]
    return [
        EvidenceFact(label=f"Evidence {path}", value=value)
        for (path, _), value in zip(entries, values, strict=True)
    ]


def _values(item: Item, name: str) -> list[Json]:
    for fact, _reason in item.resolutions:
        if fact.field == (name,):
            return [fact.value]
    return [fact.value for fact in item.facts if fact.field == (name,)]


def _render(value: Json) -> str:
    return (
        value.encode("utf-8", "backslashreplace").decode("utf-8")
        if isinstance(value, str)
        else canonical(value)
    )


def _text(item: Item, name: str) -> tuple[str | None, ValueKind | None]:
    values = _values(item, name)
    if len(values) != 1:
        return None, None
    return _render(values[0]), value_kind(values[0])


def _outcome(item: Item) -> Outcome:
    values = _values(item, "outcome")
    if len(values) == 1 and isinstance(payload := values[0], dict):
        state = payload["state"]
        if state in ("response", "error", "missing"):
            return Outcome(
                state=state,
                text=_render(payload["value"]) if "value" in payload else None,
                kind=value_kind(payload["value"]) if "value" in payload else None,
            )
    return Outcome(state="unresolved")
