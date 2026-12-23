"""Money, consent and the person's own work in the online add-on (review 2026-12-23). No network: the services are
replaced by canned answers, and every test counts what would have been sent."""
import json
import re
from types import SimpleNamespace

import pytest

from conftest import generate, needs_ffmpeg, run_script, write_json
from test_plan import captions, plan_project
from test_review_2026_12_19_addon import gen, read  # noqa: F401
from test_review_2026_12_23_addon import new_insert
from test_transcribe import late_audio_video
from test_transcribe_online import KEY, LOCAL, TEXT, foreign_transcript, local_transcript, online, run  # noqa: F401
from test_translate_online import answer_for, shaped, tr  # noqa: F401
from test_translate_online import run as translate

YES_KEYS = {"transcription_provider": "openai", "transcription_fallback": "groq", "translation_provider": "gemini",
            "generate_now": True, "generate_voice_now": True}


# --- a yes is for one video ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("preset_from", ["this version", "an older version"])
def test_a_series_preset_carries_the_look_not_the_yes_to_paid_services(online, tr, project, monkeypatch, preset_from):
    # the person let one video's sound go to a cloud service; the next video of the series is another client's
    e = project / "edit" / "4821"
    write_json(e / "reel.json", {"subtitles": "plate", "use_code_scenes": True, **YES_KEYS})
    r = run_script("reelcfg.py", "preset", "save", "weekly", "--from", "edit/4821", cwd=project)
    preset = project / "presets" / "weekly.json"
    if preset_from == "this version":
        assert not set(YES_KEYS) & set(read(preset)["settings"])
        assert "transcription_provider (a yes" in r.stdout
    else:
        write_json(preset, {**read(preset), "settings": read(e / "reel.json")})
    write_json(project / "edit" / "4822" / "reel.json", {"translation_provider": "openai"})  # this video's own yes stays
    r = run_script("reelcfg.py", "preset", "use", "weekly", "edit/4822", cwd=project)
    assert read(project / "edit" / "4822" / "reel.json") == {"translation_provider": "openai", "subtitles": "plate",
                                                             "use_code_scenes": True, "finish": {"corner": False, "end": None}}
    assert not online.approved(project / "edit" / "4822", "openai") and online.fallback_name(project / "edit" / "4822", "openai") is None
    if preset_from == "an older version":
        assert "not taken from the preset" in r.stdout and "generate_now" in r.stdout


# --- paid generation: the yes is to the clips and the price shown ----------------------------------------------------------

@pytest.fixture
def order(gen, tmp_path, monkeypatch):
    """One insert ready to be ordered; -> (genfootage, the plan file, what was sent, the order's run)."""
    monkeypatch.delenv("REELS_OFFLINE", raising=False)
    monkeypatch.setattr(gen, "build_prompt", lambda g, *a: g.get("action", "a pool"))
    plan = write_json(tmp_path / "visual_plan.json", {"inserts": [new_insert("b01")]})
    sent = []

    def submit(endpoint, payload, key):
        sent.append(payload)
        return {"request_id": f"r{len(sent)}", "status_url": "https://queue.fal.run/s", "response_url": "https://queue.fal.run/r"}
    monkeypatch.setattr(gen, "fal_submit", submit)
    monkeypatch.setattr(gen, "finish_job", lambda *a: None)

    def go(yes, pid=None):
        try:
            gen.cmd_run(SimpleNamespace(edit="4821", yes=yes, plan=pid))
        except SystemExit as ex:
            return ex.code
    return gen, plan, sent, go


def change(plan, **fields):
    doc = read(plan)
    for i in doc["inserts"]:
        i.update({k: v for k, v in fields.items() if k != "gen"})
        i["gen"].update(fields.get("gen", {}))
    write_json(plan, doc)


@pytest.mark.parametrize("since", ["another clip", "a longer clip", "another prompt", "nothing"])
def test_the_yes_is_to_the_clips_and_the_price_that_were_shown(order, capsys, since):
    gen, plan, sent, go = order
    assert go(yes=False) == 3 and not sent  # the price, nothing done: not a success code
    said = capsys.readouterr().out
    pid = re.search(r"--plan (\w+)", said).group(1)
    assert "$0.40" in said
    if since == "another clip":
        write_json(plan, {"inserts": read(plan)["inserts"] + [new_insert("b02")]})
    elif since == "a longer clip":
        change(plan, gen={"seconds": 8})
    elif since == "another prompt":
        change(plan, gen={"action": "a street"})
    code = go(True, pid)
    if since == "nothing":
        assert code is None and len(sent) == 1
    else:
        assert code == 3 and not sent and "ask the person again" in capsys.readouterr().out
        assert go(True) == 3 and not sent  # a bare --yes names no price


