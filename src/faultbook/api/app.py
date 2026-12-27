import hmac
import sqlite3
from asyncio import Lock, wrap_future
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, BackgroundTasks, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from faultbook.api.evidence_history import historical_evidence, history
from faultbook.api.evidence_models import (
    EvidenceDecision,
    EvidenceHistory,
    EvidenceReview,
    HistoricalEvidence,
)
from faultbook.api.evidence_review import EvidenceReviewStale, LocalEvidenceReview
from faultbook.api.frontend import mount_frontend, secure_headers
from faultbook.api.images import image_routes
from faultbook.api.items import list_items, read_item
from faultbook.api.jobs import JobBusy, Jobs, JobStateUnavailable, UnknownJob
from faultbook.api.models import (
    DevelopmentItem,
    Items,
    ItemSearch,
    MapImport,
    ProblemResponse,
    Receipt,
    ReuseMapping,
    StartImport,
)
from faultbook.api.staging import stage_jobs
from faultbook.api.upload import receive_file
from faultbook.comparison.batches import batches
from faultbook.comparison.models import Compare, Comparison, Difference, InspectPair, SavedBatch
from faultbook.comparison.session import compare, inspect
from faultbook.ingest.database import ProjectChanged
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.item_search import ItemPage, search_items
from faultbook.ingest.jsonl.pointers import Problem
from faultbook.ingest.project import Project
from faultbook.ingest.ui_evidence import EvidenceUnavailable
from faultbook.ingest.ui_jobs import SamplingSelectionConflict, StaleJob
from faultbook.ingest.ui_mappings import SavedMappingStale
from faultbook.judges.blind.models import BlindCommand, BlindTests, LabelInput, OpenInput
from faultbook.judges.blind.predictions import recover_costs
from faultbook.judges.blind.report import PlanningLimits, SamplePlan, plan_sample
from faultbook.judges.blind.session import blind_tests, labeling
from faultbook.judges.external.models import ExternalVerdicts, ListVerdicts, RevealVerdicts
from faultbook.judges.external.session import external_verdicts
from faultbook.judges.jobs import interrupt_pending
from faultbook.judges.models import JudgeCommand, JudgeState
from faultbook.judges.paid.budget import Budget
from faultbook.judges.paid.judge import PaidJudge
from faultbook.judges.paid.models import BudgetCommand, BudgetState
from faultbook.judges.paid.openai import OpenAI
from faultbook.judges.paid.provider import Provider
from faultbook.judges.session import judge
from faultbook.regressions.models import RegressionCommand, RegressionState
from faultbook.regressions.session import regressions
from faultbook.review.models import Command, ReviewState
from faultbook.review.session import ReviewError, review

_MAX_SETTINGS_BYTES = 64 * 1024
_API_ERRORS: dict[int | str, dict[str, type[ProblemResponse]]] = {
    code: {"model": ProblemResponse} for code in (401, 403, 404, 409, 413, 415, 422, 503)
}


