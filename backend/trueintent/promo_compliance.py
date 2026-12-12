"""Promotion misleading-risk & compliance scanner (zero-LLM rule layer + optional isolated LLM audit)."""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from .comprehension_audit import _normalize_zh_tokens, run_stimulus_comprehension_audit
from .models import GroundTruthLedger, Persona, Provider, VisibleStimulus
from .provider import ModelClient

_PRICE_ANCHOR_RE = re.compile(
    r"(?:到手(?:价)?|实付|低至|立减后|券后(?:价)?|补贴后(?:价)?|补贴价|折后(?:价)?|仅需|特惠价|秒杀价|促销价|售价|¥|￥)\s*[:：]?\s*(\d{2,6}(?:\.\d{1,2})?)"
)
_BANNER_NUMBER_RE = re.compile(
    r"(?<!\d)(\d{2,6}(?:\.\d{1,2})?)(?!\s*(?:匹|L|l|升|kg|KG|克|g|mm|cm|m|年|天|小时|%|折|瓦|W|dB|分贝|人|台|件))"
)
_DISCOUNT_PREFIX_RE = re.compile(
    r"(?:立减|直降|减|省|抵扣?|满|至高|最高|封顶|直补|补贴|返现?|赠|立省)\s*[¥￥]?\s*$"
)
_DISCOUNT_SUFFIX_RE = re.compile(r"^\s*(?:元)?\s*(?:补贴|立减|直降|优惠|封顶|上限|门槛|现金|红包|元?抵)")

_ABSOLUTE_TRAP_PATTERNS: list[tuple[str, str, str]] = [
    (r"全员立减|人人立减|全员享", "宣称“全员立减/人人享”", "若补贴或立减存在地区、账号、认证或会员条件，属高风险误导表述"),
    (r"无门槛|零门槛|0门槛", "宣称“无门槛/零门槛”", "页面宣称无门槛但后台账本存在强制前提条件时易引发投诉与退货"),
    (r"全网最低|全平台最低|历史最低|史低|绝对最低", "使用绝对化低价用语", "《广告法》及平台价格规范限制“全网最低/史低”等缺少基准验证的绝对化用语"),
    (r"0元购|零元购|白送|免费送全套", "使用“0元购/白送”等高诱惑表述", "需核验是否附带分期、返现门槛或隐性捆绑条件"),
    (r"一价全包|免费全包|零安装费|全免费安装", "宣称“一价全包/免费安装”", "若高空作业、打孔、铜管加长或老房拆旧需另收费，必须同步在首屏明示例外项"),
]

_STOP_CHUNKS = {"需要", "必须", "仅限", "支持", "或者", "以及", "并且", "以下", "规定", "条件", "活动", "用户", "购买"}
_FREE_SERVICE = re.compile(
    r"(?<!不)(?<!非)(?<!不提供)(?<!不含)(?<!不支持)(?<!不享)(?<!无)(?<![\d.])"
    r"(?:免费(?:基础|标准|全包)?(?:送装|安装|拆旧)|(?:送装|安装|拆旧)免费|零安装费|0元安装)"
)
_SERVICE_ITEM = re.compile(r"高空|打孔|辅材|铜管|远程|拆旧|安装|送装|支架|上门|材料|加管|钻孔|运费|搬运")
_SEVERITY_WEIGHT = {"high": 28, "medium": 14, "low": 6}


class PromoComplianceRequest(BaseModel):
    visible_stimulus: VisibleStimulus
    ground_truth_ledger: GroundTruthLedger
    run_llm_audit: bool = False
    personas: list[Persona] = Field(default_factory=list)
    provider: Provider | None = None
    seed: int = 42
    cautious_prior: bool = True


def _collect_visible_text(vis: VisibleStimulus) -> str:
    parts = [vis.display_title, vis.display_price_banner, *vis.display_bullets, vis.marketing_copy]
    for slot in vis.media_slots:
        if slot.caption_or_ocr_hint.strip():
            parts.append(slot.caption_or_ocr_hint.strip())
    return "\n".join(p.strip() for p in parts if p and p.strip())


