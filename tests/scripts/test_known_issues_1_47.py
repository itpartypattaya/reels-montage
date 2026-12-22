"""What 1.47.0 shipped with and named as known: each test is the file a person has, and what has to come out of it."""
import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

from conftest import ffmpeg, make_video, needs_ffmpeg, needs_pillow, probe_streams, run_script, write_json
from test_photos import heic_reads
from test_plan import load_plan, plan_project
from test_review_2026_12_19 import remotion
from test_review_2026_12_23_picture import alike, colors, marks, needs_zscale, phone, screen, simple_cut


# --- an MPEG-TS recording with rare key frames (a stream or a TV capture) ------------------------------------------------

def stream(path, changes=False):
    """6 s of a .ts with one key frame, at its start: the picture gets light at 3 s. changes: a frame only when something changed."""
    pick = ",select='lt(t,0.98)+gte(t,2.999)'" if changes else ""
    ffmpeg("-f", "lavfi", "-i", "color=c=black:s=90x160:r=30:d=6,format=gray,geq=lum='if(lt(T,3.0),60,190)',format=yuv420p" + pick,
           "-f", "lavfi", "-i", "sine=f=440:d=6", *(["-fps_mode", "vfr"] if changes else []), "-c:v", "libx264", "-g", "600",
           "-keyint_min", "600", "-sc_threshold", "0", "-crf", "10", "-c:a", "aac", path)
    return path


@needs_ffmpeg
@pytest.mark.parametrize("changes", [False, True])
def test_a_ts_recording_with_rare_key_frames_is_cut_where_asked(project, changes):
    # ffmpeg seeks a .ts to the second, not to a key frame: nothing could be decoded there, and the piece came out empty
    stream(project / "a.ts", changes)
    t0 = {k: float(v["start_time"]) for k, v in probe_streams(project / "a.ts").items() if k in ("video", "audio")}
    late = round((t0["video"] - min(t0.values())) * 30)  # an older ffmpeg starts the sound a little before the picture
    e = simple_cut(project, "a.ts", ranges=((2.5, 3.5), (4.0, 4.5)), extract={"d": {"source": "a", "start": 2.8, "end": 3.2}})
    run_script("cut.py", "edit/h1", cwd=project)
    seen = screen(e / "final.mp4")
    assert len(seen) == 45 and abs(seen.index("#") - 15 - late) <= 1 and "." not in seen[seen.index("#"):], seen
    assert abs(screen(e / "d.mp4").index("#") - 6 - late) <= 1


@needs_ffmpeg
@pytest.mark.parametrize("kw", [{}, {"strict": True, "move": "none"}])
def test_a_ts_recording_as_a_cutaway(tmp_path, kw):
    import footage
    footage.prepare(stream(tmp_path / "a.ts"), tmp_path / "o.mp4", 0.6, 4.0, **kw)
    assert screen(tmp_path / "o.mp4") == "#" * 18


@needs_ffmpeg
def test_the_white_balance_sees_a_frame_of_a_ts_recording(tmp_path):
    import balance
    from reels_common import probe
    f = stream(tmp_path / "a.ts")
    sv = {"path": f, "info": probe(f), "scale": "", "size": (90, 160)}
    still = balance.make_still({"sources": {"a": sv}}, [("a", 4.0)], tmp_path)
    assert min(min(c) for c in colors(still, 0)) > 150  # the light half


# --- a WebM without a length (recorded in a browser) --------------------------------------------------------------------

@pytest.fixture
def browser_webm(project):
    """MediaRecorder writes the file as it goes and never comes back to say how long it is."""
    f = project / "rec.webm"
    with open(f, "wb") as out:
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=180x320:r=30:d=2", "-f", "lavfi", "-i", "sine=f=440:d=2",
                        "-c:v", "libvpx", "-b:v", "400k", "-c:a", "libopus", "-f", "webm", "-"], stdout=out, check=True)
    said = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=duration:format=duration", "-of", "json", str(f)],
                          capture_output=True, text=True).stdout
    assert '"duration"' not in said  # the fixture is what it has to be
    return f


@needs_ffmpeg
def test_a_recording_made_in_a_browser_has_its_length(browser_webm, project):
    import footage
    import master_audio
    from reels_common import probe
    assert probe(browser_webm)["dur"] == pytest.approx(2.0, abs=0.06)
    assert master_audio.dur(browser_webm) == pytest.approx(2.0, abs=0.06)
    assert master_audio.dur(browser_webm, "a") == pytest.approx(2.0, abs=0.06)
    with pytest.raises(footage.ShortSource):
        footage.prepare(browser_webm, project / "o.mp4", 5.0)  # it is known to be too short
    e = simple_cut(project, "rec.webm", ranges=((0.5, 1.5),))
    run_script("cut.py", "edit/h1", cwd=project)
    assert float(probe_streams(e / "final.mp4")["video"]["duration"]) == pytest.approx(1.0, abs=0.04)


# --- an HDR photo in HEIC -------------------------------------------------------------------------------------------------

