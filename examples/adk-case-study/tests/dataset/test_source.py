import hashlib
from pathlib import Path

import duckdb
import pytest

from dataset import source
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


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_verified_download_does_not_modify_link_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    original = tmp_path / "unrelated"
    original.write_bytes(b"keep")
    payload = b"synthetic csv"
    names = ("data.csv", "codebook.csv")
    for field, name in zip(("DATA_FILE", "CODEBOOK_FILE"), names, strict=True):
        monkeypatch.setattr(
            source, field, source.PinnedFile(name, hashlib.sha256(payload).hexdigest())
        )
        if kind == "symlink":
            (data / name).symlink_to(original)
        else:
            (data / name).hardlink_to(original)

    download_pinned_files(data, lambda _: payload)

    assert original.read_bytes() == b"keep"
    assert sorted(p.name for p in data.iterdir()) == sorted(names)
    for name in names:
        assert not (data / name).is_symlink()
        assert (data / name).read_bytes() == payload


def test_download_rejects_directory_where_others_can_replace_staging_files(tmp_path: Path) -> None:
    data = tmp_path / "shared"
    data.mkdir()
    data.chmod(0o777)
    with pytest.raises(ValueError, match="directory"):
        download_pinned_files(data, lambda _: pytest.fail("download began"))
    assert not list(data.iterdir())
