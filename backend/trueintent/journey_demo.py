"""Fixed observations for the bundled synthetic stimulus only."""

import json
from pathlib import Path

from . import storage
from .journey_funnel import (
    JourneyCompareRequest,
    run_journey_compare,
    run_journey_funnel,
)
from .mobile_ingest import dedup_keyframe_sequence
from .models import Provider

ROOT = Path(__file__).resolve().parents[2] / "examples" / "journey-v090"
LABEL = "合成素材 · 固定模拟响应 · 仅演示计算"


def fixture():
    return json.loads((ROOT / "golden.json").read_text(encoding="utf-8"))


def draft(variant):
    data = fixture()
    indices = [0 if variant == "A" else 3, 1, 2]
    frames = dedup_keyframe_sequence(
        [
            (
                (ROOT / f"screen{i}.png").read_bytes(),
                "screen.png",
                data["frames"][i]["time"] / 1000,
            )
            for i in indices
        ]
    )
    steps = []
    for pos, (i, m) in enumerate(zip(indices, frames["candidates"]), 1):
        f = data["frames"][i]
        steps.append(
            dict(
                step_index=pos,
                step_id=f"ac-{pos}",
                frame_id=m["frame_id"],
                material_id=m["material_id"],
                source_id="synthetic-ac",
                source_type="video",
                timestamp_ms=f["time"],
                width=540,
                height=960,
                visible_price_text=f["price"],
                visible_summary=f["text"],
                scenario=data["scenario"],
                reviewed=True,
                sku_id="AC-15",
                specification="1.5 匹",
                stage_type="other",
                user_action_taken="浏览当前页",
                regions=[
                    dict(
                        bbox_norm=[0.05, 0.62, 0.9, 0.09], text=f["price"], role="价格"
                    ),
                    dict(
                        bbox_norm=[0.05, 0.73, 0.9, 0.12], text=f["text"], role="条件"
                    ),
                ],
            )
        )
    return dict(
        report_schema_version=2,
        journey_name="空调下单 · " + variant,
        steps=steps,
        app_platform="other",
        cautious_prior=True,
        seed=42,
        ground_truth_ledger=None,
        personas=[
            dict(
                id=f"p{i:02}",
                segment="无旧机",
                need="购买一台空调",
                weight=1,
                budget=3300,
                attributes={"has_old_device": "无旧机", "region": "同一地区"},
            )
            for i in range(6)
        ],
    )


class Script:
    def __init__(self):
        self.data = fixture()
        self.variant = "A"

    async def chat_json_raw(self, system, user, **kwargs):
        payload = json.loads(user)
        i = int(payload["消费者"]["id"][1:])
        k = payload["当前正在经历的步骤"]["当前步序号"] - 1
        if not k:
            text = payload["当前正在经历的步骤"]["本步可见价格文字"]
            if text:
                self.variant = "B" if text == self.data["frames"][3]["price"] else "A"
            elif kwargs.get("image_data_urls"):
                import base64
                from .journey_funnel import image_bytes

                frame = base64.b64decode(kwargs["image_data_urls"][0].split(",", 1)[1])
                self.variant = "B" if frame == image_bytes(self.variant_b) else "A"
        return self.data["responses"][self.variant][k][i], {}, False


async def execute(req):
    data = fixture()
    compare = isinstance(req, JourneyCompareRequest)
    if [p.id for p in req.personas] != [f"p{i:02}" for i in range(6)]:
        raise ValueError("固定响应仅支持示例面板")
    for variant in [req.journey_a, req.journey_b] if compare else [req]:
        if len(variant.steps) != 3:
            raise ValueError("固定响应仅适用于示例三屏")
        for i, s in enumerate(variant.steps):
            if not any(
                (s.visible_summary, s.visible_price_text)
                == (data["frames"][j]["text"], data["frames"][j]["price"])
                for j in ([0, 3] if i == 0 else [i])
            ):
                raise ValueError("固定响应仅限示例原文，修改后请切换工作台面板进行实测")
    req.provider = Provider(
        base_url="http://localhost", chat_model="synthetic-fixed", enable_vision=True
    )
    fn = run_journey_compare if compare else run_journey_funnel
    script = Script()
    if req.report_schema_version == 3:
        script.variant_b = None
        for variant in [req.journey_a, req.journey_b] if compare else [req]:
            if variant.steps[0].visible_price_text == data["frames"][3]["price"]:
                script.variant_b = variant.steps[0].material_id
            for step in variant.steps:
                if step.quote_inputs:
                    raise ValueError("固定回答禁止混用真实核价")
                step.synthetic_reference_fen = 299900
    result = await fn(req, client=script, save=False)
    if compare:
        for item in (result["journey_a"], result["journey_b"]):
            item["demo"] = LABEL
            storage.save_journey_eval(item)
        result["journey_name"] = "空调下单 · A/B"
    result["demo"] = LABEL
    storage.save_journey_eval(result)
    return result
