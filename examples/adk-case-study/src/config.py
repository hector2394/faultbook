import os
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, StringConstraints

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_LOCATION = "global"


type Setting = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    google_cloud_project: Setting | None
    google_cloud_location: Setting
    model: Setting
    data_dir: Path
    runs_dir: Path
    prompt_path: Path


def load_settings() -> Settings:
    project_dir = Path(__file__).resolve().parent.parent
    load_dotenv(project_dir / ".env")
    return Settings(
        google_cloud_project=os.environ.get("GOOGLE_CLOUD_PROJECT") or None,
        google_cloud_location=os.environ.get("GOOGLE_CLOUD_LOCATION") or DEFAULT_LOCATION,
        model=os.environ.get("CASE_STUDY_MODEL", DEFAULT_MODEL),
        data_dir=project_dir / "data",
        runs_dir=project_dir / "runs",
        prompt_path=project_dir / "prompts" / "instruction.md",
    )
