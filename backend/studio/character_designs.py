"""Description -> independent concept drafts -> one selected, unapproved character."""

import time

from .assets import digest
from .db import Conflict
from .models import ArtworkRequest, CharacterDesignRequest, PartRef, StudioArtworkApproval


class CharacterDesigns:
    def __init__(self, db, artwork):
        self.db, self.artwork = db, artwork
        with db.connect() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS character_designs (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL,
                request TEXT NOT NULL, chosen TEXT, created_at REAL NOT NULL)""")

    def row(self, id):
        with self.db.connect() as c:
            row = c.execute("SELECT * FROM character_designs WHERE id=?", (id,)).fetchone()
        if not row:
            raise KeyError(id)
        return dict(row)

    def requests(self, row):
        request = CharacterDesignRequest.model_validate_json(row["request"])
        name = request.name or f"Nhân vật mới {row['sequence']}"
        for index in range(request.count):
            yield ArtworkRequest(
                request_key=f"concept-{row['id']}-{index}", asset_id=f"concept-{row['id']}-{index}",
                name=f"{name} · Phương án {index + 1}", kind="sprite", character_draft=True,
                new_character={"id": f"draft-{row['id']}-{index}", "name": name},
                prompt=(request.description + f"\nDesign exploration {index + 1} of {request.count}. "
                        "Create one complete full-body character, not a contact sheet. Preserve every explicit "
                        "role, age, appearance and clothing constraint in the brief. Explore a distinct face, "
                        "silhouette and visual details only where the brief leaves room; do not change fixed attributes."),
                visual_style=request.visual_style,
                reference=request.reference,
                reference_upload=request.reference_upload if request.source_mode == "reference" else None,
                reference_mode=request.reference_mode if request.reference_upload else "style",
                key_color=request.key_color, tags=["character-design", row["id"]],
            )

    def create(self, request):
        id = digest({"character_design": request.request_key})[:24]
        if request.reference_upload:
            self.artwork.uploaded_path(request.reference_upload)
        body = request.model_dump_json()
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT request FROM character_designs WHERE id=?", (id,)).fetchone()
            if old and CharacterDesignRequest.model_validate_json(old["request"]) != request:
                raise Conflict("Mã yêu cầu đã dùng cho mô tả khác")
            c.execute("INSERT OR IGNORE INTO character_designs(id,request,created_at) VALUES(?,?,?)", (id, body, time.time()))
        return self.prepare(id)

    def prepare(self, id):
        row = self.row(id)
        source = CharacterDesignRequest.model_validate_json(row["request"])
        imported = self.artwork.uploaded_path(source.reference_upload).read_bytes() if source.source_mode == "import" else None
        for request in self.requests(row):
            try:
                self.artwork.get(digest({"request_key": request.request_key})[:24])
            except KeyError:
                if imported is not None:
                    self.artwork.enqueue(request, imported=imported)
                else:
                    self.artwork.enqueue(request)
        self.db.event("character_design.queued", {"id": id})
        return self.get(id)

    def get(self, id):
        row = self.row(id)
        request = CharacterDesignRequest.model_validate_json(row["request"])
        drafts = []
        for design in self.requests(row):
            try:
                drafts.append(self.artwork.get(digest({"request_key": design.request_key})[:24]))
            except KeyError:
                pass
        publication = None
        if row["chosen"]:
            try:
                publication = self.artwork.get(digest({"request_key": f"design-choice-{id}"})[:24])
            except KeyError:
                pass
        approved = False
        if publication and publication.result:
            part = self.db.get("parts", publication.result.id, publication.result.version)
            ref = part["sprite"]["character"]
            character = self.db.get("characters", ref["id"], ref["version"])
            approved = bool(part["approved"] and character["approved"])
        return {"id": id, "name": request.name or f"Nhân vật mới {row['sequence']}",
                "description": request.description, "count": request.count, "drafts": drafts,
                "source_mode": request.source_mode, "visual_style": request.visual_style,
                "source_url": f"/api/artwork/uploads/{request.reference_upload}" if request.reference_upload else None,
                "chosen": row["chosen"], "publication": publication, "approved": approved,
                "created_at": row["created_at"]}

    def list(self):
        with self.db.connect() as c:
            ids = [r["id"] for r in c.execute("SELECT id FROM character_designs ORDER BY sequence DESC LIMIT 40")]
        return [self.get(id) for id in ids]

    def select(self, id, job_id):
        row = self.row(id)
        if row["chosen"] and row["chosen"] != job_id:
            raise Conflict("Đã chọn mẫu khác cho yêu cầu này; tạo bộ mới nếu muốn một nhân vật khác")
        group = self.get(id)
        if row["chosen"] and group["publication"]:
            return group
        job = next((j for j in group["drafts"] if j.id == job_id), None)
        if not job or not job.request.character_draft or job.state != "completed":
            raise ValueError("Chọn một bản nháp đã hoàn tất trong đúng bộ này")
        if not self.artwork.status()["installed"]:
            raise ValueError("Cần cài công cụ tách nền để lưu mẫu đã chọn. Chạy scripts/setup_spritegen.py; các bản nháp vẫn được giữ.")
        raw = (self.artwork.folder(job_id) / "original.png").read_bytes()
        request = CharacterDesignRequest.model_validate_json(row["request"])
        chosen = ArtworkRequest(
            request_key=f"design-choice-{id}", asset_id=f"character-{id}-base", name=group["name"], kind="sprite",
            prompt=request.description, visual_style=request.visual_style, new_character={"id": f"character-{id}", "name": group["name"]},
            key_color=request.key_color, tags=["character-design", id, f"source-{job_id}"],
        )
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            current = c.execute("SELECT chosen FROM character_designs WHERE id=?", (id,)).fetchone()
            if current["chosen"] and current["chosen"] != job_id:
                raise Conflict("Một mẫu khác vừa được chọn; tải lại để xem kết quả")
            c.execute("UPDATE character_designs SET chosen=? WHERE id=?", (job_id, id))
        # Import the exact selected pixels: never generate another image or charge the model again.
        self.artwork.enqueue(chosen, imported=raw)
        self.db.event("character_design.selected", {"id": id, "job_id": job_id})
        return self.get(id)

    def approval(self, id):
        job = self.get(id)["publication"]
        if not job or job.state != "completed" or not job.result:
            raise ValueError("Chờ tách nền hoàn tất rồi xem ảnh trước khi duyệt")
        return StudioArtworkApproval(job_ids=[job.id], assets=[PartRef(id=job.result.id, version=job.result.version)])
