"""Pair independently scoped CSV records for the existing v2 promotion scanner."""

from __future__ import annotations

import csv
import io
import re
from collections import Counter, defaultdict
from datetime import datetime

from pydantic import ValidationError

from .scan_v2 import Evidence, ScanV2, Scope

SCOPE_FIELDS = {
    "平台": "platform",
    "店铺": "shop",
    "商品编号": "product_id",
    "规格编号": "sku_id",
    "规格": "specs",
    "数量": "quantity",
    "地区": "region",
    "渠道": "channel",
    "资格": "eligibility",
    "服务": "service",
    "活动时段": "period",
}
QUALIFICATIONS = {"会员": "member", "已领券": "coupon", "可交旧": "trade_in"}
PAGE_COLUMNS = (
    "案例编号",
    "页面来源",
    "采集时间",
    "页面原文",
    "候选稿",
    "金额口径",
    *SCOPE_FIELDS,
    *QUALIFICATIONS,
    "合成演示",
)
PROOF_COLUMNS = (
    "凭证编号",
    "凭证来源",
    "原始来源",
    "来源类型",
    "取证时间",
    "有效截止",
    "复核状态",
    "金额口径",
    "金额元",
    "必要条件",
    "已含服务",
    *SCOPE_FIELDS,
    "合成演示",
)
KINDS = {
    "收银台": "verified_checkout",
    "实付凭证": "verified_receipt",
    "结算事件": "settlement_event",
    "商家规则": "merchant_rule",
    "宣传截图": "page_capture",
    "本地识别": "local_ocr",
    "人工转录": "manual_transcription",
    "模型估算": "model_estimate",
}
REVIEW = {"已确认": "confirmed", "待确认": "pending", "已拒绝": "rejected"}
BASIS = {"总价": "total", "本次应付": "pay_now"}
Row = dict[str, str]


def _rows(text: str, columns: tuple[str, ...], table: str) -> list[Row]:
    if not isinstance(text, str) or "\x00" in text or "\ufffd" in text:
        raise ValueError(f"{table}表请使用 UTF-8 逗号分隔的 CSV")
    if len(text.encode("utf-8", errors="replace")) > 4 * 1024**2:
        raise ValueError(f"{table}表不能超过 4 MiB")
    reader = csv.reader(
        io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True
    )
    try:
        header = [name.strip() for name in next(reader, [])]
        optional = set(QUALIFICATIONS) if table == "页面" else set()
        if (
            len(header) != len(set(header))
            or set(columns) - set(header) - optional
            or set(header) - set(columns)
        ):
            raise ValueError(f"{table}表列名缺失、重复或多余，请使用对应模板")
        rows = []
        for record in reader:
            if not record:
                continue
            if len(rows) >= 200:
                raise ValueError(f"{table}表最多支持 200 条数据")
            if len(record) != len(header):
                raise ValueError(
                    f"{table}表第 {reader.line_num} 行列数不符，请检查分隔符和引号"
                )
            rows.append(dict(zip(header, (v.strip() for v in record), strict=True)))
        return rows
    except csv.Error:
        raise ValueError(
            f"{table}表第 {reader.line_num} 行 CSV 格式错误，请检查引号或字段长度"
        ) from None


def _choice(row: Row, field: str, options: dict[str, str]) -> str:
    if row[field] not in options:
        raise ValueError(f"{field}请填写{'、'.join(options)}")
    return options[row[field]]


def _scope(row: Row) -> Scope:
    if row["合成演示"] not in {"是", "否"}:
        raise ValueError("合成演示必须明确填写是或否")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", row["数量"]):
        raise ValueError("数量须为 1 至 9 位正整数")
    fields = {key: row[col] for col, key in SCOPE_FIELDS.items()}
    scope = Scope.model_validate(
        {**fields, "quantity": int(row["数量"]), "currency": "CNY"}
    )
    if not scope.complete():
        raise ValueError("交易范围必须逐项明确，不能使用未知值或通配符")
    return scope


def _group(row: Row) -> tuple[str, ...]:
    return (*(row[k] for k in SCOPE_FIELDS), row["合成演示"])


def _ambiguous_groups(pages: list[Row]) -> set[tuple[str, ...]]:
    # Explicitly contradictory user states make a shared scope insufficient
    # to identify the right checkout, even when the scope text is identical.
    seen = defaultdict(set)
    for page in pages:
        for field in QUALIFICATIONS:
            if page.get(field) in {"是", "否"}:
                seen[_group(page), field].add(page[field])
    return {group for (group, _), values in seen.items() if len(values) > 1}


