"""The visual plan's picture defects (defects.py -> faces_defects.json): which inserts cover them, and accept. Part of visual_plan.py, with no command line
of its own: the other scripts take these names from visual_plan."""
import sys
from pathlib import Path

from passport import measured_note
from reels_common import (edit_dir, load_json)
from vp_core import (editing_plan, ensure_plan, fmt_t, jround)
from vp_scenes import (layout_frames, scene_timeline, scene_tone, span_frames)


# Picture defects (defects.py -> faces_defects.json): a stretch where the sound is good and the picture is not. An insert
# that covers one says so (`add … --covers d03`); only a full scene, a replacing B-roll (a code scene is one) or a
# cutaway meme takes the face off screen: overlay, split, panel and window leave it there. The insert has to be on
# screen from COVER_PAD before the defect to COVER_PAD after it, its entrance finished by then and its exit not yet
# begun (a fade or a slide shows the defect through it), and ready (stage takes only ready inserts); inserts back to
# back, with no frame between them, hide it together; a defect left on purpose is accepted with a reason (`accept`), for
# that stretch only. references/inserts.md, "Covering a bad stretch".
COVER_PAD = 0.25
INSERT_IN = {"whip": 5, "slide": 8, "fade": 7}  # frames of an insert's entrance, and of its exit (kit/Inserts.tsx look())


def load_defects(e):
    """faces_defects.json -> (defects, a warning or None)."""
    path = Path(e) / "faces_defects.json"
    data = load_json(path)
    if not data:
        return [], None
    return data.get("defects") or [], measured_note(e, path.name)


def hides_face(i):
    k, m = i.get("kind"), i.get("mode")
    return (k == "scene" and m == "full" and i.get("type") != "cover") or (k == "broll" and m == "replace") \
        or (k == "meme" and m == "cutaway")


def moves(i, s, doc, cap, fps=30):
    """(frames of an insert's entrance, frames of its exit): 0 for a cut; a scene's layout change, an insert's fade or slide."""
    if i.get("kind") == "scene":
        tones = {k: v for k, v in (doc.get("scene_tones") or {}).items() if not k.startswith("_")}
        T = tones.get(scene_tone(i, s)) or tones.get("calm") or {"in": 14, "out": 9}
        tl = scene_timeline(i, T, i.get("mode"), fps, (cap or {}).get("words") or [])
        fin, fout = layout_frames(tl["tin"], T, "in"), layout_frames(tl["tout"], T, "out")
    else:
        fin = INSERT_IN.get(i.get("transition_in") or "cut", 0)
        fout = INSERT_IN.get(i.get("transition_out") or "cut", 0)
    return fin, fout


def hidden_span(i, s, doc, cap, fps=30):
    """(from, to): the seconds the insert really hides what is under it: after its entrance and before its exit starts
    (review: a slide out began during the defect while the full length counted)."""
    fin, fout = moves(i, s, doc, cap, fps)
    return i["start"] + fin / fps, i["start"] + i["dur"] - fout / fps


def hidden_stretches(inserts, s, doc, cap, fps=30):
    """[(from, to, [(insert, from, to)])]: the seconds these inserts hide what is under them, joined where the next one
    starts by the frame the one before ends on: two full scenes back to back hide a stretch that neither hides alone.
    The frames are counted as the kit counts them: the start is rounded first, then the entrance is added; the other way
    round, people under a fade were one frame on screen (review 2026-12-23)."""
    out, last = [], 0  # last: the first frame after what is hidden so far
    spans = [(*hidden_span(i, s, doc, cap, fps), i) for i in inserts if hides_face(i)]
    for on, off, i in sorted(spans, key=lambda x: x[0]):
        (fin, fout), f0 = moves(i, s, doc, cap, fps), jround(i["start"] * fps)
        f_on, f_off = f0 + fin, f0 + span_frames(i["start"], i["dur"], fps) - fout
        if on >= off or f_on >= f_off:  # its entrance and exit take all of it
            continue
        if out and f_on <= last:
            out[-1] = (out[-1][0], max(out[-1][1], off), out[-1][2] + [(i, on, off)])
            last = max(last, f_off)
        else:
            out.append((on, off, [(i, on, off)]))
            last = f_off
    return out


