"""Review exact rendered clips before assembly; never approve artwork or final video."""

from .db import Conflict
from .models import Status


class SceneReview:
    def __init__(self, db, media):
        self.db, self.media = db, media

    def editable(self, ep, revision):
        if ep.revision != revision:
            raise Conflict("Tập phim đã đổi; mở lại danh sách cảnh trước khi tiếp tục")
        if ep.status == Status.RUNNING:
            raise Conflict("Tạm dừng tập phim trước khi chỉnh hoặc dựng lại cảnh")
        if not ep.timeline or not ep.script_approved or not ep.assets_approved:
            raise ValueError("Cần hoàn tất kịch bản và hình ảnh trước khi xem bản dựng cảnh")

    def approve(self, id, scene_id, approval):
        ep = self.db.episode(id)
        self.editable(ep, approval.expected_revision)
        if ep.status != Status.SCENE_REVIEW or ep.checkpoint != "scenes_ready":
            raise ValueError("Tập phim chưa ở bước duyệt cảnh")
        preview = ep.scene_previews.get(scene_id)
        if not preview or preview.source_key != approval.source_key:
            raise Conflict("Clip cảnh đã thay đổi; xem lại đúng bản dựng trước khi duyệt")
        self.media.validate_scene_preview(ep.timeline, preview)
        if preview.approved:
            return ep
        preview.approved = True
        ep.revision += 1
        self.db.save_episode(ep, expected_revision=approval.expected_revision)
        self.db.event("scene.approved", {"scene": scene_id, "source_key": preview.source_key}, ep.id)
        return ep

    def rerender(self, id, scene_id, revision):
        ep = self.db.episode(id)
        self.editable(ep, revision)
        if scene_id not in {s.id for s in ep.timeline.scenes}:
            raise KeyError(scene_id)
        ep.review_scenes = True
        ep.scene_previews.pop(scene_id, None)
        ep.pending_scene_id = scene_id
        ep.revision += 1
        ep.status, ep.checkpoint, ep.error = Status.RUNNING, "scene_render_pending", None
        ep.qa = ep.qa_feedback = ep.qa_repair = None
        ep.video_approved, ep.artifacts = False, {}
        self.db.save_episode(ep, expected_revision=revision)
        self.db.event("scene.render_requested", {"scene": scene_id}, ep.id)
        return ep

    def require_all(self, ep):
        if not ep.timeline or not ep.review_scenes or not ep.script_approved or not ep.assets_approved:
            raise ValueError("Chưa có bộ cảnh sẵn sàng để ghép")
        ordered = []
        for scene in ep.timeline.scenes:
            preview = ep.scene_previews.get(scene.id)
            if not preview or not preview.approved:
                raise ValueError(f"Cần xem và duyệt cảnh {scene.id} trước khi ghép video")
            self.media.validate_scene_preview(ep.timeline, preview)
            ordered.append(preview)
        return ordered

    def accept(self, ep, preview, *, refresh=False):
        previous = ep.scene_previews.get(preview.scene_id)
        preview.approved = bool(not refresh and previous and previous.approved and
                                previous.source_key == preview.source_key and previous.sha256 == preview.sha256)
        ep.scene_previews[preview.scene_id] = preview
