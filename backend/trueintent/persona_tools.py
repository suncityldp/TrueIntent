"""Persona factory, logical consistency validator, and targeted What-if follow-up."""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import BaseModel, Field

from . import storage
from .models import Persona, Provider, SimulationResponse
from .provider import ModelClient
from .ssr import anchor_sets_for, score
from .uncertainty import kish_effective_sample_size


_LOW_BUDGET_TEXT_CUES = ("极度缺钱", "预算极低", "百元以内", "越便宜越好", "只买最便宜", "省钱第一", "预算紧张")
_HIGH_SPEND_TEXT_CUES = ("不在乎价格", "不差钱", "只买顶配", "预算充足", "预算不限", "高端旗舰", "只买进口顶配")

_ACTION_SCORE_FALLBACK = {
    "退出": 1.2,
    "等待": 2.1,
    "比价": 2.7,
    "继续了解": 3.0,
    "点击": 3.2,
    "加购": 4.0,
    "结算": 4.8,
}


class PersonaValidateRequest(BaseModel):
    personas: list[Persona] = Field(min_length=1, max_length=100)
    product_price: float | None = Field(default=None, ge=0)


class PersonaGenerateRequest(BaseModel):
    scenario: str = Field(min_length=2, max_length=500)
    count: int = Field(default=6, ge=3, le=48)
    product_price: float | None = Field(default=None, ge=0)
    use_llm: bool = True
    provider: Provider | None = None


class FollowupRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    provider: Provider
    variant_id: str | None = None
    persona_ids: list[str] | None = None
    max_personas: int = Field(default=5, ge=1, le=20)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", text or "").strip().lower()


