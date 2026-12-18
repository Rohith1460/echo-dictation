"""SQLite storage: history, dictionary, settings. One local file, no telemetry."""
from __future__ import annotations
import json, sqlite3, threading, time
from pathlib import Path
from .hotkey import check_shortcut

DEFAULTS = {"level": "medium", "hotkey": ["win", "alt"], "handsfree": ["win", "alt", "space"], "language": "en", "asr_model": "auto",
            "retention_days": 30, "offline_lock": True, "auto_insert": True, "sound": False, "dock": "bottom", "save_audio": False, "noise_filter": "off", "voice_lock": True,
            "check_updates": True, "mic_consent": "", "asr_provider": "local", "api_url": "https://api.openai.com/v1", "api_key": "", "api_asr_model": "gpt-4o-mini-transcribe", "api_clean_model": ""}


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript("""
            CREATE TABLE IF NOT EXISTS dictations(id INTEGER PRIMARY KEY, ts REAL, app TEXT, raw_text TEXT, rule_text TEXT, final_text TEXT,
                status TEXT, source TEXT, verdict TEXT, timings TEXT);
            CREATE TABLE IF NOT EXISTS dictionary(id INTEGER PRIMARY KEY, term TEXT, correction_from TEXT, priority INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
            """)
            # Ctrl+Win clashes with Windows shortcuts, so anyone still on that old default moves to Win+Alt
            row = self.db.execute("SELECT value FROM settings WHERE key='hotkey'").fetchone()
            if row and not check_shortcut(json.loads(row[0]))[0]:
                self.db.execute("DELETE FROM settings WHERE key IN ('hotkey','handsfree')")
            self.db.commit()
        self.purge()

    def settings(self) -> dict:
        with self.lock:
            rows = self.db.execute("SELECT key,value FROM settings").fetchall()
        s = dict(DEFAULTS)
        for r in rows:
            s[r["key"]] = json.loads(r["value"])
        return s

    def set_settings(self, patch: dict):
        with self.lock:
            for k, v in patch.items():
                if k in DEFAULTS:
                    self.db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))
            self.db.commit()
        return self.settings()

    def add_dictation(self, d: dict) -> int:
        with self.lock:
            cur = self.db.execute("INSERT INTO dictations(ts,app,raw_text,rule_text,final_text,status,source,verdict,timings) VALUES(?,?,?,?,?,?,?,?,?)",
                (time.time(), d.get("app", ""), d["raw"], d.get("rules", ""), d["text"], d.get("status", "ok"), d.get("source", ""), json.dumps(d.get("verdict", {})), json.dumps(d.get("timings", {}))))
            self.db.commit()
            return cur.lastrowid

    def history(self, limit=100, q: str = "") -> list[dict]:
        with self.lock:
            if q:
                rows = self.db.execute("SELECT * FROM dictations WHERE final_text LIKE ? OR raw_text LIKE ? ORDER BY ts DESC LIMIT ?", (f"%{q}%", f"%{q}%", limit)).fetchall()
            else:
                rows = self.db.execute("SELECT * FROM dictations ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r); d["verdict"] = json.loads(d["verdict"] or "{}"); d["timings"] = json.loads(d["timings"] or "{}"); out.append(d)
        return out

    def delete(self, id_: int | None = None):
        with self.lock:
            self.db.execute("DELETE FROM dictations" + (" WHERE id=?" if id_ is not None else ""), (id_,) if id_ is not None else ())
            self.db.commit()

    def purge(self):
        days = self.settings().get("retention_days", 30)
        if days and days > 0:
            with self.lock:
                self.db.execute("DELETE FROM dictations WHERE ts < ?", (time.time() - days * 86400,)); self.db.commit()

    def dictionary(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM dictionary ORDER BY priority DESC, id DESC").fetchall()]

    def upsert_word(self, term: str, frm: str = "", id_: int | None = None):
        with self.lock:
            if id_:
                self.db.execute("UPDATE dictionary SET term=?, correction_from=? WHERE id=?", (term, frm, id_))
            else:
                self.db.execute("INSERT INTO dictionary(term,correction_from) VALUES(?,?)", (term, frm))
            self.db.commit()

    def delete_word(self, id_: int):
        with self.lock:
            self.db.execute("DELETE FROM dictionary WHERE id=?", (id_,)); self.db.commit()

    def stats(self) -> dict:
        with self.lock:
            rows = self.db.execute("SELECT ts, final_text, raw_text, source, app, timings FROM dictations").fetchall()
        words = sum(len(r["final_text"].split()) for r in rows)
        days = sorted({time.strftime("%Y-%m-%d", time.localtime(r["ts"])) for r in rows})
        apps = {}
        for r in rows:
            apps[r["app"] or "unknown"] = apps.get(r["app"] or "unknown", 0) + 1
        return {"dictations": len(rows), "words": words, "days": len(days), "model_edits": sum(r["source"] == "model" for r in rows),
                "fallbacks": sum(r["source"] in ("rules", "mixed") for r in rows), "apps": apps}
