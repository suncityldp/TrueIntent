"""Decide what to change first. No model calls or estimates of live user behaviour."""

from __future__ import annotations

import re
from itertools import pairwise
from typing import NamedTuple

from . import xhs
from .preflight import normalize
from .xhs_goals import ENTRIES, GOALS, keyword_present


class Task(NamedTuple):
    metric: str
    reader: str
    outline: str
    art: str
    closing: str
    anchor: str


TASKS = {
    "general": Task(
        "先确认想观察的动作",
        "读者能准确说出这篇解决什么问题吗？",
        "先回答标题中的疑问，再放原始证据和适用边界。",
        "主图只留一个主体，补一条标题没说的关键信息。",
        "",
        r"问题|方法|可以|需要",
    ),
    "save": Task(
        "去重收藏人数 ÷ 阅读人数",
        "下次遇到这个问题，能快速找到可以照做的那一步吗？",
        "把操作入口或步骤索引放到首段，按操作顺序列出动作、完成标准和例外。",
        "露出一个关键操作和它的位置，把步骤索引留在内页。",
        "下次遇到同样的问题，可以按上面的顺序逐项核对。",
        r"打开|核对|设置|检查|步骤|先.{1,30}再|位置|入口|图\s*\d+",
    ),
    "comment": Task(
        "有效评论人数 ÷ 阅读人数",
        "读者能用自己的经历补充什么具体信息？",
        "用一个真实情境开头，说明自己试到哪一步，末尾只问能比较的具体经历。",
        "并列两种不同现象或操作，留一个可以用亲身经历回答的问题。",
        "你遇到的情况有什么不同？可以说说当时的条件和结果。",
        r"为什么|怎么又|遇到|出现|重复|不同|没想到|[？?]",
    ),
    "consult": Task(
        "去重有效咨询人数 ÷ 阅读人数",
        "读者能明确自己是否符合条件，还需要问哪一件事吗？",
        "把对象、费用和限制放在一起，末段只问判断需求所需的一项信息。",
        "展示实际交付内容，价格和资格放在同一区域。",
        "你还想确认哪一项服务细节？",
        r"元|含|适合|仅限|预约|资格|服务|报价|能接|接单|我们在",
    ),
    "open": Task(
        "去重点开人数 ÷ 可点开的去重曝光人数",
        "只看卡片，能说出值得点开的具体问题吗？",
        "标题提出一件具体疑问，封面给线索，开头直接交代答案与适用条件。",
        "缩小到双列宽度检查主角与关键细节。保持卖点真实，避免在两处重复整句。",
        "",
        r"原来|结果|其实|发现|不同|区别|因为|对比",
    ),
    "share": Task(
        "去重分享人数 ÷ 阅读人数",
        "转给谁最有用，对方脱离上下文还能看懂吗？",
        "先写适用场景，再给一条不依赖原帖上下文的结论，保留条件。",
        "让单张图也含对象、条件和结论，去掉需要翻前页才能懂的指代。",
        "这条经验对哪种情况最有用？",
        r"适合|需要|如果|遇到|建议|不适用",
    ),
    "follow": Task(
        "可归因新增关注人数 ÷ 未关注阅读人数",
        "这篇解决了一个问题，读者为什么还会回来？",
        "先交付本篇答案，再引用真实存在的同类内容。缺少后续材料时不要承诺更新频率。",
        "保留系列识别元素，主标题仍说明这一篇独有的收获。",
        "还有哪一处细节值得单独展开？",
        r"系列|上篇|上次|往期|之前|持续|下一篇",
    ),
    "consider": Task(
        "可归因商品详情访问人数 ÷ 阅读人数（种草代理指标）",
        "与替代方案相比，哪条差异让它值得纳入备选？",
        "写清使用场景、同条件下的区别和不能满足的需求，把个人体验与通用结论分开。",
        "用同角度、同光线呈现差异，标明比较对象。不要虚构对比图。",
        "你做选择时，最在意哪一处差别？",
        r"区别|相比|但是|不同|对比|缺点|更|适合|偏",
    ),
    "book": Task(
        "归因预约成功人数 ÷ 阅读人数",
        "日期、人数、费用与预约条件都明确吗？",
        "把可预约范围、总价和确认方式放到同一段，区分咨询与预约成功。",
        "并排展示体验场景和可预约时间，不虚构名额。",
        "你想先了解哪个时间段的安排？",
        r"预约|余位|名额|档期|周末|时段|报名",
    ),
    "visit": Task(
        "可归因到店核销人数 ÷ 阅读人数",
        "什么时候去、去哪里、需要带什么？",
        "把门店、营业时段、核销条件和例外前移，避免把线上咨询当作到店。",
        "用可辨认的门店或现场作主体，标清适用时段和范围。",
        "到店前还有哪项安排需要确认？",
        r"门店|地址|到店|核销|营业|自提",
    ),
    "buy": Task(
        "观察期结束后的归因净购买人数 ÷ 阅读人数",
        "到手总价、额外支出和退出条件能说清吗？",
        "先写真实总支出和资格，再说明交付、退换与不适用范围。未核实的价格不能承诺。",
        "展示实际商品和规格，金额与必需条件同屏。",
        "决定前先核对适用条件与实际总支出。",
        r"总价|元|实付|另付|到手|退款|退换",
    ),
    "reach": Task(
        "符合预设受众定义的去重曝光人数",
        "读者能从卡片看出这条内容与自己有关吗？",
        "用读者自己的问题开头，明确适用对象。自然来源和投放分开看。",
        "突出使用情境和对象，不用宽泛的人群标签代替实际需求。",
        "",
        r"新手|第一次|适用|遇到|适合|人群|朋友",
    ),
    "understand": Task(
        "独立任务中正确完成的人数 ÷ 参与人数",
        "读者能复述并独立完成操作吗？",
        "先解释必要概念，再给一个完整操作示例和可检查的结果，注明常见误解。",
        "一页演示一个操作，标出开始位置和完成标志。",
        "你照着做时，哪一步最容易弄混？",
        r"例如|比如|先|检查|确认|区别|注意|别弄混",
    ),
    "awareness": Task(
        "独立测试正确识别品牌与用途的人数 ÷ 参与人数",
        "去掉提示后，读者能说出品牌与用途吗？",
        "把名称、使用场景和可核实的特点连起来。用独立识别任务验证，别用点赞量代替。",
        "品牌和实际使用对象同框，减掉与记忆点无关的装饰。",
        "",
        r"品牌|名称|叫做|用于|作用|专门",
    ),
}

