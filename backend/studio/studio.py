"""A durable conversational entry point over the existing episode and artwork workflows."""

import json
import time

from .assets import catalog, digest, validate_character, validate_image
from .character_names import CharacterNames
from .r2_sync import queue_document
from .db import Conflict
from .models import (
    AssetPart,
    ArtworkRequest,
    CharacterDefinition,
    NewCharacter,
    PartRef,
    RenameCharacter,
    SceneEdit,
    Series,
    SpriteBinding,
    Status,
    StudioAssetReview,
    StudioDecision,
    StudioRequest,
)


class Studio:
    def __init__(self, cfg, db, pipeline, artwork):
        self.cfg, self.db, self.pipeline, self.artwork = cfg, db, pipeline, artwork
        self.runtime = pipeline.runtime
        with db.connect() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS studio_requests(
                    id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, input TEXT NOT NULL,
                    text TEXT NOT NULL, context_episode_id TEXT, context_revision INTEGER,
                    state TEXT NOT NULL, message TEXT NOT NULL DEFAULT '', episode_id TEXT,
                    artwork_job_ids TEXT NOT NULL DEFAULT '[]', decision TEXT,
                    owner TEXT, lease_until REAL, attempts INTEGER NOT NULL DEFAULT 0,
                    available_at REAL NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS studio_pending ON studio_requests(state,available_at);
            """)

    def view(self, row):
        data = {k: row[k] for k in StudioRequest.model_fields}
        data["artwork_job_ids"] = json.loads(data["artwork_job_ids"])
        return StudioRequest.model_validate(data)

    def list(self):
        with self.db.connect() as c:
            rows = c.execute("SELECT * FROM studio_requests ORDER BY created_at DESC LIMIT 50").fetchall()
        return [self.view(r) for r in reversed(rows)]

    def get(self, id):
        with self.db.connect() as c:
            row = c.execute("SELECT * FROM studio_requests WHERE id=?", (id,)).fetchone()
        if not row:
            raise KeyError(id)
        return dict(row)

    def enqueue(self, value):
        text = value.text.strip()
        if len(text) < 2:
            raise ValueError("Bạn muốn studio làm gì? Viết thêm một chút nhé.")
        if value.character_id:
            CharacterNames(self.db).get(value.character_id)
        payload = value.model_copy(update={"text": text}).model_dump(mode="json")
        identity, now = digest({"studio_request": value.request_key})[:20], time.time()
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute(
                "SELECT * FROM studio_requests WHERE request_key=?", (value.request_key,)
            ).fetchone()
            if old:
                if json.loads(old["input"]) != payload:
                    raise Conflict("Mã yêu cầu đã dùng cho nội dung khác")
                return self.view(old)
            revision = None
            if value.episode_id:
                row = c.execute(
                    "SELECT body FROM documents WHERE collection='episodes' AND id=? AND version=1",
                    (value.episode_id,),
                ).fetchone()
                if not row:
                    raise KeyError(value.episode_id)
                revision = json.loads(row[0])["revision"]
                if value.expected_revision is not None and revision != value.expected_revision:
                    raise Conflict("Bản nháp đã thay đổi; hãy xem lại trước khi gửi")
            c.execute(
                "INSERT INTO studio_requests(id,request_key,input,text,context_episode_id,context_revision,state,available_at,created_at,updated_at) VALUES(?,?,?,?,?,?,'queued',?,?,?)",
                (
                    identity,
                    value.request_key,
                    json.dumps(payload),
                    text,
                    value.episode_id,
                    revision,
                    now,
                    now,
                    now,
                ),
            )
        self.db.event("studio.queued", {"id": identity})
        return self.view(self.get(identity))

    def claim(self, owner, lease):
        now = time.time()
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute(
                "UPDATE studio_requests SET state='queued',owner=NULL,lease_until=NULL WHERE state='running' AND lease_until<?",
                (now,),
            )
            row = c.execute(
                "SELECT * FROM studio_requests WHERE state='queued' AND available_at<=? ORDER BY created_at LIMIT 1",
                (now,),
            ).fetchone()
            if not row:
                return None
            c.execute(
                "UPDATE studio_requests SET state='running',owner=?,lease_until=?,updated_at=? WHERE id=?",
                (owner, now + lease, now, row["id"]),
            )
        self.db.event("studio.started", {"id": row["id"]})
        return self.get(row["id"])

    def heartbeat(self, id, owner, lease):
        with self.db.connect() as c:
            return (
                c.execute(
                    "UPDATE studio_requests SET lease_until=? WHERE id=? AND owner=? AND state='running'",
                    (time.time() + lease, id, owner),
                ).rowcount
                == 1
            )

    def require_owner(self, id, owner):
        row = self.get(id)
        if row["state"] != "running" or row["owner"] != owner or row["lease_until"] <= time.time():
            raise Conflict("Yêu cầu đã được chuyển sang lượt xử lý khác")
        return row

    def release(self, id, owner):
        with self.db.connect() as c:
            c.execute(
                "UPDATE studio_requests SET state='queued',owner=NULL,lease_until=NULL WHERE id=? AND owner=? AND state='running'",
                (id, owner),
            )

    def fail(self, id, owner, error, delay=None):
        state = "queued" if delay is not None else "attention"
        message = self.runtime.redact(str(error))[:1400]
        with self.db.connect() as c:
            c.execute(
                "UPDATE studio_requests SET state=?,message=?,attempts=attempts+1,owner=NULL,lease_until=NULL,available_at=?,updated_at=? WHERE id=? AND owner=? AND state='running'",
                (state, message, time.time() + (delay or 0), time.time(), id, owner),
            )
        self.db.event("studio.updated", {"id": id, "state": state})

    def retry(self, id):
        with self.db.connect() as c:
            c.execute(
                "UPDATE studio_requests SET state='queued',message='',attempts=0,available_at=?,updated_at=? WHERE id=? AND state='attention'",
                (time.time(), time.time(), id),
            )
        return self.view(self.get(id))

    def context(self, row):
        selected = self.db.episode(row["context_episode_id"]) if row["context_episode_id"] else None
        episodes = sorted(self.db.list("episodes"), key=lambda e: e["created_at"], reverse=True)[:10]
        return {
            "request": row["text"],
            "selected_character_id": json.loads(row["input"]).get("character_id"),
            "series": Series.model_validate(self.db.get("series", "main")).model_dump(),
            "library": catalog(self.db),
            "selected_episode": {
                "id": selected.id,
                "revision": selected.revision,
                "status": selected.status,
                "review_scenes": selected.review_scenes,
                "scene_reviews": [{"scene_id": p.scene_id, "approved": p.approved, "duration": p.duration}
                                  for p in selected.scene_previews.values()],
                "idea": selected.idea,
                "script": selected.script.model_dump() if selected.script else None,
                "art": selected.art.model_dump() if selected.art else None,
            }
            if selected
            else None,
            "episodes": [{k: e[k] for k in ("id", "idea", "status")} for e in episodes],
            "conversation": [
                {"user": r.text, "assistant": r.message} for r in self.list() if r.state == "completed"
            ][-6:],
        }

    def start(self, episode):
        if episode.status == Status.DRAFT:
            try:
                return self.pipeline.action(episode.id, "run", expected_revision=episode.revision), ""
            except ValueError as exc:
                return episode, self.runtime.redact(str(exc))
        return episode, ""

    def apply(self, row, decision):
        if decision.action == "reply":
            return decision.message, row["context_episode_id"], []
        if decision.action == "rename_character":
            identity = CharacterNames(self.db).rename(
                decision.character.id,
                RenameCharacter(name=decision.new_name, expected_revision=decision.name_revision),
                operation_id=row["id"],
            )
            return (
                f"Tên nhân vật hiện là {identity.name}. Mình sẽ dùng tên này cho các yêu cầu tiếp theo.",
                row["context_episode_id"],
                [],
            )
        if decision.action == "create_episode":
            episode = self.pipeline.create(decision.idea, episode_id="studio-" + row["id"])
            episode, blocker = self.start(episode)
            message = (
                "Ý tưởng đã được lưu. " + blocker
                if blocker
                else "Ý tưởng đã vào studio. Bản nháp và tiến độ sẽ hiện bên cạnh để bạn xem."
            )
            return message, episode.id, []
        if decision.action == "edit_scene":
            id = row["context_episode_id"]
            if not id:
                raise ValueError("Chọn tập muốn sửa ở bên cạnh rồi gửi lại yêu cầu nhé.")
            episode = self.db.episode(id)
            receipt = self.db.capability(f"scene-edit:{row['id']}")
            if not receipt:
                if episode.revision != row["context_revision"]:
                    raise Conflict("Bản nháp đã thay đổi. Xem lại rồi gửi yêu cầu sửa mới nhé.")
                if episode.status == Status.RUNNING:
                    self.pipeline.action(id, "pause", expected_revision=episode.revision)
                # Structured model output includes nullable fields; null means "leave unchanged" here.
                edit = SceneEdit.model_validate(decision.edit.model_dump(exclude_none=True))
                episode = self.pipeline.edit_scene(id, decision.scene_id, edit, operation_id=row["id"])
            episode, blocker = self.start(episode)
            return (
                (
                    "Đã sửa cảnh theo yêu cầu. " + blocker
                    if blocker
                    else "Đã sửa cảnh. Mình sẽ đưa bản cập nhật ra đây để bạn xem."
                ),
                id,
                [],
            )
        character = None
        if decision.action == "create_pose":
            character = CharacterDefinition.model_validate(
                self.db.require_active("characters", decision.character.id, decision.character.version)
            )
            if not character.approved:
                raise ValueError("Chọn và duyệt mẫu nhân vật này trước khi tạo tư thế mới nhé.")
        approved = [c for c in self.db.active_library("characters") if c["approved"] and c.get("base_sprite")]
        default_reference = (
            character.base_sprite
            if character
            else (PartRef.model_validate(approved[0]["base_sprite"]) if approved else None)
        )
        jobs = []
        for index, design in enumerate(decision.designs):
            reference = design.reference or default_reference
            if not reference:
                raise ValueError("Xem và chọn bộ nhân vật ban đầu để studio giữ đúng phong cách nhé.")
            request = ArtworkRequest(
                request_key=f"studio-{row['id']}-{index}",
                asset_id=f"studio-{row['id']}-{index}",
                name=design.name,
                kind="sprite",
                prompt=design.brief,
                reference=reference,
                tags=["studio", "sticker"],
                new_character=NewCharacter(id=f"character-{row['id']}-{index}", name=design.name)
                if not character
                else None,
                sprite=SpriteBinding(
                    character=PartRef(id=character.id, version=character.version),
                    expression=decision.expression,
                    motion=decision.motion,
                )
                if character
                else None,
            )
            jobs.append(self.artwork.enqueue(request).id)
        return "Đã nhận yêu cầu hình ảnh. Các mẫu sẽ hiện ngay tại đây để bạn chọn.", None, jobs

    async def execute(self, row, owner):
        current = self.require_owner(row["id"], owner)
        if current["decision"]:
            decision = StudioDecision.model_validate_json(current["decision"])
        else:
            context = self.context(current)
            decision = await self.runtime.run(
                "creative", context, StudioDecision, skill_name="studio-assistant"
            )
            decision = StudioDecision.model_validate_json(self.runtime.redact(decision.model_dump_json()))
            if decision.action == "rename_character":
                target = next(
                    (c for c in context["library"]["characters"] if c["id"] == decision.character.id), None
                )
                if target is None:
                    raise ValueError("Nhân vật này không còn trong dàn đang dùng; chọn lại nhân vật nhé.")
                # The server's pre-interpretation revision protects concurrent manual edits.
                decision.name_revision = target["name_revision"]
            self.require_owner(row["id"], owner)
            with self.db.connect() as c:
                changed = c.execute(
                    "UPDATE studio_requests SET decision=? WHERE id=? AND owner=? AND state='running' AND lease_until>?",
                    (decision.model_dump_json(), row["id"], owner, time.time()),
                ).rowcount
                if not changed:
                    raise Conflict("Yêu cầu đã được chuyển sang lượt xử lý khác")
        self.require_owner(row["id"], owner)
        message, episode_id, jobs = self.apply(current, decision)
        self.require_owner(row["id"], owner)
        with self.db.connect() as c:
            changed = c.execute(
                "UPDATE studio_requests SET state='completed',message=?,episode_id=?,artwork_job_ids=?,owner=NULL,lease_until=NULL,updated_at=? WHERE id=? AND owner=? AND state='running' AND lease_until>?",
                (
                    self.runtime.redact(message),
                    episode_id,
                    json.dumps(jobs),
                    time.time(),
                    row["id"],
                    owner,
                    time.time(),
                ),
            ).rowcount
            if not changed:
                raise Conflict("Yêu cầu đã được chuyển sang lượt xử lý khác")
        self.db.event("studio.updated", {"id": row["id"], "state": "completed"})
        return self.view(self.get(row["id"]))

    def review_assets(self, id):
        episode = self.db.episode(id)
        if episode.checkpoint == "story_cast_ready":
            return self.pipeline.story_cast().review(episode)
        if episode.checkpoint == "repair_assets_ready":
            return self.pipeline.automatic_assets().review(episode)
        parts, characters = self.pipeline.resolve_assets(episode, approved=False)
        snapshot = digest(
            {
                "episode": id,
                "revision": episode.revision,
                "parts": [(p["id"], p["version"]) for p in parts],
                "characters": [(c.id, c.version) for c in characters],
            }
        )
        return StudioAssetReview(
            episode_id=id, revision=episode.revision, snapshot=snapshot, parts=parts, characters=characters
        )

    def approve_assets(self, id, value):
        episode = self.db.episode(id)
        if episode.checkpoint == "story_cast_ready":
            episode = self.pipeline.story_cast().approve(episode, value)
            self.pipeline.schedule(episode)
            return episode
        if episode.checkpoint == "repair_assets_ready":
            episode = self.pipeline.automatic_assets().approve(episode, value)
            self.pipeline.schedule(episode)
            return episode
        review = self.review_assets(id)
        if review.revision != value.revision or review.snapshot != value.snapshot:
            raise Conflict("Bản hình đã thay đổi; xem lại trước khi chọn nhé.")
        episode = self.db.episode(id)
        if episode.assets_approved:
            return episode
        if episode.status != Status.ASSET_REVIEW or not episode.script_approved:
            raise ValueError("Cần xem và duyệt kịch bản trước")
        self.approve_library(review.parts, review.characters, episode_id=id, revision=value.revision)
        return self.pipeline.action(id, "approve_assets", expected_revision=value.revision)

    def approve_library(self, parts, characters, episode_id=None, revision=None):
        for part in parts:
            if part.image:
                validate_image(self.db, part)
        for char in characters:
            validate_character(self.db, char)
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if episode_id:
                row = c.execute(
                    "SELECT body FROM documents WHERE collection='episodes' AND id=? AND version=1",
                    (episode_id,),
                ).fetchone()
                if not row or json.loads(row[0])["revision"] != revision:
                    raise Conflict("Bản nháp đã thay đổi; chưa duyệt hình mới")
            for collection, values in (("parts", parts), ("characters", characters)):
                for value in values:
                    stored = c.execute(
                        "SELECT body FROM documents WHERE collection=? AND id=? AND version=?",
                        (collection, value.id, value.version),
                    ).fetchone()
                    if not stored:
                        raise KeyError(value.id)
                    body = json.loads(stored[0])
                    body["approved"] = True
                    c.execute(
                        "UPDATE documents SET body=? WHERE collection=? AND id=? AND version=?",
                        (json.dumps(body), collection, value.id, value.version),
                    )
                    queue_document(c, self.db, collection, body)
        self.db.event("studio.artwork_approved", {"parts": len(parts), "characters": len(characters)})

    def approve_artwork(self, value):
        jobs = [self.artwork.get(id) for id in value.job_ids]
        if any(j.state != "completed" or not j.result for j in jobs):
            raise ValueError("Chờ mẫu hình hoàn tất trước khi chọn nhé.")
        if [j.result for j in jobs] != value.assets:
            raise Conflict("Mẫu hình đã thay đổi; xem lại trước khi chọn")
        parts = [
            AssetPart.model_validate(self.db.require_active("parts", j.result.id, j.result.version))
            for j in jobs
        ]
        characters = []
        for job in jobs:
            if job.request.new_character:
                part = parts[jobs.index(job)]
                characters.append(
                    CharacterDefinition.model_validate(
                        self.db.require_active(
                            "characters", part.sprite.character.id, part.sprite.character.version
                        )
                    )
                )
        self.approve_library(parts, characters)
        return {"approved": True}
