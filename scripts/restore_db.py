#!/usr/bin/env python3
"""Restore a SQLite database from a backup produced by ``scripts/backup_db.py``.

Usage:
  python scripts/restore_db.py /backups/app-YYYYmmdd-HHMMSS.db [--force]

Environment:
  DB_PATH   target database (default /data/app.db)

Stop the app before restoring. Without ``--force`` the script refuses to
overwrite an existing database. With ``--force`` the current database and its
``-wal``/``-shm`` side files are moved aside to ``<db>.pre-restore-<stamp>``
so they can be recovered.
"""

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


def verify(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
    finally:
        connection.close()
    if not result or result[0] != "ok":
        raise SystemExit(f"integrity check failed: {path} ({result})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path, help="backup file to restore")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(os.environ.get("DB_PATH", "/data/app.db")),
        help="target database (default: $DB_PATH or /data/app.db)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing database (moves it aside first)",
    )
    args = parser.parse_args()

    backup = args.backup
    target = args.db
    if not backup.exists():
        print(f"backup not found: {backup}", file=sys.stderr)
        return 1

    verify(backup)

    if target.exists():
        if not args.force:
            print(f"target exists: {target} (use --force to overwrite)", file=sys.stderr)
            return 1
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        aside = target.with_name(f"{target.name}.pre-restore-{stamp}")
        shutil.move(target, aside)
        for suffix in ("-wal", "-shm"):
            side = target.with_name(target.name + suffix)
            side.unlink(missing_ok=True)
        print(f"previous database moved to: {aside}")

    target.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(f"file:{backup}?mode=ro", uri=True)
    restored = sqlite3.connect(target)
    try:
        with restored:
            source.backup(restored)
    finally:
        source.close()
        restored.close()

    verify(target)
    print(f"restored {backup} -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
