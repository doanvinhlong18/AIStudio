import hashlib
import json
import re
from PIL import Image
from defusedxml import ElementTree as ET
from .db import Conflict
from .character_names import CharacterNames
from .models import AssetPart, CharacterDefinition, PartRef, Series

EXPRESSIONS = ["neutral", "happy", "sad", "angry", "surprised", "thinking"]
MOTIONS = ["idle", "nod", "wave", "point", "walk", "sit"]
OLD_BUN = '<circle cx="684" cy="291" r="95" fill="#42374e"/>'
FIXED_BUN_HAIR = '<circle cx="690" cy="145" r="56" fill="#42374e"/><path d="M313 269 Q283 61 480 65 Q705 37 698 284 L644 243 598 145 Q474 237 325 228Z" fill="#42374e"/><circle cx="656" cy="180" r="13" fill="#f9bf70"/>'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def svg(content):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000">{content}</svg>'


def inner(value):
    return value[value.index(">") + 1 : value.rindex("</svg>")]


def validate_svg(value):
    if len(value) > 200_000:
        raise ValueError("SVG quá lớn")
    root = ET.fromstring(value)
    if root.tag.split("}")[-1] != "svg" or root.get("viewBox") != "0 0 1000 1000":
        raise ValueError("SVG phải có viewBox 0 0 1000 1000")
    allowed = {
        "svg",
        "g",
        "path",
        "rect",
        "circle",
        "ellipse",
        "line",
        "polyline",
        "polygon",
        "defs",
        "linearGradient",
        "radialGradient",
        "stop",
    }
    for node in root.iter():
        if node.tag.split("}")[-1] not in allowed:
            raise ValueError("SVG chứa phần tử không được phép")
        for key, val in node.attrib.items():
            if key.lower().startswith("on") or key.split("}")[-1] in {"href", "src"}:
                raise ValueError("SVG chứa sự kiện hoặc tài nguyên bên ngoài")
            if re.search(r"url\s*\(|javascript:|@import", val, re.I):
                raise ValueError("SVG chứa tham chiếu bên ngoài")
    return value


def store_part(db, part):
    if db.capability("character_style") and part.kind in {"body", "hair", "outfit", "expression"}:
        raise ValueError("Series dùng nhân vật sticker PNG; không thêm chi tiết nhân vật SVG cũ")
    if part.image:
        validate_image(db, part)
    else:
        validate_svg(part.svg)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", part.id):
        raise ValueError("ID tài nguyên không hợp lệ")
    try:
        old = db.get("parts", part.id, part.version)
    except KeyError:
        old = None
    if old and {**AssetPart.model_validate(old).model_dump(mode="json"), "approved": False} != {
        **part.model_dump(mode="json"),
        "approved": False,
    }:
        raise Conflict("Phiên bản tài nguyên đã tồn tại; hãy tăng version.")
    if old:
        part.approved = old["approved"]
    db.put("parts", part, part.version)


