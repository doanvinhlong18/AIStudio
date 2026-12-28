from enum import StrEnum
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


class Status(StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    SCRIPT_REVIEW = "script_review"
    ASSET_REVIEW = "asset_review"
    VIDEO_REVIEW = "video_review"
    APPROVED = "approved"
    PAUSED = "paused"
    ATTENTION = "attention"


class Series(Model):
    id: str = "main"
    name: str = "Chuyện nhỏ mỗi ngày"
    audience: str = "Người xem phổ thông"
    style: str = "Chibi 2D, màu pastel, đường nét tròn, rig chính diện"
    rules: str = "Câu chuyện gần gũi, kết thúc tích cực, lời kể tiếng Việt rõ ràng."
    voice: Literal["vi_VN-vais1000-medium"] = "vi_VN-vais1000-medium"
    voice_approved: bool = False
    artwork_approved: bool = False


class PartRef(Model):
    id: str
    version: int = Field(default=1, ge=1)


class AssetPart(Model):
    id: str
    version: int = Field(default=1, ge=1)
    name: str
    kind: Literal["body", "hair", "outfit", "expression", "background", "prop"]
    tags: list[str] = Field(default_factory=list)
    rig: str = "front-v1"
    viewbox: str = "0 0 1000 1000"
    anchor: tuple[float, float] = (500, 500)
    approved: bool = False
    svg: str
    source: str = "Original SVG created for AI Animation Studio"


class CharacterDefinition(Model):
    id: str
    version: int = Field(default=1, ge=1)
    name: str
    body: PartRef
    hair: PartRef
    outfit: PartRef
    skin: str = "#f4c7ab"
    scale: float = Field(default=1, ge=0.5, le=1.5)
    approved: bool = False


Motion = Literal["idle", "nod", "wave", "point", "walk", "sit"]
Expression = Literal["neutral", "happy", "sad", "angry", "surprised", "thinking"]


class ScriptScene(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    narration: str = Field(min_length=1, max_length=900)
    visual: str = Field(min_length=1, max_length=600)


class Script(Model):
    title: str = Field(min_length=1, max_length=150)
    description: str = Field(max_length=1000)
    hashtags: list[str]
    scenes: list[ScriptScene] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def unique_scenes(self):
        if len({s.id for s in self.scenes}) != len(self.scenes):
            raise ValueError("Scene IDs must be unique")
        return self


class Actor(Model):
    character: PartRef
    expression: Expression = "neutral"
    motion: Motion = "idle"
    x: float = Field(default=0.5, ge=0.18, le=0.82)
    scale: float = Field(default=1, ge=0.6, le=1.2)


class ArtScene(Model):
    id: str
    background: PartRef
    actors: list[Actor] = Field(min_length=1, max_length=2)
    props: list[PartRef] = Field(default_factory=list, max_length=3)
    camera: Literal["static", "push", "pan"] = "static"


class ArtPlan(Model):
    scenes: list[ArtScene]
    new_parts: list[AssetPart] = Field(default_factory=list)
    new_characters: list[CharacterDefinition] = Field(default_factory=list)


class ProductionScene(Model):
    id: str
    camera: Literal["static", "push", "pan"]
    transition: Literal["cut", "fade"]


class ProductionPlan(Model):
    scenes: list[ProductionScene]


class AudioSegment(Model):
    text: str
    path: str
    duration: float
    cache_key: str


class Cue(Model):
    text: str
    start: float
    end: float


class ScenePlan(ArtScene):
    duration_frames: int = Field(ge=1)
    audio: list[AudioSegment]
    cues: list[Cue]
    transition: Literal["cut", "fade"] = "cut"


class Timeline(Model):
    series_name: str = "Chuyện nhỏ mỗi ngày"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    scenes: list[ScenePlan]
    characters: list[CharacterDefinition]
    parts: list[AssetPart]


class QAReport(Model):
    passed: bool
    issues: list[str]
    notes: list[str]


class EpisodeSpec(Model):
    id: str
    series_id: str = "main"
    idea: str
    revision: int = 1
    status: Status = Status.DRAFT
    checkpoint: str = "draft"
    script: Script | None = None
    art: ArtPlan | None = None
    production: ProductionPlan | None = None
    audio: dict[str, list[AudioSegment]] = Field(default_factory=dict)
    timeline: Timeline | None = None
    duration: float = 0
    script_approved: bool = False
    assets_approved: bool = False
    video_approved: bool = False
    qa: QAReport | None = None
    artifacts: dict[str, str] = Field(default_factory=dict)
    error: str | None = None
    dirty_scenes: list[str] = Field(default_factory=list)
    created_at: float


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
    action: Literal[
        "run", "pause", "resume", "retry", "approve_script", "approve_assets", "approve_video", "revise"
    ]


class SceneEdit(Model):
    narration: str | None = Field(default=None, min_length=1, max_length=900)
    visual: str | None = Field(default=None, min_length=1, max_length=600)
    expression: Expression | None = None
    motion: Motion | None = None
    camera: Literal["static", "push", "pan"] | None = None


class Contracts(Model):
    series: Series
    part: AssetPart
    character: CharacterDefinition
    episode: EpisodeSpec
    job: Job
    artifact: Artifact
