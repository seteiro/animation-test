"""Pure Python + NumPy 24.000 s Blade Runner / Voight-Kampff Rain-Night Soundtrack & Foley Master.

Generates day4-voight-kampff/output/day4_voight_kampff_24s.wav:
- Exact 24.000000 s (1,152,000 stereo frames @ 48 kHz, 24-bit PCM)
- Layers: rain hitting window glass, distant wet city low hum, 18 RPM ceiling fan air pulse,
  Voight-Kampff pneumatic breathing bellows, S03 analog relay clicks & CRT hum,
  and Vangelis CS-80-inspired warm dark analog brass/pad progression.
- Deterministic seed 2049, normalized to -15.0 LUFS proxy / -2.0 dBTP ceiling, zero clipping.
"""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUT_WAV = PROJECT_ROOT / "output" / "day4_voight_kampff_24s.wav"

SR = 48000
DUR_S = 24.0
N = int(SR * DUR_S)  # 1,152,000 exact


def one_pole_lp(x: np.ndarray, cutoff_hz: float) -> np.ndarray:
    alpha = 1.0 - math.exp(-2.0 * math.pi * cutoff_hz / SR)
    y = np.empty_like(x)
    acc = 0.0
    # Vectorized chunk-free approximation via FFT filter for exact fast filtering
    freqs = np.fft.rfftfreq(len(x), 1.0 / SR)
    H = 1.0 / np.sqrt(1.0 + (freqs / max(1.0, cutoff_hz)) ** 2)
    return np.fft.irfft(np.fft.rfft(x) * H, n=len(x)).astype(np.float64)


def bandpass_fft(x: np.ndarray, lo_hz: float, hi_hz: float) -> np.ndarray:
    freqs = np.fft.rfftfreq(len(x), 1.0 / SR)
    hp = (freqs / max(1.0, lo_hz)) ** 2 / (1.0 + (freqs / max(1.0, lo_hz)) ** 2)
    lp = 1.0 / (1.0 + (freqs / max(1.0, hi_hz)) ** 2)
    return np.fft.irfft(np.fft.rfft(x) * hp * lp, n=len(x)).astype(np.float64)


def simple_reverb(sig: np.ndarray, wet: float = 0.28) -> np.ndarray:
    out = sig.copy()
    for delay_ms, gain in ((37, 0.34), (73, 0.24), (131, 0.16), (223, 0.10)):
        d = int(SR * delay_ms / 1000.0)
        if d < len(sig):
            out[d:] += sig[:-d] * gain
    return (1.0 - wet) * sig + wet * out


