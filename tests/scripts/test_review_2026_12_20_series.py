"""The second part of the 2026-12-19 review (Codex: series of clips, brands, the mascot, settings, the kit): each test is
the case that went wrong for a person."""
import json
import re
from types import SimpleNamespace

import pytest

import longform as lf
from conftest import CORE, needs_ffmpeg, run_script, write_json
from test_longform import cards, check, series  # noqa: F401 (series is a fixture)
from test_mascot import mascot_project, voice_scenes_project
from test_plan import plan_project
from test_transcribe import STUBS


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


BOSS = {"from_words": "A weak candidate blames", "to_words": "and the boss.", "near": 30}
METHOD = {"from_words": "That is the whole method", "to_words": "works every time.", "near": 47}


def approve(project, *ids):
    check(project)
    run_script("longform.py", "mark", "edit/talk", *ids, "--as", "approved", cwd=project)


def extract(project, id_, *more, ok=True, env=None):
    return run_script("longform.py", "extract", "edit/talk", id_, *more, cwd=project, check=ok, env=env)


# --- a series of clips ---------------------------------------------------------------------------------------------------

@needs_ffmpeg
def test_two_clips_with_one_folder_name_do_not_replace_each_other(series):
    project, _, _ = series
    cards(project, [{"id": "a", "parts": [BOSS]}, {"id": "A", "parts": [METHOD]}])
    approve(project, "a", "A")
    extract(project, "a")
    frag = project / "edit" / "talk-a" / "src" / "talk-aa.mp4"
    before = frag.read_bytes()
    r = extract(project, "A", ok=False)
    assert r.returncode != 0 and "card a of the series talk" in r.stderr, r.stdout + r.stderr
    assert frag.read_bytes() == before
    extract(project, "a")  # its own clip again
    # another series whose name and card join into the same folder name
    write_json(project / "edit" / "talk-a" / "longform.json", {"clips": {"x": {"folder": "edit/talk-b"}}})
    cards(project, [{"id": "b", "parts": [BOSS]}])
    approve(project, "b")
    r = extract(project, "b", ok=False)
    assert r.returncode != 0 and "series talk-a" in r.stderr


def a_stream(words, dur=60.0):
    s = {"words": [{"text": t, "start": a, "end": b, "speaker": None} for t, a, b in words], "punct": True, "kind": "cues"}
    s["terms"] = [(t, i) for i, w in enumerate(s["words"]) for t in lf.terms_of(w["text"])]
    return s


TALK = a_stream([(w, 8 + k * 0.5, 8.4 + k * 0.5) for k, w in enumerate("we met Robert there and he said a fine long thing".split())])


def test_a_short_excluded_name_stops_the_card():
    card = {"id": "1", "parts": [{"start": 8, "end": 13.4}]}
    errs = lambda *x: [m for m in lf.check_card(TALK, card, [card], [{"start": a, "end": b} for a, b in x], (3, 60), 60.0)[1] if "excluded" in m]  # noqa: E731
    assert errs((9.0, 9.2))
    assert not errs((13.4, 20.0)) and not errs((0.0, 8.0))  # side by side: none of it is inside


def test_words_after_the_recordings_end_are_outside_it():
    card = {"from_words": "he said a fine", "to_words": "long thing"}
    assert lf.resolve_part(TALK, card, 60.0)[1] == []
    assert any("outside the recording" in m for m in lf.resolve_part(TALK, {"from_words": "we met Robert there", "to_words": "long thing"}, 10.0)[1])


@needs_ffmpeg
def test_a_clip_at_the_recordings_end_is_cut_without_a_fix(series):
    project, _, words = series
    doc = read(project / "edit" / "talk" / "transcripts" / "talk.json")
    doc["words"][-1]["end"] = 50.0  # the last word runs to the last frame
    write_json(project / "edit" / "talk" / "transcripts" / "talk.json", doc)
    cards(project, [{"id": "01", "parts": [METHOD]}])
    approve(project, "01")
    extract(project, "01", "--pad", "0")
    run_script("cut.py", "edit/talk-01", "--dry-run", cwd=project)


