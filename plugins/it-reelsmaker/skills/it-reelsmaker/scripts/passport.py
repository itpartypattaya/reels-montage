# -*- coding: utf-8 -*-
"""The reel's passport: what kind of video edit/<id> is, which file is its picture and which its sound now, what was made from
what. Imported by the other scripts; the command shows it, for a reel picked up again after a week or in a new session:

    python scripts/passport.py edit/4821      # the kind of the reel, then cut -> measures -> stage -> render -> cover, and what next

It keeps nothing of its own. The answers come from the files the scripts write anyway (captions.json, visual_plan.json), so
it cannot fall behind them, and a reel made by an older version or by hand reads the same way. A leftover file decides
nothing: final.mp4 of an earlier cut stays in the folder when the reel becomes a narration, and it was measured, voiced and
mastered as the current one (review 2026-12-19).

Two questions are kept apart. What is CUT: the last cut.py run, by captions.json. What is PLANNED: visual_plan.json ->
format. The faces are measured on the cut before there is a plan for it, so whoever works on the cut asks for `picture` and
`track`, and whoever works on the finished video asks for `heard`, `speech` and `conflict`.
"""
import argparse
import hashlib
import json
import re
import sys
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pic_track import shots_id  # noqa: E402
from reels_common import brand_file, edit_dir, file_mark, find_brand, load_config, load_json, project_of, project_settings, utf8_stdio  # noqa: E402

# cut       footage (final.mp4: a video with its sound, or a voice over your own shots), narration (voice.wav, no picture),
#           text (final.mp4 of a no-speech reel, timed by its script), None: no captions.json (put together by hand)
# planned   footage, scenes-voice, scenes-only, silent (visual_plan.json -> format; footage when it names none), None: no plan
# picture   the cut's picture, None when it has none; the file itself may be missing
# track     the cut's sound, the same way
# heard     the track the viewer hears, None: no voice and no sound of a cut ("scenes only"), or the file is missing
# speech    somebody speaks in the finished video
# conflict  the plan is for another kind of cut: what is wrong and the command that fixes it, else None
Mode = namedtuple("Mode", "cut planned picture track heard speech conflict")


def _doc(f):
    """A file the scripts write as an object; {}: not there, or empty. Another shape stops with the file's name."""
    d = load_json(f)
    if d and not isinstance(d, dict):
        sys.exit(f"{f} is not a file of these scripts (an object was expected, it holds a {type(d).__name__}): repair it or make it again")
    return d or {}


def _mark(doc, key):
    """An object inside a file, {} when it is another thing: a mark set by hand ("voice": true) has no fields."""
    return doc[key] if isinstance(doc.get(key), dict) else {}


def _cut(cap):
    if not cap:
        return None
    if cap.get("voice"):  # only cut_voice.py writes it
        return "narration"
    if cap.get("clock_id") or ("shots" in cap and not cap.get("segments") and not cap.get("words")):
        return "text"
    return "footage"


def _conflict(name, cut, planned):
    init = f"visual_plan.py init edit/{name}"
    if planned in (None, "scenes-only") or cut is None:  # "scenes only" takes nothing from the cut
        return None
    if cut == "narration" and planned != "scenes-voice":
        return (f"{name} is cut as a narration now (voice.wav, no picture): a final.mp4 here is an earlier cut's picture and "
                f"sound. Its plan: {init} --scenes-voice")
    if cut != "narration" and planned == "scenes-voice":
        return (f"format 'scenes + voice': no narration cut in {name} (its captions.json is of a cut with a picture, "
                f"final.mp4): cut the recording with cut.py, or plan over the picture: {init}"
                + (" --no-speech" if cut == "text" else ""))
    if cut == "footage" and planned == "silent":
        return (f"format 'no speech': captions.json has speech in it: cut.py again without ranges (voice none), or plan over "
                f"the speech: {init}")
    if cut == "text" and planned == "footage":
        return f"{name} is cut as a no-speech reel now (its text is the clock): its plan: {init} --no-speech"
    return None


