"""Blender 4.5.0 RTX 5090 OptiX + GPU OIDN atomic parallel worker for Dune V3.

Features:
- Cycles OPTIX + OPENIMAGEDENOISE (denoising_use_gpu=True) + use_persistent_data=True
- Fixed CPU thread cap per worker (--threads 8) for 2-3x parallel Blender instances
- Atomic per-frame writes (.tmp_<f>_<pid>.png -> frame_<f:04d>.png via os.replace)
- Automatic resume skipping existing valid PNGs >= 50 KB (preemption-safe!)
"""

import argparse
import json
import os
from pathlib import Path
import struct
import sys
import time
import zlib

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from flight_and_cameras_v3 import SHOTS
import dune_terrain_fx_v3 as fx

DOMAINS = {
    "S01": ("macro_bounce",),
    "S07": ("macro_bounce",),
    "S02": ("tread_rooster",),
    **{f"S{i:02}": ("deck_flood_mpm",) for i in range(8, 11)},
    **{f"S{i:02}": ("tooth_bite_mpm", "maw_waterfalls") for i in range(11, 15)},
    "S15": ("aftermath_sand",),
}

MIN_PNG_BYTES = 51200  # 50 KB minimum valid frame guard


def configure_optix_5090(scene, threads, samples, adaptive, min_samples, persistent):
    names = fx.configure_device_v3(scene, "OPTIX")
    scene.render.threads_mode = "FIXED"
    scene.render.threads = threads
    scene.render.use_persistent_data = persistent

    c = scene.cycles
    c.samples = samples
    if adaptive > 0.0:
        c.use_adaptive_sampling = True
        c.adaptive_threshold = adaptive
        c.adaptive_min_samples = min_samples
    else:
        c.use_adaptive_sampling = False
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    if hasattr(c, "denoising_use_gpu"):
        c.denoising_use_gpu = True
    if hasattr(c, "denoising_input_passes"):
        c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    print(
        f"[5090-worker] OPTIX={names} threads={threads} samples={samples} "
        f"adaptive={adaptive} persistent={persistent} gpu_oidn={getattr(c, 'denoising_use_gpu', None)}",
        flush=True,
    )
    return names


def valid_png(path, w, h, min_bytes=MIN_PNG_BYTES):
    if not path.is_file():
        return False
    size = path.stat().st_size
    if size < min_bytes:
        return False
    with path.open("rb") as file:
        if file.read(8) != b"\x89PNG\r\n\x1a\n":
            return False
        seen_idat = False
        while header := file.read(8):
            if len(header) != 8:
                return False
            chunk_len, kind = struct.unpack(">I4s", header)
            if chunk_len > size:
                return False
            data = file.read(chunk_len)
            if file.read(4) != struct.pack(">I", zlib.crc32(kind + data)):
                return False
            if kind == b"IHDR" and data[:8] != struct.pack(">II", w, h):
                return False
            if kind == b"IDAT":
                seen_idat = True
            if kind == b"IEND":
                return seen_idat
    return False


def preflight_shot(scene, shot, frames, sand_dir, vdb_dir):
    caches = {}
    for name in DOMAINS.get(shot, ()):
        folder = sand_dir / name
        m = json.loads((folder / "manifest.json").read_text())
        if (
            m["domain"] != name
            or m["fps"] != 24
            or m["version"] != 3
            or m["count"] <= 0
            or any(str(f) not in m["frames"] for f in frames)
        ):
            raise ValueError(f"Invalid {name} manifest or frame range")
        if name in ("deck_flood_mpm", "tooth_bite_mpm") and m.get("rigid") != scene["rigid_sha256"]:
            raise ValueError(f"{name} rigid hash mismatch")
        for f in frames:
            if (folder / f"{f:04d}.bin").stat().st_size != 28 * m["count"]:
                raise ValueError(f"Invalid {name} frame {f}")
        caches[name] = m
    for o in scene.objects:
        if not o.get("dune_cache"):
            continue
        v = o.data
        active = [f - v.frame_start + 1 for f in frames if 0 <= f - v.frame_start < v.frame_duration]
        if not active:
            continue
        folder = vdb_dir / o["dune_cache"]
        meta = json.loads((folder / "manifest.json").read_text())
        v.filepath = str(folder / "fluid_data_0001.vdb")
        for i in active:
            p = folder / f"fluid_data_{i:04d}.vdb"
            if not p.is_file() or p.stat().st_size != meta["grids"][i - 1]["bytes"]:
                raise ValueError(f"Corrupt VDB {p}")
    return caches


