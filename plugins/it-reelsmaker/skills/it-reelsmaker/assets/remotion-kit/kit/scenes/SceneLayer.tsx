// ReelKit designed-scene layer (references/scenes.md): the active scene by type, display mode, transitions.
// Layer order in ReelKit: video → B-roll → hook → mark → SCENES → memes → subtitles → end card.
// The mode also changes the main video: Footage takes the speaker frame from speakerRectAt() (split ×0.56, bottom center,
// panel ×0.42 to the edge, window — a 360×480 window around the face); full covers the frame with a field, the voice continues.
// Transitions (brag): two dense layouts are never crossfaded — the old one leaves first, then the new one enters (content enters
// after 0.6 of the layout change, tones.ts → sceneTimeline), a full scene enters through a color field; on a pause — a cut.
// “Scenes only” (no video): every transition is a cut of the field (it is the background), the texts hand over at the join —
// the old one has left by the scene's last frame, the new one enters from its first (no empty field between scenes).
// “Framed” (props.framed, a horizontal source in a window): scenes stay in the window's text area (a box is clipped to it,
// not to the whole safe zone), a full scene covers the window (rounded), split/panel/window are drawn as full there.
// A scene that starts on a “fill” shot of the picture track (pictureShots: the style's background under a voice-over, a
// text tail with no voice) is drawn as in “scenes only”: it is the whole picture there (vp_scenes uses the same rule).
// Voice off camera (props.voiceMode "off_camera", the “scenes + voice” format): the narration's subtitles stay on over
// full scenes (only a scene with hide_subtitles hides them), so a full scene's text ends above them (textBottom).
import React from "react";
import { AbsoluteFill, Sequence, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { Brand, Look, alpha, useLookFonts } from "../brand";
import type { Captions, Word } from "../Subtitles";
import { contrast, surfaces } from "./parts";
import { easeIn, easeOut, enterGrow, pickTone, resolveBrandTone, sceneTimeline, withRollTone } from "./tones";
import type { ResolvedTone, SceneCtx, SceneMode, SceneSpec, Stage, Surface } from "./types";
import { Hook } from "./Hook";
import { Quote } from "./Quote";
import { Slogan } from "./Slogan";
import { Stat } from "./Stat";
import { List } from "./List";
import { Contrast } from "./Contrast";
import { WordViz } from "./WordViz";
import { Chat } from "./Chat";
import { Ui } from "./Ui";
import { CtaAction } from "./CtaAction";
import { FlashAt } from "../LightFlash";
import { onGraphic } from "../anchor";
import { numberLang, sceneFrames } from "../series";
import type { Insert } from "../Inserts";
import type { PictureShot } from "../anchor";

const BY_TYPE: Record<string, React.FC<{ c: SceneCtx }>> = {
  hook: Hook, quote: Quote, slogan: Slogan, stat: Stat, list: List, contrast: Contrast, word: WordViz, chat: Chat, ui: Ui, cta: CtaAction,
};
// Modes per type (spec, section 4) — a warning only: the plan is checked by visual_plan.py validate
const MODES: Record<string, SceneMode[]> = {
  hook: ["overlay", "split", "full"], quote: ["overlay", "split", "full"], slogan: ["full", "split"], stat: ["overlay", "split", "full"],
  list: ["overlay", "panel", "split", "full"], contrast: ["overlay", "split", "full"], word: ["overlay", "split", "panel", "full"],
  chat: ["split", "full", "window"], ui: ["split", "full", "window"], cta: ["overlay", "full"],
};
const warned = new Set<string>();
const warnOnce = (key: string, msg: string) => {
  if (warned.has(key)) return;
  warned.add(key);
  console.warn(msg);
};

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const W = 1080;
const H = 1920;
// Text safe zone: app UI at the top 0–220, bottom 1500–1920, right x > 960 (buttons) — nothing important goes there.
export const SAFE_ZONE = { left: 60, top: 220, right: 960, bottom: 1500 };

/** Scenes that go into the video: not skipped, not cover (the cover is ReelCover only), sorted by time. */
export const playableScenes = (scenes?: SceneSpec[] | null): SceneSpec[] =>
  (scenes ?? []).filter((s) => s.status !== "skipped" && s.type !== "cover" && s.dur > 0).sort((a, b) => a.start - b.start);

const LAYOUT: SceneMode[] = ["split", "panel", "window"];
/** “Scenes only” (no video): there is no speaker, so split/panel/window are drawn as full; “framed”: the speaker already
 *  sits in a window, so they are drawn as full inside it (visual_plan.py validate refuses them there). */
export const effectiveMode = (s: SceneSpec, scenesOnly: boolean, framed = false): SceneMode =>
  ((scenesOnly || framed) && LAYOUT.includes(s.mode) ? "full" : s.mode);

/** The “framed” layout as the scene layer needs it: the text area and the window (ReelKit framedGeometry). */
export type SceneFrameBox = { area: Stage; win: Stage; r: number };

// ── speaker frame (Footage) ──
// x, y, w, h — the visible window on screen; k — scale of the 1080×1920 video inside the window; ox, oy — video offset in the window; r — corner radius
export type SpeakerRect = { x: number; y: number; w: number; h: number; k: number; ox: number; oy: number; r: number };
export const FULL_RECT: SpeakerRect = { x: 0, y: 0, w: W, h: H, k: 1, ox: 0, oy: 0, r: 0 };
const DEFAULT_FACE = [380, 700, 215, 295]; // typical medium shot: the face in the source (as in Presenter window)
const PANEL_W = 340; // speaker window width in panel: the video ×0.42 (454 px) cropped at the sides around the face

export const speakerTarget = (s: SceneSpec): SpeakerRect => {
  const face = s.face && s.face.length === 4 ? s.face : DEFAULT_FACE;
  if (s.mode === "split") {
    const k = 0.56;
    return { x: (W - W * k) / 2, y: 900, w: W * k, h: H * k, k, ox: 0, oy: 0, r: 0 };
  }
  if (s.mode === "panel") {
    const k = 0.42;
    const fcx = (face[0] + face[2] / 2) * k;
    const ox = Math.min(0, Math.max(PANEL_W - W * k, PANEL_W / 2 - fcx)); // face centered in the window, the video never pulls away from the edge
    const left = (s.side ?? "left") === "left";
    return { x: left ? 0 : W - PANEL_W, y: 700, w: PANEL_W, h: H * k, k, ox, oy: 0, r: 0 };
  }
  if (s.mode === "window") {
    const w = 360;
    const h = 480;
    const k = (h * 0.36) / face[3]; // the face is ~36 % of the window height, in the upper third
    const right = (s.side ?? "right") === "right";
    return { x: right ? W - 120 - w : 40, y: H - 420 - h - 20, w, h, k, ox: w / 2 - (face[0] + face[2] / 2) * k, oy: h * 0.3 - (face[1] + face[3] / 2) * k, r: 28 };
  }
  return FULL_RECT;
};

const lerp = (a: SpeakerRect, b: SpeakerRect, p: number): SpeakerRect => {
  const m = (x: number, y: number) => x + (y - x) * p;
  return { x: m(a.x, b.x), y: m(a.y, b.y), w: m(a.w, b.w), h: m(a.h, b.h), k: m(a.k, b.k), ox: m(a.ox, b.ox), oy: m(a.oy, b.oy), r: m(a.r, b.r) };
};

const ADJ = 0.2; // scenes closer than 0.2 s to each other are back to back: the layout does not return between them

/** Speaker frame at a video frame: layout entry/return follows the scene's transitions; back-to-back scenes do not return to the full frame.
 *  In the very frames the scene is drawn (sceneFrames): counted in seconds, after a hard cut the speaker stayed small under
 *  an empty field for one frame, at half of all start times (review 2026-12-22). */
export const speakerRectAt = (scenes: SceneSpec[] | null | undefined, frame: number, fps: number, words: Word[], bt: ResolvedTone): SpeakerRect => {
  const list = playableScenes(scenes);
  const isLayout = (s?: SceneSpec) => !!s && LAYOUT.includes(s.mode);
  for (let i = 0; i < list.length; i++) {
    const s = list[i];
    const prev = list[i - 1];
    const next = list[i + 1];
    const prevAdj = !!prev && s.start - (prev.start + prev.dur) <= ADJ;
    const nextAdj = !!next && next.start - (s.start + s.dur) <= ADJ;
    const own = sceneFrames(s, fps);
    const end = nextAdj ? sceneFrames(next, fps).from : own.from + own.frames;
    if (frame < own.from || frame >= end) continue;
    const f = frame - own.from;
    if (s.mode === "overlay") return FULL_RECT;
    if (s.mode === "full") {
      // the speaker is covered by the field; under the field's transitions — the layout of an adjacent back-to-back scene, otherwise the full frame
      const nb = f < (s.dur * fps) / 2 ? (prevAdj ? prev : null) : nextAdj ? next : null;
      return nb && isLayout(nb) ? speakerTarget(nb) : FULL_RECT;
    }
    const tgt = speakerTarget(s);
    const tl = sceneTimeline(s, pickTone(s, bt), s.mode, fps, words);
    const from = prevAdj ? (isLayout(prev) ? speakerTarget(prev) : prev.mode === "full" ? tgt : FULL_RECT) : FULL_RECT;
    const to = nextAdj && (isLayout(next) || next.mode === "full") ? tgt : FULL_RECT;
    let r = tgt;
    if (f < tl.L) r = lerp(from, tgt, interpolate(f, [0, tl.L], [0, 1], { ...clamp, easing: easeOut }));
    if (to !== tgt && tl.Lout > 0 && f >= tl.n - tl.Lout) r = lerp(r, to, interpolate(f, [tl.n - tl.Lout, tl.n], [0, 1], { ...clamp, easing: easeIn }));
    return r;
  }
  return FULL_RECT;
};

/** Intervals without subtitles — the same rule as visual_plan.py hides_subtitles: every mode except overlay, and slogan always;
 *  hook, quote and list in overlay — yes by default (they repeat or replace the speech); an explicit hide_subtitles: false keeps the subtitles.
 *  offCamera (props.voiceMode "off_camera"): the narration's subtitles stay on over every scene; only hide_subtitles: true hides them. */
export const sceneHideIntervals = (scenes: SceneSpec[] | null | undefined, offCamera: boolean, fps: number): [number, number][] =>
  playableScenes(scenes).filter((s) => offCamera ? s.hide_subtitles === true : s.mode !== "overlay" || s.type === "slogan" ||
    (s.hide_subtitles ?? (s.type === "hook" || s.type === "quote" || s.type === "list")))
    .map((s) => { const f = sceneFrames(s, fps); return [f.from / fps, (f.from + f.frames) / fps] as [number, number]; });

/** 0..1 — how much the frame is taken by a scene (the corner mark fades out over 6 frames so it does not overlap the scene). */
export const sceneActivity = (scenes: SceneSpec[] | null | undefined, frame: number, fps: number): number => {
  let a = 0;
  playableScenes(scenes).forEach((s) => {
    const f0 = s.start * fps;
    const f1 = (s.start + s.dur) * fps;
    a = Math.max(a, Math.min(interpolate(frame, [f0 - 6, f0], [0, 1], clamp), interpolate(frame, [f1, f1 + 6], [1, 0], clamp)));
  });
  return a;
};

/** The light flat field under the subtitles at a video frame, or null: a picture, or a field the brand's subtitle text reads
 *  on. With the voice off camera the subtitles stay on over full scenes, and text made for a dark ground did not read on a
 *  light field, darkened or not (2:1 on cream, review 2026-12-22). The field: a full scene's, once it covers the frame;
 *  between scenes with no video or on a fill shot (shots), the style's. */
export const lightField = (p: { scenes?: SceneSpec[] | null; inserts: Insert[]; words: Word[]; brand: Brand; look: Look; bt: ResolvedTone;
  scenesOnly: boolean; shots: PictureShot[] }, frame: number, fps: number): Surface | null => {
  const S = surfaces(p.brand, p.look);
  const bare = (t: number) => p.scenesOnly || onGraphic(p.shots, t); // the scenes are the whole picture, as in SceneLayer
  const during = (i: { start: number; dur: number }) => {
    const { from, frames } = sceneFrames(i, fps);
    return frame >= from && frame < from + frames;
  };
  const s = playableScenes(p.scenes).filter((x) => during(x) && effectiveMode(x, bare(x.start)) === "full").pop(); // the last is drawn on top
  let surf: Surface | null = null;
  if (p.inserts.some((i) => i.mode === "cutaway" && during(i))) return null; // a cutaway meme is drawn over the scenes: a picture
  if (s) {
    const tl = sceneTimeline(s, pickTone(s, p.bt), "full", fps, p.words, bare(s.start));
    const f = frame - sceneFrames(s, fps).from;
    const sloganSurf = p.look.field || p.look.style === "brand" ? S.field : S.mark; // as in SceneFrame
    if (f >= tl.L && f < tl.n - tl.Lout) surf = s.type === "slogan" ? sloganSurf : S.field;
  } else if (bare(frame / fps) && !p.inserts.some((i) => i.mode === "replace" && during(i))) surf = S.field;
  const reads = (c: string) => (surf ? contrast(c, surf.bg) : 0);
  const usual = p.brand.colors.text_on_primary;
  return surf && reads(usual) < 4.5 && reads(surf.text) > reads(usual) ? surf : null;
};

// ── scene zone ──
const SAFE_STAGE: Stage = { x: SAFE_ZONE.left, y: SAFE_ZONE.top, w: SAFE_ZONE.right - SAFE_ZONE.left, h: SAFE_ZONE.bottom - SAFE_ZONE.top };
const clampStage = (s: SceneSpec, b: number[], zone: Stage, name: string): Stage => {
  const x = Math.max(zone.x, b[0]);
  const y = Math.max(zone.y, b[1]);
  const w = Math.max(1, Math.min(b[0] + b[2], zone.x + zone.w) - x);
  const h = Math.max(1, Math.min(b[1] + b[3], zone.y + zone.h) - y);
  if (x !== b[0] || y !== b[1] || w !== b[2] || h !== b[3]) {
    warnOnce(`box-${s.id}`, `kit: scene ${s.id} box [${b.join(", ")}] goes outside ${name} — clipped to [${x}, ${y}, ${w}, ${h}]`);
  }
  return { x, y, w, h };
};

/** px: a full scene's text ends this far above the brand mascot standing under it (mascot_plan.SCENE_GAP). */
export const MASCOT_TEXT_GAP = 40;

/** The scene's zone. area — the “framed” text area (the window, ReelKit framedGeometry): a box is clipped to it, an
 *  overlay without a box takes its top, a full scene fills it. textBottom — the voice is off camera and the subtitles stay
 *  on over this full scene: its text ends at this y (visual_plan.py voice_stage, validate refuses a box below it).
 *  mascotTop — the brand mascot is on screen during this scene: a full scene's text also ends MASCOT_TEXT_GAP above the
 *  top of its box (props.mascot.top; mascot_plan.py leaves that zone at least 540 px, validate refuses less). */
export const sceneStage = (s: SceneSpec, mode: SceneMode, area?: Stage | null, textBottom?: number | null, mascotTop?: number | null): Stage => {
  const subs = textBottom != null && !s.hide_subtitles ? textBottom : null;
  const byMascot = mascotTop != null ? mascotTop - MASCOT_TEXT_GAP : null;
  const bottom = subs != null && byMascot != null ? Math.min(subs, byMascot) : subs ?? byMascot;
  const above = bottom != null && mode === "full" && !area;
  const zone = above ? { ...SAFE_STAGE, h: Math.max(1, Math.min(SAFE_STAGE.h, (bottom ?? 0) - SAFE_STAGE.y)) } : SAFE_STAGE;
  const zoneName = bottom != null && bottom === byMascot ? "the zone above the mascot" : "the zone above the subtitles";
  if (s.box && s.box.length === 4 && mode !== "panel") return clampStage(s, s.box, area ?? zone, area ? "the framed window" : above ? zoneName : "the safe zone");
  if (above) return { x: 60, y: 250, w: 900, h: Math.max(1, Math.min(1200, (bottom ?? 0) - 250)) };
  if (area) return mode === "overlay" ? { x: area.x, y: area.y, w: area.w, h: Math.min(600, area.h) } : { ...area };
  switch (mode) {
    case "overlay":
      return { x: 60, y: 250, w: 900, h: 600 }; // headroom above the head; ideally a box from the plan (faces.json)
    case "split":
      return { x: 60, y: 220, w: 900, h: 660 }; // above the speaker (top of the video — y 900); the same zone as in visual_plan.py validate
    case "panel":
      return (s.side ?? "left") === "left" ? { x: PANEL_W + 40, y: 300, w: 960 - PANEL_W - 40, h: 1100 } : { x: 60, y: 300, w: W - PANEL_W - 40 - 60, h: 1100 };
    case "window":
      return { x: 60, y: 250, w: 900, h: 720 }; // above the speaker window (y 1000)
    default:
      return { x: 60, y: 250, w: 900, h: 1200 };
  }
};

const CARD_TYPES = ["quote", "stat", "word", "cta"]; // overlay on a light card
const PLATE_TYPES = ["hook", "contrast", "list"]; // overlay: lines on plates straight over the video, the speaker keeps the frame
const PAD = { card: [28, 36], panel: [44, 40] };

/** The cut seconds of a scene's light flashes (transition "flash"), as its own timeline resolves the transitions. */
const flashes = (s: SceneSpec, bt: ResolvedTone, words: Word[], fps: number, scenesOnly: boolean, framed = false): number[] => {
  const tl = sceneTimeline(s, pickTone(s, bt), effectiveMode(s, scenesOnly, framed), fps, words, scenesOnly);
  return [...(tl.tin === "flash" ? [s.start] : []), ...(tl.tout === "flash" ? [s.start + s.dur] : [])];
};

const SceneFrame: React.FC<{ spec: SceneSpec; brand: Brand; look: Look; fonts: { heading: string; body: string }; bt: ResolvedTone;
  words: Word[]; scenesOnly: boolean; framed?: SceneFrameBox | null; textBottom?: number | null; mascotTop?: number | null }> = (p) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = p.spec;
  const fb = p.framed ?? null;
  const mode = effectiveMode(s, p.scenesOnly, !!fb);
  const tone = pickTone(s, p.bt);
  const tl = sceneTimeline(s, tone, mode, fps, p.words, p.scenesOnly);
  const S = surfaces(p.brand, p.look);
  const Comp = BY_TYPE[s.type];
  if (!Comp) {
    warnOnce(`type-${s.id}`, `kit: scene ${s.id} — type “${s.type}” is not supported, skipping`);
    return null;
  }
  if (MODES[s.type] && !MODES[s.type].includes(s.mode)) warnOnce(`mode-${s.id}`, `kit: scene ${s.id} (${s.type}) — mode ${s.mode} is not one of ${MODES[s.type].join("/")}`);
  const stage = sceneStage(s, mode, fb?.area, p.textBottom, p.mascotTop);
  const shell: SceneCtx["shell"] =
    mode === "panel" || (mode === "overlay" && CARD_TYPES.includes(s.type)) ? "card" : mode === "overlay" && PLATE_TYPES.includes(s.type) ? "plates" : "field";
  // slogan: the style's field when brand.looks[style].field is set, and the primary field in the "brand" style (accent on
  // the primary color: full-frame scenes of that style sit on it); a marker style without a field keeps the marker field.
  // A slogan in the brand style once filled the frame with the accent color.
  const sloganSurf = p.look.field || p.look.style === "brand" ? S.field : S.mark;
  const surf = s.type === "slogan" ? sloganSurf : shell === "card" ? S.card : S.field;
  const pad = shell === "card" ? (mode === "panel" ? PAD.panel : PAD.card) : [0, 0];
  const radius = p.look.style === "v2" ? 0 : 18;
  const words = p.words.filter((w) => w.end > s.start - 0.3 && w.start < s.start + s.dur);
  const c: SceneCtx = {
    spec: s, frame, fps, tl, tone, bt: p.bt, brand: p.brand, look: p.look, fonts: p.fonts, surf, surfaces: S, mode, stage,
    inner: { w: Math.floor((stage.w - 2 * pad[1]) / enterGrow(tone)), h: stage.h - 2 * pad[0] }, shell, words, radius,
  };

  const inProg = tl.L ? interpolate(frame, [0, tl.L], [0, 1], { ...clamp, easing: easeOut }) : 1;
  const pout = tl.Lout ? interpolate(frame, [tl.n - tl.Lout, tl.n], [0, 1], { ...clamp, easing: easeIn }) : 0;

  // a field over the whole frame (full) or above the speaker (slogan in split): enters by opacity or as a wipe, leaves the same way
  let field: React.ReactNode = null;
  const slogan = s.type === "slogan";
  if (mode === "full" || slogan) {
    const shutter = (k: SceneCtx["tl"]["tin"]) => k === "slide" || k === "whip" || (slogan && k === "fade");
    const x = (shutter(tl.tin) ? -(1 - inProg) * W : 0) + (shutter(tl.tout) ? pout * W : 0);
    const op = (tl.tin === "fade" && !shutter(tl.tin) ? inProg : 1) * (tl.tout === "fade" && !shutter(tl.tout) ? 1 - pout : 1);
    const h = mode === "full" ? H : 900;
    field = fb ? (
      // “framed”: the field covers the window, not the frame (the style's field is already around it)
      <div style={{ position: "absolute", left: fb.win.x, top: fb.win.y, width: fb.win.w, height: fb.win.h, overflow: "hidden", borderRadius: fb.r }}>
        <div style={{ position: "absolute", inset: 0, backgroundColor: surf.bg, opacity: op, transform: `translateX(${(x * fb.win.w) / W}px)` }} />
      </div>
    ) : <div style={{ position: "absolute", left: 0, top: 0, width: W, height: h, backgroundColor: surf.bg, opacity: op, transform: `translateX(${x}px)` }} />;
  }

  // content shell
  let shellStyle: React.CSSProperties = { position: "absolute", left: stage.x, top: stage.y, display: "flex", flexDirection: "column", boxSizing: "border-box" };
  if (shell === "card") {
    const side = (s.side ?? "left") === "left" ? 1 : -1; // panel: the card slides in from the side opposite the speaker
    const slide = mode === "panel" ? (1 - inProg) * (stage.w + 80) * side + pout * (stage.w + 80) * side : 0;
    // panel: the card is as wide as the zone, as tall as its content, centered on the zone (not an empty 1100 px sheet)
    shellStyle = {
      ...shellStyle, maxWidth: stage.w, maxHeight: stage.h, padding: `${pad[0]}px ${pad[1]}px`,
      backgroundColor: mode === "panel" ? surf.bg : alpha(surf.bg, 0.94), borderRadius: radius,
      transform: mode === "panel" ? `translateY(-50%) translateX(${slide}px)` : undefined,
      ...(mode === "panel" ? { width: stage.w, top: stage.y + stage.h / 2 } : {}),
    };
  } else {
    shellStyle = { ...shellStyle, width: stage.w, ...(mode === "overlay" ? { maxHeight: stage.h } : { height: stage.h, justifyContent: "center" }) };
  }
  // overlay: container transition (slide — an 80 px slide-in, whip — a jerk with blur); fade/cut — the content itself provides the motion
  if (mode === "overlay") {
    const tf: string[] = [];
    let op = 1;
    let blur = 0;
    if (tl.tin === "slide") {
      tf.push(`translateX(${(1 - inProg) * 80}px)`);
      op *= inProg;
    }
    if (tl.tout === "slide") {
      tf.push(`translateX(${-pout * 80}px)`);
      op *= 1 - pout;
    }
    if (tl.tin === "whip") {
      tf.push(`scale(${1 + 0.1 * (1 - inProg)})`);
      blur += 12 * (1 - inProg);
    }
    if (tl.tout === "whip") {
      tf.push(`scale(${1 + 0.08 * pout})`);
      blur += 12 * pout;
      op *= 1 - pout;
    }
    shellStyle = { ...shellStyle, opacity: op, transform: tf.length ? tf.join(" ") : shellStyle.transform, filter: blur > 0.3 ? `blur(${blur}px)` : undefined };
  }

  // "flash": a hard cut under the light flash, which SceneLayer mounts centered on the cut (LightFlash.tsx)
  return (
    <AbsoluteFill>
      {field}
      <div style={shellStyle}>
        <Comp c={c} />
      </div>
    </AbsoluteFill>
  );
};

