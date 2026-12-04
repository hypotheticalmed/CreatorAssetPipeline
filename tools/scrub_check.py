"""Pre-publish privacy scan. Run from the project root:  python tools/scrub_check.py
Exits 1 if it finds anything that should not go public. Add your own words to PERSONAL_TERMS
(your name, channel, email, city) -- or pass them: python tools/scrub_check.py "My Name" "mychannel"
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PERSONAL_TERMS: list[str] = []          # <- edit: your real name, channel name, handle, city

PATTERNS = {
    "Google/Gemini API key": r"AIza[0-9A-Za-z_\-]{30,}",
    "OpenAI / Anthropic API key": r"sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{32,}",
    "ElevenLabs API key": r"\bsk_[0-9a-f]{32,}\b",
    "Generic secret assignment": r"(?i)(api[_-]?key|secret|token|password)\"?\s*[:=]\s*\"[^\"\s]{16,}\"",
    "Email address": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    "Windows user path": r"(?i)[A-Z]:\\Users\\[^\\\s]+",
    "Unix home path": r"/(?:home|Users)/[a-z0-9_.-]+/",
    "Private IP": r"(?<![\d.=<>v^~])(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2})(?![\d.])",
}
ALLOW_EMAIL = {"noreply.github.com"}      # GitHub no-reply addresses are fine
SKIP_DIRS = {".git", "__pycache__", ".venv", "output", ".pytest_cache", "build", "dist", "node_modules", "release", "engine"}
SKIP_NAMES = {"package-lock.json"}                      # third-party metadata (author emails, versions)
SKIP_PREFIXES = ("desktop/test/", "tests/")                       # deliberate fake secrets used by tests
SKIP_SUFFIX = {".png", ".jpg", ".jpeg", ".zip", ".exe", ".pyc"}
PLACEHOLDERS = ("YOUR_KEY_HERE",)
PATH_PLACEHOLDERS = ("<", "...", "%USERNAME%", "YourName")


def files():
    for p in ROOT.rglob("*"):
        if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS) and p.suffix.lower() not in SKIP_SUFFIX:
            yield p


def main(argv: list[str]) -> int:
    terms = [t for t in PERSONAL_TERMS + argv if t]
    problems: list[str] = []

    cfg = ROOT / "config" / "config.json"
    if cfg.exists():
        problems.append("config/config.json exists locally (fine) -- make sure it is git-ignored: "
                        + ("OK, ignored" if "config/config.json" in (ROOT / ".gitignore").read_text() else "NOT IGNORED!"))

    for p in files():
        if p.name == "scrub_check.py" or p.name in SKIP_NAMES or p.relative_to(ROOT).as_posix().startswith(SKIP_PREFIXES):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = p.relative_to(ROOT)
        for label, pat in PATTERNS.items():
            for m in re.finditer(pat, text):
                hit = m.group(0)
                if label == "Email address" and any(a in hit for a in ALLOW_EMAIL):
                    continue
                if label == "Windows user path" and any(x in hit for x in PATH_PLACEHOLDERS):
                    continue
                if label == "Generic secret assignment" and any(ph in hit for ph in PLACEHOLDERS):
                    continue
                problems.append(f"{rel}: {label}: {hit[:40]}")
        for t in terms:
            if re.search(re.escape(t), text, re.I):
                problems.append(f"{rel}: personal term '{t}'")

    # git history check (only if this is a git repo)
    if (ROOT / ".git").exists():
        try:
            emails = subprocess.run(["git", "log", "--format=%ae%n%ce"], cwd=ROOT, capture_output=True, text=True).stdout.split()
            bad = sorted({e for e in emails if not e.endswith("noreply.github.com")})
            for e in bad:
                problems.append(f"git history contains non-noreply author email: {e}")
            hist = subprocess.run(["git", "log", "-p", "--all", "-G", "AIza[0-9A-Za-z_-]{30,}", "--format=%h"], cwd=ROOT,
                                  capture_output=True, text=True).stdout.strip()
            if hist:
                problems.append("API-key-looking string found in git HISTORY. Revoke that key, then rewrite history or recreate the repo.")
        except FileNotFoundError:
            problems.append("git not installed; skipped history check")

    if problems:
        print("SCRUB CHECK FAILED:\n  " + "\n  ".join(problems))
        return 1
    print("Scrub check passed: no keys, emails, personal paths or listed personal terms found.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
