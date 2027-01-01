"""The 2027-01-02 review, the files of a person: a copied video folder, a project from someone else, a library clip banned after it was
found, a run that was killed. Each test is the case that went wrong, run as the person would run it."""
import os
import re
import shutil
import subprocess
import sys
import time

import pytest

from conftest import ADDON, CORE, make_video, needs_ffmpeg, run_script, write_json
from test_mascot import mascot_project
from test_passport import staged_reel
from test_plan import load_plan
from test_review_2026_12_23 import BAN, broll, read, talk, validate
from test_review_2026_12_23_sound import end_project


# --- a copy of a video's folder ---------------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_copied_video_folder_leaves_the_first_ones_files_alone(project):
    # "the same, but shorter": edit/4821 copied to edit/4821-b. Its stage wrote the copy's rough cut into public/4821
    e, rem, _ = staged_reel(project)
    video, plan = rem / "public" / "4821" / "video.mp4", rem / "src" / "plans" / "4821.json"
    was = video.read_bytes(), plan.read_bytes()
    b = project / "edit" / "4821-b"
    shutil.copytree(e, b)
    make_video(b / "final.mp4", w=1080, h=1920, dur=1.0, color="red")
    r = run_script("visual_plan.py", "stage", "edit/4821-b", "--remotion", rem, "--props", b / "reelkit-props.json", cwd=project, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (video.read_bytes(), plan.read_bytes()) == was
    assert (rem / "public" / "4821-b" / "video.mp4").read_bytes() == (b / "final.mp4").read_bytes()
    assert read(b / "reelkit-props.json")["video"] == "4821-b/video.mp4" and "copied" in r.stdout + r.stderr


def stage(project, rem, name, *more):
    e = project / "edit" / name
    r = run_script("visual_plan.py", "stage", f"edit/{name}", "--remotion", rem, "--props", e / "reelkit-props.json", *more, cwd=project, check=False)
    return r.returncode, r.stdout + r.stderr


@needs_ffmpeg
@pytest.mark.parametrize("where", ["edit/old/4821", "backup/4821 - Copy/4821"])
def test_a_copy_of_the_same_name_elsewhere_is_stopped(project, where):
    e, rem, again = staged_reel(project)
    video = rem / "public" / "4821" / "video.mp4"
    was = video.read_bytes()
    b = project / where
    shutil.copytree(e, b)
    make_video(b / "final.mp4", w=1080, h=1920, dur=1.0, color="red")
    r = run_script("visual_plan.py", "stage", b, "--remotion", rem, "--props", b / "reelkit-props.json", cwd=project, check=False)
    assert r.returncode != 0 and "is the video of" in r.stderr and "--name" in r.stderr, r.stdout + r.stderr
    assert video.read_bytes() == was
    assert again().returncode == 0  # the first one goes on
    name = re.search(r"--name ([\w-]+)", r.stderr).group(1)  # the advice, followed to the letter
    run_script("visual_plan.py", "stage", b, "--remotion", rem, "--props", b / "reelkit-props.json", "--name", name, cwd=project)
    assert video.read_bytes() == was and (rem / "public" / name / "video.mp4").is_file()
    run_script("visual_plan.py", "stage", b, "--remotion", rem, "--props", b / "reelkit-props.json", cwd=project)  # asked once
    assert video.read_bytes() == was and again().returncode == 0


@needs_ffmpeg
def test_a_renamed_video_and_its_copy_are_told_apart_by_the_person(project):
    # which of the two comes first does not matter: neither takes the files of the other in silence
    e, rem, _ = staged_reel(project)
    video = rem / "public" / "4821" / "video.mp4"
    was = video.read_bytes()
    e.rename(project / "edit" / "yacht")
    shutil.copytree(project / "edit" / "yacht", project / "edit" / "yacht-b")
    make_video(project / "edit" / "yacht-b" / "final.mp4", w=1080, h=1920, dur=1.0, color="red")
    run_script("visual_plan.py", "validate", "edit/yacht", cwd=project, check=False)
    for name in ("yacht", "yacht-b"):
        code, out = stage(project, rem, name)
        assert code != 0 and "--name 4821" in out, out
    assert stage(project, rem, "yacht-b", "--name", "yacht-b")[0] == 0 and video.read_bytes() == was
    assert stage(project, rem, "yacht-b")[0] == 0 and stage(project, rem, "yacht")[0] == 0  # asked once
    assert read(project / "edit" / "yacht" / "reelkit-props.json")["video"] == "4821/video.mp4" and video.read_bytes() == was


@needs_ffmpeg
def test_a_copy_gets_a_code_scene_of_its_own(project):
    from test_codescene import generated_plan
    e, id_, _ = generated_plan(project)
    rem = project / "reels"
    write_json(rem / "package.json", {"name": "reels"})
    (rem / "src").mkdir()
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    run_script("codescene.py", "scaffold", "edit/4821", id_, "--remotion", rem, cwd=project)
    first = next((rem / "src" / "gen").glob("Gen*.tsx"))
    first.write_text(first.read_text(encoding="utf-8") + "\n// drawn by hand\n", encoding="utf-8")
    was = first.read_bytes()
    shutil.copytree(e, project / "edit" / "4821-b")
    r = run_script("codescene.py", "render", "edit/4821-b", id_, "--remotion", rem, cwd=project, check=False)
    assert r.returncode != 0 and "scaffold" in r.stderr
    run_script("codescene.py", "scaffold", "edit/4821-b", id_, "--remotion", rem, cwd=project)
    own = [p for p in (rem / "src" / "gen").glob("Gen*.tsx") if p != first]
    assert len(own) == 1 and "drawn by hand" in own[0].read_text(encoding="utf-8") and first.stem not in own[0].read_text(encoding="utf-8")
    run_script("codescene.py", "scaffold", "edit/4821-b", id_, "--remotion", rem, "--force", cwd=project)
    assert first.read_bytes() == was


@needs_ffmpeg
@pytest.mark.parametrize("renamed", [True, False])
def test_a_scene_in_code_is_never_written_into_another_videos(project, renamed):
    from test_codescene import generated_plan
    e, id_, _ = generated_plan(project)
    rem = project / "reels"
    write_json(rem / "package.json", {"name": "reels"})
    (rem / "src").mkdir()
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    run_script("codescene.py", "scaffold", "edit/4821", id_, "--remotion", rem, cwd=project)
    first = next((rem / "src" / "gen").glob("Gen*.tsx"))
    first.write_text(first.read_text(encoding="utf-8") + "\n// drawn by hand\n", encoding="utf-8")
    was = first.read_bytes()
    make_video(e / "final.mp4", w=1080, h=1920, dur=1.0)
    run_script("visual_plan.py", "stage", "edit/4821", "--remotion", rem, cwd=project)
    if renamed:
        e = e.rename(project / "edit" / "yacht")
    b = project / "edit" / ("yacht-b" if renamed else "old/4821")
    shutil.copytree(e, b)
    r = run_script("codescene.py", "scaffold", b, id_, "--remotion", rem, "--force", cwd=project, check=False)
    assert first.read_bytes() == was
    assert r.returncode != 0 and "--name" in r.stderr, r.stdout + r.stderr
    name = re.search(r"--name ([\w-]+)", r.stderr).group(1)
    run_script("visual_plan.py", "stage", b, "--remotion", rem, "--name", name, "--props", b / "reelkit-props.json", cwd=project)
    from passport import staged_parts
    props = read(b / "reelkit-props.json")
    assert staged_parts(b, props["staged"]["lang"])["plan"] == props["staged"]["plan"]  # the stage is not out of date at once
    run_script("codescene.py", "scaffold", b, id_, "--remotion", rem, cwd=project)
    own = [p for p in (rem / "src" / "gen").glob("Gen*.tsx") if p != first]
    assert len(own) == 1 and "drawn by hand" in own[0].read_text(encoding="utf-8") and first.read_bytes() == was
    run_script("codescene.py", "scaffold", e, id_, "--remotion", rem, cwd=project)  # the first video goes on with its own file
    assert first.read_bytes() == was and len(list((rem / "src" / "gen").glob("Gen*.tsx"))) == 2


@needs_ffmpeg
def test_a_renamed_video_folder_keeps_the_name_its_composition_reads(project):
    e, rem, _ = staged_reel(project)
    new = project / "edit" / "yacht"
    e.rename(new)
    run_script("visual_plan.py", "stage", "edit/yacht", "--remotion", rem, "--props", new / "reelkit-props.json", cwd=project)
    assert read(new / "reelkit-props.json")["video"] == "4821/video.mp4" and not (rem / "public" / "yacht").exists()


# --- a project from another person ------------------------------------------------------------------------------------

WRITES = ["metadata=mode=add:key=x:value=1,metadata=mode=print:file=../out.txt", "curves=red=0/0 1/1:plot=../out.txt",
          "curves=none:0/0:0/0:0/0:0/0:0/0::../out.txt", r"curves=red=0/0 1/1:pl\ot=../out.txt",
          # the name of an option escaped is no name: these are places in the list, and the eighth is plot
          "curves=none:" + ":".join([r"0/0 1/1\\\="] * 5) + r":./a\\\=b.acv:./q\\\=/../../out.txt", "curves=/plot=../out.txt", "curves=none:::::::out",
          # as ffmpeg reads it the quote ends at the second ', a backslash inside quotes is a plain character
          r"eq=contrast='1\',metadata=mode=print:file=../out.txt,null='"]


@needs_ffmpeg
@pytest.mark.parametrize("chain", WRITES)
@pytest.mark.parametrize("where", ["grade", "correct", "source"])
def test_a_color_chain_of_a_cut_list_writes_no_file(project, chain, where):
    end_project(project, 3.0)
    f = project / "edit" / "e1" / "cut.json"
    c = read(f)
    if where == "source":
        c["sources"]["main"]["look"] = {"grade": chain}
    else:
        c["look"] = {where: chain}
    write_json(f, c)
    r = run_script("cut.py", "edit/e1", cwd=project, check=False)
    assert r.returncode != 0 and "look" in r.stderr and "Traceback" not in r.stderr, r.stderr
    assert not (project.parent / "out.txt").exists() and not (project / "edit" / "e1" / "final.mp4").exists()


def test_a_quote_left_open_in_one_chain_does_not_open_the_next_one(project):
    from cut import norm_look
    with pytest.raises(SystemExit, match="quote"):
        norm_look({"correct": "eq=contrast='1", "grade": "drawbox=color='red,metadata=mode=print:file=x,null='"}, project, project)


@pytest.mark.parametrize("chain", [
    "eq=contrast=1.05:saturation=1.04", "unsharp=5:5:0.55:5:5:0.0", "colorchannelmixer=rr=0.97:bb=1.06,eq=gamma=1.1", "pad=iw:ih*2:0:0:color=0xE8DCC0",
    "curves=preset=lighter", "curves=vintage", "curves=red='0/0 0.5/0.58 1/1':blue='0/0 1/0.9'", "lut3d=file=look.cube", "hqdn3d,", None, "",
    "yadif,fftdnoiz", "crop=w='min(iw\\,ih)'", "curves=r='0/0 1/1':interp=pchip"])
def test_the_chains_people_use_still_pass(project, chain):
    from cut import norm_look
    assert norm_look({"grade": chain}, project, project)["grade"] == (chain or "").strip(",")


@needs_ffmpeg
def test_a_mascot_is_taken_only_from_the_remotion_projects_source(project):
    # brand.json of somebody's project named a file beside it: its code went into src/gen/mascots.ts and would run at the render
    _, rem = mascot_project(project)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    f, reg = project / "brands" / "acme" / "brand.json", rem / "src" / "gen" / "mascots.ts"
    was, b = reg.read_bytes(), read(f)
    shutil.copy(rem / "src" / "mascot" / "Sprout.tsx", project / "brands" / "acme" / "friend.tsx")
    shutil.copy(rem / "src" / "mascot" / "Sprout.tsx", rem / "src" / "mascot" / "a';x.tsx")
    for bad in ("../brands/acme/friend.tsx", str(project / "brands" / "acme" / "friend.tsx"), "src/mascot/a';x.tsx"):
        write_json(f, {**b, "mascot": {**b["mascot"], "component": bad}})
        r = run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project, check=False)
        assert r.returncode != 0 and "mascot" in r.stderr and "Traceback" not in r.stderr, r.stderr
        assert "friend" not in reg.read_text(encoding="utf-8") and "';x" not in reg.read_text(encoding="utf-8")
    write_json(f, b)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    assert reg.read_bytes() == was


