"""Audit day-level label stability and exposure allocation in the frozen image sample."""

import hashlib
import json
import zipfile
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data/creative-ranking/list.zip"
MANIFEST = ROOT / "reports/creative-ranking-test-sample-v1.json"
OUTPUT = ROOT / "reports/creative-ranking-allocation-v1.json"
DAYS = 15
EARLY_DAYS = 7
MIN_HALF_EXPOSURES = 100
BOOTSTRAP_REPETITIONS = 5000


def _correlation(items: list[dict]) -> float:
    x = np.concatenate([item["early_ctr_centered"] for item in items])
    y = np.concatenate([item["exposure_share_change"] for item in items])
    return float(np.corrcoef(x, y)[0, 1])


def analyze() -> dict:
    manifest_bytes = MANIFEST.read_bytes()
    manifest = json.loads(manifest_bytes)
    with ARCHIVE.open("rb") as source:
        archive_sha256 = hashlib.file_digest(source, "sha256").hexdigest()
    if archive_sha256 != manifest["source_archive_sha256"]:
        raise ValueError("CreativeRanking 列表与冻结样本的来源哈希不一致")

    indices = {item["item_id"].encode(): {image["filename"].encode(): position for position, image in enumerate(item["images"])}
               for item in manifest["items"]}
    counts = {item: np.zeros((3, DAYS, 2), dtype=np.int64) for item in indices}
    with zipfile.ZipFile(ARCHIVE) as archive:
        with archive.open("list/test_data_list.txt") as source:
            for line in source:
                item, image, day, exposures, clicks = line.rstrip(b"\r\n").split(b"\t")
                if item not in indices or image not in indices[item]:
                    continue
                day_number = int(day)
                if not 0 <= day_number < DAYS:
                    raise ValueError(f"样本内出现范围外日期：{day_number}")
                position = indices[item][image]
                counts[item][position, day_number, 0] += int(exposures)
                counts[item][position, day_number, 1] += int(clicks)

    daily = np.zeros((DAYS, 2), dtype=np.int64)
    rows = []
    analyzable = []
    for item in manifest["items"]:
        observed = counts[item["item_id"].encode()]
        expected = np.asarray([[image["exposures"], image["clicks"]] for image in item["images"]])
        if not np.array_equal(observed.sum(axis=1), expected):
            raise ValueError(f"样本逐日计数与冻结总计不一致：{item['item_id']}")
        if np.any(observed[:, :, 1] > observed[:, :, 0]):
            raise ValueError(f"点击超过曝光：{item['item_id']}")
        daily += observed.sum(axis=0)
        early = observed[:, :EARLY_DAYS].sum(axis=1)
        late = observed[:, EARLY_DAYS:].sum(axis=1)
        total = observed.sum(axis=1)
        eligible = bool(np.all(early[:, 0] >= MIN_HALF_EXPOSURES) and np.all(late[:, 0] >= MIN_HALF_EXPOSURES))
        row = {
            "item_id": item["item_id"], "eligible_two_halves": eligible,
            "early_exposures": early[:, 0].tolist(), "early_clicks": early[:, 1].tolist(),
            "late_exposures": late[:, 0].tolist(), "late_clicks": late[:, 1].tolist(),
        }
        if eligible:
            early_ctr = early[:, 1] / early[:, 0]
            late_ctr = late[:, 1] / late[:, 0]
            full_ctr = total[:, 1] / total[:, 0]
            early_share = early[:, 0] / early[:, 0].sum()
            late_share = late[:, 0] / late[:, 0].sum()
            row.update({
                "early_ctr_winner": int(np.argmax(early_ctr)),
                "late_ctr_winner": int(np.argmax(late_ctr)),
                "full_ctr_winner": int(np.argmax(full_ctr)),
                "highest_exposure_image": int(np.argmax(total[:, 0])),
                "early_ctr_centered": (early_ctr - early_ctr.mean()).tolist(),
                "exposure_share_change": (late_share - early_share).tolist(),
                "early_winner_largest_share_gain": int(np.argmax(early_ctr) == np.argmax(late_share - early_share)),
            })
            analyzable.append(row)
        rows.append(row)
    if len(analyzable) < 2:
        raise ValueError("达到前后半程最小曝光门槛的商品不足")
    rng = np.random.default_rng(20261128)
    correlation = _correlation(analyzable)
    bootstrapped = []
    for _ in range(BOOTSTRAP_REPETITIONS):
        selected = [analyzable[index] for index in rng.integers(0, len(analyzable), len(analyzable))]
        bootstrapped.append(_correlation(selected))
    pair_agreement = 0
    pair_compared = 0
    for row in analyzable:
        early_rate = np.asarray(row["early_clicks"]) / np.asarray(row["early_exposures"])
        late_rate = np.asarray(row["late_clicks"]) / np.asarray(row["late_exposures"])
        for left, right in ((0, 1), (0, 2), (1, 2)):
            early_difference = np.sign(early_rate[left] - early_rate[right])
            late_difference = np.sign(late_rate[left] - late_rate[right])
            if early_difference and late_difference:
                pair_compared += 1
                pair_agreement += int(early_difference == late_difference)
    return {
        "evaluation_status": "exploratory_third_party_mirror", "archive_sha256": archive_sha256,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "sample_items": len(rows), "eligible_two_halves": len(analyzable),
        "early_days": list(range(EARLY_DAYS)), "late_days": list(range(EARLY_DAYS, DAYS)),
        "minimum_exposures_per_image_per_half": MIN_HALF_EXPOSURES,
        "daily_selected_exposures": daily[:, 0].tolist(), "daily_selected_clicks": daily[:, 1].tolist(),
        "early_late_top1_agreement": sum(row["early_ctr_winner"] == row["late_ctr_winner"] for row in analyzable),
        "early_late_pairwise_agreement": pair_agreement, "early_late_pairs_compared": pair_compared,
        "full_ctr_winner_has_highest_exposure": sum(row["full_ctr_winner"] == row["highest_exposure_image"] for row in analyzable),
        "early_ctr_winner_largest_late_share_gain": sum(row["early_winner_largest_share_gain"] for row in analyzable),
        "early_ctr_vs_later_exposure_share_change_correlation": correlation,
        "item_bootstrap_95pct_interval": np.quantile(bootstrapped, [0.025, 0.975]).tolist(),
        "bootstrap_repetitions": BOOTSTRAP_REPETITIONS,
        "scope": "观察性投放记录；相关性不代表平台分配因果机制或图片本身的点击效果",
        "items": rows,
    }


if __name__ == "__main__":
    report = analyze()
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "items"}, ensure_ascii=False))
