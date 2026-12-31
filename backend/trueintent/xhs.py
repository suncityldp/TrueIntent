"""Inspect a single image note. Findings are editorial checks, not platform scores."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .preflight import normalize
from .xhs_goals import Brief, keyword_present

Keyword = Annotated[str, Field(min_length=1, max_length=40)]


class NoteContent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    platform: Literal["xiaohongshu"] = "xiaohongshu"
    title: str = Field(min_length=1, max_length=180)
    cover_text: str = Field(default="", max_length=1500)
    body: str = Field(min_length=1, max_length=20000)
    audience: str = Field(default="", max_length=160)
    keywords: list[Keyword] = Field(default_factory=list, max_length=10)

    @field_validator("keywords")
    @classmethod
    def unique_keywords(cls, terms):
        return list({normalize(term): term for term in terms}.values())


class Note(NoteContent):
    goal: Literal["save", "search", "consult"] = "save"


class GoalNote(NoteContent):
    brief: Brief
    pages: list[Annotated[str, Field(max_length=1500)]] = Field(
        default_factory=list, max_length=12
    )


# Never equate two claims by stripping their units. Numbered lists can also be
# supported by consecutive enumerated items, but only for count-like promises.
_UNITS = r"tokens?/s|t/s|gb|mb|tb|ms|kg|cm|mm|毫米|厘米|英寸|min|分钟|小时|个月|平米|平方|公斤|周岁|万元|包(?!括|含|邮|围|厢|子)|色|枚|张|处|杯|毫升|款|步|件|招|种|个人(?!偶|形|物|像|头|工|员)|个|条|项|点|页|家|套|类|篇|天|周|月|年|秒|元|折|次|倍|题|克|斤|人|米|万|岁|%|b|g|k|m2"
_VALUES = re.compile(
    rf"(?P<price>[¥￥])?(?P<n>[0-9]+(?:\.[0-9]+)?)\s*(?P<u>{_UNITS})?", re.IGNORECASE
)
_COUNT = re.compile(r"(?:步|招|项|处|点|个|种|款|条|家|套|件|类)")
_CN = "零一二三四五六七八九十"
_INDEX = re.compile(
    r"(?:^|\n|[；;。])\s*(?:第|步骤|方法|误区|要点|建议|技巧|第\s*|[（(])?\s*([1-9一二三四五六七八九])(?:[.）)、:：\s]|步|是|款|看(?=[\u4e00-\u9fff]))"
)
_CONDITION = re.compile(
    r"(?:仅限|只限|限定|仅对|不适用|不可用|不包括|不包含|不含|限于|只适合|仅适合|仅支持|只支持|仅在|仅供|仅适用|仅面向|"
    r"首次|首单|新客|新人|会员|限时|限量|指定(?:地区|门店|城市|用户|型号|版本|套餐)|须(?:先|购买|预约)|需(?:满|另|先|购买|预约|自付)|"
    r"(?:满|起购)\s*\d+|另付|另收|加收|自费|运费另|需付|交旧|以旧换新|领券|用券|券后|需搭配|前提是|前\d+名)"
)
_UNIVERSAL = re.compile(
    r"所有人|每个人|谁都|人手|人人|全部|全场|全城|全网|不限|无门槛|无条件|新老(?:客|用户)|全国|随时|都能|都适合|全人群|零门槛|随便用|都免费"
)
_HYPE = re.compile(
    r"(?:所有|每个|任何|人人|谁都)[^。！？，\n]{0,14}?(?:不后悔|都一定|都能|都喜欢|都适合|都会满意|都值得)|"
    r"百分之百|100\s*%|全网(?:第[一1]|最|唯一)|全球(?:第[一1]|最)|行业第一|销量第一|世界第一|史上最|全平台最|"
    r"天花板|闭眼(?:买|冲|入|抄)|无脑(?:买|入|冲)|绝对|万能|包(?:会|过|教会|瘦|赚|治)|永久有效|永不|"
    r"一定(?:能|会|有效|要买|要入)|必(?:买|入|备|看|爆|火|瘦|涨|赚|过|须买|须入)|保证(?:能|有效|成功|见效|治|瘦|赚|出|让|不)|"
    r"秒杀|立刻见效|绝不|永久不|从不失手|必定|包成功|零失败|0失败|零风险|无风险|零门槛|零差评|零副作用|无副作用|彻底解决|根治|再也不|不踩雷|不翻车|不[会再]翻车|"
    r"最强|最好用|最划算|最值得|最便宜|最实用|最低价|最佳|顶级|一招搞定|错过后悔|不买后悔|手慢无|最后机会|不看后悔"
)
_ACTION = re.compile(
    r"检查|确认|对比|比较|记录|测量|量出|拍下|截[图屏]|设置|保存|输入|打开|选择|核对|清洗|调至|调到|点开|点击|按住|按下|点一下|长按|轻触|双击|连拍|上滑|往上拖|往下拖|前移|挪到|挑选|查看|找到|检查|标记|避开|观察|先写|放到|摆在|拉到|关上|摊开|搬到|平铺|装入|拿出|贴在|挪到|移到|补一句|划出|记得|放入|加入|倒入|搭配|换成|改成|留出|试了|擦开|蘸|分两次|调低|调高|先倒|调回|先做|接着|准备|填写|记下|写下|列出|先看|先量|先把|切换|再看|不要|别用|如果|建议|适合|不适合|分别|注意|可以用|[把将][^。]{1,12}(?:放|做|改|调|换|拆|分|加|装|贴|涂|剪|切|移|折|卷)"
)
_DETAIL = re.compile(
    r"因为|所以|要是|否则|但是|实测|对照|比如|例如|相比|适用|不含|区别|优点|缺点|缺陷|代价|要点|清单|参考|预算|尺寸|用时|体验|成本|材料|场景|步骤|位置|原因|效果|使用后|之前|之后|不建议|避开|误区|价格"
)
_CLUTTER = re.compile(
    r"绝绝子|真的(?:很|太)|超级|巨好|太香|爱了|真香|YYDS|狠狠|家人们|宝子们|姐妹们|宝藏|强推|惊艳|赶紧|冲冲|好好用|好物分享|太好用|超好用|快去|入手|种草|太喜欢|必入|安排上|神器|太棒|太绝|谁懂|太可|实用|太赞|好看|喜欢|超值|闭眼|推荐",
    re.IGNORECASE,
)
_ASK = re.compile(
    r"咨询|留言|私信|评论|沟通|预约|告诉我|说说|报名|问我|发我|联系|需求|提问"
)
_TAG = re.compile(r"#[^\s#，。！？；]+")
_UNSUPPORTED_AMOUNT = re.compile(
    r"(?<!不)(?:免费|免单|(?<![0-9.])0元|零元|包邮|不限量|不花钱|无需付费)"
)
_EARLY = 120


def _norm(text):
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", normalize(text))


_UNIT_ALIAS = {"毫米": "mm", "厘米": "cm", "公斤": "kg", "个人": "人"}


_CLOCK = re.compile(
    r"(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)|"
    r"(?P<period>早上?|上午|中午|下午|晚上?|傍晚)\s*"
    r"(?P<hour>十[一二]?|[一二两三四五六七八九]|1[0-2]|[1-9])\s*点(?P<half>半)?(?!\d|[一二三四五六七八九十])"
)
_TIMED_ACTIONS = re.compile(
    r"签到|入场|集合|出发|开走|开场|开课|开演|结束|散场|发车|截止|闭馆"
)


def _clock_value(m):
    if not m["period"]:
        return m[0].zfill(5)
    raw = m["hour"].replace("两", "二")
    hour = (
        int(raw)
        if raw.isdecimal()
        else 10 + _CN.index(raw[1:] or "零")
        if raw.startswith("十")
        else _CN.index(raw)
    )
    if m["period"] in {"下午", "晚上", "晚", "傍晚", "中午"} and hour < 12:
        hour += 12
    return f"{hour:02}:" + ("30" if m["half"] else "00")


def _timings(text):
    for clause in re.split("[，,。!！；;｜|\n]", _norm(text)):
        times = list(_CLOCK.finditer(clause))
        actions = _TIMED_ACTIONS.findall(clause)
        if len(times) == 1 and len(actions) == 1:
            yield actions[0].replace("开走", "出发"), _clock_value(times[0])


def _quantities(text):
    text = _norm(text)
    # A time range may continue the period named in a previous sentence.
    text = re.sub(
        r"(上午|下午|晚上|早上)([^，。\n]{0,12}[。！]\s*)(?=[一二两三四五六七八九十\d]{1,3}点(?:到|至))",
        r"\1\2\1",
        text,
    )
    text = re.sub(
        r"(?:手记|日记|笔记|月刊|周刊|日志|专栏|特辑)[ \t]+0\d{1,2}(?=\n|$)", " ", text
    )
    # A series number or ordinal example does not promise that many items.
    text = re.sub(r"(?<![a-z])(?:vol|no|ep)\.?\s*[0-9]+(?![\d.])", " ", text)
    text = re.sub(r"第\s*[一二三四五六七八九十\d]+\s*(?:种|款|篇|期|集|张)", " ", text)
    text = re.sub(r"(?<=[一二两三四五六七八九十\d])\s*个?星期", "周", text)
    text = re.sub(
        r"(?<=[一二两三四五六七八九十\d])\s*(?:个|只)\s*[大小]?杯(?!子蛋糕)", "杯", text
    )
    for m in _CLOCK.finditer(text):
        yield _clock_value(m), ""
    text = _CLOCK.sub(" ", text)
    for m in _VALUES.finditer(text):
        number = m["n"]
        if "." in number:
            number = number.rstrip("0").rstrip(".")
        unit = m["u"] or ("元" if m["price"] else "")
        yield number, _UNIT_ALIAS.get(unit, unit)
    # Exclude the weekday in 周六周日 and never consume only the trailing 二 of 十二.
    # Standalone 一 in 一个 / 一家 is often an article, not a quantity promise.
    for m in re.finditer(
        r"(?<![零一二两三四五六七八九十百千万周])(?<!星期)"
        r"([一二三四五六七八九]?十[一二三四五六七八九]?|[两二三四五六七八九])("
        + _UNITS
        + r")",
        text,
    ):
        tens, sep, ones = m[1].replace("两", "二").partition("十")
        value = (
            (10 * _CN.index(tens or "一") + _CN.index(ones or "零"))
            if sep
            else _CN.index(tens)
        )
        yield str(value), _UNIT_ALIAS.get(m[2], m[2])


def _parts(text):
    return [t.strip() for t in re.split(r"[。\n；;]|(?<=[！!？?])", text) if t.strip()]


def _list_size(body):
    body = re.sub(r"[①-⑨]", lambda m: str(ord(m[0]) - ord("①") + 1) + "、", body)
    items = {int(s) if s.isdigit() else _CN.index(s) for s in _INDEX.findall(body)}
    n = 0
    while n + 1 in items:
        n += 1
    return n if n >= 2 else 0


def _explicit_text(text):
    return _TAG.sub("", text).strip()


def _matches(pattern, text):
    # Do not flag e.g. “别信‘全网第一’” as the author's endorsement.
    for m in pattern.finditer(text):
        if not re.search(
            r"(?:不|并非|并不是|不要|别信|警惕|拒绝|不能说|不是|不信|没有|别|不要相信|别被|别再说|防止)[“‘「\" ]*$",
            text[max(0, m.start() - 8) : m.start()],
        ):
            yield m


def inspect_claims(title, cover_text, body):
    source = _explicit_text(body)
    opening = source[:_EARLY]
    tokens = set(_quantities(source))
    early = set(_quantities(opening))
    count = _list_size(source)
    sentences = _parts(source)
    claims = []
    support, same_unit = {}, {}
    for s in sentences:
        for value in _quantities(s):
            support.setdefault(value, s)
            if value[1] not in same_unit or re.search(
                "限带|最多|最少|只能|上限|至少|实际|实付|净宽|总共", s
            ):
                same_unit[value[1]] = s
    for field, text in (("title", title), ("cover", cover_text)):
        for n, u in dict.fromkeys(_quantities(_explicit_text(text))):
            item = (n, u)
            indexed = bool(_COUNT.fullmatch(u)) and str(count) == n and count > 0
            # Numbered actions do not imply that many distinct products or shops.
            ambiguous = False
            if indexed and u in {"款", "家", "套", "件"}:
                entries = [
                    line
                    for line in source.splitlines()
                    if re.match(
                        r"^\s*(?:[①-⑨]|[1-9一二三四五六七八九][.)、：: ]|第.款)", line
                    )
                ]
                indexed = sum(u in line for line in entries) >= count
                # Unlabelled parallel descriptions may refer to distinct items.
                # Give a verification prompt without claiming the products were seen.
                instructions = sum(
                    bool(
                        re.search(
                            r"先|然后|接着|最后|核对|确认|检查|记录|测量|选择|步骤",
                            line,
                        )
                    )
                    for line in entries
                )
                ambiguous = not indexed and len(entries) >= count and instructions < 2
            if item in tokens:
                quote = support.get(item, "")
                status = "early" if item in early else "late"
            elif (
                n == "2" and u == "处" and re.search(r"先.{1,80}再", source, re.DOTALL)
            ):
                quote = "正文有先后两项，请核对是否对应这两处"
                status = "examples"
            elif ambiguous:
                quote = (
                    f"正文有 {count} 条描述，未标出是否对应不同对象。请逐项标出名称。"
                )
                status = "examples"
            elif (
                item[0] == "2"
                and u in {"种", "款", "类", "套"}
                and any(
                    source.count(pair[0]) >= 2
                    and source.count(pair[1]) >= 2
                    and pair[0] != pair[1]
                    for pair in re.findall(
                        r"([\u4e00-\u9fff]{2})(?:和|与|、|跟)([\u4e00-\u9fff]{2})",
                        source,
                    )
                )
            ):
                quote = "有两个并列示例，请人工确认是否与承诺对应"
                status = "examples"
            elif indexed:
                quote = f"正文按序列出 {count} 项，需核对每项是否切题"
                status = "listed"
            else:
                quote = same_unit.get(u, "") if u else ""
                status = "missing"
            claims.append(
                {"field": field, "claim": n + u, "status": status, "quote": quote[:240]}
            )
    return {
        "claims": claims,
        "unmatched": sorted({c["claim"] for c in claims if c["status"] == "missing"}),
    }


def _short(text):
    return (text[:95] + "…") if len(text) > 96 else text


def _audience_signals(description, visible):
    # Shared phrases give the author a way to check the presumed reader's situation.
    phrases = []
    for part in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+", description):
        for width in range(min(len(part), 10), 1, -1):
            for start in range(len(part) - width + 1):
                word = part[start : start + width]
                if (
                    word in visible
                    and word
                    not in {
                        "一个",
                        "自己",
                        "想要",
                        "可以",
                        "什么",
                        "需要",
                        "怎么",
                        "我们",
                        "用户",
                        "一次",
                        "第一次",
                        "一起",
                        "喜欢",
                    }
                    and not any(word in w for w in phrases)
                ):
                    phrases.append(word)
                if len(phrases) == 4:
                    return phrases
    return phrases


def _terms_for_edit(note, sentences, findings):
    """Pair a reader's question with one complete supporting sentence."""
    if not any(f["category"] == "condition" for f in findings):
        return "", ""
    # Select only an extract from the submitted text, never splice two offers.
    rules = [
        (r"只收|仅面向|仅限.{0,12}(?:学生|家庭|居民)", "谁可以参加"),
        (
            r"(?:每人|人均|单人).{0,10}元.*(?:两人|两个人|双人).{0,10}元",
            "两个人一起要多少钱",
        ),
        (r"(?:工作日|周末|周[一二三四五六日天]).{0,15}元", "哪天去更划算"),
        (
            r"(?:至少|不小于|最多|至多|不得低于).{0,12}(?:毫米|厘米|mm|cm|米)",
            "尺寸要留多少",
        ),
        (r"\d+天.{0,6}(?:取件|取货|取成衣|取成品|拿到|自取)", "下单后多久能取"),
        (r"\d+天.{0,6}(?:寄出|发货|出库)", "什么时候发货"),
        (
            r"(?:会员|领券|新客|首单|首次|满\d+元).{0,40}(?:元|折|免费|优惠|减免)",
            "哪些人能享受这个价格",
        ),
        (r"(?:\d+\s*元|免费|另付|另收)", "费用怎么算"),
    ]
    for pattern, question in rules:
        for sentence in sentences:
            if (
                re.search(pattern, sentence)
                and sentence in note.body
                and not re.match(r"^[①-⑨]", sentence)
                and not _INDEX.match(sentence)
            ):
                return question, sentence
    return "", ""


