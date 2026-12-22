"""The second reading of the 2026-12-23 fixes by two other models. Each test is the case that went wrong."""
import json
import re

import pytest

from conftest import make_video, needs_ffmpeg, run_script, write_json
from test_no_speech import plan as silent_plan
from test_plan import load_plan, plan_project
from test_review_2026_12_23 import broll, lf, read, spoken, starts, talk, validate
from test_review_2026_12_23_addon import tr  # noqa: F401 (a fixture)
from test_review_2026_12_23_audio import speech_reel
from test_review_2026_12_23_defects import measure, recut
from test_review_2026_12_23_plan import overlay, vp
from test_review_2026_12_23_second import series, so_words  # noqa: F401 (series is a fixture)


def music(project, bpm, e="edit/4821"):
    run_script("music.py", "--edit", e, "--bpm", bpm, cwd=project)
    return [b["t"] for b in read(project / e / "beats.json")["beats"]]


# --- the beats of music made again -----------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_scene_added_after_new_music_takes_the_others_along(project):
    # "add" read the new beats and the check after it saw nothing new: the first scene stayed at a second of the old tempo
    e = talk(project)
    music(project, 100)
    run_script("mascot.py", "plan", "edit/4821", "--pose", "word:called=point_right", cwd=project)
    pose = load_plan(e)["mascot"]["track"]
    overlay(project, "beat:9", "60,300,840,300")
    beats = music(project, 80)
    out = overlay(project, "beat:20", "60,300,840,300").stdout
    assert starts(e) == {"c01": pytest.approx(beats[8], abs=0.002), "c02": pytest.approx(beats[19], abs=0.002)} and "c01" in out
    beats = music(project, 90)
    vp(project, "validate", "edit/4821", ok=False)
    assert starts(e)["c01"] == pytest.approx(beats[8], abs=0.002)
    assert [(x["at"], x["t"]) for x in load_plan(e)["mascot"]["track"]] == [(x["at"], x["t"]) for x in pose]  # its words did not move


@needs_ffmpeg
def test_a_scene_on_a_beat_without_its_music_is_named(project):
    e = talk(project)
    music(project, 100)
    overlay(project, "beat:9", "60,300,840,300")
    (e / "beats.json").unlink()
    code, out = vp(project, "validate", "edit/4821", ok=False)
    assert code != 0 and "c01" in out and "beat:9" in out, out


def test_the_items_of_a_list_go_with_their_block():
    from vp_validate import follow_clock
    plan = {"script_timing": [{"id": "steps", "start": 5.0, "dur": 6.0}], "inserts": [
        {"id": "c02", "kind": "scene", "type": "list", "script": "steps", "at": "block:steps", "start": 4.0, "dur": 6.0,
         "items": [{"text": "a", "t": 5.8}, {"text": "b", "t": 7.0}]}]}
    follow_clock(plan)
    c = plan["inserts"][0]
    assert (c["start"], [x["t"] for x in c["items"]]) == (5.0, [6.8, 8.0])


# --- anchors changed by hand, and the ones nobody can be sure of ----------------------------------------------------

def test_another_occurrence_put_by_hand_is_kept_when_the_cut_changes_at_once(project):
    e = talk(project)
    broll(project, "word:So#1")
    p = load_plan(e)
    p["inserts"][0]["at"] = "word:So#3"  # "So write to us now"
    write_json(e / "visual_plan.json", p)
    write_json(e / "captions.json", spoken([0, 1, 2, 4]))
    validate(project)
    assert starts(e) == {"b01": 15.0}


def test_a_camera_shot_nobody_can_be_sure_of_is_asked_about_until_it_is_looked_at(project):
    e = talk(project)
    write_json(e / "captions.json", so_words([0.4, 8.2, 10.0]))
    write_json(e / "camera.json", {"shots": [{"at": 0, "z": 1.0}, {"at": "word:so#3", "z": 1.2}]})
    vp(project, "init", "edit/4821", "--force")
    validate(project)
    write_json(e / "captions.json", so_words([0.4, 8.2, 10.0], shift=2.0))  # cut from a file that starts elsewhere
    for _ in range(2):
        assert re.search(r"warning: camera\.json: word:so#3.*check", validate(project))
    write_json(e / "camera.json", {"shots": [{"at": 0, "z": 1.0}, {"at": 10.0, "z": 1.2}]})
    assert "camera.json: word" not in validate(project)


# --- the subtitles' place --------------------------------------------------------------------------------------------

def test_a_reel_that_became_an_ad_after_its_stage_is_checked_as_an_ad(project):
    e = talk(project)
    write_json(e / "visual_plan.json", {**load_plan(e), "subtitles_band": [1290, 1458]})  # staged as an ordinary reel
    run_script("reelcfg.py", "save", "edit/4821", "--set", "profile=ad", cwd=project)
    overlay(project, "12.0", "65,800,890,440")
    code, out = vp(project, "validate", "edit/4821", ok=False)
    assert code != 0 and "is on the subtitle band" in out, out


