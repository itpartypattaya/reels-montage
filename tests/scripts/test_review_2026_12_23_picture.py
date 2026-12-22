"""The 2026-12-23 review, the picture side: HDR phone video, screen recordings with a variable frame rate, an insert whose
footage came later. Each test is what the person needs, on the case that went wrong."""
import json
import subprocess

import pytest

from conftest import HAS_FFMPEG, ffmpeg, make_video, needs_ffmpeg, probe_streams, run_script, write_json
from test_plan import captions

ZSCALE = HAS_FFMPEG and " zscale " in subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
needs_zscale = pytest.mark.skipif(not ZSCALE, reason="this ffmpeg has no zscale")
HDR = {"hlg": "arib-std-b67", "pq": "smpte2084"}
PATCHES = ("cb8b61", "efefef", "cd2f1d")  # skin, white, red


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


def phone(path, kind="sdr", rate=30):
    """The same scene (skin, white, red) as a phone writes it: SDR, or HDR (10 bits, bt2020, white at 203 nits)."""
    w, h, dur = 90, 480, 1.4
    scene = "".join(f"color=c=0x{c}:s={w}x{h}:r={rate}:d={dur}[{k}];" for k, c in enumerate(PATCHES)) + "[0][1][2]hstack=3,format=gbrp,"
    tail = ("scale=out_range=tv:out_color_matrix=bt709,format=yuv420p,setparams=range=tv:colorspace=bt709:color_primaries=bt709:"
            "color_trc=bt709" if kind == "sdr" else
            "setparams=colorspace=gbr:color_primaries=bt709:color_trc=bt709:range=pc,format=gbrpf32le,zscale=t=linear:npl=203,"
            f"zscale=p=bt2020:t={HDR[kind]}:m=2020_ncl:r=tv:npl=203,format=yuv420p10le")
    ffmpeg("-filter_complex", scene + tail + "[v]", "-map", "[v]", "-c:v", "libx264", "-crf", "4", path)
    return path


