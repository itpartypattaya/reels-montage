"""Review of 2026-12-22: people and bad pictures hidden by two scenes back to back, the numbers of the picture defects,
a second cut of a mascot's picture after its eyes were corrected by hand, a library catalog that was interrupted."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import CORE, needs_pillow, run_script, write_json
from test_cover import setup as cover_plan
from test_cover import broll, lines, validate
from test_defects import data, face, within
from test_mascot_atlas import brand, character, run_atlas, sheet  # noqa: F401
from test_plan import load_plan
from test_voice_over import STRANGER_SHOTS, scene
from test_voice_over import plan_project as vo_plan

CUT = ("--transition", "cut", "--transition-out", "cut")


# --- two scenes back to back ----------------------------------------------------------------------------------------

def pool(project, *scenes, ready=True):
    """Strangers on screen at 5.0-7.5 s of a voice-over picture, under these full scenes [(start, dur)]."""
    e = vo_plan(project, STRANGER_SHOTS, sources={"main": {"file": "head.mov"},
                                                  "pool": {"file": "pool.mp4", "strangers": [[1.5, 4.0]]}})
    for k, (at, dur) in enumerate(scenes):
        scene(project, "quote", at, dur, ("Wide", "Blue")[k], extra=CUT)
    r = run_script("visual_plan.py", "validate", "edit/p", cwd=project, check=False)
    assert not ready or all(i["status"] == "ready" for i in load_plan(e)["inserts"]), r.stdout
    return [x for x in r.stdout.splitlines() if "strangers" in x]


def test_strangers_under_two_full_scenes_back_to_back_are_hidden(project):
    assert not pool(project, (4.5, 1.8), (6.3, 2.0))


@pytest.mark.parametrize("second", [6.4, 6.34])
def test_a_gap_between_the_scenes_still_shows_the_strangers(project, second):
    # three frames and one frame of the pool between the scenes: people who did not agree are on screen
    assert pool(project, (4.5, 1.8), (second, 2.0))


def test_two_scenes_that_end_too_early_do_not_hide_the_strangers(project):
    assert pool(project, (4.3, 1.7), (6.0, 1.7))  # until 7.7 s, 0.25 s after them is 7.75 s


def test_a_defect_under_two_inserts_back_to_back_is_covered(project):
    # the defect is at 12.4-12.9 s; each insert alone hides half of it
    e = cover_plan(project)
    broll(project, "--covers", "d01", at="11.9", dur="0.8")
    broll(project, at="12.7", dur="0.8")
    r = validate(project)
    assert "d01" not in r.stdout, r.stdout
    run_script("visual_plan.py", "md", "edit/4821", cwd=project)
    assert "covered by b01 and b02" in (e / "visual_plan.md").read_text(encoding="utf-8")
    # an insert that says it covers the defect and lies elsewhere is still wrong, whatever hides the defect
    broll(project, "--covers", "d01", at="13.5", dur="1.0")
    assert "b03: covers d01" in validate(project).stdout


def test_a_scene_fading_in_over_another_does_not_hide_what_shows_through(project):
    # by their starts the two overlap; the first one is opaque only after its fade, when the second has left
    from vp_defects import hidden_stretches
    a = {"id": "b01", "kind": "broll", "mode": "replace", "start": 5.0, "dur": 3.0, "transition_in": "fade"}
    b = {"id": "b02", "kind": "broll", "mode": "replace", "start": 5.0, "dur": 0.1}
    assert [(round(x, 2), round(y, 2)) for x, y, _ in hidden_stretches([a, b], {}, {}, {})] == [(5.0, 5.1), (5.23, 8.0)]


def test_half_of_the_pair_not_ready_does_not_cover_yet(project):
    cover_plan(project)
    broll(project, "--covers", "d01", at="11.9", dur="0.8")
    broll(project, at="12.7", dur="0.8", ready=False)
    got = lines(validate(project), "")
    assert len(got) == 1 and "b01 and b02 will cover it once it is ready" in got[0], got


# --- the numbers of the defects -------------------------------------------------------------------------------------

def measure(e, monkeypatch, n=300, **bad):
    """defects.py over synthetic faces: bad = turned / blur: [(from, to)] seconds of the rough cut."""
    import defects
    import faces as fc

    def at(i):
        on = lambda k: any(within(i, a, b) for a, b in bad.get(k, ()))  # noqa: E731
        return [face(turn=0.9 if on("turned") else 0.1, sharp=20.0 if on("blur") else 100.0)]
    monkeypatch.setattr(defects, "scan", lambda video, step: data(n, at))
    monkeypatch.setattr(defects, "picture_of", lambda e_, why: Path(__file__))
    monkeypatch.setattr(fc, "model_path", lambda: Path("yunet.onnx"))
    monkeypatch.setattr("sys.argv", ["defects.py", str(e)])
    defects.main()
    doc = json.loads((e / "faces_defects.json").read_text(encoding="utf-8"))
    return {d["id"]: (d["kind"], d["start"]) for d in doc["defects"]}


def recut(e, *pieces):
    """The rough cut is now these seconds [(from, to)] of the recording."""
    segs, t = [], 0.0
    for k, (a, b) in enumerate(pieces):
        segs.append({"i": k, "source": "main", "src_start": a, "src_end": b, "out_start": t, "out_dur": b - a, "speed": 1.0})
        t += b - a
    cap = json.loads((e / "captions.json").read_text(encoding="utf-8"))
    write_json(e / "captions.json", {**cap, "segments": segs})


def test_a_new_measurement_keeps_the_numbers_the_plan_holds(project, monkeypatch):
    e = cover_plan(project)
    # the file and the plan are from before: d01 is the turned head at 12.4 s, covered, and nothing else is known of it
    broll(project, "--covers", "d01")
    assert measure(e, monkeypatch, turned=[(12.4, 12.9)], blur=[(3.0, 3.6)]) == {"d01": ("turned", 12.4), "d02": ("blur", 3.0)}
    run_script("visual_plan.py", "accept", "edit/4821", "d02", "--why", "soft on purpose", cwd=project)
    # a finer look finds one more before both
    got = measure(e, monkeypatch, turned=[(1.0, 1.6), (12.4, 12.9)], blur=[(3.0, 3.6)])
    assert got == {"d03": ("turned", 1.0), "d02": ("blur", 3.0), "d01": ("turned", 12.4)}
    out = validate(project).stdout
    assert "covers d01" not in out and "another stretch" not in out and "warning: d02" not in out, out
    assert "warning: d03" in out  # the new one is asked about


def test_a_recut_moves_the_numbers_with_the_footage(project, monkeypatch):
    e = cover_plan(project)
    recut(e, (0, 30))
    (e / "faces_defects.json").unlink()
    assert measure(e, monkeypatch, turned=[(5.0, 5.6), (10.0, 10.8)]) == {"d01": ("turned", 5.0), "d02": ("turned", 10.0)}
    # seconds 4-7 are cut out: d01 left with them, the same turn of the head is now at 7.0
    recut(e, (0, 4), (7, 30))
    assert measure(e, monkeypatch, n=270, turned=[(7.0, 7.8)]) == {"d02": ("turned", 7.0)}
    # another defect later never takes the number of the one that went
    assert measure(e, monkeypatch, n=270, turned=[(7.0, 7.8), (20.0, 21.0)]) == {"d02": ("turned", 7.0), "d03": ("turned", 20.0)}
    # the piece comes back, and its defect with its number
    recut(e, (0, 30))
    assert measure(e, monkeypatch, turned=[(5.0, 5.6), (10.0, 10.8), (23.0, 24.0)]) == {
        "d01": ("turned", 5.0), "d02": ("turned", 10.0), "d03": ("turned", 23.0)}


def test_a_recut_of_a_video_measured_before_keeps_its_number(project, monkeypatch):
    # faces_defects.json of an older version says nothing about the footage: the turned head stays d01 after a trim
    e = cover_plan(project)
    recut(e, (3, 33))
    assert measure(e, monkeypatch, turned=[(9.4, 9.9)]) == {"d01": ("turned", 9.4)}


# --- the mascot's picture -------------------------------------------------------------------------------------------

def mascot_files(project):
    d = project / "brands" / "acme" / "assets" / "mascot"
    return d, lambda name="rig.json": json.loads((d / name).read_text(encoding="utf-8"))


def correct(d, rig):
    """The agent's corrections by the check sheet, as the last step of references/mascot-atlas.md says."""
    p = rig["poses"]["neutral"]
    p["eyes"] = [[x, y - 6] for x, y in p["eyes"]]
    p["mouth"] = [p["mouth"][0], p["mouth"][1] + 7]
    p["skin"] = "#abcdef"
    write_json(d / "rig.json", rig)
    return p


