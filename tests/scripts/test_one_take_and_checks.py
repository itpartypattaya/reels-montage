"""One take keeps one level through its cuts; two takes that differ in a number or in a "not" are told apart; a number on
screen that nobody says is pointed out; a screen recording that stands still is kept to the end of its voice."""
import json
import random

import pytest

from conftest import ffmpeg, needs_ffmpeg, probe_streams, run_script, write_json
from test_scenes_voice import add, plan_of, voice_cut
from test_structure import words_of


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


# --- one take, one level ----------------------------------------------------------------------------------------------

def segment(i, source, src_start, out_start, dur=3.0):
    return {"i": i, "source": source, "src_start": src_start, "src_end": src_start + dur, "out_start": out_start, "out_dur": dur}


def said(levels, room=-55.0, seconds=3.0):
    """dB per 10 ms: phrases at these levels with breaths between words, over the noise of a room."""
    import level
    rnd, out = random.Random(1), []
    for db in levels:
        out += [(db if k % 50 < 40 else room) + rnd.uniform(-1, 1) for k in range(round(seconds / level.HOP))]
    return out


def steps(gain, *seconds):
    import level
    at = [round(s / level.HOP) for s in seconds]
    return [abs(gain[k] - gain[k - 1]) for k in at]


def test_a_pause_cut_out_of_one_take_does_not_make_the_voice_and_the_room_jump():
    # Requirement: a speaker stresses one phrase and says the next one lower; the pause between them is cut out. Leveled
    # phrase by phrase the gain stepped by 8 dB at the joint, and the noise of the room jumped with it.
    import level
    segs = [segment(0, "a", 0.0, 0.0), segment(1, "a", 3.8, 3.0), segment(2, "a", 7.5, 6.0)]
    gain, _ = level.gain_curve(said([-20, -28, -20]), level.takes(segs))
    assert max(steps(gain, 3.0, 6.0)) < 0.5


def test_another_place_another_speaker_or_a_far_moment_is_leveled_by_itself():
    # Requirement: what the leveling is for stays. Each pair has an 8 dB difference that is not the speaker's own stress.
    import level
    apart = {"another source": [segment(0, "a", 0.0, 0.0), segment(1, "b", 3.8, 3.0)],
             "minutes later": [segment(0, "a", 0.0, 0.0), segment(1, "a", 95.0, 3.0)],
             "an earlier moment put after": [segment(0, "a", 40.0, 0.0), segment(1, "a", 3.0, 3.0)]}
    for what, segs in apart.items():
        gain, _ = level.gain_curve(said([-20, -28]), level.takes(segs))
        assert steps(gain, 3.0)[0] > 6, what
    near = [segment(0, "a", 0.0, 0.0), segment(1, "a", 3.2, 3.0)]
    words = [{"seg": 0, "speaker": "Ann"}, {"seg": 0, "speaker": "Ben"}, {"seg": 1, "speaker": "Ann"}]
    assert len(level.takes(near, words)) == 2  # Ben ends the first piece, Ann begins the second
    assert len(level.takes(near, words[:1] + words[2:])) == 1
    assert len(level.takes(near, [{"seg": 0}, {"seg": 1, "speaker": "Ann"}])) == 1  # nobody named: no reason to part them


def test_takes_cover_the_whole_sound_without_a_hole():
    # out_start and out_dur are rounded to a millisecond each: a window between two pieces must not be left without a gain
    import level
    segs = [segment(k, "ab"[k % 2], 0.0, round(k * 35 / 30, 3), round(35 / 30, 3)) for k in range(9)]
    spans = level.takes(segs)
    assert all(a[1] + a[2] == pytest.approx(b[1], abs=1e-9) for a, b in zip(spans, spans[1:]))
    assert spans[-1][1] + spans[-1][2] == pytest.approx(segs[-1]["out_start"] + segs[-1]["out_dur"])


def room_recording(path, seconds=9.0):
    """A talk over the hum of a room: loud phrases at 0.2-2.8 and 6.2-8.8 s, a low one at 3.2-5.8 s."""
    voice = "0.3*(between(t,0.2,2.8)+between(t,6.2,8.8))+0.1*between(t,3.2,5.8)"
    ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=180x320:rate=30:duration={seconds}",
           "-f", "lavfi", "-i", f"aevalsrc='({voice})*sin(2*PI*220*t)+0.004*sin(2*PI*90*t)':d={seconds}:s=48000",
           "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", path)


