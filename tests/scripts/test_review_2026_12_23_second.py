"""The review of the 2026-12-23 fixes by two other models: what those fixes left half done. Each test is the case that went wrong."""
import json
import os
import subprocess
import sys

import pytest

from conftest import ffmpeg, needs_ffmpeg, needs_pillow, run_script, write_json
from test_callouts import needs_node
from test_longform import check, series  # noqa: F401 (series is a fixture)
from test_plan import load_plan, plan_project
from test_release_check import CHECK
from test_review_2026_12_20_assets import index, library_meme, meme_insert  # noqa: F401 (library_meme is a fixture)
from test_review_2026_12_23 import BAN, broll, lf, one_card, prepare_meme, read, spoken, starts, talk, validate
from test_review_2026_12_23_addon import gen, paid, tr  # noqa: F401 (fixtures)
from test_review_2026_12_23_audio import speech_reel
from test_review_2026_12_23_defects import measure, recut
from test_review_2026_12_23_kit import COLORS, kit


# --- words after a re-cut --------------------------------------------------------------------------------------------

def test_a_camera_shot_on_another_phrase_is_named_until_it_is_corrected(project):
    # `md` and `stage` check the plan without a word of their own: they took the new phrase for the right one, and the zoom stayed on it
    e = talk(project)
    cam = lambda at: write_json(e / "camera.json", {"shots": [{"at": 0, "z": 1.0}, {"at": at, "z": 1.2}]})  # noqa: E731
    cam("word:so#2")
    validate(project)
    write_json(e / "captions.json", spoken([1, 2, 3, 4]))
    run_script("visual_plan.py", "md", "edit/4821", cwd=project)
    for _ in range(2):
        r = run_script("visual_plan.py", "validate", "edit/4821", cwd=project, check=False)
        assert r.returncode != 0 and "camera.json" in r.stdout and "word:so#1" in r.stdout, r.stdout
    cam("word:so#1")
    assert "camera.json" not in validate(project)
    cam("word:so#2")  # the other phrase, on purpose this time: a word put there anew is not questioned
    assert "camera.json" not in validate(project)


def test_an_insert_whose_word_was_replaced_by_the_same_word_elsewhere_is_named(project):
    # the only "yes" is cut out and another "yes" of the recording comes in: still one "yes", and it is another phrase
    phrases = ["One yes here", "The middle part now", "Other yes there"]
    e = talk(project)
    write_json(e / "captions.json", spoken([0, 1], phrases=phrases))
    run_script("visual_plan.py", "init", "edit/4821", "--force", cwd=project)
    broll(project, "word:yes")
    assert starts(e) == {"b01": 0.4}
    write_json(e / "captions.json", spoken([1, 2], phrases=phrases))
    r = run_script("visual_plan.py", "md", "edit/4821", cwd=project, check=False)  # the first command after the cut, as `stage` checks it
    out = r.stdout + r.stderr
    assert "check them: b01" in out, out


def so_words(seconds, shift=0.0):
    """A cut that says "so" at these seconds; its recording's seconds are `shift` later."""
    words = [{"text": "so", "src": round(t + shift, 3), "start": t, "end": t + 0.2, "seg": 0} for t in seconds]
    return {"duration": 20.0, "words": words, "segments": [{"i": 0, "source": "talk", "src_start": shift, "src_end": shift + 20, "out_start": 0.0,
                                                           "out_dur": 20.0, "speed": 1.0}]}


def test_a_recording_that_starts_elsewhere_does_not_move_an_insert_to_the_next_same_word():
    # the same cut from a file that starts 2 s earlier: another "so" is now 0.2 s from the old second, and it was taken for the right one
    from vp_core import follow_word, word_pin
    x = {"at": "word:so#3"}
    x.update(word_pin(x["at"], {}, so_words([0.4, 8.2, 10.0])))
    second, unsure = follow_word(x, {}, so_words([0.4, 8.2, 10.0], shift=2.0))
    assert (second, x["at"], unsure) == (10.0, "word:so#3", True)  # its place stays, and the person is asked to look


def test_an_anchor_put_on_another_word_by_hand_is_kept_when_the_cut_changes_at_once(project):
    # the plan was edited and the cut built again before any check: the edit was undone without a word
    e = talk(project)
    broll(project, "word:So#2")
    p = load_plan(e)
    p["inserts"][0]["at"] = "word:called"
    write_json(e / "visual_plan.json", p)
    write_json(e / "captions.json", spoken([1, 2, 3, 4]))
    validate(project)
    assert starts(e) == {"b01": pytest.approx(6.2)} and load_plan(e)["inserts"][0]["at"] == "word:called"


