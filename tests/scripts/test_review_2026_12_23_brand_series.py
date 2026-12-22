"""The 2026-12-23 review, brands, series and memes: each test is the case that went wrong for a person, run on the fixed code."""
import json
import os
import subprocess
from pathlib import Path

import pytest

import longform as lf
from conftest import ffmpeg, make_video, needs_ffmpeg, needs_pillow, run_script, write_json
from test_longform import series  # noqa: F401 (a fixture)
from test_longform_camera import SRC_H, SRC_W
from test_plan import load_plan
from test_review_2026_12_19 import approved, remotion
from test_review_2026_12_20_assets import index, meme_insert


def read(f):
    return json.loads(Path(f).read_text(encoding="utf-8"))


def picture(path, color, size=(600, 200)):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def new_brand(project, *more):
    r = run_script("brand.py", "new", "--name", "Acme", "--colors", "#0B3D2E,#F2C14E", *more, cwd=project)
    return r.stdout + r.stderr


def logos(project):
    return read(project / "brands" / "acme" / "brand.json")["logos"]


WHITE, DARK = (250, 250, 250), (20, 20, 20)


# --- the brand's logos -----------------------------------------------------------------------------------------------

@needs_pillow
def test_a_photo_in_the_brand_folder_is_not_the_logo(project):
    # a team photo got the corner of every video: its short name came before the logo's
    d = project / "acme-brand"
    picture(d / "photos" / "a1.jpg", DARK, (800, 800))
    picture(d / "photos" / "a2.jpg", WHITE, (800, 800))
    picture(d / "acme-logo-white.png", WHITE)
    out = new_brand(project)
    assert logos(project) == {"on_dark": "assets/acme-logo-white.png"}
    assert not list((project / "brands" / "acme" / "assets").glob("a*.jpg"))
    assert "a1.jpg" in out and "a2.jpg" in out and "brand.py logo acme" in out  # one of them may be the logo: the person says


@needs_pillow
def test_a_new_logo_that_does_not_replace_the_old_one_says_so(project):
    new_brand(project, "--logo", picture(project / "old-logo.png", WHITE))
    new = picture(project / "new-logo.png", (240, 240, 255))
    r = run_script("brand.py", "logo", "acme", new, cwd=project)
    out = r.stdout + r.stderr
    assert logos(project)["on_dark"] == "assets/old-logo.png"  # not replaced without the person's word
    assert "does not draw" in out and "assets/old-logo.png" in out and "--role on_dark" in out
    kept = logos(project)
    run_script("brand.py", "logo", "acme", new, cwd=project)  # the same command again adds nothing
    assert logos(project) == kept
    run_script("brand.py", "logo", "acme", new, "--role", "on_dark", cwd=project)
    assert logos(project)["on_dark"] == "assets/new-logo.png"


@needs_pillow
def test_a_brand_made_again_does_not_warn_about_its_own_logo(project):
    picture(project / "acme-brand" / "acme-logo.png", WHITE)
    new_brand(project)
    out = new_brand(project, "--force")  # finds the logo and the copy of it in the brand
    assert logos(project) == {"on_dark": "assets/acme-logo.png"} and "does not draw" not in out


@needs_pillow
def test_a_brand_with_read_only_files_is_staged_again(project):
    # a logo from a read-only share: its copy in public/ was read-only too, and the changed brand never reached the project
    b = project / "brands" / "acme"
    new_brand(project, "--logo", picture(project / "acme-logo.png", WHITE))
    atlas = picture(b / "assets" / "mascot" / "atlas.png", DARK)
    rig = write_json(b / "assets" / "mascot" / "rig.json", {"atlas": "atlas.png"})
    doc = read(b / "brand.json")
    write_json(b / "brand.json", {**doc, "mascot": {"kind": "atlas", "rig": "assets/mascot/rig.json"}})
    logo, rem = b / "assets" / "acme-logo.png", remotion(project)
    pub = rem / "public" / "brands" / "acme"
    files = {logo: pub / "acme-logo.png", atlas: pub / "mascot" / "atlas.png", rig: pub / "mascot" / "rig.json"}
    try:
        for f in files:
            os.chmod(f, 0o444)
        run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
        os.chmod(logo, 0o644)
        picture(logo, (200, 220, 255))
        os.chmod(logo, 0o444)
        run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
        assert all(there.read_bytes() == f.read_bytes() for f, there in files.items())
    finally:
        for f in [*files, *files.values()]:
            if f.exists():
                os.chmod(f, 0o644)


