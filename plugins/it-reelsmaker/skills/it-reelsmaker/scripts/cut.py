# -*- coding: utf-8 -*-
"""Rough cut from a cut list: segments, speed-up, color, subtitles on the new timeline.

Everything that differs between videos lives in edit/<id>/cut.json, so no new code is written per video:

    python scripts/cut.py edit/4821 --dry-run        # check the cut list: segments, lengths, total, words per segment
    python scripts/cut.py edit/4821 [--speed 1.15]   # build final.mp4 + captions.json + edl.json

cut.json (paths are relative to the project root, or to edit/<id>, or absolute):
    {
     "fps": 30,
     "speed": 1.15,
     "sources": {"main": {"file": "IMG_4821.MOV", "transcript": "edit/4821/transcripts/IMG_4821.json"}},
     "look": {"correct": "colorbalance=rs=-0.02", "lut": "brand", "lut_mix": 0.6, "grade": "eq=contrast=1.05"},
     "scale": "auto",
     "ranges": [{"source": "main", "start": 1.567, "end": 12.967, "beat": "hook", "speaker": "A"},
                {"start": 14.767, "end": 20.767, "beat": "the answer", "speaker": "B",
                 "speakers": [{"from": 18.2, "to": 19.1, "speaker": "A"}]}],
     "fix": {"recruter": "recruiter"},
     "fix_at": [{"text": "all", "at": 16.16, "to": "everything"}],
     "retime": [{"text": "Hi", "at": 0.0, "start": 0.68, "end": 0.84}],
     "keep": [{"text": "it", "at": 41.2, "words": 5}],
     "extract": {"broll_pool": {"source": "main", "start": 25.75, "end": 27.05}},
     "level": true
    }

sources     one or more source files; each may set its own "speed" (two angles recorded at different paces).
            "transcript": word timings ({"words": [{"text", "start", "end", "type"}]}); by default
            edit/<id>/transcripts/<file stem>.json. Without a transcript the cut is built without subtitles.
ranges      segments in source seconds, in the order of the video; edges from speech_mask.py. "source" may be
            left out when there is only one source. Edges are snapped to the frame grid. Two speakers (subtitles
            colored per speaker): "speaker" names who speaks in the range, and "speakers" lists switches inside it
            ({"from", "to"} in source seconds, a word belongs where its middle is); the label goes onto each caption
            word, and captions.json -> "speakers" lists the labels in sorted order (the first gets the first color).
            Without them a transcript's own labels ("speaker", or "speaker_id") are kept. One microphone: identify
            the speakers by their lips (SKILL.md step 2), a diarizer mixes them up.
look        color in two steps. "correct": an ffmpeg filter chain that fixes this source (white balance, green
            cast, exposure), applied BEFORE the LUT; the white balance is measured, not set by eye:
            balance.py edit/<id> --write; "lut": "brand" (the HALD LUT of the video's brand,
            brand.json -> lut.hald) or a HALD image file; "lut_mix" its strength 0..1 (start at 0.5-0.7 and compare
            face stills before and after); "grade": a filter chain applied AFTER the LUT (contrast, sharpness).
            Without "look" the color stays as shot. An HDR source (HLG or PQ, a phone's HDR video) is made an ordinary bt709
            picture before all of it (ffmpeg with zscale; without it a warning says what to do).
balance     written by balance.py --write: the look, sources, scale and ranges the white balance was measured on; cut.py
            runs balance.py itself before the build when they changed (a --ref measurement is only flagged; false:
            never; --no-balance: not this time).
scale       "auto": a vertical source that is not 1080x1920 is scaled (and cropped if its aspect is not 9:16) to
            1080x1920 with lanczos; a horizontal source keeps its size (the framed format places it in Remotion);
            "none": never scale.
fix, fix_at transcription fixes: every occurrence of a word, or one occurrence near a source second (±0.02 s).
            "to": "" removes the word from the subtitles (a word only the local model heard, a stray "uh"):
            "fix_at": [{"text": "you", "at": 46.4, "to": ""}]; the sound is not touched. "text" is the word as the
            transcript has it and "at" its start AFTER retime: for a retimed word, its new "start". "fix" may also
            be a list of ["word", "replacement"] pairs; punctuation around the word stays ("Akme" corrects "Akme," too).
            An entry of the three that matches no word is named, in --dry-run as well.
retime      exact timings of main words measured on the waveform: (word, transcript start) -> (start, end).
            fix_at and retime entries may name a "source": then only that source's words (the pieces of one long
            recording, longform.py extract, each start at 0 s, so "at" alone can match a word of another piece).
keep        phrases the subtitles never split: {"text": first word as the transcript has it, "at": its start (after
            retime, ±0.02 s), "words": N (2+) subtitle words from it, "source" optional, as in fix_at}. Their caption
            words get one group id ("keep": "k1"; a phrase the cut shows twice: "k1", "k1-2"), and the kit puts the group
            on one subtitle block, two lines if needed, past the mode's word and character limits (a 5-word punchline
            split over two plates read in two beats). A group too wide even for two lines falls back to the normal
            split with a warning in the render log. --dry-run lists the groups; a mark that matches nothing is named.

A transcript word that the cut leaves out of every range although it sits in a short gap (up to 1 s) removed between
two ranges of one source is named in a warning, in --dry-run too: a quiet syllable below the speech threshold is cut
as a pause (T4: a quiet two-letter word at -35..-40 dBFS under a -33.6 threshold left the sound and the subtitles
without a word). Check it by ear; lower speech_mask.py --thr or extend the range over it.
A word the transcript marks "est": true (heard only by a cloud transcript, its time estimated) that the cut shows
is named too, in --dry-run as well: listen, and remove it with fix_at -> "" if it is not said.
Two adjacent pieces whose subtitles share an identical run of 3+ words are named as well (a whole take left in next to
its repeat: "the video jumps back"); a piece that replays the same seconds of its source (a teaser) is not.
level       speech leveling over the whole cut, on by default (false: the audio as recorded, only the cut fades).
extract     extra clips from the sources for Remotion (cutaways from the same footage), same color, no sound:
            edit/<id>/<name>.mp4. A B-roll insert from the project's own videos gets the same look too:
            footage.py pick (project footage) and footage.py prepare --look edit/<id>.

How it is built (checked on real renders):
  - each segment is encoded on its own: -ss/-t, setpts for the speed-up, fps, color, atempo (pitch kept),
    30 ms audio fades at every cut (otherwise clicks); a source that stands still at the cut (a screen recording keeps a
    frame only when something changed) is read from the frame on screen there;
  - video and audio are joined SEPARATELY: the video with the concat demuxer and -c copy (it starts at exactly 0),
    the audio with the concat filter, each segment padded and trimmed to its video length, one AAC encode, then
    mux with -c copy +faststart. A combined concat of segments with AAC audio shifts the video start by ~21 ms
    (AAC priming), and Remotion then fails with "No frame found at position";
  - speech leveling (on by default; "level": false in cut.json or --no-level turns it off): the joined audio is
    measured on its speech only and every piece, and every stretch inside a long piece, is brought to one speech
    level (two takes in different places, a speaker who leans back or turns away), pauses hold their gain, ±8 dB at
    most; details in level.py. The audio before leveling stays in clips/audio_only.m4a;
  - at the end: video and audio start at 0 and have the same duration, otherwise exit code 1.
Output in edit/<id>/: final.mp4, captions.json (segments src_start/src_end/out_start/out_dur + words on the new
timeline; shots: the picture track, pic_track.py, a copy of the segments while the picture is the sound's), edl.json
(sources and ranges for speech_mask.py --edl, the same shots), clips/ (intermediate segments).
A narration with no picture (every source is sound only: a phone recording, .m4a .wav .mp3 .ogg .opus) is cut by the
same cut.json into edit/<id>/voice.wav instead of final.mp4 (no look, balance or extract); a second run with nothing
changed prints "cached" (--force rebuilds). Details: cut_voice.py.
"""
import argparse, functools, json, math, os, re, sys, unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from level import describe as describe_level, level_audio, takes
from passport import media_of
from pic_track import copy_shots, one_mark
from reels_common import (PHOTO_EXT, brand_file, edit_dir, file_mark, inside, load_config, load_json, locked, no_gap, packets_end, probe, project_root, publish, put_in_place,
                          run, safe_slug, said_text, significant, speaker_of, take_words, utf8_stdio, warn, words_in)

FADE = 0.03
MIN_WORD = 0.08  # s: the shortest word on the subtitle timeline
LUT_MIX = 0.6
MIN_VOICE = 1.0  # s: a sound-only source shorter than this is no narration
REPLAY = 0.2     # s: two pieces of one source overlapping by more than this replay the same speech (a teaser, a restart)
GAP_MAX = 1.0    # s: a gap this short between two pieces of one run is a removed pause, not a dropped line
KEEP_CHARS = 48  # characters: a keep phrase longer than this may not fit two subtitle lines (Plate, Accent): named
STANDS = 1.0     # s: a sound longer than its picture by more goes on over the last frame; by less, the cut ends with the picture
JOIN_REPEAT = 3  # words: an identical run this long in two adjacent pieces is a take said twice (repeats_at_joins)
SLOW_MIN = 0.75  # a picture shot slowed further repeats its frames visibly (no interpolation in the core)


def resolve(p, project, e):
    """A path from cut.json: absolute, or relative to the project root, or to the video folder."""
    p = Path(str(p))
    if p.is_absolute():
        return p
    for base in (project, e):
        if (base / p).exists():
            return base / p
    return project / p


def one_transcript_each(e, sources, sound):
    """Two recordings with one file name (two cameras, IMG_0001.MOV in two folders) share transcripts/IMG_0001.json by
    default: one camera's words then lay over the other's picture (review 2026-12-19)."""
    from transcribe import other_source
    seen = {}
    for name in sources:
        sv = sources[name]
        if name not in sound or not sv["by_name"]:  # a transcript named in cut.json is the person's own choice
            continue
        twin = next((n for n, (p, t) in seen.items() if same_path(t, sv["transcript"]) and not same_path(p, sv["path"])), None)
        other = other_source((load_json(sv["transcript"], {}) or {}).get("source_identity"), sv["path"])
        if twin or other:
            sys.exit(f"cut.json: source {name!r} ({sv['path'].name}) would take the words of another recording"
                     + (f" ({twin!r} has the same file name)" if twin else f" ({other})")
                     + f" from {sv['transcript'].name}: copy one of the files under a name of its own "
                     f"({sv['path'].stem}-{name}{sv['path'].suffix}), transcribe it and point the source to it")
        seen[name] = (sv["path"], sv["transcript"])