def reel_mode(e):
    """What edit/<id> is now (see Mode)."""
    e = Path(e)
    cap, plan = _doc(e / "captions.json"), _doc(e / "visual_plan.json")
    cut = _cut(cap)
    planned = (plan.get("format") or "footage") if plan else None
    final, voice = e / "final.mp4", e / "voice.wav"
    if cut is None:  # by hand, or before captions.json: what is there
        picture, track = final, voice if voice.is_file() else final
    elif cut == "narration":
        picture, track = None, e / str(_mark(cap, "voice").get("file") or voice.name)
    else:  # voice.wav alone beside words that do not name it: a narration put together by hand
        picture, track = final, voice if voice.is_file() and not final.is_file() else final
    heard = track if planned != "scenes-only" and track.is_file() else None
    speech = planned != "scenes-only" and bool(cap.get("words"))
    return Mode(cut, planned, picture, track, heard, speech, _conflict(e.name, cut, planned))


def media_of(f):
    """captions.json -> media: which file its words and shots belong to. The size is enough: two videos of one size to the
    byte do not happen, a copy changes the time, and a hash of a whole video is slow. voice.wav has a full hash of its own."""
    return {"file": Path(f).name, "size": Path(f).stat().st_size}


def media_note(e):
    """A warning when the rough cut is not the file captions.json was written with, else None (a cut without the mark: None).
    Not an error: a final.mp4 put in by hand on purpose is an ordinary way to work."""
    media = _mark(_doc(Path(e) / "captions.json"), "media")
    f = Path(e) / str(media.get("file") or "final.mp4")
    if not media or not f.is_file() or media_of(f)["size"] == media.get("size"):
        return None
    return (f"{f.name} is not the file captions.json was written with: replaced by hand, or cut.py stopped half way. The "
            f"subtitles and the plan follow captions.json: check that they fit this picture and sound, or run cut.py again")


def measured(e, name):
    """Was faces.json or faces_defects.json (name) measured on the picture of the rough cut as it is now?
    "ok"; "stale": on other shots; "older": it names no shots (an older version, --video) and the cut is newer, so maybe;
    None: not measured, or there is nothing to compare with."""
    e = Path(e)
    data, now = load_json(e / name), reel_mode(e).picture
    if not isinstance(data, dict) or now is None:
        return None
    if data.get("shots_id"):
        mark = shots_id(load_json(e / "captions.json"))
        return None if mark is None else "ok" if data["shots_id"] == mark else "stale"
    if not now.is_file():
        return None
    return "older" if (e / name).stat().st_mtime < now.stat().st_mtime - 1 else "ok"


def measured_note(e, name):
    """The warning for a measurement of an earlier cut, with the command that renews it, else None."""
    again = f"faces.py scan edit/{Path(e).name}" if name == "faces.json" else f"defects.py edit/{Path(e).name}"
    return {"stale": f"{name} was measured on an earlier rough cut, its seconds are of another picture: run {again} again",
            "older": f"{name} is older than final.mp4 and may be of an earlier picture: if the cut changed, run {again} again",
            }.get(measured(e, name))


# --- the stage and the render ---

# what the props were staged from, part by part, so a message can name what changed
PARTS = {"lang": "the subtitle language", "script": "the text in script.json", "plan": "the plan", "files": "the inserts' files", "captions": "the words or the cut", "subtitles": "the translation",
         "settings": "the settings", "brand": "the brand", "camera": "the camera", "measures": "the measured faces or the mouth",
         "media": "the rough cut's file"}
# the settings visual_plan.py stage reads (vp_stage.cmd_export and what it calls): the others, the music or the budgets,
# change no frame. A new setting the stage reads is added here
STAGE_SETTINGS = ("brand", "subtitles", "style", "subtitles_shade", "scene_tone", "brand_tone", "voice", "format", "window", "label",
                  "subtitles_at", "rubric", "corner_last_s")
