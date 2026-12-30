#!/usr/bin/env python3
"""Generate 4K architectural PBR texture sets for S02 Cinema (UE 5.8.4 Path Tracer).

Outputs under s02_cinema/assets/textures_2d/:
  - curtain_wall_diff.png       (4096x4096)
  - curtain_wall_emissive.png   (4096x4096)
  - curtain_wall_rough.png      (4096x4096)
  - curtain_wall_normal.png     (4096x4096, OpenGL tangent-space)
  - deck_panel_diff.png         (4096x4096)
  - deck_panel_rough.png        (4096x4096)
  - deck_panel_normal.png       (4096x4096, OpenGL tangent-space)
  - signage_07_14.png           (2048x1024, brushed titanium etched Chinese/English signage)
  - signage_07_14_rough.png     (2048x1024)
  - signage_07_14_normal.png    (2048x1024)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "s02_cinema"))
import s02_cinema_contract as contract

OUT_DIR = contract.CINEMA_DIR / "assets" / "textures_2d"


def height_to_normal_gl(height: np.ndarray, strength: float = 3.0) -> np.ndarray:
    """Convert float32 heightfield [0..1] to uint8 RGB OpenGL (+Y up) tangent-space normal map."""
    # Wrap-around central differences for seamless tiling
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5 * strength
    # OpenGL tangent space: +X right, +Y up (image row decreases upward -> +dy)
    nx = -dx
    ny = dy
    nz = np.ones_like(height, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len
    rgb = np.stack([(nx * 0.5 + 0.5), (ny * 0.5 + 0.5), (nz * 0.5 + 0.5)], axis=-1)
    return np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)


def tileable_fbm(h: int, w: int, octaves=(4, 8, 16, 32, 64), weights=(0.35, 0.28, 0.18, 0.12, 0.07), seed: int = 42) -> np.ndarray:
    """Fast tileable multi-octave value noise via bilinear upsampling."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    wsum = 0.0
    for freq, wt in zip(octaves, weights):
        gh = max(2, freq)
        gw = max(2, int(round(freq * w / h)))
        grid = rng.random((gh, gw), dtype=np.float32)
        # Pad 1 pixel wrap-around before resize so seams are periodic
        padded = np.pad(grid, ((0, 1), (0, 1)), mode="wrap")
        # Bilinear resize via PIL
        img = Image.fromarray((padded * 255.0).astype(np.uint8), mode="L")
        up = img.resize((w + 1, h + 1), resample=Image.Resampling.BICUBIC)
        arr = np.asarray(up, dtype=np.float32)[:h, :w] / 255.0
        acc += arr * wt
        wsum += wt
    acc /= max(wsum, 1e-6)
    return np.clip(acc, 0.0, 1.0)


