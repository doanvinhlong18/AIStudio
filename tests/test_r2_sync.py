import hashlib
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from studio.api import create_app
from studio.artwork import Artwork
from studio.db import Database
from studio.media import Media
from studio.models import ArtworkRequest, EpisodeSpec, Timeline
from studio.r2 import R2Config
from studio.r2_sync import R2Sync, queue_file, queue_manifest, status


class S3:
    def __init__(self):
        self.objects = {}
        self.fail = False
        self.corrupt_head = False

    def upload_fileobj(self, source, bucket, key, ExtraArgs):
        if self.fail:
            raise RuntimeError("request containing secret-test-value")
        self.objects[key] = (source.read(), ExtraArgs)

    def head_object(self, Bucket, Key):
        raw, args = self.objects[Key]
        return {"ContentLength": len(raw) + int(self.corrupt_head), "Metadata": args["Metadata"]}


@pytest.fixture
def storage(config):
    db = Database(config.data_dir / "r2-test.sqlite3", r2_auto_upload=True)
    cfg = R2Config("a" * 32, "ai-studio", "https://" + "a" * 32 + ".r2.cloudflarestorage.com",
                   access_key_id="test-access", secret_access_key="test-secret")
    s3 = S3()
    return db, s3, R2Sync(db, lambda: cfg, lambda cfg: s3)


def test_retry_survives_restart_and_original_file_replacement(storage, config):
    db, s3, sync = storage
    source = config.data_dir / "artifacts/film.mp4"
    source.write_bytes(b"original test video bytes")
    with db.connect() as c:
        file = queue_file(c, db, source)
        queue_manifest(c, db, "video", {"revision": 1}, [file])
    s3.fail = True
    assert sync.process_one()
    assert status(db)["pending"] == 2
    assert not sync.process_one()  # The manifest waits for its file, and retries have backoff.
    assert "secret-test-value" not in json.dumps(status(db))
    source.write_bytes(b"new revision must not replace queued content")
    reopened = Database(db.path, r2_auto_upload=True)
    with reopened.connect() as c:
        c.execute("UPDATE r2_uploads SET available_at=0")
    s3.fail = False
    sync = R2Sync(reopened, sync.config_loader, sync.client_factory)
    assert sync.process_one() and sync.process_one() and not sync.process_one()
    assert status(reopened)["uploaded"] == 2
    remote, args = s3.objects["ai-studio/" + file["key"]]
    assert remote == b"original test video bytes"
    assert args["ContentType"] == "video/mp4"
    assert args["Metadata"]["sha256"] == hashlib.sha256(remote).hexdigest()
    assert source.read_bytes().startswith(b"new revision")
    assert not list((config.data_dir / "runtime/r2-spool").iterdir())


def test_remote_verification_failure_stays_pending(storage, config):
    db, s3, sync = storage
    source = config.data_dir / "artifacts/thumbnail.png"
    source.write_bytes(b"controlled test image")
    with db.connect() as c:
        queue_file(c, db, source)
    s3.corrupt_head = True
    sync.process_one()
    assert status(db)["pending"] == 1 and status(db)["uploaded"] == 0
    assert list((config.data_dir / "runtime/r2-spool").iterdir())


def test_dedup_disabled_and_credential_paths(storage, config):
    db, _, sync = storage
    source = config.data_dir / "library/images/sample.png"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"same bytes")
    for _ in range(2):
        with db.connect() as c:
            queue_file(c, db, source)
    assert status(db)["pending"] == 1
    sync.process_one()
    with db.connect() as c:
        queue_file(c, db, source)
        with pytest.raises(ValueError):
            queue_file(c, db, config.data_dir / ".env.r2")
        with pytest.raises(ValueError):
            queue_file(c, db, config.data_dir.parent / "outside.png")
    assert status(db)["uploaded"] == 1 and status(db)["pending"] == 0
    disabled = Database(config.data_dir / "disabled.sqlite3")
    with disabled.connect() as c:
        assert queue_file(c, disabled, source) is None
    assert not R2Sync(disabled).process_one()


@pytest.mark.asyncio
async def test_artwork_enqueues_images_provenance_and_unapproved_metadata(config):
    config.r2_auto_upload = True
    app = create_app(config)
    art: Artwork = app.state.artwork
    raw = io.BytesIO()
    Image.new("RGB", (32, 32), "blue").save(raw, format="PNG")
    request = ArtworkRequest(request_key="r2-artwork-test", asset_id="r2-background", name="Test",
                             kind="background", prompt="Original background for storage test")
    art.enqueue(request, imported=raw.getvalue())
    part = await art.execute(art.claim("test"), "test")
    assert not part.approved
    with app.state.db.connect() as c:
        manifests = [json.loads(r[0]) for r in c.execute("SELECT payload FROM r2_uploads WHERE payload IS NOT NULL")]
    record = next(m for m in manifests if m["kind"] == "parts" and m["body"]["id"] == part.id)
    assert record["body"]["approved"] is False and record["files"][0]["source"] == part.image.path
    job = next(m for m in manifests if m["kind"] == "artwork")
    assert {Path(f["source"]).name for f in job["files"]} == {"original.png", "provenance.json"}
    response = TestClient(app).get("/api/storage/r2")
    assert response.status_code == 200 and response.json()["pending"] > 0
    assert "access_key" not in response.text and "secret_key" not in response.text


@pytest.mark.asyncio
async def test_render_queues_video_thumbnail_subtitles_timeline_and_later_qa_metadata(storage, config, monkeypatch):
    db, s3, sync = storage

    async def render_command(args, **kwargs):
        output = Path(args[-1] if args[0] == "ffmpeg" else args[3])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"controlled media fixture")

    monkeypatch.setattr("studio.media.run_process", render_command)
    timeline = Timeline(scenes=[], characters=[], parts=[])
    artifacts = await Media(config, db).render(timeline, "episode-test", 1)
    with db.connect() as c:
        video = json.loads(c.execute("SELECT payload FROM r2_uploads WHERE key LIKE 'manifests/video/%'").fetchone()[0])
    assert {Path(f["source"]).name for f in video["files"]} == {"film.mp4", "thumbnail.png", "subtitles.srt", "timeline.json"}
    metadata = config.data_dir / "artifacts/episode-test/1/metadata.json"
    metadata.write_text('{"qa":{"passed":true}}')
    episode = EpisodeSpec(id="episode-test", idea="test", created_at=0, artifacts={**artifacts, "metadata": metadata.relative_to(config.data_dir).as_posix()})
    db.save_episode(episode)
    while sync.process_one():
        pass
    assert status(db)["pending"] == 0
    assert any(key.endswith("/film.mp4") for key in s3.objects)
    assert any(key.endswith("/metadata.json") for key in s3.objects)


def test_publish_rollback_does_not_queue_cloud_objects(storage):
    db, _, _ = storage
    with pytest.raises(RuntimeError), db.connect() as c:
        queue_manifest(c, db, "parts", {"id": "uncommitted"})
        raise RuntimeError("rollback")
    assert status(db)["pending"] == 0
