"""Localhost server for the Echo UI. Binds 127.0.0.1 only.
 GET  /            UI files (app/ui)
 POST /rpc         {method, params} -> engine.call
 GET  /events      Server-Sent Events: session.state, audio.level, result.final ...
Run: python -m server.server [--port 8765] [--no-hotkey]"""
from __future__ import annotations
import argparse, json, mimetypes, queue, secrets, sys, threading, traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "app" / "ui"
subs: list[queue.Queue] = []
subs_lock = threading.Lock()


def broadcast(event, params):
    msg = f"event: {event}\ndata: {json.dumps(params, default=str)}\n\n".encode()
    with subs_lock:
        for q in list(subs):
            try:
                q.put_nowait(msg)
            except queue.Full:
                pass


class H(BaseHTTPRequestHandler):
    engine = None
    token = ""      # set by the desktop app: then only its own window, which holds the cookie, is served
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body: bytes, ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    def _trusted(self) -> bool:
        if not self.token:
            return True
        cookies = SimpleCookie(self.headers.get("Cookie") or "")
        return "echo" in cookies and secrets.compare_digest(cookies["echo"].value.encode(), self.token.encode())

    def do_GET(self):
        if not self._local():           # also stops other sites reaching us through a look-alike host name
            return self._send(403, b"{}")
        url = urlparse(self.path)
        path = url.path
        if self.token and path == "/" and url.query == "t=" + self.token:
            return self._send(303, b"", "text/plain", {"Location": "/", "Set-Cookie": f"echo={self.token}; HttpOnly; SameSite=Strict; Path=/"})
        if path == "/events":
            return self._events() if self._trusted() else self._send(403, b"{}")
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        f = (UI / rel).resolve()
        if UI not in f.parents and f != UI or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if f.suffix == ".woff2":
            ctype = "font/woff2"
        self._send(200, f.read_bytes(), ctype + ("; charset=utf-8" if ctype.startswith(("text", "application/javascript")) else ""))

    def _local(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        origin = self.headers.get("Origin")
        return host in ("127.0.0.1", "localhost") and (not origin or origin.split("//")[-1] == self.headers.get("Host"))

    def do_POST(self):
        if not self._local() or not self._trusted():
            self.close_connection = True      # the request body is not read
            return self._send(403, b"{}")
        if urlparse(self.path).path != "/rpc":
            return self._send(404, b"{}")
        n = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(n) or b"{}")
            res = self.engine.call(req["method"], req.get("params") or {})
            self._send(200, json.dumps({"result": res}, default=str, ensure_ascii=False).encode())
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            self._send(200, json.dumps({"error": {"message": str(e)}}).encode())

    def _events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-store"); self.send_header("Connection", "keep-alive")
        self.end_headers()
        q: queue.Queue = queue.Queue(maxsize=200)
        with subs_lock:
            subs.append(q)
        try:
            self.wfile.write(b": hello\n\n"); self.wfile.flush()
            while True:
                try:
                    self.wfile.write(q.get(timeout=15)); self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": ping\n\n"); self.wfile.flush()
        except Exception:
            pass
        finally:
            with subs_lock:
                if q in subs:
                    subs.remove(q)


def make_server(port=0, hotkey=True, data_dir=None, token=""):
    from echo.core import Engine
    H.engine = Engine(emit=broadcast, data_dir=data_dir, desktop=hotkey)
    H.token = token
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.daemon_threads = True
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8765); ap.add_argument("--no-hotkey", action="store_true"); ap.add_argument("--data-dir", default=None); a = ap.parse_args()
    srv = make_server(a.port, hotkey=not a.no_hotkey, data_dir=a.data_dir)
    print(f"Echo UI on http://127.0.0.1:{srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
