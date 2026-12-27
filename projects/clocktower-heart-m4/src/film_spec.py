#!/usr/bin/env python3
"""Frozen Wave-0 contract for 《钟楼小机器人换心》(The Clocktower Robot's Heart).

Format: 30.000 s | 1920x1080 (16:9) | 24 fps | frames 1..720 | ZERO on-screen text.
Visual style: 3D-to-2D Cel-Shaded Anime ("Cel for form, airbrush for light"),
matching refs/concept_4panel.jpg (Studio Ghibli / Makoto Shinkai / procedural-anime).
Units: meters (1 BU = 1 m). +Y = North (toward giant clock face & city skyline),
+X = Right, +Z = Up. Catwalk floor datum = Z = 0.0.
"""
import math
import os
import shutil

WORK_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(WORK_DIR, "src")
OUT_DIR = os.path.join(WORK_DIR, "output")
REFS_DIR = os.path.join(WORK_DIR, "refs")
KEYFRAMES_DIR = os.path.join(WORK_DIR, "keyframes")

REPO_ROOT = os.path.dirname(os.path.dirname(WORK_DIR))
NPR_KIT_DIR = os.environ.get("NPR_KIT_DIR") or os.path.join(
    REPO_ROOT, "skills", "blender-anime-npr-workflow", "scripts"
)
VISUAL_QA_KIT = os.environ.get("VISUAL_QA_KIT") or os.path.join(
    REPO_ROOT, "shared", "blender_studio_kit", "visual_qa_kit.py"
)

CONCEPT_REF = os.path.join(REFS_DIR, "concept_4panel.jpg")
BLEND_PATH = os.path.join(WORK_DIR, "clocktower_heart.blend")
AUDIO_WAV = os.path.join(OUT_DIR, "clocktower_heart_30s.wav")
FINAL_MP4 = os.path.join(WORK_DIR, "clocktower_heart_30s.mp4")

BLENDER_BIN = os.environ.get("BLENDER_BIN") or shutil.which("blender") or "/Applications/Blender.app/Contents/MacOS/Blender"
FFMPEG_BIN = os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "ffmpeg"

# Video & timeline contract
WIDTH = 1920
HEIGHT = 1080
FPS = 24
FRAME_START = 1
FRAME_END = 720
DURATION_SEC = 30.0
ZERO_TEXT_POLICY = True  # Strictly zero FONT objects (Roman numerals on clock face are pure MESH!)

# 4-Act Storyboard (frames 1..720, exact hard cuts, zero overlap)
ACTS = {
    "A01_routine":   (1,   168),  # 0.0-7.0s: Rainy gothic clocktower, giant bronze gears turning, little robot tending gears beside lantern
    "A02_shatter":   (169, 336),  # 7.0-14.0s: Dark-iron hero pinion cracks & shatters with sparks, gears jam, cascading city blackout!
    "A03_sacrifice": (337, 528),  # 14.0-22.0s: In dark silent tower, robot opens brass chest hatch & gently lifts out its glowing golden heart-gear
    "A04_rekindle":  (529, 720),  # 22.0-30.0s: Heart-gear clicks into socket -> golden rays & city rekindles under stars -> robot sits & dims eyes peacefully
}

# Frame-locked audiovisual beats (t = frame / 24.0)
BEATS = {
    "film_start":         1,    # 0.04s: gentle rain on glass + steady clockwork tick-tock + warm music-box theme
    "tick_accent":       72,    # 3.00s: robot leans in to oil/adjust bronze gear
    "cut_a02":          169,    # 7.04s: cut to close-up on dark-iron pinion gear
    "pinion_strain":    180,    # 7.50s: metallic groan & high-frequency shudder on dark-iron pinion
    "pinion_shatter":   196,    # 8.17s: CRACK! Pinion shatters with blue-amber sparks + 2-frame impact flash!
    "gears_jam":        204,    # 8.50s: entire bronze gear train slams to a dead halt
    "blackout_start":   212,    # 8.83s: clocktower lamp flickers out; city districts cascade dark (212..272)
    "blackout_end":     272,    # 11.33s: whole city dark & silent in cold indigo rain
    "silence_start":    308,    # 12.83s: 0.45s poignant near-silent breath (f308..f319)
    "cut_a03":          337,    # 14.04s: cut to tender close-up on robot in dark rainy tower
    "hatch_open":       372,    # 15.50s: robot unlatches & swings open its round brass chest hatch
    "heart_reveal":     396,    # 16.50s: warm golden airbrush glow floods robot's face as heart-gear spins inside
    "heart_extract":    444,    # 18.50s: robot carefully lifts glowing golden heart-gear with both hands (eyes dim slightly)
    "cut_a04":          529,    # 22.04s: cut to wide heroic view toward giant clock face & city
    "heart_click_in":   556,    # 23.17s: CLICK! Glowing golden heart-gear seats onto broken shaft -> golden burst!
    "gears_restart":    564,    # 23.50s: bronze gear train & giant clock hands resume turning smoothly
    "city_rekindle_0":  570,    # 23.75s: city lights wave back on from tower outward (570..648), storm clouds part to stars
    "robot_sit_rest":   630,    # 26.25s: robot sits peacefully on wooden deck leaning against giant bronze gear
    "eyes_dim_peace":   666,    # 27.75s: robot eyelids close gently & eye glow dims softly into peaceful rest
    "film_end":         720,    # 30.00s
}