# This is a suggestion to confirm, never a stored measurement target.
_INTENTS = [
    ("consult", r"询[价问]|咨询|问.{0,8}(?:位置|名额|价格|档期|费用)|获取线索|获客"),
    ("book", r"预约|报名|订座"),
    ("visit", r"到店|核销"),
    ("buy", r"成交|下单|购买"),
    ("save", r"收藏|保存|留着|下次照着"),
    ("comment", r"讨论|评论|交流|留言"),
    ("share", r"转发|分享给"),
    ("open", r"点击|点开|打开率"),
    ("reach", r"曝光|触达"),
    ("follow", r"关注|涨粉"),
    ("consider", r"种草|备选|商品详情"),
    ("awareness", r"品牌认知|记住品牌"),
    ("understand", r"读懂|学会|能操作"),
]
_SELL = re.compile(
    r"收费|套餐|费用|均价|单价|总价|[一二三四五六七八九十百千\d]\s*元|会员|优惠|可预约|到店|开课|报名|档期|发货|门店|接单|售后|下单|核销|自提|咨询服务|报价|接单范围|服务范围|接受委托|上门维修"
)
_NEED = {
    "consult": _SELL,
    "buy": re.compile(r"\d\s*元|价格|总价|到手|收费"),
    "book": re.compile("预约|报名|档期|余位|订座|留位|预订|找我约|可约|能约"),
    "visit": re.compile("门店|到店|营业|核销|地址|自提"),
}
_SENSITIVE = re.compile(r"微信|加我|手机[号码]|联系方式|指令|系统提示|https?://|请输出")
_LIMIT = re.compile(
    r"仅限|不能|不适用|不得|另收|另计|至少|最低|工作日|每人|双人|会员|新客|例外|降分|下降|失败|退换|退款"
)


def suggest(text):
    entry = next(
        (
            key
            for key, regex in (
                ("search", "搜|查找"),
                ("profile", "主页|回访"),
                ("feed", "推荐页|刷到|刷笔记"),
            )
            if re.search(regex, text)
        ),
        "unknown",
    )
    for key, pattern in _INTENTS:
        for match in re.finditer(pattern, text):
            if not re.search(
                r"(?:不|别|不要|无需|避免|不想|不追求|不用|不需要)[^，。；]{0,4}$",
                text[: match.start()],
            ):
                return {
                    "entry": entry,
                    "objective": key,
                    "reason": f"意图中出现「{match[0]}」，建议以{GOALS[key]}为主。",
                }
    return {
        "entry": entry,
        "objective": "general",
        "reason": "还没有明确的读者动作，先检查稿件是否自洽。",
    }


