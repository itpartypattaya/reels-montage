"""The 2027-01-02 review, the plan: what a check lets through and a render then shows otherwise, an insert that follows a phrase that is gone,
an option given twice, a text without spaces that nobody has the time to read."""
import json

import pytest

from conftest import make_video, needs_ffmpeg, run_script, write_json
from test_callouts import LAPTOP, callout, callout_project
from test_callouts import add as add_callout
from test_codescene import generated_plan
from test_cover import setup as defect_plan
from test_no_speech import BLOCKS, silent_project
from test_passport import staged_reel
from test_plan import load_plan, plan_project
from test_review_2026_12_23 import PHRASES, broll, read, scene, spoken, starts, talk, validate
from test_review_2026_12_23_plan import vp


def add_scene(project, type_, *more, mode="full", at="12.0", dur="4.0", lines=("Growth",), ok=True):
    return run_script("visual_plan.py", "add", "edit/4821", "--kind", "scene", "--type", type_, "--mode", mode, "--at", at, "--dur", dur, "--lines",
                      *lines, "--what", "w", "--why", "the reason", "--source", "client", "--source-ref", "the brief", *more, cwd=project, check=ok)


def change(e, **fields):
    p = load_plan(e)
    p["inserts"][-1].update(fields)
    write_json(e / "visual_plan.json", p)


# --- an insert and its phrase ----------------------------------------------------------------------------------------

def test_an_insert_of_a_teaser_that_was_cut_out_is_named(project):
    # phrase 2 opens the video as a teaser and is said again in its place. The teaser is cut: its insert went to the other one, unseen
    e = talk(project)
    write_json(e / "captions.json", spoken([2, 0, 1, 2, 3]))
    validate(project)
    broll(project, "word:client#1")
    broll(project, "word:client#2")
    assert starts(e) == {"b01": 0.8, "b02": 15.8}
    write_json(e / "captions.json", spoken([0, 1, 2, 3]))
    out = validate(project)
    assert "may be another phrase now, check them: b01" in out and "b02" not in out.split("check them:")[1].splitlines()[0], out


def test_an_insert_on_the_second_of_two_words_in_a_row_is_named_when_it_is_cut(project):
    e = talk(project)
    cap = spoken(phrases=["Yes yes we cut the price", *PHRASES[1:]])
    write_json(e / "captions.json", cap)
    validate(project)
    broll(project, "word:yes#2")
    write_json(e / "captions.json", {**cap, "words": [w for w in cap["words"] if w["src"] != 0.4]})
    assert "may be another phrase now, check them: b01" in validate(project)


# --- the same answer from every check --------------------------------------------------------------------------------

def test_the_check_before_the_first_stage_knows_the_ending_of_the_series(project):
    # the last scene of a right plan was "in the last 2 s", and the stage took it: 2.6 s of the series' card come after it
    e = talk(project, finish={"corner": True, "end": {"kind": "card", "lines": ["Write me"]}})
    add_scene(project, "slogan", at="22.4", dur="2.5", lines=("We hire in twelve days",))
    assert "only cta is allowed" not in (out := validate(project)) and "with the 2.6 s end card" in out, out
    write_json(e / "visual_plan.json", {**load_plan(e), "finish": {"hook": None, "corner": False, "end": None}})  # staged with --no-end
    assert "only cta is allowed" in validate(project)


def test_scenes_that_are_off_are_named_by_the_first_check(project):
    e = talk(project)
    scene(project, "12.0")
    write_json(e / "reel.json", {**read(e / "reel.json"), "use_scenes": False})
    for _ in range(2):
        assert "use_scenes=false" in validate(project)


@needs_ffmpeg
def test_a_stage_checks_the_cards_against_its_own_subtitles(project):
    e, rem, stage = staged_reel(project)
    write_json(e / "reel.json", {**read(e / "reel.json"), "subtitles": "none", "use_scenes": True})
    run_script("visual_plan.py", "add", "edit/4821", "--kind", "scene", "--type", "contrast", "--mode", "overlay", "--at", "12.0", "--dur", "3.0",
               "--lines", "Before", "After", "--box", "60,1200,800,260", "--what", "w", "--why", "the reason", "--source", "client", cwd=project)
    assert "subtitle band" not in validate(project)
    r = stage("--subtitles", "accent")
    assert r.returncode != 0 and "is on the subtitle band" in r.stdout + r.stderr, r.stdout + r.stderr
    assert read(e / "visual_plan.json")["settings"]["subtitles"] == "none"  # the version's own choice is not the video's


