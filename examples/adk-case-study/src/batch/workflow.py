import asyncio
import math
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from google.adk.version import __version__ as adk_version

from agent.builder import prompt_version
from batch.manifest import QuestionOutcome, RunManifest
from batch.questions import Question, QuestionFileError, load_questions
from batch.runner import QuestionRunner
from dataset.source import (
    ATTRIBUTION,
    OWID_COMMIT,
)

TELEMETRY_SCHEMA = "otel_semconv_1_44"
MONTHLY_BUDGET_USD = 30.0
MAX_CALL_COST_USD = 0.02


@dataclass(frozen=True)
class BatchRequest:
    questions_path: Path
    limit: int | None
    concurrency: int
    db_path: Path
    instruction: str
    runs_dir: Path
    input_origin: Literal["synthetic", "organic"] | None = None


def validate_run_options(
    concurrency: int, limit: int | None, max_cost: float | None = None
) -> None:
    if concurrency < 1:
        raise ValueError("--concurrency must be at least 1")
    if limit is not None and limit < 0:
        raise ValueError("--limit must be at least 0")
    if max_cost is not None and (
        isinstance(max_cost, bool)
        or not math.isfinite(max_cost)
        or not 0 < max_cost <= MONTHLY_BUDGET_USD
    ):
        raise ValueError(f"--max-cost must be between 0 and {MONTHLY_BUDGET_USD:.0f} USD")


def check_live_budget(request: BatchRequest, max_cost: float | None, max_llm_calls: int) -> None:
    validate_run_options(request.concurrency, request.limit, max_cost)
    if max_cost is None:
        raise SystemExit("Live Vertex AI runs require --max-cost (USD) to reserve a budget.")
    count = len(_load(request)[: request.limit])
    reserved = count * max_llm_calls * MAX_CALL_COST_USD
    if reserved > max_cost:
        raise SystemExit(
            f"Worst-case batch budget (${reserved:.2f} for {count} questions) "
            f"exceeds --max-cost (${max_cost:.2f}). Lower --limit or raise --max-cost."
        )


def utc_now() -> datetime:
    return datetime.now(UTC)


type OpenRunner = Callable[
    [datetime, str, str], AbstractAsyncContextManager[tuple[Path, QuestionRunner]]
]


async def execute_batch(
    model: str, request: BatchRequest, clock: Callable[[], datetime], open_runner: OpenRunner
) -> RunManifest:
    questions = await asyncio.to_thread(_load, request)
    origin = request.input_origin or "synthetic"
    started_at = clock()
    version = prompt_version(request.instruction)
    async with open_runner(started_at, version, origin) as (run_dir, runner):
        outcomes = await runner.run_all(questions[: request.limit], request.concurrency)
    manifest = _manifest(model, request, run_dir, started_at, clock(), version, outcomes)
    await asyncio.to_thread(_write_manifest, run_dir, manifest)
    return manifest


def _load(request: BatchRequest) -> list[Question]:
    validate_run_options(request.concurrency, request.limit)
    if request.input_origin not in (None, "synthetic", "organic"):
        raise QuestionFileError("--input-origin must be synthetic or organic")
    return load_questions(request.questions_path, require_fixture=request.input_origin is None)


def _manifest(
    model: str,
    request: BatchRequest,
    run_dir: Path,
    started_at: datetime,
    finished_at: datetime,
    version: str,
    outcomes: list[QuestionOutcome],
) -> RunManifest:
    return RunManifest(
        run_id=run_dir.name,
        started_at=started_at,
        finished_at=finished_at,
        model=model,
        prompt_version=version,
        adk_version=adk_version,
        telemetry_schema=TELEMETRY_SCHEMA,
        input_origin=request.input_origin or "synthetic",
        questions_file=request.questions_path.name,
        dataset=f"{ATTRIBUTION}, owid/co2-data@{OWID_COMMIT}",
        outcomes=outcomes,
    )


def _write_manifest(run_dir: Path, manifest: RunManifest) -> None:
    (run_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
