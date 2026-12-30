"""Bind planning output to the approved script before the model response is accepted."""

from typing import Literal

from pydantic import Field, create_model, model_validator

from .models import ArtPlan, ArtScene, ProductionPlan, ProductionScene


def plan_schema(base, scene_ids):
    expected = list(scene_ids)
    if not expected or len(expected) > 20 or len(set(expected)) != len(expected):
        raise ValueError("Kịch bản cần 1–20 cảnh có mã riêng biệt")
    scene_base = {ArtPlan: ArtScene, ProductionPlan: ProductionScene}[base]
    scene = create_model(
        f"{base.__name__}ScriptScene", __base__=scene_base, id=(Literal[tuple(expected)], ...)
    )

    @model_validator(mode="after")
    def match_script(self):
        by_id = {s.id: s for s in self.scenes}
        if len(by_id) != len(expected) or set(by_id) != set(expected):
            raise ValueError(f"Return each script scene exactly once. Required scene IDs: {expected}")
        # Reordering by exact IDs preserves each scene's content; never rename by position.
        self.scenes = [by_id[id] for id in expected]
        return self

    return create_model(
        f"{base.__name__}ForScript",
        __base__=base,
        __validators__={"match_script": match_script},
        scenes=(list[scene], Field(min_length=len(expected), max_length=len(expected))),
    )