@needs_ffmpeg
@needs_zscale
@pytest.mark.parametrize("kind", ["hlg", "pq"])
def test_an_hdr_heic_keeps_its_colors(project, tmp_path, monkeypatch, kind):
    # its JPEG held the raw HDR values and no mark: pale, and nothing after it could know
    import footage
    from heif import make_heic
    heic_reads(tmp_path)
    monkeypatch.chdir(project)
    for name, hdr in (("IMG_7", kind), ("IMG_8", None)):  # and an ordinary one stays as it was
        f = make_heic(project / f"{name}.HEIC", ["0xcb8b61", "0xefefef", "0xcd2f1d"], 128, 256, hdr=hdr)
        footage.prepare(f, project / f"{name}.mp4", 0.2, fit="contain")
        alike(colors(project / f"{name}.mp4", 0), [(203, 139, 97), (239, 239, 239), (205, 47, 29)])
    assert not [p.name for p in (project / "_footage_index" / "heic").iterdir() if not re.fullmatch(r"IMG_[78]-\w{10}\.jpg", p.name)]


# --- read-only files -----------------------------------------------------------------------------------------------------

def read_only(f):
    os.chmod(f, stat.S_IREAD)
    return f


@needs_ffmpeg
def test_read_only_files_of_a_reel_are_staged_again(project):
    # a file from a read-only share or a downloaded archive: the first stage worked, the second stopped on its own copy
    from vp_scenes import public_copy
    from vp_stage import refresh
    e = plan_project(project)
    src = e / "inserts" / "screen.png"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_bytes(b"one")
    pub = project / "reels" / "public" / "4821" / "inserts"
    public_copy(e, read_only(src), pub, {}, "c01")
    os.chmod(src, stat.S_IWRITE | stat.S_IREAD)
    src.write_bytes(b"another")
    public_copy(e, read_only(src), pub, {}, "c01")
    assert (pub / "screen.png").read_bytes() == b"another"
    voice, there = e / "voice.wav", project / "reels" / "public" / "4821" / "voice.wav"
    for sound in (b"first", b"second cut"):
        if voice.exists():
            os.chmod(voice, stat.S_IWRITE | stat.S_IREAD)
        voice.write_bytes(sound)
        refresh(read_only(voice), there)
        assert there.read_bytes() == sound
    there.write_bytes(b"x")  # the copy itself is not read-only: the person and the next stage can replace it


# --- what is a logo ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["packaging-design.jpg", "marketing.jpg", "designer at work.png", "silicon-valley.jpg", "Lexicon.png",
                                  "remarks.png", "market-2.webp"])
def test_a_word_inside_another_word_does_not_make_a_logo(tmp_path, name):
    import brand
    d = tmp_path / "acme-brand"
    d.mkdir()
    (d / name).write_bytes(b"x")
    found = brand.scan([d])
    assert not found["logos"] and [p.name for p in found["pictures"]] == [name]


@pytest.mark.parametrize("name", ["logo.png", "acmelogo.svg", "AcmeLogo_white.png", "logotype.svg", "brand-mark.png", "wordmark.svg", "AcmeIcon.png",
                                  "favicon.png", "icons.svg", "app_icon2.png", "sign.png", "emblem-dark.png", "MARK.PNG",
                                  "\u0437\u043d\u0430\u043a.png", "\u043b\u043e\u0433\u043e\u0442\u0438\u043f.png"])
def test_a_logo_is_still_found_by_its_name(tmp_path, name):
    import brand
    (tmp_path / name).write_bytes(b"x")
    assert [p.name for p in brand.scan([tmp_path])["logos"]] == [name]


@needs_pillow
def test_a_wide_logo_named_marketing_is_not_a_compact_mark(tmp_path):
    from PIL import Image
    import brand
    Image.new("RGB", (900, 200), (250, 250, 250)).save(tmp_path / "marketing-logo.png")
    assert brand.logo_role(tmp_path / "marketing-logo.png") == "on_dark"


# --- the doctor and HDR ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("has", [True, False])
def test_the_doctor_says_whether_hdr_video_can_be_converted(monkeypatch, has):
    import doctor
    monkeypatch.setattr(doctor, "out", lambda cmd: " ... loudnorm haldclut" + (" zscale " if has else "") + " tonemap  libx264 -fps_mode libvpx-vp9")
    monkeypatch.setattr(doctor.shutil, "which", lambda n: n)
    rows = []
    monkeypatch.setattr(doctor, "add", lambda *a: rows.append(a))
    doctor.check_ffmpeg()
    row = next(r for r in rows if "zscale" in r[0])
    assert row[1] == "optional" and bool(row[2]) is has and "HDR" in row[0]


# --- a camera move on an HDR clip --------------------------------------------------------------------------------------------

@needs_ffmpeg
@needs_zscale
@pytest.mark.parametrize("fit", ["cover", "contain"])
def test_a_move_does_not_change_the_colors(tmp_path, fit):
    # ffmpeg before 7: the move dropped the color mark, and the last step converted the clip as if it were an old TV picture
    import footage
    want = colors(phone(tmp_path / "s.mp4"))
    for kind in ("sdr", "hlg"):
        f = phone(tmp_path / f"{kind}.mp4", kind)
        footage.prepare(f, tmp_path / "o.mp4", 0.3, 0.2, fit=fit, strict=True, move="push")
        alike(colors(tmp_path / "o.mp4", 0.1), want)
        assert "bt709" in marks(tmp_path / "o.mp4")
        red = colors(tmp_path / "o.mp4", 0.1)[2]
        assert abs(red[0] - want[2][0]) < 10 and abs(red[1] - want[2][1]) < 10, red
