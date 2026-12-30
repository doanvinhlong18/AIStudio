from pydantic import Field, model_validator

from .models import Model, PartRef


class EnvironmentTask(Model):
    key: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    name: str = Field(min_length=1, max_length=150)
    brief: str = Field(min_length=10, max_length=2200)
    region: str = Field(min_length=1, max_length=200)
    period: str = Field(min_length=1, max_length=120)
    research_queries: list[str] = Field(min_length=1, max_length=3)
    scene_ids: list[str] = Field(min_length=1, max_length=180)
    render_background: bool = True
    reuse: PartRef | None = None


class PropTask(Model):
    key: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    project_key: str
    name: str = Field(min_length=1, max_length=150)
    brief: str = Field(min_length=10, max_length=1200)
    scene_ids: list[str] = Field(min_length=1, max_length=180)


class AutomaticAssetPlan(Model):
    environments: list[EnvironmentTask] = Field(default_factory=list, max_length=8)
    props: list[PropTask] = Field(default_factory=list, max_length=20)
    duration_range: tuple[float, float] | None = None

    @model_validator(mode="after")
    def linked_resources(self):
        keys = {v.key for v in self.environments}
        if len(keys) != len(self.environments) or len({v.key for v in self.props}) != len(self.props):
            raise ValueError("Mỗi tài nguyên cần một key duy nhất")
        if any(not e.render_background and not e.reuse for e in self.environments):
            raise ValueError("Project môi trường mới cần ít nhất một nền để kiểm tra và duyệt snapshot")
        if any(v.project_key not in keys for v in self.props):
            raise ValueError("Đạo cụ cần gắn với bối cảnh có nguồn tham chiếu")
        if any(e.reuse and any(p.project_key == e.key for p in self.props) for e in self.environments):
            raise ValueError("Không thay đổi project đã duyệt để thêm đạo cụ; tạo một project mới")
        if self.duration_range and not 60 <= self.duration_range[0] <= self.duration_range[1] <= 1800:
            raise ValueError("Thời lượng phải nằm trong 60–1800 giây")
        return self