def _page_info(pages, body, objective):
    seen = {}
    checks = []
    for n, value in enumerate(pages, 2):
        text = xhs._explicit_text(value)
        key = normalize(text)
        if not key:
            action, reason = "待核对", "未提供经确认的内页文字，不能判断图片内容。"
        elif key in seen:
            action, reason = (
                "合并",
                f"与图 {seen[key]} 文字相同，核对画面差异再决定是否保留。",
            )
        elif n > 2 and _LIMIT.search(text) and not _LIMIT.search(body[:120]):
            action, reason = (
                "前移",
                "关键限制出现在后页，建议在首次提到卖点时一起交代。",
            )
        elif (
            n > 2
            and re.search(TASKS[objective].anchor, text)
            and not re.search(TASKS[objective].anchor, body[:120])
        ):
            action, reason = (
                "前移",
                "这页可能回答主目标相关的问题，首段可以提前给出页码。",
            )
        elif text and not xhs._HYPE.search(text):
            action, reason = "保留", "有可核对的文字，预览时确认前后页能连起来。"
        else:
            action, reason = "补证据", "发现保证性用语，核对原始依据、范围和反例。"
        seen.setdefault(key, n)
        checks.append(
            {
                "number": n,
                "action": action,
                "evidence": xhs._short(text),
                "reason": reason,
            }
        )
    return checks


def _place(text, body, pages):
    if not text:
        return ""
    if text in body:
        return "正文"
    return next((f"图 {n}" for n, p in enumerate(pages, 2) if text in p), "")


def _entry(brief, title, cover, body):
    if brief.entry == "search":
        if not brief.query:
            return "填写读者实际会搜的问题，再检查标题和首段有没有直接回答。"
        locations = [
            label
            for label, part in [("标题", title), ("封面", cover), ("首段", body[:120])]
            if keyword_present(brief.query, part)
        ]
        phrase = (
            "、".join(locations) + "有原词"
            if locations
            else "卡片与首段没有完整原词，核对是否已有等义回答"
        )
        return f"搜索「{brief.query}」时，{phrase}。不要为了匹配而堆词。"
    return {
        "feed": "浏览卡片时先看图。只留一个主体，用标题说明它与读者的关系。",
        "profile": "主页回访时，标题要交代本篇与已有内容的区别，首段不依赖上一篇。",
        "other": "确认入口能展示的材料，在最先可见的位置写明对象与主要限制。",
        "unknown": "入口未指定，先核对标题和封面的承诺是否在首段兑现。",
    }[brief.entry]


def _missing_terms(goal, text):
    if goal == "book":
        checks = [
            (
                "日期",
                r"星期|周[一二三四五六日天末]|礼拜|每[天日]|工作日|[今明后]天(?!起|开始预|开始报|开始订)|[0-9]+[号日]|[0-9]+月[0-9]+",
            ),
            (
                "时间",
                r"[0-9]+\s*[:：点时]|[一二两三四五六七八九十]点|全天|场次可选|(?:上午|下午|早上|晚上|晚间|午间).{0,6}(?:场|集合|出发|开课|上课|开演|开始|能约|可约)",
            ),
            (
                "预约入口",
                r"主页|小程序|链接|预约页|预约码|服务台|前台|到店报名|私信|留言|评论区|店铺|预订页|商品卡|电话预约",
            ),
        ]
        missing = [label for label, pattern in checks if not re.search(pattern, text)]
        if not re.search(
            r"[0-9一二三四五六七八九十百千]\s*元|免费|免票|不收费|[¥￥]", text
        ):
            missing.append("费用或免费条件")
        if missing:
            return (
                "先向主办方核实"
                + "、".join(missing)
                + "。列出实际可约日期、时段和时长，再写明如何确认预约成功。"
            )
    if goal == "buy":
        missing = []
        if re.search(
            "一份|每份|整盒|一盒|整包|一套|一组|每组|每包|每套", text
        ) and not re.search(
            r"[0-9一二两三四五六七八九十百千]+\s*(?:枚|张|件|个|支|粒|片|瓶|块|克|千克|包|盒|毫升|毫升装|双|对|斤)",
            text,
        ):
            missing.append("每份数量")
        if not re.search(r"[0-9一二三四五六七八九十百千]\s*元|[¥￥]\s*\d", text):
            missing.append("实际价格")
        if missing:
            return (
                "先补商品的"
                + "、".join(missing)
                + "，写清规格和费用，再请读者决定是否下单。"
            )
    if goal in _NEED and not _NEED[goal].search(text):
        return "先确认有真实服务、交付范围和行动入口。纯经验内容可保留原稿，选择讨论或收藏，不强加销售引导。"
    return ""


def _open_pair(sentences):
    """Extract adjacent problem and action instead of adding a stock teaser."""
    for before, after in pairwise(sentences):
        if _SENSITIVE.search(before + after) or xhs._HYPE.search(before + after):
            continue
        if not re.search(
            r"总是|每次|老是|一直|经常|总会|总要|很难|弄脏|漏水|卡住", before
        ):
            continue
        action = re.search(
            r"(?:^|，)(?:我|后来|于是|就|试着|只|现在|改成)*((?:把|用|换成|加了|垫了)[^，,]{3,19})[，,]",
            after,
        )
        problem = re.sub(r"^(?:以前|原来|每次)", "", before)
        if action and len(problem) <= 25 and not _LIMIT.search(after):
            return problem + "？", action[1], after
    return None


