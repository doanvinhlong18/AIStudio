import asyncio
import base64
import json
import time
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .assets import character_sprite, character_svg, seed, store_character, store_part, validate_image
from .artwork import Artwork
from .character_designs import CharacterDesigns
from .character_names import CharacterNames
from .environments import Environments
from .environment_models import (
    EnvironmentApply,
    EnvironmentBrief,
    EnvironmentCollect,
    EnvironmentRender,
    EnvironmentReview,
    EnvironmentRun,
    Phase,
    PhaseSubmission,
)
from .image_engines import image_engine
from .db import Conflict, Database
from .media import Media
from .models import (
    Action,
    AssetPart,
    ArtworkImport,
    ArtworkRequest,
    CharacterDesignRequest,
    ChooseCharacterDesign,
    UploadImage,
    ArtworkUploadImport,
    CharacterDefinition,
    RenameCharacter,
    DialogueTurn,
    CreateEpisode,
    SceneEdit,
    SceneApproval,
    SceneRenderRequest,
    ScriptScene,
    Series,
    VoiceAssignment,
    StudioMessage,
    StudioReviewApproval,
    StudioArtworkApproval,
    R2ConnectionInput,
    WritingCreate,
    WritingSave,
    WritingRewrite,
)
from .pipeline import Pipeline
from .runtime import CodexRuntime
from .settings import settings
from .voices import Voices, voice_manifest
from .studio import Studio
from .video_library import VideoLibrary
from .r2 import MIMES, R2Store
from .r2_sync import status as sync_status
from .legacy_video_library import VideoLibrary as LegacyVideoLibrary
from .writing import Writing


