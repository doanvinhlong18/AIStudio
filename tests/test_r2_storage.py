import hashlib
import io
from datetime import datetime, timezone

import pytest

from scripts.r2_storage import client, configure, download, load_config, objects


ACCOUNT = "a" * 32


def test_config_is_local_and_secret_repr_is_redacted(tmp_path):
    path = tmp_path / ".env.r2"
    project_env = tmp_path / ".env"
    project_env.write_text("STUDIO_RUNTIME=native\n", encoding="utf-8")
    config = configure(ACCOUNT, "ai-studio", path=path)
    assert not config.summary()["access_key_configured"]
    assert project_env.read_text(encoding="utf-8") == "STUDIO_RUNTIME=native\n"
    path.write_text(path.read_text(encoding="utf-8").replace('R2_ACCESS_KEY_ID=""', 'R2_ACCESS_KEY_ID="unit-test-access"').replace('R2_SECRET_ACCESS_KEY=""', 'R2_SECRET_ACCESS_KEY="unit-test-secret"'), encoding="utf-8")
    config = load_config(path)
    assert config.summary()["secret_key_configured"]
    assert "unit-test-secret" not in repr(config)
    assert "unit-test-access" not in repr(config)
    assert configure(ACCOUNT, "ai-studio", path=path).secret_access_key == "unit-test-secret"
    assert not configure("b" * 32, "ai-studio", path=path).secret_access_key


def test_missing_keys_and_wrong_endpoint_stop_before_sdk_calls(tmp_path):
    config = configure(ACCOUNT, "ai-studio", path=tmp_path / ".env.r2")
    with pytest.raises(ValueError, match="Chưa có"):
        client(config)
    config.access_key_id, config.secret_access_key = "test-only-access", "test-only-secret"
    config.endpoint = "https://untrusted.example"
    with pytest.raises(ValueError, match="khớp account"):
        client(config)


class Body:
    def __init__(self, data):
        self.stream = io.BytesIO(data)

    def iter_chunks(self, chunk_size):
        while value := self.stream.read(chunk_size):
            yield value


class Storage:
    def __init__(self, data=b"controlled backup fixture", sha=None, expected_size=None):
        self.data, self.sha, self.expected_size = data, sha, expected_size
        self.calls = []

    def get_object(self, **kwargs):
        self.calls.append(kwargs)
        return {"Body": Body(self.data), "ContentLength": len(self.data) if self.expected_size is None else self.expected_size,
                "Metadata": {"sha256": self.sha} if self.sha else {}}


def test_download_verifies_file_and_preserves_existing_destination(tmp_path):
    storage = Storage(sha=hashlib.sha256(b"controlled backup fixture").hexdigest())
    result = download(storage, "ai-studio", "backups/library.zip", root=tmp_path)
    assert result["remote_sha256_verified"] and not result["restored_live_database"]
    assert (tmp_path / result["path"]).read_bytes() == storage.data
    with pytest.raises(ValueError, match="đã có"):
        download(storage, "ai-studio", "backups/library.zip", root=tmp_path)
    assert len(storage.calls) == 1


@pytest.mark.parametrize("key,name", [("../studio.sqlite3", None), ("library.zip", "../../studio.sqlite3"), ("library.zip", "/outside-file.zip")])
def test_remote_keys_and_output_paths_cannot_escape_download_staging(tmp_path, key, name):
    storage = Storage()
    with pytest.raises(ValueError):
        download(storage, "ai-studio", key, name, root=tmp_path)
    assert not storage.calls


@pytest.mark.parametrize("kwargs", [{"sha": "0" * 64}, {"expected_size": 99999}])
def test_incomplete_or_wrong_hash_is_not_published(tmp_path, kwargs):
    with pytest.raises(ValueError):
        download(Storage(**kwargs), "ai-studio", "library.zip", root=tmp_path)
    assert not (tmp_path / "data/r2-downloads/library.zip").exists()


def test_listing_keeps_real_key_size_and_date():
    class Pages:
        def paginate(self, **kwargs):
            assert kwargs["Bucket"] == "ai-studio" and kwargs["Prefix"] == "backups/"
            return [{"Contents": [{"Key": "backups/library.zip", "Size": 15,
                                   "LastModified": datetime(2026, 12, 30, tzinfo=timezone.utc)}]}]

    class Client:
        def get_paginator(self, name):
            assert name == "list_objects_v2"
            return Pages()

    listing = objects(Client(), "ai-studio", "backups/", 10)
    assert listing == [{"key": "backups/library.zip", "bytes": 15, "modified_at": "2026-12-30T00:00:00+00:00"}]