@needs_ffmpeg
@pytest.mark.parametrize("name", ["talk.mp4", "talk.wav"])
def test_the_built_cut_keeps_the_level_over_a_cut_out_pause(project, name):
    # the same through the scripts a person runs: a video, and a voice note (cut_voice.py)
    import level
    room_recording(project / "talk.mp4")
    if name == "talk.wav":
        ffmpeg("-i", project / "talk.mp4", "-vn", project / "talk.wav")
    e = project / "edit" / "t1"
    write_json(e / "cut.json", {"sources": {"main": {"file": name}}, "scale": "none", "balance": False, "ranges": [
        {"source": "main", "start": 0.1, "end": 2.9}, {"source": "main", "start": 3.1, "end": 5.9},
        {"source": "main", "start": 6.1, "end": 8.9}]})
    write_json(e / "transcripts" / "talk.json", {"language_code": "en", "words": [
        {"text": "One.", "start": 0.3, "end": 2.7, "type": "word"}, {"text": "Two.", "start": 3.3, "end": 5.7, "type": "word"},
        {"text": "Three.", "start": 6.3, "end": 8.7, "type": "word"}]})
    run_script("cut.py", "edit/t1", cwd=project)
    before, after = ((e / "clips" / f for f in (("audio_only.m4a", "audio_level.m4a") if name == "talk.mp4"
                                                else ("voice_joined.wav", "voice_level.wav"))))
    (was, _), (now, _) = level.analyze(before), level.analyze(after)
    gain = [b - a for a, b in zip(was, now)]
    mean = lambda t0, t1: sum(gain[round(t0 * 100):round(t1 * 100)]) / round((t1 - t0) * 100)  # noqa: E731
    for joint in (2.8, 5.6):
        assert abs(mean(joint + 0.15, joint + 0.35) - mean(joint - 0.35, joint - 0.15)) < 2.5
    if name == "talk.mp4":  # a finished cut leveled again by hand goes by the same takes
        run_script("level.py", "edit/t1", cwd=project)
        assert len(read(e / "captions.json")["leveling"]["pieces"]) == 1


# --- two takes that are not the same --------------------------------------------------------------------------------------

def pair(a, b):
    import structure
    rs = structure.retakes(words_of([(a, 0.5, 3.5), (b, 5.0, 8.0)]))
    assert len(rs) == 1, rs
    return rs[0]


@pytest.mark.parametrize("a, b, differ", [
    ("Delivery in the city costs 500 baht.", "Delivery in the city costs 700 baht.", ["500", "700"]),
    ("Delivery in the city costs five hundred baht.", "Delivery in the city costs 700 baht.", ["500", "700"]),
    ("\u0414\u043e\u0441\u0442\u0430\u0432\u043a\u0430 \u043f\u043e \u0433\u043e\u0440\u043e\u0434\u0443 \u0441\u0442\u043e\u0438\u0442 \u043f\u044f\u0442\u044c\u0441\u043e\u0442 \u0440\u0443\u0431\u043b\u0435\u0439.", "\u0414\u043e\u0441\u0442\u0430\u0432\u043a\u0430 \u043f\u043e \u0433\u043e\u0440\u043e\u0434\u0443 \u0441\u0442\u043e\u0438\u0442 \u0441\u0435\u043c\u044c\u0441\u043e\u0442 \u0440\u0443\u0431\u043b\u0435\u0439.", ["500", "700"]),
    ("\u041c\u044b \u0440\u0430\u0431\u043e\u0442\u0430\u0435\u043c \u0431\u0435\u0437 \u043f\u0440\u0435\u0434\u043e\u043f\u043b\u0430\u0442\u044b \u043f\u043e \u0434\u043e\u0433\u043e\u0432\u043e\u0440\u0443.", "\u041c\u044b \u0440\u0430\u0431\u043e\u0442\u0430\u0435\u043c \u0441 \u043f\u0440\u0435\u0434\u043e\u043f\u043b\u0430\u0442\u043e\u0439 \u043f\u043e \u0434\u043e\u0433\u043e\u0432\u043e\u0440\u0443.", ["\u0431\u0435\u0437 \u043f\u0440\u0435\u0434\u043e\u043f\u043b\u0430\u0442\u044b", "\u0441 \u043f\u0440\u0435\u0434\u043e\u043f\u043b\u0430\u0442\u043e\u0439"]),
    ("\u0412\u043e\u0437\u0432\u0440\u0430\u0442 \u0434\u0435\u043d\u0435\u0433 \u0432\u043e\u0437\u043c\u043e\u0436\u0435\u043d \u0432 \u043b\u044e\u0431\u043e\u0439 \u0434\u0435\u043d\u044c.", "\u0412\u043e\u0437\u0432\u0440\u0430\u0442 \u0434\u0435\u043d\u0435\u0433 \u043d\u0435 \u0432\u043e\u0437\u043c\u043e\u0436\u0435\u043d \u0432 \u043b\u044e\u0431\u043e\u0439 \u0434\u0435\u043d\u044c.", ["", "\u043d\u0435"]),
    ("\u0412\u043e\u0437\u0432\u0440\u0430\u0442 \u0434\u0435\u043d\u0435\u0433 \u0432\u043e\u0437\u043c\u043e\u0436\u0435\u043d \u0432 \u043b\u044e\u0431\u043e\u0439 \u0434\u0435\u043d\u044c.", "\u0412\u043e\u0437\u0432\u0440\u0430\u0442 \u0434\u0435\u043d\u0435\u0433 \u043d\u0435\u0432\u043e\u0437\u043c\u043e\u0436\u0435\u043d \u0432 \u043b\u044e\u0431\u043e\u0439 \u0434\u0435\u043d\u044c.", ["\u0432\u043e\u0437\u043c\u043e\u0436\u0435\u043d", "\u043d\u0435\u0432\u043e\u0437\u043c\u043e\u0436\u0435\u043d"]),
    ("You can return the order any day.", "You cannot return the order any day.", ["can", "cannot"]),
    ("We do ship orders to other cities.", "We don’t ship orders to other cities.", ["do", "don't"]),
])
def test_a_pair_that_differs_in_a_number_or_in_a_not_says_so(a, b, differ):
    # Requirement: these look like two takes, and cutting one of them loses a price or turns the meaning around. The pair
    # names the difference and is no longer a confident one.
    r = pair(a, b)
    assert r["differ"] == [differ] and r["confidence"] == "review"


