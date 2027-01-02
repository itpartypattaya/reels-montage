# -*- coding: utf-8 -*-
"""White balance measured, not judged by eye: the channel gains for look.correct (before the LUT) that make the grays
of the GRADED video neutral.

    python scripts/balance.py edit/<id> [--frames 6] [--write] [--json]
    python scripts/balance.py edit/<id> --ref [SOURCE:]SECOND,X,Y,W,H [--ref ...] [--write]
    python scripts/balance.py edit/<id> --still [SOURCE:]SECOND        (the frame to find a --ref box on)

Why the graded result and not the source: a LUT shifts the balance of whatever goes into it, and on a warm face the
shift is easy to miss. Real case: a 720p phone video on an overcast balcony, brand LUT at 60%: the LUT pulled blue
down and the video read yellow (mean R/B 1.27, near-gray pixels R 183 G 180 B 177). A correction before the LUT,
colorchannelmixer rr 0.96 bb 1.05, gave R/B 1.15 and natural skin, the white wall neutral; bb 1.08 already turned
the picture cool and magenta. On the same video this script suggests rr 0.97 bb 1.06 (6 frames): R/B 1.15.

Automatic mode (how it works; seconds: everything runs on one small still, not on the video):
  • N frames spread evenly over the kept ranges of cut.json, each scaled the way cut.py scales its source, then to
    360 px wide, side by side in one still;
  • the still goes through the same chain as the rough cut (cut.py: correction, LUT at lut_mix, grade) with a
    candidate colorchannelmixer at the front of look.correct; other filters already there (exposure, a green-cast
    fix) stay after it, and a previous colorchannelmixer with only rr/gg/bb is replaced;
  • measured on the graded still at half size: mean RGB, mean R/B and the near-gray pixels of that candidate's result
    (60 < max < 235 and max − min < 0.18·max: walls, overcast sky, white and gray clothes, paper);
  • the goal: near-gray neutral, |B − R| ≤ 2 and |G − (R+B)/2| ≤ 2 levels of 255; within that tolerance a mild pull
    of the overall R/B toward 1 (skin and warm surfaces keep the whole frame warmer than its grays), an unchanged
    brightness and the smallest gains decide; gg moves only when a green or magenta cast is left after rr and bb;
    every gain within 0.90..1.12, in steps of 0.01 (a gain that ends on that edge is reported: the cast may need more
    than a balance fix);
  • a candidate counts only while its measurement stays the same kind of measurement: at least 70% of the near-gray
    share of the picture with no fix (and at least 1% of the pixels). A correction moves pixels in and out of the
    near-gray set; one that pushes the dominant gray object out "wins" on a small random rest;
  • the direction is checked: a suggestion that makes the picture cooler while it already reads cool (mean R/B below
    1, or near-gray B > R), or warmer while its grays read warm, is refused, with a pointer to --ref;
  • two probe gains give a linear model and its answer is the start; then a search in steps of 0.01 on measured
    candidates (the near-gray set changes with every candidate, so the model alone is not trusted): about 10-20
    runs over the still. Grays already neutral and a best fix of one step: no fix (one step is within the noise of
    the 8-bit chain and differs between ffmpeg builds).
Real case for the share and direction checks: an interview at a laptop in front of panoramic windows (sky, sea,
glass: mean R/B 0.72, the white T-shirt the main near-gray object, 11% of the pixels). Without them the search
suggested rr 0.90 bb 1.04: the T-shirt turned so blue it left the near-gray set (11% -> 4%), the rest read "neutral",
and the picture got colder (R/B 0.61). A correction by the T-shirt by hand went the other way: rr 1.08 gg 0.97 bb 0.90.

Reference patch (--ref, the eyedropper): when the frame is dominated by colored light (sky or sea through windows,
neon, a colored wall, mixed daylight and lamps) its near-gray pixels are not a reliable reference; name an object
known to be white or gray instead: a white T-shirt or shirt, a white or gray wall, paper, a gray card, a white
laptop (not skin, not the sky, not a window, not a clipped highlight). --ref SECOND,X,Y,W,H: the source second and a
box in the frame as cut.py scales that source (1080x1920 for a vertical video); with several sources, SOURCE:SECOND
(the source name in cut.json) or a second inside a kept range of only one source. Several --ref are averaged, each
with the same weight (a shaded and a lit part of the same shirt is a good pair). The gains (rr, gg, bb) make the
patch's mean neutral after the full chain (LUT included) with its brightness kept. Find the box on the still that
--still [SOURCE:]SECOND writes (edit/<id>/verify/still-<source>-<second>.png, scaled as cut.py scales that source, its size
printed): a frame grabbed from the source itself is at the source's own size (720x1280 for a 720p phone video), and a
box measured on it lands on another object of the 1080x1920 frame.

Prints the measurements with no balance fix, with the current look.correct and with the suggestion (with --ref: the
patch numbers too), and the suggested "correct" string; writes edit/<id>/verify/balance.png (rows: the same frames
with no fix, current, suggested; the reference frames first, the patch marked; needs Pillow, otherwise numbers
only): look at the grays and the skin. --write puts the suggestion into cut.json -> look.correct (other fields kept);
then rebuild the rough cut with cut.py. Fewer than 1% near-gray pixels: no automatic suggestion, use --ref.
"""
import argparse, json, math, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cut import key_lead, load_cut, lut_inputs, split_filters, stands, to_sdr, video_graph
from reels_common import (PHOTO_EXT, edit_dir, editing_json, file_mark, local_media_args, photo_file, photo_input, project_root, rel,
                          utf8_stdio, warn)
from reels_common import probe as media_probe

