import argparse
import asyncio
import logging
import os
import sys
from collections.abc import AsyncGenerator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Literal

from google.adk.agents import RunConfig
from google.adk.models import BaseLlm, Gemini
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.telemetry import ContentCapturingMode, TelemetryConfig
from google.adk.version import __version__ as adk_version
from google.genai import Client, types

from _workspace import WorkspaceError
from agent.builder import AGENT_NAME, build_agent, prompt_version
from agent.tools import AnalystTools
from batch.manifest import RunManifest
from batch.questions import QuestionFileError, load_questions
from batch.runner import QuestionRunner
from config import Settings, load_settings
from dataset.source import (
    ATTRIBUTION,
    DATABASE_FILE,
    OWID_COMMIT,
    build_database,
    download_pinned_files,
    fetch_url,
)
from dataset.warehouse import Warehouse, open_read_only
from tracing.export import ActiveBatch, TelemetryFiles, install_providers, open_telemetry
from workspace import ensure_directory

logger = logging.getLogger(__name__)

TELEMETRY_SCHEMA = "otel_semconv_1_44"
MAX_LLM_CALLS = 12
DEFAULT_CONCURRENCY = 4
_REQUEST_TIMEOUT_MS = 60_000
_RETRY_ATTEMPTS = 4


@dataclass(frozen=True)
class BatchRequest:
    questions_path: Path
    limit: int | None
    concurrency: int
    db_path: Path
    instruction: str
    runs_dir: Path
    input_origin: Literal["synthetic", "organic"] | None = None


def _validate_run_options(concurrency: int, limit: int | None) -> None:
    if concurrency < 1:
        raise ValueError("--concurrency must be at least 1")
    if limit is not None and limit < 0:
        raise ValueError("--limit must be at least 0")


def _reserve_run_dir(request: BatchRequest, started_at: datetime) -> Path:
    runs_dir = ensure_directory(request.runs_dir, create=True, private=True)
    base = f"{started_at:%Y%m%dT%H%M%SZ}-{request.questions_path.stem}"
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
            model, request.instruction, Warehouse(connection), telemetry, run_dir
        )
        yield run_dir, runner


async def run_batch(
    model: BaseLlm, request: BatchRequest, *, clock: Callable[[], datetime] = utc_now
) -> RunManifest:
    _validate_run_options(request.concurrency, request.limit)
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


def build_gemini(settings: Settings) -> Gemini:
    if settings.google_cloud_project is None:
        raise SystemExit(
            "GOOGLE_CLOUD_PROJECT is not set. Copy .env.example to .env and fill it in."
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


def prepare(settings: Settings) -> None:
    download_pinned_files(settings.data_dir, fetch_url)
    build_database(settings.data_dir, settings.data_dir / DATABASE_FILE)
    print(f"Database ready: {settings.data_dir / DATABASE_FILE}")


def run(
    settings: Settings,
    args: argparse.Namespace,
    *,
    model: BaseLlm | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> int:
    request = BatchRequest(
        questions_path=Path(args.questions),
        limit=args.limit,
        concurrency=args.concurrency,
        db_path=settings.data_dir / DATABASE_FILE,
        instruction=settings.prompt_path.read_text(encoding="utf-8"),
        runs_dir=settings.runs_dir,
        input_origin=args.input_origin,
    )
    try:
        client = model if model is not None else build_gemini(settings)
        manifest = asyncio.run(run_batch(client, request, clock=clock))
    except QuestionFileError as error:
        raise SystemExit(str(error)) from None
    total = len(manifest.outcomes)
    print(f"Run {manifest.run_id}: {total - manifest.failed_count()}/{total} questions completed")
    print(f"Traces: {settings.runs_dir / manifest.run_id}")
    return 1 if manifest.failed_count() else 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the OWID analyst agent on question files.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="Download the pinned dataset and build the database.")
    run_parser = commands.add_parser("run", help="Run the agent on a questions file.")
    run_parser.add_argument("questions", help="A JSONL file such as questions/main.jsonl.")
    run_parser.add_argument(
        "--input-origin",
        choices=("synthetic", "organic"),
        help="Required for custom files. Questions go to Vertex AI and are saved in local traces.",
    )
    run_parser.add_argument("--limit", type=int, help="Run only the first N questions.")
    run_parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY)
    args = parser.parse_args(argv)
    if args.command == "run":
        try:
            _validate_run_options(args.concurrency, args.limit)
        except ValueError as error:
            run_parser.error(str(error))
    return args


def main(
    argv: list[str],
    *,
    settings: Settings | None = None,
    model: BaseLlm | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = parse_args(argv)
    if settings is None:
        settings = load_settings()
    try:
        if args.command == "prepare":
            prepare(settings)
            return 0
        return run(settings, args, model=model, clock=clock)
    except WorkspaceError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