/** Scene layer. words — speech words (captions.words): the “on a pause — cut” rule and slogan words landing on their spoken words.
 *  sceneTone — the video's scene tone (props.sceneTone): for scenes without their own tone. framed — the “framed” text area
 *  and window (ReelKit framedGeometry): scenes stay inside the window. textBottom — the voice is off camera: a full scene's
 *  text ends at this y, above the subtitles that stay on (ReelKit: subtitlesTop − VOICE_SUB_GAP). mascotTop — the brand
 *  mascot's box top and its time on screen (props.mascot): a full scene it shares the frame with ends its text above it.
 *  read — the subtitles the viewer reads (a translation has its own): the scenes' numbers are written in their language. */
export const SceneLayer: React.FC<{ scenes?: SceneSpec[] | null; brand: Brand; look: Look; words?: Word[]; scenesOnly?: boolean;
  sceneTone?: string | null; framed?: SceneFrameBox | null; textBottom?: number | null; pictureShots?: PictureShot[] | null;
  mascotTop?: { top: number; from: number; to: number } | null; read?: Pick<Captions, "words" | "language"> | null }> = (p) => {
  const { fps } = useVideoConfig();
  const fonts = useLookFonts(p.look);
  const bt = withRollTone(resolveBrandTone(p.brand), p.sceneTone);
  const list = playableScenes(p.scenes);
  const lang = numberLang(list, p.read ?? { words: p.words ?? [] });
  return (
    <>
      {list.map((s) => { const only = !!p.scenesOnly || onGraphic(p.pictureShots ?? [], s.start); return (
        <React.Fragment key={s.id}>
          <Sequence from={sceneFrames(s, fps).from} durationInFrames={sceneFrames(s, fps).frames} layout="none">
            <div data-rk={`scene:${s.id}`} style={{ display: "contents" }}>
              <SceneFrame spec={s.value ? { ...s, value: { ...s.value, lang } } : s} brand={p.brand} look={p.look} fonts={fonts} bt={bt} words={p.words ?? []} scenesOnly={only}
                framed={p.framed} textBottom={p.textBottom}
                mascotTop={p.mascotTop && s.start < p.mascotTop.to && s.start + s.dur > p.mascotTop.from ? p.mascotTop.top : null} />
            </div>
          </Sequence>
          {flashes(s, bt, p.words ?? [], fps, only, !!p.framed).map((t) => <FlashAt key={String(s.id) + "-" + String(t)} t={t} brand={p.brand} />)}
        </React.Fragment>
      ); })}
    </>
  );
};