def hidden_by(stretches, a, b):
    """The inserts of hidden_stretches that together hide a..b, [] when some of it shows."""
    return next(([i for i, x, y in parts if x < b and y > a] for on, off, parts in stretches
                 if on <= a + 1e-6 and off >= b - 1e-6), [])


def names(inserts):
    return " and ".join(i["id"] for i in inserts)


def recording_of(d, cap):
    """The mark of the recording a defect was measured on (captions.json -> media.sources), or None."""
    return (((cap or {}).get("media") or {}).get("sources") or {}).get(d.get("source"))


def same_defect(acc, d, cap):
    """An acceptance holds only for the stretch it was given for: after a re-cut the defect can be somewhere else, over
    other words (review). And for its recording: the same second of another take was never looked at (review 2027-01-02)."""
    now = recording_of(d, cap)
    if acc.get("recording") and now and acc["recording"] != now:
        return False
    return acc.get("kind") == d["kind"] and abs(acc.get("start", -9) - d["start"]) <= 0.15 \
        and abs(acc.get("end", -9) - d["end"]) <= 0.15


def defect_issues(e, plan, s, doc, cap):
    """-> (errors, warnings, {defect id: how it is handled}) for the picture defects of edit/<id>. A ready insert covers
    a defect (stage takes only ready ones); a planned one marked --covers is checked now and counts once it is ready."""
    defects, stale = load_defects(e)
    errs, warns, state = [], ([stale] if stale else []), {}
    if not defects:
        return errs, warns, state
    by_id = {d["id"]: d for d in defects}
    acc = plan.get("accepted_defects") or {}
    live = [i for i in plan.get("inserts", []) if i.get("status") != "skipped"]
    planned = {}
    hidden = hidden_stretches(live, s, doc, cap)
    hidden_now = hidden_stretches([i for i in live if i.get("status") == "ready"], s, doc, cap)
    D = float(plan.get("duration") or (cap or {}).get("duration") or 1e9)
    pad = lambda d: (max(0.0, d["start"] - COVER_PAD), min(D, d["end"] + COVER_PAD))  # the margin stops at the video's ends
    for i in live:
        for did in i.get("covers") or []:
            d = by_id.get(did)
            if not d:
                errs.append(f"{i['id']}: covers {did}, which faces_defects.json does not have")
                continue
            a, b = pad(d)
            if not hides_face(i):
                errs.append(f"{i['id']}: covers {did} ({d['kind']} {fmt_t(d['start'])}-{fmt_t(d['end'])}), but "
                            f"{i['kind']} {i.get('mode')} leaves the face on screen: a full scene, a replacing B-roll or "
                            f"a code scene, or a cutaway meme hides it")
                continue
            by = hidden_by(hidden, a, b)
            if i not in by:
                on, off = hidden_span(i, s, doc, cap)
                why = []
                if on > i["start"] + 1e-6:
                    why.append(f"its {i.get('transition_in')} entrance shows the defect through it: enter by a cut")
                if off < i["start"] + i["dur"] - 1e-6:
                    why.append(f"its {i.get('transition_out')} exit starts before that: leave by a cut or later")
                errs.append(f"{i['id']}: covers {did} ({fmt_t(d['start'])}-{fmt_t(d['end'])}) from {fmt_t(on)} to "
                            f"{fmt_t(off)}: it must hide the face {COVER_PAD} s before and after "
                            f"({fmt_t(a)}-{fmt_t(b)})" + ("; " + "; ".join(why) if why else ""))
                continue
            now = hidden_by(hidden_now, a, b)
            if now:
                state[did] = f"covered by {names(now)}"
            else:
                planned.setdefault(did, names(by))
    for d in defects:
        if d["id"] in state:
            continue
        ac = acc.get(d["id"])
        if ac and same_defect(ac, d, cap):
            state[d["id"]] = f"accepted: {ac.get('why', '')}"
            continue
        by = hidden_by(hidden_now, *pad(d))
        if by:  # ready inserts already hide it, without saying so
            state[d["id"]] = f"covered by {names(by)}"
            continue
        if d["id"] in planned:
            state[d["id"]] = f"to be covered by {planned[d['id']]} (not ready yet)"
            warns.append(f"{d['id']}: {d['kind']} {fmt_t(d['start'])}-{fmt_t(d['end'])}: {planned[d['id']]} will cover it "
                         f"once it is ready (until then the stage leaves the defect on screen)")
            continue
        state[d["id"]] = "open"
        if ac:
            warns.append(f"{d['id']}: the acceptance was given for another stretch ({ac.get('kind')} "
                         f"{fmt_t(ac.get('start', 0))}-{fmt_t(ac.get('end', 0))}; it moved or is another "
                         f"one): look at this one and accept it again or cover it")
        warns.append(f"{d['id']}: {d['kind']} {fmt_t(d['start'])}-{fmt_t(d['end'])} ({d.get('detail', '')})"
                     + (f" under «{d['words'][:40]}»" if d.get("words") else "")
                     + f": cover it (add … --covers {d['id']}: a full or code scene, a replacing B-roll or a cutaway, "
                       f"entering and leaving by a cut) or accept it (visual_plan.py accept {Path(e).name} {d['id']} --why …)")
    return errs, warns, state


