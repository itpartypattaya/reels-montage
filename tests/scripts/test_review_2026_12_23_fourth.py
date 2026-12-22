"""The third reading of the 2026-12-23 fixes (colors, brands, series, stickers). Each test is the case that went wrong."""
import argparse
import re
import subprocess

import pytest

from conftest import ffmpeg, make_video, needs_ffmpeg, needs_pillow, run_script, write_json
from test_mascot import mascot_project, validate as check
from test_plan import load_plan
from test_review_2026_12_23 import read, talk
from test_review_2026_12_23_brand_series import WHITE, logos, new_brand, picture, srt
from test_review_2026_12_23_picture import alike, broll, marks, needs_zscale, new_clip, phone, recording, screen, search, simple_cut
from test_review_2026_12_23_plan import overlay, vp
from test_review_2026_12_23_third import music


@pytest.mark.parametrize("lines, who", [
    (("Welcome to the show.", "Host: What do you look for?", "Guest: Numbers.", "And people.", "Host: Thank you."),
     [None, "Host", "Guest", "Guest", "Host"]),  # the guest is named once, and the file does not open with a name
    (("Welcome to the show.", "Host: What do you look for?", "The rule is: ask twice.", "Host: Thank you."),
     [None, "Host", "Host", "Host"]),
])
def test_a_guest_named_once_is_not_taken_for_the_host(lines, who):
    # the camera of a two-shot frames the one who speaks: the guest's answer was the host's
    cues = srt(*lines)
    assert [c.get("speaker") for c in cues] == who
    assert not any(c["text"].startswith(("Host:", "Guest:")) for c in cues)


@needs_ffmpeg
def test_a_search_by_name_that_found_nothing_leaves_the_code_scene_the_persons_own(project):
    broll(project, source="generated")
    search(project)
    search(project, "--insert", "b01")  # tried once: no footage
    new_clip(project)
    out, i = search(project, "--retry")
    assert i["status"] == "pending" and i["source"] == "generated" and "candidate" not in i, out


@needs_ffmpeg
def test_a_mascot_is_checked_against_the_subtitles_of_the_ad_the_reel_became(project):
    # scenes and memes were checked against the lifted subtitles, the mascot against the old place of them
    import mascot_plan as mp
    e, _ = mascot_project(project)
    d = project / "brands" / "acme"
    (_, h), (_, ay) = (mp.geometry(read(d / "brand.json"), d)[0][k] for k in ("box", "anchor"))
    run_script("mascot.py", "plan", e, "--at", f"300,{1255 - int(h - ay)}", "--scale", "1", cwd=project)  # by hand, right above them
    write_json(e / "visual_plan.json", {**load_plan(e), "subtitles_band": [1290, 1458]})  # staged as an ordinary reel
    assert "on the subtitle band" not in check(project, e).stdout
    run_script("reelcfg.py", "save", e, "--set", "profile=ad", cwd=project)
    r = check(project, e)
    assert r.returncode == 1 and re.search(r"mascot .*on the subtitle band", r.stdout), r.stdout


@needs_ffmpeg
def test_an_item_on_a_beat_without_its_music_is_named(project):
    # the scene stands on a word, its items on beats: they stayed at the seconds of music that is gone
    e = talk(project)
    music(project, 100)
    overlay(project, "12.0", "60,300,840,300")
    p = load_plan(e)
    p["inserts"][0]["items"] = [{"text": "a", "t": 12.6, "at": "beat:22"}, {"text": "b", "t": 13.2, "at": "beat:23"}]
    write_json(e / "visual_plan.json", p)
    assert "there is no edit/4821/beats.json" not in vp(project, "validate", "edit/4821", ok=False)[1]
    (e / "beats.json").unlink()
    code, out = vp(project, "validate", "edit/4821", ok=False)
    assert code != 0 and "c01" in out and "beat:22" in out and "beat:23" in out, out


@needs_pillow
def test_a_logo_put_in_its_role_leaves_the_spare_name(project):
    new_brand(project, "--logo", picture(project / "old-logo.png", WHITE))
    new = picture(project / "new-logo.png", (240, 240, 255))
    run_script("brand.py", "logo", "acme", new, cwd=project)
    run_script("brand.py", "logo", "acme", new, "--role", "on_dark", cwd=project)
    assert logos(project) == {"on_dark": "assets/new-logo.png"}
    run_script("brand.py", "logo", "acme", new, "--role", "mark_on_dark", cwd=project)  # one file for two places is the person's choice
    assert logos(project) == {"on_dark": "assets/new-logo.png", "mark_on_dark": "assets/new-logo.png"}


# --- the reading by a third model ----------------------------------------------------------------------------------------

