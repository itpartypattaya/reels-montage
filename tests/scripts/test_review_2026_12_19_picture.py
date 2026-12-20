"""The 2026-12-19 review of the picture side (Fable, Codex): damaged clips, the times of faces, footage search and picks,
the object tracker. Each test is the case that went wrong."""
import json
import random
import subprocess
import sys
from types import SimpleNamespace

import pytest

from conftest import CORE, ffmpeg, make_video, needs_ffmpeg, needs_pillow, probe_streams, run_script, write_json
from test_plan import captions, plan_project


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


# --- a damaged clip ----------------------------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_damaged_clip_does_not_hang_the_scan(project):
    # more decoding errors than a pipe holds: ffmpeg waited for a reader of its errors, the scan for a frame, for good
    f = project / "bad.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=16,noise=alls=20:allf=t", "-c:v", "libx264", "-preset",
           "ultrafast", "-g", "15", "-x264-params", "slices=8", "-pix_fmt", "yuv420p", "-movflags", "+faststart", f)
    b, rnd = bytearray(f.read_bytes()), random.Random(7)
    start = b.index(b"mdat") + 4000
    for _ in range(12000):
        b[rnd.randrange(start, len(b))] = rnd.randrange(256)
    f.write_bytes(bytes(b))
    err = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "null", "-"], capture_output=True).stderr
    assert len(err) > 70000  # the fixture is as bad as it has to be
    r = subprocess.run([sys.executable, str(CORE / "picture.py"), "scan", str(f), "--no-faces"], cwd=project, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=110)
    assert r.returncode == 0 and "bad.mp4" in r.stdout


@needs_ffmpeg
def test_the_part_that_did_not_decode_is_named(project):
    # an interrupted copy: the report covered the whole clip and said nothing was left out, also on the second run
    f = make_video(project / "full.mp4", 640, 360, 12.0, audio=False)
    ffmpeg("-i", f, "-c", "copy", "-movflags", "+faststart", project / "fast.mp4")
    b = (project / "fast.mp4").read_bytes()
    (project / "cut.mp4").write_bytes(b[:len(b) // 3])
    for _ in range(2):
        out = run_script("picture.py", "scan", project / "cut.mp4", "--no-faces", cwd=project).stdout
        assert "not assessed: picture" in out, out


@needs_ffmpeg
def test_sound_that_starts_late_is_heard_at_its_time(tmp_path):
    pytest.importorskip("numpy")
    import picture
    f = tmp_path / "late.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=3", "-itsoffset", "1", "-f", "lavfi", "-i",
           "sine=f=440:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", f)
    s = picture.measure_sound(f, 0.0, 3.0)
    loud = next(k for k, v in enumerate(s["db"]) if v > -50)
    assert s["t0"] + loud / s["rate"] == pytest.approx(1.0, abs=0.06)


# --- faces -------------------------------------------------------------------------------------------------------------

@needs_ffmpeg
@needs_pillow
def test_a_face_sample_shows_the_frame_of_its_second(tmp_path):
    # black until 0.80 s, white after it: the sample of 0.75 s showed the next angle
    from PIL import Image, ImageStat
    import faces
    f = tmp_path / "v.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=black:s=360x640:r=30:d=0.8", "-f", "lavfi", "-i", "color=white:s=360x640:r=30:d=0.8",
           "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", "-pix_fmt", "yuv420p", f)
    light = [ImageStat.Stat(Image.open(p).convert("L")).mean[0] > 128 for p in faces.grab_all(f, 0.25, tmp_path / "out")]
    assert light[:5] == [False, False, False, False, True]