def validate_personas(personas: list[Persona], product_price: float | None = None) -> dict:
    """Audit a synthetic consumer panel for contradictions, duplicates, and diversity."""
    issues: list[dict] = []
    penalty = 0

    budgets = [float(p.budget) for p in personas]
    weights = [float(p.weight) for p in personas]
    segments = [p.segment.strip() for p in personas]
    unique_segments = sorted(set(segments))
    kish_ess = kish_effective_sample_size(weights)

    # 1. Per-persona logical consistency & richness checks
    for p in personas:
        combined = f"{p.segment} {p.need} {p.concern}"
        has_high_spend = any(cue in combined for cue in _HIGH_SPEND_TEXT_CUES)
        has_low_budget = any(cue in combined for cue in _LOW_BUDGET_TEXT_CUES)
        if has_high_spend and has_low_budget:
            issues.append({
                "severity": "error",
                "persona_id": p.id,
                "code": "self_contradictory_price_stance",
                "message": f"画像 {p.id}（{p.segment}）同时包含“高预算/不差钱”与“极度省钱/预算紧张”的矛盾描述。",
                "suggestion": "拆分为两个独立画像，或统一价格立场。",
            })
            penalty += 15
        if product_price is not None and product_price > 0:
            if has_high_spend and p.budget < product_price * 0.7:
                issues.append({
                    "severity": "error",
                    "persona_id": p.id,
                    "code": "budget_text_mismatch",
                    "message": f"画像 {p.id}（{p.segment}）文本声称不在乎价格/预算充足，但预算 ¥{p.budget:.0f} 明显低于商品价 ¥{product_price:.0f}。",
                    "suggestion": f"将预算上调至 ¥{round(product_price * 1.4)} 以上，或修改文本描述。",
                })
                penalty += 12
            if has_low_budget and p.budget > product_price * 2.0 and p.budget >= 2000:
                issues.append({
                    "severity": "warning",
                    "persona_id": p.id,
                    "code": "budget_higher_than_frugal_cue",
                    "message": f"画像 {p.id}（{p.segment}）强调极度省钱，但设定预算 ¥{p.budget:.0f} 远高于商品价 ¥{product_price:.0f}。",
                    "suggestion": "核对预算上限是否贴合该人群真实心理价位。",
                })
                penalty += 6
        if len(p.need.strip()) < 6:
            issues.append({
                "severity": "warning",
                "persona_id": p.id,
                "code": "thin_need_description",
                "message": f"画像 {p.id} 的核心需求过短（“{p.need}”），模型易输出泛化客套话。",
                "suggestion": "补充具体使用场景或触发动机（如“租房过渡、担心拆装麻烦”）。",
            })
            penalty += 5
        if not p.concern.strip():
            issues.append({
                "severity": "warning",
                "persona_id": p.id,
                "code": "missing_concern",
                "message": f"画像 {p.id} 未填写核心顾虑，模拟易偏向盲目好评。",
                "suggestion": "至少补充 1 条明确阻力（价格、售后、效果、信任或上手成本）。",
            })
            penalty += 6

    # 2. Duplicate / near-duplicate detection
    duplicate_pairs = 0
    signatures: dict[str, str] = {}
    for p in personas:
        sig = f"{_normalize_text(p.segment)}|{_normalize_text(p.need)}|{_normalize_text(p.concern)}"
        if sig in signatures:
            duplicate_pairs += 1
            issues.append({
                "severity": "error",
                "persona_id": p.id,
                "code": "duplicate_persona",
                "message": f"画像 {p.id} 与 {signatures[sig]} 的人群/需求/顾虑高度重复，会虚增样本量。",
                "suggestion": "改为差异化场景、预算或顾虑维度，或直接去重并用 weight 表达占比。",
            })
            penalty += 12
        else:
            signatures[sig] = p.id

    # 3. Panel-level diversity & budget tension
    if len(personas) >= 3 and len(unique_segments) < 2:
        issues.append({
            "severity": "warning",
            "persona_id": None,
            "code": "single_segment_panel",
            "message": f"当前 {len(personas)} 个画像全部属于同一分群（{unique_segments[0]}），缺乏对照视角。",
            "suggestion": "建议至少覆盖刚需、价格敏感、品质升级或观望对比等 3 类以上分群。",
        })
        penalty += 10

    if len(personas) >= 3 and max(budgets) == min(budgets):
        issues.append({
            "severity": "warning",
            "persona_id": None,
            "code": "zero_budget_variance",
            "message": f"所有画像预算完全相同（均为 ¥{budgets[0]:.0f}），无法检验价格/优惠分层反应。",
            "suggestion": "设置低/中/高三档预算梯度，形成跨预算价格张力。",
        })
        penalty += 10

    if product_price is not None and product_price > 0 and len(personas) >= 3:
        below = sum(b < product_price for b in budgets)
        above = sum(b >= product_price for b in budgets)
        if below == 0:
            issues.append({
                "severity": "warning",
                "persona_id": None,
                "code": "no_budget_constrained_personas",
                "message": f"全部画像预算均高于商品到手价（¥{product_price:.0f}），缺乏价格敏感阻力测试。",
                "suggestion": "建议至少加入 20%~35% 预算略低于商品价的人群，检验降价/分期/赠品敏感度。",
            })
            penalty += 8
        elif above == 0:
            issues.append({
                "severity": "warning",
                "persona_id": None,
                "code": "all_under_budget",
                "message": f"全部画像预算均低于商品到手价（¥{product_price:.0f}），模拟结果可能整体偏低。",
                "suggestion": "补充预算充足的核心目标客群以评估真实卖点拉动力。",
            })
            penalty += 8

    if len(personas) >= 3 and kish_ess / len(personas) < 0.5:
        issues.append({
            "severity": "warning",
            "persona_id": None,
            "code": "concentrated_weights",
            "message": f"权重过于集中在少数画像（Kish 有效样本仅 {kish_ess:.1f}/{len(personas)}），方差会被显著放大。",
            "suggestion": "扩充高权重人群的细分画像数量，而非单靠极高权重放大单个样本。",
        })
        penalty += 8

    health_score = max(0, min(100, 100 - penalty))
    has_errors = any(item["severity"] == "error" for item in issues)
    status = "high_risk" if (has_errors or health_score < 60) else ("needs_attention" if issues else "healthy")
    return {
        "health_score": health_score,
        "status": status,
        "issue_count": len(issues),
        "issues": issues,
        "metrics": {
            "persona_count": len(personas),
            "unique_segments": len(unique_segments),
            "budget_min": min(budgets),
            "budget_max": max(budgets),
            "kish_effective_sample_size": round(kish_ess, 2),
            "duplicate_pairs": duplicate_pairs,
        },
    }


