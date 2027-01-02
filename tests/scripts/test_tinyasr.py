"""TinyASR as the first speech model: which model hears what, the files it needs, pieces, and the names of the lists.
The program itself is a stand-in (tests/scripts/stubs/wasmtime.py): it hears words in the level of the sound."""
import gzip
import hashlib
import json
import sys
import wave
from array import array
from pathlib import Path

import pytest

from conftest import ffmpeg, needs_ffmpeg

STUBS = Path(__file__).resolve().parent / "stubs"
CHAT, GE, PI, TI, HELLO, STORE, ZOOM, HI, FAR = range(1, 10)  # the words of the stand-in


def sound(path, *parts):
    """A WAV of (word number, seconds): 0 is silence."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        for word, seconds in parts:
            w.writeframes(array("h", [int(word * 3276.8)] * int(seconds * 16000)).tobytes())
    return path


@pytest.fixture
def speech(project, tmp_path, monkeypatch):
    """transcribe.py in this process with both stand-ins importable and TinyASR's files in place."""
    monkeypatch.syspath_prepend(str(STUBS))
    for name in ("wasmtime", "faster_whisper"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    import tinyasr
    import transcribe
    folder = tmp_path / "models"
    folder.mkdir()
    files = {}
    for name in tinyasr.FILES:
        raw = gzip.compress(name.encode()) if name.endswith(".gz") else name.encode()
        (folder / name).write_bytes(raw)
        files[name] = (len(raw), hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(tinyasr, "FOLDER", folder)
    monkeypatch.setattr(tinyasr, "FILES", files)
    transcribe.tiny.cache_clear()
    import wasmtime
    yield type("Speech", (), {"folder": folder, "project": project, "wasmtime": wasmtime, "transcribe": transcribe,
                              "run": staticmethod(lambda *args: run(transcribe, monkeypatch, *args)),
                              "doc": staticmethod(lambda f: json.loads((project / "edit" / "4821" / f).read_text(encoding="utf-8")))})
    transcribe.tiny.cache_clear()
    for name in ("wasmtime", "faster_whisper"):
        sys.modules.pop(name, None)


def run(transcribe, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["transcribe.py", *map(str, args)])
    transcribe.main()


TALK = ((0, 1), (HI, .5), (0, .5), (CHAT, .3), (GE, .3), (PI, .2), (TI, .2), (0, 1), (STORE, .8), (0, 1))
DOUBT = ((0, 1), (HI, .5), (0, .5), (ZOOM, .5), (0, 1))  # nothing beside it tells whether it is the program or a lens


@needs_ffmpeg
def test_russian_is_heard_by_tinyasr_without_being_asked_for(speech):
    sound(speech.project / "talk.wav", *TALK)
    speech.run("edit/4821", "talk.wav")
    doc = speech.doc("transcripts/talk.json")
    assert doc["model"].startswith("tinyasr") and doc["language_code"] == "ru"
    assert doc["words"][0]["start"] == pytest.approx(1.0, abs=0.01) and doc["words"][0]["end"] == pytest.approx(1.5, abs=0.01)


@needs_ffmpeg
def test_a_word_after_the_first_block_of_sound_keeps_its_time(speech):
    # the sound is handed over by 5 s: the second block must go on where the first one ended
    sound(speech.project / "talk.wav", (0, 4.8), (HI, .6), (0, 6), (HI, .4), (0, .5))
    speech.run("edit/4821", "talk.wav")
    assert [(round(w["start"], 1), round(w["end"], 1)) for w in speech.doc("transcripts/talk.json")["words"]] == [(4.8, 5.4), (11.4, 11.8)]


@needs_ffmpeg
def test_another_language_goes_to_whisper(speech, monkeypatch):
    sound(speech.project / "talk.wav", *TALK)
    monkeypatch.setattr(speech.wasmtime, "LANGUAGE", "de")
    speech.run("edit/4821", "talk.wav")
    assert speech.doc("transcripts/talk.json")["model"] == "faster-whisper medium int8"
    speech.run("edit/4821", "talk.wav", "--force", "--language", "fr")
    doc = speech.doc("transcripts/talk.json")
    assert doc["model"] == "faster-whisper medium int8" and doc["language_code"] == "fr"


@needs_ffmpeg
def test_english_goes_to_whisper_and_to_tinyasr_only_where_there_is_none(speech, monkeypatch, capsys):
    # an accented talk, 482 words: 14.5 % wrong with TinyASR, 7.3 % with medium
    sound(speech.project / "talk.wav", *TALK)
    monkeypatch.setattr(speech.wasmtime, "LANGUAGE", "en")
    for told in ((), ("--language", "en")):
        speech.run("edit/4821", "talk.wav", "--force", *told)
        doc = speech.doc("transcripts/talk.json")
        assert (doc["model"], doc["language_code"]) == ("faster-whisper medium int8", "en")
    import importlib.util
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None if name == "faster_whisper" else real(name, *a))
    for told in ((), ("--language", "en")):
        speech.run("edit/4821", "talk.wav", "--force", *told)
        assert speech.doc("transcripts/talk.json")["model"].startswith("tinyasr")


@needs_ffmpeg
def test_who_has_only_whisper_goes_on_with_it_and_is_told(speech, capsys):
    sound(speech.project / "talk.wav", *TALK)
    (speech.folder / "en-ru-uk.tzf.gz").unlink()
    speech.run("edit/4821", "talk.wav", "--language", "ru")
    assert speech.doc("transcripts/talk.json")["model"] == "faster-whisper medium int8"
    assert "references/speech.md" in capsys.readouterr().err


@needs_ffmpeg
def test_a_broken_download_is_named_and_not_used(speech):
    sound(speech.project / "talk.wav", *TALK)
    f = speech.folder / "en-ru-uk.tzf.gz"
    f.write_bytes(f.read_bytes()[:-3])
    with pytest.raises(SystemExit, match="en-ru-uk.tzf.gz"):
        speech.run("edit/4821", "talk.wav")
    assert not (speech.project / "edit/4821/transcripts/talk.json").exists()


@needs_ffmpeg
def test_a_transcript_made_by_whisper_before_stays_until_tinyasr_is_asked_for(speech, capsys):
    sound(speech.project / "talk.wav", *TALK)
    speech.run("edit/4821", "talk.wav", "--model", "medium")
    speech.run("edit/4821", "talk.wav")
    assert capsys.readouterr().out.splitlines()[-1].startswith("cached")
    speech.run("edit/4821", "talk.wav", "--model", "tinyasr")
    assert speech.doc("transcripts/talk.json")["model"].startswith("tinyasr")
    speech.run("edit/4821", "talk.wav", "--model", "tinyasr")
    assert capsys.readouterr().out.splitlines()[-1].startswith("cached")


@needs_ffmpeg
def test_names_are_written_as_their_owners_do_and_keep_their_time(speech, capsys):
    sound(speech.project / "talk.wav", *TALK)
    speech.run("edit/4821", "talk.wav")
    words = speech.doc("transcripts/talk.json")["words"]
    assert [w["text"] for w in words] == [speech.wasmtime.SAYS[HI], "ChatGPT", "App", "Store"]
    chat, app, store = words[1:]
    assert (chat["start"], chat["end"]) == (pytest.approx(2.0, abs=.01), pytest.approx(3.0, abs=.01))
    assert app["start"] == pytest.approx(4.0, abs=.01) and app["end"] == store["start"] and store["end"] == pytest.approx(4.8, abs=.01)
    assert chat["heard"] == " ".join(speech.wasmtime.SAYS[k] for k in (CHAT, GE, PI, TI))
    assert "-> ChatGPT" in capsys.readouterr().out, "nothing is changed without a word"


@needs_ffmpeg
def test_a_word_that_may_be_a_name_is_a_question_and_stays(speech, capsys):
    sound(speech.project / "talk.wav", *DOUBT)
    speech.run("edit/4821", "talk.wav")
    assert speech.doc("transcripts/talk.json")["words"][-1]["text"] == speech.wasmtime.SAYS[ZOOM]
    assert "Zoom?" in capsys.readouterr().out


@needs_ffmpeg
def test_a_named_name_is_listened_for_and_is_no_question(speech, capsys):
    sound(speech.project / "talk.wav", *DOUBT)
    speech.run("edit/4821", "talk.wav", "--names", "Zoom, Acme")
    assert speech.wasmtime.HINTS[-1] == "Zoom, Acme"
    assert speech.doc("transcripts/talk.json")["words"][-1]["text"] == "Zoom"
    assert "Zoom?" not in capsys.readouterr().out


@needs_ffmpeg
def test_names_asked_for_later_are_not_answered_from_the_cache(speech):
    sound(speech.project / "talk.wav", *DOUBT)
    speech.run("edit/4821", "talk.wav")
    speech.run("edit/4821", "talk.wav", "--names", "Zoom")
    assert speech.doc("transcripts/talk.json")["words"][-1]["text"] == "Zoom"
    speech.run("edit/4821", "talk.wav", "--spelling", "heard")
    assert speech.doc("transcripts/talk.json")["words"][-1]["text"] == speech.wasmtime.SAYS[ZOOM]


@needs_ffmpeg
def test_a_piece_is_heard_with_the_speech_before_it_and_gives_only_its_own_words(speech):
    # cut out tight, a piece lost or changed 15 % of its words on real recordings; with 1.5 s and more before it, 5 %
    sound(speech.project / "talk.wav", (0, 1), (HI, 3), (STORE, .6), (HI, .6), (0, 3))
    speech.run("snip", "edit/4821", "talk.wav", "--from", "4.0", "--to", "4.6", "--spelling", "heard", "--language", "ru")
    doc = speech.doc("snip/talk_4.00-4.60.json")
    assert [w["text"] for w in doc["words"]] == [speech.wasmtime.SAYS[STORE]]
    assert doc["words"][0]["start"] == pytest.approx(4.0, abs=.01), "on the source's timeline"
    import tinyasr
    given = sum(len(b) for b in tinyasr.blocks(speech.project / "edit/4821/audio16k-talk.wav", 4.0 - tinyasr.LEAD, 4.6 + tinyasr.TAIL)) / 16000
    assert given == pytest.approx(tinyasr.LEAD + .6 + tinyasr.TAIL, abs=.01) and tinyasr.LEAD >= 1.5


@needs_ffmpeg
def test_speech_the_careful_hearing_passes_over_is_heard_again(speech):
    # a talk in a hall, 2027-01-02: 311 of 575 words were missing in four minutes, whole phrases at a time
    sound(speech.project / "talk.wav", (FAR, .5), (0, 2), (HI, .5), (0, 1), (FAR, .5), (0, 1), (HI, .5), (0, 3), (FAR, .5), (0, .4))
    speech.run("edit/4821", "talk.wav")
    said = [(w["text"], round(w["start"], 1)) for w in speech.doc("transcripts/talk.json")["words"]]
    hi = speech.wasmtime.SAYS[HI]
    assert said == [("far", 0.0), (hi, 2.5), ("far", 4.0), (hi, 5.5), ("far", 9.0)], "each once, in order, at its own time"


@needs_ffmpeg
def test_no_model_at_all_says_what_to_install(speech, monkeypatch):
    import importlib.util
    sound(speech.project / "talk.wav", *TALK)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None)
    with pytest.raises(SystemExit, match="wasmtime"):
        speech.run("edit/4821", "talk.wav")


