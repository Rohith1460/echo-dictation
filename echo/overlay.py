"""Floating status pill: a per-pixel transparent Win32 layered window drawn with Pillow.

Only the pill itself is on screen (no window box), it never takes focus, and every change
(size, colour, content) is animated with springs and cross-fades."""
from __future__ import annotations
import ctypes, math, os, threading, time, traceback
from ctypes import wintypes
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
CANVAS_W, CANVAS_H = 380, 84          # logical px; transparent except for the pill
SS = 2                                 # supersampling for smooth edges

DARK, CANVAS, MINT, CORAL, LAV, SOFT = (10, 26, 26), (255, 250, 240), (164, 212, 197), (255, 107, 90), (184, 164, 237), (160, 168, 168)
ERR_BG = (52, 24, 20)


class Spring:
    def __init__(self, v, k=320.0, c=30.0):
        self.v = self.t = float(v); self.d = 0.0; self.k, self.c = k, c

    def step(self, dt):
        for _ in range(4):
            h = dt / 4
            self.d += (self.k * (self.t - self.v) - self.c * self.d) * h
            self.v += self.d * h
        return self.v

    @property
    def moving(self):
        return abs(self.t - self.v) > 0.15 or abs(self.d) > 0.6


class PillModel:
    """State and animation, independent of Windows so it can be rendered and tested anywhere."""
    SIZES = {"idle": (44, 10), "hover": (176, 36), "arming": (92, 36), "recording": (140, 38), "locked": (180, 40), "busy": (84, 36),
             "done": (118, 36), "copied": (112, 36), "error": (172, 36), "hidden": (0, 0)}
    HOLD_TIME = {"done": 1.6, "copied": 2.2, "error": 3.2}

    def __init__(self, hint="Hold Win + Alt"):
        self.hint = hint
        self.state, self.prev, self.since = "idle", "idle", 0.0
        self.message = ""
        self.hover = False
        self.level = 0.0
        self.bars = [0.0] * 14
        self.w, self.h = Spring(44), Spring(10)
        self.fade = Spring(1.0, 260, 32)
        self.opacity = Spring(1.0, 200, 28)
        self.bg = np.array(DARK, float)
        self.t = 0.0

    @property
    def shown(self):
        return "hover" if self.state == "idle" and self.hover else self.state

    def set(self, state, message=""):
        before = self.shown
        self.state, self.message, self.since = state, message, self.t
        self._retarget(before)

    def set_hover(self, on):
        if on != self.hover:
            before = self.shown
            self.hover = on
            self._retarget(before)

    def _retarget(self, before):
        now = self.shown
        if now != before:
            self.prev = before
            self.fade.v, self.fade.t, self.fade.d = 0.0, 1.0, 0.0
        w, h = self.SIZES[now]
        self.w.t, self.h.t = w, h
        self.opacity.t = 0.0 if now == "hidden" else 1.0

    def step(self, dt):
        self.t += dt
        if self.state in self.HOLD_TIME and self.t - self.since > self.HOLD_TIME[self.state]:
            self.set("idle")
        self.w.step(dt); self.h.step(dt); self.fade.step(dt); self.opacity.step(dt)
        target = np.array(ERR_BG if self.state == "error" else DARK, float)
        self.bg += (target - self.bg) * min(1.0, dt * 12)
        n = len(self.bars)
        for i in range(n):
            env = 1.0 - abs(i - (n - 1) / 2) / n
            goal = self.level * env * (0.55 + 0.45 * math.sin(self.t * 13 + i * 1.9) ** 2)
            self.bars[i] += (goal - self.bars[i]) * min(1.0, dt * (22 if goal > self.bars[i] else 9))
        self.level *= max(0.0, 1 - dt * 3)

    @property
    def animating(self):
        return (self.shown in ("arming", "recording", "locked", "busy", "error") or self.state in self.HOLD_TIME
                or self.w.moving or self.h.moving or abs(1 - self.fade.v) > 0.01 or abs(self.opacity.t - self.opacity.v) > 0.01)