# --- a library clip banned after it was found -------------------------------------------------------------------------

def library_clip(project):
    """A talk with one B-roll insert and a library with one fitting clip, found by plan-search."""
    lib = project / "lib"
    make_video(lib / "city" / "street.mp4", w=360, h=640, dur=3.0)
    row = {"path": "city/street.mp4", "kind": "visual", "w": 360, "h": 640, "dur": 3.0, "why": "a busy street"}
    write_json(lib / "_catalog" / "catalog.json", [row])
    e = talk(project, library_dirs=["lib"], broll_priority=["local"])
    broll(project, "12.0")
    run_script("footage.py", "plan-search", "edit/4821", "--insert", "b01", "--query", "street", cwd=project)
    assert load_plan(e)["inserts"][0]["candidate"]["id"] == "city/street.mp4"
    return e, lambda **kw: write_json(lib / "_catalog" / "catalog.json", [{**row, **kw}])


@needs_ffmpeg
def test_a_clip_banned_after_the_search_is_not_picked(project):
    e, catalog = library_clip(project)
    catalog(**BAN)
    r = run_script("footage.py", "pick", "edit/4821", "b01", cwd=project, check=False)
    assert r.returncode != 0 and "third-party rights" in r.stderr, r.stderr
    assert load_plan(e)["inserts"][0]["status"] != "ready" and not (e / "inserts" / "b01.mp4").exists()


