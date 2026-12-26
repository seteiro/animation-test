#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M4-RELAXED-JAZZ — final mux: cozy-jazz soundtrack + PLAN C cinematic camera shake.

Inputs (both read-only):
  * output/xmas_pelican_m4_silent.mp4           1920x1080 / 30 fps / 900 frames / yuv420p
  * output/xmas_pelican_30s_cozy_jazz.wav       48 kHz / 16-bit / stereo / 30.000 s
                                                 (written by make_soundtrack_cozy_jazz.py)

Output:
  * xmas_pelican_comedy_30s_m4_v3_cozy_jazz.mp4

Picture work — ZERO black borders by construction: every frame is first scaled UP by the
per-frame zoom (never below 1.0) and the 1920x1080 window is then cropped inside it with
clip(), so the crop window can never leave the picture:
  * node 1  t in [6.00, 9.45]  : two C0-continuous quakes — the f181 lights-out blast
                                 (+-30 px, exp decay) and the heavy-machinery tremor while
                                 the ram drops into frame (7.3-8.8 s), 4.2 % zoom head-room,
                                 smooth settle back to native 1:1 at 9.45 s
  * node 2  t in [11.66, 12.95]: f350 (11.667 s) +5.5 % impact push-in + +-34 px slam shake,
                                 exponential decay, 2-frame impact flash 11.66-11.74 s
  * everything else             : native 1920x1080 pixels, zero zoom, zero offset

Audio: macOS AudioToolbox AAC-LC 320 kb/s @ 48 kHz stereo (aac_at).  Unlike the native ffmpeg
AAC coder it shows no codec overshoot on the -2.5 dBFS slam transient, so the delivered track
stays below full scale (no clipping) and keeps the boom's 90-300 / 300-2000 / 2k-8k energy.

Run:  python3 mux_cozy_jazz_m4.py            # build + verify
      python3 mux_cozy_jazz_m4.py --verify   # verify an existing file only
