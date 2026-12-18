"""Global shortcuts. `Machine` is a pure state machine (unit-testable); `Hook` feeds it from a Windows
low-level keyboard hook, so triggers are event driven instead of polled.

hold the keys           push to talk, release inserts
hold + Space            lock into hands-free (also: double-tap the hold keys)
hold keys again         stop hands-free
Esc                     cancel
Alt+Shift+Z / X         paste / copy the last transcript
"""
from __future__ import annotations
import ctypes, os, queue, threading, time, traceback
from ctypes import wintypes

TAP = 0.35          # a hold shorter than this is a tap
DOUBLE = 0.45       # second press within this time after a tap locks hands-free

GROUPS = {"ctrl": {"lctrl", "rctrl"}, "win": {"lwin", "rwin"}, "alt": {"lalt", "ralt"}, "shift": {"lshift", "rshift"}}


def _is(key: str, name: str) -> bool:
    return key == name or key in GROUPS.get(name, ())


# Shortcuts are exactly two of these keys. Anything else types, moves the cursor, or is a laptop function key.
PAIRABLE = ("ctrl", "alt", "shift", "win")
TAKEN = {frozenset(("ctrl", "win")): "Windows uses Ctrl + Win for its own shortcuts",
         frozenset(("alt", "shift")): "Alt + Shift changes the keyboard language",
         frozenset(("ctrl", "shift")): "Ctrl + Shift changes the keyboard layout and is used inside many apps"}


def check_shortcut(keys) -> tuple[bool, str, list[str]]:
    """(allowed, why not, keys in a fixed order). Left and right modifier keys count as the same key."""
    names = []
    for k in keys:
        n = next((g for g, members in GROUPS.items() if k in members), k)
        if n not in names:
            names.append(n)
    for n in names:
        if n not in PAIRABLE:
            if n.startswith("f") and n[1:].isdigit():
                return False, f"{n.upper()} controls brightness, sound and other things on many laptops", names
            return False, f"{n.title()} types or does something else. Use Ctrl, Alt, Shift or the Windows key", names
    if len(names) != 2:
        return False, "Hold two different keys together", names
    if frozenset(names) in TAKEN:
        return False, TAKEN[frozenset(names)], names
    return True, "", sorted(names, key=("win", "ctrl", "alt", "shift").index)


class Machine:
    def __init__(self, hold=("win", "alt"), lock_key="space", clock=time.monotonic):
        self.clock = clock
        self.configure(hold, lock_key)
        self.down: set[str] = set()
        self.mode = "idle"          # idle | hold | free
        self.started = 0.0
        self.last_tap = -9.0
        self.rearmed = True         # hands-free: the hold keys must be released before they can stop it

    def configure(self, hold, lock_key="space"):
        self.hold, self.lock_key = list(hold), lock_key

    def _held(self) -> bool:
        return all(any(_is(k, n) for k in self.down) for n in self.hold)

    def _in_hold(self, key) -> bool:
        return any(_is(key, n) for n in self.hold)

    def reset(self):
        self.mode, self.rearmed = "idle", True

    def key(self, key: str, is_down: bool) -> tuple[list[str], bool]:
        """Returns (actions, swallow_this_key)."""
        now = self.clock()
        repeat = is_down and key in self.down
        if is_down:
            self.down.add(key)
        else:
            self.down.discard(key)
        single = len(self.hold) == 1 and self.hold[0] in ("capslock", "f9", "f8", "scrolllock", "pause")
        swallow = single and self._in_hold(key)
        if repeat:
            return [], swallow or (self.mode != "idle" and key == self.lock_key)

        if not is_down:
            if self.mode == "hold" and self._in_hold(key):
                self.mode = "idle"
                if now - self.started < TAP:
                    self.last_tap = now
                    return ["cancel"], swallow
                return ["stop"], swallow
            if self.mode == "free" and not any(self._in_hold(k) for k in self.down):
                self.rearmed = True
            return [], swallow

        # key down
        if key == "esc" and self.mode != "idle":
            self.reset()
            return ["cancel"], True
        if any(_is(k, "alt") for k in self.down) and any(_is(k, "shift") for k in self.down) and key in ("z", "x"):
            return ["paste_last" if key == "z" else "copy_last"], True
        if self.mode == "idle":
            if self._in_hold(key) and self._held():
                self.started = now
                if now - self.last_tap < DOUBLE:
                    self.mode, self.rearmed, self.last_tap = "free", False, -9.0
                    return ["start_free"], swallow
                self.mode = "hold"
                return ["start"], swallow
            return [], swallow
        if self.mode == "hold":
            if key == self.lock_key:
                self.mode, self.rearmed = "free", False
                return ["lock"], True
            if not self._in_hold(key):          # e.g. Win+Alt+R: the user meant another shortcut
                self.reset()
                return ["cancel"], False
            return [], swallow
        if self.mode == "free":
            if key == self.lock_key and self._held():
                self.reset()
                return ["stop"], True
            if self._in_hold(key) and self._held() and self.rearmed:
                self.reset()
                return ["stop"], swallow
        return [], swallow


