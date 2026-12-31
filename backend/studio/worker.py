import asyncio
import signal
import time
import uuid
from .assets import seed
from .artwork import Artwork
from .db import Conflict, Database, PausedConflict
from .media import Media
from .models import Status
from .pipeline import Pipeline
from .runtime import CodexRuntime, RetryableError
from .settings import settings
from .studio import Studio
from .r2_sync import R2Sync
from .video_library import VideoLibrary
from .r2 import R2Store


async def run_worker():
    cfg = settings()
    db = Database(cfg.data_dir / "studio.sqlite3", r2_auto_upload=cfg.r2_auto_upload, r2_managed_videos=True)
    seed(db)
    pipeline = Pipeline(cfg, db, CodexRuntime(cfg, db), Media(cfg, db))
    artwork = Artwork(cfg, db, pipeline.runtime)
    studio = Studio(cfg, db, pipeline, artwork)
    videos = VideoLibrary(cfg, db)
    owner = uuid.uuid4().hex
    for _ in range(8):
        if db.acquire_worker(owner):
            break
        await asyncio.sleep(2)
    else:
        raise RuntimeError(
            "Một studio worker khác đang hoạt động. Chỉ chạy một worker để giữ giới hạn tài nguyên."
        )
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stopping.set)
        except NotImplementedError:
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stopping.set))

    async def execute(job):
        started = time.perf_counter()
        db.event("job.started", {"job": job.id, "stage": job.stage}, job.episode_id)
        task = asyncio.create_task(pipeline.execute(job, owner))
        try:
            while not task.done():
                done, _ = await asyncio.wait([task], timeout=2)
                if done:
                    break
                ep = db.episode(job.episode_id)
                valid = db.heartbeat(job.id, owner, cfg.lease_seconds)
                if (
                    stopping.is_set()
                    or ep.status == Status.PAUSED
                    or ep.revision != job.revision
                    or not valid
                ):
                    task.cancel()
            ep = await task
            db.finish(job.id, owner)
            db.event(
                "job.completed",
                {"job": job.id, "stage": job.stage, "seconds": round(time.perf_counter() - started, 2)},
                job.episode_id,
            )
            if ep.status == Status.RUNNING:
                pipeline.schedule(ep)
        except asyncio.CancelledError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            db.finish(job.id, owner, "queued")
        except PausedConflict:
            db.finish(job.id, owner, "queued")
        except Conflict:
            db.finish(job.id, owner, "cancelled")
        except Exception as exc:
            error = pipeline.runtime.redact(str(exc))
            retry = isinstance(exc, RetryableError) and job.attempts < 2
            db.finish(
                job.id,
                owner,
                "queued" if retry else "failed",
                error,
                getattr(exc, "delay", 0) if retry else 0,
            )
            if not retry:
                ep = db.episode(job.episode_id)
                if ep.revision == job.revision and ep.status != Status.PAUSED:
                    ep.status, ep.error = Status.ATTENTION, error
                    db.save_episode(ep, expected_revision=job.revision)
            db.event("job.error", {"job": job.id, "error": error, "retry": retry}, job.episode_id)

    async def execute_art(job):
        task = asyncio.create_task(artwork.execute(job, owner))
        try:
            while not task.done():
                await asyncio.wait([task], timeout=2)
                if stopping.is_set() or not artwork.heartbeat(job.id, owner):
                    task.cancel()
            await task
        except asyncio.CancelledError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            artwork.fail(
                job.id,
                owner,
                "Worker dừng trong khi tạo ảnh; yêu cầu có thể đã dùng quota. Bấm thử lại để gửi lại.",
                cancelled=True,
            )
        except Exception as exc:
            artwork.fail(job.id, owner, str(exc))

    async def execute_studio(request):
        task = asyncio.create_task(studio.execute(request, owner))
        try:
            while not task.done():
                await asyncio.wait([task], timeout=2)
                if stopping.is_set() or not studio.heartbeat(request["id"], owner, cfg.lease_seconds):
                    task.cancel()
            await task
        except asyncio.CancelledError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            studio.release(request["id"], owner)
        except Conflict as exc:
            studio.fail(request["id"], owner, exc)
        except Exception as exc:
            delay = exc.delay if isinstance(exc, RetryableError) and request["attempts"] < 2 else None
            studio.fail(request["id"], owner, exc, delay=delay)

    sync = R2Sync(db)
    sync_task = None

    async def store_videos():
        reconcile_at, sync_at = 0, 0
        while not stopping.is_set():
            try:
                now = time.monotonic()
                if now >= reconcile_at:
                    reconcile_at = now + 10
                    await asyncio.to_thread(videos.reconcile)
                if now >= sync_at and videos.connection.status().configured:
                    sync_at = now + 60
                    await asyncio.to_thread(videos.sync_remote)
                if await videos.run_once(owner, stopping):
                    continue
            except Exception as exc:
                db.event("video.storage_error", {"error": R2Store.safe_error(exc)})
            try:
                await asyncio.wait_for(stopping.wait(), 2)
            except TimeoutError:
                pass

    storage_task = asyncio.create_task(store_videos())
    active = set()
    art_task = None
    studio_task = None
    print("Studio worker started. Ctrl+C stops safely.", flush=True)
    while not stopping.is_set():
        if not db.acquire_worker(owner):
            stopping.set()
            break
        if cfg.r2_auto_upload and (sync_task is None or sync_task.done()):
            if sync_task is not None:
                try:
                    sync_task.result()
                except Exception as exc:
                    db.event("r2.error", {"error": type(exc).__name__})
            sync_task = asyncio.create_task(asyncio.to_thread(sync.process_one))
        # Recover the gap between committing a stage result and queueing its successor.
        for body in db.list("episodes"):
            if body["status"] == "running":
                pipeline.schedule(db.episode(body["id"]))
        if art_task is None or art_task.done():
            art_job = artwork.claim(owner)
            if art_job:
                art_task = asyncio.create_task(execute_art(art_job))
        if studio_task is None or studio_task.done():
            request = studio.claim(owner, cfg.lease_seconds)
            if request:
                studio_task = asyncio.create_task(execute_studio(request))
        while len(active) < cfg.codex_concurrency + 2:
            job = db.claim(owner, cfg.lease_seconds)
            if not job:
                break
            task = asyncio.create_task(execute(job))
            active.add(task)
            task.add_done_callback(active.discard)
        try:
            await asyncio.wait_for(stopping.wait(), 1)
        except TimeoutError:
            pass
    for task in list(active):
        task.cancel()
    if art_task and not art_task.done():
        art_task.cancel()
        await asyncio.gather(art_task, return_exceptions=True)
    await asyncio.gather(*active, return_exceptions=True)
    if studio_task and not studio_task.done():
        studio_task.cancel()
        await asyncio.gather(studio_task, return_exceptions=True)
    if sync_task is not None:
        await asyncio.gather(sync_task, return_exceptions=True)
    # Do not cancel a running SDK thread or release its lease before it has stopped.
    await asyncio.gather(storage_task, return_exceptions=True)
    if db.capability("worker").get("owner") == owner:
        db.capability("worker", {"owner": owner, "heartbeat": 0})


if __name__ == "__main__":
    asyncio.run(run_worker())
