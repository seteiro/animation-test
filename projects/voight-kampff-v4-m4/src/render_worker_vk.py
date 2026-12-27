"""Atomic, resume-safe Cycles GPU render worker for Day 4: Voight-Kampff.

Supports:
- RTX 5070 Ti / RTX 5090 (`--device OPTIX`) and OpenI A100/V100S (`--device CUDA`).
- `--proof` mode: renders the 4 native 1920x804 hero proof frames (F060, F210, F360, F510) at 128 SPP.
- Range mode (`--start 1 --end 576 --step 1`): atomic `.tmp_<f>_<pid>.png` -> `os.replace()` to `frame_<f:04d>.png`.
- Automatically retargets external OpenVDB smoke sequence (`smoke_0001.vdb`) and CRT image sequence (`crt_pupil_0001.png`)
  from `--assets-dir` so remote Windows/Linux GPU renders never miss an external cache.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import bpy


PROOF_LIST = [("S01", 60), ("S02", 210), ("S03", 360), ("S04", 510)]


def parse_args() -> dict:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    cfg = {
        "blend": "",
        "out_dir": "",
        "assets_dir": "",
        "device": "OPTIX",
        "samples": 128,
        "proof": False,
        "start": 1,
        "end": 576,
        "step": 1,
        "threads": 4,
    }
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--proof":
            cfg["proof"] = True
            i += 1
        elif a in ("--blend", "--out-dir", "--assets-dir", "--device"):
            cfg[a[2:].replace("-", "_")] = argv[i + 1]
            i += 2
        elif a in ("--samples", "--start", "--end", "--step", "--threads"):
            cfg[a[2:]] = int(argv[i + 1])
            i += 2
        else:
            i += 1
    return cfg


def configure_cycles_gpu(device_type: str, threads: int) -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = threads
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"

    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = device_type
    prefs.get_devices()
    gpu_count = 0
    for d in prefs.devices:
        use = d.type == device_type
        d.use = use
        if use:
            gpu_count += 1
            print(f"GPU_ENABLED: {d.name} ({d.type})", flush=True)
    if gpu_count == 0:
        raise RuntimeError(f"No {device_type} GPU device found in Cycles preferences!")

    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    if hasattr(scene.cycles, "denoising_use_gpu"):
        scene.cycles.denoising_use_gpu = False  # 4.3.2 Blackwell-safe; override on 4.5 if needed
    scene.cycles.use_persistent_data = True


def retarget_external_caches(assets_dir: str) -> None:
    if not assets_dir:
        return
    base = Path(assets_dir)

    # 1. Retarget OpenVDB smoke sequence
    vdb_first = base / "smoke_vdb" / "smoke_0001.vdb"
    if not vdb_first.is_file():
        vdb_first = base / "cache" / "smoke_vdb" / "smoke_0001.vdb"
    if vdb_first.is_file():
        for v in bpy.data.volumes:
            v.filepath = str(vdb_first)
            print(f"RETARGET_VDB: {v.name} -> {v.filepath}", flush=True)
    else:
        raise FileNotFoundError(f"Expected remote OpenVDB cache at {vdb_first}")

    # 2. Retarget CRT pupil image sequence
    crt_first = base / "crt_pupil_seq" / "crt_pupil_0001.png"
    if not crt_first.is_file():
        crt_first = base / "assets" / "textures_2d" / "crt_pupil_seq" / "crt_pupil_0001.png"
    if crt_first.is_file():
        for img in bpy.data.images:
            if "crt_pupil" in img.name.lower() or (img.filepath and "crt_pupil" in img.filepath.lower()):
                img.filepath = str(crt_first)
                img.reload()
                print(f"RETARGET_CRT_SEQ: {img.name} -> {img.filepath}", flush=True)
    else:
        raise FileNotFoundError(f"Expected remote CRT sequence at {crt_first}")


def active_camera_for_frame(scene: bpy.types.Scene, frame: int) -> bpy.types.Object | None:
    markers = sorted([m for m in scene.timeline_markers if m.camera is not None], key=lambda m: m.frame)
    cam = scene.camera
    for m in markers:
        if m.frame <= frame:
            cam = m.camera
    return cam


def render_one_frame(scene: bpy.types.Scene, frame: int, final_path: Path) -> float:
    if final_path.is_file() and final_path.stat().st_size >= 50_000:
        print(f"SKIP_EXISTING: {final_path.name} ({final_path.stat().st_size // 1024} KB)", flush=True)
        return 0.0

    scene.frame_set(frame)
    cam = active_camera_for_frame(scene, frame)
    if cam is not None:
        scene.camera = cam

    tmp_path = final_path.parent / f".tmp_{frame:04d}_{os.getpid()}.png"
    scene.render.filepath = str(tmp_path)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    dt = time.time() - t0

    if not tmp_path.is_file() or tmp_path.stat().st_size < 50_000:
        sz = tmp_path.stat().st_size if tmp_path.is_file() else 0
        raise RuntimeError(f"Invalid rendered PNG {tmp_path} (size={sz} bytes)")
    os.replace(tmp_path, final_path)
    print(f"RENDER_OK: {final_path.name} ({final_path.stat().st_size // 1024} KB) in {dt:.2f}s cam={scene.camera.name}", flush=True)
    return dt


def main() -> None:
    cfg = parse_args()
    out_dir = Path(cfg["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=cfg["blend"])
    retarget_external_caches(cfg["assets_dir"])
    configure_cycles_gpu(cfg["device"], cfg["threads"])

    scene = bpy.context.scene
    scene.cycles.samples = cfg["samples"]
    scene.render.resolution_percentage = 100

    if cfg["proof"]:
        total_t = 0.0
        for sid, frame in PROOF_LIST:
            total_t += render_one_frame(scene, frame, out_dir / f"proof_{sid}_f{frame:04d}.png")
        print(f"PROOF_PACK_DONE: 4 frames in {total_t:.1f}s", flush=True)
    else:
        for f in range(cfg["start"], cfg["end"] + 1, cfg["step"]):
            render_one_frame(scene, f, out_dir / f"frame_{f:04d}.png")
        print("RANGE_DONE", flush=True)


if __name__ == "__main__":
    main()
