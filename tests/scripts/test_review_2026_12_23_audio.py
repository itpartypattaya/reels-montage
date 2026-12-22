"""Review of 2026-12-22, the music in the master: the drop is reported where it is heard, a track in WebM or MKV keeps its
length, and the music the brief chose reaches the master of a reel with speech too."""
import json
import re

import pytest

from conftest import ffmpeg, needs_ffmpeg, run_script, write_json
from test_media import band_db

pytestmark = needs_ffmpeg

HIGH = "highpass=f=2000,highpass=f=2000"  # the test tracks play at 3 kHz, the voice at 300 Hz


def candidates(r):
    return [float(x) for x in re.findall(r"drop candidate ~([\d.]+) s", r.stdout)]


# --- the track's drop ------------------------------------------------------------------------------------------------

def test_the_drop_is_reported_at_the_second_it_is_heard(project):
    # Requirement: --drop-in-track takes the second the track gets loud. The end of the rise was printed, ~1.4 s later,
    # and the music burst in that much before the phrase
    ffmpeg("-f", "lavfi", "-i", "aevalsrc='sin(2*PI*440*t)*if(between(t,20,26)+gte(t,31),0.8,0.05)':s=44100:d=40",
           project / "track.wav")
    r = run_script("master_audio.py", "track.wav", "--find-drops", cwd=project)
    assert candidates(r) == pytest.approx([20.0, 31.0], abs=0.1), r.stdout


@pytest.mark.parametrize("bpm", [70, 104, 140])
def test_the_drop_of_a_track_with_a_beat_is_its_first_loud_beat(project, bpm):
    # Requirement: a real drop is a beat, loud and quiet in turn, after a quiet part that has its own beat: the first loud
    # beat is the answer, not the gap before it nor a beat of the quiet part
    beat = 60 / bpm
    drop = round(18 / beat) * beat
    ffmpeg("-f", "lavfi", "-i", f"aevalsrc='(0.03*sin(2*PI*220*t)+0.9*sin(2*PI*60*t)*exp(-9*mod(t+1e-6,{beat})))"
           f"*if(gte(t+1e-6,{drop}),0.9,0.12)':s=44100:d=32", project / "track.wav")
    r = run_script("master_audio.py", "track.wav", "--find-drops", cwd=project)
    assert candidates(r) == pytest.approx([drop], abs=0.1), (drop, r.stdout)


def test_a_build_up_before_the_drop_is_not_the_drop(project):
    # Requirement: noise swells for 3.7 s, a short gap, then the drop at 20 s. The loudness climbs fastest in the build-up,
    # the answer is still the second the track bursts in
    ffmpeg("-f", "lavfi", "-i", "aevalsrc='if(lt(t,16),0.05*sin(2*PI*330*t)+0.1*sin(2*PI*60*t)*exp(-9*mod(t,0.5)),"
           "if(lt(t,19.7),0.05*sin(2*PI*330*t)+(random(0)-0.5)*0.4*(t-16)/3.7,if(lt(t,20),0.001*sin(2*PI*330*t),"
           "0.2*sin(2*PI*330*t)+0.6*sin(2*PI*60*t)*exp(-9*mod(t,0.5)))))':s=44100:d=32", project / "track.wav")
    r = run_script("master_audio.py", "track.wav", "--find-drops", cwd=project)
    assert candidates(r) == pytest.approx([20.0], abs=0.1), r.stdout


def test_a_silent_break_does_not_shift_the_seconds_after_it(project):
    # Requirement: the music stops and comes back: its second is the file's. The loudness of digital silence is "nan",
    # those windows were skipped, and every second after the break was reported 5 s early
    run_script("music.py", "track.wav", "--dur", 32, "--bpm", 104, "--stop", 12, "--resume", 20, cwd=project)
    marks = json.loads((project / "track.beats.json").read_text(encoding="utf-8"))["markers"]
    back = next(m["at"] for m in marks if m["kind"] == "resume")
    r = run_script("master_audio.py", "track.wav", "--find-drops", cwd=project)
    assert candidates(r) == pytest.approx([back], abs=0.1), (back, r.stdout)


