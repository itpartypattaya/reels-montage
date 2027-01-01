# -*- coding: utf-8 -*-
"""Audio mastering of a finished render: −14 LUFS, true peak ≤ −1 dBFS, music set below the voice.

    python scripts/master_audio.py out/render.mp4 -o out/<brand>-<slug>-<date>-master.mp4 --cover edit/<id>/cover.jpg
    python scripts/master_audio.py out/render.mp4 -o out/master.mp4                # no cover: a warning
    python scripts/master_audio.py out/render.mp4 -o out/master.mp4 --music track.mp3 [--gap 15] \\
        [--music-start 12.4 | --drop-at 24.1 --drop-in-track 61.0] [--duck 21.3-23.9[:-14] ...]
    python scripts/master_audio.py track.mp3 --find-drops          # where the drops are in a track (candidates)
    python scripts/master_audio.py out/master.mp4 --check          # only the acceptance check of a finished master
    python scripts/master_audio.py out/old-master.mp4 --check --no-loudness   # scene sounds only, mastered before the tag
    python scripts/master_audio.py out/render.mp4 -o out/master.mp4 --sfx edit/<id>/sfx.json   # + scene sound accents

Voice chain (the render's audio, together with the sound effects):
  measure the noise floor → noise reduction ONLY if the floor is louder than −50 dBFS (on a clean recording it causes
  artifacts) → highpass 80 Hz → two-stage loudnorm to −14 LUFS, TP −1.5, headroom for AAC (single-stage drifts off target).
Scene sounds (--sfx, if any): the kit does not play them (types.ts: "sound is chosen at mixing"); they are mixed into the
  render's audio before the voice chain, each placed by the start of its sound, not of the file, with its peak
  `below_voice_db` (15) under the voice peak unless `gain_db` is set:
    {"below_voice_db": 15, "sounds": [{"file": "<library>/hit.ogg", "at": 0.10, "start": 0.0, "what": "hook enters"}]}
  at: the second of the video; start: the sound start in the file (the library catalog's "sound start" column); file:
  absolute or relative to the project folder (or to the sfx.json folder).
Music (if any): the bed is normalized to an absolute target (gap 15 dB → −24 LUFS, 13 → −22,
  17 → −26), ducks under the voice with a sidechain (ratio 3, threshold 0.10, attack 20, release 380),
  and the final mix is brought to −14 LUFS again. The track is cut by meaning: the track's drop (its sharpest rise,
  --find-drops) lands on the final phrase (--drop-at, --drop-in-track).
Ducking under a main line (--duck A-B[:dB], repeatable, seconds of the render): the music goes down by dB (−14 by
  default) for that window, with 0.2 s fades on both sides, so the line is heard in near silence; it is applied to
  the music after the sidechain, before the mix, and the voice is not touched. Two different things: "duck the music
  under the main line" (--duck) and "the track's drop" (a loud moment of the track itself, placed with --drop-at).
The video is not re-encoded: the audio goes into the finished render (-c:v copy), +faststart.
The cover (--cover edit/<id>/cover.jpg, picked with poster.py pick): the sound mastered, the cover embedded as cover
  art (poster.py attach, a stream copy: the file manager's thumbnail), and the cover saved next to the master as a
  picture for uploading it by hand: <name>-cover.jpg (out/x-master.mp4 -> out/x-cover.jpg). The video itself is not
  touched, frame 0 included: putting the cover into frame 0 re-encoded the whole video (since 1.22 it is not done; by
  hand: poster.py bake). There is no separate "-final.mp4". Without --cover the master is made as before, with a
  warning: file managers pick a random frame and there is no cover picture to upload.
At the end, the acceptance check from the checklist (SKILL.md): −14 ±0.7 LUFS, true peak ≤ −1 dBFS, audio = video track
(and video = input). Exit code: 0, the check succeeded; 1, it failed, a measurement failed or ffmpeg failed.
A "scenes + voice" video (its edit/<id>/visual_plan.json, found by --edit or next to --cover, has format scenes-voice)
is mastered as any video with a voice; a render of it with no sound, or silence, is refused (exit code 1, nothing
written): the narration did not reach the render (stage --props: props.voice, public/<id>/voice.wav), and a silent
master would pass as a promo without sound.
No voice and no music (the "scenes only" format): a few scene sounds over silence are not a −14 LUFS track, so the
loudness is not required, the true peak and the durations are; a render with no sound and no --sfx is copied as is
(no audio track, only the durations count). Such a master carries the mp4 comment tag "it-reelsmaker master: …" and
--check reads it and applies the same rule (poster.py attach copies the tag); for a file mastered before the tag:
--check --no-loudness.
"""
import argparse, json, math, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from passport import failed_render, no_speech, reel_mode
from reels_common import load_json, local_media_args, packets_end, project_root, put_in_place

TARGET, TP = -14.0, -1.0
TP_PROC = -1.5   # loudnorm target with headroom for AAC: the encoder adds ~0.2 dB or more to the true peak
                 # (measured: −1.0 dBFS in PCM → −0.8 after aac 256k), and the acceptance check runs on the finished file
LUFS_TOL = 0.7    # −14 ±0.7 LUFS
TP_EPS = 0.05     # ebur128 prints the peak to 0.1: "−1.0" with a −1 target is accepted, "−0.9" is not
DUR_TOL = 0.1     # audio vs. video track and video vs. input, s
TAG = "it-reelsmaker master: "  # mp4 comment of a master the −14 LUFS rule does not apply to (--check reads it back)
TAG_NO_VOICE = TAG + "no voice, scene sounds only (no -14 LUFS target)"
TAG_NO_SOUND = TAG + "no sound track (scenes only)"


