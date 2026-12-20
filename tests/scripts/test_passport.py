"""The reel's passport: what the files of a reel were made from, read by every script in one way. Each test is a thing
that happens to a person: the project folder moves, the rough cut is made again, a render fails."""
import argparse
import json
import os
import shutil
import time
from pathlib import Path

import pytest

from conftest import ffmpeg, make_video, needs_ffmpeg, run_script, write_json
from test_longform import cards, check, series  # noqa: F401 (series is a fixture)
from test_plan import captions, plan_project
from test_review_2026_12_19 import remotion
from test_transcribe import STUBS
from test_transcribe_online import KEY, TEXT, local_transcript, online, run  # noqa: F401 (online is a fixture)


def read(f):
    return json.loads(Path(f).read_text(encoding="utf-8"))


# --- where the files come from: a project folder that moved ------------------------------------------------------------

def move(project, name="moved", lose_times=False):
    """The project folder under another name, as after a rename or on another computer -> its new path."""
    os.chdir(project.parent)  # Windows does not rename the current folder
    new = project.rename(project.with_name(name))
    if lose_times:
        for f in new.rglob("*"):
            if f.is_file():
                os.utime(f, (1_700_000_000, 1_700_000_000))
    return new


def transcribe(project, *args, **kw):
    return run_script("transcribe.py", "edit/4821", "IMG_4821.MOV", *args, cwd=project, env=STUBS, **kw)


def corrected(project):
    """A transcript with a word put right by hand."""
    make_video(project / "IMG_4821.MOV", 360, 640, 4.0)
    transcribe(project)
    f = project / "edit" / "4821" / "transcripts" / "IMG_4821.json"
    doc = read(f)
    doc["words"][0]["text"] = "CORRECTED"
    write_json(f, doc)
    return f.relative_to(project)


@needs_ffmpeg
@pytest.mark.parametrize("lose_times", [False, True])
def test_corrected_words_survive_a_move_of_the_project(project, lose_times):
    f = corrected(project)
    new = move(project, lose_times=lose_times)
    r = transcribe(new)
    assert r.stdout.startswith("cached")
    assert read(new / f)["words"][0]["text"] == "CORRECTED"


@needs_ffmpeg
@pytest.mark.parametrize("how", ["another recording", "--force"])
def test_a_new_transcript_leaves_the_corrected_one_beside_it(project, how):
    f = corrected(project)
    if how == "--force":
        transcribe(project, "--force")
    else:
        make_video(project / "IMG_4821.MOV", 360, 640, 6.0)
        transcribe(project)
    assert read(project / f)["words"][0]["text"] == "Hello"
    assert read(project / f.with_name("IMG_4821.prev.json"))["words"][0]["text"] == "CORRECTED"
    transcribe(project, "--force")  # the same words again: no second copy
    assert len(list((project / f).parent.glob("*.prev*.json"))) == 1


@needs_ffmpeg
def test_another_recording_under_the_old_name_is_transcribed_after_a_move(project):
    # the guard must not go too far: after the move the file was also replaced by another take
    f = corrected(project)
    new = move(project)
    make_video(new / "IMG_4821.MOV", 360, 640, 6.0)
    assert not transcribe(new).stdout.startswith("cached")
    assert read(new / f)["words"][0]["text"] == "Hello"


@needs_ffmpeg
def test_two_cameras_with_one_name_still_stop(project):
    make_video(project / "IMG_4821.MOV", 360, 640, 4.0)
    transcribe(project)
    make_video(project / "b" / "IMG_4821.MOV", 360, 640, 5.0)
    r = run_script("transcribe.py", "edit/4821", "b/IMG_4821.MOV", cwd=project, env=STUBS, check=False)
    assert r.returncode != 0 and "another recording with the same file name" in r.stderr


@needs_ffmpeg
def test_a_copy_beside_the_original_is_the_same_recording(project):
    # copied to another disk without the times, the original still there: "belongs to another recording", and the cut stopped
    f = corrected(project)
    write_json(project / "edit" / "4821" / "cut.json", {"fps": 30, "scale": "none", "balance": False, "sources": {"a": {"file": "IMG_4821.MOV"}},
                                                        "ranges": [{"start": 0.3, "end": 2.0}]})
    new = project.with_name("copy")
    shutil.copytree(project, new)
    for x in new.rglob("*"):
        if x.is_file():
            os.utime(x, (1_700_000_000, 1_700_000_000))
    assert transcribe(new).stdout.startswith("cached") and read(new / f)["words"][0]["text"] == "CORRECTED"
    run_script("cut.py", "edit/4821", "--dry-run", cwd=new)
    with open(new / "IMG_4821.MOV", "r+b") as x:  # the same size and another content: another recording
        x.seek(-1, 2)
        last = x.read(1)
        x.seek(-1, 2)
        x.write(bytes([last[0] ^ 1]))
    os.utime(new / "IMG_4821.MOV", (1_700_000_000, 1_700_000_000))
    r = transcribe(new, check=False)
    assert r.returncode != 0 and "another recording" in r.stderr


