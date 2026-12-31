import io
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from studio.api import create_app
from studio.db import Database
from studio.models import EpisodeSpec
from studio.r2 import R2Config
from studio.r2_sync import R2Sync
from studio.legacy_video_library import VideoLibrary


class Cloud:
    def __init__(self):
        self.objects, self.signed = {}, []
        self.fail = False

    def upload_fileobj(self, source, bucket, key, ExtraArgs):
        self.objects[key] = (source.read(), ExtraArgs)

    def head_object(self, Bucket, Key):
        raw, args = self.objects[Key]
        return {"ContentLength": len(raw), "Metadata": args["Metadata"]}

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        return self

    def paginate(self, Bucket, Prefix):
        if self.fail:
            raise RuntimeError("signed-header=do-not-expose-secret")
        yield {
            "Contents": [
                {
                    "Key": key,
                    "Size": len(value[0]),
                    "LastModified": datetime(2026, 12, 30, tzinfo=timezone.utc),
                }
                for key, value in self.objects.items()
                if key.startswith(Prefix)
            ]
        }

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key][0])}

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        assert operation == "get_object" and ExpiresIn == 900
        self.signed.append(Params)
        return "https://signed.example.invalid/" + quote(Params["Key"], safe="/") + "?token=test"


@pytest.fixture
def library(config):
    config.r2_auto_upload = True
    app = create_app(config)
    app.state.db.r2_managed_videos = False  # Exercise compatibility with the previous upload layout.
    cfg = R2Config(
        "a" * 32,
        "ai-studio",
        "https://" + "a" * 32 + ".r2.cloudflarestorage.com",
        access_key_id="test-access",
        secret_access_key="test-secret",
    )
    cloud = Cloud()
    videos = app.state.legacy_video_library
    videos.config_loader, videos.client_factory = lambda: cfg, lambda cfg: cloud
    return config, app, videos, cloud


def episode(config, db, id="video-test", revision=1):
    folder = config.data_dir / "artifacts" / id / str(revision)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "film.mp4").write_bytes(b"controlled silent video fixture")
    (folder / "thumbnail.png").write_bytes(b"controlled image fixture")
    ep = EpisodeSpec(
        id=id,
        idea="Video kiểm tra lưu trữ",
        created_at=100,
        revision=revision,
        artifacts={
            "video": f"artifacts/{id}/{revision}/film.mp4",
            "thumbnail": f"artifacts/{id}/{revision}/thumbnail.png",
        },
    )
    db.save_episode(ep)
    return ep


def upload(videos):
    sync = R2Sync(videos.db, videos.config_loader, videos.client_factory)
    while sync.process_one():
        pass


def test_catalog_tracks_pending_uploaded_and_local_removal(library):
    config, app, videos, cloud = library
    ep = episode(config, videos.db)
    client = TestClient(app)
    row = client.get("/api/storage/r2/videos").json()["videos"][0]
    assert row["artifacts"]["video"]["state"] == "pending"
    assert row["artifacts"]["video"]["r2_url"] is None
    assert row["artifacts"]["video"]["local_url"]
    upload(videos)
    row = videos.list()["videos"][0]
    assert row["uploaded_files"] == row["total_files"] == 2
    token, file = row["id"], row["artifacts"]["video"]
    response = client.get(file["r2_url"], follow_redirects=False)
    assert response.status_code == 307 and response.headers["cache-control"] == "no-store"
    assert response.headers["location"].startswith("https://signed.example.invalid/ai-studio/files/")
    client.get(file["r2_url"] + "?download=true", follow_redirects=False)
    assert cloud.signed[-1]["ResponseContentDisposition"].startswith("attachment;")
    assert cloud.signed[-1]["ResponseContentType"] == "video/mp4"
    link = client.get(f"/api/storage/r2/videos/{token}/link/video")
    assert link.json()["expires_in"] == 900 and link.headers["cache-control"] == "no-store"
    Path(config.data_dir / ep.artifacts["video"]).unlink()
    after = videos.list()["videos"][0]["artifacts"]["video"]
    assert after["local_url"] is None and after["r2_url"] == file["r2_url"]
    assert client.get(f"/api/storage/r2/videos/{token}/files/secret").status_code == 404
    assert client.get("/api/storage/r2/videos/not-a-video/files/video").status_code == 404