def _infer_price_from_scenario(scenario: str, product_price: float | None) -> float:
    if product_price is not None and product_price > 0:
        return float(product_price)
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:元|块|rmb|¥)", scenario, flags=re.IGNORECASE)
    if match:
        val = float(match.group(1))
        if val > 0:
            return val
    return 199.0


def _industry_archetypes(scenario: str) -> tuple[str, list[dict]]:
    text = scenario.lower()
    if any(k in text for k in ("猫", "狗", "宠物", "猫粮", "狗粮")):
        return "pet", [
            {"segment": "成分党铲屎官", "need": "给自家主子挑高蛋白无谷口粮，避免软便和泪痕", "concern": "配料表真实性、检测报告与换粮过渡风险", "budget_mult": 1.35, "tier": "中产一二线", "price_sens": "低"},
            {"segment": "多猫精算党", "need": "家里多只宠物消耗大，希望单斤性价比高且稳定不断货", "concern": "大包装实付单价、保质期与复购优惠", "budget_mult": 0.78, "tier": "二三线", "price_sens": "高"},
            {"segment": "新手养宠小白", "need": "刚领养宠物没经验，想买大牌口碑款少踩坑", "concern": "适口性、不吃包退服务与喂食指南是否清晰", "budget_mult": 1.05, "tier": "新一线", "price_sens": "中"},
            {"segment": "挑食救急党", "need": "宠物最近厌食挑嘴，急需换一款高适口性产品试吃", "concern": "有没有试吃装、拆袋不吃能否退换", "budget_mult": 1.15, "tier": "一二线", "price_sens": "中"},
            {"segment": "学生/租房预算党", "need": "控制每月养宠开支，在安全底线内找平替", "concern": "到手总价是否超预算、是否有隐形运费", "budget_mult": 0.65, "tier": "高校/下沉", "price_sens": "极高"},
            {"segment": "品质进阶老客", "need": "愿意为美毛护肠功能性配方付费升级", "concern": "核心营养指标对比与老客长期口碑", "budget_mult": 1.65, "tier": "一线", "price_sens": "低"},
        ]
    if any(k in text for k in ("saas", "软件", "工具", "ai", "插件", "会员", "订阅", "app", "办公")):
        return "saas", [
            {"segment": "个人效率极客", "need": "每天高频处理文档/工作流，想立刻省下重复劳动时间", "concern": "真实提效幅度、上手学习成本与导出兼容性", "budget_mult": 1.3, "tier": "一二线白领", "price_sens": "中"},
            {"segment": "小团队负责人", "need": "给 5~15 人团队统一工具提升协作与交付一致性", "concern": "按人头收费总成本、权限数据安全与发票报销", "budget_mult": 1.8, "tier": "中小企业", "price_sens": "低"},
            {"segment": "白嫖观望试用党", "need": "已有免费替代方案，只在不花钱或极低门槛下尝鲜", "concern": "有没有免费额度、取消订阅是否麻烦", "budget_mult": 0.55, "tier": "通用用户", "price_sens": "极高"},
            {"segment": "隐私与本地优先派", "need": "需要处理敏感业务数据，重视本地运行或数据不留存承诺", "concern": "数据隐私条款、是否强制绑定云端账号", "budget_mult": 1.4, "tier": "技术/法务", "price_sens": "低"},
            {"segment": "价格敏感自由职业者", "need": "接单副业需要工具提速，但严格控制每月固定订阅支出", "concern": "订阅制是否变相涨价、能否按次或买断", "budget_mult": 0.8, "tier": "独立从业者", "price_sens": "高"},
            {"segment": "痛点刚需急救者", "need": "手头项目马上截止，急需立刻解决当前卡点", "concern": "能否 5 分钟见效、客服响应与失败兜底", "budget_mult": 1.15, "tier": "职场人士", "price_sens": "中"},
        ]
    if any(k in text for k in ("小红书", "公众号", "b站", "视频", "文章", "标题", "笔记", "封面", "内容")):
        return "content", [
            {"segment": "通勤碎片刷手机路人", "need": "地铁上随手划信息流，只会被强好奇心或直接利益点吸引", "concern": "标题太长看不懂、像硬广或标题党浪费时间", "budget_mult": 1.0, "tier": "泛流量", "price_sens": "中"},
            {"segment": "带着问题搜攻略的工具人", "need": "正在做具体决策，想立刻找到可抄作业的实测干货", "concern": "有没有真实数据和避坑结论、是不是水文", "budget_mult": 1.2, "tier": "精准搜索", "price_sens": "中"},
            {"segment": "反感软广的挑剔老读者", "need": "看多了营销号，只愿意点开真诚复盘或有独家视角的分享", "concern": "话术夸张吹牛、结尾强行带货", "budget_mult": 1.3, "tier": "高活跃粉丝", "price_sens": "低"},
            {"segment": "同行与从业者", "need": "关注行业新做法和可复用的案例数据", "concern": "方法论是否扎实、有无可核验细节", "budget_mult": 1.5, "tier": "垂直行业", "price_sens": "低"},
            {"segment": "轻度兴趣围观者", "need": "对主题有一点兴趣但非刚需，容易被直观对比吸引", "concern": "门槛太高看不懂、专业术语太多", "budget_mult": 0.8, "tier": "泛兴趣", "price_sens": "高"},
            {"segment": "省钱避坑型读者", "need": "最怕花冤枉钱，偏爱真实踩雷与省钱对比内容", "concern": "是否藏着隐形门槛、信息够不够实在", "budget_mult": 0.7, "tier": "价格敏感", "price_sens": "极高"},
        ]
    if any(k in text for k in ("简历", "求职", "面试", "套磁", "岗位", "招聘", "jd")):
        return "recruiting", [
            {"segment": "3 秒速筛招聘 HR", "need": "每天看上百份简历，快速筛选学历/年限/核心关键词达标者", "concern": "重点不突出、排版杂乱、与岗位硬门槛不符", "budget_mult": 1.0, "tier": "大厂/成长型", "price_sens": "中"},
            {"segment": "业务直属主管", "need": "找进组就能扛项目、真正解决业务指标的靠谱战友", "concern": "只写职责没写量化结果、项目含金量模糊", "budget_mult": 1.3, "tier": "一线业务线", "price_sens": "低"},
            {"segment": "抠细节的技术/专业面试官", "need": "核查候选人真实深度，过滤包装过度和简历注水者", "concern": "夸大个人贡献、技术栈堆砌但缺底层证据", "budget_mult": 1.2, "tier": "核心研发/专业岗", "price_sens": "低"},
            {"segment": "看重潜力的创业团队负责人", "need": "招自驱力强、能跨边界补位的高性价比人才", "concern": "太死板、期望薪资与实战产出不匹配", "budget_mult": 0.8, "tier": "初创团队", "price_sens": "高"},
            {"segment": "跨部门协作评审人", "need": "评估沟通清晰度、结构化表达与推进落地能力", "concern": "表达晦涩、看不出跨团队拿结果的经历", "budget_mult": 1.1, "tier": "中大型企业", "price_sens": "中"},
            {"segment": "偏谨慎的风控/背调视角", "need": "排查时间断层、表述矛盾或难以核实的业绩宣称", "concern": "数据缺乏口径说明、经历衔接存疑", "budget_mult": 0.9, "tier": "规范企业", "price_sens": "中"},
        ]
    return "general", [
        {"segment": "刚需立刻决策派", "need": f"近期明确需要「{scenario[:24]}」相关方案，希望省心选对", "concern": "核心性能是否达标、交付与售后是否靠谱", "budget_mult": 1.2, "tier": "一二线", "price_sens": "中"},
        {"segment": "精打细算价格敏感党", "need": f"对「{scenario[:24]}」有需求，但严格控制预算并货比三家", "concern": "最终到手价、隐藏收费与性价比是否划得来", "budget_mult": 0.72, "tier": "二三线", "price_sens": "极高"},
        {"segment": "品质升级体验派", "need": f"愿意为更好的体验与省心服务升级选择「{scenario[:24]}」", "concern": "真实口碑、细节品质与长期耐用/保障", "budget_mult": 1.6, "tier": "一线高客单", "price_sens": "低"},
        {"segment": "怕踩坑谨慎调研党", "need": f"计划入手「{scenario[:24]}」，习惯先看差评和实测再下手", "concern": "夸大宣传、参数不透明与退换货门槛", "budget_mult": 1.05, "tier": "新一线", "price_sens": "中"},
        {"segment": "观望比价轻需求", "need": f"对「{scenario[:24]}」有兴趣但不急，遇到超预期亮点才考虑", "concern": "现在入手的理由不够强、担心买完降价或闲置", "budget_mult": 0.85, "tier": "通用客群", "price_sens": "高"},
        {"segment": "送礼/家庭决策派", "need": f"为家人或他人挑选「{scenario[:24]}」，兼顾体面、安全与易用", "concern": "品牌信任度、包装/服务保障与售后省心度", "budget_mult": 1.35, "tier": "家庭用户", "price_sens": "中"},
    ]