def run(args):
    r = subprocess.run(local_media_args(args), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit("ffmpeg failed:\n" + r.stderr[-1500:])
    return r


def dur(p, stream="v"):
    """Duration of the VIDEO track (stream="a": the audio track): a render's audio can be a fraction of a second longer
    than the video, and the master is cut to the video. No audio track: None. WebM and MKV give a track no length of its
    own (N/A): the file's is taken."""
    out = run(["ffprobe", "-v", "error", "-select_streams", f"{stream}:0", "-show_entries", "stream=duration",
               "-of", "csv=p=0", p]).stdout.strip().strip(",")
    if out == "N/A" or (not out and stream == "v"):
        out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]).stdout.strip()
        if out == "N/A" or not out:  # a browser's recording: the length is where its last packet ends
            out = packets_end(p, f"{stream}:0") or out
    if stream == "a":
        try:
            return float(out)
        except ValueError:
            return None
    return float(out)


def levels(p):
    """RMS of every 50 ms of the sound, dBFS (digital silence: -inf)."""
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", p, "-vn", "-ac", "1", "-af",
             "aresample=48000,asetnsamples=2400,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
             "-f", "null", "-"])
    return [float(x) for x in re.findall(r"RMS_level=(-?[\d.]+|-inf)", r.stderr)]


def noise_floor(p):
    """Noise floor: the 10th percentile of RMS over 50 ms windows (the pauses between words), dBFS."""
    v = sorted(x for x in levels(p) if x != float("-inf"))
    return v[int(len(v) * 0.10)] if v else -90.0


