"""The second part of the 2026-12-19 review (Codex: inserts, the figure, the cover, the spot fix, the master): each test is the
case that went wrong for a person."""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import ADDON, ffmpeg, make_video, needs_ffmpeg, needs_pillow, probe_streams, run_script, write_json
from test_codescene import generated_plan
from test_plan import load_plan, plan_project


def read(f):
    return json.loads(Path(f).read_text(encoding="utf-8"))


def insert(e, id_):
    return next(i for i in load_plan(e)["inserts"] if i["id"] == id_)


def change_insert(e, id_, **fields):
    plan = load_plan(e)
    next(i for i in plan["inserts"] if i["id"] == id_).update(fields)
    write_json(e / "visual_plan.json", plan)


# --- generated inserts ---------------------------------------------------------------------------------------------------

@needs_ffmpeg
@pytest.mark.parametrize("case", ["paid job open", "declined"])
def test_an_old_clip_does_not_take_the_place_of_a_paid_or_declined_one(project, case):
    e, code_id, model_id = generated_plan(project)
    id_ = model_id if case == "paid job open" else code_id
    make_video(e / "generated" / f"{id_}.mp4", 1080, 1920, 2.0, audio=False)
    if case == "declined":
        change_insert(e, id_, status="skipped", fallback="not needed")
    else:
        change_insert(e, id_, gen={**insert(e, id_)["gen"], "engine": "model", "job": {"request_id": "r1", "status": "IN_QUEUE"}})
    before = insert(e, id_)
    r = run_script("codescene.py", "ingest", "edit/4821", cwd=project)
    assert insert(e, id_) == before
    assert case == "declined" or "gen run" in r.stdout


def test_a_declined_insert_is_not_paid_for(project, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(ADDON))
    import genfootage
    e, code_id, model_id = generated_plan(project)
    change_insert(e, code_id, gen={"engine": "model"})  # the other one is still wanted: the run has work to do
    change_insert(e, model_id, status="skipped", fallback="not needed", gen={**insert(e, model_id)["gen"], "engine": "model"})
    monkeypatch.setattr(genfootage, "gen_inserts", lambda plan: [i for i in plan["inserts"] if i.get("source") == "generated"])  # an older core
    genfootage.cmd_run(SimpleNamespace(edit="edit/4821", yes=True))
    assert insert(e, model_id)["status"] == "skipped" and insert(e, code_id)["status"] == "pending"


def test_two_videos_with_ids_alike_have_scenes_of_their_own():
    from codescene import comp_name, comp_of
    names = [comp_name(v, "b01") for v in ("ad-1", "ad_1", "ad1", "Ad1", "a-d1")]
    assert len(set(names)) == 5 and comp_name("4821", "b01") == "Gen4821b01"
    old = {"id": "b01", "gen": {"remotion": {"component": "GenAd1b01"}}}  # a scene written before keeps its name
    assert comp_of({"id": "ad-1"}, old) == "GenAd1b01"


# --- memes and their rights ----------------------------------------------------------------------------------------------

def meme(project, name="cat", **note):
    from PIL import Image
    (project / "memes").mkdir(exist_ok=True)
    Image.new("RGB", (200, 200), (200, 30, 30)).save(project / "memes" / f"{name}.png")
    write_json(project / "memes" / f"{name}.json", note)


def index(project):
    run_script("memes.py", "index", cwd=project)
    from memes import index_path
    return read(index_path(project))


@needs_pillow
def test_rights_taken_back_in_the_note_are_taken_back(project):
    meme(project, rights="own", attribution="by me")
    assert index(project)["cat"]["rights"] == "own"
    meme(project, rights="blocked", attribution="by someone else")
    got = index(project)["cat"]
    assert (got["rights"], got["attribution"]) == ("blocked", "by someone else")
    meme(project, rights="own")
    run_script("memes.py", "change", "cat", "rights=licensed", cwd=project)
    meme(project, rights="cc")
    assert index(project)["cat"]["rights"] == "licensed"  # the person's own edit is kept
    meme(project, rights="blocked")
    assert index(project)["cat"]["rights"] == "blocked"  # but not against a ban


@pytest.fixture
def library_meme(project):
    """A meme of a library with a catalog; its verdicts are given by the test. -> (the catalog's entry, a function that indexes)"""
    from PIL import Image
    lib = project / "assets"
    (lib / "cats").mkdir(parents=True)
    Image.new("RGB", (200, 200), (200, 30, 30)).save(lib / "cats" / "cat.png")
    write_json(project / "it-reelsmaker.json", {"assets_dir": "assets"})
    (project / "memes").mkdir()

    def build(**entry):
        write_json(lib / "_catalog" / "memes.json", {"items": {"cats/cat.png": {"description": "a surprised cat", "emotion": ["surprise"]}}})
        write_json(lib / "_catalog" / "catalog.json", [{"path": "cats/cat.png", "w": 200, "h": 200, **entry}])
        idx = index(project)
        return next(iter(idx)) if idx else None
    return build


