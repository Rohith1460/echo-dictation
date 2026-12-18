"""JSON-RPC 2.0 over stdio (newline-delimited). Used by the Electron shell. No network port is opened.
Run: python -m echo"""
import json, sys, threading, traceback
from .core import Engine

out_lock = threading.Lock()


def send(obj):
    with out_lock:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n"); sys.stdout.flush()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    eng = Engine(emit=lambda e, p: send({"jsonrpc": "2.0", "method": e, "params": p}), desktop=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            send({"jsonrpc": "2.0", "error": {"code": -32700, "message": "parse error"}, "id": None}); continue

        def run(req=req):
            try:
                res = eng.call(req["method"], req.get("params") or {})
                send({"jsonrpc": "2.0", "id": req.get("id"), "result": res})
            except Exception as e:
                traceback.print_exc(file=sys.stderr)
                send({"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32000, "message": str(e)}})
        threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    main()