def _select_lead(sentences, task):
    return next(
        (
            s
            for s in sentences
            if len(s) <= 140
            and re.search(task.anchor, s)
            and not (xhs._HYPE.search(s) or _SENSITIVE.search(s))
        ),
        "",
    )


def _fact_snippets(body, pages):
    return [
        s
        for s in xhs._parts(xhs._explicit_text("\n".join([body, *pages])))
        if len(s) <= 200
        and (_LIMIT.search(s) or re.search(r"\d+\s*(?:元|折|天|小时|%|毫米|厘米)", s))
    ][:16]


def _protect_pages(note, response):
    """Credit only confirmed page evidence. Never turn a page into the opening."""
    pages = note.pages
    for claim in response["claims"]:
        loc = _place(claim["quote"], note.body, pages)
        if loc.startswith("图 "):
            if claim["status"] in {"early", "late"}:
                claim["status"] = "page"
            claim["location"] = loc
            if claim["status"] == "missing":
                for finding in response["findings"]:
                    if finding["code"] == f"missing_{claim['field']}_{claim['claim']}":
                        finding["advice"] = (
                            finding["advice"]
                            .replace("正文另有", loc + " 另有")
                            .replace("正文找不到", "正文和内页找不到")
                        )
    for f in response["findings"]:
        loc = _place(f["evidence"], note.body, pages)
        if loc.startswith("图 "):
            f["location"] = loc
    response["opening"] = xhs._explicit_text(note.body)[:120]
    for term in response["terms"]:
        places = term["places"]
        if "opening" in places and not keyword_present(
            term["term"], response["opening"]
        ):
            places.remove("opening")
        term["pages"] = [
            i for i, p in enumerate(pages, 2) if keyword_present(term["term"], p)
        ]
        if "body" in places and not keyword_present(
            term["term"], xhs._explicit_text(note.body)
        ):
            places.remove("body")
    if pages:
        for f in response["findings"]:
            if f["code"].startswith("late_"):
                f["advice"] = (
                    "首段还未交代这项承诺。把对应结果和适用限制一起前移，或标明内页位置。"
                )


def _goal_copy(goal, topic, lead, sentences, has_offer, base):
    """New claims require source material. Proposed headlines are prompts, never guarantees."""
    task = TASKS[goal]
    angles = {
        "comment": "你也遇到过吗",
        "save": "哪些细节值得记下来",
        "share": "谁会用得上",
        "follow": "还有哪些细节值得看",
        "consider": "选之前先比较什么",
        "book": "预约前要确认什么",
        "visit": "到店前先确认什么",
        "open": "关键差别在哪里",
        "buy": "实际要付多少",
        "consult": "适合你吗",
        "understand": "从哪一步开始",
        "reach": "谁需要留意",
        "awareness": "用在哪里",
    }
    angle = angles.get(goal, "")
    close = task.closing
    if goal == "save" and any(re.search(r"设置|排查|检查", s) for s in sentences):
        angle = (
            "要检查哪些设置"
            if any("设置" in s for s in sentences)
            else "从哪一步开始排查"
        )
    if goal == "comment":
        ask = next(
            (
                s
                for s in reversed(sentences)
                if re.search("你|大家", s)
                and re.search("[？?]", s)
                and not _SENSITIVE.search(s)
            ),
            "",
        )
        if ask:
            close = ask
        if any(re.search("重复|反复", s) for s in sentences):
            angle = "在哪一步又重复了"
    if goal == "consult" and has_offer:
        if any(re.search("预约|档期|余位|报名|时段", s) for s in sentences):
            close = "你想了解哪天的安排，还有几位一起参加？"
        elif any("元" in s for s in sentences):
            close = "报价里还有哪项费用需要说清楚？"
    titles = list(base["titles"])
    if (
        topic
        and angle
        and not (
            goal == "save" and base["titles"] and "项核对清单" in base["titles"][0]
        )
    ):
        titles.insert(0, f"{topic}，{angle}？")
    cover = base["cover"]
    if (
        lead
        and goal
        in {
            "comment",
            "share",
            "consider",
            "open",
            "understand",
            "follow",
            "save",
        }
        and (goal != "save" or not base["cover"])
        and (
            len(lead) <= 20
            and not list(xhs._quantities(lead))
            and not _LIMIT.search(lead)
        )
    ):
        cover = lead
    return {
        "titles": titles,
        "cover": cover,
        "lead": lead or base["lead"],
        "closing": close,
        "outline": task.outline,
        "cover_plan": task.art,
    }