@pytest.mark.parametrize("said, lang, written", [
    ("\u0441\u043a\u0430\u0447\u0430\u0439 \u0438\u0437 \u044d\u043f\u0441\u0442\u043e\u0440\u0430.", "ru", "\u0441\u043a\u0430\u0447\u0430\u0439 \u0438\u0437 App Store."),
    ("\u0441\u043e\u0437\u0432\u043e\u043d\u0438\u043c\u0441\u044f \u0432 \u0437\u0443\u043c\u0435.", "ru", "\u0441\u043e\u0437\u0432\u043e\u043d\u0438\u043c\u0441\u044f \u0432 Zoom."),
    ("\u044d\u0442\u043e \u0437\u0443\u043c \u043e\u0431\u044a\u0435\u043a\u0442\u0438\u0432\u0430", "ru", None),     # the zoom of a lens
    ("\u044d\u0442\u043e \u0431\u044b\u043b\u0430 \u0430\u0444\u0435\u0440\u0430", "ru", None),                     # afera is no offer
    ("we push it to git hub", "en", "we push it to GitHub"),
    ("we push it to git hub", "de", None),                                                                       # no lists for it
])
def test_the_lists_know_a_name_from_an_ordinary_word(said, lang, written):
    import transcribe
    words = [{"text": t, "start": i, "end": i + .5, "type": "word"} for i, t in enumerate(said.split())]
    out, done, _ = transcribe.write_names(words, lang)
    assert " ".join(w["text"] for w in out) == (written or said)
    assert bool(done) == bool(written)
    assert not transcribe.check_doc({"words": out})


def test_a_name_said_in_several_words_is_no_merged_retake():
    # "chat gee pee tee" takes 1.6 s; as the one word ChatGPT it was called a repeat swallowed by the recognizer
    import structure
    import transcribe
    heard = [{"text": t, "start": 1 + i * .4, "end": 1.4 + i * .4, "type": "word"} for i, t in
             enumerate("\u0447\u0430\u0442 \u0434\u0436\u0438 \u043f\u0438 \u0442\u0438".split())]
    after = [{"text": "\u043f\u043e\u043c\u043e\u0433", "start": 2.7, "end": 3.1, "type": "word"}]
    words, _, _ = transcribe.write_names(heard + after, "ru")
    assert words[0]["text"] == "ChatGPT" and words[0]["end"] - words[0]["start"] == pytest.approx(1.6)
    assert not transcribe.check_doc({"words": words})
    assert structure.phrases(words)[0]["suspect"] == []
    stretched = [{**words[0], "end": 9.0}]  # but a repeat inside a name is still seen
    assert transcribe.check_doc({"words": stretched}) and structure.phrases(stretched)[0]["suspect"]
