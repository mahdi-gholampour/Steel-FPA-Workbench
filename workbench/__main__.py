"""Run the workbench with Python and its standard library."""

import argparse
import sys
from pathlib import Path

from .server import WorkbenchServer
from .storage import Store, ValidationError, read_sources

DEMO = Path(__file__).resolve().parents[1] / "data"


def main():
    parser = argparse.ArgumentParser(description="Industrial FP&A Workbench")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(".local/fpa.sqlite3"),
        help="Path to the local decision database.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser(
        "serve", help="Run the workbench and seed a fresh database."
    )
    serve.add_argument("--port", type=int, default=8765)
    load = commands.add_parser(
        "import", help="Validate and save three CSV files as a dataset."
    )
    load.add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        store = Store(args.db)
        if args.command == "import":
            print("Validated dataset", store.import_sources(read_sources(args.folder)))
            return 0
        if not store.dataset_ids():
            store.import_sources(read_sources(DEMO))
        with WorkbenchServer(args.port, store) as server:
            print(
                f"Industrial FP&A Workbench: http://127.0.0.1:{server.server_port}",
                flush=True,
            )
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (ValidationError, OSError) as error:
        print(f"Workbench: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