def meme_insert(project):
    e = plan_project(project, {"use_memes": True})
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    plan = load_plan(e)
    plan["inserts"] = [{"id": "m01", "kind": "meme", "mode": "popup", "status": "planned", "start": 8.0, "dur": 1.2}]
    write_json(e / "visual_plan.json", plan)
    return e


@needs_pillow
def test_a_catalogs_ban_is_not_lifted_by_an_edit(project, library_meme):
    id_ = library_meme(verdict="no", why="contract expired", rights_block=True)
    r = run_script("memes.py", "change", id_, "rights=own", cwd=project, check=False)
    assert r.returncode != 0 and "lifted there" in r.stderr
    meme_insert(project)
    r = run_script("memes.py", "prepare", id_, "--edit", "edit/4821", "--insert", "m01", cwd=project, check=False)
    assert r.returncode != 0 and "blocked" in r.stderr


@needs_pillow
def test_a_meme_taken_out_of_the_catalog_leaves_the_index(project, library_meme):
    assert library_meme(verdict="ok")
    write_json(project / "assets" / "_catalog" / "memes.json", {"items": {}})
    assert index(project) == {}


@needs_pillow
def test_a_meme_the_brand_said_no_to_is_not_prepared(project, library_meme):
    id_ = library_meme(acme="no", why="too loud for this brand")
    e = meme_insert(project)
    b = project / "brands" / "acme" / "brand.json"
    write_json(b, {**read(b), "asset_verdicts": "acme"})
    r = run_script("memes.py", "prepare", id_, "--edit", "edit/4821", "--insert", "m01", cwd=project, check=False)
    assert r.returncode != 0 and "too loud for this brand" in r.stderr and not (e / "inserts").exists()
    write_json(b, {k: v for k, v in read(b).items() if k != "asset_verdicts"})
    run_script("memes.py", "prepare", id_, "--edit", "edit/4821", "--insert", "m01", cwd=project)


@needs_ffmpeg
@needs_pillow
def test_a_one_frame_meme_shows_itself_on_the_sheet(project):
    from PIL import Image
    meme(project, "a")
    ffmpeg("-f", "lavfi", "-i", "color=red:s=64x64:r=30:d=1", project / "memes" / "b.mp4")
    ffmpeg("-f", "lavfi", "-i", "color=blue:s=64x64:r=30", "-frames:v", "1", project / "memes" / "c.mp4")
    index(project)
    sheet = Image.open(next((project / "memes").rglob("sheet-00.jpg"))).convert("RGB")
    r, g, b = sheet.getpixel((2 * 180 + 90, 90))  # the third one
    assert b > 150 and r < 80


# --- the cut-out figure --------------------------------------------------------------------------------------------------

def figure_engine(shade=255, stop=False):
    """rembg's place: every frame whole (shade 255) or empty (0), packed as matte.py packs it; the frames it got are kept."""
    import matte
    seen = []

    class Engine:
        def __init__(self, a):
            pass

        def check(self, *a):
            return None

        def run(self, src, fps, limit, wait, dst):
            from PIL import Image
            res = src.parent / "out"
            res.mkdir()
            frames = sorted(src.glob("*.jpg"))
            seen[:] = [Image.open(f).convert("L").resize((1, 1)).getpixel((0, 0)) for f in frames]
            for f in frames:
                im = Image.open(f).convert("RGBA")
                im.putalpha(Image.new("L", im.size, shade))
                im.save(res / (f.stem + ".png"))
            subprocess.run([str(x) for x in matte.pack_cmd(fps, ["-i", res / "%05d.png"], dst)], check=True, capture_output=True)
            if stop:
                raise matte.Fail("the figure's box was not computed")
            r = subprocess.run([sys.executable, "-c", matte.BBOX, str(res)], capture_output=True, text=True, check=True)
            return json.loads(r.stdout)

        def cleanup(self):
            pass
    return Engine, seen


def cut_args(**kw):
    return SimpleNamespace(**{"name": "host", "edit": "edit/4821", "video": None, "fps": None, "start": 0.0, "end": 0.5, "width": 144, "dry": False,
                              "model": "u2net", "wait": 1, **kw})


@needs_ffmpeg
@needs_pillow
def test_the_figure_starts_on_the_frame_the_kit_shows_it_on(project, monkeypatch):
    import matte
    e = plan_project(project)
    # every frame has its own gray: 4 levels a frame
    ffmpeg("-f", "lavfi", "-i", "color=black:s=144x256:r=30:d=2", "-vf", "geq=lum='20+N*3':cb=128:cr=128", "-crf", "1", e / "final.mp4")
    Engine, seen = figure_engine()
    first = {}
    for start in (1.0, 1.001, 0.99, 0.0):
        matte.cmd_cut(cut_args(start=start, end=start + 0.5), Engine)
        first[start] = seen[0]
        assert len(seen) == 15
    assert first[1.0] == first[1.001] == first[0.99] > first[0.0]


