"""How words sound, roughly: "gapro" and "gopro", "nitfliks" and "netfliks" are one to the ear.

A small recogniser writes a name it does not know by its sound, each time in another way. So a word
is compared as it is heard: vowels that blur in speech are one, so are voiced and voiceless
consonants, double letters and soft signs do not count. A longer word may differ in one more vowel.

That much freedom would turn ordinary words into names, "afera" into "offer". The words of the
language that sound like some name are therefore written down in names/ordinary-ru.txt and
ordinary-en.txt, found among all the forms of a whole dictionary. The people
no dictionary knows, Ivonne beside iPhone, are in names/people.txt, written by hand.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

LISTS = Path(__file__).with_name("names")
BLUR = str.maketrans("\u0431\u0432\u0433\u0434\u0436\u0437\u0449\u043e\u044f\u0435\u044d\u044b\u044e", "\u043f\u0444\u043a\u0442\u0448\u0441\u0448\u0430\u0430\u0438\u0438\u0438\u0443", "\u044c\u044a\u0439'’")
LATIN = str.maketrans("cqzyv", "kksif", "'’h")
TWICE = re.compile(r"(.)\1+")
SHORT, LONG = 4, 5  # sounds a word needs to be compared at all, and to differ in one of them
VOWELS = "\u0430\u0438\u0443aeiou"
LITTLE = {
    *"\u0438\u0432\u0430\u043a\u0441\u0443\u043e\u044f\u0435ai",
    *"\u043d\u0430 \u043d\u0435 \u043d\u043e \u043d\u0438 \u0438\u0437 \u0437\u0430 \u0434\u043e \u043f\u043e \u043e\u0442 \u043e\u0431 \u0441\u043e \u0432\u043e \u043a\u043e \u0434\u0430 \u0436\u0435 \u043b\u0438 \u0431\u044b \u0442\u043e".split(),
    *"if in is it an as at on of or to by do go he me my no so us we the and".split(),
}


def sound(word: str) -> str:
    word = word.lower().replace("\u0451", "\u0435")
    if re.search("[\u0430-\u044f]", word):
        word = re.sub("[\u0442\u0434]\u0441", "\u0446", word).translate(BLUR)
    else:
        word = word.replace("ph", "f").replace("ck", "k").translate(LATIN)
    return TWICE.sub(r"\1", word)


def one_apart(a: str, b: str) -> bool:
    """At most one vowel more, less or another."""
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) > 1:
        return False
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    if i == len(b):
        return True
    if i == 0 or b[i] not in VOWELS:  # how a word begins is heard well
        return False
    if len(a) < len(b):
        return a[i:] == b[i + 1 :]
    return a[i] in VOWELS and a[i + 1 :] == b[i + 1 :]


class Like(NamedTuple):
    form: str  # which form the word sounds like
    apart: int  # in how many sounds
    tail: str  # the ending with which it is said


class Ear:
    """All that sounds like one of the `forms`. `tails` gives (the stem, its endings) of a form."""

    def __init__(self, forms: Iterable[str], tails: Callable[[str], tuple[str, tuple[str, ...]]]):
        self.places: dict[str, set[tuple[str, str]]] = {}  # a sound, whole or without one -> forms
        self.known = {}
        for form in forms:
            stem, endings = tails(form)
            self.known[form] = {"": sound(form), **dict.fromkeys(endings, sound(stem))}
            for heard in {sound(form), sound(stem)}:
                for each in _without_one(heard):
                    self.places.setdefault(each, set()).add((form, heard))
        endings = {end for ends in self.known.values() for end in ends}
        self.endings = sorted(endings, key=lambda end: (len(end), end))
        self.like = functools.lru_cache(maxsize=20_000)(self._like)

    def _like(self, word: str) -> tuple[Like, ...]:
        found: dict[str, Like] = {}
        for tail in self.endings:
            if not word.endswith(tail) or len(word) - len(tail) < 2:
                continue
            said = sound(word[: len(word) - len(tail)])
            for each in _without_one(said):
                for form, heard in self.places.get(each, ()):
                    if self.known[form].get(tail) != heard or len(heard) < 2:
                        continue
                    apart = int(said != heard)
                    if apart and (len(heard) < LONG or not one_apart(said, heard)):
                        continue
                    if form not in found or apart < found[form].apart:
                        found[form] = Like(form, apart, tail)
        return tuple(found.values())


def _without_one(heard: str) -> set[str]:
    if len(heard) < LONG:
        return {heard}
    return {heard, *(heard[:i] + heard[i + 1 :] for i in range(len(heard)))}


@functools.cache
def ordinary() -> frozenset[str]:
    """Words of both languages that sound like a name and are none."""
    return lines("ordinary-ru.txt") | lines("ordinary-en.txt")


def lines(name: str) -> frozenset[str]:
    text = (LISTS / name).read_text(encoding="utf-8")
    return frozenset(line for line in text.splitlines() if line and not line.startswith("#"))
