#!/usr/bin/env python3
"""Frozen contract for MiniMax-M4 30s Pixar 3D Comedy Short:
《鹈鹕被液压机按成圣诞 PCB》 (1920x1080, 30fps, 900 frames, ZERO on-screen text/subtitles).
"""
import os

WORK_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = WORK_DIR
SRC_DIR = os.path.join(WORK_DIR, "src")
OUT_DIR = os.path.join(WORK_DIR, "output")
KEYFRAMES_DIR = os.path.join(WORK_DIR, "keyframes")

# Hardware PCB assets live in the companion hardware repo:
#   https://github.com/seteiro/hardware-test/tree/main/pcb/02-xmas-pelican-bike-light/build
# Override with XMAS_PELICAN_HARDWARE_DIR or place files in ./assets/.
def _resolve_hardware_dir():
    env_dir = os.environ.get("XMAS_PELICAN_HARDWARE_DIR", "").strip()
    if env_dir:
        return env_dir
    for cand in (
        os.path.join(WORK_DIR, "assets"),
        os.path.normpath(os.path.join(WORK_DIR, "..", "..", "..", "hardware-test", "pcb", "02-xmas-pelican-bike-light", "build")),
    ):
        if os.path.isfile(os.path.join(cand, "xmas_pelican.glb")):
            return cand
    return os.path.join(WORK_DIR, "assets")

ASSETS_DIR = _resolve_hardware_dir()

REAL_PCB_GLB = os.path.join(ASSETS_DIR, "xmas_pelican.glb")
MANIFEST_JSON = os.path.join(ASSETS_DIR, "components_manifest.json")
REF_ISO_PNG = os.path.join(ASSETS_DIR, "iso.png")
REF_TOP_PNG = os.path.join(ASSETS_DIR, "top.png")
REF_DESIGN_PNG = os.path.join(ASSETS_DIR, "reference_design.png")

BLEND_PATH = os.path.join(WORK_DIR, "xmas_pelican_m4.blend")
AUDIO_WAV = os.path.join(OUT_DIR, "xmas_pelican_30s.wav")
FINAL_MP4 = os.path.join(WORK_DIR, "xmas_pelican_comedy_30s_m4.mp4")

# Video & timeline contract
WIDTH = 1920
HEIGHT = 1080
FPS = 30
FRAME_START = 1
FRAME_END = 900
DURATION_SEC = 30.0

# 5-Act frame boundaries (strict beat alignment)
ACTS = {
    "act1_entrance": (1, 180),      # 0.0s - 6.0s: smug ride in, wheelie, smug grin + bouncy pom-pom
    "act2_shadow":   (181, 330),    # 6.0s - 11.0s: lights dim, huge shadow, screech brake, look up, press enters, tremble
    "act3_smash":    (331, 450),    # 11.0s - 15.0s: 0.4s beat (331..342), SLAM at f343..352, camera shake, flying SMD/solder, sparks + white rosin smoke
    "act4_reveal":   (451, 660),    # 15.0s - 22.0s: PSSSSHT press rises (451..510), hard-cut real xmas_pelican.glb revealed flat on bench, smooth push-in 3/4 macro
    "act5_poweron":  (661, 900),    # 22.0s - 30.0s: warm->cozy Christmas night blue, USB-C plugs into J1 (f705..735, CLICK @735), LDR cap covers LDR1 (f745..775), DING! @780 all LEDs ignite & blink, gentle orbit finish
}

# Exact key beats (frames @ 30fps)
BEATS = {
    "ride_in_start": 1,
    "wheelie_peak": 90,
    "wheelie_land": 122,
    "smug_grin": 145,
    "shadow_enter": 181,
    "brake_screech": 205,
    "look_up_peak": 255,
    "press_visible": 260,
    "tremble_peak": 315,
    "comedic_pause_end": 342,   # 0.4s pause (12 frames) from 331..342
    "press_slam_impact": 350,   # THUD! + camera shake + sparks + smoke + flying SMD
    "pcb_swap_frame": 351,      # While press ram fully covers pelican/bike (351..450), swap 3D pelican -> real PCB!
    "press_lift_start": 451,    # PSSSSHT!
    "press_exit_top": 515,
    "reveal_macro_peak": 540,
    "night_shift_start": 661,
    "usbc_slide_start": 690,
    "usbc_click": 735,          # CLICK!
    "ldr_cap_start": 745,
    "ldr_cap_seat": 775,
    "magic_ding_leds_on": 780,  # DING! All LEDs ignite + bloom + volumetric headlight beam
    "finale_end": 900,
}

