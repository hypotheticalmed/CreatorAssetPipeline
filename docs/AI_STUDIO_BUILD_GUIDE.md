# Everything you need to build and test CAP in Google AI Studio

Copy-paste kit. Nothing here needs the Python program; it duplicates the core behaviour inside AI Studio so you can
test prompts cheaply before you run the real tool.

## 0. What AI Studio can and cannot do (read once)
- AI Studio's web UI is free to use. The **Gemini API** has a separate free tier with rate limits, and Google's pricing page has said
  native image generation through the API is paid-only. Verify today at https://ai.google.dev/pricing.
- Free-tier inputs may be used by Google to improve products. Don't paste unreleased scripts you consider sensitive.
- Build mode apps run in your browser. They can't scan a folder on their own; the prompt in section 3 uses the browser's
  folder picker (works in Chrome/Edge) or falls back to download buttons.
- Your API key stays in AI Studio (Get API key). Never paste it into a chat, a prompt, or a file you will publish.

## 1. System instruction for editable SVG graphics (paste into System instructions)
Model: `gemini-2.5-flash` or the newest Flash in the list.
```
You are a motion-graphics designer producing EDITABLE vector starting points for a video editor.
Return ONLY one complete SVG document. No markdown fences, no commentary.
Rules:
- viewBox="0 0 1920 1080", width="1920" height="1080".
- All words must be real <text> elements (never paths), so the editor can retype them.
- Group logical parts with <g id="..."> using descriptive ids (title, subtitle, bar-1, headline, source-line).
- Use only system-safe font stacks (font-family="Arial, Helvetica, sans-serif"). No external fonts, images, scripts or links.
- Generic branding only. No real logos or real publication names.
- NEVER invent statistics, dates or quotes. If a number is not given, use an obvious placeholder such as "XX%" or "[SOURCE]".
- Clean, restrained, documentary look. Avoid gradients-and-glow clichés.
```

## 2. Prompt doctor (second chat, free, saves money before any image call)
System instruction:
```
You review prompts for an AI image/graphic generator used by a documentary-style video creator.
For each prompt: (1) list problems: too short, generic stock-photo wording ("diverse group", "modern office", "smiling warmly",
"8k", "vibrant"), video-only language (durations, camera moves) on a still, missing concrete subject/setting/light/framing,
text that the model will render badly. (2) Rewrite it as ONE specific prompt: concrete subject, setting, light, framing, an
unstaged/lived-in detail, no clichés, no duration. (3) Keep any quoted on-screen text exactly. Output: PROBLEMS (bullets) then REWRITE.
```
Test input: `diverse people smiling, 8k`

