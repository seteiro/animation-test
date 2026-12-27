#!/usr/bin/env python3
"""
Automated Blender/NumPy Video QA Gate:
Checks A/V frame alignment, mid-film black frames, static freeze windows,
luminance/contrast/highlight telemetry, and exports 1:1 proof frames.

Usage:
  blender -b --python scripts/qa_audit.py -- --video output.mp4 --out-dir qa_proofs --proof-frames 100,200,500
"""
from __future__ import annotations

import argparse
import os
import sys
import numpy as np
import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Automated video QA audit (anti-freeze, anti-black, telemetry)")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", default="qa_proofs")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--proof-frames", default="")
    return ap.parse_args(argv)


def main():
    args = parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.use_sequencer = True
    scene.render.use_compositing = False
    scene.view_settings.view_transform = "Standard"
    scene.sequence_editor_create()
    seq = scene.sequence_editor

    st = seq.sequences.new_movie(name="vid", filepath=os.path.abspath(args.video), channel=1, frame_start=1)
    snd = seq.sequences.new_sound(name="aud", filepath=os.path.abspath(args.video), channel=2, frame_start=1)
    n_v, n_a = st.frame_duration, snd.frame_duration
    print(f"AV_SYNC: video_frames={n_v} ({n_v/args.fps:.3f}s) audio_frames={n_a} ({n_a/args.fps:.3f}s) drift={abs(n_v-n_a)}f")

    if args.proof_frames.strip():
        scene.render.resolution_x = 1920
        scene.render.resolution_y = 1080
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.quality = 93
        for tok in args.proof_frames.split(","):
            f = int(tok.strip())
            scene.frame_set(min(f, n_v))
            scene.render.filepath = os.path.join(args.out_dir, f"proof_f{f:04d}.jpg")
            bpy.ops.render.render(write_still=True)

    scene.render.resolution_x = 160
    scene.render.resolution_y = 90
    scene.render.image_settings.file_format = "BMP"
    tmp = os.path.join(args.out_dir, "_scan.bmp")
    prev_arr = prev_luma = None
    mid_black = []
    freeze_runs = cur_freeze = 0
    min_step_diff = 999.0
    means, stds, pct_hot, pct_pure, m_diffs = [], [], [], [], []

    for f in range(14, max(15, n_v - 26), 4):
        scene.frame_set(f)
        scene.render.filepath = tmp
        bpy.ops.render.render(write_still=True)
        with open(tmp, "rb") as fh:
            arr = np.frombuffer(fh.read()[54:], dtype=np.uint8).astype(np.float32)
        rgb = arr.reshape(-1, 3)
        luma = 0.299 * rgb[:, 2] + 0.587 * rgb[:, 1] + 0.114 * rgb[:, 0]
        ml = float(luma.mean())
        if ml < 4.0:
            mid_black.append(f)
        if prev_arr is not None:
            d = float(np.abs(arr - prev_arr).mean())
            min_step_diff = min(min_step_diff, d)
            if d < 0.15:
                cur_freeze += 1
                if cur_freeze == 3:
                    freeze_runs += 1
            else:
                cur_freeze = 0
        if (f - 14) % 12 == 0:
            means.append(ml)
            stds.append(float(luma.std()))
            pct_hot.append(float((luma > 220).mean() * 100.0))
            pct_pure.append(float((luma > 245).mean() * 100.0))
            if prev_luma is not None:
                m_diffs.append(float(np.abs(luma - prev_luma).mean()))
            prev_luma = luma
        prev_arr = arr

    if os.path.exists(tmp):
        os.remove(tmp)

    print(f"SAFETY: mid_black_frames={len(mid_black)} freeze_windows={freeze_runs} min_step_diff={min_step_diff:.3f}")
    print(
        f"TELEMETRY: mean_luma={np.mean(means):.1f} contrast_std={np.mean(stds):.1f} "
        f"hot(>220)={np.mean(pct_hot):.2f}% (max {np.max(pct_hot):.1f}%) "
        f"pure(>245)={np.mean(pct_pure):.2f}% (max {np.max(pct_pure):.1f}%) "
        f"avg_motion_diff={np.mean(m_diffs):.2f}"
    )
    if mid_black or freeze_runs:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