def synthesize() -> Path:
    rng = np.random.default_rng(2049)
    t = np.arange(N, dtype=np.float64) / SR

    # 1. Rain on window glass + distant wet city hum (stereo)
    white_l = rng.standard_normal(N)
    white_r = rng.standard_normal(N)
    rain_l = bandpass_fft(white_l, 220.0, 4200.0) * 0.11
    rain_r = bandpass_fft(white_r, 220.0, 4200.0) * 0.11
    # Gentle rain gust swell
    gust = 0.78 + 0.22 * np.sin(2.0 * math.pi * t / 9.5 + 0.4)
    rain_l *= gust
    rain_r *= (0.78 + 0.22 * np.sin(2.0 * math.pi * t / 11.2 + 1.3))

    # Individual glass raindrop taps
    for _ in range(260):
        idx = int(rng.integers(0, N - 1200))
        pan = rng.uniform(0.15, 0.85)
        f0 = rng.uniform(900.0, 2600.0)
        dur = 900
        tt = np.arange(dur) / SR
        tap = np.sin(2.0 * math.pi * f0 * tt) * np.exp(-tt * 75.0) * rng.uniform(0.015, 0.055)
        rain_l[idx : idx + dur] += tap * (1.0 - pan)
        rain_r[idx : idx + dur] += tap * pan

    # Deep nocturnal city / room sub-drone (55 Hz + 82.4 Hz subtle warmth)
    city_hum = (
        0.055 * np.sin(2.0 * math.pi * 55.0 * t)
        + 0.032 * np.sin(2.0 * math.pi * 82.41 * t + 0.7)
        + bandpass_fft(white_l, 32.0, 110.0) * 0.09
    )

    # 2. Ceiling fan slow 18 RPM whoosh (4 blades -> 1.2 Hz stereo pan)
    fan_env = 0.5 + 0.5 * np.sin(2.0 * math.pi * 1.2 * t)
    fan_noise = bandpass_fft(rng.standard_normal(N), 90.0, 340.0) * 0.048 * fan_env
    fan_pan = 0.5 + 0.28 * np.sin(2.0 * math.pi * 0.3 * t)
    fan_l = fan_noise * (1.0 - fan_pan)
    fan_r = fan_noise * fan_pan

    # 3. Voight-Kampff pneumatic breathing leather bellows (3.6 s breath cycle, boosted in S02-S03)
    vk_gain = np.where((t >= 5.5) & (t <= 18.5), 1.0, 0.38)
    vk_gain = one_pole_lp(vk_gain, 1.5)
    breath_rate = np.cos(2.0 * math.pi * t / 3.6)
    breath_air = np.abs(breath_rate) ** 1.4
    bellows = bandpass_fft(rng.standard_normal(N), 380.0, 1900.0) * 0.055 * breath_air * vk_gain
    # Subtle pneumatic low thump on breath turnaround
    bellows += 0.028 * np.sin(2.0 * math.pi * 68.0 * t) * (np.exp(-((np.sin(math.pi * t / 3.6)) ** 2) * 18.0)) * vk_gain

    # 4. S03 Analog gauge clicks, CRT 120Hz hum & Empathy heartbeat pulse (12s - 18s)
    crt_hum = 0.012 * np.sin(2.0 * math.pi * 120.0 * t) * vk_gain
    clicks_l = np.zeros(N)
    clicks_r = np.zeros(N)
    for click_t in (6.4, 8.9, 11.8, 12.6, 13.5, 14.3, 15.1, 15.6, 16.4, 17.5):
        ci = int(click_t * SR)
        if ci + 600 < N:
            tt = np.arange(600) / SR
            cl = (np.sin(2.0 * math.pi * 1850.0 * tt) * 0.6 + rng.standard_normal(600) * 0.4) * np.exp(-tt * 140.0) * 0.09
            clicks_l[ci : ci + 600] += cl * 0.62
            clicks_r[ci : ci + 600] += cl * 0.38

    # 5. Vangelis CS-80-inspired warm dark analog brass/pad chords (4x 6-second chords!)
    # Cm9 (0-6s) -> Abmaj7 (6-12s) -> Fm9 (12-18s, peak tension) -> G7sus4 -> Cm (18-24s)
    chords = [
        (0.0, 6.4, [65.41, 130.81, 155.56, 196.00, 233.08, 293.66]),   # Cm9
        (5.8, 12.4, [51.91, 103.83, 155.56, 196.00, 246.94, 311.13]),  # Abmaj7
        (11.8, 18.4, [43.65, 87.31, 130.81, 155.56, 207.65, 261.63]),  # Fm9
        (17.8, 24.0, [49.00, 98.00, 130.81, 174.61, 196.00, 293.66]),  # G7sus4 noir resolve
    ]
    pad_l = np.zeros(N)
    pad_r = np.zeros(N)
    for c_start, c_end, freqs in chords:
        mask = (t >= c_start) & (t <= c_end)
        tl = t[mask] - c_start
        dur = c_end - c_start
        env = np.sin(math.pi * np.clip(tl / dur, 0.0, 1.0)) ** 0.85
        # Slow warm brass swell
        sig_l = np.zeros_like(tl)
        sig_r = np.zeros_like(tl)
        for idx, f in enumerate(freqs):
            detune = 1.0 + 0.0028 * ((idx % 3) - 1)
            vib = 1.0 + 0.0018 * np.sin(2.0 * math.pi * 4.2 * tl + idx)
            ph_l = 2.0 * math.pi * f * detune * tl * vib
            ph_r = 2.0 * math.pi * f * (2.0 - detune) * tl * vib
            # Rich warm saw-like harmonic sum (fundamental + 2nd + 3rd)
            w_l = np.sin(ph_l) + 0.42 * np.sin(2.0 * ph_l) + 0.18 * np.sin(3.0 * ph_l)
            w_r = np.sin(ph_r) + 0.42 * np.sin(2.0 * ph_r) + 0.18 * np.sin(3.0 * ph_r)
            weight = 0.24 if idx == 0 else (0.16 if idx < 3 else 0.10)
            sig_l += w_l * weight
            sig_r += w_r * weight
        pad_l[mask] += sig_l * env * 0.22
        pad_r[mask] += sig_r * env * 0.22

    # Warm analog low-pass + lush noir reverb on synth pad
    pad_l = simple_reverb(one_pole_lp(pad_l, 780.0), wet=0.38)
    pad_r = simple_reverb(one_pole_lp(pad_r, 760.0), wet=0.38)

    # Mix stereo buses
    mix_l = rain_l + city_hum + fan_l + bellows * 0.65 + crt_hum + clicks_l + pad_l
    mix_r = rain_r + city_hum + fan_r + bellows * 0.35 + crt_hum + clicks_r + pad_r

    # Smooth 0.45s fade-in and 1.1s fade-out to exact zero
    fi_n = int(0.45 * SR)
    fo_n = int(1.10 * SR)
    fade_in = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, fi_n))
    fade_out = 0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, fo_n))
    mix_l[:fi_n] *= fade_in
    mix_r[:fi_n] *= fade_in
    mix_l[-fo_n:] *= fade_out
    mix_r[-fo_n:] *= fade_out
    mix_l[-1] = 0.0
    mix_r[-1] = 0.0

    # Remove tiny DC offset & normalize safely to -15.0 dBFS RMS / -2.0 dBTP peak
    mix_l -= mix_l.mean()
    mix_r -= mix_r.mean()
    rms = math.sqrt(float(np.mean(0.5 * (mix_l * mix_l + mix_r * mix_r))))
    target_rms = 10.0 ** (-15.0 / 20.0)
    gain = target_rms / max(rms, 1e-9)
    peak = max(float(np.max(np.abs(mix_l))), float(np.max(np.abs(mix_r)))) * gain
    max_peak = 10.0 ** (-2.0 / 20.0)
    if peak > max_peak:
        gain *= max_peak / peak
    mix_l *= gain
    mix_r *= gain

    # Soft tanh safety limiter & write exact 24-bit PCM stereo WAV
    stereo = np.stack([np.clip(mix_l, -0.98, 0.98), np.clip(mix_r, -0.98, 0.98)], axis=-1)
    pcm24 = np.round(stereo * 8388607.0).astype(np.int32)
    raw = bytearray()
    flat = pcm24.reshape(-1)
    # Pack 24-bit signed little-endian fast via numpy view
    b4 = flat.astype("<i4").view(np.uint8).reshape(-1, 4)
    raw_bytes = b4[:, :3].tobytes()

    OUT_WAV.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT_WAV), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(3)
        wf.setframerate(SR)
        wf.writeframes(raw_bytes)

    final_rms_db = 20.0 * math.log10(math.sqrt(float(np.mean(stereo * stereo))) + 1e-12)
    final_peak_db = 20.0 * math.log10(float(np.max(np.abs(stereo))) + 1e-12)
    print(f"AUDIO_24S_OK: {OUT_WAV} frames={N} rms={final_rms_db:.2f}dBFS peak={final_peak_db:.2f}dBFS")
    return OUT_WAV


if __name__ == "__main__":
    synthesize()
