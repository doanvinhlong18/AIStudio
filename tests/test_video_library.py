"""Exercise the durable queue with the real R2 adapter and an in-memory S3 boundary."""

import asyncio
import io
import time
from urllib.parse import parse_qs, urlparse

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from studio.api import create_app
from studio.db import Database
from studio.models import EpisodeSpec, QAReport, R2ConnectionInput, Status, VideoManifest
from studio.r2 import FILENAMES, R2Store
from studio.settings import Settings
from studio.video_library import VideoLibrary


class MemoryS3:
    def __init__(self):
        self.objects = {}
        self.puts = []
        self.deletes = []
        self.fail_put = None
        self.fail_delete = None
        self.after_put = None
        self.partial_listing = False

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        raw, meta = self.objects[Key]
        return {"ContentLength": len(raw), "Metadata": meta}

    def put_object(self, Bucket, Key, Body, **kwargs):
        if self.fail_put and Key.endswith(self.fail_put):
            raise RuntimeError("private-test-secret must never be exposed")
        raw = Body.read() if hasattr(Body, "read") else Body
        self.objects[Key] = (raw, kwargs.get("Metadata", {}))
        self.puts.append(Key)
        if self.after_put:
            self.after_put(Key)
        return {}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key][0])}

    def delete_object(self, Bucket, Key):
        if self.fail_delete and Key.endswith(self.fail_delete):
            raise ClientError(
                {"Error": {"Code": "AccessDenied", "Message": "private-test-secret"}}, "DeleteObject"
            )
        self.objects.pop(Key, None)
        self.deletes.append(Key)

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        from urllib.parse import urlencode

        return "https://storage.test/" + Params["Key"] + "?" + urlencode(Params)

    def get_paginator(self, operation):
        return self

    def paginate(self, Bucket, Prefix):
        values = [
            {"Key": key, "Size": len(raw)} for key, (raw, _) in self.objects.items() if key.startswith(Prefix)
        ]
        yield {"Contents": values[:1]}
        if self.partial_listing:
            raise RuntimeError("private-test-secret in failed listing")
        yield {"Contents": values[1:]}


def connect(library):
    return library.connection.save(
        R2ConnectionInput(
            account_id="a" * 32,
            bucket="ai-studio",
            access_key_id="test-access",
            secret_access_key="private-test-secret",
        ),
        library.store_factory,
    )


def episode(config, db, id="ep-test", status=Status.VIDEO_REVIEW, passed=True):
    paths = {}
    for role, name in FILENAMES.items():
        path = config.data_dir / "artifacts" / id / "1" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((role + "-test-data").encode())
        paths[role] = path.relative_to(config.data_dir).as_posix()
    ep = EpisodeSpec(
        id=id,
        idea="Câu chuyện thử nghiệm",
        status=status,
        duration=80,
        artifacts=paths,
        created_at=time.time(),
        qa=QAReport(passed=passed, issues=[], notes=[]),
    )
    db.put("episodes", ep)
    return ep


@pytest.fixture
def vault(config, db):
    config.r2_account_id = "a" * 32
    client = MemoryS3()
    library = VideoLibrary(config, db, lambda value: R2Store(value, client))
    return library, client


async def work(library, owner="worker"):
    return await library.run_once(owner, asyncio.Event())


@pytest.mark.asyncio
async def test_upload_verified_before_prune_and_idempotent_restart(config, db, vault):
    library, s3 = vault
    connect(library)
    ep = episode(config, db)
    library.reconcile()
    id = library.list()[0].id
    await work(library)
    row = library.get(id)
    assert row["state"] == "ready" and row["remote_ready"] == 1
    assert s3.puts[-1].endswith("/manifest.json")
    assert not library.path(ep.artifacts["video"]).exists()
    assert library.path(ep.artifacts["metadata"]).exists()  # version history survives
    assert not db.episode(ep.id).video_approved
    assert not library.list()[0].human_approved
    count = len(s3.puts)
    restarted = VideoLibrary(config, db, library.store_factory)
    restarted.reconcile()
    assert len(restarted.list()) == 1
    assert not await work(restarted)
    assert len(s3.puts) == count


