"""Prepare reviewed closed/open mouth drawings through the existing artwork queue."""

import asyncio

from .artwork import Artwork
from .assets import digest
from .db import Conflict
from .models import ArtworkRequest, AssetPart, PartRef, SpriteBinding, Status, PoseVisualQA
from .assets import validate_image
from .staging import requested_view, matches_view
from .speech import dialogue_turns, has_narration


class PoseRejected(ValueError):
    pass


class PerformancePreparation:
    def __init__(self, cfg, db, runtime, artwork=None):
        self.cfg, self.db, self.runtime = cfg, db, runtime
        self.artwork = artwork or Artwork(cfg, db, runtime)

    async def prepare_poses(self, ep):
        """Make an exact identity-bound still drawing for every missing requested pose."""
        for scene in ep.art.scenes:
            for actor in scene.actors:
                self.check(ep)
                char = self.db.require_active("characters", actor.character.id, actor.character.version)
                if char.get("render_mode") != "sprite":
                    continue
                if ep.prepared_cast and actor.character not in [r.character for r in ep.prepared_cast]:
                    raise ValueError("Không tạo tư thế cho nhân vật ngoài dàn vai đã duyệt")
                base = AssetPart.model_validate(
                    self.db.require_active("parts", char["base_sprite"]["id"], char["base_sprite"]["version"])
                )
                view = requested_view(actor, scene, ep.cast_mode == "story")
                facing = (
                    "front"
                    if view == "front"
                    else "back"
                    if view == "back"
                    else "right"
                    if view != "unspecified"
                    else "unspecified"
                )
                if not base.sprite.mirror_safe and view in {"profile", "three_quarter"}:
                    partner = next((a for a in scene.actors if a.character.id == actor.look_at), None)
                    facing = (
                        actor.facing
                        if actor.facing != "auto"
                        else "left"
                        if partner and partner.x < actor.x
                        else "right"
                    )

                def suitable(binding):
                    return matches_view(binding, view) and (
                        binding.mirror_safe or facing == "unspecified" or binding.facing == facing
                    )

                if actor.sprite:
                    chosen = AssetPart.model_validate(
                        self.db.require_active("parts", actor.sprite.id, actor.sprite.version)
                    )
                    if not chosen.sprite or chosen.sprite.character != actor.character:
                        raise ValueError("Tư thế đang tham chiếu sai nhân vật")
                    if (
                        chosen.sprite.expression == actor.expression
                        and chosen.sprite.motion == actor.motion
                        and suitable(chosen.sprite)
                        and not self.db.capability(f"pose-rejected:{chosen.id}:{chosen.version}")
                    ):
                        await self.inspect_pose(ep, chosen, base)
                        continue
                candidates = [
                    p
                    for p in self.db.active_library("parts", all_versions=True)
                    if p.get("sprite")
                    and p["sprite"]["character"] == actor.character.model_dump()
                    and p["sprite"]["expression"] == actor.expression
                    and p["sprite"]["motion"] == actor.motion
                    and p["sprite"].get("mouth", "unspecified") in {"unspecified", "closed"}
                    and suitable(SpriteBinding.model_validate(p["sprite"]))
                    and not self.db.capability(f"pose-rejected:{p['id']}:{p['version']}")
                ]
                if candidates:
                    chosen = sorted(candidates, key=lambda p: (p["approved"], p["version"]), reverse=True)[0]
                    await self.inspect_pose(ep, AssetPart.model_validate(chosen), base)
                    actor.sprite = PartRef(id=chosen["id"], version=chosen["version"])
                    actor.rest_sprite = actor.talking_sprite = None
                    continue
                token = digest(
                    {
                        "source": base.image.sha256,
                        "character": actor.character.model_dump(),
                        "expression": actor.expression,
                        "motion": actor.motion,
                        "view": view,
                        "facing": facing,
                        "style": ep.style_snapshot,
                        "model": self.cfg.image_model,
                        "engine": self.cfg.image_engine,
                    }
                )[:32]
                correction = ""
                for attempt in range(3):
                    attempt_token = token if attempt == 0 else digest([token, attempt, correction])[:32]
                    request = ArtworkRequest(
                        request_key="pose-" + attempt_token,
                        asset_id="pose-" + attempt_token,
                        name=f"{char['name'][:90]} · {actor.expression} · {actor.motion}",
                        kind="sprite",
                        reference=char["base_sprite"],
                        sprite=SpriteBinding(
                            character=actor.character,
                            expression=actor.expression,
                            motion=actor.motion,
                            mouth="closed",
                            view=view,
                            facing=facing,
                            mirror_safe=base.sprite.mirror_safe,
                        ),
                        visual_style=ep.visual_style,
                        tags=["story-pose"],
                        prompt=f"Draw this exact character with expression {actor.expression}, pose {actor.motion}, camera view {view}, face and chest toward SCREEN {facing.upper()} (the viewer's {facing}). For three_quarter view show both eyes and a clearly angled face/chest, approximately 35 degrees, not a straight-on portrait. Preserve apparent age, face, hairstyle, clothing, marks, colors, body proportions and held objects. One full-body character, resting closed mouth. Change only the requested pose/expression/view, never create a new identity. Corrections: {correction}",
                    )
                    job_id = digest({"request_key": request.request_key})[:24]
                    try:
                        job = self.artwork.get(job_id)
                    except KeyError:
                        job = self.artwork.enqueue(request, style_override=ep.style_snapshot)
                    while job.state != "completed":
                        self.check(ep)
                        if job.state == "failed":
                            raise ValueError(
                                f"Chưa tạo được tư thế {request.name}: {job.error}. Hình gốc được giữ nguyên."
                            )
                        await asyncio.sleep(1)
                        job = self.artwork.get(job_id)
                    try:
                        await self.inspect_pose(
                            ep,
                            AssetPart.model_validate(self.db.get("parts", job.result.id, job.result.version)),
                            base,
                        )
                        break
                    except PoseRejected as exc:
                        correction = str(exc)
                        if attempt == 2:
                            raise
                actor.sprite = job.result
                actor.rest_sprite = actor.talking_sprite = None
        return ep

    def check(self, ep):
        current = self.db.episode(ep.id)
        if current.revision != ep.revision or current.status != Status.RUNNING:
            raise Conflict("Tập phim đã đổi hoặc tạm dừng")

    async def inspect_pose(self, ep, part, base):
        if not self.runtime or part.sprite.view == "unspecified" or part.approved:
            return
        if not self.db.capability("vision"):
            raise ValueError("Cần kiểm tra đường đọc ảnh trước khi xác minh góc nhân vật mới")
        validate_image(self.db, part)
        key = "pose-qa:" + digest(
            {"image": part.image.sha256, "base": base.image.sha256, "binding": part.sprite.model_dump()}
        )
        proof = self.db.capability(key)
        if not proof:
            report = await self.runtime.run(
                "quality",
                {
                    "reference": base.sprite.model_dump(),
                    "requested": part.sprite.model_dump(),
                    "instruction": "Image 1 is the fixed identity reference, image 2 the requested pose. Verify image 2's actual camera view and SCREEN facing, same identity, clothing, face, proportions and intact silhouette.",
                },
                PoseVisualQA,
                ep.id,
                images=[self.cfg.data_dir / base.image.path, self.cfg.data_dir / part.image.path],
                skill_name="pose-qa",
            )
            self.check(ep)
            proof = PoseVisualQA.model_validate(report.model_dump()).model_dump(mode="json")
            self.db.capability(key, proof)
        if (
            not proof["passed"]
            or proof["issues"]
            or proof["view"] != part.sprite.view
            or proof["facing"] != part.sprite.facing
        ):
            self.db.capability(f"pose-rejected:{part.id}:{part.version}", {"issues": proof["issues"]})
            raise PoseRejected(
                "Góc nhân vật chưa đạt: "
                + "; ".join(proof["issues"] or ["Ảnh chưa đúng góc hoặc hướng quay yêu cầu"])
            )

    async def build(self, ep):
        current = self.db.episode(ep.id)
        if current.revision != ep.revision or current.status != Status.RUNNING:
            raise Conflict("Tập phim đã đổi hoặc tạm dừng")
        if ep.cast_mode == "story" or any(a.view != "auto" for s in ep.art.scenes for a in s.actors):
            await self.prepare_poses(ep)
        plans = []
        for scene in ep.art.scenes:
            script = next(s for s in ep.script.scenes if s.id == scene.id)
            speakers = {t.speaker_id for t in dialogue_turns(script)}
            for actor in scene.actors:
                if actor.character.id not in speakers and not (ep.speech_mode != "mixed" and has_narration(script) and actor.narrates):
                    continue
                if not actor.sprite:
                    raise ValueError("Chế độ diễn xuất cần ảnh PNG chuẩn cho nhân vật nói")
                base = AssetPart.model_validate(
                    self.db.require_active("parts", actor.sprite.id, actor.sprite.version)
                )
                if base.sprite.view == "back":
                    actor.rest_sprite, actor.talking_sprite = None, None
                    continue
                for mouth, field in (("closed", "rest_sprite"), ("open", "talking_sprite")):
                    existing = getattr(actor, field)
                    if existing:
                        part = AssetPart.model_validate(
                            self.db.require_active("parts", existing.id, existing.version)
                        )
                        b = part.sprite
                        if (
                            b
                            and b.character == base.sprite.character
                            and b.expression == base.sprite.expression
                            and b.motion == base.sprite.motion
                            and b.view == base.sprite.view
                            and b.facing == base.sprite.facing
                            and b.mouth == mouth
                        ):
                            plans.append((actor, field, None, existing))
                            continue
                    if base.sprite.mouth == mouth:
                        plans.append((actor, field, None, actor.sprite))
                        continue
                    key = digest(
                        {
                            "source": actor.sprite.model_dump(),
                            "image": base.image.sha256,
                            "binding": base.sprite.model_dump(),
                            "mouth": mouth,
                            "style": ep.style_snapshot or ep.visual_style,
                            "model": self.cfg.image_model,
                            "engine": self.cfg.image_engine,
                        }
                    )[:32]
                    request = ArtworkRequest(
                        request_key="performance-" + key,
                        asset_id="performance-" + key,
                        name=f"{base.name[:100]} · {'miệng đóng' if mouth == 'closed' else 'miệng nói'}",
                        kind="sprite",
                        reference=actor.sprite,
                        sprite=SpriteBinding(**{**base.sprite.model_dump(), "mouth": mouth}),
                        visual_style=ep.visual_style,
                        prompt=(
                            f"Create a {mouth}-mouth alternate of this exact approved character pose. "
                            "Keep the body, head position, hands, expression, hairstyle, clothes, ink style, camera and "
                            "scale identical. Only the mouth changes for limited 2D speech animation. Full body, one figure."
                        ),
                        tags=[
                            "performance",
                            "mouth-" + mouth,
                            "source-" + digest(actor.sprite.model_dump())[:20],
                        ],
                    )
                    id = digest({"request_key": request.request_key})[:24]
                    try:
                        job = self.artwork.get(id)
                    except KeyError:
                        job = self.artwork.enqueue(request, style_override=ep.style_snapshot or None)
                    if job.state == "failed" and ep.performance_retry:
                        receipt = f"performance-retry:{ep.id}:{ep.revision}:{job.id}"
                        if not self.db.capability(receipt):
                            self.db.capability(receipt, {"requested": True})
                            self.artwork.retry(job.id)
                    plans.append((actor, field, job.id, None))
        while True:
            current = self.db.episode(ep.id)
            if current.revision != ep.revision or current.status != Status.RUNNING:
                raise Conflict("Tập phim đã đổi hoặc tạm dừng; giữ lại các ảnh diễn xuất đã tạo")
            jobs = {id: self.artwork.get(id) for _, _, id, _ in plans if id}
            failed = [job for job in jobs.values() if job.state == "failed"]
            if failed:
                raise ValueError(
                    "Chưa tạo xong bộ diễn xuất. Các ảnh đã có được giữ lại. "
                    + "; ".join(f"{job.request.name}: {job.error}" for job in failed)
                )
            if all(job.state == "completed" and job.result for job in jobs.values()):
                break
            await asyncio.sleep(1)
        for actor, field, id, ref in plans:
            setattr(actor, field, jobs[id].result if id else ref)
        if self.runtime:
            from .mouth_composite import stabilize_mouth

            for scene in ep.art.scenes:
                for actor in scene.actors:
                    if actor.rest_sprite and actor.talking_sprite:
                        actor.talking_sprite = await stabilize_mouth(
                            self.cfg,
                            self.db,
                            self.runtime,
                            ep,
                            actor.rest_sprite,
                            actor.talking_sprite,
                            lambda: self.check(ep),
                        )
        ep.performance_retry = False
        return ep
