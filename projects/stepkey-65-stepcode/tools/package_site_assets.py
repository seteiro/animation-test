"""Copy and convert final QA/audio/audit artifacts for the static site."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from PIL import Image

ROOT_DIR = Path(__file__).resolve().parents[1]
OUTPUT = ROOT_DIR / "output"
SITE_ASSETS = ROOT_DIR / "site" / "assets"


def save_jpg(source: Path, destination: Path, quality: int = 94) -> None:
    with Image.open(source) as image:
        image.convert("RGB").save(destination, quality=quality, subsampling=0, optimize=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--qa-dir", default=None)
    args = parser.parse_args()
    if args.qa_dir:
        qa_dir = Path(args.qa_dir)
    else:
        qa_dir = next(
            (OUTPUT / name for name in ("qa_v3", "qa_v2", "qa_v1") if (OUTPUT / name).is_dir()),
            OUTPUT / "qa_v1",
        )

    sheet_names = {
        "qa_v3": "v3_sheet.jpg",
        "qa_v2": "v2_sheet.jpg",
        "qa_v1": "v1_sheet.jpg",
    }
    sheet_name = sheet_names.get(qa_dir.name, f"{qa_dir.name}_sheet.jpg")
    SITE_ASSETS.mkdir(parents=True, exist_ok=True)
    mappings = {
        qa_dir / "f_0560.png": SITE_ASSETS / "hero_f560.jpg",
        qa_dir / "f_0060.png": SITE_ASSETS / "exploded_f60.jpg",
    }
    for source, destination in mappings.items():
        save_jpg(source, destination)
    shutil.copy2(qa_dir / sheet_name, SITE_ASSETS / sheet_name)

    comparison_name = "v2_vs_v3.jpg" if qa_dir.name == "qa_v3" else "v1_vs_v2.jpg"
    comparison = qa_dir / comparison_name
    if qa_dir.name == "qa_v3" and not comparison.is_file():
        comparison = OUTPUT / "qa_v2" / comparison_name
    if comparison.is_file():
        shutil.copy2(comparison, SITE_ASSETS / comparison_name)
    shutil.copy2(OUTPUT / "stepkey65_24s.wav", SITE_ASSETS / "stepkey65_24s.wav")
    shutil.copy2(OUTPUT / "audit_report.json", SITE_ASSETS / "audit_report.json")
    mp4 = OUTPUT / "stepkey65_24s.mp4"
    site_mp4 = SITE_ASSETS / "stepkey65_24s.mp4"
    if not site_mp4.is_file() and mp4.is_file() and mp4.stat().st_size > 0:
        shutil.copy2(mp4, site_mp4)
    manifest = {
        "hero": "assets/hero_f560.jpg",
        "exploded": "assets/exploded_f60.jpg",
        "qa_sheet": f"assets/{sheet_name}",
        "qa_version": qa_dir.name,
        "audio": "assets/stepkey65_24s.wav",
        "audit": "assets/audit_report.json",
        "mp4_ready": site_mp4.is_file() and site_mp4.stat().st_size > 0,
    }
    if comparison.is_file():
        manifest["comparison"] = f"assets/{comparison_name}"
    (SITE_ASSETS / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("SITE_ASSETS_READY", json.dumps(manifest, sort_keys=True))


if __name__ == "__main__":
    main()
