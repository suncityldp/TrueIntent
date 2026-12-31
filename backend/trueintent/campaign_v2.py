"""Explicit v2 D3 protocol. Only independently checked evidence can clear a material."""

from datetime import datetime, time
from decimal import Decimal
from fractions import Fraction
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AwareDatetime,
    Field,
    StrictBool,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from .campaign import (
    Amount,
    Campaign,
    Costs,
    Early,
    Offer,
    Settlement,
    expected_counts,
    project,
    validate_snapshot,
)
from .campaign_events import SettlementV2
from .models import GroundTruthLedger
from .preregistration import digest
from .scan_v2 import Evidence, Ref, ScanV2, Scope, scan_v2


class EarlyV2(Early):
    partial_refund_fen: Amount = 0
    price_protection_fen: Amount = 0

    @model_validator(mode="after")
    def check_paid(self):
        if self.state == "unpaid" and (
            self.partial_refund_fen or self.price_protection_fen
        ):
            raise ValueError("未支付不能记录退款或价保")
        return self


class Estimates(Costs):
    subsidy: Amount | None = None
    installation: Amount | None = None
    reverse: Amount | None = None
    goods_and_other: Amount | None = None


class PriceLedger(GroundTruthLedger):
    # The legacy campaign file expresses yuan. Decimal rejects booleans and sub-fen prices.
    true_list_price: Decimal = Field(
        ge=0, max_digits=15, decimal_places=2, allow_inf_nan=False
    )
    true_net_price: Decimal = Field(
        ge=0, max_digits=15, decimal_places=2, allow_inf_nan=False
    )


class OfferV2(Offer):
    ledger: PriceLedger
    unit_fen: Estimates | None = None
    scope: Scope | None = None
    observed_at: AwareDatetime | None = None
    source_ref: Ref | None = None
    evidence: list[Evidence] = Field(default_factory=list, max_length=64)
    capture_complete: StrictBool = False
    conditions_reviewed: StrictBool = False
    eligibility_known: StrictBool = False
    visual_review_pending: StrictBool = False
    scope_expired: StrictBool = False
    subsidy_range_fen: tuple[Amount, Amount] | None = None

    @model_validator(mode="after")
    def validate_range(self):
        if self.subsidy_range_fen is not None:
            low, high = self.subsidy_range_fen
            if (
                not self.unit_fen
                or self.unit_fen.subsidy is None
                or not low <= self.unit_fen.subsidy <= high
            ):
                raise ValueError("商补区间必须包含当前单笔商补")
        return self


class CampaignV2(Campaign):
    campaign_version: Literal[2]
    timezone: str = Field(min_length=1)
    evidence_revision: int = Field(ge=1, strict=True)
    parent_sha256: str | None = Field(None, pattern="^[a-f0-9]{64}$")
    synthetic: StrictBool = False
    offers: dict[str, OfferV2]
    qualification_scenarios: dict[Ref, dict[str, OfferV2]] = Field(
        default_factory=dict, max_length=64
    )
    states: dict[str, EarlyV2]

    @property
    def zone(self):
        try:
            return ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("商家时区无效") from exc


CampaignInput = CampaignV2 | Campaign
SettlementInput = SettlementV2 | Settlement
load_campaign = TypeAdapter(CampaignInput).validate_json
load_settlement = TypeAdapter(SettlementInput).validate_json


def issue(exc):
    if isinstance(exc, ValidationError):
        error = exc.errors(include_input=False)[0]
        return {
            "code": error["type"],
            "path": ".".join(map(str, error["loc"])),
            "suggestion": error["msg"],
        }
    return {"code": "invalid_campaign", "path": "campaign", "suggestion": str(exc)}