@pytest.mark.asyncio
async def test_failed_upload_keeps_local_and_resumes_from_verified_objects(config, db, vault):
    library, s3 = vault
    connect(library)
    ep = episode(config, db)
    library.reconcile()
    id = library.list()[0].id
    s3.fail_put = "thumbnail.png"
    await work(library)
    assert not library.get(id)["remote_ready"]
    assert all(library.path(path).exists() for path in ep.artifacts.values())
    assert not any(key.endswith("manifest.json") for key in s3.objects)
    assert "private-test-secret" not in library.get(id)["error"]
    s3.fail_put = None
    with db.connect() as c:
        c.execute("UPDATE video_library SET available_at=0 WHERE id=?", (id,))
    await work(library)
    assert library.get(id)["state"] == "ready"
    assert sum(key.endswith("video.mp4") for key in s3.puts) == 1


@pytest.mark.asyncio
async def test_waits_for_connection_and_respects_disabled_upload(config, db, vault):
    library, s3 = vault
    episode(config, db)
    library.reconcile()
    assert library.list()[0].state == "waiting_connection"
    assert not await work(library)
    connect(library)
    path = config.r2_config_path
    path.write_text(path.read_text().replace('R2_VIDEO_AUTO_UPLOAD="true"', 'R2_VIDEO_AUTO_UPLOAD="false"'))
    assert not await work(library)
    path.write_text(path.read_text().replace('R2_VIDEO_AUTO_UPLOAD="false"', 'R2_VIDEO_AUTO_UPLOAD="true"'))
    assert await work(library)
    assert library.list()[0].state == "ready"


@pytest.mark.asyncio
async def test_delete_partial_failure_remains_visible_and_retry_cleans_r2(config, db, vault):
    library, s3 = vault
    connect(library)
    ep = episode(config, db)
    library.reconcile()
    await work(library)
    id = library.list()[0].id
    library.delete(id)
    s3.fail_delete = "subtitles.srt"
    for _ in range(3):
        with db.connect() as c:
            c.execute("UPDATE video_library SET available_at=0 WHERE id=?", (id,))
        await work(library)
    assert library.list()[0].state == "error"
    assert library.list()[0].deletion_requested
    assert any(key.endswith("manifest.json") for key in s3.objects)
    with pytest.raises(KeyError):
        library.file_url(id, "video")
    s3.fail_delete = None
    library.retry(id)
    await work(library)
    assert not s3.objects
    assert not library.list()
    assert not db.episode(ep.id).artifacts
    library.reconcile()
    assert not library.list()


@pytest.mark.asyncio
async def test_delete_during_upload_cannot_resurrect_video(config, db, vault):
    library, s3 = vault
    connect(library)
    episode(config, db)
    library.reconcile()
    id = library.list()[0].id

    def interrupt(key):
        if key.endswith("video.mp4"):
            library.delete(id)
            assert library.claim("other-worker") is None

    s3.after_put = interrupt
    await work(library)
    assert library.get(id)["state"] == "deleting"
    assert not library.get(id)["owner"]
    s3.after_put = None
    await work(library)
    assert not s3.objects and not library.list()


@pytest.mark.asyncio
async def test_approval_change_during_upload_is_republished(config, db, vault):
    library, s3 = vault
    connect(library)
    ep = episode(config, db)
    library.reconcile()
    id = library.list()[0].id

    def approve(key):
        if key.endswith("manifest.json"):
            ep.status = Status.APPROVED
            db.put("episodes", ep)
            library.reconcile()

    s3.after_put = approve
    await work(library)
    assert library.get(id)["state"] == "queued"
    assert library.get(id)["remote_ready"]
    s3.after_put = None
    await work(library)
    raw = s3.objects[library.store_factory(library.connection.load()).key(id, "manifest")][0]
    assert VideoManifest.model_validate_json(raw).human_approved


@pytest.mark.asyncio
async def test_remote_only_library_on_second_machine_and_safe_deletion(config, db, vault, tmp_path):
    library, s3 = vault
    connect(library)
    episode(config, db)
    library.reconcile()
    await work(library)
    other = Settings(
        _env_file=None,
        data_dir=tmp_path / "second",
        r2_account_id="a" * 32,
        r2_config_path=tmp_path / "second/.env.r2",
    )
    other.prepare()
    remote = VideoLibrary(other, Database(other.data_dir / "studio.sqlite3"), library.store_factory)
    connect(remote)
    remote.sync_remote()
    item = remote.list()[0]
    assert item.remote_available and not item.local_available
    assert remote.file_url(item.id, "video").startswith("https://storage.test/")
    assert "attachment" in remote.file_url(item.id, "video", True)
    unrelated = "studio/videos/not-managed/keep.mp4"
    s3.objects[unrelated] = (b"keep", {})
    remote.delete(item.id)
    await work(remote)
    assert list(s3.objects) == [unrelated]
    library.sync_remote()
    assert not library.list()


