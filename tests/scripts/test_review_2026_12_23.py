"""The 2026-12-23 review (Opus): each test is the case that went wrong for a person, run on the fixed code."""
import json
import subprocess
from pathlib import Path

import pytest

from conftest import ffmpeg, needs_ffmpeg, needs_pillow, run_script, write_json
from test_longform import cards, check, series  # noqa: F401 (series is a fixture)
from test_passport import staged_reel
from test_passport_review import next_of, passport
from test_plan import load_plan, plan_project
from test_review_2026_12_20_assets import index, library_meme, meme_insert  # noqa: F401 (library_meme is a fixture)

PHRASES = ["So we had a slow start", "We cut the price twice", "So the client called me again", "Then it all went fine",
           "So write to us now"]


def read(f):
    return json.loads(Path(f).read_text(encoding="utf-8"))


def spoken(keep=None, source="talk", src0=0.0, phrases=PHRASES):
    """captions.json of a talk cut into phrases (5 s each in the recording); keep: which phrases the cut has, in its order."""
    words, segs, out = [], [], 0.0
    for k, p in enumerate(range(len(phrases)) if keep is None else keep):
        s = src0 + p * 5.0
        for n, w in enumerate(phrases[p].split()):
            words.append({"text": w, "src": round(s + n * 0.4, 3), "start": round(out + n * 0.4, 3),
                          "end": round(out + n * 0.4 + 0.35, 3), "seg": k})
        segs.append({"i": k, "source": source, "src_start": s, "src_end": s + 5.0, "out_start": out, "out_dur": 5.0, "speed": 1.0})
        out += 5.0
    return {"duration": out, "segments": segs, "words": words}


def talk(project, **reel):
    e = plan_project(project, {"use_scenes": True, "use_broll": True, **reel})
    write_json(e / "captions.json", spoken())
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    return e


def broll(project, at, **kw):
    return run_script("visual_plan.py", "add", "edit/4821", "--kind", "broll", "--at", at, "--dur", "2.0", "--what", "w", "--why", "y",
                      cwd=project, **kw)


def scene(project, at, *more):
    return run_script("visual_plan.py", "add", "edit/4821", "--kind", "scene", "--type", "contrast", "--mode", "overlay", "--at", at,
                      "--dur", "3.0", "--lines", "Before", "After", "--what", "w", "--why", "y", "--source", "client", *more, cwd=project)


def validate(project, check=False):
    r = run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=check)
    return r.stdout + r.stderr


def starts(e):
    return {i["id"]: i["start"] for i in load_plan(e)["inserts"]}


# --- inserts go with their phrase ------------------------------------------------------------------------------------

def test_an_insert_stays_on_its_phrase_when_an_earlier_same_word_is_cut_out(project):
    # the second "So" of the talk became the first: "word:so#2" took the insert to the call to action at the end
    e = talk(project)
    phrase = next(g["id"] for g in load_plan(e)["segments"] if g["start"] == 10.0)
    broll(project, phrase)
    scene(project, "word:So#2")
    assert starts(e) == {"b01": 10.0, "c01": 10.0}
    write_json(e / "captions.json", spoken([1, 2, 3, 4]))
    out = validate(project)
    assert starts(e) == {"b01": 5.0, "c01": 5.0}, out
    # and once more: the number the word has now is the one the next re-cut starts from
    write_json(e / "captions.json", spoken([2, 3, 4]))
    validate(project)
    assert starts(e) == {"b01": 0.0, "c01": 0.0}
    write_json(e / "captions.json", spoken())  # the phrases are put back
    validate(project)
    assert starts(e) == {"b01": 10.0, "c01": 10.0}


def test_an_insert_follows_its_phrase_to_another_place(project):
    e = talk(project)
    scene(project, "word:So#2")
    write_json(e / "captions.json", spoken([2, 0, 1, 3, 4]))  # that phrase opens the video now
    validate(project)
    assert starts(e) == {"c01": 0.0}


def test_an_insert_whose_phrase_was_cut_out_is_named_not_moved(project):
    e = talk(project)
    scene(project, "word:So#2")
    before = (e / "visual_plan.json").read_bytes()
    write_json(e / "captions.json", spoken([0, 1, 3, 4]))
    out = validate(project)
    assert "c01" in out and "lost the word" in out
    assert (e / "visual_plan.json").read_bytes() == before


