import csv
import hashlib
from collections.abc import Sequence
from pathlib import Path

import pytest

from dataset import source
from dataset.source import CODEBOOK_FILE, DATA_FILE, DATABASE_FILE, DROPPED_COLUMNS, build_database

INDICATOR_UNITS = {"co2": "million tonnes (Mt)", "co2_per_capita": "tonnes per person"}
EMISSIONS = [
    ("Germany", 2020, "DEU", 644.3, 7.7),
    ("Germany", 2021, "DEU", 677.6, 8.1),
    ("France", 2021, "FRA", 306.1, 4.7),
    ("World", 2021, "", 37123.9, 4.7),
]


def make_database(directory: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    source_dir = directory / "source"
    source_dir.mkdir()
    _write_csv(
        source_dir / DATA_FILE.name,
        ["country", "year", "iso_code", *INDICATOR_UNITS, *DROPPED_COLUMNS],
        [[*row, *([1.0] * len(DROPPED_COLUMNS))] for row in EMISSIONS],
    )
    _write_csv(
        source_dir / CODEBOOK_FILE.name,
        ["column", "title", "description", "unit", "source"],
        [
            [name, name.replace("_", " "), f"Annual {name}", unit, "GCB"]
            for name, unit in INDICATOR_UNITS.items()
        ]
        + [[name, name, "Restricted", "", "EI"] for name in DROPPED_COLUMNS]
        + [["country", "Country", "Country name", "", "OWID"]],
    )
    path = directory / DATABASE_FILE
    for key, pinned in (("DATA_FILE", DATA_FILE), ("CODEBOOK_FILE", CODEBOOK_FILE)):
        digest = hashlib.sha256((source_dir / pinned.name).read_bytes()).hexdigest()
        monkeypatch.setattr(source, key, source.PinnedFile(pinned.name, digest))
    build_database(source_dir, path)
    return path


def _write_csv(path: Path, header: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)
