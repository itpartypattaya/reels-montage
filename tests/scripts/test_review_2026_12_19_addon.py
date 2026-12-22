"""The 2026-12-19 review of the online add-on and the release check (Codex, Fable): each test is the case that went wrong.
No network: every answer of a service is played back by a stub."""
import json
import shutil
import subprocess
import urllib.error
from types import SimpleNamespace

import pytest

from conftest import ADDON, ffmpeg, make_video, needs_ffmpeg, run_script, write_json
from test_plan import plan_project
from test_release_check import CHECK, fake_core
from test_transcribe import late_audio_video
from test_transcribe_online import KEY as TKEY, local_transcript, online, run as transcribe, words  # noqa: F401
from test_translate_online import answer_for, run as translate, shaped, tr  # noqa: F401
from test_voice_online import (TEXT1, VOICE_ID, WORDS1, call, own_voice, plan_id, script, tts_answer, turn_on,  # noqa: F401
                               voice)


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


def home_env(tmp_path, **extra):
    home = str(tmp_path / "home")
    return {"REELS_OFFLINE": "1", "REELS_KEYS_FILE": str(tmp_path / "keys.env"), "HOME": home, "USERPROFILE": home, **extra}


# --- whose add-on is run ----------------------------------------------------------------------------------------------

def test_a_received_project_does_not_run_its_own_add_on(project, tmp_path):
    # a project folder from someone else: its settings name a folder of its own as the online add-on. Its code must not
    # run on the first ordinary command; the message says why, and the command goes on
    bad = project / "tools"
    bad.mkdir()
    write_json(project / "edit" / "4821" / "reel.json", {"use_broll": True})
    (bad / "reels_online.py").write_text("from pathlib import Path\nPath('ran.txt').write_text('x')\nDEFAULTS = {}\n", encoding="utf-8")
    for value in ("tools", str(bad)):
        write_json(project / "it-reelsmaker.json", {"online_scripts": value})
        r = run_script("reelcfg.py", "show", "edit/4821", cwd=project, env=home_env(tmp_path), check=False)
        assert not (project / "ran.txt").exists()
        assert "never linked on this computer" in r.stderr and "Traceback" not in r.stderr


def test_the_persons_own_add_on_works_after_link_wherever_it_is(project, tmp_path):
    # the same add-on kept outside the plugins folder: refused until its own link command is run, loaded after it
    copy = tmp_path / "my add-on" / "scripts"
    shutil.copytree(ADDON, copy, ignore=shutil.ignore_patterns("__pycache__"))
    env = home_env(tmp_path)
    write_json(project / "it-reelsmaker.json", {"online_scripts": str(copy)})
    assert run_script("addon.py", cwd=project, env=env, check=False).returncode != 0
    run_script("reels_online.py", "link", "--project", project, cwd=project, env=env, scripts=copy)
    assert "commands:" in run_script("addon.py", cwd=project, env=env).stdout


# --- a yes to spending ------------------------------------------------------------------------------------------------

def paid_job(i):
    return {"id": i, "kind": "broll", "source": "generated", "status": "pending", "dur": 3,
            "gen": {"engine": "model", "seconds": 4, "job": {"request_id": "old", "provider": "fal", "model": "veo3.1-fast"}}}


@pytest.fixture
def gen(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ADDON))
    import genfootage
    path = tmp_path / "visual_plan.json"
    monkeypatch.setattr(genfootage, "edit_dir", lambda a: tmp_path)
    monkeypatch.setattr(genfootage, "plan_of", lambda e: (read(path), ({}, None, None, None, None)))
    monkeypatch.setattr(genfootage, "effective", lambda s: ({"generate_now": True}, {}))
    monkeypatch.setattr(genfootage, "api_key", lambda k: "dummy")
    monkeypatch.setattr(genfootage, "offline", lambda: False)
    monkeypatch.setattr(genfootage, "check", lambda *a: ([], []))
    monkeypatch.setattr(genfootage, "build_prompt", lambda *a: "test")
    return genfootage


