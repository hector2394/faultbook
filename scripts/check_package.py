"""Build both distributions, then test each install from outside the checkout."""

import shutil
import subprocess
import sys
import tarfile
import venv
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SMOKE = """
from pathlib import Path
import sys
import faultbook
from faultbook.stats.intervals import Proportion, assess
from faultbook.stats.reporting import report
assert Path(faultbook.__file__).is_relative_to(sys.prefix)
assert assess(Proportion(0, 16), .2).decision == 'inconclusive'
assert assess(Proportion(0, 17), .2).decision == 'meets'
"""


def check_members(names: list[str], *, source: bool) -> None:
    for name in names:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"Unsafe distribution path: {name}")
        if source:
            path = PurePosixPath(*path.parts[1:])
            if str(path) in ("pyproject.toml", "README.md", "PKG-INFO"):
                continue
        elif path.parts[0].endswith(".dist-info") and path.name in ("METADATA", "WHEEL", "RECORD"):
            continue
        prefix = "src/faultbook" if source else "faultbook"
        if path.suffix != ".py" or not path.is_relative_to(prefix):
            raise ValueError(f"Unexpected distribution member: {name}")


def install_and_test(wheel: Path, directory: Path) -> None:
    with ZipFile(wheel) as archive:
        check_members(archive.namelist(), source=False)
    venv.create(directory, with_pip=False)
    python = directory / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    subprocess.run(
        ["uv", "pip", "install", "--offline", "--no-index", "--python", str(python), str(wheel)],
        cwd=directory,
        check=True,
    )
    subprocess.run([python, "-I", "-c", SMOKE], cwd=directory, check=True)


def main() -> None:
    build = ["uv", "build", "--offline", "--no-build-isolation", "--python", sys.executable]
    with TemporaryDirectory() as directory:
        work = Path(directory)
        project = work / "project"
        shutil.copytree(
            ROOT / "src/faultbook",
            project / "src/faultbook",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        for name in ("pyproject.toml", "README.md"):
            shutil.copyfile(ROOT / name, project / name)
        # Hatchling picks up an ancestor's .gitignore, including one created by uv.
        dist = work / "dist"
        subprocess.run(
            [*build, "--sdist", "--wheel", "--out-dir", dist, project], cwd=work, check=True
        )
        (source,) = dist.glob("*.tar.gz")
        (wheel,) = dist.glob("*.whl")
        with tarfile.open(source) as archive:
            check_members([file.name for file in archive if file.isfile()], source=True)
        install_and_test(wheel, work / "direct")
        rebuilt = work / "rebuilt"
        subprocess.run([*build, "--wheel", "--out-dir", rebuilt, source], cwd=work, check=True)
        (from_source,) = rebuilt.glob("*.whl")
        install_and_test(from_source, work / "source")
        print("Both installations passed")


if __name__ == "__main__":
    main()
