"""The second part of the 2026-12-19 review (Codex, the visual plan): each test is the case that went wrong for a person."""
import json
import os

import pytest

from conftest import make_video, needs_ffmpeg, run_script, write_json
from test_callouts import LAPTOP, add as add_callout, callout_project, validate as validate_callout
from test_no_speech import cut_and_init, silent_project, staged_project, stage as stage_silent, timing
from test_plan import captions, load_plan, plan_project, promo_add, promo_project
from test_review_2026_12_19 import remotion
from test_voice_over import STRANGER_SHOTS, plan_project as vo_plan, scene


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


def stage(project, rem, name="4821", *more):
    return run_script("visual_plan.py", "stage", f"edit/{name}", "--remotion", rem, "--props", rem / "props.json", *more,
                      cwd=project, check=False)


# --- people who may not be shown -----------------------------------------------------------------------------------------

def strangers(project, marks):
    return vo_plan(project, STRANGER_SHOTS, sources={"main": {"file": "head.mov"}, "pool": {"file": "pool.mp4", "strangers": marks}})


def check_vo(project):
    r = run_script("visual_plan.py", "validate", "edit/p", cwd=project, check=False)
    return r.stdout + r.stderr


@needs_ffmpeg
@pytest.mark.parametrize("marks", [[[2.5, 1.5]], False, "", {}, [["1.5", "2.5"]], [[1.5]], [[-1, 2]]])
def test_a_mistyped_strangers_mark_is_not_read_as_nobody(project, marks):
    strangers(project, marks)
    assert "strangers: cut.json sources.pool.strangers is" in check_vo(project)


@needs_ffmpeg
def test_the_cover_does_not_show_the_people_a_scene_hides(project):
    e = strangers(project, [[1.5, 2.5]])  # on screen at 5-6 s
    scene(project, "quote", 4.5, 2.0, "Half of it", extra=("--transition", "cut", "--transition-out", "cut"))
    run_script("visual_plan.py", "add", "edit/p", "--kind", "scene", "--type", "cover", "--mode", "full", "--at", "0", "--dur", "1",
               "--lines", "The pool", "--source", "agent", "--what", "the cover", "--why", "the profile grid", "--frame-at", "5.5", cwd=project)
    assert "strangers: the cover" in check_vo(project)
    plan = load_plan(e)
    next(i for i in plan["inserts"] if i["type"] == "cover")["frame_at"] = 8.0
    write_json(e / "visual_plan.json", plan)
    assert "strangers" not in check_vo(project)


@needs_ffmpeg
def test_a_default_cover_over_hidden_people_is_named_at_the_stage(project):
    shots = [dict(STRANGER_SHOTS[1], i=0, src_start=0.0, src_end=16.0, out_start=0.0, out_dur=16.0)]
    e = vo_plan(project, shots, sources={"main": {"file": "head.mov"}, "pool": {"file": "pool.mp4", "strangers": [[0.5, 1.5]]}})
    scene(project, "quote", 0.0, 2.5, "Half of it", extra=("--transition", "cut", "--transition-out", "cut"))
    (e / "final.mp4").write_bytes(b"x")
    r = stage(project, remotion(project), "p", "--force")
    assert "a cover drawn by ReelCover" in r.stderr, r.stdout + r.stderr


# --- what goes into the Remotion project ---------------------------------------------------------------------------------

def test_an_insert_of_a_foreign_plan_takes_no_file_of_the_computer(project):
    e = plan_project(project)
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    (project / "private.txt").write_text("a secret", encoding="utf-8")
    (e / "final.mp4").write_bytes(b"x")
    plan = load_plan(e)
    plan["inserts"] = [{"id": "m01", "kind": "meme", "mode": "cutaway", "status": "ready", "start": 4.0, "dur": 1.0, "src_in": 0.0,
                        "file": "../../private.txt", "transition_in": "cut", "transition_out": "cut", "rights": "own",
                        "what": "a meme", "why": "a joke here", "source": "local"}]
    write_json(e / "visual_plan.json", plan)
    rem = remotion(project)
    r = stage(project, rem, "4821", "--force")
    assert r.returncode != 0 and "is outside" in r.stderr, r.stdout + r.stderr
    assert not list((rem).rglob("private.txt"))


