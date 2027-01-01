"""The 2027-01-02 review, the last third of Codex's list: a series, a brand, memes and the kit."""
import json
import os
import re

import pytest

from conftest import CORE, needs_ffmpeg, needs_pillow, run_script, write_json
from test_codescene import generated_plan
from test_longform import cards, check, series  # noqa: F401 (series is a fixture)
from test_mascot_atlas import brand, character, run_atlas, sheet  # noqa: F401 (brand is a fixture)
from test_passport import rendered, staged_reel
from test_plan import load_plan, plan_project
from test_review_2026_12_20_assets import index
from test_review_2026_12_23 import BAN, read


@pytest.mark.parametrize("extra", ["--frames  0-29", "--frames=0-29", '"--frames" 0-29'])
def test_a_piece_is_known_however_it_is_written(project, monkeypatch, extra):
    # two spaces: 30 frames got the name of the whole video and its record
    e, _, _ = staged_reel(project)
    go = rendered(project, monkeypatch)
    assert go() == (0, True)
    was = (e / "render.json").read_bytes()
    assert go("--extra=" + extra) == (0, True)
    assert (e / "render.json").read_bytes() == was and list((project / "rem" / "out").glob("*-frames-0-29.mp4"))


def test_subtitles_of_another_recording_of_the_same_size_do_not_fit(project):
    import longform as lf
    from reels_common import file_identity
    for name in "ab":
        (project / f"{name}.mp4").write_bytes(name.encode() * 1000)
    m = {"source": {"file": "b.mp4"}}
    assert lf.of_another(None, m, {"source_identity": file_identity(project / "a.mp4")})
    (project / "b.mp4").write_bytes(b"a" * 1000)  # a copy of it
    assert not lf.of_another(None, m, {"source_identity": file_identity(project / "a.mp4")})


@needs_ffmpeg
def test_the_sheet_names_what_was_left_out_after_the_check(series):  # noqa: F811
    project, _, _ = series
    cards(project, [{"id": "01", "parts": [{"from_words": "I look at numbers first", "to_words": "for the result.", "near": 11}]}])
    check(project)
    f = project / "edit" / "talk" / "clips.json"
    write_json(f, {**read(f), "excluded": [{"start": 12, "end": 14, "why": "NDA"}]})
    run_script("longform.py", "sheet", "edit/talk", cwd=project)
    text = (project / "edit" / "talk" / "series.md").read_text(encoding="utf-8")
    assert "IN AN EXCLUDED STRETCH" in text and re.search(r"⛔ .*inside the excluded stretch", text)


@needs_ffmpeg
def test_a_transcript_cut_short_is_named(series):  # noqa: F811
    project, _, _ = series
    (project / "bad.json").write_text('{"words":[', encoding="utf-8")
    r = run_script("longform.py", "import", "edit/talk", "bad.json", cwd=project, check=False)
    assert r.returncode != 0 and "bad.json: not valid JSON (line 1" in r.stderr and "Traceback" not in r.stderr


@needs_pillow
def test_a_ban_holds_under_every_name_and_in_every_catalog(project):
    from PIL import Image
    lib = project / "memes"
    (lib / "cats").mkdir(parents=True)
    Image.new("RGB", (200, 200), (200, 30, 30)).save(lib / "cats" / "cat.png")
    plan_project(project)
    write_json(project / "it-reelsmaker.json", {"assets_dir": "memes"})
    note = lib / "cats" / "cat.json"
    write_json(note, {"description": "a surprised cat", "rights": "blocked"})
    write_json(lib / "_catalog" / "memes.json", {"items": {"cats/cat.png": {"description": "a surprised cat", "emotion": []}}})
    row = {"path": "cats/cat.png", "w": 200, "h": 200, "why": "a cat"}
    write_json(lib / "_catalog" / "catalog.json", [row])
    import memes
    both = index(project)
    assert len(both) == 2
    now = lambda s=None: {m["rights"] for m in memes.load_index(project, s).values()}  # noqa: E731
    assert now() == {"blocked"}
    write_json(note, {"description": "a surprised cat", "rights": "own"})  # the ban is taken back where it was given
    index(project)
    assert now() == {"own", "library"}
    note.unlink()
    (project / "memes" / "_index.json").unlink()
    write_json(lib / "_catalog" / "catalog.json", [{**row, **BAN}])
    write_json(lib / "cats" / "_catalog" / "catalog.json", [{**row, "path": "cat.png"}])
    index(project)
    assert now({"library_dirs": ["memes", "memes/cats"]}) == {"blocked"} == now({"library_dirs": ["memes/cats", "memes"]})