def test_cloud_only_video_survives_api_restart_without_local_episode(library, tmp_path):
    config, _, source, cloud = library
    episode(config, source.db)
    upload(source)
    other_root = tmp_path / "other-machine"
    other_root.mkdir()
    other_cfg = config.model_copy(update={"data_dir": other_root})
    other_db = Database(other_root / "studio.sqlite3")
    library = VideoLibrary(other_cfg, other_db, source.config_loader, source.client_factory)
    assert not library.list()["videos"]
    data = library.list(refresh=True)
    assert data["cloud_error"] is None and len(data["videos"]) == 1
    row = data["videos"][0]
    assert row["title"] == "Video kiểm tra lưu trữ" and not row["on_machine"]
    assert row["artifacts"]["video"]["local_url"] is None
    reopened = VideoLibrary(other_cfg, other_db, source.config_loader, source.client_factory)
    assert reopened.file_url(row["id"], "video").startswith("https://signed.example.invalid/")
    assert "secret" not in json.dumps(reopened.list())


def test_cloud_failure_preserves_local_catalog_and_safe_error(library):
    config, _, videos, cloud = library
    episode(config, videos.db)
    cloud.fail = True
    result = videos.list(refresh=True)
    assert len(result["videos"]) == 1 and result["cloud_error"]
    assert "do-not-expose-secret" not in json.dumps(result)


def test_cloud_manifest_allows_playback_while_local_receipt_is_still_pending(library):
    config, app, videos, _ = library
    episode(config, videos.db)
    upload(videos)
    videos.list(refresh=True)
    with videos.db.connect() as c:
        c.execute("UPDATE r2_uploads SET state='pending' WHERE key LIKE 'files/%'")
    row = videos.list()["videos"][0]
    assert row["artifacts"]["video"]["state"] == "uploaded"
    assert TestClient(app).get(row["artifacts"]["video"]["r2_url"], follow_redirects=False).status_code == 307


def test_manual_sync_and_new_content_do_not_reuse_old_receipt(library):
    config, app, videos, _ = library
    videos.db.r2_auto_upload = False
    ep = episode(config, videos.db)
    client = TestClient(app)
    assert videos.list()["videos"][0]["artifacts"]["video"]["state"] == "local"
    url = f"/api/storage/r2/episodes/{ep.id}/sync"
    assert client.post(url).status_code == 400
    videos.db.r2_auto_upload = True
    assert client.post(url).json()["queued"]
    upload(videos)
    old = videos.list()["videos"][0]
    (config.data_dir / ep.artifacts["video"]).write_bytes(b"different current render")
    client.post(url)
    current = next(v for v in videos.list()["videos"] if v["on_machine"])
    assert current["id"] != old["id"]
    assert current["artifacts"]["video"]["state"] == "pending"
    assert current["artifacts"]["video"]["r2_url"] is None


def test_upgrade_backfills_existing_manifest_sources(library):
    config, _, videos, _ = library
    episode(config, videos.db)
    upload(videos)
    with videos.db.connect() as c:
        c.execute("DROP TABLE r2_sources")
    upgraded = Database(videos.db.path, r2_auto_upload=True)
    result = VideoLibrary(config, upgraded).list()
    assert result["videos"][0]["artifacts"]["video"]["state"] == "uploaded"


@pytest.mark.parametrize(
    "ref",
    [
        {"source": "artifacts/x/1/film.mp4", "sha256": "a" * 64, "key": "../../.env.r2"},
        {"source": "artifacts/../.env.r2", "sha256": "a" * 64, "key": "files/" + "a" * 64 + "/.env.r2"},
        {
            "source": "https://evil.invalid/film.mp4",
            "sha256": "a" * 64,
            "key": "files/" + "a" * 64 + "/film.mp4",
        },
    ],
)
def test_cloud_manifest_cannot_sign_arbitrary_objects(library, ref):
    _, _, videos, _ = library
    manifest = {
        "schema_version": 1,
        "kind": "video",
        "body": {"episode_id": "x", "revision": 1, "artifacts": {"video": ref["source"]}},
        "files": [ref],
    }
    assert videos._parse(manifest, 100, "ai-studio") is None