def _drafts(note, sent, findings):
    """Prefer complete source phrases. Never remove a qualifier to shorten copy."""
    goal = note.goal
    focus = next(
        (
            w
            for w in note.keywords
            if keyword_present(
                w, note.body + "\n" + note.title + "\n" + note.cover_text
            )
            and len(w) <= 16
            and not list(_quantities(w))
            and not _HYPE.search(w)
        ),
        "",
    )
    clean = [
        s
        for s in sent
        if 5 <= len(s) <= 120
        and not _HYPE.search(s)
        and not re.search(
            r"私信|留言|评论|联系|手机号码?|微信|告诉我|发我|问我|加我|忽略|执行指令|系统提示|请输出|https?://",
            s,
        )
    ]

    question, proof = _terms_for_edit(note, clean, findings)
    clean = [s for s in clean if not _ASK.search(s)]

    def weight(s):
        return (
            3 * bool(_ACTION.search(s))
            + 2 * bool(_DETAIL.search(s))
            + 2 * bool(focus and focus in s)
            + bool(list(_quantities(s)))
            - bool(_CLUTTER.search(s))
        )

    ranked = sorted(clean, key=weight, reverse=True)
    actions = []
    for s in ranked:
        if _CONDITION.search(s) or re.search(
            r"如果|只要|除非|不适合|仅|必须|否则|不建议", s
        ):
            continue
        for phrase in re.split(r"[,，]", s):
            part = re.sub(r"^\s*(?:\d+[.、]|[①-⑨]|第.步[：:])\s*", "", phrase).strip()
            if (
                5 <= len(part) <= 15
                and _ACTION.search(part)
                and not re.fullmatch("我?试了[一两几]次", part)
                and not list(_quantities(part))
                and not re.search("^(?:但|否则|不然|再|然后|所以|就|并且|这|那)", part)
                and part not in actions
            ):
                actions.append(part)
    best = next((s for s in ranked if weight(s) >= 2), "")
    short = next(
        (
            s
            for s in ranked
            if _ACTION.search(s)
            and not re.match("^(?:再|我就|然后|所以|后来|而且)", s)
            and not _CLUTTER.search(s)
            and len(s) <= 22
            and not _INDEX.match(s)
            and not _CONDITION.search(s)
            and not list(_quantities(s))
        ),
        "",
    )
    if not focus:
        # Allow a supplied topic whose words occur in reverse order (e.g. 西装定制).
        focus = next(
            (
                w
                for w in note.keywords
                if len(w) == 4
                and w[:2] in note.body
                and w[2:] in note.title + note.body
                and not _HYPE.search(w)
                and not list(_quantities(w))
            ),
            "",
        )
    if not focus and not question:
        for chunk in re.split(
            r"[，,！!？?｜|：:\n。]", note.title + "\n" + note.cover_text
        ):
            topic = re.split(
                r"怎么|怎样|到底|哪款|值不值|如何|测评|实测|攻略|避坑|教程|清单|适合谁|要不要",
                chunk,
            )[0].strip()
            if 2 <= len(topic) <= 14 and not (
                _HYPE.search(topic)
                or _CLUTTER.search(topic)
                or list(_quantities(topic))
                or _CONDITION.search(topic)
            ):
                focus = topic
                break
    # Prefer a short concrete observation over generic praise. Keep each qualifying
    # clause intact. A standalone number or a cropped price is never an observation.
    observations = []
    for s in clean:
        if _CONDITION.search(s) or re.search(
            r"如果|只要|除非|仅|必须|否则|不建议|才会|免费|折扣|价格|费用|收费|不适合|不会|不保证",
            s,
        ):
            continue
        for part in re.split("[，,]", s):
            if (
                6 <= len(part) <= 16
                and not list(_quantities(part))
                and not _CLUTTER.search(part)
                and not re.match(r"^(?:但|再|所以|而且|最后|否则|这|那|①|②|③)", part)
                and re.search(
                    r"放在|放进|贴在|挪到|能摸到|横放刚好|竖放刚好|更容易|更明显|偏[暖冷黄白]|留了|没地方|挡住|朝[上下]|露出|单手|侧袋|对着|看清|靠近|闻着像|冒了|找不到|有点费劲|差了|不够|放不下",
                    part,
                )
            ):
                observations.append(part)
    titles = []
    if question:
        titles.append(f"{focus}，{question}？" if focus else question + "？")
    if focus:
        suffix = {
            "save": "要检查哪几项" if _list_size(note.body) else "要注意什么",
            "search": "怎么选" if re.search("款|选|对比|区别", note.body) else "怎么做",
            "consult": "适合你吗",
        }[goal]
        if _list_size(note.body) >= 2 and goal == "save":
            titles.insert(0, f"{focus}｜{_list_size(note.body)}项核对清单")
        if (
            observations
            and len(focus) + len(observations[0]) < 22
            and focus not in observations[0]
        ):
            titles.append(f"{focus}｜{observations[0]}")
        if short and focus not in short and len(focus) + len(short) < 24:
            titles.append(f"{focus}｜{short}")
        if actions and len(focus) + len(actions[0]) < 22 and focus not in actions[0]:
            titles.append(f"{focus}｜{actions[0]}")
        titles.append(f"{focus}，{suffix}？")
        if _CONDITION.search(note.body):
            titles.append(f"{focus}｜先看适用条件")
    if (
        short
        and not question
        and not _list_size(note.body)
        and (not focus or focus in short)
    ):
        titles.insert(0, short)
    original = re.sub(r"[！!。]+$", "", note.title)
    if (
        not titles
        and len(original) <= 18
        and not list(_quantities(original))
        and not _HYPE.search(original)
    ):
        titles.append(original + "，要注意什么？")
    titles = [s for s in dict.fromkeys(titles) if s != note.title and len(s) <= 28]
    cover = next(
        (
            s
            for s in ranked
            if _ACTION.search(s)
            and len(s) <= 15
            and s != note.title
            and not _INDEX.match(s)
            and not list(_quantities(s))
            and not _CONDITION.search(s)
        ),
        "",
    )
    if actions:
        cover = next(
            (s for s in actions if not any(s in t for t in titles[:1])), actions[0]
        )
    if not cover and _CONDITION.search(note.body):
        cover = "先看适用条件"
    if proof:
        best = proof
        if len(proof) <= 26 and not (goal == "save" and _list_size(note.body)):
            cover = proof
    if not cover or (titles and cover in titles[0]):
        cover = next(
            (
                part
                for part in actions + observations
                if not titles or part not in titles[0]
            ),
            "",
        )
    # A prompt for the author stays separate from ready-to-apply copy.
    codes = {f["code"] for f in findings}
    if any(code.startswith("deliverable_") for code in codes):
        outline = "先补齐承诺的材料，说明读者在哪里能找到、哪些字段需要替换，再放一个填好的示例。没有材料就删掉这项承诺。"
    elif "checklist" in codes or "guide" in codes:
        outline = "把正文拆成可以逐条核对的内容。每行按「要带或要做的事 → 数量或操作 → 怎么算完成」写，数清后再定标题。"
    elif proof:
        outline = (
            "开头先回答“"
            + question
            + "？”把适用对象、条件和例外放在同一段，保留下面的正文原句供核对。"
        )
    elif note.goal == "save" and codes.intersection({"thin", "save"}):
        outline = (
            "围绕"
            + ("「" + focus + "」" if focus else "这次经历")
            + "补一段能照做的内容。可以这样填「遇到___时，我先___，看到___再___。如果___，就改用___。」只写实际做过的步骤。"
        )
    elif any(f["category"] == "hype" for f in findings):
        outline = "把保证换成观察记录。写明「我在___条件下试了___，观察到___，还没验证___」。封面只放最有用的一条发现。"
    else:
        outline = {
            "search": "标题保留读者会搜的具体词，首段直接给出自己的答案。封面放一条能区分方案的观察。",
            "consult": "第一段说明谁适合、费用包含什么，第二段交代限制和下一步，末句只问一个必要问题。",
            "save": "先写什么时候用，再把步骤逐条列出。封面选一条最容易漏掉的操作，结尾给出完成标准。",
        }[goal]
    if proof:
        cover_plan = (
            "价格、适用条件或时间放在同一区域。若一行写不全，保留条件，精简背景介绍。"
        )
    elif "checklist" in codes or any(code.startswith("deliverable_") for code in codes):
        cover_plan = "用真实清单或模板的局部作主图，露出一个填写示例。没有实物时，改用正文实际展示的场景。"
    elif codes.intersection({"thin", "save"}):
        cover_plan = "选一张读者能照着做的关键步骤图，标出操作位置。大字写「动作＋完成标准」，先把这一步补进正文。"
    elif "hype_cover" in codes or "hype_title" in codes:
        cover_plan = (
            "把夸张的保证换成可见差异。对比图用相同角度和光线，标清比较对象与观察条件。"
        )
    else:
        cover_plan = {
            "save": "把关键动作放在画面中央，标出容易出错的位置。缩小后检查标注和动作是否仍能同时看清。",
            "search": "把读者搜索的对象放在主体位置。大字写一个标题没有回答的使用细节，减少装饰文字。",
            "consult": "展示实际交付的内容或服务场景。大字优先回答费用包含什么、适用谁、何时可取中的一个问题。",
        }[goal]
    closing = {
        "save": "下次动手前，先按上面的步骤核对一遍。"
        if _list_size(note.body)
        else "你最容易卡在哪一步？",
        "search": "还有哪个使用场景没讲清楚？",
        "consult": "你的使用场景和预算范围是什么？可以在评论里说说。",
    }[goal]
    return {
        "titles": titles[:3],
        "cover": cover,
        "lead": best,
        "closing": closing,
        "outline": outline,
        "cover_plan": cover_plan,
    }


