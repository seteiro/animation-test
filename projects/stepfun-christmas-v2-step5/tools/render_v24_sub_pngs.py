#!/usr/bin/env python3
"""Render 5 crisp 1920x1080 transparent RGBA bilingual (中文 + English) cinema subtitle PNGs using macOS PingFang + Helvetica."""
import json, os
from PIL import Image, ImageDraw, ImageFilter, ImageFont

PROJ = "."
OUT_DIR = os.path.join(PROJ, "output/tts_v24")
os.makedirs(OUT_DIR, exist_ok=True)

CUES = [
    ("01_too_high", 6.35, 8.30, "糟了……实在太高啦！", "Oh no... it's way too high!"),
    ("02_reset", 11.30, 13.95, "交给我！一键 RESET！", "I've got you! Time to RESET!"),
    ("03_flying", 16.85, 18.75, "哇哦！我们起飞啦！", "Whoa! We're flying!"),
    ("04_we_did_it", 22.05, 24.10, "耶！我们拯救了圣诞节！", "Yes! We saved Christmas!"),
    ("05_merry_christmas", 26.55, 29.10, "祝大家圣诞快乐！", "Merry Christmas, everyone!"),
]

def load_font(paths, size):
    for p, idx in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size=size, index=idx)
            except Exception:
                pass
    return ImageFont.load_default()

zh_font = load_font([
    ("/System/Library/Fonts/PingFang.ttc", 2),   # Semibold/Medium
    ("/System/Library/Fonts/PingFang.ttc", 0),
    ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
], 46)
en_font = load_font([
    ("/System/Library/Fonts/HelveticaNeue.ttc", 1),  # Bold/Medium
    ("/System/Library/Fonts/Helvetica.ttc", 1),
    ("/System/Library/Fonts/PingFang.ttc", 0),
], 28)

W, H = 1920, 1080
manifest = []
for cid, t0, t1, zh, en in CUES:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dummy = ImageDraw.Draw(img)
    zb = dummy.textbbox((0, 0), zh, font=zh_font)
    eb = dummy.textbbox((0, 0), en, font=en_font)
    zw, zh_h = zb[2] - zb[0], zb[3] - zb[1]
    ew, eh_h = eb[2] - eb[0], eb[3] - eb[1]

    pad_x, pad_y, gap = 38, 16, 10
    pill_w = max(zw, ew) + pad_x * 2
    pill_h = zh_h + gap + eh_h + pad_y * 2
    px0 = (W - pill_w) // 2
    py1 = H - 36
    py0 = py1 - pill_h

    # Subtle cinema dark frosted capsule behind text for 100% readability over bright wood/snow
    pill_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill_layer)
    pd.rounded_rectangle([px0, py0, px0 + pill_w, py1], radius=22, fill=(12, 16, 26, 148), outline=(255, 224, 150, 90), width=2)
    img = Image.alpha_composite(img, pill_layer)

    # Soft drop shadow layer
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    zx = (W - zw) // 2 - zb[0]
    zy = py0 + pad_y - zb[1]
    ex = (W - ew) // 2 - eb[0]
    ey = py0 + pad_y + zh_h + gap - eb[1]
    sd.text((zx, zy + 2), zh, font=zh_font, fill=(0, 0, 0, 210))
    sd.text((ex, ey + 2), en, font=en_font, fill=(0, 0, 0, 200))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=3))
    img = Image.alpha_composite(img, shadow)

    # Crisp warm ivory ZH + soft ice-white EN text
    d = ImageDraw.Draw(img)
    d.text((zx, zy), zh, font=zh_font, fill=(255, 248, 230, 255))
    d.text((ex, ey), en, font=en_font, fill=(214, 232, 255, 240))

    out_png = os.path.join(OUT_DIR, f"sub_{cid}.png")
    img.save(out_png)
    manifest.append({"id": cid, "t0": t0, "t1": t1, "png": out_png, "zh": zh, "en": en})

with open(os.path.join(OUT_DIR, "subs_manifest.json"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=2)
print(f"Rendered {len(manifest)} bilingual RGBA subtitle PNGs -> {OUT_DIR}")
