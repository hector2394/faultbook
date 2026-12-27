import sqlite3

from pydantic import TypeAdapter

from faultbook.images.detection import compare_labels
from faultbook.images.models import (
    BoxAssessment,
    DetectionReport,
    ImageBatch,
    ImageChange,
    ImageItem,
    ImageReview,
    ImageSpec,
    RevealImages,
)
from faultbook.images.storage import load_spec, original
from faultbook.review.models import Decide, Label, Undo
from faultbook.review.session import ReviewError, check_label

_EVENT = TypeAdapter(ImageChange)


def require_frozen_rule(db: sqlite3.Connection, spec: ImageSpec) -> None:
    if not spec.frozen_from:
        return
    development = load_spec(db, spec.frozen_from)
    if (
        development.split != "development"
        or spec.rule != development.rule
        or spec.categories != development.categories
    ):
        raise ReviewError("Use the same class map and thresholds as the development batch.")
    if not db.execute(
        """SELECT 1 FROM image_events WHERE batch=? AND report IS NOT NULL
           AND json_extract(report,'$.missed_images.total')>0""",
        (spec.frozen_from,),
    ).fetchone():
        raise ReviewError("Compare the rule against human labels in development first.")


def review_images(
    db: sqlite3.Connection, batch: str, action: ImageChange | None = None
) -> ImageReview:
    spec = load_spec(db, batch)
    items: list[ImageItem] = []
    checks: dict[str, BoxAssessment] = {}
    for raw, check in db.execute(
        "SELECT evidence,assessment FROM image_items WHERE batch=? ORDER BY rowid", (batch,)
    ):
        item = ImageItem.model_validate_json(raw)
        items.append(item)
        if check:
            checks[item.id] = BoxAssessment.model_validate_json(check)
    labels: dict[int, Label] = {}
    version = 0
    report = None

    def apply(key: int, change: ImageChange) -> None:
        if isinstance(change, Decide):
            labels[key] = Label(
                **change.model_dump(),
                id=key,
                reviewer="local",
                selection=spec.split,
                reversed=False,
            )
        elif isinstance(change, Undo):
            labels[change.target].reversed = True

    for version, raw, saved in db.execute(
        "SELECT id,action_json,report FROM image_events WHERE batch=? ORDER BY id", (batch,)
    ):
        apply(version, _EVENT.validate_json(raw))
        if saved:
            report = DetectionReport.model_validate_json(saved)

    if action:
        if report:
            raise ReviewError("The decisions used for this comparison are locked.")
        if version != action.version:
            raise ReviewError("Review changed in another tab. Reload before saving.")
        current = _current(labels)
        if isinstance(action, Decide):
            _validate(items, current, action)
            if action.value != "Defer":
                original(db, batch, action.execution)
        elif isinstance(action, RevealImages):
            if not checks or not _ready(items, current):
                raise ReviewError("Decide or defer each eligible image before revealing the check.")
            for label in current.values():
                if label.value != "Defer":
                    original(db, batch, label.execution)
            report = compare_labels(checks, current)
        elif not any(label.id == action.target for label in current.values()):
            raise ReviewError("This label can no longer be undone.")
        version = db.execute(
            "INSERT INTO image_events(batch,action_json,report) VALUES (?,?,?) RETURNING id",
            (batch, action.model_dump_json(), report.model_dump_json() if report else None),
        ).fetchone()[0]
        apply(version, action)
    current = _current(labels)
    if report and spec.split == "development":
        for item in items:
            item.assessment = checks[item.id]
    return ImageReview(
        batch=ImageBatch(
            id=batch,
            source=spec.source,
            run=spec.run,
            split=spec.split,
            count=len(items),
            rule=spec.rule,
            compared=report.missed_images.total if report else None,
        ),
        prompt=spec.prompt,
        group=spec.group,
        version=version,
        items=items,
        history=list(labels.values()),
        ready=bool(checks) and not report and _ready(items, current),
        report=report,
    )


def _current(labels: dict[int, Label]) -> dict[str, Label]:
    return {entry.execution: entry for entry in labels.values() if not entry.reversed}


def _ready(items: list[ImageItem], current: dict[str, Label]) -> bool:
    return all(item.blocked or item.id in current for item in items)


def _validate(items: list[ImageItem], current: dict[str, Label], action: Decide) -> None:
    item = next((item for item in items if item.id == action.execution), None)
    if action.revision != 1 or item is None:
        raise ReviewError("Image unavailable or evidence changed.")
    check_label(action, {})
    if action.call is not None:
        raise ReviewError("An image has no tool calls.")
    if item.blocked and action.value != "Defer":
        raise ReviewError("Only defer is available for excluded evidence.")
    if action.execution in current and not action.reason.strip():
        raise ReviewError("Record a short reason when revising a label.")
