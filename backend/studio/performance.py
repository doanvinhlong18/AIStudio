"""Prepare reviewed closed/open mouth drawings through the existing artwork queue."""

import asyncio

from .artwork import Artwork
from .assets import digest
from .db import Conflict
from .models import ArtworkRequest, AssetPart, SpriteBinding, Status


class PerformancePreparation:
    def __init__(self, cfg, db, runtime, artwork=None):
        self.cfg, self.db = cfg, db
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
                if actor.sprite:
                    chosen = AssetPart.model_validate(
                        self.db.require_active("parts", actor.sprite.id, actor.sprite.version)
                    )
                    if not chosen.sprite or chosen.sprite.character != actor.character:
                        raise ValueError("Tư thế đang tham chiếu sai nhân vật")
                    if chosen.sprite.expression == actor.expression and chosen.sprite.motion == actor.motion:
                        continue
                candidates = [
                    p
                    for p in self.db.active_library("parts", all_versions=True)
                    if p.get("sprite")
                    and p["sprite"]["character"] == actor.character.model_dump()
                    and p["sprite"]["expression"] == actor.expression
                    and p["sprite"]["motion"] == actor.motion
                    and p["sprite"].get("mouth", "unspecified") in {"unspecified", "closed"}
                ]
                if candidates:
                    chosen = sorted(candidates, key=lambda p: (p["approved"], p["version"]), reverse=True)[0]
                    actor.sprite = {"id": chosen["id"], "version": chosen["version"]}
                    from .models import PartRef

                    actor.sprite = PartRef.model_validate(actor.sprite)
                    continue
                token = digest(
                    {
                        "source": base.image.sha256,
                        "character": actor.character.model_dump(),
                        "expression": actor.expression,
                        "motion": actor.motion,
                        "style": ep.style_snapshot,
                        "model": self.cfg.image_model,
                        "engine": self.cfg.image_engine,
                    }
                )[:32]
                request = ArtworkRequest(
                    request_key="pose-" + token,
                    asset_id="pose-" + token,
                    name=f"{char['name'][:90]} · {actor.expression} · {actor.motion}",
                    kind="sprite",
                    reference=char["base_sprite"],
                    sprite=SpriteBinding(
                        character=actor.character, expression=actor.expression, motion=actor.motion
                    ),
                    visual_style=ep.visual_style,
                    tags=["story-pose"],
                    prompt=f"Draw this exact approved character with expression {actor.expression} and pose {actor.motion}. Preserve apparent age, face, hair, clothing, colors and body proportions. One full-body character, resting closed mouth. Only change the requested expression and pose.",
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
                actor.sprite = job.result
        return ep

    def check(self, ep):
        current = self.db.episode(ep.id)
        if current.revision != ep.revision or current.status != Status.RUNNING:
            raise Conflict("Tập phim đã đổi hoặc tạm dừng")

    async def build(self, ep):
        current = self.db.episode(ep.id)
        if current.revision != ep.revision or current.status != Status.RUNNING:
            raise Conflict("Tập phim đã đổi hoặc tạm dừng")
        plans = []
        for scene in ep.art.scenes:
            script = next(s for s in ep.script.scenes if s.id == scene.id)
            speakers = {t.speaker_id for t in script.dialogue}
            for actor in scene.actors:
                if actor.character.id not in speakers and not (script.narration and actor.narrates):
                    continue
                if not actor.sprite:
                    raise ValueError("Chế độ diễn xuất cần ảnh PNG chuẩn cho nhân vật nói")
                base = AssetPart.model_validate(
                    self.db.require_active("parts", actor.sprite.id, actor.sprite.version)
                )
                for mouth, field in (("closed", "rest_sprite"), ("open", "talking_sprite")):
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
        ep.performance_retry = False
        return ep