# Mandatory 6 QA keyframes (inspected via visual_qa_kit.py & compared vs concept_4panel.jpg)
QA_KEYFRAMES = [84, 198, 288, 432, 576, 684]

# Shared Palette (matching refs/concept_4panel.jpg — warm weathered brass/verdigris vs cool rainy slate-indigo)
PALETTE = {
    "brass_warm":      (0.76, 0.56, 0.28),
    "brass_shadow":    (0.28, 0.25, 0.42),
    "verdigris_teal":  (0.32, 0.54, 0.48),
    "teal_shadow":     (0.16, 0.24, 0.40),
    "bronze_dark":     (0.56, 0.40, 0.22),
    "iron_dark":       (0.24, 0.27, 0.34),
    "wood_warm":       (0.42, 0.30, 0.20),
    "stone_indigo":    (0.18, 0.24, 0.36),
    "ink_indigo":      (0.05, 0.06, 0.12),
    "heart_gold":      (1.00, 0.78, 0.24),
    "lantern_amber":   (1.00, 0.68, 0.22),
    "rain_blue":       (0.14, 0.22, 0.38),
}

# Spatial architecture & robot geometry contract (ALL objects strictly flush on Z=0 catwalk or shafts!)
STAGE_CONTRACT = {
    "catwalk_z": 0.0,
    "catwalk_x": (-3.6, 3.6),
    "catwalk_y": (-3.0, 1.8),
    "railing_y": 1.75,
    "clock_wall_y": 4.20,
    "clock_center": (0.0, 4.20, 2.35),
    "clock_radius": 2.30,
    "lantern_pos": (0.72, -0.35, 0.0),
    "oilcan_pos": (-0.65, -0.25, 0.0),
    "wrench_pos": (-0.15, -0.45, 0.0),
}

ROBOT_CONTRACT = {
    "height_m": 1.12,
    "foot_z": 0.0,
    "chest_center_local_z": 0.63,
    "eye_local_z": 0.94,
    "chest_hatch_radius": 0.155,
    "act1_stand_pos": (-0.18, 0.62, 0.0),   # Facing +Y toward the hero pinion socket!
    "act4_rest_pos": (1.72, 1.08, 0.0),     # 背靠右侧齿轮井护沿 (Y=1.40) 与右下青铜巨轮 Gear_Giant_3
}

# Mathematically exact interlocking gear train (ALL primary precision gears in Y = 1.28 m!)
# Pitch radius R = module * teeth / 2. Exact meshing distance D_ij = R_i + R_j.
GEAR_MODULE_FINE = 0.024
GEAR_MODULE_GIANT = 0.056

def _mesh_pos(base_xy, r_base, r_other, angle_deg):
    rad = math.radians(angle_deg)
    d = r_base + r_other
    return (round(base_xy[0] + d * math.cos(rad), 5), round(base_xy[1] + d * math.sin(rad), 5))

_HERO_XZ = (0.0, 0.86)
_R_HERO = GEAR_MODULE_FINE * 10 / 2.0      # 0.120 m (fits neatly inside 0.31 m chest hatch!)
_R_A = GEAR_MODULE_FINE * 32 / 2.0         # 0.384 m
_R_B = GEAR_MODULE_FINE * 34 / 2.0         # 0.408 m
_R_C = GEAR_MODULE_FINE * 26 / 2.0         # 0.312 m
_A_XZ = _mesh_pos(_HERO_XZ, _R_HERO, _R_A, 152.0)
_B_XZ = _mesh_pos(_HERO_XZ, _R_HERO, _R_B, 26.0)
_C_XZ = _mesh_pos(_B_XZ, _R_B, _R_C, -48.0)

# Giant background cathedral gears (Y = 1.62 m, coaxial to B driving huge sweeping bronze wheels!)
_R_G1 = GEAR_MODULE_GIANT * 20 / 2.0       # 0.560 m (coaxial behind B)
_R_G2 = GEAR_MODULE_GIANT * 28 / 2.0       # 0.784 m (huge right-upper cathedral wheel)
_R_G3 = GEAR_MODULE_GIANT * 24 / 2.0       # 0.672 m (lower-right leaning wheel near catwalk!)
_G1_XZ = _B_XZ
_G2_XZ = _mesh_pos(_G1_XZ, _R_G1, _R_G2, 18.0)
_G3_XZ = _mesh_pos(_G2_XZ, _R_G2, _R_G3, -72.0)

