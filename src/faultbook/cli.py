import argparse
import sqlite3
from pathlib import Path

from faultbook.api.server import DEFAULT_PORT, origin, serve, serve_local
from faultbook.ingest.database import ProjectChanged
from faultbook.ingest.project import Project
from faultbook.runner.process import RunError
from faultbook.runner.session import run_selected

_PACKAGE = Path(__file__).resolve().parent


def _confirm(count: int) -> bool:
    print(f"Start your program once per selected input ({count} total).")
    print("It receives each development input and input ID. Results stay in the local project.")
    print("Only run a trusted program. It can read files, send data and incur charges.")
    return input("Type RUN to continue: ") == "RUN"


def _run(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    command = args.program
    if len(command) < 2 or command[0] != "--" or not Path(command[1]).is_absolute():
        parser.error("End with -- followed by an absolute executable path and its arguments.")
    try:
        filename = run_selected(
            Project(args.project, home=args.home), args.item, args.pair, command[1:], _confirm
        )
    except RunError as error:
        parser.error(f"{error} No batch saved.")
    except (EOFError, KeyboardInterrupt):
        parser.error("Run interrupted. Check Compare before starting again.")
    except (OSError, sqlite3.Error, ValueError, ProjectChanged):
        parser.error(
            "Could not read the project or import the results. Check Compare before retrying."
        )
    print(f"Saved {filename}. Refresh Compare or Regression pairs to inspect this batch.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="faultbook", description="Import evidence into Faultbook")
    commands = parser.add_subparsers(dest="command", required=True)
    ui = commands.add_parser("ui", help="Open the packaged local UI")
    ui.add_argument("--home", type=Path, help="Use a private workspace directory")
    ui.add_argument("--project", help="Select a local project (default: default)")
    ui.add_argument("--port", type=int, default=DEFAULT_PORT, help="Loopback port")
    ui.add_argument("--read-only", action="store_true", help="Show only bundled synthetic evidence")
    run = commands.add_parser("run", help="Run a trusted local command on development inputs")
    run.add_argument("--home", type=Path, help="Use a private workspace directory")
    run.add_argument("--project", default="default", help="Select a local project")
    selection = run.add_mutually_exclusive_group(required=True)
    selection.add_argument(
        "--item", action="append", default=[], help="Item key from Items (repeatable)"
    )
    selection.add_argument("--pair", help="Full regression pair ID")
    run.add_argument("program", nargs=argparse.REMAINDER, help="-- /absolute/program [arguments]")
    args = parser.parse_args(argv)
    if args.command == "run":
        _run(run, args)
        return
    port = int(args.port)
    if not 1 <= port <= 65535:
        ui.error("port must be between 1 and 65535")
    if args.read_only and (args.home is not None or args.project is not None):
        ui.error("--read-only does not open a workspace; omit --home and --project")
    frontend = _PACKAGE / "static"
    if not (frontend / "index.html").is_file() or not (frontend / "assets").is_dir():
        ui.error("The packaged UI is missing. Install a wheel built with the verified frontend.")
    try:
        if args.read_only:
            from faultbook.api.demo import create_demo_app

            demo = create_demo_app(
                _PACKAGE / "demo-v1.sqlite3", origin=origin(port), frontend=frontend
            )
            serve(demo, port=port, label="read-only demo")
        else:
            serve_local(
                home=args.home, project=args.project or "default", frontend=frontend, port=port
            )
    except (OSError, sqlite3.Error, ValueError):
        ui.error("Could not open the Faultbook workspace or packaged demo.")
