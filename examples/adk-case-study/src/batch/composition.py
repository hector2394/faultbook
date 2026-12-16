import asyncio
import logging
import os
import re
from collections.abc import AsyncGenerator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime
from functools import cache, partial
from pathlib import Path

from google.adk.agents import RunConfig
from google.adk.models import BaseLlm, Gemini
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService, Session
from google.adk.telemetry import ContentCapturingMode, TelemetryConfig
from google.adk.version import __version__ as adk_version
from google.genai import Client, types

from agent.builder import AGENT_NAME, build_agent
from agent.tools import AnalystTools
from batch.manifest import RunManifest
from batch.runner import QuestionRunner, serialize_session
from batch.workflow import TELEMETRY_SCHEMA, BatchRequest, execute_batch, utc_now
from config import Settings
from dataset.warehouse import Warehouse, open_read_only
from tracing.export import ActiveBatch, TelemetryFiles, install_providers, open_telemetry
from workspace import ensure_directory

MAX_LLM_CALLS = 12
_REQUEST_TIMEOUT_MS = 60_000
_RETRY_ATTEMPTS = 4
_PINNED_MODEL = re.compile(r"-(?:\d{3}|\d{8})$")
_logger = logging.getLogger(__name__)


def build_gemini(settings: Settings) -> Gemini:
    if settings.google_cloud_project is None:
        raise SystemExit(
            "GOOGLE_CLOUD_PROJECT is not set. Copy .env.example to .env and fill it in."
        )
    if not _PINNED_MODEL.search(settings.model):
        _logger.warning(
            "Using unpinned model alias %s; pin a dated or numeric revision.",
            settings.model,
        )
    http_options = types.HttpOptions(
        timeout=_REQUEST_TIMEOUT_MS,
        retry_options=types.HttpRetryOptions(attempts=_RETRY_ATTEMPTS),
    )
    client = Client(
        enterprise=True,
        project=settings.google_cloud_project,
        location=settings.google_cloud_location,
        http_options=http_options,
    )
    return Gemini(model=settings.model, client=client)


def _reserve_run_dir(request: BatchRequest, started_at: datetime) -> Path:
    runs_dir = ensure_directory(request.runs_dir, create=True, private=True)
    base = f"{started_at:%Y%m%dT%H%M%SZ}-run"
    directory = runs_dir / base
    number = 1
    while True:
        try:
            directory.mkdir(mode=0o700)
            return directory
        except FileExistsError:
            number += 1
            directory = runs_dir / f"{base}-{number}"


@cache
def _configure_telemetry() -> ActiveBatch:
    # ADK caches the process providers, so install the run-aware pair once.
    os.environ["ADK_TELEMETRY_SCHEMA_VERSION_OPT_IN"] = TELEMETRY_SCHEMA
    return install_providers()


def _build_question_runner(
    model: BaseLlm,
    instruction: str,
    warehouse: Warehouse,
    telemetry: TelemetryFiles,
    run_dir: Path,
    sessions: InMemorySessionService,
    serialize: Callable[[Session], str],
) -> QuestionRunner:
    agent = build_agent(model, instruction, AnalystTools(warehouse).as_list())

    config = RunConfig(
        max_llm_calls=MAX_LLM_CALLS,
        telemetry=TelemetryConfig(capture_message_content=ContentCapturingMode.SPAN_AND_EVENT),
    )
    return QuestionRunner(
        Runner(app_name=AGENT_NAME, agent=agent, session_service=sessions),
        sessions,
        config,
        telemetry.tracer(),
        run_dir.name,
        run_dir / "sessions",
        serialize,
    )


@asynccontextmanager
async def _open_runner(
    model: BaseLlm,
    request: BatchRequest,
    started_at: datetime,
    version: str,
    origin: str,
    *,
    sessions: InMemorySessionService,
    serialize: Callable[[Session], str],
) -> AsyncGenerator[tuple[Path, QuestionRunner]]:
    active = _configure_telemetry()
    async with AsyncExitStack() as stack:
        connection = await asyncio.to_thread(open_read_only, request.db_path)
        stack.push_async_callback(asyncio.to_thread, connection.close)
        run_dir = await asyncio.to_thread(_reserve_run_dir, request, started_at)
        attributes = _attributes(model, version, run_dir, origin)
        telemetry = await asyncio.to_thread(open_telemetry, run_dir, attributes)
        telemetry.install(active)
        stack.push_async_callback(telemetry.shutdown)
        runner = _build_question_runner(
            model,
            request.instruction,
            Warehouse(connection, request.db_path),
            telemetry,
            run_dir,
            sessions,
            serialize,
        )
        yield run_dir, runner


def _attributes(model: BaseLlm, version: str, run_dir: Path, origin: str) -> dict[str, str]:
    return {
        "service.name": AGENT_NAME,
        "service.version": version,
        "case_study.run_id": run_dir.name,
        "case_study.model": model.model,
        "case_study.prompt_version": version,
        "case_study.input_origin": origin,
        "case_study.adk_version": adk_version,
    }


async def run_batch(
    model: BaseLlm,
    request: BatchRequest,
    *,
    clock: Callable[[], datetime] = utc_now,
    sessions: InMemorySessionService | None = None,
    serialize: Callable[[Session], str] = serialize_session,
) -> RunManifest:
    service = InMemorySessionService() if sessions is None else sessions
    open_runner = partial(_open_runner, model, request, sessions=service, serialize=serialize)
    return await execute_batch(model.model, request, clock, open_runner)
