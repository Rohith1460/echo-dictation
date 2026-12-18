"""Meaning guard: decide whether an edited text may replace the rule-corrected text.

Checks (cheap, deterministic, no model):
  1. numbers: nothing new may appear; nothing may vanish unless a backtrack cue explains one loss
  2. no new capitalised names that are absent from the raw text and the dictionary
  3. negations kept (repeats such as "I don't, I don't" count once)
  4. length ratio within bounds
  5. content-word coverage of the raw transcript
  6. output complete (terminal punctuation), no instruction echo, a question stays a question
  7. no phrase written where it was not said (words copied from elsewhere or made up)
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .rules import ONES, TENS, SCALES, _words_to_int

NEG = {"not", "no", "never", "don't", "doesn't", "didn't", "won't", "can't", "cannot", "isn't", "aren't", "wasn't", "shouldn't", "couldn't", "wouldn't", "without",
       "dont", "doesnt", "didnt", "wont", "cant", "isnt", "arent", "wasnt", "shouldnt", "couldnt", "wouldnt"}
CUE = re.compile(r"\b(actually|no wait|i mean|sorry|make that|scratch that|rather)\b", re.I)
STOP = set("a an the and or but so to of in on at for with is are was were be been it this that i you he she we they my your our their um uh like you know mean actually basically well".split())
FILL = {"comma", "period", "question", "mark", "exclamation", "point", "full", "stop", "colon", "semicolon", "new", "line", "paragraph", "literal", "p", "m", "am", "pm",
        "um", "uh", "uhm", "erm", "hmm", "like", "so", "well", "basically", "actually", "kind", "of", "i", "mean", "you", "know", "wait", "sorry", "make", "that", "scratch", "rather"}
INSTR = re.compile(r"(?i)^clean:|here(?:'s| is) the (?:cleaned|corrected|edited|rewritten)|as an ai|^sure[,!]")
HOMO = {"their": "there", "there": "their", "to": "too", "too": "to", "two": "to", "your": "you're", "its": "it's", "than": "then", "then": "than", "weather": "whether", "whether": "weather",
        "right": "write", "write": "right", "here": "hear", "hear": "here", "know": "no", "no": "know", "by": "buy", "buy": "by", "for": "four", "four": "for", "one": "won", "new": "knew", "knew": "new",
        "meat": "meet", "meet": "meat", "sea": "see", "see": "sea", "weak": "week", "week": "weak", "sail": "sale", "sale": "sail", "wood": "would", "would": "wood", "bee": "be", "be": "bee",
        "knot": "not", "male": "mail", "mail": "male", "plane": "plain", "plain": "plane", "hole": "whole", "whole": "hole", "piece": "peace", "peace": "piece", "bye": "by", "fore": "for", "won": "one",
        "except": "accept", "accept": "except", "effect": "affect", "affect": "effect", "advise": "advice", "advice": "advise", "loose": "lose", "lose": "loose", "quite": "quiet", "quiet": "quite"}
AMBIG = {1, 2, 4}  # one, two, four are often homophones (won, to or too, for)
NUMW = set(ONES) | set(TENS) | set(SCALES)
CLOCK = re.compile(r"(\d{1,2}):(\d{2})")


@dataclass
class Verdict:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    coverage: float = 1.0


def _words(s: str):
    return re.findall(r"[a-z0-9][a-z0-9'\-]*", s.lower())


def _runs(text: str):
    """Maximal runs of numbers: ('d', [digits]) for a digit token, ('w', [words]) for a run of number words."""
    toks = re.findall(r"\d+|[a-z']+", text.lower())
    runs, cur = [], []
    for t in toks + ["#"]:
        if t.isdigit():
            if cur:
                runs.append(("w", cur)); cur = []
            runs.append(("d", [t])); continue
        if t in NUMW or (t == "and" and cur):
            cur.append(t); continue
        while cur and cur[-1] == "and":
            cur.pop()
        if cur:
            for part in _split_clock(cur):
                runs.append(("w", part))
            cur = []
    return runs


SMALL = set(ONES[1:10]); BIG = set(ONES[10:]) | {t for t in TENS if t}


def _split_clock(toks):
    parts, cur = [], []
    for i, t in enumerate(toks):
        cur.append(t)
        if t in SMALL and i + 1 < len(toks) and toks[i + 1] in BIG | SMALL:
            parts.append(cur); cur = []
    if cur:
        parts.append(cur)
    return parts


def _run_values(run):
    kind, toks = run
    if kind == "d":
        v = int(toks[0]); return v, {v}
    sub = set()
    for i in range(len(toks)):
        for j in range(i + 1, len(toks) + 1):
            v = _words_to_int([t for t in toks[i:j] if t != "and"])
            if v is not None:
                sub.add(v)
    return _words_to_int([t for t in toks if t != "and"]), sub


def _prep(text: str) -> str:
    text = CLOCK.sub(lambda m: f"{m.group(1)} {m.group(2)}", text)
    # 4-digit tokens such as 1145 are clock times whose colon was lost; homophones before a scale word are number words
    text = re.sub(r"(\d{1,2})(\d{2})(?=\s*(?:am|pm|a m|p m|o'?clock|$))", lambda m: f"{m.group(1)} {m.group(2)}", text, flags=re.I)
    text = re.sub(r"(?:to|too)(?=\s+(?:hundred|thousand|million))", "two", text, flags=re.I)
    text = re.sub(r"(?:for|fore)(?=\s+(?:hundred|thousand|million))", "four", text, flags=re.I)
    return text


def _all_values(text: str) -> set[int]:
    vals = set()
    for r in _runs(_prep(text)):
        full, sub = _run_values(r)
        vals |= sub
        if full is not None:
            vals.add(full)
    return vals


def _neg_count(words: list[str]) -> int:
    n, last = 0, -9
    for i, w in enumerate(words):
        if w in NEG:
            if not (i - last <= 3 and words[last] == w):
                n += 1
            last = i
    return n


def _moved_in(rw: list[str], ew: list[str]) -> str | None:
    """The first run of three or more words the edit wrote that the speaker did not say at that spot."""
    key = lambda w: w.replace("'", "").replace("-", "")
    a, b = [key(w) for w in rw], [key(w) for w in ew]
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("equal", "delete"):
            continue
        said = a[max(0, i1 - 1):i2 + 1]
        new = [w for w in b[j1:j2] if not (w.isdigit() or w in NUMW or w in said
                                           or any(len(w) >= 4 and (x.startswith(w[:4]) or w.startswith(x[:4]) and len(x) >= 4) for x in said))]
        if len(new) >= 3 and len(new) > (i2 - i1) / 2:
            return " ".join(ew[j1:j2])
    return None


def check(raw: str, edited: str, dictionary_terms: set[str] | None = None) -> Verdict:
    reasons: list[str] = []
    dictionary_terms = {t.lower() for t in (dictionary_terms or set())}
    if not edited.strip():
        return Verdict(False, ["empty"], 0.0)
    raw_c = re.sub(r"\bno wait\b", " ", raw, flags=re.I)  # a backtrack cue is not a negation
    rw, ew = _words(raw), _words(edited)
    cue = bool(CUE.search(raw))

    # 1 numbers
    raw_vals, out_vals = _all_values(raw), _all_values(edited)
    new = [v for v in out_vals if v not in raw_vals]
    if new:
        reasons.append(f"new number {sorted(new)[0]}")
    failing = 0
    for r in _runs(_prep(raw)):
        kind, toks = r
        if kind == "d":
            if int(toks[0]) not in out_vals:
                failing += 1
            continue
        t = [x for x in toks if x != "and"]
        if not t or (len(t) == 1 and _words_to_int(t) in AMBIG):
            continue
        # the run is preserved if its words can be partitioned into spans whose values appear in the output
        ok = [False] * (len(t) + 1); ok[len(t)] = True
        for i in range(len(t) - 1, -1, -1):
            for j in range(i + 1, len(t) + 1):
                v = _words_to_int(t[i:j])
                if ok[j] and v is not None and (v in out_vals or (j - i == 1 and v in AMBIG)):
                    ok[i] = True; break
        if not ok[0]:
            failing += 1
    if failing > (1 if cue else 0):
        reasons.append(f"numbers dropped {failing}")

    # 2 new names
    raw_l = set(rw)
    for m in re.finditer(r"(?<![.?!]\s)(?<!^)\b[A-Z][a-zA-Z]{2,}\b", edited):
        w = m.group(0).lower()
        if w not in raw_l and w not in dictionary_terms and not any(w.startswith(r[:4]) for r in raw_l if len(r) >= 4):
            reasons.append(f"new name {m.group(0)}")
            break

    # 3 negations
    rn, on = _neg_count(_words(raw_c)), _neg_count(ew)
    if on < rn:
        reasons.append("negation dropped")
    elif on > rn:
        reasons.append("negation added")

    # 4 length
    if len(rw) >= 4:
        ratio = len(ew) / max(1, len(rw))
        if ratio < 0.3 or ratio > 1.5:
            reasons.append(f"length ratio {ratio:.2f}")

    # 5 coverage of content words
    content = [w for w in rw if w not in STOP and w not in FILL and not w.isdigit() and w not in NUMW]
    out_set = set(ew)
    cov = 1.0
    if content:
        covered = sum(1 for w in content if w in out_set or HOMO.get(w) in out_set or any(o.startswith(w[:4]) for o in out_set if len(w) >= 4))
        cov = covered / len(content)
    if cov < (0.55 if cue else 0.78):
        reasons.append(f"coverage {cov:.2f}")

    # 6 complete, not an answer, question stays a question
    if edited.strip()[-1] not in ".?!:;\")'" and len(ew) > 3:
        reasons.append("unfinished")
    if INSTR.search(edited) and not INSTR.search(raw):
        reasons.append("instruction echo")
    if raw.strip().endswith("?") and not edited.strip().endswith("?"):
        reasons.append("question lost")

    # 7 nothing written where it was not said
    phrase = _moved_in(rw, ew)
    if phrase:
        reasons.append(f"coverage: added words '{phrase}'")

    return Verdict(not reasons, reasons, cov)