def _synthesize_offline_personas(scenario: str, count: int, base_price: float) -> tuple[str, list[Persona]]:
    domain, templates = _industry_archetypes(scenario)
    sub_modifiers = [
        ("优先看真实评价与履约保障", 0.96),
        ("习惯和头部竞品逐项对比参数", 1.04),
        ("近期遇到痛点触发，决策节奏偏快", 1.08),
        ("担心隐性收费与退换麻烦，态度偏谨慎", 0.90),
    ]
    personas: list[Persona] = []
    for idx in range(count):
        base = templates[idx % len(templates)]
        round_idx = idx // len(templates)
        mod_text, mod_mult = sub_modifiers[round_idx % len(sub_modifiers)]
        budget = max(10.0, round(base_price * base["budget_mult"] * (mod_mult if round_idx > 0 else 1.0), 0))
        need = base["need"] if round_idx == 0 else f"{base['need']}（细分视角：{mod_text}）"
        concern = base["concern"] if round_idx == 0 else f"{base['concern']}；同时特别在意{mod_text}"
        personas.append(Persona(
            id=f"g{idx + 1}",
            segment=base["segment"],
            need=need,
            budget=budget,
            concern=concern,
            weight=1.0,
            provenance=f"行业分层生成（{domain}·离线规则）",
            attributes={"city_tier": base["tier"], "price_sensitivity": base["price_sens"], "domain": domain},
        ))
    return domain, personas


