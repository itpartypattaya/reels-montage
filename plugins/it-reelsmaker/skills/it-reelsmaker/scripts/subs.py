# -*- coding: utf-8 -*-
"""Subtitles in another language, and subtitle files (.srt) for the platforms.

    python scripts/subs.py phrases edit/<id> --lang en      # edit/<id>/subs/en.json: the phrases to translate
    python scripts/subs.py apply   edit/<id> --lang en      # check the translation → edit/<id>/captions-en.json
    python scripts/subs.py srt     edit/<id> [--lang en] [-o out/x.en.srt]   # a subtitle file (original or translation)

phrases — the speech of the finished rough cut (captions.json) split into phrases: at the end of a sentence, at a cut
          between segments, at a pause over 0.5 s, and at the latest after 16 words; a phrase too short to read on its
          own (under 3 words or 1 s) joins its neighbor in the same segment when no pause over 0.5 s separates them (a
          sentence's tail cut off by the word limit joins its sentence). A phrase marked "keep" in cut.json (a
          punchline the subtitles never split) is never split between two phrases either. Each phrase gets an id, its
          times and its
          words ("src"); "text" is the translation, empty for a new phrase. Run again after a re-cut: a phrase whose
          words did not change keeps its translation (phrases that became one get their translations joined), a
          changed one is emptied and listed.
          The translation is written into "text" by the agent itself in the conversation (it knows the brand's voice and
          forbidden words from rules.md), or by a translation service of the person's choice; one phrase of the
          translation per phrase of the speech, never merged or split, so the times stay true. Names, numbers and terms
          stay as they are said; keep it as short as the speech (reading time, below).
apply   — checks the translation (every phrase translated, the source still matches captions.json, reading speed) and
          writes captions-<lang>.json in the captions.json format: the phrase's time is shared among its translated
          words by their length, so every subtitle mode of the kit shows the translation on the same rhythm (a
          translated word does not land exactly on its spoken word: the languages differ). The phrase times always
          come from the current captions.json, so a re-cut that only shifted the words needs just apply again.
          Languages written without spaces (Chinese, Japanese, Thai, Lao, Khmer, Burmese): mark the word boundaries
          with "|" in the translation ("我们|今天|聊聊"); the words are then shown without spaces between them, one
          by one with the speech. Without the marks such a phrase is refused: it would come up all at once.
          Reading speed, counted
          over the time the phrase is on screen: a warning when the translation is over 17 characters per second and
          harder to read than the original subtitle; an error over 25 and 15 % over the original (fast speech is fast
          in any language, so only a translation slower to read than the original counts).
          "keep": the translation has no word-to-word map to the speech, so a keep mark carries over only where it
          covers a whole phrase: then every translated word of that phrase gets it, and the kit shows the translated
          phrase on one block. A keep group inside a longer phrase is named and not carried (its words cannot be found in
          the translation); the phrase is still translated as one.
          Then: reel.json "subtitles_lang": "<lang>" → visual_plan.py stage uses captions-<lang>.json for the subtitles.
srt     — SubRip subtitles for upload to the platform (YouTube, a player; on Instagram the captions are auto-made):
          the phrases with their times, up to 2 lines of 42 characters; a phrase longer than that becomes several
          subtitles (split at a sentence end or a comma nearest the middle, timed by its words; a translation by
          length). A line never ends with a short function word or a number torn from its word ("five / years"),
          as on the cards (typography.md, "Line breaks"); --lang takes the translation.
Speech in a language written without spaces (Chinese, Japanese, Thai, ...) comes from the recognizer in pieces of 1-2
characters: phrases, srt and the kit write them together, and a full-width stop, question or exclamation mark ends a phrase.
"""
import argparse, hashlib, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reels_common import (NO_SPACE, SENTENCE_END, SHORT_WORDS, WIDE_GAP, bare, edit_dir, load_json, no_break, no_gap, said_text,
                          save_json, utf8_stdio, warn)