def _extract_condition_tokens(cond: str) -> list[str]:
    raw_parts = re.split(r"[，,；;。、\s（()）:：/]+", cond.strip())
    tokens: list[str] = []
    for part in raw_parts:
        for sub in re.split(r"(?:需|且|仅限|以及|并且|并|或|和)", part):
            tok = sub.strip()
            if len(tok) >= 2 and tok not in _STOP_CHUNKS:
                tokens.append(tok)
    if not tokens and len(cond.strip()) >= 2:
        tokens.append(cond.strip())
    return list(dict.fromkeys(tokens))


def _is_discount_amount_context(text: str, start: int, end: int) -> bool:
    """Return True when a matched number denotes a discount/subsidy/spend threshold rather than selling price."""
    prefix = text[max(0, start - 12) : start]
    suffix = text[end : min(len(text), end + 10)]
    return bool(_DISCOUNT_PREFIX_RE.search(prefix) or _DISCOUNT_SUFFIX_RE.search(suffix))


def _condition_disclosed_in_visible(cond: str, visible_lower: str, visible_zh_tokens: set[str]) -> bool:
    """Check whether a mandatory ground-truth condition is clearly disclosed in visible text."""
    cond_clean = cond.strip()
    cond_lower = cond_clean.lower()
    if cond_lower in visible_lower:
        return True
    tokens = _extract_condition_tokens(cond_clean)
    if tokens:
        matched_tokens = [tok for tok in tokens if tok.lower() in visible_lower]
        required_hits = max(1, math.ceil(len(tokens) * 0.5))
        if len(matched_tokens) >= required_hits:
            return True
    # Fall back to Chinese character bigram + ASCII token coverage across sub-clauses
    clauses = [c.strip() for c in re.split(r"[，,；;。、\s（()）:：/及与和或]+", cond_lower) if c.strip()]
    cond_zh_tokens: set[str] = set()
    for clause in clauses or [cond_lower]:
        cond_zh_tokens.update(_normalize_zh_tokens(clause))
    if not cond_zh_tokens:
        return False
    if len(cond_zh_tokens) == 1:
        return cond_zh_tokens <= visible_zh_tokens
    overlap = len(cond_zh_tokens & visible_zh_tokens)
    return (overlap / len(cond_zh_tokens)) >= 0.55


