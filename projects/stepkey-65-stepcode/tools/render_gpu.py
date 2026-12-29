#!/usr/bin/env python3
"""Render STEP-KEY 65 with Cycles OPTIX and assemble the final MP4.

Run inside Blender, for example:
    blender -b --python tools/render_gpu.py -- --mode keyframes
    blender -b --python tools/render_gpu.py -- --mode full --start 1 --end 576

An already-open blend is used unless --blend is supplied.  With no open blend,
output/stepkey65.blend is used.  This script never saves over the input blend.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
import traceback
import zlib

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import film_spec

DEFAULT_BLEND = ROOT / "output" / "stepkey65.blend"
AUDIO_NAME = "stepkey65_24s.wav"
VIDEO_NAME = "stepkey65_24s.mp4"
SUPERSAMPLE_SIZES = {
    1.0: film_spec.RESOLUTION,
    1.25: (2400, 1350),
    1.33: (2560, 1440),
    1.5: (2880, 1620),
}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class RenderError(RuntimeError):
    """A user-facing render setup or execution failure."""


def emit(event: str, **fields) -> None:
    """Emit one machine-readable progress record."""
    print(json.dumps({"event": event, **fields}, sort_keys=True), flush=True)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="render_gpu.py",
        description="Render STEP-KEY 65 frames with Cycles OPTIX and optionally encode the film.",
    )
    parser.add_argument(
        "--mode",
        choices=("keyframes", "full"),
        required=True,
        help="keyframes renders film_spec.QA_FRAMES; full renders --start through --end.",
    )
    parser.add_argument("--start", type=int, help="First full-mode frame, inclusive (default: 1).")
    parser.add_argument("--end", type=int, help="Last full-mode frame, inclusive (default: 576).")
    parser.add_argument(
        "--blend",
        type=Path,
        help="Input .blend (default: currently open blend, then output/stepkey65.blend).",
    )
    parser.add_argument(
        "--audio",
        type=Path,
        help="Full-mode WAV (default: <output-dir>/stepkey65_24s.wav).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "output",
        help="Directory containing frames/ and the final MP4 (default: output/).",
    )
    parser.add_argument(
        "--supersample",
        type=float,
        choices=tuple(SUPERSAMPLE_SIZES),
        default=1.0,
        help=(
            "Render scale before Lanczos downsample to 1920x1080 "
            "(default: 1.0; choices: 1.0, 1.25, 1.33, 1.5)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate deterministic synthetic frames without loading a blend or detecting OPTIX.",
    )
    encode_group = parser.add_mutually_exclusive_group()
    encode_group.add_argument(
        "--no-encode",
        action="store_true",
        help="Render frames only; use this for parallel disjoint --start/--end workers.",
    )
    encode_group.add_argument(
        "--encode-only",
        action="store_true",
        help="Encode the complete existing f_0001..f_0576 sequence without rendering.",
    )
    return parser.parse_args(argv)


def script_argv() -> list[str]:
    """Return arguments after Blender's -- separator when present."""
    argv = sys.argv[1:]
    if "--" in argv:
        return argv[argv.index("--") + 1 :]
    return argv


def resolve_path(path: Path) -> Path:
    path = path.expanduser()
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def selected_frames(args) -> tuple[int, ...]:
    if args.mode == "keyframes":
        if args.start is not None or args.end is not None:
            raise RenderError("--start and --end are only valid with --mode full")
        frames = tuple(int(frame) for frame in film_spec.QA_FRAMES)
        invalid = [frame for frame in frames if not film_spec.FRAME_START <= frame <= film_spec.FRAME_END]
        if invalid:
            raise RenderError(f"film_spec.QA_FRAMES contains out-of-range frames: {invalid}")
        return frames

    start = film_spec.FRAME_START if args.start is None else args.start
    end = film_spec.FRAME_END if args.end is None else args.end
    if start < film_spec.FRAME_START or end > film_spec.FRAME_END or start > end:
        raise RenderError(
            f"invalid inclusive range {start}..{end}; expected "
            f"{film_spec.FRAME_START}..{film_spec.FRAME_END} with start <= end"
        )
    return tuple(range(start, end + 1))