MAX_WORDS, PAUSE = 16, 0.5
# a phrase this short joins its neighbor (T3: the 16-word limit left "areas." and "business." alone: one-word
# translations and 0.46-0.59 s subtitles)
MIN_WORDS, MIN_S = 3, 1.0
WIDTH = 42  # characters per line of an .srt subtitle, 2 lines at most
CPS_WARN, CPS_MAX = 17.0, 25.0
UNMARKED = 12  # characters of such a script in a row with no "|" or space: an unmarked phrase
# as the kit's number format reads it (Intl): a script of 4 letters, a region of 2 letters or 3 digits. "en-UKK" broke the render
LANG = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{4})?(-([A-Za-z]{2}|[0-9]{3}))?$")


def joinable(a, b):
    """Two neighboring phrases (lists of words) may be one: the same segment and speaker, no pause over PAUSE between
    them."""
    return (a[-1].get("seg") == b[0].get("seg") and a[-1].get("speaker") == b[0].get("speaker")
            and b[0]["start"] - a[-1]["end"] <= PAUSE)


def too_short(g):
    return len(g) < MIN_WORDS or g[-1]["end"] - g[0]["start"] < MIN_S


def merge_short(groups):
    """Phrases too short to read alone join a neighbor: a sentence's tail cut off by the word limit joins its
    sentence, a short sentence of its own joins the next phrase (or the previous one at the end)."""
    k = 0
    while k < len(groups):
        g = groups[k]
        if too_short(g):
            prev = groups[k - 1] if k else None
            nxt = groups[k + 1] if k + 1 < len(groups) else None
            if prev and joinable(prev, g) and not SENTENCE_END.search(str(prev[-1]["text"]).strip()):
                prev.extend(groups.pop(k))
                continue
            if nxt and joinable(g, nxt):
                g.extend(groups.pop(k + 1))
                continue
            if prev and joinable(prev, g):
                prev.extend(groups.pop(k))
                continue
        k += 1
    return groups


def in_keep(a, b):
    """Two neighboring caption words of one cut.json "keep" group: no phrase ends between them."""
    return bool(a and b and a.get("keep") and a.get("keep") == b.get("keep"))


def phrases_of(cap, keep_words=False):
    """[{id, start, end, src, seg, speaker, keep}] from captions.json words, in order; a speaker change ends a phrase
    (the kit colors subtitles per speaker), nothing ends one inside a keep group; "keep": the group id when one group
    is the whole phrase; keep_words: also the words ("_words")."""
    words = [w for w in cap.get("words", []) if str(w.get("text", "")).strip()]
    groups, cur = [], []
    for k, w in enumerate(words):
        prev = words[k - 1] if k else None
        if cur and prev is not None and not in_keep(prev, w) and (
                w.get("seg") != prev.get("seg") or w.get("speaker") != prev.get("speaker") or w["start"] - prev["end"] > PAUSE):
            groups.append(cur)
            cur = []
        cur.append(w)
        nxt = words[k + 1] if k + 1 < len(words) else None
        if (SENTENCE_END.search(str(w["text"]).strip()) or len(cur) >= MAX_WORDS) and not in_keep(w, nxt):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    out = []
    for k, g in enumerate(merge_short(groups), 1):
        out.append({"start": round(g[0]["start"], 3), "end": round(g[-1]["end"], 3),
                    "src": said_text(g), "seg": g[0].get("seg"), "id": f"p{k:03d}",
                    **({"speaker": g[0]["speaker"]} if g[0].get("speaker") else {}),
                    **({"keep": g[0]["keep"]} if g[0].get("keep") and all(w.get("keep") == g[0]["keep"] for w in g) else {}),
                    **({"_words": g} if keep_words else {})})
    return out