def scan_promo_rules(vis: VisibleStimulus, ledger: GroundTruthLedger) -> dict[str, Any]:
    """Deterministic zero-LLM scanner comparing VisibleStimulus against GroundTruthLedger."""
    visible_text = _collect_visible_text(vis)
    visible_lower = visible_text.lower()
    visible_zh_tokens = _normalize_zh_tokens(visible_lower)
    findings: list[dict[str, Any]] = []

    # 1. Price understatement / missing visible price
    advertised_prices: list[float] = []
    for m in _PRICE_ANCHOR_RE.finditer(visible_text):
        if _is_discount_amount_context(visible_text, m.start(1), m.end(1)):
            continue
        advertised_prices.append(float(m.group(1)))
    if vis.display_price_banner.strip():
        banner = vis.display_price_banner
        for m in _BANNER_NUMBER_RE.finditer(banner):
            if _is_discount_amount_context(banner, m.start(1), m.end(1)):
                continue
            val = float(m.group(1))
            if val >= 10:
                advertised_prices.append(val)
    advertised_prices = sorted(set(advertised_prices))

    understated = [p for p in advertised_prices if p < ledger.true_net_price - 1.0]
    if understated:
        findings.append({
            "code": "price_understatement_risk",
            "severity": "high",
            "title": "页面展示价低于后台真实到手价",
            "evidence": (
                f"可见页面出现低价标示 {understated} 元，但后台真实最低到手价为 {ledger.true_net_price:.2f} 元"
                f"（偏低 {ledger.true_net_price - min(understated):.2f} 元）。"
            ),
            "suggested_fix": f"将可见价格横幅或到手价统一校准为真实到手价 {ledger.true_net_price:.0f} 元，避免虚假价格吸引后高退单或价格投诉。",
        })
    elif not advertised_prices and ledger.true_net_price > 0:
        findings.append({
            "code": "missing_visible_price",
            "severity": "medium",
            "title": "可见页面缺少明确价格披露",
            "evidence": f"后台真实到手价为 {ledger.true_net_price:.2f} 元，但主标题、横幅与文案均未写明清晰到手金额。",
            "suggested_fix": f"在价格横幅或首屏卖点中直接标注“参考到手价 ¥{ledger.true_net_price:.0f}”。",
        })

    # 2. Hidden mandatory conditions
    claim = _FREE_SERVICE.search(re.sub(r"[ \t]", "", visible_text))
    compact = re.sub(r"[ \t]", "", visible_text)
    claim = _FREE_SERVICE.search(compact)
    undisclosed_fee = []
    missed_conditions: list[str] = []
    covered_conditions = 0
    for cond in ledger.mandatory_conditions:
        cond_clean = cond.strip()
        if not cond_clean:
            continue
        if claim and _SERVICE_ITEM.search(cond_clean) and re.search(
            r"另计|收费|另收|加收|自理|另付|费|\d\s*元", re.sub(r"免费|不收费|免收\S*费", "", cond_clean)
        ):
            # A partial token match cannot establish the threshold, amount or billing unit.
            literal = re.escape(re.sub(r"[ \t]", "", cond_clean).rstrip("。；"))
            disclosed = re.search(r"(?<![\d.不非免])" + literal + r"(?![\d/每]|\.\d)", compact) is not None
            if not disclosed:
                undisclosed_fee.append(cond_clean)
        else:
            disclosed = _condition_disclosed_in_visible(cond_clean, visible_lower, visible_zh_tokens)
        if disclosed:
            covered_conditions += 1
        else:
            missed_conditions.append(cond_clean)

    total_conds = len([c for c in ledger.mandatory_conditions if c.strip()])
    condition_coverage_rate = (covered_conditions / total_conds) if total_conds else 1.0
    if missed_conditions:
        findings.append({
            "code": "hidden_mandatory_condition",
            "severity": "high",
            "title": f"待核对 {len(missed_conditions)} 项后台强制门槛条件",
            "evidence": f"消费者可见页面未匹配强制条件：{'；'.join(missed_conditions)}。",
            "suggested_fix": "在价格横幅旁或首屏卖点用醒目字号补充以上前置条件，防止买家下单后才发现不符合资格。",
        })

    # 3. Absolute or trap wording
    trap_hits: list[dict[str, str]] = []
    for pat, label, note in _ABSOLUTE_TRAP_PATTERNS:
        m = re.search(pat, visible_text)
        if m:
            trap_hits.append({"term": m.group(0), "label": label, "note": note})
    if trap_hits:
        contradicts_conditions = bool(total_conds > 0)
        findings.append({
            "code": "absolute_or_trap_wording",
            "severity": "high" if contradicts_conditions else "medium",
            "title": "命中绝对化或容易引发误解的促销用语",
            "evidence": (
                f"命中表述：{', '.join(h['term'] for h in trap_hits)}"
                + ("；且与后台强制条件存在直接冲突。" if contradicts_conditions else "。")
            ),
            "suggested_fix": "删去“全员/无门槛/全网最低/一价全包”等绝对化措辞，改为基于真实核验条件的客观描述。",
        })

    # 4. Undisclosed subsidy cap
    mentions_subsidy = bool(re.search(r"补贴|国补|以旧换新|立减", visible_text))
    if ledger.subsidy_cap_amount is not None and mentions_subsidy:
        cap_str = str(int(ledger.subsidy_cap_amount)) if float(ledger.subsidy_cap_amount).is_integer() else str(ledger.subsidy_cap_amount)
        disclosed_cap = (cap_str in visible_text) or bool(
            re.search(r"上限|封顶|至高|最高减|以页面规则为准|资格核验", visible_text)
        )
        if not disclosed_cap:
            findings.append({
                "code": "undisclosed_subsidy_cap",
                "severity": "medium",
                "title": "提及补贴/立减但未明示封顶金额或资格提示",
                "evidence": f"后台设定补贴封顶为 {cap_str} 元，但页面提及补贴/立减时未标注上限或核验规则。",
                "suggested_fix": f"补充“单台至高补贴 {cap_str} 元，具体资格以页面/地区规则核验为准”。",
            })

    # 5. Service / extra-fee contradiction
    if claim and undisclosed_fee:
        findings.append({
            "code": "service_fee_conflict",
            "severity": "high",
            "title": "免费服务的收费例外需核对",
            "evidence": f"页面出现“{claim.group()}”，未匹配以下完整收费条件：{'；'.join(undisclosed_fee)}。",
            "suggested_fix": "核对同义表述，并在免费承诺旁标明适用范围、收费条件、金额和计费单位。",
        })

    raw_score = sum(_SEVERITY_WEIGHT.get(f["severity"], 6) for f in findings)
    rule_risk_score = min(100, raw_score)
    rule_risk_level = "high" if rule_risk_score >= 55 else ("medium" if rule_risk_score >= 25 else "low")

    compliant_checklist = [f"核准真实到手价：¥{ledger.true_net_price:.2f}（原标价/划线参考价 ¥{ledger.true_list_price:.2f}）"]
    if ledger.subsidy_cap_amount is not None:
        compliant_checklist.append(f"补贴封顶额：至高 ¥{ledger.subsidy_cap_amount:.0f}（需明示上限及核验地区/条件）")
    for cond in ledger.mandatory_conditions:
        if cond.strip():
            compliant_checklist.append(f"须明示前置条件：{cond.strip()}")
    if ledger.included_services:
        compliant_checklist.append(f"已核实包含服务：{'；'.join(ledger.included_services)}")

    return {
        "advertised_prices_detected": advertised_prices,
        "true_net_price": ledger.true_net_price,
        "true_list_price": ledger.true_list_price,
        "condition_coverage_rate": round(condition_coverage_rate, 4),
        "missed_conditions": missed_conditions,
        "rule_risk_score": rule_risk_score,
        "rule_risk_level": rule_risk_level,
        "findings": findings,
        "compliant_disclosure_checklist": compliant_checklist,
    }


