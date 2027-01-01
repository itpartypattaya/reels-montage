"""The 2027-01-02 review, the second half of Codex's list: the sound of a master, the words of two cameras, a take of the same size, the length of
an MKV, music made twice, a yes to a paid clip that failed."""
import json
from types import SimpleNamespace

import pytest

from conftest import ffmpeg, generate, needs_ffmpeg, run_script, write_json
from test_review_2026_12_19_addon import gen, paid_job  # noqa: F401 (gen is a fixture)
from test_review_2026_12_23 import read
from test_review_2026_12_23_sound import end_project


@needs_ffmpeg
def test_a_sound_that_begins_after_the_picture_stays_there_in_the_master(project):
    # a file not made by Remotion: the tone at 0.5 s was heard from the first frame, a third of a second early and more
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30:duration=3", "-itsoffset", "0.5", "-f", "lavfi", "-i", "sine=f=300:d=2.5",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", project / "render.mp4")
    run_script("master_audio.py", "render.mp4", "-o", "m.mp4", cwd=project)
    import master_audio as ma
    loud = [x > -50 for x in ma.levels(str(project / "m.mp4"))]  # every 50 ms
    assert abs(ma.starts_at(str(project / "m.mp4"))) < 0.03
    assert not any(loud[:8]) and all(loud[12:50]), loud


@needs_ffmpeg
def test_the_length_of_an_mkv_is_its_pictures(project):
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30:duration=2", "-f", "lavfi", "-i", "sine=f=300:d=2.3", "-c:v", "libx264", "-pix_fmt",
           "yuv420p", "-c:a", "aac", project / "talk.mkv")
    end_project(project, 2.3)
    f = project / "edit" / "e1" / "cut.json"
    c = read(f)
    write_json(f, {**c, "sources": {"main": {"file": "talk.mkv"}}, "ranges": [{"source": "main", "start": 0.0, "end": 2.3}]})
    r = run_script("cut.py", "edit/e1", "--dry-run", cwd=project)
    assert "the picture of the source at 2.000 s" in r.stderr, r.stderr
    run_script("cut.py", "edit/e1", cwd=project)
    assert (project / "edit" / "e1" / "final.mp4").is_file()


@needs_ffmpeg
def test_a_build_that_stops_changes_no_cutaway(project):
    end_project(project, 3.0)
    e = project / "edit" / "e1"
    f = e / "cut.json"
    write_json(f, {**read(f), "extract": {"one": {"start": 0.5, "end": 1.0}}})
    run_script("cut.py", "edit/e1", cwd=project)
    was = (e / "one.mp4").read_bytes()
    import cut
    from reels_common import run
    made = []

    def second_fails(cmd, *a, **k):
        if made:
            raise RuntimeError("ffmpeg failed")
        made.append(cmd[-1])
        return run(cmd, *a, **k)
    c = cut.load_cut(e, project, None)
    c["extract"] = {"one": {"start": 1.5, "end": 2.0}, "two": {"start": 1.0, "end": 1.5}}
    with pytest.MonkeyPatch.context() as m:
        m.setattr(cut, "run", second_fails)
        with pytest.raises(RuntimeError):
            cut.extract(c, e)
    assert made and (e / "one.mp4").read_bytes() == was


def test_words_go_back_to_the_camera_they_were_heard_on(project):
    e = project / "edit" / "e1"
    word = lambda t: {"text": t, "start": 1.0, "end": 1.4, "type": "word"}  # noqa: E731
    for cam in "ab":
        (project / cam).mkdir()
        (project / cam / "talk.mp4").write_bytes(b"video")
        write_json(e / "transcripts" / f"{cam}.json", {"words": [word(cam)]})
    write_json(e / "cut.json", {"sources": {c: {"file": f"{c}/talk.mp4", "transcript": f"edit/e1/transcripts/{c}.json"} for c in "ab"}})
    snip = {"source": "talk.mp4", "from": 0.5, "to": 2.0, "words": [word("B2")]}
    write_json(e / "snip" / "talk_0.50-2.00.json", {**snip, "file": "b/talk.mp4"})
    run_script("transcribe.py", "splice", "edit/e1", "talk_0.50-2.00.json", cwd=project)
    texts = [[w["text"] for w in read(e / "transcripts" / f"{c}.json")["words"]] for c in "ab"]
    assert texts == [["a"], ["B2"]]
    write_json(e / "snip" / "talk_0.50-2.00.json", snip)  # made by an earlier version: it does not know its camera
    r = run_script("transcribe.py", "splice", "edit/e1", "talk_0.50-2.00.json", cwd=project, check=False)
    assert r.returncode != 0 and "several sources named talk" in r.stderr


