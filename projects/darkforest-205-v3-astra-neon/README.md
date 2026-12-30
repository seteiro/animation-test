# Day 05 · 《三体Ⅱ·黑暗森林》危机纪元 205 年 · 地下树城 V3（True-4K Hybrid Cinema）

**Crisis Era 205 · Subterranean Tree City (Three-Body II: The Dark Forest)**

> **Sci-Fi Day 30 Series — Day 05 / 30**  
> **First True-4K (`3840×1608` 2.39:1) Blender + Unreal Engine 5.8.4 Path Tracer Hybrid Short Film**  
> Built collaboratively by **Astra (`gpt-6.3-astra`) × Gemini Neon** — 100% physical 3D path-traced frames (`648 / 648`), zero AI-generated video pixels.

![Day 05 — 6-Panel True-4K QA Showcase](../../demos/darkforest-205-v3-astra-neon-qa.jpg)

---

## 1. Frozen Production Spec / 冻结规格

| Item | Value |
|---|---|
| **Duration & Frame Count** | `27.000 s` exact · `648` frames @ `24 fps` |
| **Native Master Resolution** | **True 4K Cinemascope `3840 × 1608`** (`2.39:1`, zero post Gaussian glow / zero synthetic grain / zero chromatic aberration) |
| **GitHub Preview** | [`demos/darkforest-205-v3-astra-neon-preview.mp4`](../../demos/darkforest-205-v3-astra-neon-preview.mp4) (`1920×804` Lanczos downscale from 4K master) |
| **Hybrid Render Engines** | **S01 (120f)**: Blender 4.5.0 Cycles `OPTIX` + GPU OIDN (`128 SPP`)<br>**S02–S05 (528f)**: Unreal Engine 5.8.4 native **Path Tracer** (`MoviePipelineDeferredPass_PathTracer`, `128 SPP` + GPU NNEDenoiser / OIDN 2.3.1, `r.PathTracing.FilterWidth=1.5`, `f/16` hyperfocal) |
| **Lookdev Direction** | 5-shot Midjourney v8.2 visual bible (concept target only; zero pixels enter the final film) |
| **3D Craft & Real PBR** | **16 custom Blender high-poly organic/hard-sci-fi GLB modules** (Calatrava/Zaha-Hadid flaring trunks, 3 distinct crystal glass calyx/teardrop/terrace biodomes, grooved skyway deck, 5.8m dual-ducted VTOL spinner, 22m warm-lit Sky Shuttle, 110m multi-arm hub, 120m curved skybridge) + **5 Poly Haven CC0 4K scanned PBR texture sets** + **143k-tri real Poly Haven broadleaf tree (`island_tree_01`, non-Nanite in Path Tracer)** |
| **Original Score** | `27.000 s` exact (`1,296,000` samples @ `48 kHz` stereo PCM24, `-15.0 LUFS`, `-3.06 dBTP`, `0` clips, double-zero tail) synthesized in pure Python + NumPy (`src/make_audio_v3_27s.py`) |

---

## 2. 5-Shot Narrative & Measured True-4K Render Timings

