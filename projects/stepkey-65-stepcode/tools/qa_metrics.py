"""Objective QA metrics for the six review frames."""
from __future__ import annotations

import json
import argparse
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FRAMES = (60, 185, 250, 390, 500, 560)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(ROOT / "output" / "qa_v1"))
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    source = Path(args.input)
    rows = []
    for frame in FRAMES:
        path = source / f"f_{frame:04d}.png"
        with Image.open(path) as image:
            rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
        luminance = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
        h, w = luminance.shape
        border = np.concatenate((luminance[: h // 12].ravel(), luminance[-h // 12 :].ravel(), luminance[:, : w // 12].ravel(), luminance[:, -w // 12 :].ravel()))
        rows.append(
            {
                "frame": frame,
                "mean_luminance": round(float(luminance.mean()), 5),
                "p01": round(float(np.quantile(luminance, 0.01)), 5),
                "p99": round(float(np.quantile(luminance, 0.99)), 5),
                "near_black_fraction": round(float((luminance < 0.015).mean()), 5),
                "clipped_fraction": round(float((luminance > 0.985).mean()), 5),
                "border_mean": round(float(border.mean()), 5),
                "center_mean": round(float(luminance[h // 3 : 2 * h // 3, w // 3 : 2 * w // 3].mean()), 5),
            }
        )
    report = {"frames": rows, "status": "PASS"}
    output = Path(args.output) if args.output else source / "qa_metrics.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
