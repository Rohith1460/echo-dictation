"""Echo engine core: one object, transport-agnostic. `call(method, params)` + `emit(event, params)`.
Used by stdio JSON-RPC (Electron) and by the localhost HTTP server (browser demo)."""
from __future__ import annotations
import base64, ipaddress, json, os, sys, threading, time, traceback
from urllib.parse import urlparse
from pathlib import Path
import numpy as np

from . import audio as A, inject as I, models, system
from .asr import ASR
from .store import Store
from .isolate import Isolator
from .stream import Streamer
from .hotkey import Hook, check_shortcut
from .overlay import FlowBar, set_dpi_aware
from phraser.engine import Phraser

ROOT = Path(__file__).resolve().parent.parent
VERSION = system.VERSION
MAX_SECONDS = 20 * 60
WARN_SECONDS = 19 * 60


def safe_service_url(url: str) -> bool:
    """https anywhere; plain http only on this computer or the local network."""
    u = urlparse(url)
    host = u.hostname or ""
    if u.scheme == "https" and host:
        return True
    if u.scheme != "http" or not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback
    except ValueError:
        return host == "localhost" or host.endswith(".local") or "." not in host


class Engine:
    def __init__(self, emit=None, data_dir: str | None = None, desktop: bool = True):
        self.emit_cb = emit or (lambda e, p: None)
        self.desktop = desktop and I.IS_WIN
        self.data_dir = Path(data_dir or ROOT / "data" / "echo")
        self.store = Store(self.data_dir / "echo.db")
        answer = self.data_dir / "mic-answer.txt"        # left by the installer
        if answer.exists():
            self.store.set_settings({"mic_consent": answer.read_text(encoding="utf-8").strip()})
            answer.unlink()
        self.asr = ASR(self.data_dir)
        self.phraser = Phraser(dictionary=self._dict_pairs(), pack_dirs=[self.data_dir / "models"])
        self._apply_remote(self.store.settings())
        self.downloading = ""
        self.state = "idle"
        self.sid = 0
        self.rec = A.Recorder(on_level=self._on_level)
        self.iso = Isolator(data_dir)
        self.stream = None
        self.pill = None
        self.hook = None
        self.cancelled_sid = -1
        self.target = {}
        self.last = None
        self.cancelled = False
        self.hold_started = 0.0
        self.paused = False
        self._lock = threading.Lock()
        threading.Thread(target=self._warm, daemon=True).start()
        if self.desktop:
            set_dpi_aware()
            st = self.store.settings()
            self.pill = FlowBar(self._on_pill, self._hint(st))
            self.pill.start()
            self.hook = Hook(self._on_key, hold=st["hotkey"])
            self.hook.start()

    # ------------------------------------------------------------ plumbing
    def emit(self, event, params=None):
        try:
            self.emit_cb(event, params or {})
        except Exception:
            pass

    def _hint(self, st):
        names = {"ctrl": "Ctrl", "win": "Win", "alt": "Alt", "rctrl": "Right Ctrl", "capslock": "Caps Lock", "f9": "F9", "shift": "Shift"}
        return "Hold " + " + ".join(names.get(k, k) for k in st["hotkey"])

    def _on_level(self, v):
        v = round(min(1.0, v * 9), 3)
        if self.pill:
            self.pill.level(v)
        self.emit("audio.level", {"level": v})

    def _pill(self, state, message=""):
        if self.pill and not self.paused:
            self.pill.set(state, message)

    def _on_pill(self, zone):
        {"start": lambda: self.m_session_start(handsfree=True, from_click=True), "stop": self.m_session_stop, "cancel": self.m_session_cancel}[zone]()
        if zone != "start" and self.hook:
            self.hook.machine.reset()

    def _on_key(self, action):
        if self.paused:
            return
        if action == "start":
            self.m_session_start()
        elif action == "start_free":
            self.m_session_start(handsfree=True)
        elif action == "lock":
            self._hf = True
            self._pill("locked")
            self.emit("session.state", {"state": "recording", "sessionId": self.sid, "handsfree": True})
        elif action == "stop":
            self.m_session_stop()
        elif action == "cancel":
            self.m_session_cancel()
        elif action == "paste_last":
            self.m_inject_last()
        elif action == "copy_last" and self.last and self.last.get("text"):
            I.set_clipboard(self.last["text"]); self._pill("copied")

    def set_state(self, s, **extra):
        self.state = s
        pill = {"arming": "arming", "recording": "locked" if extra.get("handsfree") else "recording", "transcribing": "busy", "editing": "busy", "inserting": "busy", "error": "error"}.get(s)
        if pill:
            self._pill(pill, "Something went wrong" if s == "error" else "")
        self.emit("session.state", {"state": s, "sessionId": self.sid, **extra})

    def _dict_pairs(self):
        return [((r["correction_from"] or r["term"]), r["term"]) for r in self.store.dictionary()]

    def _warm(self):
        try:
            self.asr.load(self.store.settings().get("asr_model", "auto"), self.emit)
        except Exception as e:
            self.asr.error = str(e)
        self.emit("engine.ready", self.status())

    def status(self):
        return {"version": VERSION, "state": self.state, "asr": {"model": self.asr.name, "device": self.asr.device, "ready": self.asr.ready, "error": self.asr.error},
                "phraser": {"backend": self.phraser.backend, "ready": self.phraser.ready}, "desktop": self.desktop, "paused": self.paused,
                "mics": A.devices() if self.desktop else []}

    def _mic_allowed(self) -> bool:
        if not self.desktop or self.store.settings()["mic_consent"] == "allow":
            return True
        self._pill("error", "Microphone is off")
        self.emit("mic.ask", {})
        return False

    # ------------------------------------------------------------ RPC
    def call(self, method: str, p: dict | None = None):
        p = p or {}
        fn = getattr(self, "m_" + method.replace(".", "_"), None)
        if fn is None:
            raise ValueError(f"unknown method {method}")
        return fn(**p)

    def m_app_hello(self, version=None):
        return self.status()

    def m_status_get(self):
        return self.status()

    def m_settings_get(self):
        return self._public(self.store.settings())

    def m_settings_set(self, **patch):
        patch = patch.get("patch", patch)
        if "hotkey" in patch:
            ok, why, keys = check_shortcut(patch["hotkey"])
            if not ok:
                raise ValueError(why)
            patch["hotkey"], patch["handsfree"] = keys, keys + ["space"]
        if "api_url" in patch:
            patch["api_url"] = patch["api_url"].strip()
            if not safe_service_url(patch["api_url"]):
                raise ValueError("Use an https address, or http only for a computer on your own network")
            if patch["api_url"] != self.store.settings()["api_url"] and "api_key" not in patch:
                patch["api_key"] = ""       # a key is never sent to an address it was not entered for
        if "api_key" in patch:
            patch["api_key"] = system.seal(patch["api_key"].strip())
        before = self.store.settings()
        s = self.store.set_settings(patch)
        self._apply_remote(s)
        if s["asr_model"] != before["asr_model"]:
            self.asr.model = None
            threading.Thread(target=self._warm, daemon=True).start()
        if self.hook:
            self.hook.machine.configure(s["hotkey"])
            self.pill.set_hint(self._hint(s))
        return self._public(s)

    def m_shortcut_check(self, keys):
        ok, why, names = check_shortcut(keys)
        return {"ok": ok, "reason": why, "keys": names}

    def m_shortcut_record(self):
        """Record from the real keyboard, so Windows does not act on the keys while they are being chosen."""
        if not self.hook:
            return {"ok": False}
        self.hook.capture(lambda keys: self.emit("shortcut.captured", {"cancelled": True} if keys is None else self.m_shortcut_check(keys)))
        return {"ok": True}

    # ------------------------------------------------------------ models, service, system
    def _public(self, s: dict) -> dict:
        """The stored key never leaves the engine."""
        return {**{k: v for k, v in s.items() if k != "api_key"}, "api_key_set": bool(s["api_key"]), "startup": system.startup_enabled() if I.IS_WIN else False}

    def _apply_remote(self, s: dict):
        on = s["asr_provider"] == "api" and s["api_clean_model"]
        self.phraser.remote = models.remote_clean(s["api_url"], system.unseal(s["api_key"]), s["api_clean_model"]) if on else None

    def m_models_list(self):
        return {"models": models.listing(self.data_dir), "current": self.asr.name.replace("whisper-", ""), "downloading": self.downloading,
                "cleanup_version": self.phraser.version}

    def m_models_download(self, name):
        if self.downloading:
            return {"ok": False, "reason": "Another download is running"}
        self.downloading = name

        def run():
            last = [-1]

            def progress(done, total):
                pct = int(done * 100 / max(total, 1))
                if pct != last[0]:
                    last[0] = pct
                    self.emit("models.download", {"name": name, "percent": pct})
            try:
                models.download(name, self.data_dir, progress)
                self.emit("models.download", {"name": name, "done": True})
            except Exception as e:
                self.emit("models.download", {"name": name, "error": str(e)[:160]})
            finally:
                self.downloading = ""
        threading.Thread(target=run, daemon=True).start()
        return {"ok": True}

    def m_models_calibrate(self):
        return models.calibrate(self.asr, self.phraser, self.data_dir, self.store.settings()["asr_model"])

    def m_service_test(self):
        s = self.store.settings()
        try:
            models.remote_transcribe(np.zeros(16000, np.float32), s["api_url"], system.unseal(s["api_key"]), s["api_asr_model"], s["language"])
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "reason": str(e)[:160]}

    def m_system_startup(self, on):
        system.set_startup(bool(on)); return self._public(self.store.settings())

    def m_system_mic(self):
        return {"state": system.mic_state()}

    def m_system_mic_settings(self):
        system.open_mic_settings(); return True

    def m_update_check(self):
        return system.check_update()

    def m_update_run(self):
        info = system.check_update()
        return {"ok": info["available"] and system.run_update(info["url"])}

    def m_voice_status(self):
        return {"enrolled": self.iso.profile is not None}

    def m_voice_forget(self):
        self.iso.forget(); return self.m_voice_status()

    def m_voice_enroll(self, data=None, seconds=8):
        """Browser sends audio; the desktop app records from the microphone."""
        if not self._mic_allowed():
            return {"ok": False, "reason": "Allow the microphone in Echo first"}
        if data:
            audio = A.decode_bytes(base64.b64decode(data))
        else:
            if self.state != "idle":
                return {"ok": False, "reason": "Finish the current dictation first"}
            rec = A.Recorder(on_level=self._on_level); rec.start(); time.sleep(float(seconds)); audio = rec.stop()
        return {**self.iso.enroll(self.iso.denoise(audio)), **self.m_voice_status()}

    def m_history_list(self, limit=100, q=""):
        return self.store.history(limit, q)

    def m_history_delete(self, id=None):
        self.store.delete(id); return True

    def m_dictionary_list(self):
        return self.store.dictionary()

    def m_dictionary_upsert(self, term, correction_from="", id=None):
        self.store.upsert_word(term.strip()[:60], correction_from.strip()[:60], id)
        self.phraser.dictionary = self._dict_pairs(); return self.store.dictionary()

    def m_dictionary_delete(self, id):
        self.store.delete_word(id); self.phraser.dictionary = self._dict_pairs(); return self.store.dictionary()

    def m_insights_get(self):
        return self.store.stats()

    def m_phrase_run(self, text, level=None):
        level = level or self.store.settings()["level"]
        return self.phraser.phrase(text, level)

    # ------------------------------------------------------------ pipeline
    def _recognise(self, audio: np.ndarray, s: dict, prompt: str = "") -> str:
        """Isolation, level filter, then speech recognition."""
        x = audio
        if s.get("noise_filter", "off") != "off":
            x = self.iso.denoise(x, mix=0.7)
        if s.get("voice_lock", True) and self.iso.profile is not None:
            mixed = x
            x = self.iso.separate(x)      # no-op without the separation weights
            x, _ = self.iso.gate(x, original=mixed)
        if s["asr_provider"] == "api":
            return models.remote_transcribe(A.preprocess(x), s["api_url"], system.unseal(s["api_key"]), s["api_asr_model"], s["language"])
        return self.asr.transcribe(A.preprocess(x), s.get("language", "en"), prompt)["text"]

    def _finish(self, audio: np.ndarray, app: str, inject: bool, level: str | None = None, stream=None) -> dict:
        s = self.store.settings()
        level = level or s["level"]
        t0 = time.perf_counter()
        if len(audio) < 16000 * 0.4:
            if stream:
                stream.cancel()
            self.set_state("idle"); self._pill("idle")
            return {"status": "tap", "text": "", "raw": ""}
        res = {"raw": "", "text": ""}
        try:
            self.set_state("transcribing")
            sid = self.sid
            clip = A.clipping(audio)
            if not self.asr.ready and s["asr_provider"] == "local":
                self.asr.load(s.get("asr_model", "auto"), self.emit)
            t_asr = time.perf_counter()
            if stream is not None:
                raw = stream.finish(audio)
            else:
                raw = self._recognise(audio, s)
            asr_ms = int((time.perf_counter() - t_asr) * 1000)
            if sid == self.cancelled_sid:
                self.set_state("idle")
                return {"status": "cancelled", "text": "", "raw": ""}
            if not raw:
                self.set_state("idle")
                self._pill("error", "No speech heard")
                return {"status": "silence", "text": "", "raw": ""}
            self.set_state("editing")
            self.phraser.dictionary = self._dict_pairs()
            ph = self.phraser.phrase(raw, level)
            res = {**ph, "status": "ok", "app": app, "clipping": clip,
                   "timings": {"asr": asr_ms, "edit": ph["ms"], "audio_s": round(len(audio) / 16000, 2)}}
            if inject and self.desktop and s["auto_insert"]:
                self.set_state("inserting")
                cur = I.foreground()
                if self.target.get("hwnd") and cur["hwnd"] != self.target["hwnd"]:
                    I.set_clipboard(ph["text"]); res["inject"] = {"sent": False, "reason": "focus changed, copied instead"}
                else:
                    res["inject"] = I.paste_text(ph["text"], self.target.get("exe", ""), s["hotkey"])
            res["timings"]["total"] = int((time.perf_counter() - t0) * 1000)
            sent = res.get("inject", {}).get("sent")
            self._pill(("done" if sent else "copied") if inject else "idle")
            res["id"] = self.store.add_dictation(res)
            self.last = res
            self.emit("result.final", res)
            self.set_state("idle")
            return res
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            self.last = {"raw": res.get("raw", ""), "text": res.get("text", "")}
            self.emit("error", {"message": str(e), "recoverable": True})
            self.set_state("error", message=str(e))
            return {"status": "error", "error": str(e), "raw": res.get("raw", ""), "text": ""}

    def m_transcribe_audio(self, data: str, level=None, app="browser"):
        """data: base64 of any audio container (browser MediaRecorder or a wav file)."""
        audio = A.decode_bytes(base64.b64decode(data))
        self.sid += 1
        return self._finish(audio, app, inject=False, level=level)

    def m_transcribe_file(self, path, level=None):
        audio = A.decode_bytes(Path(path).read_bytes())
        self.sid += 1
        return self._finish(audio, "file", inject=False, level=level)

    # ------------------------------------------------------------ desktop session
    def m_session_start(self, handsfree=False, from_click=False):
        if not self._mic_allowed():
            return {"ok": False, "reason": "Allow the microphone in Echo first"}
        with self._lock:
            if self.state not in ("idle", "error"):
                return {"ok": False, "state": self.state}
            self.sid += 1
            self.target = I.foreground() if self.desktop else {}
            self._hf = bool(handsfree)
            self.set_state("arming")
            try:
                ok = self.rec.start()
            except Exception as e:
                self.emit("error", {"message": f"Microphone unavailable: {e}", "recoverable": True}); self.state = "error"
                self._pill("error", "Microphone unavailable")
                return {"ok": False, "error": str(e)}
            self.hold_started = time.time()
            self.set_state("recording", handsfree=self._hf, ready=ok)
        if self.asr.ready:
            st = self.store.settings()
            self.stream = Streamer(self.rec.peek, lambda a, prompt="": self._recognise(a, st, prompt), lambda text: self.emit("asr.partial", {"text": text}))
        threading.Thread(target=self._cap_watch, args=(self.sid,), daemon=True).start()
        return {"ok": True}

    def _cap_watch(self, sid):
        while self.state == "recording" and self.sid == sid:
            el = time.time() - self.hold_started
            if el > WARN_SECONDS and int(el) % 30 == 0:
                self.emit("session.warn", {"message": "Recording stops at 20 minutes", "elapsed": int(el)})
            if el >= MAX_SECONDS:
                self.m_session_stop(); return
            time.sleep(0.5)

    def m_session_stop(self):
        with self._lock:
            if self.state != "recording":
                return {"ok": False}
            audio = self.rec.stop()
            stream, self.stream = self.stream, None
            self.state = "transcribing"
        threading.Thread(target=self._finish, args=(audio, self.target.get("exe", ""), True), kwargs={"stream": stream}, daemon=True).start()
        return {"ok": True}

    def m_session_cancel(self):
        with self._lock:
            self.cancelled_sid = self.sid
            if self.state == "recording":
                self.rec.stop()
            if self.stream:
                self.stream.cancel(); self.stream = None
        self.set_state("idle"); self._pill("idle")
        return {"ok": True}

    def m_inject_last(self):
        if not self.last or not self.last.get("text"):
            return {"sent": False, "reason": "nothing to insert"}
        return I.paste_text(self.last["text"], I.foreground().get("exe", ""), [])

    def m_pause_set(self, paused=True):
        self.paused = bool(paused)
        if self.hook:
            self.hook.paused = self.paused
        if self.pill:
            self.pill.set("hidden" if self.paused else "idle")
        return self.status()