def cmd_accept(a):
    e = edit_dir(a.edit)
    ensure_plan(e)  # a plain edit has no init (SKILL.md step 7a)
    defects, _ = load_defects(e)
    by_id = {d["id"]: d for d in defects}
    cap = load_json(e / "captions.json", {})
    with editing_plan(e) as plan:
        acc = plan.setdefault("accepted_defects", {})
        for did in a.ids:
            if a.remove:
                acc.pop(did, None)
                print(f"{did}: no longer accepted")
                continue
            d = by_id.get(did)
            if not d:
                sys.exit(f"{did}: not in {e / 'faces_defects.json'} (defects.py {e.name})")
            if not (a.why or "").strip():
                sys.exit("--why: say why it stays (a natural glance, a gesture, the only take)")
            of = recording_of(d, cap)
            acc[did] = {"why": a.why.strip(), "kind": d["kind"], "start": d["start"], "end": d["end"], **({"recording": of} if of else {})}
            print(f"{did}: {d['kind']} {fmt_t(d['start'])}-{fmt_t(d['end'])} accepted: {a.why.strip()}")


# Strangers in a picture source (references/no-speaker.md): people who did not agree to be filmed (a pool, a street).
# For every source shown as the main picture (a voice-over shot, purpose "picture") the person says once, in cut.json,
# whether strangers are in it: sources.<name>.strangers = [] (none), [[from, to], ...] (source seconds where they are)
# or "ok" (they may be shown). A marked stretch is on screen wherever a shot shows those source seconds; an opaque
# insert (a full scene, a replacing B-roll, a cutaway meme: hides_face) must hide it from COVER_PAD before to COVER_PAD
# after, entering and leaving by then. Not answered, or not hidden: an error, the video is not released. A face
# detector only suggests candidates for the marks; the marks are the person's.
def stranger_marks(marks):
    """cut.json -> sources.<name>.strangers as [(from, to)]: [] for none or "ok". None: not an answer (a reversed pair
    matched no shot and false or "" read as "none", so people nobody agreed to show went into the video: review 2026-12-19)."""
    if marks == "ok":
        return []
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    if not isinstance(marks, list) or not all(isinstance(m, list) and len(m) == 2 and num(m[0]) and num(m[1]) and 0 <= m[0] < m[1]
                                              for m in marks):
        return None
    return [tuple(m) for m in marks]


COVER_AT = 1.0  # the second of the rough cut under ReelCover without frameAt (ReelKit.tsx)


