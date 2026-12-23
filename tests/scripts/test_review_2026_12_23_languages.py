"""Speech in a language written without spaces between words (review 2026-12-23): the recognizer returns it in pieces of
1-2 characters. The subtitles, the phrases and the quotes show a line of text, a full-width mark ends a sentence, and a take
said twice is found as in English. Languages with spaces keep every phrase, subtitle and take they had."""
import argparse
import json
import subprocess

import pytest

import cut
import longform as lf
import structure
import subs
from conftest import make_video, needs_ffmpeg, run_script, write_json
from test_callouts import KIT, needs_node

ZH = "我们/公司/今年/招聘/了/三十/个/工程师。"
RU = "Наша компания наняла тридцать инженеров в этом году."
EN = "Our company hired thirty engineers this year."


def said(text, t=0.2, step=0.25, seg=0):
    """A phrase as the recognizer returns it: pieces marked with / in a script without spaces, words in any other."""
    return [{"text": w, "start": round(t + step * k, 3), "end": round(t + step * k + step * 0.9, 3), "type": "word", "seg": seg}
            for k, w in enumerate(text.split("/") if "/" in text else text.split())]


def srt(tmp_path, words, capsys):
    write_json(tmp_path / "captions.json", {"duration": 60, "segments": [], "words": words})
    subs.cmd_srt(argparse.Namespace(edit=str(tmp_path), lang=None, output=None))
    capsys.readouterr()
    return [b.split("\n", 2)[2].strip() for b in (tmp_path / "subtitles.srt").read_text(encoding="utf-8").strip().split("\n\n")]


@pytest.mark.parametrize("spoken,shown", [
    ("你/知道/为什么/吗？/因为/我们/改变/了/流程。/非常/顺利！/谢谢/大家", ["你知道为什么吗？", "因为我们改变了流程。", "非常顺利！谢谢大家"]),
    ("今日/は/採用/に/ついて/話し/ます。/準備/は/いい/です/か？", ["今日は採用について話します。", "準備はいいですか？"]),
    ("วัน/นี้/เรา/จะ/คุย/กัน", ["วันนี้เราจะคุยกัน"]),
    ("我们/用/Python/写/代码", ["我们用 Python 写代码"]),  # a Latin word keeps its spaces
    ("So today we talk about hiring. First, we check the resume!", ["So today we talk about hiring.", "First, we check the resume!"]),
    ("Сегодня поговорим о найме. Сначала смотрим резюме?", ["Сегодня поговорим о найме.", "Сначала смотрим резюме?"]),
    ("오늘은 채용에 대해 이야기합니다. 준비됐나요?", ["오늘은 채용에 대해 이야기합니다. 준비됐나요?"]),  # Korean is written with spaces
], ids=["zh", "ja", "th", "zh+latin", "en", "ru", "ko"])
def test_the_subtitle_file_reads_as_the_language_is_written(tmp_path, capsys, spoken, shown):
    assert srt(tmp_path, said(spoken, step=0.4), capsys) == shown


def cut_words(project, words):
    e = project / "edit" / "z1"
    make_video(project / "talk.mp4", 180, 320, 4.0)
    write_json(e / "transcripts" / "talk.json", {"language_code": "zh", "words": words})
    write_json(e / "cut.json", {"sources": {"main": "talk.mp4"}, "ranges": [{"source": "main", "start": 0.0, "end": 4.0}],
                                "scale": "none", "balance": False})
    run_script("cut.py", "edit/z1", cwd=project)
    return json.loads((e / "captions.json").read_text(encoding="utf-8"))["words"]


@needs_ffmpeg
@pytest.mark.parametrize("spoken,glued", [(ZH, [None] + [True] * 7), (EN, [None] * 7), (RU, [None] * 8)], ids=["zh", "en", "ru"])
def test_the_rough_cut_tells_the_kit_what_is_written_together(project, spoken, glued):
    words = cut_words(project, said(spoken))
    assert [w.get("glue") for w in words] == glued


@needs_node
@pytest.mark.parametrize("spoken,blocks", [
    ("你/知道/吗？/因为/我们/改变/了", ["你知道吗？", "因为我们改变了"]), ("Did it work? Yes, it did.", ["Did it work?", "Yes, it did."])], ids=["zh", "en"])