def two_recorders(project):
    """front/take.wav and side/take.wav: PCM of the same length is the same size, and both recorders stopped in one second."""
    for d, hz in (("front", 440), ("side", 660)):
        (project / d).mkdir()
        ffmpeg("-f", "lavfi", "-i", f"sine=f={hz}:d=4:r=48000", "-c:a", "pcm_s16le", project / d / "take.wav")
        os.utime(project / d / "take.wav", (1_700_000_000, 1_700_000_000))
    a, b = project / "front" / "take.wav", project / "side" / "take.wav"
    assert a.stat().st_size == b.stat().st_size and a.read_bytes() != b.read_bytes()


@needs_ffmpeg
def test_two_recordings_of_one_size_and_time_are_not_one(project):
    # the second recorder's file was "cached" with the words of the first (Codex review of #76)
    two_recorders(project)
    run_script("transcribe.py", "edit/two", "front/take.wav", cwd=project, env=STUBS)
    f = project / "edit" / "two" / "transcripts" / "take.json"
    before = f.read_bytes()
    r = run_script("transcribe.py", "edit/two", "side/take.wav", cwd=project, env=STUBS, check=False)
    assert r.returncode != 0 and "another recording with the same file name" in r.stderr
    assert f.read_bytes() == before
    r = run_script("transcribe.py", "edit/two", "side/take.wav", "--force", cwd=project, env=STUBS)
    assert Path(read(f)["source_identity"]["path"]) == (project / "side" / "take.wav").resolve()


@needs_ffmpeg
def test_a_copy_with_its_time_beside_the_original_keeps_its_words(project):
    # the guard must not go too far: a backup made with the times kept, the original still there
    f = corrected(project)
    new = project.with_name("backup")
    shutil.copytree(project, new)
    assert (new / "IMG_4821.MOV").stat().st_mtime_ns == (project / "IMG_4821.MOV").stat().st_mtime_ns
    assert transcribe(new).stdout.startswith("cached") and read(new / f)["words"][0]["text"] == "CORRECTED"


@needs_ffmpeg
@pytest.mark.parametrize("lose_times,old_marks", [(False, False), (True, False), (False, True)])
def test_a_clip_is_not_cut_again_after_a_move(series, lose_times, old_marks):  # noqa: F811
    project, _, _ = series
    cards(project, [{"id": "01", "parts": [{"from_words": "A weak candidate blames", "to_words": "and the boss.", "near": 30}]}])
    check(project)
    run_script("longform.py", "mark", "edit/talk", "01", "--as", "approved", cwd=project)
    run_script("longform.py", "extract", "edit/talk", "01", cwd=project)
    ce = project / "edit" / "talk-01"
    write_json(ce / "cut.json", {**read(ce / "cut.json"), "speed": 1.1})
    tr = read(ce / "transcripts" / "talk-01a.json")
    tr["words"][0]["text"] = "CORRECTED"
    write_json(ce / "transcripts" / "talk-01a.json", tr)
    if old_marks:  # a series checked and extracted by 1.41: the marks had the transcript's time in them
        import longform
        e = project / "edit" / "talk"
        st = longform.stream(e, read(e / "longform.json"))
        m, c = read(e / "longform.json"), read(e / "clips.json")
        rec = m["clips"]["01"]
        rec["inputs"] = longform.inputs_of(m, [p["resolved"] for p in c["clips"][0]["parts"]], rec["pad"], st["rev_before"])
        c["clips"][0]["check"]["rev"] = st["rev_before"]
        write_json(e / "longform.json", m)
        write_json(e / "clips.json", c)
    ce = move(project, lose_times=lose_times) / "edit" / "talk-01"
    before = (ce / "src" / "talk-01a.mp4").stat().st_mtime_ns
    r = run_script("longform.py", "extract", "edit/talk", "01", cwd=ce.parents[1])
    assert (ce / "src" / "talk-01a.mp4").stat().st_mtime_ns == before and "changed since" not in r.stderr
    assert read(ce / "cut.json")["speed"] == 1.1 and not list(ce.glob("cut.prev-*.json"))
    assert read(ce / "transcripts" / "talk-01a.json")["words"][0]["text"] == "CORRECTED"


