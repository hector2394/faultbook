import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

_ASSET = re.compile(r"assets/[A-Za-z0-9._-]+-[A-Za-z0-9_-]{8}\.(?:js|css|woff2)")


class ViteAsset(BaseModel):
    model_config = ConfigDict(strict=True)
    file: str
    is_entry: bool = Field(False, alias="isEntry")
    imports: list[str] = Field(default_factory=list)
    dynamic_imports: list[str] = Field(default_factory=list, alias="dynamicImports")
    css: list[str] = Field(default_factory=list)
    assets: list[str] = Field(default_factory=list)


_MANIFEST = TypeAdapter(dict[str, ViteAsset])


def _reachable_assets(manifest: dict[str, ViteAsset]) -> set[str]:
    pending = ["index.html"]
    seen: set[str] = set()
    assets: set[str] = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        asset = manifest.get(name)
        if asset is None:
            raise ValueError("Missing manifest entry for a frontend dependency")
        assets.update([asset.file, *asset.css, *asset.assets])
        pending.extend([*asset.imports, *asset.dynamic_imports])
    if not all(_ASSET.fullmatch(name) for name in assets):
        raise ValueError("Unexpected frontend asset name")
    return assets


def frontend_files(build: Path) -> dict[str, Path]:
    if build.is_symlink():
        raise ValueError("Unsupported frontend link")
    root = {path.name: path for path in build.iterdir()}
    if root.keys() != {"index.html", "licenses.md", "manifest.json", "assets"}:
        raise ValueError("Unexpected or missing frontend build entry")
    if any(path.is_symlink() for path in root.values()):
        raise ValueError("Unsupported frontend link")
    assets_dir = root["assets"]
    if not assets_dir.is_dir() or not all(
        root[name].is_file() for name in ("index.html", "licenses.md", "manifest.json")
    ):
        raise ValueError("Expected a regular frontend index, licenses and manifest")
    manifest = _MANIFEST.validate_json(root["manifest.json"].read_bytes())
    entry = manifest.get("index.html")
    if entry is None or not entry.is_entry or not entry.file.endswith(".js"):
        raise ValueError("Missing frontend application entry")
    expected = _reachable_assets(manifest)
    files = {f"assets/{path.name}": path for path in assets_dir.iterdir()}
    if any(path.is_symlink() or not path.is_file() for path in files.values()):
        raise ValueError("Unsupported frontend link or asset entry")
    if files.keys() - expected:
        raise ValueError("Unexpected frontend asset")
    if expected - files.keys():
        raise ValueError("Missing frontend asset")
    return {"index.html": root["index.html"], "licenses.md": root["licenses.md"], **files}
