"""Stateless review of a release batch. Recompute all facts; never import a verdict."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from hashlib import sha256
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError
from starlette.concurrency import run_in_threadpool

from .audit_tables import parse_tables
from .models import VisibleStimulus
from .promo_compliance import _collect_visible_text
from .quote_v2 import QuoteV2, evaluate_quote
from .scan_v2 import ScanV2, active_source, scan_v2, source_windows

router = APIRouter()
MAX_BODY = 16 * 1024**2
MAX_REPORT = 32 * 1024**2
Document = ScanV2 | QuoteV2


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Upload(Strict):
    name: str = Field(max_length=240)
    text: str


class Entry(Strict):
    label: str = Field(max_length=240)
    payload: dict
    warnings: list[str] = Field(default_factory=list, max_length=256)
    error: str | None = None
    synthetic: StrictBool = False


class Batch(Strict):
    batch_version: Literal[1]
    files: list[Upload] | None = Field(default=None, min_length=1, max_length=200)
    pages_csv: str | None = None
    proofs_csv: str | None = None
    source: list[Entry] | None = Field(default=None, min_length=1, max_length=400)
    batch_id: str | None = None
    edits: dict[str, str] = Field(default_factory=dict, max_length=200)


def digest(value):
    return sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def _reject_constant(_):
    raise ValueError("非法数字")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("重复字段")
        result[key] = value
    return result


def parse_json(text):
    value = json.loads(
        text.removeprefix("\ufeff"),
        parse_constant=_reject_constant,
        object_pairs_hook=_unique_pairs,
    )
    if not isinstance(value, dict):
        raise TypeError("必须为 JSON 对象")
    return value


def unpack(file: Upload, ordinal: int):
    label = (
        file.name.replace("\\", "/").split("/")[-1].split("?")[0].split("#")[0]
        or f"文件 {ordinal}"
    )
    try:
        if len(file.text.encode()) > 4 * 1024**2:
            return Entry(label=label, payload={}, error="单份文件超过 4 MiB")
        obj = parse_json(file.text)
        if len(obj.keys() & {"request", "input", "scan_version", "quote_version"}) != 1:
            raise ValueError("输入不唯一")
        raw = obj.get("request", obj.get("input", obj))
        if (
            not isinstance(raw, dict)
            or ("request" in obj and raw.get("scan_version") != 2)
            or ("input" in obj and raw.get("quote_version") != 2)
        ):
            raise ValueError("无效封装")
        return Entry(label=label, payload=raw, synthetic=bool(obj.get("synthetic")))
    except (TypeError, ValueError, RecursionError):
        return Entry(
            label=label,
            payload={},
            error="请提供单份 v2 核对或报价 JSON，检查格式、字段重复和文件类型",
        )


def documents(batch: Batch):
    if sum(
        x is not None for x in (batch.files, batch.pages_csv, batch.source)
    ) != 1 or (batch.proofs_csv is not None and batch.pages_csv is None):
        raise ValueError("请选择一组 JSON、两张 CSV 或一份完整的批次存档")
    if batch.source is not None:
        if not batch.batch_id:
            raise ValueError("缺少原始批次编号")
        entries = batch.source
    elif batch.files:
        entries = [unpack(f, i) for i, f in enumerate(batch.files, 1)]
    else:
        entries = [
            Entry.model_validate(row)
            for row in parse_tables(batch.pages_csv, batch.proofs_csv)
        ]
    models: dict[int, Document] = {}
    for i, entry in enumerate(entries, 1):
        if entry.error:
            entry.payload = {}
            continue
        raw = entry.payload
        try:
            doc: Document
            if raw.get("scan_version") == 2:
                doc = ScanV2.model_validate(raw)
                entry.synthetic |= doc.source_kind == "synthetic"
            else:
                doc = QuoteV2.model_validate(raw)
                entry.synthetic |= doc.synthetic
            # Store only typed inputs, not the caller's report or ignored fields.
            entry.payload = doc.model_dump(mode="json", exclude_unset=True)
            models[i] = doc
        except ValidationError as exc:
            first = exc.errors(include_input=False, include_context=False)[0]
            location = (
                ".".join(map(str, first["loc"]))
                if first["type"] != "extra_forbidden"
                else ""
            )
            entry.error = f"字段 {location[:90] or '根节点'} 不符合 v2 输入要求（{first['type']}），请检查后重导"
            entry.payload = {}
    snapshot = [entry.model_dump() for entry in entries]
    key = digest(snapshot)
    if batch.batch_id is not None and key != batch.batch_id:
        raise ValueError("批次摘要已改变。请用原始文件重新核对")
    editable = {str(i) for i, d in models.items() if isinstance(d, ScanV2)}
    if batch.edits and (
        batch.source is None
        or not batch.edits.keys() <= editable
        or any(not text.strip() or len(text) > 10000 for text in batch.edits.values())
    ):
        raise ValueError("修订须对应存档中有效的核对行，正文限 1 至 10000 字")
    return entries, models, snapshot, key


def cross_checks(models: dict[int, Document], entries: list[Entry]):
    """Check aliases and conflicting receipts across files. Never borrow a price."""
    quarantine = defaultdict(set)
    for synthetic in (True, False):
        docs = {
            i: d for i, d in models.items() if entries[i - 1].synthetic == synthetic
        }
        proofs = [p for d in docs.values() for p in d.evidence]
        windows = source_windows(proofs, {d.source_ref for d in docs.values()})
        receipts = {}
        conflicting = set()
        scoped = defaultdict(dict)
        qualifications = defaultdict(set)
        for proof in proofs:
            if receipts.setdefault(proof.evidence_id, proof) != proof:
                conflicting.add(proof.evidence_id)
            scoped[proof.scope.model_dump_json()][proof.evidence_id] = proof
        for d in docs.values():
            if isinstance(d, ScanV2) and d.scope.complete():
                for term, value in d.qualifications.items():
                    if value is not None:
                        qualifications[d.scope.model_dump_json(), term].add(value)
        ambiguous = {
            scope for (scope, _), values in qualifications.items() if len(values) > 1
        }
        for i, d in docs.items():
            if not d.evidence:
                continue
            if any(p.evidence_id in conflicting for p in d.evidence):
                quarantine[i].add("同批凭证编号对应不同内容，请核实原件和修订")
            if any(not active_source(windows, p, d.observed_at) for p in d.evidence):
                quarantine[i].add(
                    "来源链含非独立、跨范围、无效或不同时有效的材料，请核对原件"
                )
            if not d.scope or not d.observed_at or not d.scope.complete():
                continue
            if d.scope.model_dump_json() in ambiguous:
                quarantine[i].add("同一范围包含相反的资格，请先拆分适用条件再核对")
            bases = (
                {d.price_basis}
                if isinstance(d, ScanV2)
                else (
                    {"pay_now"}
                    if any(f.kind == "deposit" for f in d.flows)
                    else {"total", "pay_now"}
                )
            )
            applicable = [
                p
                for p in scoped[d.scope.model_dump_json()].values()
                if p.price_basis in bases
                and p.independent(d.scope, d.source_ref, d.observed_at)
                and active_source(windows, p, d.observed_at)
            ]
            prices = {p.amount_fen for p in applicable if p.amount_fen is not None}
            if isinstance(d, ScanV2):
                declared = {c for p in d.evidence for c in p.mandatory_conditions}
                if any(
                    not declared.issuperset(p.mandatory_conditions) for p in applicable
                ):
                    quarantine[i].add(
                        "同一范围其他有效依据含额外必要条件，请补全依据后再核对"
                    )
            if len(prices) > 1:
                quarantine[i].add(
                    "同范围、同时有效的收银凭证金额冲突，请按活动与交易条件拆分"
                )
    return quarantine


def retest(req: ScanV2, record: dict, edit: str | None):
    """Recheck an evidence-only suggestion both as a candidate and as the new page."""
    if edit is not None:
        revision = scan_v2(req.model_copy(update={"candidate_copy": edit.strip()}))
    elif req.candidate_copy and record["revision_check"]["status"] != "ready":
        revision = scan_v2(req.model_copy(update={"candidate_copy": ""}))
    else:
        revision = record
    check = revision["revision_check"]
    test = {"status": check["status"], "reasons": check["reasons"]}
    if check["status"] != "ready" or not revision["usable_copy"]:
        return test, None
    text = revision["usable_copy"]
    revised = req.model_copy(
        update={
            "visible_stimulus": VisibleStimulus(display_title=text),
            "candidate_copy": text,
            "revision": req.revision + 1,
        }
    )
    result = scan_v2(revised)
    if (
        result["blockers"]
        or result["gap_fen"] != 0
        or result["verification_state"] != "verified"
        or not result["usable_copy"]
    ):
        return {
            "status": "blocked",
            "reasons": result["blockers"] or ["price_mismatch"],
        }, None
    return test, {
        "text": text,
        "gap_fen": 0,
        "analysis_id": result["analysis_id"],
        "revision": result["revision"],
    }


def review(i, entry, doc, quarantine, edit):
    row = {
        "index": i,
        "label": entry.label,
        "synthetic": entry.synthetic,
        "warnings": entry.warnings.copy(),
        "error": entry.error,
        "kind": "invalid",
        "status": "invalid",
        "sku": None,
        "platform": None,
        "gap_fen": None,
        "advertised_fen": None,
        "verified_fen": None,
        "calculated_fen": None,
        "result": None,
        "duplicate_of": None,
        "retest": None,
        "repair": None,
        "codes": [],
        "text": "",
    }
    if doc is None:
        return row
    scan = isinstance(doc, ScanV2)
    row.update(
        kind="scan" if scan else "quote",
        sku=doc.scope.sku_id if doc.scope else None,
        platform=doc.scope.platform if doc.scope else None,
    )
    if not scan and not row["sku"]:
        row["sku"] = (
            doc.lines[0].sku_id if len(doc.lines) == 1 else f"{len(doc.lines)} 行购物篮"
        )
    if quarantine:
        row["warnings"].extend(sorted(quarantine))
        row.update(status="block", codes=["source_conflict"])
        return row
    try:
        result = scan_v2(doc) if scan else evaluate_quote(doc)
    except (ValueError, ArithmeticError):
        row.update(error="金额、优惠顺序或资金事件不可计算，请核对原始记录")
        return row
    row["result"] = result
    if len(json.dumps(result, ensure_ascii=False).encode()) > 2 * 1024**2:
        row.update(result=None, error="该条明细超过 2 MiB，请拆分输入或使用单件核对")
        return row
    state = result["verification_state"]
    verified = result["verified_price_fen"]
    codes = [code for f in result["findings"] for code in f["tags"]]
    if state != "verified":
        codes.append(state)
    blocked = state == "conflict"
    if scan:
        row["text"] = _collect_visible_text(doc.visible_stimulus)
        check = result["revision_check"]
        codes.extend(check["reasons"])
        row.update(
            advertised_fen=result["advertised_price_fen"],
            gap_fen=result["gap_fen"],
            calculated_fen=result["calculated_price_fen"],
        )
        blocked |= check["status"] == "blocked" or any(
            f["severity"] == "high" for f in result["findings"]
        )
        if result["eligibility"]["eligible"] is False:
            blocked = True
        if result["rejected_evidence"]:
            row["warnings"].append("存在被排除的依据，请核对来源、范围和取证时间")
        if not row["warnings"] and state == "verified":
            row["retest"], row["repair"] = retest(doc, result, edit)
    else:
        row["advertised_fen"] = doc.advertised_price_fen
        if result["status"] != "quoted":
            codes.append(result["status"])
        elif len(result["scenarios"]) == 1:
            scenario = result["scenarios"][0]
            row.update(
                calculated_fen=scenario["checkout_pay_now_fen"],
                gap_fen=scenario["advertised_gap_fen"],
            )
        else:
            codes.append("multiple_scenarios")
        if result["excluded"]:
            codes.append("excluded_rules")
    gap = row["gap_fen"]
    if gap is None:
        codes.append("not_comparable")
    elif gap != 0:
        codes.append("price_mismatch")
        blocked |= gap > 0 and verified is not None
    row["verified_fen"] = verified
    row["codes"] = list(dict.fromkeys(codes))
    row["status"] = (
        "block" if blocked else "review" if codes or row["warnings"] else "consistent"
    )
    return row


def run_batch(batch: Batch):
    entries, models, source, key = documents(batch)
    quarantine = cross_checks(models, entries)
    seen = {}
    rows = []
    size = len(json.dumps(source, ensure_ascii=False).encode())
    if size > MAX_BODY - 16384:
        raise ValueError("批次输入过大，请分批核对")
    for i, entry in enumerate(entries, 1):
        row = review(i, entry, models.get(i), quarantine[i], batch.edits.get(str(i)))
        if i in models:
            first = seen.setdefault(
                (entry.synthetic, digest(models[i].model_dump(mode="json"))), i
            )
            row["duplicate_of"] = first if first != i else None
        size += len(json.dumps(row, ensure_ascii=False).encode())
        if size > MAX_REPORT:
            raise ValueError("报告超过 32 MiB，请拆成较小的批次")
        rows.append(row)
    counts = Counter(r["status"] for r in rows)
    summary = {k: counts[k] for k in ["block", "review", "consistent", "invalid"]}
    summary.update(
        total=len(rows),
        unique=len(seen),
        synthetic=sum(r["synthetic"] for r in rows),
        verified=sum(r["verified_fen"] is not None for r in rows),
        verified_real=sum(
            r["verified_fen"] is not None and not r["synthetic"] for r in rows
        ),
        repaired=sum(bool(r["repair"]) and r["status"] != "consistent" for r in rows),
    )
    return {
        "batch_version": 1,
        "batch_id": key,
        "source": source,
        "edits": batch.edits,
        "summary": summary,
        "rows": rows,
    }


def respond(raw):
    try:
        batch = Batch.model_validate(parse_json(raw.decode("utf-8-sig")))
    except (TypeError, ValueError, RecursionError):
        raise HTTPException(
            422, "输入格式错误，请检查编码、字段及文件数量（1 至 200 份）"
        ) from None
    try:
        return JSONResponse(run_batch(batch), headers={"Cache-Control": "no-store"})
    except (ValidationError, UnicodeError, RecursionError):
        raise HTTPException(422, "批次内容无效，请检查字段和字符编码") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/api/compliance/batch")
async def batch_review(request: Request):
    raw = bytearray()
    async for block in request.stream():
        if len(raw) + len(block) > MAX_BODY:
            raise HTTPException(413, "批次超过 16 MiB，请分批导入")
        raw.extend(block)
    return await run_in_threadpool(respond, raw)