def loudnorm_2pass(inp, out, pre, target):
    """Two-stage loudnorm in linear mode; pre: the filters before normalization. Stereo from the first filter on: a mono
    sound measured and limited as mono lost 3 dB when it was laid into two channels after that (review 2026-12-23)."""
    pre = "aformat=channel_layouts=stereo" + ("," + pre if pre else "")
    f1 = f"{pre},loudnorm=I={target}:TP={TP_PROC}:LRA=11:print_format=json"
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", inp, "-vn", "-af", f1, "-f", "null", "-"])
    m = json.loads(r.stderr[r.stderr.rfind("{"): r.stderr.rfind("}") + 1])
    f2 = f"{pre}," + (
        f"loudnorm=I={target}:TP={TP_PROC}:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
        f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    run(["ffmpeg", "-y", "-hide_banner", "-i", inp, "-vn", "-af", f2, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out])
    return float(m["input_i"])


def measure(p):
    """Integrated loudness and true peak via ebur128; (None, None) if the measurement failed."""
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", p, "-af", "ebur128=peak=true", "-f", "null", "-"])
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    tp = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", r.stderr)
    try:
        return float(i[-1]), float(tp[-1])
    except (IndexError, ValueError):
        return None, None


def master_tag(p):
    """The file's mp4 comment when it is this script's no-voice tag (TAG_NO_VOICE / TAG_NO_SOUND), else None."""
    out = run(["ffprobe", "-v", "error", "-show_entries", "format_tags=comment", "-of", "default=nw=1:nk=1", p]).stdout.strip()
    return out if out.startswith(TAG) else None


def acceptance(p, d_in=None, loudness=True, sound=True):
    """Acceptance check of the master by the checklist → (measurement line, list of failures). d_in: the input's video
    duration; loudness=False: no −14 LUFS requirement (scene sounds over silence), the true peak is still checked;
    sound=False: no audio track by design (a silent "scenes only" video), only the durations are checked."""
    dv, da = dur(p), dur(p, "a")
    if not sound and da is None:
        fails = [f"video {dv:.2f} s ≠ input {d_in:.2f} s"] if d_in is not None and abs(dv - d_in) > DUR_TOL else []
        return f"no audio track (a video without sound), video {dv:.2f} s", fails
    i1, tp1 = measure(p)
    fails = []
    if i1 is None or tp1 is None:
        fails.append("the ebur128 measurement failed: loudness and peak are unknown")
    else:
        if loudness and abs(i1 - TARGET) > LUFS_TOL + 1e-6:
            fails.append(f"loudness {i1:.1f} LUFS is outside {TARGET:.0f} ±{LUFS_TOL}")
        if tp1 > TP + TP_EPS + 1e-6:
            fails.append(f"true peak {tp1:.1f} dBFS is above {TP:.0f} dBFS")
    if da is None:
        fails.append("the file has no audio track")
    elif abs(da - dv) > DUR_TOL:
        fails.append(f"audio {da:.2f} s ≠ video track {dv:.2f} s")
    if d_in is not None and abs(dv - d_in) > DUR_TOL:
        fails.append(f"video {dv:.2f} s ≠ input {d_in:.2f} s")
    line = (f"{'?' if i1 is None else f'{i1:.1f}'} LUFS, true peak {'?' if tp1 is None else f'{tp1:.1f}'} dBFS, "
            f"video {dv:.2f} s, audio {'—' if da is None else f'{da:.2f}'} s" + (f" (input {d_in:.2f} s)" if d_in is not None else ""))
    return line, fails


def report(line, fails):
    print(f"output: {line} → {'OK' if not fails else 'ACCEPTANCE CHECK FAILED'}")
    for x in fails:
        print("✗ " + x)
    return 1 if fails else 0


DROP_LU = 2.0     # a smaller rise of the 3 s loudness is the track breathing, not a drop (a 4 dB step gives 2.4)


def find_drops(track):
    """Drop candidates: the sharpest rises of short-term loudness (3 s window) within 1.5 s, each named by the second the
    track gets loud: the 3 s window is at its steepest ~1.4 s after it."""
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", track, "-af", "ebur128=metadata=1,"
             "ametadata=print:key=lavfi.r128.S", "-f", "null", "-"])
    pts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    # a window of digital silence is printed as nan: skipped, it shifted every later second of the track
    s = [-120.0 if x in ("nan", "-inf") else float(x) for x in re.findall(r"lavfi\.r128\.S=(-?[\d.]+|nan|-inf)", r.stderr)]
    pairs = list(zip(pts, s))
    cands = []
    for k, (t, v) in enumerate(pairs):
        prev = [pv for pt, pv in pairs[max(0, k - 150):k] if t - pt <= 1.5]
        # during the first 4 s the S window is still filling, and a rise "from silence" is an intro, not a drop
        if prev and v > -60 and t >= 4 and min(prev) > -45 and v - min(prev) >= DROP_LU:
            cands.append((v - min(prev), t, v))
    cands.sort(reverse=True)
    picked = []
    for rise, t, v in cands:
        if all(abs(t - p[1]) > 8 for p in picked):
            picked.append((rise, t, v))
        if len(picked) == 3:
            break
    if not picked:
        print(f"no drop: the short-term loudness never rises by {DROP_LU:g} LU within 1.5 s after the first 4 s; choose the "
              f"stretch by ear (--music-start)")
        return
    power = [10 ** (x / 10) for x in levels(track)]
    for rise, t, v in sorted(picked, key=lambda x: x[1]):
        # the second after the point against the second before it: a second holds a whole beat, so a gap between two
        # beats is not taken for the quiet part. A gap right before the drop scores nearly the same: the latest point wins.
        # Up to 1 s later too: a build-up is at its steepest before the drop it leads to
        gain = {k: sum(power[k:k + 20]) / len(power[k:k + 20]) / max(sum(power[k - 20:k]) / 20, 1e-9)
                for k in range(int((t - 2) * 20), min(int((t + 1) * 20), len(power)))}
        at = max(k for k in gain if gain[k] >= 0.8 * max(gain.values())) / 20
        print(f"drop candidate ~{at:.2f} s: rise of {rise:.1f} LU to {v:.1f} LUFS(S)")


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    ap.add_argument("--music")
    ap.add_argument("--gap", type=float, default=15.0, help="voice − music gap, dB (13 louder … 17 quieter)")
    ap.add_argument("--music-start", type=float, default=None, help="the second of the track to start from")
    ap.add_argument("--drop-at", type=float, help="the second of the video to land the drop on (the final phrase)")
    ap.add_argument("--drop-in-track", type=float, help="the second of the drop in the track (see --find-drops)")
    ap.add_argument("--find-drops", action="store_true")
    ap.add_argument("--check", action="store_true", help="only the acceptance check of a finished master, no processing")
    ap.add_argument("--no-loudness", action="store_true", help="with --check: no −14 LUFS requirement (scene sounds over "
                                                               "silence, a master made before the tag); the peak still counts")
    ap.add_argument("--no-denoise", action="store_true")
    ap.add_argument("--voice-removed", action="store_true", help="the render has no voice on purpose (subtitles over music), "
                                                                 "though the cut has spoken words")
    ap.add_argument("--sfx", help="edit/<id>/sfx.json: scene sound accents mixed in before mastering (default: the "
                                  "sfx.json of the video's folder, the one of --cover or --edit)")
    ap.add_argument("--no-sfx", action="store_true", help="master without the scene sounds even when sfx.json is there")
    ap.add_argument("--edit", help="edit/<id>: the video's folder, where sfx.json is looked for (default: the folder of --cover)")
    ap.add_argument("--duck", action="append", default=[], metavar="A-B[:dB]",
                    help="duck the music under a main line: seconds of the render, dB down (default 14), repeatable")
    ap.add_argument("--cover", help="edit/<id>/cover.jpg (poster.py pick): the embedded cover art and "
                                    "<name>-cover.jpg next to the master, in this run (the video is not re-encoded)")
    a = ap.parse_args()
    if a.find_drops:
        find_drops(a.input)
        return
    if a.check:
        tag = master_tag(a.input)
        loud = not (a.no_loudness or tag)
        if not loud:
            print(f"no voice: the −14 LUFS rule does not apply ({'--no-loudness' if a.no_loudness else tag}); the true "
                  f"peak and the durations are checked")
        print("cover art: " + ("embedded" if has_cover_art(a.input) else
                                "none (master_audio.py ... --cover edit/<id>/cover.jpg builds the master with it)"))
        sys.exit(report(*acceptance(a.input, loudness=loud, sound=tag != TAG_NO_SOUND)))
    if not a.output:
        sys.exit("-o <output.mp4> is required")
    if (a.drop_at is None) != (a.drop_in_track is None):
        sys.exit("--drop-at and --drop-in-track go together: the second of the video and the second of the drop in the "
                 "track (--find-drops)")
    if a.drop_at is not None and a.drop_in_track < a.drop_at:
        sys.exit(f"the track's drop ({a.drop_in_track:g} s) comes before the video moment ({a.drop_at:g} s): the music "
                 f"would have to start {a.drop_at - a.drop_in_track:g} s into the video. Pick a later drop "
                 f"(--find-drops) or an earlier moment")
    auto_sfx(a)
    if a.cover and not Path(a.cover).is_file():
        sys.exit(f"cover not found: {a.cover} (poster.py pick edit/<id> --render <render> -o edit/<id>/cover.jpg)")
    if Path(a.output).resolve() == Path(a.input).resolve():
        sys.exit("-o must differ from the input")
    made = Path(a.output)
    if Path(a.input).resolve() in [made.with_name(f"{made.stem}{x}{made.suffix}").resolve() for x in (".new", "-rejected")]:
        sys.exit(f"the input {Path(a.input).name} has a name this script writes to beside {made.name}, and would be lost: give -o "
                 f"another name")
    old = next((m for d in [*video_dirs(a), *reels_of(a.input)] for m in [failed_render(d, a.input)] if m), None)
    if old:
        sys.exit(f"not mastered: {old}")
    if not a.cover:
        print("⚠ no cover (--cover): a file manager picks a random frame as the thumbnail and there is no cover picture "
              "to upload; poster.py pick edit/<id> --render <render> -o edit/<id>/cover.jpg, then master again with "
              "--cover edit/<id>/cover.jpg")

    a.ducks = parse_ducks(a.duck)
    if a.ducks and not a.music:
        print("⚠ --duck needs --music: there is no music to duck, ignored")
    tmp = tempfile.mkdtemp(prefix="master_")
    try:
        code = delivered(a, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(code)


def poster(*args):
    """poster.py attach in a child process: its own checks decide (exit code 1 = do not deliver)."""
    r = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "poster.py"), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout + r.stderr).strip()
    if out:
        print("\n".join("  " + line for line in out.splitlines()))
    return r.returncode


