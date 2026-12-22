"""The 2026-12-22 review, the plan: where the subtitles are, a check run from another folder, a number and a list in a no-speech reel,
the hook headline, an automatic plan, the music's beats in every format, the mascot's old place, a copied project."""
import json

import pytest

from conftest import needs_ffmpeg, run_script, write_json
from test_mascot import mascot_project
from test_no_speech import BLOCKS, plan as silent_plan, silent_project, timing
from test_plan import captions, load_plan, plan_project
from test_review_2026_12_23 import read, talk


def vp(project, *args, ok=True, cwd=None):
    r = run_script("visual_plan.py", *args, cwd=cwd or project, check=ok)
    return r if ok else (r.returncode, r.stdout + r.stderr)


def overlay(project, at, box, *more, type_="contrast", lines=("Before", "After"), dur="3.0", e="edit/4821", ok=True):
    return vp(project, "add", e, "--kind", "scene", "--type", type_, "--mode", "overlay", "--at", at, "--dur", dur, "--lines", *lines, "--box", box,
              "--what", "w", "--why", "the reason", "--source", "client", *more, ok=ok)


# --- one answer to "where are the subtitles" ------------------------------------------------------------------------

def ad(project, **reel):
    return talk(project, use_memes=True, profile="ad", **reel)


@pytest.mark.parametrize("staged", [True, False])
def test_a_card_on_the_subtitles_of_an_ad_is_refused(project, staged):
    # an ad lifts its subtitles over the platform's button (y 1080-1248): the check looked at the usual place, 1250-1430
    e = ad(project)
    if staged:  # as `stage` records it
        write_json(e / "visual_plan.json", {**load_plan(e), "subtitles_band": [1080, 1248]})
    overlay(project, "12.0", "65,800,890,440")
    code, out = vp(project, "validate", "edit/4821", ok=False)
    assert code != 0 and "c01: box [65, 800, 890, 440] is on the subtitle band" in out, out


def test_a_card_on_the_subtitles_a_project_lifted_is_refused(project):
    write_json(project / "reel-defaults.json", {"meme_layout": {"safe": {"bottom": 600}}})  # a taller app panel: the subtitles go above it
    talk(project)
    overlay(project, "12.0", "60,800,840,440")
    code, out = vp(project, "validate", "edit/4821", ok=False)
    assert code != 0 and "is on the subtitle band" in out, out


def test_a_meme_on_the_subtitles_of_an_ad_is_refused(project):
    e = ad(project)
    vp(project, "add", "edit/4821", "--kind", "meme", "--at", "12.0", "--dur", "1.0", "--what", "w", "--why", "the reason")
    p = load_plan(e)
    p["inserts"][0].update(box=[60, 950, 240, 240], mode="popup")
    write_json(e / "visual_plan.json", {**p, "subtitles_band": [1080, 1248]})
    assert "covers the subtitle band" in vp(project, "validate", "edit/4821", ok=False)[1]


def test_without_subtitles_their_place_is_free(project):
    talk(project, subtitles="none")
    overlay(project, "12.0", "60,1150,840,300")
    assert "subtitle band" not in vp(project, "validate", "edit/4821", ok=False)[1]


# --- a check from another folder ------------------------------------------------------------------------------------

@pytest.mark.parametrize("cmd", ["validate", "md"])
def test_a_check_from_another_folder_uses_the_reels_own_zone(project, tmp_path, cmd):
    write_json(project / "reel-defaults.json", {"meme_layout": {"safe": {"top": 120}}})
    e = talk(project)
    overlay(project, "12.0", "60,140,900,300")
    vp(project, "validate", "edit/4821")
    assert load_plan(e)["inserts"][0]["status"] == "ready"
    other = tmp_path / "remotion"
    other.mkdir()
    _, out = vp(project, cmd, str(e), ok=False, cwd=other)
    assert load_plan(e)["inserts"][0]["status"] == "ready" and "leaves the safe zone" not in out, out


# --- a number and a list in a no-speech reel ------------------------------------------------------------------------

@needs_ffmpeg
def test_a_number_and_a_list_are_blocks_of_the_text(project):
    # the instruction said "a scene of its own", and there is never room for one: the blocks stand back to back
    last = BLOCKS[-1]
    blocks = [BLOCKS[0], {"id": "num", "role": "point", "type": "stat", "lines": ["people hired"], "value": {"to": 12, "suffix": "+"}},
              {"id": "steps", "role": "point", "type": "list", "lines": ["What you get"], "items": ["A plan for the first month", "A person to ask", "A day off"]}, last]
    e = silent_project(project, blocks=blocks, picture=[
        {"from": "start", "to": "block:steps", "shots": [{"source": "office", "start": 0.0, "what": "the office", "why": "the setup"}]},
        {"from": "block:steps", "to": "end", "shots": [{"source": "sunset", "start": 0.0, "what": "the sunset", "why": "no ceiling"}]}])
    vp(project, "script", "edit/s1")
    run_script("cut.py", "edit/s1", cwd=project)
    vp(project, "init", "edit/s1", "--no-speech")
    code, out = vp(project, "validate", "edit/s1", ok=False)
    assert code == 0, out
    num, steps = [i for i in silent_plan(e)["inserts"] if i.get("script") in ("num", "steps")]
    assert (num["type"], num["value"]["to"]) == ("stat", 12) and [x["text"] for x in steps["items"]] == blocks[2]["items"]
    at = [x["t"] for x in steps["items"]]
    assert steps["start"] < at[0] and at[0] + 1.8 - 1e-6 <= at[1] and at[1] + 1.2 - 1e-6 <= at[2] < steps["start"] + steps["dur"]  # each is read before the next
    # the client's number is word for word too: changed in the plan, it is not the brief's any more
    p = silent_plan(e)
    next(i for i in p["inserts"] if i.get("script") == "num")["value"]["to"] = 120
    write_json(e / "visual_plan.json", p)
    assert "not the script word for word" in vp(project, "validate", "edit/s1", ok=False)[1]


