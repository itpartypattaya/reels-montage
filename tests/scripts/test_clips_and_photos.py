"""A no-speech reel of clips and photos made from the sources to the master (2026-12-20): what got in the way of a person.

Requirements, in words:
- The text of such a reel is edited in script.json. After any edit of it (a word, an accent, the tempo) nothing that was
  made from the old text is called current: passport.py names the first step to do again, one after another down to the
  stage, and kit.py render does not render the old text.
- The rough cut is one video: a photo, a phone's full-range clip and a field of color next to ordinary clips have one
  pixel format, range and matrix in every frame, and a photo keeps its colors. ffmpeg restarts its filters where they
  change: a contact sheet lost the first ten seconds and an fps filter a frame.
- Two scenes back to back do not overlap, whatever the sum of their seconds is in floating point.
- A hand with a glass that the detector takes for a face can be marked as not a face, with a reason: the plan's check and
  the render's audit leave that stretch alone, only that one, and only until the picture is cut again.
"""
import json
import subprocess
from types import SimpleNamespace

import pytest

from conftest import ffmpeg, needs_ffmpeg, run_script, write_json
from test_no_speech import cut_and_init, silent_project


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


# --- 1. script.json and what was made from it -----------------------------------------------------------------------------

def passport(project):
    return run_script("passport.py", "edit/s1", cwd=project).stdout


def next_of(project):
    return next(x for x in passport(project).splitlines() if x.startswith("next: "))


def state_of(project, step):
    return next(x for x in passport(project).splitlines() if x.split()[:1] == [step])


def render(project, monkeypatch):
    """kit.py render with Remotion replaced -> (the code or the message, did a render start)."""
    import kit
    ran = []

    def fake(cmd, *a, **k):
        ran.append(cmd)
        with open(cmd[5], "wb") as f:
            f.write(b"a render")
        return 0
    monkeypatch.setattr(kit, "run_logged", fake)
    monkeypatch.setattr(kit, "npx", lambda: "npx")
    monkeypatch.setattr(kit, "probe", lambda p: {"dur": 30.0})
    try:
        code = kit.main(["render", "edit/s1", "--remotion", str(project / "rem")])
    except SystemExit as x:
        code = x.code
    return code, bool(ran)


def stage(project):
    return run_script("visual_plan.py", "stage", "edit/s1", "--remotion", project / "rem", "--props", project / "edit/s1/reelkit-props.json",
                      cwd=project)


@pytest.fixture
def staged(project):
    e = silent_project(project)
    cut_and_init(project, e)
    (project / "rem" / "src").mkdir(parents=True)
    write_json(project / "rem" / "package.json", {"name": "rem"})
    run_script("brand.py", "stage", "acme", "--remotion", project / "rem", cwd=project)
    stage(project)
    return e


def edit(e, block, **fields):
    doc = read(e / "script.json")
    next(b for b in doc["blocks"] if b["id"] == block).update(fields)
    write_json(e / "script.json", doc)


@needs_ffmpeg
def test_an_untouched_script_asks_for_nothing_and_renders(project, staged, monkeypatch):
    assert "STALE" not in passport(project)
    assert render(project, monkeypatch) == (0, True)


@needs_ffmpeg
def test_edited_text_is_followed_from_the_script_to_the_stage(project, staged, monkeypatch):
    e = staged
    edit(e, "punchline", lines=["But sell a lot of it,", "and you will earn a lot"])
    code, ran = render(project, monkeypatch)
    assert not ran and "script" in str(code) and "visual_plan.py script edit/s1" in str(code), code
    assert "visual_plan.py script edit/s1" in next_of(project)
    run_script("visual_plan.py", "script", "edit/s1", cwd=project)
    assert "STALE" in state_of(project, "cut") and "cut.py edit/s1" in next_of(project)  # the blocks moved
    assert not render(project, monkeypatch)[1]
    run_script("cut.py", "edit/s1", cwd=project)
    assert "STALE" in state_of(project, "plan") and "init edit/s1 --no-speech --force" in next_of(project)
    assert not render(project, monkeypatch)[1]
    run_script("visual_plan.py", "init", "edit/s1", "--no-speech", "--force", cwd=project)
    assert "visual_plan.py stage" in next_of(project)
    stage(project)
    assert "STALE" not in passport(project)
    assert render(project, monkeypatch) == (0, True)


