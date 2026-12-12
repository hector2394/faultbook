import os
from pathlib import Path


def resolve_default_home() -> Path:
    return Path(os.environ.get("FAULTBOOK_HOME", "~/faultbook")).expanduser()