def pair_up(new, was):
    """The phrases with the same words, now and in the earlier list -> [(phrase, its earlier entry or None)], for the
    phrases that have an earlier entry at all. As many as before: one each, in order. One of them was cut out or added:
    when their translations differ, only the speaker tells whose is whose ("I was ready" by a man and by a woman); a
    phrase it does not settle is translated again, it does not take another line's words (review 2026-12-19)."""
    if not was:
        return []
    count = lambda xs, get: {s: [x for x in xs if get(x) == s] for s in {get(x) for x in xs}}  # noqa: E731
    a, b = count(new, lambda p: p.get("speaker")), count(was, lambda o: o[3])
    if len(new) == len(was) and {s: len(v) for s, v in a.items()} != {s: len(v) for s, v in b.items()}:
        return list(zip(new, was))  # the speaker labels were corrected, the lines are the same
    out = []
    for who, ps in a.items():
        mine = b.get(who) or (was if len(b) == 1 else [])
        same = len({o[1] for o in mine}) <= 1
        if len(ps) == len(mine):
            out += zip(ps, mine)
        elif same and mine:
            out += [(p, mine[min(k, len(mine) - 1)]) for k, p in enumerate(ps)]
        elif len({o[1] for o in was}) == 1:
            out += [(p, was[0]) for p in ps]
        else:
            out += [(p, None) for p in ps]
    return out


def take_translations(ps, old):
    """The translations of an earlier phrase list (old: [{src, text}] in order) for the phrases ps, matched by their
    words in order (the same phrase said twice may be translated twice differently: one each). A phrase that is
    several old ones joined (the short-phrase rule, a re-cut) gets their translations joined, when all have one."""
    # WIDE_GAP: up to 1.47.1 a phrase in a script without spaces was kept with a space between its pieces
    pool = [[WIDE_GAP.sub("", str(p.get("src", ""))), str(p.get("text") or "").strip(), False, p.get("speaker")] for p in old]
    exact = {}
    for p in ps:
        exact.setdefault(p["src"], []).append(p)
    for src, new in exact.items():
        was = [o for o in pool if o[0] == src]
        for p, o in pair_up(new, was):
            p["text"] = o[1] if o else ""
            if o:
                o[2] = True
        if len(new) < len(was) and was:  # fewer of them now: what is left over belongs to no other phrase
            for o in was:
                o[2] = True
    for p in ps:
        if "text" in p:
            continue
        p["text"] = ""
        for i in range(len(pool)):
            j, src = i, ""
            while j < len(pool) and not pool[j][2] and len(src) < len(p["src"]):
                src = WIDE_GAP.sub("", (src + " " + pool[j][0]).strip())
                j += 1
            if j - i > 1 and src == p["src"] and all(o[1] for o in pool[i:j]):
                p["text"] = " ".join(o[1] for o in pool[i:j])
                for o in pool[i:j]:
                    o[2] = True
                break
    return ps


def fingerprint(cap):
    """The rough cut a translation belongs to: the words with their times and speakers, the length and the segments
    (the kit takes the render length from the duration). Codex review: speakers corrected in cut.json with the words
    unchanged kept the old fingerprint, and the translated captions kept the old colors. The same for a cut.json "keep"
    mark (Codex review, PR 31: a keep added after apply left captions-<lang>.json without it, and the stage took it).
    Without speakers and keep marks the value is the one 1.5.0 wrote, so an earlier translation stays valid."""
    segs = [(s.get("out_start"), s.get("out_dur"), s.get("src_start"), s.get("src_end")) for s in cap.get("segments", [])]
    words = [(w.get("text"), w.get("start"), w.get("end")) + ((w["speaker"],) if w.get("speaker") else ())
             + ((("keep", w["keep"]),) if w.get("keep") else ()) for w in cap.get("words", [])]
    key = (cap.get("duration"), segs, words) + ((list(cap["speakers"]),) if cap.get("speakers") else ())
    return hashlib.sha1(repr(key).encode()).hexdigest()[:12]


def translation_id(doc):
    """Which translation: the phrases' words and their translations (subs/<lang>.json), and a phrase's keep mark (a
    phrase list without marks keeps its earlier value)."""
    return hashlib.sha1(repr([(p.get("src"), p.get("text")) + ((p["keep"],) if p.get("keep") else ())
                              for p in (doc or {}).get("phrases", [])]).encode()).hexdigest()[:12]


