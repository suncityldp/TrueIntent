"""Source-aware, text-only audit. Client flags cannot promote a captured claim to evidence."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    model_validator,
)

from .models import VisibleStimulus
from .promo_compliance import (
    _ABSOLUTE_TRAP_PATTERNS,
    _FREE_SERVICE,
    _collect_visible_text,
    condition_check,
)

Fen = Annotated[int, Field(strict=True, ge=0, le=9_007_199_254_740_991)]
Positive = Annotated[int, Field(strict=True, gt=0)]
Ref = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^?#\r\n]+$")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Scope(Record):
    platform: Ref | None = None
    shop: Ref | None = None
    product_id: Ref | None = None
    sku_id: Ref | None = None
    specs: Ref | None = None
    quantity: Positive | None = None
    region: Ref | None = None
    channel: Ref | None = None
    eligibility: Ref | None = None
    service: Ref | None = None
    currency: Literal["CNY"] = "CNY"
    period: Ref | None = None

    def complete(self):
        return all(
            str(v).lower()
            not in {"unknown", "未知", "待确认", "*", "none", "null", "?"}
            for v in self.model_dump().values()
        )


class Evidence(Record):
    scope: Scope
    source_kind: Literal[
        "page_capture",
        "local_ocr",
        "manual_transcription",
        "merchant_rule",
        "verified_checkout",
        "verified_receipt",
        "settlement_event",
        "model_estimate",
        "synthetic",
    ]
    source_ref: Ref
    original_source_ref: Ref | None = None
    evidence_id: Ref
    observed_at: AwareDatetime
    valid_until: AwareDatetime | None = None
    review_state: Literal["confirmed", "pending", "rejected"] = "pending"
    revision: Positive = 1
    amount_fen: Fen | None = None
    price_basis: Literal["total", "pay_now", "installment", "unknown"] = "total"
    mandatory_conditions: list[Ref] = Field(default_factory=list, max_length=64)
    included_services: list[Ref] = Field(default_factory=list, max_length=64)
    subsidy_cap_fen: Fen | None = None

    @model_validator(mode="after")
    def valid_interval(self):
        if self.valid_until and self.valid_until <= self.observed_at:
            raise ValueError("invalid_evidence_window: 截止时间应晚于取证时间")
        return self

    def independent(self, scope, page_ref, as_of):
        return (
            scope.complete()
            and self.scope == scope
            and self.review_state == "confirmed"
            and self.source_kind
            in {
                "verified_checkout",
                "verified_receipt",
                "settlement_event",
                "merchant_rule",
            }
            and page_ref
            not in {self.original_source_ref, self.source_ref, self.evidence_id}
            and self.observed_at <= as_of
            and (self.valid_until is None or as_of < self.valid_until)
        )


def source_windows(evidence: list[Evidence], pages: set[str | None]):
    """One source chain has a single role and must be valid at the time of use."""
    links = {}
    by_id = {}
    for proof in evidence:
        keys = {proof.source_ref, proof.original_source_ref, proof.evidence_id} - {None}
        for key in keys:
            links.setdefault(key, set()).update(keys)
        by_id.setdefault(proof.evidence_id, []).append(proof)
    windows = {}
    visited = set()
    for ref in links:
        if ref in visited:
            continue
        component = {ref}
        stack = [ref]
        while stack:
            new = links[stack.pop()] - component
            component.update(new)
            stack.extend(new)
        visited.update(component)
        group = [item for key in component for item in by_id.get(key, [])]
        roles = {p.source_kind for p in group}
        payments = {"verified_receipt", "verified_checkout", "settlement_event"}
        if (
            component & pages
            or not (roles <= payments or roles == {"merchant_rule"})
            or any(p.review_state != "confirmed" for p in group)
            or len({p.scope.model_dump_json() for p in group}) > 1
        ):
            continue
        start = max(p.observed_at for p in group)
        end = min((p.valid_until for p in group if p.valid_until), default=None)
        # Parallel observations from one source have their own clocks. Only an
        # explicitly derived document must be valid together with its originals.
        for proof in group:
            windows[proof.evidence_id] = (
                (start, end)
                if proof.original_source_ref
                else (proof.observed_at, proof.valid_until)
            )
    return windows


def active_source(windows, proof: Evidence, at):
    interval = windows.get(proof.evidence_id)
    return bool(
        interval
        and at
        and interval[0] <= at
        and (interval[1] is None or at < interval[1])
    )


def independent_evidence(
    evidence: list[Evidence],
    scope: Scope | None,
    source_ref: str | None,
    observed_at: AwareDatetime | None,
) -> list[Evidence]:
    """Reject ambiguous IDs and trace *all* aliases back to their source, irrespective of order."""
    unique: dict[str, Evidence] = {}
    for item in evidence:
        if unique.setdefault(item.evidence_id, item) != item:
            raise ValueError(
                "conflicting_evidence_id: 同一凭证编号含不同内容，请另存修订"
            )
    if not scope or not source_ref or not observed_at or not scope.complete():
        return []
    windows = source_windows(list(unique.values()), {source_ref})
    return [
        item
        for item in unique.values()
        if active_source(windows, item, observed_at)
        and item.independent(scope, source_ref, observed_at)
    ]


class ScanV2(Record):
    scan_version: Literal[2]
    visible_stimulus: VisibleStimulus
    scope: Scope = Field(default_factory=Scope)
    source_ref: Ref
    observed_at: AwareDatetime
    revision: Positive = 1
    source_kind: Literal[
        "page_capture", "manual_transcription", "local_ocr", "synthetic"
    ] = "page_capture"
    evidence: list[Evidence] = Field(default_factory=list, max_length=64)
    candidate_copy: str = Field(default="", max_length=10000)
    qualifications: dict[Literal["member", "coupon", "trade_in"], StrictBool | None] = (
        Field(default_factory=dict)
    )
    deposit_settled_no_adjustments: StrictBool = False
    price_basis: Literal["total", "pay_now", "installment", "unknown"] = "total"

    @model_validator(mode="after")
    def bounded_text(self):
        text = _collect_visible_text(self.visible_stimulus)
        if not text or len(text) > 20000:
            raise ValueError("invalid_copy: 请提供 1–20000 字可见文案")
        independent_evidence(
            self.evidence, self.scope, self.source_ref, self.observed_at
        )
        return self


# Consume a whole numeric run before interpreting it. Never retry from its suffix.
_NUMBER = re.compile(
    r"(?:(?P<prefix>¥|RMB|人民币)[ \t]*)?(?P<num>[0-9]+(?:[.,][0-9]+)*)(?:[ \t]*(?P<unit>元|块))?",
    re.IGNORECASE,
)
_VALID = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?")
_SERVICE = re.compile(
    r"高空(?:作业)?|基础安装|标准安装|安装|拆旧|打孔|钻孔|铜管|送装|支架|加管|搬运|上门|配送|辅材"
)
_ROLES = [
    ("gift", r"赠[^\n,;。]{0,8}|(?:赠品|礼品)价值"),
    ("asset", r"旧机(?:估值|残值|抵扣)|回收(?:估值|价|款)?"),
    ("rebate", r"返现|返还|返|晒单返|E卡|积分"),
    ("installment", r"每月|每期|月供|分期"),
    ("deposit", r"定金|订金"),
    ("balance", r"尾款"),
    ("cap", r"封顶|上限|至高(?:补贴)?|最高"),
    ("threshold", r"满"),
    ("discount", r"立减|直降|减|抵扣|补贴|省|优惠券|券额"),
    ("list", r"标价|原价|划线价"),
    ("start", r"起价|低至"),
    ("approximate", r"约"),
    ("fee", r"另收|收费?|加收|费|打孔|铜管|每(?:台|米|孔)|超出部分"),
    ("total", r"到手|实付|日常|售价|本款|券后|仅需|补贴后|单买|拼单|现价|团购|全款"),
]
_ROLE_PATTERNS = [
    (key, re.compile("(?:" + pattern + r")(?:价|金额|为|仅|:|\s)*$"))
    for key, pattern in _ROLES
]


def normalize(text):
    chars, offsets = [], []
    for i, char in enumerate(text):
        for c in unicodedata.normalize("NFKC", char):
            chars.append(c)
            offsets.append(i)
    return "".join(chars), offsets + [len(text)]


def amounts(text):
    normalized, offsets = normalize(text)
    result = []
    for m in _NUMBER.finditer(normalized):
        start = m.start() if m["prefix"] else m.start("num")
        end = m.end() if m["unit"] else m.end("num")
        before = normalized[max(0, start - 80) : start]
        local = re.split(r"[,;。！\n()]", before)[-1].strip()
        after = normalized[end : end + 40].lstrip()
        if (
            not m["unit"]
            and not m["prefix"]
            and re.match(r"匹|台|件|楼|年|名|天|%|折|升|kg|cm|W|期|米|孔", after)
        ):
            continue
        role = next(
            (name for name, pattern in _ROLE_PATTERNS if pattern.search(local)), None
        )
        if re.match(r"/(?:月|期)|每月|每期", after):
            role = "installment"
        elif after.startswith(("封顶", "上限")):
            role = "cap"
        elif after.startswith(("优惠券", "抵扣", "立减", "红包")) and not role:
            role = "discount"
        elif re.match(r"/(?:台|米|孔)", after) and _SERVICE.search(local):
            role = "fee"
        elif after.startswith("起") and role in (None, "total"):
            role = "start"
        prev = result[-1] if result else None
        if (
            prev
            and prev["role"] in ("total", "display", "start")
            and re.fullmatch(r"\s*[-–—~至]\s*", text[prev["end"] : offsets[start]])
        ):
            prev["role"] = "range_min"
            role = "range_max"
        if not role and not (
            m["prefix"] or m["unit"] or normalized.strip() == m.group().strip()
        ):
            continue
        valid = bool(_VALID.fullmatch(m["num"])) and len(m["num"]) <= 18
        value = int(Decimal(m["num"].replace(",", "")) * 100) if valid else None
        if value is not None and value > 9_007_199_254_740_991:
            value = None
        result.append(
            {
                "text": text[offsets[start] : offsets[end]],
                "offset": offsets[start],
                "end": offsets[end],
                "role": role or "display",
                "amount_fen": value,
                "issue": "ambiguous_amount" if value is None else None,
                "confidence_source": "explicit_role" if role else "currency_only",
                "context": local[-24:] + normalized[start:end] + after[:10],
            }
        )
    return result


def services(text):
    items = []
    for m in re.finditer(r"(?:[^，,。；;！\n]|(?<=\d)[，,](?=\d))+", text):
        raw = m[0]
        clause = re.sub(r"\s+", "", unicodedata.normalize("NFKC", raw))
        item = _SERVICE.search(clause)
        if not item:
            continue
        unit = re.search(r"(?:每|/)(米|台|孔|件|次)", clause)
        quota = re.search(r"(?:超过?|含|免费)(\d+)(米|孔|次)", clause)
        fees = [f for f in amounts(clause) if f["role"] in {"fee", "display"}]
        denied = bool(
            re.search(r"不参加|不含|不提供|不支持|非免费|不免费|除外|无需", clause)
        )
        free = bool(_FREE_SERVICE.search(clause) or re.search(r"免收|免费", clause))
        trigger = re.search(
            r"(?:\d+楼以上|\d+楼及以上|超(?:过)?\d+米|超出部分|仅限[^,，]{1,5}用户)",
            clause,
        )
        items.append(
            {
                "text": raw,
                "offset": m.start(),
                "object": item[0].replace("高空作业", "高空"),
                "action": "free"
                if free
                else "charge"
                if fees or "收" in clause
                else "mention",
                "polarity": not denied,
                "amount_fen": fees[0]["amount_fen"] if len(fees) == 1 else None,
                "unit": unit[1] if unit else None,
                "free_limit": quota[1] + quota[2] if quota else None,
                "trigger": trigger[0] if trigger else None,
                "scope": clause[: item.start()] or None,
            }
        )
    return items


def condition_v2(condition, text, visible_services):
    check = condition_check(condition, text)
    required = services(condition)
    if len(required) == 1 and required[0]["amount_fen"] is not None:
        keys = (
            "object",
            "action",
            "polarity",
            "amount_fen",
            "unit",
            "free_limit",
            "trigger",
            "scope",
        )
        match = next(
            (s for s in visible_services if all(required[0][k] == s[k] for k in keys)),
            None,
        )
        state = (
            "disclosed"
            if match
            else "contradicted"
            if any(s["object"] == required[0]["object"] for s in visible_services)
            else "missing"
        )
        check.update(
            status=state,
            service=True,
            parts=[
                {
                    "text": condition,
                    "status": state,
                    "evidence": match["text"] if match else None,
                }
            ],
        )
    return check


def eligibility(text, known):
    """Three-valued interpretation of declared trade-in, member and coupon conditions."""
    text = re.sub(r"\s+", "", text)
    trade = re.search(
        r"(无需|无须|不需要?|不用|免|须|需要?|必须|仅限|已)?(?:交旧|有旧机|以旧换新)",
        text,
    )
    terms = {}
    if trade:
        terms["trade_in"] = trade[1] not in (
            "无需",
            "无须",
            "不需",
            "不需要",
            "不用",
            "免",
        )
    if "会员" in text and not re.search(r"不限会员|无需会员|无须会员", text):
        terms["member"] = not bool(re.search(r"非会员(?!不|无法)|会员除外", text))
    coupon = r"领(?:取)?(?:店铺|优惠|平台)?券|券后价"
    if re.search(coupon, text) and not re.search(r"(?:无需|无须|不用)领", text):
        terms["coupon"] = not bool(re.search(r"未领(?:取)?(?:店铺|优惠|平台)?券", text))
    alternative = rf"会员或(?:者)?(?:已)?(?:{coupon})|(?:{coupon})或(?:者)?(?:是)?会员"
    op = "any" if re.search(alternative, text) else "all"
    values = {
        k: None if known.get(k) is None else known[k] == v for k, v in terms.items()
    }
    checks = [v for k, v in values.items() if k != "trade_in"]
    if op == "any" and True in checks:
        eligible = True
    elif op == "all" and False in checks:
        eligible = False
    elif None in checks:
        eligible = None
    else:
        eligible = all(checks) if op == "all" else any(checks)
    if terms.get("trade_in") is True:
        eligible = (
            False
            if False in (values["trade_in"], eligible)
            else None
            if None in (values["trade_in"], eligible)
            else True
        )
    return {
        "terms": terms,
        "operator": op,
        "states": values,
        "eligible": eligible if terms else None,
    }


def check_copy(
    text: str,
    price_fen: int | None,
    conditions: list[str],
    caps: set[int] | None = None,
):
    facts = amounts(text)
    service_facts = services(text)
    checks = [condition_v2(c, text, service_facts) for c in dict.fromkeys(conditions)]
    findings = []

    def flag(tags, obj, quote, action, offset=None, confirmed=False):
        findings.append(
            {
                "code": tags[0],
                "tags": tags,
                "issue_type": "fact_conflict" if confirmed else "needs_review",
                "evidence_strength": "independent" if confirmed else "review",
                "severity": "high" if confirmed else "medium",
                "audience": "selected_scope",
                "object": obj,
                "price_basis": "total",
                "screen": "sample",
                "offset": offset,
                "text": quote,
                "basis": conditions if obj != "price" else price_fen,
                "suggested_fix": action,
                "retest": "同范围修改后重新采集并核对",
            }
        )

    for cap in sorted(caps or set()):
        if re.search(r"国补|补贴|以旧换新", text) and not any(
            f["role"] == "cap"
            and f["amount_fen"] == cap
            and re.search(r"补贴|国补|以旧换新", f["context"])
            and not re.search(r"优惠券|券封顶|券上限", f["context"])
            for f in facts
        ):
            flag(
                ["undisclosed_subsidy_cap"],
                "subsidy",
                text,
                f"核对并明示补贴上限 {Decimal(cap) / 100} 元",
            )
    for f in facts:
        if f["issue"]:
            flag(
                [f["issue"]],
                "format",
                f["text"],
                "补录合法千分位及最多两位小数",
                f["offset"],
            )
    primary = [
        f
        for f in facts
        if f["role"] in ("total", "display") and f["amount_fen"] is not None
    ]
    prices = {f["amount_fen"] for f in primary}
    single = len(prices) == 1 and not re.search(
        r"另一款|其他款|(?:他|它|该)款|款[AB]|多款", text
    )
    advertised = primary[0]["amount_fen"] if single else None
    gap = (
        price_fen - advertised
        if price_fen is not None and advertised is not None
        else None
    )
    if gap is not None and gap > 0:
        flag(
            ["price_understatement_risk"],
            "price",
            primary[0]["text"],
            "按核实应付价修订，并列出必要条件",
            primary[0]["offset"],
            True,
        )
    if prices and not single:
        flag(["ambiguous_product"], "price", text, "请分款、分情景核实")
    for f in facts:
        if f["role"] in {"start", "range_min", "approximate"}:
            upper = next(
                (
                    q["amount_fen"]
                    for q in facts
                    if q["role"] == "range_max" and q["offset"] > f["offset"]
                ),
                None,
            )
            outside = (
                price_fen is not None
                and f["amount_fen"] is not None
                and (
                    price_fen < f["amount_fen"]
                    or upper is not None
                    and price_fen > upper
                )
            )
            flag(
                ["price_outside_bounds" if outside else "conditional_price"],
                "price",
                f["text"],
                "核实区间边界、库存和适用条件",
                f["offset"],
            )
    for check in checks:
        if check["status"] == "disclosed":
            continue
        codes = ["hidden_mandatory_condition"]
        if check["service"] and any(
            s["action"] == "free"
            and s["polarity"]
            and s["object"] not in {"基础安装", "标准安装"}
            for s in service_facts
        ):
            codes.append("service_fee_conflict")
        flag(codes, check["text"], text, "在价格旁披露 " + check["text"])
    for pattern, _, _ in _ABSOLUTE_TRAP_PATTERNS:
        for match in re.finditer(pattern, text):
            if not re.search(
                r"(?:不参加|不含|不提供|无需|不支持|并非|不是|非)\s*$",
                text[: match.start()],
            ) and not text[match.end() :].startswith("除外"):
                flag(
                    ["absolute_or_trap_wording"],
                    "promise",
                    match[0],
                    "标明例外与适用范围",
                    match.start(),
                )
                break
    return {
        "price_facts": facts,
        "service_facts": service_facts,
        "condition_checks": checks,
        "findings": findings,
        "advertised_price_fen": advertised,
        "gap_fen": gap,
    }


def _clauses(text: str) -> list[str]:
    # Don't split a thousands separator into two claims.
    parts = re.split(r"[；;。\r\n]+|(?<!\d)[，,]|[，,](?!\d)", text)
    return [part.strip() for part in parts if part.strip()]


def _claim_key(clause: str) -> str:
    """Normalize an explicit price only. Preserve scope words and the price basis."""
    normalized = unicodedata.normalize("NFKC", clause)
    match = re.fullmatch(
        r"(到手价|本次需付)\s*:?\s*¥?\s*([0-9,.]{1,18})\s*元", normalized
    )
    if match and _VALID.fullmatch(match[2]):
        value = Decimal(match[2].replace(",", ""))
        return f"{match[1]}{value.normalize():f}元"
    return clause


def _unsupported_claims(text: str, supported: dict[str, str]) -> list[str]:
    """Only allow whole evidenced statements, including their trailing limitations."""
    phrases: dict[str, list[list[str]]] = {}
    for fact in supported:
        keys = [_claim_key(part) for part in _clauses(fact)]
        if keys:
            phrases.setdefault(keys[0], []).append(keys)
    clauses = _clauses(text)
    keys = [_claim_key(part) for part in clauses]
    unsupported = []
    index = 0
    while index < len(keys):
        matches = (
            len(phrase)
            for phrase in phrases.get(keys[index], ())
            if keys[index : index + len(phrase)] == phrase
        )
        size = max(matches, default=0)
        if not size:
            unsupported.append(clauses[index])
        index += size or 1
    return unsupported


def _service_conflict(facts: list[dict]) -> bool:
    free = set()
    fees = {}
    for fact in facts:
        if not fact["polarity"]:
            continue
        prefix = re.sub(r"(?:免费|免收|另收|加收)$", "", fact["scope"] or "")
        scope = (fact["object"], prefix, fact["trigger"], fact["free_limit"])
        if fact["action"] == "free":
            free.add(scope)
        elif fact["action"] == "charge" and fact["amount_fen"] is not None:
            key = (scope, fact["unit"])
            if fees.setdefault(key, fact["amount_fen"]) != fact["amount_fen"]:
                return True
    return any(scope in free and fee > 0 for (scope, _unit), fee in fees.items())


def _revision_check(
    req: ScanV2,
    supported: dict[str, str],
    state: str,
    price: int | None,
    conditions: list[str],
    caps: set[int],
    page_eligibility: dict,
):
    """Review the actual proposed copy, not the original page's findings."""
    text = req.candidate_copy or "，".join(supported)
    # A generated draft can span many documents. Never certify a truncated review.
    if len(text) > 10000:
        return {
            "status": "review",
            "reasons": ["revision_too_long"],
            "text": text,
            "unsupported_claims": [],
            "findings": [],
        }
    result = check_copy(text, price, conditions, caps)
    unsupported = _unsupported_claims(text, supported)
    revised_eligibility = eligibility(text, req.qualifications)
    blocked = []
    pending = []
    if state == "conflict":
        blocked.append(state)
    elif state != "verified":
        pending.append(state)
    if not _clauses(text):
        (blocked if req.candidate_copy else pending).append("empty_revision")
    if unsupported:
        (blocked if price is not None else pending).append("unsupported_claims")
    if price is not None:
        if result["advertised_price_fen"] is None:
            blocked.append("missing_verified_price")
        elif result["advertised_price_fen"] != price:
            blocked.append("price_mismatch")
        elif _price_statement(req.price_basis, price) not in {
            _claim_key(part) for part in _clauses(text)
        }:
            # A monetary fragment supplied as a service is not price evidence.
            blocked.append("missing_verified_price")
    for finding in result["findings"]:
        finding["price_basis"] = req.price_basis
        blocked.extend(finding["tags"])
    # A disclosed fee does not cancel a simultaneous promise that it is free.
    if _service_conflict(result["service_facts"]):
        blocked.append("service_fee_conflict")
    # Evaluate each independent requirement too. One alternative phrase in the
    # proposal must not turn a second mandatory requirement into an option.
    for qualifications in (
        page_eligibility,
        revised_eligibility,
        *(eligibility(condition, req.qualifications) for condition in conditions),
    ):
        if qualifications["eligible"] is False:
            blocked.append("eligibility_not_met")
        elif qualifications["terms"] and qualifications["eligible"] is None:
            pending.append("eligibility_unknown")
    stated = {}
    for part in _clauses(text):
        for term, value in eligibility(part, req.qualifications)["terms"].items():
            if stated.setdefault(term, value) != value:
                blocked.append("conflict")
    return {
        **result,
        "status": "blocked" if blocked else "review" if pending else "ready",
        "reasons": list(dict.fromkeys(blocked + pending)),
        "text": text,
        "unsupported_claims": unsupported,
        "eligibility": revised_eligibility,
    }