def test_a_new_cut_of_the_same_size_and_time_reaches_the_render(project):
    e = plan_project(project)
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    rem = remotion(project)
    for body in (b"red  cut", b"blue cut"):
        (e / "final.mp4").write_bytes(body)
        os.utime(e / "final.mp4", (1_700_000_000, 1_700_000_000))
        r = stage(project, rem)
        assert r.returncode == 0, r.stdout + r.stderr
        assert (rem / "public" / "4821" / "video.mp4").read_bytes() == body


def test_a_new_presenter_cut_out_of_the_same_size_and_time_reaches_the_render(project):
    # the passport named the replaced figure, the stage it asked for left the old copy and then called itself current
    from passport import stage_state
    e = plan_project(project)
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    (e / "final.mp4").write_bytes(b"a cut")
    plan = read(e / "visual_plan.json")
    write_json(e / "visual_plan.json", {**plan, "keep_clear": [
        {"start": 1.0, "end": 2.0, "box": [0, 900, 400, 1500], "what": "the presenter", "matte": "host"}]})
    rem, webm = remotion(project), e / "matte" / "host.webm"
    webm.parent.mkdir()
    props = e / "reelkit-props.json"
    for n, body in enumerate((b"figure one", b"figure two")):
        webm.write_bytes(body)
        os.utime(webm, (1_700_000_000, 1_700_000_000))
        if n:
            assert stage_state(e)[0] == "stale"
        r = run_script("visual_plan.py", "stage", "edit/4821", "--remotion", rem, "--props", props, cwd=project, check=False)
        assert r.returncode == 0, r.stdout + r.stderr
        assert (rem / "public" / "4821" / "host.webm").read_bytes() == body and stage_state(e)[0] == "ok"


def test_a_lost_captions_json_stops_the_stage(project):
    e = plan_project(project)
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    (e / "final.mp4").write_bytes(b"x")
    (e / "captions.json").unlink()
    rem = remotion(project)
    r = stage(project, rem)
    assert r.returncode != 0 and "captions.json" in r.stderr and not (rem / "props.json").exists()


@needs_ffmpeg
def test_a_no_speech_reel_is_not_staged_without_its_text(project):
    e, rem = staged_project(project)
    (e / "visual_plan.json").unlink()
    reel = read(e / "reel.json")
    write_json(e / "reel.json", {**reel, "use_scenes": False})
    r = stage_silent(project, rem)
    assert r.returncode != 0 and "--no-speech" in r.stderr and not (e / "visual_plan.json").exists(), r.stdout + r.stderr


def test_a_scene_still_waiting_does_not_fill_the_video(project):
    e = promo_project(project)
    promo_add(project, "--type", "slogan", "--at", "0", "--dur", "20", "--lines", "Speed wins", "--what", "the thought", "--why", "the one idea")
    for status, waits in (("planned", False), ("pending", True)):
        plan = load_plan(e)
        plan["inserts"][0]["status"] = status
        write_json(e / "visual_plan.json", plan)
        out = run_script("visual_plan.py", "validate", "edit/promo1", cwd=project, check=False).stdout
        assert ("empty frame" in out) == waits, out


# --- the camera -----------------------------------------------------------------------------------------------------------

def test_two_recordings_with_one_file_name_are_two_cameras():
    from vp_camera import same_source, src_to_out
    files = {"A": "one/clip.mp4", "B": "two/clip.mp4"}
    cap = {"duration": 20.0, "segments": [{"i": 0, "source": "B", "src_start": 0.0, "src_end": 10.0, "out_start": 10.0, "out_dur": 10.0}]}
    assert src_to_out(3.0, cap, source="B", files=files) == 13.0 == src_to_out(3.0, cap, source="two/clip.mp4", files=files)
    for other in ("A", "one/clip.mp4"):
        assert not same_source(other, "B", files)
        with pytest.raises(SystemExit):
            src_to_out(3.0, cap, source=other, files=files)
    assert same_source("clip", "B", files)  # a bare file name still finds its recordings