@needs_ffmpeg
@pytest.mark.parametrize("wav", ["kept", "deleted"])
def test_the_cloud_is_not_paid_twice_after_a_move(online, project, monkeypatch, capsys, wav):  # noqa: F811
    make_video(project / "IMG_4821.MOV", 360, 640, 3.0)
    local_transcript(project)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    sent = []
    monkeypatch.setattr(online, "openai_call", lambda *a, **k: sent.append(1) or {"text": TEXT})
    assert run(online, "--yes") == 0 and len(sent) == 1
    new = move(project)
    if wav == "deleted":
        for f in (new / "edit" / "4821").glob("audio16k-*"):
            f.unlink()
    monkeypatch.chdir(new)
    capsys.readouterr()
    assert run(online, "--yes") == 0 and len(sent) == 1
    assert "cached" in capsys.readouterr().out


# --- what kind of video it is: one answer for every script ---------------------------------------------------------------

def reel(project, cut, plan=None, reel=None, left=()):
    """A reel's folder with the captions.json of one kind of cut, a plan's format and the files an earlier cut left."""
    e = plan_project(project, reel)
    cap = {"footage": captions(),
           "live sound": {**captions(), "words": []},
           "narration": {**captions(), "voice": {"file": "voice.wav"}},
           "text": {"duration": 6.0, "segments": [], "words": [], "clock_id": "abc",
                    "shots": [{"i": 0, "kind": "video", "source": "a", "src_start": 0, "src_end": 6, "speed": 1, "out_start": 0,
                               "out_dur": 6, "move": "none", "look": None}]}}.get(cut)
    (e / "captions.json").unlink()
    if cap:
        write_json(e / "captions.json", cap)
    if plan:
        write_json(e / "visual_plan.json", {"id": "4821", "brand": "acme", "duration": 6.0, "segments": [], "inserts": [],
                                            **({} if plan == "footage" else {"format": plan})})
    for f in left:
        (e / f).write_bytes(b"x")
    return e


BOTH = ("final.mp4", "voice.wav")


@pytest.mark.parametrize("cut,plan,picture,heard,speech,conflict", [
    ("footage", "footage", "final.mp4", "final.mp4", True, None),
    ("live sound", "footage", "final.mp4", "final.mp4", False, None),     # live sound, no words: nothing is asked of it
    ("footage", "scenes-only", "final.mp4", None, False, None),           # the cut's sound is not in the video
    ("narration", "scenes-voice", None, "voice.wav", True, None),
    ("narration", "footage", None, "voice.wav", True, "--scenes-voice"),  # the plan of the video before
    ("footage", "scenes-voice", "final.mp4", "final.mp4", True, "no narration cut"),
    ("text", "silent", "final.mp4", "final.mp4", False, None),
    ("text", "footage", "final.mp4", "final.mp4", False, "--no-speech"),
    ("footage", "silent", "final.mp4", "final.mp4", True, "has speech"),
    (None, "footage", "final.mp4", "voice.wav", False, None),             # put together by hand: what is there
    ("footage", None, "final.mp4", "final.mp4", True, None),
])
def test_the_kind_of_a_reel_is_read_from_its_cut_and_plan(project, cut, plan, picture, heard, speech, conflict):
    from passport import reel_mode
    e = reel(project, cut, plan, left=BOTH)
    m = reel_mode(e)
    name = lambda p: p and p.name  # noqa: E731
    assert (name(m.picture), name(m.heard), m.speech) == (picture, heard, speech)
    assert m.conflict is None if conflict is None else conflict in m.conflict


def test_a_narration_put_together_by_hand_is_heard(project):
    from passport import reel_mode
    e = reel(project, "footage", left=["voice.wav"])  # words, voice.wav and no final.mp4
    assert reel_mode(e).heard == e / "voice.wav"


