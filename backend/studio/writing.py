"""Script-first drafting on the existing durable episode queue; Creative only, no media."""

import json
import time

from pydantic import create_model, model_validator

from .assets import digest
from .db import Conflict
from .models import (
    EpisodeSpec,
    Screenplay,
    Script,
    ScriptScene,
    Series,
    Status,
    WritingLocation,
    WritingRole,
    WritingScene,
)
from .visual_styles import direction


def validate_ready(draft, mode, scene_ids=None):
    if not draft.title.strip():
        raise ValueError("Cần tên kịch bản trước khi chuyển bước")
    if not draft.roles or any(not r.name.strip() for r in draft.roles):
        raise ValueError("Cần ít nhất một vai có tên trước khi chuyển sang sản xuất")
    if len(draft.roles) > 8:
        raise ValueError("Bản sản xuất hiện hỗ trợ tối đa tám vai được thiết kế")
    for scene in draft.scenes:
        if scene_ids is not None and scene.id not in scene_ids:
            continue
        if not scene.visual.strip():
            raise ValueError(f"Cảnh {scene.id} còn thiếu mô tả hình ảnh")
        if mode == "mixed":
            if (
                scene.narration
                or scene.dialogue
                or not scene.speech
                or any(not t.text.strip() for t in scene.speech)
            ):
                raise ValueError(f"Cảnh {scene.id} cần chuỗi lời dẫn và thoại theo thứ tự")
        elif scene.speech:
            raise ValueError(f"Cảnh {scene.id}: chuỗi lời xen kẽ chỉ dùng cho chế độ kết hợp")
        elif mode == "narration":
            if not scene.narration.strip() or scene.dialogue:
                raise ValueError(f"Cảnh {scene.id} cần lời kể và không có lượt đối thoại")
        elif scene.narration.strip() or not scene.dialogue or any(not t.text.strip() for t in scene.dialogue):
            raise ValueError(f"Cảnh {scene.id} cần đối thoại và không có lời kể")
        if len({t.role_id for t in (scene.speech or scene.dialogue) if t.role_id is not None}) > 2:
            raise ValueError(f"Cảnh {scene.id} chỉ hỗ trợ tối đa hai người nói")


def compile_screenplay(draft, cast, mode):
    validate_ready(draft, mode)
    refs = {r.name.strip().casefold(): r.character for r in cast}
    if set(refs) != {r.name.strip().casefold() for r in draft.roles}:
        raise ValueError("Dàn vai sản xuất phải giữ đúng tên và đủ vai trong kịch bản đã chốt")
    roles = {r.id: refs[r.name.strip().casefold()] for r in draft.roles}
    return Script(
        title=draft.title,
        description=(draft.synopsis or draft.logline)[:1000],
        hashtags=[],
        cast=cast,
        scenes=[
            ScriptScene(
                id=s.id,
                location_id=s.location_id,
                visual=s.visual,
                narration=s.narration,
                dialogue=[dict(speaker_id=roles[t.role_id].id, text=t.text) for t in s.dialogue],
                speech=[
                    dict(speaker_id=roles[t.role_id].id if t.role_id else None, text=t.text) for t in s.speech
                ],
            )
            for s in draft.scenes
        ],
    )