def create_app(config=None):
    cfg = config or settings()
    cfg.prepare()
    db = Database(cfg.data_dir / "studio.sqlite3", r2_auto_upload=cfg.r2_auto_upload, r2_managed_videos=True)
    seed(db)
    media = Media(cfg, db)
    pipeline = Pipeline(cfg, db, CodexRuntime(cfg, db), media)
    artwork = Artwork(cfg, db, pipeline.runtime)
    environments = Environments(cfg, db, pipeline.runtime, artwork)
    voices = Voices(db)
    narrator_voices = Voices(db, narrator=True)
    studio = Studio(cfg, db, pipeline, artwork)
    writing = Writing(cfg, db, pipeline)
    videos = VideoLibrary(cfg, db)
    app = FastAPI(title="AI Animation Studio", version="0.1.0")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
    app.state.db, app.state.pipeline, app.state.config = db, pipeline, cfg
    app.state.artwork = artwork
    designs = CharacterDesigns(db, artwork)
    app.state.character_designs = designs
    app.state.environments = environments
    app.state.studio = studio
    app.state.video_library = videos
    legacy_videos = LegacyVideoLibrary(cfg, db)
    app.state.legacy_video_library = legacy_videos

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc):
        if request.url.path == "/api/storage/r2":
            # Validation errors must not echo any submitted credential values.
            return Response(
                '{"detail":"Thông tin R2 không hợp lệ. Kiểm tra account, bucket, thư mục và cặp khóa."}',
                status_code=422,
                media_type="application/json",
            )
        return await request_validation_exception_handler(request, exc)

    @app.get("/api/storage/r2")
    def r2_status():
        return {**sync_status(db), **videos.connection.status().model_dump()}

    @app.put("/api/storage/r2")
    def r2_connect(value: R2ConnectionInput):
        previous = videos.connection.status()
        target_changed = any(
            getattr(previous, k) != getattr(value, k) for k in ("account_id", "bucket", "prefix")
        )
        if previous.configured and target_changed and videos.list():
            raise ValueError(
                "Kho đang có video. Giữ nguyên account, bucket và thư mục để tiếp tục quản lý và xóa đúng file."
            )
        return videos.connection.save(value)

    @app.get("/api/video-library")
    def video_library():
        return videos.list()

    @app.post("/api/video-library/sync")
    def sync_video_library():
        try:
            videos.reconcile()
            return videos.sync_remote()
        except Exception as exc:
            raise ValueError(R2Store.safe_error(exc)) from None

    @app.post("/api/video-library/{id}/retry")
    def retry_video(id: str):
        return videos.retry(id)

    @app.delete("/api/video-library/{id}")
    def delete_video(id: str):
        return videos.delete(id)

    @app.get("/api/video-library/{id}/files/{role}")
    def video_file(id: str, role: str, download: bool = False):
        if role not in MIMES:
            raise HTTPException(404, "Không tìm thấy file")
        target = videos.file_url(id, role, download)
        if isinstance(target, str):
            return RedirectResponse(target, headers={"Cache-Control": "no-store"})
        return FileResponse(target, filename=target.name if download else None, media_type=MIMES[role])

    @app.get("/api/studio/requests")
    def studio_requests():
        return studio.list()

    @app.post("/api/studio/requests")
    def studio_request(value: StudioMessage):
        return studio.enqueue(value)

    @app.post("/api/studio/requests/{id}/retry")
    def retry_studio_request(id: str):
        return studio.retry(id)

    @app.get("/api/studio/episodes/{id}/review")
    def studio_review(id: str):
        return studio.review_assets(id)

    @app.post("/api/studio/episodes/{id}/approve-assets")
    def studio_approve_assets(id: str, value: StudioReviewApproval):
        return studio.approve_assets(id, value)

    @app.post("/api/studio/artwork/approve")
    def studio_approve_artwork(value: StudioArtworkApproval):
        return studio.approve_artwork(value)

    @app.get("/api/environments/engines")
    async def environment_engines():
        return {
            "selected": cfg.image_engine,
            "engines": [
                await image_engine(cfg, "codex-native").probe(),
                await image_engine(cfg, "9router").probe(),
            ],
        }

    @app.get("/api/environments")
    def list_environments():
        return environments.list()

    @app.post("/api/environments")
    def create_environment(value: EnvironmentBrief):
        return environments.create(value)

    @app.get("/api/environments/{id}")
    def get_environment(id: str):
        return environments.get(id)

    @app.get("/api/environments/{id}/phases/{phase}")
    def get_environment_phase(id: str, phase: Phase, version: int | None = Query(default=None, ge=1)):
        return environments.artifact(id, phase, version)

    @app.post("/api/environments/{id}/phases/{phase}")
    def submit_environment_phase(id: str, phase: Phase, value: PhaseSubmission):
        return environments.submit(id, phase, value)

    @app.post("/api/environments/{id}/phases/{phase}/run")
    async def run_environment_phase(id: str, phase: Phase, value: EnvironmentRun):
        return await environments.run(id, phase, value.expected_version)

    @app.post("/api/environments/{id}/render")
    async def render_environment(id: str, value: EnvironmentRender):
        return await environments.enqueue_render(id, value)

    @app.post("/api/environments/{id}/collect")
    def collect_environment(id: str, value: EnvironmentCollect):
        return environments.collect(id, value)

    @app.post("/api/environments/{id}/review")
    def review_environment(id: str, value: EnvironmentReview):
        return environments.review(id, value)

    @app.post("/api/environments/{id}/apply")
    def apply_environment(id: str, value: EnvironmentApply):
        return environments.apply(id, value, pipeline)

    @app.middleware("http")
    async def local_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin not in {
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3100",
            "http://127.0.0.1:3100",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
        }:
            return Response("Origin not allowed", status_code=403)
        return await call_next(request)

    @app.exception_handler(KeyError)
    async def missing(_, exc):
        return Response(
            json.dumps({"detail": f"Không tìm thấy: {exc}"}), status_code=404, media_type="application/json"
        )

    @app.exception_handler(ValueError)
    async def invalid(_, exc):
        return Response(
            json.dumps({"detail": str(exc)}),
            status_code=409 if isinstance(exc, Conflict) else 400,
            media_type="application/json",
        )

    @app.get("/api/storage/r2/videos")
    def video_catalog(refresh: bool = False, limit: int = Query(default=100, ge=1, le=1000)):
        return legacy_videos.list(refresh=refresh, limit=limit)

    @app.get("/api/storage/r2/videos/{id}/files/{name}")
    def r2_video_file(id: str, name: str, download: bool = False):
        try:
            url = legacy_videos.file_url(id, name, download)
        except (KeyError, ValueError):
            raise
        except Exception:
            raise HTTPException(502, "Không tạo được liên kết R2; hãy thử lại sau") from None
        return RedirectResponse(url, status_code=307, headers={"Cache-Control": "no-store"})

    @app.get("/api/storage/r2/videos/{id}/link/{name}")
    def r2_video_link(id: str, name: str):
        try:
            url = legacy_videos.file_url(id, name)
        except (KeyError, ValueError):
            raise
        except Exception:
            raise HTTPException(502, "Không tạo được liên kết R2; hãy thử lại sau") from None
        return JSONResponse({"url": url, "expires_in": 900}, headers={"Cache-Control": "no-store"})

    @app.post("/api/storage/r2/episodes/{id}/sync")
    def sync_video(id: str):
        if db.r2_managed_videos:
            ep = db.episode(id)
            from .models import Status

            if ep.status not in {Status.VIDEO_REVIEW, Status.APPROVED} or not ep.qa or not ep.qa.passed:
                raise ValueError("Video cần đạt QA trước khi lưu vào kho R2")
            if not videos.connection.status().configured:
                raise ValueError("Kết nối R2 trong Thiết lập trước khi tải lên")
            token = videos.register(ep)
            if not token:
                raise ValueError("Không tìm thấy bản video hoàn tất")
            videos.retry(token)
            return {"queued": True}
        legacy_videos.sync(id)
        return {"queued": True}

    @app.get("/api/health")
    def health():
        worker = db.capability("worker")
        return {
            "ok": True,
            "runtime": cfg.runtime,
            "model": cfg.codex_model,
            "router_configured": bool(cfg.router_key and cfg.codex_model),
            "voice_installed": cfg.piper_model.is_file(),
            "vision": bool(db.capability("vision")),
            "worker_online": bool(worker and time.time() - worker["heartbeat"] < 10),
            "cache": db.metrics(),
        }

    @app.get("/api/metrics")
    def metrics():
        return db.production_metrics()

    @app.get("/api/series")
    def get_series():
        return Series.model_validate(db.get("series", "main"))

    @app.get("/api/previews")
    def previews():
        values = []
        for path in (cfg.data_dir / "artifacts").glob("*/*/metadata.json"):
            value = json.loads(path.read_text(encoding="utf-8"))
            if db.capability("character_style") and value.get("sample_kind") != "sprite-art":
                continue
            if value.get("fixture") and not value.get("issues"):
                values.append(
                    {
                        "id": path.parent.parent.name,
                        **value,
                        "artifacts": {
                            **value["artifacts"],
                            "metadata": path.relative_to(cfg.data_dir).as_posix(),
                        },
                    }
                )
        return values

    @app.put("/api/series")
    def update_series(value: Series):
        if value.id != "main":
            raise ValueError("MVP hỗ trợ một series có ID main")
        old = db.get("series", "main")
        # Approval uses dedicated explicit actions, never an incidental settings save.
        value.voice_approved, value.artwork_approved = old["voice_approved"], old["artwork_approved"]
        db.put("series", value)
        return value

    @app.post("/api/series/approve-voice")
    def approve_voice():
        if not db.capability("voice_sample"):
            raise ValueError("Tạo và nghe mẫu giọng trước khi duyệt")
        series = Series.model_validate(db.get("series", "main"))
        series.voice_approved = True
        db.put("series", series)
        db.event("voice.approved", {})
        return series

    @app.post("/api/voice/sample")
    async def voice_sample():
        text = "Xin chào, đây là giọng kể của Chuyện nhỏ mỗi ngày. Hôm nay, chúng mình cùng học cách lắng nghe và giúp đỡ nhau."
        sample = await media.speak(text)
        db.capability("voice_sample", sample.model_dump())
        return sample

    @app.get("/api/library/parts")
    def parts(q: str = "", kind: str = ""):
        return [
            p
            for p in db.active_library("parts", all_versions=True)
            if (not kind or p["kind"] == kind)
            and (not q or q.casefold() in json.dumps([p["name"], p["tags"]], ensure_ascii=False).casefold())
        ]

    @app.get("/api/artwork/status")
    async def artwork_status():
        return await artwork.capability_status()

    @app.post("/api/artwork/uploads")
    def upload_artwork(value: UploadImage):
        try:
            raw = base64.b64decode(value.image_base64, validate=True)
        except ValueError as exc:
            raise ValueError("Dữ liệu ảnh base64 không hợp lệ") from exc
        return artwork.upload(raw)

    @app.get("/api/artwork/uploads/{id}")
    def uploaded_artwork(id: str):
        return FileResponse(artwork.uploaded_path(id), media_type="image/png")

    @app.post("/api/artwork/import-upload")
    def import_uploaded_artwork(value: ArtworkUploadImport):
        raw = artwork.uploaded_path(value.upload_id).read_bytes()
        request = ArtworkRequest.model_validate(value.model_dump(exclude={"upload_id"}))
        return artwork.enqueue(request, imported=raw)

    @app.get("/api/artwork/character-designs")
    def character_designs():
        return designs.list()

    @app.post("/api/artwork/character-designs")
    def create_character_design(value: CharacterDesignRequest):
        return designs.create(value)

    @app.post("/api/artwork/character-designs/{id}/prepare")
    def prepare_character_design(id: str):
        return designs.prepare(id)

    @app.post("/api/artwork/character-designs/{id}/select")
    def select_character_design(id: str, value: ChooseCharacterDesign):
        return designs.select(id, value.job_id)

    @app.post("/api/artwork/character-designs/{id}/approve")
    def approve_character_design(id: str):
        studio.approve_artwork(designs.approval(id))
        return designs.get(id)

    @app.get("/api/artwork/jobs")
    def artwork_jobs():
        active = {(p["id"], p["version"]) for p in db.active_library("parts", all_versions=True)}
        return [
            job for job in artwork.list() if not job.result or (job.result.id, job.result.version) in active
        ]

    @app.post("/api/artwork/jobs")
    def create_artwork(value: ArtworkRequest):
        return artwork.enqueue(value)

    @app.post("/api/artwork/import")
    def import_artwork(value: ArtworkImport):
        try:
            raw = base64.b64decode(value.image_base64, validate=True)
        except ValueError as exc:
            raise ValueError("Dữ liệu ảnh base64 không hợp lệ") from exc
        request = ArtworkRequest.model_validate(value.model_dump(exclude={"image_base64"}))
        return artwork.enqueue(request, imported=raw)

    @app.post("/api/artwork/jobs/{id}/retry")
    def retry_artwork(id: str):
        return artwork.retry(id)

    @app.get("/api/artwork/jobs/{id}/source")
    def artwork_source(id: str):
        artwork.get(id)
        path = artwork.folder(id) / "original.png"
        if not path.is_file():
            raise HTTPException(404, "Chưa có ảnh gốc")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/artwork/jobs/{id}/provenance")
    def artwork_provenance(id: str):
        artwork.get(id)
        path = artwork.folder(id) / "provenance.json"
        if not path.is_file():
            raise HTTPException(404, "Chưa xử lý xong ảnh")
        return FileResponse(path, media_type="application/json", filename="provenance.json")

    @app.post("/api/library/parts")
    def create_part(value: AssetPart):
        value.approved = False
        store_part(db, value)
        return value

    @app.get("/api/library/parts/{id}/{version}/preview")
    def part_preview(id: str, version: int):
        part = AssetPart.model_validate(db.get("parts", id, version))
        if part.image:
            validate_image(db, part)
            return FileResponse(cfg.data_dir / part.image.path, media_type="image/png")
        return Response(
            part.svg,
            media_type="image/svg+xml",
            headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"},
        )

    @app.post("/api/library/parts/{id}/{version}/approve")
    def approve_part(id: str, version: int):
        value = db.require_active("parts", id, version)
        part = AssetPart.model_validate(value)
        if part.image:
            validate_image(db, part)
        value["approved"] = True
        db.put("parts", value, version)
        db.event("part.approved", {"id": id, "version": version})
        return value

    @app.get("/api/characters")
    def characters():
        return CharacterNames(db).display(db.active_library("characters", all_versions=True))

    @app.get("/api/character-identities")
    def character_identities():
        return CharacterNames(db).list()

    @app.patch("/api/characters/{id}/name")
    def rename_character(id: str, value: RenameCharacter):
        return CharacterNames(db).rename(id, value)

    @app.get("/api/voices/catalog")
    def voice_catalog():
        return {"presets": voice_manifest()["presets"], "installed": cfg.vieneu_python.is_file()}

    @app.get("/api/character-voices")
    def character_voices():
        return voices.list()

    @app.get("/api/narrator-voice")
    def narrator_voice():
        profile = next(iter(narrator_voices.list()), None)
        proof = db.capability(f"narrator_voice_sample:narrator:{profile.version}") if profile else None
        return {"profile": profile, "sample": proof.get("audio") if proof else None}

    @app.put("/api/narrator-voice")
    def assign_narrator_voice(value: VoiceAssignment):
        return narrator_voices.assign("narrator", value)

    @app.post("/api/narrator-voice/{version}/sample")
    async def narrator_sample(version: int):
        profile = narrator_voices.get("narrator", version)
        scene = ScriptScene(id="narrator-sample", visual="Mẫu người dẫn ngoài hình", dialogue=[DialogueTurn(
            speaker_id="narrator", text="Sáng hôm ấy, khi nắng vừa lên trên mái ngói, Thạch Sanh mang giỏ quả đến sân làng. Chàng chưa biết cuộc gặp gỡ này sẽ mở đầu cho một câu chuyện mới.",
        )])
        sample = (await media.dialogue([scene], {"narrator": profile}))[scene.id][0].model_copy(update={"speaker_id": None})
        narrator_voices.record_sample(profile, sample)
        return sample

    @app.post("/api/narrator-voice/{version}/approve")
    def approve_narrator_voice(version: int):
        return narrator_voices.approve("narrator", version)

    @app.put("/api/characters/{id}/voice")
    def assign_voice(id: str, value: VoiceAssignment):
        return voices.assign(id, value)

    @app.post("/api/character-voices/{id}/{version}/sample")
    async def character_voice_sample(id: str, version: int):
        profile = voices.get(id, version)
        sample = (
            await media.dialogue(
                [
                    ScriptScene(
                        id="sample",
                        dialogue=[
                            DialogueTurn(
                                speaker_id=id,
                                text="Khoan đã, cái hộp này của ai mà để trước cửa thế? Để tớ xem thử nhé!",
                            )
                        ],
                        visual="Mẫu giọng nhân vật",
                    )
                ],
                {id: profile},
            )
        )["sample"][0]
        voices.record_sample(profile, sample)
        return sample

    @app.post("/api/character-voices/{id}/{version}/approve")
    def approve_character_voice(id: str, version: int):
        return voices.approve(id, version)

    @app.post("/api/characters")
    def create_character(value: CharacterDefinition):
        value.approved = False
        store_character(db, value)
        return value

    @app.get("/api/characters/{id}/{version}/preview")
    def character_preview(id: str, version: int, expression: str = "neutral"):
        char = CharacterDefinition.model_validate(db.get("characters", id, version))
        if char.render_mode == "sprite":
            part = character_sprite(db, char, expression)
            return FileResponse(cfg.data_dir / part.image.path, media_type="image/png")
        return Response(character_svg(db, char, expression), media_type="image/svg+xml")

    @app.post("/api/characters/{id}/{version}/approve")
    def approve_character(id: str, version: int):
        char = db.require_active("characters", id, version)
        references = (
            [char["base_sprite"]]
            if char.get("render_mode") == "sprite"
            else [char[k] for k in ("body", "hair", "outfit")]
        )
        for ref in references:
            if not db.require_active("parts", ref["id"], ref["version"])["approved"]:
                raise ValueError("Hãy duyệt các chi tiết của nhân vật trước")
        char["approved"] = True
        db.put("characters", char, version)
        db.event("character.approved", {"id": id, "version": version})
        return char

    @app.post("/api/library/approve-seed")
    def approve_seed():
        manifest = db.capability("seed_manifest")
        if not manifest:
            raise ValueError("Không có bộ khởi tạo để duyệt")
        for collection in ("parts", "characters"):
            for value in db.active_library(collection):
                if value["id"] not in manifest[collection]:
                    continue
                value["approved"] = True
                db.put(collection, value, value["version"])
        series = Series.model_validate(db.get("series", "main"))
        series.artwork_approved = True
        db.put("series", series)
        db.event("seed.approved", {})
        return series

    @app.get("/api/episodes")
    def episodes():
        return [
            db.episode(e["id"])
            for e in sorted(db.list("episodes"), key=lambda e: e["created_at"], reverse=True)
        ]

    @app.post("/api/writing")
    def create_writing(value: WritingCreate):
        return writing.create(value)

    @app.put("/api/writing/{id}")
    def save_writing(id: str, value: WritingSave):
        return writing.save(id, value)

    @app.post("/api/writing/{id}/rewrite")
    def rewrite_writing(id: str, value: WritingRewrite):
        return writing.rewrite(id, value)

    @app.post("/api/writing/{id}/promote")
    def promote_writing(id: str, value: SceneRenderRequest):
        return writing.promote(id, value.expected_revision)

    @app.get("/api/writing/{id}/history")
    def writing_history(id: str):
        db.episode(id)
        with db.connect() as c:
            rows = c.execute("SELECT body FROM documents WHERE collection='episode_history' AND id=? "
                             "ORDER BY version DESC LIMIT 20", (id,)).fetchall()
        return [
            {"revision": ep["revision"], "screenplay": ep["screenplay"]}
            for r in rows if (ep := json.loads(r[0])).get("screenplay")
        ]

    @app.post("/api/episodes")
    def create_episode(value: CreateEpisode):
        return pipeline.create(value.idea)

    @app.get("/api/episodes/{id}")
    def episode(id: str):
        return db.episode(id)

    @app.get("/api/episodes/{id}/versions")
    def versions(id: str):
        db.episode(id)
        return [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((cfg.data_dir / "artifacts" / id).glob("*/metadata.json"))
        ]

    @app.post("/api/episodes/{id}/actions")
    def episode_action(id: str, value: Action):
        return pipeline.action(id, value.action, expected_revision=value.expected_revision)

    @app.patch("/api/episodes/{id}/scenes/{scene_id}")
    def edit_scene(id: str, scene_id: str, value: SceneEdit):
        return pipeline.edit_scene(id, scene_id, value)

    @app.post("/api/episodes/{id}/scenes/{scene_id}/approve")
    def approve_scene(id: str, scene_id: str, value: SceneApproval):
        return pipeline.approve_scene(id, scene_id, value)

    @app.post("/api/episodes/{id}/scenes/{scene_id}/render")
    def render_scene(id: str, scene_id: str, value: SceneRenderRequest):
        return pipeline.rerender_scene(id, scene_id, value.expected_revision)

    @app.get("/api/jobs")
    def jobs():
        return [{k: v for k, v in j.items() if k != "owner"} for j in db.jobs()]

    @app.get("/api/events/history")
    def history(after: int = 0):
        return db.events(after)

    @app.get("/api/events")
    async def events(request: Request, after: int = 0):
        if request.headers.get("last-event-id"):
            after = max(after, int(request.headers["last-event-id"]))

        async def stream():
            cursor = after
            while not await request.is_disconnected():
                events = db.events(cursor)
                for event in events:
                    cursor = event["id"]
                    yield f"id: {cursor}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                if not events:
                    yield ": heartbeat\n\n"
                await asyncio.sleep(2)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    @app.get("/api/files/{name:path}")
    def file(name: str, download: bool = Query(default=False)):
        target = (cfg.data_dir / name).resolve()
        allowed = (cfg.data_dir / "artifacts").resolve()
        images = (cfg.data_dir / "library/images").resolve()
        if not (target.is_relative_to(allowed) or target.is_relative_to(images)):
            raise HTTPException(404, "Không tìm thấy file")
        if not target.is_file():
            remote = videos.remote_for_path(target.relative_to(cfg.data_dir).as_posix(), download)
            if remote:
                return RedirectResponse(remote, headers={"Cache-Control": "no-store"})
            raise HTTPException(404, "Không tìm thấy file")
        return FileResponse(target, filename=target.name if download else None)

    return app


app = create_app()
