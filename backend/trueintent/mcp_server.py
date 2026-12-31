"""Minimal zero-dependency MCP (Model Context Protocol) JSON-RPC 2.0 stdio server for TrueIntent."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from . import __version__, business_forecasts, business_models, mobile_ingest, persona_tools, storage
from . import review_tools
from .business_data import parse as parse_business_data, quality_report
from .comprehension_audit import run_stimulus_comprehension_audit
from .concept_pricing import ConceptPricingRequest, run_concept_pricing
from .host_judging import (
    HostAggregateRequest,
    HostPrepareRequest,
    aggregate_host_judging,
    prepare_host_judging,
)
from .journey_funnel import inspect_inputs, JourneyCompareRequest, JourneyFunnelRequest, run_journey_compare, run_journey_funnel
from .models import ExperimentInput, GroundTruthLedger, Persona, Provider, VisibleStimulus
from .pdp_sequence import PdpSequenceRequest, evaluate_pdp_sequence
from .persona_grounding import PersonaGroundingRequest, ground_personas_from_logs
from .promo_compliance import PromoComplianceRequest, run_promo_compliance_scan
from .offer_check import OfferRequest, PricePreview, assess
from .offer_terms import parse_offers
from .scan_v2 import ScanV2, scan_v2
from .runner import run as run_experiment
from .shelf_comparison import ShelfComparisonRequest, run_shelf_comparison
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
        "description": "运行多方案对比模拟，支持刺激-真值物理隔离、双盲顺序对冲成对比较（counterbalanced_pairwise，12 人以内同人换位，更大面板在群内轮换）、有界均值早停、混合双通道门控（hybrid_gated）、0-100 精细打分（intent_score_0_100，打破单体 1-5 平局）、家电三维正交锚点包、VLM 读图、缓存与多模型评委团。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "experiment": {"type": "object", "description": "符合 ExperimentInput 结构的完整实验配置"},
                "evaluation_protocol": {
                    "type": "string",
                    "enum": ["monadic", "counterbalanced_pairwise"],
                    "description": "2 方案对比强烈推荐 counterbalanced_pairwise；2-8 方案独立打分使用 monadic（支持 intent_score_0_100 打破 1-5 刻度平局）。",
                },
                "scoring_mode": {"type": "string", "enum": ["auto", "ssr", "direct_likert", "hybrid_gated"]},
                "early_stopping": {"type": "boolean"},
                "isolate_ground_truth": {"type": "boolean"},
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
        "description": "按实验/SKU/时间严格分组留出训练业务模型，默认启用 Grouped OOF 无损概率校准、Cross-Conformal 预测区间、PairwiseDeltaGLM 小样本自适应路由与双塔级联 NetCVR 训练。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "import_sha256": {"type": "string"},
                "split": {"type": "string", "enum": ["experiment", "sku", "time"], "default": "experiment"},
                "calibration": {"type": "string", "enum": ["none", "both"], "default": "both"},
                "strategy": {"type": "string", "enum": ["oof_adaptive", "legacy_split"], "default": "oof_adaptive"},
                "target": {"type": "string", "enum": ["paid_rate", "net_paid_rate"], "default": "paid_rate"},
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
                "model_name": {"type": "string", "description": "如 pairwise_delta_glm_platt、cascaded_netcvr_platt、catboost_platt、logistic_platt 等"},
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
        "description": "将冻结预测包与真实投放结果表独立回流复算（含 Log Loss、ECE、ITT 口径毛/净转化率与每百人净贡献利润决策遗憾、对照差值与预注册复核）。",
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
    {
        "name": "trueintent_audit_stimulus_comprehension",
        "description": "输入 VisibleStimulus（文案+首屏图）与后台 GroundTruthLedger，执行真值隔离感知模拟并输出到手价误算率、价格乐观偏差、强制条件漏读清单与高退单风险预警。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "visible_stimulus": {"type": "object"},
                "ground_truth_ledger": {"type": "object"},
                "personas": {"type": "array", "items": {"type": "object"}},
                "provider": {"type": "object"},
                "seed": {"type": "integer", "default": 42},
                "cautious_prior": {"type": "boolean", "default": True},
            },
            "required": ["visible_stimulus", "ground_truth_ledger", "personas", "provider"],
        },
    },
    {
        "name": "trueintent_evaluate_pdp_sequence",
        "description": "输入商详页 2～10 个媒体槽位图像/视频关键帧序列，执行两阶段首屏留存门控模拟与相邻槽位视觉余弦冗余体检，输出槽位重排与素材增补建议。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "price_banner": {"type": "string", "default": ""},
                "category": {"type": "string", "default": "appliance"},
                "media_slots": {"type": "array", "items": {"type": "object"}},
                "personas": {"type": "array", "items": {"type": "object"}},
                "provider": {"type": "object"},
                "progressive_reveal": {"type": "boolean", "default": True},
                "redundancy_threshold": {"type": "number", "default": 0.88},
                "slot_embeddings": {"type": "object"},
                "seed": {"type": "integer", "default": 42},
            },
            "required": ["title", "media_slots"],
        },
    },
    {
        "name": "trueintent_ground_personas_from_logs",
        "description": "导入脱敏店铺会话漏斗分群统计与商详评论/客服高频痛点词表，过滤秒跳噪声并反演带连续行为参数与真实顾虑核验清单的分层消费者面板。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scenario": {"type": "string"},
                "session_clusters": {"type": "array", "items": {"type": "object"}},
                "pain_points": {"type": "array", "items": {"type": "object"}},
                "target_panel_size": {"type": "integer", "default": 12},
                "product_price": {"type": "number"},
                "seed": {"type": "integer", "default": 42},
            },
            "required": ["scenario", "session_clusters"],
        },
    },
    {
        "name": "trueintent_compare_shelf",
        "description": "竞品货架同屏比价模拟（2～6 款商品，屏蔽 is_self 标记并轮换货架位置防位置偏置），输出各自选择份额、\"暂不购买\"观望率、自家流失竞品归因、有效样本量（ESS）与货架位置偏置检验。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category_context": {"type": "string", "default": "电商搜索货架"},
                "items": {"type": "array", "items": {"type": "object"}},
                "personas": {"type": "array", "items": {"type": "object"}},
                "provider": {"type": "object"},
                "seed": {"type": "integer", "default": 42},
                "cautious_prior": {"type": "boolean", "default": True},
                "randomize_shelf_order": {"type": "boolean", "default": True},
            },
            "required": ["items", "personas", "provider"],
        },
    },
    {
        "name": "trueintent_scan_promo_compliance",
        "description": "促销体检。只传 copy_text 预览人群；offer_version=1 核对同款多档价，profile 三位依次是会员、已领券、已交旧，每组需独立实付。scan_version=2 扫公开文案。金额为人民币整数分。旧版使用 ground_truth_ledger，可选 AI 复核。",
        "inputSchema": {
            "type": "object",
            "$defs": {**ScanV2.model_json_schema()["$defs"], **OfferRequest.model_json_schema()["$defs"]},
            "anyOf": [
                {k:v for k,v in ScanV2.model_json_schema().items() if k!="$defs"},
                {k:v for k,v in OfferRequest.model_json_schema().items() if k!="$defs"},
                PricePreview.model_json_schema(),
                {"properties":{
                    "scan_version":{"const":1},
                    "visible_stimulus":{"type":"object"}, "ground_truth_ledger":{"type":"object"},
                    "run_llm_audit":{"type":"boolean","default":False},
                    "personas":{"type":"array","items":{"type":"object"}},
                    "provider":{"type":"object"},"seed":{"type":"integer","default":42},
                    "cautious_prior":{"type":"boolean","default":True},
                },"required":["visible_stimulus","ground_truth_ledger"]},
            ],
        },
    },
    {
        "name": "trueintent_test_concept_pricing",
        "description": "新品概念与定价试探引擎，支持三种模式：price_ladder（阶梯价格弹性与价格悬崖）、van_westendorp（4 问心理价格带 PMC-PME/OPP/IDP）与 concept_compare（2～6 个新品概念横评）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["price_ladder", "van_westendorp", "concept_compare"], "default": "price_ladder"},
                "concept_title": {"type": "string"},
                "concept_description": {"type": "string"},
                "core_benefits": {"type": "array", "items": {"type": "string"}},
                "price_points": {"type": "array", "items": {"type": "number"}},
                "concepts": {"type": "array", "items": {"type": "object"}},
                "personas": {"type": "array", "items": {"type": "object"}},
                "provider": {"type": "object"},
                "anchor_version": {"type": "string", "default": "zh-v0.2"},
                "seed": {"type": "integer", "default": 42},
                "cautious_prior": {"type": "boolean", "default": True},
            },
            "required": ["personas", "provider"],
        },
    },
    {
        "name": "trueintent_prepare_host_judging",
        "description": "【零本地模型 / 零 API Key 宿主代评 · 第一步】生成物理隔离、盲测伪装且顺位轮换的消费者评判任务包（支持 ab_compare、shelf_compare、concept_pricing、comprehension_audit、promo_compliance、followup_hesitant、journey_funnel；省略 personas 时自动离线生成分层画像；含本地截图时附带 image_paths）。不调用任何外部大模型接口。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scenario": {
                    "type": "string",
                    "enum": [
                        "ab_compare",
                        "shelf_compare",
                        "concept_pricing",
                        "comprehension_audit",
                        "promo_compliance",
                        "followup_hesitant",
                        "journey_funnel",
                    ],
                },
                "payload": {"type": "object", "description": "对应场景输入（无需填写 provider，可省略 personas）"},
                "persona_count": {"type": "integer", "minimum": 3, "maximum": 48, "default": 6},
                "host_model": {"type": "string", "default": "host-agent"},
                "seed": {"type": "integer", "default": 42},
            },
            "required": ["scenario", "payload"],
        },
    },
    {
        "name": "trueintent_aggregate_host_judging",
        "description": "【零本地模型 / 零 API Key 宿主代评 · 第二步】回传宿主智能体（如 Codex / Claude Code）对任务包的盲评 JSON 结果，交由 TrueIntent 引擎计算加权选择份额、Kish ESS、精确位置偏置检验、Van Westendorp 心理价带、App 链路逐轮防剧透漏斗与惜败归因。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "packet_id": {"type": "string"},
                "judgments": {
                    "description": "按 task_id 对应的宿主评判结果列表（[{\"task_id\": \"T001\", \"response\": {...}}]）或字典（{\"T001\": {...}}）",
                },
                "host_model": {"type": "string"},
                "save": {"type": "boolean", "default": True},
            },
            "required": ["packet_id", "judgments"],
        },
    },
    {
        "name": "trueintent_slice_long_screenshot",
        "description": "【移动端采集预处理 · 零大模型】读取本地手机滚动长截图文件路径，按手机屏占比与 12% 上下重叠自动切分为 2–12 张有序屏图并写入素材库，直接输出可直接用于 evaluate_app_journey / host_judging 的 material_id 列表。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "本地滚动长截图文件路径（PNG/JPEG/WebP）"},
                "target_aspect_ratio": {"type": "number", "default": 1.9, "minimum": 1.2, "maximum": 2.6},
                "overlap_ratio": {"type": "number", "default": 0.12, "minimum": 0.0, "maximum": 0.35},
                "max_slices": {"type": "integer", "default": 10, "minimum": 2, "maximum": 12},
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "trueintent_evaluate_app_journey",
        "description": "【App 购买链路排雷】模拟电商 App 多步交互购买过程（首屏→领券/国补→选SKU→结算实付），严格逐屏揭示防剧透，输出步级留存漏斗、心理价落差曲线、Kish ESS 与劝退原话（支持 VLM 读图或结合宿主代评）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "app_platform": {"type": "string", "enum": ["taobao", "tmall", "douyin", "pdd", "jd", "xiaohongshu", "other"], "default": "other"},
                "journey_name": {"type": "string"},
                "report_schema_version": {"type":"integer","enum":[1,2,3],"description":"v3 逐屏分析。steps[].quote_inputs 按角色 ID 或 * 传核价 v2 请求；condition_scope 按条件原文标明适用角色及最晚披露屏。"},
                "preflight_only": {"type":"boolean"},
                "host_mode": {"type":"boolean"},
                "steps": {"type": "array", "minItems": 1, "maxItems": 12},
                "ground_truth_ledger": {"type": "object"},
                "personas": {"type": "array", "minItems": 1, "maxItems": 100},
                "provider": {"type": "object"},
                "cautious_prior": {"type": "boolean", "default": True},
                "seed": {"type": "integer", "default": 42},
            },
            "required": ["steps", "personas"],
        },
    },
    {
        "name": "trueintent_compare_app_journeys",
        "description": "【跨平台双录屏 / 双链路 A/B 对比】让同一批模拟消费者分别走完两条 App 购买链路（如 抖音商城 vs 淘宝，或 旧版6步 vs 新版3步，各自独立 app_platform 与 ground_truth_ledger），输出终端留存差值、配对标准误（SE）、噪声带判定及各自劝退步对比。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "report_schema_version": {"type":"integer","enum":[1,2,3],"description":"v3 逐屏分析。steps[].quote_inputs 按角色 ID 或 * 传核价 v2 请求；condition_scope 按条件原文标明适用角色及最晚披露屏。"},
                "preflight_only": {"type":"boolean"},
                "target_step_id": {"type":"string"},
                "factor": {"type":"string"},
                "journey_a": {"type": "object", "description": "链路 A：{id, name, app_platform, steps, ground_truth_ledger?}"},
                "journey_b": {"type": "object", "description": "链路 B：{id, name, app_platform, steps, ground_truth_ledger?}"},
                "personas": {"type": "array", "minItems": 1, "maxItems": 100},
                "provider": {"type": "object"},
                "cautious_prior": {"type": "boolean", "default": True},
                "seed": {"type": "integer", "default": 42},
            },
            "required": ["journey_a", "journey_b", "personas"],
        },
    },
    *review_tools.TOOLS,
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


async def call_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any] | list:
    args = arguments or {}
    if name in review_tools.ACTIONS:
        return await review_tools.call(name, args)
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
        exp_payload = dict(args["experiment"])
        if "evaluation_protocol" in args:
            exp_payload["evaluation_protocol"] = args["evaluation_protocol"]
        if "early_stopping" in args:
            exp_payload["early_stopping"] = bool(args["early_stopping"])
        if "isolate_ground_truth" in args:
            exp_payload["isolate_ground_truth"] = bool(args["isolate_ground_truth"])
        if "scoring_mode" in args and isinstance(exp_payload.get("provider"), dict):
            exp_payload["provider"] = {**exp_payload["provider"], "scoring_mode": args["scoring_mode"]}
        experiment = ExperimentInput.model_validate(exp_payload)
        result = await run_experiment(experiment)
        if args.get("save", True):
            storage.save(result)
        return {
            "id": result["id"],
            "created_at": result["created_at"],
            "scoring_mode": result.get("scoring_mode"),
            "evaluation_protocol": result.get("evaluation_protocol", "monadic"),
            "summary": result["summary"],
            "ssr_diagnostics": result.get("ssr_diagnostics"),
            "pairwise_summary": result.get("pairwise_summary"),
            "early_stopping": result.get("early_stopping"),
            "comprehension_audit": result.get("comprehension_audit"),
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
            strategy=str(args.get("strategy", "oof_adaptive")),
            target=str(args.get("target", "paid_rate")),
        )
        return {
            "model_id": summary["id"],
            "split": summary["manifest"]["split"],
            "training_strategy": summary["manifest"].get("training_strategy", "legacy_split"),
            "target": summary["manifest"].get("target", "paid_rate"),
            "evaluation_status": summary["manifest"]["evaluation_status"],
            "sample_size_guardrail": summary["manifest"].get("sample_size_guardrail"),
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

    if name == "trueintent_audit_stimulus_comprehension":
        stimulus = VisibleStimulus.model_validate(args["visible_stimulus"])
        ledger = GroundTruthLedger.model_validate(args["ground_truth_ledger"])
        personas = [Persona.model_validate(p) for p in args["personas"]]
        provider = Provider.model_validate(args["provider"])
        return await run_stimulus_comprehension_audit(
            stimulus,
            ledger,
            personas,
            provider,
            seed=int(args.get("seed", 42)),
            cautious_prior=bool(args.get("cautious_prior", True)),
        )

    if name == "trueintent_evaluate_pdp_sequence":
        req = PdpSequenceRequest.model_validate(args)
        return await evaluate_pdp_sequence(req)

    if name == "trueintent_ground_personas_from_logs":
        req = PersonaGroundingRequest.model_validate(args)
        return ground_personas_from_logs(req)

    if name == "trueintent_compare_shelf":
        req = ShelfComparisonRequest.model_validate(args)
        return await run_shelf_comparison(req)

    if name == "trueintent_scan_promo_compliance":
        if "offer_version" in args or set(args) == {"copy_text"}:
            try:
                if "offer_version" in args:
                    return assess(args)
                return parse_offers(PricePreview.model_validate(args).copy_text)
            except ValidationError as exc:
                code = exc.errors()[0]["type"]
                raise ValueError(f"分人群核价输入无效（{code}），请核对商品、资格、金额与取证时间") from None
        if args.get("scan_version") == 2:
            return scan_v2(args)
        req = PromoComplianceRequest.model_validate(args)
        return await run_promo_compliance_scan(req)

    if name == "trueintent_test_concept_pricing":
        req = ConceptPricingRequest.model_validate(args)
        return await run_concept_pricing(req)

    if name == "trueintent_prepare_host_judging":
        req = HostPrepareRequest.model_validate(args)
        return await prepare_host_judging(req)

    if name == "trueintent_aggregate_host_judging":
        req = HostAggregateRequest.model_validate(args)
        return await aggregate_host_judging(req)

    if name == "trueintent_slice_long_screenshot":
        path = Path(str(args["file_path"]))
        if not path.is_file():
            raise ValueError(f"长截图文件不存在：{args['file_path']}")
        return mobile_ingest.slice_long_screenshot(
            path.read_bytes(),
            path.name,
            target_aspect_ratio=float(args.get("target_aspect_ratio", 1.9)),
            overlap_ratio=float(args.get("overlap_ratio", 0.12)),
            max_slices=int(args.get("max_slices", 10)),
        )

    if name == "trueintent_evaluate_app_journey":
        req = JourneyFunnelRequest.model_validate(args)
        if args.get("preflight_only"):
            return inspect_inputs(req,host=req.host_mode)[0]
        return await run_journey_funnel(req)

    if name == "trueintent_compare_app_journeys":
        req = JourneyCompareRequest.model_validate(args)
        if args.get("preflight_only"):
            return inspect_inputs(req,host=req.host_mode)[0]
        return await run_journey_compare(req)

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