async def generate_personas(
    scenario: str,
    count: int = 6,
    product_price: float | None = None,
    provider: Provider | None = None,
    *,
    use_llm: bool = True,
    client: ModelClient | None = None,
) -> dict:
    """Generate a stratified, validated persona panel via LLM or fast offline templates."""
    base_price = _infer_price_from_scenario(scenario, product_price)
    if use_llm and (client is not None or (provider is not None and provider.chat_model.strip())):
        system = (
            "你是资深的市场调研分层抽样专家。请根据用户给定的商品/业务场景生成互不雷同、预算分层清晰、顾虑真实的中文受访者画像。"
            "只返回 JSON 对象：{\"personas\": [{\"id\": \"g1\", \"segment\": \"...\", \"need\": \"...\", \"budget\": 200, \"concern\": \"...\", \"weight\": 1.0, \"attributes\": {\"price_sensitivity\": \"高/中/低\"}}]}。"
            "要求：1) 必须覆盖至少 3 个不同分群；2) 预算必须覆盖低于参考价、接近参考价与高于参考价三档；3) 严禁出现预算极低却写不在乎价格等逻辑矛盾；4) 每条 concern 必须写明具体阻力。"
        )
        user = json.dumps({
            "目标场景": scenario,
            "参考价格": base_price,
            "生成数量": count,
        }, ensure_ascii=False)
        owned = client is None
        if owned:
            assert provider is not None
            client = ModelClient(provider)
        try:
            parsed, raw, cache_hit = await client.chat_json_raw(system, user, cache_namespace="persona-factory")
            items = parsed.get("personas") if isinstance(parsed, dict) else parsed
            if not isinstance(items, list) or len(items) < 1:
                raise ValueError("模型未返回有效 personas 数组")
            generated: list[Persona] = []
            for idx, item in enumerate(items[:count]):
                if not isinstance(item, dict):
                    continue
                generated.append(Persona(
                    id=f"g{idx + 1}",
                    segment=str(item.get("segment") or f"细分人群{idx + 1}").strip(),
                    need=str(item.get("need") or f"正在评估{scenario}").strip(),
                    budget=max(0.0, float(item.get("budget", base_price))),
                    concern=str(item.get("concern") or "价格与实际效果是否匹配").strip(),
                    weight=max(0.1, float(item.get("weight", 1.0))),
                    provenance="AI 分层生成（待人工复核）",
                    attributes={str(k): str(v) for k, v in (item.get("attributes") or {}).items()} if isinstance(item.get("attributes"), dict) else {},
                ))
            if not generated:
                raise ValueError("模型生成的画像列表为空")
            validation = validate_personas(generated, product_price=base_price)
            return {
                "source": "llm",
                "model_id": provider.chat_model if provider else "custom_client",
                "cache_hit": cache_hit,
                "reference_price": base_price,
                "personas": [p.model_dump() for p in generated],
                "validation": validation,
                "usage": raw.get("usage") if isinstance(raw, dict) else None,
            }
        finally:
            if owned:
                await client.client.aclose()

    domain, generated = _synthesize_offline_personas(scenario, count, base_price)
    validation = validate_personas(generated, product_price=base_price)
    return {
        "source": "offline_template",
        "domain": domain,
        "reference_price": base_price,
        "personas": [p.model_dump() for p in generated],
        "validation": validation,
    }