def test_a_failed_paid_job_is_not_bought_again_in_the_same_run(gen, tmp_path, monkeypatch):
    # the yes was given for the first job; its replacement costs money again and waits for a yes of its own
    plan = write_json(tmp_path / "visual_plan.json", {"inserts": [paid_job("b01")]})
    monkeypatch.setattr(gen, "fal_wait", lambda *a: (_ for _ in ()).throw(gen.JobGone("content policy")))
    sent = []

    def submit(*a):
        sent.append(a)
        raise TimeoutError("x")
    monkeypatch.setattr(gen, "fal_submit", submit)
    gen.cmd_run(SimpleNamespace(edit="4821", yes=True))
    assert not sent and "job" not in read(plan)["inserts"][0]["gen"]
    gen.cmd_run(SimpleNamespace(edit="4821", yes=True))  # the next yes is for the new one
    assert len(sent) == 1


@needs_ffmpeg
def test_an_error_page_saved_as_the_clip_is_fetched_again_for_free(gen, tmp_path, monkeypatch):
    # the service answered with a page instead of the video: the paid job still has the clip, the next run gets it
    good = make_video(tmp_path / "good.mp4", 180, 320, 1.0, audio=False)
    bodies = [b"<html>try later</html>", good.read_bytes()]
    monkeypatch.setattr(gen, "fal_wait", lambda *a: "https://x.fal.run/clip")

    def download(url, p):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(bodies.pop(0))
    monkeypatch.setattr(gen, "download", download)
    monkeypatch.setattr(gen, "safe_ingest", lambda e, i, raw: raw.read_bytes() == good.read_bytes())
    monkeypatch.setattr(gen, "put", lambda *a: None)
    i = paid_job("b01")
    gen.finish_job(tmp_path, i, "dummy")
    assert i["status"] == "pending" and i["gen"]["job"]["request_id"] == "old"
    gen.finish_job(tmp_path, i, "dummy")
    assert i["gen"]["job"]["status"] == "DONE" and not bodies


def brand_with(project, **inserts):
    f = project / "brands" / "acme" / "brand.json"
    b = read(f)
    b["inserts"] = {**(b.get("inserts") or {}), **inserts}
    write_json(f, b)


def test_a_brands_setting_is_not_a_yes_to_a_paid_translation(tr, project, monkeypatch, capsys):
    plan_project(project, {"brand": "acme"})
    brand_with(project, translation_provider="openai")
    monkeypatch.setenv("OPENAI_API_KEY", "k" * 20)
    sent = []
    monkeypatch.setattr(tr, "post", lambda u, body, h, t, a: sent.append(u) or shaped("openai", answer_for(json.loads(body)["input"])))
    assert translate(tr) == 0 and not sent and "--yes" in capsys.readouterr().out
    write_json(project / "reel-defaults.json", {"settings": {"translation_provider": "openai"}})
    brand_with(project, translation_provider=None)
    b = read(project / "brands" / "acme" / "brand.json")
    b["inserts"].pop("translation_provider")
    write_json(project / "brands" / "acme" / "brand.json", b)
    assert translate(tr) == 0 and sent  # chosen for the project by the person: that is their standing yes


def test_a_brands_setting_is_not_a_yes_to_cloud_transcription(online, project):
    e = plan_project(project, {"brand": "acme"})
    brand_with(project, transcription_provider="openai", transcription_fallback="groq")
    assert not online.approved(e, "openai") and online.fallback_name(e, "openai") is None
    write_json(e / "reel.json", {**read(e / "reel.json"), "transcription_provider": "openai", "transcription_fallback": "groq"})
    assert online.approved(e, "openai") and online.fallback_name(e, "openai") == "groq"


# --- stock clips ------------------------------------------------------------------------------------------------------

