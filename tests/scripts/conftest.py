"""Shared fixtures for the script tests. Every test works on synthetic data in a temporary folder: tiny videos and
sounds made by ffmpeg's lavfi sources, invented transcripts and brands. Nothing here depends on real footage.

Run from the repository root:
    python -m pytest tests/scripts -q
"""
import atexit
import contextlib
import io
import json
import os
import re
import shutil
import site
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "plugins" / "it-reelsmaker" / "skills" / "it-reelsmaker" / "scripts"
ADDON = ROOT / "plugins" / "it-reelsmaker-online" / "skills" / "it-reelsmaker-online" / "scripts"
sys.path.insert(0, str(CORE))

# The person's own settings and the network are out of reach for every test, in any order of the files. The add-on
# computes the paths of its keys, voices and spending records when it is imported, so the stand-in home folder is set
# here, before any test imports it; the scripts the tests start inherit it.
OFFLINE = Path(__file__).resolve().parent / "offline"
HOME = Path(tempfile.mkdtemp(prefix="reels-tests-home-"))
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
NETWORK_LOG = HOME / "network.log"
os.environ.setdefault("PYTHONUSERBASE", site.getuserbase())  # packages installed for the user stay importable
os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME), TESTS_NETWORK_LOG=str(NETWORK_LOG), no_proxy="*",
                  PYTHONPATH=os.pathsep.join(filter(None, [str(OFFLINE), os.environ.get("PYTHONPATH")])))
for _name in [n for n in os.environ if n.upper().startswith("REELS_") or n.upper() in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")]:
    del os.environ[_name]  # a proxy on this computer would carry a request past the guard
# the guard above is for Python; the real npx would ask the npm registry. A test that renders puts a stand-in of its own before this one
(HOME / "bin").mkdir()
if sys.platform == "win32":
    (HOME / "bin" / "npx.cmd").write_text(f'@echo off\r\necho npx>>"{NETWORK_LOG}"\r\nexit /b 1\r\n', encoding="mbcs")
else:
    (HOME / "bin" / "npx").write_text(f'#!/bin/sh\necho npx >>"{NETWORK_LOG}"\nexit 1\n', encoding="utf-8")
    (HOME / "bin" / "npx").chmod(0o755)
os.environ["PATH"] = f"{HOME / 'bin'}{os.pathsep}{os.environ['PATH']}"
sys.path.insert(0, str(OFFLINE))
sys.modules.pop("sitecustomize", None)  # this Python may have one of its own, already imported
import sitecustomize  # noqa: E402,F401  (the guard for this process)

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg and ffprobe are not installed")


def _has(module):
    try:
        __import__(module)
        return True
    except ImportError:
        return False


needs_pillow = pytest.mark.skipif(not _has("PIL"), reason="Pillow is not installed")


@pytest.fixture(autouse=True)
def isolated():
    """Every test imports the add-on's modules anew and leaves none behind. A test that loads another copy of one must
    not split the ones already imported: a stand-in put into the new copy would miss the code still holding the old one,
    and that code would go to the real service. A test that tried the network fails."""
    names, path = [f.stem for f in ADDON.glob("*.py")], list(sys.path)
    yield
    for n in names:
        sys.modules.pop(n, None)
    sys.path[:] = path
    if NETWORK_LOG.exists():
        tried = NETWORK_LOG.read_text(encoding="utf-8")
        NETWORK_LOG.unlink()
        pytest.fail(f"this test tried the network:\n{tried}")


@pytest.fixture
def project(tmp_path, monkeypatch):
    """An empty editing project (edit/ and brands/) as the current folder, with no add-on and no overlays."""
    root = tmp_path / "proj"
    (root / "edit").mkdir(parents=True)
    (root / "brands").mkdir()
    monkeypatch.chdir(root)
    for var in ("REELS_PROJECT", "REELS_ONLINE_SCRIPTS", "REELS_DEFAULTS_OVERLAY", "REELS_FACE_MODEL", "REELS_OFFLINE"):
        monkeypatch.delenv(var, raising=False)
    import reels_common
    monkeypatch.setattr(reels_common, "_ONLINE", None)
    return root


def run_script(name, *args, cwd=None, env=None, check=True, scripts=CORE):
    """Run a script as the user would: a fresh Python process, UTF-8 output."""
    e = {k: v for k, v in os.environ.items() if not k.startswith("REELS_")}
    e.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}, **(env or {}))
    if env and "PYTHONPATH" in env:  # a test's own stubs go before the network guard, not instead of it
        e["PYTHONPATH"] = os.pathsep.join([env["PYTHONPATH"], str(OFFLINE)])
    r = subprocess.run([sys.executable, str(scripts / name), *map(str, args)], cwd=cwd, env=e,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise AssertionError(f"{name} {' '.join(map(str, args))} -> {r.returncode}\n{r.stdout}\n{r.stderr}")
    return r


def generate(gen, edit="4821"):
    """`gen run` the way a person lets it spend money: the price first, then --yes to the plan id it named."""
    from types import SimpleNamespace
    said = io.StringIO()
    try:
        with contextlib.redirect_stdout(said):
            gen.cmd_run(SimpleNamespace(edit=edit, yes=False, plan=None))
    except SystemExit as ex:
        assert ex.code == 3, ex.code
    pid = re.search(r"--plan (\w+)", said.getvalue())
    gen.cmd_run(SimpleNamespace(edit=edit, yes=True, plan=pid and pid.group(1)))


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def make_video(path, w=720, h=1280, dur=6.0, audio=True, color=None, rate=30):
    """A test-pattern video (or a flat color), optionally with a 440 Hz tone."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    src = (f"color=c={color}:size={w}x{h}:rate={rate}:duration={dur}" if color
           else f"testsrc2=size={w}x{h}:rate={rate}:duration={dur}")
    args = ["-f", "lavfi", "-i", src]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}", "-c:a", "aac", "-shortest"]
    ffmpeg(*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", path)
    return path


def make_speech(path, bursts, dur, rate=16000):
    """A WAV with tone bursts standing in for phrases: bursts = [(start, end), ...] in seconds."""
    on = "+".join(f"between(t,{a},{b})" for a, b in bursts)
    ffmpeg("-f", "lavfi", "-i", f"sine=f=300:d={dur},volume='if({on},1,0)':eval=frame", "-ar", rate, path)
    return path


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def probe_streams(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,start_time,duration",
                        "-of", "json", str(path)], capture_output=True, text=True, check=True)
    return {s["codec_type"]: s for s in json.loads(r.stdout)["streams"]}
