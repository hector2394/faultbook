import argparse
import sqlite3
from pathlib import Path

from faultbook.api.server import DEFAULT_PORT, origin, serve, serve_local

_PACKAGE = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="faultbook", description="Import evidence into Faultbook")
    commands = parser.add_subparsers(dest="command", required=True)
    ui = commands.add_parser("ui", help="Open the packaged local UI")
    ui.add_argument("--home", type=Path, help="Use a private workspace directory")
    ui.add_argument("--project", help="Select a local project (default: default)")
    ui.add_argument("--port", type=int, default=DEFAULT_PORT, help="Loopback port")
    ui.add_argument("--read-only", action="store_true", help="Show only bundled synthetic evidence")
    args = parser.parse_args(argv)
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
