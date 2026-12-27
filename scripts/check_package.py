"""Build both distributions, then test each install from outside the checkout."""

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import venv
from collections.abc import Callable, Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from faultbook.api.demo import write_snapshot
from faultbook.ingest.database import MIGRATIONS

if __package__:
    from scripts.bundle_assets import frontend_files
else:
    from bundle_assets import frontend_files

ROOT = Path(__file__).resolve().parents[1]
BUILD = ["uv", "build", "--offline", "--no-build-isolation", "--python", sys.executable]
SMOKE = """
from pathlib import Path
import sys
import faultbook
from faultbook.ingest.project import Project
from faultbook.stats.intervals import Proportion, assess
from faultbook.stats.reporting import report
assert Path(faultbook.__file__).is_relative_to(sys.prefix)
assert Project("empty", home=Path.cwd()).development_ids() == ()
assert assess(Proportion(0, 16), .2).decision == 'inconclusive'
assert assess(Proportion(0, 17), .2).decision == 'meets'
"""


def _package_files(
    *, source: bool, packaged: Mapping[str, Path] | None = None
) -> dict[str, Path | None]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = config["project"]
    stem = f"{project['name']}-{project['version']}"
    files: dict[str, Path | None] = {}
    if source:
        for name in ("README.md", "pyproject.toml", ".gitignore", "LICENSE"):
            files[f"{stem}/{name}"] = ROOT / name
        files[f"{stem}/PKG-INFO"] = None
    else:
        for name in ("METADATA", "WHEEL", "RECORD", "entry_points.txt"):
            files[f"{stem}.dist-info/{name}"] = None
        files[f"{stem}.dist-info/licenses/LICENSE"] = ROOT / "LICENSE"
    package = ROOT / "src/faultbook"
    migrations = package / "ingest/migrations"
    for module in (
        *package.rglob("*.py"),
        package / "sample-v1.jsonl",
        *(migrations / name for name in MIGRATIONS),
    ):
        path = module.relative_to(ROOT / "src").as_posix()
        files[f"{stem}/src/{path}" if source else path] = module
    for path, file in (packaged or {}).items():
        files[f"{stem}/src/faultbook/{path}" if source else f"faultbook/{path}"] = file
    return files


def stage_source(frontend: Path, target: Path) -> dict[str, Path]:
    for key, path in _package_files(source=True).items():
        if path is not None:
            _copy_file(path, target / key.split("/", 1)[1])
    package = target / "src/faultbook"
    build = {f"static/{name}": path for name, path in frontend_files(frontend).items()}
    # Vite's licenses.md leaves out packages used only in CSS, such as Tailwind.
    for name in ("geist.txt", "geist-mono.txt", "tailwindcss.txt"):
        build[f"licenses/{name}"] = ROOT / "frontend/licenses" / name
    for name, path in build.items():
        _copy_file(path, package / name)
    snapshot = package / "demo-v1.sqlite3"
    write_snapshot(package / "sample-v1.jsonl", snapshot)
    return {name: package / name for name in (*build, snapshot.name)}


def _copy_file(source: Path, target: Path) -> None:
    if source.is_symlink() or not source.is_file():
        raise ValueError("Expected a regular package source file")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def check_members(
    names: list[str],
    *,
    source: bool,
    read: Callable[[str], bytes] | None = None,
    packaged: Mapping[str, Path] | None = None,
) -> None:
    expected = _package_files(source=source, packaged=packaged)
    if len(names) != len(set(names)) or any(name not in expected for name in names):
        raise ValueError("Unexpected or duplicate distribution member")
    if read is None:
        return
    for name in names:
        path = expected[name]
        if path is not None and read(name) != path.read_bytes():
            raise ValueError(f"Changed distribution member: {name}")
    if set(names) != expected.keys():
        raise ValueError("Missing distribution members")


