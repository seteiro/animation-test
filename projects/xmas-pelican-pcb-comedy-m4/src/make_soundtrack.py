#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M4-AUDIO-03 — 30.000s / 48 kHz / 16-bit / stereo comedy score + frame-accurate Foley
for the MiniMax-M4 short 《鹈鹕被液压机按成圣诞 PCB》.

* Pure Python stdlib + numpy only — ZERO external audio assets.
* Every cue is placed from film_spec.FPS / BEATS / ACTS (frame -> sample = frame * 1600).
* Output path is film_spec.AUDIO_WAV.
* The script masters itself (compressor -> comedic-pause duck -> look-ahead limiter)
  and then runs a hard self-check (format, peak/RMS window, head/tail zeros, comedic
  pause drop, f350 THUD energy jump, f451 PSSSHT HF signature, f735 CLICK / f775 CLINK /
  f780 DING transients and frame-locked onsets).  Non-zero exit code if anything fails.

Run:  python3 make_soundtrack.py
"""

import os
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.dont_write_bytecode = True          # stay inside the two allowed files (no __pycache__)

import film_spec as FS  # noqa: E402

# --------------------------------------------------------------------------- contract
SR = 48000
FPS = int(FS.FPS)
DUR = float(FS.DURATION_SEC)
N = int(round(SR * DUR))                      # 1,440,000 samples
SPF = SR // FPS                               # samples per frame (1600)
BEATS = dict(FS.BEATS)
ACTS = dict(FS.ACTS)
OUT_WAV = FS.AUDIO_WAV

assert FPS == 30 and SPF * FPS == SR, "film_spec.FPS must be 30 for 48 kHz frame locking"
assert N == 1440000, "duration must be exactly 30.000 s"

RNG = np.random.default_rng(20251225)
# Independent stream for the PLAN C boom voices: keeps every pre-existing cue's random sequence
# (music box phases, chimes, SMD pans ...) bit-identical to the original score.
BOOM_RNG = np.random.default_rng(20251226)
TAU = 2.0 * np.pi

# Peak window required by the spec (-2 .. -6 dBFS) -> hit hard at -2.2 dBFS for cinema shockwave!
CEILING = 0.7733
# Master compressor
COMP_THR_DB = -24.0
COMP_RATIO = 3.0

# ---- PLAN C boom balance (tuned by parallel coordinate descent against the measured
#      4-band loudness table + AAC round-trip overshoot; see specs/w3_boom_upgrade.md) -------
# Act 2 node 1 (f181 darkening + press descent)
BOOM_W_BRAAM = 1.3213      # distorted brass chord weight inside darken_thunder_rumble()
BOOM_W_THUNDER = 1.3325    # 100-1200 Hz rolling thunder weight inside darken_thunder_rumble()
BOOM_W_GROAN = 0.1990      # gantry groan (only <90 Hz ingredient of node 1)
BOOM_THUNDER_CORR = 0.8887 # L/R correlation of the Act 2 thunder bed
BOOM_SAT_DRIVE = 4.0000    # final saturation drive of the node-1 boom
BOOM_TAU_BRAAM = 0.8500    # brass chord decay (s)
BOOM_TAU_THUNDER = 1.0500  # first rolling-thunder wave decay (s)
BOOM_BRAAM_MID = 1.0000    # extra weight of the 130/195/260 Hz chest notes
BOOM_TH_LO = 1.0000        # weight of the 95-250 Hz chest band inside the thunder bed
BOOM_DARK_GAIN = 0.8000    # post-compressor injection gain for darken_thunder_rumble()
BOOM_MACH_GAIN = 0.4200    # heavy industrial machinery bed, 6.5 s - 9.5 s
# Act 3 node 2 (f350 slam)
SLAM_PUNCH_DRIVE = 3.0     # saturation of the 100-350 Hz chest punch
SLAM_W_PUNCH = 0.8382
SLAM_W_SUB = 3.8375        # controlled 40-75 Hz dive
SLAM_W_CRACK = 0.2000
SLAM_W_METAL = 4.4000
SLAM_W_WOOD = 1.2997
SLAM_W_THUNDER = 1.6000    # 2.5 s rolling thunder aftershock
SLAM_W_SHIM = 0.2000       # 2-8 kHz crackle shimmer (noise -> drives AAC overshoot, keep modest)
SLAM_W_RING = 1.0000       # 2-7 kHz pure metallic ring (AAC-friendly brightness)
SLAM_THUNDER_CORR = 0.9806 # L/R correlation of the thunder bed (wide, but mono-audible)
SLAM_SAT_DRIVE = 3.4350    # final saturation drive of the slam layer
SLAM_GAIN = 0.9500         # post-compressor injection gain for imax_shockwave()
# decay times: long tails lift the 1-second-window RMS without lifting the transient peak
SLAM_TAU_PUNCH = 0.6742
SLAM_TAU_SUB = 0.4500
SLAM_TAU_K = 3.2177        # multiplier on the anvil / wood decay times
SLAM_TAU_THUNDER = 1.7727
SLAM_TAU_SHIM = 1.1270
SLAM_WAVE2 = 0.8683        # 2nd roll (+0.34 s)
SLAM_WAVE3 = 1.3587        # 3rd roll (+0.82 s)
SLAM_TH_LO = 1.4000        # weight of the 95-250 Hz chest band inside the thunder bed
SLAM_GAIN = 0.95           # post-compressor injection gain for imax_shockwave()
WHOOSH_GAIN = 0.30
THUD_AUX_GAIN = 0.45       # compressed aux layer (thud()) — sub removed on purpose


# --------------------------------------------------------------------------- helpers
def f2s(frame):
    """Frame number -> sample index, using the task's convention t = frame / FPS."""
    return int(round(frame * SPF))


def t2s(sec):
    return int(round(sec * SR))


def db(x):
    return 20.0 * np.log10(max(float(x), 1e-12))


def norm(y):
    m = float(np.max(np.abs(y))) if len(y) else 0.0
    return y / m if m > 1e-12 else y


def pan_gains(pan):
    p = (np.clip(pan, -1.0, 1.0) + 1.0) * (np.pi / 4.0)
    return np.cos(p), np.sin(p)


def add(bus, sig, start, gain=1.0, pan=0.0):
    """Mix a mono (pan, may be an array) or stereo signal into a stereo bus."""
    start = int(start)
    if sig.ndim == 1:
        l, r = pan_gains(pan)
        st = np.stack([sig * l, sig * r], axis=1)
    else:
        st = sig
    st = st * gain
    if start < 0:
        st = st[-start:]
        start = 0
    end = min(N, start + len(st))
    if end <= start:
        return
    bus[start:end] += st[: end - start]


def fft_filter(x, lo=None, hi=None, order=4):
    """Zero-phase Butterworth-shaped band limiting in the FFT domain (vectorised)."""
    n = len(x)
    if n < 8:
        return x.copy()
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    H = np.ones_like(f)
    if lo is not None and lo > 0:
        H *= 1.0 / np.sqrt(1.0 + (lo / np.maximum(f, 1e-6)) ** (2 * order))
    if hi is not None and hi > 0:
        H *= 1.0 / np.sqrt(1.0 + (f / hi) ** (2 * order))
    return np.fft.irfft(X * H, n)


def band_bank(nz, centers, bw_oct=0.5):
    """Fixed log-spaced Gaussian band-pass bank -> (n_bands, n) for swept filtering."""
    n = len(nz)
    X = np.fft.rfft(nz)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    out = np.zeros((len(centers), n))
    for i, c in enumerate(centers):
        H = np.exp(-0.5 * (np.log2(np.maximum(f, 1.0) / c) / (bw_oct / 2.0)) ** 2)
        out[i] = np.fft.irfft(X * H, n)
    return out


def swept_noise(nz, centers, fc, width=0.5, bw_oct=0.5):
    """Noise whose spectral centre follows the trajectory fc(t) (array)."""
    bank = band_bank(nz, centers, bw_oct)
    w = np.exp(-0.5 * ((np.log2(centers[:, None]) - np.log2(fc[None, :])) / width) ** 2)
    y = (bank * w).sum(axis=0) / np.sqrt((w ** 2).sum(axis=0))
    return norm(y)


def moving_avg(x, w):
    w = int(w)
    if w <= 1:
        return np.array(x, dtype=np.float64)
    pl = w // 2
    pr = w - 1 - pl
    xp = np.concatenate([np.full(pl, x[0]), x, np.full(pr, x[-1])])
    c = np.concatenate([[0.0], np.cumsum(xp)])
    return (c[w:] - c[:-w]) / w


def tsec(n):
    return np.arange(n) / SR


# --------------------------------------------------------------------------- pitch
_NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6,
         "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}


def hz(name):
    pitch, octv = name[:-1], int(name[-1])
    midi = 12 * (octv + 1) + _NOTE[pitch]
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)


# --------------------------------------------------------------------------- instruments
def _burst(n, tau, seed_rng=None):
    """Tiny broadband transient."""
    r = seed_rng or RNG
    return r.standard_normal(n) * np.exp(-np.arange(n) / SR / tau)


def music_box(freq, dur=0.75):
    n = int(dur * SR)
    t = tsec(n)
    y = np.sin(TAU * freq * t) * np.exp(-t / 0.30)
    y += 0.38 * np.sin(TAU * freq * 2.0 * t) * np.exp(-t / 0.14)
    y += 0.20 * np.sin(TAU * freq * 3.0 * t) * np.exp(-t / 0.08)
    y += 0.12 * np.sin(TAU * freq * 5.42 * t) * np.exp(-t / 0.035)
    y += 0.06 * np.sin(TAU * freq * 8.10 * t) * np.exp(-t / 0.020)
    nb = min(n, int(0.003 * SR))
    y[:nb] += 0.25 * _burst(nb, 0.0008)
    y *= (1.0 - np.exp(-t / 0.0006))
    return norm(y)


def pizz_bass(freq, dur=0.45):
    n = int(dur * SR)
    t = tsec(n)
    y = np.sin(TAU * freq * t) * np.exp(-t / 0.16)
    y += 0.50 * np.sin(TAU * freq * 2 * t) * np.exp(-t / 0.07)
    y += 0.25 * np.sin(TAU * freq * 3 * t) * np.exp(-t / 0.04)
    y += 0.10 * np.sin(TAU * freq * 4 * t) * np.exp(-t / 0.025)
    y *= (1.0 - np.exp(-t / 0.003))
    return norm(y)


