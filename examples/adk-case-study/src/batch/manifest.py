from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel


class QuestionOutcome(BaseModel):
    question_id: str
    session_id: str
    trace_id: str
    status: Literal["completed", "failed"]
    error: str | None = None


class RunManifest(BaseModel):
    run_id: str
    started_at: datetime
    finished_at: datetime
    model: str
    prompt_version: str
    adk_version: str
    telemetry_schema: str
    input_origin: Literal["synthetic", "organic"]
    questions_file: str
    dataset: str
    outcomes: list[QuestionOutcome]

    def failed_count(self) -> int:
        return sum(1 for outcome in self.outcomes if outcome.status == "failed")

    def write(self, run_dir: Path) -> None:
        (run_dir / "manifest.json").write_text(self.model_dump_json(indent=2), encoding="utf-8")