def push_in(project, face):
    """A talking head with a small face and a push-in from 0 s that moves it up and to the left."""
    from faces import FILTER_V
    e = plan_project(project, {"use_scenes": True, "use_memes": True})
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    write_json(e / "faces.json", {"step": 0.25, "filter": {"v": FILTER_V},
                                  "samples": [{"t": k * 0.25, "faces": [face + [0.95]]} for k in range(121)]})
    write_json(e / "camera.json", {"shots": [{"at": 0.0, "z": 1.5, "cx": 720, "cy": 1100}]})
    return e


def test_a_meme_is_checked_where_the_camera_puts_the_face(project):
    e = push_in(project, [480, 600, 120, 160])  # on screen at [180, 210, 180, 240]
    plan = load_plan(e)
    plan["inserts"] = [{"id": "m01", "kind": "meme", "mode": "popup", "status": "planned", "start": 8.0, "dur": 1.2, "box": [60, 250, 300, 300],
                        "faces": [], "cam": None, "transition_in": "cut", "transition_out": "cut", "rights": "own", "what": "a meme",
                        "why": "a joke here", "source": "local", "fallback": "none"}]
    write_json(e / "visual_plan.json", plan)
    assert "m01: the meme covers the face" in run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False).stdout


def test_the_speakers_window_is_cropped_where_the_camera_puts_the_face(project):
    from vp_scenes import scene_export
    e = push_in(project, [480, 600, 120, 160])
    plan = load_plan(e)
    sc = {"id": "c01", "kind": "scene", "type": "list", "mode": "window", "start": 4.0, "dur": 3.0, "text": {"lines": ["a"]}}
    assert scene_export(sc, e, project / "pub", "4821", plan, captions(), {})["face"] == [180, 210, 180, 240]


# --- the numbers and the text --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value,text,decimals", [({"to": 3.5, "suffix": "%"}, "3.5%", 1), ({"to": 50, "suffix": "%"}, "50%", None),
                                                 ({"to": 3.14159}, "3.1416", 4), ({"to": 50.0}, "50 ", None),
                                                 ({"to": 3.5, "decimals": 0}, "4", 0), ({"from": 1.25, "to": 2.0}, "2.00", 2)])
def test_the_counter_ends_on_the_number_that_was_approved(project, value, text, decimals):
    from vp_scenes import scene_export, scene_text
    i = {"id": "c01", "type": "stat", "mode": "full", "start": 0.0, "dur": 2.0, "value": value, "text": {"lines": ["of people"]}}
    assert scene_text(i).startswith(f"'{text}")
    assert scene_export(i, project, project, "x", {"segments": []}, {}, {})["value"].get("decimals") == decimals


@needs_ffmpeg
def test_a_short_call_to_action_is_held_for_the_ending(project):
    blocks = [{"id": "hook", "role": "hook", "lines": ["The promise"], "what": "the hook", "why": "the one idea"},
              {"id": "cta", "role": "cta", "lines": ["Apply now"], "what": "the call", "why": "the next step"}]
    e = silent_project(project, blocks=blocks, picture=[{"from": "start", "to": "end", "shots": [{"source": "office", "start": 0.0}]}])
    cut_and_init(project, e)
    assert timing(e)["blocks"][-1]["dur"] >= 2.0
    out = run_script("visual_plan.py", "validate", "edit/s1", cwd=project, check=False).stdout
    assert "only cta is allowed" not in out, out


@needs_ffmpeg
def test_the_shade_is_measured_for_the_color_the_subtitles_have(project):
    e = plan_project(project)
    f = project / "brands" / "acme" / "brand.json"
    write_json(f, {**read(f), "colors": {**read(f)["colors"], "text_on_primary": "#FFFFFF", "speakers": ["#C8C8C8"]}})
    write_json(e / "captions.json", {"duration": 2.0, "segments": [], "words": [{"text": "light", "start": 0.2, "end": 1.8, "seg": 0}]})
    make_video(e / "final.mp4", w=1080, h=1920, dur=2.0, audio=False, color="0x666666")  # enough for white, not for this gray
    out = run_script("visual_plan.py", "shade", "edit/4821", cwd=project).stdout
    assert "subtitles_shade: 0.00" not in out, out
    assert "subtitles_shade: 0.00" in run_script("visual_plan.py", "shade", "edit/4821", "--color", "#FFFFFF", cwd=project).stdout