@pytest.mark.parametrize("while_waiting,said", [({"status": "skipped"}, "declined"), ({"gen": {"seconds": 8}}, "changed")])
def test_an_insert_declined_or_changed_while_the_one_before_is_made_is_not_paid_for(order, monkeypatch, capsys, while_waiting, said):
    gen, plan, sent, go = order
    write_json(plan, {"inserts": [new_insert("b01"), new_insert("b02")]})

    def first_is_made(e, i, key):
        doc = read(plan)
        doc["inserts"][1].update({k: v for k, v in while_waiting.items() if k != "gen"})
        doc["inserts"][1]["gen"].update(while_waiting.get("gen", {}))
        write_json(plan, doc)
    monkeypatch.setattr(gen, "finish_job", first_is_made)
    generate(gen)
    assert len(sent) == 1 and "job" not in read(plan)["inserts"][1]["gen"]
    assert f"b02: {said}" in capsys.readouterr().err


def test_a_finished_order_put_back_to_pending_is_explained(order, tmp_path, capsys):
    # it printed nothing and ended with 0: neither the clip that is already paid for nor the way to a new one was named
    gen, plan, sent, go = order
    change(plan, gen={"job": {"provider": "fal", "request_id": "r-old", "status": "DONE", "model": "veo3.1-fast"}})
    go(yes=False)
    said = capsys.readouterr().out
    assert not sent and "b01" in said and "already paid for" in said and "delete gen.job" in said


# --- the answer that is already paid for --------------------------------------------------------------------------------------

def paid_calls(online, monkeypatch, answer=None):
    calls = []
    monkeypatch.setattr(online, "openai_call", lambda *a, **k: calls.append(a) or (answer or {"text": TEXT}))
    return calls