@needs_pillow
def test_a_sheet_shows_the_picture_that_is_there(project):
    from PIL import Image
    lib = project / "lib"
    lib.mkdir()
    f = lib / "a.png"  # not packed: its size does not depend on the color

    def middle(color):
        Image.new("RGB", (100, 100), color).save(f, compress_level=0)
        os.utime(f, ns=(middle.at, middle.at))
        middle.at += 10 ** 10
        run_script("library_catalog.py", "--dir", lib, cwd=project)
        drawn = next((lib / "_catalog" / "sheets").glob("*.jpg"))
        return Image.open(drawn).convert("RGB").getpixel((75, 75))
    middle.at = 1_700_000_000 * 10 ** 9
    assert middle((255, 0, 0))[0] > 200
    assert middle((0, 0, 255))[2] > 200


def brand_files(project):
    plan_project(project)
    rem = project / "rem"
    (rem / "src").mkdir(parents=True)
    write_json(rem / "package.json", {"name": "rem"})
    d = project / "brands" / "acme"
    (d / "assets").mkdir()
    (d / "assets" / "logo.png").write_bytes(b"old")
    f = d / "brand.json"
    return rem, d, lambda **kw: write_json(f, {**read(f), **kw}), lambda: run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project, check=False)


def test_a_brand_is_staged_whole_or_not_at_all(project):
    rem, d, profile, stage = brand_files(project)
    profile(logos={"on_dark": "assets/logo.png"})
    assert stage().returncode == 0
    there = rem / "public" / "brands" / "acme" / "logo.png"
    (d / "assets" / "logo.png").write_bytes(b"new")
    (d / "assets" / "notes.txt").write_text("x", encoding="utf-8")
    profile(logos={"on_dark": "assets/logo.png", "on_light": "assets/notes.txt"})
    r = stage()
    assert r.returncode != 0 and "nothing staged" in r.stderr and there.read_bytes() == b"old"


def test_a_font_that_is_gone_stops_the_brand(project):
    _, d, profile, stage = brand_files(project)
    profile(fonts={"body": {"family": "Acme Sans", "source": "local", "files": ["assets/Missing.ttf"]}})
    r = stage()
    assert r.returncode != 0 and "Missing.ttf not found" in r.stderr and "fonts.body" in r.stderr
    (d / "assets" / "Missing.ttf").write_bytes(b"font")
    assert stage().returncode == 0


def test_a_declined_code_scene_is_not_rendered(project):
    e, id_, _ = generated_plan(project)
    p = load_plan(e)
    next(i for i in p["inserts"] if i["id"] == id_)["status"] = "skipped"
    write_json(e / "visual_plan.json", p)
    write_json(project / "reels" / "package.json", {"name": "reels"})
    for cmd in ("scaffold", "render"):
        r = run_script("codescene.py", cmd, "edit/4821", id_, "--remotion", project / "reels", cwd=project, check=False)
        assert r.returncode != 0 and "declined" in r.stderr
    assert load_plan(e) == p


def test_a_place_for_a_meme_keeps_to_the_brands_size():
    import meme_layout as ml
    s = {"meme_size": "l", "brand_tone": {"memes": {"size_max": "s"}}}
    L = ml.layout(s, json.loads((CORE.parent / "assets" / "reel-defaults.json").read_text(encoding="utf-8")))
    if not L.get("brand_max"):
        L["brand_max"] = L["sizes"]["s"]
    box, size, _ = ml.choose(L, 1.0, [], [], size="l")
    assert size == "s" and max(box[2:]) <= L["brand_max"]


def test_two_presenters_end_to_end_leave_no_frame_between_them():
    # 2.01 + 2.01 s: frames 60-119, and the next from 121; the kit's own spanFrames goes up to the frame the next one starts on
    text = (CORE.parent / "assets" / "remotion-kit" / "kit" / "Presenter.tsx").read_text(encoding="utf-8")
    assert "durationInFrames={spanFrames(p.from, p.dur, fps)}" in text and "p.dur * fps" not in text


@needs_pillow
def test_an_eye_without_its_second_number_is_named(brand, tmp_path):  # noqa: F811
    src = tmp_path / "one.png"
    sheet([character("neutral")], 1, 1).convert("RGB").save(src)
    run_atlas(brand, src, "--grid", "1x1", "--poses", "neutral")
    path = brand / "brands" / "acme" / "assets" / "mascot" / "rig.json"
    rig = read(path)
    rig["poses"]["neutral"]["eyes"] = [[10]]  # corrected by hand, half of it
    write_json(path, rig)
    r = run_script("mascot_atlas.py", "check", "acme", cwd=brand, check=False)
    assert r.returncode != 0 and "neutral: eyes needs" in r.stderr and "Traceback" not in r.stderr