def test_a_teaser_at_the_start_does_not_take_the_insert(project):
    # the phrase is shown twice now: the insert stays on the one in its own place, not on the teaser
    e = talk(project)
    scene(project, "word:So#2")
    write_json(e / "captions.json", spoken([2, 0, 1, 2, 3, 4]))
    validate(project)
    assert starts(e) == {"c01": 15.0}


def test_the_same_talk_cut_from_a_file_that_starts_elsewhere_keeps_the_inserts(project):
    # a clip extracted again with a longer pad: every second of the source is another one, the words are the same
    e = talk(project)
    scene(project, "word:So#2")
    cap = spoken(src0=2.0)
    cap["duration"] += 1.0
    write_json(e / "captions.json", cap)
    out = validate(project)
    assert starts(e) == {"c01": 10.0} and "check them: c01" in out


def test_a_scenes_items_and_the_mascots_poses_stay_on_their_words(project):
    e = talk(project)
    items = json.dumps([{"text": "one", "at": "word:So#2"}, {"text": "two", "at": "word:called"}, {"text": "three", "at": "word:me"}])
    run_script("visual_plan.py", "add", "edit/4821", "--kind", "scene", "--type", "list", "--mode", "full", "--at", "word:So#2", "--dur", "4",
               "--lines", "Three", "--items", items, "--what", "w", "--why", "y", "--source", "client", cwd=project)
    run_script("mascot.py", "plan", "edit/4821", "--pose", "word:So#2=point_right", cwd=project)
    write_json(e / "captions.json", spoken([1, 2, 3, 4]))
    validate(project)
    p = load_plan(e)
    assert [it["t"] for it in p["inserts"][0]["items"]] == [5.0, 6.2, 6.6]
    assert [x["t"] for x in p["mascot"]["track"]] == [5.0]


def test_a_plan_made_before_the_words_were_remembered_learns_them_and_says_what_it_cannot_know(project):
    e = talk(project)
    scene(project, "word:So#2")
    broll(project, "word:fine")

    def forget():
        p = load_plan(e)
        for i in p["inserts"]:
            i.pop("at_src", None)
        write_json(e / "visual_plan.json", p)
    forget()
    validate(project)  # on the cut it was made for: the words are remembered
    write_json(e / "captions.json", spoken([1, 2, 3, 4]))
    validate(project)
    assert starts(e)["c01"] == 5.0
    write_json(e / "captions.json", spoken())
    validate(project)
    forget()
    write_json(e / "captions.json", spoken([1, 2, 3, 4]))  # cut again before the plan was opened: only the number is known
    out = validate(project)
    assert "check them: c01" in out  # "fine" is said once: nothing to check there


def test_an_anchor_moved_by_hand_in_the_plan_is_the_one_that_counts(project):
    e = talk(project)
    scene(project, "word:So#2")
    p = load_plan(e)
    p["inserts"][0].update(at="word:So#3", start=20.0)
    write_json(e / "visual_plan.json", p)
    validate(project)
    write_json(e / "captions.json", spoken([1, 2, 3, 4]))
    validate(project)
    assert starts(e) == {"c01": 15.0}


def test_a_camera_shot_on_a_repeated_word_is_named_when_the_word_is_another_phrase(project):
    e = talk(project)
    write_json(e / "camera.json", {"shots": [{"at": 0, "z": 1.0}, {"at": "word:so#2", "z": 1.2}]})
    validate(project)
    write_json(e / "captions.json", spoken([1, 2, 3, 4]))
    out = validate(project)
    assert "word:so#2" in out and "word:so#1" in out


def test_a_plan_built_again_moves_the_mascot_and_names_the_seconds_that_stay(project):
    e = talk(project)
    run_script("mascot.py", "plan", "edit/4821", "--pose", "word:called=point_right", cwd=project)
    run_script("visual_plan.py", "hide-subs", "edit/4821", "--from", "9", "--to", "12", "--why", "accent title", cwd=project)
    write_json(e / "captions.json", spoken([1, 2, 3, 4]))
    r = run_script("visual_plan.py", "init", "edit/4821", "--force", cwd=project)
    assert [x["t"] for x in load_plan(e)["mascot"]["track"]] == [pytest.approx(6.2)], r.stdout
    assert "hide-subs 9.00-12.00 s" in r.stdout


