# External sources: stock footage, video generation, memes — terms, prices, keys

Research as of 2026-10-01, based on the services' documentation. Prices and terms change month to month, so before the first paid run open the model's or plan's page.

**All external services are optional dependencies.** The skill works without them: footage comes from the project and the asset library, generation is done with code, memes come from your own folder and the asset library.

## Keys

Keys are read from environment variables or from a file outside the skill and outside the project, for example `~/.config/it-reelsmaker/keys.env` with `NAME=value` lines. The person adds a key in their own terminal: `reels_online.py keys set <NAME>` (hidden input, the file readable by its owner only); `keys list` shows what is set and no part of a value, `keys remove <NAME>` deletes one. Keys are never printed and never go into the repository.

| Variable | Service | Used for |
|---|---|---|
| `PIXABAY_API_KEY` | Pixabay | default online stock |
| `PEXELS_API_KEY` | Pexels | second stock |
| `MAGNIFIC_API_KEY` (or `FREEPIK_API_KEY`) | Magnific (formerly Freepik, + Videvo) | paid stock with a 9:16 filter |
| `FAL_KEY` | fal.ai | model generation: Veo / Kling / LTX |
| `GIPHY_API_KEY` | GIPHY | meme references only |
| `OPENAI_API_KEY` | OpenAI | cloud transcript text (gpt-transcribe; whisper-1 word times only with `--words cloud`); subtitle translation |
| `GROQ_API_KEY` | Groq | fallback transcript text (whisper-large-v3-turbo); never its word times |
| `ANTHROPIC_API_KEY` | Anthropic | subtitle translation (Claude) |
| `GEMINI_API_KEY` | Google AI Studio | subtitle translation (Gemini) |
| `ELEVENLABS_API_KEY` | ElevenLabs | a narration in the person's own cloned voice (`addon.py voice`) |
| — | Openverse | CC images, no key (about 100 requests a day anonymously) |

Offline mode (a variable such as `REELS_OFFLINE=1`) turns the network off entirely.

## Speech recognition (transcript)

Checked 2026-10-04 on a 97 s phone video in Russian against the local faster-whisper medium transcript:

| Model | Word times | Text on the test video | Price |
|---|---|---|---|
| OpenAI `gpt-transcribe` | no (json / text only) | the cleanest: fixed a case ending and a wrong word, caught 2 words the local model dropped | $0.0045 / min |
| OpenAI `gpt-4o-transcribe` | no | 3 errors the others did not make | ~$0.006 / min |
| OpenAI `whisper-1` | yes (`verbose_json`, `timestamp_granularities[]=word`) | 1 wrong word; heard one retake repeat the others merged; times off by > 0.15 s for 40 of 187 words | $0.006 / min |
| Groq `whisper-large-v3-turbo` (checked 2026-10-07) | yes, but off by > 0.15 s for 45 % of the words against the local times, and half of the pauses between phrases lost | 1 wrong word in 187 (a near-homophone of “with objections”): about as clean as `gpt-transcribe` | $0.04 / hour; a free tier (about 8 hours of audio a day) |
| Groq `whisper-large-v3` (checked 2026-10-07) | yes, off by > 0.15 s for 36 % of the words | 2 wrong words; one phrase heard twice (a retake, or made up) | $0.111 / hour |
| Google Gemini | guessed by the model, not measured | — | — |
| Anthropic Claude | no audio input in the API | — | — |

Hence the default: the local word times with `gpt-transcribe`'s text laid onto them, and Groq's turbo text as the
fallback (`transcription_fallback=groq`) when OpenAI is out of credits or unreachable: the text only, on the same local
times; Groq's word times are never used. Groq's endpoint is OpenAI-compatible:
`https://api.groq.com/openai/v1/audio/transcriptions`, the same multipart request, 25 MB on the free tier. Upload limit 25 MB per file
(`mp3, mp4, mpeg, mpga, m4a, wav, webm`): a 16 kHz WAV over it (~13 min) is sent as mono mp3 at 32, 24 or 16 kbit/s,
whichever fits (`transcribe_online.py`, 34.6 min → 8.3 MB at 32). Endpoint `https://api.openai.com/v1/audio/transcriptions`, multipart,
`Authorization: Bearer`. OpenAI's API data policy: https://openai.com/policies/

