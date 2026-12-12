"""Build both distributions, then test each install from outside the checkout."""

import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import venv
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from faultbook.ingest.database import MIGRATIONS

ROOT = Path(__file__).resolve().parents[1]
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


def _package_files(*, source: bool) -> dict[str, Path | None]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = config["project"]
    stem = f"{project['name']}-{project['version']}"
    files: dict[str, Path | None] = {}
    if source:
        for name in ("README.md", "pyproject.toml", ".gitignore", "LICENSE"):
            files[f"{stem}/{name}"] = ROOT / name
        files[f"{stem}/PKG-INFO"] = None
    else:
        for name in ("METADATA", "WHEEL", "RECORD"):
            files[f"{stem}.dist-info/{name}"] = None
        files[f"{stem}.dist-info/licenses/LICENSE"] = ROOT / "LICENSE"
    package = ROOT / "src/faultbook"
    migrations = package / "ingest/migrations"
    for module in (
        *package.rglob("*.py"),
        *(migrations / name for name in MIGRATIONS),
    ):
        path = module.relative_to(ROOT / "src").as_posix()
        files[f"{stem}/src/{path}" if source else path] = module
    return files


def check_members(
    names: list[str], *, source: bool, read: Callable[[str], bytes] | None = None
) -> None:
    expected = _package_files(source=source)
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


def check_source(source: Path) -> None:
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
        check_members(names, source=True, read=read)


def install_and_test(wheel: Path, directory: Path) -> None:
    with ZipFile(wheel) as archive:
        check_members(archive.namelist(), source=False, read=archive.read)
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


def main() -> None:
    build = ["uv", "build", "--offline", "--no-build-isolation", "--python", sys.executable]
    with TemporaryDirectory() as directory:
        work = Path(directory)
        dist = work / "dist"
        subprocess.run(
            [*build, "--sdist", "--wheel", "--out-dir", dist, ROOT], cwd=work, check=True
        )
        (source,) = dist.glob("*.tar.gz")
        (wheel,) = dist.glob("*.whl")
        check_source(source)
        install_and_test(wheel, work / "direct")
        rebuilt = work / "rebuilt"
        subprocess.run([*build, "--wheel", "--out-dir", rebuilt, source], cwd=work, check=True)
        (from_source,) = rebuilt.glob("*.whl")
        install_and_test(from_source, work / "source")
        print("Both installations passed")


if __name__ == "__main__":
    main()