def test_a_scenes_only_videos_mascot_has_no_voice_of_an_old_cut(project):
    import mascot_plan
    e = reel(project, "footage", "scenes-only", left=["final.mp4"])
    assert mascot_plan.voice_track(e) is None
    r = run_script("mascot.py", "mouth", "edit/4821", cwd=project, check=False)
    assert r.returncode != 0 and "no narration track" in r.stderr
    # measured while the video still had that voice: it does not move the mouth now
    write_json(e / "mouth.json", {"version": mascot_plan.MOUTH_VERSION, "fps": 30, "frames": 60, "source": "final.mp4",
                                  "open": [1] * 60, "wide": [0.5] * 60, "stamp": mascot_plan.file_stamp(e / "final.mp4")})
    assert mascot_plan.load_mouth(e)[0] is None


@pytest.mark.parametrize("command", [["faces.py", "scan", "edit/4821"], ["defects.py", "edit/4821"], ["level.py", "edit/4821"],
                                     ["track.py", "edit/4821", "l01"], ["visual_plan.py", "shade", "edit/4821"],
                                     ["matte.py", "cut", "edit/4821", "--name", "a", "--from", "0", "--to", "1"]])
def test_an_old_cuts_picture_is_not_measured_for_a_narration(project, command):
    e = reel(project, "narration", left=BOTH)
    r = run_script(*command, cwd=project, check=False)
    assert r.returncode != 0 and "has no picture" in r.stdout + r.stderr, r.stdout + r.stderr
    assert (e / "final.mp4").read_bytes() == b"x" and not (e / "faces.json").exists()


def test_faces_are_measured_on_a_new_cut_before_its_plan(project, monkeypatch):
    import faces
    e = reel(project, "footage", "scenes-voice", left=BOTH)
    asked = []
    monkeypatch.setattr(faces, "scan_video", lambda video, *a: asked.append(video))
    faces.cmd_scan(argparse.Namespace(edit=str(e), video=None, step=0.25, raw=False, geometry="auto", frame=None))
    assert asked == [e / "final.mp4"]


@pytest.mark.parametrize("cut,plan,says", [("narration", "footage", "--scenes-voice"), ("footage", "scenes-voice", "no narration cut"),
                                           ("footage", "silent", "has speech"), ("text", "footage", "--no-speech")])
def test_a_plan_for_another_kind_of_cut_stops_and_stays_as_it_was(project, cut, plan, says):
    e = reel(project, cut, plan, {"voice": {"scenes-voice": "off_camera", "silent": "none"}.get(plan, "on_camera")}, left=BOTH)
    before = read(e / "visual_plan.json")
    r = run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    assert r.returncode != 0 and r.stdout.count(says) == 1, r.stdout + r.stderr
    after = read(e / "visual_plan.json")
    assert (after["duration"], after["segments"]) == (before["duration"], before["segments"])
    rem = remotion(project)
    for force in ([], ["--force"]):
        r = run_script("visual_plan.py", "stage", "edit/4821", "--remotion", rem, "--props", e / "reelkit-props.json", *force,
                       cwd=project, check=False)
        assert r.returncode != 0 and says in r.stdout + r.stderr and not (e / "reelkit-props.json").exists()


def test_a_talking_head_after_a_narration_gets_its_speaker_back(project):
    e = reel(project, "footage", "scenes-voice", {"voice": "off_camera"}, left=BOTH)
    r = run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    assert "voice" not in read(e / "reel.json") and "voice=off_camera removed" in r.stdout


@pytest.mark.parametrize("case", ["a voice over own shots", "no plan before", "asked for"])
def test_a_voice_off_camera_on_purpose_stays(project, case):
    e = reel(project, "footage", None if case == "no plan before" else "scenes-voice", {"voice": "off_camera"}, left=BOTH)
    if case == "a voice over own shots":
        cap = read(e / "captions.json")
        write_json(e / "captions.json", {**cap, "shots": [{"i": 0, "kind": "photo", "source": "p", "src_start": 0, "src_end": cap["duration"],
                                                           "speed": 1.0, "out_start": 0, "out_dur": cap["duration"], "move": "push", "look": None}]})
    r = run_script("visual_plan.py", "init", "edit/4821", *(["--set", "voice=off_camera"] if case == "asked for" else []), cwd=project)
    assert read(e / "reel.json")["voice"] == "off_camera"
    assert ("voice=on_camera" in r.stdout) == (case == "no plan before")


def test_a_leftover_no_voice_setting_does_not_hide_a_lost_voice(project):
    import master_audio
    e = reel(project, "footage", "footage", {"voice": "none"}, left=["final.mp4"])
    a = argparse.Namespace(edit=str(e), cover=None)
    assert master_audio.no_speech_dir(a) is None and master_audio.narration_of(a) == e


