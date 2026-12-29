"""Render only the six approved CPU QA frames from the saved film."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bpy

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import film_spec as spec


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--blend", default=str(ROOT_DIR / "output" / "stepkey65.blend"))
    parser.add_argument("--output", default=str(ROOT_DIR / "output" / "qa_v1"))
    parser.add_argument("--frames", default=",".join(str(frame) for frame in spec.QA_FRAMES))
    return parser.parse_args(argv)


def main():
    args = parse_args()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=args.blend)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.resolution_x = spec.QA_RESOLUTION[0]
    scene.render.resolution_y = spec.QA_RESOLUTION[1]
    scene.render.resolution_percentage = 100
    scene.cycles.samples = spec.QA_SPP
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.04
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.25
    scene.render.motion_blur_position = "START"
    frames = [int(value) for value in args.frames.split(",") if value.strip()]
    for frame in frames:
        scene.frame_set(frame)
        scene.render.filepath = str(output / f"f_{frame:04d}.png")
        bpy.ops.render.render(write_still=True)
        print(f"QA_FRAME_DONE {frame} {scene.render.filepath}")


if __name__ == "__main__":
    main()