def _qualifications(page: Row) -> dict[str, bool | None]:
    values = {"": None, "是": True, "否": False}
    result = {}
    for field, name in QUALIFICATIONS.items():
        text = page.get(field, "")
        if text not in values:
            raise ValueError(f"{field}请填是、否或留空")
        result[name] = values[text]
    return result


def _timestamp(row: Row, field: str) -> datetime:
    text = row[field]
    if re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,6})?)?"
        r"(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])",
        text,
    ):
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            pass
    raise ValueError(f"{field}须为带时区的有效时间，例如 2026-06-01T12:00:00+08:00")


def _fen(value: str) -> int:
    if not re.fullmatch(r"[0-9]{1,14}(\.[0-9]{1,2})?", value):
        raise ValueError("金额元须为非负数字，最多两位小数，不含币符或千分位")
    whole, _, cents = value.partition(".")
    return int(whole + cents.ljust(2, "0"))


def _proof(row: Row, scope: Scope) -> Evidence:
    kind = _choice(row, "来源类型", KINDS)
    if not row["金额元"] and kind != "merchant_rule":
        raise ValueError("缺少凭证金额元")
    if not any(row[k] for k in ("金额元", "必要条件", "已含服务")):
        raise ValueError("商家规则至少填写金额、必要条件或已含服务")
    start = _timestamp(row, "取证时间")
    end = _timestamp(row, "有效截止") if row["有效截止"] else None
    if end and end <= start:
        raise ValueError("有效截止须晚于取证时间")
    return Evidence(
        scope=scope,
        source_kind=kind,
        evidence_id=row["凭证编号"],
        source_ref=row["凭证来源"],
        original_source_ref=row["原始来源"] or None,
        observed_at=start,
        valid_until=end,
        review_state=_choice(row, "复核状态", REVIEW),
        price_basis=_choice(row, "金额口径", BASIS),
        amount_fen=_fen(row["金额元"]) if row["金额元"] else None,
        mandatory_conditions=row["必要条件"].split("|") if row["必要条件"] else [],
        included_services=row["已含服务"].split("|") if row["已含服务"] else [],
    )


def _aliases(row: Row) -> set[str]:
    return {row["凭证编号"], row["凭证来源"], row["原始来源"]} - {""}


def _blocked_refs(
    pages: list[Row],
    proofs: list[Row],
    valid: dict[int, Evidence],
    observed: datetime,
    synthetic: str,
) -> set[str]:
    # Build the source graph before splitting by scope. A rejected OCR row can
    # still identify an alias used by a different, seemingly valid receipt.
    links: dict[str, set[str]] = defaultdict(set)
    blocked = {row["页面来源"] for row in pages}
    rule_sources = set()
    payment_sources = set()
    for i, row in enumerate(proofs):
        refs = _aliases(row)
        for ref in refs:
            links[ref].update(refs)
        item = valid.get(i)
        if (
            item is None
            or row["合成演示"] != synthetic
            or item.review_state != "confirmed"
            or item.source_kind
            in {"page_capture", "local_ocr", "manual_transcription", "model_estimate"}
            or item.observed_at > observed
            or (item.valid_until and item.valid_until <= observed)
        ):
            blocked.update(refs)
        elif item.source_kind == "merchant_rule":
            rule_sources.update(refs)
        else:
            payment_sources.update(refs)
    # A renamed rule is still only a rule. Treat the shared source chain as
    # ambiguous rather than upgrading either record to a checkout.
    blocked.update(rule_sources & payment_sources)
    todo = list(blocked)
    while todo:
        new = links[todo.pop()] - blocked
        blocked.update(new)
        todo.extend(new)
    return blocked


def _failure(label: str, row: Row, error: str) -> dict:
    return {
        "label": label,
        "payload": {},
        "warnings": [],
        "error": error,
        "synthetic": row["合成演示"] != "否",
    }


def _message(exc: ValueError) -> str:
    if isinstance(exc, ValidationError):
        return "编号、范围、金额或文字格式不符，请检查必填项、长度及特殊字符"
    return str(exc)


