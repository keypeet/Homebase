"""Speech to text for meeting recordings with VISAI OpenSpeech Normal (ONNX Runtime CPU).

Silero VAD cuts the audio at pauses into pieces of at most 28 s and each piece is transcribed
with FastConformer + greedy attention decoder (Thai prompt, itn/pnc off). A piece caught in a
decoder loop falls back to the encoder's CTC head, which never loops.

Both models live outside the repo, in config.asr_model_dir(). Install them with:

    uv run --directory backend python -m app.asr install            # download from Hugging Face
    uv run --directory backend python -m app.asr install --from DIR # copy a downloaded folder

Silero VAD (2 MB) is copied from DIR/silero-vad if present, otherwise downloaded from Hugging Face.
"""

from __future__ import annotations

import argparse
import json
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import config, diarize, ocr

MODEL_REPO = "VISAI-AI/visai-openspeech-offline-flash-preview"
MODEL_REVISION = "4c049bb13b5a85accd25cfb3bef8c29aa7a926a8"
MODEL_FILES = {
    "spec.json": "dbffe1b3eb828259fae4aa581bc51bb5b897a01f63eadbfc13a003c4f6c802f2",
    "tokenizer.model": "09932f3fff6cd869cc91de5bfb4f76599bff373e22bc1d26fe334a21dba3775f",
    "encoder5.fp32.onnx": "1968147fc2b1bb89e7d4e1cb6fed236a36dcccde36814104a5ec8277911fd514",
    "cross_kv3.fp32.onnx": "2be9d200a3e34daefee02a29148dabb9ea10e6fd6745de46437e091c75b5492d",
    "dec_prefill_argmax.fp32.onnx": (
        "0420efd089d82154f7ee304c006d199d310b9d1dd3225d09f13ada5cf3d6773f"
    ),
    "dec_lean_argmax.fp32.onnx": (
        "542b4344a4188ccee95c28aeefd9d387295eeede4bcad4382eb52173664b1df3"
    ),
}
MODEL_NAME = "visai-openspeech-offline-normal"
VAD_REPO = "onnx-community/silero-vad"
VAD_REVISION = "e71cae966052b992a7eca6b17738916ce0eca4ec"
VAD_FILES = {"onnx/model.onnx": "a4a068cd6cf1ea8355b84327595838ca748ec29a25bc91fc82e6c299ccdc5808"}
VAD_SUBDIR = "silero-vad"

SR = diarize.SR
VAD_WIN, VAD_CTX = 512, 64  # 32 ms frames at 16 kHz, with 64 samples of left context
VAD_THRESHOLD = 0.5
MIN_SILENCE_SEC = 0.7
MAX_PIECE_SEC = 28.0
MIN_SPEECH_SEC = 0.3
PAD_SEC = 0.2
MAX_NEW_TOKENS = 448
LOOP_RE = re.compile(r"(.{1,8}?)\1{4,}")  # a 1-8 character unit repeated 5+ times


class AsrUnavailable(RuntimeError):
    """The model files, onnxruntime, or sentencepiece are not installed."""


_engine_lock = threading.Lock()
_engine: _VisaiEngine | None = None
_run_lock = threading.Lock()
_running: dict[str, tuple[int, int]] = {}  # meeting id -> (pieces done, pieces total)


def model_ready(model_dir: Path | None = None) -> bool:
    root = model_dir or config.asr_model_dir()
    visai = all((root / name).is_file() for name in MODEL_FILES)
    return visai and all((root / VAD_SUBDIR / name).is_file() for name in VAD_FILES)


def install(target: Path, source: Path | None = None) -> list[str]:
    files = ocr.install(target, source, files=MODEL_FILES, repo=MODEL_REPO, revision=MODEL_REVISION)
    vad_source = (
        source / VAD_SUBDIR
        if source is not None
        and all((source / VAD_SUBDIR / name).is_file() for name in VAD_FILES)
        else None
    )
    files += ocr.install(
        target / VAD_SUBDIR, vad_source, files=VAD_FILES, repo=VAD_REPO, revision=VAD_REVISION
    )
    return files


# ---------- VAD ----------


def speech_probs(audio: Any, run: Callable[[dict], list] | None = None) -> Any:
    """Silero speech probability per 32 ms frame."""
    import numpy as np

    if run is None:
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise AsrUnavailable("onnxruntime is not installed") from exc
        path = config.asr_model_dir() / VAD_SUBDIR / "onnx" / "model.onnx"
        session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        run = lambda feed: session.run(None, feed)  # noqa: E731
    state = np.zeros((2, 1, 128), np.float32)
    context = np.zeros((1, VAD_CTX), np.float32)
    sr = np.array(SR, np.int64)
    probs = []
    for start in range(0, len(audio) - VAD_WIN + 1, VAD_WIN):
        x = np.concatenate([context, audio[None, start : start + VAD_WIN]], axis=1)
        out, state = run({"input": x.astype(np.float32), "state": state, "sr": sr})
        context = x[:, -VAD_CTX:]
        probs.append(float(out[0][0]))
    return np.array(probs, np.float32)