def test_the_same_word_of_two_people_stays_two_lines():
    cue = lambda a, b, *lines: {"start": a, "end": b, "lines": list(lines)}  # noqa: E731
    got = lf.cues_from([cue(0, 1, "Anna: Yes."), cue(1, 2, "Ben: Yes."), cue(10, 11, "Yes.")])
    assert [(c["start"], c["end"], c["speaker"]) for c in got] == [(0, 1, "Anna"), (1, 2, "Ben"), (10, 11, "Ben")]
    got = lf.cues_from([cue(0, 1, "Hello there."), cue(1, 9, "[Music]")])
    assert [(c["start"], c["end"]) for c in got] == [(0, 1)] and "music" in got[0]["tags"]


@needs_ffmpeg
def test_a_clip_from_subtitles_keeps_its_speakers_and_follows_the_model_asked_for(series):
    project, _, _ = series
    e = project / "edit" / "talk"
    (e / "transcripts" / "talk.json").unlink()
    (project / "talk.srt").write_text("1\n00:00:10,000 --> 00:00:11,000\nAnna: Hello there my friend\n\n"
                                      "2\n00:00:11,000 --> 00:00:14,000\nBen: big world of hiring people\n", encoding="utf-8")
    run_script("longform.py", "import", "edit/talk", "talk.srt", cwd=project)
    cards(project, [{"id": "01", "parts": [{"start": 10, "end": 14}]}])
    approve(project, "01")
    r = extract(project, "01", "--pad", "0", env=STUBS)
    f = project / "edit" / "talk-01" / "transcripts" / "talk-01a.json"
    assert [w.get("speaker") for w in read(f)["words"]] == ["Anna", "Ben", "Ben"], r.stdout  # 0.5-0.9, 1.0-2.4, 2.5-2.9
    assert read(f)["model"].startswith("faster-whisper medium")
    r = extract(project, "01", "--pad", "0", env=STUBS)
    assert "cached" in r.stdout
    extract(project, "01", "--pad", "0", "--model", "large-v3", "--language", "de", env=STUBS)
    assert read(f)["model"].startswith("faster-whisper large-v3") and read(f)["language_code"] == "de"


@needs_ffmpeg
def test_project_md_follows_the_card_and_keeps_the_decisions(series):
    project, _, _ = series
    cards(project, [{"id": "01", "title": "Method", "hook": "the old hook", "parts": [BOSS]}])
    approve(project, "01")
    extract(project, "01")
    pm = project / "edit" / "talk-01" / "project.md"
    pm.write_text(pm.read_text(encoding="utf-8") + "\n- no music, the client said so\n", encoding="utf-8")
    cards(project, [{"id": "01", "title": "Method", "hook": "the new hook", "parts": [METHOD]}])
    approve(project, "01")
    extract(project, "01")
    text = pm.read_text(encoding="utf-8")
    assert "the new hook" in text and "the old hook" not in text and "no music, the client said so" in text
    assert text.count("piece a") == 1 and text.startswith("# Method")


@needs_ffmpeg
def test_status_names_files_that_are_gone(series):
    project, _, _ = series
    cards(project, [{"id": "01", "parts": [BOSS]}])
    approve(project, "01")
    extract(project, "01")
    ce = project / "edit" / "talk-01"
    (ce / "final.mp4").write_bytes(b"x")
    write_json(ce / "reelkit-props.json", {})
    out = project / "out.mp4"
    write_json(ce / "render.json", {"ok": True, "out": str(out)})
    assert dict(lf.stage(ce, project))["render"] == "ok, but its file is gone"
    out.write_bytes(b"x")
    assert dict(lf.stage(ce, project))["render"] == "ok"
    (ce / "src" / "talk-01a.mp4").unlink()
    assert "extracted GONE" in run_script("longform.py", "status", "edit/talk", cwd=project).stdout


@needs_ffmpeg
def test_checking_a_card_that_is_not_there_fails(series):
    project, _, _ = series
    cards(project, [{"id": "03", "parts": [BOSS]}])
    r = check(project, "--clip", "3", ok=False)
    assert r.returncode != 0 and "no card 3" in r.stderr and "03" in r.stderr


def test_a_corrected_side_wins_whatever_the_case_of_the_name():
    sides = lf.with_sides({"guest": "left"}, {"Guest": "right"})
    assert lf.group_of("GUEST", [{}, {}], sides) == 1


