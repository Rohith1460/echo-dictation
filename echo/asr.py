"""Speech to text with an open local model. GPU if CUDA libs load, else CPU int8."""
from __future__ import annotations
import os, threading, time
from pathlib import Path
import numpy as np
from . import models

ROOT = Path(__file__).resolve().parent.parent


def _find_model(pref: str, data_dir) -> str:
    names = ["small.en", "base.en", "tiny.en"] if pref == "auto" else [pref, "base.en", "tiny.en"]   # fall back if it is gone
    for name in names:
        if path := models.find(name, data_dir):
            return path
    return pref if pref != "auto" else "tiny.en"  # faster-whisper downloads it on first use


class ASR:
    def __init__(self, data_dir=ROOT / "data" / "echo"):
        self.data_dir = data_dir
        self.model = None
        self.name = ""
        self.device = ""
        self.lock = threading.Lock()
        self.error = ""

    def load(self, pref: str = "auto", emit=None):
        with self.lock:
            if self.model is not None:
                return
            from faster_whisper import WhisperModel
            path = _find_model(pref, self.data_dir)
            self.name = os.path.basename(path)
            attempts = [("cuda", "float16"), ("cpu", "int8")]
            for dev, ct in attempts:
                try:
                    if dev == "cuda":
                        from phraser.cuda import cuda_usable
                        if not cuda_usable():
                            self.error = "CUDA 12 libraries not found; using CPU"
                            continue
                    m = WhisperModel(path, device=dev, compute_type=ct, cpu_threads=min(8, max(4, (os.cpu_count() or 8) // 2)))
                    # self-test: GPU can fail only at first inference when cuDNN/cuBLAS are missing
                    list(m.transcribe(np.zeros(16000, dtype=np.float32), beam_size=1)[0])
                    self.model, self.device, self.error = m, dev, ""
                    break
                except Exception as e:
                    self.error = f"{dev} unavailable ({str(e)[:90]}); using CPU" if dev == "cuda" else f"{dev}: {e}"
                    self.model = None
            if emit:
                emit("models.progress", {"asr": self.name, "device": self.device, "ready": self.model is not None})

    @property
    def ready(self):
        return self.model is not None

    def transcribe(self, audio: np.ndarray, language: str = "en", prompt: str = "") -> dict:
        """audio: float32 mono 16 kHz. Returns raw text, segments, confidence."""
        if self.model is None:
            raise RuntimeError("speech model not loaded")
        t0 = time.perf_counter()
        segs, info = self.model.transcribe(audio, language=language if language != "auto" else None, beam_size=1, vad_filter=True,
                                           vad_parameters={"min_silence_duration_ms": 400, "speech_pad_ms": 250},
                                           condition_on_previous_text=False, initial_prompt=prompt[-200:] or None, no_speech_threshold=0.6, temperature=0.0)
        out, lp = [], []
        for s in segs:
            if s.no_speech_prob > 0.8 and s.avg_logprob < -1.2:
                continue
            out.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()})
            lp.append(s.avg_logprob)
        text = " ".join(x["text"] for x in out).strip()
        return {"text": text, "segments": out, "avg_logprob": float(np.mean(lp)) if lp else None,
                "duration": round(len(audio) / 16000, 2), "ms": int((time.perf_counter() - t0) * 1000)}
