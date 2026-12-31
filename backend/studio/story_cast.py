"""Prepare story-specific identities before scripting; reuse the artwork queue and human review."""

import asyncio
import json
from pydantic import create_model, model_validator

from .artwork import Artwork
from .assets import digest, validate_character, validate_image
from .db import Conflict
from .models import (
    ArtworkRequest,
    AssetPart,
    CastBlueprint,
    CastVisualQA,
    CharacterDefinition,
    CharacterVoice,
    DialogueTurn,
    PartRef,
    ScriptScene,
    Script,
    Status,
    StoryRole,
    StudioAssetReview,
)
from .r2 import sha256_file
from .voices import Voices, engine_spec, voice_manifest


class StoryCastBlocked(ValueError):
    pass


def locked_script_schema(cast):
    @model_validator(mode="after")
    def exact_cast(self):
        if self.cast != cast:
            raise ValueError(
                "Giữ đúng toàn bộ dàn vai đã duyệt, theo đúng thứ tự tên và ID/version được cung cấp"
            )
        return self

    return create_model("StoryCastScript", __base__=Script, __validators__={"exact_cast": exact_cast})


class StoryCastPreparation:
    def __init__(self, cfg, db, runtime, media, artwork=None):
        self.cfg, self.db, self.runtime, self.media = cfg, db, runtime, media
        self.artwork = artwork or Artwork(cfg, db, runtime)

    def key(self, ep):
        return "story-cast:" + digest(
            {
                "episode": ep.id,
                "idea": ep.idea,
                "style": ep.style_snapshot,
                "roles": [r.name for r in ep.script.cast] if ep.script else [],
                "speech": ep.speech_mode,
                **({"screenplay": ep.screenplay.model_dump()} if ep.screenplay_approved and ep.screenplay else {}),
            }
        )

    def check(self, ep):
        current = self.db.episode(ep.id)
        if current.revision != ep.revision or current.status != Status.RUNNING:
            raise Conflict("Tập phim đã đổi hoặc tạm dừng; giữ bộ hình đã tạo")

    def save(self, key, state):
        self.db.capability(key, state)

    def reusable(self, role, ep):
        if not role.reuse:
            return None
        try:
            char = CharacterDefinition.model_validate(
                self.db.require_active("characters", role.reuse.id, role.reuse.version)
            )
            if not char.approved or char.story_design != role.design or char.story_style != ep.style_snapshot:
                return None
            validate_character(self.db, char)
            part = AssetPart.model_validate(
                self.db.require_active("parts", char.base_sprite.id, char.base_sprite.version)
            )
            validate_image(self.db, part)
            if not part.approved:
                return None
            return char
        except (KeyError, ValueError, AttributeError):
            return None

    async def build(self, ep, context):
        self.check(ep)
        if not self.db.capability("vision"):
            raise StoryCastBlocked("Cần kiểm tra khả năng đọc ảnh Codex trước khi tự tạo và QA dàn nhân vật")
        if hasattr(self.artwork, "capability_status"):
            capability = await self.artwork.capability_status()
            if not capability.get("installed") or not capability.get("image_capability", {}).get("available"):
                raise StoryCastBlocked(
                    "Chưa xác minh được engine ảnh hoặc công cụ tách nền; giữ kế hoạch và thử lại sau khi kiểm tra cấu hình"
                )
        key = self.key(ep)
        state = self.db.capability(key)
        if not state:
            plan = await self.runtime.run(
                "creative",
                {
                    **context,
                    "previous_script": ep.script.model_dump() if ep.script else None,
                    "fixed_role_names": [r.name for r in ep.script.cast] if ep.script else (
                        [r.name for r in ep.screenplay.roles] if ep.screenplay_approved and ep.screenplay else []
                    ),
                    "approved_voices": [v.model_dump() for v in Voices(self.db).cast().values()],
                    "available_presets": voice_manifest()["presets"],
                },
                CastBlueprint,
                ep.id,
                skill_name="story-cast",
            )
            plan = CastBlueprint.model_validate(plan.model_dump())
            expected = {r.name for r in ep.script.cast} if ep.script else (
                {r.name for r in ep.screenplay.roles} if ep.screenplay_approved and ep.screenplay else set()
            )
            if expected and {r.name for r in plan.roles} != expected:
                raise StoryCastBlocked("Thiết kế lại phải giữ đúng tên và đủ vai trong kịch bản đã có")
            state = {"plan": plan.model_dump(mode="json"), "roles": {}, "revision": ep.revision}
            self.check(ep)
            self.save(key, state)
        if state["revision"] != ep.revision:
            for item in state["roles"].values():
                if not item.get("accepted"):
                    item["attempt"] = 0
                    item["cycle"] = item.get("cycle", 0) + 1
                    item["jobs"], item["qa"] = {}, {}
            state["revision"] = ep.revision
            self.save(key, state)
        plan = CastBlueprint.model_validate(state["plan"])
        cast = []
        for role in plan.roles:
            self.check(ep)
            item = state["roles"].setdefault(role.key, {"attempt": 0, "cycle": 0, "jobs": {}})
            char = self.reusable(role, ep)
            if not char:
                char = await self.draw(ep, plan, role, item, key, state)
            cast.append(StoryRole(name=role.name, character=PartRef(id=char.id, version=char.version)))
            if ep.speech_mode in {"dialogue", "mixed"}:
                await self.prepare_voice(ep, role, char, item, key, state)
            self.check(ep)
            ep.cast_blueprint, ep.prepared_cast = plan, list(cast)
            self.db.save_episode(ep, expected_revision=ep.revision)
        self.check(ep)
        ep.cast_blueprint, ep.prepared_cast = plan, cast
        ep.cast_approved = False
        ep.status, ep.checkpoint, ep.error = Status.ASSET_REVIEW, "story_cast_ready", None
        return ep

    async def draw(self, ep, plan, role, item, key, state):
        if item.get("accepted"):
            char = CharacterDefinition.model_validate(
                self.db.require_active("characters", item["character"]["id"], item["character"]["version"])
            )
            validate_character(self.db, char)
            return char
        for attempt in range(item.get("attempt", 0), 3):
            self.check(ep)
            token = digest(
                {
                    "episode": ep.id,
                    "plan": state["plan"],
                    "role": role.key,
                    "cycle": item.get("cycle", 0),
                    "attempt": attempt,
                }
            )[:28]
            reference = None
            for previous in state["roles"].values():
                if previous is not item and previous.get("accepted") and previous.get("character"):
                    c = self.db.get(
                        "characters", previous["character"]["id"], previous["character"]["version"]
                    )
                    reference = PartRef.model_validate(c["base_sprite"])
                    break
            request = ArtworkRequest(
                request_key="story-" + token,
                asset_id="story-" + token + "-base",
                name=role.name,
                kind="sprite",
                reference=reference,
                new_character={"id": "story-" + token, "name": role.name},
                visual_style=ep.visual_style,
                tags=["story-cast", "role-" + role.key],
                prompt=(
                    f"World: {plan.world}\nPalette: {plan.palette}\nRole: {role.name}\n"
                    f"Appearance: {role.design.appearance}\nClothing: {role.design.clothing}\n"
                    f"Period: {role.design.period}; region: {role.design.region}.\n"
                    "Mandatory visible requirements: " + "; ".join(role.design.requirements) + "\n"
                    "All story roles share one line weight, palette and proportions. Follow this role brief exactly. "
                    "One full-body figure, no background or other people. Resting closed mouth. "
                    "Preserve the specified age and personality.\nCorrections from actual image QA: "
                    + item.get("correction", "")
                ),
            )
            job_id = item["jobs"].get(str(attempt))
            if not job_id:
                job = self.artwork.enqueue(request, style_override=ep.style_snapshot)
                job_id = job.id
                item["jobs"][str(attempt)] = job_id
                self.save(key, state)
            while True:
                self.check(ep)
                job = self.artwork.get(job_id)
                if job.state == "failed":
                    raise StoryCastBlocked(
                        f"Chưa tạo xong {role.name}: {job.error}. Hình đã có được giữ lại để thử tiếp."
                    )
                if job.state == "completed" and job.result:
                    break
                await asyncio.sleep(1)
            part = AssetPart.model_validate(
                self.db.require_active("parts", job.result.id, job.result.version)
            )
            validate_image(self.db, part)
            proof = item.setdefault("qa", {}).get(str(attempt))
            if not proof:
                report = await self.runtime.run(
                    "quality",
                    {
                        "world": plan.world,
                        "user_brief": ep.idea,
                        "palette": plan.palette,
                        "role": role.model_dump(mode="json"),
                        "style": ep.style_snapshot,
                        "part": part.model_dump(mode="json"),
                    },
                    CastVisualQA,
                    ep.id,
                    images=[self.cfg.data_dir / part.image.path],
                    skill_name="story-cast-qa",
                )
                self.check(ep)
                proof = CastVisualQA.model_validate(report.model_dump()).model_dump(mode="json")
                item["qa"][str(attempt)] = proof
                self.save(key, state)
            missing = set(role.design.requirements) - set(proof["checked_requirements"])
            if proof["passed"] and not proof["issues"] and not missing:
                char = CharacterDefinition.model_validate(
                    self.db.get("characters", part.sprite.character.id, part.sprite.character.version)
                )
                if char.approved:
                    raise Conflict("Hình mới đã thay trạng thái; xem lại trước khi gắn thiết kế")
                char.story_design, char.story_style = role.design, ep.style_snapshot
                part.sprite = part.sprite.model_copy(
                    update={
                        k: proof.get(k, getattr(part.sprite, k))
                        for k in ("view", "facing", "mouth", "mirror_safe")
                    }
                )
                self.db.put("parts", part, part.version)
                self.db.put("characters", char, char.version)
                item["character"] = {"id": char.id, "version": char.version}
                item["accepted"] = True
                self.save(key, state)
                self.db.event("story_cast.ready", {"role": role.name, "character": char.id}, ep.id)
                return char
            item["attempt"] = attempt + 1
            item["correction"] = "; ".join(
                dict.fromkeys([*proof["issues"], *("Chưa kiểm tra: " + v for v in missing)])
            )[:1600]
            self.save(key, state)
            self.db.event(
                "story_cast.repair",
                {"role": role.name, "attempt": attempt + 1, "issues": item["correction"]},
                ep.id,
            )
        raise StoryCastBlocked(
            f"{role.name} chưa đạt sau hai lượt sửa: {item.get('correction', '')}. Các vai đạt đã được giữ; Thử lại chỉ xử lý vai này."
        )

    async def prepare_voice(self, ep, role, char, item, key, state):
        existing = Voices(self.db).cast().get(char.id)
        if existing:
            ep.voice_cast[char.id] = existing
            return
        if role.voice_source:
            source = Voices(self.db).get(role.voice_source.id, role.voice_source.version)
            if not source.approved:
                raise StoryCastBlocked("Giọng nguồn chưa được nghe duyệt")
        elif role.voice_preset in {p["id"] for p in voice_manifest()["presets"]}:
            source = CharacterVoice(id=char.id, version=1, preset=role.voice_preset, engine=engine_spec())
        else:
            raise StoryCastBlocked(f"Cần một giọng nguồn hoặc preset hợp lệ để nghe thử cho {role.name}")
        source = source.model_copy(update={"id": char.id, "version": 1, "approved": False})
        try:
            profile = Voices(self.db).get(char.id, 1)
            if profile.model_dump(exclude={"approved"}) != source.model_dump(exclude={"approved"}):
                raise Conflict("Giọng vai đã đổi; giữ phiên bản đang có")
        except KeyError:
            self.db.put("character_voices", source, 1)
            profile = source
        ep.voice_cast[char.id] = profile
        if not item.get("voice_sample"):
            scene = ScriptScene(
                id="sample",
                dialogue=[
                    DialogueTurn(
                        speaker_id=char.id,
                        text=f"Tôi là {role.name}. Câu chuyện của chúng ta bắt đầu từ một ngày bình yên.",
                    )
                ],
                visual="Mẫu nghe duyệt giọng",
            )
            segments = (await self.media.dialogue([scene], {char.id: profile}))["sample"]
            self.check(ep)
            Voices(self.db).record_sample(profile, segments[0])
            item["voice_sample"] = segments[0].model_dump(mode="json")
            self.save(key, state)
        from .models import AudioSegment

        ep.story_voice_samples[char.id] = AudioSegment.model_validate(item["voice_sample"])

    def review(self, ep):
        if ep.checkpoint != "story_cast_ready" or not ep.cast_blueprint or not ep.prepared_cast:
            raise ValueError("Dàn vai chưa sẵn sàng để duyệt")
        parts, characters = [], []
        samples = []
        for role in ep.prepared_cast:
            char = CharacterDefinition.model_validate(
                self.db.require_active("characters", role.character.id, role.character.version)
            )
            validate_character(self.db, char)
            part = AssetPart.model_validate(
                self.db.require_active("parts", char.base_sprite.id, char.base_sprite.version)
            )
            validate_image(self.db, part)
            characters.append(char)
            parts.append(part)
            profile = ep.voice_cast.get(char.id)
            if ep.speech_mode in {"dialogue", "mixed"} and (not profile or not profile.approved):
                sample = ep.story_voice_samples.get(char.id)
                proof = (
                    self.db.capability(f"character_voice_sample:{char.id}:{profile.version}")
                    if profile
                    else None
                )
                path = (self.cfg.data_dir / sample.path).resolve() if sample else None
                if (
                    not proof
                    or proof.get("profile_digest") != digest(profile.model_dump(exclude={"approved"}))
                    or not path
                    or not path.is_relative_to((self.cfg.data_dir / "artifacts").resolve())
                    or not path.is_file()
                ):
                    raise ValueError(f"Mẫu giọng {role.name} đã thay đổi; tạo lại trước khi duyệt")
                samples.append((char.id, profile.version, sha256_file(path)))
        snapshot = digest(
            {
                "episode": ep.id,
                "revision": ep.revision,
                "blueprint": ep.cast_blueprint.model_dump(),
                "parts": [(p.id, p.version, p.image.sha256) for p in parts],
                "voices": samples,
            }
        )
        return StudioAssetReview(
            episode_id=ep.id,
            revision=ep.revision,
            snapshot=snapshot,
            parts=parts,
            characters=characters,
            cast_blueprint=ep.cast_blueprint,
            voice_samples=list(ep.story_voice_samples.values()),
        )

    def approve(self, ep, approval):
        review = self.review(ep)
        if (
            ep.status != Status.ASSET_REVIEW
            or ep.revision != approval.revision
            or review.snapshot != approval.snapshot
        ):
            raise Conflict("Dàn vai đã đổi; xem lại hình và giọng trước khi chọn")
        old_cast = {r.character.id: r.name for r in ep.script.cast} if ep.script else {}
        new_cast = {r.name: r.character.id for r in ep.prepared_cast}
        if ep.script:
            for scene in ep.script.scenes:
                for turn in (scene.speech or scene.dialogue):
                    if turn.speaker_id is None:
                        continue
                    turn.speaker_id = new_cast[old_cast[turn.speaker_id]]
            ep.script.cast = ep.prepared_cast
        ep.voice_cast = {
            r.character.id: ep.voice_cast[r.character.id]
            for r in ep.prepared_cast
            if r.character.id in ep.voice_cast
        }
        ep.cast_approved = True
        ep.status, ep.checkpoint, ep.error = Status.RUNNING, "draft", None
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            current = c.execute(
                "SELECT body FROM documents WHERE collection='episodes' AND id=? AND version=1", (ep.id,)
            ).fetchone()
            value = json.loads(current[0])
            if (
                value["revision"] != ep.revision
                or value["status"] != "asset_review"
                or value["checkpoint"] != "story_cast_ready"
            ):
                raise Conflict("Tập phim vừa được thay đổi")
            if self.review(self.db.episode(ep.id)).snapshot != approval.snapshot:
                raise Conflict("Hình hoặc giọng vừa thay đổi")
            for collection, values in (("parts", review.parts), ("characters", review.characters)):
                for item in values:
                    item.approved = True
                    c.execute(
                        "UPDATE documents SET body=? WHERE collection=? AND id=? AND version=?",
                        (item.model_dump_json(), collection, item.id, item.version),
                    )
            for profile in ep.voice_cast.values():
                profile.approved = True
                c.execute(
                    "UPDATE documents SET body=? WHERE collection='character_voices' AND id=? AND version=?",
                    (profile.model_dump_json(), profile.id, profile.version),
                )
            c.execute(
                "UPDATE documents SET body=? WHERE collection='episodes' AND id=? AND version=1",
                (ep.model_dump_json(), ep.id),
            )
        self.db.event("story_cast.approved", {"revision": ep.revision}, ep.id)
        return ep
