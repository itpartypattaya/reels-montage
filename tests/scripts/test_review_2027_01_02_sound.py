"""The 2027-01-02 review, the sound and the words: the last frame of a master with music, a render without its voice, what was left out of a
series, the person's own narration, a transcript kept under another recording's name."""
import json
import subprocess
from types import SimpleNamespace

import pytest

from conftest import ADDON, ffmpeg, make_speech, make_video, needs_ffmpeg, needs_pillow, run_script, write_json
from test_longform import cards, check, series  # noqa: F401 (series is a fixture)
from test_plan import plan_project
from test_review_2026_12_20_assets import cut_args, figure_engine
from test_review_2026_12_23 import read
from test_review_2026_12_23_sound import ONE, TWO, end_project, paid_script
from test_voice_online import call, plan_id, script, voice  # noqa: F401 (voice is a fixture)


def master(project, *args, ok=True):
    return run_script("master_audio.py", "render.mp4", "-o", "m.mp4", *args, cwd=project, check=ok)


def frames(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of",
                        "csv=p=0", str(f)], capture_output=True, text=True, check=True)
    return int(r.stdout.strip().strip(","))


# --- the master -------------------------------------------------------------------------------------------------------

@needs_ffmpeg
@pytest.mark.parametrize("voiced", [True, False])
def test_a_master_with_music_keeps_the_last_frame(project, voiced):
    # 130 frames are 4.3333 s: the sound was cut at 4.333, and the picture lost a frame with it
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30", *(["-f", "lavfi", "-i", "sine=f=300"] if voiced else []), "-frames:v", "130",
           *(["-t", "4.4"] if voiced else []), "-c:v", "libx264", "-pix_fmt", "yuv420p", project / "render.mp4")
    assert frames(project / "render.mp4") == 130
    make_speech(project / "music.wav", [(0, 8)], 8, 48000)
    master(project, "--music", "music.wav")
    assert frames(project / "m.mp4") == 130


@needs_ffmpeg
@pytest.mark.parametrize("rate,n", [("30", 130), ("30000/1001", 130), ("24", 100)])
def test_a_master_of_a_voice_alone_keeps_the_last_frames(project, rate, n):
    # the sound of the render is a few ms shorter than its picture: 130 frames became 128
    ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=180x320:rate={rate}", "-f", "lavfi", "-i", "sine=f=300", "-frames:v", n, "-t", f"{n / eval(rate) - 0.02:.3f}",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", project / "v.mp4")
    ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=180x320:rate={rate}", "-i", project / "v.mp4", "-map", "0:v", "-map", "1:a", "-frames:v", n, "-c:v",
           "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy", project / "render.mp4")
    assert frames(project / "render.mp4") == n
    master(project)
    assert frames(project / "m.mp4") == n


@needs_ffmpeg
def test_a_render_that_lost_its_voice_is_known_without_edit(project):
    e = plan_project(project)
    write_json(e / "visual_plan.json", {"id": "4821", "duration": 30.0, "inserts": []})
    make_video(project / "render.mp4", 180, 320, 2.0, audio=False)
    write_json(e / "render.json", {"out": str(project / "render.mp4"), "ok": True})
    r = master(project, ok=False)
    assert r.returncode != 0 and "the voice did not reach the render" in r.stdout and not (project / "m.mp4").exists()
    master(project, "--voice-removed")
    assert (project / "m.mp4").is_file()


@needs_ffmpeg
@pytest.mark.parametrize("name", ["m.new.mp4", "m-rejected.mp4"])
def test_a_render_is_not_lost_to_the_masters_own_file_names(project, name):
    make_video(project / name, 180, 320, 1.0)
    was = (project / name).read_bytes()
    r = run_script("master_audio.py", name, "-o", "m.mp4", cwd=project, check=False)
    assert r.returncode != 0 and "another name" in r.stderr and (project / name).read_bytes() == was


@needs_ffmpeg
def test_music_that_starts_after_the_end_of_the_track_is_named(project):
    make_video(project / "render.mp4", 180, 320, 2.0)
    make_speech(project / "music.wav", [(0, 3)], 3, 48000)
    r = master(project, "--music", "music.wav", "--music-start", "10", ok=False)
    assert r.returncode != 0 and "3.0 s long" in r.stderr and "--music-start" in r.stderr and not (project / "m.mp4").exists()