@needs_ffmpeg
def test_a_word_of_the_same_length_needs_a_new_plan_and_no_new_cut(project, staged):
    edit(staged, "label", lines=["DECODING:"])
    run_script("visual_plan.py", "script", "edit/s1", cwd=project)
    assert "STALE" not in state_of(project, "cut")
    assert "init edit/s1 --no-speech --force" in next_of(project)


@needs_ffmpeg
def test_an_accent_changed_in_the_script_reaches_the_render(project, staged, monkeypatch):
    # references/no-speaker.md: a box or an accent is changed in script.json; it moves no second, so the timing stays good
    edit(staged, "hook", accent="ceiling")
    code, ran = render(project, monkeypatch)
    assert not ran and "init edit/s1 --no-speech --force" in str(code), code
    assert "init edit/s1 --no-speech --force" in next_of(project)


@needs_ffmpeg
@pytest.mark.parametrize("older", [False, True], ids=["", "a plan of an earlier version"])
def test_a_stage_without_a_new_plan_does_not_make_the_old_accent_current(project, staged, monkeypatch, older):
    if older:
        plan = read(staged / "visual_plan.json")
        plan.pop("script_blocks", None)
        write_json(staged / "visual_plan.json", plan)
        stage(project)
    edit(staged, "hook", accent="ceiling")
    stage(project)
    assert "init edit/s1 --no-speech --force" in next_of(project)
    code, ran = render(project, monkeypatch)
    assert not ran and "init edit/s1 --no-speech --force" in str(code), code
    run_script("visual_plan.py", "init", "edit/s1", "--no-speech", "--force", cwd=project)
    stage(project)
    assert "STALE" not in passport(project) and render(project, monkeypatch) == (0, True)


@needs_ffmpeg
def test_a_plan_of_an_earlier_version_tuned_by_hand_still_renders(project, staged, monkeypatch):
    plan = read(staged / "visual_plan.json")
    plan.pop("script_blocks", None)
    plan["inserts"][0]["text"]["accent"] = "ceiling"
    write_json(staged / "visual_plan.json", plan)
    stage(project)
    assert "STALE" not in passport(project) and render(project, monkeypatch) == (0, True)


@needs_ffmpeg
def test_a_broken_script_is_named_by_the_passport(project, staged):
    (staged / "script.json").write_text(json.dumps({"blocks": [{"id": "hook", "role": "hook", "lines": []}]}), encoding="utf-8")
    r = run_script("passport.py", "edit/s1", cwd=project, check=False)
    assert r.returncode == 0 and "no text" in r.stdout and "stage" in r.stdout, r.stdout + r.stderr


# --- 2. one picture format in the whole rough cut -------------------------------------------------------------------------

COLOR = "0x2060C0"
MATRIX = {"bt470bg": "bt601", "smpte170m": "bt601", "bt2020nc": "bt2020"}  # the scale filter's names


def clip(path, full=False, tags=True, matrix="bt709"):
    src = ["-f", "lavfi", "-i", f"color=c={COLOR}:size=720x1280:rate=30:duration=8"]
    if not tags:
        ffmpeg(*src, "-pix_fmt", "yuv420p", "-c:v", "libx264", path)
        return
    rng, mat = ("pc", "yuvj420p") if full else ("tv", "yuv420p")
    ffmpeg(*src, "-vf", f"scale=out_range={rng}:out_color_matrix={MATRIX.get(matrix, matrix)},format={mat}", "-color_range", rng,
           "-colorspace", matrix, "-color_primaries", "bt709", "-color_trc", "bt709", "-c:v", "libx264", path)


def frames_of(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=pix_fmt,color_range,color_space",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True, check=True)
    return [x.strip().strip(",") for x in r.stdout.splitlines() if x.strip()]


def rgb(f, t):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(f), "-frames:v", "1", "-vf", "scale=1:1:flags=area",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    return tuple(r.stdout[:3])


def one_video(f):
    """Every frame of one format, range and matrix, and ffmpeg reads it as one video: where it restarts its filters the frame
    numbers start again, and the last frame is never reached."""
    got = frames_of(f)
    assert len(set(got)) == 1 and got[0].startswith("yuv420p,tv"), {x: got.count(x) for x in set(got)}
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"select=eq(n\\,{len(got) - 1})", "-an", "-f", "framemd5", "-"],
                       capture_output=True, text=True, check=True)
    assert len([x for x in r.stdout.splitlines() if x and not x.startswith("#")]) == 1, r.stdout