TILE_W = 360            # px: each frame's width in the measured still
SHEET_W = 1600          # px: the comparison image's width at most
LIMITS = (0.90, 1.12)   # gains beyond this are not a balance fix: the source needs another correction
TOL = 2.0               # near-gray |B − R| and |G − (R+B)/2| that read as neutral, levels of 255
GRAY_MIN = 0.01         # share of near-gray pixels below which the measurement means nothing
KEEP = 0.7              # a candidate keeps at least this part of the uncorrected near-gray share (see enough())
TURN = 0.01             # relative change of the mean R/B that counts as a move in the direction check
PROBE = 0.04            # gain step for the linear model: wide enough to average the noise of the near-gray set
MEAN_PULL = 0.08        # weight of the overall warmth, 100·ln(R/B), within the tolerance (see score())
BRIGHTNESS = 1.0        # weight of the brightness change, 100·ln(Y/Y0): a balance fix keeps the exposure
SIZE = 0.2              # weight of each gain's distance from 1 (in %): the smallest correction that does the job
GG_SIZE = 0.6           # gg costs more: it moves only for a green or magenta cast
FIXED = 1e4             # the weight that keeps a gain at 1
MOVES = 12              # steps of the measured search
STEP = 0.01             # the search's step: one step on grays already neutral is measurement noise (see balance())
BIG = 1e6               # the score of a candidate whose grays are off neutral: worse than any neutral one
REF_HINT = ("balance on a known white or gray object instead: balance.py {edit} --ref SECOND,X,Y,W,H (a white "
            "T-shirt or shirt, a white or gray wall, paper, a gray card; not skin, the sky, a window or a clipped "
            "highlight), or by eye on stills by the whites and the skin")


def ffmpeg(args, capture=False):
    r = subprocess.run(local_media_args(["ffmpeg", "-v", "error", "-y", *map(str, args)]), capture_output=True)
    if r.returncode != 0:
        sys.exit("ffmpeg failed:\n" + r.stderr.decode("utf-8", "replace")[-1500:])
    return r.stdout if capture else None


def look_key(look):
    """What a measurement depends on: the LUT, its strength, the grade and the rest of look.correct (the balance gain
    left out). balance.py --write records it in cut.json -> balance.look; cut.py measures again when it changes."""
    look = look if isinstance(look, dict) else {}
    rest = ",".join(f for f in split_filters(look.get("correct") or "") if not is_gain_mixer(f))
    return json.dumps([look.get("lut"), look.get("lut_mix"), look.get("grade"), rest], ensure_ascii=False)


def frames_key(cut):
    """Which frames a measurement saw: the sources (files) with the scale mode of cut.json, and the kept ranges.
    -> (sources, ranges) signatures. The scale is in the sources signature (review 2026-10-18, Codex on GitHub): "auto" crops a
    non-9:16 source to 1080x1920 and "none" keeps it whole, so the pixels and a --ref box's coordinates change.
    With a picture block the frames are those of the picture shots: the blocks and the places with a look of their
    own (measured apart, --source) are in the ranges signature; a source's own look is not in the sources signature, so
    a correction written into one place does not stale the video's mark. A cut list without a picture block keeps the
    signatures it always had (a mark written before stays valid)."""
    src = cut.get("sources") or cut.get("source")
    if isinstance(src, dict):
        src = {k: ({x: y for x, y in v.items() if x != "look"} if isinstance(v, dict) else v) for k, v in src.items()}
    rng = [[r.get("source"), r.get("start"), r.get("end")] for r in (cut.get("ranges") or []) if isinstance(r, dict)]
    sig = json.dumps({"sources": src, "scale": cut.get("scale", "auto")}, sort_keys=True, ensure_ascii=False)
    if not cut.get("picture"):
        return sig, json.dumps(rng, ensure_ascii=False)
    own = sorted(k for k, v in (cut.get("sources") or {}).items() if isinstance(v, dict) and v.get("look"))
    return sig, json.dumps({"ranges": rng, "picture": cut["picture"], "own_look": own}, sort_keys=True, ensure_ascii=False)


def inputs_key(cut, e, project, speed=None):
    """What the measured pixels came from besides the settings: the size of every source file and the LUT image itself
    (another take under the same name, a brand LUT that changed), the places with a look of their own, and, with a
    picture block, the speed (it moves the seconds a shot shows). Review 2026-12-19: none of these started a new
    measurement."""
    import hashlib
    from cut import norm_look, resolve
    files, marks, own, hdr = {}, {}, [], []
    for name, sv in (cut.get("sources") or {}).items():
        sv = sv if isinstance(sv, dict) else {"file": sv}
        p = resolve(sv.get("file") or "", project, e)
        files[name], marks[name] = (p.stat().st_size, file_mark(p)) if p.is_file() else (None, None)
        hdr += [name] if p.is_file() and to_sdr(p, media_probe(p)) else []
        own += [name] if sv.get("look") else []
    look = cut.get("look") if isinstance(cut.get("look"), dict) else {}
    lut = norm_look(look, e, project)["lut"] if look.get("lut") else None
    more = {"hdr": sorted(hdr)} if hdr else {}  # converted since 1.47: gains measured on the raw HDR values tint the picture
    return json.dumps({**more, "files": files, "marks": marks, "lut": hashlib.sha1(Path(lut).read_bytes()).hexdigest()[:12] if lut else None,
                       "own_look": sorted(own), "speed": [cut.get("speed"), speed] if cut.get("picture") else None},
                      sort_keys=True, ensure_ascii=False)


def inputs_same(mark, look, now):
    """Does the mark's measurement still stand for these inputs? A mark made before 1.41 has none: it stands, except
    under a LUT at partial strength, which was laid on at the opposite strength then, and for an HDR source."""
    if "inputs" in mark:
        was, is_ = json.loads(mark["inputs"]), json.loads(now)
        if "marks" not in was:  # before 1.49: the sizes alone, and two takes of an uncompressed camera have one size
            is_.pop("marks", None)
        return was == is_
    from cut import LUT_MIX
    if "hdr" in json.loads(now):
        return False
    return not look.get("lut") or float(look.get("lut_mix", LUT_MIX)) >= 0.999


def sound_only_source(sv):
    """A recorded voice (sound, no picture): it has no frame to measure."""
    return sv["info"].get("w") is None and bool(sv["info"].get("has_audio"))