def test_the_drop_lands_on_the_phrase_it_was_meant_for(project):
    # Requirement, the whole way: --find-drops, then --drop-at 5 with its answer, and the music gets loud at 5 s
    ffmpeg("-f", "lavfi", "-i", "aevalsrc='sin(2*PI*3000*t)*if(gte(t,20),0.8,0.04)':s=48000:d=30", project / "track.wav")
    render(project / "render.mp4", 9)
    at = min(candidates(run_script("master_audio.py", "track.wav", "--find-drops", cwd=project)), key=lambda t: abs(t - 20))
    run_script("master_audio.py", "render.mp4", "-o", "m.mp4", "--no-denoise", "--music", "track.wav", "--drop-at", 5,
               "--drop-in-track", at, cwd=project)
    before, after = (band_db(project / "m.mp4", *w, HIGH) for w in ((4.3, 4.8), (5.2, 5.7)))
    assert after - before > 12, (at, before, after)


def test_a_steady_track_has_no_drop_and_says_so(project):
    # Requirement: "rise of 0.0 LU" is no drop: landing the phrase on it does nothing
    ffmpeg("-f", "lavfi", "-i", "sine=f=440:d=30", project / "track.wav")
    r = run_script("master_audio.py", "track.wav", "--find-drops", cwd=project)
    assert not candidates(r) and "no drop" in r.stdout, r.stdout


# --- a track in WebM or MKV ------------------------------------------------------------------------------------------