# of the resolved brand tone, what moves the kit and the mascot: the ceilings of the checks change no frame
TONE_LOOK = ("loudness", "overshoot", "shake", "scene_tone", "motion", "mascot")
CAPTIONS_LOOK = ("duration", "segments", "shots", "words", "speakers")  # captions.json: what the kit reads


def _hash(x):
    return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:12]


# brand.json -> what brand.py stage puts into the Remotion project; the rest (documents, approver, dates) is not in the video
BRAND_LOOK = ("name", "tagline", "colors", "fonts", "logos", "tone", "motion", "subtitles_default", "styles", "looks", "mascot")


def _texts(x):
    return [x] if isinstance(x, str) else [t for v in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ()) for t in _texts(v)]


def brand_id(slug, project=None):
    """The fingerprint of the brand's look (BRAND_LOOK) with the logos, fonts and the mascot's atlas it names: a logo
    replaced under its old name left the old one in the video (review 2026-12-20). None: no such brand here."""
    d, _ = find_brand(slug, project) if slug else (None, None)
    doc = load_json(Path(d) / "brand.json") if d else None
    if not isinstance(doc, dict):
        return None
    look = {k: doc.get(k) for k in BRAND_LOOK}
    files = {t: brand_file(t, d, project) for t in _texts(look) if re.fullmatch(r"[^\n]{1,250}\.[A-Za-z0-9]{2,5}", t)}
    rig = files.get(_mark(look, "mascot").get("rig"))
    if rig:
        files["atlas"] = rig.parent / str(_doc(rig).get("atlas") or "atlas.png")
    return _hash([look, {t: file_mark(f) for t, f in files.items() if f}])


def look_id(props):
    """The fingerprint of what the render draws from the props: two stages of one reel can differ by a hook or an ending
    given to the command, and no file says so. The cover is a still of its own."""
    cap = _mark(props, "captions")
    return _hash({**{k: v for k, v in props.items() if k not in ("staged", "cover")}, "captions": {k: cap.get(k) for k in CAPTIONS_LOOK}})


def stage_marks(props):
    """The marks of a props file ("staged") with the look it has now: it may have been edited after the stage. None: no marks."""
    doc = _doc(props)
    return {**doc["staged"], "look": look_id(doc)} if _mark(doc, "staged") else None


def _anchors(items, plan, cap):
    """The seconds the anchors of these items stand for now ("at": a phrase, a beat, a marker): they move with the plan, not
    with the item. None: not an anchor, or it leads nowhere (the stage says so)."""
    from vp_core import resolve_at
    out = []
    for x in items:
        try:
            fixed = x.get("at") is None or x.get("t") is not None or "src" in x  # seconds of its own come first, as in the stage
            out.append(None if fixed else resolve_at(str(x["at"]), plan, cap))
        except (SystemExit, AttributeError, KeyError, TypeError, ValueError):
            out.append(None)
    return out


def _translation(e, lang):
    """(the translation subs.py apply was run on, the one in subs/<lang>.json now)."""
    from subs import subs_file, translation_id
    return (load_json(Path(e) / f"captions-{lang}.json") or {}).get("translation"), translation_id(load_json(subs_file(Path(e), lang)))


def _script(e):
    """script.json as the scenes and the clock see it: the blocks without the notes for people, and their seconds."""
    doc = _doc(Path(e) / "script.json")
    return [[{k: v for k, v in b.items() if k not in ("what", "why")} for b in doc.get("blocks") or [] if isinstance(b, dict)],
            _mark(doc, "timing").get("blocks")]


def _seen(x):
    """The plan without the words' seconds of the recording ("at_src"): validate writes them for the next re-cut, no frame shows them."""
    if isinstance(x, dict):
        return {k: _seen(v) for k, v in x.items() if k != "at_src"}
    return [_seen(v) for v in x] if isinstance(x, list) else x


