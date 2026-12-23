"""The 2026-12-23 review, the plan and the brand: what the plan's check lets through is what the render draws and can draw, a plan or a
brand from another person writes and copies nothing past its place, and a command that cannot be right changes nothing."""
import json
import os
import re
import sys
from pathlib import Path

import pytest

from conftest import CORE, make_video, needs_ffmpeg, needs_pillow, run_script, write_json
from test_codescene import generated_plan
from test_mascot import COMPONENT, mascot_project
from test_plan import load_plan, plan_project
from test_review_2026_12_23 import read, talk

KIT = CORE.parent / "assets" / "remotion-kit"


def vp(project, *args):
    r = run_script("visual_plan.py", *args, cwd=project, check=False)
    return r.returncode, r.stdout + r.stderr


def says(out):
    assert "Traceback" not in out, out
    return out


def scene(project, type_, *more, mode="full", at="12.0", dur="4.0", e="edit/4821"):
    return vp(project, "add", e, "--kind", "scene", "--type", type_, "--mode", mode, "--at", at, "--dur", dur, "--what", "what is seen",
              "--why", "the reason for it", "--source", "client", *more)


def remotion(project, name="rem", kit=True):
    """A Remotion project as `kit.py new` leaves it, without node_modules."""
    rem = project / name
    (rem / "src" / "kit").mkdir(parents=True)
    write_json(rem / "package.json", {"name": "rem"})
    if kit:
        (rem / "src" / "kit" / "brand.ts").write_bytes((KIT / "kit" / "brand.ts").read_bytes())
    return rem


def stage(project, rem, *more):
    return vp(project, "stage", "edit/4821", "--remotion", rem, "--props", project / "edit" / "4821" / "reelkit-props.json", *more)


def brand(project, **more):
    f = project / "brands" / "acme" / "brand.json"
    write_json(f, {**read(f), "colors": {"primary": "#0B3D2E", "accent": "#F2C14E", "light": "#FFFFFF", "text_on_primary": "#FFFFFF",
                                         "text_on_accent": "#0B3D2E"}, **more})
    return f


# --- a name from the plan becomes a file and code -------------------------------------------------------------------

@pytest.mark.parametrize("name", ["../../outside", "X&ver>pwned.txt&rem", "X\";evil();//", "Сцена", "a b", "", 7])
@pytest.mark.parametrize("cmd", ["scaffold", "render", "manifest"])
def test_a_component_name_that_is_no_name_is_refused_before_anything_is_written(project, name, cmd):
    # a plan of another person: the name went into a path, into TypeScript and into the command of the render
    e, code_id, _ = generated_plan(project)
    rem = remotion(project)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    p = load_plan(e)
    p["inserts"][0]["gen"]["remotion"] = {"component": name}
    write_json(e / "visual_plan.json", p)
    before = sorted(f.relative_to(project) for f in project.rglob("*"))
    args = [cmd, "edit/4821"] + ([] if cmd == "manifest" else [code_id, "--remotion", rem])
    r = run_script("codescene.py", *args, cwd=project, check=False)
    assert r.returncode != 0 and "gen.remotion.component" in says(r.stderr), r.stdout + r.stderr
    assert load_plan(e) == p and sorted(f.relative_to(project) for f in project.rglob("*")) == before


def scaffold(project, registry=None):
    e, code_id, _ = generated_plan(project)
    rem = remotion(project)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    reg = rem / "src" / "gen" / "registry.ts"
    if registry is not None:
        reg.parent.mkdir()
        reg.write_text(registry, encoding="utf-8")
    r = run_script("codescene.py", "scaffold", "edit/4821", code_id, "--remotion", rem, cwd=project, check=False)
    return e, rem, reg, r


HEAD = "export type GenEntry = { id: string; component: React.FC; durationInFrames: number };\n\n"
PRETTIER = {
    "single quotes": "import React from 'react';\n\n" + HEAD + "export const GEN: GenEntry[] = [];\n",
    "no semicolons": "import React from \"react\"\nimport {\n  GenOld,\n  DURATION as D_GenOld,\n} from \"./GenOld\"\n\n" + HEAD
                     + "export const GEN: GenEntry[] = [\n  { id: \"GenOld\", component: GenOld, durationInFrames: D_GenOld }\n]\n",
    "one line": 'import type React from "react";\n' + HEAD + 'export const GEN: GenEntry[] = [{ id: "GenOld", component: GenOld, durationInFrames: 60 }];\n',
}


