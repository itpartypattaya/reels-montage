"""What a review of the reel's passport found (2026-12-20). Each test is a thing that happens to a person: a second language
version, a replaced file, a command run from another folder, a file held open by another program."""
import json
import os
import shlex
import sys
import time

import pytest

from conftest import ffmpeg, make_video, needs_ffmpeg, run_script, write_json
from test_longform import cards, check, series  # noqa: F401 (series is a fixture)
from test_passport import BOTH, cut_again, read, reel, rendered, rough, staged_reel


def passport(project):
    return run_script("passport.py", "edit/4821", cwd=project).stdout


def next_of(project):
    return next(x for x in passport(project).splitlines() if x.startswith("next: "))


def settings(project, **kw):
    for k, v in kw.items():
        run_script("reelcfg.py", "save", "edit/4821", "--set", f"{k}={json.dumps(v) if not isinstance(v, str) else v}", cwd=project)


def add_insert(e, **fields):
    plan = read(e / "visual_plan.json")
    plan["inserts"].append({"id": "b01", "kind": "broll", "mode": "replace", "status": "ready", "start": 6.0, "dur": 2.0, "what": "a desk",
                            "why": "shows it", "source": "project", "transition_in": "cut", "transition_out": "cut", **fields})
    write_json(e / "visual_plan.json", plan)


# --- 1, 8, 9: a version in another language --------------------------------------------------------------------------------

def german(project, where="props-de.json"):
    """The reel with a German version of its own beside the main one -> (e, rem, stage, the German props)."""
    import subs
    e, rem, stage = staged_reel(project)
    cap = read(e / "captions.json")
    write_json(subs.subs_file(e, "de"), {"lang": "de", "phrases": [{"id": "p01", "src": "Hello", "text": "Hallo"}]})
    write_json(e / "captions-de.json", {"captions": subs.fingerprint(cap), "translation": subs.translation_id(read(subs.subs_file(e, "de"))),
                                        "duration": cap["duration"], "segments": [], "words": [{"text": "Hallo", "start": 0, "end": 1}]})
    settings(project, subtitles_lang="de")
    de = e / where
    de.parent.mkdir(exist_ok=True)
    r = stage("--name", "4821-de", props=de)
    assert r.returncode == 0, r.stdout + r.stderr
    settings(project, subtitles_lang=None)
    return e, rem, stage, de


def advice(note, rem):
    """The last command of a message, as a person would paste it -> its arguments."""
    cmd = note[note.index("visual_plan.py stage"):].split(". To render")[0]
    return [str(rem) if x == "<project>" else x for x in shlex.split(cmd)][1:]


def test_the_advised_command_renews_the_german_version_as_german(project):
    from passport import stale_note
    e, rem, stage, de = german(project, "other versions/props-de.json")
    write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]})
    r = run_script("visual_plan.py", *advice(stale_note(e, de), rem), cwd=project, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    props = read(de)
    assert props["video"] == "4821-de/video.mp4" and props["subtitleCaptions"]["words"][0]["text"] == "Hallo"
    assert stale_note(e, de) is None
    assert stage().returncode == 0 and "subtitleCaptions" not in read(e / "reelkit-props.json")  # the main one as it was


def test_the_advised_command_keeps_the_subtitle_kind_asked_for(project):
    from passport import stale_note
    e, rem, stage = staged_reel(project)
    assert stage("--subtitles", "typewriter").returncode == 0
    write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]})
    run_script("visual_plan.py", *advice(stale_note(e, e / "reelkit-props.json"), rem), cwd=project)
    assert read(e / "reelkit-props.json")["subtitles"] == "typewriter"


def test_a_render_is_judged_by_the_props_it_was_made_from(project, monkeypatch):
    from passport import render_state
    e, rem, stage, de = german(project)
    go = rendered(project, monkeypatch)
    settings(project, subtitles_lang="de")  # the main file still has the original language, the German one is fresh
    assert go("--props", str(de), "--out", str(rem / "out" / "de.mp4")) == (0, True)
    assert render_state(e)[0] == "ok"
    settings(project, subtitles_lang=None)  # the main file is fresh, the German one is not
    write_json(e / "captions-de.json", {**read(e / "captions-de.json"), "words": []})
    assert render_state(e)[0] == "stale"


