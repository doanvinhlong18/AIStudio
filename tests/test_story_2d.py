import array
import hashlib
import io
import json
import wave
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from studio.artwork import Artwork
from studio.assets import digest, store_part
from studio.automatic_assets import AutomaticAssets
from studio.automatic_models import AutomaticAssetPlan
from studio.db import Conflict
from studio.image_engines import RouterImageEngine
from studio.media import Media, validate_media
from studio.models import (
    Actor, ArtPlan, ArtScene, ArtworkRequest, AssetPart, AudioSegment,
    CharacterDefinition, EpisodeSpec, PartRef, RasterImage, SceneEdit, ScenePlan, Script, ScriptScene,
    SpriteBinding, Status, Timeline,
)
from studio.performance import PerformancePreparation
from studio.pipeline import Pipeline
from studio.speech_motion import speech_windows
from studio.visual_styles import FLAT_2D


def save_sprite(config, db, id, mouth="unspecified", approved=False):
    out = io.BytesIO()
    Image.new("RGBA", (1000, 1000), (20, 30, 40, 160)).save(out, "PNG")
    sha = hashlib.sha256(out.getvalue()).hexdigest()
    target = config.data_dir / f"library/images/{sha}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(out.getvalue())
    part = AssetPart(id=id, name=id, kind="sprite", approved=approved,
                     anchor=(500, 950), image=RasterImage(path=f"library/images/{sha}.png", sha256=sha, width=1000, height=1000),
                     sprite=SpriteBinding(character=PartRef(id="an"), mouth=mouth))
    store_part(db, part)
    return PartRef(id=id)


def episode(config, db):
    ref = save_sprite(config, db, "source-pose", approved=True)
    ep = EpisodeSpec(id="story-fixture", idea="Isolated technical fixture", created_at=0,
                     status=Status.RUNNING, checkpoint="performance_pending", script_approved=True,
                     animation_mode="limited_2d", visual_style="flat_2d", style_snapshot=FLAT_2D,
                     script=Script(title="Fixture", description="", hashtags=[], scenes=[ScriptScene(id="s0", narration="Xin chào.", visual="Người dẫn chuyện")]),
                     art=ArtPlan(scenes=[ArtScene(id="s0", background=PartRef(id="bg-room"), actors=[Actor(character=PartRef(id="an"), sprite=ref, narrates=True)])]))
    db.save_episode(ep)
    return ep


class Drawings:
    """Isolated queue double: test images are never approved as production evidence."""
    def __init__(self, config, db, fail=False):
        self.config, self.db, self.fail = config, db, fail
        self.jobs, self.requests, self.retries = {}, [], []

    def get(self, id):
        return self.jobs[id]

    def enqueue(self, request, **kwargs):
        self.requests.append((request, kwargs))
        id = digest({"request_key": request.request_key})[:24]
        ref = save_sprite(self.config, self.db, request.asset_id, request.sprite.mouth)
        self.jobs[id] = SimpleNamespace(id=id, request=request, result=ref,
                                        state="failed" if self.fail else "completed", error="fixture failure")
        return self.jobs[id]

    def retry(self, id):
        self.retries.append(id)
        if not self.fail:
            self.jobs[id].state = "completed"


def test_settings_snapshot_and_legacy_defaults(config, db):
    series = db.get("series", "main")
    series.update(visual_style="flat_2d", video_format="landscape", animation_mode="limited_2d", target_seconds=900, show_captions=False)
    db.put("series", series)
    pipeline = Pipeline(config, db, None, None)
    ep = pipeline.create("Một câu chuyện mới")
    assert ep.duration_range == (810, 990)
    assert (ep.video_format, ep.animation_mode, ep.style_snapshot, ep.show_captions) == ("landscape", "limited_2d", FLAT_2D, False)
    series.update(visual_style="sticker", video_format="portrait", target_seconds=75)
    db.put("series", series)
    assert db.episode(ep.id).style_snapshot == FLAT_2D
    old = EpisodeSpec(id="old", idea="Một bản cũ", created_at=0)
    assert (old.video_format, old.animation_mode, old.duration_range, old.style_snapshot) == ("portrait", "still", (60, 90), "")