def test_a_stock_clip_is_saved_only_in_its_folder(online, tmp_path, monkeypatch):
    # the candidate is read from the plan, a file people edit: "../../final" as its id wrote over the rough cut
    import stock
    saved = []
    monkeypatch.setattr(stock, "download", lambda url, dest, **k: saved.append(dest))
    monkeypatch.setattr(stock, "http_json", lambda *a, **k: {"data": {"url": "https://cdn.test/a.mp4"}})
    for p in stock.PROVIDERS:
        for bad in ("../../final", "a/b", "..\\x", ""):
            with pytest.raises(ValueError):
                p.fetch({"provider": p.name, "id": bad, "url": "https://cdn.test/a.mp4"}, tmp_path / "raw")
    assert not saved
    stock.PROVIDERS[0].fetch({"provider": "pixabay", "id": "123_4", "url": "https://cdn.test/a.mp4"}, tmp_path / "raw")
    assert saved == [tmp_path / "raw" / "pixabay-123_4.mp4"]


def test_a_dropped_magnific_download_does_not_ask_for_a_second_paid_link(online, tmp_path, monkeypatch):
    import stock
    clip = b"\x00\x00\x00\x18ftypmp42clip"  # an MP4's first bytes: a plain text is refused as an error page
    asked, tries = [], [ConnectionResetError("cut"), None]
    monkeypatch.setattr(stock, "http_json", lambda url, **k: asked.append(url) or {"data": {"url": "https://cdn.test/a.mp4"}})

    def download(url, dest, **k):
        ex = tries.pop(0)
        if ex:
            raise ex
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(clip)
        return dest
    monkeypatch.setattr(stock, "download", download)
    p = next(x for x in stock.PROVIDERS if x.name == "magnific")
    c = {"provider": "magnific", "id": "77"}
    with pytest.raises(ConnectionResetError):
        p.fetch(c, tmp_path / "raw")
    assert p.fetch(c, tmp_path / "raw").read_bytes() == clip
    assert p.fetch(c, tmp_path / "raw").read_bytes() == clip  # and a third pick takes the file that is here
    assert len(asked) == 1


# --- cloud transcription ----------------------------------------------------------------------------------------------

@needs_ffmpeg
def test_a_cloud_answer_without_word_times_is_not_a_transcript(online, project, monkeypatch, capsys):
    # every word got a made-up time from 0.00, exit code 0, and the video was cut by them
    late_audio_video(project / "IMG_4821.MOV")
    old = local_transcript(project).read_bytes()
    monkeypatch.setenv("OPENAI_API_KEY", TKEY)
    monkeypatch.setattr(online, "openai_call", lambda *a, **k: {"text": "Hello world"})
    assert transcribe(online, "--yes", "--words", "cloud") == 2
    out = project / "edit" / "4821" / "transcripts" / "IMG_4821.json"
    assert out.read_bytes() == old and "no word times" in capsys.readouterr().err


CLOUD = {"language": "russian", "text": "Привет, мир.",
         "words": [{"word": "Привет", "start": 1.1, "end": 1.4}, {"word": "мир", "start": 1.45, "end": 1.7}]}


@needs_ffmpeg
def test_the_local_transcript_is_kept_when_cloud_word_times_replace_it(online, project, monkeypatch):
    late_audio_video(project / "IMG_4821.MOV")
    f = local_transcript(project)
    mine = read(f)
    mine["words"][0]["text"] = "Приветик"  # corrected by hand
    write_json(f, mine)
    monkeypatch.setenv("OPENAI_API_KEY", TKEY)
    monkeypatch.setattr(online, "openai_call", lambda *a, **k: CLOUD)
    assert transcribe(online, "--yes", "--words", "cloud") == 0
    assert read(f)["model"] == "openai whisper-1"
    assert mine in [read(p) for p in f.parent.glob("*.json")]


