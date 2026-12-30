"""Compose the final V3 5-Shot 27.000s True-4K (3840x1608 @ 24fps, 648f) Razor-Sharp Master.

ZERO Gaussian blur glow, ZERO synthetic film grain, ZERO chromatic aberration!
Applies only a crisp native-4K minimal closing title (frames 586..644) on S05,
encodes BT.709 H.264 High Profile CRF 13 (-preset slow, yuv420p, +faststart) + 48kHz/256k AAC,
runs full 648-frame decoded anti-black / anti-freeze / exact A/V sync QA, and copies to Desktop delivery.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess as sp
import sys
import tempfile
import wave
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
W, H, FPS, RATE = 3840, 1608, 24, 48000
SIZE = f"{W}x{H}"
FF = imageio_ffmpeg.get_ffmpeg_exe()

V3_SHOTS = [
    ("S01", 120, OUT / "v3_s01_4k_frames"),
    ("S02", 120, OUT / "S02_4k_5s_frames"),
    ("S03", 120, OUT / "S03_4k_5s_frames"),
    ("S04", 144, OUT / "S04_3840x1608_144f_frames"),
    ("S05", 144, OUT / "S05_3840x1608_144f_frames"),
]
TOTAL_FRAMES = sum(n for _, n, _ in V3_SHOTS)  # 648 frames = 27.000s
QC_FRAMES = {60, 180, 300, 432, 576, 615}


def load_font(size: int):
    for fp in (
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ):
        if Path(fp).is_file():
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def collect_shot_frames(folder: Path, expected: int):
    found = {}
    for p in folder.rglob("*.png"):
        if p.name.startswith("."):
            continue
        m = re.search(r"(\d{4,})\.png$", p.name, re.I)
        if m:
            found[int(m.group(1))] = p
    ordered = [found[k] for k in sorted(found)]
    if len(ordered) != expected:
        raise ValueError(f"{folder}: expected {expected} PNGs, found {len(ordered)}")
    return ordered


def overlay_title_4k(bgr: np.ndarray, global_idx: int) -> np.ndarray:
    # Subtle razor-sharp closing title on S05 frames 586..644 (1-based)
    if not (586 <= global_idx <= 644):
        return bgr
    fade_in = min(1.0, (global_idx - 585) / 28.0)
    fade_out = min(1.0, (645 - global_idx) / 14.0)
    alpha = 0.88 * 0.5 * (1.0 - np.cos(np.pi * min(fade_in, fade_out)))
    if alpha <= 0.01:
        return bgr
    title = "CRISIS ERA 205  ·  NEW LIFE CITY"
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).text((W // 2, H - 150), title, font=load_font(52), anchor="mm", fill=round(255 * alpha))
    pic = Image.fromarray(bgr[:, :, ::-1])
    pic.paste((0, 0, 0), (0, 0, W, H), mask.filter(ImageFilter.GaussianBlur(6)))
    pic.paste((248, 242, 228), (0, 0, W, H), mask)
    return np.asarray(pic)[:, :, ::-1].copy()


class MotionAudit:
    def __init__(self):
        self.prev = None
        self.black = []
        self.frozen = []
        self.run = 1
        self.count = 0
        self.mads = []

    def push(self, bgr: np.ndarray):
        self.count += 1
        # Fast quarter-res luma for exact 4K streaming speed
        small = cv2.resize(bgr, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
        y = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        if cv2.mean(y)[0] < 5.0:
            self.black.append(self.count)
        if self.prev is not None:
            mad = float(cv2.mean(cv2.absdiff(y, self.prev))[0])
            self.mads.append(mad)
            if mad < 0.35:
                self.run += 1
                if self.run == 12:
                    self.frozen.append([self.count - 11, self.count])
                elif self.run > 12:
                    self.frozen[-1][1] = self.count
            else:
                self.run = 1
        self.prev = y

    def report(self):
        return dict(
            frames=self.count,
            black_frames=self.black,
            frozen_spans=self.frozen,
            frozen_windows=sum(b - a - 10 for a, b in self.frozen),
            mad_min=round(min(self.mads), 4) if self.mads else 0.0,
            mad_max=round(max(self.mads), 4) if self.mads else 0.0,
        )

    def ok(self):
        return self.count == TOTAL_FRAMES and not self.black and not self.frozen


def audit_mp4(mp4: Path, qc_dir: Path, src_motion: MotionAudit):
    qc_dir.mkdir(parents=True, exist_ok=True)
    dec = MotionAudit()
    cmd = [
        FF, "-nostats", "-hide_banner", "-xerror", "-copyts", "-i", str(mp4),
        "-map", "0:v:0", "-vf", "showinfo", "-fps_mode", "passthrough",
        "-pix_fmt", "bgr24", "-f", "rawvideo", "pipe:1",
    ]
    frame_bytes = W * H * 3
    with tempfile.TemporaryFile() as log:
        with sp.Popen(cmd, stdout=sp.PIPE, stderr=log) as proc:
            while True:
                buf = proc.stdout.read(frame_bytes)
                if not buf:
                    break
                if len(buf) != frame_bytes:
                    raise ValueError("Partial decoded 4K frame")
                bgr = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
                dec.push(bgr)
                if dec.count in QC_FRAMES:
                    cv2.imwrite(str(qc_dir / f"qc_f{dec.count:04d}.png"), bgr)
        log.seek(0)
        v_info = log.read().decode(errors="replace")
        if proc.returncode:
            raise RuntimeError(v_info[-800:])
    v_lines = re.findall(r"Parsed_showinfo[^\n]*?pts_time:(\S+).*?\bs:(\d+x\d+)", v_info)
    a_info = sp.run(
        [FF, "-nostats", "-hide_banner", "-xerror", "-copyts", "-i", str(mp4), "-map", "0:a:0", "-af", "ashowinfo", "-f", "null", "-"],
        check=True, stderr=sp.PIPE,
    ).stderr.decode(errors="replace")
    a_lines = re.findall(r"Parsed_ashowinfo[^\n]*?pts:\s*(-?\d+).*?channels:(\d+).*?rate:(\d+) nb_samples:(\d+)", a_info)
    v_ok = len(v_lines) == TOTAL_FRAMES and all(sz == SIZE and abs(float(t) - i / FPS) < 1e-4 for i, (t, sz) in enumerate(v_lines))
    samples = 0
    a_ok = bool(a_lines)
    for pts, ch, rate, n in a_lines:
        a_ok &= int(pts) == samples and int(ch) == 2 and int(rate) == RATE
        samples += int(n)
    delta = abs(samples / RATE - dec.count / FPS)
    passed = dec.ok() and src_motion.ok() and v_ok and a_ok and samples == RATE * TOTAL_FRAMES // FPS and delta < 0.01
    report = dict(
        **dec.report(),
        resolution=SIZE,
        video_seconds=dec.count / FPS,
        audio_seconds=samples / RATE,
        audio_samples=samples,
        delta=delta,
        video_timing_and_size=v_ok,
        audio_continuous_stereo_48k=a_ok,
        before_encode=src_motion.report(),
        passed=passed,
    )
    (qc_dir / "motion_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return passed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--audio", type=Path, default=OUT / "darkforest_205_v3_27s.wav")
    p.add_argument("--output", type=Path, default=OUT / "darkforest_205_v3_4k_27s.mp4")
    p.add_argument("--deliver", type=Path, default=Path("./output/delivery/darkforest_205_v3_4k_27s.mp4"))
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    if args.dry_run:
        status = {sid: {"expected": n, "dir": str(d), "found": len(list(d.rglob("*.png"))) if d.is_dir() else 0} for sid, n, d in V3_SHOTS}
        print(json.dumps({"resolution": SIZE, "total_frames": TOTAL_FRAMES, "duration_sec": TOTAL_FRAMES / FPS, "audio_exists": args.audio.is_file(), "shots": status}, indent=2))
        return 0

    with wave.open(str(args.audio), "rb") as wav:
        if wav.getparams()[:4] != (2, 3, RATE, RATE * TOTAL_FRAMES // FPS):
            raise ValueError(f"Expected 27.000s stereo PCM24 48kHz audio: {args.audio}")

    all_paths = []
    for sid, expected, folder in V3_SHOTS:
        shot_paths = collect_shot_frames(folder, expected)
        print(f"Verified {sid}: {len(shot_paths)} 4K PNGs from {folder}", flush=True)
        all_paths.extend(shot_paths)

    src_motion = MotionAudit()
    tmp = args.output.with_suffix(".pending.mp4")
    # Round up to AAC packet size by placing padding before zero PTS; MP4 edit list trims it with priming.
    target_samples = RATE * TOTAL_FRAMES // FPS
    pad = (-target_samples) % 1024
    cmd = [
        FF, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", SIZE, "-r", str(FPS),
        "-i", "pipe:0", "-i", str(args.audio),
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
        "-c:v", "libx264", "-profile:v", "high", "-crf", "13", "-preset", "slow", "-pix_fmt", "yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
        "-af", f"adelay={pad}S:all=1,asetpts=PTS-{pad}",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", str(tmp),
    ]
    with sp.Popen(cmd, stdin=sp.PIPE) as proc:
        for idx, fp in enumerate(all_paths, 1):
            bgr = cv2.imread(str(fp), cv2.IMREAD_COLOR)
            if bgr is None or bgr.shape != (H, W, 3):
                raise ValueError(f"Bad 4K frame {fp}")
            src_motion.push(bgr)
            proc.stdin.write(overlay_title_4k(bgr, idx).tobytes())
    if proc.returncode:
        raise RuntimeError("FFmpeg 4K encode failed")

    qc_dir = args.output.with_suffix(".qc")
    if not audit_mp4(tmp, qc_dir, src_motion):
        raise RuntimeError("Final 4K 27s motion/audio QA FAILED!")
    tmp.replace(args.output)
    args.deliver.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.output, args.deliver)
    h1 = hashlib.sha256(args.output.read_bytes()).hexdigest()
    h2 = hashlib.sha256(args.deliver.read_bytes()).hexdigest()
    assert h1 == h2
    print(f"DELIVERED 4K 27s MASTER: {args.deliver} ({args.deliver.stat().st_size / 1e6:.1f} MB, sha256={h1[:16]}...)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
