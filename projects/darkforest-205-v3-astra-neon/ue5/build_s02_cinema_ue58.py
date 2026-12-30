"""S02 Cinema Photorealism Scene Builder for Unreal Engine 5.8.4 (Path Tracer & HWRT Lumen).

Builds an isolated cinematic level `/Game/Maps/DarkForest205_S02Cinema` and sequence
`/Game/Cinematics/SEQ_S02Cinema` matching `refs/bible/S02_ref.jpg` 1:1 with real 4K scanned
Poly Haven PBR textures, PIL 2D architectural textures, and the V3 transit kit.

Usage:
  Inside UE 5.8.4 Editor:
    UnrealEditor-Cmd.exe DarkForest205.uproject -ExecutePythonScript=...\build_s02_cinema_ue58.py ...
  Local dry-run validation (no unreal module required):
    python3 s02_cinema/ue5/build_s02_cinema_ue58.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import struct
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import unreal as u
    IN_UNREAL = True
except ImportError:
    u = None  # type: ignore[assignment]
    IN_UNREAL = False


def _locate_contract():
    here = Path(__file__).resolve().parent
    candidates = [
        here.parent,  # .../s02_cinema
        here,
    ]
    if IN_UNREAL:
        proj_root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
        candidates.extend([
            proj_root / "Tools" / "s02_cinema",
            proj_root / "Tools",
            proj_root / "Content" / "Python",
        ])
    for cand in candidates:
        if (cand / "s02_cinema_contract.py").is_file():
            if str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
            break
    import s02_cinema_contract as contract
    return contract


CONTRACT = _locate_contract()

# Isolated UE content paths (never touches legacy /Game/Maps/DarkForest205)
MAP_PATH = "/Game/Maps/DarkForest205_S02Cinema"
SEQ_PATH = "/Game/Cinematics/SEQ_S02Cinema"
BASE_CONTENT = "/Game/S02Cinema"
TEX_FOLDER = f"{BASE_CONTENT}/Textures"
MAT_FOLDER = f"{BASE_CONTENT}/Materials"
MESH_FOLDER = f"{BASE_CONTENT}/Meshes"
MRQ_FOLDER = f"{BASE_CONTENT}/MRQ"
ACTOR_TAG = "S02CINEMA"

RES_X = CONTRACT.RES_X
RES_Y = CONTRACT.RES_Y
FPS = 24
SENSOR_WIDTH_MM = 36.0
SENSOR_HEIGHT_MM = round(SENSOR_WIDTH_MM * RES_Y / RES_X, 3)  # 15.075 mm (2.39:1)

TRANSLUCENT_SLOTS = {"MI_ArchGlass_Clear"}
FOLIAGE_SLOTS = {"MI_Foliage_Leaf"}

# Sun angle matched to refs/bible/S02_ref.jpg:
# DirectionalLight shines along local +X. Pitch=-32, Yaw=+146 puts sun ahead-left (+X,-Y,+Z)
# streaming cleanly down the open sunlit central canyon (clear of the left megatower) and
# slashing dramatic diagonal sunlight/shadow strips across the skyway deck & left sky-garden!
SUN_PITCH = -32.0
SUN_YAW = 146.0

# Camera framing matched 1:1 to refs/bible/S02_ref.jpg:
# Standing just above the outer left curb/parapet of the foreground skyway (deck center Y=0, width [-3.5,+3.5], Z=220m),
# looking slightly down onto the sunlit parapet top, chrome handrail, clear glass balustrade & wet deck,
# sweeping from lower-right cleanly to horizon center (~55%, 43%).
CAM_LOC_M = (4.0, -3.20, 222.42)
CAM_ROT_DEG = (-3.4, -4.6, 0.0)  # pitch, yaw, roll
CAM_LENS_MM = 24.0
CAM_FSTOP = 16.0
CAM_FOCUS_M = 35.0


def require(cond: Any, msg: str) -> Any:
    if not cond:
        raise RuntimeError(msg)
    return cond


def log_info(msg: str) -> None:
    if IN_UNREAL:
        u.log(f"[S02Cinema] {msg}")
    else:
        print(f"[S02Cinema] {msg}")


def log_warn(msg: str) -> None:
    if IN_UNREAL:
        u.log_warning(f"[S02Cinema] {msg}")
    else:
        print(f"[S02Cinema][WARN] {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Asset & Texture Discovery (works both locally on Mac and remotely on Win UE)
# ---------------------------------------------------------------------------
def resolve_assets_root(cli_assets_dir: Optional[str] = None) -> Path:
    if cli_assets_dir:
        return Path(cli_assets_dir).resolve()
    env_dir = os.environ.get("S02_ASSETS_DIR")
    if env_dir:
        return Path(env_dir).resolve()
    if IN_UNREAL:
        proj_root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
        cand = proj_root / "Assets" / "s02_cinema"
        if cand.exists():
            return cand
    return CONTRACT.CINEMA_DIR / "assets"


def classify_texture_usage(path: Path) -> Tuple[str, bool, bool]:
    """Return (compression_key, srgb, flip_green_channel) for a texture file."""
    low = path.name.lower()
    if any(tok in low for tok in ("_nor_gl", "_nor_dx", "_normal", "_nrm", "_nor.")):
        return ("normal", False, ("_nor_gl" in low))
    if any(tok in low for tok in ("_diff", "_albedo", "_col", "_emissive", "_emis")):
        return ("color", True, False)
    if any(tok in low for tok in ("_rough", "_arm", "_disp", "_mask", "_metallic", "_metalness", "_ao", "_opacity", "_alpha", "_height")):
        return ("mask", False, False)
    return ("color", True, False)


def discover_textures(assets_root: Path) -> Dict[str, Path]:
    """Discover 4K/2K scanned Poly Haven maps and PIL 2D architectural maps.

    Returns a normalized semantic map:
      - '<role>_diff' / '<role>_nor' / '<role>_rough' / '<role>_disp' for Poly Haven roles
      - 'leaf_diff' / 'leaf_nor' / 'leaf_arm' / 'branch_diff' from Poly Haven tree model
      - 'curtain_diff' / 'curtain_emissive' / 'curtain_rough' / 'curtain_nor' from textures_2d
      - 'signage_diff' / 'signage_rough' / 'signage_nor' from textures_2d
      - 'deck_diff' / 'deck_rough' / 'deck_nor' from textures_2d (optional override)
    """
    found: Dict[str, Path] = {}
    ph_root = assets_root / "polyhaven"
    ph_tex_root = ph_root / "textures"

    # 1. Poly Haven textures via contract mapping + optional manifest
    role_to_id = dict(CONTRACT.POLYHAVEN_TEXTURES)
    role_to_id.setdefault("bark", "bark_brown_02")

    ph_manifest = ph_root / "polyhaven_manifest.json"
    if ph_manifest.is_file():
        try:
            doc = json.loads(ph_manifest.read_text(encoding="utf-8"))
            for role, info in doc.get("textures", {}).items():
                aid = info.get("asset_id")
                if aid:
                    role_to_id[role] = aid
        except Exception as exc:
            log_warn(f"Could not parse polyhaven_manifest.json: {exc}")

    for role, asset_id in role_to_id.items():
        tex_dir = ph_tex_root / asset_id
        if not tex_dir.is_dir():
            continue
        for map_key, patterns in (
            ("diff", ("*diff*", "*albedo*", "*col*")),
            ("nor", ("*nor_gl*", "*nor_dx*", "*normal*")),
            ("rough", ("*rough*", "*arm*")),
            ("disp", ("*disp*", "*height*")),
        ):
            for pat in patterns:
                matches = sorted(
                    p for p in tex_dir.glob(pat)
                    if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".tga", ".exr")
                )
                if matches:
                    found[f"{role}_{map_key}"] = matches[0]
                    break

    # 2. Poly Haven foliage textures (e.g. island_tree_01)
    models_root = ph_root / "models"
    if models_root.is_dir():
        for p in sorted(models_root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in (".jpg", ".jpeg", ".png", ".tga"):
                continue
            low = p.name.lower()
            if "leaves" in low or "leaf" in low:
                if "diff" in low or "albedo" in low:
                    found.setdefault("leaf_diff", p)
                elif "nor" in low:
                    found.setdefault("leaf_nor", p)
                elif "arm" in low or "rough" in low:
                    found.setdefault("leaf_rough", p)
            elif "branch" in low or "bark" in low or "trunk" in low:
                if "diff" in low:
                    found.setdefault("tree_bark_diff", p)
                elif "nor" in low:
                    found.setdefault("tree_bark_nor", p)

    # 3. Custom PIL 2D architectural textures (textures_2d/)
    t2d_root = assets_root / "textures_2d"
    if t2d_root.is_dir():
        for p in sorted(t2d_root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".tga"):
                continue
            low = p.stem.lower()
            if any(k in low for k in ("curtain", "facade", "tower_window", "window")):
                if any(k in low for k in ("emis", "glow", "lit")):
                    found["curtain_emissive"] = p
                elif any(k in low for k in ("rough", "mask", "metal")):
                    found["curtain_rough"] = p
                elif any(k in low for k in ("nor", "bump")):
                    found["curtain_nor"] = p
                else:
                    found["curtain_diff"] = p
            elif any(k in low for k in ("sign", "plaque", "decal", "label")):
                if any(k in low for k in ("rough", "mask")):
                    found["signage_rough"] = p
                elif any(k in low for k in ("nor", "bump")):
                    found["signage_nor"] = p
                else:
                    found["signage_diff"] = p
            elif any(k in low for k in ("deck", "paving", "grate", "walkway")):
                if any(k in low for k in ("rough", "mask", "wet")):
                    found["deck_rough"] = p
                elif any(k in low for k in ("nor", "bump")):
                    found["deck_nor"] = p
                else:
                    found["deck_diff"] = p
            elif any(k in low for k in ("leaf", "foliage")):
                if any(k in low for k in ("alpha", "mask", "opac")):
                    found["leaf_mask"] = p
                elif any(k in low for k in ("nor", "bump")):
                    found["leaf_nor"] = p
                elif any(k in low for k in ("rough",)):
                    found["leaf_rough"] = p
                else:
                    found["leaf_diff"] = p

    return found


def discover_glbs(assets_root: Path) -> Dict[str, Path]:
    """Locate the 12 contract GLBs in `assets/glb/` (or kit_manifest.json)."""
    glb_dir = assets_root / "glb"
    manifest_path = assets_root / "kit_manifest.json"
    manifest_map: Dict[str, Path] = {}
    if manifest_path.is_file():
        try:
            doc = json.loads(manifest_path.read_text(encoding="utf-8"))
            entries = doc.get("assets", doc) if isinstance(doc, dict) else {}
            if isinstance(entries, dict):
                for k, v in entries.items():
                    rel = v.get("path", k) if isinstance(v, dict) else str(v)
                    p = Path(rel)
                    if not p.is_file():
                        p = glb_dir / Path(rel).name
                    if p.is_file():
                        manifest_map[Path(rel).name] = p
            elif isinstance(entries, list):
                for item in entries:
                    if isinstance(item, dict) and item.get("name"):
                        p = glb_dir / Path(item["name"]).name
                        if p.is_file():
                            manifest_map[p.name] = p
        except Exception as exc:
            log_warn(f"Could not parse kit_manifest.json: {exc}")

    result: Dict[str, Path] = {}
    for spec_item in CONTRACT.ASSET_SPECS:
        fname = spec_item["name"]
        cand = manifest_map.get(fname) or (glb_dir / fname)
        if cand.is_file():
            result[fname] = cand
    return result


# ---------------------------------------------------------------------------
# Material Slot Blueprints (11 MAT_SLOTS -> 5 Master Materials + 11 MIs)
# ---------------------------------------------------------------------------
MATERIAL_SPECS: Dict[str, Dict[str, Any]] = {
    "MI_BrushedTitanium_Light": {
        "master": "MM_S02_ArchPBR",
        "textures": {"BaseColorTex": "titanium_diff", "NormalTex": "titanium_nor", "RoughnessTex": "titanium_rough"},
        "scalars": {
            "UVTiling": 2.4, "AlbedoBrightness": 1.38, "Metallic": 0.88,
            "RoughnessMin": 0.16, "RoughnessMax": 0.34, "NormalStrength": 0.45,
            "MacroVariationStrength": 0.14, "GrimeStrength": 0.06, "Specular": 0.70,
        },
        "vectors": {"AlbedoTint": (0.88, 0.91, 0.95, 1.0)},
    },
    "MI_BrushedTitanium_Dark": {
        "master": "MM_S02_ArchPBR",
        "textures": {"BaseColorTex": "metal_dark_diff", "NormalTex": "metal_dark_nor", "RoughnessTex": "metal_dark_rough"},
        "scalars": {
            "UVTiling": 2.0, "AlbedoBrightness": 0.65, "Metallic": 0.82,
            "RoughnessMin": 0.24, "RoughnessMax": 0.46, "NormalStrength": 0.38,
            "MacroVariationStrength": 0.12, "GrimeStrength": 0.10, "Specular": 0.60,
        },
        "vectors": {"AlbedoTint": (0.20, 0.24, 0.30, 1.0)},
    },
    "MI_ChromeHandrail": {
        "master": "MM_S02_ArchPBR",
        "textures": {"BaseColorTex": "titanium_diff", "NormalTex": "titanium_nor", "RoughnessTex": "titanium_rough"},
        "scalars": {
            "UVTiling": 4.0, "AlbedoBrightness": 1.45, "Metallic": 0.99,
            "RoughnessMin": 0.03, "RoughnessMax": 0.12, "NormalStrength": 0.08,
            "MacroVariationStrength": 0.04, "GrimeStrength": 0.02, "Specular": 0.92,
        },
        "vectors": {"AlbedoTint": (0.96, 0.98, 1.00, 1.0)},
    },
    "MI_WetDeckPaving": {
        "master": "MM_S02_ArchPBR",
        "textures": {
            "BaseColorTex": ("deck_diff", "paving_diff"),
            "NormalTex": ("deck_nor", "paving_nor"),
            "RoughnessTex": ("deck_rough", "paving_rough"),
        },
        "scalars": {
            # deck_panel_diff.png has 8x4 panels per tile; UV span is [20, 1.77] on 40m deck -> 0.25 gives 1m x 2m real panels
            "UVTiling": 0.25, "AlbedoBrightness": 1.39, "Metallic": 0.38,
            "RoughnessMin": 0.05, "RoughnessMax": 0.42, "NormalStrength": 0.95,
            "MacroVariationStrength": 0.16, "GrimeStrength": 0.10, "Specular": 0.86,
        },
        "vectors": {"AlbedoTint": (0.82, 0.86, 0.92, 1.0)},
    },
    "MI_Concrete_Weathered": {
        "master": "MM_S02_ArchPBR",
        "textures": {"BaseColorTex": "concrete_diff", "NormalTex": "concrete_nor", "RoughnessTex": "concrete_rough"},
        "scalars": {
            "UVTiling": 1.5, "AlbedoBrightness": 1.08, "Metallic": 0.02,
            "RoughnessMin": 0.54, "RoughnessMax": 0.86, "NormalStrength": 0.80,
            "MacroVariationStrength": 0.15, "GrimeStrength": 0.18, "Specular": 0.45,
        },
        "vectors": {"AlbedoTint": (0.72, 0.75, 0.78, 1.0)},
    },
    "MI_Signage_Metal": {
        "master": "MM_S02_ArchPBR",
        "textures": {
            "BaseColorTex": ("signage_diff", "titanium_diff"),
            "NormalTex": ("signage_nor", "titanium_nor"),
            "RoughnessTex": ("signage_rough", "titanium_rough"),
        },
        "scalars": {
            "UVTiling": 1.0, "AlbedoBrightness": 1.20, "Metallic": 0.45,
            "RoughnessMin": 0.18, "RoughnessMax": 0.36, "NormalStrength": 0.30,
            "MacroVariationStrength": 0.02, "GrimeStrength": 0.01, "Specular": 0.65,
        },
        "vectors": {"AlbedoTint": (1.0, 1.0, 1.0, 1.0)},
    },
    "MI_Bark_Tree": {
        "master": "MM_S02_ArchPBR",
        "textures": {
            "BaseColorTex": ("bark_diff", "tree_bark_diff"),
            "NormalTex": ("bark_nor", "tree_bark_nor"),
            "RoughnessTex": "bark_rough",
        },
        "scalars": {
            "UVTiling": 1.5, "AlbedoBrightness": 0.85, "Metallic": 0.0,
            "RoughnessMin": 0.74, "RoughnessMax": 0.95, "NormalStrength": 0.95,
            "MacroVariationStrength": 0.10, "GrimeStrength": 0.12, "Specular": 0.35,
        },
        "vectors": {"AlbedoTint": (0.72, 0.66, 0.60, 1.0)},
    },
    "MI_ArchGlass_Clear": {
        "master": "MM_S02_ArchGlass",
        "textures": {"NormalTex": "titanium_nor"},
        "scalars": {
            "UVTiling": 0.35, "Roughness": 0.012, "Specular": 1.0,
            "OpacityCenter": 0.038, "OpacityEdge": 0.68, "FresnelExp": 4.2,
            "RefractionIOR": 1.52, "NormalStrength": 0.01,
        },
        # Very dark absorption tint eliminates milky frosted scatter in Path Tracer while keeping razor-sharp sky/sun Fresnel reflections
        "vectors": {"GlassTint": (0.045, 0.12, 0.18, 1.0)},
    },
    "MI_CurtainWall_Tower": {
        "master": "MM_S02_CurtainWall",
        "textures": {
            "FacadeDiffTex": ("curtain_diff", "titanium_diff"),
            "FacadeEmissiveTex": "curtain_emissive",
            "FacadeNormalTex": ("curtain_nor", "titanium_nor"),
        },
        "scalars": {
            # Cylindrical UV0 repeats every 48m x 64m, with 32 bays and 16 floors.
            "UVScaleU": 1.0, "UVScaleV": 1.0, "Metallic": 0.56,
            "RoughnessMin": 0.03, "RoughnessMax": 0.22,
            "EmissiveIntensity": 0.95, "NormalStrength": 0.50, "Specular": 1.0,
        },
        "vectors": {
            "GlassTint": (0.92, 0.96, 1.00, 1.0),
            "EmissiveTint": (1.0, 0.76, 0.44, 1.0),
        },
    },
    "MI_Transit_Cyan": {
        "master": "MM_S02_WarmEmissive",
        "scalars": {"EmissiveMin": 1.9, "EmissiveMax": 2.3, "Roughness": .23},
        "vectors": {"EmissiveColor": (.06, .59, 1., 1.)},
    },
    "MI_WarmInterior_Emissive": {
        "master": "MM_S02_WarmEmissive",
        "textures": {},
        # Subtle realistic daytime architectural interior warmth (eliminates blown-out neon white biodome rings)
        "scalars": {"EmissiveMin": 0.32, "EmissiveMax": 0.78, "Roughness": 0.28},
        "vectors": {"EmissiveColor": (1.0, 0.72, 0.40, 1.0)},
    },
    "MI_Foliage_Leaf": {
        "master": "MM_S02_FoliageLeaf",
        "textures": {
            "LeafDiffTex": "leaf_diff",
            "LeafNormalTex": "leaf_nor",
            "LeafRoughTex": "leaf_rough",
        },
        "scalars": {
            "UVTiling": 1.0, "RoughnessMin": 0.40, "RoughnessMax": 0.68,
            "NormalStrength": 0.65, "SubsurfaceStrength": 0.34, "Specular": 0.42,
        },
        "vectors": {
            "LeafTint": (0.48, 0.62, 0.42, 1.0),
            "SubsurfaceTint": (0.34, 0.58, 0.22, 1.0),
        },
    },
}


# ---------------------------------------------------------------------------
# Deterministic 1:1 S02 Cinema Scene Layout (matches refs/bible/S02_ref.jpg)
# ---------------------------------------------------------------------------
def build_s02_layout(seed: int = 2205) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Return list of actor placement records (all coordinates in Z-up meters).

    UE left-handed coordinates: +X forward into canyon, +Y right, +Z up.
    Camera at (4.2, -4.05, 222.15) looking roughly +X (yaw=-3.2, pitch=-4.4).
    """
    rng = random.Random(seed)
    placements: List[Dict[str, Any]] = []

    def add(
        mesh: str,
        label: str,
        pos: Tuple[float, float, float],
        rot: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        scale: Tuple[float, float, float] = (1.0, 1.0, 1.0),
        layer: str = "midground",
    ) -> None:
        placements.append({
            "mesh": mesh,
            "label": label,
            "pos_m": [round(pos[0], 3), round(pos[1], 3), round(pos[2], 3)],
            "rot_deg": [round(rot[0], 2), round(rot[1], 2), round(rot[2], 2)],
            "scale": [round(scale[0], 3), round(scale[1], 3), round(scale[2], 3)],
            "layer": layer,
        })

    # 1. RIGHT FOREGROUND: Ultra-detailed Hero Skyway (0..144m along +X, Y=0, Z=220m)
    # Also one segment behind camera (-40m) so rear reflections on chrome/glass are accurate.
    for idx, x_m in enumerate((-40.0, 0.0, 40.0, 80.0)):
        add("SM_HeroSkywayDeckV2", f"HeroSkyway_Seg{idx:02d}", (x_m, 0.0, 220.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), "foreground")
    add("SM_HeroSkywayTipV2", "HeroSkyway_Tip", (120.0, 0.0, 220.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), "foreground")

    # 2. LEFT FOREGROUND: Colossal Curved Glass Curtain-Wall Megatower (hugs frame left 0..11%, exact S02_ref proportion!)
    add("SM_HeroGlassMegatowerLeft", "HeroMegatower_Left", (67.0, -77.0, 208.0), (0.0, 22.0, 0.0), (1.02, 1.02, 1.0), "foreground")
    # Upper-left structural cantilevered arm emerging behind megatower (matches S02_ref upper-left beam)
    add("SM_HeroFlaredBranchJunction", "LeftUpper_Arm", (68.0, -78.0, 255.0), (0.0, 20.0, 0.0), (0.85, 0.85, 0.85), "foreground")

    # 3. LEFT MIDGROUND: Sweeping Tapered Organic Cantilevered Sky-Garden Promenade + Real Poly Haven Trees
    garden_origin = (24.0, -56.0, 213.5)
    garden_yaw = 18.0
    add("SM_HeroGardenCantileverLeft", "HeroGarden_CantileverLeft", garden_origin, (0.0, garden_yaw, 0.0), (1.02, 1.0, 1.0), "foreground")
    gy_rad = math.radians(garden_yaw)
    # Populate 16 varied botanical trees/shrubs along the sky-garden promenade planters
    for i in range(16):
        dist = 12.0 + i * 3.85 + rng.uniform(-0.7, 0.7)
        lat = rng.choice((-2.5, 2.2)) + rng.uniform(-0.65, 0.65)
        tx = garden_origin[0] + dist * math.cos(gy_rad) - lat * math.sin(gy_rad)
        ty = garden_origin[1] + dist * math.sin(gy_rad) + lat * math.cos(gy_rad)
        tz = garden_origin[2] + 0.12
        sc = rng.uniform(0.28, 0.55) if i < 12 else rng.uniform(0.24, 0.46)
        add(
            "SM_HeroFoliageTree",
            f"GardenTree_{i:02d}",
            (tx, ty, tz),
            (rng.uniform(-3.0, 3.0), rng.uniform(0.0, 360.0), rng.uniform(-3.0, 3.0)),
            (sc, sc * rng.uniform(0.9, 1.12), sc * rng.uniform(0.82, 1.10)),
            "foreground",
        )

    # 4. TOP-RIGHT FOREGROUND FRAMING FOLIAGE (silhouetted dark botanical branch canopy hugging top-right 88..100%)
    add("SM_HeroFoliageTree", "FramingCanopy_TopRight_A", (22.0, 9.95, 221.85), (5.0, -135.0, -6.0), (1.17, 1.17, 0.73), "foreground")
    add("SM_HeroFoliageTree", "FramingCanopy_TopRight_B", (26.5, 12.9, 222.4), (3.0, -90.0, -4.0), (1.35, 1.32, 0.82), "foreground")

    # 5. MIDGROUND HERO TRUNKS, FLARED BRANCHES & SCULPTED BIODOMES (Zero UFO Repetition!)
    def add_trunk_column(
        mesh: str,
        label_prefix: str,
        x: float,
        y: float,
        z_start: float = -240.0,
        segments: int = 8,
        width_scale: float = 1.0,
        yaw: float = 0.0,
        layer: str = "midground",
    ) -> None:
        # Each trunk segment is 120m tall (Z in [0, 120]). Stack seamlessly deep into canyon and up into sky!
        for seg in range(segments):
            add(
                mesh,
                f"{label_prefix}_S{seg:02d}",
                (x, y, z_start + seg * 119.5),
                (0.0, yaw, 0.0),
                (width_scale, width_scale, 1.005),
                layer,
            )

    # 5a0. Iconic Upper-Left Fluted Trunk with High Sweeping Branch Arms (matches S02_ref x=17..25%)
    add_trunk_column("SM_HeroFlutedTrunkA", "HeroTrunk_UpperLeft", 112.0, -58.0, -240.0, 8, 0.62, 26.0, "midground")
    add("SM_HeroFlaredBranchJunction", "UpperLeft_BranchCrown", (112.0, -58.0, 247.0), (0.0, 66.0, 0.0), (0.74, 0.74, 0.85), "midground")
    add("SM_HeroFlaredBranchJunction", "UpperLeft_BranchMid", (112.0, -58.0, 223.0), (0.0, -90.0, 0.0), (0.64, 0.64, 0.81), "midground")

    # 5a. Center-Left Hero Trunk + Delicate Calyx Bio-Dome + Deep Suspended Teardrop (matches S02_ref x=30..42%)
    add_trunk_column("SM_HeroFlutedTrunkA", "HeroTrunk_MidLeft", 168.0, -56.0, -240.0, 8, 1.05, 12.0, "midground")
    add("SM_HeroFlaredBranchJunction", "MidLeft_BranchHigh", (168.0, -56.0, 268.0), (0.0, -10.0, 0.0), (1.10, 1.10, 1.04), "midground")
    add("SM_HeroFlaredBranchJunction", "MidLeft_BranchCalyx", (168.0, -56.0, 224.0), (0.0, 65.0, 0.0), (1.05, 1.05, 1.02), "midground")
    add("SM_HeroFlaredBranchJunction", "MidLeft_BranchLow", (168.0, -56.0, 190.0), (0.0, 32.0, 0.0), (0.90, 0.90, 0.90), "midground")
    add("SM_HeroBiodomeCalyxA", "HeroBiodome_CalyxLeft", (140.0, -43.0, 235.0), (0.0, -24.0, 0.0), (0.68, 0.68, 0.73), "midground")
    add("SM_HeroBiodomeTeardropB", "HeroBiodome_TeardropLeftDeep", (158.0, -40.0, 198.0), (0.0, 18.0, 0.0), (0.70, 0.70, 0.74), "midground")
    # Subtle botanical foliage tucked onto the calyx terrace
    for k, (fx, fy, fz, fsc) in enumerate([
        (143.0, -44.0, 231.5, 0.52),
        (151.0, -38.5, 231.0, 0.46),
        (147.0, -36.0, 230.5, 0.42),
    ]):
        add("SM_HeroFoliageTree", f"CalyxLeft_Tree_{k}", (fx, fy, fz), (0.0, k * 115.0, 0.0), (fsc, fsc, fsc), "midground")

    # 5b. Right Midground Hero Trunk + Sleek Glass Bio-Dome Cluster (elegantly behind foreground glass railing)
    add_trunk_column("SM_HeroFlutedTrunkA", "HeroTrunk_MidRight", 172.0, 76.0, -240.0, 8, 1.18, 152.0, "midground")
    add("SM_HeroFlaredBranchJunction", "MidRight_BranchMain", (172.0, 76.0, 236.0), (0.0, 238.0, 0.0), (1.12, 1.12, 1.05), "midground")
    add("SM_HeroBiodomeCalyxA", "HeroBiodome_CalyxRight", (152.0, 52.0, 224.0), (0.0, 146.0, 0.0), (0.64, 0.64, 0.64), "midground")
    add("SM_HeroBiodomeTerraceC", "HeroBiodome_TerraceRight", (194.0, 62.0, 206.0), (0.0, 198.0, 0.0), (0.85, 0.85, 0.85), "midground")
    add("SM_HeroFoliageTree", "MidRight_CanopyA", (154.0, 56.0, 231.0), (0.0, 44.0, 0.0), (0.72, 0.72, 0.68), "midground")

    # 5c. Secondary Midground Left-Far & Right-Far Trunks with Varied Pods
    add_trunk_column("SM_HeroFlutedTrunkB", "HeroTrunk_MidLeftFar", 215.0, -82.0, -240.0, 8, 1.05, 72.0, "midground")
    add("SM_HeroFlaredBranchJunction", "MidLeftFar_Branch", (215.0, -82.0, 222.0), (0.0, 28.0, 0.0), (1.00, 1.00, 1.00), "midground")
    add("SM_HeroBiodomeTerraceC", "HeroBiodome_TerraceLeftFar", (220.0, -60.0, 216.0), (0.0, 22.0, 0.0), (0.88, 0.88, 0.88), "midground")

    add_trunk_column("SM_HeroFlutedTrunkA", "HeroTrunk_MidRightFar", 242.0, 72.0, -240.0, 8, 1.24, 210.0, "midground")
    add("SM_HeroFlaredBranchJunction", "MidRightFar_Branch", (242.0, 72.0, 212.0), (0.0, 192.0, 0.0), (1.12, 1.12, 1.04), "midground")
    add("SM_HeroBiodomeTeardropB", "HeroBiodome_TeardropRightFar", (226.0, 48.0, 206.0), (0.0, 165.0, 0.0), (0.88, 0.88, 0.92), "midground")

    # 6. FAR BACKGROUND CATHEDRAL OF MEGA-TRUNKS (flanking open sunlit central canyon corridor!)
    # Central sunlit canyon corridor kept open at Y in [-32, +26] so silver-white sunlit aerial mist & clouds glow through!
    bg_trunks = [
        # Left bank receding cathedral
        ("SM_HeroFlutedTrunkA", 255.0, -102.0, 1.15),
        ("SM_HeroFlutedTrunkB", 278.0, -56.0, 0.92),
        ("SM_HeroFlutedTrunkA", 318.0, -124.0, 1.28),
        ("SM_HeroFlutedTrunkB", 352.0, -64.0, 1.04),
        ("SM_HeroFlutedTrunkA", 408.0, -145.0, 1.38),
        ("SM_HeroFlutedTrunkB", 448.0, -76.0, 0.98),
        ("SM_HeroFlutedTrunkA", 515.0, -110.0, 1.32),
        ("SM_HeroFlutedTrunkB", 575.0, -82.0, 1.08),
        ("SM_HeroFlutedTrunkA", 660.0, -152.0, 1.45),
        ("SM_HeroFlutedTrunkB", 730.0, -157.0, 1.18),
        ("SM_HeroFlutedTrunkA", 825.0, -120.0, 1.50),
        ("SM_HeroFlutedTrunkB", 890.0, -135.0, 1.16),
        # Right bank receding cathedral
        ("SM_HeroFlutedTrunkB", 268.0, 114.0, 1.02),
        ("SM_HeroFlutedTrunkA", 308.0, 62.0, 1.26),
        ("SM_HeroFlutedTrunkB", 358.0, 132.0, 1.14),
        ("SM_HeroFlutedTrunkA", 405.0, 74.0, 1.36),
        ("SM_HeroFlutedTrunkB", 468.0, 48.0, 0.96),
        ("SM_HeroFlutedTrunkA", 532.0, 134.0, 1.44),
        ("SM_HeroFlutedTrunkB", 596.0, 82.0, 1.08),
        ("SM_HeroFlutedTrunkA", 678.0, 118.0, 1.50),
        ("SM_HeroFlutedTrunkB", 756.0, 52.0, 1.18),
        ("SM_HeroFlutedTrunkA", 845.0, 138.0, 1.56),
        ("SM_HeroFlutedTrunkB", 910.0, 68.0, 1.22),
        # Far deep horizon silhouette pillars (dissolving gently into luminous white-blue mist)
        ("SM_HeroFlutedTrunkB", 860.0, -2.0, 1.10),
        ("SM_HeroFlutedTrunkA", 940.0, 30.0, 1.28),
    ]
    pod_cycle = ("SM_HeroBiodomeTerraceC", "SM_HeroBiodomeTeardropB", "SM_HeroBiodomeCalyxA")
    for idx, (tmesh, tx, ty, tw) in enumerate(bg_trunks):
        tyaw = rng.uniform(0.0, 360.0)
        add_trunk_column(tmesh, f"BGTrunk_{idx:02d}", tx, ty, -260.0, 9, tw, tyaw, "background")
        # Add organic asymmetric branch collars + varied biodome silhouettes on selected mid-far trunks
        if tx < 620.0 and idx % 2 == 0:
            byaw = (25.0 + rng.uniform(-30.0, 30.0)) if ty < 0 else (165.0 + rng.uniform(-30.0, 30.0))
            bz = rng.uniform(175.0, 260.0)
            add("SM_HeroFlaredBranchJunction", f"BGBranch_{idx:02d}", (tx, ty, bz), (0.0, byaw, 0.0), (tw * 0.90, tw * 0.90, 0.90), "background")
            pod_mesh = pod_cycle[idx % len(pod_cycle)]
            pdist = rng.uniform(20.0, 30.0)
            px = tx + pdist * math.cos(math.radians(byaw))
            py = ty + pdist * math.sin(math.radians(byaw))
            psc = rng.uniform(0.70, 0.95)
            add(pod_mesh, f"BGBiodome_{idx:02d}", (px, py, bz - 6.0), (0.0, byaw + rng.uniform(-25.0, 25.0), 0.0), (psc, psc, psc), "background")

    # 7. Crossing lanes below the bridge. The open saloon sides face the lens.
    for idx,(mesh,origin,travel) in enumerate(LANES):
        add(mesh, f"Transit_{idx:02d}", origin, heading(travel), layer="traffic")

    for i in range(24):
        depth = rng.uniform(420,1450)
        side = rng.choice((-1,1))
        add_trunk_column("SM_HeroFlutedTrunkB", f"LowerCity_{i}", depth,
                         depth*(side*rng.uniform(.075,.53)-.08), -490, 5, rng.uniform(1.2,3.8),
                         rng.uniform(0,360),"background")
    counts: Dict[str, int] = {}
    for p in placements:
        counts[p["mesh"]] = counts.get(p["mesh"], 0) + 1
    return placements, counts