def speech_pieces(probs: Any, n_samples: int) -> list[tuple[int, int]]:
    """Sample spans of speech, joined across pauses shorter than MIN_SILENCE_SEC.

    No span is longer than MAX_PIECE_SEC; a stretch with no pause long enough is cut evenly.
    """
    import numpy as np

    spans: list[list[int]] = []
    for i in np.flatnonzero(probs >= VAD_THRESHOLD):
        if spans and spans[-1][1] == i:
            spans[-1][1] = i + 1
        else:
            spans.append([int(i), int(i) + 1])
    gap = int(MIN_SILENCE_SEC * SR / VAD_WIN)
    merged: list[list[int]] = []
    for a, b in spans:
        fits = (b - merged[-1][0]) * VAD_WIN <= MAX_PIECE_SEC * SR if merged else False
        if merged and a - merged[-1][1] < gap and fits:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    pad = int(PAD_SEC * SR)
    pieces: list[tuple[int, int]] = []
    for a, b in merged:
        if (b - a) * VAD_WIN < MIN_SPEECH_SEC * SR:
            continue
        s, e = max(0, a * VAD_WIN - pad), min(n_samples, b * VAD_WIN + pad)
        n = int(np.ceil((e - s) / (MAX_PIECE_SEC * SR)))
        step = (e - s) / n
        pieces += [(int(s + k * step), int(s + (k + 1) * step)) for k in range(n)]
    return pieces


# ---------- VISAI OpenSpeech ----------


def _filter_token_ids(ids: Any, text0: int) -> list[int]:
    """Keep byte-fallback (256..511) and text pieces (>= text0), dropping specials/timestamps."""
    return [int(i) for i in ids if int(i) >= 256 and not (512 <= int(i) < text0)]


def _ctc_collapse(ids: Any, blank: int = 0) -> list[int]:
    """Collapse consecutive duplicate CTC ids and remove blanks."""
    out: list[int] = []
    prev = blank
    for raw in ids:
        idx = int(raw)
        if idx != blank and idx != prev:
            out.append(idx)
        prev = idx
    return out


def _ort_session(ort: Any, path: Path) -> Any:
    so = ort.SessionOptions()
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.inter_op_num_threads = 1
    so.add_session_config_entry("session.intra_op.allow_spinning", "0")
    so.add_session_config_entry("session.set_denormal_as_zero", "1")
    so.log_severity_level = 3
    return ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])


class _VisaiEngine:
    """Self-contained ONNX Runtime CPU runner for VISAI OpenSpeech Normal."""

    def __init__(self, root: Path, ort: Any, spm: Any) -> None:
        spec = json.loads((root / "spec.json").read_text(encoding="utf-8"))
        dec = spec["decoder"]
        vocab = spec["vocab"]
        ids = vocab["ids"]

        self.n_layers = int(dec["n_layers"])
        self.max_prompt_pos = int(dec["max_prompt_pos"])
        self.max_text_pos = int(dec["max_text_pos"])
        self.max_new = min(MAX_NEW_TOKENS, self.max_text_pos)
        self.text0 = int(vocab["text0"])
        self.blank = int(vocab["blank"])
        self.eot = int(vocab["eot"])
        self.prompt = [
            int(ids[tok])
            for tok in (
                "<|sot|>",
                "<|th|>",
                "<|transcribe|>",
                "<|noitn|>",
                "<|nopnc|>",
                "<|notimestamps|>",
                "<|nospeakerchange|>",
            )
        ]

        self.sp = spm.SentencePieceProcessor(model_file=str(root / vocab["tokenizer"]))
        self.enc = _ort_session(ort, root / "encoder5.fp32.onnx")
        self.cross = _ort_session(ort, root / "cross_kv3.fp32.onnx")
        self.prefill = _ort_session(ort, root / "dec_prefill_argmax.fp32.onnx")
        self.step = _ort_session(ort, root / "dec_lean_argmax.fp32.onnx")

        self._cross_names = [o.name for o in self.cross.get_outputs()]
        self._prefill_names = [o.name for o in self.prefill.get_outputs()]
        self._step_names = [o.name for o in self.step.get_outputs()]

    def _decode(self, ids: Any) -> str:
        return str(self.sp.decode(_filter_token_ids(ids, self.text0)))

    def generate(self, piece: Any, ctc_fallback: bool = False) -> str:
        import numpy as np

        audio = np.asarray(piece, np.float32)[None, :]
        audio_lens = np.array([audio.shape[1]], np.int64)
        enc, enc_lens, ctc = self.enc.run(None, {"audio": audio, "audio_lens": audio_lens})
        if ctc_fallback:
            return self._decode(_ctc_collapse(ctc[0, : int(enc_lens[0])], self.blank))

        cross_outs = self.cross.run(None, {"enc": enc, "enc_lens": enc_lens})
        cross_map = dict(zip(self._cross_names, cross_outs, strict=True))

        prompt_arr = np.array([self.prompt], np.int64)
        prefill_outs = self.prefill.run(None, {"tokens": prompt_arr, **cross_map})
        prefill_map = dict(zip(self._prefill_names, prefill_outs, strict=True))

        next_id = int(prefill_map["next_ids"][0])
        past = {
            f"past_{kv}{layer}": prefill_map[f"present_{kv}{layer}"]
            for kv in ("k", "v")
            for layer in range(self.n_layers)
        }

        tokens: list[int] = []
        for step_idx in range(self.max_new):
            tokens.append(next_id)
            if next_id == self.eot or len(tokens) >= self.max_new:
                break
            pos = min(
                self.max_prompt_pos + step_idx,
                self.max_prompt_pos + self.max_text_pos - 1,
            )
            feed = {
                "tokens": np.array([[next_id]], np.int64),
                "pos": np.array([pos], np.int64),
                **cross_map,
                **past,
            }
            outs = self.step.run(None, feed)
            out_map = dict(zip(self._step_names, outs, strict=True))
            next_id = int(out_map["next_ids"][0])
            past = {
                f"past_{kv}{layer}": out_map[f"present_{kv}{layer}"]
                for kv in ("k", "v")
                for layer in range(self.n_layers)
            }
        return self._decode(tokens)