def test_the_kit_ends_a_block_at_a_full_width_question_mark(tmp_path, spoken, blocks):
    # the kit's own code from Subtitles.tsx, run as it is; only the import of the short-word rule is left out
    src = (KIT / "kit" / "Subtitles.tsx").read_text(encoding="utf-8")
    code = src[src.index("export type Word ="):src.index("export const SUB_BOTTOM")]
    line = src[src.index("const text = (wlist"):]
    words = said(spoken)
    for w in words[1:] if "/" in spoken else []:
        w["glue"] = True
    (tmp_path / "t.ts").write_text("const noBreak = (_a: string, _b: string) => false;\n" + code + line[:line.index("\n")] + "\n"
                                   f"console.log(JSON.stringify(buildChunks({json.dumps(words)}, 10, 52).map((c) => text(c.words))));\n",
                                   encoding="utf-8")
    r = subprocess.run(["node", str(tmp_path / "t.ts")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == blocks


def takes(*phrases, pause=1.4):
    words, t = [], 0.2
    for p in phrases:
        words += said(p, t)
        t = words[-1]["end"] + pause
    return [(r["kind"], r["confidence"]) for r in structure.retakes(words)]


@pytest.mark.parametrize("first,again", [
    (ZH, "我们/公司/今年/招聘/了/三十/个/工程师，/非常/顺利。"),
    ("採用/の/問題/は/経験/者/が/少ない/こと/です。", "採用/の/問題/は/経験/者/が/とても/少ない/こと/です。"),
    (EN, "Our company hired thirty engineers this year, very smoothly."),
    (RU, "Наша компания наняла тридцать инженеров в этом году, очень быстро.")], ids=["zh", "ja", "en", "ru"])
def test_a_line_said_twice_is_named_in_every_language(first, again):
    assert ("take", "high") in takes(first, again)


@pytest.mark.parametrize("lines", [
    ("我们/公司/今年/招聘/了/三十/个/工程师。", "工程师/的/工资/涨/得/很/快。", "所以/我们/公司/改变/了/面试/流程。"),
    ("大家/好，/今天/聊聊/面试。", "谢/谢，/我们/天/天/都/在/学习。"),  # a doubled character is a word of its own
    ("好/的。", "好/的，/我们/开始。")], ids=["shared names", "doubled", "a short reply"])
def test_lines_that_share_a_word_are_no_takes(lines):
    assert takes(*lines) == []


def test_a_take_left_twice_at_a_join_is_named_in_chinese():
    c = {"ranges": [{"source": "main", "start": 0, "end": 3}, {"source": "main", "start": 5, "end": 8}]}
    words = [{**w, "seg": k, "src": w["start"]} for k, t in ((0, 0.2), (1, 5.2)) for w in said(ZH, t)]
    assert [(k, text) for k, text, _, _ in cut.repeats_at_joins(c, words)] == [(0, "我们公司今年招聘了三十个工程师")]


def test_a_card_finds_its_words_in_a_text_without_spaces():
    # the outline shows the text as it is written, and the agent copies the words from there
    words = said("我们/公司/今年/招聘/了/三十/个/工程师。") + said("所以/面试/流程/完全/不/一样/了。", 4.0)
    s = {"words": words, "terms": [(t, k) for k, w in enumerate(words) for t in lf.terms_of(w["text"])]}
    r, errs, _ = lf.resolve_part(s, {"from_words": "招聘了三十个工程师", "to_words": "流程完全不一样了"}, 60.0)
    assert not errs and (words[r["w0"]]["text"], words[r["w1"]]["text"]) == ("招聘", "了。") and r["first"] == "招聘了三十个工程师。所以"


def test_a_translation_made_before_keeps_its_phrases(tmp_path, capsys):
    # subs/<lang>.json of an earlier version has the phrase with a space between its pieces: its translation is still its own
    write_json(tmp_path / "captions.json", {"duration": 5, "segments": [], "words": said(ZH)})
    write_json(tmp_path / "subs" / "en.json", {"lang": "en", "phrases": [{"src": ZH.replace("/", " "), "text": EN, "id": "p001"}]})
    subs.cmd_phrases(argparse.Namespace(edit=str(tmp_path), lang="en"))
    p, = json.loads((tmp_path / "subs" / "en.json").read_text(encoding="utf-8"))["phrases"]
    assert (p["src"], p["text"]) == (ZH.replace("/", ""), EN)
