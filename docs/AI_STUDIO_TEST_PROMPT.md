# Duplicating and testing CAP inside Google AI Studio

AI Studio's web UI is free to use. That is NOT the same as the Gemini API free tier: image generation through the
API has historically been paid-only (verify at https://ai.google.dev/pricing, it changes). Text models, including the
one that writes SVG graphics, have a free tier. So the cheap test is: SVG in AI Studio first, images second.

## Test A: SVG graphics (free). Do this first.
1. AI Studio > Create new chat > model `gemini-2.5-flash` (or the newest Flash listed).
2. Paste this into **System instructions**:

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
3. Paste this as the user message (this is exactly what the program sends for shot 004):

```
Visual type: timeline

Brief: Horizontal four-step timeline: "1 You film", "2 We research and script", "3 We edit together", "4 You approve before it goes live". Circles on a single line, short label under each, muted teal accent

Narration this graphic accompanies:
[HOST]
Here's how collaboration with us works.

Style: Clean, horizontal, restrained

Overall channel look: Documentary look, natural light, authentic and unpolished, no stock-photo gloss, no text unless specified. No watermarks, no logos, no distorted text, no uncanny faces.
```
4. Copy the output into a file named `test.svg`, open it in a browser, then in Inkscape or Resolve Fusion. Check: text is editable text, no invented numbers, ids are sensible.
5. Repeat with `007_..._story-count-chart` (look for invented numbers) and `005_..._headline-media-stereotype`.

## Test B: Image generation (paid on the API; check AI Studio's model list)
1. New chat > pick the image-capable model (name contains "image"). Set aspect ratio 16:9 if offered.
2. Paste shot 001's prompt plus the style line:
```
Close, low-angle photograph of a worn wooden kitchen table with a handwritten notebook, a half-finished mug of tea and a phone propped against a stack of books, early morning window light, shallow depth of field, lived-in and unstaged
Visual style: Documentary, natural light
Documentary look, natural light, authentic and unpolished, no stock-photo gloss, no text unless specified. No watermarks, no logos, no distorted text, no uncanny faces.
Single still frame, 16:9 widescreen composition.
```
3. Run it 3 times. Same prompt 3 outputs = your real "variation" and "slop" sample. Note the output pixel size: it will NOT be 3840x2160.

## Test C (optional): rebuild the tool inside AI Studio "Build"
Paste into Build mode:

```
Build a single-page web app "CAP Shot Previewer". The user pastes one shot file in this format:
line 1 = shot name; "Time: HH:MM:SS - HH:MM:SS"; "Visual type: ..."; "Why: ..."; "Script:" (multi-line); "Style: ..."; "AI prompt:" (multi-line).
Parse it into {name, visual_type, prompt, script, start, end}, show the parsed fields, run a prompt linter
(flag prompts under 12 words, stock phrases like "diverse group", "modern office", "8k", and video language like
"5-second duration" on a still), then call Gemini to return ONE editable SVG using the system instruction above,
render it live, and show a Download .svg button that saves it as <shot name>.svg EXACTLY (filename preservation).
Never invent statistics: use XX% placeholders. Show a rating 1-5 control and a JSON sidecar preview
{"rating":null,"used":null,"notes":""} next to the download.
```
Build-mode apps run on AI Studio's own key, so this tests prompt behaviour, not your CAP code. Your local Python program is the real product.

## Reading the results
Keep a scratch table: shot | model | seconds | usable? (y/n) | what was wrong. Ten rows of this is worth more than any architecture meeting.
