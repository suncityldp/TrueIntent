"""Audit the CreativeRanking list archive without extracting its large text files."""

import hashlib
import json
import zipfile
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data/creative-ranking/list.zip"
OUTPUT = ROOT / "reports/CreativeRanking-镜像列表核查.json"
MEMBERS = {
    split: f"list/{split}_data_list.txt" for split in ("train", "val", "test")
}


def main() -> None:
    with ARCHIVE.open("rb") as source:
        archive_hash = hashlib.file_digest(source, "sha256").hexdigest()
    result = {"archive_sha256": archive_hash, "splits": {}}
    item_sets = {}
    with zipfile.ZipFile(ARCHIVE) as archive:
        for split, member in MEMBERS.items():
            items = set()
            days = Counter()
            errors = Counter()
            rows = 0
            pv_sum = 0
            clk_sum = 0
            content_hash = hashlib.sha256()
            with archive.open(member) as source:
                for raw in source:
                    content_hash.update(raw)
                    rows += 1
                    fields = raw.rstrip(b"\r\n").split(b"\t")
                    if len(fields) != 5:
                        errors["field_count"] += 1
                        continue
                    item, image, day, pv_raw, clk_raw = fields
                    items.add(item)
                    days[day.decode("ascii")] += 1
                    if not image.endswith(b".png"):
                        errors["image_extension"] += 1
                    try:
                        pv, clk = int(pv_raw), int(clk_raw)
                    except ValueError:
                        errors["non_numeric_counts"] += 1
                        continue
                    if pv < 0 or clk < 0 or clk > pv:
                        errors["invalid_counts"] += 1
                    pv_sum += pv
                    clk_sum += clk
            item_sets[split] = items
            result["splits"][split] = {
                "rows": rows,
                "unique_items": len(items),
                "days": dict(sorted(days.items())),
                "exposures": pv_sum,
                "clicks": clk_sum,
                "errors": dict(errors),
                "uncompressed_sha256": content_hash.hexdigest(),
            }
        result["item_overlap"] = {
            f"{left}_{right}": len(item_sets[left] & item_sets[right])
            for left, right in (("train", "val"), ("train", "test"), ("val", "test"))
        }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(OUTPUT)
    print(json.dumps({"item_overlap": result["item_overlap"], "splits": {k: {"rows": v["rows"], "unique_items": v["unique_items"], "errors": v["errors"]} for k, v in result["splits"].items()}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
