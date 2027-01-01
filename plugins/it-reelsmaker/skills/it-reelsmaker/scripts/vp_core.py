"""The visual plan's core: its constants and speech patterns, the plan file and the settings snapshot, building
the spans, time and text helpers, and the ending (hook, end card, sting, corner logo) a stage keeps. Part of visual_plan.py, with no command line
of its own: the other scripts take these names from visual_plan."""
import contextlib, datetime, hashlib, math, os, re, sys, unicodedata
from pathlib import Path

from reels_common import (NUMBER_RE, SENTENCE_END, budget, editing_json, effective, load_config, load_json, locked, probe,
                          said_text, save_json, take_words, warn, warn_once)
from passport import reel_mode
from pic_track import pic_shots, shots_of_words


SCENE_MODES = ["overlay", "split", "panel", "window", "full"]  # a scene's default mode: the first of its own list
KINDS = {"broll": {"modes": ["replace", "window"], "prefix": "b"}, "meme": {"modes": ["popup", "cutaway"], "prefix": "m"},
         "scene": {"modes": SCENE_MODES, "prefix": "c"},
         "callout": {"modes": ["overlay"], "prefix": "l"}}  # a label pointing at an object (references/callouts.md)
# B-roll "window" (the Inserts component of the Remotion template): the box inserts[].box in 1080x1920 screen
# coordinates; without a box the template uses WINDOW_DEFAULT.
# Safe zone: right of x 960 are the UI buttons, above y 220 and below 1500 are the UI and the subtitles (the defaults:
# a project's own UI zone moves them, reels_common.ui_zone; a window may touch the left edge)
WINDOW_DEFAULT = [60, 250, 900, 675]
WINDOW_SLOTS = [WINDOW_DEFAULT, [60, 820, 900, 675]] + [[x, y, w, h] for w, h in ((600, 450), (480, 360))  # 4:3, larger -> smaller
                                                       for y in (250, 1500 - h) for x in (60, 960 - w - 60)]
# overlay scenes also try low bands in the headroom: every slot above is 360+ px tall and lands on a face that sits
# high (1789: all slots hit the face, WINDOW_DEFAULT was saved on it with only a warning)
HEADROOM_BAND = [60, 250, 900, 310]
HEADROOM_MIN = 160  # px: a computed headroom band lower than this holds no scene text
TRANSITIONS = ["cut", "whip", "fade", "flash", "slide"]
SOURCES = ["project", "local", "online", "generated"]  # online: only with the online add-on (reels_common.online())
STATUSES = ["planned", "ready", "pending", "skipped"]
GEN_FIELDS = ["subject", "action", "camera", "composition", "lighting", "mood", "start", "end"]  # the code-scene brief


def _ru(spec):
    """Russian words for the speech patterns below, written as Unicode code points so that this file stays plain
    English text. Words are separated by "|", letters by spaces, "_" is a space; any other item that is not a
    three-digit hex code point (regex syntax such as + or -) is copied as is."""
    return "|".join("".join(" " if t == "_" else chr(int(t, 16)) if re.fullmatch(r"4[0-9a-f]{2}", t) else t
                            for t in w.split()) for w in spec.split("|"))


_YO, _YE = chr(0x451), chr(0x435)  # Russian yo -> ye: both spellings match
_RU_AZ = _ru("430 - 44f")  # the Russian lowercase letters, for character classes

# Speech patterns for the span hints: English words, plus Russian ones written as code points (see _ru); the comment
# above each pattern glosses its Russian words. Add words of your speaker's language the same way.
# numbers: a number of its own (reels_common.NUMBER_RE: "12", "60%", "$100", not the digits of a name such as "ACME24"),
# one ... ten, hundred, two hundred, thousand*, million*, percent*, half*
NUM_RE = re.compile(NUMBER_RE.pattern + r"|\b(two|three|four|five|six|seven|eight|nine|ten|hundred\w*|thousand\w*|million\w*|percent\w*|"
                    r"half|halves|"
                    + _ru(r"43e 434 438 43d|43e 434 43d 430|434 432 430|434 432 435|442 440 438|447 435 442 44b 440 435|"
                          r"43f 44f 442 44c|448 435 441 442 44c|441 435 43c 44c|432 43e 441 435 43c 44c|"
                          r"434 435 432 44f 442 44c|434 435 441 44f 442 44c|441 442 43e|434 432 435 441 442 438|"
                          r"442 44b 441 44f 447 \w*|43c 438 43b 43b 438 43e 43d \w*|43f 440 43e 446 435 43d 442 \w*|"
                          r"43f 43e 43b 43e 432 438 43d \w*") + r")\b", re.I)
# pointing at an object: here, look, have a look, here (place), I'll show, I'm showing
POINT_RE = re.compile(r"\b(here|look|watch|show you|showing|"
                      + _ru(r"432 43e 442|441 43c 43e 442 440 438 442 435|43f 43e 441 43c 43e 442 440 438 442 435|"
                            r"437 434 435 441 44c|43f 43e 43a 430 436 443|43f 43e 43a 430 437 44b 432 430 44e")
                      + r")\b", re.I)
# emotion or irony: imagine, honestly, funny, horror*, nightmare, seriously (two spellings), suddenly, of course, well
EMO_RE = re.compile(r"!|\b(imagine|honestly|funny|horribl\w*|terribl\w*|awful|nightmare|seriously|suddenly|of course|"
                    r"wow|"
                    + _ru(r"43f 440 435 434 441 442 430 432 44c 442 435|447 435 441 442 43d 43e|441 43c 435 448 43d 43e|"
                          r"443 436 430 441 \w*|43a 43e 448 43c 430 440|441 435 440 44c 451 437 43d 43e|"
                          r"441 435 440 44c 435 437 43d 43e|432 43d 435 437 430 43f 43d 43e|43a 43e 43d 435 447 43d 43e|"
                          r"43d 443") + r")\b", re.I)
