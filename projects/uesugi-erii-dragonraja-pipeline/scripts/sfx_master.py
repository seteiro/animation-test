#!/usr/bin/env python3
"""
Procedural Cinematic Impact SFX Layering Tool (Zero external DSP dependencies).
Layers Sub-Boom drops, tension risers, metallic katana shings, and starlight chimes
onto a stereo 44.1kHz 16-bit PCM WAV track with a soft-knee limiter.

Usage:
  python3 scripts/sfx_master.py --in base_bgm.wav --out master_sfx.wav --events examples/sfx_events.json
"""
from __future__ import annotations

import argparse
import json
import math
import random
import struct
import wave


def add_sub_boom(buf_l, buf_r, sr, t_hit, amp=0.40, f_start=96.0, f_end=30.0, dur=0.95):
    nf = len(buf_l)
    i0, n = int(t_hit * sr), int(dur * sr)
    phase = lp = 0.0
    for k in range(n):
        idx = i0 + k
        if 0 <= idx < nf:
            t = k / sr
            att, dec = min(1.0, t / 0.005), math.exp(-t * 4.0)
            freq = f_end + (f_start - f_end) * math.exp(-t * 8.5)
            phase += 2.0 * math.pi * freq / sr
            sub = math.sin(phase) * att * dec * amp
            lp = 0.82 * lp + 0.18 * random.uniform(-1.0, 1.0)
            thump = lp * math.exp(-t * 20.0) * amp * 0.50
            buf_l[idx] += sub + thump
            buf_r[idx] += sub + thump * 0.96


def add_riser_whoosh(buf_l, buf_r, sr, t_start, t_peak, amp=0.24):
    nf = len(buf_l)
    i0, i1 = int(t_start * sr), int(t_peak * sr)
    n = max(1, i1 - i0)
    lp_l = lp_r = 0.0
    for k in range(n):
        idx = i0 + k
        if 0 <= idx < nf:
            u = k / n
            alpha = 0.04 + 0.38 * (u ** 2.0)
            lp_l = (1.0 - alpha) * lp_l + alpha * random.uniform(-1.0, 1.0)
            lp_r = (1.0 - alpha) * lp_r + alpha * random.uniform(-1.0, 1.0)
            env = (u ** 2.3) * amp
            buf_l[idx] += lp_l * env
            buf_r[idx] += lp_r * env


def add_blade_shing(buf_l, buf_r, sr, t_hit, amp=0.15, dur=0.65):
    nf = len(buf_l)
    i0, n = int(t_hit * sr), int(dur * sr)
    freqs = [1680.0, 2590.0, 3840.0, 5210.0, 6890.0]
    amps = [0.35, 0.30, 0.22, 0.15, 0.10]
    for k in range(n):
        idx = i0 + k
        if 0 <= idx < nf:
            t = k / sr
            att, dec = min(1.0, t / 0.010), math.exp(-t * 6.5)
            sig = sum(
                math.sin(2.0 * math.pi * (f + 50.0 * math.exp(-t * 14.0)) * t) * a
                for f, a in zip(freqs, amps)
            )
            v = sig * att * dec * amp
            buf_l[idx] += v * 0.92
            buf_r[idx] += v * 1.08


def add_starlight_shimmer(buf_l, buf_r, sr, t_hit, amp=0.09):
    nf = len(buf_l)
    i0 = int(t_hit * sr)
    notes = [(0.00, 1046.5), (0.28, 1318.5), (0.62, 1568.0), (1.05, 2093.0), (1.50, 2637.0)]
    for dt_n, freq in notes:
        j0 = i0 + int(dt_n * sr)
        for k in range(int(1.2 * sr)):
            idx = j0 + k
            if 0 <= idx < nf:
                t = k / sr
                env = min(1.0, t / 0.015) * math.exp(-t * 3.0) * amp * 0.45
                v = (math.sin(2.0 * math.pi * freq * t) + 0.35 * math.sin(4.0 * math.pi * freq * t)) * env
                buf_l[idx] += v * (0.85 if freq % 2 > 1 else 1.15)
                buf_r[idx] += v * (1.15 if freq % 2 > 1 else 0.85)


def main():
    ap = argparse.ArgumentParser(description="Layer procedural cinematic SFX onto a stereo WAV.")
    ap.add_argument("--in", dest="in_wav", required=True, help="Input 44.1kHz 16-bit stereo PCM WAV")
    ap.add_argument("--out", dest="out_wav", required=True, help="Output WAV path")
    ap.add_argument("--events", required=True, help="JSON file describing SFX events")
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()

    random.seed(args.seed)
    with wave.open(args.in_wav, "rb") as wf:
        sr, ch, nf = wf.getframerate(), wf.getnchannels(), wf.getnframes()
        if ch != 2:
            raise ValueError(f"Expected stereo WAV (2 channels), got {ch}")
        raw = wf.readframes(nf)

    samples = struct.unpack(f"<{nf * 2}h", raw)
    buf_l = [samples[i * 2] / 32768.0 for i in range(nf)]
    buf_r = [samples[i * 2 + 1] / 32768.0 for i in range(nf)]

    events = json.load(open(args.events, "r", encoding="utf-8"))
    for ev in events:
        kind = ev["type"]
        if kind == "sub_boom":
            add_sub_boom(buf_l, buf_r, sr, ev["t"], ev.get("amp", 0.40), ev.get("f_start", 96.0), ev.get("f_end", 30.0), ev.get("dur", 0.95))
        elif kind == "riser":
            add_riser_whoosh(buf_l, buf_r, sr, ev["t_start"], ev["t_peak"], ev.get("amp", 0.24))
        elif kind == "blade_shing":
            add_blade_shing(buf_l, buf_r, sr, ev["t"], ev.get("amp", 0.15), ev.get("dur", 0.65))
        elif kind == "starlight_chime":
            add_starlight_shimmer(buf_l, buf_r, sr, ev["t"], ev.get("amp", 0.09))

    pcm = bytearray(nf * 4)
    rms_acc = 0.0
    for i in range(nf):
        for j, x in enumerate((buf_l[i], buf_r[i])):
            if abs(x) > 0.85:
                x = math.copysign(0.85 + 0.11 * math.tanh((abs(x) - 0.85) / 0.15), x)
            rms_acc += x * x
            struct.pack_into("<h", pcm, (i * 2 + j) * 2, max(-32767, min(32767, int(round(x * 32767)))))

    with wave.open(args.out_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm)

    rms_db = 20.0 * math.log10(max(math.sqrt(rms_acc / (nf * 2)), 1e-6))
    print(f"Wrote {args.out_wav} ({nf / sr:.2f}s stereo, {len(events)} SFX events, RMS={rms_db:.2f} dBFS)")


if __name__ == "__main__":
    main()