def test_a_corrected_translation_is_not_rendered_in_its_old_wording(project, monkeypatch):
    import subs
    from passport import stale_note
    e, rem, stage, de = german(project)
    doc = read(subs.subs_file(e, "de"))
    doc["phrases"][0]["text"] = "Servus"  # corrected, and subs.py apply not run
    write_json(subs.subs_file(e, "de"), doc)
    assert not rendered(project, monkeypatch)("--props", str(de))[1]
    note = stale_note(e, de)
    assert "the translation" in note and "subs.py apply edit/4821 --lang de" in note


# --- 2, 6, 16: the narration ------------------------------------------------------------------------------------------------

def tone(f, hz, dur=6.0):
    ffmpeg("-f", "lavfi", "-i", f"sine=f={hz}:d={dur}", "-ar", 48000, "-ac", 2, f)
    return f


def narration(project, mark, **files):
    """A narration with these sound files (name: Hz) and a voice mark in captions.json, planned -> (e, rem, stage)."""
    e = reel(project, "narration", reel={"use_scenes": True, "voice": "off_camera"})
    for name, hz in files.items():
        tone(e / f"{name}.wav", hz)
    write_json(e / "captions.json", {**read(e / "captions.json"), "voice": mark})
    run_script("visual_plan.py", "init", "edit/4821", "--scenes-voice", cwd=project)
    rem = project / "rem"
    (rem / "src").mkdir(parents=True)
    write_json(rem / "package.json", {"name": "rem"})
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)

    def stage():
        return run_script("visual_plan.py", "stage", "edit/4821", "--remotion", rem, "--props", e / "reelkit-props.json", "--force",
                          cwd=project, check=False)
    return e, rem, stage


@needs_ffmpeg
@pytest.mark.parametrize("change", ["replaced", "removed"])
def test_a_replaced_narration_is_not_rendered_with_the_old_one(project, monkeypatch, change):
    import check as preflight
    from cut_voice import sha1_file
    sha1 = sha1_file(tone(project / "v.wav", 300))
    e, rem, stage = narration(project, {"file": "voice.wav", "sha1": sha1}, voice=300)
    r = stage()
    assert r.returncode == 0, r.stdout + r.stderr
    assert preflight.staged(e, None)[1] == "ok"
    (e / "voice.wav").unlink()
    if change == "replaced":
        tone(e / "voice.wav", 500, 5.0)
    assert preflight.staged(e, None)[1] == "FAIL" and not rendered(project, monkeypatch)()[1]


@needs_ffmpeg
@pytest.mark.parametrize("leftover", [True, False])
def test_the_narration_named_by_the_cut_is_the_one_in_the_video(project, leftover):
    e, rem, stage = narration(project, {"file": "my.wav"}, my=300, **({"voice": 500} if leftover else {}))
    r = stage()
    assert r.returncode == 0, r.stdout + r.stderr
    assert (rem / "public" / "4821" / "voice.wav").read_bytes() == (e / "my.wav").read_bytes()


def test_marks_written_by_hand_do_not_break_the_passport(project):
    from passport import media_note, stage_state
    e = reel(project, "narration", "scenes-voice", left=["voice.wav"])
    cap = {**read(e / "captions.json"), "voice": True, "media": "final.mp4"}
    write_json(e / "captions.json", cap)
    write_json(e / "reelkit-props.json", {"staged": {"plan": "x"}})
    assert stage_state(e)[0] == "stale" and media_note(e) is None
    write_json(e / "captions.json", [cap])  # not a file of this plugin: named, not a traceback
    r = run_script("passport.py", "edit/4821", cwd=project, check=False)
    assert r.returncode != 0 and "captions.json" in r.stderr and "Traceback" not in r.stderr


# --- 3: the command run from another folder --------------------------------------------------------------------------------

def test_a_stage_from_another_folder_takes_the_reels_own_settings(project, tmp_path):
    e, rem, _ = staged_reel(project)
    write_json(project / "reel-defaults.json", {"settings": {"subtitles": "plate"}, "meme_layout": {"safe": {"bottom": 700}}})
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    out = {}
    for cwd in (elsewhere, project):
        r = run_script("visual_plan.py", "stage", e, "--remotion", os.path.relpath(rem, cwd), "--props",
                       os.path.relpath(e / "reelkit-props.json", cwd), cwd=cwd, check=False)
        assert r.returncode == 0, r.stdout + r.stderr
        out[cwd] = read(e / "reelkit-props.json")
    assert out[elsewhere]["subtitles"] == "plate" and out[elsewhere] == out[project]