@pytest.mark.asyncio
async def test_performance_reuses_exact_pose_and_requires_image_approval(config, db):
    ep = episode(config, db)
    drawings = Drawings(config, db)
    service = PerformancePreparation(config, db, None, artwork=drawings)
    await service.build(ep)
    assert len(drawings.requests) == 2
    for request, kwargs in drawings.requests:
        assert request.reference == ep.art.scenes[0].actors[0].sprite
        assert request.sprite.character == PartRef(id="an")
        assert kwargs["style_override"] == FLAT_2D
        assert not db.get("parts", request.asset_id)["approved"]
    await PerformancePreparation(config, db, None, artwork=drawings).build(ep)
    assert len(drawings.requests) == 2  # Restart does not send more image requests.
    pipeline = Pipeline(config, db, None, None)
    parts, _ = pipeline.resolve_assets(ep, approved=False)
    assert {p["sprite"]["mouth"] for p in parts if p.get("sprite")} == {"unspecified", "closed", "open"}
    # Approve unrelated legacy fixture assets, leaving both new drawings pending.
    for collection in ("characters", "parts"):
        for value in db.list(collection):
            if not value["id"].startswith("performance-"):
                value["approved"] = True
                db.put(collection, value, value["version"])
    with pytest.raises(ValueError, match="Chưa duyệt"):
        pipeline.resolve_assets(ep, approved=True)
    ep.status, ep.assets_approved = Status.PAUSED, False
    db.save_episode(ep)
    edited = pipeline.edit_scene(ep.id, "s0", SceneEdit(sprite=PartRef(id="source-pose")))
    assert edited.status == Status.DRAFT and edited.checkpoint == "performance_pending"
    assert edited.art.scenes[0].actors[0].talking_sprite is None
    assert not edited.assets_approved


@pytest.mark.asyncio
async def test_failed_mouth_images_need_explicit_retry_and_no_restart_replay(config, db):
    ep = episode(config, db)
    drawings = Drawings(config, db, fail=True)
    service = PerformancePreparation(config, db, None, artwork=drawings)
    with pytest.raises(ValueError, match="Chưa tạo xong"):
        await service.build(ep)
    with pytest.raises(ValueError):
        await service.build(ep)
    assert not drawings.retries
    ep.performance_retry = True
    ep.revision += 1
    db.save_episode(ep)
    with pytest.raises(ValueError):
        await service.build(ep)
    assert len(drawings.retries) == 2
    with pytest.raises(ValueError):
        await service.build(ep)
    assert len(drawings.retries) == 2
    ep.status = Status.PAUSED
    db.save_episode(ep)
    with pytest.raises(Conflict):
        await service.build(ep)


@pytest.mark.asyncio
async def test_performance_pipeline_stops_at_review_and_does_not_rewind_completed_work(config, db, monkeypatch):
    ep = episode(config, db)
    drawings = Drawings(config, db)
    service = PerformancePreparation(config, db, None, artwork=drawings)
    monkeypatch.setattr("studio.performance.PerformancePreparation", lambda *args: service)
    pipeline = Pipeline(config, db, None, None)
    job = SimpleNamespace(stage="performance", episode_id=ep.id, revision=ep.revision)
    result = await pipeline.execute(job)
    assert result.status == Status.ASSET_REVIEW and result.checkpoint == "art_ready"
    assert not result.assets_approved
    assert len(drawings.requests) == 2
    result.checkpoint, result.status = "production_ready", Status.RUNNING
    db.save_episode(result)
    restarted = await pipeline.execute(job)
    assert restarted.checkpoint == "production_ready" and len(drawings.requests) == 2


def test_automatic_assets_cannot_shorten_a_long_episode_to_legacy_duration(config, db):
    ep = episode(config, db)
    ep.duration_range, ep.duration = (810, 990), 900
    service = AutomaticAssets(config, db, None)
    service.resume(ep, AutomaticAssetPlan(environments=[], duration_range=(75, 85)))
    assert ep.duration_range == (810, 990) and not ep.timing_repair_requested


