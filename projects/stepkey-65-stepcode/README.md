# 《STEP-KEY 65》— Pure-Code Industrial Design Macro Film & Launch Site

> **100% pure-Python Blender 4.3+ Cycles film, procedural Thocky mechanical ASMR soundtrack, independent 21-check contact auditor, supersampled GPU render pipeline, and static product launch site — authored end-to-end by Step Code Desktop (multi-subagent orchestration).**

![STEP-KEY 65 v3.1 6-Shot 1080p Supersampled QA](../../demos/stepkey-65-stepcode-qa.png)

- 🎬 **Final Preview MP4 (`24.00 s · 1920×1080 · 24 fps · 1.33× Supersampled`)**: [`demos/stepkey-65-stepcode-preview.mp4`](../../demos/stepkey-65-stepcode-preview.mp4)
- 🌐 **Static Product Launch Site**: [`site/index.html`](site/index.html)
- ✅ **Independent Engineering Audit**: [`output/audit_report.json`](output/audit_report.json) (`21 PASS / 0 WARN / 0 FAIL`)
- 📊 **Temporal Edge Stability Audit**: [`output/temporal_stability.json`](output/temporal_stability.json) (`PASS`)

---

## Frozen Specification / 冻结规格

| Dimension | Frozen Contract |
| :--- | :--- |
| **Format** | `1920×1080`, `24 fps`, `576` frames (`24.000 s`), Cycles `AgX - Medium High Contrast`, CPU Compositor |
| **Assets (100% Pure Code)** | 67 transparent mechanical switches (gold cross stems + 8-turn copper helix springs + brass contact leaves), 66 dual-finish smoked keycaps (micro-frosted top + polished sidewalls, matte titanium arrows, champagne-gold ESC), 1 sculpted 4-tier brushed champagne-gold `Hero_Step_Enter`, 1.5 mm brushed champagne-gold CNC switch plate, 3D QFN-48 MCU + crystal + 120+ SMD diodes/0603 caps/resistors, 4K obsidian ENIG gold-trace PCB, 2 diamond-knurled solid-brass rotary encoders, smoked chamfered polycarbonate chassis |
| **Anti-Crawling & Denoising (v3.1)** | `--supersample 1.33` (`2560×1440` internal render → Lanczos downsample to `1920×1080`), `128 spp`, `adaptive_threshold = 0.008`, `adaptive_min_samples = 48`, `sample_clamp_direct = 10.0`, `sample_clamp_indirect = 5.0`, `BLACKMAN_HARRIS` (`filter_width = 1.85`), `use_animated_seed = False`, OIDN `RGB_ALBEDO_NORMAL + ACCURATE`, Shot 1 `f/2.8` |
| **Audio (100% Procedural)** | `24.000 s · 48 kHz · 16-bit PCM stereo` (`-2.00 dBFS` peak), frame-locked domino lubed-thock assembly, brass rotary encoder detents (`f368–436`), deep resonant Hero Enter press (`f504`) |
| **Zero-Compromise Hygiene** | `0` Python Drivers, `0` FONT/text objects, `0` NaN/Inf transforms, `0` black frames, `0` static/frozen frames |

---

## Shot Architecture / 四镜分镜

1. **Shot 1 (`f1–144`, `0–6 s`) — Zero-Gravity Exploded Macro**: Smooth macro parallax through the suspended 3-layer stack (keycaps, copper-spring switches, brushed champagne-gold plate + 3D SMD obsidian ENIG PCB).
2. **Shot 2 (`f145–348`, `6–14.5 s`) — Domino Wave Assembly**: Diagonal cascading installation of all 67 switches and keycaps with per-key frame-locked thock acoustics and amber/lavender SMD underglow waves.
3. **Shot 3 (`f349–456`, `14.5–19 s`) — Leica-Grade Rotary Encoder Macro**: Razor-sharp macro focus on the satin champagne-brass diamond-knurled dual knobs executing synchronized 180° turns with crisp mechanical detent clicks.
4. **Shot 4 (`f457–576`, `19–24 s`) — Hero Stepped Enter & Assembled Reveal**: Moving softbox light sweep across the 4-tier brushed-gold `Hero_Step_Enter` key (`-4 mm` press & rebound at `f496–512`) pulling out to the full dark-studio hero silhouette.

---

## Iteration & Craft Notes / 迭代记录（v1 → v3.1）

- **v1 (Blind Build from Spec)**: Initial 6-subagent parallel build passing `21/21` contact audit & procedural ASMR synthesis.
- **v2 (Lookdev Alignment)**: Added Midjourney concept refs (`refs/ref_01..03.jpg`), rebuilt cylindrical diamond-knurled brass knobs, smoked polycarbonate chassis, and unstretched 6.25U spacebar geometry.
- **v3 (Apple / Leica Industrial Polish — 7 Parallel Subagents)**: Added 4K obsidian ENIG PCB texture (`src/enig_texture.py`), 3D SMD micro-electronics (`src/mod_pcb_smd_components.py`), 1.5 mm brushed champagne-gold switch plate, dual-finish velvet-frosted/polished keycaps with titanium arrow & gold ESC accents, and moving light-sweep studio lighting (`src/mod_lighting_cinema.py`).
- **v3.1 (Anti-Edge-Crawling & Anti-Denoiser-Boiling)**: Eliminated oblique specular edge crawling and shallow-DoF OIDN boiling via `f/2.8` macro aperture, `sample_clamp_direct = 10.0`, `BLACKMAN_HARRIS 1.85`, `use_animated_seed = False`, `OIDN RGB_ALBEDO_NORMAL + ACCURATE`, `adaptive_min_samples = 48`, and `1.33×` Lanczos supersampling (`--supersample 1.33`).

---

## Quick Reproduce / 复现命令

```bash
cd projects/stepkey-65-stepcode

# 1. Generate 4K ENIG PCB textures & build packed .blend (Blender 4.3+)
blender -b --factory-startup --python src/build_film.py

# 2. Run independent 21-check physical contact & framing audit (must be 0 FAIL)
blender -b --factory-startup output/stepkey65.blend --python tools/contact_audit.py

# 3. Synthesize procedural 24.000s Thocky mechanical ASMR soundtrack
python3 src/make_soundtrack.py

# 4. Render 576 frames on NVIDIA OPTIX GPU with 1.33x Lanczos supersampling
blender -b --factory-startup output/stepkey65.blend \
  --python tools/render_gpu.py -- --mode full --start 1 --end 576 --supersample 1.33
```

Parallel multi-worker rendering (`--no-encode` + `--encode-only`):

```bash
blender -b --factory-startup --threads 4 output/stepkey65.blend \
  --python tools/render_gpu.py -- --mode full --start 1 --end 288 --supersample 1.33 --no-encode
blender -b --factory-startup --threads 4 output/stepkey65.blend \
  --python tools/render_gpu.py -- --mode full --start 289 --end 576 --supersample 1.33 --no-encode
blender -b --factory-startup output/stepkey65.blend \
  --python tools/render_gpu.py -- --mode full --encode-only
```
