"""Microphone capture (sounddevice) to 16 kHz mono float32 and decoding of uploaded audio."""
from __future__ import annotations
import subprocess, threading, shutil
import numpy as np

SR = 16000


class Recorder:
    def __init__(self, on_level=None):
        self.chunks: list[np.ndarray] = []
        self.stream = None
        self.on_level = on_level
        self.lock = threading.Lock()
        self.first_frame = threading.Event()

    def start(self, device=None):
        import sounddevice as sd
        self.chunks = []; self.first_frame.clear()

        def cb(indata, frames, t, status):
            x = indata[:, 0].copy()
            with self.lock:
                self.chunks.append(x)
            self.first_frame.set()
            if self.on_level:
                self.on_level(float(np.sqrt(np.mean(x ** 2) + 1e-12)))
        self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=480, callback=cb, device=device)
        self.stream.start()
        return self.first_frame.wait(1.5)  # "ready" only once audio frames actually flow

    def peek(self) -> np.ndarray:
        """Audio captured so far, while still recording."""
        with self.lock:
            return np.concatenate(self.chunks) if self.chunks else np.zeros(0, dtype=np.float32)

    def stop(self) -> np.ndarray:
        if self.stream is not None:
            try:
                self.stream.stop(); self.stream.close()
            except Exception:
                pass
            self.stream = None
        with self.lock:
            return np.concatenate(self.chunks) if self.chunks else np.zeros(0, dtype=np.float32)


def devices() -> list[dict]:
    try:
        import sounddevice as sd
        return [{"id": i, "name": d["name"]} for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0 and d["hostapi"] == sd.default.hostapi or d["max_input_channels"] > 0][:12]
    except Exception:
        return []


def decode_bytes(data: bytes) -> np.ndarray:
    """Any audio container -> float32 mono 16 kHz using ffmpeg."""
    ff = shutil.which("ffmpeg")
    if not ff:
        raise RuntimeError("ffmpeg not found")
    p = subprocess.run([ff, "-v", "error", "-i", "pipe:0", "-f", "f32le", "-ac", "1", "-ar", str(SR), "pipe:1"], input=data, capture_output=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode(errors="ignore")[:300])
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def preprocess(x: np.ndarray) -> np.ndarray:
    """One-pole high-pass (about 80 Hz) and gentle level normalisation."""
    if len(x) < 2:
        return x
    from scipy.signal import lfilter
    a = 0.9695
    y = lfilter([a, -a], [1, -a], x).astype(np.float32)
    peak = float(np.max(np.abs(y)) + 1e-9)
    if peak < 0.2:
        y = y * (0.5 / peak)
    return y.astype(np.float32)


def clipping(x: np.ndarray) -> bool:
    return bool(len(x) and float(np.mean(np.abs(x) > 0.99)) > 0.002)
