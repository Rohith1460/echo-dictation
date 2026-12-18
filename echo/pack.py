"""The cleanup model travels as one `.echomodel` file and is only ever unpacked in memory.
This keeps people from casually copying or inspecting it; it is not strong protection, since the app must be able to read it."""
from __future__ import annotations
import hashlib, io, json, os, zipfile
from pathlib import Path
import numpy as np

MAGIC = b"ECHOMDL1"
FILES = ("model.bin", "config.json", "shared_vocabulary.json", "tokenizer.json")
try:
    from ._packkey import KEY          # release builds carry their own key; it is not in the public source
except ImportError:
    KEY = b"echo-development-key"


def _xor(data: bytes, nonce: bytes) -> bytes:
    stream = np.frombuffer(hashlib.shake_256(KEY + nonce).digest(len(data)), np.uint8)
    return (np.frombuffer(data, np.uint8) ^ stream).tobytes()


def write(out: str | Path, files: dict[str, bytes], version: int):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
        z.writestr("version.json", json.dumps({"version": int(version)}))
    plain, nonce = buf.getvalue(), os.urandom(16)
    Path(out).write_bytes(MAGIC + nonce + hashlib.sha256(plain).digest() + _xor(plain, nonce))


def read(path: str | Path) -> tuple[dict[str, bytes], int]:
    raw = Path(path).read_bytes()
    if raw[:8] != MAGIC:
        raise ValueError("not an Echo model file")
    plain = _xor(raw[56:], raw[8:24])
    if hashlib.sha256(plain).digest() != raw[24:56]:
        raise ValueError("model file is damaged or from a different build")
    with zipfile.ZipFile(io.BytesIO(plain)) as z:
        files = {n: z.read(n) for n in z.namelist()}
    return files, json.loads(files.pop("version.json"))["version"]


def newest(folders) -> tuple[dict[str, bytes], int] | None:
    """Highest version among the .echomodel files in these folders. A bad file is skipped."""
    best = None
    for folder in folders:
        for f in sorted(Path(folder).glob("*.echomodel")) if Path(folder).is_dir() else []:
            try:
                files, version = read(f)
            except Exception:
                continue
            if best is None or version > best[1]:
                best = (files, version)
    return best
