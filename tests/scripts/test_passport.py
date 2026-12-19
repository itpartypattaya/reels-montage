"""The reel's passport: what the files of a reel were made from, read by every script in one way. Each test is a thing
that happens to a person: the project folder moves, the rough cut is made again, a render fails."""
import json
import os
import shutil
from pathlib import Path

import pytest

from conftest import make_video, needs_ffmpeg, run_script, write_json
from test_longform import cards, check, series  # noqa: F401 (series is a fixture)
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
