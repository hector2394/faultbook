from faultbook.api.models import EvidenceValue, value_kind
from faultbook.ingest.otlp.genai import MODEL_FIELDS, TOOL_FIELDS
from faultbook.ingest.records import Json, canonical

MAX_EVIDENCE_TEXT = 4096
_TOP_LABELS = {"input": "Input", "reference": "Reference", "outcome": "Actual response"}
_STEP_LABELS = {
    "name": "Step name",
    "status": "Step status",
    "outcome": "Step outcome",
    "start_ns": "Step start",
    "end_ns": "Step end",
}
_KNOWN_PARTS = frozenset((*MODEL_FIELDS, *TOOL_FIELDS))


def evidence_path(field: tuple[Json, ...]) -> str | None:
    if len(field) != 2 or field[0] != "parts" or not isinstance(field[1], str):
        return None
    path = field[1]
    index = path.rpartition("/")[2]
    if path.startswith("/") and index.isascii() and index.isdecimal() and path.isprintable():
        return path
    return None


def label_for(field: tuple[Json, ...]) -> str | None:
    if path := evidence_path(field):
        return f"Evidence {path}"
    if len(field) == 1 and isinstance(field[0], str):
        return _TOP_LABELS.get(field[0])
    if len(field) == 3 and field[0] == "steps" and isinstance(field[2], str):
        return _STEP_LABELS.get(field[2])
    if (
        len(field) == 4
        and field[0] == "steps"
        and field[2] in ("parts", "attributes")
        and isinstance(field[3], str)
        and field[3] in _KNOWN_PARTS
    ):
        return field[3]
    return None


def step_id_for(field: tuple[Json, ...]) -> str | None:
    if len(field) > 2 and field[0] == "steps" and isinstance(field[1], str):
        return safe_text(field[1], limit=256)
    return None


def safe_text(value: str, *, limit: int) -> str:
    clean = value.encode("utf-8", "backslashreplace").decode("utf-8")
    return clean if len(clean) <= limit else clean[:limit] + "…"


def longest_shown(sizes: list[int], budget: int) -> int:
    """Shorten the longest values first, so names and later results stay readable."""
    for shown, size in enumerate(sorted(sizes)):
        share = budget // (len(sizes) - shown)
        if size > share:
            return share
        budget -= size
    return max(sizes, default=0)


def observed_value(
    field: tuple[Json, ...], value: Json, *, limit: int = MAX_EVIDENCE_TEXT
) -> EvidenceValue:
    if (
        field
        and field[-1] == "outcome"
        and isinstance(value, dict)
        and value.get("state") == "response"
        and not value.get("truncated")
        and "value" in value
    ):
        value = value["value"]
    if evidence_path(field) and isinstance(value, dict) and value.get("kind") == "evidence":
        value = value["value"]
    text = value if isinstance(value, str) else canonical(value)
    rendered = safe_text(text, limit=limit)
    return EvidenceValue(text=rendered, kind=value_kind(value), truncated=len(rendered) > limit)
