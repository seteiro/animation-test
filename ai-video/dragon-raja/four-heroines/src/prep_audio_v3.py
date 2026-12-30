#!/usr/bin/env python3
"""
Master 38.00s Pure-Overcast Dragon Raja Four Heroines v3 stereo audio.
Mixes a 2-part beat-matched BGM edit with frame-synced procedural cinema SFX:
  - 05.00s / 07.10s: Nono horizontal molten blade ignition
  - 12.37s: Xia Mi concrete-shattering leap into 90-deg vertigo freefall
  - 14.50s / 16.65s: Xia Mi ice broadsword lunge & boulder scatter
  - 21.12s / 21.58s: Giant white dragon-wolf eye snap open + volumetric fire eruption
  - 25.92s: Zero colossal silver light-wings explosive unfurl air-shockwave boom + shimmer
  - 28.50s / 30.90s: Erii 2K hoodie katana sprint & all-time peak upward plasma arc slash
"""
import argparse
import os
import subprocess
import tempfile
import wave
import numpy as np

SR = 44100
DUR = 38.00
N = int(SR * DUR)


def decode_to_wav(bgm_path: str, tmp_wav: str):
    if subprocess.run(["which", "afconvert"], capture_output=True).returncode == 0:
        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", "LEI16@44100", "-c", "2", bgm_path, tmp_wav],
            check=True,
        )
    else:
        subprocess.run(
            ["ffmpeg", "-y", "-i", bgm_path, "-ar", "44100", "-ac", "2", "-sample_fmt", "s16", tmp_wav],
            check=True,
        )