def review(data, offer):
    flags = {
        "incomplete_capture": not offer.capture_complete,
        "conditions_unreviewed": not offer.conditions_reviewed,
        "eligibility_unknown": not offer.eligibility_known,
        "visual_review_pending": offer.visual_review_pending,
        "expired_scope": offer.scope_expired,
    }
    pending = [name for name, unresolved in flags.items() if unresolved]
    cutoff = datetime.combine(data.as_of, time.max, data.zone)
    if any(e.observed_at > cutoff for e in offer.evidence) or (
        offer.observed_at and offer.observed_at > cutoff
    ):
        raise ValueError("快照不能引入第 3 天之后的证据")
    result = {
        "verification_state": "unknown_scope",
        "findings": [],
        "condition_checks": [],
    }
    if offer.source_ref and offer.scope and offer.observed_at:
        scan = ScanV2.model_validate(
            {
                "scan_version": 2,
                "visible_stimulus": offer.material,
                "scope": offer.scope,
                "source_ref": offer.source_ref,
                "observed_at": cutoff,
                "evidence": offer.evidence,
                "revision": data.evidence_revision,
            }
        )
        result = scan_v2(scan)
    if result["verification_state"] != "verified":
        pending.append(result["verification_state"])
    elif (
        result["verified_price_fen"] != Fraction(str(offer.ledger.true_net_price)) * 100
    ):
        pending.append("settlement_conflict")
    verified = result["verification_state"] == "verified" and not offer.scope_expired
    tags = {tag for f in result["findings"] for tag in [f["code"], *f.get("tags", [])]}
    blocking = []
    if verified:
        blocking = sorted(tags & {"price_understatement_risk", "service_fee_conflict"})
        if "hidden_mandatory_condition" in tags:
            if offer.capture_complete and offer.conditions_reviewed:
                blocking.append("hidden_mandatory_condition")
            else:
                pending.append("hidden_mandatory_condition")
        checked = {item["text"] for item in result["condition_checks"]}
        if set(offer.ledger.mandatory_conditions) - checked:
            pending.append("missing_condition_evidence")
    if tags - {
        "price_understatement_risk",
        "service_fee_conflict",
        "hidden_mandatory_condition",
    }:
        pending.extend(sorted(tags - set(blocking)))
    status = (
        "blocked" if blocking else "review_required" if pending else "eligible_for_test"
    )
    return status, list(dict.fromkeys(blocking + pending)), result


def sensitivity(versions, scores, slopes, offers):
    output = {}
    for key, other in [versions, versions[::-1]]:
        cost = offers[key].unit_fen.subsidy
        low, high = offers[key].subsidy_range_fen or (cost, cost)
        slope = slopes[key]
        threshold = cost + (scores[key] - scores[other]) / slope if slope else None

        def estimate(amount, base=scores[key], rate=slope, current=cost):
            return base - rate * (amount - current)

        output[key] = {
            "subsidy_fen": cost,
            "break_even_subsidy_fen": float(threshold)
            if threshold is not None
            else None,
            "subsidy_range_fen": [low, high],
            "scenarios": [
                {
                    "subsidy_fen": amount,
                    "yuan_per_1000": float(estimate(amount)),
                    "pick": (
                        key
                        if estimate(amount) > scores[other]
                        else other
                        if estimate(amount) < scores[other]
                        else None
                    ),
                }
                for amount in sorted({low, high, cost, max(0, cost - 1), cost + 1})
            ],
        }
    return output


