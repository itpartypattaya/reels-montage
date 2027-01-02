# Changelog

What changed in IT Reelsmaker Online. The newest version is on top.

## 1.11.0

- **A local transcript by TinyASR** (the core from 1.50) gives the word times for a cloud text, as one by faster-whisper does. An earlier
  version of the add-on sets such a transcript aside and hears the sound again with faster-whisper.

## 1.10.0

- **Money.** A “yes” to a clip that failed does not buy the next try: it is a new plan with its own price. Seconds with a fraction are
  refused before the price (4.9 was ordered as 4). `voice run` before any price was shown
  sends you to `voice plan`.
- **Your recording is kept.** One of your own put in place of the made narration is not written over. For a narration built by an earlier
  version this needs its transcript in place.
- **Transcripts.** The local copy set aside no longer takes the name of another recording of yours (`take.local.wav` beside `take.wav`). An
  opening quote or bracket stays with the word after it.
- **A copied project.** `link` and `unlink` in it change the copy, not the project it was made from.
- **A stopped run** no longer leaves the keys and the links locked until a file is removed by hand.
- **Cut-out on a server** whose language is not English reads the free memory right.

## 1.9.0

- **Money.** `gen run` names a plan id with the price, and `--yes` needs it (`--yes --plan <id>`), as the voice does: a clip added or changed
  after your “yes” is not paid for. An insert you declined while the one before it was being made is not sent. A “yes” to a cloud
  service, given for one video, is no longer carried to the next one by a series preset (with the new core).
- **Paid once.** A cloud transcript that arrived before the run broke off is used by the next run instead of being bought again. A finished
  clip put back to `pending` is explained: how to take it again for free, how to order a new one.
- **Whose sound goes out.** Two recordings with one file name, transcribed at the same time, could send one person's voice under the
  other's name. Each run now sends its own copy.
- **Your work is kept.** `translate --price` changes no file (after a new cut it emptied translations). When the cloud refuses, the transcript
  you were using stays in use. `voice run` and `voice build` stop before paying when a narration of your own has that name.
- **Narration.** New sound and its words take their places together or not at all. A rebuilt narration of some lengths kept the old end
  in `cut.json`, and its last words were missing.
- **A paid command that stops at the price** ends with exit code 3, not 0: nothing was done.
- **Keys.** `keys list` no longer shows the last characters of a key.

## 1.8.2

- **Money.** Without the internet an order is no longer marked “maybe paid”: nothing was sent, and the same command works when the
  connection is back. An order never follows the service to another address, so it is not sent twice. The number of a paid order is
  shown and kept even when the plan cannot be written or the answer lacks its addresses.
- **Paid clips.** A web page, an error text or an empty file that arrives instead of a Magnific clip is not kept as the clip; the paid
  link stays, and picking the clip again is free.
- **Transcripts.** Another cloud transcript does not replace the one you corrected by hand: it is set aside with a warning.
- **Translation.** An answer cut off halfway keeps the phrases that arrived whole, and the next run asks only for the rest.
- **Cut-out on a server** works with rembg installed for one user, and a server without Pillow is named before the frames are sent.

## 1.8.1

- **Money.** A declined insert is not sent to paid generation. An old clip with the insert's name no longer closes a paid job
  that is still running (with the core 1.44 and newer).

## 1.8.0

Run `link` once more after the update, as after every update: it also records the add-on on this computer, and the core
(1.41 and newer) loads no add-on folder it does not know.

- **Money.** A paid video job that failed is no longer ordered again in the same run: a new one waits for its own “yes”.
  A provider named in a brand profile is not a “yes” to a paid transcript or translation, only your choice for the
  project or the video is. Two narrations in a row no longer count the same credits twice while the balance catches
  up. A block that repeats word for word is priced once. A broken download is fetched again from the job already paid
  for, and an interrupted Magnific download does not ask for a second paid link.
- **Your work is kept.** Rebuilding a narration keeps the cuts you made in it. A cloud transcript no longer replaces a
  local one without a copy. A dropped connection leaves the figure cut-out that worked, and a cut-out with a lost frame
  is refused instead of running ahead of the video.
- **Transcripts.** An answer without word times is refused (the words got made-up times from zero); another `--language`
  or `--prompt` is a new request, not the saved answer; a word only the cloud heard no longer takes all the time of
  its neighbour.
- **Narration.** A sign written apart (“50 %”) keeps its sound; a lost PCM block is recovered as PCM; a video that had one
  source without a name keeps working after a narration is added.
- **Privacy.** The name of your recording is no longer sent with the sound, neither for a transcript nor for a voice clone.
  `keys list` shows only the names it knows, so a key pasted without a name is not printed.
