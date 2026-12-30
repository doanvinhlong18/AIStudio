"""Names belong to stable character IDs; artwork, voices and old episodes stay immutable."""

import json
import unicodedata

from .db import Conflict
from .models import CharacterIdentity


def name_key(value):
    return unicodedata.normalize("NFC", " ".join(value.split())).casefold()


class CharacterNames:
    def __init__(self, db):
        self.db = db

    def list(self, characters=None):
        profiles = {p["id"]: p for p in self.db.list("character_names")}
        return [
            CharacterIdentity.model_validate(profiles.get(c["id"], {"id": c["id"], "name": c["name"]}))
            for c in (self.db.active_library("characters") if characters is None else characters)
        ]

    def get(self, id):
        for identity in self.list():
            if identity.id == id:
                return identity
        raise KeyError(id)

    def display(self, values):
        names = {p["id"]: p["name"] for p in self.db.list("character_names")}
        return [{**c, "name": names.get(c["id"], c["name"])} for c in values]

    def rename(self, id, request, *, operation_id=None):
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            active = {}
            for row in c.execute(
                "SELECT d.id,d.body FROM documents d WHERE d.collection='characters' AND NOT EXISTS (SELECT 1 FROM archived_library a WHERE a.collection=d.collection AND a.id=d.id AND a.version=d.version) ORDER BY d.id,d.version DESC"
            ):
                active.setdefault(row["id"], json.loads(row["body"]))
            if id not in active:
                raise KeyError(id)
            profiles = {
                row["id"]: CharacterIdentity.model_validate_json(row["body"])
                for row in c.execute("SELECT id,body FROM documents WHERE collection='character_names'")
            }
            old = profiles.get(id, CharacterIdentity(id=id, name=active[id]["name"]))
            if operation_id:
                receipt = c.execute(
                    "SELECT body FROM capabilities WHERE name=?", (f"character-rename:{operation_id}",)
                ).fetchone()
                if receipt:
                    saved = json.loads(receipt[0])
                    if saved["id"] != id or saved["name"] != request.name:
                        raise Conflict("Mã đổi tên đã dùng cho yêu cầu khác")
                    return old
            if old.revision != request.expected_revision:
                raise Conflict("Tên nhân vật đã thay đổi; tải lại trước khi lưu")
            if any(
                name_key(profiles[other].name if other in profiles else value["name"])
                == name_key(request.name)
                for other, value in active.items()
                if other != id
            ):
                raise Conflict("Tên này đã được dùng cho nhân vật khác; chọn tên khác để dễ phân biệt nhé.")
            value = old
            if old.name != request.name:
                aliases = {
                    name_key(name): name
                    for name in [*old.aliases, old.name]
                    if name_key(name) != name_key(request.name)
                }
                value = CharacterIdentity(
                    id=id, name=request.name, revision=old.revision + 1, aliases=list(aliases.values())
                )
                c.execute(
                    "INSERT INTO documents VALUES('character_names',?,1,?) ON CONFLICT(collection,id,version) DO UPDATE SET body=excluded.body",
                    (id, value.model_dump_json()),
                )
            if operation_id:
                c.execute(
                    "INSERT INTO capabilities VALUES(?,?)",
                    (
                        f"character-rename:{operation_id}",
                        json.dumps({"id": id, "name": request.name, "revision": value.revision}),
                    ),
                )
        if value.revision != old.revision:
            self.db.event("character.renamed", {"id": id, "name": value.name, "revision": value.revision})
        return value
