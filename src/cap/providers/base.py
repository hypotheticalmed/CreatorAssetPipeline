"""The contract every AI provider must meet so the pipeline never needs to know which one it is talking to.

The pipeline only ever calls these two methods on a client object:

    generate_text(prompt, system=None, google_search=False) -> (text: str, usage: dict, raw)
    generate_image(prompt, aspect="16:9")                    -> (png_or_jpeg_bytes: bytes, usage: dict)      # optional

`usage` must contain at least {"model": "<the model that really answered>"}.
Every failure must be raised as `cap.gemini_client.GeminiError` (the name is historical; it is provider-neutral)
with one of ERROR_KINDS, so retry, fallback, stop-early and the dashboard messages keep working unchanged.
"""
from __future__ import annotations

# kind            meaning                                             retried?  stops the run?
ERROR_KINDS = {
    "overloaded": "provider is busy (HTTP 503/529 style)",            # yes       after 3 shots in a row
    "rate_limit": "too many requests per minute",                     # yes       -
    "quota_daily": "today's free quota for this model is used up",    # no        moves to next model; stops if all used
    "quota_zero": "this model has no quota on your plan",             # no        yes (images: switch to SVG instead)
    "auth": "key missing, wrong or not allowed",                      # no        yes
    "model_gone": "model retired or not available to this account",   # no        moves to next model
    "no_model": "no model worked for this key",                       # no        yes
    "safety": "blocked by the provider's safety filter",              # no        -
    "empty": "the model returned nothing",                            # no        -
    "other": "anything else",                                         # no        -
}

CAPABILITIES = ("text", "image", "search", "list_models")


class ProviderNotAvailable(Exception):
    """The provider is known but not implemented in this version, or its package/key is missing."""
