import copy
import json

import pytest
from pydantic import ValidationError

from studio.character_names import CharacterNames
from studio.db import Database
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    AudioSegment,
    DialogueTurn,
    PartRef,
    ProductionPlan,
    ProductionScene,
    QAReport,
    RenameCharacter,
    SceneEdit,
    Script,
    ScriptScene,
    Status,
    StoryRole,
    Timeline,
    VoiceAssignment,
)
from studio.pipeline import Pipeline
from studio.voices import Voices, voice_manifest


def story(dialogue=False):
    return Script(
        title="Tấm Cám — bản dữ liệu kiểm thử",
        description="Fixture phân vai, không phải video thật",
        hashtags=[],
        cast=[
            StoryRole(name="Tấm", character=PartRef(id="an")),
            StoryRole(name="Cám", character=PartRef(id="binh")),
        ],
        scenes=[
            ScriptScene(
                id=f"s{i}",
                location_id="park-day",
                visual="Tấm và Cám đứng trong công viên có sẵn.",
                narration="Tấm chăm chỉ, còn Cám đứng bên cạnh." if not dialogue else "",
                dialogue=[
                    DialogueTurn(speaker_id="an", text="Chị sẽ giúp em."),
                    DialogueTurn(speaker_id="binh", text="Em cảm ơn chị."),
                ]
                if dialogue
                else [],
            )
            for i in range(8)
        ],
    )


def prepare(db, dialogue=False):
    series = db.get("series", "main")
    series.update(
        voice_approved=True, artwork_approved=True, review_scenes=False, speech_mode="dialogue" if dialogue else "narration"
    )
    db.put("series", series)
    for collection in ("characters", "parts"):
        for value in db.list(collection, all_versions=True):
            value["approved"] = True
            db.put(collection, value, value["version"])
    if dialogue:
        for id, preset in zip(("an", "binh"), voice_manifest()["presets"]):
            voice = Voices(db).assign(id, VoiceAssignment(preset=preset["id"], expected_version=0))
            voice.approved = True  # Isolated test fixture; no production voice approval.
            db.put("character_voices", voice, voice.version)


class Runtime:
    def __init__(self, script):
        self.script, self.contexts = script, []

    async def run(self, role, context, schema, *args, **kwargs):
        self.contexts.append((role, copy.deepcopy(context)))
        if role == "creative":
            return self.script.model_copy(deep=True)
        if role == "art":
            return ArtPlan(
                scenes=[
                    ArtScene(
                        id=s["id"],
                        background=PartRef(id="bg-park"),
                        actors=[
                            Actor(character=r.character, x=x) for r, x in zip(self.script.cast, (0.32, 0.68))
                        ],
                    )
                    for s in context["script"]["scenes"]
                ]
            )
        if role == "production":
            return ProductionPlan(
                scenes=[
                    ProductionScene(id=s["id"], camera="static", transition="cut")
                    for s in context["script"]["scenes"]
                ]
            )
        return QAReport(passed=True, issues=[], notes=["Synthetic fixture"])


class Media:
    def __init__(self, config):
        self.config, self.spoken, self.rendered = config, [], None

    async def narrate(self, text):
        self.spoken.append(text)
        return [AudioSegment(text=text, path="artifacts/test.wav", duration=8, cache_key=text)]

    async def dialogue(self, scenes, cast):
        self.spoken.append(copy.deepcopy(cast))
        return {
            s.id: [
                AudioSegment(
                    text=t.text,
                    speaker_id=t.speaker_id,
                    voice=PartRef(id=t.speaker_id, version=cast[t.speaker_id].version),
                    path="artifacts/test.wav",
                    duration=4,
                    cache_key=t.text,
                )
                for t in s.dialogue
            ]
            for s in scenes
        }

    async def render(self, timeline, id, revision):
        self.rendered = timeline
        path = self.config.data_dir / "artifacts" / id / str(revision) / "video.mp4"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()  # No real rendering/QA or generated media in this fixture.
        return {"video": path.relative_to(self.config.data_dir).as_posix()}


@pytest.mark.parametrize("dialogue", [False, True])
@pytest.mark.asyncio
async def test_cast_is_saved_reviewed_and_carried_through_render_and_metadata(
    config, db, monkeypatch, dialogue
):
    prepare(db, dialogue)
    runtime, media = Runtime(story(dialogue)), Media(config)
    pipeline = Pipeline(config, db, runtime, media)
    library_before = {
        collection: db.list(collection, all_versions=True)
        for collection in ("characters", "parts", "character_voices", "character_names")
    }

    async def fake_probe(*args):
        return {}

    monkeypatch.setattr("studio.pipeline.probe", fake_probe)
    monkeypatch.setattr("studio.pipeline.validate_media", lambda *args, **kwargs: [])
    ep = pipeline.create("Kể truyện Tấm Cám và tự gán tên vai cho mẫu có sẵn")
    pipeline.action(ep.id, "run")
    for stage in ("creative", "art", "production", "render", "qa"):
        job = db.claim("test", 60)
        assert job.stage == stage
        ep = await pipeline.execute(job, "test")
        db.finish(job.id, "test")
        assert ep.script.cast == runtime.script.cast
        if stage == "creative":
            assert ep.status == Status.SCRIPT_REVIEW and not ep.script_approved and not ep.art
            assert Database(db.path).episode(ep.id).script.cast == runtime.script.cast
            pipeline.action(ep.id, "approve_script", expected_revision=ep.revision)
        elif ep.status == Status.RUNNING:
            pipeline.schedule(ep)
    assert ep.status == Status.VIDEO_REVIEW and not ep.video_approved
    assert media.rendered.story_cast == runtime.script.cast
    metadata = json.loads((config.data_dir / ep.artifacts["metadata"]).read_text(encoding="utf-8"))
    assert metadata["story_cast"] == [r.model_dump() for r in runtime.script.cast]
    art_context = next(context for role, context in runtime.contexts if role == "art")
    assert art_context["story_cast"] == art_context["script"]["cast"] == metadata["story_cast"]
    if dialogue:
        assert media.spoken[0] == ep.voice_cast
        assert all(a.voice.id == a.speaker_id for segments in ep.audio.values() for a in segments)
    else:
        assert all("Tấm" in text and "Cám" in text for text in media.spoken)
    assert {
        collection: db.list(collection, all_versions=True) for collection in library_before
    } == library_before


