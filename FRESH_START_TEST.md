# Fresh start-to-finish test (Windows, PowerShell)

One package, one folder, one path. Do the steps in order. Each step says what you should see; if you don't see it, stop and use the fix.
Nothing from earlier attempts is used. **Ignore any old npm / `src/cli.ts` copy**: this package contains everything.

You need: **Python 3.10 or newer** (python.org, tick "Add python.exe to PATH") for Part 1, and **Node.js 20 or newer** (nodejs.org) for Parts 2 and 3.

---
## Part 0: Clean slate (2 minutes)
```powershell
mkdir C:\CAP
Expand-Archive -Path "$HOME\Downloads\CreatorAssetPipeline-v1.0.78-Complete.zip" -DestinationPath C:\CAP
cd C:\CAP\CreatorAssetPipeline
dir
```
You should see: `src`, `desktop`, `config`, `sample_shots`, `tests`, `run_cap.py`, `requirements.txt`, `package.json`, `Start-Dashboard.bat`, `Check-Engine.bat`, `FRESH_START_TEST.md`.
(Use a short path with no spaces, like C:\CAP. Do not unzip on top of an old folder.)

## Part 1: The engine (no key needed for steps 1 to 5)
```powershell
py --version
py -m pip install -r requirements.txt
py run_cap.py version
```
Expect: `Python 3.1x`, packages install, then `Creator Asset Pipeline engine: python v1.0.78`.
**This line is how you tell you have the right engine.** If it says v0.1.x or v0.2.x, or `src\cap` is missing, you are on an old copy: delete it and redo Part 0.

```powershell
py run_cap.py doctor
```
Expect all `PASS` except one `WARN` about the API key (fine for now).

```powershell
py run_cap.py selftest
```
Expect ten `PASS` lines and `SELFTEST: 10/10 passed`. This runs the whole pipeline offline (parse, generate, brand on/off, skip repeats, Resolve files, EDL feedback, report) with a clearly labelled DEMO generator. **If this passes, the engine is installed correctly and nothing else can be wrong with the engine itself.**

### Step 6: Your API key
```powershell
Copy-Item config\config.example.json config\config.json
notepad config\config.json
```
Paste your key between the quotes after `"gemini_api_key":`, save, close. (`config.json` is git-ignored.)
```powershell
py run_cap.py check-key
```
Expect `Key works. Model gemini-... said: ready`.

**Which Gemini model is used? You never have to know.** The default is `auto`: the engine asks Google which models your key can use, tries the best one, and remembers the one that worked (`config\model_cache.json`). If Google retires a model (the `404 ... no longer available` error), it switches by itself and prints why. To see or choose:
```powershell
py run_cap.py models            # the list Google gives your key
py run_cap.py models --probe    # also tests the top 4 with one tiny call each: ok / no_quota / gone
py run_cap.py models --pick gemini-3.5-flash-lite    # save a choice ("--pick auto" to undo)
```
The list cannot say which models are free; only the `--probe` test can ("no_quota" means no free quota on your plan).

**If you see `503 UNAVAILABLE ... high demand`** (what you saw before): that is Google's server being busy, **not your key**. v0.2 now waits and retries up to 4 times, then tries a lighter model automatically, and prints what it is doing (`Gemini busy (...), retrying in 8s`). If it still fails, wait a few minutes and run the same command again. Finished shots are never redone.