# --- 4: the master of a failed render --------------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_failed_render_is_not_mastered_without_naming_the_reel(project):
    e = reel(project, "footage", "footage", left=["final.mp4"])
    old = make_video(project / "4821.mp4", 180, 320, 2.0)
    write_json(project / "edit" / "broken" / "render.json", {})  # another reel's record, cut off half way
    (project / "edit" / "broken" / "render.json").write_text("{", encoding="utf-8")
    write_json(e / "render.json", {"out": str(old), "ok": False, "code": 1})
    past = time.time() - 600
    os.utime(old, (past, past))
    args = ("-o", project / "master.mp4", "--no-sfx")
    r = run_script("master_audio.py", old, *args, cwd=project, check=False)
    assert r.returncode != 0 and "not mastered" in r.stderr and not (project / "master.mp4").exists()
    other = make_video(project / "other.mp4", 180, 320, 2.0)  # a file no reel speaks of
    run_script("master_audio.py", other, *args, cwd=project, check=False)
    assert (project / "master.mp4").exists()


# --- 5: the files the stage copies -----------------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_replaced_insert_asks_for_a_new_stage(project, monkeypatch):
    e, rem, stage = staged_reel(project)
    make_video(e / "inserts" / "b01.mp4", 1080, 1920, 3.0, audio=False, color="red")
    add_insert(e, file="inserts/b01.mp4")
    r = stage("--force")
    assert r.returncode == 0, r.stdout + r.stderr
    go = rendered(project, monkeypatch)
    assert go() == (0, True)
    os.utime(e / "inserts" / "b01.mp4", (1_700_000_000, 1_700_000_000))  # copied to another computer: the same file
    assert go() == (0, True)
    make_video(e / "inserts" / "b01.mp4", 1080, 1920, 3.0, audio=False, color="blue")
    code, ran = go()
    assert not ran and "the insert" in code
    assert stage("--force").returncode == 0 and go() == (0, True)


def test_a_replaced_logo_reaches_the_render(project, monkeypatch):
    e, rem, stage = staged_reel(project)
    f = project / "brands" / "acme" / "brand.json"
    logo = f.parent / "logo.svg"
    logo.write_text("<svg>old</svg>", encoding="utf-8")
    write_json(f, {**read(f), "logos": {"main": "logo.svg"}})
    brand = lambda: run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)  # noqa: E731
    brand()
    assert stage().returncode == 0
    go = rendered(project, monkeypatch)
    assert go() == (0, True)
    logo.write_text("<svg>new</svg>", encoding="utf-8")
    code, ran = go()
    assert not ran and "brand.py stage acme" in code
    assert stage().returncode != 0  # the old logo is still in the Remotion project
    brand()
    assert stage().returncode == 0 and go() == (0, True)
    assert (rem / "public" / "brands" / "acme" / "logo.svg").read_text(encoding="utf-8") == "<svg>new</svg>"


# --- 7: a file of the cut held open by another program ---------------------------------------------------------------------

def held(monkeypatch, name):
    """Windows refuses to replace a file another program holds open; on any system here."""
    real = os.replace

    def replace(a, b, **k):
        if os.path.basename(str(b)) == name:
            raise PermissionError(13, "held open", str(b))
        return real(a, b, **k)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(time, "sleep", lambda s: None)


@needs_ffmpeg
@pytest.mark.parametrize("name", ["edl.json", "captions.json", "final.mp4"])
@pytest.mark.parametrize("command", ["cut", "cut with its own picture", "level"])
def test_a_file_held_open_leaves_the_whole_cut_before(project, monkeypatch, name, command):
    import cut
    import level
    e = rough(project, own_picture="picture" in command)
    run_script("cut.py", "edit/4821", cwd=project)
    if command == "level" and name == "edl.json":
        pytest.skip("level.py does not write it")
    names = ("final.mp4", "captions.json", "edl.json")
    before = [(e / n).read_bytes() for n in names]
    cut_again(e, ranges=[{"source": "a", "start": 0.3, "end": 2.3}])
    monkeypatch.setattr(sys, "argv", ["x", str(e)])
    with monkeypatch.context() as m:
        held(m, name)
        with pytest.raises(SystemExit) as x:
            (level if command == "level" else cut).main()
    assert name in str(x.value) and "open" in str(x.value)
    assert [(e / n).read_bytes() for n in names] == before
    assert not list(e.glob(".*.tmp"))