@needs_ffmpeg
@needs_pillow
def test_a_stopped_or_empty_cut_out_leaves_the_one_before(project):
    import matte
    e = plan_project(project)
    make_video(e / "final.mp4", 144, 256, 2.0)
    matte.cmd_cut(cut_args(), figure_engine()[0])
    webm, meta = e / "matte" / "host.webm", e / "matte" / "host.json"
    before = webm.read_bytes(), meta.read_bytes()
    for engine, why in ((figure_engine(stop=True)[0], "box was not computed"), (figure_engine(shade=0)[0], "no figure was found")):
        with pytest.raises(SystemExit, match=why):
            matte.cmd_cut(cut_args(start=1.0, end=1.8), engine)
        assert (webm.read_bytes(), meta.read_bytes()) == before
    webm.write_bytes(b"another file")
    with pytest.raises(SystemExit, match="matte.py cut again"):
        matte.cmd_place(SimpleNamespace(name="host", edit="edit/4821", layout="review", face=None, side="auto"))


# --- the cover -------------------------------------------------------------------------------------------------------------

@needs_ffmpeg
def test_the_last_frame_can_be_the_cover(project):
    e = plan_project(project)
    ffmpeg("-f", "lavfi", "-i", "color=red:s=90x160:r=30:d=2.95", "-f", "lavfi", "-i", "color=blue:s=90x160:r=30:d=0.05",
           "-filter_complex", "[0][1]concat=n=2:v=1", "-frames:v", "90", project / "r.mp4")
    out = e / "cover.png"
    out.write_bytes(b"the cover before")
    run_script("poster.py", "pick", "edit/4821", "--render", project / "r.mp4", "--t", "3", "-o", out, cwd=project)
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    assert r.stdout[2] > 150 and r.stdout[0] < 80  # blue: the last frame


@needs_ffmpeg
def test_a_one_second_video_has_a_cover_sheet(project):
    plan_project(project)
    make_video(project / "r.mp4", 90, 160, 1.0, audio=False)
    run_script("poster.py", "pick", "edit/4821", "--render", project / "r.mp4", "--sheet", project / "s.jpg", cwd=project)
    assert (project / "s.jpg").is_file()
    r = run_script("poster.py", "pick", "edit/4821", "--render", project / "r.mp4", "--sheet", project / "s.jpg", "--window", "4-6", cwd=project, check=False)
    assert r.returncode != 0 and "1.00 s long" in r.stderr


@needs_ffmpeg
def test_the_second_on_the_sheet_is_the_frame_on_the_sheet(project):
    plan_project(project)
    make_video(project / "r.mp4", 90, 160, 3.0, audio=False)
    r = run_script("poster.py", "pick", "edit/4821", "--render", project / "r.mp4", "--sheet", project / "s.jpg", "--window", "0.001-1.751", cwd=project)
    assert "2: 0.501 s" in r.stdout


def test_a_typed_hook_is_taken_when_it_is_whole(project):
    import poster
    e = plan_project(project)
    hook = {"id": "c01", "kind": "scene", "type": "hook", "variant": "type", "mode": "full", "start": 0.0, "dur": 2.5, "status": "ready",
            "tone": "calm", "text": {"lines": ["Nobody reads the", "whole resume now"]}}
    write_json(e / "visual_plan.json", {"id": "4821", "duration": 30.0, "segments": [], "inserts": [hook]})
    typed = poster.hook_window(e)[0]
    hook["variant"] = "slam"
    write_json(e / "visual_plan.json", {"id": "4821", "duration": 30.0, "segments": [], "inserts": [hook]})
    assert typed >= 1.0 > poster.hook_window(e)[0]  # 32 letters, a letter a frame


# --- the spot fix and the master -----------------------------------------------------------------------------------------