### Step 7: Your real shot list
**Where does `master_shot_list.csv` come from?** It is optional. It is just a spreadsheet exported by the earlier AI Studio build, one row per shot. Your copy came back to you beside this guide (`master_shot_list.csv`). Save it somewhere simple such as `C:\CAP_test\master_shot_list.csv` and use that real path (the `C:\path\to\...` in examples is a placeholder). No spreadsheet? Put your own shot files (`001_00-00-00_name.txt`) in `C:\CAP_test\shots` and skip the first line.
```powershell
py run_cap.py import-csv "C:\CAP_test\master_shot_list.csv" C:\CAP_test\shots
py run_cap.py parse C:\CAP_test\shots
py run_cap.py scan C:\CAP_test\shots --out C:\CAP_test\assets --dry-run
```
With your 33-shot list expect: 33 files written; parse shows `8 animated-graphic`, `4 on-screen-text`, `4 still-image`, `17 stock-footage`;
the dry run ends with `{'would_generate': 33}` and `est. image cost $0.0`.
(All 33 shots get a free SVG: 16 graphics plus 17 footage/photo shots as placeholder frames. Untick "Make a placeholder SVG for every shot" in the app, or set `generate_every_shot` to false, to skip footage and photo shots instead.) The dry run makes **no API calls and costs nothing**. Read any `!` warnings: they flag weak prompts before you spend anything.

### Step 8: One real asset
```powershell
py run_cap.py scan C:\CAP_test\shots --out C:\CAP_test\assets --limit 1
```
Expect one line ending `generated` (`--limit 1` now counts failed tries too, so it can never run past one). If the same error happens 3 times in a row the run stops by itself with the reason. Open `C:\CAP_test\assets\*.svg` in a browser. Also look at the `.meta.json` and `.score.json` beside it.
Then five more: `py run_cap.py scan C:\CAP_test\shots --out C:\CAP_test\assets --limit 5` (finished shots are skipped, only new ones are made).

