import argparse
import asyncio
import logging
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from google.adk.models import BaseLlm, Gemini
from google.genai import Client, types

from _workspace import WorkspaceError
from batch.questions import QuestionFileError
from batch.workflow import BatchRequest as BatchRequest
from batch.workflow import run_batch as run_batch
from batch.workflow import utc_now as utc_now
from batch.workflow import validate_run_options
from config import Settings, load_settings
from dataset.source import (
    DATABASE_FILE,
    build_database,
    download_pinned_files,
    fetch_url,
)

DEFAULT_CONCURRENCY = 4
_REQUEST_TIMEOUT_MS = 60_000
_RETRY_ATTEMPTS = 4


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
            validate_run_options(args.concurrency, args.limit)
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
