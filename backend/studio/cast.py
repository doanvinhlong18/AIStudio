"""Adopt the sticker cast without changing historical version bodies or rendered files."""

import hashlib
import json
import uuid

from PIL import Image

from .models import AssetPart, CharacterDefinition, PartRef, RasterImage, Series, SpriteBinding, STICKER_STYLE
from .settings import ROOT

POLICY = "sticker-cast-v1"
LEGACY_PART_KINDS = {"body", "hair", "outfit", "expression"}


def seed_sticker_library(db):
    adopt_sticker_cast(db, fresh=True)
    install_neutral_cast(db)


def install_neutral_cast(db):
    """Install the saved five-design pack once; preserve approvals of existing designs."""
    from .assets import validate_image

    folder = ROOT / "output/imagegen/cast-neutral-v1"
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        return {"installed": False, "reason": "pack-not-exported"}
    previous = db.capability("neutral_cast_v1")
    if previous:
        return previous
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["id"] != "neutral-cast-v1" or len(manifest["characters"]) != 5:
        raise ValueError("Bộ nhân vật cần đúng năm mẫu")
    if sorted(e["gender_design"] for e in manifest["characters"]) != [
        "female",
        "female",
        "male",
        "male",
        "male",
    ]:
        raise ValueError("Bộ nhân vật cần ba nam và hai nữ")
    prepared = []
    for entry in manifest["characters"]:
        if entry["file"] != entry["id"] + ".png" or not (folder / entry["file"]).resolve().is_relative_to(
            folder.resolve()
        ):
            raise ValueError("Đường dẫn ảnh bộ nhân vật không hợp lệ")
        content = (folder / entry["file"]).read_bytes()
        sha = hashlib.sha256(content).hexdigest()
        if sha != entry["sha256"]:
            raise ValueError("Checksum bộ nhân vật không đúng")
        target = db.path.parent / "library/images" / f"{sha}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file():
            partial = target.with_suffix(f".{uuid.uuid4().hex}.partial")
            partial.write_bytes(content)
            partial.replace(target)
        part = AssetPart(
            id=entry["asset_id"],
            name=entry["name"] + " — đứng nghỉ",
            kind="sprite",
            image=RasterImage(
                path=f"library/images/{sha}.png", sha256=sha, width=entry["width"], height=entry["height"]
            ),
            sprite=SpriteBinding(character=PartRef(id=entry["id"])),
            tags=entry["tags"],
            anchor=(500, 950),
            source=f"Original studio design, neutral-cast-v1/{entry['id']}.metadata.json; not assigned an identity",
        )
        char = CharacterDefinition(
            id=entry["id"], name=entry["name"], render_mode="sprite", base_sprite=PartRef(id=part.id)
        )
        validate_image(db, part, check_character=False)
        prepared.append((char, part))
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        previous = c.execute("SELECT body FROM capabilities WHERE name='neutral_cast_v1'").fetchone()
        if previous:
            return json.loads(previous[0])
        for char, part in prepared:
            old = c.execute(
                "SELECT body FROM documents WHERE collection='characters' AND id=? ORDER BY version DESC LIMIT 1",
                (char.id,),
            ).fetchone()
            if old:
                existing = CharacterDefinition.model_validate_json(old[0])
                base = (
                    c.execute(
                        "SELECT body FROM documents WHERE collection='parts' AND id=? AND version=?",
                        (existing.base_sprite.id, existing.base_sprite.version),
                    ).fetchone()
                    if existing.base_sprite
                    else None
                )
                if (
                    existing.render_mode != "sprite"
                    or not base
                    or json.loads(base[0]).get("image", {}).get("sha256") != part.image.sha256
                ):
                    raise ValueError(f"ID {char.id} đã được dùng cho mẫu khác; không ghi đè")
                continue
            if c.execute("SELECT 1 FROM documents WHERE collection='parts' AND id=?", (part.id,)).fetchone():
                raise ValueError(f"ID tài nguyên {part.id} đã tồn tại")
            c.execute(
                "INSERT INTO documents VALUES('characters',?,?,?)",
                (char.id, char.version, char.model_dump_json()),
            )
            c.execute(
                "INSERT INTO documents VALUES('parts',?,?,?)", (part.id, part.version, part.model_dump_json())
            )
        record = {"id": "neutral-cast-v1", "characters": [char.id for char, _ in prepared]}
        c.execute("INSERT INTO capabilities VALUES('neutral_cast_v1',?)", (json.dumps(record),))
        row = c.execute("SELECT body FROM capabilities WHERE name='seed_manifest'").fetchone()
        seed_manifest = json.loads(row[0]) if row else {"parts": [], "characters": []}
        seed_manifest["parts"] = list(
            dict.fromkeys(seed_manifest["parts"] + [part.id for _, part in prepared])
        )
        seed_manifest["characters"] = list(dict.fromkeys(seed_manifest["characters"] + record["characters"]))
        c.execute(
            "INSERT OR REPLACE INTO capabilities VALUES('seed_manifest',?)", (json.dumps(seed_manifest),)
        )
    db.event("library.cast-pack", record)
    return record


