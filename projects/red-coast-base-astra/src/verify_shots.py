#!/usr/bin/env python3
"""Five headless review stills. Run python3 src/verify_shots.py [--device cpu]."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_movie import OUTPUT, configure_cycles, launch_blender, render_png
import world_spec as spec


QA = OUTPUT / "qa"
WIDTH, HEIGHT, SAMPLES = 1280, 720, 48
# File stem, timeline frame, optional (origin, subject, focal length in mm).
# The close-up looks back into the illuminated face of the dish from the NE.
# The gate shot looks over the fence with the near wheels framed through the gate.
SHOTS = (
    ("01_hero_establish", 24, None),
    ("02_dish_closeup", 150, ((23.5, -6.5, 15.8), (2.5, 2.5, 15.5), 29)),
    ("03_bunker_detail", 100, ((-5.5, -26.8, 5.8), (-14.5, -7.8, 5.5), 26)),
    ("04_beam_climax", 240, None),
    ("05_aerial_overview", 200, ((44, -54, 58), (0, 0, 5), 27)),
)


def diagnostic_camera(scene, name, origin, subject, focal_length):
    import bpy
    from mathutils import Vector

    data = bpy.data.cameras.new(name)
    data.lens = focal_length
    data.sensor_width = 36.0
    data.clip_end = 2000.0
    data.dof.use_dof = False
    camera = bpy.data.objects.new(name, data)
    scene.collection.objects.link(camera)
    camera.location = origin
    camera.rotation_euler = (Vector(subject) - Vector(origin)).to_track_quat("-Z", "Y").to_euler()
    return camera


def save_report(report):
    shots = report["shots"]
    report["total_render_seconds"] = round(sum(s["seconds"] for s in shots), 3)
    report["complete"] = len(shots) == len(SHOTS)
    if report["complete"]:
        # Weight only the two delivery angles by pre/post ignition frame counts.
        # The first frame includes initial shader compilation and scene upload.
        pre = spec.BEAM_FIRE_FRAME - spec.FRAME_START
        post = spec.FRAME_END - spec.BEAM_FIRE_FRAME + 1
        seconds = shots[0]["seconds"] * pre + shots[3]["seconds"] * post
        report["estimate"] = {
            "frames": pre + post,
            "seconds_at_720p": round(seconds, 1),
            "seconds_at_1080p": round(seconds * (1920 * 1080) / (WIDTH * HEIGHT), 1),
            "method": "Hero shots weighted by pre/post ignition frames, scaled by pixel count. "
                      "First frame includes startup costs. Excludes encoding.",
        }
    temp = QA / "qa_report.part.json"
    temp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(QA / "qa_report.json")


def verify(device):
    import bpy

    QA.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    actual = configure_cycles(scene, device, SAMPLES, WIDTH, HEIGHT)
    hero = scene.objects["RedCoast_HeroCam"]
    report = {"device": actual, "resolution": [WIDTH, HEIGHT], "samples": SAMPLES,
              "blender": bpy.app.version_string, "shots": []}
    save_report(report)
    for name, frame, pose in SHOTS:
        camera = hero if pose is None else diagnostic_camera(scene, "QA_" + name, *pose)
        path = QA / f"{name}.png"
        seconds = render_png(scene, camera, frame, path)
        report["shots"].append({"file": path.name, "frame": frame,
                                "camera": camera.name, "seconds": round(seconds, 3)})
        save_report(report)
    print(f"QA complete: {QA / 'qa_report.json'}", flush=True)


if __name__ == "__main__":
    inside = "bpy" in sys.modules
    argv = sys.argv[sys.argv.index("--") + 1:] if inside else sys.argv[1:]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("metal", "cpu"), default="metal")
    args = parser.parse_args(argv)
    if inside:
        verify(args.device)
    else:
        launch_blender(__file__, argv)
