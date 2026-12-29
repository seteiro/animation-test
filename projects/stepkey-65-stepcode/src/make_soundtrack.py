"""Deterministic, dependency-free soundtrack renderer for STEP-KEY 65.

Only Python's standard library, NumPy, and SciPy are used.  Every audible event
is scheduled at round(frame * 48000 / 24), with no timing jitter or external
audio.  Running this file writes the WAV, validates the encoded PCM, and writes
output/audio_report.json.
"""
from __future__ import annotations

import hashlib
import json
import math
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, lfilter, sosfilt, sosfiltfilt

if __package__:
    from . import film_spec as spec
else:
    import film_spec as spec


PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
WAV_PATH = OUTPUT_DIR / "stepkey65_24s.wav"
REPORT_PATH = OUTPUT_DIR / "audio_report.json"

SAMPLE_RATE = 48_000
DURATION_SECONDS = float(spec.DURATION_SECONDS)
EXPECTED_FRAMES = int(round(DURATION_SECONDS * SAMPLE_RATE))
SAMPLES_PER_FRAME = SAMPLE_RATE // spec.FPS
PCM_FULL_SCALE = 32_768.0
TARGET_PEAK_DBFS = -2.0
TARGET_PEAK_CODE = int(round(PCM_FULL_SCALE * 10.0 ** (TARGET_PEAK_DBFS / 20.0)))
BANDS = ((20, 120), (120, 500), (500, 2000), (2000, 10000))

# Dm9, Bbmaj7, Fmaj9, Dm9: one frozen harmony per shot.
SHOT_CHORDS = (
    (38, 45, 50, 53, 57, 60, 64),
    (34, 41, 46, 50, 53, 57, 60),
    (41, 48, 53, 57, 60, 64, 67),
    (38, 45, 50, 53, 57, 60, 64),
)


def frame_sample(frame: int) -> int:
    """Return the exact PCM sample for a film frame (frame / 24)."""
    return int(round(frame * SAMPLE_RATE / spec.FPS))


def midi_hz(note: int) -> float:
    return 440.0 * 2.0 ** ((note - 69) / 12.0)


def pan_gains(pan: float) -> tuple[float, float]:
    angle = (float(np.clip(pan, -1.0, 1.0)) + 1.0) * math.pi / 4.0
    return math.cos(angle), math.sin(angle)


def add_mono(bus: np.ndarray, start: int, signal: np.ndarray,
             gain: float = 1.0, pan: float = 0.0) -> None:
    start = max(0, int(start))
    if start >= len(bus):
        return
    count = min(len(signal), len(bus) - start)
    left, right = pan_gains(pan)
    bus[start:start + count, 0] += signal[:count] * gain * left
    bus[start:start + count, 1] += signal[:count] * gain * right


def add_mono_moving(bus: np.ndarray, start: int, signal: np.ndarray,
                    gain: float, pan_start: float, pan_end: float) -> None:
    start = max(0, int(start))
    if start >= len(bus):
        return
    count = min(len(signal), len(bus) - start)
    pan = np.linspace(pan_start, pan_end, count, dtype=np.float64)
    angle = (np.clip(pan, -1.0, 1.0) + 1.0) * math.pi / 4.0
    left, right = np.cos(angle), np.sin(angle)
    bus[start:start + count, 0] += signal[:count] * gain * left
    bus[start:start + count, 1] += signal[:count] * gain * right


def filtered_noise(rng: np.random.Generator, count: int, low: float,
                   high: float, order: int = 3) -> np.ndarray:
    noise = rng.standard_normal(count)
    sos = butter(order, (low, high), btype="bandpass",
                 fs=SAMPLE_RATE, output="sos")
    return sosfilt(sos, noise)


def edge_envelope(t: np.ndarray, duration: float, attack: float,
                  release: float) -> np.ndarray:
    rise = np.sin(0.5 * math.pi * np.clip(t / attack, 0.0, 1.0)) ** 2
    fall = np.sin(0.5 * math.pi *
                  np.clip((duration - t) / release, 0.0, 1.0)) ** 2
    return rise * fall