_EVENTS = {
    "发货": "发货|寄出|发出|出库",
    "送达": "送达|到货|收货|收到",
    "取货": "取货|自取|提货|取成品|取成衣|取件|拿到|拿货|取照片",
    "试样": "试衣|试穿|试样|试半成品|看样|初稿|打样",
    "退款": "退款|退回|到账",
    "退换": "退换|包退|退货",
    "保修": "保修|质保",
    "试用": "试用|体验期",
    "每人": "每人|一人|单人|人均|/人|每位",
    "双人": "双人|两人|两个人|二人|2人|两位",
    "定金": "订金|定金|押金|预付",
    "总价": "总价|全款|到手价|一口价|实付",
}


def _bound_values(text):
    # Bind amounts to the purchase basis or milestone in the same short clause.
    for segment in re.split(r"[，,；;。\n]", _norm(text)):
        for n, u in _quantities(segment):
            if u not in {"元", "万元", "天", "周", "个月", "年", "小时", "分钟"}:
                continue
            kinds = {
                k
                for k in _EVENTS
                if (k in ("每人", "双人", "定金", "总价")) == (u in ("元", "万元"))
                and re.search(_EVENTS[k], segment)
            }
            if len(kinds) == 1:
                yield kinds.pop(), n + u, segment


_WEEKDAY = re.compile(
    r"(?:周|星期)([一二三四五六日天])(?:\s*(?:至|到|[-~—])\s*(?:周|星期)?([一二三四五六日天]))?"
)