def staged_parts(e, lang):
    """What a stage of edit/<id> with subtitles in lang would be made from now: {part: fingerprint} (PARTS). Left out on
    purpose: what stage writes itself (finish, the subtitle band, the scenes' zones), an accepted defect, a measured motion."""
    e = Path(e)
    plan, cap = _doc(e / "visual_plan.json"), _doc(e / "captions.json")
    home = project_of(e)  # the reel's own project: the command may run from a Remotion project elsewhere
    s, _, doc, _, _ = load_config(e, project=home)
    m = reel_mode(e)
    only = m.planned in ("scenes-only", "scenes-voice")  # no rough cut on screen: its camera and faces are not in the props
    own = [{k: v for k, v in i.items() if k != "motion"} for i in plan.get("inserts") or []]
    timed = [x for i in own if i.get("status") == "ready" for x in [*(i.get("items") or []), i.get("interaction") or {}]]
    matte = [k for k in plan.get("keep_clear") or [] if k.get("matte")]
    files = [f for i in own if i.get("status") == "ready" for f in (i.get("file"), _mark(i, "media").get("file")) if f]
    files += [f"matte/{k['matte']}.webm" for k in matte]
    cam = _doc(e / "camera.json")
    tone = _mark(s, "brand_tone")
    ml = doc.get("meme_layout") or {}
    marks = (load_json(e / "not_faces.json") or {}).get("items")  # faces.py not-a-face
    mouth = load_json(e / "mouth.json") if plan.get("mascot") else None
    used = m.planned != "scenes-only"  # the cut gives the video its words and its sound
    subtitled = used and m.planned != "silent"
    return {"lang": lang if subtitled and lang else None,
            "script": _hash(_script(e)) if m.planned == "silent" else None,
            "plan": _hash([m.planned, plan.get("duration"), _seen(own), _seen(plan.get("mascot")), plan.get("hide_subtitles"), matte,
                           _anchors(timed, plan, cap)]),
            "files": _hash({f: file_mark(e / f) for f in files}),
            "captions": _hash({k: cap.get(k) for k in CAPTIONS_LOOK}) if used else None,
            "subtitles": _hash([load_json(e / f"captions-{lang}.json"), _translation(e, lang)]) if used and lang else None,
            "settings": _hash([{k: s.get(k) for k in STAGE_SETTINGS if k != "brand_tone"}, {k: tone.get(k) for k in TONE_LOOK},
                               (s.get("profile_rules") or {}).get("safe_zone"),
                               ml.get("safe"), ml.get("subtitles_band")]),
            "brand": brand_id(plan.get("brand"), home),
            "camera": None if only else _hash([cam, _anchors(cam.get("shots") or [], plan, cap)]),
            "measures": _hash([None if only else load_json(e / "faces.json"), mouth, *([marks] if marks and not only else [])]),
            # the narration by its content (a WAV of a minute is read at once), the rough cut by its size and three pieces of it: a cut
            # graded again can have the size of the one before to the byte (review 2026-12-23)
            "media": (None if not used else "no file" if not m.track.is_file() else _sha1(m.track) if m.cut == "narration"
                      else file_mark(m.track))}


def _sha1(f):
    from cut_voice import sha1_file
    return sha1_file(f)


def _same_media(was, now):
    """The older marks with the rough cut's mark of now, when they know its size alone (an older version wrote them) and it is the same."""
    known = isinstance(was.get("media"), int) and str(now.get("media")).split("-")[0] == str(was["media"])
    return {**was, "media": now["media"]} if known else was


