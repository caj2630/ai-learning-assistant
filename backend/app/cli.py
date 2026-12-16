"""Small command-line entrypoints: init-db, nightly, fetch-daily and kb-reindex."""

import argparse
from datetime import date

from .db import SessionLocal, create_all, engine
from .jobs.daily_practice import run_daily_practice
from .jobs.nightly import run_nightly
from .services.knowledge import ensure_schema, rebuild_index


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="Create all database tables")
    nightly = sub.add_parser("nightly", help="Pre-generate daily recommendations")
    nightly.add_argument("--no-llm", action="store_true", help="Use rules only")
    sub.add_parser("kb-reindex", help="Rebuild the knowledge base search index")
    fetch_daily = sub.add_parser(
        "fetch-daily", help="Pre-generate daily practice for users' learning goals"
    )
    fetch_daily.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        help="日期 YYYY-MM-DD（默认今天，Asia/Shanghai）",
    )

    args = parser.parse_args()
    if args.command == "init-db":
        create_all()
        ensure_schema(engine)
        print("database initialized")
    elif args.command == "nightly":
        count = run_nightly(use_llm=not args.no_llm)
        print(f"processed {count} users")
    elif args.command == "kb-reindex":
        if not ensure_schema(engine):
            print("FTS5 不可用，检索将使用关键词模糊匹配；未重建索引")
            return
        with SessionLocal() as db:
            count = rebuild_index(db)
        print(f"reindexed {count} chunks")
    elif args.command == "fetch-daily":
        count = run_daily_practice(target_date=args.date)
        print(f"daily practices ready: {count}")


if __name__ == "__main__":  # pragma: no cover
    main()
