# ⚡ Giverny · Clair de Lune — The Kimi Flash Challenge (`#KimiFlash`) Special Entry

> **Built specifically for [The Kimi Flash Challenge (`#KimiFlash`)](https://x.com/KimiProduct/status/2135345140579590287) with Kimi K3.2 Flash.**  
> **为 `@KimiProduct` 官方活动 The Kimi Flash Challenge (`#KimiFlash`) 打造的纯代码写实 3D 参赛特供作品。**

[![Live Interactive Demo](https://img.shields.io/badge/▶_Play_Live_Demo-GitHub_Pages-2ea44f?style=for-the-badge)](https://seteiro.github.io/animation-test/projects/giverny-clair-de-lune-kimi/)
[![Built with Kimi K3.2 Flash](https://img.shields.io/badge/Built_With-Kimi_K3.2_Flash-111827?style=for-the-badge)](https://x.com/KimiProduct/status/2135345140579590287)
[![Zero External Assets](https://img.shields.io/badge/External_Assets-0%20Models%20%7C%200%20Textures%20%7C%200%20Audio-0ea5e9?style=for-the-badge)](#architecture--technical-highlights)

![Giverny Clair de Lune — 4-Mood Photoreal QA Sheet](../../demos/giverny-clair-de-lune-kimi-qa.png)

- **🌐 Live Interactive Demo / 在线可玩**：[https://seteiro.github.io/animation-test/projects/giverny-clair-de-lune-kimi/](https://seteiro.github.io/animation-test/projects/giverny-clair-de-lune-kimi/)
- **🎬 26s Cinema Preview (with Debussy *Clair de Lune* audio)**：[giverny-clair-de-lune-kimi-preview.mp4](../../demos/giverny-clair-de-lune-kimi-preview.mp4)

---

## ✨ Concept / 作品简介

**Giverny · Clair de Lune** is a **100% pure-code, zero-asset, physically-based real-time 3D WebGL2** reconstruction of Claude Monet's Japanese footbridge and water lily pond in Giverny, transitioning seamlessly across four atmospheric lighting moods — **Morning Mist → Sunlit Noon → Golden Hour → Clair de Lune** — accompanied by a live browser-synthesized Debussy *Clair de Lune* felt-piano score.

All shaders, geometry, PBR textures, lighting, water reflections, and musical synthesis were authored with **Kimi K3.2 Flash** using a clean modular ES-module architecture with **zero build step** and **zero external `.glb`, `.png`, `.hdr`, or `.mp3` assets**.

**核心亮点**：
- **零外部素材 / 零构建步骤**：无任何 3D 模型、无外部贴图、无音频采样文件，纯 Three.js r170 + GLSL + Web Audio API 在浏览器内实时生成；
- **极简画廊视角**：99% 无遮挡电影画幅，仅保留右下角极细四时光影滑块（`Morning · Noon · Golden · Moon`）、声音开关与 `H` 键纯净全屏；
- **全代码由 Kimi K3.2 Flash 驱动构建**：严格按冻结接口契约分模块迭代，历经 4× 硬件 MSAA、全立体 3D 植物重构与动态帧间稳定性审计。

---

## 🔬 Architecture & Technical Highlights

| Module | File | Procedural Systems Built by Kimi K3.2 Flash |
|---|---|---|
| **PBR Textures** | [`src/textures.js`](src/textures.js) | 10 procedural PBR texture sets generated on cold startup (~330 ms): `1024×1024` sage-painted timber with hairline paint craquelure, cedar deck wood with cross-saw grain, `512×512` porous cut limestone with crevice moss, willow bark, seamless periodic water normal maps, and 3-order bifurcating lily-pad venation & roughness maps. |
| **Sky & 4-Mood Lighting** | [`src/lighting.js`](src/lighting.js) | Physical Rayleigh/Mie atmospheric sky dome, sculpted self-shadowed cumulus & cirrus wisps, procedural full moon with maria & lunar halo, twinkling night stars, `2048×2048` PCFSoft shadows with 3/4 raking sun/moon light, zero-leak `PMREMGenerator` IBL bounce, volumetric sunbeams/moonbeams, and `FogExp2` aerial haze. |
| **Physical Mirror Water** | [`src/water.js`](src/water.js) | `1280×1280` HalfFloat real-time planar reflection pass using a mirrored virtual camera with **Lengyel oblique near-plane clipping** (`Y = 0.01`), Schlick Fresnel (`F0 = 0.055`), Beer-Lambert emerald-tannin absorption, smooth Cat's-Paw wind patches, C2 shoreline meniscus darkening, and C1 soft-knee silver moonlight GGX reflection ribbon. |
| **Bridge & 3D Wisteria** | [`src/bridge.js`](src/bridge.js) | Full PBR arched Japanese footbridge (`X ∈ [-6.8, 6.8]`): 3-layer laminated curved stringers, 40 individually beveled cedar deck planks with 1.5 cm gaps & iron nails, wrought-iron bolt plates, wet-waterline cut-stone piers, 92 fallen deck petals, 18 twining tendrils, **368 true-3D sculpted wisteria racemes** (38–46 3D pea-blossom florets each, `alphaTest = 0`, backlit translucency) + **640 true-3D compound leaf sprigs**. |
| **3D Botanicals & Fireflies** | [`src/flora.js`](src/flora.js) | **1,350 true-3D weeping willow twigs** (27–30 folded 3D lanceolate leaves each), 3D sculpted purple & golden Giverny irises, feathery far-shore tree crowns, **8,150 curved grass blades**, 2,601 sedges, 780 woodland ferns, 165 veined lily pads with soft meniscus shadows, 38 lifecycle Nymphaea blooms (buds → half-open → full), and 75 `uMoonFactor`-gated warm amber fireflies. |
| **Debussy *Clair de Lune* Audio** | [`src/audio.js`](src/audio.js) | Pure Web Audio API felt-piano synthesizer (detuned unison strings, velocity-scaled felt low-pass filter, stereo hall convolution reverb) performing Debussy's *Clair de Lune* (D♭ major, 9/8 rubato) + soft Giverny breeze. |
| **Optical Post & Controls** | [`src/main.js`](src/main.js) | WebGL2 **4× hardware MSAA** HDR `WebGLRenderTarget` (`HalfFloatType`), ACES Filmic tone mapping, highlight-only 35mm optical halation + subtle lens vignette + stationary anti-banding dither, damped `OrbitControls`, and deterministic `window.__GIVERNY__` verification hooks. |

---

## 🎮 Controls & Local Run / 交互与本地运行

### Interactive Controls
- **Drag / Scroll**: Orbit and zoom freely around the pond and arched footbridge
- **Bottom-Right Pill**: Click `Morning` / `Noon` / `Golden` / `Moon` or scrub continuously across the 24-hour light arc
- **`♪` button or `M` key**: Toggle procedural Debussy *Clair de Lune* felt-piano audio
- **`H` key**: Toggle ultra-clean 100% frameless fullscreen view

### Run Locally (Zero Build Step)

```bash
cd projects/giverny-clair-de-lune-kimi
python3 -m http.server 8000
# Open http://localhost:8000/
```

---

## ✅ Verification Summary / 验收记录

- **WebGL2 Runtime QA**: Headless Chromium (ANGLE Metal WebGL2) across all 4 lighting moods and macro camera angles — `0` console errors, `0` page errors, `0` failed requests, `gl.getError() === 0`, `target.samples === 4` (4× hardware MSAA).
- **Motion & Master Video QA**: 26.00 s 1080p @ 30 fps master captured at exact `1.00×` deterministic real-time step (`0` black frames, `0` frozen windows, far-bank foliage locked rock-solid still).