| Shot | Scene | Frames / Duration | Engine | Measured True-4K Render Time |
|---|---|---|---|---|
| **S01** | **Wake Room** (`07树 · 14枝 · 03叶` floating holographic glass, condensation window overlooking New Life City) | `120f` / `5.0s` | Blender 4.5.0 Cycles OPTIX (RTX 5090 3-shard) | `~60 min` (3-shard 4K glass refraction) |
| **S02** | **Skyway Overlook** (1–5m grooved titanium bridge deck, stainless handrail shadow stripes, dual-lane VTOL + Sky Shuttles) | `120f` / `5.0s` | UE 5.8.4 Path Tracer (RTX 5070 Ti) | `15.5 min` (`7.76 s/frame`, peak `8.1 GB` VRAM) |
| **S03** | **Calyx & Sky-Garden Glide** (22m warm-window Sky Shuttle gliding between 3 crystal glass biodomes & 143k-tri broadleaf gardens) | `120f` / `5.0s` | UE 5.8.4 Path Tracer (RTX 5070 Ti) | `17.5 min` (`8.75 s/frame`, peak `8.0 GB` VRAM) |
| **S04** | **700m High-Altitude City Overlook** (God's-eye plunge through clouds across endless steel-forest trunks, green sky-rings, skybridges & diagonal sunbeams) | `144f` / `6.0s` | UE 5.8.4 Path Tracer (RTX 5070 Ti) | `18.8 min` (`7.82 s/frame`, peak `8.0 GB` VRAM) |
| **S05** | **Zenith Sky Dome & Artificial Sun** (16mm low-angle look-up framed by backlit canopies into cobalt sky, clouds, pinpoint artificial sun & closing title) | `144f` / `6.0s` | UE 5.8.4 Path Tracer (RTX 5070 Ti) | `14.1 min` (`5.86 s/frame`, peak `8.0 GB` VRAM) |

- **Total UE 5.8.4 Path Tracer time on single RTX 5070 Ti**: `65.8 min` for `528` True-4K frames (`7.48 s/frame` average!).

---

## 3. Visual Breakthrough Proofs / 工艺演进证据

### 3.1 All 5 True-4K Shots vs Lookdev Bible
![All 5 True-4K Shots vs Lookdev Bible](output/v3_all5_4k_vs_bible.jpg)

### 3.2 True 4K (`3840×1608`) vs `1920×804` 1:1 Sharpness Proof
Disabling artificial lens chromatic aberration (`scene_fringe=0`), compressing bloom (`0.06`), locking `f/16` hyperfocal optics, tightening `r.PathTracing.FilterWidth=1.5`, removing post-process Gaussian glow/grain, and scaling natively to `3840×1608` completely eliminated 1080p softening:

![4K vs 1080p 1:1 Sharpness Comparison](output/crop_4k_vs_1080p.jpg)

### 3.3 Custom 16-Asset Hard-Sci-Fi & Organic Architecture Kit
![12 Organic Architecture Modules](output/kit_showcase.jpg)
![4 V3 Hard-Sci-Fi Vehicles & Overlook Modules](output/v3_vehicles_overlook_showcase.jpg)

---

## 4. Verification / 全量质检 (`output/motion_audit.json`)

- **Decoded frames**: `648 / 648` @ `3840×1608`, `24.000 fps`
- **Black frames**: `0`
- **Frozen windows**: `0` (`MAD` range `1.5061 – 79.8713`)
- **A/V sync**: `video_seconds = 27.0`, `audio_seconds = 27.0` (`1,296,000` samples @ `48 kHz` stereo, **`delta = 0.0 s`**)
- **Audio mastering**: `-15.0 LUFS`, `-3.057 dBTP`, `0` clips, double-zero tail

---

## 5. Directory Layout & Reproduction

```text
projects/darkforest-205-v3-astra-neon/
├── README.md
├── src/
│   ├── film_spec.py                  # Timeline & S01 contract
│   ├── s02_cinema_contract.py        # 11 PBR material slots & GLB contract
│   ├── fetch_polyhaven_s02.py        # Poly Haven CC0 4K PBR & island_tree_01 fetcher
│   ├── make_s02_textures.py          # 4K architectural curtain-wall / deck / signage generator
│   ├── build_s01_wake_room.py        # Blender Cycles S01 recovery chamber builder
│   ├── build_s02_cinema_kit.py       # 12 organic Calatrava/Zaha-Hadid Nanite GLB builder
│   ├── build_df205_v3_kit.py         # VTOL Spinner, 22m Sky Shuttle, Overlook Hub & Curved Skybridge
│   ├── make_audio_v3_27s.py          # 27.000s pure-NumPy original score (-15.0 LUFS)
│   └── compose_v3_4k_27s.py          # Zero-softening 4K BT.709 H.264 composer + 648-frame QA
├── ue5/
│   ├── build_s02_cinema_ue58.py      # 4K PBR importer, master shaders & S02 Path Tracer world
│   ├── build_df205_v3_ue58.py        # V3 4-shot (S02-S05) UE 5.8.4 Path Tracer multi-map builder
│   └── mrq_s02_cinema_executor.py    # Headless MRQ Path Tracer executor (FRAME_OPEN, 128-256 SPP)
└── output/
    ├── motion_audit.json             # Full 648-frame 4K decoded QA report
    ├── v3_s01_4k_audit.json          # 120-frame 4K S01 audit report
    ├── v3_all5_4k_vs_bible.jpg       # 5-shot Lookdev comparison
    ├── crop_4k_vs_1080p.jpg          # 1:1 4K vs 1080p sharpness proof
    ├── kit_showcase.jpg              # 12 organic hero architecture modules
    └── v3_vehicles_overlook_showcase.jpg  # V3 VTOL, Sky Shuttle & Overlook megastructures
```

### Quick Local Verification
```bash
# 1. Regenerate the 27.000s stereo PCM24 score (-15.0 LUFS)
python3 src/make_audio_v3_27s.py

# 2. Fetch CC0 4K Poly Haven textures & generate 4K architectural maps
python3 src/fetch_polyhaven_s02.py
python3 src/make_s02_textures.py

# 3. Build all 16 Blender GLBs (Blender 4.3+)
blender -b --python src/build_s02_cinema_kit.py
blender -b --python src/build_df205_v3_kit.py

# 4. Build S02-S05 in Unreal Engine 5.8.4 (DX12, r.PathTracing=True, OpenImageDenoise)
#    Run ue5/build_df205_v3_ue58.py + ue5/mrq_s02_cinema_executor.py via UnrealEditor-Cmd
# 5. Compose & run 648-frame 4K QA
python3 src/compose_v3_4k_27s.py --dry-run
```
