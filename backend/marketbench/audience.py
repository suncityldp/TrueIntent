"""Reweight a supplied consumer panel to explicit categorical population margins."""

import numpy as np
from pydantic import BaseModel, Field, model_validator

from .models import AudienceCalibration, Persona


class CalibrationRequest(BaseModel):
    personas: list[Persona] = Field(min_length=1, max_length=100)
    margins: dict[str, dict[str, float]] = Field(min_length=1)
    source: str = Field(min_length=1)
    population_scope: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_margins(self):
        if len({persona.id for persona in self.personas}) != len(self.personas):
            raise ValueError("消费者 ID 必须唯一")
        if not np.isfinite([persona.weight for persona in self.personas]).all():
            raise ValueError("消费者初始权重必须是有限数")
        for field, target in self.margins.items():
            if not field or not target:
                raise ValueError("边际字段及目标类别不能为空")
            observed = {persona.segment if field == "segment" else persona.attributes.get(field) for persona in self.personas}
            if None in observed or "" in observed or observed != set(target):
                raise ValueError(f"{field} 的目标类别须与面板类别完全一致，且每位消费者都有该属性")
            values = np.array(list(target.values()), dtype=float)
            if not np.isfinite(values).all() or (values <= 0).any() or not np.isclose(values.sum(), 1, atol=1e-8, rtol=0):
                raise ValueError(f"{field} 的目标比例必须为正且合计为 1")
        return self


def calibrate(request: CalibrationRequest) -> dict:
    weights = np.array([persona.weight for persona in request.personas], dtype=float)
    weights /= weights.sum()
    groups = {}
    for field, target in request.margins.items():
        values = np.array([persona.segment if field == "segment" else persona.attributes[field] for persona in request.personas])
        groups[field] = [(category, float(share), values == category) for category, share in target.items()]
    for iteration in range(1, 1001):
        for categories in groups.values():
            for _, target, mask in categories:
                current = weights[mask].sum()
                if current == 0:
                    raise ValueError("目标边际与当前面板的属性组合不相容")
                weights[mask] *= target / current
        achieved = {field: {category: float(weights[mask].sum()) for category, _, mask in categories} for field, categories in groups.items()}
        max_error = max(abs(achieved[field][category] - target) for field, categories in groups.items() for category, target, _ in categories)
        if max_error <= 1e-7:
            break
    else:
        raise ValueError("目标边际与当前面板的属性组合不相容，1000 次迭代后仍无法匹配")
    metadata = AudienceCalibration(
        source=request.source,
        population_scope=request.population_scope,
        margins=request.margins,
        algorithm_version="ipf-v1",
        iterations=iteration,
        max_abs_margin_error=max_error,
        effective_sample_size=float(1 / np.square(weights).sum()),
    )
    personas = [persona.model_copy(update={"weight": float(weight), "provenance": f"边际校准：{request.source}（用户提供，未核验）"}) for persona, weight in zip(request.personas, weights)]
    return {"personas": [persona.model_dump() for persona in personas], "metadata": metadata.model_dump(), "achieved_margins": achieved}