def validate_image(db, part, *, check_character=True):
    image = part.image
    root = (db.path.parent / "library/images").resolve()
    target = (db.path.parent / image.path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("Không tìm thấy ảnh trong thư viện")
    if (
        target.name != image.sha256 + ".png"
        or hashlib.sha256(target.read_bytes()).hexdigest() != image.sha256
    ):
        raise ValueError("Ảnh thư viện không đúng checksum")
    with Image.open(target) as value:
        if value.format != "PNG" or value.size != (image.width, image.height):
            raise ValueError("Kích thước hoặc định dạng ảnh không đúng metadata")
        if part.kind in {"sprite", "prop"} and (
            value.mode != "RGBA" or value.getchannel("A").getextrema()[0] == 255
        ):
            raise ValueError("Sprite/đạo cụ cần nền trong suốt")
        value.load()
    if part.sprite and check_character:
        db.get("characters", part.sprite.character.id, part.sprite.character.version)


def validate_character(db, char):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", char.id) or not re.fullmatch(r"#[0-9a-fA-F]{6}", char.skin):
        raise ValueError("ID hoặc màu da không hợp lệ")
    if char.render_mode == "sprite":
        part = AssetPart.model_validate(db.get("parts", char.base_sprite.id, char.base_sprite.version))
        if part.kind != "sprite" or part.sprite.character != PartRef(id=char.id, version=char.version):
            raise ValueError("Ảnh chuẩn phải thuộc đúng phiên bản nhân vật sticker")
        validate_image(db, part)
        return
    for kind in ("body", "hair", "outfit"):
        ref = getattr(char, kind)
        part = db.get("parts", ref.id, ref.version)
        if part["kind"] != kind or part["rig"] != "front-v1":
            raise ValueError(f"Chi tiết {ref.id} không tương thích {kind}/front-v1")


def store_character(db, char):
    if db.capability("character_style") and char.render_mode != "sprite":
        raise ValueError("Series dùng nhân vật sticker PNG; không thêm nhân vật SVG cũ")
    validate_character(db, char)
    try:
        old = db.get("characters", char.id, char.version)
    except KeyError:
        old = None
    if old and {**CharacterDefinition.model_validate(old).model_dump(mode="json"), "approved": False} != {
        **char.model_dump(mode="json"),
        "approved": False,
    }:
        raise Conflict("Phiên bản nhân vật đã tồn tại; hãy tăng version.")
    if old:
        char.approved = old["approved"]
    db.put("characters", char, char.version)


def character_svg(db, char, expression="neutral"):
    if char.render_mode != "svg":
        raise ValueError("Nhân vật sticker dùng ảnh PNG chuẩn")
    values = []
    for ref in (char.body, char.outfit, char.hair, PartRef(id=f"expression-{expression}")):
        values.append(inner(db.get("parts", ref.id, ref.version)["svg"]).replace("#f4c7ab", char.skin))
    return svg("".join(values))


def character_sprite(db, char, expression="neutral"):
    candidates = [
        p
        for p in db.active_library("parts", all_versions=True)
        if p.get("sprite")
        and p["sprite"]["character"] == {"id": char.id, "version": char.version}
        and p["sprite"]["expression"] == expression
    ]
    part = (
        max(candidates, key=lambda p: (p["approved"], p["version"]))
        if candidates
        else db.get("parts", char.base_sprite.id, char.base_sprite.version)
    )
    result = AssetPart.model_validate(part)
    validate_image(db, result)
    return result


def catalog(db):
    characters = db.active_library("characters")
    identities = {v.id: v for v in CharacterNames(db).list(characters)}
    return {
        "parts": [
            {k: p.get(k) for k in ("id", "version", "name", "kind", "tags", "approved", "sprite")}
            for p in db.active_library("parts", all_versions=True)
        ],
        "characters": [
            {
                **{k: c.get(k) for k in ("id", "version", "approved", "render_mode", "base_sprite", "story_design", "story_style")},
                "name": identities[c["id"]].name,
                "aliases": identities[c["id"]].aliases,
                "name_revision": identities[c["id"]].revision,
            }
            for c in characters
        ],
        "expressions": EXPRESSIONS,
        "motions": MOTIONS,
    }


def repair_binh_bun(db):
    """Publish corrected candidates without changing any approved version or episode snapshot."""
    try:
        hair = AssetPart.model_validate(db.get("parts", "hair-3"))
        char = CharacterDefinition.model_validate(db.get("characters", "binh"))
    except KeyError:
        return
    if char.render_mode == "sprite":
        return
    if OLD_BUN in hair.svg:
        hair = hair.model_copy(
            update={"version": hair.version + 1, "svg": svg(FIXED_BUN_HAIR), "approved": False}
        )
        store_part(db, hair)
    if hair.svg != svg(FIXED_BUN_HAIR) or char.hair.id != hair.id or char.hair.version == hair.version:
        return
    previous = db.get("parts", char.hair.id, char.hair.version)
    if OLD_BUN not in previous["svg"]:
        return
    char = char.model_copy(
        update={
            "version": char.version + 1,
            "hair": PartRef(id=hair.id, version=hair.version),
            "approved": False,
        }
    )
    store_character(db, char)
    db.event("library.updated", {"character": char.id, "version": char.version, "change": "bun-position"})


def seed(db):
    if not db.list("series"):
        from .cast import seed_sticker_library

        seed_sticker_library(db)
        return
    # Existing workspaces keep history; removal of legacy cast uses the explicit migration.
    if not db.capability("character_style"):
        repair_binh_bun(db)


def seed_legacy(db):
    """Historical rig fixtures only. Never used to initialize an active studio."""
    if db.list("series"):
        repair_binh_bun(db)
        return
    db.put("series", Series())
    base = '<ellipse cx="500" cy="937" rx="220" ry="32" fill="#4b405a" opacity=".12"/>'
    base += '<g data-joint="left-leg"><rect x="382" y="746" width="94" height="166" rx="42" fill="#f4c7ab"/><ellipse cx="420" cy="909" rx="66" ry="32" fill="#353751"/></g>'
    base += '<g data-joint="right-leg"><rect x="524" y="746" width="94" height="166" rx="42" fill="#f4c7ab"/><ellipse cx="580" cy="909" rx="66" ry="32" fill="#353751"/></g>'
    base += '<g data-joint="left-arm"><path d="M365 526 Q278 555 300 711" fill="none" stroke="#f4c7ab" stroke-width="72" stroke-linecap="round"/><circle cx="300" cy="717" r="42" fill="#f4c7ab"/></g>'
    base += '<g data-joint="right-arm"><path d="M635 526 Q722 555 700 711" fill="none" stroke="#f4c7ab" stroke-width="72" stroke-linecap="round"/><circle cx="700" cy="717" r="42" fill="#f4c7ab"/></g>'
    base += '<rect x="363" y="484" width="274" height="327" rx="100" fill="#f4c7ab"/><rect x="453" y="421" width="94" height="110" rx="35" fill="#f4c7ab"/>'
    base += '<ellipse cx="315" cy="295" rx="34" ry="48" fill="#f4c7ab"/><ellipse cx="685" cy="295" rx="34" ry="48" fill="#f4c7ab"/><ellipse cx="500" cy="280" rx="185" ry="184" fill="#f4c7ab"/>'
    base += '<ellipse cx="377" cy="345" rx="34" ry="18" fill="#ed9998" opacity=".5"/><ellipse cx="623" cy="345" rx="34" ry="18" fill="#ed9998" opacity=".5"/>'
    parts = [("body-base", "Cơ thể chuẩn", "body", base)]
    hair = [
        '<path d="M313 273 Q273 78 472 67 Q670 31 697 267 L640 231 610 151 Q570 239 394 222 L340 299Z" fill="#343044"/><path d="M359 145 Q426 96 500 103" stroke="#62536b" stroke-width="15" fill="none" stroke-linecap="round"/>',
        '<path d="M316 321 Q245 60 475 61 Q725 43 693 327 L659 453 624 278 616 166 Q539 244 344 233 L373 455 313 415Z" fill="#564137"/><path d="M359 132 Q430 81 518 96" stroke="#896455" stroke-width="14" fill="none" stroke-linecap="round"/>',
        FIXED_BUN_HAIR,
        '<path d="M311 288 Q276 104 359 105 Q351 47 446 68 Q505 15 558 72 Q692 51 693 278 L647 247 600 169 547 221 494 165 428 219 364 194Z" fill="#665248"/>',
    ]
    parts += [
        (f"hair-{i + 1}", name, "hair", shape)
        for i, (name, shape) in enumerate(zip(["Tóc ngắn", "Tóc bob", "Tóc buộc", "Tóc xoăn"], hair))
    ]
    for i, color in enumerate(["#818bd5", "#e9a0a4", "#7cbaa6"]):
        shape = f'<path d="M417 483 Q500 544 583 483 L649 541 629 797 Q500 834 371 797 L351 541Z" fill="{color}"/>'
        shape += '<path d="M453 499 L500 547 547 499" fill="none" stroke="#ffffff" stroke-width="12" stroke-linejoin="round"/><rect x="533" y="588" width="62" height="55" rx="12" fill="#ffffff" opacity=".25"/>'
        parts.append((f"outfit-{i + 1}", ["Áo tím", "Áo hồng", "Áo xanh"][i], "outfit", shape))
    for name in EXPRESSIONS:
        eyes = '<g data-eyes="true"><ellipse cx="423" cy="286" rx="17" ry="24" fill="#373044"/><ellipse cx="577" cy="286" rx="17" ry="24" fill="#373044"/><circle cx="428" cy="279" r="6" fill="white"/><circle cx="582" cy="279" r="6" fill="white"/></g>'
        mouths = {
            "neutral": "M469 365 Q500 380 531 365",
            "happy": "M457 350 Q500 414 543 350Z",
            "sad": "M467 385 Q500 354 533 385",
            "angry": "M467 377 L533 377",
            "thinking": "M490 375 L528 375",
        }
        mouth = (
            '<ellipse cx="500" cy="371" rx="22" ry="30" fill="#8d4f5d"/>'
            if name == "surprised"
            else f'<path d="{mouths[name]}" fill="{"#8d4f5d" if name == "happy" else "none"}" stroke="#8d4f5d" stroke-width="10" stroke-linecap="round"/>'
        )
        brows = (
            '<path d="M397 244 L448 256 M552 256 L603 244" stroke="#56404b" stroke-width="10" stroke-linecap="round"/>'
            if name == "angry"
            else '<path d="M399 241 Q423 230 447 241 M553 241 Q577 230 601 241" fill="none" stroke="#56404b" stroke-width="9" stroke-linecap="round"/>'
        )
        parts.append((f"expression-{name}", name, "expression", eyes + brows + mouth))
    for id, name, color in [
        ("park", "Công viên", "#d8ecde"),
        ("room", "Phòng nhỏ", "#f5e7dd"),
        ("office", "Văn phòng", "#e0e5f7"),
    ]:
        shape = f'<rect width="1000" height="1000" fill="{color}"/><circle cx="810" cy="140" r="160" fill="#ffffff" opacity=".4"/><path d="M0 760 Q300 700 1000 780 L1000 1000 0 1000Z" fill="#c3c9c5" opacity=".4"/>'
        if id == "park":
            shape += '<rect x="120" y="400" width="38" height="350" rx="15" fill="#ae9986"/><circle cx="130" cy="350" r="170" fill="#abd0ad"/><circle cx="260" cy="400" r="110" fill="#b8d7af"/>'
        else:
            shape += '<rect x="90" y="130" width="310" height="340" rx="28" fill="#ffffff" opacity=".7"/><rect x="110" y="150" width="270" height="300" rx="16" fill="#bedbe3"/><path d="M245 150 V450 M110 300 H380" stroke="white" stroke-width="14"/><rect x="720" y="490" width="200" height="260" rx="20" fill="#c9b9b0"/>'
        parts.append((f"bg-{id}", name, "background", shape))
    props = [
        (
            '<rect x="300" y="300" width="400" height="350" rx="30" fill="#f0bd74"/><path d="M500 300 V650" stroke="#fff3d4" stroke-width="35"/>',
            "Hộp quà",
        ),
        (
            '<rect x="300" y="300" width="400" height="350" rx="24" fill="#98aecb"/><rect x="330" y="330" width="340" height="260" rx="12" fill="#e6edf8"/>',
            "Laptop",
        ),
        (
            '<rect x="340" y="330" width="270" height="300" rx="70" fill="#e29ca3"/><circle cx="650" cy="450" r="75" fill="none" stroke="#e29ca3" stroke-width="40"/>',
            "Tách trà",
        ),
        (
            '<rect x="330" y="250" width="340" height="460" rx="20" fill="#8db7a1"/><path d="M395 340 H600 M395 410 H600" stroke="#e8f2e6" stroke-width="25"/>',
            "Quyển sách",
        ),
        (
            '<path d="M380 540 H620 L580 760 H420Z" fill="#c5967f"/><path d="M500 550 V260" stroke="#6b9d76" stroke-width="24"/><ellipse cx="415" cy="340" rx="90" ry="48" fill="#8abc90" transform="rotate(30 415 340)"/><ellipse cx="580" cy="280" rx="90" ry="48" fill="#8abc90" transform="rotate(-30 580 280)"/>',
            "Chậu cây",
        ),
        (
            '<path d="M500 220 L580 400 770 420 620 560 660 760 500 650 340 760 380 560 230 420 420 400Z" fill="#efd184"/>',
            "Ngôi sao",
        ),
    ]
    parts += [(f"prop-{i + 1}", name, "prop", shape) for i, (shape, name) in enumerate(props)]
    for id, name, kind, shape in parts:
        store_part(db, AssetPart(id=id, name=name, kind=kind, tags=[name, kind], svg=svg(shape)))
    for id, name, hair_id, outfit_id in [
        ("an", "An", "hair-1", "outfit-1"),
        ("binh", "Bình", "hair-3", "outfit-2"),
    ]:
        store_character(
            db,
            CharacterDefinition(
                id=id,
                name=name,
                body=PartRef(id="body-base"),
                hair=PartRef(id=hair_id),
                outfit=PartRef(id=outfit_id),
            ),
        )
    db.capability("seed_manifest", {"parts": [p[0] for p in parts], "characters": ["an", "binh"]})
    db.event("library.seeded", {"parts": len(parts), "characters": 2})
