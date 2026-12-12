import hashlib
import os
import stat
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

OWID_COMMIT = "22d9a01321ddec951b36f2bfc66e05dc6ad50ad8"
ATTRIBUTION = "Global Carbon Budget (2026) – processed by Our World in Data"
DATABASE_FILE = "owid-co2.duckdb"
# Built on Energy Institute or EIA data, whose redistribution terms are unconfirmed.
DROPPED_COLUMNS = (
    "primary_energy_consumption",
    "energy_per_capita",
    "energy_per_gdp",
    "co2_per_unit_energy",
    "co2_including_luc_per_unit_energy",
)
ID_COLUMNS = ("country", "year", "iso_code")

_BASE_URL = f"https://raw.githubusercontent.com/owid/co2-data/{OWID_COMMIT}"
_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class PinnedFile:
    name: str
    sha256: str


DATA_FILE = PinnedFile(
    "owid-co2-data.csv", "300fb68fe6b0d514ed7f5cf773df77d7e24a495438d84b76e2f39eba1584a0f7"
)
CODEBOOK_FILE = PinnedFile(
    "owid-co2-codebook.csv", "4cc6aa95fb0cae185227c4729b896540230d6773fdc34f154f3f2f9ce955d496"
)


class ChecksumError(Exception):
    pass


def fetch_url(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=_TIMEOUT_SECONDS) as response:
        return response.read()


def download_pinned_files(dest_dir: Path, fetch: Callable[[str], bytes]) -> None:
    dest_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = dest_dir.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError("Expected a data directory protected from other writers")
    for pinned in (DATA_FILE, CODEBOOK_FILE):
        content = fetch(f"{_BASE_URL}/{pinned.name}")
        digest = hashlib.sha256(content).hexdigest()
        if digest != pinned.sha256:
            raise ChecksumError(f"{pinned.name}: expected sha256 {pinned.sha256}, got {digest}")
        # Replace the directory entry without opening an existing link for writing.
        with TemporaryDirectory(dir=dest_dir) as work:
            candidate = Path(work) / pinned.name
            with candidate.open("xb") as stream:
                stream.write(content)
            candidate.replace(dest_dir / pinned.name)


def build_database(source_dir: Path, db_path: Path) -> None:
    with TemporaryDirectory(dir=db_path.parent) as work:
        candidate = Path(work) / db_path.name
        _build_tables(source_dir, candidate)
        candidate.replace(db_path)


def _build_tables(source_dir: Path, db_path: Path) -> None:
    excluded = ", ".join(DROPPED_COLUMNS)
    skipped = ", ".join(f"'{name}'" for name in DROPPED_COLUMNS + ID_COLUMNS)
    with duckdb.connect(str(db_path)) as connection:
        connection.execute(
            f"CREATE TABLE emissions AS SELECT * EXCLUDE ({excluded}) FROM read_csv(?)",
            [str(source_dir / DATA_FILE.name)],
        )
        connection.execute(
            "CREATE TABLE indicators AS"
            ' SELECT "column" AS name, title, description, unit, source FROM read_csv(?)'
            f' WHERE "column" NOT IN ({skipped})',
            [str(source_dir / CODEBOOK_FILE.name)],
        )
