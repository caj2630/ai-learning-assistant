#!/usr/bin/env python3
"""Back up the SQLite database, verify it, optionally upload via rclone, and prune.

Environment:
  DB_PATH        source database (default /data/app.db)
  OUT_DIR        local backup directory (default /backups)
  KEEP_DAYS      retention in days (default 7)
  RCLONE_REMOTE  optional rclone target, e.g. r2:ala-backups
"""

import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def verify_backup(path: Path) -> None:
    """Fail loudly when the produced backup cannot be opened or is corrupt."""
    connection = sqlite3.connect(path)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
    finally:
        connection.close()
    if not result or result[0] != "ok":
        raise RuntimeError(f"backup integrity check failed: {path} ({result})")


def main() -> int:
    db_path = Path(os.environ.get("DB_PATH", "/data/app.db"))
    out_dir = Path(os.environ.get("OUT_DIR", "/backups"))
    keep_days = int(os.environ.get("KEEP_DAYS", "7"))
    remote = os.environ.get("RCLONE_REMOTE", "")

    if not db_path.exists():
        print(f"database not found: {db_path}", file=sys.stderr)
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = out_dir / f"app-{stamp}.db"

    source = sqlite3.connect(db_path)
    backup = sqlite3.connect(target)
    try:
        with backup:
            source.backup(backup)
    finally:
        source.close()
        backup.close()

    try:
        verify_backup(target)
    except (RuntimeError, sqlite3.Error) as exc:
        target.unlink(missing_ok=True)
        print(f"backup failed: {exc}", file=sys.stderr)
        return 1

    if remote:
        subprocess.run(["rclone", "copy", str(target), remote], check=True)

    cutoff = datetime.now(timezone.utc).timestamp() - keep_days * 86400
    for old in out_dir.glob("app-*.db"):
        if old.stat().st_mtime < cutoff:
            old.unlink()

    print(f"backup written: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