def has_cover_art(p):
    r = subprocess.run(local_media_args(["ffprobe", "-v", "error", "-show_entries",
                                         "stream=codec_type:stream_disposition=attached_pic", "-of", "json", str(p)]),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return any((s.get("disposition") or {}).get("attached_pic") for s in json.loads(r.stdout).get("streams", []))
    except ValueError:
        return False


def cover_jpg_of(output):
    """The cover picture next to the master: out/x-master.mp4 -> out/x-cover.jpg (out/x.mp4 -> out/x-cover.jpg)."""
    p = Path(output)
    stem = p.stem[:-len("-master")] if p.stem.endswith("-master") else p.stem
    return p.with_name(stem + "-cover.jpg")


def delivered(a, tmp):
    """The master, built and checked in the temp folder, then put into its place; with --cover, its cover art and the jpg next to
    it in the same run. Frame 0 stays the render's: replacing it re-encoded the whole video (since 1.22; poster.py bake does
    it by hand). One that failed its checks goes beside as <name>-rejected.mp4: it replaced the good master of the last
    run (review 2026-12-19)."""
    out = Path(a.output)
    a.output = os.path.join(tmp, "master.mp4")
    code = master(a, tmp)
    built = Path(a.output)
    if not built.exists():  # refused before mastering (a "scenes + voice" render without its voice)
        return code
    out.parent.mkdir(parents=True, exist_ok=True)
    if code:
        bad = out.with_name(f"{out.stem}-rejected{out.suffix}")
        shutil.copyfile(built, bad)
        print(f"file: {bad}: do not publish it, deal with the failure first" + (f"; {out} is the one from before" if out.exists() else ""))
        return code
    part = out.with_name(f"{out.stem}.new{out.suffix}")
    if not a.cover:
        shutil.copyfile(built, part)
        put_in_place(part, out)
        print("file:", out)
        return 0
    cover = Path(a.cover)
    print(f"cover: embedded as cover art (poster.py attach) -> {out}")
    if poster("attach", built, "--cover", cover, "-o", out):
        return 1
    jpg = cover_jpg_of(out)
    if jpg.resolve() == cover.resolve():  # remastering from the sidecar itself: ffmpeg can't write its own input (PR review)
        print(f"cover picture for uploading it by hand: {jpg} (the cover given, kept as it is)")
    else:
        run(["ffmpeg", "-y", "-hide_banner", "-i", str(cover), "-frames:v", "1", "-q:v", "2", str(jpg)])
        print(f"cover picture for uploading it by hand: {jpg}")
    print("file:", out)
    return 0


DUCK_DB = -14.0   # dB: the music under a main line, against the bed around it ("near silence", references/library.md)
DUCK_FADE = 0.2   # s: the fade down before the window and back up after it


def parse_ducks(specs):
    """--duck "A-B[:dB]" -> [(A, B, dB)]: the window in seconds of the render and how far down (a negative dB; "14"
    and "-14" mean the same)."""
    out = []
    for spec in specs:
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*(?::\s*([+-]?\d+(?:\.\d+)?))?\s*", spec)
        if not m or float(m.group(2)) <= float(m.group(1)):
            sys.exit(f"--duck {spec!r}: expected START-END[:dB] in seconds of the render, END after START (21.3-23.9:-14)")
        db = -abs(float(m.group(3))) if m.group(3) is not None else DUCK_DB
        out.append((float(m.group(1)), float(m.group(2)), db))
    return out


def duck_filter(ducks, D):
    """An ffmpeg volume filter that ducks the music in each window (linear DUCK_FADE fades outside it), or "" without
    windows. A window that starts after the video's end is an error; one that runs over it is clipped."""
    terms = []
    for a0, b0, db in ducks:
        if a0 >= D:
            sys.exit(f"--duck {a0:g}-{b0:g}: starts after the video's end ({D:.2f} s)")
        g, f, b0 = 10 ** (db / 20), DUCK_FADE, min(b0, D)
        k = f"min(clip((t-{a0 - f:.3f})/{f},0,1),clip(({b0 + f:.3f}-t)/{f},0,1))"
        terms.append(f"(1-{1 - g:.6f}*{k})")
        print(f"music ducked under a main line: {a0:.2f}-{b0:.2f} s by {db:.0f} dB (fades {f:g} s)")
    return f"volume='{'*'.join(terms)}':eval=frame" if terms else ""


def starts_at(p):
    """How many seconds after its picture the sound of a video begins."""
    at = lambda s: run(["ffprobe", "-v", "error", "-select_streams", f"{s}:0", "-show_entries", "stream=start_time", "-of", "csv=p=0", p]).stdout.strip(" ,\r\n")  # noqa: E731
    try:
        return float(at("a")) - float(at("v"))
    except ValueError:
        return 0.0


def whole(D):
    """The length to cut a sound at for a video of D seconds: never under it. 4.33333 s written as 4.333 left the sound a hair short,
    and -shortest dropped the last frame of the picture (130 frames became 129; review 2027-01-02)."""
    return f"{math.ceil(D * 1000) / 1000 + 0.002:.3f}"


def music_start(a):
    start = a.music_start
    if a.drop_at is not None and a.drop_in_track is not None:
        start = max(0.0, a.drop_in_track - a.drop_at)  # the track's drop lands on the final phrase
    return start or 0.0


def music_len(a, start, D):
    """Seconds of the track from start within the video (D); a track that ends early is named: silence after it."""
    track = dur(a.music, "a") or start + D
    mlen = max(0.0, min(D, track - start))
    if mlen < 0.5:  # ffmpeg stopped on it with "measured_I -inf"
        sys.exit(f"{a.music} is {track:.1f} s long, and the music would start at its {start:.1f} s: an earlier --music-start "
                 f"(or --drop-in-track), or a longer track")
    if mlen < D - 0.05:
        print(f"⚠ the track from {start:.2f} s ends after {mlen:.1f} s, but the video is {D:.1f} s: silence at the end "
              f"(take a longer track or start earlier: --music-start)")
    return mlen


def master_no_voice(a, tmp, D, why):
    """A render without sound (the "scenes only" format): loudnorm fails on silence (measured_I = −inf).
    Without --music and --sfx: skipped with a message, the file is copied as is; with --music: the music is mastered
    to −14 LUFS; scene sounds (--sfx) go onto the music, or onto silence, NO_VOICE_BELOW dB under its peak.
    The music the brief chose must be there, and in a no-speech reel (its folder's reel.json -> voice: none) cover the
    video (no_speech_music); with music, the mix after the scene sounds is brought to −14 LUFS again."""
    code_music = no_speech_music(a, D)
    if code_music is False:
        return 1
    if not a.music and not sfx_sounds(a):
        # the silent track a render may carry is left out: the tag says "no sound track", and --check of a file with
        # a silent track fell through to the loudness measurement, which fails on silence (Codex review)
        run(["ffmpeg", "-y", "-hide_banner", "-i", a.input, "-map", "0", "-map", "-0:a", "-c", "copy",
             "-metadata", f"comment={TAG_NO_SOUND}", "-movflags", "+faststart", a.output])
        print(f"{why}: no voice and no effects, mastering skipped, the file is copied as is (+faststart)")
        print("the −14 LUFS check does not apply to a video without sound: add music in the app when publishing, or a "
              "track with a commercial license via --music; scene sounds (--sfx) go onto silence, with the true peak "
              "checked and no −14 LUFS target")
        return 0
    final = os.path.join(tmp, "final.wav")
    if a.music:
        start = music_start(a)
        mcut = os.path.join(tmp, "music_cut.wav")
        # the track can end before the video: fade out at the end of the music itself, then silence up to D (apad);
        # otherwise -shortest in the mix would cut the video at the end of the track
        mlen = music_len(a, start, D)
        fade = min(1.2, mlen)
        duck = duck_filter(getattr(a, "ducks", []), D)
        # music made in code (beats.json) has its own start, stops, button and end: the master's fades would eat them
        fades = "" if code_music else f"afade=t=in:d=0.5,afade=t=out:st={max(0, mlen - fade):.3f}:d={fade:.3f},"
        run(["ffmpeg", "-y", "-hide_banner", "-ss", f"{start:.3f}", "-t", whole(D), "-i", a.music, "-af",
             f"{fades}apad=whole_dur={whole(D)}" + (f",{duck}" if duck else ""), "-ar", "48000", "-ac", "2", mcut])
        loudnorm_2pass(mcut, final, "", TARGET)
        print(f"{why}: no voice; the music from {start:.2f} s of the track, at {TARGET:.0f} LUFS")
        ref = peak_db(final)
    else:
        run(["ffmpeg", "-y", "-hide_banner", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", whole(D),
             "-c:a", "pcm_s16le", final])
        print(f"{why}: no voice and no music; the scene sounds go onto silence")
        ref = -1.0
    if sfx_sounds(a):
        mixed = mix_sfx(a, tmp, D, base=final, ref=ref, below=NO_VOICE_BELOW)
        if a.music:  # the sounds add loudness to the music: the whole mix back to −14 LUFS, the true peak under −1.5
            final = os.path.join(tmp, "final_mix.wav")
            loudnorm_2pass(mixed, final, "", TARGET)
            print(f"music + scene sounds: the mix brought back to {TARGET:.0f} LUFS")
        else:
            # sounds that meet in phase add up over 0 dBFS: a limiter under the true-peak ceiling, as on the voice chain
            final = os.path.join(tmp, "final_limited.wav")
            run(["ffmpeg", "-y", "-hide_banner", "-i", mixed, "-af", f"alimiter=limit={10 ** ((TP - 0.5) / 20):.3f}:level=false",
                 "-c:a", "pcm_s16le", final])
    # --check reads the tag: the same rule as here. With music the master needs -14 LUFS: a tag the input carries
    # (a silent master made earlier) is cleared, or ffmpeg copies it over and --check skips the loudness (Codex review)
    tag = (["-metadata", "comment="] if master_tag(a.input) else []) if a.music else ["-metadata", f"comment={TAG_NO_VOICE}"]
    run(["ffmpeg", "-y", "-hide_banner", "-i", a.input, "-i", final, "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", *tag, "-movflags", "+faststart",
         a.output])
    if not a.music:  # a few accents over silence are not a −14 LUFS track; the true peak still counts
        print("scene sounds only: the −14 LUFS check does not apply (add music in the app when publishing, or a "
              "licensed track via --music); the true peak and the durations are checked")
        if no_speech_dir(a) and reel_music(no_speech_dir(a)).get("source") == "app":
            print("REMINDER: this no-speech reel takes its music in the app: pick the track when publishing (the "
                  "scenes were not timed to it)")
    return report(*acceptance(a.output, D, loudness=bool(a.music)))


def project_doc(p):
    """A file of the video's folder as an object ({} when there is none). One that is there and cannot be read stops the
    master: read as "no settings", a reel.json saved with a BOM switched off the checks for the missing voice and music
    (review 2026-12-19)."""
    try:
        doc = load_json(p, {})
    except (OSError, ValueError) as x:
        sys.exit(f"{p} cannot be read ({x}): repair it first, the master checks the voice and the music by it. Nothing is written")
    return doc if isinstance(doc, dict) else {}


def video_dirs(a):
    """The video's folder candidates: --edit, then the folder of --cover."""
    dirs = ([Path(a.edit)] if getattr(a, "edit", None) else []) + ([Path(a.cover).parent] if getattr(a, "cover", None) else [])
    for d in dirs:  # what passport.py reads: a file that cannot be read stops here with its name
        for name in ("reel.json", "visual_plan.json", "captions.json"):
            project_doc(d / name)
    return dirs


def reels_of(video):
    """The reels whose last kit.py render went into this file, in the project of the current folder and the file's own: the
    master is often asked for without --edit (review 2026-12-20)."""
    out = []
    for f in (f for p in {project_root(), project_root(Path(video).resolve().parent)} for d in (p / "edit").glob("*") for f in [d / "render.json"]):
        try:
            rec = load_json(f)
        except (OSError, ValueError):  # another reel's broken record says nothing of this file
            continue
        if isinstance(rec, dict) and rec.get("out") and Path(str(rec["out"])).resolve() == Path(video).resolve():
            out.append(f.parent)
    return out


def no_speech_dir(a):
    """The video's folder (--edit, else the folder of --cover) when it is a no-speech reel (reel.json -> voice: none,
    or its plan's format silent), else None."""
    return next((d for d in video_dirs(a) if no_speech(d)), None)


def reel_music(d):
    """reel.json -> music of a video folder ({} when absent)."""
    m = project_doc(Path(d) / "reel.json").get("music")
    return m if isinstance(m, dict) else {}


def beats_for(a):
    """The beats.json of --music (music made in code): <music>.beats.json, else beats.json next to it naming it.
    -> (path, document) or (None, None) for a track that has none (a licensed track)."""
    m = Path(a.music)
    found = [(f, doc) for f in (m.with_suffix(".beats.json"), m.parent / "beats.json") if str((doc := project_doc(f)).get("wav") or "") == m.name]
    if len(found) > 1:  # made once by name and once with --edit: the one that is of this very file
        import hashlib
        h = hashlib.sha256(m.read_bytes()).hexdigest()
        found.sort(key=lambda x: x[1].get("wav_sha256") != h)
    return found[0] if found else (None, None)


def silences(p, floor=-50.0, least=0.5):
    """Stretches of silence in a sound file (ffmpeg silencedetect): [(from, to)], to = None up to the end."""
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-af", f"silencedetect=n={floor}dB:d={least}",
             "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", r.stderr)]
    return [(x, ends[k] if k < len(ends) else None) for k, x in enumerate(starts)]