@needs_ffmpeg
@pytest.mark.parametrize("name", ["edl.json", "captions.json", "voice.wav"])
def test_a_file_held_open_leaves_the_narration_before(project, monkeypatch, name):
    import cut
    tone(project / "v.wav", 300)
    e = project / "edit" / "4821"
    write_json(e / "transcripts" / "v.json", {"words": [{"text": t, "start": s, "end": s + 0.3, "type": "word"}
                                                        for t, s in (("one", 0.5), ("two", 1.5), ("three", 3.5))]})
    write_json(e / "cut.json", {"fps": 30, "level": False, "sources": {"v": {"file": "v.wav"}},
                                "ranges": [{"source": "v", "start": 0.3, "end": 4.2}]})
    run_script("cut.py", "edit/4821", cwd=project)
    names = ("voice.wav", "captions.json", "edl.json")
    before = [(e / n).read_bytes() for n in names]
    cut_again(e, ranges=[{"source": "v", "start": 0.3, "end": 2.3}])
    monkeypatch.setattr(sys, "argv", ["cut.py", str(e)])
    with monkeypatch.context() as m:
        held(m, name)
        with pytest.raises(SystemExit):
            cut.main()
    assert [(e / n).read_bytes() for n in names] == before


# --- 10: what the stage was told, not a file --------------------------------------------------------------------------------

@pytest.mark.parametrize("flag", [("--hook", "New headline"), ("--sting",), ("--subtitles", "typewriter")])
def test_a_render_before_a_new_hook_or_ending_is_not_the_current_one(project, monkeypatch, flag):
    from passport import render_note, render_state
    e, rem, stage = staged_reel(project)
    go = rendered(project, monkeypatch)
    assert go() == (0, True) and stage().returncode == 0
    assert render_state(e)[0] == "ok"  # the same stage again: the same video
    assert stage(*flag).returncode == 0
    assert render_state(e)[0] == "stale" and render_note(e, read(e / "render.json")["out"])
    assert go() == (0, True) and render_state(e)[0] == "ok"


# --- 11: another recording under the old name in cut.json -------------------------------------------------------------------

@needs_ffmpeg
def test_faces_of_another_take_are_named(project):
    from passport import measured
    from pic_track import shots_id
    e = rough(project)
    run_script("cut.py", "edit/4821", cwd=project)
    for name in ("faces.json", "faces_defects.json"):
        write_json(e / name, {"shots_id": shots_id(read(e / "captions.json")), "defects": []})
    run_script("level.py", "edit/4821", cwd=project)
    assert measured(e, "faces.json") == measured(e, "faces_defects.json") == "ok"  # another sound moves no face
    os.utime(project / "a.mp4", (1_700_000_000, 1_700_000_000))
    run_script("cut.py", "edit/4821", cwd=project)
    assert measured(e, "faces.json") == "ok"  # the same recording, copied
    make_video(project / "take2.mp4", 180, 320, 6.0, color="red")
    cut_again(e, sources={"a": {"file": "take2.mp4", "transcript": "edit/4821/transcripts/a.json"}})
    run_script("cut.py", "edit/4821", cwd=project)
    assert measured(e, "faces.json") == measured(e, "faces_defects.json") == "stale"


# --- 12: anchors --------------------------------------------------------------------------------------------------------------

def test_a_camera_shot_on_a_moved_phrase_asks_for_a_new_stage(project):
    from passport import stale_note
    e, rem, stage = staged_reel(project)
    seg = read(e / "visual_plan.json")["segments"][1]
    write_json(e / "camera.json", {"shots": [{"at": seg["id"], "z": 1.1}]})
    assert stage().returncode == 0 and stale_note(e, e / "reelkit-props.json") is None
    plan = read(e / "visual_plan.json")
    plan["music"] = {"beats": [0.5, 1.0]}  # no shot stands on a beat
    write_json(e / "visual_plan.json", plan)
    assert stale_note(e, e / "reelkit-props.json") is None
    plan["segments"][1]["start"] += 0.5
    write_json(e / "visual_plan.json", plan)
    assert "the camera" in stale_note(e, e / "reelkit-props.json")