def decide(data: CampaignV2):
    versions, rates, counts = validate_snapshot(data)
    scores, baseline, reports, states, reasons, slopes = {}, {}, {}, {}, {}, {}
    for key in versions:
        count = counts[key]
        n = count.total()
        if not n:
            raise ValueError("存在空组")
        offer = data.offers[key]
        states[key], reasons[key], audit = review(data, offer)
        kept, returned = expected_counts(count, rates)
        baseline[key] = Fraction(count["open"], n)
        parts = {}
        if offer.unit_fen and None not in offer.unit_fen.model_dump().values():
            _, _, parts = project(count, rates, offer)
            scores[key] = sum(parts.values()) * 10 / n
            slopes[key] = Fraction(kept * 10, n)
        early = [r for r in data.states.values() if r.material_version == key]
        reports[key] = {
            "assigned": n,
            "expected_retained": float(kept),
            "expected_returned": float(returned),
            "open_rate": float(baseline[key]),
            "components": {k: float(v * 10 / n) for k, v in parts.items()},
            "yuan_per_1000": float(scores[key]) if key in scores else None,
            "partial_refund_fen": sum(r.partial_refund_fen for r in early),
            "price_protection_fen": sum(r.price_protection_fen for r in early),
            "findings": audit["findings"],
            "audit": audit,
            "reasons": reasons[key],
        }
    complete = len(scores) == 2
    pick = max(versions, key=scores.get) if complete else None
    tied = complete and len(set(scores.values())) == 1
    economic = None if tied else pick
    eligible = [k for k in versions if states[k] == "eligible_for_test"]
    release = None
    if not complete:
        decision = "missing_costs"
    elif not eligible:
        decision = "no_eligible_variant"
    elif tied:
        decision = "tie"
    elif len(eligible) == 1:
        release, decision = eligible[0], "only_eligible_not_proven"
    else:
        # The worst joint corner tests both editable cost intervals simultaneously.
        def extreme(key, endpoint):
            row = data.offers[key]
            cost = row.unit_fen.subsidy
            bound = row.subsidy_range_fen[endpoint] if row.subsidy_range_fen else cost
            return scores[key] - slopes[key] * (bound - cost)

        other = next(k for k in eligible if k != economic)
        if extreme(economic, 1) <= extreme(other, 0):
            decision = "sensitive_to_subsidy"
        else:
            release, decision = economic, "unique_eligible_leader"
    source = data.model_dump(mode="json")
    body = {
        "campaign_version": 2,
        "protocol": "assigned-cny-3d-14d-v2",
        "rule_version": "publication-2",
        "experiment_id": data.roster.plan.experiment_id,
        "input_sha256": digest(source),
        "snapshot": source,
        "evidence_revision": data.evidence_revision,
        "parent_sha256": data.parent_sha256,
        "versions": reports,
        "synthetic": data.synthetic or data.roster.plan.experiment_id == "demo-install",
        "publish_enabled": False,
        "unit": "CNY_per_1000_assigned",
        "pick": pick,
        "baseline": max(versions, key=baseline.get),
        "economic_pick": economic,
        "economic_status": "unavailable"
        if not complete
        else "tie"
        if tied
        else "ranked",
        "publication_status_by_variant": states,
        "eligible_variants": eligible,
        "release_pick": release,
        "decision_reasons": {"selection": decision, "by_variant": reasons},
        "sensitivity": sensitivity(versions, scores, slopes, data.offers)
        if complete
        else {},
        "forecast_limit": "历史只估计全退与留存，部分退和价保单列，未建立预测参数。",
    }
    if data.qualification_scenarios:
        alternatives = {}
        for name, scenario in data.qualification_scenarios.items():
            if set(scenario) != set(versions) or any(
                scenario[k].material != data.offers[k].material for k in versions
            ):
                raise ValueError("资格情景必须使用同一组原始素材")
            alternate = data.model_copy(
                update={"offers": scenario, "qualification_scenarios": {}}
            )
            result = decide(alternate)
            alternatives[name] = {
                key: result[key]
                for key in (
                    "economic_pick",
                    "economic_status",
                    "release_pick",
                    "publication_status_by_variant",
                    "versions",
                    "decision_reasons",
                    "sensitivity",
                )
            }
        body["scenario_reports"] = alternatives
        if any(r["release_pick"] != release for r in alternatives.values()):
            body["release_pick"] = None
            body["decision_reasons"]["selection"] = "inconsistent_scenarios"
    return {**body, "sha256": digest(body)}
