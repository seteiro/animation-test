"""Headless Blender VSE encoder: converts a frame range of PNGs into near-lossless H.264 MP4 (CRF 14 / HIGHEST).

Works identically on Windows (win-5070ti-remote, no external ffmpeg required) and Linux (OpenI).
Usage:
  blender --background --factory-startup --python encode_frames_vse.py -- <frames_dir> <start_frame> <end_frame> <out_mp4>
"""
from __future__ import annotations

import sys
from pathlib import Path

import bpy


def encode_range(frames_dir: Path, start_f: int, end_f: int, out_mp4: Path, fps: int = 24) -> None:
    expected = [frames_dir / f"frame_{f:04d}.png" for f in range(start_f, end_f + 1)]
    missing = [p.name for p in expected if not p.is_file() or p.stat().st_size < 50_000]
    if missing:
        raise RuntimeError(f"Cannot encode {out_mp4.name}: missing/corrupt {len(missing)} frames (first: {missing[:5]})")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.sequence_editor_create()
    seq = scene.sequence_editor

    strip = seq.sequences.new_image(
        name="FRAMES",
        filepath=str(expected[0]),
        channel=1,
        frame_start=1,
    )
    for p in expected[1:]:
        strip.elements.append(p.name)

    count = end_f - start_f + 1
    scene.frame_start = 1
    scene.frame_end = count
    scene.render.fps = fps
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 804
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0

    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    scene.render.ffmpeg.gopsize = 12
    scene.render.ffmpeg.audio_codec = "NONE"

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out_mp4)
    bpy.ops.render.render(animation=True)
    print(f"VSE_ENCODE_OK: {out_mp4} ({out_mp4.stat().st_size / (1024*1024):.2f} MB, {count} frames)", flush=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1 :]
    encode_range(Path(argv[0]), int(argv[1]), int(argv[2]), Path(argv[3]))