# More speech patterns: English, plus Russian as code points (see the note above NUM_RE).
# filler words at the start: well, so (two words), here, in short, listen, look, hi, hello, so, by the way, anyway,
# uh+, uhm+, m+
FILLER_RE = re.compile(r"^(so|well|okay|ok|like|you know|um+|uh+|er+|hm+|m+|anyway|basically|listen|look|hi|hey|hello|"
                       r"by the way|"
                       + _ru(r"43d 443|438 442 430 43a|442 430 43a|432 43e 442|43a 43e 440 43e 447 435|"
                             r"441 43b 443 448 430 439 442 435|441 43c 43e 442 440 438 442 435|43f 440 438 432 435 442|"
                             r"437 434 440 430 432 441 442 432 443 439 442 435|437 43d 430 447 438 442|43a 441 442 430 442 438|"
                             r"432 _ 43e 431 449 435 43c|44d +|44d 43c +|43c +") + r")\b", re.I)
# list markers: firstly (two spellings), secondly, thirdly, first, second, third
LIST_RE = re.compile(r"\b(first of all|firstly|secondly|thirdly|number one|step one|first(?=\s*,)|second(?=\s*,)|"
                     r"third(?=\s*,)|"
                     + _ru(r"432 43e - 43f 435 440 432 44b 445|432 43e _ 43f 435 440 432 44b 445|"
                           r"432 43e - 432 442 43e 440 44b 445|432 - 442 440 435 442 44c 438 445|43f 435 440 432 43e 435|"
                           r"432 442 43e 440 43e 435|442 440 435 442 44c 435") + r")\b", re.I)
# someone else's words: said*, says, they say, writes, they write, wrote*; or quotation marks
QUOTE_RE = re.compile(r"\b(said|says|tells|told|writes|wrote|"
                      + _ru(r"441 43a 430 437 430 43b \w*|433 43e 432 43e 440 438 442|433 43e 432 43e 440 44f 442|"
                            r"43f 438 448 435 442|43f 438 448 443 442|43d 430 43f 438 441 430 43b \w*")
                      + r")\b|[\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}\""
                        r"\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}]", re.I)
# the main thought: the main thing, the point, remember; that's why
SLOGAN_RE = re.compile(r"\b(the main thing|the point is|remember this|keep in mind|the bottom line|"
                       + _ru(r"433 43b 430 432 43d 43e 435|441 443 442 44c|437 430 43f 43e 43c 43d 438 442 435")
                       + r")\b|that['\N{RIGHT SINGLE QUOTATION MARK}]s why|this is why|" + _ru(r"432 43e 442 _ 43f 43e 447 435 43c 443"), re.I)
# a product interface: website*, app*, service*, bot*; in the profile
UI_RE = re.compile(r"\b(website\w*|sites?|apps?|application\w*|service\w*|bots?|"
                   + _ru(r"441 430 439 442 \w*|43f 440 438 43b 43e 436 435 43d 438 \w*|441 435 440 432 438 441 \w*|"
                         r"431 43e 442 \w*")
                   + r")\b|in (?:the|my|our) profile|link in (?:the )?bio|" + _ru(r"432 _ 43f 440 43e 444 438 43b 435"), re.I)
# a call to action: write (two forms), subscribe, save, leave, go to, press, put (a like)
CTA_RE = re.compile(r"\b(write|message|dm|comment|subscribe|follow|save|leave|click|tap|press|hit|head to|go to|"
                    + _ru(r"43d 430 43f 438 448 438 442 435|43f 438 448 438 442 435|43f 43e 434 43f 438 448 438 442 435 441 44c|"
                          r"441 43e 445 440 430 43d 438 442 435|43e 441 442 430 432 44c 442 435|"
                          r"43f 435 440 435 445 43e 434 438 442 435|436 43c 438 442 435|441 442 430 432 44c 442 435")
                    + r")\b", re.I)
# an abstract noun by its suffix
ABSTRACT_RE = re.compile(r"\b[a-z]{3,}(ness|ity|ities|tion|tions|sion|sions|ism|isms|ment|ments|ence|ance)\b|\b["
                         + _ru(r"430 - 44f 451") + r"]{3,}("
                         + _ru(r"43e 441 442 44c|43e 441 442 438|43d 438 435|43d 438 44f|446 438 44f|446 438 438|"
                               r"438 437 43c|441 442 432 43e|441 442 432 430") + r")\b", re.I)


def plan_path(e):
    return e / "visual_plan.json"


# gen.remotion.component: a file name, a name in TypeScript code and an argument of the render; a plan may come from another person
COMPONENT = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,99}")


def plain_texts(i, where):
    """The texts the kit draws, as text: a number ([{"text": 2019}], a year) becomes "2019" here, once for every command, and
    anything else that is no text stops with the field's name. The check took both, and the render broke on them (review 2026-12-23)."""
    def text(v, field):
        if v is None or isinstance(v, str):
            return v
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return str(v)
        sys.exit(f"{where}: {i.get('id') or 'the scene'}: {field} is a text, not {str(v)[:60]!r}")
    t = i.get("text") or {}
    lines = t.get("lines")
    if lines is not None:
        if not isinstance(lines, list) or None in lines:
            sys.exit(f"{where}: {i.get('id') or 'the scene'}: text.lines is a list of texts, not {str(lines)[:60]!r}")
        t["lines"] = [text(x, f"text.lines[{n}]") for n, x in enumerate(lines)]
    held = [(t, k, f"text.{k}") for k in ("accent", "label")] + [(i.get("interaction") or {}, "text", "interaction.text")]
    held += [(x, "text", f"items[{n}].text") for n, x in enumerate(i.get("items") or []) if isinstance(x, dict)]
    for d, k, field in held:
        if k in d:
            d[k] = text(d[k], field)


