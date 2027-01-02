# -*- coding: utf-8 -*-
"""Numbers in speech and on screen, read alike: "one and a half million", "1.5M" and "1 500 000" are one number.

    tokens("five hundred baht")  -> ["500", "baht"]     words in lowercase, a number as digits
    said("1.5 million")          -> {1.5, 1500000.0}    every value the text can stand for

structure.py compares two takes with it, vp_scenes.py looks for a scene's number in the speech. Digits are read in any language, number words
in English and Russian (LANGUAGES).
"""
import re

from reels_common import NO_SPACE

LANGUAGES = ("en", "ru")
SMALL = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
SMALL.update({w: n * 10 for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)})
for _n, _forms in {  # Russian: 1-10, the tens, the hundreds, every case
        0: "\u043d\u043e\u043b\u044c \u043d\u0443\u043b\u044f",
        1: "\u043e\u0434\u0438\u043d \u043e\u0434\u043d\u0430 \u043e\u0434\u043d\u043e \u043e\u0434\u043d\u043e\u0433\u043e \u043e\u0434\u043d\u043e\u0439 \u043e\u0434\u043d\u043e\u043c\u0443 \u043e\u0434\u043d\u0438\u043c \u043e\u0434\u043d\u043e\u043c \u043e\u0434\u043d\u0443",
        1.5: "\u043f\u043e\u043b\u0442\u043e\u0440\u0430 \u043f\u043e\u043b\u0442\u043e\u0440\u044b \u043f\u043e\u043b\u0443\u0442\u043e\u0440\u0430",
        2: "\u0434\u0432\u0430 \u0434\u0432\u0435 \u0434\u0432\u0443\u0445 \u0434\u0432\u0443\u043c \u0434\u0432\u0443\u043c\u044f",
        3: "\u0442\u0440\u0438 \u0442\u0440\u0435\u0445 \u0442\u0440\u0435\u043c \u0442\u0440\u0435\u043c\u044f",
        4: "\u0447\u0435\u0442\u044b\u0440\u0435 \u0447\u0435\u0442\u044b\u0440\u0435\u0445 \u0447\u0435\u0442\u044b\u0440\u0435\u043c \u0447\u0435\u0442\u044b\u0440\u044c\u043c\u044f",
        5: "\u043f\u044f\u0442\u044c \u043f\u044f\u0442\u0438 \u043f\u044f\u0442\u044c\u044e",
        6: "\u0448\u0435\u0441\u0442\u044c \u0448\u0435\u0441\u0442\u0438 \u0448\u0435\u0441\u0442\u044c\u044e",
        7: "\u0441\u0435\u043c\u044c \u0441\u0435\u043c\u0438 \u0441\u0435\u043c\u044c\u044e",
        8: "\u0432\u043e\u0441\u0435\u043c\u044c \u0432\u043e\u0441\u044c\u043c\u0438 \u0432\u043e\u0441\u0435\u043c\u044c\u044e",
        9: "\u0434\u0435\u0432\u044f\u0442\u044c \u0434\u0435\u0432\u044f\u0442\u0438 \u0434\u0435\u0432\u044f\u0442\u044c\u044e",
        10: "\u0434\u0435\u0441\u044f\u0442\u044c \u0434\u0435\u0441\u044f\u0442\u0438 \u0434\u0435\u0441\u044f\u0442\u044c\u044e",
        40: "\u0441\u043e\u0440\u043e\u043a \u0441\u043e\u0440\u043e\u043a\u0430",
        50: "\u043f\u044f\u0442\u044c\u0434\u0435\u0441\u044f\u0442 \u043f\u044f\u0442\u0438\u0434\u0435\u0441\u044f\u0442\u0438",
        60: "\u0448\u0435\u0441\u0442\u044c\u0434\u0435\u0441\u044f\u0442 \u0448\u0435\u0441\u0442\u0438\u0434\u0435\u0441\u044f\u0442\u0438",
        70: "\u0441\u0435\u043c\u044c\u0434\u0435\u0441\u044f\u0442 \u0441\u0435\u043c\u0438\u0434\u0435\u0441\u044f\u0442\u0438",
        80: "\u0432\u043e\u0441\u0435\u043c\u044c\u0434\u0435\u0441\u044f\u0442 \u0432\u043e\u0441\u044c\u043c\u0438\u0434\u0435\u0441\u044f\u0442\u0438",
        90: "\u0434\u0435\u0432\u044f\u043d\u043e\u0441\u0442\u043e \u0434\u0435\u0432\u044f\u043d\u043e\u0441\u0442\u0430",
        100: "\u0441\u0442\u043e \u0441\u0442\u0430",
        200: "\u0434\u0432\u0435\u0441\u0442\u0438 \u0434\u0432\u0443\u0445\u0441\u043e\u0442",
        300: "\u0442\u0440\u0438\u0441\u0442\u0430 \u0442\u0440\u0435\u0445\u0441\u043e\u0442",
        400: "\u0447\u0435\u0442\u044b\u0440\u0435\u0441\u0442\u0430 \u0447\u0435\u0442\u044b\u0440\u0435\u0445\u0441\u043e\u0442",
        500: "\u043f\u044f\u0442\u044c\u0441\u043e\u0442 \u043f\u044f\u0442\u0438\u0441\u043e\u0442",
        600: "\u0448\u0435\u0441\u0442\u044c\u0441\u043e\u0442 \u0448\u0435\u0441\u0442\u0438\u0441\u043e\u0442",
        700: "\u0441\u0435\u043c\u044c\u0441\u043e\u0442 \u0441\u0435\u043c\u0438\u0441\u043e\u0442",
        800: "\u0432\u043e\u0441\u0435\u043c\u044c\u0441\u043e\u0442 \u0432\u043e\u0441\u044c\u043c\u0438\u0441\u043e\u0442",
        900: "\u0434\u0435\u0432\u044f\u0442\u044c\u0441\u043e\u0442 \u0434\u0435\u0432\u044f\u0442\u0438\u0441\u043e\u0442",
}.items():
    SMALL.update(dict.fromkeys(_forms.split(), _n))
