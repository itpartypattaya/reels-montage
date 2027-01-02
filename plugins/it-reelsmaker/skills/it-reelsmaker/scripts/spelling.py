"""How names are written: "epstor" is said, App Store is what a caption shows.

    found(["iz", "epstora."], "ru") -> [Found(lo=1, hi=2, text="App Store.", sure=True, ...)]

The lists are tables that anybody can edit, names/ru.txt and names/en.txt. A line holds the name as
its owner writes it, the way it is written in Russian when somebody asks for that, its kind, the
heard forms that mean nothing else (`sure`) and those that are also ordinary words (`ask`): a zoom
of a lens, a cloud in the sky. The first are replaced by the code. Of the second the words around
decide, names/near-ru.txt and near-en.txt: "sozvonimsya v zume" is Zoom, "zum obektiva" is not.
Where nothing near tells, or it speaks for both, the agent is asked.

A Russian form stands for its cases: "v Feysbuke" is "v Facebook", and a name written in Russian
keeps its ending, "Elona Maska" is "Ilona Maska". A plural of a Latin name is left alone: "kupili
iPhone" is not "kupili ayfony". "=" before a form means this form and no endings.

Only the standard library. The tables came from the author's other video plugin (MIT): names of generators are left out
here, and ordinary-*.txt are words of two free dictionaries (names/LICENSE-*.txt).
"""

from __future__ import annotations

import functools
import hashlib
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, NamedTuple

import ear

LISTS = Path(__file__).with_name("names")
MODES = ("official", "russian", "heard")
SURNAME = ("\u044b\u043c",)  # "s Durovym"
# In small letters these are English words, also inside of Russian speech.
WORDS = {
    "IT",
    "Word",
    "Meta",
    "Cursor",
    "Whisper",
    "Canon",
    "Oracle",
    "Apple",
    "Windows",
    "Threads",
    "Premiere",
}
FIXED = "\u0435\u0438\u043e\u0443\u044b\u044d\u044e"  # a word with such an end does not change
CORE = re.compile(r"^(\W*)(.*?)(\W*)$", re.DOTALL)
CYRILLIC = re.compile("[\u0430-\u044f\u0451]", re.IGNORECASE)


class Found(NamedTuple):
    lo: int
    hi: int  # words [lo, hi)
    text: str  # what to write in their place
    sure: bool
    name: str = ""  # of the lists, as its owner writes it; "" for the words of the person


class Entry(NamedTuple):
    name: str
    russian: str
    kind: str
    sure: tuple[str, ...]
    ask: tuple[str, ...]


