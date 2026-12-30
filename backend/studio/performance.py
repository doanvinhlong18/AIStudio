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
                base = AssetPart.model_validate(self.db.require_active("parts", actor.sprite.id, actor.sprite.version))
                for mouth, field in (("closed", "rest_sprite"), ("open", "talking_sprite")):
                    if base.sprite.mouth == mouth:
                        plans.append((actor, field, None, actor.sprite))
                        continue
                    key = digest({"source": actor.sprite.model_dump(), "image": base.image.sha256,
                                  "binding": base.sprite.model_dump(), "mouth": mouth,
                                  "style": ep.style_snapshot or ep.visual_style,
                                  "model": self.cfg.image_model, "engine": self.cfg.image_engine})[:32]
                    request = ArtworkRequest(
                        request_key="performance-" + key, asset_id="performance-" + key,
                        name=f"{base.name[:100]} · {'miệng đóng' if mouth == 'closed' else 'miệng nói'}",
                        kind="sprite", reference=actor.sprite,
                        sprite=SpriteBinding(**{**base.sprite.model_dump(), "mouth": mouth}),
                        visual_style=ep.visual_style,
                        prompt=(f"Create a {mouth}-mouth alternate of this exact approved character pose. "
                                "Keep the body, head position, hands, expression, hairstyle, clothes, ink style, camera and "
                                "scale identical. Only the mouth changes for limited 2D speech animation. Full body, one figure."),
                        tags=["performance", "mouth-" + mouth, "source-" + digest(actor.sprite.model_dump())[:20]],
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
                raise ValueError("Chưa tạo xong bộ diễn xuất. Các ảnh đã có được giữ lại. " +
                                 "; ".join(f"{job.request.name}: {job.error}" for job in failed))
            if all(job.state == "completed" and job.result for job in jobs.values()):
                break
            await asyncio.sleep(1)
        for actor, field, id, ref in plans:
            setattr(actor, field, jobs[id].result if id else ref)
        ep.performance_retry = False
        return ep
