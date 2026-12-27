"""Fetch all external CC0 Poly Haven assets and Apache-2.0 NVlabs/nanolize kit files for Day 4.

Run once from projects/voight-kampff-v4-m4/:
    python3 tools/fetch_assets.py
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
POLY_ROOT = PROJECT_ROOT / "assets" / "polyhaven"
NVIDIA_ROOT = PROJECT_ROOT / "third_party" / "nvidia"

POLY_MODELS = [
    "metal_office_desk",
    "hanging_industrial_lamp",
    "ceiling_fan",
    "SchoolChair_01",
    "binder_notebook",
    "alarm_clock_01",
    "modular_industrial_pipes_01",
    "magnifying_glass_01",
    "Camera_01",
    "lightbulb_01",
]
POLY_TEXTURES = [
    "blue_plaster_weathered",
    "damaged_plaster",
    "old_linoleum_flooring_01",
    "metal_plate_02",
    "brown_leather",
]
POLY_HDRIS = ["shanghai_bund", "rooftop_night"]

NVIDIA_FILES = [
    "LICENSE",
    "NOTICE",
    "nano-code2video/harness/kit/craft.py",
    "nano-code2video/harness/kit/wet.py",
    "nano-code2video/harness/kit/sim.py",
    "nano-code2video/harness/kit/filmlook.py",
    "nano-code2video/harness/kit/texturecheck.py",
    "nano-code2video/harness/kit/channels.py",
    "nano-code2video/harness/kit/fitout/__init__.py",
    "nano-code2video/harness/kit/fitout/panels.py",
    "nano-code2video/harness/kit/fitout/parts.py",
    "nano-code2video/harness/kit/fitout/wear.py",
    "nano-code2video/harness/kit/graphic/fonts.py",
]


def download(url: str, dst: Path) -> None:
    if dst.is_file() and dst.stat().st_size > 100:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "animation-test-day4/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        dst.write_bytes(r.read())


def fetch_nvidia_kit() -> None:
    base = "https://raw.githubusercontent.com/NVlabs/nanolize/main/"
    for rel in NVIDIA_FILES:
        short = rel.replace("nano-code2video/harness/kit/", "")
        dst = NVIDIA_ROOT / short
        download(base + rel, dst)
    (NVIDIA_ROOT / "graphic" / "__init__.py").touch()
    print(f"NVIDIA_KIT_OK: {NVIDIA_ROOT}")


def fetch_polyhaven() -> None:
    for slug in POLY_MODELS:
        meta = json.loads(urllib.request.urlopen(f"https://api.polyhaven.com/files/{slug}", timeout=30).read())
        gltf_2k = meta["gltf"]["2k"]["gltf"]
        out_dir = POLY_ROOT / "models" / slug
        download(gltf_2k["url"], out_dir / Path(gltf_2k["url"]).name)
        for inc_rel, info in gltf_2k.get("include", {}).items():
            download(info["url"], out_dir / inc_rel)
        print(f"MODEL_OK {slug}")

    for slug in POLY_TEXTURES:
        meta = json.loads(urllib.request.urlopen(f"https://api.polyhaven.com/files/{slug}", timeout=30).read())
        out_dir = POLY_ROOT / "textures" / slug
        for ch in ("Diffuse", "Rough", "nor_gl", "Displacement"):
            if ch in meta and "2k" in meta[ch]:
                fmt = "jpg" if "jpg" in meta[ch]["2k"] else next(iter(meta[ch]["2k"]))
                url = meta[ch]["2k"][fmt]["url"]
                download(url, out_dir / Path(url).name)
        print(f"TEX_OK {slug}")

    for slug in POLY_HDRIS:
        meta = json.loads(urllib.request.urlopen(f"https://api.polyhaven.com/files/{slug}", timeout=30).read())
        url = meta["hdri"]["2k"]["hdr"]["url"]
        download(url, POLY_ROOT / "hdri" / Path(url).name)
        print(f"HDRI_OK {slug}")


if __name__ == "__main__":
    fetch_nvidia_kit()
    fetch_polyhaven()
    print("ALL_DAY4_ASSETS_READY")