def same_path(a, b):
    """The same place on disk, whether or not the file is there yet (letter case as the system treats it)."""
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def keep_originals(e, sources, audio, extras):
    """The build never writes over a file it reads. A recording kept as edit/<id>/voice.wav was replaced by the shorter
    narration cut from it, and an extract named like a source (or "final") replaced that file (review 2026-12-19)."""
    out = {"voice.wav" if audio else "final.mp4": e / ("voice.wav" if audio else "final.mp4")}
    for name in extras:
        p = extract_path(e, name)
        twin = next((k for k, q in out.items() if same_path(p, q)), None)
        if twin or p.stem.lower() == "final":
            sys.exit(f"cut.json: extract {name!r} would write over {twin or 'final.mp4'}: give it another name")
        out[f"extract {name}"] = p
    for name, sv in sources.items():
        hit = next((k for k, p in out.items() if same_path(p, sv["path"])), None)
        if hit or same_path(sv["path"].parent, e / "clips"):
            sys.exit(f"cut.json: source {name!r} is {sv['path']}, a file this build writes itself ({hit or 'clips/'}): the "
                     f"original would be lost. Move or rename the recording (for example "
                     f"{(e / 'src' / ('original-' + sv['path'].name)).as_posix()}) and point the source to it")


def load_cut(e, project, speed_arg=None):
    """cut.json, checked and with every default filled in. Errors stop the script with a clear message."""
    f = e / "cut.json"
    cut = load_json(f)
    if not isinstance(cut, dict):
        sys.exit(f"no cut list: {f} (see python scripts/cut.py --help for its format)")
    for field, kind, items, ex in (("sources", dict, (dict, str), '{"main": "IMG_4821.MOV"}'),
                                   ("ranges", list, dict, '[{"source": "main", "start": 0.7, "end": 6.4}]'),
                                   ("extract", dict, dict, '{"insert_a": {"source": "main", "start": 41.0, "end": 44.0}}')):
        v = cut.get(field) or kind()
        bad = [v] if not isinstance(v, kind) else [x for x in (v.values() if kind is dict else v) if not isinstance(x, items)]
        if bad:
            sys.exit(f"cut.json: {field}: {json.dumps(bad[0], ensure_ascii=False)[:80]}: expected {ex}")
    try:
        fps = float(cut.get("fps", 30))
    except (ValueError, TypeError):
        sys.exit("cut.json: fps must be a finite positive number")
    if not math.isfinite(fps) or fps <= 0:
        sys.exit("cut.json: fps must be a finite positive number")
    fps = int(fps) if fps.is_integer() else fps
    speed = float(speed_arg or cut.get("speed") or 1.0)
    srcs = cut.get("sources") or {}
    if not srcs:
        sys.exit("cut.json: no sources")
    sources = {}
    for name, sv in srcs.items():
        sv = {"file": sv} if isinstance(sv, str) else dict(sv)
        if not sv.get("file"):
            sys.exit(f"cut.json: source {name!r} has no file")
        path = resolve(sv["file"], project, e)
        if not path.is_file():
            sys.exit(f"cut.json: source {name!r}: no file {path}")
        sp = float(speed_arg or sv.get("speed") or speed)
        if not 0.5 <= sp <= 2.0:
            sys.exit(f"cut.json: source {name!r}: speed {sp} is outside 0.5..2.0")
        tr = sv.get("transcript")
        tr = resolve(tr, project, e) if tr else e / "transcripts" / f"{path.stem}.json"
        sources[name] = {"path": path, "speed": sp, "transcript": tr, "info": probe(path), "own_look": sv.get("look"),
                         "by_name": not sv.get("transcript")}
        sound_only_checks(name, path, sources[name]["info"])
        if sv.get("look") is not None and not isinstance(sv["look"], dict):
            sys.exit(f"cut.json: source {name!r}: look is an object like the video's look (correct, lut, lut_mix, grade)")
    ranges = []
    for k, r in enumerate(cut.get("ranges") or []):
        src = r.get("source") or (next(iter(sources)) if len(sources) == 1 else None)
        if src not in sources:
            sys.exit(f"cut.json: range {k}: source {r.get('source')!r} is not in sources")
        s, t = validate_range(r, sources[src], fps, f"range {k}")
        ranges.append({"source": src, "start": s, "end": t, "beat": r.get("beat", ""),
                       "speaker": speaker_of(r), "speakers": speaker_switches(r, k)})
    silent = no_speech(e)  # reel.json -> voice: none: the text is the clock, the picture is all there is
    if silent and ranges:
        sys.exit("cut.json: ranges are the sound of a voice, but reel.json -> voice is none (a no-speech reel): remove "
                 "the ranges, or set the voice (reelcfg.py save edit/<id> --set voice=on_camera)")
    if not ranges and not silent:
        sys.exit("cut.json: no ranges")
    clock = None
    if silent:
        from vp_script import timing_of
        _, tm = timing_of(e)  # a missing or stale timing stops here: visual_plan.py script
        from vp_script import clock_id
        clock = {"duration": tm["duration"], "id": clock_id(tm),
                 "blocks": {b["id"]: (b["start"], b["start"] + b["dur"]) for b in tm["blocks"]}}
        if not cut.get("picture"):
            sys.exit('cut.json: a no-speech reel needs picture blocks (the clips over the text): "picture": [...]')
    import cut_picture
    try:
        picture = cut_picture.blocks_of(cut.get("picture"), sources)
    except cut_picture.PictureError as x:
        sys.exit(f"cut.json: {x}")
    sound = {r["source"] for r in ranges}
    one_transcript_each(e, sources, sound)
    # a narration with no picture anywhere: voice.wav (cut_voice.py); a voice over a picture of its own (a picture
    # block, or sound-only and video sources together): final.mp4 through cut_picture.py
    audio = not picture and all(sv["info"].get("w") is None for sv in sources.values())
    mixed = not audio and any(sources[n]["info"].get("w") is None for n in sound)
    if audio and cut.get("look"):
        warn("cut.json: look is ignored: the sources are sound only (no picture to color)")
    look = {} if audio else (cut.get("look") or {})
    base = norm_look(look, e, project, "look")
    for name, sv in sources.items():
        own = sv.pop("own_look")
        sv["look"] = norm_look({**look, **own}, e, project, f"sources.{name}.look") if own and not audio else None
        sv["look_id"] = look_id(sv["look"]) if sv["look"] else None
    keep_originals(e, sources, audio, cut.get("extract") or {})
    scale = cut.get("scale", "auto")
    if scale not in ("auto", "none"):
        sys.exit("cut.json: scale must be \"auto\" or \"none\"")
    shown_only = {sh.get("source") for b in picture for sh in b["shots"] if not sh.get("fill")} - sound
    for name, sv in sources.items():
        sv["scale"] = "" if name in shown_only else scale_filter(sv["info"], scale, name)
    geometry = set()
    for r in ([] if audio else ranges):  # a narration has no output geometry
        sv = sources[r["source"]]
        info = sv["info"]
        if info.get("w") is None and (picture or mixed):
            continue  # a recorded voice under a picture of its own: the picture sets the geometry
        w, h = (1080, 1920) if sv["scale"] else (info.get("w"), info.get("h"))
        if not w or not h:
            sys.exit("cut.json: cannot determine output geometry")
        geometry.add((w, h, "1:1"))  # video_graph normalizes SAR after scaling
    if not audio and (len(geometry) > 1 or not geometry and not (picture or mixed)):
        sys.exit("cut.json: mismatched output geometry/SAR across segments")
    gw, gh = next(iter(geometry))[:2] if geometry else (1080, 1920)
    for name in shown_only:  # a picture source lies in the video as a cover of its frame (cut_picture.py, footage.prepare)
        if sources[name]["info"].get("w") and (sources[name]["info"]["w"], sources[name]["info"]["h"]) != (gw, gh):
            sources[name]["scale"] = (f"scale={gw}:{gh}:force_original_aspect_ratio=increase:flags=lanczos,"
                                      f"crop={gw}:{gh}")
    for name, sv in sources.items():  # the frame after the scaling (balance.py: a still, a --ref box)
        sv["size"] = ((gw, gh) if name in shown_only else (1080, 1920)) if sv["scale"] else \
            (sv["info"].get("w") or 1080, sv["info"].get("h") or 1920)
    extras = cut.get("extract") or {}
    if audio and extras:
        sys.exit(f"cut.json: extract {', '.join(extras)}: the sources are sound only, there is no picture to extract")
    for name, x in extras.items():
        extract_path(e, name)
        src = x.get("source") or (next(iter(sources)) if len(sources) == 1 else None)
        if src not in sources:
            sys.exit(f"cut.json: extract {name}: unknown source")
        extras[name] = {**x, "end": validate_range(x, sources[src], fps, f"extract {name}")[1]}
        if sources[src]["info"].get("w") is None:
            sys.exit(f"cut.json: extract {name}: its source {src} is sound only, there is no picture to extract")
        if round((float(extras[name]["end"]) - float(x["start"])) * fps) < 1:  # cut at its own speed, whatever the speech has
            sys.exit(f"cut.json: extract {name}: shorter than one frame")
    return {"fps": fps, "speed": speed, "sources": sources, "ranges": ranges, **base,
            "fix": fix_map(cut.get("fix")), "fix_at": word_fixes(cut.get("fix_at"), "fix_at", ("to",), sources),
            "retime": word_fixes(cut.get("retime"), "retime", ("start", "end"), sources), "extract": extras,
            "keep": word_fixes(cut.get("keep"), "keep", ("words",), sources),
            "level": cut.get("level", True) is not False, "audio_only": audio,
            "picture": picture, "own_picture": bool(picture or mixed), "clock": clock}