def test_a_moving_label_is_checked_at_the_ends_of_its_way_in_an_ad(project):
    # out of the ad's zone at 1.1 s, back in it at 1.25 s: between two looks of the check
    e = callout_project(project, {"profile": "ad"})
    add_callout(project, "--at", "12.0", "--dur", "3.0", "--anchor", "500,900", *LAPTOP)
    assert "AD-1 (profile" not in validate(project)
    change(e, path=[[0.0, 500, 900], [1.0, 500, 900], [1.1, 500, 60], [1.2, 500, 900], [3.0, 500, 900]], path_by="keys")
    assert any("AD-1 (profile" in x and "callout l01" in x for x in validate(project).splitlines())


# --- what the kit draws ----------------------------------------------------------------------------------------------

def test_items_that_are_not_drawn_are_named(project):
    e = talk(project)
    add_scene(project, "word", "--variant", "timeline", "--items-json", json.dumps([{"text": "Launch", "t": 13.0}]))
    assert "c01: 1 item" in validate(project)
    change(e, items=[{"text": "Launch", "t": 13.0}, {"text": "Growth", "t": 14.0}])
    assert "c01: 1 item" not in validate(project)
    add_scene(project, "cover", "--items-json", json.dumps([{"text": "Launch", "t": 1.0}]))
    assert "c02: items: the kit draws none in cover" in validate(project)


@pytest.mark.parametrize("at,ok", [(-1.0, False), (25.0, False), (float("nan"), False), (0.0, True), (24.9, True)])
def test_a_cover_is_a_frame_of_the_video(project, at, ok):
    # -1 showed the first frame, and the check for people who may not be shown looked at second -1
    e = talk(project)
    add_scene(project, "cover", "--frame-at", "1.0")
    change(e, frame_at=at)
    assert ("c01: frame_at" not in validate(project)) is ok


def test_an_end_card_of_three_lines_is_refused_whole(project, tmp_path):
    talk(project)
    write_json(tmp_path / "rem" / "package.json", {"name": "rem"})
    (tmp_path / "rem" / "src").mkdir()
    code, out = vp(project, "stage", "edit/4821", "--remotion", tmp_path / "rem", "--card", "Write me", "in Telegram", "today", ok=False)
    assert code != 0 and "3 lines" in out and "Traceback" not in out
    vp(project, "stage", "edit/4821", "--remotion", tmp_path / "rem", "--card", "Write me", "in Telegram")


@pytest.mark.parametrize("text,ok", [("oops", False), ("<svg xmlns='http://www.w3.org/2000/svg'><rect", False), ("<html><body/></html>", False),
                                     ("<?xml version='1.0'?><svg xmlns='http://www.w3.org/2000/svg' width='9' height='9'/>", True)])
def test_a_damaged_svg_is_named_before_the_render(tmp_path, text, ok):
    from vp_scenes import media_issue
    (tmp_path / "a.svg").write_text(text, encoding="utf-8")
    assert (media_issue(tmp_path / "a.svg", "image", 3.0) is None) is ok


@pytest.mark.parametrize("cam", [{"shots": 1}, {"shots": [{"at": 0, "z": "NaN"}]}, {"shots": [{"at": "nan", "z": 1.1}]}])
def test_a_broken_camera_file_is_named(project, cam):
    e = talk(project)
    write_json(e / "camera.json", cam)
    out = validate(project)
    assert "camera.json" in out and "Traceback" not in out, out


@needs_ffmpeg
def test_a_counter_of_a_no_speech_reel_keeps_its_number(project):
    blocks = [{"id": "hook", "role": "hook", "variant": "counter", "lines": ["Growth"], "value": {"to": 50, "suffix": "%"}}, *BLOCKS[1:]]
    e = silent_project(project, blocks=blocks)
    vp(project, "script", "edit/s1")
    run_script("cut.py", "edit/s1", cwd=project)
    vp(project, "init", "edit/s1", "--no-speech")
    code, out = vp(project, "validate", "edit/s1", ok=False)
    assert code == 0, out
    assert next(i for i in load_plan(e)["inserts"] if i.get("script") == "hook")["value"] == {"to": 50, "suffix": "%"}


# --- a text without spaces -------------------------------------------------------------------------------------------

def test_a_text_without_spaces_gets_the_time_to_read_it(project):
    from reels_common import read_words
    zh, th = "面试时不要考察候选人的记忆力而是要考察他们的思维方式和解决问题的能力", "วิธีจ้างคนให้ถูก"
    assert read_words(zh) == len(zh) // 2 and read_words(th) == 5
    assert read_words("2026年 ChatGPT") == 3 and read_words("Two-month trial, 50%") == 4
    talk(project)
    add_scene(project, "quote", dur="2.0", lines=(zh,))
    assert "reading-time floor" in (out := validate(project)) and "(17 words)" in out, out