## Subtitle translation (language models)

Model names checked 2026-10-04 on the providers' model pages; each takes `--model` for another one.

| Provider | Default model | Endpoint | Key header |
|---|---|---|---|
| Anthropic | `claude-sonnet-5-5` | `POST https://api.anthropic.com/v1/messages` (`anthropic-version: 2023-06-01`) | `x-api-key` |
| OpenAI | `gpt-6.1-sol` (cheaper: `gpt-6-luna`) | `POST https://api.openai.com/v1/responses`, JSON schema output | `Authorization: Bearer` |
| Google | `gemini-3.8-flash` (cheaper: `gemini-3.5-flash-lite`) | `POST https://generativelanguage.googleapis.com/v1beta/models/<model>:generateContent`, `responseMimeType: application/json` | `x-goog-api-key` |

Only the subtitle text goes out (the phrases, the brand's voice and forbidden words). Checked live with OpenAI on a
61 s video (25 phrases, about 2,100 tokens): every phrase translated in one request; without the form-of-address
rule the polite Russian "you" became the informal German "du", hence the rule in the prompt.

## Voice: ElevenLabs (a narration in a cloned voice)

From the documentation, 2026-11-13 (not all checked live, see below):

- Text to speech with timings: `POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps?output_format=…`,
  header `xi-api-key`; JSON `{text, model_id, voice_settings, apply_text_normalization, previous_text, next_text}` →
  `audio_base64`, `alignment` and `normalized_alignment` (characters with start and end seconds each). No idempotency
  key: a repeated request is paid again.
- Model in the add-on: `eleven_multilingual_v2` (Russian among 29 languages, up to 10,000 characters a request,
  1 credit per character; `language_code` is not for this model). `eleven_v3` and `eleven_flash_v2_5` are not used yet:
  their timings and rates are not confirmed.
- Voice settings: stability 0.5, similarity_boost 0.75, style 0 (above 0 costs more: refused), speaker boost on, speed
  1.0. Output `mp3_44100_128` is on every plan; 44.1 kHz PCM needs Pro.
- Plans (credits a month): Free 10,000 (no commercial license), Starter $6 / 30,000 (instant voice cloning from here),
  Creator $22 / 121,000, Pro $99 / 600,000. The API pricing page shows other numbers; the add-on counts credits only.
- Instant clone: `POST /v1/voices/add` (multipart `name`, `files`), 1–2 minutes of one clean voice (at most 3), MP3
  ≥ 128 kbit/s, about −23…−18 dB RMS, true peak ≤ −3 dB; the answer can ask for verification (`requires_verification`,
  `library_voice_match`). Delete: `DELETE /v1/voices/{voice_id}`. History: `GET /v1/history/{id}` and `…/audio`.
- Errors: `{"detail": {status/code, message, request_id}}`; 401 invalid key or missing permission, 402 not enough
  credits, 403 not on the plan, 404 no such voice, 429 limits.
- Rules: cloning a living person needs their explicit consent; no voices of minors; disclose AI where the law or the
  platform asks (Instagram's “AI info”, TikTok's AI label: wording for audio is provisional).

**Checked live on 2026-11-13** (a Starter account's restricted key, free requests only):

- `GET /v1/voices` with a key allowed Voices read: 200; a cloned voice carries `category: "cloned"`, `is_owner: true`,
  `samples[]` with `duration_secs`, `voice_verification.requires_verification`, `preview_url`.
- `GET /v1/voices/{id}/settings`: 200, the defaults above.
- A key without a permission answers **401** with `detail.status: "missing_permissions"` and names it: `user_read`
  (`/v1/user`, `/v1/user/subscription`), `models_read` (`/v1/models`), `speech_history_read` (`/v1/history`). So the
  key needs Text to Speech, Voices read, User read (the balance before every block), History read (recovery); Voices
  write only to clone or delete. 401 and 404 `voice_not_found` (below) are the statuses the add-on treats as "nothing
  charged" (`NOT_CHARGED` in `voice_online.py`).
- `GET /v1/usage/character-stats` works without User read (daily usage).
- With User read: `GET /v1/user/subscription` on Starter gives `character_limit` (with rollover, above the plan's
  30,000), `character_count`, `can_use_instant_voice_cloning: true`, `voice_limit: 10`,
  `can_extend_character_limit: false` (no usage-based overage: a run cannot go past the balance into extra money).
- `GET /v1/models`: `model_rates.character_cost_multiplier` — `eleven_multilingual_v2`, `eleven_v3`, `eleven_v4` 1.0;
  `eleven_flash_v2_5`, `eleven_turbo_v2_5`, `eleven_v4_turbo` 0.5; all of these list Russian.
- With History read: every history item has `request_id`, `voice_id`, `model_id`, `output_format`, `settings`,
  `character_count_change_from/to` and **`alignments` {`alignment`, `normalized_alignment`}**, so a lost answer is
  recovered with its timings. `GET /v1/history/{id}/audio` costs nothing (the balance was the same before and after).
- Earlier text-to-speech requests of the same account (multilingual v2, from the history) were charged about 0.4 credit
  per character (66 credits for 165 characters, the same ratio for four items).

**Paid check on 2026-11-13** (Starter, `eleven_multilingual_v2`, own cloned voice, five requests, 42 credits in all):

- Charge: `character-cost` header 17 credits for a 42-character text with numbers, %, the letter yo and quotes; 4 for
  11 and for 9 characters: about **0.4 credit per character**, matching the history. The add-on keeps 1 per character
  as the ceiling and shows 0.4 as the likely price.
- The neighbours' text (`previous_text` / `next_text`) is not charged: the same 17 credits with it.
- `alignment` carries the text exactly as sent (numbers as digits, quotes as typed); `normalized_alignment` has a space
  at each end and `«` as two characters `<<`, numbers still digits. The first character starts at 0.0 s and stretches
  over the silence before the voice (the voice starts at about 0.17 s, mp3 and PCM alike); the add-on takes the first
  word's start from the sound.
- The decoded audio is exactly as long as the alignment's last end, for `mp3_44100_128` (ffmpeg removes the encoder
  delay) and `pcm_24000` (it works on Starter).
- `language_code: "ru"` with multilingual v2 is accepted (200) and charged as usual; the add-on does not send it.
- A wrong voice id: 404 `voice_not_found`, no `request-id` or `character-cost` header, no history item, nothing charged.
- Headers of a success: `request-id`, `history-item-id`, `character-cost`, `x-trace-id`,
  `current-concurrent-requests` / `maximum-concurrent-requests` (3 on Starter).
- The balance in `/v1/user/subscription` shows a charge only minutes later: a run counts its own charges.

Not checked (the add-on keeps the safe side): whether 400, 402, 422 and 429 answers are charged — they stay
`unknown`.

## Stock video

| Service | API and key | Vertical | Commercial use | Price |
|---|---|---|---|---|
| **Pixabay** | yes, free key | no filter, select by h > w | yes, no attribution | 0 |
| **Pexels** | yes; issuing new keys was paused (2026-10-01) | `orientation=portrait` | yes, no attribution | 0 |
| **Magnific** (Freepik, Videvo) | yes; **not yet run live with a key** (the filter syntax and response fields follow the documentation) | `filters[orientation]=vertical`, 9:16, duration | free content — with attribution | credits |
| Coverr | yes | `is_vertical` in the response | commercial use forbidden on a free key | from $5/mo |
| Mixkit | no API | on the website only | yes | 0, manual |
| Vecteezy | yes | ? | Free: attribution, project budget ≤ $1,000 | $1 per clip |
| Shutterstock / Storyblocks / Getty / Adobe Stock | enterprise or paid; Shutterstock has no 9:16 | — | yes | by contract |

Pexels and Pixabay rules:
- **not allowed:**
  - selling a clip “as is”;
  - uploading it to other stock sites;
  - using clips with recognizable brands commercially;
  - showing recognizable people in a bad light;
  - creating the impression that a person endorses a product;
  - mass downloading;
- **Pixabay:** cache API responses for 24 h, limit 100 requests per minute;
- **Pexels:** 200 requests per hour.

Endpoints:
- **Pixabay:** `GET https://pixabay.com/api/videos/?key=…&q=…&video_type=film&per_page=50`. File — `hits[].videos.large|medium.url`, duration — `duration`, author — `user`, page — `pageURL`.
- **Pexels:** `GET https://api.pexels.com/v1/videos/search?query=…&orientation=portrait&size=medium`, header `Authorization: <key>`. File — `videos[].video_files[]`: mp4, h > w, width closest to 1080, field `link`.

**Source abstraction.** A provider does two things: `search(query) → candidates` and `fetch(candidate) → file`. A candidate is `{provider, id, title, url | path, page_url, w, h, dur, size_mb, license, author, score}`. A new stock is connected by adding one provider (steps: “Adding a source” below). A provider error means a warning and an empty list.

## Video generation by a model

**Status:** paid generation has not yet been run live with a key. The request fields follow the providers' documentation; treat the first paid run as a test as well: one short clip, then check the result and the charge.

| Model (via fal.ai) | 9:16 | Exactly 6 s | Start frame | Audio off | ≈ $ per 6 s |
|---|---|---|---|---|---|
| **Veo 3.1 Fast** | yes | yes (4/6/8) | yes | yes | **0.60** — a good default |
| Kling v3 Standard | yes | yes (3–15) | yes, start and end | yes | 0.50 |
| Veo 3.1 Lite (720p) | yes | yes | yes | yes | 0.18 — a cheap draft |
| LTX-2.3 (1080×1920 natively) | yes | yes (6/8/10) | yes | yes | 0.36–0.48 |
| Runway gen4.5 | 720×1280 only | 2–10 | yes | no audio at all | 0.72 |
| Luma Ray 3.2 | yes | no: 5 or 10 s | yes | — | 0.30 (5 s, 720p) |
| Seedance 2.0 | yes | yes | yes | yes | 1.45–1.82; rejects frames with realistic faces |
| Sora 2 | — | — | — | — | **API shut down by OpenAI on 2026-09-24** |

**Why through an aggregator (fal.ai):**
- one key for many models;
- one queue: `POST https://queue.fal.run/<model>` → `status_url` → `response_url` → `video.url`;
- the model is switched with a setting.

Models use different fields: the image is `image_url` or `start_image_url`, the duration is `"6s"` or `6`. A mapping table is needed. Turn audio off with `generate_audio: false` and, to be safe, strip it during preparation (`-an`).

**Fallback path** — the Gemini API directly (Veo). There the audio cannot be turned off, so it is stripped during preparation. Veo adds an invisible SynthID watermark. The script does not drive this path (it submits only to fal.ai): run the prompt by hand and put the clip at `generated/<insert>.mp4`.

**AI label.** Meta requires an “AI info” label on photorealistic video created or altered by AI. According to third-party sources, since summer 2026 ads with undisclosed AI are rejected.

## Online memes

| Service | API | Embed in a commercial video |
|---|---|---|
| **Openverse** | yes, no key, `license_type=commercial` | **yes**, with attribution (CC) |
| GIPHY | yes, free beta key | **no**: content is for personal non-commercial use only, files may not be stored — reference only |
| KLIPY | yes | no, explicitly forbidden |
| Tenor | shut down on 2026-06-30 | — |
| Imgflip / memegen.link | caption generators on other people's templates | no: the templates are other people's frames |
| Know Your Meme, Reddit, 9GAG | no API, or commercial use by contract | no |

**Openverse:** check the license on the image's **detail record** before downloading — take only CC0, PDM, CC BY, CC BY-SA (NC and ND — reject); save the license code and version, the link, the author and the attribution. Search: `GET https://api.openverse.org/v1/images/?q=…&license_type=commercial&page_size=20` → `results[].{id,title,url,foreign_landing_url,creator,license,license_version,attribution,width,height}`.

**Instagram.** The Reels editor offers GIPHY GIF stickers. This is a legal way to add someone else's GIF. Whether such a video can be promoted as an ad — sources contradict each other; check in the app.

**Rights.** There are precedents of lawsuits over memes used commercially. A movie still or a photo of a person in a brand's video reads as that person endorsing the brand.

## Adding a source

Before writing code, read the service's terms: commercial use, attribution, storing files, bulk downloading, request limits and caching. All scripts are in this add-on's `scripts/` folder; network calls go through `http_json()` and `download()` from `reels_online.py` (HTTPS only, keys scrubbed from errors, `cache_hours` for services that require caching).

**A stock provider** (`stock.py`):
1. Subclass `Provider`: set `name`, `online = True` and `key_env` (the key's variable name); write `search(query, o)`, which returns candidates built with `cand(...)` (with `license`, `author` and `page_url` filled in: attribution is taken from there), and `fetch(c, folder)`, which downloads the chosen clip and returns its path. `available()` already checks offline mode and the key.
2. Add an instance to `PROVIDERS` at the end of `stock.py`.
3. In `reels_online.py`, add `"<name>": "<KEY_VARIABLE>"` to `FOOTAGE_KEYS`: then `keys set` and `keys list` know the key, and `reelcfg.py show` counts the provider as available. A variable whose name has none of `KEY`, `TOKEN`, `SECRET` also goes into `SECRET_ENVS`, so its value is scrubbed from errors. A source with no key at all also needs a change in `effective_online()`, which counts only providers with a key.
4. Turn it on: the name in `online_footage_providers` (the video's `reel.json`, the brand's `inserts` or the project's `reel-defaults.json`), the key with `reels_online.py keys set <NAME>`; check with `footage.py providers --edit edit/<id>` (the core's script).

**A video model** (`genfootage.py`): add an entry to `MODELS`, keyed by the value of `generation_model`: `endpoint` (text-to-video) and `i2v` (image-to-video) on fal.ai, `image_key` (`image_url` or `start_image_url`), `duration` (seconds → the model's format: `str` or `lambda s: f"{s}s"`), `durations` (the allowed lengths), `usd_s` (price per second without audio, for the estimate shown before the “yes”), `neg` (whether it takes `negative_prompt`), an optional `note`. The request sends `prompt`, `aspect_ratio: "9:16"`, `duration`, `generate_audio: false`; an endpoint that names these differently needs a change in `cmd_run()`. Only fal.ai is driven (`PROVIDERS_SUPPORTED`): the other key names in `GEN_KEYS` (`REPLICATE_API_TOKEN`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `RUNWAYML_API_SECRET`) are known to `keys set` and `reelcfg.py show`, but no request is sent to those providers; a prompt for them is run by hand.

**A meme source** (`memes_online.py`):
1. A branch for the new name in `online_search()` that returns `{provider, id, title, url, page_url, w, h, license, author, attribution, embed}`. `embed: False` for a reference-only source (its terms forbid downloading or burning into a commercial video): search marks it “REFERENCE ONLY”, and it is never downloaded.
2. The name in the `--provider` choices in `main()`.
3. In `reels_online.py`, `"<name>": "<KEY_VARIABLE>"` (or `None` without a key) in `MEME_KEYS`, and the name in `online_meme_providers`.
4. `fetch` takes only Openverse items, after checking the license on the item's detail record; the file itself comes from its original host (the record's `url`: Flickr, Wikimedia Commons and the like), not from Openverse. A new source cleared for embedding needs its own branch there with the same license check and the same sidecar (`rights: "cc"`, license, attribution).
