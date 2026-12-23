"""The 2026-12-23 review, the render and the files it makes: Remotion gets the arguments whole whatever is in the names of the folders, an
earlier result is never taken for the new one, and a step that fails leaves the good file it was to replace."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import ffmpeg, make_video, needs_ffmpeg, needs_pillow, run_script, write_json
from test_passport import rendered, staged_reel
from test_plan import load_plan, plan_project
from test_review_2026_12_20_assets import meme, meme_insert, index, patch  # noqa: F401 (patch is a fixture)
from test_review_2026_12_23 import read

STAND_IN = """import json, os, shutil, sys
a = sys.argv[1:]
with open(os.environ["NPX_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"args": a, "cwd": os.getcwd()}) + "\\n")
out = a[4]
if "--sequence" in a:
    open(os.path.join(out, "element-0.jpeg"), "wb").write(b"jpg")
else:
    shutil.copyfile(os.environ["NPX_CLIP"], out)
"""


@pytest.fixture
def npx(tmp_path, monkeypatch):
    """A stand-in for npx on PATH, the same kind of file as the real one: on Windows a npx.cmd that hands its arguments on with %*, so
    the real cmd.exe reads them. It writes down what reached it and copies a clip as "the render". -> the list of its runs"""
    b = tmp_path / "bin"
    b.mkdir()
    (b / "npx.py").write_text(STAND_IN, encoding="utf-8")
    if sys.platform == "win32":
        (b / "npx.cmd").write_text(f'@ECHO off\r\nSETLOCAL\r\n"{sys.executable}" "%~dp0\\npx.py" %*\r\n', encoding="mbcs")
    else:
        (b / "npx").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{b}/npx.py" "$@"\n', encoding="utf-8")
        (b / "npx").chmod(0o755)
    clip, log = tmp_path / "clip.mp4", tmp_path / "npx.log"
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=1080x1920:r=30:d=2", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "30", "-bf", "0", clip)
    for k, v in (("PATH", f"{b}{os.pathsep}{os.environ['PATH']}"), ("NPX_LOG", str(log)), ("NPX_CLIP", str(clip))):
        monkeypatch.setenv(k, v)
    return lambda: [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.is_file() else []


@needs_ffmpeg
@pytest.mark.parametrize("name", ["R&D", "%OS% 100% ^(1) & съёмка"])
def test_a_folder_of_any_name_can_be_rendered(tmp_path, monkeypatch, npx, name):
    # a project in R&D: cmd.exe took the & for the end of the command and ran the rest of the path as another one
    import board
    import kit
    import patch_render as pr
    project = tmp_path / name
    e = plan_project(project, {"use_broll": True, "use_code_scenes": True})
    monkeypatch.chdir(project)
    rem = project / "reels"
    (rem / "src").mkdir(parents=True)
    write_json(rem / "package.json", {"name": "rem"})
    props = write_json(e / "reelkit-props.json", {"captions": {"duration": 2}})

    assert kit.main(["render", "edit/4821", "--remotion", "reels"]) == 0
    out = rem / "out" / "4821.mp4"
    assert out.is_file() and read(e / "render.json")["ok"] is True
    assert kit.main(["still", "edit/4821", "--remotion", "reels", "--frame", "5"]) == 0
    board.render_frames(rem, "ReelKit", props, 1, e / "board" / "frames", 0.3334)

    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    run_script("visual_plan.py", "add", "edit/4821", "--kind", "broll", "--at", "2.0", "--dur", "1.0", "--what", "w", "--why", "y", "--source", "generated", cwd=project)
    run_script("codescene.py", "render", "edit/4821", "b01", "--remotion", rem, cwd=project)
    assert load_plan(e)["inserts"][0]["status"] == "ready"

    inline = '{"title": "R&D \\"100%\\"", "n": 1}'
    monkeypatch.setattr(sys, "argv", ["patch_render.py", str(out), "--comp", "X&echo INJECTED>pwned.txt", "--frames", "0-59", "--props", inline])
    pr.main()

    kitr, still, board_, scene, patched = npx()
    assert all(Path(r["cwd"]).samefile(rem) for r in npx())
    assert kitr["args"][:6] == ["--no", "remotion", "render", "ReelKit", str(out), f"--props={props}"]
    assert still["args"][2:6] == ["still", "ReelKit", str(e / "verify" / "still-ReelKit-5.png"), f"--props={props}"]
    assert board_["args"][4] == str(e / "board" / "frames") and f"--props={props}" in board_["args"]
    assert scene["args"][3:5] == ["Gen4821b01", str(e / "generated" / "b01.part.mp4")]
    assert patched["args"][3] == "X&echo INJECTED>pwned.txt" and f"--props={inline}" in patched["args"]
    assert not list(project.rglob("pwned.txt"))


def test_a_path_given_to_remotion_keeps_its_slashes(project, monkeypatch):
    import kit
    e = plan_project(project)
    rem = project / "rem"
    (rem / "src").mkdir(parents=True)
    write_json(rem / "package.json", {})
    write_json(e / "reelkit-props.json", {"captions": {"duration": 30}})
    got = []
    monkeypatch.setattr(kit, "run_logged", lambda cmd, *a, **k: got.append(cmd) or 1)
    home = r"C:\Users\me" if sys.platform == "win32" else "/home/me"
    one, two = os.path.join(home, "browser"), os.path.join(home, "my pub")
    with pytest.raises(SystemExit):
        kit.main(["still", "edit/4821", "--remotion", "rem", "--frame", "1", f'--extra=--browser-executable={one} --public-dir="{two}" --log=verbose'])
    assert got[0][-3:] == [f"--browser-executable={one}", f"--public-dir={two}", "--log=verbose"]


# --- what was made before is not the new one --------------------------------------------------------------------------

def test_a_render_cut_off_half_way_is_not_the_last_good_one(project, monkeypatch):
    # the laptop fell asleep: render.json still said "ok" of the video before, and the cover and the master were made of it
    import kit
    import poster
    from passport import render_state
    e, rem, stage = staged_reel(project)
    go = rendered(project, monkeypatch)
    assert go() == (0, True) and poster.last_render(e)
    good = read(e / "render.json")

    def missing(*a, **k):
        raise OSError("no npx")
    monkeypatch.setattr(kit, "run_logged", missing)
    assert "cannot run npx" in go()[0] and read(e / "render.json") == good  # nothing was started

    def killed(cmd, *a, **k):
        Path(cmd[5]).write_bytes(b"half")
        raise KeyboardInterrupt
    monkeypatch.setattr(kit, "run_logged", killed)
    with pytest.raises(KeyboardInterrupt):
        go()
    assert poster.last_render(e) is None and render_state(e)[0] == "failed" and "cut off" in render_state(e)[1]
    r = run_script("poster.py", "pick", "edit/4821", "-o", "cover.jpg", cwd=project, check=False)
    assert r.returncode != 0 and "cut off before its end" in r.stderr
    assert rendered(project, monkeypatch)() == (0, True) and poster.last_render(e) and "unfinished" not in read(e / "render.json")


@pytest.mark.parametrize("size", [1, 4 << 20])
def test_a_rough_cut_of_the_same_size_is_another_rough_cut(project, monkeypatch, size):
    e, rem, stage = staged_reel(project)
    (e / "final.mp4").write_bytes(b"a" * size)
    assert stage().returncode == 0
    go = rendered(project, monkeypatch)
    assert go() == (0, True)
    (e / "final.mp4").write_bytes(b"a" * (size // 2) + b"b" * (size - size // 2))  # graded again: another picture, the same bytes in number
    code, ran = go()
    assert not ran and "the rough cut's file" in code
    assert stage().returncode == 0 and go() == (0, True)


def test_props_of_an_older_version_are_not_called_stale(project, monkeypatch):
    # they know the size of the rough cut alone: an update must not ask to stage and render every video again
    from passport import render_note
    e, rem, stage = staged_reel(project)
    go = rendered(project, monkeypatch)
    f = e / "reelkit-props.json"
    old = read(f)
    old["staged"]["media"] = (e / "final.mp4").stat().st_size
    write_json(f, old)
    assert go() == (0, True)
    assert stage().returncode == 0 and render_note(e, rem / "out" / "4821.mp4") is None
    write_json(f, old)
    (e / "final.mp4").write_bytes(b"another cut")
    assert "the rough cut's file" in go()[0]


@needs_ffmpeg
def test_a_patch_from_an_old_stage_is_refused(project, patch, monkeypatch):  # noqa: F811
    # the word was corrected in the plan and the stage forgotten: the old frames were drawn again and "done" was said
    f, go = patch
    e, rem, stage = staged_reel(project)
    args = ("--frames", "35-40", "--props", str(e / "reelkit-props.json"))
    go(*args)
    b = project / "brands" / "acme" / "brand.json"
    write_json(b, {**read(b), "tagline": "Another line"})
    with pytest.raises(SystemExit, match="not patched: .*staged before the last changes.*--stale-props"):
        go(*args)
    go(*args, "--stale-props")
    assert "warning: reelkit-props.json was staged before" in run_script("board.py", "edit/4821", cwd=project).stdout


# --- a step that fails keeps the file before -------------------------------------------------------------------------

@needs_ffmpeg
@needs_pillow
@pytest.mark.parametrize("kind", ["png", "mp4"])
def test_a_meme_prepared_again_in_vain_keeps_the_one_before(project, monkeypatch, kind):
    import memes
    from PIL import Image
    meme(project)
    if kind == "mp4":
        (project / "memes" / "cat.png").unlink()
        make_video(project / "memes" / "cat.mp4", 320, 320, 1.0, audio=False)
    index(project)
    e = meme_insert(project)
    prepare = ("memes.py", "prepare", "cat", "--edit", "edit/4821", "--insert", "m01")
    run_script(*prepare, cwd=project)
    made = e / "inserts" / f"m01.{kind}"
    good, plan = made.read_bytes(), load_plan(e)

    def disk_full(self, f, *a, **k):
        Path(f).write_bytes(b"half")
        raise OSError("No space left on device")

    def broke(args, *a, **k):
        if args[0] == "ffmpeg" and str(args[-1]).endswith(kind):
            Path(args[-1]).write_bytes(b"half")
            raise RuntimeError("ffmpeg failed")
        return run(args, *a, **k)
    run = memes.run
    monkeypatch.setattr(Image.Image, "save", disk_full)
    monkeypatch.setattr(memes, "run", broke)
    monkeypatch.setattr(sys, "argv", list(prepare))
    with pytest.raises(SystemExit, match="cat: memes/cat.* was not prepared"):
        memes.main()
    assert made.read_bytes() == good and load_plan(e) == plan and [p.name for p in made.parent.iterdir()] == [made.name]


@needs_ffmpeg
@needs_pillow
def test_a_cover_baked_in_vain_keeps_the_file_before(project, monkeypatch):
    import poster
    from PIL import Image
    make_video(project / "render.mp4", 360, 640, 1.0)
    Image.new("RGB", (360, 640), (200, 30, 30)).save(project / "cover.png")
    out = project / "baked.mp4"
    out.write_bytes(b"the version before")
    run_script("poster.py", "bake", "render.mp4", "--cover", "cover.png", "-o", "baked.mp4", cwd=project)

    def pixel(f, n):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"select=eq(n\\,{n}),scale=1:1", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt",
                              "rgb24", "-"], capture_output=True, check=True).stdout
        return list(raw)
    first, second = pixel(out, 0), pixel(out, 1)
    assert first[0] > 150 and max(first[1:]) < 80  # frame 0 is the cover, and only it
    assert max(abs(a - b) for a, b in zip(second, pixel(project / "render.mp4", 1))) < 12
    out.write_bytes(b"the version before")
    monkeypatch.setattr(poster, "psnr", lambda a, b: 5.0)  # another encoder: the check of the result does not pass
    monkeypatch.setattr(sys, "argv", ["poster.py", "bake", "render.mp4", "--cover", "cover.png", "-o", "baked.mp4"])
    with pytest.raises(SystemExit) as x:
        poster.main()
    assert x.value.code == 1 and out.read_bytes() == b"the version before" and not list(project.glob("*.new.*"))


# --- small ones --------------------------------------------------------------------------------------------------------

@needs_pillow
def test_a_ban_in_the_note_is_not_lifted_by_an_edit(project):
    meme(project, rights="blocked", description="a star")
    index(project)
    r = run_script("memes.py", "change", "cat", "rights=own", cwd=project, check=False)
    assert r.returncode != 0 and "lifted there" in r.stderr
    assert "cat" not in run_script("memes.py", "search", "star", cwd=project).stdout
    meme(project, rights="own", description="a star")
    assert index(project)["cat"]["rights"] == "own"


@needs_ffmpeg
def test_a_wrong_number_for_a_clip_is_a_message(project):
    (project / "bad.mp4").write_bytes(b"not a video")
    make_video(project / "ok.mp4", 360, 640, 1.0, audio=False)
    for args, why in ((["ok.mp4", "--speed", "0"], "above 0"), (["ok.mp4", "--focus", "left"], "0.5,0.4"), (["bad.mp4"], "was not prepared")):
        r = run_script("footage.py", "prepare", *args, "--out", "out.mp4", "--dur", "0.5", cwd=project, check=False)
        assert r.returncode != 0 and why in r.stderr and "Traceback" not in r.stderr, r.stderr
    run_script("footage.py", "prepare", "ok.mp4", "--speed", "1.5", "--focus", "0.2,0.9", "--out", "out.mp4", "--dur", "0.5", cwd=project)


@needs_ffmpeg
def test_a_scan_of_one_clip_keeps_the_hints_about_the_others(project):
    pytest.importorskip("numpy")
    e = project / "edit" / "v1"
    for n in ("a", "b"):
        make_video(project / f"{n}.mp4", 270, 480, 2.0, audio=False)
    write_json(e / "cut.json", {"fps": 30, "sources": {n: {"file": str(project / f"{n}.mp4")} for n in ("a", "b")}})
    scan = ("picture.py", "scan", "--edit", "edit/v1", "--no-faces")
    run_script(*scan, "a.mp4", cwd=project)
    assert len(read(e / "picture_scan.json")["sources"]) == 1  # nothing was there to lose
    run_script(*scan, cwd=project)
    whole = read(e / "picture_scan.json")
    assert len(whole["sources"]) == 2
    out = run_script(*scan, "a.mp4", cwd=project).stdout
    assert read(e / "picture_scan.json") == whole and "stays as it was" in out


def test_options_that_do_nothing_are_not_offered(project):
    for cmd, gone in (("stage", "--copy-video"), ("add", "--position")):
        assert gone not in run_script("visual_plan.py", cmd, "--help", cwd=project).stdout