def stale_parts(e, props):
    """The parts (PARTS) that changed since the props file was staged; [] when none did, or when it does not say: props
    made by hand or by a version before the marks are not judged."""
    was = (load_json(props) or {}).get("staged")
    if not isinstance(was, dict):
        return []
    now = staged_parts(e, was.get("lang"))
    # two language versions live in two props files: only the video's own file follows the current setting
    if Path(props).resolve() == (Path(e) / "reelkit-props.json").resolve() and not _mark(was, "asked").get("lang") \
            and reel_mode(e).planned not in ("scenes-only", "silent"):  # these have no subtitles
        now["lang"] = _setting_lang(e)
    was = _same_media(was, now)
    unknown = {k for k in ("brand",) if was.get(k) is None or now[k] is None}
    return [k for k in PARTS if k in was and k not in unknown and was[k] != now[k]]


def _setting_lang(e):
    return load_config(e)[0].get("subtitles_lang") or None


def _q(x):
    """A word of a command as it is typed: in quotes when it has a space or a sign the shell reads."""
    x = str(x)
    return x if re.fullmatch(r"[\w./:~-]+", x) else f"'{x}'" if re.search(r'["$`]', x) and "'" not in x else f'"{x}"'


def _finish_flags(was, now):
    """stage's flags for the hook, the corner logo and the ending these props had, where the plan's last choice is another
    one now: two versions share one plan, and the German one took the English hook (review 2026-12-20)."""
    out = ""
    if was.get("hook") != now.get("hook"):
        out += f" --hook {_q(was['hook'])}" if was.get("hook") else " --no-hook"
    if bool(was.get("corner")) != bool(now.get("corner")):
        out += " --corner" if was.get("corner") else " --no-corner"
    if was.get("end") != now.get("end"):
        end = was.get("end") or {}
        out += " --card " + " ".join(_q(x) for x in end.get("lines") or []) if end.get("kind") == "card" else " --sting" if end else " --no-end"
    return out


def _remotion(e):
    """The Remotion project in the settings of the reel's own project for a command to copy, else a placeholder."""
    home = project_of(e)
    rem = project_settings(home).get("remotion_dir")
    p = Path(home) / str(rem or "")  # an absolute path stays itself
    return _q(p.resolve().as_posix()) if rem and (p / "package.json").is_file() else "<project>"


def stage_command(e, props):
    """The command that stages these props again as the version they are: with the name, the language and the subtitle kind
    the last stage was given. Without them the German version was staged anew as the original (review 2026-12-20)."""
    e, was = Path(e), _mark(_doc(props), "staged")
    asked, more = _mark(was, "asked"), ""
    own = Path(props).resolve() == (e / "reelkit-props.json").resolve()
    if asked.get("name") and asked["name"] != _doc(e / "visual_plan.json").get("id"):
        more += f" --name {_q(asked['name'])}"
    if asked.get("lang") or "lang" in was and not own and (was["lang"] or None) != _setting_lang(e):
        more += f" --lang {_q(was['lang'] or 'none')}"
    if asked.get("subtitles"):
        more += f" --subtitles {_q(asked['subtitles'])}"
    if "finish" in was:
        more += _finish_flags(_mark(was, "finish"), _mark(_doc(e / "visual_plan.json"), "finish"))
    return f"visual_plan.py stage {_q('edit/' + e.name)} --remotion {_remotion(e)} --props {_q(Path(props).as_posix())}{more}"


def stale_note(e, props):
    """What to say about props of an earlier stage, with the commands that renew them, else None."""
    parts, text = stale_parts(e, props), {}
    if _mark(_doc(props), "staged").get("script"):  # a no-speech reel: the stage may have been given an old plan
        from vp_script import script_state, script_steps
        text = script_state(e, _doc(Path(e) / "visual_plan.json"))
        parts = parts if "script" in parts or not text else ["script", *parts]
    if not parts:
        return None
    slug, lang, first = _doc(Path(e) / "visual_plan.json").get("brand"), _mark(_doc(props), "staged").get("lang"), ""
    if "broken" in text:
        return f"{Path(props).name} was staged before the last changes of script.json, and that file cannot be used now: {text['broken']}"
    if text:
        first += "".join(f"{c}, then " for c in script_steps(e, text))
    if "brand" in parts:
        first += f"brand.py stage {slug} --remotion {_remotion(e)}, then "
    if "subtitles" in parts and len(set(_translation(e, lang))) > 1:
        first += f"subs.py apply {_q('edit/' + Path(e).name)} --lang {lang}, then "
    return (f"{Path(props).name} was staged before the last changes ({', '.join(PARTS[k] for k in parts)}), the render would show "
            f"the old ones. Run " + first + stage_command(e, props))