# --- the rough cut ----------------------------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_range_to_the_end_of_a_longer_sound_is_cut_at_the_last_picture(project):
    # speech_mask.py proposes the end of the sound, 0.3 s after the picture: it was "invalid range", with no number in it
    end_project(project, 4.3, sound=4.3)
    r = run_script("cut.py", "edit/e1", "--dry-run", cwd=project)
    assert "2.000-4.000" in r.stdout and "the picture of the source at 4.000 s" in r.stderr
    end_project(project, 5.0, sound=4.3)
    r = run_script("cut.py", "edit/e1", "--dry-run", cwd=project, check=False)
    assert r.returncode != 0 and "4.000 s" in r.stderr


@needs_ffmpeg
def test_a_cutaway_shorter_than_a_frame_is_refused(project):
    end_project(project, 3.0)
    f = project / "edit" / "e1" / "cut.json"
    write_json(f, {**read(f), "extract": {"tiny": {"start": 0.016, "end": 0.020}}})
    r = run_script("cut.py", "edit/e1", "--dry-run", cwd=project, check=False)
    assert r.returncode != 0 and "extract tiny" in r.stderr


def test_a_reply_is_no_part_of_the_word_before_it():
    from transcribe import join_hyphen_parts

    def joined(*texts):
        return [w["text"] for w in join_hyphen_parts([{"text": t, "start": k * 0.3, "end": k * 0.3 + 0.25} for k, t in enumerate(texts)])]
    assert joined("No.", "-Yes") == ["No.", "-Yes"]
    assert joined("no", "-no", "-no.") == ["no-no-no."] and joined("top", "-10") == ["top-10"]


# --- what is left out of a series ------------------------------------------------------------------------------------

def approve(project, **extra):
    cards(project, [{"id": "01", "parts": [{"from_words": "I look at numbers first", "to_words": "for the result.", "near": 11}]}], **extra)
    check(project)
    run_script("longform.py", "mark", "edit/talk", "01", "--as", "approved", cwd=project)
    return read(project / "edit" / "talk" / "clips.json")["clips"][0]["parts"][0]["resolved"]


def extract(project):
    run_script("longform.py", "extract", "edit/talk", "01", cwd=project)
    return read(project / "edit" / "talk" / "longform.json")["clips"]["01"]["pieces"][0]


@needs_ffmpeg
def test_what_is_left_out_is_not_in_the_margin_of_a_clip(series):  # noqa: F811
    project, _, words = series
    at = approve(project)
    before, after = {"start": at["start"] - 2.0, "end": at["start"] - 0.1, "why": "NDA"}, {"start": at["end"] + 0.5, "end": at["end"] + 2, "why": "NDA"}
    assert extract(project)["offset"] < before["end"]  # first without the ban: the margin is there
    approve(project, excluded=[before, after])
    p = extract(project)  # named later: the file with those words is cut anew
    assert before["end"] - 1e-3 <= p["offset"] <= at["start"] and at["end"] - 1e-3 <= p["end"] <= after["start"] + 1e-3
    got = [w for w in read(project / p["transcript"])["words"] if w.get("type", "word") == "word"]
    banned = {w["text"] for w in words if before["start"] <= w["start"] and w["end"] <= before["end"]}
    assert got and all(w["start"] + p["offset"] >= before["end"] - 0.06 for w in got), (got[0], banned)


@needs_ffmpeg
def test_a_stretch_that_ends_before_it_starts_is_named(series):  # noqa: F811
    project, _, _ = series
    cards(project, [{"id": "01", "parts": [{"start": 10, "end": 14}]}], excluded=[{"start": "00:30", "end": "00:10", "why": "politics"}])
    r = check(project, ok=False)
    assert r.returncode == 1 and "excluded 1 (politics)" in r.stderr and "not after its start" in r.stderr


@needs_ffmpeg
def test_a_piece_that_was_only_deleted_keeps_the_edited_cut_list(series):  # noqa: F811
    project, _, _ = series
    approve(project)
    p = extract(project)
    f = project / "edit" / "talk-01" / "cut.json"
    edited = {**read(f), "ranges": [{"source": "a", "start": 3.1, "end": 5.2}]}
    write_json(f, edited)
    (project / p["file"]).unlink()
    extract(project)
    assert (project / p["file"]).is_file() and read(f) == edited and not list(f.parent.glob("cut.prev-*"))


# --- the cut-out figure ----------------------------------------------------------------------------------------------