### Step 9: Brand on vs off (the "fresh" switch)
```powershell
py run_cap.py scan C:\CAP_test\shots --out C:\CAP_test\assets_fresh --limit 1 --brand off
```
Compare the SVG in `assets_fresh` (only your shot's own prompt) with the one in `assets` (brand palette and rules applied). Pick a series with `--series cannabliss` (see `config\brand\brand_card.json`).

### Step 10: Resolve files, then the report
```powershell
py run_cap.py meta C:\CAP_test\shots --out C:\CAP_test\assets --export-dir C:\CAP_test\resolve_exports
py run_cap.py report C:\CAP_test\shots --out C:\CAP_test\assets
```
Expect `timeline.csv`, `markers.csv`, `markers.edl`, `subtitle.srt` in `resolve_exports`, and a report with cost, speed, failures, duplicates and bad prompts.
Test the markers: in Resolve's Media Pool, right-click the timeline > Timelines > Import > Timeline Markers from EDL > `markers.edl` (the top Timeline menu may be missing; the right-click route works).

### Step 11: EDL feedback
```powershell
py run_cap.py feedback C:\CAP_test\shots sample_edl\sample_cut.edl --out C:\CAP_test\assets
```
(For real use, export an EDL from Resolve: File > Export > Timeline > EDL.) Expect `used: ... unused: ...`; open any `.score.json` to see `used` and `screen_time_sec` filled in.

**Part 1 done = the engine works with your key and your data.**

---
## Part 2: The dashboard (development window)
**Easiest: double-click `Start-Dashboard.bat`** in the project folder. It runs in cmd.exe, so the PowerShell message *"npm.ps1 cannot be loaded because running scripts is disabled"* never appears.

Prefer typing? In PowerShell use `npm.cmd run desktop` (the `.cmd` avoids the blocked script), or fix it once for your user (safe, no admin needed): `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, answer Y, open a new window. Typing `cmd` first and running `npm run desktop` there also works.
```powershell
node --version
npm.cmd run desktop
```
First run installs Electron (a few minutes). A window opens. Then:
1. **Start Here** shows the steps. **About** (next to Settings) has H-Med on YouTube, how we work with creators, editorial principles and the five OCEAN pillars.
2. **Generate**, card 1: drag `C:\CAP_test\shots` onto the window (or Choose Folder). Expect `33 shot files`.
3. Card 2: leave "same folder as the shot files" ticked, or untick it and choose `C:\CAP_test\assets`.
4. Card 3: your key. In development the engine also finds `config\config.json`; saving it here too is fine. Press **Test key**.
5. Card 4: **Style context** On/Off and a Series. Off = fresh, nothing from the brand card is sent.
6. Press **Generate Assets**. Watch Files scanned / processed / Assets generated / Errors. Show log shows the exact engine command it ran.
7. **Settings > Gemini model**: a dropdown filled by Google for your key. "Refresh list from Google" re-asks, "Test top models" marks which really work on your plan. Leave it on **Auto** unless you have a reason.
8. **Gallery**: thumbnails, click stars to rate (writes `.score.json`). **Timeline**: all shots in order, ready or missing. **Export Resolve Data** and **Import Resolve EDL** buttons do Step 10 and 11 for you. **Analytics** fills in after the EDL import.

## Part 3: The Windows exe
```powershell
npm run build:exe
```
This does everything: installs build tools, builds the engine into `cap.exe` (PyInstaller), builds the app (electron-builder), and copies the result to **`dist\CreatorAssetPipeline.exe`** (takes several minutes the first time).
Run the exe, then: Choose Folder > paste your key in card 3 (the exe has no `config.json`; the key is stored encrypted by Windows) > Generate Assets.
The exe is unsigned: SmartScreen may say "Windows protected your PC" (More info > Run anyway).
Where the exe keeps things: `%APPDATA%\CreatorAssetPipeline` (settings, key, config copy). To start completely fresh, close the app and delete that folder.
For a faster-starting version use `npm run build:installer` instead.

## If something fails
| You see | Meaning | Do |
|---|---|---|
| `'py' is not recognized` | Python not on PATH | reinstall Python, tick "Add python.exe to PATH", open a new PowerShell |
| `No module named 'google'` or `'PIL'` | packages missing | `py -m pip install -r requirements.txt` |
| `v0.1.x` or no `src\cap` | old engine | delete the folder, redo Part 0 |
| `503 UNAVAILABLE` / "Gemini busy" | Google overloaded, not your key | wait and rerun; it retries and falls back by itself |
| `404 ... no longer available` | Google retired that model | v0.3 switches by itself; or `py run_cap.py models --probe`, or Settings > Gemini model |
| `No Gemini text model worked` | none of Google's models answered for your key | `py run_cap.py models --probe` and send me the output |
| `npm.ps1 cannot be loaded` | PowerShell script policy | double-click `Start-Dashboard.bat`, or `npm.cmd run ...` |
| `FileNotFoundError ... master_shot_list.csv` | placeholder path used | use the real path to your CSV (Step 7), or skip it |
| `Cannot write files to the output folder` / `FileNotFoundError ... .svg` | the output folder cannot be written (drive path, permissions, security software) | choose another Output folder (e.g. `C:\CAP_test\assets`); nothing was sent to Gemini |
| "today's free quota is used up" | a daily free limit (resets daily) | check aistudio.google.com/rate-limit; use Flash-Lite (largest allowance) or wait |
| `429` / "Rate limit reached" | too many requests per minute | rerun; raise `seconds_between_requests` in `config\config.json` |
| `quota_zero` / `limit: 0` | images need a paid plan | leave images off (SVG only), or enable billing |
| `No API key` | key not found | Step 6 (config.json) or paste it in the app |
| `No shot files ... found` | wrong folder or file names | files must look like `001_00-00-00_name.txt` |
| dashboard "Failed to start ... Is Python installed" | `py` not on PATH for the dashboard | same as the first row |
| `npm` errors during `build:exe` | Node or Python missing | `node --version`, `py --version` |
| Anything else | | run `py run_cap.py doctor` and send me its output plus the red text |

## What to send me after your run
`py run_cap.py doctor`, `py run_cap.py models --probe`, the output of Step 7's dry run, and `py run_cap.py report C:\CAP_test\shots --out C:\CAP_test\assets`.

## What the notes after a shot mean (they never block a shot)
- `contains motion/duration language but output is a still frame`: the prompt was written for video; the camera/duration words are dropped and you get the final frame.
- `placeholder frame (swap in real footage later)`: a footage, photo or video shot drawn as an SVG stand-in.
- `generic stock phrases (tip only)`: words like "diverse group" or "modern office" tend to give bland results.
- `very short`, `no quoted text`, `no numbers`: the model will invent wording or use XX% placeholders.

---
## Part 4 (0.9.9): OpenAI, Claude and rasterizing only chosen shots
1. **Keys.** Dashboard > Settings > AI providers. Paste an OpenAI key (and/or an Anthropic key) > Save > Test. Test only lists models, so it spends nothing.
2. **Providers.** Text provider: leave on Gemini, or try Claude/OpenAI. Image provider: OpenAI (or Gemini). Claude is not offered for images because it cannot make them. Image quality: Draft is cheapest. The price line under "Models and price" shows the estimated price of ONE image.
3. **Pick shots.** Generate as usual (free SVGs). Open Gallery (or Timeline) and tick **Rasterize** on the few shots worth paying for.
4. **Price check.** Press **Rasterize selected (N)** (next to Generate, or at the top of Gallery/Timeline). A box shows the image count, provider, model, quality, the estimated total and how it was worked out. Cancel spends nothing.
5. **Confirm.** Only the ticked shots are sent. When finished, the Gallery card shows a PNG with a green "rasterized" chip; the `.svg` is still in `CAP_Media`.
6. **Resolve.** Press **Export Resolve Data** again. The raster PNG replaces the SVG-converted one in `resolve_media`; re-import that folder (or Relink) in Resolve.
7. **Offline check (no key, no cost):** `$env:CAP_OFFLINE_DEMO=1; py run_cap.py rasterize C:\path\to\CAP_Media --only 001 --dry-run` prints the estimate; without `--dry-run` it makes a grey demo PNG.

---
## Part 5 (1.0.1): ElevenLabs audio, new layout
**Updating an existing install (drop-in):** close the dashboard, unzip `CAP-patch-v1.0.78.zip` over your CAP folder (say Yes to replace), run `py run_cap.py version` (expect `v1.0.78`), start `Start-Dashboard.bat`. No new Python packages. Your keys, settings and projects are untouched.

**No-key check (offline demo):**
```powershell
$env:CAP_OFFLINE_DEMO=1
py run_cap.py ingest sample_script.txt --out C:\CAP\demo --dialog --fx
py run_cap.py audio C:\CAP\demo\CAP_Media --kind dialog --dry-run
```
Expect dialog and fx text files and a line like `about 0:10 (min:sec) of audio`.

**With your ElevenLabs key:**
1. elevenlabs.io > profile > API keys > create a key (Text to speech, Sound effects, Voices read). Copy it.
2. Dashboard > Settings > ElevenLabs card > paste > Save > Test. Expect "Key accepted by ElevenLabs".
3. **Test and load my voices.** Expect three groups with counts. Press ▶ next to a dropdown: a sample plays and no credits are used. Press **Use as default voice**.
4. Settings & Generate: choose a short script (3 to 5 lines first). Step 5: tick **Parse dialog** and **Parse sound FX**, press **Create shot list**. Expect the minutes:seconds estimate under it.
5. **Audio: Dialog** > **Generate dialog audio** > OK. Expect players. Listen, star one, tick **Reparse** on another and press **Reparse ticked (1)**: only that one is remade.
6. **Audio: FX** > **Generate sound FX audio**. Check the effect matches the script's sound.
7. Check your ElevenLabs credits. If a number looks wrong, copy diagnostics from the progress panel and report it.

## Part 6 (1.0.2): fresh start
1. With a script loaded (Shotlist and Storyboard filled), open **Settings & Generate** and press **Reset all but keys**, then OK.
2. Expect: the window reloads, the input and output folders are empty, Shotlist, Storyboard and the Audio tabs are empty, style is back to default. **Settings tab: keys still show "Saved"**, and your voice list and default voice are still there.
3. Your files are untouched: choose the old folder again and the shot list, images and audio reappear.
4. On **Start Here** press **Get started**: same reset, then it opens Settings & Generate.

## Part 7 (1.0.7): audio in the timeline, storyboard sheet
1. With dialog recorded (and sound effects if you made them), press **Export Resolve Data**. Open the export folder: expect `timeline.xml`, `audio_placement.txt` and `storyboard.html`.
2. Resolve: File > Import > Timeline > `timeline.xml`. Expect B-roll on V2, dialog on A1 in order, effects on A2. If audio is red/offline, relink to `CAP_Media\dialog` and `\fx`.
3. Visuals: Storyboard > **Open storyboard sheet**. Expect a page in your browser with every shot, picture, dialog player and checkboxes. Print > Save as PDF works.
4. If you hit the ElevenLabs rate limit mid-run, the run stops with "ElevenLabs is limiting requests"; later, press Generate again and only the missing clips are made.

## Part 8 (1.0.73): pre-flight, stretch, waveforms, backup, side log
1. Audio: Dialog, press **Generate dialog audio**. A panel lists key, voices, size and remaining credits. **Cancel** spends nothing; **Record now** starts.
2. After clips exist, each row shows a waveform strip above the player.
3. Tick **Stretch each shot to its recorded dialog** (step 8) and press **Export Resolve Data**. The log says how many shots changed. Import timeline.xml in Resolve: shots now match the voice length. Untick and export again for planned timing.
4. timeline.edl now also lists audio events (try it if you like; the XML is the dependable route for audio).
5. Settings > **Backup and restore**: back up, press Reset all but keys, then restore. Folders and choices return; keys were never touched.
6. Start any parse: the small bar and log under **About** in the left menu follow it without scrolling.

## Part 9 (1.0.73b): Rasterize
1. Gallery: tick Rasterize on one shot, press **Rasterize**, confirm the price.
2. When it works, the log says `saved <shot>-rasterized.png`; the card switches to that picture with a "rasterized" label. Find it in `CAP_Media` and in `CAP_Media\resolve_media`, beside the SVG's own PNG.
3. If the image provider is rate limited, the run stops after two shots with the reason, saving and charging nothing.
4. Export Resolve Data: the timeline uses the `-rasterized` picture.

## Part 10 (1.0.777): license, keys, step 8
1. Settings > Keys now lists **Google Gemini key** first. Save or remove it there and step 3 on Settings & Generate follows, and the other way round.
2. Settings & Generate step 8: each button has a description beside it. Try **Open Resolve Installed Titles** (after Install Titles Into Resolve): it opens the CAP folder inside Resolve's Titles folder.
3. About page bottom note says Apache License 2.0; `LICENSE`, `NOTICE` and `CONTRIBUTING.md` are in the project folder.
4. Export Resolve Data, then open `RESOLVE_IMPORT_NOTES.txt`: step 2 explains the right-click route for markers.

## Part 11 (1.0.78): cue scripts
1. Open the dashboard, **Script: Studio**, Settings > Creator tools ON, press **Load the demo script**. Switch between **Text** and **Table** view: the table lists time, what you say and the cues. The stats line shows shots, words and run time.
2. Click **Insert a cue**, choose `[CARD]`, and see the table update. Type `[AT 0:02]` early in the script: a warning says the lines above would be cut short.
3. **Create shot list from this script**: the Settings & Generate page opens with a "Cue script detected" note. It needs no API key. Run it. In the output folder check `CAP_Processed`: `cue_sheet.csv`, `cues.json`, `chapters.txt`, `recording_sheet.csv`.
4. Audio: Dialog and FX pages list lines and effects. Copy any .wav next to a line, named like the line (see `recording_sheet.csv`): it shows as recorded and is skipped by Record.
5. Export Resolve Data, then import `markers.edl` as before: music, chapter and transition markers appear in colors.
6. Script: Studio > **Import a 3-column script** with a .docx table: the result is a cue script to review.
7. Settings > **Recording mode** ON: the page enlarges, a REC banner shows, and paths and keys blur. Turn it off again.
8. Settings > **Creator tools** OFF: the Creator card disappears from the Studio.