# --- 13: a patch ------------------------------------------------------------------------------------------------------------

def test_a_patch_of_some_seconds_does_not_vouch_for_the_rest(project, monkeypatch):
    import patch_render as pr
    from passport import render_note, render_state
    e, rem, stage = staged_reel(project)
    assert rendered(project, monkeypatch)() == (0, True)
    props, out = e / "reelkit-props.json", read(e / "render.json")["out"]
    new = rem / "out" / "4821-patched.mp4"
    new.write_bytes(b"patched")
    pr.recorded(str(props), out, new, (4.0, 6.0))  # the same stage: a fix in the Remotion code
    assert render_state(e)[0] == "ok"
    write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]})
    assert stage().returncode == 0 and render_state(e)[0] == "stale"
    pr.recorded(str(props), new, out, (4.0, 6.0))
    state, why = render_state(e)
    assert state == "partial" and "4.00-6.00" in why and "the camera" in why
    (e / "cover.jpg").write_bytes(b"x")
    assert "4.00-6.00" in next_of(project)  # not "nothing is stale"
    assert "4.00-6.00" in render_note(e, out)
    pr.recorded(str(props), out, new, (9.0, 10.0))  # one more patch: the first is not forgotten
    assert "4.00-6.00" in render_state(e)[1] and "9.00-10.00" in render_state(e)[1]
    assert rendered(project, monkeypatch)() == (0, True) and render_state(e)[0] == "ok"


# --- 14, 15: the next command ------------------------------------------------------------------------------------------------

def test_a_video_of_scenes_only_is_not_sent_to_a_cut(project):
    reel(project, None, "scenes-only")
    assert "cut.py" not in passport(project) and "next: visual_plan.py stage" in next_of(project)


@pytest.mark.parametrize("cut,flag", [("narration", "--scenes-voice"), ("text", "--no-speech"), ("footage", None)])
def test_the_plan_is_begun_for_this_kind_of_cut(project, cut, flag):
    reel(project, cut, left=BOTH)
    cmd = next_of(project)
    assert "visual_plan.py init edit/4821" in cmd and (flag in cmd if flag else "--" not in cmd)


def test_a_render_that_is_gone_is_made_again(project, monkeypatch):
    e, rem, stage = staged_reel(project)
    assert rendered(project, monkeypatch)() == (0, True)
    (e / "cover.jpg").write_bytes(b"x")
    rec = read(e / "render.json")
    assert "nothing is stale" in next_of(project)
    write_json(e / "render.json", {k: v for k, v in rec.items() if k != "out"})  # a record without its file's name
    assert "kit.py render edit/4821" in next_of(project)
    write_json(e / "render.json", rec)
    os.remove(rec["out"])
    assert "kit.py render edit/4821" in next_of(project)


# --- 17: a permission is not a change ----------------------------------------------------------------------------------------

def test_a_permission_that_changes_no_frame_asks_for_no_stage(project):
    from passport import stale_note
    e, rem, stage = staged_reel(project)
    settings(project, tone_override=True)
    assert stale_note(e, e / "reelkit-props.json") is None


# --- 18, 19: a series --------------------------------------------------------------------------------------------------------

def extracted(project):
    cards(project, [{"id": "01", "parts": [{"from_words": "A weak candidate blames", "to_words": "and the boss.", "near": 30}]}])
    check(project)
    run_script("longform.py", "mark", "edit/talk", "01", "--as", "approved", cwd=project)
    run_script("longform.py", "extract", "edit/talk", "01", cwd=project)
    return project / "edit" / "talk-01"


@needs_ffmpeg
def test_a_recording_named_again_after_a_move_keeps_its_clips(series):  # noqa: F811
    project, _, _ = series
    ce = extracted(project)
    e = project / "edit" / "talk"
    src = project / read(e / "longform.json")["source"]["file"]
    (project / "archive").mkdir()
    new = src.rename(project / "archive" / src.name)
    run_script("longform.py", "init", "edit/talk", new, cwd=project)
    before = (ce / "src" / "talk-01a.mp4").stat().st_mtime_ns
    run_script("longform.py", "extract", "edit/talk", "01", cwd=project)
    assert (ce / "src" / "talk-01a.mp4").stat().st_mtime_ns == before and not list(ce.glob("cut.prev-*.json"))


