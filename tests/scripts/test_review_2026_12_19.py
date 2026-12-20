"""The 2026-12-19 review (Codex, Gemini): each test is the case that went wrong for a person, run on the fixed code."""
import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import pytest

from conftest import CORE, ffmpeg, make_speech, make_video, needs_ffmpeg, probe_streams, run_script, write_json
from test_callouts import needs_node
from test_longform import cards, check, series  # noqa: F401 (series is a fixture)
from test_plan import captions, load_plan, plan_project

KIT = CORE.parent / "assets" / "remotion-kit"


def words(*items):
    return {"language_code": "en", "words": [{"text": t, "start": a, "end": b, "type": "word"} for t, a, b in items]}


def read(f):
    return json.loads(Path(f).read_text(encoding="utf-8"))


def seconds(f):
    with wave.open(str(f), "rb") as w:
        return w.getnframes() / w.getframerate()


def first_sound(f, floor=0.02):
    """The second the sound starts at, in a mono WAV made from any file (timestamps kept)."""
    out = Path(f).with_suffix(".probe.wav")
    ffmpeg("-i", f, "-vn", "-ac", "1", "-ar", "16000", "-af", "aresample=16000:async=1:first_pts=0", out)
    from array import array
    with wave.open(str(out), "rb") as w:
        a = array("h", w.readframes(w.getnframes()))
    return next(i for i, v in enumerate(a) if abs(v) > floor * 32768) / 16000


def node(code, *args):
    r = subprocess.run(["node", "--input-type=module", "-e", code, *map(str, args)], capture_output=True, text=True,
                       encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


# --- the color -------------------------------------------------------------------------------------------------------

@needs_ffmpeg
@pytest.mark.parametrize("chain", ["cut", "footage"])
def test_a_luts_strength_is_the_share_of_the_lut(tmp_path, chain):
    # "lut_mix": 0.3 is a light touch: 30 % of the graded picture. The LUT here turns black into white, so the share is
    # read off the brightness. It was the other way round: 0.3 gave 70 %, 0.99 almost nothing
    import cut
    import footage
    ffmpeg("-f", "lavfi", "-i", "haldclutsrc=level=6", "-frames:v", "1", "-vf", "negate", tmp_path / "neg.png")
    ffmpeg("-f", "lavfi", "-i", "color=black:s=64x64", "-frames:v", "1", tmp_path / "black.png")
    got = []
    for mix in (0.3, 0.7, 0.99):
        if chain == "cut":
            graph = cut.look_chain({"lut": "x", "lut_mix": mix}, "[0:v]format=gbrp") + ";[v]format=gray[o]"
        else:
            graph = "[0:v]format=gbrp[v0];" + footage.lut_chain("x", mix).replace("split[a][b]", "[v0]split[a][b]") + ",format=gray[o]"
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "black.png"), "-i", str(tmp_path / "neg.png"),
                            "-filter_complex", graph, "-map", "[o]", "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True)
        assert r.returncode == 0, r.stderr
        got.append(r.stdout[0] / 255)
    assert got == pytest.approx([0.3, 0.7, 0.99], abs=0.06), got


# --- the person's originals ------------------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_recording_named_like_the_result_is_not_written_over(project):
    e = project / "edit" / "ad"
    make_speech_dir = e / "transcripts"
    make_speech_dir.mkdir(parents=True)
    make_speech(e / "voice.wav", [(0.5, 1.5), (6.0, 7.0)], 10)
    write_json(e / "transcripts" / "voice.json", words(("One", 0.5, 1.5), ("two", 6.0, 7.0)))
    write_json(e / "cut.json", {"sources": {"v": {"file": "edit/ad/voice.wav"}},
                                "ranges": [{"source": "v", "start": 0.4, "end": 1.6}, {"source": "v", "start": 5.9, "end": 7.1}]})
    before = (e / "voice.wav").read_bytes()
    r = run_script("cut.py", "edit/ad", cwd=project, check=False)
    assert r.returncode != 0 and "original would be lost" in r.stdout + r.stderr
    assert (e / "voice.wav").read_bytes() == before


@needs_ffmpeg
@pytest.mark.parametrize("name", ["final", "pool"])
def test_an_extract_never_replaces_the_cut_or_a_source(project, name):
    e = project / "edit" / "b"
    e.mkdir(parents=True)
    make_video(project / "talk.mp4", 360, 640, 4.0)
    make_video(e / "pool.mp4", 360, 640, 4.0, color="blue")
    write_json(e / "transcripts" / "talk.json", words(("One", 0.5, 1.0)))
    write_json(e / "cut.json", {"sources": {"t": {"file": "talk.mp4"}, "p": {"file": "edit/b/pool.mp4"}},
                                "ranges": [{"source": "t", "start": 0.0, "end": 2.0}],
                                "extract": {name: {"source": "t", "start": 1.0, "end": 2.0}}})
    before = (e / "pool.mp4").read_bytes()
    r = run_script("cut.py", "edit/b", "--no-balance", cwd=project, check=False)
    assert r.returncode != 0 and "another name" in r.stdout + r.stderr or "original would be lost" in r.stdout + r.stderr
    assert (e / "pool.mp4").read_bytes() == before and not (e / "final.mp4").exists()