# --- a series from a long recording ----------------------------------------------------------------------------------

def srt(*lines):
    return lf.cues_from(lf.parse_subtitles("\n\n".join(
        f"{k + 1}\n00:00:{k * 3:02d},000 --> 00:00:{k * 3 + 2:02d},900\n{l}" for k, l in enumerate(lines))))


@pytest.mark.parametrize("lines", [
    ("The question is: how do you hire?", "I look at the numbers first."),
    ("I look at the numbers first.", "The question is: how do you hire?", "And then we wait.", "The question is: who pays for it?"),
    ("Summary: we sold it.", "And the client was happy."),
    ("We tried it for a year.", "Summary: we sold it.", "So here is what I did: I called."),
    (">> The question is: how do you hire?", ">> I look at the numbers first."),
])
def test_a_phrase_with_a_colon_stays_in_the_text(lines):
    cues = srt(*lines)
    assert [c["text"] for c in cues] == [l.lstrip("> ") for l in lines]
    assert not any(c.get("speaker") for c in cues)


@pytest.mark.parametrize("lines, who", [
    (("Host: What do you look for?", "Ben Smith: Numbers.", "The rule is: ask twice.", "Host: Thank you."),
     ["Host", "Ben Smith", "Ben Smith", "Host"]),  # the guest is named once, at the start of a long turn
    (("Welcome to the show.", "Speaker 1: What do you look for?", "Numbers.", "Speaker 1: Thank you."),
     [None, "Speaker 1", "Speaker 1", "Speaker 1"]),
    (("We begin.", ">> Ben: Numbers.", ">> Thank you."), [None, "Ben", None]),
    (("We begin.", "[Ben]: Numbers."), [None, "Ben"]),
])
def test_the_names_of_the_speakers_are_still_read(lines, who):
    cues = srt(*lines)
    assert [c.get("speaker") for c in cues] == who
    assert not any(c["text"].startswith(("Host", "Ben", "Speaker", "[")) for c in cues)


@needs_ffmpeg
def test_a_clip_extracted_again_keeps_its_own_margin_and_edits(series):  # noqa: F811
    project, _, _ = series
    e = approved(project)
    run_script("longform.py", "extract", "edit/talk", "01", "--pad", "5", cwd=project)
    cut = read(e / "cut.json")
    cut["ranges"][0]["start"] += 0.12
    write_json(e / "cut.json", {**cut, "fix_at": [{"at": 1.0, "text": "by hand"}]})
    mine = (e / "cut.json").read_bytes()
    run_script("longform.py", "extract", "edit/talk", "01", cwd=project)
    assert (e / "cut.json").read_bytes() == mine
    run_script("longform.py", "extract", "edit/talk", "01", "--pad", "2", cwd=project)  # another margin asked for: cut anew
    assert (e / "cut.json").read_bytes() != mine


def spoken(*turns):
    """(speaker, from, to) -> words of 0.3 s, one after another."""
    out = []
    for who, t0, t1 in turns:
        n = max(1, round((t1 - t0) / 0.35))
        out += [{"text": f"w{k}", "start": round(t0 + k * 0.35, 3), "end": round(t0 + k * 0.35 + 0.3, 3), "speaker": who} for k in range(n)]
    return out


@pytest.mark.parametrize("turns", [
    [("guest", 0.1, 4.8), ("host", 5.1, 5.4), ("guest", 5.6, 11.9)],   # the host's "wow" opens the piece
    [("host", 0.1, 4.3), ("guest", 4.5, 4.8), ("guest", 5.1, 11.9)],   # the guest starts just before the join
    [("host", 0.1, 0.4), ("guest", 0.6, 4.8), ("guest", 5.1, 11.9)],   # the "wow" opens the video
])
def test_the_camera_does_not_change_twice_within_half_a_second(turns):
    segs = [{"i": 0, "source": "a", "src_start": 0.0, "src_end": 5.0, "out_start": 0.0, "out_dur": 5.0},
            {"i": 1, "source": "b", "src_start": 0.0, "src_end": 7.0, "out_start": 5.0, "out_dur": 7.0}]
    words = [dict(w, seg=int(w["start"] >= 5.0)) for w in spoken(*turns)]
    data = {"step": 0.25, "frame": [25, 340, 1030, 1240], "source": {"w": SRC_W, "h": SRC_H},
            "samples": [{"t": k * 0.25, "faces": [[250, 600, 100, 130, 0.9], [750, 590, 100, 130, 0.9]]} for k in range(48)]}
    _, rows, _, _, _ = lf.camera_plan(Path("."), data, {"duration": 12.0, "segments": segs, "words": words},
                                      {"guest": "left", "host": "right"}, "guest")
    assert min(r["hold"] for r in rows) >= lf.CAM_MIN - 1e-6, [(r["t"], r["hold"], r["who"]) for r in rows]
    assert any(r["t"] == 5.0 and r["who"] == "guest" for r in rows)  # a new piece is always a new shot, on who talks in it


