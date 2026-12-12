import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_LOCATION = "global"


@dataclass(frozen=True)
class Settings:
    google_cloud_project: str | None
    google_cloud_location: str
    model: str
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