def load_plan(e):
    p = load_json(plan_path(e))
    if p is None:
        sys.exit(f"no plan: {plan_path(e)}; run visual_plan.py validate (a plain edit) or init (with inserts) first")
    for i in p.get("inserts") or []:  # an id names files (inserts/<id>.mp4): "../final" would write over the rough cut
        if not re.fullmatch(r"\w[\w.-]{0,63}", str(i.get("id") or "")) or ".." in str(i["id"]):
            sys.exit(f"{plan_path(e)}: insert id {i.get('id')!r}: letters, digits, - and _ only")
        for k, t in SHAPES.items() if i.get("kind") in ("scene", "callout") else ():
            if i.get(k) is not None and not isinstance(i[k], t):
                sys.exit(f"{plan_path(e)}: {i['id']}: {shape_error(k, i[k])}")
        if i.get("kind") in ("scene", "callout"):
            plain_texts(i, plan_path(e))
        gen = i.get("gen") if isinstance(i.get("gen"), dict) else {}
        comp = gen["remotion"].get("component") if isinstance(gen.get("remotion"), dict) else None
        if comp is not None and not (isinstance(comp, str) and COMPONENT.fullmatch(comp)):
            sys.exit(f"{plan_path(e)}: {i['id']}: gen.remotion.component {str(comp)[:60]!r}: Latin letters, digits and _ only")
    if p.get("id") != e.name and id_taken(e, p.get("id")):
        warn_once(f"edit/{e.name} carries the plan of {p.get('id')}, its folder was copied from it: it goes under its own name now ({e.name}), "
                  f"and the files of {p.get('id')} in the Remotion project are left alone")
        own_name(p, e.name)
    return p


def own_name(p, name):
    """The plan of a copied video under a name of its own."""
    p["id"] = name
    for g in (i["gen"] for i in p.get("inserts") or [] if isinstance(i.get("gen"), dict) and isinstance(i["gen"].get("remotion"), dict)):
        g["scene_of"] = g.pop("remotion").get("component")  # the scene's code is the first video's too: scaffold makes a copy of it


def id_taken(e, vid):
    """Another folder of edit/ is named vid and has a plan: this one is its copy, and a stage under that name put the copy's rough cut and
    inserts over the first video's, whose passport still said it is ready (review 2027-01-02). A folder that was only renamed keeps
    the name its composition reads; whose a name is then, the stage finds out (vp_stage.name_of)."""
    d = e.parent / str(vid)
    return plan_path(d).is_file() and not os.path.samefile(d, e)


# the fields of an insert that are an object or a list: every command reads them as such
SHAPES = {"items": list, "value": dict, "interaction": dict, "media": dict, "text": dict}


def shape_error(k, v):
    return f"{k} is {'a list of objects' if SHAPES[k] is list else 'an object {...}'}, not {str(v)[:60]!r}"


# what a rebuilt plan (init, init --force) keeps from the old one besides keep_clear: the last stage's hook, corner
# logo and end (review 2026-10-18: init after a stage lost them, the next stage dropped the card), the subtitle band
# the render has, the subtitles hidden by a per-video composition, the brand mascot (its pose track follows the words)
KEEP_ON_INIT = ("finish", "hook", "corner", "end_card", "subtitles_band", "hide_subtitles", "mascot", "camera_words")
# plan formats whose picture is designed scenes only (no footage): "scenes only" (a promo, no speech) and "scenes +
# voice" (a narration cut by cut.py into voice.wav: reel.json -> voice off_camera, subtitles from its words)
NO_FOOTAGE = ("scenes-only", "scenes-voice")
VOICE_MAX_S = 70  # s: a "scenes + voice" video longer than this may not render on an 8 GB laptop (SKILL.md section 15)


def no_footage(plan):
    """The plan's picture is designed scenes only: no rough cut on screen, no faces, camera or framed window."""
    return (plan or {}).get("format") in NO_FOOTAGE


def format_label(plan):
    return {"scenes-voice": "'scenes + voice'", "silent": "'no speech'"}.get((plan or {}).get("format"), "'scenes only'")


def ensure_plan(e):
    """No plan yet and inserts and designed scenes off: a plan without inserts is created on the spot (as keep-clear
    does), so a plain edit needs no `init` before validate, md or stage. Inserts or scenes on and no plan: still an
    error, since `init` is where they are planned."""
    s, prov, doc, bdir, brand = current_settings(e)
    eff, why = effective(s)
    inserts_on = eff.get("broll") or eff.get("memes") or s.get("use_scenes")
    old = load_json(plan_path(e)) if plan_path(e).is_file() else None
    if old is not None:
        # made by keep-clear or a plain edit, before inserts were turned on; with inserts already added it is a plan as any other:
        # init refused to rebuild it, and --force lost them (review 2026-12-22)
        if old.get("auto") and inserts_on and not old.get("inserts"):
            sys.exit(f"{plan_path(e)} was made without inserts and they are on now: run visual_plan.py init (it keeps "
                     f"keep_clear and the last stage's choices)")
        return
    if inserts_on:
        sys.exit(f"no plan: {plan_path(e)}; inserts or designed scenes are on, so run visual_plan.py init first")
    if not load_json(e / "captions.json"):  # review 2026-10-18: a plan without it staged "captions": null to the kit
        sys.exit(f"no {e / 'captions.json'}: the plan follows the rough cut, build it first (cut.py)")
    # a cut whose picture or text comes from its plan is not a plain edit: the automatic plan dropped a no-speech reel's
    # whole text (review 2026-12-19)
    kind = {"text": ("a no-speech reel", "--no-speech"), "narration": ("a narration with no picture", "--scenes-voice")}.get(reel_mode(e).cut)
    if kind:
        sys.exit(f"no plan: {e.name} is {kind[0]}, its scenes are the plan: run visual_plan.py init edit/{e.name} {kind[1]}")
    with locked(plan_path(e)):
        if load_json(plan_path(e)) is None:
            save_json(plan_path(e), auto_plan(e, load_json(e / "captions.json"), s, prov, doc))
            print(f"there was no plan: created {plan_path(e)} without inserts (inserts and scenes are off)")