@needs_pillow
def test_a_second_cut_keeps_the_eyes_and_the_mouth_corrected_by_hand(brand, tmp_path):  # noqa: F811
    src = tmp_path / "two.png"
    sheet([character("neutral"), character("point_up")], 1, 2).convert("RGB").save(src)
    args = (src, "--grid", "1x2", "--poses", "neutral,point_up")
    run_atlas(brand, *args)
    d, read = mascot_files(brand)
    want = correct(d, read())
    run_script("mascot_atlas.py", "check", "acme", "--fix", cwd=brand)
    before = read()
    r = run_atlas(brand, *args, "--symmetric")
    assert read() == {**before, "symmetric": True}
    assert read()["poses"]["neutral"]["mouth"] == want["mouth"] and "kept" in r.stdout
    assert run_script("mascot_atlas.py", "check", "acme", cwd=brand).returncode == 0
    run_atlas(brand, *args, "--symmetric")  # and once more
    assert read() == {**before, "symmetric": True}


@needs_pillow
def test_corrections_that_no_longer_fit_are_saved_aside_and_named(brand, tmp_path):  # noqa: F811
    src = tmp_path / "one.png"
    character("neutral").convert("RGB").save(src)
    r = run_atlas(brand, src)
    d, read = mascot_files(brand)
    head = r.stdout.split("the point between the eyes at ")[1].split(" on the sheet")[0]
    correct(d, read())
    edited = read()
    r = run_atlas(brand, src, "--head", f"{head},70")  # another head: other eyes, another mouth
    assert read()["poses"] != edited["poses"]
    assert read("rig.prev.json") == edited and "rig.prev.json" in r.stderr, r.stderr
    r = run_atlas(brand, src)  # nothing was corrected since: nothing to warn about, the saved corrections stay
    assert "rig.prev.json" not in r.stderr and read("rig.prev.json") == edited