def _other_frames(was, now):
    """What differs between the renders of two stages, in words; []: they draw the same."""
    was = _same_media(was, now)
    if "look" in was and all(was.get(k) == now.get(k) for k in ("look", "files", "media", "brand")):
        return []
    parts = [PARTS[k] for k in PARTS if now.get(k) != was.get(k)]
    return parts or (["the hook, the ending or another choice of the stage"] if was.get("look") != now.get("look") else [])


def rendered_props(e, rec):
    """The props file this render was made from; in a project that moved, the one of that name in the reel's folder; None: it
    is gone, and another version's file says nothing of this render."""
    e, p = Path(e), Path(str(rec.get("props") or "reelkit-props.json"))
    return next((f for f in (p, e / p.name) if f.is_file()), None) if rec.get("props") else e / p.name


def render_note(e, render):
    """A warning when this render was made before the props it came from were staged again, or only a piece of it shows them
    (patch_render.py), else None."""
    rec = _doc(Path(e) / "render.json")
    if not rec.get("out") or Path(rec["out"]).resolve() != Path(render).resolve() or not _mark(rec, "staged"):
        return None
    props = rendered_props(e, rec)
    now = stage_marks(props) if props else None
    parts = _other_frames(rec["staged"], now) if now else []
    if parts:
        return f"{Path(render).name} was rendered before the last stage ({', '.join(parts)} changed): render it again first (kit.py render)"
    return _patch_note(rec)


def _patch_note(rec):
    p = _mark(rec, "patch")
    if not p.get("parts"):
        return None
    return (f"only {', '.join('%.2f-%.2f' % tuple(x) for x in p['spans'])} s of {Path(str(rec.get('out'))).name} show the last changes "
            f"({', '.join(p['parts'])}); the rest and the sound are of the render before: if a change reaches past those seconds, render it whole")


def patched(rec, staged, span):
    """render.json's fields after a patch (patch_render.py) of the seconds span with the props marked staged. A patch renders a
    few seconds: what else changed since the render is named in "patch" -> parts, and the passport does not call it current."""
    if not isinstance(staged, dict):
        return {}
    was, p = _mark(rec, "staged"), _mark(rec, "patch")
    parts = _other_frames(was, staged) if was else ["an older render without marks"]
    return {"staged": staged, "patch": {"spans": [*p.get("spans", []), *([[round(x, 3) for x in span]] if span else [])],
                                        "parts": list(dict.fromkeys([*p.get("parts", []), *parts]))}}


def failed_render(e, video):
    """Why this file must not be mastered: the last kit.py render into it failed and the file is from before it (an earlier
    version of the video). A file made after that record, by any means, is fine. Else None."""
    f = Path(e) / "render.json"
    rec = load_json(f) or {}
    v = Path(video)
    if rec.get("ok") is not False or not rec.get("out") or not v.is_file() or Path(rec["out"]).resolve() != v.resolve():
        return None
    if v.stat().st_mtime > f.stat().st_mtime:
        return None
    return (f"the last render into {v.name} failed ({f}), and the file there is from before it: an earlier version of the video. "
            f"Render again (kit.py render edit/{Path(e).resolve().name})")


def picture_of(e, what):
    """The rough cut's picture for a command that needs one; a narration has none and stops here. what: the command's
    work, for the message."""
    p = reel_mode(e).picture
    if p is None:
        sys.exit(f"{Path(e).name} is cut as a narration (voice.wav): it has no picture, {what}. A final.mp4 in its folder is "
                 f"an earlier cut's; to take that file on purpose, name it with --video where the command has it")
    return p