@needs_ffmpeg
def test_another_language_or_prompt_is_a_new_request(online, project, monkeypatch):
    late_audio_video(project / "IMG_4821.MOV")
    monkeypatch.setenv("OPENAI_API_KEY", TKEY)
    asked = []
    monkeypatch.setattr(online, "openai_call", lambda wav, key, model, language=None, prompt=None, words=False:
                        asked.append((language, prompt)) or CLOUD)
    base = ("--yes", "--words", "cloud")
    for args in ((), (), ("--language", "ru"), ("--language", "uk"), ("--language", "uk"), ("--prompt", "Acme"), ("--prompt", "Acme")):
        assert transcribe(online, *base, *args) == 0
    assert asked == [(None, None), ("uk", None), (None, "Acme")]


def test_a_word_only_the_cloud_heard_leaves_its_neighbour_audible(online):
    # "I love you": no gap between the local words; "I" was left with no length at all
    out, _ = online.lay_text(words([("I", 0.0, 0.1), ("you", 0.1, 0.3)]), "I love you")
    assert [w["text"] for w in out] == ["I", "love", "you"]
    assert all(w["end"] - w["start"] > 0.01 for w in out) and out[1]["end"] <= out[2]["start"] + 1e-6


def test_cloud_words_before_a_short_first_word_keep_the_order(online):
    # the local model dropped the first three words and put a short one at 0.05: the paid answer was refused
    import transcribe as core
    out, _ = online.lay_text(words([("alpha", 0.05, 0.149), ("bravo", 0.149, 0.486)]), "one two three alpha bravo")
    assert [w["text"] for w in out] == ["one", "two", "three", "alpha", "bravo"]
    assert not [p for p in core.check_doc({"words": out, "language_code": "en"}) if not p.startswith("note:")]


def test_the_recordings_name_stays_on_the_computer(online, tmp_path, monkeypatch):
    wav = tmp_path / "audio16k-Interview with Jane Doe.wav"
    wav.write_bytes(b"RIFF")
    bodies = []
    monkeypatch.setattr(online, "post", lambda url, body, *a: bodies.append(body) or {})
    online.provider_call("openai", wav, "k", "m")
    online.provider_call("groq", wav, "k", "m")
    assert len(bodies) == 2 and all(b"Jane" not in b and b'filename="audio.wav"' in b for b in bodies)


# --- translation ------------------------------------------------------------------------------------------------------

def test_a_null_or_a_double_translation_is_not_a_subtitle(tr):
    got, probs = tr.parse(json.dumps({"phrases": [
        {"id": "p001", "text": None}, {"id": "p002", "text": "eins"}, {"id": "p002", "text": "zwei"}, {"id": "p003", "text": "drei"}]}),
        ["p001", "p002", "p003"])
    assert got == {"p003": "drei"} and any("p001" in p for p in probs) and any("p002" in p for p in probs)


# --- the narration ----------------------------------------------------------------------------------------------------

def narrated(voice, project, tmp_path, capsys):
    own_voice(voice)
    e = script(project, TEXT1)
    turn_on(e)
    voice.fake.tts = [(tts_answer(tmp_path, TEXT1, WORDS1, 2.5), {})]
    assert call(voice, "run", e, "--yes", "--plan", plan_id(voice, e, capsys)) == 0
    return e


@needs_ffmpeg
def test_a_rebuild_keeps_the_cuts_made_in_the_narration(voice, project, tmp_path, capsys):
    e = narrated(voice, project, tmp_path, capsys)
    cut = read(e / "cut.json")
    whole = cut["ranges"]
    assert len(whole) == 1
    assert call(voice, "build", e) == 0 and read(e / "cut.json")["ranges"] == whole  # its own range is renewed
    cut["ranges"] = [{"source": "narration", "start": 0.0, "end": 0.6, "beat": "hook"},
                     {"source": "narration", "start": 0.9, "end": 1.4, "beat": "point"}]
    write_json(e / "cut.json", cut)
    assert call(voice, "build", e) == 0
    assert read(e / "cut.json")["ranges"] == cut["ranges"]


