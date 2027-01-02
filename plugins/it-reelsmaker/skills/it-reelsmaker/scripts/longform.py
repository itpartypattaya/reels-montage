# -*- coding: utf-8 -*-
"""A long horizontal recording (a podcast, webinar or interview, 10-90 min) -> a series of vertical clips.

    python scripts/longform.py init edit/talk talk.mp4 [--preset weekly]   # the series folder edit/talk/
    python scripts/transcribe.py edit/talk talk.mp4                         # the whole recording, word by word
    python scripts/longform.py import edit/talk talk.en.vtt                 # or subtitles you have (no Whisper)
    python scripts/longform.py outline edit/talk [--chunk 600]              # the transcript in short lines, by parts
      ... the agent writes edit/talk/clips.json: one card per clip (references/longform.md) ...
    python scripts/longform.py check edit/talk [--clip 03]                  # find each card's pieces, check them
    python scripts/longform.py sheet edit/talk                              # edit/talk/series.md for the person
    python scripts/longform.py mark edit/talk 01 03 05 --as approved        # what the person said yes to
    python scripts/longform.py extract edit/talk 03 [--pad 3]               # edit/talk-03/: a normal video folder
    python scripts/longform.py status edit/talk                             # every card: where it stands, disk
    python scripts/longform.py camera edit/talk-03 [--side guest=left] [--write]   # camera.json for the framed clip

Why this way (references/longform.md has the whole process):
  - choosing is cheap, finishing is not: on a real 36-minute interview the list of 15 clips took ~5 M of cached context,
    each finished clip ~10 M and ~30 min, in a conversation that kept the whole series in its context. So the series gets
    one list and one "yes", and each clip is finished in a fresh context from its own folder;
  - no virality score: nothing shows it predicts views. A card says what the clip is about, its hook, its ending and
    why; this script checks what can be measured, the person decides the rest on the list;
  - the clips of the services that cut long videos are thrown away in 20-40 % of cases (vendor tests): a moment
    without its context, a cut before the payoff, a fixed number of clips. Here a card names its pieces by their
    first and last words (the transcript resolves the seconds), can join 2-4 pieces of the recording, and an
    excluded stretch (a topic the brand does not touch) is an error, not a warning;
  - each clip becomes an ordinary video folder edit/<series>-<id>/ with the pieces as their own files (a 90-minute
    file through faces.py costs minutes and gigabytes per clip), their WAVs and their transcripts cut out of the whole
    one, so the clip needs no new Whisper run, and the rest of the plugin works on it unchanged;
  - camera proposes the framed clip's camera.json from its faces.json and captions.json (after cut.py and faces.py
    scan): the people in the frame grouped left to right, each shot on its speaker, a change on a pause between phrases
    or a join of the pieces, the cycle wide -> medium -> close -> medium, push-ins within the window's zoom margin.
    Who sits where is said once per series (--side guest=left; longform.json keeps it). It prints the shots; --write
    writes them, never over a camera.json written or edited by hand.

Files: edit/<series>/longform.json (the recording, the preset, the extracted clips), cues.json (imported subtitles),
transcripts/<stem>.json (transcribe.py), outline/part-NN.md, clips.json (the cards), series.md (the list).

clips.json (written by the agent; times as seconds or "mm:ss.s"):
    {"goal": "…", "length": [15, 60], "blockers": ["rights to the recording: …"],
     "rubrics": {"insight": {"label": "INSIGHT"}},
     "excluded": [{"start": "03:51", "end": "04:27", "why": "politics"}],
     "clips": [{"id": "01", "title": "…", "rubric": "insight", "wave": 1, "status": "proposed",
                "parts": [{"from_words": "first words of the piece", "to_words": "its last words", "near": "03:07"},
                          {"start": "19:58.7", "end": "20:11.0"}],
                "hook": "…", "why": "…", "ending": "…", "speaker": "guest", "other_voice": "cut", "risks": ["…"],
                "allow": ["overlap:06"], "settings": {"label": "STORY"}}]}
A piece is named by its words (from_words, to_words, with near: where to look, ±20 s) or by seconds (start, end: a
timecode the person gave). check writes what it found into "resolved" and its findings into "check"; it never changes
what the agent wrote. A card the person approved goes back to "proposed" when its pieces move (a new transcript).
Errors (exit code 1): a piece not found, found twice (say more words or give near), end before start, outside the
recording, inside an excluded stretch. Warnings, with the words and seconds as evidence: the piece starts or ends
mid-sentence (only when the transcript has punctuation), its first words point back ("as I said", "that's why"),
the clip is outside the length, two cards share more than 3 s (allow "overlap:<id>"), two cards say much the same
(allow "dup:<id>"), the speaker changes inside a piece (the interviewer's "wow": cut it or keep it, other_voice: keep).
"""
import argparse, hashlib, json, math, os, re, subprocess, sys, time, unicodedata, uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from structure import ASKS
from reels_common import (NO_SPACE, NUMBER_RE, SENTENCE_END, edit_dir, editing_json, file_identity, file_mark, is_project, load_json, locked, probe,
                          project_root, project_settings, read_words, rel, run, safe_slug, said_text, same_file, save_json, save_text, speaker_of,
                          utf8_stdio, warn)
from passport import measured, measured_note, render_state, stage_state  # noqa: E402
from pic_track import follows_sound  # noqa: E402

HERE = Path(__file__).resolve().parent
SCHEMA = 1
PIECE_ID = "key"   # a piece's name in a card's pieces (longform.json); formatted text reads it through this name
PAD = 3.0            # s of the recording kept around each piece: room for speech_mask.py to set the real edges
CHUNK = 600          # s per outline part: ~4-6 k of context, read in one go
NEAR_WINDOW = 20.0   # s around "near" where a piece's words are looked for (timecodes from subtitles are ±1-2 s)
TO_SPAN = 240.0      # s after a piece's start where its last words are looked for
MATCH_MIN = 0.6      # share of a piece's words that must be found in order
TIE = 0.05           # two finds closer than this in score are a tie ...
TIE_NEAR = 5.0       # ... unless one is this much closer to "near"
OVERLAP_MAX = 3.0    # s two cards may share without a warning
DUP_MIN = 0.5        # word overlap of two cards' texts read as "much the same"
LENGTH = (15.0, 60.0)
BEAT_GAP = 2.0       # s of silence before a line: a possible seam between topics (outline mark)
# a script without spaces character by character: a recognizer's pieces and the words of a card would not meet otherwise
TERM_RE = re.compile(rf"{NO_SPACE.pattern}|(?:(?!{NO_SPACE.pattern})[^\W_])+", re.UNICODE)
STATUSES = ("proposed", "approved", "reserve", "rejected")
BACKREF_FIRST = set("he she they it this that these those also because which then so and but "
                    "\u043e\u043d \u043e\u043d\u0430 \u043e\u043d\u0438 \u043e\u043d\u043e \u044d\u0442\u043e \u044d\u0442\u043e\u0442 \u044d\u0442\u0430 \u044d\u0442\u0438 \u0442\u043e\u0442 \u0442\u0430 \u0442\u0435 \u0442\u0430\u043c \u0442\u043e\u0433\u0434\u0430 \u0442\u043e\u0436\u0435 \u0442\u0430\u043a\u0436\u0435 \u043f\u043e\u0442\u043e\u043c\u0443 \u043f\u043e\u044d\u0442\u043e\u043c\u0443 \u0438 \u0430 \u043d\u043e".split())
BACKREF_PHRASES = [tuple(p.split()) for p in (
    "as i said", "as i mentioned", "like i said", "as we discussed", "going back to", "that's why", "that is why",
    "this is why", "back to", "the other one", "\u043a\u0430\u043a \u044f \u0433\u043e\u0432\u043e\u0440\u0438\u043b", "\u043a\u0430\u043a \u044f \u0433\u043e\u0432\u043e\u0440\u0438\u043b\u0430", "\u043a\u0430\u043a \u044f \u0443\u0436\u0435 \u0433\u043e\u0432\u043e\u0440\u0438\u043b",
    "\u043a\u0430\u043a \u044f \u0443\u0436\u0435 \u0433\u043e\u0432\u043e\u0440\u0438\u043b\u0430", "\u043a\u0430\u043a \u044f \u0441\u043a\u0430\u0437\u0430\u043b", "\u043a\u0430\u043a \u044f \u0441\u043a\u0430\u0437\u0430\u043b\u0430", "\u043a\u0430\u043a \u043c\u044b \u0433\u043e\u0432\u043e\u0440\u0438\u043b\u0438", "\u0432\u043e\u0437\u0432\u0440\u0430\u0449\u0430\u044f\u0441\u044c \u043a", "\u0432\u043e\u0442 \u043f\u043e\u044d\u0442\u043e\u043c\u0443",
    "\u0438\u043c\u0435\u043d\u043d\u043e \u043f\u043e\u044d\u0442\u043e\u043c\u0443", "\u0442\u0430\u043a \u0432\u043e\u0442")]
TAG_RE = re.compile(r"\[(?:[^\]]{1,30})\]|\((?:applause|laughter|music|\u0430\u043f\u043b\u043e\u0434\u0438\u0441\u043c\u0435\u043d\u0442\u044b|\u0441\u043c\u0435\u0445|\u043c\u0443\u0437\u044b\u043a\u0430)\)|[♪♫]+", re.I)
MUSIC_RE = re.compile(r"music|\u043c\u0443\u0437\u044b\u043a|♪|♫", re.I)
SPEAKER_RE = re.compile(r"^\s*(?:>>\s*)?(?:\[|\()?([A-Z\u0410-\u042f\u0401][\w.'\- ]{0,28}?)(?:\]|\))?\s*:\s+(?=\S)")
VTT_TIME = re.compile(r"(\d+:)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(\d+:)?(\d{1,2}):(\d{2})[.,](\d{1,3})")
INLINE_TAG = re.compile(r"<[^>]*>")


# --- small helpers ------------------------------------------------------------------------------------------------

def seconds(v, what="time"):
    """12.5, "12.5", "03:07", "03:07.5" or "1:03:07.5" -> seconds; None stays None."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip().replace(",", ".")
    try:
        if ":" not in s:
            return float(s)
        parts = [float(x) for x in s.split(":")]
    except ValueError:
        sys.exit(f"{what}: {v!r} is not seconds or mm:ss")
    out = 0.0
    for x in parts:
        out = out * 60 + x
    return out


def tc(t):
    """Seconds -> "mm:ss.s" ("h:mm:ss.s" past an hour)."""
    t = round(max(0.0, float(t)), 1)  # rounded first: 1079.99 s would show as "17:60.0"
    h, rest = divmod(t, 3600)
    m, s = divmod(rest, 60)
    return (f"{int(h)}:{int(m):02d}:{s:04.1f}" if h else f"{int(m):02d}:{s:04.1f}")


def norm_term(t):
    t = unicodedata.normalize("NFKC", t).lower().replace("\u0451", "\u0435")
    return t


def terms_of(text):
    return [norm_term(t) for t in TERM_RE.findall(str(text))]


def same_term(a, b):
    if a == b:
        return True
    if len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5]:  # a word in another form: the same first five letters
        return True
    return False


def fingerprint(obj):
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def series_dir(arg, create=False):
    e = edit_dir(arg, create=create)
    safe_slug(e.name, "series name")
    return e


def manifest(e):
    m = load_json(e / "longform.json")
    if not m:
        sys.exit(f"{e}: not a long recording's folder yet: longform.py init {e.name} <source>")
    return m


def source_there(m):
    f = Path(m["source"]["file"])
    return (f if f.is_absolute() else project_root() / f).is_file()


def source_path(e, m):
    f = Path(m["source"]["file"])
    p = f if f.is_absolute() else project_root() / f
    if not p.is_file():
        sys.exit(f"the recording {p} is not there any more (longform.json -> source.file)")
    return p.resolve()


# --- the transcript: word-level (transcribe.py) or cues (imported subtitles) ----------------------------------------

def of_another(e, m, doc):
    """This text names another recording than the series has now. By size, as extract judges the recording: a copy can lose its
    time. A text that names none is not judged."""
    was = doc.get("source_identity") if isinstance(doc, dict) else None
    if not isinstance(was, dict) or not source_there(m):
        return False
    now, old = source_path(e, m), Path(str(was.get("path") or ""))
    if was.get("size") != now.stat().st_size:
        return True
    # two recorders give files of one size: while the first one is still there, it says itself whether this is a copy of it
    return old.is_file() and not os.path.samefile(old, now) and file_mark(old) != file_mark(now)


def transcript_file(e, m):
    return e / "transcripts" / f"{Path(m['source']['file']).stem}.json"


def stream(e, m):
    """The recording's text as words with times: from the word-level transcript when there is one, else from the
    imported cues (each cue's time shared evenly between its words: ±1-2 s). -> dict(kind, rev, words, terms,
    punct, file)."""
    tf = transcript_file(e, m)
    words, kind, f = [], None, None
    doc = load_json(tf) if tf.is_file() else None
    cf = e / "cues.json"
    own = load_json(cf, {}) or {}
    # the recording was replaced and its own subtitles were imported: the old one's words stay on the disk, not in use
    stale = own.get("cues") and of_another(e, m, doc) and not of_another(e, m, own)
    if doc and doc.get("words") and not stale:
        from transcribe import join_hyphen_parts
        wlist = [w for w in doc["words"] if w.get("type", "word") == "word" and str(w.get("text", "")).strip()]
        words = [{"text": str(w["text"]).strip(), "start": float(w["start"]), "end": float(w["end"]),
                  "speaker": speaker_of(w)} for w in join_hyphen_parts(wlist)]
        kind, f = "words", tf
    else:
        cues = own.get("cues") or []
        for c in cues:
            parts = str(c["text"]).split()
            if not parts:
                continue
            d = (float(c["end"]) - float(c["start"])) / len(parts)
            for k, t in enumerate(parts):
                words.append({"text": t, "start": float(c["start"]) + k * d, "end": float(c["start"]) + (k + 1) * d,
                              "speaker": c.get("speaker")})
        if words:
            kind, f = "cues", cf
    if not words:
        sys.exit(f"no transcript of the recording yet: transcribe.py {e.name} <source> (word by word) or "
                 f"longform.py import {e.name} <subtitles.srt|.vtt>")
    toks = []
    for i, w in enumerate(words):
        for t in terms_of(w["text"]):
            toks.append((t, i))
    ends = sum(1 for w in words if SENTENCE_END.search(w["text"]))
    st = f.stat()
    # by content: on another computer the file's time can be another one, and every card had to be checked and every clip
    # was cut again. rev_before: how versions up to 1.41 wrote it, still accepted
    return {"kind": kind, "file": f, "rev": hashlib.sha1(f.name.encode() + f.read_bytes()).hexdigest()[:12],
            "rev_before": fingerprint([str(f.name), st.st_size, st.st_mtime_ns]),
            "words": words, "terms": toks, "punct": ends >= max(1, len(words) // 80)}


def other_recording(e, m, s):
    """Why this text is not of the recording the series has now, or None."""
    if not of_another(e, m, load_json(s["file"], {}) or {}):
        return None
    return (f"{s['file'].name} is the text of another recording (of the file {m['source']['name']} was before): its times are not this "
            f"one's. Transcribe it again (transcribe.py edit/{e.name} \"{m['source']['file']}\") or import its own subtitles "
            f"(longform.py import edit/{e.name} <file>); if the old text does fit, import it again (a word-level one: "
            f"{rel(transcript_file(e, m), project_root())} with --force)")


def text_of_recording(e, m):
    """stream() for the commands that cut or judge by its times: the text of a replaced recording stops them."""
    s = stream(e, m)
    why = other_recording(e, m, s)
    if why:
        sys.exit(f"{why}. Nothing was changed")
    return s


def known_rev(rev, s):
    """The mark of a card or a clip is of the transcript as it is now."""
    return bool(rev) and rev in (s["rev"], s["rev_before"])


def inputs_of(m, parts, pad, rev):
    """What a clip's pieces were cut from: the recording, the seconds, the margin and the transcript."""
    return fingerprint([m["source"]["identity"], [[p["start"], p["end"]] for p in parts], pad, rev])


