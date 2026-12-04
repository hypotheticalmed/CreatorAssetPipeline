"""Launcher used by PyInstaller and for running from the project root: python run_cap.py scan ..."""
import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from cap.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
