# Cue scripts: put your editing vision in the script

A cue script is an ordinary script with extra lines in `[SQUARE BRACKETS]`. Each cue says what should happen at that moment of the video.
CAP reads the cues and builds your shot list, sound-effect prompts, markers and Resolve timeline from them.
**No AI is used to plan a cue script**, so the same script always gives the same shots, and you do not need an API key for that step.

Plain scripts with no cues keep working exactly as before (the AI plans the shots).

## How timing works

* `[AT 00:01:10]` (or `[AT 1:10]`) says the next line starts at that time. This is exact.
* Without an `[AT]`, lines follow each other by word count at your speaking pace (Studio > Pace, default 150 words a minute).
* `[PAUSE 2s]` adds silence. `[PACE slow|normal|fast]` changes the speed used for the estimate.
* Every cue starts a new shot at its own moment, so a card or a sound lands where you wrote it.
* If an `[AT]` arrives before the lines above it could be spoken, the Studio warns you ("they will be cut short").

## The cues

| Cue | What it does |
|---|---|
| `[HOST]` or `[VOICE name]` | Who speaks the lines that follow (any ALL-CAPS name). |
| `[AT hh:mm:ss]` | The next line starts here. |
| `[PAUSE 2s]` | Silence. |
| `[PACE slow]` | Speaking speed for timing estimates. |
| `[CHAPTER name]` / `[SCENE name]` | A timeline marker. Chapters also write `chapters.txt` for YouTube. |
| `[FX] text` / `[FX 3s] text` | A sound effect at this moment (made with ElevenLabs sound generation). |
| `[AMBIENCE] text` | A background bed, also made as a sound effect (up to about 20 seconds). |
| `[MUSIC in, mood]` `[MUSIC duck]` `[MUSIC out]` | Music cues. They become Resolve markers; CAP does not make music. |
| `[CARD] text` | A full-screen text card (an SVG graphic). |
| `[CARD name] text` then `[REPEAT name]` | A named card you can bring back later. |
| `[LOWER-THIRD] text`, `[CAPTION] text`, `[CALLOUT] text` | Other on-screen text. |
| `[BAR] A \| B \| C` then `[HIGHLIGHT] B` | A strip of words along the bottom, lighting one (or `A & B`). |
| `[TIP] Title \| body \| pinned note` | A tip card. |
| `[COUNTDOWN 5-1]` | The spoken numbers in the lines after it each get a numeral card. |
| `[DISCLAIMER] text` | A small reusable disclaimer (bring it back with `[REPEAT disclaimer]`). |
| `[BROLL] idea` | Marks the shot as b-roll to source, with your idea as the note. |
| `[TRANSITION] dissolve` | A marker for the edit. |
| `[STYLE] text` | The visual style for the shots that follow. |
| `[NOTE]` `[TODO]` `[SOURCE url]` | Notes to yourself. TODO shows in the warnings; SOURCE is saved to `sources.txt`. |

Lines starting with `#` or `//` are comments. Anything else on a line is dialog. A delivery tag such as `[whispers]` (lower case) inside dialog is kept for ElevenLabs.

## What CAP writes

Next to the usual shot files: `cue_sheet.csv` (every cue and its shot), `cues.json` and extra markers in `markers.edl` (music, chapters, transitions, notes), `recording_sheet.csv` (each line and the file name to save your own recording as), `chapters.txt`, `sources.txt` and `cue_warnings.txt`.

## Your own recordings (.wav) win over the AI voice

Save each take in `CAP_Media/dialog/` named exactly like its shot (the `recording_sheet.csv` lists the names), for example `003_00-00-25_start-with-your-feet.wav`.
CAP uses the .wav in `timeline.xml` / the EDL at the cue time, and never replaces it with an AI voice.

## Honest limits

* Timing inside a block of lines is an estimate from word count. Use `[AT]` wherever exactness matters.
* Music is marked, not generated. Sound effects and ambience are generated (they cost ElevenLabs credits).
* Importing a 3-column script from a PDF is a careful draft: always review it. Word (.docx) imports are exact.