def picture_windows(c, source=None):
    """The source windows the picture shows, in the video's order: [(source, start, end)]. Without a picture of its own,
    the kept ranges (a sound-only recording has no frame to measure); with one, the picture shots (cut_picture.py; a
    photo is one window of no length, the background none). source: only that place's windows; None: the places
    without a look of their own (they take the video's look)."""
    if not c.get("own_picture"):
        # where the last picture stands on under a longer sound (cut.py stands) there is no other frame to measure
        over = lambda r: c["sources"][r["source"]]["info"]["dur"] - 1.5 / c["fps"]  # noqa: E731
        out = [(r["source"], min(r["start"], over(r)), min(r["end"], over(r)) if stands(c["sources"][r["source"]], r["end"]) else r["end"])
               for r in c["ranges"] if not sound_only_source(c["sources"][r["source"]])]
    else:
        import cut_picture
        from cut import load_words, timeline
        words = load_words(c)
        segments, captions, total = timeline(c, words)
        try:
            shots, _ = cut_picture.resolve(c, segments, captions, total)
        except cut_picture.PictureError as x:
            sys.exit(f"cut.json: {x}")
        out = [(g["source"], g["src_start"], g["src_end"] if g["kind"] == "video" else g["src_start"])
               for g in shots if g["kind"] in ("video", "photo")]
    if source is not None:
        return [w for w in out if w[0] == source]
    return [w for w in out if not c["sources"][w[0]].get("look")]


def is_gain_mixer(f):
    """colorchannelmixer with only rr/gg/bb set: a balance fix (this script's own, or one made by hand)."""
    name, _, args = f.partition("=")
    keys = [a.partition("=")[0].strip() for a in args.split(":") if a.strip()]  # a positional value is not a name
    return name.strip() == "colorchannelmixer" and bool(keys) and all(k in ("rr", "gg", "bb") for k in keys)


def mixer(g):
    """The colorchannelmixer for gains (rr, gg, bb); empty when all are 1."""
    parts = [f"{k}={v:.2f}" for k, v in zip(("rr", "gg", "bb"), g) if abs(v - 1) > 1e-9]
    return "colorchannelmixer=" + ":".join(parts) if parts else ""


def correct_with(g, rest):
    return ",".join(filter(None, [mixer(g), rest]))


def frame_times(c, n, windows=None):
    """n moments spread evenly over the kept ranges (or the given windows: picture_windows), in the video's order:
    [(source, source second)]. A photo's window has no length: it is measured once, at its only frame."""
    wins = windows if windows is not None else [(r["source"], r["start"], r["end"]) for r in c["ranges"]]
    out = [(name, a) for name, a, b in wins if b <= a]  # photos
    moving = [(name, a, b) for name, a, b in wins if b > a]
    total = sum(b - a for _, a, b in moving)
    for k in range(n if moving else 0):
        pos = (k + 0.5) * total / n
        for name, a, b in moving:
            d = b - a
            if pos <= d:
                out.append((name, a + pos))
                break
            pos -= d
    return out


def seek(sv, t):
    """ffmpeg's input seek for a frame at source second t: none on a photo (it has one frame)."""
    return [] if Path(sv["path"]).suffix.lower() in PHOTO_EXT else ["-ss", f"{t:.3f}"]


def frame_input(sv, t):
    """The source as ffmpeg's input for its frame at second t. A HEIC is read through its upright JPEG, as cut.py
    reads it (reels_common.photo_file): ffmpeg refuses a filter on a tiled HEIC itself (Codex review of PR #63)."""
    lead = key_lead(sv["path"], sv.get("info"), t)
    if lead:  # opened earlier, at a key frame, and read up to t
        return ["-ss", f"{t - lead:.3f}", "-i", sv["path"], "-ss", f"{lead:.3f}"]
    return [*seek(sv, t), "-i", photo_file(sv["path"])]


def upright(sv):
    """The filter that turns a phone photo upright where this ffmpeg does not do it itself, as cut.py shows it ("")."""
    return photo_input(sv["path"])[1] if Path(sv["path"]).suffix.lower() in PHOTO_EXT else ""


def frame_size(sv):
    """The frame size after cut.py's scaling of this source (cut.py load_cut: a cutaway takes the speaker's frame, which
    is 1920x1080 in a framed video, not always 1080x1920)."""
    return sv["size"]


def ref_source(label, spec, source_id, sec, t, c):
    """The source name of a --ref or --still: SOURCE given, the only source, or the one whose kept range holds second t."""
    if source_id and source_id not in c["sources"]:
        sys.exit(f"{label} {spec!r}: no source {source_id!r} in cut.json (sources: {', '.join(c['sources'])})")
    if source_id:
        return source_id
    inside = sorted({r["source"] for r in c["ranges"] if r["start"] <= t <= r["end"]
                     and not sound_only_source(c["sources"][r["source"]])})
    if len(c["sources"]) == 1:
        return next(iter(c["sources"]))
    if len(inside) == 1:
        return inside[0]
    sys.exit(f"{label} {spec!r}: several sources; name one as SOURCE:{sec} (sources: {', '.join(c['sources'])})")


def write_still(c, spec, out_dir):
    """--still [SOURCE:]SECOND: the source frame at that second, scaled as cut.py scales it, as a PNG -> (path, w, h)."""
    source_id, _, sec = spec.strip().rpartition(":")
    try:
        t = float(sec)
    except ValueError:
        sys.exit(f"--still {spec!r}: expected [SOURCE:]SECOND")
    source_id = ref_source("--still", spec, source_id, sec, t, c)
    sv = c["sources"][source_id]
    if not 0 <= t <= float(sv["info"].get("dur") or 0) and seek(sv, 0):
        sys.exit(f"--still {spec!r}: second {t} is outside the source {source_id!r}")
    out_dir.mkdir(parents=True, exist_ok=True)
    f = out_dir / f"still-{source_id}-{t:.2f}.png"
    ffmpeg([*frame_input(sv, t), "-frames:v", "1", "-vf",
            ",".join(filter(None, [upright(sv), sv["scale"], to_sdr(sv["path"], sv["info"]), "setsar=1"])), f])
    return (f, *frame_size(sv))


