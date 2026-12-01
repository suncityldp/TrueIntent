"""Reproducible weighted sampling from an explicitly supplied consumer panel."""

import hashlib
import json
import random

from pydantic import BaseModel, Field, model_validator

from .models import AudienceCalibration, AudienceSampling, Persona


class SamplingRequest(BaseModel):
    personas: list[Persona] = Field(min_length=1, max_length=100)
    count: int = Field(ge=1, le=100)
    seed: int
    audience_calibration: AudienceCalibration | None = None

    @model_validator(mode="after")
    def unique_ids(self):
        if len({persona.id for persona in self.personas}) != len(self.personas):
            raise ValueError("抽样来源消费者 ID 必须唯一")
        return self


def panel_sha256(personas: list[Persona]) -> str:
    serialized = json.dumps([persona.model_dump() for persona in personas], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def draw_panel(source: list[Persona], count: int, seed: int) -> tuple[list[Persona], list[int]]:
    maximum = max(persona.weight for persona in source)
    indices = random.Random(seed).choices(range(len(source)), weights=[persona.weight / maximum for persona in source], k=count)
    selected = [source[index].model_copy(update={"id": f"draw-{position + 1}", "weight": 1 / count,
                                                 "provenance": f"抽样自 {source[index].id}；{source[index].provenance}"})
                for position, index in enumerate(indices)]
    return selected, indices


def sample(request: SamplingRequest) -> dict:
    selected, indices = draw_panel(request.personas, request.count, request.seed)
    metadata = AudienceSampling(
        algorithm_version="weighted-bootstrap-v1", seed=request.seed, source_personas=request.personas,
        source_calibration=request.audience_calibration, source_panel_sha256=panel_sha256(request.personas),
        selected_indices=indices,
    )
    return {"personas": [persona.model_dump() for persona in selected], "metadata": metadata.model_dump()}
