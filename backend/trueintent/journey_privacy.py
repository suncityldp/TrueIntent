"""Retire only derivatives that actually reference the revoked material ID."""

import hashlib
import json
import re


def references(payload):
    if isinstance(payload, list):
        for item in payload:
            yield from references(item)
    if isinstance(payload, dict):
        for key, value in payload.items():
            if key == "material_id" and isinstance(value, str):
                yield value
            elif isinstance(value, (dict, list)):
                yield from references(value)


def require_current(db, payload):
    for material_id in set(references(payload)):
        if db.execute(
            "SELECT 1 FROM material_status WHERE id=?", (material_id,)
        ).fetchone():
            raise ValueError("stale_material 素材已退役，请重新采集")


def retire_derivatives(db, material_id, state, cache_dir):
    """Must run in the same write transaction as OCR retirement and content deletion."""
    dependencies = set()
    image_hashes = set()
    for table in ("journey_evals", "host_judging_packets"):
        for key, raw in db.execute(
            f"SELECT id,payload FROM {table} WHERE instr(payload,?)>0", (material_id,)
        ).fetchall():
            record = json.loads(raw)
            if material_id not in set(references(record)):
                continue
            if table == "host_judging_packets":
                for step in record.get("normalized_payload", {}).get("steps", []):
                    if step.get("material_id") == material_id and step.get(
                        "expected_image_hash"
                    ):
                        image_hashes.add(step["expected_image_hash"])
                db.execute("DELETE FROM host_judging_packets WHERE id=?", (key,))
            else:
                dependencies.add(key)
                audit = {
                    k: record[k]
                    for k in (
                        "id",
                        "created_at",
                        "run_id",
                        "snapshot_id",
                        "parent_id",
                        "report_schema_version",
                        "metric_version",
                        "prompt_version",
                    )
                    if k in record
                }
                audit.update(
                    material_status=state,
                    journey_name="素材已退役 · 仅保留匿名摘要",
                    status="retired",
                )
                db.execute(
                    "UPDATE journey_evals SET payload=? WHERE id=?",
                    (json.dumps(audit, ensure_ascii=False), key),
                )
    for key, raw in db.execute("SELECT id,payload FROM journey_bindings").fetchall():
        binding = json.loads(raw)
        if binding.get("run_id") in dependencies:
            audit = {
                k: binding[k]
                for k in (
                    "id",
                    "binding_id",
                    "snapshot_id",
                    "run_id",
                    "frozen_at",
                    "feature_version",
                )
            }
            audit.update(status="retired", material_status=state)
            db.execute(
                "UPDATE journey_bindings SET payload=? WHERE id=?",
                (json.dumps(audit), key),
            )
    if cache_dir.is_symlink() or not cache_dir.exists():
        return
    for sha in image_hashes:
        if not re.fullmatch("[0-9a-f]{64}", sha):
            continue
        path = cache_dir / (sha + ".png")
        if (
            path.is_file()
            and not path.is_symlink()
            and hashlib.sha256(path.read_bytes()).hexdigest() == sha
        ):
            path.unlink()