def no_speech_music(a, D):
    """The music of a reel whose folder is known (--edit, --cover, or its render.json), checked before anything is written (references/music.md):
    - the brief chose music (reel.json -> music.source code or own) and none is given: refused;
    - music made in code: its beats.json must be this WAV's (the hash), its length the video's (the end card included,
      it starts at 0), and its silences the ones it meant (stop, pause, button): anything else is missing music;
    - a licensed track of a no-speech reel: it must last to the end of the video and not go silent before it (another
      stretch with --music-start, a repeat agreed with the person, or a silence on purpose). Under a voice it may end
      first: music_len names it.
    -> True: music made in code (no fades of the master), None: a plain track or no music, False: refused."""
    dirs = reel_dirs(a)
    silent = next((x for x in dirs if no_speech(x)), None)
    f, b = beats_for(a) if a.music else (None, None)
    if not dirs:
        if b is None:
            return None
        dirs = [Path(a.music).parent]  # no reel is known, but the track names itself as made in code: checked as such
    d = silent or next((x for x in dirs if reel_music(x)), dirs[0])
    src = reel_music(d).get("source")
    if not a.music:
        if src in ("code", "own"):
            print(f"{d}: the brief chose music ({src}), but no --music is given: master with --music "
                  f"{(d / 'music.wav').as_posix() if src == 'code' else '<the licensed track>'} (or set reel.json -> "
                  f"music.source app / none). Nothing is written")
            return False
        if src is None and silent:
            print("⚠ no-speech reel: reel.json has no answer about the music (music.source code, own, app or none): "
                  "mastered with the scene sounds only")
        return None
    if b is not None:
        import hashlib
        h = hashlib.sha256(Path(a.music).read_bytes()).hexdigest()
        if h != b.get("wav_sha256"):
            print(f"{f.name} belongs to another {Path(a.music).name} (its hash differs): the music was made again "
                  f"without its beats, or the other way round: music.py --edit {d.as_posix()} again. Nothing is written")
            return False
        have = float(b.get("samples") or 0) / float(b.get("rate") or 48000)
        if abs(have - D) > 1 / 30:
            print(f"{Path(a.music).name} is {have:.3f} s, the video {D:.3f} s (its end card included): the code music "
                  f"is made for the finished length: music.py --edit {d.as_posix()} again. Nothing is written")
            return False
        if music_start(a):
            print("--music-start: music made in code starts at the video's 0 (its beats are the video's seconds): "
                  "drop it. Nothing is written")
            return False
        meant = [(float(x["from"]), float(x["to"])) for x in b.get("silence") or []]
        for x, y in silences(a.music):
            y = D if y is None else y
            if not any(m0 - 0.35 <= x and y <= m1 + 0.35 for m0, m1 in meant):
                print(f"the code music is silent at {x:.2f}-{y:.2f} s, where beats.json has it playing: a damaged or "
                      f"cut file: music.py --edit {d.as_posix()} again. Nothing is written")
                return False
        return True
    if src == "code":
        print(f"the brief chose music made in code, but {Path(a.music).name} has no beats.json next to it that names it: it "
              f"would be mastered as a licensed track, with fades over its own opening and ending. music.py --edit "
              f"{d.as_posix()} again (or set reel.json -> music.source own for a track of your own). Nothing is written")
        return False
    if not silent:
        return None
    start = music_start(a)
    mlen = max(0.0, (dur(a.music, "a") or 0.0) - start)
    if mlen < D - 0.05:
        print(f"the music ends at {mlen:.1f} s of this no-speech reel, but the video is {D:.1f} s: the end would be "
              f"silent. Take another stretch of the track (--music-start), a longer track, a repeat agreed with the "
              f"person, or say the silence is meant (reel.json -> music.source none). Nothing is written")
        return False
    for x, y in silences(a.music):
        if x - start < D - 0.6 and (y is None or y - start > D - 0.05):
            print(f"the track goes silent at {x - start:.1f} s of the video and stays so to its end ({D:.1f} s): the end "
                  f"would be silent; another stretch (--music-start) or a longer track. Nothing is written")
            return False
    return None