@needs_ffmpeg
def test_two_cameras_with_one_file_name_keep_their_own_words(project):
    # front/IMG_0001 and side/IMG_0001 share transcripts/IMG_0001.json: the cut showed one camera's words over the other
    e = project / "edit" / "two"
    for d, c in (("front", "red"), ("side", "blue")):
        make_video(project / d / "IMG_0001.mp4", 360, 640, 3.0 if d == "front" else 4.0, color=c)
    st = (project / "front" / "IMG_0001.mp4").stat()
    write_json(e / "transcripts" / "IMG_0001.json", {**words(("Front", 0.5, 1.0)), "source_identity": {
        "path": str((project / "front" / "IMG_0001.mp4").resolve()), "size": st.st_size, "mtime_ns": st.st_mtime_ns}})
    before = (e / "transcripts" / "IMG_0001.json").read_bytes()
    r = run_script("transcribe.py", "audio", "edit/two", "side/IMG_0001.mp4", cwd=project, check=False)
    assert r.returncode != 0 and "another recording with the same file name" in r.stdout + r.stderr
    assert (e / "transcripts" / "IMG_0001.json").read_bytes() == before
    write_json(e / "cut.json", {"sources": {"f": {"file": "front/IMG_0001.mp4"}, "s": {"file": "side/IMG_0001.mp4"}},
                                "ranges": [{"source": "f", "start": 0, "end": 1.5}, {"source": "s", "start": 0, "end": 1.5}]})
    r = run_script("cut.py", "edit/two", "--dry-run", cwd=project, check=False)
    assert r.returncode != 0 and "words of another recording" in r.stdout + r.stderr
    # one camera alone, and a re-recorded take at the same path, work as before
    write_json(e / "cut.json", {"sources": {"f": {"file": "front/IMG_0001.mp4"}}, "ranges": [{"source": "f", "start": 0, "end": 1.5}]})
    assert "words 1 of 1" in run_script("cut.py", "edit/two", "--dry-run", cwd=project).stdout


# --- the sound -------------------------------------------------------------------------------------------------------

