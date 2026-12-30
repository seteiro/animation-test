"""Frozen Master Contract for 《三体Ⅱ·黑暗森林》危机纪元 205 年 · 地下北京树城 (24.000s / 576f).

Single source of truth shared across:
  - Worker 1 (Blender Cycles S01 hero chamber + high-detail Nanite GLB architectural kit)
  - Worker 2 (UE 5.8.4 Subterranean Tree City builder + Sequencer + MRQ headless runner)
  - Worker 3 (24.000s original score + 1:1 Lookdev Bible gate + unified ACEScg compose/QA)
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Tuple

PROJECT_NAME = "threebody-darkforest-205"
PROJECT_ROOT = "."
WIN_PROJECT_DIR = r"<UE_PROJECT_DIR>"
WIN_UE_CMD = r"<UE_58_DIR>\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
WIN_BLENDER_EXE = r"E:\tools\blender-4.3.2-windows-x64\blender.exe"
WIN_DDC_DIR = r"<UE_DDC_DIR>"

# Timeline & Format (2.39:1 Cinemascope)
FPS = 24
TOTAL_FRAMES = 576
DURATION_SEC = TOTAL_FRAMES / FPS  # 24.000000 s exact
RES_X = 1920
RES_Y = 804
SENSOR_WIDTH_MM = 36.0
SENSOR_HEIGHT_MM = round(SENSOR_WIDTH_MM * RES_Y / RES_X, 3)  # 15.075 mm
SEED = 2205  # Crisis Era 205


@dataclass(frozen=True)
class ShotSpec:
    shot_id: str
    title: str
    engine: str  # "blender_cycles" | "ue58_lumen"
    start_frame: int  # 1-based inclusive
    end_frame: int    # 1-based inclusive
    proof_frame: int  # native 1:1 lookdev proof keyframe
    lens_mm: float
    fstop: float
    ref_image: str
    summary: str


SHOTS: Tuple[ShotSpec, ...] = (
    ShotSpec(
        shot_id="S01",
        title="叶中苏醒 · 07树14枝03叶",
        engine="blender_cycles",
        start_frame=1,
        end_frame=144,
        proof_frame=72,
        lens_mm=32.0,
        fstop=4.0,
        ref_image=os.path.join(PROJECT_ROOT, "refs/bible/S01_ref.jpg"),
        summary=(
            "Empty minimalist futuristic hibernation recovery chamber inside a suspended leaf pod. "
            "Curved matte-white composite walls with recessed warm-amber floor cove strip, brushed "
            "titanium curved desk, translucent glowing holographic UI windows floating directly on "
            "the wall and desk ('危机纪元 205 年 · 07树 14枝 03叶 / HIBERNATION COMPLETE · 185 YRS'), "
            "fine condensation droplets on the tall curved panoramic glass window looking out onto "
            "a cantilevered skybridge and colossal subterranean megacity silhouette. Slow 1.1m push-in."
        ),
    ),
    ShotSpec(
        shot_id="S02",
        title="初见眩晕 · 悬空树枝平台俯瞰",
        engine="ue58_lumen",
        start_frame=145,
        end_frame=288,
        proof_frame=216,
        lens_mm=24.0,
        fstop=4.0,
        ref_image=os.path.join(PROJECT_ROOT, "refs/bible/S02_ref.jpg"),
        summary=(
            "First-person architectural POV (eye height 1.65m, zero human bodies) gliding forward "
            "along a narrow sunlit brushed-metal cantilevered skybridge platform with sleek glass "
            "railings, looking down in vertigo into the 1000m subterranean forest megacity. Dozens "
            "of slender vertical metallic trunks pierce into a luminous projected blue-sky cloud dome; "
            "perpendicular free-hanging cantilevered branches jut out with suspended glass-and-metal "
            "leaf pods underneath; cool subterranean depth mist below; tiny sleek wheelless flyers."
        ),
    ),
    ShotSpec(
        shot_id="S03",
        title="悬空桥网 · 树枝与垂挂树叶舱",
        engine="ue58_lumen",
        start_frame=289,
        end_frame=432,
        proof_frame=360,
        lens_mm=50.0,
        fstop=2.8,
        ref_image=os.path.join(PROJECT_ROOT, "refs/bible/S03_ref.jpg"),
        summary=(
            "50mm anamorphic telephoto lateral parallax glide across the interwoven network of "
            "perpendicular free-hanging cantilevered steel-truss skybridges and organic leaf-shaped "
            "glass/brushed-aluminum residential pods suspended underneath. Warm amber interior floor "
            "lights contrast cool metallic trusses; dramatic diagonal volumetric sunbeams slice "
            "through subterranean mist; sleek wheelless flying vehicles weave silently between trunks."
        ),
    ),
    ShotSpec(
        shot_id="S04",
        title="直插天穹 · 地下投影蓝天与人工太阳",
        engine="ue58_lumen",
        start_frame=433,
        end_frame=576,
        proof_frame=504,
        lens_mm=24.0,
        fstop=4.0,
        ref_image=os.path.join(PROJECT_ROOT, "refs/bible/S04_ref.jpg"),
        summary=(
            "Monumental low-angle upward tilt/rise from deep inside the subterranean megacity. "
            "Slender fluted metallic megastructure trunks pierce straight vertically into a glowing "
            "projected blue-cloud sky dome with a radiant warm-golden artificial sun, pouring divine "
            "volumetric god rays down through layered cantilevered branches and silhouetted leaf pods."
        ),
    ),
)

SHOT_MAP: Dict[str, ShotSpec] = {s.shot_id: s for s in SHOTS}
PROOF_FRAMES: Tuple[int, ...] = tuple(s.proof_frame for s in SHOTS)

# Frozen Modular Architectural GLB Contract (Blender -> UE 5.8 Nanite Static Meshes)
# All GLBs exported in meters (+Y forward, +Z up, centered origin at anchor pivot, real bevels & UVs,
# clean PBR material slot names so UE 5.8 can bind rich Master Material Instances automatically).
UE_KIT_DIR = os.path.join(PROJECT_ROOT, "assets/ue_kit")

UE_KIT_CONTRACT: Dict[str, Dict[str, object]] = {
    "trunk_segment_hero.glb": {
        "ue_asset_name": "SM_TrunkSegmentHero",
        "pivot": "bottom_center (Z=0..60m tileable vertical module, outer diameter 14m)",
        "materials": ["M_TrunkMetal", "M_TrunkDarkSteel", "M_ElevatorGlass", "M_AccentEmissiveCyan"],
    },
    "trunk_collar_node.glb": {
        "ue_asset_name": "SM_TrunkCollarNode",
        "pivot": "center (Z=-6..+6m structural hub around 14m trunk where branches anchor, outer dia 22m)",
        "materials": ["M_TrunkMetal", "M_TrunkDarkSteel", "M_AccentEmissiveWarm"],
    },
    "branch_cantilever_hero.glb": {
        "ue_asset_name": "SM_BranchCantileverHero",
        "pivot": "root_anchor (X=0..90m extending along +X, width 8m, deck top at Z=0, free-hanging tapered tip at X=90m)",
        "materials": ["M_DeckBrushedMetal", "M_TrunkDarkSteel", "M_RailingGlass", "M_DeckLightWarm", "M_TrunkMetal"],
    },
    "leaf_pod_large.glb": {
        "ue_asset_name": "SM_LeafPodLarge",
        "pivot": "top_hanger (hangs BELOW Z=0 down to Z=-18m, length 38m along X, width 20m along Y, organic tear-drop/leaf shell with recessed window bays & warm interior floor slabs)",
        "materials": ["M_LeafShellAluminum", "M_TrunkDarkSteel", "M_LeafGlassDark", "M_LeafInteriorWarm", "M_AccentEmissiveCyan"],
    },
    "leaf_pod_med.glb": {
        "ue_asset_name": "SM_LeafPodMed",
        "pivot": "top_hanger (hangs BELOW Z=0 down to Z=-11m, length 22m along X, width 12m along Y)",
        "materials": ["M_LeafShellAluminum", "M_TrunkDarkSteel", "M_LeafGlassDark", "M_LeafInteriorWarm", "M_AccentEmissiveCyan"],
    },
    "flyer_sleek.glb": {
        "ue_asset_name": "SM_FlyerSleek",
        "pivot": "center (length 5.2m along +X, width 2.1m, height 1.25m, sleek wheelless teardrop hull)",
        "materials": ["M_FlyerBody", "M_FlyerHeadlight", "M_FlyerTaillight"],
    },
}

# Audio Cue Sheet (24.000s exact, aligned to 24 fps frame boundaries)
AUDIO_CUES: Tuple[Tuple[float, str, str], ...] = (
    (0.000, "S01_start", "Hibernation chamber low sub-drone, gentle pressurized air hiss, soft medical UI glass chime"),
    (1.500, "S01_ui_wake", "Translucent holographic wall/desk UI activation arpeggio (delicate crystal harmonic)"),
    (4.200, "S01_horizon_swell", "Subtle distant subterranean wind resonance rising behind panoramic window"),
    (6.000, "S02_cut_vertigo", "S02 cut: airy vast cavernous space opens; deep warm brass/cello chord + sunlit crystalline shimmer"),
    (8.500, "S02_flyer_pass", "Whisper-quiet magnetic levitation flyer glide whoosh passing left-to-right"),
    (12.000, "S03_cut_network", "S03 cut: sweeping cinematic synth-orchestral pulse, layered metallic wind & distant traffic hum"),
    (15.200, "S03_godray_lift", "Warm harmonic chord shift as sunbeams sweep across suspended leaf pods"),
    (18.000, "S04_cut_skydome", "S04 cut: monumental low-end bass foundation + golden-age soaring brass/pad crescendo under artificial sun"),
    (21.500, "S04_haunting_tail", "Grand chord resolves into a single pure, slightly eerie high harmonic resonance (Dark Forest foreshadowing)"),
    (23.500, "fade_out", "Smooth cosine tail to exact zero at 24.000s"),
)