def registered(text):
    """The ids the list holds and the files the code imports, read as TypeScript reads them: by structure, not by layout."""
    body = text[text.index("export const GEN"):]
    assert body.count("{") == body.count("}") and body.count("[") == body.count("]"), text
    assert not re.search(r"\}\s*\{", body), text  # two entries with no comma between them
    return re.findall(r"id:\s*[\"'](\w+)", body), re.findall(r"from\s+[\"']\./(\w+)", text)


@pytest.mark.parametrize("layout", PRETTIER)
def test_a_scene_goes_into_a_registry_a_formatter_has_rewritten(project, layout):
    # it said "composition in registry.ts" and the file had not changed
    e, rem, reg, r = scaffold(project, PRETTIER[layout])
    assert r.returncode == 0, r.stdout + r.stderr
    comp = load_plan(e)["inserts"][0]["gen"]["remotion"]["component"]
    ids, files = registered(reg.read_text(encoding="utf-8"))
    assert comp in ids and comp in files and ("GenOld" in ids) == ("GenOld" in PRETTIER[layout]), reg.read_text(encoding="utf-8")
    was = reg.read_text(encoding="utf-8")
    run_script("codescene.py", "scaffold", "edit/4821", "b01", "--remotion", rem, cwd=project)
    assert reg.read_text(encoding="utf-8") == was  # once


def test_a_registry_without_its_list_is_an_error_not_a_success(project):
    mine = "import React from \"react\";\nexport const SCENES = [];\n"
    e, rem, reg, r = scaffold(project, mine)
    assert r.returncode != 0 and "export const GEN" in says(r.stderr)
    assert reg.read_text(encoding="utf-8") == mine and not list((rem / "src" / "gen").glob("*.tsx"))
    assert "remotion" not in load_plan(e)["inserts"][0]["gen"]


# --- a mistyped id --------------------------------------------------------------------------------------------------

def test_a_code_scene_command_leaves_other_inserts_alone(project):
    e, code_id, model_id = generated_plan(project)
    assert scene(project, "contrast", "--lines", "Before", "After", mode="full")[0] == 0
    p = load_plan(e)
    ready = next(i for i in p["inserts"] if i["id"] == code_id)
    ready.update(source="project", status="ready", file="inserts/b01.mp4")
    clip = e / "generated" / f"{model_id}.mp4"
    clip.parent.mkdir(exist_ok=True)
    clip.write_bytes(b"a paid clip")
    write_json(e / "visual_plan.json", p)
    rem = remotion(project)
    for iid in (code_id, "c01", model_id):
        r = run_script("codescene.py", "render", "edit/4821", iid, "--remotion", rem, cwd=project, check=False)
        assert r.returncode != 0 and "nothing was changed" in says(r.stderr), r.stdout + r.stderr
        assert load_plan(e) == p and clip.read_bytes() == b"a paid clip"


def test_a_scene_left_pending_is_named(project):
    # an older version could leave a designed scene so, and the check said 0 errors with no word that the scene is not in the video
    e = talk(project)
    scene(project, "contrast", "--lines", "Before", "After")
    p = load_plan(e)
    p["inserts"][0]["status"] = "pending"
    write_json(e / "visual_plan.json", p)
    assert "c01: pending" in vp(project, "validate", "edit/4821")[1]


def test_a_renamed_insert_does_not_stop_the_next_one(project):
    e = talk(project)
    args = ("add", "edit/4821", "--kind", "broll", "--dur", "1.0", "--what", "w", "--why", "the reason")
    assert vp(project, *args, "--at", "2.0")[0] == 0
    p = load_plan(e)
    p["inserts"][0]["id"] = "b01a"
    write_json(e / "visual_plan.json", p)
    code, out = vp(project, *args, "--at", "8.0")
    assert code == 0, out
    assert sorted(i["id"] for i in load_plan(e)["inserts"]) == ["b01", "b01a"]