def add_synth_bed(bus: np.ndarray) -> None:
    """Layer a slow, airy low pad with one harmony per shot."""
    for chord_index, (notes, shot) in enumerate(
            zip(SHOT_CHORDS, spec.SHOT_RANGES)):
        first_frame, last_frame = shot
        overlap = int(0.6 * SAMPLE_RATE)
        start = (0 if first_frame == spec.FRAME_START
                 else max(0, frame_sample(first_frame) - overlap))
        end = min(frame_sample(last_frame + 1) + overlap, EXPECTED_FRAMES)
        count = end - start
        t = np.arange(count, dtype=np.float64) / SAMPLE_RATE
        duration = count / SAMPLE_RATE
        envelope = edge_envelope(t, duration, 0.9, 1.2)

        for voice_index, note in enumerate(notes):
            frequency = midi_hz(note)
            phase_zero = 0.37 * chord_index + 0.61 * voice_index
            vibrato = 0.045 * np.sin(
                2.0 * math.pi * (0.11 + 0.013 * voice_index) * t + phase_zero)
            phase = 2.0 * math.pi * frequency * t + vibrato
            low_detune = 2.0 ** (-1.8 / 1200.0)
            high_detune = 2.0 ** (1.8 / 1200.0)
            voice = (0.62 * np.sin(phase * low_detune)
                     + 0.38 * np.sin(phase * high_detune + 0.2)
                     + 0.14 * np.sin(2.0 * phase + 0.4)
                     + 0.045 * np.sin(3.0 * phase + 0.8))
            drift = 0.88 + 0.12 * np.sin(
                2.0 * math.pi * (0.045 + 0.009 * voice_index) * t + phase_zero)
            pan = -0.32 + 0.64 * voice_index / max(1, len(notes) - 1)
            add_mono(bus, start, voice * envelope * drift, 0.020, pan)

    # Quiet, decorrelated air keeps the low pad from sounding sterile.
    t = np.arange(EXPECTED_FRAMES, dtype=np.float64) / SAMPLE_RATE
    envelope = edge_envelope(t, DURATION_SECONDS, 0.08, 0.8)
    for channel in range(2):
        rng = np.random.default_rng(0x65A1B2C3 + channel)
        air = filtered_noise(rng, EXPECTED_FRAMES, 1400.0, 7200.0)
        air /= math.sqrt(float(np.mean(air * air)))
        movement = 0.72 + 0.28 * np.sin(
            2.0 * math.pi * (0.061 + 0.007 * channel) * t + channel)
        bus[:, channel] += air * envelope * movement * 0.0022


def add_power_rise(bus: np.ndarray) -> None:
    start = frame_sample(spec.LED_WAVE_START)
    end = frame_sample(spec.LED_WAVE_END)
    rise_duration = (end - start) / SAMPLE_RATE
    count = end - start + int(0.28 * SAMPLE_RATE)
    t = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    progress = np.clip(t / rise_duration, 0.0, 1.0)
    phase = 2.0 * math.pi * (95.0 * t
                             + 0.5 * (145.0 / rise_duration) * t * t)
    after = t > rise_duration
    phase[after] = (2.0 * math.pi * (95.0 * rise_duration
                                    + 0.5 * 145.0 * rise_duration)
                    + 2.0 * math.pi * 240.0 * (t[after] - rise_duration))
    envelope = np.sin(0.5 * math.pi * progress) ** 2
    envelope *= np.exp(-np.maximum(t - rise_duration, 0.0) / 0.09)
    rng = np.random.default_rng(0x316385)
    air = filtered_noise(rng, count, 900.0, 6000.0)
    air /= math.sqrt(float(np.mean(air * air)))
    signal = (0.55 * np.sin(phase) + 0.18 * np.sin(2.0 * phase)
              + 0.07 * np.sin(3.0 * phase) + 0.08 * air)
    add_mono(bus, start, signal * envelope, 0.05, 0.0)


