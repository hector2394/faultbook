import os
from pathlib import Path


def default_home() -> Path:
    return Path(os.environ.get("FAULTBOOK_HOME", "~/faultbook")).expanduser()
