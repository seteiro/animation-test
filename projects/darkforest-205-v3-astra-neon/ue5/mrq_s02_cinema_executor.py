"""UE 5.8.4 Dual-Mode Movie Render Queue Executor for S02 Cinema Photorealism.

Supports both:
  - `--renderer pathtracer` : UE 5.8.4 hardware Path Tracer (`MoviePipelineDeferredPass_PathTracer`)
                              with 64-512 SPP + GPU NNEDenoiser/OIDN (`r.PathTracing.Denoiser=1`)
  - `--renderer hwrays`     : High-Quality Hardware Ray Tracing Lumen (`MoviePipelineDeferredPassBase`)
                              with 4x8 spatial/temporal AA + HWRT hit-lighting reflections & VolumetricFog

Outputs native 1920x804 or 3840x1608 PNG (Filmic ACES) and/or Linear Rec.709 HALF EXR with atomic staging,
binary PNG CRC & resolution checks, and EXR scanline NaN/Inf verification.

Usage:
  Inside UE 5.8.4 (-game):
    Imported via `Content/Python/init_unreal.py` (`import mrq_s02_cinema_executor`) and launched with:
      -MoviePipelineLocalExecutorClass=/Script/MovieRenderPipelineCore.MoviePipelinePythonHostExecutor
      -ExecutorPythonClass=/Engine/PythonTypes.S02CinemaMRQExecutor
  Local dry-run validation:
    python3 s02_cinema/ue5/mrq_s02_cinema_executor.py --renderer pathtracer --spp 128 --format both --dry-run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import sys
import time
import traceback
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import unreal as ue
    IN_UNREAL = True
except ImportError:
    ue = None  # type: ignore[assignment]
    IN_UNREAL = False


MAP = "/Game/Maps/DarkForest205_S02Cinema"
SEQ = "/Game/Cinematics/SEQ_S02Cinema"
RES_X = 1920
RES_Y = 804
SIZE = (RES_X, RES_Y)

VALID_RENDERERS = ("pathtracer", "hwrays")
VALID_FORMATS = ("png", "exr")


def object_path(asset_path: str) -> str:
    return asset_path + "." + asset_path.split("/")[-1]


def atomic_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def renderer_profile(renderer: str, spp: int = 128) -> Dict[str, Any]:
    """Return verified UE 5.8.4 MRQ pass, AA sampling, and CVar profile."""
    if renderer not in VALID_RENDERERS:
        raise ValueError(f"Unsupported renderer '{renderer}', expected one of {VALID_RENDERERS}")
    if renderer == "pathtracer":
        spp_clamped = max(16, min(1024, int(spp)))
        return {
            "renderer": "pathtracer",
            "pass_class": "MoviePipelineDeferredPass_PathTracer",
            "spatial_samples": spp_clamped,
            "temporal_samples": 1,
            "engine_warmup": 16,
            "render_warmup": 4,
            "cvars": {
                # FRAME_OPEN fixes sampling time. Disable the screen-space velocity
                # pass as well: random-access first frames have no valid history.
                "r.MotionBlurQuality": 0.0,
                "r.MotionBlur.Amount": 0.0,
                "r.PathTracing.FilterWidth": 1.5,
                "r.PathTracing.Denoiser": 1.0,
                "r.PathTracing.MaxBounces": 8.0,
                "r.PathTracing.MaxPathIntensity": 20.0,
                "r.PathTracing.VisibleLights": 1.0,
                "r.RayTracing.Culling": 0.0,
            },
        }
    return {
        "renderer": "hwrays",
        "pass_class": "MoviePipelineDeferredPassBase",
        "spatial_samples": 4,
        "temporal_samples": 8,
        "engine_warmup": 32,
        "render_warmup": 8,
        "cvars": {
            "r.Lumen.HardwareRayTracing": 1.0,
            "r.Lumen.HardwareRayTracing.LightingMode": 2.0,
            "r.Lumen.Reflections.HardwareRayTracing.Translucent.Refraction.EnableForProject": 1.0,
            "r.RayTracing.Translucency": 1.0,
            "r.VolumetricFog.GridPixelSize": 4.0,
            "r.VolumetricFog.GridSizeZ": 128.0,
        },
    }


# ---------------------------------------------------------------------------
# Binary PNG & Linear HALF EXR Validators (stock Python stdlib only)
# ---------------------------------------------------------------------------
def validate_png(data: bytes, path: Path, size=SIZE) -> None:
    width, height = size
    if len(data) < (153601 if width >= 3840 else 51200) or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Invalid or undersized PNG ({len(data)} bytes): {path}")
    if struct.unpack_from(">IIB", data, 16) != (*size, 8) or data[25] not in (2, 6):
        raise ValueError(f"Expected native {width}x{height} 8-bit RGB(A) PNG: {path}")
    pos, compressed = 8, bytearray()
    tag = b""
    while pos < len(data):
        count, tag = struct.unpack_from(">I4s", data, pos)
        end = pos + count + 8
        if zlib.crc32(data[pos + 4:end]) != struct.unpack_from(">I", data, end)[0]:
            raise ValueError(f"PNG CRC mismatch: {path}")
        if tag == b"IDAT":
            compressed.extend(data[pos + 8:end])
        pos = end + 4
    stride = 1 + width * (3 if data[25] == 2 else 4)
    if tag != b"IEND" or len(zlib.decompress(compressed)) != height * stride:
        raise ValueError(f"Incomplete PNG scanline payload: {path}")


def validate_exr(data: bytes, path: Path, size=SIZE) -> None:
    width, height = size
    if data[:4] != b"\x76\x2f\x31\x01":
        raise ValueError(f"Invalid EXR signature: {path}")
    pos, attrs = 8, {}
    while data[pos]:
        end = data.index(b"\0", pos)
        key = data[pos:end]
        pos = data.index(b"\0", end + 1) + 1
        count = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        attrs[key] = data[pos:pos + count]
        pos += count
    if struct.unpack("<4i", attrs[b"dataWindow"]) != (0, 0, width - 1, height - 1):
        raise ValueError(f"Unexpected EXR dataWindow: {path}")
    raw, channels, i = attrs[b"channels"], [], 0
    while raw[i]:
        end = raw.index(b"\0", i)
        channels.append(raw[i:end])
        if struct.unpack_from("<i", raw, end + 1)[0] != 1:
            raise ValueError(f"Expected HALF EXR channels: {path}")
        i = end + 17
    if not {b"R", b"G", b"B"} <= set(channels) or attrs[b"compression"] != b"\0":
        raise ValueError(f"Expected uncompressed RGB(A) EXR: {path}")
    offsets = struct.unpack_from(f"<{height}Q", data, pos + 1)
    for y, off in enumerate(offsets):
        row, count = struct.unpack_from("<iI", data, off)
        if row != y or count != width * len(channels) * 2 or off + 8 + count > len(data):
            raise ValueError(f"Incomplete EXR scanline {y}: {path}")
        if re.search(b"[\x7c-\x7f\xfc-\xff]", data[off + 9:off + 8 + count:2]):
            raise ValueError(f"Non-finite HALF (NaN/Inf) on EXR scanline {y}: {path}")


def validate_frame(path: Path, size=SIZE) -> str:
    data = path.read_bytes()
    if path.suffix.lower() == ".png":
        validate_png(data, path, size)
    elif path.suffix.lower() == ".exr":
        validate_exr(data, path, size)
    else:
        raise ValueError(f"Unsupported output extension: {path}")
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# UE 5.8.4 MRQ Job Builder & Host Executor
# ---------------------------------------------------------------------------
def _apply_cvars(cvar_setting: Any, mapping: Dict[str, float]) -> None:
    for k, v in mapping.items():
        if hasattr(cvar_setting, "add_or_update_console_variable"):
            cvar_setting.add_or_update_console_variable(k, float(v))
        else:
            cvar_setting.start_console_commands.append(f"{k} {v}")


def add_s02_job(
    queue: Any,
    renderer: str,
    fmt: str,
    stage_dir: Path,
    spp: int = 128,
    frame_index: int = 0,
    map_path: str = MAP,
    seq_path: str = SEQ,
    file_prefix: str = "S02_cinema",
    end_frame: Optional[int] = None,
    size: Tuple[int,int] = SIZE,
) -> Any:
    """Configure a single MRQ job for either UE 5.8.4 Path Tracer or HWRT Lumen."""
    profile = renderer_profile(renderer, spp=spp)
    job = queue.allocate_new_job(ue.MoviePipelineExecutorJob)
    job.job_name = f"{file_prefix}_{renderer}_{fmt}_{frame_index:04d}"
    job.map = ue.SoftObjectPath(object_path(map_path))
    job.sequence = ue.SoftObjectPath(object_path(seq_path))

    config = job.get_configuration()
    add = config.find_or_add_setting_by_class

    out = add(ue.MoviePipelineOutputSetting)
    out.output_directory = ue.DirectoryPath(path=stage_dir.as_posix())
    out.file_name_format = f"{file_prefix}_{renderer}_{{frame_number}}"
    out.output_resolution = ue.IntPoint(*size)
    out.zero_pad_frame_numbers = 4
    out.use_custom_playback_range = True
    out.custom_start_frame = int(frame_index)
    out.custom_end_frame = end_frame if end_frame is not None else int(frame_index) + 1
    out.override_existing_output = True

    aa = add(ue.MoviePipelineAntiAliasingSetting)
    aa.spatial_sample_count = profile["spatial_samples"]
    aa.temporal_sample_count = profile["temporal_samples"]
    aa.override_anti_aliasing = True
    aa.anti_aliasing_method = ue.AntiAliasingMethod.AAM_NONE
    aa.use_camera_cut_for_warm_up = False
    aa.engine_warm_up_count = profile["engine_warmup"]
    aa.render_warm_up_frames = True
    aa.render_warm_up_count = profile["render_warmup"]

    add(ue.MoviePipelineCameraSetting).shutter_timing = ue.MoviePipelineShutterTiming.FRAME_OPEN

    pass_cls = getattr(ue, profile["pass_class"])
    render_pass = add(pass_cls)
    if renderer == "pathtracer" and hasattr(render_pass, "reference_motion_blur"):
        render_pass.reference_motion_blur = False

    cvars = add(ue.MoviePipelineConsoleVariableSetting)
    _apply_cvars(cvars, profile["cvars"])

    add(ue.MoviePipelineColorSetting).disable_tone_curve = (fmt == "exr")
    if fmt == "png":
        add(ue.MoviePipelineImageSequenceOutput_PNG)
    elif fmt == "exr":
        exr = add(ue.MoviePipelineImageSequenceOutput_EXR)
        exr.set_editor_property("multilayer", True)
        if hasattr(exr, "multipart"):
            exr.set_editor_property("multipart", False)
        exr.set_editor_property("compression", ue.EXRCompressionFormat.NONE)
    else:
        raise ValueError(f"Unsupported format: {fmt}")
    return job


_state: Dict[str, Any] = {}


def _job_manifest_path() -> Path:
    proj_root = Path(ue.Paths.convert_relative_path_to_full(ue.Paths.project_dir()))
    return Path(os.environ.get("S02_JOB", proj_root / "Jobs" / "s02_job.json"))


def requested_frames(cfg):
    if cfg.get("proof_frames"):
        return cfg["proof_frames"]
    if cfg.get("start_frame") is not None:
        return list(range(cfg["start_frame"], cfg["end_frame"]))
    return [cfg["frame_index"]]


def spans(frames):
    # Keep proof order. Resume missing contiguous runs without per-frame warmups.
    for i, n in enumerate(frames):
        if i == 0 or n != frames[i-1]+1:
            first = n
        if i+1 == len(frames) or frames[i+1] != n+1:
            yield first, n+1


def publish(final=False):
    renderer, fmt, stage, pending, t0 = _state["current"]
    for n, name in list(pending.items()):
        path = stage / name
        if not path.exists():
            if final:
                raise RuntimeError(f"Missing {path}")
            break
        try:
            digest = validate_frame(path, _state["size"])
            dst = _state["output"] / name
            tmp = dst.with_name(f".tmp_{n:04d}_{os.getpid()}.{fmt}")
            os.replace(path, tmp)
            os.replace(tmp, dst)
        except (OSError, ValueError, struct.error, zlib.error, IndexError):
            # The image writer may still be flushing the PNG.
            if final:
                raise
            break
        dt = round(time.perf_counter()-t0, 3)
        _state["files"][name] = digest
        _state["timings"][name] = dict(elapsed=dt, bytes=dst.stat().st_size)
        del pending[n]
        ue.log(f"[S02MRQ] Verified {name} at {dt}s")


if IN_UNREAL:
    def _finish(executor: Any, error: Optional[str] = None) -> None:
        try:
            if error:
                ue.log_error(f"[S02MRQ] {error}")
            job_path = _job_manifest_path()
            atomic_json(job_path.parent / "done.json", {
                "success": error is None,
                "error": error,
                "job_id": _state.get("job_id", job_path.parent.name),
                "files": _state.get("files", {}),
                "timings": _state.get("timings", {}),
                "runs": _state.get("runs", []),
            })
        finally:
            executor.active_pipeline = None
            executor.on_executor_finished_impl()
            if hasattr(ue.SystemLibrary, "quit_editor"):
                ue.SystemLibrary.quit_editor()

    def _advance(executor: Any) -> None:
        if not _state["work"]:
            _finish(executor, None)
            return
        job, renderer, fmt, stage_dir, target_name = _state["work"].pop(0)
        _state["current"] = (renderer, fmt, stage_dir, target_name, time.perf_counter())
        job.get_configuration().initialize_transient_settings()
        executor.active_pipeline = ue.new_object(
            executor.target_pipeline_class,
            outer=executor.get_last_loaded_world(),
            base_type=ue.MoviePipeline,
        )
        executor.active_pipeline.on_movie_pipeline_work_finished_delegate.add_function_unique(
            executor, "on_s02_pipeline_finished"
        )
        ue.log(f"[S02MRQ] START {renderer} ({fmt}) -> {target_name}")
        executor.active_pipeline.initialize(job)

    @ue.uclass()
    class S02CinemaMRQExecutor(ue.MoviePipelinePythonHostExecutor):
        active_pipeline = ue.uproperty(ue.MoviePipeline)
        render_queue = ue.uproperty(ue.MoviePipelineQueue)
        next_job = ue.uproperty(bool)

        @ue.ufunction(override=True)
        def execute_delayed(self, in_pipeline_queue: Any) -> None:
            try:
                job_path = _job_manifest_path()
                manifest = json.loads(job_path.read_text(encoding="utf-8-sig"))
                size = tuple(manifest.get("resolution", SIZE))
                if len(size) != 2 or min(size) < 1:
                    raise ValueError("Invalid output dimensions")
                out_dir = Path(manifest.get("cache_dir", job_path.parent)) / "frames"
                out_dir.mkdir(parents=True, exist_ok=True)

                renderers = manifest.get("renderers") or [manifest.get("renderer", "pathtracer")]
                formats = manifest.get("formats", ["png", "exr"])
                spp = int(manifest.get("spp", 128))
                frame_index = int(manifest.get("frame_index", 0))
                map_path = manifest.get("map", MAP)
                seq_path = manifest.get("sequence", SEQ)
                prefix = manifest.get("file_prefix", "S02_cinema")

                shot = manifest.get("v3_shot")
                if shot and (not map_path.endswith("_"+shot) or not seq_path.endswith("_"+shot)):
                    raise ValueError("V3 map and camera cut must belong to the same shot")
                self.next_job = False
                self.render_queue = ue.new_object(ue.MoviePipelineQueue, outer=self)
                _state.clear()
                _state.update(
                    job_id=manifest.get("job_id", job_path.parent.name),
                    output=out_dir, size=size,
                    work=[],
                    files={},
                    timings={},
                )

                for renderer in renderers:
                    for fmt in formats:
                        if fmt not in VALID_FORMATS:
                            raise ValueError(f"Invalid format in manifest: {fmt}")
                        missing = []
                        for n in requested_frames(manifest):
                            name = f"{prefix}_{renderer}_{n:04d}.{fmt}"
                            dst = out_dir / name
                            if dst.is_file():
                                try:
                                    _state["files"][name] = validate_frame(dst, size)
                                    continue
                                except (OSError, ValueError, struct.error, zlib.error, IndexError, KeyError):
                                    ue.log_warning(f"[S02MRQ] Replacing invalid {name}")
                            missing.append(n)
                        for first, end in spans(missing):
                            stage = job_path.parent / f"stage_{os.getpid()}_{renderer}_{fmt}_{first}"
                            stage.mkdir(parents=True, exist_ok=True)
                            names = {n:f"{prefix}_{renderer}_{n:04d}.{fmt}" for n in range(first,end)}
                            job = add_s02_job(self.render_queue, renderer, fmt, stage, spp,
                                              first, map_path, seq_path, prefix, end, size)
                            _state["work"].append((job, renderer, fmt, stage, names))

                _advance(self)
            except Exception:
                _finish(self, traceback.format_exc())

        @ue.ufunction(override=True)
        def is_rendering(self) -> bool:
            return bool(self.active_pipeline or self.next_job)

        @ue.ufunction(override=True)
        def on_begin_frame(self) -> None:
            super(S02CinemaMRQExecutor, self).on_begin_frame()
            if self.active_pipeline and _state.get("current"):
                publish()
            if self.next_job:
                self.next_job = False
                try:
                    _advance(self)
                except Exception:
                    _finish(self, traceback.format_exc())

        @ue.ufunction(ret=None, params=[ue.MoviePipelineOutputData])
        def on_s02_pipeline_finished(self, results: Any) -> None:
            try:
                renderer, fmt, stage_dir, target_name, t0 = _state["current"]
                dt = round(time.perf_counter() - t0, 2)
                if not results.success:
                    raise RuntimeError(f"S02 MRQ failed for {renderer}/{fmt}")
                publish(final=True)
                _state.setdefault("runs", []).append(dict(renderer=renderer, format=fmt, seconds=dt))
                ue.log(f"[S02MRQ] DONE {renderer}/{fmt} in {dt}s")
                self.active_pipeline = None
                self.next_job = True
            except Exception:
                _finish(self, traceback.format_exc())


# ---------------------------------------------------------------------------
# Standalone CLI Dry-Run (for local Mac validation without Unreal)
# ---------------------------------------------------------------------------
def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="S02 Cinema UE 5.8.4 MRQ Dual-Mode Executor.")
    parser.add_argument("--renderer", choices=["pathtracer", "hwrays", "both"], default="pathtracer")
    parser.add_argument("--spp", type=int, default=128, help="Samples per pixel for Path Tracer mode (64-512).")
    parser.add_argument("--format", choices=["png", "exr", "both"], default="both")
    parser.add_argument("--frame", type=int, default=0, help="0-based sequence frame index to render.")
    parser.add_argument("--width", type=int, default=RES_X)
    parser.add_argument("--height", type=int, default=RES_Y)
    parser.add_argument("--shot-frames", type=int, choices=(120,144))
    parser.add_argument("--start-frame", type=int)
    parser.add_argument("--end-frame", type=int)
    parser.add_argument("--dry-run", action="store_true", help="Print resolved MRQ job configuration and exit.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = parse_args(argv)
    renderers = list(VALID_RENDERERS) if args.renderer == "both" else [args.renderer]
    formats = list(VALID_FORMATS) if args.format == "both" else [args.format]
    length = args.shot_frames or (120 if (args.width,args.height)==(3840,1608) else 144)
    if not 0 <= args.frame < length or min(args.width,args.height) < 1:
        raise ValueError("Bad frame or size")
    if (args.start_frame, args.end_frame) != (None, None) and not (
        None not in (args.start_frame, args.end_frame) and 0 <= args.start_frame < args.end_frame <= length):
        raise ValueError(f"Use 0 <= start-frame < end-frame <= {length}")
    plan = {
        "dry_run": True,
        "in_unreal": IN_UNREAL,
        "executor_class": "/Engine/PythonTypes.S02CinemaMRQExecutor",
        "map": MAP,
        "sequence": SEQ,
        "resolution": [args.width, args.height],
        "frame_index": args.frame,
        "frames": requested_frames(dict(vars(args), frame_index=args.frame)),
        "formats": formats,
        "profiles": [renderer_profile(r, spp=args.spp) for r in renderers],
    }
    print(json.dumps(plan, indent=2))
    if not args.dry_run and not IN_UNREAL:
        raise RuntimeError("mrq_s02_cinema_executor.py must run inside UnrealEngine -game (or pass --dry-run locally).")


if __name__ == "__main__":
    main()
