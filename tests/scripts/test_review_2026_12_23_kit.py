"""The review of 2026-12-22, the kit's findings: fonts, the speaker's frame, the funnel, the typewriter subtitles on a light
field, the separators of numbers. The kit's own TypeScript is run by node with Remotion stubbed; a component's markup (JSX)
is not run, no frame is rendered."""
import json
import re
import subprocess

import pytest

from conftest import CORE, run_script, write_json
from test_callouts import needs_node

KIT = CORE.parent / "assets" / "remotion-kit"

# Loads the kit's modules as they are: types stripped, Remotion and the npm fonts stubbed, a top-level part that is JSX
# (a component) left out, a type named in an import given as an empty export.
LOADER = r"""
import { registerHooks, stripTypeScriptTypes } from "node:module";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
process.removeAllListeners("warning");
const NPM = {
  "react": "export default { createContext: () => 0 }; export const useState = 0, useEffect = 0, useRef = 0;",
  "remotion": `const G = globalThis;
    export const continueRender = (h) => G.log.push(["continue", h]), cancelRender = (e) => G.log.push(["cancel", String(e)]);
    export const delayRender = (h) => h;
    export const staticFile = (f) => "/public/" + f.split("/").map(encodeURIComponent).join("/");
    export const Easing = { out: (f) => (t) => 1 - f(1 - t), in: (f) => f, cubic: (t) => t ** 3,
      inOut: (f) => (t) => (t < 0.5 ? f(t * 2) / 2 : 1 - f((1 - t) * 2) / 2) };
    export const interpolate = (v, [a, b], [c, d], o = {}) => {
      const p = Math.min(1, Math.max(0, (v - a) / (b - a))); return c + (d - c) * (o.easing ? o.easing(p) : p); };
    export const spring = 0, AbsoluteFill = 0, Sequence = 0, Img = 0, OffthreadVideo = 0, Html5Audio = 0, Freeze = 0,
      useCurrentFrame = 0, useVideoConfig = 0, random = 0;`,
  "@remotion/layout-utils": "export const measureText = 0;",
};
const google = `export const getInfo = () => globalThis.googleFont;
  export const loadFont = (style, o) => { globalThis.log.push(["google", style, o]); return { fontFamily: "G" }; };`;
registerHooks({
  resolve(spec, ctx, next) {
    if (spec in NPM || spec.startsWith("@remotion/google-fonts/")) return { url: "stub:" + spec, shortCircuit: true };
    if (spec.startsWith(".")) {
      const base = new URL(spec, ctx.parentURL).href;
      const url = [base + ".ts", base + ".tsx", base + "/index.ts"].find((u) => existsSync(fileURLToPath(u)));
      if (url) return { url, shortCircuit: true };
    }
    return next(spec, ctx);
  },
  load(url, ctx, next) {
    if (url.startsWith("stub:")) return { format: "module", source: NPM[url.slice(5)] ?? google, shortCircuit: true };
    if (!/\.tsx?$/.test(url)) return next(url, ctx);
    const src = readFileSync(fileURLToPath(url), "utf8").replaceAll("\r\n", "\n");
    const parts = src.split(/^(?=(?:export )?(?:const|let|type|function|import) )/m).map((part) => {
      try { return stripTypeScriptTypes(part); } catch {
        const m = /^(export )?(?:const|function) (\w+)/.exec(part);
        return m ? `${m[1] ?? ""}const ${m[2]} = "JSX";` : "";
      }
    });
    const types = [...src.matchAll(/^export type (\w+)/gm)].map((m) => `export const ${m[1]} = 0;`);
    return { format: "module", source: [...parts, ...types].join("\n"), shortCircuit: true };
  },
});
globalThis.log = [];
const m = await import(process.argv[1]);
const d = JSON.parse(readFileSync(process.argv[2], "utf8"));
"""