def test_no_flash_of_a_shot_before_a_change_of_piece():
    c = lambda t, source=False: {"t": t, "kind": "join" if source else "pause", "score": 2.0, "change": False, "source": source}  # noqa: E731
    assert [x["t"] for x in lf.plan_cuts([c(3.4), c(3.6, True)], [], lambda w: None, 6.0)] == [3.6]
    assert [x["t"] for x in lf.plan_cuts([c(2.0), c(3.6, True)], [], lambda w: None, 6.0)] == [2.0, 3.6]


@needs_ffmpeg
def test_a_new_outline_keeps_the_persons_notes(series):
    project, _, _ = series
    od = project / "edit" / "talk" / "outline"
    od.mkdir()
    (od / "part-notes.md").write_text("mine", encoding="utf-8")
    (od / "part-07.md").write_text("an old part", encoding="utf-8")
    run_script("longform.py", "outline", "edit/talk", "--chunk", "60", cwd=project)
    assert (od / "part-notes.md").read_text(encoding="utf-8") == "mine" and not (od / "part-07.md").exists()


# --- brands and the mascot ------------------------------------------------------------------------------------------------

def test_the_mascot_registry_keeps_what_the_person_wrote(project):
    import brand
    rem = project / "reels"
    reg = rem / "src" / "gen" / "mascots.ts"
    reg.parent.mkdir(parents=True)
    own = ('import type { MascotModule } from "../kit/mascot/types";\nimport { Fox } from "../mascot/fox";\n// my own note\n\n'
           'export const helper = () => 1;\n\nexport const MASCOTS: Record<string, MascotModule> = {\n  fox: Fox,\n};\n')
    reg.write_text(own, encoding="utf-8")
    brand.register_mascot(rem, "acme", "src/mascot/Sprout.tsx")
    text = reg.read_text(encoding="utf-8")
    assert all(line in text for line in own.splitlines()) and '"acme": { box: M_acme.box' in text
    assert text.index("import * as M_acme") < text.index("export const MASCOTS")
    brand.register_mascot(rem, "acme", "src/mascot/Other.tsx")
    assert reg.read_text(encoding="utf-8").count("M_acme from") == 1 and "Sprout" not in reg.read_text(encoding="utf-8")
    brand.register_mascot(rem, "acme", None)
    assert reg.read_text(encoding="utf-8").split() == own.split()
    brand.register_mascot(rem, "fox", "src/mascot/Fox2.tsx")  # an entry written by hand is not doubled
    assert reg.read_text(encoding="utf-8").split() == own.split()


@needs_ffmpeg
@pytest.mark.parametrize("gone", ["off", "deleted"])
def test_a_removed_mascot_leaves_no_import_behind(project, gone):
    e, rem = mascot_project(project)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    reg = rem / "src" / "gen" / "mascots.ts"
    assert "M_acme" in reg.read_text(encoding="utf-8")
    if gone == "off":
        run_script("brand.py", "mascot", "acme", "--off", cwd=project)
    else:
        (rem / "src" / "mascot" / "Sprout.tsx").unlink()
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    assert "acme" not in reg.read_text(encoding="utf-8") and "export const MASCOTS" in reg.read_text(encoding="utf-8")


@needs_ffmpeg
def test_a_longer_narration_does_not_leave_the_mascot_silent(project):
    from mascot_plan import props_of
    from test_mascot import tone
    from vp_core import current_settings, load_plan
    e, rem = voice_scenes_project(project)
    tone(e / "voice.wav", [(0.2, 0.9)], 1.0)
    run_script("mascot.py", "mouth", "edit/4821", cwd=project)
    run_script("mascot.py", "plan", "edit/4821", "--from", "3.0", cwd=project)
    tone(e / "voice.wav", [(0.2, 25.0)], 30.0)  # cut again, longer: the old mouth ends before the mascot comes
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    plan = load_plan(e)
    s, _, doc, bdir, brand = current_settings(e, plan)
    got, why = props_of(e, plan, s, doc, brand, bdir, read(rem / "src" / "brands" / "acme.json"), 30, rem)
    assert got is None and "mascot.py mouth" in why


