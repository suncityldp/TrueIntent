import json
from pathlib import Path

import httpx
import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import storage
from .baseline import evaluate
from .models import ExperimentInput, Outcome
from .runner import run, summarize
from .ssr import score


app = FastAPI(title="MarketBench", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["GET", "POST"], allow_headers=["*"])


@app.get("/api/health")
def health():
    return {"status": "ok", "version": "0.1.0"}


@app.post("/api/experiments")
async def create_experiment(experiment: ExperimentInput):
    try:
        result = await run(experiment)
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
        raise HTTPException(status_code=502, detail=f"模型调用或 SSR 计算失败：{exc}") from exc
    storage.save(result)
    result["outcomes"] = []
    return result


@app.get("/api/experiments")
def experiments():
    return storage.list_experiments()


@app.get("/api/experiments/{experiment_id}")
def experiment(experiment_id: str):
    result = storage.get(experiment_id)
    if result is None:
        raise HTTPException(status_code=404, detail="实验不存在")
    result["outcomes"] = storage.get_outcomes(experiment_id)
    return result


@app.post("/api/experiments/{experiment_id}/outcomes")
def record_outcome(experiment_id: str, outcome: Outcome):
    result = storage.get(experiment_id)
    if result is None:
        raise HTTPException(status_code=404, detail="实验不存在")
    if outcome.variant_id not in {variant["id"] for variant in result["input"]["variants"]}:
        raise HTTPException(status_code=422, detail="方案不属于该实验")
    stored = outcome.model_dump(mode="json")
    stored["material_snapshot_id"] = experiment_id
    stored["prediction_time"] = result["created_at"]
    stored["verification_status"] = "user_provided"
    storage.save_outcome(experiment_id, stored)
    return stored


@app.post("/api/experiments/{experiment_id}/replay")
def replay(experiment_id: str):
    original = storage.get(experiment_id)
    if original is None:
        raise HTTPException(status_code=404, detail="实验不存在")
    result = json.loads(json.dumps(original))
    for record in result["records"]:
        if record["status"] == "ok":
            record["ssr"] = score(record["response_embedding"], result["anchor_vectors"])
    result["summary"] = summarize(result["records"], ExperimentInput.model_validate(result["input"]))
    result["replayed_from"] = experiment_id
    result["outcomes"] = storage.get_outcomes(experiment_id)
    return result


@app.post("/api/baseline/uci")
async def uci_baseline(file: UploadFile = File(...)):
    data = await file.read()
    try:
        result = evaluate(data)
    except (ValueError, KeyError, UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    report_path = storage.DB_PATH.parent / "uci-baseline.json"
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


@app.get("/api/baseline/uci")
def uci_report():
    path = storage.DB_PATH.parent / "uci-baseline.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"evaluation_status": "not_run"}


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@app.get("/{path:path}")
def frontend(path: str):
    if path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API 路径不存在")
    file = (FRONTEND_DIST / path).resolve()
    if FRONTEND_DIST.resolve() not in file.parents and file != FRONTEND_DIST.resolve():
        raise HTTPException(status_code=404)
    if file.is_file():
        return FileResponse(file)
    index = FRONTEND_DIST / "index.html"
    if index.exists():
        return FileResponse(index)
    raise HTTPException(status_code=404, detail="前端尚未构建，请先运行 npm run build")