def no_speech(e):
    """A reel with no voice by design: its text is in the scenes and its sound is music (reel.json -> voice: none, the plan's
    format silent, or a cut timed by the script). Spoken words in the cut outweigh a leftover setting."""
    m = reel_mode(e)
    reel = load_json(Path(e) / "reel.json")
    return not m.speech and ("silent" == m.planned or m.cut == "text"
                             or (isinstance(reel, dict) and reel.get("voice") == "none"))


# --- the whole chain: the command and longform.py status ---

def _older(a, b):
    """File a is older than file b (a second apart does not count); a missing one is not judged."""
    return a.is_file() and b.is_file() and a.stat().st_mtime < b.stat().st_mtime - 1


def stage_state(e, props=None):
    """The props of the last stage (or this props file) -> (state, what changed). ok | stale | older: no marks in them and the cut is newer |
    unknown: no marks | None: not staged."""
    e = Path(e)
    props = Path(props or e / "reelkit-props.json")
    if not props.is_file():
        return None, None
    try:
        marked = bool(_mark(load_json(props) or {}, "staged"))
    except (ValueError, AttributeError):  # judged by its time, as a file without the marks
        marked = False
    if marked:
        note = stale_note(e, props)
        return ("stale", note) if note else ("ok", None)
    return ("older", "the rough cut is newer") if _older(props, reel_mode(e).track) else ("unknown", "staged by an older version or by hand")


def render_state(e):
    """The last kit.py render -> (state, why): as stage_state, and failed, missing (its file is not there),
    partial (a patch of some seconds shows the last changes)."""
    e = Path(e)
    f = e / "render.json"
    rec = load_json(f)
    if not isinstance(rec, dict):
        return None, None
    if not rec.get("ok"):
        return "failed", "the last render was cut off before its end" if rec.get("unfinished") else "the last render failed (render.log)"
    if not rec.get("out"):
        return "missing", "render.json does not name its file"
    if not Path(str(rec["out"])).is_file():
        return "missing", f"{rec['out']} is not there any more (moved? then name it to the next commands)"
    props = rendered_props(e, rec)  # a version in another language has its own
    if not props:
        return "unknown", f"its props {rec['props']} are not there any more"
    if stage_state(e, props)[0] == "stale":
        return "stale", "it shows the stage before the last changes"
    if _mark(rec, "staged"):
        note = render_note(e, rec["out"])
        return ("partial" if note == _patch_note(rec) else "stale", note) if note else ("ok", None)
    return ("older", "the props are newer") if _older(f, props) else ("unknown", "rendered by an older version")