def stranger_spans(e, cap, s):
    """-> ([(source, from, to, shot's start, shot's end)] where marked strangers are on screen in the rough cut, [error])."""
    from pic_track import purposes, to_out
    from reels_common import voice_mode
    cut = load_json(Path(e) / "cut.json", {}) or {}
    srcs = cut.get("sources") or {}
    shots = {g["i"]: g for g in (cap or {}).get("shots") or []}
    if not shots:
        return [], []
    spans = purposes(cap, voice_mode(s))
    shown = [g for g in sorted(shots.values(), key=lambda x: x["out_start"])
             if g.get("kind") in ("video", "photo") and any(abs(a - g["out_start"]) < 1e-6 and p == "picture"
                                                            for a, _, p in spans)]
    out, errs, asked = [], [], set()
    for g in shown:
        name = g.get("source")
        sv = srcs.get(name)
        marks = sv.get("strangers") if isinstance(sv, dict) else None
        if marks is None:
            if name not in asked:
                asked.add(name)
                errs.append(f"strangers: say whether people who may not be shown are in the picture source {name!r}: "
                            f"cut.json sources.{name}.strangers = [] (none), [[from, to], ...] (its seconds where they "
                            f"are: they get hidden under a full scene) or \"ok\" (they may be shown)")
            continue
        pairs = stranger_marks(marks)
        if pairs is None:
            if name not in asked:
                asked.add(name)
                errs.append(f"strangers: cut.json sources.{name}.strangers is {marks!r}: write [] (none), [[from, to], ...] "
                            f"(its seconds, from before to) or \"ok\" (they may be shown)")
            continue
        for a, b in pairs:
            w = (g["out_start"], g["out_start"] + g["out_dur"]) if g["kind"] == "photo" else to_out(g, a, b)
            if w:
                out.append((name, a, b, *w))
    return out, errs


def cover_on_strangers(spans, at):
    """The stretch of strangers under second `at`, where a cover takes the rough cut's own frame: no scene hides them there."""
    return next((x for x in spans if x[3] - COVER_PAD <= at <= x[4] + COVER_PAD), None)


def stranger_issues(e, plan, s, doc, cap):
    """-> [error] for the strangers of the picture sources of edit/<id>."""
    spans, errs = stranger_spans(e, cap, s)
    D = float(plan.get("duration") or (cap or {}).get("duration") or 1e9)
    live = [i for i in plan.get("inserts", []) if i.get("status") != "skipped"]
    hidden = hidden_stretches(live, s, doc, cap)
    hidden_now = hidden_stretches([i for i in live if i.get("status") == "ready"], s, doc, cap)
    for name, a, b, w0, w1 in spans:
        p0, p1 = max(0.0, w0 - COVER_PAD), min(D, w1 + COVER_PAD)
        if hidden_by(hidden_now, p0, p1):
            continue
        by = hidden_by(hidden, p0, p1)
        errs.append(f"strangers: {name} {float(a):.2f}-{float(b):.2f} s is on screen at {w0:.2f}-{w1:.2f} s: hide it "
                    f"under a full scene (or a replacing B-roll, a cutaway) from {p0:.2f} to {p1:.2f} s, entering "
                    f"and leaving by a cut" + (f" ({names(by)} covers it once it is ready)" if by else "")
                    + "; or cut that stretch out of the shot")
    # the cover (ReelCover) is drawn on the rough cut's own frame: the scene that hides them in the video is not there
    for i in plan.get("inserts", []):
        if i.get("type") == "cover" and i.get("status") != "skipped":
            at = float(i["frame_at"]) if i.get("frame_at") is not None else COVER_AT
            x = cover_on_strangers(spans, at)
            if x:
                errs.append(f"strangers: the cover {i['id']} is the rough cut's frame at {at:.2f} s, and {x[0]} shows them at "
                            f"{x[3]:.2f}-{x[4]:.2f} s: another second (--frame-at), or take the cover from the render "
                            f"(poster.py pick)")
    return errs
