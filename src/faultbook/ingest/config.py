import os
from pathlib import Path


def resolve_default_home() -> Path:
    return Path(os.environ.get("FAULTBOOK_HOME", "~/faultbook")).expanduser()


def read_openai_key() -> str | None:
    return os.environ.get("OPENAI_API_KEY", "").strip() or None