# ---------------------------------------------------------------------------
# Unreal Engine 5.8.4 Implementation
# ---------------------------------------------------------------------------
def _edit(obj: Any, **props: Any) -> Any:
    for k, v in props.items():
        obj.set_editor_property(k, v)
    return obj


def _try_edit(obj: Any, **props: Any) -> Any:
    for k, v in props.items():
        try:
            obj.set_editor_property(k, v)
        except Exception as exc:
            log_warn(f"Property {k} skipped on {obj.get_name()}: {exc}")
    return obj


def _ensure_asset(path: str, cls: Any, factory: Any = None) -> Any:
    lib = u.EditorAssetLibrary
    tools = u.AssetToolsHelpers.get_asset_tools()
    folder, name = path.rsplit("/", 1)
    if not lib.does_directory_exist(folder):
        lib.make_directory(folder)
    obj = lib.load_asset(path) if lib.does_asset_exist(path) else tools.create_asset(name, folder, cls, factory)
    require(isinstance(obj, cls), f"Failed to create/load {path} as {cls}")
    obj.modify()
    return obj


def _save(obj: Any) -> Any:
    require(u.EditorAssetLibrary.save_loaded_asset(obj, False), f"Save failed: {obj.get_path_name()}")
    return obj


def _safe_ue_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


