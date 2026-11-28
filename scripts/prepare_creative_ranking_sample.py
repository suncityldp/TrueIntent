"""Freeze an outcome-blind, image-disjoint CreativeRanking test sample."""

import hashlib
import json
import zipfile
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data/creative-ranking/list.zip"
OUTPUT = ROOT / "reports/creative-ranking-test-sample-v1.json"
MIN_EXPOSURES = 1000
SAMPLE_ITEMS = 30
SALT = b"creative-ranking-image-disjoint-seed42-v1:"
ARCHIVE_SHA256 = "eb27800b21e01f6be5976bd00d45caffaa459a582c2f53e3413f993d8935efba"


def main() -> None:
    with ARCHIVE.open("rb") as source:
        observed_hash = hashlib.file_digest(source, "sha256").hexdigest()
    if observed_hash != ARCHIVE_SHA256:
        raise ValueError(f"Unexpected CreativeRanking list archive: {observed_hash}")
    with zipfile.ZipFile(ARCHIVE) as archive:
        development_images = set()
        for split in ("train", "val"):
            with archive.open(f"list/{split}_data_list.txt") as source:
                development_images.update(row.split(b"\t", 2)[1] for row in source)

        eligible = []
        image_disjoint_items = 0
        seen_items = set()
        current_item = None
        creatives = defaultdict(lambda: [0, 0])

        def finish_item() -> None:
            nonlocal image_disjoint_items
            if current_item is None:
                return
            available = [
                (image, counts) for image, counts in creatives.items()
                if counts[0] >= MIN_EXPOSURES and image not in development_images
            ]
            if len(available) < 3:
                return
            image_disjoint_items += 1
            available.sort(key=lambda row: (-row[1][0], row[0]))
            chosen = available[:3]
            eligible.append({
                "item_id": current_item.decode("ascii"),
                "selection_hash": hashlib.sha256(SALT + current_item).hexdigest(),
                "images": [
                    {"filename": name.decode("ascii"), "exposures": counts[0], "clicks": counts[1]}
                    for name, counts in chosen
                ],
            })

        with archive.open("list/test_data_list.txt") as source:
            for row in source:
                item, image, _day, pv, clicks = row.rstrip(b"\r\n").split(b"\t")
                if item != current_item:
                    finish_item()
                    if item in seen_items:
                        raise ValueError(f"Noncontiguous item in test list: {item!r}")
                    seen_items.add(item)
                    current_item = item
                    creatives = defaultdict(lambda: [0, 0])
                counts = creatives[image]
                counts[0] += int(pv)
                counts[1] += int(clicks)
            finish_item()

    eligible.sort(key=lambda row: row["selection_hash"])
    if len(eligible) < SAMPLE_ITEMS:
        raise ValueError(f"Only {len(eligible)} eligible items; expected {SAMPLE_ITEMS}")
    selected = []
    selected_images = set()
    for item in eligible:
        filenames = {image["filename"] for image in item["images"]}
        if filenames & selected_images:
            continue
        selected.append(item)
        selected_images.update(filenames)
        if len(selected) == SAMPLE_ITEMS:
            break
    if len(selected) != SAMPLE_ITEMS:
        raise ValueError(f"Only {len(selected)} image-disjoint items selected")
    manifest = {
        "version": "creative-ranking-test-sample-v1",
        "source_archive_sha256": ARCHIVE_SHA256,
        "split": "mirror test; product-disjoint from train and val",
        "selection": "SHA-256 order of fixed salt plus item ID; greedily keep items with unique selected images; no click-count filtering or sorting",
        "min_exposures_per_selected_image": MIN_EXPOSURES,
        "images_per_item": 3,
        "eligible_items": image_disjoint_items,
        "sample_items": SAMPLE_ITEMS,
        "items": selected,
    }
    content = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    if OUTPUT.exists() and OUTPUT.read_text(encoding="utf-8") != content:
        raise RuntimeError(f"Frozen sample differs from current data: {OUTPUT}")
    OUTPUT.write_text(content, encoding="utf-8")
    print(f"{image_disjoint_items} eligible items; froze {SAMPLE_ITEMS} at {OUTPUT}")


if __name__ == "__main__":
    main()
