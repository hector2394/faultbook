from pathlib import Path

import pytest

from faultbook.ingest.project import Project


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project("sample", home=tmp_path)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "synthetic"
    path.write_bytes(b"synthetic file")
    return path