# --- a no-speech reel: a corrected text keeps the rest of the plan ---------------------------------------------------

@needs_ffmpeg
def test_a_text_edit_in_a_no_speech_reel_keeps_the_cover_the_callout_and_the_mascot(project):
    from test_no_speech import BLOCKS, silent_project
    e = silent_project(project)
    run = lambda *a, **k: run_script(*a, cwd=project, **k)  # noqa: E731
    run("visual_plan.py", "script", "edit/s1")
    run("cut.py", "edit/s1")
    run("visual_plan.py", "init", "edit/s1", "--no-speech")
    run("visual_plan.py", "add", "edit/s1", "--kind", "scene", "--type", "cover", "--mode", "full", "--at", "0", "--dur", "2", "--lines", "No ceiling",
        "--what", "cover", "--why", "feed", "--source", "brief")
    run("visual_plan.py", "add", "edit/s1", "--kind", "callout", "--variant", "tag", "--at", "block:punchline", "--dur", "2", "--lines", "the sun",
        "--anchor", "500,900", "--what", "the sun", "--why", "names it", "--source", "brief")
    run("mascot.py", "plan", "edit/s1", "--pose", "block:punchline=point_right")
    was = {i["id"]: i for i in load_plan(e)["inserts"] if not i.get("script")}
    assert {i["kind"] for i in was.values()} == {"scene", "callout"}
    longer = [dict(b) for b in BLOCKS]
    longer[1] = {**longer[1], "hold": 2.0}
    longer.insert(1, {"id": "extra", "role": "label", "lines": ["WAIT"], "what": "a beat", "why": "a pause"})  # its scene wants the id c02 ... c05
    write_json(e / "script.json", {"blocks": longer})
    cut = read(e / "cut.json")
    cut["picture"][0]["to"] = "block:label"
    write_json(e / "cut.json", cut)
    run("visual_plan.py", "script", "edit/s1")
    run("cut.py", "edit/s1")
    r = run("visual_plan.py", "init", "edit/s1", "--no-speech", "--force")
    p = load_plan(e)
    kept = [i for i in p["inserts"] if not i.get("script")]
    assert sorted(i["kind"] for i in kept) == ["callout", "scene"], r.stdout
    assert len({i["id"] for i in p["inserts"]}) == len(p["inserts"])
    t = next(b["start"] for b in p["script_timing"] if b["id"] == "punchline")
    assert next(i for i in kept if i["kind"] == "callout")["start"] == pytest.approx(t)
    assert p["mascot"]["track"][0]["t"] == pytest.approx(t)


# --- the colors of a photo -------------------------------------------------------------------------------------------

def rgb(f, x=0.5, y=0.5):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-frames:v", "1", "-vf", f"crop=16:16:iw*{x}-8:ih*{y}-8,scale=1:1,format=rgb24",
                        "-f", "rawvideo", "-"], capture_output=True, check=True)
    return tuple(r.stdout[:3])


def near(a, b, by=12):
    return all(abs(x - y) <= by for x, y in zip(a, b))


@needs_ffmpeg
@pytest.mark.parametrize("strength", [1.0, 0.7])
def test_a_photo_insert_with_a_lut_keeps_its_colors(tmp_path, strength):
    # the LUT here changes nothing, so the photo must come out as it is: red came out blue
    import footage
    ffmpeg("-f", "lavfi", "-i", "haldclutsrc=level=6", "-frames:v", "1", tmp_path / "same.png")
    ffmpeg("-f", "lavfi", "-i", "color=c=0xC02020:s=400x800", "-frames:v", "1", tmp_path / "red.png")
    footage.prepare(tmp_path / "red.png", tmp_path / "out.mp4", 0.2, lut=tmp_path / "same.png", lut_strength=strength)
    assert near(rgb(tmp_path / "out.mp4"), (192, 32, 32)), rgb(tmp_path / "out.mp4")