@needs_ffmpeg
def test_a_clip_banned_after_it_was_picked_stops_the_check(project):
    e, catalog = library_clip(project)
    run_script("footage.py", "pick", "edit/4821", "b01", cwd=project)
    assert "bans" not in validate(project)
    catalog(**BAN)
    assert "error: b01: the library's catalog bans city/street.mp4 for third-party rights" in validate(project)
    (project / "lib").rename(project / "library")  # moved: still the same clip of the catalog
    write_json(e / "reel.json", {**read(e / "reel.json"), "library_dirs": ["library"]})
    assert "error: b01: the library's catalog bans" in validate(project)


# --- a run that was killed --------------------------------------------------------------------------------------------

HOLD = "import sys, time; sys.path.insert(0, sys.argv[1]); {take}; print('in', flush=True); time.sleep(60)"


def holder(take, *args):
    """Another process that holds a lock until it is killed."""
    p = subprocess.Popen([sys.executable, "-c", HOLD.format(take=take), *map(str, args)], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "in"
    return p


@needs_ffmpeg
def test_a_killed_build_does_not_keep_the_next_one_out(project):
    end_project(project, 3.0)
    clips = project / "edit" / "e1" / "clips"
    p = holder("import reels_common as rc; c = rc.locked(sys.argv[2]); c.__enter__()", CORE, clips)
    p.kill()
    p.wait()
    run_script("cut.py", "edit/e1", cwd=project)  # it stopped with "busy" after 30 s
    assert (project / "edit" / "e1" / "final.mp4").is_file()
    assert not list(clips.parent.glob("*.lock"))


def test_a_long_run_keeps_its_lock(project):
    # its file was two hours old: the next build took the lock away from a live one
    import reels_common as rc
    f = project / "edit" / "clips"
    p = holder("import reels_common as rc; c = rc.locked(sys.argv[2]); c.__enter__()", CORE, f)
    try:
        lk = next(project.glob("edit/*.lock"))
        os.utime(lk, (time.time() - 7200,) * 2)
        with pytest.raises(SystemExit, match="busy"):
            with rc.locked(f, timeout=0.5, stale=3600):  # as the add-on 1.9.0 calls it
                pass
    finally:
        p.kill()
        p.wait()
    with rc.locked(f, timeout=5):
        pass


def test_a_disk_without_file_locks_still_works(project, monkeypatch, capsys):
    import errno

    import reels_common as rc

    def refuse(*a):
        raise OSError(errno.ENOLCK, "No locks available")
    monkeypatch.setattr(__import__("msvcrt" if os.name == "nt" else "fcntl"), "locking" if os.name == "nt" else "flock", refuse)
    with rc.editing_json(project / "n.json", {}) as d:
        d["n"] = 1
    assert read(project / "n.json") == {"n": 1} and "no file locks" in capsys.readouterr().err


def test_runs_change_one_file_in_turn(project):
    f = write_json(project / "n.json", {"n": 0})
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import reels_common as rc\n"
            "for _ in range(25):\n with rc.editing_json(sys.argv[2]) as d: d['n'] += 1")
    ps = [subprocess.Popen([sys.executable, "-c", code, str(CORE), str(f)]) for _ in range(4)]
    assert [p.wait(60) for p in ps] == [0] * 4
    assert read(f) == {"n": 100}