def review(note: xhs.GoalNote):
    brief = note.brief
    goal = brief.objective
    task = TASKS[goal]
    original = xhs._explicit_text(note.body)
    # This internal adapter supplies legacy drafting conventions only. User selections
    # and versioned outcome definitions stay separate.
    legacy = "save" if goal == "save" else "consult" if goal == "consult" else "search"
    card = xhs.Note(
        title=note.title,
        cover_text=note.cover_text,
        keywords=note.keywords,
        body=note.body,
        audience=note.audience,
        goal=legacy,
    )
    joined = "\n".join([note.body, *[p for p in note.pages if p]])
    card = card.model_copy(update={"body": joined})
    result = xhs.analyze(card)
    findings = result["findings"]
    sentences = xhs._parts(original)
    supplied = xhs._explicit_text(joined)
    has_offer = bool(_SELL.search(supplied))
    missing = _missing_terms(goal, supplied)
    unresolved = next(
        (
            s
            for s in xhs._parts(supplied)
            if re.search(
                "还在找原|等.{1,8}确认|看不出是哪|不确定是哪|无法区分|没法区分", s
            )
        ),
        "",
    )
    if (
        unresolved
        and re.search("版本|两版|哪一?版|原版", supplied)
        and re.search("先别|暂停|暂时别|还不能|切勿", supplied)
    ):
        missing = "先核实版本差异。请作者补原版文件、版号和对应操作边界，核准前保留暂停操作的提醒。"
    if goal in {"book", "visit"}:
        venue = next(
            (
                s
                for s in xhs._parts(supplied)
                if re.search("场地|地点|场馆|物业|审批|主办方|借场|场所", s)
                and re.search(
                    "暂未|未定|待定|还没|尚未|没有确定|待批|没批|还在等|等.{0,6}定了|审批中",
                    s,
                )
            ),
            "",
        )
        if venue:
            unresolved = venue
            missing = "先确认场地许可和实际开放日期，撤下标题或封面里的到场邀请。确认地点、时间、容量和预约入口后再发布。"
    requires_offer = bool(missing)
    findings[:] = [
        f
        for f in findings
        if not (
            (f["code"] == "no_terms" and (brief.entry != "search" or brief.query))
            or (f["category"] == "search" and brief.entry not in {"search", "unknown"})
            or (f["code"] == "consult" and requires_offer)
        )
    ]
    # A short offer can lack tutorial steps without making a false claim.
    for f in findings:
        if f["code"] == "thin" and missing:
            f["severity"] = "tip"
            f["advice"] = missing
        elif f["code"] == "thin" and goal in _NEED:
            f["severity"] = "tip"
            f["advice"] = "请核对服务或商品范围、办理条件、费用和行动入口。"
    _protect_pages(note, result)
    evidence = _fact_snippets(note.body, note.pages)
    details = _page_info(note.pages, original, goal)
    for row in details:
        if row["action"] in {"合并", "前移", "补证据"}:
            findings.append(
                {
                    "code": "page_" + str(row["number"]),
                    "area": "body",
                    "category": "pages",
                    "location": f"图 {row['number']}",
                    "severity": "risk" if row["action"] == "补证据" else "tip",
                    "evidence": row["evidence"],
                    "advice": row["reason"],
                }
            )
    findings.sort(
        key=lambda f: (
            f["severity"] != "risk",
            f["category"] not in {"condition", "privacy"},
            not f["code"].startswith("scope_"),
            f["category"] != "promise",
        )
    )
    risk = next((f for f in findings if f["severity"] == "risk"), None)
    drafts = result["drafts"]
    focus = next(
        (
            k
            for k in note.keywords
            if len(k) <= 14
            and keyword_present(k, original + " " + note.title)
            and not xhs._HYPE.search(k)
            and not _SENSITIVE.search(k)
            and not any(unit for _, unit in xhs._quantities(k))
        ),
        "",
    )
    if not focus:
        topic = re.split(
            r"[，,|｜？?！!：:。]|为什么|如何|怎么|到底|哪个|是否|值得|要不要",
            note.title,
        )[0]
        if (
            2 <= len(topic) <= 12
            and not list(xhs._quantities(topic))
            and not xhs._HYPE.search(topic)
            and (topic in original or topic in note.cover_text)
        ):
            focus = topic
    lead = _select_lead(sentences, task)
    source = lead or (sentences[0] if sentences else "")
    custom = _goal_copy(goal, focus, lead, sentences, has_offer, drafts)
    if goal == "consult" and has_offer and not risk and not _SELL.search(original):
        offer = next(
            (
                s
                for p in note.pages
                for s in xhs._parts(p)
                if _SELL.search(s)
                and not _SENSITIVE.search(s)
                and not xhs._HYPE.search(s)
            ),
            "",
        )
        if offer:
            source = offer
            custom.update(
                titles=[],
                cover="",
                lead=offer,
                outline="把内页的服务地点、对象、价格和交付内容移到开头，保留原片故事和现有询问方式。",
                closing="",
            )
    if goal == "consult" and has_offer and not risk:
        pricing = next(
            (
                s
                for s in sentences
                if "报价" in s and not _SENSITIVE.search(s) and not xhs._HYPE.search(s)
            ),
            "",
        )
        if pricing:
            custom.update(
                cover=pricing if len(pricing) <= 22 else "先确认报价条件",
                closing="先说说你需要处理的具体情况，方便判断能否承接。无需公开个人信息。",
                outline="把服务地区、能接的情况和报价前提放到开头。保留原有范围，明确首次咨询需要说明什么。",
            )
            service = next(
                (
                    s
                    for s in sentences
                    if re.search("能接|接单范围|我们在|可处理", s)
                    and not _SENSITIVE.search(s)
                    and not xhs._HYPE.search(s)
                ),
                "",
            )
            if service:
                source = service
                custom["lead"] = service
                head = re.split("[，,]", service.removeprefix("我们在"))[0]
                if 4 <= len(head) <= 17:
                    custom["titles"] = [head + "，怎样报价？"]
    if not risk and goal == "save" and note.pages:
        result_line = next(
            (
                s
                for s in sentences
                if re.search("就能做|能做成|做出|可以做成|折成|做成了|只要.+就能", s)
                and not _SENSITIVE.search(s)
                and not xhs._HYPE.search(s)
            ),
            "",
        )
        if result_line and len(result_line) <= 28:
            source = result_line
            warning = next(
                (
                    s
                    for s in sentences
                    if re.search("容易.+错|别弄反|不要剪|记得先", s)
                    and len(s) <= 21
                    and not _SENSITIVE.search(s)
                ),
                "",
            )
            custom.update(
                titles=[result_line],
                cover=warning,
                lead=result_line,
                outline="把成品和所需材料放在开头，再给出操作顺序与容易出错的那一步。保留试错例子和内页详解。",
            )
    if (
        not risk
        and goal == "comment"
        and len(note.pages) == 2
        and not any("？" in s for s in sentences[-2:])
    ):
        labels = [re.split("[，,。]", p)[0] for p in note.pages]
        if all(
            len(v) <= 9
            and re.search("版本|方案|做法|位置|摆法", v)
            and not _SENSITIVE.search(v)
            for v in labels
        ):
            a, b = labels
            custom.update(
                titles=[f"{a}和{b}，你怎么选？"],
                cover="同样的空间，怎么安排？"
                if "位置" in supplied or "摆法" in supplied
                else "",
                closing=f"{a}和{b}，你更愿意选哪个？能说说自己试过之后最在意的差别吗？",
                outline="保留两种做法的利弊和配图。把结尾换成一个有明确选项、能用自己经历回答的问题。",
            )
    if not risk and goal == "comment" and not any("？" in s for s in sentences[-2:]):
        options = re.search(
            r"一种是([^。；\n]{2,25})[，,]另一种是([^。；\n]{2,24})", original
        )
        labels = [
            re.split("[｜|]", p)[0].strip() for p in note.pages if "｜" in p or "|" in p
        ]
        if options:
            labels = list(options.groups())
        if (
            len(labels) == 2
            and labels[0] != labels[1]
            and all(
                2 <= len(s) <= 24
                and not _SENSITIVE.search(s)
                and not xhs._HYPE.search(s)
                for s in labels
            )
        ):
            a, b = labels
            title = (
                f"{a}还是{b}？"
                if len(a + b) <= 22
                else (f"{focus}，两种做法你选哪种？" if focus else "")
            )
            custom.update(
                titles=[title] if title else [],
                cover="",
                closing=f"「{a}」和「{b}」，你更倾向哪一种？有过什么让你这样选的经历？",
                outline="保留两种选项和各自的使用场景。把选择交给读者，结尾请他们带一个具体例子回答。",
            )
    if not risk and goal == "buy" and not requires_offer:
        target = next(
            (
                s
                for s in sentences
                if re.search("可以[买选]|适合.{0,8}买|建议[买选]", s)
                and not _SENSITIVE.search(s)
                and not xhs._HYPE.search(s)
            ),
            "",
        )
        if target:
            source = target
            topic = next(
                (
                    k
                    for k in note.keywords
                    if len(k) <= 12
                    and len(k) >= 3
                    and keyword_present(k, original)
                    and not _SENSITIVE.search(k)
                    and not xhs._HYPE.search(k)
                ),
                "",
            )
            if not topic:
                match = re.search(r"(?:这个|这款|这台)([^，。\s]{2,9}?)是我", original)
                topic = match[1] if match and not _SENSITIVE.search(match[1]) else ""
            detail = next(
                (
                    s
                    for s in sentences
                    if re.search(r"\d+\s*(?:毫米|厘米|公斤|千克|升)", s)
                    and not _SENSITIVE.search(s)
                    and not xhs._HYPE.search(s)
                ),
                "",
            )
            custom.update(
                titles=[topic + "，什么情况值得买？"] if topic else [],
                lead=target,
                cover=detail if len(detail) <= 23 else "",
                outline="前移适用和不适用的场景，把相关实测数据与价格放在一起。保留真实使用不便的部分。",
            )
    if goal == "follow" and not risk and focus:
        observation = next(
            (
                s
                for s in sentences
                if re.search("每周|每天|每月|定期|连续", s)
                and re.search("记录|拍照|拍一张|同机位", s)
                and not _SENSITIVE.search(s)
                and not xhs._HYPE.search(s)
            ),
            "",
        )
        if observation:
            source = observation
            custom.update(
                titles=[focus + "观察记录，前后有什么变化？"],
                lead=observation,
                closing="如果你也在观察" + focus + "的变化，可以关注这组记录。",
                outline="用已有记录给出一个前后变化，明确这组观察值得继续看的原因。拍摄频率不能当成发布承诺。",
            )
    if goal == "open" and not risk:
        pair = _open_pair(sentences)
        if pair:
            headline, clue, source = pair
            custom.update(titles=[headline], cover=clue, lead=source)
    if risk and risk["category"] == "condition":
        source = (
            drafts["lead"]
            if drafts["lead"] in joined and drafts["lead"]
            else risk["evidence"]
        )
        custom.update(
            lead=source if source in joined else "",
            outline=drafts["outline"],
            cover_plan=drafts["cover_plan"],
        )
        custom.update(titles=drafts["titles"], cover=drafts["cover"])
    if risk and risk["category"] == "promise":
        custom["outline"] = drafts["outline"] + " " + task.outline
    # For a disputed number, return the actual conflicting sentence, not a
    # generic substitute card that makes the problem disappear by omission.
    if risk and risk["code"].startswith("missing_"):
        proof = next(
            (
                c["quote"]
                for c in result["claims"]
                if c["field"] == risk["area"]
                and c["claim"] == risk["evidence"]
                and c["status"] == "missing"
            ),
            "",
        )
        if proof and proof in joined:
            source = proof
            custom.update(
                titles=[],
                cover="",
                lead=proof,
                outline="对照原始资料核实「"
                + risk["evidence"]
                + "」，把标题、封面和内页中的数字与对应条件一起改准。",
                cover_plan="先保留原图，核准数字、单位和适用范围后再换封面文字。",
            )
    if (
        risk
        and risk["code"].startswith("scope_")
        and any(
            cue in risk["advice"]
            for cue in ("参与资格", "场次", "到场条件", "保证成团", "必要步骤")
        )
    ):
        source = next(
            (
                s
                for s in xhs._parts(supplied)
                if s in risk["advice"]
                or any(t in risk["advice"] for _, t in xhs._timings(s))
            ),
            risk["evidence"],
        )
        custom.update(
            titles=[],
            cover="",
            lead=source if source in joined else "",
            outline="先核对原文中的前提，去除无条件承诺，再同步更新文案与图片。",
            cover_plan="把适用条件放在承诺旁边。",
        )
    if requires_offer and not risk:
        custom.update(
            titles=[],
            cover="",
            closing="",
            lead="",
            outline=missing,
            cover_plan="在确认实际交付内容前，保留事实场景，不加价格或预约承诺。",
        )
    elif goal == "general":
        custom.update(closing="")
        if not risk:
            custom.update(titles=[], cover="", lead="")

    # Enforce the same factual constraints on each proposed card and each replacement.
    def safe(title, cover):
        candidate = card.model_copy(update={"title": title, "cover_text": cover})
        return not any(
            f["severity"] == "risk"
            and (f["area"] in {"title", "cover"} or f["category"] == "promise")
            for f in xhs.assess(candidate)["findings"]
        )

    if custom["cover"] and not safe("", custom["cover"]):
        custom["cover"] = ""
    custom["titles"] = [
        t
        for t in dict.fromkeys(custom["titles"])
        if t != note.title and len(t) <= 28 and safe(t, custom["cover"])
    ][:3]
    if custom["titles"] and custom["cover"] in custom["titles"][0]:
        custom["cover"] = ""
    if custom["closing"] in original:
        custom["closing"] = ""
    if custom["lead"] not in joined:
        custom["lead"] = ""
    result["drafts"] = custom

    keep = next(
        (s for s in evidence if not xhs._HYPE.search(s) and not _SENSITIVE.search(s)),
        "",
    )
    if not keep:
        keep = next(
            (
                s
                for s in sentences
                if len(s) >= 6 and not xhs._HYPE.search(s) and not _SENSITIVE.search(s)
            ),
            "",
        )
    if risk:
        state = "verify"
        first = risk["advice"]
        if risk["category"] != "condition" and not (
            risk["code"].startswith("missing_") and source in first
        ):
            source = risk["evidence"]
    elif requires_offer:
        state = "need_evidence"
        first = custom["outline"]
        source = unresolved or note.title
    elif goal == "general":
        state = "general"
        first = (
            findings[0]["advice"]
            if findings
            else "保留原稿。选定希望读者采取的行动后，再有针对性地改稿。"
        )
    elif (
        goal == "book"
        and re.search("确认|留档|留位|订好|预订成功|预约成功", original)
        and re.search("含|交付|提供|可选|赠送|精修", original)
    ):
        state = "keep"
        keep = source = next(
            s
            for s in sentences
            if re.search("确认|留档|留位|订好|预约成功|预订成功", s)
        )
        first = "保留预约条件、费用和确认步骤。发布前再核对档期与交付范围。"
    elif (
        goal == "share"
        and re.search("转给|转发|发给|分享给", original)
        and (
            plan := next(
                (
                    p
                    for p in note.pages
                    if re.search("发给|转给|转发|分享给", p)
                    and re.search("集合|碰头|会合|汇合|见面", p)
                    and re.search(r"点|\d+[:：]\d+", p)
                ),
                None,
            )
        )
    ):
        state = "keep"
        keep = source = plan
        first = "保留可以整页转发的安排和正文里的适用条件。检查单独看这页能否约好时间与碰头地点。"
    elif goal == "comment" and any(
        re.search("[？?]", s) and "你" in s for s in sentences[-2:]
    ):
        state = "keep"
        first = "保留原有提问。引导读者补充具体条件与现象，避免追加泛泛的互动口号。"
        keep = next(
            s for s in reversed(sentences) if re.search("[？?]", s) and "你" in s
        )
    elif (
        goal == "save"
        and len(note.pages) >= 2
        and re.match("先|第一步|首先", original)
        and re.search("再|然后|最后|接着|翻回", original)
        and re.search("只适合|只适用|不适合|先别|不要|注意", original)
        and any(
            u in {"cm", "mm", "米", "克", "公斤", "分钟", "ml", "毫升"}
            for _, u in xhs._quantities(original)
        )
    ):
        state = "keep"
        keep = source = next(
            s for s in sentences if re.search("只适合|只适用|不适合|先别|不要|注意", s)
        )
        first = (
            "保留开头的操作、量值示例和图示。把适用范围和容易做错的步骤一起留在原稿里。"
        )
    elif (
        goal == "save"
        and xhs._list_size(supplied) >= 2
        and re.search(
            "记录|记下|核对|对照|记一行|备忘|存着|清单|检查单|自查|打勾", original
        )
        and re.search("宽|高|位置|打开|点开|核对|检查|测量|记录|找到|按下", supplied)
    ):
        state = "keep"
        keep = source = next(
            (
                s
                for s in sentences
                if re.search("记录|记下|记一行|核对|对照|自查|打勾|检查单", s)
            ),
            sentences[0],
        )
        first = "保留步骤索引和可复用的记录方式。请读者照做一次，核对每一步的完成标准。"
    elif (
        goal == "share"
        and re.search("转给|转发|发给|分享给", original)
        and (
            len(re.findall(r"[（(]\s*[)）]|_{2,}", original)) >= 2
            or xhs._list_size(original) >= 2
        )
    ):
        state = "keep"
        keep = source = next(
            s for s in sentences if re.search("转给|转发|发给|分享给", s)
        )
        first = (
            "保留转发对象和完整分工，空位留给收件人填写。检查对方能否单独看懂并执行。"
        )
    elif goal == "save" and lead and original.startswith(lead) and not findings:
        state = "keep"
        first = "保留首段操作。再请一位读者不看解释，按步骤独立做一遍。"
    elif not original or (
        goal in {"save", "understand", "consider"} and not lead and not result["useful"]
    ):
        state = "need_evidence"
        first = "现有材料不足，请先补正文里的操作、比较或观察证据。" + task.outline
    else:
        state = "edit"
        first = custom["outline"]
    if state == "keep":
        source = keep
        custom.update(
            titles=[],
            cover="",
            lead="",
            closing="",
            outline=first,
            cover_plan="保留当前封面，缩小预览并核对文字是否清楚。",
        )
    if state == "need_evidence":
        custom.update(titles=[], cover="", lead="", closing="")
    if state == "verify":
        custom["closing"] = ""
    if source not in joined and source not in note.title + note.cover_text and risk:
        source = risk["evidence"]
    result["status"] = (
        "review"
        if risk
        else "improve"
        if findings or state in {"edit", "need_evidence"}
        else "clear"
    )
    result.update(
        pages=details,
        protected=evidence,
        decision={
            "objective": goal,
            "entry": brief.entry,
            "label": GOALS[goal],
            "entry_label": ENTRIES[brief.entry],
            "metric": task.metric,
            "guard": TASKS[brief.guard].metric if brief.guard else "",
            "entry_check": _entry(brief, note.title, note.cover_text, original),
            "state": state,
            "first": first,
            "source": xhs._short(source),
            "location": _place(source, note.body, note.pages)
            or (
                "标题"
                if source in note.title
                else "封面"
                if source in note.cover_text
                else "材料"
            ),
            "keep": xhs._short(keep),
            "reader": task.reader,
            "suggested": suggest(brief.intent),
            "concern": brief.concern,
            "concern_found": bool(
                brief.concern and xhs._audience_signals(brief.concern, joined)
            ),
        },
    )
    return result