# --- texts the kit draws --------------------------------------------------------------------------------------------

def test_numbers_given_for_texts_reach_the_kit_as_text(project):
    # a list of years: the check said "ready", and the kit called .split() on the number
    e = talk(project)
    (e / "final.mp4").write_bytes(b"a rough cut")
    brand(project)
    rem = remotion(project)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    code, out = scene(project, "list", "--items-json", '[{"text": 2019, "at": "12.5"}, {"text": 2020.5, "at": "14.0"}]', dur="5.0")
    assert code == 0, out
    p = load_plan(e)  # and the same put into the plan by hand
    p["inserts"][0]["text"] = {"lines": [2024], "label": 7, "accent": None}
    p["inserts"][0]["items"][0]["text"] = 2019
    write_json(e / "visual_plan.json", p)
    code, out = stage(project, rem)
    assert code == 0, out
    props = read(e / "reelkit-props.json")
    sc = props["scenes"][0]
    assert [x["text"] for x in sc["items"]] == ["2019", "2020.5"] and sc["text"]["lines"] == ["2024"] and sc["text"]["label"] == "7"
    from passport import stale_parts
    assert stale_parts(e, e / "reelkit-props.json") == []  # the plan on the disk is the one it was staged from


@pytest.mark.parametrize("change,field", [({"text": {"lines": "Before After"}}, "text.lines"), ({"text": {"lines": ["Before", None]}}, "text.lines"),
                                          ({"text": {"lines": ["Before", {"a": 1}]}}, "text.lines[1]"), ({"text": {"lines": ["A", "B"], "label": True}}, "text.label"),
                                          ({"interaction": {"kind": "type", "text": ["12"]}}, "interaction.text"),
                                          ({"items": [{"text": {"a": 1}, "t": 13}]}, "items[0].text")])
def test_a_text_that_is_no_text_is_refused_with_its_field(project, change, field):
    e = talk(project)
    scene(project, "contrast", "--lines", "Before", "After")
    p = load_plan(e)
    p["inserts"][0].update(change)
    write_json(e / "visual_plan.json", p)
    for cmd in (["validate", "edit/4821"], ["md", "edit/4821"]):
        code, out = vp(project, *cmd)
        assert code != 0 and "c01" in says(out) and field in out, out


def chat(project, *more):
    return scene(project, "chat", "--items-json", '[{"text": "Hello", "from": "them", "at": "12.6"}, {"text": "Hi", "from": "me", "at": "14.0"}]', *more, dur="5.0")


def test_what_a_scene_does_not_draw_is_refused(project):
    # the person approved "[REAL CHAT] Anna / online / a third line", and the video had two of the four
    e = talk(project)
    chat(project, "--lines", "Anna", "online")
    code, out = vp(project, "validate", "edit/4821")
    assert not re.search(r"error: c01: (chat|items)", out), out
    for change in ({"lines": ["Anna", "online", "a third line"]}, {"lines": ["Anna"], "label": "REAL CHAT"}):
        p = load_plan(e)
        p["inserts"][0]["text"] = change
        write_json(e / "visual_plan.json", p)
        code, out = vp(project, "validate", "edit/4821")
        assert code != 0 and "c01: chat: the kit draws text.lines = [name, status]" in out, out
    vp(project, "remove", "edit/4821", "c01")
    scene(project, "slogan", "--lines", "Hire", "slowly", "--items-json", '[{"text": "a point", "at": "13.0"}]')
    code, out = vp(project, "validate", "edit/4821")
    assert code != 0 and "items: the kit draws none in slogan" in out, out


# --- the file a scene shows -----------------------------------------------------------------------------------------