def kit(tmp_path, module, code, data=None):
    """Runs code with m, the kit's module, and d, the data; it calls out(value) with the result."""
    f = tmp_path / "data.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    js = LOADER + "const out = (v) => console.log(JSON.stringify(v));\n" + code
    r = subprocess.run(["node", "--input-type=module", "-e", js, (KIT / module).as_uri(), str(f)], capture_output=True, text=True,
                       encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


# --- fonts -----------------------------------------------------------------------------------------------------------

# the ranges of Inter in @remotion/google-fonts 4.0.545
RANGES = {
    "latin": "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    "latin-ext": "U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF",
    "cyrillic": "U+0301, U+0400-045F, U+0490-0491, U+04B0-04B1, U+2116",
    "cyrillic-ext": "U+0460-052F, U+1C80-1C8A, U+20B4, U+2DE0-2DFF, U+A640-A69F, U+FE2E-FE2F",
}


def in_range(ch, ranges):
    for part in ranges.replace("U+", "").split(","):
        a, _, b = part.strip().partition("-")
        if int(a, 16) <= ord(ch) <= int(b or a, 16):
            return True
    return False


@needs_node
@pytest.mark.parametrize("text", ["Za\u017c\u00f3\u0142\u0107 g\u0119\u015bl\u0105", "Ba\u015far\u0131 da\u011f \u0130stanbul", "P\u0159\u00edli\u0161 \u010de\u0161tina \u016f",
                                  "\u021aara \u0219i \u0103", "\u049a\u0430\u0437\u0430\u049b\u0448\u0430", "100 \u20bd 50 \u20ba", "\u041f\u0440\u0438\u0432\u0435\u0442, Hello"])
def test_every_letter_of_the_text_is_in_a_loaded_part_of_the_font(tmp_path, text):
    # Polish, Turkish, Czech, Romanian and Kazakh letters were drawn in the browser's fallback font: the kit asked for two parts
    info = {"fontFamily": "G", "fonts": {"normal": {"700": {k: "u" for k in [*RANGES, "greek", "vietnamese"]}}}}
    log = kit(tmp_path, "kit/brand.ts", "globalThis.googleFont = d; m.brandFont({ family: 'Inter', weights: [700] }); out(log);", info)
    loaded = log[0][2]["subsets"]
    missing = [ch for ch in text if not any(in_range(ch, RANGES[s]) for s in loaded)]
    assert not missing, (missing, loaded)


# The browser's part: FontFace refuses a url() it cannot parse, a file named "broken" does not decode; a family name that is
# not a row of CSS identifiers makes the browser drop the font-family rule (both seen in Chrome 159).
BROWSER = r"""
globalThis.document = { fonts: { add: (f) => log.push(["face", f.family, f.src, f.o]) } };
globalThis.FontFace = class {
  constructor(family, src, o) { Object.assign(this, { family, src, o }); }
  load() {
    const ok = /^url\(("[^"\n]*"|[^"'()\s]*)\)$/.test(this.src) && !this.src.includes("broken");
    return ok ? Promise.resolve(this) : Promise.reject(new SyntaxError("The source could not be parsed"));
  }
};
const families = d.map((f) => m.brandFont({ source: "local", ...f }));
await new Promise((r) => setTimeout(r, 20));
out({ families, log });
"""
CSS_NAME = re.compile(r"-?[A-Za-z_\u0080-\uffff][\w-]*( -?[A-Za-z_\u0080-\uffff][\w-]*)*")


@needs_node
@pytest.mark.parametrize("family, file", [
    ("Montserrat", "brands/acme/Montserrat-Bold (1).ttf"), ("29LT Bukra", "brands/acme/29LTBukra-Bold.otf"),
    ("Montserrat (1)", "brands/acme/Montserrat (1).ttf"), ("Inter[opsz,wght]", "brands/acme/Inter[opsz,wght].ttf"),
    ("Nexa 2", "brands/acme/Nexa 2.otf"), ("Suisse Int'l", "brands/acme/Suisse Int'l.otf"), ("Gilroy", "brands/acme/Gilroy.otf")])
def test_a_brand_font_is_applied_whatever_its_file_and_family_are_called(tmp_path, family, file):
    got = kit(tmp_path, "kit/brand.ts", BROWSER, [{"family": family, "files": [file]}])
    name = got["families"][0]
    assert CSS_NAME.fullmatch(name), name
    faces = [x for x in got["log"] if x[0] == "face"]
    assert [f[1] for f in faces] == [name], got["log"]
    assert any(x[0] == "continue" for x in got["log"]) and not any(x[0] == "cancel" for x in got["log"])


@needs_node
def test_two_families_with_like_names_stay_two(tmp_path):
    got = kit(tmp_path, "kit/brand.ts", BROWSER, [{"family": f, "files": [f"{k}.otf"]} for k, f in enumerate(("Nexa 2", "Nexa-2", "Nexa_2", "Nexa2"))])
    assert len(set(got["families"])) == 4, got["families"]


@needs_node
def test_a_brand_font_that_does_not_load_stops_the_render(tmp_path):
    # the whole video came out in a wrong font and the render said "done"
    got = kit(tmp_path, "kit/brand.ts", BROWSER, [{"family": "Gilroy", "files": ["brands/acme/broken.otf"]}])
    cancel = [x[1] for x in got["log"] if x[0] == "cancel"]
    assert cancel and "brands/acme/broken.otf" in cancel[0], got["log"]
    assert not any(x[0] == "continue" for x in got["log"])


@needs_node
def test_a_variable_font_gives_its_own_bold(tmp_path):
    variable = ["Montserrat-VariableFont_wght.ttf", "Inter[opsz,wght].ttf", "InterVariable.ttf", "Gilroy-VF.woff2", "Archivo-VariableFont_wdth,wght.ttf"]
    static = {"Montserrat-Regular.ttf": "400", "Montserrat-Bold.ttf": "700", "Montserrat-ExtraBold.ttf": "800", "Vfont-Light.otf": "300"}
    got = kit(tmp_path, "kit/brand.ts", "out(d.map((f) => m.localFace(f)));",
              [*variable, "Montserrat-Italic-VariableFont_wght.ttf", *static])
    assert [g["weight"] for g in got[:6]] == ["100 900"] * 6, got
    assert [g["style"] for g in got[:6]] == ["normal"] * 5 + ["italic"]
    assert [g["weight"] for g in got[6:]] == list(static.values())


# --- the speaker's frame ---------------------------------------------------------------------------------------------

@needs_node
def test_the_speaker_is_small_in_exactly_the_frames_of_the_scene(tmp_path):
    # a hard cut: the scene is drawn from its first frame to its last, and the speaker makes room in the same frames
    code = r"""
    const s3 = await import(new URL("../series.ts", process.argv[1]).href);
    const bt = { loudness: "calm", overshoot: false, shake: false, sceneTone: "punchy" };
    const bad = [];
    for (const mode of ["split", "panel", "window"]) for (let ms = 1000; ms < 4000; ms += 7) {
      const s = { id: "c01", type: "stat", mode, start: ms / 1000, dur: 2 };
      const { from, frames } = s3.sceneFrames(s, 30);
      for (const f of [from - 1, from, from + frames - 1, from + frames]) {
        const small = m.speakerRectAt([s], f, 30, [], bt).k !== 1;
        if (small !== (f >= from && f < from + frames)) bad.push([mode, s.start, f, small]);
      }
    }
    // two scenes end to end: small through the join, no frame of the whole speaker between them
    const two = [{ id: "a", type: "stat", mode: "split", start: 3.01, dur: 2.01 }, { id: "b", type: "stat", mode: "split", start: 5.02, dur: 2 }];
    const last = s3.sceneFrames(two[1], 30);
    for (let f = 90; f < last.from + last.frames; f++) if (m.speakerRectAt(two, f, 30, [], bt).k === 1) bad.push(["join", f]);
    out(bad);"""
    bad = kit(tmp_path, "kit/scenes/SceneLayer.tsx", code)
    assert not bad, (len(bad), bad[:6])


# --- the funnel ------------------------------------------------------------------------------------------------------

@needs_node
def test_a_funnel_draws_every_step_that_was_approved(tmp_path):
    src = (KIT / "kit" / "scenes" / "WordViz.tsx").read_text(encoding="utf-8")
    n = re.search(r'variant === "funnel"\) \{.*?const n = (.*?);\n', src, re.S).group(1)
    got = kit(tmp_path, "kit/series.ts", f"out(d.map((k) => {{ const spec = {{ items: k ? Array(k).fill({{ text: 'x' }}) : null }}; return {n}; }}));",
              [2, 3, 4, 5, 6, 0])
    assert got == [2, 3, 4, 5, 6, 4]  # no items: four plain bars, as before


# --- the typewriter subtitles on a light field -----------------------------------------------------------------------

COLORS = {"primary": "#16202A", "accent": "#C2410C", "light": "#FFFFFF", "text_on_primary": "#FFFFFF", "text_on_accent": "#FFFFFF"}


@needs_node
def test_the_typewriter_text_reads_on_a_light_field(tmp_path):
    # "Scenes + voice": the subtitles stay on over the scenes' field. White text on a cream field under the darkening was 2:1
    code = r"""
    const { contrast } = await import(new URL("./parts.tsx", process.argv[1]).href);
    const { styleLook } = await import(new URL("../brand.ts", process.argv[1]).href);
    const bt = { loudness: "calm", overshoot: false, shake: false, sceneTone: "calm" };
    const at = (looks, style, o, frame) => {
      const brand = { slug: "a", name: "A", colors: d, fonts: {}, logos: {}, looks };
      const r = m.lightField({ scenes: [], inserts: [], words: [], brand, look: styleLook(brand, style), bt, scenesOnly: true, shots: [], ...o }, frame, 30);
      return r && [r.bg, contrast(r.text, r.bg) >= 4.5];
    };
    const cream = { marker: { field: "#F5F0E0" } }, dark = { marker: { field: "#101820" } }, yellow = { marker: { mark: "#F5FAA4", on_mark: "#111111" } };
    const scene = (o) => ({ id: "c01", type: "stat", mode: "full", start: 1, dur: 2, ...o });
    const broll = { id: "b01", kind: "broll", mode: "replace", start: 1, dur: 2 };
    const video = { scenesOnly: false }, said = [{ text: "a", start: 0, end: 9 }];
    out({
      field: at(cream, "marker", { scenes: [scene()] }, 45), between: at(cream, "marker", {}, 45),
      slogan: at(yellow, "marker", { scenes: [scene({ type: "slogan" })] }, 45), dark: at(dark, "marker", { scenes: [scene()] }, 45),
      primary: at({}, "marker", { scenes: [scene()] }, 45), broll: at(cream, "marker", { inserts: [broll] }, 45),
      afterBroll: at(cream, "marker", { inserts: [broll] }, 90),
      video: at(cream, "marker", { ...video }, 45), overVideo: at(cream, "marker", { ...video, scenes: [scene()] }, 45),
      fill: at(cream, "marker", { ...video, shots: [{ kind: "fill", out_start: 0, out_dur: 9 }] }, 45),
      overlay: at(cream, "marker", { ...video, scenes: [scene({ mode: "overlay" })] }, 45),
      fadingIn: at(cream, "marker", { ...video, words: said, scenes: [scene()] }, 31),
    });"""
    got = kit(tmp_path, "kit/scenes/SceneLayer.tsx", code, COLORS)
    cream = ["#F5F0E0", True]
    assert got == {"field": cream, "between": cream, "slogan": ["#F5FAA4", True], "dark": None, "primary": None, "broll": None,
                   "afterBroll": cream, "video": None, "overVideo": cream, "fill": cream, "overlay": None, "fadingIn": None}
    # what the picture does with it: no darkening there, and the words in the field's own text color
    reel = (KIT / "ReelKit.tsx").read_text(encoding="utf-8")
    assert "const shade = g?.below || field ? 0 : p.subtitlesShade ?? 0.35;" in reel and reel.count("field={field}") == 2
    subs = (KIT / "kit" / "Subtitles.tsx").read_text(encoding="utf-8")
    assert "field && contrast(voice, field.bg) < 4.5 ? field.text : voice" in subs


def test_shade_answers_for_scenes_over_a_voice(project):
    # the instruction says to measure the darkening with this command; it stopped with "there is nothing to darken", exit 1
    brand = {"slug": "acme", "name": "Acme", "colors": COLORS, "looks": {"marker": {"field": "#F5F0E0"}}, "styles": {"default": "marker"}}
    write_json(project / "brands" / "acme" / "brand.json", brand)
    e = project / "edit" / "v1"
    write_json(e / "reel.json", {"brand": "acme", "voice": "off_camera", "subtitles": "typewriter"})
    write_json(e / "captions.json", {"duration": 4.0, "segments": [], "words": [{"text": "one", "start": 0.5, "end": 1.0, "seg": 0}],
                                     "voice": {"file": "voice.wav"}})
    (e / "voice.wav").write_bytes(b"RIFF")
    r = run_script("visual_plan.py", "shade", "edit/v1", cwd=project, check=False)
    assert r.returncode == 0 and "#F5F0E0" in r.stdout and "#16202A" in r.stdout and "no darkening is needed" in r.stdout, r.stdout + r.stderr
    # a mid-tone field neither color reads on is named, not passed over
    brand["looks"]["marker"]["field"] = "#7A7F86"
    write_json(project / "brands" / "acme" / "brand.json", {**brand, "colors": {**COLORS, "primary": "#3A4048"}})
    r = run_script("visual_plan.py", "shade", "edit/v1", cwd=project, check=False)
    assert "4.5 needed" in r.stdout and "plate" in r.stdout and "no darkening is needed" not in r.stdout, r.stdout + r.stderr


# --- numbers ---------------------------------------------------------------------------------------------------------

@needs_node
def test_a_number_is_written_as_the_viewers_language_writes_it(tmp_path):
    code = r"""
    const { numberLang = () => null } = await import(new URL("../series.ts", process.argv[1]).href);
    const w = (t) => t.split(" ").map((text) => ({ text }));
    out(d.map(([lines, words, language]) => {
      const lang = numberLang([{ text: { lines } }], { words: w(words), language });
      return [m.fmtNumber(3.5, 1, lang), m.fmtNumber(12500, 0, lang), m.fmtNumber(-2, 0, lang), m.fmtNumber(2026, 0, lang)];
    }));"""
    ru = "\u041c\u044b \u0432\u044b\u0440\u043e\u0441\u043b\u0438"
    got = kit(tmp_path, "kit/scenes/parts.tsx", code, [
        [["of all calls"], "We grew fast", None], [["CRM"], ru, None], [[ru], "We grew fast", "en"], [["growth"], "We grew fast", "en"],
        [["Umsatz"], "Wir sind gewachsen", "de"], [["wzrost"], "Uros\u0142o szybko", None], [[], ru, None]])
    en, rus = ["3.5", "12,500", "\u22122", "2026"], ["3,5", "12\u00a0500", "\u22122", "2026"]
    assert got == [en, rus, rus, en, ["3,5", "12.500", "\u22122", "2026"], rus, rus]


def test_the_scenes_numbers_take_that_language():
    layer = (KIT / "kit" / "scenes" / "SceneLayer.tsx").read_text(encoding="utf-8")
    assert "numberLang(list, p.read ?? { words: p.words ?? [] })" in layer and "value: { ...s.value, lang }" in layer
    assert "read={p.subtitleCaptions ?? p.captions}" in (KIT / "ReelKit.tsx").read_text(encoding="utf-8")
    parts = (KIT / "kit" / "scenes" / "parts.tsx").read_text(encoding="utf-8")
    assert parts.count("fmtNumber(") == parts.count("v.lang)") == 3
