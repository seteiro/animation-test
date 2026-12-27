#!/usr/bin/env python3
"""Colab GPU atomic resume-safe Cycles renderer & VSE H.264 encoder for 《钟楼小机器人换心》.

遵循工作区 AGENTS.md 铁律:
- 自动检测 GPU 型号: A100 / H100 / V100 无 RT Core → 强制 Cycles CUDA (严禁 OPTIX);
  L4 / G4 / RTX → 启用 OPTIX。
- 合成器强制 CPU (`scene.render.compositor_device = 'CPU'`) 防无头黑帧。
- 逐帧原子写入 `.tmp_<frame>_<pid>.png` -> 校验 PNG 头 + `>= 50 KB` -> `os.replace()` -> 断点续渲自动跳过有效帧。
- 保留 `Standard` 视图变换 (绝不改写为 AgX) 与 `use_persistent_data = True`。
- 可选 `--encode-mp4` 在远端用 Blender VSE (Standard + PERC_LOSSLESS H.264) 压出近无损无音轨 MP4，避免逐张回传 720 张 PNG。

用法 (在 Colab 上):
  /content/blender-4.3.2-linux-x64/blender -b clocktower_heart.blend -P render_colab.py -- \
      --mode keyframes --out-dir /content/out/keyframes_1080p --samples 48
  /content/blender-4.3.2-linux-x64/blender -b clocktower_heart.blend -P render_colab.py -- \
      --mode full --out-dir /content/out/frames --samples 48 --encode-mp4 /content/out/clocktower_heart_silent.mp4
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

try:
    import bpy
except ImportError:
    bpy = None

QA_KEYFRAMES = [84, 198, 288, 432, 576, 684]
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MIN_PNG_BYTES = 50_000


def _log(msg: str) -> None:
    print(f"[colab_render {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _detect_gpu_name() -> str:
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip().splitlines()[0].strip()
    except Exception:
        pass
    return ""


def _pick_backend(requested: str, gpu_name: str) -> str:
    req = requested.upper()
    if req in ("OPTIX", "CUDA", "CPU"):
        return req
    upper = gpu_name.upper()
    # A100 / H100 / V100 / P100 lack RT cores -> MUST use CUDA (never OPTIX)
    for no_rt in ("A100", "H100", "H200", "V100", "P100", "T4"):
        if no_rt in upper:
            return "CUDA"
    if any(k in upper for k in ("L4", "G4", "RTX", "L40", "A10", "A40", "A6000")):
        return "OPTIX"
    return "CUDA" if gpu_name else "CPU"


def configure_device(scene, requested: str) -> dict:
    gpu_name = _detect_gpu_name()
    backend = _pick_backend(requested, gpu_name)
    _log(f"Detected GPU='{gpu_name or 'NONE'}' -> backend='{backend}'")

    scene.render.engine = "CYCLES"
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"
    scene.render.use_persistent_data = True

    if backend == "CPU":
        scene.cycles.device = "CPU"
        return {"gpu_name": gpu_name, "backend": "CPU", "enabled_devices": ["CPU"]}

    prefs = bpy.context.preferences.addons["cycles"].preferences
    chosen_backend = backend
    enabled = []
    for cand in ([backend, "CUDA"] if backend == "OPTIX" else [backend]):
        try:
            prefs.compute_device_type = cand
            prefs.get_devices()
            gpu_devs = [d for d in prefs.devices if d.type == cand]
            if gpu_devs:
                for d in prefs.devices:
                    d.use = (d.type == cand)
                    if d.use:
                        enabled.append(f"{d.type}:{d.name}")
                chosen_backend = cand
                break
        except Exception as exc:
            _log(f"Backend {cand} init failed: {exc}")

    if not enabled:
        _log("WARNING: No GPU devices enabled, falling back to CPU")
        scene.cycles.device = "CPU"
        return {"gpu_name": gpu_name, "backend": "CPU", "enabled_devices": ["CPU"]}

    scene.cycles.device = "GPU"
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    try:
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        pass
    if hasattr(scene.cycles, "denoising_use_gpu"):
        # Blackwell (RTX 50xx) requires Blender 4.5+ for GPU OIDN; force CPU OIDN on Blender < 4.5
        is_blackwell = ("5070" in gpu_name or "5080" in gpu_name or "5090" in gpu_name or "5060" in gpu_name)
        ver = getattr(bpy.app, "version", (4, 3, 0))
        scene.cycles.denoising_use_gpu = (chosen_backend == "OPTIX") and not (is_blackwell and ver < (4, 5, 0))

    _log(f"Cycles GPU ready: {chosen_backend} | devices={enabled}")
    return {"gpu_name": gpu_name, "backend": chosen_backend, "enabled_devices": enabled}


def is_valid_png(path: str, min_bytes: int = MIN_PNG_BYTES) -> bool:
    if not os.path.isfile(path):
        return False
    try:
        if os.path.getsize(path) < min_bytes:
            return False
        with open(path, "rb") as fh:
            return fh.read(8) == PNG_MAGIC
    except OSError:
        return False


def render_frames(scene, frames: list[int], out_dir: str, samples: int, res_scale: int) -> dict:
    os.makedirs(out_dir, exist_ok=True)

    # Lock Standard color management & CPU compositor
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"

    scene.cycles.samples = int(samples)
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.render.resolution_percentage = int(res_scale)
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 15

    min_bytes = 15_000 if res_scale < 100 else MIN_PNG_BYTES
    t_start = time.time()
    rendered = 0
    skipped = 0
    total = len(frames)

    for idx, f in enumerate(frames, 1):
        final = os.path.join(out_dir, f"frame_{f:04d}.png")
        if is_valid_png(final, min_bytes):
            skipped += 1
            if idx == 1 or idx == total or idx % 50 == 0:
                _log(f"[{idx}/{total}] f{f:04d} cached ({os.path.getsize(final)//1024} KB), skip")
            continue

        tmp = os.path.join(out_dir, f".tmp_{f:04d}_{os.getpid()}.png")
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass

        ft0 = time.time()
        scene.frame_set(f)
        scene.render.filepath = tmp
        bpy.ops.render.render(write_still=True)

        if not is_valid_png(tmp, min_bytes):
            sz = os.path.getsize(tmp) if os.path.isfile(tmp) else -1
            raise RuntimeError(f"Frame f{f:04d} failed atomic PNG check (size={sz}): {tmp}")
        os.replace(tmp, final)
        rendered += 1
        dt = time.time() - ft0
        avg = (time.time() - t_start) / max(rendered, 1)
        rem = (total - idx) * avg
        if rendered <= 5 or idx % 10 == 0 or idx == total:
            _log(
                f"[{idx}/{total}] f{f:04d} OK {os.path.getsize(final)//1024} KB "
                f"in {dt:.2f}s (avg {avg:.2f}s/f, ETA {rem/60:.1f}m)"
            )

    elapsed = time.time() - t_start
    return {
        "total": total,
        "rendered": rendered,
        "skipped": skipped,
        "elapsed_sec": round(elapsed, 2),
        "avg_sec_per_rendered": round(elapsed / max(rendered, 1), 2),
    }


def encode_mp4_vse(frames_dir: str, start_f: int, end_f: int, fps: int, out_mp4: str) -> dict:
    """Use Blender VSE in Standard view transform to encode near-lossless H.264 MP4."""
    expected = [os.path.join(frames_dir, f"frame_{f:04d}.png") for f in range(start_f, end_f + 1)]
    missing = [p for p in expected if not is_valid_png(p)]
    if missing:
        raise RuntimeError(f"Cannot encode MP4: {len(missing)} missing/invalid frames, e.g. {missing[:5]}")

    os.makedirs(os.path.dirname(os.path.abspath(out_mp4)), exist_ok=True)
    tmp_mp4 = out_mp4 + f".tmp_{os.getpid()}.mp4"

    # Build fresh clean VSE scene
    vse = bpy.data.scenes.new("VSE_Encode")
    bpy.context.window.scene = vse
    vse.render.resolution_x = 1920
    vse.render.resolution_y = 1080
    vse.render.resolution_percentage = 100
    vse.render.fps = int(fps)
    vse.render.fps_base = 1.0
    vse.frame_start = 1
    vse.frame_end = len(expected)
    vse.render.use_sequencer = True
    vse.render.use_compositing = False
    vse.view_settings.view_transform = "Standard"
    vse.view_settings.look = "None"
    vse.view_settings.exposure = 0.0
    vse.view_settings.gamma = 1.0

    vse.sequence_editor_create()
    seq = vse.sequence_editor.sequences.new_image(
        name="Frames",
        filepath=expected[0],
        channel=1,
        frame_start=1,
    )
    for p in expected[1:]:
        seq.elements.append(os.path.basename(p))

    vse.render.image_settings.file_format = "FFMPEG"
    vse.render.ffmpeg.format = "MPEG4"
    vse.render.ffmpeg.codec = "H264"
    vse.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    vse.render.ffmpeg.ffmpeg_preset = "GOOD"
    vse.render.ffmpeg.gopsize = 12
    vse.render.ffmpeg.audio_codec = "NONE"
    vse.render.filepath = tmp_mp4

    t0 = time.time()
    bpy.ops.render.render(animation=True)
    if not os.path.isfile(tmp_mp4) or os.path.getsize(tmp_mp4) < 500_000:
        raise RuntimeError(f"VSE MP4 encode failed or too small: {tmp_mp4}")
    os.replace(tmp_mp4, out_mp4)
    sz = os.path.getsize(out_mp4)
    _log(f"VSE MP4 encoded -> {out_mp4} ({sz / (1024*1024):.2f} MB in {time.time()-t0:.1f}s)")
    return {"mp4": out_mp4, "bytes": sz, "frames": len(expected), "fps": fps}


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Colab GPU Cycles renderer for clocktower-heart")
    ap.add_argument("--mode", choices=("keyframes", "full", "frames"), required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--samples", type=int, default=48)
    ap.add_argument("--res-scale", type=int, default=100)
    ap.add_argument("--device", default="auto", choices=("auto", "optix", "cuda", "cpu"))
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=720)
    ap.add_argument("--frames", default="")
    ap.add_argument("--encode-mp4", default="")
    args = ap.parse_args(argv)

    if bpy is None:
        print("render_colab.py: pure Python syntax check OK")
        return 0

    scene = bpy.context.scene
    dev_info = configure_device(scene, args.device)

    if args.mode == "keyframes":
        frames = [int(x) for x in args.frames.split(",") if x.strip()] if args.frames else list(QA_KEYFRAMES)
    elif args.mode == "full":
        frames = list(range(args.start, args.end + 1))
    else:
        if args.frames:
            frames = [int(x) for x in args.frames.split(",") if x.strip()]
        else:
            frames = list(range(args.start, args.end + 1))

    stats = render_frames(scene, frames, args.out_dir, args.samples, args.res_scale)
    enc_info = None
    if args.encode_mp4:
        enc_info = encode_mp4_vse(args.out_dir, args.start, args.end, int(scene.render.fps), args.encode_mp4)

    done_name = "DONE_KEYFRAMES.json" if args.mode == "keyframes" else "DONE_FULL.json"
    done_path = os.path.join(args.out_dir, done_name)
    payload = {
        "mode": args.mode,
        "blender": bpy.app.version_string,
        "samples": args.samples,
        "res_scale": args.res_scale,
        "device": dev_info,
        "render": stats,
        "encode": enc_info,
        "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(done_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
    _log(f"ALL DONE -> {done_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
