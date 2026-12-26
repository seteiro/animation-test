#!/usr/bin/env python3
"""Render Red Coast in one Blender process, then mux exactly the requested range.

    python3 src/render_movie.py
    python3 src/render_movie.py --device cpu --samples 4 --res-x 640 --res-y 360 \
        --frames 168-176 --skip-audio --out output/ignition.mp4

The Python launcher and Blender run this same file. The Blender helpers are also
used by build_world.py and verify_shots.py so QA and delivery share settings.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import world_spec as spec


OUTPUT = Path(spec.OUT_DIR)
WAV = OUTPUT / "audio" / "red_coast_12s.wav"
DEFAULT_MOVIE = OUTPUT / "red_coast_base_1080p.mp4"
FULL_RANGE = (spec.FRAME_START, spec.FRAME_END)


def launch_blender(script, argv):
    if not Path(spec.BLEND_PATH).is_file():
        raise SystemExit(f"Build {spec.BLEND_PATH} with src/build_world.py first.")
    subprocess.run([spec.BLENDER_BIN, "-b", spec.BLEND_PATH,
                    "--python-exit-code", "3", "-P", str(Path(script).resolve()),
                    "--", *argv], check=True)


def select_device(scene, device):
    import bpy

    prefs = bpy.context.preferences.addons["cycles"].preferences
    if device == "metal":
        try:
            prefs.compute_device_type = "METAL"
            devices = prefs.get_devices_for_type("METAL")
            names = [d.name for d in devices if d.type == "METAL"]
            if names:
                for d in devices:
                    d.use = d.type == "METAL"
                scene.cycles.device = "GPU"
                return "METAL / " + ", ".join(names)
            print("No Metal device detected. Falling back to CPU.", flush=True)
        except (AttributeError, RuntimeError, TypeError, ValueError) as error:
            print(f"Metal unavailable ({error}). Falling back to CPU.", flush=True)
    prefs.compute_device_type = "NONE"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    return "CPU"


def configure_cycles(scene, device="metal", samples=48, res_x=1920, res_y=1080):
    r = scene.render
    r.engine = "CYCLES"
    r.fps, r.fps_base = spec.FPS, 1.0
    r.resolution_x, r.resolution_y = res_x, res_y
    r.resolution_percentage = 100
    r.pixel_aspect_x = r.pixel_aspect_y = 1.0
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.use_file_extension = True
    r.use_compositing = True
    # In Blender 4.3 this property belongs to RenderSettings, not CyclesSettings.
    r.use_persistent_data = True
    c = scene.cycles
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_min_samples = min(8, samples)
    c.adaptive_threshold = 0.018
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 7, 2, 3
    c.volume_bounces = 1
    c.transparent_max_bounces = 16
    actual = select_device(scene, device)
    print(f"[Cycles] {actual} | {res_x}x{res_y} | {samples} spp | OIDN", flush=True)
    return actual


def complete(path):
    return path.is_file() and path.stat().st_size > 0


def render_png(scene, camera, frame, path):
    """Publish only completed frames. An interrupted write leaves a .part.png."""
    import bpy

    start = time.perf_counter()
    scene.frame_set(frame)
    scene.camera = camera
    temporary = path.with_suffix(".part.png")
    scene.render.filepath = str(temporary)
    result = bpy.ops.render.render(write_still=True)
    if "FINISHED" not in result or not complete(temporary):
        raise RuntimeError(f"Rendering failed at frame {frame}")
    temporary.replace(path)
    seconds = time.perf_counter() - start
    print(f"[{frame:03d}] {path.name} in {seconds:.2f}s", flush=True)
    return seconds


def frame_range(value):
    try:
        first, _, last = value.partition("-")
        start, end = int(first), int(last or value)
    except ValueError:
        raise argparse.ArgumentTypeError("Use N or START-END, e.g. 1-288") from None
    if not spec.FRAME_START <= start <= end <= spec.FRAME_END:
        raise argparse.ArgumentTypeError("Frames must be ordered and within 1-288.")
    return start, end


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("metal", "cpu"), default="metal")
    parser.add_argument("--samples", type=int, default=48)
    parser.add_argument("--res-x", type=int, default=1920)
    parser.add_argument("--res-y", type=int, default=1080)
    parser.add_argument("--frames", type=frame_range, default=FULL_RANGE, metavar="START-END")
    parser.add_argument("--skip-audio", action="store_true", help="Encode a silent MP4")
    parser.add_argument("--overwrite", action="store_true", help="Render existing PNGs again")
    parser.add_argument("--out", type=Path, help="MP4 destination")
    args = parser.parse_args(argv)
    if args.samples < 1:
        parser.error("Expected a positive sample count.")
    if any(n < 4 or n % 2 for n in (args.res_x, args.res_y)):
        parser.error("yuv420p needs even dimensions of at least 4 pixels.")
    start, end = args.frames
    variant = f"{args.res_x}x{args.res_y}_s{args.samples}"
    args.directory = OUTPUT / "frames" / variant
    if args.out is None:
        args.out = DEFAULT_MOVIE
        if args.frames != FULL_RANGE or (args.res_x, args.res_y) != (1920, 1080):
            args.out = OUTPUT / f"red_coast_{variant}_{start:04d}-{end:04d}.mp4"
    if args.out.suffix.lower() != ".mp4":
        parser.error("--out must end in .mp4")
    return args


def render_sequence(args, paths):
    import bpy

    scene = bpy.context.scene
    configure_cycles(scene, args.device, args.samples, args.res_x, args.res_y)
    camera = scene.objects["RedCoast_HeroCam"]
    for number, path in paths.items():
        if not args.overwrite and complete(path):
            continue
        render_png(scene, camera, number, path)


def encode(args):
    start, end = args.frames
    offset = (start - spec.FRAME_START) / spec.FPS
    duration = (end - start + 1) / spec.FPS
    args.out.parent.mkdir(parents=True, exist_ok=True)
    temp = args.out.with_suffix(".part.mp4")
    command = [spec.FFMPEG_BIN, "-hide_banner", "-loglevel", "warning", "-y",
               "-framerate", str(spec.FPS), "-start_number", str(start),
               "-i", str(args.directory / "frame_%04d.png")]
    if not args.skip_audio:
        subprocess.run([sys.executable, str(Path(spec.SRC_DIR) / "make_audio.py")],
                       check=True)
        command += ["-ss", f"{offset:.9f}", "-i", str(WAV), "-c:a", "aac", "-b:a", "256k"]
    # Limit both streams even when a later PNG is present from another run.
    command += ["-t", f"{duration:.9f}", "-r", str(spec.FPS),
                "-vf", "scale=out_color_matrix=bt709:out_range=tv",
                "-c:v", "libx264", "-preset", "slow", "-crf", "15",
                "-pix_fmt", "yuv420p", "-colorspace", "bt709",
                "-color_primaries", "bt709", "-color_trc", "bt709",
                "-movflags", "+faststart", str(temp)]
    subprocess.run(command, check=True)
    temp.replace(args.out)
    print(f"Movie: {args.out} ({duration:.3f} s)", flush=True)


def main():
    inside = "bpy" in sys.modules
    argv = sys.argv[sys.argv.index("--") + 1:] if inside else sys.argv[1:]
    args = options(argv)
    start, end = args.frames
    paths = {i: args.directory / f"frame_{i:04d}.png" for i in range(start, end + 1)}
    args.directory.mkdir(parents=True, exist_ok=True)
    if inside:
        render_sequence(args, paths)
        return
    if args.overwrite or not all(complete(path) for path in paths.values()):
        launch_blender(__file__, argv)
    missing = [i for i, path in paths.items() if not complete(path)]
    if missing:
        raise SystemExit(f"Missing frames {missing}. Rerun to resume.")
    encode(args)


if __name__ == "__main__":
    main()
