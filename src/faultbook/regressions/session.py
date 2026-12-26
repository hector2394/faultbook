import sqlite3
from uuid import uuid4

from faultbook.comparison.batches import Batch, Run, batches, runs
from faultbook.ingest.records import fingerprint
from faultbook.regressions.collection import Anchor, collection, compatible, reviewed_examples
from faultbook.regressions.models import (
    CreatePair,
    Decision,
    ExportPair,
    PairExport,
    PairPreview,
    PreviewPair,
    RecordCheck,
    RegressionCommand,
    RegressionPair,
    RegressionState,
    RevisePair,
    Target,
)
from faultbook.review.queue import enqueue
from faultbook.review.session import ReviewError


def _create(db: sqlite3.Connection, action: CreatePair, anchors: dict[int, Anchor]) -> None:
    a, b = anchors.get(action.failure), anchors.get(action.contrast)
    if not a or not b or not compatible(a, b):
        raise ReviewError(
            "Choose a current failure and a different passing input from the same source."
        )
    key = uuid4().hex
    added = db.execute(
        """INSERT INTO regression_pairs VALUES (?,?,?)
           ON CONFLICT(failure,contrast) DO NOTHING""",
        (key, action.failure, action.contrast),
    )
    if not added.rowcount:
        raise ReviewError("This pair already exists. Revise its rule instead.")
    db.execute(
        "INSERT INTO regression_rules(pair,revision,rule) VALUES (?,1,?)",
        (key, action.rule.model_dump_json()),
    )


def _revision(db: sqlite3.Connection, item: int) -> int:
    return db.execute("SELECT revision FROM review_queue WHERE item_id=?", (item,)).fetchone()[0]


def _preview(
    db: sqlite3.Connection, pair: RegressionPair, batch: Batch, action: PreviewPair | RecordCheck
) -> PairPreview:
    inputs = (pair.failure.input_id, pair.contrast.input_id)
    attempts = runs(db, batch, {}, inputs=inputs)
    candidates = [run for run in attempts.values() if run.created == batch.number]
    for run in candidates:
        run.expose(db)
    previous = db.execute(
        "SELECT max(id) FROM regression_checks WHERE pair=? AND batch=?", (pair.id, batch.number)
    ).fetchone()[0]
    token = fingerprint(
        [
            pair.id,
            pair.revision,
            action.batch,
            previous,
            [[r.item, _revision(db, r.item), r.attempt.state] for r in candidates],
        ]
    )
    first = [r for r in candidates if r.input_id == pair.failure.input_id]
    second = [r for r in candidates if r.input_id == pair.contrast.input_id]
    if isinstance(action, RecordCheck):
        if action.token != token:
            raise ReviewError("The evidence or check changed. Open the batch again.")
        a = _selected(first, action.failure, action.repair)
        b = _selected(second, action.contrast, action.preserve)
        db.execute(
            """INSERT INTO regression_checks(pair,revision,batch,failure,contrast,
               failure_revision,contrast_revision,repair,preserve) VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                pair.id,
                pair.revision,
                batch.number,
                a.item,
                b.item,
                _revision(db, a.item),
                _revision(db, b.item),
                action.repair,
                action.preserve,
            ),
        )
    return PairPreview(
        pair=pair.id,
        revision=pair.revision,
        batch=action.batch,
        token=token,
        failure=[r.attempt for r in first],
        contrast=[r.attempt for r in second],
    )


def _selected(candidates: list[Run], key: str, decision: Decision) -> Run:
    run = next((r for r in candidates if r.attempt.key == key), None)
    if not run:
        raise ReviewError("Choose a new execution for each original input.")
    if run.attempt.state in ("missing", "unresolved") and decision != "Defer":
        raise ReviewError("Defer the missing or unresolved attempt.")
    if run.attempt.state != "response" and decision == "Pass":
        raise ReviewError("A failed execution cannot pass.")
    return run


def regressions(db: sqlite3.Connection, action: RegressionCommand) -> RegressionState:
    enqueue(db)
    available = batches(db)
    anchors = reviewed_examples(db)
    if isinstance(action, CreatePair):
        _create(db, action, anchors)
    state = collection(db, anchors, available)
    if not isinstance(action, Target):
        return state
    pair = next((p for p in state.pairs if p.id == action.pair), None)
    if not pair or pair.revision != action.revision:
        raise ReviewError("The rule or reviewed examples changed. Reload the collection.")
    if isinstance(action, RevisePair):
        if pair.rule == action.rule:
            raise ReviewError("Change the rule or expectations before saving another revision.")
        db.execute(
            "INSERT INTO regression_rules(pair,revision,rule,reason) VALUES (?,?,?,?)",
            (pair.id, pair.revision + 1, action.rule.model_dump_json(), action.reason),
        )
        return collection(db, anchors, available)
    if isinstance(action, ExportPair):
        state.export = PairExport(
            id=pair.id,
            revision=pair.revision,
            selection="challenge",
            rule=pair.rule.rule,
            repair=pair.rule.repair,
            preserve=pair.rule.preserve,
        )
        return state
    if action.batch not in pair.batches:
        raise ReviewError("Choose a later development batch from this source.")
    preview = _preview(db, pair, available[action.batch], action)
    if isinstance(action, RecordCheck):
        return collection(db, anchors, available)
    state.preview = preview
    return state