def no_speech(e):
    """reel.json -> voice: none (a preset writes its answers there too): a no-speech reel. The file alone is read, so
    a talking-head cut prints nothing new and needs no brand."""
    reel = load_json(e / "reel.json", {}) or {}
    return isinstance(reel, dict) and reel.get("voice") == "none"


def split_filters(chain):
    """A filter chain split at its top-level commas, as ffmpeg reads it: a comma in quotes or after a backslash is part of an
    argument, and a backslash inside quotes is a plain character."""
    out, cur, quote, esc = [], "", False, False
    for ch in chain or "":
        if esc:
            cur, esc = cur + ch, False
        elif ch == "\\" and not quote:
            cur, esc = cur + ch, True
        elif ch == "'":
            cur, quote = cur + ch, not quote
        elif ch == "," and not quote:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    out.append(cur.strip())
    return [f for f in out if f]


# The filters a look may have: color, sharpness, noise and the frame's shape. ffmpeg has others that write a file wherever the chain
# says (metadata=print:file=...) or load a library, and a project can come from another person (review 2027-01-02)
LOOK_FILTERS = set("""atadenoise avgblur bilateral bm3d boxblur bwdif cas chromanr chromashift colorbalance colorchannelmixer colorcontrast
    colorcorrect colorize colorlevels colormatrix colorspace colortemperature convolution crop curves dctdnoiz deband deblock dblur
    deflicker drawbox drawgrid eq estdif exposure fade fftdnoiz fillborders format gblur geq gradfun grayworld greyedge hflip histeq
    hqdn3d hsvhold hue huesaturation il lenscorrection limiter lut lut1d lut3d lutrgb lutyuv median monochrome negate nlmeans noise
    normalize null owdenoise pad pixelize removegrain rgbashift rotate scale selectivecolor setdar setparams setrange setsar smartblur
    tmix tonemap tpad transpose unsharp vaguedenoiser vflip vibrance vignette w3fdif yadif yaepblur zoompan zscale""".split())
# curves has an option that writes a file (plot), also without its name, by its place in the list: each of its arguments after the preset is
# one of these, named, and without a backslash, which ffmpeg reads twice
CURVES = re.compile(r"preset=\w+|(?:master|m|red|r|green|g|blue|b|all|interp)=[\d./ a-z]*")


def plain_chain(chain, label):
    """A chain of LOOK_FILTERS and nothing else, or the command stops. -> the chain without the commas around it."""
    chain = str(chain or "").strip().strip(",")
    if any(c in chain for c in ";[]"):
        sys.exit(f"{label} must be a plain filter chain (no ';' or '[...]' labels)")
    bare = re.sub(r"\\.|'[^']*'", "", chain, flags=re.S)
    if "'" in bare or "\\" in bare:
        sys.exit(f"{label}: a quote is not closed, or the chain ends with a backslash: {chain}")
    for f in split_filters(chain):
        name, _, args = f.partition("=")
        name = name.partition("@")[0].strip()
        if name not in LOOK_FILTERS:
            sys.exit(f"{label}: the filter {name!r} is not one a look may have: color, sharpness, noise and frame filters only "
                     f"(eq, curves, colorbalance, unsharp, hqdn3d, pad ...)")
        args = args.replace("'", "")
        points = args.split(":")
        points = points[1:] if re.fullmatch(r"\s*\w*\s*", points[0]) else points  # only the first may go without its name: the preset
        if name == "curves" and not all(CURVES.fullmatch(p.strip()) for p in points):
            sys.exit(f"{label}: curves takes a preset, or points with the channel's name (curves=red=0/0 1/1:blue=0/0 1/1)")
        if re.search(r"(?:^|:)\s*/", args.replace("\\", "")) or "psfile" in args:  # /option=file: its value is read from a file
            sys.exit(f"{label}: {name} takes its values from a file: write them here (a LUT goes into look.lut)")
    return chain


def norm_look(look, e, project, label="look"):
    """A look of cut.json (the video's, or a source's merged over it) -> {grade, correct, lut, lut_mix}: one shape for
    every chain that colors the picture (look_chain), so a place's own color and the video's are applied the same way
    and a LUT is never applied twice."""
    look = look or {}
    grade, correct = (plain_chain(look.get(k), f"cut.json: {label}.{k}") for k in ("grade", "correct"))
    lut = look.get("lut")
    if lut == "brand":
        _, _, _, bdir, brand = load_config(e)
        hald = ((brand or {}).get("lut") or {}).get("hald")
        lut = brand_file(hald, bdir, project) if hald else None
        if not lut:
            warn(f"{label}.lut = brand, but the video's brand has no HALD LUT (brand.json -> lut.hald): no LUT")
    elif lut:
        lut = resolve(lut, project, e)
        if not lut.is_file():
            warn(f"{label}.lut: no file {lut}: no LUT")
            lut = None
    return {"grade": grade, "correct": correct, "lut": str(lut) if lut else None,
            "lut_mix": float(look.get("lut_mix", LUT_MIX))}


def look_id(lk):
    """A short fingerprint of a source's own look (captions.json shots -> look)."""
    import hashlib
    return hashlib.sha1(json.dumps(lk, sort_keys=True).encode()).hexdigest()[:10]


def reload_looks(c, e, project):
    """The looks of cut.json again (after balance.py --write changed a correction), the rest of the cut list kept."""
    cut = load_json(e / "cut.json") or {}
    look = cut.get("look") or {}
    c.update(norm_look(look, e, project, "look"))
    for name, sv in c["sources"].items():
        own = (cut.get("sources") or {}).get(name)
        own = own.get("look") if isinstance(own, dict) else None
        sv["look"] = norm_look({**look, **own}, e, project, f"sources.{name}.look") if own else None
        sv["look_id"] = look_id(sv["look"]) if sv["look"] else None


def sound_only_checks(name, path, info):
    """A source with no stream at all (an empty or damaged file) and a sound-only source too short to be a narration
    stop here with what is wrong with the file (before, a range or geometry error said nothing about it)."""
    if info.get("w") is None and not info.get("has_audio"):
        sys.exit(f"cut.json: source {name!r}: {path.name} has no sound and no picture (an empty or damaged file)")
    if info.get("w") is None and (info.get("dur") or 0) < MIN_VOICE:
        sys.exit(f"cut.json: source {name!r}: {path.name} is {info.get('dur') or 0:.1f} s long: too short for a video "
                 f"(a narration of {MIN_VOICE:g} s or more)")


def sound_only(e, project):
    """Every source of cut.json is a file with sound and no picture (a narration): no white balance to measure."""
    cut = load_json(e / "cut.json")
    srcs = cut.get("sources") if isinstance(cut, dict) else None
    if not isinstance(srcs, dict) or not srcs:
        return False
    paths = [resolve((sv.get("file") if isinstance(sv, dict) else sv) or "", project, e) for sv in srcs.values()]
    if not all(p.is_file() for p in paths):
        return False
    return all(probe(p).get("w") is None for p in paths)


def fix_map(v):
    """cut.json "fix": {"word": "to"}, or a list of ["word", "to"] pairs (written by hand that way it crashed the cut
    with an AttributeError) -> {word: to}. A malformed value stops with a clear message."""
    if not v:
        return {}
    if isinstance(v, list):
        if not all(isinstance(x, (list, tuple)) and len(x) == 2 for x in v):
            sys.exit("cut.json: fix is {\"word\": \"replacement\"} or a list of [\"word\", \"replacement\"] pairs")
        v = {x[0]: x[1] for x in v}
    if not isinstance(v, dict) or not all(isinstance(k, str) and isinstance(x, str) for k, x in v.items()):
        sys.exit("cut.json: fix is {\"word\": \"replacement\"} (strings; \"\" removes the word from the subtitles)")
    return v


def word_fixes(v, name, fields, sources=None):
    """cut.json "fix_at" / "retime" / "keep": a list of {"text", "at", ...} entries, checked (a dict or an entry without "at"
    crashed the cut with an AttributeError or a KeyError). An optional "source" (a name in "sources") limits the entry to
    that source: the pieces of a long recording each start at 0 s, so the same word at the same second of two pieces
    would otherwise both get the fix."""
    if not v:
        return []
    shape = {"fix_at": '[{"text": "word", "at": 16.16, "to": "replacement"}]',
             "retime": '[{"text": "word", "at": 0.0, "start": 0.68, "end": 0.84}]',
             "keep": '[{"text": "first word", "at": 41.2, "words": 5}] (words: 2 or more)'}[name]
    if not isinstance(v, list):
        sys.exit(f"cut.json: {name} is a list: {shape}")
    out = []
    for n, x in enumerate(v):
        try:
            if not isinstance(x, dict) or not isinstance(x["text"], str):
                raise TypeError
            r = {**x, "at": float(x["at"])}
            for f in fields:
                r[f] = x[f] if f in ("to", "words") else float(x[f])
            if name == "keep" and (isinstance(r["words"], bool) or not isinstance(r["words"], int) or r["words"] < 2):
                raise ValueError
            if name == "fix_at" and not isinstance(r["to"], str):
                raise TypeError
            if not all(math.isfinite(r[f]) for f in ("at", *fields) if f not in ("to", "words")):
                raise ValueError
            if name == "retime" and r["end"] <= r["start"]:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            sys.exit(f"cut.json: {name}[{n}] {json.dumps(x, ensure_ascii=False)}: expected {shape}"
                     + (" with end after start" if name == "retime" else ""))
        if r.get("source") is not None and sources is not None and r["source"] not in sources:
            sys.exit(f"cut.json: {name}[{n}]: unknown source {r['source']!r} (sources: {', '.join(sources)})")
        out.append(r)
    return out


def for_source(r, src):
    """A fix_at / retime / keep entry applies to this source: it names no source, or this one."""
    return r.get("source") is None or r["source"] == src