def test_failed_remote_listing_does_not_drop_existing_library(config, db, vault):
    library, s3 = vault
    connect(library)
    ep = episode(config, db)
    id = library.register(ep)
    with db.connect() as c:
        c.execute("UPDATE video_library SET state='ready',remote_ready=1 WHERE id=?", (id,))
    s3.partial_listing = True
    with pytest.raises(RuntimeError):
        library.sync_remote()
    assert library.get(id)["state"] == "ready"


def test_qa_gates_and_path_traversal(config, db, vault):
    library, _ = vault
    for i, status in enumerate([Status.DRAFT, Status.RUNNING, Status.ATTENTION, Status.SCRIPT_REVIEW]):
        episode(config, db, f"ep-{i}", status=status)
    episode(config, db, "qa-failed", passed=False)
    library.reconcile()
    assert not library.list()
    for path in ["../outside.mp4", "runtime/r2-connection.json", str(config.data_dir / "runtime/secret")]:
        with pytest.raises(ValueError):
            library.path(path)


def test_prune_keeps_changed_local_file(config, db, vault):
    library, _ = vault
    connect(library)
    ep = episode(config, db)
    id = library.register(ep)
    library.path(ep.artifacts["video"]).write_bytes(b"new-video")
    row = library.get(id)
    library.prune(row, VideoManifest.model_validate_json(row["manifest"]))
    assert library.path(ep.artifacts["video"]).read_bytes() == b"new-video"


def test_connection_probes_all_permissions_and_preserves_previous_keys(vault):
    library, s3 = vault
    status = connect(library)
    assert status.configured and status.checked_at
    assert not s3.objects
    saved = library.cfg.r2_config_path.read_bytes()
    s3.fail_delete = ".txt"
    with pytest.raises(ValueError):
        connect(library)
    assert library.cfg.r2_config_path.read_bytes() == saved
    s3.fail_delete = None
    library.connection.save(R2ConnectionInput(account_id="a" * 32, bucket="ai-studio"), library.store_factory)
    assert library.connection.load()["secret_access_key"] == "private-test-secret"


@pytest.mark.asyncio
async def test_api_private_settings_redirects_download_delete(config, db, vault, monkeypatch):
    library, s3 = vault
    monkeypatch.setattr("studio.r2.R2Store", library.store_factory)
    app = create_app(config)
    api_library = app.state.video_library
    api_library.store_factory = library.store_factory
    with TestClient(app) as client:
        request = dict(
            account_id="a" * 32,
            bucket="ai-studio",
            access_key_id="test-access",
            secret_access_key="private-test-secret",
        )
        response = client.put("/api/storage/r2", json=request)
        assert response.status_code == 200 and response.json()["configured"]
        assert "private-test-secret" not in response.text and "access_key" not in response.text
        assert "private-test-secret" not in client.get("/api/storage/r2").text
        invalid = client.put(
            "/api/storage/r2", json={**request, "secret_access_key": {"secret": "private-test-secret"}}
        )
        assert invalid.status_code == 422 and "private-test-secret" not in invalid.text
        ep = episode(config, db)
        api_library.reconcile()
        await work(api_library)
        item = client.get("/api/video-library").json()[0]
        assert item["state"] == "ready"
        response = client.get(
            f"/api/video-library/{item['id']}/files/video?download=true", follow_redirects=False
        )
        assert response.status_code == 307 and "attachment" in response.headers["location"]
        assert client.get("/api/files/" + ep.artifacts["video"], follow_redirects=False).status_code == 307
        assert client.get(f"/api/video-library/{item['id']}/files/secret").status_code == 404
        assert client.get("/api/files/runtime/r2-connection.json").status_code == 404
        assert (
            client.put("/api/storage/r2", json={**request, "bucket": "different-bucket"}).status_code == 400
        )
        assert client.delete("/api/video-library/" + item["id"]).json()["state"] == "deleting"
        await work(api_library)
        assert client.get("/api/video-library").json() == []


