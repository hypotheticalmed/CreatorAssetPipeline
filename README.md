# Creator Asset Pipeline (CAP)

> **EDIT ME:** add real screenshots where you see `PLACEHOLDER-SCREENSHOT`, then delete this line.

**Version 1.0.73 (first official release was 1.0.7).**

Turn a folder of shot-list `.txt` files into **editable SVG graphics** (and optional PNG images), a timeline, DaVinci Resolve markers and subtitles, then see which assets you actually used in your edit. Free, open source (MIT), Windows-first, no telemetry.

Built by [H-Med.tv (The Hypothetical Medical Company)](https://www.youtube.com/@HypotheticalMed) as a free tool for independent creators.

![Start Here screen](docs/screenshots/start-here.png)
<!-- PLACEHOLDER-SCREENSHOT: add Generate, Gallery and Timeline screenshots of YOUR real shots here -->

## What it does

- **Drop in your script** (.txt, .md, .docx or .pdf) and it is first planned into shot files: one file per segment, a `_style.txt`, a `master_shot_list.csv` and a plain `script.txt`. Your wording and order are never rewritten; the AI only decides which lines go together and writes the prompts. Review everything on the **Shotlist** tab. (PDFs need a one-time `py -m pip install pypdf`.)
- Or drop a folder of shot files and they are used as they are. Files are named `NNN_HH-MM-SS_slug.txt` (shot number, timecode, name), for example `012_00-01-35_guest-lower-third.txt`.
- Makes an editable **SVG** for every shot using Google's Gemini. Stock footage, B-roll and video shots get a flat placeholder of the final frame to swap out in your edit.
- Optional **raster images (PNG)** with Google's Gemini image models ("Nano Banana"), if your plan allows.
- Exports for DaVinci Resolve: `timeline.xml` (B-roll clips on video track 2, dialog on audio track 1, sound effects on audio track 2), `timeline.edl`, `markers.edl` (with notes), `subtitle.srt` (spoken words only), `timeline.csv`, `markers.csv`, and a folder of PNG copies of your SVGs (Resolve cannot import SVG). Details are in `RESOLVE_IMPORT_NOTES.txt` after each export. Files are organised per project: `CAP_Media` (shots, SVGs, images, `.setting` files, `resolve_media` PNGs) and `CAP_Processed` (all Resolve files and notes) inside the folder you chose. **If you changed your Resolve timeline start from 01:00:00:00, delete the first hour of blank space on the track after importing.**
- **Audio (1.0.x):** with your own ElevenLabs key, your script's dialog is recorded in your chosen voice (including your own clone) with delivery tags like [whispers], and sound effects are made from the script's stage directions. Listen, score and re-make single clips. See [docs/ELEVENLABS.md](docs/ELEVENLABS.md).
- **Storyboard sheet:** a printable page of every shot with its picture, dialog player and checklist.
- Editable titles: text-style graphics (on-screen text, lower thirds, title and quote cards, callouts) also get a Resolve MultiText `.setting` beside the SVG. Click **Install titles into Resolve** and find them under Effects > Titles > CAP. See `docs/MULTITEXT.md`.
- Import your finished Resolve EDL to see which assets made the cut. Rate assets in the Gallery.
- Gallery buttons: **Regenerate** one shot, **Open in browser** to preview an SVG.
- File names are never changed. Your shot files are never edited.

## Cue scripts (timed audio, sound FX and graphics at the script phase)
Write the cues into your script on their own lines, for example:

```
[AT 0:30]
[CHAPTER Posture]
[MUSIC in, soft piano]
[FX] gentle chime
[CARD welcome] A 2-Minute Desk Reset
Start with your feet flat on the floor.
```

CAP builds the shot list, sound effects, markers and Resolve timeline from the cues, with no AI needed to plan them. The **Script: Studio** page shows your script as plain text or as a table. Your own `.wav` recordings replace the AI voice automatically. Full list of cues: [docs/CUE_SCRIPT_GUIDE.md](docs/CUE_SCRIPT_GUIDE.md); try [sample_cue_script.md](sample_cue_script.md).

## Install (Windows)

1. Install **Python 3.10+** from python.org (tick "Add python.exe to PATH") and **Node.js 20+** from nodejs.org.
2. Download the latest release zip from **github.com/HypotheticalMed/CreatorAssetPipeline/releases** and unzip it to a short path, for example `C:\CAP`.
3. In that folder run `py -m pip install -r requirements.txt` once, then double-click `Start-Dashboard.bat`.
4. Paste your free Gemini API key (get one at https://aistudio.google.com/apikey). It is stored encrypted on your computer.

Prefer the command line? `py run_cap.py doctor`, then `py run_cap.py ingest my-script.txt` (script to shot files) and `py run_cap.py scan <folder>`. The full step-by-step check is in [FRESH_START_TEST.md](FRESH_START_TEST.md).

## Honest free-tier limits

These are what Google showed for one free AI Studio account in late 2026. **Yours may differ and Google changes them often.** Check AI Studio for your own numbers.

- Text models used for SVG: a few hundred requests per day on the lightest model (we saw 500 per day for Flash-Lite), and as few as 20 per day on the larger Flash model.
- Per-minute limits are small (5 to 15 requests per minute), so CAP waits between requests. A 100-shot list takes **many minutes**, not seconds.
- **Image models need paid quota.** On a free key the quota is zero, so CAP falls back to SVG placeholders. That is not an error.
- Google may retire models without warning. CAP asks Google which models your key can use (Settings > Gemini model) and switches by itself.
- On the free tier, Google may use what you send to improve its products. Do not send anything confidential.

## Privacy

Nothing leaves your computer except the text of your shot files (and your style card, if turned on), which goes to Google's Gemini service when you press Generate. Your API key is stored encrypted by Windows and only sent to Google. No analytics, no accounts, no telemetry. Generated assets are starting points, not finished work.

## Providers

Text (SVG graphics, script planning, captions): Google Gemini, Anthropic Claude or OpenAI. Raster images: Gemini or OpenAI (Claude cannot generate images). Details, prices and how to add another provider: [docs/PROVIDERS.md](docs/PROVIDERS.md). Contributions welcome.

**Audio (1.0.1):** spoken dialog and sound effects with ElevenLabs (your own key; paid credits): [docs/ELEVENLABS.md](docs/ELEVENLABS.md).

## Something went wrong?

Press **Copy diagnostics** (shown after an error, and on the Start Here screen). It copies your version, an engine check and the last log, with your API key and file paths removed. Paste it into a new issue at **PLACEHOLDER-FOR-GITHUB/issues/new**.

## For developers

```
src/cap/        the Python engine           desktop/   the Electron dashboard
config/         example config, brand card   tests/      py -m pytest -q tests     (dashboard: cd desktop && npm test)
```

Build the `.exe`: `cd desktop && npm install && npm run build:exe` (untested on machines other than the author's).

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026 H-Med.tv. If you fork or build on this, read [CONTRIBUTING.md](CONTRIBUTING.md): you must keep `LICENSE`, `NOTICE` and the original creator's About-page attribution, and you add yourself in a new About tab.