def generate_curtain_wall(size: int = 4096) -> dict:
    """4K skyscraper glass curtain wall matching S02_ref left megatower & biodome facades."""
    print(f"[TEX] Generating {size}x{size} curtain_wall PBR set...")
    rng = np.random.default_rng(20502)

    floors = 16       # 256 px per floor (~4.2m)
    bays = 32         # 128 px per window bay (~2.1m)
    fh = size // floors
    bw = size // bays

    diff = np.zeros((size, size, 3), dtype=np.float32)
    emis = np.zeros((size, size, 3), dtype=np.float32)
    rough = np.full((size, size), 0.09, dtype=np.float32)
    height = np.full((size, size), 0.25, dtype=np.float32)

    # Subtle large-scale architectural sky reflection / glass variation
    macro_noise = tileable_fbm(size, size, octaves=(4, 12, 32), weights=(0.5, 0.3, 0.2), seed=101)
    micro_brush = tileable_fbm(size, size, octaves=(16, 64, 128), weights=(0.3, 0.35, 0.35), seed=102)

    # Precompute vertical & horizontal pixel coordinates within each cell
    y_idx = np.arange(size, dtype=np.int32)
    x_idx = np.arange(size, dtype=np.int32)
    fy = y_idx % fh       # 0..255 within floor (0 = top of floor)
    bx = x_idx % bw       # 0..127 within bay
    floor_id = y_idx // fh
    bay_id = x_idx // bw

    # Base glass fill: deep cool architectural blue-slate with subtle room depth
    # Generate coherent multi-bay office suites per floor
    room_lit = np.zeros((floors, bays), dtype=np.float32)
    room_temp = np.zeros((floors, bays), dtype=np.float32)  # 0=warm 3000K, 1=neutral/cool
    room_blind = np.zeros((floors, bays), dtype=np.float32)  # fraction of pane covered by blinds (0..0.65)
    room_dark = np.zeros((floors, bays), dtype=np.float32)

    for fl in range(floors):
        # Floor 7 is a mechanical / sky-lobby louver floor
        if fl == 7:
            continue
        b = 0
        while b < bays:
            span = int(rng.integers(2, 6))
            span = min(span, bays - b)
            p = rng.random()
            if p < 0.42:
                # Warm illuminated office suite (S02_ref warm golden reflections in left tower)
                intensity = float(rng.uniform(0.35, 1.0))
                temp = float(rng.uniform(0.0, 0.32))
            elif p < 0.58:
                # Cool/neutral softly lit interior
                intensity = float(rng.uniform(0.18, 0.55))
                temp = float(rng.uniform(0.55, 0.95))
            else:
                # Unlit office reflecting sky
                intensity = 0.0
                temp = 0.5
            blind = float(rng.uniform(0.0, 0.58)) if rng.random() < 0.48 else 0.0
            darkness = float(rng.uniform(0.65, 1.15))
            for k in range(b, b + span):
                room_lit[fl, k] = intensity * float(rng.uniform(0.82, 1.08))
                room_temp[fl, k] = temp
                room_blind[fl, k] = blind
                room_dark[fl, k] = darkness
            b += span

    # Broadcast per-cell attributes to full 4K grid
    lit_px = np.repeat(np.repeat(room_lit, fh, axis=0), bw, axis=1)
    temp_px = np.repeat(np.repeat(room_temp, fh, axis=0), bw, axis=1)
    blind_px = np.repeat(np.repeat(room_blind, fh, axis=0), bw, axis=1)
    dark_px = np.repeat(np.repeat(room_dark, fh, axis=0), bw, axis=1)

    # Local normalized coords inside the clear glass area of each cell
    # Spandrel occupies fy in [0..34] and [236..255] (top ceiling slab + bottom floor slab)
    # Transom rail at fy in [84..90]
    # Vertical mullions at bx in [0..7] and [121..127], thin intermediate frame at bx in [62..65]
    v_norm = np.clip((fy - 34.0) / (236.0 - 34.0), 0.0, 1.0)[:, None]  # (size, 1)
    u_norm = np.clip((bx - 7.0) / (121.0 - 7.0), 0.0, 1.0)[None, :]    # (1, size)

    # Interior room shading: brighter ceiling strip at top, darker floor/desk silhouette at bottom
    ceiling_band = np.exp(-((v_norm - 0.14) / 0.13) ** 2) * 0.95 + 0.25 * (1.0 - v_norm)
    desk_sil = np.where(v_norm > 0.72, 0.42, 1.0)
    # Subtle vertical interior columns/furniture shadows
    inner_pillar = np.where((u_norm > 0.16) & (u_norm < 0.22) & (v_norm > 0.25), 0.62, 1.0)
    # Venetian blinds near top of pane where blind_px > 0
    slat_wave = 0.72 + 0.28 * np.sin(fy[:, None] * (2.0 * np.pi / 7.0))
    in_blind = v_norm < blind_px
    blind_atten = np.where(in_blind, 0.38 * slat_wave, 1.0)

    # Unlit cool architectural glass albedo (dark teal-slate titanium tint matching S02_ref)
    base_glass_r = (0.055 + 0.035 * macro_noise) * dark_px
    base_glass_g = (0.095 + 0.045 * macro_noise) * dark_px
    base_glass_b = (0.135 + 0.055 * macro_noise) * dark_px

    # Subtle sky-gradient reflection tint inside each pane
    sky_grad = (1.0 - v_norm) * 0.045
    diff[:, :, 0] = base_glass_r + sky_grad * 0.75
    diff[:, :, 1] = base_glass_g + sky_grad * 0.92
    diff[:, :, 2] = base_glass_b + sky_grad * 1.10

    # Lit office glow (warm 3100K amber-gold vs cool 5600K daylight-white)
    warm_col = np.array([1.00, 0.74, 0.42], dtype=np.float32)
    cool_col = np.array([0.74, 0.89, 1.00], dtype=np.float32)
    room_glow = lit_px * ceiling_band * desk_sil * inner_pillar * blind_atten
    for c in range(3):
        col_c = warm_col[c] * (1.0 - temp_px) + cool_col[c] * temp_px
        emis[:, :, c] = np.clip(room_glow * col_c * 1.15, 0.0, 1.0)
        # Lit rooms also brighten diffuse slightly through glass
        diff[:, :, c] += room_glow * col_c * 0.28

    # Glass pane slight pillowing curvature in heightfield (real curtain-wall architectural distortion)
    pillow = np.sin(u_norm * np.pi) * np.sin(v_norm * np.pi)
    height = 0.22 + 0.045 * pillow + 0.012 * macro_noise
    rough = np.clip(0.055 + 0.045 * macro_noise + 0.015 * micro_brush, 0.04, 0.16)

    # Mechanical sky-lobby floor (floor_id == 7): horizontal architectural metal louvers
    mech_mask = (floor_id == 7)[:, None]
    louver_wave = 0.5 + 0.5 * np.sin(fy[:, None] * (2.0 * np.pi / 12.0))
    mech_col = 0.14 + 0.16 * louver_wave
    for c, tint in enumerate((0.92, 0.97, 1.03)):
        diff[:, :, c] = np.where(mech_mask, mech_col * tint, diff[:, :, c])
    emis = np.where(mech_mask[:, :, None], 0.0, emis)
    rough = np.where(mech_mask, 0.34 + 0.08 * (1.0 - louver_wave), rough)
    height = np.where(mech_mask, 0.35 + 0.28 * louver_wave, height)

    # Structural spandrel beams & recessed floor slabs
    spandrel_mask = ((fy < 34) | (fy >= 236))[:, None]
    spandrel_groove = ((fy == 16) | (fy == 17) | (fy == 33) | (fy == 236))[:, None]
    spandrel_val = 0.34 + 0.06 * micro_brush - np.where(spandrel_groove, 0.18, 0.0)
    for c, tint in enumerate((0.90, 0.95, 1.02)):
        diff[:, :, c] = np.where(spandrel_mask, spandrel_val * tint, diff[:, :, c])
    emis = np.where(spandrel_mask[:, :, None], 0.0, emis)
    rough = np.where(spandrel_mask, 0.26 + 0.10 * micro_brush, rough)
    height = np.where(spandrel_mask, np.where(spandrel_groove, 0.42, 0.68), height)

    # Thin horizontal mid-window transom bar
    transom_mask = ((fy >= 84) & (fy <= 90))[:, None]
    for c, tint in enumerate((0.46, 0.50, 0.55)):
        diff[:, :, c] = np.where(transom_mask, tint + 0.04 * micro_brush, diff[:, :, c])
    emis = np.where(transom_mask[:, :, None], 0.0, emis)
    rough = np.where(transom_mask, 0.24 + 0.06 * micro_brush, rough)
    height = np.where(transom_mask, 0.74, height)

    # Secondary slim center vertical mullion
    sub_mullion = ((bx >= 62) & (bx <= 65))[None, :]
    for c, tint in enumerate((0.40, 0.44, 0.49)):
        diff[:, :, c] = np.where(sub_mullion, tint + 0.03 * micro_brush, diff[:, :, c])
    emis = np.where(sub_mullion[:, :, None], 0.0, emis)
    rough = np.where(sub_mullion, 0.25 + 0.06 * micro_brush, rough)
    height = np.where(sub_mullion, 0.76, height)

    # Primary bold brushed-titanium vertical mullions (catch sunlight cleanly like S02_ref!)
    main_mullion = ((bx < 7) | (bx >= 121))[None, :]
    mullion_edge = ((bx == 6) | (bx == 121))[None, :]
    mullion_center = ((bx == 0) | (bx == 127))[None, :]
    m_val = 0.60 + 0.08 * micro_brush - np.where(mullion_edge, 0.14, 0.0) - np.where(mullion_center, 0.10, 0.0)
    for c, tint in enumerate((0.92, 0.96, 1.02)):
        diff[:, :, c] = np.where(main_mullion, m_val * tint, diff[:, :, c])
    emis = np.where(main_mullion[:, :, None], 0.0, emis)
    rough = np.where(main_mullion, 0.20 + 0.08 * micro_brush, rough)
    height = np.where(main_mullion, np.where(mullion_center, 0.80, 0.94), height)

    # Save all 4 maps
    paths = {}
    for name, arr, mode in [
        ("curtain_wall_diff.png", np.clip(diff * 255.0 + 0.5, 0, 255).astype(np.uint8), "RGB"),
        ("curtain_wall_emissive.png", np.clip(emis * 255.0 + 0.5, 0, 255).astype(np.uint8), "RGB"),
        ("curtain_wall_rough.png", np.clip(rough * 255.0 + 0.5, 0, 255).astype(np.uint8), "L"),
        ("curtain_wall_normal.png", height_to_normal_gl(height, strength=4.2), "RGB"),
    ]:
        p = OUT_DIR / name
        Image.fromarray(arr, mode=mode).save(p, optimize=False)
        paths[name] = {"path": str(p), "size": [size, size], "bytes": p.stat().st_size}
    return paths