def test_presign_uses_private_r2_sigv4_and_attachment(vault):
    library, _ = vault
    connect(library)
    store = R2Store(library.connection.load())  # signing is local, no network
    manifest = VideoManifest(
        id="b" * 32,
        episode_id="ep",
        revision=1,
        title="Tấm Cám",
        duration=80,
        created_at=1,
        files=[dict(role="video", size=10, sha256="c" * 64)],
    )
    url = store.url(manifest, "video", True)
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.hostname == "a" * 32 + ".r2.cloudflarestorage.com"
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["response-content-disposition"][0].startswith("attachment;")
    assert "private-test-secret" not in url


def test_rejects_noncanonical_remote_manifests(vault):
    library, s3 = vault
    connect(library)
    store = library.store_factory(library.connection.load())
    for key in ["studio/videos/../../manifest.json", "studio/videos/" + "b" * 32 + "/manifest.json"]:
        s3.objects[key] = (b'{"files":[{"role":"../secret"}]}', {})
    assert list(store.manifests()) == []
    with pytest.raises(ValueError):
        store.key("../outside", "manifest")


@pytest.mark.asyncio
async def test_expired_lease_recovers_and_shutdown_does_not_prune(config, db, vault):
    library, _ = vault
    connect(library)
    ep = episode(config, db)
    id = library.register(ep)
    library.claim("crashed-worker", lease=-1)
    stopping = asyncio.Event()
    stopping.set()
    await library.run_once("new-worker", stopping)
    assert library.get(id)["state"] == "queued"
    assert not library.get(id)["owner"]
    assert library.path(ep.artifacts["video"]).exists()
    await work(library, "new-worker")
    assert library.get(id)["state"] == "ready"


def test_remote_env_config_is_shared_and_dashboard_save_preserves_options(config, db, monkeypatch):
    from scripts.r2_storage import configure
    from studio.r2 import load_config
    from studio.r2_config import R2Config

    config.r2_auto_upload = True
    cfg_path = config.r2_config_path
    cfg_path.write_text(
        'R2_ACCOUNT_ID="'
        + "a" * 32
        + '"\nR2_BUCKET="ai-studio"\nR2_ACCESS_KEY_ID="test-access"\nR2_SECRET_ACCESS_KEY="private-test-secret"\nR2_KEY_PREFIX="remote-studio"\nR2_PUBLIC_BASE_URL="https://media.example.test"\n',
        encoding="utf-8",
    )
    s3 = MemoryS3()
    library = VideoLibrary(config, db, lambda value: R2Store(value, s3))
    assert library.connection.status().prefix == "remote-studio/videos"
    assert library.connection.status().configured and library.connection.status().enabled
    request = R2ConnectionInput(
        account_id="a" * 32, bucket="ai-studio", prefix="remote-studio/videos", prune_local=False
    )
    library.connection.save(request, library.store_factory)
    shared = load_config(cfg_path)
    assert shared.key_prefix == "remote-studio"
    assert shared.public_url == "https://media.example.test"
    assert shared.secret_access_key == "private-test-secret"
    assert not library.connection.status().prune_local
    configure("a" * 32, "ai-studio", path=cfg_path)
    assert not library.connection.status().prune_local  # CLI preserves dashboard preferences.
    shared.endpoint = "https://untrusted.example"
    monkeypatch.setattr("studio.r2.load_config", lambda path: shared)
    # load_config validates its endpoint before credentials can reach the SDK.
    with pytest.raises(ValueError):
        R2Config(shared.account_id, shared.bucket, shared.endpoint).validate()


def test_managed_video_export_does_not_enter_legacy_upload_queue(config, monkeypatch):
    config.r2_auto_upload = True
    app = create_app(config)
    ep = episode(config, app.state.db)
    app.state.video_library.reconcile()
    with app.state.db.connect() as c:
        assert not c.execute("SELECT 1 FROM r2_uploads WHERE key LIKE 'files/%'").fetchone()
    assert len(app.state.video_library.list()) == 1
    assert not app.state.video_library.list()[0].human_approved
    assert app.state.db.episode(ep.id).artifacts
