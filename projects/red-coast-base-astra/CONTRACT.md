# 《三体 · 红岸基地》（RED COAST BASE · 1971）Blender 4.3 Cycles Multi-Agent Contract

Workspace root: `./` (project root `projects/red-coast-base-astra/`)
Target Engine: **Blender 4.3.2 Cycles** (Apple Silicon Metal GPU, AgX color management, OpenImageDenoise).
Zero external models, textures, HDRIs, or audio files — 100% procedural Python (`bpy` + shader nodes + numpy/wave).

---

## 1. Strict Directory & File Ownership (Zero Conflict)
- **Shared (read-only for workers)**: `CONTRACT.md`, `src/world_spec.py`
- **Agent 1 (`redcoast-antenna`)**: owns `src/mod_antenna.py`
- **Agent 2 (`redcoast-base`)**: owns `src/mod_base.py`
- **Agent 3 (`redcoast-terrain`)**: owns `src/mod_terrain.py`
- **Agent 4 (`redcoast-director`)**: owns `src/build_world.py`, `src/verify_shots.py`, `src/make_audio.py`, `src/render_movie.py`

Every module (`mod_antenna.py`, `mod_base.py`, `mod_terrain.py`) MUST expose:
```python
def build() -> dict:
    """Create its own top-level Blender Collection under bpy.context.scene.collection,
    populate all geometry/materials/lights/keyframes, and return a metadata dict."""
```
And MUST be importable cleanly inside `blender -b --python ...` with `sys.path` containing `src/`.

---

