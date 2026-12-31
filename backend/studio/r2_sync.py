"""Durable media uploads; generating/reviewing media does not depend on R2 availability."""

import hashlib
import io
import json
import mimetypes
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from .r2 import client, load_config

SCHEMA = """
CREATE TABLE IF NOT EXISTS r2_uploads (
    key TEXT PRIMARY KEY, path TEXT, payload TEXT, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
    available_at REAL NOT NULL DEFAULT 0, updated_at REAL NOT NULL,
    object_key TEXT, url TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS r2_sources (source TEXT PRIMARY KEY, key TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS r2_video_catalog (id TEXT PRIMARY KEY, body TEXT NOT NULL);
INSERT OR IGNORE INTO r2_sources(source,key)
    SELECT json_extract(f.value,'$.source'), json_extract(f.value,'$.key')
    FROM r2_uploads m, json_each(m.payload,'$.files') f
    WHERE m.payload IS NOT NULL AND json_type(f.value,'$.source')='text'
      AND json_type(f.value,'$.key')='text'
    ORDER BY m.rowid DESC;
"""


def _record(c, key, sha, size, *, path=None, payload=None):
    c.execute("INSERT OR IGNORE INTO r2_uploads(key,path,payload,sha256,bytes,updated_at) VALUES(?,?,?,?,?,?)",
              (key, str(path) if path else None, payload, sha, size, time.time()))
    return {"key": key, "sha256": sha, "bytes": size}


def queue_file(c, db, source):
    if not db.r2_auto_upload:
        return None
    root = db.path.parent.resolve()
    source = Path(source).resolve()
    relative = source.relative_to(root)
    if relative.parts[0] not in {"artifacts", "library", "jobs"} or source.suffix.lower() not in {
        ".png", ".jpg", ".jpeg", ".webp", ".svg", ".mp4", ".wav", ".mp3", ".srt", ".json"
    }:
        raise ValueError("Chỉ đồng bộ file media trong artifacts/library/jobs")
    spool = root / "runtime/r2-spool"
    spool.mkdir(parents=True, exist_ok=True)
    partial = spool / (uuid.uuid4().hex + ".partial")
    checksum, size = hashlib.sha256(), 0
    try:
        with source.open("rb") as src, partial.open("xb") as dst:
            while chunk := src.read(1024 * 1024):
                dst.write(chunk)
                checksum.update(chunk)
                size += len(chunk)
        sha = checksum.hexdigest()
        key = f"files/{sha}/{source.name}"
        c.execute("INSERT INTO r2_sources VALUES(?,?) ON CONFLICT(source) DO UPDATE SET key=excluded.key",
                  (relative.as_posix(), key))
        existing = c.execute("SELECT state FROM r2_uploads WHERE key=?", (key,)).fetchone()
        if existing and existing["state"] == "uploaded":
            return {"key": key, "sha256": sha, "bytes": size, "source": relative.as_posix()}
        snapshot = spool / (sha + "-" + source.name)
        partial.replace(snapshot)
        return {**_record(c, key, sha, size, path=snapshot), "source": relative.as_posix()}
    finally:
        partial.unlink(missing_ok=True)


def queue_manifest(c, db, kind, body, files=()):
    if not db.r2_auto_upload:
        return
    payload = json.dumps({"schema_version": 1, "kind": kind, "body": body, "files": list(files)},
                         ensure_ascii=False, sort_keys=True)
    raw = payload.encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    _record(c, f"manifests/{kind}/{sha}.json", sha, len(raw), payload=payload)