def face_scan(project, monkeypatch):
    import faces
    import reels_common
    e = plan_project(project)
    data = {"step": 0.25, "geometry": "cover", "w": 1080, "h": 1920,
            "samples": [{"t": k * 0.25, "faces": [[400, 500, 260, 320, 0.9]]} for k in range(8)]}
    monkeypatch.setattr(faces, "scan_video", lambda *a, **k: json.loads(json.dumps(faces.filter_faces(data))))
    monkeypatch.setattr(reels_common, "_WARNED", set())
    faces.cmd_scan(SimpleNamespace(edit=str(e), video=None, step=0.25, raw=False, geometry="auto", frame=None))
    return faces, e


def test_faces_of_the_cut_before_are_called_out(project, monkeypatch, capsys):
    faces, e = face_scan(project, monkeypatch)
    cap = read(e / "captions.json")
    cap["words"][0]["text"] = "Sooo"  # a corrected subtitle moves no face
    write_json(e / "captions.json", cap)
    faces.load(e)
    assert "earlier rough cut" not in capsys.readouterr().err
    g = cap["segments"][0]
    g["src_start"] = (g.get("src_start") or 0) + 3.0
    write_json(e / "captions.json", cap)
    faces.load(e)
    assert "faces.py scan" in capsys.readouterr().err


def check_args(e, **kw):
    return SimpleNamespace(**{"edit": str(e), "raw": False, "frame": None, "cam": None, "what": None, "box": "450,600,100,100",
                              "start": 0.0, "end": 1.0, **kw})


def test_a_stretch_without_a_sample_is_not_ok(project, monkeypatch, capsys):
    faces, e = face_scan(project, monkeypatch)
    with pytest.raises(SystemExit) as ex:
        faces.cmd_check(check_args(e, start=0.05, end=0.2))
    assert ex.value.code == 1 and "not checked" in capsys.readouterr().out


def test_a_check_looks_where_the_camera_can_look(project, monkeypatch):
    # --cam 1,800,960: at zoom 1 the video fills the frame and cannot move, so the face stays under the card
    faces, e = face_scan(project, monkeypatch)
    with pytest.raises(SystemExit) as ex:
        faces.cmd_check(check_args(e, cam="1,800,960", box="560,600,80,80"))
    assert ex.value.code == 1


@pytest.mark.parametrize("off", [False, True])
def test_the_audit_knows_the_video_has_no_subtitles(project, monkeypatch, capsys, off):
    faces, e = face_scan(project, monkeypatch)
    low = {"step": 0.25, "geometry": "cover", "w": 1080, "h": 1920,
           "samples": [{"t": k * 0.25, "faces": [[400, 1100, 260, 320, 0.9]]} for k in range(12)]}
    monkeypatch.setattr(faces, "scan_video", lambda *a, **k: low)
    write_json(e / "visual_plan.json", {"id": "4821", "inserts": [], "subtitles_band": [1240, 1500], **({"subtitles_off": True} if off else {})})
    try:
        faces.cmd_audit(SimpleNamespace(render="out/r.mp4", edit=str(e), step=0.25, raw=False, sub=None, no_subs=False))
    except SystemExit:
        pass
    assert ("subtitle band" in capsys.readouterr().out) is not off


# --- footage -----------------------------------------------------------------------------------------------------------

def broll(project, **kw):
    e = project / "edit" / "4821"
    i = {"id": "b01", "kind": "broll", "source": "auto", "status": "planned", "start": 0.0, "dur": 1.0, "mode": "replace",
         "what": "desk", "why": "x", "query": "desk", **kw}
    write_json(e / "reel.json", {"use_broll": True, "use_project_footage": True, "use_local_footage": False, "use_code_scenes": False})
    write_json(e / "captions.json", captions())
    write_json(e / "visual_plan.json", {"id": "4821", "brand": None, "duration": 30.0, "segments": [], "settings": {}, "inserts": [i]})
    return e


def insert(e):
    return read(e / "visual_plan.json")["inserts"][0]


