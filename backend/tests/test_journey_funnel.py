"""Tests for v0.9.2 mobile App purchase journey funnel, QR capture & long-screenshot slicer."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from trueintent import __version__, api, journey_funnel, mcp_server, mobile_ingest, presets, qr_svg, storage
from trueintent.host_judging import HostAggregateRequest, HostPrepareRequest, aggregate_host_judging, prepare_host_judging
from trueintent.journey_funnel import (
    JourneyCompareRequest,
    JourneyFunnelRequest,
    JourneySpec,
    JourneyStep,
    run_journey_compare,
    run_journey_funnel,
)
from trueintent.models import GroundTruthLedger, Persona, Provider


def _png_bytes(width: int, height: int, bands: list[tuple[int, int, int]]) -> bytes:
    img = Image.new("RGB", (width, height), bands[0])
    draw = ImageDraw.Draw(img)
    band_h = max(1, height // max(1, len(bands)))
    for i, color in enumerate(bands):
        y0 = i * band_h
        y1 = height if i == len(bands) - 1 else (i + 1) * band_h
        draw.rectangle([0, y0, width, y1], fill=color)
        # Add high-contrast geometric marker per band so perceptual histograms differ strongly
        draw.rectangle([20 + (i * 25) % max(40, width - 80), y0 + 20, width - 20, min(y1 - 10, y0 + 120)], fill=(255 - color[0], 255 - color[1], (color[2] + 90) % 256))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _weighted_personas() -> list[Persona]:
    return [
        Persona(id="jp_0", segment="高敏低价派", need="卧室省电空调", budget=2100.0, concern="最怕点进去涨价", weight=2.0),
        Persona(id="jp_1", segment="务实刚需派", need="靠谱包修", budget=2900.0, concern="害怕隐形安装费", weight=1.0),
        Persona(id="jp_2", segment="母婴品质派", need="静音无风感", budget=3800.0, concern="重视官方包修", weight=1.0),
        Persona(id="jp_3", segment="即时下单派", need="今天买周末装", budget=4200.0, concern="别让我跳转太多步", weight=1.0),
    ]


def _sample_provider(*, enable_vision: bool = False) -> Provider:
    return Provider(
        base_url="http://127.0.0.1:1234/v1",
        chat_model="fake-vlm-model",
        embedding_model="",
        use_cache=False,
        max_concurrency=2,
        enable_vision=enable_vision,
    )


def test_qr_svg_encoder_rs_and_bch_versions():
    # Reed-Solomon zero-syndrome guarantee for all Versions 1..10 ECC-L
    for ver, (_, blocks, _) in qr_svg._VERSION_SPECS.items():
        for _, d_len, e_len in blocks:
            data = [(i * 41 + ver) % 256 for i in range(d_len)]
            full = data + qr_svg.rs_encode(data, e_len)
            for root_exp in range(e_len):
                val = 0
                for coeff in full:
                    val = qr_svg._gf_mul(val, qr_svg._EXP[root_exp]) ^ coeff
                assert val == 0

    assert qr_svg._bch_version_bits(7) == 0x07C94
    assert qr_svg._bch_format_bits(0) == 0x77C4

    for text in (
        "http://192.168.1.25:8000/mobile-capture?s=abc1234567&t=tok987654",
        "https://example.com/" + ("x" * 240),
    ):
        matrix = qr_svg.encode_qr_matrix(text)
        n = len(matrix)
        assert n in range(21, 58, 4)
        # 7x7 finder corners, timing bit, and dark module
        assert matrix[0][0] and matrix[0][6] and matrix[6][0] and matrix[6][6]
        assert not matrix[7][7]
        assert matrix[n - 8][8] is True
        svg = qr_svg.generate_qr_svg(text, scale=4)
        assert svg.startswith("<svg ") and f'viewBox="0 0 {n + 8} {n + 8}"' in svg

    with pytest.raises(ValueError, match="271"):
        qr_svg.encode_qr_matrix("x" * 272)


def test_mobile_ingest_long_slicer_dedup_ffmpeg_fallback_and_lan_session(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "mobile_ingest.sqlite3")

    # Tall scrolling screenshot: 400 x 2600 -> aspect 1.9 => 760px per slice, multiple slices covering bottom
    tall_png = _png_bytes(400, 2600, [(220, 40, 40), (40, 180, 70), (40, 70, 210), (230, 190, 30)])
    sliced = mobile_ingest.slice_long_screenshot(
        tall_png,
        "taobao_pdp_long.png",
        target_aspect_ratio=1.9,
        overlap_ratio=0.12,
        max_slices=6,
    )
    assert 3 <= sliced["slice_count"] <= 6
    assert sliced["slices"][0]["is_above_fold"] is True
    assert sliced["slices"][0]["y_start"] == 0
    assert sliced["slices"][-1]["y_end"] == 2600
    assert sliced["slices"][1]["y_start"] < sliced["slices"][0]["y_end"]
    assert storage.get_material_raw(sliced["slices"][0]["material_id"]) is not None

    # Short image stays 1 slice
    short_png = _png_bytes(400, 700, [(30, 120, 90)])
    short_sliced = mobile_ingest.slice_long_screenshot(short_png, "short.png")
    assert short_sliced["slice_count"] == 1

    # Keyframe dedup drops stationary duplicates and preserves distinct state changes
    f_red = _png_bytes(240, 420, [(230, 20, 20)])
    f_green = _png_bytes(240, 420, [(20, 220, 40)])
    f_blue = _png_bytes(240, 420, [(20, 40, 235)])
    deduped = mobile_ingest.dedup_keyframe_sequence(
        [
            (f_red, "f1.png", 0.0),
            (f_red, "f2_dup.png", 1.0),
            (f_green, "f3.png", 2.0),
            (f_green, "f4_dup.png", 3.0),
            (f_blue, "f5.png", 4.0),
        ],
        similarity_threshold=0.92,
        max_steps=8,
    )
    assert deduped["total_input_frames"] == 5
    assert deduped["kept_count"] == 3
    assert deduped["dropped_duplicate_count"] == 2
    assert [s["elapsed_seconds"] for s in deduped["steps"]] == [0.0, 2.0, 4.0]

    # Graceful error when system ffmpeg is missing
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    with pytest.raises(ValueError, match="ffmpeg"):
        mobile_ingest.extract_frames_from_video_bytes(b"fake-mp4-bytes", "demo.mp4")

    # LAN QR session API lifecycle (auth check 403/404/200 + long_screenshot & screenshots upload)
    with TestClient(api.app) as client:
        sess_resp = client.post(
            "/api/mobile-capture/sessions",
            json={"app_platform": "douyin", "journey_name": "抖音空调链路"},
        )
        assert sess_resp.status_code == 200
        sess = sess_resp.json()
        sid = sess["session_id"]
        tok = sess["token"]
        assert "<svg " in sess["qr_svg"]
        assert f"s={sid}&t={tok}" in sess["mobile_url"]

        assert client.get("/api/mobile-capture/sessions/nonexistent?token=abc").status_code == 404
        assert client.get(f"/api/mobile-capture/sessions/{sid}?token=wrongtoken").status_code == 403
        assert client.get(f"/api/mobile-capture/sessions/{sid}?token={tok}").status_code == 200

        up1 = client.post(
            f"/api/mobile-capture/sessions/{sid}/upload",
            data={"mode": "long_screenshot", "token": tok},
            files=[("files", ("long.png", tall_png, "image/png"))],
        )
        assert up1.status_code == 200
        assert len(up1.json()["items"]) == sliced["slice_count"]

        up2 = client.post(
            f"/api/mobile-capture/sessions/{sid}/upload",
            data={"mode": "screenshots", "token": tok, "replace": "true", "timestamps_json": "[0.0, 3.2]"},
            files=[
                ("files", ("s1.png", f_red, "image/png")),
                ("files", ("s2.png", f_blue, "image/png")),
            ],
        )
        assert up2.status_code == 200
        items2 = up2.json()["items"]
        assert len(items2) == 2
        assert [it["step_index"] for it in items2] == [1, 2]
        assert items2[1]["elapsed_seconds"] == pytest.approx(3.2)


def test_journey_funnel_anti_spoiler_abandon_gating_price_shock_and_compare(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "journey_engine.sqlite3")
    personas = _weighted_personas()  # weights [2, 1, 1, 1] -> sum=5
    mat_step1 = mobile_ingest.slice_long_screenshot(_png_bytes(300, 500, [(120, 40, 40)]), "s1.png")["slices"][0]["material_id"]

    captured_calls: list[tuple[str, int, str, int]] = []

    class FakeJourneyClient:
        def __init__(self) -> None:
            self.client = type("Noop", (), {"aclose": lambda self: asyncio.sleep(0)})()

        async def chat_json_raw(self, _sys: str, user_prompt: str, **kwargs):
            payload = json.loads(user_prompt)
            pid = payload["消费者"]["id"]
            step_idx = int(payload["当前正在经历的步骤"]["当前步序号"])
            img_count = len(kwargs.get("image_data_urls") or [])
            captured_calls.append((pid, step_idx, user_prompt, img_count))

            is_transparent = "透明直降" in payload["当前正在经历的步骤"]["本步页面说明与可见信息"] or "2999" in payload["当前正在经历的步骤"]["本步可见价格文字"]
            if is_transparent and step_idx == 1 and "透明对照" in user_prompt:
                return {
                    "step_action": "continue",
                    "direct_intent_score": 5,
                    "intent_score_0_100": 85,
                    "perceived_price_now": 2999,
                    "new_conditions_noticed": [],
                    "friction_tags": [],
                    "natural_response": "价格透明直接推进",
                }, "{}", False

            if step_idx == 1:
                resp = {
                    "step_action": "continue",
                    "direct_intent_score": 4,
                    "intent_score_0_100": 80,
                    "perceived_price_now": 1999,
                    "new_conditions_noticed": [],
                    "friction_tags": [],
                    "natural_response": "1999很心动点进去看看",
                }
            elif step_idx == 2:
                # jp_0 (weight=2) abandons at Step 2
                if pid == "jp_0":
                    resp = {
                        "step_action": "abandon",
                        "direct_intent_score": 1,
                        "intent_score_0_100": 15,
                        "perceived_price_now": 2499,
                        "new_conditions_noticed": ["限地区+旧机凭证"],
                        "friction_tags": ["hidden_condition", "over_budget"],
                        "natural_response": "国补条件太苛刻我直接退出",
                    }
                else:
                    resp = {
                        "step_action": "hesitate_continue",
                        "direct_intent_score": 3,
                        "intent_score_0_100": 62,
                        "perceived_price_now": 2499,
                        "new_conditions_noticed": ["限旧机"],
                        "friction_tags": ["hidden_condition"],
                        "natural_response": "有点麻烦但先选规格看看",
                    }
            elif step_idx == 3:
                resp = {
                    "step_action": "hesitate_continue",
                    "direct_intent_score": 3,
                    "intent_score_0_100": 55,
                    "perceived_price_now": 2799,
                    "new_conditions_noticed": [],
                    "friction_tags": ["sku_price_jump"],
                    "natural_response": "主流1.5匹一下跳到2799了",
                }
            else:
                # Step 4: jp_1 (w=1) abandons at checkout fee surprise; jp_2 & jp_3 (w=2) complete
                if pid == "jp_1":
                    resp = {
                        "step_action": "abandon",
                        "direct_intent_score": 1,
                        "intent_score_0_100": 18,
                        "perceived_price_now": 2999,
                        "new_conditions_noticed": ["默认勾选延保120+高空费"],
                        "friction_tags": ["extra_fee_surprise", "over_budget"],
                        "natural_response": "结算又冒出延保和高空费，不买了",
                    }
                else:
                    resp = {
                        "step_action": "continue",
                        "direct_intent_score": 4,
                        "intent_score_0_100": 78,
                        "perceived_price_now": 2999,
                        "new_conditions_noticed": ["高空费"],
                        "friction_tags": ["extra_fee_surprise"],
                        "natural_response": "取消延保后还能接受，提交结算",
                    }
            return resp, "{}", False

    trap_steps = [
        JourneyStep(step_index=1, stage_type="pdp_above_fold", user_action_taken="进首屏", material_id=mat_step1, visible_price_text="补贴后¥1999起", visible_summary="首屏宣传低价"),
        JourneyStep(step_index=2, stage_type="coupon_or_subsidy_modal", user_action_taken="点领国补", visible_price_text="限旧机减300", visible_summary="限制条件弹窗"),
        JourneyStep(step_index=3, stage_type="sku_picker", user_action_taken="选1.5匹主力SKU", visible_price_text="1.5匹 ¥2799", visible_summary="SKU跳价秘密SKU文字"),
        JourneyStep(step_index=4, stage_type="checkout_confirm", user_action_taken="去结算页", visible_price_text="实付¥2999含延保提示", visible_summary="结算延保与高空费"),
    ]
    # A ranked comparison requires a confirmed purchase object since v0.9.
    for step in trap_steps:
        step.sku_id = "same-model"
    req = JourneyFunnelRequest(
        app_platform="douyin",
        journey_name="高流失跳价链路",
        steps=trap_steps,
        ground_truth_ledger=GroundTruthLedger(
            true_list_price=3299.0,
            true_net_price=2999.0,
            mandatory_conditions=["机密回收凭证XYZ"],
        ),
        personas=personas,
        provider=_sample_provider(enable_vision=True),
    )

    res = asyncio.run(run_journey_funnel(req, client=FakeJourneyClient()))

    # Anti-spoiler & VLM attachment & abandon gating checks
    step1_prompts = [p for (_, idx, p, img_c) in captured_calls if idx == 1]
    assert len(step1_prompts) == 4
    for sp in step1_prompts:
        assert "SKU跳价秘密SKU文字" not in sp
        assert "2799" not in sp
        assert "机密回收凭证XYZ" not in sp
    assert all(img_c == 1 for (_, idx, _, img_c) in captured_calls if idx == 1)
    # jp_0 abandoned at Step 2 -> NEVER called for Step 3 or Step 4
    assert not any(pid == "jp_0" and idx >= 3 for (pid, idx, _, _) in captured_calls)

    assert res["effective_sample_size"] == pytest.approx(25.0 / 7.0, abs=0.02)
    assert res["terminal_completion_share"] == pytest.approx(0.4, abs=1e-4)  # jp_2 + jp_3 (2/5)
    assert res["overall_abandon_share"] == pytest.approx(0.6, abs=1e-4)
    assert res["top_dropoff_step"]["step_index"] == 2
    assert res["max_price_shock_step"]["step_index"] == 4
    assert res["max_price_shock_step"]["price_shock_vs_step1"] == pytest.approx(1000.0)
    assert res["ground_truth_price_gap"]["initial_optimism_gap"] == pytest.approx(1000.0)

    by_step = {s["step_index"]: s for s in res["steps"]}
    assert by_step[1]["entered_share"] == pytest.approx(1.0)
    assert by_step[2]["panel_dropoff_share"] == pytest.approx(0.4)
    assert by_step[3]["entered_share"] == pytest.approx(0.6)
    assert by_step[4]["abandoned_count"] == 1

    # Double-journey A/B compare test (same panel compares trap vs transparent)
    class CompareFakeClient:
        def __init__(self) -> None:
            self.client = type("Noop", (), {"aclose": lambda self: asyncio.sleep(0)})()

        async def chat_json_raw(self, _sys: str, user_prompt: str, **_kwargs):
            payload = json.loads(user_prompt)
            step = payload["当前正在经历的步骤"]
            if "透明对照" in step["本步页面说明与可见信息"]:
                return {
                    "step_action": "continue",
                    "direct_intent_score": 5,
                    "intent_score_0_100": 88,
                    "perceived_price_now": 2499,
                    "friction_tags": [],
                    "natural_response": "一路顺滑透明",
                }, "{}", False
            return {
                "step_action": "abandon" if step["当前步序号"] == 2 else "continue",
                "direct_intent_score": 1 if step["当前步序号"] == 2 else 3,
                "intent_score_0_100": 10 if step["当前步序号"] == 2 else 55,
                "perceived_price_now": 2999,
                "friction_tags": ["sku_price_jump"] if step["当前步序号"] == 2 else [],
                "natural_response": "第2步涨价退出",
            }, "{}", False

    cmp_req = JourneyCompareRequest(
        journey_a=JourneySpec(id="trap_a", name="跳价版", app_platform="douyin", steps=trap_steps[:2]),
        journey_b=JourneySpec(
            id="clean_b",
            name="透明对照版",
            app_platform="taobao",
            steps=[
                JourneyStep(step_index=1, stage_type="pdp_above_fold", user_action_taken="进首屏", visible_price_text="¥2499", visible_summary="透明对照首屏"),
                JourneyStep(step_index=2, stage_type="checkout_confirm", user_action_taken="直达结算", visible_price_text="实付¥2499", visible_summary="透明对照结算"),
            ],
        ),
        personas=personas,
        provider=_sample_provider(),
    )
    cmp_res = asyncio.run(run_journey_compare(cmp_req, client=CompareFakeClient()))
    assert cmp_res["comparison"]["leader_id"] == "clean_b"
    assert cmp_res["comparison"]["terminal_completion_diff_a_minus_b"] == pytest.approx(-1.0)
    assert len(storage.list_journey_evals()) >= 2


def test_host_judging_journey_funnel_step_rounds_with_local_image_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "host_journey.sqlite3")
    s1_id = mobile_ingest.slice_long_screenshot(_png_bytes(320, 480, [(200, 60, 60)]), "step1.png")["slices"][0]["material_id"]
    s2_id = mobile_ingest.slice_long_screenshot(_png_bytes(320, 480, [(40, 120, 210)]), "step2.png")["slices"][0]["material_id"]

    prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="journey_funnel",
                persona_count=4,
                host_model="host-vlm-agent",
                payload={
                    "app_platform": "taobao",
                    "journey_name": "淘宝三步链路宿主看图测试",
                    "ground_truth_ledger": {
                        "true_list_price": 3299,
                        "true_net_price": 2999,
                        "mandatory_conditions": ["机密后台门槛Token999"],
                    },
                    "steps": [
                        {"step_index": 1, "stage_type": "pdp_above_fold", "user_action_taken": "打开首屏", "material_id": s1_id, "visible_price_text": "¥1999起", "visible_summary": "首屏低价"},
                        {"step_index": 2, "stage_type": "sku_picker", "user_action_taken": "点选1.5匹", "material_id": s2_id, "visible_price_text": "¥2799", "visible_summary": "秘境隐藏手续费999"},
                        {"step_index": 3, "stage_type": "checkout_confirm", "user_action_taken": "提交订单", "visible_price_text": "实付¥2999", "visible_summary": "结算确认"},
                    ],
                },
            )
        )
    )
    assert prep["judging_mode"] == "host_agent_zero_api"
    assert prep["personas_source"] == "auto_generated_offline"
    assert prep["round_status"] == "awaiting_step_judgments"
    assert prep["current_step"] == 1
    assert prep["total_steps"] == 3
    assert prep["total_tasks"] == 4

    # Verify Step 1 has cached image_paths on disk and NEVER leaks Step 2/3 or ground_truth_ledger
    raw_s1 = json.dumps(prep["tasks"], ensure_ascii=False)
    assert "秘境隐藏手续费999" not in raw_s1
    assert "机密后台门槛Token999" not in raw_s1
    for t in prep["tasks"]:
        assert len(t["image_paths"]) == 1
        assert Path(t["image_paths"][0]).is_file()

    # Round 1 submission: T001 abandons, T002..T004 continue
    r1_judgments = [
        {
            "task_id": t["task_id"],
            "response": {
                "step_action": "abandon" if i == 0 else "continue",
                "direct_intent_score": 1 if i == 0 else 4,
                "intent_score_0_100": 20 if i == 0 else 80,
                "perceived_price_now": 1999,
                "new_conditions_noticed": [],
                "friction_tags": ["over_budget"] if i == 0 else [],
                "natural_response": "第1步就放弃" if i == 0 else "第1步不错点下去",
            },
        }
        for i, t in enumerate(prep["tasks"])
    ]
    r2_prep = asyncio.run(
        aggregate_host_judging(HostAggregateRequest(packet_id=prep["packet_id"], judgments=r1_judgments))
    )
    assert r2_prep["round_status"] == "next_step_required"
    assert r2_prep["completed_step"] == 1
    assert r2_prep["next_step"] == 2
    assert r2_prep["abandoned_this_step"] == 1
    assert r2_prep["remaining_active_personas"] == 3
    assert len(r2_prep["tasks"]) == 3
    for t in r2_prep["tasks"]:
        assert t["prompt"]["此前步骤心智记忆"]["首屏最初以为价格_元"] == 1999
        assert Path(t["image_paths"][0]).is_file()

    # Round 2 submission: all 3 remaining hesitant/continue
    r2_judgments = [
        {
            "task_id": t["task_id"],
            "response": {
                "step_action": "hesitate_continue",
                "direct_intent_score": 3,
                "intent_score_0_100": 60,
                "perceived_price_now": 2799,
                "friction_tags": ["sku_price_jump"],
                "natural_response": "SKU跳到2799有点贵",
            },
        }
        for t in r2_prep["tasks"]
    ]
    r3_prep = asyncio.run(
        aggregate_host_judging(HostAggregateRequest(packet_id=prep["packet_id"], judgments=r2_judgments))
    )
    assert r3_prep["round_status"] == "next_step_required"
    assert r3_prep["next_step"] == 3
    assert len(r3_prep["tasks"]) == 3

    # Round 3 completion
    r3_judgments = [
        {
            "task_id": t["task_id"],
            "response": {
                "step_action": "continue",
                "direct_intent_score": 4,
                "intent_score_0_100": 75,
                "perceived_price_now": 2999,
                "friction_tags": [],
                "natural_response": "确认下单",
            },
        }
        for t in r3_prep["tasks"]
    ]
    final_res = asyncio.run(
        aggregate_host_judging(HostAggregateRequest(packet_id=prep["packet_id"], judgments=r3_judgments, save=True))
    )
    assert final_res["round_status"] == "completed"
    assert final_res["judging_mode"] == "host_agent_zero_api"
    assert final_res["host_model"] == "host-vlm-agent"
    assert final_res["submitted_tasks"] == final_res["total_tasks"] == 10
    assert final_res["missing_task_ids"] == []
    assert final_res["terminal_completion_share"] == pytest.approx(0.75)
    assert "blinding_caveat" in final_res
    assert storage.get_journey_eval(final_res["id"]) is not None


def test_journey_api_and_mcp_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "journey_api_mcp.sqlite3")
    tall_png = _png_bytes(360, 2200, [(200, 50, 50), (50, 200, 80), (50, 70, 220)])
    img_path = tmp_path / "long_scroll.png"
    img_path.write_bytes(tall_png)

    # REST API tests
    with TestClient(api.app) as client:
        p_resp = client.get("/api/presets")
        assert p_resp.status_code == 200
        assert len(p_resp.json()["journey_presets"]) >= 2

        sl_resp = client.post(
            "/api/materials/slice-long",
            data={"max_slices": "5"},
            files={"file": ("long_scroll.png", tall_png, "image/png")},
        )
        assert sl_resp.status_code == 200
        assert sl_resp.json()["slice_count"] >= 3

        f1 = _png_bytes(200, 360, [(210, 40, 40)])
        f2 = _png_bytes(200, 360, [(40, 200, 90)])
        dd_resp = client.post(
            "/api/materials/dedup-sequence",
            data={"timestamps_json": "[0.0, 1.0, 2.5]"},
            files=[
                ("files", ("a.png", f1, "image/png")),
                ("files", ("a_dup.png", f1, "image/png")),
                ("files", ("b.png", f2, "image/png")),
            ],
        )
        assert dd_resp.status_code == 200
        assert dd_resp.json()["kept_count"] == 2

        bad_j = client.post(
            "/api/journey/evaluate",
            json={
                "app_platform": "taobao",
                "journey_name": "缺模型测试",
                "personas": [p.model_dump() for p in _weighted_personas()],
                "steps": [
                    {"step_index": 1, "visible_price_text": "1999"},
                    {"step_index": 2, "visible_price_text": "2999"},
                ],
            },
        )
        assert bad_j.status_code == 422

        class FakeApiClient:
            def __init__(self, _provider=None) -> None:
                self.client = type("Noop", (), {"aclose": lambda self: asyncio.sleep(0)})()

            async def chat_json_raw(self, _sys: str, _user: str, **_kwargs):
                return {
                    "step_action": "continue",
                    "direct_intent_score": 4,
                    "intent_score_0_100": 78,
                    "perceived_price_now": 2499,
                    "friction_tags": [],
                    "natural_response": "流畅通过",
                }, "{}", False

        monkeypatch.setattr(journey_funnel, "ModelClient", FakeApiClient)
        ok_j = client.post(
            "/api/journey/evaluate",
            json={
                "app_platform": "douyin",
                "journey_name": "API端到端链路",
                "personas": [p.model_dump() for p in _weighted_personas()[:3]],
                "provider": _sample_provider().model_dump(),
                "steps": [
                    {"step_index": 1, "visible_price_text": "2499"},
                    {"step_index": 2, "visible_price_text": "2499"},
                ],
            },
        )
        assert ok_j.status_code == 200
        jid = ok_j.json()["id"]
        assert client.get("/api/journey/history").json()["items"][0]["id"] == jid
        assert client.get(f"/api/journey/{jid}").status_code == 200
        assert client.get("/api/journey/unknown-id").status_code == 404

        cmp_api = client.post(
            "/api/journey/compare",
            json={
                "journey_a": {
                    "id": "dy_a",
                    "name": "抖音平台下单录屏",
                    "app_platform": "douyin",
                    "ground_truth_ledger": {"true_list_price": 3299, "true_net_price": 2999},
                    "steps": [
                        {"step_index": 1, "visible_price_text": "1999起"},
                        {"step_index": 2, "visible_price_text": "2999"},
                    ],
                },
                "journey_b": {
                    "id": "tb_b",
                    "name": "淘宝平台下单录屏",
                    "app_platform": "taobao",
                    "ground_truth_ledger": {"true_list_price": 3199, "true_net_price": 2799},
                    "steps": [
                        {"step_index": 1, "visible_price_text": "2799"},
                        {"step_index": 2, "visible_price_text": "2799"},
                    ],
                },
                "personas": [p.model_dump() for p in _weighted_personas()[:3]],
                "provider": _sample_provider().model_dump(),
            },
        )
        assert cmp_api.status_code == 200
        assert cmp_api.json()["journey_a"]["app_platform"] == "douyin"
        assert cmp_api.json()["journey_b"]["app_platform"] == "taobao"
        assert cmp_api.json()["journey_a"]["ground_truth_price_gap"]["true_net_price"] == 2999.0
        assert cmp_api.json()["journey_b"]["ground_truth_price_gap"]["true_net_price"] == 2799.0

    # MCP server journey tools
    init_res = asyncio.run(mcp_server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
    assert init_res["result"]["serverInfo"]["version"] == __version__ == "0.9.2"

    list_res = asyncio.run(mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
    tool_names = [t["name"] for t in list_res["result"]["tools"]]
    assert len(tool_names) == len(mcp_server.TOOLS) == 38
    assert {
        "trueintent_slice_long_screenshot",
        "trueintent_evaluate_app_journey",
        "trueintent_compare_app_journeys",
    }.issubset(set(tool_names))

    mcp_slice = asyncio.run(
        mcp_server.handle_message({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "trueintent_slice_long_screenshot",
                "arguments": {"file_path": str(img_path), "max_slices": 5},
            },
        })
    )
    assert mcp_slice["result"]["isError"] is False
    sliced_data = json.loads(mcp_slice["result"]["content"][0]["text"])
    assert sliced_data["slice_count"] >= 3

    mcp_j = asyncio.run(
        mcp_server.handle_message({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "trueintent_evaluate_app_journey",
                "arguments": {
                    "app_platform": "taobao",
                    "journey_name": "MCP链路测试",
                    "personas": [p.model_dump() for p in _weighted_personas()[:3]],
                    "provider": _sample_provider().model_dump(),
                    "steps": [
                        {"step_index": 1, "material_id": sliced_data["slices"][0]["material_id"], "visible_price_text": "1999"},
                        {"step_index": 2, "material_id": sliced_data["slices"][1]["material_id"], "visible_price_text": "2999"},
                    ],
                },
            },
        })
    )
    assert mcp_j["result"]["isError"] is False
    j_res = json.loads(mcp_j["result"]["content"][0]["text"])
    assert j_res["step_count"] == 2

    mcp_cmp = asyncio.run(
        mcp_server.handle_message({
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "trueintent_compare_app_journeys",
                "arguments": {
                    "personas": [p.model_dump() for p in _weighted_personas()[:3]],
                    "provider": _sample_provider().model_dump(),
                    "journey_a": {
                        "id": "dy_video",
                        "name": "抖音端录屏",
                        "app_platform": "douyin",
                        "steps": [
                            {"step_index": 1, "material_id": sliced_data["slices"][0]["material_id"], "visible_price_text": "1999"},
                            {"step_index": 2, "material_id": sliced_data["slices"][1]["material_id"], "visible_price_text": "2999"},
                        ],
                    },
                    "journey_b": {
                        "id": "tb_video",
                        "name": "淘宝端录屏",
                        "app_platform": "taobao",
                        "steps": [
                            {"step_index": 1, "material_id": sliced_data["slices"][0]["material_id"], "visible_price_text": "2799"},
                            {"step_index": 2, "material_id": sliced_data["slices"][1]["material_id"], "visible_price_text": "2799"},
                        ],
                    },
                },
            },
        })
    )
    assert mcp_cmp["result"]["isError"] is False
    cmp_data = json.loads(mcp_cmp["result"]["content"][0]["text"])
    assert cmp_data["mode"] == "journey_compare"
    assert cmp_data["journey_a"]["app_platform"] == "douyin"
    assert cmp_data["journey_b"]["app_platform"] == "taobao"


def test_chrome_sidebar_v08_parity_and_csp():
    ext_dir = Path(__file__).resolve().parents[2] / "extensions" / "chrome-sidebar"
    manifest = json.loads((ext_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    assert manifest["version"] == __version__

    html = (ext_dir / "sidepanel.html").read_text(encoding="utf-8")
    js_main = (ext_dir / "sidepanel.js").read_text(encoding="utf-8")
    js_v08 = (ext_dir / "sidepanel-v08.js").read_text(encoding="utf-8")

    # 1. All 6 scenario tabs & panels exist
    for tid in ("tabBtnAb", "tabBtnShelf", "tabBtnCompliance", "tabBtnPricing", "tabBtnJourney", "tabBtnHost"):
        assert f'id="{tid}"' in html
    for pid in ("tabPanelAb", "tabPanelShelf", "tabPanelCompliance", "tabPanelPricing", "tabPanelJourney", "tabPanelHost"):
        assert f'id="{pid}"' in html
    assert '<script src="sidepanel.js"></script>' in html
    assert '<script src="sidepanel-v08.js"></script>' in html

    # 2. Strict MV3 CSP: zero inline <script> bodies, zero inline on*= handlers, zero qr_svg innerHTML
    script_tags = re.findall(r"<script\b([^>]*)>(.*?)</script>", html, flags=re.IGNORECASE | re.DOTALL)
    assert {attrs.strip() for attrs, _ in script_tags} == {
        'src="sidepanel.js"', 'src="sidepanel-v08.js"', 'src="creator.js"', 'src="capture-v092.js"', 'src="xhs.js"'
    }
    xhs_dir = ext_dir / "xhs-ui"
    frame = (xhs_dir / "xhs-sidebar.html").read_text(encoding="utf-8")
    frame_tags = re.findall(r"<script\b([^>]*)>(.*?)</script>", frame, flags=re.IGNORECASE | re.DOTALL)
    assert len(frame_tags) == 1 and 'src="./notes.js"' in frame_tags[0][0]
    assert (xhs_dir / "notes.js").is_file() and (xhs_dir / "xhs-sidebar.css").is_file()
    assert not re.search(r"<[a-zA-Z][^>]*\son[a-z]+\s*=", frame, flags=re.IGNORECASE)
    script_tags.extend(frame_tags)
    js_creator = (ext_dir / "creator.js").read_text(encoding="utf-8")
    js_creator += "\n" + (ext_dir / "xhs.js").read_text(encoding="utf-8")
    js_main += "\n" + (ext_dir / "capture-v092.js").read_text(encoding="utf-8")
    for attrs, body in script_tags:
        assert 'src="' in attrs
        assert body.strip() == ""
    assert not re.search(r"<[a-zA-Z][^>]*\son[a-z]+\s*=", html, flags=re.IGNORECASE)
    for src in (js_main, js_v08, js_creator):
        assert "qr_svg" not in src or "innerHTML" not in src or "encodeURIComponent(data.qr_svg)" in src
        for line in src.splitlines():
            if "qr_svg" in line:
                assert "innerHTML" not in line

    # 3. Every static $("id") / el("id") in all JS files resolves in sidepanel.html
    html_ids = set(re.findall(r'\bid="([A-Za-z0-9_-]+)"', html))
    referenced_ids = set(re.findall(r'(?:^|[^A-Za-z0-9_])(?:\$|el)\(\s*["\']([A-Za-z0-9_-]+)["\']\s*\)', js_main + "\n" + js_v08 + "\n" + js_creator))
    referenced_ids.update({
        "journeyUseLedgerA", "journeyNetPriceA", "journeyListPriceA", "journeyConditionsA",
        "journeyUseLedgerB", "journeyNetPriceB", "journeyListPriceB", "journeyConditionsB",
    })
    missing_ids = sorted(referenced_ids - html_ids)
    assert not missing_ids, f"Missing HTML IDs referenced by sidebar JS: {missing_ids}"

    # 4. Every /api/... endpoint called by sidebar JS matches a registered FastAPI route
    def _norm_route(path: str) -> str:
        clean = path.split("?", 1)[0]
        clean = re.sub(r"\$\{[^}]+\}", "{param}", clean)
        clean = re.sub(r"\{[^}]+\}", "{param}", clean)
        return clean

    registered_routes = {_norm_route(path) for path in api.app.openapi()["paths"]}
    called_apis = set()
    for match in re.findall(r'\$\{(?:getServerUrl|serverUrl)\(\)\}(/api/[^"`\'\s?]+)', js_main + "\n" + js_v08 + "\n" + js_creator):
        called_apis.add(_norm_route(match))
    assert len(called_apis) >= 12
    unmatched = sorted(called_apis - registered_routes)
    assert not unmatched, f"Sidebar JS calls unknown API routes: {unmatched}"
