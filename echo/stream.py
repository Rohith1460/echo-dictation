"""Transcribe while the user is still speaking: every time a pause appears, the finished part goes to
the recogniser. On release only the tail is left, so waiting time stays short however long you talk."""
from __future__ import annotations
import threading, time
import numpy as np
from .isolate import speech_segments

SR = 16000
MIN_CHUNK = int(3.0 * SR)
PAUSE = int(0.45 * SR)


class Streamer:
    def __init__(self, get_audio, transcribe, on_partial=None):
        self.get_audio, self.transcribe, self.on_partial = get_audio, transcribe, on_partial
        self.done = 0               # samples already transcribed
        self.parts: list[str] = []
        self._stop = threading.Event()
        self._busy = threading.Lock()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _cut_point(self, tail: np.ndarray) -> int:
        """Sample index inside `tail` where a finished utterance ends at a pause, or 0."""
        segs = speech_segments(tail, min_silence_ms=300)
        cut = 0
        for i, (_, end) in enumerate(segs):
            nxt = segs[i + 1][0] if i + 1 < len(segs) else len(tail)
            if nxt - end >= PAUSE and end >= MIN_CHUNK:
                cut = end + min(PAUSE // 2, nxt - end)
        return cut

    def _run(self):
        while not self._stop.wait(0.25):
            try:
                tail = self.get_audio()[self.done:]
                if len(tail) < MIN_CHUNK + PAUSE:
                    continue
                cut = self._cut_point(tail)
                if cut:
                    with self._busy:
                        if self._stop.is_set():
                            return
                        text = self.transcribe(tail[:cut], " ".join(self.parts))
                        self.done += cut
                    if text:
                        self.parts.append(text)
                        if self.on_partial:
                            self.on_partial(" ".join(self.parts))
            except Exception as e:      # streaming is an optimisation: the final pass covers the rest
                print("stream:", e)
                return

    def finish(self, audio: np.ndarray) -> str:
        self._stop.set()
        with self._busy:                # wait for an in-flight chunk
            tail = audio[self.done:]
            if len(tail) > int(0.2 * SR):
                text = self.transcribe(tail, " ".join(self.parts))
                if text:
                    self.parts.append(text)
        return " ".join(self.parts).strip()

    def cancel(self):
        self._stop.set()
