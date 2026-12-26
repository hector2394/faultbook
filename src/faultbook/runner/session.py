import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from faultbook.ingest import policy, storage
from faultbook.ingest.jsonl.mapping import ADAPTER, confirm_mapping
from faultbook.ingest.jsonl.reader import MAX_ROW_BYTES, file_reader
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Json, canonical
from faultbook.regressions.collection import compatible, reviewed_examples
from faultbook.runner.process import RunError, attempt


@dataclass(frozen=True)
class Request:
    key: str
    item: int
    group: int
    revision: int
    source: str
    identity: str
    value: str

    def fields(self) -> dict[str, Json]:
        return {"input_id": json.loads(self.identity), "input": json.loads(self.value)}


def _request(db: sqlite3.Connection, key: str) -> Request:
    rows = db.execute(
        """
        SELECT k.key,i.id,i.group_id,i.revision,i.source,a.value,v.value
        FROM reviewed_items i JOIN ui_item_keys k ON k.item_id=i.id
        JOIN active_inputs a ON a.item_id=i.id AND a.field='["input_id"]'
        JOIN active_inputs v ON v.item_id=i.id AND v.field='["input"]'
        LEFT JOIN current_input_reviews r ON r.group_id=i.group_id
        WHERE k.key=? AND i.split='development' AND NOT i.retired
          AND NOT i.provisional AND NOT i.needs_confirmation AND NOT i.conflicting
          AND v.value!='null' AND length(CAST(a.value AS BLOB))<=4096
          AND length(CAST(v.value AS BLOB))<=?
          AND (r.selected IS NULL OR v.value=(SELECT value FROM facts WHERE id=r.selected))
        LIMIT 2
        """,
        (key, MAX_ROW_BYTES),
    ).fetchall()
    if len(rows) != 1:
        raise RunError("Choose available development items with one input and stable ID each.")
    return Request(*rows[0])


def _pair_keys(db: sqlite3.Connection, pair: str) -> list[str]:
    row = db.execute("SELECT failure,contrast FROM regression_pairs WHERE id=?", (pair,)).fetchone()
    if row:
        examples = reviewed_examples(db)
        first, second = examples.get(row[0]), examples.get(row[1])
        if first and second and compatible(first, second):
            return [first.example.key, second.example.key]
    raise RunError("Choose an available regression pair with current reviews.")


def _batch(source: str) -> Batch:
    mapping = confirm_mapping(
        {"input": None},
        {
            "input": "/input",
            "input_id": "/input_id",
            "execution_id": "/execution_id",
            "response": "/response",
            "response_confirmed": True,
            "error": "/error",
            "missing": "/missing",
            "evidence": "/evidence",
        },
    )
    return Batch(source, ADAPTER, mapping.to_dict(), selection={"method": "challenge"})


def _check(db: sqlite3.Connection, pair: str | None, requests: list[Request]) -> None:
    if pair and _pair_keys(db, pair) != [r.key for r in requests]:
        raise RunError("The selected pair changed.")
    if any(_request(db, r.key) != r for r in requests):
        raise RunError("The selected evidence changed.")


def run_selected(
    project: Project,
    keys: list[str],
    pair: str | None,
    command: list[str],
    confirm: Callable[[int], bool],
) -> str:
    database = project.ui_database
    with database.read_connection() as db:
        if pair:
            keys = _pair_keys(db, pair)
        requests = [_request(db, key) for key in keys]
    if len({r.source for r in requests}) != 1 or len({r.identity for r in requests}) != len(keys):
        raise RunError("Choose distinct input IDs from one source.")
    if not confirm(len(requests)):
        raise RunError("Run cancelled.")

    batch = _batch(requests[0].source)
    with TemporaryDirectory(dir=project.directory) as staging:
        path = Path(staging) / f"run-{uuid4().hex[:12]}.jsonl"
        with path.open("xb") as stream:
            for index, request in enumerate(requests):
                with database.transaction() as db:
                    _check(db, pair, requests if index == 0 or pair else [request])
                    policy.expose(
                        db,
                        request.group,
                        request.item,
                        request.revision,
                        context_incomplete=True,
                        purpose="local command",
                    )
                row = request.fields()
                result = attempt(command, (canonical(row) + "\n").encode())
                row.update(result)
                row["execution_id"] = uuid4().hex
                line = (canonical(row) + "\n").encode()
                if len(line) > MAX_ROW_BYTES:
                    raise RunError("A combined input and result exceeds the JSONL limit.")
                stream.write(line)
        with storage.open_import(path) as source, database.transaction() as db:
            _check(db, pair, requests)
            storage.import_batch(
                db, project.directory / "raw", source, path.name, batch, file_reader(batch)
            )
        return path.name