def auto_plan(e, cap, s, prov, doc):
    """A plan without inserts made on the way (a plain edit, keep-clear before init), marked so that validate asks for
    init once inserts are turned on."""
    plan = build_plan(e, cap, s, prov, doc)
    plan["auto"] = True
    return plan


@contextlib.contextmanager
def editing_plan(e):
    """with editing_plan(e) as plan: ... the plan under a lock (parallel runs), written atomically.
    For footage.py / memes.py / codescene.py: keep only a quick edit inside, no downloads or renders."""
    with locked(plan_path(e)):
        plan = load_plan(e)
        yield plan
        save_json(plan_path(e), plan)


def snapshot(plan, s, prov, eff, why, doc):
    """A snapshot of the current settings in the plan (for md and for people). The source of truth is reel.json via
    load_config, not the snapshot. True: the snapshot changed."""
    new = {"brand": s["brand"], "settings": s, "provenance": prov, "effective": eff, "fallback": why,
           "budget": budget(plan.get("duration") or 0, s, doc)}
    changed = any(plan.get(k) != v for k, v in new.items())
    plan.update(new)
    return changed


def current_settings(e, plan=None):
    """The video's current settings: reel.json (+ brand, defaults). Older plans kept `init --set` only in the snapshot;
    such settings are moved to reel.json once, so that there is a single source of truth."""
    s, prov, doc, bdir, brand = load_config(e)
    old = (plan or {}).get("settings") or {}
    move = {k: v for k, v in old.items() if ((plan or {}).get("provenance") or {}).get(k) == "override"
            and prov.get(k) not in ("reel.json", "override") and s.get(k) != v}
    if move:
        with editing_json(e / "reel.json", {}) as reel:
            for k, v in move.items():
                reel.setdefault(k, v)
        warn("settings from `init --set` moved to reel.json: " + ", ".join(f"{k}={v}" for k, v in move.items()))
        s, prov, doc, bdir, brand = load_config(e)
    return s, prov, doc, bdir, brand


def refresh_plan(e):
    """After reelcfg.py save / brand.py use: refresh the settings snapshot in the plan, if there is a plan.
    True: refreshed."""
    with locked(plan_path(e)):
        plan = load_json(plan_path(e))
        if plan is None:
            return False
        s, prov, doc, bdir, brand = current_settings(e, plan)
        eff, why = effective(s)
        if not snapshot(plan, s, prov, eff, why, doc):
            return False
        save_json(plan_path(e), plan)
        return True


def plan_duration(e, plan):
    if plan.get("duration"):
        return float(plan["duration"])
    cap = load_json(e / "captions.json") or {}
    if cap.get("duration"):
        return float(cap["duration"])
    if (e / "final.mp4").exists():
        return probe(e / "final.mp4").get("dur")
    return None


def fmt_t(t):
    m, s = divmod(max(0.0, t), 60)
    return f"{int(m)}:{s:05.2f}"


def phrases(cap, lim):
    words = [w for w in cap.get("words", []) if str(w.get("text", "")).strip()]
    out, cur = [], []
    for k, w in enumerate(words):
        if cur:
            prev = cur[-1]
            gap = w["start"] - prev["end"]
            sentence = SENTENCE_END.search(prev["text"].strip())
            cut = w.get("seg") != prev.get("seg")
            too_long = w["end"] - cur[0]["start"] > lim["phrase_max_s"]
            if gap > lim["pause_split_s"] or sentence or (cut and gap > 0.12) or too_long:
                out.append(cur)
                cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    merged = []
    for ph in out:
        if merged and (ph[-1]["end"] - ph[0]["start"] < lim["phrase_min_s"] or
                       merged[-1][-1]["end"] - merged[-1][0]["start"] < lim["phrase_min_s"]) \
                and ph[-1]["end"] - merged[-1][0]["start"] <= lim["phrase_max_s"] + 1.0:
            merged[-1] = merged[-1] + ph
        else:
            merged.append(ph)
    return merged


def cut_id(cap):
    """Which rough cut: the length, the segment timeline and the word times (a re-cut of the same length counts)."""
    segs = [(g.get("source"), g.get("src_start"), g.get("src_end"), g.get("out_start"), g.get("out_dur"))
            for g in cap.get("segments", [])]
    words = [(w.get("text"), w.get("start"), w.get("end")) for w in cap.get("words", [])]
    return hashlib.sha1(repr((cap.get("duration"), segs, words)).encode()).hexdigest()[:12]


def build_plan(e, cap, s, prov, doc):
    """A plan from captions.json: spans by phrases, no inserts. cap=None: a minimal plan (keep_clear only), when cards
    are registered before the rough cut with subtitles, or without inserts."""
    eff, why = effective(s)
    lim = doc.get("limits", {})
    cap = cap or {}
    dur = float(cap["duration"]) if cap.get("duration") else plan_duration(e, {})
    # "hide the join" and "a long shot" are about the PICTURE (pic_track.py): where it jumps and how long it holds
    shots = pic_shots(cap)
    cut_starts = {round(g["out_start"], 2) for g in shots if (g.get("out_start") or 0) > 0.05}
    long_cuts = {g["i"]: g["out_dur"] for g in shots if (g.get("out_dur") or 0) > 6.0}
    plan_segs = []
    phs = phrases(cap, lim)
    for n, ph in enumerate(phs):
        start = 0.0 if n == 0 else round(ph[0]["start"], 3)
        end = round(phs[n + 1][0]["start"], 3) if n + 1 < len(phs) else round(dur or ph[-1]["end"], 3)
        text = said_text(ph)
        cuts = sorted({w.get("seg") for w in ph if w.get("seg") is not None})  # the sound segments of the phrase
        under = sorted(shots_of_words(ph, cap), key=lambda i: (i is None, i))  # the picture shots under it
        hints = []
        if any(start - 0.3 <= c <= start + 0.3 for c in cut_starts):
            hints.append("a segment join at the start: B-roll will hide the cut")
        for c in under:
            if c in long_cuts:
                hints.append(f"a {long_cuts[c]:.1f} s segment without a cut: room for a change of picture")
                break
        if NUM_RE.search(text):
            hints.append("a number -> a card works better than B-roll")
        if POINT_RE.search(text):
            hints.append("pointing at an object -> B-roll of the object, or a callout on it if the object is in the frame and the dot can stay on it: a still shot, or followed by track.py (experimental, references/callouts.md)")
        if EMO_RE.search(text):
            hints.append("emotion or irony: room for a meme, if memes are on")
        if n == 0:
            hints.append("hook: the first 1.5 s decide whether people keep watching")
        if dur and end >= dur - 3.0:
            hints.append("ending/CTA: no memes here")
        hints += scene_hints(n, len(phs), text, start, end, under, long_cuts)
        plan_segs.append({"id": f"s{n + 1:02d}", "start": start, "end": end, "text": text, "cut_segs": cuts,
                          "main": "main shot", "camera": "", "graphics": "", "hints": hints, "notes": ""})
    plan = {"schema": 1, "id": e.name, "created": datetime.datetime.now().isoformat(timespec="minutes"),
            "duration": dur, "segments": plan_segs, "inserts": [], "keep_clear": [],
            **({"captions_id": cut_id(cap)} if cap.get("words") is not None else {}),
            **({"picture_id": cap["picture_id"]} if cap.get("picture_id") else {})}  # pic_track.py: none for a copy
    snapshot(plan, s, prov, eff, why, doc)
    return plan