@needs_ffmpeg
@needs_pillow
def test_a_screen_the_kit_cannot_show_is_found_by_the_check(project):
    from PIL import Image
    e = talk(project)
    ins = e / "inserts"
    ins.mkdir(exist_ok=True)
    Image.effect_noise((600, 1200), 90).convert("RGB").save(ins / "ok.png")
    whole = (ins / "ok.png").read_bytes()
    (ins / "cut.png").write_bytes(whole[:len(whole) // 200])  # a download that broke off
    (ins / "empty.png").write_bytes(b"")
    (ins / "page.pdf").write_bytes(b"%PDF-1.4")
    make_video(ins / "short.mp4", 360, 640, 2.0, audio=False)
    make_video(ins / "long.mp4", 360, 640, 6.0, audio=False)
    scene(project, "ui", "--media", "inserts/ok.png", "--interaction-json", '{"kind": "tap", "target": [0.5, 0.5]}')
    wants = {("ok.png", "image"): None, ("long.mp4", "video"): None, ("cut.png", "image"): "does not open", ("empty.png", "image"): "does not open",
             ("page.pdf", "image"): "no picture or video", ("short.mp4", "video"): "the recording is 2.00 s, the scene 4.0 s",
             ("long.mp4", "image"): "the file is a video", ("ok.png", "video"): "the file is a picture"}
    for (name, kind), why in wants.items():
        p = load_plan(e)
        p["inserts"][0]["media"] = {"file": f"inserts/{name}", "kind": kind}
        write_json(e / "visual_plan.json", p)
        out = says(vp(project, "validate", "edit/4821")[1])
        assert (f"media inserts/{name}: " in out) == bool(why) and (why or "") in out, (name, kind, out)


def test_three_files_of_one_name_stay_three(tmp_path):
    # the name given to the third file was already the second file's own, and one picture stood in two scenes
    from vp_scenes import public_copy
    e, pub, taken = tmp_path / "e", tmp_path / "pub", {}
    names = {}
    for id_, src in (("c01", "a/screen.png"), ("c02", "b/C03-Screen.png"), ("c03", "c/screen.png"), ("c03", "c/screen.png")):
        f = e / src
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(src.encode())
        names[src] = public_copy(e, f, pub, taken, id_)
    assert len({n.lower() for n in names.values()}) == 3
    assert {src: (pub / n).read_bytes().decode() for src, n in names.items()} == {src: src for src in names}


# --- a zone, a camera, a brand ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("args", [("9", "3", "60,400,500,420"), ("3", "3", "60,400,500,420"), ("3", "9", "60,400,5000,420"), ("3", "9", "60,400,0,420"),
                                  ("3", "9", "-10,400,500,420"), ("-1", "9", "60,400,500,420")])
def test_a_zone_that_protects_nothing_is_refused(project, args):
    e = talk(project)
    a, b, box = args
    code, out = vp(project, "keep-clear", "edit/4821", f"--from={a}", f"--to={b}", f"--box={box}", "--what", "a card")
    assert code != 0 and "keep-clear: --" in says(out) and not load_plan(e).get("keep_clear"), out


def test_a_presenters_figure_may_stand_partly_outside(project):  # matte.py place prints such a box itself
    e = talk(project)
    code, out = vp(project, "keep-clear", "edit/4821", "--from=3", "--to=9", "--box=-120,900,800,1200", "--what", "presenter", "--matte", "host")
    assert code == 0 and load_plan(e)["keep_clear"][0]["box"] == [-120, 900, 800, 1200], out


@pytest.mark.parametrize("doc,why", [([{"at": 0, "z": 1.1}], '{"shots": ['), ({"shots": ["0"]}, '{"shots": ['), ({"shots": [{"at": 0, "z": "close"}]}, "shot 0: z 'close'"),
                                     ({"shots": [{"at": 0, "z": 1.1, "cx": None}]}, "shot 0: cx None")])
def test_a_mistake_in_the_camera_file_is_named(project, doc, why):
    e = talk(project)
    brand(project)
    rem = remotion(project)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    make = e / "final.mp4"
    make.write_bytes(b"a rough cut")
    write_json(e / "camera.json", doc)
    code, out = stage(project, rem)
    assert code != 0 and "camera.json" in says(out) and why in out, out


