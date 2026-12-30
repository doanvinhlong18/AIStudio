import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from studio.api import create_app
from studio.artwork import Artwork
from studio.assets import catalog
from studio.character_names import CharacterNames
from studio.db import Conflict, Database
from studio.models import (
    ArtworkRequest,
    EpisodeSpec,
    PartRef,
    RenameCharacter,
    Script,
    ScriptScene,
    SpriteBinding,
    VoiceAssignment,
)
from studio.voices import Voices, voice_manifest


def test_api_name_is_persistent_and_projects_into_library_catalog_and_prompts(config):
    app = create_app(config)
    client, db = TestClient(app), app.state.db
    original = db.get("characters", "binh")
    profile = Voices(db).assign(
        "binh", VoiceAssignment(preset=voice_manifest()["presets"][0]["id"], expected_version=0)
    )
    profile.approved = True
    db.put("character_voices", profile, profile.version)
    db.save_episode(
        EpisodeSpec(
            id="old-episode",
            idea="Bình chăm cây",
            created_at=time.time(),
            script=Script(
                title="Bình chăm cây",
                description="",
                hashtags=[],
                scenes=[ScriptScene(id="s1", narration="Bình chăm cây.", visual="Trong vườn")],
            ),
            script_approved=True,
        )
    )
    with db.connect() as c:
        before = [tuple(r) for r in c.execute("SELECT * FROM documents ORDER BY collection,id,version")]
    result = client.patch(
        "/api/characters/binh/name", json={"name": "  Ha\u0300\u00a0  My  ", "expected_revision": 0}
    )
    assert result.status_code == 200
    assert result.json() == {"id": "binh", "name": "Hà My", "revision": 1, "aliases": [original["name"]]}
    with db.connect() as c:
        after = [
            tuple(r)
            for r in c.execute(
                "SELECT * FROM documents WHERE collection!='character_names' ORDER BY collection,id,version"
            )
        ]
    assert after == before  # Artwork, references, approvals, voice and old episodes are byte-for-byte intact.
    restarted = TestClient(create_app(config))
    identity = next(c for c in restarted.get("/api/character-identities").json() if c["id"] == "binh")
    assert identity == result.json()
    characters = restarted.get("/api/characters").json()
    assert all(c["name"] == "Hà My" for c in characters if c["id"] == "binh")
    assert next(c for c in catalog(db)["characters"] if c["id"] == "binh")["aliases"] == [original["name"]]
    prompt = Artwork(config, db, None).prompt(
        ArtworkRequest(
            request_key="name-prompt-test",
            asset_id="name-prompt-test",
            name="Tư thế",
            kind="sprite",
            prompt="Nhân vật đang vẫy tay.",
            sprite=SpriteBinding(character=PartRef(id="binh", version=original["version"])),
        ),
        "sticker",
    )
    assert "Character Hà My." in prompt and f"Character {original['name']}." not in prompt


@pytest.mark.parametrize("name", ["", "  \u00a0 ", "x" * 151, "Tên\x00mới", "Tên\nMới", "Tên\tmới"])
def test_api_rejects_invalid_names_without_writing(config, name):
    client = TestClient(create_app(config))
    before = client.get("/api/character-identities").json()
    assert (
        client.patch("/api/characters/binh/name", json={"name": name, "expected_revision": 0}).status_code
        == 422
    )
    assert client.get("/api/character-identities").json() == before


def test_conflicts_aliases_and_noop_do_not_overwrite_names(db):
    names = CharacterNames(db)
    original = names.get("binh")
    value = names.rename("binh", RenameCharacter(name="Minh", expected_revision=0))
    assert value.revision == 1 and original.name in value.aliases
    assert names.rename("binh", RenameCharacter(name=" Minh ", expected_revision=1)) == value
    with pytest.raises(Conflict):
        names.rename("binh", RenameCharacter(name="Tên cũ đè lên", expected_revision=0))
    with pytest.raises(Conflict):
        names.rename("an", RenameCharacter(name="mINH", expected_revision=0))
    renamed = names.rename("binh", RenameCharacter(name=original.name, expected_revision=1))
    assert renamed.aliases == ["Minh"] and renamed.revision == 2
    assert names.get("an").revision == 0


def test_concurrent_edit_accepts_one_revision_and_concurrent_names_are_unique(db):
    def rename(args):
        id, name = args
        try:
            return CharacterNames(Database(db.path)).rename(
                id, RenameCharacter(name=name, expected_revision=0)
            )
        except Conflict:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(rename, [("binh", "Minh"), ("binh", "Nam")]))
    assert sum(r is not None for r in results) == 1

    # Reset to two different current revisions, then race for the same free name.
    def same_name(id):
        names = CharacterNames(db)
        try:
            return names.rename(id, RenameCharacter(name="Hà", expected_revision=names.get(id).revision))
        except Conflict:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(same_name, ["binh", "an"]))
    assert sum(r is not None for r in results) == 1


def test_operation_receipt_does_not_reapply_after_restart_or_later_rename(db):
    names = CharacterNames(db)
    request = RenameCharacter(name="Minh", expected_revision=0)
    names.rename("binh", request, operation_id="chat-rename-001")
    assert (
        CharacterNames(Database(db.path)).rename("binh", request, operation_id="chat-rename-001").revision
        == 1
    )
    names.rename("binh", RenameCharacter(name="Lan", expected_revision=1))
    assert names.rename("binh", request, operation_id="chat-rename-001").name == "Lan"
    with pytest.raises(Conflict):
        names.rename("an", request, operation_id="chat-rename-001")


def test_unknown_and_archived_characters_cannot_be_renamed(db):
    names = CharacterNames(db)
    request = RenameCharacter(name="Minh", expected_revision=0)
    with pytest.raises(KeyError):
        names.rename("unknown", request)
    with db.connect() as c:
        c.execute(
            "INSERT INTO archived_library SELECT collection,id,version,'test' FROM documents WHERE collection='characters' AND id='binh'"
        )
    with pytest.raises(KeyError):
        names.rename("binh", request)
    assert "binh" not in {c.id for c in names.list()}