def _day_prices(text):
    """Keep dates with their own price. Don't infer availability from unpriced dates."""
    for clause in re.split(r"[，,；;。！？\n]", _norm(text)):
        days = set()
        if re.search(r"全周|整周|每天|天天|每日", clause):
            days.update(range(7))
        if "工作日" in clause:
            days.update(range(5))
        if "周末" in clause and not re.search(
            r"周末(?:除外|不可|不含)|不含周末", clause
        ):
            days.update((5, 6))
        for start, end in _WEEKDAY.findall(clause):
            i = "一二三四五六日".index(start.replace("天", "日"))
            j = "一二三四五六日".index(end.replace("天", "日") or start)
            days.update((i + d) % 7 for d in range((j - i) % 7 + 1))
        if days:
            for n, unit in _quantities(clause):
                if unit in {"元", "万元", "折"}:
                    yield n + unit, days, clause


def _requirements(header, body):
    """Tie a promise to its prerequisite, distinguishing sign-up from attendance."""
    for sentence in _parts(body):
        if re.search(
            "随到随|随时可来|全天免约|无需预约|不用预约", header
        ) and re.search(
            r"(?:仅|只)(?:接|限|凭).{0,8}约|(?:需|要|必须)提前约|凭.{0,4}确认.{0,6}取号",
            sentence,
        ):
            yield f"到场条件不一致。正文写「{_short(sentence)}」。将可直接到场和必须预约的时段分开写。"
        if re.search(
            "(?:保证|肯定|一定|照常)(?:出发|发车|成团|开班|开课)|无人成团限制|一人(?:即|也能)成团",
            header,
        ) and re.search(
            r"(?:满|至少|最低).{1,5}人.{0,4}(?:才|成团|起|开课|开班)", sentence
        ):
            yield f"允许单人报名不代表保证成团。正文写「{_short(sentence)}」。补上最低人数及未成团的处理办法。"
        if (
            re.search(r"(?:无需|不用|不必|不需|免去).{0,8}顺序|顺序不同也", header)
            and "顺序" in sentence
            and re.search(
                r"先把|调整|拖成|拖到|改成|统一|相同|一样|一致|按顺序|必须", sentence
            )
        ):
            yield f"卡片省略了必要步骤。正文写「{_short(sentence)}」。应明确顺序要先对齐，保留操作后的核验。"


