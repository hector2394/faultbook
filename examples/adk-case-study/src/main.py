import argparse
import asyncio
import logging
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from google.adk.agents import RunConfig
from google.adk.models import BaseLlm, Gemini
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.telemetry import ContentCapturingMode, TelemetryConfig
from google.adk.version import __version__ as adk_version
from google.genai import Client, types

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
from tracing.export import TelemetryFiles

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
    request.runs_dir.mkdir(parents=True, exist_ok=True)
    base = f"{started_at:%Y%m%dT%H%M%SZ}-{request.questions_path.stem}"
    directory = request.runs_dir / base
    number = 1
    while True:
        try:
            directory.mkdir()
            return directory
        except FileExistsError:
            number += 1
            directory = request.runs_dir / f"{base}-{number}"


async def run_batch(model: BaseLlm, request: BatchRequest) -> RunManifest:
    _validate_run_options(request.concurrency, request.limit)
    if request.input_origin not in (None, "synthetic", "organic"):
        raise QuestionFileError("--input-origin must be synthetic or organic")
    questions = load_questions(
        request.questions_path, require_fixture=request.input_origin is None
    )[: request.limit]
    origin = request.input_origin or "synthetic"
    # Pins span names and attributes, so traces from different runs share one schema.
    os.environ["ADK_TELEMETRY_SCHEMA_VERSION_OPT_IN"] = TELEMETRY_SCHEMA
    started_at = datetime.now(UTC)
    run_dir = _reserve_run_dir(request, started_at)
    run_id = run_dir.name
    version = prompt_version(request.instruction)
    telemetry = TelemetryFiles(
        run_dir,
        {
            "service.name": AGENT_NAME,
            "service.version": version,
            "case_study.run_id": run_id,
            "case_study.model": model.model,
            "case_study.prompt_version": version,
            "case_study.input_origin": origin,
            "case_study.adk_version": adk_version,
        },
    )
    tools = AnalystTools(Warehouse(open_read_only(request.db_path)))
    agent = build_agent(model, request.instruction, tools.as_list())
    session_service = InMemorySessionService()
    run_config = RunConfig(
        max_llm_calls=MAX_LLM_CALLS,
        telemetry=TelemetryConfig(capture_message_content=ContentCapturingMode.SPAN_AND_EVENT),
    )
    question_runner = QuestionRunner(
        Runner(app_name=AGENT_NAME, agent=agent, session_service=session_service),
        session_service,
        run_config,
        telemetry.tracer(),
        run_id,
        run_dir / "sessions",
    )
    telemetry.install()
    try:
        outcomes = await question_runner.run_all(questions, request.concurrency)
    finally:
        telemetry.shutdown()
    manifest = RunManifest(
        run_id=run_id,
        started_at=started_at,
        finished_at=datetime.now(UTC),
        model=model.model,
        prompt_version=version,
        adk_version=adk_version,
        telemetry_schema=TELEMETRY_SCHEMA,
        input_origin=origin,
        questions_file=request.questions_path.name,
        dataset=f"{ATTRIBUTION}, owid/co2-data@{OWID_COMMIT}",
        outcomes=outcomes,
    )
    (run_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return manifest


def build_gemini(settings: Settings) -> Gemini:
    if settings.google_cloud_project is None:
        raise SystemExit(
            "GOOGLE_CLOUD_PROJECT is not set. Copy .env.example to .env and fill it in."
        )
    http_options = types.HttpOptions(
        timeout=_REQUEST_TIMEOUT_MS,
        retry_options=types.HttpRetryOptions(attempts=_RETRY_ATTEMPTS),
    )
    # Vertex AI with Application Default Credentials (`gcloud auth application-default login`).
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


def run(settings: Settings, args: argparse.Namespace) -> int:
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
        manifest = asyncio.run(run_batch(build_gemini(settings), request))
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


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = parse_args(argv)
    settings = load_settings()
    if args.command == "prepare":
        prepare(settings)
        return 0
    return run(settings, args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
