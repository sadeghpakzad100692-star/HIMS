"""Entrypoint for HIMS desktop application."""

from __future__ import annotations

import argparse
import sys

from . import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="HIMS",
        description="HIMS — SQL Server Desktop Management, Table CRUD, and View-to-Base-Table Editor",
    )
    parser.add_argument("--version", action="store_true", help="Print HIMS version and exit")
    parser.add_argument("--check", action="store_true", help="Verify runtime imports and exit")
    args = parser.parse_args(argv)

    if args.version:
        print(f"HIMS v{__version__}")
        return 0

    if args.check:
        from .db import SqlServerRepository  # noqa: F401
        from .ui import HimsMainWindow  # noqa: F401

        print("HIMS check OK")
        return 0

    from .ui import launch_app

    launch_app()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
