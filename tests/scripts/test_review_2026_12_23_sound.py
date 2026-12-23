"""The cut, its sound and the narration (review 2026-12-23): the rough cut agrees with its dry run at the very end of a
recording, two builds of one video do not mix, the master keeps the loudness of a mono sound, what the person asked to leave out
stays out, another narration is not written over, and a broken file is named."""
import json
import os
import re
import wave
from array import array

import pytest

from conftest import ADDON, ffmpeg, make_speech, make_video, needs_ffmpeg, probe_streams, run_script, write_json
from speechlike import dense_speech
from test_longform import cards, check, series  # noqa: F401
from test_voice_online import (TEXT1, TEXT2, WORDS1, WORDS2, call, own_voice, plan_id, script, tts_answer, turn_on,  # noqa: F401
                               voice)


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


# --- the cut at the very end of a recording --------------------------------------------------------------------------------

def end_project(project, end, speed=1.0, sound=4.06):
    """A recording whose sound runs 0.06 s past its picture, 4.0 s, cut from its second second to `end`."""
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=25:duration=4", "-f", "lavfi", "-i", f"sine=f=300:d={sound}",
           "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", project / "talk.mp4")
    write_json(project / "edit" / "e1" / "cut.json", {
        "sources": {"main": {"file": "talk.mp4", "speed": speed}}, "scale": "none", "balance": False,
        "ranges": [{"source": "main", "start": 2.0, "end": end}]})
    write_json(project / "edit" / "e1" / "transcripts" / "talk.json",
               {"language_code": "en", "words": [{"text": "end.", "start": 3.5, "end": 4.0, "type": "word"}]})


@needs_ffmpeg
@pytest.mark.parametrize("speed", [1.0, 1.15])
def test_a_range_to_the_end_of_the_sound_is_built_as_the_dry_run_says(project, speed):
    # speech_mask.py proposes the end of the sound (4.033); the picture ends at 4.0, and the build stopped after encoding all
    end_project(project, 4.033, speed)
    dry = run_script("cut.py", "edit/e1", "--dry-run", cwd=project)
    assert "2.000-4.000" in dry.stdout and "ends at 4.033 s, the picture of the source at 4.000 s" in dry.stderr
    run_script("cut.py", "edit/e1", cwd=project)
    d = probe_streams(project / "edit" / "e1" / "final.mp4")
    planned = float(re.search(r"total ([\d.]+) s", dry.stdout).group(1))
    assert float(d["video"]["duration"]) == pytest.approx(planned, abs=0.002) == float(d["audio"]["duration"])


@needs_ffmpeg
def test_a_range_past_the_recording_still_stops_before_encoding(project):
    end_project(project, 4.1)
    r = run_script("cut.py", "edit/e1", cwd=project, check=False)
    assert r.returncode == 1 and "outside source duration" in r.stderr and not (project / "edit" / "e1" / "clips").exists()


@needs_ffmpeg
def test_a_second_build_of_the_same_video_waits_for_the_first(project):
    # both wrote seg_00.mp4, list.txt and the sound of one folder: pieces of the same length changed places unseen
    end_project(project, 4.0)
    e = project / "edit" / "e1"
    write_json(e / "cut.json", {**read(e / "cut.json"), "ranges": [{"start": 0.5, "end": 1.5}]})
    run_script("cut.py", "edit/e1", cwd=project)
    before = (e / "final.mp4").read_bytes()
    import threading
    import time

    import reels_common as rc
    seen = []
    with rc.locked(e / "clips"):  # another build of this video is going on
        t = threading.Thread(target=lambda: seen.append(run_script("cut.py", "edit/e1", cwd=project)))
        write_json(e / "cut.json", {**read(e / "cut.json"), "ranges": [{"start": 2.0, "end": 3.0}]})
        t.start()
        time.sleep(4)
        assert not seen and (e / "final.mp4").read_bytes() == before
        run_script("cut.py", "edit/e1", "--dry-run", cwd=project)  # looking changes nothing and needs no turn
    t.join(60)
    assert seen and read(e / "captions.json")["segments"][0]["src_start"] == 2.0