def add_ratchet_tick(bus: np.ndarray, frame: int, pan: float,
                     frequency: float, seed: int) -> None:
    count = int(0.13 * SAMPLE_RATE)
    t = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    rng = np.random.default_rng(seed)
    click = filtered_noise(rng, count, 3200.0, 13000.0, order=2)
    click /= max(1e-12, float(np.max(np.abs(click))))
    signal = 0.56 * click * np.exp(-t / 0.0016)
    for ratio, amplitude, decay in (
            (1.0, 0.62, 0.022), (1.43, 0.36, 0.017),
            (2.17, 0.20, 0.011), (3.11, 0.09, 0.008)):
        signal += amplitude * np.sin(2.0 * math.pi * frequency * ratio * t) \
            * (1.0 - np.exp(-t / 0.0003)) * np.exp(-t / decay)
    for ratio, amplitude, decay in (
            (2.73, 0.18, 0.006), (4.17, 0.10, 0.004),
            (5.93, 0.055, 0.003)):
        signal += amplitude * np.sin(2.0 * math.pi * frequency * ratio * t) \
            * (1.0 - np.exp(-t / 0.00012)) * np.exp(-t / decay)
    add_mono(bus, frame_sample(frame), signal, 0.110, pan)


def add_ratchet_motor(bus: np.ndarray, frames: tuple[int, ...],
                      pan: float, seed: int) -> None:
    start = frame_sample(frames[0])
    end = frame_sample(frames[-1])
    count = end - start + 1
    t = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    rng = np.random.default_rng(seed)
    motor = filtered_noise(rng, count, 140.0, 1100.0)
    motor /= math.sqrt(float(np.mean(motor * motor)))
    envelope = edge_envelope(t, count / SAMPLE_RATE, 0.02, 0.03)
    tremolo = 0.55 + 0.45 * (0.5 + 0.5 * np.sin(2.0 * math.pi * 24.0 * t))
    add_mono(bus, start, motor * envelope * tremolo, 0.0035, pan)


def add_thock(bus: np.ndarray, frame: int, pan: float, seed: int,
              pitch: float = 1.0, gain: float = 0.14,
               hero: bool = False, pan_drift: float = 0.0) -> None:
    """A woody impact with an immediate click and a delayed cap clack."""
    duration = 0.62 if hero else 0.19
    count = int(duration * SAMPLE_RATE)
    t = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    rng = np.random.default_rng(seed)
    click = filtered_noise(rng, count, 1300.0, 9500.0, order=2)
    click /= max(1e-12, float(np.max(np.abs(click))))

    if hero:
        f_start, f_end, pitch_tau, decay = 128.0, 62.0, 0.028, 0.16
        click_gain, body_gain = 0.16, 1.0
        phase = 2.0 * math.pi * (
            f_end * t + (f_start - f_end) * pitch_tau
            * (-np.expm1(-t / pitch_tau)))
        attack = 1.0 - np.exp(-t / 0.0007)
        signal = body_gain * np.sin(phase) * attack * np.exp(-t / decay)
        signal += 0.26 * np.sin(2.01 * phase) \
            * np.exp(-t / (decay * 0.55))
    else:
        click_gain, body_gain = 0.42, 0.86
        f_end = 150.0 * pitch
        attack = 1.0 - np.exp(-t / 0.0011)
        signal = np.zeros_like(t)
        for mode_index, (frequency, amplitude, mode_decay,
                         phase_zero) in enumerate((
                (198.0, 1.00, 0.072, 0.0),
                (268.0, 0.44, 0.052, 0.35),
                (344.0, 0.24, 0.036, 0.80),
                (402.0, 0.11, 0.024, 1.20))):
            mode_frequency = frequency * pitch
            settle = 0.012 * (-np.expm1(-t / 0.018))
            mode_phase = 2.0 * math.pi * mode_frequency * (t - settle)
            mode_phase += phase_zero + 0.018 * mode_index
            detune = 2.0 ** (-0.7 / 1200.0)
            mode = (0.68 * np.sin(mode_phase)
                    + 0.32 * np.sin(mode_phase * detune + 0.15))
            signal += body_gain * amplitude * mode * attack \
                * np.exp(-t / mode_decay)

    delay = 0.008 if hero else 0.0065
    delayed_t = np.maximum(t - delay, 0.0)
    clack_envelope = np.where(
        t >= delay, (1.0 - np.exp(-delayed_t / 0.0002))
        * np.exp(-delayed_t / 0.0035), 0.0)
    signal += click_gain * click * (1.0 - np.exp(-t / 0.00025)) \
        * np.exp(-t / 0.0038)
    signal += 0.42 * click * clack_envelope
    signal += 0.16 * np.sin(2.0 * math.pi * 1780.0 * pitch * t) \
        * clack_envelope
    if not hero:
        for ratio, amplitude, mode_decay in (
                (2.7, 0.18, 0.022), (4.3, 0.12, 0.012),
                (6.8, 0.07, 0.008)):
            signal += amplitude * np.sin(2.0 * math.pi * f_end * ratio * t) \
                * attack * np.exp(-t / mode_decay)
    add_mono_moving(bus, frame_sample(frame), signal, gain, pan,
                    float(np.clip(pan + pan_drift, -1.0, 1.0)))


