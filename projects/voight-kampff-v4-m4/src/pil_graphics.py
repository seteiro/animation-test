"""Procedural 2D graphic texture & signage helpers (system Python + Pillow).

Generates crisp, weathered, film-grade PNG textures (CRT telemetry screens,
1982/2049 LAPD paper dossiers, retro wall calendars, neon signs, warning decals,
and industrial stencils) prior to Blender assembly so Blender packs them cleanly.
"""
from __future__ import annotations

import os
import random
from pathlib import Path
from typing import Iterable, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_CANDIDATES_CJK = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Songti.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]

FONT_CANDIDATES_LATIN_BOLD = [
    "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
    "/System/Library/Fonts/Supplemental/Impact.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]

FONT_CANDIDATES_MONO = [
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
]


def load_font(size: int, family: str = "cjk") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if family == "cjk":
        candidates = FONT_CANDIDATES_CJK + FONT_CANDIDATES_LATIN_BOLD
    elif family == "mono":
        candidates = FONT_CANDIDATES_MONO + FONT_CANDIDATES_LATIN_BOLD
    else:
        candidates = FONT_CANDIDATES_LATIN_BOLD + FONT_CANDIDATES_CJK
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def add_scanlines(img: Image.Image, pitch: int = 4, alpha: float = 0.28) -> Image.Image:
    base = img.convert("RGBA")
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    a = max(0, min(255, int(255 * alpha)))
    for y in range(0, h, max(2, pitch)):
        draw.line([(0, y), (w, y)], fill=(0, 0, 0, a), width=1)
    return Image.alpha_composite(base, overlay)


def add_paper_aging(img: Image.Image, seed: int = 1982, coffee_rings: int = 1) -> Image.Image:
    """Add authentic aged paper grain, folded crease lines, edge foxing, and coffee cup ring stains."""
    rng = random.Random(seed)
    base = img.convert("RGBA")
    w, h = base.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    # Subtle mottled yellowing / edge foxing
    for _ in range(180):
        x = rng.randint(0, w)
        y = rng.randint(0, h)
        r = rng.randint(max(4, w // 90), max(12, w // 20))
        a = rng.randint(4, 18)
        draw.ellipse([(x - r, y - r), (x + r, y + r)], fill=(120, 92, 52, a))

    # Diagonal subtle handling crease
    y_fold = int(h * rng.uniform(0.45, 0.55))
    draw.line([(0, y_fold), (w, y_fold + rng.randint(-12, 12))], fill=(70, 55, 35, 36), width=3)

    # Coffee / rainwater glass ring stain
    for _ in range(coffee_rings):
        cx = rng.randint(int(w * 0.55), int(w * 0.85))
        cy = rng.randint(int(h * 0.55), int(h * 0.85))
        rad = rng.randint(int(w * 0.08), int(w * 0.14))
        for k in range(3):
            rr = rad + k * 2
            draw.ellipse(
                [(cx - rr, cy - rr), (cx + rr, cy + rr)],
                outline=(108, 72, 34, 48 - k * 12),
                width=max(2, w // 220),
            )

    layer = layer.filter(ImageFilter.GaussianBlur(radius=1.5))
    return Image.alpha_composite(base, layer)


def save_png(img: Image.Image, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(p, format="PNG", optimize=True)
    return p