def render_shot(scene, shot, frames, out_dir, res, sand_dir, vdb_dir, tex_dir, worker_tag):
    import bpy

    out_dir.mkdir(parents=True, exist_ok=True)
    todo = [f for f in frames if not valid_png(out_dir / f"frame_{f:04d}.png", *res)]
    if not todo:
        print(f"[{worker_tag}] {shot} already complete ({len(frames)} frames >= 50KB), skipping.", flush=True)
        return

    manifests = preflight_shot(scene, shot, todo, sand_dir, vdb_dir)
    cuts = [(m, m.camera) for m in scene.timeline_markers if m.camera]
    (camera,) = [cam for m, cam in cuts if m.frame == SHOTS[shot].lo]
    before = set(scene.objects)
    shells = {o: o.hide_render for o in before if o.get("erg_shell")}

    try:
        for marker, _ in cuts:
            marker.camera = None
        scene.camera = camera
        scene.render.resolution_x, scene.render.resolution_y = res
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.image_settings.color_depth = "8"
        scene.render.image_settings.compression = 15
        scene.render.use_file_extension = True

        if shot in ("S01", "S07"):
            for o in shells:
                o.hide_render = True
            fx.build_macro_crest_v3(scene, tex_dir=tex_dir)

        layers = {
            name: fx.setup_mpm_pointcloud_layer(scene, m["count"], name) for name, m in manifests.items()
        }

        for idx, f in enumerate(todo, 1):
            final_path = out_dir / f"frame_{f:04d}.png"
            if valid_png(final_path, *res):
                continue
            t0 = time.perf_counter()
            scene.frame_set(f)
            for name, layer in layers.items():
                fx.update_mpm_pointcloud_frame(layer, sand_dir / name, f, manifests[name])
                if hasattr(layer.data, "update"):
                    layer.data.update()
                layer.update_tag()
            bpy.context.view_layer.update()

            if scene.camera != camera:
                raise RuntimeError(f"Unexpected camera change at F{f}")

            tmp_path = out_dir / f".tmp_{f:04d}_{os.getpid()}.png"
            scene.render.filepath = str(tmp_path)
            status = bpy.ops.render.render(write_still=True)
            if "FINISHED" not in status or not valid_png(tmp_path, *res):
                tmp_path.unlink(missing_ok=True)
                raise RuntimeError(f"Render failed or <50KB for {shot} F{f}")
            os.replace(tmp_path, final_path)
            dt = time.perf_counter() - t0
            print(
                f"[{worker_tag}] {shot} F{f:04d} ({idx}/{len(todo)}) "
                f"{dt:.2f}s size={final_path.stat().st_size//1024}KB",
                flush=True,
            )
    finally:
        for marker, cam in cuts:
            marker.camera = cam
        for o, old in shells.items():
            o.hide_render = old
        for o in set(scene.objects) - before:
            mesh = o.data if o.type == "MESH" else None
            bpy.data.objects.remove(o, do_unlink=True)
            if mesh and not mesh.users:
                bpy.data.meshes.remove(mesh)


def main(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--work-dir", type=Path, required=True)
    p.add_argument("--shots", required=True, help="Comma-separated shot names, e.g. S01,S05,S06")
    p.add_argument("--frames", help="Optional explicit frame list (single shot test)")
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--samples", type=int, default=96)
    p.add_argument("--adaptive", type=float, default=0.01)
    p.add_argument("--min-samples", type=int, default=24)
    p.add_argument("--threads", type=int, default=8)
    p.add_argument("--no-persistent", action="store_true")
    p.add_argument("--worker-tag", default="W0")
    a = p.parse_args(argv)

    import bpy

    scene = bpy.context.scene
    if scene.render.fps != 24 or scene.get("living_teeth") != 1440:
        raise RuntimeError("Load the verified V3 blend before -P")

    base = a.work_dir.resolve()
    sand_dir = base / "sand_cache"
    vdb_dir = base / "vdb_cache"
    tex_dir = base / "assets/textures"
    res = (1920, 804)

    configure_optix_5090(
        scene,
        threads=a.threads,
        samples=a.samples,
        adaptive=a.adaptive,
        min_samples=a.min_samples,
        persistent=not a.no_persistent,
    )

    shot_list = [s.strip() for s in a.shots.split(",") if s.strip()]
    for shot in shot_list:
        s = SHOTS[shot]
        if a.frames:
            frames = [int(x) for x in a.frames.split(",")]
        else:
            frames = list(range(s.lo, s.hi + 1))
        render_shot(scene, shot, frames, a.out_dir, res, sand_dir, vdb_dir, tex_dir, a.worker_tag)

    print(f"[{a.worker_tag}] ALL ASSIGNED SHOTS COMPLETE ({','.join(shot_list)})", flush=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
