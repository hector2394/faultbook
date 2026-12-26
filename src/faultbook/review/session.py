import sqlite3
from collections.abc import Iterator, KeysView
from typing import Annotated

from pydantic import Field, TypeAdapter

from faultbook.api.trace import resolved_trace, trace_of
from faultbook.ingest.database import UiDatabase
from faultbook.ingest.project import read_development_item
from faultbook.review.exposure import blind_snapshots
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

_CHANGE: TypeAdapter[Change] = TypeAdapter(Annotated[Change, Field(discriminator="kind")])
_LABEL = TypeAdapter(Label)


class ReviewError(ValueError):
    pass


def _define(modes: list[Mode], key: int, action: Define) -> None:
    previous = next((m for m in reversed(modes) if m.id == action.mode), None)
    revision = 1
    if previous:
        changed = previous.model_dump(
            exclude={"id", "revision", "name", "reason"}
        ) != action.fields.model_dump(exclude={"name"})
        revision = previous.revision + int(changed)
    modes.append(
        Mode(
            id=action.mode or key,
            revision=revision,
            reason=action.reason.strip(),
            **action.fields.model_dump(),
        )
    )


def read_modes(db: sqlite3.Connection) -> dict[int, Mode]:
    """Return the current failure modes without reading any label."""
    modes: list[Mode] = []
    for key, raw in db.execute(
        """SELECT id,action_json FROM review_events
           WHERE item_id IS NULL AND json_extract(action_json,'$.kind')='define' ORDER BY id"""
    ):
        _define(modes, key, Define.model_validate_json(raw))
    return {mode.id: mode for mode in modes}


def read_changes(db: sqlite3.Connection) -> Iterator[tuple[int, str, Change]]:
    parse = _CHANGE.validator.validate_json
    for key, reviewer, raw in db.execute(
        "SELECT id,reviewer,action_json FROM review_events ORDER BY id"
    ):
        yield key, reviewer, parse(raw)


def _review(db: sqlite3.Connection, command: Change | None) -> ReviewState:
    if command is not None:
        version = db.execute("SELECT coalesce(max(id),0) FROM review_events").fetchone()[0]
        if command.version != version:
            raise ReviewError("Review changed in another tab. Reload before saving.")
    rows = db.execute("""
        SELECT k.key,q.item_id,q.revision,q.selection,g.policy_id
        FROM review_queue q JOIN ui_item_keys k ON q.item_id=k.item_id
        JOIN items i ON i.id=q.item_id JOIN input_groups g ON g.id=i.group_id
        WHERE g.split='development' AND NOT g.retired ORDER BY q.position
    """).fetchall()
    evidence = {key: item for key, item, _, _, _ in rows}
    order = {key: route for key, _, _, route, _ in rows}
    state = ReviewState(
        version=0,
        items=[ReviewItem(id=key, revision=revision) for key, _, revision, _, _ in rows],
        modes=[],
        history=[],
        groups={},
        last_group=None,
    )
    labels: dict[int, Label] = {}
    groups: dict[int, Group] = {}
    validate_label = _LABEL.validator.validate_python

    def apply(key: int, reviewer: str, action: Change) -> None:
        state.version = key
        if isinstance(action, Define):
            _define(state.modes, key, action)
        elif isinstance(action, Decide) and action.execution in evidence:
            labels[key] = validate_label(
                {
                    "kind": action.kind,
                    "version": action.version,
                    "execution": action.execution,
                    "revision": action.revision,
                    "mode": action.mode,
                    "rubric": action.rubric,
                    "value": action.value,
                    "note": action.note,
                    "call": action.call,
                    "reason": action.reason.strip(),
                    "id": key,
                    "reviewer": reviewer,
                    "selection": order[action.execution],
                    "reversed": False,
                }
            )
            state.history.append(labels[key])
        elif isinstance(action, Group):
            groups[key] = action
        elif isinstance(action, Undo):
            if action.target in labels:
                labels[action.target].reversed = True
            else:
                groups.pop(action.target, None)

    for key, reviewer, change in read_changes(db):
        apply(key, reviewer, change)

    if command is not None:
        if isinstance(command, Undo):
            state.last_group = next(
                (key for key in reversed(groups) if all(n in labels for n in groups[key].notes)),
                None,
            )
        item = _validate(db, state, evidence, command, labels)
        key, reviewer = db.execute(
            "INSERT INTO review_events(item_id,action_json) VALUES(?,?) RETURNING id,reviewer",
            (item, command.model_dump_json()),
        ).fetchone()
        apply(key, reviewer, command)

    # Defer membership changes until all undone groups have been removed.
    state.last_group = None
    for key, group in groups.items():
        _apply_group(state, group, key, labels.keys())
    if state.history and db.execute("PRAGMA user_version").fetchone()[0] >= 22:
        snapshots = blind_snapshots(db)
        if not snapshots:
            return state
        by_key = {key: snapshots.get(group) for key, _, _, _, group in rows}
        for label in state.history:
            first = by_key[label.execution]
            if first is not None and label.id > first.version:
                label.informed = True
    return state


def _apply_group(state: ReviewState, action: Group, key: int, visible: KeysView[int]) -> None:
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
    if all(note in visible for note in action.notes):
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


def _check_evidence(db: sqlite3.Connection, number: int, action: Decide) -> None:
    if action.value in ("Defer", "Unreviewed"):
        return
    item = read_development_item(db, number, bounded=True)
    if item is None:
        raise ReviewError("Trace unavailable or evidence changed.")
    if action.call is None:
        _, _, conflicting = resolved_trace(item)
        trace = None
    else:
        trace, conflicting = trace_of(item)
    if item.conflicting or conflicting is not False:
        raise ReviewError("Resolve evidence conflicts before recording a verdict.")
    if action.call is not None and (
        not trace
        or not any(span.operation == "tool" and span.id == action.call for span in trace.spans)
    ):
        raise ReviewError("This call is unavailable.")


def _validate(
    db: sqlite3.Connection,
    state: ReviewState,
    keys: dict[str, int],
    action: Change,
    labels: dict[int, Label],
) -> int | None:
    modes = {mode.id: mode for mode in state.modes}
    revisions = {item.id: item.revision for item in state.items}
    if isinstance(action, Define):
        if action.mode and action.mode not in modes:
            raise ReviewError("Unknown mode.")
        if action.mode > 0 and not action.reason.strip():
            raise ReviewError("Record a short reason for changing the mode.")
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
        revising = any(
            not label.reversed
            and label.execution == action.execution
            and label.mode == action.mode
            and label.revision == action.revision
            and (not action.mode or label.rubric == action.rubric)
            for label in state.history
        )
        if revising and not action.reason.strip():
            raise ReviewError("Record a short reason when revising a label.")
        evidence = keys[action.execution]
        _check_label(action, modes)
        _check_evidence(db, evidence, action)
        return evidence
    if isinstance(action, Undo) and state.last_group == action.target:
        return None
    targets = [action.target] if isinstance(action, Undo) else action.notes
    # A newer label can supersede a requested one only within the same mode.
    needed = {labels[key].mode for key in targets if key in labels}
    active = {
        (label.execution, label.mode): label
        for label in state.history
        if label.mode in needed
        and not label.reversed
        and revisions[label.execution] == label.revision
        and (not label.mode or modes[label.mode].revision == label.rubric)
    }
    if isinstance(action, Undo):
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
        return open_queue(db) if isinstance(action, Open) else _review(db, action)


def open_queue(db: sqlite3.Connection) -> ReviewState:
    enqueue(db)
    return read_queue(db)


def read_queue(db: sqlite3.Connection) -> ReviewState:
    return _review(db, None)
