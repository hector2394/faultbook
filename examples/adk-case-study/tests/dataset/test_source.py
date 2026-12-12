from pathlib import Path

import duckdb
import pytest

from dataset.source import (
    CODEBOOK_FILE,
    DROPPED_COLUMNS,
    ChecksumError,
    build_database,
    download_pinned_files,
)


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


def test_failed_rebuild_keeps_both_tables(db_path: Path) -> None:
    source = db_path.parent / "source"
    (source / CODEBOOK_FILE.name).write_text("wrong\nbroken\n", encoding="utf-8")
    before = db_path.read_bytes()
    with pytest.raises(duckdb.Error):
        build_database(source, db_path)
    assert db_path.read_bytes() == before
    with duckdb.connect(str(db_path), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM emissions").fetchone() == (4,)
        assert db.execute("SELECT count(*) FROM indicators").fetchone() == (2,)
