import os
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, StringConstraints

PROJECT_DIR = Path(__file__).resolve().parent.parent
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
    load_dotenv(PROJECT_DIR / ".env")
    return Settings(
        google_cloud_project=os.environ.get("GOOGLE_CLOUD_PROJECT") or None,
        google_cloud_location=os.environ.get("GOOGLE_CLOUD_LOCATION") or DEFAULT_LOCATION,
        model=os.environ.get("CASE_STUDY_MODEL", DEFAULT_MODEL),
        data_dir=PROJECT_DIR / "data",
        runs_dir=PROJECT_DIR / "runs",
        prompt_path=PROJECT_DIR / "prompts" / "instruction.md",
    )
