"""Phraser inference: rules -> T5 (CTranslate2 int8 or torch) -> guard -> fallback.

phrase(raw, level) returns a dict:
  raw, rules, text, source ('model' | 'rules' | 'raw'), verdict {ok, reasons, coverage}, ms
Levels: none (raw as heard), light (rules only), medium (model with guard).
"""
from __future__ import annotations
import os
import re
import time
from pathlib import Path

from . import rules as R
from .guard import check

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "clean: "
MAX_WORDS = 45  # words per block fed to the model


def sanitize(text: str) -> str:
    """Drop recogniser artefacts: bracketed tags such as [BLANK_AUDIO] or (music), and stray symbol runs like //."""
    t = re.sub(r"\[[^\]]{0,40}\]|\([^)]{0,40}\)", " ", text)
    t = re.sub(r"(?<!\S)[^\w\s.,?!;:'\"\-]+(?!\S)", " ", t)
    t = re.sub(r"[/\|*#~^_=<>]{2,}", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def normalise_for_model(text: str) -> str:
    """Match the training input style: lowercase, punctuation stripped (spoken words stay)."""
    t = text.lower()
    t = re.sub(r"[,.?!;:\"]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def split_blocks(text: str, max_words: int = MAX_WORDS) -> list[str]:
    """Split on paragraph cues first, then into word blocks (prefer sentence-ish boundaries)."""
    words = text.split()
    blocks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words:
            blocks.append(" ".join(cur)); cur = []
    if cur:
        blocks.append(" ".join(cur))
    return blocks


class Phraser:
    def __init__(self, model_dir: str | None = None, device: str = "auto", dictionary: list[tuple[str, str]] | None = None, pack_dirs=()):
        self.dictionary = dictionary or []
        self.normalise = False  # feed the recogniser text as it is: capitalised names are a useful cue
        self.model_dir = Path(model_dir) if model_dir else ROOT / "models" / "phraser-t5-ct2"
        self.backend = None
        self._tok = None
        self._ct2 = None
        self.remote = None
        self.version = 0
        # an explicit model folder (evaluation) means exactly that model
        self.pack_dirs = [] if model_dir else [ROOT / "models", *pack_dirs]
        self._load(device)

    # ------------------------------------------------------------- loading
    def _load(self, device: str):
        """Packed model first (a newer one in the user's folder wins), then the unpacked folder used while developing."""
        try:
            from tokenizers import Tokenizer
            import ctranslate2
            from echo import pack
            from .cuda import cuda_usable
            found = pack.newest(self.pack_dirs)
            if found:
                files, self.version = found
                tok, extra = Tokenizer.from_str(files.pop("tokenizer.json").decode("utf-8")), {"files": files}
            else:
                tok, extra = Tokenizer.from_file(str(ROOT / "models" / "phraser-t5" / "tokenizer.json")), {}
            tok.no_padding(); tok.enable_truncation(160)
            self._tok = tok
            probe = tok.encode(PREFIX + "hello").tokens
            for dev in ["cuda", "cpu"] if device in ("auto", "cuda") and cuda_usable() else ["cpu"]:
                try:
                    tr = ctranslate2.Translator(str(self.model_dir) if not extra else "phraser", device=dev, compute_type="int8" if dev == "cpu" else "float16",
                                                inter_threads=1, intra_threads=max(2, (os.cpu_count() or 4) // 2), **extra)
                    tr.translate_batch([probe], max_decoding_length=4)     # self-test: CUDA libs can fail only here
                    self._ct2, self.backend = tr, f"ctranslate2-{dev}"
                    return
                except Exception as e:
                    self.error = f"ct2 {dev}: {str(e)[:100]}"
        except Exception as e:          # no model: rules only
            self.error = f"model: {e}"

    @property
    def ready(self) -> bool:
        return self.backend is not None or self.remote is not None

    # ------------------------------------------------------------- model call
    def generate(self, blocks: list[str]) -> list[str]:
        if not blocks:
            return []
        if self.remote:                 # the user's own text service
            return [self.remote(b) for b in blocks]
        toks = [self._tok.encode(PREFIX + b).tokens for b in blocks]
        res = self._ct2.translate_batch(toks, beam_size=2, max_decoding_length=170, repetition_penalty=1.0)
        return [self._tok.decode([self._tok.token_to_id(t) for t in r.hypotheses[0]], skip_special_tokens=True).strip() for r in res]

    # ------------------------------------------------------------- public API
    def phrase(self, raw: str, level: str = "medium") -> dict:
        t0 = time.perf_counter()
        raw = sanitize(raw)
        res = {"raw": raw, "rules": "", "text": raw, "source": "raw", "verdict": {"ok": True, "reasons": [], "coverage": 1.0}, "ms": 0}
        if not raw or level == "none":
            res["text"] = raw
            return res
        rule_text = R.phrase(raw, "light" if level == "light" else "medium", self.dictionary)
        res["rules"] = rule_text
        if level == "light" or not self.ready:
            res.update(text=rule_text, source="rules")
            res["ms"] = int((time.perf_counter() - t0) * 1000)
            return res

        # paragraph cues are structural: split first, model each paragraph
        paras = re.split(r"\b(?:new paragraph)\b", raw, flags=re.I)
        out_paras, ok_all, reasons, covs, used_model = [], True, [], [], False
        for para in paras:
            para = para.strip()
            if not para:
                continue
            lines = re.split(r"\b(?:new line)\b", para, flags=re.I)
            out_lines = []
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                norm = normalise_for_model(line) if self.normalise else line
                blocks = split_blocks(norm)
                outs = self.generate(blocks)
                edited = " ".join(outs)
                edited = R.apply_dictionary(edited, self.dictionary)
                v = check(norm, edited, {d for _, d in self.dictionary})
                if v.ok:
                    out_lines.append(edited); used_model = True
                else:
                    ok_all = False; reasons += v.reasons
                    out_lines.append(R.phrase(line, "medium", self.dictionary))
                covs.append(v.coverage)
            out_paras.append("\n".join(out_lines))
        text = "\n\n".join(out_paras)
        res["text"] = text
        res["source"] = "model" if used_model and ok_all else ("rules" if not used_model else "mixed")
        res["verdict"] = {"ok": ok_all, "reasons": sorted(set(reasons)), "coverage": round(min(covs) if covs else 1.0, 3)}
        res["ms"] = int((time.perf_counter() - t0) * 1000)
        return res


if __name__ == "__main__":
    import json, sys
    p = Phraser()
    print("backend:", p.backend)
    for s in sys.argv[1:] or ["um so i think we should meet at two actually three tomorrow with john"]:
        print(json.dumps(p.phrase(s), indent=1))
