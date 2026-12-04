"""Visual type normalisation. Free-text types ("stock or AI-generated video") map to a
canonical type and a generation strategy (image | svg | none) via config/visual_types.json."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from .config import config_dir

EMBEDDED_STRATEGIES = {
    "image": "image",
    "still-image": "image",
    "icon": "svg",
    "infographic": "svg",
    "timeline": "svg",
    "graph": "svg",
    "chart": "svg",
    "diagram": "svg",
    "news-headline": "svg",
    "website-mockup": "svg",
    "social-post": "svg",
    "map": "svg",
    "lower-third": "svg",
    "callout": "svg",
    "title-card": "svg",
    "quote-card": "svg",
    "comparison": "svg",
    "on-screen-text": "svg",
    "animated-graphic": "svg",
    "animated-background": "none",
    "video": "none",
    "stock-footage": "none",
    "b-roll": "none",
    "audio": "none",
    "transcription": "none",
    "research": "none",
    "fact-check": "none"
}

# Ordered: first match wins. Phrases seen in real shot lists.
SYNONYMS = [
    (r"news.?headline|headline|newspaper", "news-headline"),
    (r"website|screenshot|web ?page|mock-?up", "website-mockup"),
    (r"social", "social-post"),
    (r"lower.?third", "lower-third"),
    (r"title.?card", "title-card"),
    (r"quote", "quote-card"),
    (r"on.?screen text|text overlay|kinetic", "on-screen-text"),
    (r"animated background", "animated-background"),
    (r"animated|motion graphic", "animated-graphic"),
    (r"infographic", "infographic"),
    (r"timeline", "timeline"),
    (r"chart", "chart"),
    (r"graph", "graph"),
    (r"diagram", "diagram"),
    (r"map", "map"),
    (r"callout", "callout"),
    (r"comparison", "comparison"),
    (r"icon", "icon"),
    (r"fact.?check", "fact-check"),
    (r"research", "research"),
    (r"audio|sound|music", "audio"),
    (r"transcri", "transcription"),
    (r"stock", "stock-footage"),
    (r"b.?roll", "b-roll"),
    (r"video|footage|clip", "video"),
    (r"still|image|photo|picture", "image"),
]


@lru_cache(maxsize=1)
def strategy_table() -> dict[str, str]:
    p = config_dir() / "visual_types.json"
    table = dict(EMBEDDED_STRATEGIES)          # always have the defaults, even if the file is missing
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        table.update({k: v for k, v in data.items() if not k.startswith("_")})
    return table


def normalize_visual_type(raw: str) -> tuple[str, str]:
    """Return (canonical_type, strategy). Unknown -> ('image', 'image') with raw kept elsewhere."""
    text = (raw or "").strip().lower()
    if not text:
        return "unknown", "none"
    slug = re.sub(r"[\s_]+", "-", text)
    table = strategy_table()
    if slug in table:
        return slug, table[slug]
    for pattern, canon in SYNONYMS:
        if re.search(pattern, text):
            return canon, table.get(canon, "none")
    return "unknown", "none"