def peak_db(p):
    m = re.search(r"max_volume: (-?[\d.]+) dB", run(["ffmpeg", "-hide_banner", "-nostats", "-i", p, "-af", "volumedetect",
                                                      "-f", "null", "-"]).stderr)
    return float(m.group(1)) if m else None


NO_VOICE_BELOW = 6.0  # no voice: an accent sits this much under the music's peak (or under −1 dBFS over silence)


def auto_sfx(a):
    """--sfx not given: the video's own sfx.json (in --edit, else next to --cover) is mixed in, so the sound accents the
    brief chose reach the master (review 2026-10-17: a master went out without them, the flag was not in the command).
    --no-sfx keeps them out on purpose."""
    if a.sfx and a.no_sfx:
        sys.exit("--sfx and --no-sfx together: pick one")
    if a.edit and not Path(a.edit).is_dir():
        sys.exit(f"--edit {a.edit}: no such folder")
    if a.sfx or a.no_sfx:
        return
    dirs = ([Path(a.edit)] if a.edit else []) + ([Path(a.cover).parent] if a.cover else [])
    for d in dirs:
        if (d / "sfx.json").is_file():
            a.sfx = str(d / "sfx.json")
            n = len(sfx_sounds(a))
            print(f"sfx: {a.sfx}, {n} sound(s) go into the master (--no-sfx: without them)" if n else
                  f"sfx: {a.sfx} has no sounds: none go into the master")
            return
    if dirs:
        print(f"sfx: no sfx.json in {', '.join(str(d) for d in dirs)}: no scene sounds in the master")


