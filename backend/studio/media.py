import asyncio
import hashlib
import json
import sys
import uuid
import wave
from pathlib import Path
from .assets import digest
from .models import AudioSegment, PartRef, ScenePreview
from .db import Conflict
from .process import run_process
from .captions import caption_timing
from .settings import ROOT
from .r2_sync import queue_file, queue_manifest


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".tmp")
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    partial.replace(path)


def narration_chunks(text, width=30):
    # One audio file per subtitle cue provides actual timestamps without word-level estimation.
    words, chunks, lines, line = text.split(), [], [], ""
    for word in words:
        if len(word) > width:
            raise ValueError("Một từ trong lời kể quá dài để hiển thị phụ đề")
        if len(line) + len(word) + bool(line) > width:
            lines.append(line)
            line = ""
            if len(lines) == 2:
                chunks.append("\n".join(lines))
                lines = []
        line += (" " if line else "") + word
    if line:
        lines.append(line)
    if lines:
        chunks.append("\n".join(lines))
    return chunks


def audio_duration(path):
    with wave.open(str(path), "rb") as reader:
        return reader.getnframes() / reader.getframerate()


class Media:
    def __init__(self, config, db):
        self.config, self.db = config, db
        self.tts_slots = asyncio.Semaphore(1)
        self.render_slots = asyncio.Semaphore(1)

    async def speak(self, text):
        cfg = self.config
        if not cfg.piper_model.is_file() or not Path(str(cfg.piper_model) + ".json").is_file():
            raise ValueError("Chưa có model Piper. Chạy scripts/download_voice.py trước.")
        fingerprint = {
            "revision": cfg.piper_model_revision,
            "size": cfg.piper_model.stat().st_size,
            "mtime": cfg.piper_model.stat().st_mtime_ns,
            "config": Path(str(cfg.piper_model) + ".json").read_text(encoding="utf-8"),
        }
        key = digest({"text": text, "voice": fingerprint, "engine": "piper-v1"})
        cached = self.db.cache_get(key)
        if cached:
            return AudioSegment(**cached["metadata"])
        async with self.tts_slots:
            path = cfg.data_dir / "artifacts" / f"{key}.wav"
            partial = path.with_suffix(".partial.wav")
            await run_process(
                [sys.executable, "-m", "piper", "--model", cfg.piper_model, "--output_file", partial],
                stdin=text.replace("\n", " "),
                timeout=180,
            )
            duration = audio_duration(partial)
            if duration < 0.05:
                raise ValueError("TTS trả âm thanh rỗng")
            partial.replace(path)
            result = AudioSegment(
                text=text, path=path.relative_to(cfg.data_dir).as_posix(), duration=duration, cache_key=key
            )
            self.db.cache_put(key, "audio", path, result.model_dump())
            return result

    async def narrate(self, text):
        return [await self.speak(chunk) for chunk in narration_chunks(text)]

    async def dialogue(self, scenes, voice_cast):
        """Synthesize full reply turns in one process; reuse unchanged audio by content."""
        from .voices import engine_spec

        cfg = self.config
        if not cfg.vieneu_python.is_file():
            raise ValueError("Chưa cài VieNeu. Chạy .venv/Scripts/python.exe scripts/setup_vieneu.py")
        async with self.tts_slots:
            results, pending, positions = {}, {}, []
            for scene in scenes:
                results[scene.id] = []
                for turn in scene.dialogue:
                    profile = voice_cast.get(turn.speaker_id)
                    if not profile or profile.engine != engine_spec():
                        raise ValueError(f"Chưa có giọng tương thích đã khóa cho {turn.speaker_id}")
                    key = digest(
                        {
                            "text": turn.text,
                            "preset": profile.preset,
                            "engine": profile.engine.model_dump(),
                            "synthesis": "pinned-v1",
                        }
                    )
                    cached = self.db.cache_get(key)
                    if cached:
                        result = AudioSegment.model_validate(cached["metadata"])
                    else:
                        result = None
                        pending[key] = {
                            "text": turn.text,
                            "preset": profile.preset,
                            "engine": profile.engine.model_dump(),
                            "path": str(cfg.data_dir / "artifacts" / f"{key}.wav"),
                            "seed": int(key[:8], 16),
                        }
                    positions.append((scene.id, turn, profile, key, result))
            if pending:
                request_path = cfg.data_dir / "jobs" / f"dialogue-{uuid.uuid4().hex}.json"
                atomic_json(
                    request_path,
                    {"artifacts_dir": str(cfg.data_dir / "artifacts"), "items": list(pending.values())},
                )
                await run_process(
                    [cfg.vieneu_python, ROOT / "scripts/synthesize_dialogue.py", request_path],
                    timeout=cfg.task_timeout,
                )
            resolved = {}
            for scene_id, turn, profile, key, result in positions:
                if result is None:
                    result = resolved.get(key)
                if result is None:
                    path = Path(pending[key]["path"])
                    with wave.open(str(path), "rb") as reader:
                        if reader.getframerate() != 48000 or reader.getnchannels() != 1:
                            raise ValueError("Sai định dạng WAV đối thoại")
                    duration = audio_duration(path)
                    if duration < 0.15:
                        raise ValueError("Lượt thoại quá ngắn hoặc rỗng")
                    result = AudioSegment(
                        text=turn.text,
                        path=path.relative_to(cfg.data_dir).as_posix(),
                        duration=duration,
                        cache_key=key,
                    )
                    self.db.cache_put(key, "audio", path, result.model_dump())
                    resolved[key] = result
                results[scene_id].append(
                    result.model_copy(
                        update={
                            "speaker_id": turn.speaker_id,
                            "voice": PartRef(id=profile.id, version=profile.version),
                        }
                    )
                )
            return results

    async def mixed(self, scenes, voice_cast, narrator_voice):
        """One ordered batch; narrator has an independent voice and a null on-screen speaker."""
        from types import SimpleNamespace
        from .speech import NARRATOR_ID, NARRATOR_KEY, spoken_turns

        if not narrator_voice or narrator_voice.id != NARRATOR_ID:
            raise ValueError("Chưa chọn giọng dẫn truyện riêng; không dùng giọng nhân vật thay thế")
        if any(t.speaker_id == NARRATOR_KEY for s in scenes for t in spoken_turns(s)):
            raise ValueError("Mã giọng dẫn truyện được dành riêng cho hệ thống")
        ordered = {s.id: spoken_turns(s) for s in scenes}
        inputs = [
            SimpleNamespace(
                id=s.id,
                dialogue=[
                    SimpleNamespace(
                        speaker_id=t.speaker_id if t.speaker_id is not None else NARRATOR_KEY,
                        text=t.text,
                    )
                    for t in ordered[s.id]
                ],
            )
            for s in scenes
        ]
        result = await self.dialogue(inputs, {**voice_cast, NARRATOR_KEY: narrator_voice})
        return {
            s.id: [
                audio.model_copy(update={"speaker_id": turn.speaker_id})
                for turn, audio in zip(ordered[s.id], result[s.id], strict=True)
            ]
            for s in scenes
        }

    def renderer_engine(self):
        version = (
            (ROOT / "package-lock.json").read_text(encoding="utf-8")
            if (ROOT / "package-lock.json").exists()
            else "dev"
        )
        source = "".join(
            p.read_text(encoding="utf-8")
            for p in sorted((ROOT / "packages/renderer/src").rglob("*"))
            if p.suffix in {".tsx", ".ts"}
        )
        source += (ROOT / "packages/renderer/render.mjs").read_text(encoding="utf-8")
        return digest({"source": source, "lock": version})

    def scene_key(self, timeline, scene, *, engine=None):
        payload = timeline.model_dump(mode="json")
        engine = engine or self.renderer_engine()
        characters = [
            c
            for c in payload["characters"]
            if any(a.character.id == c["id"] and a.character.version == c["version"] for a in scene.actors)
        ]
        needed = {(scene.background.id, scene.background.version)} | {(p.id, p.version) for p in scene.props}
        for c in characters:
            needed |= {(c[k]["id"], c[k]["version"]) for k in ("body", "hair", "outfit") if c.get(k)}
            if c.get("base_sprite"):
                needed.add((c["base_sprite"]["id"], c["base_sprite"]["version"]))
        needed |= {(f"expression-{a.expression}", 1) for a in scene.actors if not a.sprite}
        needed |= {(a.sprite.id, a.sprite.version) for a in scene.actors if a.sprite}
        needed |= {
            (ref.id, ref.version)
            for actor in scene.actors
            for ref in (actor.rest_sprite, actor.talking_sprite)
            if ref
        }
        needed |= {(v.asset.id, v.asset.version) for v in scene.prop_tracks}
        needed |= {(v.asset.id, v.asset.version) for v in scene.layers if v.asset}
        used_parts = [p for p in payload["parts"] if (p["id"], p["version"]) in needed]
        return digest(
            {
                "scene": scene.model_dump(),
                "characters": characters,
                "parts": used_parts,
                "engine": engine,
                "canvas": [timeline.width, timeline.height, timeline.fps],
                "animation_mode": timeline.animation_mode,
                "show_captions": timeline.show_captions,
                "series_name": timeline.series_name,
            }
        )

    def validate_scene_preview(self, timeline, preview, *, require_approval=False, engine=None):
        scene = next((s for s in timeline.scenes if s.id == preview.scene_id), None)
        if not scene or preview.source_key != self.scene_key(timeline, scene, engine=engine):
            raise Conflict("Nội dung cảnh đã đổi; cần dựng và duyệt bản mới")
        if require_approval and not preview.approved:
            raise ValueError("Cần duyệt từng cảnh trước khi ghép")
        path = (self.config.data_dir / preview.path).resolve()
        if not path.is_relative_to((self.config.data_dir / "artifacts").resolve()) or not path.is_file():
            raise ValueError("Không tìm thấy clip cảnh trong thư mục artifacts")
        with path.open("rb") as source:
            sha = hashlib.file_digest(source, "sha256").hexdigest()
        if sha != preview.sha256 or abs(preview.duration - scene.duration_frames / timeline.fps) > 0.001:
            raise Conflict("File cảnh đã đổi; cần dựng và duyệt lại")
        return path

    async def render(self, timeline, episode_id, revision, *, refresh_scene_ids=None):
        # Legacy episodes keep their existing automatic assembly workflow.
        async with self.render_slots:
            previews = await self._render_scenes(
                timeline, episode_id, revision, refresh_scene_ids=refresh_scene_ids
            )
            return await self._assemble(timeline, episode_id, revision, previews)

    async def render_scenes(
        self, timeline, episode_id, revision, *, refresh_scene_ids=None, scene_ids=None, on_scene=None
    ):
        async with self.render_slots:
            return await self._render_scenes(
                timeline,
                episode_id,
                revision,
                refresh_scene_ids=refresh_scene_ids,
                scene_ids=scene_ids,
                on_scene=on_scene,
            )

    async def _render_scenes(
        self, timeline, episode_id, revision, *, refresh_scene_ids=None, scene_ids=None, on_scene=None
    ):
        cfg, engine = self.config, self.renderer_engine()
        input_path = cfg.data_dir / "jobs" / f"{episode_id}-{revision}-timeline.json"
        atomic_json(input_path, timeline.model_dump(mode="json"))
        if scene_ids is not None and not set(scene_ids).issubset({s.id for s in timeline.scenes}):
            raise ValueError("Không tìm thấy cảnh cần dựng")
        previews = []
        for i, scene in enumerate(timeline.scenes):
            if scene_ids is not None and scene.id not in scene_ids:
                continue
            key = self.scene_key(timeline, scene, engine=engine)
            receipt = f"scene-render:{episode_id}:{revision}:{scene.id}"
            saved = self.db.capability(receipt)
            preview = None
            if saved:
                try:
                    preview = ScenePreview.model_validate(saved)
                    self.validate_scene_preview(timeline, preview, engine=engine)
                except (ValueError, Conflict, OSError):
                    preview = None
            if not preview:
                refresh = scene.id in (refresh_scene_ids or [])
                cached = None if refresh else self.db.cache_get(key)
                path = (
                    Path(cached["path"])
                    if cached
                    else cfg.data_dir / "artifacts" / f"{key}-{uuid.uuid4().hex[:10]}.mp4"
                )
                if not cached or not path.is_file():
                    # A fresh immutable file preserves clips approved in other episodes.
                    path = cfg.data_dir / "artifacts" / f"{key}-{uuid.uuid4().hex[:10]}.mp4"

                    def progress(line):
                        try:
                            item = json.loads(line)
                            self.db.event(
                                "render.progress",
                                {"scene": scene.id, "progress": item.get("progress", 0)},
                                episode_id,
                            )
                        except ValueError:
                            pass

                    await run_process(
                        [
                            "node",
                            ROOT / "packages/renderer/render.mjs",
                            input_path,
                            path,
                            cfg.data_dir,
                            "video",
                            str(i),
                        ],
                        cwd=ROOT,
                        timeout=1800,
                        on_line=progress,
                    )
                    self.db.cache_put(key, "scene", path, {"scene": scene.id})
                with path.open("rb") as source:
                    sha = hashlib.file_digest(source, "sha256").hexdigest()
                preview = ScenePreview(
                    scene_id=scene.id,
                    source_key=key,
                    path=path.relative_to(cfg.data_dir).as_posix(),
                    sha256=sha,
                    duration=scene.duration_frames / timeline.fps,
                )
                self.validate_scene_preview(timeline, preview, engine=engine)
                self.db.capability(receipt, preview.model_dump())
            if self.db.r2_auto_upload:
                with self.db.connect() as connection:
                    queue_file(connection, self.db, cfg.data_dir / preview.path)
            previews.append(preview)
            if on_scene:
                on_scene(preview)
        return previews

    async def assemble(self, timeline, episode_id, revision, previews):
        async with self.render_slots:
            return await self._assemble(timeline, episode_id, revision, previews, require_approval=True)

    async def _assemble(self, timeline, episode_id, revision, previews, *, require_approval=False):
        cfg, payload = self.config, timeline.model_dump(mode="json")
        if [p.scene_id for p in previews] != [s.id for s in timeline.scenes]:
            raise ValueError("Các clip phải giữ đủ cảnh và đúng thứ tự kịch bản")
        engine = self.renderer_engine()
        segments = [
            self.validate_scene_preview(timeline, p, require_approval=require_approval, engine=engine)
            for p in previews
        ]
        input_path = cfg.data_dir / "jobs" / f"{episode_id}-{revision}-timeline.json"
        atomic_json(input_path, payload)
        output_dir = cfg.data_dir / "artifacts" / episode_id / str(revision)
        output_dir.mkdir(parents=True, exist_ok=True)
        manifest = output_dir / "concat.txt"
        manifest.write_text(
            "\n".join("file '" + p.as_posix().replace("'", "'\\''") + "'" for p in segments),
            encoding="utf-8",
        )
        partial, final = output_dir / "film.partial.mp4", output_dir / "film.mp4"
        await run_process(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                manifest,
                "-vf",
                "scale=out_range=tv,format=yuv420p",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-color_range",
                "tv",
                "-colorspace",
                "bt709",
                "-color_trc",
                "bt709",
                "-color_primaries",
                "bt709",
                "-af",
                "loudnorm=I=-16:TP=-1:LRA=11",
                "-ar",
                "48000",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-movflags",
                "+faststart",
                partial,
            ],
            timeout=600,
        )
        partial.replace(final)
        thumbnail = output_dir / "thumbnail.png"
        await run_process(
            ["node", ROOT / "packages/renderer/render.mjs", input_path, thumbnail, cfg.data_dir, "still"],
            cwd=ROOT,
            timeout=300,
        )
        srt = output_dir / "subtitles.srt"
        cues, offset = [], 0
        for scene in timeline.scenes:
            for cue in scene.cues:
                cues.append(
                    f"{len(cues) + 1}\n{timestamp(offset + cue.start)} --> {timestamp(offset + cue.end)}\n{cue.text}\n"
                )
            offset += scene.duration_frames / timeline.fps
        srt.write_text("\n".join(cues), encoding="utf-8-sig")
        atomic_json(output_dir / "timeline.json", payload)
        artifacts = {
            name: path.relative_to(cfg.data_dir).as_posix()
            for name, path in {
                "video": final,
                "thumbnail": thumbnail,
                "subtitles": srt,
                "timeline": output_dir / "timeline.json",
            }.items()
        }
        if self.db.r2_auto_upload and not self.db.r2_managed_videos:
            try:
                episode = self.db.get("episodes", episode_id)
            except KeyError:
                episode = {}
            with self.db.connect() as c:
                files = [queue_file(c, self.db, cfg.data_dir / p) for p in artifacts.values()]
                queue_manifest(
                    c,
                    self.db,
                    "video",
                    {
                        "episode_id": episode_id,
                        "revision": revision,
                        "artifacts": artifacts,
                        "title": (episode.get("script") or {}).get("title")
                        or episode.get("idea", episode_id),
                        "duration": sum(s.duration_frames for s in timeline.scenes) / timeline.fps,
                        "created_at": episode.get("created_at", 0),
                    },
                    files,
                )
        return artifacts