# --- the rough cut and what was measured on it --------------------------------------------------------------------------

def rough(project, own_picture=False, **cut):
    """edit/4821 with a two-piece cut.json of a 6 s video, its words and an extract."""
    make_video(project / "a.mp4", 180, 320, 6.0)
    e = project / "edit" / "4821"
    write_json(e / "transcripts" / "a.json", {"words": [{"text": t, "start": s, "end": s + 0.3, "type": "word"}
                                                        for t, s in (("one", 0.5), ("two", 1.5), ("three", 3.5), ("four", 4.5))]})
    write_json(e / "reel.json", {})
    picture = {}
    if own_picture:
        make_video(project / "b.mp4", 180, 320, 4.0, color="red")
        picture = {"picture": [{"from": "start", "to": 1.0, "shots": [{"source": "b", "start": 0.0}]}]}
    write_json(e / "cut.json", {"fps": 30, "scale": "none", "level": False, "balance": False,
                                "sources": {"a": {"file": "a.mp4"}, **({"b": {"file": "b.mp4", "strangers": []}} if own_picture else {})},
                                "ranges": [{"source": "a", "start": 0.3, "end": 2.3}, {"source": "a", "start": 3.2, "end": 5.2}],
                                **picture, **cut})
    return e


def cut_again(e, **change):
    write_json(e / "cut.json", {**read(e / "cut.json"), **change})


SHORTER = {"ranges": [{"source": "a", "start": 0.3, "end": 2.3}]}


@needs_ffmpeg
@pytest.mark.parametrize("own_picture", [False, True])
@pytest.mark.parametrize("fails", ["the extract", "the check"])
def test_a_failed_rebuild_leaves_the_rough_cut_before_it_whole(project, own_picture, fails, monkeypatch, capsys):
    import sys

    import cut
    e = rough(project, own_picture)
    monkeypatch.setattr(sys, "argv", ["cut.py", str(e)])
    cut.main()
    names = ("final.mp4", "captions.json", "edl.json")
    before = [(e / n).read_bytes() for n in names]
    cut_again(e, **SHORTER, extract={"b1": {"source": "a", "start": 0, "end": 1}})

    def broken(*a, **k):
        raise RuntimeError("the disk is full")
    monkeypatch.setattr(cut, "extract", broken) if fails == "the extract" else \
        monkeypatch.setattr(cut, "check_final", lambda *a, **k: ["video frames 1 differ from plan 60"])
    with pytest.raises((RuntimeError, SystemExit)):
        cut.main()
    assert [(e / n).read_bytes() for n in names] == before
    monkeypatch.undo()
    monkeypatch.chdir(project)
    run_script("cut.py", "edit/4821", cwd=project)  # and the next run goes through
    media = read(e / "captions.json")["media"]
    assert (media["file"], media["size"]) == ("final.mp4", (e / "final.mp4").stat().st_size)
    assert read(e / "captions.json")["duration"] < 3


def faces_of(e, **mark):
    write_json(e / "faces.json", {"w": 1080, "h": 1920, "step": 0.25, "geometry": "cover", "filter": {"v": 99},
                                  "samples": [{"t": 0.0, "faces": [[400, 400, 200, 250, 0.9]]}], **mark})


def validate(project):
    r = run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    return r.stdout


@needs_ffmpeg
def test_faces_and_defects_of_an_earlier_cut_are_named(project):
    from pic_track import shots_id
    plan_project(project)
    e = rough(project)
    write_json(e / "reel.json", {"brand": "acme"})
    run_script("cut.py", "edit/4821", cwd=project)
    mark = shots_id(read(e / "captions.json"))
    faces_of(e, shots_id=mark)
    write_json(e / "faces_defects.json", {"shots_id": mark, "on_camera": True,
                                          "defects": [{"id": "d01", "kind": "blink", "start": 1, "end": 1.2, "detail": "", "words": ""}]})
    assert "earlier rough cut" not in validate(project)
    # a corrected word and another color: the same picture, nothing to measure again
    cut_again(e, fix_at=[{"text": "one", "at": 0.5, "to": "ONE"}], look={"grade": "eq=contrast=1.1"})
    run_script("cut.py", "edit/4821", cwd=project)
    assert read(e / "captions.json")["words"][0]["text"] == "ONE"
    assert "measured on" not in validate(project) and shots_id(read(e / "captions.json")) == mark
    run_script("cut.py", "edit/4821", cwd=project)  # the same cut again: the same marks
    assert shots_id(read(e / "captions.json")) == mark
    cut_again(e, **SHORTER)
    run_script("cut.py", "edit/4821", cwd=project)
    out = validate(project)
    assert "warning: faces.json was measured on an earlier rough cut" in out
    assert "warning: faces_defects.json was measured on an earlier rough cut" in out


