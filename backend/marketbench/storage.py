import json
import os
import sqlite3
from pathlib import Path


DB_PATH = Path(os.environ.get("MARKETBENCH_DB", Path(__file__).resolve().parents[2] / "data" / "marketbench.sqlite3"))


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.execute("CREATE TABLE IF NOT EXISTS experiments (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS outcomes (experiment_id TEXT NOT NULL, variant_id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (experiment_id, variant_id), FOREIGN KEY (experiment_id) REFERENCES experiments(id))")
    return connection


def save(result: dict):
    with connect() as db:
        db.execute("INSERT INTO experiments VALUES (?, ?, ?)", (result["id"], result["created_at"], json.dumps(result, ensure_ascii=False)))


def get(experiment_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT payload FROM experiments WHERE id = ?", (experiment_id,)).fetchone()
    return json.loads(row[0]) if row else None


def list_experiments() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM experiments ORDER BY created_at DESC LIMIT 50").fetchall()
    items = [json.loads(payload) for (payload,) in rows]
    return [{"id": item["id"], "created_at": item["created_at"], "product": item["input"]["product"]["title"], "summary": item["summary"]} for item in items]


def save_outcome(experiment_id: str, outcome: dict):
    with connect() as db:
        db.execute("INSERT INTO outcomes VALUES (?, ?, ?) ON CONFLICT(experiment_id, variant_id) DO UPDATE SET payload=excluded.payload", (experiment_id, outcome["variant_id"], json.dumps(outcome, ensure_ascii=False)))


def get_outcomes(experiment_id: str) -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM outcomes WHERE experiment_id = ? ORDER BY variant_id", (experiment_id,)).fetchall()
    return [json.loads(row[0]) for row in rows]
