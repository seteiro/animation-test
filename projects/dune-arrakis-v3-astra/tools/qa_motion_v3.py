"""Decode a CFR master or proof, measure every sliding 1.5 s window and save native crops."""

import argparse
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

HEROES = {76: "S02", 432: "S06", 768: "S11", 865: "S13", 914: "S14", 1080: "S15"}


def windows(delta, fps, threshold, coarse_threshold):
    # N frames imply N-1 internal transitions. Exclude the cut into a hold.
    n = min(len(delta) + 1, max(2, round(1.5 * fps)))
    prefix = np.vstack(([0.0, 0.0], np.cumsum(delta, axis=0)))
    means = (prefix[n - 1 :] - prefix[: 1 - n]) / (n - 1)
    bad = np.flatnonzero((means[:, 0] < threshold) | (means[:, 1] < coarse_threshold))
    spans = []
    for i in bad.tolist():
        if not spans or i > spans[-1]["last_start"] + 1:
            spans.append(dict(start_frame=i + 1, start_s=i / fps, min_mad=255.0, min_coarse=255.0))
        span = spans[-1]
        span.update(
            last_start=i,
            end_frame=i + n,
            end_s=(i + n) / fps,
            min_mad=min(span["min_mad"], float(means[i, 0])),
            min_coarse=min(span["min_coarse"], float(means[i, 1])),
        )
    for span in spans:
        del span["last_start"]
    return spans


def measure(video, out, first, threshold, coarse_threshold, master, expected):
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError(f"Cannot decode {video}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    declared = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("Missing or invalid fps")
    out.mkdir(parents=True, exist_ok=True)
    prev = small_prev = None
    deltas, saved = [], []
    count = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            f = first + count
            if f in HEROES:
                name = f"{HEROES[f]}_F{f:04d}"
                # Always keep the full frame too. No resampling or JPEG recompression.
                x, y = max(0, (w - 960) // 2), max(0, (h - 540) // 2)
                for suffix, pixels in (("native", frame), ("crop", frame[y : y + 540, x : x + 960])):
                    path = out / f"{name}_{suffix}.png"
                    if not cv2.imwrite(str(path), pixels):
                        raise OSError(path)
                    saved.append(path.name)
            small = cv2.resize(frame, (min(w, 320), min(h, 134)), interpolation=cv2.INTER_AREA)
            if prev is not None:
                deltas.append(
                    [
                        sum(cv2.mean(cv2.absdiff(a, b))[:3]) / 3
                        for a, b in ((frame, prev), (small, small_prev))
                    ]
                )
            prev, small_prev = frame, small
            count += 1
    finally:
        cap.release()
    if count < 2 or (declared > 0 and count != declared):
        raise ValueError(f"Incomplete decode {count}/{declared}")
    delta = np.asarray(deltas)
    # Assign each transition to the second containing its first frame.
    seconds = []
    for i in range(math.ceil(count / fps)):
        data = delta[math.ceil(i * fps) : math.ceil((i + 1) * fps)]
        if len(data):
            raw, coarse = data.mean(axis=0)
            seconds.append(dict(second=i, mad=raw, coarse_mad=coarse))
            print(f"{i:03}s  RGB MAD {raw:.5f}  area MAD {coarse:.5f}")
    bad = windows(delta, fps, threshold, coarse_threshold)
    errors = []
    if master and (first != 1 or (w, h) != (1920, 804) or count != 1152 or abs(fps - 24) > 0.001):
        errors.append("Master requires F1–1152 at 24 fps and native 1920x804")
    if expected and (count != expected or abs(fps - 24) > 0.001):
        errors.append(f"Expected {expected} frames at 24 fps")
    result = dict(
        source=str(video),
        frames=count,
        fps=fps,
        width=w,
        height=h,
        first_frame=first,
        threshold=threshold,
        coarse_threshold=coarse_threshold,
        per_second=seconds,
        freeze_windows=bad,
        errors=errors,
        extracts=saved,
        passed=not (bad or errors),
    )
    (out / "motion.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    for span in bad:
        print(
            f"ALERT FREEZE {span['start_s']:.3f}–{span['end_s']:.3f}s "
            f"F{first + span['start_frame'] - 1}–F{first + span['end_frame'] - 1} "
            f"minimum MAD {span['min_mad']:.6f}, area {span['min_coarse']:.6f}",
            file=sys.stderr,
        )
    for msg in errors:
        print("ALERT", msg, file=sys.stderr)
    print("PASS" if result["passed"] else "FAIL", out / "motion.json")
    return result["passed"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video", type=Path)
    p.add_argument("--out-dir", "--out", type=Path)
    p.add_argument("--first-frame", type=int, default=1)
    p.add_argument("--expected-frames", type=int)
    p.add_argument("--threshold", type=float, default=0.15)
    p.add_argument("--coarse-threshold", type=float, default=0.075)
    p.add_argument("--master", action="store_true")
    a = p.parse_args()
    if not all(math.isfinite(v) and v > 0 for v in (a.threshold, a.coarse_threshold, a.first_frame)):
        p.error("Require positive finite thresholds and first frame")
    return (
        0
        if measure(
            a.video,
            a.out_dir or a.video.with_suffix(".qa"),
            a.first_frame,
            a.threshold,
            a.coarse_threshold,
            a.master,
            a.expected_frames,
        )
        else 1
    )


if __name__ == "__main__":
    sys.exit(main())
