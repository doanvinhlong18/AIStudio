import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import download_voice, setup
from studio.runtime import codex_command
from studio.settings import Settings


def test_configure_env_preserves_existing_credentials_and_user_settings(tmp_path):
    example = "STUDIO_RUNTIME=router\nSTUDIO_CODEX_MODEL=\nSTUDIO_ROUTER_KEY=\n"
    (tmp_path / ".env.example").write_text(example)
    setup.configure_env(tmp_path)
    existing = 'STUDIO_RUNTIME="router"\nSTUDIO_CODEX_MODEL="cx/example"\nSTUDIO_ROUTER_KEY="test-only-value"\nCUSTOM_SETTING=keep\n'
    (tmp_path / ".env").write_text(existing)
    setup.configure_env(tmp_path)
    assert (tmp_path / ".env").read_text() == existing
    setup.configure_env(tmp_path, "native")
    result = (tmp_path / ".env").read_text()
    assert "STUDIO_RUNTIME=native\n" in result and "STUDIO_CODEX_MODEL=\n" in result
    assert 'STUDIO_ROUTER_KEY="test-only-value"' in result and "CUSTOM_SETTING=keep" in result


@pytest.fixture
def voice_package(tmp_path, monkeypatch):
    directory = tmp_path / "models"
    directory.mkdir()
    content = b"test-only-voice-data"
    manifest = {
        "revision": "test-revision",
        "base_url": "https://example.invalid/voice",
        "dataset_license": "test-only",
        "files": [
            {
                "source": "voice.onnx",
                "target": "model",
                "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        ],
    }
    (directory / "voice-manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(download_voice, "ROOT", tmp_path)
    cfg = SimpleNamespace(piper_model=directory / "voice.onnx", piper_model_revision="test-revision")
    return cfg, content


def test_verified_voice_is_reused_without_network(voice_package, monkeypatch):
    cfg, content = voice_package
    cfg.piper_model.write_bytes(content)

    def unexpected_network(*args, **kwargs):
        raise AssertionError("Verified model must not be downloaded again")

    monkeypatch.setattr(download_voice.urllib.request, "urlopen", unexpected_network)
    download_voice.install_voice(cfg, check=True)
    download_voice.install_voice(cfg)
    assert cfg.piper_model.read_bytes() == content


def test_invalid_voice_download_preserves_existing_model(voice_package, monkeypatch):
    cfg, content = voice_package
    cfg.piper_model.write_bytes(content)
    monkeypatch.setattr(download_voice.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"corrupted"))
    monkeypatch.setattr(download_voice.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match="Checksum mismatch"):
        download_voice.install_voice(cfg, force=True)
    assert cfg.piper_model.read_bytes() == content


def test_missing_voice_check_does_not_download(voice_package, monkeypatch):
    cfg, _ = voice_package
    monkeypatch.setattr(
        download_voice.urllib.request, "urlopen", lambda *a, **k: pytest.fail("Unexpected network")
    )
    with pytest.raises(ValueError, match="Missing or invalid"):
        download_voice.install_voice(cfg, check=True)


def test_project_codex_can_be_used_without_global_installation(tmp_path, monkeypatch):
    import studio.runtime as runtime

    entry = tmp_path / "node_modules/@openai/codex/bin/codex.js"
    entry.parent.mkdir(parents=True)
    entry.write_text("// Test entrypoint")
    monkeypatch.setattr(runtime, "ROOT", tmp_path)
    monkeypatch.setattr(runtime.shutil, "which", lambda name: "node-test" if name == "node" else None)
    assert codex_command(SimpleNamespace(codex_bin="codex")) == ["node-test", str(entry)]
    assert codex_command(SimpleNamespace(codex_bin="custom-codex")) == ["custom-codex"]


def test_relative_paths_stay_with_clone_when_working_directory_changes(tmp_path, monkeypatch):
    import studio.settings as config_module

    clone, other = tmp_path / "clone with spaces", tmp_path / "other"
    clone.mkdir()
    other.mkdir()
    monkeypatch.setattr(config_module, "ROOT", clone)
    monkeypatch.chdir(other)
    cfg = Settings(_env_file=None, data_dir=Path("data"), piper_model=Path("data/models/voice.onnx"))
    cfg.prepare()
    assert cfg.data_dir == clone / "data"
    assert cfg.piper_model == clone / "data/models/voice.onnx"
    assert not (other / "data").exists()
