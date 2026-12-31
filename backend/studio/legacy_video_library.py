"""Video catalogue combining local episodes, upload receipts and validated R2 manifests."""

import hashlib
import json
import math
import mimetypes
import re
import threading
import time
from pathlib import PurePosixPath
from urllib.parse import quote

from .r2 import client, load_config
from .r2_sync import queue_document

ARTIFACTS = {"video", "thumbnail", "subtitles", "metadata", "timeline"}
SUFFIXES = {
    "video": {".mp4"},
    "thumbnail": {".png", ".jpg", ".jpeg", ".webp"},
    "subtitles": {".srt"},
    "metadata": {".json"},
    "timeline": {".json"},
}


def identity(episode_id, revision, key):
    return hashlib.sha256(json.dumps([episode_id, revision, key]).encode()).hexdigest()[:32]


def number(value, default=0):
    return value if type(value) in (int, float) and math.isfinite(value) else default


class VideoLibrary:
    def __init__(self, config, db, config_loader=load_config, client_factory=client):
        self.config, self.db = config, db
        self.config_loader, self.client_factory = config_loader, client_factory
        with db.connect() as c:
            self.cloud = {r["id"]: json.loads(r["body"]) for r in c.execute("SELECT * FROM r2_video_catalog")}
        self.cloud_error, self.checked_at = None, None
        self.has_more = False
        self.lock = threading.Lock()

    def _local(self):
        with self.db.connect() as c:
            sources = {
                r["source"]: dict(r)
                for r in c.execute("SELECT s.source,u.* FROM r2_sources s JOIN r2_uploads u ON u.key=s.key")
            }
        result = {}
        root = self.config.data_dir.resolve()
        for ep in self.db.list("episodes"):
            artifacts = ep.get("artifacts", {})
            if not artifacts.get("video"):
                continue
            video = sources.get(artifacts["video"], {})
            token = identity(ep["id"], ep["revision"], video.get("key", artifacts["video"]))
            files, keys, file_keys = {}, {}, {}
            for name, relative in artifacts.items():
                if name not in ARTIFACTS:
                    continue
                path = (root / relative).resolve()
                local = path.is_relative_to(root / "artifacts") and path.is_file()
                receipt = sources.get(relative, {})
                # A receipt is authoritative for the version captured by queue_file, including after local removal.
                ready = receipt.get("state") == "uploaded" and bool(receipt.get("object_key"))
                state = (
                    "uploaded"
                    if ready
                    else "retrying"
                    if receipt.get("error")
                    else "pending"
                    if receipt
                    else "local"
                )
                files[name] = {
                    "state": state,
                    "bytes": receipt.get("bytes", path.stat().st_size if local else 0),
                    "local_url": "/api/files/" + quote(relative, safe="/") if local else None,
                    "r2_url": f"/api/storage/r2/videos/{token}/files/{name}" if ready else None,
                    "public_url": receipt.get("url") if ready else None,
                    "error": "Tải lên chưa thành công; hệ thống sẽ tự thử lại."
                    if receipt.get("error")
                    else None,
                }
                if ready:
                    keys[name] = receipt["object_key"]
                if receipt:
                    file_keys[name] = receipt["key"]
            result[token] = {
                "id": token,
                "episode_id": ep["id"],
                "revision": ep["revision"],
                "title": (ep.get("script") or {}).get("title") or ep["idea"],
                "status": ep["status"],
                "duration": ep.get("duration", 0),
                "created_at": ep["created_at"],
                "on_machine": True,
                "artifacts": files,
                "_keys": keys,
                "_file_keys": file_keys,
            }
        return result

    def _parse(self, manifest, modified, prefix):
        if (
            not isinstance(manifest, dict)
            or manifest.get("schema_version") != 1
            or manifest.get("kind") not in {"video", "episodes"}
        ):
            return None
        body, refs = manifest.get("body"), manifest.get("files")
        if not isinstance(body, dict) or not isinstance(refs, list) or len(refs) > 32:
            return None
        episode_id = body.get("episode_id") if manifest["kind"] == "video" else body.get("id")
        revision, artifacts = body.get("revision"), body.get("artifacts")
        if not isinstance(episode_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", episode_id):
            return None
        if type(revision) is not int or revision < 1 or not isinstance(artifacts, dict):
            return None
        sources = {}
        for ref in refs:
            if not isinstance(ref, dict):
                continue
            source, key, sha = ref.get("source"), ref.get("key"), ref.get("sha256")
            if not all(isinstance(v, str) for v in (source, key, sha)) or not re.fullmatch(
                r"[a-f0-9]{64}", sha
            ):
                continue
            logical = PurePosixPath(source)
            if not source.startswith("artifacts/") or ".." in logical.parts or "\\" in source:
                continue
            if key == f"files/{sha}/{logical.name}":
                sources[source] = ref
        if (
            not isinstance(artifacts.get("video"), str)
            or artifacts["video"] not in sources
            or PurePosixPath(artifacts["video"]).suffix.lower() != ".mp4"
        ):
            return None
        token = identity(episode_id, revision, sources[artifacts["video"]]["key"])
        files, keys, file_keys = {}, {}, {}
        for name, source in artifacts.items():
            if (
                name not in ARTIFACTS
                or not isinstance(source, str)
                or source not in sources
                or PurePosixPath(source).suffix.lower() not in SUFFIXES[name]
            ):
                continue
            ref = sources[source]
            files[name] = {
                "state": "uploaded",
                "bytes": number(ref.get("bytes")),
                "local_url": None,
                "r2_url": f"/api/storage/r2/videos/{token}/files/{name}",
                "public_url": None,
                "error": None,
            }
            keys[name] = prefix + "/" + ref["key"]
            file_keys[name] = ref["key"]
        script = body.get("script") if isinstance(body.get("script"), dict) else {}
        title = script.get("title") or body.get("title") or body.get("idea") or episode_id
        return {
            "id": token,
            "episode_id": episode_id,
            "revision": revision,
            "title": str(title)[:500],
            "status": str(body.get("status", "video_review"))[:30],
            "duration": number(body.get("duration")),
            "created_at": number(body.get("created_at"), modified),
            "on_machine": False,
            "artifacts": files,
            "_keys": keys,
            "_file_keys": file_keys,
            "_modified": modified,
        }

    def _refresh(self, limit):
        if not self.lock.acquire(blocking=False):
            return
        try:
            cfg = self.config_loader().validate(credentials=True)
            s3 = self.client_factory(cfg)
            objects = []
            for kind in ("video", "episodes"):
                for page in s3.get_paginator("list_objects_v2").paginate(
                    Bucket=cfg.bucket, Prefix=cfg.key_prefix + f"/manifests/{kind}/"
                ):
                    objects.extend(
                        v
                        for v in page.get("Contents", [])
                        if v["Key"].endswith(".json") and v["Size"] <= 2_000_000
                    )
            objects.sort(key=lambda v: v["LastModified"], reverse=True)
            catalog = {}
            for obj in objects[:limit]:
                response = s3.get_object(Bucket=cfg.bucket, Key=obj["Key"])
                stream = response["Body"]
                try:
                    raw = stream.read(2_000_001)
                finally:
                    stream.close()
                if len(raw) > 2_000_000:
                    continue
                try:
                    row = self._parse(json.loads(raw), obj["LastModified"].timestamp(), cfg.key_prefix)
                except (ValueError, TypeError, KeyError):
                    continue
                if row:
                    catalog.setdefault(row["id"], row)
            self.cloud, self.cloud_error, self.checked_at = catalog, None, time.time()
            self.has_more = len(objects) > limit
            with self.db.connect() as c:
                c.execute("DELETE FROM r2_video_catalog")
                c.executemany(
                    "INSERT INTO r2_video_catalog VALUES(?,?)",
                    [(key, json.dumps(value)) for key, value in catalog.items()],
                )
        except Exception:
            # Never serialize SDK exceptions or signed headers to the browser.
            self.cloud_error = "Không đọc được danh sách R2. Kiểm tra kết nối và quyền truy cập bucket."
        finally:
            self.lock.release()

    def list(self, refresh=False, limit=100):
        if refresh:
            self._refresh(limit)
        result = dict(self.cloud)
        for token, local in self._local().items():
            cloud = result.get(token)
            if cloud:
                for name, remote in cloud["artifacts"].items():
                    current = local["artifacts"].get(name)
                    if current is None or local["_file_keys"].get(name) == cloud.get("_file_keys", {}).get(
                        name
                    ):
                        local["artifacts"][name] = {
                            **remote,
                            "local_url": current["local_url"] if current else None,
                        }
                        local["_keys"][name] = cloud["_keys"][name]
                local["_modified"] = cloud["_modified"]
            result[token] = local
        rows = sorted(result.values(), key=lambda r: (r["created_at"], r["revision"]), reverse=True)
        for row in rows:
            row["uploaded_files"] = sum(f["state"] == "uploaded" for f in row["artifacts"].values())
            row["total_files"] = len(row["artifacts"])
        public = [{k: v for k, v in row.items() if not k.startswith("_")} for row in rows]
        return {
            "enabled": self.db.r2_auto_upload,
            "videos": public,
            "cloud_error": self.cloud_error,
            "cloud_checked_at": self.checked_at,
            "has_more": self.has_more,
        }

    def file_url(self, token, name, download=False):
        if name not in ARTIFACTS:
            raise KeyError(name)
        local = self._local().get(token)
        cloud = self.cloud.get(token)
        key = local["_keys"].get(name) if local else None
        if (
            not key
            and cloud
            and (
                not local
                or name not in local["artifacts"]
                or local["_file_keys"].get(name) == cloud.get("_file_keys", {}).get(name)
            )
        ):
            key = cloud["_keys"].get(name)
        if not key:
            raise KeyError(token)
        cfg = self.config_loader().validate(credentials=True)
        # Only issue URLs for file objects referenced by our catalogue, within the configured prefix.
        if not key.startswith(cfg.key_prefix + "/files/"):
            raise ValueError("Video không thuộc cấu hình R2 hiện tại")
        params = {
            "Bucket": cfg.bucket,
            "Key": key,
            "ResponseContentType": mimetypes.guess_type(key)[0] or "application/octet-stream",
        }
        if download:
            params["ResponseContentDisposition"] = "attachment; filename*=UTF-8''" + quote(
                PurePosixPath(key).name, safe=""
            )
        return self.client_factory(cfg).generate_presigned_url("get_object", Params=params, ExpiresIn=900)

    def sync(self, episode_id):
        if not self.db.r2_auto_upload:
            raise ValueError("Tự lưu R2 đang tắt; bật cấu hình trước khi tải lên")
        ep = self.db.episode(episode_id)
        if not ep.artifacts.get("video"):
            raise ValueError("Tập phim chưa có video để lưu lên R2")
        root = self.config.data_dir.resolve()
        for relative in ep.artifacts.values():
            path = (root / relative).resolve()
            if not path.is_relative_to(root / "artifacts") or not path.is_file():
                raise ValueError("Một số file của video không còn trên máy để tải lên R2")
        with self.db.connect() as c:
            queue_document(c, self.db, "episodes", ep.model_dump(mode="json"))
            c.execute(
                "UPDATE r2_uploads SET available_at=0,error=NULL WHERE state='pending' AND key IN "
                "(SELECT key FROM r2_sources WHERE source IN (SELECT value FROM json_each(?)))",
                (json.dumps(list(ep.artifacts.values())),),
            )
