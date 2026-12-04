# Resolve MultiText .setting files (0.7.7)

For text-style shots (on-screen-text, lower-third, title-card, quote-card, callout) CAP writes `<shot name>.setting` beside the SVG.
The SVG is what the gallery shows; the `.setting` is what you use in Resolve. Both carry the same words, because the
`.setting` is built from the SVG's own `<text>` elements (no extra AI call).

Per layer: words, font (Arial by default, from the SVG), Regular/Bold/Italic/Bold Italic, size (SVG px / 1080), colour, left/centre/right and position.

## Use in Resolve
- Dashboard: **Install titles into Resolve**, restart Resolve, Effects > Titles > **CAP > <your project folder name>** (one subfolder per video, so you can delete finished ones). Drag onto the timeline over the placeholder PNG.
- Or drag a `.setting` file from Explorer straight onto the timeline.
- Resolve cannot take `.setting` files through an XML or EDL import, so the PNG stays on the timeline as a position placeholder.

## Files you edit by hand
Line 1 of each generated file contains `CAP-GENERATED`. Regenerating refreshes files that still have it. Delete that word from a file you edited
and CAP never overwrites it. `py run_cap.py settings <folder> --force` overwrites regardless.

## Verify once (important)
Since 0.7.9 the layout is copied from a 3-layer MultiText node saved from a real Resolve install (Text1.*, Text2.*, Text3.* keys,
TextOrder, MediaOut). Not seen in that sample, so unverified: the text-colour input names (written as `TextN.Red1/Green1/Blue1`) and
the centre/right Justification numbers (0 / 1; left is -1). If colours come out white, or a layer is mis-placed:
1. In Resolve, make a MultiText node, set one layer to a clearly different colour, select the node and press Ctrl+C.
2. Paste into Notepad and send that text.
Fusion's Center is the middle of the text box, so left-aligned lines are positioned from an estimated text width: expect small nudges.
All Resolve-specific values live at the top of `src/cap/settings_file.py`.

## Settings (config/config.json, all optional)
- `setting_types`: list of visual types that get a `.setting` (default: on-screen-text, lower-third, title-card, quote-card, callout)
- `setting_seconds` (default 5) and `setting_fps` (default 24): default clip length
