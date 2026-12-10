"""Speech to text for meeting recordings with Genius-Tree Pruksa v2.0 (ONNX Runtime CPU).

Silero VAD cuts the audio at pauses into pieces of at most 28 s and each piece is transcribed
with FastConformer-RNNT INT8 (80-mel with per-feature mean/std normalization). A piece caught in
a decoder loop falls back to 1 symbol per frame to stop runaway repeats.

Both models live outside the repo, in config.asr_model_dir(). Install them with:

    uv run --directory backend python -m app.asr install            # download from Hugging Face
    uv run --directory backend python -m app.asr install --from DIR # copy a downloaded folder

Silero VAD (2 MB) is copied from DIR/silero-vad if present, otherwise downloaded from Hugging Face.
"""

from __future__ import annotations

import argparse
import functools
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import config, diarize, ocr

MODEL_REPO = "geniustree/pruksa"
MODEL_REVISION = "b993ee5f0a51200d845a1b746515d6d591285433"
MODEL_FILES = {
    "onnx_int8/encoder_int8.onnx": (
        "7efe8858320501f5e10302bc668a864757cbbbefee042911b9530112b3cea0ba"
    ),
    "onnx_int8/decoder_joint_int8.onnx": (
        "e630465b493d3d8f450b46216bacc35e6ac09e5e557d9aa2547af85244d53599"
    ),
    "onnx_int8/tokens.txt": "4db0575d9abb9b053b4c1c4211865968e90c694fa4dfd9c21f0626d55b1dc94d",
}
MODEL_NAME = "pruksa-v2-offline-int8"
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
MIN_AUDIO_SEC = 0.5
PAD_SEC = 0.2
N_FFT, WIN_LEN, HOP_LEN, N_MELS = 512, 400, 160, 80
LOOP_RE = re.compile(r"(.{1,8}?)\1{4,}")  # a 1-8 character unit repeated 5+ times


class AsrUnavailable(RuntimeError):
    """The model files or onnxruntime are not installed."""


_engine_lock = threading.Lock()
_engine: _PruksaEngine | None = None
_run_lock = threading.Lock()
_running: dict[str, tuple[int, int]] = {}  # meeting id -> (pieces done, pieces total)


def model_ready(model_dir: Path | None = None) -> bool:
    root = model_dir or config.asr_model_dir()
    asr_ok = all((root / name).is_file() for name in MODEL_FILES)
    return asr_ok and all((root / VAD_SUBDIR / name).is_file() for name in VAD_FILES)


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


# ---------- Pruksa v2.0 ----------


@functools.lru_cache(maxsize=1)
def _mel_filters(n_fft: int = N_FFT, n_mels: int = N_MELS, fmax: float = 8000.0) -> Any:
    """Slaney mel filterbank matching NeMo's 80-dim log-mel preprocessor."""
    import numpy as np

    def hz_to_mel(f: Any) -> Any:
        f = np.asanyarray(f, dtype=np.float64)
        lin = f / (200.0 / 3)
        log = 15.0 + np.log(np.maximum(f, 1e-10) / 1000.0) / (np.log(6.4) / 27.0)
        return np.where(f >= 1000.0, log, lin)

    def mel_to_hz(m: Any) -> Any:
        m = np.asanyarray(m, dtype=np.float64)
        lin = (200.0 / 3) * m
        log = 1000.0 * np.exp((np.log(6.4) / 27.0) * (m - 15.0))
        return np.where(m >= 15.0, log, lin)

    fft_freqs = np.linspace(0, SR / 2, n_fft // 2 + 1)
    mel_pts = mel_to_hz(np.linspace(hz_to_mel(0.0), hz_to_mel(fmax), n_mels + 2))
    fdiff = np.diff(mel_pts)
    ramps = mel_pts[:, None] - fft_freqs[None, :]
    weights = np.zeros((n_mels, len(fft_freqs)), dtype=np.float64)
    for i in range(n_mels):
        weights[i] = np.maximum(0, np.minimum(-ramps[i] / fdiff[i], ramps[i + 2] / fdiff[i + 1]))
    weights *= (2.0 / (mel_pts[2 : n_mels + 2] - mel_pts[:n_mels]))[:, None]
    return weights.astype(np.float32)


def _log_mel(audio: Any) -> Any:
    """Compute normalized 80-dim log-mel features [80, T] for Pruksa v2.0 offline."""
    import numpy as np

    arr = np.asarray(audio, dtype=np.float32)
    x = np.concatenate([arr[:1], arr[1:] - 0.97 * arr[:-1]]).astype(np.float32)
    x = np.pad(x, N_FFT // 2)
    win = np.hanning(WIN_LEN).astype(np.float32)
    left = (N_FFT - WIN_LEN) // 2
    win = np.pad(win, (left, N_FFT - WIN_LEN - left))
    frames = 1 + (len(x) - N_FFT) // HOP_LEN
    idx = np.arange(N_FFT)[None, :] + HOP_LEN * np.arange(frames)[:, None]
    spec = np.abs(np.fft.rfft(x[idx] * win, axis=1)) ** 2
    mel = np.log(_mel_filters() @ spec.T + 2.0**-24).astype(np.float32)
    mean = mel.mean(axis=1, keepdims=True)
    std = mel.std(axis=1, ddof=1 if mel.shape[1] > 1 else 0, keepdims=True) + 1e-5
    return ((mel - mean) / std).astype(np.float32)


def _decode_tokens(tokens: list[str], ids: list[int]) -> str:
    """Join SentencePiece tokens and replace word-boundary markers with spaces."""
    return "".join(tokens[idx] for idx in ids).replace("\u2581", " ").strip()


def _ort_session(ort: Any, path: Path) -> Any:
    so = ort.SessionOptions()
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.inter_op_num_threads = 1
    so.add_session_config_entry("session.intra_op.allow_spinning", "0")
    so.add_session_config_entry("session.set_denormal_as_zero", "1")
    so.log_severity_level = 3
    return ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])


