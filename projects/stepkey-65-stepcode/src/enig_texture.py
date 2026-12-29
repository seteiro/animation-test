"""Deterministic Pillow renderer for the STEP-KEY 65 ENIG PCB textures.

This module is intentionally run with system Python: Blender's bundled Python
does not ship Pillow.  The generated images contain no text.
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path

try:
    from .film_spec import KEYS, PCB_SIZE
except ImportError:
    from film_spec import KEYS, PCB_SIZE

WIDTH = 4096
HEIGHT = 1536
SEED = 65065
DIFFUSE_NAME = "pcb_enig_diffuse.png"
ROUGHNESS_NAME = "pcb_enig_roughness.png"

OBSIDIAN = (4, 6, 8)
MATTE_ROUGHNESS = 148
GOLD_ROUGHNESS = 41
BORE_ROUGHNESS = 184
MASK_OPEN = (7, 9, 10)
BORE = (2, 3, 4)
GOLD_DEEP = (112, 75, 25)
GOLD_DARK = (151, 106, 37)
GOLD = (196, 148, 62)
GOLD_LIGHT = (224, 181, 94)
GOLD_EDGE = (235, 196, 112)
CHIP_BODY = (10, 13, 15)
CHIP_EDGE = (48, 54, 56)
SCALE_LINE = (31, 37, 39)
SCALE_MAJOR = (58, 64, 66)


def _xy(x: float, y: float) -> tuple[float, float]:
    return ((x / PCB_SIZE[0] + 0.5) * WIDTH, (0.5 - y / PCB_SIZE[1]) * HEIGHT)


class _Canvas:
    def __init__(self, diffuse, roughness, gold_mask):
        from PIL import ImageDraw

        self.diffuse = diffuse
        self.roughness = roughness
        self.gold_mask = gold_mask
        self.draw = ImageDraw.Draw(diffuse)
        self.rough = ImageDraw.Draw(roughness)
        self.gold = ImageDraw.Draw(gold_mask)

    def line(self, points, fill, rough_value, width=1, gold=False):
        self.draw.line(points, fill=fill, width=width, joint="curve")
        self.rough.line(points, fill=rough_value, width=width, joint="curve")
        if gold:
            self.gold.line(points, fill=255, width=width, joint="curve")
        else:
            self.gold.line(points, fill=0, width=width, joint="curve")

    def rectangle(self, box, fill, rough_value, gold=False, outline=None, width=1):
        self.draw.rectangle(box, fill=fill, outline=outline, width=width)
        self.rough.rectangle(
            box,
            fill=rough_value,
            outline=rough_value if outline is not None else None,
            width=width,
        )
        if gold:
            self.gold.rectangle(box, fill=255)
        elif fill is not None:
            self.gold.rectangle(box, fill=0)

    def rounded_rectangle(self, box, radius, fill, rough_value, gold=False, outline=None, width=1):
        self.draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
        self.rough.rounded_rectangle(
            box,
            radius=radius,
            fill=rough_value,
            outline=rough_value if outline is not None else None,
            width=width,
        )
        if gold:
            self.gold.rounded_rectangle(box, radius=radius, fill=255)
        elif fill is not None:
            self.gold.rounded_rectangle(box, radius=radius, fill=0)

    def ellipse(self, box, fill, rough_value, gold=False, outline=None, width=1):
        self.draw.ellipse(box, fill=fill, outline=outline, width=width)
        self.rough.ellipse(
            box,
            fill=rough_value,
            outline=rough_value if outline is not None else None,
            width=width,
        )
        if gold:
            self.gold.ellipse(box, fill=255)
        elif fill is not None:
            self.gold.ellipse(box, fill=0)


def _circle(canvas, center, radius, fill, rough_value, gold=False, outline=None, width=1):
    x, y = center
    canvas.ellipse(
        (x - radius, y - radius, x + radius, y + radius),
        fill,
        rough_value,
        gold=gold,
        outline=outline,
        width=width,
    )


def _noise_image(rng, size, low, high, grid=(128, 48)):
    from PIL import Image

    small = Image.new("L", grid)
    small.putdata([rng.randint(low, high) for _ in range(grid[0] * grid[1])])
    return small.resize(size, Image.Resampling.BICUBIC)


def _base_images(rng):
    from PIL import Image, ImageChops

    diffuse = Image.new("RGB", (WIDTH, HEIGHT), OBSIDIAN)
    roughness = Image.new("L", (WIDTH, HEIGHT), MATTE_ROUGHNESS)
    mask_noise = _noise_image(rng, (WIDTH, HEIGHT), 127, 129)
    rough_noise = _noise_image(rng, (WIDTH, HEIGHT), 125, 131)
    diffuse = ImageChops.add(diffuse, Image.merge("RGB", (mask_noise,) * 3), offset=-128)
    roughness = ImageChops.add(roughness, rough_noise, offset=-128)
    return diffuse, roughness, Image.new("L", (WIDTH, HEIGHT), 0)


def _brush_rows(rng, low, high, rows=384):
    from PIL import Image

    small = Image.new("L", (32, rows))
    values = [rng.randint(low, high) for _ in range(rows)]
    small.putdata([value for value in values for _ in range(32)])
    return small.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR)


def _brushed_finish(canvas, rng):
    from PIL import Image

    rough_brush = Image.blend(
        _brush_rows(rng, 34, 48),
        _noise_image(rng, (WIDTH, HEIGHT), 35, 47, grid=(96, 64)),
        0.32,
    )
    color_brush = _brush_rows(rng, 184, 212)
    diffuse_brush = Image.merge("RGB", (color_brush, color_brush, color_brush))
    canvas.diffuse = Image.composite(
        Image.blend(canvas.diffuse, diffuse_brush, 0.28),
        canvas.diffuse,
        canvas.gold_mask,
    )
    canvas.roughness = Image.composite(
        Image.blend(canvas.roughness, rough_brush, 0.86),
        canvas.roughness,
        canvas.gold_mask,
    )


def _draw_ruler(canvas):
    canvas.line(((72, 72), (WIDTH - 72, 72)), SCALE_LINE, 150, width=2)
    for x in range(72, WIDTH - 71, 16):
        offset = x - 72
        length = 26 if offset % 256 == 0 else 16 if offset % 64 == 0 else 8
        color = SCALE_MAJOR if length >= 16 else SCALE_LINE
        canvas.line(((x, 72), (x, 72 + length)), color, 150, width=2 if length >= 16 else 1)

    canvas.line(((72, 104), (72, HEIGHT - 104)), SCALE_LINE, 150, width=2)
    for y in range(104, HEIGHT - 103, 16):
        offset = y - 104
        length = 26 if offset % 256 == 0 else 16 if offset % 64 == 0 else 8
        color = SCALE_MAJOR if length >= 16 else SCALE_LINE
        canvas.line(((72, y), (72 + length, y)), color, 150, width=2 if length >= 16 else 1)

    for x, y in ((104, 128), (WIDTH - 104, 128), (104, HEIGHT - 128), (WIDTH - 104, HEIGHT - 128)):
        canvas.line(((x - 10, y), (x + 10, y)), SCALE_MAJOR, 150, width=1)
        canvas.line(((x, y - 10), (x, y + 10)), SCALE_MAJOR, 150, width=1)


# GEOMETRY


BUS_CHANNELS = (350, 605, 860, 1115, 1370)
PAIR_PITCH = 22
PAIR_GAP = 10


def _path_length(points):
    return sum(
        ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        for (x0, y0), (x1, y1) in zip(points, points[1:])
    )


def _serpentine_points(x0, x1, y, teeth, amplitude):
    points = [(x0, y)]
    tooth_width = (x1 - x0) / (teeth * 2)
    for index in range(teeth):
        xa = x0 + (2 * index + 1) * tooth_width
        xb = x0 + (2 * index + 2) * tooth_width
        level = y + amplitude if index % 2 == 0 else y - amplitude
        points.extend(((xa, y), (xa, level), (xb, level), (xb, y)))
    return points


def _draw_bus_pair(canvas, x0, x1, y, serpentine=False, teeth=12, amplitude=8):
    if serpentine:
        centerline = _serpentine_points(x0, x1, y, teeth, amplitude)
    else:
        centerline = [(x0, y), (x1, y)]
    upper = [(x, py - PAIR_GAP * 0.5) for x, py in centerline]
    lower = [(x, py + PAIR_GAP * 0.5) for x, py in centerline]
    if abs(_path_length(upper) - _path_length(lower)) > 1e-9:
        raise AssertionError("differential pair length mismatch")
    for points, color in ((upper, GOLD_DARK), (lower, GOLD)):
        canvas.line(points, color, 43, width=4, gold=True)
        _via(canvas, points[0], radius=4)
        _via(canvas, points[-1], radius=4)


def _draw_routing(canvas, rng):
    for channel_index, channel_y in enumerate(BUS_CHANNELS):
        for pair_index in range(4):
            pair_y = channel_y + (pair_index - 1.5) * PAIR_PITCH
            serpentine = channel_index in (1, 3) and pair_index in (1, 2)
            _draw_bus_pair(
                canvas,
                150,
                WIDTH - 150,
                pair_y,
                serpentine=serpentine,
                teeth=14,
                amplitude=8,
            )

    for index, key in enumerate(KEYS):
        sx, sy = _xy(key.x, key.y)
        channel_y = BUS_CHANNELS[min(key.row, len(BUS_CHANNELS) - 1)]
        pair_index = (key.index * 3 + key.row) % 4
        sign = -1 if (index + key.row) % 2 else 1
        end_y = channel_y + (pair_index - 1.5) * PAIR_PITCH + sign * PAIR_GAP * 0.5
        direction = -1 if rng.randrange(3) == 0 else 1
        end_x = sx + direction * 14
        start_y = sy + 58
        middle_y = max(start_y + 8, end_y - 18)
        points = ((sx + sign * 5, start_y), (sx + sign * 5, middle_y), (end_x, end_y))
        canvas.line(points, GOLD_DARK, 44, width=3, gold=True)
        _via(canvas, points[-1], radius=4)


def _draw_microvias(canvas, rng):
    column_centers = sorted({round(_xy(key.x, key.y)[0]) for key in KEYS})
    gaps = [(left + right) * 0.5 for left, right in zip(column_centers, column_centers[1:])]
    for gap_index in (2, 5, 8, 11, 14):
        if gap_index >= len(gaps):
            continue
        x0 = gaps[gap_index] - 21
        y0 = BUS_CHANNELS[(gap_index // 3) % len(BUS_CHANNELS)] + 42
        _via_array(canvas, x0, y0, 4, 2, 14, radius=3)

    for x0, y0 in ((150, 128), (WIDTH - 208, 128), (150, HEIGHT - 184), (WIDTH - 208, HEIGHT - 184)):
        _via_array(canvas, x0, y0, 4, 3, 16, radius=3)

    for box in ((1760, 310, 2080, 405), (2780, 820, 3080, 915)):
        x0, y0, x1, y1 = box
        _via_array(canvas, x0 - 58, y0 + 8, 3, 5, 15, radius=3)
        _via_array(canvas, x1 + 14, y0 + 8, 3, 5, 15, radius=3)


def _via_array(canvas, x0, y0, columns, rows, pitch, radius=3):
    for row in range(rows):
        for column in range(columns):
            _via(canvas, (x0 + column * pitch, y0 + row * pitch), radius=radius)


def _via(canvas, center, radius=5):
    _circle(canvas, center, radius + 4, GOLD_DEEP, 47, gold=True)
    _circle(canvas, center, radius + 2, GOLD_LIGHT, GOLD_ROUGHNESS, gold=True)
    _circle(canvas, center, radius, BORE, BORE_ROUGHNESS)


def _chip(canvas, box, pins):
    x0, y0, x1, y1 = box
    canvas.rounded_rectangle((x0 - 12, y0 - 12, x1 + 12, y1 + 12), 12, MASK_OPEN, 153)
    canvas.rounded_rectangle(box, 8, CHIP_BODY, 158, outline=CHIP_EDGE, width=2)
    pitch = (y1 - y0 - 18) / max(1, pins - 1)
    for index in range(pins):
        y = y0 + 9 + index * pitch
        for left, right in ((x0 - 30, x0 - 4), (x1 + 4, x1 + 30)):
            canvas.rectangle((left - 4, y - 4, right + 4, y + 4), MASK_OPEN, 153)
            canvas.rectangle((left, y - 2, right, y + 2), GOLD, GOLD_ROUGHNESS, gold=True)
            canvas.line(((left + 2, y - 1), (right - 2, y - 1)), GOLD_LIGHT, 39, width=1, gold=True)
    _circle(canvas, (x0 + 16, y0 + 16), 3, CHIP_EDGE, 140)


def _mounting_hole(canvas, center, radius=52):
    _circle(canvas, center, radius + 12, MASK_OPEN, 153)
    _circle(canvas, center, radius + 5, GOLD_DEEP, 47, gold=True)
    _circle(canvas, center, radius, GOLD_DARK, 44, gold=True)
    _circle(canvas, center, radius - 17, BORE, BORE_ROUGHNESS)


def _draw_components(canvas):
    _chip(canvas, (1760, 310, 2080, 405), pins=9)
    _chip(canvas, (2780, 820, 3080, 915), pins=8)
    for center in ((350, 260), (WIDTH - 350, 260), (350, HEIGHT - 260), (WIDTH - 350, HEIGHT - 260)):
        _mounting_hole(canvas, center)


def _draw_switch_pads(canvas):
    for key in KEYS:
        x, y = _xy(key.x, key.y)
        radius = 52 if key.width_u < 1.5 else 60
        canvas.rounded_rectangle((x - 78, y - 78, x + 78, y + 78), 18, MASK_OPEN, 153)
        canvas.rounded_rectangle((x - 71, y - 71, x + 71, y + 71), 15, GOLD_DEEP, 47, gold=True)
        _circle(canvas, (x, y), radius + 4, GOLD_DARK, 44, gold=True)
        _circle(canvas, (x, y), radius, GOLD, GOLD_ROUGHNESS, gold=True)
        _circle(canvas, (x, y), radius - 7, GOLD_LIGHT, 40, gold=True)
        _circle(canvas, (x, y), 27, BORE, BORE_ROUGHNESS)
        _circle(canvas, (x, y), 10, GOLD_EDGE, 38, gold=True)


def _draw_connectors(canvas):
    canvas.rounded_rectangle((28, 632, 178, 898), 30, MASK_OPEN, 153)
    canvas.rounded_rectangle((36, 640, 170, 890), 26, GOLD_DARK, 44, gold=True)
    canvas.rounded_rectangle((50, 660, 156, 870), 18, BORE, 170)
    for index in range(12):
        y = 680 + index * 14
        canvas.rounded_rectangle((62, y, 144, y + 5), 2, GOLD, GOLD_ROUGHNESS, gold=True)
        canvas.line(((66, y + 1), (140, y + 1)), GOLD_LIGHT, 39, width=1, gold=True)

    for index in range(18):
        x = 1290 + index * 88
        canvas.rounded_rectangle((x - 7, HEIGHT - 61, x + 61, HEIGHT - 13), 7, MASK_OPEN, 153)
        canvas.rounded_rectangle((x, HEIGHT - 54, x + 54, HEIGHT - 20), 5, GOLD, GOLD_ROUGHNESS, gold=True)
        canvas.line(((x + 6, HEIGHT - 50), (x + 48, HEIGHT - 50)), GOLD_LIGHT, 39, width=1, gold=True)


def generate(out_dir: Path) -> tuple[Path, Path]:
    rng = random.Random(SEED)
    out_dir.mkdir(parents=True, exist_ok=True)
    diffuse, roughness, gold_mask = _base_images(rng)
    canvas = _Canvas(diffuse, roughness, gold_mask)

    _draw_ruler(canvas)
    _draw_routing(canvas, rng)
    _draw_microvias(canvas, rng)
    _draw_components(canvas)
    _draw_switch_pads(canvas)
    _draw_connectors(canvas)
    _brushed_finish(canvas, rng)

    diffuse_path = out_dir / DIFFUSE_NAME
    roughness_path = out_dir / ROUGHNESS_NAME
    canvas.diffuse.save(diffuse_path, format="PNG", optimize=True)
    canvas.roughness.save(roughness_path, format="PNG", optimize=True)
    return diffuse_path, roughness_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("output/textures"))
    args = parser.parse_args()
    diffuse, roughness = generate(args.out)
    print(f"Wrote {diffuse} ({WIDTH}x{HEIGHT})")
    print(f"Wrote {roughness} ({WIDTH}x{HEIGHT})")


if __name__ == "__main__":
    main()
