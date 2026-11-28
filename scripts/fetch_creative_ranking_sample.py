"""Fetch frozen CreativeRanking images by ZIP byte range, without the 116 GB archive."""

import argparse
import hashlib
import json
import struct
import subprocess
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "reports/creative-ranking-test-sample-v1.json"
INDEX = ROOT / "data/creative-ranking/images-index.bin"
IMAGE_DIR = ROOT / "data/creative-ranking/sample-v1/images"
URL = "https://huggingface.co/datasets/Evan12/CreativeRanking/resolve/main/images.zip"
INDEX_SHA256 = "a70cfa0925d1b9139b24b120eb94ff87a989c35d4ed3c1c81748a5c7860cfb6e"
ARCHIVE_BYTES = 115644329483
CENTRAL = struct.Struct("<4s6H3I5H2I")
LOCAL = struct.Struct("<4s5H3I2H")


def read_index(targets: set[bytes]) -> dict[bytes, tuple[int, int, int, int]]:
    data = INDEX.read_bytes()
    if hashlib.sha256(data).hexdigest() != INDEX_SHA256:
        raise ValueError("CreativeRanking image index hash changed")
    found = {}
    pos = 0
    while pos < len(data):
        row = CENTRAL.unpack_from(data, pos)
        if row[0] != b"PK\x01\x02":
            raise ValueError(f"Invalid central directory at {pos}")
        name_len, extra_len, comment_len = row[10:13]
        name = data[pos + CENTRAL.size : pos + CENTRAL.size + name_len]
        if name.startswith(b"images/") and name[7:] in targets:
            local_offset = row[16]
            if local_offset == 0xFFFFFFFF:
                extra = data[pos + CENTRAL.size + name_len : pos + CENTRAL.size + name_len + extra_len]
                cursor = 0
                while cursor < len(extra):
                    field_type, field_len = struct.unpack_from("<HH", extra, cursor)
                    field = extra[cursor + 4 : cursor + 4 + field_len]
                    if field_type == 1:
                        zip64_pos = 0
                        for value in (row[9], row[8]):
                            if value == 0xFFFFFFFF:
                                zip64_pos += 8
                        local_offset = struct.unpack_from("<Q", field, zip64_pos)[0]
                        break
                    cursor += 4 + field_len
                if local_offset == 0xFFFFFFFF:
                    raise ValueError(f"Missing ZIP64 offset for {name!r}")
            found[name[7:]] = (local_offset, row[8], row[9], row[7])
        pos += CENTRAL.size + name_len + extra_len + comment_len
    if targets - found.keys():
        raise ValueError(f"Images absent from ZIP index: {len(targets - found.keys())}")
    return found


def fetch_one(name: bytes, location: tuple[int, int, int, int]) -> dict:
    offset, compressed_size, uncompressed_size, expected_crc = location
    if compressed_size > 10 * 1024 * 1024:
        raise ValueError(f"Unexpectedly large image: {name!r}")
    destination = IMAGE_DIR / name.decode("ascii")
    if destination.exists():
        image_bytes = destination.read_bytes()
    else:
        end = min(offset + compressed_size + 4096, ARCHIVE_BYTES - 1)
        with tempfile.TemporaryDirectory(dir=IMAGE_DIR) as temporary:
            downloaded = Path(temporary) / "range.bin"
            command = ["curl.exe", "-fLsS", "--range", f"{offset}-{end}",
                       "--max-filesize", str(end - offset + 1), "--output", str(downloaded), URL]
            subprocess.run(command, check=True, timeout=90, capture_output=True)
            chunk = downloaded.read_bytes()
        header = LOCAL.unpack_from(chunk)
        if header[0] != b"PK\x03\x04" or header[3] not in (0, 8):
            raise ValueError(f"Invalid local image header: {name!r}")
        name_start = LOCAL.size
        if chunk[name_start : name_start + header[9]] != b"images/" + name:
            raise ValueError(f"Image name mismatch at byte range: {name!r}")
        payload_start = LOCAL.size + header[9] + header[10]
        payload = chunk[payload_start : payload_start + compressed_size]
        if len(payload) != compressed_size:
            raise ValueError(f"Incomplete compressed image: {name!r}")
        image_bytes = zlib.decompress(payload, -15) if header[3] == 8 else payload
    if len(image_bytes) != uncompressed_size or zlib.crc32(image_bytes) != expected_crc:
        raise ValueError(f"Image size or CRC mismatch: {name!r}")
    with Image.open(BytesIO(image_bytes)) as image:
        image.verify()
    destination.write_bytes(image_bytes)
    return {"filename": name.decode("ascii"), "bytes": len(image_bytes),
            "sha256": hashlib.sha256(image_bytes).hexdigest()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--items", type=int, default=30, help="Number of frozen items to fetch")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if not 1 <= args.items <= len(manifest["items"]):
        raise ValueError("--items exceeds frozen sample")
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    names = {image["filename"].encode("ascii") for item in manifest["items"][:args.items] for image in item["images"]}
    locations = read_index(names)
    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(fetch_one, name, location): name for name, location in locations.items()}
        for future in as_completed(futures):
            results.append(future.result())
    results.sort(key=lambda row: row["filename"])
    output = IMAGE_DIR.parent / "fetch-results.json"
    output.write_text(json.dumps({"items": args.items, "images": results}, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {len(results)} images from {args.items} items at {IMAGE_DIR}")


if __name__ == "__main__":
    main()
