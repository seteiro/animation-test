"""Atomic, resumable Cycles frame rendering for Blender 4.3/4.5+.

Run inside Blender, for example::

    blender --background --factory-startup \
        --python shared/blender_studio_kit/render_runner.py -- \
        --blend projects/example/film.blend --start 1 --end 240 \
        --outdir projects/example/renders --samples 40 --threads 8 --optix

Only the Python standard library and Blender's bundled ``bpy`` module are
required.  Importing this file outside Blender is safe.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path


_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_IEND = b"\x00\x00\x00\x00IEND\xaeB`\x82"


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Render an inclusive frame range to atomic, resumable PNG frames."
    )
    parser.add_argument("--blend", required=True, help="Path to the source .blend file")
    parser.add_argument("--start", type=int, default=None, help="First frame (inclusive)")
    parser.add_argument("--end", type=int, default=None, help="Last frame (inclusive)")
    parser.add_argument("--outdir", required=True, help="Directory for frame_XXXX.png files")
    parser.add_argument("--samples", type=int, default=40, help="Cycles samples per frame")
    parser.add_argument("--threads", type=int, default=8, help="Fixed CPU thread count")
    parser.add_argument(
        "--optix",
        action="store_true",
        help="Use NVIDIA OptiX; fail if no OptiX device is available",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Re-render even when a complete final PNG already exists",
    )
    parser.add_argument(
        "--keep-going",
        action="store_true",
        help="Continue after individual frame failures",
    )
    parser.add_argument(
        "--min-bytes",
        type=int,
        default=256,
        help="Minimum final PNG size accepted for resume (default: 256)",
    )
    return parser.parse_args(argv)


def _png_is_complete(path: Path, min_bytes: int = 0) -> bool:
    try:
        size = path.stat().st_size
        if size < max(len(_PNG_SIGNATURE) + len(_PNG_IEND), min_bytes):
            return False
        with path.open("rb") as handle:
            if handle.read(len(_PNG_SIGNATURE)) != _PNG_SIGNATURE:
                return False
            handle.seek(-len(_PNG_IEND), os.SEEK_END)
            return handle.read(len(_PNG_IEND)) == _PNG_IEND
    except (OSError, ValueError):
        return False


def _configure_optix():
    import bpy

    cycles = bpy.context.preferences.addons.get("cycles")
    if cycles is None:
        raise RuntimeError("Cycles addon is not available in this Blender build")

    preferences = cycles.preferences
    preferences.compute_device_type = "OPTIX"
    if hasattr(preferences, "refresh_devices"):
        preferences.refresh_devices()
    preferences.get_devices()
    optix_devices = [device for device in preferences.devices if device.type == "OPTIX"]
    if not optix_devices:
        raise RuntimeError(
            "No OptiX device found; install a compatible NVIDIA driver and enable OPTIX in Blender"
        )

    blackwell = [
        device
        for device in optix_devices
        if re.search(r"RTX\s*50\d{2}|Blackwell", device.name, re.IGNORECASE)
    ]
    if blackwell and bpy.app.version < (4, 5, 0):
        raise RuntimeError(
            "Blackwell RTX 50 GPUs require Blender 4.5+ for native CUDA 12.8 sm_120 GPU OIDN"
        )

    for device in preferences.devices:
        device.use = device.type == "OPTIX"
    return [device.name for device in optix_devices]


def _unify_burley_sss():
    """Set every exposed Principled/SSS method control to BURLEY."""
    import bpy

    changed = []
    for material in bpy.data.materials:
        node_tree = getattr(material, "node_tree", None)
        if node_tree is None:
            continue
        for node in node_tree.nodes:
            if getattr(node, "type", "") not in {"BSDF_PRINCIPLED", "SUBSURFACE_SCATTERING"}:
                continue
            if hasattr(node, "subsurface_method"):
                try:
                    node.subsurface_method = "BURLEY"
                    changed.append(f"{material.name}:{node.name}")
                except (TypeError, ValueError):
                    pass
            for socket in getattr(node, "inputs", []):
                if socket.name != "Subsurface Method":
                    continue
                try:
                    socket.default_value = "BURLEY"
                    changed.append(f"{material.name}:{node.name}:{socket.name}")
                except (AttributeError, TypeError, ValueError):
                    pass
    return changed


def _configure_scene(scene, samples: int, threads: int, optix: bool):
    scene.render.engine = "CYCLES"
    scene.cycles.samples = int(samples)
    scene.render.threads_mode = "FIXED"
    scene.render.threads = int(threads)
    scene.render.use_persistent_data = True

    scene.cycles.use_denoising = True
    if hasattr(scene.cycles, "denoiser"):
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    if hasattr(scene.cycles, "denoising_use_gpu"):
        scene.cycles.denoising_use_gpu = bool(optix)

    if optix:
        scene.cycles.device = "GPU"
    else:
        scene.cycles.device = "CPU"

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    scene.render.use_file_extension = False

    return _unify_burley_sss()


def _render_one_frame(scene, frame: int, outdir: Path, overwrite: bool, min_bytes: int):
    final_path = outdir / f"frame_{frame:04d}.png"
    if not overwrite and _png_is_complete(final_path, min_bytes):
        return "skipped", final_path

    tmp_path = outdir / f".tmp_{final_path.name}"
    if tmp_path.exists():
        tmp_path.unlink()

    scene.frame_set(frame)
    scene.render.filepath = str(tmp_path)
    try:
        import bpy

        bpy.ops.render.render(write_still=True)
        if not _png_is_complete(tmp_path, min_bytes):
            raise RuntimeError(f"Blender did not produce a complete PNG: {tmp_path.name}")
        os.replace(tmp_path, final_path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise

    return "rendered", final_path


def _format_eta(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def render_frames(
    blend,
    outdir,
    start=None,
    end=None,
    samples: int = 40,
    threads: int = 8,
    optix: bool = False,
    overwrite: bool = False,
    keep_going: bool = False,
    min_bytes: int = 256,
):
    """Render an inclusive frame range and return a machine-readable summary."""
    import bpy

    blend_path = Path(blend).expanduser().resolve()
    if not blend_path.is_file():
        raise FileNotFoundError(f"blend file not found: {blend_path}")
    if samples <= 0 or threads <= 0:
        raise ValueError("samples and threads must be positive")
    if min_bytes < 0:
        raise ValueError("min_bytes must be non-negative")

    output_dir = Path(outdir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    scene = bpy.context.scene
    start = scene.frame_start if start is None else int(start)
    end = scene.frame_end if end is None else int(end)
    if start > end:
        raise ValueError("start must be less than or equal to end")

    optix_devices = _configure_optix() if optix else []
    sss_nodes = _configure_scene(scene, samples, threads, optix)

    total = end - start + 1
    started = time.monotonic()
    processed = 0
    rendered = 0
    skipped = 0
    failed = []

    print(
        f"[studio-kit] frames {start}..{end} | samples={samples} | threads={threads} | "
        f"device={'OPTIX' if optix else 'CPU'} | out={output_dir}",
        flush=True,
    )
    if optix_devices:
        print(f"[studio-kit] OptiX devices: {', '.join(optix_devices)}", flush=True)
    if sss_nodes:
        print(f"[studio-kit] unified BURLEY SSS on {len(sss_nodes)} node(s)", flush=True)

    for frame in range(start, end + 1):
        frame_started = time.monotonic()
        message = "failed: interrupted"
        try:
            status, path = _render_one_frame(scene, frame, output_dir, overwrite, min_bytes)
            if status == "skipped":
                skipped += 1
            else:
                rendered += 1
            message = f"{status}: {path.name}"
        except Exception as exc:
            failed.append({"frame": frame, "error": str(exc)})
            message = f"failed: {exc}"
            print(f"[studio-kit] frame {frame:04d} {message}", flush=True)
            if not keep_going:
                raise
        finally:
            processed += 1
            elapsed = time.monotonic() - started
            average = elapsed / max(processed, 1)
            eta = average * (total - processed)
            frame_seconds = time.monotonic() - frame_started
            print(
                f"[studio-kit] {processed}/{total} frame={frame:04d} {message} | "
                f"frame={frame_seconds:.2f}s avg={average:.2f}s "
                f"ETA={_format_eta(eta)} rendered={rendered} skipped={skipped} "
                f"failed={len(failed)}",
                flush=True,
            )

    summary = {
        "blend": str(blend_path),
        "outdir": str(output_dir),
        "start": start,
        "end": end,
        "total": total,
        "rendered": rendered,
        "skipped": skipped,
        "failed": failed,
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }
    print("[studio-kit] summary " + json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


def main(argv=None) -> int:
    args = _parse_args(argv)
    try:
        summary = render_frames(
            blend=args.blend,
            start=args.start,
            end=args.end,
            outdir=args.outdir,
            samples=args.samples,
            threads=args.threads,
            optix=args.optix,
            overwrite=args.overwrite,
            keep_going=args.keep_going,
            min_bytes=args.min_bytes,
        )
    except Exception as exc:
        print(f"[studio-kit] ERROR: {exc}", file=sys.stderr, flush=True)
        return 1
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
