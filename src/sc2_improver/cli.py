"""Development entry point for the personal local application."""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sc2-improver")
    subcommands = parser.add_subparsers(dest="command", required=True)
    serve = subcommands.add_parser("serve", help="start the local coaching interface")
    serve.add_argument("--data-dir", type=Path, default=Path(".sc2-improver-data"))
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--no-browser", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> None:
    arguments = _parser().parse_args(argv)
    if arguments.command != "serve":
        return
    from .web.bootstrap import configure_django

    configure_django(arguments.data_dir, migrate=True)
    from .library import ReplayLibrary

    ReplayLibrary(arguments.data_dir).fail_stale_jobs()
    url = f"http://{arguments.host}:{arguments.port}/"
    if not arguments.no_browser:
        threading.Timer(0.8, webbrowser.open, args=(url,)).start()
    from django.core.management import execute_from_command_line

    execute_from_command_line(
        ["sc2-improver", "runserver", f"{arguments.host}:{arguments.port}", "--noreload"]
    )


if __name__ == "__main__":
    main()
