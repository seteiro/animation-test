#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""render_film.py — 《抢救金勾大作战》v2 多模式渲染管线。

模式：
  preview-cpu     纯 CPU Cycles 渲染 STORYBOARD_FRAMES 8 帧 480×270 16spp，拼 4×2 故事板
  render-scripts  生成 Windows RTX 5070 Ti OptiX / 本机 Metal 生产脚本（不渲染）
  mux             用 film_spec.FFMPEG_BIN 封装高质量 H.264/AAC MP4
"""
from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import film_spec as FS  # noqa: E402


WIN_RENDER_SCRIPT = r'''# -*- coding: utf-8 -*-
"""Blender 后台生产渲染：OptiX 优先、CUDA 回退；原子写帧与断点续渲。"""
import argparse
import os
import sys
import time

import bpy


def log(message):
    print("[render_win5070ti_optix] %s" % message, flush=True)


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    parser = argparse.ArgumentParser(description="Christmas is Saved v2 Cycles GPU production renderer")
    parser.add_argument("--start", type=int, default=None)
    parser.add_argument("--end", type=int, default=None)
    parser.add_argument("--outdir", default="//frames")
    parser.add_argument("--samples", type=int, default=64)
    parser.add_argument("--backend", choices=("auto", "optix", "cuda", "metal"), default="auto")
    return parser.parse_args(argv)


def enable_gpu_backend(scene, requested):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    if requested == "optix":
        candidates = ["OPTIX"]
    elif requested == "cuda":
        candidates = ["CUDA"]
    elif requested == "metal":
        candidates = ["METAL"]
    else:
        candidates = ["OPTIX", "CUDA"] if os.name == "nt" else ["METAL"]

    errors = []
    for backend in candidates:
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
            devices = list(prefs.devices or [])
            usable = [device for device in devices if device.type == backend]
            if not usable:
                errors.append("%s: no device" % backend)
                continue
            for device in devices:
                device.use = device.type == backend
            scene.cycles.device = "GPU"
            log("GPU backend=%s devices=%s" % (backend, [device.name for device in usable]))
            return backend
        except Exception as exc:
            errors.append("%s: %s" % (backend, exc))
    raise RuntimeError("No requested GPU backend available: %s" % " | ".join(errors))


def camera_for_frame(scene, frame):
    scene.frame_set(frame)
    camera = scene.camera
    for marker in scene.timeline_markers:
        if marker.frame <= frame and marker.camera is not None:
            camera = marker.camera
    scene.camera = camera
    return camera


def main():
    args = parse_args()
    scene = bpy.context.scene
    enable_gpu_backend(scene, args.backend)

    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.render.fps_base = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True

    cycles = scene.cycles
    cycles.samples = max(1, int(args.samples))
    cycles.use_adaptive_sampling = True
    cycles.adaptive_min_samples = 24
    cycles.adaptive_threshold = 0.01
    cycles.max_bounces = 8
    cycles.use_denoising = True
    cycles.denoiser = "OPENIMAGEDENOISE"
    cycles.denoising_use_gpu = True

    start = max(scene.frame_start, int(args.start if args.start is not None else scene.frame_start))
    end = min(scene.frame_end, int(args.end if args.end is not None else scene.frame_end))
    if end < start:
        raise ValueError("--end must be >= --start")

    outdir = bpy.path.abspath(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    total = end - start + 1
    completed = 0
    started = time.perf_counter()
    log("range=%d..%d samples=%d outdir=%s" % (start, end, cycles.samples, outdir))

    for frame in range(start, end + 1):
        frame_started = time.perf_counter()
        final_path = os.path.join(outdir, "frame_%04d.png" % frame)
        if os.path.isfile(final_path) and os.path.getsize(final_path) > 50 * 1024:
            completed += 1
            log("frame %04d skipped: valid resume file (%d bytes)" %
                (frame, os.path.getsize(final_path)))
            continue

        camera_for_frame(scene, frame)
        temp_path = os.path.join(outdir, ".tmp_frame_%04d.png" % frame)
        if os.path.exists(temp_path):
            os.remove(temp_path)
        scene.render.filepath = temp_path
        bpy.ops.render.render(write_still=True)
        if not os.path.isfile(temp_path) or os.path.getsize(temp_path) <= 50 * 1024:
            raise RuntimeError("frame %04d render output missing or <=50KB: %s" % (frame, temp_path))
        os.replace(temp_path, final_path)
        completed += 1

        elapsed = time.perf_counter() - frame_started
        overall = time.perf_counter() - started
        average = overall / max(1, completed)
        remaining = max(0, total - completed) * average
        log("frame %04d done in %.2fs | ETA %.1fs | %d/%d | %d bytes" %
            (frame, elapsed, remaining, completed, total, os.path.getsize(final_path)))

    log("render complete: %d frames in %.2fs" % (total, time.perf_counter() - started))


if __name__ == "__main__":
    main()
'''

PREVIEW_RENDER_SCRIPT = r'''# -*- coding: utf-8 -*-
"""临时纯 CPU 故事板渲染驱动；由 render_film.py 在 /tmp 中生成。"""
import os
import bpy


def camera_for_frame(scene, frame):
    scene.frame_set(frame)
    camera = scene.camera
    for marker in scene.timeline_markers:
        if marker.frame <= frame and marker.camera is not None:
            camera = marker.camera
    scene.camera = camera
    return camera


def main():
    scene = bpy.context.scene
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "NONE"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_use_gpu = False
    scene.cycles.max_bounces = 8
    scene.render.resolution_x = 480
    scene.render.resolution_y = 270
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    outdir = os.environ["STEP5_PREVIEW_DIR"]
    frames = __STORYBOARD_FRAMES__
    for index, frame in enumerate(frames, 1):
        camera = camera_for_frame(scene, frame)
        scene.render.filepath = os.path.join(outdir, "preview_%04d.png" % frame)
        print("[preview-cpu] %d/%d frame=%d camera=%s" %
              (index, len(frames), frame, camera.name if camera else "NONE"), flush=True)
        bpy.ops.render.render(write_still=True)
    print("[preview-cpu] all 8 frames complete", flush=True)


if __name__ == "__main__":
    main()
'''

WIN_POWERSHELL_SCRIPT = r'''# Christmas is Saved v2 — Windows RTX 5070 Ti OptiX one-click production render
# All project files and outputs are pinned to E:\stepfun_christmas_v2_step5
param(
    [int]$Start = 1,
    [int]$End = 720,
    [int]$Samples = 64,
    [string]$OutDir = 'E:\stepfun_christmas_v2_step5\frames'
)

$ErrorActionPreference = 'Stop'
$Root = 'E:\stepfun_christmas_v2_step5'
$Blender = 'E:\tools\blender-4.3.2-windows-x64\blender.exe'
$Blend = Join-Path $Root 'stepfun_christmas_v2_short.blend'
$RenderScript = Join-Path $Root 'output\render_win5070ti_optix.py'

Set-Location $Root
if (-not (Test-Path $Blender)) { throw "Blender not found: $Blender" }
if (-not (Test-Path $Blend)) { throw "Blend not found: $Blend" }
if (-not (Test-Path $RenderScript)) { throw "Render script not found: $RenderScript" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Write-Host "Christmas is Saved v2 GPU render: frames $Start..$End, samples $Samples"
Write-Host "Output: $OutDir"
& $Blender -b $Blend -P $RenderScript -- --backend auto --start $Start --end $End --samples $Samples --outdir $OutDir
exit $LASTEXITCODE
'''

LOCAL_METAL_SCRIPT = r'''#!/usr/bin/env bash
# macOS Metal backup renderer. GPU is used only when this script is explicitly run.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BLENDER="${BLENDER_BIN:-/Applications/Blender.app/Contents/MacOS/Blender}"
BLEND="${BLEND_PATH:-$ROOT/stepfun_christmas_v2_short.blend}"
RENDER_SCRIPT="$ROOT/output/render_win5070ti_optix.py"
OUTDIR="${OUTDIR:-$ROOT/frames}"

if [[ ! -x "$BLENDER" ]]; then
  echo "Blender not found: $BLENDER" >&2
  exit 1
fi
if [[ ! -f "$BLEND" ]]; then
  echo "Blend not found: $BLEND" >&2
  exit 1
fi
mkdir -p "$OUTDIR"
exec "$BLENDER" -b "$BLEND" -P "$RENDER_SCRIPT" -- --backend metal --outdir "$OUTDIR" "$@"
'''


def render_scripts():
    os.makedirs(FS.OUTPUT_DIR, exist_ok=True)
    targets = {
        os.path.join(FS.OUTPUT_DIR, "render_win5070ti_optix.py"): WIN_RENDER_SCRIPT,
        os.path.join(FS.OUTPUT_DIR, "render_win5070ti_optix.ps1"): WIN_POWERSHELL_SCRIPT,
        os.path.join(FS.OUTPUT_DIR, "render_local_metal.sh"): LOCAL_METAL_SCRIPT,
    }
    for path, content in targets.items():
        Path(path).write_text(textwrap.dedent(content).lstrip(), encoding="utf-8")
        print("[render-scripts] wrote %s" % path, flush=True)
    os.chmod(os.path.join(FS.OUTPUT_DIR, "render_local_metal.sh"), 0o755)
    print("[render-scripts] no GPU render was triggered", flush=True)


def _font(size, bold=False):
    from PIL import ImageFont
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial.ttf",
    ]
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _shot_label(frame):
    for shot in FS.SHOTS:
        if shot["start"] <= frame <= shot["end"]:
            words = shot["name"].split("_", 1)
            number = words[0].replace("Shot", "SHOT")
            title = words[1].replace("_", " ") if len(words) > 1 else shot["desc"]
            return number, title
    return "SHOT", "Storyboard"


def compose_storyboard(frame_paths, output_path):
    from PIL import Image, ImageDraw

    tile_w, tile_h = 960, 540
    sheet = Image.new("RGB", (tile_w * 4, tile_h * 2), (10, 16, 28))
    draw = ImageDraw.Draw(sheet, "RGBA")
    label_font = _font(24, bold=True)
    small_font = _font(19)
    accent = (245, 184, 26, 255)
    teal = (20, 200, 178, 255)

    for index, ((frame, label), path) in enumerate(zip(FS.STORYBOARD_FRAMES, frame_paths)):
        col, row = index % 4, index // 4
        x0, y0 = col * tile_w, row * tile_h
        image = Image.open(path).convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        sheet.paste(image, (x0, y0))

        overlay = Image.new("RGBA", (tile_w, tile_h), (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)
        overlay_draw.rounded_rectangle((14, 14, 350, 62), radius=10, fill=(5, 10, 20, 205))
        overlay_draw.rounded_rectangle((14, tile_h - 70, tile_w - 14, tile_h - 14),
                                       radius=10, fill=(5, 10, 20, 215))
        overlay_draw.rectangle((14, 66, 126, 70), fill=teal)
        overlay_draw.rectangle((14, tile_h - 74, 220, tile_h - 70), fill=accent)
        sheet.paste(overlay, (x0, y0), overlay)

        shot_number, shot_title = _shot_label(frame)
        seconds = (frame - 1) / float(FS.FPS)
        draw.text((x0 + 30, y0 + 23), "f%03d  ·  %.1fs" % (frame, seconds),
                  font=label_font, fill=(255, 255, 255, 255))
        draw.text((x0 + 30, y0 + tile_h - 57), "%s  ·  %s" % (shot_number, shot_title),
                  font=small_font, fill=(255, 240, 199, 255))
        draw.text((x0 + tile_w - 250, y0 + 24), label.split("_", 1)[0],
                  font=small_font, fill=(245, 184, 26, 255))

    for col in range(1, 4):
        draw.line((col * tile_w, 0, col * tile_w, sheet.height), fill=(245, 184, 26, 150), width=2)
    draw.line((0, tile_h, sheet.width, tile_h), fill=(245, 184, 26, 150), width=2)
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    sheet.save(output_path, optimize=True)
    print("[preview-cpu] storyboard saved: %s (%dx%d)" %
          (output_path, sheet.width, sheet.height), flush=True)


def preview_cpu(blend_path):
    if not os.path.isfile(blend_path):
        raise FileNotFoundError("Blend file not found: %s. Run build_film.py first." % blend_path)
    from PIL import Image  # noqa: F401  提前检查宿主 PIL 可用性
    output_path = os.path.join(FS.OUTPUT_DIR, "storyboard_sheet.png")
    frames = [frame for frame, _ in FS.STORYBOARD_FRAMES]
    with tempfile.TemporaryDirectory(prefix="stepfun_christmas_v2_storyboard_") as tempdir:
        driver = os.path.join(tempdir, "preview_cpu_driver.py")
        script = textwrap.dedent(PREVIEW_RENDER_SCRIPT).lstrip().replace(
            "__STORYBOARD_FRAMES__", repr(frames))
        Path(driver).write_text(script, encoding="utf-8")
        env = dict(os.environ)
        env["STEP5_PREVIEW_DIR"] = tempdir
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        command = [FS.BLENDER_BIN, "-b", blend_path, "-P", driver]
        print("[preview-cpu] %s" % shlex.join(command), flush=True)
        subprocess.run(command, check=True, env=env)
        frame_paths = [os.path.join(tempdir, "preview_%04d.png" % frame) for frame in frames]
        missing = [path for path in frame_paths if not os.path.isfile(path)]
        if missing:
            raise RuntimeError("Missing preview frames: %s" % missing)
        compose_storyboard(frame_paths, output_path)
    return output_path


def mux():
    frames = os.path.join(FS.PROJECT_ROOT, "frames", "frame_%04d.png")
    soundtrack = FS.SOUNDTRACK_WAV
    output = os.path.join(FS.OUTPUT_DIR, "stepfun_christmas_v2_30s.mp4")
    if not os.path.isfile(os.path.join(FS.PROJECT_ROOT, "frames", "frame_0001.png")):
        raise FileNotFoundError("frames/frame_0001.png not found; render frames first")
    if not os.path.isfile(soundtrack):
        raise FileNotFoundError("Soundtrack not found: %s" % soundtrack)
    if not os.path.isfile(FS.FFMPEG_BIN):
        raise FileNotFoundError("FFmpeg not found: %s" % FS.FFMPEG_BIN)
    os.makedirs(FS.OUTPUT_DIR, exist_ok=True)
    command = [
        FS.FFMPEG_BIN, "-y", "-framerate", str(FS.FPS), "-start_number", "1", "-i", frames,
        "-i", soundtrack, "-c:v", "libx264", "-preset", "slow", "-crf", "19",
        "-maxrate", "16M", "-bufsize", "32M", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", "30",
        "-movflags", "+faststart", output,
    ]
    print("[mux] %s" % shlex.join(command), flush=True)
    subprocess.run(command, check=True)
    print("[mux] saved: %s" % output, flush=True)
    return output


def main():
    parser = argparse.ArgumentParser(description="Christmas is Saved v2 multi-mode render pipeline")
    parser.add_argument("--mode", required=True, choices=("preview-cpu", "render-scripts", "mux"))
    parser.add_argument("--blend", default=FS.BLEND_PATH, help="preview-cpu 使用的 .blend 路径")
    args = parser.parse_args()
    if args.mode == "render-scripts":
        render_scripts()
    elif args.mode == "preview-cpu":
        preview_cpu(os.path.abspath(args.blend))
    else:
        mux()


if __name__ == "__main__":
    main()