@needs_ffmpeg
@pytest.mark.parametrize("ext, tags, matrix", [("jpg", True, "bt709"), ("png", True, "bt709"), ("jpg", False, "bt709"), ("png", False, "bt709"),
                                               ("jpg", True, "bt470bg"), ("jpg", True, "smpte170m"), ("jpg", True, "bt2020nc")])
def test_photos_and_clips_are_one_picture_format(project, ext, tags, matrix):
    # bt470bg, full range: an Android phone; smpte170m: an old camera; bt2020nc: the matrix of an HDR phone clip
    shot = lambda src, **k: {"source": src, "what": src, "why": "shown", **k}
    e = silent_project(project, picture=[
        {"from": "start", "to": "block:label", "shots": [shot("clip", start=0.0)]},
        {"from": "block:label", "to": "block:translation", "shots": [{"fill": True, "what": "the field", "why": "the label alone"}]},
        {"from": "block:translation", "to": "block:punchline", "shots": [shot("photo", move="push")]},
        {"from": "block:punchline", "to": "end", "shots": [shot("photo", dur=1.0, move="push", roi=[0.2, 0.3, 0.6, 0.6]), shot("phone", start=0.0)]}])
    clip(project / "clip.mp4", tags=tags)
    clip(project / "phone.mp4", full=matrix != "smpte170m", matrix=matrix)
    ffmpeg("-f", "lavfi", "-i", f"color=c={COLOR}:size=1600x2400", "-frames:v", "1", project / f"photo.{ext}")
    cut = read(e / "cut.json")
    cut["sources"] = {"clip": {"file": "clip.mp4", "strangers": []}, "phone": {"file": "phone.mp4", "strangers": []},
                      "photo": {"file": f"photo.{ext}", "strangers": []}}
    write_json(e / "cut.json", cut)
    run_script("visual_plan.py", "script", "edit/s1", cwd=project)
    run_script("cut.py", "edit/s1", cwd=project)
    one_video(e / "final.mp4")
    blocks = {b["id"]: b["start"] for b in read(e / "script.json")["timing"]["blocks"]}
    for t in (blocks["translation"] + 0.5, blocks["punchline"] + 0.5, blocks["punchline"] + 1.4):  # photo, photo to a detail, phone
        assert all(abs(a - b) <= 6 for a, b in zip(rgb(e / "final.mp4", t), (0x20, 0x60, 0xC0))), (t, rgb(e / "final.mp4", t))


@needs_ffmpeg
def test_two_cameras_of_a_talk_are_one_picture_format(project):
    # the same join without photos: the speech cut from two cameras, one of them a phone with its own matrix and range
    e = project / "edit" / "4821"
    for name, kw in (("a", {}), ("b", {"full": True, "matrix": "bt470bg"}), ("c", {"tags": False})):
        clip(project / f"{name}0.mp4", **kw)
        ffmpeg("-i", project / f"{name}0.mp4", "-f", "lavfi", "-i", "sine=frequency=440:duration=8", "-c:v", "copy", "-c:a", "aac", "-shortest", project / f"{name}.mp4")
    write_json(e / "cut.json", {"fps": 30, "balance": False, "level": False, "sources": {n: {"file": f"{n}.mp4"} for n in "abc"},
                                "ranges": [{"source": n, "start": 1.0, "end": 3.0} for n in "abc"]})
    run_script("cut.py", "edit/4821", cwd=project)
    one_video(e / "final.mp4")
    for t in (1.0, 3.0):
        assert all(abs(a - b) <= 6 for a, b in zip(rgb(e / "final.mp4", t), (0x20, 0x60, 0xC0))), (t, rgb(e / "final.mp4", t))


# --- 3. not a face --------------------------------------------------------------------------------------------------------

HAND = [2, 900, 500, 700, 0.7]  # a hand with a glass at the left edge


