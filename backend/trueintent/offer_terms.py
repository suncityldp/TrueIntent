"""Bind each explicit total to its own audience. Reject unmodelled qualifications."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from itertools import pairwise, product

PROFILES = tuple("".join(bits) for bits in product("01", repeat=3))
ALL = frozenset(PROFILES)
MEMBER, COUPON, TRADE = (frozenset(p for p in ALL if p[i] == "1") for i in range(3))

# Only a positive, exact, one-off total is a usable price. A discount, a range,
# or an unexplained audience restriction cannot be interpreted as a promise.
_NUMBER = re.compile(
    r"(?:人民币|RMB|CNY|¥)?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?(?:元整|元|块钱|块)?",
    re.IGNORECASE,
)
_SEPARATOR = re.compile(r"[;。!|\n/、]+")
_COMPLEX = re.compile(
    r"低至|最低|封顶|最高|至多|起步|起售|起价|预估|预计|参考|区间|大约|左右|起[售购]?($|[;,。!])|[~—–～至\-][¥0-9]|每期|分期|押金|定金|订金|尾款|补贴|返现|赠品|[另加]收|抵扣|以旧换新补|多款|[A-Z]款|每月|[0-9]折|或更低|最高可|不超过|[0-9]起|[元块]起"
)
_M = r"(?:注册)?会员"
_C = (
    r"(?:领(?:取)?(?:店铺|平台|优惠|活动|专属)?券|有券|用券|持券|使用优惠券|持有优惠券)"
)
_T = r"(?:交(?:回)?旧(?:机)?|以旧换新|旧机换新|换旧|旧机回收|回收旧机)"
# Match longer phrases first, before their positive suffixes.
_ATOMS = [
    (
        r"(?:无需|无须|不需要|不用|不要求|不限|免)(?:是|成为)?(?:"
        + _M
        + "|"
        + _C
        + "|"
        + _T
        + ")",
        ALL,
    ),
    (r"非会员|无会员|不是会员|未入会|未注册会员|非VIP|会员除外", ALL - MEMBER),
    (
        r"未(?:曾)?领(?:取)?(?:优惠|店铺|平台)?券|无券|没(?:有)?领券|不(?:领券|用券)|未用券|未持券|没有券|未使用优惠券",
        ALL - COUPON,
    ),
    (
        r"(?:未|不|没有|没|不能|无法|不可|不愿|未能)"
        + _T
        + r"|无旧机|不换新|不参加以旧换新",
        ALL - TRADE,
    ),
    (r"会员|已入会|入会|VIP", MEMBER),
    (r"全场|全店|本店|本商品|商品|实际|今天|今日|当前", ALL),
    (_C + r"|券后|券已领", COUPON),
    (r"(?:参加|参与|可以|能|愿意|可提供)?" + _T, TRADE),
    (
        r"不限人群|所有人|全体|全员|任何人|人人|通用|统一|大家|全客群|不限资格|无门槛|无条件|无要求|不限|普通|日常|常规|常规售价|正常|平时|标准|默认|基础|一般|其他人群通用",
        ALL,
    ),
]
_RULES = [(re.compile(pattern, re.IGNORECASE), mask) for pattern, mask in _ATOMS]
_FILLER = re.compile(
    r"到手总价|最终到手|结算总价|实际支付|应付总额|到手|实付|总价|结算|支付|付款|售价|应付|现价|一口价|活动价|成交价|直购价|买入价|直接购买|购买|价格|价为|价|专享|特享|仅享|专属|可享受|享受|优惠价|适用于|只适用|适用|需要|必须|仅限|限于|限定|仅需|仅售|只需|只要|可得|生效|有效|若为|如果|如已|客户|顾客|用户|买家|消费者|人群|资格|同时满足|满足|条件|仅对|仅|可|享|对|后|时|为|人|需|须|且已|已|限|再|均|的|则|可用|:|,|。|!|·"
)
_OPS = re.compile(r"并且|而且|同时|以及|或者|或是|[和与且并加+&或()]")
_TRIM = " ,;。!、/|\n\t:"


class Unclear(ValueError):
    pass


def _tokens(text):
    tokens = []
    i = 0
    while i < len(text):
        for pattern, mask in _RULES:
            match = pattern.match(text, i)
            if match:
                tokens.append(mask)
                i = match.end()
                break
        else:
            op = _OPS.match(text, i)
            filler = _FILLER.match(text, i)
            if op:
                s = op[0]
                tokens.append(s if s in "()" else "|" if "或" in s else "&")
                i = op.end()
            elif filler:
                i = filler.end()
            else:
                raise Unclear("存在未识别的限定词，请分行写明会员、领券或交旧条件")
    return tokens


def _condition(text):
    tokens = _tokens(text)
    if not tokens:
        return ALL
    i = 0

    def read(depth):
        nonlocal i
        if depth > 8:
            raise Unclear("条件嵌套过多")
        prev = None
        operator = None
        need = True
        while i < len(tokens) and tokens[i] != ")":
            token = tokens[i]
            i += 1
            if token in ("&", "|"):
                if need:
                    raise Unclear("条件连接符缺少前项")
                if operator and operator != token:
                    raise Unclear("且与或混用，请用括号明确条件")
                operator = token
                need = True
                continue
            if token == "(":
                value = read(depth + 1)
                if i == len(tokens):
                    raise Unclear("条件括号不完整")
                i += 1
            else:
                value = token
            if prev is None:
                prev = value
            else:
                # A neutral word such as 日常价 doesn't introduce an AND
                # beside an explicitly parenthesised requirement.
                if not need and value == ALL:
                    continue
                if not need and prev == ALL:
                    prev = value
                    continue
                if not need and operator == "|":
                    raise Unclear("并列条件存在歧义，请加括号")
                operator = operator or "&"
                prev = prev & value if operator == "&" else prev | value
            need = False
        if need or not prev:
            raise Unclear("资格条件缺失或互相冲突")
        return prev

    profiles = read(0)
    if i != len(tokens):
        raise Unclear("条件括号不完整")
    return profiles


def _pieces(line):
    matches = list(_NUMBER.finditer(line))
    if not matches:
        raise Unclear("有无法归属到单一金额的文字，请把条件和金额写在同一行")
    if len(matches) > 16:
        raise Unclear("单行价档过多，请拆成独立商品")
    cuts = [0]
    for left, right in pairwise(matches):
        middle = line[left.end() : right.start()]
        if not middle:
            raise Unclear("连续金额无法绑定适用条件")
        if middle.count(",") > 1 or re.search(
            r"(?:会员|券|交旧|以旧换新)[^,)]*(?:普通|日常|常规|全员)", middle
        ):
            raise Unclear("两档价格之间的条件归属不明，请用分号分隔每档")
        if "," in middle:
            cut = middle.index(",") + 1
        elif middle.startswith("(") and ")" in middle:
            cut = middle.index(")") + 1
        elif re.match(
            r"(?:非会员|未交旧|未领券|无券|会员|领券|券后|交旧|普通|日常|全员)", middle
        ):
            cut = 0
        else:
            raise Unclear("多个金额的边界不明确，请用分号分隔")
        cuts.append(left.end() + cut)
    cuts.append(len(line))
    for i, match in enumerate(matches):
        prefix = line[cuts[i] : match.start()].strip(_TRIM)
        tail = line[match.end() : cuts[i + 1]].strip(_TRIM)
        number = match[0]
        if not re.search(
            "[¥元块]|RMB|CNY|人民币", number, re.IGNORECASE
        ) and not re.search(r"价|到手|付款|实付|应付|仅需|仅售|享", prefix):
            raise Unclear("数字没有标明人民币价格")
        if re.search(r"[0-9][,\.][0-9]", line) and (
            prefix.endswith(".") or tail.startswith(".")
        ):
            raise Unclear("金额格式不明确")
        digits = re.search(r"[0-9][0-9,.]*", number)[0].replace(",", "")
        fen = int(Decimal(digits) * 100)
        if fen > 9_007_199_254_740_991:
            raise Unclear("金额超出可核对范围")
        # A price between two fragments must never join them into a new
        # qualification (e.g. 领100元券), or price admission instead of the item.
        if re.match(r"(?:领|入会|开通|购券|买券|注册|加购|办会员)", tail) or re.search(
            r"(?:领|领取|买|购|入会|开通会员|办会员|会员费|优惠券|券面额)$", prefix
        ):
            raise Unclear("金额可能是券面额、入会费或领券费用，请单列商品到手总价")
        profiles = _condition(prefix + "," + tail)
        yield {
            "clause": line[cuts[i] : cuts[i + 1]].strip(_TRIM),
            "profiles": sorted(profiles),
            "amount_fen": fen,
        }


# A price can be present without being an offer. Exclude only complete, standalone
# statements with an explicit role. Keep them in the review trail, including the amount.
_OTHER_PRICE = re.compile(
    r"(?P<boundary>^|[,;。!\n])(?P<context>"
    r"(?:上周|昨日|昨天|上月|上次)(?:活动)?(?:到手价|售价|成交价)|"
    r"(?:网传|误传)(?:到手价|售价)|"
    r"(?:可选(?:延保|安装|上门|配送)(?:服务)?|赠品单独)(?:售价|价格|价))"
    r"(?P<price>¥?[0-9]+(?:\.[0-9]{1,2})?元)(?P<refuted>有误|不实)?(?=[,;。!\n]|$)"
)


def parse_offers(text: str):
    """Parse independently of receipts; never backfill an audience using checkout data."""
    clean = unicodedata.normalize("NFKC", text)
    if re.search(r"[0-9][^\S\n]+[0-9]", clean):
        return {
            "clauses": [],
            "promised_by_profile": {},
            "unresolved": "金额内含空白，请检查价格边界",
        }
    clean = re.sub(r"[^\S\n]+", "", clean.replace("\r", "\n"))
    clean = clean.translate(
        str.maketrans({"【": "(", "】": ")", "[": "(", "]": ")"})
    ).strip(_TRIM)
    ignored = []

    def separate(m):
        rumor = m["context"].startswith(("网传", "误传"))
        if rumor != bool(m["refuted"]):
            return m[0]
        ignored.append(m[0].strip(_TRIM))
        return m["boundary"]

    clean = _OTHER_PRICE.sub(separate, clean).strip(_TRIM)
    clauses = []
    try:
        prices = list(_NUMBER.finditer(clean))
        if len(prices) > 1 and (
            re.search(r"均(?:仅|须|为|需|限|应|要)", clean)
            or re.search(
                r"(?:会员|交旧|券|换新)(?:专享|专属|限定|价)?:(?![0-9¥])"
                r"|(?:只限|仅限|限于|仅对)[^0-9:;,]+[,:](?![0-9¥])|(?:专享|专属|限定|除外),",
                clean[: prices[-2].end()],
            )
        ):
            raise Unclear("多档价格的共同条件不明确，请把适用条件写在每档金额旁")
        if re.search(r"(?:^|[;,。!\n])领(?:取)?券¥?[0-9]", clean) and re.search(
            r"(?:券后|用券后|领券后)(?:到手|价|实付|结算|¥|[0-9])", clean
        ):
            raise Unclear("领券金额与券后总价同时出现，请明确券面额和到手价")
        if not clean or _COMPLEX.search(clean):
            raise Unclear("含非确定报价、其他费用或未支持的付款口径，需单独核对")
        if re.search(r"\d,(?=\d)(?!\d{3}(?!\d))|\d\.\d{3,}|\d{17,}", clean):
            raise Unclear("请检查金额千分位和小数位")
        for line in _SEPARATOR.split(clean):
            if line.strip(_TRIM):
                clauses.extend(_pieces(line))
        if not clauses or len(clauses) > 24:
            raise Unclear("请提供 1 至 24 个同款人民币总价")
    except Unclear as exc:
        return {"clauses": [], "promised_by_profile": {}, "unresolved": str(exc)}
    promise = {}
    for item in clauses:
        for p in item["profiles"]:
            promise[p] = min(item["amount_fen"], promise.get(p, item["amount_fen"]))
    return {
        "clauses": clauses,
        "promised_by_profile": promise,
        "unresolved": None,
        "ignored": ignored,
    }
