#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M4-RELAXED-JAZZ — 30.000 s / 48 kHz / 16-bit / stereo «慵懒圣诞慢板爵士 + 方案 C 震天轰隆隆» score.

* Pure Python stdlib + numpy only — ZERO external audio assets.
* Act 1 (f1-f180) / Act 4 (f451-f660) / Act 5 (f661-f900) are re-written as a slow, warm,
  breathing Christmas jazz trio at 84 BPM: lazy Rhodes-style electric piano, plucked upright
  bass, sparse soft bells and a whisper of brushes — no more rushed 150 BPM music-box chatter.
* Act 2 / Act 3 keep the PLAN C «震天轰隆隆» engine of src/make_soundtrack.py (imported READ-ONLY
  as a module — that file is never modified):
      - node 1 @ f181 (6.033 s): distorted low-brass BRAAAM + wide rolling thunder + heavy machinery
      - f331-f342 dead-silent comedic pause -> f343-f349 plunge whoosh
      - node 2 @ f350 (11.667 s): steel-on-oak «咣！！！轰隆隆隆» + 2.5 s rolling aftershock
* Output: output/xmas_pelican_30s_cozy_jazz.wav  (never touches the other WAVs)

Run:  python3 make_soundtrack_cozy_jazz.py
"""

import os
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.dont_write_bytecode = True          # never write __pycache__ from this run

import film_spec as FS            # noqa: E402
import make_soundtrack as MS      # noqa: E402  (read-only reuse of the PLAN C engine + foley voices)

# --------------------------------------------------------------------------- contract
SR = MS.SR
FPS = MS.FPS
N = MS.N
SPF = MS.SPF
BEATS = MS.BEATS
ACTS = MS.ACTS
OUT_WAV = os.path.join(FS.OUT_DIR, "xmas_pelican_30s_cozy_jazz.wav")

assert FPS == 30 and SPF * FPS == SR
assert N == 1440000

TAU = 2.0 * np.pi
f2s, t2s, db, norm, add = MS.f2s, MS.t2s, MS.db, MS.norm, MS.add
fft_filter, hz, tsec, pan_gains = MS.fft_filter, MS.hz, MS.tsec, MS.pan_gains

# independent stream for the new jazz voices (never disturbs the PLAN C streams)
JRNG = np.random.default_rng(20261224)

# --------------------------------------------------------------------------- PLAN C boom retune
# Same engine, re-balanced so that (a) the AAC delivery never clips, (b) the 1-second windows
# keep a comfortable margin above the acceptance thresholds and (c) the 35-75 Hz share of the
# f350 slam stays inside 0.28-0.45.  Values are applied to the imported module at run time only.
CEILING = 0.750                      # -2.50 dBFS brick-wall (AAC-safe head-room)
BOOM_TUNE = {
    # node 1 — f181 darkening BRAAAM + rolling thunder
    "BOOM_TAU_BRAAM": 1.15,
    "BOOM_TAU_THUNDER": 1.45,
    "BOOM_W_THUNDER": 1.20,
    "BOOM_DARK_GAIN": 0.95,
    "BOOM_MACH_GAIN": 0.48,
    # node 2 — f350 steel-on-oak slam
    "SLAM_GAIN": 1.15,
    "SLAM_W_THUNDER": 2.10,
    "SLAM_TAU_THUNDER": 1.30,
    "SLAM_TAU_PUNCH": 0.60,
    "SLAM_TAU_SHIM": 0.80,
    "SLAM_TAU_SUB": 0.60,
    "SLAM_W_SUB": 2.45,
    "SLAM_W_CRACK": 0.80,
    "SLAM_W_SHIM": 0.95,
    "SLAM_W_RING": 0.45,
    # every remaining PLAN C constant this score relies on is pinned as well, so a later
    # retune of the upstream engine cannot silently change this deliverable
    "BOOM_W_BRAAM": 1.00, "BOOM_W_GROAN": 0.16, "BOOM_THUNDER_CORR": 0.55, "BOOM_SAT_DRIVE": 6.0,
    "BOOM_BRAAM_MID": 1.00, "BOOM_TH_LO": 1.00,
    "SLAM_PUNCH_DRIVE": 3.0, "SLAM_W_PUNCH": 1.40, "SLAM_W_METAL": 0.70, "SLAM_W_WOOD": 0.55,
    "SLAM_THUNDER_CORR": 0.55, "SLAM_SAT_DRIVE": 8.0, "SLAM_TAU_K": 1.0,
    "SLAM_WAVE2": 0.70, "SLAM_WAVE3": 0.52, "SLAM_TH_LO": 1.00,
    "WHOOSH_GAIN": 0.30, "THUD_AUX_GAIN": 0.45,
}
JAZZ_GAIN = 1.00                      # searched by master() so the whole film passes every check
JAZZ_WET = 0.42                       # a little more room than the old music box (warm, wide)

# --------------------------------------------------------------------------- tempo grid
BPM = 84.0
BEAT = 60.0 / BPM                     # 0.714286 s per quarter note
SWING = 0.64                          # lazy bounce: the off-beat eighth sits at 64 % of the beat


def sw(b, t0):
    """Beat position -> seconds, with the lazy swing on every off-beat eighth."""
    whole = int(np.floor(b))
    frac = b - whole
    if abs(frac - 0.5) < 1e-6:
        frac = SWING
    return t0 + (whole + frac) * BEAT


# --------------------------------------------------------------------------- jazz voices
def rhodes(freq, dur=1.5, vel=0.6):
    """Warm Rhodes-style electric piano: decaying FM tine + soft sine body, gentle release."""
    n = int(dur * SR)
    t = tsec(n)
    idx = (0.75 + 1.05 * vel) * np.exp(-t / 0.22) + 0.18 * vel
    y = np.sin(TAU * freq * t + idx * np.sin(TAU * freq * t))
    y += 0.42 * vel * np.exp(-t / 0.16) * np.sin(TAU * freq * 7.0 * t)       # soft tine 'ting'
    y += 0.12 * vel * np.exp(-t / 0.10) * np.sin(TAU * freq * 11.0 * t + 0.7)
    y += 0.22 * np.exp(-t / 0.50) * np.sin(TAU * freq * 2.0 * t + 0.4)
    y += 0.07 * np.exp(-t / 0.28) * np.sin(TAU * freq * 3.0 * t + 1.1)
    decay = 0.95 + 0.85 * (261.6 / freq) ** 0.5
    env = (1.0 - np.exp(-t / 0.004)) * np.exp(-t / decay)
    rel = min(n, int(0.10 * SR))
    env[n - rel:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(rel) / rel)
    return norm(y * env)


def rhodes_st(freq, dur=1.5, vel=0.6, pan=0.0, trem=0.16, trem_hz=4.6):
    """Rhodes through a slow stereo auto-pan (the classic suitcase vibe)."""
    y = rhodes(freq, dur, vel)
    t = tsec(len(y))
    l, r = pan_gains(pan)
    mod = trem * np.sin(TAU * trem_hz * t + JRNG.uniform(0, TAU))
    return np.stack([y * l * (1.0 + mod), y * r * (1.0 - mod)], axis=1)


def upright_bass(freq, dur=1.2, vel=0.7):
    """慵懒拨弦大贝斯: round plucked upright with a soft finger thump, 40-1400 Hz."""
    n = int(dur * SR)
    t = tsec(n)
    y = np.sin(TAU * freq * t) * np.exp(-t / 0.55)
    y += 0.55 * np.sin(TAU * freq * 2.0 * t + 0.3) * np.exp(-t / 0.26)
    y += 0.26 * np.sin(TAU * freq * 3.0 * t + 0.7) * np.exp(-t / 0.12)
    y += 0.10 * np.sin(TAU * freq * 4.0 * t + 1.3) * np.exp(-t / 0.06)
    nb = min(n, int(0.020 * SR))
    nz = norm(fft_filter(JRNG.standard_normal(nb), lo=160, hi=1300, order=2))
    y[:nb] += 0.28 * vel * nz * np.exp(-tsec(nb) / 0.006)
    env = 1.0 - np.exp(-t / 0.007)
    rel = min(n, int(0.14 * SR))
    env[n - rel:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(rel) / rel)
    y = fft_filter(y * env, lo=40.0, hi=1400.0, order=2)
    return norm(y)


def soft_bell(freq, dur=2.0, vel=0.5):
    """Celesta-like soft bell: almost pure, slow bloom, long tail (稀疏柔铃)."""
    n = int(dur * SR)
    t = tsec(n)
    y = np.sin(TAU * freq * t) * np.exp(-t / 0.75)
    y += 0.20 * np.sin(TAU * freq * 2.0 * t) * np.exp(-t / 0.32)
    y += 0.07 * np.sin(TAU * freq * 3.0 * t) * np.exp(-t / 0.16)
    y += 0.04 * np.sin(TAU * freq * 4.16 * t) * np.exp(-t / 0.07)
    env = 1.0 - np.exp(-t / 0.010)
    rel = min(n, int(0.15 * SR))
    env[n - rel:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(rel) / rel)
    return norm(y * env)


def soft_sleigh(dur=0.24):
    """A single, soft, far-away sleigh-bell shake (never a continuous jingle)."""
    n = int(dur * SR)
    t = tsec(n)
    nz = norm(fft_filter(JRNG.standard_normal(n), lo=3200, hi=10500, order=3))
    y = 0.50 * nz
    for i, f in enumerate([2637.0, 3520.0, 4699.0, 6272.0]):
        y += (0.42 / (1 + 0.4 * i)) * np.sin(TAU * f * t + JRNG.uniform(0, TAU)) \
            * np.exp(-t / (0.07 / (1 + 0.3 * i)))
    y *= 1.0 + 0.25 * np.sin(TAU * 31.0 * t + 0.8)
    y *= np.exp(-t / 0.065) * (1.0 - np.exp(-t / 0.0012))
    return norm(y)


def brush(dur=0.30):
    """Whisper-soft jazz brush sweep."""
    n = int(dur * SR)
    t = tsec(n)
    nz = norm(fft_filter(JRNG.standard_normal(n), lo=1500, hi=6500, order=2))
    env = np.sin(np.pi * np.clip(t / dur, 0.0, 1.0)) ** 1.6
    return norm(nz * env)


def bright(x, f0=2200.0, gain_db=6.0):
    """Gentle high shelf so the warm trio still speaks on laptop / phone speakers."""
    n = len(x)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    H = 1.0 + (10.0 ** (gain_db / 20.0) - 1.0) / (1.0 + np.exp(-np.log2(np.maximum(f, 1.0) / f0) / 0.40))
    out = np.empty_like(x)
    for c in range(2):
        out[:, c] = np.fft.irfft(np.fft.rfft(x[:, c]) * H, n)
    return out


def chord(bus, notes, t0, b, dur, vel, pan=0.0, spread=0.16):
    """Rhodes comping chord: slightly rolled (arpeggiated) voicing, lazy feel."""
    for i, nm in enumerate(notes):
        t = sw(b, t0) + 0.012 * i                       # tiny roll -> human, relaxed
        add(bus, rhodes_st(hz(nm), dur=dur, vel=vel, pan=pan + spread * (i - 0.5 * (len(notes) - 1))),
            t2s(t), gain=0.115 * (0.92 ** i))


def melody(bus, seq, t0, pan=0.12, gain=0.150):
    for b, nm, ln, vel in seq:
        add(bus, rhodes_st(hz(nm), dur=0.55 + 0.75 * ln, vel=vel, pan=pan), t2s(sw(b, t0)), gain=gain)


def bass(bus, seq, t0):
    for b, nm, ln, vel in seq:
        add(bus, upright_bass(hz(nm), dur=0.55 + 0.65 * ln, vel=vel), t2s(sw(b, t0)),
            gain=0.300 * (0.75 + 0.25 * vel), pan=-0.05)


def bells(bus, seq, t0, pan=0.38):
    for b, nm, vel in seq:
        add(bus, soft_bell(hz(nm), dur=2.0, vel=vel), t2s(sw(b, t0)), gain=0.110 * vel,
            pan=pan * (1 if int(b * 2) % 2 else -1))


def jingle(bus, beats, t0, gain=0.110, pan=0.42):
    for i, b in enumerate(beats):
        add(bus, soft_sleigh(), t2s(sw(b, t0)), gain=gain * (1.0 if i % 2 == 0 else 0.72), pan=pan)


def brushes(bus, beats, t0, gain=0.050, pan=-0.30):
    for i, b in enumerate(beats):
        add(bus, brush(0.34), t2s(sw(b, t0)), gain=gain * (1.0 if i % 2 == 0 else 0.75), pan=pan)


# --------------------------------------------------------------------------- the slow jazz acts
def build_act1_jazz(M):
    """Act 1 (f1-f180, 0-6.0 s): 84 BPM, two lazy bars — Cmaj9 | Am7 | Dm9 | G13.

    A relaxed Jingle-Bells wink, then plenty of air.  The bus is fed through tape_stop() so the
    tune still 'drops its chain' at 5.45-6.30 s, right before the lights die at f181.
    """
    A = M["act1"]
    t0 = 0.14
    chord(A, ("E4", "G4", "B4", "D5"), t0, 0.0, 1.55, 0.52)          # Cmaj9
    chord(A, ("E4", "G4", "A4", "C5"), t0, 2.0, 1.45, 0.48)          # Am7
    chord(A, ("F4", "A4", "C5", "E5"), t0, 4.0, 1.45, 0.50)          # Dm9
    chord(A, ("F4", "A4", "B4", "E5"), t0, 6.0, 1.75, 0.50)          # G13 (unresolved on purpose)
    melody(A, [(0.0, "E5", 0.4, 0.58), (0.5, "E5", 0.35, 0.48), (1.0, "E5", 0.9, 0.58),
               (3.0, "G5", 1.0, 0.52),
               (4.0, "A5", 0.9, 0.52), (5.0, "F5", 0.8, 0.48),
               (6.0, "E5", 0.9, 0.52), (7.0, "D5", 1.2, 0.46)], t0)
    bass(A, [(0.0, "C2", 1.2, 0.85), (1.5, "E2", 0.4, 0.50), (2.0, "A2", 1.1, 0.78),
             (4.0, "D2", 1.2, 0.85), (5.5, "F2", 0.4, 0.50), (6.0, "G2", 1.8, 0.85)], t0)
    bells(A, [(5.5, "D6", 0.55), (7.5, "C6", 0.50)], t0)
    jingle(A, [0.0, 2.0, 4.0, 6.0], t0)
    brushes(A, [0.0, 2.0, 4.0, 6.0], t0)


def build_act4_jazz(M):
    """Act 4 (f451-f660, 15.0-22.0 s): after the PSSSSHT — a slow, amused 'crime scene' stroll.

    Starts at 15.62 s so the f451 steam vent keeps its clean HF signature; Fmaj9 | Em7 | Dm9 |
    G13 | Cmaj9, one chord every two beats, long gaps, one soft bell per bar.
    """
    J = M["jazz"]
    t0 = 15.62
    chord(J, ("E4", "G4", "A4", "C5"), t0, 0.0, 1.50, 0.50, pan=-0.10)   # Fmaj9
    chord(J, ("D4", "G4", "B4", "E5"), t0, 2.0, 1.50, 0.48, pan=-0.10)   # Em7
    chord(J, ("F4", "A4", "C5", "E5"), t0, 4.0, 1.50, 0.50, pan=-0.10)   # Dm9
    chord(J, ("F4", "A4", "B4", "E5"), t0, 6.0, 1.50, 0.48, pan=-0.10)   # G13
    chord(J, ("E4", "G4", "B4", "D5"), t0, 8.0, 2.40, 0.52, pan=-0.10)   # Cmaj9 (hangs into Act 5)
    melody(J, [(0.0, "A5", 0.9, 0.50), (1.0, "G5", 0.9, 0.48),
               (2.0, "E5", 1.1, 0.50),
               (4.0, "F5", 0.9, 0.50), (5.0, "E5", 0.9, 0.48),
               (6.0, "D5", 1.1, 0.50),
               (8.0, "C5", 2.0, 0.52)], t0, pan=0.14)
    bass(J, [(0.0, "F2", 1.2, 0.82), (2.0, "E2", 1.2, 0.78), (4.0, "D2", 1.2, 0.82),
             (6.0, "G2", 1.2, 0.80), (8.0, "C2", 2.2, 0.85)], t0)
    bells(J, [(0.0, "C6", 0.45), (4.0, "A5", 0.45), (8.0, "E6", 0.55), (8.5, "G6", 0.45)], t0)
    jingle(J, [0.0, 4.0], t0, gain=0.085)
    brushes(J, [0.0, 2.0, 4.0, 6.0, 8.0], t0, gain=0.040)

    # ---- foley carried over from the original Act 4 (unchanged cues, frame-locked)
    s_p = f2s(BEATS["press_lift_start"])                      # f451
    s_x = f2s(BEATS["press_exit_top"])                        # f515
    add(M["foley"], MS.psssht(1.32), s_p, gain=0.58, pan=0.0)
    add(M["amb"], MS.motor((s_x - s_p) / SR), s_p, gain=0.085, pan=0.0)
    add(M["foley"], MS.slide_whistle(0.85), f2s(500), gain=0.30, pan=0.10)
    for i, nm in enumerate(("G5", "C6", "E6", "G6")):         # f540 reveal sparkle
        add(M["foley"], MS.glock(hz(nm), dur=0.9, bright=0.7),
            f2s(BEATS["reveal_macro_peak"]) + i * t2s(0.05), gain=0.21, pan=-0.3 + 0.2 * i)


def build_act5_jazz(M):
    """Act 5 (f661-f900, 22.0-30.0 s): cozy Christmas night — the trio lands softly.

    Deliberate silences around the frame-locked foley so CLICK (f735) / CLINK (f775) /
    DING (f780) jump out crystal clear, then a slow Cmaj9 close with a lazy bell arpeggio.
    """
    J = M["jazz"]
    t0 = 22.10
    chord(J, ("E4", "G4", "B4", "D5"), t0, 0.0, 1.50, 0.50, pan=-0.10)   # Cmaj9   22.10 s
    chord(J, ("E4", "G4", "A4", "C5"), t0, 2.0, 0.58, 0.42, pan=-0.10)   # Am7     23.53 s (short)
    chord(J, ("E4", "G4", "A4", "C5"), t0, 4.0, 0.45, 0.36, pan=-0.10)   # Fmaj9   24.96 s (short)
    chord(J, ("F4", "A4", "B4", "E5"), t0, 6.0, 1.30, 0.50, pan=-0.10)   # G13     26.39 s
    chord(J, ("E4", "G4", "B4", "D5"), t0, 8.0, 2.10, 0.55, pan=-0.10)   # Cmaj9   27.82 s
    melody(J, [(0.0, "G5", 0.9, 0.50), (1.0, "E5", 0.9, 0.48), (2.0, "C5", 0.5, 0.44),
               (6.0, "D5", 0.9, 0.50), (7.0, "E5", 0.9, 0.48),
               (8.0, "C5", 2.0, 0.52)], t0, pan=0.14)
    bass(J, [(0.0, "C2", 1.2, 0.82), (2.0, "A2", 0.5, 0.72), (4.0, "F2", 0.4, 0.66),
             (6.0, "G2", 1.2, 0.80), (8.0, "C2", 2.2, 0.85)], t0)
    bells(J, [(0.0, "E6", 0.45), (8.0, "E6", 0.55), (8.5, "G6", 0.50), (9.0, "C7", 0.45)], t0)
    jingle(J, [0.0, 8.0], t0, gain=0.085)
    brushes(J, [0.0, 2.0, 6.0, 8.0], t0, gain=0.040)

    # a very light warm string bed, only where the foley transients do not need silence
    for ts, te, notes, g in ((22.10, 23.95, ("C3", "G3", "E4"), 0.055),
                             (26.45, 29.60, ("C3", "G3", "C4", "E4"), 0.070)):
        p = MS.string_pad([hz(x) for x in notes], te - ts, attack=0.5, release=0.7,
                          harm=6, rolloff=1.6, width=0.7)
        add(J, p, t2s(ts), gain=g, pan=0.0)

    # ---- foley carried over from the original Act 5 (frame-locked CLICK / CLINK / DING)
    s_c = f2s(BEATS["usbc_click"])                           # f735
    d_fr = (s_c - f2s(BEATS["usbc_slide_start"])) / SR
    nf = int(d_fr * SR)
    tf = tsec(nf)
    fr = norm(fft_filter(MS.RNG.standard_normal(nf), lo=2500, hi=9000, order=2))
    fr *= np.clip(tf / 0.3, 0, 1) * np.clip((d_fr - tf) / 0.02, 0, 1) * (0.6 + 0.4 * (tf / d_fr))
    add(M["amb"], fr, f2s(BEATS["usbc_slide_start"]), gain=0.035, pan=-0.30)
    add(M["foley"], MS.usbc_click(), s_c, gain=1.10, pan=-0.30)
    add(M["foley"], MS.cap_clink(), f2s(BEATS["ldr_cap_seat"]), gain=0.70, pan=-0.10)
    add(M["foley"], MS.magic_ding(), f2s(BEATS["magic_ding_leds_on"]), gain=1.05, pan=0.0)


# --------------------------------------------------------------------------- synth / master
def apply_boom_tune():
    for k, v in BOOM_TUNE.items():
        if hasattr(MS, k):            # upstream may not have every constant in older revisions
            setattr(MS, k, v)


def build_buses():
    """Everything except the final assembly gain — deterministic, RNG streams reset first."""
    MS.RNG = np.random.default_rng(20251225)          # the original Foley stream, bit-identical
    MS.BOOM_RNG = np.random.default_rng(20251226)     # the original PLAN C boom stream
    apply_boom_tune()

    M = {k: np.zeros((N, 2)) for k in ("act1", "music", "jazz", "foley", "amb")}
    MS.build_act1(M)                 # keeps the original Act 1 foley ...
    M["act1"][:] = 0.0               # ... and throws away the rushed 150 BPM music-box tune
    build_act1_jazz(M)               # slow cozy jazz instead (fed through tape_stop later)
    MS.build_act2(M)                 # dread cello + screech + gulp + tremble bells (unchanged)
    MS.build_act3(M)                 # whoosh + thud aux + SMD bounce + sparks (unchanged)
    build_act4_jazz(M)
    build_act5_jazz(M)
    return M


def assemble(M, jazz_gain=JAZZ_GAIN):
    jazz = bright(jazz_gain * (M["jazz"] + MS.tape_stop(M["act1"], t_start=5.45, t_stop=6.30)))
    music = M["music"] + jazz
    ir = MS.make_reverb_ir(dur=1.5, seed=11)
    wet = MS.convolve_reverb(M["music"] * 0.30 + jazz * JAZZ_WET + M["foley"] * 0.14, ir)
    pre = music + M["foley"] + M["amb"] + wet
    for c in range(2):
        pre[:, c] = fft_filter(pre[:, c], lo=22.0, order=2)
    comp = MS.compress(pre, thr_db=-24.0, ratio=3.0)
    comp = MS.pause_duck(comp, depth=0.018)

    # ---- NODE 1: uncompressed f181 '轰——BWAHHH——隆隆隆' + heavy industrial machinery bed
    MS.BOOM_RNG = np.random.default_rng(20251226)     # identical boom noise on every run
    s_dark = f2s(BEATS["shadow_enter"])                # f181 (6.033 s)
    s_cut = t2s(11.0)                                  # f330: clean cut into the silent pause
    dark_boom = MS.darken_thunder_rumble((s_cut - s_dark) / SR)
    end_d = min(len(comp), s_dark + len(dark_boom))
    comp[s_dark:end_d] += dark_boom[:end_d - s_dark] * MS.BOOM_DARK_GAIN
    s_m, d_m = t2s(6.5), 3.0
    mach = MS.heavy_machinery(d_m)
    tm = tsec(len(mach))
    env_m = (0.65 + 0.35 * (tm / d_m)) * np.clip((d_m - tm) / 0.25, 0.0, 1.0)
    comp[s_m:s_m + len(mach)] += mach * env_m[:, None] * MS.BOOM_MACH_GAIN

    # ---- NODE 2: uncompressed f350 '咣！！！轰隆隆隆——' steel-on-oak slam + rolling aftershock
    s_slam = f2s(BEATS["press_slam_impact"])
    shock = MS.imax_shockwave(2.75)
    end_s = min(len(comp), s_slam + len(shock))
    comp[s_slam:end_s] += shock[:end_s - s_slam] * MS.SLAM_GAIN

    # lower continuation rumble into f330 before the dead-silent pause
    s_d0, s_d1 = f2s(270), f2s(330)
    d_rum = MS.press_descend_rumble((s_d1 - s_d0) / SR)
    td = tsec(len(d_rum))
    dur_d = (s_d1 - s_d0) / SR
    env_post = np.clip(td / 0.25, 0.0, 1.0) * (0.55 + 0.45 * (td / max(dur_d, 1e-6))) \
        * np.clip((dur_d - td) / 0.03, 0.0, 1.0)
    comp[s_d0:s_d0 + len(d_rum)] += d_rum * env_post[:, None] * 0.24
    return MS.pause_duck(comp, depth=0.018)


def band_rms_db(seg, lo, hi):
    mono = seg.mean(axis=1)
    X = np.fft.rfft(mono)
    f = np.fft.rfftfreq(len(mono), 1.0 / SR)
    X[~((f >= lo) & (f < hi))] = 0.0
    y = np.fft.irfft(X, len(mono))
    return db(float(np.sqrt(np.mean(y ** 2))))


def boom_checks(y):
    """The four-band acceptance thresholds of the task (measured on the delivered PCM)."""
    s1 = y[int(6.0 * SR):int(7.0 * SR)]
    s2 = y[int(11.65 * SR):int(12.65 * SR)]
    s_thud = y[f2s(BEATS["press_slam_impact"]):f2s(BEATS["press_slam_impact"]) + 4800]
    m = {
        "n1_90_300": band_rms_db(s1, 90, 300), "n1_300_2000": band_rms_db(s1, 300, 2000),
        "n2_90_300": band_rms_db(s2, 90, 300), "n2_300_2000": band_rms_db(s2, 300, 2000),
        "n2_2000_8000": band_rms_db(s2, 2000, 8000),
        # the task's 35-75 Hz share is the f350 impact window (same definition as the score's
        # own self-check); the 1-second window value is reported as extra information.
        "n2_sub35_75": MS._band_ratio(s_thud, 35.0, 75.0),
        "n2_sub35_75_1s": MS._band_ratio(s2, 35.0, 75.0),
    }
    checks = [
        ("6-7s 90-300Hz >= -13.5 dB", m["n1_90_300"] >= -13.5),
        ("6-7s 300-2000Hz >= -15.5 dB", m["n1_300_2000"] >= -15.5),
        ("11.65-12.65s 90-300Hz >= -12.0 dB", m["n2_90_300"] >= -12.0),
        ("11.65-12.65s 300-2000Hz >= -13.0 dB", m["n2_300_2000"] >= -13.0),
        ("11.65-12.65s 2000-8000Hz >= -21.0 dB", m["n2_2000_8000"] >= -21.0),
        ("f350 impact 35-75Hz share in 0.28..0.45", 0.28 <= m["n2_sub35_75"] <= 0.45),
    ]
    return m, checks


def master(M):
    """Pick the LOUDEST jazz-bus gain that still passes every check inside the RMS window.

    (searched from the top down, so the slow trio stays present without ever pushing the
     film RMS above the -13 dBFS ceiling of the spec)
    """
    best = None
    for jg in np.arange(1.60, 0.69, -0.05):
        pre = assemble(M, jg)
        y, gr = MS.limiter(pre, ceiling=CEILING, return_gr=True)
        y = MS.edge_fades(MS.tail_fade(y))
        ok, checks, res = MS.check_audio(y)
        m, bchecks = boom_checks(y)
        all_ok = ok and all(v for _, v in bchecks)
        if all_ok and -17.5 <= res["rms_db"] <= -13.2:
            return y, jg, checks + bchecks, res, gr, m
        if all_ok and best is None:
            best = (y, jg, checks + bchecks, res, gr, m)
    if best is not None:
        return best
    pre = assemble(M, JAZZ_GAIN)
    y, gr = MS.limiter(pre, ceiling=CEILING, return_gr=True)
    y = MS.edge_fades(MS.tail_fade(y))
    ok, checks, res = MS.check_audio(y)
    m, bchecks = boom_checks(y)
    return y, JAZZ_GAIN, checks + bchecks, res, gr, m


def write_wav(path, y):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pcm = np.clip(np.round(y * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main():
    M = build_buses()
    y, jg, checks, res, gr, m = master(M)
    write_wav(OUT_WAV, y)

    # ---- re-read the real artefact and validate it
    with wave.open(OUT_WAV, "rb") as w:
        ch, sw, fr, nf = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        data = np.frombuffer(w.readframes(nf), dtype="<i2").reshape(-1, 2)
    yb = data.astype(np.float64) / 32768.0
    ok, checks, res = MS.check_audio(yb)
    m, bchecks = boom_checks(yb)

    fmt = [
        ("48000 Hz", fr == 48000),
        ("16-bit PCM", sw == 2),
        ("stereo (2 ch)", ch == 2),
        ("1,440,000 frames (30.000000 s)", nf == 1440000 and nf / fr == 30.0),
        ("file size == 5,760,044 bytes", os.path.getsize(OUT_WAV) == 44 + 1440000 * 4),
    ]
    all_ok = ok and all(v for _, v in bchecks) and all(v for _, v in fmt)

    print(f"[M4-RELAXED-JAZZ] wrote {OUT_WAV}")
    print(f"  format : {fr} Hz / {sw * 8}-bit / {ch} ch / {nf} frames = {nf / fr:.6f} s")
    print(f"  music  : cozy jazz trio @ {BPM:.0f} BPM (beat {BEAT:.4f} s, swing {SWING:.2f}), "
          f"jazz bus gain {jg:+.2f}")
    print(f"  master : limiter ceiling {db(CEILING):.2f} dBFS, max gain reduction "
          f"{float(np.min(gr)):.2f} dB")
    print(f"  peak   : {res['peak_db']:.2f} dBFS    rms: {res['rms_db']:.2f} dBFS")
    print("  --- act levels (rms / peak, dBFS) ---")
    for name, (f0, f1) in ACTS.items():
        seg = yb[f2s(f0 - 1):f2s(f1)]
        print(f"    {name:16s} f{f0:>3d}-f{f1:<3d}  rms {db(MS._rms(seg)):7.2f}   "
              f"peak {db(MS._peak(seg)):7.2f}")
    print("  --- boom acceptance (measured on the WAV) ---")
    print(f"    node1  6.00- 7.00 s : 90-300 {m['n1_90_300']:6.2f} (>= -13.5) | "
          f"300-2000 {m['n1_300_2000']:6.2f} (>= -15.5)")
    print(f"    node2 11.65-12.65 s : 90-300 {m['n2_90_300']:6.2f} (>= -12.0) | "
          f"300-2000 {m['n2_300_2000']:6.2f} (>= -13.0) | 2000-8000 {m['n2_2000_8000']:6.2f} "
          f"(>= -21.0) | 35-75Hz share {m['n2_sub35_75']:.3f} (1 s window {m['n2_sub35_75_1s']:.3f})")
    print("  --- self check ---")
    for name, v in fmt + checks + bchecks:
        print(f"    [{'PASS' if v else 'FAIL'}] {name}")
    print("  --- measurements ---")
    print(f"    pause f331-f342 : {res['pause_rms_db']:.2f} dBFS vs lead-in "
          f"{res['pause_ref_db']:.2f} dBFS  (drop {res['pause_drop_db']:.2f} dB)")
    print(f"    THUD f350       : {res['thud_rms_db']:.2f} dBFS vs whoosh "
          f"{res['whoosh_rms_db']:.2f} dBFS  (jump {res['thud_jump_db']:.2f} dB, "
          f"35-75 Hz share {res['thud_sub_ratio']:.2f})")
    print(f"    PSSSHT f451     : HF>3k share {res['psssht_hf_ratio']:.2f}, "
          f"HF rms {res['psssht_hf_rms_db']:.2f} dBFS")
    print(f"    CLICK f735      : peak {res['click_peak_db']:.2f} dBFS, lead-in "
          f"{res['click_ref_db']:.2f} dBFS  (jump {res['click_jump_db']:.2f} dB)")
    print(f"    DING  f780      : peak {res['ding_peak_db']:.2f} dBFS, lead-in "
          f"{res['ding_ref_db']:.2f} dBFS  (jump {res['ding_jump_db']:.2f} dB)")
    print("    onset offsets   : " + ", ".join(f"{k} {v:+.2f} ms" for k, v in res["onset_ms"].items()))
    print("  --- 4-16 s four-band loudness table (dBFS RMS per 1 s slice) ---")
    print("    window      20-90   90-300  300-2k   2k-8k     rms    peak")
    for k in range(4, 16):
        seg = yb[k * SR:(k + 1) * SR]
        print(f"    {k:2d}-{k + 1:2d}s   {band_rms_db(seg, 20, 90):7.2f} "
              f"{band_rms_db(seg, 90, 300):7.2f} {band_rms_db(seg, 300, 2000):7.2f} "
              f"{band_rms_db(seg, 2000, 8000):7.2f} {db(MS._rms(seg)):7.2f} "
              f"{db(MS._peak(seg)):7.2f}")
    print(f"[M4-RELAXED-JAZZ] {'ALL CHECKS PASS' if all_ok else 'CHECK FAILURE'}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
