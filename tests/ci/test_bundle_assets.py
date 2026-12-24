import json
from pathlib import Path

import pytest

from scripts.bundle_assets import frontend_files


def _build(root: Path) -> None:
    (root / "assets").mkdir()
    entry = "assets/index-Ab12xy_-.js"
    style = "assets/index-AB00XY12.css"
    (root / "index.html").write_text(f'<script src="./{entry}"></script>', encoding="utf-8")
    (root / entry).write_bytes(b"entry")
    (root / style).write_bytes(b"style")
    (root / "licenses.md").write_bytes(b"notices")
    (root / "manifest.json").write_text(
        json.dumps({"index.html": {"file": entry, "isEntry": True, "css": [style]}}),
        encoding="utf-8",
    )


def test_exact_frontend_files_are_selected_without_manifest(tmp_path: Path) -> None:
    _build(tmp_path)
    files = frontend_files(tmp_path)
    assert {name: path.read_bytes() for name, path in files.items()} == {
        "index.html": b'<script src="./assets/index-Ab12xy_-.js"></script>',
        "licenses.md": b"notices",
        "assets/index-Ab12xy_-.js": b"entry",
        "assets/index-AB00XY12.css": b"style",
    }


@pytest.mark.parametrize("name", ["assets/private-marker-Abcd1234.js", "workspace.sqlite3", ".env"])
def test_unknown_frontend_file_cannot_enter_package(tmp_path: Path, name: str) -> None:
    _build(tmp_path)
    (tmp_path / name).write_bytes(b"synthetic-private-marker")
    with pytest.raises(ValueError, match="Unexpected"):
        frontend_files(tmp_path)


def test_frontend_without_license_notices_cannot_enter_package(tmp_path: Path) -> None:
    _build(tmp_path)
    (tmp_path / "licenses.md").unlink()
    with pytest.raises(ValueError, match="missing"):
        frontend_files(tmp_path)


def test_missing_or_unapproved_symlink_assets_cannot_enter_package(tmp_path: Path) -> None:
    _build(tmp_path)
    script = tmp_path / "assets/index-Ab12xy_-.js"
    script.unlink()
    with pytest.raises(ValueError, match="Missing"):
        frontend_files(tmp_path)
    script.symlink_to(tmp_path / "index.html")
    with pytest.raises(ValueError, match="link"):
        frontend_files(tmp_path)