@needs_ffmpeg
@needs_pillow
def test_footage_with_a_russian_name_is_indexed_with_any_pillow(project, monkeypatch):
    from PIL import ImageFont
    import footage
    monkeypatch.setattr(ImageFont, "load_default", lambda size=None: ImageFont.load_default_imagefont())  # Pillow < 10.1
    make_video(project / "бассейн.mp4", 180, 320, 1.0, audio=False)
    footage.cmd_index(SimpleNamespace(dir=None))
    assert "бассейн.mp4" in read(project / "footage_index.json")
    assert "0\tбассейн.mp4" in (project / "_footage_index" / "sheet-00.txt").read_text(encoding="utf-8")


@needs_ffmpeg
@needs_pillow
def test_the_contact_sheets_are_not_footage(project):
    (project / "shots").mkdir()
    ffmpeg("-f", "lavfi", "-i", "color=red:s=200x300", "-frames:v", "1", project / "shots" / "a.jpg")
    for _ in range(2):
        run_script("footage.py", "index", "--dir", ".", cwd=project)
    assert list(read(project / "footage_index.json")) == ["shots/a.jpg"]


@needs_ffmpeg
def test_a_better_description_keeps_the_exclusion(project):
    make_video(project / "clip.mp4", 180, 320, 1.0, audio=False)
    run_script("footage.py", "describe", "clip.mp4", "bars", "--exclude", cwd=project)
    run_script("footage.py", "describe", "clip.mp4", "bars, wide", cwd=project)
    assert read(project / "footage_index.json")["clip.mp4"]["exclude"] is True
    run_script("footage.py", "describe", "clip.mp4", "bars, wide", "--include", cwd=project)
    assert read(project / "footage_index.json")["clip.mp4"]["exclude"] is False


@needs_ffmpeg
def test_an_insert_never_writes_outside_its_folder(project):
    e = broll(project, id="../final", candidate={"provider": "project", "id": "c.mp4", "path": str(project / "c.mp4")})
    make_video(project / "c.mp4", 180, 320, 2.0, audio=False)
    (e / "final.mp4").write_bytes(b"the rough cut")
    r = run_script("footage.py", "pick", "edit/4821", "../final", cwd=project, check=False)
    assert r.returncode != 0 and (e / "final.mp4").read_bytes() == b"the rough cut"


@needs_ffmpeg
def test_a_stopped_pick_keeps_the_clip_that_was_ready(tmp_path, monkeypatch):
    import footage
    src, out = make_video(tmp_path / "s.mp4", 180, 320, 2.0, audio=False), tmp_path / "inserts" / "b01.mp4"
    out.parent.mkdir()
    out.write_bytes(b"ready")

    def stopped(args, **k):
        with open(args[-1], "wb") as f:
            f.write(b"half")
        raise KeyboardInterrupt
    monkeypatch.setattr(footage, "run", stopped)
    with pytest.raises(KeyboardInterrupt):
        footage.prepare(src, out, 1.0)
    assert out.read_bytes() == b"ready" and [p.name for p in out.parent.iterdir()] == ["b01.mp4"]


@needs_ffmpeg
def test_a_pick_that_fails_leaves_the_insert_as_it_was_and_a_repeat_keeps_the_choice(project):
    clips = [("a.mp4", 2.0), ("b.mp4", 2.0), ("short.mp4", 0.3)]
    for n, d in clips:
        make_video(project / n, 180, 320, d, audio=False)
    e = broll(project, candidates=[{"provider": "project", "id": n, "path": str(project / n)} for n, _ in clips])
    run_script("footage.py", "pick", "edit/4821", "b01", "--candidate", "1", "--no-look", cwd=project)
    run_script("footage.py", "pick", "edit/4821", "b01", "--start", "0.5", "--no-look", cwd=project)  # the same clip, later
    assert insert(e)["candidate"]["id"] == "b.mp4"
    r = run_script("footage.py", "pick", "edit/4821", "b01", "--candidate", "2", "--no-look", cwd=project)
    i = insert(e)
    assert i["status"] == "ready" and i["candidate"]["id"] == "b.mp4" and (e / i["file"]).is_file() and "stays" in r.stderr