def test_a_short_colour_is_a_colour_everywhere(project):
    talk(project)
    f = brand(project)
    r = run_script("brand.py", "change", "acme", "colors.accent=#fa0", 'colors.speakers=["#FFF", "f7f9fb"]', 'colors.extra={"ink": "#111"}', cwd=project)
    c = read(f)["colors"]
    assert (c["accent"], c["speakers"], c["extra"]) == ("#FFAA00", ["#FFFFFF", "#F7F9FB"], {"ink": "#111111"}), r.stdout
    was = f.read_bytes()
    for bad in ("colors.accent=red", "colors.accent=#12345", 'colors.speakers=["#FFF", 7]'):
        r = run_script("brand.py", "change", "acme", bad, cwd=project, check=False)
        assert r.returncode != 0 and "not a color" in says(r.stderr) and f.read_bytes() == was
    write_json(f, {**read(f), "colors": {**c, "accent": "#FFF"}})  # by hand
    run_script("brand.py", "show", "acme", cwd=project)
    says(vp(project, "validate", "edit/4821")[1])


@pytest.mark.parametrize("where", ["logos", "fonts", "looks"])
@pytest.mark.parametrize("how", ["absolute", "parent", "kind"])
def test_a_brand_from_elsewhere_cannot_publish_other_files(project, tmp_path, where, how):
    outside = tmp_path / "private"
    outside.mkdir()
    ext = "png" if where == "logos" else "ttf"
    secret = outside / ("notes.txt" if how == "kind" else f"family.{ext}")
    secret.write_bytes(b"private")
    if how == "kind":  # inside the project, and no logo or font
        secret = project / "notes.txt"
        secret.write_bytes(b"private")
    plan_project(project)
    bdir = project / "brands" / "acme"
    named = str(secret) if how != "parent" else os.path.relpath(secret, bdir).replace("\\", "/")
    font = {"family": "Own", "source": "local", "files": [named]}
    brand(project, **{"logos": {"logos": {"on_dark": named}}, "fonts": {"fonts": {"heading": font}},
                      "looks": {"looks": {"marker": {"heading": font}}}}[where])
    rem = remotion(project)
    r = run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project, check=False)
    assert r.returncode != 0 and "nothing staged" in says(r.stderr) and ("assets" in r.stderr or "--role on_dark" in r.stderr or how == "kind"), r.stdout + r.stderr
    assert not [f for f in (rem / "public").rglob("*") if f.is_file()] and not (rem / "src" / "brands" / "acme.json").exists()


def test_a_brands_own_files_are_staged(project):
    plan_project(project)
    (project / "brands" / "acme" / "assets").mkdir()
    (project / "brands" / "acme" / "assets" / "logo.svg").write_text("<svg/>", encoding="utf-8")
    (project / "shared").mkdir()
    (project / "shared" / "Own-Bold.woff2").write_bytes(b"font")
    brand(project, logos={"on_dark": "assets/logo.svg"}, fonts={"heading": {"family": "Own", "source": "local", "files": ["shared/Own-Bold.woff2"]}})
    rem = remotion(project)
    r = run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    doc = read(rem / "src" / "brands" / "acme.json")
    assert (rem / "public" / doc["logos"]["on_dark"]).is_file() and (rem / "public" / doc["fonts"]["heading"]["files"][0]).read_bytes() == b"font", r.stdout


def test_a_font_or_a_style_the_kit_does_not_have_is_said_before_the_render(project):
    # the video came out in Inter, and the only word about it was in render.log
    r = run_script("brand.py", "new", "--name", "Acme", "--colors", "#0B3D2E,#F2C14E", "--fonts", "Poppins,Inter", "--tone", "expert", cwd=project)
    assert "font Poppins" in r.stderr + r.stdout and "font Inter" not in r.stderr + r.stdout
    e = plan_project(project, {"use_scenes": True, "style": "bold"})
    brand(project, fonts={"heading": {"family": "Poppins", "source": "google"}, "body": {"family": "Inter Tight", "source": "google"}})
    rem = remotion(project)
    r = run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    assert "font Poppins" in r.stderr + r.stdout
    run_script("visual_plan.py", "init", "edit/4821", cwd=project)
    (e / "final.mp4").write_bytes(b"a rough cut")
    for out in (vp(project, "validate", "edit/4821")[1], stage(project, rem)[1]):
        assert "font Poppins" in out and "font Inter Tight" not in out and "style bold" in out, out
    # the family added to the project's own copy of the kit, as references/brands.md tells: nothing to say
    ts = rem / "src" / "kit" / "brand.ts"
    ts.write_text(ts.read_text(encoding="utf-8").replace("  Inter, Manrope,", "  Inter, Poppins, Manrope,"), encoding="utf-8")
    assert "font Poppins" not in stage(project, rem)[1]