AND_RE = re.compile(r"\s(?:and|or|" + _ru("438|438 43b 438") + r")\s", re.I)  # and, or (Russian: i, ili)


def enumeration(text):
    """Three or more SHORT parts in a row (up to 3 words each), split at commas, semicolons, colons, dashes and a
    standalone "and"/"or": "patience, discipline and focus". Counting short parts anywhere caught clause commas (T2:
    "and now the other way round, recall a big deal, which you were sure, that you would close, but lost" - three
    short clauses, no list); in a list the short parts stand next to each other. A part needs a word of 4+ letters: a
    lone short word ("so" in "as at work, so in life", split at its "and") is a link, not an item (T4: that span got
    the list hint while the real list, set off by dashes - "this feeling - to feel people, understand their needs,
    find their pains - never left" - got none)."""
    parts = [x for x in re.split(r"[,;:—–]|\s-\s", AND_RE.sub(",", f" {text} ")) if x.strip()]
    run = best = 0
    for x in parts:
        words = [w for w in x.split() if re.search(r"\w", w)]
        run = run + 1 if words and len(words) <= 3 and any(len(re.sub(r"\W", "", w)) >= 4 for w in words) else 0
        best = max(best, run)
    return best >= 3


def scene_hints(n, total, text, start, end, cuts, long_cuts):
    """Hints for "a scene the video lacks" (references/scenes.md). A hint is not a decision: a scene has its own what
    and why."""
    out = []
    if n == 0 and (FILLER_RE.match(text.strip()) or (end - start > 2.0 and not NUM_RE.search(text) and "?" not in text)):
        out.append("scene:hook - a weak start (a filler word, or > 2 s without a number or a question) -> a hook scene")
    if NUM_RE.search(text):
        out.append("scene:stat - a number in the speech -> a stat scene (a source is required)")
    if LIST_RE.search(text) or enumeration(text):
        out.append("scene:list - an enumeration -> a list scene (items on their own words)")
    if QUOTE_RE.search(text):
        out.append("scene:quote - someone else's words -> a quote scene (verbatim, with a source)")
    if SLOGAN_RE.search(text):
        out.append("scene:slogan - the main thought -> a slogan scene (one per video)")
    if UI_RE.search(text):
        out.append("scene:ui - a website, service or bot is mentioned -> a ui scene (your own screenshots, fictional data; "
                   "experimental: offer it only when the product is shown)")
    if n == total - 1 and CTA_RE.search(text):
        out.append("scene:cta - a call to action with no action on screen -> a cta scene")
    if any(c in long_cuts for c in cuts) and ABSTRACT_RE.search(text):
        out.append("scene:word - a long segment with an abstraction -> a word scene (a weak hint; experimental)")
    return out


def plain_word(t):
    """A word as word:<word> names it: no case, no punctuation at its edges or inside."""
    return re.sub(r"[^\w-]", "", unicodedata.normalize("NFKC", str(t)).lower().replace(_YO, _YE))


SAID_NEAR = 0.5  # s: a new transcript or a retime puts the same word this close to its old second of the recording


def _said(words, k, sources):
    """What a word is in the cut, besides the word: its number there, its second of the recording, which showing of it (from the end: a
    teaser is added at the start), and how many times the cut says it."""
    w, text = words[k], plain_word(words[k]["text"])
    src = lambda x: (sources.get(x.get("seg")), x.get("src"))  # noqa: E731
    return {"word": text, "no": _number(words, k)[1], "source": sources.get(w.get("seg")), "src": w["src"],
            "later": sum(1 for x in words[k + 1:] if src(x) == src(w)), "of": sum(1 for x in words if plain_word(x["text"]) == text)}


def _spoken(cap):
    """(the words that word:<word>#n counts, {segment: its source})."""
    return ([w for w in (cap or {}).get("words", []) if str(w.get("text", "")).strip()],
            {g.get("i"): g.get("source") for g in (cap or {}).get("segments", [])})


def _number(words, k):
    """(the word, which one of its kind it is in the cut, from 1)."""
    word = plain_word(words[k]["text"])
    return word, sum(1 for w in words[:k + 1] if plain_word(w["text"]) == word)


def _anchor_word(at):
    """word:So#2 -> ("so", 2); None for any other anchor."""
    m = re.fullmatch(r"word:(.+?)(?:#(\d+))?", str(at or ""))
    return (plain_word(m.group(1)), int(m.group(2) or 1)) if m else None


