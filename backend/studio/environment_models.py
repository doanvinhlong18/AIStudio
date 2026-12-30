"""Portable contracts for environment handoffs, separate from episode storyboarding."""

from typing import Literal

from pydantic import Field, HttpUrl, model_validator

from .models import EnvironmentLayer, Model, PartRef

Phase = Literal[
    "visual-research",
    "world-building",
    "art-direction",
    "environment-design",
    "prop-design",
    "image-generation",
    "visual-continuity",
    "visual-qa",
]
Identifier = str


class EnvironmentBrief(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str = Field(min_length=1, max_length=150)
    brief: str = Field(min_length=10, max_length=6000)
    region: str = Field(min_length=1, max_length=200)
    period: str = Field(min_length=1, max_length=120)
    constraints: list[str] = Field(default_factory=list, max_length=30)


class ResearchSource(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    url: HttpUrl
    title: str = Field(min_length=1)
    author: str = Field(min_length=1)
    accessed_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    rights: Literal["public-domain", "CC0", "CC-BY", "CC-BY-SA", "permission", "reference-only", "unknown"]
    rights_url: HttpUrl | None = None
    verified: bool = False
    evidence: str = Field(min_length=1)
    image_url: HttpUrl | None = None
    local_path: str | None = None

    @model_validator(mode="after")
    def evidence_and_path(self):
        if self.local_path:
            from pathlib import PurePosixPath

            path = PurePosixPath(self.local_path.replace("\\", "/"))
            if path.is_absolute() or ".." in path.parts or ":" in self.local_path:
                raise ValueError("Reference paths must be repository-relative")
        if self.verified and self.rights != "unknown" and not self.rights_url:
            raise ValueError("Verified usage rights require a source URL")
        return self


class ResearchClaim(Model):
    detail: str = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)
    confidence: Literal["verified", "uncertain"]
    scope: str = Field(min_length=1, description="Region and period to which this observation applies")


class ResearchManifest(Model):
    sources: list[ResearchSource] = Field(min_length=1)
    claims: list[ResearchClaim] = Field(min_length=1)
    unknowns: list[str] = Field(default_factory=list)
    reference_board: list[str] = Field(min_length=1, description="Source IDs, not invented image filenames")

    @model_validator(mode="after")
    def source_links(self):
        ids = {s.id for s in self.sources}
        if len(ids) != len(self.sources):
            raise ValueError("Research source IDs must be unique")
        for claim in self.claims:
            if not set(claim.source_ids).issubset(ids):
                raise ValueError("Claim points to an unknown research source")
            if claim.confidence == "verified" and not all(
                s.verified for s in self.sources if s.id in claim.source_ids
            ):
                raise ValueError("A verified claim needs verified sources")
        if not set(self.reference_board).issubset(ids):
            raise ValueError("Reference board points to an unknown source")
        return self


class Location(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str
    purpose: str
    connects_to: list[str] = Field(default_factory=list)
    invariants: list[str] = Field(min_length=1)


class WorldBible(Model):
    region: str
    period: str
    living_conditions: str
    cultural_rules: list[str] = Field(min_length=1)
    locations: list[Location] = Field(min_length=1)

    @model_validator(mode="after")
    def stable_locations(self):
        ids = {v.id for v in self.locations}
        if len(ids) != len(self.locations) or any(
            not set(v.connects_to).issubset(ids) for v in self.locations
        ):
            raise ValueError("Location IDs must be unique; connections must exist")
        return self


class ArtDirectionBible(Model):
    style: str = Field(min_length=10)
    palette: list[str] = Field(min_length=3, max_length=12)
    materials: list[str] = Field(min_length=1)
    linework: str
    detail_budget: str
    composition: str
    lighting: str
    character_harmony: str
    avoid: list[str] = Field(min_length=1)


class LayoutObject(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    kind: Literal["door", "window", "wall", "furniture", "prop", "fixture"]
    position_m: tuple[float, float]
    footprint_m: tuple[float, float]
    height_m: float = Field(ge=0, le=30)
    mounting: Literal["floor", "wall", "ceiling"] = "floor"
    fixed: bool = True
    interactive: bool = False
    material: str

    @model_validator(mode="after")
    def positive_footprint(self):
        if any(v < 0 for v in self.position_m) or any(v <= 0 for v in self.footprint_m):
            raise ValueError("Layout footprints must be positive and positions non-negative")
        return self


class EnvironmentCamera(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    azimuth_deg: float = Field(ge=-180, le=180)
    height_m: float = Field(gt=0, le=15)
    horizon_y: float = Field(ge=0, le=1)
    vanishing_points: list[tuple[float, float]] = Field(min_length=1, max_length=3)
    description: str


class LightingVariant(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    time_of_day: str
    season: str
    weather: str
    key_direction: str
    palette_shift: str
    unchanged_object_ids: list[str] = Field(min_length=1)


class EnvironmentSpecification(Model):
    location_id: str
    dimensions_m: tuple[float, float, float]
    character_height_m: float = Field(gt=0, le=3)
    objects: list[LayoutObject] = Field(min_length=1)
    cameras: list[EnvironmentCamera] = Field(min_length=1)
    variants: list[LightingVariant] = Field(min_length=1)
    actor_area: tuple[float, float, float, float] = Field(
        description="Normalized (x, y, width, height), NOT corner coordinates. x+width<=1 and y+height<=1; for example [0.15,0.55,0.70,0.35]."
    )
    layer_strategy: Literal["flat", "multi-layer"] = "flat"

    @model_validator(mode="after")
    def geometry(self):
        if any(v <= 0 for v in self.dimensions_m):
            raise ValueError("Environment dimensions must be positive")
        ids = {v.id for v in self.objects}
        if len(ids) != len(self.objects):
            raise ValueError("Layout object IDs must be unique")
        for obj in self.objects:
            if any(obj.position_m[i] + obj.footprint_m[i] > self.dimensions_m[i] for i in (0, 1)):
                raise ValueError(f"Object {obj.id} exceeds room footprint")
            if obj.height_m > self.dimensions_m[2]:
                raise ValueError(f"Object {obj.id} exceeds ceiling")
        for group in (self.cameras, self.variants):
            if len({v.id for v in group}) != len(group):
                raise ValueError("Camera and variant IDs must be unique")
        if any(not set(v.unchanged_object_ids).issubset(ids) for v in self.variants):
            raise ValueError("Lighting variant refers to an unknown object")
        x, y, width, height = self.actor_area
        if min(x, y) < 0 or min(width, height) <= 0 or x + width > 1 or y + height > 1:
            raise ValueError(
                f"actor_area must be (x,y,WIDTH,HEIGHT), not (x1,y1,x2,y2). Need x+width<=1 and y+height<=1. Received {self.actor_area}."
            )
        return self


class PropSpecification(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str
    layout_object_id: str | None = None
    dimensions_m: tuple[float, float, float]
    materials: list[str] = Field(min_length=1)
    shape: str
    function: str
    period_region: str
    interactive: bool
    states: list[str] = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)
    asset: PartRef | None = None

    @model_validator(mode="after")
    def dimensions(self):
        if any(v <= 0 for v in self.dimensions_m):
            raise ValueError("Prop dimensions must be positive")
        return self


class PropRegistry(Model):
    props: list[PropSpecification] = Field(default_factory=list)
    reuse_policy: str = Field(min_length=10)


class GeneratedEnvironmentAsset(Model):
    asset: PartRef
    purpose: Literal["background", "prop", "layer", "reference"]
    camera_id: str
    variant_id: str
    object_ids: list[str] = Field(default_factory=list)
    prompt: str = Field(min_length=10)
    provenance: str = Field(min_length=1)


class EnvironmentLayerStack(Model):
    camera_id: str
    variant_id: str
    layers: list[EnvironmentLayer] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def unique_layers(self):
        if len({v.id for v in self.layers}) != len(self.layers):
            raise ValueError("Layer IDs must be unique")
        return self


class EnvironmentImages(Model):
    state: Literal["ready", "blocked"]
    engine: Literal["9router", "codex-native", "import"]
    assets: list[GeneratedEnvironmentAsset] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    layer_stacks: list[EnvironmentLayerStack] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def honest_state(self):
        if self.state == "ready" and (not self.assets or self.blockers):
            raise ValueError("Ready images require actual assets and no blockers")
        if self.state == "blocked" and not self.blockers:
            raise ValueError("Blocked generation needs an explicit reason")
        if len({(v.camera_id, v.variant_id) for v in self.layer_stacks}) != len(self.layer_stacks):
            raise ValueError("Layer stack camera/variant pairs must be unique")
        return self


IssueCategory = Literal[
    "perspective",
    "scale",
    "architecture",
    "physics",
    "lighting",
    "shape",
    "text",
    "artifact",
    "culture",
    "period",
    "continuity",
    "character-harmony",
    "missing-input",
]


class VisualIssue(Model):
    category: IssueCategory
    severity: Literal["minor", "major", "critical"]
    description: str = Field(min_length=5)
    evidence: str = Field(min_length=5)
    asset_id: str | None = None
    object_id: str | None = None


class ContinuityReport(Model):
    visual_input_available: bool
    inspected_assets: list[PartRef] = Field(default_factory=list)
    checked_camera_ids: list[str] = Field(default_factory=list)
    checked_object_ids: list[str] = Field(default_factory=list)
    baseline_environment: PartRef | None = None
    issues: list[VisualIssue] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def honest_inspection(self):
        if not self.visual_input_available and self.inspected_assets:
            raise ValueError("Do not claim inspection of unseen continuity images")
        return self


class QualityScores(Model):
    realism: float = Field(ge=0, le=100)
    consistency: float = Field(ge=0, le=100)
    spatial_logic: float = Field(ge=0, le=100)
    cultural_accuracy: float = Field(ge=0, le=100)
    composition_lighting: float = Field(ge=0, le=100)
    character_harmony: float = Field(ge=0, le=100)


class EnvironmentQA(Model):
    visual_input_available: bool
    inspected_assets: list[PartRef] = Field(default_factory=list)
    scores: QualityScores | None = None
    issues: list[VisualIssue] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def no_unseen_scores(self):
        if not self.visual_input_available and (self.scores or self.inspected_assets):
            raise ValueError("Do not score or claim inspection of unseen images")
        if self.visual_input_available and not self.inspected_assets:
            raise ValueError("Visual QA must identify the exact inspected assets")
        return self


class PhaseSubmission(Model):
    payload: dict
    expected_version: int = Field(ge=0)
    note: str = Field(default="", max_length=1000)


class EnvironmentReview(Model):
    expected_version: int = Field(ge=1)
    reviewer: str = Field(min_length=1, max_length=120)
    decision: Literal["approve", "reject"]
    note: str = Field(min_length=5, max_length=2000)


class EnvironmentRun(Model):
    expected_version: int = Field(ge=0)


class EnvironmentRender(Model):
    visual_style: Literal["series", "flat_2d", "sticker"] = "series"
    image_format: Literal["portrait", "landscape"] = "portrait"
    request_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,80}$")
    asset_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str = Field(min_length=1, max_length=150)
    kind: Literal["background", "prop"] = "background"
    camera_id: str
    variant_id: str
    object_ids: list[str] = Field(default_factory=list)
    reference: PartRef | None = None
    correction: str = Field(default="", max_length=1000)


class EnvironmentApply(Model):
    episode_id: str
    scene_id: str
    image_version: int = Field(ge=1)
    camera_id: str
    variant_id: str


class EnvironmentCollect(Model):
    job_ids: list[str] = Field(min_length=1, max_length=32)
    expected_version: int = Field(ge=0)
    layer_stacks: list[EnvironmentLayerStack] | None = None


PHASE_MODELS = {
    "visual-research": ResearchManifest,
    "world-building": WorldBible,
    "art-direction": ArtDirectionBible,
    "environment-design": EnvironmentSpecification,
    "prop-design": PropRegistry,
    "image-generation": EnvironmentImages,
    "visual-continuity": ContinuityReport,
    "visual-qa": EnvironmentQA,
}