@needs_ffmpeg
@needs_pillow
def test_a_figure_that_failed_its_checks_leaves_the_one_before(project, monkeypatch):
    import matte
    e = plan_project(project)
    make_video(e / "final.mp4", 144, 256, 2.0)
    matte.cmd_cut(cut_args(), figure_engine()[0])
    files = [e / "matte" / n for n in ("host.webm", "host.json", "host-check.png")]
    before = [f.read_bytes() for f in files]
    with pytest.raises(SystemExit, match="ends at about 2.00 s"):  # 1.5-2.8 s of a video of 2 s
        matte.cmd_cut(cut_args(start=1.5, end=2.8), figure_engine()[0])
    pack = matte.pack_cmd

    def opaque(*a):  # a build of ffmpeg that drops the transparency
        return [x if x != "yuva420p" else "yuv420p" for x in map(str, pack(*a))]
    monkeypatch.setattr(matte, "pack_cmd", opaque)
    with pytest.raises(SystemExit, match="alpha"):
        matte.cmd_cut(cut_args(start=0.5, end=1.0), figure_engine()[0])
    assert [f.read_bytes() for f in files] == before


# --- the narration and the transcripts --------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_recording_put_in_place_of_the_made_narration_is_not_written_over(voice, project, tmp_path, capsys):  # noqa: F811
    e = paid_script(voice, project, tmp_path, ONE, ONE, TWO)
    script(project, ONE[0])
    assert call(voice, "run", e, "--yes", "--plan", plan_id(voice, e, capsys)) == 0
    f = e / "generated" / "narration.wav"
    assert call(voice, "build", e) == 0  # its own file is renewed
    make_speech(f, [(0.2, 2.0)], 3.3, 48000)  # the person read it aloud
    mine = f.read_bytes()
    assert "another narration has this name" in str(call(voice, "build", e))
    script(project, ONE[0], TWO[0])
    paid, pid = len(voice.fake.paid()), plan_id(voice, e, capsys)
    assert "another narration has this name" in str(call(voice, "run", e, "--yes", "--plan", pid))
    assert f.read_bytes() == mine and len(voice.fake.paid()) == paid
    script(project, ONE[0])
    (e / "transcripts" / "narration.json").unlink()  # the words of the made one do not fit it any more
    assert "another narration has this name" in str(call(voice, "build", e)) and f.read_bytes() == mine


@needs_ffmpeg
def test_a_price_is_asked_only_after_it_was_shown(voice, project, tmp_path, capsys):  # noqa: F811
    # `voice run` named a command with --yes that the next run refused: the person was asked twice
    e = paid_script(voice, project, tmp_path, ONE)
    assert call(voice, "run", e) == 3
    assert "voice plan" in (said := capsys.readouterr().out) and "--yes" not in said
    pid = plan_id(voice, e, capsys)
    assert call(voice, "run", e) == 3 and f"--yes --plan {pid}" in capsys.readouterr().out
    assert call(voice, "run", e, "--yes", "--plan", pid) == 0


def test_two_recordings_with_names_alike_keep_their_own_transcripts(project, monkeypatch):
    monkeypatch.syspath_prepend(str(ADDON))
    import transcribe_online as to
    from reels_common import file_identity
    e, docs = project / "edit" / "4821", {}
    for k, name in enumerate(("take", "take.local")):
        src = project / f"{name}.wav"
        src.write_bytes(b"RIFF" + bytes(10 + k))
        docs[name] = {"model": "faster-whisper medium int8", "language_code": "en", "source_identity": file_identity(src),
                      "words": [{"text": name, "start": 0.1, "end": 0.5, "type": "word"}]}
        write_json(e / "transcripts" / f"{name}.json", docs[name])
    a = SimpleNamespace(language="en", edit="edit/4821", source="take.wav")
    doc, _ = to.local_words(e, project / "take.wav", docs["take"]["source_identity"], a)
    assert doc == docs["take"] and read(e / "transcripts" / "take.local.json") == docs["take.local"]
    assert read(e / "transcripts" / "take.local-2.json") == docs["take"]


def test_an_opening_bracket_goes_with_the_word_after_it(monkeypatch):
    monkeypatch.syspath_prepend(str(ADDON))
    import transcribe_online as to
    said = [{"text": t, "start": k * 1.0, "end": k + 0.8} for k, t in enumerate(("他说", "你好", "再见"))]
    assert [w["text"] for w in to.lay_text(said, "他说「你好」。“再见”")[0]] == ["他说", "「你好」。", "“再见”"]


def test_an_inline_props_is_never_taken_for_a_file_name(project, monkeypatch):
    # Linux and macOS: a name over 255 bytes is an error of its own, after the fixed file was already in place
    import patch_render
    from pathlib import Path
    was = Path.is_file

    def is_file(self):
        if len(self.name) > 255:
            raise OSError(36, "File name too long")
        return was(self)
    monkeypatch.setattr(Path, "is_file", is_file)
    assert patch_render.recorded(json.dumps({"lines": ["x" * 300]}), project / "a.mp4", project / "b.mp4") is None