def import_textures_ue(tex_map: Dict[str, Path]) -> Dict[str, Any]:
    """Batch-import discovered 4K/2K PBR & PIL 2D textures with exact UE5 color-space/compression."""
    lib = u.EditorAssetLibrary
    tools = u.AssetToolsHelpers.get_asset_tools()
    if not lib.does_directory_exist(TEX_FOLDER):
        lib.make_directory(TEX_FOLDER)

    imported: Dict[str, Any] = {}
    import hashlib
    for sem_key, src_path in sorted(tex_map.items()):
        ue_name = "T_S02_" + _safe_ue_name(sem_key)
        dest_asset = f"{TEX_FOLDER}/{ue_name}"
        digest = hashlib.sha256(src_path.read_bytes()).hexdigest()
        if lib.does_asset_exist(dest_asset):
            existing = lib.load_asset(dest_asset)
            if lib.get_metadata_tag(existing, "S02SourceHash") == digest:
                imported[sem_key] = existing
                continue
        task = _edit(
            u.AssetImportTask(),
            filename=str(src_path),
            destination_path=TEX_FOLDER,
            destination_name=ue_name,
            automated=True,
            save=False,
            replace_existing=True,
        )
        tools.import_asset_tasks([task])
        objs = task.get_objects() if hasattr(task, "get_objects") else [
            lib.load_asset(p) for p in task.get_editor_property("imported_object_paths")
        ]
        textures = [o for o in objs if isinstance(o, u.Texture2D)]
        if not textures and lib.does_asset_exist(dest_asset):
            textures = [lib.load_asset(dest_asset)]
        if not textures:
            log_warn(f"Texture import yielded no Texture2D for {sem_key} ({src_path})")
            continue
        tex = textures[0]
        if tex.get_path_name().split(".")[0] != dest_asset:
            if lib.does_asset_exist(dest_asset):
                lib.delete_asset(dest_asset)
            lib.rename_loaded_asset(tex, dest_asset)

        usage, srgb, flip_g = classify_texture_usage(src_path)
        tex.modify()
        if usage == "normal":
            _edit(tex, compression_settings=u.TextureCompressionSettings.TC_NORMALMAP, srgb=False)
            if flip_g:
                _try_edit(tex, flip_green_channel=True)
        elif usage == "mask":
            _edit(tex, compression_settings=u.TextureCompressionSettings.TC_DEFAULT, srgb=False)
        else:
            _edit(tex, compression_settings=u.TextureCompressionSettings.TC_DEFAULT, srgb=True)
        lib.set_metadata_tag(tex, 'S02SourceHash', digest)
        _save(tex)
        imported[sem_key] = tex
        log_info(f"Imported texture {sem_key} -> {ue_name} (usage={usage}, srgb={srgb}, flipG={flip_g})")
    return imported


