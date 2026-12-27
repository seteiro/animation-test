"""Generate crisp, weathered multilingual 2D graphic textures for Day 4 (system Python + Pillow).

Produces high-resolution PNG assets in day4-voight-kampff/assets/textures_2d/:
1. dossier_page_main.png    - Aged LAPD 2049 / NEXUS-6 / Electric Sheep dossier (EN + 繁體中文 + 日本語)
2. dossier_page_notes.png   - Secondary test transcript with red stamps, coffee stain, handwritten marks
3. wall_calendar_2049.png   - Retro 1982/2049 multilingual wall calendar (TYRELL / 昭和風 / 十一月)
4. enamel_sign_nosmoke.png  - Weathered multilingual NO SMOKING / 嚴禁吸煙 / 禁煙 enamel wall plate
5. neon_sign_tyrell.png     - Distant out-of-focus rain-night neon sign (TYRELL / 泰瑞爾 / 仿生人)
6. neon_sign_offworld.png   - Distant amber/red rain-night neon sign (OFF-WORLD / 新殖民地 / 麵)
7. crt_pupil_frames/        - 48-frame looping CRT iris/pupil dilation + live empathy waveform PNG sequence
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pil_graphics import add_paper_aging, add_scanlines, load_font, save_png

OUT_DIR = PROJECT_ROOT / "assets" / "textures_2d"
CRT_SEQ_DIR = OUT_DIR / "crt_pupil_seq"


def _add_grunge_speckles(img: Image.Image, seed: int, count: int = 350, dark: bool = True) -> Image.Image:
    rng = random.Random(seed)
    base = img.convert("RGBA")
    w, h = base.size
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for _ in range(count):
        x = rng.randint(0, w)
        y = rng.randint(0, h)
        r = rng.randint(1, max(2, w // 180))
        if dark:
            col = (rng.randint(25, 55), rng.randint(22, 45), rng.randint(18, 36), rng.randint(15, 55))
        else:
            col = (rng.randint(190, 235), rng.randint(185, 225), rng.randint(170, 210), rng.randint(10, 35))
        d.ellipse([(x - r, y - r), (x + r, y + r)], fill=col)
    return Image.alpha_composite(base, ov)


def make_dossier_main() -> Path:
    w, h = 1400, 1980
    img = Image.new("RGBA", (w, h), (222, 210, 184, 255))
    draw = ImageDraw.Draw(img)

    f_title = load_font(56, "latin")
    f_cjk_lg = load_font(44, "cjk")
    f_cjk_md = load_font(30, "cjk")
    f_mono_lg = load_font(34, "mono")
    f_mono = load_font(26, "mono")
    f_mono_sm = load_font(21, "mono")

    # Outer double border
    draw.rectangle([(52, 52), (w - 52, h - 52)], outline=(42, 36, 30, 220), width=4)
    draw.rectangle([(66, 66), (w - 66, h - 66)], outline=(42, 36, 30, 140), width=2)

    # Header bar
    draw.rectangle([(88, 92), (w - 88, 220)], fill=(34, 38, 42, 235))
    draw.text((116, 108), "L.A.P.D.  //  REP-DETECT DIVISION", font=f_title, fill=(235, 226, 200, 245))
    draw.text((116, 174), "VOIGHT-KAMPFF EMPATHY PROTOCOL · 複製人檢測檔案 · レプリカント検査", font=load_font(26, "cjk"), fill=(198, 178, 134, 235))

    # Case metadata box
    draw.line([(88, 252), (w - 88, 252)], fill=(45, 40, 34, 200), width=3)
    meta_lines = [
        ("CASE NO.", "VK-2049-1109-N6   //   SECTOR 04 RAIN TOWER"),
        ("SUBJECT CLASS", "NEXUS-6 / EXPERIMENTAL SYNTHETIC (仿生人六型)"),
        ("CROSS-REF", "ELECTRIC SHEEP REGISTRY  ·  電子羊登錄簿 #004417"),
        ("EXAMINER", "DECKARD, R.  [BADGE B-263-54]   //   測試官"),
        ("DATE / TIME", "NOV 2049  ·  02:14 PST  ·  ACID PRECIPITATION 12mm/h"),
    ]
    y = 276
    for k, v in meta_lines:
        draw.text((104, y), f"{k:<15}", font=f_mono_lg, fill=(58, 46, 36, 235))
        draw.text((385, y), v, font=f_cjk_md, fill=(32, 30, 28, 240))
        y += 50
        draw.line([(96, y - 8), (w - 96, y - 8)], fill=(120, 108, 90, 110), width=1)

    # Photogram / Iris Reference Diagram box (right side)
    bx0, by0, bx1, by1 = 860, 560, 1300, 990
    draw.rectangle([(bx0, by0), (bx1, by1)], fill=(28, 30, 28, 245), outline=(42, 36, 30, 240), width=4)
    cx, cy = (bx0 + bx1) // 2, (by0 + by1) // 2 - 15
    for r, col in [(140, (92, 112, 98, 255)), (118, (148, 136, 98, 255)), (86, (186, 146, 86, 255)), (44, (16, 18, 18, 255))]:
        draw.ellipse([(cx - r, cy - r), (cx + r, cy + r)], fill=col)
    # Radial iris fibers
    rng = random.Random(2049)
    for deg in range(0, 360, 4):
        ang = math.radians(deg)
        r1 = 46
        r2 = rng.randint(105, 134)
        draw.line(
            [(cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)), (cx + r2 * math.cos(ang), cy + r2 * math.sin(ang))],
            fill=(70, 52, 32, 130),
            width=2,
        )
    # Crosshair
    draw.line([(cx - 165, cy), (cx + 165, cy)], fill=(210, 120, 55, 180), width=2)
    draw.line([(cx, cy - 165), (cx, cy + 165)], fill=(210, 120, 55, 180), width=2)
    draw.text((bx0 + 22, by1 - 44), "OPTIC SCAN: +14.2% DILATION", font=f_mono_sm, fill=(218, 186, 124, 240))

    # Left side interrogation transcript (EN + ZH + JP) — strictly fits left of bx0=860
    draw.text((104, 562), "TEST TRANSCRIPT // 移情問答記錄", font=load_font(38, "cjk"), fill=(38, 32, 28, 245))
    transcript = [
        "Q-01: You are in a desert, walking in the sand...",
        "      你在荒漠之中獨行，腳下是滾燙流沙……",
        "Q-02: You see a tortoise flipped on its back.",
        "      你低頭看見一隻陸龜翻覆，無法起身。",
        "Q-03: 「なぜ助けないのですか？」 (Why not help?)",
        "OBS : Capillary dilation delayed 0.42s.",
        "OBS : Pupil unstable under 3200K tungsten lamp.",
        "NOTE: Subject asked if electric sheep dream.",
        "      受試者反問：仿生人會夢見電子羊嗎？",
    ]
    ty = 626
    f_t_mono = load_font(21, "mono")
    f_t_cjk = load_font(25, "cjk")
    for line in transcript:
        draw.text((104, ty), line, font=f_t_cjk if any(ord(c) > 127 for c in line) else f_t_mono, fill=(36, 34, 32, 230))
        ty += 42

    # Waveform chart strip
    wy0, wy1 = 1045, 1335
    draw.rectangle([(104, wy0), (w - 104, wy1)], fill=(208, 198, 174, 255), outline=(60, 52, 44, 220), width=3)
    for gx in range(104, w - 104, 60):
        draw.line([(gx, wy0), (gx, wy1)], fill=(155, 142, 120, 140), width=1)
    for gy in range(wy0, wy1, 48):
        draw.line([(104, gy), (w - 104, gy)], fill=(155, 142, 120, 140), width=1)
    pts = []
    for i in range(120):
        px = 114 + int(i * (w - 228) / 119)
        spike = 0.0
        if 52 <= i <= 68:
            spike = math.sin((i - 52) / 16.0 * math.pi * 3.0) * 95.0
        elif 88 <= i <= 104:
            spike = math.sin((i - 88) / 16.0 * math.pi * 4.0) * 112.0
        py = int((wy0 + wy1) / 2 + math.sin(i * 0.45) * 18.0 + spike)
        pts.append((px, max(wy0 + 12, min(wy1 - 12, py))))
    draw.line(pts, fill=(44, 34, 30, 235), width=4)
    draw.text((120, wy0 + 12), "AUTONOMIC FLUCTUATION TRACE  ·  自主神經反應波形  ·  24Hz", font=f_cjk_md, fill=(58, 48, 40, 235))

    # Footer / Barcode / Signatures
    draw.text((104, 1390), "CLASSIFICATION: RETIRING ORDER PENDING // 待覆核處置", font=load_font(36, "cjk"), fill=(42, 34, 30, 235))
    draw.text((104, 1456), "TYRELL CORPORATION GENETIC DESIGN  ·  泰瑞爾生物工程公司  ·  タイレル社", font=load_font(28, "cjk"), fill=(64, 56, 48, 220))
    draw.text((104, 1516), "ORIGAMI MARKER LOGGED BY OFFICER GAFF:  [UNICORN / SHEEP]", font=load_font(30, "mono"), fill=(42, 34, 30, 230))

    # Distressed red CONFIDENTIAL / 機密 rubber stamp (rotated)
    stamp = Image.new("RGBA", (660, 220), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    sd.rectangle([(14, 14), (646, 206)], outline=(156, 28, 24, 205), width=10)
    sd.rectangle([(26, 26), (634, 194)], outline=(156, 28, 24, 145), width=3)
    sd.text((42, 42), "CONFIDENTIAL · 機密", font=load_font(50, "cjk"), fill=(156, 28, 24, 210))
    sd.text((54, 122), "NEXUS-6  /  VOIGHT-KAMPFF", font=load_font(34, "mono"), fill=(156, 28, 24, 195))
    stamp = stamp.rotate(12, expand=True, resample=Image.BICUBIC)
    img.alpha_composite(stamp, (625, 1555))

    # Barcode block
    bx = 108
    for i in range(54):
        bw = 4 if (i * 7 + 3) % 5 < 2 else 9
        if i % 2 == 0:
            draw.rectangle([(bx, 1690), (bx + bw, 1845)], fill=(30, 28, 26, 225))
        bx += bw + 4
    draw.text((108, 1858), "LAPD-VK-09-2049-88412-NEXUS6", font=f_mono, fill=(40, 36, 32, 220))

    img = add_paper_aging(img, seed=1982, coffee_rings=2)
    img = _add_grunge_speckles(img, seed=2049, count=450, dark=True)
    return save_png(img, OUT_DIR / "dossier_page_main.png")


def make_dossier_notes() -> Path:
    w, h = 1200, 1680
    img = Image.new("RGBA", (w, h), (214, 204, 178, 255))
    draw = ImageDraw.Draw(img)
    f_mono = load_font(28, "mono")
    f_cjk = load_font(32, "cjk")

    for y in range(180, h - 120, 56):
        draw.line([(85, y), (w - 85, y)], fill=(126, 148, 168, 125), width=2)
    draw.line([(165, 90), (165, h - 90)], fill=(176, 92, 86, 130), width=3)

    draw.text((190, 96), "FIELD LOG  //  現場紀錄  ·  雨夜審訊室 #04", font=f_cjk, fill=(40, 36, 34, 240))
    notes = [
        "01:42  Rain pressure rising. Window condensation heavy.",
        "01:55  Bellows calibration OK (18 BPM baseline).",
        "02:03  Subject gaze locked on origami unicorn.",
        "02:08  「夢を見るか？」 Do androids dream of electric sheep?",
        "02:11  CRT phosphor drift checked; iris probe at 52mm.",
        "02:14  ANOMALY: Empathy needle lagged 1.3s at Q-07.",
        "       瞳孔擴張延遲 —— 疑似第六代複製人記憶植入。",
        "02:19  Keep lamp dim (3200K). Ceiling fan shadow steady.",
        "02:24  Gaff left two foil figures at desk corner.",
    ]
    y = 190
    for line in notes:
        draw.text((190, y), line, font=f_cjk if any(ord(c) > 127 for c in line) else f_mono, fill=(36, 38, 46, 228))
        y += 112

    img = add_paper_aging(img, seed=2019, coffee_rings=1)
    return save_png(img, OUT_DIR / "dossier_page_notes.png")


def make_wall_calendar() -> Path:
    w, h = 1024, 1440
    img = Image.new("RGBA", (w, h), (224, 214, 192, 255))
    draw = ImageDraw.Draw(img)
    f_big = load_font(120, "latin")
    f_cjk_lg = load_font(54, "cjk")
    f_cjk_sm = load_font(30, "cjk")
    f_mono = load_font(38, "mono")

    # Top retro header band (deep faded crimson/rust)
    draw.rectangle([(48, 48), (w - 48, 360)], fill=(116, 36, 32, 240))
    draw.text((88, 76), "2049", font=f_big, fill=(238, 224, 192, 245))
    draw.text((430, 96), "NOVEMBER  ·  十一月", font=f_cjk_lg, fill=(238, 224, 192, 240))
    draw.text((430, 174), "泰瑞爾工業歷  //  TYRELL CORP", font=f_cjk_sm, fill=(224, 190, 144, 230))
    draw.text((430, 224), "洛杉磯第四雨區  ·  新東京標準時", font=f_cjk_sm, fill=(214, 180, 140, 220))

    # Day headers
    days = ["SUN 日", "MON 月", "TUE 火", "WED 水", "THU 木", "FRI 金", "SAT 土"]
    col_w = (w - 96) // 7
    for idx, label in enumerate(days):
        x0 = 48 + idx * col_w
        col = (146, 38, 34, 235) if idx == 0 else (44, 42, 38, 235)
        draw.text((x0 + 14, 392), label, font=f_cjk_sm, fill=col)
    draw.line([(48, 444), (w - 48, 444)], fill=(48, 44, 38, 220), width=4)

    # Calendar grid (Nov 2049 starts Monday)
    row_h = 160
    day_num = 1
    for r in range(5):
        y0 = 460 + r * row_h
        for c in range(7):
            x0 = 48 + c * col_w
            draw.rectangle([(x0, y0), (x0 + col_w, y0 + row_h)], outline=(96, 88, 76, 150), width=2)
            if (r == 0 and c < 1) or day_num > 30:
                continue
            col = (148, 38, 34, 235) if c == 0 else (34, 34, 34, 235)
            draw.text((x0 + 18, y0 + 18), f"{day_num:02d}", font=f_mono, fill=col)
            if day_num == 9:
                # Hand-drawn red circle around Nov 9
                draw.ellipse([(x0 + 8, y0 + 8), (x0 + 92, y0 + 84)], outline=(172, 32, 26, 220), width=6)
                draw.text((x0 + 14, y0 + 96), "VK-09", font=load_font(24, "mono"), fill=(166, 32, 26, 230))
            day_num += 1

    draw.text((64, 1320), "OFF-WORLD COLONIES  ·  外星殖民地通航表  ·  オフワールド", font=f_cjk_sm, fill=(68, 62, 54, 220))
    img = add_paper_aging(img, seed=1998, coffee_rings=0)
    img = _add_grunge_speckles(img, seed=1999, count=260, dark=True)
    return save_png(img, OUT_DIR / "wall_calendar_2049.png")


def make_enamel_sign() -> Path:
    w, h = 1024, 512
    img = Image.new("RGBA", (w, h), (186, 178, 158, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([(18, 18), (w - 18, h - 18)], outline=(140, 32, 28, 240), width=16)
    draw.rectangle([(42, 42), (w - 42, h - 42)], outline=(38, 38, 40, 210), width=4)

    draw.rectangle([(56, 56), (w - 56, 184)], fill=(142, 34, 30, 245))
    draw.text((155, 78), "NOTICE  ·  告示  ·  注意", font=load_font(70, "cjk"), fill=(235, 226, 202, 245))
    draw.text((140, 220), "NO SMOKING IN INTERROGATION BAY", font=load_font(48, "latin"), fill=(30, 30, 32, 240))
    draw.text((150, 298), "審訊室內嚴禁吸煙   //   取調室内禁煙", font=load_font(46, "cjk"), fill=(36, 34, 32, 235))
    draw.text((235, 386), "L.A.P.D. SECTOR 04  ·  SEC. 1982-B", font=load_font(30, "mono"), fill=(76, 68, 58, 230))

    # Rust chips near corners
    rng = random.Random(404)
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for cx, cy in [(26, 26), (w - 26, 26), (26, h - 26), (w - 26, h - 26)]:
        for _ in range(28):
            rx = cx + rng.randint(-60, 60)
            ry = cy + rng.randint(-40, 40)
            rr = rng.randint(4, 22)
            od.ellipse([(rx - rr, ry - rr), (rx + rr, ry + rr)], fill=(78, 42, 22, rng.randint(80, 190)))
    img = Image.alpha_composite(img, ov)
    img = _add_grunge_speckles(img, seed=405, count=300, dark=True)
    return save_png(img, OUT_DIR / "enamel_sign_nosmoke.png")


def make_neon_signs() -> tuple[Path, Path]:
    # Sign 1: Cool cyan/teal multilingual neon billboard outside rain window
    w, h = 1024, 512
    img1 = Image.new("RGBA", (w, h), (6, 12, 18, 255))
    d1 = ImageDraw.Draw(img1)
    d1.rectangle([(24, 24), (w - 24, h - 24)], outline=(38, 220, 232, 255), width=10)
    d1.text((68, 62), "TYRELL  CORP", font=load_font(112, "latin"), fill=(96, 245, 255, 255))
    d1.text((74, 206), "泰瑞爾生物  ·  タイレル社", font=load_font(76, "cjk"), fill=(72, 218, 236, 255))
    d1.text((74, 336), "MORE HUMAN THAN HUMAN   //   NEXUS-6", font=load_font(42, "mono"), fill=(255, 168, 72, 255))
    img1 = img1.filter(ImageFilter.GaussianBlur(radius=1.2))
    p1 = save_png(img1, OUT_DIR / "neon_sign_tyrell.png")

    # Sign 2: Warm amber/crimson vertical-feel neon tower sign outside rain window
    w2, h2 = 512, 1024
    img2 = Image.new("RGBA", (w2, h2), (14, 8, 10, 255))
    d2 = ImageDraw.Draw(img2)
    d2.rectangle([(22, 22), (w2 - 22, h2 - 22)], outline=(255, 106, 48, 255), width=10)
    f_vert = load_font(124, "cjk")
    for idx, ch in enumerate(["新", "殖", "民", "地", "麵"]):
        col = (255, 152, 62, 255) if idx < 4 else (255, 76, 56, 255)
        d2.text((190, 68 + idx * 158), ch, font=f_vert, fill=col)
    d2.text((76, 892), "OFF-WORLD  2049", font=load_font(44, "latin"), fill=(102, 235, 255, 255))
    img2 = img2.filter(ImageFilter.GaussianBlur(radius=1.2))
    p2 = save_png(img2, OUT_DIR / "neon_sign_offworld.png")
    return p1, p2


def make_crt_pupil_sequence(num_frames: int = 48) -> Path:
    """Generate 48-frame looping CRT iris/pupil scan + live empathy waveform PNGs."""
    CRT_SEQ_DIR.mkdir(parents=True, exist_ok=True)
    w, h = 640, 480
    f_mono_lg = load_font(26, "mono")
    f_mono_sm = load_font(18, "mono")
    f_cjk_sm = load_font(20, "cjk")

    rng_iris = random.Random(1982)
    fiber_angles = [math.radians(a) for a in range(0, 360, 3)]
    fiber_lens = [rng_iris.uniform(0.76, 0.98) for _ in fiber_angles]
    fiber_tones = [rng_iris.uniform(0.65, 1.15) for _ in fiber_angles]

    for fi in range(num_frames):
        phase = fi / float(num_frames)
        # Pupil dilation curve: calm -> slow breath -> sharp empathy spike around 0.65
        dilation = 1.0 + 0.12 * math.sin(phase * 2.0 * math.pi) + 0.24 * math.exp(-((phase - 0.68) / 0.11) ** 2)
        cx = int(w * 0.40 + 4.0 * math.sin(phase * 4.0 * math.pi))
        cy = int(h * 0.46 + 2.5 * math.cos(phase * 2.0 * math.pi))

        img = Image.new("RGBA", (w, h), (5, 14, 11, 255))
        draw = ImageDraw.Draw(img)

        # Subtle phosphor grid
        for gx in range(0, w, 32):
            draw.line([(gx, 0), (gx, h)], fill=(16, 48, 36, 90), width=1)
        for gy in range(0, h, 32):
            draw.line([(0, gy), (w, gy)], fill=(16, 48, 36, 90), width=1)

        # Magnified illuminated eye / iris (amber-green retro CRT phosphor tone)
        r_sclera = 162
        r_iris = 122
        r_pupil = int(42 * dilation)
        draw.ellipse([(cx - r_sclera, cy - r_sclera + 24), (cx + r_sclera, cy + r_sclera - 24)], fill=(22, 42, 34, 255))
        draw.ellipse([(cx - r_iris, cy - r_iris), (cx + r_iris, cy + r_iris)], fill=(58, 92, 66, 255), outline=(146, 212, 148, 210), width=3)

        # Iris radial texture
        for ang, flen, tone in zip(fiber_angles, fiber_lens, fiber_tones):
            r0 = r_pupil + 4
            r1 = int(r_iris * flen)
            c_r = min(255, int(188 * tone))
            c_g = min(255, int(156 * tone))
            c_b = min(255, int(74 * tone))
            draw.line(
                [(cx + r0 * math.cos(ang), cy + r0 * math.sin(ang)), (cx + r1 * math.cos(ang), cy + r1 * math.sin(ang))],
                fill=(c_r, c_g, c_b, 200),
                width=2,
            )

        # Pupil + warm lamp corneal glint
        draw.ellipse([(cx - r_pupil, cy - r_pupil), (cx + r_pupil, cy + r_pupil)], fill=(4, 8, 7, 255), outline=(228, 178, 86, 170), width=2)
        draw.ellipse([(cx - 18, cy - 22), (cx - 4, cy - 8)], fill=(255, 240, 196, 235))
        draw.ellipse([(cx + 14, cy + 12), (cx + 22, cy + 20)], fill=(120, 235, 210, 160))

        # Measurement reticle rings + corner brackets
        draw.ellipse([(cx - 142, cy - 142), (cx + 142, cy + 142)], outline=(240, 164, 62, 185), width=2)
        draw.line([(cx - 168, cy), (cx - 56, cy)], fill=(240, 164, 62, 200), width=2)
        draw.line([(cx + 56, cy), (cx + 168, cy)], fill=(240, 164, 62, 200), width=2)
        draw.line([(cx, cy - 168), (cx, cy - 56)], fill=(240, 164, 62, 200), width=2)
        draw.line([(cx, cy + 56), (cx, cy + 168)], fill=(240, 164, 62, 200), width=2)

        # Right telemetry sidebar
        sx = 438
        draw.rectangle([(sx - 8, 22), (w - 16, h - 22)], outline=(64, 188, 134, 170), width=2)
        draw.text((sx + 6, 32), "VK-09 IRIS", font=f_mono_lg, fill=(138, 248, 186, 250))
        draw.text((sx + 6, 66), "瞳孔反応監視", font=f_cjk_sm, fill=(242, 184, 86, 235))
        mm_val = 3.2 + (dilation - 1.0) * 4.5
        bpm_val = int(68 + 26 * max(0.0, dilation - 0.95))
        delta_val = (dilation - 1.0) * 100.0
        draw.text((sx + 6, 108), f"DIA  {mm_val:4.2f} mm", font=f_mono_sm, fill=(142, 242, 182, 240))
        draw.text((sx + 6, 138), f"DEL {delta_val:+5.1f} %", font=f_mono_sm, fill=(255, 196, 92, 245))
        draw.text((sx + 6, 168), f"BPM  {bpm_val:3d}", font=f_mono_sm, fill=(142, 242, 182, 240))
        draw.text((sx + 6, 198), "BLUSH  LOW", font=f_mono_sm, fill=(248, 118, 76, 240))

        # Mini live ECG / empathy waveform inside sidebar
        wy_mid = 300
        draw.rectangle([(sx + 4, 244), (w - 26, 356)], fill=(8, 22, 16, 255), outline=(56, 148, 108, 170), width=1)
        wpts = []
        for k in range(60):
            wx = sx + 8 + int(k * (w - 38 - sx) / 59)
            t = (k / 60.0 + phase) * 2.0 * math.pi
            val = math.sin(t * 2.0) * 12.0 + math.sin(t * 7.0) * 6.0
            if 0.60 < ((k / 60.0 + phase) % 1.0) < 0.72:
                val += 30.0 * math.sin(((k / 60.0 + phase) % 1.0 - 0.60) / 0.12 * math.pi * 2.0)
            wpts.append((wx, int(wy_mid - val)))
        draw.line(wpts, fill=(120, 255, 178, 245), width=2)

        status_txt = "ANOMALY" if dilation > 1.18 else "SCANNING"
        status_col = (255, 96, 62, 255) if dilation > 1.18 else (126, 242, 176, 240)
        draw.text((sx + 6, 382), status_txt, font=f_mono_lg, fill=status_col)
        draw.text((sx + 6, 418), "NEXUS-6 檢驗", font=f_cjk_sm, fill=(224, 186, 102, 230))

        # Bottom banner
        draw.text((20, h - 38), f"LAPD EMPATHY TEST  //  FRAME {fi+1:02d}/{num_frames}  //  3200K LOCK", font=f_mono_sm, fill=(116, 214, 162, 215))

        img = add_scanlines(img, pitch=3, alpha=0.22)
        save_png(img, CRT_SEQ_DIR / f"crt_pupil_{fi+1:04d}.png")

    return CRT_SEQ_DIR


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p1 = make_dossier_main()
    p2 = make_dossier_notes()
    p3 = make_wall_calendar()
    p4 = make_enamel_sign()
    p5, p6 = make_neon_signs()
    seq = make_crt_pupil_sequence(48)
    print("TEXTURES_2D_OK:", p1.name, p2.name, p3.name, p4.name, p5.name, p6.name, f"crt_seq={len(list(seq.glob('*.png')))}")


if __name__ == "__main__":
    main()