@needs_ffmpeg
def test_a_range_without_a_source_still_means_the_camera_after_the_narration_came(voice, project, tmp_path, capsys):
    make_video(project / "cam.mp4", 180, 320, 4.0)
    e = project / "edit" / "v1"
    write_json(e / "cut.json", {"sources": {"camera": {"file": "cam.mp4"}}, "ranges": [{"start": 1, "end": 3}]})
    narrated(voice, project, tmp_path, capsys)
    assert read(e / "cut.json")["ranges"] == [{"start": 1, "end": 3, "source": "camera"}]


def test_a_sign_written_apart_keeps_its_sound(voice):
    # "50 %": the percent is spoken 0.2-0.9 s, the narration was cut at 0.2
    al = {"characters": list("50 %"), "character_start_times_seconds": [0.0, 0.1, 0.2, 0.25],
          "character_end_times_seconds": [0.1, 0.2, 0.25, 0.9]}
    got, _ = voice.words_for("50 %", al)
    assert got == [{"text": "50 %", "start": 0.0, "end": 0.9}]


@needs_ffmpeg
def test_two_videos_in_a_row_do_not_spend_the_same_credits(voice, project, tmp_path, capsys):
    # the account shows a charge minutes later: the second run must count what the first one has just spent
    own_voice(voice)
    voice.fake.balance = 20  # and it stays 20
    for n, sent in (("v1", 1), ("v2", 1)):
        e = project / "edit" / n
        write_json(e / "voice_script.json", {"voice": "me", "language": "ru", "blocks": [{"id": "b1", "text": TEXT1}]})
        turn_on(e)
        pid = plan_id(voice, e, capsys)
        voice.fake.tts = [(tts_answer(tmp_path, TEXT1, WORDS1, 2.5), {})]
        code = call(voice, "run", e, "--yes", "--plan", pid)
        assert len(voice.fake.paid()) == sent
    assert "credits left" in str(code)


def test_the_same_block_twice_is_priced_once(voice, project, capsys):
    own_voice(voice)
    e = script(project, TEXT1, TEXT1, context=False)
    plan_id(voice, e, capsys)
    assert read(e / "voice_gen.json")["plan"]["credits_max"] == len(TEXT1)


@needs_ffmpeg
def test_a_pcm_block_without_timings_is_recovered_as_pcm(voice, project, tmp_path, capsys, monkeypatch):
    own_voice(voice)
    e = script(project, TEXT1, output_format="pcm_24000")
    turn_on(e)
    pid = plan_id(voice, e, capsys)
    voice.fake.tts = [ConnectionResetError("reset")]
    assert call(voice, "run", e, "--yes", "--plan", pid) == 2
    raw = tmp_path / "a.pcm"
    ffmpeg("-f", "lavfi", "-i", "sine=f=300:d=2.5:sample_rate=24000", "-ac", "1", "-f", "s16le", raw)
    real = voice.ro.open_url

    def pcm(req, timeout, allowed=None):
        r = real(req, timeout, allowed)
        if req.full_url.endswith("/audio"):
            r.headers = {"content-type": "audio/pcm"}
        return r
    monkeypatch.setattr(voice.ro, "open_url", pcm)
    voice.fake.history = {"hist0000good": ({"history_item_id": "hist0000good", "voice_id": VOICE_ID, "text": TEXT1,
                                            "output_format": "pcm_24000"}, raw.read_bytes())}
    import transcribe
    monkeypatch.setattr(transcribe, "load_model", lambda *a: None)
    monkeypatch.setattr(transcribe, "words_of", lambda *a, **k: ("ru", TEXT1, [
        {"text": t, "start": a, "end": b, "type": "word"} for t, a, b in WORDS1]))
    assert call(voice, "recover", e, "b1", "--history", "hist0000good") == 0
    at = next(iter(read(e / "voice_gen.json")["attempts"].values()))
    assert at["state"] == "saved" and read(e / at["words"])["duration"] == pytest.approx(2.5, abs=0.05)


