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
import sys
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pic_track import shots_id  # noqa: E402
from reels_common import edit_dir, find_brand, load_config, load_json, project_root, utf8_stdio  # noqa: E402

# cut       footage (final.mp4: a video with its sound, or a voice over your own shots), narration (voice.wav, no picture),
#           text (final.mp4 of a no-speech reel, timed by its script), None: no captions.json (put together by hand)
# planned   footage, scenes-voice, scenes-only, silent (visual_plan.json -> format; footage when it names none), None: no plan
# picture   the cut's picture, None when it has none; the file itself may be missing
# track     the cut's sound, the same way
# heard     the track the viewer hears, None: no voice and no sound of a cut ("scenes only"), or the file is missing
# speech    somebody speaks in the finished video
# conflict  the plan is for another kind of cut: what is wrong and the command that fixes it, else None
Mode = namedtuple("Mode", "cut planned picture track heard speech conflict")


def _cut(cap):
    if not isinstance(cap, dict) or not cap:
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
    cap, plan = load_json(e / "captions.json"), load_json(e / "visual_plan.json")
    cut = _cut(cap)
    planned = (plan.get("format") or "footage") if isinstance(plan, dict) else None
    final, voice = e / "final.mp4", e / "voice.wav"
    if cut is None:  # by hand, or before captions.json: what is there
        picture, track = final, voice if voice.is_file() else final
    elif cut == "narration":
        picture, track = None, e / str((cap["voice"] if isinstance(cap["voice"], dict) else {}).get("file") or voice.name)
    else:  # voice.wav alone beside words that do not name it: a narration put together by hand
        picture, track = final, voice if voice.is_file() and not final.is_file() else final
    heard = track if planned != "scenes-only" and track.is_file() else None
    speech = planned != "scenes-only" and bool((cap or {}).get("words"))
    return Mode(cut, planned, picture, track, heard, speech, _conflict(e.name, cut, planned))


def media_of(f):
    """captions.json -> media: which file its words and shots belong to. The size is enough: two videos of one size to the
    byte do not happen, a copy changes the time, and a hash of a whole video is slow. voice.wav has a full hash of its own."""
    return {"file": Path(f).name, "size": Path(f).stat().st_size}


def media_note(e):
    """A warning when the rough cut is not the file captions.json was written with, else None (a cut without the mark: None).
    Not an error: a final.mp4 put in by hand on purpose is an ordinary way to work."""
    media = (load_json(Path(e) / "captions.json") or {}).get("media")
    f = Path(e) / str((media or {}).get("file") or "final.mp4")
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
PARTS = {"lang": "the subtitle language", "plan": "the plan", "captions": "the words or the cut", "subtitles": "the translation",
         "settings": "the settings", "brand": "the brand", "camera": "the camera", "measures": "the measured faces or the mouth",
         "media": "the rough cut's file"}
# the settings visual_plan.py stage reads (vp_stage.cmd_export and what it calls): the others, the music or the budgets,
# change no frame. A new setting the stage reads is added here
STAGE_SETTINGS = ("brand", "subtitles", "style", "subtitles_shade", "scene_tone", "brand_tone", "voice", "format", "window", "label",
                  "subtitles_at", "rubric", "corner_last_s", "tone_override")


def _hash(x):
    return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:12]


# brand.json -> what brand.py stage puts into the Remotion project; the rest (documents, approver, dates) is not in the video
BRAND_LOOK = ("name", "tagline", "colors", "fonts", "logos", "tone", "motion", "subtitles_default", "styles", "looks", "mascot")


def brand_id(slug, project=None):
    """The fingerprint of the brand's look (BRAND_LOOK); None: no such brand here."""
    d, _ = find_brand(slug, project) if slug else (None, None)
    doc = load_json(Path(d) / "brand.json") if d else None
    return _hash({k: doc.get(k) for k in BRAND_LOOK}) if isinstance(doc, dict) else None