def load_blender():
    try:
        import bpy
    except ImportError as exc:
        raise RenderError("Blender's bpy module is unavailable; run this script with Blender") from exc
    return bpy


def open_blend(bpy, requested: Path | None) -> Path:
    if requested is not None:
        blend_path = resolve_path(requested)
    elif bpy.data.filepath:
        blend_path = Path(bpy.data.filepath).resolve()
    else:
        blend_path = DEFAULT_BLEND

    if not blend_path.is_file():
        raise RenderError(f"input blend not found: {blend_path}")
    if blend_path.stat().st_size == 0:
        raise RenderError(f"input blend is empty: {blend_path}")

    current = Path(bpy.data.filepath).resolve() if bpy.data.filepath else None
    if current == blend_path:
        return blend_path
    try:
        bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    except Exception as exc:
        raise RenderError(f"could not open blend {blend_path}: {exc}") from exc
    return blend_path


def require_render_scene(bpy) -> None:
    scene = bpy.context.scene
    if scene is None:
        raise RenderError("the input blend has no active scene")
    if scene.camera is None:
        raise RenderError("the active scene has no camera")


def configure_cycles_optix(bpy, scene) -> tuple[list[str], dict[str, object]]:
    """Enable OPTIX-only rendering with CPU OIDN for Blender 4.3/Blackwell."""
    settings = film_spec.V3_RENDER
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.render.compositor_device = "CPU"
    scene.cycles.samples = settings["samples"]
    scene.cycles.use_adaptive_sampling = settings["use_adaptive_sampling"]
    scene.cycles.adaptive_threshold = settings["adaptive_threshold"]
    scene.cycles.adaptive_min_samples = settings["adaptive_min_samples"]
    scene.cycles.sample_clamp_direct = settings["sample_clamp_direct"]
    scene.cycles.sample_clamp_indirect = settings["sample_clamp_indirect"]
    scene.cycles.pixel_filter_type = settings["pixel_filter_type"]
    scene.cycles.filter_width = settings["filter_width"]
    scene.cycles.use_animated_seed = False
    scene.cycles.seed = 0
    scene.cycles.denoising_input_passes = settings["denoising_input_passes"]
    scene.cycles.denoising_prefilter = settings["denoising_prefilter"]
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_use_gpu = False
    scene.cycles.max_bounces = settings["max_bounces"]
    scene.cycles.diffuse_bounces = settings["diffuse_bounces"]
    scene.cycles.glossy_bounces = settings["glossy_bounces"]
    scene.cycles.transmission_bounces = settings["transmission_bounces"]
    scene.cycles.transparent_max_bounces = settings["transparent_max_bounces"]
    scene.cycles.volume_bounces = settings["volume_bounces"]
    for view_layer in scene.view_layers:
        if hasattr(view_layer.cycles, "use_denoising"):
            view_layer.cycles.use_denoising = True

    cycles_addon = bpy.context.preferences.addons.get("cycles")
    if cycles_addon is None:
        raise RenderError("the Cycles add-on is not enabled in Blender preferences")
    prefs = cycles_addon.preferences
    try:
        prefs.compute_device_type = "OPTIX"
    except Exception as exc:
        raise RenderError(f"this Blender build cannot select OPTIX: {exc}") from exc

    for method_name in ("refresh_devices", "get_devices"):
        method = getattr(prefs, method_name, None)
        if method is not None:
            method()

    devices = list(prefs.devices)
    optix_devices = [device for device in devices if device.type == "OPTIX"]
    if not optix_devices:
        raise RenderError("no OPTIX devices detected; an NVIDIA OPTIX-capable GPU is required")

    optix_ids = {device.as_pointer() for device in optix_devices}
    for device in devices:
        device.use = device.as_pointer() in optix_ids

    denoising = {
        "enabled": True,
        "denoiser": scene.cycles.denoiser,
        "use_gpu": bool(getattr(scene.cycles, "denoising_use_gpu", False)),
        "input_passes": scene.cycles.denoising_input_passes,
        "prefilter": scene.cycles.denoising_prefilter,
        "compositor_device": scene.render.compositor_device,
        "sample_clamp_direct": scene.cycles.sample_clamp_direct,
        "sample_clamp_indirect": scene.cycles.sample_clamp_indirect,
        "pixel_filter_type": scene.cycles.pixel_filter_type,
        "filter_width": scene.cycles.filter_width,
        "use_animated_seed": scene.cycles.use_animated_seed,
        "seed": scene.cycles.seed,
        "blackwell_guard": tuple(bpy.app.version) < (4, 5, 0),
    }
    return sorted(device.name for device in optix_devices), denoising


