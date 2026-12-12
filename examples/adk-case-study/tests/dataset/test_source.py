import hashlib
import os
import stat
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


def test_failed_rebuild_keeps_both_tables(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = db_path.parent / "source"
    broken = folder / CODEBOOK_FILE.name
    broken.write_text("wrong\nbroken\n", encoding="utf-8")
    digest = hashlib.sha256(broken.read_bytes()).hexdigest()
    monkeypatch.setattr(source, "CODEBOOK_FILE", source.PinnedFile(broken.name, digest))
    before = db_path.read_bytes()
    with pytest.raises(duckdb.Error):
        build_database(folder, db_path)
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


@pytest.mark.parametrize("existing", [False, True])
def test_download_checks_ancestors_before_creating_or_fetching(
    tmp_path: Path, existing: bool
) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    data = shared / "project" / "data"
    if existing:
        data.mkdir(parents=True, mode=0o700)
    shared.chmod(0o770)

    with pytest.raises(ValueError, match="directory"):
        download_pinned_files(data, lambda _: pytest.fail("download began"))

    assert data.parent.exists() == existing


def test_download_rechecks_permissions_after_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent = tmp_path / "workspace"
    data = parent / "data"
    data.mkdir(parents=True)
    payload = b"synthetic"
    pinned = source.PinnedFile("example.csv", hashlib.sha256(payload).hexdigest())
    monkeypatch.setattr(source, "DATA_FILE", pinned)

    def fetch(_: str) -> bytes:
        parent.chmod(0o777)
        return payload

    with pytest.raises(ValueError, match="directory"):
        download_pinned_files(data, fetch)
    assert not list(data.iterdir())


def test_published_csvs_remain_protected_with_a_permissive_umask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o755)
    payload = b"synthetic"
    digest = hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(source, "DATA_FILE", source.PinnedFile("data.csv", digest))
    monkeypatch.setattr(source, "CODEBOOK_FILE", source.PinnedFile("codebook.csv", digest))
    previous = os.umask(0)
    try:
        download_pinned_files(data, lambda _: payload)
    finally:
        os.umask(previous)
    for name in ("data.csv", "codebook.csv"):
        assert stat.S_IMODE((data / name).stat().st_mode) == 0o600


def test_rebuilt_database_is_owner_only_with_a_permissive_umask(db_path: Path) -> None:
    previous = os.umask(0)
    try:
        build_database(db_path.parent / "source", db_path)
    finally:
        os.umask(previous)
    assert stat.S_IMODE(db_path.stat().st_mode) == 0o600


@pytest.mark.parametrize("unsafe", ["input", "output"])
def test_rebuild_rechecks_input_and_output_parents(db_path: Path, unsafe: str) -> None:
    source_dir = db_path.parent / "source"
    shared = db_path.parent / "shared"
    shared.mkdir()
    if unsafe == "input":
        source_dir = source_dir.rename(shared / "input")
    else:
        output = shared / "output"
        output.mkdir()
        db_path = db_path.rename(output / db_path.name)
    shared.chmod(0o777)
    original = db_path.read_bytes()

    with pytest.raises(ValueError, match="directory"):
        build_database(source_dir, db_path)

    assert db_path.read_bytes() == original


@pytest.mark.parametrize("linked", [True, False])
def test_direct_build_requires_verified_regular_inputs(db_path: Path, linked: bool) -> None:
    csv = db_path.parent / "source" / CODEBOOK_FILE.name
    original = db_path.read_bytes()
    if linked:
        other = csv.rename(csv.with_suffix(".other"))
        csv.symlink_to(other)
    else:
        csv.write_bytes(csv.read_bytes().replace(b"Annual", b"Altered"))
    with pytest.raises((ChecksumError, ValueError)):
        build_database(csv.parent, db_path)
    assert db_path.read_bytes() == original