def test_a_redrawn_atlas_with_the_same_rig_is_staged_again(project):
    from mascot_plan import atlas_rig
    d, rem = project / "brands" / "acme", project / "rem"
    for base, body in ((d / "assets" / "mascot", b"blue"), (rem / "public" / "brands" / "acme" / "mascot", b"red!")):
        write_json(base / "rig.json", {"atlas": "atlas.png", "box": [1, 1]})
        (base / "atlas.png").write_bytes(body)
    brand = {"slug": "acme", "mascot": {"kind": "atlas", "rig": "assets/mascot/rig.json"}}
    staged = {"rig": "brands/acme/mascot/rig.json", "atlas": "brands/acme/mascot/atlas.png"}
    rig, why = atlas_rig(brand, d, staged, rem)
    assert rig is None and "brand.py stage" in why
    (rem / "public" / staged["atlas"]).write_bytes(b"blue")
    assert atlas_rig(brand, d, staged, rem)[1] is None


def staged_brand(project, doc, files):
    d = project / "brands" / "acme"
    write_json(d / "brand.json", {"name": "Acme", "slug": "acme", "schema": 2, "colors": {"primary": "#0B3D2E", "accent": "#F2C14E"}, **doc})
    for name, body in files.items():
        (d / name).parent.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(body)
    rem = project / "rem"
    (rem / "src").mkdir(parents=True, exist_ok=True)
    r = run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project, check=False)
    f = rem / "src" / "brands" / "acme.json"
    return r, rem / "public", read(f) if f.is_file() else None


def test_two_brand_files_of_one_name_are_both_staged(project):
    r, pub, out = staged_brand(project, {"logos": {"main": "dark/logo.png", "light": "light/logo.png"}},
                               {"dark/logo.png": b"dark", "light/logo.png": b"light"})
    assert [(pub / out["logos"][k]).read_bytes() for k in ("main", "light")] == [b"dark", b"light"], r.stdout + r.stderr


def test_a_styles_own_local_font_is_staged(project):
    font = {"family": "Headline", "source": "local", "files": ["assets/Headline-Bold.ttf"]}
    r, pub, out = staged_brand(project, {"looks": {"marker": {"mark": "#FFFFFF", "heading": font}}}, {"assets/Headline-Bold.ttf": b"a font"})
    got = out["looks"]["marker"]
    assert (pub / got["heading"]["files"][0]).read_bytes() == b"a font" and got["mark"] == "#FFFFFF"


def test_an_atlas_of_a_foreign_brand_takes_no_file_of_the_computer(project):
    (project / "private.png").write_bytes(b"a secret")
    rig = {"atlas": "../../../../private.png", "box": [1, 1], "anchor": [0, 0], "poses": {"neutral": {}}}
    r, pub, _ = staged_brand(project, {"mascot": {"kind": "atlas", "rig": "assets/mascot/rig.json"}},
                             {"assets/mascot/rig.json": json.dumps(rig).encode()})
    assert r.returncode != 0 and "is outside" in r.stderr and not list(pub.rglob("private.png"))


# --- settings -------------------------------------------------------------------------------------------------------------

def test_a_preset_with_subtitles_below_names_the_window_to_set(project):
    plan_project(project)
    run_script("reelcfg.py", "save", "edit/4821", "--set", "format=framed", "window=[25,641,1030,579]", "subtitles_at=below", cwd=project)
    run_script("reelcfg.py", "preset", "save", "talks", "--from", "edit/4821", cwd=project)
    r = run_script("reelcfg.py", "preset", "use", "talks", "edit/4822", cwd=project)
    assert "window" in r.stderr and "reelcfg.py save edit/4822 --set window=" in r.stderr


def test_going_past_the_brand_tone_is_never_a_default(project):
    from reels_common import effective, load_config
    e = plan_project(project)
    b = project / "brands" / "acme" / "brand.json"
    write_json(b, {**read(b), "tone": {"preset": "premium", "overrides": {}}})
    write_json(project / "reel-defaults.json", {"settings": {"tone_override": True, "use_memes": True}})
    s = load_config(e, project=project)[0]
    assert not s.get("tone_override") and not effective(s)[0]["memes"]
    write_json(e / "reel.json", {"brand": "acme", "tone_override": True})  # this video, on request
    assert load_config(e, project=project)[0]["tone_override"] is True
    r = run_script("reelcfg.py", "defaults", "--set", "tone_override=true", cwd=project, check=False)
    assert r.returncode != 0 and "one video" in r.stderr


