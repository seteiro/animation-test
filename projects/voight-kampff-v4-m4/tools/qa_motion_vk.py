"""Anti-freeze, anti-black-frame & duration QA auditor for Day 4: Voight-Kampff (24.000s / 576 frames)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np


def audit_video(video_path: Path, expect_frames: int = 576) -> int:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        print(f"FAIL: cannot open {video_path}")
        return 1

    prev = None
    mads: list[float] = []
    lumas: list[float] = []
    black_frames: list[int] = []
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        idx += 1
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
        mean_luma = float(gray.mean())
        lumas.append(mean_luma)
        if mean_luma < 2.5:
            black_frames.append(idx)
        if prev is not None:
            mads.append(float(np.mean(np.abs(gray - prev))))
        prev = gray
    cap.release()

    # Detect freeze windows (>= 12 consecutive frames with MAD < 0.08)
    freeze_windows = []
    run = 0
    for i, m in enumerate(mads, start=2):
        if m < 0.08:
            run += 1
        else:
            if run >= 12:
                freeze_windows.append((i - run, i - 1))
            run = 0
    if run >= 12:
        freeze_windows.append((len(mads) + 2 - run, len(mads) + 1))

    report = {
        "video": str(video_path),
        "frames": idx,
        "expected_frames": expect_frames,
        "black_frames": black_frames[:10],
        "black_count": len(black_frames),
        "freeze_windows": freeze_windows,
        "min_mad": round(min(mads), 4) if mads else 0.0,
        "mean_mad": round(float(np.mean(mads)), 4) if mads else 0.0,
        "mean_luma": round(float(np.mean(lumas)), 2) if lumas else 0.0,
    }
    print(json.dumps(report, indent=2))
    ok = (idx == expect_frames) and (len(black_frames) == 0) and (len(freeze_windows) == 0)
    print("QA_MOTION_PASS" if ok else "QA_MOTION_FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 qa_motion_vk.py <video.mp4> [expect_frames]")
        sys.exit(2)
    sys.exit(audit_video(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 576))