def chain(e):
    """[(step, state, why, command)] in the order of the work. A state of None: not made yet."""
    e = Path(e)
    m, ed = reel_mode(e), _q(f"edit/{Path(e).name}")
    out = []
    made = m.track.is_file() and m.cut
    note = media_note(e)
    if made and _older(e / "captions.json", e / "cut.json"):
        note = note or "cut.json was changed after it"
    text = {}
    if m.cut in (None, "text") and m.planned in (None, "silent") and (e / "script.json").is_file():  # its text is the clock
        from vp_script import script_state, script_steps
        text = script_state(e, _doc(e / "visual_plan.json"))
        why = text.get("broken") or text.get("script")
        new = why and not text.get("broken") and not _mark(_doc(e / "script.json"), "timing")
        out.append(("script", None if new else "failed" if "broken" in text else "stale" if why else "ok", why,
                    "correct script.json" if "broken" in text else script_steps(e, {"script": why})[0]))
    if m.planned != "scenes-only":  # a video of designed scenes alone has no recording to cut
        out.append(("cut", "stale" if text.get("cut") else None if not made and not m.track.is_file() else "older" if note else "ok" if made else "unknown",
                    text.get("cut") or note or (None if made or not m.track.is_file() else "no captions.json: put together by hand"), f"cut.py {ed}"))
    if m.planned not in ("scenes-only", "scenes-voice") and m.picture and m.picture.is_file():
        for name, cmd in (("faces.json", f"faces.py scan {ed}"), ("faces_defects.json", f"defects.py {ed}")):
            out.append((name, measured(e, name), measured_note(e, name), cmd))
    out.append(("plan", "stale" if m.conflict or text.get("plan") else "ok" if m.planned else None, m.conflict or text.get("plan"),
                f"visual_plan.py init {ed}" + {"narration": " --scenes-voice", "text": " --no-speech"}.get(m.cut, "")
                + (" --force" if text.get("plan") else "")))
    st, why = stage_state(e)
    out.append(("stage", st, why, stage_command(e, e / "reelkit-props.json")))
    rs, why = render_state(e)
    rec, first, version, again = _doc(e / "render.json"), "", "", ""
    props = rendered_props(e, rec)
    if props and props.resolve() != (e / "reelkit-props.json").resolve() and props.is_file():  # a version of its own: the same file again
        version = f" --props {_q(props.as_posix())}"
        again = f" --out {_q(Path(str(rec['out'])).as_posix())}" if rec.get("out") else ""
        if stage_state(e, props)[0] == "stale":
            first = stage_command(e, props) + ", then "
    if rec.get("comp") not in (None, "ReelKit"):  # a composition of the reel's own: the kit's plain one was drawn over it
        version = f" --comp {_q(str(rec['comp']))}{version}"
    out.append(("render", rs, why, f"{first}check.py {ed}{version}, then kit.py render {ed}{version}{again}"))
    cover = e / "cover.jpg"
    old = cover.is_file() and _older(cover, e / "render.json")
    out.append(("cover", None if not cover.is_file() else "older" if old else "ok", "the render is newer" if old else None,
                f"poster.py pick {ed} -o {ed}/cover.jpg"))
    return out


KINDS = {"footage": "a video with a picture and sound", "narration": "a narration with no picture (voice.wav)",
         "text": "a no-speech reel, timed by its text", None: "no cut yet (no captions.json)"}
PLANS = {"footage": "over the footage", "scenes-voice": "scenes over the voice", "scenes-only": "scenes only, no voice",
         "silent": "no speech, the text is the clock", None: "no plan yet"}
SAYS = {"ok": "ok", "stale": "STALE", "older": "maybe stale", "unknown": "not known", "failed": "FAILED", "missing": "MISSING", "partial": "PARTLY", None: "-"}
OPTIONAL = ("faces.json", "faces_defects.json")  # a missing one is not the next step: not every reel needs it


def main():
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edit", help="the video folder, edit/<id>")
    e = edit_dir(ap.parse_args().edit)
    m = reel_mode(e)
    print(f"{e.name}: cut: {KINDS[m.cut]}; plan: {PLANS.get(m.planned, m.planned)}; the viewer hears: "
          + (m.heard.name if m.heard else "no sound of a cut") + ("" if m.speech else ", no speech"))
    todo = maybe = None
    for step, state, why, cmd in chain(e):
        print(f"  {step:<20} {SAYS[state]:<12} {why or ''}".rstrip())
        if todo is None and (state in ("stale", "failed", "missing") or state is None and step not in OPTIONAL):
            todo = cmd if step != "plan" or not m.conflict else m.conflict
        elif todo is None and state == "partial":
            todo = f"{why}. Look it through; fine as it is: the cover and the master"
        elif maybe is None and state == "older" and step not in OPTIONAL:
            maybe = f"{cmd} ({step}: maybe stale, {why}); if it already shows that, the master"
    todo = todo or maybe
    print(f"next: {todo}" if todo else "next: nothing is stale; the master is made from the render and the cover (master_audio.py)")


if __name__ == "__main__":
    main()
