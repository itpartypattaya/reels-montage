"""The visual plan's stage command: the plan and the brand become the props of the Remotion project. Part of visual_plan.py, with no command line
of its own: the other scripts take these names from visual_plan."""
import filecmp, os, re, sys
from pathlib import Path

from reels_common import (at_home, project_of, CORNER_BOX, FRAMED_RADIUS, FRAMED_SUB_GAP, SUB_BLOCK_H, UI_SAFE, copy_over, edit_dir, framed_at,
                          framed_source, framed_sub_area, inside, load_json, project_root, put_in_place, safe_slug, save_json, ui_safe, voice_mode, warn)
from vp_core import (END_CARD_S, editing_plan, finish_of, jround, load_plan, no_footage, own_name, plan_path)
from vp_camera import (camera_shots, subtitle_top, subtitles_in)
from vp_scenes import (hidden_windows, public_copy, rubric_span, scene_export, scene_keep_entries, span_frames)
from vp_callouts import (callout_context, callout_keep_entries, callout_path, callout_width)
from vp_validate import (cmd_validate)
from passport import brand_id, look_id, media_note, reel_mode, staged_parts


def refresh(src, dst):
    """A copy of src at dst, in one step, when it is not there or differs -> None: it was the same; else what to print.
    By content: a cut made again to the same length may have the same size, and a copied project the same times."""
    there = dst.exists()
    if there and dst.stat().st_size == src.stat().st_size and filecmp.cmp(src, dst, shallow=False):
        return None
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f"{dst.stem}.new{dst.suffix}")
    try:
        copy_over(src, tmp)
        if there:
            os.chmod(dst, 0o644)  # a read-only copy of an earlier version cannot be replaced on Windows
        put_in_place(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    return " (updated)" if there else ""


def copy_voice(e, rem, name):
    """The narration of a "scenes + voice" video -> public/<name>/voice.wav, where props.voice points."""
    m = reel_mode(e)
    src = m.track if m.cut == "narration" else e / "voice.wav"  # captions.json may name a file of another name
    if not src.is_file():
        sys.exit(f"no {src}: cut the narration first (cut.py edit/{e.name})")
    dst = inside(rem / "public", rem / "public" / name / "voice.wav", "voice copy")
    new = refresh(src, dst)
    if new is not None:
        print(f"voice: {src} -> public/{name}/voice.wav{new}")


def with_tone(brand, s):
    """The staged brand with the tone this video resolves to: a brand may keep another tone for a profile, and
    src/brands/<slug>.json carries the main one, so the render moved by rules the plan was not checked by (review
    2026-12-19)."""
    bt = s.get("brand_tone") or {}
    if not bt:
        return brand
    tone = {**(brand.get("tone") or {}), **{k: bt[k] for k in (brand.get("tone") or {}) if k in bt}}
    return {**brand, "tone": tone, **({"motion": bt["motion"]} if bt.get("motion") and brand.get("motion") else {})}


def series_marks(props, s, plan):
    """A series' marks over the video (reel.json, kept by a preset): the rubric label at the top (a string: the whole
    rough cut; {text, from, to}: those seconds) and the corner logo for the last N seconds (corner_last_s)."""
    r = s.get("rubric")
    D = float(plan["duration"])
    if span := rubric_span(s, D):
        props["rubric"] = {"text": str(r["text"] if isinstance(r, dict) else r).strip(), "from": span[0], "to": span[1]}
    n = s.get("corner_last_s")
    if props.get("corner") and isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0:
        props["cornerFrom"] = round(max(0.0, D - float(n)), 3)


def cmd_export(a):
    e = edit_dir(a.edit)
    if project_of(e) != project_root():  # run from elsewhere: the paths are the person's, the settings the reel's
        a.edit, a.remotion, a.props = str(e), str(Path(a.remotion).resolve()), str(Path(a.props).resolve()) if a.props else a.props
    with at_home(e):
        stage(a, e)


def owner_of(e, name, rem):
    """The folder of another video that goes under this name in the Remotion project, or None: the one staged there last, or, for a video
    that was renamed, a neighbor with the same name in its plan: which of them the files there are of is not known from here."""
    was = (load_json(rem / "src" / "plans" / f"{name}.json") or {}).get("edit")
    others = [(rem / was).resolve()] if was else []
    if name != e.name:
        others += [d for d in e.parent.iterdir() if plan_path(d).is_file() and plan_id(d) == name]
    return next((d for d in others if plan_path(d).is_file() and not os.path.samefile(d, e)), None)


def free_name(e, name, rem):
    """A name for this video that is not the one in question and that no plan has in the Remotion project."""
    new = re.sub(r"[^A-Za-z0-9_]+", "-", e.name).strip("-") or "video"
    n, base = 1, new
    while new == name or (rem / "src" / "plans" / f"{new}.json").is_file():
        n += 1
        new = f"{base}-{n}"
    return new


def name_of(a, e, plan, rem):
    """The name of this video in the Remotion project: public/<name>/, src/plans/<name>.json. Never one that another folder's video has
    there, unless --name gives it: a copy's rough cut went into the first video's render (review 2027-01-02)."""
    if a.name:
        return safe_slug(a.name, "--name", dots=True)
    name = str(plan["id"])
    ask = f"give this video a name there: --name {free_name(e, name, rem)}"
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name):
        sys.exit(f"nothing staged: {name!r} cannot be a folder's name in the Remotion project (Latin letters, digits, - and _): {ask}")
    other = owner_of(e, name, rem)
    if other:
        keep = f"; the one that is in the render now keeps its own with --name {name}" if name != e.name else ""
        sys.exit(f"nothing staged: {name} in the Remotion project is the video of {other.as_posix()} (this folder is a copy of it, or the other way "
                 f"round): {ask}{keep}")
    return name