def test_faces_without_a_mark_are_judged_by_their_time(project):
    e = reel(project, "footage", "footage", left=["final.mp4"])
    faces_of(e)
    assert "faces.json" not in validate(project)  # measured after the cut: fine, as before the marks
    old = (e / "final.mp4").stat().st_mtime - 60
    os.utime(e / "faces.json", (old, old))
    assert "may be of an earlier picture" in validate(project)


def test_a_rough_cut_replaced_by_hand_is_named_and_not_stopped(project):
    e = reel(project, "footage", "footage", left=["final.mp4"])
    write_json(e / "captions.json", {**captions(), "media": {"file": "final.mp4", "size": 1}})
    run_script("visual_plan.py", "init", "edit/4821", "--force", cwd=project)
    assert "not the file captions.json was written with" not in validate(project)
    (e / "final.mp4").write_bytes(b"another file")
    assert "warning: final.mp4 is not the file captions.json was written with" in validate(project)
    rem = remotion(project)
    r = run_script("visual_plan.py", "stage", "edit/4821", "--remotion", rem, "--props", e / "reelkit-props.json", cwd=project, check=False)
    assert "not the file captions.json was written with" in r.stderr
    assert r.returncode == 0 and (e / "reelkit-props.json").is_file(), r.stdout + r.stderr


@needs_ffmpeg
def test_leveling_the_cut_again_keeps_its_mark(project):
    from passport import media_note
    e = rough(project)
    run_script("cut.py", "edit/4821", cwd=project)
    run_script("level.py", "edit/4821", cwd=project)
    assert media_note(e) is None and read(e / "captions.json")["media"]["size"] == (e / "final.mp4").stat().st_size


# --- the stage, the render and the master -------------------------------------------------------------------------------

def rendered(project, monkeypatch, ok=True):
    """kit.py render without Remotion: the "render" is a text file. -> a function (args) -> (code or message, was it run)."""
    import kit
    ran = []

    def fake(cmd, *a, **k):
        ran.append(cmd)
        if ok:
            Path(cmd[5]).write_bytes(b"a render")
        return 0 if ok else 1
    monkeypatch.setattr(kit, "run_logged", fake)
    monkeypatch.setattr(kit, "npx", lambda: "npx")
    monkeypatch.setattr(kit, "probe", lambda p: {"dur": 30.0})

    def go(*args, cmd="render"):
        ran.clear()
        try:
            code = kit.main([cmd, "edit/4821", "--remotion", str(project / "rem"), *args])
        except SystemExit as x:
            code = x.code
        return code, bool(ran)
    return go


def staged_reel(project):
    """A talking head with its faces, staged for the kit -> (edit folder, the Remotion project, a function that stages)."""
    e = reel(project, "footage", "footage", left=["final.mp4"])
    (e / "visual_plan.json").unlink()
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    write_json(project / "brands" / "acme" / "brand.json", {**read(project / "brands" / "acme" / "brand.json"), "last_used": "2026-01-01",
                                                            "colors": {"primary": "#0B3D2E", "accent": "#F2C14E", "text": "#FFFFFF"}})
    faces_of(e)
    rem = project / "rem"
    (rem / "src").mkdir(parents=True)
    write_json(rem / "package.json", {"name": "rem"})

    def stage(*more, props=None):
        return run_script("visual_plan.py", "stage", "edit/4821", "--remotion", rem, "--props", props or e / "reelkit-props.json", *more,
                          cwd=project, check=False)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    r = stage()
    assert r.returncode == 0, r.stdout + r.stderr
    return e, rem, stage


