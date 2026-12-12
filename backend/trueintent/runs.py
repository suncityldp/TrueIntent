"""Single-machine persisted consumer simulation jobs."""

import asyncio
import hashlib
import json
import logging
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import storage
from .models import ExperimentInput, Provider
from .runner import RunCancelled, effective_prompt_version, input_snapshot_sha256, provider_public_fingerprint, run, sanitize_public_input
from .ssr import ALGORITHM_VERSION_BY_ANCHOR


logger = logging.getLogger(__name__)
_tasks: dict[str, asyncio.Task] = {}


def _code_version() -> tuple[str | None, bool | None]:
    root = Path(__file__).resolve().parents[2]
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True, timeout=5).stdout.strip()
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=normal"], cwd=root, capture_output=True, text=True, check=True, timeout=5)
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None, None
    return revision, bool(status.stdout.strip())


CODE_COMMIT, CODE_DIRTY = _code_version()


def create(experiment: ExperimentInput) -> dict:
    run_id = str(uuid4())
    public_input = sanitize_public_input(experiment)
    product_snapshot = json.dumps(public_input["product"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    effective_offers = {
        variant.id: (variant.offer.model_dump() if variant.offer is not None else {
            "final_price": experiment.product.final_price,
            "benefits": experiment.product.benefits,
        })
        for variant in experiment.variants
    }
    offer_snapshot = json.dumps(effective_offers, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    snapshot = {
        "id": run_id,
        "experiment_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "started_at": None,
        "finished_at": None,
        "status": "queued",
        "total": experiment.planned_calls,
        "completed": 0,
        "records": [],
        "cancel_requested": False,
        "error": None,
        "input": public_input,
        "input_snapshot_sha256": input_snapshot_sha256(public_input),
        "product_snapshot_version": "product-input-v1",
        "product_snapshot_sha256": hashlib.sha256(product_snapshot.encode("utf-8")).hexdigest(),
        "offer_snapshot_version": "effective-offers-v1",
        "offer_snapshot_sha256": hashlib.sha256(offer_snapshot.encode("utf-8")).hexdigest(),
        "dataset_version": None,
        "data_split_version": None,
        "persona_ids": [persona.id for persona in experiment.personas],
        "persona_weights": [persona.weight for persona in experiment.personas],
        "audience_version": experiment.audience_sampling.algorithm_version if experiment.audience_sampling else experiment.audience_calibration.algorithm_version if experiment.audience_calibration else "manual-panel-v1",
        "prompt_version": effective_prompt_version(experiment),
        "llm_model": experiment.provider.chat_model,
        "llm_parameters": {"temperature": experiment.provider.temperature},
        "embedding_model": experiment.provider.embedding_model,
        "ssr_version": ALGORITHM_VERSION_BY_ANCHOR[experiment.anchor_version],
        "anchor_set_version": experiment.anchor_version,
        "random_seed": experiment.seed,
        "feature_version": None,
        "prediction_model_version": None,
        "code_commit": CODE_COMMIT,
        "code_dirty_at_start": CODE_DIRTY,
        "evaluation_status": "exploratory",
        "cost": {"amount": None, "currency": None, "status": "provider_cost_not_reported"},
        "failure_summary": {"failed_chat_records": 0},
    }
    storage.create_run(snapshot)
    claimed = storage.claim_run(run_id)
    launch(run_id, experiment.provider, claimed=True)
    return claimed


def launch(run_id: str, provider: Provider, client=None, *, claimed=False):
    task = asyncio.create_task(execute(run_id, provider, client, claimed=claimed))
    _tasks[run_id] = task
    task.add_done_callback(lambda _: _tasks.pop(run_id, None))


async def execute(run_id: str, provider: Provider, client=None, *, claimed=False):
    snapshot = storage.get_run(run_id)
    if snapshot is None:
        raise ValueError("运行任务不存在")
    if "input_snapshot_sha256" in snapshot and snapshot["input_snapshot_sha256"] != input_snapshot_sha256(snapshot["input"]):
        raise ValueError("已保存任务输入与版本哈希不一致")
    saved_provider = Provider.model_validate(snapshot["input"]["provider"])
    if provider_public_fingerprint(saved_provider) != provider_public_fingerprint(provider):
        raise ValueError("恢复任务须使用原实验的模型、接口及采样参数")
    if not claimed:
        snapshot = storage.claim_run(run_id)
    experiment = ExperimentInput.model_validate({**snapshot["input"], "provider": provider.model_dump()})

    # Older checkpoints counted only the primary judge.
    if snapshot["total"] != experiment.planned_calls and (provider.committee_chat_models or provider.committee_endpoints):
        storage.update_run(run_id, lambda row: row.update(total=experiment.planned_calls))

    async def progress(record):
        def append(payload):
            if payload["status"] != "running":
                raise ValueError("运行状态已变化，不能保存消费者响应")
            direction = "jia_variant_id" if "jia_variant_id" in record else "variant_id"
            key = (record.get("committee_index", 0), record["persona_id"], record[direction])
            if any((saved.get("committee_index", 0), saved["persona_id"], saved[direction]) == key for saved in payload["records"]):
                raise ValueError("消费者响应已经保存")
            if "failure_summary" not in payload:
                payload["failure_summary"] = {"failed_chat_records": sum(r["status"] == "failed" for r in payload["records"])}
            payload["records"].append(record)
            payload["completed"] += 1
            if record["status"] == "failed":
                payload["failure_summary"]["failed_chat_records"] += 1
        storage.update_run(run_id, append)

    async def cancel_check():
        if storage.cancel_requested(run_id):
            raise RunCancelled

    try:
        result = await run(experiment, client, previous_records=snapshot["records"], progress=progress, cancel_check=cancel_check, public_input=snapshot["input"])
        result["id"] = run_id
        result["created_at"] = snapshot["created_at"]
        storage.complete_run(run_id, result)
    except RunCancelled:
        storage.update_run(run_id, lambda payload: payload.update(status="cancelled", finished_at=datetime.now(timezone.utc).isoformat(), error=None))
    except Exception as exc:
        if storage.cancel_requested(run_id):
            storage.update_run(run_id, lambda payload: payload.update(status="cancelled", finished_at=datetime.now(timezone.utc).isoformat(), error=None))
        else:
            error = str(exc)
            storage.update_run(run_id, lambda payload: payload.update(
                status="failed", finished_at=datetime.now(timezone.utc).isoformat(), error=error,
                failure_summary={**payload.get("failure_summary", {"failed_chat_records": 0}), "run_error": error}
            ))
            logger.exception("TrueIntent run %s failed", run_id)


def resume(run_id: str, provider: Provider) -> dict:
    snapshot = storage.get_run(run_id)
    if snapshot is None:
        raise ValueError("运行任务不存在")
    if snapshot["status"] not in {"interrupted", "failed"}:
        raise ValueError("只有中断或失败的任务可以恢复")
    saved_provider = Provider.model_validate(snapshot["input"]["provider"])
    if provider_public_fingerprint(saved_provider) != provider_public_fingerprint(provider):
        raise ValueError("恢复任务须使用原实验的模型、接口及采样参数")
    claimed = storage.claim_run(run_id)
    launch(run_id, provider, claimed=True)
    return claimed


def cancel(run_id: str) -> dict:
    def request(payload):
        if payload["status"] not in {"queued", "running", "interrupted", "failed"}:
            raise ValueError("任务当前状态不能取消")
        payload["cancel_requested"] = True
        if payload["status"] != "running":
            payload["status"] = "cancelled"
            payload["finished_at"] = datetime.now(timezone.utc).isoformat()
    return storage.update_run(run_id, request)
