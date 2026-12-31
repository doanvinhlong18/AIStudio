import asyncio
import time
import uuid
from .assets import catalog, store_character, store_part, validate_character, validate_image
from .db import Conflict
from .media import atomic_json, probe, scene_timing, validate_media
from .models import (
    ArtPlan,
    ArtScene,
    AssetPart,
    CharacterDefinition,
    EpisodeSpec,
    PartRef,
    ProductionPlan,
    QAReport,
    ScenePlan,
    Script,
    ScriptScene,
    Series,
    Status,
    Timeline,
)
from .voices import Voices
from .planning import plan_schema
from .qa_repair import apply_repair, prepare_retry, repair_schema
from .visual_styles import direction, dimensions
from .speech_motion import speech_windows
from .scene_review import SceneReview
from .staging import requested_view, matches_view
from .continuity import bind_locations, located_script_schema, location_context, location_issues
from .speech import dialogue_turns, audio_beats


class Pipeline:
    def __init__(self, config, db, runtime, media):
        self.config, self.db, self.runtime, self.media = config, db, runtime, media
        self._asset_service = None
        self._cast_service = None
        self.scene_review = SceneReview(db, media)

    def automatic_assets(self):
        if self._asset_service is None:
            from .automatic_assets import AutomaticAssets

            self._asset_service = AutomaticAssets(self.config, self.db, self.runtime)
        return self._asset_service

    def create(self, idea, *, episode_id=None):
        # New story designs are prepared independently of the fixed series cast.
        series = Series.model_validate(self.db.get("series", "main"))
        ep = EpisodeSpec(
            id=episode_id or uuid.uuid4().hex[:12],
            idea=idea,
            created_at=time.time(),
            speech_mode=series.speech_mode,
            cast_mode=series.cast_mode,
            visual_style=series.visual_style,
            video_format=series.video_format,
            animation_mode=series.animation_mode,
            style_snapshot=direction(series.visual_style, series.style),
            show_captions=series.show_captions,
            review_scenes=series.review_scenes,
            duration_range=(60, 90)
            if series.target_seconds == 75
            else (
                max(60, round(series.target_seconds * 0.9, 2)),
                min(1800, round(series.target_seconds * 1.1, 2)),
            ),
            voice_cast=Voices(self.db).cast() if series.speech_mode in {"dialogue", "mixed"} else {},
            narrator_voice=Voices(self.db, narrator=True).cast().get("narrator") if series.speech_mode == "mixed" else None,
        )
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute(
                "SELECT body FROM documents WHERE collection='episodes' AND id=? AND version=1", (ep.id,)
            ).fetchone()
            if old:
                previous = EpisodeSpec.model_validate_json(old[0])
                if previous.idea != idea:
                    raise Conflict("Mã tập phim đã dùng cho ý tưởng khác")
                return previous
            c.execute("INSERT INTO documents VALUES('episodes',?,1,?)", (ep.id, ep.model_dump_json()))
        self.db.event("episode.created", {"id": ep.id}, ep.id)
        return ep

    def story_cast(self):
        if self._cast_service is None:
            from .story_cast import StoryCastPreparation

            self._cast_service = StoryCastPreparation(self.config, self.db, self.runtime, self.media)
        return self._cast_service

    def next_stage(self, ep):
        if ep.writing_only:
            return "writing" if ep.checkpoint == "writing_pending" else None
        if (
            ep.checkpoint in {"draft", "story_cast_pending"}
            and ep.cast_mode == "story"
            and not ep.cast_approved
        ):
            return "story_cast"
        return {
            "draft": "creative",
            "script_ready": "art",
            "art_ready": "production",
            "production_ready": "render",
            "render_ready": "qa",
            "qa_repair_pending": "qa_repair",
            "auto_assets_pending": "auto_assets",
            "performance_pending": "performance",
            "scenes_ready": "assemble",
            "scene_render_pending": "scene_render",
        }.get(ep.checkpoint)

    def action(self, id, action, expected_revision=None):
        ep = self.db.episode(id)
        if expected_revision is not None and ep.revision != expected_revision:
            raise Conflict("Bản nháp đã thay đổi; hãy xem lại trước khi tiếp tục")
        if action == "pause":
            ep = self.db.pause_episode(id)
            self.db.event("episode.updated", {"status": ep.status, "revision": ep.revision}, ep.id)
            return ep
        elif ep.writing_only:
            if action not in {"run", "resume", "retry"} or ep.checkpoint != "writing_pending":
                raise ValueError("Bản thảo nằm ở màn Biên kịch; hãy chốt kịch bản trước khi sản xuất")
            ep.status, ep.error = Status.RUNNING, None
            with self.db.connect() as c:
                c.execute("UPDATE jobs SET state='queued',error=NULL,attempts=0,available_at=? "
                          "WHERE episode_id=? AND revision=? AND state='failed'",
                          (time.time(), ep.id, ep.revision))
            self.db.save_episode(ep, expected_revision=expected_revision)
            self.schedule(ep)
            return ep
        elif action in {"run", "resume", "retry"}:
            allowed = {Status.DRAFT, Status.PAUSED, Status.ATTENTION}
            if ep.status == Status.RUNNING:
                return ep  # Idempotent repeated click.
            if ep.status not in allowed:
                raise ValueError("Cần hoàn tất bước duyệt trước khi tiếp tục")
            prepare_retry(ep)
            if ep.checkpoint == "story_cast_pending" and action == "retry":
                ep.revision += 1
            if ep.checkpoint == "performance_pending" and action == "retry":
                ep.revision += 1
                ep.performance_retry = True
            if ep.art:
                active = {
                    (c["id"], c["version"]) for c in self.db.active_library("characters", all_versions=True)
                }
                if any(
                    (a.character.id, a.character.version) not in active
                    for s in ep.art.scenes
                    for a in s.actors
                ):
                    # Replan only the visuals when continuing an older draft. Keep script/audio/history.
                    ep.revision += 1
                    ep.art = ep.production = ep.timeline = ep.qa = None
                    ep.artifacts = {}
                    ep.assets_approved = ep.video_approved = False
                    ep.checkpoint = "script_ready" if ep.script_approved else "draft"
            if not self.next_stage(ep):
                raise ValueError("Bản nháp chưa có bước để tiếp tục; hãy chọn yêu cầu sửa cảnh")
            series = Series.model_validate(self.db.get("series", "main"))
            if (ep.cast_mode == "library" and not series.artwork_approved) or (
                ep.speech_mode == "narration" and not series.voice_approved
            ):
                raise ValueError("Hãy nghe duyệt giọng và duyệt bộ nhân vật mẫu trong phần Series trước")
            if ep.speech_mode == "mixed" and not ep.narrator_voice:
                ep.narrator_voice = Voices(self.db, narrator=True).cast().get("narrator")
            if ep.speech_mode == "mixed" and (not ep.narrator_voice or not ep.narrator_voice.approved):
                raise ValueError("Chọn, nghe và khóa giọng người dẫn truyện riêng trong Thiết lập trước")
            if ep.speech_mode in {"dialogue", "mixed"} and (ep.cast_mode == "library" or ep.cast_approved):
                if not ep.voice_cast and not ep.script:
                    ep.voice_cast = Voices(self.db).cast()
                if not ep.voice_cast or any(not v.approved for v in ep.voice_cast.values()):
                    raise ValueError("Hãy gán, nghe và duyệt giọng cố định của nhân vật trước")
            ep.status, ep.error = Status.RUNNING, None
            with self.db.connect() as c:
                c.execute(
                    "UPDATE jobs SET state='queued',error=NULL,attempts=0,available_at=? "
                    "WHERE episode_id=? AND revision=? AND state='failed'",
                    (time.time(), ep.id, ep.revision),
                )
        elif action == "approve_script":
            if (
                ep.status != Status.SCRIPT_REVIEW
                or not ep.script
                or not ep.duration_range[0] <= ep.duration <= ep.duration_range[1]
            ):
                raise ValueError(
                    f"Kịch bản chưa sẵn sàng hoặc thời lượng chưa đạt {ep.duration_range[0]:g}–{ep.duration_range[1]:g} giây"
                )
            ep.script_approved, ep.status = True, Status.RUNNING
            self.validate_speech(ep)
            if ep.cast_mode == "story" and not ep.story_assets_prepared:
                ep.checkpoint = "auto_assets_pending"
        elif action == "approve_assets":
            if ep.checkpoint == "story_cast_ready":
                raise ValueError("Xem và duyệt đúng bộ nhân vật và mẫu giọng trong màn hình sáng tạo trước")
            if ep.checkpoint == "repair_assets_ready":
                raise ValueError(
                    "Xem bộ hình mới và chọn đúng snapshot trong màn hình sáng tạo trước khi dựng tiếp"
                )
            if ep.status != Status.ASSET_REVIEW:
                raise ValueError("Tập phim không đang chờ duyệt tài nguyên")
            if not ep.script_approved:
                raise ValueError("Cần duyệt kịch bản trước khi duyệt tài nguyên")
            self.resolve_assets(ep, approved=True)
            ep.assets_approved, ep.status = True, Status.RUNNING
        elif action == "assemble":
            if ep.status == Status.RUNNING and ep.checkpoint == "scenes_ready":
                return ep
            if ep.status != Status.SCENE_REVIEW or ep.checkpoint != "scenes_ready":
                raise ValueError("Cần hoàn tất bước duyệt từng cảnh trước khi ghép")
            self.scene_review.require_all(ep)
            self.resolve_assets(ep, approved=True)
            expected_revision = ep.revision
            ep.revision += 1
            ep.status, ep.error, ep.video_approved = Status.RUNNING, None, False
        elif action == "approve_video":
            if ep.status != Status.VIDEO_REVIEW or not ep.qa or not ep.qa.passed:
                raise ValueError("Video chưa vượt qua kiểm tra chất lượng")
            ep.video_approved, ep.status = True, Status.APPROVED
        elif action == "refresh_voices":
            if ep.status == Status.RUNNING:
                raise Conflict("Tạm dừng tập phim trước khi cập nhật giọng")
            if ep.speech_mode not in {"dialogue", "mixed"}:
                raise ValueError("Tập này đang dùng lời kể Piper")
            cast = Voices(self.db).cast()
            if not cast:
                raise ValueError("Chưa có giọng nhân vật được duyệt")
            changed = {
                id for id in ep.voice_cast.keys() | cast.keys() if ep.voice_cast.get(id) != cast.get(id)
            }
            if not changed:
                return ep
            ep.voice_cast = cast
            if ep.script:
                self.validate_speech(ep)
                ep.dirty_scenes = list(
                    dict.fromkeys(
                        ep.dirty_scenes
                        + [s.id for s in ep.script.scenes if any(t.speaker_id in changed for t in dialogue_turns(s))]
                    )
                )
            ep.revision += 1
            ep.qa_feedback = ep.qa_repair = None
            ep.timing_repair_requested = False
            ep.script_approved = ep.assets_approved = ep.video_approved = False
            ep.timeline = ep.qa = None
            ep.artifacts, ep.error = {}, None
            for scene_id in ep.dirty_scenes:
                ep.scene_previews.pop(scene_id, None)
            ep.checkpoint, ep.status = "draft", Status.DRAFT
        elif action == "rebuild_cast":
            if ep.status == Status.RUNNING:
                raise Conflict("Tạm dừng trước khi thiết kế lại dàn vai")
            if not ep.script or not ep.script.cast:
                raise ValueError("Cần kịch bản có dàn vai để giữ nguyên tên khi thiết kế lại")
            ep.revision += 1
            ep.cast_mode, ep.cast_approved = "story", False
            ep.cast_preview = None
            ep.cast_blueprint, ep.prepared_cast, ep.story_voice_samples = None, [], {}
            ep.story_assets_prepared = False
            ep.art = ep.production = ep.timeline = ep.qa = None
            ep.qa_feedback = ep.qa_repair = None
            ep.artifacts, ep.audio, ep.scene_previews = {}, {}, {}
            ep.script_approved = ep.assets_approved = ep.video_approved = False
            ep.checkpoint, ep.status, ep.error = "story_cast_pending", Status.RUNNING, None
        elif action == "revise":
            if not ep.script:
                raise ValueError("Chưa có kịch bản để sửa")
            ep.revision += 1
            ep.timing_repair_requested = False
            ep.qa_feedback = ep.qa_repair = None
            ep.script_approved = ep.assets_approved = ep.video_approved = False
            ep.art = ep.production = ep.timeline = ep.qa = None
            ep.artifacts, ep.audio = {}, {}
            ep.scene_previews, ep.pending_scene_id = {}, None
            ep.checkpoint, ep.status = "draft", Status.DRAFT
        self.db.save_episode(ep, expected_revision=expected_revision)
        self.db.event("episode.updated", {"status": ep.status, "revision": ep.revision}, ep.id)
        if ep.status == Status.RUNNING:
            self.schedule(ep)
        return ep

    def schedule(self, ep):
        stage = self.next_stage(ep)
        if stage:
            return self.db.enqueue(ep, stage)

    def approve_scene(self, id, scene_id, approval):
        return self.scene_review.approve(id, scene_id, approval)

    def rerender_scene(self, id, scene_id, revision):
        ep = self.scene_review.rerender(id, scene_id, revision)
        self.schedule(ep)
        return ep

    def save_scene_preview(self, ep, preview, job, owner, refresh_scene_ids):
        self.scene_review.accept(ep, preview, refresh=preview.scene_id in refresh_scene_ids)
        self.db.save_episode(
            ep, expected_revision=job.revision, job_id=job.id if owner else None, owner=owner
        )
        self.db.event("scene.preview_ready", {"scene": preview.scene_id}, ep.id)

    def edit_scene(self, id, scene_id, edit, *, operation_id=None):
        ep = self.db.episode(id)
        if operation_id:
            receipt = self.db.capability(f"scene-edit:{operation_id}")
            if receipt:
                if receipt["episode_id"] != id:
                    raise Conflict("Mã chỉnh sửa đã dùng cho tập khác")
                return ep
        expected_revision = ep.revision
        if ep.status == Status.RUNNING:
            raise Conflict("Tạm dừng tập phim trước khi chỉnh sửa")
        if not ep.script:
            raise ValueError("Chưa có kịch bản")
        scene = next((s for s in ep.script.scenes if s.id == scene_id), None)
        if not scene:
            raise KeyError(scene_id)
        fields = edit.model_dump(exclude_none=True, exclude={"actor_index"})
        if "look_at" in edit.model_fields_set:
            fields["look_at"] = edit.look_at
        if "sprite" in edit.model_fields_set:
            fields["sprite"] = edit.sprite.model_dump() if edit.sprite else None
        if "environment" in edit.model_fields_set:
            fields["environment"] = edit.environment.model_dump() if edit.environment else None
        if not fields:
            return ep
        updated = ScriptScene.model_validate(
            {
                **scene.model_dump(),
                **{k: v for k, v in fields.items() if k in {"narration", "dialogue", "speech", "visual", "location_id"}},
            }
        )
        ep.script.scenes = [updated if s.id == scene_id else s for s in ep.script.scenes]
        self.validate_speech(ep)
        ep.revision += 1
        ep.scene_previews.pop(scene_id, None)
        ep.pending_scene_id = None
        ep.qa_feedback = ep.qa_repair = None
        ep.timing_repair_requested = False
        ep.video_approved = False
        ep.qa, ep.timeline, ep.artifacts, ep.error = None, None, {}, None
        if any(k in fields for k in ("narration", "dialogue", "speech", "visual", "location_id")):
            ep.script_approved = ep.assets_approved = False
            ep.dirty_scenes = list(dict.fromkeys(ep.dirty_scenes + [scene_id]))
            ep.checkpoint, ep.status = "draft", Status.DRAFT
            # Creative stage keeps the edited script and reuses unchanged per-cue audio from cache.
        else:
            if not ep.art:
                raise ValueError("Chưa có storyboard để chỉnh diễn xuất")
            if not ep.script_approved:
                raise ValueError("Cần duyệt kịch bản trước khi chỉnh hình ảnh / diễn xuất")
            art_scene = next(s for s in ep.art.scenes if s.id == scene_id)
            background_changed = False
            if "background" in fields:
                background = PartRef.model_validate(fields["background"])
                background_changed = background != art_scene.background
                art_scene.background = background
            layers_changed = "layers" in fields and (edit.layers or []) != art_scene.layers
            if "environment" in fields:
                art_scene.environment = edit.environment
            elif background_changed or layers_changed:
                art_scene.environment = None
            if "layers" in fields:
                art_scene.layers = edit.layers or []
            elif background_changed:
                art_scene.layers = []
            # Validate list-level invariants as well as each layer's model.
            ArtScene.model_validate(art_scene.model_dump())
            if edit.actor_index >= len(art_scene.actors):
                raise ValueError("Không tìm thấy diễn viên trong cảnh")
            for actor in [art_scene.actors[edit.actor_index]]:
                if "narrates" in fields:
                    actor.narrates = fields["narrates"]
                    if actor.narrates:
                        for other in art_scene.actors:
                            if other is not actor:
                                other.narrates = False
                if any(k in fields for k in ("character", "expression", "motion", "sprite", "view")):
                    actor.rest_sprite = actor.talking_sprite = None
                if "character" in fields:
                    actor.character = PartRef.model_validate(fields["character"])
                    actor.sprite = None
                if "expression" in fields:
                    actor.expression = fields["expression"]
                if "motion" in fields:
                    actor.motion = fields["motion"]
                if "sprite" in fields:
                    actor.sprite = PartRef.model_validate(fields["sprite"]) if fields["sprite"] else None
                for name in ("facing", "look_at", "view"):
                    if name in fields:
                        setattr(actor, name, fields[name])
                if "positions" in fields:
                    from .models import ActorPosition

                    actor.positions = [ActorPosition.model_validate(v) for v in fields["positions"] or []]
                if "gaze" in fields:
                    from .models import ActorGaze

                    actor.gaze = [ActorGaze.model_validate(v) for v in fields["gaze"] or []]
                if actor.sprite:
                    sprite = AssetPart.model_validate(
                        self.db.get("parts", actor.sprite.id, actor.sprite.version)
                    )
                    if "motion" not in fields and sprite.sprite:
                        actor.motion = sprite.sprite.motion
                    if "expression" not in fields and sprite.sprite:
                        actor.expression = sprite.sprite.expression
            if ep.production and "camera" in fields:
                next(s for s in ep.production.scenes if s.id == scene_id).camera = fields["camera"]
            ArtScene.model_validate(art_scene.model_dump())
            if any(k in fields for k in ("background", "environment", "layers")):
                changed = bind_locations(ep.script, ep.art, preferred_id=scene_id)
                for changed_id in changed:
                    ep.scene_previews.pop(changed_id, None)
            self.resolve_assets(ep, approved=False)
            ep.checkpoint = "production_ready" if ep.production else "art_ready"
            if "view" in fields or (
                ep.animation_mode == "limited_2d"
                and any(
                    k in fields for k in ("character", "expression", "motion", "sprite", "narrates", "view")
                )
            ):
                ep.checkpoint = "performance_pending"
            try:
                self.resolve_assets(ep, approved=True)
                ep.assets_approved, ep.status = True, Status.DRAFT
            except ValueError:
                ep.assets_approved, ep.status = False, Status.ASSET_REVIEW
            if ep.checkpoint == "performance_pending":
                ep.assets_approved, ep.status = False, Status.DRAFT
        if not self.db.save_episode(ep, expected_revision=expected_revision, operation_id=operation_id):
            return self.db.episode(id)
        self.db.event("scene.edited", {"scene": scene_id, "revision": ep.revision}, ep.id)
        return ep

    def resolve_assets(self, ep, approved):
        if not ep.art or not ep.script:
            raise ValueError("Thiếu storyboard")
        ids = [s.id for s in ep.script.scenes]
        if [s.id for s in ep.art.scenes] != ids:
            raise ValueError("Storyboard phải giữ đúng ID và thứ tự cảnh của kịch bản")
        if issues := location_issues(ep.script, ep.art):
            raise ValueError("; ".join(issues))
        self.validate_story_cast(ep)
        story_cast = {r.character.id: r.character for r in ep.script.cast}
        parts, chars = {}, {}

        def part(ref, kind):
            p = self.db.require_active("parts", ref.id, ref.version)
            if p["kind"] != kind or p["rig"] != "front-v1":
                raise ValueError(f"{ref.id} không tương thích loại {kind}")
            if approved and not p["approved"]:
                raise ValueError(f"Chưa duyệt tài nguyên {ref.id}@{ref.version}")
            parts[(ref.id, ref.version)] = p
            model = AssetPart.model_validate(p)
            if model.image:
                validate_image(self.db, model)
            return model

        for scene in ep.art.scenes:
            ArtScene.model_validate(scene.model_dump())
            speakers = {t.speaker_id for t in dialogue_turns(next(s for s in ep.script.scenes if s.id == scene.id))}
            if not speakers.issubset({a.character.id for a in scene.actors}):
                raise ValueError("Storyboard phải có đúng nhân vật đang nói trong cảnh")
            if ep.speech_mode == "mixed" and any(a.narrates for a in scene.actors):
                raise ValueError("Người dẫn truyện nói ngoài hình; không gán lời kể cho nhân vật trong cảnh")
            part(scene.background, "background")
            if ep.video_format == "landscape" and scene.layers:
                raise ValueError(
                    "Bối cảnh nhiều lớp dùng tọa độ dọc. Hãy chọn nền phẳng 16:9 cho tập ngang; giữ nguyên snapshot cũ."
                )
            if scene.environment:
                from .environments import Environments

                Environments(self.config, self.db).validate_scene(scene)
            for layer in scene.layers:
                if layer.asset:
                    value = self.db.require_active("parts", layer.asset.id, layer.asset.version)
                    if value["kind"] not in {"background", "prop"} or not value.get("image"):
                        raise ValueError("Layer cần background/prop PNG đã lưu trong thư viện")
                    part(layer.asset, value["kind"])
            for ref in [*scene.props, *(v.asset for v in scene.prop_tracks)]:
                part(ref, "prop")
            for actor in scene.actors:
                if story_cast and story_cast.get(actor.character.id) != actor.character:
                    raise ValueError("Storyboard phải giữ đúng mẫu và phiên bản đã phân vai trong truyện")
                c = CharacterDefinition.model_validate(
                    self.db.require_active("characters", actor.character.id, actor.character.version)
                )
                validate_character(self.db, c)
                if approved and not c.approved:
                    raise ValueError(f"Chưa duyệt nhân vật {c.name}")
                chars[(c.id, c.version)] = c
                if c.render_mode == "sprite" and not actor.sprite:
                    base = AssetPart.model_validate(
                        self.db.get("parts", c.base_sprite.id, c.base_sprite.version)
                    )
                    if base.sprite.expression != actor.expression or base.sprite.motion != actor.motion:
                        raise ValueError("Chọn sprite đúng biểu cảm/tư thế; nhân vật mới không dùng rig SVG")
                    actor.sprite = c.base_sprite
                if actor.sprite:
                    sprite = part(actor.sprite, "sprite")
                    binding = sprite.sprite
                    if approved and not matches_view(
                        binding, requested_view(actor, scene, ep.cast_mode == "story")
                    ):
                        raise ValueError(
                            "Chưa có bản vẽ đúng góc nhìn của nhân vật; chuẩn bị tư thế rồi duyệt hình mới"
                        )
                    if (
                        binding.character != actor.character
                        or binding.expression != actor.expression
                        or binding.motion != actor.motion
                    ):
                        raise ValueError(
                            "Sprite không khớp phiên bản nhân vật, biểu cảm hoặc tư thế của diễn viên"
                        )
                    for name, mouth in (("rest_sprite", "closed"), ("talking_sprite", "open")):
                        ref = getattr(actor, name)
                        if ref:
                            alternate = part(ref, "sprite")
                            b = alternate.sprite
                            if (
                                not b
                                or b.character != actor.character
                                or b.expression != actor.expression
                                or b.motion != actor.motion
                                or b.mouth != mouth
                                or b.view != binding.view
                                or b.facing != binding.facing
                            ):
                                raise ValueError(
                                    "Ảnh diễn xuất không khớp nhân vật, biểu cảm, tư thế hoặc trạng thái miệng"
                                )
                    if (
                        approved
                        and ep.animation_mode == "limited_2d"
                        and binding.view != "back"
                        and (actor.character.id in speakers or actor.narrates)
                        and not (actor.rest_sprite and actor.talking_sprite)
                    ):
                        raise ValueError("Chưa có đủ ảnh miệng nói và miệng nghỉ đã duyệt")
                    continue
                for kind in ("body", "hair", "outfit"):
                    part(getattr(c, kind), kind)
                part(PartRef(id=f"expression-{actor.expression}"), "expression")
        return list(parts.values()), list(chars.values())

    def validate_story_cast(self, ep):
        if ep.cast_mode == "story":
            if not ep.cast_approved or ep.script.cast != ep.prepared_cast:
                raise ValueError("Kịch bản phải dùng đúng dàn nhân vật theo truyện đã được duyệt")
        for role in ep.script.cast:
            self.db.require_active("characters", role.character.id, role.character.version)
            if ep.speech_mode in {"dialogue", "mixed"} and role.character.id not in ep.voice_cast:
                raise ValueError(f"Vai {role.name} cần mẫu nhân vật có giọng đã duyệt trong tập")

    def validate_speech(self, ep):
        self.validate_story_cast(ep)
        cast_ids = {r.character.id for r in ep.script.cast}
        for scene in ep.script.scenes:
            if ep.speech_mode == "mixed" and (not scene.speech or scene.narration or scene.dialogue):
                raise ValueError("Chế độ kể xen thoại cần chuỗi speech theo đúng thứ tự người dẫn và nhân vật")
            if ep.speech_mode != "mixed" and (scene.speech or bool(scene.dialogue) != (ep.speech_mode == "dialogue")):
                raise ValueError("Kịch bản phải dùng đúng chế độ giọng đã chọn cho tập")
            for turn in dialogue_turns(scene):
                if cast_ids and turn.speaker_id not in cast_ids:
                    raise ValueError("Người nói phải giữ đúng nhân vật đã phân vai")
                profile = ep.voice_cast.get(turn.speaker_id)
                if not profile or not profile.approved or profile.id != turn.speaker_id:
                    raise ValueError(f"Nhân vật {turn.speaker_id} chưa có giọng đã duyệt trong tập này")
        if ep.speech_mode == "mixed" and (not ep.narrator_voice or not ep.narrator_voice.approved or ep.narrator_voice.id != "narrator"):
            raise ValueError("Tập cần phiên bản giọng người dẫn truyện đã nghe duyệt")

    async def execute(self, job, owner=None):
        ep = self.db.episode(job.episode_id)
        if ep.revision != job.revision:
            raise Conflict("Công việc thuộc phiên bản cũ")
        series = Series.model_validate(self.db.get("series", "main"))
        if ep.style_snapshot:
            series.style = ep.style_snapshot
        series.visual_style, series.video_format, series.animation_mode = (
            ep.visual_style,
            ep.video_format,
            ep.animation_mode,
        )
        series.show_captions = ep.show_captions
        series.review_scenes = ep.review_scenes
        series.target_seconds = round(sum(ep.duration_range) / 2)
        context = {
            "series": series.model_dump(),
            "idea": ep.idea,
            "library": catalog(self.db),
            "duration_range": ep.duration_range,
            "target_seconds": sum(ep.duration_range) / 2,
            "video_format": ep.video_format,
            "animation_mode": ep.animation_mode,
            "visual_style": ep.visual_style,
            "review_scenes": ep.review_scenes,
        }
        from .environments import Environments

        context["environments"] = Environments(self.config, self.db).catalog()
        context["speech_mode"] = ep.speech_mode
        if ep.screenplay_approved and ep.screenplay:
            context["screenplay"] = ep.screenplay.model_dump()
        if ep.qa_feedback:
            context["qa_feedback"] = ep.qa_feedback.model_dump()
        if ep.qa_repair:
            context["repair_instructions"] = ep.qa_repair.instructions
        context["story_cast"] = [r.model_dump() for r in ep.script.cast] if ep.script else []
        if ep.cast_mode == "story":
            context["story_cast"] = [r.model_dump() for r in ep.prepared_cast]
            context["cast_blueprint"] = ep.cast_blueprint.model_dump() if ep.cast_blueprint else None
        context["voice_cast"] = {
            id: {"version": v.version, "preset": v.preset} for id, v in ep.voice_cast.items()
        }
        if ep.speech_mode in {"dialogue", "mixed"}:
            context["library"]["characters"] = [
                c for c in context["library"]["characters"] if c["id"] in ep.voice_cast
            ]
        if job.stage == "writing":
            from .writing import Writing

            ep = await Writing(self.config, self.db, self).execute(ep, self.runtime)
        elif job.stage == "story_cast":
            from .story_cast import StoryCastBlocked

            ep.checkpoint = "story_cast_pending"
            self.db.save_episode(
                ep, expected_revision=job.revision, job_id=job.id if owner else None, owner=owner
            )
            try:
                ep = await self.story_cast().build(ep, context)
            except StoryCastBlocked as exc:
                ep.status, ep.error = Status.ATTENTION, str(exc)
        elif job.stage == "auto_assets":
            if ep.checkpoint != "auto_assets_pending":
                return ep
            from .automatic_assets import AssetsBlocked
            from .automatic_research import ResearchBlocked

            try:
                ep = await self.automatic_assets().build(ep)
            except (AssetsBlocked, ResearchBlocked) as exc:
                ep.status, ep.checkpoint, ep.error = Status.ATTENTION, "auto_assets_blocked", str(exc)
        elif job.stage == "performance":
            if ep.checkpoint != "performance_pending":
                return ep
            from .performance import PerformancePreparation

            ep = await PerformancePreparation(self.config, self.db, self.runtime).build(ep)
            self.resolve_assets(ep, approved=False)
            try:
                self.resolve_assets(ep, approved=True)
                ep.assets_approved, ep.status = True, Status.RUNNING
            except ValueError:
                ep.assets_approved, ep.status = False, Status.ASSET_REVIEW
            ep.checkpoint = "art_ready"
        elif job.stage == "qa_repair":
            if ep.qa_repair and ep.checkpoint != "qa_repair_pending":
                return ep  # Recovery was saved before a worker restart.
            if not ep.script or not ep.qa_feedback:
                raise ValueError("Thiếu kịch bản hoặc báo cáo QA để phân tích sửa")
            schema = repair_schema([s.id for s in ep.script.scenes])
            plan = await self.runtime.run(
                "quality",
                {
                    **context,
                    "script": ep.script.model_dump(),
                    "art": ep.art.model_dump() if ep.art else None,
                    "timeline": ep.timeline.model_dump() if ep.timeline else None,
                    "renderer_capabilities": {
                        "camera": ["static", "push", "pan", "pull"],
                        "actors_per_scene": 4,
                        "actor_animation": "Actor visibility/fades use scene fractions 0..1. PNG poses support breathing; limited_2d additionally uses reviewed open/closed mouth drawings driven by WAV activity and mild whole-pose nod/sway. No articulated limbs or phoneme lip sync. prop_tracks sequence supplied images. Camera pull zooms back.",
                        "asset_generation": "Automatic source research, environment/artwork generation, visual QA and one human image review are available. Return needs_assets to invoke them; do not ask the user to create each asset manually.",
                        "render_repair": "Current renderer balances subtitle pages over measured audio and uses a high-contrast series title chip. Refreshing scene caches applies these fixes without changing speech.",
                    },
                },
                schema,
                ep.id,
                skill_name="qa-repair",
            )
            plan = schema.model_validate(plan.model_dump())
            apply_repair(ep, plan)
            if plan.action == "script":
                self.validate_speech(ep)
        elif job.stage == "creative":
            from .story_cast import locked_script_schema

            script_contract = locked_script_schema(ep.prepared_cast) if ep.cast_mode == "story" else Script
            if not ep.script and ep.screenplay_approved and ep.screenplay:
                from .writing import compile_screenplay

                ep.script = compile_screenplay(ep.screenplay, ep.prepared_cast, ep.speech_mode)
            if not ep.script or all(s.location_id for s in ep.script.scenes):
                script_contract = located_script_schema(script_contract)
            edited = ep.script is not None and (not ep.timing_repair_requested or ep.screenplay_approved)
            if not ep.script:
                generated = await self.runtime.run("creative", context, script_contract, ep.id)
                ep.script = script_contract.model_validate(generated.model_dump())
            for attempt in range(3):
                self.validate_speech(ep)
                ep.audio = (
                    await self.media.mixed(ep.script.scenes, ep.voice_cast, ep.narrator_voice)
                    if ep.speech_mode == "mixed" else await self.media.dialogue(ep.script.scenes, ep.voice_cast)
                    if ep.speech_mode == "dialogue"
                    else {s.id: await self.media.narrate(s.narration) for s in ep.script.scenes}
                )
                ep.duration = sum(scene_timing(a)[1] / 30 for a in ep.audio.values())
                if ep.duration_range[0] <= ep.duration <= ep.duration_range[1]:
                    break
                if edited or attempt == 2:
                    ep.status, ep.error = (
                        Status.ATTENTION,
                        f"Lời kể dài {ep.duration:.1f}s; cần sửa về {ep.duration_range[0]:g}–{ep.duration_range[1]:g}s trước khi duyệt",
                    )
                    self.db.save_episode(ep, expected_revision=job.revision)
                    raise ValueError(
                        f"Lời kể dài {ep.duration:.1f}s; cần sửa về {ep.duration_range[0]:g}–{ep.duration_range[1]:g}s trước khi duyệt"
                    )
                previous_cast = ep.script.cast
                adjusted = await self.runtime.run(
                    "creative",
                    {
                        **context,
                        "previous_script": ep.script.model_dump(),
                        "measured_seconds": ep.duration,
                        "story_cast": [r.model_dump() for r in previous_cast],
                        "instruction": f"Adjust spoken duration to {ep.duration_range[0]:g}–{ep.duration_range[1]:g} seconds. Preserve all scene IDs/order, story, role names and exact character references in cast.",
                        "duration_range": ep.duration_range,
                    },
                    script_contract,
                    ep.id,
                )
                if adjusted.cast != previous_cast:
                    raise ValueError("Điều chỉnh thời lượng không được đổi dàn vai của truyện")
                if {s.id: s.location_id for s in adjusted.scenes} != {
                    s.id: s.location_id for s in ep.script.scenes
                }:
                    raise ValueError("Điều chỉnh thời lượng phải giữ đúng bối cảnh của từng cảnh")
                if ep.script and [s.id for s in adjusted.scenes] != [s.id for s in ep.script.scenes]:
                    raise ValueError("Điều chỉnh thời lượng phải giữ đúng ID và thứ tự cảnh")
                if ep.script and ep.timing_repair_requested:
                    ep.dirty_scenes = list(
                        dict.fromkeys(
                            ep.dirty_scenes
                            + [
                                s.id
                                for s, old in zip(adjusted.scenes, ep.script.scenes, strict=True)
                                if s != old
                            ]
                        )
                    )
                ep.script = adjusted
            ep.timing_repair_requested = False
            ep.checkpoint, ep.status = "script_ready", Status.SCRIPT_REVIEW
        elif job.stage == "art":
            if not ep.script_approved:
                raise ValueError("Kịch bản chưa được duyệt")
            source_script = ep.script.model_dump()
            partial = bool(ep.art and ep.dirty_scenes)
            if partial:
                source_script["scenes"] = [s for s in source_script["scenes"] if s["id"] in ep.dirty_scenes]
            expected_ids = [s["id"] for s in source_script["scenes"]]
            schema = plan_schema(ArtPlan, expected_ids)
            locked_ids = [s.id for s in ep.art.scenes if s.id not in expected_ids] if partial else []
            art_context = {
                **context, "script": source_script, "expected_scene_ids": expected_ids,
                "location_continuity": location_context(ep.script, ep.art, locked_ids),
                "speech_timing": {id: audio_beats(ep.audio[id]) for id in expected_ids if id in ep.audio},
            }
            generated = await self.runtime.run("art", art_context, schema, ep.id)
            generated = schema.model_validate(generated.model_dump())
            if [s.id for s in generated.scenes] != [s["id"] for s in source_script["scenes"]]:
                raise ValueError("Art plan sai ID hoặc thứ tự cảnh")
            for p in generated.new_parts:
                p.approved = False
                store_part(self.db, p)
            for c in generated.new_characters:
                c.approved = False
                store_character(self.db, c)
            if partial:
                replacements = {s.id: s for s in generated.scenes}
                ep.art.scenes = [replacements.get(s.id, s) for s in ep.art.scenes]
                ep.art.new_parts += generated.new_parts
                ep.art.new_characters += generated.new_characters
            else:
                ep.art = generated
            changed = bind_locations(ep.script, ep.art, mutable_ids=expected_ids)
            if changed:
                self.db.event("storyboard.locations_reused", {"scene_ids": changed}, ep.id)
            if ep.speech_mode == "mixed":
                for scene in ep.art.scenes:
                    for actor in scene.actors:
                        actor.narrates = False
            if ep.cast_mode == "story" or any(a.view != "auto" for s in ep.art.scenes for a in s.actors):
                from .performance import PerformancePreparation

                await PerformancePreparation(self.config, self.db, self.runtime).prepare_poses(ep)
            try:
                self.resolve_assets(ep, approved=False)
            except (ValueError, KeyError):
                # Schema-valid output still needs asset validation; never reuse a rejected complete plan.
                if hasattr(self.runtime, "discard_plan"):
                    self.runtime.discard_plan("art", art_context, schema, ep.id)
                raise
            try:
                self.resolve_assets(ep, approved=True)
                ep.assets_approved = True
                ep.status = Status.RUNNING
            except ValueError:
                ep.status = Status.ASSET_REVIEW
            ep.checkpoint = "art_ready"
            if ep.animation_mode == "limited_2d":
                ep.checkpoint, ep.status, ep.assets_approved = "performance_pending", Status.RUNNING, False
        elif job.stage == "production":
            if not ep.script_approved or not ep.assets_approved:
                raise ValueError("Thiếu duyệt kịch bản hoặc tài nguyên")
            partial = bool(ep.production and ep.dirty_scenes)
            source_script, source_art = ep.script.model_dump(), ep.art.model_dump()
            if partial:
                source_script["scenes"] = [s for s in source_script["scenes"] if s["id"] in ep.dirty_scenes]
                source_art["scenes"] = [s for s in source_art["scenes"] if s["id"] in ep.dirty_scenes]
            expected_ids = [s["id"] for s in source_script["scenes"]]
            schema = plan_schema(ProductionPlan, expected_ids)
            generated = await self.runtime.run(
                "production",
                {
                    "script": source_script,
                    "art": source_art,
                    "video_format": ep.video_format,
                    "animation_mode": ep.animation_mode,
                    "review_scenes": ep.review_scenes,
                    "audio_durations": {k: sum(a.duration for a in v) for k, v in ep.audio.items()},
                    "expected_scene_ids": expected_ids,
                    "qa_feedback": context.get("qa_feedback"),
                    "repair_instructions": context.get("repair_instructions"),
                },
                schema,
                ep.id,
            )
            generated = schema.model_validate(generated.model_dump())
            if [s.id for s in generated.scenes] != [s["id"] for s in source_script["scenes"]]:
                raise ValueError("Production plan sai ID hoặc thứ tự cảnh")
            if partial:
                replacements = {s.id: s for s in generated.scenes}
                ep.production.scenes = [replacements.get(s.id, s) for s in ep.production.scenes]
            else:
                ep.production = generated
            if [s.id for s in ep.production.scenes] != [s.id for s in ep.script.scenes]:
                raise ValueError("Production plan sai ID hoặc thứ tự cảnh")
            ep.checkpoint = "production_ready"
            ep.dirty_scenes = []
        elif job.stage == "render":
            if not ep.script_approved or not ep.assets_approved:
                raise ValueError("Thiếu duyệt kịch bản hoặc tài nguyên trước khi render")
            parts, characters = self.resolve_assets(ep, approved=True)
            scenes = []
            for visual, production in zip(ep.art.scenes, ep.production.scenes, strict=True):
                audio = ep.audio[visual.id]
                cues, frames = scene_timing(audio)
                scenes.append(
                    ScenePlan(
                        **{**visual.model_dump(), "camera": production.camera},
                        audio=audio,
                        cues=cues,
                        speech_windows=speech_windows(audio, self.config.data_dir)
                        if ep.animation_mode == "limited_2d"
                        else [],
                        duration_frames=frames,
                        transition=production.transition,
                    )
                )
            width, height = dimensions(ep.video_format)
            ep.timeline = Timeline(
                width=width,
                height=height,
                animation_mode=ep.animation_mode,
                show_captions=ep.show_captions,
                series_name=series.name,
                scenes=scenes,
                parts=parts,
                characters=characters,
                voice_cast=ep.voice_cast,
                narrator_voice=ep.narrator_voice,
                story_cast=ep.script.cast,
            )
            refresh = ep.qa_repair.scene_ids if ep.qa_repair and ep.qa_repair.action == "render" else []
            if ep.review_scenes:
                ep.scene_previews = {
                    scene.id: preview
                    for scene in ep.timeline.scenes
                    if (preview := ep.scene_previews.get(scene.id))
                    and preview.source_key == self.media.scene_key(ep.timeline, scene)
                }
                self.db.save_episode(
                    ep, expected_revision=job.revision, job_id=job.id if owner else None, owner=owner
                )
                await self.media.render_scenes(
                    ep.timeline,
                    ep.id,
                    ep.revision,
                    refresh_scene_ids=refresh,
                    on_scene=lambda preview: self.save_scene_preview(ep, preview, job, owner, refresh),
                )
                ep.status, ep.checkpoint = Status.SCENE_REVIEW, "scenes_ready"
            elif ep.qa_repair and ep.qa_repair.action == "render":
                ep.artifacts = await self.media.render(
                    ep.timeline, ep.id, ep.revision, refresh_scene_ids=ep.qa_repair.scene_ids
                )
            else:
                ep.artifacts = await self.media.render(ep.timeline, ep.id, ep.revision)
            ep.dirty_scenes = []
            if not ep.review_scenes:
                ep.checkpoint = "render_ready"
        elif job.stage == "scene_render":
            if ep.checkpoint != "scene_render_pending":
                return ep
            if not ep.pending_scene_id or not ep.timeline or not ep.script_approved or not ep.assets_approved:
                raise ValueError("Thiếu cảnh hoặc duyệt kịch bản/hình ảnh trước khi dựng")
            self.resolve_assets(ep, approved=True)
            refresh = [ep.pending_scene_id]
            needed = list(
                dict.fromkeys(refresh + [s.id for s in ep.timeline.scenes if s.id not in ep.scene_previews])
            )
            await self.media.render_scenes(
                ep.timeline,
                ep.id,
                ep.revision,
                scene_ids=needed,
                refresh_scene_ids=refresh,
                on_scene=lambda preview: self.save_scene_preview(ep, preview, job, owner, refresh),
            )
            ep.pending_scene_id = None
            ep.status, ep.checkpoint = Status.SCENE_REVIEW, "scenes_ready"
        elif job.stage == "assemble":
            if ep.checkpoint != "scenes_ready":
                return ep
            previews = self.scene_review.require_all(ep)
            self.resolve_assets(ep, approved=True)
            ep.artifacts = await self.media.assemble(ep.timeline, ep.id, ep.revision, previews)
            ep.checkpoint = "render_ready"
        elif job.stage == "qa":
            if not ep.timeline:
                raise ValueError("Thiếu timeline")
            report = await probe(self.config.data_dir / ep.artifacts["video"])
            issues = validate_media(
                report,
                sum(s.duration_frames / 30 for s in ep.timeline.scenes),
                width=ep.timeline.width,
                height=ep.timeline.height,
                duration_range=ep.duration_range,
            )
            issues += location_issues(ep.script, ep.timeline)
            if (
                not ep.duration_range[0]
                <= sum(s.duration_frames / 30 for s in ep.timeline.scenes)
                <= ep.duration_range[1]
            ):
                issues.append(
                    f"Thời lượng chưa đạt mục tiêu {ep.duration_range[0]:g}–{ep.duration_range[1]:g} giây"
                )
            images = (
                [self.config.data_dir / ep.artifacts["thumbnail"]] if self.db.capability("vision") else None
            )
            ai = await self.runtime.run(
                "quality",
                {
                    "duration_range": ep.duration_range,
                    "video_format": ep.video_format,
                    "animation_mode": ep.animation_mode,
                    "series": series.model_dump(),
                    "script": ep.script.model_dump(),
                    "timeline": ep.timeline.model_dump(),
                    "technical_issues": issues,
                    "visual_input_available": bool(images),
                },
                QAReport,
                ep.id,
                images=images,
            )
            ep.qa = QAReport(
                passed=not issues and ai.passed and not ai.issues,
                issues=issues + ai.issues,
                notes=ai.notes + ([] if images else ["QA ảnh tự động chưa bật; cần duyệt hình trực tiếp."]),
            )
            output = self.config.data_dir / ep.artifacts["video"]
            metadata = {
                "title": ep.script.title,
                "description": ep.script.description,
                "hashtags": ep.script.hashtags,
                "revision": ep.revision,
                "story_cast": [r.model_dump() for r in ep.script.cast],
                "qa": ep.qa.model_dump(),
                "voice_source": self.config.piper_model_revision,
                "voice_attribution": "VAIS-1000 Vietnamese corpus, CC BY 4.0; Piper voice rhasspy/piper-voices",
            }
            if ep.speech_mode in {"dialogue", "mixed"}:
                metadata.update(
                    voice_source="VieNeu-TTS v3 Turbo",
                    voice_attribution="VieNeu-TTS Apache-2.0; MOSS codec, upstream licenses apply",
                    voice_cast={id: v.model_dump() for id, v in ep.voice_cast.items()},
                    narrator_voice=ep.narrator_voice.model_dump() if ep.narrator_voice else None,
                )
            atomic_json(output.parent / "metadata.json", metadata)
            ep.artifacts["metadata"] = (
                (output.parent / "metadata.json").relative_to(self.config.data_dir).as_posix()
            )
            ep.status = Status.VIDEO_REVIEW if ep.qa.passed else Status.ATTENTION
            ep.checkpoint = "video_ready"
            if not ep.qa.passed:
                ep.error = "; ".join(ep.qa.issues) or "QA yêu cầu kiểm tra lại video"
                if ep.auto_repair and ep.auto_repair_attempts < 2:
                    ep.auto_repair_attempts += 1
                    ep.qa_feedback = ep.qa.model_copy(deep=True)
                    ep.qa_repair, ep.qa = None, None
                    ep.revision += 1
                    ep.status, ep.checkpoint, ep.error = Status.RUNNING, "qa_repair_pending", None
            else:
                ep.qa_feedback = None
        current = self.db.episode(ep.id)
        if current.status == Status.PAUSED:
            raise asyncio.CancelledError()
        self.db.save_episode(
            ep, expected_revision=job.revision, job_id=job.id if owner else None, owner=owner
        )
        self.db.event("episode.updated", {"status": ep.status, "stage": job.stage}, ep.id)
        return ep