def pizz(freq, dur=0.32):
    n = int(dur * SR)
    t = tsec(n)
    y = np.zeros(n)
    kmax = int(min(7, max(2, 7000 // freq)))
    for k in range(1, kmax + 1):
        y += np.sin(TAU * freq * k * t) * np.exp(-t / (0.10 / k ** 0.7)) / k
    y *= (1.0 - np.exp(-t / 0.0015))
    return norm(y)


def sleigh_bell(dur=0.14):
    n = int(dur * SR)
    t = tsec(n)
    nz = norm(fft_filter(RNG.standard_normal(n), lo=3800, hi=12500, order=3))
    y = 0.55 * nz
    for i, f in enumerate([2950.0, 4180.0, 5630.0, 7340.0, 9050.0, 11400.0]):
        y += (0.50 / (1 + 0.35 * i)) * np.sin(TAU * f * t + RNG.uniform(0, TAU)) \
            * np.exp(-t / (0.050 / (1 + 0.25 * i)))
    y *= 1.0 + 0.35 * np.sin(TAU * 38.0 * t + 1.0)
    y *= np.exp(-t / 0.045) * (1.0 - np.exp(-t / 0.0008))
    return norm(y)


def xylo(freq, dur=0.32):
    n = int(dur * SR)
    t = tsec(n)
    y = np.sin(TAU * freq * t) * np.exp(-t / 0.055)
    y += 0.45 * np.sin(TAU * freq * 4.0 * t) * np.exp(-t / 0.018)
    y += 0.20 * np.sin(TAU * freq * 9.2 * t) * np.exp(-t / 0.008)
    nb = min(n, int(0.004 * SR))
    y[:nb] += 0.35 * _burst(nb, 0.001)
    return norm(y)


def glock(freq, dur=1.6, bright=1.0):
    n = int(dur * SR)
    t = tsec(n)
    y = np.sin(TAU * freq * t) * np.exp(-t / 0.55)
    y += 0.32 * bright * np.sin(TAU * freq * 2.76 * t) * np.exp(-t / 0.16)
    y += 0.14 * bright * np.sin(TAU * freq * 5.40 * t) * np.exp(-t / 0.07)
    y += 0.10 * bright * np.sin(TAU * freq * 8.93 * t) * np.exp(-t / 0.03)
    y *= (1.0 - np.exp(-t / 0.0012))
    return norm(y)


def harp(freq, dur=2.0):
    n = int(dur * SR)
    t = tsec(n)
    y = np.zeros(n)
    kmax = int(min(12, max(2, 8000 // freq)))
    for k in range(1, kmax + 1):
        amp = np.sin(np.pi * k / 7.5) / k ** 1.05
        y += amp * np.sin(TAU * freq * k * t) * np.exp(-t / (1.1 / (1 + 0.45 * (k - 1))))
    y *= (1.0 - np.exp(-t / 0.002))
    return norm(y)


def string_pad(freqs, dur, attack=0.5, release=0.7, detune=(-7.0, 0.0, 7.0),
               vib_hz=5.3, vib_depth=0.003, harm=8, rolloff=1.4, width=0.7):
    n = max(int(dur * SR), 64)
    t = tsec(n)
    out = np.zeros((n, 2))
    for f0 in freqs:
        for i, dc in enumerate(detune):
            vib = 1.0 + vib_depth * np.sin(TAU * vib_hz * t + RNG.uniform(0, TAU))
            f = f0 * 2.0 ** (dc / 1200.0) * vib
            ph = TAU * np.cumsum(f) / SR + RNG.uniform(0, TAU)
            v = np.zeros(n)
            kmax = int(min(harm, max(1, 9000.0 // f0)))
            for k in range(1, kmax + 1):
                v += np.sin(k * ph + RNG.uniform(0, TAU)) / (k ** rolloff)
            pn = ((i / (len(detune) - 1)) * 2 - 1) * width if len(detune) > 1 else 0.0
            l, r = pan_gains(pn)
            out[:, 0] += v * l
            out[:, 1] += v * r
    env = np.ones(n)
    a = min(int(attack * SR), n // 2)
    rl = min(int(release * SR), n - a)
    if a > 0:
        env[:a] = 0.5 - 0.5 * np.cos(np.pi * np.arange(a) / a)
    if rl > 0:
        env[n - rl:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(rl) / rl)
    out *= env[:, None]
    return norm(out)


def trem_strings(freq_pts, dur, trem_hz=13.0, harm=14, rolloff=1.2):
    """Tremolo strings with a stepped/gliding pitch line (freq_pts = [(t, hz), ...])."""
    n = int(dur * SR)
    t = tsec(n)
    ts = np.array([p[0] for p in freq_pts], dtype=np.float64)
    fs = np.array([p[1] for p in freq_pts], dtype=np.float64)
    f = np.exp(np.interp(t, ts, np.log(fs)))
    f *= 1.0 + 0.004 * np.sin(TAU * 5.6 * t)
    ph = TAU * np.cumsum(f) / SR
    v = np.zeros(n)
    kmax = int(min(harm, max(1, 6000.0 // fs[0])))
    for k in range(1, kmax + 1):
        v += np.sin(k * ph + RNG.uniform(0, TAU)) / (k ** rolloff)
    jit = np.interp(t, np.linspace(0, dur, 48), RNG.uniform(0.88, 1.12, 48))
    bow = 0.5 * (1.0 - np.cos(TAU * trem_hz * jit * t))
    v *= 0.30 + 0.70 * bow
    return norm(v)


def modal(freqs, amps, taus, dur, phase0=True):
    """Sum of exponentially decaying sine modes (metal / plastic resonances)."""
    n = int(dur * SR)
    t = tsec(n)
    y = np.zeros(n)
    for f, a, tau in zip(freqs, amps, taus):
        ph = 0.0 if phase0 else RNG.uniform(0, TAU)
        y += a * np.sin(TAU * f * t + ph) * np.exp(-t / max(tau, 1e-4))
    return y


# --------------------------------------------------------------------------- foley voices
def chain_tick():
    n = int(0.03 * SR)
    t = tsec(n)
    nz = norm(fft_filter(RNG.standard_normal(n), lo=2200, hi=7500, order=3))
    y = nz * np.exp(-t / 0.0035)
    k = int(0.007 * SR)
    y[k:] += 0.55 * (nz * np.exp(-t / 0.0030))[: n - k]
    return norm(y)


def chain_clunk(scale=1.0):
    """Dull metallic clunk used when the happy tune 'drops its chain'."""
    dur = 0.09
    y = modal([430.0 * scale, 690.0 * scale, 1180.0 * scale],
              [1.0, 0.60, 0.35], [0.020, 0.013, 0.008], dur)
    nb = int(0.002 * SR)
    y[:nb] += 0.7 * _burst(nb, 0.0006)
    return norm(y)


def bike_bell(dur=0.6):
    n = int(dur * SR)
    t = tsec(n)
    f0 = 2093.0
    y = modal([f0 * r for r in (1.0, 1.506, 2.14, 2.93, 3.87, 4.90)],
              [1.0, 0.60, 0.42, 0.28, 0.16, 0.08],
              [0.28, 0.20, 0.14, 0.09, 0.06, 0.04], dur)
    nb = min(n, int(0.004 * SR))
    y[:nb] += 0.5 * _burst(nb, 0.0012)
    return norm(y)


def slide_tone(f0, f1, dur, curve=0.8, vib=0.015, vib_hz=9.0, h2=0.22, h3=0.08,
               attack=0.015, release=0.06):
    n = int(dur * SR)
    t = tsec(n)
    f = f0 * (f1 / f0) ** ((t / dur) ** curve)
    f = f * (1.0 + vib * np.sin(TAU * vib_hz * t))
    ph = TAU * np.cumsum(f) / SR
    y = np.sin(ph) + h2 * np.sin(2 * ph) + h3 * np.sin(3 * ph)
    env = np.minimum(t / attack, 1.0) * np.minimum((dur - t) / release, 1.0)
    return norm(y * np.clip(env, 0.0, 1.0))


def boing(f_base=190.0, dur=0.5, wob=10.0, depth=0.5, tau=0.2, drop=0.12):
    n = int(dur * SR)
    t = tsec(n)
    f = f_base * (1.0 + depth * np.exp(-t / 0.16) * np.sin(TAU * wob * t)) * (1.0 - drop * t / dur)
    ph = TAU * np.cumsum(f) / SR
    y = np.zeros(n)
    for k in range(1, 8):
        y += np.sin(k * ph) / k ** 1.1
    y *= np.exp(-t / tau) * (1.0 - np.exp(-t / 0.002))
    return norm(y)


def gulp(dur=0.22):
    n = int(dur * SR)
    t = tsec(n)
    u = t / dur
    f = np.where(u < 0.45, 230.0 * (90.0 / 230.0) ** (u / 0.45),
                 90.0 * (300.0 / 90.0) ** ((u - 0.45) / 0.55))
    ph = TAU * np.cumsum(f) / SR
    y = np.sin(ph) + 0.30 * np.sin(2 * ph)
    env = np.sin(np.pi * np.clip(u, 0, 1)) ** 0.8
    return norm(y * env)


def string_gliss(f0=220.0, f1=659.0, dur=0.5):
    n = int(dur * SR)
    t = tsec(n)
    f = f0 * (f1 / f0) ** ((t / dur) ** 1.3) * (1.0 + 0.012 * np.sin(TAU * 6.5 * t))
    ph = TAU * np.cumsum(f) / SR
    y = np.zeros(n)
    for k in range(1, 11):
        y += np.sin(k * ph + RNG.uniform(0, TAU)) / k ** 1.05
    env = (t / dur) ** 1.2 * np.clip((dur - t) / 0.03, 0.0, 1.0)
    return norm(y * env)


def hydraulic_hum(dur, f0=50.0):
    n = int(dur * SR)
    t = tsec(n)
    v = np.zeros(n)
    for k, a in ((1, 1.0), (2, 0.60), (3, 0.35), (4, 0.20), (5, 0.12), (7, 0.06)):
        v += a * np.sin(TAU * f0 * k * t + RNG.uniform(0, TAU))
    v += 0.5 * np.sin(TAU * f0 * 1.012 * t)
    v *= 1.0 + 0.15 * np.sin(TAU * 0.63 * t) + 0.08 * np.sin(TAU * 1.7 * t + 1.0)
    return norm(v)


def pump_thump(dur=0.4, f=45.0):
    n = int(dur * SR)
    t = tsec(n)
    y = np.sin(TAU * f * t) * np.exp(-t / 0.12) * (1.0 - np.exp(-t / 0.006))
    return norm(y)


def tire_screech(dur=0.95):
    n = int(dur * SR)
    t = tsec(n)
    centers = np.array([900.0, 1300.0, 1800.0, 2400.0, 3200.0, 4200.0, 5500.0])
    fc = 3300.0 * (1500.0 / 3300.0) ** (t / dur)
    fc = fc * (1.0 + 0.07 * np.sin(TAU * 11.0 * t) + 0.03 * np.sin(TAU * 27.0 * t + 0.5))
    y = swept_noise(RNG.standard_normal(n), centers, fc, width=0.28, bw_oct=0.22)
    ph = TAU * np.cumsum(fc) / SR
    y = y + 0.55 * np.sin(ph) + 0.25 * np.sin(2 * ph)
    y *= 0.55 + 0.45 * np.sin(TAU * 41.0 * t + 0.3 * np.sin(TAU * 5.0 * t))
    env = np.minimum(t / 0.02, 1.0) * np.clip((dur - t) / 0.22, 0.0, 1.0) ** 1.5
    return norm(y * env)


def tremble_bells(dur=1.67):
    n = int(dur * SR)
    t = tsec(n)
    nz = norm(fft_filter(RNG.standard_normal(n), lo=3500, hi=12000, order=3))
    y = 0.60 * nz
    for f in (2950.0, 4180.0, 5630.0, 7340.0, 9050.0):
        y += 0.35 * np.sin(TAU * f * t + RNG.uniform(0, TAU))
    am = 0.35 + 0.65 * (0.5 * (1.0 - np.cos(TAU * 17.5 * t + 1.2 * np.sin(TAU * 3.1 * t))))
    return norm(y * am)


# --------------------------------------------------------------------------- PLAN C boom voices
# (movie-trailer rolling thunder + heavy industrial machinery — energy deliberately parked in
#  100-350 Hz / 350-2000 Hz / 2-6 kHz so laptop + phone speakers actually reproduce the boom)
def _stereo_band(n, lo, hi, order=3, rng=None):
    """Decorrelated L/R band-limited noise -> (n, 2)."""
    r = rng if rng is not None else BOOM_RNG
    nz = r.standard_normal((n, 2))
    return np.stack([fft_filter(nz[:, c], lo=lo, hi=hi, order=order) for c in range(2)], axis=1)


def brass_braaam(dur=2.9, freqs=(65.0, 130.0, 195.0, 260.0, 390.0, 520.0),
                 drive=3.0, sub_w=0.45):
    """Inception / Godzilla style distorted low-brass chord: '轰——BWAHHH——'.

    Saturated stack of 65/130/195/260/390/520 Hz + rich harmonics -> the perceived weight sits in
    100-350 Hz (chest) and 350-2000 Hz (brass body), never hidden below 90 Hz.
    """
    n = int(dur * SR)
    t = tsec(n)
    out = np.zeros((n, 2))
    glide = 1.0 + 0.085 * np.exp(-t / 0.055)                  # the 'BWA' scoop into the note
    for i, f0 in enumerate(freqs):
        w = (sub_w if f0 < 90.0 else 1.0) / (1.0 + 0.20 * i)
        if 90.0 <= f0 <= 300.0:
            w *= BOOM_BRAAM_MID          # chest band of the chord
        for c in range(2):
            det = 1.0 + (0.0030 if c == 0 else -0.0030) * (1.0 + 0.35 * i)
            ph = TAU * np.cumsum(f0 * det * glide) / SR + BOOM_RNG.uniform(0, TAU)
            v = np.zeros(n)
            kmax = int(min(16, max(3, 5200.0 // f0)))
            for k in range(1, kmax + 1):
                v += np.sin(k * ph + BOOM_RNG.uniform(0, TAU)) / (k ** 0.80)
            out[:, c] += w * v
    out = norm(out)
    out = np.tanh(drive * out) / np.tanh(drive)               # tube saturation -> dense 100-2000 Hz
    bright = np.stack([fft_filter(out[:, c], lo=900, hi=2600, order=2) for c in range(2)], axis=1)
    dark = np.stack([fft_filter(out[:, c], lo=90, hi=900, order=2) for c in range(2)], axis=1)
    mix = dark + (0.30 + 0.70 * np.exp(-t / 0.38))[:, None] * 0.95 * bright
    env = (1.0 - np.exp(-t / 0.004)) * (0.28 + 0.72 * np.exp(-t / BOOM_TAU_BRAAM))
    env *= np.clip((dur - t) / 0.30, 0.0, 1.0)
    swell = 1.0 + 0.12 * np.sin(TAU * 5.3 * t) + 0.06 * np.sin(TAU * 8.1 * t + 0.7)
    return norm(mix * (env * swell)[:, None])


def rolling_thunder(dur, waves, w_lo=1.0, w_mid=0.95, w_hi=0.55, corr=0.0):
    """Wide stereo rolling '隆——隆——隆' thunder body, 100-1200 Hz (audible on every speaker)."""
    n = int(dur * SR)
    t = tsec(n)
    b_lo = _stereo_band(n, 95.0, 250.0)
    b_mid = _stereo_band(n, 230.0, 700.0)
    b_hi = _stereo_band(n, 650.0, 1300.0)
    roll = 0.72 + 0.28 * np.sin(TAU * 7.5 * t + 0.3) + 0.18 * np.sin(TAU * 15.5 * t + 0.6)
    roll2 = 0.75 + 0.25 * np.sin(TAU * 4.6 * t + 1.1)
    out = (w_lo * norm(b_lo) * (waves * roll)[:, None]
           + w_mid * norm(b_mid) * (waves * roll2)[:, None]
           + w_hi * norm(b_hi) * (waves * np.exp(-t / 0.80) * roll)[:, None])
    if corr > 0.0:
        mid = out.mean(axis=1, keepdims=True) * np.sqrt(2.0)
        out = np.sqrt(corr) * mid + np.sqrt(1.0 - corr) * out
    return norm(out)


def heavy_machinery(dur):
    """千吨工厂铁闸 + 重金属齿轮/铁链低沉摩擦 + 液压油缸沉闷隆隆 (energy 100-2500 Hz)."""
    n = int(dur * SR)
    t = tsec(n)
    # 1) hydraulic cylinder drone: saturated 95-320 Hz rumble + motor harmonics
    cyl = norm(_stereo_band(n, 95.0, 320.0)) * (0.72 + 0.28 * np.sin(TAU * 4.2 * t))[:, None]
    f_m = 58.0 + 6.0 * np.sin(TAU * 0.7 * t)
    ph = TAU * np.cumsum(f_m) / SR
    motor_v = (0.30 * np.sin(ph) + 0.90 * np.sin(2 * ph) + 0.80 * np.sin(3 * ph)
               + 0.55 * np.sin(4 * ph) + 0.40 * np.sin(5 * ph) + 0.25 * np.sin(7 * ph))
    motor_v = np.tanh(1.6 * motor_v) * (0.80 + 0.20 * np.sin(TAU * 3.1 * t))
    # 2) giant gear teeth meshing: accelerating tooth-mesh pulse train (190-1400 Hz)
    rate = 7.0 + 6.0 * (t / max(dur, 1e-6))
    gph = np.cumsum(rate) / SR
    teeth = np.zeros(n)
    for k in range(1, 9):
        teeth += np.sin(TAU * k * gph + BOOM_RNG.uniform(0, TAU)) / (k ** 0.70)
    teeth = norm(fft_filter(teeth, lo=190, hi=1400, order=2))
    # 3) heavy chain / steel-on-steel grind (600-2800 Hz noise, AM'd)
    grind = norm(_stereo_band(n, 600.0, 2800.0, order=2))
    am = 0.45 + 0.55 * (0.5 * (1.0 - np.cos(TAU * (11.0 + 3.0 * np.sin(TAU * 0.9 * t)) * t)))
    grind = grind * (am ** 1.5)[:, None]
    env = np.clip(t / 0.30, 0.0, 1.0) * np.clip((dur - t) / 0.25, 0.0, 1.0)
    out = (0.85 * cyl + 0.55 * motor_v[:, None]
           + 0.60 * np.stack([teeth, np.roll(teeth, 211)], axis=1)
           + 0.45 * grind)
    return norm(out * env[:, None])


def darken_thunder_rumble(dur=4.967):
    """Act 2 node 1: f181 '轰——BWAHHH——隆隆隆' — distorted brass chord + wide rolling thunder.

    Wave 1 explodes right on f181 (lights die); wave 2 surges at f220-f265 (7.33-8.83 s) while the
    press ram drops into frame; everything is cut clean at f330 (11.00 s) for the dead-silent pause.
    """
    n = int(dur * SR)
    t = tsec(n)
    braam = brass_braaam(min(dur, 2.9))
    out = np.zeros((n, 2))
    out[:len(braam)] += BOOM_W_BRAAM * braam
    waves = (1.00 * np.exp(-t / BOOM_TAU_THUNDER) * (1.0 - np.exp(-t / 0.030))
             + 0.88 * np.exp(-((t - 2.05) / 0.55) ** 2)          # f220-f265 second surge
             + 0.42 * np.exp(-((t - 3.60) / 0.60) ** 2))
    waves *= np.clip((dur - t) / 0.10, 0.0, 1.0)                 # clean cut into f330
    out += BOOM_W_THUNDER * rolling_thunder(dur, waves, w_lo=BOOM_TH_LO, corr=BOOM_THUNDER_CORR)
    # deep gantry groan for weight (kept modest: it is the only <90 Hz ingredient here)
    fg = 62.0 - 14.0 * (t / max(dur, 1e-6))
    ph = TAU * np.cumsum(fg) / SR
    groan = np.tanh(2.2 * (0.5 * np.sin(ph) + 0.8 * np.sin(2.0 * ph) + 0.5 * np.sin(3.0 * ph)))
    out += BOOM_W_GROAN * (groan * waves)[:, None]
    out = norm(out)
    return norm(np.tanh(BOOM_SAT_DRIVE * out))


def press_descend_rumble(dur):
    """Heavy industrial hydraulic press lowering rumble ('嗡隆隆——') + ominous sub-brass drone."""
    n = int(dur * SR)
    t = tsec(n)
    nz = RNG.standard_normal((n, 2))
    # Stereo tectonic + mechanical rumble (rich 40-320 Hz so speakers really rumble!)
    rum_lo = np.stack([fft_filter(nz[:, c], lo=36, hi=140, order=3) for c in range(2)], axis=1)
    rum_mid = np.stack([fft_filter(nz[:, c], lo=130, hi=360, order=3) for c in range(2)], axis=1)
    surge = 0.70 + 0.30 * np.sin(TAU * 5.2 * t + 0.9 * np.sin(TAU * 1.6 * t))
    rum = (0.85 * norm(rum_lo) + 0.45 * norm(rum_mid)) * surge[:, None]
    # Heavy hydraulic cylinder pitch-sagging industrial brass/groan
    f = 74.0 - 22.0 * (t / max(dur, 1e-6)) ** 0.75
    ph = TAU * np.cumsum(f) / SR
    groan = (0.80 * np.sin(ph) + 0.55 * np.sin(2.0 * ph) + 0.35 * np.sin(3.0 * ph) + 0.18 * np.sin(4.0 * ph))
    groan = np.tanh(2.4 * groan)
    churn = 0.68 + 0.32 * np.sin(TAU * 10.5 * t)
    out = rum * 0.85 + (groan * churn * 0.48)[:, None]
    return norm(out)


def imax_shockwave(dur=2.75):
    """Uncompressed post-comp f350 '咣！！！轰隆隆隆——':

    * steel-on-oak CRACK transient (300-5000 Hz) + anvil ring + splintering wood,
    * saturated chest punch (100-350 Hz),
    * CONTROLLED 40-75 Hz dive (never allowed to eat the limiter headroom),
    * 2.5 s wide stereo rolling thunder aftershock (100-1200 Hz) + 2-8 kHz crackle shimmer.
    """
    n = int(dur * SR)
    t = tsec(n)
    # 1) chest punch: saturated 100-350 Hz hammer (laptop / phone speakers reproduce it!)
    f_p = 110.0 + 230.0 * np.exp(-t / 0.050)
    ph = TAU * np.cumsum(f_p) / SR
    punch = np.sin(ph) + 0.55 * np.sin(2 * ph) + 0.30 * np.sin(3 * ph)
    punch = np.tanh(SLAM_PUNCH_DRIVE * punch) * np.exp(-t / SLAM_TAU_PUNCH)
    # 2) controlled 40-75 Hz dive
    f_s = 44.0 + 24.0 * np.exp(-t / 0.060)
    sub = np.sin(TAU * np.cumsum(f_s) / SR) * np.exp(-t / SLAM_TAU_SUB) * (1.0 - np.exp(-t / 0.002))
    # 3) steel-on-oak CRACK: 300-5000 Hz transient burst + secondary splinter
    nb = int(0.14 * SR)
    tb = tsec(nb)
    crack = norm(fft_filter(BOOM_RNG.standard_normal(nb), lo=300, hi=5200, order=2))
    crack *= (np.exp(-tb / 0.020) + 0.40 * np.exp(-((tb - 0.060) / 0.022) ** 2))
    # 4) thick steel anvil resonance + oak workbench body
    metal = norm(modal([420.0, 610.0, 870.0, 1230.0, 1760.0, 2500.0, 3550.0, 4900.0],
                       [0.60, 0.80, 1.00, 0.92, 0.74, 0.55, 0.40, 0.26],
                       [0.34 * SLAM_TAU_K, 0.30 * SLAM_TAU_K, 0.26 * SLAM_TAU_K, 0.22 * SLAM_TAU_K,
                        0.18 * SLAM_TAU_K, 0.15 * SLAM_TAU_K, 0.12 * SLAM_TAU_K, 0.09 * SLAM_TAU_K], dur))
    wood = norm(fft_filter(BOOM_RNG.standard_normal(n), lo=320, hi=1700, order=2)) \
        * np.exp(-t / (0.11 * SLAM_TAU_K))
    mono = (SLAM_W_PUNCH * punch + SLAM_W_SUB * sub
            + SLAM_W_METAL * metal + SLAM_W_WOOD * wood)
    mono[:nb] += SLAM_W_CRACK * crack
    mono *= (1.0 - np.exp(-t / 0.0004))
    mono = norm(mono)

    # 5) 2.5 s rolling thunder aftershock ('隆——隆——隆') 100-1200 Hz + 2-8 kHz crackle shimmer
    #    the later swells are deliberately nearly as strong as the first blast: the 1-second-window
    #    RMS is what the laptop speakers reproduce, and spreading it over the swells keeps the
    #    transient peak (and therefore the AAC overshoot) low.
    waves = (1.00 * np.exp(-t / SLAM_TAU_THUNDER)
             + SLAM_WAVE2 * np.exp(-((t - 0.34) / 0.24) ** 2)
             + SLAM_WAVE3 * np.exp(-((t - 0.82) / 0.34) ** 2)
             + 0.34 * np.exp(-((t - 1.45) / 0.45) ** 2))
    waves *= (1.0 - np.exp(-t / 0.010)) * np.clip((dur - t) / 0.40, 0.0, 1.0)
    thunder = rolling_thunder(dur, waves, w_lo=SLAM_TH_LO, corr=SLAM_THUNDER_CORR)
    shim = _stereo_band(n, 2100.0, 7200.0, order=2)
    if SLAM_THUNDER_CORR > 0.0:
        sm = shim.mean(axis=1, keepdims=True) * np.sqrt(2.0)
        shim = np.sqrt(SLAM_THUNDER_CORR) * sm + np.sqrt(1.0 - SLAM_THUNDER_CORR) * shim
    shim = norm(shim)
    shim_env = (np.exp(-t / SLAM_TAU_SHIM) * (0.65 + 0.35 * np.sin(TAU * 13.0 * t))
                + 0.25 * np.exp(-((t - 0.34) / 0.20) ** 2))
    out = np.stack([mono + SLAM_W_THUNDER * thunder[:, 0] + SLAM_W_SHIM * shim[:, 0] * shim_env,
                    mono + SLAM_W_THUNDER * thunder[:, 1] + SLAM_W_SHIM * shim[:, 1] * shim_env], axis=1)
    # 6) metallic ring / shudder: pure 2-7 kHz modes (AAC-friendly, keeps the 1 s window bright)
    ring = np.zeros(n)
    for f_r, a_r, tau_r in ((2150.0, 1.00, 0.62), (2890.0, 0.85, 0.55), (3640.0, 0.75, 0.50),
                            (4780.0, 0.60, 0.42), (5930.0, 0.50, 0.36), (7050.0, 0.40, 0.30)):
        ring += a_r * np.sin(TAU * f_r * t + BOOM_RNG.uniform(0, TAU)) * np.exp(-t / tau_r)
    ring *= (0.70 + 0.30 * np.sin(TAU * 11.0 * t + 0.6))
    ring = norm(ring)
    out += SLAM_W_RING * ring[:, None]
    out = norm(out)
    # final saturation: the only way to get a cinema-loud RMS under a fixed peak ceiling
    return norm(np.tanh(SLAM_SAT_DRIVE * out))


def whoosh_down(dur=0.27):
    """Air-tearing plunge 'WHOOOOSH!': accelerating band sweep with a ripping 1-5 kHz edge."""
    n = int(dur * SR)
    t = tsec(n)
    centers = np.array([180.0, 340.0, 620.0, 1150.0, 2100.0, 3600.0, 5200.0])
    fc = 4200.0 * (320.0 / 4200.0) ** ((t / dur) ** 1.4)
    y = swept_noise(RNG.standard_normal(n), centers, fc, width=0.62, bw_oct=0.65)
    rip = norm(fft_filter(BOOM_RNG.standard_normal(n), lo=1200, hi=5200, order=2))
    rip *= 0.55 + 0.45 * np.sin(TAU * 46.0 * t + 0.4 * np.sin(TAU * 7.0 * t))
    env = (t / dur) ** 1.9 * np.clip((dur - t) / 0.006, 0.0, 1.0)
    f = 620.0 * (105.0 / 620.0) ** ((t / dur) ** 1.2)
    ph = TAU * np.cumsum(f) / SR
    tone = np.sin(ph) + 0.45 * np.sin(2 * ph) + 0.22 * np.sin(3 * ph)
    return norm((y + 0.40 * rip + 0.50 * tone) * env)


def thud(dur=2.2):
    """f350 compressed aux layer: oak-table body + steel ring + mid rumble (NO sub — the
    controlled 40-75 Hz dive lives in imax_shockwave, injected post-compressor)."""
    n = int(dur * SR)
    t = tsec(n)
    f = 125.0 + 190.0 * np.exp(-t / 0.030)
    body = np.tanh(2.0 * np.sin(TAU * np.cumsum(f) / SR)) * np.exp(-t / 0.22)
    metal = norm(modal([210.0, 340.0, 520.0, 790.0, 1150.0, 1700.0],
                       [1.0, 0.85, 0.65, 0.45, 0.30, 0.18],
                       [0.30, 0.24, 0.18, 0.12, 0.08, 0.05], dur))
    nb = int(0.045 * SR)
    click = norm(fft_filter(RNG.standard_normal(nb), lo=350, hi=4200, order=2)) * np.exp(-tsec(nb) / 0.013)
    mono = 0.85 * body + 0.65 * metal
    mono[:nb] += 0.80 * click
    mono *= (1.0 - np.exp(-t / 0.0006))
    mono = norm(mono)
    rum = norm(_stereo_band(n, 120.0, 340.0, rng=RNG))
    roll_mod = 0.72 + 0.28 * np.sin(TAU * 9.5 * t) + 0.18 * np.sin(TAU * 17.0 * t + 0.9)
    rum_env = (1.0 - np.exp(-t / 0.012)) * np.exp(-t / 0.70) * roll_mod
    out = np.stack([mono + 0.55 * rum[:, 0] * rum_env,
                    mono + 0.55 * rum[:, 1] * rum_env], axis=1)
    return norm(out)


def smd_click(seed):
    r = np.random.default_rng(seed)
    n = int(0.05 * SR)
    t = tsec(n)
    f1 = r.uniform(2200, 5200)
    f2 = f1 * r.uniform(1.4, 1.9)
    y = np.sin(TAU * f1 * t) * np.exp(-t / 0.011)
    y += 0.6 * np.sin(TAU * f2 * t) * np.exp(-t / 0.007)
    y += 0.5 * np.sin(TAU * r.uniform(700, 1100) * t) * np.exp(-t / 0.006)
    nb = int(0.0015 * SR)
    y[:nb] += 0.8 * r.standard_normal(nb) * np.exp(-np.arange(nb) / SR / 0.0004)
    return norm(y)


def spark_crackle(dur, seed=7):
    r = np.random.default_rng(seed)
    n = int(dur * SR)
    y = np.zeros(n)
    tc = 0.0
    while tc < dur - 0.01:
        dens = 70.0 * np.exp(-tc / 0.5) + 12.0
        tc += r.exponential(1.0 / dens)
        i = int(tc * SR)
        if i >= n - 400:
            break
        ln = int(r.uniform(0.0004, 0.0022) * SR)
        burst = r.standard_normal(ln) * np.exp(-np.arange(ln) / (ln * 0.35))
        amp = r.uniform(0.25, 1.0) ** 2 * (0.5 + 0.5 * np.exp(-tc / 0.6))
        y[i:i + ln] += amp * burst
    return norm(fft_filter(y, lo=1500, order=2))


def spark_zap(dur=0.16):
    n = int(dur * SR)
    t = tsec(n)
    f = 2600.0 * (240.0 / 2600.0) ** (t / dur)
    ph = TAU * np.cumsum(f) / SR
    saw = np.zeros(n)
    for k in range(1, 9):
        saw += np.sin(k * ph) / k
    y = norm(saw * np.exp(-t / 0.05))
    nz = norm(fft_filter(RNG.standard_normal(n), lo=1500, order=2) * np.exp(-t / 0.03))
    return norm(y + 0.8 * nz)


def smoke_hiss(dur):
    n = int(dur * SR)
    t = tsec(n)
    nz = RNG.standard_normal((n, 2))
    out = np.stack([fft_filter(nz[:, c], lo=4200, order=2) for c in range(2)], axis=1)
    env = np.clip(t / 0.35, 0, 1) * np.clip((dur - t) / 1.3, 0, 1)
    return norm(out * env[:, None])


def low_rumble(dur):
    """Rolling aftershock '隆隆隆' shudder across the oak workbench (100-600 Hz: audible, no sub)."""
    n = int(dur * SR)
    t = tsec(n)
    nz = RNG.standard_normal((n, 2))
    lo = np.stack([fft_filter(nz[:, c], lo=95, hi=300, order=3) for c in range(2)], axis=1)
    mid = np.stack([fft_filter(nz[:, c], lo=250, hi=620, order=3) for c in range(2)], axis=1)
    roll = 0.72 + 0.28 * np.sin(TAU * 7.5 * t + 0.4 * np.sin(TAU * 2.1 * t))
    env = np.exp(-t / 1.15) * (1.0 - np.exp(-t / 0.04)) * roll
    out = norm(lo) * env[:, None] + 0.55 * norm(mid) * (np.exp(-t / 0.75) * (1.0 - np.exp(-t / 0.04)))[:, None]
    return norm(out)


def swell(dur=0.5):
    n = int(dur * SR)
    t = tsec(n)
    nz = fft_filter(RNG.standard_normal(n), lo=900, hi=5000, order=2)
    env = (t / dur) ** 2.5 * np.clip((dur - t) / 0.006, 0, 1)
    return norm(nz * env)


def psssht(dur=1.32):
    """Pressurised air release with a downward filter sweep."""
    n = int(dur * SR)
    t = tsec(n)
    centers = np.array([700.0, 1200.0, 2000.0, 3300.0, 5200.0, 8000.0, 11500.0, 15000.0])
    fc = 3200.0 + 6800.0 * np.exp(-t / 0.60)
    y = swept_noise(RNG.standard_normal(n), centers, fc, width=0.5, bw_oct=0.55)
    body = norm(fft_filter(RNG.standard_normal(n), lo=180, hi=900, order=2))
    y = y + 0.22 * body
    y *= 1.0 + 0.10 * np.sin(TAU * 47.0 * t) + 0.06 * np.sin(TAU * 113.0 * t + 1.1)
    nb = int(0.02 * SR)
    y[:nb] += 0.9 * _burst(nb, 0.004)
    env = (1.0 - np.exp(-t / 0.006)) * (0.35 + 0.65 * np.exp(-t / 0.75))
    env *= np.clip((dur - t) / 0.25, 0.0, 1.0)
    return norm(y * env)


def motor(dur=2.15):
    n = int(dur * SR)
    t = tsec(n)
    f = 62.0 + (118.0 - 62.0) * (t / dur) ** 0.8
    ph = TAU * np.cumsum(f) / SR
    y = np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.3 * np.sin(3 * ph) + 0.15 * np.sin(5 * ph)
    y *= 1.0 + 0.25 * np.sin(TAU * 31.0 * t)
    env = np.clip(t / 0.15, 0, 1) * np.clip((dur - t) / 0.5, 0, 1)
    return norm(y * env)


def slide_whistle(dur=0.85):
    n = int(dur * SR)
    t = tsec(n)
    t_up, t_hold = 0.30, 0.40
    f = np.empty(n)
    m1 = t < t_up
    m2 = (t >= t_up) & (t < t_hold)
    m3 = t >= t_hold
    f[m1] = 700.0 * (1900.0 / 700.0) ** (t[m1] / t_up)
    f[m2] = 1900.0
    f[m3] = 1900.0 * (480.0 / 1900.0) ** ((t[m3] - t_hold) / (dur - t_hold))
    f = f * (1.0 + 0.022 * np.sin(TAU * 7.5 * t))
    ph = TAU * np.cumsum(f) / SR
    y = np.sin(ph) + 0.20 * np.sin(2 * ph) + 0.07 * np.sin(3 * ph)
    breath = norm(fft_filter(RNG.standard_normal(n), lo=900, hi=6500, order=2))
    y = y + 0.10 * breath
    env = np.clip(t / 0.03, 0, 1) * np.clip((dur - t) / 0.08, 0, 1)
    return norm(y * env)


def usbc_click():
    """Crisp, realistic USB-C plug-in: click + shell resonance + tiny second snap."""
    dur = 0.10
    n = int(dur * SR)
    t = tsec(n)
    y = modal([2900.0, 4700.0, 7100.0, 1300.0], [1.0, 0.70, 0.50, 0.60],
              [0.006, 0.004, 0.003, 0.009], dur)
    y += modal([320.0, 180.0], [0.50, 0.40], [0.012, 0.016], dur)
    nb = int(0.0012 * SR)
    y[:nb] += 1.2 * norm(fft_filter(RNG.standard_normal(nb + 64), lo=1000, order=2))[64:][:nb] \
        * np.exp(-np.arange(nb) / SR / 0.0004)
    k = int(0.016 * SR)
    snap = modal([3400.0, 5500.0, 2100.0], [1.0, 0.6, 0.5], [0.004, 0.003, 0.006], dur - 0.016)
    y[k:] += 0.45 * snap
    return norm(y)


def cap_clink():
    """Matte-black LDR cap seating: light metallic CLINK."""
    dur = 0.40
    n = int(dur * SR)
    t = tsec(n)
    y = modal([3300.0, 5200.0, 7900.0, 11200.0, 1800.0], [1.0, 0.70, 0.50, 0.30, 0.45],
              [0.045, 0.035, 0.025, 0.015, 0.030], dur)
    y += modal([520.0, 240.0], [0.50, 0.35], [0.010, 0.014], dur)
    nb = int(0.0015 * SR)
    y[:nb] += 0.9 * _burst(nb, 0.0005)
    return norm(y)


def magic_ding():
    """Harp arpeggio + crystalline glockenspiel + sparkle shimmer (stereo)."""
    dur = 3.0
    n = int(dur * SR)
    out = np.zeros((n, 2))
    arp = ["C4", "E4", "G4", "C5", "E5", "G5", "C6", "E6", "G6"]
    for i, nm in enumerate(arp):
        g = harp(hz(nm), dur=2.2) * (0.55 + 0.06 * i)
        add_local(out, g, int(i * 0.026 * SR), 1.0, pan=-0.5 + i * 0.125)
    for nm, p, a in (("C6", -0.2, 1.0), ("E6", 0.2, 0.8), ("G6", -0.35, 0.75), ("C7", 0.35, 0.7)):
        add_local(out, glock(hz(nm), dur=2.6), 0, a, pan=p)
    r = np.random.default_rng(99)
    for _ in range(16):
        f = r.uniform(3200, 9800)
        d = int(r.uniform(0.0, 0.42) * SR)
        m = int(0.35 * SR)
        tt = tsec(m)
        sp = np.sin(TAU * f * tt) * np.exp(-tt / 0.07) * (1.0 - np.exp(-tt / 0.002))
        add_local(out, sp, d, r.uniform(0.10, 0.28), pan=r.uniform(-0.8, 0.8))
    return norm(out)


def add_local(buf, sig, start, gain, pan=0.0):
    l, r = pan_gains(pan)
    st = np.stack([sig * l, sig * r], axis=1) * gain
    end = min(len(buf), start + len(st))
    if end > start:
        buf[start:end] += st[: end - start]


# --------------------------------------------------------------------------- score data
ACT1_MELODY = [
    (0, "E5", 1), (1, "E5", 1), (2, "E5", 2), (4, "E5", 1), (5, "E5", 1), (6, "E5", 2),
    (8, "E5", 1), (9, "G5", 1), (10, "C6", 2), (12, "D5", 2), (14, "E5", 2),
    (16, "F5", 1), (17, "F5", 1), (18, "F5", 2), (20, "F5", 1), (21, "F5", 1), (22, "E5", 1),
    (23, "E5", 1), (24, "E5", 1), (25, "E5", 1), (26, "E5", 2), (28, "D5", 1), (29, "D5", 1),
    (30, "E5", 1), (31, "E5", 1),
    (32, "D5", 2), (34, "G5", 4), (38, "E5", 1), (39, "E5", 1), (40, "E5", 2), (42, "E5", 1),
    (43, "E5", 1), (44, "E5", 2), (46, "G5", 1), (47, "C6", 1),
    (48, "D5", 2), (50, "E5", 2), (52, "F5", 1), (53, "F5", 1), (54, "F5", 2), (56, "F5", 1),
    (57, "F5", 1), (58, "E5", 2), (60, "E5", 1), (61, "E5", 1), (62, "E5", 2),
]
ACT1_BASS = [(0, "C2"), (4, "G2"), (8, "C2"), (12, "G2"), (16, "F2"), (20, "C3"), (24, "F2"),
             (28, "G2"), (32, "G2"), (36, "D3"), (40, "G2"), (44, "D3"), (48, "C2"), (52, "G2"),
             (56, "C2"), (60, "G2")]
ACT1_CHORD = {0: "C", 4: "C", 8: "C", 12: "C", 16: "F", 20: "F", 24: "C", 28: "G",
              32: "G", 36: "G", 40: "C", 44: "C", 48: "C", 52: "C", 56: "C", 60: "C"}
CHORDS = {"C": ("E4", "G4", "C5"), "F": ("F4", "A4", "C5"), "G": ("D4", "G4", "B4"),
          "D": ("F4", "A4", "D5"), "A": ("E4", "A4", "C5")}

XYLO = [
    (0, "C5", 1), (1, "E5", 1), (2, "G5", 1), (3, "E5", 1), (4, "A5", 1), (5, "G5", 1),
    (6, "E5", 1), (7, "C5", 1), (8, "D5", 1), (9, "F5", 1), (10, "A5", 1), (11, "F5", 1),
    (12, "G5", 1), (13, "E5", 1), (14, "C5", 2),
    (16, "E5", 1), (17, "G5", 1), (18, "C6", 1), (19, "G5", 1), (20, "A5", 1), (21, "C6", 1),
    (22, "E6", 2), (24, "D6", 1), (25, "B5", 1), (26, "G5", 1), (27, "E5", 1), (28, "C5", 2),
    (30, "G4", 2),
]
XYLO_BASS = [(0, "C2"), (4, "G2"), (8, "D2"), (12, "G2"), (16, "C2"), (20, "A2"), (24, "G2"),
             (28, "C2")]
XYLO_CHORD = {0: "C", 4: "C", 8: "D", 12: "G", 16: "C", 20: "A", 24: "G", 28: "C"}

FINALE = [
    (0, "E5", 1), (1, "E5", 1), (2, "E5", 2), (4, "E5", 1), (5, "E5", 1), (6, "E5", 2),
    (8, "E5", 1), (9, "G5", 1), (10, "C6", 2), (12, "D5", 2), (14, "E5", 2),
    (16, "F5", 1), (17, "F5", 1), (18, "F5", 2), (20, "F5", 1), (21, "F5", 1), (22, "E5", 2),
    (24, "E5", 1), (25, "E5", 1), (26, "E5", 2), (28, "D5", 1), (29, "D5", 1),
    (30, "E5", 1), (31, "D5", 1), (32, "C6", 4),
]
FINALE_BASS = [(0, "C2"), (4, "G2"), (8, "C2"), (12, "G2"), (16, "F2"), (20, "C3"), (24, "F2"),
               (28, "G2"), (32, "C2")]

# Mix balance: the entrance tune stays light, the finale is the loudest musical moment.
ACT1_MUSIC_GAIN = 2.20
FINALE_GAIN = 2.30


# --------------------------------------------------------------------------- acts
def tape_stop(x, t_start=5.45, t_stop=6.30):
    """The happy tune 'drops its chain': read speed ramps 1 -> 0 (pitch + tempo sag)."""
    s0, s1 = t2s(t_start), t2s(t_stop)
    m = min(len(x), s1 + 2400)
    seg = x[:m].copy()
    idx = np.arange(m, dtype=np.float64)
    u = np.clip((idx - s0) / float(s1 - s0), 0.0, 1.0)
    pos = np.where(idx >= s0, s0 + (s1 - s0) * (u - 0.5 * u * u), idx)
    speed = np.where(idx >= s0, 1.0 - u, 1.0)
    y = np.zeros_like(seg)
    for c in range(2):
        y[:, c] = np.interp(pos, idx, seg[:, c])
    y *= (np.maximum(speed, 0.0) ** 0.55)[:, None]
    k = int(0.02 * SR)
    y[s1 - k:s1] *= np.linspace(1.0, 0.0, k)[:, None]
    y[s1:] = 0.0
    out = x.copy()
    out[:m] = y
    return out


def build_act1(M):
    """Act 1 (f1-f180): smug entrance — music box, pizz bass, sleigh bells + bike foley."""
    step, t0 = 0.1, 0.05
    A = M["act1"]
    G = ACT1_MUSIC_GAIN
    for st, nm, ln in ACT1_MELODY:
        t = t0 + st * step
        f = hz(nm)
        add(A, music_box(f, dur=0.35 + 0.35 * ln), t2s(t), gain=0.20 * G, pan=-0.25)
        add(A, music_box(f * 2.0, dur=0.22 + 0.20 * ln), t2s(t), gain=0.085 * G, pan=0.30)
    for st, nm in ACT1_BASS:
        add(A, pizz_bass(hz(nm)), t2s(t0 + st * step), gain=0.24 * G, pan=0.0)
    for beat, ch in ACT1_CHORD.items():
        for i, nm in enumerate(CHORDS[ch]):
            add(A, pizz(hz(nm)), t2s(t0 + (beat + 2) * step), gain=0.055 * G, pan=0.35 - 0.35 * i)
    for st in range(0, 64):
        if st < 32 and st % 2:
            continue                      # 8th-note jingle in bars 1-2, 16ths later
        vel = 1.0 if (st % 4 == 0) else (0.62 if st % 2 == 0 else 0.42)
        add(A, sleigh_bell(), t2s(t0 + st * step), gain=0.075 * G * vel, pan=0.45)

    # ---- foley: bicycle chain ticking (rides in from the left), bell, wheelie, land, wink
    def ride_pan(t):
        return float(np.clip(-0.60 * (1.0 - t / 5.2), -0.6, 0.0))

    tt = 0.12
    while tt < 5.55:                                     # freewheel ticking on the beat
        add(M["foley"], chain_tick(), t2s(tt), gain=0.040, pan=ride_pan(tt))
        tt += 0.1
    tt = 5.62                                            # chain bogs down as the tune sags
    for k, g in enumerate((0.13, 0.17, 0.22, 0.28)):
        add(M["foley"], chain_tick(), t2s(tt), gain=0.050 + 0.008 * k, pan=ride_pan(tt))
        tt += g
    for tb in (1.30, 2.90):                              # DING-DING!
        for j, dt in enumerate((0.0, 0.115)):
            add(M["foley"], bike_bell(), t2s(tb + dt), gain=0.24 * (1.0 if j == 0 else 0.85),
                pan=ride_pan(tb))
    add(M["foley"], slide_tone(520.0, 1650.0, 0.34, curve=0.8), f2s(BEATS["wheelie_peak"]),
        gain=0.16, pan=-0.10)
    add(M["foley"], boing(210.0, 0.42, wob=11.0, depth=0.45, tau=0.14), f2s(BEATS["wheelie_land"]),
        gain=0.17, pan=0.0)
    add(M["foley"], pump_thump(0.3, 85.0), f2s(BEATS["wheelie_land"]), gain=0.16, pan=0.0)
    add(M["foley"], glock(hz("E6"), dur=0.6, bright=0.6), f2s(BEATS["smug_grin"]), gain=0.15, pan=-0.2)
    add(M["foley"], glock(hz("G6"), dur=0.8, bright=0.6), f2s(BEATS["smug_grin"]) + t2s(0.075),
        gain=0.17, pan=0.2)
    for k, dt in enumerate((0.0, 0.13, 0.28, 0.46)):     # "dropped chain" clunks, sagging
        add(M["foley"], chain_clunk(1.0 - 0.13 * k), t2s(5.47 + dt), gain=0.15 - 0.02 * k, pan=0.05)


def build_act2(M):
    """Act 2 (f181-f330): the tune dies, hydraulic dread, SCREECH, look up, GULP, tremble."""
    s_in = f2s(BEATS["shadow_enter"])            # f181
    s_end = t2s(11.0)                            # f330 -> comedic pause starts
    dur = (s_end - s_in) / SR

    # low industrial hydraulic hum + heavy descending '嗡隆隆' rumble as the press lowers (f220..f330)
    hum = hydraulic_hum(dur)
    n = len(hum)
    t = tsec(n)
    tail = np.clip((dur - t) / 0.02, 0.0, 1.0)  # clean stop into the pause
    env = np.clip(t / 1.5, 0, 1) ** 1.3 * (0.55 + 0.45 * (t / dur)) * tail
    add(M["amb"], hum * env, s_in, gain=0.34, pan=0.0)
    s_desc = f2s(220)
    d_desc = (s_end - s_desc) / SR
    desc = press_descend_rumble(d_desc)
    td = tsec(len(desc))
    env_d = np.clip(td / 0.30, 0, 1) * (0.60 + 0.40 * (td / max(d_desc, 1e-6))) * np.clip((d_desc - td) / 0.025, 0, 1)
    add(M["amb"], desc * env_d[:, None], s_desc, gain=0.68, pan=0.0)
    for k in range(7):                                        # pump strokes
        tp = 6.15 + 0.72 * k
        if tp < 10.95:
            add(M["amb"], pump_thump(), t2s(tp), gain=0.22, pan=0.0)

    # suspense cello tremolo, creeping up a chromatic staircase
    pts = [(0.0, hz("C2")), (0.9, hz("C2")), (1.2, hz("C#2")), (1.8, hz("C#2")),
           (2.1, hz("D2")), (2.7, hz("D2")), (3.0, hz("D#2")), (3.6, hz("D#2")),
           (3.8, hz("E2")), (4.2, hz("E2")), (4.3, hz("F2")), (4.5, hz("F#2")),
           (4.65, hz("G2")), (dur, hz("G2"))]
    cello = trem_strings(pts, dur, trem_hz=13.0)
    envc = np.clip((t - 0.25) / 1.2, 0, 1) * (0.12 + 0.88 * (t / dur) ** 1.6) * tail
    add(M["music"], cello * envc, s_in, gain=0.30, pan=-0.15)
    pts2 = [(p[0], p[1] * 2.0) for p in pts]
    viola = trem_strings(pts2, dur, trem_hz=14.5)
    envv = np.clip((t - 1.9) / 1.0, 0, 1) * (0.10 + 0.90 * (t / dur) ** 2.0) * tail
    add(M["music"], viola * envv, s_in, gain=0.16, pan=0.25)

    # f205 SCREEECH!
    add(M["foley"], tire_screech(0.95), f2s(BEATS["brake_screech"]), gain=0.30, pan=0.12)

    # f250-f265 comedic look-up gliss, then f265 GULP / BOING
    s_lu = f2s(BEATS["look_up_peak"]) - f2s(5)               # f250
    add(M["foley"], string_gliss(220.0, 659.0, 0.52), s_lu, gain=0.22, pan=-0.15)
    s_g = f2s(BEATS["press_visible"]) + f2s(5)               # f265
    add(M["foley"], gulp(0.22), s_g, gain=0.26, pan=0.0)
    add(M["foley"], boing(165.0, 0.55, wob=11.0, depth=0.55, tau=0.20), s_g + t2s(0.10),
        gain=0.22, pan=0.05)

    # f280-f330 trembling bells
    s_tr = f2s(280)
    d_tr = (s_end - s_tr) / SR
    tb = tremble_bells(d_tr)
    n = len(tb)
    t = tsec(n)
    peak_t = (f2s(BEATS["tremble_peak"]) - s_tr) / SR
    envt = 0.25 + 0.75 * np.exp(-((t - peak_t) / 0.55) ** 2)
    envt *= np.clip(t / 0.05, 0, 1) * np.clip((d_tr - t) / 0.02, 0, 1)
    pan = 0.22 * np.sin(TAU * 8.5 * t)
    add(M["foley"], tb * envt, s_tr, gain=0.28, pan=pan)


def build_act3(M):
    """Act 3 (f331-f450): 0.4 s comedic pause, whoosh, f350 THUD, SMD bounce, sparks, smoke."""
    # f343-f349 heavy plunging whoosh
    s_w = f2s(343)
    s_t = f2s(BEATS["press_slam_impact"])                    # f350
    add(M["foley"], whoosh_down((s_t - s_w) / SR), s_w, gain=WHOOSH_GAIN, pan=0.0)

    # f350 '咣！！！轰隆隆隆' (the real slam is injected post-compressor in synth(); this is the aux layer)
    add(M["foley"], thud(2.2), s_t, gain=THUD_AUX_GAIN, pan=0.0)

    # f351-f385 SMD resistors / solder beads bouncing (accelerating bounces)
    gaps = [0.26, 0.19, 0.135, 0.097, 0.070, 0.050, 0.036, 0.026, 0.019, 0.014, 0.010]
    tb = f2s(BEATS["pcb_swap_frame"]) + t2s(0.045)           # ~f351
    for k, g in enumerate(gaps):
        add(M["foley"], smd_click(1000 + k), tb, gain=0.16 * (0.86 ** k),
            pan=float(RNG.uniform(-0.7, 0.7)))
        tb += t2s(g)
    # electric sparks: ZAP + crackle
    add(M["foley"], spark_zap(0.16), f2s(BEATS["pcb_swap_frame"]) + t2s(0.02), gain=0.26, pan=0.35)
    add(M["foley"], spark_crackle(1.15), f2s(BEATS["pcb_swap_frame"]), gain=0.22, pan=-0.10)
    # soft rosin smoke hiss
    add(M["amb"], smoke_hiss(2.8), t2s(11.85), gain=0.035, pan=0.0)
    # heavy decaying rolling '隆隆隆' aftershock + cooling metal ticks
    add(M["amb"], low_rumble(3.0), t2s(11.75), gain=0.46, pan=0.0)
    for tk in (13.20, 13.62, 14.08, 14.47):
        add(M["foley"], smd_click(int(tk * 100)), t2s(tk), gain=0.060, pan=float(RNG.uniform(-0.5, 0.5)))
    # uneasy low strings holding its breath, then a reverse swell into the reveal
    pad = string_pad([hz("C2"), hz("G2"), hz("C3")], 1.95, attack=0.5, release=0.5,
                     harm=6, rolloff=1.6, width=0.5)
    add(M["music"], pad, t2s(12.95), gain=0.12, pan=0.0)
    add(M["amb"], swell(0.46), t2s(14.52), gain=0.055, pan=0.0)


def build_act4(M):
    """Act 4 (f451-f660): PSSSSSHT, motor lift, slide whistle, xylophone/pizz comedy cue."""
    s_p = f2s(BEATS["press_lift_start"])                     # f451
    s_x = f2s(BEATS["press_exit_top"])                       # f515
    add(M["foley"], psssht(1.32), s_p, gain=0.58, pan=0.0)
    add(M["amb"], motor((s_x - s_p) / SR), s_p, gain=0.085, pan=0.0)

    # f500-f525 classic cartoon slide whistle
    add(M["foley"], slide_whistle(0.85), f2s(500), gain=0.38, pan=0.10)

    # f526-f660 playful xylophone + pizz "crime scene" comedy cue
    step, t0 = 0.125, 17.50
    for st, nm, ln in XYLO:
        add(M["music"], xylo(hz(nm)), t2s(t0 + st * step), gain=0.42, pan=0.20)
        add(M["music"], xylo(hz(nm) * 2.0, dur=0.2), t2s(t0 + st * step), gain=0.108, pan=-0.25)
    for st, nm in XYLO_BASS:
        add(M["music"], pizz_bass(hz(nm)), t2s(t0 + st * step), gain=0.43, pan=0.0)
    for beat, ch in XYLO_CHORD.items():
        for i, nm in enumerate(CHORDS[ch]):
            add(M["music"], pizz(hz(nm)), t2s(t0 + (beat + 2) * step), gain=0.097,
                pan=0.35 - 0.35 * i)
    # reveal macro peak (f540): little glock sparkle
    for i, nm in enumerate(("G5", "C6", "E6", "G6")):
        add(M["foley"], glock(hz(nm), dur=0.9, bright=0.7), f2s(BEATS["reveal_macro_peak"]) + i * t2s(0.05),
            gain=0.21, pan=-0.3 + 0.2 * i)
    # ritardando tail into Act 5
    add(M["music"], xylo(hz("C5")), t2s(21.55), gain=0.33, pan=0.20)
    add(M["music"], xylo(hz("G4")), t2s(21.80), gain=0.28, pan=0.20)
    add(M["music"], pizz_bass(hz("C2")), t2s(21.55), gain=0.38, pan=0.0)


def build_act5(M):
    """Act 5 (f661-f900): warm night pad, wind chimes, CLICK, CLINK, DING, finale."""
    # warm Christmas-night string pad (starts exactly on f661)
    t_pad = f2s(BEATS["night_shift_start"]) / SR             # 22.033 s
    pads = [
        (t_pad, t_pad + 1.42, ("C3", "G3", "D4", "E4", "G4"), 0.9, 0.6, 0.220),
        (23.30, 24.65, ("A2", "E3", "G3", "C4", "E4"), 0.5, 0.6, 0.220),
        (24.50, 25.55, ("F3", "A3", "C4", "E4"), 0.45, 0.5, 0.200),
        (25.40, 26.15, ("G3", "C4", "D4", "F4"), 0.35, 0.35, 0.200),
        (26.00, 30.00, ("C3", "G3", "C4", "E4", "G4", "C5", "D5"), 0.25, 1.3, 0.230 * FINALE_GAIN),
    ]
    for ts, te, notes, att, rel, g in pads:
        p = string_pad([hz(x) for x in notes], te - ts, attack=att, release=rel,
                       harm=8, rolloff=1.45, width=0.75)
        add(M["music"], p, t2s(ts), gain=g, pan=0.0)

    # twinkling wind chimes
    r = np.random.default_rng(42)
    chime_notes = ["E6", "G6", "C7", "D6", "A6", "G6", "E7", "C7", "G6", "D7"]
    tc = 22.25
    for nm in chime_notes:
        if tc > 24.30:
            break
        add(M["foley"], glock(hz(nm), dur=1.2, bright=0.5), t2s(tc), gain=float(r.uniform(0.095, 0.155)),
            pan=float(r.uniform(-0.7, 0.7)))
        tc += float(r.uniform(0.14, 0.36))

    # USB-C slides in (f690-f735) — faint friction, then the CLICK
    s_c = f2s(BEATS["usbc_click"])                          # f735
    d_fr = (s_c - f2s(BEATS["usbc_slide_start"])) / SR
    nf = int(d_fr * SR)
    tf = tsec(nf)
    fr = norm(fft_filter(RNG.standard_normal(nf), lo=2500, hi=9000, order=2))
    fr *= np.clip(tf / 0.3, 0, 1) * np.clip((d_fr - tf) / 0.02, 0, 1) * (0.6 + 0.4 * (tf / d_fr))
    add(M["amb"], fr, f2s(BEATS["usbc_slide_start"]), gain=0.035, pan=-0.30)
    add(M["foley"], usbc_click(), s_c, gain=1.10, pan=-0.30)

    # f775 matte-black LDR cap seats — CLINK
    add(M["foley"], cap_clink(), f2s(BEATS["ldr_cap_seat"]), gain=0.70, pan=-0.10)

    # f780 magic DING!
    add(M["foley"], magic_ding(), f2s(BEATS["magic_ding_leds_on"]), gain=1.05, pan=0.0)

    # 26.0-30.0 s jubilant finale: music box + bells + glock + pizz bass
    step, t0, G = 0.1, 26.0, FINALE_GAIN
    for st, nm, ln in FINALE:
        f = hz(nm)
        add(M["music"], music_box(f, dur=0.35 + 0.35 * ln), t2s(t0 + st * step), gain=0.22 * G, pan=-0.22)
        add(M["music"], music_box(f * 2.0, dur=0.22 + 0.20 * ln), t2s(t0 + st * step),
            gain=0.095 * G, pan=0.28)
    for st, nm in FINALE_BASS:
        add(M["music"], pizz_bass(hz(nm)), t2s(t0 + st * step), gain=0.25 * G, pan=0.0)
    for st in range(0, 33, 2):
        vel = 1.0 if st % 4 == 0 else 0.65
        add(M["music"], sleigh_bell(), t2s(t0 + st * step), gain=0.10 * G * vel, pan=0.45)
    for st, nm in ((0, "C6"), (8, "E6"), (16, "F6"), (24, "G6"), (32, "C7")):
        add(M["music"], glock(hz(nm), dur=1.4, bright=0.8), t2s(t0 + st * step), gain=0.11 * G,
            pan=-0.40)
    # closing chord arpeggio + last big jingle
    for i, nm in enumerate(("C5", "E5", "G5", "C6", "E6", "G6", "C7")):
        add(M["music"], glock(hz(nm), dur=1.6, bright=0.6), t2s(29.20 + 0.035 * i), gain=0.14,
            pan=-0.5 + i * 0.16)
    add(M["music"], sleigh_bell(0.3), t2s(29.20), gain=0.165, pan=0.40)


# --------------------------------------------------------------------------- master chain
def make_reverb_ir(dur=1.5, seed=11):
    r = np.random.default_rng(seed)
    n = int(dur * SR)
    t = tsec(n)
    ir = r.standard_normal((n, 2)) * np.exp(-t / 0.34)[:, None]
    for c in range(2):
        ir[:, c] = fft_filter(ir[:, c], lo=180, hi=7000, order=2)
    pre = int(0.014 * SR)
    ir = np.concatenate([np.zeros((pre, 2)), ir])[:n]
    for k, (dly, a) in enumerate(((0.011, 0.55), (0.019, 0.42), (0.031, 0.33), (0.047, 0.25))):
        ir[int(dly * SR), k % 2] += a
    ir /= np.sqrt(np.sum(ir ** 2, axis=0, keepdims=True))
    return ir


def convolve_reverb(x, ir):
    n = len(x) + len(ir) - 1
    nfft = 1 << (n - 1).bit_length()
    out = np.zeros_like(x)
    for c in range(2):
        y = np.fft.irfft(np.fft.rfft(x[:, c], nfft) * np.fft.rfft(ir[:, c], nfft), nfft)
        out[:, c] = y[:len(x)]
    return out


def compress(x, thr_db=COMP_THR_DB, ratio=COMP_RATIO, win=0.012, smooth=0.050, return_gr=False):
    p = np.mean(x ** 2, axis=1)
    env = np.sqrt(np.maximum(moving_avg(p, int(win * SR)), 1e-12))
    over = np.maximum(20.0 * np.log10(env) - thr_db, 0.0)
    g_db = -over * (1.0 - 1.0 / ratio)
    g_db = moving_avg(g_db, int(smooth * SR))
    y = x * (10.0 ** (g_db / 20.0))[:, None]
    if return_gr:
        return y, g_db
    return y


def limiter(x, ceiling=CEILING, block=96, look=3, return_gr=False):
    """Look-ahead peak limiter (block gain, min-filtered + smoothed) — no clipping."""
    pk = np.max(np.abs(x), axis=1)
    nb = int(np.ceil(len(pk) / block))
    pad = nb * block - len(pk)
    bmax = np.concatenate([pk, np.zeros(pad)]).reshape(nb, block).max(axis=1)
    ext = np.concatenate([np.full(look, bmax[0]), bmax, np.full(look, bmax[-1])])
    env = np.maximum.reduce([ext[i:i + nb] for i in range(2 * look + 1)])
    g = np.minimum(1.0, ceiling / np.maximum(env, 1e-9))
    ge = np.concatenate([np.full(look, g[0]), g, np.full(look, g[-1])])
    gmin = np.minimum.reduce([ge[i:i + nb] for i in range(2 * look + 1)])
    ge2 = np.concatenate([np.full(look, gmin[0]), gmin, np.full(look, gmin[-1])])
    gs = np.mean([ge2[i:i + nb] for i in range(2 * look + 1)], axis=0)
    centers = (np.arange(nb) + 0.5) * block
    g_s = np.interp(np.arange(len(pk)), centers, gs)
    y = x * g_s[:, None]
    y = np.clip(y, -ceiling, ceiling)
    if return_gr:
        return y, 20.0 * np.log10(np.maximum(g_s, 1e-9))
    return y


def pause_duck(x, depth=0.018):
    """Comedic pause (f331-f342, 11.03-11.40 s): drop the room by ~35 dB, keep a breath of air."""
    g = np.ones(len(x))
    a0, a1 = t2s(10.995), t2s(11.005)
    b0, b1 = t2s(11.428), t2s(11.436)
    g[a0:a1] = np.linspace(1.0, depth, a1 - a0)
    g[a1:b0] = depth
    g[b0:b1] = np.linspace(depth, 1.0, b1 - b0)
    x = x * g[:, None]
    n = b0 - a1
    t = tsec(n)
    nz = RNG.standard_normal((n, 2))
    air = np.stack([fft_filter(nz[:, c], lo=45, hi=260, order=2) for c in range(2)], axis=1)
    air = norm(air) * (0.0012 * np.clip(t / 0.02, 0, 1) * np.clip((n / SR - t) / 0.02, 0, 1))[:, None]
    x[a1:b0] += air
    return x


def tail_fade(y, t0=28.9):
    s0 = t2s(t0)
    n = len(y) - s0
    ramp = 0.5 + 0.5 * np.cos(np.pi * np.arange(n) / max(n - 1, 1))
    y[s0:] *= ramp[:, None]
    return y


def edge_fades(y):
    """10 ms smooth fade in/out to zero, with the outer 5 ms strictly zero."""
    n10, n5 = int(0.010 * SR), int(0.005 * SR)
    m = n10 - n5
    ramp = 0.5 - 0.5 * np.cos(np.pi * (np.arange(m) + 1) / (m + 1))
    y[:n5] = 0.0
    y[n5:n10] *= ramp[:, None]
    y[-n5:] = 0.0
    y[-n10:-n5] *= ramp[::-1][:, None]
    return y


# --------------------------------------------------------------------------- self check
def _rms(seg):
    return float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0


def _peak(seg):
    return float(np.max(np.abs(seg))) if len(seg) else 0.0


def _band_ratio(seg, lo, hi=None):
    mono = seg.mean(axis=1)
    X = np.abs(np.fft.rfft(mono)) ** 2
    f = np.fft.rfftfreq(len(mono), 1.0 / SR)
    m = f >= lo
    if hi is not None:
        m &= (f <= hi)
    return float(X[m].sum() / max(X.sum(), 1e-20))


# Clean transients that must sit exactly on their film frame (frame -> t = frame / FPS).
ONSET_BEATS = [("press_slam_impact", "f350 THUD"), ("press_lift_start", "f451 PSSSHT"),
               ("usbc_click", "f735 CLICK"), ("ldr_cap_seat", "f775 CLINK"),
               ("magic_ding_leds_on", "f780 DING")]


def _onset(y, s, pre=1600, post=3200):
    """First sample that reaches 50 % of the local peak around a beat."""
    mono = np.max(np.abs(y), axis=1)
    a = max(0, s - pre)
    seg = mono[a:s + post]
    return a + int(np.argmax(seg > 0.5 * seg.max()))


def check_audio(y):
    """Hard validation on a float stereo buffer (linear, full scale = 1.0)."""
    res = {}
    peak = _peak(y)
    rms = _rms(y)
    res["peak_db"] = db(peak)
    res["rms_db"] = db(rms)

    s_pause0, s_pause1 = f2s(331), f2s(343)
    pause_rms = _rms(y[s_pause0:s_pause1])
    ref_rms = _rms(y[f2s(300) + 9600:f2s(331) - 4800])
    res["pause_rms_db"] = db(pause_rms)
    res["pause_ref_db"] = db(ref_rms)
    res["pause_drop_db"] = db(ref_rms) - db(pause_rms)

    s_thud = f2s(350)
    thud_rms = _rms(y[s_thud:s_thud + 4800])
    whoosh_rms = _rms(y[f2s(343):s_thud])
    res["thud_rms_db"] = db(thud_rms)
    res["whoosh_rms_db"] = db(whoosh_rms)
    res["thud_jump_db"] = db(thud_rms) - db(whoosh_rms)
    res["thud_sub_ratio"] = _band_ratio(y[s_thud:s_thud + 4800], 35.0, 75.0)

    s_ps = f2s(451)
    ps_seg = y[s_ps:s_ps + 24000]
    res["psssht_hf_ratio"] = _band_ratio(ps_seg, 3000.0)
    res["psssht_rms_db"] = db(_rms(ps_seg))
    res["psssht_hf_rms_db"] = db(_rms(ps_seg) * np.sqrt(res["psssht_hf_ratio"]))

    s_ck = f2s(735)
    ck_pk = _peak(y[s_ck:s_ck + 1440])
    ck_ref = _rms(y[s_ck - 14400:s_ck - 480])
    res["click_peak_db"] = db(ck_pk)
    res["click_ref_db"] = db(ck_ref)
    res["click_jump_db"] = db(ck_pk) - db(ck_ref)

    s_dg = f2s(780)
    dg_pk = _peak(y[s_dg:s_dg + 1440])
    dg_ref = _rms(y[s_dg - 19200:s_dg - 9600])
    res["ding_peak_db"] = db(dg_pk)
    res["ding_ref_db"] = db(dg_ref)
    res["ding_jump_db"] = db(dg_pk) - db(dg_ref)

    res["onset_ms"] = {}
    for key, label in ONSET_BEATS:
        s = f2s(BEATS[key])
        res["onset_ms"][label] = (_onset(y, s) - s) / SR * 1000.0

    checks = [
        ("finite (no NaN/Inf)", bool(np.all(np.isfinite(y)))),
        ("peak within -6.0..-2.0 dBFS", -6.0 <= res["peak_db"] <= -2.0),
        ("RMS within -18..-13 dBFS", -18.0 <= res["rms_db"] <= -13.0),
        ("first 5 ms strictly zero", bool(np.all(y[:240] == 0.0))),
        ("last 5 ms strictly zero", bool(np.all(y[-240:] == 0.0))),
        ("f331-f342 pause drops > 18 dB", res["pause_drop_db"] > 18.0),
        ("f350 THUD energy jump > 6 dB vs whoosh", res["thud_jump_db"] > 6.0),
        ("f350 THUD 35-75 Hz sub share > 0.25", res["thud_sub_ratio"] > 0.25),
        ("f350 THUD 35-75 Hz sub share <= 0.45 (mids keep the headroom)",
         res["thud_sub_ratio"] <= 0.45),
        ("f451 PSSSHT HF(>3k) share > 0.35", res["psssht_hf_ratio"] > 0.35),
        ("f451 PSSSHT loud enough (> -30 dBFS HF)", res["psssht_hf_rms_db"] > -30.0),
        ("f735 CLICK transient > 12 dB over lead-in", res["click_jump_db"] > 12.0),
        ("f735 CLICK peak > -12 dBFS", res["click_peak_db"] > -12.0),
        ("f780 DING transient > 12 dB over lead-in", res["ding_jump_db"] > 12.0),
        ("f780 DING peak > -12 dBFS", res["ding_peak_db"] > -12.0),
        ("frame-locked onsets (THUD/PSSSHT/CLICK/CLINK/DING) within -5..+10 ms",
         all(-5.0 <= v <= 10.0 for v in res["onset_ms"].values())),
    ]
    return all(ok for _, ok in checks), checks, res


# --------------------------------------------------------------------------- main
def synth(return_gr=False):
    M = {k: np.zeros((N, 2)) for k in ("act1", "music", "foley", "amb")}
    build_act1(M)
    build_act2(M)
    build_act3(M)
    build_act4(M)
    build_act5(M)

    music = M["music"] + tape_stop(M["act1"])
    ir = make_reverb_ir()
    wet = convolve_reverb(music * 0.30 + M["foley"] * 0.14, ir)
    pre = music + M["foley"] + M["amb"] + wet
    for c in range(2):
        pre[:, c] = fft_filter(pre[:, c], lo=22.0, order=2)
    comp, cgr = compress(pre, return_gr=True)
    comp = pause_duck(comp)
    # ---- NODE 1: UNCOMPRESSED Act 2 '轰——BWAHHH——隆隆隆' (distorted brass + rolling thunder) at f181
    s_dark = f2s(BEATS["shadow_enter"])                      # f181 (6.033 s)
    s_cut = t2s(11.0)                                        # f330: clean cut into the dead-silent pause
    dark_boom = darken_thunder_rumble((s_cut - s_dark) / SR)
    end_d = min(len(comp), s_dark + len(dark_boom))
    comp[s_dark:end_d] += dark_boom[:end_d - s_dark] * BOOM_DARK_GAIN
    # ---- heavy industrial machinery bed while the 10-ton ram pushes into frame (6.5 s - 9.5 s)
    s_m, d_m = t2s(6.5), 3.0
    mach = heavy_machinery(d_m)
    tm = tsec(len(mach))
    env_m = (0.65 + 0.35 * (tm / d_m)) * np.clip((d_m - tm) / 0.25, 0.0, 1.0)
    comp[s_m:s_m + len(mach)] += mach * env_m[:, None] * BOOM_MACH_GAIN
    # ---- NODE 2: UNCOMPRESSED f350 '咣！！！轰隆隆隆——' steel-on-oak slam + rolling thunder aftershock
    s_slam = f2s(BEATS["press_slam_impact"])
    shock = imax_shockwave(2.75)
    end_s = min(len(comp), s_slam + len(shock))
    comp[s_slam:end_s] += shock[:end_s - s_slam] * SLAM_GAIN
    # Keep a lower continuation rumble into f330 before the dead-silent pause
    s_d0, s_d1 = f2s(270), f2s(330)
    d_rum = press_descend_rumble((s_d1 - s_d0) / SR)
    td = tsec(len(d_rum))
    env_post = np.clip(td / 0.25, 0.0, 1.0) * (0.55 + 0.45 * (td / max((s_d1 - s_d0) / SR, 1e-6))) * np.clip(((s_d1 - s_d0) / SR - td) / 0.03, 0.0, 1.0)
    comp[s_d0:s_d0 + len(d_rum)] += d_rum * env_post[:, None] * 0.24
    comp = pause_duck(comp)
    return (comp, cgr) if return_gr else comp


def master(pre):
    """Search the make-up gain that lands RMS/peak inside the spec and passes all checks."""
    best = None
    for mk in np.arange(0.0, 30.01, 0.25):
        y, gr = limiter(pre * (10.0 ** (mk / 20.0)), return_gr=True)
        y = edge_fades(tail_fade(y))
        ok, checks, res = check_audio(y)
        if ok and -16.6 <= res["rms_db"] <= -15.2:
            return y, mk, checks, res, gr
        if ok and best is None:
            best = (y, mk, checks, res, gr)
    if best is not None:
        return best
    y, gr = limiter(pre * (10.0 ** (12.0 / 20.0)), return_gr=True)
    y = edge_fades(tail_fade(y))
    ok, checks, res = check_audio(y)
    return y, 12.0, checks, res, gr


def write_wav(path, y):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pcm = np.clip(np.round(y * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main():
    pre, cgr = synth(return_gr=True)
    y, mk, checks, res, gr = master(pre)
    write_wav(OUT_WAV, y)

    # ---- re-read the file and validate the real artefact
    with wave.open(OUT_WAV, "rb") as w:
        ch, sw, fr, nf = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        data = np.frombuffer(w.readframes(nf), dtype="<i2").reshape(-1, 2)
    yb = data.astype(np.float64) / 32768.0
    ok, checks, res = check_audio(yb)

    fmt = [
        ("48000 Hz", fr == 48000),
        ("16-bit PCM", sw == 2),
        ("stereo (2 ch)", ch == 2),
        ("1,440,000 frames (30.000000 s)", nf == 1440000 and nf / fr == 30.0),
        ("file size == 5,760,044 bytes", os.path.getsize(OUT_WAV) == 44 + 1440000 * 4),
    ]
    all_ok = ok and all(v for _, v in fmt)

    print(f"[M4-AUDIO-03] wrote {OUT_WAV}")
    print(f"  format : {fr} Hz / {sw * 8}-bit / {ch} ch / {nf} frames = {nf / fr:.6f} s")
    print(f"  master : make-up {mk:+.2f} dB, compressor {COMP_THR_DB:.0f} dB @ {COMP_RATIO:.0f}:1, "
          f"limiter ceiling {db(CEILING):.2f} dBFS")
    print(f"  comp   : max gain reduction {float(np.min(cgr)):.2f} dB, mean {float(np.mean(cgr)):.2f} dB")
    print(f"  limiter: max gain reduction {float(np.min(gr)):.2f} dB at t={float(np.argmin(gr)) / SR:.3f}s, "
          f"active (>1 dB) for {100.0 * float(np.mean(gr < -1.0)):.2f}% of the film")
    print(f"  peak   : {res['peak_db']:.2f} dBFS    rms: {res['rms_db']:.2f} dBFS")
    print("  --- act levels (rms / peak, dBFS) ---")
    for name, (f0, f1) in ACTS.items():
        seg = yb[f2s(f0 - 1):f2s(f1)]
        print(f"    {name:16s} f{f0:>3d}-f{f1:<3d}  rms {db(_rms(seg)):7.2f}   peak {db(_peak(seg)):7.2f}")
    print("  --- self check ---")
    for name, v in fmt + checks:
        print(f"    [{'PASS' if v else 'FAIL'}] {name}")
    print("  --- measurements ---")
    print(f"    pause f331-f342 : {res['pause_rms_db']:.2f} dBFS vs lead-in {res['pause_ref_db']:.2f} dBFS"
          f"  (drop {res['pause_drop_db']:.2f} dB)")
    print(f"    THUD f350       : {res['thud_rms_db']:.2f} dBFS vs whoosh {res['whoosh_rms_db']:.2f} dBFS"
          f"  (jump {res['thud_jump_db']:.2f} dB, 35-75 Hz share {res['thud_sub_ratio']:.2f})")
    print(f"    PSSSHT f451     : HF>3k share {res['psssht_hf_ratio']:.2f}, HF rms {res['psssht_hf_rms_db']:.2f} dBFS")
    print(f"    CLICK f735      : peak {res['click_peak_db']:.2f} dBFS, lead-in {res['click_ref_db']:.2f} dBFS"
          f"  (jump {res['click_jump_db']:.2f} dB)")
    print(f"    DING  f780      : peak {res['ding_peak_db']:.2f} dBFS, lead-in {res['ding_ref_db']:.2f} dBFS"
          f"  (jump {res['ding_jump_db']:.2f} dB)")
    print("    onset offsets   : " + ", ".join(f"{k} {v:+.2f} ms" for k, v in res["onset_ms"].items()))
    print(f"[M4-AUDIO-03] {'ALL CHECKS PASS' if all_ok else 'CHECK FAILURE'}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