@needs_ffmpeg
def test_a_search_that_finds_nothing_leaves_nothing_to_pick(project):
    make_video(project / "pool.mp4", 180, 320, 2.0, audio=False)
    run_script("footage.py", "describe", "pool.mp4", "a pool", cwd=project)
    e = broll(project, what="pool", query="pool")
    run_script("footage.py", "plan-search", "edit/4821", cwd=project)
    assert insert(e)["candidate"]["id"] == "pool.mp4"
    p = read(e / "visual_plan.json")
    p["inserts"][0].update(what="office", query="office")
    write_json(e / "visual_plan.json", p)
    run_script("footage.py", "plan-search", "edit/4821", cwd=project)
    assert insert(e)["status"] == "skipped" and "candidate" not in insert(e)
    assert run_script("footage.py", "pick", "edit/4821", "b01", cwd=project, check=False).returncode != 0


@needs_ffmpeg
def test_a_source_turned_off_is_not_searched_again(project):
    make_video(project / "desk.mp4", 180, 320, 2.0, audio=False)
    run_script("footage.py", "describe", "desk.mp4", "a desk", cwd=project)
    e = broll(project)
    run_script("footage.py", "plan-search", "edit/4821", cwd=project)
    assert insert(e)["source"] == "project"
    write_json(e / "reel.json", {"use_broll": True, "use_project_footage": False, "use_local_footage": False})
    run_script("footage.py", "plan-search", "edit/4821", "--insert", "b01", cwd=project)
    assert "candidate" not in insert(e)


@needs_ffmpeg
def test_a_prepared_clip_has_every_frame(tmp_path):
    import footage
    src = tmp_path / "s.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30", "-frames:v", "29", "-pix_fmt", "yuv420p", src)
    footage.prepare(src, tmp_path / "o.mp4", 1.0)
    assert float(probe_streams(tmp_path / "o.mp4")["video"]["duration"]) == pytest.approx(1.0, abs=0.005)


@needs_ffmpeg
def test_a_picture_shot_may_start_between_frames_and_run_to_the_end(tmp_path):
    import footage
    src = make_video(tmp_path / "s.mp4", 1080, 1920, 4.0, audio=False, rate=25)
    info = footage.prepare(src, tmp_path / "o.mp4", 2.03, start=1.97, strict=True, fps=30)
    assert info["dur"] == pytest.approx(2.03, abs=0.02)


@needs_ffmpeg
def test_the_least_length_holds_for_a_file_nobody_indexed(project):
    make_video(project / "desk.mp4", 180, 320, 1.0, audio=False)
    out = json.loads(run_script("footage.py", "search", "desk", "--providers", "project", "--min-dur", "5", "--json", cwd=project).stdout)
    assert out == []
    out = json.loads(run_script("footage.py", "search", "desk", "--providers", "project", "--json", cwd=project).stdout)  # the output is JSON alone
    assert [c["id"] for c in out] == ["desk.mp4"]


def test_another_cameras_file_of_the_same_name_is_footage(project):
    import footage
    e = project / "edit" / "4821"
    for d in ("cam-a", "cam-b"):
        (project / d).mkdir()
        (project / d / "001.mp4").write_bytes(b"x")
    write_json(e / "edl.json", {"sources": {"a": str(project / "cam-a" / "001.mp4")}})
    o = {"project": project, "settings": {"footage_dirs": ["cam-a", "cam-b"]}, "edit": e}
    assert [p.parent.name for p in footage.ProjectProvider().files(o)] == ["cam-b"]


# --- the tracker -------------------------------------------------------------------------------------------------------

