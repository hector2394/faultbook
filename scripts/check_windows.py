"""Install the two archives produced by the Linux package job on Windows."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.check_package import ROOT, install_and_check_ui, rebuild_wheel


def main() -> None:
    if sys.platform != "win32":
        raise SystemExit("Run the Windows installation checks on Windows")
    dist = ROOT / "dist/package/dist"
    (source,) = dist.glob("*.tar.gz")
    (wheel,) = dist.glob("*.whl")
    with TemporaryDirectory(dir=Path.home()) as folder:
        work = Path(folder)
        rebuilt = rebuild_wheel(source, work / "rebuilt", work)
        for name, archive in (("direct", wheel), ("source", rebuilt)):
            directory = work / name
            python = install_and_check_ui(archive, directory)
            subprocess.run(
                [python, "-I", ROOT / "scripts/check_installed_windows.py", *sys.argv[1:]],
                cwd=directory,
                check=True,
            )
            print(f"Windows {name} installation passed")


if __name__ == "__main__":
    main()