# Left foreground decorative giant gear (Y = 1.62 m, meshed to coaxial A)
_R_GL1 = GEAR_MODULE_GIANT * 18 / 2.0      # 0.504 m (coaxial behind A)
_R_GL2 = GEAR_MODULE_GIANT * 26 / 2.0      # 0.728 m (huge left cathedral wheel)
_GL1_XZ = _A_XZ
_GL2_XZ = _mesh_pos(_GL1_XZ, _R_GL1, _R_GL2, 165.0)

GEARS_CONTRACT = {
    "plane_fine_y": 1.28,
    "plane_giant_y": 1.62,
    "hero_socket_xyz": (_HERO_XZ[0], 1.28, _HERO_XZ[1]),
    "hero_heart_radius_pitch": _R_HERO,
    "hero_heart_teeth": 10,
    "gears": [
        {"name": "Gear_HeroPinion", "x": _HERO_XZ[0], "y": 1.28, "z": _HERO_XZ[1], "teeth": 10, "module": GEAR_MODULE_FINE, "thickness": 0.11, "dir": 1.0,  "ratio": 1.0, "breakable": True},
        {"name": "Gear_Fine_A",     "x": _A_XZ[0],    "y": 1.28, "z": _A_XZ[1],    "teeth": 32, "module": GEAR_MODULE_FINE, "thickness": 0.10, "dir": -1.0, "ratio": 10.0 / 32.0, "breakable": False},
        {"name": "Gear_Fine_B",     "x": _B_XZ[0],    "y": 1.28, "z": _B_XZ[1],    "teeth": 34, "module": GEAR_MODULE_FINE, "thickness": 0.10, "dir": -1.0, "ratio": 10.0 / 34.0, "breakable": False},
        {"name": "Gear_Fine_C",     "x": _C_XZ[0],    "y": 1.28, "z": _C_XZ[1],    "teeth": 26, "module": GEAR_MODULE_FINE, "thickness": 0.09, "dir": 1.0,  "ratio": 10.0 / 26.0, "breakable": False},
        {"name": "Gear_Giant_1",    "x": _G1_XZ[0],   "y": 1.62, "z": _G1_XZ[1],   "teeth": 20, "module": GEAR_MODULE_GIANT, "thickness": 0.14, "dir": -1.0, "ratio": 10.0 / 34.0, "breakable": False},
        {"name": "Gear_Giant_2",    "x": _G2_XZ[0],   "y": 1.62, "z": _G2_XZ[1],   "teeth": 28, "module": GEAR_MODULE_GIANT, "thickness": 0.16, "dir": 1.0,  "ratio": (10.0 / 34.0) * (20.0 / 28.0), "breakable": False},
        {"name": "Gear_Giant_3",    "x": _G3_XZ[0],   "y": 1.62, "z": _G3_XZ[1],   "teeth": 24, "module": GEAR_MODULE_GIANT, "thickness": 0.15, "dir": -1.0, "ratio": (10.0 / 34.0) * (20.0 / 24.0), "breakable": False},
        {"name": "Gear_Giant_L1",   "x": _GL1_XZ[0],  "y": 1.62, "z": _GL1_XZ[1],  "teeth": 18, "module": GEAR_MODULE_GIANT, "thickness": 0.13, "dir": -1.0, "ratio": 10.0 / 32.0, "breakable": False},
        {"name": "Gear_Giant_L2",   "x": _GL2_XZ[0],  "y": 1.62, "z": _GL2_XZ[1],  "teeth": 26, "module": GEAR_MODULE_GIANT, "thickness": 0.15, "dir": 1.0,  "ratio": (10.0 / 32.0) * (18.0 / 26.0), "breakable": False},
    ],
}

CITY_CONTRACT = {
    "y_range": (16.0, 96.0),
    "base_z": -14.0,
    "skyline_top_z": 1.65,     # Sits cleanly in lower half of the arched clock window!
    "districts": 4,            # 4 radial/depth blackout & rekindle wave districts
}


def set_bsdf(bsdf, name: str, val) -> bool:
    aliases = {
        "Specular": "Specular IOR Level",
        "Clearcoat": "Coat Weight",
        "Subsurface": "Subsurface Weight",
        "Transmission": "Transmission Weight",
    }
    target = name if name in bsdf.inputs else aliases.get(name, name)
    if target in bsdf.inputs:
        bsdf.inputs[target].default_value = val
        return True
    return False
