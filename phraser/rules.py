"""Rule-based Phraser (baseline A and fallback for the guard).

Pipeline: spoken punctuation -> fillers -> stutter repeats -> backtrack ->
number words -> dictionary -> sentence casing and end punctuation.
Pure Python, no dependencies, deterministic.
"""
from __future__ import annotations
import re

FILLERS = [
    r"you know what i mean", r"you know", r"i mean", r"kind of like", r"sort of like",
    r"um+", r"uh+", r"uhm+", r"erm+", r"er", r"ah+", r"hmm+", r"like", r"basically",
    r"actually basically", r"so yeah", r"you see",
]
# "like", "basically", "i mean" are only dropped when set off as fillers (see _drop_fillers)
HARD_FILLERS = {"um", "uh", "uhm", "erm", "er", "ah", "hmm", "umm", "uhh", "mm"}
SOFT_FILLERS = ["you know what i mean", "you know", "i mean", "kind of like", "sort of like", "so yeah", "you see", "basically"]

SPOKEN = [
    (r"\bnew paragraph\b", "\n\n"),
    (r"\bnew line\b", "\n"),
    (r"\bquestion mark\b", "?"),
    (r"\bexclamation (?:mark|point)\b", "!"),
    (r"\bfull stop\b", "."),
    (r"\bperiod\b(?=\s|$)", "."),
    (r"\bcomma\b", ","),
    (r"\bsemicolon\b", ";"),
    (r"\bcolon\b", ":"),
    (r"\bopen quote\b", '"'),
    (r"\bclose quote\b", '"'),
]

BACKTRACK = re.compile(
    r"\b(?P<a>(?:\w+[\w'\-]*\s+){0,3}?\w+[\w'\-]*)\s*,?\s*(?:no wait|i mean|sorry|actually|rather|scratch that|make that|no)\s*,?\s+(?P<b>\w+[\w'\-]*)\b",
    re.I,
)

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
NUM_WORDS = set(ONES) | set(TENS) | set(SCALES) | {"and"}
# single small numbers stay words in running prose ("one of them")
KEEP_WORD_UNDER = 10


def _words_to_int(tokens: list[str]) -> int | None:
    total, cur = 0, 0
    for t in tokens:
        if t == "and":
            continue
        if t in ONES:
            cur += ONES.index(t)
        elif t in TENS:
            cur += TENS[t]
        elif t == "hundred":
            cur = max(cur, 1) * 100
        elif t in ("thousand", "million"):
            total += max(cur, 1) * SCALES[t]
            cur = 0
        else:
            return None
    return total + cur


def numbers_to_digits(text: str, small: bool = False) -> str:
    toks = text.split(" ")
    out, i = [], 0
    while i < len(toks):
        w = toks[i].lower().strip(",.?!")
        if w in ONES or w in TENS or w in SCALES:
            j = i
            seq = []
            while j < len(toks):
                wj = toks[j].lower().strip(",.?!")
                if wj in NUM_WORDS and (wj != "and" or (j + 1 < len(toks) and toks[j + 1].lower().strip(",.?!") in NUM_WORDS and seq)):
                    seq.append(wj)
                    j += 1
                else:
                    break
            val = _words_to_int(seq)
            tail = toks[j - 1][len(toks[j - 1].rstrip(",.?!")):] if j > i else ""
            if val is not None and (small or val >= KEEP_WORD_UNDER or len(seq) > 1 or _next_is_unit(toks, j)):
                out.append(str(val) + tail)
            else:
                out.extend(toks[i:j])
            i = j
        else:
            out.append(toks[i])
            i += 1
    return " ".join(out)


UNITS = {"am", "pm", "percent", "dollars", "rupees", "minutes", "hours", "days", "kg", "km", "people", "items", "pages", "times", "o'clock"}


def _next_is_unit(toks, j):
    return j < len(toks) and toks[j].lower().strip(",.?!") in UNITS


def apply_spoken(text: str) -> str:
    # "literal comma" keeps the word
    keep = {}
    def hold(m):
        k = f"\x00{len(keep)}\x00"
        keep[k] = m.group(1)
        return k
    text = re.sub(r"\bliteral (\w+(?: \w+)?)\b", hold, text, flags=re.I)
    for pat, rep in SPOKEN:
        text = re.sub(pat, rep, text, flags=re.I)
    text = re.sub(r"\s+([,.;:?!])", r"\1", text)
    text = re.sub(r"\s*\n\s*", lambda m: m.group(0).strip(" ") if "\n" in m.group(0) else " ", text)
    for k, v in keep.items():
        text = text.replace(k, v)
    return text


