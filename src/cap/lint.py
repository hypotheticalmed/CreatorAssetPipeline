"""Prompt linting: catch bad prompts BEFORE they cost money."""
from __future__ import annotations

import re

SLOP_PHRASES = ["diverse group", "diverse medical", "smiling warmly", "modern office", "brightly lit",
                "8k", "masterpiece", "vibrant colors", "cutting-edge", "state-of-the-art", "sunlit"]
MOTION_WORDS = re.compile(r"\b(\d+[- ]second|seconds?\b|duration|handheld|tracking shot|pans?\b|zoom(s|ing)? (in|out)|particle effects?)", re.I)


def lint_prompt(shot: dict) -> list[str]:
    prompt = shot.get("prompt", "")
    strat = shot.get("strategy", "none")
    issues: list[str] = []
    words = prompt.split()
    if not words:
        return ["EMPTY prompt"]
    if len(words) < 12:
        issues.append(f"very short ({len(words)} words): output will be generic")
    low = prompt.lower()
    hits = [p for p in SLOP_PHRASES if p in low]
    if hits:
        issues.append("generic stock phrases (tip only, never blocks): " + ", ".join(hits))
    if strat in {"image", "svg"} and MOTION_WORDS.search(prompt):
        issues.append("contains motion/duration language but output is a still frame")
    if strat == "svg" and not re.search(r"[\"“'‘]", prompt) and not shot.get("script"):
        issues.append("SVG type with no quoted text and no script: model will invent wording")
    if strat == "svg" and shot.get("visual_type") in {"chart", "graph", "infographic", "timeline", "comparison"} \
            and not re.search(r"\d", prompt + shot.get("facts", "")):
        issues.append("data graphic with no numbers in prompt/Facts: placeholders will be used")
    return issues