def test_a_stage_without_a_brand_writes_nothing(project):
    e = talk(project)
    run_script("reelcfg.py", "save", "edit/4821", "--set", "use_scenes=true", cwd=project)
    r = read(e / "reel.json")
    r.pop("brand")
    write_json(e / "reel.json", r)
    scene(project, "contrast", "--lines", "Before", "After")
    rem = remotion(project)
    code, out = stage(project, rem)
    assert code != 0 and "has no brand" in says(out) and "brand.py use" in out and "go into the render" not in out, out
    assert not (rem / "public").exists() and not (rem / "src" / "plans").exists() and not load_plan(e).get("keep_clear")


# --- the mascot drawn in code ----------------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_mascot_drawn_again_is_staged_again_first(project):
    # validate and stage counted with the box kept in brand.json, the kit draws by the component's own: the figure stood on the subtitles
    e, rem = mascot_project(project)
    run_script("mascot.py", "plan", "edit/4821", "--speaks", "none", cwd=project)
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    assert vp(project, "validate", "edit/4821")[0] == 0 and stage(project, rem)[0] == 0
    props = (e / "reelkit-props.json").read_bytes()
    drawn = rem / "src" / "mascot" / "Sprout.tsx"
    drawn.write_text(COMPONENT.replace("width: 400, height: 520, anchor: [200, 170]", "width: 900, height: 1400, anchor: [450, 900]"), encoding="utf-8")
    for code, out in (vp(project, "validate", "edit/4821"), stage(project, rem), stage(project, rem, "--force")):
        assert code != 0 and "Sprout.tsx was drawn again" in out and "brand.py stage acme" in out, out
    assert (e / "reelkit-props.json").read_bytes() == props
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    code, out = stage(project, rem)
    assert "drawn again" not in out and (code == 0 or "mascot [" in out), out  # its new size is checked now


@needs_ffmpeg
def test_a_mascot_nobody_would_see_is_refused(project):
    e, rem = mascot_project(project)
    for k in ("-1", "0", "0.0001"):
        r = run_script("mascot.py", "plan", "edit/4821", f"--scale={k}", cwd=project, check=False)
        assert r.returncode != 0 and "--scale" in says(r.stderr)
    run_script("mascot.py", "plan", "edit/4821", "--speaks", "none", cwd=project)
    p = load_plan(e)
    p["mascot"]["scale"] = -1
    write_json(e / "visual_plan.json", p)
    code, out = vp(project, "validate", "edit/4821")
    assert code != 0 and "mascot: scale -1" in out, out


@needs_pillow
def test_a_rig_edited_by_hand_names_what_it_lost(project, tmp_path):
    from test_mascot_atlas import character, sheet
    plan_project(project)
    sheet([character("neutral"), character("point_up")], 1, 2).convert("RGB").save(tmp_path / "two.png")
    run_script("mascot_atlas.py", "atlas", "acme", tmp_path / "two.png", "--grid", "1x2", "--poses", "neutral,point_up", cwd=project)
    f = project / "brands" / "acme" / "assets" / "mascot" / "rig.json"
    whole = read(f)
    for gone in ("anchor", "box", "atlas", "cell", "offset", "mouth", "mouthW", "eyes"):
        rig = read(f)
        (rig if gone in rig else rig["poses"]["point_up"]).pop(gone)
        write_json(f, rig)
        r = run_script("mascot_atlas.py", "check", "acme", cwd=project, check=False)
        out = says(r.stdout + r.stderr)
        assert gone == "atlas" or r.returncode != 0 and gone in out, out  # atlas.png is the usual name of the picture
        write_json(f, whole)


