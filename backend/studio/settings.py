import os
from typing import Literal
from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STUDIO_", env_file=ROOT / ".env", extra="ignore")
    data_dir: Path = ROOT / "data"
    r2_auto_upload: bool = False
    runtime: str = "router"
    codex_model: str = ""
    codex_bin: str = "codex"
    router_url: str = "http://127.0.0.1:20128/v1"
    router_key: str = ""
    image_model: str = "cx/gpt-image-2"
    image_engine: Literal["9router", "codex-native"] = "9router"
    r2_account_id: str = ""
    r2_bucket: str = "ai-studio"
    r2_prefix: str = "studio/videos"
    r2_config_path: Path = ROOT / ".env.r2"
    spritegen_python: Path = (
        ROOT / ".runtime/spritegen-venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    codex_concurrency: int = Field(default=2, ge=1, le=4)
    task_timeout: int = 900
    lease_seconds: int = 60
    piper_model: Path = ROOT / "data/models/vi_VN-vais1000-medium.onnx"
    piper_model_revision: str = "e929968c3761f1c281875787685a745863db838d"
    vieneu_python: Path = (
        ROOT / ".runtime/vieneu-venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )

    def prepare(self):
        self.data_dir = (ROOT / self.data_dir).resolve()
        self.r2_config_path = (ROOT / self.r2_config_path).resolve()
        self.piper_model = (ROOT / self.piper_model).resolve()
        self.spritegen_python = (ROOT / self.spritegen_python).resolve()
        self.vieneu_python = (ROOT / self.vieneu_python).resolve()
        for sub in ("artifacts", "models", "jobs", "library", "runtime"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)


@lru_cache
def settings():
    value = Settings()
    value.prepare()
    return value
