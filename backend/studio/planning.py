"""Bind planning output to the approved script before the model response is accepted."""

import hashlib
import json
from collections import Counter
from copy import deepcopy
from typing import Literal

from pydantic import Field, ValidationError, create_model, model_validator

from .models import ArtPlan, ArtScene, ProductionPlan, ProductionScene


def plan_schema(base, scene_ids):
    expected = list(scene_ids)
    if not expected or len(expected) > 180 or len(set(expected)) != len(expected):
        raise ValueError("Kịch bản cần 1–180 cảnh có mã riêng biệt")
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

    schema = create_model(
        f"{base.__name__}ForScript",
        __base__=base,
        __validators__={"match_script": match_script},
        scenes=(list[scene], Field(min_length=len(expected), max_length=len(expected))),
    )
    schema._plan_base = base
    schema._scene_ids = expected
    return schema


class PlanCompletion:
    """Keep valid scenes durably; request only unresolved scene IDs on the next call."""

    def __init__(self, db, schema, context, role, episode_id, skill):
        self.db, self.schema, self.context = db, schema, context
        self.base, self.expected = schema._plan_base, schema._scene_ids
        self.scene_type = {ArtPlan: ArtScene, ProductionPlan: ProductionScene}[self.base]
        self.header_type = create_model(
            f"{self.base.__name__}Header",
            __config__=self.base.model_config,
            **{
                name: (field.annotation, deepcopy(field))
                for name, field in self.base.model_fields.items()
                if name != "scenes"
            },
        )
        identity = json.dumps(
            {
                "episode_id": episode_id,
                "role": role,
                "context": context,
                "schema": schema.model_json_schema(),
                "skill": skill,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        self.key = "plan-progress:" + hashlib.sha256(identity.encode()).hexdigest()
        self.scenes, self.header = {}, self.header_type().model_dump(mode="json")
        saved = db.capability(self.key)
        if saved:
            self.accept(saved, save=False)

    @property
    def missing(self):
        return [id for id in self.expected if id not in self.scenes]

    def snapshot(self):
        return {**self.header, "scenes": [self.scenes[id] for id in self.expected if id in self.scenes]}

    def accept(self, value, *, save=True):
        if not isinstance(value, dict) or not isinstance(value.get("scenes"), list):
            return
        try:
            header = self.header_type.model_validate(
                {k: v for k, v in value.items() if k != "scenes"}
            ).model_dump(mode="json")
        except ValidationError:
            return
        # Merge new candidates by exact ID/version. Conflicting definitions are never silently replaced.
        merged = deepcopy(self.header)
        for field, candidates in header.items():
            by_ref = {(v["id"], v["version"]): v for v in merged[field]}
            for candidate in candidates:
                ref = candidate["id"], candidate["version"]
                if ref in by_ref and by_ref[ref] != candidate:
                    return
                by_ref[ref] = candidate
            merged[field] = list(by_ref.values())
        counts = Counter(
            v.get("id") for v in value["scenes"] if isinstance(v, dict) and isinstance(v.get("id"), str)
        )
        accepted = {}
        for raw in value["scenes"]:
            if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
                continue
            id = raw["id"]
            if id not in self.expected or id in self.scenes or counts[id] != 1:
                continue
            try:
                accepted[id] = self.scene_type.model_validate(raw).model_dump(mode="json")
            except ValidationError:
                continue
        self.header = merged
        self.scenes.update(accepted)
        if save:
            self.db.capability(self.key, self.snapshot())

    def result(self):
        return self.schema.model_validate(self.snapshot())

    def request(self):
        missing = self.missing
        context = deepcopy(self.context)
        context["expected_scene_ids"] = missing
        for key in ("script", "art"):
            if isinstance(context.get(key), dict) and isinstance(context[key].get("scenes"), list):
                context[key]["scenes"] = [s for s in context[key]["scenes"] if s["id"] in missing]
        if "audio_durations" in context:
            context["audio_durations"] = {
                id: v for id, v in context["audio_durations"].items() if id in missing
            }
        if self.scenes:
            context["completed_plan"] = self.snapshot()
        context["completion_instruction"] = (
            "Generate complete scene objects ONLY for expected_scene_ids. Previously accepted scenes in completed_plan are locked context; do not return, replace or renumber them. Keep the approved story cast, voices and asset references consistent."
        )
        return plan_schema(self.base, missing), context