def _word_at(at, plan, cap, words):
    """The index of the word an anchor stands on: of word:<word>#n, or the first word of a span (s04); None: no such word."""
    t0, want = resolve_at(at, plan, cap), _anchor_word(at)
    return next((k for k, w in enumerate(words) if abs(float(w["start"]) - t0) < 0.011 and plain_word(w["text"])
                 and (want is None or _number(words, k) == want)), None)


def word_pin(at, plan, cap):
    """The fields that keep an anchor (--at s04, word:so#2) on its word after a re-cut: "at_word", the first word of a span
    (span numbers are positions: s04 is another phrase then, review 2026-12-19), and "at_src", the word's second of the
    recording: the second "so" of the video is another phrase once an earlier "so" is cut out (review 2026-12-23)."""
    at = str(at or "")
    span = bool(re.fullmatch(r"s\d+", at))
    if not span and not _anchor_word(at):
        return {}
    words, sources = _spoken(cap)
    k = _word_at(at, plan, cap, words)
    if k is None:
        return {}
    return {**({"at_word": "word:%s#%d" % _number(words, k)} if span else {}),
            **({"at_src": _said(words, k, sources)} if words[k].get("src") is not None else {})}


def follow_word(x, plan, cap):
    """Put x (an insert, an item of a scene, a pose: "at", "at_word", "at_src") on its word in the cut of now: its anchor is
    rewritten when the word has another number there. -> (its second, True when only a number is known and it may be another
    phrase: a person looks). A word that is not said any more: SystemExit, x unchanged."""
    pin, said = x.get("at_word") or str(x.get("at") or ""), x.get("at_src")
    words, sources = _spoken(cap)
    if said and _anchor_word(pin) and _anchor_word(pin) != (said["word"], said.get("no")):
        said = None  # "at" was put on another word, or another one of the same, by hand after the last check
    k, exact, unsure = _find_said(said, words, sources) if said else (None, False, False)
    of_now = sum(1 for w in words if plain_word(w["text"]) == said["word"]) if said else 0
    if k is not None and not exact and of_now != said["of"]:
        unsure = True  # near its old second, in a cut that says it more or less often: it may be its neighbor ("yes, yes")
    elif k is not None and not exact and _anchor_word(pin):
        # near its old second only, in a cut that says it as often as before: a recording whose seconds moved puts another
        # "so" there. The number keeps its phrase then; when the two disagree, a person looks
        n = _word_at(pin, plan, cap, words)
        k, unsure = (k, False) if n in (None, k) else (n, True)
    if k is None:
        k = _word_at(pin, plan, cap, words)
        if k is None:
            return resolve_at(pin, plan, cap), True
        of = sum(1 for w in words if plain_word(w["text"]) == _number(words, k)[0])
        if said and of != said["of"] and any(w.get("src") is not None for w in words):
            sys.exit(f"'{said['word']}' at {said['src']} s of the recording is cut out or corrected; the cut says it {of} time(s) "
                     f"now, it was {said['of']}")
        # said, and not found where it was said: the one that is there now can be another phrase, also when it is the only one
        unsure = of > 1 or not _anchor_word(pin) or bool(said) and any(w.get("src") is not None for w in words)
    if not _anchor_word(pin):  # a span's number, from a plan that did not remember its words
        x.update(word_pin(pin, plan, cap))
    else:
        if _anchor_word(pin) != _number(words, k):
            x["at_word" if x.get("at_word") else "at"] = "word:%s#%d" % _number(words, k)
        if words[k].get("src") is not None:
            x["at_src"] = _said(words, k, sources)
    return round(float(words[k]["start"]), 3), unsure


def _find_said(said, words, sources):
    """(the index of a remembered word (_said) in the cut of now or None, True: at the very second of the recording, True: the cut shows
    that second fewer times than it did, so the one it was on may be gone: an insert of a teaser that was cut out went to the
    same words in the middle of the video without a word, review 2027-01-02)."""
    same = lambda w: plain_word(w["text"]) == said["word"]  # noqa: E731
    there = lambda w: w.get("src") is not None and sources.get(w.get("seg")) == said.get("source")  # noqa: E731
    hits = [k for k, w in enumerate(words) if there(w) and same(w) and abs(w["src"] - said["src"]) < 0.02]
    exact = bool(hits)
    if not hits:  # another transcript, a retime: the same word next to its old second
        near = [(abs(w["src"] - said["src"]), w["src"]) for w in words if there(w) and same(w) and abs(w["src"] - said["src"]) <= SAID_NEAR]
        hits = [k for k, w in enumerate(words) if near and there(w) and same(w) and w["src"] == min(near)[1]]
    at = len(hits) - 1 - said.get("later", 0)
    return (hits[max(0, at)] if hits else None), exact, bool(hits) and at < 0


def resolve_at(at, plan, cap):
    if re.fullmatch(r"s\d+", at):
        seg = next((g for g in plan["segments"] if g["id"] == at), None)
        if not seg:
            sys.exit(f"no span {at}")
        return seg["start"]
    m = re.fullmatch(r"word:(.+?)(?:#(\d+))?", at)
    if m:
        target, nth = plain_word(m.group(1)), int(m.group(2) or 1)  # the same cleaning on both sides: word:don't = "don't,"
        hits = [w for w in cap.get("words", []) if plain_word(w["text"]) == target]
        if nth < 1:
            sys.exit(f"{at}: occurrences are counted from 1 (word:{target}#1 is the first)")
        if len(hits) < nth:
            sys.exit(f"the word '{target}' occurs {len(hits)} time(s), #{nth} is needed")
        return round(hits[nth - 1]["start"], 3)
    # a no-speech reel (validate keeps the copies in the plan): a text block, a beat or a marker of the code music
    m = re.fullmatch(r"(block|beat|marker):(.+)", at)
    if m:
        kind, ref = m.groups()
        if kind == "block":
            b = next((x for x in plan.get("script_timing") or [] if x["id"] == ref), None)
            if not b:
                sys.exit(f"no text block {ref!r} in the plan (script.json timed, visual_plan.py validate copies it)")
            return round(b["start"], 3)
        music = plan.get("music") or {}
        if kind == "beat":
            beats = music.get("beats") or []
            if not ref.isdigit() or not 1 <= int(ref) <= len(beats):  # the n-th heard beat, from 1 (as word:...#n)
                sys.exit(f"beat:{ref}: the music has {len(beats)} heard beat(s), numbered from 1 (beats.json)")
            return round(beats[int(ref) - 1], 3)
        marks = music.get("markers") or {}
        if ref not in marks:
            sys.exit(f"marker:{ref}: the music's markers are {', '.join(marks) or 'none'} (beats.json)")
        return round(marks[ref], 3)
    try:
        return float(at)
    except ValueError:  # a typo was a traceback (review 2026-11-17 #28)
        sys.exit(f"--at {at}: seconds, s<N> (a span), word:<word>[#n], block:<id>, beat:<n> or marker:<name>")