def test_a_killed_run_does_not_close_the_add_ons_keys(project, monkeypatch):
    monkeypatch.syspath_prepend(str(ADDON))
    import reels_online as ro
    f = project / "keys.env"
    p = holder("import reels_online as ro; c = ro.file_lock(sys.argv[2]); c.__enter__()", ADDON, f)
    with pytest.raises(TimeoutError, match="busy"):
        with ro.file_lock(f, timeout=0.3):
            pass
    p.kill()
    p.wait()
    with ro.file_lock(f, timeout=5):
        pass
    assert not list(project.glob("*.lock"))


# --- a copied project and the add-on ----------------------------------------------------------------------------------

def test_link_and_unlink_in_a_copied_project_change_the_copy(project):
    old, settings = project, project / "it-reelsmaker.json"
    write_json(settings, {"project_root": str(old)})
    new = project.parent / "copy"
    shutil.copytree(old, new)
    run_script("reels_online.py", "link", cwd=new, scripts=ADDON)
    assert read(new / "it-reelsmaker.json")["online_scripts"] == str(ADDON) and "online_scripts" not in read(settings)
    run_script("reels_online.py", "link", cwd=old, scripts=ADDON)
    run_script("reels_online.py", "unlink", cwd=new, scripts=ADDON)
    assert "online_scripts" not in read(new / "it-reelsmaker.json") and read(settings)["online_scripts"] == str(ADDON)