def test_a_word_without_a_text_is_named():
    from transcribe import check_doc
    assert any("empty text" in x for x in check_doc({"words": [{"text": None, "start": 0, "end": 0.5}]}))
    assert any("empty text" in x for x in check_doc({"words": [{"start": 0, "end": 2.0}]}))


def test_a_question_in_chinese_is_a_question():
    import structure
    ps = [{"text": "行吗？", "start": 0.0, "end": 1.0, "words": 1}, {"text": "可以！", "start": 1.2, "end": 2.0, "words": 1}]
    structure.signs(ps, 2.0)
    assert "question" in ps[0]["signs"] and {"answer", "exclaim"} <= set(ps[1]["signs"])


@pytest.mark.parametrize("lang,ok", [("en", True), ("pt-BR", True), ("zh-Hant", True), ("zh-Hant-TW", True), ("es-419", True), ("en-UKK", False), ("russian", False)])
def test_a_language_the_number_format_does_not_know_is_refused(lang, ok):
    from subs import LANG
    assert bool(LANG.match(lang)) is ok


def test_the_balance_is_measured_again_for_a_take_of_the_same_size(project):
    from balance import inputs_key, inputs_same
    e = project / "edit" / "w"
    cut = {"sources": {"m": {"file": "a.avi"}}, "ranges": []}
    (project / "a.avi").write_bytes(b"R" * 1000)
    k = inputs_key(cut, e, project)
    old = json.dumps({x: v for x, v in json.loads(k).items() if x != "marks"}, sort_keys=True)  # as the version before wrote it
    assert inputs_same({"inputs": k}, {}, inputs_key(cut, e, project)) and inputs_same({"inputs": old}, {}, k)
    (project / "a.avi").write_bytes(b"B" * 1000)
    assert not inputs_same({"inputs": k}, {}, inputs_key(cut, e, project))


@needs_ffmpeg
def test_music_made_twice_is_known_by_its_own_description(project):
    import master_audio as ma
    wav = project / "music.wav"
    run_script("music.py", wav, "--dur", "4", "--bpm", "100", cwd=project)
    old = read(project / "music.beats.json")
    run_script("music.py", wav, "--dur", "4", "--bpm", "100", "--seed", "9", cwd=project)
    write_json(project / "beats.json", read(project / "music.beats.json"))  # as --edit writes it
    write_json(project / "music.beats.json", old)
    assert ma.beats_for(SimpleNamespace(music=str(wav)))[0].name == "beats.json"


def test_a_pause_does_not_end_after_the_video():
    import music
    with pytest.raises(music.MusicError, match="outside the video"):
        music.resolve(2.3, 120, pauses=["1-2.29"])


def test_a_project_is_not_made_silent_as_a_whole(project):
    r = run_script("reelcfg.py", "defaults", "--set", "voice=none", cwd=project, check=False)
    assert r.returncode != 0 and "save edit/<id> --set voice=none" in r.stderr and not (project / "reel-defaults.json").exists()


def test_a_yes_given_to_a_clip_that_failed_does_not_buy_the_next_one(gen, tmp_path, monkeypatch, capsys):  # noqa: F811
    job = paid_job("b01")
    job["gen"].pop("job")
    plan = write_json(tmp_path / "visual_plan.json", {"inserts": [job]})
    sent = []
    monkeypatch.setattr(gen, "fal_submit", lambda *a: sent.append(a) or {"request_id": f"r{len(sent)}", "status_url": "s", "response_url": "r"})
    monkeypatch.setattr(gen, "fal_wait", lambda *a: (_ for _ in ()).throw(gen.JobGone("content policy")))
    yes = []
    run_ = gen.cmd_run

    def remember(a):
        yes.append(a.plan) if a.yes else None
        return run_(a)
    monkeypatch.setattr(gen, "cmd_run", remember)
    generate(gen)
    assert len(sent) == 1 and read(plan)["inserts"][0]["gen"]["job_failed"]["request_id"] == "r1"
    with pytest.raises(SystemExit) as ex:  # the same command once more
        run_(SimpleNamespace(edit="4821", yes=True, plan=yes[0]))
    assert ex.value.code == 3 and len(sent) == 1
    generate(gen)  # the price is shown again, and the person says yes again
    assert len(sent) == 2


def test_a_length_with_a_fraction_is_refused_before_the_price(gen, tmp_path, monkeypatch, capsys):  # noqa: F811
    job = paid_job("b01")
    job["gen"].pop("job")
    job["gen"]["seconds"] = 4.9
    write_json(tmp_path / "visual_plan.json", {"inserts": [job]})
    monkeypatch.setattr(gen, "fal_submit", lambda *a: pytest.fail("ordered"))
    gen.cmd_run(SimpleNamespace(edit="4821", yes=False, plan=None))
    said = capsys.readouterr()
    assert "whole seconds only" in said.out + said.err and "≈ $" not in said.out
