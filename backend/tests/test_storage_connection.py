import sqlite3

import pytest

from marketbench import storage


def test_sqlite_connection_commits_and_closes_after_scope(tmp_path, monkeypatch):
    database = tmp_path / "closed.sqlite3"
    monkeypatch.setattr(storage, "DB_PATH", database)
    with storage.connect() as connection:
        connection.execute("INSERT INTO runs VALUES (?, ?, ?)", ("r1", "2026-11-28", "{}"))
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connection.execute("SELECT 1")
    with storage.connect() as reopened:
        assert reopened.execute("SELECT id FROM runs").fetchone()[0] == "r1"
    with pytest.raises(RuntimeError, match="rollback"):
        with storage.connect() as connection:
            connection.execute("INSERT INTO runs VALUES (?, ?, ?)", ("r2", "2026-11-28", "{}"))
            raise RuntimeError("rollback")
    with storage.connect() as reopened:
        assert reopened.execute("SELECT id FROM runs ORDER BY id").fetchall() == [("r1",)]
    database.unlink()