@pytest.mark.parametrize("a, b", [
    ("Delivery in the city costs 1500 baht.", "Delivery in the city costs one thousand five hundred baht."),
    ("\u0414\u043e\u0441\u0442\u0430\u0432\u043a\u0430 \u0441\u0442\u043e\u0438\u0442 \u0442\u044b\u0441\u044f\u0447\u0430 \u043f\u044f\u0442\u044c\u0441\u043e\u0442 \u0440\u0443\u0431\u043b\u0435\u0439 \u0437\u0430 \u0433\u043e\u0440\u043e\u0434.", "\u0414\u043e\u0441\u0442\u0430\u0432\u043a\u0430 \u0441\u0442\u043e\u0438\u0442 1 500 \u0440\u0443\u0431\u043b\u0435\u0439 \u0437\u0430 \u0433\u043e\u0440\u043e\u0434."),
    ("Most candidates write what they did at work.", "Most candidates write what they did, not results."),
    ("Most candidates write about their duties.", "Most candidates write only about their duties here."),
    ("Our delivery price is the same.", "Our delivery price is the same but not on 2 holidays."),
])
def test_ordinary_takes_stay_as_they_were(a, b):
    # one number written in two ways, another ending, a phrase that goes on: nothing to ask about
    r = pair(a, b)
    assert "differ" not in r and r["confidence"] in ("high", "medium")


def test_a_price_in_a_script_without_spaces_is_told_apart():
    import structure
    assert structure.differences("\u5e02\u5185\u914d\u9001\u4ef7\u683c\u662f500\u5143\u3002", "\u5e02\u5185\u914d\u9001\u4ef7\u683c\u662f700\u5143\u3002") == [["500", "700"]]
    assert structure.differences("\u5e02\u5185\u914d\u9001\u4ef7\u683c\u662f500\u5143\u3002", "\u5e02\u5185\u914d\u9001\u4ef7\u683c\u662f 500 \u5143\u3002") == []


@needs_ffmpeg
def test_suggest_prints_the_difference(project):
    from test_structure import setup
    setup(project, [("Delivery in the city costs 500 baht.", 0.5, 3.5), ("Delivery in the city costs 700 baht.", 5.0, 8.0)],
              [(0.5, 3.5), (5.0, 8.0)], vid="0002")
    e = project / "edit" / "0002"
    out = run_script("structure.py", "suggest", "edit/0002", cwd=project).stdout
    assert "“500” / “700”" in out and "ask:" in out
    assert read(e / "structure.json")["retakes"][0]["differ"] == [["500", "700"]]


# --- a number on screen that nobody says ----------------------------------------------------------------------------------