# --- a sticker -------------------------------------------------------------------------------------------------------

def sticker(path, transparent=True):
    """A moving red square, 200x200; around it nothing (or white)."""
    from PIL import Image
    frames = []
    for k in range(6):
        im = Image.new("RGBA", (200, 200), (0, 0, 0, 0) if transparent else (255, 255, 255, 255))
        im.paste((220, 30, 30, 255), (60 + k, 60, 140 + k, 140))
        frames.append(im)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".gif":
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0, disposal=2)
        return path
    for k, im in enumerate(frames):
        im.save(path.with_name(f"_{k}.png"))
    ffmpeg("-framerate", "10", "-i", path.with_name("_%d.png"), "-f", "lavfi", "-t", "0.6", "-i", "sine=frequency=440", "-c:v", "libvpx-vp9",
           "-pix_fmt", "yuva420p", "-auto-alt-ref", "0", "-c:a", "libopus", path)
    for k in range(len(frames)):
        path.with_name(f"_{k}.png").unlink()
    return path


def shown(f, at):
    """The file's picture at a second, as the kit's transparent player reads it."""
    from PIL import Image
    png = f.with_name("_shown.png")
    ffmpeg(*(["-c:v", "libvpx-vp9"] if f.suffix == ".webm" else []), "-ss", at, "-i", f, "-frames:v", "1", "-pix_fmt", "rgba", png)
    with Image.open(png) as im:
        out = im.convert("RGBA")
    png.unlink()
    return out


@needs_ffmpeg
@needs_pillow
@pytest.mark.parametrize("name", ["cat.gif", "cat.webm"])
def test_a_transparent_sticker_has_no_rectangle_around_it(project, name):
    sticker(project / "memes" / name)
    write_json(project / "memes" / "cat.json", {"description": "a surprised cat", "rights": "own"})
    id_ = next(iter(index(project)))
    e = meme_insert(project)
    plan = load_plan(e)
    make_video(e / "final.mp4", 270, 480, dur=plan["duration"], color="gray")
    plan["inserts"][0].update(audio=name.endswith(".webm"), what="a surprised cat", why="the joke", transition_in="cut", transition_out="cut")
    write_json(e / "visual_plan.json", plan)
    run_script("memes.py", "prepare", id_, "--edit", "edit/4821", "--insert", "m01", cwd=project)
    i = load_plan(e)["inserts"][0]
    out = e / i["file"]
    for at in (0, 1.0):  # it is looped to the insert's 1.2 s
        im = shown(out, at)
        assert im.getpixel((5, 5))[3] < 10 and im.getpixel((195, 195))[3] < 10
        r, g, b, a = im.getpixel((100, 100))
        assert a > 245 and r > 180 and g < 80 and b < 80
    streams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out)],
                             capture_output=True, text=True, check=True).stdout.split()
    assert ("audio" in streams) == name.endswith(".webm")
    # the kit plays a file as transparent by this ending (kit/Inserts.tsx), so it has to reach the project with it
    rem = remotion(project)
    run_script("memes.py", "place", "edit/4821", "m01", "--no-face", cwd=project)
    props = e / "props.json"
    run_script("visual_plan.py", "stage", "edit/4821", "--remotion", rem, "--props", props, cwd=project)
    ins = read(props)["inserts"][0]
    assert ins["media"] == "video" and ins["file"].endswith(".webm")
    assert (rem / "public" / ins["file"]).read_bytes() == out.read_bytes()


@needs_ffmpeg
@needs_pillow
def test_a_sticker_with_a_background_stays_an_mp4(project):
    from memes import prepare_meme
    out = prepare_meme(sticker(project / "cat.gif", transparent=False), project / "m01", "popup", 1.0)
    assert out.name == "m01.mp4"
