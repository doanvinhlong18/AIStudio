"""Constrained recovery for a failed video review; no approval or library changes."""

from typing import Literal

from pydantic import Field, create_model, model_validator

from .models import QARepairPlan, Script, ScriptScene, Status


def repair_schema(scene_ids):
    valid_ids = set(scene_ids)

    @model_validator(mode="after")
    def known_scenes(self):
        if not set(self.scene_ids).issubset(valid_ids):
            raise ValueError(f"Chỉ được sửa các cảnh của tập: {sorted(valid_ids)}")
        return self

    return create_model(
        "EpisodeQARepair",
        __base__=QARepairPlan,
        __validators__={"known_scenes": known_scenes},
        scene_ids=(list[Literal[tuple(scene_ids)]], Field(min_length=1, max_length=len(scene_ids))),
    )


def prepare_retry(episode):
    if episode.checkpoint == "auto_assets_blocked" or (
        episode.checkpoint == "qa_repair_blocked"
        and episode.auto_repair
        and episode.qa_repair
        and episode.qa_repair.action == "needs_assets"
    ):
        episode.revision += 1
        episode.checkpoint = "auto_assets_pending"
        episode.error = None
        return True
    if episode.checkpoint == "video_ready" and episode.qa and not episode.qa.passed:
        episode.qa_feedback = episode.qa.model_copy(deep=True)
    elif episode.checkpoint != "qa_repair_blocked" or not episode.qa_feedback:
        return False
    episode.revision += 1
    episode.qa, episode.qa_repair = None, None
    episode.video_approved = False
    episode.checkpoint = "qa_repair_pending"
    return True


def apply_repair(episode, plan):
    episode.qa_repair = plan
    episode.video_approved = False
    if plan.action == "script" and episode.screenplay_approved:
        episode.status, episode.checkpoint = Status.ATTENTION, "qa_repair_blocked"
        episode.error = "Kịch bản đã được chốt ở bàn Biên kịch. Cần người dùng sửa và duyệt lời mới trước khi tiếp tục."
        return
    if plan.action in {"needs_assets", "manual"}:
        if plan.action == "needs_assets" and episode.auto_repair:
            episode.status, episode.checkpoint, episode.error = Status.RUNNING, "auto_assets_pending", None
            return
        episode.status, episode.checkpoint = Status.ATTENTION, "qa_repair_blocked"
        episode.error = plan.instructions
        return
    episode.qa, episode.timeline, episode.error = None, None, None
    episode.artifacts = {}
    episode.dirty_scenes = list(dict.fromkeys(episode.dirty_scenes + plan.scene_ids))
    for scene_id in plan.scene_ids:
        episode.scene_previews.pop(scene_id, None)
    if plan.action == "script":
        changes = {
            v.scene_id: v.model_dump(exclude_none=True, exclude={"scene_id"}) for v in plan.script_edits
        }
        script = episode.script.model_dump()
        script["scenes"] = [
            ScriptScene.model_validate({**s, **changes.get(s["id"], {})}).model_dump()
            for s in script["scenes"]
        ]
        episode.script = Script.model_validate(script)
        episode.script_approved = episode.assets_approved = False
        episode.checkpoint = "draft"
    elif plan.action == "storyboard":
        episode.assets_approved = False
        episode.checkpoint = "script_ready"
    elif plan.action == "production":
        episode.checkpoint = "art_ready"
    else:
        episode.checkpoint = "production_ready"
    episode.status = Status.RUNNING