def sfx_sounds(a):
    """The sounds of --sfx (a list, empty without --sfx)."""
    if not a.sfx:
        return []
    try:
        doc = json.load(open(a.sfx, encoding="utf-8"))
    except (OSError, ValueError) as ex:
        sys.exit(f"--sfx {a.sfx}: not readable as JSON ({ex}); fix the file or master with --no-sfx")
    return (doc.get("sounds", []) if isinstance(doc, dict) else doc) or []


def mix_sfx(a, tmp, D, base=None, ref=None, below=None):
    """The audio (the render's, or base) with the scene sounds of --sfx mixed in (a WAV), or it unchanged without
    --sfx. Each sound's peak: `below` dB under the reference peak (the voice's; ref when given)."""
    src = base or a.input
    sounds = sfx_sounds(a)
    if not sounds:
        return src
    doc = json.load(open(a.sfx, encoding="utf-8"))
    voice = ref if ref is not None else peak_db(src)
    if below is None:
        below = float((doc.get("below_voice_db") if isinstance(doc, dict) else None) or 15)
    # the project folder too (edit/<id>/sfx.json -> the folder that holds edit/): the plan writes "sfx/pop.wav" from it,
    # and the master is often run from the Remotion folder (review 2026-12-19)
    here = Path(a.sfx).resolve().parent
    base = [Path.cwd(), here] + ([here.parent.parent] if here.parent.name == "edit" else [])
    ins, chains = ["-i", src], []
    for k, s in enumerate(sounds, 1):
        try:
            name, at, start = s["file"], float(s["at"]), float(s.get("start") or 0)
        except (KeyError, TypeError, ValueError, AttributeError):
            sys.exit(f"--sfx {a.sfx}: sound {k} {json.dumps(s, ensure_ascii=False)[:80]}: each needs \"file\" and \"at\" (the second of "
                     f"the video it lands on)")
        f = next((b / name for b in base if (b / name).is_file()), Path(name))
        if not f.is_file():
            sys.exit(f"--sfx: no sound file {name}")
        if not 0 <= at < D:
            sys.exit(f"--sfx: {f.name} at {at} s is outside the video (0–{D:.2f} s)")
        gain = s.get("gain_db")
        if gain is None:
            gain = (voice - below) - (peak_db(str(f)) or 0)
        ins += ["-i", str(f)]
        # the file's sound start lands on `at`: delayed when it comes later, the file's head trimmed when earlier
        place = (f"adelay=delays={round((at - start) * 1000)}:all=1" if at >= start else
                 f"atrim=start={start - at:.3f},asetpts=PTS-STARTPTS")
        chains.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,{place},volume={float(gain):.1f}dB[s{k}]")
        print(f"sound: {f.name} at {at:.2f} s ({s.get('what') or ''}), gain {float(gain):+.1f} dB")
    out = os.path.join(tmp, "with_sfx.wav")
    fc = (";".join(chains) + f";[0:a]aresample=48000,aformat=channel_layouts=stereo[v];[v]" + "".join(f"[s{k}]" for k in range(1, len(sounds) + 1))
          + f"amix=inputs={len(sounds) + 1}:normalize=0:duration=first[a]")
    run(["ffmpeg", "-y", "-hide_banner", *ins, "-filter_complex", fc, "-map", "[a]", "-c:a", "pcm_s16le", out])
    print(f"scene sounds: {len(sounds)}, {below:.0f} dB under the reference peak ({voice:.1f} dBFS)")
    return out


def reel_dirs(a):
    """The folder of the reel this master is for: --edit, or the folder of --cover when it is a reel's own (a cover can lie in any
    folder); else the one reel this render was made for, and none when two reels name the file."""
    named = [d for d in video_dirs(a) if any((d / f).is_file() for f in ("reel.json", "visual_plan.json", "captions.json", "cut.json"))]
    made = [] if named else reels_of(a.input)
    return named or (made if len(made) == 1 else [])


def narration_of(a):
    """The reel's folder (reel_dirs) when somebody speaks in it: a "scenes + voice" plan, or a cut with spoken words (a talking
    head, a voice over your shots), else None (no-speech and "scenes only" videos). Without --edit a talking head that had lost
    its sound was mastered as a silent promo (review 2027-01-02)."""
    dirs = reel_dirs(a)
    if any(no_speech(d) for d in dirs):
        return None
    return next((d for d in dirs for m in [reel_mode(d)] if m.speech or m.planned == "scenes-voice"), None)