def save_wav(config, name, active=True):
    target = config.data_dir / "artifacts" / name
    samples = array.array("h", [0] * 2400 + ([1000, -1000] * 2400 if active else [0] * 4800) + [0] * 2400)
    with wave.open(str(target), "wb") as writer:
        writer.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        writer.writeframes(samples.tobytes())
    return target.relative_to(config.data_dir).as_posix()


def test_speech_activity_preserves_silence_speakers_and_frame_offsets(config):
    path = save_wav(config, "voice.wav")
    silent = save_wav(config, "silent.wav", active=False)
    segments = [AudioSegment(text="fixture", path=p, duration=1.2, cache_key=str(i), speaker_id=s)
                for i, (p, s) in enumerate([(path, "an"), (silent, None), (path, "binh")])]
    windows = speech_windows(segments, config.data_dir)
    assert len(windows) == 2
    assert [v.speaker_id for v in windows] == ["an", "binh"]
    assert windows[0].start == pytest.approx(0.3)
    assert windows[0].end == pytest.approx(0.9)
    assert windows[1].start == pytest.approx(2.7)
    segments[0].path = "../outside.wav"
    with pytest.raises(ValueError, match="artifacts"):
        speech_windows(segments, config.data_dir)


@pytest.mark.asyncio
async def test_flat_prompts_and_real_router_request_dimensions(config, db):
    art = Artwork(config, db, None)
    base = dict(request_key="story-fixture-001", asset_id="flat-background", name="Nền kiểm thử",
                prompt="Một ngôi nhà làng Việt", visual_style="flat_2d", tags=["environment"], image_format="landscape")
    prompt = art.prompt(ArtworkRequest(kind="background", **base), FLAT_2D)
    assert "horizontal 16:9" in prompt and "83 percent" in prompt
    assert "Original semi-realistic" not in prompt
    prop = art.prompt(ArtworkRequest(kind="prop", **base), FLAT_2D)
    assert "Dark ink outline" in prop and "Semi-realistic environment prop" not in prop
    sent = []
    def respond(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, content=b"fixture-raster", headers={"Content-Type": "image/png"})
    engine = RouterImageEngine(config, client_factory=lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(respond), **kw))
    await engine.generate(prompt, "fixture-model", "background-landscape", None, config.data_dir)
    assert sent[0]["size"] == "2048x1152"


def test_landscape_qa_checks_expected_shape_and_long_duration():
    report = {"streams": [{"codec_type": "video", "width": 1920, "height": 1080, "codec_name": "h264", "pix_fmt": "yuv420p", "r_frame_rate": "30/1"},
                           {"codec_type": "audio", "codec_name": "aac", "sample_rate": "48000"}], "format": {"duration": "900.0"}}
    assert not validate_media(report, 900, width=1920, height=1080, duration_range=(810, 990))
    assert validate_media(report, 900)  # Legacy portrait/default duration remain strict.


@pytest.mark.asyncio
async def test_render_cache_separates_shape_animation_and_captions(config, db, monkeypatch):
    renders = []
    async def render_process(args, **kwargs):
        if args[0] == "node":
            target = args[3]
            if "video" in args:
                renders.append(target)
        else:
            target = args[-1]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"isolated mock output")
        return ""
    monkeypatch.setattr("studio.media.run_process", render_process)
    scene = ScenePlan(id="s0", background=PartRef(id="bg-room"), actors=[Actor(character=PartRef(id="an"))], duration_frames=30, audio=[], cues=[])
    timeline = Timeline(scenes=[scene], characters=[CharacterDefinition.model_validate(db.get("characters", "an"))], parts=[AssetPart.model_validate(db.get("parts", "bg-room"))])
    media = Media(config, db)
    await media.render(timeline, "fixture", 1)
    timeline.width, timeline.height = 1920, 1080
    await media.render(timeline, "fixture", 2)
    await media.render(timeline, "fixture", 3)
    assert len(renders) == 2 and renders[0] != renders[1]
    timeline.show_captions = False
    await media.render(timeline, "fixture", 4)
    timeline.animation_mode = "limited_2d"
    await media.render(timeline, "fixture", 5)
    assert len(renders) == 4 and len(set(renders)) == 4