def from_episode(ep):
    if ep.screenplay and (ep.writing_only or not ep.script):
        return ep.screenplay.model_copy(deep=True)
    if not ep.script:
        raise ValueError("Tập này chưa có kịch bản để đưa vào bàn viết")
    descriptions = {r.name.casefold(): r.description for r in ep.screenplay.roles} if ep.screenplay else {}
    roles = [
        WritingRole(id=r.character.id, name=r.name, description=descriptions.get(r.name.casefold(), ""))
        for r in ep.script.cast
    ]
    known = {r.id for r in roles}
    for s in ep.script.scenes:
        for t in s.speech or s.dialogue:
            if t.speaker_id is None:
                continue
            if t.speaker_id not in known:
                roles.append(WritingRole(id=t.speaker_id, name=t.speaker_id))
                known.add(t.speaker_id)
    locations, scenes = {}, []
    art = {s.id: s for s in ep.art.scenes} if ep.art else {}
    for s in ep.script.scenes:
        # No location guessing: legacy scenes group only by exact saved setting references.
        location = s.location_id or (
            "setting-"
            + digest(
                {
                    "background": art[s.id].background.model_dump(),
                    "environment": art[s.id].environment.model_dump() if art[s.id].environment else None,
                    "layers": [v.model_dump() for v in art[s.id].layers],
                }
            )[:16]
            if s.id in art
            else "legacy-" + s.id
        )
        previous = (
            next((place for place in ep.screenplay.locations if place.id == location), None)
            if ep.screenplay
            else None
        )
        locations.setdefault(
            location,
            previous.model_copy(deep=True)
            if previous
            else WritingLocation(id=location, name=f"Địa điểm {len(locations) + 1}"),
        )
        scenes.append(
            WritingScene(
                id=s.id,
                location_id=location,
                visual=s.visual,
                narration=s.narration,
                dialogue=[dict(role_id=t.speaker_id, text=t.text) for t in s.dialogue],
                speech=[dict(role_id=t.speaker_id, text=t.text) for t in s.speech],
            )
        )
    return Screenplay(
        title=ep.script.title,
        synopsis=ep.script.description,
        roles=roles,
        locations=list(locations.values()),
        scenes=scenes,
    )