def test_a_changed_brand_color_reaches_the_render(project, monkeypatch):
    e, rem, stage = staged_reel(project)
    go = rendered(project, monkeypatch)
    assert go() == (0, True)  # nothing changed: nothing is asked
    import check as preflight
    assert preflight.staged(e, None)[1] == "ok"
    f = project / "brands" / "acme" / "brand.json"
    # `brand.py use`, and a field the Remotion project does not take: not a change of the look
    write_json(f, {**read(f), "last_used": "2026-12-19", "approver": "someone"})
    run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)  # check.py runs it before the render
    assert go() == (0, True)
    write_json(f, {**read(f), "colors": {**read(f)["colors"], "accent": "#FF0000"}})
    code, ran = go()
    assert not ran and "the brand" in code and "brand.py stage acme" in code and "--stale-props" in code
    assert preflight.staged(e, None)[1] == "FAIL"
    r = stage()  # half of the advice: the copy in the Remotion project is still the old one
    assert r.returncode != 0 and "brand.py stage acme" in r.stderr
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    assert stage().returncode == 0 and go() == (0, True)
    assert read(e / "reelkit-props.json")["brand"]["colors"]["accent"] == "#FF0000"


@pytest.mark.parametrize("change,named", [
    (lambda p, e: write_json(p / "reel-defaults.json", {"settings": {"subtitles": "plate"}}), "the settings"),
    (lambda p, e: faces_of(e, samples=[{"t": 0.0, "faces": [[400, 700, 200, 300, 0.9]]}]), "the measured faces"),
    (lambda p, e: write_json(e / "captions.json", {**read(e / "captions.json"), "words": read(e / "captions.json")["words"][1:]}), "the words"),
    (lambda p, e: write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]}), "the camera"),
    (lambda p, e: (e / "final.mp4").write_bytes(b"another cut"), "the rough cut's file"),
    (lambda p, e: write_json(e / "visual_plan.json", {**read(e / "visual_plan.json"), "hide_subtitles": [{"start": 1, "end": 2}]}), "the plan"),
])
def test_old_props_are_not_rendered_by_mistake(project, monkeypatch, change, named):
    e, rem, stage = staged_reel(project)
    go = rendered(project, monkeypatch)
    change(project, e)
    code, ran = go()
    assert not ran and f"({named}" in code and not (e / "render.json").exists()
    assert go("--stale-props") == (0, True)  # on purpose
    assert go("--frames", "0-29") == (0, True) and go("--frame", "3", cmd="still")[1]  # a look at a piece: only a warning
    assert stage().returncode == 0 and go() == (0, True)


def test_what_changes_no_frame_asks_for_no_new_stage(project, monkeypatch):
    e, rem, stage = staged_reel(project)
    go = rendered(project, monkeypatch)
    run_script("reelcfg.py", "save", "edit/4821", "--set", "music={\"source\": \"none\"}", cwd=project)
    write_json(e / "visual_plan.json", {**read(e / "visual_plan.json"), "accepted_defects": {"d01": {"kind": "blink", "why": "fine"}}})
    cap = read(e / "captions.json")
    write_json(e / "captions.json", {**cap, "media": {"file": "final.mp4", "size": (e / "final.mp4").stat().st_size}})
    assert go() == (0, True)


def test_the_stage_is_judged_by_the_reels_own_project(project, monkeypatch, tmp_path):
    from passport import stale_parts
    write_json(project / "reel-defaults.json", {"settings": {"subtitles_shade": 0.3}})
    e, rem, stage = staged_reel(project)
    elsewhere = tmp_path / "elsewhere"  # a Remotion project outside the editing project, the command run from there
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert stale_parts(e, e / "reelkit-props.json") == []


@pytest.mark.parametrize("staged", [None, "0123456789ab"])
def test_props_without_the_marks_are_rendered_as_before(project, monkeypatch, staged):
    e, rem, stage = staged_reel(project)
    props = read(e / "reelkit-props.json")
    del props["staged"]
    write_json(e / "reelkit-props.json", {**props, **({"staged": staged} if staged else {})})
    write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]})
    assert rendered(project, monkeypatch)() == (0, True)


def test_two_language_versions_do_not_age_each_other(project, monkeypatch):
    import subs
    e, rem, stage = staged_reel(project)
    go = rendered(project, monkeypatch)
    cap = read(e / "captions.json")
    write_json(subs.subs_file(e, "de"), {"lang": "de", "phrases": []})
    write_json(e / "captions-de.json", {"captions": subs.fingerprint(cap), "translation": subs.translation_id(read(subs.subs_file(e, "de"))),
                                        "duration": cap["duration"], "segments": [], "words": [{"text": "Hallo", "start": 0, "end": 1}]})
    run_script("reelcfg.py", "save", "edit/4821", "--set", "subtitles_lang=de", cwd=project)
    code, ran = go()
    assert not ran and "(the subtitle language)" in code  # the video's own file still has the other language
    de = e / "props-de.json"
    r = stage("--name", "4821-de", props=de)
    assert r.returncode == 0, r.stdout + r.stderr
    run_script("reelcfg.py", "save", "edit/4821", "--set", "subtitles_lang=null", cwd=project)
    assert go() == (0, True) and go("--props", str(de), "--out", str(rem / "out" / "de.mp4")) == (0, True)
    write_json(e / "captions-de.json", {**read(e / "captions-de.json"), "words": []})
    assert go() == (0, True) and not go("--props", str(de))[1]


