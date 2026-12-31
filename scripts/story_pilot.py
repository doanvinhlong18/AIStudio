"""Create a short original draft using real model assets, without production approvals."""

import asyncio
import argparse
import json
import shutil
import time
import uuid

from studio.artwork import Artwork
from studio.assets import catalog, digest
from studio.db import Database
from studio.image_engines import image_engine
from studio.media import Media, atomic_json, probe, scene_timing, validate_media
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    ArtworkRequest,
    AssetPart,
    CharacterDefinition,
    CharacterVoice,
    EpisodeSpec,
    PartRef,
    ScenePlan,
    ScriptScene,
    SpeechTurn,
    Status,
    Timeline,
)
from studio.performance import PerformancePreparation
from studio.runtime import CodexRuntime
from studio.settings import ROOT, settings
from studio.speech_motion import speech_windows
from studio.story_cast import StoryCastPreparation
from studio.visual_styles import FLAT_2D
from studio.r2 import sha256_file
from studio.continuity import bind_locations, location_issues
from studio.voices import Voices, engine_spec


def preview_timing(audio, fps=30):
    cues, frames = scene_timing(audio, fps)
    # Two frames of settling time; never stretch a short reply to a fixed scene length.
    return cues, frames + max(1, round(fps / 15))


def publish_draft_cast(cfg, prod_cfg, source_db, target_db, ep, output, interaction=False):
    """Expose generated drafts in the real review UI without granting any approval."""
    token = "story-2d-interaction-pilot" if interaction else "story-2d-pilot"
    fingerprint = sha256_file(output)[:16]
    preview = prod_cfg.data_dir / f"artifacts/{token}/{fingerprint}/film.mp4"
    try:
        existing = target_db.episode(token)
        if interaction and existing.status == Status.ASSET_REVIEW and not existing.cast_approved:
            relative = preview.relative_to(prod_cfg.data_dir).as_posix()
            if existing.cast_preview != relative:
                preview.parent.mkdir(parents=True, exist_ok=True)
                if not preview.exists():
                    shutil.copyfile(output, preview)
                previous_revision = existing.revision
                existing.revision += 1
                existing.cast_preview = relative
                existing.speech_mode = ep.speech_mode
                existing.narrator_voice = ep.narrator_voice
                target_db.save_episode(existing, expected_revision=previous_revision)
                target_db.event("story_cast.preview_ready", {"episode": token}, token)
        return token
    except KeyError:
        pass

    def copy(relative):
        src = (cfg.data_dir / relative).resolve()
        dst = (prod_cfg.data_dir / relative).resolve()
        if not src.is_relative_to(cfg.data_dir.resolve()) or not dst.is_relative_to(
            prod_cfg.data_dir.resolve()
        ):
            raise ValueError("Đường dẫn mẫu không hợp lệ")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists():
            partial = dst.with_name(dst.name + ".pilot-partial")
            shutil.copyfile(src, partial)
            partial.replace(dst)
        return dst

    for role in ep.prepared_cast:
        char = CharacterDefinition.model_validate(
            source_db.get("characters", role.character.id, role.character.version)
        )
        part = AssetPart.model_validate(source_db.get("parts", char.base_sprite.id, char.base_sprite.version))
        copy(part.image.path)
        char.approved = part.approved = False
        for collection, item in [("parts", part), ("characters", char)]:
            try:
                target_db.get(collection, item.id, item.version)
            except KeyError:
                target_db.put(collection, item, item.version)
        voice = ep.voice_cast.get(char.id)
        if voice:
            voice.approved = False
            try:
                target_db.get("character_voices", voice.id, voice.version)
            except KeyError:
                target_db.put("character_voices", voice, voice.version)
            sample = ep.story_voice_samples[char.id]
            copy(sample.path)
            proof = source_db.capability(f"character_voice_sample:{char.id}:{voice.version}")
            target_db.capability(f"character_voice_sample:{char.id}:{voice.version}", proof)
    preview.parent.mkdir(parents=True, exist_ok=True)
    if not preview.exists():
        shutil.copyfile(output, preview)
    draft = ep.model_copy(deep=True)
    draft.id = token
    if interaction:
        draft.cast_blueprint.title = "Mẫu tương tác 2D: Nhìn và nói với bạn diễn"
    draft.status = Status.ASSET_REVIEW
    draft.checkpoint = "story_cast_ready"
    draft.script = draft.art = draft.production = draft.timeline = draft.qa = None
    draft.artifacts = {}
    draft.audio = {}
    draft.scene_previews = {}
    draft.duration = 0
    draft.cast_approved = draft.script_approved = draft.assets_approved = draft.video_approved = False
    draft.cast_preview = preview.relative_to(prod_cfg.data_dir).as_posix()
    target_db.save_episode(draft)
    target_db.event("story_cast.preview_ready", {"episode": token}, token)
    return token