def create_app(
    project: Project,
    *,
    origin: str,
    access_token: str,
    frontend: Path | None = None,
    openai: OpenAI | None = None,
    providers: tuple[Provider, ...] | None = None,
) -> FastAPI:
    if not access_token:
        raise ValueError("A local access capability is required")
    expected_host = urlsplit(origin).netloc
    expected_access = access_token.encode("utf-8")
    scope = project.ui_scope()
    budget = Budget(project.directory.parent / "budget.sqlite3", scope)
    if providers is None and openai is None:
        openai = OpenAI("")
    paid = PaidJudge(openai, budget, *(providers or ()))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        with stage_jobs(project) as jobs, labeling(project.ui_database) as label:
            interrupt_pending(project.ui_database)
            paid.release_unsent()
            with project.ui_database.transaction() as db:
                if db.execute("SELECT 1 FROM blind_tests WHERE status='interrupted'").fetchone():
                    recover_costs(db, paid)
            app.state.jobs = jobs
            app.state.label = label
            yield

    app = FastAPI(title="Faultbook local ingest", docs_url=None, redoc_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.headers.getlist("host") != [expected_host]:
            return _error(403, "invalid_host")
        if request.url.path.startswith("/api/"):
            if not _is_local(request, origin):
                return _error(403, "same_origin_required")
            received = request.headers.get("x-faultbook-access", "").encode("utf-8")
            if not hmac.compare_digest(received, expected_access):
                return _error(401, "access_required")
            if request.headers.get("x-faultbook-project") != scope:
                return _error(409, "project_changed")
        # The route's wrapped receive channel can miss a disconnect while queued.
        request.state.is_disconnected = request.is_disconnected
        try:
            return secure_headers(await call_next(request))
        finally:
            del request.state.is_disconnected

    app.add_exception_handler(ProjectChanged, _project_changed)
    app.add_exception_handler(sqlite3.OperationalError, _database_error)
    app.add_exception_handler(JobBusy, _job_busy)
    app.add_exception_handler(JobStateUnavailable, _job_state_unavailable)
    app.add_exception_handler(StaleJob, _job_busy)
    app.add_exception_handler(SavedMappingStale, _saved_mapping_stale)
    app.add_exception_handler(SamplingSelectionConflict, _sampling_selection_conflict)
    app.add_exception_handler(UnknownJob, _unknown_job)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.include_router(_routes(project, scope, paid))
    if frontend is not None:
        mount_frontend(app, frontend, scope, mode="local")
    return app


def _is_local(request: Request, origin: str) -> bool:
    received = request.headers.getlist("origin")
    return (
        request.headers.get("x-faultbook-local") == "1"
        and received in ([], [origin])
        and request.headers.get("sec-fetch-site", "none") in ("none", "same-origin")
    )


@asynccontextmanager
async def _inspection(request: Request, queue: Lock) -> AsyncGenerator[None]:
    async with queue:
        # A tab can leave while waiting for a large project to finish loading.
        if await request.state.is_disconnected():
            raise HTTPException(409, "Inspection canceled")
        yield


def _routes(project: Project, scope: str, paid: PaidJudge) -> APIRouter:
    router = APIRouter(
        prefix="/api", responses={key: dict(value) for key, value in _API_ERRORS.items()}
    )

    router.include_router(image_routes(project.ui_database))
    evidence = LocalEvidenceReview(project.ui_database)
    verified_observations: set[bytes] = set()
    verified_test_observations: set[bytes] = set()
    # Concurrent tabs can reuse verified observations after the first scan finishes.
    inspecting = Lock()
    listing = Lock()

    @router.post("/judges", max_body_size=_MAX_SETTINGS_BYTES)
    async def update_judge(
        action: JudgeCommand, tasks: BackgroundTasks, request: Request
    ) -> JudgeState:
        try:
            async with (
                _inspection(request, inspecting) if action.kind == "inspect" else nullcontext()
            ):
                return await run_in_threadpool(
                    judge, project.ui_database, action, tasks, paid, verified_observations
                )
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/blind-tests/plan", max_body_size=_MAX_SETTINGS_BYTES)
    def sample_size(limits: PlanningLimits) -> SamplePlan:
        return plan_sample(limits)

    @router.post("/blind-tests", max_body_size=_MAX_SETTINGS_BYTES)
    async def update_blind_test(
        action: BlindCommand, tasks: BackgroundTasks, request: Request
    ) -> BlindTests:
        try:
            if isinstance(action, OpenInput | LabelInput):
                result: BlindTests = await wrap_future(request.app.state.label(action))
                return result
            async with _inspection(request, listing) if action.kind == "list" else nullcontext():
                return await run_in_threadpool(
                    blind_tests,
                    project.ui_database,
                    action,
                    tasks,
                    paid,
                    verified_test_observations,
                )
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/budget", max_body_size=_MAX_SETTINGS_BYTES)
    def update_budget(action: BudgetCommand) -> BudgetState:
        try:
            return paid.update_budget(action)
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/review", max_body_size=_MAX_SETTINGS_BYTES)
    def update_review(action: Command) -> ReviewState:
        try:
            return review(project.ui_database, action)
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None
        except DetailUnavailable:
            raise HTTPException(413, "item_evidence_unavailable") from None

    @router.post("/external-verdicts", max_body_size=_MAX_SETTINGS_BYTES)
    def imported_verdicts(action: ListVerdicts | RevealVerdicts) -> ExternalVerdicts:
        try:
            with project.ui_database.transaction() as db:
                return external_verdicts(db, action)
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/regressions", max_body_size=_MAX_SETTINGS_BYTES)
    def regression_cases(action: RegressionCommand) -> RegressionState:
        try:
            with project.ui_database.transaction() as db:
                return regressions(db, action)
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/batches")
    def available_batches() -> list[SavedBatch]:
        with project.ui_database.read_connection() as db:
            return [batch.summary for batch in batches(db).values()]

    @router.post("/compare", max_body_size=_MAX_SETTINGS_BYTES)
    def compare_runs(spec: Compare) -> Comparison:
        try:
            with project.ui_database.transaction() as db:
                return compare(db, spec)
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/compare/evidence", max_body_size=_MAX_SETTINGS_BYTES)
    def inspect_runs(spec: InspectPair) -> Difference:
        try:
            with project.ui_database.transaction() as db:
                return inspect(db, spec)
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/items")
    def items() -> Items:
        return list_items(project)

    @router.post("/items/search", max_body_size=_MAX_SETTINGS_BYTES)
    def search(spec: ItemSearch) -> ItemPage:
        return search_items(project.ui_database, spec.search, spec.filter, spec.page)

    @router.get("/items/{key}")
    def item(key: str) -> DevelopmentItem:
        try:
            detail = read_item(project, scope, key)
        except DetailUnavailable:
            raise HTTPException(413, "item_evidence_unavailable") from None
        if detail is None:
            raise HTTPException(404, "item_unavailable")
        return detail

    @router.get("/items/{key}/history")
    def item_history(key: str) -> EvidenceHistory:
        try:
            return history(project.ui_database, key)
        except EvidenceUnavailable:
            raise HTTPException(404, "item_unavailable") from None

    @router.get("/items/{key}/history/{entry}")
    def item_history_entry(key: str, entry: str) -> HistoricalEvidence:
        try:
            return historical_evidence(project.ui_database, key, entry)
        except EvidenceUnavailable:
            raise HTTPException(404, "item_unavailable") from None

    @router.get("/items/{key}/review")
    def item_review(key: str) -> EvidenceReview:
        try:
            return evidence.read(key)
        except EvidenceUnavailable:
            raise HTTPException(404, "item_unavailable") from None
        except DetailUnavailable:
            raise HTTPException(413, "item_evidence_unavailable") from None

    @router.post("/items/{key}/review", status_code=204, max_body_size=_MAX_SETTINGS_BYTES)
    def save_evidence_review(key: str, spec: EvidenceDecision) -> Response:
        try:
            evidence.apply(key, spec)
        except EvidenceUnavailable:
            raise HTTPException(404, "item_unavailable") from None
        except EvidenceReviewStale:
            raise HTTPException(409, "evidence_review_stale") from None
        except DetailUnavailable:
            raise HTTPException(413, "item_evidence_unavailable") from None
        return Response(status_code=204)

    @router.post("/imports", status_code=201, max_body_size=_MAX_SETTINGS_BYTES)
    def start(spec: StartImport, request: Request) -> Receipt:
        try:
            return _jobs(request).start(spec)
        except (Problem, RecursionError):
            raise HTTPException(422, "invalid_mapping") from None

    @router.post("/imports/{key}/mapping", max_body_size=_MAX_SETTINGS_BYTES)
    def map_file(key: str, spec: MapImport | ReuseMapping, request: Request) -> Receipt:
        if isinstance(spec, ReuseMapping):
            return _jobs(request).reuse_mapping(key, spec)
        try:
            return _jobs(request).apply_mapping(key, spec)
        except (Problem, RecursionError):
            raise HTTPException(422, "invalid_mapping") from None

    @router.get("/imports/{key}")
    def status(key: str, request: Request) -> Receipt:
        return _jobs(request).status(key)

    @router.put(
        "/imports/{key}/file",
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
                },
            }
        },
    )
    async def upload(key: str, request: Request) -> Receipt:
        return await receive_file(request, _jobs(request), key)

    @router.post("/imports/{key}/confirm")
    def confirm(key: str, request: Request) -> Receipt:
        return _jobs(request).confirm(key)

    @router.delete("/imports/{key}", status_code=204)
    def cancel(key: str, request: Request) -> Response:
        _jobs(request).cancel(key)
        return Response(status_code=204)

    return router


def _jobs(request: Request) -> Jobs:
    jobs: Jobs = request.app.state.jobs
    return jobs


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": code})


async def _project_changed(_: Request, error: Exception) -> Response:
    return _error(409, "project_changed")


async def _database_error(_: Request, error: Exception) -> Response:
    if (
        isinstance(error, sqlite3.OperationalError)
        # The low byte is the primary code, whatever made the database busy.
        and getattr(error, "sqlite_errorcode", 0) & 0xFF == sqlite3.SQLITE_BUSY
    ):
        return _error(503, "project_busy")
    raise error


async def _job_busy(_: Request, error: Exception) -> Response:
    return _error(409, "import_not_available")


async def _sampling_selection_conflict(_: Request, error: Exception) -> Response:
    return _error(409, "sampling_selection_conflict")


async def _saved_mapping_stale(_: Request, error: Exception) -> Response:
    return _error(409, "saved_mapping_stale")


async def _job_state_unavailable(_: Request, error: Exception) -> Response:
    return _error(503, "import_state_unavailable")


async def _unknown_job(_: Request, error: Exception) -> Response:
    return _error(404, "import_unavailable")


async def _invalid_request(_: Request, error: Exception) -> Response:
    return _error(422, "invalid_request")
