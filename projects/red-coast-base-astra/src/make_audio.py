#!/usr/bin/env python3
"""Synthesize the entire Red Coast score and location sound from oscillators and noise."""
from math import tau
from pathlib import Path
import wave

import numpy as np

import world_spec as spec


RATE = 48_000
LENGTH = (spec.FRAME_END - spec.FRAME_START + 1) / spec.FPS
COUNT = round(LENGTH * RATE)
FIRE = spec.BEAM_FIRE_FRAME / spec.FPS
OUTPUT = Path(spec.OUT_DIR) / "audio" / "red_coast_12s.wav"


def segment(bus, start, end):
    part = bus[round(start * RATE):round(end * RATE)]
    return part, np.arange(len(part)) / RATE


def ramp(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def contour(t, attack, release):
    return ramp(t / attack) * ramp((t[-1] - t) / release)


def add(bus, mono, pan=0.0):
    """Equal power pan, with the low end kept centered by default."""
    bus[:, 0] += mono * np.sqrt(0.5 - 0.5 * pan)
    bus[:, 1] += mono * np.sqrt(0.5 + 0.5 * pan)


def noise(rng, size, low, high, pink=False):
    """Unit RMS noise with smooth band edges and optional 1/f power density."""
    freq = np.fft.rfftfreq(size, 1 / RATE)
    freq[0] = 1
    spectrum = np.fft.rfft(rng.standard_normal(size))
    spectrum[0] = 0
    spectrum /= np.sqrt((1 + (low / freq) ** 8) * (1 + (freq / high) ** 8))
    if pink:
        spectrum /= np.sqrt(freq)
    sound = np.fft.irfft(spectrum, n=size)
    return sound / sound.std()


def wind(bus, rng):
    _, t = segment(bus, 0, LENGTH)
    gust = 0.62 + 0.22 * np.sin(1.63 * t + 0.4) + 0.15 * np.sin(3.52 * t)
    add(bus, 0.067 * gust * noise(rng, COUNT, 50, 430, pink=True))
    for side in (-1, 1):
        drift = 0.64 + 0.28 * np.cos(2.4 * t + side) + 0.08 * np.sin(6.1 * t)
        air = noise(rng, COUNT, 360, 4900, pink=True)
        whistle = noise(rng, COUNT, 580, 770, pink=True)
        add(bus, gust * drift * (0.046 * air + 0.017 * whistle), 0.94 * side)


def motors(bus, rng):
    stem, t = segment(bus, 0.0, 6.5)
    turn = tau * 55 * t + 0.34 * np.sin(4.4 * t) + 0.05 * np.sin(17.2 * t)
    load = (0.86 + 0.14 * np.sin(2.5 * t)) * contour(t, 0.36, 0.66)
    hum = np.sin(turn) + 0.51 * np.sin(2 * turn) + 0.13 * np.sin(6 * turn)
    add(stem, load * (0.092 * hum + 0.025 * noise(rng, len(t), 90, 300)))
    for i, start in enumerate((0.44, 1.85, 3.16, 4.49, 5.73)):
        stem, t = segment(bus, start, min(6.5, start + 1.15))
        # A valve opening, a gear engaging, then the load winding down.
        valve = 0.037 * noise(rng, len(t), 280, 1750) * np.exp(-5 * t)
        whine = tau * ((248 - i * 9) * t - 43 * t * t)
        grind = np.sin(whine) + 0.3 * np.sin(2.06 * whine)
        ring = np.sin(tau * 429 * t) + 0.6 * np.sin(tau * 689 * t)
        sound = valve + 0.04 * grind * ramp(t / 0.14) + 0.097 * ring * np.exp(-18 * t)
        add(stem, contour(t, 0.004, 0.49) * sound, 0.4 - i * 0.18)


def score(bus, rng):
    # Bass, cello section, violas and two subdued horn voices. Each player has
    # independent bow speed, tuning and vibrato. Chord releases overlap the attacks.
    chords = (
        (0.0,  2.66, (38, 45, 50, 53, 57), 0.56),  # Dm
        (1.94, 4.54, (34, 41, 46, 50, 53), 0.67),  # Bb
        (3.82, 6.09, (36, 43, 48, 52, 55), 0.78),  # C
        (5.38, FIRE, (33, 40, 43, 50, 57), 0.91),  # A7sus4
        (FIRE, LENGTH, (38, 45, 50, 53, 57), 1.12),
    )
    for start, end, notes, strength in chords:
        stem, t = segment(bus, start, end)
        attack = 0.16 if start == FIRE else 0.64
        release = 0.15 if end == FIRE else (1.5 if end == LENGTH else 0.67)
        swell = strength * contour(t, attack, release)
        swell *= 0.81 + 0.19 * ramp(t / (end - start))
        for i, midi in enumerate(notes):
            hz = 440 * 2 ** ((midi - 69) / 12)
            center = (0, -0.32, 0.25, -0.54, 0.51)[i]
            gain = (0.142, 0.095, 0.079, 0.072, 0.064)[i]
            for side in (-1, 1):
                offset = rng.uniform(0, tau)
                vibrato = np.sin(tau * rng.uniform(4.1, 5.3) * t + offset)
                phase = tau * hz * t * (1 + side * 0.0016) + offset
                phase += (0.032 + 0.014 * i) * vibrato
                body = np.sin(phase) + 0.46 * np.sin(2 * phase + 0.3)
                bow = (0.27 * np.sin(3 * phase) + 0.18 * np.sin(4 * phase + 1.4)
                       + 0.105 * np.sin(5 * phase) + 0.052 * np.sin(7 * phase + 1.0))
                voice = body + bow * (swell if i >= 3 else 0.78)
                add(stem, gain * swell * voice * 0.65, center + (0.03 if i == 0 else 0.31) * side)

    # A high descending answer suspended above the engine and the last chord.
    for start, end, midi in ((1.03, 3.65, 62), (3.38, 5.88, 64), (5.57, FIRE, 62),
                             (7.39, 9.72, 69), (9.17, 10.93, 65), (10.4, 12.0, 62)):
        stem, t = segment(bus, start, end)
        phase = tau * 440 * 2 ** ((midi - 69) / 12) * t + 0.12 * np.sin(tau * 4.9 * t)
        add(stem, 0.053 * contour(t, 0.52, 0.62) * (np.sin(phase) + 0.24 * np.sin(3 * phase)), -0.17)


def carrier(bus, rng):
    stem, t = segment(bus, 5.5, FIRE)
    # Key "RC" as .-.  -.-. with an 880 Hz beat oscillator and short key clicks.
    unit, position = 0.071, 0.05
    key = np.zeros_like(t)
    for letter in (".-.", "-.-."):
        for mark in letter:
            duration = unit * (3 if mark == "-" else 1)
            key += ramp((t - position) / 0.005) * ramp((position + duration - t) / 0.006)
            position += duration + unit
        position += 2 * unit
    hiss = noise(rng, len(t), 810, 950)
    add(stem, key * (0.104 * np.sin(tau * 880 * t) + 0.014 * hiss), -0.18)
    # Integrate the frequency ramp to keep phase continuous through the sweep.
    x = t / (FIRE - 5.5)
    phase = tau * t * (60 + (220 - 60) * x * x / 3)
    charge = np.sin(phase) + 0.42 * np.sin(2 * phase) + 0.17 * np.sin(4 * phase)
    add(stem, 0.19 * ramp(x) * contour(t, 0.1, 0.068) * charge)
    for side in (-1, 1):
        rush = noise(rng, len(t), 190, 4300, pink=True)
        add(stem, 0.063 * x ** 3 * contour(t, 0.1, 0.035) * rush, side * 0.8)


def ignition(bus, rng):
    stem, t = segment(bus, FIRE, LENGTH)
    # A phase-continuous downward strike resolves to D1, below the sustained D2.
    root = 440 * 2 ** ((26 - 69) / 12)
    phase = tau * (root * t + 95 * 0.065 * (1 - np.exp(-t / 0.065)))
    strike = np.sin(phase) + 0.37 * np.sin(2 * phase) + 0.15 * np.sin(3 * phase)
    add(stem, 0.77 * strike * np.exp(-2.25 * t) * ramp(t / 0.004))
    rumble = noise(rng, len(t), 37, 165, pink=True)
    add(stem, 0.166 * rumble * np.exp(-1.19 * t) * ramp(t / 0.015))
    for side in (-1, 1):
        plasma = noise(rng, len(t), 1650, 11800, pink=True)
        flare = 0.139 * np.exp(-13 * t) + 0.036 * np.exp(-0.46 * t)
        add(stem, plasma * flare * ramp(t / 0.0015), side * 0.91)
        tone = tau * root * t * (1 + side * 0.0011)
        beam = (np.sin(4 * tone) + 0.62 * np.sin(6 * tone) + 0.39 * np.sin(12 * tone)
                + 0.23 * np.sin(16 * tone) + 0.16 * np.sin(24 * tone))
        add(stem, 0.085 * ramp(t / 0.095) * beam * np.exp(-0.33 * t), side * 0.6)


def reverb(bus):
    """Stereo Schroeder reverb with parallel feedback combs and serial all-pass diffusion."""
    wet = np.zeros_like(bus)
    for side, delays in enumerate(((1499, 1753, 2017, 2423), (1559, 1823, 2087, 2477))):
        source = 0.74 * bus[:, side] + 0.26 * bus[:, 1 - side]
        out = wet[:, side]
        for delay in delays:
            decay = 0.001 ** (delay / (RATE * 2.35))
            echo = np.zeros_like(source)
            for j in range(delay, COUNT, delay):
                k = min(j + delay, COUNT)
                echo[j:k] = source[j-delay:k-delay] + decay * echo[j-delay:k-delay]
            out += 0.25 * echo
        for delay in (463 + 16 * side, 179 + 12 * side):
            dry = out.copy()
            out[:] = -0.61 * dry
            for j in range(delay, COUNT, delay):
                k = min(j + delay, COUNT)
                out[j:k] += dry[j-delay:k-delay] + 0.61 * out[j-delay:k-delay]
        freq = np.fft.rfftfreq(COUNT, 1 / RATE)
        damping = (freq ** 2 / (freq ** 2 + 140 ** 2)) / (1 + (freq / 4900) ** 4)
        out[:] = np.fft.irfft(np.fft.rfft(out) * damping, n=COUNT)
    return wet


def synthesize():
    rng = np.random.default_rng(1971)
    mix = np.zeros((COUNT, 2))
    score(mix, rng)
    motors(mix, rng)
    carrier(mix, rng)
    ignition(mix, rng)
    mix += 0.33 * reverb(mix)
    wind(mix, rng)
    _, t = segment(mix, 0, LENGTH)
    mix = np.tanh(mix * 1.23) * contour(t, 0.15, 0.52)[:, None]
    peak = np.max(np.abs(mix))
    if not np.isfinite(peak) or peak <= 0:
        raise ValueError("Non-finite or silent master.")
    return np.rint(mix * (32767 * 10 ** (-1 / 20) / peak)).astype("<i2")


if __name__ == "__main__":
    pcm = synthesize()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUTPUT), "wb") as wav:
        wav.setparams((2, 2, RATE, COUNT, "NONE", "not compressed"))
        wav.writeframes(pcm.tobytes())
    peak_db = 20 * np.log10(np.max(np.abs(pcm.astype(float))) / 32767)
    print(f"{OUTPUT} | {COUNT / RATE:.2f}s | stereo {RATE} Hz, PCM16 | {peak_db:.3f} dBFS")