FOLLOWUP_SYSTEM = (
    "你是刚刚参与过营销方案评估的中国消费者。现在商家/作者针对你之前的顾虑提出了新的补充承诺或假设条件。"
    "请结合你原有的画像、预算、上一轮态度以及这条新条件，诚实表达你现在的态度变化（如果依然不打动你，请直说为什么，不要盲目讨好）。"
    "只返回 JSON 对象，字段为 natural_response、selected_action、recognized_benefits、misunderstood_benefits、purchase_motives、purchase_barriers、additional_information_needed。"
    "selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。"
)


async def run_followup(
    experiment_result: dict,
    question: str,
    provider: Provider,
    *,
    variant_id: str | None = None,
    persona_ids: list[str] | None = None,
    max_personas: int = 5,
    client: ModelClient | None = None,
    save: bool = True,
) -> dict:
    """Run a 1-round targeted What-if follow-up on hesitant or selected personas."""
    variants = experiment_result.get("input", {}).get("variants", [])
    if not variants:
        raise ValueError("实验缺少方案信息")
    target_variant_id = variant_id or variants[0]["id"]
    target_variant = next((v for v in variants if v["id"] == target_variant_id), None)
    if target_variant is None:
        raise ValueError(f"方案 {target_variant_id} 不属于该实验")

    personas_by_id = {p["id"]: p for p in experiment_result.get("input", {}).get("personas", [])}
    ok_records = [
        r for r in experiment_result.get("records", [])
        if r.get("status") == "ok" and r.get("variant_id") == target_variant_id and r.get("persona_id") in personas_by_id
    ]
    if not ok_records:
        raise ValueError(f"方案 {target_variant_id} 没有可用于追问的有效消费者记录")

    if persona_ids:
        wanted = set(persona_ids)
        selected_records = [r for r in ok_records if r["persona_id"] in wanted][:max_personas]
        if not selected_records:
            raise ValueError("指定的画像 ID 在该方案下无有效记录")
    else:
        # Automatically pick the most hesitant / lowest-scoring personas
        selected_records = sorted(
            ok_records,
            key=lambda r: (
                r.get("ssr", {}).get("expected_intent_score", 3.0),
                0 if (r.get("response", {}).get("selected_action") in {"退出", "等待", "比价"}) else 1,
            ),
        )[:max_personas]

    product_facts = dict(experiment_result["input"]["product"])
    if target_variant.get("offer"):
        product_facts.update(target_variant["offer"])

    owned = client is None
    if owned:
        client = ModelClient(provider)

    async def probe_one(prev_record: dict) -> dict:
        persona = personas_by_id[prev_record["persona_id"]]
        prev_resp = prev_record.get("response", {})
        prompt = json.dumps({
            "你的画像": {k: v for k, v in persona.items() if k not in {"weight", "provenance"}},
            "商品事实": product_facts,
            "上一轮看到的方案": target_variant.get("copy", ""),
            "你上一轮的反馈": prev_resp.get("natural_response", ""),
            "你上一轮的动作": prev_resp.get("selected_action", ""),
            "你上一轮提到的顾虑": prev_resp.get("purchase_barriers", []),
            "本次新增假设或追问条件": question,
        }, ensure_ascii=False)
        started = time.perf_counter()
        if hasattr(client, "chat_with_meta"):
            response, raw, cache_hit = await client.chat_with_meta(FOLLOWUP_SYSTEM, prompt)
        else:
            response, raw = await client.chat(FOLLOWUP_SYSTEM, prompt)
            cache_hit = False
        return {
            "persona_id": prev_record["persona_id"],
            "segment": persona.get("segment", ""),
            "previous_score": prev_record.get("ssr", {}).get("expected_intent_score"),
            "previous_action": prev_resp.get("selected_action"),
            "previous_barriers": prev_resp.get("purchase_barriers", []),
            "followup_response": response.model_dump(),
            "cache_hit": cache_hit,
            "latency_seconds": round(time.perf_counter() - started, 3),
            "usage": raw.get("usage") if isinstance(raw, dict) else None,
        }

    try:
        items: list[dict] = []
        batch_size = max(1, provider.max_concurrency)
        for start in range(0, len(selected_records), batch_size):
            batch = selected_records[start:start + batch_size]
            results = await asyncio.gather(*(probe_one(rec) for rec in batch))
            items.extend(results)

        anchor_version = experiment_result.get("input", {}).get("anchor_version", "zh-v0.1")
        ssr_temperature = float(experiment_result.get("input", {}).get("ssr_temperature", 1.0))
        anchor_vectors = experiment_result.get("anchor_vectors") or []
        scoring_mode = "ssr"
        try:
            texts = [item["followup_response"]["natural_response"] for item in items]
            if anchor_vectors:
                vectors = await client.embed(texts)
            else:
                anchor_sets = anchor_sets_for(anchor_version)
                all_vectors = await client.embed(texts + [a for s in anchor_sets for a in s])
                vectors = all_vectors[:len(texts)]
                anchor_vectors = [all_vectors[len(texts) + i * 5:len(texts) + (i + 1) * 5] for i in range(len(anchor_sets))]
            for item, vec in zip(items, vectors):
                scored = score(vec, anchor_vectors, temperature=ssr_temperature, anchor_set_version=anchor_version)
                item["followup_score"] = round(scored["expected_intent_score"], 4)
                item["followup_distribution"] = scored["intent_distribution"]
        except Exception:
            scoring_mode = "action_fallback"
            for item in items:
                action = item["followup_response"]["selected_action"]
                item["followup_score"] = _ACTION_SCORE_FALLBACK.get(action, 3.0)

        deltas = []
        converted_count = 0
        for item in items:
            prev_s = item.get("previous_score")
            new_s = item.get("followup_score")
            delta = round(float(new_s) - float(prev_s), 4) if (prev_s is not None and new_s is not None) else None
            item["delta"] = delta
            if delta is not None:
                deltas.append(delta)
            prev_act = item.get("previous_action")
            new_act = item["followup_response"]["selected_action"]
            became_positive = (prev_act not in {"加购", "结算"} and new_act in {"加购", "结算"}) or (delta is not None and delta >= 0.35)
            item["reconsidered"] = bool(became_positive)
            if became_positive:
                converted_count += 1

        record = {
            "id": str(uuid4()),
            "experiment_id": experiment_result["id"],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "variant_id": target_variant_id,
            "variant_name": target_variant.get("name", target_variant_id),
            "question": question,
            "chat_model": provider.chat_model,
            "scoring_mode": scoring_mode,
            "probed_count": len(items),
            "reconsidered_count": converted_count,
            "mean_delta": round(sum(deltas) / len(deltas), 4) if deltas else None,
            "items": items,
        }
        if save:
            storage.save_followup(record)
        return record
    finally:
        if owned:
            await client.client.aclose()