for _n, _stem in {  # Russian: 11-20 and 30, one stem each
        11: "\u043e\u0434\u0438\u043d\u043d\u0430\u0434\u0446\u0430\u0442", 12: "\u0434\u0432\u0435\u043d\u0430\u0434\u0446\u0430\u0442",
        13: "\u0442\u0440\u0438\u043d\u0430\u0434\u0446\u0430\u0442", 14: "\u0447\u0435\u0442\u044b\u0440\u043d\u0430\u0434\u0446\u0430\u0442",
        15: "\u043f\u044f\u0442\u043d\u0430\u0434\u0446\u0430\u0442", 16: "\u0448\u0435\u0441\u0442\u043d\u0430\u0434\u0446\u0430\u0442",
        17: "\u0441\u0435\u043c\u043d\u0430\u0434\u0446\u0430\u0442", 18: "\u0432\u043e\u0441\u0435\u043c\u043d\u0430\u0434\u0446\u0430\u0442",
        19: "\u0434\u0435\u0432\u044f\u0442\u043d\u0430\u0434\u0446\u0430\u0442", 20: "\u0434\u0432\u0430\u0434\u0446\u0430\u0442",
        30: "\u0442\u0440\u0438\u0434\u0446\u0430\u0442",
}.items():
    SMALL.update({_stem + _end: _n for _end in ("\u044c", "\u0438", "\u044c\u044e")})
SCALE = re.compile(r"(?P<k>\u0442\u044b\u0441|\u0442\u044b\u0441\u044f\u0447\w{0,3}|thousands?)|"
                   r"(?P<m>\u043c\u043b\u043d|\u043c\u0438\u043b\u043b\u0438\u043e\u043d\w{0,3}|millions?|mln)|"
                   r"(?P<b>\u043c\u043b\u0440\u0434|\u043c\u0438\u043b\u043b\u0438\u0430\u0440\u0434\w{0,3}|billions?|bn)")
