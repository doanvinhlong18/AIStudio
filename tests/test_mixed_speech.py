import json
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from studio.api import create_app
from studio.media import Media, scene_timing
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    AudioSegment,
    CharacterVoice,
    EpisodeSpec,
    PartRef,
    Screenplay,
    Script,
    ScriptScene,
    Status,
    StoryRole,
    VoiceAssignment,
)
from studio.performance import PerformancePreparation
from studio.pipeline import Pipeline
from studio.speech import NARRATOR_KEY, audio_beats, dialogue_turns
from studio.voices import Voices, engine_spec
from studio.writing import compile_screenplay, from_episode


def scene():
    return ScriptScene(
        id="s1",
        location_id="yard-day",
        visual="Ông lão bước vào sau lời giới thiệu rồi trả lời.",
        speech=[
            dict(speaker_id=None, text="Lúc ấy, ông lão đến bên hai người."),
            dict(speaker_id="an", text="Cháu chào ông ạ."),
            dict(speaker_id=None, text="Ông dừng lại, mỉm cười."),
            dict(speaker_id="binh", text="Ông nghe câu chuyện rồi."),
        ],
    )


def profile(id, preset):
    return CharacterVoice(id=id, version=1, preset=preset, engine=engine_spec(), approved=True)


def approve_fixture(voices, value):
    # Only this isolated temporary DB gets synthetic approval evidence.
    path = voices.db.path.parent / "artifacts/narrator-fixture.wav"
    path.parent.mkdir(exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        writer.writeframes(b"\0\0" * 4800)
    voices.record_sample(
        value,
        AudioSegment(
            text="Fixture",
            path=path.relative_to(voices.db.path.parent).as_posix(),
            duration=0.1,
            cache_key="fixture",
        ),
    )
    return voices.approve(value.id, value.version)


def test_ordered_script_keeps_narrator_outside_cast_and_rejects_competing_sources():
    s = scene()
    assert [t.speaker_id for t in s.speech] == [None, "an", None, "binh"]
    assert [t.speaker_id for t in dialogue_turns(s)] == ["an", "binh"]
    cast = [
        StoryRole(name="Cô bé", character=PartRef(id="an")),
        StoryRole(name="Ông lão", character=PartRef(id="binh")),
    ]
    assert Script(title="Lời chào", description="", hashtags=[], cast=cast, scenes=[s]).cast == cast
    with pytest.raises(ValidationError):
        ScriptScene.model_validate({**s.model_dump(), "narration": "Nguồn lời thứ hai."})
    wrong = s.model_dump()
    wrong["speech"][1]["speaker_id"] = "unknown"
    with pytest.raises(ValidationError):
        Script(title="Fixture", description="", hashtags=[], cast=cast, scenes=[wrong])


@pytest.mark.asyncio
async def test_mixed_tts_routes_exact_voices_orders_and_reuses_audio(config, db, monkeypatch):
    config.vieneu_python = config.data_dir / "fixture-python.exe"
    config.vieneu_python.touch()
    calls = []

    async def synth(args, **kwargs):
        payload = json.loads(Path(args[-1]).read_text(encoding="utf-8"))
        calls.append(payload)
        for item in payload["items"]:
            with wave.open(item["path"], "wb") as writer:
                writer.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
                writer.writeframes(b"\0\0" * 48000)
        return ""

    monkeypatch.setattr("studio.media.run_process", synth)
    narrator = profile("narrator", "Thiện Minh")
    cast = {"an": profile("an", "Hải Đăng"), "binh": profile("binh", "Quốc Tuấn")}
    media = Media(config, db)
    audio = (await media.mixed([scene()], cast, narrator))["s1"]
    again = (await media.mixed([scene()], cast, narrator))["s1"]
    assert len(calls) == 1 and [a.cache_key for a in audio] == [a.cache_key for a in again]
    assert [a.speaker_id for a in audio] == [None, "an", None, "binh"]
    assert [a.voice.id for a in audio] == ["narrator", "an", "narrator", "binh"]
    assert [i["preset"] for i in calls[0]["items"]] == ["Thiện Minh", "Hải Đăng", "Thiện Minh", "Quốc Tuấn"]
    assert [a.text for a in audio] == [t.text for t in scene().speech]
    cues, frames = scene_timing(audio)
    assert frames == 120 and [c.speaker_id for c in cues] == [None, "an", None, "binh"]
    assert [b["start"] for b in audio_beats(audio)] == [0, 1, 2, 3]
    with pytest.raises(ValueError, match="giọng dẫn"):
        await media.mixed([scene()], cast, None)
    assert NARRATOR_KEY not in cast


def test_narrator_voice_is_separate_versioned_and_requires_its_own_listening(db):
    actors, narrator = Voices(db), Voices(db, narrator=True)
    first = narrator.assign("narrator", VoiceAssignment(preset="Thiện Minh", expected_version=0))
    assert (
        not first.approved
        and not actors.list()
        and all(c["id"] != "narrator" for c in db.list("characters", all_versions=True))
    )
    with pytest.raises(ValueError):
        narrator.approve("narrator", 1)
    locked = approve_fixture(narrator, first)
    assert narrator.cast()["narrator"] == locked and not actors.cast()
    next_voice = narrator.assign("narrator", VoiceAssignment(preset="Thiền Tâm Đức", expected_version=1))
    assert next_voice.version == 2 and not next_voice.approved and not narrator.cast()
    assert narrator.get("narrator", 1).approved


def test_new_episode_snapshots_narrator_and_never_silently_changes_it(config, db):
    series = db.get("series", "main")
    series.update(speech_mode="mixed", artwork_approved=True)
    db.put("series", series)
    voices = Voices(db)
    for id, preset in (("an", "Hải Đăng"), ("binh", "Quốc Tuấn")):
        approve_fixture(voices, voices.assign(id, VoiceAssignment(preset=preset, expected_version=0)))
    narration = Voices(db, narrator=True)
    first = approve_fixture(
        narration, narration.assign("narrator", VoiceAssignment(preset="Thiện Minh", expected_version=0))
    )
    pipeline = Pipeline(config, db, None, None)
    ep = pipeline.create("Hai người bạn trò chuyện bên sân làng")
    assert ep.narrator_voice == first and ep.voice_cast.keys() == {"an", "binh"}
    narration.assign("narrator", VoiceAssignment(preset="Thiền Tâm Đức", expected_version=1))
    assert db.episode(ep.id).narrator_voice == first
    assert pipeline.action(ep.id, "run", expected_revision=ep.revision).status == Status.RUNNING
    other = pipeline.create("Một tập mới cần nghe duyệt giọng mới")
    with pytest.raises(ValueError, match="giọng người dẫn"):
        pipeline.action(other.id, "run", expected_revision=other.revision)


def test_writer_compiles_and_imports_mixed_turns_without_adding_narrator_role():
    draft = Screenplay(
        title="Lời chào",
        roles=[dict(id="girl", name="Cô bé"), dict(id="old", name="Ông lão")],
        locations=[dict(id="yard", name="Sân làng")],
        scenes=[
            dict(
                id="s1",
                location_id="yard",
                visual="Ông lão đến sau lời dẫn.",
                speech=[
                    dict(role_id=None, text="Lúc ấy, ông lão đi tới."),
                    dict(role_id="girl", text="Cháu chào ông."),
                    dict(role_id="old", text="Ông chào cháu."),
                ],
            )
        ],
    )
    cast = [
        StoryRole(name="Ông lão", character=PartRef(id="binh")),
        StoryRole(name="Cô bé", character=PartRef(id="an")),
    ]
    compiled = compile_screenplay(draft, cast, "mixed")
    assert [t.speaker_id for t in compiled.scenes[0].speech] == [None, "an", "binh"]
    assert not compiled.scenes[0].narration and not compiled.scenes[0].dialogue
    restored = from_episode(
        EpisodeSpec(id="fixture", idea="Fixture", created_at=0, script=compiled, speech_mode="mixed")
    )
    assert len(restored.roles) == 2 and [t.role_id for t in restored.scenes[0].speech] == [None, "an", "binh"]


@pytest.mark.asyncio
async def test_narrator_only_illustration_does_not_generate_actor_mouths(config, db):
    s = ScriptScene(
        id="s1",
        visual="Nhân vật nghe tiếng chim.",
        speech=[dict(speaker_id=None, text="Buổi sáng bình yên trên sân làng.")],
    )
    ep = EpisodeSpec(
        id="narration-illustration",
        idea="Fixture",
        created_at=0,
        status=Status.RUNNING,
        speech_mode="mixed",
        script=Script(title="Fixture", description="", hashtags=[], scenes=[s]),
        art=ArtPlan(
            scenes=[
                ArtScene(
                    id="s1",
                    background=PartRef(id="bg-park"),
                    actors=[Actor(character=PartRef(id="an"), narrates=True)],
                )
            ]
        ),
    )
    db.save_episode(ep)

    class Artwork:
        def enqueue(self, *args, **kwargs):
            raise AssertionError("Narrator has no actor mouth")

    result = await PerformancePreparation(config, db, None, Artwork()).build(ep)
    assert result.art.scenes[0].actors[0].talking_sprite is None


def test_narrator_api_cannot_approve_without_correct_voice_sample(config):
    client = TestClient(create_app(config))
    result = client.put("/api/narrator-voice", json=dict(preset="Thiện Minh", expected_version=0))
    assert result.status_code == 200
    assert client.post("/api/narrator-voice/1/approve", json={}).status_code == 400
    assert client.get("/api/narrator-voice").json()["sample"] is None
    assert client.get("/api/character-voices").json() == []