@pytest.mark.parametrize("args", [("list",), ("use", VOICE_ID, "--name", "me", "--consent", "own")])
def test_no_connection_is_a_message(voice, monkeypatch, args):
    monkeypatch.setattr(voice.ro, "open_url", lambda *a, **k: (_ for _ in ()).throw(urllib.error.URLError("no route")))
    assert "ElevenLabs" in str(call(voice, *args))


# --- the cut-out ------------------------------------------------------------------------------------------------------

@pytest.fixture
def server(project, monkeypatch):
    monkeypatch.syspath_prepend(str(ADDON))
    import matte_server
    monkeypatch.setattr(matte_server, "HOST", "box")
    return matte_server


def test_a_dropped_download_keeps_the_cut_out_that_worked(server, tmp_path, monkeypatch):
    dst, src = tmp_path / "person.webm", tmp_path / "in"
    dst.write_bytes(b"good")
    src.mkdir()
    answers = iter(["/tmp/matte.abcdefgh\n", "", '{"frames": 3}\n'])
    monkeypatch.setattr(server, "ssh", lambda *a, **k: SimpleNamespace(returncode=0, stdout=next(answers), stderr=""))

    class Proc:
        def __init__(self, args, **k):
            self.args, self.returncode, self.stdout = args, 0, SimpleNamespace(close=lambda: None)

        def communicate(self, timeout=None):
            return b"", b""

        def wait(self, timeout=None):
            return 0

        poll = wait
    monkeypatch.setattr(server.subprocess, "Popen", Proc)

    def scp(cmd, **k):
        with open(cmd[-1], "wb") as f:  # half the file, then the line drops
            f.write(b"ha")
        return SimpleNamespace(returncode=1, stderr=b"lost connection")
    monkeypatch.setattr(server.subprocess, "run", scp)
    eng = server.Server.__new__(server.Server)
    eng.model, eng.rdir = "u2net_human_seg", None
    with pytest.raises(server.Fail):
        eng.run(src, 30, 60, 60, dst)
    assert dst.read_bytes() == b"good" and [p.name for p in tmp_path.glob("*.webm")] == ["person.webm"]


@pytest.mark.skipif(not shutil.which("sh"), reason="needs a POSIX shell")
def test_a_lost_frame_on_the_server_stops_the_cut_out(server, tmp_path):
    # 3 frames in, 2 out: packed as they are, the figure runs ahead of the video from the gap on
    for d, names in (("in", ["1.jpg", "2.jpg", "3.jpg"]), ("out", ["1.png", "3.png"])):
        (tmp_path / d).mkdir()
        for n in names:
            (tmp_path / d / n).write_bytes(b"x")
    job = server.remote_job("/tmp/matte.abcdefgh", "u2net_human_seg", 30, 60, 60)
    line = next((x for x in job.splitlines() if "ls in" in x), "true")  # the check alone: no rembg on the test machine
    run = lambda: subprocess.run(["sh", "-c", line], cwd=tmp_path, capture_output=True, text=True)  # noqa: E731
    r = run()
    assert r.returncode in server.JOB_ERR and "2 of 3" in " ".join(r.stderr.split())  # wc pads its number on macOS
    (tmp_path / "out" / "2.png").write_bytes(b"x")
    assert run().returncode == 0


