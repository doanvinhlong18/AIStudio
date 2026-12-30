import time
import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from PIL import Image, ImageDraw

from studio.api import create_app
from studio.artwork import Artwork
from studio.assets import seed
from studio.db import Conflict, Database
from studio.character_names import CharacterNames
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    EpisodeSpec,
    PartRef,
    RenameCharacter,
    SceneEdit,
    Script,
    ScriptScene,
    Status,
    StudioDecision,
    StudioDesign,
    StudioMessage,
    StudioReviewApproval,
    StudioArtworkApproval,
)
from studio.pipeline import Pipeline
from studio.studio import Studio


class Runtime:
    def __init__(self, decision):
        self.decision, self.calls = decision, 0

    def redact(self, text):
        return text.replace("test-secret-value", "[redacted]")

    async def run(self, role, context, schema, **kwargs):
        assert role == "creative" and kwargs["skill_name"] == "studio-assistant"
        assert "router_key" not in context
        self.calls += 1
        return self.decision


def setup(config, db, decision):
    runtime = Runtime(decision)
    pipeline = Pipeline(config, db, runtime, None)
    artwork = Artwork(config, db, runtime)
    return Studio(config, db, pipeline, artwork), runtime


def ready(db):
    series = db.get("series", "main")
    series.update(voice_approved=True, artwork_approved=True)
    db.put("series", series)


def episode(db, id="draft", art=False):
    value = EpisodeSpec(
        id=id,
        idea="Bình mở chiếc hộp bí mật",
        created_at=time.time(),
        script=Script(
            title="Chiếc hộp",
            description="",
            hashtags=[],
            scenes=[ScriptScene(id="s1", narration="Bình nhìn chiếc hộp.", visual="Trong phòng")],
        ),
        status=Status.ASSET_REVIEW if art else Status.SCRIPT_REVIEW,
        checkpoint="art_ready" if art else "script_ready",
        script_approved=art,
        duration=65,
        art=ArtPlan(
            scenes=[
                ArtScene(
                    id="s1", background=PartRef(id="bg-room"), actors=[Actor(character=PartRef(id="an"))]
                )
            ]
        )
        if art
        else None,
    )
    db.save_episode(value)
    return value


def test_enqueue_is_durable_idempotent_and_does_not_execute_in_api(config):
    app = create_app(config)
    client = TestClient(app)
    value = {"request_key": "studio-api-test-001", "text": "Làm một tập phim về Bình"}
    first = client.post("/api/studio/requests", json=value)
    assert first.status_code == 200 and first.json()["state"] == "queued"
    assert client.post("/api/studio/requests", json=value).json()["id"] == first.json()["id"]
    assert len(client.get("/api/studio/requests").json()) == 1
    assert not client.get("/api/episodes").json()
    assert "decision" not in first.json() and "owner" not in first.json()
    assert client.post("/api/studio/requests", json={**value, "text": "Nội dung khác"}).status_code == 409
    draft = episode(app.state.db)
    assert (
        client.post(
            f"/api/episodes/{draft.id}/actions", json={"action": "approve_script", "expected_revision": 2}
        ).status_code
        == 409
    )
    assert not app.state.db.episode(draft.id).script_approved


@pytest.mark.asyncio
async def test_create_episode_survives_crash_without_duplicate_calls_or_jobs(config, db, monkeypatch):
    ready(db)
    decision = StudioDecision(action="create_episode", message="Bản nháp", idea="Bình và chiếc hộp bí mật")
    studio, runtime = setup(config, db, decision)
    request = studio.enqueue(StudioMessage(request_key="durable-studio-001", text="Làm một tập về chiếc hộp"))
    row = studio.claim("one", 60)
    apply = studio.apply

    def crash_after_apply(*args):
        apply(*args)
        raise RuntimeError("Synthetic crash before reply commit")

    monkeypatch.setattr(studio, "apply", crash_after_apply)
    with pytest.raises(RuntimeError, match="Synthetic crash"):
        await studio.execute(row, "one")
    assert len(db.list("episodes")) == len(db.jobs()) == 1
    studio.release(request.id, "one")
    resumed = Studio(config, db, studio.pipeline, studio.artwork)
    result = await resumed.execute(resumed.claim("two", 60), "two")
    assert result.state == "completed" and result.episode_id
    assert runtime.calls == 1 and len(db.list("episodes")) == len(db.jobs()) == 1
    assert db.episode(result.episode_id).status == Status.RUNNING
    assert not db.episode(result.episode_id).script_approved
    with pytest.raises(Conflict):
        studio.pipeline.create("A different idea", episode_id=result.episode_id)


