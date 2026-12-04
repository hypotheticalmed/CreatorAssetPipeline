"""v3 (EXPERIMENTAL, not verified against the live API): fact-check mode.

Asks Gemini (with Google Search grounding, free-tier eligible) to check each shot's Facts,
then DISCARDS any citation whose domain is not in approved_sources.json. The allow-list is
enforced in our code, never trusted to the model."""
from __future__ import annotations

import csv
import html
import json
from pathlib import Path
from urllib.parse import urlparse

from .parser import scan_folder

SYSTEM = ("You are a careful fact-checker for a medical/cannabis education channel. For each claim, say "
          "SUPPORTED, PARTIALLY_SUPPORTED, UNSUPPORTED or NEEDS_HUMAN_REVIEW and explain in one sentence. "
          "Never invent a source. Prefer government, medical-institution and peer-reviewed sources. "
          "Return JSON only: {\"claims\":[{\"claim\":str,\"verdict\":str,\"explanation\":str}]}")


def domain_allowed(host_or_url: str, approved: dict) -> bool:
    host = (urlparse(host_or_url).hostname or host_or_url).lower()
    for domains in approved.values():
        for d in domains:
            d = d.lower().lstrip(".")
            if host == d or host.endswith("." + d):
                return True
    return False


def split_sources(text: str) -> list[str]:
    return [t.strip() for t in text.replace(";", "\n").splitlines() if t.strip()]


def audit_declared_sources(shot: dict, approved: dict) -> dict:
    """Offline check: are the Sources you wrote in the shot file on the approved list?"""
    ok, bad = [], []
    for src in split_sources(shot.get("sources", "")):
        (ok if domain_allowed(src, approved) else bad).append(src)
    return {"approved": ok, "not_approved": bad}


def grounded_sources(resp) -> list[dict]:
    out = []
    try:
        md = resp.candidates[0].grounding_metadata
        for ch in (md.grounding_chunks or []):
            web = ch.web
            out.append({"title": getattr(web, "title", "") or "", "uri": getattr(web, "uri", "") or ""})
    except (AttributeError, IndexError, TypeError):
        pass
    return out


def run_factcheck(folder: str, approved: dict, client=None, log=print) -> dict:
    fp = Path(folder)
    shots = [s for s in scan_folder(fp) if s["facts"]]
    report = []
    for s in shots:
        entry = {"shot": s["stem"], "declared": audit_declared_sources(s, approved),
                 "claims": [], "citations": [], "dropped_citations": [], "error": ""}
        if client:
            try:
                text, _, resp = client.generate_text("Facts to check:\n" + s["facts"], system=SYSTEM, google_search=True)
                try:
                    entry["claims"] = json.loads(text.strip().strip("`").removeprefix("json").strip()).get("claims", [])
                except json.JSONDecodeError:
                    entry["claims"] = [{"claim": "(unparsed)", "verdict": "NEEDS_HUMAN_REVIEW", "explanation": text[:400]}]
                for src in grounded_sources(resp):
                    # grounding URIs are redirects; the page title is normally the real domain
                    keep = domain_allowed(src["title"], approved) or domain_allowed(src["uri"], approved)
                    (entry["citations"] if keep else entry["dropped_citations"]).append(src)
            except Exception as exc:  # report, never crash the batch
                entry["error"] = str(exc)[:300]
        report.append(entry)
        log(f"{s['stem']}: {len(entry['citations'])} approved / {len(entry['dropped_citations'])} dropped citations")

    (fp / "factcheck.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    with (fp / "citations.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["shot", "title", "uri", "approved"])
        for e in report:
            for c in e["citations"]:
                w.writerow([e["shot"], c["title"], c["uri"], "yes"])
            for c in e["dropped_citations"]:
                w.writerow([e["shot"], c["title"], c["uri"], "no"])
    rows = "".join(f"<li><b>{html.escape(e['shot'])}</b>: " + ", ".join(
        f"<a href='{html.escape(c['uri'])}'>{html.escape(c['title'] or c['uri'])}</a>" for c in e["citations"]) + "</li>"
        for e in report)
    (fp / "sources.html").write_text(f"<html><body><h1>Approved sources</h1><ul>{rows}</ul></body></html>", encoding="utf-8")
    summary = "\n".join(f"{e['shot']}: " + "; ".join(f"{c.get('verdict')}: {c.get('claim')}" for c in e["claims"])
                        for e in report)
    (fp / "summary.txt").write_text(summary or "No shots with Facts: fields.", encoding="utf-8")
    return {"shots_checked": len(report)}
