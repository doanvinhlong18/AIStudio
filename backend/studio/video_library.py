"""Durable, verified R2 exports; final media and deletion have one owner at a time."""

import asyncio
import hashlib
import json
import time

from .db import Conflict
from .models import Status, VideoFile, VideoLibraryItem, VideoManifest
from .r2 import FILENAMES, R2Connection, R2Store, sha256_file


class DeleteRequested(Exception):
    pass


class VideoLibrary:
    def __init__(self, cfg, db, store_factory=R2Store):
        self.cfg, self.db, self.store_factory = cfg, db, store_factory
        self.connection = R2Connection(cfg)
        self._hashes = {}
        with db.connect() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS video_library(
                    id TEXT PRIMARY KEY,scope TEXT NOT NULL,episode_id TEXT NOT NULL,revision INTEGER NOT NULL,
                    manifest TEXT NOT NULL,local_files TEXT NOT NULL,state TEXT NOT NULL,action TEXT NOT NULL DEFAULT 'upload',
                    progress INTEGER NOT NULL DEFAULT 0,error TEXT,remote_ready INTEGER NOT NULL DEFAULT 0,
                    local_pruned INTEGER NOT NULL DEFAULT 0,attempts INTEGER NOT NULL DEFAULT 0,
                    available_at REAL NOT NULL,owner TEXT,lease_until REAL,created_at REAL NOT NULL,updated_at REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS video_library_pending ON video_library(scope,state,available_at);
            """)

    def get(self, id):
        with self.db.connect() as c:
            row = c.execute(
                "SELECT * FROM video_library WHERE id=? AND scope=?", (id, self.connection.scope())
            ).fetchone()
        if not row:
            raise KeyError(id)
        return dict(row)

    def path(self, relative):
        path = (self.cfg.data_dir / relative).resolve()
        if not path.is_relative_to((self.cfg.data_dir / "artifacts").resolve()):
            raise ValueError("File video phải nằm trong thư mục xuất của studio")
        return path

    def digest(self, path):
        stat = path.stat()
        stamp = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if path not in self._hashes or self._hashes[path][0] != stamp:
            self._hashes[path] = (stamp, sha256_file(path))
        return self._hashes[path][1]

    def view(self, row):
        manifest = VideoManifest.model_validate_json(row["manifest"])
        paths = json.loads(row["local_files"])
        return VideoLibraryItem(
            **{
                k: getattr(manifest, k)
                for k in (
                    "id",
                    "episode_id",
                    "revision",
                    "title",
                    "duration",
                    "created_at",
                    "human_approved",
                    "files",
                )
            },
            state=row["state"],
            progress=row["progress"],
            error=row["error"],
            local_available=bool(paths.get("video") and self.path(paths["video"]).is_file()),
            remote_available=bool(row["remote_ready"]),
            deletion_requested=row["action"] == "delete",
            local_pruned=bool(row["local_pruned"]),
        )

    def list(self):
        with self.db.connect() as c:
            rows = c.execute(
                "SELECT * FROM video_library WHERE scope=? AND state!='deleted' ORDER BY created_at DESC",
                (self.connection.scope(),),
            ).fetchall()
        return [self.view(dict(row)) for row in rows]

    def reconcile(self):
        for value in self.db.list("episodes"):
            ep = self.db.episode(value["id"])
            if (
                ep.status in {Status.VIDEO_REVIEW, Status.APPROVED}
                and ep.qa
                and ep.qa.passed
                and ep.artifacts.get("video")
            ):
                self.register(ep)

    def register(self, ep):
        scope = self.connection.scope()
        with self.db.connect() as c:
            previous = c.execute(
                "SELECT * FROM video_library WHERE scope=? AND episode_id=? AND revision=? ORDER BY created_at DESC LIMIT 1",
                (scope, ep.id, ep.revision),
            ).fetchone()
        video = self.path(ep.artifacts["video"])
        if previous:
            old = VideoManifest.model_validate_json(previous["manifest"])
            matching = not video.is_file() or next(
                f.sha256 for f in old.files if f.role == "video"
            ) == self.digest(video)
            if matching:
                if (
                    previous["state"] != "deleted"
                    and previous["action"] != "delete"
                    and old.human_approved != (ep.status == Status.APPROVED)
                ):
                    old.human_approved = ep.status == Status.APPROVED
                    with self.db.connect() as c:
                        c.execute(
                            "UPDATE video_library SET manifest=?,state=CASE WHEN state='ready' THEN 'queued' ELSE state END,updated_at=? WHERE id=? AND action='upload'",
                            (old.model_dump_json(), time.time(), old.id),
                        )
                return old.id
        if not video.is_file():
            return None
        files, paths = [], {}
        for role, relative in ep.artifacts.items():
            if role in FILENAMES:
                path = self.path(relative)
                if path.is_file():
                    files.append(VideoFile(role=role, size=path.stat().st_size, sha256=self.digest(path)))
                    paths[role] = relative
        sha = next(file.sha256 for file in files if file.role == "video")
        id = hashlib.sha256(json.dumps([scope, ep.id, ep.revision, sha]).encode()).hexdigest()[:32]
        now = time.time()
        manifest = VideoManifest(
            id=id,
            episode_id=ep.id,
            revision=ep.revision,
            title=ep.script.title if ep.script else ep.idea[:150],
            duration=ep.duration,
            created_at=now,
            human_approved=ep.status == Status.APPROVED,
            files=files,
        )
        state = "queued" if self.connection.status().configured else "waiting_connection"
        with self.db.connect() as c:
            changed = c.execute(
                "INSERT OR IGNORE INTO video_library(id,scope,episode_id,revision,manifest,local_files,state,available_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    id,
                    scope,
                    ep.id,
                    ep.revision,
                    manifest.model_dump_json(),
                    json.dumps(paths),
                    state,
                    now,
                    now,
                    now,
                ),
            ).rowcount
        if changed:
            self.db.event("video.queued", {"id": id}, ep.id)
        return id

    def retry(self, id):
        self.get(id)
        with self.db.connect() as c:
            c.execute(
                "UPDATE video_library SET state=CASE WHEN action='delete' THEN 'deleting' ELSE 'queued' END,attempts=0,error=NULL,available_at=?,updated_at=? WHERE id=? AND state IN ('error','waiting_connection')",
                (time.time(), time.time(), id),
            )
        return self.view(self.get(id))

    def delete(self, id):
        row = self.get(id)
        if row["state"] != "deleted":
            with self.db.connect() as c:
                c.execute(
                    "UPDATE video_library SET state='deleting',action='delete',attempts=0,error=NULL,progress=0,available_at=?,updated_at=? WHERE id=?",
                    (time.time(), time.time(), id),
                )
            self.db.event("video.deleting", {"id": id}, row["episode_id"])
        return self.view(self.get(id))

    def claim(self, owner, lease=30):
        status = self.connection.status()
        if not status.configured:
            return None
        now = time.time()
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                "SELECT * FROM video_library WHERE scope=? AND state IN ('waiting_connection','queued','uploading','deleting') AND available_at<=? AND (owner IS NULL OR lease_until<?) AND (action='delete' OR ?=1) ORDER BY CASE WHEN action='delete' THEN 0 ELSE 1 END,created_at LIMIT 1",
                (self.connection.scope(), now, now, int(status.enabled)),
            ).fetchone()
            if not row:
                return None
            state = "deleting" if row["action"] == "delete" else "uploading"
            c.execute(
                "UPDATE video_library SET state=?,owner=?,lease_until=?,updated_at=? WHERE id=?",
                (state, owner, now + lease, now, row["id"]),
            )
        return self.get(row["id"])

    def heartbeat(self, id, owner):
        with self.db.connect() as c:
            return (
                c.execute(
                    "UPDATE video_library SET lease_until=? WHERE id=? AND owner=?",
                    (time.time() + 30, id, owner),
                ).rowcount
                == 1
            )

    def ensure(self, id, owner, action=None, stopping=None):
        row = self.get(id)
        if row["owner"] != owner or (row["lease_until"] or 0) < time.time():
            raise Conflict("Công việc R2 đã chuyển sang worker khác")
        if stopping and stopping.is_set():
            raise InterruptedError("Worker đang dừng")
        if action and row["action"] != action:
            raise DeleteRequested()
        return row

    def prune(self, row, manifest, delete=False):
        paths = json.loads(row["local_files"])
        for file in manifest.files:
            if file.role not in paths or (not delete and file.role in {"metadata", "timeline"}):
                continue
            path = self.path(paths[file.role])
            if path.is_file() and path.stat().st_size == file.size and sha256_file(path) == file.sha256:
                path.unlink()
        with self.db.connect() as c:
            c.execute("UPDATE video_library SET local_pruned=1 WHERE id=?", (row["id"],))

    def process(self, row, owner, stopping=None):
        connection = self.connection.load()
        scope = json.dumps([connection[k] for k in ("account_id", "bucket", "prefix")], separators=(",", ":"))
        if row["scope"] != scope:
            raise ValueError("Cấu hình R2 đã đổi; giữ lại công việc của bucket cũ")
        store = self.store_factory(connection)
        manifest = VideoManifest.model_validate_json(row["manifest"])
        if row["action"] == "delete":
            store.delete_video(manifest, lambda: self.ensure(row["id"], owner, "delete", stopping))
            self.ensure(row["id"], owner, "delete", stopping)
            self.prune(row, manifest, delete=True)
            with self.db.connect() as c:
                changed = c.execute(
                    "UPDATE video_library SET state='deleted',remote_ready=0,progress=100,error=NULL,owner=NULL,lease_until=NULL,updated_at=? WHERE id=? AND owner=? AND action='delete'",
                    (time.time(), row["id"], owner),
                ).rowcount
                if not changed:
                    raise Conflict("Công việc xóa đã chuyển sang worker khác")
                episode = c.execute(
                    "SELECT body FROM documents WHERE collection='episodes' AND id=? AND version=1",
                    (manifest.episode_id,),
                ).fetchone()
                if episode:
                    value = json.loads(episode[0])
                    paths = json.loads(row["local_files"])
                    if value["revision"] == manifest.revision and all(
                        value.get("artifacts", {}).get(k) == v for k, v in paths.items()
                    ):
                        value["artifacts"] = {k: v for k, v in value["artifacts"].items() if k not in paths}
                        c.execute(
                            "UPDATE documents SET body=? WHERE collection='episodes' AND id=? AND version=1",
                            (json.dumps(value), manifest.episode_id),
                        )
            self.db.event("video.deleted", {"id": row["id"]}, manifest.episode_id)
            return
        paths = json.loads(row["local_files"])
        total = sum(f.size for f in manifest.files)
        done, last = 0, 0

        def progress(count):
            nonlocal done, last
            self.ensure(row["id"], owner, "upload", stopping)
            done += count
            if time.time() - last >= 0.5:
                last = time.time()
                with self.db.connect() as c:
                    c.execute(
                        "UPDATE video_library SET progress=? WHERE id=? AND owner=? AND action='upload'",
                        (min(99, int(done / max(1, total) * 100)), row["id"], owner),
                    )

        for file in manifest.files:
            self.ensure(row["id"], owner, "upload", stopping)
            path = (
                self.path(paths[file.role])
                if file.role in paths
                else self.cfg.data_dir / "artifacts/missing-export"
            )
            store.upload(manifest, file, path, progress)
        self.ensure(row["id"], owner, "upload", stopping)
        store.publish(manifest)
        self.ensure(row["id"], owner, "upload", stopping)
        with self.db.connect() as c:
            changed = c.execute(
                "UPDATE video_library SET state='ready',remote_ready=1,progress=100,error=NULL,updated_at=? WHERE id=? AND owner=? AND action='upload' AND manifest=?",
                (time.time(), row["id"], owner, row["manifest"]),
            ).rowcount
        if not changed:
            self.ensure(row["id"], owner, "upload", stopping)
            with self.db.connect() as c:
                c.execute(
                    "UPDATE video_library SET state='queued',remote_ready=1,owner=NULL,lease_until=NULL WHERE id=? AND owner=? AND action='upload'",
                    (row["id"], owner),
                )
            return
        if connection.get("prune_local", True):
            self.prune(row, manifest)
        with self.db.connect() as c:
            c.execute(
                "UPDATE video_library SET owner=NULL,lease_until=NULL WHERE id=? AND owner=?",
                (row["id"], owner),
            )
        self.db.event("video.ready", {"id": row["id"]}, manifest.episode_id)

    async def run_once(self, owner, stopping):
        row = self.claim(owner)
        if not row:
            return False
        task = asyncio.create_task(asyncio.to_thread(self.process, row, owner, stopping))
        try:
            while not task.done():
                await asyncio.wait([task], timeout=2)
                self.heartbeat(row["id"], owner)
            await task
        except (DeleteRequested, InterruptedError):
            with self.db.connect() as c:
                c.execute(
                    "UPDATE video_library SET state=CASE WHEN action='delete' THEN 'deleting' ELSE 'queued' END,owner=NULL,lease_until=NULL WHERE id=? AND owner=?",
                    (row["id"], owner),
                )
        except Conflict:
            pass
        except Exception as exc:
            with self.db.connect() as c:
                current = c.execute(
                    "SELECT attempts,action FROM video_library WHERE id=? AND owner=?", (row["id"], owner)
                ).fetchone()
                if current:
                    retry = current["attempts"] < 2
                    state = ("deleting" if current["action"] == "delete" else "queued") if retry else "error"
                    c.execute(
                        "UPDATE video_library SET state=?,error=?,attempts=attempts+1,available_at=?,owner=NULL,lease_until=NULL,updated_at=? WHERE id=? AND owner=?",
                        (
                            state,
                            R2Store.safe_error(exc),
                            time.time() + min(60, 10 * (current["attempts"] + 1)),
                            time.time(),
                            row["id"],
                            owner,
                        ),
                    )
            self.db.event("video.error", {"id": row["id"]}, row["episode_id"])
        return True

    def sync_remote(self):
        if not self.connection.status().configured:
            raise ValueError("Nhập và kiểm tra kết nối R2 trước khi đồng bộ")
        store = self.store_factory(self.connection.load())
        scope, now = self.connection.scope(), time.time()
        seen = set()
        for manifest in store.manifests():
            if not all(store.exists(store.key(manifest.id, f.role)) for f in manifest.files):
                continue
            seen.add(manifest.id)
            with self.db.connect() as c:
                old = c.execute("SELECT state FROM video_library WHERE id=?", (manifest.id,)).fetchone()
                if old:
                    continue
                c.execute(
                    "INSERT INTO video_library(id,scope,episode_id,revision,manifest,local_files,state,progress,remote_ready,available_at,created_at,updated_at) VALUES(?,?,?,?,?,'{}','ready',100,1,?,?,?)",
                    (
                        manifest.id,
                        scope,
                        manifest.episode_id,
                        manifest.revision,
                        manifest.model_dump_json(),
                        now,
                        manifest.created_at,
                        now,
                    ),
                )
        with self.db.connect() as c:
            ready = c.execute(
                "SELECT id FROM video_library WHERE scope=? AND state='ready'", (scope,)
            ).fetchall()
        for row in ready:
            if row["id"] not in seen and not store.exists(store.key(row["id"], "manifest")):
                with self.db.connect() as c:
                    c.execute(
                        "UPDATE video_library SET state='deleted',remote_ready=0,updated_at=? WHERE id=? AND state='ready' AND action='upload'",
                        (now, row["id"]),
                    )
        self.db.event("video.synced", {"count": len(seen)})
        return {"count": len(seen)}

    def file_url(self, id, role, download=False):
        row = self.get(id)
        if row["state"] in {"deleted", "deleting"} or row["action"] == "delete":
            raise KeyError(id)
        if not row["remote_ready"]:
            paths = json.loads(row["local_files"])
            if role in paths and self.path(paths[role]).is_file():
                return self.path(paths[role])
            raise ValueError("Video chưa tải lên xong")
        return self.store_factory(self.connection.load()).url(
            VideoManifest.model_validate_json(row["manifest"]), role, download
        )

    def remote_for_path(self, relative, download=False):
        with self.db.connect() as c:
            rows = c.execute(
                "SELECT * FROM video_library WHERE scope=? AND remote_ready=1 AND action='upload' AND state NOT IN ('deleted','deleting')",
                (self.connection.scope(),),
            ).fetchall()
        for row in rows:
            for role, path in json.loads(row["local_files"]).items():
                if path == relative:
                    return self.file_url(row["id"], role, download)
        return None