def no_narration(a, why):
    """A render without the voice its video has: refused, never mastered as a silent promo. Only "scenes + voice" was
    checked: a talking head that lost its sound got a silent master and exit code 0 (review 2026-12-19)."""
    d = narration_of(a)
    if d is None or getattr(a, "voice_removed", False):
        return None
    if reel_mode(d).planned == "scenes-voice":
        print(f"{why}, but {d} is a 'scenes + voice' video: its narration did not reach the render. Nothing is written: "
              f"check props.voice and public/<id>/voice.wav (visual_plan.py stage --props), render again, then master")
    else:
        print(f"{why}, but somebody speaks in {d} (the words of captions.json): the voice did not reach the render. Nothing "
              f"is written: check the sound of {(d / 'final.mp4').as_posix()} and public/<id>/video.mp4 (visual_plan.py "
              f"stage --props), render again, then master. The voice was taken out on purpose: --voice-removed")
    return 1


def master(a, tmp):
    D = dur(a.input)
    if dur(a.input, "a") is None:
        return no_narration(a, "the render has no audio track") or master_no_voice(a, tmp, D, "the render has no audio track")
    i0, tp0 = measure(a.input)
    if i0 is not None and (tp0 == float("-inf") or i0 <= -69.5):  # ebur128 gives −70 LUFS and a −inf peak on silence
        return (no_narration(a, f"the render's audio is silence ({i0:.0f} LUFS)")
                or master_no_voice(a, tmp, D, f"the render's audio is silence ({i0:.0f} LUFS)"))
    if i0 is None:
        sys.exit(f"measuring the input failed (ebur128): is there audio in {a.input}?")
    code_music = no_speech_music(a, D)
    if code_music is False:
        return 1
    nf = noise_floor(a.input)
    pre = "highpass=f=80"
    denoise = nf > -50 and not a.no_denoise
    if denoise:
        pre = "afftdn=nf=-50," + pre
    print(f"input: {i0:.1f} LUFS, peak {tp0:.1f} dBFS, noise floor {nf:.1f} dBFS → noise reduction {'YES' if denoise else 'no'}")

    voice, src = os.path.join(tmp, "voice.wav"), None
    if abs(starts_at(a.input)) > 0.01:  # a file not of Remotion: its sound begins after its picture, and a WAV does not keep that
        src = os.path.join(tmp, "in.wav")
        run(["ffmpeg", "-y", "-hide_banner", "-i", a.input, "-vn", "-af", "aresample=48000:async=1:first_pts=0", "-c:a", "pcm_s16le", src])
    sound = mix_sfx(a, tmp, D, base=src)
    loudnorm_2pass(sound, voice, pre, TARGET)
    mix = voice

    if a.music:
        # The music is normalized to an absolute target, not as a "percentage of the track's volume":
        # with the voice at −14 and a 15 dB gap, the bed is −24 LUFS... in the pauses. Under speech the sidechain
        # pushes it down further, so the bed itself is set to (−14 − gap + 5): 15 → −24, 13 → −22, 17 → −26.
        mtarget = TARGET - a.gap + 5
        start = music_start(a)
        mus = os.path.join(tmp, "music.wav")
        mcut = os.path.join(tmp, "music_cut.wav")
        # a track shorter than the video fades out at its own end, as in the no-voice master: the fade at the video's
        # end never came, and the music stopped dead mid-speech (review 2026-11-17 #18)
        mlen = music_len(a, start, D)
        fade = min(1.2, mlen)
        # as in the no-voice master: music made in code has its own start and end
        fades = "" if code_music else f",afade=t=in:d=0.5,afade=t=out:st={max(0, mlen - fade):.3f}:d={fade:.3f}"
        run(["ffmpeg", "-y", "-hide_banner", "-ss", f"{start:.3f}", "-t", f"{D + 2:.3f}", "-i", a.music,
             "-ar", "48000", "-ac", "2", mcut])
        loudnorm_2pass(mcut, mus, "", mtarget)
        mix = os.path.join(tmp, "mix.wav")
        # sidechaincompress outputs about a second less than it receives → apad on both inputs, atrim on the output;
        # the main-line duck (--duck) goes after the sidechain, so the window is exactly that much below the bed
        duck = duck_filter(a.ducks, D)
        fc = (f"[0:a]apad=pad_dur=2,asplit=2[v][sc];"
              f"[1:a]apad=pad_dur=2{fades}[m];"
              f"[m][sc]sidechaincompress=threshold=0.10:ratio=3:attack=20:release=380"
              + (f",{duck}" if duck else "") + "[md];"
              f"[v][md]amix=inputs=2:duration=first:normalize=0,atrim=0:{whole(D)}[a]")
        run(["ffmpeg", "-y", "-hide_banner", "-i", voice, "-i", mus, "-filter_complex", fc, "-map", "[a]",
             "-c:a", "pcm_s16le", mix])
        final = os.path.join(tmp, "final.wav")
        loudnorm_2pass(mix, final, "", TARGET)  # the final mix back to −14
        mix = final
        print(f"music: from {start:.2f} s of the track, bed {mtarget:.0f} LUFS, gap ~{a.gap:.0f} dB, sidechain 3:1")

    # a sound a few ms shorter than the picture took its last frames away with -shortest; one much shorter is a fault, left for the check
    pad = ["-af", f"apad=whole_dur={whole(D)}"] if 0 < D + 0.002 - (dur(mix, "a") or 0) < 0.1 else []
    clear = ["-metadata", "comment="] if master_tag(a.input) else []  # a voice master is checked for -14 LUFS
    run(["ffmpeg", "-y", "-hide_banner", "-i", a.input, "-i", mix, "-map", "0:v:0", "-map", "1:a:0",
         *pad, "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", *clear, "-movflags", "+faststart",
         a.output])
    return report(*acceptance(a.output, D))


if __name__ == "__main__":
    main()