def reset_graph(mat):
    """Disconnect dependent pins before deleting any material expression.

    UE recompiles when deleting a connected node. Removing the leaf of a
    Saturate first would leave a broken graph until the last root disappears.
    """
    mel = u.MaterialEditingLibrary
    if mel.get_num_material_expressions(mat):
        zero = mel.create_material_expression(mat, u.MaterialExpressionConstant)
        for name in ("BASE_COLOR","EMISSIVE_COLOR","NORMAL","ROUGHNESS","METALLIC",
                     "SPECULAR","OPACITY","OPACITY_MASK","REFRACTION","SUBSURFACE_COLOR"):
            prop = getattr(u.MaterialProperty, "MP_"+name)
            if mel.get_material_property_input_node(mat, prop):
                mel.connect_material_property(zero, "", prop)
        mel.delete_all_material_expressions(mat)


def _build_master_materials(imported_tex: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Create the 5 physically-based texture-driven Master Materials for S02 Cinema.

    CRITICAL: Every TextureSampleParameter2D with SAMPLERTYPE_LINEAR_COLOR MUST receive an sRGB=False
    default texture, and every SAMPLERTYPE_NORMAL must receive a TC_NORMALMAP default texture,
    otherwise UE 5.8.4 refuses to compile the Master Material and falls back to WorldGridMaterial!
    """
    mel = u.MaterialEditingLibrary
    lib = u.EditorAssetLibrary
    imported_tex = imported_tex or {}
    default_white = imported_tex["titanium_diff"]
    default_linear = imported_tex["titanium_rough"]
    default_normal = imported_tex["titanium_nor"]
    default_black = imported_tex["curtain_emissive"]
    for tex, srgb, normal in ((default_white,True,False),(default_linear,False,False),
                              (default_normal,False,True),(default_black,True,False)):
        require(tex.get_editor_property("srgb") == srgb, f"Bad texture gamma {tex}")
        require((tex.get_editor_property("compression_settings") == u.TextureCompressionSettings.TC_NORMALMAP) == normal,
                f"Bad texture type {tex}")

    masters: Dict[str, Any] = {}

    def make_graph(mat: Any):
        # Delete stale expressions first so legacy WhiteSquareTexture nodes never
        # re-evaluate with mismatched sampler types during property updates.
        reset_graph(mat)
        nodes: List[Any] = []

        def expr(kind: str, *inputs: Any, **props: Any) -> Any:
            cls = getattr(u, "MaterialExpression" + kind)
            node = _edit(
                mel.create_material_expression(mat, cls, -1600 + len(nodes) * 95, 220 * (len(nodes) % 6)),
                **props,
            )
            nodes.append(node)
            pins = mel.get_material_expression_input_names(node)
            for idx, src in enumerate(inputs):
                if src is None:
                    continue
                if isinstance(src, tuple):
                    src_node, src_pin = src
                else:
                    src_node, src_pin = src, ""
                require(mel.connect_material_expressions(src_node, src_pin, node, pins[idx]), f"Wire failed {kind}.{pins[idx]}")
            return node

        def scalar(name: str, default: float) -> Any:
            return expr("ScalarParameter", parameter_name=u.Name(name), default_value=float(default))

        def vector(name: str, rgba: Tuple[float, float, float, float]) -> Any:
            return expr("VectorParameter", parameter_name=u.Name(name), default_value=u.LinearColor(*rgba))

        def tex_param(name: str, default_tex: Any, uv_node: Any, sampler_type: Optional[Any] = None) -> Any:
            # Always bind texture BEFORE sampler_type so UE never evaluates default
            # WhiteSquareTexture (sRGB) under SAMPLERTYPE_LINEAR_COLOR / NORMAL.
            node = expr("TextureSampleParameter2D", parameter_name=u.Name(name))
            if default_tex is not None:
                node.set_editor_property("texture", default_tex)
            if sampler_type is not None:
                node.set_editor_property("sampler_type", sampler_type)
            require(node.get_editor_property("texture") == default_tex, f"Bad binding {name}")
            if uv_node is not None:
                require(mel.connect_material_expressions(uv_node, "", node, "UVs"), f"Missing UVs {name}")
            return node

        def const(val: Any) -> Any:
            if isinstance(val, tuple):
                return expr("Constant3Vector", constant=u.LinearColor(*val, 1.0))
            return expr("Constant", r=float(val))

        def out(prop_name: str, src: Any, src_pin: str = "") -> None:
            require(
                mel.connect_material_property(src, src_pin, getattr(u.MaterialProperty, "MP_" + prop_name)),
                f"Output wire failed {mat.get_name()}.{prop_name}",
            )

        return expr, scalar, vector, tex_param, const, out

    def ramp(signal, low, high):
        return expr("Saturate", expr("Multiply", expr("Subtract", signal, const(low)), const(1. / (high - low))))

    def aerial(pos):
        if AERIAL_OVERRIDE:
            return AERIAL_OVERRIDE(expr, const, ramp, pos)
        # Forward scattering increases down the 1.1 km sightline. Upper elevations
        # dissolve into luminous silver-white sunlit mist while the lower canyon stays deep slate.
        x = expr("DotProduct", pos, const((.01, 0., 0.)))
        z = expr("DotProduct", pos, const((0., 0., .01)))
        reach = ramp(x, 165., 860.)
        depth = expr("Multiply", reach, reach)
        sky = expr("LinearInterpolate", const((.004, .010, .020)),
                   const((1.36, 1.48, 1.62)), ramp(z, 65., 245.))
        return expr("Multiply", sky, depth)

    # 1. MM_S02_ArchPBR: Full 4K Albedo/Normal/Roughness + World-Space Macro Variation & Gravity Grime
    m_pbr = _ensure_asset(f"{MAT_FOLDER}/MM_S02_ArchPBR", u.Material, u.MaterialFactoryNew())
    _edit(m_pbr, blend_mode=u.BlendMode.BLEND_OPAQUE, shading_model=u.MaterialShadingModel.MSM_DEFAULT_LIT, two_sided=False)
    _try_edit(m_pbr, used_with_nanite=True)
    expr, scalar, vector, tex_param, const, out = make_graph(m_pbr)
    uv = expr("Multiply", expr("TextureCoordinate"), scalar("UVTiling", 2.0))
    t_base = tex_param("BaseColorTex", default_white, uv)
    t_nor = tex_param("NormalTex", default_normal, uv, getattr(u.MaterialSamplerType, "SAMPLERTYPE_NORMAL", None))
    t_rgh = tex_param("RoughnessTex", default_linear, uv, getattr(u.MaterialSamplerType, "SAMPLERTYPE_LINEAR_COLOR", None))

    # Subtle world-space macro patina + grime (eliminates tiled CG look on giant trunks & decks)
    wpos = expr("WorldPosition")
    macro_n = expr("Saturate", expr("Noise", expr("Multiply", wpos, const((0.00045, 0.00045, 0.00025))),
                                    scale=1.0, levels=3, turbulence=False, output_min=0.0, output_max=1.0))
    macro_str = scalar("MacroVariationStrength", 0.12)
    macro_mult = expr("LinearInterpolate", expr("Subtract", const(1.0), macro_str), expr("Add", const(1.0), macro_str), macro_n)

    grime_n = expr("Saturate", expr("Noise", expr("Multiply", wpos, const((0.0018, 0.0018, 0.0006))),
                                    scale=1.0, levels=3, turbulence=False, output_min=0.0, output_max=1.0))
    grime_mult = expr("LinearInterpolate", const(1.0), expr("Subtract", const(1.0), scalar("GrimeStrength", 0.10)), grime_n)

    base_col = expr("Multiply", expr("Multiply", t_base, vector("AlbedoTint", (0.85, 0.88, 0.92, 1.0))), scalar("AlbedoBrightness", 1.0))
    base_col = expr("Multiply", expr("Multiply", base_col, macro_mult), grime_mult)
    out("BASE_COLOR", base_col)
    out("EMISSIVE_COLOR", aerial(wpos))
    out("METALLIC", scalar("Metallic", 0.85))
    out("SPECULAR", scalar("Specular", 0.60))

    rgh_tex = expr("LinearInterpolate", scalar("RoughnessMin", 0.15), scalar("RoughnessMax", 0.42), (t_rgh, "R"))
    rgh_mod = expr("Saturate", expr("Add", rgh_tex, expr("Multiply", expr("Subtract", macro_n, const(0.5)), const(0.08))))
    out("ROUGHNESS", rgh_mod)

    # Normal strength blending against flat tangent normal (0, 0, 1)
    flat_n = const((0.0, 0.0, 1.0))
    blended_n = expr("Normalize", expr("LinearInterpolate", flat_n, t_nor, scalar("NormalStrength", 0.55)))
    out("NORMAL", blended_n)
    mel.layout_material_expressions(m_pbr)
    mel.recompile_material(m_pbr)
    masters["MM_S02_ArchPBR"] = _save(m_pbr)

    # 2. MM_S02_ArchGlass: Physical Tempered Architectural Glass (IOR 1.52 + Fresnel Reflectance)
    m_glass = _ensure_asset(f"{MAT_FOLDER}/MM_S02_ArchGlass", u.Material, u.MaterialFactoryNew())
    _edit(
        m_glass,
        blend_mode=u.BlendMode.BLEND_TRANSLUCENT,
        shading_model=u.MaterialShadingModel.MSM_DEFAULT_LIT,
        two_sided=True,
        translucency_lighting_mode=u.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING,
    )
    _edit(m_glass, refraction_method=u.RefractionMode.RM_INDEX_OF_REFRACTION)
    log_info(f"ArchGlass refraction={m_glass.get_editor_property('refraction_method')} IOR=1.52")
    expr, scalar, vector, tex_param, const, out = make_graph(m_glass)
    uv = expr("Multiply", expr("TextureCoordinate"), scalar("UVTiling", 0.5))
    t_nor = tex_param("NormalTex", default_normal, uv, getattr(u.MaterialSamplerType, "SAMPLERTYPE_NORMAL", None))
    fres = expr("Fresnel", exponent=4.0, base_reflect_fraction=0.04)
    # Use scalar FresnelExp via Power on Fresnel approximation
    fres_shaped = expr("Saturate", expr("Power", fres, expr("Divide", scalar("FresnelExp", 3.8), const(4.0))))
    opac = expr("LinearInterpolate", scalar("OpacityCenter", 0.12), scalar("OpacityEdge", 0.58), fres_shaped)
    out("BASE_COLOR", vector("GlassTint", (0.76, 0.87, 0.93, 1.0)))
    out("METALLIC", const(0.0))
    out("SPECULAR", scalar("Specular", 0.95))
    out("ROUGHNESS", scalar("Roughness", 0.025))
    out("OPACITY", opac)
    out("REFRACTION", scalar("RefractionIOR", 1.52))
    out("NORMAL", expr("Normalize", expr("LinearInterpolate", const((0.0, 0.0, 1.0)), t_nor, scalar("NormalStrength", 0.025))))
    mel.layout_material_expressions(m_glass)
    mel.recompile_material(m_glass)
    masters["MM_S02_ArchGlass"] = _save(m_glass)

    # 3. MM_S02_CurtainWall: 4K Skyscraper Glass Curtain-Wall + Warm Lit Office Grid (independent U/V tiling)
    m_cw = _ensure_asset(f"{MAT_FOLDER}/MM_S02_CurtainWall", u.Material, u.MaterialFactoryNew())
    _edit(m_cw, blend_mode=u.BlendMode.BLEND_OPAQUE, shading_model=u.MaterialShadingModel.MSM_DEFAULT_LIT, two_sided=False)
    _try_edit(m_cw, used_with_nanite=True)
    expr, scalar, vector, tex_param, const, out = make_graph(m_cw)
    uv_scale = expr("AppendVector", scalar("UVScaleU", 1.0), scalar("UVScaleV", 1.0))
    uv = expr("Multiply", expr("TextureCoordinate"), uv_scale)
    t_diff = tex_param("FacadeDiffTex", default_white, uv)
    t_emis = tex_param("FacadeEmissiveTex", default_black, uv)
    # This shader has one curtain-wall asset. Bind its linear roughness directly.
    curtain_rough = imported_tex["curtain_rough"]
    require(not curtain_rough.get_editor_property("srgb"), "Facade roughness must be linear")
    t_rgh = expr("TextureSample")
    t_rgh.set_editor_property("texture", curtain_rough)
    t_rgh.set_editor_property("sampler_type", u.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
    require(mel.connect_material_expressions(uv,"",t_rgh,"UVs"), "Missing curtain roughness UVs")
    require(t_rgh.get_editor_property("texture") == curtain_rough, "Unexpected curtain roughness binding")
    log_info(f"Facade roughness={curtain_rough.get_path_name()} srgb=False")
    t_nor = tex_param("FacadeNormalTex", default_normal, uv, getattr(u.MaterialSamplerType, "SAMPLERTYPE_NORMAL", None))
    out("BASE_COLOR", expr("Multiply", t_diff, vector("GlassTint", (0.94, 0.97, 1.0, 1.0))))
    out("METALLIC", scalar("Metallic", 0.38))
    out("SPECULAR", scalar("Specular", 0.98))
    out("ROUGHNESS", expr("LinearInterpolate", scalar("RoughnessMin", 0.05), scalar("RoughnessMax", 0.28), (t_rgh, "R")))
    windows = expr("Multiply", expr("Multiply", t_emis, vector("EmissiveTint", (1.0, 0.74, 0.40, 1.0))), scalar("EmissiveIntensity", 3.4))
    out("EMISSIVE_COLOR", expr("Add", windows, aerial(expr("WorldPosition"))))
    out("NORMAL", expr("Normalize", expr("LinearInterpolate", const((0.0, 0.0, 1.0)), t_nor, scalar("NormalStrength", 0.45))))
    mel.layout_material_expressions(m_cw)
    mel.recompile_material(m_cw)
    masters["MM_S02_CurtainWall"] = _save(m_cw)

    # 4. MM_S02_WarmEmissive: Warm 3200K Recessed Interior & Skyway Linear Accent
    m_em = _ensure_asset(f"{MAT_FOLDER}/MM_S02_WarmEmissive", u.Material, u.MaterialFactoryNew())
    _edit(m_em, blend_mode=u.BlendMode.BLEND_OPAQUE, shading_model=u.MaterialShadingModel.MSM_DEFAULT_LIT, two_sided=False)
    _try_edit(m_em, used_with_nanite=True)
    expr, scalar, vector, tex_param, const, out = make_graph(m_em)
    phase = expr("Multiply", expr("ObjectPositionWS"), const(0.0012))
    var = expr("Saturate", expr("Noise", phase, scale=1.0, levels=2, turbulence=False, output_min=0.0, output_max=1.0))
    intensity = expr("LinearInterpolate", scalar("EmissiveMin", 4.2), scalar("EmissiveMax", 7.5), var)
    out("BASE_COLOR", const((0.12, 0.09, 0.06)))
    out("ROUGHNESS", scalar("Roughness", 0.26))
    out("EMISSIVE_COLOR", expr("Multiply", vector("EmissiveColor", (1.0, 0.68, 0.34, 1.0)), intensity))
    mel.layout_material_expressions(m_em)
    mel.recompile_material(m_em)
    masters["MM_S02_WarmEmissive"] = _save(m_em)

    # 5. MM_S02_FoliageLeaf: Double-Sided Masked Botanical Leaf with Subsurface Sun Backlighting
    m_fol = _ensure_asset(f"{MAT_FOLDER}/MM_S02_FoliageLeaf", u.Material, u.MaterialFactoryNew())
    _edit(
        m_fol,
        blend_mode=u.BlendMode.BLEND_MASKED,
        shading_model=u.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE,
        two_sided=True,
        opacity_mask_clip_value=0.065,
    )
    _try_edit(m_fol, used_with_nanite=True)
    expr, scalar, vector, tex_param, const, out = make_graph(m_fol)
    uv = expr("Multiply", expr("TextureCoordinate"), scalar("UVTiling", 1.0))
    t_diff = tex_param("LeafDiffTex", imported_tex["leaf_diff"], uv)
    t_nor = tex_param("LeafNormalTex", default_normal, uv, getattr(u.MaterialSamplerType, "SAMPLERTYPE_NORMAL", None))
    t_rgh = tex_param("LeafRoughTex", default_linear, uv, getattr(u.MaterialSamplerType, "SAMPLERTYPE_LINEAR_COLOR", None))
    leaf_col = expr("Multiply", t_diff, vector("LeafTint", (0.68, 0.84, 0.62, 1.0)))
    sss_col = expr("Multiply", expr("Multiply", t_diff, vector("SubsurfaceTint", (0.45, 0.78, 0.26, 1.0))), scalar("SubsurfaceStrength", 0.55))
    # Derive crisp leaf alpha cutout from black-backed botanical atlas (works for both leaf cards & sculpted leaves)
    luma_mask = expr("Saturate", expr("Multiply", expr("DotProduct", t_diff, const((1.0, 1.0, 1.0))), const(8.0)))
    out("BASE_COLOR", leaf_col)
    out("SUBSURFACE_COLOR", sss_col)
    out("OPACITY_MASK", luma_mask)
    out("METALLIC", const(0.0))
    out("SPECULAR", scalar("Specular", 0.45))
    out("ROUGHNESS", expr("LinearInterpolate", scalar("RoughnessMin", 0.36), scalar("RoughnessMax", 0.62), (t_rgh, "G")))
    out("NORMAL", expr("Normalize", expr("LinearInterpolate", const((0.0, 0.0, 1.0)), t_nor, scalar("NormalStrength", 0.65))))
    mel.layout_material_expressions(m_fol)
    mel.recompile_material(m_fol)
    masters["MM_S02_FoliageLeaf"] = _save(m_fol)

    # Long-range falloff beyond the skyline. Turbulence on the distant cyclorama
    # supplies soft cloud structure where the path tracer ignores raster clouds.
    horizon = _ensure_asset(f"{MAT_FOLDER}/M_S02_Horizon", u.Material, u.MaterialFactoryNew())
    _edit(horizon, two_sided=True, shading_model=u.MaterialShadingModel.MSM_UNLIT)
    expr, scalar, vector, tex_param, const, out = make_graph(horizon)
    pos = expr("WorldPosition")
    height = expr("DotProduct",pos,const((0.,0.,.01)))
    def clouds(scale, offset):
        p = expr("Add",expr("Multiply",pos,const((scale,scale,scale*1.28))),const(offset))
        return expr("Noise",p,scale=1.,levels=6,turbulence=False,output_min=0.,output_max=1.)
    # Multi-octave sunlit cumulus + desaturated silver-glacier daylight sky
    cloud_macro = clouds(.000055, (1.0, 0.0, 0.0))
    cloud_detail = clouds(.000135, (2.4, -0.7, 0.5))
    cloud = expr("Add", expr("Multiply", cloud_macro, const(.68)), expr("Multiply", cloud_detail, const(.32)))
    light = ramp(cloud, .38, .72)
    cloud_rim_src = expr("Add", expr("Multiply", clouds(.000055, (1.0, .08, -.11)), const(.68)),
                         expr("Multiply", clouds(.000135, (2.4, -.62, .39)), const(.32)))
    rim = ramp(expr("Subtract", cloud, cloud_rim_src), -.12, .14)
    blue = expr("LinearInterpolate", const((2.82, 2.98, 3.18)), const((1.12, 1.42, 1.76)), ramp(height, 165, 515))
    vapor = expr("LinearInterpolate", const((1.55, 1.82, 2.15)), const((5.6, 5.95, 6.35)), rim)
    heaven = expr("LinearInterpolate", blue, vapor, light)
    # Deep moody slate-blue subterranean canyon abyss below skyway + oblique sunlit shafts
    rise = ramp(height, -180., 250.)
    rise2 = expr("Multiply", rise, rise)
    mist = expr("LinearInterpolate", const((.002, .006, .014)), const((.075, .130, .185)), rise2)
    across = expr("DotProduct", pos, const((0., .01, .0054)))
    for center, width, gain in [(-113., 78., .38), (-34., 32., .20)]:
        dist = expr("Abs", expr("Subtract", across, const(center)))
        shaft = ramp(dist, width, 0.)
        shaft = expr("Multiply", expr("Multiply", shaft, shaft), expr("Multiply", rise, const(gain)))
        mist = expr("Add", mist, expr("Multiply", const((.90, .95, 1.0)), shaft))
    fade = ramp(height, 130., 305.)
    fade = expr("Multiply", expr("Multiply", fade, fade), expr("Subtract", const(3.), expr("Multiply", fade, const(2.))))
    out("EMISSIVE_COLOR", expr("LinearInterpolate", mist, heaven, fade))
    mel.layout_material_expressions(horizon)
    mel.recompile_material(horizon)
    _save(horizon)
    return masters


def build_material_instances_ue(imported_tex: Dict[str, Any]) -> Dict[str, Any]:
    """Create all contract MAT_SLOTS as texture-driven MaterialInstanceConstants."""
    mel = u.MaterialEditingLibrary
    masters = _build_master_materials(imported_tex)
    instances: Dict[str, Any] = {}

    for slot_name in CONTRACT.MAT_SLOTS:
        spec_def = MATERIAL_SPECS[slot_name]
        mi_path = f"{MAT_FOLDER}/{slot_name}"
        mi = _ensure_asset(mi_path, u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, masters[spec_def["master"]])
        mel.clear_all_material_instance_parameters(mi)

        for param_name, val in spec_def.get("scalars", {}).items():
            mel.set_material_instance_scalar_parameter_value(mi, param_name, float(val))
        for param_name, rgba in spec_def.get("vectors", {}).items():
            mel.set_material_instance_vector_parameter_value(mi, param_name, u.LinearColor(*rgba))
        for param_name, tex_keys in spec_def.get("textures", {}).items():
            keys = (tex_keys,) if isinstance(tex_keys, str) else tuple(tex_keys)
            bound = None
            for k in keys:
                if k in imported_tex:
                    bound = imported_tex[k]
                    break
            if bound is not None:
                mel.set_material_instance_texture_parameter_value(mi, param_name, bound)
            else:
                log_warn(f"{slot_name}.{param_name}: no texture found for keys {keys}, using master fallback")

        mel.update_material_instance(mi)
        instances[slot_name] = _save(mi)
        log_info(f"Built MaterialInstance {slot_name} (parent={spec_def['master']})")
    # Isolate the warm interior strip from both the hull and city lights.
    cabin = _ensure_asset(f"{MAT_FOLDER}/MI_V3_Cabin", u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(cabin, masters["MM_S02_WarmEmissive"])
    mel.set_material_instance_scalar_parameter_value(cabin, "EmissiveMin", 1.12)
    mel.set_material_instance_scalar_parameter_value(cabin, "EmissiveMax", 1.62)
    mel.set_material_instance_vector_parameter_value(cabin, "EmissiveColor", u.LinearColor(1., .48, .16, 1.))
    mel.update_material_instance(cabin)
    _save(cabin)
    return instances


# ---------------------------------------------------------------------------
# GLB Glass-Splitter & Nanite StaticMesh Importer (supports single & multi-mesh)
# ---------------------------------------------------------------------------
def _normalize_slot_name(raw: str) -> str:
    # Strip Blender duplicate suffixes like ".001" or "_001"
    return re.sub(r"(\.\d{3}|_\d{3})$", "", raw.strip())


def split_glb_opaque_and_glass(path: Path, ue_mesh_name: str) -> List[Tuple[Path, set, bool]]:
    """Split a GLB into opaque (Nanite) and translucent glass (non-Nanite) sections if needed.

    UE 5.8 Nanite meshes cannot cleanly mix BLEND_TRANSLUCENT materials on the same Nanite mesh.
    Preserves exact vertex buffers, UVs, transforms, and pivots for both single- and multi-mesh GLBs.
    """
    raw = path.read_bytes()
    magic, version, total_len, json_len, chunk_type = struct.unpack_from("<4sIII4s", raw)
    require((magic, version, chunk_type) == (b"glTF", 2, b"JSON"), f"Invalid GLB header: {path}")
    doc = json.loads(raw[20:20 + json_len].decode("utf-8"))
    mat_names = [_normalize_slot_name(m.get("name", "")) for m in doc.get("materials", [])]

    def is_glass_prim(prim: Dict[str, Any]) -> bool:
        mi = prim.get("material")
        if mi is None or mi >= len(mat_names):
            return False
        return mat_names[mi] in TRANSLUCENT_SLOTS

    all_meshes = doc.get("meshes", [])
    has_glass = any(is_glass_prim(p) for m in all_meshes for p in m.get("primitives", []))
    has_opaque = any(not is_glass_prim(p) for m in all_meshes for p in m.get("primitives", []))

    if not has_glass:
        used = {mat_names[p["material"]] for m in all_meshes for p in m.get("primitives", []) if "material" in p and p["material"] < len(mat_names)}
        return [(path, used, False)]

    outputs: List[Tuple[Path, set, bool]] = []
    rest = raw[20 + json_len:]
    sec_dir = path.parent / "_ue_sections"
    sec_dir.mkdir(exist_ok=True)

    for glass_pass in (False, True):
        if glass_pass and not has_glass:
            continue
        if (not glass_pass) and not has_opaque:
            continue
        sub_doc = json.loads(json.dumps(doc))
        kept_mesh_indices: Dict[int, int] = {}
        new_meshes = []
        used_mats = set()
        for old_idx, m in enumerate(sub_doc.get("meshes", [])):
            prims = [p for p in m.get("primitives", []) if is_glass_prim(p) == glass_pass]
            if not prims:
                continue
            for p in prims:
                if "material" in p and p["material"] < len(mat_names):
                    used_mats.add(mat_names[p["material"]])
            m["primitives"] = prims
            kept_mesh_indices[old_idx] = len(new_meshes)
            new_meshes.append(m)
        sub_doc["meshes"] = new_meshes
        for node in sub_doc.get("nodes", []):
            if "mesh" in node:
                if node["mesh"] in kept_mesh_indices:
                    node["mesh"] = kept_mesh_indices[node["mesh"]]
                else:
                    del node["mesh"]
        label = ue_mesh_name + ("_Glass" if glass_pass else "")
        if len(new_meshes) == 1:
            new_meshes[0]["name"] = label
        payload = json.dumps(sub_doc, separators=(",", ":")).encode("utf-8")
        payload += b" " * (-len(payload) % 4)
        dst = sec_dir / f"{label}.glb"
        dst.write_bytes(struct.pack("<4sIII4s", magic, 2, 20 + len(payload) + len(rest), len(payload), chunk_type) + payload + rest)
        outputs.append((dst, used_mats, glass_pass))
    return outputs


def _match_material_slot(slot_str: str, mat_interface: Any, all_mats: Dict[str, Any]) -> Optional[str]:
    norm = _normalize_slot_name(slot_str)
    if norm in all_mats:
        return norm
    for key in all_mats:
        if norm == key or norm.startswith(key + "_") or key in norm:
            return key
    if mat_interface is not None:
        mname = _normalize_slot_name(mat_interface.get_name())
        for key in all_mats:
            if key in mname:
                return key
    return None


def import_hero_kit_ue(glb_map: Dict[str, Path], mats: Dict[str, Any]) -> Dict[str, Any]:
    """Nanite on legacy trunks and V3 opaque geometry, separate conventional glazing."""
    lib = u.EditorAssetLibrary
    tools = u.AssetToolsHelpers.get_asset_tools()
    sm_sub = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)
    if not lib.does_directory_exist(MESH_FOLDER):
        lib.make_directory(MESH_FOLDER)

    imported: Dict[str, Any] = {}
    for spec_item in CONTRACT.ASSET_SPECS:
        if spec_item.get("legacy"):
            continue
        fname = spec_item["name"]
        ue_name = spec_item["ue_mesh"]
        if fname not in glb_map:
            raise FileNotFoundError(f"Missing contract GLB: {fname} (expected under assets/glb/)")
        src_glb = glb_map[fname]
        sections = split_glb_opaque_and_glass(src_glb, ue_name)
        for sec_path, expected_slots, is_glass in sections:
            use_nanite = not is_glass and (spec_item.get("nanite", False) or ue_name.startswith("SM_HeroFlutedTrunk"))
            asset_name = ue_name + ("_Glass" if is_glass else "")
            dest_asset = f"{MESH_FOLDER}/{asset_name}"
            import hashlib
            digest = hashlib.sha256(sec_path.read_bytes()).hexdigest()
            if lib.does_asset_exist(dest_asset):
                prev = lib.load_asset(dest_asset)
                if lib.get_metadata_tag(prev, "S02MeshSource") == digest:
                    keys = [str(item.get_editor_property("material_slot_name"))
                            for item in prev.get_editor_property("static_materials")]
                    if (set(keys) == expected_slots and
                        sm_sub.get_nanite_settings(prev).enabled == use_nanite):
                        log_info(f"Cached {asset_name} nanite={sm_sub.get_nanite_settings(prev).enabled} slots={keys}")
                        imported[asset_name] = prev
                        continue
            task = _edit(
                u.AssetImportTask(),
                filename=str(sec_path),
                destination_path=MESH_FOLDER,
                destination_name=asset_name,
                automated=True,
                save=False,
                replace_existing=True,
            )
            tools.import_asset_tasks([task])
            objs = task.get_objects() if hasattr(task, "get_objects") else [
                lib.load_asset(p) for p in task.get_editor_property("imported_object_paths")
            ]
            meshes = [o for o in objs if isinstance(o, u.StaticMesh)]
            if not meshes and lib.does_asset_exist(dest_asset):
                meshes = [lib.load_asset(dest_asset)]
            require(len(meshes) >= 1, f"GLB import failed for {sec_path}: got {objs}")
            mesh = meshes[0]
            if mesh.get_path_name().split(".")[0] != dest_asset:
                if lib.does_asset_exist(dest_asset):
                    lib.delete_asset(dest_asset)
                lib.rename_loaded_asset(mesh, dest_asset)

            # Bind every static material slot to our real 4K PBR MaterialInstances
            slots = list(mesh.get_editor_property("static_materials"))
            bound_keys = []
            for idx, item in enumerate(slots):
                raw_slot = str(item.get_editor_property("material_slot_name"))
                cur_mat = item.get_editor_property("material_interface")
                key = _match_material_slot(raw_slot, cur_mat, mats)
                if key is None:
                    fallback = "MI_ArchGlass_Clear" if is_glass else spec_item["slots"][min(idx, len(spec_item["slots"]) - 1)]
                    log_warn(f"{asset_name} slot[{idx}] '{raw_slot}' unmatched; falling back to {fallback}")
                    key = fallback
                _edit(item, material_slot_name=u.Name(key), material_interface=mats[key])
                slots[idx] = item
                bound_keys.append(key)

            if hasattr(mesh, "set_static_materials"):
                mesh.set_static_materials(slots)
            else:
                _edit(mesh, static_materials=slots)
            for idx, item in enumerate(slots):
                mesh.set_material(idx, item.get_editor_property("material_interface"))

            # Keep full triangle fidelity on leaves, handrails, glazing and ribbed shells.
            nanite = sm_sub.get_nanite_settings(mesh)
            if spec_item.get("nanite"):
                require(set(bound_keys) == expected_slots, f"Missing V3 slots on {asset_name}")
            _edit(nanite, enabled=use_nanite)
            if use_nanite and spec_item.get("nanite"):
                # Keep the path-traced fallback faithful to the thin ribs and blades.
                _try_edit(nanite, fallback_relative_error=0.0, fallback_percent_triangles=1.0)
            sm_sub.set_nanite_settings(mesh, nanite, True)

            lib.set_metadata_tag(mesh,"S02MeshSource",digest)
            _save(mesh)
            b = mesh.get_bounds()
            log_info(
                f"S02_BOUNDS {asset_name} nanite={sm_sub.get_nanite_settings(mesh).enabled} slots={bound_keys} "
                f"origin=({b.origin.x:.1f},{b.origin.y:.1f},{b.origin.z:.1f}) "
                f"extent=({b.box_extent.x:.1f},{b.box_extent.y:.1f},{b.box_extent.z:.1f})"
            )
            imported[asset_name] = mesh
    return imported


# ---------------------------------------------------------------------------
# Atmosphere, Lighting, Camera & LevelSequence
# ---------------------------------------------------------------------------
def _vec_cm(pos_m: Sequence[float]) -> Any:
    return u.Vector(pos_m[0] * 100.0, pos_m[1] * 100.0, pos_m[2] * 100.0)


def _rot_deg(rot_deg: Sequence[float]) -> Any:
    return u.Rotator(roll=rot_deg[2], pitch=rot_deg[0], yaw=rot_deg[1])


def _spawn(actors_sub: Any, cls: Any, label: str, pos_m: Sequence[float] = (0.0, 0.0, 0.0), rot_deg: Sequence[float] = (0.0, 0.0, 0.0)) -> Any:
    actor = require(actors_sub.spawn_actor_from_class(cls, _vec_cm(pos_m), _rot_deg(rot_deg)), f"Spawn failed: {label}")
    _edit(actor, tags=[u.Name(ACTOR_TAG)])
    actor.set_actor_label(label)
    return actor


def setup_atmosphere_and_lighting(actors_sub: Any, mats: Dict[str, Any]) -> None:
    """Natural daylight sky, volumetric clouds, crisp 5650K sun & silver-white aerial perspective.

    Deliberately eliminates the old cyan-green 'aquarium' fog in favor of photographic daylight haze.
    """
    lib = u.EditorAssetLibrary

    # 1. Crisp 5600K White-Gold Directional Sun (streaming down sunlit canyon gap onto skyway & garden)
    sun_actor = _spawn(actors_sub, u.DirectionalLight, "S02_Sun", (0.0, 0.0, 600.0), (SUN_PITCH, SUN_YAW, 0.0))
    sun = sun_actor.get_component_by_class(u.DirectionalLightComponent)
    sun.set_mobility(u.ComponentMobility.MOVABLE)
    _try_edit(
        sun,
        intensity=19.3,
        use_temperature=True,
        temperature=5600.0,
        atmosphere_sun_light=True,
        light_source_angle=0.41,
        cast_shadows=True,
        cast_volumetric_shadow=True,
        volumetric_scattering_intensity=3.6,
    )
    if hasattr(sun, "set_enable_light_shaft_occlusion"):
        sun.set_enable_light_shaft_occlusion(True)
    if hasattr(sun, "set_enable_light_shaft_bloom"):
        sun.set_enable_light_shaft_bloom(False)
        sun.set_bloom_scale(0.0)
        sun.set_bloom_threshold(2.0)
        sun.set_bloom_tint(u.Color(r=255, g=246, b=230, a=255))
        sun.set_bloom_max_brightness(3.0)

    fill = _spawn(actors_sub,u.DirectionalLight,"S02_SilverBounce",(0,0,520),(-38,33,0))
    fc = fill.get_component_by_class(u.DirectionalLightComponent)
    fc.set_mobility(u.ComponentMobility.MOVABLE)
    _edit(fc,intensity=2.25,use_temperature=True,temperature=7800.,light_source_angle=11.,
          atmosphere_sun_light=False,cast_shadows=True,volumetric_scattering_intensity=.15)

    # Local bounce from the opening between the shade louvers.
    bounce = _spawn(actors_sub, u.SpotLight, "S02_DeckBounce", (16., -3., 224.45), (-54., 165., 0.))
    spot = bounce.get_component_by_class(u.SpotLightComponent)
    spot.set_mobility(u.ComponentMobility.MOVABLE)
    _edit(spot, intensity_units=u.LightUnits.CANDELAS, intensity=1750., attenuation_radius=950.,
          inner_cone_angle=3., outer_cone_angle=10., source_radius=15., use_temperature=True,
          temperature=5350., volumetric_scattering_intensity=0.)

    # 2. Physical SkyAtmosphere (crisp ice-blue zenith -> luminous silver-white sunlit horizon)
    atmo_actor = _spawn(actors_sub, u.SkyAtmosphere, "S02_SkyAtmosphere")
    atmo = atmo_actor.get_component_by_class(u.SkyAtmosphereComponent)
    _try_edit(
        atmo,
        rayleigh_scattering_scale=0.033,
        mie_scattering_scale=0.002,
        mie_anisotropy=0.72,
        multi_scattering_factor=1.0,
        aerial_pespective_view_distance_scale=1.0,
        aerial_perspective_start_depth=0.04,
        height_fog_contribution=1.0,
    )

    # 3. High-Altitude Volumetric Clouds (sunlit puffy cumulus drifting behind distant trunks)
    cloud_actor = _spawn(actors_sub, u.VolumetricCloud, "S02_VolumetricCloud")
    cloud = cloud_actor.get_component_by_class(u.VolumetricCloudComponent)
    _try_edit(cloud, layer_bottom_altitude=0.52, layer_height=2.25)
    cloud_mat = lib.load_asset("/Engine/EngineSky/VolumetricClouds/m_SimpleVolumetricCloud_Inst")
    if cloud_mat is not None:
        _try_edit(cloud, material=cloud_mat)

    # 4. Real-Time Captured SkyLight with deep cool slate canyon bounce (non-black lower hemisphere)
    sky_actor = _spawn(actors_sub, u.SkyLight, "S02_SkyLight", (0.0, 0.0, 420.0))
    sky = sky_actor.get_component_by_class(u.SkyLightComponent)
    sky.set_mobility(u.ComponentMobility.MOVABLE)
    _try_edit(
        sky,
        real_time_capture=True,
        intensity=1.0,
        lower_hemisphere_is_black=True,
        lower_hemisphere_color=u.LinearColor(0.05, 0.09, 0.14, 1.0),
    )

    # 5. Silver-White Daylight Aerial Perspective Fog (ZERO cyan/green aquarium cast!)
    fog_actor = _spawn(actors_sub, u.ExponentialHeightFog, "S02_AerialHaze", (0.0, 0.0, 460.0))
    fog = fog_actor.get_component_by_class(u.ExponentialHeightFogComponent)
    _try_edit(
        fog,
        fog_density=0.00165,
        fog_height_falloff=0.0015,
        start_distance=5500.0,  # 55m crystal-clear foreground for skyway, left megatower & garden
        fog_max_opacity=0.95,
        fog_inscattering_luminance=u.LinearColor(0.12, 0.2, 0.28, 1.0),
        second_fog_data=u.ExponentialHeightFogData(
            fog_density=0.00024,
            fog_height_falloff=0.008,
            fog_height_offset=-61000.0,
        ),
        enable_volumetric_fog=True,
        volumetric_fog_distance=85000.0,
        volumetric_fog_albedo=u.Color(r=151, g=176, b=202, a=255),
        volumetric_fog_scattering_distribution=0.35,
        volumetric_fog_extinction_scale=0.62,
    )
    if hasattr(fog, "set_directional_inscattering_exponent"):
        fog.set_directional_inscattering_exponent(3.5)
        fog.set_directional_inscattering_start_distance(10000.0)
        fog.set_directional_inscattering_color(u.LinearColor(0.23, 0.34, 0.46, 1.0))

    # 6. Deep Canyon Dark Architectural Floor Plane (Z = -480m deep below fog, zero flat horizon cut!)
    plane = lib.load_asset("/Engine/BasicShapes/Plane")
    if plane is not None:
        floor = _spawn(actors_sub, u.StaticMeshActor, "S02_DeepCanyonFloor", (450.0, 0.0, -480.0))
        floor.set_actor_scale3d(u.Vector(24000.0, 24000.0, 1.0))
        sc = floor.get_component_by_class(u.StaticMeshComponent)
        sc.set_static_mesh(plane)
        basin = _ensure_asset(f"{MAT_FOLDER}/M_S02_Basin",u.Material,u.MaterialFactoryNew())
        mel = u.MaterialEditingLibrary
        reset_graph(basin)
        for prop, value in [(u.MaterialProperty.MP_BASE_COLOR,(.002,.005,.011)),
                            (u.MaterialProperty.MP_METALLIC,.04),(u.MaterialProperty.MP_ROUGHNESS,.94)]:
            if isinstance(value,tuple):
                node = _edit(mel.create_material_expression(basin,u.MaterialExpressionConstant3Vector),
                             constant=u.LinearColor(*value,1))
            else:
                node = _edit(mel.create_material_expression(basin,u.MaterialExpressionConstant), r=value)
            mel.connect_material_property(node,"",prop)
        mel.recompile_material(basin)
        sc.set_material(0, _save(basin))
        sc.set_cast_shadow(False)

    horizon = _spawn(actors_sub,u.StaticMeshActor,"S02_DistantSkyline",(1150,0,20),(-90,0,0))
    horizon.set_actor_scale3d(u.Vector(1450,3600,1))
    horizon_mesh = horizon.get_component_by_class(u.StaticMeshComponent)
    horizon_mesh.set_static_mesh(plane)
    horizon_mesh.set_material(0,lib.load_asset(f"{MAT_FOLDER}/M_S02_Horizon"))
    horizon_mesh.set_cast_shadow(False)
    cube = lib.load_asset("/Engine/BasicShapes/Cube")
    rng = random.Random(205)
    def solid(label, pos, size, material, yaw=0):
        a = _spawn(actors_sub,u.StaticMeshActor,label,pos,(0,yaw,0))
        c = a.get_component_by_class(u.StaticMeshComponent)
        c.set_static_mesh(cube)
        c.set_material(0,mats[material])
        a.set_actor_scale3d(u.Vector(*size))
    for i in range(72):
        x = rng.uniform(610,2100)
        y = x*rng.uniform(-.35,.05)
        z = rng.uniform(-455,-40)
        w = rng.uniform(6,24)
        solid(f"Spire{i}", (x,y,(z-485)/2),(w,w,z+485),"MI_BrushedTitanium_Dark")
        for k in range(3):
            solid(f"Spire{i}_light{k}",(x-w*.5,y,z-3-k*6),(.8,w*.78,1.4),"MI_WarmInterior_Emissive")
    for i in range(23):
        x = rng.uniform(880, 1090)
        y = x * rng.choice((rng.uniform(-.142, -.112), rng.uniform(-.061, -.026)))
        z = rng.uniform(-172, -48)
        w = rng.uniform(4, 14)
        solid(f"LowCore{i}", (x, y, (z-481)/2), (w, w, z+481), "MI_BrushedTitanium_Dark")
        for j in range(rng.randint(2, 6)):
            solid(f"LowWindow{i}_{j}", (x-w*.5, y+rng.uniform(-.28,.28)*w, z-3-j*4.2),
                  (.5, rng.uniform(.6, 2.1), 1.), "MI_WarmInterior_Emissive")
    # Off-camera architectural shade louvers cast broken light across the walkway.
    for i,(x,w) in enumerate([(7.8,1.2),(10.7,.32),(13.1,1.75),(17.4,.58),(19,1.1)]):
        solid(f"CanopyLouver{i}", (x+16,-10.79,232.05),(w,11,.12),"MI_BrushedTitanium_Dark",14)

    # 7. Unbound PostProcessVolume: Filmic Contrast, Clean Exposure, Subtle Lens Optics & PT Defaults
    pp = _edit(_spawn(actors_sub, u.PostProcessVolume, "S02_CinemaPostProcess"), unbound=True)
    pps = pp.get_editor_property("settings")
    pp_values = {
        "auto_exposure_method": u.AutoExposureMethod.AEM_MANUAL,
        "auto_exposure_apply_physical_camera_exposure": False,
        "auto_exposure_bias": -0.6,
        "white_temp": 6650.0,
        "bloom_intensity": 0.06,
        "bloom_threshold": 1.80,
        "vignette_intensity": 0.24,
        "scene_fringe_intensity": 0.0,
        "film_grain_intensity": 0.0,
        "lens_flare_intensity": 0.0,
        "color_saturation": u.Vector4(0.85, 0.85, 0.85, 1.0),
        "color_gain": u.Vector4(.965, 1.005, 1.0, 1.0),
        "color_contrast": u.Vector4(1.03, 1.03, 1.03, 1.0),
        "dynamic_global_illumination_method": u.DynamicGlobalIlluminationMethod.LUMEN,
        "reflection_method": u.ReflectionMethod.LUMEN,
        "path_tracing_max_bounces": 8,
        "path_tracing_samples_per_pixel": 256,
        "path_tracing_enable_denoiser": True,
        "path_tracing_enable_reference_atmosphere": True,
        "path_tracing_include_emissive": True,
    }
    for key, val in pp_values.items():
        if hasattr(pps, "override_" + key) and hasattr(pps, key):
            try:
                pps.set_editor_property("override_" + key, True)
                pps.set_editor_property(key, val)
            except Exception as exc:
                log_warn(f"PostProcess {key} skipped: {exc}")
    _edit(pp, settings=pps)


AERIAL_OVERRIDE = None
OVERRIDE_SLOTS = False
SHOT_LENGTH = 144
# +X is forward on both chassis. Lanes run through the gap beneath the
# promenade, vertically separated. The glass and opaque sections share keys.
SPINNER="SM_HeroVtolSpinner"
SHUTTLE="SM_HeroSkyShuttle"
LANES=(
    (SPINNER, (66., -41.3, 200.8), (32., 22.4, 1.18)),
    (SPINNER, (74.8, -35., 199.0), (33., 23.1, 1.2)),
    (SPINNER, (86., -27.6, 198.6), (31., 21.7, .92)),
    (SHUTTLE, (103., -15.6, 196.7), (30., 21., 1.0)),
    (SPINNER, (124., -.9, 199.), (33., 23.1, 1.28)),
    (SPINNER, (120., -36., 206.2), (-29., -16.24, -.65)),
    (SPINNER, (133., -28.3, 207.6), (-28., -15.68, -.78)),
    (SHUTTLE, (152., -18.36, 205.6), (-26., -14.56, -.63)),
    (SPINNER, (170., -8.47, 206.8), (-27., -15.12, -.88)),
    (SPINNER, (184., -.7, 205.4), (-30., -16.8, -.84)),
    (SPINNER, (202., 9.7, 207.1), (-32., -17.92, -.96)),
)


def heading(travel):
    dx,dy,dz=travel
    return (math.degrees(math.atan2(dz, math.hypot(dx, dy))), math.degrees(math.atan2(dy, dx)), 0.)


def camera_keys():
    dx, dz, left = (12., .42, 1.9) if SHOT_LENGTH == 120 else (13.2, .45, 2.1)
    for n in range(SHOT_LENGTH):
        t = n / (SHOT_LENGTH - 1)
        # Cubic Hermite with rolling ends so even the first and last steps move.
        h = .55*t + .45*t*t*(3 - 2*t)
        yield n, (CAM_LOC_M[0]+dx*h, CAM_LOC_M[1], CAM_LOC_M[2]+dz*h), (
            CAM_ROT_DEG[0], CAM_ROT_DEG[1]-left*h, 0.)


def flight_keys(item):
    delta = LANES[int(item["label"].split("_")[-1])][2]
    rot = heading(delta)
    pos = item["pos_m"]
    return [(0, pos, rot), (SHOT_LENGTH-1, tuple(a+b for a,b in zip(pos,delta)), rot)]


def transform_track(seq, actor, keys, scale=(1.,1.,1.)):
    binding = seq.add_possessable(actor)
    section = binding.add_track(u.MovieScene3DTransformTrack).add_section()
    section.set_range(0, SHOT_LENGTH)
    channels = u.MovieSceneSectionExtensions.get_all_channels(section)
    require(len(channels) >= 9, "Incomplete S02 transform channels")
    for n, (x,y,z), (pitch,yaw,roll) in keys:
        for ch, value in zip(channels, (100*x,100*y,100*z,roll,pitch,yaw,*scale)):
            ch.add_key(u.FrameNumber(n), float(value), 0., u.MovieSceneTimeUnit.DISPLAY_RATE,
                       u.MovieSceneKeyInterpolation.LINEAR)
    return binding


def setup_camera_and_sequence(actors_sub: Any, traffic: list) -> Any:
    """Create CineCameraActor CAM_S02Cinema and isolated LevelSequence SEQ_S02Cinema."""
    cam = _spawn(actors_sub, u.CineCameraActor, "CAM_S02Cinema", CAM_LOC_M, CAM_ROT_DEG)
    cc = cam.get_cine_camera_component()
    lens = _edit(
        cc.get_editor_property("lens_settings"),
        diaphragm_blade_count=8,
        min_f_stop=1.4,
        max_f_stop=22.0,
        min_focal_length=12.0,
        max_focal_length=135.0,
    )
    film = _edit(cc.get_editor_property("filmback"), sensor_width=SENSOR_WIDTH_MM, sensor_height=SENSOR_HEIGHT_MM)
    focus = _edit(
        cc.get_editor_property("focus_settings"),
        focus_method=u.CameraFocusMethod.MANUAL,
        manual_focus_distance=CAM_FOCUS_M * 100.0,
        smooth_focus_changes=False,
    )
    _edit(
        cc,
        lens_settings=lens,
        filmback=film,
        focus_settings=focus,
        current_focal_length=CAM_LENS_MM,
        current_aperture=CAM_FSTOP,
        constrain_aspect_ratio=True,
    )

    seq = _ensure_asset(SEQ_PATH, u.LevelSequence, u.LevelSequenceFactoryNew())
    for trk in seq.get_tracks():
        seq.remove_track(trk)
    for bnd in seq.get_bindings():
        bnd.remove()
    seq.set_display_rate(u.FrameRate(FPS, 1))
    seq.set_tick_resolution_directly(u.FrameRate(24000, 1))
    seq.set_playback_start(0)
    seq.set_playback_end(SHOT_LENGTH)

    binding = transform_track(seq, cam, camera_keys())
    require(len({item["label"] for actor,item in traffic}) == len(LANES), "Missing canyon traffic")
    require(len(traffic)==2*len(LANES), "Unpaired vehicle glass")
    for actor, item in traffic:
        transform_track(seq, actor, flight_keys(item), item["scale"])
    log_info(f"Animated {len(traffic)} traffic components and {SHOT_LENGTH} camera samples")
    cuts = seq.add_track(u.MovieSceneCameraCutTrack)
    cut = cuts.add_section()
    cut.set_range(0, SHOT_LENGTH)
    cut.set_camera_binding_id(seq.get_binding_id(binding))
    return _save(seq)


def build_in_unreal(assets_root: Path, marker_path: Optional[Path] = None) -> Dict[str, Any]:
    lib = u.EditorAssetLibrary
    actors_sub = u.get_editor_subsystem(u.EditorActorSubsystem)
    levels_sub = u.get_editor_subsystem(u.LevelEditorSubsystem)

    for folder in ("/Game/Maps", "/Game/Cinematics", BASE_CONTENT, TEX_FOLDER, MAT_FOLDER, MESH_FOLDER, MRQ_FOLDER):
        if not lib.does_directory_exist(folder):
            lib.make_directory(folder)

    if lib.does_asset_exist(MAP_PATH):
        require(levels_sub.load_level(MAP_PATH), f"Failed to load {MAP_PATH}")
        old = [a for a in actors_sub.get_all_level_actors() if a.actor_has_tag(ACTOR_TAG)]
        if old:
            require(actors_sub.destroy_actors(old), "Failed to remove previous S02Cinema actors")
    else:
        require(levels_sub.new_level(MAP_PATH), f"Failed to create {MAP_PATH}")

    tex_map = discover_textures(assets_root)
    glb_map = discover_glbs(assets_root)
    log_info(f"Discovered {len(tex_map)} textures and {len(glb_map)}/{len(CONTRACT.ASSET_SPECS)} contract GLBs in {assets_root}")

    imported_tex = import_textures_ue(tex_map)
    mats = build_material_instances_ue(imported_tex)
    kit = import_hero_kit_ue(glb_map, mats)

    placements, counts = build_s02_layout(seed=2205)
    cabin = require(lib.load_asset(f"{MAT_FOLDER}/MI_V3_Cabin"), "Missing V3 cabin lighting")
    traffic = []
    spawned = 0
    for item in placements:
        mname = item["mesh"]
        for suffix in ("", "_Glass"):
            key = mname + suffix
            if key not in kit:
                continue
            actor = _spawn(actors_sub, u.StaticMeshActor, item["label"] + suffix, item["pos_m"], item["rot_deg"])
            sc = actor.get_component_by_class(u.StaticMeshComponent)
            if item["layer"] == "traffic":
                sc.set_mobility(u.ComponentMobility.MOVABLE)
                traffic.append((actor, item))
            else:
                sc.set_mobility(u.ComponentMobility.STATIC)
            sc.set_static_mesh(kit[key])
            if OVERRIDE_SLOTS:
                for i,slot in enumerate(sc.get_material_slot_names()):
                    sc.set_material(i, mats[str(slot)])
            if item["layer"] == "traffic" and not suffix:
                slot = sc.get_material_index(u.Name("MI_WarmInterior_Emissive"))
                require(slot >= 0, "Missing transit lighting slot")
                sc.set_material(slot, cabin)
            actor.set_actor_scale3d(u.Vector(*item["scale"]))
            if suffix == "_Glass":
                sc.set_collision_enabled(u.CollisionEnabled.NO_COLLISION)
            spawned += 1

    setup_atmosphere_and_lighting(actors_sub, mats)
    setup_camera_and_sequence(actors_sub, traffic)

    require(levels_sub.save_current_level(), f"Failed to save {MAP_PATH}")

    summary = {
        "success": True,
        "engine": u.SystemLibrary.get_engine_version(),
        "map": MAP_PATH,
        "sequence": SEQ_PATH,
        "resolution": [RES_X, RES_Y],
        "shot_frames": SHOT_LENGTH,
        "fstop": CAM_FSTOP,
        "focus_m": CAM_FOCUS_M,
        "textures_imported": len(imported_tex),
        "materials_built": len(mats),
        "meshes_imported": len(kit),
        "actors_spawned": spawned,
        "mesh_counts": counts,
    }
    if marker_path is None:
        job_env = os.environ.get("S02_JOB")
        if job_env:
            marker_path = Path(job_env).parent / "built.json"
    if marker_path is not None:
        marker_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = marker_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        os.replace(tmp, marker_path)
    log_info("S02_CINEMA_BUILD_COMPLETE " + json.dumps(summary))
    return summary


def run_dry_run(assets_root: Path) -> Dict[str, Any]:
    tex_map = discover_textures(assets_root)
    glb_map = discover_glbs(assets_root)
    placements, counts = build_s02_layout(seed=2205)

    missing_glbs = [s["name"] for s in CONTRACT.ASSET_SPECS if s["name"] not in glb_map]
    report = {
        "dry_run": True,
        "in_unreal": IN_UNREAL,
        "map": MAP_PATH,
        "sequence": SEQ_PATH,
        "resolution": [RES_X, RES_Y],
        "shot_frames": SHOT_LENGTH,
        "camera": {
            "loc_m": list(CAM_LOC_M),
            "rot_deg": list(CAM_ROT_DEG),
            "lens_mm": CAM_LENS_MM,
            "fstop": CAM_FSTOP,
            "focus_m": CAM_FOCUS_M,
            "sensor_mm": [SENSOR_WIDTH_MM, SENSOR_HEIGHT_MM],
        },
        "sun_deg": {"pitch": SUN_PITCH, "yaw": SUN_YAW, "temperature_k": 5650.0},
        "assets_root": str(assets_root),
        "textures_discovered": {k: str(v.name) for k, v in sorted(tex_map.items())},
        "material_slots_defined": sorted(MATERIAL_SPECS.keys()),
        "contract_slots_matched": set(MATERIAL_SPECS.keys()) == set(CONTRACT.MAT_SLOTS.keys()),
        "glbs_found": sorted(glb_map.keys()),
        "glbs_missing": missing_glbs,
        "total_placements": len(placements),
        "mesh_counts": counts,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build UE 5.8.4 S02 Cinema Photorealism Map.")
    parser.add_argument("--width", type=int, default=CONTRACT.RES_X)
    parser.add_argument("--height", type=int, default=CONTRACT.RES_Y)
    parser.add_argument("--shot-frames", type=int, choices=(120,144))
    parser.add_argument("--assets-dir", help="Override root directory containing polyhaven/, textures_2d/, glb/.")
    parser.add_argument("--marker", help="Optional path to write built.json status marker.")
    parser.add_argument("--dry-run", action="store_true", help="Run local layout & asset contract check without UE.")
    # Ignore unknown UE engine CLI flags when invoked via UnrealEditor-Cmd -ExecutePythonScript
    args, _ = parser.parse_known_args(argv)
    return args


def main(argv: Optional[Sequence[str]] = None) -> None:
    global RES_X, RES_Y, SENSOR_HEIGHT_MM, SHOT_LENGTH
    args = parse_args(argv)
    job = {}
    if IN_UNREAL and os.environ.get("S02_JOB"):
        job = json.loads(Path(os.environ["S02_JOB"]).read_text(encoding="utf-8-sig"))
    RES_X, RES_Y = job.get("resolution", (args.width, args.height))
    require(min(RES_X, RES_Y)>0, "Invalid sensor dimensions")
    SENSOR_HEIGHT_MM = round(SENSOR_WIDTH_MM * RES_Y / RES_X, 3)
    SHOT_LENGTH = job.get("shot_frames") or args.shot_frames or (120 if (RES_X, RES_Y)==(3840,1608) else 144)
    assets_root = resolve_assets_root(args.assets_dir)
    if args.dry_run or not IN_UNREAL:
        run_dry_run(assets_root)
        return
    marker = Path(args.marker) if args.marker else None
    build_in_unreal(assets_root, marker)


if __name__ == "__main__":
    main()
