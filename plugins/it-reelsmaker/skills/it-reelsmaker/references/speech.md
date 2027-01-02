# Speech: the local models and the names

Step 2 of the process. `transcribe.py` picks the model by the language; the sound never leaves the computer.

| | TinyASR | faster-whisper `medium` |
|---|---|---|
| Used for | Russian; English where faster-whisper is not installed | every other language; Russian while TinyASR is not installed |
| Download, memory | 40 MB, ~0.3 GB | 1.5 GB, 1.3–1.8 GB |
| Words wrong, six phone recordings in Russian, 987 words | 3.6 % (3.2 % with the lists of names) | 6.0 % (5.6 %) |
| Words wrong, English with an accent, a talk, 482 words | 14.5 % | 7.3 % |
| Words left out, a discussion in a hall, Russian, 4 minutes, 498 words | 116 | 57 |
| Pauses glued into a word, of 80 | 1 | 12 |
| Edge of a word more than 0.2 s off the sound | 12–16 % | 29–30 % |
| A phrase said twice | stays twice in the text | is often merged into one stretched word |

The reference text was a cloud recognizer's, so the percentages compare the two models rather than promise an exact figure.

**Speech far from the microphone** (a hall, questions from the audience, a discussion): both models are wrong in about half of the words there, and TinyASR leaves out twice as many. Transcribe with `--model medium`, and say that the text needs a person's ear.

## Install

Ask the person before the download. Once per computer:

1. `pip install wasmtime` into the Python that runs the scripts.
2. The four files of one fixed version of [TinyASR](https://github.com/dkaraush/tinyasr) (Apache-2.0), 40 MB, in a Bash shell (on Windows Git Bash):

```bash
V=https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84
curl -fL --create-dirs --output-dir ~/.config/it-reelsmaker/models/tinyasr --remote-name-all \
  $V/web/tinyasr-relaxed.wasm $V/models/en-ru-uk.tzf.gz $V/models/silero_vad.onnx.gz $V/models/tinylid.bin.gz
```

`doctor.py` says whether all is in place. `transcribe.py` checks the size and the sum of every file before it uses it; a file that fails is named: delete it and run the command again. The program is WebAssembly and gets nothing but a clock: no files, no network.

Another language: `pip install faster-whisper`, then the model once: `python -c "from faster_whisper import download_model; download_model('medium')"`.

## Choosing by hand

- `--language ru` when the language is known. Told by the sound, a short clip can be taken for a neighbor language (Russian for Ukrainian): then faster-whisper is used, or the script stops when it is not there.
- `--model tinyasr` or `--model medium` transcribes again with that model; the transcript before it stays as `<name>.prev.json`. An existing transcript is never redone by itself.
- One recording, one language: in a talk that changes languages transcribe with the main one.
- TinyASR does not say how sure it is of a word. Numbers, names and terms are read by you against the sense and checked with the person.

## A suspicious spot

`transcribe.py snip … --from … --to …` hears a piece again. TinyASR gets the 2 s of speech before it: cut out tight, a piece came back with 15 % of its words different, with speech before it with 5 % (57 pieces of 2–4.5 s). For a second opinion run the same piece with `--model medium`: two models seldom make the same mistake.

Speech in the sound and no words in the transcript is a place to snip, with `--model medium` too. (A stretch of 1.5 s without words TinyASR hears a second time by itself, in another mode.)

## Names

A recognizer writes a name by its sound: “chat gee pee tee”, “epstor”. The lists in `scripts/names/` (about 300 products, companies, services and people, Russian and English) put the owner's spelling in: ChatGPT, App Store. The command prints every change with its time, and the word keeps what was heard (`heard`).

- **A name or an ordinary word?** (`zoom` of a lens, a `cloud` in the sky.) The words around decide; where they do not, the command asks. Decide by the sense yourself, ask the person only about what you cannot tell, and write a name with `fix_at` in `cut.json`.
- **`--names "Acme, GitHub"`**: names you already know will be said, from the brief, the brand or the person. TinyASR listens for them (it takes about thirty words, so names only), and they are no longer a question.
- **`--spelling russian`** writes the names of a Russian video in Russian letters; **`--spelling heard`** leaves them as heard.
- The lists are text tables: a name, its Russian spelling, its kind, the forms heard for sure, the forms that are also words. Names a plugin update brings replace the file, so a brand of your own belongs in `--names` and in `cut.json → fix`.