def late_sound(path, delay, dur=4.0):
    ffmpeg("-f", "lavfi", "-i", f"color=c=gray:s=360x640:r=30:d={dur}", "-itsoffset", delay, "-f", "lavfi", "-i",
           f"sine=f=440:d={dur - delay - 0.2}", "-map", "0", "-map", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", path)


@needs_ffmpeg
def test_a_sound_that_starts_after_the_picture_stays_where_it_is(project):
    # a phone's sound track can start later than its picture; a piece from second 0 began with the first sound there is
    import cut_voice
    import transcribe
    src = project / "IMG_1.mov"
    late_sound(src, 0.4)
    c = {"fps": 30, "sources": {"s": {"path": src, "speed": 1.0}}}
    cut_voice.encode_piece(c, {"source": "s", "_s": 0.0, "_e": 2.0, "_n": 60}, project / "piece.wav")
    assert seconds(project / "piece.wav") == pytest.approx(2.0, abs=0.01)
    assert first_sound(project / "piece.wav") == pytest.approx(0.4, abs=0.04)
    transcribe.extract_audio(src, project / "snip.wav", 0.0, 2.0)
    assert first_sound(project / "snip.wav") == pytest.approx(0.4, abs=0.04)
    e = project / "edit" / "l"
    write_json(e / "transcripts" / "IMG_1.json", words(("Hi", 0.5, 1.0)))
    write_json(e / "cut.json", {"sources": {"s": {"file": "IMG_1.mov"}}, "ranges": [{"source": "s", "start": 0, "end": 2}]})
    run_script("cut.py", "edit/l", "--no-balance", "--no-level", cwd=project)  # it stopped: "audio duration differs from plan"
    assert first_sound(e / "final.mp4") == pytest.approx(0.4, abs=0.04)


@needs_ffmpeg
def test_the_speech_mask_keeps_time_on_a_22_khz_recording(tmp_path):
    import speech_mask as sm
    make_speech(tmp_path / "v.wav", [(29.0, 30.0)], 30, rate=22050)
    env, _, _ = sm.load_span(str(tmp_path / "v.wav"))
    onset = next(i for i, v in enumerate(env) if v > -40) * sm.HOP
    assert onset == pytest.approx(29.0, abs=0.03)  # 29.07 before: 0.13 s of drift a minute


@needs_ffmpeg
def test_ranges_of_a_recording_that_ends_on_speech_are_accepted_by_the_cut(project):
    make_speech(project / "v.wav", [(0.2, 1.0)], 1.0)
    r = run_script("speech_mask.py", "v.wav", "--spans", "0-1", "--fps", "60", "--json", cwd=project)
    ranges = json.loads(r.stdout.strip().splitlines()[-1])["ranges"]
    assert ranges and ranges[-1][1] <= 1.0 + 1e-6, ranges


def test_words_stay_inside_their_piece_with_a_speed_up():
    import cut
    c = {"fps": 30, "fix": {}, "fix_at": [], "retime": [], "clock": None, "sources": {"m": {"speed": 1.1}},
         "ranges": [{"source": "m", "start": 0.0, "end": 1.0, "beat": ""}, {"source": "m", "start": 2.0, "end": 3.0, "beat": ""}]}
    segs, caps, total = cut.timeline(c, {"m": words(("a", 0.5, 1.0), ("b", 2.0, 3.0))["words"]})
    assert caps[0]["end"] <= caps[1]["start"] and caps[-1]["end"] <= total + 1e-6, (caps, total)


def test_the_transcript_check_refuses_what_the_cut_cannot_read():
    import transcribe
    good = words(("Hi", 0, 0.5))
    assert not transcribe.check_doc(good)
    assert transcribe.check_doc({"words": good["words"] + [None]})
    assert transcribe.check_doc({"words": [{"text": "Hi", "start": 0, "end": float("nan")}]})


@needs_ffmpeg
def test_a_spliced_transcript_is_still_the_only_one(project):
    e = project / "edit" / "s"
    write_json(e / "transcripts" / "IMG.json", words(("One", 0.5, 1.0), ("too", 2.0, 2.5), ("three", 3.0, 3.5)))
    write_json(e / "snip" / "IMG_1.80-2.80.json", {**words(("two", 2.0, 2.5)), "source": "IMG.MOV", "from": 1.8, "to": 2.8})
    run_script("transcribe.py", "splice", "edit/s", "IMG_1.80-2.80.json", cwd=project)
    once = (e / "transcripts" / "IMG.json").read_bytes()
    run_script("transcribe.py", "splice", "edit/s", "IMG_1.80-2.80.json", cwd=project)
    assert (e / "transcripts" / "IMG.json").read_bytes() == once  # the same splice again changes nothing
    assert [f.name for f in (e / "transcripts").glob("*presplice*")] == ["IMG.presplice.json"]
    r = run_script("structure.py", "suggest", "edit/s", cwd=project, check=False)
    assert "transcripts in" not in r.stdout + r.stderr and r.returncode == 0, r.stdout + r.stderr


@needs_ffmpeg
def test_a_fragment_read_to_its_middle_is_no_clean_end(tmp_path):
    # speech 2.0-8.0 s without a pause; only the first 5 s are read: the end of the read is not the end of the file
    import structure
    make_speech(tmp_path / "v.wav", [(2.0, 8.0)], 10)
    m = structure.load_mask(tmp_path / "v.wav", None, 5.0)
    assert structure.edge_out(m, 4.9, 2.5) is None
    whole = structure.load_mask(tmp_path / "v.wav")
    assert structure.edge_out(whole, 7.9, 2.5) == pytest.approx(8.0, abs=0.06)


@pytest.mark.parametrize("music,ok", [(None, False), ("code", False)])
@needs_ffmpeg
def test_a_master_reads_settings_saved_with_a_bom(project, music, ok):
    # Notepad and PowerShell write a BOM: the settings read as "none", and a silent master of a reel with music went out
    import master_audio as ma
    from types import SimpleNamespace
    e = project / "edit" / "n"
    e.mkdir(parents=True)
    (e / "reel.json").write_text(json.dumps({"voice": "none", "music": {"source": "code"}}), encoding="utf-8-sig")
    if music:  # the WAV without its beats.json was mastered as a licensed track
        make_speech(project / "m.wav", [(0, 5)], 5)
    a = SimpleNamespace(edit=str(e), cover=None, music=str(project / "m.wav") if music else None, music_start=None, drop_at=None,
                        drop_in_track=None)
    assert ma.no_speech_music(a, 5.0) is ok


@needs_ffmpeg
def test_a_talking_head_that_lost_its_sound_is_not_mastered(project):
    e = plan_project(project)
    write_json(e / "visual_plan.json", {"id": "4821", "duration": 30.0, "inserts": []})
    make_video(project / "render.mp4", 360, 640, 3.0, audio=False)
    r = run_script("master_audio.py", "render.mp4", "-o", "m.mp4", "--edit", "edit/4821", cwd=project, check=False)
    assert r.returncode != 0 and "the voice did not reach the render" in r.stdout and not (project / "m.mp4").exists()
    r = run_script("master_audio.py", "render.mp4", "-o", "m.mp4", "--edit", "edit/4821", "--voice-removed", cwd=project)
    assert (project / "m.mp4").is_file()


def test_music_markers_do_not_overlap_and_a_text_block_is_a_pause():
    import music
    with pytest.raises(music.MusicError):
        music.resolve(8.0, 120, btn=4.0, pauses=["3-5"])
    with pytest.raises(music.MusicError):
        music.resolve(8.0, 120, pauses=["1-3", "2-4"])
    with pytest.raises(music.MusicError):
        music.resolve(8.0, 120, stop=2.0, resume=5.0, pauses=["3-4"])
    assert len(music.resolve(8.0, 120, btn=6.0, pauses=["1-2", "3-4"])) == 3


def test_a_button_after_a_stop_is_not_inside_declared_silence():
    pytest.importorskip("numpy")
    import music
    marks = music.resolve(8.0, 120, stop=3.0, btn=6.0)
    _, _, _, silence = music.compose(8.0, 120, "groove", 1, marks)
    at = next(m["at"] for m in marks if m["kind"] == "button")
    assert not any(s["from"] < at + 0.05 < s["to"] for s in silence), silence


# --- subtitles -------------------------------------------------------------------------------------------------------

def test_a_translation_stays_with_its_speaker_after_a_recut():
    import subs
    old = [{"src": "I was ready.", "text": "Я был готов.", "speaker": "A"}, {"src": "I was ready.", "text": "Я была готова.", "speaker": "B"}]
    now = lambda *who: [{"src": "I was ready.", "speaker": s} for s in who]  # noqa: E731
    assert [p["text"] for p in subs.take_translations(now("B"), old)] == ["Я была готова."]
    assert [p["text"] for p in subs.take_translations(now("A", "B"), old)] == ["Я был готов.", "Я была готова."]
    # nobody can tell which of the two is left without speakers: it is translated again, not guessed
    plain = [{k: v for k, v in o.items() if k != "speaker"} for o in old]
    assert [p["text"] for p in subs.take_translations([{"src": "I was ready."}], plain)] == [""]


def test_srt_lines_of_a_script_without_spaces_fit(project):
    import subs
    unit = [{"text": "今天", "start": k * 0.2, "end": k * 0.2 + 0.2, "glue": k > 0} for k in range(60)]
    parts = subs.pieces(unit)
    lines = [x for p in parts for x in subs.two_lines(subs.joined(p), units_=p)]
    assert max(map(len, lines)) <= subs.WIDTH and "".join(lines) == "今天" * 60


def test_a_quote_in_a_script_without_spaces_is_found():
    from vp_core import find_spoken
    cap = {"words": [{"text": t, "start": k, "end": k + 1, "glue": k > 0} for k, t in enumerate(["我们", "今天", "聊聊"])]}
    assert find_spoken("我们今天聊聊", cap)[0] == [(0, 3)]
    assert find_spoken("今天聊聊", cap)[0] == [(1, 3)] and not find_spoken("天聊聊", cap)[0]


# --- the plan and the stage ------------------------------------------------------------------------------------------

def remotion(project):
    rem = project / "rem"
    (rem / "src" / "brands").mkdir(parents=True)
    write_json(rem / "package.json", {"name": "rem"})
    write_json(rem / "src" / "brands" / "acme.json", {"slug": "acme", "name": "Acme", "colors": {"primary": "#0B3D2E"}, "fonts": {},
                                                     "logos": {}, "motion": "calm",
                                                     "tone": {"preset": "expert", "loudness": "calm", "overshoot": False, "shake": False}})
    return rem


def test_an_old_cuts_picture_is_not_planned_over_a_narration(project):
    e = plan_project(project)
    write_json(e / "captions.json", {**captions(), "voice": {"file": "voice.wav"}})
    (e / "final.mp4").write_bytes(b"an earlier cut")
    r = run_script("visual_plan.py", "init", "edit/4821", cwd=project, check=False)
    assert r.returncode != 0 and "--scenes-voice" in r.stdout + r.stderr


def test_scenes_turned_off_do_not_stay_in_the_video(project):
    e = plan_project(project, {"use_scenes": True})
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    run_script("visual_plan.py", "add", "edit/4821", "--kind", "scene", "--type", "hook", "--variant", "slam", "--mode", "overlay",
               "--at", "0.2", "--dur", "3.4", "--lines", "Hiring", "--what", "the hook", "--why", "a weak first phrase", cwd=project)
    run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    assert load_plan(e)["inserts"][0]["status"] == "ready"
    run_script("reelcfg.py", "save", "edit/4821", "--set", "use_scenes=false", cwd=project)
    r = run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    assert r.returncode != 0 and "use_scenes=false" in r.stdout + r.stderr


def test_the_plan_shows_every_number_and_word_of_a_scene():
    from vp_scenes import scene_text
    assert "50%" in scene_text({"type": "hook", "variant": "counter", "value": {"to": 50, "suffix": "%"}, "text": {"lines": ["Off today"]}})
    assert "JOIN" in scene_text({"type": "cta", "text": {"lines": ["Reply"]}, "interaction": {"text": "JOIN"}})
    assert scene_text({"type": "cta", "text": {"lines": ["Reply “JOIN”"]}, "interaction": {"text": "JOIN"}}).count("JOIN") == 1


def test_files_with_one_name_stay_two_files(tmp_path):
    from vp_scenes import public_copy
    taken, pub = {}, tmp_path / "pub"
    for k in "01":
        (tmp_path / k).mkdir()
        (tmp_path / k / "screen.png").write_text(k)
    a, b = (public_copy(tmp_path, tmp_path / k / "screen.png", pub, taken, f"s{k}") for k in "01")
    assert (a, b) == ("screen.png", "s1-screen.png")
    assert (pub / a).read_text() == "0" and (pub / b).read_text() == "1"
    assert public_copy(tmp_path, tmp_path / "0" / "screen.png", pub, taken, "s2") == "screen.png"  # the same file again


def test_a_framed_layout_set_for_the_project_reaches_the_video(project):
    from reels_common import framed_at
    e = plan_project(project)
    assert framed_at(e) is None
    write_json(project / "reel-defaults.json", {"settings": {"format": "framed", "window": [25, 641, 1030, 579], "subtitles_at": "below"}})
    got = framed_at(e)
    assert got and got["window"] == [25, 641, 1030, 579] and got["subtitles_at"] == "below"


def test_the_render_moves_by_the_tone_the_plan_was_checked_by():
    from vp_stage import with_tone
    brand = {"motion": "calm", "tone": {"preset": "expert", "loudness": "calm", "overshoot": False, "shake": False}}
    got = with_tone(brand, {"brand_tone": {"preset": "bold", "loudness": "loud", "overshoot": True, "shake": True, "x": 1}})
    assert got["tone"] == {"preset": "bold", "loudness": "loud", "overshoot": True, "shake": True}
    assert brand["tone"]["preset"] == "expert"


def test_preflight_stops_on_props_staged_before_a_correction(project):
    e = plan_project(project)
    run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    from passport import staged_parts
    write_json(e / "reelkit-props.json", {"staged": staged_parts(e, None), "captions": captions()})
    import check as preflight
    assert preflight.staged(e, None)[1] == "ok"
    cap = captions()
    cap["words"][0]["text"] = "Updated"
    write_json(e / "captions.json", cap)
    assert preflight.staged(e, None)[1] == "FAIL"


def test_a_patched_render_is_the_one_the_cover_is_taken_from(project):
    import patch_render as pr
    import poster
    e = plan_project(project)
    old, new = project / "x.mp4", project / "x-patched.mp4"
    write_json(e / "reelkit-props.json", {})
    write_json(e / "render.json", {"out": str(old), "ok": True})
    pr.recorded(str(e / "reelkit-props.json"), project / "other.mp4", new)
    assert poster.last_render(e) == old  # a patch of another file changes nothing
    pr.recorded(str(e / "reelkit-props.json"), old, new)
    assert poster.last_render(e) == new


def test_a_piece_of_the_render_does_not_become_the_video(project, monkeypatch):
    import kit
    e = plan_project(project)
    rem = remotion(project)
    write_json(e / "reelkit-props.json", {"captions": {"duration": 30}})
    full = rem / "out" / "4821.mp4"
    full.parent.mkdir()
    full.write_bytes(b"the full render")
    write_json(e / "render.json", {"out": str(full), "ok": True, "duration": 30})
    made = []

    def fake(cmd, *a, **k):
        made.append(Path(cmd[5]))
        made[-1].write_bytes(b"one second")
        return 0
    monkeypatch.setattr(kit, "run_logged", fake)
    monkeypatch.setattr(kit, "npx", lambda: "npx")
    monkeypatch.setattr(kit, "probe", lambda p: {"dur": 1.0})
    for argv in (["--frames", "0-29"], ["--extra=--frames=0-29"]):
        monkeypatch.setattr(sys, "argv", ["kit.py", "render", "edit/4821", "--remotion", str(rem), *argv])
        try:
            kit.main()
        except SystemExit as x:
            assert not x.code
        assert made[-1] != full and full.read_bytes() == b"the full render"
        assert read(e / "render.json")["duration"] == 30


# --- the kit ---------------------------------------------------------------------------------------------------------

@needs_node
def test_scenes_end_to_end_have_no_frame_between_them():
    code = ("const m = await import(process.argv[1]); const a = m.sceneFrames({start: 2.01, dur: 2.01}, 30);"
            "const b = m.sceneFrames({start: 4.02, dur: 1}, 30); console.log(JSON.stringify([a.from + a.frames, b.from]));")
    end, nxt = node(code, (KIT / "kit" / "series.ts").as_uri())
    assert end == nxt
    from vp_scenes import span_frames
    assert span_frames(2.01, 2.01, 30) == 61 and span_frames(0, 2, 30) == 60


@needs_node
def test_the_camera_changes_on_the_frame_the_picture_changes():
    code = ("const m = await import(process.argv[1]); const s = [{t: 0, z: 1, cx: 540, cy: 960}, {t: 1.067, z: 2, cx: 540, cy: 960}];"
            "console.log(JSON.stringify([31, 32].map((f) => m.cameraAt(s, f / 30, 5, 30).z)));")
    assert node(code, (KIT / "kit" / "anchor.ts").as_uri()) == [1, 2]


# --- a long recording ------------------------------------------------------------------------------------------------

def approved(project):
    cards(project, [{"id": "01", "title": "method", "status": "approved",
                     "parts": [{"from_words": "That is the whole method", "to_words": "works every time.", "near": 47}]}])
    check(project)
    run_script("longform.py", "mark", "edit/talk", "01", "--as", "approved", cwd=project)
    run_script("longform.py", "extract", "edit/talk", "01", cwd=project)
    return project / "edit" / "talk-01"


def test_extracting_a_clip_again_keeps_its_corrected_words(series):  # noqa: F811
    project, _, _ = series
    ce = approved(project)
    f = ce / "transcripts" / "talk-01a.json"
    doc = read(f)
    doc["words"][0]["text"] = "Corrected"
    write_json(f, doc)
    run_script("longform.py", "extract", "edit/talk", "01", cwd=project)
    assert read(f)["words"][0]["text"] == "Corrected"
    run_script("longform.py", "extract", "edit/talk", "01", "--pad", "0.9", cwd=project)  # cut anew: kept aside
    assert any(read(b)["words"][0]["text"] == "Corrected" for b in (ce / "transcripts").glob("*.prev*.json"))


def test_another_recording_under_the_same_name_stops_the_series(series):  # noqa: F811
    project, src, _ = series
    ce = approved(project)
    piece = (ce / "src" / "talk-01a.mp4").read_bytes()
    make_video(project / "talk.mp4", w=320, h=180, dur=50, color="white")
    r = run_script("longform.py", "extract", "edit/talk", "01", cwd=project, check=False)
    assert r.returncode != 0 and "another file" in r.stdout + r.stderr
    assert (ce / "src" / "talk-01a.mp4").read_bytes() == piece


# --- white balance, defects, picture fingerprint ----------------------------------------------------------------------

@needs_ffmpeg
def test_the_balance_is_measured_again_for_another_take_or_lut(project):
    from balance import inputs_key, inputs_same
    e = project / "edit" / "w"
    make_video(project / "a.mp4", 360, 640, 1.0)
    ffmpeg("-f", "lavfi", "-i", "haldclutsrc=level=4", "-frames:v", "1", project / "l.png")
    cut = {"sources": {"m": {"file": "a.mp4"}}, "ranges": [], "look": {"lut": "l.png", "lut_mix": 0.6}}
    write_json(e / "cut.json", cut)
    k = inputs_key(cut, e, project)
    assert inputs_same({"inputs": k}, cut["look"], inputs_key(cut, e, project))
    assert not inputs_same({}, cut["look"], k) and inputs_same({}, {}, k)  # measured under the LUT at the wrong strength
    ffmpeg("-f", "lavfi", "-i", "haldclutsrc=level=4", "-vf", "negate", "-frames:v", "1", project / "l.png")
    assert inputs_key(cut, e, project) != k
    k = inputs_key(cut, e, project)
    make_video(project / "a.mp4", 360, 640, 2.0, color="red")
    assert inputs_key(cut, e, project) != k


def test_a_shot_over_the_voice_is_no_lost_speaker():
    import defects
    face = [400, 300, 200, 250, 0.95, 450, 400, 550, 400, 500, 450, 460, 500, 540, 500, 50.0]
    data = {"step": 0.25, "samples": [{"t": i / 4, "faces": [] if 4 <= i / 4 < 9 else [list(face)]} for i in range(60)]}
    segs = [{"source": "m", "out_start": 0, "out_dur": 4}, {"source": "pool", "out_start": 4, "out_dur": 5}, {"source": "m", "out_start": 9, "out_dur": 6}]
    assert [d["kind"] for d in defects.find(data, segs)[0]] == ["lost"]
    out, info = defects.find(data, segs, off=[(4, 9)])
    assert out == [] and info["on_camera"]
    assert defects.source_at(segs, 4.0) == "pool"


def test_another_framing_is_another_picture():
    import cut_picture
    from pic_track import picture_id
    from test_voice_over import WORDS, picture_c
    seg = [{"i": 0, "source": "main", "src_start": 0.0, "src_end": 6.0, "out_start": 0.0, "out_dur": 6.0, "speed": 1.0, "_s": 0.0, "_e": 6.0, "_n": 180, "_fps": 30}]

    def pid(**kw):
        shots, total = cut_picture.resolve(picture_c([{"from": 2, "to": 4, "shots": [{"source": "pic", **kw}]}]), seg, WORDS, 6.0)
        return picture_id({"duration": total, "segments": seg, "shots": cut_picture.public(shots)})
    assert pid(focus=[0, 0.5]) != pid(focus=[1, 0.5]) and pid() == pid(focus=[0.5, 0.5], fit="cover")
    with pytest.raises(cut_picture.PictureError):
        cut_picture.blocks_of([{"from": 0, "to": 1, "shots": [{"fill": True, "dur": None}]}], {})


# --- the second half of the review (Fable): the plan's life after a stage ---------------------------------------------

def contrast(project, at, *more, check=True):  # noqa: A002
    return run_script("visual_plan.py", "add", "edit/4821", "--kind", "scene", "--type", "contrast", "--mode", "overlay", "--at", at,
                      "--dur", "3.0", "--lines", "Before", "After", "--what", "w", "--why", "y", "--source", "client", *more,
                      cwd=project, check=check)


def recut(e, seconds_=4.0):
    """The first phrase cut out: everything after it comes earlier."""
    cap = captions()
    cap["words"] = [{**w, "start": round(w["start"] - seconds_, 3), "end": round(w["end"] - seconds_, 3)} for w in cap["words"] if w["seg"] > 0]
    cap["segments"] = [{**g, "out_start": g["out_start"] - seconds_} for g in cap["segments"] if g["i"] > 0]
    cap["duration"] -= seconds_
    write_json(e / "captions.json", cap)
    return cap


def test_zones_of_moved_or_dropped_scenes_do_not_block_the_plan(project):
    # stage wrote each scene's zone with its seconds; after a re-cut or init --force the checks read the old ones
    from vp_scenes import with_zones
    e = plan_project(project, {"use_scenes": True})
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    plan = load_plan(e)
    plan["keep_clear"] = [{"start": 9, "end": 12, "box": [60, 250, 900, 200], "what": "scene c01 contrast (overlay)", "scene": "c01"},
                          {"start": 1, "end": 2, "box": [60, 900, 300, 200], "what": "price card"}]
    plan["inserts"] = [{"id": "c01", "kind": "scene", "type": "contrast", "mode": "overlay", "status": "ready", "start": 5.0, "dur": 3.0, "box": [60, 250, 900, 200]}]
    write_json(e / "visual_plan.json", plan)
    got = [(k["what"], k["start"]) for k in with_zones(e, plan)["keep_clear"]]
    assert got == [("price card", 1), ("scene c01 contrast (overlay)", 5.0)]
    run_script("visual_plan.py", "init", "edit/4821", "--force", cwd=project)
    assert [k["what"] for k in load_plan(e)["keep_clear"]] == ["price card"]


def test_an_insert_on_a_span_goes_with_its_phrase(project):
    e = plan_project(project, {"use_scenes": True, "use_broll": True})
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    spans = {g["id"]: g for g in load_plan(e)["segments"]}
    run_script("visual_plan.py", "add", "edit/4821", "--kind", "broll", "--at", "s04", "--dur", "2.0", "--what", "w", "--why", "y", cwd=project)
    run_script("visual_plan.py", "hide-subs", "edit/4821", "--from", "9", "--to", "12", "--why", "accent title", cwd=project)
    recut(e)
    r = run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    b = load_plan(e)["inserts"][0]
    assert b["start"] == pytest.approx(spans["s04"]["start"] - 4.0, abs=0.02) and b["at"] == "s03", (b, r.stdout)
    assert "hide-subs 9.00-12.00 s" in r.stdout  # what stays at its seconds is named


def test_an_overlay_scene_is_not_put_on_the_subtitles(project):
    e = plan_project(project, {"use_scenes": True})
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    from test_plan import faces_json
    faces_json(e, [380, 560, 320, 190])
    contrast(project, "9.0")
    y, h = load_plan(e)["inserts"][0]["box"][1::2]
    assert y + h <= 1250 or y >= 1430, (y, h)


def test_a_stage_that_stopped_half_way_is_not_an_older_version(project):
    e = plan_project(project, {"finish": {"corner": True, "end": {"kind": "sting"}}})
    (e / "final.mp4").write_bytes(b"x")
    rem = remotion(project)
    staged = rem / "src" / "brands" / "acme.json"
    brand = staged.read_bytes()
    staged.unlink()
    args = ["visual_plan.py", "stage", "edit/4821", "--remotion", rem, "--props", e / "reelkit-props.json"]
    r = run_script(*args, cwd=project, check=False)
    assert r.returncode != 0 and "brand.py stage" in r.stdout + r.stderr
    staged.write_bytes(brand)
    r = run_script(*args, cwd=project, check=False)
    assert "older version" not in r.stdout + r.stderr and r.returncode == 0, r.stdout + r.stderr
    assert (rem / "src" / "plans" / "4821.json").is_file()


def test_scenes_on_a_beat_follow_new_music():
    from vp_validate import follow_clock
    plan = {"music": {"beats": [0.5, 1.0, 1.5], "markers": {"stop": 4.0}}, "segments": [],
            "inserts": [{"id": "c01", "at": "beat:3", "start": 1.2}, {"id": "c02", "at": "marker:stop", "start": 4.0}, {"id": "c03", "at": "2.0", "start": 2.0}]}
    assert follow_clock(plan) == ["c01"] and [i["start"] for i in plan["inserts"]] == [1.5, 4.0, 2.0]
    plan["inserts"][0]["at"] = "beat:9"
    with pytest.raises(SystemExit, match="c01"):
        follow_clock(plan)


# --- settings, brand, series, mascot ---------------------------------------------------------------------------------

def test_null_clears_a_videos_setting(project):
    e = plan_project(project, {"use_broll": False})
    write_json(project / "reel-defaults.json", {"settings": {"use_broll": True}})
    run_script("reelcfg.py", "save", "edit/4821", "--set", "use_broll=null", cwd=project)
    from reels_common import load_config
    assert "use_broll" not in read(e / "reel.json") and load_config(e)[0]["use_broll"] is True


def test_a_brands_own_meme_size_counts_up_to_its_tones(project):
    from reels_common import load_config
    e = plan_project(project)
    f = project / "brands" / "acme" / "brand.json"
    sizes = {}
    for tone in ("expert", "bold"):  # a loud tone allows large memes, the calm one does not
        for size in (None, "s", "l"):
            write_json(f, {**read(f), "tone": {"preset": tone, "overrides": {}}, "meme_size": size})
            sizes[tone, size] = load_config(e)[0]["meme_size"]
    assert sizes["bold", None] != "s" and sizes["bold", "s"] == "s"
    assert sizes["expert", "l"] == sizes["expert", None] != "l"


def test_a_brand_from_the_template_can_be_shown_and_staged(project):
    plan_project(project)
    f = project / "brands" / "acme" / "brand.json"
    write_json(f, {**read(f), "fonts": {"heading": {"family": "Inter", "source": "google"}, "serif": None}})
    rem = remotion(project)
    run_script("brand.py", "show", "acme", cwd=project)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    assert list(read(rem / "src" / "brands" / "acme.json")["fonts"]) == ["heading"]


def test_logos_are_filed_where_the_kit_looks(tmp_path, capsys):
    import brand
    (tmp_path / "logo.svg").write_text("<svg/>")
    assert brand.logo_role(tmp_path / "logo.svg") == "on_dark"
    assert "--role on_light" in "".join(capsys.readouterr())
    d = tmp_path / "acme-brand"
    d.mkdir()
    for n in ("acme-solutions-logo.png", "acme-lut.png"):
        (d / n).write_bytes(b"x")
    found = brand.scan([d])
    assert [p.name for p in found["logos"]] == ["acme-solutions-logo.png"] and [p.name for p in found["lut"]] == ["acme-lut.png"]


def test_a_card_changed_after_its_check_is_not_cut_by_its_old_seconds(series):  # noqa: F811
    project, _, _ = series
    approved(project)
    f = project / "edit" / "talk" / "clips.json"
    doc = read(f)
    doc["clips"][0]["parts"] = [{**doc["clips"][0]["parts"][0], "from_words": "A weak candidate blames", "to_words": "and the boss.", "near": 30}]
    write_json(f, doc)
    r = run_script("longform.py", "extract", "edit/talk", "01", cwd=project, check=False)
    assert r.returncode != 0 and "changed after its check" in r.stdout + r.stderr
    assert "STALE (card changed)" in run_script("longform.py", "status", "edit/talk", cwd=project).stdout


@needs_ffmpeg
def test_a_sound_only_recording_is_refused_before_the_work(project):
    make_speech(project / "pod.wav", [(0, 5)], 6)
    r = run_script("longform.py", "init", "edit/pod", "pod.wav", cwd=project, check=False)
    assert r.returncode != 0 and "sound only" in r.stdout + r.stderr


def test_a_run_folder_with_a_read_only_file_goes_away(tmp_path):
    from reels_common import remove_tree
    d = tmp_path / "r-1"
    d.mkdir()
    (d / "logo.png").write_bytes(b"x")
    os.chmod(d / "logo.png", 0o400)
    assert remove_tree(d, wait=0) and not d.exists()


def test_a_figure_the_kit_never_mirrors_is_checked_where_it_is():
    from mascot_plan import facing_of
    assert facing_of({"facing": -1}, {"kind": "atlas", "symmetric": False}) == 1
    assert facing_of({"facing": -1}, {"kind": "atlas", "symmetric": True}) == -1 == facing_of({"facing": -1}, {"kind": "drawn"})