def speaker_switches(r, k):
    """A range's "speakers": [(from, to, label)] in source seconds; a malformed entry stops with a clear message."""
    out = []
    for n, x in enumerate(r.get("speakers") or []):
        try:
            a, b, who = float(x["from"]), float(x["to"]), speaker_of(x)
        except (KeyError, TypeError, ValueError):
            sys.exit(f"cut.json: range {k}: speakers[{n}] needs \"from\", \"to\" (source seconds) and \"speaker\"")
        if who is None or not (math.isfinite(a) and math.isfinite(b)) or b <= a:
            sys.exit(f"cut.json: range {k}: speakers[{n}]: \"to\" after \"from\" and a \"speaker\" label are needed")
        out.append((a, b, who))
    return out


def extract_path(e, name):
    return inside(e, e / f"{safe_slug(name, 'extract name')}.mp4", "extract output")


def validate_range(r, source, fps, label):
    try:
        s, t, dur = float(r["start"]), float(r["end"]), float(source["info"]["dur"])
    except (KeyError, TypeError, ValueError):
        sys.exit(f"cut.json: {label}: finite start/end and source duration required")
    # a phone's sound may end half a second after its picture, and speech_mask.py proposes the end of the sound
    over, last = 1 / fps, dur
    if dur + over < t and source["info"].get("w") is not None and source["info"].get("has_audio"):
        over = (packets_end(source["path"], "a:0") or dur) - dur
        if over > STANDS:
            last = dur + over
    if not all(math.isfinite(v) for v in (s, t, dur)) or s < 0 or t <= s or s >= last or t > dur + over:
        sys.exit(f"cut.json: {label}: invalid range {s:g}-{t:g} or outside source duration ({dur:.3f} s)")
    if last > dur:
        warn(f"{label} ends at {t:.3f} s, the picture of the source at {dur:.3f} s and its sound at {last:.3f} s: the last picture "
             f"stands still to the end, as a screen recorder leaves it when nothing moves. A file copied in part looks the same: check it")
    last = math.floor(last * fps + 1e-6) / fps
    if source["info"].get("w") is not None and round(t * fps) > round(last * fps):
        # speech up to the very end of the recording: its sound is often a little longer than its picture, and the build
        # stopped after all the encoding on the one frame that is not there (review 2026-12-23)
        if t > dur + 1e-6:
            warn(f"{label} ends at {t:.3f} s, the picture of the source at {dur:.3f} s: cut at {last:.3f} s, its last frame")
        t = last
    n = round((round(t * fps) - round(s * fps)) / source["speed"])
    if n < 1:
        sys.exit(f"cut.json: {label}: range must contain at least one output frame")
    return s, t


def stands(src, t):
    """Whether the picture of a source is over before second t: its last frame then stands (validate_range has let it through)."""
    info = src.get("info") or {}
    return info.get("w") is not None and info.get("dur") is not None and t > info["dur"] + 1e-6


def scale_filter(info, mode, name):
    w, h = info.get("w"), info.get("h")
    if mode == "none" or not w or not h or (w, h) == (1080, 1920):
        return ""
    if w > h:
        warn(f"{name}: horizontal source {w}x{h} kept at its size (the framed format places it in Remotion)")
        return ""
    if abs(w / h - 9 / 16) < 0.01:
        return "scale=1080:1920:flags=lanczos"
    return "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920"


def key_lead(path, info, s):
    """How many seconds before second s a file that has to be opened at a key frame is opened, else 0. ffmpeg seeks an MPEG-TS (a stream,
    a TV or camcorder recording) to the second itself, wherever the key frames are: nothing before the next one can be
    decoded, and with rare ones the piece came out empty. Half a second of margin before the key frame."""
    if s <= 0 or (info or {}).get("format") not in ("mpegts", "mpeg"):
        return 0.0
    t0, back = info.get("start") or 0.0, 10.0
    while back < s:
        r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,flags", "-read_intervals",
                 f"{t0 + s - back:.6f}%{t0 + s:.6f}", "-of", "json", path])
        keys = [t for p in json.loads(r.stdout or "{}").get("packets", []) if "K" in p.get("flags", "") and "pts_time" in p
                and (t := float(p["pts_time"]) - t0) <= s]
        if keys:
            return min(s, s - max(keys) + 0.5)
        back *= 4
    return s


def still_before(path, info, s, step):
    """How many seconds before second s the frame on screen at s begins, when the next one comes later than the first output
    frame (step: its length in source seconds); else 0. A screen recording keeps a frame only when something changed:
    a seek into a still stretch drops the frame on screen, and fps filled the gap with the next one, so the settings were
    open while the voice still said "we open the settings" (review 2026-12-23). Only the packets' times near s are read, from
    the key frame before it. The frames are out of order there, so reading may stop a little early: the frame found is
    then an older one, and the seek starts earlier than it has to."""
    if s <= 0:
        return 0.0
    lead = key_lead(path, info, s)
    if lead:  # the frames from the key frame on are all read, the one on screen at s too
        return lead
    t0 = info.get("start") or 0.0
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time", "-read_intervals",
             f"{t0 + s:.6f}%{t0 + s + 1:.6f}", "-of", "json", path])
    times = [float(p["pts_time"]) - t0 for p in json.loads(r.stdout or "{}").get("packets", []) if "pts_time" in p]
    shown, later = [t for t in times if t <= s + 1e-4], [t for t in times if t > s + 1e-4]
    if not shown or (later and min(later) - s < 1.5 * step):
        return 0.0
    return s - max(0.0, max(shown) - 0.001)


def from_seek(lead, speed):
    """setpts after a seek `lead` seconds before the piece's first second: that second is 0 (still_before)."""
    return f"setpts=(PTS-{lead:.6f}/TB)/{speed}"


# the transfer curves of HDR video -> their names for people (a phone writes HLG, some Android phones PQ)
HDR = {"arib-std-b67": "HLG", "smpte2084": "PQ"}
BT709 = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
_said = set()


@functools.lru_cache(maxsize=None)
def has_zscale():
    return " zscale " in run(["ffmpeg", "-hide_banner", "-filters"]).stdout


def to_sdr(path, info):
    """The filters that make an HDR video or photo (HLG or PQ, bt2020) an ordinary bt709 picture; "" for any other, and for HDR when
    this ffmpeg cannot (said once a file; the HDR marks then stay, so Remotion still shows the right hues). They go before every
    other color step: read as they are, HDR values gave a pale skin and an orange red (review 2026-12-23). White is
    203 nits, as BT.2408 has it; mobius keeps skin and white where an SDR camera puts them and bends only the highlights
    (up to 1000 nits)."""
    curve = (info or {}).get("transfer")
    if curve not in HDR:
        return ""
    if not has_zscale():
        if str(path) not in _said:
            _said.add(str(path))
            warn(f"{Path(path).name}: HDR ({HDR[curve]}), and this ffmpeg cannot convert it (it has no zscale filter): "
                 f"the colors of the rough cut are pale, and the white balance and a LUT work on them. Install a full ffmpeg "
                 f"build (one with libzimg), or export the file as SDR, and build again")
        return ""
    photo = Path(path).suffix.lower() in PHOTO_EXT  # through RGB: zscale refuses an odd width in yuv420p
    # a video of the bt709 matrix with an HDR curve: an extract by an older cut.py, which changed the matrix alone
    matrix = "gbr" if photo else "bt709" if info.get("matrix") == "bt709" else "bt2020nc"
    return (("format=gbrp12le," if photo else "")
            + f"zscale=tin={curve}:pin=bt2020:min={matrix}:t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,"
              f"tonemap=mobius:param=0.5:peak=4.93:desat=0,zscale=t=bt709:" + ("r=pc,format=gbrp" if photo else "m=bt709:r=tv,format=yuv420p"))


def video_graph(c, src, speed, out_label="v", lead=0.0, video="[0:v]", hold=False):
    """filter_complex for the video: speed, fps, scale, HDR to SDR, source correction, LUT (input 1), grade, yuv420p.
    lead, video: the input was opened that much earlier (still_before), and its label. hold: the last frame stands on without
    an end (stands()), so the output needs its -frames:v; before the speed and the fps grid, which would drop a frame older than 0.
    The fps grid starts at 0 (start_time=0): a range snapped to the output grid may start between two source frames
    (a 25 fps source cut at 30 fps), its first source frame then came 0.02 s after 0, landed on slot 1, and the
    segment began at 1/30 s and ended a frame short under -t (a 25 fps talk: 729 frames of 738). Timestamps stay
    those of the source after the input seek (PTS, not PTS-STARTPTS), so the picture keeps time with the sound."""
    chain = ["tpad=stop=-1:stop_mode=clone"] if hold else []
    if lead:
        chain.append(from_seek(lead, speed))
    elif speed != 1.0:
        chain.append(f"setpts=PTS/{speed}")
    chain.append(f"fps={c['fps']}:start_time=0")
    if src["scale"]:
        chain.append(src["scale"])
    return look_chain(src.get("look") or c, video + ",".join(chain), out_label, matrix=(src.get("info") or {}).get("matrix"),
                      sdr=to_sdr(src.get("path"), src.get("info")))


HALD_IN = "format=rgb24"  # haldclut swaps the channels of planar RGB (ffmpeg 9.1): a red photo came out blue, exit code 0


