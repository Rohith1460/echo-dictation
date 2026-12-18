"""Echo desktop app: engine + localhost UI in one process, a WebView2 window, the floating pill and a tray icon.
Run: python app/main.py   (or double-click Echo.bat)"""
from __future__ import annotations
import os, secrets, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")


def tray_icon(on_open, on_pause, on_quit):
    try:
        import pystray
        from PIL import Image, ImageDraw
    except Exception:
        return None
    art = ROOT / "app" / "assets" / "mascot.png"
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.ellipse((4, 6, 60, 60), fill=(184, 164, 237, 255)); d.ellipse((20, 26, 28, 38), fill=(10, 10, 10, 255)); d.ellipse((36, 26, 44, 38), fill=(10, 10, 10, 255))
    d.arc((22, 34, 42, 48), 20, 160, fill=(10, 10, 10, 255), width=3)
    if art.exists():
        img = Image.open(art).convert("RGBA").resize((64, 64), Image.LANCZOS)
    menu = pystray.Menu(pystray.MenuItem("Open Echo", lambda: on_open(), default=True),
                        pystray.MenuItem("Pause dictation", lambda i, it: on_pause(), checked=lambda it: on_pause.paused),
                        pystray.MenuItem("Quit", lambda: on_quit()))
    return pystray.Icon("echo", img, "Echo", menu)


def main():
    from echo.overlay import set_dpi_aware
    set_dpi_aware()
    import ctypes
    ctypes.windll.kernel32.CreateMutexW(None, False, "EchoSingleInstance")
    already = ctypes.windll.kernel32.GetLastError() == 183
    show = ctypes.windll.kernel32.CreateEventW(None, False, False, "EchoShowWindow")
    if already:      # a second hook would insert twice: ask the running app to open its window instead
        ctypes.windll.kernel32.SetEvent(show)
        return
    import webview
    from server.server import make_server
    token = secrets.token_urlsafe(32)         # new every start; other programs and users on this PC do not have it
    srv = make_server(0, hotkey=True, data_dir=os.environ.get("ECHO_DATA"), token=token)   # ECHO_DATA is set by Echo.exe
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    from server.server import H
    engine = H.engine
    base = f"http://127.0.0.1:{port}"

    try:
        import ctypes
        scale = ctypes.windll.user32.GetDpiForSystem() / 96.0
        sw, sh = ctypes.windll.user32.GetSystemMetrics(0) / scale, ctypes.windll.user32.GetSystemMetrics(1) / scale
    except Exception:
        sw, sh = 1920, 1080
    w = int(min(1200, sw * 0.86, sh * 0.86 * 1.6))
    h = int(w / 1.6)                                # wide, 16:10
    background = "--background" in sys.argv       # started with Windows: stay in the tray
    main_win = webview.create_window("Echo", f"{base}/?t={token}", width=w, height=h, min_size=(720, 520), background_color="#fffaf0", hidden=background)

    def toggle_pause():
        engine.m_pause_set(not engine.paused)
        toggle_pause.paused = engine.paused
    toggle_pause.paused = False

    def open_window():
        main_win.show(); main_win.restore()

    icon = tray_icon(open_window, toggle_pause, lambda: (icon.stop(), os._exit(0)))
    if icon:
        threading.Thread(target=icon.run, daemon=True).start()

        def keep_running():      # closing the window leaves Echo in the tray, so dictation keeps working
            main_win.hide()
            return False
        main_win.events.closing += keep_running

    def wait_for_show():
        while ctypes.windll.kernel32.WaitForSingleObject(show, 0xFFFFFFFF) == 0:
            open_window()
    threading.Thread(target=wait_for_show, daemon=True).start()
    webview.start(gui="edgechromium", debug=False)
    os._exit(0)


if __name__ == "__main__":
    main()