def folder_from(rem, e):
    try:
        return Path(os.path.relpath(e, rem)).as_posix()
    except ValueError:  # another drive
        return e.as_posix()


def plan_id(d):
    try:
        return (load_json(plan_path(d)) or {}).get("id")
    except ValueError:  # another video's broken plan is no matter of this one
        return None


def stage(a, e):
    errs, _ = cmd_validate(a, quiet=True)
    if errs and not a.force:
        for m in errs:
            print("error: " + m)
        sys.exit("the plan has errors: fix them (or use --force)")
    other = reel_mode(e).conflict
    if other:  # not for --force: the props would take the sound or the picture of another cut
        sys.exit(f"nothing staged: {other}")
    if a.props and (load_json(plan_path(e)) or {}).get("format") != "scenes-only" and not load_json(e / "captions.json"):
        sys.exit(f"nothing staged: no {e / 'captions.json'}, and the render takes the video's length and words from it: run cut.py")
    plan = load_plan(e)  # after validate the settings snapshot is current
    fin, notes, kept = finish_of(a, plan)  # hook, corner logo, end: this run's flags, else the last stage's choice
    if notes:  # reviews 2026-10-18: a warning and a dropped card made the video 2.6 s shorter, and the next stage was silent
        sys.exit("nothing staged, the plan is unchanged: " + "; ".join(notes))
    end = fin["end"] or {}
    if len(end.get("lines") or []) > 2:  # the kit draws two: the third was in the plan and not in the video
        sys.exit(f"nothing staged: the end card has {len(end['lines'])} lines, the kit draws 2: --card \"line 1\" \"line 2\"")
    if kept:
        print(f"kept from {'the last stage' if plan.get('finish') else 'the series preset'}: {', '.join(kept)} "
              f"(--no-hook, --no-corner, --no-end take them off)")
    rem = Path(a.remotion).resolve()
    if not (rem / "package.json").is_file() or not (rem / "src").is_dir():
        sys.exit(f"not a Remotion project (no package.json or src/): {rem}; nothing staged")
    if a.props:  # the props carry the brand: asked for before anything is written
        if not plan.get("brand"):
            sys.exit(f"nothing staged: the video has no brand, and the props take its colors and fonts. Pick one: brand.py list, then brand.py "
                     f"use <slug> --edit edit/{e.name} (a new one: brand.py new --name … --colors …)")
        brand = load_json(rem / "src" / "brands" / f"{safe_slug(plan['brand'], 'the plan brand')}.json")
        if not brand:
            sys.exit(f"nothing staged: no src/brands/{plan['brand']}.json: run brand.py stage {plan['brand']} --remotion {a.remotion}")
        made_from = brand.pop("made_from", None)  # the profile the Remotion project's copy was made from
        if made_from and brand_id(plan["brand"], project_of(e)) not in (None, made_from):
            sys.exit(f"nothing staged: the brand {plan['brand']} changed after it was put into the Remotion project, and the props take that "
                     f"copy: run brand.py stage {plan['brand']} --remotion {a.remotion}, then this stage again")
    name = name_of(a, e, plan, rem)
    if name != plan["id"] and owner_of(e, plan["id"], rem):  # a copy named with --name once: its own from now on, the code of its scenes too
        with editing_plan(e) as p2:
            own_name(p2, name)
        own_name(plan, name)
    pub = inside(rem / "public", rem / "public" / name / "inserts", "inserts folder")
    out, skipped, taken = [], [], {}
    for i in plan["inserts"]:
        if i["kind"] in ("scene", "callout"):  # scenes and callouts: separate lists below
            continue
        if i["status"] != "ready":
            skipped.append(f"{i['id']} ({i['status']}) -> {i.get('fallback') or 'main footage'}")
            continue
        src = e / i["file"]
        there = public_copy(e, src, pub, taken, i["id"])
        out.append({"id": i["id"], "kind": i["kind"], "mode": i["mode"], "file": f"{name}/inserts/{there}",
                    "media": "image" if src.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") else "video",
                    "start": i["start"], "dur": i["dur"], "src_in": i.get("src_in", 0.0),
                    "transition_in": i["transition_in"], "transition_out": i["transition_out"],
                    "position": i.get("position"), "audio": i.get("audio", False), "plate": i.get("plate", False),
                    "box": i.get("box")})
    s = plan["settings"]
    cap = load_json(e / "captions.json", {})
    scenes, cover, hide, sk = [], None, [], []
    for i in plan["inserts"]:
        if i["kind"] != "scene":
            continue
        if i["status"] != "ready":
            sk.append(f"{i['id']} ({i['status']})")
            continue
        sp = scene_export(i, e, pub, name, plan, cap, s, taken)
        if i.get("type") == "cover":
            cover = cover or sp
            continue
        scenes.append(sp)
        if sp.get("hide_subtitles"):
            f0 = jround(sp["start"] * 30)  # the frames the kit plays it on (kit/series.ts sceneFrames), no frame more
            hide.append([f0 / 30, (f0 + span_frames(sp["start"], sp["dur"], 30)) / 30])
    callouts = []  # drawn by the kit's CalloutLayer from their fields (references/callouts.md)
    cctx = callout_context(e, plan)
    for i in plan["inserts"]:
        if i["kind"] != "callout":
            continue
        if i["status"] != "ready":
            sk.append(f"{i['id']} ({i['status']})")
            continue
        lines = (i.get("text") or {}).get("lines") or []
        callouts.append({"id": i["id"], "variant": i["variant"], "start": i["start"], "dur": i["dur"], "anchor": i["anchor"],
                         "path": callout_path(i, cctx) or None, "to": i.get("to"), "radius": i.get("radius"),
                         "side": i["side"], "below": bool(i.get("below")), "lines": lines,
                         "w": i.get("w") or callout_width(lines, i["variant"]), "tone": i.get("tone")})
    hide = sorted(hide + hidden_windows(plan))  # hide-subs: per-video compositions (a presenter, an accent title)
    # presenter layers (keep-clear --matte): the WebM goes next to the rough cut, where Presenter's src points
    # (matte.py place: "<id>/<name>.webm"); before, it was copied by hand
    for k in plan.get("keep_clear", []):
        if not k.get("matte"):
            continue
        m_src = e / "matte" / f"{safe_slug(k['matte'], 'keep_clear matte', dots=True)}.webm"
        m_dst = inside(rem / "public", rem / "public" / name / m_src.name, "matte copy")
        if not m_src.exists():
            warn(f"keep_clear '{k.get('what')}': no {m_src} (matte.py cut): the presenter has no figure to show")
            continue
        new = refresh(m_src, m_dst)
        if new is not None:
            print(f"matte: {m_src.name} -> public/{name}/{m_src.name}{new}")
    # the plan's keep_clear: overlay/split/window scenes (a box on screen); validate (memes, windows) and faces.py audit see them
    # and the labels of ready callouts, per 0.25 s on screen
    entries = scene_keep_entries(plan) + callout_keep_entries(e, plan)
    if entries or any(k.get("scene") or k.get("callout") for k in plan.get("keep_clear", [])):
        with editing_plan(e) as p2:
            old = [k for k in p2.get("keep_clear", []) if not (k.get("scene") or k.get("callout"))]
            sc_k, co_k = scene_keep_entries(p2), callout_keep_entries(e, p2)
            new = old + sc_k + co_k
            if new != p2.get("keep_clear", []):
                p2["keep_clear"] = new
                print(f"keep_clear: {len(sc_k)} overlay/split/window scene(s), {len({k['callout'] for k in co_k})} "
                      f"callout label(s) (for faces.py audit)")
    # written last: it also says "this video was staged" to the next run (vp_core.finish_of). A first stage that stopped
    # on a missing brand left it behind, and the next one refused as "staged by an older version" (review 2026-12-19)
    plan_doc = (rem / "src" / "plans" / f"{name}.json", {"id": name, "edit": folder_from(rem, e), "duration": plan["duration"], "inserts": out,
                                                     **({"scenes": scenes} if scenes else {})})
    told = (f"src/plans/{name}.json: {len(out)} insert(s) go into the render" + (f"; no insert (fallback): {'; '.join(skipped)}" if skipped else "")
          + (f"; {len(scenes)} scene(s)" if scenes or any(x.startswith("c") for x in sk) else "")
          + (f"; {len(callouts)} callout(s)" if callouts else "") + (f" (not ready: {', '.join(sk)})" if sk else "")
          + ("; the cover: props.cover" if cover else ""))
    if not a.props:
        save_json(*plan_doc)
        print(told)
    if a.props:
        # props of the universal template composition: rough cut, subtitles, brand, inserts;
        # `npx remotion render <Template> ... --props=<file>`
        only = no_footage(plan)  # no rough cut on screen: "scenes only", "scenes + voice"
        voice = plan.get("format") == "scenes-voice"  # the narration (voice.wav) is the sound, its words the subtitles
        vid, src_v = rem / "public" / name / "video.mp4", e / "final.mp4"
        if not only and not src_v.exists():
            sys.exit(f"no {src_v}: the rough cut is not built")
        if not only and media_note(e):  # validate ran quietly
            warn(media_note(e))
        if not only and not cover:
            from vp_defects import COVER_AT, cover_on_strangers, stranger_spans
            x = cover_on_strangers(stranger_spans(e, cap, s)[0], COVER_AT)
            if x:
                warn(f"a cover drawn by ReelCover takes the rough cut's frame at {COVER_AT:g} s, where {x[0]} shows people who "
                     f"may not be shown: take the cover from the render (poster.py pick), or give ReelCover a frameAt")
        new = None if only else refresh(src_v, vid)
        if new is not None:
            print(f"video: {src_v} -> public/{name}/video.mp4{new}")
        if voice:
            copy_voice(e, rem, name)
        lang = plan["settings"].get("subtitles_lang") if not a.lang else None if a.lang == "none" else a.lang
        silent = plan.get("format") == "silent"  # a no-speech reel: its text is in the scenes, there are no subtitles
        subs_cap = None if (only and not voice) or silent or not lang else subtitles_in(e, lang)
        # the speech words stay in captions (scenes land on them, the render length is its duration); a translation
        # goes only to the subtitles
        props = {"video": "" if only else f"{name}/video.mp4",
                 "captions": {"duration": plan["duration"], "segments": [], "words": []} if only and not voice
                 else load_json(e / "captions.json"),
                 **({"voice": f"{name}/voice.wav"} if voice else {}),
                 **({"subtitleCaptions": subs_cap} if subs_cap else {}),
                 "brand": with_tone(brand, s), "inserts": out,
                 "subtitles": a.subtitles or plan["settings"].get("subtitles") or brand.get("subtitles_default") or "accent",
                 "style": plan["settings"].get("style") or brand.get("style_default"),  # the current style from reel.json
                 "hideSubtitles": hide, "drift": True,
                 "hook": {"text": fin["hook"], "until": 2.4} if fin["hook"] else None, "corner": fin["corner"],
                 "endCard": {"line1": end["lines"][0], "line2": end["lines"][1] if len(end["lines"]) > 1 else None,
                             "seconds": END_CARD_S} if end.get("kind") == "card" else
                 {"line2": brand.get("tagline"), "seconds": END_CARD_S} if end.get("kind") == "sting" else None}
        cam = [] if only else camera_shots(e, plan, cap)
        if cam:
            props["camera"], props["drift"] = cam, False
            print(f"camera: {len(cam)} shot(s) from camera.json")
        import faces as fc
        top, band = subtitle_top(e, s, cam, quiet=silent)  # no subtitles in a no-speech reel: nothing to warn about
        fr = None if only else framed_at(e)
        if fr:
            # the framed format: ReelKit draws the window, the label and the video inside it (props.framed); the
            # field is the style's (brand.looks[style].field), else the primary color, as the kit's own field
            src = framed_source(e)
            if not src:
                sys.exit("format framed: the rough cut's size is unknown (no faces.json in source geometry, final.mp4 "
                         "unreadable): run faces.py scan, or rebuild final.mp4")
            look = ((brand.get("looks") or {}).get(str(props["style"] or "").lower()) or {})
            # a window over the whole screen is the 9:16 crop of the horizontal source: no rounded corners (the field
            # would show in the screen's corners)
            full = [int(v) for v in fr["window"]] == [0, 0, 1080, 1920]
            props["framed"] = {"window": fr["window"], "label": fr["label"], "source": list(src),
                               "radius": 0 if full else FRAMED_RADIUS,
                               "field": look.get("field") or (brand.get("colors") or {}).get("primary"),
                               **({"subtitles": "below"} if fr["subtitles_at"] == "below" else {})}
            print(f"framed: window {fr['window']}, source {src[0]}x{src[1]}"
                  + (f", label “{fr['label']}”" if fr["label"] else ", no label") + f", field {props['framed']['field']}"
                  + (", subtitles below the window" if fr["subtitles_at"] == "below" else ""))
        props["subtitlesTop"] = top
        if props["subtitles"] not in ("accent", "plate", "typewriter", "none"):
            mode = {"v2": "plate", "bar": "plate", "typewriter": "typewriter", "print": "typewriter"}.get(str(props["subtitles"]).lower())
            if not mode:
                warn(f"subtitles '{props['subtitles']}': the kit draws accent, plate and typewriter; accent is used")
            props["subtitles"] = mode or "accent"
        if (not only or voice) and not silent:  # faces.py audit checks the render against the band it really has
            # the kit draws at most two lines (Subtitles.tsx): the band is the mode's two-line block from the top, above
            # the UI (T4: the band said 1250-1430 while a three-line phrase reached 1455)
            h = SUB_BLOCK_H.get(props["subtitles"], band[1] - band[0])
            low = fc.H - UI_SAFE["bottom"]  # the kit's own geometry: its subtitles do not move with a project's zone
            if fr:  # the subtitle block stays inside the window's text area (the kit lifts it the same way), or with
                # subtitles_at below right under the window, on the field (the chin is above it, inside the window)
                a0, a1 = framed_sub_area(fr)[1], framed_sub_area(fr)[3]
                low = min(low, a1)
                top = a0 if fr["subtitles_at"] == "below" else max(a0, min(top, a1 - h))
                props["subtitlesTop"] = top
                if fr["subtitles_at"] == "below" and props["subtitles"] == "typewriter":
                    from brand import contrast
                    ink = ((brand.get("colors") or {}).get("speakers") or [None])[0] or (brand.get("colors") or {}).get("text_on_primary") or "#FFFFFF"
                    field = props["framed"]["field"]
                    try:
                        ratio = contrast(ink, field) if field else None
                    except (ValueError, TypeError):
                        ratio = None
                    if ratio is not None and ratio < 4.5:
                        warn(f"subtitles below the window: the typewriter text {ink} on the field {field} is {ratio:.1f}:1 "
                             f"(4.5 needed): pick a darker field (brand.looks.<style>.field) or the plate mode")
            z = (s.get("profile_rules") or {}).get("safe_zone")
            if z and fin["corner"] and not fr:  # the corner logo inside the ad's zone (the kit's default top is 236)
                props["cornerTop"] = max(CORNER_BOX[1], z[1])
            below = bool(fr) and fr["subtitles_at"] == "below"
            if z and top + h > z[3] and below:  # never lifted into the window (Codex review): the window moves up
                warn(f"subtitles below the window: the block ends at y {top + h}, past the ad safe zone of profile "
                     f"{s['profile_rules']['id']} (y {z[3]}), and lifting it would put it over the picture: end the "
                     f"window at y <= {z[3] - h - FRAMED_SUB_GAP} (reelcfg.py save edit/<id> --set window=[...]), or "
                     f"keep the subtitles inside the window")
            elif z and top + h > z[3]:  # a paid ad: the platform's caption and button cover y > the safe zone's bottom
                lifted = max(z[1], z[3] - h)
                print(f"subtitles: lifted from y {top} to {lifted} for profile {s['profile_rules']['id']} (the ad safe "
                      f"zone ends at y {z[3]}); check the chin on the render: faces.py audit")
                top = lifted
                props["subtitlesTop"] = top
            zone = ui_safe()  # a project's taller app UI (meme_layout.safe.bottom): the block is lifted above it, the
            # kit itself only keeps its subtitles above its own 420 px (review 2026-11-17 #14)
            if fc.H - zone["bottom"] < low and not below:
                low = fc.H - zone["bottom"]
                if top + h > low:
                    lifted = max(zone["top"], low - h)
                    print(f"subtitles: lifted from y {top} to {lifted}: the project's UI zone starts at y {low} "
                          f"(meme_layout.safe.bottom); check the chin on the render: faces.py audit")
                    top = lifted
                    props["subtitlesTop"] = top
            with editing_plan(e) as p2:
                p2["subtitles_band"] = [top, min(low, top + h)]
                p2.pop("subtitles_off", None)
                if props["subtitles"] == "none":  # for faces.py audit
                    p2["subtitles_off"] = True
        if s.get("subtitles_shade") is not None:
            props["subtitlesShade"] = float(s["subtitles_shade"])
        props["callouts"] = callouts  # callouts (kit/Callout.tsx); an older template ignores this prop
        props["scenes"] = scenes  # designed scenes (the scene kit, SceneSpec); an older template ignores this prop
        if scenes and ui_safe()["bottom"] > UI_SAFE["bottom"]:
            warn(f"the kit lays out its scenes above y {1920 - UI_SAFE['bottom']} (its own UI zone); this project's starts "
                 f"at y {1920 - ui_safe()['bottom']} (meme_layout.safe.bottom): check the scenes' lower lines on the frames, "
                 f"or give a scene a --box above it")
        props["sceneTone"] = s.get("scene_tone") or (s.get("brand_tone") or {}).get("scene_tone")
        if cover:
            props["cover"] = cover  # the cover is a separate still composition, not in the video's timeline
        if only and not voice:
            props["subtitles"], props["drift"] = "none", False
        elif silent:  # the format for the kit by name (kit/series.ts), never guessed from the video; no subtitles
            props["format"], props["subtitles"] = "silent", "none"
        elif voice:
            props["drift"] = False
        if voice_mode(s) != "on_camera":  # the kit keeps the subtitles over full scenes (off_camera); absent: on camera
            props["voiceMode"] = voice_mode(s)
        series_marks(props, s, plan)
        if scenes:
            print(f"scenes: {len(scenes)} in props.scenes; subtitles hidden in {len(hide)} window(s)")
        if plan.get("mascot"):  # the brand mascot: props.mascot, its box kept clear (references/mascot.md)
            from mascot_plan import stage_into
            stage_into(e, props, brand, rem)
        # what it was made from, what came out, and what only this command said (the advice to stage again repeats it)
        props["staged"] = {**staged_parts(e, lang), "brand": made_from, "look": look_id(props),
                           "finish": fin, "asked": {"name": name, **{k: v for k, v in (("lang", a.lang), ("subtitles", a.subtitles)) if v}}}
        save_json(Path(a.props), props)
        save_json(*plan_doc)
        print(told)
        from brand import kit_gaps
        for m in kit_gaps(brand, props["style"], rem):  # validate ran quietly
            warn(m)
        print(f"template props: {a.props}")
    else:  # an agent ran stage without --props and read the plans line as "done": no props, no render
        print(f"no --props: the template props (rough cut, subtitles, brand, scenes) are NOT written, the ReelKit render "
              f"needs them: add --props {(e / 'reelkit-props.json').as_posix()}")
    # what follows the cut, recorded once the stage is through (during it end_tail() reads --sting/--card): validate
    # counts "the last 2 s" from the whole video's end. Codex review: written before the Remotion project check, a
    # failed stage left an end card that the next validate counted
    # The full choice goes into "finish" (the next stage keeps it, finish_of); the markers are what validate and the
    # profile's items read (end_tail, end_now, profile_issues)
    with editing_plan(e) as p2:
        if name == e.name:  # named with --name once: its own from now on
            p2["id"] = name
        if plan.get("format") == "silent" and not p2.get("script_blocks"):  # a plan of a version before 1.46: from here on an
            from vp_script import block_ids, load_script  # edit of script.json is seen; an existing record is init's alone
            p2["script_blocks"] = block_ids(load_script(e))
        p2["finish"] = fin
        for k, on in (("corner", fin["corner"]), ("hook", bool(fin["hook"]))):
            if on:
                p2[k] = True
            else:
                p2.pop(k, None)
        if end:
            p2["end_card"] = {"kind": end["kind"], "seconds": END_CARD_S}
        else:
            p2.pop("end_card", None)
