from enum import StrEnum
import unicodedata
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from .visual_styles import VisualStyle, VideoFormat, AnimationMode


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


class Status(StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    SCRIPT_REVIEW = "script_review"
    ASSET_REVIEW = "asset_review"
    SCENE_REVIEW = "scene_review"
    VIDEO_REVIEW = "video_review"
    APPROVED = "approved"
    PAUSED = "paused"
    ATTENTION = "attention"


STICKER_STYLE = (
    "Hoạt hình minh họa 2D dạng sticker, viền kem rõ, nét vẽ tay tinh gọn, "
    "gương mặt biểu cảm, tỷ lệ chibi khoảng 3 đầu, màu hồng đất/nâu gỗ/xanh sage, "
    "đổ sắc độ ấm nhẹ. Nhân vật PNG trong suốt từ ảnh mẫu đã duyệt; "
    "bối cảnh vẽ có chiều sâu, phối cảnh nhất quán và ánh sáng một hướng."
)


class Series(Model):
    id: str = "main"
    name: str = "Chuyện nhỏ mỗi ngày"
    audience: str = "Người xem phổ thông"
    style: str = STICKER_STYLE
    visual_style: VisualStyle = "series"
    video_format: VideoFormat = "portrait"
    animation_mode: AnimationMode = "still"
    target_seconds: int = Field(default=75, ge=60, le=1800)
    show_captions: bool = True
    review_scenes: bool = True
    cast_mode: Literal["library", "story"] = "library"
    rules: str = "Câu chuyện gần gũi, kết thúc tích cực, lời kể tiếng Việt rõ ràng."
    voice: Literal["vi_VN-vais1000-medium"] = "vi_VN-vais1000-medium"
    speech_mode: Literal["narration", "dialogue", "mixed"] = "narration"
    voice_approved: bool = False
    artwork_approved: bool = False


class PartRef(Model):
    id: str
    version: int = Field(default=1, ge=1)


class StoryDesign(Model):
    period: str = Field(min_length=1, max_length=160)
    region: str = Field(min_length=1, max_length=160)
    appearance: str = Field(min_length=10, max_length=1000)
    clothing: str = Field(min_length=10, max_length=1000)
    requirements: list[str] = Field(min_length=1, max_length=12)


class CastRoleBrief(Model):
    key: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    name: str = Field(min_length=1, max_length=120)
    design: StoryDesign
    reuse: PartRef | None = None
    voice_source: PartRef | None = None
    voice_preset: str | None = None

    @model_validator(mode="after")
    def one_voice_source(self):
        if self.voice_source and self.voice_preset:
            raise ValueError("Chỉ chọn giọng nguồn hoặc preset đề xuất")
        return self


class CastBlueprint(Model):
    title: str = Field(min_length=1, max_length=150)
    world: str = Field(min_length=10, max_length=1600)
    palette: str = Field(min_length=3, max_length=300)
    roles: list[CastRoleBrief] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def unique_roles(self):
        if len({r.key for r in self.roles}) != len(self.roles) or len(
            {r.name.casefold() for r in self.roles}
        ) != len(self.roles):
            raise ValueError("Mỗi vai cần key và tên riêng")
        if len({(r.design.period, r.design.region) for r in self.roles}) != 1:
            raise ValueError("Dàn nhân vật phải cùng thời kỳ và vùng bối cảnh")
        reused = [r.reuse.id for r in self.roles if r.reuse]
        if len(set(reused)) != len(reused):
            raise ValueError("Một nhân vật không đóng hai vai trong cùng truyện")
        return self


class CastVisualQA(Model):
    passed: bool
    issues: list[str] = Field(default_factory=list, max_length=12)
    checked_requirements: list[str]
    notes: list[str] = Field(default_factory=list, max_length=8)
    view: Literal["unspecified", "front", "three_quarter", "profile", "back"] = "unspecified"
    facing: Literal["unspecified", "front", "left", "right", "back"] = "unspecified"
    mouth: Literal["unspecified", "closed", "open"] = "unspecified"
    mirror_safe: bool = True


class PoseVisualQA(Model):
    passed: bool
    issues: list[str] = Field(default_factory=list, max_length=8)
    view: Literal["unspecified", "front", "three_quarter", "profile", "back"]
    facing: Literal["unspecified", "front", "left", "right", "back"]


class MouthRect(Model):
    x: float = Field(ge=0, lt=1)
    y: float = Field(ge=0, lt=1)
    width: float = Field(gt=0, le=0.22)
    height: float = Field(gt=0, le=0.20)

    @model_validator(mode="after")
    def within_canvas(self):
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("Vùng miệng phải nằm trong khung nhân vật")
        return self


class MouthPatchPlan(Model):
    usable: bool
    target: MouthRect
    source: MouthRect
    issues: list[str] = Field(default_factory=list, max_length=6)


class EnvironmentLayer(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    role: Literal[
        "sky",
        "far-background",
        "main-environment",
        "interactive-props",
        "character",
        "foreground",
        "lighting-effects",
    ]
    asset: PartRef | None = None
    z_index: int = Field(ge=0, le=89)
    size: tuple[int, int]
    position: tuple[float, float] = (0, 0)
    anchor: tuple[float, float] = (0, 0)
    scale: float = Field(default=1, gt=0, le=8)
    parallax_factor: float = Field(default=1, ge=0, le=2)
    occlusion: bool = False
    interactive: bool = False
    opacity: float = Field(default=1, ge=0, le=1)
    blend_mode: Literal["normal", "multiply", "screen"] = "normal"

    @model_validator(mode="after")
    def layer_contract(self):
        if any(v <= 0 or v > 16384 for v in self.size) or any(not 0 <= v <= 1 for v in self.anchor):
            raise ValueError("Invalid layer dimensions or normalized anchor")
        if self.role == "character":
            if self.asset or self.z_index != 50 or self.occlusion:
                raise ValueError("The character layer reserves z=50 and uses episode actors")
        elif not self.asset or self.z_index == 50:
            raise ValueError("An image layer needs a versioned asset; z=50 is reserved")
        if self.occlusion != (self.z_index > 50):
            raise ValueError("Layers above the character plane must explicitly declare occlusion")
        return self


Motion = Literal["idle", "nod", "wave", "point", "walk", "sit"]
Expression = Literal["neutral", "happy", "sad", "angry", "surprised", "thinking"]


class RasterImage(Model):
    path: str = Field(pattern=r"^library/images/[a-f0-9]{64}\.png$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    width: int = Field(ge=1, le=8192)
    height: int = Field(ge=1, le=8192)


class SpriteBinding(Model):
    character: PartRef
    expression: Expression = "neutral"
    motion: Motion = "idle"
    mouth: Literal["unspecified", "closed", "open"] = "unspecified"
    view: Literal["unspecified", "front", "three_quarter", "profile", "back"] = "unspecified"
    facing: Literal["unspecified", "front", "left", "right", "back"] = "unspecified"
    mirror_safe: bool = True


class AssetPart(Model):
    id: str
    version: int = Field(default=1, ge=1)
    name: str
    kind: Literal["body", "hair", "outfit", "expression", "background", "prop", "sprite"]
    tags: list[str] = Field(default_factory=list)
    rig: str = "front-v1"
    viewbox: str = "0 0 1000 1000"
    anchor: tuple[float, float] = (500, 500)
    approved: bool = False
    svg: str = ""
    image: RasterImage | None = None
    sprite: SpriteBinding | None = None
    mouth_patch: MouthRect | None = None
    source: str = "Original SVG created for AI Animation Studio"

    @model_validator(mode="after")
    def artwork_format(self):
        if self.image and any(not 0 <= coordinate <= 1000 for coordinate in self.anchor):
            raise ValueError("Điểm gắn ảnh phải nằm trong khung chuẩn 0–1000")
        if bool(self.svg) == bool(self.image):
            raise ValueError("Tài nguyên phải chứa một SVG hoặc một ảnh PNG")
        if self.image and self.kind not in {"background", "prop", "sprite"}:
            raise ValueError("Ảnh PNG chỉ dùng cho bối cảnh, đạo cụ hoặc sprite")
        if self.kind == "sprite" and (not self.image or not self.sprite):
            raise ValueError("Sprite cần ảnh PNG và thông tin nhân vật/biểu cảm/tư thế")
        if self.kind != "sprite" and self.sprite:
            raise ValueError("Chỉ sprite được gắn thông tin tư thế")
        return self


class CharacterDefinition(Model):
    id: str
    version: int = Field(default=1, ge=1)
    name: str
    render_mode: Literal["svg", "sprite"] = "svg"
    base_sprite: PartRef | None = None
    body: PartRef | None = None
    hair: PartRef | None = None
    outfit: PartRef | None = None
    skin: str = "#f4c7ab"
    scale: float = Field(default=1, ge=0.5, le=1.5)
    approved: bool = False
    story_design: StoryDesign | None = None
    story_style: str = ""

    @model_validator(mode="after")
    def character_art(self):
        if self.render_mode == "sprite":
            if not self.base_sprite or any((self.body, self.hair, self.outfit)):
                raise ValueError("Nhân vật sticker cần ảnh chuẩn, không dùng chi tiết SVG")
        elif not all((self.body, self.hair, self.outfit)) or self.base_sprite:
            raise ValueError("Nhân vật SVG cần body, hair, outfit")
        return self


class DialogueTurn(Model):
    speaker_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    text: str = Field(min_length=1, max_length=300)


class CharacterIdentity(Model):
    id: str
    name: str
    revision: int = Field(default=0, ge=0)
    aliases: list[str] = Field(default_factory=list)


class RenameCharacter(Model):
    name: str = Field(min_length=1, max_length=150)
    expected_revision: int = Field(ge=0)

    @field_validator("name", mode="before")
    @classmethod
    def readable_name(cls, value):
        if not isinstance(value, str):
            return value
        if any(unicodedata.category(c) in {"Cc", "Cs"} for c in value):
            raise ValueError("Tên không được chứa ký tự điều khiển")
        return unicodedata.normalize("NFC", " ".join(value.split()))


class StoryRole(Model):
    name: str = Field(min_length=1, max_length=150)
    character: PartRef

    @field_validator("name", mode="before")
    @classmethod
    def readable_name(cls, value):
        return RenameCharacter.readable_name(value)


class SpeechTurn(Model):
    speaker_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,80}$", description="Null means the offscreen third-person narrator, otherwise the exact character ID.")
    text: str = Field(min_length=1, max_length=900)


class ScriptScene(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    location_id: str | None = Field(
        default=None,
        pattern=r"^[a-zA-Z0-9_-]{1,80}$",
        description="Stable setting ID for one place/time/lighting. Reuse across dialogue cuts and returns; change only for an explicit new setting. Null is for legacy scripts.",
    )
    narration: str = Field(default="", max_length=900)
    dialogue: list[DialogueTurn] = Field(default_factory=list, max_length=20)
    speech: list[SpeechTurn] = Field(default_factory=list, max_length=40)
    visual: str = Field(min_length=1, max_length=600)

    @model_validator(mode="after")
    def speech_source(self):
        if sum((bool(self.narration.strip()), bool(self.dialogue), bool(self.speech))) != 1:
            raise ValueError("Mỗi cảnh cần một nguồn lời: lời kể, hội thoại hoặc chuỗi lời xen kẽ")
        turns = self.speech or self.dialogue
        if len({turn.speaker_id for turn in turns if turn.speaker_id is not None}) > 2:
            raise ValueError("Mỗi cảnh hỗ trợ tối đa hai người nói")
        if any(not turn.text.strip() for turn in turns):
            raise ValueError("Lời thoại không được để trống")
        return self


class Script(Model):
    title: str = Field(min_length=1, max_length=150)
    description: str = Field(max_length=1000)
    hashtags: list[str]
    scenes: list[ScriptScene] = Field(min_length=1, max_length=180)
    cast: list[StoryRole] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def unique_scenes(self):
        if len({s.id for s in self.scenes}) != len(self.scenes):
            raise ValueError("Scene IDs must be unique")
        if len({r.name.casefold() for r in self.cast}) != len(self.cast):
            raise ValueError("Tên vai trong truyện không được trùng nhau")
        if len({r.character.id for r in self.cast}) != len(self.cast):
            raise ValueError("Mỗi mẫu nhân vật chỉ đóng một vai trong cùng tập")
        if self.cast and any(
            t.speaker_id is not None and t.speaker_id not in {r.character.id for r in self.cast}
            for s in self.scenes for t in (s.speech or s.dialogue)
        ):
            raise ValueError("Người nói phải thuộc dàn vai của truyện")
        return self


Camera = Literal["static", "push", "pan", "pull"]


class Visibility(Model):
    visible_from: float = Field(default=0, ge=0, lt=1)
    visible_until: float = Field(default=1, gt=0, le=1)
    fade_in: float = Field(default=0, ge=0, le=1)
    fade_out: float = Field(default=0, ge=0, le=1)

    @model_validator(mode="after")
    def valid_window(self):
        if (
            self.visible_from >= self.visible_until
            or self.fade_in + self.fade_out > self.visible_until - self.visible_from
        ):
            raise ValueError("Khoảng xuất hiện và thời gian mờ phải nằm trong cảnh")
        return self


class ActorPosition(Model):
    at: float = Field(ge=0, le=1)
    x: float = Field(ge=0.08, le=0.92)


class ActorGaze(Model):
    at: float = Field(ge=0, le=1)
    facing: Literal["auto", "left", "right"] = "auto"
    look_at: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,80}$")


class Actor(Visibility):
    character: PartRef
    sprite: PartRef | None = None
    rest_sprite: PartRef | None = None
    talking_sprite: PartRef | None = None
    narrates: bool = False
    expression: Expression = "neutral"
    motion: Motion = "idle"
    x: float = Field(default=0.5, ge=0.18, le=0.82)
    scale: float = Field(default=1, ge=0.6, le=1.2)
    facing: Literal["auto", "left", "right"] = "auto"
    look_at: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    view: Literal["auto", "front", "three_quarter", "profile", "back"] = "auto"
    positions: list[ActorPosition] = Field(default_factory=list, max_length=12)
    gaze: list[ActorGaze] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def ordered_blocking(self):
        for track in (self.positions, self.gaze):
            times = [p.at for p in track]
            if times != sorted(times) or len(set(times)) != len(times):
                raise ValueError("Mốc di chuyển và hướng nhìn phải tăng dần, không trùng thời điểm")
        return self


class PropTrack(Visibility):
    asset: PartRef
    x: float = Field(default=0.5, ge=0, le=1)
    y: float = Field(default=0.68, ge=0, le=1)
    scale: float = Field(default=1, ge=0.1, le=3)


class ArtScene(Model):
    id: str
    background: PartRef
    actors: list[Actor] = Field(min_length=1, max_length=4)
    props: list[PartRef] = Field(default_factory=list, max_length=3)
    camera: Camera = "static"
    prop_tracks: list[PropTrack] = Field(default_factory=list, max_length=20)
    environment: PartRef | None = None
    layers: list[EnvironmentLayer] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def layer_order(self):
        cast = {a.character.id for a in self.actors}
        if len(cast) != len(self.actors):
            raise ValueError("Không đặt cùng một nhân vật hai lần trong một cảnh")
        for actor in self.actors:
            targets = [actor.look_at, *(p.look_at for p in actor.gaze)]
            if any(target and (target not in cast or target == actor.character.id) for target in targets):
                raise ValueError("Mục tiêu nhìn phải là bạn diễn khác có mặt trong cảnh")
        if sum(a.narrates for a in self.actors) > 1:
            raise ValueError("Một cảnh chỉ có tối đa một nhân vật dẫn chuyện")
        if len({v.id for v in self.layers}) != len(self.layers):
            raise ValueError("Scene layer IDs must be unique")
        return self


class ArtPlan(Model):
    scenes: list[ArtScene] = Field(min_length=1)
    new_parts: list[AssetPart] = Field(default_factory=list)
    new_characters: list[CharacterDefinition] = Field(default_factory=list)


class ProductionScene(Model):
    id: str
    camera: Camera
    transition: Literal["cut", "fade"]


class ProductionPlan(Model):
    scenes: list[ProductionScene] = Field(min_length=1)


class AudioSegment(Model):
    text: str
    path: str
    duration: float
    cache_key: str
    speaker_id: str | None = None
    voice: PartRef | None = None


class VoiceEngine(Model):
    engine: Literal["vieneu-v3turbo"]
    package_version: str
    model_revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    codec_revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    preset_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class CharacterVoice(Model):
    id: str
    version: int = Field(ge=1)
    preset: str
    engine: VoiceEngine
    approved: bool = False


class VoiceAssignment(Model):
    preset: str = Field(min_length=1, max_length=80)
    expected_version: int = Field(ge=0)


class Cue(Model):
    text: str
    start: float
    end: float
    speaker_id: str | None = None


class SpeechWindow(Model):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    speaker_id: str | None = None


class ScenePlan(ArtScene):
    duration_frames: int = Field(ge=1)
    audio: list[AudioSegment]
    cues: list[Cue]
    speech_windows: list[SpeechWindow] = Field(default_factory=list)
    transition: Literal["cut", "fade"] = "cut"


class Timeline(Model):
    animation_mode: AnimationMode = "still"
    show_captions: bool = True
    series_name: str = "Chuyện nhỏ mỗi ngày"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    scenes: list[ScenePlan]
    characters: list[CharacterDefinition]
    parts: list[AssetPart]
    voice_cast: dict[str, CharacterVoice] = Field(default_factory=dict)
    narrator_voice: CharacterVoice | None = None
    story_cast: list[StoryRole] = Field(default_factory=list, max_length=12)


class QAReport(Model):
    passed: bool
    issues: list[str]
    notes: list[str]


class QAScriptFix(Model):
    scene_id: str
    narration: str | None = Field(default=None, max_length=900)
    dialogue: list[DialogueTurn] | None = Field(default=None, max_length=20)
    speech: list[SpeechTurn] | None = Field(default=None, max_length=40)
    visual: str | None = Field(default=None, min_length=1, max_length=600)

    @model_validator(mode="after")
    def actual_change(self):
        if not self.model_dump(exclude_none=True, exclude={"scene_id"}):
            raise ValueError("Cần ít nhất một thay đổi cho cảnh")
        return self


class QARepairPlan(Model):
    action: Literal["storyboard", "production", "render", "script", "needs_assets", "manual"]
    scene_ids: list[str] = Field(min_length=1, max_length=180)
    instructions: str = Field(min_length=10, max_length=6000)
    blockers: list[str] = Field(default_factory=list, max_length=20)
    script_edits: list[QAScriptFix] = Field(default_factory=list, max_length=180)

    @model_validator(mode="after")
    def valid_repair(self):
        if len(set(self.scene_ids)) != len(self.scene_ids):
            raise ValueError("Không lặp mã cảnh cần sửa")
        if self.action in {"needs_assets", "manual"} and not self.blockers:
            raise ValueError("Cần mô tả phần còn thiếu để tiếp tục")
        if self.action not in {"needs_assets", "manual"} and self.blockers:
            raise ValueError("Phải xử lý phần còn thiếu trước khi tự dựng lại")
        if (self.action == "script") != bool(self.script_edits):
            raise ValueError("Chỉ bước sửa kịch bản được trả thay đổi lời nói hoặc mô tả")
        edits = [v.scene_id for v in self.script_edits]
        if len(set(edits)) != len(edits) or not set(edits).issubset(self.scene_ids):
            raise ValueError("Thay đổi kịch bản phải thuộc đúng các cảnh cần sửa")
        return self


class ScenePreview(Model):
    scene_id: str
    source_key: str = Field(pattern=r"^[a-f0-9]{64}$")
    path: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    duration: float = Field(gt=0)
    approved: bool = False


class SceneApproval(Model):
    expected_revision: int = Field(ge=1)
    source_key: str = Field(pattern=r"^[a-f0-9]{64}$")


class SceneRenderRequest(Model):
    expected_revision: int = Field(ge=1)


class WritingRole(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(default="", max_length=1200)


class WritingLocation(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(default="", max_length=600)


class WritingTurn(Model):
    role_id: str
    text: str = Field(max_length=600)


class WritingSpeech(Model):
    role_id: str | None = Field(default=None, description="Null means the offscreen narrator; otherwise a story role ID.")
    text: str = Field(default="", max_length=900)


class WritingScene(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    location_id: str
    beat: str = Field(default="", max_length=400)
    visual: str = Field(default="", max_length=600)
    narration: str = Field(default="", max_length=900)
    dialogue: list[WritingTurn] = Field(default_factory=list, max_length=20)
    speech: list[WritingSpeech] = Field(default_factory=list, max_length=40)


class Screenplay(Model):
    title: str = Field(min_length=1, max_length=150)
    logline: str = Field(default="", max_length=400)
    synopsis: str = Field(default="", max_length=3000)
    roles: list[WritingRole] = Field(default_factory=list, max_length=12)
    locations: list[WritingLocation] = Field(min_length=1, max_length=30)
    scenes: list[WritingScene] = Field(min_length=1, max_length=180)

    @model_validator(mode="after")
    def linked_scenes(self):
        self.title = self.title.strip()
        if not self.title:
            raise ValueError("Tên kịch bản không được để trống")
        for value in [*self.roles, *self.locations]:
            value.name = value.name.strip()
            if not value.name:
                raise ValueError("Tên vai và địa điểm không được để trống")
        for values in (self.roles, self.locations, self.scenes):
            if len({v.id for v in values}) != len(values):
                raise ValueError("Mã vai, địa điểm và cảnh phải riêng biệt trong từng danh sách")
        if len({r.name.strip().casefold() for r in self.roles}) != len(self.roles):
            raise ValueError("Tên vai không được trùng nhau")
        if any(s.location_id not in {v.id for v in self.locations} for s in self.scenes):
            raise ValueError("Mỗi cảnh cần chọn một địa điểm trong kịch bản")
        if any(t.role_id is not None and t.role_id not in {r.id for r in self.roles} for s in self.scenes for t in (s.speech or s.dialogue)):
            raise ValueError("Người nói phải thuộc dàn vai trong kịch bản")
        return self


class WritingCreate(Model):
    request_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,80}$")
    idea: str = Field(min_length=5, max_length=4000)
    speech_mode: Literal["narration", "dialogue", "mixed"] = "mixed"
    target_seconds: int = Field(default=75, ge=60, le=1800)
    source_episode_id: str | None = None


class WritingSave(Model):
    expected_revision: int = Field(ge=1)
    screenplay: Screenplay
    speech_mode: Literal["narration", "dialogue", "mixed"] | None = None


class WritingRewrite(Model):
    expected_revision: int = Field(ge=1)
    instruction: str = Field(min_length=5, max_length=4000)
    scene_id: str | None = None


class EpisodeSpec(Model):
    id: str
    series_id: str = "main"
    idea: str
    revision: int = 1
    cast_mode: Literal["library", "story"] = "library"
    cast_blueprint: CastBlueprint | None = None
    prepared_cast: list[StoryRole] = Field(default_factory=list)
    cast_approved: bool = False
    story_assets_prepared: bool = False
    story_voice_samples: dict[str, AudioSegment] = Field(default_factory=dict)
    cast_preview: str | None = Field(default=None, pattern=r"^artifacts/[a-zA-Z0-9_/-]+\.mp4$")
    speech_mode: Literal["narration", "dialogue", "mixed"] = "narration"
    voice_cast: dict[str, CharacterVoice] = Field(default_factory=dict)
    narrator_voice: CharacterVoice | None = None
    status: Status = Status.DRAFT
    checkpoint: str = "draft"
    writing_only: bool = False
    screenplay: Screenplay | None = None
    screenplay_approved: bool = False
    writing_instruction: str | None = None
    writing_scene_id: str | None = None
    script: Script | None = None
    art: ArtPlan | None = None
    production: ProductionPlan | None = None
    audio: dict[str, list[AudioSegment]] = Field(default_factory=dict)
    timeline: Timeline | None = None
    duration: float = 0
    duration_range: tuple[float, float] = (60, 90)
    video_format: VideoFormat = "portrait"
    animation_mode: AnimationMode = "still"
    visual_style: VisualStyle = "series"
    style_snapshot: str = ""
    performance_retry: bool = False
    review_scenes: bool = False
    scene_previews: dict[str, ScenePreview] = Field(default_factory=dict)
    pending_scene_id: str | None = None
    show_captions: bool = True
    auto_repair: bool = True
    auto_repair_attempts: int = Field(default=0, ge=0)
    timing_repair_requested: bool = False
    script_approved: bool = False
    assets_approved: bool = False
    video_approved: bool = False
    qa: QAReport | None = None
    qa_feedback: QAReport | None = None
    qa_repair: QARepairPlan | None = None
    artifacts: dict[str, str] = Field(default_factory=dict)
    error: str | None = None
    dirty_scenes: list[str] = Field(default_factory=list)
    created_at: float

    @model_validator(mode="after")
    def duration_bounds(self):
        if not 60 <= self.duration_range[0] <= self.duration_range[1] <= 1800:
            raise ValueError("Mục tiêu thời lượng phải nằm trong 60–1800 giây")
        return self


class Job(Model):
    id: str
    episode_id: str
    revision: int
    stage: str
    state: str
    attempts: int
    available_at: float
    lease_until: float | None
    error: str | None
    created_at: float
    updated_at: float


class Artifact(Model):
    key: str
    path: str
    kind: str
    metadata: dict = Field(default_factory=dict)


class CreateEpisode(Model):
    idea: str = Field(min_length=5, max_length=4000)


class Action(Model):
    expected_revision: int | None = Field(default=None, ge=1)
    action: Literal[
        "run",
        "pause",
        "resume",
        "retry",
        "approve_script",
        "approve_assets",
        "approve_video",
        "revise",
        "refresh_voices",
        "assemble",
        "rebuild_cast",
    ]


class SceneEdit(Model):
    location_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    narrates: bool | None = None
    narration: str | None = Field(default=None, max_length=900)
    dialogue: list[DialogueTurn] | None = Field(default=None, max_length=20)
    speech: list[SpeechTurn] | None = Field(default=None, max_length=40)
    visual: str | None = Field(default=None, min_length=1, max_length=600)
    expression: Expression | None = None
    motion: Motion | None = None
    camera: Camera | None = None
    background: PartRef | None = None
    sprite: PartRef | None = None
    character: PartRef | None = None
    actor_index: int = Field(default=0, ge=0, le=3)
    facing: Literal["auto", "left", "right"] | None = None
    look_at: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    view: Literal["auto", "front", "three_quarter", "profile", "back"] | None = None
    positions: list[ActorPosition] | None = Field(default=None, max_length=12)
    gaze: list[ActorGaze] | None = Field(default=None, max_length=12)
    environment: PartRef | None = None
    layers: list[EnvironmentLayer] | None = Field(default=None, max_length=32)


class NewCharacter(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str = Field(min_length=1, max_length=150)


class ArtworkRequest(Model):
    request_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,80}$")
    asset_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str = Field(min_length=1, max_length=150)
    kind: Literal["background", "prop", "sprite"]
    prompt: str = Field(min_length=10, max_length=6000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    reference: PartRef | None = None
    reference_upload: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    reference_mode: Literal["style", "identity"] = "style"
    sprite: SpriteBinding | None = None
    new_character: NewCharacter | None = None
    key_color: Literal["magenta", "green"] = "magenta"
    character_draft: bool = False
    visual_style: VisualStyle = "series"
    image_format: VideoFormat = "portrait"

    @model_validator(mode="after")
    def binding(self):
        if self.reference and self.reference_upload:
            raise ValueError("Chọn một ảnh tải lên hoặc một tham chiếu thư viện")
        if self.character_draft and not self.new_character:
            raise ValueError("Bản phác thảo cần mô tả một nhân vật mới")
        if self.kind == "sprite":
            if bool(self.sprite) == bool(self.new_character):
                raise ValueError("Chọn một nhân vật hiện có hoặc tạo nhân vật mới")
        elif self.sprite or self.new_character:
            raise ValueError("Chỉ ảnh sprite được gắn nhân vật")
        return self


class CharacterDesignRequest(Model):
    request_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,80}$")
    description: str = Field(min_length=10, max_length=4500)
    name: str = Field(default="", max_length=120)
    count: int = Field(default=3, ge=1, le=4)
    reference: PartRef | None = None
    reference_upload: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    reference_mode: Literal["style", "identity"] = "identity"
    source_mode: Literal["reference", "import"] = "reference"
    visual_style: VisualStyle = "series"
    key_color: Literal["magenta", "green"] = "magenta"

    @field_validator("description", "name", mode="before")
    @classmethod
    def trim_brief(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def uploaded_source(self):
        if self.reference and self.reference_upload:
            raise ValueError("Chọn một ảnh tải lên hoặc một tham chiếu thư viện")
        if self.source_mode == "import" and (not self.reference_upload or self.count != 1):
            raise ValueError("Nhập trực tiếp cần một ảnh tải lên và một bản nháp")
        return self


class UploadImage(Model):
    image_base64: str = Field(min_length=10, max_length=24_000_000)


class ArtworkUploadImport(ArtworkRequest):
    upload_id: str = Field(pattern=r"^[a-f0-9]{64}$")


class ChooseCharacterDesign(Model):
    job_id: str = Field(pattern=r"^[a-f0-9]{24}$")


class ArtworkImport(ArtworkRequest):
    image_base64: str = Field(min_length=10, max_length=24_000_000)


class ArtworkJob(Model):
    id: str
    request: ArtworkRequest
    state: str
    step: str
    attempts: int
    error: str | None
    result: PartRef | None
    created_at: float
    updated_at: float


class StudioMessage(Model):
    request_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,80}$")
    text: str = Field(min_length=2, max_length=4000)
    episode_id: str | None = None
    character_id: str | None = None
    expected_revision: int | None = Field(default=None, ge=1)


class StudioRequest(Model):
    id: str
    text: str
    context_episode_id: str | None
    state: Literal["queued", "running", "completed", "attention"]
    message: str
    episode_id: str | None
    artwork_job_ids: list[str]
    created_at: float
    updated_at: float


class StudioDesign(Model):
    name: str = Field(min_length=1, max_length=150)
    brief: str = Field(min_length=10, max_length=6000)
    reference: PartRef | None = None


class StudioDecision(Model):
    action: Literal[
        "reply", "create_episode", "create_characters", "create_pose", "edit_scene", "rename_character"
    ]
    message: str = Field(min_length=1, max_length=2000)
    idea: str | None = Field(default=None, min_length=5, max_length=4000)
    designs: list[StudioDesign] = Field(default_factory=list, max_length=5)
    character: PartRef | None = None
    expression: Expression = "neutral"
    motion: Motion = "idle"
    scene_id: str | None = None
    edit: SceneEdit | None = None
    new_name: str | None = Field(default=None, min_length=1, max_length=150)
    name_revision: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def complete_operation(self):
        if self.action == "rename_character" and (
            not self.character or not self.new_name or not self.new_name.strip()
        ):
            raise ValueError("Renaming needs an existing character and a new name")
        if self.action == "create_episode" and not self.idea:
            raise ValueError("A new episode needs an idea")
        if self.action in {"create_characters", "create_pose"} and not self.designs:
            raise ValueError("Artwork needs design briefs")
        if self.action == "create_pose" and not self.character:
            raise ValueError("A pose needs an existing character")
        if self.action == "edit_scene" and (not self.scene_id or not self.edit):
            raise ValueError("A scene edit needs a scene and changes")
        if self.action == "edit_scene" and not self.edit.model_dump(
            exclude_none=True, exclude={"actor_index"}
        ):
            raise ValueError("A scene edit must contain actual changes")
        return self


class StudioAssetReview(Model):
    episode_id: str
    revision: int
    snapshot: str
    parts: list[AssetPart]
    characters: list[CharacterDefinition]
    cast_blueprint: CastBlueprint | None = None
    voice_samples: list[AudioSegment] = Field(default_factory=list)


class StudioReviewApproval(Model):
    revision: int = Field(ge=1)
    snapshot: str = Field(pattern=r"^[a-f0-9]{64}$")


class StudioArtworkApproval(Model):
    job_ids: list[str] = Field(min_length=1, max_length=5)
    assets: list[PartRef] = Field(min_length=1, max_length=5)


class R2ConnectionInput(Model):
    account_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    bucket: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
    prefix: str = Field(default="studio/videos", pattern=r"^[a-zA-Z0-9][a-zA-Z0-9/_-]{0,100}$")
    access_key_id: SecretStr | None = None
    secret_access_key: SecretStr | None = None
    enabled: bool = True
    prune_local: bool = True

    @field_validator("prefix")
    @classmethod
    def tidy_prefix(cls, value):
        return value.rstrip("/")


class R2Status(Model):
    account_id: str
    bucket: str
    prefix: str
    endpoint: str
    configured: bool
    enabled: bool
    prune_local: bool
    checked_at: float | None = None


class VideoFile(Model):
    role: Literal["video", "thumbnail", "subtitles", "metadata", "timeline"]
    size: int = Field(ge=1, le=5_000_000_000)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class VideoManifest(Model):
    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    episode_id: str
    revision: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=150)
    duration: float = Field(ge=0)
    created_at: float
    human_approved: bool = False
    files: list[VideoFile] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def unique_files(self):
        roles = [f.role for f in self.files]
        if len(set(roles)) != len(roles) or "video" not in roles:
            raise ValueError("Bộ video phải có một MP4 và không lặp file")
        return self


class VideoLibraryItem(Model):
    id: str
    episode_id: str
    revision: int
    title: str
    duration: float
    created_at: float
    human_approved: bool
    state: Literal["waiting_connection", "queued", "uploading", "ready", "deleting", "deleted", "error"]
    progress: int
    error: str | None
    files: list[VideoFile]
    local_available: bool
    remote_available: bool
    deletion_requested: bool
    local_pruned: bool


class Contracts(Model):
    writing_create: WritingCreate
    writing_save: WritingSave
    writing_rewrite: WritingRewrite
    series: Series
    part: AssetPart
    character: CharacterDefinition
    character_identity: CharacterIdentity
    rename_character: RenameCharacter
    character_voice: CharacterVoice
    voice_assignment: VoiceAssignment
    episode: EpisodeSpec
    job: Job
    artifact: Artifact
    artwork_upload: UploadImage
    character_design_request: CharacterDesignRequest
    artwork_request: ArtworkRequest
    artwork_job: ArtworkJob
    studio_message: StudioMessage
    studio_request: StudioRequest
    studio_asset_review: StudioAssetReview
    r2_connection: R2ConnectionInput
    r2_status: R2Status
    video_library_item: VideoLibraryItem