def queue_document(c, db, collection, body):
    if not db.r2_auto_upload or collection not in {"parts", "characters", "episodes", "character_voices", "character_names"}:
        return
    files = []
    if collection == "parts" and body.get("image"):
        files.append(queue_file(c, db, db.path.parent / body["image"]["path"]))
    if collection == "episodes":
        # Final exports use the verified video queue; keep source/scene backups separate.
        if db.r2_managed_videos:
            body = {**body, "artifacts": {}}
        for name in body.get("artifacts", {}).values():
            files.append(queue_file(c, db, db.path.parent / name))
        for preview in body.get("scene_previews", {}).values():
            name = preview["path"]
            stored = c.execute("SELECT q.key,q.sha256,q.bytes FROM r2_sources s JOIN r2_uploads q ON q.key=s.key "
                               "WHERE s.source=? AND q.sha256=?", (name, preview["sha256"])).fetchone()
            files.append({**dict(stored), "source": name} if stored else queue_file(c, db, db.path.parent / name))
    queue_manifest(c, db, collection, body, files)


def status(db):
    with db.connect() as c:
        counts = {r["state"]: r["n"] for r in c.execute("SELECT state,COUNT(*) n FROM r2_uploads GROUP BY state")}
        recent = [dict(r) for r in c.execute(
            "SELECT key,state,attempts,bytes,object_key,url,error FROM r2_uploads ORDER BY updated_at DESC LIMIT 20")]
    return {"enabled": db.r2_auto_upload, "pending": counts.get("pending", 0),
            "uploaded": counts.get("uploaded", 0), "recent": recent}


class R2Sync:
    def __init__(self, db, config_loader=load_config, client_factory=client):
        self.db, self.config_loader, self.client_factory = db, config_loader, client_factory

    def process_one(self):
        if not self.db.r2_auto_upload:
            return False
        with self.db.connect() as c:
            row = c.execute("SELECT * FROM r2_uploads q WHERE state='pending' AND available_at<=? "
                            "AND NOT EXISTS (SELECT 1 FROM json_each(json_extract(q.payload,'$.files')) f "
                            "JOIN r2_uploads d ON d.key=json_extract(f.value,'$.key') WHERE d.state!='uploaded') "
                            "ORDER BY updated_at,key LIMIT 1", (time.time(),)).fetchone()
        if not row:
            return False
        try:
            cfg = self.config_loader().validate(credentials=True)
            s3 = self.client_factory(cfg)
            key = cfg.key_prefix + "/" + row["key"]
            source = io.BytesIO(row["payload"].encode("utf-8")) if row["payload"] is not None else Path(row["path"]).open("rb")
            with source:
                source.seek(0, 2)
                size = source.tell()
                source.seek(0)
                checksum = hashlib.file_digest(source, "sha256").hexdigest()
                if checksum != row["sha256"] or size != row["bytes"]:
                    raise ValueError("Upload snapshot checksum mismatch")
                source.seek(0)
                s3.upload_fileobj(source, cfg.bucket, key, ExtraArgs={
                    "ContentType": mimetypes.guess_type(row["key"])[0] or "application/octet-stream",
                    "Metadata": {"sha256": checksum}})
            head = s3.head_object(Bucket=cfg.bucket, Key=key)
            if head["ContentLength"] != row["bytes"] or head.get("Metadata", {}).get("sha256") != row["sha256"]:
                raise ValueError("Remote upload verification failed")
            url = cfg.public_url.rstrip("/") + "/" + quote(key, safe="/") if cfg.public_url else None
            with self.db.connect() as c:
                c.execute("UPDATE r2_uploads SET state='uploaded',attempts=attempts+1,updated_at=?,object_key=?,url=?,error=NULL WHERE key=?",
                          (time.time(), key, url, row["key"]))
            if row["path"]:
                Path(row["path"]).unlink(missing_ok=True)
            self.db.event("r2.uploaded", {"key": key, "bytes": row["bytes"], "url": url})
        except Exception as exc:
            # SDK errors can include signed URLs/headers. Persist only a safe class name.
            error = "R2 upload failed (" + type(exc).__name__ + ")"
            with self.db.connect() as c:
                c.execute("UPDATE r2_uploads SET attempts=attempts+1,error=?,available_at=?,updated_at=? "
                          "WHERE key=? AND state='pending'",
                          (error, time.time() + min(300, 5 * 2 ** min(row["attempts"], 6)), time.time(), row["key"]))
            self.db.event("r2.retry", {"key": row["key"], "error": error})
        return True
