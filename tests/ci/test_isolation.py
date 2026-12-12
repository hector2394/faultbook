from pathlib import Path

import pytest

from scripts.check_adk import prepare_copy
from scripts.check_package import check_members


def test_adk_copy_uses_only_python_and_locked_dependencies(tmp_path: Path) -> None:
    source, copy = tmp_path / "source", tmp_path / "copy"
    for folder in ("src", "tests", "questions"):
        (source / folder).mkdir(parents=True)
    for name in ("src/module.py", "tests/test_file.py", "pyproject.toml", "uv.lock"):
        (source / name).write_text("permitted")
    for name in (".env", "src/output.json", "questions/main.jsonl", "questions/fresh.jsonl"):
        (source / name).write_text("private-marker")
    copy.mkdir()
    prepare_copy(source, copy)
    assert (copy / "tests/test_file.py").read_text() == "permitted"
    assert (copy / "uv.lock").read_text() == "permitted"
    assert len((copy / "questions/main.jsonl").read_text().splitlines()) == 200
    assert len((copy / "questions/fresh.jsonl").read_text().splitlines()) == 100
    assert all(
        "private-marker" not in file.read_text() for file in copy.rglob("*") if file.is_file()
    )


@pytest.mark.parametrize("path", ["questions/private.jsonl", "other/file.py", ".env", "src/x.log"])
def test_distributions_reject_unexpected_members(path: str) -> None:
    with pytest.raises(ValueError):
        check_members([f"faultbook-0.0.0/{path}"], source=True)
    with pytest.raises(ValueError):
        check_members([path], source=False)