@needs_ffmpeg
def test_a_meme_is_placed_where_the_check_allows_it(project):
    # the placer kept to the usual band, the check to the ad's lifted one: "placed", and then refused
    from PIL import Image
    from test_plan import faces_json
    e = talk(project, use_memes=True, profile="ad")
    make_video(e / "final.mp4", w=270, h=480, dur=14.0)  # the placement sheet is drawn over its frame
    (project / "memes").mkdir()
    Image.new("RGB", (400, 400), (200, 30, 30)).save(project / "memes" / "cat.png")
    write_json(project / "memes" / "cat.json", {"description": "cat", "rights": "own"})
    run_script("memes.py", "index", cwd=project)
    faces_json(e, [150, 230, 700, 560])
    vp(project, "add", "edit/4821", "--kind", "meme", "--meme-id", "cat", "--at", "12.0", "--dur", "1.0", "--what", "w", "--why", "the reason")
    r = run_script("memes.py", "place", "edit/4821", "m01", "--slot", "low-left", "--no-face", cwd=project, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "covers the subtitle band" not in validate(project)


# --- a code scene made again -----------------------------------------------------------------------------------------

@needs_ffmpeg
def test_an_old_scene_is_not_ready_while_its_new_version_is_being_made(project, monkeypatch):
    # the render was killed: the plan still said "ready", and the stage took the version the person had asked to change
    import codescene
    e = talk(project, use_code_scenes=True)
    vp(project, "add", "edit/4821", "--kind", "broll", "--at", "2.0", "--dur", "1.0", "--what", "w", "--why", "y", "--source", "generated")
    p = load_plan(e)
    p["inserts"][0].update(status="ready", file="inserts/b01.mp4")
    write_json(e / "visual_plan.json", p)
    write_json(project / "rem" / "package.json", {})
    seen = []

    def killed(*a, **k):
        seen.append(load_plan(e)["inserts"][0]["status"])
        raise KeyboardInterrupt
    monkeypatch.chdir(project)
    monkeypatch.setattr(codescene.subprocess, "run", killed)
    monkeypatch.setattr("sys.argv", ["codescene.py", "render", "edit/4821", "b01", "--remotion", str(project / "rem")])
    with pytest.raises(KeyboardInterrupt):
        codescene.main()
    assert seen == ["pending"] and load_plan(e)["inserts"][0]["status"] == "pending"


# --- the rest --------------------------------------------------------------------------------------------------------

def test_two_defects_under_the_same_words_are_not_guessed(project, monkeypatch):
    e = plan_project(project)
    words = [{"text": "again", "start": t, "end": t + 1.0} for t in (4.0, 9.4)]
    write_json(e / "captions.json", {"duration": 33.0, "segments": [], "words": words})
    write_json(e / "faces_defects.json", {"defects": [{"id": "d01", "kind": "turned", "start": 12.4, "end": 12.9, "words": "again"}]})
    recut(e, (3, 33))
    assert set(measure(e, monkeypatch, turned=[(4.0, 4.6), (9.4, 9.9)])) == {"d02", "d03"}


@needs_ffmpeg
def test_a_cover_from_another_folder_does_not_hide_the_reel_of_the_render(project):
    e = speech_reel(project, {"source": "own"})
    write_json(e / "render.json", {"out": str(project / "render.mp4")})
    from PIL import Image
    (project / "covers").mkdir()
    Image.new("RGB", (1080, 1920), (20, 90, 90)).save(project / "covers" / "cover.jpg")
    r = run_script("master_audio.py", "render.mp4", "-o", "m.mp4", "--no-denoise", "--cover", "covers/cover.jpg", cwd=project, check=False)
    assert r.returncode == 1 and "no --music is given" in r.stdout, r.stdout + r.stderr


def test_a_phrase_with_a_broken_id_does_not_lose_the_others(tr):  # noqa: F811
    text = '[{"id": "p1", "text": "Ja."}, {"id": ["p2"], "text": "Nein."}, {"id": "p3", "te'
    got, probs = tr.parse(text, ["p1", "p2", "p3"])
    assert got == {"p1": "Ja."} and "cut off" in probs[0]


@needs_ffmpeg
def test_the_reels_own_media_comes_before_one_of_the_same_name_here(project):
    e = talk(project)
    own = make_video(e / "intro.mp4", w=180, h=320, dur=1.0, audio=False, color="blue")
    make_video(project / "intro.mp4", w=180, h=320, dur=1.0, audio=False, color="red")
    vp(project, "add", "edit/4821", "--kind", "scene", "--type", "word", "--mode", "full", "--at", "12.0", "--dur", "3.0", "--lines", "The way",
       "--media", "intro.mp4", "--what", "w", "--why", "the reason", "--source", "client")
    f = e / load_plan(e)["inserts"][0]["media"]["file"]
    assert f.read_bytes() == own.read_bytes()


@needs_ffmpeg
def test_a_text_is_imported_while_the_recording_is_on_another_disk(series):  # noqa: F811
    from reels_common import file_identity
    project, src, _ = series
    tf = project / "edit" / "talk" / "transcripts" / "talk.json"
    write_json(project / "words.json", {**read(tf), "source_identity": file_identity(src)})
    tf.unlink()
    src.rename(project / "away.bin")
    was = read(project / "edit" / "talk" / "longform.json")["source"]["identity"]
    r = lf(project, "import", "edit/talk", "words.json", ok=False)
    assert r.returncode == 0 and read(tf)["source_identity"]["size"] == was["size"], r.stdout + r.stderr


@pytest.mark.parametrize("text,want", [("Wir haben für größere Aufträge übrigens früher überhaupt nichts", "3,5"), ("Pok\u00e9mon sales grew three times in one year", "3.5")])
def test_the_plan_guesses_the_language_of_a_number_as_the_video_does(text, want):
    from vp_scenes import number_language, scene_text
    i = {"kind": "scene", "type": "stat", "text": {"lines": [text]}, "value": {"to": 3.5, "decimals": 1}}
    assert want in scene_text(i, number_language({"inserts": [i]}, None, {}))


@pytest.mark.parametrize("language,want", [("pt", "12.500"), ("ca", "12.500"), ("ar", "12,500")])
def test_more_languages_write_a_number_as_the_video_does(language, want):
    from vp_scenes import number_text
    assert number_text(12500, 0, language) == want