@pytest.mark.parametrize("block,why", [({"type": "stat"}, "value"), ({"type": "list", "items": ["one"]}, "items"), ({"type": "chat"}, "type 'chat'")])
def test_a_block_without_its_number_or_items_is_named(project, block, why):
    e = project / "edit" / "s1"
    plan_project(project)
    write_json(e / "script.json", {"blocks": [{"id": "x", "role": "point", "lines": ["people hired"], **block}]})
    code, out = vp(project, "script", "edit/s1", ok=False)
    assert code != 0 and "(x)" in out and why in out, out


@needs_ffmpeg
def test_the_timing_of_a_script_made_before_stays_valid(project):
    from vp_script import script_id
    old = {"blocks": [{"id": "hook", "role": "hook", "lines": ["No income ceiling"]}]}
    assert script_id(old) == "9d631b93e606"


# --- the hook headline ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mode,box", [("overlay", "60,250,900,300"), ("full", None)])
def test_a_scene_over_the_hook_headline_is_named(project, mode, box):
    # both are drawn in the first 2.4 s: two headlines on each other, or one under the scene's field
    e = talk(project)
    vp(project, "add", "edit/4821", "--kind", "scene", "--type", "contrast", "--mode", mode, "--at", "0.5", "--dur", "3.4", "--lines", "Before", "After",
       "--what", "w", "--why", "the reason", "--source", "client", *(["--box", box] if box else []))
    assert "hook headline" not in vp(project, "validate", "edit/4821", ok=False)[1]
    write_json(e / "visual_plan.json", {**load_plan(e), "hook": True, "finish": {"hook": "Hiring in 12 days", "corner": False, "end": None}})  # as `stage --hook` records it
    code, out = vp(project, "validate", "edit/4821", ok=False)
    assert code != 0 and "c01" in out and "hook headline" in out, out


# --- inserts turned on after a plain edit ---------------------------------------------------------------------------

def test_scenes_added_to_an_automatic_plan_can_be_turned_on(project):
    # "no inserts" at the start, a card at step 7: validate sent to init, init refused, and --force lost the card
    e = plan_project(project, {"use_scenes": False, "use_broll": False, "use_memes": False})
    vp(project, "validate", "edit/4821")
    overlay(project, "12.0", "60,300,840,300")
    run_script("reelcfg.py", "save", "edit/4821", "--set", "use_scenes=true", cwd=project)
    code, out = vp(project, "validate", "edit/4821", ok=False)
    assert "run visual_plan.py init" not in out and [i["id"] for i in load_plan(e)["inserts"]] == ["c01"], out


def test_an_empty_automatic_plan_still_asks_for_init(project):
    plan_project(project, {"use_scenes": False, "use_broll": False, "use_memes": False})
    vp(project, "validate", "edit/4821")
    run_script("reelcfg.py", "save", "edit/4821", "--set", "use_scenes=true", cwd=project)
    code, out = vp(project, "validate", "edit/4821", ok=False)
    assert code != 0 and "init" in out


# --- the beats of the music in every format -------------------------------------------------------------------------

@needs_ffmpeg
def test_a_promos_scenes_stand_on_the_beats_of_its_music(project):
    plan_project(project)
    e = project / "edit" / "promo1"
    vp(project, "init", "edit/promo1", "--scenes-only", "--duration", "12", "--brand", "acme")
    run_script("music.py", "--edit", "edit/promo1", "--bpm", 100, cwd=project)
    beats = [b["t"] for b in read(e / "beats.json")["beats"]]
    vp(project, "add", "edit/promo1", "--kind", "scene", "--type", "slogan", "--mode", "full", "--at", "beat:9", "--dur", "3.0", "--lines", "One thought",
       "--what", "w", "--why", "the reason", "--source", "brief")
    assert load_plan(e)["inserts"][0]["start"] == pytest.approx(beats[8], abs=0.002)
    run_script("music.py", "--edit", "edit/promo1", "--bpm", 80, cwd=project)  # another tempo: the scene goes with its beat
    vp(project, "validate", "edit/promo1", ok=False)
    beats = [b["t"] for b in read(e / "beats.json")["beats"]]
    assert load_plan(e)["inserts"][0]["start"] == pytest.approx(beats[8], abs=0.002)
    # music of another length is named before the render, not at the mastering
    assert "music.wav is" in vp(project, "validate", "edit/promo1", "--card", ok=False)[1]


