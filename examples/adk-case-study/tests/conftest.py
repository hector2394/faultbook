from pathlib import Path

import pytest

from tests.sample_data import make_database


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return make_database(tmp_path)