def test_a_wide_meme_stays_under_the_brands_own_size():
    import meme_layout as ml
    doc = {"meme_layout": {}, "settings": {}}
    tone = {"meme_size": "s", "brand_tone": {"memes": {"size_max": "s"}}}
    box, size, _ = ml.choose(ml.layout(tone, doc), 2.0, [], [])
    assert size == "s" and box[2] == 300
    assert ml.choose(ml.layout({**tone, "tone_override": True}, doc), 2.0, [], [])[0][2] == 390  # past the tone on request


def test_a_callout_does_not_lie_on_the_series_label(project):
    e = callout_project(project, {"rubric": "CASE OF THE WEEK"})
    write_json(e / "faces.json", {**read(e / "faces.json"), "samples": []})
    add_callout(project, "--at", "word:resume#1", "--dur", "2.4", "--anchor", "250,365", *LAPTOP)
    plan = load_plan(e)
    c = plan["inserts"][0]
    c.update(side="right", text={"lines": ["LAPTOP"]}, w=200)
    write_json(e / "visual_plan.json", plan)
    assert "'the rubric label'" in validate_callout(project).stdout
    write_json(e / "reel.json", {**read(e / "reel.json"), "rubric": {"text": "CASE", "from": 0, "to": 1}})  # gone by then
    assert "'the rubric label'" not in validate_callout(project).stdout


# --- the plan's own file --------------------------------------------------------------------------------------------------

def test_a_declined_insert_does_not_block_a_new_cut(project):
    e = plan_project(project)
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    plan = load_plan(e)
    plan["inserts"] = [{"id": "b01", "kind": "broll", "mode": "replace", "status": "skipped", "fallback": "not needed", "at": "word:resume#1",
                        "start": 4.6, "dur": 2.0, "what": "a desk", "why": "shows the resume", "source": "project"}]
    write_json(e / "visual_plan.json", plan)
    cap = captions()
    write_json(e / "captions.json", {**cap, "words": [w for w in cap["words"] if w["text"] != "resume"]})
    r = run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    assert "lost the word" not in r.stdout + r.stderr, r.stdout + r.stderr
    plan["inserts"][0]["status"] = "planned"  # one that is in the video still stops
    write_json(e / "visual_plan.json", plan)
    r = run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    assert "lost the word" in r.stdout + r.stderr


@pytest.mark.parametrize("at", ["word:resume#0", "word:nowhere#0"])
def test_there_is_no_zeroth_word(at):
    from vp_core import resolve_at
    with pytest.raises(SystemExit, match="counted from 1"):
        resolve_at(at, {"segments": []}, captions())


@pytest.mark.parametrize("flag,bad", [("--value-json", "42"), ("--items-json", "{}"), ("--interaction-json", "[1]")])
def test_json_of_the_wrong_shape_is_refused_and_not_saved(project, flag, bad):
    e = promo_project(project)
    r = promo_add(project, "--type", "stat", "--at", "0", "--dur", "3", "--lines", "of people", "--what", "a number", "--why", "the proof", flag, bad, check=False)
    assert r.returncode != 0 and flag in r.stderr and "Traceback" not in r.stderr and not load_plan(e)["inserts"]
    key = flag[2:-5]
    plan = load_plan(e)  # edited by hand
    plan["inserts"] = [{"id": "c01", "kind": "scene", "type": "stat", "mode": "full", "status": "planned", "start": 0.0, "dur": 3.0,
                        "text": {"lines": ["of people"]}, key: json.loads(bad)}]
    write_json(e / "visual_plan.json", plan)
    r = run_script("visual_plan.py", "validate", "edit/promo1", cwd=project, check=False)
    assert "Traceback" not in r.stderr and f"c01: {key} is" in r.stderr, r.stderr
