# Brand context (the dossier, learned once, used cheaply)

A line like "See document brand_identity.MD" does nothing: Gemini cannot open files, it only sees the text the program sends.
Sending the full dossier and onboarding brief would cost roughly 17,000 to 20,000 tokens on every asset (estimate).

Instead the documents were distilled once into **`config/brand/brand_card.json`** (about 470 tokens always, plus up to about 110 for the asset type and series). The engine sends only what a shot needs: `core` + the line for its visual type + the line for the chosen series. The full documents are never loaded; keep them as your masters and edit the card when they change.

## The switch
- Dashboard: Generate screen, card 4 "Style context" (checkbox + series list, shows tokens per asset).
- Command line: `--brand on|off` and `--series <id>` on `scan`.
- Default: `config/project_style.json` -> `"brand_context": { "enabled": true }`. Env `CAP_BRAND_CONTEXT=on|off` overrides it; the command-line flag overrides both.
- **Off = fresh:** nothing from the card is sent and the visual-style keys of `project_style.json` (`style_suffix`, `negative_notes`, `visual_style`, `channel_type`, `pace`) are not used. Technical settings (resolution, fps, formats) and the rules that keep SVG valid and editable still apply.
- Every asset's `.meta.json` records `brand_context` (on/off, card version, modules, tokens) so you can compare results with and without.

## What the card contains
`core` (identity, palette 119B15 / 19E01E / 9B1197 / 9B1511 / 15119B, look, 8 hard rules), `by_type` (chart, timeline, news-headline, title-card with OCEAN border colours, lower-third, quote-card, ...), `by_series` (CannaBliss, CannaCalm/S.A.F.E., C.R.A.F.T., G.A.M.E.S./EEE, No-High, High-Deas/Budd-E, documentary, interviews, short-form), `resolve` (4K, DaVinci Wide Gamut, 30 fps, marker colour conventions), and `unconfirmed` (items your own documents say are unsettled). Business details (finances, creator terms, release forms) were left out on purpose.

## Keep it private
The card describes a real brand. For a public repo keep `config/brand/brand_card.json` out (it is in `.gitignore`) and publish `brand_card.example.json`.
