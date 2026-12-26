"""Blender 4.3.2 worker. Load the V3 blend before passing -P with --proof-pack or --shot."""

import argparse
import json
import os
from pathlib import Path
import subprocess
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
STILLS = {"S02": 76, "S06": 432, "S11": 768, "S13": 865, "S14": 914, "S15": 1080}
CLIPS = {
    "S02": (49, 108, "proof_S02_sand_treads"),
    "S06": (395, 466, "proof_S06_wormsign_wind"),
    "S11": (745, 792, "proof_S11_living_worm"),
    "S15": (1009, 1080, "proof_S15_alive_aftermath"),
}


def gpu(scene, device):
    errors = []
    for kind in ("OPTIX", "CUDA") if device in ("AUTO", "OPTIX") else (device,):
        try:
            names = fx.configure_device_v3(scene, kind)
        except (RuntimeError, TypeError, ValueError) as exc:
            errors.append(f"{kind} unavailable: {exc}")
            print(errors[-1], flush=True)
            continue
        print("Cycles", kind, names, flush=True)
        return kind
    raise RuntimeError(" / ".join(errors))


def preflight(scene, shot, frames, a):
    caches = {}
    for name in DOMAINS.get(shot, ()):
        folder = a.sand_dir / name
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
            raise ValueError(f"{name} must be baked with the same --rigid-cache")
        for f in frames:
            if (folder / f"{f:04d}.bin").stat().st_size != 28 * m["count"]:
                raise ValueError(f"Invalid {name} frame {f}")
        # CRC, finite values and radii are checked on injection by the FX module.
        caches[name] = m
    for o in scene.objects:
        if not o.get("dune_cache"):
            continue
        v = o.data
        active = [f - v.frame_start + 1 for f in frames if 0 <= f - v.frame_start < v.frame_duration]
        if not active:
            continue
        folder = a.vdb_dir / o["dune_cache"]
        meta = json.loads((folder / "manifest.json").read_text())
        if (
            not v.is_sequence
            or v.frame_offset
            or meta["version"] != 3
            or meta["name"] != o["dune_cache"]
            or meta["frames"] != v.frame_duration
            or len(meta["grids"]) != v.frame_duration
        ):
            raise ValueError(f"Invalid VDB sequence {folder}")
        v.filepath = str(folder / "fluid_data_0001.vdb")
        for i in active:
            path = folder / f"fluid_data_{i:04d}.vdb"
            with path.open("rb") as file:
                if file.read(4) != b" BDV" or path.stat().st_size != meta["grids"][i - 1]["bytes"]:
                    raise ValueError(f"Corrupt VDB {path}")
    return caches


def valid_png(path, w, h):
    import struct

    if not path.is_file():
        return False
    with path.open("rb") as file:
        if file.read(8) != b"\x89PNG\r\n\x1a\n":
            return False
        seen = False
        while header := file.read(8):
            if len(header) != 8:
                return False
            size, kind = struct.unpack(">I4s", header)
            if size > path.stat().st_size:
                return False
            data = file.read(size)
            if file.read(4) != struct.pack(">I", zlib.crc32(kind + data)):
                return False
            if kind == b"IHDR" and data[:8] != struct.pack(">II", w, h):
                return False
            if kind == b"IDAT":
                seen = True
            if kind == b"IEND":
                return seen
    return False


def render(scene, shot, frames, out, res, samples, a):
    import bpy

    out.mkdir(parents=True, exist_ok=True)
    frames = [f for f in frames if not (a.resume and valid_png(out / f"{f:04d}.png", *res))]
    if not frames:
        print("Resume complete", shot, out, flush=True)
        return
    manifests = preflight(scene, shot, frames, a)
    cuts = [(m, m.camera) for m in scene.timeline_markers if m.camera]
    (camera,) = [cam for m, cam in cuts if m.frame == SHOTS[shot].lo]
    before = set(scene.objects)
    shells = {o: o.hide_render for o in before if o.get("erg_shell")}
    try:
        # Prevent Cycles from evaluating a different camera at subframe shutter times.
        for marker, _ in cuts:
            marker.camera = None
        scene.camera = camera
        scene.cycles.samples = samples
        if getattr(a, "adaptive", 0.0) > 0.0:
            scene.cycles.use_adaptive_sampling = True
            scene.cycles.adaptive_threshold = float(a.adaptive)
            scene.cycles.adaptive_min_samples = int(a.min_samples)
        if getattr(a, "gpu_denoise", False):
            scene.cycles.use_denoising = True
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
            if hasattr(scene.cycles, "denoising_use_gpu"):
                scene.cycles.denoising_use_gpu = True
        scene.render.resolution_x, scene.render.resolution_y = res
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.image_settings.color_depth = "8"
        scene.render.use_file_extension = True
        if shot in ("S01", "S07"):
            for o in shells:
                o.hide_render = True
            fx.build_macro_crest_v3(scene, tex_dir=a.tex_dir)
        layers = {
            name: fx.setup_mpm_pointcloud_layer(scene, m["count"], name) for name, m in manifests.items()
        }
        for f in frames:
            start = time.perf_counter()
            scene.frame_set(f)
            for name, layer in layers.items():
                fx.update_mpm_pointcloud_frame(layer, a.sand_dir / name, f, manifests[name])
            if scene.camera != camera:
                raise RuntimeError(f"Unexpected camera change at {f}")
            path = out / f"{f:04d}.png"
            tmp = path.with_suffix(f".{os.getpid()}.tmp.png")
            scene.render.filepath = str(tmp)
            try:
                status = bpy.ops.render.render(write_still=True)
            except RuntimeError as exc:
                if a.active != "OPTIX" or "optix" not in str(exc).lower():
                    raise
                print("OptiX render failed, retrying CUDA", exc, flush=True)
                a.active = gpu(scene, "CUDA")
                status = bpy.ops.render.render(write_still=True)
            if "FINISHED" not in status or not valid_png(tmp, *res):
                raise RuntimeError(f"Render failed {shot} F{f}")
            tmp.replace(path)
            print(shot, f, path, round(time.perf_counter() - start, 3), flush=True)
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