def scene_timing(audio, fps=30):
    return caption_timing(audio, fps)


def timestamp(value):
    ms = round(value * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


async def probe(path):
    return json.loads(
        await run_process(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path])
    )


def validate_media(report, target_duration, *, width=1080, height=1920, duration_range=(60, 90)):
    issues = []
    video = next((s for s in report["streams"] if s["codec_type"] == "video"), {})
    audio = next((s for s in report["streams"] if s["codec_type"] == "audio"), {})
    if (video.get("width"), video.get("height"), video.get("codec_name"), video.get("pix_fmt")) != (
        width,
        height,
        "h264",
        "yuv420p",
    ):
        issues.append(f"Sai định dạng hình ảnh {width}×{height} H.264 yuv420p")
    if video.get("r_frame_rate") != "30/1":
        issues.append("Video không đạt 30 fps")
    if audio.get("codec_name") != "aac" or audio.get("sample_rate") != "48000":
        issues.append("Sai định dạng âm thanh AAC 48 kHz")
    if abs(float(report["format"]["duration"]) - target_duration) > 0.4:
        issues.append("Thời lượng video lệch timeline")
    if not duration_range[0] <= target_duration <= duration_range[1]:
        issues.append(f"Thời lượng không nằm trong {duration_range[0]:g}–{duration_range[1]:g} giây")
    return issues
