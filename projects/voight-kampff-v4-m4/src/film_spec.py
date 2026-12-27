"""Frozen single-source specification for Day 4: Voight-Kampff Rain-Night Interrogation Room.

24.000 s (576 frames @ 24 fps), 1920x804 (2.39:1 CinemaScope), AgX cinema photography.
Tight 4.5 x 4.2 x 3.0 m weathered room engineered around NVIDIA NVlabs/nanolize,
Poly Haven real-scanned 2K CC0 assets, procedural Cycles AgX CRT phosphor shader,
and OpenVDB curling cigarette smoke.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = PROJECT_ROOT
ASSETS_POLYHAVEN = PROJECT_ROOT / "assets" / "polyhaven"
TEXTURES_2D_DIR = PROJECT_ROOT / "assets" / "textures_2d"
SMOKE_VDB_DIR = PROJECT_ROOT / "cache" / "smoke_vdb"
OUTPUT_DIR = PROJECT_ROOT / "output"

FPS = 24
TOTAL_FRAMES = 576
DURATION_S = TOTAL_FRAMES / FPS  # 24.000 s exact
RES_X = 1920
RES_Y = 804
SHUTTER_FRAMES = 0.5  # 180-degree cinema shutter

# Room envelope (meters): X in [-2.25, +2.25], Y in [-2.10, +2.10], Z in [0.00, 3.00]
ROOM_W = 4.50
ROOM_D = 4.20
ROOM_H = 3.00
WINDOW_Y = ROOM_D / 2.0  # +2.10 m (north wall behind desk)
WINDOW_W = 2.50
WINDOW_H = 1.56
WINDOW_SILL_Z = 0.94

# Desk anchor (Poly Haven metal_office_desk: 2.00 x 0.95 x 0.79 m)
DESK_CENTER = (0.00, 0.42, 0.00)
DESK_TOP_Z = 0.79  # updated dynamically from imported mesh bounds in builder

# Hero props coordinates (tabletop reference Z = DESK_TOP_Z)
VK_ANCHOR = (-0.16, 0.42, DESK_TOP_Z)
VK_YAW_DEG = -14.0  # angled slightly toward camera / interrogator side (-Y)
ORIGAMI_UNICORN_POS = (0.46, 0.13, DESK_TOP_Z)
ORIGAMI_SHEEP_POS = (0.565, 0.175, DESK_TOP_Z)
DOSSIER_POS = (0.34, 0.34, DESK_TOP_Z + 0.0015)
ASHTRAY_POS = (0.28, 0.10, DESK_TOP_Z)
CIGARETTE_TIP_POS = (0.265, 0.095, DESK_TOP_Z + 0.034)
LAMP_HANG_POS = (0.02, 0.40, ROOM_H)
FAN_MOUNT_POS = (0.05, 0.45, ROOM_H)


@dataclass(frozen=True)
class ShotSpec:
    sid: str
    title: str
    frame_start: int
    frame_end: int
    proof_frame: int
    lens_mm: float
    fstop: float
    cam_start: tuple[float, float, float]
    cam_end: tuple[float, float, float]
    target_start: tuple[float, float, float]
    target_end: tuple[float, float, float]
    focus_start_m: float
    focus_end_m: float
    sway_amp_deg: float = 0.06


SHOTS: tuple[ShotSpec, ...] = (
    ShotSpec(
        sid="S01",
        title="Rain-Night Interrogation Room Establishing",
        frame_start=1,
        frame_end=144,
        proof_frame=60,
        lens_mm=35.0,
        fstop=2.8,
        cam_start=(-1.38, -1.28, 1.38),
        cam_end=(-1.02, -0.88, 1.31),
        target_start=(0.04, 0.56, 1.06),
        target_end=(0.02, 0.50, 1.02),
        focus_start_m=2.35,
        focus_end_m=1.78,
        sway_amp_deg=0.05,
    ),
    ShotSpec(
        sid="S02",
        title="Voight-Kampff Breathing Bellows & Smoke Cone",
        frame_start=145,
        frame_end=288,
        proof_frame=210,
        lens_mm=50.0,
        fstop=4.0,
        cam_start=(-0.86, -0.34, 1.04),
        cam_end=(-0.44, -0.44, 1.00),
        target_start=(-0.08, 0.36, 0.94),
        target_end=(-0.06, 0.35, 0.93),
        focus_start_m=1.06,
        focus_end_m=0.88,
        sway_amp_deg=0.04,
    ),
    ShotSpec(
        sid="S03",
        title="Optical Iris Scanner, Gauge & CRT Pupil Monitor",
        frame_start=289,
        frame_end=432,
        proof_frame=360,
        lens_mm=85.0,
        fstop=4.5,
        cam_start=(-0.06, -0.34, 1.03),
        cam_end=(-0.12, -0.14, 1.00),
        target_start=(-0.18, 0.36, 0.96),
        target_end=(-0.19, 0.37, 0.96),
        focus_start_m=0.72,
        focus_end_m=0.52,
        sway_amp_deg=0.03,
    ),
    ShotSpec(
        sid="S04",
        title="Origami Unicorn & Electric Sheep to Rain Window Rack Focus",
        frame_start=433,
        frame_end=576,
        proof_frame=510,
        lens_mm=50.0,
        fstop=3.2,
        cam_start=(0.56, -0.26, 0.94),
        cam_end=(0.74, -0.46, 1.02),
        target_start=(0.46, 0.24, 0.85),
        target_end=(0.30, 0.72, 1.02),
        focus_start_m=0.42,
        focus_end_m=2.45,
        sway_amp_deg=0.04,
    ),
)

PROOF_FRAMES: tuple[tuple[str, int], ...] = tuple((s.sid, s.proof_frame) for s in SHOTS)