def colors(f, t=0.2, y=None):
    """The middle of each patch (at height y, else the middle) as a player shows it by the file's own marks. Single pixels of the
    whole frame: ffmpeg before 7 shifts the colors of a frame shrunk to a few pixels (red 191 for 204), whatever is in it."""
    v = probe_streams(f)["video"]
    w, h = v["width"], v["height"]
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(f), "-frames:v", "1", "-vf", "format=rgb24",
                        "-f", "rawvideo", "-"], capture_output=True, check=True)
    row = (h // 2 if y is None else y) * w
    return [tuple(r.stdout[(row + w * (2 * k + 1) // 6) * 3:][:3]) for k in range(3)]


def marks(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=color_space,color_primaries,color_transfer", "-of", "json", str(f)], capture_output=True, text=True)
    return set(json.loads(r.stdout)["streams"][0].values())


def alike(got, want):
    """The same colors for the eye: the hue (each channel against the largest one) and, more loosely, the lightness."""
    for g, w in zip(got, want):
        assert all(abs(a / max(g) - b / max(w)) < 0.06 for a, b in zip(g, w)) and abs(max(g) - max(w)) < 25, (got, want)


def simple_cut(project, name, ranges=((0.2, 1.0),), **more):
    e = project / "edit" / "h1"
    write_json(e / "cut.json", {"fps": 30, "scale": "none", "level": False, "balance": False, "sources": {"a": {"file": name}},
                                "ranges": [{"source": "a", "start": s, "end": t} for s, t in ranges], **more})
    return e


# --- an HDR phone video -------------------------------------------------------------------------------------------------

@needs_ffmpeg
@needs_zscale
@pytest.mark.parametrize("kind", ["hlg", "pq"])
def test_an_hdr_phone_video_keeps_its_colors_in_the_rough_cut(project, kind):
    # the skin came out pale and the red orange, with exit code 0; the marks are bt709 or Remotion converts it once more
    want = colors(phone(project / "sdr.mp4"))
    phone(project / "a.mp4", kind)
    e = simple_cut(project, "a.mp4", extract={"detail": {"source": "a", "start": 0.3, "end": 0.8}})
    run_script("cut.py", "edit/h1", cwd=project)
    for f in (e / "final.mp4", e / "detail.mp4"):
        alike(colors(f), want)
        assert marks(f) == {"bt709"}, f


@needs_ffmpeg
@needs_zscale
def test_a_brand_lut_works_on_the_converted_colors(project):
    # a LUT that changes nothing, at full and at partial strength, and a correction before it: the colors of the SDR video
    ffmpeg("-f", "lavfi", "-i", "haldclutsrc=6", "-frames:v", "1", project / "same.png")
    want = colors(phone(project / "sdr.mp4"))
    phone(project / "a.mp4", "hlg")
    for mix in (1.0, 0.6):
        e = simple_cut(project, "a.mp4", look={"correct": "eq=contrast=1.0", "lut": "same.png", "lut_mix": mix})
        run_script("cut.py", "edit/h1", cwd=project)
        alike(colors(e / "final.mp4"), want)
        assert marks(e / "final.mp4") == {"bt709"}


@needs_ffmpeg
@needs_zscale
@pytest.mark.parametrize("fit", ["cover", "contain"])
def test_an_hdr_cutaway_keeps_its_colors(project, fit):
    import footage
    ffmpeg("-f", "lavfi", "-i", "haldclutsrc=6", "-frames:v", "1", project / "same.png")
    lut = str(project / "same.png")
    sdr, hdr = phone(project / "sdr.mp4"), phone(project / "a.mp4", "hlg")
    look = {"correct": "", "grade": "", "lut": lut, "lut_mix": 0.6}
    footage.prepare(sdr, project / "want.mp4", 0.3, 0.2, fit)
    want = colors(project / "want.mp4", 0.1)
    for n, kw in enumerate(({}, {"lut": lut}, {"look": look}, {"grade": "eq=contrast=1.0"},
                            {"look": look, "strict": True, "move": "none"}, {"strict": True, "move": "none"})):
        out = project / f"o{n}.mp4"
        footage.prepare(hdr, out, 0.3, 0.2, fit, **kw)
        alike(colors(out, 0.1), want)
        assert marks(out) == {"bt709"}, kw


@needs_ffmpeg
@needs_zscale
def test_an_hdr_photo_keeps_its_colors(project):
    # an HDR screenshot or a camera's PQ picture (an odd size too), as an insert and as a shot of the picture block
    import balance
    import footage
    for name, kind, fmt in (("a", "pq", "rgb48be"), ("s", "sdr", "rgb24")):
        ffmpeg("-i", phone(project / f"{name}.mp4", kind), "-frames:v", "1", "-vf", f"crop=269:479:0:0:exact=1,format={fmt}", project / f"{name}.png")
    assert "smpte2084" in marks(project / "a.png")  # the fixture is what it has to be
    for kw in ({}, {"fit": "contain"}, {"strict": True, "move": "none"}, {"strict": True, "move": "none", "roi": [0.1, 0.1, 0.9, 0.9]}):
        for name in "as":
            footage.prepare(project / f"{name}.png", project / f"{name}-shot.mp4", 0.2, **kw)
        alike(colors(project / "a-shot.mp4", 0), colors(project / "s-shot.mp4", 0))
    sv = {"path": project / "a.png", "info": footage.probe(project / "a.png"), "scale": "", "size": (269, 479)}
    alike(colors(balance.make_still({"sources": {"a": sv}}, [("a", 0.0)], project), 0), colors(project / "s.png", 0))


@needs_ffmpeg
@needs_zscale
@pytest.mark.parametrize("before", ["1.46", "1.40"])
def test_a_balance_measured_on_the_raw_hdr_colors_is_measured_again(project, before):
    # an open project after the update: the gains found on the pale HDR values would tint the converted picture
    want = colors(phone(project / "sdr.mp4"))
    phone(project / "a.mp4", "hlg")
    e = simple_cut(project, "a.mp4")
    write_json(e / "cut.json", {**read(e / "cut.json"), "balance": None})
    run_script("cut.py", "edit/h1", cwd=project)
    cut = read(e / "cut.json")
    old = "colorchannelmixer=rr=0.7:gg=1.0:bb=1.4"
    cut["look"] = {**(cut.get("look") or {}), "correct": old}
    inputs = json.loads(cut["balance"].pop("inputs"))
    inputs.pop("hdr", None)
    if before == "1.46":  # its record knew nothing of HDR; before 1.41 there was no such record
        cut["balance"]["inputs"] = json.dumps(inputs, sort_keys=True, ensure_ascii=False)
    write_json(e / "cut.json", cut)
    run_script("cut.py", "edit/h1", cwd=project)
    assert old not in (read(e / "cut.json").get("look") or {}).get("correct", "")
    alike(colors(e / "final.mp4"), want)
    again = run_script("cut.py", "edit/h1", cwd=project)
    assert "white balance (balance.py" not in again.stdout  # once, not on every build


@needs_ffmpeg
@needs_zscale
def test_the_white_balance_is_measured_on_the_converted_colors(project, tmp_path):
    # the frames balance.py measures, its reference patches and the still a person picks a patch on
    import balance
    from cut import load_cut
    phone(project / "sdr.mp4"), phone(project / "hdr.mp4", "hlg")
    e = project / "edit" / "h1"
    write_json(e / "cut.json", {"fps": 30, "scale": "none", "sources": {"s": {"file": "sdr.mp4"}, "h": {"file": "hdr.mp4"}},
                                "ranges": [{"source": "s", "start": 0, "end": 1}, {"source": "h", "start": 0, "end": 1}]})
    c, got = load_cut(e, project), {}
    for s in ("s", "h"):
        d = tmp_path / s
        d.mkdir()
        patches = balance.make_patches(c, [{"source": s, "t": 0.5, "box": (90 * k, 100, 90, 200)} for k in range(3)], d)[0]
        got[s] = [colors(f, 0) for f in (balance.make_still(c, [(s, 0.5)], d), patches, balance.write_still(c, f"{s}:0.5", d)[0])]
    for g, w in zip(got["h"], got["s"]):
        alike(g, w)


@needs_ffmpeg
def test_an_ffmpeg_that_cannot_convert_hdr_says_so(project, monkeypatch, capsys):
    # it still builds: the HDR marks stay with the HDR pixels, so Remotion converts them; the person learns what to do
    import cut
    if not ZSCALE:
        pytest.skip("the fixture needs zscale")
    clip, real = phone(project / "IMG_1.mp4", "hlg"), cut.run

    def no_zimg(args, **kw):
        r = real(args, **kw)
        if "-filters" in args:
            r.stdout = "\n".join(x for x in r.stdout.splitlines() if " zscale " not in x)
        return r
    monkeypatch.setattr(cut, "run", no_zimg)
    cut.has_zscale.cache_clear()
    monkeypatch.setattr(cut, "_said", set())
    e = simple_cut(project, "IMG_1.mp4", ranges=((0.2, 0.6), (0.7, 1.1)))
    c = cut.load_cut(e, project)
    try:
        for k, r in enumerate(c["ranges"]):
            cut.encode_segment(c, {"i": k, "source": "a", "_s": r["start"], "_e": r["end"], "_n": 12}, project / f"o{k}.mp4")
    finally:
        cut.has_zscale.cache_clear()
    said = capsys.readouterr()
    said = said.out + said.err
    assert said.count("IMG_1.mp4: HDR (HLG)") == 1 and "zscale" in said and "SDR" in said, said
    assert "arib-std-b67" in marks(project / "o0.mp4")
    assert clip.is_file()


# --- a screen recording: a frame only when something changed --------------------------------------------------------------

DARK, LIGHT = 60, 180  # the screen before and after the change at 2.5 s; no frame between 0.967 and 2.5 s


def recording(path, *more):
    """3 s of a screen: it changes for a second, stands still, and at 2.5 s the settings open. With sound throughout."""
    ffmpeg("-f", "lavfi", "-i", f"color=c=black:s=90x160:r=30:d=3,format=gray,geq=lum='if(lt(T,2.5),{DARK},{LIGHT})',format=yuv420p,"
           "select='lt(t,0.98)+gte(t,2.499)'", "-f", "lavfi", "-i", "sine=f=440:d=3", "-fps_mode", "vfr", "-c:v", "libx264", "-crf",
           "10", "-c:a", "aac", *more, path)
    return path


def screen(f):
    """What each frame of the video shows: "." before the change, "#" after it."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-an", "-vf", "scale=1:1:flags=area,format=gray", "-fps_mode",
                        "passthrough", "-f", "rawvideo", "-"], capture_output=True, check=True)
    return "".join("." if v < (DARK + LIGHT) / 2 else "#" for v in r.stdout)


@needs_ffmpeg
def test_a_screen_recording_shows_each_frame_at_its_time(project):
    # cut inside the still stretch, the settings were open from the piece's first frame, half a second before their time
    recording(project / "a.mp4")
    e = simple_cut(project, "a.mp4", ranges=((2.0, 2.9), (1.2, 2.2), (0.5, 0.8)),
                   extract={"detail": {"source": "a", "start": 2.2, "end": 2.8}})
    run_script("cut.py", "edit/h1", cwd=project)
    assert screen(e / "final.mp4") == "." * 15 + "#" * 12 + "." * 30 + "." * 9
    assert screen(e / "detail.mp4") == "." * 9 + "#" * 9


@needs_ffmpeg
def test_the_sound_of_a_screen_recording_stays_in_its_place(project):
    # the picture is read from an earlier second, the sound is not: the beep at 2.5 s stays with the frame of 2.5 s
    f = recording(project / "q.mp4")
    ffmpeg("-i", f, "-af", "volume='if(between(t,2.5,2.6),1,0)':eval=frame", "-c:v", "copy", project / "a.mp4")
    e = simple_cut(project, "a.mp4", ranges=((2.0, 2.9),), speed=1.25)
    run_script("cut.py", "edit/h1", cwd=project)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(e / "final.mp4"), "-vn", "-ac", "1", "-ar", "1000", "-f", "u8", "-"],
                         capture_output=True, check=True).stdout
    beep = next(k for k, v in enumerate(raw) if abs(v - 128) > 4) / 1000
    assert screen(e / "final.mp4").index("#") / 30 == pytest.approx(0.4, abs=0.02) and beep == pytest.approx(0.4, abs=0.05)


@needs_ffmpeg
@pytest.mark.parametrize("kw", [{}, {"fit": "contain"}, {"strict": True, "move": "none"}, {"strict": True, "move": "push"}])
@pytest.mark.parametrize("speed", [1.0, 0.5])
def test_a_screen_recording_as_a_cutaway_shows_each_frame_at_its_time(tmp_path, kw, speed):
    import footage
    f = recording(tmp_path / "a.mp4")
    footage.prepare(f, tmp_path / "o.mp4", 0.6, 2.3, speed=speed, **kw)
    k = round(0.2 / speed * 30)
    assert screen(tmp_path / "o.mp4") == "." * k + "#" * (18 - k)


@needs_ffmpeg
def test_a_screen_recording_in_the_picture_block_shows_each_frame_at_its_time(project):
    # the speaker's own recording under its sound, taken by the rough cut's own chain (picture shots with a hole in between)
    recording(project / "a.mp4")
    e = simple_cut(project, "a.mp4", ranges=((1.6, 2.9),),
                   picture=[{"from": "start", "to": "end", "shots": [{"source": "a", "start": 1.6, "what": "the screen", "why": "shown"}]}])
    run_script("cut.py", "edit/h1", cwd=project)
    assert screen(e / "final.mp4") == "." * 27 + "#" * 12


@needs_ffmpeg
def test_a_file_whose_clock_does_not_start_at_zero(tmp_path):
    # a piece of a longer recording begins at 1.4 s of its own clock: the frame on screen is looked for on that clock
    import footage
    # without sound: ffmpeg before 9 starts the sound 23 ms before the picture, and the file's seconds count from there
    f = recording(tmp_path / "a.mkv", "-an", "-output_ts_offset", "1.4")
    assert float(probe_streams(f)["video"]["start_time"]) > 1
    footage.prepare(f, tmp_path / "o.mp4", 0.6, 2.3)
    assert screen(tmp_path / "o.mp4") == "." * 6 + "#" * 12


@needs_ffmpeg
@pytest.mark.parametrize("rate", [24, 25, 30, 60])
def test_ordinary_footage_is_read_from_the_cut_itself(tmp_path, rate):
    import cut
    f = make_video(tmp_path / "a.mp4", 90, 160, 2.0, audio=False, rate=rate)
    info = cut.probe(f)
    assert [cut.still_before(f, info, k / 30, 1 / 30) for k in (0, 1, 7, 31, 44, 58)] == [0.0] * 6


# --- an insert whose footage came later --------------------------------------------------------------------------------

def broll(project, **kw):
    e = project / "edit" / "4821"
    write_json(e / "reel.json", {"use_broll": True})  # code scenes are on by default
    write_json(e / "captions.json", captions())
    write_json(e / "visual_plan.json", {"id": "4821", "brand": None, "duration": 30.0, "segments": [], "settings": {}, "inserts": [
        {"id": "b01", "kind": "broll", "source": "auto", "status": "planned", "start": 0.0, "dur": 1.0, "mode": "replace",
         "what": "the pool", "why": "x", "query": "pool palms", **kw}]})
    return e


def new_clip(project):
    make_video(project / "IMG_1.mp4", 180, 320, 2.0, audio=False)
    run_script("footage.py", "describe", "IMG_1.mp4", "a pool with palms", cwd=project)


def search(project, *args):
    r = run_script("footage.py", "plan-search", "edit/4821", *args, cwd=project)
    return r.stdout, read(project / "edit" / "4821" / "visual_plan.json")["inserts"][0]


@needs_ffmpeg
@pytest.mark.parametrize("again", [("--retry",), ("--insert", "b01"), ("--insert", "b01", "--query", "palms")])
def test_a_clip_shot_after_the_first_search_is_found_by_the_second(project, again):
    broll(project)
    first, i = search(project)
    assert i["status"] == "pending"
    second, i = search(project, *again)  # nothing new yet: it still waits for a clip
    assert i["status"] == "pending" and i["source"] == "generated"
    new_clip(project)
    out, i = search(project, *again)
    assert i["candidate"]["id"] == "IMG_1.mp4" and i["status"] == "planned" and i["source"] == "project", out
    assert "plan-search edit/4821 --insert b01" in first and second  # the way back is said at once, and no search ends without a line
    run_script("footage.py", "pick", "edit/4821", "b01", cwd=project)


@needs_ffmpeg
def test_a_code_scene_the_person_asked_for_is_searched_only_by_name(project):
    broll(project, source="generated")
    search(project)
    new_clip(project)
    out, i = search(project, "--retry")
    assert i["status"] == "pending" and "candidate" not in i and "b01: not searched" in out and "--insert b01" in out
    assert search(project, "--insert", "b01")[1]["candidate"]["id"] == "IMG_1.mp4"


@needs_ffmpeg
def test_a_search_that_leaves_an_insert_alone_says_why(project):
    # a paid clip on its way is not replaced, and the command does not end without a line
    broll(project, source="generated", status="pending", fallback="fal job 77 is saved, no result yet")
    new_clip(project)
    for args in ((), ("--retry",), ("--insert", "b01")):
        out, i = search(project, *args)
        assert i["status"] == "pending" and "candidate" not in i and "b01: not searched" in out and "fal job 77" in out