@needs_ffmpeg
def test_the_tracker_starts_on_the_callouts_frame(tmp_path):
    np = pytest.importorskip("numpy")
    import track
    f = make_video(tmp_path / "v.mp4", 270, 480, 1.0, audio=False)
    every = track.frames_of(f, 0.0, 1.0, level=False)
    for k in (1, 2, 4, 5, 8):
        first = track.frames_of(f, k / 30, 0.4, level=False)[0].astype(int)
        assert min(range(len(every)), key=lambda j: np.abs(every[j].astype(int) - first).mean()) == k


@needs_ffmpeg
def test_a_rough_cut_of_another_frame_rate_is_not_tracked_wrong(project):
    pytest.importorskip("cv2")
    e = plan_project(project)
    make_video(e / "final.mp4", 270, 480, 3.0, audio=False, rate=25)
    p = {"id": "4821", "inserts": [{"id": "n01", "kind": "callout", "variant": "label", "start": 0.0, "dur": 2.0,
                                  "anchor": [500, 900], "status": "ready"}], "segments": [], "duration": 30.0}
    write_json(e / "visual_plan.json", p)
    r = run_script("track.py", "edit/4821", "n01", cwd=project, check=False)
    assert r.returncode != 0 and "cut.json" in r.stderr and "30" in r.stderr


def test_a_lost_object_is_gone_by_the_next_shot():
    # lost at frame 51, the picture changes at 54: the label stood over the new shot
    import track
    path = [(40.0, 40.0, k < 51, 1.0) for k in range(60)]
    rows = track.rows_of(path, cut=54)
    assert all(v == 0 for t, _, _, v, _ in rows if t >= 54 / 30 - 1e-3)
    assert next(v for t, _, _, v, _ in rows if t == pytest.approx(1.0, abs=1e-3)) == 1
    assert [r[3] for r in track.rows_of(path) if r[0] == 1.8] == [1.0]  # no cut near: held and faded as before


# --- files people write ------------------------------------------------------------------------------------------------

def test_notes_in_another_encoding_do_not_stop_the_index(project):
    import library_catalog
    f = project / "verdicts.json"
    f.write_text('{"defaults": {}, "files": {}}', encoding="utf-8-sig")
    assert library_catalog.load_verdicts(f)["files"] == {}


@needs_ffmpeg
@needs_pillow
def test_a_memes_note_in_an_old_encoding_does_not_stop_the_index(project):
    d = project / "memes"
    d.mkdir()
    for n in ("shrug", "wow"):
        ffmpeg("-f", "lavfi", "-i", "color=red:s=200x200", "-frames:v", "1", d / f"{n}.png")
    (d / "shrug.txt").write_bytes("пожимает плечами".encode("cp1251"))
    (d / "wow.txt").write_text("удивление", encoding="utf-8")
    r = run_script("memes.py", "index", cwd=project)
    assert "shrug.txt" in r.stderr
    idx = json.dumps(read(project / "memes" / "_index.json"), ensure_ascii=False)
    assert "shrug.png" in idx and "удивление" in idx


def test_a_scenes_note_of_two_lines_stays_a_comment(project):
    e = plan_project(project)
    rem = project / "reels"
    write_json(rem / "src" / "brands" / "acme.json", {"id": "acme"})
    i = {"id": "b01", "kind": "broll", "source": "generated", "status": "pending", "start": 1.0, "dur": 2.0, "mode": "replace",
         "what": "a chart */ grows\nthen stops", "why": "shows\r\ngrowth", "gen": {"engine": "code", "subject": "bars\nand a line"}}
    write_json(e / "visual_plan.json", {"id": "4821", "brand": "acme", "duration": 30.0, "segments": [], "inserts": [i]})
    run_script("codescene.py", "scaffold", "edit/4821", "b01", "--remotion", rem, cwd=project)
    text = next((rem / "src" / "gen").glob("*.tsx")).read_text(encoding="utf-8")
    for part in ("then stops", "growth", "and a line"):
        assert all(x.lstrip().startswith(("//", "{/*")) for x in text.splitlines() if part in x)
    assert "chart */" not in text