def parse_tables(pages: str, proofs: str | None = None) -> list[dict]:
    """Return page requests in input order, then explicit failures for unused receipts."""
    page_rows = _rows(pages, PAGE_COLUMNS, "页面")
    if not page_rows:
        raise ValueError("页面表至少填写一条数据")
    proof_rows = (
        [] if proofs is None or proofs == "" else _rows(proofs, PROOF_COLUMNS, "凭证")
    )
    ids = Counter(r["凭证编号"] for r in proof_rows)
    scopes: dict[int, Scope] = {}
    valid: dict[int, Evidence] = {}
    errors: dict[int, str] = {}
    for i, row in enumerate(proof_rows):
        try:
            scopes[i] = _scope(row)
            if ids[row["凭证编号"]] > 1:
                raise ValueError("凭证编号重复，请保留唯一原始记录或明确修订编号")
            valid[i] = _proof(row, scopes[i])
        except ValueError as exc:
            errors[i] = _message(exc)
    cases = Counter(row["案例编号"] for row in page_rows)
    ambiguous = _ambiguous_groups(page_rows)
    matched: set[int] = set()
    result = []
    for n, page in enumerate(page_rows, 1):
        label = page["案例编号"]
        if not label or len(label) > 100 or any(c in label for c in "\r\n?#"):
            result.append(_failure(f"页面第 {n} 条", page, "请填写简短的匿名案例编号"))
            continue
        if cases[label] > 1:
            result.append(
                _failure(label, page, "案例编号重复，请为每份页面使用不同的案例编号")
            )
            continue
        try:
            scope = _scope(page)
            observed = _timestamp(page, "采集时间")
            basis = _choice(page, "金额口径", BASIS)
            qualifications = _qualifications(page)
            conflicting = _group(page) in ambiguous
            blocked = _blocked_refs(
                page_rows, proof_rows, valid, observed, page["合成演示"]
            )
            warnings = []
            if conflicting:
                warnings.append(
                    "同一交易范围的资格自述冲突，请分开标注资格范围后重新核对"
                )
            attached = []
            used = set()
            for i, proof_scope in scopes.items():
                if proof_scope != scope:
                    continue
                item = proof_rows[i]
                prefix = f"凭证第 {i + 1} 条"
                if i in errors:
                    warnings.append(f"{prefix}无效，请修正后重算")
                    continue
                proof = valid[i]
                if item["合成演示"] != page["合成演示"]:
                    warnings.append(f"{prefix}与页面的演示标记不一致，已隔离")
                    continue
                used.add(i)
                if conflicting:
                    continue
                if proof.price_basis != basis:
                    warnings.append(f"{prefix}金额口径不符，已排除")
                elif proof.review_state != "confirmed":
                    warnings.append(f"{prefix}未经确认，已排除")
                elif proof.observed_at > observed:
                    warnings.append(f"{prefix}晚于页面采集时间，已排除")
                elif proof.valid_until and proof.valid_until <= observed:
                    warnings.append(f"{prefix}已过期，已排除")
                elif blocked.intersection(_aliases(item)):
                    warnings.append(
                        f"{prefix}来源链含宣传材料、非独立或无效记录，已排除"
                    )
                else:
                    attached.append(proof)
            if len(attached) > 64:
                raise ValueError("同范围适用凭证超过 64 条，请先核对重复记录")
            if not attached and not warnings:
                warnings.append("没有匹配凭证，请补充同交易范围的独立依据")
            request = ScanV2(
                scan_version=2,
                source_kind="page_capture",
                visible_stimulus={"display_title": page["页面原文"]},
                source_ref=page["页面来源"],
                candidate_copy=page["候选稿"],
                scope=scope,
                observed_at=observed,
                price_basis=basis,
                qualifications=qualifications,
                evidence=attached,
            )
            result.append(
                {
                    "label": label,
                    "payload": request.model_dump(mode="json", exclude_unset=True),
                    "error": None,
                    "warnings": warnings,
                    "synthetic": page["合成演示"] == "是",
                }
            )
            matched.update(used)
        except ValueError as exc:
            result.append(_failure(label, page, _message(exc)))
    for i, row in enumerate(proof_rows):
        if i not in matched:
            result.append(
                _failure(
                    f"凭证第 {i + 1} 条",
                    row,
                    errors.get(i, "没有匹配页面，请检查完整交易范围与演示标记"),
                )
            )
    return result