def configure_frame_render(scene, supersample: float) -> None:
    scene.render.resolution_x, scene.render.resolution_y = SUPERSAMPLE_SIZES[supersample]
    scene.render.resolution_percentage = 100
    scene.render.fps = film_spec.FPS
    scene.render.fps_base = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.use_file_extension = True


def png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:33]
    if len(data) < 24 or not data.startswith(PNG_SIGNATURE) or data[12:16] != b"IHDR":
        raise RenderError(f"invalid PNG header: {path}")
    return struct.unpack(">II", data[16:24])


def require_png_size(path: Path, expected: tuple[int, int]) -> None:
    actual = png_dimensions(path)
    if actual != expected:
        raise RenderError(f"unexpected PNG dimensions for {path}: {actual}, expected {expected}")


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    checksum = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)


def _read_rgb_png(path: Path):
    try:
        import numpy as np
    except ImportError as exc:
        raise RenderError("NumPy is required for the Lanczos PNG fallback") from exc

    data = path.read_bytes()
    if not data.startswith(PNG_SIGNATURE):
        raise RenderError(f"invalid PNG signature: {path}")

    offset = len(PNG_SIGNATURE)
    header = None
    compressed = []
    while offset < len(data):
        if offset + 12 > len(data):
            raise RenderError(f"truncated PNG chunk: {path}")
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        kind = data[offset + 4 : offset + 8]
        end = offset + 12 + length
        if end > len(data):
            raise RenderError(f"truncated PNG payload: {path}")
        payload = data[offset + 8 : offset + 8 + length]
        checksum = struct.unpack(">I", data[offset + 8 + length : end])[0]
        if (zlib.crc32(kind + payload) & 0xFFFFFFFF) != checksum:
            raise RenderError(f"PNG checksum mismatch: {path}")
        if kind == b"IHDR":
            header = payload
        elif kind == b"IDAT":
            compressed.append(payload)
        elif kind == b"IEND":
            break
        offset = end

    if header is None or len(header) != 13 or not compressed:
        raise RenderError(f"PNG is missing required chunks: {path}")
    width, height, bit_depth, color_type, compression, filter_method, interlace = struct.unpack(
        ">IIBBBBB", header
    )
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color_type)
    if channels is None or bit_depth not in (8, 16) or compression or filter_method or interlace:
        raise RenderError(f"unsupported PNG format for NumPy fallback: {path}")

    bytes_per_sample = bit_depth // 8
    stride = width * channels * bytes_per_sample
    expected_size = height * (stride + 1)
    try:
        decompressed = zlib.decompress(b"".join(compressed))
    except zlib.error as exc:
        raise RenderError(f"could not decompress PNG {path}: {exc}") from exc
    if len(decompressed) != expected_size:
        raise RenderError(f"unexpected PNG scanline size: {path}")

    rows = np.empty((height, stride), dtype=np.uint8)
    previous = bytearray(stride)
    bytes_per_pixel = channels * bytes_per_sample
    position = 0
    for y in range(height):
        filter_type = decompressed[position]
        row = bytearray(decompressed[position + 1 : position + 1 + stride])
        position += stride + 1
        if filter_type == 1:
            for i in range(bytes_per_pixel, stride):
                row[i] = (row[i] + row[i - bytes_per_pixel]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                row[i] = (row[i] + previous[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = row[i - bytes_per_pixel] if i >= bytes_per_pixel else 0
                row[i] = (row[i] + ((left + previous[i]) // 2)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                left = row[i - bytes_per_pixel] if i >= bytes_per_pixel else 0
                up = previous[i]
                upper_left = previous[i - bytes_per_pixel] if i >= bytes_per_pixel else 0
                estimate = left + up - upper_left
                left_distance = abs(estimate - left)
                up_distance = abs(estimate - up)
                corner_distance = abs(estimate - upper_left)
                if left_distance <= up_distance and left_distance <= corner_distance:
                    predictor = left
                elif up_distance <= corner_distance:
                    predictor = up
                else:
                    predictor = upper_left
                row[i] = (row[i] + predictor) & 0xFF
        elif filter_type != 0:
            raise RenderError(f"unsupported PNG filter {filter_type}: {path}")
        rows[y] = np.frombuffer(bytes(row), dtype=np.uint8)
        previous = row

    if bit_depth == 8:
        pixels = np.frombuffer(rows.tobytes(), dtype=np.uint8).reshape(height, width, channels)
    else:
        samples = np.frombuffer(rows.tobytes(), dtype=">u2").reshape(height, width, channels)
        pixels = ((samples.astype(np.uint32) + 128) // 257).astype(np.uint8)
    if color_type in (0, 4):
        return np.repeat(pixels[..., :1], 3, axis=2)
    if color_type == 6:
        return pixels[..., :3]
    return pixels


def _write_rgb_png(path: Path, image) -> None:
    try:
        import numpy as np
    except ImportError as exc:
        raise RenderError("NumPy is required to write synthetic PNG frames") from exc

    image = np.asarray(image)
    if image.ndim != 3 or image.shape[2] != 3 or image.dtype != np.uint8:
        raise RenderError("synthetic frame must be an HxWx3 uint8 array")
    height, width, _ = image.shape
    scanlines = b"".join(b"\x00" + row.tobytes() for row in image)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        PNG_SIGNATURE
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(scanlines, 9))
        + _png_chunk(b"IEND", b"")
    )


def _write_synthetic_frame(path: Path, size: tuple[int, int], frame: int) -> None:
    try:
        import numpy as np
    except ImportError as exc:
        raise RenderError("NumPy is required for deterministic dry-run frames") from exc

    width, height = size
    u = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    phase = ((frame - 1) % 997) / 997.0
    red = 32.0 + 190.0 * u + 24.0 * np.sin(2.0 * np.pi * (2.0 * u + phase))
    green = 24.0 + 205.0 * v + 20.0 * np.cos(2.0 * np.pi * (v + phase))
    blue = 96.0 + 120.0 * (0.5 + 0.5 * np.sin(2.0 * np.pi * (u + 2.0 * v + phase)))
    image = np.empty((height, width, 3), dtype=np.uint8)
    image[..., 0] = np.clip(np.rint(red), 0, 255).astype(np.uint8)
    image[..., 1] = np.clip(np.rint(green), 0, 255).astype(np.uint8)
    image[..., 2] = np.clip(np.rint(blue), 0, 255).astype(np.uint8)
    columns = (np.arange(width, dtype=np.int32) % 64 == 0)[None, :]
    rows = (np.arange(height, dtype=np.int32) % 64 == 0)[:, None]
    image[np.broadcast_to(columns | rows, (height, width))] = 235
    _write_rgb_png(path, image)


def _lanczos_taps(source_size: int, target_size: int, radius: float = 3.0):
    import numpy as np

    scale = source_size / target_size
    for target_index in range(target_size):
        center = (target_index + 0.5) * scale - 0.5
        start = max(0, int(np.ceil(center - radius * scale)))
        stop = min(source_size, int(np.floor(center + radius * scale)) + 1)
        indices = np.arange(start, stop, dtype=np.float32)
        distance = (indices - center) / scale
        weights = np.sinc(distance) * np.sinc(distance / radius)
        weights[np.abs(weights) < 1e-8] = 0.0
        weights /= weights.sum()
        yield start, weights.astype(np.float32)


def _lanczos_resize(image, size: tuple[int, int]):
    import numpy as np

    source_height, source_width, channels = image.shape
    target_width, target_height = size
    source = image.astype(np.float32)
    horizontal = np.empty((source_height, target_width, channels), dtype=np.float32)
    for x, (start, weights) in enumerate(_lanczos_taps(source_width, target_width)):
        horizontal[:, x, :] = np.tensordot(
            source[:, start : start + len(weights), :], weights, axes=([1], [0])
        )

    result = np.empty((target_height, target_width, channels), dtype=np.uint8)
    for y, (start, weights) in enumerate(_lanczos_taps(source_height, target_height)):
        values = np.tensordot(
            horizontal[start : start + len(weights), :, :], weights, axes=([0], [0])
        )
        result[y] = np.clip(np.rint(values), 0, 255).astype(np.uint8)
    return result


def downsample_png(
    source: Path,
    destination: Path,
    source_size: tuple[int, int],
    target_size: tuple[int, int] = film_spec.RESOLUTION,
) -> str:
    require_png_size(source, source_size)
    destination.unlink(missing_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    ffmpeg_error = None
    if ffmpeg is not None:
        command = [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-vf",
            f"scale={target_size[0]}:{target_size[1]}:flags=lanczos",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            "-compression_level",
            "6",
            str(destination),
        ]
        try:
            completed = subprocess.run(
                command, capture_output=True, text=True, errors="replace", timeout=300, check=False
            )
            if completed.returncode == 0:
                require_png_size(destination, target_size)
                return "ffmpeg_lanczos"
            ffmpeg_error = completed.stderr.strip() or f"exit {completed.returncode}"
        except (OSError, subprocess.SubprocessError, RenderError) as exc:
            ffmpeg_error = str(exc)
        destination.unlink(missing_ok=True)

    try:
        image = _read_rgb_png(source)
        if (image.shape[1], image.shape[0]) != source_size:
            raise RenderError(f"decoded PNG has the wrong dimensions: {source}")
        _write_rgb_png(destination, _lanczos_resize(image, target_size))
        require_png_size(destination, target_size)
    except Exception as exc:
        destination.unlink(missing_ok=True)
        detail = f"; ffmpeg error: {ffmpeg_error}" if ffmpeg_error else ""
        raise RenderError(f"Lanczos downsample failed for {source}: {exc}{detail}") from exc
    return "numpy_lanczos"


def render_frames(
    bpy,
    scene,
    frames: tuple[int, ...],
    frames_dir: Path,
    supersample: float,
    dry_run: bool = False,
) -> None:
    frames_dir.mkdir(parents=True, exist_ok=True)
    render_size = SUPERSAMPLE_SIZES[supersample]
    total = len(frames)
    for index, frame in enumerate(frames, start=1):
        final_path = frames_dir / f"f_{frame:04d}.png"
        if final_path.is_file() and final_path.stat().st_size > 0:
            emit("frame_skip", frame=frame, completed=index, total=total, output=str(final_path))
            continue

        temp_path = frames_dir / f"f_{frame:04d}.{os.getpid()}.tmp.png"
        downsample_path = frames_dir / f"f_{frame:04d}.{os.getpid()}.downsample.png"
        temp_path.unlink(missing_ok=True)
        downsample_path.unlink(missing_ok=True)
        emit(
            "frame_start",
            frame=frame,
            completed=index - 1,
            total=total,
            output=str(temp_path),
            render_resolution=list(render_size),
            supersample=supersample,
            dry_run=dry_run,
        )
        started = time.monotonic()
        try:
            if dry_run:
                _write_synthetic_frame(temp_path, render_size, frame)
            else:
                scene.frame_set(frame)
                scene.render.filepath = str(temp_path)
                bpy.ops.render.render(write_still=True)
        except Exception as exc:
            temp_path.unlink(missing_ok=True)
            downsample_path.unlink(missing_ok=True)
            raise RenderError(f"render failed for frame {frame}: {exc}") from exc

        if not temp_path.is_file() or temp_path.stat().st_size == 0:
            temp_path.unlink(missing_ok=True)
            downsample_path.unlink(missing_ok=True)
            source = "synthetic generator" if dry_run else "Blender"
            raise RenderError(f"{source} did not write a non-empty frame: {temp_path}")
        try:
            require_png_size(temp_path, render_size)
            downsample_method = downsample_png(
                temp_path,
                downsample_path,
                source_size=render_size,
                target_size=film_spec.RESOLUTION,
            )
            os.replace(downsample_path, final_path)
        except Exception as exc:
            downsample_path.unlink(missing_ok=True)
            if isinstance(exc, RenderError):
                raise
            raise RenderError(f"could not finalize frame {frame}: {exc}") from exc
        finally:
            temp_path.unlink(missing_ok=True)
        emit(
            "frame_done",
            frame=frame,
            completed=index,
            total=total,
            output=str(final_path),
            render_resolution=list(render_size),
            output_resolution=list(film_spec.RESOLUTION),
            downsample_method=downsample_method,
            elapsed_seconds=round(time.monotonic() - started, 3),
        )


def build_vse_scene(bpy, frames: tuple[int, ...], frames_dir: Path, audio_path: Path):
    scene = bpy.data.scenes.new("STEPKEY65_Edit")
    bpy.context.window.scene = scene
    scene.render.resolution_x, scene.render.resolution_y = film_spec.RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.fps = film_spec.FPS
    scene.render.fps_base = 1.0
    scene.render.use_sequencer = True
    scene.render.use_compositing = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.sequencer_colorspace_settings.name = "sRGB"
    scene.frame_start = 1

    editor = scene.sequence_editor_create()
    image_strip = editor.sequences.new_image(
        name="STEPKEY65_Frames",
        filepath=str(frames_dir / f"f_{frames[0]:04d}.png"),
        channel=1,
        frame_start=1,
    )
    for frame in frames[1:]:
        image_strip.elements.append(f"f_{frame:04d}.png")
    image_strip.frame_final_duration = len(frames)

    sound_strip = editor.sequences.new_sound(
        name="STEPKEY65_Audio",
        filepath=str(audio_path),
        channel=2,
        frame_start=1,
    )
    scene.frame_end = max(len(frames), int(sound_strip.frame_final_duration))
    return scene


def encode_movie(bpy, frames: tuple[int, ...], frames_dir: Path, audio_path: Path, output_dir: Path) -> Path:
    missing = [
        str(frames_dir / f"f_{frame:04d}.png")
        for frame in frames
        if not (frames_dir / f"f_{frame:04d}.png").is_file()
        or (frames_dir / f"f_{frame:04d}.png").stat().st_size == 0
    ]
    if missing:
        raise RenderError(f"cannot encode; missing or empty frames: {missing[:5]}")

    scene = build_vse_scene(bpy, frames, frames_dir, audio_path)
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    scene.render.ffmpeg.audio_codec = "AAC"
    scene.render.ffmpeg.audio_bitrate = 320
    scene.render.use_file_extension = True

    final_path = output_dir / VIDEO_NAME
    temp_path = output_dir / f"{final_path.stem}.{os.getpid()}.tmp.mp4"
    temp_path.unlink(missing_ok=True)
    scene.render.filepath = str(temp_path)
    emit(
        "encode_start",
        frames=len(frames),
        frame_end=scene.frame_end,
        codec="H264",
        rate_control="PERC_LOSSLESS",
        audio=str(audio_path),
        output=str(temp_path),
    )
    started = time.monotonic()
    try:
        bpy.ops.render.render(animation=True)
    except Exception as exc:
        temp_path.unlink(missing_ok=True)
        raise RenderError(f"MP4 encode failed: {exc}") from exc

    if not temp_path.is_file() or temp_path.stat().st_size == 0:
        temp_path.unlink(missing_ok=True)
        raise RenderError(f"Blender did not write a non-empty MP4: {temp_path}")
    os.replace(temp_path, final_path)
    emit(
        "encode_done",
        output=str(final_path),
        elapsed_seconds=round(time.monotonic() - started, 3),
    )
    return final_path


def run(args) -> None:
    frames = selected_frames(args)
    output_dir = resolve_path(args.output_dir)
    audio_path = resolve_path(args.audio) if args.audio is not None else output_dir / AUDIO_NAME
    if args.encode_only and args.mode != "full":
        raise RenderError("--encode-only requires --mode full")
    if args.dry_run and args.encode_only:
        raise RenderError("--dry-run cannot be combined with --encode-only")

    full_range = tuple(range(film_spec.FRAME_START, film_spec.FRAME_END + 1))
    if args.encode_only:
        frames = full_range
        should_render = False
        should_encode = True
    else:
        should_render = True
        should_encode = args.mode == "full" and not args.no_encode and not args.dry_run
        if should_encode and frames != full_range:
            raise RenderError(
                "partial --start/--end ranges require --no-encode for safe parallel workers; "
                "run --mode full --encode-only after every frame exists"
            )

    if should_encode:
        if not audio_path.is_file():
            raise RenderError(f"input audio not found: {audio_path}")
        if audio_path.stat().st_size == 0:
            raise RenderError(f"input audio is empty: {audio_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = output_dir / "frames"

    if args.dry_run:
        bpy = None
        scene = None
        blend_path = None
        emit("startup", blender_version=None, mode=args.mode, dry_run=True)
    else:
        bpy = load_blender()
        emit(
            "startup",
            blender_version=".".join(str(part) for part in bpy.app.version),
            mode=args.mode,
            dry_run=False,
        )
        blend_path = open_blend(bpy, args.blend)
        scene = bpy.context.scene
        require_render_scene(bpy)

    if should_render and not args.dry_run:
        devices, denoising = configure_cycles_optix(bpy, scene)
        emit(
            "gpu_ready",
            backend="OPTIX",
            devices=devices,
            denoising=denoising,
        )
        configure_frame_render(scene, args.supersample)
    emit(
        "render_plan",
        blend=str(blend_path) if blend_path is not None else None,
        mode=args.mode,
        pid=os.getpid(),
        frame_count=len(frames),
        first_frame=frames[0],
        last_frame=frames[-1],
        frames=list(frames) if args.mode == "keyframes" else None,
        resolution=list(film_spec.RESOLUTION),
        render_resolution=list(SUPERSAMPLE_SIZES[args.supersample]) if should_render else None,
        supersample=args.supersample if should_render else None,
        downsample="lanczos" if should_render else None,
        fps=film_spec.FPS,
        frames_dir=str(frames_dir),
        render=should_render,
        encode=should_encode,
        dry_run=args.dry_run,
    )

    started = time.monotonic()
    if should_render:
        render_frames(
            bpy,
            scene,
            frames,
            frames_dir,
            supersample=args.supersample,
            dry_run=args.dry_run,
        )
    movie_path = None
    if should_encode:
        movie_path = encode_movie(bpy, frames, frames_dir, audio_path, output_dir)
    emit(
        "complete",
        mode=args.mode,
        frame_count=len(frames),
        movie=str(movie_path) if movie_path is not None else None,
        dry_run=args.dry_run,
        elapsed_seconds=round(time.monotonic() - started, 3),
    )


def hard_exit(code: int) -> None:
    """Guarantee a nonzero Blender process status for command-line failures."""
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


def main(argv=None) -> int:
    try:
        args = parse_args(script_argv() if argv is None else argv)
    except SystemExit as exc:
        if exc.code not in (None, 0):
            hard_exit(int(exc.code))
        raise

    try:
        run(args)
    except Exception as exc:
        emit("error", error_type=type(exc).__name__, message=str(exc))
        traceback.print_exc()
        hard_exit(1)
    return 0


if __name__ == "__main__":
    main()