def render(path, d, sound="sine=f=300,volume=0.3"):
    ffmpeg("-f", "lavfi", "-i", f"color=c=gray:s=360x640:r=30:d={d}", "-f", "lavfi", "-i", sound, "-t", d,
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", path)


@pytest.mark.parametrize("ext,codec", [("webm", "libopus"), ("mkv", "aac")])
def test_a_webm_or_mkv_track_from_a_later_second_is_heard_to_the_end(project, ext, codec):
    # Requirement: a track plays from --music-start whatever its container. WebM and MKV give the sound no length of its
    # own: the video's length was taken for the track's, and "10 s in" was past the end of a 40 s track
    render(project / "render.mp4", 8)
    ffmpeg("-f", "lavfi", "-i", "sine=f=3000:d=40:sample_rate=48000,volume=0.5", "-c:a", codec, project / f"track.{ext}")
    r = run_script("master_audio.py", "render.mp4", "-o", "m.mp4", "--no-denoise", "--music", f"track.{ext}",
                   "--music-start", 10, cwd=project)
    assert "ends after" not in r.stdout, r.stdout
    assert band_db(project / "m.mp4", 5.5, 6.5, HIGH) > -40, r.stdout


def test_a_webm_track_is_long_enough_for_a_no_speech_reel_and_a_short_one_is_still_refused(project):
    write_json(project / "edit" / "s1" / "reel.json", {"voice": "none", "music": {"source": "own"}})
    render(project / "render.mp4", 8, "anullsrc=r=48000:cl=stereo")
    ffmpeg("-f", "lavfi", "-i", "sine=f=3000:d=40:sample_rate=48000,volume=0.5", "-c:a", "libopus", project / "track.webm")
    args = ["master_audio.py", "render.mp4", "--edit", "edit/s1", "--music", "track.webm"]
    r = run_script(*args, "-o", "m.mp4", "--music-start", 10, cwd=project, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    r = run_script(*args, "-o", "m2.mp4", "--music-start", 35, cwd=project, check=False)
    assert r.returncode == 1 and "ends at 5.0 s" in r.stdout, r.stdout


# --- the brief's music in a reel with speech -------------------------------------------------------------------------

def speech_reel(project, music=None, d=8):
    """A talking head after its cut and render; music: reel.json -> music, None: the brief says nothing about it."""
    e = project / "edit" / "4821"
    write_json(e / "reel.json", {"brand": "acme", **({"music": music} if music else {})})
    write_json(e / "captions.json", {"duration": d, "segments": [], "words": [{"word": "Hello", "start": 0.2, "end": 0.6}]})
    render(project / "render.mp4", d)
    return e


def master(project, *args):
    return run_script("master_audio.py", "render.mp4", "-o", "m.mp4", "--no-denoise", "--edit", "edit/4821", *args,
                      cwd=project, check=False)


@pytest.mark.parametrize("source,says", [("code", "--music edit/4821/music.wav"), ("own", "--music <the licensed track>")])
def test_music_the_brief_chose_and_the_command_forgot_stops_the_master(project, source, says):
    # Requirement: a reel with speech whose brief chose music does not go out without it and without a word
    speech_reel(project, {"source": source})
    r = master(project)
    assert r.returncode == 1 and says in r.stdout, r.stdout + r.stderr
    assert not (project / "m.mp4").exists()


@pytest.mark.parametrize("music", [None, {"source": "app"}, {"source": "none"}, {"style": "groove"}])
def test_a_reel_with_speech_without_burned_in_music_is_mastered_as_before(project, music):
    # Requirement: no answer about the music, the app or "none" never stops or nags a reel that has a voice
    speech_reel(project, music)
    r = master(project)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "music" not in r.stdout, r.stdout


def test_code_music_made_for_another_cut_does_not_reach_a_reel_with_speech(project):
    # Requirement: after a new cut the old music.wav is too short, and a beats.json of another WAV means the music was made
    # again without it: both are named and nothing is written. The brief may say nothing: the beats.json is enough
    e = speech_reel(project)
    run_script("music.py", e / "music.wav", "--dur", 6, cwd=project)
    beats = (e / "music.beats.json").rename(e / "beats.json")
    r = master(project, "--music", e / "music.wav")
    assert r.returncode == 1 and "6.000 s, the video 8.000 s" in r.stdout, r.stdout + r.stderr
    run_script("music.py", e / "music.wav", "--dur", 8, "--seed", 2, cwd=project)
    (e / "music.beats.json").unlink()
    r = master(project, "--music", e / "music.wav")
    assert r.returncode == 1 and f"{beats.name} belongs to another music.wav" in r.stdout, r.stdout + r.stderr
    assert not (project / "m.mp4").exists()


def test_code_music_under_speech_keeps_its_own_start_and_end(project):
    # Requirement (references/music.md): the master adds no fades of its own to music made in code. A WAV that plays at
    # one level to its last sample shows them: the master's fade in took the first half second, its fade out the last 1.2 s
    import hashlib
    e = speech_reel(project, {"source": "code"})
    wav = e / "music.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=f=3000:d=8:sample_rate=48000,volume=0.5", "-ac", "2", wav)
    write_json(e / "beats.json", {"wav": wav.name, "wav_sha256": hashlib.sha256(wav.read_bytes()).hexdigest(),
                                  "rate": 48000, "samples": 8 * 48000, "silence": []})
    r = master(project, "--music", wav)
    assert r.returncode == 0, r.stdout + r.stderr
    start, middle, end = (band_db(project / "m.mp4", *w, HIGH) for w in ((0.05, 0.2), (4.0, 4.5), (7.6, 7.9)))
    assert start > middle - 2 and end > middle - 2, (start, middle, end)


def test_a_licensed_track_shorter_than_a_reel_with_speech_is_a_warning(project):
    # The documents refuse it only for a no-speech reel: under a voice the music may end first, and it is named
    speech_reel(project, {"source": "own"})
    ffmpeg("-f", "lavfi", "-i", "sine=f=3000:d=5:sample_rate=48000,volume=0.5", project / "track.wav")
    r = master(project, "--music", "track.wav")
    assert r.returncode == 0 and "ends after 5.0 s" in r.stdout, r.stdout + r.stderr