def test_a_switch_of_an_absent_add_on_is_saved_as_a_switch():
    from reels_common import parse_sets
    assert parse_sets(["use_online_footage=off", "generate_now=no", "use_online_memes=yes"]) == {
        "use_online_footage": False, "generate_now": False, "use_online_memes": True}


def test_names_made_of_digits_stay_text(project):
    from reels_common import load_config, parse_sets
    assert parse_sets(["brand=123", "label=2026", "subtitles_shade=0.4"]) == {"brand": "123", "label": "2026", "subtitles_shade": 0.4}
    write_json(project / "brands" / "123" / "brand.json", {"name": "123", "slug": "123", "schema": 2})
    write_json(project / "edit" / "a" / "reel.json", {"brand": 123})  # written by hand
    assert load_config(project / "edit" / "a", project=project)[4]["name"] == "123"


def test_short_forbidden_words_are_found():
    from reels_common import forbidden_hits
    brand = {"forbidden_imagery_en": ["gun", "AI", "red flag", "globe"]}
    assert forbidden_hits(brand, "a man with a gun, an AI robot, a red flag and globes") == ["gun", "AI", "red flag", "globe"]
    assert forbidden_hits(brand, "a gum, an air balloon, a red car") == []


def test_the_mascot_counts_in_the_kits_frames(project, capsys):
    import reels_common as rc
    write_json(project / "reel-defaults.json", {"scenes": {"fps": 60}})
    kit = int(re.search(r"KIT_FPS = (\d+)", (CORE.parent / "assets" / "remotion-kit" / "ReelKit.tsx").read_text(encoding="utf-8")).group(1))
    assert rc.load_defaults(project)["scenes"]["fps"] == kit == rc.load_config(None, project=project)[2]["scenes"]["fps"]


# --- the kit --------------------------------------------------------------------------------------------------------------

def test_a_kit_without_its_registry_is_not_fine(project, monkeypatch):
    import doctor
    run_script("kit.py", "new", "reels", cwd=project)
    rem = project / "reels"
    assert run_script("kit.py", "check", "--remotion", rem, cwd=project, check=False).returncode == 0
    (rem / "src" / "gen" / "mascots.ts").unlink()
    r = run_script("kit.py", "check", "--remotion", rem, cwd=project, check=False)
    assert r.returncode == 1 and "missing: src/gen/mascots.ts" in r.stdout
    seen = {}
    monkeypatch.setattr(doctor, "add", lambda name, level, ok, found="", fix="": seen.update({name: (bool(ok), found)}))
    doctor.check_node(rem)
    ok, found = seen["ReelKit in the project"]
    assert not ok and "src/gen/mascots.ts" in found


def test_a_floating_remotion_package_is_named(project, monkeypatch):
    import doctor
    write_json(project / "r" / "package.json", {"dependencies": {"remotion": "4.0.300", "@remotion/cli": "^4.0.300"}})
    seen = {}
    monkeypatch.setattr(doctor, "add", lambda name, level, ok, found="", fix="": seen.update({name: (bool(ok), found)}))
    doctor.check_node(project / "r")
    assert seen["@remotion packages = remotion version"] == (False, "@remotion/cli ^4.0.300")


def test_a_starter_project_that_stopped_half_way_is_finished_by_the_same_command(project, monkeypatch):
    import kit
    real, left = kit.put, [4]

    def full_disk(*a):
        left[0] -= 1
        if left[0] < 0:
            raise OSError("no space left on device")
        return real(*a)
    monkeypatch.setattr(kit, "put", full_disk)
    a = SimpleNamespace(dir=str(project / "reels"), name=None)
    with pytest.raises(OSError):
        kit.cmd_new(a)
    monkeypatch.setattr(kit, "put", real)
    kit.cmd_new(a)
    assert (project / "reels" / "src" / "index.ts").is_file() and (project / "reels" / "src" / "ReelKit.tsx").is_file()
    assert not (project / "reels" / ".kit-new").exists()
    with pytest.raises(SystemExit):  # a finished one is the person's
        kit.cmd_new(a)
