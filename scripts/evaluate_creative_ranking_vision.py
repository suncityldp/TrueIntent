"""Run a frozen image-only ranking probe on CreativeRanking mirror test items."""

import argparse
import base64
import hashlib
import json
import os
import time
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "reports/creative-ranking-test-sample-v1.json"
PROTOCOL = ROOT / "reports/creative-ranking-vision-protocol-v1.json"
CALLS = ROOT / "data/creative-ranking/vision-calls-v1.jsonl"
IMAGE_DIR = ROOT / "data/creative-ranking/sample-v1/images"
BASE_URL = "http://127.0.0.1:1235/v1"
MODEL = "qwen3.8-27b-gsq-rco"
SYSTEM = (
    "你在比较同一商品的三张电商广告图片。只根据图片本身判断用户在商品列表中更可能点击哪张。"
    "不要假设你知道实际点击数据、投放位置或价格。只返回 JSON 对象，例如 "
    '{"ranking":["B","A","C"]}，按预计点击率从高到低排列，三个字母各出现一次。'
)
PROMPT = "请按 A、B、C 三张图片的预计点击率从高到低排序。"


def freeze() -> None:
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    manifest_bytes = MANIFEST.read_bytes()
    manifest = json.loads(manifest_bytes)
    items = []
    for item in manifest["items"]:
        ordered = sorted(item["images"], key=lambda image: hashlib.sha256(
            (item["item_id"] + ":" + image["filename"] + ":order-v1").encode()
        ).hexdigest())
        images = []
        for label, image in zip("ABC", ordered, strict=True):
            path = IMAGE_DIR / image["filename"]
            if not path.is_file():
                raise FileNotFoundError(path)
            images.append({"label": label, "filename": image["filename"],
                           "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        items.append({"item_id": item["item_id"], "images": images})
    protocol = {
        "version": "creative-ranking-vision-v1",
        "source_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "model": MODEL,
        "base_url": BASE_URL,
        "temperature": 0,
        "system_prompt": SYSTEM,
        "user_prompt": PROMPT,
        "planned_calls": len(items),
        "scope": "Third-party mirror; image-only exploratory ranking, observational clicks",
        "items": items,
    }
    PROTOCOL.write_text(json.dumps(protocol, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Frozen {len(items)} items at {PROTOCOL}")


def run(limit: int) -> None:
    protocol_bytes = PROTOCOL.read_bytes()
    protocol = json.loads(protocol_bytes)
    if hashlib.sha256(MANIFEST.read_bytes()).hexdigest() != protocol["source_manifest_sha256"]:
        raise ValueError("Sample manifest changed after protocol freeze")
    protocol_hash = hashlib.sha256(protocol_bytes).hexdigest()
    done = {}
    if CALLS.exists():
        for line in CALLS.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if record["protocol_sha256"] != protocol_hash or record["item_id"] in done:
                raise ValueError("Call checkpoint does not match frozen protocol")
            done[record["item_id"]] = record
    with httpx.Client(timeout=300) as client, CALLS.open("a", encoding="utf-8") as output:
        for item in protocol["items"][:limit]:
            if item["item_id"] in done:
                continue
            content = [{"type": "text", "text": protocol["user_prompt"]}]
            for image in item["images"]:
                data = (IMAGE_DIR / image["filename"]).read_bytes()
                if hashlib.sha256(data).hexdigest() != image["sha256"]:
                    raise ValueError(f"Image changed: {image['filename']}")
                content.append({"type": "text", "text": f"图片 {image['label']}："})
                content.append({"type": "image_url", "image_url": {
                    "url": "data:image/png;base64," + base64.b64encode(data).decode("ascii")}})
            payload = {"model": protocol["model"], "temperature": protocol["temperature"],
                       "messages": [{"role": "system", "content": protocol["system_prompt"]},
                                    {"role": "user", "content": content}]}
            started = time.monotonic()
            response = client.post(f"{protocol['base_url']}/chat/completions", json=payload)
            response.raise_for_status()
            raw = response.json()
            answer = raw["choices"][0]["message"]["content"]
            record = {"item_id": item["item_id"], "protocol_sha256": protocol_hash,
                      "elapsed_seconds": round(time.monotonic() - started, 3),
                      "answer": answer, "raw_response": raw}
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
            output.flush()
            os.fsync(output.fileno())
            print(f"Saved {item['item_id']} ({len(done) + 1}/{limit})", flush=True)
            done[item["item_id"]] = record


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()
    if args.freeze:
        freeze()
    else:
        run(args.limit)


if __name__ == "__main__":
    main()