# Mandatory 6 QA keyframes
QA_KEYFRAMES = [90, 260, 370, 540, 740, 860]

# Real-world workbench scale (meters): tabletop top surface is strictly Z = 0.000
BENCH_Z = 0.0
BENCH_WIDTH = 1.20
BENCH_DEPTH = 0.72

# Measured raw world bounding box of build/xmas_pelican.glb upon direct glTF import:
#   X: [0.081053, 0.212581] -> width = 0.131528 m, center = 0.146817
#   Y: [-0.157490, -0.049395] -> depth = 0.108095 m, center = -0.103443
#   Z: [-0.003345, +0.013195] -> PCB top ~+0.0016, B.Cu components bottom = -0.003345
PCB_RAW_CENTER_XY = (0.146817, -0.103443)
PCB_RAW_MIN_Z = -0.003345
PCB_SIZE_M = (0.131528, 0.108095, 0.016540)

# To center the real PCB flat face-up at world (0, 0, BENCH_Z) with bottom-most B.Cu resting cleanly on Z=0:
PCB_OFFSET_WORLD = (-0.146817, 0.103443, 0.003350)

def manifest_mm_to_world_xy(x_mm: float, y_mm: float):
    """Map components_manifest.json (x_mm, y_mm) -> centered world (X, Y) in meters."""
    return (x_mm / 1000.0 + PCB_OFFSET_WORLD[0], -y_mm / 1000.0 + PCB_OFFSET_WORLD[1])

# Exact centered world (X, Y, Z_top_approx) of key active components on the real PCB (scale = 1.0):
PCB_COMPONENTS_WORLD = {
    "D1":   (*manifest_mm_to_world_xy(172.73, 102.50), 0.0125),  # 5mm Cool White headlight (steady)
    "D2":   (*manifest_mm_to_world_xy(86.73,   97.80), 0.0125),  # 5mm Deep Red taillight (steady)
    "D3":   (*manifest_mm_to_world_xy(119.044773, 70.227384), 0.0058),  # 0805 Red hat LED (Phase A)
    "D4":   (*manifest_mm_to_world_xy(132.150041, 60.351856), 0.0058),  # 0805 Green hat LED (Phase B)
    "D5":   (*manifest_mm_to_world_xy(148.000472, 56.104746), 0.0058),  # 0805 Warm White hat LED (Phase A)
    "D6":   (*manifest_mm_to_world_xy(100.60,  83.80), 0.0058),  # 0805 Red pom-pom LED (Phase B)
    "LDR1": (*manifest_mm_to_world_xy(129.46,  97.00), 0.0085),  # Golden chest LDR light sensor
    "J1":   (*manifest_mm_to_world_xy(90.50,  108.35), 0.0018),  # B.Cu USB-C receptacle (opening faces -Y!)
}

# 3D Pelican + Chrome Bike footprint contract (aligned 1:1 with real PCB silhouette, facing +X right!):
#   When centered at (0, 0, BENCH_Z), overall length X ~ 0.134m (wheel centers ~ x=-0.036, +0.038, r=0.025m),
#   standing height Z ~ 0.122m (including Santa hat), thickness Y ~ 0.056m, wheel bottoms strictly Z = 0.000!
HERO_CONTRACT = {
    "rig_name": "PelicanBike_Rig",
    "collection": "Hero_Pelican_Bike",
    "wheel_radius": 0.0255,
    "rear_wheel_x": -0.034,
    "front_wheel_x": 0.038,
    "target_length_x": 0.135,
    "target_height_z": 0.122,
    "center_stop_pos": (0.0, 0.0, 0.0),
    "entrance_start_x": -0.34,
}

# Hydraulic press ram contract (sized cleanly to completely cover the 0.135m x 0.11m pelican+bike footprint)
PRESS_CONTRACT = {
    "root_name": "HydraulicPress_Root",
    "ram_size_xyz": (0.200, 0.160, 0.048),  # heavy brushed-steel + dark-green industrial PCB press head
    "parked_z": 0.340,                       # completely out of frame above
    "hover_z": 0.175,                        # looming ominously at top of frame in Act 2
    "slam_z": 0.000,                         # bottom face slams flat on BENCH_Z = 0.000 at f350!
}
