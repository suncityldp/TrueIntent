"""Fetch or verify pinned public benchmark inputs without overwriting local data."""

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .benchmarks import REGISTRY
from .behavior import FILES as OPERA_FILES, REVISION as OPERA_REVISION
from .rees46 import SOURCE_SHA256 as REES46_SHA256, SOURCE_URL as REES46_URL


ROOT = Path(__file__).resolve().parents[2]
TWIN_REVISION = "ae844ad12168c18d604fad0f68e1de8041cc23bf"
TWIN_BASE = f"{REGISTRY['twin-persona']['source_url']}/resolve/{TWIN_REVISION}/question_catalog_and_human_response_csv"
SOURCES = {
    "uci": [
        ("data/uci-online-shoppers.zip", REGISTRY["uci"]["download_url"], "2972e6184d3ad7beaaa831d9fc2b059dc3ee29df69d1ec593c466a5cd8485d14"),
    ],
    "upworthy": [
        ("data/upworthy/exploratory.csv", REGISTRY["upworthy"]["download_url"], "8368313b060f4015a0c6fb34e6d788163cee29554144aba9390b14922eb9d8ce"),
    ],
    "hillstrom": [
        ("data/hillstrom/hillstrom.csv.gz", REGISTRY["hillstrom"]["download_url"], "bab6578f60db5d792f1c2372c502f029152a5249cf5ea84390f3b7f885d7234f"),
    ],
    "taobao-intent": [
        ("data/taobao/umap2020_TSD_Wang.csv", REGISTRY["taobao-intent"]["download_url"], "bd6ca851d0cbf2d58fe22e662c9232b835d8b1ad064487b7d787a7a0b4369400"),
    ],
    "twin-persona": [
        (f"data/twin/{name}", f"{TWIN_BASE}/{name}", digest)
        for name, digest in (
            ("wave1_3_response.csv", "fc227b1682e2654fd4b2a8152294b68118c0e3be4d83f4a9af5f3e96df56d3f0"),
            ("wave4_response.csv", "09ec1a88bdd48fec95963da3102df0ca467378bf729cbc1c0b869b0f1e4fb942"),
            ("question_catalog.json", "e72e305f0c7c83bb990e97de4c0cf2c718ead18cc197239b7feeb354c9ac1bef"),
        )
    ],
    "opera-behavior": [
        (f"data/opera/OPeRA_filtered/{name}",
         f"https://huggingface.co/datasets/NEU-HAI/OPeRA/resolve/{OPERA_REVISION}/OPeRA_filtered/{name}", digest)
        for name, digest in OPERA_FILES.items()
    ],
    "rees46-electronics": [
        ("data/rees46/electronics-events.csv.gz", REES46_URL, REES46_SHA256),
    ],
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, content: bytes):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".part", delete=False) as target:
            temporary = Path(target.name)
            target.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def verified_file(path: Path, expected: str, url: str, verify_only: bool) -> dict:
    status = "verified_existing"
    if not path.exists():
        if verify_only:
            raise FileNotFoundError(f"缺少 {path}；不下载模式不能补齐")
        path.parent.mkdir(parents=True, exist_ok=True)
        status = "downloaded_verified"
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".part", delete=False) as target:
                temporary = Path(target.name)
                with urlopen(url, timeout=60) as source:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        target.write(chunk)
            actual = sha256_file(temporary)
            if actual != expected:
                raise ValueError(f"{path.name} 来源文件 SHA-256 不匹配：{actual}，预期 {expected}")
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    actual = sha256_file(path)
    if actual != expected:
        raise ValueError(f"{path.name} 本地 SHA-256 不匹配：{actual}，预期 {expected}；原文件未覆盖")
    return {"path": str(path), "source_url": url, "sha256": actual, "bytes": path.stat().st_size, "status": status}


def prepare_uci(root: Path, verify_only: bool) -> Path:
    archive_path = root / SOURCES["uci"][0][0]
    csv_path = root / "data/uci/online_shoppers_intention.csv"
    expected = "b3055ee355f59134d851d32641183cb4a8b45def7124d2f50442a042f358e0d9"
    if not csv_path.exists():
        if verify_only:
            raise FileNotFoundError(f"缺少 {csv_path}")
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive_path) as archive:
            content = archive.read("online_shoppers_intention.csv")
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError("UCI ZIP 内 CSV 的 SHA-256 不匹配")
        atomic_write(csv_path, content)
    if sha256_file(csv_path) != expected:
        raise ValueError("UCI 本地 CSV 的 SHA-256 不匹配；原文件未覆盖")
    return csv_path


def prepare_twin(root: Path, verify_only: bool) -> Path:
    archive_path = root / "data/twin/twin-wave-baseline-input.zip"
    files = SOURCES["twin-persona"]
    if not archive_path.exists():
        if verify_only:
            raise FileNotFoundError(f"缺少 {archive_path}")
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=archive_path.parent, prefix=f".{archive_path.name}.", suffix=".part", delete=False) as target:
                temporary = Path(target.name)
            with ZipFile(temporary, "w") as archive:
                for relative, _, _ in files:
                    path = root / relative
                    member = ZipInfo(path.name, date_time=(1980, 1, 1, 0, 0, 0))
                    member.compress_type = ZIP_DEFLATED
                    archive.writestr(member, path.read_bytes())
            os.replace(temporary, archive_path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    with ZipFile(archive_path) as archive:
        if set(archive.namelist()) != {Path(relative).name for relative, _, _ in files}:
            raise ValueError("Twin 本地 ZIP 的成员与三个源文件不一致")
        for relative, _, expected in files:
            if hashlib.sha256(archive.read(Path(relative).name)).hexdigest() != expected:
                raise ValueError(f"Twin 本地 ZIP 中 {Path(relative).name} 的 SHA-256 不匹配")
    return archive_path


def fetch(dataset: str, root: Path = ROOT, verify_only: bool = False) -> dict:
    if dataset not in SOURCES:
        raise ValueError(f"{dataset} 没有已核验的直接获取方案")
    files = [verified_file(root / relative, digest, url, verify_only) for relative, url, digest in SOURCES[dataset]]
    input_path = prepare_uci(root, verify_only) if dataset == "uci" else prepare_twin(root, verify_only) if dataset == "twin-persona" else root / "data/opera/OPeRA_filtered" if dataset == "opera-behavior" else root / SOURCES[dataset][0][0]
    input_hash = (
        hashlib.sha256(json.dumps({name: {"sha256": digest, "bytes": (input_path / name).stat().st_size}
                                   for name, digest in OPERA_FILES.items()}, sort_keys=True).encode()).hexdigest()
        if dataset == "opera-behavior" else sha256_file(input_path)
    )
    result = {
        "dataset_id": REGISTRY[dataset]["dataset_id"],
        "source_version": REGISTRY[dataset]["source_version"],
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": files,
        "benchmark_input": str(input_path),
        "benchmark_input_sha256": input_hash,
        "status": "verified_existing" if all(item["status"] == "verified_existing" for item in files) else "downloaded_verified",
    }
    if not verify_only:
        manifest_path = root / "data/download-manifests" / f"{dataset}.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(manifest_path, json.dumps(result, ensure_ascii=False, indent=2).encode("utf-8"))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch or verify pinned public MarketBench datasets")
    parser.add_argument("dataset", choices=sorted(SOURCES))
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    print(json.dumps(fetch(args.dataset, args.root.resolve(), args.verify_only), ensure_ascii=False, indent=2))
