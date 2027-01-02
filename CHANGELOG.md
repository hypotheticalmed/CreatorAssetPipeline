# Changelog
## 1.0.78 (cue scripts: timed audio, sound FX and graphics set at the script phase)
- **Cue scripts.** Put your vision in the script with whole-line cues in square brackets: `[AT 0:30]`, `[PAUSE 2s]`, `[CHAPTER]`, `[SCENE]`, `[PACE]`, `[FX]`, `[AMBIENCE]`, `[MUSIC in/duck/out]`, `[CARD]` + `[REPEAT]`, `[LOWER-THIRD]`, `[CAPTION]`, `[CALLOUT]`, `[BAR]` + `[HIGHLIGHT]`, `[TIP]`, `[COUNTDOWN]`, `[DISCLAIMER]`, `[BROLL]`, `[TRANSITION]`, `[STYLE]`, `[NOTE]`, `[TODO]`, `[SOURCE]`. CAP builds the shot list, sound-effect files, markers and timeline from them. **No AI is used to plan a cue script, so no API key is needed for that step.** Plain scripts work exactly as before. See `docs/CUE_SCRIPT_GUIDE.md` and `sample_cue_script.md`.
- **New page: Script: Studio.** One script, two views: plain text (write) and a table (time, what you say, cues), with an Insert-a-cue list, live stats and warnings (a cue that would cut a line short, TODOs). Create the shot list straight from it.
- **3-column import.** Open a Timecode | Dialog | Cue cards script (.docx is exact; .pdf is a careful draft to review) and CAP turns it into a cue script.
- **Your own recordings win.** Save a take as `<shot>.wav` in `CAP_Media/dialog/` (names are in the new `recording_sheet.csv`). CAP uses it on the timeline and never replaces it with an AI voice.
- **More Resolve markers.** Music, chapters, scenes, transitions, notes and TODOs arrive as colored markers (markers.edl / markers.csv); they follow the shots when you stretch to the recorded length. `chapters.txt` is ready to paste into a YouTube description.
- **Settings > Recording mode** (larger page, REC banner, blurred paths and keys) and **Settings > Creator tools** (off by default; shows the private explainer pack when the `explainer/` folder exists). The `explainer/` folder is gitignored and never installed.
- Clearer folder guidance: the Output folder card and RESOLVE_IMPORT_NOTES.txt now say to choose the final project folder first, what to do if the folder was moved (choose it again and re-export), and to import timeline.xml with "Automatically import source clips" instead of pre-importing the pictures.
- Fixed: a lower-case tag such as `[whispers]` inside dialog is kept as dialog, not read as a cue.
## 1.0.777 (GitHub release)
- **License is now Apache License 2.0** (was MIT). New `NOTICE` file carries the original creator's attribution, which Apache 2.0 requires every copy and fork to keep; the About page shows it. New `CONTRIBUTING.md` explains what forks must keep (LICENSE, NOTICE, the original About tab), how to add your own About tab, and the trademark note.
- **Gemini key also in Settings > Keys** (with Anthropic and OpenAI), the same key as step 3. Saving, replacing or removing it in either place updates both.
- **Resolve instructions fixed**: markers now say to right-click the timeline in the Media Pool > Timelines > Import > Timeline Markers from EDL (the top Timeline menu can be missing). Same in the dashboard hint and the test checklist.
- **Step 8 redesigned**: every button has its description beside it, in a clearer order (Check Files Only, Export Resolve Data, Make Resolve-ready PNGs, Install Titles Into Resolve, Open Resolve Export Folder, Import Resolve EDL).
- **New button: Open Resolve Installed Titles**, opens the CAP folder inside Resolve's Titles folder so you can delete a finished project's folder. It warns not to delete anything in the main folders.
- GitHub address set in `desktop/desktop.config.json` (links.github).
## 1.0.73b (rasterize fixes)
- **Rasterize keeps both versions.** The paid picture is now saved as `<shot>-rasterized.png` (asset folder, and copied to `resolve_media`). Your SVG and the PNG made from it (`<shot>.png`) are never overwritten. The Resolve export, storyboard sheet and Gallery use the `-rasterized` picture when it exists; delete it to go back to the SVG's PNG.
- **Confirmed: Rasterize never uses the SVG.** It sends the shot's own text file (prompt, style, brand context) to the image provider and saves what comes back.
- **Clear stop on rate limits.** If the image provider refuses two shots in a row, Rasterize stops, saves nothing, charges nothing, and says why (Google keys without billing often have no image quota; wait, enable billing, or switch the image provider to OpenAI). Previously every shot waited through its retries and the run ended without a clear explanation.
- The finished message names the file and says when a run was stopped.
## 1.0.73 (picture follows voice)
- **Pre-flight panel before audio runs.** Replaces the old yes/no box. Shows: key saved, default and per-speaker voices, how many lines or effects, estimated minutes:seconds and characters, and your **remaining ElevenLabs credits** (read from your account; needs the key's *User* permission set to Access, otherwise it says so). Nothing is spent until you press **Record now**. Estimates: about one credit per character; sound effects are not estimated.
- **Stretch each shot to its recorded dialog** (tick it in step 8 or beside Export Resolve Data; same setting). Every shot that has dialog becomes as long as its dialog plus 0.3 s, rounded up to whole seconds (at least 2 s), longer or shorter than planned. Later shots move to follow, shots without dialog keep their planned length. Applies to timeline.xml, timeline.edl, markers, subtitles, timeline.csv and storyboard.html. Shot file names keep their original timecodes. Engine: `meta --stretch-audio`, or `CAP_STRETCH_AUDIO=1`.
- **Audio in the EDL too.** timeline.edl lists dialog and sound effects as audio events (best effort; Resolve versions differ on EDL audio, so the XML is still the recommended way to bring audio in).
- **Waveform strip** on every Audio: Dialog and Audio: FX row (drawn from the mp3; a flat line if a clip cannot be decoded).
- **Backup and restore** (Settings): one small file with folders, style, provider/model choices, voice choices, Rasterize ticks and the project voice files. **API keys are never included.** Restore validates the file, then reloads.
- **Status bar and log in the left menu** under About: a small bar and log window mirror whatever is running, so nobody has to scroll. Settings & Generate and the other pages are unchanged.
- New engine command `credits`; new tests (`tests/test_v1073.py`, extra smoke checks).
## 1.0.7 (first official release)
- **Dialog and sound effects now import with the timeline.** `timeline.xml` carries your recorded dialog on audio track 1 (script order, never overlapping: a long line pushes the next later) and sound effects on audio track 2 (3, 4 ... only if effects overlap), each at its shot's time, pointing at the mp3 files in CAP_Media. `audio_placement.txt` lists where each clip went. Lengths are read from the mp3 itself. Re-export after remaking clips.
- **Storyboard sheet (new).** `CAP_Processed/storyboard.html`: every shot with its picture, time, visual type, spoken words, dialog and effect players and a small checklist, plus totals (shots, planned length, pictures, dialog minutes). Printable to PDF. Written on every Resolve export and by the new **Open storyboard sheet** button on Visuals: Storyboard. Engine command: `storyboard`.
- **Audio runs are harder to break.** Two rate-limit or busy replies in a row stop the run cleanly (finished clips are kept; press Generate again later and only the missing ones are made). A reply that is not real audio is never saved. Clips are written to a temporary name and renamed when complete. A voice that needs a higher plan gets its own clear message.
- **Dashboard** shows an error box instead of dying on an unexpected error.
- **Import notes fix:** the Windows paths in RESOLVE_IMPORT_NOTES.txt printed with a stray character (`\r`); fixed. Notes now explain the audio tracks.
- **Publishing:** `tools/scrub_check.py` also finds OpenAI, Anthropic and ElevenLabs keys and no longer scans node_modules. GITHUB_PACKAGING_1.0.7.md (delivered beside the patch) is a start-to-finish publishing guide.
## 1.0.2 (fresh start)
- **Reset all but keys** (button at the top of Settings & Generate, with a confirmation). Forgets the loaded script and folders, output folder and link, style (brand) choices, words-per-minute, the Generate options and the Rasterize ticks, then reloads so every page (Shotlist, Storyboard, Audio, Gallery) is empty. **Kept:** all API keys, text/image provider and model choices, and your loaded ElevenLabs voice list and default voice. **Never touched:** any file on your computer (scripts, shot files, images, audio, Resolve files); open the folder again to get them back.
- **Get started** on the Start Here page now does the same reset automatically (unless a job is running), then opens Settings & Generate.
- Reload is done by the app itself because in-page reloads are blocked on purpose.
## 1.0.1 (audio: dialog and sound effects with ElevenLabs, new layout)
- **New layout.** Left menu: Settings & Generate, Script: Shotlist, Visuals: Storyboard, Audio: Dialog, Audio: FX, Gallery, Analytics, Settings, About. **Settings & Generate** is now steps 1 to 8: script/folder, output folder, Google key, style, **script parsing** (new Parse dialog / Parse sound FX ticks), **audio**, **visuals** (Generate Assets, Rasterize selected), then Check files / Resolve buttons, with the progress and log below. A bar at the top shows a running job from any tab.
- **Each tab can do its own part.** Script: Shotlist has a small chooser and a text-only parse button; Visuals: Storyboard has one that makes only the pictures (tooltip: must have a pre-parsed script from the shotlist); the two Audio tabs parse (if needed) and record.
- **ElevenLabs.** Settings > ElevenLabs: key (encrypted), Test, one call that lists your voices in three groups (default and community, Voice Lab, your own clones) with their sample links so ▶ plays free. Default voice, plus an optional voice per speaker on the Dialog page.
- **Parse dialog.** One text file per speaker turn in `CAP_Media/dialog` with a Context block, then the spoken text with AI-written delivery tags. Words are verified unchanged. Model `eleven_v4`. Shows estimated minutes:seconds of audio.
- **Parse sound FX.** Separate files in `CAP_Media/fx`, same timecode as the dialog, generated with the ElevenLabs sound-effects endpoint.
- **Listen, score, reparse.** Players, star scores, and **Reparse ticked** remakes only the ticked clips.
- New engine commands `audio-parse`, `audio`, `audio-list`, `voices`; `ingest --dialog --fx`. New: `providers/elevenlabs.py`, `dialog.py`, `docs/ELEVENLABS.md`.
- Not yet run against the live ElevenLabs service (mock server and offline demo only). See docs/ELEVENLABS.md, "Known limits".
## 0.9.9 (OpenAI and Claude, and rasterize only the shots you pick)
- **OpenAI and Claude are in.** Settings > AI providers: choose who writes text (Gemini, Claude or OpenAI) and who makes raster images (Gemini or OpenAI), with a key per provider (stored encrypted, passed to the engine only as environment variables). Engine: `providers/anthropic.py`, `providers/openai.py`, `providers/http.py` (standard library only, no new packages). Nothing here has been run against the real OpenAI or Anthropic services yet; it is tested against a local mock server.
- **Claude cannot make images**, on any plan or API. It is text only here (SVG graphics, script planning, captions). A claude.ai subscription is not an API key; the API is billed separately at console.anthropic.com.
- **Rasterize only what you choose.** Tick **Rasterize** on cards in the Gallery or rows in the Timeline; the button next to Generate says `Rasterize selected (N)`, shows the estimated price, asks you to confirm, and sends ONLY those shots to the image provider. The PNG is saved beside the SVG with the same name (SVG kept), replaces an older PNG of that name, and replaces the copy in `resolve_media` if there is one. Gallery and Timeline show one card per shot (the PNG wins over its SVG). Selection is remembered per project and written to `CAP_Processed/raster_selection.txt`.
- New engine commands: `rasterize <folder> --out <dir> --only 004,007 | --only-file raster_selection.txt [--dry-run]`, `price`, `check-key --provider X`, `models --provider openai|anthropic`.
- **Price estimate** = selected images x price of one image for (provider, model, quality), from a built-in OpenAI table (or your Gemini `cost_per_image_usd`), or your own number (`image_cost_usd`). No API call is made to estimate; text tokens are not included. Unknown model names are priced like the dearest known row and labelled UNVERIFIED. OpenAI's names and prices change; check your dashboard.
- OpenAI image requests ask for 1536x1024; the result is centre-cropped to 16:9 and resized to 1920x1080 PNG.
- Config/env additions: `image_provider`, `anthropic_model`, `openai_text_model`, `openai_image_model` (auto), `image_quality`, `image_cost_usd`, `openai_base_url`, `anthropic_base_url`; `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `CAP_IMAGE_PROVIDER`, `CAP_IMAGE_QUALITY`, ...
## 0.9.5 (engine and dashboard now share one version number)
- About: a "What is H-Med?" box sits above the two cards; it is hidden with them until you press More about H-Med. The Additional contributors tab now also explains that the app was built with Claude and invites the community to refine and fork it.
- Install titles into Resolve now creates `CAP / <your project folder name> /` inside Resolve's Titles folder, so all titles sit in one collapsible CAP bin with a deletable subfolder per video. Not yet seen in a real Resolve.
- **Text colours now reach Resolve.** Cause found from your red-layer save: Resolve stores a layer's colour as 2401/2402/2403/2404 (red/green/blue/alpha) rows in its style array, and our all-white rows were overriding the colour inputs. The .setting writer now writes the SVG's colour there (and in TextN.Red1/Green1/Blue1).
## 0.5.9 engine / 0.7.9 dashboard
- **New folder layout.** Everything CAP makes now lives in two subfolders of the folder you chose: `CAP_Media` (shot .txt files, SVGs, images, .setting files, sidecars, and `resolve_media` with the PNG copies) and `CAP_Processed` (timeline.xml/.edl, markers, subtitle.srt, import notes, master_shot_list.csv, script.txt, sources.txt, _style.txt). Nothing is written loose in your folder, and Resolve files are no longer shared in one global `resolve_exports` folder, so two projects can no longer overwrite each other.
- Choosing an older folder (shot files loose in it) COPIES them into the new layout; your originals are not touched. A script now creates `<script name>_CAP` instead of `<script name>_shots`.
- **Resolve media links.** timeline.xml now writes file locations the way Resolve itself does (`file://localhost/C:/...`, spaces encoded). The import notes say to import `resolve_media` into the Media Pool first (timeline.edl carries no file paths and only links to clips already in the pool) and how to Relink if clips show offline.
- **MultiText .setting rewritten from a real Resolve save** (Text1.* keys, TextOrder, MediaOut). Left-aligned lines are now positioned by their estimated width, because Fusion's Center is the middle of the text box. Text colours are written with names that were not in the sample; see docs/MULTITEXT.md.
- **About page:** the H-Med details (cards and OCEAN framework) are behind a "More about H-Med" button (x or the same button puts them away); a new "Why this tool exists, and how it works" text sits in their place. Tabs: Original creator (built in) plus one tab per entry in `desktop/about-contributors.json` (placeholder tab until someone adds one).
## 0.5.7 engine / 0.7.7 dashboard
- **Editable text for Resolve.** On-screen-text, lower-third, title-card, quote-card and callout shots now get a `.setting` file (one Fusion MultiText node, one layer per line of text) saved beside the SVG, named the same. The SVG stays for the gallery preview; the `.setting` is what you use in Resolve. Built from the SVG's own text, so no extra AI calls and identical wording. Existing SVGs get theirs the next time you click Export or Install titles.
- New button **Install titles into Resolve** copies them to Resolve's user Titles folder (Effects > Titles > CAP after a restart). New `settings` command. Gallery cards show a `.setting` chip and a Show .setting button.
- Resolve cannot take `.setting` files from an XML/EDL, so the PNG stays on the timeline as the position placeholder. Details and one-time verification: docs/MULTITEXT.md.
- Claude and OpenAI providers are NOT in this version (planned for 0.8).
## 0.5.3 engine / 0.7.3 dashboard
- **Resolve: clips on video track 2.** Export now also writes `timeline.xml` (Final Cut Pro 7 XML, V1 left empty, every clip on V2) and `timeline.edl` (Resolve puts EDL clips on V1). Import with File > Import > Timeline. Not verified inside Resolve; if clips land on V1, move them up one track.
- **SVG to PNG.** Resolve cannot import .svg into the Media Pool or an Edit timeline. Export Resolve Data now converts every SVG placeholder to a 1920-wide PNG first (drawn by the Chromium built into the app, no extra software) into `resolve_media`, next to your assets. Raster PNGs are copied there too and win over the SVG. New button: **Make Resolve-ready PNGs**. Transparent areas stay transparent.
- **subtitle.srt is spoken words only.** `**`/markdown, `[bracketed cues]` and speaker labels (`HOST:`, `[HOST]`, names used as labels) are removed. Then one AI pass per ~40 shots decides what is actually spoken; it may only delete words (anything reworded or added is rejected). Falls back to the rule-based cleanup if there is no key or the call fails.
- **markers.edl carries the notes** (visual type and why) after the shot name, so they show in Resolve's marker window.
- `RESOLVE_IMPORT_NOTES.txt` is written with every export (also shown in the dashboard), including the warning that a timeline start other than 01:00:00:00 puts clips at the 1-hour mark.
- Script import: a References / Bibliography / Sources section at the end of the document is kept out of the shots and saved as `sources.txt` for fact-checking. The PDF reader (pypdf) installs itself the first time it is needed, and `Start-Dashboard.bat` installs any missing Python add-ons on start.
- Not done: pictures inside a PDF are not extracted or matched to shots.
## 0.5.0 engine / 0.7.0 dashboard
- **Script import.** Drop a script (.txt .md .docx .pdf) on Generate: `cap ingest` plans it into shot files (`NNN_HH-MM-SS_slug.txt`), `_style.txt`, `master_shot_list.csv` and a plain `script.txt`. The AI only returns line ranges, so your wording and order are copied by code, never retyped. Timestamps come from word count at a speaking pace (default 150 wpm, editable). Anything needing a real logo, screenshot, person, clip or data is flagged "needs sourced asset". Folders of shot files still work exactly as before. PDF reading needs `py -m pip install pypdf` once; old `.doc` must be saved as `.docx`.
- Dashboard: new **Shotlist** tab (before Timeline) shows every shot with its AI prompt; click one for the script, style, why and full prompt; copy a prompt. Opens by itself after a script is planned.
- Fix: a malformed SVG from the model (for example a bare `&`) used to crash the whole run with a traceback. It is now repaired automatically; if still unusable the shot is asked once more, then gets a plain fallback card, and the run continues.
- Dashboard: **Clear** button next to Copy diagnostics dismisses a failed run's panel and log.
- Dashboard: saved-key handling uses Electron's async safeStorage when available (removes the "safeStorage.decryptString is deprecated" warning). Untested on Windows.
## 0.4.0 engine / 0.6.0 dashboard
- Dashboard: **Retry failed shots** button in a new **run summary** card (made, placeholders, images, not done, time, models used, estimated image cost). Retry re-runs Generate; finished shots are skipped.
- Dashboard: Generate shows an **estimate** (shots to draw, rough time, image cost) before you press the button, with no API calls.
- Dashboard: Gallery **Regenerate** (one shot, replaces its file) and **Open in browser** (SVG preview).
- Dashboard: **Copy diagnostics** after an error, on a model-list failure and on Start Here. Version, settings, engine check and last log; API key, folder paths, user name and e-mail addresses are removed.
- Dashboard: Start Here has a privacy note and a License / Report a bug box. The links use `links.github` in `desktop.config.json` (currently `PLACEHOLDER-FOR-GITHUB`).
- Dashboard: Settings > **Image model (Nano Banana)** picker (Auto or any Gemini image model Google lists for your key); passed as CAP_IMAGE_MODEL.
- Engine: new `estimate` command (one JSON line, no API calls); `scan` prints a `CAP_SUMMARY {...}` line; `models --pick-image NAME`; `doctor` shows provider and image model.
- Engine: provider scaffold (`src/cap/providers/`, config `provider`, env CAP_PROVIDER). Gemini only; Claude and OpenAI are stubs with a documented contract. See docs/PROVIDERS.md.
- New public README (edit before release). Copilot is not planned.
## 0.3.3 engine / 0.5.3 dashboard
- Fix: when raster images are on but your plan has no image quota (`limit: 0`), the run no longer stops. Images are switched off for the rest of the run (Google is asked once), and that shot and every later photo shot become SVG placeholders. With placeholders off, the old stop-with-a-message behaviour remains.
## 0.3.2 engine / 0.5.2 dashboard
- **Every shot gets an SVG.** Stock-footage, b-roll, video, animated-background and unknown-type shots, and still-image shots while raster images are off, now get a flat-vector placeholder of the shot's final frame instead of being skipped. Camera and duration words ("drone movement tracking forward", "6 seconds") are removed from the brief first. The sidecar records `placeholder: true` and the original strategy. Real PNGs are still made for still images when images are switched on.
- Dashboard: new checkbox on Generate, "Make a placeholder SVG for every shot" (on by default). Off = the old behaviour. Config key `generate_every_shot`, env CAP_GENERATE_EVERY_SHOT.
- Short prompts (under 6 words) and empty prompts no longer skip a shot in this mode; the weak-prompt note still appears, and an empty prompt falls back to the shot's Why and script.
- The "AI-slop" note is now "generic stock phrases (tip only, never blocks)". It was never what skipped a shot.
- Still skipped on purpose: audio, transcription, research and fact-check rows (nothing to draw), and a shot whose prompt is identical to one already made.
## 0.3.1 engine / 0.5.1 dashboard
- Engine: failures stop sooner. Default retries 4 -> 2 (waits about 6s then 12s, or exactly what Google asks for in a 429 "retryDelay"). When a model stays busy the next best listed models are tried straight away; a busy spell no longer changes your remembered model.
- Engine: a 429 for the DAILY free quota is told apart from the per-minute one. That model is skipped for the rest of the run and the next model is used; if all are used up the run stops with a clear message.
- Engine: 4 failed shots in a row (any errors) now stop the run.
- Engine: the output folder is test-written before any Gemini call. If it cannot be written, nothing is sent to Gemini and the message says so. A write error mid-run stops the run instead of repeating.
- Engine: `auto` now prefers stable models, then Flash-Lite (largest free allowance), then Flash, then Pro; previews last.
- Engine: env CAP_MAX_RETRIES and CAP_SECONDS_BETWEEN_REQUESTS.
- Dashboard: red **Stop now** button inside the progress card; after 2 retry/failure lines a hint appears. The Generate page says when your chosen model was retired and which one is really used.
## 0.3.0 engine / 0.5.0 dashboard
- Engine: **live model discovery.** `text_model` now defaults to `auto`: the engine asks Google which models your key can use and remembers the one that worked (`config/model_cache.json`). A retired model (404 "no longer available") is no longer a dead end: Google's suggested replacement is tried first, then the live list. The reason for each switch is printed.
- Engine: new `models` command (`--json --refresh --probe --test NAME --pick NAME`); `doctor` shows the model in use. `check-key` names the model that answered.
- Engine: `--limit` counts failed attempts (it used to keep trying every shot); a run stops after the same error 3 times in a row, or at once when no model works (`no_model`).
- Engine: `import-csv` with a missing file explains that the step is optional.
- Dashboard: Settings > **Gemini model** dropdown (Auto, Google's live list, Refresh, Test top models); the choice is passed to the engine as CAP_TEXT_MODEL. Generate shows the model in use.
- Dashboard: new **About** tab beside Settings (H-Med on YouTube, creator terms, editorial principles, OCEAN pillars in ocean blue / cherry red / emerald / plum / gold). The About paragraph left the Start Here screen.
- Brand card: OCEAN border colours now have explicit hex values; Advocacy is plum purple.
- `Start-Dashboard.bat` and `Check-Engine.bat` (no PowerShell script-policy problem).
## 0.2.0 engine / 0.4.0 dashboard
- Engine: "Gemini busy" (503) is now retried with waits, then a lighter fallback model; a run stops early (resumable) if Gemini stays busy.
- Engine: `--out` writes assets and sidecars to any folder; `meta --export-dir`; `--brand on|off`; `--series`.
- Engine: brand context card (palette, rules, per-type and per-series direction) with an on/off "fresh" switch.
- Engine: `version`, `doctor` and `selftest` commands; offline demo mode (CAP_OFFLINE_DEMO=1) needs no key or network.
- Dashboard: drives this engine directly (profile "python"); the old npm profile still works (`"engine": "npm"`).
- Dashboard: installed exe bundles the engine (cap.exe), so users need no Python.
- Dashboard: brand palette, dismissible messages, style-context toggle, raster-image option.
## 0.1.0
- First engine release.
