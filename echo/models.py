"""Speech models: what can be downloaded, which one suits this PC, and an optional OpenAI-compatible service."""
from __future__ import annotations
import io, json, os, shutil, time, urllib.request, uuid, wave
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
# name: (download MB, relative work compared with base, note)
CATALOG = {
    "tiny.en": (75, 0.55, "Fastest. English"),
    "base.en": (145, 1.0, "Good balance. English"),
    "small.en": (465, 3.0, "More accurate. English"),
    "small": (465, 3.2, "More accurate. Many languages"),
    "medium.en": (1460, 9.0, "Most accurate, needs a strong PC. English"),
}


def folders(data_dir) -> list[Path]:
    return [Path(data_dir) / "models", ROOT / "models"]


def find(name: str, data_dir) -> str | None:
    for folder in folders(data_dir):
        d = folder / f"whisper-{name}"
        if (d / "model.bin").exists() and (d / "model.bin").stat().st_size > 10_000_000 and (d / "config.json").exists():
            return str(d)
    return None


def listing(data_dir) -> list[dict]:
    return [{"name": n, "mb": mb, "note": note, "installed": find(n, data_dir) is not None} for n, (mb, _, note) in CATALOG.items()]


def download(name: str, data_dir, progress=lambda done, total: None):
    """Plain HTTPS from Hugging Face into the user's folder; a half download never counts as installed."""
    if name not in CATALOG:
        raise ValueError("unknown model")
    repo = f"Systran/faster-whisper-{name}"
    ua = {"User-Agent": "Echo"}
    info = json.load(urllib.request.urlopen(urllib.request.Request(f"https://huggingface.co/api/models/{repo}?blobs=true", headers=ua), timeout=30))
    files = [(f["rfilename"], f.get("size") or 0) for f in info["siblings"] if f["rfilename"] in
             ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt", "vocabulary.json", "preprocessor_config.json")]
    final = Path(data_dir) / "models" / f"whisper-{name}"
    part = final.with_name(final.name + ".part")
    part.mkdir(parents=True, exist_ok=True)
    total, done = sum(s for _, s in files), 0
    for rel, size in files:
        req = urllib.request.Request(f"https://huggingface.co/{repo}/resolve/main/{rel}", headers=ua)
        with urllib.request.urlopen(req, timeout=60) as r, open(part / rel, "wb") as out:
            while chunk := r.read(1 << 18):
                out.write(chunk)
                done += len(chunk)
                progress(done, total)
        if size and (part / rel).stat().st_size != size:
            raise OSError(f"download of {rel} was cut short")
    if final.exists():
        shutil.rmtree(final)        # our own earlier, incomplete copy of this model
    part.rename(final)


# ------------------------------------------------------------------ which model suits this PC
def hardware() -> dict:
    import ctypes, psutil
    from phraser.cuda import cuda_usable
    return {"cores": psutil.cpu_count(logical=False) or os.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2**30),
            "free_disk_gb": round(shutil.disk_usage(ROOT).free / 2**30), "gpu": bool(cuda_usable())}


def calibrate(asr, phraser, data_dir, current: str) -> dict:
    """Time a 5 second clip with an installed model, estimate the others from it, and recommend one."""
    from .audio import decode_bytes
    hw = hardware()
    audio = decode_bytes((ROOT / "app" / "assets" / "calibrate.wav").read_bytes())
    asr.load(current)
    base = asr.name.replace("whisper-", "")
    asr.model.transcribe(audio[:16000], beam_size=1)
    t = time.perf_counter()
    list(asr.model.transcribe(audio, language="en", beam_size=1, vad_filter=False, temperature=0.0)[0])
    speech = time.perf_counter() - t
    t = time.perf_counter()
    phraser.phrase("um so we should meet john at two actually three tomorrow and uh send the report", "medium")
    clean = time.perf_counter() - t
    per_unit = speech / CATALOG.get(base, (0, 1.0, ""))[1]
    rows, best = [], None
    for name, (mb, work, note) in CATALOG.items():
        seconds = round(per_unit * work + clean, 2)
        verdict = "good" if seconds <= 2.0 else "slow" if seconds <= 5 else "too slow"
        if mb > 1000 and hw["ram_gb"] < 12:
            verdict = "too big"
        rows.append({"name": name, "seconds": seconds, "verdict": verdict, "measured": name == base})
        if verdict == "good" and not name.endswith("small"):
            best = name
    return {"hardware": hw, "clip_seconds": round(len(audio) / 16000, 1), "cleanup_seconds": round(clean, 2),
            "models": rows, "recommended": best or "tiny.en"}


# ------------------------------------------------------------------ OpenAI-compatible service (cloud or another PC)
def _call(url: str, key: str, body: bytes, ctype: str) -> dict:
    headers = {"Content-Type": ctype, "User-Agent": "Echo"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    with urllib.request.urlopen(urllib.request.Request(url, body, headers), timeout=60) as r:
        return json.load(r)


def remote_transcribe(audio: np.ndarray, url: str, key: str, model: str, language: str = "en") -> str:
    wav = io.BytesIO()
    with wave.open(wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    edge = uuid.uuid4().hex
    fields = {"model": model, **({"language": language} if language != "auto" else {})}
    body = b"".join(f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
    body += f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()
    body += wav.getvalue() + f"\r\n--{edge}--\r\n".encode()
    return _call(url.rstrip("/") + "/audio/transcriptions", key, body, f"multipart/form-data; boundary={edge}").get("text", "").strip()


PROMPT = ("Clean up this dictated text: fix punctuation and capitals, remove fillers and repeated words, apply the speaker's "
          "self-corrections. Do not add, answer or rephrase anything. Reply with the text only.")


def remote_clean(url: str, key: str, model: str):
    def run(block: str) -> str:
        body = json.dumps({"model": model, "temperature": 0, "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": block}]}).encode()
        return _call(url.rstrip("/") + "/chat/completions", key, body, "application/json")["choices"][0]["message"]["content"].strip()
    return run