@needs_ffmpeg
@pytest.mark.parametrize("again", [(), ("--yes",), ("--force", "--yes")])
def test_a_run_broken_off_after_the_answer_came_does_not_pay_twice(online, project, monkeypatch, capsys, again):
    late_audio_video(project / "IMG_4821.MOV")
    f = local_transcript(project)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    calls = paid_calls(online, monkeypatch)
    with monkeypatch.context() as m:  # Ctrl+C, a closed laptop: the answer is on the disk, the transcript is not made yet
        m.setattr(online, "lay_text", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            online.main(["edit/4821", "IMG_4821.MOV", "--provider", "openai", "--yes"])
    assert len(calls) == 1
    assert run(online, *again) == 0 and len(calls) == 1
    assert read(f)["model"].startswith("openai") and "nothing is sent or paid" in capsys.readouterr().out
    assert run(online, "--yes", "--force") == 0 and len(calls) == 2  # asked for again on purpose, the answer was used
    assert run(online, "--yes", "--prompt", "names: Acme") == 0 and len(calls) == 3  # another request, another answer


@needs_ffmpeg
def test_an_answer_for_other_sound_is_not_taken(online, project, monkeypatch):
    late_audio_video(project / "IMG_4821.MOV")
    local_transcript(project)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    calls = paid_calls(online, monkeypatch)
    assert run(online, "--yes") == 0
    raw = project / "edit" / "4821" / "transcripts" / "IMG_4821.openai.raw.json"
    doc = read(raw)
    write_json(raw, {**doc, "request": {**doc["request"], "audio": "0" * 40, "taken": False}})
    (project / "edit" / "4821" / "transcripts" / "IMG_4821.json").unlink()
    assert run(online, "--yes") == 0 and len(calls) == 2


# --- whose sound goes out ------------------------------------------------------------------------------------------------------

def another_recording(project, pitch=880):
    """camera2/IMG_4821.MOV: another client's recording with the same file name."""
    from conftest import ffmpeg
    f = project / "camera2" / "IMG_4821.MOV"
    f.parent.mkdir()
    ffmpeg("-f", "lavfi", "-i", "color=c=gray:size=360x640:rate=30:duration=3", "-f", "lavfi", "-i",
           f"sine=frequency={pitch}:duration=3", "-c:a", "aac", "-pix_fmt", "yuv420p", f)
    return f


@needs_ffmpeg
def test_the_sound_sent_is_this_runs_own_whatever_another_run_does_with_the_name(online, project, monkeypatch):
    # two cameras, one file name: another run (--force) put the other recording's sound under the shared name while this
    # one was recognizing locally, and the other person's voice went to the provider
    late_audio_video(project / "IMG_4821.MOV")
    local_transcript(project)
    other = another_recording(project)
    e = project / "edit" / "4821"
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    seen = []
    monkeypatch.setattr(online, "openai_call", lambda wav, *a, **k: seen.append(wav.read_bytes()) or {"text": TEXT})
    real = online.local_words

    def meanwhile(*a):
        seen.append((e / "audio16k-IMG_4821.wav").read_bytes())
        online.core.cmd_audio(SimpleNamespace(edit="edit/4821", source=str(other), force=True))
        assert (e / "audio16k-IMG_4821.wav").read_bytes() != seen[0]
        return real(*a)
    monkeypatch.setattr(online, "local_words", meanwhile)
    assert run(online, "--yes") == 0
    assert seen[1] == seen[0]


@needs_ffmpeg
def test_a_name_taken_while_the_run_waited_stops_it(online, project, monkeypatch):
    # both runs started on an empty folder: the first check found nothing, and the second recording's sound was laid
    # under the first one's name
    late_audio_video(project / "IMG_4821.MOV")
    other = another_recording(project)
    import contextlib
    real = online.locked

    @contextlib.contextmanager
    def after_the_other_run(p, **kw):
        if not (project / "edit" / "4821" / "audio16k-IMG_4821.wav").exists():
            online.core.cmd_audio(SimpleNamespace(edit="edit/4821", source=str(other), force=False))
        with real(p, **kw):
            yield
    monkeypatch.setattr(online, "locked", after_the_other_run)
    monkeypatch.setattr(online, "openai_call", lambda *a, **k: pytest.fail("sent"))
    assert "another recording" in str(run(online, "--yes"))


# --- the person's own work -------------------------------------------------------------------------------------------------------

def tree(folder):
    return {str(f.relative_to(folder)): f.read_bytes() for f in sorted(folder.rglob("*")) if f.is_file()}


def translated(tr, project, monkeypatch):
    e = plan_project(project)
    monkeypatch.setenv("OPENAI_API_KEY", "k" * 20)
    monkeypatch.setattr(tr, "post", lambda u, body, h, t, a: shaped("openai", answer_for(json.loads(body)["input"])))
    assert translate(tr, "--provider", "openai", "--yes") == 0
    return e


@pytest.mark.parametrize("recut,args,code", [("another word", ("--price",), 0), ("another word", (), 3), ("other times", ("--price",), 0)])
def test_asking_the_price_of_a_translation_changes_no_file(tr, project, monkeypatch, capsys, recut, args, code):
    # after a re-cut the estimate emptied the translations whose phrases had changed: the hand-made ones were lost
    e = translated(tr, project, monkeypatch)
    cap = captions()
    if recut == "another word":
        cap["words"][1]["text"] = "tomorrow"
    for w in cap["words"]:
        w["start"], w["end"] = round(w["start"] + 0.5, 3), round(w["end"] + 0.5, 3)
    write_json(e / "captions.json", cap)
    before = tree(e)
    monkeypatch.setattr(tr, "post", lambda *a: pytest.fail("sent"))
    assert translate(tr, "--provider", "openai", *args) == code
    assert tree(e) == before
    assert ("1 phrase(s)" if recut == "another word" else "translated already") in capsys.readouterr().out


@needs_ffmpeg
def test_the_transcript_in_use_stays_when_the_cloud_refuses(online, project, monkeypatch, capsys):
    # a transcript made elsewhere and corrected by hand stepped aside for the local one, the service then refused, and the
    # edit went on with the raw local words without a word about it
    late_audio_video(project / "IMG_4821.MOV")
    f = foreign_transcript(project, "corrected by hand", rows=[("Hand-made", 1.1, 1.4), *LOCAL[1:]])
    before = f.read_bytes()
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setattr(online.core, "cmd_full", lambda a: local_transcript(project))

    def down(*a, **k):
        raise online.NoService("503")
    monkeypatch.setattr(online, "openai_call", down)
    assert run(online, "--yes") == 2
    assert f.read_bytes() == before and "stays as it was" in capsys.readouterr().err
    assert read(f.with_name("IMG_4821.local.json"))["model"].startswith("faster-whisper")
    # and when the cloud answers, the way to it is named
    monkeypatch.setattr(online, "openai_call", lambda *a, **k: {"text": TEXT})
    f.with_name("IMG_4821.local.json").unlink()
    assert run(online, "--yes") == 0 and "kept as IMG_4821.prev.json" in capsys.readouterr().err
    assert f.with_name("IMG_4821.prev.json").read_bytes() == before
