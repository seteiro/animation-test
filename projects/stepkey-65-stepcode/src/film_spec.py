"""Single frozen source of truth for STEP-KEY 65.

All geometry is authored in metres in an orthogonal local frame.  The only
global tilt is applied later to Keyboard_Root by build_film.py.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

FPS = 24
FRAME_START = 1
FRAME_END = 576
DURATION_SECONDS = 24.0
RESOLUTION = (1920, 1080)
QA_RESOLUTION = (960, 540)
QA_FRAMES = (60, 185, 250, 390, 500, 560)
QA_SPP = 16
QA_VERSION = "v3"

UNIT = 0.01905
BOARD_WIDTH = 0.330
BOARD_DEPTH = 0.120
BOARD_HEIGHT = 0.032
ROOT_TILT_DEGREES = 5.0
ROOT_TILT_RADIANS = math.radians(ROOT_TILT_DEGREES)
ROOT_Z = (BOARD_DEPTH * 0.5) * math.sin(ROOT_TILT_RADIANS)

PCB_SIZE = (0.318, 0.108, 0.0016)
PCB_REST_Z = 0.0122
PCB_FLOAT_Z = 0.073
PCB_TOP_Z = PCB_REST_Z + PCB_SIZE[2] * 0.5
SWITCH_PLATE_BOTTOM_Z = PCB_TOP_Z
SWITCH_PLATE_THICKNESS = 0.0015
SWITCH_PLATE_HOLE_WIDTH = 0.0162
SWITCH_PLATE_HOLE_DEPTH = 0.0162
SWITCH_REST_Z = 0.0140
SWITCH_FLOAT_Z = 0.118
SWITCH_HEIGHT = 0.0105
KEYCAP_CLEARANCE = 0.000005
KEYCAP_REST_Z = SWITCH_REST_Z + SWITCH_HEIGHT + KEYCAP_CLEARANCE
KEYCAP_FLOAT_Z = 0.188
KEYCAP_HEIGHT = 0.0082
HERO_KEYCAP_HEIGHT = 0.0092
HERO_PRESS_MM = 4.0
HERO_PRESS_METRES = HERO_PRESS_MM / 1000.0

SHOT_RANGES = ((1, 144), (145, 312), (313, 456), (457, 576))
PCB_LAND_START, PCB_LAND_END = 145, 170
SWITCH_PRESS_START, SWITCH_PRESS_END = 170, 204
KEYCAP_LAND_START, KEYCAP_LAND_END = 205, 296
LED_WAVE_START, LED_WAVE_END = 316, 385
KNOB_TURN_START, KNOB_TURN_END = 368, 436
HERO_FALL_START, HERO_FALL_END = 460, 480
HERO_PRESS_START, HERO_PRESS_BOTTOM, HERO_REBOUND_END = 496, 504, 512
FINAL_WAVE_START, FINAL_WAVE_END = 504, 552

AMBER = (1.0, 0.384, 0.050)
AMBER_HEX = "#FF9E3D"
VIOLET = (0.404, 0.259, 0.850)
VIOLET_HEX = "#A78BFA"


@dataclass(frozen=True)
class KeySpec:
    row: int
    index: int
    uid: str
    name: str
    width_u: float
    x: float
    y: float
    hero: bool = False


def _row(names, widths, row):
    if len(names) != len(widths):
        raise ValueError(f"row {row} key/width mismatch")
    total_u = sum(widths)
    cursor = -8.0 * UNIT
    out = []
    for i, (name, width) in enumerate(zip(names, widths)):
        centre = cursor + width * UNIT * 0.5
        uid = f"R{row}K{i:02d}"
        out.append(KeySpec(row, i, uid, name, width, centre, (2 - row) * UNIT, name == "Enter"))
        cursor += width * UNIT
    if abs(total_u - 16.0) > 1e-9 and row != 0:
        raise ValueError(f"row {row} is {total_u}u, expected 16u")
    return out


_LAYOUT = [
    _row(
        ["Esc", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "Backspace"],
        [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2],
        0,
    ),
    _row(
        ["Tab", "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]", "\\", "Home"],
        [1.5, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.5, 1],
        1,
    ),
    _row(
        ["Caps", "A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'", "Enter", "PgUp"],
        [1.75, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.25, 1],
        2,
    ),
    _row(
        ["Shift", "Z", "X", "C", "V", "B", "N", "M", ",", ".", "/", "Shift", "Up", "PgDn"],
        [2.25, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.75, 1, 1],
        3,
    ),
    _row(
        ["Ctrl", "Win", "Alt", "Space", "Alt", "Fn", "Ctrl", "Left", "Down", "Right"],
        [1.25, 1.25, 1.25, 6.25, 1, 1, 1, 1, 1, 1],
        4,
    ),
]

KEYS = tuple(key for row in _LAYOUT for key in row)
if len(KEYS) != 67:
    raise AssertionError(f"layout must contain 67 keys, got {len(KEYS)}")

HERO_KEY = next(key for key in KEYS if key.hero)
GLASS_KEYS = tuple(key for key in KEYS if not key.hero)
DIAGONAL_KEYS = tuple(sorted(GLASS_KEYS, key=lambda k: (k.x - k.y, k.y, k.x)))
SWITCH_ORDER = tuple(sorted(KEYS, key=lambda k: (k.x + k.y, k.y, k.x)))
LED_ORDER = tuple(sorted(KEYS, key=lambda k: (k.x - k.y, k.y, k.x)))
FINAL_LED_ORDER = tuple(
    sorted(
        KEYS,
        key=lambda k: (math.hypot(k.x - HERO_KEY.x, k.y - HERO_KEY.y), k.y, k.x),
    )
)

KEYCAP_LAND_FRAMES = {
    key.uid: KEYCAP_LAND_START + round(i * (KEYCAP_LAND_END - KEYCAP_LAND_START) / (len(DIAGONAL_KEYS) - 1))
    for i, key in enumerate(DIAGONAL_KEYS)
}
SWITCH_CONTACT_FRAMES = {
    key.uid: SWITCH_PRESS_START + round(i * (SWITCH_PRESS_END - SWITCH_PRESS_START) / (len(SWITCH_ORDER) - 1))
    for i, key in enumerate(SWITCH_ORDER)
}
LED_WAVE_FRAMES = {
    key.uid: (
        LED_WAVE_START + round(i * (LED_WAVE_END - LED_WAVE_START - 18) / (len(LED_ORDER) - 1)),
        LED_WAVE_START + round(i * (LED_WAVE_END - LED_WAVE_START - 18) / (len(LED_ORDER) - 1)) + 8,
        LED_WAVE_START + round(i * (LED_WAVE_END - LED_WAVE_START - 18) / (len(LED_ORDER) - 1)) + 18,
    )
    for i, key in enumerate(LED_ORDER)
}
FINAL_WAVE_FRAMES = {
    key.uid: (
        FINAL_WAVE_START + round(i * (FINAL_WAVE_END - FINAL_WAVE_START - 16) / (len(LED_ORDER) - 1)),
        FINAL_WAVE_START + round(i * (FINAL_WAVE_END - FINAL_WAVE_START - 16) / (len(LED_ORDER) - 1)) + 7,
        FINAL_WAVE_START + round(i * (FINAL_WAVE_END - FINAL_WAVE_START - 16) / (len(LED_ORDER) - 1)) + 16,
    )
    for i, key in enumerate(FINAL_LED_ORDER)
}

KNOB_RATCHET_STEPS = 14
KNOB_STEP_FRAMES = tuple(
    KNOB_TURN_START + round(i * (KNOB_TURN_END - KNOB_TURN_START) / KNOB_RATCHET_STEPS)
    for i in range(KNOB_RATCHET_STEPS + 1)
)

MATERIAL_HEX = {
    "amber": AMBER_HEX,
    "violet": VIOLET_HEX,
    "champagne": "#C9A66B",
    "brass": "#B8893E",
    "copper": "#B96532",
    "slate": "#171A1F",
    "pc_clear": "#F4EEE4",
}

V3_MATERIAL_HEX = {
    "obsidian": "#040608",
    "champagne": "#C8B088",
    "brass": "#BFA47A",
    "titanium": "#2C3038",
    "smoked_glass": "#3A3532",
    "amber_led": "#FFB26B",
    "violet_led": "#9E86FF",
}

V3_RENDER = {
    "samples": 128,
    "use_adaptive_sampling": True,
    "adaptive_threshold": 0.008,
    "adaptive_min_samples": 48,
    "sample_clamp_direct": 10.0,
    "sample_clamp_indirect": 5.0,
    "pixel_filter_type": "BLACKMAN_HARRIS",
    "filter_width": 1.85,
    "use_animated_seed": False,
    "denoising_input_passes": "RGB_ALBEDO_NORMAL",
    "denoising_prefilter": "ACCURATE",
    "max_bounces": 8,
    "diffuse_bounces": 3,
    "glossy_bounces": 4,
    "transmission_bounces": 8,
    "transparent_max_bounces": 8,
    "volume_bounces": 2,
}

V3_SHOT3_FOCUS = (0.1550, 0.0205, 0.0265)