@needs_ffmpeg
def test_an_old_file_is_not_mastered_after_a_failed_render(project):
    e = reel(project, "footage", "footage", left=["final.mp4"])
    old = make_video(project / "4821.mp4", 180, 320, 2.0)
    write_json(e / "render.json", {"out": str(old), "ok": False, "code": 1})
    past = time.time() - 600
    os.utime(old, (past, past))
    args = ("master_audio.py", old, "-o", project / "master.mp4", "--edit", e, "--no-sfx")
    r = run_script(*args, cwd=project, check=False)
    assert r.returncode != 0 and "not mastered" in r.stderr and not (project / "master.mp4").exists()
    os.utime(old, None)  # rendered by hand after the failure
    os.utime(e / "render.json", (past, past))
    r = run_script(*args, cwd=project, check=False)
    assert (project / "master.mp4").exists(), r.stdout + r.stderr


def test_the_cover_is_not_taken_from_a_render_before_the_last_stage(project, monkeypatch, capsys):
    import poster
    e, rem, stage = staged_reel(project)
    assert rendered(project, monkeypatch)() == (0, True)
    assert read(e / "render.json")["staged"] == read(e / "reelkit-props.json")["staged"]
    from passport import render_note
    out = read(e / "render.json")["out"]
    assert render_note(e, out) is None
    write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]})
    assert stage().returncode == 0
    assert "the camera changed" in render_note(e, out) and render_note(e, project / "other.mp4") is None
    with pytest.raises((SystemExit, Exception)):  # a text file has no frames; the warning comes before
        poster.cmd_pick(argparse.Namespace(edit=str(e), render=None, sheet=None, window=None, t=1.0, output=str(e / "cover.jpg")))
    assert "was rendered before the last stage" in capsys.readouterr().err


# --- the command: a reel picked up again --------------------------------------------------------------------------------

def test_the_passport_names_the_stale_step_and_the_next_command(project, monkeypatch):
    e, rem, stage = staged_reel(project)
    show = lambda: run_script("passport.py", "edit/4821", cwd=project).stdout  # noqa: E731
    out = show()
    assert "a video with a picture and sound" in out and "final.mp4" in out
    assert "next: check.py edit/4821, then kit.py render edit/4821" in out  # staged, not rendered
    assert rendered(project, monkeypatch)() == (0, True)
    assert "next: poster.py pick edit/4821" in show()
    write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]})
    out = show()
    assert "STALE" in out and "the camera" in out and "next: visual_plan.py stage edit/4821" in out
    assert stage().returncode == 0
    out = show()
    assert "was rendered before the last stage" in out and "next: check.py edit/4821" in out


def test_the_passport_of_reels_at_other_stages(project):
    e = reel(project, "narration", "footage", left=BOTH)
    out = run_script("passport.py", "edit/4821", cwd=project).stdout
    assert "a narration with no picture" in out and "next: 4821 is cut as a narration now" in out and "faces.json" not in out
    for f in ("captions.json", "visual_plan.json", "voice.wav", "final.mp4"):
        (e / f).unlink()
    assert "next: cut.py edit/4821" in run_script("passport.py", "edit/4821", cwd=project).stdout


def test_a_clip_staged_before_a_change_is_stale_in_the_series(project):
    import longform
    e, rem, stage = staged_reel(project)
    write_json(e / "cut.json", {"sources": {}})
    t = (e / "final.mp4").stat().st_mtime
    os.utime(e / "cut.json", (t - 60, t - 60))
    assert dict(longform.stage(e, project))["stage"] == "ok"
    os.utime(e / "final.mp4", None)  # copied to another computer: the times say nothing, the marks do
    os.utime(e / "reelkit-props.json", (t - 30, t - 30))
    assert dict(longform.stage(e, project))["stage"] == "ok"
    write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]})
    assert dict(longform.stage(e, project))["stage"] == "stale"