def look_chain(c, head, out_label="v", lut_in="[1:v]", matrix=None, sdr="", converted=False):
    """The look after a filter chain (head) that ends in the frame to color: look.correct, the LUT at lut_mix (the
    HALD image on input lut_in), look.grade, then setsar and yuv420p -> [out_label]. One function for the rough cut,
    balance.py's still and footage.py's cutaways from the same shoot: they share one color (T2: a cutaway prepared
    with its own LUT step came out a different color from the cut around it). The range is always the video one: the
    pieces are joined without encoding, and a full-range phone clip or a photo changed the format in the middle of the
    file (ffmpeg restarts its filters there: a contact sheet lost the first ten seconds). The same for the color matrix: a
    source that names another one than bt709 (matrix: probe's; Android phones, old cameras) is converted, with the same
    colors on screen; one that names none is left alone (pic_track.one_mark). sdr: to_sdr's filters for an HDR source, before
    all of it; the result is then marked bt709 throughout, or Remotion would convert it a second time. converted: the head
    has them already (footage.py: before a backdrop or a move)."""
    if sdr:
        head += "," + sdr
    sdr = sdr or converted
    if c.get("correct"):
        head += "," + c["correct"]
    other = sdr or matrix not in (None, "", "unknown", "bt709", "gbr")
    tail = (f",{c['grade']}" if c.get("grade") else "") + ",setsar=1,scale=out_range=tv" + (":out_color_matrix=bt709" if other else "") \
        + ",format=yuv420p" + ("," + BT709 if sdr else ",setparams=colorspace=bt709" if other else "") + f"[{out_label}]"
    if not c.get("lut"):
        return head + tail
    mix = max(0.0, min(1.0, c.get("lut_mix", LUT_MIX)))
    if mix >= 0.999:
        return head + f",{HALD_IN}[p];[p]{lut_in}haldclut" + tail
    # blend's opacity is the weight of its FIRST input: the graded picture goes first. With the untouched one first the
    # strength worked backwards (0.6 gave 40 % of the LUT, 0.99 almost none; review 2026-12-19)
    return head + f",split[a][b];[b]{HALD_IN}[c];[c]{lut_in}haldclut[l];[l][a]blend=all_mode=normal:all_opacity={mix:.2f}" + tail


def lut_inputs(c):
    return ["-loop", "1", "-i", c["lut"]] if c["lut"] else []


def spoken_in(c):
    """{"language": code} for captions.json when all the transcripts are in one known language: the kit writes the scenes'
    numbers in it (3.5 or 3,5) instead of guessing it by the letters."""
    known = c.get("_languages") or set()
    return {"language": next(iter(known))} if len(known) == 1 and None not in known else {}


def load_words(c):
    """Words of every source's transcript with the retime fixes applied: {source: [word, ...]}."""
    out = {}
    import cut_picture
    from transcribe import whisper_language
    shown_only = set(cut_picture.picture_sources(c))  # a picture source: its sound is not used, it has no transcript
    for name, sv in c["sources"].items():
        if name in shown_only:
            out[name] = []
            continue
        doc = load_json(sv["transcript"])
        if not doc:
            warn(f"{name}: no transcript {sv['transcript']}: the cut is built without subtitles for this source")
            out[name] = []
            continue
        words = [dict(w) for w in doc.get("words", []) if w.get("type", "word") == "word" and str(w.get("text", "")).strip()]
        if words:
            c.setdefault("_languages", set()).add(whisper_language(doc.get("language_code")))
        for w in words:
            w["speaker"] = speaker_of(w)  # "speaker_id" on input becomes "speaker"
            for k, r in enumerate(c["retime"]):
                if for_source(r, name) and w["text"] == r["text"] and abs(w["start"] - float(r["at"])) < 0.02:
                    c.setdefault("_retimed", set()).add(k)
                    w["start"], w["end"] = float(r["start"]), float(r["end"])
            if w["end"] - w["start"] < MIN_WORD:  # Whisper gives some short words zero length; they would vanish
                w["end"] = w["start"] + MIN_WORD
        out[name] = words
    return out


def fixed(w, c, src=None):
    for r in c["fix_at"]:
        if (src is None or for_source(r, src)) and w["text"] == r["text"] and abs(w["start"] - float(r["at"])) < 0.02:
            return r["to"]
    if w["text"] in c["fix"]:
        return c["fix"][w["text"]]
    # the recognizer keeps the comma on the word: "Akme" is "Akme," at the end of a clause, and the name stayed wrong there
    # (review 2026-12-23). The marks around it stay; a word that is removed takes them with it
    left, core, right = bare_word(w["text"])
    to = c["fix"].get(core) if core else None
    return w["text"] if to is None else left + to + right if to.strip() else ""


def bare_word(text):
    """(the punctuation before a word, the word, the punctuation after it)."""
    text = str(text)
    inner = [k for k, ch in enumerate(text) if not ch.isspace() and not unicodedata.category(ch).startswith("P")]
    return (text[:inner[0]], text[inner[0]:inner[-1] + 1], text[inner[-1] + 1:]) if inner else (text, "", "")


def missed_fixes(c, words):
    """The transcription fixes of cut.json that match no word of the transcripts: the mistake they were written for stays in
    the subtitles, and nothing said so (review 2026-12-23)."""
    said = [(name, w) for name, heard in words.items() for w in heard]
    texts = {t for _, w in said for t in (str(w["text"]), bare_word(w["text"])[1])}
    out = [f"fix «{k}»: no such word in the transcript (its spelling and case as the transcript has them)" for k in c["fix"] if k not in texts]
    for name in ("fix_at", "retime"):
        for k, r in enumerate(c[name]):
            if name == "retime" and k in c.get("_retimed", ()) or name == "fix_at" and any(
                    for_source(r, n) and w["text"] == r["text"] and abs(w["start"] - float(r["at"])) < 0.02 for n, w in said):
                continue
            near = sorted((abs(w["start"] - float(r["at"])), w["text"], w["start"]) for n, w in said if for_source(r, n)
                          and bare_word(w["text"])[1].lower() == bare_word(r["text"])[1].lower())[:1]
            out.append(f"{name}[{k}] «{r['text']}» at {r['at']}: no such word there (the word as the transcript has it, within 0.02 s of "
                       f"its start{' after retime' if name == 'fix_at' else ''})" + (f"; the nearest is «{near[0][1]}» at {near[0][2]:g}" if near else ""))
    return out


def same_pass(a, b):
    """Two pieces of one source are parts of one run through it, so a word between them is shown once: they don't
    replay the same speech. A piece inside the other, or an overlap over REPLAY, replays it (a teaser shown again in
    its place, a restart): each keeps its own copy of the words. The order of the pieces in the list does not matter
    (T3: a question moved to the start lost nothing, but its last word, which the transcript stretched over the pause
    before the last piece, came up in both)."""
    if a["source"] != b["source"]:
        return False
    inside = (a["start"] >= b["start"] and a["end"] <= b["end"]) or (b["start"] >= a["start"] and b["end"] <= a["end"])
    return not inside and min(a["end"], b["end"]) - max(a["start"], b["start"]) <= REPLAY


HEARD = 0.15  # s: a word that starts (or ends) inside a piece and runs in it this long is heard there
EDGE_TOUCH = 0.05  # s: a word left out of the subtitles that a piece holds this much of is named (hidden_at_edges)


def owner(w, group):
    """The piece of one run that shows a word: the one holding most of it (a tie: the earlier in the list), when the
    word is heard in the cut: the pieces hold most of it or its center, or it starts inside a piece and runs on in it
    for HEARD (recognizers stretch a word's END over the pause after it: T7's "inache?" 50.52-51.96 is spoken by 51.06,
    where the piece ends), or, the mirror, it ends inside a piece after HEARD in it (its START stretched back over the
    pause before it: "So" 9.5-10.3 in a piece from 10.0, review). A word mostly outside goes nowhere: its sound is not
    in the cut (T7: "primere." 35.48-36.14, the tail of a removed line, touched a piece from 36.067 by 0.07 of its
    0.66 s and came up on frames 0-2); cut.py names such a word when a piece holds some of it (hidden_at_edges). A word
    that two pieces split between them (stretched over a pause the cut compressed) stays with the larger part. A word
    in none of them goes to the nearest piece within 0.05 s of the word's center, else nowhere (a word in a short
    removed gap is named by dropped_in_gaps)."""
    ov = [(min(w["end"], x["end"]) - max(w["start"], x["start"]), k) for k, x in group]
    best = max(o for o, _ in ov)
    if best > 0:
        d = w["end"] - w["start"]
        mid = (w["start"] + w["end"]) / 2
        held = sum(max(0.0, o) for o, _ in ov)
        enough = min(HEARD, 0.5 * d) - 1e-9
        starts = any(x["start"] <= w["start"] < x["end"] and o >= enough for (o, _), (_, x) in zip(ov, group))
        ends = any(x["start"] < w["end"] <= x["end"] and o >= enough for (o, _), (_, x) in zip(ov, group))
        if held >= 0.5 * d - 1e-9 or any(x["start"] <= mid <= x["end"] for _, x in group) or starts or ends:
            return min(k for o, k in ov if o == best)
        return None
    mid = (w["start"] + w["end"]) / 2
    d, k = min((max(x["start"] - mid, mid - x["end"], 0.0), k) for k, x in group)
    return k if d <= 0.05 else None


def speaker_in(w, r):
    """Who says the word in range r: a switch of the range's "speakers" holding the word's middle, else the range's
    "speaker", else the transcript's own label (None: no speaker known)."""
    mid = (w["start"] + w["end"]) / 2
    for a, b, who in r.get("speakers") or []:
        if a <= mid < b:
            return who
    return r.get("speaker") or speaker_of(w)


def punct_only(text):
    """A punctuation mark alone (faster-whisper returns a dash as a word): it is not a word of its own."""
    t = str(text).strip()
    return bool(t) and all(unicodedata.category(ch).startswith("P") for ch in t)