## 2. World Coordinate System & Non-Overlapping Zones
- **Units**: 1 BU = 1 meter. `+Y` = North (open night sky & Milky Way backdrop), `+X` = East, `+Z` = Up.
- **Summit Plateau Datum**: Flat cleared terrace at **`Z = 0.0` (±0.005m)** spanning **`X ∈ [-26.0, +26.0], Y ∈ [-18.0, +18.0]`**.
  - EVERY structure, stair bottom, fence post, mast base, truck tire, and crate MUST rest **flush on `Z = 0.0`** (or on its parent pedestal's documented Z height) — ZERO floating, ZERO unintended clipping!
- **Timeline**: `FPS = 24`, `FRAME_START = 1`, `FRAME_END = 288` (`12.0 seconds`).

### Non-Overlapping Spatial Zones
| Zone | Owner | Exact Footprint / Center | Key Elevation / Constraints |
|---|---|---|---|
| **A. Giant Parabolic Antenna** | `mod_antenna.py` | Center `(0.0, 4.0, 0.0)`, concrete pedestal radius `8.5m` (footprint `X ∈ [-9.0, +9.0], Y ∈ [-5.5, +13.0]`) | Pedestal top `Z = 3.6m`; steel yoke up to elevation trunnion pivot **`RedCoast_DishPivot` at `(0.0, 4.0, 12.2)`**; 28m diameter dish (`R = 14.0m`); access stair lands at `(0.0, -5.2, 0.0)`; waveguide junction flange at `(-7.4, 1.5, 2.2)`. |
| **B. 1971 Command Bunker** | `mod_base.py` | `X ∈ [-24.0, -9.5], Y ∈ [-13.5, -1.5]` (center `(-16.75, -7.5, 0.0)`) | Concrete bunker height `6.8m` (parapet/vents to `9.0m`), warm-lit recessed observation windows on `+X` and `+Y` walls facing the dish, concrete entrance canopy on `+X` side, overhead waveguide bridge from `(-9.5, -1.8, 2.2)` to `(-7.4, 1.5, 2.2)`. |
| **B. Guard Watchtower** | `mod_base.py` | Center `(+16.0, -7.5, 0.0)`, base `4.4m × 4.4m` | Steel lattice tower to `Z = 14.2m`, warm-lit cab (`14.2–16.8m`), sweeping searchlight, red beacon at `Z = 19.0m`. |
| **B. Gate, Guardhouse, Truck, Floodlights** | `mod_base.py` | Gate opening `X ∈ [+4.5, +11.5], Y = -16.5`; guardhouse `(+13.8, -15.5, 0.0)`; vintage military truck `(+8.0, -10.0, 0.0)` yaw `22°`; 4 floodlight masts at `(-11.5, 11.5)`, `(+12.0, 11.0)`, `(+18.5, 2.0)`, `(-13.5, -15.0)`; perimeter fence along `Y = -16.5`, `X = ±24.5`, `Y = +16.5` (leaving road gate open). | Every base flush at `Z = 0.0`. Keep hero camera sightline corridor `(X ∈ [-18, +26], Y ∈ [-32, -16])` clear of tall obstructions! |
| **C. Terrain, Forest, Snow, Sky, Mist** | `mod_terrain.py` | Flat plateau `Z = 0.0` inside `X ∈ [-26, +26], Y ∈ [-18, +18]`; steep snow slopes outside; access road climbing from `(+8, -45, -12)` to `(+8, -16.5, 0.0)`; 3 layered mountain silhouettes at `Y = 95..520m`; 260+ instanced snow pines strictly OUTSIDE `X ∈ [-25.5, +25.5] & Y ∈ [-17.5, +17.5]` AND outside camera corridor `X ∈ [-6, +28], Y ∈ [-36, -17]`. | Also creates `World` night sky shader (stars + Milky Way + horizon mist), bounded atmospheric mist box (`density 0.0018`, `anisotropy 0.55`), and ~1,000 drifting snow particles (`frames 1..288`). |

---

## 3. Animation & Lighting Choreography Contract (Frames 1–288 @ 24fps)
- **Dish Slew (`RedCoast_DishPivot`)**:
  - Frame `1`: elevation `34°` above horizontal (aimed slightly north-east toward `+Y`, slight `+X` azimuth `12°`).
  - Frame `1..155`: smooth S-curve slew upward to `56°` elevation (aimed straight toward the Milky Way / Sun-amplification corridor).
  - Frame `155..288`: locked rock-steady on target.
- **Red Coast Microwave Beam Ignition (`mod_antenna.py`)**:
  - Frames `1..135`: dormant (beam hidden/scale 0, subtle amber standby LED glow inside feed cabin).
  - Frames `135..172`: charge-up phase — feed horn exciter ramps from warm crimson to intense amber-white (`Emission Strength 0 → 45`), pulsing concentric RF coil rings.
  - Frames `172..288`: **FULL TRANSMISSION IGNITION** — collimated layered energy beam (`260m` long along dish optical axis: blazing white-gold core + translucent crimson-cyan ionized plasma sheath + travelling shock/pulse rings + real Cycles `SPOT` / `POINT` bounce light at feed horn illuminating the 28m dish panels and snow plateau!).
- **Aviation Beacons**: rhythmic red pulse (`1.5s` cycle) on antenna mast tip and watchtower mast tip.
- **Color Palette (Cinematic Cold-vs-Warm Contrast)**:
  - Environment & moonlight: deep Greater Khingan arctic night blues (`#071428` / `#4a78b8` rim moonlight).
  - Practical base lighting: warm 1970s tungsten amber (`#ff9c3b`, 2400K–2800K) spilling from bunker control room windows, guardhouse, truck headlights, and downward floodlights onto crisp blue-white snow.
  - High-tech threat accent: stark crimson aviation beacons (`#ff1e1e`) + incandescent amber-gold / crimson-white Red Coast transmission beam!

---

## 4. Blender 4.3 API Safety Rules (MANDATORY)
- Principled BSDF input names in Blender 4.3:
  - Use `'Specular IOR Level'` (NOT `'Specular'`), `'Coat Weight'` (NOT `'Clearcoat'`), `'Emission Color'` and `'Emission Strength'`, `'Subsurface Weight'` (NOT `'Subsurface'`), `'Transmission Weight'` (NOT `'Transmission'`).
- Use `world_spec.py` helper `set_bsdf(bsdf, name, val)` so missing socket names never crash.
- Mesh creation: prefer `bmesh` + shared mesh data blocks for repeated bolts/struts/pines/snowflakes to keep `.blend` fast and compact (`< 15 MB`).
- NEVER use `bpy.ops.render.render()` inside asset modules (`mod_*.py`) — only inside `verify_shots.py` and `render_movie.py`.
- Always check `mod_*.py` compiles cleanly with Python syntax check AND runs standalone in `blender -b --factory-startup --python-expr "..."` without errors!
