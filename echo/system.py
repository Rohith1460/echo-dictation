"""Windows integration: start with Windows, microphone permission, stored API key, new versions."""
from __future__ import annotations
import base64, ctypes, hashlib, json, os, subprocess, sys, tempfile, urllib.request
from ctypes import wintypes
from pathlib import Path
from . import signed

VERSION = "1.1.0"
DOWNLOADS = ""      # where to look for new versions; empty means never
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
ROOT = Path(__file__).resolve().parent.parent


def launch_command() -> str:
    exe = os.environ.get("ECHO_EXE")           # set by Echo.exe
    if exe:
        return f'"{exe}" --background'
    return f'"{Path(sys.executable).with_name("pythonw.exe")}" "{ROOT / "app" / "main.py"}" --background'


def startup_enabled() -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "Echo")
        return True
    except OSError:
        return False


def set_startup(on: bool):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "Echo", 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(k, "Echo")
            except FileNotFoundError:
                pass


def mic_state() -> str:
    """'ok', 'blocked' by Windows privacy settings, or 'missing'."""
    import winreg
    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for hive, path in ((winreg.HKEY_LOCAL_MACHINE, base), (winreg.HKEY_CURRENT_USER, base), (winreg.HKEY_CURRENT_USER, base + r"\NonPackaged")):
        try:
            with winreg.OpenKey(hive, path) as k:
                if winreg.QueryValueEx(k, "Value")[0] == "Deny":
                    return "blocked"
        except OSError:
            pass
    try:
        import sounddevice as sd
        sd.check_input_settings(channels=1)
        return "ok"
    except Exception:
        return "missing"


def open_mic_settings():
    os.startfile("ms-settings:privacy-microphone")


# ------------------------------------------------------------------ the API key is stored encrypted for this Windows user
class _Blob(ctypes.Structure):
    _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def _crypt(data: bytes, protect: bool) -> bytes:
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("Windows could not protect the key")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        ctypes.windll.kernel32.LocalFree(out.p)


def seal(text: str) -> str:
    return base64.b64encode(_crypt(text.encode(), True)).decode() if text else ""


def unseal(text: str) -> str:
    try:
        return _crypt(base64.b64decode(text), False).decode() if text else ""
    except Exception:
        return ""


# ------------------------------------------------------------------ updates
def _newer(a: str, b: str) -> bool:
    num = lambda v: [int(x) for x in v.lstrip("v").split(".") if x.isdigit()]
    return num(a) > num(b)


def _manifest() -> dict:
    """The release list, only if it carries a valid signature."""
    def get(name):
        req = urllib.request.Request(DOWNLOADS + name, headers={"User-Agent": "Echo"})
        return urllib.request.urlopen(req, timeout=15).read()
    data = get("latest.json")
    if not signed.verify(data, get("latest.sig")):
        raise ValueError("release list is not signed by Echo")
    return json.loads(data)


def check_update() -> dict:
    """Asks the download site for the latest version. Sends nothing about the user."""
    nothing = {"current": VERSION, "latest": "", "available": False, "url": ""}
    if not DOWNLOADS:
        return nothing
    try:
        latest = _manifest()["version"]
        return {"current": VERSION, "latest": latest, "available": _newer(latest, VERSION), "url": DOWNLOADS + "Echo-Setup.exe"}
    except Exception:
        return nothing


def run_update(url: str) -> bool:
    """Download the new setup program, check it against the signed list, then hand over to it."""
    if not DOWNLOADS or url != DOWNLOADS + "Echo-Setup.exe":
        return False
    release = _manifest()
    if not _newer(release["version"], VERSION):
        return False
    data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Echo"}), timeout=120).read()
    if hashlib.sha256(data).hexdigest() != release["setup"]["sha256"]:
        return False
    dest = Path(tempfile.mkdtemp(prefix="echo-update-")) / "Echo-Setup.exe"     # a fresh folder of our own
    dest.write_bytes(data)
    install = Path(os.environ["ECHO_EXE"]).parent if os.environ.get("ECHO_EXE") else None
    subprocess.Popen([str(dest), "/update"] + ([f"/dir={install}"] if install else []))
    return True