class Writing:
    def __init__(self, cfg, db, pipeline):
        self.cfg, self.db, self.pipeline = cfg, db, pipeline

    def create(self, value):
        id = "writing-" + digest(value.request_key)[:24]
        signature = digest(value.model_dump())
        existing = self.db.capability("writing-create:" + id)
        if existing:
            if existing != signature:
                raise Conflict("Mã tạo kịch bản đã dùng cho yêu cầu khác")
            return self.db.episode(id)
        source = self.db.episode(value.source_episode_id) if value.source_episode_id else None
        draft = (
            from_episode(source)
            if source
            else Screenplay(
                title="Kịch bản chưa đặt tên",
                locations=[WritingLocation(id="place-1", name="Địa điểm đầu tiên")],
                scenes=[WritingScene(id="s01", location_id="place-1")],
            )
        )
        series = Series.model_validate(self.db.get("series", "main"))
        ep = EpisodeSpec(
            id=id,
            idea=value.idea,
            created_at=time.time(),
            writing_only=True,
            screenplay=draft,
            cast_mode="story",
            speech_mode=source.speech_mode if source else value.speech_mode,
            visual_style=series.visual_style,
            video_format=series.video_format,
            animation_mode=series.animation_mode,
            style_snapshot=direction(series.visual_style, series.style),
            show_captions=series.show_captions,
            review_scenes=series.review_scenes,
            duration_range=source.duration_range
            if source
            else (
                max(60, round(value.target_seconds * 0.9)),
                min(1800, round(value.target_seconds * 1.1)),
            ),
            checkpoint="writing_ready",
        )
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute(
                "SELECT body FROM capabilities WHERE name=?", ("writing-create:" + id,)
            ).fetchone()
            if old:
                if json.loads(old[0]) != signature:
                    raise Conflict("Mã tạo kịch bản đã dùng cho yêu cầu khác")
                return self.db.episode(id)
            c.execute("INSERT INTO documents VALUES('episodes',?,1,?)", (id, ep.model_dump_json()))
            c.execute("INSERT INTO capabilities VALUES(?,?)", ("writing-create:" + id, json.dumps(signature)))
        self.db.event("writing.created", {"id": id}, id)
        return ep

    def editable(self, id, revision):
        ep = self.db.episode(id)
        if ep.revision != revision:
            raise Conflict("Kịch bản đã thay đổi ở nơi khác; tải lại trước khi lưu")
        if not ep.writing_only:
            raise Conflict("Kịch bản đã chuyển sang sản xuất; tạo bản thảo mới để sửa")
        if ep.status == Status.RUNNING:
            raise Conflict("Tạm dừng lượt viết AI trước khi sửa bản thảo")
        return ep

    def save(self, id, value):
        ep = self.editable(id, value.expected_revision)
        if ep.screenplay == value.screenplay and (
            not value.speech_mode or value.speech_mode == ep.speech_mode
        ):
            return ep
        ep.screenplay, ep.screenplay_approved = value.screenplay, False
        if value.speech_mode:
            ep.speech_mode = value.speech_mode
        ep.revision += 1
        ep.status, ep.checkpoint, ep.error = Status.DRAFT, "writing_ready", None
        ep.writing_instruction = ep.writing_scene_id = None
        self.db.save_episode(ep, expected_revision=value.expected_revision)
        self.db.event("writing.saved", {"revision": ep.revision}, id)
        return ep

    def rewrite(self, id, value):
        current = self.db.episode(id)
        if (
            current.status == Status.RUNNING
            and current.revision == value.expected_revision + 1
            and (
                current.writing_instruction == value.instruction
                and current.writing_scene_id == value.scene_id
            )
        ):
            self.pipeline.schedule(current)
            return current  # Repeated click queues exactly one revision/job.
        ep = self.editable(id, value.expected_revision)
        if value.scene_id and value.scene_id not in {s.id for s in ep.screenplay.scenes}:
            raise ValueError("Cảnh cần sửa không thuộc kịch bản này")
        ep.revision += 1
        ep.writing_instruction, ep.writing_scene_id = value.instruction, value.scene_id
        ep.screenplay_approved = False
        ep.status, ep.checkpoint, ep.error = Status.RUNNING, "writing_pending", None
        self.db.save_episode(ep, expected_revision=value.expected_revision)
        self.pipeline.schedule(ep)
        return ep

    def promote(self, id, revision):
        current = self.db.episode(id)
        if current.screenplay_approved and not current.writing_only and current.revision == revision + 1:
            return current
        ep = self.editable(id, revision)
        validate_ready(ep.screenplay, ep.speech_mode)
        ep.revision += 1
        ep.writing_only, ep.screenplay_approved = False, True
        ep.writing_instruction = ep.writing_scene_id = None
        ep.script = None
        ep.cast_mode, ep.cast_approved = "story", False
        ep.prepared_cast, ep.voice_cast = [], {}
        if ep.speech_mode == "mixed":
            from .voices import Voices

            ep.narrator_voice = Voices(self.db, narrator=True).cast().get("narrator")
        ep.status, ep.checkpoint, ep.error = Status.DRAFT, "draft", None
        self.db.save_episode(ep, expected_revision=revision)
        self.db.event("writing.approved", {"revision": ep.revision}, id)
        # Explicit handoff saves a production-ready draft; existing Run controls start quota work.
        return ep

    async def execute(self, ep, runtime):
        if not ep.writing_only or ep.checkpoint != "writing_pending" or not ep.writing_instruction:
            return ep
        draft, scope = ep.screenplay, ep.writing_scene_id

        @model_validator(mode="after")
        def valid_result(result):
            candidate = (
                result
                if not scope
                else draft.model_copy(
                    deep=True,
                    update={
                        "scenes": [result if s.id == scope else s for s in draft.scenes],
                    },
                )
            )
            if scope and result.id != scope:
                raise ValueError("Chỉ được trả đúng ID cảnh đang sửa")
            candidate = Screenplay.model_validate(candidate.model_dump())
            validate_ready(candidate, ep.speech_mode, [scope] if scope else None)
            return result

        schema = create_model(
            "ScreenplayRevision",
            __base__=WritingScene if scope else Screenplay,
            __validators__={"valid_result": valid_result},
        )
        result = await runtime.run(
            "creative",
            {
                "idea": ep.idea,
                "screenplay": draft.model_dump(),
                "speech_mode": ep.speech_mode,
                "duration_range": ep.duration_range,
                "instruction": ep.writing_instruction,
                "scene_id": scope,
                "source_status": "Unapproved text draft; no artwork, voice or video generation",
            },
            schema,
            ep.id,
            skill_name="screenplay",
        )
        result = schema.model_validate(result.model_dump())
        ep.screenplay = (
            Screenplay.model_validate(result.model_dump())
            if not scope
            else Screenplay.model_validate(
                {
                    **draft.model_dump(),
                    "scenes": [
                        result.model_dump() if s.id == scope else s.model_dump() for s in draft.scenes
                    ],
                }
            )
        )
        ep.status, ep.checkpoint, ep.error = Status.DRAFT, "writing_ready", None
        ep.writing_instruction = ep.writing_scene_id = None
        return ep