def hands(project, score=0.7):
    """A reel whose detector sees a "face" at 1.0-2.0 s and at 4.0 s -> (e, the scan of its render)."""
    e = project / "edit" / "4821"
    write_json(e / "captions.json", {"duration": 6.0, "segments": [], "words": [], "shots": [
        {"i": 1, "source": "a", "kind": "video", "src_start": 0.0, "src_end": 6.0, "out_start": 0.0, "out_dur": 6.0,
         "speed": 1.0, "move": "none", "look": None}]})
    write_json(e / "visual_plan.json", {"id": "4821", "duration": 6.0, "format": "silent", "inserts": [], "keep_clear": []})
    data = {"w": 1080, "h": 1920, "step": 0.5, "geometry": "cover", "filter": {"v": 99},
            "samples": [{"t": k / 2, "faces": [[*HAND[:4], score]] if k in (2, 3, 4, 8) else []} for k in range(12)]}
    import faces
    data["filter"]["v"] = faces.FILTER_V
    write_json(e / "faces.json", data)
    return e, data


def audit(e, data, monkeypatch, capsys):
    import faces
    monkeypatch.setattr(faces, "scan_video", lambda *a, **k: json.loads(json.dumps(data)))
    try:
        faces.cmd_audit(SimpleNamespace(render="out/r.mp4", edit=str(e), step=0.5, raw=False, sub=None, no_subs=False))
        code = 0
    except SystemExit as x:
        code = x.code
    return code, capsys.readouterr().out


def mark(project, *args, check=True):
    return run_script("faces.py", "not-a-face", "edit/4821", *args, cwd=project, check=check)


def test_a_hand_marked_as_not_a_face_passes_the_audit_and_the_plan_check(project, monkeypatch, capsys):
    import faces
    e, data = hands(project)
    code, out = audit(e, data, monkeypatch, capsys)
    assert code == 1 and "1.00-2.00 s" in out and "faces.py not-a-face" in out  # the way out is named where it is needed
    mark(project, "--from", "0.9", "--to", "2.1", "--why", "a hand with a glass")
    code, out = audit(e, data, monkeypatch, capsys)
    assert code == 1 and "4.00 s" in out and "1.00" not in out.split("✗", 1)[1]  # the other stretch is still an error
    assert [s["t"] for s in faces.load(e)["samples"] if s["faces"]] == [4.0]
    mark(project, "--from", "3.9", "--to", "4.1", "--why", "the ice bucket")
    code, out = audit(e, data, monkeypatch, capsys)
    assert code == 0 and "a hand with a glass" in out and "the ice bucket" in out  # nothing is dropped silently


def test_the_mark_holds_for_the_picture_it_was_given_for(project, monkeypatch, capsys):
    e, data = hands(project)
    mark(project, "--from", "0", "--to", "5", "--why", "a hand")
    cap = read(e / "captions.json")
    cap["shots"][0]["src_start"] = 7.0  # cut again: other seconds of the recording, maybe with a person
    write_json(e / "captions.json", cap)
    code, _ = audit(e, data, monkeypatch, capsys)
    assert code == 1


def test_a_mark_needs_a_reason_and_can_be_taken_back(project, monkeypatch, capsys):
    e, data = hands(project)
    assert mark(project, "--from", "1", "--to", "2", check=False).returncode != 0
    assert mark(project, "--from", "2", "--to", "1", "--why", "x", check=False).returncode != 0
    mark(project, "--from", "0", "--to", "5", "--why", "a hand")
    assert audit(e, data, monkeypatch, capsys)[0] == 0
    mark(project, "--remove", "1")
    assert audit(e, data, monkeypatch, capsys)[0] == 1


def test_marking_a_confident_face_is_said_aloud(project):
    hands(project, score=0.93)
    r = mark(project, "--from", "0", "--to", "5", "--why", "a monkey")
    assert "confident" in r.stdout + r.stderr


def test_two_boxes_in_one_frame_are_said_aloud(project):
    # a mark drops every box of its stretch: a person beside the hand would lose their protection without a word
    e, data = hands(project)
    data["samples"][3]["faces"].append([600, 300, 200, 260, 0.8])
    write_json(e / "faces.json", data)
    r = mark(project, "--from", "0.9", "--to", "2.1", "--why", "a hand")
    assert "1.50" in r.stdout + r.stderr and "more than one" in r.stdout + r.stderr


