"""Assemble the six QA renders into a review contact sheet."""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parents[1]
FRAMES = (60, 185, 250, 390, 500, 560)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(ROOT_DIR / "output" / "qa_v1"))
    parser.add_argument("--output", default=str(ROOT_DIR / "output" / "qa_v1" / "v1_sheet.jpg"))
    args = parser.parse_args()
    source = Path(args.input)
    thumb_w, thumb_h = 640, 360
    label_h = 30
    sheet = Image.new("RGB", (thumb_w * 3, (thumb_h + label_h) * 2), (12, 13, 16))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for index, frame in enumerate(FRAMES):
        path = source / f"f_{frame:04d}.png"
        with Image.open(path) as image:
            image = image.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        x = (index % 3) * thumb_w
        y = (index // 3) * (thumb_h + label_h)
        sheet.paste(image, (x, y))
        draw.text((x + 12, y + thumb_h + 8), f"f{frame:03d}  /  24 fps  /  CPU QA 16 SPP", fill=(210, 190, 150), font=font)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, quality=95, subsampling=0)
    print(f"QA_SHEET {output}")


if __name__ == "__main__":
    main()