def subs_file(e, lang):
    if not LANG.match(lang or ""):
        sys.exit(f"--lang {lang!r}: a language code like en, de, pt-BR")
    return e / "subs" / f"{lang}.json"


def load_cap(e):
    cap = load_json(e / "captions.json")
    if cap and not cap.get("words") and (e / "script.json").is_file():  # a no-speech reel: nothing is spoken
        sys.exit(f"{e.name} is a no-speech reel: there are no subtitles and no .srt to make; its text is in the scenes: "
                 f"a version in another language is a copy of script.json with the lines translated (then "
                 f"visual_plan.py script, cut.py and init --no-speech for that copy)")
    if not cap or not cap.get("words"):
        sys.exit(f"no words in {e / 'captions.json'}: subtitles come after the rough cut (cut.py)")
    return cap


def cmd_phrases(a):
    e = edit_dir(a.edit)
    cap = load_cap(e)
    f = subs_file(e, a.lang)
    ps = take_translations(phrases_of(cap), (load_json(f) or {}).get("phrases", []))
    kept, todo = 0, []
    for p in ps:
        kept += bool(p["text"])
        if not p["text"]:
            todo.append(p)
    save_json(f, {"lang": a.lang, "from": cap.get("language") or "", "captions": fingerprint(cap), "phrases": ps})
    print(f"{f}: {len(ps)} phrase(s); translated already {kept}, to translate {len(todo)}")
    for p in todo[:60]:
        print(f"  {p['id']} {p['start']:7.2f}  {p['src']}")
    if todo:
        print(f"write the translation into \"text\" of each phrase (one phrase each), then: subs.py apply {a.edit} --lang {a.lang}")


def check(e, f, cap):
    """(phrases, errors, warnings): the phrases of the CURRENT captions.json (their times) with the translations of the
    file, matched by their words in order; a phrase whose words changed in a re-cut has no translation."""
    doc = load_json(f)
    if not doc:
        sys.exit(f"no {f}: run subs.py phrases first")
    errs, warns = [], []
    ps = take_translations(phrases_of(cap), doc.get("phrases", []))
    for k, p in enumerate(ps):
        t = plain(p["text"]).strip()  # "| |" holds no word: not a translation
        if not t:
            errs.append(f"{p['id']} is not translated: {p['src']}" + ("" if doc.get("captions") == fingerprint(cap) else
                        f" (the rough cut changed: subs.py phrases {e} --lang {doc.get('lang')} lists what to translate)"))
            continue
        if re.search(f"(?:{NO_SPACE.pattern}){{{UNMARKED},}}", t) and "|" not in p["text"]:
            errs.append(f"{p['id']}: a script written without spaces: mark the word boundaries with | so the words "
                        f"follow the speech (otherwise the whole phrase comes up at once): '{t}'")
        # on screen from its first word until the next phrase (at most 0.4 s after its last word), as the kit shows it
        nxt = ps[k + 1]["start"] if k + 1 < len(ps) else p["end"] + 0.4
        dur = max(0.3, min(nxt, p["end"] + 0.4) - p["start"])
        cps, src = len(t) / dur, len(p["src"]) / dur
        # fast speech is fast in any language: only a translation harder to read than the original subtitle counts
        if cps > max(CPS_MAX, src * 1.15):
            errs.append(f"{p['id']} {p['start']:.2f}: {cps:.0f} characters per second (the original {src:.0f}), "
                        f"nobody reads that: shorten '{t}'")
        elif cps > max(CPS_WARN, src):
            warns.append(f"{p['id']} {p['start']:.2f}: {cps:.0f} characters per second (the original {src:.0f}): "
                         f"shorter reads easier: '{t}'")
    return ps, errs, warns


def units(text):
    """[(word, glue)]: the words of a translation; glue = no space before it ("|" marks a boundary inside a run of a
    script written without spaces)."""
    out = []
    for chunk in str(text).split():
        for k, w in enumerate(x for x in chunk.split("|") if x):
            out.append((w, k > 0))
    return out


