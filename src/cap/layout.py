"""Project folder layout (0.7.9). Everything CAP makes lives in two subfolders of the folder you chose:

  <your folder>/CAP_Media/       shot .txt files, SVGs, images, .setting files, sidecars, resolve_media/ (PNG copies for Resolve)
  <your folder>/CAP_Processed/   timeline.xml/.edl, markers, subtitle.srt, import notes, master_shot_list.csv, script.txt, sources.txt, _style.txt

Nothing is written loose in the folder you chose, and two projects can never overwrite each other's Resolve files.
"""
from __future__ import annotations

from pathlib import Path

MEDIA = "CAP_Media"
PROCESSED = "CAP_Processed"


def root_of(folder: str | Path) -> Path:
    p = Path(folder)
    return p.parent if p.name in (MEDIA, PROCESSED) else p


def media_dir(folder: str | Path) -> Path:
    return root_of(folder) / MEDIA


def processed_dir(folder: str | Path) -> Path:
    return root_of(folder) / PROCESSED


def export_dir_for(shot_folder: str | Path) -> Path:
    """Where `meta` writes by default: CAP_Processed when the shots are in a CAP_Media folder, else beside the shots (old layout)."""
    p = Path(shot_folder)
    return processed_dir(p) if p.name == MEDIA else p