def parse_ref(spec, c):
    """--ref [SOURCE:]SECOND,X,Y,W,H -> {source, t, box}; the box rounded to even numbers (yuv420p keeps 2x2 chroma
    blocks inside the patch). Without SOURCE: the only source, or the one whose kept range holds that second."""
    parts = [p.strip() for p in spec.split(",")]
    if len(parts) != 5:
        sys.exit(f"--ref {spec!r}: expected [SOURCE:]SECOND,X,Y,W,H")
    source_id, _, sec = parts[0].rpartition(":")
    try:
        t = float(sec)
        x, y, w, h = (int(round(float(v))) for v in parts[1:])
    except ValueError:
        sys.exit(f"--ref {spec!r}: SECOND, X, Y, W, H must be numbers")
    source_id = ref_source("--ref", spec, source_id, sec, t, c)
    sv = c["sources"][source_id]
    fw, fh = frame_size(sv)
    x, y = x - x % 2, y - y % 2
    w, h = w - w % 2, h - h % 2
    if w < 4 or h < 4 or x < 0 or y < 0 or x + w > fw or y + h > fh:
        sys.exit(f"--ref {spec!r}: the box must lie inside the {fw}x{fh} frame and be at least 4x4 px")
    if not 0 <= t <= float(sv["info"].get("dur") or 0) and seek(sv, 0):
        sys.exit(f"--ref {spec!r}: second {t} is outside the source {source_id!r}")
    return {"source": source_id, "t": t, "box": (x, y, w, h)}


def make_still(c, times, tmp):
    """The frames scaled as cut.py scales the source, then to TILE_W, side by side in one PNG."""
    files = []
    for k, (name, t) in enumerate(times):
        sv = c["sources"][name]
        vf = ",".join(filter(None, [upright(sv), sv["scale"], to_sdr(sv["path"], sv["info"]), f"scale={TILE_W}:-2:flags=area", "setsar=1"]))
        f = tmp / f"frame{k}.png"
        ffmpeg([*frame_input(sv, t), "-frames:v", "1", "-vf", vf, f])
        files.append(f)
    still = tmp / "still.png"
    stack = "".join(f"[{k}:v]" for k in range(len(files))) + f"hstack=inputs={len(files)}" if len(files) > 1 else "null"
    ffmpeg([*sum((["-i", f] for f in files), []), "-filter_complex", stack, "-frames:v", "1", still])
    return still


def make_patches(c, refs, tmp):
    """The reference boxes cut from their frames at full size, side by side (padded to one height) in one PNG:
    the patch still and the column where each patch starts."""
    files, offsets, x0 = [], [], 0
    for k, r in enumerate(refs):
        sv = c["sources"][r["source"]]
        x, y, w, h = r["box"]
        f = tmp / f"patch{k}.png"
        vf = ",".join(filter(None, [upright(sv), sv["scale"], to_sdr(sv["path"], sv["info"]), "setsar=1", f"crop={w}:{h}:{x}:{y}"]))
        ffmpeg([*frame_input(sv, r["t"]), "-frames:v", "1", "-vf", vf, f])
        files.append(f)
        offsets.append(x0)
        x0 += w
    hmax = max(r["box"][3] for r in refs)
    pads = "".join(f"[{k}:v]pad={r['box'][2]}:{hmax}:0:0:black[p{k}];" for k, r in enumerate(refs))
    stack = pads + "".join(f"[p{k}]" for k in range(len(refs))) + (f"hstack=inputs={len(refs)}" if len(refs) > 1 else "null")
    still = tmp / "patches.png"
    ffmpeg([*sum((["-i", f] for f in files), []), "-filter_complex", stack, "-frames:v", "1", still])
    return still, offsets, x0


# filters that change the frame's geometry or draw pixels of their own: a band a grade pads under the picture (the
# framed format's field color), a crop, a scale, a drawn box. They are left out of the measurement (geometry_free).
# zscale stays: it also converts the transfer, the matrix and the range (Codex review: a tonemap between two zscale
# steps would be measured without them).
GEOMETRY = {"pad", "crop", "scale", "rotate", "transpose", "drawbox", "drawgrid", "drawtext", "fillborders",
            "tpad", "zoompan", "setsar", "setdar"}


def geometry_free(chain):
    """A filter chain without the filters that change the frame's geometry or draw on it (GEOMETRY). The balance is
    measured on the source's own pixels: English test talk, look.grade "pad=iw:ih*1638/1080:0:0:color=0x121316" put a
    band of the field's color under the picture; a cream band of another brand read as a warm cast and gave a false
    gain (the workaround was "balance": false). Color filters keep their place in the chain."""
    return ",".join(f for f in split_filters(chain) if f.partition("=")[0].strip().lower() not in GEOMETRY)


