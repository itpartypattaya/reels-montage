# -*- coding: utf-8 -*-
"""TinyASR: the recognizer transcribe.py uses for Russian, and for English where there is no faster-whisper. A small speech model (40 MB with everything it
needs, about 0.3 GB of memory) that gives every word with its time.

It is a module, not a command. The project is dkaraush/tinyasr on GitHub (Apache-2.0). Its program is WebAssembly: the
wasmtime package runs it inside this process, and all it is given is a clock. It sees no files and no network.

The plugin does not download the four files: references/speech.md has the commands. They lie in FOLDER, and each one is
checked by its size and sum before it is used, so a broken download or another version stops here with its name.

What it cannot do: it hears one language at a time, and it does not say how sure it is of a word. A short piece cut out of
speech it hears badly alone: 15 % of the words differ from the whole recording's, 5 % with 1.5-6 s of speech before it
(57 pieces of 2-4.5 s, 2027-01-02). So words() of a piece takes LEAD seconds more in front (transcribe.py snip).
"""
import array, gzip, hashlib, importlib.util, json, sys, time, wave
from pathlib import Path

FOLDER = Path.home() / ".config" / "it-reelsmaker" / "models" / "tinyasr"
LANGUAGES = ("ru", "en")  # measured on real recordings; the speech file knows Ukrainian too, nobody has checked it here
FIRST = ("ru",)           # where it is the better one: in English it made twice the mistakes of faster-whisper medium
VERSION = "c2e03f2"       # the version of the project these four files are from
LABEL = f"tinyasr {VERSION}"
PROGRAM, SPEECH, VOICE, WHICH = "tinyasr-relaxed.wasm", "en-ru-uk.tzf.gz", "silero_vad.onnx.gz", "tinylid.bin.gz"
FILES = {  # name: (bytes, sha256)
    PROGRAM: (881_201, "02f5b68c069a71596817992adfdfeb1657e979b39fdb9463c48ecbef7acf1e1d"),
    SPEECH: (33_400_935, "5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53"),
    VOICE: (1_936_861, "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13"),
    WHICH: (3_878_012, "3c5a84e8ef21c8245f07a9fe1f3ea2c0bf1366b2a2db7ecc26668d491ecf8e79"),
}
INSTALL = ("pip install wasmtime, then the four model files (40 MB, once) with the commands in references/speech.md, "
           "section \"Install\"")
RATE = 16000
BLOCK = 5 * RATE    # samples handed over at a time: an hour of sound is never in memory whole
WEIGHED, QUICK = 4, 1  # how many readings are compared. With 4 fewer words are wrong, and only so it listens to the names;
                    # but a difficult recording loses whole phrases, which it hears with 1. So the holes are heard again
HOLE = 1.5          # seconds without a word that are heard again
LEAD, TAIL = 2.0, 1.0  # seconds of sound taken before and after a piece: the word after it is heard whole, and so left out
DETECT = 60         # seconds of sound the language is told by


def missing():
    """What is not here yet: a list of names, empty when TinyASR can work."""
    out = [] if importlib.util.find_spec("wasmtime") else ["the wasmtime package"]
    return out + [n for n in FILES if not (FOLDER / n).is_file()]


def read_file(name):
    size, total = FILES[name]
    raw = (FOLDER / name).read_bytes()
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != total:
        sys.exit(f"{FOLDER / name} is not the file this version needs (a download that broke off, or another version): "
                 f"delete it and download it again, references/speech.md, section \"Install\"")
    return gzip.decompress(raw) if name.endswith(".gz") else raw