class Renderer:
    def __init__(self, scale=1.0):
        self.s = scale * SS
        self.scale = scale
        self._fonts = {}

    def font(self, size):
        key = int(round(size * self.s))
        if key not in self._fonts:
            for p in (ROOT / "app/ui/fonts/Inter-latin.woff2", Path("C:/Windows/Fonts/seguisb.ttf"), Path("C:/Windows/Fonts/segoeui.ttf")):
                try:
                    f = ImageFont.truetype(str(p), key)
                    try:
                        f.set_variation_by_axes([520])
                    except Exception:
                        pass
                    self._fonts[key] = f
                    break
                except Exception:
                    continue
            else:
                self._fonts[key] = ImageFont.load_default()
        return self._fonts[key]

    def content(self, m: PillModel, state: str, d: ImageDraw.ImageDraw, cx, cy, w, h, a):
        s = self.s
        col = lambda c, k=1.0: (*c, int(255 * a * k))
        L, R = cx - w / 2, cx + w / 2

        def text(x, msg, c=CANVAS, size=12.5, anchor="mm"):
            d.text((x, cy), msg, font=self.font(size), fill=col(c), anchor=anchor)

        def mic(x, c):
            lw = max(1, int(1.6 * s))
            d.rounded_rectangle([x - 3 * s, cy - 8 * s, x + 3 * s, cy + 2 * s], radius=3 * s, outline=col(c), width=lw)
            d.arc([x - 6 * s, cy - 6 * s, x + 6 * s, cy + 6 * s], 20, 160, fill=col(c), width=lw)
            d.line([x, cy + 6 * s, x, cy + 9 * s], fill=col(c), width=lw)

        def bars(x0, x1, c):
            n = len(m.bars)
            step = (x1 - x0) / n
            for i, v in enumerate(m.bars):
                bh = (3 + min(1.0, v) * 20) * s
                x = x0 + step * (i + 0.5)
                d.rounded_rectangle([x - 1.4 * s, cy - bh / 2, x + 1.4 * s, cy + bh / 2], radius=1.4 * s, fill=col(c))

        if state == "hover":
            mic(L + 22 * s, SOFT)
            text(L + 36 * s, m.hint, anchor="lm")
        elif state == "arming":
            for i in range(3):
                k = 0.35 + 0.35 * (1 + math.sin(m.t * 9 - i)) / 2
                x = cx + (i - 1) * 10 * s
                d.ellipse([x - 2.5 * s, cy - 2.5 * s, x + 2.5 * s, cy + 2.5 * s], fill=col(SOFT, k + 0.3))
        elif state == "recording":
            pulse = 1 + 0.18 * math.sin(m.t * 5)
            r = 4 * s * pulse
            d.ellipse([L + 18 * s - r, cy - r, L + 18 * s + r, cy + r], fill=col(CORAL))
            bars(L + 32 * s, R - 14 * s, MINT)
        elif state == "locked":
            x = L + 22 * s
            d.ellipse([x - 12 * s, cy - 12 * s, x + 12 * s, cy + 12 * s], fill=col(CANVAS, 0.14))
            for sg in (1, -1):
                d.line([x - 4 * s, cy - 4 * s * sg, x + 4 * s, cy + 4 * s * sg], fill=col(CANVAS), width=int(1.8 * s))
            bars(L + 42 * s, R - 42 * s, MINT)
            x = R - 22 * s
            d.ellipse([x - 12 * s, cy - 12 * s, x + 12 * s, cy + 12 * s], fill=col(CORAL))
            d.rounded_rectangle([x - 4 * s, cy - 4 * s, x + 4 * s, cy + 4 * s], radius=1.5 * s, fill=col(CANVAS))
        elif state == "busy":
            for i in range(3):
                ph = math.sin(m.t * 8 - i * 0.9)
                x, y = cx + (i - 1) * 12 * s, cy - max(0, ph) * 4 * s
                d.ellipse([x - 3 * s, y - 3 * s, x + 3 * s, y + 3 * s], fill=col(LAV, 0.55 + 0.45 * max(0, ph)))
        elif state in ("done", "copied"):
            k = min(1.0, (m.t - m.since) / 0.28)
            x = L + 24 * s
            pts = [(x - 6 * s, cy), (x - 2 * s, cy + 4 * s), (x + 6 * s, cy - 5 * s)]
            if k > 0:
                a1 = min(1.0, k * 2)
                p1 = (pts[0][0] + (pts[1][0] - pts[0][0]) * a1, pts[0][1] + (pts[1][1] - pts[0][1]) * a1)
                d.line([pts[0], p1], fill=col(MINT), width=int(2.2 * s))
            if k > 0.5:
                a2 = (k - 0.5) * 2
                p2 = (pts[1][0] + (pts[2][0] - pts[1][0]) * a2, pts[1][1] + (pts[2][1] - pts[1][1]) * a2)
                d.line([pts[1], p2], fill=col(MINT), width=int(2.2 * s))
            text(L + 40 * s, "Inserted" if state == "done" else "Copied", anchor="lm")
        elif state == "error":
            x = L + 22 * s
            d.ellipse([x - 8 * s, cy - 8 * s, x + 8 * s, cy + 8 * s], fill=col(CORAL))
            d.line([x, cy - 4 * s, x, cy + 1 * s], fill=col(CANVAS), width=int(2 * s))
            d.ellipse([x - 1.2 * s, cy + 3 * s, x + 1.2 * s, cy + 5.4 * s], fill=col(CANVAS))
            text(L + 38 * s, m.message or "Something went wrong", anchor="lm")

    def frame(self, m: PillModel) -> Image.Image:
        s = self.s
        W, H = int(CANVAS_W * s), int(CANVAS_H * s)
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        op = max(0.0, min(1.0, m.opacity.v))
        w, h = max(0.0, m.w.v) * s, max(0.0, m.h.v) * s
        shake = math.sin((m.t - m.since) * 42) * 5 * s * max(0, 0.4 - (m.t - m.since)) if m.state == "error" else 0
        cx, cy = W / 2 + shake, H - 14 * s - max(h, 10 * s) / 2
        if w > 2 and h > 2 and op > 0.01:
            d = ImageDraw.Draw(img)
            box = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
            for i, al in ((3, 14), (2, 20), (1, 30)):      # soft drop shadow
                d.rounded_rectangle([box[0] - i * s, box[1] - i * s + 3 * s, box[2] + i * s, box[3] + i * s + 3 * s], radius=h / 2 + i * s, fill=(0, 0, 0, int(al * op)))
            d.rounded_rectangle(box, radius=h / 2, fill=(*[int(v) for v in m.bg], int(244 * op)), outline=(255, 250, 240, int(38 * op)), width=max(1, int(s)))
            f = max(0.0, min(1.0, m.fade.v))
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            if f < 0.5 and m.prev != m.shown:
                self.content(m, m.prev, ld, cx, cy, w, h, (1 - f * 2) * op)
            else:
                self.content(m, m.shown, ld, cx, cy + (1 - f) * 6 * s, w, h, max(0.0, f * 2 - 1) * op)
            mask = Image.new("L", (W, H), 0)
            ImageDraw.Draw(mask).rounded_rectangle(box, radius=h / 2, fill=255)
            layer.putalpha(Image.fromarray((np.asarray(layer.getchannel("A"), np.uint16) * np.asarray(mask, np.uint16) // 255).astype(np.uint8)))
            img = Image.alpha_composite(img, layer)
        return img.resize((W // SS, H // SS), Image.BOX)


# ------------------------------------------------------------------ Win32 window
if os.name == "nt":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    H_ = ctypes.c_void_p
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, H_, H_, H_]
    user32.GetDC.restype = H_
    user32.GetDC.argtypes = [H_]
    user32.ReleaseDC.argtypes = [H_, H_]
    gdi32.CreateCompatibleDC.restype = H_
    gdi32.CreateCompatibleDC.argtypes = [H_]
    gdi32.CreateDIBSection.restype = H_
    gdi32.CreateDIBSection.argtypes = [H_, H_, wintypes.UINT, ctypes.POINTER(H_), H_, wintypes.DWORD]
    gdi32.SelectObject.restype = H_
    gdi32.SelectObject.argtypes = [H_, H_]
    kernel32.GetModuleHandleW.restype = H_
    user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, H_, H_, H_, H_, H_, wintypes.DWORD, H_, wintypes.DWORD]


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", ctypes.c_void_p), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", ctypes.c_void_p),
                ("hIcon", ctypes.c_void_p), ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p), ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def set_dpi_aware():
    if os.name == "nt":
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # per monitor v2
        except Exception:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                pass


class FlowBar:
    """on_click(zone) with zone in {'start', 'stop', 'cancel'}."""

    def __init__(self, on_click=None, hint="Hold Win + Alt"):
        self.model = PillModel(hint)
        self.on_click = on_click or (lambda zone: None)
        self.lock = threading.Lock()
        self.hwnd = None
        self.dock = "bottom"
        self._alive = True

    # thread-safe API used by the engine
    def set(self, state, message=""):
        with self.lock:
            if state == self.model.state and state not in ("done", "copied", "error"):
                return
            if state == "arming" or (state == "recording" and self.model.state == "idle"):
                self._place_pending = True
            self.model.set(state, message)

    def level(self, v):
        with self.lock:
            self.model.level = max(self.model.level, float(v))

    def set_hint(self, text):
        self.model.hint = text

    def start(self):
        if os.name == "nt":
            threading.Thread(target=self._run, daemon=True).start()

    def close(self):
        self._alive = False

    # ---- window
    def _monitor(self):
        pt = wintypes.POINT(); user32.GetCursorPos(ctypes.byref(pt))
        user32.MonitorFromPoint.restype = ctypes.c_void_p
        mon = user32.MonitorFromPoint(pt, 2)
        mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        user32.GetMonitorInfoW(ctypes.c_void_p(mon), ctypes.byref(mi))
        dx, dy = ctypes.c_uint(96), ctypes.c_uint(96)
        try:
            ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(mon), 0, ctypes.byref(dx), ctypes.byref(dy))
        except Exception:
            pass
        return mi.rcWork, dx.value / 96.0

    def _place(self):
        work, scale = self._monitor()
        if not hasattr(self, "renderer") or abs(self.renderer.scale - scale) > 0.01:
            self.renderer = Renderer(scale)
        w, h = int(CANVAS_W * self.renderer.s) // SS, int(CANVAS_H * self.renderer.s) // SS
        self.pos = (work.left + (work.right - work.left - w) // 2, work.bottom - h)
        self.size = (w, h)

    def _push(self, img: Image.Image):
        a = np.array(img, np.uint16)
        alpha = a[..., 3:4]
        bgra = np.empty(a.shape, np.uint8)
        bgra[..., :3] = (a[..., 2::-1] * alpha // 255).astype(np.uint8)
        bgra[..., 3] = alpha[..., 0].astype(np.uint8)
        w, h = img.size
        screen = user32.GetDC(None)
        mem = gdi32.CreateCompatibleDC(screen)
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        bmp = gdi32.CreateDIBSection(screen, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
        ctypes.memmove(bits, bgra.ctypes.data, bgra.nbytes)
        old = gdi32.SelectObject(mem, bmp)
        size = wintypes.SIZE(w, h); src = wintypes.POINT(0, 0); dst = wintypes.POINT(*self.pos)
        blend = (ctypes.c_ubyte * 4)(0, 0, 255, 1)
        user32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(dst), ctypes.byref(size), mem, ctypes.byref(src), 0, ctypes.byref(blend), 2)
        gdi32.SelectObject(mem, old); gdi32.DeleteObject(ctypes.c_void_p(bmp)); gdi32.DeleteDC(ctypes.c_void_p(mem)); user32.ReleaseDC(None, screen)

    def _pill_rect(self):
        """Current pill rectangle in screen pixels."""
        k = self.renderer.scale
        w, h = max(self.model.w.v, 60) * k, max(self.model.h.v, 18) * k
        cx = self.pos[0] + self.size[0] / 2
        bottom = self.pos[1] + self.size[1] - 14 * k
        return cx - w / 2, bottom - h, cx + w / 2, bottom

    def _clicked(self, x):
        state = self.model.shown
        L, _, R, _ = self._pill_rect()
        k = self.renderer.scale
        if state in ("hover", "idle"):
            self.on_click("start")
        elif state == "locked":
            if x < L + 40 * k:
                self.on_click("cancel")
            elif x > R - 40 * k:
                self.on_click("stop")
        elif state == "recording":
            self.on_click("stop")

    def _run(self):
        try:
            def proc(hwnd, msg, wp, lp):
                if msg == 0x0021:          # WM_MOUSEACTIVATE
                    return 3               # MA_NOACTIVATE: the target app keeps focus
                if msg == 0x0202:          # WM_LBUTTONUP
                    x = ctypes.c_short(lp & 0xFFFF).value + self.pos[0]
                    try:
                        self._clicked(x)
                    except Exception:
                        traceback.print_exc()
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wp, lp)

            self._proc = WNDPROC(proc)
            hinst = kernel32.GetModuleHandleW(None)
            wc = WNDCLASS()
            wc.lpfnWndProc = ctypes.cast(self._proc, ctypes.c_void_p)
            wc.hInstance = hinst
            wc.lpszClassName = "EchoPill"
            user32.LoadCursorW.restype = ctypes.c_void_p
            wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32649))
            user32.RegisterClassW(ctypes.byref(wc))
            self._place()
            ex = 0x00080000 | 0x00000008 | 0x00000080 | 0x08000000     # layered, topmost, toolwindow, noactivate
            self.hwnd = user32.CreateWindowExW(ex, "EchoPill", "Echo pill", 0x80000000, self.pos[0], self.pos[1], *self.size, None, None, hinst, None)
            user32.ShowWindow(self.hwnd, 8)
            msg = wintypes.MSG()
            last = time.perf_counter()
            dirty = True
            n = 0
            ctypes.windll.winmm.timeBeginPeriod(1)
            while self._alive:
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    user32.TranslateMessage(ctypes.byref(msg)); user32.DispatchMessageW(ctypes.byref(msg))
                now = time.perf_counter()
                dt, last = min(0.05, now - last), now
                pt = wintypes.POINT(); user32.GetCursorPos(ctypes.byref(pt))
                L, T, R, B = self._pill_rect()
                with self.lock:
                    self.model.set_hover(L - 6 <= pt.x <= R + 6 and T - 6 <= pt.y <= B + 6)
                    if getattr(self, "_place_pending", False):
                        self._place_pending = False; self._place(); dirty = True
                    self.model.step(dt)
                    anim = self.model.animating
                    img = self.renderer.frame(self.model) if anim or dirty else None
                if img is not None:
                    self._push(img)
                dirty = anim          # one extra frame after motion ends so the final pose is exact
                n += 1
                if n % 120 == 0:
                    user32.SetWindowPos(self.hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0013)    # stay above other topmost windows
                time.sleep(max(0.0, (1 / 60 if anim else 1 / 25) - (time.perf_counter() - now)))
            user32.DestroyWindow(self.hwnd)
        except Exception:
            traceback.print_exc()
