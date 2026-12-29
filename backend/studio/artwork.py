"""Durable artwork queue. 9Router generates; isolated sprite-gen only processes pixels."""

import base64
import hashlib
import io
import json
import os
import time

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from .assets import digest, validate_image
from .db import Conflict
from .media import atomic_json
from .models import (
    AssetPart,
    ArtworkJob,
    ArtworkRequest,
    CharacterDefinition,
    PartRef,
    RasterImage,
    SpriteBinding,
)
from .process import run_process
from .settings import ROOT

MAX_BYTES = 18_000_000
MAX_PIXELS = 16_000_000


def png_bytes(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("Ảnh vượt giới hạn 18 MB")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in {"PNG", "JPEG", "WEBP"} or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Chỉ nhận ảnh PNG/JPEG/WebP tĩnh")
            if image.width * image.height > MAX_PIXELS or max(image.size) > 8192:
                raise ValueError("Ảnh vượt giới hạn 16 megapixel/8192 px")
            out = io.BytesIO()
            ImageOps.exif_transpose(image).convert("RGBA").save(out, format="PNG")
            return out.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("File ảnh không hợp lệ") from exc


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".partial")
    partial.write_bytes(data)
    partial.replace(path)


class Artwork:
    def __init__(self, cfg, db, runtime):
        self.cfg, self.db, self.runtime = cfg, db, runtime
        with db.connect() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS artwork_jobs (
                id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, payload TEXT NOT NULL,
                state TEXT NOT NULL, step TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                owner TEXT, lease_until REAL, error TEXT, result TEXT,
                created_at REAL NOT NULL, updated_at REAL NOT NULL)""")

    def folder(self, id):
        # IDs are internal hashes; callers first load a matching database row.
        return self.cfg.data_dir / "jobs" / f"art-{id}"

    def view(self, row):
        body = dict(row)
        return ArtworkJob(
            **{
                key: body[key]
                for key in ("id", "state", "step", "attempts", "error", "created_at", "updated_at")
            },
            request=json.loads(body["payload"])["request"],
            result=json.loads(body["result"]) if body["result"] else None,
        )

    def get(self, id):
        with self.db.connect() as c:
            row = c.execute("SELECT * FROM artwork_jobs WHERE id=?", (id,)).fetchone()
        if not row:
            raise KeyError(id)
        return self.view(row)

    def list(self):
        with self.db.connect() as c:
            rows = c.execute("SELECT * FROM artwork_jobs ORDER BY created_at DESC LIMIT 100").fetchall()
        return [self.view(row) for row in rows]

    def status(self):
        manifest = json.loads((ROOT / "tools/spritegen-manifest.json").read_text())
        stamp = self.cfg.spritegen_python.parent.parent / "studio-install.json"
        ready = False
        try:
            ready = (
                self.cfg.spritegen_python.is_file()
                and json.loads(stamp.read_text())["revision"] == manifest["revision"]
            )
        except (OSError, ValueError, KeyError):
            pass
        return {
            "installed": ready,
            "version": manifest["version"],
            "model": self.cfg.image_model,
            "router_configured": bool(self.cfg.router_key),
            "generation_provider": "9router",
        }

    def enqueue(self, request, imported=None):
        if request.kind != "background" and not self.status()["installed"]:
            raise ValueError("Chưa cài sprite-gen. Chạy python scripts/setup_spritegen.py")
        if imported is None and (not self.cfg.router_key or not self.cfg.image_model):
            raise ValueError("Cấu hình STUDIO_ROUTER_KEY và STUDIO_IMAGE_MODEL để tạo ảnh qua 9Router")
        if request.sprite:
            char = self.db.require_active(
                "characters", request.sprite.character.id, request.sprite.character.version
            )
            if not request.reference and char.get("render_mode") == "sprite" and imported is None:
                request = request.model_copy(
                    update={"reference": PartRef.model_validate(char["base_sprite"])}
                )
        if request.reference:
            part = AssetPart.model_validate(
                self.db.require_active("parts", request.reference.id, request.reference.version)
            )
            if not part.image:
                raise ValueError("Ảnh tham chiếu phải là tài nguyên PNG trong thư viện")
            validate_image(self.db, part)
            if request.sprite and part.sprite and request.sprite.character != part.sprite.character:
                raise ValueError("Ảnh tham chiếu thuộc một phiên bản nhân vật khác")
        data = png_bytes(imported) if imported is not None else None
        # Model and series art direction are snapshots; queued work cannot silently change.
        payload = {
            "request": request.model_dump(mode="json"),
            "input_sha256": hashlib.sha256(data).hexdigest() if data else None,
            "model": self.cfg.image_model,
            "style": self.db.get("series", "main")["style"],
        }
        id = digest({"request_key": request.request_key})[:24]
        now = time.time()
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT * FROM artwork_jobs WHERE id=?", (id,)).fetchone()
            if old:
                old_payload = json.loads(old["payload"])
                old_payload["request"] = ArtworkRequest.model_validate(old_payload["request"]).model_dump(
                    mode="json"
                )
                if old_payload != payload:
                    raise Conflict("Mã yêu cầu đã dùng cho nội dung khác")
                return self.view(old)
            if request.new_character:
                exists = c.execute(
                    "SELECT 1 FROM documents WHERE collection='characters' AND id=?",
                    (request.new_character.id,),
                ).fetchone()
                pending = c.execute(
                    "SELECT 1 FROM artwork_jobs WHERE state IN ('queued','running') AND json_extract(payload,'$.request.new_character.id')=?",
                    (request.new_character.id,),
                ).fetchone()
                if exists or pending:
                    raise Conflict("ID nhân vật đã tồn tại hoặc đang được tạo; hãy chọn ID khác")
            if data:
                write_atomic(self.folder(id) / "original.png", data)
            c.execute(
                "INSERT INTO artwork_jobs(id,request_key,payload,state,step,created_at,updated_at) VALUES(?,?,?,'queued',?,?,?)",
                (
                    id,
                    request.request_key,
                    json.dumps(payload, ensure_ascii=False),
                    "process" if data else "generate",
                    now,
                    now,
                ),
            )
        self.db.event("artwork.queued", {"id": id})
        return self.get(id)

    def retry(self, id):
        self.get(id)
        with self.db.connect() as c:
            updated = c.execute(
                "UPDATE artwork_jobs SET state='queued',owner=NULL,lease_until=NULL,error=NULL,updated_at=? WHERE id=? AND state='failed'",
                (time.time(), id),
            ).rowcount
        if not updated:
            raise Conflict("Chỉ thử lại yêu cầu đã thất bại")
        self.db.event("artwork.queued", {"id": id})
        return self.get(id)

    def claim(self, owner):
        now = time.time()
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            expired = c.execute(
                "SELECT id FROM artwork_jobs WHERE state='running' AND lease_until<?", (now,)
            ).fetchall()
            for row in expired:
                has_raw = (self.folder(row["id"]) / "original.png").is_file()
                c.execute(
                    "UPDATE artwork_jobs SET state=?,error=?,owner=NULL,lease_until=NULL WHERE id=?",
                    (
                        "queued" if has_raw else "failed",
                        None
                        if has_raw
                        else "Lần tạo ảnh bị gián đoạn; yêu cầu có thể đã dùng quota. Bấm thử lại nếu muốn gửi lại.",
                        row["id"],
                    ),
                )
            row = c.execute(
                "SELECT id FROM artwork_jobs WHERE state='queued' ORDER BY created_at LIMIT 1"
            ).fetchone()
            if not row:
                return None
            c.execute(
                "UPDATE artwork_jobs SET state='running',attempts=attempts+1,owner=?,lease_until=?,updated_at=? WHERE id=?",
                (owner, now + self.cfg.lease_seconds, now, row["id"]),
            )
        return self.get(row["id"])

    def heartbeat(self, id, owner):
        with self.db.connect() as c:
            return bool(
                c.execute(
                    "UPDATE artwork_jobs SET lease_until=? WHERE id=? AND owner=? AND state='running'",
                    (time.time() + self.cfg.lease_seconds, id, owner),
                ).rowcount
            )

    def fail(self, id, owner, error, cancelled=False):
        resume = cancelled and (self.folder(id) / "original.png").is_file()
        with self.db.connect() as c:
            c.execute(
                "UPDATE artwork_jobs SET state=?,error=?,owner=NULL,lease_until=NULL,updated_at=? WHERE id=? AND owner=? AND state='running'",
                (
                    "queued" if resume else "failed",
                    None if resume else self.runtime.redact(error),
                    time.time(),
                    id,
                    owner,
                ),
            )
        self.db.event("artwork.updated", {"id": id})

    def prompt(self, request, style):
        common = f"Original artwork for a Vietnamese 2D cartoon series. Art direction: {style}. No text, watermark or logo.\n"
        if request.kind == "background":
            common += "A polished vertical 9:16 painted environment, coherent perspective, one light direction, clear floor for actors in the lower half. No characters. Keep architectural edges complete.\n"
        else:
            color = "pure magenta #ff00ff" if request.key_color == "magenta" else "pure green #00ff00"
            common += f"One isolated subject on a perfectly flat {color} background, with that color absent from the subject. No gradients or cast shadow on the background. Clean illustrated sticker silhouette and cream outline. Full silhouette visible, 10 percent margin on every edge.\n"
        if request.sprite:
            char = self.db.get("characters", request.sprite.character.id, request.sprite.character.version)
            common += f"Character {char['name']}. Draw one full-body still pose: {request.sprite.motion}; expression: {request.sprite.expression}. Preserve the reference's face, outfit, hair and proportions when supplied. No sprite grid, no multiple figures.\n"
        if request.new_character:
            common += "Create a NEW distinct character design, one full-body relaxed standing pose, neutral friendly expression. The attached person is a STYLE REFERENCE ONLY: match the illustration technique, cream outline, approximately three-head proportions, scale, warm shading and line weight. Replace their gender presentation, face, hair and clothes according to the brief. Do NOT copy the reference person's identity or outfit. No biography, job, story role, lettering or handheld props.\n"
        return common + "Art brief:\n" + request.prompt

    async def generate(self, job, model, style):
        request, cfg = job.request, self.cfg
        fields = {
            "model": model,
            "prompt": self.prompt(request, style),
            "n": 1,
            "size": "1152x2048" if request.kind == "background" else "1024x1024",
            "quality": "high",
            "response_format": "b64_json",
            "output_format": "png",
        }
        base = cfg.router_url.rstrip("/")
        headers = {"Authorization": f"Bearer {cfg.router_key}"}
        self.db.event("artwork.requested", {"id": job.id, "model": model})
        async with (
            self.runtime.slots,
            httpx.AsyncClient(timeout=httpx.Timeout(600, connect=20), trust_env=False) as client,
        ):
            # The account route is always 9Router. No upstream/API-key fallback.
            if request.reference:
                part = AssetPart.model_validate(
                    self.db.get("parts", request.reference.id, request.reference.version)
                )
                # 9Router accepts JSON refs on generations and routes image edits internally.
                fields["image"] = "data:image/png;base64," + base64.b64encode(
                    (cfg.data_dir / part.image.path).read_bytes()
                ).decode("ascii")
                fields["size"] = "auto"
            kwargs, endpoint = {"json": fields}, "/images/generations?response_format=binary"
            async with client.stream("POST", base + endpoint, headers=headers, **kwargs) as response:
                if response.status_code != 200:
                    wait = response.headers.get("retry-after")
                    raise ValueError(
                        f"9Router tạo ảnh trả HTTP {response.status_code}."
                        + (
                            f" Chờ {wait} trước khi thử lại."
                            if wait
                            else " Kiểm tra model, kết nối và hạn mức tài khoản."
                        )
                    )
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES * 1.5:
                        raise ValueError("Phản hồi ảnh quá lớn")
                    chunks.append(chunk)
                raw = b"".join(chunks)
                if "json" in response.headers.get("content-type", ""):
                    value = json.loads(raw)
                    encoded = value.get("data", [{}])[0].get("b64_json")
                    if not encoded:
                        raise ValueError(
                            "Gateway chưa trả ảnh nhị phân/base64; studio không tự tải URL bên ngoài"
                        )
                    raw = base64.b64decode(encoded, validate=True)
                return png_bytes(raw)

    async def execute(self, job, owner):
        started = time.monotonic()
        request = job.request
        if request.sprite:
            self.db.require_active(
                "characters", request.sprite.character.id, request.sprite.character.version
            )
        folder = self.folder(job.id)
        folder.mkdir(parents=True, exist_ok=True)
        raw_path = folder / "original.png"
        with self.db.connect() as c:
            payload = json.loads(
                c.execute("SELECT payload FROM artwork_jobs WHERE id=?", (job.id,)).fetchone()[0]
            )
        if not raw_path.is_file():
            raw = await self.generate(job, payload["model"], payload["style"])
            write_atomic(raw_path, raw)
        if not self.heartbeat(job.id, owner):
            raise Conflict("Artwork worker đã mất lease")
        with self.db.connect() as c:
            c.execute(
                "UPDATE artwork_jobs SET step='process',updated_at=? WHERE id=? AND owner=?",
                (time.time(), job.id, owner),
            )
        self.db.event("artwork.processing", {"id": job.id})
        with Image.open(raw_path) as original:
            original_size = list(original.size)
        output = folder / "cutout.png"
        if request.kind == "background":
            image = Image.open(raw_path).convert("RGBA")
        else:
            if not self.status()["installed"]:
                raise ValueError("Chưa cài đúng phiên bản sprite-gen; chạy scripts/setup_spritegen.py")
            # No credentials are inherited by the third-party pixel processing command.
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in {
                    "PATH",
                    "SYSTEMROOT",
                    "WINDIR",
                    "TEMP",
                    "TMP",
                    "HOME",
                    "USERPROFILE",
                    "LANG",
                    "LD_LIBRARY_PATH",
                }
            }
            await run_process(
                [
                    self.cfg.spritegen_python,
                    "-m",
                    "sprite_gen.cli",
                    "cutout",
                    raw_path,
                    "--out",
                    output,
                    "--key",
                    request.key_color,
                    "--white-check",
                ],
                env=env,
                cwd=folder,
                timeout=180,
            )
            with Image.open(output) as value:
                value = value.convert("RGBA")
                alpha = value.getchannel("A")
                box = alpha.point(lambda p: 255 if p > 8 else 0).getbbox()
                if not box or alpha.getextrema()[0] == 255:
                    raise ValueError(
                        "Kết quả tách nền rỗng hoặc chưa trong suốt; sửa ảnh nền phẳng rồi thử lại"
                    )
                crop = value.crop(box)
                crop.thumbnail((900, 900), Image.Resampling.LANCZOS)
                image = Image.new("RGBA", (1000, 1000))
                image.alpha_composite(crop, ((1000 - crop.width) // 2, 950 - crop.height))
        out = io.BytesIO()
        image.save(out, format="PNG")
        content = out.getvalue()
        fingerprint = hashlib.sha256(content).hexdigest()
        path = self.cfg.data_dir / "library/images" / f"{fingerprint}.png"
        write_atomic(path, content)
        part = AssetPart(
            id=request.asset_id,
            name=request.name,
            kind=request.kind,
            image=RasterImage(
                path=path.relative_to(self.cfg.data_dir).as_posix(),
                sha256=fingerprint,
                width=image.width,
                height=image.height,
            ),
            sprite=request.sprite
            or (
                SpriteBinding(character=PartRef(id=request.new_character.id))
                if request.new_character
                else None
            ),
            tags=request.tags,
            anchor=(500, 950),
            source=f"Artwork job {job.id}; {'imported image' if payload['input_sha256'] else '9Router ' + payload['model']}; sprite-gen 4.8.0 local cutout"
            if request.kind != "background"
            else f"Artwork job {job.id}; imported/9Router background",
        )
        validate_image(self.db, part, check_character=request.new_character is None)
        metadata = {
            "original_size": original_size,
            "request": request.model_dump(mode="json"),
            "model": payload["model"],
            "style": payload["style"],
            "imported": bool(payload["input_sha256"]),
            "image": part.image.model_dump(),
            "seconds": round(time.monotonic() - started, 2),
            "approved": False,
            "spritegen": json.loads((ROOT / "tools/spritegen-manifest.json").read_text())
            if request.kind != "background"
            else None,
        }
        atomic_json(folder / "provenance.json", metadata)
        # Publish part and job result in one transaction. A restart cannot create another version.
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            lease = c.execute(
                "SELECT 1 FROM artwork_jobs WHERE id=? AND owner=? AND state='running' AND lease_until>?",
                (job.id, owner, time.time()),
            ).fetchone()
            if not lease:
                raise Conflict("Artwork worker đã mất lease; bỏ kết quả chưa công bố")
            if request.new_character:
                exists = c.execute(
                    "SELECT 1 FROM documents WHERE collection='characters' AND id=?",
                    (request.new_character.id,),
                ).fetchone()
                if exists:
                    raise Conflict("ID nhân vật đã được tạo trong khi xử lý; không ghi đè")
            old = c.execute(
                "SELECT version,body FROM documents WHERE collection='parts' AND id=? ORDER BY version DESC LIMIT 1",
                (part.id,),
            ).fetchone()
            if old and json.loads(old["body"])["kind"] != part.kind:
                raise Conflict("ID đã dùng cho loại tài nguyên khác")
            part.version = old["version"] + 1 if old else 1
            if request.new_character:
                char = CharacterDefinition(
                    id=request.new_character.id,
                    name=request.new_character.name,
                    render_mode="sprite",
                    base_sprite=PartRef(id=part.id, version=part.version),
                )
                c.execute(
                    "INSERT INTO documents VALUES('characters',?,?,?)",
                    (char.id, char.version, char.model_dump_json()),
                )
            c.execute(
                "INSERT INTO documents VALUES('parts',?,?,?)", (part.id, part.version, part.model_dump_json())
            )
            c.execute(
                "UPDATE artwork_jobs SET state='completed',step='review',result=?,owner=NULL,lease_until=NULL,error=NULL,updated_at=? WHERE id=? AND owner=?",
                (PartRef(id=part.id, version=part.version).model_dump_json(), time.time(), job.id, owner),
            )
        self.db.event("artwork.completed", {"id": job.id, "asset": part.id, "version": part.version})
        return part