@pytest.mark.asyncio
async def test_scene_edit_receipt_is_atomic_across_worker_restart(config, db, monkeypatch):
    ready(db)
    value = episode(db)
    studio, runtime = setup(
        config,
        db,
        StudioDecision(
            action="edit_scene",
            message="Sửa câu",
            scene_id="s1",
            edit=SceneEdit(narration="Bình mở hộp rồi ngạc nhiên."),
        ),
    )
    request = studio.enqueue(
        StudioMessage(
            request_key="scene-chat-edit-001",
            text="Sửa cảnh đầu cho bất ngờ hơn",
            episode_id=value.id,
            expected_revision=1,
        )
    )
    row = studio.claim("one", 60)
    apply = studio.apply

    def crash(*args):
        apply(*args)
        raise RuntimeError("Synthetic crash")

    monkeypatch.setattr(studio, "apply", crash)
    with pytest.raises(RuntimeError):
        await studio.execute(row, "one")
    assert db.episode(value.id).revision == 2
    assert db.capability(f"scene-edit:{request.id}")["revision"] == 2
    studio.release(request.id, "one")
    resumed = Studio(config, db, studio.pipeline, studio.artwork)
    await resumed.execute(resumed.claim("two", 60), "two")
    actual = db.episode(value.id)
    assert actual.revision == 2 and actual.script.scenes[0].narration == "Bình mở hộp rồi ngạc nhiên."
    assert not actual.script_approved and not actual.video_approved and runtime.calls == 1


@pytest.mark.asyncio
async def test_stale_scene_request_and_stale_approval_do_not_mutate_new_draft(config, db):
    value = episode(db)
    studio, _ = setup(
        config,
        db,
        StudioDecision(
            action="edit_scene", message="Sửa", scene_id="s1", edit=SceneEdit(narration="Câu mới")
        ),
    )
    studio.enqueue(
        StudioMessage(
            request_key="stale-scene-chat-001",
            text="Sửa lời cảnh một",
            episode_id=value.id,
            expected_revision=1,
        )
    )
    value.revision = 2
    db.save_episode(value)
    with pytest.raises(Conflict):
        await studio.execute(studio.claim("test", 60), "test")
    with pytest.raises(Conflict):
        studio.pipeline.action(value.id, "approve_script", expected_revision=1)
    assert db.episode(value.id).script.scenes[0].narration == "Bình nhìn chiếc hộp."
    assert not db.episode(value.id).script_approved


@pytest.mark.asyncio
async def test_claim_is_atomic_and_an_expired_owner_cannot_publish(config, db):
    studio, runtime = setup(config, db, StudioDecision(action="reply", message="Có sáu mẫu nhân vật."))
    request = studio.enqueue(StudioMessage(request_key="claim-studio-001", text="Có những nhân vật nào?"))
    with ThreadPoolExecutor(2) as pool:
        claimed = list(pool.map(lambda owner: studio.claim(owner, 60), ["one", "two"]))
    assert sum(row is not None for row in claimed) == 1
    old = next(row for row in claimed if row)
    with db.connect() as c:
        c.execute("UPDATE studio_requests SET lease_until=? WHERE id=?", (time.time() - 1, request.id))
    recovered = studio.claim("new", 60)
    with pytest.raises(Conflict):
        await studio.execute(old, old["owner"])
    assert runtime.calls == 0
    result = await studio.execute(recovered, "new")
    assert result.state == "completed" and runtime.calls == 1