def check_source(source: Path, packaged: Mapping[str, Path]) -> None:
    with tarfile.open(source) as archive:

        def read(name: str) -> bytes:
            stream = archive.extractfile(name)
            if stream is None:
                raise ValueError(f"Missing archive member: {name}")
            return stream.read()

        members = archive.getmembers()
        if any(not (entry.isfile() or entry.isdir()) for entry in members):
            raise ValueError("Unsupported distribution entry")
        names = [entry.name for entry in members if entry.isfile()]
        check_members(names, source=True, read=read, packaged=packaged)


def install_and_check_ui(wheel: Path, directory: Path) -> Path:
    venv.create(directory, with_pip=False)
    python = directory / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    # Install only locked runtime dependencies before testing the wheel offline.
    subprocess.run(
        [
            "uv",
            "sync",
            "--offline",
            "--locked",
            "--no-install-project",
            "--no-dev",
            "--python",
            sys.executable,
        ],
        cwd=ROOT,
        env={**os.environ, "UV_PROJECT_ENVIRONMENT": str(directory), "VIRTUAL_ENV": ""},
        check=True,
    )
    subprocess.run(
        ["uv", "pip", "install", "--offline", "--no-index", "--python", str(python), str(wheel)],
        cwd=directory,
        check=True,
    )
    subprocess.run([python, "-I", "-c", SMOKE], cwd=directory, check=True)
    subprocess.run(
        [python, "-I", ROOT / "scripts/check_installed_ui.py"], cwd=directory, check=True
    )
    return python


def install_and_test(wheel: Path, directory: Path, packaged: Mapping[str, Path]) -> None:
    with ZipFile(wheel) as archive:
        check_members(archive.namelist(), source=False, read=archive.read, packaged=packaged)
    python = install_and_check_ui(wheel, directory)
    # A locked sync caches the wheels, but a fresh runner may lack index metadata.
    subprocess.run(
        [
            "uv",
            "sync",
            "--offline",
            "--locked",
            "--only-group",
            "dev",
            "--inexact",
            "--python",
            sys.executable,
        ],
        cwd=ROOT,
        env={**os.environ, "UV_PROJECT_ENVIRONMENT": str(directory), "VIRTUAL_ENV": str(directory)},
        check=True,
    )
    subprocess.run([python, "-I", "-c", SMOKE], cwd=directory, check=True)
    shutil.copytree(
        ROOT / "tests/ingest",
        directory / "tests/ingest",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    subprocess.run([python, "-I", ROOT / "scripts/check_tests.py"], cwd=directory, check=True)


def rebuild_wheel(source: Path, rebuilt: Path, work: Path) -> Path:
    rebuilt.mkdir()
    subprocess.run([*BUILD, "--wheel", "--out-dir", rebuilt, source], cwd=work, check=True)
    (wheel,) = rebuilt.glob("*.whl")
    return wheel


def _build_and_verify(frontend: Path, work: Path, output: Path) -> None:
    staged = work / "source-tree"
    packaged = stage_source(frontend, staged)
    dist = output / "dist"
    dist.mkdir(parents=True)
    subprocess.run([*BUILD, "--sdist", "--wheel", "--out-dir", dist, staged], cwd=work, check=True)
    (source,) = dist.glob("*.tar.gz")
    (wheel,) = dist.glob("*.whl")
    check_source(source, packaged)
    install_and_test(wheel, work / "direct", packaged)
    from_source = rebuild_wheel(source, output / "rebuilt", work)
    install_and_test(from_source, work / "source", packaged)
    print("Both installations passed")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and check offline Faultbook distributions")
    parser.add_argument("--frontend", type=Path, default=ROOT / "frontend/dist")
    parser.add_argument("--out-dir", type=Path, help="Keep the verified archives in this directory")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        work = Path(directory).resolve()
        output = work if args.out_dir is None else Path(args.out_dir).absolute()
        _build_and_verify(Path(args.frontend).absolute(), work, output)


if __name__ == "__main__":
    main()