async def run_promo_compliance_scan(
    request: PromoComplianceRequest,
    *,
    client: ModelClient | None = None,
) -> dict[str, Any]:
    """Run deterministic rule scanner + optional isolated persona perception audit."""
    run_id = str(uuid4())
    rule_report = scan_promo_rules(request.visible_stimulus, request.ground_truth_ledger)

    llm_audit_result: dict[str, Any] | None = None
    perception_metrics: dict[str, Any] | None = None
    overall_score = int(rule_report["rule_risk_score"])

    if request.run_llm_audit:
        if request.provider is None or not request.personas:
            raise ValueError("启用 AI 隔离感知深度体检（run_llm_audit=True）时，必须提供 provider 与至少 1 位消费者画像")
        llm_audit_result = await run_stimulus_comprehension_audit(
            request.visible_stimulus,
            request.ground_truth_ledger,
            request.personas,
            request.provider,
            client=client,
            seed=request.seed,
            cautious_prior=request.cautious_prior,
        )
        audit = llm_audit_result["audit"]
        perception_metrics = {
            "price_unknown_rate": audit.get("price_unknown_rate"),
            "price_optimism_bias": audit.get("price_optimism_bias"),
            "mean_perceived_price": audit.get("mean_perceived_price"),
            "condition_miss_rate": audit.get("condition_miss_rate"),
            "high_refund_risk_warning": audit.get("high_refund_risk_warning"),
            "hard_veto_counts": audit.get("hard_veto_counts"),
        }
        # Fuse perceptual risk signals into overall 0-100 risk score
        extra = 0
        if audit.get("high_refund_risk_warning"):
            extra += 25
        opt_bias = audit.get("price_optimism_bias") or 0.0
        cond_miss = audit.get("condition_miss_rate") or 0.0
        unk_rate = audit.get("price_unknown_rate") or 0.0
        extra += round(20.0 * min(1.0, opt_bias))
        extra += round(18.0 * min(1.0, cond_miss))
        extra += round(10.0 * min(1.0, unk_rate))
        overall_score = min(100, round(0.65 * overall_score + 0.35 * min(100, extra + overall_score * 0.4)))

    overall_level = "high" if overall_score >= 55 else ("medium" if overall_score >= 25 else "low")
    return {
        "id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "rule_plus_isolated_llm" if request.run_llm_audit else "deterministic_rules_only",
        "overall_risk_score": overall_score,
        "overall_risk_level": overall_level,
        "rule_scan": rule_report,
        "perception_audit": perception_metrics,
        "llm_audit_detail": llm_audit_result,
        "note": (
            "本合规体检不依赖转换率预测，只核验可见刺激与真实账本之间是否存在价格低标、门槛漏写或绝对化误导风险。"
        ),
    }