def test_the_cover_and_the_plan_check_know_the_mark(project):
    import poster
    e, _ = hands(project)
    assert poster.faces_near(e, 1.5) is True
    mark(project, "--from", "0.9", "--to", "2.1", "--why", "a hand with a glass")
    assert poster.faces_near(e, 1.5) is False and poster.faces_near(e, 4.0) is True
    r = run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    assert "a hand with a glass" in r.stdout + r.stderr


def test_marks_of_an_earlier_cut_leave_with_the_next_mark(project):
    e, _ = hands(project)
    mark(project, "--from", "0", "--to", "5", "--why", "an old hand")
    cap = read(e / "captions.json")
    cap["shots"][0]["src_start"] = 7.0
    write_json(e / "captions.json", cap)
    assert "earlier" in mark(project).stdout  # the list says which do not count
    mark(project, "--from", "1", "--to", "2", "--why", "a new hand")
    assert [i["why"] for i in read(e / "not_faces.json")["items"]] == ["a new hand"]
    assert mark(project, "--remove", "0", check=False).returncode != 0


def test_a_new_mark_asks_for_a_new_stage(project):
    # the subtitles' place and a callout on a person come from the faces
    import passport
    e, _ = hands(project)
    before = passport.staged_parts(e, None)["measures"]
    mark(project, "--from", "0", "--to", "5", "--why", "a hand")
    assert passport.staged_parts(e, None)["measures"] != before


# --- 4. back to back ------------------------------------------------------------------------------------------------------

BACK = {"start": 8.067, "dur": 3.466}  # 8.067 + 3.466 = 11.533000000000001
ZONE = {"start": 11.533, "end": 14.0, "box": [40, 250, 800, 300], "what": "scene c04"}


def test_a_window_does_not_cover_the_scene_that_starts_where_it_ends(project):
    import vp_scenes
    e, _ = hands(project)
    assert BACK["start"] + BACK["dur"] > ZONE["start"]
    plan = {"duration": 20.0, "keep_clear": [ZONE]}
    ask = lambda ins: [m for m in vp_scenes.window_issues(e, plan, {**ins, "mode": "overlay"}, [40, 250, 800, 300]) if "scene c04" in m]
    assert ask(BACK) == []
    assert ask({**BACK, "dur": BACK["dur"] + 0.034}) != []  # one frame over it is an overlap


# --- the smaller ones -----------------------------------------------------------------------------------------------------

def test_doctor_sees_another_remotion_installed_than_the_project_asks_for(tmp_path, monkeypatch):
    import doctor
    row = lambda: next(r for r in doctor.rows if r["name"].startswith("node_modules"))
    for asks, have, ok in (("4.0.526", "4.0.526", True), ("4.0.526", "4.0.545", False), ("4.0", "4.0.545", True)):  # "4.0" is a range
        write_json(tmp_path / "package.json", {"dependencies": {"remotion": asks, "@remotion/cli": asks}})
        write_json(tmp_path / "node_modules" / "remotion" / "package.json", {"version": have})
        monkeypatch.setattr(doctor, "rows", [])
        doctor.check_node(tmp_path)
        assert bool(row()["ok"]) is ok, row()


@needs_ffmpeg
def test_a_reel_without_subtitles_is_not_warned_about_them(project, staged):
    write_json(staged / "faces.json", {"w": 1080, "h": 1920, "step": 0.25, "geometry": "cover", "filter": {"v": 99},
                                       "samples": [{"t": 0.0, "faces": [[300, 1200, 400, 500, 0.95]]}]})
    r = stage(project)
    assert "chin" not in r.stdout + r.stderr


@needs_ffmpeg
def test_the_passports_command_names_the_remotion_project_it_knows(project, staged):
    cfg = project / "it-reelsmaker.json"
    write_json(cfg, {**(read(cfg) if cfg.is_file() else {}), "remotion_dir": "rem"})
    edit(staged, "hook", accent="ceiling")
    run_script("visual_plan.py", "init", "edit/s1", "--no-speech", "--force", cwd=project)
    other = project.parent / "elsewhere"  # the reel's own project says where, not the folder of the command
    other.mkdir()
    r = run_script("passport.py", staged, cwd=other)
    assert "--remotion <project>" not in r.stdout, r.stdout
    assert "<project>" not in next_of(project) and "rem" in next_of(project).split("--remotion ")[1].split()[0]