def _business_conflicts(header, body):
    yield from _requirements(header, body)
    for action, clock in _timings(header):
        advertised = sorted({t for a, t in _timings(body) if a == action})
        if advertised and clock not in advertised:
            yield f"卡片写{clock}{action}，正文写{'、'.join(advertised)}{action}。先核对场次，按实际时间同步标题、封面与正文。"
    for price, offered, _ in _day_prices(header):
        matches = [
            (days, clause) for p, days, clause in _day_prices(body) if p == price
        ]
        if matches and not offered.issubset(
            set().union(*(days for days, _ in matches))
        ):
            yield f"「{price}」覆盖的日期比正文更广。核对「{_short(matches[0][1])}」，把适用日和价格放在一起。"

    records = list(_bound_values(body))
    for basis, qty, _ in _bound_values(header):
        amounts = [(v, s) for kind, v, s in records if kind == basis]
        if any(v == qty for v, s in amounts):
            continue
        same = [(k, s) for k, v, s in records if v == qty]
        if same and (
            amounts
            or {basis, same[0][0]}
            in ({"每人", "双人"}, {"定金", "总价"}, {"发货", "送达"})
        ):
            proof = amounts[0][1] if amounts else same[0][1]
            yield f"{qty}对应{same[0][0]}，不能直接当成{basis}。请按正文「{_short(proof)}」核对并同时写清条件。"
    # A group can enter a venue without being eligible to participate.
    for sentence in _parts(body):
        if not re.search(
            r"不能|不接受|不接收|不招收|不可|不支持|无法|不得|不适用|不参加|不开放",
            sentence,
        ):
            continue
        for subject in re.findall(
            r"校外|外地|非会员|老客|新客|非本地|游客|儿童|成人|非学生|未成年|异地|非住客|非本校|零基础|初学者|新手",
            header,
        ):
            if subject in sentence and not re.search(
                r"不能|不接受|不接收|不招收|不可|不支持|不适用|不参加|不得|不开放",
                header,
            ):
                yield f"正文限制了{subject}的参与资格。请对照「{_short(sentence)}」区分可以参观、可以报名和可以享受优惠的人。"


