import json
from pathlib import Path

import pytest

from marketbench.preregistration import Protocol, freeze, verify


EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "preregistration-example.json"


def test_preregistration_is_write_once_and_detects_changed_protocol(tmp_path):
    frozen = freeze(EXAMPLE, tmp_path)
    record = verify(frozen)
    assert record["protocol"]["protocol_intent"] == "exploratory"
    assert record["protocol"]["minimum_meaningful_effect"] is None
    assert len(record["protocol_sha256"]) == 64
    with pytest.raises(FileExistsError):
        freeze(EXAMPLE, tmp_path)
    altered = json.loads(frozen.read_text(encoding="utf-8"))
    altered["protocol"]["primary_metric"] = "测试后改成准确率"
    frozen.write_text(json.dumps(altered, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="记录摘要不匹配"):
        verify(frozen)

    altered["protocol"]["primary_metric"] = record["protocol"]["primary_metric"]
    altered["frozen_at"] = "测试后修改的时间"
    frozen.write_text(json.dumps(altered, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="记录摘要不匹配"):
        verify(frozen)


def test_formal_preregistration_requires_effect_threshold_and_sample_size():
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    payload["protocol_intent"] = "formal"
    with pytest.raises(ValueError, match="最小有效改善与所需样本量"):
        Protocol.model_validate(payload)
    payload["minimum_meaningful_effect"] = 0.002
    payload["required_sample_size"] = 500
    assert Protocol.model_validate(payload).protocol_intent == "formal"


def test_protocol_rejects_extra_fields_and_nonfinite_threshold():
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    payload["metric_directon"] = "higher"
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        Protocol.model_validate(payload)
    del payload["metric_directon"]
    payload["minimum_meaningful_effect"] = float("inf")
    with pytest.raises(ValueError, match="finite"):
        Protocol.model_validate(payload)