def norm_words(text):
    """Words for matching a quote against the transcript: lowercase, Russian yo -> ye, no punctuation, a letter of any
    alphabet kept in its word (u-umlaut, e-acute)."""
    return take_words(text)


def find_spoken(text, cap, near=None, window=None):
    """Where the words of text run in a row in captions.json -> ([(start of the first, end of the last), ...], how many
    words in a row matched at the best place). near: the nearest to this time first; window (t0, t1): only starts
    inside the window."""
    q = norm_words(text)
    words = [w for w in (cap or {}).get("words", []) if str(w.get("text", "")).strip()]
    toks = [(t, k) for k, w in enumerate(words) for t in norm_words(w["text"])]
    seq = [t for t, _ in toks]
    hits, best = [], 0
    for i in range(len(seq)):
        n = 0
        while n < len(q) and i + n < len(seq) and seq[i + n] == q[n]:
            n += 1
        best = max(best, n)
        if q and n == len(q):
            t0, t1 = words[toks[i][1]]["start"], words[toks[i + n - 1][1]]["end"]
            if window is None or window[0] - 1e-6 <= t0 <= window[1] + 1e-6:
                hits.append((t0, t1))
    if q and not hits and any(w.get("glue") for w in words):
        # a translation in a script without spaces: its words are marked with | and shown glued, so the quote reads as one
        # long word and matched nothing (review 2026-12-19). Compared as characters, from a word's start to a word's end
        line, at = "".join(seq), [0]
        for t in seq:
            at.append(at[-1] + len(t))
        want, i = "".join(q), -1
        while (i := line.find(want, i + 1)) >= 0:
            if i in at and i + len(want) in at:
                t0, t1 = words[toks[at.index(i)][1]]["start"], words[toks[at.index(i + len(want)) - 1][1]]["end"]
                best = len(q)
                if window is None or window[0] - 1e-6 <= t0 <= window[1] + 1e-6:
                    hits.append((t0, t1))
    if near is not None:
        hits.sort(key=lambda h: abs(h[0] - near))
    return hits, best


def near_match(text, cap):
    """How many words of text the speech has in the same order at its best place (a window a little longer than the
    text, so one word added or changed in the middle still counts the rest). find_spoken's run stops at the first
    difference: T1 reported "1 of 5 words matched" for a quote with one word changed."""
    q = norm_words(text)
    seq = [t for w in (cap or {}).get("words", []) for t in norm_words(w.get("text", ""))]

    def lcs(a, b):
        prev = [0] * (len(b) + 1)
        for x in a:
            cur = [0]
            for j, y in enumerate(b):
                cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
            prev = cur
        return prev[-1]
    return max((lcs(q, seq[i:i + len(q) + 2]) for i in range(len(seq))), default=0)


def is_inside(p, root):
    """p is inside root (after resolve), not by a string startswith: "edit/48" does not accept "edit/4821"."""
    try:
        Path(p).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def jround(x):
    """Math.round from JS (0.5 rounds up): frames are counted the same way as in the scene kit."""
    return int(math.floor(x + 0.5))


def item_time(it, plan, cap):
    if it.get("t") is not None:
        return float(it["t"])
    if it.get("at") is not None:
        return resolve_at(str(it["at"]), plan, cap)
    return None


def read_need(n, R):
    """Reading-time floor: up to 3 words need 0.8 s settled; more need 0.3 s per word, but at least 1.2 s."""
    return R.get("short_s", 0.8) if n <= R.get("short_words", 3) else max(R.get("min_s", 1.2), R.get("per_word_s", 0.3) * n)


END_CARD_S = 2.6  # the end card / logo sting the kit appends after the rough cut (stage --card / --sting)


def end_tail(a, plan):
    """Seconds the stage appends after the rough cut (an end card or a logo sting): "the last 2 s" count from the end
    of the whole video (T5: a stat scene ending 1.95 s before the end of a 25.0 s cut was flagged, while a 2.6 s sting
    followed and the video was 27.6 s). During stage: its --card/--sting/--no-end, else the last stage's choice
    (finish_of); validate takes --card/--sting before the stage, else what the last stage recorded ("end_card")."""
    if getattr(a, "sting", False) or getattr(a, "card", None):
        return END_CARD_S
    if getattr(a, "cmd", None) == "stage":
        return END_CARD_S if finish_of(a, plan)[0]["end"] else 0.0
    return float((plan.get("end_card") or {}).get("seconds") or 0.0) or (END_CARD_S if preset_finish(plan).get("end") else 0.0)


def preset_finish(plan):
    """The ending of the series' preset, for a video that was not staged yet: its first stage takes it (finish_of), so the check
    before that counts it too. It called the last scene of a right plan too late for the video's end (review 2027-01-02)."""
    if plan.get("finish") or plan.get("corner") or plan.get("end_card") or plan.get("hook"):
        return {}
    preset = (plan.get("settings") or {}).get("finish")
    return preset if isinstance(preset, dict) else {}


