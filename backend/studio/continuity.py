"""Bind repeated script settings to one immutable background, snapshot and layer stack."""

from pydantic import Field, create_model, model_validator

from .models import ScriptScene


def located_script_schema(base):
    scene = create_model(
        "LocatedScriptScene",
        __base__=ScriptScene,
        location_id=(str, Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")),
    )
    return create_model(
        "Located" + base.__name__,
        __base__=base,
        scenes=(list[scene], Field(min_length=1, max_length=180)),
    )


def location_groups(script):
    groups = {}
    for scene in script.scenes:
        if scene.location_id:
            groups.setdefault(scene.location_id, []).append(scene.id)
    return groups


def setting(scene):
    return {
        "background": scene.background.model_dump(),
        "environment": scene.environment.model_dump() if scene.environment else None,
        "layers": [layer.model_dump() for layer in scene.layers],
    }


def location_context(script, art=None, locked_ids=()):
    by_id = {s.id: s for s in art.scenes} if art else {}
    locked = set(locked_ids)
    return [
        {
            "location_id": location,
            "scene_ids": ids,
            "locked_setting": next((setting(by_id[id]) for id in ids if id in locked and id in by_id), None),
        }
        for location, ids in location_groups(script).items()
    ]


def bind_locations(script, art, *, mutable_ids=None, preferred_id=None):
    """Only generated/edited drafts change. Unaffected scenes anchor partial repairs."""
    by_id = {s.id: s for s in art.scenes}
    mutable = set(by_id) if mutable_ids is None else set(mutable_ids)
    changes = []
    for location, ids in location_groups(script).items():
        scenes = [by_id[id] for id in ids if id in by_id]
        if not scenes:
            continue
        locked = [s for s in scenes if s.id not in mutable]
        anchor = next((s for s in scenes if s.id == preferred_id), None)
        anchor = anchor or (locked[0] if locked else scenes[0])
        if any(setting(s) != setting(anchor) for s in locked):
            raise ValueError(f"Bối cảnh {location} có các cảnh đã khóa không đồng nhất; cần sửa cùng nhóm")
        for scene in scenes:
            if scene.id in mutable and setting(scene) != setting(anchor):
                scene.background = anchor.background.model_copy(deep=True)
                scene.environment = anchor.environment.model_copy(deep=True) if anchor.environment else None
                scene.layers = [layer.model_copy(deep=True) for layer in anchor.layers]
                changes.append(scene.id)
    return changes


def location_issues(script, art):
    by_id = {s.id: s for s in art.scenes}
    issues = []
    for location, ids in location_groups(script).items():
        scenes = [by_id[id] for id in ids if id in by_id]
        if scenes and any(setting(s) != setting(scenes[0]) for s in scenes[1:]):
            issues.append(
                f"Các cảnh {', '.join(ids)} cùng bối cảnh {location} phải dùng cùng nền, phiên bản và lớp cảnh"
            )
    return issues


def location_asset_schema(script, base):
    locations = {s.id: s.location_id for s in script.scenes if s.location_id}

    @model_validator(mode="after")
    def one_background_per_location(self):
        assigned = {}
        for task in self.environments:
            if not task.render_background:
                continue
            for id in task.scene_ids:
                location = locations.get(id)
                if location and location in assigned and assigned[location] != task.key:
                    raise ValueError(f"Bối cảnh {location} cần một background task chung cho các cảnh")
                if location:
                    assigned[location] = task.key
        return self

    return create_model(
        "LocationAssetPlan",
        __base__=base,
        __validators__={"one_background_per_location": one_background_per_location},
    )