- **Safety.** A stock clip is saved only in its own folder, whatever the plan says.
- **Clearer errors.** A keys file in another encoding no longer stops local editing and is never written over; a settings
  file saved by Notepad can be linked; no connection is a message, not a traceback; an empty or double translation is
  left for the session.

## 1.7.0

- **A failed fal job is given up, not waited for forever.** fal reports a failed or cancelled request as `COMPLETED`
  with an error, not as a failure, so every run took it for a job still on its way and said it would resume it for
  free. Now such a job is moved to `job_failed` with fal's reason, and the insert says a new generation pays again.
- **The keys file is read as people write it.** A file saved by Notepad (with a BOM), a line copied from a shell
  profile (`export NAME=...`) and a note after a value (`NAME=value # work key`) gave a missing key or sent the note
  to the provider as part of the key. `keys remove` finds such lines too.
- **A transcript made elsewhere is kept.** The first cloud transcript of a video set the old transcript (corrected by
  hand, or from another service) aside as `.prev.json` and then wrote the fresh local one over it. Now nothing is
  written over: a second one goes to `.prev-2.json`.
- **A broken answer from the transcription service falls back to Groq.** A page that is not JSON (a proxy, a captive
  portal), an answer cut on the way or a redirect off the provider ended in a traceback, and the fallback was never
  tried.
- **A paid narration block that would not lay on the script has a way out.** When the voice read the text
  differently or the audio would not decode, the block stayed `received` for good: every run failed on it and said
  "no audio yet", and `clear` refused it. Now the run names the reason, and `voice clear <block> --discard-paid` sets
  the answer aside (its file stays) so the block can be voiced and paid anew.
- **Voice samples stay out of the project.** The MP3 copies made for `voice clone` were written into the project
  folder, which may be synced or committed; they are now in the system's temporary folder and removed after the call.
- **An older core is named as such.** The add-on said "run this through the core" even when it was, if the core was
  too old for it; now it says to update the core and names what is missing.
- Documents: PRIVACY.md lists what Openverse's original hosts, fal.ai and the transcription services actually receive
  and what "readable by you only" means on Windows; README lists `GROQ_API_KEY`; sources.md names both statuses
  treated as "nothing charged" (401 and 404).

## 1.6.1

- **No key follows a redirect to another host.** The headers dropped on a redirect to another origin were a list of
  known key names, and the stock source's `x-magnific-api-key` and Gemini's `x-goog-api-key` were not on it. Now only
  plain headers (User-Agent, Accept, Accept-Language) go on, whatever a provider calls its key.
- **A cut-off download is not saved as the file.** When the connection dropped, the part that had arrived was saved
  as the finished clip, and a generated (paid) clip was then taken from disk on every run. The size is now checked
  against the server's `Content-Length`; a short file is an error and nothing is saved.
- **A lost answer to `voice clone` does not lose the voice.** A timeout or a dropped connection after ElevenLabs had
  made the voice ended in a traceback with no voice id, and running it again made a second clone. Now it says the
  voice may be on the account and how to pick it up (`voice list`, then `voice use`); when the voice is made but the
  local record fails, its id is printed.

## 1.6.0

- **A narration in your own cloned voice (ElevenLabs).** `addon.py voice` reads the reel's script with your voice and
  hands the core a narration it cuts like a voice note from your phone (`reel.json → voice: off_camera`, `cut.json`
  points at `generated/narration.wav` and its word timings). Only your own voice, picked from your account (`use`) or
  cloned from a fresh clean recording (`clone`), with your consent recorded per voice; a voice ElevenLabs wants
  verified is blocked until you verify it.
- **The price first, and the “yes” covers exactly that.** `voice plan` names the credits per block and a plan id; a run
  needs `--yes --plan <id>` and its own switch `generate_voice_now`. A changed text, voice or setting is a new plan and a
  new “yes”. The balance is checked before every block, and a charge above the plan stops the run.
- **Money is never spent twice.** Each paid answer is kept whole on disk before anything else; a lost connection or a
  broken answer leaves the block `unknown`, never sent again by itself: find it in the ElevenLabs history
  (`voice recover`) or clear it after checking (`voice clear --not-charged`). A run stopped half-way voices only the
  blocks still missing.
- Checked on the live service: the real charge (about 0.4 credit per character, shown as the likely price), the
  timings of the text as sent, `pcm_24000` on Starter, a lost block recovered with its timings from the free history.
- The ElevenLabs key goes to `https://api.elevenlabs.io` only, every redirect included; the `xi-api-key` header is
  removed on an origin change and masked in all output.

## 1.5.1

- Follows core 1.22, which reads no environment variables: the project folder comes from `--project` or
  `it-reelsmaker.json`, and the add-on is found only through `link` (`online_scripts`), so `REELS_PROJECT` and
  `REELS_ONLINE_SCRIPTS` no longer apply. The add-on's own switches (`REELS_OFFLINE`, keys) are unchanged.