def _load_engine() -> _VisaiEngine:
    global _engine
    with _engine_lock:
        if _engine is None:
            root = config.asr_model_dir()
            if not model_ready(root):
                raise AsrUnavailable(f"ASR model not installed in {root}")
            try:
                import onnxruntime as ort
                import sentencepiece as spm
            except ImportError as exc:
                raise AsrUnavailable("onnxruntime or sentencepiece is not installed") from exc
            _engine = _VisaiEngine(root, ort, spm)
        return _engine


def _stamp(sec: float) -> str:
    sec = int(sec)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def transcribe(
    audio: Any,
    pieces: list[tuple[int, int]],
    generate: Callable[[Any, bool], str],
    progress: Callable[[int, int], None] | None = None,
) -> list[dict]:
    """One transcript segment per speech piece that produced text.

    `generate(piece, retry)` decodes a piece; retry=True falls back to CTC when a loop is detected.
    """
    segments: list[dict] = []
    for i, (s, e) in enumerate(pieces):
        text = generate(audio[s:e], False).strip()
        if LOOP_RE.search(text):
            text = LOOP_RE.sub(r"\1", generate(audio[s:e], True).strip())
        if text:
            start, end = round(s / SR, 2), round(e / SR, 2)
            segments.append(
                {
                    "id": f"asr-{len(segments) + 1}",
                    "start": start,
                    "end": end,
                    "timestamp": _stamp(start),
                    "text": text,
                }
            )
        if progress:
            progress(i + 1, len(pieces))
    return segments


def transcribe_video(
    video: Path, audio_track: int = 0, progress: Callable[[int, int], None] | None = None
) -> dict:
    """Run the whole pipeline on a video file; the result is what asr.json stores."""
    started = time.perf_counter()
    tracks = diarize.count_audio_tracks(video)
    if audio_track >= tracks:
        raise ValueError(f"Audio track {audio_track + 1} not found ({tracks} tracks)")
    engine = _load_engine()
    audio = diarize.load_audio(video, audio_track)
    pieces = speech_pieces(speech_probs(audio), len(audio))
    segments = transcribe(audio, pieces, engine.generate, progress)
    duration = len(audio) / SR
    elapsed = time.perf_counter() - started
    return {
        "status": "done",
        "model": f"{MODEL_NAME}@{MODEL_REVISION[:8]}",
        "device": "CPU",
        "audioTrack": audio_track + 1,
        "durationSec": round(duration, 1),
        "elapsedSec": round(elapsed, 1),
        "rtf": round(elapsed / duration, 3) if duration else 0.0,
        "pieces": len(pieces),
        "segments": segments,
    }


# ---------- one run at a time ----------


def try_start(meeting_id: str) -> bool:
    with _run_lock:
        if _running:
            return False
        _running[meeting_id] = (0, 0)
        return True


def set_progress(meeting_id: str, done: int, total: int) -> None:
    with _run_lock:
        if meeting_id in _running:
            _running[meeting_id] = (done, total)


def progress(meeting_id: str) -> tuple[int, int] | None:
    with _run_lock:
        return _running.get(meeting_id)


def finish(meeting_id: str) -> None:
    with _run_lock:
        _running.pop(meeting_id, None)


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m app.asr")
    sub = ap.add_subparsers(dest="cmd", required=True)
    inst = sub.add_parser(
        "install", help="install the pinned VISAI OpenSpeech and Silero VAD models"
    )
    inst.add_argument("--from", dest="source", type=Path, default=None)
    sub.add_parser("status", help="show where the models are and whether they are ready")
    args = ap.parse_args()

    target = config.asr_model_dir()
    if args.cmd == "install":
        files = install(target, args.source)
        print(f"Installed {len(files)} files into {target}")
    else:
        print(f"{target} ready={model_ready(target)}")


if __name__ == "__main__":
    main()
