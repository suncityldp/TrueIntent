"""Match CreativeRanking list filenames against the remote ZIP central directory."""

import hashlib
import json
import struct
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "data/creative-ranking/images-index.bin"
LIST = ROOT / "data/creative-ranking/list.zip"
OUTPUT = ROOT / "reports/CreativeRanking-镜像图片目录核查.json"
HEADER = struct.Struct("<4s6H3I5H2I")


def main() -> None:
    data = INDEX.read_bytes()
    names = set()
    offset = 0
    entries = 0
    png_entries = 0
    while offset < len(data):
        fields = HEADER.unpack_from(data, offset)
        if fields[0] != b"PK\x01\x02":
            raise ValueError(f"ZIP central directory signature mismatch at {offset}")
        name_len, extra_len, comment_len = fields[10:13]
        name = data[offset + HEADER.size : offset + HEADER.size + name_len]
        entries += 1
        if name.startswith(b"images/") and name.endswith(b".png"):
            png_entries += 1
            names.add(name[len(b"images/") :])
        offset += HEADER.size + name_len + extra_len + comment_len
    if offset != len(data):
        raise ValueError("ZIP central directory has trailing or truncated bytes")

    result = {"directory_bytes": len(data), "directory_sha256": hashlib.sha256(data).hexdigest(),
              "entries": entries, "png_entries": png_entries,
              "unique_png_names": len(names), "splits": {}}
    used_names = {}
    with zipfile.ZipFile(LIST) as archive:
        for split in ("train", "val", "test"):
            rows = 0
            missing_rows = 0
            missing_names = set()
            split_names = set()
            with archive.open(f"list/{split}_data_list.txt") as source:
                for row in source:
                    rows += 1
                    image = row.split(b"\t", 2)[1]
                    split_names.add(image)
                    if image not in names:
                        missing_rows += 1
                        missing_names.add(image)
            used_names[split] = split_names
            result["splits"][split] = {"rows": rows, "missing_image_rows": missing_rows,
                                       "unique_images": len(split_names),
                                       "unique_missing_images": len(missing_names),
                                       "missing_examples": [x.decode("ascii") for x in sorted(missing_names)[:5]]}
    result["image_overlap"] = {
        f"{left}_{right}": len(used_names[left] & used_names[right])
        for left, right in (("train", "val"), ("train", "test"), ("val", "test"))
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