# --- a series whose recording was replaced ---------------------------------------------------------------------------

def other_talk(series):  # noqa: F811
    """The series' recording is replaced by a shorter one; its word-level text is marked as the old one's."""
    from conftest import make_video
    from reels_common import file_identity
    project, src, words = series
    tf = project / "edit" / "talk" / "transcripts" / "talk.json"
    write_json(tf, {**read(tf), "source_identity": file_identity(src)})
    one_card(project)
    make_video(src, w=320, h=180, dur=44)
    lf(project, "init", "edit/talk", "talk.mp4")
    return project, tf, words


@needs_ffmpeg
def test_subtitles_of_the_new_recording_are_used_over_the_old_ones_words(series):  # noqa: F811
    # the error said "import its own subtitles"; they were imported, and the same error came again
    project, tf, words = other_talk(series)
    old = tf.read_bytes()
    tc = lambda s: "00:%02d:%02d,%03d" % (s // 60, s % 60, round(s * 1000) % 1000)  # noqa: E731
    (project / "new.srt").write_text("\n".join(f"{n}\n{tc(w['start'])} --> {tc(w['end'])}\n{w['text']}\n" for n, w in enumerate(words, 1)), encoding="utf-8")
    r = lf(project, "import", "edit/talk", "new.srt")
    assert "is used first" not in r.stdout, r.stdout
    check(project)
    assert "another recording" not in lf(project, "status", "edit/talk").stdout and tf.read_bytes() == old


@needs_ffmpeg
def test_words_of_another_recording_are_not_imported_as_this_ones(series):  # noqa: F811
    project, tf, _ = other_talk(series)
    tf.replace(project / "old.json")
    r = lf(project, "import", "edit/talk", "old.json", ok=False)
    assert r.returncode != 0 and "another recording" in r.stderr and "--force" in r.stderr and not tf.exists(), r.stdout + r.stderr
    lf(project, "import", "edit/talk", "old.json", "--force")  # the person knows that it fits
    check(project)


@needs_ffmpeg
def test_a_series_from_before_the_recordings_were_marked_notices_another_one(series):  # noqa: F811
    from conftest import make_video
    project, src, words = series
    e = project / "edit" / "talk"
    one_card(project)
    m = read(e / "longform.json")
    m["source"].pop("identity")  # an old series: only the length and the size of the picture are known
    write_json(e / "longform.json", m)
    lf(project, "init", "edit/talk", "talk.mp4")  # the same file: nothing to say
    check(project)
    m = read(e / "longform.json")
    m["source"].pop("identity")
    write_json(e / "longform.json", m)
    make_video(src, w=320, h=180, dur=44)
    lf(project, "init", "edit/talk", "talk.mp4")
    r = lf(project, "check", "edit/talk", ok=False)
    assert r.returncode != 0 and "another recording" in r.stderr, r.stdout + r.stderr


# --- the rights of a meme --------------------------------------------------------------------------------------------

@needs_pillow
def test_a_meme_banned_after_it_was_prepared_stops_the_video(project, library_meme):  # noqa: F811
    id_ = library_meme(verdict="ok")
    meme_insert(project)
    r = prepare_meme(project, id_)
    assert r.returncode == 0, r.stderr
    assert "blocked by rights" not in validate(project)
    write_json(project / "assets" / "_catalog" / "catalog.json", [{"path": "cats/cat.png", "w": 200, "h": 200, **BAN}])
    assert "blocked by rights" in validate(project)


@needs_pillow
def test_a_lifted_ban_gives_a_meme_of_your_own_its_rights_back(project):
    from PIL import Image
    lib = project / "memes"
    lib.mkdir()
    Image.new("RGB", (200, 200), (200, 30, 30)).save(lib / "cat.png")
    write_json(lib / "cat.json", {"description": "a surprised cat", "rights": "own"})
    write_json(project / "it-reelsmaker.json", {"assets_dir": "memes"})
    catalog = lambda **v: write_json(lib / "_catalog" / "catalog.json", [{"path": "cat.png", "w": 200, "h": 200, **v}])  # noqa: E731
    catalog(**BAN)
    ids = list(index(project))
    meme_insert(project)
    assert all(prepare_meme(project, i).returncode != 0 for i in ids)
    catalog(verdict="ok", why="")
    r = prepare_meme(project, "cat")
    assert r.returncode == 0 and "rights own" in r.stdout, r.stdout + r.stderr


# --- a code scene whose render stopped halfway -----------------------------------------------------------------------

@needs_ffmpeg
def test_a_clip_of_a_failed_render_is_not_taken_and_the_good_one_stays(project):
    from conftest import make_video
    e = talk(project, use_code_scenes=True)
    run_script("visual_plan.py", "add", "edit/4821", "--kind", "broll", "--at", "2.0", "--dur", "1.0", "--what", "w", "--why", "y", "--source", "generated", cwd=project)
    good = make_video(e / "generated" / "b01.mp4", w=1080, h=1920, dur=1.5, audio=False, color="red").read_bytes()
    half = make_video(project / "half.mp4", w=1080, h=1920, dur=1.2, audio=False, color="blue")
    rem = project / "rem"
    (rem / "src").mkdir(parents=True)
    (rem / "public").mkdir()
    write_json(rem / "package.json", {})
    bin_ = project / "bin"
    bin_.mkdir()
    if sys.platform == "win32":  # npx --no remotion render <comp> <out>
        (bin_ / "npx.cmd").write_text(f"@echo off\r\ncopy /y \"{half}\" \"%~5\" >nul\r\nexit /b 1\r\n", encoding="mbcs")
    else:
        (bin_ / "npx").write_text(f"#!/bin/sh\ncp '{half}' \"$5\"\nexit 1\n", encoding="utf-8")
        (bin_ / "npx").chmod(0o755)
    env = {"PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}
    for _ in range(2):
        r = run_script("codescene.py", "render", "edit/4821", "b01", "--remotion", rem, cwd=project, env=env, check=False)
        assert r.returncode != 0, r.stdout
    r = run_script("codescene.py", "ingest", "edit/4821", cwd=project)
    b = load_plan(e)["inserts"][0]
    assert b["status"] == "pending" and not b.get("file"), r.stdout
    assert any(f.read_bytes() == good for f in (e / "generated").iterdir())


# --- a narration cut by the version before ---------------------------------------------------------------------------

@needs_ffmpeg
def test_a_narration_cut_before_the_update_gets_its_words_corrected(project):
    # nothing the person changed: the words of the old version stayed "cached", with the mistake it could not correct
    from test_scenes_voice import voice_project
    e = voice_project(project)
    run_script("cut.py", "edit/v1", cwd=project)
    assert "cached" in run_script("cut.py", "edit/v1", cwd=project).stdout
    cap = read(e / "captions.json")
    before = {"sources", "transcripts", "cut", "fps", "speed", "level"}  # the marks that version wrote
    cap["voice"]["stamp"] = {k: v for k, v in cap["voice"]["stamp"].items() if k in before}
    write_json(e / "captions.json", cap)
    assert "cached" not in run_script("cut.py", "edit/v1", cwd=project).stdout
    assert "cached" in run_script("cut.py", "edit/v1", cwd=project).stdout


# --- a switch turned off in one video --------------------------------------------------------------------------------

def test_a_louder_tone_turned_off_by_hand_is_off_for_the_profile_too(project, monkeypatch):
    import reels_common as rc
    e = plan_project(project)
    seen = []
    real = rc.profile_settings
    monkeypatch.setattr(rc, "profile_settings", lambda prof, rules, doc, over=False: seen.append(over) or real(prof, rules, doc, over))
    prof = next(iter(rc.profiles_of(rc.load_defaults())[0]))
    write_json(e / "reel.json", {**read(e / "reel.json"), "profile": prof, "tone_override": "off"})
    assert rc.load_config(e)[0]["tone_override"] is False
    assert seen == [False]


# --- people under two inserts, frame by frame ------------------------------------------------------------------------

def test_a_fade_that_is_one_frame_late_does_not_join_two_covers():
    # the first one is on frames 90-121. The second starts on frame 116 and is opaque 7 frames later, on 123: on frame 122 the
    # people under it still show through
    from vp_defects import hidden_stretches
    a = {"id": "b01", "kind": "broll", "mode": "replace", "start": 3.0, "dur": 1.082}
    b = {"id": "b02", "kind": "broll", "mode": "replace", "start": 3.85, "dur": 3.0, "transition_in": "fade"}
    assert len(hidden_stretches([a, b], {}, {}, {})) == 2
    assert len(hidden_stretches([a, {**b, "start": 3.81}], {}, {}, {})) == 1  # on 114, opaque on 121: no gap


# --- the numbers of the defects after the update ---------------------------------------------------------------------

def test_a_number_from_before_is_not_given_to_one_of_several(project, monkeypatch):
    # the old file has seconds of the old cut only; after a re-cut two turned heads can be d01, and a guess would move the
    # insert that covers it to the wrong one
    e = plan_project(project)
    write_json(e / "captions.json", {"duration": 33.0, "segments": [], "words": []})
    write_json(e / "faces_defects.json", {"defects": [{"id": "d01", "kind": "turned", "start": 12.4, "end": 12.9, "words": ""}]})
    recut(e, (3, 33))
    got = measure(e, monkeypatch, turned=[(4.0, 4.6), (9.4, 9.9)])
    assert got == {"d02": ("turned", 4.0), "d03": ("turned", 9.4)}


# --- the music the brief chose ---------------------------------------------------------------------------------------

@needs_ffmpeg
def test_forgotten_music_stops_the_master_of_a_known_render_too(project):
    # no --edit and no --cover: whose render it is stands in render.json
    e = speech_reel(project, {"source": "own"})
    write_json(e / "render.json", {"out": str(project / "render.mp4")})
    r = run_script("master_audio.py", "render.mp4", "-o", "m.mp4", "--no-denoise", cwd=project, check=False)
    assert r.returncode == 1 and "no --music is given" in r.stdout and not (project / "m.mp4").exists(), r.stdout + r.stderr


# --- paid clips and orders -------------------------------------------------------------------------------------------

@pytest.fixture
def magnific(tr, monkeypatch):  # noqa: F811
    """-> (the provider, what was paid for, the bodies its downloads give)."""
    import stock
    asked, bodies = [], []
    monkeypatch.setattr(stock, "http_json", lambda url, **k: asked.append(url) or {"data": {"url": "https://cdn.test/a.mp4"}})
    monkeypatch.setattr(stock, "download", lambda url, dest, **k: dest.write_bytes(bodies.pop(0)))
    return next(x for x in stock.PROVIDERS if x.name == "magnific"), asked, bodies


CLIP = b"\x00\x00\x00\x18ftypmp42" + b"x" * 40


@pytest.mark.parametrize("body", [b"", b"Too many requests, try later"])
def test_an_empty_file_or_a_text_is_not_the_paid_clip(magnific, tmp_path, body):
    p, asked, bodies = magnific
    bodies += [body, CLIP]
    c = {"provider": "magnific", "id": "77"}
    with pytest.raises(RuntimeError, match="magnific-77.link"):
        p.fetch(c, tmp_path)
    assert p.fetch(c, tmp_path).read_bytes() == CLIP and len(asked) == 1


def test_a_page_kept_as_a_clip_by_the_version_before_is_named_and_nothing_is_paid(magnific, tmp_path):
    p, asked, _ = magnific
    (tmp_path / "magnific-77.mp4").write_bytes(b"<html>expired</html>")
    with pytest.raises(RuntimeError, match="magnific-77.mp4"):
        p.fetch({"provider": "magnific", "id": "77"}, tmp_path)
    assert not asked and (tmp_path / "magnific-77.mp4").exists()


def test_the_number_of_an_order_without_addresses_is_kept(paid, monkeypatch, capsys):  # noqa: F811
    # the service took the order and its answer lacks the addresses: the number is the only way to find what was paid
    gen_, plan, run = paid
    monkeypatch.setattr(gen_, "fal_http", lambda *a, **k: {"request_id": "req-4821"})
    run()
    jobs = [i["gen"]["job"] for i in read(plan)["inserts"]]
    said = capsys.readouterr()
    assert all(j["state"] == "unknown" and "req-4821" in json.dumps(j) for j in jobs), jobs
    assert "req-4821" in said.out + said.err


# --- subtitles over a cutaway ----------------------------------------------------------------------------------------

@needs_node
def test_subtitles_over_a_cutaway_do_not_take_the_scenes_color(tmp_path):
    # a cutaway is drawn over the scene: dark text made for the scene's light field did not read on the picture
    code = r"""
    const { styleLook } = await import(new URL("../brand.ts", process.argv[1]).href);
    const brand = { slug: "a", name: "A", colors: d, fonts: {}, logos: {}, looks: { marker: { field: "#F5F0E0" } } };
    const at = (inserts) => m.lightField({ scenes: [{ id: "c01", type: "stat", mode: "full", start: 1, dur: 2 }], inserts, words: [], brand,
      look: styleLook(brand, "marker"), bt: { loudness: "calm", overshoot: false, shake: false, sceneTone: "calm" }, scenesOnly: false, shots: [] }, 45, 30);
    const meme = (mode) => ({ id: "m01", kind: "meme", mode, start: 1, dur: 2 });
    out([[], [meme("cutaway")], [meme("popup")]].map((x) => at(x)?.bg ?? null));"""
    assert kit(tmp_path, "kit/scenes/SceneLayer.tsx", code, COLORS) == ["#F5F0E0", None, "#F5F0E0"]


# --- the release check -----------------------------------------------------------------------------------------------

def test_a_file_beside_the_plugins_is_read_for_private_terms(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_release_beside", CHECK)
    cr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cr)
    root = tmp_path / "repo"
    (root / "plugins" / "core").mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    for f in ("plugins/notes.md", "plugins/core/a.md"):  # the second is check_plugin's, not named twice
        (root / f).write_text("made for AcmeBrand", encoding="utf-8")
    monkeypatch.setattr(cr, "ROOT", root)
    cr.check_repo_terms(["AcmeBrand"])
    assert cr.errors == ["plugins/notes.md: private term 'AcmeBrand'"]


# --- the language of the numbers -------------------------------------------------------------------------------------

@needs_ffmpeg
def test_the_language_of_the_speech_reaches_the_subtitles(project):
    # "Pokemon" with its accent, a cafe, a resume: one such letter in an English reel turned 3.5 into 3,5 in every scene
    from conftest import make_video
    e = project / "edit" / "1"
    make_video(project / "m.mp4", w=180, h=320, dur=3.0)
    words = [{"text": t, "start": a, "end": a + 0.3, "type": "word"} for t, a in (("Pok\u00e9mon", 0.2), ("sales", 0.8))]
    for code, want in (("en", "en"), (None, None)):
        write_json(e / "transcripts" / "m.json", {**({"language_code": code} if code else {}), "words": words})
        write_json(e / "cut.json", {"sources": {"m": {"file": "m.mp4", "transcript": "transcripts/m.json"}}, "ranges": [{"start": 0.0, "end": 2.0}],
                                    "balance": False})
        run_script("cut.py", "edit/1", cwd=project)
        assert read(e / "captions.json").get("language") == want


@needs_node
def test_one_borrowed_letter_does_not_change_the_language_of_the_numbers(tmp_path):
    # without a transcript's language it is still guessed by the letters
    code = "const w = (t) => t.split(' ').map((text) => ({ text })); out(d.map(([t, language]) => m.numberLang([], { words: w(t), language })));"
    got = kit(tmp_path, "kit/series.ts", code, [["Pok\u00e9mon sales grew three times in one year", None], ["Pok\u00e9mon sales", "en"],
                                                ["Uros\u0142o szybko, a klienci s\u0105 zadowoleni", None]])
    assert got == ["en", "en", "ru"]


# --- a whole translation in another shape ----------------------------------------------------------------------------

def test_a_whole_answer_in_another_shape_is_not_called_cut_off(tr):  # noqa: F811
    rows = [{"id": "p1", "text": "Ja."}, {"id": "p2", "text": "Nein."}]
    assert tr.parse(json.dumps(rows), ["p1", "p2"]) == ({"p1": "Ja.", "p2": "Nein."}, [])
    assert "cut off" in tr.parse(json.dumps(rows)[:-12], ["p1", "p2"])[1][0]


# --- a variable font beside its regular cut --------------------------------------------------------------------------

def test_a_variable_font_is_not_left_out_for_its_regular_file():
    # both were "weight 400" by name: the variable file was skipped, and the headings were a smeared fake bold
    from brand import font_families
    fams = font_families(["f/Inter-Regular.ttf", "f/Inter-VariableFont_wght.ttf", "f/Inter-Bold.ttf", "f/Inter-Italic-VariableFont_wght.ttf"])
    assert "f/Inter-VariableFont_wght.ttf" in fams["Inter"]["files"] and fams["Inter"]["italic"] == ["f/Inter-Italic-VariableFont_wght.ttf"]
    assert font_families(["f/Inter[wght].ttf", "f/Inter-Regular.ttf"])["Inter"]["files"] == ["f/Inter[wght].ttf"]