# ------------------------------------------------------------------ Windows hook
VKNAME = {0xA2: "lctrl", 0xA3: "rctrl", 0x5B: "lwin", 0x5C: "rwin", 0xA4: "lalt", 0xA5: "ralt", 0xA0: "lshift", 0xA1: "rshift",
          0x20: "space", 0x1B: "esc", 0x14: "capslock", 0x91: "scrolllock", 0x13: "pause", 0x0D: "enter"}
VKNAME.update({0x70 + i: f"f{i + 1}" for i in range(12)})
VKNAME.update({ord(c.upper()): c for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
INJECTED = 0x10
DUMMY_VK = 0xE8     # unassigned key: tapping it while Win is down stops the Start menu from opening


class KBD(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class Hook:
    def __init__(self, on_action, hold=("win", "alt"), accept_injected: bool = False):
        self.machine = Machine(hold)
        self.on_action = on_action
        self.accept_injected = accept_injected    # tests only
        self.q: queue.Queue = queue.Queue()
        self.paused = False
        self._capture = None            # (callback, held keys, deadline) while a new shortcut is being recorded
        self._tid = 0
        self.ok = threading.Event()

    def capture(self, done, seconds: float = 10):
        """Record the next two keys. Every key is kept from Windows meanwhile; Esc or the time limit gives up."""
        self.machine.reset()
        self.machine.down.clear()
        self._capture = [done, [], time.monotonic() + seconds, False]

    def _record(self, name: str, down: bool) -> bool:
        """True when this key event belongs to the recording and must not reach Windows."""
        done, held, deadline, reported = self._capture
        if time.monotonic() > deadline:
            self._capture = None
            return False
        if down:
            if name == "esc":
                self._capture[3] = True
                self.q.put(lambda: done(None))
            elif not reported:
                if name not in held:
                    held.append(name)
                if len(held) == 2 or check_shortcut(held)[1].find("two different") < 0:
                    self._capture[3] = True
                    self.q.put(lambda keys=list(held): done(keys))
            if name not in held:
                held.append(name)
            return True
        if name in held:
            held.remove(name)
        if not held and self._capture[3]:
            self._capture = None
        return True

    def start(self):
        if os.name != "nt":
            return
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._dispatch, daemon=True).start()
        self.ok.wait(2)

    def stop(self):
        if self._tid:
            ctypes.windll.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)
        self.q.put(None)

    def _dispatch(self):
        while True:
            a = self.q.get()
            if a is None:
                return
            try:
                a() if callable(a) else self.on_action(a)
            except Exception:
                traceback.print_exc()

    def _run(self):
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, PROC, ctypes.c_void_p, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        swallowed: set[int] = set()

        def proc(code, wparam, lparam):
            try:
                if code == 0:
                    k = ctypes.cast(lparam, ctypes.POINTER(KBD)).contents
                    name = VKNAME.get(k.vkCode) or ("other" if k.vkCode != DUMMY_VK else None)
                    if self._capture and k.vkCode != DUMMY_VK and (self.accept_injected or not (k.flags & INJECTED)):
                        if self._record(VKNAME.get(k.vkCode, "that key"), wparam in (0x0100, 0x0104)):
                            return 1
                    if name and not self.paused and (self.accept_injected or not (k.flags & INJECTED)):
                        down = wparam in (0x0100, 0x0104)
                        self._prune(user32, name)
                        actions, eat = self.machine.key(name, down)
                        for a in actions:
                            self.q.put(a)
                        if any(a in ("start", "start_free", "lock") for a in actions) and any(n == "win" for n in self.machine.hold):
                            user32.keybd_event(DUMMY_VK, 0, 0, 0)
                            user32.keybd_event(DUMMY_VK, 0, 2, 0)
                        if down and eat:
                            swallowed.add(k.vkCode)
                            return 1
                        if not down and k.vkCode in swallowed:
                            swallowed.discard(k.vkCode)
                            return 1
            except Exception:
                traceback.print_exc()
            return user32.CallNextHookEx(None, code, wparam, lparam)

        self._proc = PROC(proc)
        self._tid = kernel32.GetCurrentThreadId()
        handle = user32.SetWindowsHookExW(13, self._proc, kernel32.GetModuleHandleW(None), 0)
        self.installed = bool(handle)
        self.ok.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnhookWindowsHookEx(ctypes.c_void_p(handle))

    def _prune(self, user32, current: str):
        """Drop keys whose release we never saw (lock screen, elevated window)."""
        if self.accept_injected:
            return
        inv = {v: k for k, v in VKNAME.items()}
        for k in list(self.machine.down):
            if k != current and k in inv and not (user32.GetAsyncKeyState(inv[k]) & 0x8000):
                self.machine.down.discard(k)
