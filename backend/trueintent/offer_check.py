"""Compare each audience's best explicit promise to its own independent observation."""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from typing import Annotated, Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, Field, StrictBool, model_validator

from .offer_repair import Profile, alternatives, synthesize
from .offer_terms import PROFILES, parse_offers
from .scan_v2 import Evidence, Record, Ref, Scope, active_source, source_windows

router = APIRouter()
OfferText = Annotated[str, Field(min_length=1, max_length=4000)]


class Observation(Record):
    profile: Profile
    proof: Evidence
    synthetic: StrictBool


class OfferRequest(Record):
    offer_version: Literal[1]
    copy_text: OfferText
    candidate_copy: OfferText | None = None
    scope: Scope
    source_ref: Ref
    observed_at: AwareDatetime
    synthetic: StrictBool
    observations: list[Observation] = Field(max_length=64)

    @model_validator(mode="after")
    def common_scope(self):
        if (
            self.scope.eligibility is not None
            or not self.scope.model_copy(update={"eligibility": "000"}).complete()
        ):
            raise ValueError(
                "incomplete_scope: 请填写完整的同款交易范围，资格由每张凭证分别指定"
            )
        return self


def fixture_request(copy, observations):
    """Synthetic demo only. Never convert a posted proof into a confirmed observation."""
    scope = {
        "platform": "示例平台",
        "shop": "模拟店",
        "product_id": "demo",
        "sku_id": "demo-S",
        "specs": "标准",
        "quantity": 1,
        "region": "示例地区",
        "channel": "模拟渠道",
        "service": "送货",
        "period": "示例活动",
        "currency": "CNY",
    }
    at = "2026-06-01T10:00:00+08:00"
    rows = []
    for i, item in enumerate(observations):
        p = item["profile"]
        rows.append(
            {
                "profile": p,
                "synthetic": True,
                "proof": {
                    "scope": {**scope, "eligibility": p},
                    "source_ref": f"example-checkout-{i}",
                    "evidence_id": f"example-proof-{i}",
                    "observed_at": at,
                    "source_kind": "verified_checkout",
                    "review_state": "confirmed",
                    "amount_fen": item["amount_fen"],
                    "price_basis": "total",
                },
            }
        )
    return {
        "offer_version": 1,
        "copy_text": copy,
        "source_ref": "example-page",
        "scope": scope,
        "observed_at": at,
        "synthetic": True,
        "observations": rows,
    }


def _invalid(row, req, windows, counts):
    proof = row.proof
    scope = req.scope.model_copy(update={"eligibility": row.profile})
    if row.synthetic != req.synthetic:
        return "模拟与实录凭证混用"
    if counts[proof.evidence_id] > 1:
        return "凭证编号重复"
    if (
        proof.source_kind
        not in {"verified_checkout", "verified_receipt", "settlement_event"}
        or proof.review_state != "confirmed"
    ):
        return "缺少已核实的收银、订单或结算记录"
    if proof.scope != scope:
        return "凭证的商品、交易范围或资格不符"
    if not proof.independent(
        scope, req.source_ref, req.observed_at
    ) or not active_source(windows, proof, req.observed_at):
        return "来源不独立、关联凭证冲突或取证时间无效"
    if proof.price_basis != "total" or proof.amount_fen is None:
        return "缺少一次性应付总额"
    if (
        proof.mandatory_conditions
        or proof.included_services
        or proof.subsidy_cap_fen is not None
    ):
        return "存在额外条件、服务明细或补贴上限，请单独复核"
    return None


def _check_candidate(text, original, actual, ready):
    parsed = parse_offers(text)
    proposed = parsed["promised_by_profile"]
    removed = sorted(original.keys() - proposed.keys())
    added = sorted(proposed.keys() - original.keys())
    mismatches = [
        p
        for p in sorted(original.keys() & proposed.keys())
        if p in actual and proposed[p] != actual[p]
    ]
    reason = parsed["unresolved"]
    if not ready:
        reason = "原稿未解析或凭证不足，不能确认改稿"
    elif not reason and (added or removed):
        reason = "改稿改变了原先覆盖的人群"
    elif not reason and mismatches:
        reason = "改稿与各组实付不完全相符"
    return {
        "verified": not reason,
        "reason": reason,
        "removed": removed,
        "added": added,
        "mismatches": mismatches,
        "promised_by_profile": proposed,
    }


def assess(request: dict | OfferRequest):
    req = OfferRequest.model_validate(request)
    parsed = parse_offers(req.copy_text)
    promised = parsed["promised_by_profile"]
    proofs = [row.proof for row in req.observations]
    windows = source_windows(proofs, {req.source_ref})
    counts = Counter(p.evidence_id for p in proofs)
    amounts = defaultdict(set)
    refs = defaultdict(list)
    problems = []
    blocked = set()
    for row in req.observations:
        p = row.profile
        reason = _invalid(row, req, windows, counts)
        refs[p].append(row.proof.source_ref)
        if reason:
            problems.append(
                {"profile": p, "ref": row.proof.evidence_id, "reason": reason}
            )
            blocked.add(p)
        else:
            amounts[p].add(row.proof.amount_fen)
    conflicts = {p for p, values in amounts.items() if len(values) > 1}
    for p in sorted(conflicts):
        problems.append(
            {
                "profile": p,
                "ref": None,
                "reason": "同一资格下实付金额冲突，请核对凭证或拆分交易范围",
            }
        )
    actual = {
        p: next(iter(values))
        for p, values in amounts.items()
        if p not in blocked | conflicts
    }
    missing = sorted(promised.keys() - actual.keys())
    ready = bool(promised) and not missing
    rows = []
    affected = []
    for p in PROFILES:
        quote = promised.get(p)
        amount = actual.get(p)
        gap = None
        if p in conflicts:
            status = "conflict"
        elif parsed["unresolved"] or p in blocked:
            status = "unknown"
        elif quote is None:
            status = "not_targeted"
        elif amount is None:
            status = "unknown"
        else:
            gap = max(0, amount - quote)
            status = "understated" if gap else "consistent"
        data = {
            "profile": p,
            "amount_fen": amount,
            "promised_fen": quote,
            "gap_fen": gap,
        }
        if gap:
            affected.append(data)
        rows.append(
            dict(
                **data,
                status=status,
                refs=refs[p],
                alternatives=alternatives(p, actual),
            )
        )
    repair = None
    if ready and affected:
        draft = synthesize({p: actual[p] for p in promised})
        if _check_candidate(draft["text"], promised, actual, ready)["verified"]:
            repair = {**draft, "verified": True}
    candidate = (
        _check_candidate(req.candidate_copy, promised, actual, ready)
        if req.candidate_copy
        else None
    )
    return dict(
        **parsed,
        analysis_id=hashlib.sha256(req.model_dump_json().encode()).hexdigest(),
        synthetic=req.synthetic,
        decision="understated"
        if affected
        else "consistent"
        if ready
        else "inconclusive",
        worst_gap_fen=max(
            (a["gap_fen"] for a in affected), default=0 if ready else None
        ),
        rows=rows,
        affected=affected,
        missing=missing,
        problems=problems,
        repair=repair,
        candidate=candidate,
    )


class PricePreview(Record):
    copy_text: OfferText


@router.post("/api/compliance/offer-check/preview")
def preview_offer(request: PricePreview):
    return JSONResponse(
        content=parse_offers(request.copy_text), headers={"Cache-Control": "no-store"}
    )


@router.post("/api/compliance/offer-check")
def check_offer(request: OfferRequest):
    return JSONResponse(content=assess(request), headers={"Cache-Control": "no-store"})
