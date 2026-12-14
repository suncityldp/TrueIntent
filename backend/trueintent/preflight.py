"""Pre-publication title comparisons, with outcome-free audience checks."""

import csv
import math
import re
import unicodedata
from io import StringIO

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.preprocessing import StandardScaler

from .creator import DAY

HEADER = "platform,account,format,post_id,published_at,title,impressions_7d,clicks_7d,completed_7d"
AUDIENCES = {
    "本地部署玩家": (
        "显存",
        "部署",
        "量化",
        "GB",
        "GPU",
        "显卡",
        "上下文",
        "token/s",
        "吞吐",
        "速度",
    ),
    "普通用户": (
        "体验",
        "上手",
        "怎么选",
        "值得",
        "免费",
        "成本",
        "效果",
        "避坑",
        "价格",
        "实用",
    ),
    "开发者": (
        "代码",
        "API",
        "并发",
        "延迟",
        "SDK",
        "推理框架",
        "编程",
        "复现",
        "脚本",
        "工具调用",
    ),
}
NUMBER = re.compile(
    r"\d+(?:\.\d+)?(?:\s*(?:tokens?/s|t/s|gb|mb|tb|ms|秒|分钟|元|题|倍|%|万|[bgk]))?",
    re.IGNORECASE,
)


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold().strip()


def features(title):
    s = normalize(title)
    return [
        math.log1p(len(s)),
        len(NUMBER.findall(s)),
        int("?" in s),
        int("!" in s),
        int(bool(re.search(r"[:|—-]", s))),
        int(bool(re.search(r"[\[【(]", s))),
        int(bool(re.match(r"\d", s))),
        int(bool(re.search(r"对比|横评|实测|评测|\bvs\b|\breview\b|\btest\b", s))),
        int(bool(re.search(r"教程|入门|如何|怎么|\bhow\b|\bguide\b", s))),
    ]


def vector(a, b):
    return np.subtract(features(a), features(b))


def fit(pairs):
    """Symmetric pairwise preference. Swapping the two options reverses the sign."""
    x = np.array([v for v, y in pairs if y])
    y = np.array([y for v, y in pairs if y])
    scale = StandardScaler(with_mean=False).fit(x)
    model = LogisticRegression(fit_intercept=False, max_iter=500).fit(
        scale.transform(np.vstack([x, -x])), np.r_[y, -y]
    )
    return model.coef_[0] / scale.scale_


def phrase_model(rows):
    """Pairwise regression with a vocabulary learned only from the training authors."""
    titles = [normalize(t) for a, b, y in rows if y for t in (a, b)]
    vocab = TfidfVectorizer(
        analyzer="char",
        ngram_range=(2, 4),
        min_df=3,
        max_features=25000,
        sublinear_tf=True,
    )
    try:
        mat = vocab.fit_transform(titles)
    except ValueError as exc:
        if not any(term in str(exc) for term in ("empty vocabulary", "After pruning")):
            raise
        return None
    estimator = Ridge(alpha=5, fit_intercept=False, solver="lsqr")
    estimator.fit(mat[::2] - mat[1::2], [y for _, _, y in rows if y])

    def predict(pairs):
        x = vocab.transform([normalize(t) for a, b, _ in pairs for t in (a, b)])
        return estimator.predict(x[::2] - x[1::2])

    return predict, vocab


def score(pairs):
    hits = ties = total = 0
    for pred, y in pairs:
        if not y:
            continue
        total += 1
        if abs(pred) < 1e-12:
            ties += 1
        else:
            hits += int(pred * y > 0)
    return {
        "hits": hits,
        "ties": ties,
        "n": total,
        "accuracy": (hits + 0.5 * ties) / total if total else None,
    }


def numbers(text):
    return {re.sub(r"\s", "", m) for m in NUMBER.findall(normalize(text))}


def inspect(title, cover_text, script):
    body = normalize(script)
    opening = body[:120]
    visible = normalize(title + " " + cover_text)
    claims = numbers(visible)
    rows = []
    for audience, terms in AUDIENCES.items():
        matched = [k for k in terms if normalize(k) in visible]
        supported = [k for k in matched if normalize(k) in body]
        early = [k for k in supported if normalize(k) in opening]
        rows.append(
            {
                "audience": audience,
                "signals": matched,
                "supported": supported,
                "early": early,
            }
        )
    return {
        "audiences": rows,
        "unmatched": sorted(claims - numbers(body)),
        "late": sorted((claims & numbers(body)) - numbers(opening)),
    }


def drafts(script):
    # Use intact source sentences so units, caveats and negations survive.
    sentences = [
        s.strip()
        for s in re.split(r"[\n。]+|(?<=[！？])", script)
        if 4 <= len(s.strip()) <= 52
    ]
    result = []
    for audience, terms in AUDIENCES.items():
        ranked = sorted(
            sentences,
            key=lambda s: sum(normalize(k) in normalize(s) for k in terms),
            reverse=True,
        )
        for line in ranked:
            if not any(normalize(k) in normalize(line) for k in terms) or any(
                r["title"] == line for r in result
            ):
                continue
            result.append({"audience": audience, "title": line})
            break
    return result


RETENTION = HEADER + ",held_5s_7d,midpoint_7d"
SEGMENTED = RETENTION + ",audience"