def timeline(c, words, said=None):
    """Words on the new timeline: each word once per run through its source (a replay shows it again), punctuation
    words joined to their word. said: a list that gets each caption word's transcript text, in caption order
    (mark_keep matches on it: two transcript words may share a start time)."""
    fps, segments, captions, offset = c["fps"], [], [], 0.0
    frames = 0
    for i, r in enumerate(c["ranges"]):
        sv = c["sources"][r["source"]]
        speed = sv["speed"]
        first, last = round(r["start"] * fps), round(r["end"] * fps)
        s, e = first / fps, last / fps
        n = round((last - first) / speed)
        d = n / fps
        segments.append({"i": i, "source": r["source"], "src_start": round(s, 3), "src_end": round(e, 3),
                         "out_start": round(offset, 3), "out_dur": round(d, 3), "speed": speed, "beat": r["beat"],
                         "_s": s, "_e": e, "_n": n, "_fps": fps})
        group = [(i, r)] + [(k, x) for k, x in enumerate(c["ranges"]) if k != i and same_pass(r, x)]
        mine, prefix, texts = [], "", []
        for w in words[r["source"]]:
            if owner(w, group) != i:
                continue
            w_from, w_to = min(max(w["start"], s), e), min(max(w["end"], s), e)
            text = str(fixed(w, c, r["source"]))
            if w_to - w_from <= 0 or not text.strip():  # "to": "" removes the word from the subtitles (T2: a stray "you")
                continue
            if punct_only(text):
                # T3: a dash the recognizer returned as a word got its own time, and "Typewriter" lit it up like a word
                t = text.strip()
                if unicodedata.category(t[0]) in ("Ps", "Pi"):  # an opening quote or bracket: with the next word
                    prefix += t
                elif mine:
                    mine[-1]["text"] += (" " if unicodedata.category(t[0]) == "Pd" else "") + t
                continue
            who = speaker_in(w, r)
            # a piece is a whole number of frames, so with a speed-up it can end a little before (e - s) / speed: the
            # last word then ran past its piece, over the next one's first word or the video's end (review 2026-12-19)
            t1 = min((w_to - s) / speed, d)
            t0 = min((w_from - s) / speed, max(0.0, t1 - 0.5 / fps))
            mine.append({"text": prefix + text, "src": round(w["start"], 3), "start": round(t0 + offset, 3),
                         "end": round(t1 + offset, 3), "seg": i, **({"speaker": who} if who else {})})
            texts.append(w["text"])
            prefix = ""
        captions += mine
        if said is not None:
            said += texts
        frames += n
        offset = frames / fps
    if not c["ranges"] and c.get("clock"):  # a no-speech reel: no sound, the timed text is the clock
        return [], [], c["clock"]["duration"]
    for before, w in zip(captions, captions[1:]):  # a script without spaces: the kit and the .srt write the two together
        if no_gap(before["text"], w["text"]):
            w["glue"] = True
    return segments, captions, offset


def mark_keep(c, said, captions):
    """cut.json "keep": the caption words of each marked phrase get one group id ("keep": "k1"), so the kit never splits
    the phrase between two subtitle blocks (finding 8 of an English test: "it was just admin admin" on two plates read
    as a joke in two beats). The first word is matched as fix_at matches it: its transcript text, its start (after
    retime) within 0.02 s, the entry's source if it names one; the group is that word and the next words-1 caption
    words (the words as the subtitles show them: a punctuation mark is part of its word, a word removed with fix_at
    -> "" is not counted). A phrase the cut shows twice (a teaser) is marked at each place: "k1", "k1-2". -> ([(id,
    text, out start, words)], [problem]): a mark that matches no word, runs past the last word or overlaps another.
    said: the transcript text of each caption word (timeline(..., said)), so a word is matched as itself, not by its
    time alone (Codex review: two transcript words with one start time overwrote each other)."""
    groups, problems = [], []
    for n, r in enumerate(c["keep"]):
        hits = [i for i, w in enumerate(captions)
                if for_source(r, c["ranges"][w["seg"]]["source"]) and abs(w["src"] - r["at"]) < 0.02
                and said[i] == r["text"]]
        label = f"keep[{n}] «{r['text']}» at {r['at']}"
        if not hits:
            problems.append(f"{label}: no such word in the subtitles of the cut (the word as the transcript has it, its "
                            f"start after retime; a word outside every range or removed with fix_at is not there)")
        for m, i in enumerate(hits):
            wlist = captions[i:i + r["words"]]
            gid = f"k{n + 1}" + (f"-{m + 1}" if m else "")
            if len(wlist) < r["words"]:
                problems.append(f"{label}: only {len(wlist)} of {r['words']} words left after it in the cut: {gid} keeps those")
            other = next((w["keep"] for w in wlist if w.get("keep")), None)
            if other:
                problems.append(f"{label}: overlaps the phrase {other}: not marked")
                continue
            if len(wlist) < 2:
                continue
            for w in wlist:
                w["keep"] = gid
            groups.append((gid, said_text(wlist), wlist[0]["start"], len(wlist)))
    return groups, problems


def speakers_of(captions):
    """The speaker labels of the caption words, sorted: the kit colors them in this order."""
    return sorted({w["speaker"] for w in captions if w.get("speaker")})


def dropped_in_gaps(c, words, captions):
    """Transcript words in no range that sit mostly (half their length or more) inside a short gap (<= GAP_MAX)
    removed between two pieces of one run through a source -> [(word, source, word start, word end, gap start,
    gap end)]. Such a gap is a pause the speech mask compressed: a quiet syllable below its threshold reads as a pause
    there, and the cut drops it from the sound and the subtitles without a word (T4). A word removed on purpose
    ("to": "") and a punctuation mark are not named; a line dropped on purpose leaves a longer gap."""
    shown = {(c["ranges"][w["seg"]]["source"], w["src"]) for w in captions}
    out = []
    for src, wlist in words.items():
        rs = sorted((r for r in c["ranges"] if r["source"] == src), key=lambda r: (r["start"], r["end"]))
        # a replay (a teaser shown again in its place) lies inside another piece: it is no edge of a removed gap (review:
        # a teaser at 3-4 s inside 0-10 s split the pair 0-10 / 10.5-20, and the quiet syllable at 10.1 went unnamed)
        rs = [r for k, r in enumerate(rs) if not any(x["start"] <= r["start"] and r["end"] <= x["end"]
                                                      and (j < k or (x["start"], x["end"]) != (r["start"], r["end"]))
                                                      for j, x in enumerate(rs) if j != k)]
        gaps = [(a["end"], b["start"]) for a, b in zip(rs, rs[1:])
                if 0 < b["start"] - a["end"] <= GAP_MAX and same_pass(a, b)
                and not any(x["start"] < b["start"] and x["end"] > a["end"] for x in rs if x is not a and x is not b)]
        for w in wlist:
            if (src, round(w["start"], 3)) in shown or punct_only(w["text"]) or not str(fixed(w, c, src)).strip():
                continue
            d = max(w["end"] - w["start"], 1e-3)
            for g0, g1 in gaps:
                if min(w["end"], g1) - max(w["start"], g0) >= 0.5 * d:
                    out.append((str(w["text"]), src, w["start"], w["end"], g0, g1))
                    break
    return out


def estimated_words(c, words, captions):
    """Words shown in the subtitles whose time the transcript only estimates ("est": true: the online add-on's cloud
    transcript heard them and the local recognizer did not, so no timing came with them) -> [(word, source, start)].
    The cloud model may also have heard a word that is not said (1094: "Prichyom" 33.12 and a one-letter "k" 1.46)."""
    shown = {(c["ranges"][w["seg"]]["source"], w["src"]) for w in captions}
    return [(str(w["text"]), src, w["start"]) for src, wlist in words.items() for w in wlist
            if w.get("est") and (src, round(w["start"], 3)) in shown]


def repeats_at_joins(c, captions):
    """An identical run of JOIN_REPEAT words or more (two of them significant, as structure.py compares takes) in the
    subtitles of two adjacent pieces -> [(range index of the first piece, the words, its source second, the second
    piece's source second)]: a whole take left in next to its repeat, which the video shows as "it jumps back"
    (SKILL.md step 6 asked for this check by eye). Not a replay: a piece that shows the same seconds of its source
    again (a teaser in its place, not same_pass) repeats on purpose."""
    by = {}
    for w in captions:
        by.setdefault(w["seg"], []).extend((t, w["src"]) for t in take_words(w["text"]))
    rs, out = c["ranges"], []
    for k in range(len(rs) - 1):
        a, b = by.get(k, []), by.get(k + 1, [])
        if rs[k]["source"] == rs[k + 1]["source"] and not same_pass(rs[k], rs[k + 1]):
            continue
        best = None
        for i in range(len(a)):
            for j in range(len(b)):
                n = 0
                while i + n < len(a) and j + n < len(b) and a[i + n][0] == b[j + n][0]:
                    n += 1
                if (words_in(t for t, _ in a[i:i + n]) >= JOIN_REPEAT
                        and words_in(t for t, _ in a[i:i + n] if significant(t)) >= 2
                        and (best is None or n > best[0])):
                    best = (n, i, j)
        if best:
            n, i, j = best
            out.append((k, said_text({"text": t} for t, _ in a[i:i + n]), a[i][1], b[j][1]))
    return out


def hidden_at_edges(c, words, captions, skip=()):
    """Transcript words that a piece holds a part of (>= EDGE_TOUCH) but the subtitles leave out: owner() found them
    mostly outside the cut. Right for the tail of a removed line; wrong for a word heard inside whose time the
    recognizer stretched past the edge (a short last word, 0.10 s inside, its end stretched 0.8 s over the pause).
    Times alone cannot tell the two apart, so each is named, never dropped without a word. -> [(word, source, start,
    end, range index, seconds inside)]; skip: (source, start) already named by dropped_in_gaps."""
    shown = {(c["ranges"][w["seg"]]["source"], w["src"]) for w in captions}
    out = []
    for src, wlist in words.items():
        rs = [(k, r) for k, r in enumerate(c["ranges"]) if r["source"] == src]
        for w in wlist:
            key = (src, round(w["start"], 3))
            if key in shown or key in skip or punct_only(w["text"]) or not str(fixed(w, c, src)).strip():
                continue
            o, k = max(((min(w["end"], r["end"]) - max(w["start"], r["start"]), k) for k, r in rs), default=(0.0, None))
            if o >= EDGE_TOUCH:
                out.append((str(w["text"]), src, w["start"], w["end"], k, o))
    return out