# --- the sound of the master --------------------------------------------------------------------------------------------------

def loudness(project, f):
    r = run_script("master_audio.py", f, "--check", cwd=project, check=False)
    return float(re.search(r"output: (-?[\d.]+) LUFS", r.stdout).group(1)), r


@needs_ffmpeg
def test_a_mono_voice_is_mastered_as_loud_as_a_stereo_one(project):
    dense_speech(project / "v.wav", dur=8.0, noise_db=-45)
    for name, ch in (("mono", "1"), ("stereo", "2")):
        ffmpeg("-f", "lavfi", "-i", "color=c=gray:size=180x320:rate=30:duration=8", "-i", project / "v.wav", "-ac", ch, "-c:a", "aac",
               "-pix_fmt", "yuv420p", "-shortest", project / f"{name}.mp4")
        r = run_script("master_audio.py", f"{name}.mp4", "-o", f"{name}-master.mp4", cwd=project, check=False)
        assert r.returncode == 0, (name, r.stdout)
    mono, stereo = (loudness(project, f"{n}-master.mp4")[0] for n in ("mono", "stereo"))
    assert abs(mono - stereo) <= 0.3 and abs(mono + 14) <= 1, (mono, stereo)


def tail(f, s=0.02):
    """The peaks of a WAV: its last s seconds and all of it."""
    with wave.open(str(f), "rb") as w:
        n, x = int(s * w.getframerate()) * 2, array("h", w.readframes(w.getnframes()))
    return max(map(abs, x[-n:])), max(map(abs, x))


