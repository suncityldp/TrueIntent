"""Minimal zero-dependency MCP (Model Context Protocol) JSON-RPC 2.0 stdio server for TrueIntent."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

from . import __version__, business_forecasts, business_models, persona_tools, storage
from .business_data import parse as parse_business_data, quality_report
from .models import ExperimentInput, Persona, Provider
from .runner import run as run_experiment
from .ssr import list_anchor_packs, optimize_ssr_temperature
from .uncertainty import estimate_empirical_rho_from_storage


SERVER_INFO = {
    "name": "trueintent",
    "version": __version__,
}
PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "trueintent_list_anchor_packs",
        "description": "列出所有可用的中文场景 SSR 锚点包（电商下单、内容点击、SaaS 试用、活动报名、简历筛选）。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "trueintent_validate_personas",
        "description": "对消费者/受访者画像面板进行逻辑体检，检出预算与文本矛盾、高度重复、缺乏多样性或权重过度集中等问题。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "personas": {"type": "array", "items": {"type": "object"}},
                "product_price": {"type": "number"},
            },
            "required": ["personas"],
        },
    },
    {
        "name": "trueintent_generate_personas",
        "description": "按任意业务场景与参考价一键生成分层、互不雷同且经过逻辑体检的受访者画像（支持零 API 离线模式或 LLM 模式）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scenario": {"type": "string", "description": "商品或业务场景描述，如 '199元无谷猫粮' 或 '299元/年AI办公SaaS'"},
                "count": {"type": "integer", "minimum": 3, "maximum": 48, "default": 6},
                "product_price": {"type": "number"},
                "use_llm": {"type": "boolean", "default": False},
                "provider": {"type": "object"},
            },
            "required": ["scenario"],
        },
    },
    {
        "name": "trueintent_compare_offers",
        "description": "运行多方案对比模拟，支持 Direct Likert、VLM 读图、缓存、场景锚点、模拟有效样本量（ESS）与跨端点评委团。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "experiment": {"type": "object", "description": "符合 ExperimentInput 结构的完整实验配置"},
                "save": {"type": "boolean", "default": True},
            },
            "required": ["experiment"],
        },
    },
    {
        "name": "trueintent_followup_hesitant",
        "description": "针对已完成实验中犹豫/低分画像执行 1 轮定向假设追问（What-if Follow-up），检验补充权益或承诺后的态度反转幅度。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "experiment_id": {"type": "string"},
                "question": {"type": "string", "description": "要验证的补充条件或假设追问"},
                "provider": {"type": "object"},
                "variant_id": {"type": "string"},
                "persona_ids": {"type": "array", "items": {"type": "string"}},
                "max_personas": {"type": "integer", "default": 5},
            },
            "required": ["experiment_id", "question", "provider"],
        },
    },
    {
        "name": "trueintent_cache_status",
        "description": "查看或清空 SQLite 模型请求级缓存（LLM 与 Embedding 内容哈希缓存）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["stats", "clear"], "default": "stats"},
            },
        },
    },
    {
        "name": "trueintent_uncertainty_calibration",
        "description": "按支付或点击口径查看模拟有效样本量（ESS）的相关假设。每项历史实验最多取一个方案对，少于 5 项时使用默认值 0.25。",
        "inputSchema": {"type": "object", "properties": {
            "outcome_metric": {"type": "string", "enum": ["paid_rate", "click_rate"], "default": "paid_rate"},
        }, "additionalProperties": False},
    },
    {
        "name": "trueintent_optimize_ssr_temperature",
        "description": "基于验证集上的真人五级分布或标量得分，网格搜索最优 SSR 温度参数以降低分布误差。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "response_vectors": {"type": "array"},
                "anchor_vectors": {"type": "array"},
                "target_distributions": {"type": "array"},
                "target_scores": {"type": "array"},
                "candidate_temperatures": {"type": "array", "items": {"type": "number"}},
                "anchor_set_version": {"type": "string", "default": "zh-v0.2"},
            },
            "required": ["response_vectors", "anchor_vectors"],
        },
    },
    {
        "name": "trueintent_import_business_data",
        "description": "校验并导入业务历史转化数据（CSV/XLSX/JSON/Parquet 文件路径或内联 CSV 文本），返回质量报告与 SHA-256 批次号。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "本地业务数据文件绝对路径"},
                "csv_text": {"type": "string", "description": "可选：直接传入 CSV 文本内容"},
                "filename": {"type": "string", "default": "business-data.csv"},
            },
        },
    },
    {
        "name": "trueintent_list_business_imports",
        "description": "列出所有已导入的业务数据批次（含 SHA-256、文件名与行数）。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "trueintent_train_business_model",
        "description": "按实验/SKU/时间严格分组留出训练业务模型（Logistic / CatBoost + 可选 AI 特征消融 + 独立分区 Platt/Isotonic 概率校准），并输出独立留出评测指标。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "import_sha256": {"type": "string"},
                "split": {"type": "string", "enum": ["experiment", "sku", "time"], "default": "experiment"},
                "calibration": {"type": "string", "enum": ["none", "both"], "default": "both"},
                "prediction_interval_alpha": {"type": "number"},
                "feature_file_paths": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["import_sha256"],
        },
    },
    {
        "name": "trueintent_freeze_business_forecast",
        "description": "使用已训练的业务模型对新方案事前输入表生成预测，并打包 SHA-256 事前冻结凭证。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model_id": {"type": "string"},
                "model_name": {"type": "string", "description": "如 catboost_platt、logistic_platt 等"},
                "input_file_path": {"type": "string", "description": "新方案事前输入 CSV 路径"},
                "input_csv_text": {"type": "string", "description": "可选：直接传入事前输入 CSV 文本"},
                "feature_file_paths": {"type": "array", "items": {"type": "string"}},
                "preregistration_path": {"type": "string"},
            },
            "required": ["model_id", "model_name"],
        },
    },
    {
        "name": "trueintent_reconcile_business_forecast",
        "description": "将冻结预测包与真实投放结果表独立回流复算（含 Log Loss、ECE、排序命中、对照差值、GMV/退款/贡献利润与预注册自动判定）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "forecast_id": {"type": "string"},
                "outcome_file_path": {"type": "string", "description": "真实结果 CSV/XLSX 路径"},
                "outcome_csv_text": {"type": "string", "description": "可选：直接传入真实结果 CSV 文本"},
                "outcome_filename": {"type": "string", "default": "outcomes.csv"},
            },
            "required": ["forecast_id"],
        },
    },
]


def _read_bytes_input(file_path: str | None, text_data: str | None, default_name: str) -> tuple[bytes, str]:
    if file_path:
        path = Path(file_path)
        if not path.exists():
            raise ValueError(f"文件不存在：{file_path}")
        return path.read_bytes(), path.name
    if text_data is not None:
        return text_data.encode("utf-8"), default_name
    raise ValueError("必须提供文件路径或内联 CSV 文本")


async def call_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    args = arguments or {}
    if name == "trueintent_list_anchor_packs":
        return {"anchor_packs": list_anchor_packs()}

    if name == "trueintent_validate_personas":
        personas = [Persona.model_validate(item) for item in args["personas"]]
        return persona_tools.validate_personas(personas, product_price=args.get("product_price"))

    if name == "trueintent_generate_personas":
        provider = Provider.model_validate(args["provider"]) if args.get("provider") else None
        return await persona_tools.generate_personas(
            scenario=str(args["scenario"]),
            count=int(args.get("count", 6)),
            product_price=args.get("product_price"),
            provider=provider,
            use_llm=bool(args.get("use_llm", False)),
        )

    if name == "trueintent_compare_offers":
        experiment = ExperimentInput.model_validate(args["experiment"])
        result = await run_experiment(experiment)
        if args.get("save", True):
            storage.save(result)
        return {
            "id": result["id"],
            "created_at": result["created_at"],
            "scoring_mode": result.get("scoring_mode"),
            "summary": result["summary"],
            "ssr_diagnostics": result.get("ssr_diagnostics"),
            "committee": result.get("committee"),
            "resource_usage": result.get("resource_usage"),
            "note": "探索性模拟结果，未经真实成交历史校准不可直接等同于真实支付转化率。",
        }

    if name == "trueintent_followup_hesitant":
        experiment_id = str(args["experiment_id"])
        original = storage.get(experiment_id)
        if original is None:
            raise ValueError(f"实验 {experiment_id} 不存在")
        provider = Provider.model_validate(args["provider"])
        return await persona_tools.run_followup(
            original,
            str(args["question"]),
            provider,
            variant_id=args.get("variant_id"),
            persona_ids=args.get("persona_ids"),
            max_personas=int(args.get("max_personas", 5)),
        )

    if name == "trueintent_cache_status":
        action = args.get("action", "stats")
        if action == "clear":
            return {"deleted": storage.clear_model_cache(), "stats": storage.model_cache_stats()}
        return storage.model_cache_stats()

    if name == "trueintent_uncertainty_calibration":
        outcome_metric = args.get("outcome_metric", "paid_rate")
        if outcome_metric not in ("paid_rate", "click_rate"):
            raise ValueError("outcome_metric 须为 paid_rate 或 click_rate")
        return estimate_empirical_rho_from_storage(outcome_metric)

    if name == "trueintent_optimize_ssr_temperature":
        return optimize_ssr_temperature(
            response_vectors=args["response_vectors"],
            anchor_vectors=args["anchor_vectors"],
            target_distributions=args.get("target_distributions"),
            target_scores=args.get("target_scores"),
            candidate_temperatures=args.get("candidate_temperatures"),
            anchor_set_version=args.get("anchor_set_version", "zh-v0.2"),
        )

    if name == "trueintent_import_business_data":
        raw_bytes, filename = _read_bytes_input(
            args.get("file_path"), args.get("csv_text"), str(args.get("filename") or "business-data.csv")
        )
        parsed = parse_business_data(raw_bytes, filename)
        if parsed["problems"]:
            return {
                "imported": False,
                "problem_count": len(parsed["problems"]),
                "problems": parsed["problems"][:20],
            }
        checksum = hashlib.sha256(raw_bytes).hexdigest()
        saved = storage.save_business_import(checksum, filename, parsed["rows"], raw_bytes)
        return {
            "imported": True,
            **saved,
            "quality_report": quality_report(parsed["rows"]),
        }

    if name == "trueintent_list_business_imports":
        return {"imports": storage.list_business_imports()}

    if name == "trueintent_train_business_model":
        feature_files = [Path(p).read_bytes() for p in (args.get("feature_file_paths") or [])]
        summary = business_models.train_import(
            import_sha256=str(args["import_sha256"]),
            split=str(args.get("split", "experiment")),
            calibration=str(args.get("calibration", "both")),
            prediction_interval_alpha=args.get("prediction_interval_alpha"),
            feature_files=feature_files,
        )
        return {
            "model_id": summary["id"],
            "split": summary["manifest"]["split"],
            "evaluation_status": summary["manifest"]["evaluation_status"],
            "models": list(summary["manifest"]["prediction_sha256"].keys()),
            "holdout_evaluations": summary["holdout_evaluations"],
        }

    if name == "trueintent_freeze_business_forecast":
        input_bytes, _ = _read_bytes_input(args.get("input_file_path"), args.get("input_csv_text"), "prelaunch.csv")
        feature_files = [Path(p).read_bytes() for p in (args.get("feature_file_paths") or [])]
        prereg_bytes = Path(args["preregistration_path"]).read_bytes() if args.get("preregistration_path") else None
        return business_forecasts.create_forecast(
            model_id=UUID(str(args["model_id"])),
            model_name=str(args["model_name"]),
            input_data=input_bytes,
            feature_files=feature_files,
            preregistration_data=prereg_bytes,
        )

    if name == "trueintent_reconcile_business_forecast":
        outcome_bytes, outcome_filename = _read_bytes_input(
            args.get("outcome_file_path"),
            args.get("outcome_csv_text"),
            str(args.get("outcome_filename") or "outcomes.csv"),
        )
        return business_forecasts.create_reconciliation(
            forecast_id=UUID(str(args["forecast_id"])),
            outcome_data=outcome_bytes,
            outcome_filename=outcome_filename,
        )

    raise ValueError(f"未知的 TrueIntent MCP 工具：{name}")


async def handle_message(message: dict[str, Any]) -> dict[str, Any] | None:
    msg_id = message.get("id")
    method = message.get("method")
    params = message.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            data = await call_tool(tool_name, arguments)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": f"工具执行失败：{exc}"}],
                    "isError": True,
                },
            }

    if msg_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


async def serve_stdio():
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        reply = await handle_message(message)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def main():
    asyncio.run(serve_stdio())


if __name__ == "__main__":
    main()
