import asyncio
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Literal

from google.adk.agents import RunConfig
from google.adk.models import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.telemetry import ContentCapturingMode, TelemetryConfig
from google.adk.version import __version__ as adk_version

from agent.builder import AGENT_NAME, build_agent, prompt_version
from agent.tools import AnalystTools
from batch.manifest import RunManifest
from batch.questions import QuestionFileError, load_questions
from batch.runner import QuestionRunner
from dataset.source import (
    ATTRIBUTION,
    OWID_COMMIT,
)
from dataset.warehouse import Warehouse, open_read_only
from tracing.export import ActiveBatch, TelemetryFiles, install_providers, open_telemetry
from workspace import ensure_directory

TELEMETRY_SCHEMA = "otel_semconv_1_44"
MAX_LLM_CALLS = 12


@dataclass(frozen=True)
class BatchRequest:
    questions_path: Path
    limit: int | None
    concurrency: int
    db_path: Path
    instruction: str
    runs_dir: Path
    input_origin: Literal["synthetic", "organic"] | None = None


def validate_run_options(concurrency: int, limit: int | None) -> None:
    if concurrency < 1:
        raise ValueError("--concurrency must be at least 1")
    if limit is not None and limit < 0:
        raise ValueError("--limit must be at least 0")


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


def utc_now() -> datetime:
    return datetime.now(UTC)


@cache
def _configure_telemetry() -> ActiveBatch:
    # ADK caches the process providers, so install the run-aware pair once.
    os.environ["ADK_TELEMETRY_SCHEMA_VERSION_OPT_IN"] = TELEMETRY_SCHEMA
    return install_providers()


def _build_question_runner(
    model: BaseLlm, instruction: str, warehouse: Warehouse, telemetry: TelemetryFiles, run_dir: Path
) -> QuestionRunner:
    agent = build_agent(model, instruction, AnalystTools(warehouse).as_list())
    sessions = InMemorySessionService()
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
    )


@asynccontextmanager
async def _open_runner(
    model: BaseLlm, request: BatchRequest, started_at: datetime, version: str, origin: str
) -> AsyncGenerator[tuple[Path, QuestionRunner]]:
    active = _configure_telemetry()
    async with AsyncExitStack() as stack:
        connection = await asyncio.to_thread(open_read_only, request.db_path)
        stack.push_async_callback(asyncio.to_thread, connection.close)
        run_dir = await asyncio.to_thread(_reserve_run_dir, request, started_at)
        attributes = {
            "service.name": AGENT_NAME,
            "service.version": version,
            "case_study.run_id": run_dir.name,
            "case_study.model": model.model,
            "case_study.prompt_version": version,
            "case_study.input_origin": origin,
            "case_study.adk_version": adk_version,
        }
        telemetry = await asyncio.to_thread(open_telemetry, run_dir, attributes)
        telemetry.install(active)
        stack.push_async_callback(telemetry.shutdown)
        runner = _build_question_runner(
            model, request.instruction, Warehouse(connection, request.db_path), telemetry, run_dir
        )
        yield run_dir, runner


async def run_batch(
    model: BaseLlm, request: BatchRequest, *, clock: Callable[[], datetime] = utc_now
) -> RunManifest:
    validate_run_options(request.concurrency, request.limit)
    if request.input_origin not in (None, "synthetic", "organic"):
        raise QuestionFileError("--input-origin must be synthetic or organic")
    questions = await asyncio.to_thread(
        load_questions, request.questions_path, require_fixture=request.input_origin is None
    )
    origin = request.input_origin or "synthetic"
    started_at = clock()
    version = prompt_version(request.instruction)
    async with _open_runner(model, request, started_at, version, origin) as (run_dir, runner):
        outcomes = await runner.run_all(questions[: request.limit], request.concurrency)
    manifest = RunManifest(
        run_id=run_dir.name,
        started_at=started_at,
        finished_at=clock(),
        model=model.model,
        prompt_version=version,
        adk_version=adk_version,
        telemetry_schema=TELEMETRY_SCHEMA,
        input_origin=origin,
        questions_file=request.questions_path.name,
        dataset=f"{ATTRIBUTION}, owid/co2-data@{OWID_COMMIT}",
        outcomes=outcomes,
    )
    await asyncio.to_thread(_write_manifest, run_dir, manifest)
    return manifest


def _write_manifest(run_dir: Path, manifest: RunManifest) -> None:
    (run_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