def test_numbers_are_read_however_they_are_said():
    import said_numbers
    assert {1500.0} <= said_numbers.said("\u0442\u044b\u0441\u044f\u0447\u0430 \u043f\u044f\u0442\u044c\u0441\u043e\u0442 \u0440\u0443\u0431\u043b\u0435\u0439") and {1500.0} <= said_numbers.said("1 500 ₽")
    assert {25.0, 6.0} <= said_numbers.said("\u0434\u0432\u0430\u0434\u0446\u0430\u0442\u044c \u043f\u044f\u0442\u044c, \u0448\u0435\u0441\u0442\u044c") and 31.0 not in said_numbers.said("\u0434\u0432\u0430\u0434\u0446\u0430\u0442\u044c \u043f\u044f\u0442\u044c, \u0448\u0435\u0441\u0442\u044c")
    assert {2.5, 2500000.0} <= said_numbers.said("\u0434\u0432\u0430 \u0441 \u043f\u043e\u043b\u043e\u0432\u0438\u043d\u043e\u0439 \u043c\u0438\u043b\u043b\u0438\u043e\u043d\u0430")
    assert {105.0} <= said_numbers.said("one hundred and five") and {2006.0} <= said_numbers.said("two thousand and six")
    assert {1.5, 1500.0} <= said_numbers.said("\u043f\u043e\u043b\u0442\u043e\u0440\u044b \u0442\u044b\u0441\u044f\u0447\u0438") and {3.0} <= said_numbers.said("\u043d\u0430 \u0442\u0440\u0435\u0442\u044c\u0435\u043c \u043c\u0435\u0441\u0442\u0435")
    assert {10.0, 10000.0} <= said_numbers.said("10k") and said_numbers.said("COVID-19 and B2B") == set()


def narration_with(project, line):
    """The narration of test_scenes_voice with its third line said otherwise; a number on "checks" is added by the caller."""
    e = voice_cut(project)
    cap = read(e / "captions.json")
    words = [w for w in cap["words"] if not 6.0 < w["start"] < 9.0]
    words += [{"text": w, "start": round(6.4 + k * 0.3, 3), "end": round(6.65 + k * 0.3, 3), "seg": 0, "src": round(6.4 + k * 0.3, 3)}
              for k, w in enumerate(line.split())]
    write_json(e / "captions.json", {**cap, "words": sorted(words, key=lambda w: w["start"])})
    run_script("visual_plan.py", "init", "edit/v1", "--scenes-voice", cwd=project)
    return e


def stat(project, value, *lines, source=("--source", "speech")):
    add(project, "--type", "stat", "--at", "6.4", "--dur", "3.0", "--lines", *lines, "--value-json", json.dumps(value), *source,
        "--what", "the number", "--why", "the size")
    return run_script("visual_plan.py", "validate", "edit/v1", cwd=project, check=False).stdout


SAID = "is not in the speech"


@needs_ffmpeg
@pytest.mark.parametrize("line, value, fine", [
    ("We check three things in one call", {"to": 3}, True),
    ("We check three things in one call", {"to": 5}, False),
    ("They paid one and a half million for it", {"to": 1.5, "suffix": "M"}, True),
    ("They paid 10 000 for it in spring", {"to": 10, "suffix": "K"}, True),
    ("They paid 10 000 for it in spring", {"to": 12, "suffix": "K"}, False),
])
def test_a_number_from_the_speech_is_looked_for_in_the_speech(project, line, value, fine):
    # Requirement: "source: speech" is a promise that the speaker says it. A quote was checked against the words, a number was not.
    narration_with(project, line)
    out = stat(project, value, "in one call")
    assert (SAID not in out) is fine, out


@needs_ffmpeg
def test_numbers_in_the_text_of_a_scene_are_checked_too_and_other_sources_are_not(project):
    narration_with(project, "We check three things in one call")
    assert "7" in stat(project, {"to": 3}, "of 7 steps").split(SAID)[0][-40:]
    plan = plan_of(project / "edit" / "v1")
    plan["inserts"][0]["source"] = {"kind": "client", "ref": "price list, 12 May"}
    write_json(project / "edit" / "v1" / "visual_plan.json", plan)
    assert SAID not in run_script("visual_plan.py", "validate", "edit/v1", cwd=project, check=False).stdout


@needs_ffmpeg
def test_a_language_whose_number_words_are_not_known_is_left_alone(project):
    e = narration_with(project, "Wir pruefen drei Dinge in einem Gespraech")
    write_json(e / "captions.json", {**read(e / "captions.json"), "language": "de"})
    assert SAID not in stat(project, {"to": 3}, "in one call")


# --- the voice goes on over a screen that stands still --------------------------------------------------------------------