def staged_parts(e, lang):
    """What a stage of edit/<id> with subtitles in lang would be made from now: {part: fingerprint} (PARTS). Left out on
    purpose: what stage writes itself (finish, the subtitle band, the scenes' zones), an accepted defect, a measured motion."""
    e = Path(e)
    plan, cap = load_json(e / "visual_plan.json") or {}, load_json(e / "captions.json") or {}
    home = project_root(e)  # the reel's own project: the command may run from a Remotion project elsewhere
    s, _, doc, _, _ = load_config(e, project=home)
    m = reel_mode(e)
    only = m.planned in ("scenes-only", "scenes-voice")  # no rough cut on screen: its camera and faces are not in the props
    own = [{k: v for k, v in i.items() if k != "motion"} for i in plan.get("inserts") or []]
    matte = [k for k in plan.get("keep_clear") or [] if k.get("matte")]
    ml = doc.get("meme_layout") or {}
    mouth = load_json(e / "mouth.json") if plan.get("mascot") else None
    used = m.planned != "scenes-only"  # the cut gives the video its words and its sound
    return {"lang": lang or None,
            "plan": _hash([m.planned, plan.get("duration"), own, plan.get("mascot"), plan.get("hide_subtitles"), matte]),
            "captions": _hash({k: cap.get(k) for k in ("duration", "segments", "shots", "words", "speakers")}) if used else None,
            "subtitles": _hash(load_json(e / f"captions-{lang}.json")) if used and lang else None,
            "settings": _hash([{k: s.get(k) for k in STAGE_SETTINGS}, (s.get("profile_rules") or {}).get("safe_zone"),
                               ml.get("safe"), ml.get("subtitles_band")]),
            "brand": brand_id(plan.get("brand"), home),
            "camera": None if only else _hash(load_json(e / "camera.json")),
            "measures": _hash([None if only else load_json(e / "faces.json"), mouth]),
            "media": ((cap.get("voice") or {}).get("sha1") or m.track.is_file() and m.track.stat().st_size or None) if used else None}


def stale_parts(e, props):
    """The parts (PARTS) that changed since the props file was staged; [] when none did, or when it does not say: props
    made by hand or by a version before the marks are not judged."""
    was = (load_json(props) or {}).get("staged")
    if not isinstance(was, dict):
        return []
    now = staged_parts(e, was.get("lang"))
    # two language versions live in two props files: only the video's own file follows the current setting
    if Path(props).resolve() == (Path(e) / "reelkit-props.json").resolve():
        now["lang"] = load_config(e, project=project_root(e))[0].get("subtitles_lang") or None
    unknown = {k for k in ("brand",) if was.get(k) is None or now[k] is None}
    return [k for k in PARTS if k in was and k not in unknown and was[k] != now[k]]


def stale_note(e, props):
    """What to say about props of an earlier stage, with the commands that renew them, else None."""
    parts = stale_parts(e, props)
    if not parts:
        return None
    slug = (load_json(Path(e) / "visual_plan.json") or {}).get("brand")
    return (f"{Path(props).name} was staged before the last changes ({', '.join(PARTS[k] for k in parts)}), the render would show "
            f"the old ones. Run " + (f"brand.py stage {slug} --remotion <project>, then " if "brand" in parts else "")
            + f"visual_plan.py stage edit/{Path(e).name} --remotion <project> --props {Path(props).as_posix()}")


def render_note(e, render):
    """A warning when this render was made before the props it came from were staged again, else None."""
    rec = load_json(Path(e) / "render.json") or {}
    if not rec.get("out") or Path(rec["out"]).resolve() != Path(render).resolve() or not isinstance(rec.get("staged"), dict):
        return None
    now = (load_json(rec.get("props") or "") or {}).get("staged") if rec.get("props") else None
    if not isinstance(now, dict) or now == rec["staged"]:
        return None
    parts = [PARTS[k] for k in PARTS if now.get(k) != rec["staged"].get(k)]
    return f"{Path(render).name} was rendered before the last stage ({', '.join(parts)} changed): render it again first (kit.py render)"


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


def stage_state(e):
    """The props of the last stage -> (state, what changed). ok | stale | older: no marks in them and the cut is newer |
    unknown: no marks | None: not staged."""
    e = Path(e)
    props = e / "reelkit-props.json"
    if not props.is_file():
        return None, None
    try:
        marked = isinstance((load_json(props) or {}).get("staged"), dict)
    except ValueError:  # judged by its time, as a file without the marks
        marked = False
    if marked:
        note = stale_note(e, props)
        return ("stale", note) if note else ("ok", None)
    return ("older", "the rough cut is newer") if _older(props, reel_mode(e).track) else ("unknown", "staged by an older version or by hand")