def encode_segment(c, g, out):
    from cut_voice import SOUND_START
    sv = c["sources"][g["source"]]
    s, e, n, speed = g["_s"], g["_e"], g["_n"], sv["speed"]
    d = n / c["fps"]
    inputs = ["-ss", f"{s:.15g}", "-t", f"{e - s + 0.2:.15g}", "-i", sv["path"], *lut_inputs(sv.get("look") or c)]
    if sv["info"].get("has_audio"):
        a_in = f"[0:a]{SOUND_START},aformat=sample_rates=48000:channel_layouts=stereo," + (f"atempo={speed}," if speed != 1.0 else "")
    else:
        k = 2 if (sv.get("look") or c)["lut"] else 1
        inputs += ["-f", "lavfi", "-t", f"{d + 0.1:.4f}", "-i", "anullsrc=r=48000:cl=stereo"]
        a_in = f"[{k}:a]"
        warn(f"{g['source']}: the source has no audio; segment {g['i']} gets silence")
    lead, video = still_before(sv["path"], sv["info"], s, speed / c["fps"]), "[0:v]"
    if lead:  # the picture is read from an earlier second by an input of its own: the sound keeps its seek
        video = f"[{inputs.count('-i')}:v]"
        inputs += ["-ss", f"{s - lead:.6f}", "-t", f"{lead + e - s + 0.2:.6f}", "-i", sv["path"]]
    fade = min(FADE, d / 4)
    audio = a_in + f"apad,atrim=0:{d:.15g},afade=t=in:st=0:d={fade:.15g},afade=t=out:st={d - fade:.15g}:d={fade:.15g}[a]"
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", video_graph(c, sv, speed, lead=lead, video=video, hold=stands(sv, e)) + ";" + audio,
         "-map", "[v]", "-map", "[a]", "-frames:v", str(n), "-t", f"{d:.15g}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", out])


def join(e, parts, segments, level=True, out=None, words=()):
    """Video and audio joined separately (see the module docstring), then muxed into out (default final.mp4). With level,
    the joined audio is leveled first (level.py; words: the subtitle words, for who speaks); returns its report (None without
    leveling or when it could not run)."""
    clips = e / "clips"
    lst = clips / "list.txt"
    shown = one_mark(parts) if len({g["source"] for g in segments}) > 1 else parts  # one camera: one format already
    lst.write_text("".join(f"file '{p.name}'\n" for p in shown), encoding="utf-8")
    vtmp, atmp = clips / "video_only.mp4", clips / "audio_only.m4a"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-map", "0:v", "-c", "copy", vtmp])
    from cut_voice import join_audio  # in batches: ~190 segments in one run passed the Windows command-line limit
    join_audio(clips, parts, [g["_n"] / g["_fps"] for g in segments], atmp, ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"])
    report, audio = None, atmp
    if level:
        alev = clips / "audio_level.m4a"
        try:
            report = level_audio(atmp, alev, takes(segments, words))
            audio = alev
        except RuntimeError as x:
            warn(f"speech leveling skipped: {x}")
    run(["ffmpeg", "-v", "error", "-y", "-i", vtmp, "-i", audio, "-map", "0:v", "-map", "1:a", "-c", "copy",
         "-movflags", "+faststart", out or e / "final.mp4"])
    return report


def accept(c, e, built, frames):
    """The new rough cut is checked and the extracts made before anything of the one before is replaced (the caller's
    publish). It was written straight into final.mp4: a failed extract or check left the new picture with the old words,
    or a broken file with new ones (2026-12-19). -> captions.json's "media"."""
    problems = check_final(built, c["fps"], frames)
    if problems:
        print("final.mp4 check FAILED: " + "; ".join(problems) + f". The new file is {built}; the rough cut before it is untouched")
        sys.exit(1)
    extract(c, e)
    return {**media_of(built), "file": "final.mp4", "sources": {n: file_mark(sv["path"]) for n, sv in c["sources"].items()}}


def check_final(f, fps, expected_frames=None):
    """Check finite stream timing and the planned frame count and duration."""
    r = run(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
             "stream=codec_type,start_time,duration,nb_read_frames", "-of", "json", f], check=False)
    try:
        streams = {s["codec_type"]: s for s in json.loads(r.stdout or "{}").get("streams", [])}
    except ValueError:
        streams = {}
    v, a = streams.get("video") or {}, streams.get("audio") or {}
    problems = []
    for name, s in (("video", v), ("audio", a)):
        if not s:
            problems.append(f"no {name} stream")
        else:
            try:
                start, duration = float(s["start_time"]), float(s["duration"])
                if not math.isfinite(start) or not math.isfinite(duration) or duration <= 0:
                    raise ValueError()
            except (KeyError, TypeError, ValueError):
                problems.append(f"{name} has invalid timing")
                continue
            if abs(start) > 0.001:
                problems.append(f"{name} starts at {start} s, not 0")
            if expected_frames is not None and abs(duration - expected_frames / fps) > 1 / fps:
                problems.append(f"{name} duration differs from plan")
    if not problems and v and a and abs(float(v["duration"]) - float(a["duration"])) > 1.0 / fps:
        problems.append(f"video {v.get('duration')} s and audio {a.get('duration')} s differ")
    if expected_frames is not None and v and str(v.get("nb_read_frames")) != str(expected_frames):
        problems.append(f"video frames {v.get('nb_read_frames')} differ from plan {expected_frames}")
    return problems


def extract(c, e):
    """The cutaways of cut.json -> edit/<id>/<name>.mp4, in their places only when all of them are made: a build that stopped on the second
    left the first one new beside the old cut (review 2027-01-02)."""
    done = []
    for name, x in c["extract"].items():
        src = x.get("source") or (next(iter(c["sources"])) if len(c["sources"]) == 1 else None)
        if src not in c["sources"]:
            warn(f"extract {name}: source {x.get('source')!r} is not in sources: skipped")
            continue
        sv = c["sources"][src]
        s, t = float(x["start"]), float(x["end"])
        out = extract_path(e, name)
        new = out.with_name(f"{out.stem}.new{out.suffix}")
        lead = still_before(sv["path"], sv["info"], s, 1 / c["fps"])
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{s - lead:.4f}", "-t", f"{lead + t - s:.4f}", "-i", sv["path"],
             *lut_inputs(sv.get("look") or c), "-filter_complex", video_graph(c, sv, 1.0, lead=lead, hold=stands(sv, t)), "-map", "[v]", "-an",
             "-frames:v", str(round((t - s) * c["fps"])),
             "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-movflags", "+faststart", new])
        done.append((new, out, f"extract: {out.name} ({t - s:.2f} s from {src})"))
    for new, out, told in done:
        put_in_place(new, out)
        print(told)


def auto_balance(e, speed=None):
    """The white balance is measured before the build (balance.py --write), so one cut.py run gives the graded rough cut
    (review 2026-10-17: cut.py, balance.py --write, cut.py built it twice). balance.py records in cut.json -> balance
    which look (LUT, its strength, grade, the rest of the correction) it measured, whatever the outcome; cut.py
    measures again only when that look changed (a LUT added after the first draft), so a neutral or refused result is
    not measured on every build (review 2026-10-18). A --ref measurement is never redone by itself: a changed look only
    says so. A balance gain with no record (by hand, or before 1.14) is kept. "balance": false turns it off."""
    import subprocess
    from balance import frames_key, inputs_key, inputs_same, is_gain_mixer, look_key
    raw = load_json(e / "cut.json", {}) or {}
    mark = raw.get("balance")
    look = raw.get("look") if isinstance(raw.get("look"), dict) else {}
    if mark is False:
        return
    if isinstance(mark, dict):
        srcs, rngs = frames_key(raw)
        same = (mark.get("look") == look_key(look) and mark.get("sources") == srcs
                and inputs_same(mark, look, inputs_key(raw, e, project_root(), speed)))
        if mark.get("mode") == "ref":  # a reference object at a source second: the kept ranges do not matter
            if not same:
                warn("the look, the sources or the scale changed since the --ref white balance: measure it again, "
                     "balance.py edit/<id> --ref ... --write")
            return
        if same and mark.get("ranges") == rngs:  # review 2026-10-18: a new source or other ranges are other frames
            return
    elif any(is_gain_mixer(f) for f in split_filters(look.get("correct") or "")):
        return
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("balance.py")), str(e), "--write",
                        *(["--speed", str(speed)] if speed else [])],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lines = [x for x in r.stdout.splitlines() if x.strip()]
    print("white balance (balance.py, before the build; \"balance\": false in cut.json turns it off):")
    for x in lines[-8:]:
        print("  " + x)
    if r.returncode:
        warn("balance.py failed: the rough cut is built without a balance fix; run balance.py by hand to see why")


def main():
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edit", help="the video folder, edit/<id>")
    ap.add_argument("--speed", type=float, help="speed-up for every source (overrides cut.json)")
    ap.add_argument("--dry-run", action="store_true", help="only print the segments, lengths and words; encode nothing")
    ap.add_argument("--no-level", action="store_true", help="no speech leveling (same as cut.json \"level\": false)")
    ap.add_argument("--no-balance", action="store_true",
                    help="no automatic white balance before the build (same as cut.json \"balance\": false)")
    ap.add_argument("--force", action="store_true", help="a narration (sound-only sources): rebuild voice.wav even when "
                                                         "nothing changed")
    a = ap.parse_args()
    project = project_root()
    e = edit_dir(a.edit, project)
    if a.dry_run:
        return rough_cut(a, project, e)
    # two builds of one video share the files of clips/: one laid the other's pieces into its own cut, of the same length, and
    # no check saw it (review 2026-12-23)
    with locked(e / "clips"):
        rough_cut(a, project, e)