@needs_ffmpeg
def test_the_words_before_a_new_slice_are_where_the_notes_say(series):  # noqa: F811
    project, _, _ = series
    ce = extracted(project)
    f = ce / "transcripts" / "talk-01a.json"
    doc = read(f)
    doc["words"][0]["text"] = "CORRECTED"
    write_json(f, doc)
    run_script("longform.py", "extract", "edit/talk", "01", "--pad", "0.9", cwd=project)
    assert read(f.with_name("talk-01a.prev.json"))["words"][0]["text"] == "CORRECTED"


def test_the_advised_command_keeps_the_hook_and_ending_of_its_own_version(project):
    from passport import stale_note
    e, rem, stage, de = german(project)
    settings(project, subtitles_lang="de")
    assert stage("--name", "4821-de", "--hook", 'Das "kostet" $5', "--card", "Schreib uns", "Heute noch", props=de).returncode == 0
    settings(project, subtitles_lang=None)
    assert stage("--hook", "It costs", "--sting").returncode == 0
    was, main = read(de), read(e / "reelkit-props.json")
    write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]})
    for f, before in ((de, was), (e / "reelkit-props.json", main)):
        r = run_script("visual_plan.py", *advice(stale_note(e, f), rem), cwd=project, check=False)
        assert r.returncode == 0, r.stdout + r.stderr
        assert (read(f)["hook"], read(f)["endCard"]) == (before["hook"], before["endCard"])


def test_the_next_command_is_for_the_version_that_was_rendered(project, monkeypatch):
    e, rem, stage, de = german(project)
    out = rem / "out" / "de.mp4"
    assert stage().returncode == 0
    assert rendered(project, monkeypatch)("--props", str(de), "--out", str(out)) == (0, True)
    write_json(e / "captions-de.json", {**read(e / "captions-de.json"), "words": []})
    cmd = next_of(project)
    assert f"kit.py render edit/4821 --props {de.as_posix()} --out {out.as_posix()}" in cmd
    assert cmd.startswith("next: visual_plan.py stage") and "--lang de" in cmd  # its props first
    de.unlink()  # its props are gone: the main version's file says nothing of it
    assert "are not there any more" in passport(project)


def test_props_edited_after_the_render_are_not_what_it_shows(project, monkeypatch):
    from passport import render_state
    e, rem, stage = staged_reel(project)
    assert rendered(project, monkeypatch)() == (0, True)
    f = e / "reelkit-props.json"
    write_json(f, {**read(f), "cover": {"type": "cover"}})  # a still of its own
    assert render_state(e)[0] == "ok"
    write_json(f, {**read(f), "hook": {"text": "By hand", "until": 2.4}})
    assert render_state(e)[0] == "stale"
    assert rendered(project, monkeypatch)() == (0, True) and render_state(e)[0] == "ok"


def test_one_more_refusal_while_the_cut_is_put_back(project, monkeypatch, capsys):
    from reels_common import publish
    a, b, out, tmp = (project / n for n in ("edl.json", "captions.json", "final.mp4", "new.mp4"))
    for f in (a, b, out, tmp):
        f.write_text('{"old": 1}', encoding="utf-8")
    real, opened = os.replace, []

    def replace(x, y, **k):
        name = os.path.basename(str(y))
        if name == "final.mp4" or name == "edl.json" and opened:
            opened.append(1)  # the player holds the video, and edl.json is opened while it is waited for
            raise PermissionError(13, "held open", str(y))
        return real(x, y, **k)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    with pytest.raises(SystemExit) as x:
        publish([(a, {"new": 1}), (b, {"new": 1})], tmp, out)
    assert "final.mp4 is open" in str(x.value) and "edl.json could not be put back" in capsys.readouterr().err
    assert read(b) == {"old": 1} and not list(project.glob(".*.tmp"))


def test_a_language_changes_nothing_in_a_video_without_subtitles(project):
    from passport import staged_parts, stale_parts
    e = reel(project, None, "scenes-only")
    write_json(e / "reelkit-props.json", {"staged": staged_parts(e, None)})
    settings(project, subtitles_lang="de")
    assert stale_parts(e, e / "reelkit-props.json") == []