def account_pairs(text, as_of):
    rows = []
    ids = set()
    titles = set()
    scope = set()
    reader = csv.reader(StringIO(text.lstrip("\ufeff")), strict=True)
    header = next(reader, [])
    if header not in (HEADER.split(","), RETENTION.split(",")):
        raise ValueError("请使用发布前评估的历史 CSV 表头")
    for values in reader:
        if not values:
            continue
        if len(values) != len(header) or not all(x.strip() for x in values):
            raise ValueError(f"第 {reader.line_num} 行字段不完整")
        platform, account, kind, post, ts, title, n, c, w, *retention = [
            s.strip() for s in values
        ]
        scope.add((platform, account, kind))
        if len(scope) > 1:
            raise ValueError("每次只比较同平台、账号及形式的作品")
        if not all(x.isdecimal() and len(x) <= 13 for x in (ts, n, c, w, *retention)):
            raise ValueError("发布时间和人数须为非负整数")
        ts, n, c, w = map(int, (ts, n, c, w))
        if not 10**8 <= ts <= as_of - 7 * DAY:
            raise ValueError("历史作品必须在评估时点前满 7 天，请使用 Unix 秒")
        if not n or not w <= c <= n:
            raise ValueError(
                "要求曝光大于零，完播人数不超过点击人数，点击人数不超过曝光人数"
            )
        if post in ids or normalize(title) in titles:
            raise ValueError("历史作品 ID 或标题重复")
        ids.add(post)
        titles.add(normalize(title))
        if retention:
            retention = list(map(int, retention))
            if not c >= retention[0] >= retention[1] >= w:
                raise ValueError("要求点击人数 ≥ 5 秒留存 ≥ 中段留存 ≥ 完播")
        rows.append((ts, post, title, n, c, w, *retention))
    if not rows or len(rows) > 5000:
        raise ValueError("请提供 1 至 5000 条成熟历史")
    rows.sort()
    pairs = []
    for a, b in zip(rows[::2], rows[1::2], strict=False):
        if b[0] - a[0] <= 14 * DAY:
            pairs.append(
                (
                    a[0],
                    b[0],
                    (a[2], b[2]),
                    [int(np.sign(a[k] * b[3] - b[k] * a[3])) for k in range(4, len(a))],
                )
            )
    return pairs, next(iter(scope))


def rank_history(text, as_of, a, b):
    pairs, scope = account_pairs(text, as_of)
    split = len(pairs) * 2 // 3
    output = {}
    metrics = ["点击", "完播"]
    if next(csv.reader(StringIO(text.lstrip("\ufeff")))) == RETENTION.split(","):
        metrics.extend(["5 秒留存", "中段留存"])
    for k, metric in enumerate(metrics):
        test = [(*v, y[k]) for _, _, v, y in pairs[split:]]
        cutoff = pairs[split][0] if test else as_of
        train = [
            (*v, y[k])
            for _, end, v, y in pairs[:split]
            if end + 7 * DAY <= cutoff and y[k]
        ]
        result = {
            "train": len(train),
            "test": sum(bool(y) for _, _, y in test),
            "pick": None,
        }
        if len(train) >= 20 and result["test"] >= 10:
            model = phrase_model(train)
            if model is None:
                output[metric] = result
                continue
            predict, vocab = model
            checks = score(
                (pred, y) for pred, (_, _, y) in zip(predict(test), test, strict=True)
            )
            result["check"] = checks
            # Require a positive lower Wilson bound above chance, excluding abstentions.
            n = checks["n"] - checks["ties"]
            if n:
                rate = checks["hits"] / n
                z = 1.96
                checks["lower"] = max(
                    0.0,
                    (
                        rate
                        + z * z / (2 * n)
                        - z * math.sqrt((rate * (1 - rate) + z * z / (4 * n)) / n)
                    )
                    / (1 + z * z / n),
                )
            margin = predict([(a, b, None)])[0]
            supported = all(
                vocab.transform([normalize(a), normalize(b)]).getnnz(axis=1)
            )
            if supported and n >= 10 and checks["lower"] > 0.5 and abs(margin) > 1e-12:
                result["pick"] = "A" if margin > 0 else "B"
        output[metric] = result
    return {"scope": scope, "metrics": output}


def rank_audiences(text, as_of, a, b):
    """Fit separate histories. Segment labels never come from inferred demographics."""
    reader = csv.reader(StringIO(text.lstrip("\ufeff")), strict=True)
    if next(reader, []) != SEGMENTED.split(","):
        return rank_history(text, as_of, a, b)
    groups = {}
    posts = {}
    count = 0
    for row in reader:
        if not row:
            continue
        count += 1
        if count > 5000:
            raise ValueError("请提供 1 至 5000 条成熟历史")
        if len(row) != 12 or not row[-1].strip():
            raise ValueError(f"第 {reader.line_num} 行受众数据缺失")
        key = row[-1].strip()
        if len(groups) >= 12 and key not in groups:
            raise ValueError("每批最多 12 个受众分组")
        identity = [v.strip() for v in row[:6]]
        if posts.setdefault(identity[3], identity) != identity:
            raise ValueError("同一作品的发布时间或标题不一致")
        if key not in groups:
            groups[key] = StringIO()
            groups[key].write(RETENTION + "\n")
        csv.writer(groups[key]).writerow(row[:-1])
    if not groups:
        raise ValueError("未找到受众历史")
    segments = {}
    scope = None
    for key, buf in groups.items():
        rank = rank_history(buf.getvalue(), as_of, a, b)
        if scope is not None and scope != rank["scope"]:
            raise ValueError("分组须使用同一平台、账号及形式")
        scope = rank["scope"]
        segments[key] = rank["metrics"]
    return {"scope": scope, "metrics": {}, "segments": segments}