@functools.cache
def entries(lang: str) -> tuple[Entry, ...]:
    out = []
    for line in (LISTS / f"{lang}.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cells = [cell.strip() for cell in line.split("\t")]
        name, russian, kind, sure, ask = cells + [""] * (5 - len(cells))  # editors trim the ends
        out.append(Entry(name, russian, kind, _forms(sure), _forms(ask)))
    return tuple(out)


def _forms(cell: str) -> tuple[str, ...]:
    return tuple(form.strip() for form in cell.split(",") if form.strip())


def stamp() -> str:
    """Marks the forms of the lists: the words that sound like them have to be found anew."""
    forms = [form for lang in ("ru", "en") for one in entries(lang) for form in one.sure + one.ask]
    return hashlib.sha256("|".join(sorted(forms)).encode()).hexdigest()[:12]


def _parts(text: str) -> tuple[str, ...]:
    """ "Chat-dzhipiti" and "chat dzhipiti" are said alike."""
    return tuple(part for part in re.split(r"[\s/-]+", text.lower().replace("\u0451", "\u0435")) if part)


# --- endings ----------------------------------------------------------------------------------


def _stem(word: str) -> str:
    if word.lower() == "\u043f\u0430\u0432\u0435\u043b":  # Pavla, Pavlu
        return word[:-2] + "\u043b"
    return word[:-1] if word[-1:] in "\u0430\u044f\u0439\u044c" else word


def _endings(form: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The endings of one thing and of many: "figma" is said "figmoy" and never "figmom", or "ya ne
    soryu" would be a name."""
    hard = "\u0438" if form[-2 if form[-1] == "\u0430" else -1 :][0] in "\u0433\u043a\u0445\u0436\u0448\u0447\u0449" else "\u044b"
    hush = form[-2 if form[-1] == "\u0430" else -1 :][0] in "\u0436\u0448\u0447\u0449\u0446"
    if form[-1] == "\u0430":
        return (hard, "\u0435", "\u0443", "\u0435\u0439" if hush else "\u043e\u0439"), (hard, "\u0430\u043c", "\u0430\u043c\u0438", "\u0430\u0445")
    if form[-1] == "\u044f":
        return ("\u0438", "\u0435", "\u044e", "\u0435\u0439"), ("\u0438", "\u044f\u043c", "\u044f\u043c\u0438", "\u044f\u0445")
    if form[-1] in "\u0439\u044c":
        return ("\u044f", "\u044e", "\u0435\u043c", "\u0435", "\u0438"), ("\u0438", "\u0435\u0432", "\u0435\u0439", "\u044f\u043c", "\u044f\u043c\u0438", "\u044f\u0445")
    return ("\u0430", "\u0443", "\u0435\u043c" if hush else "\u043e\u043c", "\u0435"), (hard, "\u043e\u0432", "\u0430\u043c", "\u0430\u043c\u0438", "\u0430\u0445")


def _tail(said: str, form: str) -> str | None:
    """The ending with which this word of a form is said: "" for the form itself, None when it is
    another word."""
    if said == form:
        return ""
    if not CYRILLIC.search(form) or form[-1] in FIXED:
        return None
    stem = _stem(form)
    tail = said[len(stem) :]
    one, many = _endings(form)
    return tail if said.startswith(stem) and tail in one + many + SURNAME else None


def _ended(word: str, tail: str) -> str:
    return _stem(word) + tail if tail else word


def _in_its_case(said: str, name: str) -> str:
    """ "Kodekse" for "kodekse", where names are written in Russian; "sonnete" is "sonete" too."""
    if not CYRILLIC.search(name) or name[-1] in FIXED or name.isupper():
        return name
    stem = _stem(name)
    for end in _endings(name.lower())[0]:
        if said.endswith(end) and ear.sound(said[: -len(end)]) == ear.sound(stem):
            return stem + end
    return name


class _Rule(NamedTuple):
    form: tuple[str, ...]
    name: str
    sure: bool
    exact: bool
    entry: Entry | None = None  # None for the words of the person
    foreign: bool = False  # the name itself, written in small letters in Russian speech


def _read(said: list[str], rule: _Rule) -> str | None:
    """The name for these words, or None when they are something else."""
    if len(said) != len(rule.form):
        return None
    if rule.exact:
        if tuple(said) != rule.form:
            return None
        return _in_its_case(said[0], rule.name) if rule.entry and len(said) == 1 else rule.name
    tails = [_tail(*pair) for pair in zip(said, rule.form)]
    return None if None in tails else _with_tails(tails, rule)


def _with_tails(tails: list[str], rule: _Rule) -> str | None:
    """The name for a form said with these endings, or None when it is not said so."""
    written = rule.name.split()
    if CYRILLIC.search(rule.name):  # such a name keeps its endings
        if len(written) == len(tails):
            return " ".join(_ended(*pair) for pair in zip(written, tails))
        if any(tails[:-1]) or tails[-1] in SURNAME:
            return None
        return " ".join([*written[:-1], _ended(written[-1], tails[-1])])
    # Reels, Shorts, Threads are many in English too.
    many = rule.name.endswith("s")
    for tail, form in zip(tails, rule.form):
        if tail:
            one, more = _endings(form)
            if tail not in (one + more if many else one):
                return None
    return rule.name


# --- finding ----------------------------------------------------------------------------------


def found(
    words: list[str],
    lang: str | None,
    mode: str = "official",
    own: dict[str, list[str]] | None = None,
    brand: str = "",
    instruction: str = "",
    meant: dict[str, bool] | None = None,
) -> list[Found]:
    """Names among the words as they were heard, from left to right, the longest first.

    `own` are the words of the person, {as it is written: [as it is heard]}: they go before the
    lists, and so does the name of the brand, which is never rewritten. A name that the
    `instruction` speaks of is no longer a question. Nor is one that the person has answered about,
    `meant`: {name: whether the word is this name wherever nothing else tells}."""
    if mode == "heard":
        return []
    spoken = {_parts(name) for name in mentioned(instruction)}
    first = _sorted(
        _Rule(_parts(form.lstrip("=")), name, True, form.startswith("="))
        for name, forms in (own or {}).items()
        for form in [f"={name}", *forms]
    )
    rules = _rules(lang or "", mode)
    kept = {_parts(brand)} if brand else set()
    said = [_parts(CORE.fullmatch(word)[2]) for word in words]
    heard = ears(lang or "", mode)

    def exact(*at: Any) -> Named | None:
        """Or a longer name that begins just so: "yandeks dzhepiti" is not Yandeks and a word."""
        if name := _match(*at, first, rules, spoken, kept):
            return name
        parts = at[-1]
        longer = len(parts) > 1 and (parts[0], len(parts)) in heard.rules
        return by_ear(*at, heard, spoken, _others()) if longer else None

    out = _walk(words, said, 0, len(words), exact)
    # What is left between them, by the sound.
    known = [(0, 0), *((one.lo, one.hi) for one, _ in out), (len(words), len(words))]
    for (_, lo), (hi, _) in zip(known, known[1:]):
        out += _walk(words, said, lo, hi, lambda *at: by_ear(*at, heard, spoken, _others()))
    out.sort(key=lambda one: one[0].lo)

    def settled(talk: set[str]) -> list[Named]:
        each = [
            (_settled(one, entry, out, words, said, lang or "", talk), entry) for one, entry in out
        ]
        return [(one, entry) for one, entry in each if one]

    sure = {(entry.kind, entry.name) for one, entry in settled(set()) if one.sure and entry}
    kinds = [kind for kind, _ in sure]
    talk = {kind for kind in kinds if kinds.count(kind) > 1}  # ChatGPT alone is in any talk
    shown = []
    for one, entry in settled(talk):
        name = entry.name if entry else ""
        answer = None if one.sure else (meant or {}).get(name)
        if answer is not False and one.text not in ("", _shown(words, one)):
            shown.append(one._replace(sure=one.sure or bool(answer), name=name))
    return shown


@functools.cache
def known() -> frozenset[str]:
    """All the names of the lists."""
    return frozenset(entry.name for lang in ("ru", "en") for entry in entries(lang))


def _shown(words: list[str], one: Found) -> str:
    return " ".join(words[one.lo : one.hi])


Named = tuple[Found, "Entry | None"]


def _walk(
    words: list[str],
    said: list[tuple[str, ...]],
    first: int,
    last: int,
    match: Callable[[list[str], int, int, list[str]], Named | None],
) -> list[Named]:
    """What `match` finds among words [first, last), the longest first."""
    out, i = [], first
    while i < last:
        name = None
        for hi in range(min(last, i + 6), i, -1):
            parts = [part for word in said[i:hi] for part in word]
            if not parts or not said[i] or not said[hi - 1]:
                continue
            # "Chat. Dzhi pi ti" is two sentences.
            if any(CORE.fullmatch(word)[3] for word in words[i : hi - 1]):
                continue
            if name := match(words, i, hi, parts):
                break
        if name:
            out.append(name)
        i = name[0].hi if name else i + 1
    return out


# --- what stands near -------------------------------------------------------------------------

FAR = 8  # words on each side at most: further on it is about something else
ENDS = re.compile(r"[.!?…]\W*$")
TOOLS = ("service", "ai", "social")  # spoken of together


@functools.cache
def _near(lang: str) -> dict[str, tuple[tuple[str, ...], tuple[str, ...]]]:
    """{name: (what is near the name, what is near the word)}"""
    out = {}
    for line in (LISTS / f"near-{lang}.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            name, yes, no = (line.split("\t") + ["", ""])[:3]
            out[name.strip()] = _forms(yes), _forms(no)
    return out


def _cues(name: str, lang: str) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    """What the word is without a hint, "!" the name, "~" the word, "" nobody knows, "?" the word
    unless the talk names other such things; what speaks for the name and what for the word. An
    English word may be said in Russian speech as well."""
    for each in dict.fromkeys((lang.lower().partition("-")[0], "en")):
        for usual in ("!", "~", "?", ""):
            if found := _near(each).get(usual + name):
                return usual, *found
    return "", (), ()


def _settled(
    one: Found,
    entry: Entry | None,
    names: list[tuple[Found, Entry | None]],
    words: list[str],
    said: list[tuple[str, ...]],
    lang: str,
    talk: set[str],
) -> Found | None:
    """A question answered by its sentence: a sure name, or None for an ordinary word. `talk` are
    the kinds of which two names are sure among all the words."""
    usual, yes, no = _cues(entry.name, lang) if entry else ("", (), ())
    if entry is None or (one.sure and usual not in ("!", "?")):
        return one
    first, last = one.lo, one.hi
    while first > max(0, one.lo - FAR) and not ENDS.search(words[first - 1]):
        first -= 1
    while last < min(len(words), one.hi + FAR) and not ENDS.search(words[last - 1]):
        last += 1
    begins = first == 0 or bool(ENDS.search(words[first - 1]))
    before = ["^"] * begins + [part for word in said[first : one.lo] for part in word]
    after = [part for word in said[one.hi : last] for part in word]
    for_name = max((_stands(cue, before, after) for cue in yes), default=0)
    for_word = max((_stands(cue, before, after) for cue in no), default=0)
    beside = any(
        other.sure
        and first <= other.lo < last
        and known is not None
        and known.name != entry.name
        and (known.kind == entry.kind or {known.kind, entry.kind} <= set(TOOLS))
        for other, known in names
    )
    if usual == "?":
        if one.sure:  # the instruction speaks of Codex, and this one is "kodeks chesti"
            return None if for_word > max(for_name, 1) else one
        # "Limit" stands in a law too. Without a hint a lawyer is not asked about each "kodeks".
        if for_name <= for_word:
            hinted = for_name == for_word and (for_name or entry.kind in talk)
            return one if hinted else None
        return one._replace(sure=for_name > 1)
    if usual != "~":  # "Discord threads" are no Threads
        for_name = max(for_name, int(beside))
    if for_name == for_word and (for_name or usual != "~"):
        return one
    return one._replace(sure=True) if for_name > for_word else None


def _stands(cue: str, before: list[str], after: list[str]) -> int:
    """How well this cue fits, 0 when it does not. "sozvon" is a word that begins so, "=par" this
    very word, "na _" the words right beside, "^" the beginning of the sentence, and "+_ mone" says
    more than all the others."""
    whole, weight = cue.startswith("="), 1 + cue.startswith("+")
    cue = cue.lstrip("=+")
    if "_" not in cue:
        near = [*before, *after]
        return weight * any(word == cue if whole else word.startswith(cue) for word in near)
    left, right = (list(_parts(side)) for side in cue.split("_"))
    beside = before[len(before) - len(left) :] == left and after[: len(right)] == right
    return weight * beside


def _match(
    words: list[str],
    lo: int,
    hi: int,
    parts: list[str],
    first: dict[tuple[str, int], list[_Rule]],
    rules: dict[tuple[str, int], list[_Rule]],
    spoken: set[tuple[str, ...]],
    kept: set[tuple[str, ...]],
) -> Named | None:
    """A name whose form is in the lists just so. The words of the person go first."""
    if tuple(parts) in kept:
        return Found(lo, hi, "", True), None
    place = parts[0][0], len(parts)
    for rule in [*first.get(place, ()), *rules.get(place, ())]:
        written = _read(parts, rule)
        if written is None or (rule.foreign and _quoted(words, lo, hi)):
            continue
        return _found(words, lo, hi, written, rule, spoken), rule.entry
    return None


def _quoted(words: list[str], lo: int, hi: int) -> bool:
    """English words around: "in a word" inside of Russian speech is no program."""
    near = [*words[max(0, lo - 1) : lo], *words[hi : hi + 1]]
    return words[lo][:1].islower() and any(re.search("[a-z]", word) for word in near)


def _found(
    words: list[str], lo: int, hi: int, written: str, rule: _Rule, spoken: set[tuple[str, ...]]
) -> Found:
    before, after = CORE.fullmatch(words[lo])[1], CORE.fullmatch(words[hi - 1])[3]
    one = rule.entry  # "pro Germesa" settles "germesom" too
    ways = {_parts(form.lstrip("=")) for form in (one.name, *one.ask)} if one else set()
    sure = rule.sure or any(
        name in ways or _parts(rule.name) == name or _read(list(name), rule) is not None
        for name in spoken
    )
    if rule.name.isalpha() and rule.name.islower() and CORE.fullmatch(words[lo])[2][:1].isupper():
        written = written[0].upper() + written[1:]  # "Dedlayn" begins a sentence
    return Found(lo, hi, f"{before}{written}{after}", sure)


@functools.cache
def _others() -> frozenset[str]:
    """What sounds like a name of the lists and is none: ordinary words, and people in any case."""
    out = set(ear.ordinary())
    for name in ear.lines("people.txt"):
        out.add(name)
        if CYRILLIC.search(name) and name[-1] not in FIXED:
            out |= {_stem(name) + end for ends in _endings(name) for end in ends}
    return frozenset(out)


class Ears(NamedTuple):
    words: ear.Ear  # each word of a form by itself
    joined: ear.Ear  # whole forms without the spaces: "len kedin", "kanvapra"
    rules: dict[tuple[str, int], list[_Rule]]  # by the first word of the form
    whole: dict[str, _Rule]


@functools.cache
def ears(lang: str, mode: str) -> Ears:
    rules = [rule for each in _rules(lang, mode).values() for rule in each if not rule.exact]

    def tails(form: str) -> tuple[str, tuple[str, ...]]:
        if not CYRILLIC.search(form) or form[-1] in FIXED:
            return form, ()
        one, many = _endings(form)
        return _stem(form), tuple(dict.fromkeys(one + many + SURNAME))

    by_first: dict[tuple[str, int], list[_Rule]] = {}
    whole: dict[str, _Rule] = {}
    for rule in rules:
        by_first.setdefault((rule.form[0], len(rule.form)), []).append(rule)
        whole.setdefault("".join(rule.form), rule)
    return Ears(
        ear.Ear({word for rule in rules for word in rule.form}, tails),
        ear.Ear([form for form in whole if len(ear.sound(form)) >= ear.LONG], tails),
        by_first,
        whole,
    )


def by_ear(
    words: list[str],
    lo: int,
    hi: int,
    parts: list[str],
    ears: Ears,
    spoken: set[tuple[str, ...]],
    ordinary: frozenset[str],
) -> Named | None:
    """The name nearest by its sound, when these are not words that anybody says. Of two as near a
    question goes first."""
    if len(parts) > 4 or any(part.endswith(("'s", "’s")) for part in parts):  # "OpenAI's"
        return None
    fits: list[tuple[int, bool, tuple[str, ...], str, _Rule]] = []
    like = [{one.form: one for one in ears.words.like(part)} for part in parts]
    for form in like[0]:
        for rule in ears.rules.get((form, len(parts)), ()):
            pairs = [near.get(word) for near, word in zip(like, rule.form)]
            if None in pairs:
                continue
            sounds = [len(ear.sound(word)) for word in rule.form]
            apart = sum(one.apart for one in pairs)
            if sum(sounds) < ear.SHORT or apart > 1 + (sum(sounds) >= 12):
                continue
            other = [part for part, word in zip(parts, rule.form) if part != word]
            if all(part in ordinary for part in other):
                continue
            written = _with_tails([one.tail for one in pairs], rule)
            if written is not None:
                fits.append((apart, rule.sure, rule.form, written, rule))
    if fits:
        *_, written, rule = min(fits, key=lambda fit: fit[:4])
        return _found(words, lo, hi, written, rule, spoken), rule.entry
    if len(parts) > 1 and any(len(part) < 2 or part in ear.LITTLE for part in parts):
        return None
    joined = "".join(parts)
    for one in sorted(ears.joined.like(joined), key=lambda one: (one.apart, one.form)):
        rule = ears.whole[one.form]
        if len(rule.form) == len(parts) == 1 or joined in ordinary:
            continue
        if one.apart and (len(parts) > 1 or len(joined) < 9):
            continue
        # "Kraya fona" are no Grafana; "Day-San" with a hyphen was one word to the recogniser.
        if hi - lo > 1 and all(part in ordinary for part in parts):
            continue
        written = _with_tails([*[""] * (len(rule.form) - 1), one.tail], rule)
        if written is not None:
            return _found(words, lo, hi, written, rule, spoken), rule.entry
    return None


@functools.cache
def _rules(lang: str, mode: str) -> dict[tuple[str, int], list[_Rule]]:
    """The sure ones first. Russian speech is full of English names, not the other way round."""
    langs = {"ru": ("ru", "en"), "en": ("en",)}.get(lang.lower().partition("-")[0], ())
    russian = {
        entry.name: entry.russian for each in langs for entry in entries(each) if entry.russian
    }
    out = []
    for each in langs:
        for entry in entries(each):
            name = entry.name
            sure = entry.sure
            if mode == "russian" and not CYRILLIC.search(name):
                if name not in russian:
                    continue
                name = russian[name]
                sure = (*sure, f"={entry.name}")
            if (
                each == "ru"
                and mode == "official"
                and not CYRILLIC.search(name)
                and name not in WORDS
            ):
                own = _Rule(_parts(name), name, True, True, entry, True)
                out.append(own)
            for forms, is_sure in ((sure, True), (entry.ask, False)):
                out += [
                    _Rule(_parts(form.lstrip("=")), name, is_sure, form.startswith("="), entry)
                    for form in forms
                ]
    return _sorted(sorted(out, key=lambda rule: not rule.sure))


def _sorted(rules: Iterable[_Rule]) -> dict[tuple[str, int], list[_Rule]]:
    """By the first letter and the number of words: an hour of speech is thousands of words, and
    each of them asks."""
    out: dict[tuple[str, int], list[_Rule]] = {}
    for rule in rules:
        if rule.form:
            out.setdefault((rule.form[0][0], len(rule.form)), []).append(rule)
    return out


def mentioned(text: str) -> list[str]:
    """The names in an instruction: with a capital letter inside a sentence, or in Latin letters
    among Russian ones. "Google Play" is one name."""
    foreign = CYRILLIC.search(text) is not None
    out: list[str] = []
    end = -1
    for match in re.finditer(r"[^\W_]+", text):
        word, before = match[0], text[: match.start()]
        begins = not before.strip(' \t"«“(') or bool(re.search(r"[.!?\n]\W*$", before))
        named = word[0].isupper() and not begins or word[1:] != word[1:].lower()
        if named or (foreign and word.isascii() and word.isalpha()):
            if end >= 0 and text[end : match.start()].isspace():
                out[-1] += f" {word}"
            else:
                out.append(word)
            end = match.end()
    return out