WHY_OLD_FINISH = "a plan staged before 1.22 keeps it under an older name that this version does not read, one staged before 1.13 not at all"


def finish_of(a, plan):
    """What stage draws around the cut: the hook headline, the corner logo, the end card or the logo sting. A flag sets
    it, --no-hook/--no-corner/--no-end take it off, and with neither the last stage's choice stays (review 2026-10-17:
    a re-stage for a late fix dropped the approved hook and end card, and the missing card changed the video's length).
    -> ({"hook": text|None, "corner": bool, "end": {"kind": "card", "lines": [...]}|{"kind": "sting"}|None},
        notes for the person, names of what was kept from the last stage)."""
    last = dict(plan.get("finish") or {})
    notes = []
    preset = (plan.get("settings") or {}).get("finish")  # a series preset's finish (reelcfg.py preset use)
    legacy = plan.get("corner") or plan.get("end_card") or plan.get("hook")  # markers of a stage before 1.13
    rem, name = getattr(a, "remotion", None), getattr(a, "name", None) or plan.get("id")
    staged = bool(rem and name and (Path(rem) / "src" / "plans" / f"{name}.json").is_file())  # stage writes it each run
    if not last and not legacy and isinstance(preset, dict) and preset and staged:
        # staged before 1.22, which keeps the ending under another name: an ending switched off then left no marker, and
        # the preset would come back without a word (Codex review of 1.22, P1). This run's flags decide it, once
        if not (getattr(a, "corner", False) or getattr(a, "no_corner", False)):
            notes.append("this video was staged by an older version and its corner logo choice is not read: give "
                         "--corner or --no-corner")
        if not (getattr(a, "card", None) or getattr(a, "sting", False) or getattr(a, "no_end", False)):
            notes.append("this video was staged by an older version and its ending is not read: give --card, --sting "
                         "or --no-end")
    elif not last and not legacy and isinstance(preset, dict) and preset:  # only a video with no ending of its own
        last = {"hook": None, "corner": bool(preset.get("corner")), "end": preset.get("end")}
    elif not last:  # a plan staged before 1.22 (texts under an older name, not read) or before 1.13 (only markers):
        # the corner and a sting come back from the markers, texts cannot (review of 1.22: say why, not "not stored")
        if plan.get("corner"):
            last["corner"] = True
        kind = (plan.get("end_card") or {}).get("kind")
        if kind == "sting":
            last["end"] = {"kind": "sting"}
        elif kind == "card" and not (getattr(a, "card", None) or getattr(a, "sting", False) or getattr(a, "no_end", False)):
            notes.append("the last stage had an end card, but its lines are not read (" + WHY_OLD_FINISH + "): give --card "
                         "again (or --no-end)")
            last["end"] = {"kind": "card", "lines": None}  # still on: validate and this stage count its 2.6 s
        if plan.get("hook") and not (getattr(a, "hook", None) or getattr(a, "no_hook", False)):
            notes.append("the last stage had a hook headline, but its text is not read (" + WHY_OLD_FINISH + "): give --hook "
                         "again (or --no-hook)")
            last["hook"] = True
    kept = []
    if getattr(a, "no_hook", False):
        hook = None
    elif isinstance(getattr(a, "hook", None), str) and a.hook:
        hook = a.hook
    else:
        hook = last.get("hook")
        kept += ["hook"] if hook else []
    if getattr(a, "no_corner", False):
        corner = False
    elif getattr(a, "corner", False):
        corner = True
    else:
        corner = bool(last.get("corner"))
        kept += ["corner logo"] if corner else []
    card = getattr(a, "card", None)
    if getattr(a, "no_end", False):
        end = None
    elif isinstance(card, list) and card:
        end = {"kind": "card", "lines": list(card)}
    elif getattr(a, "sting", False):
        end = {"kind": "sting"}
    else:
        end = last.get("end")
        kept += [f"end ({end['kind']})"] if end else []
    return {"hook": hook, "corner": corner, "end": end}, notes, kept


def end_now(a, plan):
    """What follows the cut, whether the corner logo and the hook headline are drawn, for THIS run: stage's own
    --card/--sting/--corner/--hook, validate's flags, else what the last stage recorded (Codex review: a first stage
    --card was not counted, and a stage without a card after one with it still counted the old card). Stage keeps
    the last stage's choice unless a flag changes it (finish_of).
    -> (end kind or None, corner, hook)."""
    if getattr(a, "cmd", None) == "stage":
        fin = finish_of(a, plan)[0]
        return (fin["end"] or {}).get("kind"), fin["corner"], bool(fin["hook"])
    if getattr(a, "card", None):
        kind = "card"
    elif getattr(a, "sting", False):
        kind = "sting"
    else:
        kind = (plan.get("end_card") or preset_finish(plan).get("end") or {}).get("kind")
    # a standalone validate also trusts the last stage's record
    corner = bool(getattr(a, "corner", False)) or bool(plan.get("corner") or preset_finish(plan).get("corner"))
    hook = bool(getattr(a, "hook", None)) or bool(plan.get("hook"))
    return kind, corner, hook


def meets(k, t0, t1):
    """The zone k (start, end) is on screen at some moment of [t0, t1]. Back to back is not together: 8.067 + 3.466 is
    11.533000000000001, and a scene "covered" the next one, which starts at 11.533."""
    return k["start"] < t1 - 1e-6 and k["end"] > t0 + 1e-6


def overlap(a, b):
    return min(a["start"] + a["dur"], b["start"] + b["dur"]) - max(a["start"], b["start"])


_LIN = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (k / 1023 for k in range(1024))]


def srgb_lum(r, g, b):
    """Relative luminance of an sRGB color given as 0..1 channels (WCAG), through a 1024-step table."""
    return 0.2126 * _LIN[int(r * 1023 + 0.5)] + 0.7152 * _LIN[int(g * 1023 + 0.5)] + 0.0722 * _LIN[int(b * 1023 + 0.5)]
