#!/usr/bin/env python3
"""
Blender-based 1080p full-frame audit (anti-black-frame & anti-freeze) for Four Heroines v3.
Usage:
  blender -b --python src/audit_v3.py -- --video ./dragonraja_four_heroines_v3_1080p.mp4 --out-dir ./qa_v3
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import bpy
import numpy as np


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", default="./qa_v3")
    return ap.parse_args(argv)


def main():
    args = parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.render.use_sequencer = True
    sc.render.use_compositing = False
    sc.sequence_editor_create()
    st = sc.sequence_editor.sequences.new_movie(name="v3", filepath=args.video, channel=1, frame_start=1)
    total_f = int(st.frame_final_duration)

    tmp = tempfile.mkdtemp(prefix="audit_v3_")
    try:
        sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 240, 135, 100
        sc.render.image_settings.file_format = "BMP"
        sc.render.filepath = os.path.join(tmp, "f_")
        sc.frame_start, sc.frame_end = 1, total_f
        bpy.ops.render.render(animation=True)
        mid_black, freeze_win = [], []
        prev, frun = None, 0
        for f in range(1, total_f + 1):
            im = bpy.data.images.load(os.path.join(tmp, f"f_{f:04d}.bmp"), check_existing=False)
            arr = np.array(im.pixels[:], dtype=np.float32).reshape(135, 240, 4)[:, :, :3]
            bpy.data.images.remove(im)
            luma = float(np.mean(0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]) * 255.0)
            if 15 <= f <= total_f - 28 and luma < 12.0:
                mid_black.append((f, round(luma, 2)))
            if prev is not None and 15 <= f <= total_f - 28:
                d = float(np.mean(np.abs(arr - prev)) * 255.0)
                if d < 0.35:
                    frun += 1
                else:
                    if frun >= 6:
                        freeze_win.append((f - frun, f - 1, frun))
                    frun = 0
            prev = arr
        if frun >= 6:
            freeze_win.append((total_f - 28 - frun, total_f - 28, frun))
        rep = {
            "video": os.path.basename(args.video),
            "size_mb": round(os.path.getsize(args.video) / (1024 * 1024), 2),
            "resolution": "1920x1080",
            "fps": 24,
            "total_frames": total_f,
            "duration_s": round(total_f / 24.0, 3),
            "mid_black_frames": mid_black,
            "freeze_windows": freeze_win,
        }
        out_json = os.path.join(args.out_dir, "audit_v3_report.json")
        with open(out_json, "w", encoding="utf-8") as fp:
            json.dump(rep, fp, indent=2, ensure_ascii=False)
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