@needs_pillow
def test_corrections_made_before_the_guesses_were_kept_are_saved_too(brand, tmp_path):  # noqa: F811
    src = tmp_path / "one.png"
    character("neutral").convert("RGB").save(src)
    run_atlas(brand, src)
    d, read = mascot_files(brand)
    write_json(d / "rig-check.json", {"notes": []})  # as the version before wrote it
    correct(d, read())
    edited = read()
    r = run_atlas(brand, src, "--symmetric")
    assert read("rig.prev.json") == edited and "rig.prev.json" in r.stderr


# --- the library catalog --------------------------------------------------------------------------------------------

def pictures(lib, folder, n):
    from PIL import Image
    (lib / folder).mkdir(parents=True)
    for k in range(n):
        Image.new("RGB", (40, 40), (k * 5, 90, 90)).save(lib / folder / f"{k:02d}.png")


def killed(project, lib, func, after, *args):
    """library_catalog.py stopped dead (a command's time limit) at call number `after` + 1 of func."""
    code = (f"import os, sys; sys.path.insert(0, {str(CORE)!r})\n"
            f"import library_catalog as lc\n"
            f"real, calls = lc.{func}, []\n"
            f"def stop(*a, **k):\n"
            f"    calls.append(1)\n"
            f"    if len(calls) > {after}: os._exit(9)\n"
            f"    return real(*a, **k)\n"
            f"lc.{func} = stop\n"
            f"lc.main(['--dir', {str(lib)!r}, *{list(args)!r}])\n")
    assert subprocess.run([sys.executable, "-c", code], cwd=project, capture_output=True).returncode == 9


def measured(r):
    return [x for x in r.stdout.splitlines() if x.endswith(".png")]


@needs_pillow
@pytest.mark.parametrize("full", [(), ("--full",)])
def test_an_interrupted_catalog_goes_on_where_it_stopped(project, full):
    lib = project / "assets"
    pictures(lib, "a", 50)
    if full:
        run_script("library_catalog.py", "--dir", lib, cwd=project)
    killed(project, lib, "visual_info", 45, *full)
    # nobody searches half a library: the catalog is the whole one or none
    cat = lib / "_catalog" / "catalog.json"
    assert len(json.loads(cat.read_text(encoding="utf-8"))) == 50 if full else not cat.exists()
    r = run_script("library_catalog.py", "--dir", lib, *full, cwd=project)
    assert 5 <= len(measured(r)) <= 25, r.stdout
    assert len(json.loads(cat.read_text(encoding="utf-8"))) == 50
    if full:  # a finished one: --full measures everything again
        assert len(measured(run_script("library_catalog.py", "--dir", lib, *full, cwd=project))) == 50


@needs_pillow
def test_the_overview_sheets_are_drawn_once_and_again_after_a_change(project):
    lib = project / "assets"
    pictures(lib, "a", 3)
    pictures(lib, "b", 3)
    killed(project, lib, "thumb", 4)  # in folder b
    sheet_a, sheet_b = (lib / "_catalog" / "sheets" / f"{x}_0.jpg" for x in "ab")
    assert sheet_a.is_file() and not sheet_b.exists()
    first = sheet_a.stat().st_mtime_ns
    assert not measured(run_script("library_catalog.py", "--dir", lib, cwd=project))
    assert sheet_a.stat().st_mtime_ns == first and sheet_b.is_file()
    # a new verdict has another stripe on the sheet
    old_b = sheet_b.stat().st_mtime_ns
    write_json(lib / "_catalog" / "verdicts.json", {"defaults": {"a": ["no", "old style"], "b": ["ok", ""]}})
    run_script("library_catalog.py", "--dir", lib, cwd=project)
    assert sheet_a.stat().st_mtime_ns != first and sheet_b.stat().st_mtime_ns != old_b
    assert "\tno" in sheet_a.with_suffix(".txt").read_text(encoding="utf-8")
    # a folder that left takes its sheet with it, the other one is not touched
    first = sheet_a.stat().st_mtime_ns
    for f in (lib / "b").iterdir():
        f.unlink()
    run_script("library_catalog.py", "--dir", lib, cwd=project)
    assert not sheet_b.exists() and not sheet_b.with_suffix(".txt").exists() and sheet_a.stat().st_mtime_ns == first