def generate_deck_panel(size: int = 4096) -> dict:
    """4K architectural brushed-titanium/slate skyway deck plates with drainage slots & rainwater sheen."""
    print(f"[TEX] Generating {size}x{size} deck_panel PBR set...")
    y = np.arange(size, dtype=np.int32)
    x = np.arange(size, dtype=np.int32)

    # 8 panels across X (512 px each ~ 1m), 4 panels along Y (1024 px each ~ 2m)
    px_w = size // 8
    py_h = size // 4
    lx = x % px_w
    ly = y % py_h
    ix = x // px_w
    iy = y // py_h

    # Subtle per-panel tone & roughness variation (eliminates repetitive look)
    rng = np.random.default_rng(71402)
    panel_tone = rng.uniform(-0.045, 0.045, size=(4, 8)).astype(np.float32)
    panel_rvar = rng.uniform(-0.04, 0.04, size=(4, 8)).astype(np.float32)
    tone_px = np.repeat(np.repeat(panel_tone, py_h, axis=0), px_w, axis=1)
    rvar_px = np.repeat(np.repeat(panel_rvar, py_h, axis=0), px_w, axis=1)

    # Anisotropic brushed metal grain along walkway (X axis)
    brush_low = tileable_fbm(size, size, octaves=(8, 24, 64), weights=(0.45, 0.35, 0.20), seed=301)
    # Stretch fine grain horizontally for brushed titanium feel
    fine_rng = np.random.default_rng(302)
    streak_base = fine_rng.normal(0.0, 1.0, size=(size, 256)).astype(np.float32)
    streak_img = Image.fromarray(np.clip((streak_base * 0.18 + 0.5) * 255, 0, 255).astype(np.uint8), mode="L")
    streak = np.asarray(streak_img.resize((size, size), resample=Image.Resampling.BILINEAR), dtype=np.float32) / 255.0 - 0.5

    # Rainwater dampness / subtle puddle sheen patches (low roughness = crisp skyway reflections like S02_ref!)
    wet_mask = tileable_fbm(size, size, octaves=(3, 6, 14, 32), weights=(0.42, 0.30, 0.18, 0.10), seed=303)
    puddle = np.clip((wet_mask - 0.44) * 3.2, 0.0, 1.0)

    # Base slate-titanium deck color
    base_val = 0.28 + tone_px + 0.045 * (brush_low - 0.5) + 0.03 * streak
    # Damp areas darken slightly (physically accurate wet dielectric/anodized darkening)
    base_val *= (1.0 - 0.22 * puddle)

    diff = np.stack([
        base_val * 0.91,
        base_val * 0.96,
        base_val * 1.03,
    ], axis=-1)

    height = 0.65 + 0.025 * (brush_low - 0.5) + 0.015 * streak
    rough = np.clip(0.36 + rvar_px + 0.08 * (brush_low - 0.5) - 0.24 * puddle, 0.07, 0.55)

    # Fine anti-slip longitudinal architectural tread grooves (matches S02_ref foreground deck striations!)
    groove_period = 16
    groove_pos = (y % groove_period)[:, None]
    tread_groove = (groove_pos < 4)
    # Only inside panel interior (not right over main seams)
    in_panel_y = ((ly > 24) & (ly < py_h - 24))[:, None]
    in_panel_x = ((lx > 20) & (lx < px_w - 20))[None, :]
    tread_mask = tread_groove & in_panel_y & in_panel_x
    height = np.where(tread_mask, height - 0.11, height)
    diff = np.where(tread_mask[:, :, None], diff * 0.84, diff)
    rough = np.where(tread_mask, np.clip(rough - 0.04, 0.06, 0.50), rough)

    # Slotted architectural drainage channel strips near edges of every 2nd panel
    drain_band = ((ly >= 34) & (ly <= 86))[:, None]
    drain_slot = drain_band & (((lx % 32) >= 6) & ((lx % 32) <= 24))[None, :] & ((lx > 24) & (lx < px_w - 24))[None, :]
    height = np.where(drain_slot, 0.12, height)
    diff = np.where(drain_slot[:, :, None], diff * 0.28, diff)
    rough = np.where(drain_slot, 0.62, rough)

    # Crisp beveled panel expansion joints + gravity grime near joints
    seam_x = ((lx < 7) | (lx >= px_w - 7))[None, :]
    seam_y = ((ly < 9) | (ly >= py_h - 9))[:, None]
    bevel_x = (((lx >= 7) & (lx < 14)) | ((lx >= px_w - 14) & (lx < px_w - 7)))[None, :]
    bevel_y = (((ly >= 9) & (ly < 18)) | ((ly >= py_h - 18) & (ly < py_h - 9)))[:, None]
    seam = seam_x | seam_y
    bevel = (bevel_x | bevel_y) & (~seam)

    height = np.where(bevel, height - 0.08, height)
    height = np.where(seam, 0.16, height)
    diff = np.where(bevel[:, :, None], diff * 0.90, diff)
    diff = np.where(seam[:, :, None], diff * 0.32, diff)
    rough = np.where(seam, 0.68, np.where(bevel, np.clip(rough + 0.06, 0.10, 0.65), rough))

    # Corner countersunk fastener recesses per panel
    cx = np.minimum(lx, px_w - 1 - lx)[None, :]
    cy = np.minimum(ly, py_h - 1 - ly)[:, None]
    bolt_r2 = (cx - 34) ** 2 + (cy - 110) ** 2
    bolt_ring = (bolt_r2 >= 36) & (bolt_r2 <= 81)
    bolt_hole = bolt_r2 < 36
    height = np.where(bolt_ring, 0.72, np.where(bolt_hole, 0.38, height))
    diff = np.where(bolt_hole[:, :, None], diff * 0.65, np.where(bolt_ring[:, :, None], diff * 1.15, diff))
    rough = np.where(bolt_ring, 0.18, rough)

    paths = {}
    for name, arr, mode in [
        ("deck_panel_diff.png", np.clip(diff * 255.0 + 0.5, 0, 255).astype(np.uint8), "RGB"),
        ("deck_panel_rough.png", np.clip(rough * 255.0 + 0.5, 0, 255).astype(np.uint8), "L"),
        ("deck_panel_normal.png", height_to_normal_gl(height, strength=4.5), "RGB"),
    ]:
        p = OUT_DIR / name
        Image.fromarray(arr, mode=mode).save(p, optimize=False)
        paths[name] = {"path": str(p), "size": [size, size], "bytes": p.stat().st_size}
    return paths