async def main(interaction=False):
    source = settings()
    cfg = source.model_copy(update={"data_dir": ROOT / ".runtime/story-pilot", "r2_auto_upload": False})
    cfg.prepare()
    db = Database(cfg.data_dir / "pilot.sqlite3")
    prod = Database(source.data_dir / "studio.sqlite3")
    if not db.list("series"):
        series = prod.get("series", "main")
        series.update(
            cast_mode="story",
            visual_style="flat_2d",
            video_format="landscape",
            animation_mode="limited_2d",
            speech_mode="dialogue",
        )
        db.put("series", series)
    db.capability("vision", prod.capability("vision") or False)
    runtime, media = CodexRuntime(cfg, db), Media(cfg, db)
    art = Artwork(cfg, db, runtime)
    capability = await image_engine(cfg).probe()
    if not capability.get("available"):
        raise ValueError(capability.get("reason", "Chưa xác minh được engine ảnh"))
    owner = uuid.uuid4().hex
    if not db.acquire_worker(owner):
        raise ValueError("Mẫu đang được tạo ở tiến trình khác; không gửi trùng ảnh")
    try:
        ep = db.episode("story-pilot")
    except KeyError:
        ep = EpisodeSpec(
            id="story-pilot",
            idea="Thiết kế đúng BA vai cho mẫu cổ tích Việt Nam cách điệu: Thạch Sanh (nam tiều phu trẻ, khỏe, áo vải thô), Công chúa (nữ trẻ, hiền, áo cung đình xưa), Nhà vua (nam lớn tuổi, râu bạc, triều phục vàng và mũ vua). Cùng nét viền đen, màu phẳng và tỷ lệ đầu lớn. Bối cảnh là sân làng và sân cung điện. Đây là một đoạn truyện gốc minh họa lòng tốt: Thạch Sanh mang giỏ quả tặng làng rồi được công chúa và nhà vua cảm ơn. Không sao chép tạo hình hay lời thoại kênh tham khảo. Chỉ ba vai kể trên. Đề xuất giọng nam nữ tự nhiên để nghe duyệt; không cần nhạc.",
            created_at=time.time(),
            cast_mode="story",
            status=Status.RUNNING,
            checkpoint="story_cast_pending",
            visual_style="flat_2d",
            style_snapshot=FLAT_2D,
            video_format="landscape",
            animation_mode="limited_2d",
            speech_mode="dialogue",
        )
        db.save_episode(ep)
    stopping = asyncio.Event()

    async def drain():
        while not stopping.is_set():
            if not db.acquire_worker(owner):
                raise ValueError("Mẫu đã chuyển sang worker khác")
            job = art.claim(owner)
            if not job:
                await asyncio.sleep(1)
                continue
            print(json.dumps({"image": job.request.name, "state": "running"}, ensure_ascii=False), flush=True)
            task = asyncio.create_task(art.execute(job, owner))
            try:
                while not task.done():
                    await asyncio.wait([task], timeout=2)
                    db.acquire_worker(owner)
                    art.heartbeat(job.id, owner)
                await task
                print(
                    json.dumps({"image": job.request.name, "state": "completed"}, ensure_ascii=False),
                    flush=True,
                )
            except Exception as exc:
                art.fail(job.id, owner, runtime.redact(str(exc)))
                print(
                    json.dumps({"image": job.request.name, "state": "failed"}, ensure_ascii=False), flush=True
                )

    worker = asyncio.create_task(drain())
    try:
        if ep.checkpoint != "story_cast_ready":
            ep.status = Status.RUNNING
            db.save_episode(ep)
            ep = await StoryCastPreparation(cfg, db, runtime, media, art).build(
                ep,
                {
                    "idea": ep.idea,
                    "library": catalog(db),
                    "series": db.get("series", "main"),
                    "speech_mode": "dialogue",
                    "style": FLAT_2D,
                },
            )
            db.save_episode(ep)
        roles = {r.name: r.character for r in ep.prepared_cast}
        if not {"Thạch Sanh", "Công chúa", "Nhà vua"}.issubset(roles):
            raise ValueError("Mẫu cần đủ đúng ba vai đã yêu cầu; chưa dựng hình thay thế")
        backgrounds = []
        for key, brief in [
            (
                "village",
                "Sân một làng quê cổ tích Việt Nam, nhà mái ngói thấp, hàng tre và lối đất sạch, nắng dịu.",
            ),
        ]:
            request = ArtworkRequest(
                request_key="pilot-" + key + "-v1",
                asset_id="pilot-" + key,
                name=brief[:90],
                kind="background",
                image_format="landscape",
                visual_style="flat_2d",
                prompt=brief
                + " "
                + ep.cast_blueprint.world
                + " Palette: "
                + ep.cast_blueprint.palette
                + ". Rõ khoảng sân cho ba nhân vật, đường chân ở 83% chiều cao, không có người hay chữ.",
            )
            id = digest({"request_key": request.request_key})[:24]
            try:
                job = art.get(id)
            except KeyError:
                job = art.enqueue(request, style_override=FLAT_2D)
            while job.state != "completed":
                if job.state == "failed":
                    raise ValueError("Ảnh nền mẫu chưa hoàn tất: " + str(job.error))
                await asyncio.sleep(1)
                job = art.get(id)
            backgrounds.append(job.result)
        script = [
            ScriptScene(
                id="p1",
                location_id="village-courtyard-day",
                visual="Thạch Sanh gặp công chúa ở sân làng",
                dialogue=[
                    {
                        "speaker_id": roles["Thạch Sanh"].id,
                        "text": "Giỏ quả này tôi vừa hái trong rừng. Xin gửi bà con trong làng, để mọi người cùng có phần nhé.",
                    }
                ],
            ),
            ScriptScene(
                id="p2",
                location_id="village-courtyard-day",
                visual="Công chúa đáp lời Thạch Sanh ngay tại sân làng, cùng cuộc trò chuyện",
                dialogue=[
                    {
                        "speaker_id": roles["Công chúa"].id,
                        "text": "Chàng đã đi cả một quãng đường xa mà vẫn nghĩ cho mọi người. Ta thay bà con cảm ơn tấm lòng ấy.",
                    }
                ],
            ),
            ScriptScene(
                id="p3",
                location_id="village-courtyard-day",
                visual="Nhà vua tham gia cuộc trò chuyện với công chúa và Thạch Sanh tại cùng sân làng",
                dialogue=[
                    {
                        "speaker_id": roles["Nhà vua"].id,
                        "text": "Một giỏ quả tuy nhỏ, nhưng lòng tốt thì lớn. Hôm nay, chúng ta hãy cùng chia sẻ niềm vui với cả ngôi làng.",
                    }
                ],
            ),
        ]
        narrator = None
        if interaction:
            narrator = next(iter(Voices(prod, narrator=True).list()), None) or CharacterVoice(
                id="narrator",
                version=1,
                preset="Thiện Minh",
                engine=engine_spec(),
                approved=False,
            )
            leads = {
                "p1": "Sáng hôm ấy, Thạch Sanh mang giỏ quả vừa hái được đến chia cho bà con. Thấy chàng đứng dưới bóng đa, công chúa dừng lại hỏi chuyện.",
                "p3": "Đúng lúc ấy, nhà vua vừa đi thăm làng trở về. Nghe công chúa kể lại tấm lòng của chàng trai, ông dừng bước, đến bên hai người.",
            }
            for index, scene in enumerate(script):
                scene.speech = (
                    [SpeechTurn(speaker_id=None, text=leads[scene.id])] if scene.id in leads else []
                ) + [SpeechTurn(speaker_id=t.speaker_id, text=t.text) for t in scene.dialogue]
                if scene.id == "p3":
                    scene.speech.append(
                        SpeechTurn(
                            speaker_id=None,
                            text="Công chúa nhìn giỏ quả rồi mỉm cười. Từ một món quà giản dị, ba người đã tìm thấy niềm vui trong việc sẻ chia.",
                        )
                    )
                    scene.visual = "Vua xuất hiện từ lối vào sân làng sau lời dẫn giới thiệu, dừng cạnh hai người rồi mới nói; cuối cảnh giữ ba nhân vật phản ứng nhẹ bên giỏ quả, không đổi bối cảnh."
                scene.dialogue = []
                scene = ScriptScene.model_validate(scene.model_dump())
                script[index] = scene
            audio = await media.mixed(script, ep.voice_cast, narrator)
        else:
            audio = await media.dialogue(script, ep.voice_cast)
        ep.speech_mode, ep.narrator_voice = ("mixed" if interaction else "dialogue"), narrator
        ep.audio = audio

        def actor(name, x):
            ref = roles[name]
            char = db.get("characters", ref.id, ref.version)
            return Actor(
                character=ref,
                sprite=PartRef.model_validate(char["base_sprite"]),
                x=x,
                scale=0.8,
                view="three_quarter" if interaction else "auto",
            )

        ep.art = ArtPlan(
            scenes=[
                ArtScene(
                    id="p1",
                    background=backgrounds[0],
                    actors=[actor("Thạch Sanh", 0.34), actor("Công chúa", 0.67)],
                ),
                ArtScene(
                    id="p2",
                    background=backgrounds[0],
                    actors=[actor("Thạch Sanh", 0.3), actor("Công chúa", 0.7)],
                    camera="push",
                ),
                ArtScene(
                    id="p3",
                    background=backgrounds[0],
                    actors=[actor("Thạch Sanh", 0.2), actor("Nhà vua", 0.5), actor("Công chúa", 0.8)],
                    camera="pull",
                ),
            ]
        )
        from studio.models import Script

        if interaction:
            for scene in ep.art.scenes:
                for a in scene.actors:
                    target = next(other for other in scene.actors if other.character.id != a.character.id)
                    a.look_at = target.character.id
            first = ep.art.scenes[0].actors[0]
            from studio.models import ActorPosition, ActorGaze

            first.x = 0.24
            first.positions = [ActorPosition(at=0, x=0.24), ActorPosition(at=0.3, x=0.36)]
            king = ep.art.scenes[2].actors[1]
            king.visible_from = 0.10
            king.fade_in = 0.12
            ep.art.scenes[2].actors[0].look_at = roles["Nhà vua"].id
            ep.art.scenes[2].actors[2].look_at = roles["Nhà vua"].id
            king.gaze = [
                ActorGaze(at=0, look_at=roles["Thạch Sanh"].id),
                ActorGaze(at=0.55, look_at=roles["Công chúa"].id),
            ]

        ep.script = Script(
            title="Một giỏ quả, một tấm lòng",
            description="Mẫu hình và chuyển động chưa duyệt",
            hashtags=[],
            scenes=script,
            cast=ep.prepared_cast,
        )
        ep.status = Status.RUNNING
        bind_locations(ep.script, ep.art)
        db.save_episode(ep)
        await PerformancePreparation(cfg, db, runtime, art).build(ep)
        parts = [AssetPart.model_validate(p) for p in db.list("parts", all_versions=True)]
        characters = [
            CharacterDefinition.model_validate(db.get("characters", r.character.id, r.character.version))
            for r in ep.prepared_cast
        ]
        scenes = []
        for visual in ep.art.scenes:
            cues, frames = preview_timing(audio[visual.id])
            scenes.append(
                ScenePlan(
                    **visual.model_dump(),
                    audio=audio[visual.id],
                    cues=cues,
                    duration_frames=frames,
                    speech_windows=speech_windows(audio[visual.id], cfg.data_dir),
                )
            )
        timeline = Timeline(
            series_name="BẢN MẪU · CHƯA DUYỆT",
            width=1920,
            height=1080,
            animation_mode="limited_2d",
            scenes=scenes,
            parts=parts,
            characters=characters,
            story_cast=ep.prepared_cast,
            narrator_voice=narrator,
        )
        artifacts = await media.render(
            timeline, "interaction-preview" if interaction else "draft-preview", 4 if interaction else 2
        )
        output = cfg.data_dir / artifacts["video"]
        report = await probe(output)
        seconds = sum(s.duration_frames for s in scenes) / 30
        issues = validate_media(report, seconds, width=1920, height=1080, duration_range=(10, 90))
        issues += location_issues(ep.script, timeline)
        metadata = {
            "human_approved": False,
            "draft_preview": True,
            "generated_images": True,
            "duration": seconds,
            "issues": issues,
            "artifacts": artifacts,
            "cast": [r.model_dump() for r in ep.prepared_cast],
            "speech_mode": ep.speech_mode,
            "narrator_voice": narrator.model_dump() if narrator else None,
            "limits": "Original model-generated draft. Mouth switching follows measured speech activity, not phoneme alignment. No music. No production approval.",
        }
        atomic_json(output.parent / "metadata.json", metadata)
        if not issues:
            if narrator:
                voices = Voices(prod, narrator=True)
                current = next(iter(voices.list()), None)
                if current is None:
                    from studio.models import VoiceAssignment

                    current = voices.assign(
                        "narrator", VoiceAssignment(preset=narrator.preset, expected_version=0)
                    )
                if current.model_dump(exclude={"approved"}) == narrator.model_dump(exclude={"approved"}):
                    sample = next(a for segments in audio.values() for a in segments if a.speaker_id is None)
                    target = source.data_dir / sample.path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if not target.exists():
                        partial = target.with_suffix(".narrator-partial.wav")
                        shutil.copyfile(cfg.data_dir / sample.path, partial)
                        partial.replace(target)
                    voices.record_sample(current, sample)
            publish_draft_cast(cfg, source, db, prod, ep, output, interaction)
        print(
            json.dumps(
                {"video": str(output), "duration": seconds, "issues": issues, "human_approved": False},
                ensure_ascii=False,
            ),
            flush=True,
        )
    finally:
        stopping.set()
        await worker
        db.capability("worker", {"owner": owner, "heartbeat": 0})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interaction",
        action="store_true",
        help="Prepare real three-quarter views and partner-facing staging",
    )
    asyncio.run(main(parser.parse_args().interaction))
