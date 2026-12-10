"""Slide OCR with OpenThai2.1-OCR-Text (Apache-2.0) on CPU through ONNX Runtime.

The model and its runtime package live outside the repo, in config.ocr_model_dir().
Install them (files pinned to v2.1.4, checked against SHA-256) with:

    uv run --directory backend python -m app.ocr install            # download from Hugging Face
    uv run --directory backend python -m app.ocr install --from DIR # copy a downloaded folder
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import config

MODEL_REPO = "iapp/OpenThai2.1-OCR-Text-20261118"
MODEL_REVISION = "v2.1.4"
MODEL_FILES = {
    "config.json": "f5a38f5677784b10d4abcc2ad8a8b044826a8211bc51213b38c889ad792b417a",
    "det.onnx": "193bab7a04fca699a6c82e6abb5b81bdb28177f0abd4062552b04908dafb19f8",
    "det.yml": "3ac018be6f97499a08faa3bbdeb33640968d9307f6736d152902747a9f259593",
    "rec.onnx": "82ec89533346faadcb30df96703dad2dd7521de65709e60d83fd9745b8968124",
    "rec2.onnx": "6ec0f96f5ade665fc7eb33a9800ed055bc220870cbf963cf97c4750e64cd27ce",
    "rec_dict.txt": "259ef2636cec0eeae225ae9fd9a63fa9305285650c22d7ec34fe8a82b24c2f1a",
    "NOTICE": "4c0e4f27877836de51e29aec3918b6c743c3028cd4163b6661fd540336db32b3",
    "runtime/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "runtime/line_engine.py": "6bbd83c590e66445a6844f69ed3029be98e3be0fd1fcc01e2147ace28748d54a",
    "runtime/thai_norm.py": "53a03ac139fb0de3e7aec0f5b8ab69b0b519fb5e636f7c1de09cb357b023344a",
}
# Screen text is small (~17 px on a 1920 frame); reading at 1.5x restores Thai lower vowels
# and "%" at the same speed (spike 2026-11-23).
UPSCALE = 1.5
RUNTIME_PACKAGE = "openthai_ocr_runtime"

TYPHOON_URL = (
    os.environ.get("HOMEBASE_LMSTUDIO_URL", "").strip()
    or os.environ.get("PLAINMARK_LMSTUDIO_URL", "").strip()
    or "http://127.0.0.1:1234/v1/chat/completions"
)
TYPHOON_MODEL = (
    os.environ.get("HOMEBASE_TYPHOON_OCR_MODEL", "").strip()
    or os.environ.get("PLAINMARK_TYPHOON_OCR_MODEL", "").strip()
    or "typhoon-ocr2-2b"
)
TYPHOON_MIN_LONG_SIDE = 1600
TYPHOON_MAX_TOKENS = 8192
TYPHOON_PROMPT = (
    "- Extract layout information from the provided PDF image.\n"
    "- For each layout element, output its bbox, category, and the text content within the bbox.\n"
    "- Bbox format: [x1, y1, x2, y2].\n"
    "- Allowed layout categories: ['header', 'title', 'text', 'figure', 'table', 'formula', "
    "'figure_caption', 'table_caption', 'formula_caption', 'figure_footnote', "
    "'table_footnote', 'page_footnote', 'footer'].\n"
    "- Text extraction and formatting:\n"
    "  1) For 'figure', the text field must be an empty string.\n"
    "  2) For 'formula', format text as LaTeX.\n"
    "  3) For 'table', format text as HTML.\n"
    "  4) For all other categories (e.g., text, title), format text as Markdown.\n"
    "- The output text must be exactly the original text from the image, "
    "with no translation or rewriting.\n"
    "- Sort all layout elements in human reading order.\n"
    "- Final output must be a single JSON object."
)


class OcrUnavailable(RuntimeError):
    """The model files or the OCR dependencies (opencv, pyclipper) are not installed."""


_lock = threading.Lock()
_engine: Any = None


def model_ready(model_dir: Path | None = None) -> bool:
    root = model_dir or config.ocr_model_dir()
    return all((root / name).is_file() for name in MODEL_FILES)


def _load_engine(model_dir: Path) -> Any:
    if not model_ready(model_dir):
        raise OcrUnavailable(f"OCR model not installed in {model_dir}")
    try:
        import cv2  # noqa: F401
        import pyclipper  # noqa: F401
    except ImportError as exc:
        missing = "OCR dependencies missing (opencv-python-headless, pyclipper)"
        raise OcrUnavailable(missing) from exc
    # The runtime uses a relative import, so load it as a package under a unique name.
    if RUNTIME_PACKAGE not in sys.modules:
        init = model_dir / "runtime" / "__init__.py"
        spec = importlib.util.spec_from_file_location(
            RUNTIME_PACKAGE, init, submodule_search_locations=[str(init.parent)]
        )
        if spec is None or spec.loader is None:
            raise OcrUnavailable("OCR runtime package cannot be loaded")
        package = importlib.util.module_from_spec(spec)
        sys.modules[RUNTIME_PACKAGE] = package
        spec.loader.exec_module(package)
    line_engine = importlib.import_module(f"{RUNTIME_PACKAGE}.line_engine")
    return line_engine.LineOCR(str(model_dir), threads=2)


def read_png(data: bytes) -> str:
    """Return the text of an image in reading order, one line per row."""
    global _engine
    with _lock:
        if _engine is None:
            _engine = _load_engine(config.ocr_model_dir())
        import cv2
        import numpy as np

        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Cannot decode image")
        img = cv2.resize(img, None, fx=UPSCALE, fy=UPSCALE, interpolation=cv2.INTER_CUBIC)
        return str(_engine.read(img)["text"]).strip()


def elements_text(raw: str) -> str:
    """Extract reading-order text from Typhoon OCR 2 doc2json output (skipping figures)."""
    body = raw.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", body, re.S)
    if m:
        body = m.group(1).strip()
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return raw.strip()
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [data])
    if not isinstance(data, list):
        return raw.strip()
    parts = [
        str(e.get("text") or "")
        for e in data
        if isinstance(e, dict) and e.get("category") != "figure"
    ]
    return "\n".join(p for p in parts if p).strip()


def read_png_detailed(
    data: bytes,
    *,
    url: str | None = None,
    model: str | None = None,
    timeout: int = 300,
) -> str:
    """Read an image via Typhoon OCR 2 (2B) served by local LM Studio."""
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise OcrUnavailable(
            "OCR dependencies missing (opencv-python-headless, numpy)"
        ) from exc

    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Cannot decode image")
    h, w = img.shape[:2]
    long_side = max(h, w)
    if long_side < TYPHOON_MIN_LONG_SIDE:
        scale = TYPHOON_MIN_LONG_SIDE / long_side
        img = cv2.resize(
            img,
            (round(w * scale), round(h * scale)),
            interpolation=cv2.INTER_LANCZOS4,
        )
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("Cannot encode image")
    b64 = base64.b64encode(buf.tobytes()).decode()

    target_url = url or TYPHOON_URL
    target_model = model or TYPHOON_MODEL
    body = {
        "model": target_model,
        "temperature": 0,
        "max_tokens": TYPHOON_MAX_TOKENS,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    {"type": "text", "text": TYPHOON_PROMPT},
                ],
            }
        ],
    }
    req = urllib.request.Request(
        target_url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace").strip()
        raise OcrUnavailable(f"LM Studio HTTP {exc.code}: {detail or exc.reason}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OcrUnavailable(
            f"LM Studio is not running or {target_model} is not loaded"
        ) from exc

    try:
        raw = str(payload["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Unexpected response from LM Studio") from exc
    return elements_text(raw).strip()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install(
    target: Path,
    source: Path | None = None,
    *,
    files: dict[str, str] = MODEL_FILES,
    repo: str = MODEL_REPO,
    revision: str = MODEL_REVISION,
) -> list[str]:
    """Copy or download every pinned file into target; refuse any file whose hash differs.

    Other local models (app.diarize) reuse this with their own pinned files.
    """
    target.mkdir(parents=True, exist_ok=True)
    installed: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, expected in files.items():
            staged = Path(tmp) / name
            staged.parent.mkdir(parents=True, exist_ok=True)
            if source is not None:
                shutil.copyfile(source / name, staged)
            else:
                url = f"https://huggingface.co/{repo}/resolve/{revision}/{name}"
                with urllib.request.urlopen(url, timeout=120) as resp, staged.open("wb") as out:
                    shutil.copyfileobj(resp, out)
            actual = _sha256(staged)
            if actual != expected:
                raise ValueError(f"Checksum mismatch for {name}: {actual}")
        for name in files:
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(Path(tmp) / name), dest)
            installed.append(name)
    return installed


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m app.ocr")
    sub = ap.add_subparsers(dest="cmd", required=True)
    inst = sub.add_parser("install", help="install the pinned OpenThai OCR model")
    inst.add_argument("--from", dest="source", type=Path, default=None)
    sub.add_parser("status", help="show where the model is and whether it is ready")
    args = ap.parse_args()

    target = config.ocr_model_dir()
    if args.cmd == "install":
        files = install(target, args.source)
        print(f"Installed {len(files)} files into {target}")
    else:
        print(f"{target} ready={model_ready(target)}")


if __name__ == "__main__":
    main()