def test_batch_asset_review_approves_only_the_displayed_snapshot(config, db):
    value = episode(db, art=True)
    studio, _ = setup(config, db, StudioDecision(action="reply", message="Bản hình"))
    review = studio.review_assets(value.id)
    with pytest.raises(Conflict):
        studio.approve_assets(value.id, StudioReviewApproval(revision=1, snapshot="0" * 64))
    assert not any(p["approved"] for p in db.list("parts"))
    result = studio.approve_assets(value.id, StudioReviewApproval(revision=1, snapshot=review.snapshot))
    assert result.status == Status.RUNNING and result.assets_approved
    assert all(db.get("parts", p.id, p.version)["approved"] for p in review.parts)
    assert not db.get("parts", "hair-4")["approved"] and not db.get("characters", "binh")["approved"]
    assert len(db.jobs()) == 1


@pytest.mark.asyncio
async def test_character_request_uses_library_style_and_waits_for_user_review(config, monkeypatch):
    db = Database(config.data_dir / "studio.sqlite3")
    seed(db)
    for collection in ("parts", "characters"):
        for value in db.active_library(collection):
            value["approved"] = True
            db.put(collection, value, value["version"])
    config.router_key = "synthetic-test-key"
    studio, _ = setup(
        config,
        db,
        StudioDecision(
            action="create_characters",
            message="Tạo mẫu",
            designs=[
                StudioDesign(
                    name="Mẫu nữ mới", brief="Một nhân vật nữ mới cùng phong cách sticker đang dùng."
                )
            ],
        ),
    )
    monkeypatch.setattr(studio.artwork, "status", lambda: {"installed": True})
    studio.enqueue(StudioMessage(request_key="new-character-chat-001", text="Tạo thêm một nhân vật nữ"))
    result = await studio.execute(studio.claim("test", 60), "test")
    assert len(result.artwork_job_ids) == 1
    job = studio.artwork.get(result.artwork_job_ids[0])
    assert job.state == "queued" and job.request.new_character
    assert job.request.reference and job.request.kind == "sprite"
    assert len(db.active_library("characters")) == 6  # No fabricated image/character on enqueue.
    assert not any(e["data"].get("approved") for e in db.events() if e["kind"] == "studio.artwork_approved")
    raw = io.BytesIO()
    Image.new("RGB", (100, 180), "#ff00ff").save(raw, format="PNG")

    async def generate(*args):
        return raw.getvalue()

    async def cutout(args, **kwargs):
        image = Image.new("RGBA", (100, 180))
        ImageDraw.Draw(image).rectangle((30, 20, 70, 160), fill="#8c7755")
        image.save(args[args.index("--out") + 1])

    monkeypatch.setattr(studio.artwork, "generate", generate)
    monkeypatch.setattr("studio.artwork.run_process", cutout)
    part = await studio.artwork.execute(studio.artwork.claim("art-test"), "art-test")
    char = db.get("characters", job.request.new_character.id)
    assert not part.approved and not char["approved"]
    with pytest.raises(Conflict):
        studio.approve_artwork(
            StudioArtworkApproval(job_ids=[job.id], assets=[PartRef(id=part.id, version=part.version + 1)])
        )
    studio.approve_artwork(
        StudioArtworkApproval(job_ids=[job.id], assets=[PartRef(id=part.id, version=part.version)])
    )
    assert db.get("parts", part.id, part.version)["approved"]
    assert db.get("characters", char["id"])["approved"]


@pytest.mark.asyncio
async def test_model_reply_is_redacted_before_publication(config, db):
    studio, _ = setup(config, db, StudioDecision(action="reply", message="test-secret-value"))
    studio.enqueue(StudioMessage(request_key="redacted-studio-001", text="Tình trạng hiện tại?"))
    result = await studio.execute(studio.claim("test", 60), "test")
    assert result.message == "[redacted]"


def test_assistant_cannot_issue_approval_or_shell_operations():
    for action in ("approve_video", "approve_script", "approve_assets", "shell", "delete_episode"):
        with pytest.raises(ValidationError):
            StudioDecision(action=action, message="Không được thực thi")
    with pytest.raises(ValidationError):
        StudioDecision(action="edit_scene", message="Sửa", scene_id="s1", edit=SceneEdit())