@needs_ffmpeg
def test_a_talking_heads_scene_stands_on_a_beat_and_its_mascot_stays_on_the_words(project):
    e = talk(project)
    run_script("music.py", "--edit", "edit/4821", "--bpm", 100, cwd=project)
    run_script("mascot.py", "plan", "edit/4821", "--pose", "word:called=point_right", cwd=project)
    before = load_plan(e)["mascot"]["track"]
    overlay(project, "beat:9", "60,300,840,300")
    vp(project, "validate", "edit/4821", ok=False)
    p = load_plan(e)
    assert p["inserts"][0]["start"] == pytest.approx(read(e / "beats.json")["beats"][8]["t"], abs=0.002)
    assert [(x["at"], x["t"]) for x in p["mascot"]["track"]] == [(x["at"], x["t"]) for x in before]


# --- the mascot's old place -----------------------------------------------------------------------------------------

def test_a_mascot_that_moved_frees_its_old_place(project):
    e, *_ = mascot_project(project)
    run_script("mascot.py", "plan", "edit/4821", "--pose", "word:resume#1=palm", cwd=project)
    old = {"start": 0.0, "end": 30.0, "box": [60, 719, 416, 541], "what": "mascot", "mascot": True}  # as `stage` writes it
    hand = {"start": 0.0, "end": 3.0, "box": [600, 300, 100, 100], "what": "a sign"}
    write_json(e / "visual_plan.json", {**load_plan(e), "keep_clear": [old, hand]})
    run_script("mascot.py", "plan", "edit/4821", "--at", "750,600", "--scale", "0.5", cwd=project)
    assert load_plan(e)["keep_clear"] == [hand]


# --- a copied or a renamed project ----------------------------------------------------------------------------------

def two_projects(tmp_path):
    import reels_common as rc
    old, copy = tmp_path / "proj", tmp_path / "copy"
    for d in (old, copy):
        (d / "edit").mkdir(parents=True)
        (d / "brands").mkdir()
    write_json(copy / rc.SETTINGS_FILE, {"project_root": str(old)})  # written by the first session as a full path, then copied
    return rc, old, copy


def test_a_copy_of_a_project_works_on_itself(tmp_path, capsys):
    rc, old, copy = two_projects(tmp_path)
    assert rc.project_root(copy / "edit") == copy.resolve()
    assert str(old) in capsys.readouterr().err  # the setting that points elsewhere is named


def test_a_renamed_project_is_found(tmp_path):
    rc, old, copy = two_projects(tmp_path)
    write_json(copy / rc.SETTINGS_FILE, {"project_root": str(tmp_path / "gone")})
    assert rc.project_root(copy) == copy.resolve()


def test_settings_beside_the_pointer_to_the_project_are_read(tmp_path, monkeypatch):
    # one file in the folder where Claude is opened names the project and the rest: only the project was found
    import reels_common as rc
    home = tmp_path / "work"
    (home / "montage" / "edit").mkdir(parents=True)
    write_json(home / rc.SETTINGS_FILE, {"project_root": "montage", "remotion_dir": "../rem", "assets_dir": "lib"})
    monkeypatch.chdir(home)
    assert rc.project_settings() == {"remotion_dir": "../rem", "assets_dir": "lib"}
    monkeypatch.chdir(home / "montage")
    assert rc.project_settings()["assets_dir"] == "lib"
    write_json(home / "montage" / rc.SETTINGS_FILE, {"assets_dir": "own"})  # the project's own file comes first
    assert rc.project_settings() == {"remotion_dir": "../rem", "assets_dir": "own"}


# --- what the plan shows and the video draws ------------------------------------------------------------------------

def test_a_funnel_longer_than_the_kit_draws_is_refused(project):
    talk(project)
    items = json.dumps([{"text": f"step {k}"} for k in range(1, 9)])
    vp(project, "add", "edit/4821", "--kind", "scene", "--type", "word", "--variant", "funnel", "--mode", "full", "--at", "12.0", "--dur", "3.0", "--lines", "The way",
       "--items-json", items, "--what", "w", "--why", "the reason", "--source", "client")
    assert "8 items: a funnel" in vp(project, "validate", "edit/4821", ok=False)[1]


@pytest.mark.parametrize("language,want", [("en", "12,500"), ("ru", "12\u00a0500"), ("de", "12.500")])
def test_the_plan_shows_a_number_as_the_video_writes_it(language, want):
    from vp_scenes import scene_text
    i = {"type": "stat", "text": {"lines": ["a year"]}, "value": {"to": 12500}}
    assert want in scene_text(i, language)
    assert {"en": "3.5%", "ru": "3,5%", "de": "3,5%"}[language] in scene_text({**i, "value": {"to": 3.5, "decimals": 1, "suffix": "%"}}, language)
