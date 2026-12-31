import pytest
from studio.assets import seed_legacy
from studio.db import Database
from studio.settings import Settings


@pytest.fixture
def config(tmp_path):
    cfg = Settings(_env_file=None, data_dir=tmp_path, piper_model=tmp_path / "voice.onnx", r2_config_path=tmp_path / ".env.r2")
    cfg.prepare()
    return cfg


@pytest.fixture
def db(config):
    value = Database(config.data_dir / "studio.sqlite3")
    seed_legacy(value)
    return value
