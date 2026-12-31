"""Additive metadata only. Existing records are never deserialized by the migration."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

VERSION = 92


def counts(db):
    tables = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    return {
        name: db.execute(
            'SELECT COUNT(*) FROM "' + name.replace('"', '""') + '"'
        ).fetchone()[0]
        for (name,) in tables
    }


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def backup(db, path):
    target = path.with_name(path.name + ".before092-" + uuid4().hex + ".bak")
    with closing(sqlite3.connect(target)) as copy:
        db.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise RuntimeError("invalid_backup")
        data = {
            "version": copy.execute("PRAGMA user_version").fetchone()[0],
            "tables": counts(copy),
        }
    data["sha256"] = digest(target)
    target.with_suffix(".json").write_text(
        json.dumps(data, sort_keys=True), encoding="utf8"
    )
    return target


def restore_copy(source: Path, destination: Path):
    meta = json.loads(source.with_suffix(".json").read_text(encoding="utf8"))
    if digest(source) != meta["sha256"]:
        raise ValueError("backup_hash_mismatch")
    destination.touch(exist_ok=False)
    with (
        closing(sqlite3.connect(source)) as original,
        closing(sqlite3.connect(destination)) as new,
    ):
        original.backup(new)
        if counts(new) != meta["tables"] or new.execute(
            "PRAGMA integrity_check"
        ).fetchone() != ("ok",):
            raise ValueError("invalid_restore")


def upgrade(db, path, initialize, *, fault=False):
    current = db.execute("PRAGMA user_version").fetchone()[0]
    if current > VERSION:
        raise RuntimeError("unsupported_newer_database")
    previous = None
    if (
        current < VERSION
        and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1"
        ).fetchone()
    ):
        previous = backup(db, path)
    db.execute("BEGIN IMMEDIATE")
    with db:
        initialize(db, path)
        db.execute(
            "CREATE TABLE IF NOT EXISTS ocr_cache (key TEXT PRIMARY KEY, material_id TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS material_status (id TEXT PRIMARY KEY, state TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        if fault:
            raise RuntimeError("migration_failure")
        db.execute("PRAGMA user_version=92")
    return previous