def strip(f, y, t=0.1):
    """The colors of a 100 px strip of the frame at height y, as a player shows them."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(f), "-frames:v", "1", "-vf",
                        f"crop=iw:100:0:{y},scale=9:1:flags=area,format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True)
    return [tuple(r.stdout[k * 9 + 3:k * 9 + 6]) for k in range(3)]


@needs_ffmpeg
@needs_zscale
@pytest.mark.parametrize("kw", [{"fit": "contain"}, {"fit": "contain", "strict": True, "move": "none"},
                                {"fit": "contain", "strict": True, "move": "push"}, {"strict": True, "move": "push"}])
def test_a_wide_hdr_clip_moves_and_stands_on_its_own_colors(project, kw):
    # whole on its blurred backdrop: the backdrop was darkened in HDR values (187 for 212), and with a move ffmpeg refused the clip
    import footage
    got = {}
    for kind in ("sdr", "hlg"):
        f = phone(project / f"{kind}-up.mp4", kind)
        wide = project / f"{kind}.mp4"  # an odd height once it is scaled to the frame's width
        ffmpeg("-i", f, "-vf", "crop=270:102", "-c:v", "libx264", "-crf", "4", wide)
        out = project / f"{kind}-shot.mp4"
        footage.prepare(wide, out, 0.3, 0.2, **kw)
        assert marks(out) == {"bt709"} or kind == "sdr"
        got[kind] = strip(out, 910), strip(out, 200)
    alike(got["hlg"][0], got["sdr"][0])
    assert all(abs(a - b) <= 20 for g, w in zip(got["hlg"][1], got["sdr"][1]) for a, b in zip(g, w)), got


@needs_ffmpeg
def test_the_hole_between_picture_shots_shows_the_screen_at_its_time(project):
    # after the picture block the source's own video goes on under its sound: the next change of the screen came at once
    recording(project / "a.mp4")
    e = simple_cut(project, "a.mp4", ranges=((1.6, 2.9),),
                   picture=[{"from": 0.0, "to": 0.4, "shots": [{"source": "a", "start": 0.2, "what": "the screen", "why": "shown"}]}])
    run_script("cut.py", "edit/h1", cwd=project)
    seen = screen(e / "final.mp4")
    assert seen[12:] == "." * 15 + "#" * 12, seen


@needs_ffmpeg
def test_a_meme_may_stand_where_subtitles_that_are_off_would_be(project):
    # the check allowed the place, the placer kept to a band of subtitles nobody draws
    from PIL import Image
    from test_plan import faces_json
    e = talk(project, use_memes=True, subtitles="none")
    make_video(e / "final.mp4", w=270, h=480, dur=14.0)
    (project / "memes").mkdir()
    Image.new("RGB", (400, 400), (200, 30, 30)).save(project / "memes" / "cat.png")
    write_json(project / "memes" / "cat.json", {"description": "cat", "rights": "own"})
    run_script("memes.py", "index", cwd=project)
    faces_json(e, [150, 230, 700, 560])
    run_script("visual_plan.py", "add", "edit/4821", "--kind", "meme", "--at", "12.0", "--dur", "1.2", "--what", "cat", "--why", "y", cwd=project)
    run_script("memes.py", "prepare", "cat", "--edit", "edit/4821", "--insert", "m01", cwd=project)
    r = run_script("memes.py", "place", "edit/4821", "m01", "--slot", "low-left", cwd=project)
    box = load_plan(e)["inserts"][0]["box"]
    assert box[1] + box[3] > 1290, (box, r.stdout)
    assert "subtitle" not in vp(project, "validate", "edit/4821", ok=False)[1]


@needs_ffmpeg
def test_a_scene_or_a_pose_on_music_that_is_gone_is_not_ready(project):
    e = talk(project)
    music(project, 100)
    overlay(project, "beat:22", "60,300,840,300")
    run_script("mascot.py", "plan", "edit/4821", "--pose", "word:called=point_right", cwd=project)
    p = load_plan(e)
    p["mascot"]["track"][0].update(at="beat:9")
    write_json(e / "visual_plan.json", p)
    vp(project, "validate", "edit/4821", ok=False)
    assert load_plan(e)["inserts"][0]["status"] == "ready"
    (e / "beats.json").unlink()
    out = vp(project, "validate", "edit/4821", ok=False)[1]
    assert load_plan(e)["inserts"][0]["status"] == "planned", out  # "ready" went into the render with stage --force
    assert "mascot" in out and "beat:9" in out, out


def test_a_code_scene_that_did_not_render_has_no_clip(project, monkeypatch):
    # pending, with the clip of the render before in the plan: a search for footage passed it by as an insert that has its file
    import codescene
    e = broll(project, source="generated", status="ready", file="inserts/b01.mp4")
    (e / "inserts").mkdir()
    (e / "inserts" / "b01.mp4").write_bytes(b"old")
    write_json(project / "reels" / "package.json", {})
    monkeypatch.chdir(project)
    monkeypatch.setattr(codescene.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "broken scene"))
    a = argparse.Namespace(edit="edit/4821", insert="b01", remotion="reels")
    with pytest.raises(SystemExit):
        codescene.cmd_render(a)
    i = load_plan(e)["inserts"][0]
    assert i["status"] == "pending" and not i.get("file")