def load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont:
    for p in candidates:
        fp = Path(p)
        if fp.exists():
            try:
                return ImageFont.truetype(str(fp), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def generate_signage() -> dict:
    """High-res engraved brushed-gunmetal signage: '07树 · 14枝 · 观测廊桥 / OBSERVATION SKYWAY 07.14'."""
    W, H = 2048, 1024
    print(f"[TEX] Generating {W}x{H} signage_07_14 engraved metal plaque...")

    # Horizontal brushed gunmetal titanium substrate
    rng = np.random.default_rng(714)
    streaks = rng.normal(0.0, 1.0, size=(H, 128)).astype(np.float32)
    streak_img = Image.fromarray(np.clip((streaks * 0.22 + 0.5) * 255, 0, 255).astype(np.uint8), mode="L")
    streak = np.asarray(streak_img.resize((W, H), resample=Image.Resampling.BILINEAR), dtype=np.float32) / 255.0 - 0.5
    macro = tileable_fbm(H, W, octaves=(4, 12, 28), weights=(0.5, 0.3, 0.2), seed=715)

    # Dark anodized gunmetal base
    base = 0.145 + 0.032 * streak + 0.025 * (macro - 0.5)
    rgb = np.stack([base * 0.90, base * 0.98, base * 1.08], axis=-1)
    img = Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img)

    # Height mask for laser-etched relief (128 = flat plate, <128 = etched recess, >128 = raised bevel frame)
    h_img = Image.new("L", (W, H), 150)
    h_draw = ImageDraw.Draw(h_img)

    # Chamfered outer border & inner architectural hairline frame
    draw.rectangle([24, 24, W - 24, H - 24], outline=(165, 178, 192), width=6)
    draw.rectangle([48, 48, W - 48, H - 48], outline=(95, 108, 122), width=3)
    h_draw.rectangle([24, 24, W - 24, H - 24], outline=215, width=8)
    h_draw.rectangle([48, 48, W - 48, H - 48], outline=95, width=4)

    # Top accent status band + sector marker bar
    draw.rectangle([76, 84, W - 76, 178], fill=(30, 38, 46), outline=(120, 138, 154), width=2)
    draw.rectangle([76, 84, 118, 178], fill=(235, 168, 72))  # Warm architectural amber index stripe
    h_draw.rectangle([76, 84, W - 76, 178], outline=100, width=3)

    # Four machined corner hex-socket mounting bolts
    for bx, by in [(96, 932), (W - 96, 932), (W - 96, 130)]:
        draw.ellipse([bx - 24, by - 24, bx + 24, by + 24], fill=(122, 132, 144), outline=(55, 62, 70), width=4)
        draw.ellipse([bx - 11, by - 11, bx + 11, by + 11], fill=(38, 42, 48))
        h_draw.ellipse([bx - 24, by - 24, bx + 24, by + 24], fill=210)
        h_draw.ellipse([bx - 11, by - 11, bx + 11, by + 11], fill=75)

    cn_fonts = [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
    ]
    en_fonts = [
        "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf",
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]

    f_badge = load_font(en_fonts, 46)
    f_cn_main = load_font(cn_fonts, 146)
    f_en_sub = load_font(en_fonts, 66)
    f_meta = load_font(en_fonts, 35)

    # Header bar text
    header_txt = "SECTOR 07  //  ARBOR-CITY INFRASTRUCTURE  //  CANTILEVER LEVEL +1,420M"
    draw.text((144, 108), header_txt, font=f_badge, fill=(214, 224, 234))
    h_draw.text((144, 108), header_txt, font=f_badge, fill=105)

    # Main etched brushed-silver Chinese title
    main_cn = "07树 · 14枝 · 观测廊桥"
    draw.text((112, 276), main_cn, font=f_cn_main, fill=(236, 242, 248))
    h_draw.text((112, 276), main_cn, font=f_cn_main, fill=85)

    # Crisp divider rule
    draw.rectangle([112, 496, W - 112, 504], fill=(158, 174, 190))
    draw.rectangle([112, 496, 460, 504], fill=(235, 168, 72))
    h_draw.rectangle([112, 496, W - 112, 504], fill=95)

    # English subtitle
    sub_en = "OBSERVATION SKYWAY  07.14"
    draw.text((112, 548), sub_en, font=f_en_sub, fill=(198, 212, 226))
    h_draw.text((112, 548), sub_en, font=f_en_sub, fill=102)

    # Directional chevron arrow graphic on right
    for ox in (0, 54):
        pts = [
            (1640 + ox, 544),
            (1710 + ox, 544),
            (1766 + ox, 598),
            (1710 + ox, 652),
            (1640 + ox, 652),
            (1696 + ox, 598),
        ]
        draw.polygon(pts, fill=(232, 176, 86) if ox == 54 else (172, 186, 200))
        h_draw.polygon(pts, fill=92)

    # Footer telemetry / safety strip (ASCII separators only, safely inset between corner bolts)
    footer_txt = "SPAN 07-14-E  |  WIND RATING 65 M/S  |  PEDESTRIAN & SHUTTLE CORRIDOR  |  KEEP CLEAR OF RAILING"
    draw.text((178, 898), footer_txt, font=f_meta, fill=(142, 156, 170))
    h_draw.text((178, 898), footer_txt, font=f_meta, fill=112)

    # Save albedo, roughness (etched text is rougher matte; brushed plate is semi-gloss), and normal
    h_arr = np.asarray(h_img, dtype=np.float32) / 255.0 + 0.02 * streak
    rough_arr = np.where(np.asarray(h_img) < 130, 0.56, 0.24 + 0.06 * streak + 0.04 * (macro - 0.5))
    rough_u8 = np.clip(rough_arr * 255.0, 0, 255).astype(np.uint8)
    norm_u8 = height_to_normal_gl(h_arr, strength=3.5)

    paths = {}
    p_diff = OUT_DIR / "signage_07_14.png"
    img.save(p_diff)
    paths["signage_07_14.png"] = {"path": str(p_diff), "size": [W, H], "bytes": p_diff.stat().st_size}

    p_rough = OUT_DIR / "signage_07_14_rough.png"
    Image.fromarray(rough_u8, mode="L").save(p_rough)
    paths["signage_07_14_rough.png"] = {"path": str(p_rough), "size": [W, H], "bytes": p_rough.stat().st_size}

    p_norm = OUT_DIR / "signage_07_14_normal.png"
    Image.fromarray(norm_u8, mode="RGB").save(p_norm)
    paths["signage_07_14_normal.png"] = {"path": str(p_norm), "size": [W, H], "bytes": p_norm.stat().st_size}
    return paths


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {}
    manifest.update(generate_curtain_wall(4096))
    manifest.update(generate_deck_panel(4096))
    manifest.update(generate_signage())
    manifest_path = OUT_DIR / "textures_2d_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"[DONE] Generated {len(manifest)} 2D PBR maps -> {OUT_DIR}")
    for k, v in manifest.items():
        print(f"  - {k}: {v['size'][0]}x{v['size'][1]} ({v['bytes']//1024} KB)")


if __name__ == "__main__":
    main()