def plain(text):
    return " ".join("".join(chunk.split("|")) for chunk in str(text).split())


def timed_words(p):
    """The translated phrase's words over the phrase's time, by length (+1 for the space). "phrase": the phrase id, so
    the kit hides a whole translated phrase that a scene covers for the most part (a random tail of it after the
    scene does not read)."""
    wlist = units(p["text"])
    tot = sum(len(w) + 1 for w, _ in wlist)
    t, out = p["start"], []
    for w, glue in wlist:
        d = (p["end"] - p["start"]) * (len(w) + 1) / tot
        out.append({"text": w, "start": round(t, 3), "end": round(t + d, 3), "type": "word", "phrase": p["id"],
                    **({"glue": True} if glue else {}), **({"seg": p["seg"]} if p.get("seg") is not None else {}),
                    **({"speaker": p["speaker"]} if p.get("speaker") else {}),
                    **({"keep": p["keep"]} if p.get("keep") else {})})
        t += d
    return out


def cmd_apply(a):
    e = edit_dir(a.edit)
    cap = load_cap(e)
    ps, errs, warns = check(e, subs_file(e, a.lang), cap)
    for w in warns:
        warn(w)
    if errs:
        print("\n".join(f"  error: {x}" for x in errs))
        sys.exit(f"{len(errs)} problem(s): captions-{a.lang}.json is not written")
    words = [w for p in ps for w in timed_words(p)]
    whole = {p["keep"] for p in ps if p.get("keep")}
    for gid in dict.fromkeys(w["keep"] for w in cap["words"] if w.get("keep") and w["keep"] not in whole):
        wlist = [w for w in cap["words"] if w.get("keep") == gid]
        p = next((p for p in ps if p["start"] <= wlist[0]["start"] <= p["end"]), None)
        warn(f"keep {gid} «{said_text(wlist)}» is part of the phrase {p['id'] if p else '?'}, not the "
             f"whole of it: the translation has no word-to-word map, so the mark is not carried and the kit may split "
             f"the translated phrase as usual")
    out = e / f"captions-{a.lang}.json"
    save_json(out, {"duration": cap.get("duration"), "segments": cap.get("segments", []), "words": words,
                    **({"speakers": cap["speakers"]} if cap.get("speakers") else {}),
                    "language": a.lang, "captions": fingerprint(cap),
                    "translation": translation_id(load_json(subs_file(e, a.lang)))})
    print(f"{out}: {len(ps)} phrase(s), {len(words)} word(s)" + (f"; {len(warns)} warning(s)" if warns else "")
          + f". For the render: reel.json \"subtitles_lang\": \"{a.lang}\", then visual_plan.py stage")