def recording(project, kind, sound=7.0):
    """Three seconds of picture under seven of sound. "moving": every frame is there; "still": what a screen recorder
    writes, a second of movement, one more frame at 2.0 s, and nothing after it."""
    pick = [] if kind == "moving" else ["-vf", "select='lt(t,1)+eq(n,60)'", "-fps_mode", "vfr"]
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30:duration=3", "-f", "lavfi", "-i", f"sine=f=300:d={sound}", *pick,
           "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", project / "screen.mp4")


def still_cut(project, *ranges, **more):
    e = project / "edit" / "s1"
    write_json(e / "cut.json", {"sources": {"main": {"file": "screen.mp4", **more.pop("source", {})}}, "scale": "none", "balance": False,
                                "ranges": [{"source": "main", "start": a, "end": b} for a, b in ranges], **more})
    write_json(e / "transcripts" / "screen.json", {"language_code": "en", "words": [
        {"text": "Look", "start": 0.6, "end": 1.0, "type": "word"}, {"text": "here.", "start": 5.5, "end": 6.2, "type": "word"}]})
    return e


def picture_at(f, second, out):
    from PIL import Image
    ffmpeg("-ss", second, "-i", f, "-frames:v", "1", out)
    return Image.open(out).convert("RGB")


def far(a, b):
    from PIL import ImageChops, ImageStat
    return max(ImageStat.Stat(ImageChops.difference(a, b)).mean)


@needs_ffmpeg
@pytest.mark.parametrize("kind", ["moving", "still"])
@pytest.mark.parametrize("ranges, speed", [([(0.5, 6.5)], 1.0), ([(0.5, 6.5)], 1.2), ([(0.5, 1.5), (5.0, 6.5)], 1.0)])
def test_the_last_picture_stands_while_the_voice_goes_on(project, tmp_path, kind, ranges, speed):
    # Requirement: a recorder of the screen writes no frame while nothing moves, so a voice that goes on over the last screen
    # is longer than the picture. The cut refused such a range and the words over the still screen could not be used.
    recording(project, kind)
    e = still_cut(project, *ranges, source={"speed": speed})
    r = run_script("cut.py", "edit/s1", cwd=project)
    assert "stands still" in r.stderr and "here." in json.dumps(read(e / "captions.json"))
    d = probe_streams(e / "final.mp4")
    want = sum(round((b - a) * 30 / speed) for a, b in ranges) / 30
    assert float(d["video"]["duration"]) == pytest.approx(want, abs=0.04) == pytest.approx(float(d["audio"]["duration"]), abs=0.04)
    last = picture_at(project / "screen.mp4", 2.96 if kind == "moving" else 1.99, tmp_path / "last.png")
    assert far(picture_at(e / "final.mp4", want - 0.1, tmp_path / "end.png"), last) < 6
    first = picture_at(project / "screen.mp4", ranges[0][0], tmp_path / "first.png")
    assert far(picture_at(e / "final.mp4", 0, tmp_path / "begin.png"), first) < 6  # and the moving part still moves


@needs_ffmpeg
def test_what_is_past_the_sound_too_is_refused_and_a_silent_video_as_well(project):
    recording(project, "moving")
    still_cut(project, (0.5, 7.5))
    r = run_script("cut.py", "edit/s1", cwd=project, check=False)
    assert r.returncode == 1 and "outside source duration" in r.stderr
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30:duration=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", project / "screen.mp4")
    still_cut(project, (0.5, 5.0))
    r = run_script("cut.py", "edit/s1", cwd=project, check=False)
    assert r.returncode == 1 and "outside source duration" in r.stderr


@needs_ffmpeg
def test_the_white_balance_looks_only_where_there_is_a_picture(project):
    # balance.py runs by itself before the build: a moment in the still stretch has no frame of its own to measure
    recording(project, "moving")
    e = still_cut(project, (0.5, 6.5))
    cut = read(e / "cut.json")
    cut.pop("balance")
    write_json(e / "cut.json", cut)
    r = run_script("cut.py", "edit/s1", cwd=project)
    assert "balance.py failed" not in r.stdout + r.stderr


@needs_ffmpeg
def test_a_cutaway_from_the_still_stretch_is_made(project):
    recording(project, "still")
    e = still_cut(project, (0.5, 1.5), extract={"settings": {"source": "main", "start": 4.0, "end": 6.0}})
    run_script("cut.py", "edit/s1", cwd=project)
    assert float(probe_streams(e / "settings.mp4")["video"]["duration"]) == pytest.approx(2.0, abs=0.04)