def add_pcb_thud(bus: np.ndarray) -> None:
    count = int(0.8 * SAMPLE_RATE)
    t = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    phase = 2.0 * math.pi * (
        43.0 * t + (78.0 - 43.0) * 0.035 * (-np.expm1(-t / 0.035)))
    attack = 1.0 - np.exp(-t / 0.0012)
    signal = np.sin(phase) * attack * np.exp(-t / 0.22)
    signal += 0.30 * np.sin(2.0 * math.pi * 43.0 * t) * np.exp(-t / 0.34)
    signal += 0.14 * np.sin(2.0 * math.pi * 50.0 * t) * np.exp(-t / 0.28)
    for frequency, amplitude, decay in (
            (186.0, 0.16, 0.085), (327.0, 0.10, 0.055),
            (591.0, 0.05, 0.032)):
        signal += amplitude * np.sin(2.0 * math.pi * frequency * t) \
            * attack * np.exp(-t / decay)
    rng = np.random.default_rng(0x170CB)
    impact = filtered_noise(rng, count, 90.0, 1800.0)
    impact /= max(1e-12, float(np.max(np.abs(impact))))
    signal += 0.18 * impact * np.exp(-t / 0.018)
    add_mono(bus, frame_sample(spec.PCB_LAND_END), signal, 0.55, 0.0)


def add_keycap_events(bus: np.ndarray) -> None:
    if len(spec.KEYCAP_LAND_FRAMES) != 66 or len(spec.GLASS_KEYS) != 66:
        raise ValueError("film_spec must provide exactly 66 keycap land events")
    positions = [key.x for key in spec.GLASS_KEYS]
    left, right = min(positions), max(positions)
    for index, key in enumerate(spec.DIAGONAL_KEYS):
        rng = np.random.default_rng(0x650000 + index)
        pitch = float(rng.uniform(0.975, 1.025))
        pan = -0.62 + 1.24 * (key.x - left) / (right - left)
        travel = -0.10 + 0.20 * index / (len(spec.DIAGONAL_KEYS) - 1)
        pan = float(np.clip(pan + travel, -0.90, 0.90))
        gain = 0.14 * float(rng.uniform(0.92, 1.08))
        add_thock(bus, spec.KEYCAP_LAND_FRAMES[key.uid], pan,
                   0xC1AC000 + index, pitch=pitch, gain=gain,
                   pan_drift=0.045)


def add_knob_sequences(bus: np.ndarray) -> list[dict]:
    steps = tuple(spec.KNOB_STEP_FRAMES)
    split = len(steps) // 2 + 1
    sequences = (
        (steps[:split], -0.32, 1040.0, 0x368001),
        (steps[split:], 0.32, 1240.0, 0x436002),
    )
    metadata = []
    for frames, pan, frequency, seed in sequences:
        for index, frame in enumerate(frames):
            add_ratchet_tick(bus, frame, pan, frequency, seed + index)
        add_ratchet_motor(bus, frames, pan, seed + 100)
        metadata.append({"frames": list(frames), "pan": pan})
    return metadata


