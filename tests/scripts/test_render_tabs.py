"""A render that ran out of memory. Remotion halves its store of decoded frames each time less than 100 MB is free; then it stops, or puts
neighbor frames into the picture with no error: the speaker's face froze and jumped from 2.2 to 3.5 s of a real reel (2027-01-02).
Remotion itself is not run here: a stand-in for npx writes the lines its compositor wrote in those renders."""
import re

import pytest

from conftest import make_video, needs_ffmpeg, run_script, write_json
from test_codescene import generated_plan
from test_passport import staged_reel
from test_review_2026_12_23 import read
from test_review_2026_12_23_render import npx  # noqa: F401  (a fixture)

# as in the log of Remotion 4.0.545 with --log=verbose, a video of 1080x1920 (a frame is 6 MB)
HELD = "\x1b[90m compositor \x1b[39m Nothing to prune on thread 0, frames in cache: 4, cache on thread: 24MB, total cache size: 24MB, max cache on thread: {}MB"
PRUNED = "\x1b[90m compositor \x1b[39m Pruned 7 on thread 0 to save memory, keeping 1. Cache size on thread: 6MB, total cache: 6MB, max cache on thread: {}MB"
NOISE = '[1/2.3:INFO:CONSOLE:4] "Symbol(x)"\n Tab 0, delayRender()  "Loading <Img>" handle was cleared after 12ms\nCleaning up...\nCleanup job "Close server" done\nCleanup done in 195ms'


def says(npx_dir, *logs):
    """The stand-in writes logs[n] on its n-th run (the last one from then on)."""
    f = npx_dir / "bin" / "npx.py"
    f.write_text(f"LOGS = {list(logs)!r}\nimport os\nF = {str(npx_dir / 'n')!r}\nN = os.path.getsize(F) if os.path.exists(F) else 0\n"
                 "open(F, 'a').write('x')\nprint(LOGS[min(N, len(LOGS) - 1)])\n" + f.read_text(encoding="utf-8"), encoding="utf-8")


def flags(run):
    return [a for a in run["args"] if re.match("--(concurrency|offthreadvideo|log)", a)]


@needs_ffmpeg
@pytest.mark.parametrize("asked,got", [
    ((), ["--concurrency=1", "--offthreadvideo-cache-size-in-bytes=201326592", "--log=verbose"]),
    (("--concurrency", "3"), ["--concurrency=3", "--log=verbose"]),
    (("--extra=--concurrency=2 --log=info",), ["--concurrency=2", "--log=info"])])
def test_a_render_takes_little_memory_unless_asked(project, npx, asked, got):  # noqa: F811
    e, rem, _ = staged_reel(project)
    run_script("kit.py", "render", "edit/4821", "--remotion", rem, *asked, cwd=project)
    assert [flags(x) for x in npx()] == [got]


@needs_ffmpeg
def test_a_store_of_frames_the_person_chose_stays(project, npx):  # noqa: F811
    e, rem, _ = staged_reel(project)
    (rem / "remotion.config.ts").write_text("Config.setOffthreadVideoCacheSizeInBytes(96 * 1024 * 1024);\n", encoding="utf-8")
    run_script("kit.py", "render", "edit/4821", "--remotion", rem, cwd=project)
    assert [flags(x) for x in npx()] == [["--concurrency=1", "--log=verbose"]]


@needs_ffmpeg
def test_a_render_whose_memory_ran_out_is_not_a_good_one(project, npx, tmp_path):  # noqa: F811
    e, rem, _ = staged_reel(project)
    says(tmp_path, "\n".join([HELD.format(192), NOISE, PRUNED.format(12), PRUNED.format(12)]))
    r = run_script("kit.py", "render", "edit/4821", "--remotion", rem, cwd=project, check=False)
    assert r.returncode != 0 and "ran out of memory" in r.stderr and "Close other programs" in r.stderr, r.stdout + r.stderr
    rec = read(e / "render.json")
    assert not rec["ok"] and len(rec["attempts"]) == 2 == len(npx())
    log = (e / "render.log").read_text(encoding="utf-8")
    assert "INFO:CONSOLE" not in log and "delayRender" not in log and "Cleanup" not in log and log.count("Pruned") == 2  # one line for each size, each attempt


@needs_ffmpeg
def test_a_render_with_memory_again_is_good(project, npx, tmp_path):  # noqa: F811
    e, rem, _ = staged_reel(project)
    says(tmp_path, HELD.format(192) + "\n" + PRUNED.format(19), HELD.format(192) + "\n" + HELD.format(96))
    run_script("kit.py", "render", "edit/4821", "--remotion", rem, cwd=project)
    rec = read(e / "render.json")
    assert rec["ok"] and len(rec["attempts"]) == 2


@needs_ffmpeg
def test_a_patch_without_memory_leaves_the_render(project, npx, tmp_path):  # noqa: F811
    rem = project / "reels"
    write_json(rem / "package.json", {"name": "reels"})
    out = rem / "out" / "a.mp4"
    out.parent.mkdir()
    make_video(out, w=1080, h=1920, dur=2.0)
    was = out.read_bytes()
    args = ("patch_render.py", out, "--comp", "Reel1", "--frames", "0-59", "--remotion", rem, "--in-place")
    says(tmp_path, HELD.format(192) + "\n" + PRUNED.format(12), HELD.format(192))
    r = run_script(*args, cwd=project, check=False)
    assert r.returncode != 0 and "ran out of memory" in r.stderr and out.read_bytes() == was, r.stdout + r.stderr
    run_script(*args, cwd=project)
    assert out.read_bytes() != was and flags(npx()[1])[0] == "--concurrency=1"


@needs_ffmpeg
def test_a_code_scene_without_memory_is_not_taken(project, npx, tmp_path):  # noqa: F811
    e, id_, _ = generated_plan(project)
    rem = project / "reels"
    write_json(rem / "package.json", {"name": "reels"})
    (rem / "src").mkdir()
    run_script("brand.py", "stage", "acme", "--remotion", rem, cwd=project)
    run_script("codescene.py", "scaffold", "edit/4821", id_, "--remotion", rem, cwd=project)
    says(tmp_path, HELD.format(192) + "\n" + PRUNED.format(12))
    r = run_script("codescene.py", "render", "edit/4821", id_, "--remotion", rem, cwd=project, check=False)
    assert r.returncode != 0 and "ran out of memory" in r.stdout + r.stderr
    assert next(i for i in read(e / "visual_plan.json")["inserts"] if i["id"] == id_)["status"] == "pending"


@pytest.mark.parametrize("store,tabs,bad", [(28, 1, False), (19, 1, True), (57, 2, True), (57, 4, True), (384, 2, False), (384, 8, False), (192, 4, True)])
def test_the_limit_is_the_one_measured(store, tabs, bad):
    # renders of the same 105 frames: 28 MB and one tab had every frame right, 19 MB did not, nor 57 MB with two tabs or four
    from reels_common import starved
    assert starved(HELD.format(store), tabs) is bad


def test_a_store_divided_between_two_videos_is_not_a_shortage():
    from reels_common import starved
    two = "\n".join(HELD.format(192).replace("thread 0", f"thread {n}") for n in (0, 1))
    assert not starved(HELD.format(384) + "\n" + two, 4) and starved(two.replace("192MB", "96MB"), 4)
