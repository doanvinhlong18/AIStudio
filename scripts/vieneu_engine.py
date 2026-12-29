"""Pinned, project-local VieNeu runtime shared by auditions and production."""

import hashlib
import importlib.metadata
import json
import os
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".runtime/vieneu"
MODEL_REPO = "pnnbao-ump/VieNeu-TTS-v3-Turbo"
CODEC_REPO = "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX"


def manifest():
    return json.loads((ROOT / "models/dialogue-voices.json").read_text(encoding="utf-8"))


def configure_cache(online=False):
    os.environ.update(
        HF_HOME=str(CACHE / "hf-cache"),
        HF_HUB_CACHE=str(CACHE / "hf-cache/hub"),
        HF_HUB_DISABLE_TELEMETRY="1",
        HF_HUB_DISABLE_XET="1",
        HF_HUB_OFFLINE="0" if online else "1",
        NUMBA_CACHE_DIR=str(CACHE / "numba-cache"),
        MPLCONFIGDIR=str(CACHE / "matplotlib"),
    )


def prepare_models():
    # Upstream looks up `main` for the codec. Pin that ref only in our owned cache.
    configure_cache(online=True)
    from huggingface_hub import snapshot_download

    spec = manifest()
    refs = []
    for repo, revision, patterns in (
        (MODEL_REPO, spec["model_revision"], ["config.json", "denoiser.onnx", "onnx_update/*"]),
        (
            CODEC_REPO,
            spec["codec_revision"],
            [
                "moss_audio_tokenizer_decode_full.onnx",
                "moss_audio_tokenizer_decode_shared.data",
                "moss_audio_tokenizer_decode_step.onnx",
                "codec_browser_onnx_meta.json",
                "moss_audio_tokenizer_encode.onnx",
                "moss_audio_tokenizer_encode.data",
            ],
        ),
    ):
        snapshot_download(repo, revision=revision, allow_patterns=patterns)
        refs.append((CACHE / "hf-cache/hub" / ("models--" + repo.replace("/", "--")) / "refs/main", revision))
    for path, revision in refs:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"main.{uuid.uuid4().hex}.partial")
        partial.write_text(revision, encoding="utf-8")
        partial.replace(path)


def provenance():
    import vieneu

    spec = manifest()
    if importlib.metadata.version("vieneu") != spec["package_version"]:
        raise ValueError("Sai phiên bản VieNeu; chạy scripts/setup_vieneu.py")
    revisions = {}
    for repo, expected in ((MODEL_REPO, spec["model_revision"]), (CODEC_REPO, spec["codec_revision"])):
        ref = CACHE / "hf-cache/hub" / ("models--" + repo.replace("/", "--")) / "refs/main"
        if not ref.is_file() or ref.read_text(encoding="utf-8").strip() != expected:
            raise ValueError("Model/codec khác phiên bản đã khóa; chạy scripts/setup_vieneu.py")
        revisions[repo] = expected
    presets = Path(vieneu.__file__).parent / "assets/voices_v3_turbo.json"
    if hashlib.sha256(presets.read_bytes()).hexdigest() != spec["preset_sha256"]:
        raise ValueError("Danh mục preset khác phiên bản đã khóa; cài lại VieNeu")
    return {
        "engine": "VieNeu-TTS v3 Turbo",
        "package_version": spec["package_version"],
        "backend": "onnx",
        "precision": "fp32",
        "sample_rate": 48000,
        "model_revisions": revisions,
        "preset_sha256": spec["preset_sha256"],
    }


def load_engine():
    configure_cache()
    identity = provenance()
    from vieneu import Vieneu

    return Vieneu(mode="v3turbo", backend="onnx", device="cpu", precision="fp32", threads=4), identity