@pytest.mark.asyncio
async def test_null_fields_from_model_do_not_detach_existing_scene_art(config, db, monkeypatch):
    ready(db)
    value = episode(db)
    decision = StudioDecision(
        action="edit_scene",
        message="Sửa",
        scene_id="s1",
        edit=SceneEdit(narration="Lời mới.", sprite=None, environment=None, layers=None),
    )
    studio, _ = setup(config, db, decision)
    original = studio.pipeline.edit_scene

    def edit(id, scene_id, changes, **kwargs):
        assert "sprite" not in changes.model_fields_set and "environment" not in changes.model_fields_set
        assert "layers" not in changes.model_fields_set
        return original(id, scene_id, changes, **kwargs)

    monkeypatch.setattr(studio.pipeline, "edit_scene", edit)
    studio.enqueue(
        StudioMessage(request_key="studio-null-edit-001", text="Sửa lời cảnh một", episode_id=value.id)
    )
    await studio.execute(studio.claim("test", 60), "test")
    assert db.episode(value.id).script.scenes[0].narration == "Lời mới."


@pytest.mark.asyncio
async def test_chat_rename_survives_crash_without_creating_art_or_episode(config, db, monkeypatch):
    studio, runtime = setup(
        config,
        db,
        StudioDecision(
            action="rename_character",
            message="Đổi tên",
            character=PartRef(id="binh"),
            new_name="Minh",
            name_revision=999,
        ),
    )
    request = studio.enqueue(
        StudioMessage(
            request_key="rename-chat-001", text="Đổi tên nhân vật này thành Minh", character_id="binh"
        )
    )
    row = studio.claim("one", 60)
    assert studio.context(row)["selected_character_id"] == "binh"
    apply = studio.apply

    def crash(*args):
        apply(*args)
        raise RuntimeError("Synthetic crash")

    monkeypatch.setattr(studio, "apply", crash)
    with pytest.raises(RuntimeError):
        await studio.execute(row, "one")
    assert CharacterNames(db).get("binh").revision == 1
    assert db.capability(f"character-rename:{request.id}")["name"] == "Minh"
    studio.release(request.id, "one")
    resumed = Studio(config, db, studio.pipeline, studio.artwork)
    result = await resumed.execute(resumed.claim("two", 60), "two")
    assert result.state == "completed" and "Minh" in result.message
    assert runtime.calls == 1 and CharacterNames(db).get("binh").revision == 1
    assert not db.list("episodes") and not db.jobs() and not studio.artwork.list()


@pytest.mark.asyncio
async def test_manual_rename_during_ai_interpretation_is_not_overwritten(config, db, monkeypatch):
    studio, runtime = setup(
        config,
        db,
        StudioDecision(
            action="rename_character", message="Đổi tên", character=PartRef(id="binh"), new_name="Minh"
        ),
    )
    original = runtime.run

    async def delayed(*args, **kwargs):
        assert next(c for c in args[1]["library"]["characters"] if c["id"] == "binh")["name_revision"] == 0
        CharacterNames(db).rename("binh", RenameCharacter(name="Nam", expected_revision=0))
        return await original(*args, **kwargs)

    monkeypatch.setattr(runtime, "run", delayed)
    studio.enqueue(StudioMessage(request_key="concurrent-rename-001", text="Đổi tên Bình thành Minh"))
    with pytest.raises(Conflict):
        await studio.execute(studio.claim("one", 60), "one")
    assert CharacterNames(db).get("binh").name == "Nam"
    assert not db.jobs() and not studio.artwork.list()


@pytest.mark.asyncio
async def test_chat_rejects_invented_name_targets(config, db):
    studio, _ = setup(
        config,
        db,
        StudioDecision(
            action="rename_character", message="Đổi tên", character=PartRef(id="missing"), new_name="Minh"
        ),
    )
    studio.enqueue(StudioMessage(request_key="unknown-rename-001", text="Đổi tên thành Minh"))
    with pytest.raises(ValueError, match="không còn"):
        await studio.execute(studio.claim("one", 60), "one")
    assert not db.list("character_names") and not studio.artwork.list()
