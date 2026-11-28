import hashlib
import io
import json

import pytest

from marketbench import download


def test_fetch_downloads_verified_file_then_reuses_it(tmp_path, monkeypatch):
    content = b"headline,clicks\nexample,1\n"
    expected = hashlib.sha256(content).hexdigest()
    monkeypatch.setitem(download.SOURCES, "upworthy", [("data/upworthy/exploratory.csv", "https://example.invalid/source", expected)])
    calls = []

    def fake_urlopen(url, timeout):
        calls.append((url, timeout))
        return io.BytesIO(content)

    monkeypatch.setattr(download, "urlopen", fake_urlopen)
    first = download.fetch("upworthy", tmp_path)
    assert first["status"] == "downloaded_verified"
    assert first["benchmark_input_sha256"] == expected
    assert calls == [("https://example.invalid/source", 60)]
    assert json.loads((tmp_path / "data/download-manifests/upworthy.json").read_text(encoding="utf-8"))["files"][0]["sha256"] == expected

    second = download.fetch("upworthy", tmp_path)
    assert second["status"] == "verified_existing"
    assert len(calls) == 1
    source = tmp_path / "data/upworthy/exploratory.csv"
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="本地 SHA-256 不匹配"):
        download.fetch("upworthy", tmp_path, verify_only=True)
    assert source.read_bytes() == b"changed"


def test_fetch_rejects_download_with_unexpected_digest(tmp_path, monkeypatch):
    destination = tmp_path / "source.csv"
    monkeypatch.setattr(download, "urlopen", lambda url, timeout: io.BytesIO(b"changed"))
    with pytest.raises(ValueError, match="来源文件 SHA-256 不匹配"):
        download.verified_file(destination, hashlib.sha256(b"expected").hexdigest(), "https://example.invalid/source", False)
    assert not destination.exists()
    assert list(tmp_path.iterdir()) == []


def test_verify_only_does_not_create_missing_directories(tmp_path):
    destination = tmp_path / "missing" / "source.csv"
    with pytest.raises(FileNotFoundError, match="不下载模式"):
        download.verified_file(destination, "0" * 64, "https://example.invalid/source", True)
    assert list(tmp_path.iterdir()) == []


def test_unverified_creative_ranking_has_no_direct_download():
    with pytest.raises(ValueError, match="没有已核验的直接获取方案"):
        download.fetch("creative-ranking", verify_only=True)
