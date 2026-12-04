"""Small command-line entrypoints: init-db and nightly."""

import argparse

from .db import create_all
from .jobs.nightly import run_nightly


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="Create all database tables")
    nightly = sub.add_parser("nightly", help="Pre-generate daily recommendations")
    nightly.add_argument("--no-llm", action="store_true", help="Use rules only")

    args = parser.parse_args()
    if args.command == "init-db":
        create_all()
        print("database initialized")
    elif args.command == "nightly":
        count = run_nightly(use_llm=not args.no_llm)
        print(f"processed {count} users")


if __name__ == "__main__":  # pragma: no cover
    main()
