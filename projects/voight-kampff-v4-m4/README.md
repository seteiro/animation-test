# Day 04 — 《银翼杀手 / 仿生人会梦见电子羊吗？：Voight-Kampff 雨夜审讯室》V4
*Blade Runner · Voight-Kampff Rain-Night Interrogation Room (2049)*

A 24-second (`576` frames @ `24 fps`, `1920×804` 2.39:1 CinemaScope) pure-code Blender Cycles photorealistic tribute to *Blade Runner* and Philip K. Dick's *Do Androids Dream of Electric Sheep?* — built inside a tight `4.5 × 4.2 × 3.0 m` weathered rain-night interrogation room with **NVIDIA `NVlabs/nanolize` (Apache-2.0)** realism modules, **Poly Haven CC0** real-scanned 2K indoor assets, a procedural Cycles AgX **RGB phosphor-triad CRT shader**, **OpenVDB** curling cigarette smoke, **MiniMax-M4 MAX** detail polish (`patch_vk_v4_m4.py`), and a pure-Python **24.000 s** noir synth & foley score.

---

## Highlights & Engineering Notes

- **Hero Voight-Kampff Empathy Machine** (`src/build_vk_room.py` + `NVlabs/nanolize` `fitout/panels.py`, `parts.py`, `wear.py`):
  - MIL-STD physical switches, knurled rotary knobs, BNC sockets with draped braided patch cable, riveted `VOIGHT-KAMPFF MK-09` metal placard, real M4 Phillips screws, and `wear.age()` machined brushed-metal micro-scratches.
  - Animated breathing dark leather accordion bellows, articulated brass/glass optical iris scanner, live 52 mm damped analog empathy needle gauge, glowing green VFD digital readout, and curved **RGB phosphor-triad CRT pupil monitor** (`src/crt_shader.py` + 48-frame PIL pupil dilation & ECG sequence).
- **104,651 Physical Raindrops on Misty Glass**:
  - Built with `wear.clear(mist=0.26)` + `wet.pane(rain_mm_h=5.5, surface="filmed", wind=(0.65, -3.6, 0.0))` looking out onto defocused multilingual neon billboards (`TYRELL CORP / レル社 NEXUS-6`, `OFF-WORLD / 殖民地麵`).
- **MiniMax-M4 MAX V4 Macro Polish (`tools/patch_vk_v4_m4.py`)**:
  - Museum-grade flat-shaded diamond-folded **silver-foil Origami Unicorn** + **companion Origami Electric Sheep** (`0.0000 mm` Z-grounding error) beside the PIL-aged multilingual `LAPD / NEXUS-6 / ELECTRIC SHEEP` dossier.
  - Macro cigarette realism: craggy grey-white burned ash cone, 2.5 mm blackened char ring, glowing ember aligned within `2.0 mm` of the 72-frame cyclic OpenVDB rising smoke plume, plus ash bed & crushed stub inside the smoked-amber glass ashtray.
  - Real transmissive alarm clock dial glass facing `CAM_S01`, hanging industrial lamp rim lowered cleanly into frame, wooden rubber stamp, bent paperclip, braided power cord, and damp window sill sheen.
- **Blender 4.3 Compatibility Fixes**:
  - Mapped `fitout/panels.py` font lookups cleanly to local system TTFs (`Arial`/`Courier New` or `DejaVu`).
  - Replaced Blender 4.5-only `CompositorNodeImageCoordinates` grain with a Blender 4.3 & 4.5 safe **CPU film compositor** (`scene.render.compositor_device = "CPU"` to prevent headless GPU black frames).
  - External OpenVDB (`smoke_0001..0072.vdb`) and CRT PNG sequence (`crt_pupil_0001..0048.png`) are retargeted cleanly at render time by `src/render_worker_vk.py`.

---

## Quick Reproduction

```bash
cd projects/voight-kampff-v4-m4

# 1. Fetch Poly Haven CC0 real-scanned assets & Apache-2.0 NVlabs/nanolize kit
python3 tools/fetch_assets.py

# 2. Generate multilingual weathered 2D PIL textures & 48-frame CRT iris sequence
python3 src/make_textures_2d.py

# 3. Bake 72-frame cyclic OpenVDB curling cigarette smoke plume
blender --background --factory-startup --python src/make_smoke_vdb.py

# 4. Assemble V1 base blend and apply V2 -> V3 -> V4 (MiniMax-M4 MAX) polish patches
blender --background --factory-startup --python src/build_vk_room.py -- --verify
blender --background --factory-startup --python tools/patch_vk_v2.py -- output/day4_voight_kampff.blend output/day4_voight_kampff_v2.blend
blender --background --factory-startup --python tools/patch_vk_v3.py -- output/day4_voight_kampff_v2.blend output/day4_voight_kampff_v3.blend
blender --background --factory-startup --python tools/patch_vk_v4_m4.py -- output/day4_voight_kampff_v3.blend output/day4_voight_kampff_v4.blend

# 5. Render 4 native 1920x804 (128 SPP) proof stills on NVIDIA GPU (OPTIX or CUDA)
blender --background --factory-startup --python src/render_worker_vk.py -- \
  --blend output/day4_voight_kampff_v4.blend \
  --out-dir output/proof_v4 \
  --assets-dir . \
  --device OPTIX --samples 128 --proof

# 6. Render full 576 frames (@ 96 SPP) + synthesize 24.000s audio master + QA audit
blender --background --factory-startup --python src/render_worker_vk.py -- \
  --blend output/day4_voight_kampff_v4.blend \
  --out-dir output/frames_v4 \
  --assets-dir . \
  --device OPTIX --samples 96 --start 1 --end 576 --step 1

python3 src/make_audio_vk_24s.py
blender --background --factory-startup --python tools/encode_frames_vse.py -- output/frames_v4 1 576 output/video_only.mp4
ffmpeg -y -i output/video_only.mp4 -i output/day4_voight_kampff_24s.wav -c:v copy -c:a aac -b:a 320k -movflags +faststart output/day4_voight_kampff_24s_final.mp4
python3 tools/qa_motion_vk.py output/day4_voight_kampff_24s_final.mp4 576
```

---

## Verification (`output/qa_report.json`)

- **Geometry & Grounding (`patch_vk_v4_m4.py`)**: 21/21 assertions PASS (`0.0000 mm` grounding error on Origami Unicorn, Origami Electric Sheep, and Rubber Stamp; `0` NaN transforms; `0` Cycles-overflow materials).
- **1:1 Proof Gate (`128 SPP`, 4 hero shots)**: `clip_pct = 0.0%` across all 4 shots (`luma_mean = 32.3–56.7`).
- **Final 24.000 s Master (`qa_motion_vk.py`)**: `576 / 576` frames, `0` black frames, `0` freeze windows (`min_mad = 1.2202`, `mean_mad = 2.2171`, `mean_luma = 45.53`).

---

## Credits & Licenses

- Realism modules (`craft.py`, `wet.py`, `sim.py`, `fitout/{panels,parts,wear}.py`): [NVlabs/nanolize](https://github.com/NVlabs/nanolize) (Apache-2.0).
- Real-scanned 2K indoor furniture, plaster/linoleum PBR textures & night HDRIs: [Poly Haven](https://polyhaven.com/) (CC0).
- CRT phosphor triad shader inspired by [Gumball2415/subpixel-display-crt](https://github.com/Gumball2415/subpixel-display-crt).
