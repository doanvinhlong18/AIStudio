"""Durable artwork queue. 9Router generates; isolated sprite-gen only processes pixels."""

import hashlib
import io
import json
import os
import re
import uuid
import time

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from .assets import digest, validate_image
from .character_names import CharacterNames
from .db import Conflict
from .image_engines import image_engine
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
from .visual_styles import direction
from .r2_sync import queue_document, queue_file, queue_manifest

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
    partial = path.with_name(path.name + "." + uuid.uuid4().hex + ".partial")
    partial.write_bytes(data)
    partial.replace(path)


class Artwork:
    def __init__(self, cfg, db, runtime):
        self.cfg, self.db, self.runtime = cfg, db, runtime
        self._image_capability, self._capability_until = None, 0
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
            "generation_provider": self.cfg.image_engine,
            "visual_style": self.db.get("series", "main").get("visual_style", "series"),
            "video_format": self.db.get("series", "main").get("video_format", "portrait"),
        }

    def upload(self, raw):
        data = png_bytes(raw)
        if len(data) > MAX_BYTES:
            raise ValueError("Ảnh PNG sau chuẩn hóa vượt giới hạn 18 MB")
        id = hashlib.sha256(data).hexdigest()
        path = self.cfg.data_dir / "jobs/uploads" / (id + ".png")
        write_atomic(path, data)
        with Image.open(path) as image:
            width, height = image.size
        return {
            "id": id,
            "url": f"/api/artwork/uploads/{id}",
            "bytes": len(data),
            "width": width,
            "height": height,
        }

    def uploaded_path(self, id):
        if not re.fullmatch(r"[a-f0-9]{64}", id):
            raise ValueError("Mã ảnh tải lên không hợp lệ")
        path = self.cfg.data_dir / "jobs/uploads" / (id + ".png")
        if not path.is_file():
            raise KeyError(id)
        if hashlib.sha256(path.read_bytes()).hexdigest() != id:
            raise ValueError("Ảnh tải lên không đúng checksum")
        return path

    def enqueue(self, request, imported=None, *, style_override=None):
        if request.kind != "background" and not request.character_draft and not self.status()["installed"]:
            raise ValueError("Chưa cài sprite-gen. Chạy python scripts/setup_spritegen.py")
        if (
            imported is None
            and self.cfg.image_engine == "9router"
            and (not self.cfg.router_key or not self.cfg.image_model)
        ):
            raise ValueError("Cấu hình STUDIO_ROUTER_KEY và STUDIO_IMAGE_MODEL để tạo ảnh qua 9Router")
        if request.sprite:
            char = self.db.require_active(
                "characters", request.sprite.character.id, request.sprite.character.version
            )
            if (
                not request.reference
                and not request.reference_upload
                and char.get("render_mode") == "sprite"
                and imported is None
            ):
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
        uploaded = (
            self.uploaded_path(request.reference_upload).read_bytes() if request.reference_upload else None
        )
        data = png_bytes(imported) if imported is not None else None
        # Model and series art direction are snapshots; queued work cannot silently change.
        series = self.db.get("series", "main")
        preset = (
            request.visual_style if request.visual_style != "series" else series.get("visual_style", "series")
        )
        if preset != "series":
            request = request.model_copy(update={"visual_style": preset})
        payload = {
            "request": request.model_dump(mode="json"),
            "input_sha256": hashlib.sha256(data).hexdigest() if data else None,
            "reference_upload_sha256": request.reference_upload,
            "model": self.cfg.image_model,
            "engine": self.cfg.image_engine,
            "style": style_override or direction(preset, series["style"]),
        }
        id = digest({"request_key": request.request_key})[:24]
        now = time.time()
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT * FROM artwork_jobs WHERE id=?", (id,)).fetchone()
            if old:
                old_payload = json.loads(old["payload"])
                old_payload.setdefault("engine", "9router")
                old_payload.setdefault("reference_upload_sha256", None)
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
            if uploaded is not None:
                write_atomic(self.folder(id) / "reference.png", uploaded)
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

    async def capability_status(self):
        if self._image_capability is None or time.monotonic() > self._capability_until:
            self._image_capability = await image_engine(self.cfg).probe()
            self._capability_until = time.monotonic() + 30
        return {**self.status(), "image_capability": self._image_capability}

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
        flat = request.visual_style == "flat_2d"
        if "environment" in request.tags and not flat:
            common = "Original semi-realistic 2D Vietnamese environment artwork. Follow the environment art direction and metric layout in the brief. The fixed chibi cast has a separate sticker style; do not apply sticker proportions or decorative borders to architecture and environment props. No text, watermark, logo or people.\n"
        if request.kind == "background":
            composition = "horizontal 16:9" if request.image_format == "landscape" else "vertical 9:16"
            common += f"A polished {composition} illustrated environment, coherent perspective, one light direction, clear floor for actors in the lower half. No characters. Keep architectural edges complete.\n"
            if "environment" in request.tags:
                foot_line = 83 if request.image_format == "landscape" else 75
                common += f"The character foot line is about {foot_line} percent of image height; preserve clear believable floor contact there unless a character-plane layer explicitly changes that staging.\n"
        else:
            color = "pure magenta #ff00ff" if request.key_color == "magenta" else "pure green #00ff00"
            silhouette = (
                "Semi-realistic environment prop, natural materials and physically supported construction. No decorative sticker border."
                if request.kind == "prop" and "environment" in request.tags and not flat
                else "Dark ink outline and flat color silhouette; no cream sticker border."
                if flat
                else "Clean illustrated sticker silhouette and cream outline."
            )
            common += f"One isolated subject on a perfectly flat {color} background, with that color absent from the subject. No gradients or cast shadow on the background. {silhouette} Full silhouette visible, 10 percent margin on every edge.\n"
        if request.sprite:
            char = self.db.get("characters", request.sprite.character.id, request.sprite.character.version)
            char = CharacterNames(self.db).display([char])[0]
            common += f"Character {char['name']}. Draw one full-body still pose: {request.sprite.motion}; expression: {request.sprite.expression}. Preserve the reference's face, outfit, hair and proportions when supplied. No sprite grid, no multiple figures.\n"
            if request.sprite.view != "unspecified":
                common += f"Camera/body view: {request.sprite.view}. Face and chest orientation: SCREEN {request.sprite.facing.upper()} (viewer's direction). Preserve the character's identity and side-specific details.\n"
        if request.new_character and request.reference_upload and request.reference_mode == "identity":
            common += "Create a new illustrated full-body character based on the uploaded subject. Preserve the visible face, hair, clothing and distinctive appearance, except for changes explicitly requested in the brief. Adapt to the series illustration style. Do not identify the person or invent a name, biography or role. No lettering.\n"
        elif request.new_character:
            common += "Create a NEW distinct character design, one full-body relaxed standing pose, neutral friendly expression. If a style reference is supplied, use it as a STYLE REFERENCE ONLY: match its illustration technique, palette, scale and line weight, while following the selected art direction. Choose gender presentation, face, hair and clothes according to the brief. Do NOT copy an existing character's identity or outfit. Use a role or occupation explicitly supplied in the brief to guide appearance, clothing and relevant props. Do not invent a biography, name or role that the user did not supply. No lettering.\n"
        if request.sprite and request.sprite.mouth != "unspecified":
            common += f"Mouth state: {request.sprite.mouth}. Change only the mouth; preserve the reference body, camera, head position, eyes, outfit, scale and proportions exactly. Keep the full body aligned to the same canvas, with no extra objects.\n"
        if request.new_character and not request.reference_upload:
            common += "Use a relaxed closed mouth at rest, with a neutral friendly expression.\n"
        if request.kind == "background" and request.reference_upload:
            common += "Use the uploaded background as a visual reference. Preserve its camera angle, architectural layout and key objects unless the brief explicitly requests changes. Apply the requested illustration style and lighting.\n"
        return common + "Art brief:\n" + request.prompt

    async def generate(self, job, model, style):
        request = job.request
        with self.db.connect() as connection:
            payload = json.loads(
                connection.execute("SELECT payload FROM artwork_jobs WHERE id=?", (job.id,)).fetchone()[0]
            )
        selected = payload.get("engine", "9router")
        reference = None
        if request.reference_upload:
            reference = self.folder(job.id) / "reference.png"
            if not reference.is_file() or hashlib.sha256(reference.read_bytes()).hexdigest() != payload.get(
                "reference_upload_sha256"
            ):
                raise ValueError("Không tìm thấy bản tham chiếu đã xác minh; chưa gọi model")
        elif request.reference:
            part = AssetPart.model_validate(
                self.db.get("parts", request.reference.id, request.reference.version)
            )
            validate_image(self.db, part)
            reference = self.cfg.data_dir / part.image.path
        self.db.event("artwork.requested", {"id": job.id, "model": model, "engine": selected})
        async with self.runtime.slots:
            raw = await image_engine(self.cfg, selected, client_factory=httpx.AsyncClient).generate(
                self.prompt(request, style),
                model,
                (
                    "background-landscape"
                    if request.kind == "background" and request.image_format == "landscape"
                    else request.kind
                ),
                reference,
                self.folder(job.id),
            )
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
        if request.character_draft:
            metadata = {
                "request": request.model_dump(mode="json"),
                "model": payload["model"],
                "engine": payload.get("engine", "9router"),
                "style": payload["style"],
                "character_draft": True,
                "approved": False,
                "seconds": round(time.monotonic() - started, 2),
            }
            atomic_json(folder / "provenance.json", metadata)
            with self.db.connect() as c:
                c.execute("BEGIN IMMEDIATE")
                updated = c.execute(
                    "UPDATE artwork_jobs SET state='completed',step='review',result=NULL,owner=NULL,lease_until=NULL,error=NULL,updated_at=? "
                    "WHERE id=? AND owner=? AND state='running' AND lease_until>?",
                    (time.time(), job.id, owner, time.time()),
                ).rowcount
                if not updated:
                    raise Conflict("Artwork worker đã mất lease; chưa công bố bản nháp")
                if self.db.r2_auto_upload:
                    files = [
                        queue_file(c, self.db, raw_path),
                        queue_file(c, self.db, folder / "provenance.json"),
                    ]
                    if request.reference_upload:
                        files.append(queue_file(c, self.db, folder / "reference.png"))
                    queue_manifest(c, self.db, "character-design", metadata, files)
            self.db.event("artwork.completed", {"id": job.id, "character_draft": True})
            return None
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
            with Image.open(raw_path) as source:
                rgba = source.convert("RGBA")
                corners = [
                    (0, 0),
                    (rgba.width - 1, 0),
                    (0, rgba.height - 1),
                    (rgba.width - 1, rgba.height - 1),
                ]
                native_alpha = (
                    all(rgba.getpixel(p)[3] <= 8 for p in corners)
                    and rgba.getchannel("A").getbbox() is not None
                )
                if native_alpha:
                    # Re-keying an already transparent PNG can mistake near-black RGB
                    # in transparent corners for the key and erase hair/ink outlines.
                    rgba.save(output)
            if not native_alpha:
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
                if request.sprite and request.sprite.mouth != "unspecified" and "performance" in request.tags:
                    # Keep the reference canvas: separate bounding-box fits cause mouth-frame jitter.
                    image = value.resize((1000, 1000), Image.Resampling.LANCZOS)
                else:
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
            source=f"Artwork job {job.id}; {'imported image' if payload['input_sha256'] else payload.get('engine', '9router') + ' ' + payload['model']}; sprite-gen 4.8.0 local cutout"
            if request.kind != "background"
            else f"Artwork job {job.id}; {payload.get('engine', '9router')} background",
        )
        validate_image(self.db, part, check_character=request.new_character is None)
        metadata = {
            "original_size": original_size,
            "request": request.model_dump(mode="json"),
            "model": payload["model"],
            "style": payload["style"],
            "imported": bool(payload["input_sha256"]),
            "engine": payload.get("engine", "9router"),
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
            queue_document(c, self.db, "parts", part.model_dump(mode="json"))
            if request.new_character:
                queue_document(c, self.db, "characters", char.model_dump(mode="json"))
            if self.db.r2_auto_upload:
                original = queue_file(c, self.db, raw_path)
                provenance = queue_file(c, self.db, folder / "provenance.json")
                files = [original, provenance]
                if request.reference_upload:
                    files.append(queue_file(c, self.db, folder / "reference.png"))
                queue_manifest(
                    c, self.db, "artwork", {"job_id": job.id, "part": part.model_dump(mode="json")}, files
                )
            c.execute(
                "UPDATE artwork_jobs SET state='completed',step='review',result=?,owner=NULL,lease_until=NULL,error=NULL,updated_at=? WHERE id=? AND owner=?",
                (PartRef(id=part.id, version=part.version).model_dump_json(), time.time(), job.id, owner),
            )
        self.db.event("artwork.completed", {"id": job.id, "asset": part.id, "version": part.version})
        return part