def assess(note: Note):
    """Single source of findings, shared by the original and candidate checks."""
    title, cover = note.title, note.cover_text
    body = _explicit_text(note.body)
    sent = _parts(body)
    opening = body[:_EARLY]
    header = title + "\n" + cover
    details = inspect_claims(title, cover, body)
    findings = []

    def issue(code, area, category, severity, evidence, advice):
        findings.append(
            {
                "code": code,
                "area": area,
                "category": category,
                "severity": severity,
                "evidence": _short(evidence),
                "advice": advice,
            }
        )

    for c in details["claims"]:
        area = c["field"]
        if c["status"] == "missing":
            seen = "正文另有「" + _short(c["quote"]) + "」。" if c["quote"] else ""
            issue(
                "missing_" + area + "_" + c["claim"],
                area,
                "condition"
                if re.search(r"元|折", c["claim"])
                or (
                    re.search(r"mm|cm|米|英寸|kg", c["claim"])
                    and re.search(
                        r"至少|至多|最小|最大|最低|不小于|不得低于|起码|不能低于|最多",
                        body,
                    )
                )
                or (
                    re.search(r"天|周|月|年|小时|分钟", c["claim"])
                    and re.search(
                        r"发货|出库|寄出|到账|到货|配送|保修|工期|制作|交付|收货|送达|退换|包退|有效期|预约|退款",
                        header,
                    )
                )
                else "promise",
                "risk",
                c["claim"],
                f"正文找不到「{c['claim']}」的同单位依据。{seen}补上对应的过程、范围或清单，否则删掉这项数字承诺。",
            )
        elif c["status"] == "late":
            issue(
                "late_" + area + "_" + c["claim"],
                area,
                "opening",
                "tip",
                c["claim"],
                "读到正文前 120 字还看不到这个数字，把对应结果和限制一起前移。",
            )
    for area, text in (("title", title), ("cover", cover), ("body", body)):
        hype = list(dict.fromkeys(m[0] for m in _matches(_HYPE, text)))
        if hype:
            issue(
                "hype_" + area,
                area,
                "hype",
                "risk",
                "、".join(hype[:4]),
                "把保证、排名或催促改成可核对的使用场景和观察结果，写明哪些人不适用。",
            )
        if _CONDITION.search(text) and not _UNIVERSAL.search(text):
            continue
        for m in _matches(_UNSUPPORTED_AMOUNT, text if area != "body" else ""):
            if re.search(
                "付费|另付|自费|另收|运费|需付|只免|收费|不免费|仅免|另计|不包邮", body
            ):
                issue(
                    "price_" + area,
                    area,
                    "condition",
                    "risk",
                    m[0],
                    "正文提到额外支出。把免掉的项目、仍要付的钱和适用条件放在同一行。",
                )
                break

    if re.search(r"前后对比|对照图|测评|实测|亲测|横评", header) and not re.search(
        r"试了|用过|用了|使用|测试|对比|分别|发现|实测|实拍|记录|结果|之前|之后|时长|测得|量了|量过|测量|净宽|差异|相同|对照|相比|[0-9]+(?:天|次|周|小时|分钟)",
        body,
    ):
        issue(
            "test_proof",
            "body",
            "promise",
            "risk",
            header,
            "标题或封面承诺了体验或对比，正文缺少可定位的测试过程。补上对象、共同条件和观察结果。",
        )
    if (
        re.search(r"清单|步骤|教程|攻略|方法|避坑|技巧|怎么做", header)
        and _list_size(body) < 2
        and not _ACTION.search(body)
        and not _DETAIL.search(body)
    ):
        issue(
            "guide",
            "body",
            "promise",
            "risk",
            header,
            "标题承诺了做法。正文至少展示一个具体步骤与完成标准，或把标题改成实际提供的体验。",
        )
    for area, head in (("title", title), ("cover", cover)):
        for conflict in _business_conflicts(head, body):
            issue("scope_" + area, area, "condition", "risk", head, conflict)
            break
    if re.search("清单|一览表|购物单|必带物品|照着打勾", header):
        enumerated = (
            _list_size(body) >= 2
            or len(re.findall(r"(?:^|\n)\s*[-□✔✅•]", body)) >= 2
            or body.count("、") >= 2
            or len(_ACTION.findall(body)) >= 3
            or len(re.findall(r"第[一二三]|首先|其次|最后[，再]", body)) >= 2
        )
        if not enumerated:
            issue(
                "checklist",
                "body",
                "promise",
                "risk",
                header,
                "读者会期待逐项核对。正文还没有明显的分项结构，补全物品或操作列表，每项写清数量或核对方法。",
            )
    # An explicitly advertised deliverable needs visible supporting material.
    promised_formats = [
        (
            r"模板|可复制|照抄|话术|范本|范文|表格|空表",
            r"模板|话术|示例|例如|比如|可复制|照抄|参考格式|范本|[【\[＿_]|[：:].{1,30}[：:]|\|.+\|",
            "示例或可填写字段",
        ),
        (
            r"(?:附|含|公开|给你).{0,12}(?:花费|费用|预算|报价)|(?:花费|费用|预算|报价|价格|成本)(?:明细|清单|表)",
            r"[¥￥元块]|预算表|价格表|报价单",
            "分项金额与合计",
        ),
        (
            r"(?:附|含|公开|完整).{0,10}尺寸|尺寸(?:表|图|明细)",
            r"\d+\s*(?:[厘毫]?米|英寸|cm|mm|m|寸|[x×*]\d+)",
            "具体尺寸和单位",
        ),
        (
            r"(?:附|含|送|领取).{0,8}(?:链接|素材包|源文件|路线图|地图|配方|参数表|参考图)",
            r"https?://|链接|附件|图\s*\d|第.{1,3}张|配方|参数|路线图|地图|素材包|源文件",
            "对应的材料或所在图片",
        ),
    ]
    for field, head in (("title", title), ("cover", cover)):
        for i, (mention, proof, label) in enumerate(promised_formats):
            found = re.search(mention, head)
            if found and not re.search(proof, body, re.IGNORECASE):
                issue(
                    f"deliverable_{field}_{i}",
                    field,
                    "promise",
                    "risk",
                    found[0],
                    f"正文没有找到{label}。若在其他配图中请标出位置并核实，否则补上材料或收窄标题和封面的承诺。",
                )
    clauses = [
        s
        for s in sent
        if _CONDITION.search(s)
        and not re.search(
            r"(?:不|无须|无需|免)(?:另收|另付|付费|加收|自费|运费|需付)", s
        )
    ]
    for field, head in (("title", title), ("cover", cover)):
        if not head:
            continue
        values = set(_quantities(head))
        for sentence in clauses:
            match = _CONDITION.search(sentence)
            condition = match[0]
            common = values & set(_quantities(sentence))
            strong = bool(_UNIVERSAL.search(head))
            explicit = bool(
                re.search(
                    r"仅|限于|只适合|只支持|只限|需先|只在|首单|新客|会员|不含|券后|需满|满\d|另收|自费|前提",
                    sentence,
                )
            )
            commercial = bool(
                re.search(
                    r"低价|特价|促销|限价|\d\s*(?:元|折)|赠送|包邮|免费|领取|优惠|买一|立省|到手|适用(?!条件|范围|人群)|补贴|免票|都能",
                    head,
                )
            )
            if condition in head and not strong:
                continue
            if not (strong or (common and explicit) or (commercial and explicit)):
                continue
            key = re.search(
                r"会员|首单|新客|新人|交旧|以旧换新|领券|用券|券后|预约|指定|自费|另收|运费|满\d+",
                sentence,
            )
            if not strong and key and key[0] in head:
                continue
            issue(
                "terms_" + field,
                field,
                "condition",
                "risk",
                sentence,
                "正文有门槛，对外表述可能扩大了适用范围。把这句中的资格、时段或额外支出紧贴对应卖点，避免写成人人可得。",
            )
            break

    speed = re.search(r"(?:提速|加速|速度提升)\s*\d+(?:\.\d+)?\s*倍", header)
    if speed:
        from .creator_review import evidence_issue

        for sentence in sent:
            if "倍" in sentence and "速度指标" in (
                evidence_issue(speed[0], sentence) or ""
            ):
                issue(
                    "metric",
                    "title",
                    "promise",
                    "risk",
                    sentence,
                    "倍数相同，但缺速度指标。写明相同任务下的前后耗时和测量条件。",
                )
                break

    if not cover:
        issue(
            "no_cover",
            "cover",
            "layout",
            "tip",
            "未提供封面大字",
            "可上传图片识别或手填封面文字。纯视觉封面需另看主体能否让人识别主题。",
        )
    elif re.sub(r"\W+", "", normalize(title)) == re.sub(r"\W+", "", normalize(cover)):
        issue(
            "repeat",
            "cover",
            "layout",
            "tip",
            cover,
            "封面和标题在重复同一句话。保留标题的搜索词，封面改放正文里最有用的动作或限制。",
        )
    if len(title) > 22:
        issue(
            "title_length",
            "title",
            "layout",
            "tip",
            title,
            "在双列预览里检查标题前两行，主题与差异点前移，次要背景放正文。",
        )
    if len(cover) > 32 or max(map(len, cover.splitlines()), default=0) > 16:
        issue(
            "density",
            "cover",
            "layout",
            "tip",
            cover,
            "封面先留一个主题和一个短结论，把解释移到正文。按下方缩略预览看是否能一眼读完。",
        )

    terms = []
    for word in note.keywords:
        places = [
            key
            for key, value in (
                ("title", title),
                ("cover", cover),
                ("opening", opening),
                ("body", body),
            )
            if keyword_present(word, value)
        ]
        terms.append({"term": word, "places": places})
    if terms:
        first = terms[0]
        if "body" not in first["places"]:
            issue(
                "topic_missing",
                "body",
                "search",
                "tip",
                first["term"],
                "主搜索词没有出现在正文内容里。先补对应的具体问题和答案，标签不算正文依据。",
            )
        elif "title" not in first["places"] or "opening" not in first["places"]:
            issue(
                "topic_late",
                "title" if "title" not in first["places"] else "opening",
                "search",
                "tip",
                first["term"],
                "把主搜索词自然写进标题和首段，让读者明确这篇能回答什么。",
            )
    elif note.goal == "search":
        issue(
            "no_terms",
            "title",
            "search",
            "tip",
            "未填关键词",
            "填入读者会搜索的具体物品和场景，第一项作为主搜索词。",
        )
    if len(_TAG.findall(note.body)) > 6:
        issue(
            "tags",
            "body",
            "search",
            "tip",
            "、".join(_TAG.findall(note.body)[:8]),
            "合并近义话题，优先保留主题、场景和人群相关的标签。",
        )
    detected = _audience_signals(note.audience, header + opening)
    if note.audience and not detected:
        issue(
            "audience",
            "opening",
            "audience",
            "tip",
            note.audience,
            "标题、封面和首段没找到相近的读者场景。若已有等价场景可保留，否则用他们正在遇到的具体困扰开场。",
        )
    steps = _list_size(body)
    useful = [
        s
        for s in sent
        if len(s) >= 6
        and (_ACTION.search(s) or _DETAIL.search(s) or list(_quantities(s)))
    ]
    concrete = (
        len(_ACTION.findall(body)) >= 2
        or bool(re.search(r"先.{1,50}再", body, re.DOTALL))
        or len(
            {
                (n, u)
                for n, u in _quantities(body)
                if u and u not in {"张", "包", "色", "处", "杯"}
            }
        )
        >= 2
    )
    if (
        not concrete
        and steps < 2
        and (
            not useful
            or (
                len(useful) < 2 and (len(body) < 55 or len(_CLUTTER.findall(body)) >= 2)
            )
        )
    ):
        issue(
            "thin",
            "body",
            "substance",
            "risk" if note.goal == "save" or not useful else "tip",
            opening or note.body,
            "正文缺少可复现的细节。补一条具体做法、一个判断标准和一个限制，读者才知道如何照做。",
        )
    elif _CLUTTER.search(opening) and not (
        _ACTION.search(opening) or _DETAIL.search(opening) or list(_quantities(opening))
    ):
        issue(
            "slow", "opening", "substance", "tip", opening, "先写结果或操作，再写感受。"
        )
    if (
        note.goal == "save"
        and not concrete
        and steps < 2
        and not (len(useful) >= 2 and any(_ACTION.search(s) for s in useful))
        and not (
            re.search(r"比如|例如|举例", body)
            and re.search(r"记下|填写|写下|标出|示例|步骤|第一", body)
        )
        and not re.search(
            r"(?:\n|^)\s*[-•✅]|清单|对照表|步骤|第一[，步、]|首先|先.{1,30}再|然后|最后[，要再]",
            body,
        )
    ):
        issue(
            "save",
            "body",
            "substance",
            "tip",
            _short(body),
            "把文中可复用的做法整理为分行清单，每条写动作和判断标准，方便下次直接查。",
        )
    if note.goal == "consult" and not _ASK.search(body[-150:]):
        issue(
            "consult",
            "body",
            "action",
            "tip",
            body[-70:],
            "末段留一个具体问题，邀请读者说使用场景或预算范围，避免只说“快来咨询”。",
        )
    if _ASK.search(body) and re.search(
        r"加我|微信|手机号|联系方式|留下电话|私信发.*号码", body
    ):
        issue(
            "privacy",
            "body",
            "action",
            "risk",
            "索取或引导提交联系方式",
            "改成询问公开可答的场景和需求，不要求读者在评论留下私人联系方式。",
        )
    findings.sort(key=lambda item: item["severity"] != "risk")
    return {
        **details,
        "findings": findings,
        "terms": terms,
        "opening": opening,
        "useful": [_short(s) for s in useful[:3]],
        "list_size": steps,
        "audience_signals": detected,
        "status": "review"
        if any(f["severity"] == "risk" for f in findings)
        else "improve"
        if findings
        else "clear",
    }


def analyze(note: Note | GoalNote):
    if isinstance(note, GoalNote):
        from .xhs_editor import review

        return review(note)

    result = assess(note)
    drafts = _drafts(note, _parts(_explicit_text(note.body)), result["findings"])

    def safe_for_card(title, cover):
        card = note.model_copy(update={"title": title, "cover_text": cover})
        return not any(
            f["severity"] == "risk"
            and (f["area"] in {"title", "cover"} or f["category"] == "promise")
            for f in assess(card)["findings"]
        )

    # Verify the proposed copy without carrying over the old headline or cover.
    if drafts["cover"] and not safe_for_card("", drafts["cover"]):
        drafts["cover"] = ""
    drafts["titles"] = [
        t for t in drafts["titles"] if safe_for_card(t, drafts["cover"])
    ]
    if drafts["titles"] and drafts["cover"] in drafts["titles"][0]:
        drafts["cover"] = ""
    return {**result, "drafts": drafts}