def render_state(e):
    """The last kit.py render -> (state, why): as stage_state, and failed."""
    e = Path(e)
    f = e / "render.json"
    rec = load_json(f)
    if not isinstance(rec, dict):
        return None, None
    if not rec.get("ok"):
        return "failed", "the last render failed (render.log)"
    stage, _ = stage_state(e)
    if stage == "stale":
        return "stale", "it shows the stage before the last changes"
    if isinstance(rec.get("staged"), dict):
        note = render_note(e, rec["out"])
        return ("stale", note) if note else ("ok", None)
    return ("older", "the props are newer") if _older(f, e / "reelkit-props.json") else ("unknown", "rendered by an older version")


def chain(e):
    """[(step, state, why, command)] in the order of the work. A state of None: not made yet."""
    e = Path(e)
    m, ed = reel_mode(e), f"edit/{Path(e).name}"
    out = []
    made = m.track.is_file() and m.cut
    note = media_note(e)
    if made and _older(e / "captions.json", e / "cut.json"):
        note = note or "cut.json was changed after it"
    out.append(("cut", None if not made and not m.track.is_file() else "older" if note else "ok" if made else "unknown",
                note or (None if made or not m.track.is_file() else "no captions.json: put together by hand"), f"cut.py {ed}"))
    if m.planned not in ("scenes-only", "scenes-voice") and m.picture and m.picture.is_file():
        for name, cmd in (("faces.json", f"faces.py scan {ed}"), ("faces_defects.json", f"defects.py {ed}")):
            out.append((name, measured(e, name), measured_note(e, name), cmd))
    out.append(("plan", "stale" if m.conflict else "ok" if m.planned else None, m.conflict, f"visual_plan.py init {ed}"))
    st, why = stage_state(e)
    out.append(("stage", st, why, f"visual_plan.py stage {ed} --remotion <project> --props {ed}/reelkit-props.json"))
    rs, why = render_state(e)
    rec = load_json(e / "render.json") or {}
    if rs == "ok" and not Path(rec["out"]).is_file():
        rs, why = "unknown", f"{rec['out']} is not there any more"
    out.append(("render", rs, why, f"check.py {ed}, then kit.py render {ed}"))
    cover = e / "cover.jpg"
    old = cover.is_file() and _older(cover, e / "render.json")
    out.append(("cover", None if not cover.is_file() else "older" if old else "ok", "the render is newer" if old else None,
                f"poster.py pick {ed} -o {ed}/cover.jpg"))
    return out


KINDS = {"footage": "a video with a picture and sound", "narration": "a narration with no picture (voice.wav)",
         "text": "a no-speech reel, timed by its text", None: "no cut yet (no captions.json)"}
PLANS = {"footage": "over the footage", "scenes-voice": "scenes over the voice", "scenes-only": "scenes only, no voice",
         "silent": "no speech, the text is the clock", None: "no plan yet"}
SAYS = {"ok": "ok", "stale": "STALE", "older": "maybe stale", "unknown": "not known", "failed": "FAILED", None: "-"}
OPTIONAL = ("faces.json", "faces_defects.json")  # a missing one is not the next step: not every reel needs it


def main():
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edit", help="the video folder, edit/<id>")
    e = edit_dir(ap.parse_args().edit)
    m = reel_mode(e)
    print(f"{e.name}: cut: {KINDS[m.cut]}; plan: {PLANS.get(m.planned, m.planned)}; the viewer hears: "
          + (m.heard.name if m.heard else "no sound of a cut") + ("" if m.speech else ", no speech"))
    todo = None
    for step, state, why, cmd in chain(e):
        print(f"  {step:<20} {SAYS[state]:<12} {why or ''}".rstrip())
        if todo is None and (state in ("stale", "failed") or state is None and step not in OPTIONAL):
            todo = cmd if step != "plan" or not m.conflict else m.conflict
    print(f"next: {todo}" if todo else "next: nothing is stale; the master is made from the render and the cover (master_audio.py)")


if __name__ == "__main__":
    main()