def encode(a, folder, lo, hi, name):
    tmp = a.out_dir / (name + ".pending.mp4")
    subprocess.run(
        [
            a.ffmpeg,
            "-loglevel",
            "error",
            "-y",
            "-framerate",
            "24",
            "-start_number",
            str(lo),
            "-i",
            str(folder / "%04d.png"),
            "-frames:v",
            str(hi - lo + 1),
            "-an",
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(tmp),
        ],
        check=True,
    )
    # Run OpenCV in Colab's Python, not the bundled Blender interpreter.
    result = subprocess.run(
        [
            a.python,
            str(ROOT / "qa_motion_v3.py"),
            str(tmp),
            "--first-frame",
            str(lo),
            "--expected-frames",
            str(hi - lo + 1),
            "--out-dir",
            str(a.out_dir / "qa" / name),
        ]
    )
    if result.returncode:
        print("BLOCKED", name, tmp, flush=True)
        return False
    dest = a.out_dir / (name + ".mp4")
    tmp.replace(dest)
    report = a.out_dir / "qa" / name / "motion.json"
    data = json.loads(report.read_text())
    data["source"] = str(dest)
    report.write_text(json.dumps(data, indent=2))
    return True


def proof_pack(scene, a):
    for shot, f in STILLS.items():
        render(scene, shot, [f], a.out_dir / "stills", (1920, 804), 96, a)
    failed = []
    for shot, (lo, hi, name) in CLIPS.items():
        folder = a.out_dir / "frames" / shot
        render(scene, shot, range(lo, hi + 1), folder, a.clip_res, a.clip_samples, a)
        if not encode(a, folder, lo, hi, name):
            failed.append(name)
    if failed:
        raise RuntimeError(f"Motion QA failed: {failed}")


def dimensions(value):
    values = tuple(map(int, value.lower().split("x")))
    if len(values) != 2 or min(values) < 4:
        raise argparse.ArgumentTypeError("Use WIDTHxHEIGHT")
    return values


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--proof-pack", action="store_true")
    mode.add_argument("--shot", choices=list(SHOTS))
    p.add_argument("--device", choices=["AUTO", "OPTIX", "CUDA", "CPU"], default="AUTO")
    p.add_argument("--work-dir", type=Path)
    for name in ("sand-dir", "vdb-dir", "out-dir", "tex-dir"):
        p.add_argument("--" + name, type=Path)
    p.add_argument("--frames")
    p.add_argument("--start", type=int)
    p.add_argument("--end", type=int)
    p.add_argument("--samples", type=int, default=96)
    p.add_argument("--adaptive", type=float, default=0.0)
    p.add_argument("--min-samples", type=int, default=24)
    p.add_argument("--gpu-denoise", action="store_true")
    p.add_argument("--res", type=dimensions, default="1920x804")
    p.add_argument("--clip-samples", type=int, choices=range(32, 49), default=40)
    p.add_argument("--clip-res", type=dimensions, choices=[(1280, 536), (1920, 804)], default="1280x536")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--python", default="python3")
    a = p.parse_args(argv)
    limits = a.start is not None or a.end is not None
    if (a.frames is not None and limits) or (a.proof_pack and (limits or a.frames is not None)):
        p.error("Choose a proof pack, frame list or range")
    if a.samples < 1:
        p.error("Expected positive samples")
    if a.shot:
        shot = SHOTS[a.shot]
        lo = shot.lo if a.start is None else a.start
        hi = shot.hi if a.end is None else a.end
        frames = list(map(int, a.frames.split(","))) if a.frames is not None else list(range(lo, hi + 1))
        if not frames or min(frames) < shot.lo or max(frames) > shot.hi:
            p.error(f"{a.shot} requires frames {shot.lo}..{shot.hi}")
    import bpy

    scene = bpy.context.scene
    if scene.render.fps != 24 or scene.render.fps_base != 1 or scene.get("living_teeth") != 1440:
        p.error("Load the 24 fps V3 blend before -P")
    base = (a.work_dir or Path(bpy.data.filepath).parent).resolve()
    for key, default in dict(
        sand_dir="sand_cache",
        vdb_dir="vdb_cache",
        tex_dir="assets/textures",
        out_dir="proof_pack" if a.proof_pack else "frames",
    ).items():
        setattr(a, key, (base / (getattr(a, key) or default)).resolve())
    a.active = gpu(scene, a.device)
    if a.proof_pack:
        proof_pack(scene, a)
    else:
        render(scene, a.shot, frames, a.out_dir, a.res, a.samples, a)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
