from pathlib import Path

import duckdb
import pytest

from dataset.source import DROPPED_COLUMNS, ChecksumError, download_pinned_files


def test_database_has_no_restricted_columns_or_indicators(db_path: Path) -> None:
    with duckdb.connect(str(db_path), read_only=True) as connection:
        columns = {row[0] for row in connection.execute("DESCRIBE emissions").fetchall()}
        indicators = {
            row[0] for row in connection.execute("SELECT name FROM indicators").fetchall()
        }

    assert columns.isdisjoint(DROPPED_COLUMNS)
    assert indicators == {"co2", "co2_per_capita"}


def test_download_refuses_a_file_whose_checksum_differs(tmp_path: Path) -> None:
    with pytest.raises(ChecksumError):
        download_pinned_files(tmp_path, lambda url: b"tampered")

    assert list(tmp_path.iterdir()) == []