def rough_cut(a, project, e):
    """The segments, words and warnings; without --dry-run the build too."""
    own = has_own_picture(e)
    if not own and not a.dry_run and not a.no_balance and not sound_only(e, project):
        auto_balance(e, a.speed)  # the picture is the sound's ranges: balance.py reads them from cut.json itself
    c = load_cut(e, project, a.speed)
    words = load_words(c)
    said = []
    segments, captions, total = timeline(c, words, said)
    shots, video_total = None, total
    if c["own_picture"]:  # load -> resolve -> balance -> encode (references/no-speaker.md)
        import cut_picture
        try:
            shots, video_total = cut_picture.resolve(c, segments, captions, total)
        except cut_picture.PictureError as x:
            sys.exit(f"cut.json: {x}")
        if own and not a.dry_run and not a.no_balance and not sound_only(e, project):
            auto_balance(e, a.speed)  # it measures the frames of these picture shots (balance.py resolves them the same way)
            reload_looks(c, e, project)
            shots, video_total = cut_picture.resolve(c, segments, captions, total)
    keeps, keep_problems = mark_keep(c, said, captions)
    for g in segments:
        nw = sum(1 for w in captions if w["seg"] == g["i"])
        print(f"  {g['i']:>2} {g['source']:<8} {g['src_start']:>8.3f}-{g['src_end']:<8.3f} x{g['speed']:<5} "
              f"-> {g['out_start']:>7.3f} +{g['out_dur']:.3f} s  {nw:>3} words  {g['beat']}")
    nall = sum(len(v) for v in words.values())
    count = {x: sum(1 for w in captions if w.get("speaker") == x) for x in speakers_of(captions)}
    print(f"segments {len(segments)}, words {len(captions)} of {nall}, total {round(total, 3)} s"
          + ("; words per speaker: " + ", ".join(f"{x} {n}" for x, n in count.items()) if count else ""))
    gap_words = dropped_in_gaps(c, words, captions)
    for text, src, w_from, w_to, g0, g1 in gap_words:
        warn(f"the word \"{text}\" ({src} {w_from:.2f}-{w_to:.2f}) falls in the {g0:.2f}-{g1:.2f} gap the cut removes between two "
             f"ranges: it is in neither, so the cut drops it from the sound and the subtitles. A quiet syllable below the "
             f"speech threshold is cut as a pause: check by ear; lower speech_mask.py --thr or extend the range over it")
    for text, src, w_from, w_to, k, o in hidden_at_edges(c, words, captions, {(s, round(x, 3)) for _, s, x, _, _, _ in gap_words}):
        warn(f"the word \"{text}\" ({src} {w_from:.2f}-{w_to:.2f}) is {o:.2f} s inside range {k} but mostly outside it: left out of "
             f"the subtitles. Right for the tail of a removed line; if it is heard in the cut (the recognizer stretched its "
             f"time past the edge), give its real times in cut.json \"retime\"")
    for text, src, w_from in estimated_words(c, words, captions):
        warn(f"the word «{text}» ({src} {w_from:.2f}) was heard only by the cloud transcript and its time is "
             f"estimated: listen; remove it with fix_at -> \"\" if it is not said "
             f"({json.dumps({'text': text, 'at': round(w_from, 2), 'to': ''}, ensure_ascii=False)})")
    for gid, text, at, n in keeps:
        print(f"  keep {gid}: «{text}» ({n} words at {at:.2f} s): one subtitle block, never split")
        if len(text) > KEEP_CHARS:
            warn(f"keep {gid} is {len(text)} characters: two subtitle lines may not hold it (Plate and Accent fit about "
                 f"{KEEP_CHARS // 2} per line); then the kit splits it as usual. Mark a shorter phrase")
    for x in missed_fixes(c, words) + keep_problems:
        warn(f"cut.json {x}")
    for k, text, ta, tb in repeats_at_joins(c, captions):
        warn(f"ranges {k} and {k + 1} both say «{text}» ({c['ranges'][k]['source']} {ta:.2f} and "
             f"{c['ranges'][k + 1]['source']} {tb:.2f}): an identical run of {JOIN_REPEAT}+ words at adjacent pieces, a "
             f"whole missed take? Keep one take (SKILL.md step 3); a repeat said on purpose stays")
    if c["audio_only"]:
        import cut_voice
        cut_voice.background_warnings(c)
    if shots is not None:
        print(cut_picture.describe(shots, c))
        for g in shots:
            for m in g.get("_warnings") or []:
                warn(f"picture shot {g['i']} ({g['source']}): {m}")
        from pic_track import slideshow_issues
        for m in slideshow_issues(cut_picture.public(shots)):
            warn(m)
        slow = [g for g in shots if g["kind"] == "video" and not g.get("_copy") and g["speed"] < SLOW_MIN - 1e-9]
        if slow:  # frames are repeated, not interpolated: under x0.75 the motion stutters (references/no-speaker.md)
            warn(f"picture shot(s) {', '.join(str(g['i']) for g in slow)} slowed below x{SLOW_MIN:g}: the frames repeat "
                 f"and the motion stutters; x0.8 is the usual calm slow-down")
        if round(video_total * c["fps"]) > round(total * c["fps"]):
            print(f"  the picture runs {video_total - total:.3f} s past the sound: silence to {video_total:.3f} s")
        bare = [g for g in shots if g["kind"] == "fill" and g.get("_copy")]
        if bare:
            warn(f"{len(bare)} stretch(es) of a sound-only recording have no picture block ("
                 + ", ".join(f"{g['out_start']:.2f}-{g['out_start'] + g['out_dur']:.2f} s" for g in bare)
                 + "): the picture there is the style's background; draw full scenes over it or add a picture block")
    if a.dry_run:
        return
    if shots is not None:  # a picture of its own over the sound: cut_picture.py
        return build_own_picture(c, e, segments, captions, shots, total, video_total, c["level"] and not a.no_level)
    if c["audio_only"]:  # a narration with no picture: edit/<id>/voice.wav instead of final.mp4 (cut_voice.py)
        sp = speakers_of(captions)
        return cut_voice.build(c, e, segments, captions, total, {**({"speakers": sp} if sp else {}), **spoken_in(c)}, a.speed,
                               c["level"] and not a.no_level, a.force)
    clips = e / "clips"
    clips.mkdir(exist_ok=True)
    parts = []
    for g in segments:
        out = clips / f"seg_{g['i']:02d}.mp4"
        encode_segment(c, g, out)
        parts.append(out)
    built = clips / "final_new.mp4"
    leveling = join(e, parts, segments, c["level"] and not a.no_level, built, captions)
    if leveling:
        print(describe_level(leveling))
    media = accept(c, e, built, sum(g["_n"] for g in segments))
    for g in segments:
        for k in ("_s", "_e", "_n", "_fps"):
            g.pop(k)
    # the picture track (pic_track.py): the sound segments stay the sound; while no picture of its own is put over the
    # sound, the picture shots are a copy of them and the rough cut has no picture_id
    shots = copy_shots(segments)
    speeds = {n: sv["speed"] for n, sv in c["sources"].items()}
    look = ", ".join(filter(None, [c["correct"], f"haldclut {Path(c['lut']).name} {round(c['lut_mix'] * 100)}%" if c["lut"] else "",
                                   c["grade"]]))
    edl = {"version": 1, "sources": {n: str(sv["path"]) for n, sv in c["sources"].items()},
           "speed": c["speed"], "speeds": speeds, "grade": look or "none",
           "ranges": [{"source": g["source"], "start": g["src_start"], "end": g["src_end"],
                       "speed": g["speed"], "beat": g["beat"]} for g in segments],
           "shots": shots, "total_duration_s": round(total, 3)}
    cap = {"duration": round(total, 3), "segments": segments, "shots": shots, "words": captions, **spoken_in(c),
           **({"speakers": speakers_of(captions)} if speakers_of(captions) else {}),
           **({"leveling": leveling} if leveling else {}), "media": media}
    publish([(e / "edl.json", edl), (e / "captions.json", cap)], built, e / "final.mp4")
    print(f"final.mp4 ready: {round(total, 3)} s; captions.json, edl.json written. Next: python scripts/speech_mask.py --edl "
          f"{(e / 'edl.json').as_posix()}")


def has_own_picture(e):
    """cut.json has a picture block (the raw file, before load_cut: the old order of the build is kept without one)."""
    cut = load_json(e / "cut.json")
    return isinstance(cut, dict) and bool(cut.get("picture"))


def build_own_picture(c, e, segments, captions, shots, total, video_total, level):
    """final.mp4 with a picture of its own (cut_picture.build), captions.json and edl.json: the sound records as for a
    rough cut, the picture track in "shots", its fingerprint in captions.json -> picture_id, the picture-only files in
    edl.json -> picture_sources (speech_mask.py --edl opens only the sound)."""
    import cut_picture
    from pic_track import picture_id
    built = e / "clips" / "final_new.mp4"
    leveling, frames = cut_picture.build(c, e, segments, shots, video_total, level, built, captions)
    if leveling:
        print(describe_level(leveling))
    media = accept(c, e, built, frames)
    for g in segments:
        for k in ("_s", "_e", "_n", "_fps"):
            g.pop(k)
    pic = cut_picture.public(shots)
    only = set(cut_picture.picture_sources(c))
    speeds = {n: sv["speed"] for n, sv in c["sources"].items() if n not in only}
    look = ", ".join(filter(None, [c["correct"], f"haldclut {Path(c['lut']).name} {round(c['lut_mix'] * 100)}%" if c["lut"] else "",
                                   c["grade"]]))
    edl = {"version": 1, "sources": {n: str(sv["path"]) for n, sv in c["sources"].items() if n not in only},
           "picture_sources": {n: str(c["sources"][n]["path"]) for n in c["sources"] if n in only},
           "speed": c["speed"], "speeds": speeds, "grade": look or "none",
           "ranges": [{"source": g["source"], "start": g["src_start"], "end": g["src_end"],
                       "speed": g["speed"], "beat": g["beat"]} for g in segments],
           "shots": pic, "total_duration_s": round(video_total, 3)}
    cap = {"duration": round(video_total, 3), "segments": segments, "shots": pic, "words": captions, **spoken_in(c),
           **({"clock_id": c["clock"]["id"]} if c.get("clock") else {}),  # the text timing the picture was cut on
           **({"speakers": speakers_of(captions)} if speakers_of(captions) else {}),
           **({"leveling": leveling} if leveling else {}), "media": media}
    pid = picture_id(cap)
    publish([(e / "edl.json", edl), (e / "captions.json", {**cap, **({"picture_id": pid} if pid else {})})], built, e / "final.mp4")
    if not segments:  # a no-speech reel: nothing spoken to check at the edges
        print(f"final.mp4 ready: {round(video_total, 3)} s ({len(pic)} picture shots, no speech: the text is the clock); "
              f"captions.json (no words), edl.json written. Next: python scripts/visual_plan.py init edit/{e.name} "
              f"--no-speech")
        return
    print(f"final.mp4 ready: {round(video_total, 3)} s ({len(pic)} picture shots over {round(total, 3)} s of sound); "
          f"captions.json, edl.json written. Next: python scripts/speech_mask.py --edl {(e / 'edl.json').as_posix()}")


if __name__ == "__main__":
    main()
