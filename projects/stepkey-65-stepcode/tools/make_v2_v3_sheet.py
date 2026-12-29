"""Build the v2-vs-v3 six-frame comparison sheet."""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FRAMES = (60, 185, 250, 390, 500, 560)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--v2", default=str(ROOT / "output" / "qa_v2"))
    parser.add_argument("--v3", default=str(ROOT / "output" / "qa_v3"))
    parser.add_argument("--output", default=str(ROOT / "output" / "qa_v3" / "v2_vs_v3.jpg"))
    args = parser.parse_args()
    v2 = Path(args.v2)
    v3 = Path(args.v3)
    thumb_w, thumb_h = 640, 360
    label_h = 34
    cell_w, cell_h = thumb_w * 2, thumb_h + label_h
    sheet = Image.new("RGB", (cell_w * 3, cell_h * 2), (10, 11, 13))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for index, frame in enumerate(FRAMES):
        cell_x = (index % 3) * cell_w
        cell_y = (index // 3) * cell_h
        for offset, source, label, color in (
            (0, v2, f"V2  f{frame:03d}", (190, 190, 190)),
            (thumb_w, v3, f"V3  f{frame:03d}", (230, 196, 135)),
        ):
            with Image.open(source / f"f_{frame:04d}.png") as image:
                image = image.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
            sheet.paste(image, (cell_x + offset, cell_y))
            draw.text((cell_x + offset + 12, cell_y + thumb_h + 10), label, fill=color, font=font)
        draw.line((cell_x + thumb_w, cell_y, cell_x + thumb_w, cell_y + thumb_h), fill=(80, 82, 86), width=2)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, quality=95, subsampling=0)
    print(f"V2_VS_V3_SHEET {output}")


if __name__ == "__main__":
    main()
