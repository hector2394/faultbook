import hashlib
import os
import stat
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from workspace import ensure_directory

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
    dest_dir = ensure_directory(dest_dir, create=True)
    for pinned in (DATA_FILE, CODEBOOK_FILE):
        content = fetch(f"{_BASE_URL}/{pinned.name}")
        _verify(pinned, content)
        # Replace the directory entry without opening an existing link for writing.
        with TemporaryDirectory(dir=ensure_directory(dest_dir)) as work:
            candidate = Path(work) / pinned.name
            with candidate.open("xb") as stream:
                stream.write(content)
            candidate.chmod(0o600)
            candidate.replace(dest_dir / pinned.name)


def _verify(pinned: PinnedFile, content: bytes) -> None:
    digest = hashlib.sha256(content).hexdigest()
    if digest != pinned.sha256:
        raise ChecksumError(f"{pinned.name}: expected sha256 {pinned.sha256}, got {digest}")


def _snapshot(source: Path, work: Path, pinned: PinnedFile) -> None:
    path = source / pinned.name
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Expected a regular CSV file")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Expected a regular CSV file")
        data = stream.read()
    _verify(pinned, data)
    (work / pinned.name).write_bytes(data)


def build_database(source_dir: Path, db_path: Path) -> None:
    source_dir = ensure_directory(source_dir)
    db_path = ensure_directory(db_path.parent) / db_path.name
    with TemporaryDirectory(dir=db_path.parent) as work:
        candidate = Path(work) / db_path.name
        inputs = Path(work) / "inputs"
        inputs.mkdir(mode=0o700)
        for pinned in (DATA_FILE, CODEBOOK_FILE):
            _snapshot(source_dir, inputs, pinned)
        _build_tables(inputs, candidate)
        candidate.chmod(0o600)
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
