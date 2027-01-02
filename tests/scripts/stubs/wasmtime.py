"""A stand-in for wasmtime in tests: no WebAssembly. It answers the calls tinyasr.py makes, through a memory of bytes, as the
real program does: everything goes in and out as an address. What it "hears" is told by the sound itself: each stretch of a
constant level is a word, number 1 for a level of 0.1, 2 for 0.2, ... (SAYS), so a test sees which sound was handed over, and
where it began."""
import json
import struct

SAYS = {1: "\u0447\u0430\u0442", 2: "\u0434\u0436\u0438", 3: "\u043f\u0438", 4: "\u0442\u0438", 5: "hello", 6: "\u044d\u043f\u0441\u0442\u043e\u0440\u0430",
        7: "\u0437\u0443\u043c", 8: "\u043f\u0440\u0438\u0432\u0435\u0442", 9: "far"}
FAR = 9          # a word said far from the microphone: the careful hearing (weighed 4) passes over it, the quick one does not
LANGUAGE = "ru"  # what the language detector answers; "" when it hears no speech
HINTS = []       # the names each recognition was given
RATE = 16000


class Config:
    wasm_relaxed_simd = False


class Engine:
    def __init__(self, config):
        assert config.wasm_relaxed_simd, "the program needs relaxed SIMD"


class Store:
    def __init__(self, engine):
        pass


class Module:
    def __init__(self, engine, program):
        pass


class ValType:
    f64 = staticmethod(lambda: "f64")


class FuncType:
    def __init__(self, params, results):
        pass


class Func:
    def __init__(self, store, kind, call):
        pass


class Memory:
    def __init__(self):
        self.data = bytearray(64)

    def data_len(self, store):
        return len(self.data)

    def write(self, store, content, at):
        self.data[at:at + len(content)] = content

    def read(self, store, start, stop):
        return self.data[start:stop]


class Instance:
    def __init__(self, store, module, imports):
        self.memory, self.works, self.taken = Memory(), {}, {}

    def exports(self, store):
        names = [n for n in dir(self) if n.startswith(("tinyasr_", "tinylid_"))]
        return {"memory": self.memory, **{n: getattr(self, n) for n in names}}

    def text(self, at):
        return bytes(self.memory.data[at:self.memory.data.index(0, at)]).decode("utf-8")

    def tinyasr_alloc(self, store, size):
        at = len(self.memory.data)
        self.memory.data += b"\xff" * size  # not zeros: a text without its ending zero would run on
        self.taken[at] = size
        return at

    def tinyasr_dealloc(self, store, at, size):
        assert self.taken.pop(at) == size

    def tinyasr_load(self, store, *args):
        return 1

    def tinylid_load(self, store, *args):
        return 1

    def tinylid_set_vad(self, store, *args):
        return 0

    def tinylid_detect(self, store, model, at, count, candidates, answer, size, p):
        if not LANGUAGE:
            return 0
        self.memory.write(store, LANGUAGE.encode() + b"\0", answer)
        return 1

    def tinyasr_file_new(self, store, model, code, weighed, trouble, size):
        self.works[7] = {"sound": [], "language": self.text(code), "out": [], "weighed": weighed}
        HINTS.append("")
        return 7

    def tinyasr_file_set_context(self, store, work, names, a, b, c):
        assert not self.works[work]["sound"], "the names go in before the sound"
        HINTS[-1] = self.text(names)

    def tinyasr_file_push(self, store, work, at, count):
        self.works[work]["sound"] += struct.unpack(f"<{count}f", self.memory.data[at:at + 4 * count])

    def tinyasr_file_finish(self, store, work):
        sound, words, i = self.works[work]["sound"], [], 0
        level = lambda x: round(abs(x) * 10)
        while i < len(sound):
            j = i
            while j < len(sound) and level(sound[j]) == level(sound[i]):
                j += 1
            if level(sound[i]) in SAYS and (level(sound[i]) != FAR or self.works[work]["weighed"] == 1):
                words.append({"text": SAYS[level(sound[i])], "start": i / RATE, "end": j / RATE})
            i = j
        self.works[work]["out"] = [words]

    def tinyasr_file_next(self, store, work):
        out = self.works[work]["out"]
        if not out:
            return 0
        said = json.dumps(out.pop(0), ensure_ascii=False).encode("utf-8") + b"\0"
        at = self.tinyasr_alloc(store, len(said))
        self.memory.write(store, said, at)
        return at

    def tinyasr_file_free(self, store, work):
        del self.works[work]
