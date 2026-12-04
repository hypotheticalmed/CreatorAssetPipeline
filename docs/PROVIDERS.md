# Providers (Gemini, Claude, OpenAI)

| Provider | Text (SVG, planning, captions) | Raster images | Key from |
|---|---|---|---|
| Google Gemini | yes | yes (needs paid quota) | aistudio.google.com/apikey |
| Anthropic Claude | yes | **no, on any plan or API** | console.anthropic.com (API billing is separate from a claude.ai subscription) |
| OpenAI | yes | yes | platform.openai.com/api-keys |

ElevenLabs (audio only, 1.0.1) is separate: see [ELEVENLABS.md](ELEVENLABS.md). It is not a text or image provider.

Choose in the dashboard (Settings > AI providers) or config/env: `provider` = text, `image_provider` = images (`CAP_PROVIDER`, `CAP_IMAGE_PROVIDER`). Keys: `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` (or `*_api_key` in config/config.json).

**Status:** the OpenAI and Claude clients are written against the public REST APIs and tested with a local mock server (`tests/test_v099.py`). They have not been run against the live services by the author. OpenAI image model names and prices change often.

## Rasterize only what you pick
`py run_cap.py rasterize <shots folder> --out <assets folder> --only-file CAP_Processed\raster_selection.txt` (or `--only 004,007`). `--dry-run` prints the image count and estimated price as JSON and calls nothing. Each PNG (1920x1080) is saved beside its SVG, overwrites an older PNG of the same name and the copy in `resolve_media`; the SVG is untouched. A key/credit/auth failure stops the run after one failure. The dashboard writes `raster_selection.txt` from the Rasterize checkboxes.

## How the price estimate works
`selected images x price of one image`. Per-image prices (USD, 1536x1024) in `src/cap/pricing.py`:
- OpenAI gpt-image-1: low 0.016, medium 0.063, high 0.25. gpt-image-1.5: 0.013 / 0.05 / 0.20. gpt-image-1-mini: 0.006 / 0.015 / 0.052.
- Model left on `auto` is priced as gpt-image-1 (the dearest row) because the real model is chosen at run time. An unlisted model is priced the same and labelled UNVERIFIED.
- Gemini: `cost_per_image_usd` (default 0.039).
- Your own number: `image_cost_usd` (dashboard: "My price per image") overrides everything.
Text tokens are not included (normally cents). It is an estimate, not a quote.

## The contract (`providers/base.py`)
A client needs `generate_text(prompt, system=None, google_search=False) -> (text, usage, raw)`; image providers also `generate_image(prompt, aspect="16:9") -> (bytes, usage)`. `usage` must include `{"model": ...}`. Every failure must be raised as `GeminiError` with one `kind` from `ERROR_KINDS` (overloaded, rate_limit, quota_daily, quota_zero, auth, model_gone, no_model, safety, empty, other). `providers/http.py` maps HTTP statuses to those kinds.

## Adding one
1. New client class in `providers/`, one line in `REGISTRY`, a branch in `_build` (`providers/__init__.py`).
2. Mock-server tests like `tests/test_v099.py`.
3. Dashboard: add it to the provider lists and `KEY_ENV` in `desktop/lib/secrets.js`.

Azure OpenAI or other OpenAI-compatible gateways: set `openai_base_url` (env `OPENAI_BASE_URL`). Copilot was dropped: no simple public API for this use.