@needs_ffmpeg
def test_a_look_that_ends_in_planar_rgb_keeps_its_colors_under_a_lut(tmp_path):
    # "correct" is free text: a filter that leaves planar RGB before the LUT swapped the channels of the rough cut too
    import cut
    ffmpeg("-f", "lavfi", "-i", "haldclutsrc=level=6", "-frames:v", "1", tmp_path / "same.png")
    ffmpeg("-f", "lavfi", "-i", "color=c=0xC02020:s=64x64", "-frames:v", "1", tmp_path / "red.png")
    for mix in (1.0, 0.6):
        graph = cut.look_chain({"correct": "format=gbrp", "lut": str(tmp_path / "same.png"), "lut_mix": mix}, "[0:v]null")
        ffmpeg("-i", tmp_path / "red.png", "-i", tmp_path / "same.png", "-filter_complex", graph, "-map", "[v]", "-frames:v", "1", tmp_path / "out.mp4")
        assert near(rgb(tmp_path / "out.mp4"), (192, 32, 32)), (mix, rgb(tmp_path / "out.mp4"))


# --- corrected words -------------------------------------------------------------------------------------------------

def cut_words(project, cut, *words):
    """cut.py --dry-run and its words: what the subtitles would say."""
    e = project / "edit" / "1"
    write_json(e / "transcripts" / "m.json", {"language_code": "en", "words": [
        {"text": t, "start": a, "end": a + 0.3, "type": "word"} for t, a in words]})
    write_json(e / "cut.json", {"sources": {"m": {"file": "m.mp4", "transcript": "transcripts/m.json"}}, "ranges": [{"start": 0.0, "end": 6.0}],
                                "balance": False, **cut})
    r = run_script("cut.py", "edit/1", cwd=project)
    return [w["text"] for w in read(e / "captions.json")["words"]], r.stdout + r.stderr


@needs_ffmpeg
def test_a_corrected_word_is_corrected_with_its_comma_too_and_a_miss_is_named(project):
    from conftest import make_video
    make_video(project / "m.mp4", w=180, h=320, dur=6.0)
    talk_ = [("with", 0.2), ("Akme,", 0.6), ("and", 1.0), ("Akme", 1.4), ("\u00abAkme\u00bb.", 1.8), ("rock'n'roll", 2.4), ("you", 3.0), ("end", 3.6)]
    got, out = cut_words(project, {"fix": {"Akme": "Acme", "Patiense": "Patience", "you": ""}, "fix_at": [{"text": "end", "at": 3.8, "to": "finish"}],
                                   "retime": [{"text": "and", "at": 1.5, "start": 1.0, "end": 1.2}]}, *talk_)
    assert got == ["with", "Acme,", "and", "Acme", "\u00abAcme\u00bb.", "rock'n'roll", "end"]
    assert "Patiense" in out and "end" in out.split("fix_at", 1)[1].splitlines()[0] and "retime" in out
    assert "\"Akme\"" not in out  # that one did its work
    got, out = cut_words(project, {"fix": {"Akme,": "Acme", "Akme": "ACME", "of": "off"}}, ("Akme,", 0.6), ("Akme", 1.4), ("off", 1.8))
    assert got == ["Acme", "ACME", "off"]  # an entry with its own punctuation is taken as written, first