def _price_statement(basis: str, price: int) -> str:
    label = "本次需付" if basis == "pay_now" else "到手价"
    return f"{label}{Decimal(price) / 100}元"


def scan_v2(request: ScanV2 | dict):
    req = ScanV2.model_validate(request)
    text = _collect_visible_text(req.visible_stimulus)
    digest = hashlib.sha256(
        json.dumps(req.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()
    valid = (
        []
        if req.source_kind == "synthetic"
        else independent_evidence(
            req.evidence, req.scope, req.source_ref, req.observed_at
        )
    )
    eligible = [
        e
        for e in valid
        if e.amount_fen is not None
        and e.price_basis == req.price_basis
        and req.price_basis in ("total", "pay_now")
    ]
    prices = {e.amount_fen for e in eligible}
    if not req.scope.complete() and req.evidence:
        state = "unknown_scope"
    elif len(prices) > 1:
        state = "conflict"
    elif any(e.source_kind != "merchant_rule" for e in eligible):
        state = "verified"
    elif prices:
        state = "rule_based"
    else:
        state = "unverified"
    price = next(iter(prices)) if state == "verified" else None
    conditions = list(dict.fromkeys(c for e in valid for c in e.mandatory_conditions))
    caps = {e.subsidy_cap_fen for e in valid if e.subsidy_cap_fen is not None}
    result = check_copy(text, price, conditions, caps)
    meta = {
        "scope": req.scope.model_dump(),
        "observed_at": req.observed_at.isoformat(),
        "revision": req.revision,
        "source_ref": req.source_ref,
        "source_kind": req.source_kind,
        "evidence_id": req.source_ref,
        "review_state": "pending",
    }
    for collection in ("price_facts", "service_facts"):
        for i, f in enumerate(result[collection]):
            f.update(meta, fact_id=f"{digest[:16]}/{collection}/{i}")
    for f in result["findings"]:
        f.update(
            scope=meta["scope"],
            source_refs=[req.source_ref, *[e.source_ref for e in valid]],
            price_basis=req.price_basis,
        )
    facts = result["price_facts"]
    cumulative = None
    if (
        req.deposit_settled_no_adjustments
        and sorted(f["role"] for f in facts) == ["balance", "deposit"]
        and all(f["amount_fen"] is not None for f in facts)
    ):
        cumulative = sum(f["amount_fen"] for f in facts)
    supported = {}
    if price is not None:
        supported[_price_statement(req.price_basis, price)] = next(
            e.evidence_id for e in eligible if e.source_kind != "merchant_rule"
        )
    for e in valid:
        for line in [*e.mandatory_conditions, *e.included_services]:
            supported[line] = e.evidence_id
    page_eligibility = eligibility(text, req.qualifications)
    revision = _revision_check(
        req, supported, state, price, conditions, caps, page_eligibility
    )
    unsupported = revision["unsupported_claims"]
    draft = [{"text": p, "fact_id": ref} for p, ref in supported.items()]
    return dict(
        **result,
        scan_version=2,
        analysis_id=digest,
        revision=req.revision,
        currency="CNY",
        scope=meta["scope"],
        source_ref=req.source_ref,
        observed_at=meta["observed_at"],
        verification_state=state,
        verified_price_fen=price,
        calculated_price_fen=next(iter(prices)) if state == "rule_based" else None,
        cumulative_price_fen=cumulative,
        evidence=[
            e.model_dump(mode="json") | {"fact_id": e.evidence_id} for e in req.evidence
        ],
        rejected_evidence=[e.evidence_id for e in req.evidence if e not in valid],
        eligibility=page_eligibility,
        draft=draft,
        unsupported_claims=unsupported,
        revision_check=revision,
        usable_copy=revision["text"] if revision["status"] == "ready" else "",
        blockers=([state] if state != "verified" else [])
        + [f["code"] for f in result["findings"]]
        + (["unsupported_claims"] if unsupported else []),
    )
