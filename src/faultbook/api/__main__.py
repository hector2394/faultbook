import argparse
from pathlib import Path

from faultbook.api.server import DEFAULT_PORT, serve_local


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local Faultbook import service")
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--project", required=True)
    parser.add_argument("--frontend", type=Path)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    port = int(args.port)
    if not 1 <= port <= 65535:
        parser.error("port must be between 1 and 65535")
    serve_local(home=args.home, project=args.project, frontend=args.frontend, port=port)


if __name__ == "__main__":
    main()
