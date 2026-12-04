# ElevenLabs: spoken dialog and sound effects (1.0.1)

CAP can turn the spoken lines of your script into audio files (mp3), and write sound effects, with ElevenLabs. Nothing is sent to ElevenLabs until you press a **Generate ... audio** button and confirm the size.

## 1. Account and key (about 5 minutes)
1. Sign in at elevenlabs.io with your paid plan. Credits are used by speech and by sound effects; Settings > Subscription shows what is left.
2. Open your profile (bottom left) > **API keys** > **Create API key**. Name it "CAP".
3. If the page offers permissions, tick **Text to speech**, **Sound effects** and **Voices: Read**. (A key with "All" access also works. A key that cannot read voices will fail on Load voices.)
4. Copy the key. It is shown once.
5. CAP > **Settings** tab > **ElevenLabs** card > paste > **Save** > **Test**. "Key accepted" means it works.
6. Press **Test and load my voices**. One call lists the voices your key can use and saves each voice's **sample link**. Playing a sample (the ▶ button) uses no credits.
7. Choose a voice: pick one in a dropdown and press **Use as default voice**. Groups: default and community voices, voices saved in your Voice Lab, and your own instant clones (voices you own).
8. Optional, per script: **Audio: Dialog** > "Voices for this script" gives each speaker (HOST, JOE ...) their own voice.

The key is kept encrypted on this computer (Windows) and is passed to the engine only as `ELEVENLABS_API_KEY`. It is never written to a project folder, and diagnostics remove it.

## 2. Make dialog
- **Settings & Generate**, step 5: tick **Parse dialog** (and **Parse sound FX** if wanted), then **Create shot list**. Or use **Audio: Dialog** > **Generate dialog audio**, which parses first when needed.
- Files: `CAP_Media/dialog/<shot>.txt` (+ `.mp3`). One file per speaker turn; a second speaker in the same shot gets `<shot>_p2`. Each file starts with a **Context** block (the script type from your Style box and a short summary of the whole video), then **Dialog**.
- Only the Dialog text is spoken. The AI adds delivery tags such as `[whispers]` or `[laughs]` and may NOT change, drop or reorder your words (checked in code; a rewrite is thrown away and the line stays untagged).
- Model `eleven_v4` (setting `elevenlabs_model`). It reads the tags; it has no speed or stability sliders.
- **Estimate:** after parsing you see minutes:seconds of speech (words at 150 words per minute plus a small allowance per tag). It is an estimate of audio length, not of credits; the confirmation box also shows characters.

## 3. Make sound effects
- Tick **Parse sound FX**. The text provider reads each shot's script and stage directions (for example "(a jet roars overhead)") and writes one short sound prompt per shot that needs one, to `CAP_Media/fx/<shot>.txt`, with the same timecode in the name as the dialog. Dialog files never contain the background sound.
- **Audio: FX** > **Generate sound FX audio** makes them with the ElevenLabs sound-effects endpoint (same key).
- Sound effects are not part of the minutes estimate beyond their stated duration. Their credit cost is not estimated.

## 4. Listen, score, redo
**Audio: Dialog** and **Audio: FX** list every clip with a player, a 5-star score (saved as `<shot>.score.json`) and a **Reparse** tick. **Reparse ticked (N)** remakes ONLY the ticked clips. With nothing ticked, Generate makes only clips that have no audio yet, so finished work is never paid for twice.

## 4b. Getting the audio into Resolve
Press **Export Resolve Data**. `timeline.xml` now holds your dialog on audio track 1 and sound effects on audio track 2, placed at each shot's time, with `audio_placement.txt` listing every clip. If Resolve shows the audio as offline, relink to `CAP_Media\dialog` and `CAP_Media\fx`. Re-export after remaking clips. A long spoken line pushes the lines after it later (so voices never overlap); check the drift against your picture.

## 5. Files and settings
| Item | Where |
|---|---|
| Dialog / FX text and audio | `CAP_Media/dialog/`, `CAP_Media/fx/` |
| Voice choices | `CAP_Processed/audio_voices.json` |
| Video summary used as context | `CAP_Processed/audio_context.txt` |
| Engine commands | `audio-parse`, `audio`, `audio-list`, `voices` |
| Config keys | `elevenlabs_model`, `elevenlabs_output_format` (mp3_44100_128), `dialog_wpm`, `elevenlabs_base_url` |

## Known limits
- Written against ElevenLabs' public documentation and a local mock server; not yet run against the live service. Model and endpoint names can change.
- The context block is NOT spoken and is not sent to the voice model (it would be read aloud). It is used when the AI writes the delivery tags, so consistency comes from the tags and from using the same voice.
- Voice grouping depends on what the API reports (`is_owner`, category). If your account will not filter by type, voices are sorted locally and a few may land in a different group.
- Very long lines: one request is limited by ElevenLabs (10,000 characters for v4). Script lines are far shorter, but a single huge paragraph would be refused.


## Remaining credits (1.0.73)
The pre-flight panel reads `GET /v1/user/subscription` (character count, limit, tier). Your API key needs **User: Access**; without it the panel says "Remaining credits unknown" and everything else still works. Speech is estimated at about one credit per character; sound effects are not estimated.
