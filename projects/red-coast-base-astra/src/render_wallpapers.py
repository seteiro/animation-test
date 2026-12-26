#!/usr/bin/env python3
"""Render two 4K UHD (3840x2160) movie-grade wallpapers on local Apple M5 Metal GPU."""
from pathlib import Path
import shutil
import sys
import time
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_movie import configure_cycles

ROOT_DIR = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT_DIR / "output" / "wallpapers"
STAGE_DIR = OUT_DIR
OUT_DIR.mkdir(parents=True, exist_ok=True)

scene = bpy.context.scene
configure_cycles(scene, device="metal", samples=80, res_x=3840, res_y=2160)
scene.cycles.adaptive_min_samples = 16
scene.cycles.adaptive_threshold = 0.012
scene.render.image_settings.compression = 15
scene.camera = scene.objects["RedCoast_HeroCam"]

SHOTS = [
    ("red_coast_1971_01_snow_night_4k.png", 24),
    ("red_coast_1971_02_beam_climax_4k.png", 240),
]

for fname, frame in SHOTS:
    dst = OUT_DIR / fname
    tmp = dst.with_suffix(".part.png")
    t0 = time.perf_counter()
    scene.frame_set(frame)
    scene.render.filepath = str(tmp)
    res = bpy.ops.render.render(write_still=True)
    if "FINISHED" not in res or not tmp.is_file():
        raise RuntimeError(f"Failed rendering {fname}")
    tmp.replace(dst)
    shutil.copy2(dst, STAGE_DIR / fname)
    dt = time.perf_counter() - t0
    mb = dst.stat().st_size / (1024 * 1024)
    print(f"[4K Wallpaper] {fname} (F{frame}) -> {mb:.2f} MB in {dt:.1f}s", flush=True)
