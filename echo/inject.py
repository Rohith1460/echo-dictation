"""Windows adapter: foreground window, clipboard, key hold detection, paste.
All OS calls live here so other platforms can swap this file."""
from __future__ import annotations
import ctypes, time, os
from ctypes import wintypes

IS_WIN = os.name == "nt"
if IS_WIN:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]

VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "space": 0x20, "esc": 0x1B, "enter": 0x0D, "insert": 0x2D,
      "rctrl": 0xA3, "lctrl": 0xA2, "ralt": 0xA5, "rshift": 0xA1, "capslock": 0x14, "scrolllock": 0x91, "pause": 0x13}
for i in range(1, 13):
    VK[f"f{i}"] = 0x6F + i
for c in "abcdefghijklmnopqrstuvwxyz0123456789":
    VK[c] = ord(c.upper())
TERMINALS = {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "mintty.exe", "wezterm-gui.exe", "alacritty.exe"}


def is_down(name: str) -> bool:
    if not IS_WIN:
        return False
    return bool(user32.GetAsyncKeyState(VK[name]) & 0x8000)


def combo_down(names: list[str]) -> bool:
    if not names:
        return False
    if names == ["win"] or "win" in names:
        return all(is_down(n) or (n == "win" and (user32.GetAsyncKeyState(0x5C) & 0x8000)) for n in names)
    return all(is_down(n) for n in names)


def foreground() -> dict:
    if not IS_WIN:
        return {"hwnd": 0, "exe": "", "title": ""}
    hwnd = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = ""
    h = kernel32.OpenProcess(0x1000, False, pid.value)
    if h:
        buf = ctypes.create_unicode_buffer(260); n = wintypes.DWORD(260)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            exe = os.path.basename(buf.value)
        kernel32.CloseHandle(h)
    tb = ctypes.create_unicode_buffer(256); user32.GetWindowTextW(hwnd, tb, 256)
    return {"hwnd": int(hwnd or 0), "exe": exe, "title": tb.value}


CF_UNICODETEXT = 13


def _open_clip(retries=10):
    for _ in range(retries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def get_clipboard() -> str | None:
    if not IS_WIN or not _open_clip():
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def set_clipboard(text: str) -> bool:
    if not IS_WIN or not _open_clip():
        return False
    try:
        user32.EmptyClipboard()
        data = (text + "\0").encode("utf-16-le")
        h = kernel32.GlobalAlloc(0x0042, len(data))
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(CF_UNICODETEXT, h)
        return True
    finally:
        user32.CloseClipboard()


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _key(vk: int, up: bool):
    i = INPUT(type=1); i.ki = KEYBDINPUT(vk, 0, 0x0002 if up else 0, 0, 0)
    user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))


def send_chord(vks: list[int]):
    for v in vks:
        _key(v, False)
    for v in reversed(vks):
        _key(v, True)


def wait_release(names: list[str], timeout=1.5):
    t = time.time()
    while time.time() - t < timeout and (combo_down(names) or any(is_down(n) for n in ("ctrl", "alt", "shift", "win"))):
        time.sleep(0.01)


def paste_text(text: str, target_exe: str = "", release_keys: list[str] | None = None) -> dict:
    """Clipboard paste with restore. Returns {'method', 'sent'}; never raises."""
    if not IS_WIN:
        return {"sent": False, "method": "none", "reason": "not windows"}
    wait_release(release_keys or [])
    prev = get_clipboard()
    if not set_clipboard(text):
        return {"sent": False, "method": "none", "reason": "clipboard busy"}
    time.sleep(0.04)
    term = target_exe.lower() in TERMINALS
    send_chord([VK["ctrl"], VK["shift"], VK["v"]] if term else [VK["ctrl"], VK["v"]])
    # restore only after the target had time to read it; never on a fixed delay alone for long text
    time.sleep(0.25 + min(0.6, len(text) / 4000))
    if prev is not None:
        set_clipboard(prev)
    return {"sent": True, "method": "ctrl+shift+v" if term else "ctrl+v"}