# --- a code scene whose render failed --------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_failed_render_leaves_no_old_clip_to_pick_up(project, monkeypatch):
    import sys as _sys
    from conftest import make_video
    e = talk(project, use_code_scenes=True)
    run_script("visual_plan.py", "add", "edit/4821", "--kind", "broll", "--at", "2.0", "--dur", "1.0", "--what", "w", "--why", "y", "--source", "generated", cwd=project)
    old = make_video(e / "generated" / "b01.mp4", w=1080, h=1920, dur=1.5, audio=False, color="red")
    was = old.read_bytes()
    rem = project / "rem"
    (rem / "src").mkdir(parents=True)
    (rem / "public").mkdir()
    write_json(rem / "package.json", {})
    bin_ = project / "bin"
    bin_.mkdir()
    if _sys.platform == "win32":
        (bin_ / "npx.cmd").write_text("@echo off\r\necho broken scene 1>&2\r\nexit /b 1\r\n", encoding="ascii")
    else:
        (bin_ / "npx").write_text("#!/bin/sh\necho broken scene >&2\nexit 1\n", encoding="ascii")
        (bin_ / "npx").chmod(0o755)
    import os
    env = {"PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}
    r = run_script("codescene.py", "render", "edit/4821", "b01", "--remotion", rem, cwd=project, env=env, check=False)
    assert r.returncode != 0, r.stdout
    r = run_script("codescene.py", "ingest", "edit/4821", cwd=project)
    b = load_plan(e)["inserts"][0]
    assert b["status"] == "pending" and not b.get("file"), r.stdout
    assert any(f.read_bytes() == was for f in (e / "generated").iterdir())  # the clip itself is not thrown away


# --- a switch turned off in a brand ----------------------------------------------------------------------------------

@pytest.mark.parametrize("word", ["off", "no", "0", "false"])
def test_a_switch_turned_off_in_a_brand_is_off(project, word):
    # "off" was kept as a word, and a word is "on": stock footage and the paid voice were switched on for the brand
    from reels_common import load_config
    e = plan_project(project)
    names = ["use_online_footage", "generate_voice_now", "generate_now", "use_broll"]
    run_script("brand.py", "change", "acme", *[f"inserts.{n}={word}" for n in names], cwd=project)
    assert read(project / "brands" / "acme" / "brand.json")["inserts"] == {n: False for n in names}
    assert not any(load_config(e)[0][n] for n in names)


def test_a_switch_saved_as_a_word_before_is_read_as_a_switch(project):
    from reels_common import load_config
    e = plan_project(project)
    f = project / "brands" / "acme" / "brand.json"
    write_json(f, {**read(f), "inserts": {"use_online_footage": "off", "generate_voice_now": "no", "use_broll": "on", "voice": "none"}})
    s = load_config(e)[0]
    assert (s["use_online_footage"], s["generate_voice_now"], s["use_broll"], s["voice"]) == (False, False, True, "none")


# --- a ban of the catalog --------------------------------------------------------------------------------------------

BAN = {"verdict": "no", "why": "a film still: third-party rights", "rights_block": True}


def prepare_meme(project, id_):
    return run_script("memes.py", "prepare", id_, "--edit", "edit/4821", "--insert", "m01", cwd=project, check=False)


@needs_pillow
def test_a_ban_added_to_the_catalog_counts_at_once(project, library_meme):  # noqa: F811
    id_ = library_meme(verdict="ok")
    meme_insert(project)
    assert "surprised cat" in run_script("memes.py", "search", "surprised cat", cwd=project).stdout
    write_json(project / "assets" / "_catalog" / "catalog.json", [{"path": "cats/cat.png", "w": 200, "h": 200, **BAN}])  # no memes.py index
    assert "no fitting meme" in run_script("memes.py", "search", "surprised cat", cwd=project).stdout
    r = prepare_meme(project, id_)
    assert r.returncode != 0 and "third-party rights" in r.stderr
    r = run_script("visual_plan.py", "add", "edit/4821", "--kind", "meme", "--meme-id", id_, "--at", "20.0", "--dur", "1.0", "--what", "w", "--why", "why",
                   cwd=project)
    assert load_plan(project / "edit" / "4821")["inserts"][-1]["rights"] == "blocked"


@needs_pillow
def test_a_banned_picture_has_no_second_name_to_come_in_by(project):
    # the memes folder is inside the library: the same file is a meme of its own ("rights": "own" beside it) and one of the catalog
    from PIL import Image
    lib = project / "memes"
    lib.mkdir()
    Image.new("RGB", (200, 200), (200, 30, 30)).save(lib / "cat.png")
    write_json(lib / "cat.json", {"description": "a surprised cat", "rights": "own"})
    write_json(project / "it-reelsmaker.json", {"assets_dir": "memes"})
    write_json(lib / "_catalog" / "memes.json", {"items": {"cat.png": {"description": "a surprised cat", "emotion": []}}})
    write_json(lib / "_catalog" / "catalog.json", [{"path": "cat.png", "w": 200, "h": 200, **BAN}])
    ids = list(index(project))
    meme_insert(project)
    assert "no fitting meme" in run_script("memes.py", "search", "surprised cat", cwd=project).stdout
    assert ids and all(prepare_meme(project, i).returncode != 0 for i in ids), ids


# --- a series whose recording was replaced ---------------------------------------------------------------------------

def one_card(project):
    cards(project, [{"id": "01", "title": "numbers", "parts": [{"from_words": "I look at numbers first", "to_words": "for the result.", "near": 11}]}])


def lf(project, *args, ok=True):
    return run_script("longform.py", *args, cwd=project, check=ok)


@needs_ffmpeg
@pytest.mark.parametrize("text", ["words", "subtitles", "words without a mark"])
def test_a_replaced_recording_is_not_cut_by_the_old_ones_text(series, text):  # noqa: F811
    from conftest import make_video
    from reels_common import file_identity
    project, src, words = series
    e = project / "edit" / "talk"
    tf = e / "transcripts" / "talk.json"
    if text == "words":
        write_json(tf, {**read(tf), "source_identity": file_identity(src)})  # as transcribe.py writes it
    if text == "subtitles":
        tf.unlink()
        tc = lambda s: "00:%02d:%02d,%03d" % (s // 60, s % 60, round(s * 1000) % 1000)  # noqa: E731
        (project / "talk.srt").write_text("\n".join(f"{n}\n{tc(w['start'])} --> {tc(w['end'])}\n{w['text']}\n" for n, w in enumerate(words, 1)), encoding="utf-8")
        lf(project, "import", "edit/talk", "talk.srt")
    one_card(project)
    check(project)
    lf(project, "mark", "edit/talk", "01", "--as", "approved")
    make_video(src, w=320, h=180, dur=44)  # the intro was cut off: every word is elsewhere now
    lf(project, "init", "edit/talk", "talk.mp4")
    for cmd in (["check", "edit/talk"], ["extract", "edit/talk", "01"], ["outline", "edit/talk"]):
        r = lf(project, *cmd, ok=False)
        assert r.returncode != 0 and "another recording" in r.stderr and "transcribe.py" in r.stderr, (cmd, r.stdout, r.stderr)
    assert not (project / "edit" / "talk-01").exists()
    assert "another recording" in lf(project, "status", "edit/talk").stdout
    if text == "subtitles":  # the text of the new one is given: the work goes on
        lf(project, "import", "edit/talk", "talk.srt")
        check(project)


@needs_ffmpeg
def test_the_same_recording_registered_again_keeps_its_text(series):  # noqa: F811
    project, _, _ = series
    one_card(project)
    check(project)
    lf(project, "init", "edit/talk", "talk.mp4")
    check(project)


# --- the passport ----------------------------------------------------------------------------------------------------

def rendered_reel(project):
    e, rem, stage = staged_reel(project)
    out = rem / "out" / "4821.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"video")
    props = read(e / "reelkit-props.json")
    rec = {"out": str(out), "comp": "Reel4821", "props": str(e / "reelkit-props.json"), "ok": True, "staged": props.get("staged")}
    write_json(e / "render.json", rec)
    (e / "cover.jpg").write_bytes(b"x")
    return e, stage


def test_an_edited_cut_list_is_the_next_step_not_the_master(project):
    import os
    import time
    e, _ = rendered_reel(project)
    write_json(e / "cut.json", {"ranges": []})
    os.utime(e / "cut.json", (time.time() + 60,) * 2)
    assert "maybe stale" in passport(project)
    assert "cut.py edit/4821" in next_of(project) and "nothing is stale" not in next_of(project)


def test_the_next_render_is_of_the_reels_own_composition(project):
    e, stage = rendered_reel(project)
    write_json(e / "camera.json", {"shots": [{"at": 1.0, "z": 1.1}]})
    assert stage().returncode == 0
    n = next_of(project)
    assert n.count("--comp Reel4821") == 2, n  # check.py and kit.py render: ReelKit would be drawn over the reel's own graphics


def test_a_reel_staged_before_the_words_were_remembered_needs_no_new_stage(project):
    # the first validate after the update writes the words' seconds into the plan: nothing on screen changed
    from passport import staged_parts
    e, stage = rendered_reel(project)
    p = load_plan(e)
    p["inserts"].append({"id": "b01", "kind": "broll", "mode": "replace", "at": "word:resume#1", "start": 4.6, "dur": 1.0, "status": "skipped", "what": "w",
                         "why": "why", "source": "project"})
    p["mascot"] = {"track": [{"at": "word:resume#1", "t": 4.6, "pose": "wink"}]}
    write_json(e / "visual_plan.json", p)
    was = staged_parts(e, None)["plan"]
    run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
    p = load_plan(e)
    assert p["inserts"][0]["at_src"] and p["mascot"]["track"][0]["at_src"]
    assert staged_parts(e, None)["plan"] == was
