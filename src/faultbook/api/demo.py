import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from faultbook.api.demo_report import build_demo_report
from faultbook.api.frontend import mount_frontend, secure_headers
from faultbook.api.models import DevelopmentItem, ItemKey, Items, Outcome
from faultbook.judges.blind.models import BlindTest

DEMO_PROJECT = "0" * 32
DEMO_ITEM = "1" * 32


class Sample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    input: str
    result: str
    run: str


def write_snapshot(sample_file: Path, target: Path) -> None:
    sample = Sample.model_validate_json(sample_file.read_bytes())
    item = DevelopmentItem(
        id=DEMO_ITEM,
        source="Synthetic lantern sample",
        execution_id=sample.run,
        execution_id_kind="string",
        input=sample.input,
        input_kind="string",
        reference=None,
        reference_kind=None,
        outcome=Outcome(state="response", text=sample.result, kind="string"),
        conflicting=False,
        unresolved=False,
        trace=None,
        trace_unavailable=False,
    )
    with closing(sqlite3.connect(target)) as db, db:
        db.execute("CREATE TABLE items (id TEXT PRIMARY KEY, approved TEXT NOT NULL)")
        db.execute("INSERT INTO items VALUES (?, ?)", (item.id, item.model_dump_json()))
        db.execute("CREATE TABLE reports (approved TEXT NOT NULL)")
        db.execute("INSERT INTO reports VALUES (?)", (build_demo_report().model_dump_json(),))


def _read_snapshot(snapshot: Path) -> tuple[DevelopmentItem, BlindTest]:
    uri = snapshot.absolute().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        row = db.execute("SELECT approved FROM items WHERE id = ?", (DEMO_ITEM,)).fetchone()
        (report,) = db.execute("SELECT approved FROM reports").fetchone()
    payload: object = row[0] if row is not None else None
    if not isinstance(payload, str):
        raise ValueError("Missing approved synthetic evidence")
    item = DevelopmentItem.model_validate_json(payload)
    if item.id != DEMO_ITEM:
        raise ValueError("Invalid approved synthetic evidence")
    return item, BlindTest.model_validate_json(report)


def create_demo_app(snapshot: Path, *, origin: str, frontend: Path) -> FastAPI:
    approved, judge_report = _read_snapshot(snapshot)
    host = urlsplit(origin).netloc
    app = FastAPI(title="Faultbook read-only demo", openapi_url=None, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def restrict(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.headers.getlist("host") != [host]:
            return secure_headers(JSONResponse({"detail": "invalid_host"}, status_code=403))
        if request.method not in {"GET", "HEAD"}:
            return secure_headers(JSONResponse({"detail": "read_only"}, status_code=403))
        return secure_headers(await call_next(request))

    @app.get("/api/items")
    def items() -> Items:
        return Items(items=[ItemKey(id=approved.id)])

    @app.get("/api/items/{key}")
    def item(key: str) -> DevelopmentItem:
        if key != approved.id:
            raise HTTPException(404, "item_unavailable")
        return approved

    @app.get("/api/report")
    def report() -> BlindTest:
        return judge_report

    mount_frontend(app, frontend, DEMO_PROJECT, mode="read-only")
    return app