def blocks(wav, start=0.0, end=None):
    """The sound of a 16 kHz mono 16-bit WAV from start to end, as blocks of 32-bit floats."""
    with wave.open(str(wav), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            sys.exit(f"{wav}: expected 16 kHz mono 16-bit audio")
        total = w.getnframes()
        first = min(total, max(0, int(start * RATE)))
        last = total if end is None else min(total, int(end * RATE))
        w.setpos(first)
        while first < last:
            raw = array.array("h", w.readframes(min(BLOCK, last - first)))
            if not raw:  # the header promises more than the file holds
                return
            if sys.byteorder == "big":
                raw.byteswap()
            first += len(raw)
            yield array.array("f", [x / 32768 for x in raw])


class Recognizer:
    def __init__(self):
        import wasmtime
        config = wasmtime.Config()
        config.wasm_relaxed_simd = True
        engine = wasmtime.Engine(config)
        self.store = wasmtime.Store(engine)
        module = wasmtime.Module(engine, read_file(PROGRAM))
        clock = wasmtime.Func(self.store, wasmtime.FuncType([], [wasmtime.ValType.f64()]), time.perf_counter)
        self.inside = wasmtime.Instance(self.store, module, [clock]).exports(self.store)
        self.memory = self.inside["memory"]
        self.trouble = self._call("tinyasr_alloc", 512)
        voice, speech, which = (self._put(read_file(n)) for n in (VOICE, SPEECH, WHICH))
        self.speech = self._call("tinyasr_load", *speech, *voice, self.trouble, 512)
        self.which = self._call("tinylid_load", *which)
        if not self.speech or not self.which or self._call("tinylid_set_vad", self.which, *voice):
            sys.exit(f"TinyASR did not start: {self._text(self.trouble)}")
        for block in (voice, speech, which):  # it keeps copies of its own
            self._call("tinyasr_dealloc", *block)

    def language(self, wav):
        """The language spoken ("ru"), of the many it can tell; "" when it hears no speech."""
        sound = b"".join(b.tobytes() for b in blocks(wav, 0, DETECT))
        block, answer = self._put(sound), self._put(bytes(32))
        found = self._call("tinylid_detect", self.which, block[0], len(sound) // 4, 0, *answer, 0)
        language = self._text(answer[0]) if found == 1 else ""
        self._call("tinyasr_dealloc", *block)
        self._call("tinyasr_dealloc", *answer)
        return language

    def words(self, wav, language, names="", start=0.0, end=None):
        """[{"text", "start", "end", "type"}] with times on the WAV's own timeline. names: the names that may be said, as
        they are written; the model takes some thirty words of them. With start and end, only the words of that piece."""
        with wave.open(str(wav), "rb") as w:
            length = w.getnframes() / RATE
        stop = length if end is None else min(end, length)
        words = self._hear(wav, language, WEIGHED, start, stop, names, tell=end is None)
        edges = [start, *(t for w in words for t in (w["start"], w["end"])), stop]
        for lo, hi in zip(edges[::2], edges[1::2]):
            if hi - lo >= HOLE:
                words += self._hear(wav, language, QUICK, lo, hi)
        return sorted(words, key=lambda w: w["start"])

    def _hear(self, wav, language, weighed, start, end, names="", tell=False):
        """One pass over [start, end), heard with LEAD seconds before it; only its own words are given."""
        begin = max(0.0, start - LEAD)
        code = self._put(language.encode() + b"\0")
        work = self._call("tinyasr_file_new", self.speech, code[0], weighed, self.trouble, 512)
        self._call("tinyasr_dealloc", *code)
        if not work:
            sys.exit(f"TinyASR did not begin: {self._text(self.trouble)}")
        if names:
            hint = self._put(names.encode("utf-8") + b"\0")
            self._call("tinyasr_file_set_context", work, hint[0], 0, 0, 0.0)
            self._call("tinyasr_dealloc", *hint)
        out, told, done = [], 0.0, 0

        def collect():
            while True:
                at = self._call("tinyasr_file_next", work)
                if not at:
                    return
                out.extend(w for w in json.loads(self._text(at)) if w["text"].strip())

        for sound in blocks(wav, begin, end + TAIL):
            block = self._put(sound.tobytes())
            self._call("tinyasr_file_push", work, block[0], len(sound))
            self._call("tinyasr_dealloc", *block)
            collect()
            done += len(sound)
            if tell and done / RATE - told >= 60:
                told = done / RATE
                print(f"  ... {told:.0f} s", file=sys.stderr)
        self._call("tinyasr_file_finish", work)
        collect()
        self._call("tinyasr_file_free", work)
        words = [{"text": w["text"].strip(), "start": round(w["start"] + begin, 3), "end": round(w["end"] + begin, 3), "type": "word"}
                 for w in out]
        return [w for w in words if start <= (w["start"] + w["end"]) / 2 < end]

    def _call(self, name, *values):
        return self.inside[name](self.store, *values)

    def _put(self, content):
        place = self._call("tinyasr_alloc", len(content))
        self.memory.write(self.store, content, place)
        return place, len(content)

    def _text(self, place):
        """A line that ends with a zero, read in blocks: its length is not known, and it may end with the memory."""
        out = bytearray()
        while True:
            block = self.memory.read(self.store, place, min(place + 4096, self.memory.data_len(self.store)))
            end = block.find(0)
            if end >= 0 or not block:
                return bytes(out + block[:max(end, 0)]).decode("utf-8")
            out += block
            place += len(block)
