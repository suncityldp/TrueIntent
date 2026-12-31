"""Keep each uploaded benchmark source and evaluation as a verifiable run."""

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from . import storage


FILES = ("source-original", "evaluation.json", "manifest.json", "manifest.sha256")


def root() -> Path:
    return storage.DB_PATH.parent / "benchmark-runs"


def latest(benchmark_id: str) -> dict | None:
    pointer = root() / f"{benchmark_id}.latest"
    if not pointer.exists():
        return None
    item = get(UUID(pointer.read_text(encoding="ascii").strip()))
    if item is None or item["manifest"]["benchmark_id"] != benchmark_id:
        raise ValueError("Benchmark 最新运行指针与产物不一致")
    return item


def set_latest(benchmark_id: str, run_id: UUID) -> None:
    path = root() / f"{benchmark_id}.latest"
    temporary = root() / f".{run_id}.latest.tmp"
    temporary.write_text(str(run_id), encoding="ascii")
    temporary.replace(path)


def save(run_id: UUID, benchmark_id: str, entry: dict, source: bytes,
         source_filename: str, report: dict) -> dict:
    source_hash = hashlib.sha256(source).hexdigest()
    if report["sha256"] != source_hash:
        raise ValueError("Benchmark 报告的来源哈希与上传文件不一致")
    report_data = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    manifest = {
        "id": str(run_id), "benchmark_id": benchmark_id, "dataset_id": entry["dataset_id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_filename": Path(source_filename).name, "source_sha256": source_hash,
        "source_bytes": len(source), "report_sha256": hashlib.sha256(report_data).hexdigest(),
        "split_version": entry["split_version"],
        "preprocessing_version": entry["preprocessing_version"],
    }
    manifest_data = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    base = root()
    base.mkdir(parents=True, exist_ok=True)
    temporary = base / f".{run_id}.tmp"
    temporary.mkdir()
    (temporary / "source-original").write_bytes(source)
    (temporary / "evaluation.json").write_bytes(report_data)
    (temporary / "manifest.json").write_bytes(manifest_data)
    (temporary / "manifest.sha256").write_text(
        f"{hashlib.sha256(manifest_data).hexdigest()}  manifest.json\n", encoding="ascii")
    # A freshly closed directory may still have a transient Windows handle.
    # Never replace an earlier run or retry unrelated permission errors.
    target = base / str(run_id)
    for delay in (0.025, 0.05, 0.1, 0.2, 0.4, None):
        try:
            temporary.rename(target)
            break
        except PermissionError as exc:
            if delay is None or getattr(exc, "winerror", None) not in (5, 32) or target.exists():
                raise
            time.sleep(delay)
    return manifest


def get(run_id: UUID) -> dict | None:
    path = root() / str(run_id)
    manifest_path = path / "manifest.json"
    if not manifest_path.exists():
        return None
    manifest_data = manifest_path.read_bytes()
    if (path / "manifest.sha256").read_text(encoding="ascii").strip() != (
            f"{hashlib.sha256(manifest_data).hexdigest()}  manifest.json"):
        raise ValueError("Benchmark 清单与 SHA-256 凭证不一致")
    manifest = json.loads(manifest_data)
    source = (path / "source-original").read_bytes()
    report_data = (path / "evaluation.json").read_bytes()
    report = json.loads(report_data)
    if (manifest["id"] != str(run_id)
            or manifest["source_sha256"] != hashlib.sha256(source).hexdigest()
            or manifest["source_bytes"] != len(source)
            or manifest["report_sha256"] != hashlib.sha256(report_data).hexdigest()
            or report["sha256"] != manifest["source_sha256"]
            or report["artifact_id"] != str(run_id)):
        raise ValueError("Benchmark 原文件、清单与评测报告不一致")
    return {"manifest": manifest, "report": report, "files": FILES}


def list_runs() -> list[dict]:
    base = root()
    if not base.exists():
        return []
    runs = []
    for path in base.iterdir():
        if path.is_dir() and not path.name.startswith(".") and (path / "manifest.json").exists():
            item = get(UUID(path.name))
            runs.append(item["manifest"])
    return sorted(runs, key=lambda item: item["created_at"], reverse=True)