def add_chord_tail(bus: np.ndarray) -> None:
    """Warm Dm9 harmonic decay with deterministic stereo room taps."""
    start = frame_sample(spec.HERO_PRESS_BOTTOM)
    count = EXPECTED_FRAMES - start
    t = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    duration = count / SAMPLE_RATE
    envelope = (1.0 - np.exp(-t / 0.08)) * np.exp(-t / 7.5)
    envelope *= np.sin(0.5 * math.pi *
                       np.clip((duration - t) / 0.8, 0.0, 1.0)) ** 2
    dry = np.zeros((count, 2), dtype=np.float64)

    for voice_index, note in enumerate(SHOT_CHORDS[-1]):
        frequency = midi_hz(note)
        phase_zero = 0.29 * voice_index
        phase = 2.0 * math.pi * frequency * t
        voice = np.zeros(count, dtype=np.float64)
        for harmonic, amplitude in enumerate((1.0, 0.28, 0.12, 0.045), start=1):
            partial_envelope = np.exp(-t * (0.65 + 0.32 * harmonic))
            voice += amplitude * np.sin(harmonic * phase + phase_zero) \
                * partial_envelope
        voice += 0.24 * np.sin(phase * 2.0 ** (1.7 / 1200.0) + 0.3)
        voice *= envelope
        pan = -0.28 + 0.56 * voice_index / (len(SHOT_CHORDS[-1]) - 1)
        left, right = pan_gains(pan)
        dry[:, 0] += voice * left * 0.028
        dry[:, 1] += voice * right * 0.028

    tail = dry.copy()
    for index, (delay, gain) in enumerate((
            (0.113, 0.14), (0.187, 0.11), (0.293, 0.08),
            (0.431, 0.055), (0.613, 0.035), (0.877, 0.02))):
        offset = int(round(delay * SAMPLE_RATE))
        if index % 2:
            tail[offset:, 0] += dry[:-offset, 1] * gain
            tail[offset:, 1] += dry[:-offset, 0] * gain
        else:
            tail[offset:, 0] += dry[:-offset, 0] * gain
            tail[offset:, 1] += dry[:-offset, 1] * gain
    tail *= np.sin(0.5 * math.pi *
                   np.clip((duration - t) / 0.8, 0.0, 1.0))[:, None] ** 2
    bus[start:] += tail


def add_confirmation_tail(bus: np.ndarray) -> None:
    """Add a restrained sub confirmation at the f504 Enter bottom/rebound."""
    start = frame_sample(spec.HERO_PRESS_BOTTOM)
    count = EXPECTED_FRAMES - start
    t = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    attack = 1.0 - np.exp(-t / 0.012)
    phase = 2.0 * math.pi * (
        46.0 * t + (68.0 - 46.0) * 0.028 * (-np.expm1(-t / 0.028)))
    signal = 0.72 * np.sin(phase) * attack * np.exp(-t / 0.42)
    signal += 0.26 * np.sin(2.0 * math.pi * 92.0 * t + 0.2) \
        * attack * np.exp(-t / 0.24)
    signal += 0.10 * np.sin(2.0 * math.pi * 138.0 * t + 0.5) \
        * attack * np.exp(-t / 0.16)
    add_mono(bus, start, signal, 0.18, 0.0)


def synthesize() -> tuple[np.ndarray, dict]:
    bus = np.zeros((EXPECTED_FRAMES, 2), dtype=np.float64)
    add_synth_bed(bus)
    add_power_rise(bus)
    add_pcb_thud(bus)
    add_keycap_events(bus)
    knob_metadata = add_knob_sequences(bus)

    positions = [key.x for key in spec.KEYS]
    left, right = min(positions), max(positions)
    hero_pan = -0.62 + 1.24 * (spec.HERO_KEY.x - left) / (right - left)
    add_thock(bus, spec.HERO_PRESS_START, hero_pan, 0x496000,
              pitch=0.94, gain=0.55, hero=True)
    add_thock(bus, spec.HERO_PRESS_BOTTOM, hero_pan, 0x504000,
              pitch=0.90, gain=0.28)
    add_confirmation_tail(bus)
    add_chord_tail(bus)

    # Guarantee click-free boundaries without shifting any scheduled event.
    fade_in = int(0.01 * SAMPLE_RATE)
    fade_out = int(0.04 * SAMPLE_RATE)
    bus[:fade_in] *= np.sin(
        np.linspace(0.0, 0.5 * math.pi, fade_in))[:, None] ** 2
    bus[-fade_out:] *= np.sin(
        np.linspace(0.5 * math.pi, 0.0, fade_out))[:, None] ** 2

    metadata = {
        "timing": "frame / 24",
        "samples_per_frame": SAMPLES_PER_FRAME,
        "pcb_magnetic_thud_frame": spec.PCB_LAND_END,
        "keycap_click_clack_events": len(spec.KEYCAP_LAND_FRAMES),
        "keycap_frame_range": [min(spec.KEYCAP_LAND_FRAMES.values()),
                               max(spec.KEYCAP_LAND_FRAMES.values())],
        "power_rise_frames": [spec.LED_WAVE_START, spec.LED_WAVE_END],
        "knob_ratchet_sequences": knob_metadata,
        "hero_enter_frame": spec.HERO_PRESS_START,
        "hero_rebound_frame": spec.HERO_PRESS_BOTTOM,
        "warm_chord_tail_start_frame": spec.HERO_PRESS_BOTTOM,
    }
    return bus, metadata