# --- import: subtitles -> cues ----------------------------------------------------------------------------------

def _t(h, m, s, ms):
    return (int(h[:-1]) if h else 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse_subtitles(text):
    """SRT or WebVTT -> [{start, end, lines}] (cue text with its markup still in the lines)."""
    out = []
    for block in re.split(r"\r?\n\s*\r?\n", text.replace("﻿", "")):
        lines = [l for l in block.splitlines()]
        for k, l in enumerate(lines):
            m = VTT_TIME.search(l)
            if m:
                g = m.groups()
                out.append({"start": _t(*g[:4]), "end": _t(*g[4:]), "lines": [x for x in lines[k + 1:]]})
                break
    return out


def clean_line(l):
    l = INLINE_TAG.sub("", l).replace("&nbsp;", " ").replace("&amp;", "&").replace("&gt;", ">").replace("&lt;", "<")
    return re.sub(r"\s+", " ", l).strip()


def named_in(line):
    """The name a subtitle line starts with ("Anna:", "Speaker 1:"), or None: up to three words, each with a capital or a number.
    "The question is:" is the speaker's own phrase."""
    m = SPEAKER_RE.match(line)
    who = m and m.group(1).strip()
    ok = who and not NUMBER_RE.fullmatch(who) and len(who.split()) <= 3 and all(w[0].isupper() or w[0].isdigit() for w in who.split())
    return who if ok else None


def cues_from(raw):
    """Subtitle cues -> clean cues: markup and sound tags out (kept as tags), "Name:" prefixes as the speaker, and the
    rolling captions of YouTube folded (each cue repeats the line before it, and 10 ms cues repeat it again)."""
    said = [l for c in raw for l in map(clean_line, c["lines"]) if TAG_RE.sub("", l).strip()]
    seen = {}
    for l in said:
        if named_in(l):
            seen.setdefault(named_in(l), set()).add(l)
    # a word before a colon is a name when the file names its speakers: one comes back, or the first line has one of several. Then
    # one named once is a speaker too (a guest before a long answer: it went to the one who asked, and the camera with it);
    # "Summary:" said once in a talk without names stays in the text (review 2026-12-23)
    by_name = any(len(ls) > 1 for ls in seen.values()) or (bool(said) and named_in(said[0]) and len(seen) > 1)
    names = set(seen) if by_name else set()
    out, prev_last, prev_end = [], None, None
    speaker = None
    for c in raw:
        lines = [clean_line(l) for l in c["lines"]]
        lines = [l for l in lines if l]
        # rolling captions follow each other without a break; the same words ten seconds later are said again
        rolling = prev_end is not None and c["start"] - prev_end < 0.5
        prev_end = c["end"]
        if lines and rolling and lines[0] == prev_last:
            lines = lines[1:]
        if c["lines"]:
            last = [clean_line(l) for l in c["lines"] if clean_line(l)]
            prev_last = last[-1] if last else prev_last
        text, tags = [], []
        for l in lines:
            if l.startswith(">>"):
                speaker = None
            m = SPEAKER_RE.match(l)
            if m and (l[0] in "[(" or named_in(l) and (l.startswith(">>") or named_in(l) in names)):
                speaker = m.group(1).strip()
                l = l[m.end():]
            l = l.lstrip(">").strip()
            for t in TAG_RE.findall(l):
                tags.append(t.strip("[]() ").lower() or "music")
            l = TAG_RE.sub(" ", l).strip()
            if l:
                text.append(l)
        t = re.sub(r"\s+", " ", " ".join(text)).strip()
        if not t:
            if out and tags:
                out[-1]["tags"] = sorted(set(out[-1].get("tags", []) + tags))
            if out and not tags and c["end"] > out[-1]["end"] and c["start"] - out[-1]["end"] < 0.5:  # music is not speech going on
                out[-1]["end"] = round(c["end"], 3)
            if not out and tags:
                out.append({"start": round(c["start"], 3), "end": round(c["end"], 3), "text": "", "tags": tags})
            continue
        if out and rolling and out[-1]["text"] and t == out[-1]["text"] and out[-1].get("speaker") == speaker:
            out[-1]["end"] = round(max(out[-1]["end"], c["end"]), 3)
            continue
        cue = {"start": round(c["start"], 3), "end": round(max(c["end"], c["start"] + 0.05), 3), "text": t}
        if speaker:
            cue["speaker"] = speaker
        if tags:
            cue["tags"] = sorted(set(tags))
        out.append(cue)
    out = [c for c in out if c["text"] or c.get("tags")]
    for k, c in enumerate(out):
        c["i"] = k
        if k + 1 < len(out) and c["end"] > out[k + 1]["start"]:
            c["end"] = round(max(c["start"] + 0.05, out[k + 1]["start"]), 3)
    return out


def cues_from_json(doc):
    segs = doc.get("segments") if isinstance(doc, dict) else doc
    if not isinstance(segs, list):
        sys.exit("a JSON import is a list of {start, end, text[, speaker]} or {\"segments\": [...]} or a word-level "
                 "transcript {\"words\": [...]}")
    raw = []
    for s in segs:
        try:  # start/end/speaker, or the short names some diarizers write (s, e, spk; speaker_id)
            spk = next((s[k] for k in ("speaker", "spk", "speaker_id") if s.get(k) not in (None, "")), None)
            raw.append({"start": float(s["start"] if "start" in s else s["s"]),
                        "end": float(s["end"] if "end" in s else s["e"]), "text": str(s["text"]).strip(),
                        **({"speaker": str(spk)} if spk is not None else {})})
        except (KeyError, TypeError, ValueError, AttributeError):
            sys.exit(f"segment {json.dumps(s, ensure_ascii=False)[:120]}: needs start, end and text")
    out = []
    for k, s in enumerate(sorted(raw, key=lambda x: x["start"])):
        tags = [t.strip("[]() ").lower() for t in TAG_RE.findall(s["text"])]
        s["text"] = re.sub(r"\s+", " ", TAG_RE.sub(" ", s["text"])).strip()
        if tags:
            s["tags"] = sorted(set(tags))
        s["i"] = k
        out.append(s)
    return out


# --- commands -----------------------------------------------------------------------------------------------------

def cmd_init(a):
    project = project_root()
    if not is_project(project):
        sys.exit(f"no editing project here ({project}: no edit/, brands/ or it-reelsmaker.json)")
    src = Path(a.source)
    for cand in (src, project / src):
        if cand.is_file():
            src = cand.resolve()
            break
    else:
        sys.exit(f"no such file: {a.source}")
    e = series_dir(a.edit, create=True)
    pr = probe(src)
    if not pr.get("dur") or not pr.get("has_audio"):
        sys.exit(f"{src}: no duration or no sound track (ffprobe)")
    if not pr.get("w"):  # it came to light at extract, after the transcript and the approval (review 2026-12-19)
        sys.exit(f"{src.name} is sound only: clips are cut out of a recording with a picture. Give the video of this recording; "
                 f"a sound-only one can become a video with scenes or shots over the voice (references/no-speaker.md)")
    try:
        from reels_common import audio_offset
        off = audio_offset(src)
    except Exception:
        off = 0.0
    with editing_json(e / "longform.json", {}) as m:
        # the same recording, moved: its clips were cut from this identity, and a new path made them all again (2026-12-20)
        old = m.get("source") or {}
        was = old.get("identity")
        if not was and old.get("duration") and (abs(old["duration"] - pr["dur"]) > 0.05 or (old.get("w"), old.get("h")) != (pr["w"], pr["h"])):
            was = {"size": None}  # a series from before the mark: another length or picture is another recording
        if was and was.get("size") != src.stat().st_size:
            # another recording takes the place: a text that does not say whose it is, is of the one before (review 2026-12-23)
            for f in (transcript_file(e, m), e / "cues.json"):
                text = load_json(f) if f.is_file() else None
                if isinstance(text, dict) and not text.get("source_identity"):
                    save_json(f, {**text, "source_identity": was})
        m.update({"schema": SCHEMA, "source": {"file": rel(src, project), "name": src.name,
                                               "identity": was if same_file(was, src) else file_identity(src),
                                               "duration": round(pr["dur"], 3), "w": pr["w"], "h": pr["h"],
                                               "fps": pr["fps"], "audio_offset": off}})
        if a.preset:
            m["preset"] = a.preset
        m.setdefault("preset", None)
        m.setdefault("pad", PAD)
        m.setdefault("clips", {})
    horiz = pr["w"] and pr["h"] and pr["w"] > pr["h"]
    est = pr["dur"] * 2.5 / 1.6 / 60  # medium int8 on a laptop: ~2.5 min per 96 s
    print(f"{e / 'longform.json'}: {src.name}, {tc(pr['dur'])}, {pr['w']}x{pr['h']}, {pr['fps']} fps"
          + (" (horizontal: the clips use the framed format unless the preset says otherwise)" if horiz else ""))
    print("next, one of:\n"
          f"  transcribe.py {e.name} \"{rel(src, project)}\"   word by word, locally (faster-whisper ~{est:.0f} min on a laptop, TinyASR for Russian about 3 times quicker; run it in "
          "the background, it is cached)\n"
          f"  longform.py import {e.name} <subtitles.srt|.vtt|.json>   subtitles you already have: no Whisper, ±1-2 s")


def cmd_import(a):
    e = series_dir(a.edit)
    m = manifest(e)
    f = Path(a.file)
    if not f.is_file():
        sys.exit(f"no such file: {f}")
    raw = f.read_bytes()
    mark = file_identity(source_path(e, m)) if source_there(m) else m["source"].get("identity")  # it may be on a disk that is not plugged in
    try:  # a UTF-16 file by its mark, else UTF-8; cp1251 came in "imported" as U+FFFD in place of every letter (#31)
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        sys.exit(f"{f} is not UTF-8 or UTF-16 text (Windows-1251?): save it as UTF-8 and import it again")
    if f.suffix.lower() == ".json":
        try:
            doc = json.loads(text)
        except json.JSONDecodeError as x:
            sys.exit(f"{f}: not valid JSON (line {x.lineno}, column {x.colno}: {x.msg}): is the file whole?")
        if isinstance(doc, dict) and isinstance(doc.get("words"), list):
            from transcribe import check_doc
            errs = [x for x in check_doc(doc) if not x.startswith("note:")]
            if errs:
                sys.exit("not a valid word-level transcript:\n  " + "\n  ".join(errs[:10]))
            tf = transcript_file(e, m)
            if of_another(e, m, doc) and not a.force:
                sys.exit(f"{f} is the text of another recording (its source_identity is of another file than {m['source']['name']}): "
                         f"its times are not this one's. If it does fit, --force takes it")
            if tf.exists() and not a.force:
                sys.exit(f"{tf} exists (a word-level transcript of the recording): --force replaces it")
            doc.setdefault("source", m["source"]["name"])
            doc.setdefault("timeline", "video")
            doc["model"] = doc.get("model") or f"imported from {f.name}"
            doc["source_identity"] = mark
            save_json(tf, doc)
            print(f"{tf}: {len(doc['words'])} words, word by word (it is used instead of any cues)")
            return
        cues = cues_from_json(doc)
    else:
        cues = cues_from(parse_subtitles(text))
    if not cues:
        sys.exit(f"{f}: no cues found (SRT, WebVTT or JSON segments)")
    dur = m["source"]["duration"]
    if cues[-1]["end"] > dur + 5:
        warn(f"the subtitles run to {tc(cues[-1]['end'])}, the recording is {tc(dur)}: another file or another cut?")
    save_json(e / "cues.json", {"from": f.name, "source": m["source"]["name"], "source_identity": mark, "cues": cues})
    words = sum(words_said(c["text"]) for c in cues)
    music = sum(1 for c in cues if any(MUSIC_RE.search(t) for t in c.get("tags", [])))
    spk = sorted({c["speaker"] for c in cues if c.get("speaker")})
    print(f"{e / 'cues.json'}: {len(cues)} cues, {words} words, {tc(cues[0]['start'])}-{tc(cues[-1]['end'])}"
          + (f"; speakers: {', '.join(spk)}" if spk else "") + (f"; {music} cue(s) tagged music" if music else ""))
    if transcript_file(e, m).is_file():
        print(f"note: {transcript_file(e, m).name} (word by word) " + ("is of another recording and is not used" if of_another(
            e, m, load_json(transcript_file(e, m))) else "exists and is used first"))


def words_said(t):
    return read_words(t) if NO_SPACE.search(t) else len(t.split())


def outline_lines(e, m):
    """[(start, end, speaker, text, marks)] — phrases of the word-level transcript, or the cues."""
    s = text_of_recording(e, m)
    lines = []
    if s["kind"] == "words":
        from structure import join_punct, phrases
        for p in phrases(join_punct(s["words"])):
            lines.append([p["start"], p["end"], p.get("speaker"), p["text"], []])
    else:
        for c in (load_json(e / "cues.json", {}) or {}).get("cues") or []:
            marks = ["♪"] if any(MUSIC_RE.search(t) for t in c.get("tags", [])) else []
            lines.append([c["start"], c["end"], c.get("speaker"), c["text"], marks])
    for k, l in enumerate(lines):
        t = l[3].strip()
        if t.endswith(ASKS):
            l[4].append("?")
        elif k and lines[k - 1][3].strip().endswith(ASKS):
            l[4].append("→")
        if NUMBER_RE.search(t):
            l[4].append("#")
        if k and l[0] - lines[k - 1][1] >= BEAT_GAP:
            l[4].insert(0, "‖")
    return lines, s


def cmd_outline(a):
    e = series_dir(a.edit)
    m = manifest(e)
    lines, s = outline_lines(e, m)
    chunk = max(60.0, float(a.chunk))
    dur = m["source"]["duration"]
    n = max(1, int(-(-dur // chunk)))
    od = e / "outline"
    od.mkdir(exist_ok=True)
    for f in od.glob("part-*.md"):
        if re.fullmatch(r"part-\d+\.md", f.name):  # its own parts; the person's notes beside them stay
            f.unlink()
    spk_time = {}
    for l in lines:
        if l[2]:
            spk_time[l[2]] = spk_time.get(l[2], 0) + (l[1] - l[0])
    index = []
    for k in range(n):
        t0, t1 = k * chunk, min(dur, (k + 1) * chunk)
        mine = [l for l in lines if t0 <= l[0] < t1]
        body = [f"# Part {k + 1} of {n}: {tc(t0)}–{tc(t1)} ({m['source']['name']}, {s['kind']})", ""]
        for l in mine:
            mark = " ".join(x for x in l[4] if x != "‖")
            body.append(("‖ " if "‖" in l[4] else "") + f"[{tc(l[0])}] " + (f"{l[2]}: " if l[2] else "") + l[3]
                        + (f"  {mark}" if mark else ""))
        text = "\n".join(body) + "\n"
        (od / f"part-{k + 1:02d}.md").write_text(text, encoding="utf-8")
        index.append((k + 1, t0, t1, len(mine), sum(words_said(l[3]) for l in mine), len(text)))
        if a.part == k + 1:
            print(text)
    if a.part:
        return
    print(f"{od}: {n} part(s) of {chunk / 60:g} min from the {'word-level transcript' if s['kind'] == 'words' else 'imported subtitles (±1-2 s)'}"
          + ("" if s["punct"] else "; no punctuation: sentence edges are not checked"))
    for k, t0, t1, nl, nw, nc in index:
        print(f"  part-{k:02d}.md  {tc(t0)}–{tc(t1)}  {nl} lines, {nw} words, ~{nc // 3500 + 1}k of context")
    if spk_time:
        tot = sum(spk_time.values()) or 1
        print("speakers: " + ", ".join(f"{k} {v / tot:.0%}" for k, v in sorted(spk_time.items(), key=lambda x: -x[1])))
    print("marks: ‖ a pause of 2 s or more before the line (a possible seam) · ? a question · → its answer · # a number"
          " · ♪ music under the line. Read every part, note candidates per part, then choose across the parts.")


# --- check: resolve the cards' pieces --------------------------------------------------------------------------

def lcs_match(a, b):
    """Anchor words a against stream words b: -> (matched count, index in b of the first and last matched word,
    index in a of the first and last matched word)."""
    n, k = len(a), len(b)
    dp = [[0] * (k + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(k - 1, -1, -1):
            dp[i][j] = dp[i + 1][j + 1] + 1 if same_term(a[i], b[j]) else max(dp[i + 1][j], dp[i][j + 1])
    i = j = 0
    first = last = a_first = a_last = None
    while i < n and j < k:
        if same_term(a[i], b[j]) and dp[i][j] == dp[i + 1][j + 1] + 1:
            if first is None:
                first, a_first = j, i
            last, a_last = j, i
            i, j = i + 1, j + 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            i += 1
        else:
            j += 1
    return dp[0][0], first, last, a_first, a_last


EDGE_SLIP = 3  # unmatched first/last words of a phrase taken as misheard (≤ this many, no pause between)


def slip(words, toks, t, count, step):
    """Move a matched edge word t by up to `count` words (step -1: back, +1: on) over words the recognizer heard
    differently ("Vse, kovid" heard as "Soka net", a brand name in another script), stopping at a pause of 0.7 s.
    -> the word index of the new edge."""
    w = toks[t][1]
    for _ in range(min(count, EDGE_SLIP)):
        u = t + step
        if not 0 <= u < len(toks):
            break
        wu = toks[u][1]
        a, b = (words[wu], words[w]) if step < 0 else (words[w], words[wu])
        if wu != w and (b["start"] - a["end"] > 0.7 or SENTENCE_END.search(a["text"])):
            break  # a pause, or the end of the sentence before: that word is not the phrase's (the interviewer's "great.")
        t, w = u, wu
    return w


def find_words(s, phrase, lo, hi, near=None, last=False):
    """Where in [lo, hi] s of the recording the phrase is said. -> (finds sorted best first, anchor length): each find
    {score, start, end, w0, w1} (w0/w1: indexes of the first and last matched word)."""
    a = terms_of(phrase)
    if not a:
        return [], 0
    a = a[-12:] if last else a[:12]
    toks, words = s["terms"], s["words"]
    span = len(a) + 3
    finds = []
    for i in range(len(toks)):
        w = words[toks[i][1]]
        if w["start"] < lo - 0.01 or w["start"] > hi:
            continue
        if not any(same_term(toks[i][0], x) for x in a[:3]):
            continue
        b = [t for t, _ in toks[i:i + span]]
        got, f0, f1, a0, a1 = lcs_match(a, b)
        score = got / len(a)
        if score < MATCH_MIN or f0 is None:
            continue
        w0, w1 = toks[i + f0][1], toks[i + f1][1]
        if not last and a0:  # the phrase's first words not found: they were likely misheard, take them in
            w0 = slip(words, toks, i + f0, a0, -1)
        if last and a1 < len(a) - 1:
            w1 = slip(words, toks, i + f1, len(a) - 1 - a1, +1)
        finds.append({"score": round(score, 3), "start": words[w0]["start"], "end": words[w1]["end"], "w0": w0, "w1": w1})
    best = {}
    for f in finds:  # one find per stretch: the best of the overlapping ones
        key = f["w1"] if last else f["w0"]
        if key not in best or f["score"] > best[key]["score"]:
            best[key] = f
    out = []
    for f in sorted(best.values(), key=lambda x: (-x["score"], abs(x["start"] - near) if near is not None else 0)):
        if not any(abs(f["start"] - g["start"]) < 1.0 for g in out):
            out.append(f)
    return out, len(a)


def pick(finds, near, what):
    """The find to use, or an error text when two are equally good (a phrase said twice: a retake, a refrain).
    near breaks the tie when one find is TIE_NEAR s closer to it than every other."""
    if not finds:
        return None, f"{what}: not found in the transcript"
    top = finds[0]
    tied = [top] + [f for f in finds[1:] if f["score"] >= top["score"] - TIE and abs(f["start"] - top["start"]) > 3]
    if len(tied) == 1:
        return top, None
    if near is not None:
        tied.sort(key=lambda f: abs(f["start"] - near))
        if abs(tied[1]["start"] - near) - abs(tied[0]["start"] - near) >= TIE_NEAR:
            return tied[0], None
    return None, (f"{what}: said more than once (" + ", ".join(tc(f["start"]) for f in sorted(tied, key=lambda f: f["start"])[:4])
                  + "): give more words or a closer near")


def snap_seconds(s, t0, t1):
    """A piece given in seconds -> the words inside it (word edges). -> (w0, w1) or (None, None)."""
    wlist = s["words"]
    inside = [i for i, w in enumerate(wlist) if w["end"] > t0 + 0.05 and w["start"] < t1 - 0.05]
    return (inside[0], inside[-1]) if inside else (None, None)


def resolve_part(s, p, dur, prev_end=None):
    """One piece -> (resolved dict or None, errors, notes)."""
    errs, notes = [], []
    near = seconds(p.get("near"), "near")
    near_end = seconds(p.get("near_end"), "near_end")
    if p.get("from_words"):
        lo, hi = (near - NEAR_WINDOW, near + NEAR_WINDOW) if near is not None else (0.0, dur)
        f, err = pick(find_words(s, p["from_words"], lo, hi, near)[0], near, f"«{p['from_words'][:40]}»")
        if err:
            return None, [err], notes
        w0, start = f["w0"], f["start"]
        if p.get("to_words"):
            if near_end is not None:
                lo2, hi2 = near_end - NEAR_WINDOW, near_end + NEAR_WINDOW
            else:
                lo2, hi2 = start, start + TO_SPAN
            finds = [g for g in find_words(s, p["to_words"], max(lo2, start), hi2, near_end, last=True)[0]
                     if g["w1"] >= w0]
            g, err = pick(finds, near_end, f"«{p['to_words'][-40:]}»")
            if err:
                return None, [err], notes
            w1 = g["w1"]
        else:
            return None, ["a piece named by words needs to_words too (its last words)"], notes
    elif p.get("start") is not None and p.get("end") is not None:
        t0, t1 = seconds(p["start"], "start"), seconds(p["end"], "end")
        if t1 <= t0:
            return None, [f"end {tc(t1)} is not after start {tc(t0)}"], notes
        if t0 < -0.5 or t1 > dur + 0.5:
            return None, [f"{tc(t0)}–{tc(t1)} is outside the recording (0–{tc(dur)})"], notes
        w0, w1 = snap_seconds(s, t0, t1)
        if w0 is None:
            return None, [f"no words between {tc(t0)} and {tc(t1)}"], notes
        moved = max(abs(s["words"][w0]["start"] - t0), abs(s["words"][w1]["end"] - t1))
        if moved > 1.0:
            notes.append(f"seconds {tc(t0)}–{tc(t1)} snapped to the words {tc(s['words'][w0]['start'])}–"
                         f"{tc(s['words'][w1]['end'])}")
    else:
        return None, ["a piece needs from_words + to_words (with near), or start + end"], notes
    wlist = s["words"]
    r = {"start": round(wlist[w0]["start"], 3), "end": round(wlist[w1]["end"], 3), "w0": w0, "w1": w1,
         "first": said_text(wlist[w0:w0 + 6]), "last": said_text(wlist[max(w0, w1 - 5):w1 + 1])}
    if r["end"] <= r["start"]:
        errs.append(f"{tc(r['start'])}: the last words come before the first ones")
    elif r["end"] > dur + 0.5:  # words of subtitles longer than the recording (another version of it)
        errs.append(f"{tc(r['start'])}–{tc(r['end'])} is outside the recording (0–{tc(dur)}): the transcript is longer than it")
    return r, errs, notes


def quote(wlist, i, j):
    return said_text(wlist[max(0, i):max(0, j)])


def excluded_of(doc, dur):
    """The stretches not to be touched (clips.json -> excluded): [{start, end, why}] in seconds. Without "end" to the end of
    the recording, without "start" from its beginning."""
    out = []
    for n, x in enumerate(doc.get("excluded") or [], 1):
        s, e = seconds(x.get("start"), "excluded start"), seconds(x.get("end"), "excluded end")
        if s is None and e is None:
            sys.exit(f"excluded {n} ({x.get('why') or 'no reason given'}): give its start, its end or both")
        r = {"start": s or 0.0, "end": dur if e is None else e, "why": x.get("why")}
        if r["end"] <= r["start"]:  # it left out nothing, without a word (review 2027-01-02)
            sys.exit(f"excluded {n} ({x.get('why') or 'no reason given'}): its end {tc(r['end'])} is not after its start {tc(r['start'])}")
        out.append(r)
    return out


def in_excluded(r, excluded):
    """Where a piece {start, end} lies inside the excluded stretches: a list of messages."""
    held = [(min(r["end"], x["end"]) - max(r["start"], x["start"]), x) for x in excluded]
    return [f"{o:.2f} s inside the excluded stretch {tc(x['start'])}–{tc(x['end'])}" + (f" ({x['why']})" if x.get("why") else "")
            for o, x in held if o > 0.01]  # a name is said in 0.2 s; under that it is the rounding of two edges


def excluded_now(card, doc, dur):
    """The pieces of a checked card that lie in a stretch excluded since: a list of messages. The check may be older than the
    list of what not to touch (a topic is named once the person has seen the cards)."""
    ex = excluded_of(doc, dur)
    return [f"piece {chr(97 + k)}: {m}" for k, p in enumerate(card.get("parts") or []) if p.get("resolved")
            for m in in_excluded(p["resolved"], ex)]


def check_card(s, card, others, excluded, length, dur):
    """-> (resolved parts or None, errors, warnings)."""
    errs, warns, res = [], [], []
    wlist = s["words"]
    parts = card.get("parts") or []
    if not parts:
        return None, ["no parts"], warns
    for k, p in enumerate(parts):
        r, e1, notes = resolve_part(s, p, dur)
        lab = f"piece {chr(97 + k)}"
        errs += [f"{lab}: {x}" for x in e1]
        warns += [f"{lab}: {x}" for x in notes]
        if r is None:
            res.append(None)
            continue
        res.append(r)
        if r["end"] - r["start"] < 1.5:
            warns.append(f"{lab}: only {r['end'] - r['start']:.1f} s")
        errs += [f"{lab}: {x}" for x in in_excluded(r, excluded)]
        if s["punct"]:
            w0, w1 = r["w0"], r["w1"]
            if w0 > 0 and not SENTENCE_END.search(wlist[w0 - 1]["text"]) and wlist[w0]["start"] - wlist[w0 - 1]["end"] < 0.3:
                warns.append(f"{lab} starts mid-sentence at {tc(wlist[w0]['start'])}: «…{quote(wlist, w0 - 5, w0)} | "
                             f"{quote(wlist, w0, w0 + 4)}»")
            if (w1 + 1 < len(wlist) and not SENTENCE_END.search(wlist[w1]["text"])
                    and wlist[w1 + 1]["start"] - wlist[w1]["end"] < 0.3):
                warns.append(f"{lab} ends mid-sentence at {tc(wlist[w1]['end'])}: «{quote(wlist, w1 - 3, w1 + 1)} | "
                             f"{quote(wlist, w1 + 1, w1 + 5)}…»")
        spk = []
        for w in wlist[r["w0"]:r["w1"] + 1]:
            if w.get("speaker") and (not spk or spk[-1][0] != w["speaker"]):
                spk.append((w["speaker"], w["start"]))
        if len(spk) > 1:
            warns.append(f"{lab}: the speaker changes inside it (" + ", ".join(f"{a} {tc(t)}" for a, t in spk[:5])
                         + ")" + ("" if card.get("other_voice") == "keep" else ": cut the other voice or set other_voice: keep"))
    if any(r is None for r in res):
        return None, errs, warns
    first = terms_of(" ".join(w["text"] for w in wlist[res[0]["w0"]:res[0]["w0"] + 6]))
    hit = next((" ".join(p) for p in BACKREF_PHRASES if any(tuple(first[i:i + len(p)]) == p for i in range(len(first)))), None)
    if not hit and first and first[0] in BACKREF_FIRST:
        hit = first[0]
    if hit:
        warns.append(f"the clip opens with «{hit}» («{res[0]['first']}»): does it make sense without what came before?")
    total = sum(r["end"] - r["start"] for r in res)
    lo, hi = length
    if not lo <= total <= hi:
        warns.append(f"{total:.0f} s of speech: outside {lo:g}–{hi:g} s (before the cut removes pauses)")
    allow = set(card.get("allow") or [])
    text = set(t for r in res for t in terms_of(" ".join(w["text"] for w in wlist[r["w0"]:r["w1"] + 1])) if len(t) >= 4)
    for o in others:
        if o["id"] == card["id"] or not o.get("_res"):
            continue
        shared = sum(max(0.0, min(r["end"], q["end"]) - max(r["start"], q["start"])) for r in res for q in o["_res"])
        if shared > OVERLAP_MAX and f"overlap:{o['id']}" not in allow:
            warns.append(f"shares {shared:.0f} s with card {o['id']} (allow \"overlap:{o['id']}\" if both are meant)")
        if text and o.get("_text"):
            j = len(text & o["_text"]) / max(1, len(text | o["_text"]))
            if j >= DUP_MIN and shared <= OVERLAP_MAX and f"dup:{o['id']}" not in allow:
                warns.append(f"says much the same as card {o['id']} ({j:.0%} of the words)")
    card["_text"] = text
    return res, errs, warns


def resolved_key(res):
    return fingerprint([[round(r["start"], 1), round(r["end"], 1)] for r in res]) if res else None


def load_cards(e):
    f = e / "clips.json"
    doc = load_json(f)
    if not doc or not isinstance(doc.get("clips"), list):
        sys.exit(f"no cards yet: {f} with {{\"clips\": [...]}} (references/longform.md)")
    ids = [str(c.get("id", "")) for c in doc["clips"]]
    for c in doc["clips"]:
        safe_slug(str(c.get("id", "")), "card id")
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        sys.exit(f"{f}: card ids repeat: {', '.join(dup)}")
    return f, doc


def asked_key(card):
    """What the card asks for: its pieces as written, without what check found (resolved)."""
    return fingerprint([{k: v for k, v in p.items() if k != "resolved"} for p in card.get("parts") or []])


def cmd_check(a):
    e = series_dir(a.edit)
    m = manifest(e)
    s = text_of_recording(e, m)
    dur = m["source"]["duration"]
    f, _ = load_cards(e)
    n_err = 0
    with editing_json(f, {}) as doc:
        excluded = excluded_of(doc, dur)
        length = tuple(float(v) for v in (doc.get("length") or LENGTH))
        cards = doc["clips"]
        gone = [x for x in a.clip or [] if x not in {str(c["id"]) for c in cards}]
        if gone:
            sys.exit(f"no card {', '.join(gone)} in {f} (there are: {', '.join(str(c['id']) for c in cards) or 'none'})")
        for c in cards:  # first run: every card's pieces, for the overlap and sameness checks
            res = []
            for p in c.get("parts") or []:
                r, _e, _n = resolve_part(s, p, dur)
                res.append(r)
            c["_res"] = res if res and all(res) else None
            if c["_res"]:
                c["_text"] = set(t for r in res for t in terms_of(" ".join(w["text"] for w in s["words"][r["w0"]:r["w1"] + 1]))
                                 if len(t) >= 4)
        for c in cards:
            if a.clip and str(c["id"]) not in a.clip:
                continue
            res, errs, warns = check_card(s, c, cards, excluded, length, dur)
            for p, r in zip(c.get("parts") or [], res or [None] * len(c.get("parts") or [])):
                if r:
                    p["resolved"] = {"start": r["start"], "end": r["end"], "rev": s["rev"]}
                else:
                    p.pop("resolved", None)
            key = resolved_key(res)
            dropped = c.get("status") == "approved" and c.get("approved_rev") not in (None, key)
            if dropped:
                c["status"] = "proposed"
                warns.insert(0, "its pieces moved since the person approved it: approve it again")
            c["check"] = {"rev": s["rev"], "key": key, "asked": asked_key(c), "errors": errs, "warnings": warns,
                          "length": round(sum(r["end"] - r["start"] for r in res), 1) if res else None}
            n_err += len(errs)
            head = f"{c['id']} {c.get('title', '')[:50]}"
            span = " + ".join(f"{tc(r['start'])}–{tc(r['end'])}" for r in res) if res else "—"
            print(f"{head}: {span}" + (f", {c['check']['length']:.0f} s" if res else "")
                  + (f"  [{c.get('status', 'proposed')}]"))
            for x in errs:
                print(f"   ERROR {x}")
            for x in warns:
                print(f"   warn  {x}")
        for c in cards:
            c.pop("_res", None)
            c.pop("_text", None)
    print(f"source of the times: {s['file'].name} ({'word by word' if s['kind'] == 'words' else 'subtitles, ±1-2 s'})"
          + ("" if s["punct"] else "; no punctuation: sentence edges not checked"))
    if n_err:
        print(f"{n_err} error(s): fix the cards (more words, a closer near, another piece) and run check again")
        return 1
    return 0


# --- sheet and mark -----------------------------------------------------------------------------------------------

def count(items, word):
    n = len(items or [])
    return f"{n} {word}" + ("" if n == 1 else "s")


def cmd_sheet(a):
    e = series_dir(a.edit)
    m = manifest(e)
    f, doc = load_cards(e)
    cards = doc["clips"]
    L = [f"# Series from {m['source']['name']} ({tc(m['source']['duration'])})", ""]
    if doc.get("goal"):
        L += [f"**Goal:** {doc['goal']}", ""]
    if doc.get("blockers"):
        L += ["**Before publishing:**"] + [f"- {b}" for b in doc["blockers"]] + [""]
    L += ["| # | Title | Rubric | Length | Wave | Status | Check |", "|---|---|---|---|---|---|---|"]
    for c in cards:
        ck = c.get("check") or {}
        mark = ("IN AN EXCLUDED STRETCH" if excluded_now(c, doc, m["source"]["duration"]) else "not checked" if not ck else count(ck.get("errors"), "error") if ck.get("errors")
                else count(ck.get("warnings"), "warning") if ck.get("warnings") else "ok")
        ln = f"~{ck['length']:.0f} s" if ck.get("length") else "—"
        L.append(f"| {c['id']} | {c.get('title', '')} | {c.get('rubric', '—')} | {ln} | {c.get('wave', '—')} | "
                 f"{c.get('status', 'proposed')} | {mark} |")
    L.append("")
    for c in cards:
        ck = c.get("check") or {}
        L += [f"## {c['id']} · {c.get('title', '')}", ""]
        for k, p in enumerate(c.get("parts") or []):
            r = p.get("resolved")
            when = f"{tc(r['start'])}–{tc(r['end'])}" if r else "not found"
            words = (f"«{p.get('from_words', '')}» … «{p.get('to_words', '')}»" if p.get("from_words")
                     else "by seconds")
            L.append(f"- piece {chr(97 + k)}: {when} — {words}")
        for piece_id, label in (("hook", "Hook"), ("why", "Why"), ("ending", "Ending"), ("speaker", "Speaker"),
                           ("other_voice", "The other voice")):
            if c.get(piece_id):
                L.append(f"- {label}: {c[piece_id]}")
        if c.get("risks"):
            L.append("- Risks: " + "; ".join(c["risks"]))
        for x in dict.fromkeys([*(ck.get("errors") or []), *excluded_now(c, doc, m["source"]["duration"])]):  # named after the check too
            L.append(f"- ⛔ {x}")
        for x in ck.get("warnings") or []:
            L.append(f"- ⚠ {x}")
        L.append("")
    if doc.get("excluded"):
        L += ["## Excluded", ""] + [f"- {tc(x['start'])}–{tc(x['end'])}: {x['why'] or ''}"
                                    for x in excluded_of(doc, m["source"]["duration"])] + [""]
    out = e / "series.md"
    out.write_text("\n".join(L), encoding="utf-8")
    print(f"{out}: {len(cards)} card(s); show it to the person, then: longform.py mark {e.name} <ids> --as approved")


def cmd_mark(a):
    e = series_dir(a.edit)
    dur = manifest(e)["source"]["duration"]
    f, _ = load_cards(e)
    if a.status not in STATUSES:
        sys.exit(f"--as: {', '.join(STATUSES)}")
    done, refused = [], []
    with editing_json(f, {}) as doc:
        by = {str(c["id"]): c for c in doc["clips"]}
        for i in a.ids:
            c = by.get(str(i))
            if c is None:
                refused.append(f"{i}: no such card")
                continue
            if a.status == "approved":
                ck = c.get("check") or {}
                if not ck or ck.get("errors") or not ck.get("key"):
                    refused.append(f"{i}: " + ("not checked yet (longform.py check)" if not ck else "has errors"))
                    continue
                banned = excluded_now(c, doc, dur)
                if banned:
                    refused.append(f"{i}: {'; '.join(banned)}")
                    continue
                c["approved_rev"] = ck["key"]
            c["status"] = a.status
            done.append(str(i))
    if done:
        print(f"{f}: {', '.join(done)} → {a.status}")
    for x in refused:
        print("  not marked: " + x)
    return 1 if refused else 0


# --- extract ------------------------------------------------------------------------------------------------------

def cut_piece(src, t0, dur, out):
    """[t0, t0 + dur) of the recording -> its own file, re-encoded (frame-exact), into a temp name, then replaced."""
    tmp = out.with_name(f".{out.stem}.{os.getpid()}.{uuid.uuid4().hex[:6]}{out.suffix}")
    try:
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(src),
             "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264", "-preset", "medium", "-crf", "16",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(tmp)])
        os.replace(tmp, out)
    finally:
        if tmp.exists():
            tmp.unlink()


def slice_doc(parent, t0, t1, lang, ident_, off, frag_name):
    """The parent transcript's words inside [t0, t1), on the piece's own timeline (t - t0)."""
    words = []
    for w in parent.get("words") or []:
        if w.get("type", "word") != "word":
            continue
        s0, s1 = float(w["start"]), float(w["end"])
        if s0 >= t0 - 0.005 and s1 <= t1 + 0.005:
            words.append({**w, "start": round(max(0.0, s0 - t0), 3), "end": round(min(t1 - t0, s1 - t0), 3)})
    return {"language_code": lang, "text": said_text(words), "words": words,
            "source": frag_name, "source_identity": ident_, "model": f"{parent.get('model') or 'transcript'} (slice)",
            "timeline": "video", "audio_offset": off,
            "slice_of": {"source": parent.get("source"), "start": round(t0, 3), "end": round(t1, 3)}}


def reelcfg(*args):
    r = subprocess.run([sys.executable, str(HERE / "reelcfg.py"), *map(str, args)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit(f"reelcfg.py {' '.join(map(str, args))} failed:\n{(r.stderr or r.stdout)[-800:]}")
    return r.stdout.strip()


def folder_owner(project, ce, e, card_id):
    """(series, card) another clip was extracted into this folder by, or None: series "demo-1" with card 2 and series
    "demo" with card 1-2 have one folder name, and so do cards A and a on Windows and macOS."""
    for lf in sorted((project / "edit").glob("*/longform.json")):
        for cid, rec in ((load_json(lf, {}) or {}).get("clips") or {}).items():
            if Path(str(rec.get("folder", ""))).name.lower() == ce.name.lower() and (lf.parent.name, str(cid)) != (e.name, str(card_id)):
                return lf.parent.name, str(cid)
    return None


CARD_MARKS = ("<!-- clip card: rewritten by longform.py extract -->", "<!-- /clip card -->")


def write_project_md(ce, card, e, m, pieces, recut):
    """The clip's project.md: the next session starts from it. The card's part between the marks follows every extract (the
    old seconds and hook stayed after a changed card); the decisions and open items below it are the person's."""
    f = ce / "project.md"
    part = [CARD_MARKS[0], f"Clip {card['id']} of the series {e.name}: from the long recording {m['source']['name']}, "
            + ", ".join(f"piece {x[PIECE_ID]} {tc(x['offset'])}–{tc(x['end'])} ({x['file']})" for x in pieces) + ".",
            "Times in cut.json are seconds of each piece's own file; the recording's second = piece offset + "
            "the piece's second.", "", "## Card", ""]
    for k, label in (("hook", "Hook"), ("why", "Why"), ("ending", "Ending"), ("speaker", "Speaker"), ("other_voice", "The other voice")):
        if card.get(k):
            part.append(f"- {label}: {card[k]}")
    if card.get("risks"):
        part.append("- Risks: " + "; ".join(card["risks"]))
    part = "\n".join(part + [CARD_MARKS[1]])
    if not f.exists():
        save_text(f, f"# {card.get('title') or ce.name}\n\n{part}\n\n## Decisions\n\n## Open items\n")
        return
    old = f.read_text(encoding="utf-8")
    a, b = old.find(CARD_MARKS[0]), old.find(CARD_MARKS[1])
    if 0 <= a < b:
        save_text(f, old[:a] + part + old[b + len(CARD_MARKS[1]):])
    elif recut:  # written by a version before the marks, or by hand
        warn(f"{f.name} describes the pieces cut before; the new ones: " + part.splitlines()[1])


def label_by_cues(doc, cues, t0):
    """Whisper gives no speaker labels; the imported subtitles' names go to the piece's words by time. -> how many words
    got one, or None when there is nothing to do (no names, or the words have labels)."""
    cues = [c for c in cues if c.get("speaker")]
    words = [w for w in doc.get("words") or [] if w.get("type", "word") == "word" and w.get("start") is not None]
    if not cues or not words or any(speaker_of(w) for w in words):
        return None
    n = 0
    for w in words:
        t = t0 + (float(w["start"]) + float(w["end"])) / 2
        c = min(cues, key=lambda c: max(c["start"] - t, t - c["end"], 0.0))
        if max(c["start"] - t, t - c["end"], 0.0) <= 1.0:  # subtitles are a second off at their edges
            w["speaker"], n = c["speaker"], n + 1
    return n


def cmd_extract(a):
    project = project_root()
    e = series_dir(a.edit)
    m = manifest(e)
    src = source_path(e, m)
    if not same_file(m["source"]["identity"], src):
        if src.stat().st_size != m["source"]["identity"].get("size") and not a.force:
            # another recording under the same name: the pieces cut before came from the old one and counted as fresh, so
            # one series held clips of two recordings (review 2026-12-19)
            sys.exit(f"{src.name} is another file than the one this series was started with (its size differs): register it "
                     f"with longform.py init edit/{e.name} \"{rel(src, project)}\", transcribe it, then check and approve the "
                     f"cards again. Nothing was changed")
        warn(f"{src.name} changed since longform.py init (its time): the transcript's times may not fit it")
    f, doc = load_cards(e)
    card = next((c for c in doc["clips"] if str(c["id"]) == str(a.id)), None)
    if card is None:
        sys.exit(f"no card {a.id} in {f}")
    s = text_of_recording(e, m)
    ck = card.get("check") or {}
    if not a.force:
        if not known_rev(ck.get("rev"), s) or not ck.get("key"):
            sys.exit(f"card {a.id} was not checked against the current transcript: longform.py check {e.name}")
        if ck.get("asked") not in (None, asked_key(card)):  # its old seconds were cut, exit code 0 (review 2026-12-19)
            sys.exit(f"card {a.id} was changed after its check: longform.py check {e.name}, then the person approves it again")
        if ck.get("errors"):
            sys.exit(f"card {a.id} has errors (longform.py check): fix them first")
        banned = excluded_now(card, doc, m["source"]["duration"])
        if banned:  # named after the check: the clip had the very words the person asked to leave out (review 2026-12-23)
            sys.exit(f"card {a.id}: {'; '.join(banned)}: change its pieces, then longform.py check {e.name}")
        if card.get("status") != "approved":
            sys.exit(f"card {a.id} is {card.get('status', 'proposed')}: the person approves the list first "
                     f"(longform.py mark {e.name} {a.id} --as approved), or --force")
    parts = [p.get("resolved") for p in card.get("parts") or []]
    if not parts or not all(parts):
        sys.exit(f"card {a.id}: its pieces are not resolved (longform.py check)")
    cid = f"{e.name}-{safe_slug(str(card['id']), 'card id')}"
    ce = project / "edit" / cid
    owner = folder_owner(project, ce, e, card["id"])
    if owner:
        sys.exit(f"{rel(ce, project)} is the clip of card {owner[1]} of the series {owner[0]}: extracting card {card['id']} of "
                 f"{e.name} there would replace its footage. Give this card another id in {f.name} (then check and approve it). "
                 f"Nothing was changed")
    voice_over_refusal(ce)  # before the first change of the clip's folder: a refusal leaves it exactly as it was
    (ce / "src").mkdir(parents=True, exist_ok=True)
    (ce / "transcripts").mkdir(exist_ok=True)
    rec = (m.get("clips") or {}).get(str(card["id"])) or {}
    pad = float(a.pad if a.pad is not None else rec_pad(m, rec))  # the clip's own margin: the series' one cut it again, edits and all
    fps = float(m["source"].get("fps") or 30)
    dur_src = float(m["source"]["duration"])
    tf = transcript_file(e, m)
    parent = load_json(tf) if s["kind"] == "words" else None
    lang = (parent or {}).get("language_code") or a.language
    inputs = inputs_of(m, parts, pad, s["rev"])
    excluded = excluded_of(doc, dur_src)
    pieces = []
    recut = len(rec.get("pieces") or []) != len(parts)  # a piece added or dropped: the old cut.json no longer fits
    from transcribe import check_doc, source_wav
    for k, p in enumerate(parts):
        piece_id = chr(97 + k)
        t0 = max(0.0, math.floor((p["start"] - pad) * fps) / fps)
        t1 = min(dur_src, p["end"] + pad)
        for x in excluded:  # the margin stops at what is left out: those words were in the clip's file and in its transcript, where
            if x["end"] <= p["start"] + 0.011:  # nothing says any more that they may not be used (review 2027-01-02)
                t0 = max(t0, min(math.ceil(x["end"] * fps - 1e-6), math.floor(p["start"] * fps)) / fps)
            if x["start"] >= p["end"] - 0.011:
                t1 = min(t1, max(x["start"], p["end"]))
        frag = ce / "src" / f"{cid}{piece_id}.mp4"  # the folder's name: short and safe, whatever the recording is called
        old = next((x for x in rec.get("pieces") or [] if x.get("key") == piece_id), None)
        same = (rec.get("inputs") in (inputs, inputs_of(m, parts, pad, s["rev_before"])) and old
                and abs(old["offset"] - t0) < 0.001 and abs(old["end"] - t1) < 0.001)
        fresh = same and same_file(old.get("identity"), frag)
        if not fresh:
            print(f"piece {piece_id}: {tc(t0)}–{tc(t1)} of {src.name} -> {rel(frag, project)} ...", flush=True)
            cut_piece(src, t0, t1 - t0, frag)
            recut = recut or not same  # a file that was only gone is the same seconds again: cut.json, edited since, still fits them
        pr = probe(frag)
        with locked(ce / f"audio16k-{frag.stem}.wav"):
            wav, fid, off = source_wav(ce, frag)
        out = ce / "transcripts" / f"{frag.stem}.json"
        how = "slice"
        if parent is not None:
            d = slice_doc(parent, t0, t0 + (pr.get("dur") or (t1 - t0)), lang, fid, off, frag.name)
            errs = [x for x in check_doc(d) if not x.startswith("note:")]  # a long word is a note, not a fault
            if errs:
                sys.exit(f"the slice of piece {piece_id} is not a valid transcript: {errs[0]}")
            cur = load_json(out) if out.is_file() else None
            if not (fresh and isinstance(cur, dict) and same_file(cur.get("source_identity"), frag)):  # the same piece keeps its words:
                if cur and cur.get("words") != d["words"]:  # a word corrected by hand came back wrong (review 2026-12-19)
                    from transcribe import backup_path
                    b = backup_path(out, cur, "prev")
                    if b:
                        save_json(b, cur)
                        warn(f"{out.name} is cut anew from the whole transcript; the one before (its corrections too) is {b.name}")
                save_json(out, d)
        else:
            how = "whisper"
            print(f"piece {piece_id}: no word-level transcript of the recording: the piece's own words (Whisper) ...", flush=True)
            # transcribe.py knows whether its cache fits the model and the language asked for now
            r = subprocess.run([sys.executable, str(HERE / "transcribe.py"), str(ce), str(frag),
                                *(["--model", a.model] if a.model else []), *(["--language", lang] if lang else [])])
            if r.returncode != 0:
                sys.exit(f"transcribe.py failed on piece {piece_id}")
            d = load_json(out) or {}
            named = label_by_cues(d, (load_json(s["file"], {}) or {}).get("cues") or [], t0)
            if named:
                save_json(out, d)
                print(f"piece {piece_id}: the speakers of {named} words are from the subtitles (by time, ±1 s): check them where "
                      f"one speaker takes over from the other")
        local = local_edges(load_json(out) or {}, card["parts"][k], p, t0)
        pieces.append({"key": piece_id, "file": rel(frag, project), "transcript": rel(out, project), "offset": round(t0, 3),
                       "end": round(t1, 3), "start_in": local[0], "end_in": local[1], "identity": file_identity(frag),
                       "words": how, "wav": rel(wav, project), **({"dur": pr["dur"]} if pr.get("dur") else {})})
    wrote = write_cut(ce, project, card, pieces, recut=bool(rec) and bool(recut))
    # recorded right after cut.json: a stop below (a preset that is not there, a setting refused) left a clip nobody knew
    # of, and the next extract kept a cut.json of other pieces (review 2026-12-19)
    with editing_json(e / "longform.json", {}) as mm:
        mm.setdefault("clips", {})[str(card["id"])] = {"folder": rel(ce, project), "inputs": inputs, "pad": pad,
                                                       "pieces": pieces, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    # the series' settings go into a new reel.json; a run that stopped between the preset and the --set leaves the mark,
    # and the next extract applies them again: reel.json was there, so they were never set (review 2026-11-17 #32)
    pending = ce / ".series-settings-pending"
    new_reel = not (ce / "reel.json").is_file() or pending.is_file()
    if new_reel:
        pending.write_text("", encoding="utf-8")
        applied = []
        if m.get("preset"):
            print(reelcfg("preset", "use", m["preset"], str(ce)))
            applied.append(f"preset {m['preset']}")
        sets = {}
        rub = (doc.get("rubrics") or {}).get(card.get("rubric") or "") or {}
        for k2 in ("label", "profile", "content_format"):
            if rub.get(k2):
                sets[k2] = rub[k2]
        sets.update(card.get("settings") or {})
        now = load_json(ce / "reel.json", {}) or {}
        w, h = m["source"].get("w") or 0, m["source"].get("h") or 0
        if w > h and "format" not in sets and "format" not in now:
            sets["format"] = "framed"
        if sets:
            print(reelcfg("save", str(ce), "--set", *[f"{k2}={v if isinstance(v, str) else json.dumps(v)}"  # null, not "None"
                                                     for k2, v in sets.items()]))
        pending.unlink()
    write_project_md(ce, card, e, m, pieces, recut)
    print(f"{rel(ce, project)}: {len(pieces)} piece(s), words by {'slice of the whole transcript' if parent is not None else 'Whisper on each piece'}"
          + {"new": "; cut.json written (rough edges from the words)",
             "rewritten": "; the pieces were cut again: cut.json written anew from their words, the old one kept as "
                          "cut.prev-<time>.json (its ranges, fix_at and retime were seconds of the old pieces; speed, "
                          "look and fix carried over); final.mp4 and everything after it are stale until cut.py runs",
             "same": "; cut.json kept as it was",
             "differs": "; cut.json kept as it was — its sources differ from the new pieces, check them"}[wrote]
          + ("; reel.json from the series" if new_reel else ""))
    print(f"next: speech_mask.py on each piece for the real edges -> cut.json ranges, then the usual steps from 5 "
          f"(cut plan, cut.py, faces, stage, check.py, kit.py render) in {rel(ce, project)}")


def voice_over_refusal(ce):
    """A clip folder whose cut list puts a picture of its own over the sound (cut.json "picture", a voice-over: core
    references/no-speaker.md) is not supported by long-form extract: a new extract would replace the pieces its
    picture blocks and seconds point at. Checked before anything in the folder changes."""
    cut = load_json(ce / "cut.json") if (ce / "cut.json").is_file() else None
    cap = load_json(ce / "captions.json") if (ce / "captions.json").is_file() else None
    if (isinstance(cut, dict) and cut.get("picture")) or (isinstance(cap, dict) and not follows_sound(cap)):
        sys.exit(f"{ce.name}: its cut.json puts a picture of its own over the sound (a voice-over \"picture\" block): "
                 f"long-form extract is not supported for such a clip; nothing in {ce.name} was changed. Edit it as a "
                 f"plain video (cut.py), or move it to another folder and extract the card again")


def local_edges(doc, part, res, t0):
    """The piece's first and last words on its own timeline: the anchors found again in its own transcript (a Whisper
    run on the piece hears the edges better than subtitles did), else the resolved seconds minus the offset."""
    wlist = [w for w in doc.get("words") or [] if w.get("type", "word") == "word" and str(w.get("text", "")).strip()]
    guess = (round(res["start"] - t0, 3), round(res["end"] - t0, 3))
    if not wlist or not part.get("from_words"):
        return guess
    s = {"words": [{"text": str(w["text"]).strip(), "start": float(w["start"]), "end": float(w["end"]),
                    "speaker": speaker_of(w)} for w in wlist]}
    s["terms"] = [(t, i) for i, w in enumerate(s["words"]) for t in terms_of(w["text"])]
    a, _ = find_words(s, part["from_words"], guess[0] - 4, guess[0] + 4, guess[0])
    b, _ = find_words(s, part.get("to_words") or "", guess[1] - 4, guess[1] + 4, guess[1], last=True)
    st = a[0]["start"] if a else guess[0]
    en = b[0]["end"] if b else guess[1]
    return (round(st, 3), round(en, 3)) if en > st else guess


CUT_KEEP = ("fps", "speed", "look", "scale", "level", "fix")  # what is not seconds of a piece: survives a re-extract


def write_cut(ce, project, card, pieces, recut=False):
    """cut.json for the clip: a source per piece and a range per piece from its words (rough: speech_mask.py sets the
    real edges). An existing cut.json is kept while its pieces are the same files with the same content. When extract
    cut the pieces again (another card, transcript or pad: review of PR #27), its ranges, speakers, fix_at and retime
    are seconds of the old files: it goes to cut.prev-<time>.json and a new one is written from the new words, keeping
    what is not seconds (CUT_KEEP). -> "new" | "same" | "differs" | "rewritten"."""
    f = ce / "cut.json"
    sources = {x["key"]: {"file": x["file"], "transcript": x["transcript"]} for x in pieces}
    ranges = [{"source": x["key"], "start": max(0.0, round(x["start_in"] - 0.05, 3)), "end": round(min(x["end_in"] + 0.08, x.get("dur") or 1e9), 3),
               "beat": f"piece {x[PIECE_ID]}"} for x in pieces]
    with locked(f):
        cur = load_json(f, None) if f.is_file() else None
        if cur is not None and not recut:
            same = {k: v.get("file") for k, v in (cur.get("sources") or {}).items()} == {k: v["file"] for k, v in sources.items()}
            return "same" if same else "differs"
        doc = {"fps": 30}
        if cur is not None:
            save_json(ce / f"cut.prev-{time.strftime('%Y%m%d-%H%M%S')}.json", cur)
            doc.update({k: cur[k] for k in CUT_KEEP if k in cur})
        doc.update({"sources": sources, "ranges": ranges})
        save_json(f, doc)
    return "new" if cur is None else "rewritten"


# --- camera: a camera.json proposal for a framed clip ---------------------------------------------------------------
# The rules are the ones a 12-clip series was framed by by hand (a 36-minute 1080p two-person interview): three shot
# sizes, wide 1.0 / medium / close within the window's zoom margin, the frame shifted toward who speaks, a shot change
# on a pause between phrases or on a join of the pieces, a shot held 1.5-3.5 s (playbook PACE-1), the cycle
# wide -> medium -> close -> medium of SKILL.md section 9. Who sits where is not measured (no active-speaker detection):
# one person answers it once per series (--side), the series keeps it.

CAM_MIN, CAM_MAX, CAM_AIM = 1.5, 3.5, 2.6  # s a shot holds; the hold a change is sought near
CAM_GAP = 0.1         # s: the shortest pause between words a shot may change on (references/camera.md); a join always
CAM_CEIL = 1.3        # the picture's ceiling: the window's enlargement of the source times the push-in (techniques.md)
CAM_LOW = 1.06        # the push-in left when the enlargement alone exceeds the ceiling (720p and below)
CAM_MEDIUM = 0.6      # a medium shot's push-in: this share of the close-up's
CAM_LEAN = 0.15       # a wide shot leans this share from the speaker toward the middle (of the pair, or of the picture)
CAM_TOWARD = 0.35     # a medium shot sits this share of the way from the close-up's frame to the wide one's
CAM_CHIN = 0.2        # the frame's center this share of the face's height below the face's center (below the eyes)
CAM_PAIR = 60         # px kept around both faces for a wide two-shot
CAM_SEEN = 1.0        # s of samples a face group needs to be a person, whatever its share of the faces
CYCLE = ("wide", "medium", "close", "medium")
SIDE_NAMES = {1: ["center"], 2: ["left", "right"], 3: ["left", "center", "right"]}


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def clip_card(ce, project):
    """The series and card an extracted clip folder comes from -> (series folder, manifest, card); Nones: a clip
    folder of its own."""
    for lf in sorted((project / "edit").glob("*/longform.json")):
        m = load_json(lf, {}) or {}
        for cid, rec in (m.get("clips") or {}).items():
            if Path(str(rec.get("folder", ""))).name == ce.name:
                doc = load_json(lf.parent / "clips.json", {}) or {}
                card = next((c for c in doc.get("clips") or [] if str(c.get("id")) == str(cid)), None)
                return lf.parent, m, card
    return None, None, None


def face_groups(samples, spans, step=0.25):
    """The faces of the samples inside spans [(t0, t1)] -> the people, left to right: [{x, y, w, h, n}] (median center
    and size, screen coordinates). 1D on x: a gap between face centers wider than 1.5 face widths (at least 80 px)
    parts two people. A group is noise (a false face the filter kept) only when it has under 5 % of the faces AND is
    seen on less than CAM_SEEN of samples: an interviewer on screen for one 1.5 s turn of a long clip is a person (review of
    PR #28: dropped, the interviewer's shot went to the guest without asking who sits where)."""
    pts = sorted(((f[0] + f[2] / 2, f, s["t"]) for s in samples if any(a - 1e-6 <= s["t"] < b for a, b in spans)
                  for f in s["faces"]), key=lambda p: p[0])
    if not pts:
        return []
    gap = max(80.0, 1.5 * median([p[1][2] for p in pts]))
    groups, cur = [], [pts[0]]
    for p in pts[1:]:
        if p[0] - cur[-1][0] > gap:
            groups.append(cur)
            cur = []
        cur.append(p)
    groups.append(cur)
    keep = [g for g in groups if len(g) >= 0.05 * len(pts) or len({p[2] for p in g}) * step >= CAM_SEEN - 1e-6]
    return [{"x": median([p[0] for p in g]), "y": median([p[1][1] + p[1][3] / 2 for p in g]),
             "w": median([p[1][2] for p in g]), "h": median([p[1][3] for p in g]), "n": len(g)} for g in keep]


def side_names(n):
    return SIDE_NAMES.get(n) or [str(k + 1) for k in range(n)]


def parse_sides(text):
    """--side "guest=left,interviewer=right" -> {"guest": "left", "interviewer": "right"}."""
    out = {}
    for item in str(text or "").split(","):
        if item.strip():
            who, _, where = item.rpartition("=")
            if not who.strip() or not where.strip():
                sys.exit(f"--side {text!r}: speaker=side pairs, e.g. guest=left,interviewer=right")
            out[who.strip()] = where.strip().lower()
    return out


def with_sides(sides, given):
    """The known sides with the ones given now; a name in another case is the same person, and the last word counts."""
    return {k.lower(): v for k, v in [*sides.items(), *given.items()]}


def group_of(who, groups, sides):
    """The index of the speaker's group, or None when it cannot be told (two people and no side for this speaker)."""
    if len(groups) == 1:
        return 0
    where = with_sides({}, sides).get(str(who).lower())
    names = side_names(len(groups))
    if where in names:
        return names.index(where)
    if where and where.isdigit() and 1 <= int(where) <= len(groups):
        return int(where) - 1
    if where in ("left", "right") and len(groups) > 1:  # a side given for a two-shot, three groups on screen
        return 0 if where == "left" else len(groups) - 1
    return None


def zoom_ceiling(view, src_h):
    """(the close-up's push-in, the window's enlargement of the source): the push-in counts on top of the enlargement
    toward the CAM_CEIL ceiling (1080 rows: 1240 / 1080 = x1.15, leaving x1.13; 720 rows and below: x1.06)."""
    base = view[1][3] / float(src_h)
    return max(CAM_LOW, min(CAM_CEIL, math.floor(CAM_CEIL / base * 100 + 1e-6) / 100)), base


def seg_at(segs, t):
    """The rough cut's segment playing at second t of the video (a join belongs to the segment it starts)."""
    hit = [g for g in segs if g["out_start"] - 1e-6 <= t < g["out_start"] + g["out_dur"] - 1e-6]
    return hit[-1] if hit else segs[-1]


def to_src(g, t):
    span = g["src_end"] - g["src_start"]
    return g["src_start"] + (t - g["out_start"]) * (span / g["out_dur"] if g["out_dur"] else 1.0)


def cut_points(words, segs, who_of):
    """Where a shot may change -> [{t, kind, score, change, seg, gap, after}]: every join of two segments, and every
    pause of CAM_GAP or more between two words of one segment; a speaker change is marked, a pause after the end of
    a sentence scores higher than one after a comma, a longer pause higher than a short one."""
    out = []
    for p, g in zip(segs, segs[1:]):
        t = g["out_start"]
        before = [w for w in words if w["end"] <= t + 1e-6]
        after = [w for w in words if w["start"] >= t - 1e-6]
        a, b = (before[-1] if before else None), (after[0] if after else None)
        out.append({"t": t, "kind": "join", "score": 3.0, "seg": g, "gap": None, "after": a["text"] if a else "",
                    "change": bool(a and b and who_of(a) != who_of(b)),
                    "source": str(p.get("source")) != str(g.get("source"))})
    for a, b in zip(words, words[1:]):
        if a.get("seg") != b.get("seg"):
            continue
        gap = b["start"] - a["end"]
        if gap < CAM_GAP - 1e-6:
            continue
        txt = str(a["text"]).strip()
        punct = 1.5 if SENTENCE_END.search(txt) else 0.5 if re.search(r"[,;:—–，、；：-]['\")»”]*$", txt) else 0.0
        t = round((a["end"] + b["start"]) / 2, 3)
        out.append({"t": t, "kind": "pause", "score": min(gap, 0.8) * 2 + punct, "seg": seg_at(segs, t), "gap": gap,
                    "after": txt, "change": who_of(a) != who_of(b), "source": False})
    return sorted(out, key=lambda c: c["t"])


def turn_len(words, who_of, t):
    """How long the speaker who starts after t speaks before the next change (s), from their first word: the pause
    before it is not their speech (review of PR #28: a 0.3 s "wow" after a 2.8 s pause counted 1.7 s and got a shot)."""
    nxt = [w for w in words if w["start"] >= t - 1e-6]
    if not nxt:
        return 0.0
    who, end = who_of(nxt[0]), nxt[0]["end"]
    for w in nxt:
        if who_of(w) != who:
            break
        end = w["end"]
    return end - nxt[0]["start"]


def brief_turns(words, who_of):
    """The indices of the words in turns shorter than CAM_MIN (from a turn's first word to its last): the interviewer's "wow"
    between two stretches of the guest. They never choose whom a shot frames (review of PR #28: a pause cut just before
    such a "wow" gave the interviewer a shot of its own)."""
    out, k = set(), 0
    while k < len(words):
        j = k
        while j + 1 < len(words) and who_of(words[j + 1]) == who_of(words[k]):
            j += 1
        if words[j]["end"] - words[k]["start"] < CAM_MIN:
            out.update(range(k, j + 1))
        k = j + 1
    return out


def plan_cuts(cands, words, who_of, end):
    """The shot changes: a change of piece always; a speaker change when the new speaker talks CAM_MIN or more (a
    short "wow" from the interviewer is heard over the current shot) and no change of piece or start of the video is nearer
    than CAM_MIN (two changes in half a second are a jerk; review 2026-12-23); otherwise the best pause CAM_MIN-CAM_MAX into the shot
    (the score, then the closest to CAM_AIM), never leaving a last shot under CAM_MIN. No pause in reach: the first one
    after it, and the long hold is reported."""
    pieces = [0.0] + [c["t"] for c in cands if c["source"]]
    forced = [c for c in cands if c["source"] or (c["change"] and turn_len(words, who_of, c["t"]) >= CAM_MIN
                                                  and all(abs(c["t"] - t) >= CAM_MIN - 1e-6 for t in pieces))]
    cuts, t0 = [], 0.0
    while True:
        f = next((c for c in forced if c["t"] > t0 + 1e-6), None)
        hi = t0 + CAM_MAX
        if f and f["t"] <= hi + 1e-6:
            cuts.append(f)
            t0 = f["t"]
            continue
        pool = [c for c in cands if t0 + CAM_MIN <= c["t"] <= hi and end - c["t"] >= CAM_MIN
                and (not f or c["t"] <= f["t"] - CAM_MIN + 1e-6)]  # no flash of a shot before a change that has to come
        if not pool:
            pool = [c for c in cands if c["t"] > hi and end - c["t"] >= CAM_MIN and (not f or c["t"] < f["t"] - CAM_MIN)][:1]
        if pool:
            best = max(pool, key=lambda c: (c["score"] - 0.5 * abs(c["t"] - t0 - CAM_AIM), -c["t"]))
            cuts.append(best)
            t0 = best["t"]
            continue
        if f:
            cuts.append(f)
            t0 = f["t"]
            continue
        return cuts


def shot_face(samples, t0, t1, groups, k):
    """The speaker's face over [t0, t1): the median of the boxes nearest to its group in the shot's own samples, else
    the group's median over the piece -> (center x, center y, w, h)."""
    g = groups[k]
    mine = []
    for s in samples:
        if t0 - 1e-6 <= s["t"] < t1:
            for f in s["faces"]:
                cx = f[0] + f[2] / 2
                if min(range(len(groups)), key=lambda j: abs(groups[j]["x"] - cx)) == k:
                    mine.append(f)
    if not mine:
        return g["x"], g["y"], g["w"], g["h"]
    return (median([f[0] + f[2] / 2 for f in mine]), median([f[1] + f[3] / 2 for f in mine]),
            median([f[2] for f in mine]), median([f[3] for f in mine]))


def frame_shot(size, face, others, view, zc, zm):
    """One shot's (z, cx, cy): the close-up centers the speaker's face (its center a little below the frame's), the
    wide shot holds both faces when the window shows both at its plain framing and they fit with CAM_PAIR around them
    (leaning CAM_LEAN toward the speaker), else leans from the speaker toward the middle of the picture; the medium sits
    between them. The camera is
    clamped to the video inside the window, as the kit draws it (reels_common.cam_fit)."""
    from reels_common import cam_fit
    (wx, wy, ww, wh), (vx, vy, vw, vh) = view
    fx, fy, fw, fh = face
    ty = fy + CAM_CHIN * fh
    # only a face the window already shows at its plain framing joins the two-shot: the camera does not pan to an interviewer
    # sitting past the window's edge (the hand-made series kept such an interviewer out of frame)
    others = [o for o in others if wx <= o["x"] - o["w"] / 2 and o["x"] + o["w"] / 2 <= wx + ww]
    boxes = [(fx - fw / 2, fx + fw / 2)] + [(o["x"] - o["w"] / 2, o["x"] + o["w"] / 2) for o in others]
    x0, x1 = min(b[0] for b in boxes) - CAM_PAIR, max(b[1] for b in boxes) + CAM_PAIR
    if others and x1 - x0 <= ww:
        mid = (x0 + x1) / 2
        wide = mid + (fx - mid) * CAM_LEAN
    else:
        wide = fx + (vx + vw / 2 - fx) * CAM_LEAN
    z, tx = {"close": (zc, fx), "medium": (zm, fx + (wide - fx) * CAM_TOWARD), "wide": (1.0, wide)}[size]
    z, cx, cy = cam_fit(z, tx, ty, view)
    return round(z, 2), int(round(cx)), int(round(cy))


def camera_plan(ce, data, cap, sides, default_who, zmax=None):
    """The proposal -> (shots for camera.json, rows for the person, notes, unresolved {speaker: (source, groups)})."""
    import faces as fc
    if not follows_sound(cap):  # pic_track.py: the plan groups faces by the speaking source and its seconds
        sys.exit(f"{ce}/captions.json: its picture is not the speaking source (a picture of its own over the sound): "
                 f"a long-form camera plan is not supported for such a piece")
    segs = sorted(cap.get("segments") or [], key=lambda g: g["out_start"])
    if not segs:
        sys.exit(f"{ce}/captions.json has no segments: cut.py {ce.name} first")
    end = float(cap.get("duration") or segs[-1]["out_start"] + segs[-1]["out_dur"])
    words = [w for w in cap.get("words") or [] if str(w.get("text", "")).strip()]
    who_of = lambda w: w.get("speaker") or default_who  # noqa: E731
    view = fc.view(data)
    src_h = (data.get("source") or {}).get("h")
    zc, base = zoom_ceiling(view, src_h)
    over = bool(zmax and zmax > zc + 1e-6)
    zc = float(zmax) if zmax else zc
    zm = round(1 + (zc - 1) * CAM_MEDIUM, 2)
    keys = sorted({str(g.get("source")) for g in segs})
    many = len(keys) > 1
    groups = {}
    for k in keys:
        spans = [(g["out_start"], g["out_start"] + g["out_dur"]) for g in segs if str(g.get("source")) == k]
        groups[k] = face_groups(data["samples"], spans, float(data.get("step") or 0.25))
    cuts = plan_cuts(cut_points(words, segs, who_of), words, who_of, end)
    brief = brief_turns(words, who_of)
    starts = [(0.0, {"kind": "start", "seg": segs[0], "gap": None, "after": "", "change": False, "source": False})]
    starts += [(c["t"], c) for c in cuts]
    shots, rows, notes, unknown = [], [], [], {}
    for n, (t0, c) in enumerate(starts):
        t1 = starts[n + 1][0] if n + 1 < len(starts) else end
        g = c["seg"] if c["kind"] in ("start", "join") else seg_at(segs, t0)
        piece_id = str(g.get("source"))
        talk = {}
        for j, w in enumerate(words):
            d = min(w["end"], t1) - max(w["start"], t0)
            if d > 0 and j not in brief:  # a short interjection is heard over the shot, it does not take it
                talk[who_of(w)] = talk.get(who_of(w), 0.0) + d
        who = max(talk, key=talk.get) if talk else (rows[-1]["who"] if rows else default_who)
        size = CYCLE[n % len(CYCLE)]
        gr = groups.get(piece_id) or []
        k = group_of(who, gr, sides) if gr else None
        if gr and k is None:
            unknown.setdefault(who, (piece_id, gr))
            k = 0
        if gr:
            face = shot_face(data["samples"], t0, t1, gr, k)
            others = [o for j, o in enumerate(gr) if j != k]
            z, cx, cy = frame_shot(size, face, others, view, zc, zm)
            (wx, _, ww, _) = view[0]
            sx = (face[0] - cx) * z + wx + ww / 2
            if not (wx + face[2] * z / 2 <= sx <= wx + ww - face[2] * z / 2):
                notes.append(f"shot {n + 1}: the speaker's face is cut by the window's side (x {sx:.0f} on screen)")
        else:
            z, cx, cy = 1.0, int(view[0][0] + view[0][2] / 2), int(view[0][1] + view[0][3] / 2)
            notes.append(f"shot {n + 1}: no face measured in piece {piece_id}: the frame as is")
        src = g["src_start"] if c["kind"] in ("start", "join") else to_src(g, t0)
        shot = {"src": round(src, 3)}
        if many:
            shot["source"] = piece_id
        same = [x for x in segs if str(x.get("source")) == piece_id and x["src_start"] - 0.001 <= src <= x["src_end"] + 0.001]
        if len(same) > 1:
            shot["seg"] = g["i"]
        drift = 0.03 if n == 0 else 0.04 if n == len(starts) - 1 else 0.02 if size == "wide" else 0.0
        drift = max(0.0, min(drift, round(zc / z - 1, 2)))
        shot.update({"z": z, "cx": cx, "cy": cy})
        if drift:
            shot["drift"] = drift
        shot.update({"size": size, "who": who})
        shots.append(shot)
        why = {"start": "the start" + (", a slow push-in" if drift else ""),
               "join": "a join of the pieces" if c.get("source") else "a join (a cut in the rough cut)",
               "pause": f"a pause of {c['gap']:.2f} s after “{c['after'][-24:]}”" if c.get("gap") else ""}[c["kind"]]
        if c.get("change"):
            why += f"; {who} speaks"
        rows.append({"n": n + 1, "t": t0, "key": piece_id, "src": shot["src"], "size": size, "z": z, "cx": cx, "cy": cy,
                     "drift": drift, "who": who, "why": why, "hold": t1 - t0})
        if t1 - t0 > CAM_MAX + 0.4:
            notes.append(f"shot {n + 1} holds {t1 - t0:.1f} s: no pause of {CAM_GAP:g} s between words in reach (tight "
                         f"pacing): natural pacing for this stretch (speech_mask.py --density natural), or a shot by hand")
    if over:
        notes.append(f"--zmax {zc:g} is past the window's zoom margin (x{zoom_ceiling(view, src_h)[0]:.2f}): the "
                     f"close-ups will look soft")
    info = {"zc": zc, "zm": zm, "base": base, "groups": groups, "end": end, "src_h": src_h, "many": many}
    return shots, rows, notes, unknown, info


def shots_rev(shots):
    return fingerprint([{k: v for k, v in s.items()} for s in shots or []])


def cmd_camera(a):
    import faces as fc
    from reels_common import framed_at
    project = project_root()
    ce = edit_dir(a.edit)
    fr = framed_at(ce)
    if not fr:
        sys.exit(f"{ce.name}: the camera proposal is for the framed format (reel.json -> format: framed); a vertical "
                 f"source keeps its shots by hand (references/camera.md)")
    cap = load_json(ce / "captions.json")
    if not cap:
        sys.exit(f"{ce}/captions.json is not there: cut.py {ce.name} first")
    data = fc.load(ce)
    if not data or not data.get("samples"):
        sys.exit(f"{ce}/faces.json is not there: faces.py scan {ce.name} first (on final.mp4)")
    if not data.get("source"):
        sys.exit(f"{ce}/faces.json was measured as a vertical cover: faces.py scan {ce.name} again (a framed clip is "
                 f"measured in its source geometry)")
    if measured(ce, "faces.json") in ("stale", "older"):
        sys.exit(f"{ce}: {measured_note(ce, 'faces.json')}")
    se, m, card = clip_card(ce, project)
    given = parse_sides(a.side)
    sides = with_sides((m or {}).get("sides") or {}, given)
    default_who = str((card or {}).get("speaker") or "speaker")
    shots, rows, notes, unknown, info = camera_plan(ce, data, cap, sides, default_who, a.zmax)
    (wx, wy, ww, wh) = fc.view(data)[0]
    print(f"camera for {rel(ce, project)}: framed, window {[wx, wy, ww, wh]}; the source has {info['src_h']} rows, "
          f"the window enlarges it x{info['base']:.2f}, so push-ins up to x{info['zc']:.2f} (close) and "
          f"x{info['zm']:.2f} (medium)")
    for piece_id, gr in info["groups"].items():
        names = side_names(len(gr))
        print(f"  people in piece {piece_id}: " + (", ".join(f"{names[j]} (x {g['x']:.0f}, {g['n']} faces)"
                                                       for j, g in enumerate(gr)) or "no face measured"))
    if sides:
        print("  sides: " + ", ".join(f"{k} = {v}" for k, v in sides.items())
              + (" (--side)" if given else " (the series, longform.json)"))
    if unknown:
        print("\nwho sits where is not known for: " + ", ".join(unknown) + ". Look at a frame and say it once for the "
              "series, e.g. --side " + ",".join(f"{w}=left" for w in unknown))
        for who, (piece_id, gr) in unknown.items():
            t = next((r["t"] for r in rows if r["who"] == who), 0.0)
            print(f"  a frame of {who} speaking: ffmpeg -ss {t + 0.5:.2f} -i {rel(ce / 'final.mp4', project)} -frames:v 1 "
                  f"{rel(ce / 'verify' / 'side.jpg', project)}")
        print("nothing written")
        return 1
    print(f"\n  {'#':>2}  {'at s':>6}  {'source s':<12} {'size':<7} {'z':>4} {'cx':>5} {'cy':>5}  {'who':<10} why")
    for r in rows:
        src = (f"{r[PIECE_ID]} " if info["many"] else "") + f"{r['src']:.3f}"
        print(f"  {r['n']:>2}  {r['t']:6.2f}  {src:<12} {r['size']:<7} {r['z']:4.2f} {r['cx']:5d} {r['cy']:5d}  "
              f"{str(r['who'])[:10]:<10} {r['why']}" + (f" (drift {r['drift']:g})" if r["drift"] and r["n"] > 1 else ""))
    count = {s: sum(1 for r in rows if r["size"] == s) for s in ("wide", "medium", "close")}
    longest = max(rows, key=lambda r: r["hold"])
    print(f"\n{len(rows)} shots over {info['end']:.1f} s (one every {info['end'] / len(rows):.1f} s); "
          + ", ".join(f"{k} {v}" for k, v in count.items() if v) + f"; the longest holds {longest['hold']:.1f} s "
          f"(shot {longest['n']})")
    for x in notes:
        print("  note: " + x)
    f = ce / "camera.json"
    cur = load_json(f, None) if f.is_file() else None
    hand = cur is not None and ((cur.get("proposed") or {}).get("rev") != shots_rev(cur.get("shots")))
    if not a.write:
        print(f"\nnot written: {'camera.json is yours (written or edited by hand), it stays' if hand else 'run again with --write'}"
              + ("" if hand or cur is None else " (it replaces the earlier proposal, not edited since)"))
        return 0
    if hand:
        print(f"\n{rel(f, project)} was written or edited by hand: not replaced. To take this proposal, move it away "
              f"first (or copy the shots you want into it)")
        return 1
    save_json(f, {"shots": shots, "proposed": {"by": "longform.py camera", "rev": shots_rev(shots),
                                               "at": time.strftime("%Y-%m-%d %H:%M:%S")}})
    if given and se is not None:
        with editing_json(se / "longform.json", {}) as mm:
            mm["sides"] = with_sides(mm.get("sides") or {}, given)
    print(f"\n{rel(f, project)}: {len(shots)} shots" + (f"; the sides kept for the series in {rel(se / 'longform.json', project)}"
                                                       if given and se is not None else "")
          + f". Next: visual_plan.py stage {ce.name} (camera.json -> the kit's props), then check.py {ce.name} "
          f"(the board: board.py --shots gives a frame per shot); edit any shot by hand, a later run keeps your file")
    return 0


# --- status -------------------------------------------------------------------------------------------------------

def newer(a, b):
    try:
        return Path(a).stat().st_mtime >= Path(b).stat().st_mtime - 1
    except OSError:
        return False


def stage(ce, project):
    """The stages of a clip folder by its files: (label, state) with state ok / stale / FAILED / —. The stage and the render
    say themselves what they were made from (passport.py); a file without such marks is ok when it is newer than
    everything it was made from (the rough cut: cut.json AND each piece and transcript cut.json names, which a re-extract
    replaces). Once one is stale, so is everything after it (review of PR #27: a re-extracted clip still showed its old
    rough cut, stage and render as current)."""
    cut, final = ce / "cut.json", ce / "final.mp4"
    props, board, render, cover = ce / "reelkit-props.json", ce / "board" / "board.md", ce / "render.json", ce / "cover.jpg"
    made_from = [cut]
    for sv in ((load_json(cut, {}) or {}).get("sources") or {}).values():
        for key in ("file", "transcript"):
            if sv.get(key):
                q = Path(sv[key])
                made_from.append(q if q.is_absolute() else project / q)
    rj = load_json(render, {}) or {}
    out, broken = [], False
    for label, f, inputs in (("cut", final, made_from), ("stage", props, [final]), ("board", board, [props]),
                             ("render", render, [props]), ("cover", cover, [render])):
        if not f.is_file():
            out.append((label, "—"))
            continue
        own = {"stage": stage_state, "render": render_state}.get(label, lambda _: (None, None))(ce)[0]
        if label == "render" and not rj.get("ok"):
            state = "FAILED"
        elif broken or own == "stale" or own == "missing" and not rj.get("out") or own != "ok" and not all(q.is_file() and newer(f, q) for q in inputs):
            state = "stale"
        else:
            state = "partly" if own == "partial" else "ok"  # patched: some seconds show the last changes, look at the rest
        broken = broken or state not in ("ok", "partly")
        if own == "missing" and state == "ok":  # moved away or deleted after it was made: nothing after it is wrong for that
            state = "ok, but its file is gone"
        out.append((label, state))
    return out


def cmd_status(a):
    from reels_common import dir_size, remotion_leftovers, tmp_root
    project = project_root()
    e = series_dir(a.edit)
    m = manifest(e)
    cf = e / "clips.json"
    doc = load_json(cf, {}) or {}
    cards = doc.get("clips") or []
    s = None
    try:
        s = stream(e, m)
    except SystemExit:
        pass
    print(f"{m['source']['name']} ({tc(m['source']['duration'])}); transcript: "
          + ("none yet" if not s else f"{s['file'].name} ({'word by word' if s['kind'] == 'words' else 'subtitles'})")
          + f"; preset: {m.get('preset') or '—'}")
    why = other_recording(e, m, s) if s and source_there(m) else None
    if why:
        print(f"  ! {why}")
    used = []
    total_mb = 0.0
    for c in cards:
        ck = c.get("check") or {}
        chk = ("not checked" if not ck else "STALE (transcript changed)" if s and not known_rev(ck.get("rev"), s)
               else "STALE (card changed)" if ck.get("asked") not in (None, asked_key(c))
               else f"{len(ck.get('errors') or [])} errors" if ck.get("errors")
               else "IN AN EXCLUDED STRETCH (change its pieces)" if excluded_now(c, doc, m["source"]["duration"]) else "ok")
        rec = (m.get("clips") or {}).get(str(c["id"]))
        line = f"  {c['id']:<4} {str(c.get('title', ''))[:34]:<34} {c.get('status', 'proposed'):<9} check {chk}"
        if rec:
            ce = project / rec["folder"]
            parts = [p.get("resolved") for p in c.get("parts") or []]
            cur = ([inputs_of(m, parts, rec_pad(m, rec), s[k]) for k in ("rev", "rev_before")] if s and parts and all(parts) else [])
            lost = [x["file"] for x in rec.get("pieces") or [] if not (project / x["file"]).is_file()]
            ex = (f"GONE ({', '.join(lost) if ce.is_dir() else rec['folder']} is not there: extract again)" if lost
                  else "ok" if rec.get("inputs") in cur else "STALE (card or transcript changed: extract again)")
            line += f"; extracted {ex}; " + ", ".join(f"{k} {v}" for k, v in stage(ce, project))
            for p in rec.get("pieces") or []:
                used.append((p["offset"], p["end"]))
            if ce.is_dir():
                total_mb += dir_size(ce) / (1 << 20)
        print(line)
    if used:
        used.sort()
        merged = [list(used[0])]
        for a0, a1 in used[1:]:
            if a0 <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], a1)
            else:
                merged.append([a0, a1])
        sec = sum(b - a_ for a_, b in merged)
        print(f"recording used by extracted clips: {sec / 60:.1f} min of {m['source']['duration'] / 60:.1f} "
              f"({len(merged)} stretch(es)); clip folders {total_mb:.0f} MB")
    rem = project_settings(project).get("remotion_dir")
    if rem and not str(rem).startswith("${"):
        pub = (Path(rem) if Path(rem).is_absolute() else project / rem) / "public"
        if pub.is_dir():
            mine = [pub / Path(r["folder"]).name for r in (m.get("clips") or {}).values() if (pub / Path(r["folder"]).name).is_dir()]
            mb = sum(dir_size(p) for p in mine) / (1 << 20)
            print(f"Remotion public/: {len(mine)} clip folder(s) of this series, {mb:.0f} MB (renders through kit.py "
                  f"copy only their own clip's files)")
    left = remotion_leftovers(measure=False)
    own = dir_size(tmp_root()) / (1 << 20) if tmp_root().is_dir() else 0
    print(f"temp: {len(left)} Remotion leftover folder(s) older than a day" + (" (kit.py clean-temp)" if left else "")
          + (f"; this plugin's run folders {own:.0f} MB" if own >= 1 else ""))


def rec_pad(m, rec):
    """The pad an extracted clip was cut with (its record keeps it)."""
    return float(rec.get("pad", m.get("pad", PAD)))


def main():
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("edit"); p.add_argument("source"); p.add_argument("--preset")
    p = sub.add_parser("import"); p.add_argument("edit"); p.add_argument("file"); p.add_argument("--force", action="store_true")
    p = sub.add_parser("outline"); p.add_argument("edit"); p.add_argument("--part", type=int)
    p.add_argument("--chunk", type=float, default=CHUNK, help="seconds per part (default 600)")
    p = sub.add_parser("check"); p.add_argument("edit"); p.add_argument("--clip", nargs="+", action="extend")
    p = sub.add_parser("sheet"); p.add_argument("edit")
    p = sub.add_parser("mark"); p.add_argument("edit"); p.add_argument("ids", nargs="+")
    p.add_argument("--as", dest="status", required=True, choices=STATUSES)
    p = sub.add_parser("extract"); p.add_argument("edit"); p.add_argument("id")
    p.add_argument("--pad", type=float, help=f"seconds kept around each piece (default: as this clip was cut before, else {PAD:g})")
    p.add_argument("--model", help="Whisper model for pieces when the recording has no word-level transcript (default medium)")
    p.add_argument("--language", help="the speech language for Whisper on the pieces")
    p.add_argument("--force", action="store_true", help="extract a card that is not approved or not checked")
    p = sub.add_parser("status"); p.add_argument("edit")
    p = sub.add_parser("camera", help="a camera.json proposal for a framed clip: edit/<series>-<id>")
    p.add_argument("edit")
    p.add_argument("--side", help="who sits where, once per series: guest=left,interviewer=right (kept in longform.json)")
    p.add_argument("--zmax", type=float, help="the close-up's push-in (default: the window's zoom margin)")
    p.add_argument("--write", action="store_true", help="write edit/<id>/camera.json (never over one edited by hand)")
    a = ap.parse_args()
    fn = {"init": cmd_init, "import": cmd_import, "outline": cmd_outline, "check": cmd_check, "sheet": cmd_sheet,
          "mark": cmd_mark, "extract": cmd_extract, "status": cmd_status, "camera": cmd_camera}[a.cmd]
    sys.exit(fn(a) or 0)


if __name__ == "__main__":
    main()
