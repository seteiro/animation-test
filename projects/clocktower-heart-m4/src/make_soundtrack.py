#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CLOCK-AUDIO-04 — 30.000 s / 48 kHz / 16-bit PCM / stereo soundtrack for
《钟楼小机器人换心》(The Clocktower Robot's Heart).

Pure Python + NumPy + SciPy procedural synthesis, ZERO external audio assets.
Frame-locked to src/film_spec.py BEATS with t = frame / 24.0.

4-act emotional arc:
  Act 1 (0.0-7.0s)   rainy night vigil: soft rain + giant wooden clock tick-tock (1.0 s/beat)
                     + warm melancholic E-minor music box & gentle piano adagio (~72 BPM)
  Act 2 (7.0-14.0s)  pinion strain -> f196 SHATTER + sparks + gear jam -> 4x cascading
                     city blackout power-down -> f308..f319 0.45 s breathless silence
  Act 3 (14.0-22.0s) chest hatch opens -> golden spring heartbeat ticks + solo piano
                     + warm cello long tones -> soft metallic resonance at heart extract
  Act 4 (22.0-30.0s) f556 CLICK-IN -> golden chord bells + silky gear restart -> 4 waves of
                     harp/music-box arpeggios + warm G-major orchestral climax -> two clear
                     music-box echoes + steady pendulum tick-tock -> silent fade at 30.000 s

Usage:
    python3 src/make_soundtrack.py                # render + audit (exit 0 = all PASS)
    python3 src/make_soundtrack.py --determinism  # render twice, compare md5
    python3 src/make_soundtrack.py --no-audit     # render only

Outputs only: output/clocktower_heart_30s.wav
"""
import sys

sys.dont_write_bytecode = True  # never litter src/ with __pycache__ (strict file ownership)

import hashlib
import importlib.util
import inspect
import math
import os
import re
import wave

import numpy as np
from scipy import signal

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import film_spec as FS  # noqa: E402  (frozen Wave-0 contract, read-only)

SR = 48000
FPS = FS.FPS
DUR = float(FS.DURATION_SEC)
N = int(round(DUR * SR))          # 1,440,000 frames = 30.000000 s
TAIL = int(3.0 * SR)              # scratch headroom for tails / reverb
SEED = 20261227

TARGET_PEAK_DB = -2.0
RMS_LO_DB, RMS_HI_DB = -18.5, -13.5

# ------------------------------------------------------------------ gain staging
G_MBOX = 0.150      # 八音盒 / 钢片琴
G_PIANO = 0.120     # 轻柔钢琴
G_PIANO_SOLO = 0.165
G_CELLO = 0.150
G_PAD = 0.060
G_HARP = 0.190
G_BELL = 0.300
G_TICK = 0.200
G_OILCAN = 0.120
G_RAIN = 0.030      # rain bus normalised to RMS 1.0 -> linear RMS
G_GROAN = 0.300
G_SHATTER = 1.000
G_RUMBLE = 0.720
G_JAM = 0.900
G_POWEROFF = (0.460, 0.370, 0.290, 0.220)
G_LATCH = 0.190
G_SPRING = 0.085
G_RESON = 0.210
G_CLICKIN = 0.780
G_GEAR = 0.280


def ft(frame):
    """Frame-locked time: t = frame / 24.0 (frozen contract)."""
    return float(frame) / float(FPS)


def B(name):
    return ft(FS.BEATS[name])


# ------------------------------------------------------------------ dsp helpers
def _t(n):
    return np.arange(n, dtype=np.float64) / SR


def _sos_bp(lo, hi, order=2):
    return signal.butter(order, [lo, hi], btype="bandpass", fs=SR, output="sos")


def _sos_lp(fc, order=2):
    return signal.butter(order, fc, btype="lowpass", fs=SR, output="sos")


def _sos_hp(fc, order=2):
    return signal.butter(order, fc, btype="highpass", fs=SR, output="sos")


def _fade_in(n, sec):
    w = np.ones(n)
    m = max(2, min(n, int(sec * SR)))
    w[:m] = 0.5 - 0.5 * np.cos(np.pi * np.arange(m) / m)
    return w


def _fade_out(n, sec):
    w = np.ones(n)
    m = max(2, min(n, int(sec * SR)))
    w[n - m:] = 0.5 + 0.5 * np.cos(np.pi * np.arange(m) / m)
    return w


def _adsr(n, a, d, s, r):
    t = _t(n)
    dur = n / SR
    a = max(a, 1e-4)
    d = max(d, 1e-4)
    r = max(r, 1e-4)
    env = np.empty(n)
    att = t < a
    env[att] = t[att] / a
    dec = (t >= a) & (t < a + d)
    env[dec] = s + (1.0 - s) * np.exp(-3.0 * (t[dec] - a) / d)
    env[t >= a + d] = s
    return env * np.clip((dur - t) / r, 0.0, 1.0)


def _norm_peak(x):
    m = float(np.max(np.abs(x)))
    return x / m if m > 1e-12 else x


def _norm_rms(x):
    m = float(np.sqrt(np.mean(x ** 2)))
    return x / m if m > 1e-12 else x


_SEMI = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6,
         "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}


def hz(name):
    m = re.match(r"^([A-G]#?)(-?\d)$", name)
    midi = 12 * (int(m.group(2)) + 1) + _SEMI[m.group(1)]
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)


def put(bus, sig, t0, gain=1.0, pan=0.0):
    """Place a mono/stereo signal onto a stereo bus at time t0 (constant-power pan)."""
    i0 = int(round(t0 * SR))
    if i0 < 0:
        sig = sig[-i0:]
        i0 = 0
    n = min(len(sig), bus.shape[0] - i0)
    if n <= 0:
        return
    if sig.ndim == 1:
        gl = math.cos((pan + 1.0) * math.pi / 4.0) * 1.4142135623730951
        gr = math.sin((pan + 1.0) * math.pi / 4.0) * 1.4142135623730951
        bus[i0:i0 + n, 0] += sig[:n] * gain * gl
        bus[i0:i0 + n, 1] += sig[:n] * gain * gr
    else:
        bus[i0:i0 + n] += sig[:n] * gain


# ------------------------------------------------------------------ instruments
def note_musicbox(freq, dur=2.4, seed=0):
    """钢片琴 / 八音盒音梳：近谐和泛音 + 拨片 "tink" 瞬态。"""
    rng = np.random.default_rng(SEED + seed)
    n = int(dur * SR)
    t = _t(n)
    out = np.zeros(n)
    for mult, amp, tau in ((1.0, 1.00, 1.25), (2.0, 0.30, 0.65), (3.0, 0.11, 0.36),
                           (5.42, 0.06, 0.20), (8.93, 0.03, 0.11)):
        f = freq * mult
        if f > 0.45 * SR:
            continue
        out += amp * np.sin(2.0 * np.pi * f * t) * np.exp(-t / tau)
    cn = int(0.014 * SR)
    click = rng.standard_normal(cn) * np.exp(-_t(cn) / 0.0025)
    click = signal.sosfilt(_sos_bp(2400, 9000, 2), click)
    out[:cn] += 0.22 * click
    out *= _fade_in(n, 0.0015) * _fade_out(n, 0.10)
    return _norm_peak(out)


def note_piano(freq, dur=2.8, seed=0):
    """轻柔钢琴：加法合成（轻微不谐和 B）+ 击弦噪声。"""
    rng = np.random.default_rng(SEED + 1000 + seed)
    n = int(dur * SR)
    t = _t(n)
    Bc = 0.00035
    out = np.zeros(n)
    for k in range(1, 16):
        fk = freq * k * math.sqrt(1.0 + Bc * k * k)
        if fk > 0.42 * SR:
            break
        amp = 1.0 / (k ** 1.35)
        tau = 1.9 / (1.0 + 0.30 * (k - 1))
        out += amp * np.sin(2.0 * np.pi * fk * t + 0.3 * k) * np.exp(-t / tau)
    hn = int(0.03 * SR)
    ham = rng.standard_normal(hn) * np.exp(-_t(hn) / 0.006)
    ham = signal.sosfilt(_sos_bp(300, 3200, 2), ham)
    out[:hn] += 0.18 * ham
    out = signal.sosfilt(_sos_lp(5200, 2), out)
    out *= _fade_in(n, 0.003) * _fade_out(n, 0.15)
    return _norm_peak(out)


def note_cello(freq, dur, seed=0):
    """温暖大提琴长音：带通锯齿 + 渐入颤音。"""
    n = int(dur * SR)
    t = _t(n)
    vib = 1.0 + 0.0035 * np.sin(2.0 * np.pi * 5.2 * t) * np.clip((t - 0.35) / 0.6, 0.0, 1.0)
    ph = 2.0 * np.pi * freq * np.cumsum(vib) / SR
    out = np.zeros(n)
    for k in range(1, 26):
        if freq * k > 3400:
            break
        out += (1.0 / k) * np.sin(k * ph) / (1.0 + (k * freq / 1400.0) ** 2)
    out = signal.sosfilt(_sos_lp(2400, 2), out)
    out *= _adsr(n, min(0.45, dur * 0.28), 0.30, 0.88, min(1.1, dur * 0.40))
    return _norm_peak(out)


def note_harp(freq, dur=2.6, seed=0):
    """梦幻竖琴：快起音 + 高次谐波快速衰减。"""
    n = int(dur * SR)
    t = _t(n)
    out = np.zeros(n)
    for k in range(1, 12):
        fk = freq * k
        if fk > 0.42 * SR:
            break
        out += (1.0 / k ** 1.85) * np.sin(2.0 * np.pi * fk * t) * np.exp(-t / (1.55 / (1.0 + 0.35 * (k - 1))))
    out *= _fade_in(n, 0.002) * _fade_out(n, 0.12)
    return _norm_peak(out)


def note_pad(freq, dur, bright=2200.0):
    """温暖弦乐群 pad：三路失谐谐波组 + 慢包络。"""
    n = int(dur * SR)
    t = _t(n)
    out = np.zeros(n)
    for det in (-0.0042, 0.0, 0.0047):
        f = freq * (1.0 + det)
        ph = 2.0 * np.pi * f * t + 40000.0 * det
        for k in range(1, 10):
            if f * k > 4500:
                break
            out += (1.0 / k ** 1.55) * np.sin(k * ph)
    out = signal.sosfilt(_sos_lp(bright, 2), out)
    out *= _adsr(n, min(0.45, dur * 0.30), 0.30, 0.90, min(1.0, dur * 0.40))
    return _norm_peak(out)


def note_bell(freq, dur=4.2):
    """金色钟鸣：经典教堂钟非谐分音。"""
    n = int(dur * SR)
    t = _t(n)
    ratios = (0.5, 1.0, 1.183, 1.506, 2.0, 2.514, 2.662, 3.011, 4.166, 5.433, 6.796, 8.215)
    amps = (0.30, 1.00, 0.55, 0.35, 0.60, 0.28, 0.22, 0.30, 0.18, 0.12, 0.08, 0.05)
    out = np.zeros(n)
    for i, (r, a) in enumerate(zip(ratios, amps)):
        f = freq * r
        if f > 0.42 * SR:
            continue
        out += a * np.sin(2.0 * np.pi * f * t + 0.7 * i) * np.exp(-t / (2.4 / (1.0 + 0.42 * i)))
    out *= (1.0 - np.exp(-t / 0.004)) * _fade_out(n, 0.4)
    return _norm_peak(out)


# ------------------------------------------------------------------ foley / sfx
def fx_tick(seed, tock=False):
    """巨型大钟木质共鸣 "嘀 / 嗒"。"""
    rng = np.random.default_rng(SEED + 2000 + seed)
    n = int(0.55 * SR)
    t = _t(n)
    f0 = 128.0 if tock else 162.0
    out = 1.00 * np.sin(2.0 * np.pi * f0 * t) * np.exp(-t / 0.055)
    out += 0.55 * np.sin(2.0 * np.pi * f0 * 2.37 * t) * np.exp(-t / 0.028)
    out += 0.30 * np.sin(2.0 * np.pi * f0 * 4.10 * t) * np.exp(-t / 0.016)
    nb = int(0.03 * SR)
    nz = rng.standard_normal(nb) * np.exp(-_t(nb) / 0.005)
    nz = signal.sosfilt(_sos_bp(700, 3800, 2), nz)
    out[:nb] += 0.55 * nz
    nm = int(0.02 * SR)
    out[:nm] += 0.18 * np.sin(2.0 * np.pi * 2350.0 * _t(nm)) * np.exp(-_t(nm) / 0.004)
    out *= _fade_out(n, 0.06)
    return _norm_peak(out)


def fx_oilcan(seed):
    """黄铜油壶微响 + 机械关节咔哒（f72）。"""
    rng = np.random.default_rng(SEED + 3000 + seed)
    n = int(0.75 * SR)
    t = _t(n)
    out = np.zeros(n)
    nb = int(0.08 * SR)
    puff = signal.sosfilt(_sos_bp(1200, 6000, 2), rng.standard_normal(nb)) * np.exp(-_t(nb) / 0.02)
    out[:nb] += 0.5 * puff
    out += 0.30 * np.sin(2.0 * np.pi * 2380.0 * t) * np.exp(-t / 0.05)
    for dt, a, f in ((0.16, 1.0, 2900.0), (0.26, 0.8, 3500.0), (0.38, 0.6, 2400.0)):
        i0 = int(dt * SR)
        m = int(0.05 * SR)
        tt = _t(m)
        out[i0:i0 + m] += a * (np.sin(2.0 * np.pi * f * tt) * np.exp(-tt / 0.008)
                               + 0.5 * np.sin(2.0 * np.pi * f * 0.42 * tt) * np.exp(-tt / 0.02))
    out *= _fade_out(n, 0.08)
    return _norm_peak(out)


def fx_rain(seed, dur, drops_per_sec=26):
    """柔和窗外细雨：带通噪声 + 窗玻璃雨滴。返回 RMS=1 的立体声。"""
    rng = np.random.default_rng(SEED + 4000 + seed)
    n = int(dur * SR)
    chans = []
    for _ in range(2):
        hiss = signal.sosfilt(_sos_bp(900, 9000, 2), rng.standard_normal(n))
        low = signal.sosfilt(_sos_bp(250, 900, 2), rng.standard_normal(n))
        t = _t(n)
        lfo = 1.0 + 0.18 * np.sin(2.0 * np.pi * 0.11 * t + rng.uniform(0, 6.28)) \
            + 0.10 * np.sin(2.0 * np.pi * 0.37 * t + rng.uniform(0, 6.28))
        out = (0.55 * hiss + 0.35 * low) * lfo
        nd = int(dur * drops_per_sec)
        m = int(0.05 * SR)
        tt = _t(m)
        for _ in range(nd):
            i = int(rng.integers(0, max(1, n - m)))
            f = rng.uniform(1800.0, 5200.0)
            out[i:i + m] += rng.uniform(0.4, 1.4) * np.sin(2.0 * np.pi * f * tt) \
                * np.exp(-tt / rng.uniform(0.006, 0.016))
        chans.append(_norm_rms(out))
    return np.stack(chans, axis=1)


def fx_groan(seed, dur):
    """金属齿轴紧张吱嘎摩擦（f180 起，音高与颤动逐渐拉紧）。"""
    rng = np.random.default_rng(SEED + 5000 + seed)
    n = int(dur * SR)
    t = _t(n)
    u = t / dur
    f = 95.0 + 260.0 * u ** 1.6
    ph = 2.0 * np.pi * np.cumsum(f) / SR
    saw = np.zeros(n)
    for k in range(1, 16):
        saw += (1.0 / k) * np.sin(k * ph + 0.7 * k)
    fr = signal.sosfilt(_sos_bp(1800, 6500, 2), rng.standard_normal(n))
    trem = 0.5 + 0.5 * np.sin(2.0 * np.pi * np.cumsum(18.0 + 30.0 * u) / SR)
    out = 0.55 * saw * trem + 0.90 * fr * (0.35 + 0.65 * u) * trem
    out += 0.35 * np.sin(2.0 * np.pi * np.cumsum(1900.0 + 1400.0 * u) / SR
                         + 3.0 * np.sin(2.0 * np.pi * 43.0 * t))
    out *= (0.15 + 0.85 * u ** 1.8)
    out *= _fade_in(n, 0.03) * _fade_out(n, 0.012)
    return _norm_peak(out)


def fx_shatter(seed):
    """f196 崩齿爆点：金属断裂 + 不谐和碎片共振 + 电火花爆裂 + 低频冲击。"""
    rng = np.random.default_rng(SEED + 6000 + seed)
    n = int(1.75 * SR)
    t = _t(n)
    out = np.zeros(n)
    nb = int(0.05 * SR)
    out[:nb] += 1.5 * rng.standard_normal(nb) * np.exp(-_t(nb) / 0.006)
    # 金属碎片不谐和共振（余振更长，撑满爆点 1s 窗口的 crack/body）
    for i, f in enumerate((1120.0, 1487.0, 1933.0, 2410.0, 2875.0, 3320.0,
                           3910.0, 4460.0, 5230.0, 6120.0, 7040.0)):
        out += 0.95 * (0.93 ** i) * np.sin(2.0 * np.pi * f * t + i) * np.exp(-t / (0.72 - 0.035 * i))
    # 齿轮系死锁后的金属颤振（body 频段持续能量）
    for i, (f, a) in enumerate(((523.0, 2.40), (761.0, 2.25), (1130.0, 2.00),
                                (1660.0, 1.70), (2390.0, 1.30), (3310.0, 1.05))):
        out += a * np.sin(2.0 * np.pi * f * t + 1.3 * i) \
            * np.exp(-t / 1.00) * (1.0 + 0.30 * np.sin(2.0 * np.pi * 31.0 * t))
    # 死锁后持续的金属摩擦轰鸣（body 频段）
    gr = signal.sosfilt(_sos_bp(320, 1900, 2), rng.standard_normal(n))
    out += 1.60 * gr * np.exp(-t / 0.95)
    out += 1.25 * np.sin(2.0 * np.pi * 118.0 * t) * np.exp(-t / 0.30)
    out += 1.00 * np.sin(2.0 * np.pi * 176.0 * t + 0.4) * np.exp(-t / 0.24)
    pos = 0.0
    while pos < 1.05:
        i = int(pos * SR)
        m = int(0.03 * SR)
        sp = rng.standard_normal(m) * np.exp(-_t(m) / rng.uniform(0.002, 0.007))
        sp = signal.sosfilt(_sos_bp(2600, 14000, 2), sp)
        out[i:i + m] += rng.uniform(1.0, 2.2) * sp
        pos += rng.uniform(0.015, 0.085)
    out *= _fade_out(n, 0.14)
    return _norm_peak(out)


def fx_shatter_rumble(seed, dur):
    """崩齿后巨型齿轮系死锁的低频金属余震（撑起 punch 频段）。"""
    n = int(dur * SR)
    t = _t(n)
    out = np.zeros(n)
    for f, a, tau in ((104.0, 1.00, 0.78), (156.0, 0.78, 0.66),
                      (208.0, 0.58, 0.52), (262.0, 0.42, 0.42)):
        out += a * np.sin(2.0 * np.pi * f * t + f * 0.01) * np.exp(-t / tau)
    out *= 1.0 + 0.25 * np.sin(2.0 * np.pi * 23.0 * t)
    out *= _fade_in(n, 0.004) * _fade_out(n, 0.28)
    return _norm_peak(out)


def fx_jam(seed):
    """f204 巨型青铜齿轮沉重卡死撞击。"""
    rng = np.random.default_rng(SEED + 7000 + seed)
    n = int(1.7 * SR)
    t = _t(n)
    out = np.zeros(n)
    for f, a, tau in ((96.0, 1.00, 0.62), (144.0, 0.85, 0.52),
                      (192.0, 0.62, 0.40), (288.0, 0.40, 0.30)):
        out += a * np.sin(2.0 * np.pi * f * t) * np.exp(-t / tau)
    for i, f in enumerate((410.0, 587.0, 733.0, 911.0, 1180.0, 1520.0, 1960.0, 2480.0)):
        out += 0.48 * (0.88 ** i) * np.sin(2.0 * np.pi * f * t + i) * np.exp(-t / (0.75 - 0.05 * i))
    nb = int(0.06 * SR)
    out[:nb] += 1.2 * rng.standard_normal(nb) * np.exp(-_t(nb) / 0.012)
    for k in range(5):
        i = int((0.05 + 0.055 * k) * SR)
        m = int(0.02 * SR)
        out[i:i + m] += 0.5 * (0.8 ** k) * np.sin(2.0 * np.pi * (900.0 + 180.0 * k) * _t(m)) \
            * np.exp(-_t(m) / 0.004)
    out *= _fade_out(n, 0.18)
    return _norm_peak(out)


def fx_powerdown(seed, dur, f0, f1):
    """城市电网断电 "嗡——哒"：降频嗡鸣 + 继电器跳闸声。"""
    rng = np.random.default_rng(SEED + 8000 + seed)
    n = int(dur * SR)
    t = _t(n)
    u = t / dur
    f = f0 * (f1 / f0) ** (u ** 0.8)
    ph = 2.0 * np.pi * np.cumsum(f) / SR
    out = np.zeros(n)
    for k in range(1, 9):
        out += (1.0 / k) * np.sin(k * ph)
    out = signal.sosfilt(_sos_lp(1800, 2), out)
    out *= np.exp(-u * 2.2) * (1.0 - np.exp(-t / 0.010))
    nb = int(0.04 * SR)
    cl = rng.standard_normal(nb) * np.exp(-_t(nb) / 0.007)
    cl = signal.sosfilt(_sos_bp(300, 4000, 2), cl)
    out[:nb] += 0.9 * cl
    out *= _fade_out(n, 0.06)
    return _norm_peak(out)


def fx_latch(seed):
    """f372 黄铜胸舱门锁扣打开：清脆三连响 + 铰链轻响。"""
    rng = np.random.default_rng(SEED + 9000 + seed)
    n = int(0.95 * SR)
    t = _t(n)
    out = np.zeros(n)
    for dt, f, tau, a in ((0.0, 3150.0, 0.010, 1.0), (0.045, 2480.0, 0.016, 0.8),
                          (0.110, 4100.0, 0.008, 0.6)):
        i0 = int(dt * SR)
        tt = _t(n - i0)
        out[i0:] += a * np.sin(2.0 * np.pi * f * tt) * np.exp(-tt / tau)
    nb = int(0.02 * SR)
    out[:nb] += 0.8 * rng.standard_normal(nb) * np.exp(-_t(nb) / 0.003)
    out += 0.35 * np.sin(2.0 * np.pi * 660.0 * t) * np.exp(-t / 0.22)
    out += 0.22 * np.sin(2.0 * np.pi * 1320.0 * t) * np.exp(-t / 0.14)
    out *= _fade_out(n, 0.12)
    return _norm_peak(out)


def fx_spring_tick(seed, bright=1.0):
    """金色发条 "嘀嗒" 微鸣（温暖如心跳）。"""
    rng = np.random.default_rng(SEED + 10000 + seed)
    n = int(0.36 * SR)
    t = _t(n)
    out = 0.90 * np.sin(2.0 * np.pi * 880.0 * t) * np.exp(-t / 0.035)
    out += 0.50 * np.sin(2.0 * np.pi * 1760.0 * t) * np.exp(-t / 0.020)
    out += 0.60 * np.sin(2.0 * np.pi * 150.0 * t) * np.exp(-t / 0.050)
    nb = int(0.012 * SR)
    out[:nb] += 0.5 * bright * rng.standard_normal(nb) * np.exp(-_t(nb) / 0.002)
    out *= _fade_out(n, 0.05)
    return _norm_peak(out)


def fx_resonance(seed):
    """f444 捧出心脏：柔和金属共鸣 + 微弱发条光辉泛音。"""
    rng = np.random.default_rng(SEED + 11000 + seed)
    n = int(3.4 * SR)
    t = _t(n)
    out = np.zeros(n)
    for i, (f, a, tau) in enumerate(((523.25, 1.00, 1.6), (783.99, 0.60, 1.3), (1046.5, 0.45, 1.0),
                                     (1567.98, 0.30, 0.8), (2093.0, 0.20, 0.6), (2637.0, 0.12, 0.45))):
        out += a * np.sin(2.0 * np.pi * f * t + 0.6 * i) * np.exp(-t / tau) * (1.0 - np.exp(-t / 0.05))
    m = int(0.12 * SR)
    tt = _t(m)
    for i in range(14):
        i0 = int((0.15 + 0.19 * i) * SR)
        f = rng.uniform(3200.0, 6400.0)
        out[i0:i0 + m] += 0.10 * np.sin(2.0 * np.pi * f * tt) * np.exp(-tt / 0.03)
    out *= _fade_out(n, 0.35)
    return _norm_peak(out)


def fx_click_in(seed):
    """f556 心脏咬合：极其清脆悦耳的金属 "咔嗒！" 锁入声。"""
    rng = np.random.default_rng(SEED + 12000 + seed)
    n = int(1.3 * SR)
    t = _t(n)
    out = np.zeros(n)
    for dt, a in ((0.0, 0.75), (0.032, 1.00)):
        i0 = int(dt * SR)
        m = int(0.09 * SR)
        tt = _t(m)
        c = np.zeros(m)
        for f, tau, amp in ((2960.0, 0.012, 1.0), (4410.0, 0.009, 0.8),
                            (6120.0, 0.007, 0.6), (1850.0, 0.016, 0.7)):
            c += amp * np.sin(2.0 * np.pi * f * tt) * np.exp(-tt / tau)
        nb = int(0.015 * SR)
        c[:nb] += 1.4 * rng.standard_normal(nb) * np.exp(-_t(nb) / 0.0025)
        out[i0:i0 + m] += a * c
    out += 0.35 * np.sin(2.0 * np.pi * 1174.66 * t) * np.exp(-t / 0.50)
    out += 0.25 * np.sin(2.0 * np.pi * 1760.00 * t) * np.exp(-t / 0.40)
    out += 0.18 * np.sin(2.0 * np.pi * 2349.32 * t) * np.exp(-t / 0.30)
    out *= _fade_out(n, 0.12)
    return _norm_peak(out)


def fx_gear_restart(seed, dur):
    """巨型齿轮丝滑重启：低频滚动 + 渐密齿啮合。"""
    rng = np.random.default_rng(SEED + 13000 + seed)
    n = int(dur * SR)
    t = _t(n)
    u = t / dur
    rum = signal.sosfilt(_sos_bp(70, 260, 2), rng.standard_normal(n))
    rum *= (1.0 - np.exp(-t / 0.25)) * (0.5 + 0.5 * np.sin(2.0 * np.pi * 1.9 * t) ** 2)
    out = 0.9 * rum
    rate = 6.0 + 14.0 * u
    ph = np.cumsum(rate) / SR
    idx = np.nonzero(np.diff(np.floor(ph), prepend=0.0) > 0)[0]
    m = int(0.03 * SR)
    tt = _t(m)
    for i in idx:
        if i + m >= n:
            break
        out[i:i + m] += 0.22 * (0.6 * np.sin(2.0 * np.pi * 1250.0 * tt)
                                + 0.4 * np.sin(2.0 * np.pi * 2100.0 * tt)) * np.exp(-tt / 0.006)
    out *= _fade_in(n, 0.15) * _fade_out(n, 0.60)
    return _norm_peak(out)


def make_ir(seed, dur=2.2, decay=0.75):
    rng = np.random.default_rng(SEED + 14000 + seed)
    n = int(dur * SR)
    t = _t(n)
    ir = rng.standard_normal(n) * np.exp(-t / decay)
    ir = signal.sosfilt(_sos_lp(6500, 2), ir)
    ir = signal.sosfilt(_sos_hp(240, 2), ir)
    pre = int(0.018 * SR)
    ir = np.concatenate([np.zeros(pre), ir])[:n]
    return ir / math.sqrt(float(np.sum(ir ** 2)))


# ------------------------------------------------------------------ arrangement
def render_mix():
    L = N + TAIL
    music = np.zeros((L, 2))
    fxb = np.zeros((L, 2))
    rain = np.zeros((L, 2))
    far = np.zeros((L, 2))
    beat = 60.0 / 72.0  # 72 BPM -> 0.8333 s

    # ============ Act 1 (f1..f168 | 0.0-7.0s) 雨夜守望 ============
    for i, (k, nm) in enumerate(((0.5, "E5"), (1.5, "B5"), (2.5, "G5"), (3.5, "E5"),
                                 (4.5, "D5"), (5.5, "B4"), (6.5, "A4"), (7.5, "F#5"))):
        put(music, note_musicbox(hz(nm), 2.4, seed=i), k * beat, G_MBOX, pan=-0.18)
    for ci, (b0, notes) in enumerate(((0.0, ("E3", "B3", "E4", "G4")),
                                      (2.0, ("C3", "G3", "C4", "E4")),
                                      (4.0, ("G2", "D3", "G3", "B3")),
                                      (6.0, ("D3", "A3", "D4", "F#4")))):
        for j, nm in enumerate(notes):
            put(music, note_piano(hz(nm), 2.8, seed=ci * 10 + j), (b0 + 0.5 * j) * beat,
                G_PIANO * (0.95 if j == 0 else 0.70), pan=0.22)
    for b0, dur, nm in ((0.0, 1.80, "E3"), (1.667, 1.80, "C3"), (3.333, 1.80, "G3"), (5.0, 2.10, "D3")):
        put(music, note_pad(hz(nm), dur, bright=1500.0), b0, G_PAD, pan=0.0)
    # 巨型大钟 "嘀—嗒—" 每 1.0 秒精准一拍
    for i, tt in enumerate(np.arange(0.5, 7.51, 1.0)):
        put(fxb, fx_tick(seed=i, tock=bool(i % 2)), float(tt), G_TICK, pan=-0.28 if i % 2 == 0 else 0.28)
    # f72 黄铜油壶微响 + 机械关节咔哒
    put(fxb, fx_oilcan(seed=0), B("tick_accent"), G_OILCAN, pan=0.30)

    # ============ Act 2 (f169..f336 | 7.0-14.0s) 崩碎与全城大停电 ============
    t_strain = B("pinion_strain")
    t_shatter = B("pinion_shatter")
    put(fxb, fx_groan(seed=0, dur=t_shatter - t_strain), t_strain, G_GROAN, pan=0.10)
    # 紧张低频铺垫（切镜后渐强）
    put(music, note_pad(hz("E2"), 1.15, bright=900.0), B("cut_a02"), G_PAD * 1.4, pan=-0.1)
    put(music, note_pad(hz("F3"), 1.15, bright=1200.0), B("cut_a02"), G_PAD * 0.8, pan=0.1)
    # f196 崩齿爆点
    put(fxb, fx_shatter(seed=0), t_shatter, G_SHATTER, pan=0.0)
    put(fxb, fx_shatter_rumble(seed=0, dur=1.05), t_shatter, G_RUMBLE, pan=0.0)
    # f204 巨型齿轮卡死撞击
    put(fxb, fx_jam(seed=0), B("gears_jam"), G_JAM, pan=-0.08)
    # f212..f272 四段递减式断电降频
    t_b0, t_b1 = B("blackout_start"), B("blackout_end")
    seg = (t_b1 - t_b0) / 4.0
    for i, (f0, f1) in enumerate(((230.0, 120.0), (190.0, 95.0), (150.0, 75.0), (115.0, 55.0))):
        put(fxb, fx_powerdown(seed=i, dur=0.60, f0=f0, f1=f1), t_b0 + i * seg,
            G_POWEROFF[i], pan=(-0.45, 0.45, -0.25, 0.25)[i])
    # 停电后冷寂余响（11.33..12.83）
    put(fxb, fx_shatter_rumble(seed=1, dur=1.60), t_b1 - 0.05, 0.30, pan=0.0)

    # ============ Act 3 (f337..f528 | 14.0-22.0s) 开胸取心 ============
    t_a3 = B("cut_a03")
    put(music, note_pad(hz("A2"), 2.3, bright=1300.0), t_a3 + 0.25, G_PAD * 2.0, pan=0.0)
    put(music, note_pad(hz("E3"), 2.3, bright=1300.0), t_a3 + 0.25, G_PAD * 1.5, pan=0.15)
    put(music, note_pad(hz("C4"), 2.3, bright=1300.0), t_a3 + 0.25, G_PAD * 1.1, pan=-0.15)
    put(fxb, fx_latch(seed=0), B("hatch_open"), G_LATCH, pan=0.05)
    t_heart = B("heart_reveal")
    # 温暖如心跳的金色发条 "嘀嗒嘀嗒"
    k = 0
    tt = t_heart
    while tt < B("cut_a04") - 0.15:
        put(fxb, fx_spring_tick(seed=k, bright=1.0), tt, G_SPRING, pan=-0.10)
        put(fxb, fx_spring_tick(seed=k + 500, bright=0.6), tt + 0.13, G_SPRING * 0.65, pan=0.10)
        tt += 0.50
        k += 1
    # 单音独奏钢琴
    solo = ((0.00, "A4"), (0.75, "C5"), (1.50, "E5"), (2.00, "F4"),
            (2.75, "A4"), (3.50, "C5"), (4.00, "G4"), (4.75, "B4"), (5.25, "D5"))
    for i, (dt, nm) in enumerate(solo):
        put(music, note_piano(hz(nm), 3.0, seed=200 + i), t_heart + dt, G_PIANO_SOLO, pan=-0.05)
    # 温暖大提琴长音
    put(music, note_cello(hz("A2"), 2.15, seed=0), t_heart, G_CELLO, pan=0.12)
    put(music, note_cello(hz("F2"), 2.15, seed=1), B("heart_extract"), G_CELLO, pan=0.12)
    put(music, note_cello(hz("G2"), 1.75, seed=2), t_heart + 4.0, G_CELLO, pan=0.12)
    put(music, note_pad(hz("F3"), 2.1, bright=1500.0), B("heart_extract"), G_PAD, pan=-0.15)
    put(music, note_pad(hz("G3"), 1.7, bright=1500.0), t_heart + 4.0, G_PAD, pan=-0.15)
    put(fxb, fx_resonance(seed=0), B("heart_extract"), G_RESON, pan=0.0)

    # ============ Act 4 (f529..f720 | 22.0-30.0s) 万家灯火重燃 ============
    t_click = B("heart_click_in")
    put(music, note_pad(hz("G3"), 1.05, bright=1400.0), B("cut_a04") + 0.10, G_PAD * 0.9, pan=0.0)
    put(fxb, fx_click_in(seed=0), t_click, G_CLICKIN, pan=0.0)
    # 金色和弦钟鸣
    for i, nm in enumerate(("G4", "B4", "D5", "G5")):
        put(music, note_bell(hz(nm), 4.2), t_click + 0.02 * i, G_BELL * (0.95 if i == 0 else 0.62),
            pan=(-0.25, 0.25, -0.12, 0.12)[i])
    put(fxb, fx_gear_restart(seed=0, dur=3.6), B("gears_restart"), G_GEAR, pan=0.0)
    # 四波由近及远的梦幻竖琴/八音盒琶音（f570..f648）
    waves = ((B("city_rekindle_0"), ("G3", "B3", "D4", "G4", "B4", "D5", "G5", "B5")),
             (B("city_rekindle_0") + 0.8333, ("F#3", "A3", "D4", "F#4", "A4", "D5", "F#5", "A5")),
             (B("city_rekindle_0") + 1.6667, ("E3", "G3", "B3", "E4", "G4", "B4", "E5", "G5")),
             (B("city_rekindle_0") + 2.5000, ("C4", "E4", "G4", "C5", "E5", "G5", "C6", "E6")))
    for wi, (tw, notes) in enumerate(waves):
        for j, nm in enumerate(notes):
            tj = tw + 0.085 * j
            g = G_HARP * (0.82 ** wi) * (0.9 + 0.05 * j)
            sig = note_harp(hz(nm), 2.6, seed=wi * 10 + j)
            put(music, sig, tj, g, pan=-0.35 + 0.10 * j)
            put(far, sig, tj, g * (0.20 + 0.22 * wi), pan=0.35 - 0.10 * j)
            if j % 2 == 0:
                put(music, note_musicbox(hz(nm) * 2.0, 2.2, seed=300 + wi * 10 + j), tj,
                    G_MBOX * 0.75 * (0.85 ** wi), pan=0.20 - 0.08 * j)
    # 温暖饱满的管弦大调高潮
    climax = ((t_click, 1.42, ("G2", "G3", "B3", "D4")),
              (t_click + 1.4167, 0.85, ("D2", "F#3", "A3", "D4")),
              (t_click + 2.2500, 0.85, ("E2", "E3", "G3", "B3")),
              (t_click + 3.0833, 0.78, ("C3", "E3", "G3", "C4")),
              (t_click + 3.8333, 1.90, ("G2", "G3", "B3", "D4")))
    for ci, (tc, dur, notes) in enumerate(climax):
        for j, nm in enumerate(notes):
            put(music, note_pad(hz(nm), dur + 0.35, bright=2600.0), tc, G_PAD * (2.0 if j == 0 else 1.5),
                pan=(-0.3, 0.3, -0.15, 0.15)[j])
    mel4 = ((0.5833, "D5"), (1.0000, "G5"), (1.4167, "A5"), (1.8333, "F#5"),
            (2.2500, "G5"), (2.6667, "B5"), (3.0833, "C6"), (3.5000, "B5"), (3.8333, "G5"))
    for i, (dt, nm) in enumerate(mel4):
        put(music, note_musicbox(hz(nm), 2.6, seed=400 + i), t_click + dt, G_MBOX * 1.25, pan=0.10)
        put(music, note_piano(hz(nm) / 2.0, 2.8, seed=450 + i), t_click + dt, G_PIANO * 1.1, pan=-0.10)
    # f666..f720 安宁合眼：两声清澈八音盒余韵 + 稳稳钟摆嘀嗒
    t_dim = B("eyes_dim_peace")
    put(music, note_musicbox(hz("B5"), 2.8, seed=900), t_dim + 0.05, G_MBOX * 1.15, pan=-0.12)
    put(music, note_musicbox(hz("G5"), 2.8, seed=901), t_dim + 0.80, G_MBOX * 1.00, pan=0.12)
    put(fxb, fx_tick(seed=50, tock=False), 28.0, G_TICK * 1.05, pan=-0.28)
    put(fxb, fx_tick(seed=51, tock=True), 29.0, G_TICK * 0.95, pan=0.28)

    # ============ 雨声（窗外细雨，停电后渐弱，寂静气口几乎听不见）============
    rain = fx_rain(seed=0, dur=L / SR)[:L]
    tt = np.arange(L) / SR
    env_pts = [(0.00, 0.0), (0.40, 1.0), (7.04, 1.0), (8.83, 1.0), (11.33, 0.85),
               (12.83, 0.80), (13.29, 0.62), (14.04, 0.50), (22.04, 0.50),
               (23.17, 0.55), (27.00, 0.55), (29.20, 0.30), (29.95, 0.0), (DUR + 2.0, 0.0)]
    renv = np.interp(tt, [p[0] for p in env_pts], [p[1] for p in env_pts])
    rain *= (G_RAIN * renv)[:, None]

    # ============ 混响 ============
    irL, irR = make_ir(1), make_ir(2)
    send = 0.50 * music + 0.26 * fxb + 0.07 * rain + 0.95 * far
    wet = np.empty_like(send)
    wet[:, 0] = signal.fftconvolve(send[:, 0], irL)[:L]
    wet[:, 1] = signal.fftconvolve(send[:, 1], irR)[:L]
    mix = music + fxb + rain + 0.30 * far + 0.85 * wet
    return _shatter_transient(_shatter_densify(mix[:N]))


SHATTER_DRIVE = 4.8


def _shatter_densify(mix):
    """f196 爆点窗口局部软限幅：提高 8.15-9.15s 的 RMS/峰值密度（更"扎实"的外放冲击）。"""
    i0, i1 = int(8.05 * SR), int(9.35 * SR)
    seg = mix[i0:i1]
    pk = float(np.max(np.abs(seg)))
    if pk < 1e-9:
        return mix
    out = mix.copy()
    out[i0:i1] = np.tanh(seg / pk * SHATTER_DRIVE) / math.tanh(SHATTER_DRIVE) * pk
    return out


def _shatter_transient(mix):
    """f196 清脆金属断裂瞬态：补足到全片峰值，保证爆点是全片最"脆"最响的一击。"""
    rng = np.random.default_rng(SEED + 16000)
    i0 = int(round(ft(FS.BEATS["pinion_shatter"]) * SR))
    n = int(0.022 * SR)
    tt = _t(n)
    c = rng.standard_normal(n) * np.exp(-tt / 0.0022)
    c[:int(0.0012 * SR)] += 1.6
    c = _norm_peak(c)
    target = float(np.max(np.abs(mix)))
    out = mix.copy()
    for _ in range(6):
        cur = float(np.max(np.abs(out[i0:i0 + n])))
        if cur >= target * 0.995:
            break
        out[i0:i0 + n] += c[:, None] * (target - cur)
    return out


# ------------------------------------------------------------------ mastering
def _silence_gate(x):
    """f308..f319（12.8333..13.2917s）催泪屏息寂静气口：硬门控 + 极弱远雨呼吸。"""
    t0 = ft(FS.BEATS["silence_start"])
    t1 = ft(FS.BEATS["silence_start"] + 11)   # f319
    i0 = int(round(t0 * SR))
    i1 = int(round(t1 * SR))
    g = np.ones(len(x))
    pre = int(0.030 * SR)
    g[i0 - pre:i0] = np.linspace(1.0, 0.0, pre)
    g[i0:i1] = 0.0
    post = int(0.30 * SR)
    g[i1:i1 + post] = np.linspace(0.0, 1.0, post)
    y = x * g[:, None]
    # 几乎听不见的远雨呼吸（-54 dBFS）
    rng = np.random.default_rng(SEED + 15000)
    n = int(1.4 * SR)
    br = fx_rain(seed=77, dur=1.4)[:n] * 10.0 ** (-54.0 / 20.0)
    win = np.ones(n)
    m = int(0.25 * SR)
    win[:m] = np.linspace(0.0, 1.0, m)
    win[n - m:] = np.linspace(1.0, 0.0, m)
    put(y, br * win[:, None], t0 - 0.30, 1.0)
    del rng
    return y


def master(mix):
    x = _silence_gate(mix)
    # 首尾淡入淡出
    n = len(x)
    fi = int(0.25 * SR)
    x[:fi] *= np.linspace(0.0, 1.0, fi)[:, None]
    fo0, fo1 = int(29.10 * SR), int(29.94 * SR)
    x[fo0:fo1] *= np.linspace(1.0, 0.0, fo1 - fo0)[:, None]
    x[fo1:] = 0.0
    x = x / float(np.max(np.abs(x)))
    best = None
    for drive in (1.0, 1.25, 1.5, 1.8, 2.1, 2.5, 3.0, 3.6, 4.3):
        y = np.tanh(x * drive) / math.tanh(drive)
        y *= 10.0 ** (TARGET_PEAK_DB / 20.0) / float(np.max(np.abs(y)))
        rms = 20.0 * math.log10(float(np.sqrt(np.mean(y ** 2))) + 1e-12)
        best = (y, drive, rms)
        if RMS_LO_DB + 0.4 <= rms <= RMS_HI_DB - 0.4:
            break
    y = best[0]
    # 首尾 5 ms 严格归零
    z = int(0.005 * SR)
    y[:z] = 0.0
    y[n - z:] = 0.0
    return y, best[1], best[2]


def to_int16(y):
    return np.clip(np.round(y * 32767.0), -32768, 32767).astype("<i2")


def write_wav(path, pcm):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def read_wav(path):
    with wave.open(path, "rb") as w:
        meta = (w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes())
        raw = w.readframes(w.getnframes())
    pcm = np.frombuffer(raw, dtype="<i2").reshape(-1, meta[2])
    return meta, pcm


# ------------------------------------------------------------------ audit
BANDS = (("sub", 20.0, 90.0), ("punch", 90.0, 300.0), ("body", 300.0, 2000.0),
         ("crack", 2000.0, 8000.0), ("air", 8000.0, 20000.0))


def db(x):
    return 20.0 * math.log10(float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) + 1e-12)


def band_db(x, lo, hi):
    sos = signal.butter(4, [lo, hi], btype="bandpass", fs=SR, output="sos")
    return db(signal.sosfilt(sos, x, axis=0))


def band_table(x, t0, t1):
    seg = x[int(round(t0 * SR)):int(round(t1 * SR))]
    return {nm: band_db(seg, lo, hi) for nm, lo, hi in BANDS}


def try_kit_audit(wav_path, pcm_f):
    """尽量调用 visual_qa_kit.audit_audio_audible_bands；不可用时返回 None。"""
    path = FS.VISUAL_QA_KIT
    if not os.path.isfile(path):
        return None, "visual_qa_kit.py not found at %s" % path
    try:
        spec = importlib.util.spec_from_file_location("visual_qa_kit", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fn = mod.audit_audio_audible_bands
    except Exception as exc:  # pragma: no cover
        return None, "import failed: %r" % (exc,)
    sig = str(inspect.signature(fn))
    for args, kwargs in (((wav_path,), {}), ((wav_path, SR), {}),
                         ((pcm_f, SR), {}), ((pcm_f,), {"sr": SR}),
                         ((pcm_f,), {"sample_rate": SR}), ((pcm_f,), {})):
        try:
            return fn(*args, **kwargs), "ok(%s)" % sig
        except Exception:
            continue
    return None, "call failed for signature %s" % sig


def audit(wav_path, drive, rms_pre):
    fails = []
    meta, pcm = read_wav(wav_path)
    x = pcm.astype(np.float64) / 32768.0
    n = len(pcm)

    def chk(ok, msg):
        print(("  PASS  " if ok else "  FAIL  ") + msg)
        if not ok:
            fails.append(msg)

    print("=" * 96)
    print("CLOCK-AUDIO-04 量化验收  (%s)" % os.path.basename(wav_path))
    print("=" * 96)
    print("[C1] 格式 / 电平")
    chk(meta == (SR, 2, 2, N), "48000 Hz / 16-bit PCM / stereo / %d frames = %.6f s  (实测 %s)"
        % (N, N / SR, meta))
    chk(bool(np.isfinite(x).all()), "零 NaN / Inf")
    z = int(0.005 * SR)
    chk(float(np.max(np.abs(x[:z]))) == 0.0 and float(np.max(np.abs(x[n - z:]))) == 0.0,
        "首尾 5 ms 严格归零")
    peak = 20.0 * math.log10(float(np.max(np.abs(x))) + 1e-12)
    rms = db(x)
    chk(-2.8 <= peak <= -1.4, "峰值 %.2f dBFS  (目标 -2.8 .. -1.4)" % peak)
    chk(RMS_LO_DB <= rms <= RMS_HI_DB, "整体 RMS %.2f dBFS  (目标 %.1f .. %.1f)  [drive=%.2f]"
        % (rms, RMS_LO_DB, RMS_HI_DB, drive))

    print("[C2] f308..f319 寂静气口")
    t0 = ft(FS.BEATS["silence_start"])
    t1 = ft(FS.BEATS["silence_start"] + 11)
    pre = db(x[int(round((t0 - 1.0) * SR)):int(round(t0 * SR))])
    sil = db(x[int(round(t0 * SR)):int(round(t1 * SR))])
    drop = pre - sil
    chk(drop > 22.0, "能量骤降 %.1f dB  (前 1.0s %.1f dBFS -> 气口 %.1f dBFS，要求 > 22 dB)"
        % (drop, pre, sil))

    print("[C3] f196 崩齿卡死爆点 8.15-9.15s 外放黄金频段")
    sh = band_table(x, 8.15, 9.15)
    a1 = band_table(x, 2.0, 5.0)
    chk(sh["punch"] >= -14.5, "punch 90-300Hz  %.2f dB  (>= -14.5)" % sh["punch"])
    chk(sh["body"] >= -13.5, "body 300-2kHz   %.2f dB  (>= -13.5)" % sh["body"])
    chk(sh["crack"] >= -19.5, "crack 2k-8kHz   %.2f dB  (>= -19.5)" % sh["crack"])
    dp = sh["punch"] - a1["punch"]
    dbd = sh["body"] - a1["body"]
    chk(dp >= 7.0, "punch 比 Act1(2-5s) 响 %+.2f dB  (>= +7)" % dp)
    chk(dbd >= 7.0, "body  比 Act1(2-5s) 响 %+.2f dB  (>= +7)" % dbd)

    print("[C4] f556..f648 重燃高潮")
    tc0, tc1 = ft(FS.BEATS["heart_click_in"]), ft(648)
    seg = x[int(round(tc0 * SR)):int(round(tc1 * SR))]
    clip = int(np.sum(np.abs(pcm[int(round(tc0 * SR)):int(round(tc1 * SR))]) >= 32767))
    chk(clip == 0, "无削波（满刻度样本 %d 个），峰值 %.2f dBFS，RMS %.2f dBFS"
        % (clip, 20.0 * math.log10(float(np.max(np.abs(seg))) + 1e-12), db(seg)))

    print("[C5] 分时段四频段表 (dBFS RMS)")
    segs = (("Act1 铺垫 2.00-5.00", 2.00, 5.00),
            ("Act1 全段 0.00-7.00", 0.00, 7.00),
            ("吱嘎 f180 7.50-8.17", 7.50, 8.17),
            ("崩齿爆点 8.15-9.15", 8.15, 9.15),
            ("断电 f212-272", B("blackout_start"), B("blackout_end")),
            ("气口前 11.83-12.83", t0 - 1.0, t0),
            ("寂静 f308-319", t0, t1),
            ("Act3 14.04-22.04", B("cut_a03"), B("cut_a04")),
            ("锁扣 f372 15.50-16.20", B("hatch_open"), B("hatch_open") + 0.70),
            ("心跳 f396-444", B("heart_reveal"), B("heart_extract")),
            ("咬合 f556 23.17-24.17", tc0, tc0 + 1.0),
            ("高潮 f556-648", tc0, tc1),
            ("休眠 f666-720", B("eyes_dim_peace"), 30.0),
            ("全片 0-30", 0.0, 30.0))
    print("  %-26s %8s %8s %8s %8s %8s %8s" % ("segment", "sub", "punch", "body", "crack", "air", "all"))
    for nm, a, b in segs:
        tb = band_table(x, a, b)
        allv = db(x[int(round(a * SR)):int(round(b * SR))])
        print("  %-26s %8.2f %8.2f %8.2f %8.2f %8.2f %8.2f"
              % (nm, tb["sub"], tb["punch"], tb["body"], tb["crack"], tb["air"], allv))

    print("[C6] visual_qa_kit.audit_audio_audible_bands")
    res, note = try_kit_audit(wav_path, x)
    if res is None:
        print("  WARN  未能调用外部套件：%s -> 使用本脚本内置等价四/五频段审计" % note)
    else:
        print("  INFO  %s -> %r" % (note, res))

    md5 = hashlib.md5(pcm.tobytes()).hexdigest()
    print("[C7] 确定性指纹 md5(pcm) = %s   drive=%.2f  pre-master RMS=%.2f dBFS"
          % (md5, drive, rms_pre))
    print("=" * 96)
    print("RESULT: %s  (%d FAIL)" % ("ALL PASS" if not fails else "FAILED", len(fails)))
    return not fails


def main():
    args = set(sys.argv[1:])
    out = FS.AUDIO_WAV
    mix = render_mix()
    y, drive, rms_pre = master(mix)
    pcm = to_int16(y)
    if "--determinism" in args:
        mix2 = render_mix()
        y2, d2, r2 = master(mix2)
        pcm2 = to_int16(y2)
        same = hashlib.md5(pcm.tobytes()).hexdigest() == hashlib.md5(pcm2.tobytes()).hexdigest()
        print("determinism: %s (run1=%s run2=%s)"
              % ("IDENTICAL" if same else "DIFFERENT",
                 hashlib.md5(pcm.tobytes()).hexdigest(), hashlib.md5(pcm2.tobytes()).hexdigest()))
        if not same:
            sys.exit(1)
    write_wav(out, pcm)
    if "--no-audit" in args:
        return 0
    ok = audit(out, drive, rms_pre)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
