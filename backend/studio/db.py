import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from .models import EpisodeSpec, Job, Status
from .r2_sync import SCHEMA as R2_SCHEMA, queue_document, queue_file, queue_manifest


class Conflict(ValueError):
    pass


class PausedConflict(Conflict):
    pass


class Database:
    def __init__(self, path: Path, *, r2_auto_upload=False, r2_managed_videos=False):
        self.path = path
        self.r2_auto_upload = r2_auto_upload
        self.r2_managed_videos = r2_managed_videos
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.executescript(R2_SCHEMA)
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS documents (
                collection TEXT NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL,
                body TEXT NOT NULL, PRIMARY KEY(collection,id,version));
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, episode_id TEXT NOT NULL, revision INTEGER NOT NULL,
                stage TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                available_at REAL NOT NULL, lease_until REAL, owner TEXT, error TEXT,
                created_at REAL NOT NULL, updated_at REAL NOT NULL,
                UNIQUE(episode_id,revision,stage));
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL,
                episode_id TEXT, kind TEXT NOT NULL, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY, kind TEXT NOT NULL, path TEXT NOT NULL,
                metadata TEXT NOT NULL, hits INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS capabilities (name TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS archived_library (
                collection TEXT NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL,
                reason TEXT NOT NULL, PRIMARY KEY(collection,id,version));
            """)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def put(self, collection, obj, version=1):
        body = obj.model_dump(mode="json") if hasattr(obj, "model_dump") else obj
        with self.connect() as c:
            c.execute(
                "INSERT INTO documents VALUES(?,?,?,?) ON CONFLICT(collection,id,version) "
                "DO UPDATE SET body=excluded.body",
                (collection, body["id"], version, json.dumps(body)),
            )
            queue_document(c, self, collection, body)

    def get(self, collection, id, version=None):
        with self.connect() as c:
            row = c.execute(
                "SELECT body FROM documents WHERE collection=? AND id=? "
                + ("AND version=?" if version else "ORDER BY version DESC LIMIT 1"),
                (collection, id, version) if version else (collection, id),
            ).fetchone()
        if not row:
            raise KeyError(id)
        return json.loads(row[0])

    def list(self, collection, all_versions=False):
        with self.connect() as c:
            rows = c.execute(
                "SELECT body FROM documents d WHERE collection=? "
                + (
                    ""
                    if all_versions
                    else "AND version=(SELECT MAX(version) FROM documents x WHERE x.collection=d.collection AND x.id=d.id) "
                )
                + "ORDER BY id",
                (collection,),
            ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def episode(self, id):
        return EpisodeSpec.model_validate(self.get("episodes", id))

    def active_library(self, collection, all_versions=False):
        with self.connect() as c:
            archived = {
                (r["id"], r["version"])
                for r in c.execute(
                    "SELECT id,version FROM archived_library WHERE collection=?", (collection,)
                )
            }
        values = [
            v for v in self.list(collection, all_versions=True) if (v["id"], v["version"]) not in archived
        ]
        if all_versions:
            return values
        latest = {}
        for value in values:
            if value["id"] not in latest or latest[value["id"]]["version"] < value["version"]:
                latest[value["id"]] = value
        return list(latest.values())

    def require_active(self, collection, id, version):
        value = self.get(collection, id, version)
        with self.connect() as c:
            archived = c.execute(
                "SELECT 1 FROM archived_library WHERE collection=? AND id=? AND version=?",
                (collection, id, version),
            ).fetchone()
        if archived:
            raise ValueError(f"{id}@{version} đã ngừng sử dụng; chọn tài nguyên theo phong cách mới")
        return value

    def save_episode(self, episode, expected_revision=None, job_id=None, owner=None, operation_id=None):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if operation_id:
                receipt = c.execute(
                    "SELECT body FROM capabilities WHERE name=?", (f"scene-edit:{operation_id}",)
                ).fetchone()
                if receipt:
                    if json.loads(receipt[0])["episode_id"] != episode.id:
                        raise Conflict("Mã chỉnh sửa đã dùng cho tập khác")
                    return False
            if job_id:
                active = c.execute(
                    "SELECT 1 FROM jobs WHERE id=? AND owner=? AND state='running' AND lease_until>?",
                    (job_id, owner, time.time()),
                ).fetchone()
                if not active:
                    raise Conflict("Worker không còn sở hữu lease của công việc")
            row = c.execute(
                "SELECT body FROM documents WHERE collection='episodes' AND id=? AND version=1", (episode.id,)
            ).fetchone()
            if expected_revision is not None and row and json.loads(row[0])["revision"] != expected_revision:
                raise Conflict("Tập phim đã thay đổi trong khi xử lý; kết quả cũ bị bỏ qua.")
            if job_id and row and json.loads(row[0])["status"] == "paused":
                raise PausedConflict("Tập phim đã được tạm dừng")
            if row and json.loads(row[0])["revision"] != episode.revision:
                c.execute(
                    "INSERT OR IGNORE INTO documents VALUES('episode_history',?,?,?)",
                    (episode.id, json.loads(row[0])["revision"], row[0]),
                )
            c.execute(
                "INSERT INTO documents VALUES('episodes',?,1,?) ON CONFLICT(collection,id,version) "
                "DO UPDATE SET body=excluded.body",
                (episode.id, episode.model_dump_json()),
            )
            queue_document(c, self, "episodes", episode.model_dump(mode="json"))
            if operation_id:
                c.execute(
                    "INSERT INTO capabilities VALUES(?,?)",
                    (
                        f"scene-edit:{operation_id}",
                        json.dumps({"episode_id": episode.id, "revision": episode.revision}),
                    ),
                )
        return True

    def pause_episode(self, id):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                "SELECT body FROM documents WHERE collection='episodes' AND id=? AND version=1", (id,)
            ).fetchone()
            if not row:
                raise KeyError(id)
            ep = EpisodeSpec.model_validate_json(row[0])
            if ep.status != "running":
                raise ValueError("Chỉ có thể tạm dừng công việc đang chạy")
            ep.status = Status.PAUSED
            c.execute(
                "UPDATE documents SET body=? WHERE collection='episodes' AND id=? AND version=1",
                (ep.model_dump_json(), id),
            )
        return ep

    def event(self, kind, data, episode_id=None):
        with self.connect() as c:
            c.execute(
                "INSERT INTO events(at,episode_id,kind,data) VALUES(?,?,?,?)",
                (time.time(), episode_id, kind, json.dumps(data, ensure_ascii=False)),
            )

    def events(self, after=0, limit=100):
        with self.connect() as c:
            rows = c.execute("SELECT * FROM events WHERE id>? ORDER BY id LIMIT ?", (after, limit)).fetchall()
        return [{**dict(r), "data": json.loads(r["data"])} for r in rows]

    def enqueue(self, ep, stage):
        now = time.time()
        with self.connect() as c:
            c.execute(
                "INSERT OR IGNORE INTO jobs(id,episode_id,revision,stage,state,available_at,created_at,updated_at) "
                "VALUES(?,?,?,?,'queued',?,?,?)",
                (uuid.uuid4().hex, ep.id, ep.revision, stage, now, now, now),
            )
            row = c.execute(
                "SELECT * FROM jobs WHERE episode_id=? AND revision=? AND stage=?",
                (ep.id, ep.revision, stage),
            ).fetchone()
        return Job.model_validate({k: row[k] for k in Job.model_fields})

    def claim(self, owner, lease):
        now = time.time()
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute(
                "UPDATE jobs SET state='queued',owner=NULL,lease_until=NULL WHERE state='running' "
                "AND lease_until<?",
                (now,),
            )
            row = c.execute(
                "SELECT j.* FROM jobs j JOIN documents d ON d.collection='episodes' "
                "AND d.id=j.episode_id AND d.version=1 WHERE j.state='queued' AND j.available_at<=? "
                "AND json_extract(d.body,'$.status') NOT IN ('paused','attention') "
                "AND json_extract(d.body,'$.revision')=j.revision ORDER BY j.created_at LIMIT 1",
                (now,),
            ).fetchone()
            if not row:
                return None
            c.execute(
                "UPDATE jobs SET state='running',owner=?,lease_until=?,updated_at=? WHERE id=?",
                (owner, now + lease, now, row["id"]),
            )
        return Job.model_validate({**{k: row[k] for k in Job.model_fields}, "state": "running"})

    def heartbeat(self, job_id, owner, lease):
        with self.connect() as c:
            result = c.execute(
                "UPDATE jobs SET lease_until=?,updated_at=? WHERE id=? AND owner=? AND state='running'",
                (time.time() + lease, time.time(), job_id, owner),
            )
            return result.rowcount == 1

    def finish(self, id, owner, state="completed", error=None, delay=0):
        with self.connect() as c:
            c.execute(
                "UPDATE jobs SET state=?,error=?,lease_until=NULL,owner=NULL,updated_at=?,available_at=?,"
                "attempts=attempts+1 WHERE id=? AND owner=?",
                (state, error, time.time(), time.time() + delay, id, owner),
            )

    def jobs(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 200")]

    def capability(self, name, value=None):
        with self.connect() as c:
            if value is not None:
                c.execute("INSERT OR REPLACE INTO capabilities VALUES(?,?)", (name, json.dumps(value)))
            row = c.execute("SELECT body FROM capabilities WHERE name=?", (name,)).fetchone()
        return json.loads(row[0]) if row else None

    def acquire_worker(self, owner):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT body FROM capabilities WHERE name='worker'").fetchone()
            old = json.loads(row[0]) if row else {}
            if old and old.get("owner") != owner and time.time() - old.get("heartbeat", 0) < 10:
                return False
            c.execute(
                "INSERT OR REPLACE INTO capabilities VALUES('worker',?)",
                (json.dumps({"owner": owner, "heartbeat": time.time()}),),
            )
            return True

    def cache_get(self, key):
        with self.connect() as c:
            row = c.execute("SELECT * FROM cache WHERE key=?", (key,)).fetchone()
            if row and Path(row["path"]).is_file():
                c.execute("UPDATE cache SET hits=hits+1 WHERE key=?", (key,))
                return {**dict(row), "metadata": json.loads(row["metadata"])}
        return None

    def cache_put(self, key, kind, path, metadata):
        with self.connect() as c:
            c.execute(
                "INSERT OR REPLACE INTO cache(key,kind,path,metadata) VALUES(?,?,?,?)",
                (key, kind, str(path), json.dumps(metadata)),
            )
            if kind == "audio" and self.r2_auto_upload:
                file = queue_file(c, self, path)
                queue_manifest(c, self, "audio", metadata, [file])

    def metrics(self):
        with self.connect() as c:
            row = c.execute("SELECT COUNT(*) items,COALESCE(SUM(hits),0) hits FROM cache").fetchone()
            return dict(row)

    def production_metrics(self):
        with self.connect() as c:
            agents = c.execute(
                "SELECT json_extract(data,'$.role') role, COUNT(*) calls, "
                "ROUND(SUM(json_extract(data,'$.seconds')),2) seconds, "
                "COALESCE(SUM(json_extract(data,'$.usage.input_tokens')),0) input_tokens, "
                "COALESCE(SUM(json_extract(data,'$.usage.output_tokens')),0) output_tokens, "
                "COALESCE(SUM(json_extract(data,'$.usage.cached_input_tokens')),0) cached_tokens "
                "FROM events WHERE kind='agent.completed' GROUP BY role"
            ).fetchall()
            stages = c.execute(
                "SELECT json_extract(data,'$.stage') stage,COUNT(*) calls, "
                "ROUND(SUM(json_extract(data,'$.seconds')),2) seconds FROM events "
                "WHERE kind='job.completed' GROUP BY stage"
            ).fetchall()
        return {"agents": [dict(r) for r in agents], "stages": [dict(r) for r in stages]}
