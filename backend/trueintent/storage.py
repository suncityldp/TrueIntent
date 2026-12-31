import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


DB_PATH = Path(
    os.environ.get("TRUEINTENT_DB")
    or os.environ.get("MARKETBENCH_DB")
    or (Path(__file__).resolve().parents[2] / "data" / "trueintent.sqlite3")
)
_INITIALIZED_PATHS: set[Path] = set()


def _ensure_column(connection: sqlite3.Connection, table: str, column: str, col_type: str = "TEXT"):
    existing = {row[1] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")


def _ensure_schema(connection: sqlite3.Connection, db_path: Path):
    from .migration_v092 import upgrade
    resolved = db_path.resolve()
    if resolved in _INITIALIZED_PATHS and db_path.exists():
        return
    upgrade(connection, db_path, _initialize_tables)
    _INITIALIZED_PATHS.add(resolved)


def _initialize_tables(connection, db_path):
    connection.execute("CREATE TABLE IF NOT EXISTS experiments (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS outcomes (experiment_id TEXT NOT NULL, variant_id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (experiment_id, variant_id), FOREIGN KEY (experiment_id) REFERENCES experiments(id))")
    connection.execute("CREATE TABLE IF NOT EXISTS outcome_versions (sequence INTEGER PRIMARY KEY AUTOINCREMENT, experiment_id TEXT NOT NULL, variant_id TEXT NOT NULL, saved_at TEXT, payload TEXT NOT NULL, FOREIGN KEY (experiment_id) REFERENCES experiments(id))")
    connection.execute("CREATE TABLE IF NOT EXISTS prediction_locks (experiment_id TEXT PRIMARY KEY, locked_at TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL, FOREIGN KEY (experiment_id) REFERENCES experiments(id))")
    connection.execute("CREATE TABLE IF NOT EXISTS business_imports (sha256 TEXT PRIMARY KEY, imported_at TEXT NOT NULL, filename TEXT NOT NULL, row_count INTEGER NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS business_rows (import_sha256 TEXT NOT NULL, row_number INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (import_sha256, row_number), FOREIGN KEY (import_sha256) REFERENCES business_imports(sha256))")
    connection.execute("CREATE TABLE IF NOT EXISTS business_raw_files (sha256 TEXT PRIMARY KEY, content BLOB NOT NULL, FOREIGN KEY (sha256) REFERENCES business_imports(sha256))")
    connection.execute("CREATE TABLE IF NOT EXISTS material_extractions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, sha256 TEXT NOT NULL, filename TEXT NOT NULL, mime TEXT NOT NULL, payload TEXT NOT NULL, content BLOB NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS evaluations (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, report TEXT NOT NULL, predictions BLOB NOT NULL, labels BLOB NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS model_cache (cache_key TEXT PRIMARY KEY, kind TEXT NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS followups (id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS comprehension_audits (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS pdp_sequence_evals (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS grounded_panels (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS host_judging_packets (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS mobile_capture_sessions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS journey_bindings (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS journey_evals (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    # Sidecar extension tables preserve strict 3-column positional compatibility for legacy SQLite tables
    connection.execute(
        "CREATE TABLE IF NOT EXISTS experiment_v1_metadata ("
        "experiment_id TEXT PRIMARY KEY, ground_truth_ledger TEXT, comprehension_audit TEXT, convergence_tier TEXT, "
        "FOREIGN KEY (experiment_id) REFERENCES experiments(id))"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS outcome_net_metrics ("
        "experiment_id TEXT NOT NULL, variant_id TEXT NOT NULL, net_outcomes TEXT, "
        "PRIMARY KEY (experiment_id, variant_id), FOREIGN KEY (experiment_id) REFERENCES experiments(id))"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS creator_trials ("
        "lock_id TEXT PRIMARY KEY, platform TEXT NOT NULL, account TEXT NOT NULL, "
        "trial_id TEXT NOT NULL, plan TEXT NOT NULL, outcome TEXT, "
        "post_id TEXT, UNIQUE(platform, account, trial_id), UNIQUE(platform, account, post_id))"
    )


@contextmanager
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    existed = DB_PATH.exists() and DB_PATH.stat().st_size > 0
    connection = sqlite3.connect(DB_PATH)
    try:
        if not existed:
            _INITIALIZED_PATHS.discard(DB_PATH.resolve())
        _ensure_schema(connection, DB_PATH)
        with connection:
            yield connection
    finally:
        connection.close()


def save_evaluation(report: dict, predictions: bytes, labels: bytes):
    with connect() as db:
        db.execute("INSERT INTO evaluations VALUES (?, ?, ?, ?, ?)", (report["id"], report["created_at"], json.dumps(report, ensure_ascii=False), predictions, labels))


def get_evaluation(evaluation_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT report FROM evaluations WHERE id = ?", (evaluation_id,)).fetchone()
    return json.loads(row[0]) if row else None


def create_run(run: dict):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for (payload,) in db.execute("SELECT payload FROM runs"):
            if json.loads(payload)["status"] in {"queued", "running"}:
                raise ValueError("已有运行中的消费者实验；请等待或取消后再启动")
        db.execute("INSERT INTO runs VALUES (?, ?, ?)", (run["id"], run["created_at"], json.dumps(run, ensure_ascii=False)))


def get_run(run_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT payload FROM runs WHERE id = ?", (run_id,)).fetchone()
    return json.loads(row[0]) if row else None


def cancel_requested(run_id: str) -> bool:
    with connect() as db:
        row = db.execute("SELECT json_extract(payload, '$.cancel_requested') FROM runs WHERE id = ?", (run_id,)).fetchone()
    return bool(row[0])


def list_unfinished_runs() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM runs WHERE json_extract(payload, '$.status') != 'completed' ORDER BY created_at DESC LIMIT 50").fetchall()
    runs = [json.loads(payload) for (payload,) in rows]
    return [
        {
            "id": run["id"], "created_at": run["created_at"], "product": run["input"]["product"]["title"],
            "status": run["status"], "completed": run["completed"], "total": run["total"], "error": run["error"],
        }
        for run in runs
    ]


def update_run(run_id: str, update):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise ValueError("运行任务不存在")
        payload = json.loads(row[0])
        update(payload)
        db.execute("UPDATE runs SET payload = ? WHERE id = ?", (json.dumps(payload, ensure_ascii=False), run_id))
        return payload


def claim_run(run_id: str) -> dict:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = [(row_id, json.loads(payload)) for row_id, payload in db.execute("SELECT id, payload FROM runs")]
        matches = [run for row_id, run in rows if row_id == run_id]
        if not matches:
            raise ValueError("运行任务不存在")
        run = matches[0]
        if run["status"] not in {"queued", "interrupted", "failed"}:
            raise ValueError("任务当前状态不能启动或恢复")
        if any(row_id != run_id and other["status"] in {"queued", "running"} for row_id, other in rows):
            raise ValueError("已有运行中的消费者实验；请等待或取消后再恢复")
        run["status"] = "running"
        run["started_at"] = run["started_at"] or datetime.now(timezone.utc).isoformat()
        run["finished_at"] = None
        run["cancel_requested"] = False
        run["error"] = None
        if "failure_summary" in run:
            run["failure_summary"].pop("run_error", None)
        db.execute("UPDATE runs SET payload = ? WHERE id = ?", (json.dumps(run, ensure_ascii=False), run_id))
        return run


def recover_interrupted_runs():
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for run_id, payload in db.execute("SELECT id, payload FROM runs").fetchall():
            run = json.loads(payload)
            if run["status"] in {"queued", "running"}:
                run["status"] = "interrupted"
                run["cancel_requested"] = False
                run["error"] = "服务中断；已完成的消费者响应已保存，可提交原模型配置继续"
                db.execute("UPDATE runs SET payload = ? WHERE id = ?", (json.dumps(run, ensure_ascii=False), run_id))


def complete_run(run_id: str, result: dict):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise ValueError("运行任务不存在")
        run = json.loads(row[0])
        if run["status"] != "running" or run["cancel_requested"]:
            raise ValueError("运行任务已取消或状态已变化")
        usage = result.get("committee", result)["resource_usage"]
        skipped = usage.get("calls_saved_by_early_stopping", 0)
        run["skipped"] = skipped
        if run["completed"] + skipped != run["total"]:
            raise ValueError("消费者子任务尚未全部完成")
        db.execute("INSERT INTO experiments VALUES (?, ?, ?)", (result["id"], result["created_at"], json.dumps(result, ensure_ascii=False)))
        ledger = result.get("input", {}).get("product", {}).get("ground_truth_ledger")
        comp_audit = result.get("comprehension_audit")
        conv_tier = (result.get("early_stopping") or {}).get("convergence_tier")
        if ledger is not None or comp_audit is not None or conv_tier is not None:
            db.execute(
                "INSERT INTO experiment_v1_metadata VALUES (?, ?, ?, ?) "
                "ON CONFLICT(experiment_id) DO UPDATE SET ground_truth_ledger=excluded.ground_truth_ledger, "
                "comprehension_audit=excluded.comprehension_audit, convergence_tier=excluded.convergence_tier",
                (
                    result["id"],
                    json.dumps(ledger, ensure_ascii=False) if ledger is not None else None,
                    json.dumps(comp_audit, ensure_ascii=False) if comp_audit is not None else None,
                    conv_tier,
                ),
            )
        run["status"] = "completed"
        run["finished_at"] = datetime.now(timezone.utc).isoformat()
        run["error"] = None
        run["resource_usage"] = usage
        run["cost"] = result["cost"]
        run["failure_summary"] = {"failed_chat_records": sum(record["status"] == "failed" for record in run["records"])}
        db.execute("UPDATE runs SET payload = ? WHERE id = ?", (json.dumps(run, ensure_ascii=False), run_id))
        return run


def save(result: dict):
    with connect() as db:
        db.execute("INSERT INTO experiments VALUES (?, ?, ?)", (result["id"], result["created_at"], json.dumps(result, ensure_ascii=False)))
        ledger = result.get("input", {}).get("product", {}).get("ground_truth_ledger")
        comp_audit = result.get("comprehension_audit")
        conv_tier = (result.get("early_stopping") or {}).get("convergence_tier")
        if ledger is not None or comp_audit is not None or conv_tier is not None:
            db.execute(
                "INSERT INTO experiment_v1_metadata VALUES (?, ?, ?, ?) "
                "ON CONFLICT(experiment_id) DO UPDATE SET ground_truth_ledger=excluded.ground_truth_ledger, "
                "comprehension_audit=excluded.comprehension_audit, convergence_tier=excluded.convergence_tier",
                (
                    result["id"],
                    json.dumps(ledger, ensure_ascii=False) if ledger is not None else None,
                    json.dumps(comp_audit, ensure_ascii=False) if comp_audit is not None else None,
                    conv_tier,
                ),
            )


def replace_after_retry(original: dict, updated: dict):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM experiments WHERE id = ?", (original["id"],)).fetchone()
        if row is None:
            raise ValueError("实验不存在")
        if _snapshot_sha256(row[0]) != _snapshot_sha256(json.dumps(original, ensure_ascii=False)):
            raise ValueError("实验已被其他重跑更新，请重新读取")
        if db.execute("SELECT 1 FROM prediction_locks WHERE experiment_id = ?", (original["id"],)).fetchone():
            raise ValueError("预测快照已锁定，不能重跑消费者子任务")
        if db.execute("SELECT 1 FROM outcomes WHERE experiment_id = ? LIMIT 1", (original["id"],)).fetchone():
            raise ValueError("已录入真实结果，不能重跑消费者子任务")
        db.execute("UPDATE experiments SET payload = ? WHERE id = ?", (json.dumps(updated, ensure_ascii=False), original["id"]))


def get(experiment_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT payload FROM experiments WHERE id = ?", (experiment_id,)).fetchone()
    return json.loads(row[0]) if row else None


def list_experiments() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM experiments ORDER BY created_at DESC LIMIT 50").fetchall()
    items = [json.loads(payload) for (payload,) in rows]
    return [{"id": item["id"], "created_at": item["created_at"], "product": item["input"]["product"]["title"], "summary": item["summary"]} for item in items]


def _snapshot_sha256(payload: str) -> str:
    canonical = json.dumps(json.loads(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def get_prediction_lock(experiment_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT locked_at, snapshot_sha256 FROM prediction_locks WHERE experiment_id = ?", (experiment_id,)).fetchone()
        if row is None:
            return None
        experiment = db.execute("SELECT payload FROM experiments WHERE id = ?", (experiment_id,)).fetchone()
    return {"locked_at": row[0], "snapshot_sha256": row[1], "matches_current_snapshot": bool(experiment and _snapshot_sha256(experiment[0]) == row[1])}


def lock_prediction(experiment_id: str) -> dict:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT locked_at, snapshot_sha256 FROM prediction_locks WHERE experiment_id = ?", (experiment_id,)).fetchone()
        if existing:
            experiment = db.execute("SELECT payload FROM experiments WHERE id = ?", (experiment_id,)).fetchone()
            return {"locked_at": existing[0], "snapshot_sha256": existing[1], "matches_current_snapshot": bool(experiment and _snapshot_sha256(experiment[0]) == existing[1])}
        if db.execute("SELECT 1 FROM outcomes WHERE experiment_id = ? LIMIT 1", (experiment_id,)).fetchone():
            raise ValueError("已录入真实结果的实验不能补做预测锁定")
        experiment = db.execute("SELECT payload FROM experiments WHERE id = ?", (experiment_id,)).fetchone()
        if experiment is None:
            raise ValueError("实验不存在")
        locked_at = datetime.now(timezone.utc).isoformat()
        digest = _snapshot_sha256(experiment[0])
        db.execute("INSERT INTO prediction_locks VALUES (?, ?, ?)", (experiment_id, locked_at, digest))
    return {"locked_at": locked_at, "snapshot_sha256": digest, "matches_current_snapshot": True}


def save_outcome(experiment_id: str, outcome: dict):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT payload FROM outcomes WHERE experiment_id = ? AND variant_id = ?", (experiment_id, outcome["variant_id"])).fetchone()
        if previous:
            legacy = json.loads(previous[0])
            if "outcome_version_id" not in legacy:
                legacy["outcome_version_id"] = str(uuid4())
                legacy["saved_at"] = None
                legacy["history_status"] = "legacy_unversioned"
                db.execute("INSERT INTO outcome_versions (experiment_id, variant_id, saved_at, payload) VALUES (?, ?, ?, ?)", (experiment_id, outcome["variant_id"], None, json.dumps(legacy, ensure_ascii=False)))
        stored = {**outcome, "outcome_version_id": str(uuid4()), "saved_at": datetime.now(timezone.utc).isoformat()}
        payload = json.dumps(stored, ensure_ascii=False)
        db.execute("INSERT INTO outcome_versions (experiment_id, variant_id, saved_at, payload) VALUES (?, ?, ?, ?)", (experiment_id, outcome["variant_id"], stored["saved_at"], payload))
        db.execute("INSERT INTO outcomes VALUES (?, ?, ?) ON CONFLICT(experiment_id, variant_id) DO UPDATE SET payload=excluded.payload", (experiment_id, outcome["variant_id"], payload))
        net_summary = {
            k: stored[k]
            for k in ("refund_or_cancel_users", "net_paid_users", "median_pay_delay_minutes",
                      "subsidy_and_promo_cost", "install_and_reverse_logistics_cost", "net_contribution_profit")
            if stored.get(k) is not None
        }
        if net_summary:
            db.execute(
                "INSERT INTO outcome_net_metrics VALUES (?, ?, ?) "
                "ON CONFLICT(experiment_id, variant_id) DO UPDATE SET net_outcomes=excluded.net_outcomes",
                (experiment_id, outcome["variant_id"], json.dumps(net_summary, ensure_ascii=False)),
            )
        else:
            db.execute("DELETE FROM outcome_net_metrics WHERE experiment_id=? AND variant_id=?",
                       (experiment_id, outcome["variant_id"]))
    return stored


def get_outcomes(experiment_id: str) -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM outcomes WHERE experiment_id = ? ORDER BY variant_id", (experiment_id,)).fetchall()
    return [json.loads(row[0]) for row in rows]


def get_outcome_history(experiment_id: str, variant_id: str) -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM outcome_versions WHERE experiment_id = ? AND variant_id = ? ORDER BY sequence", (experiment_id, variant_id)).fetchall()
        if not rows:
            legacy = db.execute("SELECT payload FROM outcomes WHERE experiment_id = ? AND variant_id = ?", (experiment_id, variant_id)).fetchone()
    if rows:
        return [json.loads(row[0]) for row in rows]
    return [{**json.loads(legacy[0]), "saved_at": None, "history_status": "legacy_unversioned"}] if legacy else []


def save_business_import(checksum: str, filename: str, rows: list[dict], raw: bytes) -> dict:
    with connect() as db:
        existing = db.execute("SELECT imported_at, filename, row_count FROM business_imports WHERE sha256 = ?", (checksum,)).fetchone()
        if existing:
            return {"sha256": checksum, "imported_at": existing[0], "filename": existing[1], "row_count": existing[2], "already_imported": True}
        imported_at = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO business_imports VALUES (?, ?, ?, ?)", (checksum, imported_at, filename, len(rows)))
        db.executemany("INSERT INTO business_rows VALUES (?, ?, ?)", ((checksum, number, json.dumps(row, ensure_ascii=False)) for number, row in enumerate(rows, start=1)))
        db.execute("INSERT INTO business_raw_files VALUES (?, ?)", (checksum, raw))
    return {"sha256": checksum, "imported_at": imported_at, "filename": filename, "row_count": len(rows), "already_imported": False}


def list_business_imports() -> list[dict]:
    with connect() as db:
        records = db.execute("SELECT sha256, imported_at, filename, row_count FROM business_imports ORDER BY imported_at DESC").fetchall()
    return [{"sha256": row[0], "imported_at": row[1], "filename": row[2], "row_count": row[3]} for row in records]


def get_business_import(checksum: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT imported_at, filename, row_count FROM business_imports WHERE sha256 = ?", (checksum,)).fetchone()
    return {"sha256": checksum, "imported_at": row[0], "filename": row[1], "row_count": row[2]} if row else None


def get_business_rows(checksum: str) -> list[dict] | None:
    with connect() as db:
        exists = db.execute("SELECT 1 FROM business_imports WHERE sha256 = ?", (checksum,)).fetchone()
        rows = db.execute("SELECT payload FROM business_rows WHERE import_sha256 = ? ORDER BY row_number", (checksum,)).fetchall() if exists else None
    return [json.loads(row[0]) for row in rows] if rows is not None else None


def get_business_raw(checksum: str) -> bytes | None:
    with connect() as db:
        row = db.execute("SELECT content FROM business_raw_files WHERE sha256 = ?", (checksum,)).fetchone()
    return row[0] if row else None


def save_material(record: dict, content: bytes):
    with connect() as db:
        db.execute(
            "INSERT INTO material_extractions VALUES (?, ?, ?, ?, ?, ?, ?)",
            (record["id"], record["created_at"], record["sha256"], record["filename"], record["mime"], json.dumps(record, ensure_ascii=False), content),
        )


def get_material(material_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT payload FROM material_extractions WHERE id = ?", (material_id,)).fetchone()
    return json.loads(row[0]) if row else None


def list_materials() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT payload FROM material_extractions ORDER BY created_at DESC LIMIT 50").fetchall()
    records = [json.loads(payload) for (payload,) in rows]
    return [{key: record[key] for key in ("id", "created_at", "filename", "sha256", "model_id")} for record in records]


def get_material_raw(material_id: str) -> tuple[bytes, str] | None:
    with connect() as db:
        row = db.execute("SELECT content, mime FROM material_extractions WHERE id = ?", (material_id,)).fetchone()
    return (row[0], row[1]) if row else None


def get_model_cache(cache_key: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT payload FROM model_cache WHERE cache_key = ?", (cache_key,)).fetchone()
    return json.loads(row[0]) if row else None


def set_model_cache(cache_key: str, kind: str, payload: dict):
    with connect() as db:
        db.execute(
            "INSERT INTO model_cache VALUES (?, ?, ?, ?) ON CONFLICT(cache_key) DO UPDATE SET payload=excluded.payload, created_at=excluded.created_at",
            (cache_key, kind, datetime.now(timezone.utc).isoformat(), json.dumps(payload, ensure_ascii=False)),
        )


def get_cached_vectors(keys: list[str]) -> dict:
    unique = list(dict.fromkeys(keys))
    result = {}
    with connect() as db:
        for i in range(0, len(unique), 900):
            chunk = unique[i:i + 900]
            params = ",".join("?" for _ in chunk)
            rows = db.execute(f"SELECT cache_key, payload FROM model_cache WHERE cache_key IN ({params})", chunk)
            for key, payload in rows:
                vector = json.loads(payload).get("vector")
                if isinstance(vector, list) and vector:
                    result[key] = vector
    return result


def cache_vectors(vectors: dict[str, list[float]]):
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.executemany(
            "INSERT INTO model_cache VALUES (?, 'embedding', ?, ?) "
            "ON CONFLICT(cache_key) DO UPDATE SET payload=excluded.payload, created_at=excluded.created_at",
            ((key, now, json.dumps({"vector": vector})) for key, vector in vectors.items()),
        )


def model_cache_stats() -> dict:
    with connect() as db:
        rows = db.execute("SELECT kind, COUNT(*) FROM model_cache GROUP BY kind").fetchall()
    counts = {kind: int(count) for kind, count in rows}
    return {
        "total_entries": sum(counts.values()),
        "chat_entries": counts.get("chat", 0),
        "embedding_entries": counts.get("embedding", 0),
    }


def clear_model_cache() -> int:
    with connect() as db:
        cursor = db.execute("DELETE FROM model_cache")
        return int(cursor.rowcount)


def save_followup(record: dict):
    with connect() as db:
        db.execute(
            "INSERT INTO followups VALUES (?, ?, ?, ?)",
            (record["id"], record["experiment_id"], record["created_at"], json.dumps(record, ensure_ascii=False)),
        )


def list_followups(experiment_id: str) -> list[dict]:
    with connect() as db:
        rows = db.execute(
            "SELECT payload FROM followups WHERE experiment_id = ? ORDER BY created_at DESC",
            (experiment_id,),
        ).fetchall()
    return [json.loads(row[0]) for row in rows]


def save_host_judging_packet(packet: dict):
    from .journey_privacy import require_current
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        require_current(db,packet)
        db.execute(
            "INSERT OR REPLACE INTO host_judging_packets VALUES (?, ?, ?)",
            (packet["id"], packet["created_at"], json.dumps(packet, ensure_ascii=False)),
        )


def get_host_judging_packet(packet_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT payload FROM host_judging_packets WHERE id = ?", (packet_id,)).fetchone()
    return json.loads(row[0]) if row else None


def save_mobile_capture_session(session: dict):
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO mobile_capture_sessions VALUES (?, ?, ?)",
            (session["id"], session["created_at"], json.dumps(session, ensure_ascii=False)),
        )


def get_mobile_capture_session(session_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT payload FROM mobile_capture_sessions WHERE id = ?", (session_id,)).fetchone()
    return json.loads(row[0]) if row else None


def save_journey_eval(record: dict):
    from .journey_privacy import require_current
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        require_current(db,record)
        db.execute(
            "INSERT OR REPLACE INTO journey_evals VALUES (?, ?, ?)",
            (record["id"], record["created_at"], json.dumps(record, ensure_ascii=False)),
        )


def get_journey_eval(eval_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT payload FROM journey_evals WHERE id = ?", (eval_id,)).fetchone()
    return json.loads(row[0]) if row else None


def list_journey_evals(limit: int = 50) -> list[dict]:
    with connect() as db:
        rows = db.execute(
            "SELECT payload FROM journey_evals ORDER BY created_at DESC LIMIT ?",
            (max(1, min(200, int(limit))),),
        ).fetchall()
    out = []
    for (raw,) in rows:
        item = json.loads(raw)
        out.append({
            "id": item["id"],
            "created_at": item["created_at"],
            "journey_name": item.get("journey_name", ""),
            "app_platform": item.get("app_platform", "other"),
            "step_count": item.get("step_count", len(item.get("steps", []))),
            "terminal_completion_share": item.get("terminal_completion_share"),
            "chat_model": item.get("chat_model", ""),
        })
    return out