def encode_pcm(mix: np.ndarray) -> np.ndarray:
    peak = float(np.max(np.abs(mix)))
    if not math.isfinite(peak) or peak <= 0.0:
        raise ValueError("synthesis produced no finite nonzero audio")
    pcm = np.rint(mix * (TARGET_PEAK_CODE / peak)).astype("<i2")
    if int(np.max(np.abs(pcm.astype(np.int32)))) != TARGET_PEAK_CODE:
        raise AssertionError("PCM peak did not land on the -2 dBFS target code")
    return pcm


def write_wav(path: Path, pcm: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.setcomptype("NONE", "not compressed")
        wav.writeframes(pcm.tobytes())


def read_wav(path: Path) -> tuple:
    with wave.open(str(path), "rb") as wav:
        params = wav.getparams()
        raw = wav.readframes(params.nframes)
    pcm = np.frombuffer(raw, dtype="<i2").reshape(-1, params.nchannels)
    return params, pcm


def measure_band_energy(pcm: np.ndarray, low: int, high: int) -> dict:
    sos = butter(4, (low, high), btype="bandpass",
                 fs=SAMPLE_RATE, output="sos")
    filtered = sosfiltfilt(sos, pcm.astype(np.float64), axis=0)
    energy = float(np.sum(filtered * filtered))
    rms = math.sqrt(energy / pcm.size)
    return {
        "low_hz": low,
        "high_hz": high,
        "energy": energy,
        "rms_dbfs": 20.0 * math.log10(rms / PCM_FULL_SCALE),
    }


def measure_loudness(pcm: np.ndarray) -> dict:
    """Measure BS.1770-style gated integrated loudness for stereo PCM."""
    audio = pcm.astype(np.float64) / PCM_FULL_SCALE
    shelf_b = (1.53512485958697, -2.69169618940638, 1.19839281085285)
    shelf_a = (1.0, -1.69065929318241, 0.73248077421585)
    highpass_b = (1.0, -2.0, 1.0)
    highpass_a = (1.0, -1.99004745483398, 0.99007225036621)
    weighted = lfilter(shelf_b, shelf_a, audio, axis=0)
    weighted = lfilter(highpass_b, highpass_a, weighted, axis=0)

    block = int(round(0.4 * SAMPLE_RATE))
    step = int(round(0.1 * SAMPLE_RATE))
    powers = np.array([
        float(np.sum(np.mean(weighted[start:start + block] ** 2, axis=0)))
        for start in range(0, len(weighted) - block + 1, step)
    ], dtype=np.float64)
    absolute_gate = 10.0 ** ((-70.0 + 0.691) / 10.0)
    absolute_pass = powers[powers > absolute_gate]
    if absolute_pass.size == 0:
        integrated_lufs = -math.inf
    else:
        absolute_lufs = -0.691 + 10.0 * math.log10(
            float(np.mean(absolute_pass)))
        relative_gate = 10.0 ** ((absolute_lufs - 10.0 + 0.691) / 10.0)
        gated = powers[powers > relative_gate]
        integrated_lufs = -0.691 + 10.0 * math.log10(
            float(np.mean(gated)))

    rms = math.sqrt(float(np.mean(audio * audio)))
    weighted_rms = math.sqrt(float(np.mean(weighted * weighted)))
    return {
        "integrated_lufs": integrated_lufs,
        "rms_dbfs": 20.0 * math.log10(rms),
        "k_weighted_rms_dbfs": 20.0 * math.log10(weighted_rms),
        "gating": "BS.1770 400 ms / 100 ms, -70 LUFS absolute, -10 LU relative",
    }


def validate_wav(path: Path, events: dict) -> dict:
    """Measure the encoded file, not the pre-quantization floating mix."""
    params, pcm = read_wav(path)
    duration = params.nframes / params.framerate
    bit_depth = params.sampwidth * 8
    peak_code = int(np.max(np.abs(pcm.astype(np.int32))))
    peak_dbfs = 20.0 * math.log10(peak_code / PCM_FULL_SCALE)
    clipped = int(np.count_nonzero(np.abs(pcm.astype(np.int32)) >= 32767))
    total_energy = float(np.sum(pcm.astype(np.float64) ** 2))
    loudness = measure_loudness(pcm)

    checks = []

    def check(name: str, passed: bool, measured, expected) -> None:
        checks.append({"name": name, "passed": bool(passed),
                       "measured": measured, "expected": expected})

    check("duration_seconds", params.nframes == EXPECTED_FRAMES
          and math.isclose(duration, DURATION_SECONDS, rel_tol=0.0,
                           abs_tol=1e-12), duration, DURATION_SECONDS)
    check("sample_rate_hz", params.framerate == SAMPLE_RATE,
          params.framerate, SAMPLE_RATE)
    check("channels", params.nchannels == 2, params.nchannels, 2)
    check("bit_depth", bit_depth == 16, bit_depth, 16)
    check("pcm_encoding", params.comptype == "NONE", params.comptype, "NONE")
    check("peak_dbfs", abs(peak_dbfs - TARGET_PEAK_DBFS) <= 0.001,
          peak_dbfs, TARGET_PEAK_DBFS)
    check("clipped_samples", clipped == 0, clipped, 0)
    check("integrated_loudness_lufs",
          math.isfinite(loudness["integrated_lufs"])
          and -50.0 <= loudness["integrated_lufs"] <= -5.0,
          loudness["integrated_lufs"], "finite and -50 to -5 LUFS")
    check("rms_loudness_dbfs",
          math.isfinite(loudness["rms_dbfs"])
          and -60.0 <= loudness["rms_dbfs"] <= -1.0,
          loudness["rms_dbfs"], "finite and -60 to -1 dBFS")

    band_energy = []
    for low, high in BANDS:
        measurement = measure_band_energy(pcm, low, high)
        measurement["energy_percent"] = 100.0 * measurement["energy"] / total_energy
        band_energy.append(measurement)
        name = f"band_{low}_{high}_hz_energy"
        check(name, math.isfinite(measurement["energy"])
              and measurement["energy"] > 0.0,
              measurement["energy"], "finite and > 0")

    failures = sum(not item["passed"] for item in checks)
    return {
        "file": str(path.relative_to(PROJECT_ROOT)),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "duration_seconds": duration,
        "sample_rate_hz": params.framerate,
        "channels": params.nchannels,
        "bit_depth": bit_depth,
        "pcm_encoding": "PCM_S16LE",
        "frame_count": params.nframes,
        "peak_dbfs": peak_dbfs,
        "peak_pcm_value": peak_code,
        "target_peak_dbfs": TARGET_PEAK_DBFS,
        "clipped_samples": clipped,
        "loudness": loudness,
        "band_energy": band_energy,
        "events": events,
        "checks": checks,
        "failures": failures,
    }


def print_report(report: dict) -> None:
    for item in report["checks"]:
        status = "PASS" if item["passed"] else "FAIL"
        print(f"{status} {item['name']}: {item['measured']} "
              f"(expected {item['expected']})")
    for band in report["band_energy"]:
        print(f"BAND {band['low_hz']}-{band['high_hz']} Hz: "
              f"energy={band['energy']:.9e}, "
              f"RMS={band['rms_dbfs']:.3f} dBFS, "
              f"share={band['energy_percent']:.3f}%")
    print(f"LOUDNESS: integrated={report['loudness']['integrated_lufs']:.3f} "
          f"LUFS, RMS={report['loudness']['rms_dbfs']:.3f} dBFS")
    print(f"SELF-CHECK: {report['failures']} FAIL")


def main() -> int:
    mix, events = synthesize()
    pcm = encode_pcm(mix)
    write_wav(WAV_PATH, pcm)
    report = validate_wav(WAV_PATH, events)
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {WAV_PATH}")
    print(f"Wrote {REPORT_PATH}")
    print_report(report)
    return 0 if report["failures"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