def test_phrases_of_a_language_without_spaces_end_at_its_full_stop():
    from vp_core import phrases
    texts = ["今天", "我们", "聊", "招聘。", "首先", "不要", "考", "记忆力。"]
    words = [{"text": t, "start": k * 0.4, "end": k * 0.4 + 0.38, "seg": 0} for k, t in enumerate(texts)]
    got = phrases({"words": words}, {"phrase_max_s": 20, "pause_split_s": 1, "phrase_min_s": 0.1})
    assert [[w["text"] for w in p] for p in got] == [texts[:4], texts[4:]]


# --- the rest --------------------------------------------------------------------------------------------------------

def test_an_option_given_twice_keeps_both(project):
    e = plan_project(project)
    run_script("reelcfg.py", "save", "edit/4821", "--set", "use_scenes=true", "--set", "intensity=minimal", "use_broll=true", cwd=project)
    got = read(e / "reel.json")
    assert (got["use_scenes"], got["intensity"], got["use_broll"]) == (True, "minimal", True)
    run_script("reelcfg.py", "defaults", "--set", "intensity=minimal", "--set", "use_scenes=true", cwd=project)
    assert read(project / "reel-defaults.json")["settings"] == {"intensity": "minimal", "use_scenes": True}
    run_script("reelcfg.py", "defaults", "--unset", "intensity", "--unset", "use_scenes", cwd=project)
    assert not read(project / "reel-defaults.json").get("settings")


def test_an_acceptance_is_for_the_take_it_was_given_for(project):
    e = defect_plan(project)
    f, cap = e / "faces_defects.json", read(e / "captions.json")
    d = {**read(f)["defects"][0], "source": "main", "src_start": 2.0, "src_end": 2.5}
    write_json(f, {**read(f), "defects": [d]})

    def take(mark):
        write_json(e / "captions.json", {**cap, "media": {"sources": {"main": mark}}})
    take("first")
    run_script("visual_plan.py", "accept", "edit/4821", "d01", "--why", "a natural glance", cwd=project)
    assert "warning: d01" not in validate(project)
    take("second")  # another file under the same name, a defect of the same kind at the same second
    assert "warning: d01" in validate(project)


@needs_ffmpeg
def test_a_label_can_stand_on_a_beat_of_music_made_after_the_plan(project):
    e = callout_project(project)
    run_script("music.py", "--edit", "edit/4821", "--bpm", "100", cwd=project)
    add_callout(project, "--at", "beat:3", "--dur", "3.0", "--anchor", "500,900", *LAPTOP)
    assert 0 < callout(e)["start"] == round(load_plan(e)["music"]["beats"][2], 3)


def test_the_author_of_an_insert_that_was_removed_is_not_named(project):
    e = talk(project)
    broll(project, "12.0")
    write_json(e / "inserts" / "credits.json", [{"insert": "b01", "author": "A"}, {"insert": "m07", "author": "B"}])
    run_script("visual_plan.py", "remove", "edit/4821", "b01", cwd=project)
    assert read(e / "inserts" / "credits.json") == [{"insert": "m07", "author": "B"}]


def test_the_storyboard_shows_the_number(project):
    from board import panels
    e = talk(project)
    add_scene(project, "stat", "--value-json", json.dumps({"to": 50, "suffix": "%"}))
    sc = load_plan(e)["inserts"][0]
    got = panels({"scenes": [sc], "captions": spoken(), "video": "v.mp4"}, load_plan(e), {}, 30)
    assert any("50%" in p["text"] and "Growth" in p["text"] for p in got), got


@needs_ffmpeg
def test_a_scene_stays_when_its_new_render_could_not_start(project, monkeypatch):
    import codescene
    e, id_, _ = generated_plan(project)
    make_video(e / "generated" / f"{id_}.mp4", 1080, 1920, 2.0, audio=False)
    run_script("codescene.py", "ingest", "edit/4821", cwd=project)
    rem = project / "reels"
    write_json(rem / "package.json", {"name": "reels"})
    before = (e / "visual_plan.json").read_bytes()
    monkeypatch.setenv("PATH", str(project))  # a shell without Node.js
    with pytest.raises(SystemExit, match="Node.js"):
        codescene.cmd_render(type("A", (), {"edit": "edit/4821", "insert": id_, "remotion": str(rem)}))
    assert (e / "visual_plan.json").read_bytes() == before and (e / "generated" / f"{id_}.mp4").is_file()


@needs_ffmpeg
def test_without_a_face_model_no_frames_are_taken_out(project, monkeypatch):
    import defects
    import faces
    make_video(project / "v.mp4", 180, 320, 1.0)
    monkeypatch.setattr(faces, "available", lambda: (False, "no face model is set"))
    monkeypatch.setattr(faces, "grab_all", lambda *a, **k: pytest.fail("frames were taken out"))
    assert faces.scan_video(project / "v.mp4") is None and defects.scan(project / "v.mp4") is None