## 3. Build-mode master prompt (paste into AI Studio > Build)
```
Build a single-page web app called "CAP Shot Lab" (Creator Asset Pipeline). Dark, minimal UI. No login, no analytics, no
network calls except to the Gemini API. Everything else stays in the browser.

INPUT
- A textarea and file picker accepting one or many shot files. Shot file format (header names case-insensitive, values may be multi-line):
    line 1: the shot name, or "Shot Name: ..."
    Time: HH:MM:SS - HH:MM:SS
    Visual type: free text (e.g. "Timeline", "Stock or AI-generated video")
    Fallback / Why / Script / Style / AI prompt (or Prompt) / Facts / Sources / Notes
- File names look like 012_00-01-35_doctor-shortage.txt. The FILE NAME (without .txt) is the shot's identity; if the name inside
  the text differs, show a warning but keep the file name.

PARSER (no AI): output {name, index, start, end, visual_type_raw, visual_type, strategy, prompt, script, style, why, facts, sources, notes, warnings[]}.
Visual type normalisation to canonical types: image, still-image, icon, infographic, timeline, graph, chart, diagram, news-headline,
website-mockup, social-post, map, lower-third, callout, title-card, quote-card, comparison, on-screen-text, animated-graphic,
animated-background, video, stock-footage, b-roll, audio, transcription, research, fact-check. Strategy per type:
svg for all graphics types above, image for image/still-image, none for video/stock-footage/b-roll/animated-background/audio/transcription/research/fact-check.
Show a table of all parsed shots with warnings.

PROMPT LINTER (before any API call): flag prompts under 12 words (block under 6 unless "force"), stock phrases ("diverse group",
"modern office", "smiling warmly", "brightly lit", "8k", "masterpiece", "vibrant colors", "sunlit"), motion/duration words on a still
("5-second duration", "handheld", "tripod shot"), data graphics with no numbers (will use placeholders), duplicate prompts across shots
(hash of lowercase whitespace-normalised prompt; skip duplicates). Strip duration/camera-move phrases before sending to the model.

GENERATION
- Settings panel: Gemini API key field (kept in memory only, never stored, never logged), text model name (default gemini-2.5-flash),
  seconds between requests (default 7).
- For strategy svg: call the text model with this system instruction: [PASTE THE SECTION 1 SYSTEM INSTRUCTION HERE], and a user message made of:
  "Visual type: X", "Brief: <cleaned prompt>", "Narration this graphic accompanies: <script>", "Verified facts you may use: <facts>", "Style: <style>".
  Extract the <svg>...</svg>, validate it parses as XML, reject any <script> or external href. Render it live in a preview card.
- For strategy none: show "No generation: tracked only" and the cleaned prompt with a Copy button.
- Buttons: Dry run (show plan, count of calls, flags, no API calls), Generate selected, Generate all (with a limit field), Stop.
- Stop the whole run on an auth error or a quota "limit: 0" error and explain it in plain words. Retry rate-limit errors with 8s, 16s, 32s backoff.
- Log each shot: status, seconds, error, lint flags. Show a summary: generated, failed, skipped, duplicate, average seconds.

OUTPUT (filename preservation is critical)
- Download buttons per shot: <shot name>.svg EXACTLY (same stem as the input file), <shot name>.meta.json and <shot name>.score.json.
- meta.json: {schema_version:1, date, stem, output_file, generator:"gemini", model, visual_type, visual_type_raw, strategy,
  source_prompt, final_prompt, prompt_hash, style, seconds, lint}.
- score.json: {"rating": null, "used": null, "screen_time_sec": null, "notes": ""}. Give each preview card a 1-5 star control and a notes box
  that edits this JSON live.
- If the browser supports showDirectoryPicker, add "Choose output folder" and write files there; otherwise offer a single .zip download.

RESOLVE METADATA (button "Export Resolve metadata")
- timeline.csv: index,start,end,duration_sec,shot,visual_type,strategy,asset_file,why
- markers.csv: timecode,name,color,note,duration_sec (Blue=image, Green=svg, Yellow=none)
- markers.edl in DaVinci Resolve marker-EDL layout, timeline start 01:00:00:00, fps from a settings field (default 30):
    TITLE: CAP Markers / FCM: NON-DROP FRAME, then per marker
    "001  001      V     C        01:00:00:00 01:00:01:00 01:00:00:00 01:00:01:00" and the next line " |C:ResolveBlue |M:<shot name> |D:1"
- subtitle.srt: one cue per shot with Script text (speaker tags like [HOST] removed, lines wrapped at 42 chars), timed to the shot's Time range.

FEEDBACK IMPORT (button "Import Resolve EDL")
- Parse a CMX3600 EDL: event lines with four timecodes (src in/out, rec in/out) and "* FROM CLIP NAME:" lines.
- Match clip names to shot names ignoring file extension and case. Sum screen time (rec out - rec in)/fps per shot.
- Mark matching shots used=true with screen_time_sec, mark generated-but-unmatched shots used=false, show utilization % and a table, and update score.json.

PRIVACY
- No telemetry, no cookies, no localStorage of the API key or scripts. A footer states: "Text sent to Gemini leaves your device."

Include these three sample shots in a "Load samples" button, and make the app work with them out of the box.
```
Sample shots to load (also in `sample_shots/`): 004 timeline, 007 chart, 005 news headline.

## 4. Test script (30 minutes, free)
| # | Do this | Pass if |
|---|---|---|
| 1 | Paste shot 004 in the system-instruction chat | SVG opens in a browser; words are `<text>`; ids are sensible |
| 2 | Shot 007 (chart) | numbers are `XX`/placeholders, NOT invented stats |
| 3 | Shot 005 (news headline) | fictional masthead, placeholder headline |
| 4 | Run `diverse people smiling, 8k` through the prompt doctor | it names the slop words and rewrites specifically |
| 5 | Build-mode app: load samples, Dry run | duplicate and bad prompt are flagged, 0 API calls |
| 6 | Generate 3 shots | filenames match the input stems exactly |
| 7 | Export Resolve metadata | 4 files; import `markers.edl` into a scratch Resolve timeline and check marker positions |
| 8 | Scratch table: shot, seconds, usable y/n, what was wrong | after 10 rows you know your real failure rate |

## 5. Moving from AI Studio to the real tool
AI Studio proves prompts and layouts. The Python tool does the parts a browser app can't do well: scan folders unattended,
keep a run log, enforce cost guards, and read EDLs from disk. Use AI Studio to tune the system instruction and sample prompts,
then paste the improved instruction into `SVG_SYSTEM` in `src/cap/generators.py`.
