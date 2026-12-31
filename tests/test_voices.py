import json
import wave
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from studio.api import create_app
from studio.assets import digest
from studio.db import Conflict, Database
from studio.media import Media, scene_timing
from studio.models import (
    AudioSegment,
    DialogueTurn,
    PartRef,
    SceneEdit,
    Script,
    ScriptScene,
    Status,
    VoiceAssignment,
)
from studio.pipeline import Pipeline
from studio.voices import Voices


def approve(voices, profile):
    """Isolated test-only listening proof; never touches a production database."""
    path = voices.db.path.parent / "artifacts/test-voice.wav"
    path.parent.mkdir(exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        writer.writeframes(b"\0\0" * 48000)
    voices.record_sample(
        profile, AudioSegment(text="test", path="artifacts/test-voice.wav", duration=1, cache_key="test")
    )
    return voices.approve(profile.id, profile.version)


def bind(voices, id="an", preset="Hải Đăng", expected=0):
    return voices.assign(id, VoiceAssignment(preset=preset, expected_version=expected))


def test_voice_versions_are_atomic_and_approval_is_for_exact_sample(db):
    voices = Voices(db)
    first = bind(voices)
    assert not first.approved and not voices.cast()
    with pytest.raises(ValueError, match="nghe mẫu"):
        voices.approve("an", 1)
    approve(voices, first)
    assert bind(voices, expected=1).approved  # Saving identical settings preserves approval.
    artwork = db.get("characters", "an")
    artwork["version"] = 2
    db.put("characters", artwork, 2)
    assert voices.cast()["an"].version == 1  # A new illustration never changes the voice version.
    second = bind(voices, preset="Adam bựa", expected=1)
    assert second.version == 2 and not second.approved and not voices.cast()
    assert voices.get("an", 1).approved and voices.get("an", 1).preset == "Hải Đăng"
    with pytest.raises(ValueError, match="nghe mẫu"):
        voices.approve("an", 2)
    with pytest.raises(Conflict):
        bind(voices, expected=1)

    def race(preset):
        try:
            return bind(voices, preset=preset, expected=2)
        except Conflict:
            return None

    with ThreadPoolExecutor(2) as pool:
        assert sum(v is not None for v in pool.map(race, ["Thiện Minh", "Quang Sơn"])) == 1


class DialogueMedia:
    def __init__(self):
        self.received = []

    async def dialogue(self, scenes, cast):
        self.received.append(cast)
        return {
            s.id: [
                AudioSegment(
                    text=t.text,
                    path="artifacts/test.wav",
                    duration=4,
                    cache_key=digest({"text": t.text, "voice": cast[t.speaker_id].model_dump()}),
                    speaker_id=t.speaker_id,
                    voice=PartRef(id=t.speaker_id, version=cast[t.speaker_id].version),
                )
                for t in s.dialogue
            ]
            for s in scenes
        }


class DialogueRuntime:
    async def run(self, role, context, schema, *args):
        assert role == "creative" and context["speech_mode"] == "dialogue"
        assert {c["id"] for c in context["library"]["characters"]} == {"an", "binh"}
        return Script(
            title="Đối thoại",
            description="Bản kiểm thử",
            hashtags=[],
            scenes=[
                ScriptScene(
                    id=f"s{i}",
                    location_id="conversation-day",
                    visual="Hai người trò chuyện",
                    dialogue=[
                        DialogueTurn(speaker_id="an", text=f"Câu hỏi số {i}."),
                        DialogueTurn(speaker_id="binh", text="Tớ biết rồi!"),
                    ],
                )
                for i in range(8)
            ],
        )


@pytest.mark.asyncio
async def test_episode_keeps_voice_snapshot_until_explicit_refresh(config, db):
    voices = Voices(db)
    approve(voices, bind(voices))
    approve(voices, bind(voices, "binh", "Trúc Ly"))
    series = db.get("series", "main")
    series.update(speech_mode="dialogue", artwork_approved=True)
    db.put("series", series)
    media = DialogueMedia()
    pipeline = Pipeline(config, db, DialogueRuntime(), media)
    ep = pipeline.create("Hai người cùng nhau mở một chiếc hộp")
    assert ep.voice_cast["an"].version == 1
    approve(voices, bind(voices, preset="Adam bựa", expected=1))
    pipeline.action(ep.id, "run")
    job = db.claim("test", 60)
    ep = await pipeline.execute(job)
    db.finish(job.id, "test")
    assert media.received[-1]["an"].preset == "Hải Đăng"
    assert ep.status == Status.SCRIPT_REVIEW and ep.duration == 64
    assert Database(db.path).episode(ep.id).voice_cast["an"].version == 1
    assert pipeline.create("Một tập mới sau khi đã đổi giọng").voice_cast["an"].version == 2
    ep.script_approved = ep.assets_approved = ep.video_approved = True
    ep.status = Status.APPROVED
    ep.artifacts = {"video": "artifacts/old/video.mp4"}
    db.save_episode(ep)
    changed = pipeline.action(ep.id, "refresh_voices")
    assert changed.revision == 2 and changed.voice_cast["an"].version == 2
    assert (
        changed.status == Status.DRAFT
        and not changed.script_approved
        and not changed.assets_approved
        and not changed.video_approved
    )
    assert not changed.artifacts and len(changed.dirty_scenes) == 8
    assert voices.get("an", 1).preset == "Hải Đăng"
    with pytest.raises(ValueError, match="chưa có giọng"):
        pipeline.edit_scene(
            ep.id, "s0", SceneEdit(dialogue=[DialogueTurn(speaker_id="missing", text="Sai người nói")])
        )
    assert db.episode(ep.id).revision == 2
    other = pipeline.create("Sửa hình ảnh và giọng cùng một lượt")
    other.script = Script(
        title="Bản sửa",
        description="",
        hashtags=[],
        scenes=[
            ScriptScene(id="s0", visual="An nói", dialogue=[DialogueTurn(speaker_id="an", text="Chào bạn!")]),
            ScriptScene(
                id="s1", visual="Bình nói", dialogue=[DialogueTurn(speaker_id="binh", text="Chào cậu!")]
            ),
        ],
    )
    other.dirty_scenes = ["s1"]
    db.save_episode(other)
    approve(voices, bind(voices, preset="Quang Sơn", expected=2))
    refreshed = pipeline.action(other.id, "refresh_voices")
    assert set(refreshed.dirty_scenes) == {"s0", "s1"}


def test_voice_api_rejects_invalid_preset_stale_updates_and_forged_approval(config, db):
    client = TestClient(create_app(config))
    assert (
        client.put("/api/characters/an/voice", json={"preset": "invented", "expected_version": 0}).status_code
        == 400
    )
    assert (
        client.put(
            "/api/characters/an/voice", json={"preset": "Hải Đăng", "expected_version": 0, "approved": True}
        ).status_code
        == 422
    )
    assert (
        client.put("/api/characters/an/voice", json={"preset": "Hải Đăng", "expected_version": 0}).status_code
        == 200
    )
    assert client.post("/api/character-voices/an/1/approve").status_code == 400
    assert (
        client.put("/api/characters/an/voice", json={"preset": "Adam bựa", "expected_version": 0}).status_code
        == 409
    )
    assert len(client.get("/api/character-voices").json()) == 1


@pytest.mark.asyncio
async def test_dialogue_audio_cache_reuses_turns_but_keeps_each_speaker(config, db, monkeypatch):
    voices = Voices(db)
    first, second = bind(voices), bind(voices, "binh", "Hải Đăng")
    cfg_python = config.data_dir / "fake-python"
    cfg_python.touch()
    config.vieneu_python = cfg_python
    calls = []

    async def synthesize(args, **kwargs):
        payload = json.loads(args[-1].read_text(encoding="utf-8"))
        calls.append(payload)
        for item in payload["items"]:
            with wave.open(item["path"], "wb") as writer:
                writer.setnchannels(1)
                writer.setsampwidth(2)
                writer.setframerate(48000)
                writer.writeframes(b"\x01\x10" * 48000)

    monkeypatch.setattr("studio.media.run_process", synthesize)
    media = Media(config, db)
    scene = ScriptScene(
        id="s1",
        visual="Nói chuyện",
        dialogue=[
            DialogueTurn(speaker_id="an", text="Chào bạn!"),
            DialogueTurn(speaker_id="binh", text="Chào bạn!"),
        ],
    )
    cast = {"an": first, "binh": second}
    audio = (await media.dialogue([scene], cast))["s1"]
    assert len(calls[0]["items"]) == 1  # Same preset/text shares audio, never speaker identity.
    assert [a.speaker_id for a in audio] == ["an", "binh"]
    assert [a.voice.id for a in audio] == ["an", "binh"]
    await Media(config, db).dialogue([scene], cast)
    assert len(calls) == 1
    updated = bind(voices, preset="Adam bựa", expected=1)
    await media.dialogue([scene], {"an": updated, "binh": second})
    assert len(calls) == 2 and len(calls[-1]["items"]) == 1
    cues, frames = scene_timing(audio)
    assert frames == 60 and [c.speaker_id for c in cues] == ["an", "binh"]


def test_dialogue_subtitles_fit_without_splitting_spoken_audio():
    text = "Một lượt thoại dài vẫn được đọc liền mạch, còn phụ đề chia thành từng cụm để vừa màn hình."
    cues, frames = scene_timing(
        [AudioSegment(text=text, path="sample.wav", duration=4.07, cache_key="test", speaker_id="an")]
    )
    assert len(cues) > 1 and all(c.speaker_id == "an" for c in cues)
    assert all(
        len(c.text.splitlines()) <= 2 and all(len(line) <= 30 for line in c.text.splitlines()) for c in cues
    )
    assert cues[0].start == 0 and cues[-1].end == frames / 30
    assert all(a.end == b.start for a, b in zip(cues, cues[1:]))