def test_roles_are_episode_local_and_survive_library_rename_and_scene_edits(config, db):
    pipeline = Pipeline(config, db, None, None)
    first, second = pipeline.create("Truyện đầu tiên"), pipeline.create("Một truyện khác")
    first.script, second.script = story(), story()
    second.script.cast[0].name = "Công chúa"
    db.save_episode(first)
    db.save_episode(second)
    CharacterNames(db).rename("an", RenameCharacter(name="Minh", expected_revision=0))
    edited = pipeline.edit_scene(first.id, "s0", SceneEdit(narration="Tấm nhìn Cám rồi mỉm cười."))
    assert edited.script.cast[0].name == Database(db.path).episode(first.id).script.cast[0].name == "Tấm"
    assert db.episode(second.id).script.cast[0].name == "Công chúa"
    assert CharacterNames(db).get("an").name == "Minh"


def test_ambiguous_roles_unknown_speakers_and_unreadable_names_are_rejected():
    value = story().model_dump()
    for cast in (
        [
            {"name": "Tấm", "character": {"id": "an", "version": 1}},
            {"name": " tấm ", "character": {"id": "binh", "version": 1}},
        ],
        [
            {"name": "Tấm", "character": {"id": "an", "version": 1}},
            {"name": "Cám", "character": {"id": "an", "version": 2}},
        ],
        [{"name": " \u00a0 ", "character": {"id": "an", "version": 1}}],
    ):
        with pytest.raises(ValidationError):
            Script.model_validate({**value, "cast": cast})
    value = story(True).model_dump()
    value["scenes"][0]["dialogue"][0]["speaker_id"] = "unassigned"
    with pytest.raises(ValidationError, match="Người nói"):
        Script.model_validate(value)


@pytest.mark.parametrize("invalid", ["unknown", "version", "archived"])
@pytest.mark.asyncio
async def test_invalid_character_assignments_fail_before_tts(config, db, invalid):
    prepare(db)
    value = story()
    if invalid == "unknown":
        value.cast[0].character.id = "missing"
    elif invalid == "version":
        value.cast[0].character.version = 99
    else:
        with db.connect() as c:
            c.execute("INSERT INTO archived_library VALUES('characters','an',1,'fixture')")
    media = Media(config)
    pipeline = Pipeline(config, db, Runtime(value), media)
    ep = pipeline.create("Bản thử vai không hợp lệ")
    pipeline.action(ep.id, "run")
    with pytest.raises((ValueError, KeyError)):
        await pipeline.execute(db.claim("test", 60), "test")
    assert not media.spoken


def test_storyboard_cannot_substitute_an_unassigned_artwork_version(config, db):
    value = db.get("characters", "an")
    value["version"] = 2
    db.put("characters", value, 2)
    pipeline = Pipeline(config, db, None, None)
    ep = pipeline.create("Giữ đúng mẫu đã phân vai")
    ep.script = story()
    ep.art = ArtPlan(
        scenes=[
            ArtScene(
                id=s.id,
                background=PartRef(id="bg-park"),
                actors=[Actor(character=PartRef(id="an", version=2))],
            )
            for s in ep.script.scenes
        ]
    )
    with pytest.raises(ValueError, match="phân vai"):
        pipeline.resolve_assets(ep, approved=False)


@pytest.mark.asyncio
async def test_retiming_cannot_silently_change_the_cast(config, db, monkeypatch):
    prepare(db)
    runtime, media = Runtime(story()), Media(config)
    original = runtime.run

    async def recast(role, context, *args, **kwargs):
        result = await original(role, context, *args, **kwargs)
        if "measured_seconds" in context:
            result.cast[0].name = "Tên bị thay"
        return result

    async def short_audio(text):
        return [AudioSegment(text=text, path="artifacts/test.wav", duration=1, cache_key=text)]

    monkeypatch.setattr(runtime, "run", recast)
    monkeypatch.setattr(media, "narrate", short_audio)
    pipeline = Pipeline(config, db, runtime, media)
    ep = pipeline.create("Điều chỉnh lời kể của truyện")
    pipeline.action(ep.id, "run")
    with pytest.raises(ValueError, match="không được đổi dàn vai"):
        await pipeline.execute(db.claim("test", 60), "test")
    assert not db.episode(ep.id).script_approved


def test_legacy_scripts_and_timelines_load_without_story_cast():
    value = story().model_dump()
    del value["cast"]
    assert Script.model_validate(value).cast == []
    assert Timeline(scenes=[], characters=[], parts=[]).story_cast == []
