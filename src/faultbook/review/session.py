import sqlite3

from pydantic import TypeAdapter

from faultbook.ingest.database import UiDatabase
from faultbook.review.models import (
    Change,
    Command,
    Decide,
    Define,
    Group,
    Label,
    Mode,
    Open,
    ReviewItem,
    ReviewState,
    Undo,
)
from faultbook.review.queue import enqueue

_CHANGE = TypeAdapter(Change)


class ReviewError(ValueError):
    pass


def _state(db: sqlite3.Connection, start: bool) -> tuple[ReviewState, dict[str, int]]:
    if start:
        enqueue(db)
    rows = db.execute("""
        SELECT k.key,q.item_id,q.revision,q.selection
        FROM review_queue q JOIN ui_item_keys k ON q.item_id=k.item_id
        JOIN items i ON i.id=q.item_id JOIN input_groups g ON g.id=i.group_id
        WHERE g.split='development' AND NOT g.retired ORDER BY q.position
    """).fetchall()
    evidence = {key: item for key, item, _, _ in rows}
    order = {key: route for key, _, _, route in rows}
    state = ReviewState(
        version=0,
        items=[ReviewItem(id=key, revision=revision) for key, _, revision, _ in rows],
        modes=[],
        history=[],
        groups={},
        last_group=None,
    )
    events = [
        (key, reviewer, _CHANGE.validate_json(raw))
        for key, reviewer, raw in db.execute(
            "SELECT id,reviewer,action_json FROM review_events ORDER BY id"
        )
    ]
    reversed_ids = {action.target for _, _, action in events if isinstance(action, Undo)}
    for key, reviewer, action in events:
        state.version = key
        if isinstance(action, Define):
            previous = next((m for m in reversed(state.modes) if m.id == action.mode), None)
            revision = 1
            if previous:
                changed = previous.model_dump(
                    exclude={"id", "revision", "name"}
                ) != action.fields.model_dump(exclude={"name"})
                revision = previous.revision + int(changed)
            state.modes.append(
                Mode(id=action.mode or key, revision=revision, **action.fields.model_dump())
            )
        elif isinstance(action, Decide) and action.execution in evidence:
            state.history.append(
                Label(
                    **action.model_dump(),
                    id=key,
                    reviewer=reviewer,
                    selection=order[action.execution],
                    reversed=key in reversed_ids,
                )
            )
        elif isinstance(action, Group) and key not in reversed_ids:
            _apply_group(state, action, key)
    return state, evidence


def _apply_group(state: ReviewState, action: Group, key: int) -> None:
    visible = {entry.id for entry in state.history}
    for note in action.notes:
        if note not in visible:
            continue
        members = set(state.groups.get(str(note), []))
        if action.operation == "move":
            members = {action.mode}
        elif action.operation == "remove":
            members.discard(action.mode)
        else:
            members.add(action.mode)
        state.groups[str(note)] = sorted(members)
    if visible.issuperset(action.notes):
        state.last_group = key


def _check_label(action: Decide, modes: dict[int, Mode]) -> None:
    if action.mode:
        mode = modes.get(action.mode)
        if (
            not mode
            or mode.revision != action.rubric
            or action.value not in ("Present", "Absent", "Unreviewed")
        ):
            raise ReviewError("Check the active rubric.")
    elif action.rubric or action.value not in ("Pass", "Fail", "Defer"):
        raise ReviewError("Choose an outcome.")
    if action.value == "Fail" and not action.note.strip():
        raise ReviewError("Explain the first problem before saving.")
    if action.value != "Fail" and (action.note or action.call is not None):
        raise ReviewError("Only failures can have notes or linked calls.")


def _validate(state: ReviewState, keys: dict[str, int], action: Change) -> int | None:
    if action.version != state.version:
        raise ReviewError("Review changed in another tab. Reload before saving.")
    modes = {mode.id: mode for mode in state.modes}
    revisions = {item.id: item.revision for item in state.items}
    if isinstance(action, Define):
        if action.mode and action.mode not in modes:
            raise ReviewError("Unknown mode.")
        if any(
            m.id != action.mode and m.name.casefold() == action.fields.name.casefold()
            for m in modes.values()
        ):
            raise ReviewError("Choose a distinct name.")
        if any(key not in modes or key >= action.mode > 0 for key in action.fields.predecessors):
            raise ReviewError("Choose earlier modes as predecessors.")
        return None
    if isinstance(action, Decide):
        if revisions.get(action.execution) != action.revision:
            raise ReviewError("Trace unavailable or evidence changed.")
        evidence = keys[action.execution]
        _check_label(action, modes)
        return evidence
    active = {
        (label.execution, label.mode): label
        for label in state.history
        if not label.reversed
        and revisions[label.execution] == label.revision
        and (not label.mode or modes[label.mode].revision == label.rubric)
    }
    if isinstance(action, Undo):
        if state.last_group == action.target:
            return None
        for label in active.values():
            if label.id == action.target:
                return keys[label.execution]
        raise ReviewError("This change can no longer be undone.")
    notes = {label.id for label in active.values() if label.value == "Fail"}
    if action.mode not in modes or not notes.issuperset(action.notes):
        raise ReviewError("Select current failure notes and an existing mode.")
    return None


def review(database: UiDatabase, action: Command) -> ReviewState:
    with database.transaction() as db:
        state, keys = _state(db, isinstance(action, Open))
        if isinstance(action, Open):
            return state
        evidence = _validate(state, keys, action)
        db.execute(
            "INSERT INTO review_events(item_id,action_json) VALUES(?,?)",
            (evidence, action.model_dump_json()),
        )
        return _state(db, False)[0]
