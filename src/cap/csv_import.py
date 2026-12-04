"""Convert a master_shot_list.csv (ChatGPT layout) into per-shot .txt files, filenames preserved."""
from __future__ import annotations

import csv
from pathlib import Path


def import_master_csv(csv_path: str, out_folder: str, overwrite=False) -> list[str]:
    out = Path(out_folder)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            stem = row["File name"].strip()
            p = out / f"{stem}.txt"
            if p.exists() and not overwrite:
                continue
            sourced = row.get("Needs sourced asset", "").strip()
            body = (f"{stem}\nTime: {row['Timestamp']} - {row['End']}\n"
                    f"Visual type: {row['Visual type']}\nWhy: {row['Rationale']}\n\n"
                    f"Script:\n{row['Script excerpt']}\n\n"
                    f"AI prompt:\n{row['Prompt']}\n")
            if sourced.lower().startswith("yes"):
                body += f"\nNotes: NEEDS REAL SOURCED ASSET - {sourced}\n"
            p.write_text(body, encoding="utf-8")
            written.append(p.name)
    return written