class _PruksaEngine:
    """Self-contained ONNX Runtime CPU runner for Genius-Tree Pruksa v2.0 (Offline INT8)."""

    def __init__(self, root: Path, ort: Any) -> None:
        tok_path = root / "onnx_int8" / "tokens.txt"
        self.tokens = [
            line.rsplit(" ", 1)[0]
            for line in tok_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.blank = len(self.tokens) - 1
        if self.blank < 0 or self.tokens[self.blank] != "<blk>":
            raise AsrUnavailable(f"Invalid Pruksa tokens.txt in {tok_path}")

        self.enc = _ort_session(ort, root / "onnx_int8" / "encoder_int8.onnx")
        self.dec = _ort_session(ort, root / "onnx_int8" / "decoder_joint_int8.onnx")

    def generate(self, piece: Any, conservative: bool = False) -> str:
        import numpy as np

        arr = np.asarray(piece, np.float32)
        min_samples = int(MIN_AUDIO_SEC * SR)
        if arr.size < min_samples:
            arr = np.pad(arr, (0, min_samples - arr.size), mode="constant")

        feats = _log_mel(arr)[None]
        enc_out, enc_lens = self.enc.run(
            None, {"audio_signal": feats, "length": np.array([feats.shape[2]], np.int64)}
        )

        h = np.zeros((2, 1, 640), np.float32)
        c = np.zeros((2, 1, 640), np.float32)
        last = self.blank
        out: list[int] = []
        max_symbols = 1 if conservative else 5
        for t in range(int(enc_lens[0])):
            enc_t = enc_out[:, :, t : t + 1]
            for _ in range(max_symbols):
                res = self.dec.run(
                    None,
                    {
                        "encoder_outputs": enc_t,
                        "targets": np.array([[last]], np.int32),
                        "target_length": np.array([1], np.int32),
                        "input_states_1": h,
                        "input_states_2": c,
                    },
                )
                k = int(np.argmax(res[0].reshape(-1)))
                if k == self.blank:
                    break
                out.append(k)
                last = k
                h, c = res[2], res[3]
        return _decode_tokens(self.tokens, out)


def _load_engine() -> _PruksaEngine:
    global _engine
    with _engine_lock:
        if _engine is None:
            root = config.asr_model_dir()
            if not model_ready(root):
                raise AsrUnavailable(f"ASR model not installed in {root}")
            try:
                import onnxruntime as ort
            except ImportError as exc:
                raise AsrUnavailable("onnxruntime is not installed") from exc
            _engine = _PruksaEngine(root, ort)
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

    `generate(piece, retry)` decodes a piece; retry=True caps symbols/frame when a loop is detected.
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
        "install", help="install the pinned Pruksa v2.0 and Silero VAD models"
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
