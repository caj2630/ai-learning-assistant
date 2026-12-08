"""Backup and restore scripts: round-trip and safety behaviour."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _run(script: str, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        env={**os.environ, **env},
        capture_output=True,
        text=True,
    )


def _make_db(path: Path) -> None:
    connection = sqlite3.connect(path)
    connection.execute("create table notes (id integer primary key, body text)")
    connection.execute("insert into notes (body) values ('hello')")
    connection.commit()
    connection.close()


def test_backup_and_restore_roundtrip(tmp_path):
    db = tmp_path / "app.db"
    out_dir = tmp_path / "backups"
    _make_db(db)

    backup_result = _run(
        "backup_db.py", env={"DB_PATH": str(db), "OUT_DIR": str(out_dir)}
    )
    assert backup_result.returncode == 0, backup_result.stderr

    backups = list(out_dir.glob("app-*.db"))
    assert len(backups) == 1
    connection = sqlite3.connect(backups[0])
    assert connection.execute("select body from notes").fetchone() == ("hello",)
    assert connection.execute("pragma integrity_check").fetchone() == ("ok",)
    connection.close()

    restored = tmp_path / "restored.db"
    restore_result = _run(
        "restore_db.py", str(backups[0]), env={"DB_PATH": str(restored)}
    )
    assert restore_result.returncode == 0, restore_result.stderr

    connection = sqlite3.connect(restored)
    assert connection.execute("select body from notes").fetchone() == ("hello",)
    connection.close()


def test_backup_fails_when_database_missing(tmp_path):
    result = _run(
        "backup_db.py",
        env={"DB_PATH": str(tmp_path / "missing.db"), "OUT_DIR": str(tmp_path)},
    )
    assert result.returncode == 1
    assert "database not found" in result.stderr


def test_restore_refuses_to_overwrite_without_force(tmp_path):
    backup = tmp_path / "backup.db"
    target = tmp_path / "app.db"
    _make_db(backup)
    _make_db(target)

    result = _run("restore_db.py", str(backup), env={"DB_PATH": str(target)})
    assert result.returncode == 1
    assert "use --force" in result.stderr

    forced = _run("restore_db.py", str(backup), "--force", env={"DB_PATH": str(target)})
    assert forced.returncode == 0, forced.stderr
    assert list(tmp_path.glob("app.db.pre-restore-*"))
