"""Runtime paths and configuration for Homebase."""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_PORT = 4985
DEFAULT_MODELS_ROOT = Path("C:/dev/models")


def _env(primary: str, fallback: str, default: str = "") -> str:
    return os.environ.get(primary, "").strip() or os.environ.get(fallback, "").strip() or default


def default_data_root() -> Path:
    """Default workspace data folder outside OneDrive (C:\\Users\\<user>\\HomebaseData)."""
    env_dir = _env("HOMEBASE_DATA_DIR", "PLAINMARK_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    homebase_dir = (Path.home() / "HomebaseData").resolve()
    legacy_v2_dir = (Path.home() / "PlainMarkData").resolve()
    if not homebase_dir.exists() and legacy_v2_dir.is_dir():
        return legacy_v2_dir
    return homebase_dir


def _model_dir(env_var: str, fallback_env_var: str, name: str) -> Path:
    env_dir = _env(env_var, fallback_env_var)
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    shared = os.environ.get("LOCAL_AI_MODELS", "").strip()
    if shared:
        return (Path(shared).expanduser() / name).resolve()
    if DEFAULT_MODELS_ROOT.is_dir():
        return (DEFAULT_MODELS_ROOT / name).resolve()
    base = os.environ.get("LOCALAPPDATA", "").strip()
    root = Path(base) / "Homebase" if base else Path.home() / ".homebase"
    return (root / "models" / name).resolve()


def ocr_model_dir() -> Path:
    """OpenThai OCR model + runtime, kept outside the repo (installed by `python -m app.ocr`)."""
    return _model_dir("HOMEBASE_OCR_MODEL_DIR", "PLAINMARK_OCR_MODEL_DIR", "openthai-ocr-text")


def diarize_model_dir() -> Path:
    """Nemotron 3 Diarization ONNX, kept outside the repo (installed by `python -m app.diarize`)."""
    return _model_dir(
        "HOMEBASE_DIARIZE_MODEL_DIR",
        "PLAINMARK_DIARIZE_MODEL_DIR",
        "nemotron3-diarization",
    )


def voiceprint_model_dir() -> Path:
    """WeSpeaker embedding ONNX, kept outside the repo (installed by `python -m app.voiceprint`)."""
    return _model_dir(
        "HOMEBASE_VOICEPRINT_MODEL_DIR",
        "PLAINMARK_VOICEPRINT_MODEL_DIR",
        "wespeaker-resnet34",
    )


def asr_model_dir() -> Path:
    """Pruksa v2.0 ONNX INT8 + Silero VAD, kept outside the repo (`python -m app.asr`)."""
    return _model_dir("HOMEBASE_ASR_MODEL_DIR", "PLAINMARK_ASR_MODEL_DIR", "pruksa-v2")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def dist_dir() -> Path:
    return repo_root() / "dist"


def server_port() -> int:
    raw = _env("HOMEBASE_PORT", "PLAINMARK_PORT", str(DEFAULT_PORT))
    try:
        port = int(raw)
        if 1024 <= port <= 65535:
            return port
    except ValueError:
        pass
    return DEFAULT_PORT