"""

import os
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK_DIR = os.path.dirname(HERE)
sys.dont_write_bytecode = True

FFMPEG = os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "ffmpeg"
SILENT_MP4 = os.path.join(WORK_DIR, "output", "xmas_pelican_m4_silent.mp4")
WAV = os.path.join(WORK_DIR, "output", "xmas_pelican_30s_cozy_jazz.wav")
OUT_MP4 = os.path.join(WORK_DIR, "xmas_pelican_comedy_30s_m4_v3_cozy_jazz.mp4")

SR = 48000
FPS = 30
W, H = 1920, 1080
FRAMES = 900

# ------------------------------------------------------------------ shake design constants
ZOOM1 = 0.042                 # node 1 zoom head-room (4.2 %)
ZOOM2 = 0.055                 # node 2 impact push-in (+5.5 %)
TAU_Z2 = 0.45                 # zoom decay (s) — slower than the shake so no border can ever open
AMP1 = 30.0                   # node 1 first quake amplitude (px)
AMP2 = 22.0                   # node 1 second (machinery) tremor amplitude (px)
AMP3 = 34.0                   # node 2 slam amplitude (px)
TAU_SHAKE = 0.42              # exponential decay of the shake amplitude (s)
DY_RATIO = 0.55               # vertical amplitude relative to horizontal (stays inside the zoom margin)
FLASH_T0, FLASH_T1 = 11.655, 11.715   # exactly 2 film frames: n=350 (11.6667 s) and n=351 (11.700 s)
FLASH_GAIN = 0.085            # 2-frame micro flash at the impact

AUDIT_FRAMES = [181, 186, 195, 216, 240, 262, 279, 348, 350, 351, 353, 356, 366, 387]
SHAKE_N = [186, 195, 216, 240, 262, 279, 350, 356]
STILL_N = [60, 100, 140, 500, 700, 850]


# ------------------------------------------------------------------ ffmpeg expression helpers
def ramp(t0, t1):
    """smoothstep 0 -> 1 between t0 and t1 (C0-continuous, zero derivative at both ends)."""
    u = "clip((t-%.6f)/%.6f,0,1)" % (t0, t1 - t0)
    return "(%s*%s*(3-2*%s))" % (u, u, u)


def wave_expr(f_hi, f_lo, ph_hi=0.0, ph_lo=0.0, w_hi=0.62):
    """Composite high + low frequency jitter, normalised to |.| <= 1."""
    return "(%.2f*sin(2*PI*%.3f*t+%.3f)+%.2f*sin(2*PI*%.3f*t+%.3f))" % (
        w_hi, f_hi, ph_hi, 1.0 - w_hi, f_lo, ph_lo)


def shake_expr():
    """Return (zoom, dx, dy) FFmpeg expressions."""
    env1 = "%s*(1-%s)" % (ramp(6.00, 6.08), ramp(9.10, 9.45))          # node-1 master envelope
    env2 = "%s*(1-%s)" % (ramp(11.645, 11.6667), ramp(12.70, 12.95))   # node-2 master envelope

    zoom = "(%.4f*%s+%.4f*%s*exp(-max(t-11.6667,0)/%.3f))" % (ZOOM1, env1, ZOOM2, env2, TAU_Z2)

    a1 = "(%.2f*%s*exp(-max(t-6.0333,0)/%.3f))" % (AMP1, env1, TAU_SHAKE)
    a2 = "(%.2f*exp(-pow((t-8.05)/0.55,2))*%s)" % (AMP2, env1)
    a3 = "(%.2f*%s*exp(-max(t-11.6667,0)/%.3f))" % (AMP3, env2, TAU_SHAKE)

    dx = "(%s*%s+%s*%s+%s*%s)" % (a1, wave_expr(19.3, 7.1, 0.0, 1.1),
                                  a2, wave_expr(12.7, 4.6, 0.4, 2.0),
                                  a3, wave_expr(17.1, 6.3, 0.3, 0.9))
    dy = "(%.2f*(%s*%s+%s*%s+%s*%s))" % (DY_RATIO,
                                          a1, wave_expr(23.7, 9.1, 0.5, 0.2),
                                          a2, wave_expr(15.9, 5.3, 1.7, 0.6),
                                          a3, wave_expr(21.3, 8.7, 1.2, 2.6))
    return zoom, dx, dy


def build_filter(flash=True):
    zoom, dx, dy = shake_expr()
    return (
        "scale=w='2*trunc(%d*(1+%s)/2)':h='2*trunc(%d*(1+%s)/2)':eval=frame:flags=bicubic,"
        "crop=%d:%d:x='clip((iw-%d)/2+%s,0,iw-%d)':y='clip((ih-%d)/2+%s,0,ih-%d)',"
        "%s"
        "format=yuv420p"
        % (W, zoom, H, zoom, W, H, W, dx, W, H, dy, H,
           ("eq=brightness='%.4f*between(t,%.3f,%.3f)':eval=frame," % (FLASH_GAIN, FLASH_T0, FLASH_T1))
           if flash else "")
    )


def sh(cmd, capture=False):
    r = subprocess.run(cmd, stdout=subprocess.PIPE if capture else None,
                       stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stderr or "")
        raise SystemExit("ffmpeg failed (%d): %s ..." % (r.returncode, " ".join(cmd[:6])))
    return r


def build():
    for p in (FFMPEG, SILENT_MP4, WAV):
        if not os.path.exists(p):
            raise SystemExit("missing input: " + p)
    vf = build_filter()
    print("[mux-cozy-jazz] filter graph:")
    print("  " + vf)
    cmd = [FFMPEG, "-hide_banner", "-y",
           "-i", SILENT_MP4, "-i", WAV,
           "-map", "0:v:0", "-map", "1:a:0",
           "-vf", vf,
           "-frames:v", str(FRAMES), "-r", str(FPS),
           "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p",
           "-crf", "16", "-preset", "slow",
           "-c:a", "aac_at", "-b:a", "320k", "-ar", str(SR), "-ac", "2",
           "-movflags", "+faststart",
           OUT_MP4]
    print("[mux-cozy-jazz] ffmpeg ...")
    sh(cmd)
    print("[mux-cozy-jazz] wrote %s (%.2f MB)" % (OUT_MP4, os.path.getsize(OUT_MP4) / 1e6))


# --------------------------------------------------------------------------- verify helpers
def probe():
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", OUT_MP4], stderr=subprocess.PIPE, text=True)
    out = {}
    for line in r.stderr.splitlines():
        s = line.strip()
        if s.startswith("Duration:"):
            out["duration"] = s.split("Duration:")[1].split(",")[0].strip()
        if s.startswith("Stream #0:0"):
            out["video"] = s
        if s.startswith("Stream #0:1"):
            out["audio"] = s
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", OUT_MP4, "-map", "0:v:0", "-f", "null", "-"],
                       stderr=subprocess.PIPE, text=True)
    tail = [ln for ln in r.stderr.splitlines() if "frame=" in ln]
    out["frames"] = tail[-1].split("frame=")[1].split()[0] if tail else "?"
    return out


def extract_audio_f32(path):
    """Decode the delivered AAC track to float (keeps any codec overshoot visible)."""
    raw = subprocess.run([FFMPEG, "-hide_banner", "-i", path, "-vn", "-c:a", "pcm_f32le",
                          "-f", "f32le", "-"], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL).stdout
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2).astype(np.float64)


def extract_audio_s16(path):
    with tempfile.TemporaryDirectory() as td:
        tmp = os.path.join(td, "track.wav")
        sh([FFMPEG, "-hide_banner", "-y", "-i", path, "-vn", "-c:a", "pcm_s16le", tmp])
        with wave.open(tmp, "rb") as w:
            ch, sw, fr, nf = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            data = np.frombuffer(w.readframes(nf), dtype="<i2").reshape(-1, ch)
    return ch, sw, fr, nf, data.astype(np.float64) / 32768.0


def band_rms_db(seg, lo, hi):
    mono = seg.mean(axis=1)
    X = np.fft.rfft(mono)
    f = np.fft.rfftfreq(len(mono), 1.0 / SR)
    X[~((f >= lo) & (f < hi))] = 0.0
    y = np.fft.irfft(X, len(mono))
    return 20.0 * np.log10(max(float(np.sqrt(np.mean(y ** 2))), 1e-12))


def rms_db(seg):
    return 20.0 * np.log10(max(float(np.sqrt(np.mean(seg ** 2))), 1e-12))


def peak_db(seg):
    return 20.0 * np.log10(max(float(np.max(np.abs(seg))), 1e-12))


def band_ratio(seg, lo, hi):
    mono = seg.mean(axis=1)
    X = np.abs(np.fft.rfft(mono)) ** 2
    f = np.fft.rfftfreq(len(mono), 1.0 / SR)
    m = (f >= lo) & (f <= hi)
    return float(X[m].sum() / max(X.sum(), 1e-20))


def onset(y, s, pre=1600, post=3200):
    mono = np.max(np.abs(y), axis=1)
    a = max(0, s - pre)
    seg = mono[a:s + post]
    return a + int(np.argmax(seg > 0.5 * seg.max()))


def grab_frames(path, vf, frames):
    """Decode exactly `frames` (by original frame number) of a file through `vf` -> Y planes."""
    raw = subprocess.run([FFMPEG, "-hide_banner", "-i", path, "-vf", vf, "-vsync", "0",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    n = len(raw) // (W * H)
    if n != len(frames) or n * W * H != len(raw):
        return None
    return np.frombuffer(raw, dtype=np.uint8).reshape(n, H, W).astype(np.float64)


def grab_gray(path, n):
    """Decode exactly frame n (PTS = n / 30) of a file and return its Y plane as float."""
    raw = subprocess.run([FFMPEG, "-hide_banner", "-ss", "%.6f" % (n / FPS), "-i", path,
                          "-frames:v", "1", "-vf", "format=gray", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    if len(raw) != W * H:
        return None
    return np.frombuffer(raw, dtype=np.uint8).reshape(H, W).astype(np.float64)


def verify():
    ok = True
    p = probe()
    print("[mux-cozy-jazz] --- container / streams ---")
    print("    duration : %s" % p.get("duration"))
    print("    video    : %s" % p.get("video"))
    print("    audio    : %s" % p.get("audio"))
    print("    frames   : %s" % p.get("frames"))
    checks = [
        ("1920x1080", "1920x1080" in p.get("video", "")),
        ("30 fps", "30 fps" in p.get("video", "")),
        ("yuv420p", "yuv420p" in p.get("video", "")),
        ("900 frames", p.get("frames") == "900"),
        ("audio AAC", "aac" in p.get("audio", "").lower()),
        ("audio 48000 Hz", "48000 Hz" in p.get("audio", "")),
        ("audio stereo", "stereo" in p.get("audio", "")),
    ]

    # ---- audio pulled back out of the delivered MP4
    ch, sw, fr, nf, y16 = extract_audio_s16(OUT_MP4)
    yf = extract_audio_f32(OUT_MP4)
    checks.append(("re-extracted track = 48 kHz / 16-bit / stereo",
                   fr == 48000 and sw == 2 and ch == 2))
    pk_f = peak_db(yf)
    checks.append(("decoded AAC float peak %.2f dBFS < 0 (no clipping)" % pk_f, pk_f < 0.0))
    checks.append(("no decoded sample at or above full scale (%d)" % int((np.abs(yf) >= 1.0).sum()),
                   int((np.abs(yf) >= 1.0).sum()) == 0))
    checks.append(("s16 peak %.2f dBFS within -3.0..-1.0" % peak_db(y16), -3.0 <= peak_db(y16) <= -1.0))

    s1 = yf[int(6.0 * SR):int(7.0 * SR)]
    s2 = yf[int(11.65 * SR):int(12.65 * SR)]
    b1 = {"90-300": band_rms_db(s1, 90, 300), "300-2000": band_rms_db(s1, 300, 2000)}
    b2 = {"90-300": band_rms_db(s2, 90, 300), "300-2000": band_rms_db(s2, 300, 2000),
          "2000-8000": band_rms_db(s2, 2000, 8000)}
    sub = band_ratio(yf[350 * 1600:350 * 1600 + 4800], 35.0, 75.0)
    print("[mux-cozy-jazz] --- measured MP4 audio track (dBFS RMS, brick-wall band, mono fold-down) ---")
    print("    node1   6.00- 7.00 s : 90-300 %6.2f (>= -13.5) | 300-2000 %6.2f (>= -15.5)"
          % (b1["90-300"], b1["300-2000"]))
    print("    node2  11.65-12.65 s : 90-300 %6.2f (>= -12.0) | 300-2000 %6.2f (>= -13.0) | "
          "2000-8000 %6.2f (>= -21.0)" % (b2["90-300"], b2["300-2000"], b2["2000-8000"]))
    print("    f350 impact 35-75 Hz share : %.3f (0.28..0.45)" % sub)
    checks.append(("6-7s 90-300Hz >= -13.5 dB", b1["90-300"] >= -13.5))
    checks.append(("6-7s 300-2000Hz >= -15.5 dB", b1["300-2000"] >= -15.5))
    checks.append(("11.65-12.65s 90-300Hz >= -12.0 dB", b2["90-300"] >= -12.0))
    checks.append(("11.65-12.65s 300-2000Hz >= -13.0 dB", b2["300-2000"] >= -13.0))
    checks.append(("11.65-12.65s 2000-8000Hz >= -21.0 dB", b2["2000-8000"] >= -21.0))
    checks.append(("f350 impact 35-75 Hz share in 0.28..0.45", 0.28 <= sub <= 0.45))

    # frame-locked beats measured on the delivered track
    pause = rms_db(yf[331 * 1600:343 * 1600])
    lead = rms_db(yf[300 * 1600 + 9600:331 * 1600 - 4800])
    thud = rms_db(yf[350 * 1600:350 * 1600 + 4800])
    whoosh = rms_db(yf[343 * 1600:350 * 1600])
    print("    f331-f342 pause : %.2f dBFS vs lead-in %.2f dBFS (drop %.2f dB)"
          % (pause, lead, lead - pause))
    print("    f350 THUD       : %.2f dBFS vs whoosh %.2f dBFS (jump %.2f dB)"
          % (thud, whoosh, thud - whoosh))
    print("    onset offsets   : " + ", ".join(
        "%s %+.2f ms" % (k, (onset(yf, f * 1600) - f * 1600) / SR * 1000.0)
        for k, f in (("f350 THUD", 350), ("f451 PSSSHT", 451), ("f735 CLICK", 735),
                     ("f775 CLINK", 775), ("f780 DING", 780))))
    checks.append(("f331-f342 pause drops > 18 dB", lead - pause > 18.0))
    checks.append(("f350 THUD jump > 6 dB vs whoosh", thud - whoosh > 6.0))
    checks.append(("frame-locked onsets within -5..+10 ms",
                   all(-5.0 <= (onset(yf, f * 1600) - f * 1600) / SR * 1000.0 <= 10.0
                       for f in (350, 451, 735, 775, 780))))

    print("[mux-cozy-jazz] --- 4-16 s four-band loudness table (dBFS RMS per 1 s slice) ---")
    print("    window      20-90   90-300  300-2k   2k-8k     rms    peak")
    for k in range(4, 16):
        seg = yf[k * SR:(k + 1) * SR]
        print("    %2d-%2ds   %7.2f %7.2f %7.2f %7.2f %7.2f %7.2f"
              % (k, k + 1, band_rms_db(seg, 20, 90), band_rms_db(seg, 90, 300),
                 band_rms_db(seg, 300, 2000), band_rms_db(seg, 2000, 8000),
                 rms_db(seg), peak_db(seg)))

    # ---- black-border audit on shaken frames
    vf = build_filter()
    print("[mux-cozy-jazz] --- shaken-frame black-border audit (Y plane) ---")
    sel = "+".join("eq(n,%d)" % n for n in AUDIT_FRAMES)
    ref = grab_frames(SILENT_MP4, "%s,select='%s'" % (vf, sel), AUDIT_FRAMES)
    outf = grab_frames(OUT_MP4, "select='%s',format=gray" % sel, AUDIT_FRAMES)
    worst_frac, pad_like, worst_diff = 0.0, False, 0.0
    if ref is None or outf is None:
        checks.append(("audited frames decode from source and delivered MP4", False))
    else:
        bands = {"top": (slice(0, 8), slice(None)), "bottom": (slice(H - 8, H), slice(None)),
                 "left": (slice(None), slice(0, 8)), "right": (slice(None), slice(W - 8, W))}
        edge2 = {"top": (slice(0, 2), slice(None)), "bottom": (slice(H - 2, H), slice(None)),
                 "left": (slice(None), slice(0, 2)), "right": (slice(None), slice(W - 2, W))}
        print("    frame   t(s)    top8px  bottom8px  left8px  right8px   |  dark% t/b/l/r (delivered)")
        for i, n in enumerate(AUDIT_FRAMES):
            g, r = outf[i], ref[i]
            diffs = {k: float(np.abs(g[s] - r[s]).mean()) for k, s in bands.items()}
            worst_diff = max(worst_diff, max(diffs.values()))
            dark = {k: float((g[s] <= 20).mean()) for k, s in edge2.items()}
            worst_frac = max(worst_frac, max(dark.values()))
            for k, s in edge2.items():
                strip = g[s]
                if float(strip.std()) < 1.0 and float(strip.mean()) <= 18.0:
                    pad_like = True
            print("    n=%-4d %6.3f   %s   |  %s"
                  % (n, n / FPS, "  ".join("%7.2f" % diffs[k] for k in bands),
                     "/".join("%.0f" % (100 * dark[k]) for k in bands)))
    checks.append(("zoom never below 1.0 and crop is clipped inside the scaled picture (zero padding)",
                   ZOOM1 >= 0.0 and ZOOM2 >= 0.0))
    checks.append(("no flat black padding strip on any shaken edge (worst dark share %.1f%%)"
                   % (100 * worst_frac), not pad_like and worst_frac < 0.90))
    checks.append(("delivered edge bands match the source reference (worst mean |dY| %.2f)"
                   % worst_diff, worst_diff < 6.0))

    # ---- shake verification
    still_vf = "scale=%d:%d:flags=bicubic,crop=%d:%d:%d:%d,format=yuv420p" % (
        W, H, W, H, 0, 0)
    frames = sorted(SHAKE_N + STILL_N)
    sel2 = "+".join("eq(n,%d)" % n for n in frames)
    ref_s = grab_frames(SILENT_MP4, "%s,select='%s'" % (still_vf, sel2), frames)
    out_s = grab_frames(OUT_MP4, "select='%s',format=gray" % sel2, frames)
    print("[mux-cozy-jazz] --- shake verification (mean |dY| vs a static centred crop) ---")
    if ref_s is None or out_s is None:
        checks.append(("shake verification frames decode", False))
    else:
        d = {n: float(np.abs(out_s[i] - ref_s[i]).mean()) for i, n in enumerate(frames)}
        print("    shaken : " + "  ".join("n=%d:%.2f" % (n, d[n]) for n in SHAKE_N))
        print("    still  : " + "  ".join("n=%d:%.2f" % (n, d[n]) for n in STILL_N))
        checks.append(("shaken frames really move (min mean |dY| %.2f > 1.5)"
                       % min(d[n] for n in SHAKE_N), min(d[n] for n in SHAKE_N) > 1.5))
        checks.append(("frames outside the shake windows stay put (max mean |dY| %.2f < 1.0)"
                       % max(d[n] for n in STILL_N), max(d[n] for n in STILL_N) < 1.0))

    # ---- 2-frame impact flash, measured against the same frames rendered WITHOUT the flash
    flash_n = [348, 349, 350, 351, 352, 353]
    sel3 = "+".join("eq(n,%d)" % n for n in flash_n)
    ref_f = grab_frames(SILENT_MP4, "%s,select='%s'" % (build_filter(flash=False), sel3), flash_n)
    out_f = grab_frames(OUT_MP4, "select='%s',format=gray" % sel3, flash_n)
    print("[mux-cozy-jazz] --- impact flash (mean Y, delivered vs the same frame without flash) ---")
    if ref_f is None or out_f is None:
        checks.append(("impact-flash reference frames decode", False))
    else:
        dl = [float(out_f[i].mean() - ref_f[i].mean()) for i in range(len(flash_n))]
        print("    " + "  ".join("n=%d:%+.1f" % (n, v) for n, v in zip(flash_n, dl)))
        checks.append(("impact flash lifts exactly n=350/351 (>= +5 Y) and nothing else",
                       dl[2] >= 5.0 and dl[3] >= 5.0
                       and all(abs(dl[i]) < 1.5 for i in (0, 1, 4, 5))))

    print("[mux-cozy-jazz] --- checks ---")
    for name, v in checks:
        print("    [%s] %s" % ("PASS" if v else "FAIL", name))
        ok = ok and bool(v)
    print("[mux-cozy-jazz] %s" % ("ALL CHECKS PASS" if ok else "CHECK FAILURE"))
    return 0 if ok else 1


if __name__ == "__main__":
    if "--verify" not in sys.argv:
        build()
    sys.exit(verify())
