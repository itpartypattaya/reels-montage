![IT Reelsmaker](https://raw.githubusercontent.com/itpartypattaya/reels-montage/main/docs/img/banner.jpg)

# IT Reelsmaker — Claude Code plugins for vertical video

English · [中文](README.zh-CN.md) · [Русский](plugins/it-reelsmaker/README.ru.md)

**Give Claude Code a raw talking-head take and get back a finished 1080×1920 Reel, Short or TikTok.** Pauses and retakes are cut by the audio, a virtual camera reframes the shot, subtitles are timed word by word, on-brand graphics are drawn in code, no text lands on a face, and the sound is mastered to −14 LUFS. The editing runs on your computer, and nothing is cut before you approve the plan.

> **Listed in Anthropic's official Claude plugin directory: 45,000+ installs and 10,000+ accounts active in the last 28 days** (directory statistics, December 2026).

## Installed it from the Claude directory? Get the current version

The directory still serves version 1.6.1 from October 2026. Everything in [What's new since 1.6.1](#whats-new-since-161) came after it and is available only from this repository's marketplace.

**Claude Code in a terminal:** add the marketplace and install, as in [Quick start](#quick-start). The marketplace copy takes precedence over the directory one by itself.

**Claude Desktop, Cowork and claude.ai:**

1. Remove the directory copy: Customize → Plugins → IT Reelsmaker → **⋯** → remove. While it is installed, it is the copy that loads.
2. Customize → Plugins → **+** → Add marketplace → the GitHub repository `itpartypattaya/reels-montage`.
3. Install **IT Reelsmaker** from that marketplace.

Your brand profiles, settings files and videos live in your own folders, so switching does not touch them.

## What's new since 1.6.1

- **A long recording → a series of clips.** A podcast, webinar or interview of 10–90 minutes: approve a list of clip cards once, then each clip is finished like a single video.
- **No camera needed.** A voice note from your phone becomes scenes drawn in code over your narration, a voice-over over your own shots or photos, or a reel with no speech at all.
- **A brand mascot.** A character in your colors, drawn in code or cut from your own character picture, that blinks, gestures on chosen words and moves its mouth with your voice.
- **The agent reviews its own render before you see it**, as a list of “time · where · problem → fix”, and stops on a defect it could not fix instead of handing it over.
- **Retakes found by the text**, a storyboard sheet of the cut, and callouts that stay on an object when the camera moves.
- **Video profiles and a quick path:** say what the video is for, and a known brand edits with fewer questions up front.
- **The master comes with its cover**, and every decision in the plan and the report comes with its reason.

The full list, version by version: [CHANGELOG](plugins/it-reelsmaker/CHANGELOG.md).

## What you get

From one raw recording, for example a 1–2 minute phone take:

- **the master video**: 1080×1920, cut, reframed, with subtitles and your brand's graphics, loudness −14 LUFS with an acceptance check;
- **the cover**: picked from the video's frames, embedded in the master and saved next to it as a picture;
- **subtitles as `.srt`**, also translated into another language if you ask;
- **a report in numbers**: duration, silence left, loudness and peak, how many cuts and retakes were removed.

A podcast, webinar or interview of 10–90 minutes becomes **a series of clips** the same way: you approve a list of clip cards once, then each clip is finished like a single video. With no footage at all, the same designed scenes make **a 15–25 s promo**.

**No camera? Just your voice.** Record a voice note on your phone and get **an explainer of scenes drawn in code over your own voice**, with its subtitles. It can be hosted by **your brand's mascot**: a character in your colors that blinks, gestures on chosen words and moves its mouth with your recording. Draw the mascot in code, or bring your own character picture and the plugin cuts its poses and animates it.

## Quick start

```bash
claude plugin marketplace add https://github.com/itpartypattaya/reels-montage.git
```

```bash
claude plugin install it-reelsmaker@itparty
```

Then, in Claude Code, in your editing folder:

> Edit a reel from IMG_4821.MOV for Acme: tight pacing, Marker style, subtitles on.

You need `ffmpeg` 5.1+, Node.js 18+ and Python 3.9+. The plugin creates the Remotion project for you (`python scripts/kit.py new reels`) and asks for its settings on the first run. Full requirements and settings: [plugin README](plugins/it-reelsmaker/README.md).

## How it works

![The IT Reelsmaker pipeline, from a raw recording to a master](https://raw.githubusercontent.com/itpartypattaya/reels-montage/main/docs/img/pipeline.png)

1. **Brand and style.** A saved brand profile (colors, fonts, logos, tone) or a new one from a name and 1–3 colors.
2. **Word-level transcript** on your computer, then a search for retakes and slips.
3. **Cut plan → your “yes”.** What stays, what goes and why, with 2–3 ways to open and close the video.
4. **Rough cut by the sound**: edges found by a speech mask (within ±40 ms of a manual cut on a tested video), one speech level across all pieces, color balanced by measurement.
5. **Visual plan → your “yes”.** Designed scenes and B-roll from your own library, each placed on its spoken word.
6. **Render in Remotion** with a virtual camera, then a check that no text covers a face and a self-review of the render before you see it.
7. **Mastering and the report.**

![Cutting by the sound: speech mask, edges and pause compression](https://raw.githubusercontent.com/itpartypattaya/reels-montage/main/docs/img/speech-mask.png)

![Face-aware layout: free zones, subtitle band and false-face filter](https://raw.githubusercontent.com/itpartypattaya/reels-montage/main/docs/img/face-layout.png)

## The plugins

This repository is a Claude Code plugin marketplace, `itparty`, with two plugins:

| Plugin | What it does |
|---|---|
| [`it-reelsmaker`](plugins/it-reelsmaker/README.md) | The core: edits vertical short videos from talking-head footage, turns long recordings into series of clips, makes promos and voice-led explainers from designed scenes, with an optional brand mascot. Runs locally, no AI generation, no stock services. |
| [`it-reelsmaker-online`](plugins/it-reelsmaker-online/README.md) | Optional add-on: online stock footage, CC-licensed memes and paid AI video generation for B-roll, each only after you approve the plan; a cloud transcript (the speech audio leaves your computer), subtitle translation (the subtitle text does) and a narration in your own cloned voice (your recordings and the script do), only when you ask for them. |

```bash
claude plugin install it-reelsmaker-online@itparty
```

The directory build can lag behind this repository; the marketplace install above always gets the latest version. What changed in each version: [CHANGELOG](plugins/it-reelsmaker/CHANGELOG.md). What data leaves your computer: [PRIVACY](plugins/it-reelsmaker/PRIVACY.md).

## Upgrading from `reels-montage`

Before version 1.0 this repository was a single skill installed by cloning it into `~/.claude/skills/reels-montage`. To upgrade:

1. Install the plugin as above.
2. Move your brand profiles from `~/.claude/skills/reels-montage/brands/<slug>/` to `<your editing project>/brands/<slug>/`. The skill offers to do this the first time it runs.
3. Delete the old clone.

## License

[MIT](LICENSE).

The plugins render with [Remotion](https://www.remotion.dev/), which has its own license: free for individuals, non-profits and companies of up to 3 employees; a larger company (an agency, for example) needs a Remotion company license ([license terms](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md)).