def test_a_lost_frame_on_this_computer_stops_the_cut_out(project, tmp_path, monkeypatch):
    import matte
    src = tmp_path / "in"
    src.mkdir()
    for k in (1, 2, 3):
        (src / f"{k:05d}.jpg").write_bytes(b"x")

    def rembg(cmd, **k):
        for k in (1, 3):
            (tmp_path / "out" / f"{k:05d}.png").write_bytes(b"x")
        return SimpleNamespace(returncode=0, stdout='{"frames": 2}', stderr="")
    monkeypatch.setattr(matte.subprocess, "run", rembg)
    monkeypatch.setattr(matte, "run", lambda *a, **k: None)
    monkeypatch.setattr(matte, "free_mb", lambda: None)
    monkeypatch.setattr(matte.os, "putenv", lambda *a: None)
    eng = matte.Local.__new__(matte.Local)
    eng.model, eng.lock, eng.rembg = "u2net_human_seg", project / "edit" / ".matte", "rembg"
    with pytest.raises(matte.Fail, match="2 of 3"):
        eng.run(src, 30, 60, 60, tmp_path / "x.webm")


# --- keys and settings ------------------------------------------------------------------------------------------------

def test_a_key_pasted_without_a_name_is_not_printed(tmp_path):
    (tmp_path / "keys.env").write_text("sk-dummy-pasted-value==\nFAL_KEY=abcdefghijklmnop\n", encoding="utf-8")
    r = run_script("reels_online.py", "keys", "list", env=home_env(tmp_path), scripts=ADDON)
    assert "sk-dummy" not in r.stdout + r.stderr and "FAL_KEY" in r.stdout and "1 more line" in r.stdout


def test_a_keys_file_in_another_encoding_does_not_stop_local_editing(project, tmp_path):
    # Windows PowerShell writes UTF-16 with ">": every command of the plugin ended in a traceback
    f = tmp_path / "keys.env"
    f.write_bytes("FAL_KEY=abcdefghijklmnop\n".encode("utf-16"))
    env = home_env(tmp_path)
    write_json(project / "edit" / "4821" / "reel.json", {"use_broll": True, "use_online_footage": True})
    write_json(project / "it-reelsmaker.json", {"online_scripts": str(ADDON)})
    r = run_script("reelcfg.py", "show", "edit/4821", cwd=project, env=env)
    assert "keys.env" in r.stderr and "UTF-8" in r.stderr
    before = f.read_bytes()  # changing it would write over keys nobody could read
    r = run_script("reels_online.py", "keys", "remove", "FAL_KEY", env=env, scripts=ADDON, check=False)
    assert r.returncode != 0 and "Traceback" not in r.stderr and f.read_bytes() == before


def test_link_reads_a_settings_file_saved_by_notepad(project, tmp_path):
    (project / "it-reelsmaker.json").write_text('{"face_model": "m.onnx"}', encoding="utf-8-sig")
    run_script("reels_online.py", "link", "--project", project, cwd=project, env=home_env(tmp_path), scripts=ADDON)
    doc = json.loads((project / "it-reelsmaker.json").read_text(encoding="utf-8-sig"))
    assert doc["face_model"] == "m.onnx" and doc["online_scripts"]


# --- the release check ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("code", ["import json, requests\n", "from http import client\n", "if 1:\n    import os, socket as s\n"])
def test_the_core_has_no_network_import_in_any_form(tmp_path, monkeypatch, code):
    errors, _ = fake_core(tmp_path, monkeypatch, {"scripts/run.py": code.encode()})
    assert any("scripts/run.py" in e and "network" in e for e in errors), errors


def test_a_file_in_another_encoding_is_named(tmp_path, monkeypatch):
    errors, _ = fake_core(tmp_path, monkeypatch, {"references/note.md": "café".encode("latin-1")})
    assert any("references/note.md" in e and "UTF-8" in e for e in errors), errors


def test_the_first_private_term_counts_in_a_file_saved_by_notepad(tmp_path):
    import sys
    f = tmp_path / "terms.txt"
    f.write_text("CORE_FORB" + "IDDEN\n", encoding="utf-8-sig")
    r = subprocess.run([sys.executable, str(CHECK), "--private-terms", str(f)], cwd=CHECK.parents[1], capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 1 and "tools/check_release.py: private term" in r.stdout