## 1.5.0

- **A whole long recording goes to the cloud transcript.** The upload limit is 25 MB, about 13 minutes of the core's
  WAV; a longer recording is now sent as mono mp3 (32 kbit/s up to ~100 minutes, down to 16 kbit/s for ~3.4 hours)
  instead of being refused. The mp3 is made only after you agree to the price and removed after the call; the word
  times are unchanged. A 34-minute talk: 8.3 MB.

## 1.4.6

- **Reads the core's new setting name.** Code scenes are `use_code_scenes` from core 1.15; the add-on reads it first
  and the old `use_generated_footage` from an older core, so model prompts follow the same switch either way.

## 1.4.5

- **Installing the add-on no longer switches on the video model.** Code scenes stay code scenes; model prompts and
  paid generation need `generation_engines: ["code", "model"]` for the video or the project.
- Inserts a plan marked for the video model earlier get no prompts while the model is off; the manifest says how to turn
  it on or switch them to code scenes.

## 1.4.4

- **The privacy policy and the README name Groq**: with `transcription_fallback=groq` (or `--provider groq`) the
  speech audio goes to Groq for the transcript text, as it goes to OpenAI.

## 1.4.3

- **Groq as a fallback for the transcript text.** When OpenAI is out of credits or unreachable, the text can come
  from Groq's `whisper-large-v3-turbo` (a free tier, $0.04 per hour after it), laid on the same local word times:
  `transcription_fallback=groq` and a `GROQ_API_KEY`. On a 97 s Russian video its text was as clean as OpenAI's (one
  wrong word in 187), but its own word times were off by more than 0.15 s for almost half of the words and lost half
  of the pauses between phrases, so they are never used.

## 1.4.2

- With an older core plugin, the cloud transcript and the subtitle translation now say “needs it-reelsmaker
  ≥ 1.5.0 (update the core plugin)” instead of failing with a Python traceback.
- Cut-out on your own server: when the server setting is empty, the command is run without `--host` (an empty value
  broke it), and the host comes from the project settings.
- The add-on is offered only when you name a cloud service, an API, paid generation, stock or online sources, or
  your own server; a plain “transcribe”, “translate the subtitles” or “cut out the person” stays with the core,
  which does it on your computer.
- The settings layers are listed in the core's full order (with the brand tone and your project defaults).

## 1.4.1

- Cloud transcript: a hyphenated word the cloud wrote whole (“no-no-no.”) no longer leaves the local model's pieces
  (“-no -no.”) behind as extra words, which showed twice in the subtitles (with the core 1.6.0).
- Cloud transcript: the note about words longer than 1 s (a sign of a merged retake) is printed once, not a second
  time for the merged transcript.
- Cloud transcript: words only the cloud heard at the very start get a short time just before the first word the
  local model heard, not a zero-length 0.00-0.00 that the subtitles could not show.
- Online memes: a downloaded file is named by what it really is, not by its link. Emoji sets often come as SVG,
  which used to be saved as a broken `.jpg`; now an SVG stays `.svg` next to its license file with a note to convert
  it to PNG, the search marks SVG results so you can pick a picture instead, and an error page is not saved at all.

## 1.4.0

- **Subtitle translation through an API**: Claude, OpenAI or Gemini translate the video's phrases in the brand's
  voice, within the time each phrase is on screen, and the core checks the result (needs the core 1.5.0). Only the
  subtitle text is sent. By default Claude still translates in the session, for free.

## 1.3.0

- **A more accurate transcript.** `addon.py transcribe` keeps the word times of the local transcript (they match the
  audio) and lays OpenAI's text onto them: fewer wrong words in the subtitles, missed words added, and the words only
  the local model heard listed as places to listen to (often a retake). About $0.005 per minute of speech, only after
  your “yes” or your standing choice in the project settings. No key, no network: the local transcript stays.

## 1.2.0

- **Add API keys safely.** `reels_online.py keys set <NAME>` in your own terminal: the key is typed with hidden input, never passes through the chat, and is saved to a file readable by you only. `keys list` shows what is set (masked), `keys remove` deletes a key.

## 1.1.0

- **Works through the core's scripts.** Link the add-on to your project once; stock footage then shows up in the core's footage search, and the add-on's own commands (online memes, paid generation, server cut-out) run through the core.
- **Figure cut-out on your own server.** When a cut-out is too heavy for your laptop, it runs on a server you control over SSH; frames go only there and are deleted after the job.
- **Off until you turn it on.** Online sources stay off until you enable them for a video or the project; downloads and paid runs still wait for your approval of the plan.

## 1.0.0

- First release: vertical stock footage (Pixabay, Pexels, Magnific), CC-licensed memes (Openverse; GIPHY as reference only) and paid video generation through fal.ai, all after the visual plan is approved.