def graded(c, still, correct, png=None, half=True):
    """The still through cut.py's video chain with this correction: raw RGB (at half size unless half=False), or a
    PNG at full size. The grade's and the correction's geometry filters are left out (geometry_free): the pixels a pad
    adds are not the video's."""
    cc = dict(c, correct=geometry_free(correct), grade=geometry_free(c.get("grade")))
    graph = video_graph(cc, {"scale": ""}, 1.0)
    args = ["-i", still, *lut_inputs(cc), "-filter_complex"]
    if png:
        return ffmpeg([*args, graph, "-map", "[v]", "-frames:v", "1", png])
    graph += ";[v]" + ("scale=trunc(iw/4)*2:trunc(ih/4)*2:flags=area," if half else "") + "format=rgb24[m]"
    return ffmpeg([*args, graph, "-map", "[m]", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture=True)


def luma(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def stats(raw):
    """Mean RGB, R/B and luma of the graded still, and the mean RGB and share of its near-gray pixels."""
    n = len(raw) // 3
    mean = [sum(raw[k::3]) / n for k in range(3)]
    sr = sg = sb = cnt = 0
    for (r, g, b), k in Counter(zip(raw[0::3], raw[1::3], raw[2::3])).items():
        mx = max(r, g, b)
        if 60 < mx < 235 and mx - min(r, g, b) < 0.18 * mx:
            sr, sg, sb, cnt = sr + r * k, sg + g * k, sb + b * k, cnt + k
    return {"mean": mean, "rb": mean[0] / max(mean[2], 1e-6), "y": luma(mean),
            "gray": [sr / cnt, sg / cnt, sb / cnt] if cnt else None, "share": cnt / n}


def patch_stats(raw, refs, offsets, width):
    """Mean RGB of each reference patch in the graded patch still (a 2 px margin: a sharpening grade spreads the
    padding into the edge), their average (each patch the same weight) as "gray", and the share of clipped pixels."""
    rows = []
    for r, x0 in zip(refs, offsets):
        _, _, w, h = r["box"]
        m = min(2, w // 4, h // 4)
        s, n, clip = [0, 0, 0], 0, 0
        for yy in range(m, h - m):
            base = (yy * width + x0) * 3
            for xx in range(m, w - m):
                p = raw[base + xx * 3: base + xx * 3 + 3]
                s = [a + b for a, b in zip(s, p)]
                clip += max(p) >= 250
                n += 1
        rows.append({"rgb": [v / n for v in s], "clip": clip / n})
    gray = [sum(p["rgb"][k] for p in rows) / len(rows) for k in range(3)]
    return {"gray": gray, "y": luma(gray), "patches": rows, "clip": max(p["clip"] for p in rows), "share": 1.0}


def cast(m):
    """Near-gray B − R (blue/yellow) and G − (R+B)/2 (green/magenta), levels of 255: 0 = neutral."""
    r, g, b = m["gray"] or (0, 0, 0)
    return [b - r, g - (r + b) / 2]


def errors(m, y0):
    """What the solver drives to 0: the near-gray cast, the overall warmth 100·ln(R/B) and the brightness change
    100·ln(Y/Y0) against the picture with no fix."""
    return cast(m) + [100 * math.log(max(m["rb"], 1e-6)), 100 * math.log(max(m["y"], 1e-6) / max(y0, 1e-6))]


def enough(m, share0=0.0):
    """Enough near-gray pixels to mean anything, checked for every candidate: at least GRAY_MIN of the pixels and at
    least KEEP of the share with no fix (share0). A correction moves pixels in and out of the near-gray set; a
    candidate that pushes most of them out reads "neutral" on a random rest (T2: the blue-lit white T-shirt left the
    set at rr 0.90, 11% -> 4%, and the colder picture won)."""
    return m["gray"] is not None and m["share"] >= max(GRAY_MIN, KEEP * share0)


def ok(m, share0=0.0):
    return enough(m, share0) and all(abs(x) <= TOL for x in cast(m))


def weights(pull):
    return [1.0, 1.0, math.sqrt(pull), math.sqrt(BRIGHTNESS)]


def score(g, m, y0, sizes, share0=0.0):
    """Lower is better. Neutral grays (within TOL) beat everything else; among them the overall warmth, the
    brightness change and the size of the gains decide; without them, the smallest cast."""
    if not ok(m, share0):
        return BIG + sum(x * x for x in cast(m)) if enough(m, share0) else 2 * BIG
    e = [w * x for w, x in zip(weights(MEAN_PULL), errors(m, y0))]
    return sum(x * x for x in e) + sum((w * 100 * (x - 1)) ** 2 for w, x in zip(sizes, g) if w < FIXED)


def wrong_way(base, m):
    """Why a suggestion goes the wrong way, or None. A picture that already reads cool (mean R/B below 1: nothing
    in a person's frame but the light or a colored backdrop makes it blue; or its near-gray pixels blue) must not get
    cooler; one whose near-gray pixels read warm must not get warmer. A mean R/B above 1 alone is no cast: skin and
    warm surfaces keep a balanced frame warm (the balcony case: 1.15 when right)."""
    b_r = cast(base)[0] if base["gray"] else 0.0
    cool = base["rb"] < 1 or b_r > TOL
    warm = b_r < -TOL
    if cool and m["rb"] < base["rb"] * (1 - TURN):
        return f"it makes the picture cooler (mean R/B {base['rb']:.2f} -> {m['rb']:.2f}) while it already reads cool"
    if warm and m["rb"] > base["rb"] * (1 + TURN):
        return f"it makes the picture warmer (mean R/B {base['rb']:.2f} -> {m['rb']:.2f}) while its grays read warm"
    return None


def solve3(a, b):
    """a·x = b for a 3x3 system (Gaussian elimination with pivoting)."""
    m = [row[:] + [v] for row, v in zip(a, b)]
    for i in range(3):
        p = max(range(i, 3), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        if abs(m[i][i]) < 1e-12:
            return [0.0, 0.0, 0.0]
        for r in range(3):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    return [m[i][3] / m[i][i] for i in range(3)]


def clamp(g):
    return tuple(round(min(LIMITS[1], max(LIMITS[0], x)), 2) for x in g)


def model_step(g, m, y0, jac, sizes):
    """The gains that make the grays neutral on the linear model around the measured point g (the smallest such
    gains, the brightness kept), rounded to 0.01: where the measured search starts."""
    w = weights(0.0)
    e = [wi * x for wi, x in zip(w, errors(m, y0))]
    j = [[wi * x for x in row] for wi, row in zip(w, jac)]
    reg = [(s * 100) ** 2 for s in sizes]
    a = [[sum(row[r] * row[c] for row in j) + (reg[r] if r == c else 0) for c in range(3)] for r in range(3)]
    b = [-sum(row[r] * ek for row, ek in zip(j, e)) - reg[r] * (g[r] - 1) for r in range(3)]
    return clamp(x + dx for x, dx in zip(g, solve3(a, b)))


def balance(c, still):
    """Measure with no fix, probe, solve, search. Returns (the rest of look.correct, base, current or None, the best
    gains or None, {gains: measurement})."""
    rest = ",".join(f for f in split_filters(c["correct"]) if not is_gain_mixer(f))
    seen = {}

    def measure(g):
        if g not in seen:
            seen[g] = stats(graded(c, still, correct_with(g, rest)))
        return seen[g]

    one = (1.0, 1.0, 1.0)
    base = measure(one)
    current = stats(graded(c, still, c["correct"])) if c["correct"] != rest else None
    if base["share"] < GRAY_MIN:
        return rest, base, current, None, seen
    y0, share0 = base["y"], base["share"]
    e0 = errors(base, y0)
    jac = [[0.0] * 3 for _ in range(4)]

    def probe(k):
        m = measure(clamp(1 + PROBE if i == k else 1.0 for i in range(3)))
        if m["gray"]:
            for i, v in enumerate(errors(m, y0)):
                jac[i][k] = (v - e0[i]) / PROBE

    def search(g, axes, sizes):
        """Steps of 0.01 while a measured neighbor scores better: the near-gray set changes with every candidate,
        so the model only gives the start."""
        for _ in range(MOVES):
            near = [g] + [clamp(x + d if i == k else x for i, x in enumerate(g)) for k in axes for d in (-0.01, 0.01)]
            best = min(near, key=lambda h: score(h, measure(h), y0, sizes, share0))
            if best == g:
                break
            g = best
        return g

    # rr and bb first: a warm or cool cast; gg only when a green or magenta cast is left after them
    sizes = (SIZE, FIXED, SIZE)
    probe(0)
    probe(2)
    g = search(model_step(one, base, y0, jac, sizes), (0, 2), sizes)
    if not ok(seen[g], share0) and abs(cast(seen[g])[1]) > TOL:
        sizes = (SIZE, GG_SIZE, SIZE)
        probe(1)
        g = search(model_step(g, seen[g], y0, jac, sizes), (0, 1, 2), sizes)
    best = min(seen, key=lambda h: score(h, seen[h], y0, sizes, share0))
    # grays already neutral and a best fix of one step (0.01): below what the 8-bit chain measures, so no fix. CI on
    # macOS suggested bb 1.01 for a neutral source (the mild pull of a warm frame's R/B within the tolerance), while on
    # Windows the same step moved R/B the wrong way: the suggestion depended on the ffmpeg build, not on the picture
    if best != one and ok(base, share0) and all(abs(x - 1) <= STEP + 1e-9 for x in best):
        best = one
    return rest, base, current, best, seen


def balance_ref(c, patches, refs, offsets, width):
    """Gains (rr, gg, bb) that make the reference patches' mean neutral after the full chain, brightness kept:
    Newton steps on probed gains (the LUT bends the response), then steps of 0.01 on measured candidates.
    Returns (rest, base, current or None, best gains, {gains: patch measurement})."""
    rest = ",".join(f for f in split_filters(c["correct"]) if not is_gain_mixer(f))
    seen = {}

    def measure(g):
        if g not in seen:
            seen[g] = patch_stats(graded(c, patches, correct_with(g, rest), half=False), refs, offsets, width)
        return seen[g]

    one = (1.0, 1.0, 1.0)
    base = measure(one)
    current = patch_stats(graded(c, patches, c["correct"], half=False), refs, offsets, width) \
        if c["correct"] != rest else None
    y0 = base["y"]

    def err(m):
        return cast(m) + [100 * math.log(max(m["y"], 1e-6) / max(y0, 1e-6))]

    def cost(g):
        return sum(x * x for x in err(measure(g))) + 1e-3 * sum((100 * (x - 1)) ** 2 for x in g)

    g = one
    for _ in range(3):
        e = err(measure(g))
        if all(abs(x) <= TOL / 4 for x in e[:2]):
            break
        jac = [[0.0] * 3 for _ in range(3)]
        for k in range(3):
            d = PROBE if g[k] + PROBE <= LIMITS[1] else -PROBE
            h = tuple(x + d if i == k else x for i, x in enumerate(g))
            m = measure(h)  # not rounded: the probe is a measurement, not a candidate
            for i, v in enumerate(err(m)):
                jac[i][k] = (v - e[i]) / d
        nxt = clamp(x + dx for x, dx in zip(g, solve3(jac, [-x for x in e])))
        if nxt == g:
            break
        g = nxt
    for _ in range(MOVES):
        near = [g] + [clamp(x + d if i == k else x for i, x in enumerate(g)) for k in range(3) for d in (-0.01, 0.01)]
        best = min(near, key=cost)
        if best == g:
            break
        g = best
    return rest, base, current, g, seen


def row(label, m):
    e = cast(m)
    gray = " ".join(f"{v:5.1f}" for v in m["gray"]) + f"  {m['share']:4.0%}  {e[0]:+5.1f}  {e[1]:+5.1f}" \
        if m["gray"] else "  -"
    return f"  {label:<15}" + " ".join(f"{v:5.1f}" for v in m["mean"]) + f"  {m['rb']:4.2f}   {gray}"


def patch_row(label, p):
    e = cast(p)
    each = "  ".join(" ".join(f"{v:5.1f}" for v in q["rgb"]) for q in p["patches"])
    return f"  {label:<15}{each}   B-R {e[0]:+5.1f}  G-(R+B)/2 {e[1]:+5.1f}"


def comparison(c, still, rows, out, marks=()):
    """The graded frames, one row per correction, labeled with its numbers: what the numbers mean, for the eye.
    marks: (tile, (x, y, w, h) in the frame, frame width): the reference patches, outlined on every row."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        warn("Pillow is not installed for this Python: no comparison image, numbers only (pip install Pillow)")
        return None
    try:
        font = ImageFont.load_default(size=18)
    except TypeError:  # Pillow before 10.1: the small bitmap font
        font = ImageFont.load_default()
    ims = []
    for k, (label, correct, m, p) in enumerate(rows):
        f = Path(still).with_name(f"row{k}.png")
        graded(c, still, correct, png=f)
        with Image.open(f) as src:
            im = src.convert("RGB")
        d = ImageDraw.Draw(im)
        for tile, (x, y, w, h), fw in marks:
            s = TILE_W / fw
            box = (tile * TILE_W + x * s, y * s, tile * TILE_W + (x + w) * s, (y + h) * s)
            d.rectangle(box, outline=(255, 0, 255), width=3)
        if im.width > SHEET_W:  # small enough to open and to read in one look
            im = im.resize((SHEET_W, round(im.height * SHEET_W / im.width)), Image.LANCZOS)
        e = cast(m)
        text = f"{label}: R/B {m['rb']:.2f}" + (f", gray B-R {e[0]:+.1f}, G-(R+B)/2 {e[1]:+.1f}" if m["gray"] else "")
        if p:
            q = cast(p)
            text += f", patch B-R {q[0]:+.1f}, G-(R+B)/2 {q[1]:+.1f}"
        text += f"   {correct}" if correct else ""
        d = ImageDraw.Draw(im)
        box = d.textbbox((8, 6), text, font=font)
        d.rectangle((0, 0, box[2] + 8, box[3] + 6), fill=(0, 0, 0))
        d.text((8, 6), text, fill=(255, 255, 255), font=font)
        ims.append(im)
    sheet = Image.new("RGB", (max(i.width for i in ims), sum(i.height for i in ims)))
    y = 0
    for im in ims:
        sheet.paste(im, (0, y))
        y += im.height
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def as_json(label, correct, m, p=None):
    out = {"label": label, "correct": correct, "mean": [round(v, 1) for v in m["mean"]], "rb": round(m["rb"], 3),
           "gray": [round(v, 1) for v in m["gray"]] if m["gray"] else None, "share": round(m["share"], 3),
           "cast": [round(v, 2) for v in cast(m)] if m["gray"] else None}
    if p:
        out["patch"] = {"rgb": [round(v, 1) for v in p["gray"]], "cast": [round(v, 2) for v in cast(p)],
                        "patches": [[round(v, 1) for v in q["rgb"]] for q in p["patches"]]}
    return out


def stamp(e, project, speed, mode, result):
    """cut.json -> balance: what this look was measured for (cut.py auto_balance compares it)."""
    with editing_json(e / "cut.json", {}) as cut:
        if cut.get("balance") is not False:
            srcs, rngs = frames_key(cut)
            cut["balance"] = {"look": look_key(cut.get("look")), "sources": srcs, "ranges": rngs,
                              "inputs": inputs_key(cut, e, project, speed), "mode": mode, "result": result}


def main():
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edit", help="the video folder, edit/<id>, with cut.json")
    ap.add_argument("--frames", type=int, default=6, help="frames to measure, spread over the kept ranges (1..12, default 6)")
    ap.add_argument("--ref", action="append", default=[], metavar="[SOURCE:]SECOND,X,Y,W,H",
                    help="a white or gray object as the reference: source second and a box in the frame as cut.py "
                         "scales that source (1080x1920 for a vertical video); several allowed, averaged")
    ap.add_argument("--still", metavar="[SOURCE:]SECOND",
                    help="only write the frame at that source second, scaled as cut.py scales it, to find a --ref box on")
    ap.add_argument("--source", metavar="NAME",
                    help="measure one place on its own (a picture source with a light of its own: an office and a "
                         "sunset are not one balance) and write into cut.json -> sources.NAME.look.correct; a --ref "
                         "on a picture-only source implies it")
    ap.add_argument("--write", action="store_true", help="put the suggested correction into cut.json -> look.correct")
    ap.add_argument("--speed", type=float, help="the speed cut.py builds with (its own --speed): the picture shots and "
                                                "their frames depend on it")
    ap.add_argument("--json", action="store_true", help="print the measurements and the suggestion as JSON")
    a = ap.parse_args()
    if not 1 <= a.frames <= 12:
        sys.exit("--frames must be 1..12")
    say = (lambda *x: None) if a.json else print
    project = project_root()
    e = edit_dir(a.edit, project)
    c = load_cut(e, project, a.speed)
    if a.still:
        f, fw, fh = write_still(c, a.still, e / "verify")
        print(f"{rel(f, project)}: {fw}x{fh}, the frame a --ref box is measured in (X, Y, W, H in these pixels)")
        return
    refs = [parse_ref(s, c) for s in a.ref]
    place = a.source
    if place is not None and place not in c["sources"]:
        sys.exit(f"--source {place!r}: no such source in cut.json (sources: {', '.join(c['sources'])})")
    if place is None and refs and c.get("own_picture"):
        import cut_picture
        shown = set(cut_picture.picture_sources(c))
        if len({r["source"] for r in refs}) == 1 and refs[0]["source"] in shown:
            place = refs[0]["source"]  # the eyedropper on one place: its color is that place's own
    if place is not None and any(r["source"] != place for r in refs):
        sys.exit(f"--source {place}: every --ref must be on that source")
    if place is not None:  # measured with the place's own look (merged over the video's), written into it
        c = dict(c, **(c["sources"][place].get("look") or {}))
    wins = picture_windows(c, place)
    if not wins and not refs and place is None and a.write:  # cut.py's own call: every place was measured apart
        stamp(e, project, a.speed, "auto", "own looks")
        say("every place on screen has a look of its own: nothing to balance for the whole video")
        return
    if not wins and not refs:
        sys.exit("no frames to measure: " + (f"{place} is not on screen" if place else
                                             "every place on screen has a look of its own: measure each with --source NAME"))
    spread = frame_times(c, a.frames, wins)
    ref_times = list(dict.fromkeys((r["source"], r["t"]) for r in refs))
    times = ref_times + spread
    marks = [(ref_times.index((r["source"], r["t"])), r["box"], frame_size(c["sources"][r["source"]])[0]) for r in refs]
    hint = REF_HINT.format(edit=a.edit)
    look = ", ".join(filter(None, [
        f"LUT {Path(c['lut']).name} at {round(c['lut_mix'] * 100)}%" if c["lut"] else "no LUT",
        f"grade {c['grade']}" if c["grade"] else "", f"current correct {c['correct']}" if c["correct"] else ""]))
    say(f"balance: {len(spread)} frames over " + (f"{len(wins)} picture shots" + (f" of {place}" if place else "")
                                                   if c.get("own_picture") else f"{len(c['ranges'])} ranges")
        + (f" + {len(ref_times)} reference frame(s), {len(refs)} patch(es)" if refs else "") + f"; {look}")
    refused = None
    with tempfile.TemporaryDirectory(prefix="balance-") as tmp:
        still = make_still(c, times, Path(tmp))
        if refs:
            patches, offsets, width = make_patches(c, refs, Path(tmp))
            rest, pbase, pcurrent, best, pseen = balance_ref(c, patches, refs, offsets, width)
            base = stats(graded(c, still, rest))
            current = stats(graded(c, still, c["correct"])) if c["correct"] != rest else None
            seen = {best: stats(graded(c, still, correct_with(best, rest)))}
            prow = {"no balance fix": pbase, "current": pcurrent, "suggested": pseen[best]}
        else:
            rest, base, current, best, seen = balance(c, still)
            prow = {}
            if best is not None and best != (1.0, 1.0, 1.0):
                refused = wrong_way(base, seen[best])
        rows = [("no balance fix", rest, base)] + ([("current", c["correct"], current)] if current else [])
        suggested = correct_with(best, rest) if best is not None else None
        if best is not None:
            rows.append(("suggested" if not refused else "refused", suggested, seen[best]))
        say(f"  {'':<15}mean R     G     B   R/B   near-gray R     G     B  share   B-R  G-(R+B)/2")
        for label, _, m in rows:
            say(row(label, m))
        if refs:
            say("  reference patch (mean R G B of each patch, then the cast of their average):")
            for label, _, _ in rows:
                say(patch_row(label, prow[label]))
        img = comparison(c, still, [(lb, cr, m, prow.get(lb)) for lb, cr, m in rows], e / "verify" / "balance.png",
                         marks)
    out = {"mode": "ref" if refs else "auto", "frames": [[n, round(t, 3)] for n, t in times],
           "rows": [as_json(lb, cr, m, prow.get(lb)) for lb, cr, m in rows], "suggested": None if refused else suggested,
           "gains": list(best) if best and not refused else None, "refused": refused,
           "neutral": bool(best and not refused and ok(prow["suggested"] if refs else seen[best],
                                                         0.0 if refs else base["share"])),
           "image": rel(img, project) if img else None, "written": False}
    if refs:
        out["refs"] = [{"source": r["source"], "t": r["t"], "box": list(r["box"])} for r in refs]
    if img:
        say(f"comparison: {out['image']} (rows top to bottom: {', '.join(r[0] for r in rows)}"
            + ("; the reference patches outlined" if refs else "") + ")")
    if best is None:
        say(f"no suggestion: {base['share']:.1%} of the pixels are near-gray (fewer than {GRAY_MIN:.0%}), nothing in "
            f"the frame is known to be gray; {hint}")
    elif refused:
        warn(f"refused: {mixer(best)}: {refused}; the frame is dominated by colored light (sky or sea through "
             f"windows, neon, a colored wall, mixed light) and its near-gray pixels are no reference; {hint}")
        say(f"no suggestion written; the refused gains are the last row of {out['image'] or 'the numbers above'}")
    else:
        final = prow["suggested"] if refs else seen[best]
        # T4: "even the best gains leave the grays off neutral" and then "no balance fix needed: the grays are already
        # neutral" for the same frame: the best gains were none because no gain the search tried made the grays
        # better (a warming probe pulled more sky into the near-gray set, a cooling one pushed most of it out), which
        # is not the same as neutral; say that once, write nothing, and point to the eyedropper
        helpless = best == (1.0, 1.0, 1.0) and not (ok(final) if refs else ok(final, base["share"]))
        out["no_gain_helps"] = helpless
        if refs:
            p = pseen[best]
            if p["clip"] > 0.2:
                warn(f"{p['clip']:.0%} of the reference pixels are clipped (a channel at 250+): a clipped white hides "
                     f"the cast; take a shaded part of the object")
            if p["y"] < 30:
                warn("the reference patch is very dark: noise decides its color; take a lit part of the object")
            if not ok(final) and not helpless:
                warn(f"the reference patch stays off neutral by more than {TOL:g} levels (limits {LIMITS[0]}.."
                     f"{LIMITS[1]}): is it really white or gray? A colored object cannot be a reference")
        elif not ok(final, base["share"]) and not helpless:
            warn(f"even the best gains leave the grays off neutral by more than {TOL:g} levels (limits "
                 f"{LIMITS[0]}..{LIMITS[1]}): the source needs more than a balance fix (mixed light, exposure); {hint}")
        # a gain on the edge of the search: the grays may read neutral, but the fix did all it may (T1: bb 1.12 and
        # R/B still 1.21); a stronger cast is mixed light or the LUT, which a balance gain hides rather than fixes
        edge = [f"{n} {x:g}" for n, x in zip(("rr", "gg", "bb"), best) if min(abs(x - L) for L in LIMITS) < 1e-6]
        out["at_limit"] = edge
        if edge:
            warn(f"{', '.join(edge)} is at the limit of the search ({LIMITS[0]}..{LIMITS[1]}): the cast may need more than "
                 f"a balance fix (mixed light, a strong LUT or its mix); check the whites and the skin by eye"
                 + (f" on {out['image']}" if out["image"] else "") + ("" if refs else f"; {hint}"))
        if helpless:
            cs = cast(final)
            warn(f"not neutral, and the search found no gain that brings the {'reference patch' if refs else 'grays'} "
                 f"closer (B-R {cs[0]:+.1f}, G-(R+B)/2 {cs[1]:+.1f} levels; neutral within {TOL:g}): nothing to write"
                 + ("; is the patch really white or gray? A colored object cannot be a reference" if refs else
                    "; the near-gray pixels are likely colored light (sky or a window) rather than gray things, so "
                    f"they are no reference; {hint}"))
        elif best == (1.0, 1.0, 1.0):
            say("no balance fix needed: " + ("the reference patch is already neutral" if refs else
                                             "the grays of the graded video are already neutral"))
        say(f'suggested: "correct": "{suggested}"' if suggested else 'suggested: no "correct"')
        if helpless:
            say("not written: a balance gain does not fix this frame")
        elif not refs and not enough(final, base["share"]):
            warn(f"the suggestion rests on {final['share']:.1%} near-gray pixels (fewer than {GRAY_MIN:.0%} or than "
                 f"{KEEP:.0%} of the share with no fix): not written; {hint}")
        elif not a.write:
            say(f"next: balance.py {a.edit} {' '.join('--ref ' + s for s in a.ref) + ' ' if refs else ''}--write "
                f"(or put it into cut.json by hand), then cut.py {a.edit}")
        elif suggested == c["correct"]:
            say("cut.json already has this correction: nothing to write")
        elif place is not None:
            with editing_json(e / "cut.json", {}) as cut:
                sv = cut["sources"][place]
                sv = cut["sources"][place] = {"file": sv} if isinstance(sv, str) else sv
                lk = sv.get("look") if isinstance(sv.get("look"), dict) else {}
                lk["correct"] = suggested or ""
                sv["look"] = lk
            out["written"] = True
            say(f"written: cut.json -> sources.{place}.look.correct (this place's own color); rebuild the rough cut: "
                f"cut.py {a.edit}")
        else:
            with editing_json(e / "cut.json", {}) as cut:
                lk = cut.get("look") if isinstance(cut.get("look"), dict) else {}
                if suggested:
                    lk["correct"] = suggested
                else:
                    lk.pop("correct", None)
                cut["look"] = lk
            out["written"] = True
            say(f"written: cut.json -> look.correct; rebuild the rough cut: cut.py {a.edit}")
    if a.write and place is None:  # what this look was measured for, whatever the outcome: cut.py measures again only when the look changes
        result = "written" if out["written"] else "refused" if refused else "unchanged"
        stamp(e, project, a.speed, "ref" if refs else "auto", result)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