def adopt_sticker_cast(db, fresh=False):
    """One transaction publishes the independent cast and retires all SVG characters."""
    if db.capability("character_style"):
        return db.capability("character_style")
    from .assets import validate_image

    definitions = [
        ("binh-sticker-idle", "Bình — sticker đứng nghỉ", "binh-sticker-v1.png", "neutral", "idle"),
        ("binh-sticker-wave", "Bình — vui, vẫy tay", "binh-sticker-wave-v1.png", "happy", "wave"),
    ]
    parts = []
    for id, name, filename, expression, motion in definitions:
        try:
            existing = AssetPart.model_validate(db.get("parts", id))
            if existing.kind != "sprite" or not existing.sprite or existing.sprite.character.id != "binh":
                raise ValueError(f"ID {id} đã được dùng cho tài nguyên khác")
            validate_image(db, existing)
            part = existing.model_copy(deep=True)
        except KeyError:
            source = ROOT / "output/imagegen" / filename
            content = source.read_bytes()
            sha = hashlib.sha256(content).hexdigest()
            with Image.open(source) as image:
                width, height = image.size
                if (
                    image.format != "PNG"
                    or image.mode != "RGBA"
                    or image.getchannel("A").getextrema()[0] == 255
                ):
                    raise ValueError("Bộ mẫu sticker cần PNG nền trong suốt")
            target = db.path.parent / "library/images" / f"{sha}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(".partial.png")
            partial.write_bytes(content)
            partial.replace(target)
            part = AssetPart(
                id=id,
                name=name,
                kind="sprite",
                image=RasterImage(path=f"library/images/{sha}.png", sha256=sha, width=width, height=height),
                sprite=SpriteBinding(character=PartRef(id="binh"), expression=expression, motion=motion),
                anchor=(500, 950),
                tags=["sticker", "cream-outline", "binh"],
                source=f"Original studio artwork; bundled {filename}; sprite-gen cutout; Apache-2.0 tool",
            )
        parts.append(part)

    if fresh:
        source = ROOT / "output/imagegen/vietnamese-room-v2-portrait.png"
        content = source.read_bytes()
        sha = hashlib.sha256(content).hexdigest()
        with Image.open(source) as image:
            width, height = image.size
        target = db.path.parent / "library/images" / f"{sha}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".partial.png")
        partial.write_bytes(content)
        partial.replace(target)
        parts.append(
            AssetPart(
                id="painted-room",
                name="Phòng Việt Nam — nền vẽ",
                kind="background",
                image=RasterImage(path=f"library/images/{sha}.png", sha256=sha, width=width, height=height),
                source="Original studio background, generated through 9Router; awaiting art review",
            )
        )

    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        previous = c.execute("SELECT body FROM capabilities WHERE name='character_style'").fetchone()
        if previous:
            return json.loads(previous[0])
        latest = c.execute(
            "SELECT MAX(version) FROM documents WHERE collection='characters' AND id='binh'"
        ).fetchone()[0]
        version = (latest or 0) + 1
        for part in parts:
            current = c.execute(
                "SELECT MAX(version) FROM documents WHERE collection='parts' AND id=?", (part.id,)
            ).fetchone()[0]
            part.version = (current or 0) + 1
            if part.sprite:
                part.sprite.character = PartRef(id="binh", version=version)
        char = CharacterDefinition(
            id="binh",
            version=version,
            name="Bình",
            render_mode="sprite",
            base_sprite=PartRef(id=parts[0].id, version=parts[0].version),
            approved=all(p.approved for p in parts if p.sprite),
        )
        # Archive separately: approved documents/snapshots remain byte-for-byte intact.
        archived = 0
        rows = c.execute(
            "SELECT collection,id,version,body FROM documents WHERE collection IN ('parts','characters')"
        ).fetchall()
        retired_characters = {
            (row["id"], row["version"])
            for row in rows
            if row["collection"] == "characters"
            and json.loads(row["body"]).get("render_mode", "svg") == "svg"
        }
        for row in rows:
            value = json.loads(row["body"])
            legacy = (row["collection"] == "characters" and value.get("render_mode", "svg") == "svg") or (
                row["collection"] == "parts"
                and (
                    value["kind"] in LEGACY_PART_KINDS
                    or (
                        value.get("sprite")
                        and (value["sprite"]["character"]["id"], value["sprite"]["character"]["version"])
                        in retired_characters
                    )
                )
            )
            if legacy:
                c.execute(
                    "INSERT OR IGNORE INTO archived_library VALUES(?,?,?,?)",
                    (row["collection"], row["id"], row["version"], POLICY),
                )
                archived += 1
        c.execute(
            "INSERT INTO documents VALUES('characters',?,?,?)",
            (char.id, char.version, char.model_dump_json()),
        )
        for part in parts:
            c.execute(
                "INSERT INTO documents VALUES('parts',?,?,?)", (part.id, part.version, part.model_dump_json())
            )
        row = c.execute(
            "SELECT body FROM documents WHERE collection='series' AND id='main' AND version=1"
        ).fetchone()
        series = Series.model_validate_json(row[0]) if row else Series()
        series.style = STICKER_STYLE
        series.artwork_approved = char.approved
        c.execute("INSERT OR REPLACE INTO documents VALUES('series','main',1,?)", (series.model_dump_json(),))
        policy = {
            "id": POLICY,
            "mode": "sprite",
            "character": {"id": char.id, "version": char.version},
            "archived_versions": archived,
            "fresh": fresh,
        }
        c.execute("INSERT OR REPLACE INTO capabilities VALUES('character_style',?)", (json.dumps(policy),))
        c.execute(
            "INSERT OR REPLACE INTO capabilities VALUES('seed_manifest',?)",
            (json.dumps({"parts": [p.id for p in parts], "characters": [char.id]}),),
        )
    db.event("library.sticker-cast", policy)
    return policy
