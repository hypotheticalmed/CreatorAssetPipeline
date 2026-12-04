"""Per-image price ESTIMATES. Nothing here calls an API and nothing here is a quote.

How an estimate is made:   selected images  x  price of ONE image for (provider, model, quality)
  * OpenAI: built-in table below (USD per 1536x1024 image, from OpenAI's published pricing when this version was written).
  * Gemini: config "cost_per_image_usd" (default 0.039).
  * Claude: cannot make images, so it is never priced here.
  * You can always override with config "image_cost_usd" (or env CAP_IMAGE_COST_USD): your number wins.
Text tokens (the SVG/planning calls) are NOT included; they are usually cents per run.
Prices and model names change; a model not in the table is priced like the closest known one and flagged as unverified.
"""
from __future__ import annotations

OPENAI_IMAGE_USD = {
    "gpt-image-1":      {"low": 0.016, "medium": 0.063, "high": 0.25},
    "gpt-image-1.5":    {"low": 0.013, "medium": 0.05,  "high": 0.20},
    "gpt-image-1-mini": {"low": 0.006, "medium": 0.015, "high": 0.052},
}
ASSUMED_FOR_UNKNOWN = "gpt-image-1"       # the most expensive known table row, so an unknown model is not under-estimated


def per_image_usd(cfg: dict, quality: str | None = None) -> tuple[float, str]:
    """(usd for one image, plain-language note about how sure we are)."""
    if cfg.get("image_cost_usd") not in (None, ""):
        return float(cfg["image_cost_usd"]), "your own price (image_cost_usd)"
    prov = str(cfg.get("image_provider") or "gemini").lower()
    if prov == "gemini":
        return float(cfg.get("cost_per_image_usd", 0.039)), "Gemini price from config (cost_per_image_usd)"
    if prov == "openai":
        q = str(quality or cfg.get("image_quality") or "medium").lower()
        q = q if q in ("low", "medium", "high") else "medium"
        model = str(cfg.get("openai_image_model") or "auto").strip()
        if model in OPENAI_IMAGE_USD:
            return OPENAI_IMAGE_USD[model][q], f"OpenAI {model}, {q} quality, built-in table"
        if model.lower() in ("", "auto"):
            return OPENAI_IMAGE_USD[ASSUMED_FOR_UNKNOWN][q], (f"model is on auto, so priced as {ASSUMED_FOR_UNKNOWN} {q} (the real model "
                                                              "is chosen when you run; set your own price to be exact)")
        return OPENAI_IMAGE_USD[ASSUMED_FOR_UNKNOWN][q], f"UNVERIFIED: '{model}' is not in the built-in table; priced as {ASSUMED_FOR_UNKNOWN} {q}"
    return 0.0, f"{prov} does not generate images"


def estimate_images(cfg: dict, count: int) -> dict:
    usd, note = per_image_usd(cfg)
    return {"images": count, "per_image_usd": round(usd, 4), "total_usd": round(usd * count, 2), "provider": cfg.get("image_provider", "gemini"),
            "model": cfg.get("openai_image_model") if str(cfg.get("image_provider")).lower() == "openai" else cfg.get("image_model", "auto"),
            "quality": cfg.get("image_quality", "medium") if str(cfg.get("image_provider")).lower() == "openai" else "",
            "note": note}
