"""1:1 pixel-native proof inspection & NVIDIA texturecheck audit for Day 4: Voight-Kampff.

Generates:
- 4x 1:1 native 640x480 hero detail crops (S01..S04)
- proof_4grid_full.jpg (1920x804 overview grid)
- proof_4grid_1to1_crops.jpg (1280x960 1:1 detail grid)
- proof_audit.json (NVIDIA texturecheck bare%/tiled% + luma/p05/p95/clip%/crush%/Laplacian)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for p in (PROJECT_ROOT, PROJECT_ROOT / "third_party" / "nvidia"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import texturecheck  # type: ignore

# 1:1 native crop centers (cx_frac, cy_frac) tailored to each shot's hero focus
CROP_CENTERS = {
    "S01": (0.50, 0.44),  # desk + VK machine + rain window & neon bokeh
    "S02": (0.48, 0.52),  # VK bellows + metal faceplate + cigarette smoke cone
    "S03": (0.48, 0.50),  # CRT phosphor pupil + 52mm gauge + VFD + iris lens
    "S04": (0.50, 0.56),  # origami unicorn + electric sheep + aged dossier
}


def compute_metrics(img_rgb: np.ndarray) -> dict:
    arr = img_rgb.astype(np.float32)
    luma = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]
    # Simple 3x3 Laplacian sharpness metric
    lap = (
        -4.0 * luma[1:-1, 1:-1]
        + luma[:-2, 1:-1]
        + luma[2:, 1:-1]
        + luma[1:-1, :-2]
        + luma[1:-1, 2:]
    )
    return {
        "luma_mean": round(float(luma.mean()), 2),
        "p05": round(float(np.percentile(luma, 5)), 1),
        "p50": round(float(np.percentile(luma, 50)), 1),
        "p95": round(float(np.percentile(luma, 95)), 1),
        "clip_pct": round(float((luma >= 252.0).mean() * 100.0), 3),
        "crush_pct": round(float((luma <= 3.0).mean() * 100.0), 3),
        "laplacian_std": round(float(lap.std()), 2),
    }


def main() -> None:
    proof_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else (PROJECT_ROOT / "output" / "proof_v1")
    shots = [("S01", 60), ("S02", 210), ("S03", 360), ("S04", 510)]
    cw, ch = 640, 480

    full_grid = Image.new("RGB", (1920, 804), (10, 10, 12))
    crop_grid = Image.new("RGB", (cw * 2, ch * 2), (10, 10, 12))
    audit: dict[str, dict] = {}

    for idx, (sid, frame) in enumerate(shots):
        png = proof_dir / f"proof_{sid}_f{frame:04d}.png"
        if not png.is_file():
            raise FileNotFoundError(f"Missing proof PNG: {png}")
        im = Image.open(png).convert("RGB")
        w, h = im.size
        arr = np.asarray(im)

        # Native 1:1 crop (zero scaling!)
        fx, fy = CROP_CENTERS[sid]
        x0 = max(0, min(w - cw, int(w * fx - cw // 2)))
        y0 = max(0, min(h - ch, int(h * fy - ch // 2)))
        crop = im.crop((x0, y0, x0 + cw, y0 + ch))
        crop.save(proof_dir / f"crop_1to1_{sid}_f{frame:04d}.png")

        gx, gy = (idx % 2), (idx // 2)
        thumb = im.resize((960, 402), Image.LANCZOS)
        full_grid.paste(thumb, (gx * 960, gy * 402))
        crop_grid.paste(crop, (gx * cw, gy * ch))

        # NVIDIA texturecheck bare/tiled analysis
        tc_info = {}
        try:
            res = texturecheck.inspect(str(png))
            tc_info = {
                "bare_pct": round(float(res.get("bare_share", 0.0) * 100.0), 2),
                "tiled_pct": round(float(res.get("tiled_share", 0.0) * 100.0), 2),
            }
        except Exception as e:
            tc_info = {"texturecheck_note": str(e)}

        m = compute_metrics(arr)
        m.update(tc_info)
        m["size_kb"] = png.stat().st_size // 1024
        audit[sid] = m

    # Add subtle corner labels on overview grids
    for grid, cell_w, cell_h in ((full_grid, 960, 402), (crop_grid, cw, ch)):
        dr = ImageDraw.Draw(grid)
        for idx, (sid, frame) in enumerate(shots):
            gx, gy = (idx % 2) * cell_w, (idx // 2) * cell_h
            label = f"{sid} F{frame:04d} | luma={audit[sid]['luma_mean']} p95={audit[sid]['p95']} lap={audit[sid]['laplacian_std']}"
            dr.rectangle([(gx + 8, gy + 8), (gx + 390, gy + 32)], fill=(0, 0, 0))
            dr.text((gx + 14, gy + 14), label, fill=(235, 225, 195))

    full_grid.save(proof_dir / "proof_4grid_full.jpg", quality=94)
    crop_grid.save(proof_dir / "proof_4grid_1to1_crops.jpg", quality=95)
    (proof_dir / "proof_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print("INSPECT_PROOF_OK:", json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
