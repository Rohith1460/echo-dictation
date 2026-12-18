"""One shared check so neither the speech model nor the Phraser attempts CUDA when its libraries are missing.
A failed first CUDA attempt in CTranslate2 can leave a second attempt in the same process hanging."""
from __future__ import annotations
import os

_cache: bool | None = None


def cuda_usable() -> bool:
    global _cache
    if _cache is not None:
        return _cache
    ok = False
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            if os.name == "nt":
                import ctypes
                ctypes.WinDLL("cublas64_12.dll")  # raises if the CUDA 12 runtime is not on PATH
            ok = True
    except Exception:
        ok = False
    _cache = ok
    return ok