@pytest.fixture
def patch(project, monkeypatch):
    """patch_render.py on a 3 s render with a key frame every second; Remotion's answer is made by ffmpeg."""
    import patch_render as pr
    out = project / "out"
    out.mkdir()
    f = out / "r.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=90x160:r=30:d=3", "-f", "lavfi", "-i", "sine=f=300:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "30",
           "-keyint_min", "30", "-sc_threshold", "0", "-bf", "0", "-c:a", "aac", f)
    real, sound = pr.run, [3.0]

    def run(cmd, cwd=None, what="", **k):
        if "remotion" not in cmd:
            return real(cmd, cwd=cwd, what=what, **k)
        if "--codec=wav" in cmd:
            return real(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=500:d={sound[0]}", cmd[5]], what="sound")
        a, b = (int(x) for x in next(c for c in cmd if c.startswith("--frames=")).split("=")[1].split("-"))
        return real(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-vf", f"select='between(n,{a},{b})',setpts=N/30/TB", "-an", "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", "-crf", "1", "-bf", "0", "-r", "30", cmd[5]], what="patch")
    monkeypatch.setattr(pr, "run", run)
    monkeypatch.setattr(pr, "find_remotion", lambda old, given: project)

    def go(*args, length=3.0):
        sound[0] = length
        monkeypatch.setattr(sys, "argv", ["patch_render.py", str(f), "--comp", "X", *args])
        pr.main()
    return f, go


@needs_ffmpeg
def test_a_fix_outside_the_video_is_refused(patch):
    f, go = patch
    for args in (("--frames", "200-210"), ("--from", "9", "--to", "10")):
        with pytest.raises(SystemExit, match="outside the video"):
            go(*args)


@needs_ffmpeg
def test_new_sound_of_another_length_is_refused(patch):
    f, go = patch
    with pytest.raises(SystemExit, match="a full render is needed"):
        go("--frames", "35-40", "--audio", "rerender", length=5.0)
    go("--frames", "35-40", "--audio", "rerender")
    s = probe_streams(f.with_name("r-patched.mp4"))
    assert abs(float(s["audio"]["duration"]) - 3.0) < 0.1


@needs_ffmpeg
def test_the_render_before_a_fix_is_never_lost(patch, monkeypatch):
    f, go = patch
    before = f.read_bytes()
    with pytest.raises(SystemExit, match="--in-place"):
        go("--frames", "35-40", "-o", str(f))
    assert f.read_bytes() == before
    real = shutil.move

    def full_disk(*a):
        raise OSError("no space left on device")
    monkeypatch.setattr(shutil, "move", full_disk)
    with pytest.raises(OSError):
        go("--frames", "35-40", "--in-place")
    assert f.read_bytes() == before
    monkeypatch.setattr(shutil, "move", real)
    go("--frames", "35-40", "--in-place")
    assert f.with_name("r.prev.mp4").read_bytes() == before != f.read_bytes()


@needs_ffmpeg
@pytest.mark.parametrize("cover", [False, True])
def test_a_master_that_failed_its_checks_does_not_replace_the_good_one(project, monkeypatch, cover):
    import master_audio
    make_video(project / "r.mp4", 90, 160, 2.0)
    ffmpeg("-i", project / "r.mp4", "-frames:v", "1", project / "cover.jpg")
    out = project / "client-master.mp4"
    args = ["master_audio.py", str(project / "r.mp4"), "-o", str(out), "--no-sfx"] + (["--cover", str(project / "cover.jpg")] if cover else [])
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit) as x:
        master_audio.main()
    assert not x.value.code and out.is_file()
    good = out.read_bytes()
    real = master_audio.acceptance
    monkeypatch.setattr(master_audio, "acceptance", lambda *a, **k: (real(*a, **k)[0], ["the loudness is off"]))
    with pytest.raises(SystemExit) as x:
        master_audio.main()
    assert x.value.code and out.read_bytes() == good and (project / "client-master-rejected.mp4").is_file()


# --- the library and the storyboard --------------------------------------------------------------------------------------

@needs_ffmpeg
@needs_pillow
def test_a_transparent_webm_is_catalogued_as_transparent(project):
    import matte
    from PIL import Image
    from library_catalog import visual_info
    for k in range(6):
        Image.new("RGBA", (64, 64), (255, 0, 0, 0)).save(project / f"{k:05d}.png")
    f = project / "figure.webm"
    subprocess.run([str(x) for x in matte.pack_cmd(30, ["-i", project / "%05d.png"], f)], check=True, capture_output=True)
    info = visual_info(f)
    assert info["alpha"] is True and info["bg"] == "transparent"


@needs_ffmpeg
@needs_pillow
def test_two_folders_have_two_overview_sheets(project):
    from PIL import Image
    for d in ("a/b", "a_b", "top", "."):
        (project / "assets" / d).mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 64), (9, 9, 9)).save(project / "assets" / d / "pic.png")
    write_json(project / "it-reelsmaker.json", {"assets_dir": "assets"})
    run_script("library_catalog.py", cwd=project)
    assert len(list((project / "assets" / "_catalog" / "sheets").glob("*.jpg"))) == 4


def test_a_storyboard_of_graphics_taken_off_does_not_stay(project):
    e = plan_project(project)
    write_json(e / "reelkit-props.json", {"captions": read(e / "captions.json"), "brand": {}, "scenes": []})
    bd = e / "board"
    bd.mkdir()
    for n in ("board.md", "board-01.jpg"):
        (bd / n).write_bytes(b"the old one")
    run_script("board.py", "edit/4821", cwd=project)
    assert not list(bd.glob("board*"))
