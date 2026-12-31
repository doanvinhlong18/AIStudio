"""Versioned voice bindings, independent of a character's artwork version."""

import json

from .assets import digest
from .db import Conflict
from .models import CharacterVoice, VoiceEngine
from .settings import ROOT


def voice_manifest():
    return json.loads((ROOT / "models/dialogue-voices.json").read_text(encoding="utf-8"))


def engine_spec():
    return VoiceEngine.model_validate({k: v for k, v in voice_manifest().items() if k != "presets"})


class Voices:
    def __init__(self, db, *, narrator=False):
        self.db = db
        self.narrator = narrator
        self.collection = "narrator_voices" if narrator else "character_voices"
        self.sample_prefix = "narrator_voice_sample" if narrator else "character_voice_sample"

    def list(self):
        if self.narrator:
            return [CharacterVoice.model_validate(v) for v in self.db.list(self.collection)]
        active = {c["id"] for c in self.db.active_library("characters")}
        return [
            CharacterVoice.model_validate(v) for v in self.db.list("character_voices") if v["id"] in active
        ]

    def cast(self):
        return {v.id: v for v in self.list() if v.approved}

    def assign(self, id, request):
        if self.narrator:
            if id != "narrator":
                raise ValueError("Giọng dẫn truyện phải tách khỏi dàn nhân vật")
        else:
            char = self.db.get("characters", id)
            self.db.require_active("characters", id, char["version"])
        if request.preset not in {p["id"] for p in voice_manifest()["presets"]}:
            raise ValueError("Giọng không có trong danh mục preset đã kiểm tra")
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                f"SELECT body FROM documents WHERE collection='{self.collection}' AND id=? ORDER BY version DESC LIMIT 1",
                (id,),
            ).fetchone()
            old = CharacterVoice.model_validate_json(row[0]) if row else None
            if (old.version if old else 0) != request.expected_version:
                raise Conflict("Giọng nhân vật đã thay đổi; tải lại trước khi lưu")
            engine = engine_spec()
            if old and old.preset == request.preset and old.engine == engine:
                return old
            value = CharacterVoice(
                id=id, version=(old.version + 1 if old else 1), preset=request.preset, engine=engine
            )
            c.execute(
                f"INSERT INTO documents VALUES('{self.collection}',?,?,?)",
                (id, value.version, value.model_dump_json()),
            )
        self.db.event(
            "narrator.voice_changed" if self.narrator else "character.voice_changed",
            {"id": id, "version": value.version},
        )
        return value

    def get(self, id, version):
        return CharacterVoice.model_validate(self.db.get(self.collection, id, version))

    def record_sample(self, profile, sample):
        self.db.capability(
            f"{self.sample_prefix}:{profile.id}:{profile.version}",
            {
                "profile_digest": digest(profile.model_dump(exclude={"approved"})),
                "audio": sample.model_dump(),
            },
        )

    def approve(self, id, version):
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                f"SELECT body FROM documents WHERE collection='{self.collection}' AND id=? AND version=?",
                (id, version),
            ).fetchone()
            if not row:
                raise KeyError(id)
            value = CharacterVoice.model_validate_json(row[0])
            sample = c.execute(
                "SELECT body FROM capabilities WHERE name=?", (f"{self.sample_prefix}:{id}:{version}",)
            ).fetchone()
            proof = json.loads(sample[0]) if sample else {}
            if proof.get("profile_digest") != digest(value.model_dump(exclude={"approved"})):
                raise ValueError("Tạo và nghe mẫu đúng phiên bản giọng trước khi duyệt")
            path = (self.db.path.parent / proof["audio"]["path"]).resolve()
            if not path.is_relative_to((self.db.path.parent / "artifacts").resolve()) or not path.is_file():
                raise ValueError("File mẫu giọng không còn tồn tại; hãy tạo lại")
            value.approved = True
            c.execute(
                f"UPDATE documents SET body=? WHERE collection='{self.collection}' AND id=? AND version=?",
                (value.model_dump_json(), id, version),
            )
        self.db.event(
            "narrator.voice_approved" if self.narrator else "character.voice_approved",
            {"id": id, "version": version},
        )
        return value
