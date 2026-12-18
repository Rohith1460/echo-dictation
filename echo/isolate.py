"""Voice isolation: keep the enrolled speaker, drop noise, music and other voices.

1. Denoiser (GTCRN, via sherpa-onnx): removes stationary and non-stationary noise.
2. Separation (Conv-TasNet from torchaudio, 8 kHz, two sources): splits overlapping voices and keeps the
   one that sounds like the enrolled owner. Needs the enrolment and the downloaded weights.
3. Voice gate (speaker embedding): speech stretches that do not sound like the owner (another person,
   a song's singer) are silenced before recognition."""
from __future__ import annotations
import threading
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models" / "audio"
SEPARATOR = MODELS / "separator.onnx"      # made by scripts/export_separator.py
SR = 16000
OTHER_SPEECH = 0.15      # share of the clip the second source must speak for separation to be used


class Isolator:
    def __init__(self, data_dir: str | Path | None = None):
        self.profile_path = Path(data_dir or ROOT / "data" / "echo") / "voice.npy"
        self.lock = threading.Lock()
        self._den = self._emb = self._sep = None
        self.profile = np.load(self.profile_path) if self.profile_path.exists() else None

    # ---------------------------------------------------------- models
    def denoiser(self):
        if self._den is None and (MODELS / "gtcrn.onnx").exists():
            import sherpa_onnx as so
            self._den = so.OfflineSpeechDenoiser(so.OfflineSpeechDenoiserConfig(model=so.OfflineSpeechDenoiserModelConfig(
                gtcrn=so.OfflineSpeechDenoiserGtcrnModelConfig(model=str(MODELS / "gtcrn.onnx")), num_threads=2)))
        return self._den

    def extractor(self):
        if self._emb is None and (MODELS / "speaker.onnx").exists():
            import sherpa_onnx as so
            self._emb = so.SpeakerEmbeddingExtractor(so.SpeakerEmbeddingExtractorConfig(model=str(MODELS / "speaker.onnx"), num_threads=2))
        return self._emb

    def separator(self):
        if self._sep is None and SEPARATOR.exists():
            import onnxruntime as ort
            self._sep = ort.InferenceSession(str(SEPARATOR), providers=["CPUExecutionProvider"])
        return self._sep

    def embed(self, x: np.ndarray) -> np.ndarray:
        e = self.extractor()
        s = e.create_stream(); s.accept_waveform(SR, x.astype(np.float32)); s.input_finished()
        v = np.array(e.compute(s), np.float32)
        return v / (np.linalg.norm(v) + 1e-9)

    # ---------------------------------------------------------- enrolment
    def enroll(self, x: np.ndarray) -> dict:
        """x: at least 4 s of the owner reading aloud."""
        segs = speech_segments(x)
        speech = np.concatenate([x[a:b] for a, b in segs]) if segs else np.zeros(0, np.float32)
        if len(speech) < 3 * SR:
            return {"ok": False, "reason": "I need a few more seconds of your voice"}
        vecs = [self.embed(speech[i:i + 3 * SR]) for i in range(0, len(speech) - 2 * SR, int(1.5 * SR))] or [self.embed(speech)]
        v = np.mean(vecs, axis=0); v /= np.linalg.norm(v) + 1e-9
        self.profile = v
        self.profile_path.parent.mkdir(parents=True, exist_ok=True)
        np.save(self.profile_path, v)
        return {"ok": True}

    def forget(self):
        self.profile = None
        if self.profile_path.exists():
            self.profile_path.unlink()

    # ---------------------------------------------------------- processing
    def denoise(self, x: np.ndarray, mix: float = 1.0) -> np.ndarray:
        d = self.denoiser()
        if d is None or len(x) < 1600:
            return x
        with self.lock:
            y = np.array(d.run(x.astype(np.float32), SR).samples, np.float32)
        n = min(len(x), len(y))
        out = x.copy()
        out[:n] = mix * y[:n] + (1 - mix) * x[:n]
        return out

    def separate(self, x: np.ndarray) -> np.ndarray:
        """Of the two sources in x, the one closest to the enrolled voice, at x's loudness."""
        if self.profile is None or self.extractor() is None or len(x) < SR or self.separator() is None:
            return x
        from scipy.signal import resample_poly
        w = resample_poly(x.astype(np.float32), 1, 2).astype(np.float32)
        w = (w - w.mean()) / (w.std() + 1e-8)
        w = np.pad(w, (0, -len(w) % 8))          # the exported network takes whole frames of 8 samples
        with self.lock:
            s = self._sep.run(None, {"mix": w[None, None]})[0][0]
        s = resample_poly(s, 2, 1, axis=1).astype(np.float32)
        n = min(len(x), s.shape[1])
        out = []
        for src in s:
            y = np.zeros(len(x), np.float32)
            y[:n] = src[:n]
            y *= np.sqrt(np.mean(x ** 2) / (np.mean(y ** 2) + 1e-12))
            out.append(np.clip(y, -1, 1))
        best = max((0, 1), key=lambda i: float(self.embed(out[i]) @ self.profile))
        # keep the untouched audio unless the other source really is speech: with only noise or music behind
        # the owner, separating adds errors
        other = sum(b - a for a, b in speech_segments(out[1 - best])) if np.any(out[1 - best]) else 0
        return out[best] if other >= OTHER_SPEECH * len(x) else x

    def gate(self, x: np.ndarray, threshold: float = 0.28, original: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
        """Silence speech stretches that are not the enrolled voice. With `original` (the audio before
        separation), a stretch is silenced only if neither version sounds like the owner."""
        if self.profile is None or self.extractor() is None or len(x) < SR:
            return x, {"gated": 0.0}
        out = x.copy()
        total = dropped = 0
        for a, b in speech_segments(x, min_silence_ms=150):
            # long stretches are checked in windows so a change of speaker inside them is caught
            step = int(1.5 * SR)
            edges = list(range(a, b, step))
            if len(edges) > 1 and b - edges[-1] < SR:
                edges.pop()
            for i, s in enumerate(edges):
                e = b if i == len(edges) - 1 else edges[i + 1]
                total += e - s
                if e - s < int(0.7 * SR):
                    continue            # too short to judge: keep
                if all(float(self.embed(a_[s:e]) @ self.profile) < threshold for a_ in (x, original) if a_ is not None):
                    out[s:e] = 0.0; dropped += e - s
        return out, {"gated": round(dropped / total, 3) if total else 0.0}


def speech_segments(x: np.ndarray, min_silence_ms: int = 300) -> list[tuple[int, int]]:
    """Silero voice activity detection (bundled with faster-whisper)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    ts = get_speech_timestamps(x.astype(np.float32), VadOptions(min_silence_duration_ms=min_silence_ms, speech_pad_ms=120))
    return [(t["start"], t["end"]) for t in ts]