def build_audio(bgm_path: str, out_wav: str):
    os.makedirs(os.path.dirname(os.path.abspath(out_wav)), exist_ok=True)
    fd, tmp_wav = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        decode_to_wav(bgm_path, tmp_wav)
        with wave.open(tmp_wav, "rb") as w:
            assert w.getframerate() == SR
            raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    finally:
        if os.path.exists(tmp_wav):
            os.remove(tmp_wav)

    st = raw.reshape(-1, 2)
    xf = int(0.60 * SR)
    a0 = int(16.75 * SR)
    a_len = int(24.60 * SR)
    part_a = st[a0 : a0 + a_len].copy()

    b0 = int(178.00 * SR)
    b_len = N - (a_len - xf)
    part_b = st[b0 : b0 + b_len].copy()
    if len(part_b) < b_len:
        part_b = np.pad(part_b, ((0, b_len - len(part_b)), (0, 0)))

    seg = np.zeros((N, 2), dtype=np.float32)
    seg[: a_len - xf] = part_a[:-xf]
    phi = np.linspace(0.0, np.pi * 0.5, xf, dtype=np.float32)[:, None]
    seg[a_len - xf : a_len] = part_a[-xf:] * np.cos(phi) + part_b[:xf] * np.sin(phi)
    seg[a_len:] = part_b[xf : xf + (N - a_len)]

    fi = int(0.35 * SR)
    fo = int(1.20 * SR)
    seg[:fi] *= np.linspace(0.0, 1.0, fi)[:, None]
    seg[-fo:] *= np.linspace(1.0, 0.0, fo)[:, None]
    seg *= 0.84

    rng = np.random.default_rng(2028)

    def add_boom(t_sec, gain=0.44, f0=118.0, f1=28.0, dur=1.15, air_gain=0.40):
        idx = int(t_sec * SR)
        m = min(int(dur * SR), N - idx)
        if m <= 0:
            return
        t = np.arange(m, dtype=np.float32) / SR
        freq = f1 + (f0 - f1) * np.exp(-t * 9.0)
        phase = 2.0 * np.pi * np.cumsum(freq) / SR
        env = np.minimum(1.0, t / 0.008) * np.exp(-t * 3.4)
        sub = np.sin(phase) * env * gain
        noise = rng.standard_normal(m).astype(np.float32)
        lp = np.convolve(noise, np.ones(18, dtype=np.float32) / 18.0, mode="same")
        punch = lp * np.minimum(1.0, t / 0.01) * np.exp(-t * 5.2) * (gain * air_gain)
        seg[idx : idx + m, 0] += sub + punch
        seg[idx : idx + m, 1] += sub + punch * 0.96

    def add_blade_shing(t_sec, gain=0.18, dur=0.85, pitch_mul=1.0):
        idx = int(t_sec * SR)
        m = min(int(dur * SR), N - idx)
        if m <= 0:
            return
        t = np.arange(m, dtype=np.float32) / SR
        s = np.zeros(m, dtype=np.float32)
        for fq, amp, dec in [(1980, 0.35, 6.5), (3120, 0.45, 5.2), (4760, 0.35, 6.0), (6820, 0.22, 8.5)]:
            s += np.sin(2.0 * np.pi * (fq * pitch_mul) * t) * amp * np.exp(-t * dec)
        env = np.minimum(1.0, t / 0.012)
        noise = rng.standard_normal(m).astype(np.float32)
        hp = noise - np.convolve(noise, np.ones(12, dtype=np.float32) / 12.0, mode="same")
        whoosh = hp * np.exp(-t * 7.5) * np.minimum(1.0, t / 0.02) * 0.25
        sig = (s * env + whoosh) * gain
        seg[idx : idx + m, 0] += sig
        seg[idx : idx + m, 1] += sig * 0.94

    def add_fire_ignite(t_sec, gain=0.38, dur=1.80):
        idx = int(t_sec * SR)
        m = min(int(dur * SR), N - idx)
        if m <= 0:
            return
        t = np.arange(m, dtype=np.float32) / SR
        growl = (np.sin(2.0 * np.pi * 58.0 * t) * 0.55 + np.sin(2.0 * np.pi * 88.0 * t + 0.5) * 0.35) * np.exp(-t * 1.9)
        n = rng.standard_normal(m).astype(np.float32)
        flame = np.convolve(n, np.ones(14, dtype=np.float32) / 14.0, mode="same")
        env = np.minimum(1.0, t / 0.05) * np.exp(-t * 1.8)
        sig = (growl * 0.62 + flame * 0.80) * env * gain
        seg[idx : idx + m, 0] += sig
        seg[idx : idx + m, 1] += sig * 0.95

    def add_wing_shockwave(t_sec, gain=0.46, dur=1.50):
        idx = int(t_sec * SR)
        m = min(int(dur * SR), N - idx)
        if m <= 0:
            return
        t = np.arange(m, dtype=np.float32) / SR
        freq = 26.0 + 110.0 * np.exp(-t * 8.0)
        sub = np.sin(2.0 * np.pi * np.cumsum(freq) / SR) * np.minimum(1.0, t / 0.01) * np.exp(-t * 2.9)
        n = rng.standard_normal(m).astype(np.float32)
        gale = np.convolve(n, np.ones(10, dtype=np.float32) / 10.0, mode="same") * np.minimum(1.0, t / 0.02) * np.exp(-t * 3.0) * 0.55
        chord = (
            np.sin(2.0 * np.pi * 1046.5 * t) * 0.14
            + np.sin(2.0 * np.pi * 1568.0 * t) * 0.12
            + np.sin(2.0 * np.pi * 2093.0 * t) * 0.09
        ) * np.minimum(1.0, t / 0.04) * np.exp(-t * 2.6)
        seg[idx : idx + m, 0] += (sub + gale + chord) * gain
        seg[idx : idx + m, 1] += (sub + gale * 0.95 + chord * 1.05) * gain

    def add_cold_breeze(t0_sec, t1_sec, gain=0.042):
        i0, i1 = int(t0_sec * SR), min(N, int(t1_sec * SR))
        m = i1 - i0
        if m <= 0:
            return
        t = np.arange(m, dtype=np.float32) / SR
        ker = np.ones(45, dtype=np.float32) / 45.0
        b1 = np.convolve(rng.standard_normal(m).astype(np.float32), ker, mode="same")
        b2 = np.convolve(rng.standard_normal(m).astype(np.float32), ker, mode="same")
        env = np.sin(np.pi * np.clip(t / (m / SR), 0, 1)) ** 0.55
        seg[i0:i1, 0] += b1 * env * gain
        seg[i0:i1, 1] += b2 * env * gain

    add_cold_breeze(0.0, 5.2, gain=0.032)
    add_boom(5.00, gain=0.44, f0=120, f1=28, dur=1.15)
    add_blade_shing(5.00, gain=0.20, pitch_mul=0.95)
    add_blade_shing(7.10, gain=0.14, pitch_mul=1.08)

    add_boom(12.37, gain=0.44, f0=125, f1=30, dur=1.10, air_gain=0.55)
    add_blade_shing(12.37, gain=0.20, pitch_mul=1.35)

    add_boom(14.50, gain=0.40, f0=115, f1=30, dur=1.05)
    add_blade_shing(14.50, gain=0.19, pitch_mul=1.28)
    add_boom(16.65, gain=0.34, f0=105, f1=28, dur=0.95)

    add_boom(21.12, gain=0.24, f0=95, f1=30, dur=0.75, air_gain=0.25)
    add_fire_ignite(21.58, gain=0.42, dur=2.10)

    add_wing_shockwave(25.92, gain=0.50, dur=1.60)

    add_boom(28.50, gain=0.46, f0=125, f1=26, dur=1.30)
    add_blade_shing(28.50, gain=0.21, pitch_mul=1.02)
    add_boom(30.90, gain=0.48, f0=130, f1=26, dur=1.35)
    add_blade_shing(30.90, gain=0.24, pitch_mul=1.12)

    add_cold_breeze(33.2, 38.0, gain=0.042)

    peak = float(np.max(np.abs(seg)))
    if peak > 0.94:
        seg = np.tanh(seg * (0.94 / peak) * 1.06) * 0.95

    pcm = (np.clip(seg, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f"[audio-v3] Saved {out_wav} ({DUR:.2f}s, 44.1kHz stereo, peak={float(np.max(np.abs(seg))):.3f})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bgm", default="./assets/whywelose.mp3")
    ap.add_argument("--out", default="./assets/master_v3_38s.wav")
    args = ap.parse_args()
    build_audio(args.bgm, args.out)


if __name__ == "__main__":
    main()
