"""Tests for two-stage progressive PDP sequence simulation, visual redundancy, and log-grounded personas."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

from PIL import Image

from trueintent import storage
from trueintent.models import MediaSlot, Persona, Provider
from trueintent.pdp_sequence import PdpSequenceRequest, audit_media_sequence, evaluate_pdp_sequence
from trueintent.persona_grounding import (
    PainPointFrequency,
    PersonaGroundingRequest,
    SessionClusterStat,
    ground_personas_from_logs,
)


def _save_png(color: tuple[int, int, int], stripe_color: tuple[int, int, int] | None = None) -> str:
    img = Image.new("RGB", (64, 64), color)
    if stripe_color is not None:
        for y in range(0, 64, 4):
            for x in range(64):
                img.putpixel((x, y), stripe_color)
    buf = BytesIO()
    img.save(buf, format="PNG")
    raw = buf.getvalue()
    mid = str(uuid4())
    storage.save_material(
        {
            "id": mid,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "filename": f"{mid}.png",
            "mime": "image/png",
            "width": 64,
            "height": 64,
            "model_id": "raw_upload",
            "extracted": None,
        },
        raw,
    )
    return mid


class PdpMockClient:
    def __init__(self):
        self.stage1_calls = 0
        self.stage2_calls = 0

    async def chat_json_raw(self, _sys: str, user: str, *, use_cache=None, cache_namespace=""):
        data = json.loads(user)
        pid = data["消费者"]["id"]
        if cache_namespace == "pdp_stage1_v1":
            self.stage1_calls += 1
            if pid == "p_bounce":
                return {
                    "fold_action": "直接划走退出",
                    "attention_focus": "首屏价格太高",
                    "natural_response": "首屏超预算，直接划走。",
                    "direct_intent_score": 1,
                    "purchase_barriers": ["价格超预算"],
                }, {}, False
            return {
                "fold_action": "继续下滑细看",
                "attention_focus": "国补到手价腰带",
                "natural_response": "价格还可以，下滑看看安装尺寸和噪音实测。",
                "direct_intent_score": 3,
                "purchase_barriers": ["想看实测噪音"],
            }, {}, False
        self.stage2_calls += 1
        return {
            "natural_response": "第 3 槽的规格卡和实测噪音打消了顾虑，准备加购。",
            "selected_action": "加购",
            "direct_intent_score": 4,
            "decisive_slot_index": 3,
            "hard_veto_reason": "none",
            "purchase_barriers": [],
            "recognized_benefits": ["低噪实测", "免费送装"],
        }, {}, False


def test_pdp_visual_redundancy_and_two_stage_progressive_reveal(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "pdp.sqlite3")
    m1 = _save_png((230, 235, 240))
    m2 = _save_png((228, 233, 238))  # Near-identical angle/tone -> cosine > 0.88!
    m3 = _save_png((20, 40, 180), stripe_color=(240, 220, 40))  # Visually distinct spec card

    slots_static = [
        MediaSlot(slot_index=1, modality="hero_image", material_id=m1, caption_or_ocr_hint="精修主图正面", is_above_fold=True),
        MediaSlot(slot_index=2, modality="hero_image", material_id=m2, caption_or_ocr_hint="精修主图微调角度", is_above_fold=False),
        MediaSlot(slot_index=3, modality="hero_image", material_id=m3, caption_or_ocr_hint="场景静图", is_above_fold=False),
    ]
    audit = audit_media_sequence(slots_static, category="appliance")
    assert audit["visual_redundancy_alert"] is True
    assert 2 in audit["redundant_slot_indices"]
    assert len(audit["missing_category_evidence"]) == 2
    assert any("视觉冗余" in rec for rec in audit["recommendations"])
    assert any("动态功能" in rec for rec in audit["recommendations"])

    # Two-stage progressive reveal skips Stage 2 for bounced personas
    slots_mixed = [
        MediaSlot(slot_index=1, modality="viewport_screenshot", material_id=m1, caption_or_ocr_hint="首屏国补2399", is_above_fold=True),
        MediaSlot(slot_index=2, modality="video_keyframe", material_id=m2, caption_or_ocr_hint="18分贝低噪实测视频", is_above_fold=False),
        MediaSlot(slot_index=3, modality="spec_card", material_id=m3, caption_or_ocr_hint="外机尺寸与送装拆旧流程卡", is_above_fold=False),
    ]
    personas = [
        Persona(id="p_bounce", segment="低预算快划客", need="找1500内便宜空调", budget=1500, concern="价格超预算", weight=1.0),
        Persona(id="p_scroll", segment="深度参数研究客", need="买卧室静音一级能效空调", budget=3000, concern="噪音与尺寸", weight=2.0),
    ]
    req = PdpSequenceRequest(
        title="1.5 匹新一级能效变频空调",
        price_banner="国补后到手价 2399 元",
        category="appliance",
        media_slots=slots_mixed,
        personas=personas,
        provider=Provider(base_url="http://mock.local/v1", chat_model="mock-vlm", enable_vision=True),
        progressive_reveal=True,
    )
    mock_client = PdpMockClient()
    result = asyncio.run(evaluate_pdp_sequence(req, client=mock_client))
    assert mock_client.stage1_calls == 2
    assert mock_client.stage2_calls == 1  # p_bounce skipped Stage 2!
    funnel = result["survival_funnel"]
    assert funnel["stage2_calls_saved_by_bounce"] == 1
    assert funnel["above_fold_bounce_rate"] == round(1.0 / 3.0, 4)
    assert funnel["decisive_slot_distribution"] == {3: 1}


def test_persona_grounding_filters_bounce_and_injects_qa_pain_points():
    req = PersonaGroundingRequest(
        scenario="2399元 1.5匹新一级能效空调",
        product_price=2399.0,
        target_panel_size=12,
        session_clusters=[
            SessionClusterStat(
                cluster_name="3秒秒跳客",
                session_share=0.25,
                avg_scroll_depth=0.1,
                avg_dwell_seconds=3.0,
                is_instant_bounce=True,
                price_band_min=1000,
                price_band_max=2000,
            ),
            SessionClusterStat(
                cluster_name="快速比价客",
                session_share=0.30,
                avg_scroll_depth=1.8,
                avg_dwell_seconds=25.0,
                price_band_min=1800,
                price_band_max=2500,
                archetype_hint="skimmer",
            ),
            SessionClusterStat(
                cluster_name="深度参数研究客",
                session_share=0.25,
                avg_scroll_depth=6.5,
                avg_dwell_seconds=140.0,
                price_band_min=2300,
                price_band_max=3600,
                archetype_hint="deep_researcher",
            ),
            SessionClusterStat(
                cluster_name="老客换新直购客",
                session_share=0.20,
                avg_scroll_depth=3.5,
                avg_dwell_seconds=65.0,
                price_band_min=2400,
                price_band_max=4000,
                archetype_hint="returning_replacer",
            ),
        ],
        pain_points=[
            PainPointFrequency(keyword="铜管几排", frequency=180, category="spec"),
            PainPointFrequency(keyword="外机尺寸能不能放进百叶窗", frequency=145, category="install"),
            PainPointFrequency(keyword="旧空调挂五楼收不收高空费", frequency=120, category="install"),
            PainPointFrequency(keyword="国补怎么领", frequency=210, category="subsidy"),
        ],
        seed=42,
    )
    res = ground_personas_from_logs(req)
    assert len(res["filtered_bounce_clusters"]) == 1
    assert res["filtered_bounce_clusters"][0]["cluster_name"] == "3秒秒跳客"
    assert res["retained_session_share"] == 0.75
    assert len(res["personas"]) == 12
    assert res["validation"]["status"] == "healthy"
    for p in res["personas"]:
        attrs = p["attributes"]
        for key in ("price_sensitivity", "exploration_depth", "quality_weight", "service_weight", "risk_aversion"):
            assert 0.05 <= float(attrs[key]) <= 0.99
        assert attrs["verification_checklist"]
        assert any(kw in p["concern"] for kw in ("铜管几排", "外机尺寸", "高空费", "国补怎么领"))