SCALES = {"k": 1e3, "m": 1e6, "b": 1e9}
# "the third one", Russian in any case: the place, known to said() only
ORDINALS = {w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
RU_STEMS = ("\u043f\u0435\u0440\u0432 \u0432\u0442\u043e\u0440 \u0442\u0440\u0435\u0442 \u0447\u0435\u0442\u0432\u0435\u0440\u0442 \u043f\u044f\u0442 "
            "\u0448\u0435\u0441\u0442 \u0441\u0435\u0434\u044c\u043c \u0432\u043e\u0441\u044c\u043c \u0434\u0435\u0432\u044f\u0442 \u0434\u0435\u0441\u044f\u0442").split()
RU_ENDINGS = ("\u044b\u0439 \u043e\u0439 \u0438\u0439 \u0430\u044f \u043e\u0435 \u044c\u0435 \u044c\u044f \u0443\u044e \u044c\u044e \u043e\u0433\u043e \u044c\u0435\u0433\u043e \u0435\u0439 \u044c\u0435\u0439 "
              "\u043e\u043c \u044c\u0435\u043c \u044b\u043c \u044c\u0438\u043c \u044b\u0435 \u044c\u0438 \u044b\u0445 \u044c\u0438\u0445").split()
RU_ORDINAL = re.compile(f"({'|'.join(RU_STEMS)})(?:{'|'.join(RU_ENDINGS)})")
HALF = (("and", "a", "half"), ("\u0441", "\u043f\u043e\u043b\u043e\u0432\u0438\u043d\u043e\u0439"))  # after a number: two and a half

# A space parts thousands only between whole groups of three: "1 500", not "2 50". Digits inside a name are no number (B2B, COVID-19).
GROUPS = re.compile(r"(?<![\w.,:])([1-9]\d{0,2})((?:[ \u00a0\u2009\u202f]\d{3})+)(?![\w]|[.,:]\d)")
BESIDE_SIGNS = re.compile(rf"(?<={NO_SPACE.pattern})(?=\d)|(?<=\d)(?={NO_SPACE.pattern})")  # Chinese, Thai: no space around a number
ATTACHED_K = re.compile(r"(?<=\d)[k\u043a](?!\w)")  # "10k": only right after the digits, or Russian "k" (to) would be a thousand
WORD = re.compile(r"[^\W\d_](?=[\w-]*\d)[\w-]*"  # a name with digits
                  r"|\d+(?:[.,]\d+)*|[^\W\d_]+(?:'[^\W\d_]+)*|[.,;:!?\u2026]")
DIGITS = re.compile(r"\d+(?:[.,]\d+)*$")


def _written(t):
    """"1,500" -> [1500, 1.5]: what a number in digits can mean, the likelier first; nothing for a date or a version ("1.2.3")."""
    parts = re.split(r"[.,]", t)
    whole, point = float("".join(parts)), float(f"{''.join(parts[:-1])}.{parts[-1]}") if len(parts) > 1 else None
    if point is None:
        return [whole]
    groups = parts[0] != "0" and len(parts[0]) <= 3 and all(len(p) == 3 for p in parts[1:])
    return [whole, point][:3 - len(parts) + 1] if groups else [point] if len(parts) == 2 else []


def _read(text):
    """The text in order: a word as (word, None), a number as (its digits, {values}); third: whether it is written in digits."""
    text = GROUPS.sub(lambda m: m[1] + re.sub(r"\D", "", m[2]), str(text or "").lower().replace("\u0451", "\u0435"))
    toks = WORD.findall(BESIDE_SIGNS.sub(" ", ATTACHED_K.sub(" \u0442\u044b\u0441", text)).replace("\u2019", "'").replace("\u02bc", "'"))
    out = []
    total = part = None  # thousands and up, and what is said after them
    size, values, digits = 0, set(), False  # a number word may still join the part when it is smaller than this; what the parts alone mean

    def flush():
        nonlocal total, part, size, values, digits
        if total is not None or part is not None:
            n = (total or 0) + (part or 0)
            out.append((f"{n:.10g}" if n < 1e10 else str(int(n)), values | {float(n)}, digits))
        total, part, size, values, digits = None, None, 0, set(), False

    k = 0
    while k < len(toks):
        t, after = toks[k], toks[k + 1] if k + 1 < len(toks) else ""
        k += 1
        scale = SCALE.fullmatch(t)
        half = next((h for h in HALF if part is not None and tuple(toks[k - 1:k - 1 + len(h)]) == h), None)
        if half:
            part, size = part + 0.5, 0
            k += len(half) - 1
        elif t in SMALL:
            n = SMALL[t]
            if part is not None and not (n and n < size):
                flush()
            part = (part or 0) + n
            size = 100 if n >= 100 else 10 if n >= 20 and n % 10 == 0 else 0
        elif t == "hundred" and (part is None or part < 100):
            part, size = (part or 1) * 100, 100
        elif DIGITS.match(t) and (means := _written(t)):
            if part is not None:
                flush()
            part, size, digits = means[0], 0, True
            values |= set(means)
        elif scale and (part is not None or len(t) > 3):  # "thousands", but not a lone "mln"
            by = SCALES[scale.lastgroup]
            n = part or 1
            values |= {n * by} | ({float(n)} | {v * by for v in values if v < by} if part is not None else set())
            total, part, size = (total or 0) + n * by, None, 0
        elif t == "and" and after in SMALL and (size == 100 or (part is None and total is not None)):
            pass  # a hundred and five, two thousand and six
        else:
            flush()
            if t[0].isalnum():
                out.append((t, None, False))
    flush()
    return out


def tokens(text):
    """The words of a text in lowercase without punctuation, each number as one token in digits."""
    return [t for t, _, _ in _read(text)]


def said(text):
    """Every value the numbers of a text can stand for: the whole, and the part before "thousand" or "million"."""
    out = set()
    for t, values, _ in _read(text):
        place = RU_ORDINAL.fullmatch(t)
        out |= values or ({float(ORDINALS[t])} if t in ORDINALS else {float(RU_STEMS.index(place[1]) + 1)} if place else set())
    return out


def in_digits(text):
    """[(the number, what it can mean)] of the numbers written in digits: a word like "one" counts nothing."""
    return [(t, values) for t, values, digits in _read(text) if digits]