def srt_time(t):
    ms = int(round(max(0.0, t) * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def two_lines(t, width=WIDTH, units_=None):
    """A subtitle in at most two lines of `width`: the most even split that fits, rather after a comma, a colon or a
    sentence end; never after a short function word or a number torn from its word (reels_common.no_break, the same
    rules as glue() on the cards). T3: lines of 54-59 characters and "more than five / years". units_: the words
    themselves, for a script written without spaces (Chinese, Thai): their "|" boundaries are where a line may break."""
    parts, best = units_ or [{"text": w, "glue": False} for w in t.split()], None
    if len(t) <= width or len(parts) < 2:
        return [t]
    wlist = [u["text"] for u in parts]
    for k in range(1, len(parts)):
        l1, l2 = joined(parts[:k]), joined(parts[k:])
        over = max(0, len(l1) - width) + max(0, len(l2) - width)
        # rather after punctuation, or before a conjunction or a preposition (a new clause starts there)
        bonus = 8 if l1[-1] in ",;:.!?…，、；：。！？" else 4 if bare(wlist[k]) in SHORT_WORDS else 0
        score = (over, no_break(wlist[k - 1], wlist[k]), max(len(l1), len(l2)) - bonus)
        if best is None or score < best[0]:
            best = (score, [l1, l2])
    return best[1]


def fits(units_, width=WIDTH):
    return all(len(x) <= width for x in two_lines(joined(units_), width, units_))


def joined(units_):
    return "".join(("" if k == 0 or u["glue"] else " ") + u["text"] for k, u in enumerate(units_))


def pieces(units_, width=WIDTH):
    """A phrase's words ([{text, start, end, glue}]) -> runs that each fit two lines: split at the strongest boundary
    (a sentence end, then a colon, a semicolon or a dash, then a comma) where both halves fit and neither is a scrap
    of a few characters; the most even such split; never inside what glue() keeps together, nor inside a cut.json
    "keep" group unless the group alone does not fit."""
    if len(units_) < 2 or fits(units_, width):
        return [units_]
    best = None
    for k in range(1, len(units_)):
        a, b = joined(units_[:k]), joined(units_[k:])
        end = units_[k - 1]["text"].rstrip()[-1:]
        strength = 3 if end in ".!?…。！？" else 2 if end in ";:—–；：" else 1 if end in ",，、" else 0
        score = (in_keep(units_[k - 1], units_[k]), no_break(units_[k - 1]["text"], units_[k]["text"]),
                 not (fits(units_[:k], width) and fits(units_[k:], width)),
                 min(len(a), len(b)) < 16, -strength, abs(len(a) - len(b)))
        if best is None or score < best[0]:
            best = (score, k)
    k = best[1]
    return pieces(units_[:k], width) + pieces(units_[k:], width)


def cmd_srt(a):
    e = edit_dir(a.edit)
    cap = load_cap(e)
    if a.lang:
        ps, errs, _ = check(e, subs_file(e, a.lang), cap)
        if errs:
            print("\n".join(f"  error: {x}" for x in errs))
            sys.exit(f"{len(errs)} problem(s): fix the translation first (subs.py apply shows the same)")
        runs = [[{"text": w["text"], "start": w["start"], "end": w["end"], "glue": bool(w.get("glue")), "keep": w.get("keep")}
                 for w in timed_words(p)] for p in ps]  # a translation: its words timed by length
    else:
        ps = phrases_of(cap, keep_words=True)
        runs = [[{"text": str(w["text"]).strip(), "start": w["start"], "end": w["end"], "keep": w.get("keep"),
                  "glue": k > 0 and no_gap(p["_words"][k - 1]["text"], w["text"])}
                 for k, w in enumerate(p["_words"])] for p in ps]
    out = Path(a.output) if a.output else e / f"subtitles{'.' + a.lang if a.lang else ''}.srt"
    out.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    for k, (p, run_) in enumerate(zip(ps, runs), 1):
        nxt = ps[k]["start"] if k < len(ps) else p["end"] + 0.5
        parts = pieces(run_)
        for j, part in enumerate(parts):
            start = p["start"] if j == 0 else part[0]["start"]
            # held a moment after the last word, like the kit's subtitles; a piece of a long phrase until the next piece
            end = parts[j + 1][0]["start"] if j + 1 < len(parts) else min(nxt, p["end"] + 0.4)
            blocks.append(f"{len(blocks) + 1}\n{srt_time(start)} --> {srt_time(end)}\n"
                          + "\n".join(two_lines(joined(part), units_=part)) + "\n")
    out.write_text("\n".join(blocks), encoding="utf-8")
    print(f"{out}: {len(blocks)} subtitle(s)")


def main():
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("phrases", help="the phrases to translate → edit/<id>/subs/<lang>.json")
    p.add_argument("edit"); p.add_argument("--lang", required=True); p.set_defaults(fn=cmd_phrases)
    p = sub.add_parser("apply", help="check the translation → edit/<id>/captions-<lang>.json")
    p.add_argument("edit"); p.add_argument("--lang", required=True); p.set_defaults(fn=cmd_apply)
    p = sub.add_parser("srt", help="a SubRip subtitle file, original or translated")
    p.add_argument("edit"); p.add_argument("--lang"); p.add_argument("-o", "--output"); p.set_defaults(fn=cmd_srt)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