@needs_ffmpeg
def test_music_made_in_code_keeps_its_own_start_and_end_without_edit(project):
    # the master took it for a licensed track when no reel was named, and its fades ate the opening and the button
    make_video(project / "render.mp4", 180, 320, 6.0, audio=False, color="gray")
    run_script("music.py", project / "mus.wav", "--dur", "6", "--bpm", "100", "--button", "4.0", cwd=project)
    r = run_script("master_audio.py", "render.mp4", "-o", "m.mp4", "--music", "mus.wav", cwd=project, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    rms = lambda f, a: float(re.search(r"RMS level dB: (-?[\d.]+)", __import__("subprocess").run(  # noqa: E731
        ["ffmpeg", "-hide_banner", "-ss", str(a), "-t", "0.12", "-i", str(project / f), "-af", "astats", "-f", "null", "-"],
        capture_output=True, text=True).stderr).group(1))
    shift = [rms("m.mp4", t) - rms("mus.wav", t) for t in (0.0, 1.8)]
    assert abs(shift[0] - shift[1]) < 1.5, shift  # one gain from the first beat on: nothing faded in
    # another WAV under that name is not mastered as if it were the one of beats.json
    run_script("music.py", project / "other.wav", "--dur", "6", "--bpm", "100", "--seed", "9", cwd=project)
    (project / "other.wav").replace(project / "mus.wav")
    r = run_script("master_audio.py", "render.mp4", "-o", "m2.mp4", "--music", "mus.wav", cwd=project, check=False)
    assert r.returncode == 1 and "belongs to another mus.wav" in r.stdout and not (project / "m2.mp4").exists()


@pytest.mark.parametrize("at", ["4.0", "3.0"])
def test_a_button_in_the_last_seconds_fades_with_the_video(project, at):
    run_script("music.py", project / "mus.wav", "--dur", "4.8", "--bpm", "100", "--button", at, cwd=project)
    end, peak = tail(project / "mus.wav", 0.005)
    assert end < 0.01 * peak
    silence = read(project / "mus.beats.json")["silence"]
    assert all(x["to"] > x["from"] for x in silence)


@needs_ffmpeg
def test_level_check_measures_a_narration(project):
    e = project / "edit" / "n1"
    e.mkdir()
    make_speech(project / "note.wav", [(0.3, 2.0), (2.5, 4.0)], 4.5, 48000)
    write_json(e / "cut.json", {"sources": {"voice": "note.wav"}, "ranges": [{"start": 0.2, "end": 4.2}]})
    write_json(e / "transcripts" / "note.json", {"words": [{"text": "hello", "start": 0.3, "end": 2.0, "type": "word"}]})
    run_script("cut.py", "edit/n1", cwd=project)
    before = (e / "voice.wav").read_bytes()
    r = run_script("level.py", "edit/n1", "--check", cwd=project)
    assert re.search(r"speech level per source \(dB\): voice -\d", r.stdout), r.stdout
    assert (e / "voice.wav").read_bytes() == before


def test_a_check_that_was_not_made_is_not_called_a_success(project, monkeypatch, capsys):
    import sys

    import check as ch
    (project / "edit" / "c1").mkdir()
    (project / "r.mp4").write_bytes(b"video")
    monkeypatch.setattr(ch, "step", lambda name, *a, **k: (name, "skip"))  # faces.py without OpenCV or the face model
    monkeypatch.setattr(ch, "contact_sheet", lambda *a: ("contact sheet", "ok"))
    monkeypatch.setattr(sys, "argv", ["check.py", "edit/c1", "--render", "r.mp4"])
    with pytest.raises(SystemExit) as ex:
        ch.main()
    said = capsys.readouterr().out.strip().splitlines()[-1]
    assert ex.value.code == 0 and said == "passed, but 1 not checked: faces audit"


# --- what is not to be touched ------------------------------------------------------------------------------------------------

@needs_ffmpeg
@pytest.mark.parametrize("ban", [{"start": 12, "end": 14, "why": "NDA"}, {"start": "00:12", "why": "NDA"}, {"end": 14, "why": "NDA"}],
                         ids=["a stretch", "to the end", "from the start"])
def test_a_topic_banned_after_the_approval_stays_out_of_the_clip(series, ban):
    # the person reads the approved list and only then says what must not go out
    project, _, _ = series
    cards(project, [{"id": "01", "parts": [{"from_words": "I look at numbers first", "to_words": "for the result.", "near": 11}]}])
    check(project)
    run_script("longform.py", "mark", "edit/talk", "01", "--as", "approved", cwd=project)
    f = project / "edit" / "talk" / "clips.json"
    write_json(f, {**read(f), "excluded": [ban]})
    assert "IN AN EXCLUDED STRETCH" in run_script("longform.py", "status", "edit/talk", cwd=project).stdout
    r = run_script("longform.py", "extract", "edit/talk", "01", cwd=project, check=False)
    assert r.returncode == 1 and "inside the excluded stretch" in r.stderr and "NDA" in r.stderr
    assert not (project / "edit" / "talk-01").exists()
    r = run_script("longform.py", "mark", "edit/talk", "01", "--as", "approved", cwd=project, check=False)
    assert r.returncode == 1 and "inside the excluded stretch" in r.stdout
    r = check(project, ok=False)
    assert r.returncode == 1 and "ERROR piece a" in r.stdout
    run_script("longform.py", "sheet", "edit/talk", cwd=project)
    assert "NDA" in (project / "edit" / "talk" / "series.md").read_text(encoding="utf-8")


@needs_ffmpeg
def test_an_excluded_stretch_without_any_time_is_named(series):
    project, _, _ = series
    cards(project, [{"id": "01", "parts": [{"start": 10, "end": 14}]}], excluded=[{"why": "politics"}])
    r = check(project, ok=False)
    assert r.returncode == 1 and "excluded 1 (politics)" in r.stderr and "Traceback" not in r.stderr


# --- the narration and what is already there -------------------------------------------------------------------------------------

def paid_script(voice, project, tmp_path, *blocks):
    own_voice(voice)
    e = script(project, *(t for t, _, _ in blocks))
    turn_on(e)
    voice.fake.tts = [(tts_answer(tmp_path, t, w, d), {}) for t, w, d in blocks]
    return e


ONE = (TEXT1, WORDS1, 2.5)
TWO = (TEXT2, WORDS2, 1.8)


@needs_ffmpeg
@pytest.mark.parametrize("theirs", ["the transcript", "the recording", "the source in cut.json"])
def test_the_persons_own_narration_is_not_written_over_and_nothing_is_paid(voice, project, tmp_path, capsys, theirs):
    e = paid_script(voice, project, tmp_path, ONE)
    pid = plan_id(voice, e, capsys)
    if theirs == "the transcript":
        f = write_json(e / "transcripts" / "narration.json", {"model": "faster-whisper medium int8", "words": [{"text": "Corrected"}]})
    elif theirs == "the recording":
        f = e / "generated" / "narration.wav"
        f.parent.mkdir()
        f.write_bytes(b"RIFF recorded on a phone")
    else:
        f = write_json(e / "cut.json", {"sources": {"narration": "narration.m4a"},
                                        "ranges": [{"source": "narration", "start": 0.7, "end": 6.4}]})
    before = f.read_bytes()
    code = call(voice, "run", e, "--yes", "--plan", pid)
    assert "another narration has this name" in str(code) and f.name in str(code)
    assert f.read_bytes() == before and not voice.fake.paid()


@needs_ffmpeg
def test_new_sound_and_its_words_take_their_places_together(voice, project, tmp_path, capsys, monkeypatch):
    e = paid_script(voice, project, tmp_path, ONE, ONE, TWO)  # a new neighbor is a new request: the first block is voiced twice
    script(project, TEXT1)
    assert call(voice, "run", e, "--yes", "--plan", plan_id(voice, e, capsys)) == 0
    files = [e / "generated" / "narration.wav", e / "transcripts" / "narration.json", e / "cut.json"]
    before = [f.read_bytes() for f in files]
    script(project, TEXT1, TEXT2)
    pid = plan_id(voice, e, capsys)
    import transcribe
    with monkeypatch.context() as m:  # the words do not pass the core's check
        m.setattr(transcribe, "check_doc", lambda doc: ["word 3: end before start"])
        assert "fails the core check" in str(call(voice, "run", e, "--yes", "--plan", pid))
    assert [f.read_bytes() for f in files] == before
    with open(files[1], "rb") if os.name == "nt" else monkeypatch.context() as held:  # an editor holds the transcript open
        if os.name != "nt":
            import reels_common
            save = reels_common.save_json

            def refuse(p, *a, **kw):  # this one file, as on Windows: the others are written
                if str(p) == str(files[1]):
                    raise PermissionError(13, "in use")
                return save(p, *a, **kw)
            held.setattr(reels_common, "save_json", refuse)
        assert "is open in another program" in str(call(voice, "build", e))
    assert [f.read_bytes() for f in files] == before
    assert call(voice, "build", e) == 0 and len(voice.fake.paid()) == 3
    assert len(read(files[1])["words"]) == len(WORDS1 + WORDS2) and files[0].read_bytes() != before[0]


@pytest.mark.parametrize("dur", [20.00052, 20.0005, 19.99949, 31.5])
def test_the_range_of_the_last_build_is_renewed_at_any_length(voice, project, dur):
    # 20.00052 s: 20.001 in cut.json, 20.0005 in the record: the range counted as edited by hand and kept the old end
    e = project / "edit" / "v1"
    wav, tr = e / "generated" / "narration.wav", e / "transcripts" / "narration.json"
    voice.contract(e, wav, tr, dur, {}, ["a"])
    voice.contract(e, wav, tr, 33.3, {"duration": round(dur, 4), "blocks": ["a"]}, ["b"])
    assert read(e / "cut.json")["ranges"] == [{"source": "narration", "start": 0.0, "end": 33.3, "beat": "narration"}]
    cut = read(e / "cut.json")
    cut["ranges"][0]["end"] = 30.0  # shortened by hand: kept
    write_json(e / "cut.json", cut)
    voice.contract(e, wav, tr, 40.0, {"duration": 33.3, "blocks": ["b"]}, ["c"])
    assert read(e / "cut.json")["ranges"][0]["end"] == 30.0


# --- a mistake in a file or a command is named ------------------------------------------------------------------------------------

@needs_ffmpeg
@pytest.mark.parametrize("text,says", [
    ('{"sources": {"main": "talk.mp4"}, "ranges": [{"start": 0, "end": 1},]}', ["cut.json: not valid JSON", "line 1 column"]),
    ('{"sources": {"main": "talk.mp4"}, "ranges": ["0-1"]}', ["cut.json: ranges", '"0-1"', "expected"]),
    ('{"sources": {"main": "talk.mp4"}, "ranges": [null]}', ["cut.json: ranges", "null"]),
    ('{"sources": {"main": "talk.mp4"}, "ranges": [{"start": 0, "end": 1}], "extract": {"a": [1, 2]}}', ["cut.json: extract", "[1, 2]"]),
    ('{"sources": ["talk.mp4"], "ranges": [{"start": 0, "end": 1}]}', ["cut.json: sources", "expected"]),
], ids=["a comma", "text range", "null range", "list extract", "list sources"])
def test_a_mistake_in_the_cut_list_is_named_without_a_traceback(project, text, says):
    make_video(project / "talk.mp4", 180, 320, 2.0)
    e = project / "edit" / "b1"
    e.mkdir()
    (e / "cut.json").write_text(text, encoding="utf-8")
    r = run_script("cut.py", "edit/b1", "--dry-run", cwd=project, check=False)
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert all(x in r.stderr for x in says), r.stderr


@needs_ffmpeg
@pytest.mark.parametrize("spans", ["3.7-0.3,abc", "0.3-", "2.0-1.0"])
def test_spans_that_are_no_seconds_are_explained(project, spans):
    make_speech(project / "a.wav", [(0.5, 2.0)], 3)
    r = run_script("speech_mask.py", "a.wav", "--spans", spans, cwd=project, check=False)
    assert r.returncode == 2 and "--spans 3.1-7.4,9.0-12.5" in r.stderr and "Traceback" not in r.stderr


@needs_ffmpeg
def test_a_scene_sound_without_its_second_is_named(project):
    make_video(project / "render.mp4", 180, 320, 3.0)
    make_speech(project / "pop.wav", [(0.0, 0.2)], 0.3, 48000)
    write_json(project / "sfx.json", {"sounds": [{"file": "pop.wav", "what": "a tap"}]})
    r = run_script("master_audio.py", "render.mp4", "-o", "m.mp4", "--sfx", "sfx.json", cwd=project, check=False)
    assert r.returncode == 1 and 'sound 1 {"file": "pop.wav"' in r.stderr and '"at"' in r.stderr and "Traceback" not in r.stderr


def test_keys_list_shows_no_part_of_a_key(tmp_path):
    f = tmp_path / "keys.env"
    f.write_text("FAL_KEY=fal-secret-value-5678\n", encoding="utf-8")
    r = run_script("reels_online.py", "keys", "list", env={"REELS_KEYS_FILE": str(f), "PEXELS_API_KEY": "pexels-secret-1234"}, scripts=ADDON)
    lines = {x.split()[0]: x.split(None, 1)[1] for x in r.stdout.splitlines() if x.startswith("  ")}
    assert lines["FAL_KEY"] == "set (file)" and lines["PEXELS_API_KEY"] == "set (environment)" and lines["GIPHY_API_KEY"] == "not set"