def drop_fillers(text: str) -> str:
    def hard(m):
        return ""
    text = re.sub(r"\b(?:" + "|".join(sorted(HARD_FILLERS, key=len, reverse=True)) + r")\b[,.]?\s*", hard, text, flags=re.I)
    for f in SOFT_FILLERS:
        # only when set off by commas or at a clause edge
        text = re.sub(rf"(?:(?<=,)|^|(?<=\.)|(?<=\s)){f}\s*,\s*", "", text, flags=re.I)
        text = re.sub(rf",\s*{f}(?=[,.?!]|$)", "", text, flags=re.I)
    text = re.sub(r"\b(\w+)(?:\s+like,?)\s+(?=\w)", lambda m: m.group(0) if False else m.group(1) + " ", text) if re.search(r",\s*like,", text) else text
    return re.sub(r"\s{2,}", " ", text).strip()


def collapse_repeats(text: str) -> str:
    # "i i think", "the the", "i think i think" (2-3 word phrases)
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"\b((?:\w+[\w'\-]*\s+){1,3}?)\1+", r"\1", text, flags=re.I)
        text = re.sub(r"\b(\w+[\w'\-]*)(?:\s*,?\s+\1\b)+", r"\1", text, flags=re.I)
    return text


def backtrack(text: str) -> str:
    """'at two actually three' -> 'at three'. Only when both sides share a slot (number or same-length word)."""
    def sub(m):
        a_words = m.group("a").split()
        b = m.group("b")
        last = a_words[-1]
        is_num = lambda w: w.lower().strip(",.") in NUM_WORDS or w.strip(",.").isdigit()
        if is_num(last) and is_num(b):
            return " ".join(a_words[:-1] + [b])
        trigger = re.search(r"(no wait|scratch that|make that|sorry|rather)", m.group(0), re.I)
        if trigger and len(a_words) >= 1:
            return " ".join(a_words[:-1] + [b])
        return m.group(0)
    return BACKTRACK.sub(sub, text)


def apply_dictionary(text: str, entries: list[tuple[str, str]] | None) -> str:
    if not entries:
        return text
    for src, dst in sorted(entries, key=lambda e: -len(e[0])):
        text = re.sub(rf"(?<!\w){re.escape(src)}(?!\w)", dst, text, flags=re.I)
    return text


def sentence_case(text: str) -> str:
    text = re.sub(r"\bi\b", "I", text)
    text = re.sub(r"\bi'(m|ll|ve|d)\b", lambda m: "I'" + m.group(1), text)
    parts = re.split(r"(\n+|(?<=[.?!])\s+)", text)
    out = []
    for p in parts:
        if p and not p.isspace() and not p.startswith("\n"):
            p = p[0].upper() + p[1:]
        out.append(p)
    text = "".join(out)
    text = text.strip()
    if text and text[-1] not in ".?!:;\"":
        q = re.match(r"(?i)^(what|why|how|when|where|who|which|do|does|did|can|could|would|will|is|are|was|were|should|have|has)\b", text.split("\n")[-1].strip())
        text += "?" if q else "."
    return text


def phrase(text: str, level: str = "medium", dictionary: list[tuple[str, str]] | None = None) -> str:
    """level: none | light | medium"""
    if level == "none" or not text.strip():
        return text.strip()
    text = re.sub(r"oclock", "o'clock", text, flags=re.I)
    t = " " + text.strip() + " "
    t = apply_spoken(t.strip())
    t = drop_fillers(t)
    t = collapse_repeats(t)
    if level == "medium":
        t = backtrack(t)
        t = numbers_to_digits(t)
    t = apply_dictionary(t, dictionary)
    t = re.sub(r"\s+", " ", t.replace("\n", "\x01")).replace("\x01", "\n").strip()
    t = re.sub(r" ?\n ?", "\n", t)
    t = re.sub(r"\s+([,.;:?!])", r"\1", t)
    return sentence_case(t)


if __name__ == "__main__":
    for s in ["um so i think we should meet at two actually three tomorrow",
              "hey john comma can you send me the report new line thanks",
              "i i want to to go to the store you know and buy twenty five apples"]:
        print(phrase(s))
