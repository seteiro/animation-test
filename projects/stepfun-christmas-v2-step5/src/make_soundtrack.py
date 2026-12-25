#!/usr/bin/env python3
# =============================================================================
# V2-AUDIO-02 — 《抢救金勾大作战》v2 动作喜剧版 30 秒原创配乐 + Foley
# 100% Python 标准库合成；无第三方音频库、无外部采样。
# 唯一读取契约：film_spec.py；唯一音频产出：film_spec.SOUNDTRACK_WAV。
# =============================================================================

import array
import math
import os
import random
import struct
import sys
import wave

# 必须在 import film_spec 之前设置，避免生成 src/__pycache__/film_spec*.pyc。
sys.dont_write_bytecode = True
import film_spec


# ----------------------------------------------------------------------------
# 0. 冻结规格、全局常量与唯一帧时间源
# ----------------------------------------------------------------------------
SR = 48000
FPS = film_spec.FPS
FRAME_START = film_spec.FRAME_START
FRAME_END = film_spec.FRAME_END
DURATION = (FRAME_END - FRAME_START + 1) / float(FPS)
N = int(round(DURATION * SR))
TAU = 2.0 * math.pi

assert FPS == 24
assert FRAME_START == 1 and FRAME_END == 720
assert N == 1440000 and abs(DURATION - 30.0) < 1e-12
assert struct.calcsize("h") == 2
assert os.path.abspath(film_spec.SOUNDTRACK_WAV) == os.path.abspath(
    "output/stepfun_christmas_v2_30s.wav"
)

BEAT_TIMES = {key: film_spec.beat_time(key) for key in film_spec.KEY_BEATS}


def bt(frame_or_key):
    return film_spec.beat_time(frame_or_key)


def db(value):
    return 20.0 * math.log10(max(value, 1e-15))


def midi_hz(midi):
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


# 通用音色使用波表；终曲主旋律改用逐样本精确相位累加，避免波表量化音高。
TABLE_BITS = 16
TABLE_SIZE = 1 << TABLE_BITS
TABLE_MASK = TABLE_SIZE - 1


def make_table(partials):
    norm = sum(abs(amp) for _, amp in partials)
    table = array.array("d", [0.0]) * TABLE_SIZE
    for i in range(TABLE_SIZE):
        phase = TAU * i / TABLE_SIZE
        value = 0.0
        for ratio, amp in partials:
            value += amp * math.sin(phase * ratio)
        table[i] = value / norm
    return table


WAVES = {
    "sine": make_table(((1.0, 1.0),)),
    "pizz": make_table(((1.0, 1.0), (2.0, 0.30), (3.0, 0.15), (4.0, 0.06))),
    "celesta": make_table(((1.0, 1.0), (2.0, 0.34), (3.0, 0.17),
                           (4.0, 0.09), (6.0, 0.035))),
    "harp": make_table(((1.0, 1.0), (2.0, 0.45), (3.0, 0.22),
                        (4.0, 0.12), (5.0, 0.06))),
    "chime": make_table(((1.0, 1.0), (2.0, 0.55), (3.0, 0.25),
                         (4.0, 0.18), (5.0, 0.10), (6.0, 0.07))),
    "pad": make_table(((1.0, 1.0), (2.0, 0.38), (3.0, 0.18),
                       (4.0, 0.10), (5.0, 0.055), (6.0, 0.03))),
    "strings": make_table(((1.0, 1.0), (2.0, 0.50), (3.0, 0.28),
                           (4.0, 0.16), (5.0, 0.09), (7.0, 0.04))),
    "brass": make_table(((1.0, 1.0), (2.0, 0.64), (3.0, 0.42),
                         (4.0, 0.24), (5.0, 0.13), (6.0, 0.07))),
    "bass": make_table(((1.0, 1.0), (2.0, 0.22), (3.0, 0.08))),
    "marimba": make_table(((1.0, 1.0), (2.0, 0.12), (4.0, 0.05))),
    "organ": make_table(((1.0, 1.0), (2.0, 0.50), (3.0, 0.25),
                         (4.0, 0.12), (6.0, 0.06))),
    "charge": make_table(((1.0, 1.0), (2.0, 0.60), (3.0, 0.40),
                          (4.0, 0.25), (5.0, 0.15), (6.0, 0.10))),
    "crystal": make_table(((1.0, 1.0), (2.0, 0.42), (3.0, 0.31),
                           (4.0, 0.22), (6.0, 0.12), (8.0, 0.05))),
}


def new_bus():
    return array.array("d", [0.0]) * N, array.array("d", [0.0]) * N


def pan_gains(pan):
    angle = (max(-1.0, min(1.0, pan)) + 1.0) * math.pi * 0.25
    return math.cos(angle), math.sin(angle)


def add_note(bus, start, midi, dur, amp, pan=0.0, timbre="celesta",
             attack=0.006, release=0.08, decay=2.8, phase0=0):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, max(0, int(round(dur * SR))))
    if count <= 0 or i0 >= N:
        return
    table = WAVES[timbre]
    inc = int(round(midi_hz(midi) * TABLE_SIZE / SR)) & TABLE_MASK
    phase = phase0 & TABLE_MASK
    gl, gr = pan_gains(pan)
    attack_n = max(1, min(count, int(attack * SR)))
    release_n = max(1, min(count - attack_n, int(release * SR)))
    decay_step = math.exp(-max(0.0, decay) / SR)
    env = 1.0
    a, b = amp * gl, amp * gr
    for j in range(count):
        if j < attack_n:
            shape = j / float(attack_n)
        elif j >= count - release_n:
            shape = (count - j) / float(release_n)
        else:
            shape = 1.0
        value = table[phase] * shape * env
        left[i0 + j] += value * a
        right[i0 + j] += value * b
        phase = (phase + inc) & TABLE_MASK
        env *= decay_step


def add_exact_note(bus, start, midi, dur, amp, pan=0.0,
                   attack=0.004, release=0.04, decay=0.9, harmonic=0.10):
    """终曲专用：双精度相位累加，基频严格等于 midi_hz(midi)。"""
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, max(0, int(round(dur * SR))))
    if count <= 0 or i0 >= N:
        return
    freq = midi_hz(midi)
    gl, gr = pan_gains(pan)
    phase = 0.0
    attack_n = max(1, min(count, int(attack * SR)))
    release_n = max(1, min(count - attack_n, int(release * SR)))
    decay_step = math.exp(-max(0.0, decay) / SR)
    env = 1.0
    a, b = amp * gl, amp * gr
    for j in range(count):
        if j < attack_n:
            shape = j / float(attack_n)
        elif j >= count - release_n:
            shape = (count - j) / float(release_n)
        else:
            shape = 1.0
        value = (math.sin(TAU * phase) + harmonic * math.sin(TAU * 2.0 * phase))
        value *= shape * env
        left[i0 + j] += value * a
        right[i0 + j] += value * b
        phase += freq / SR
        if phase >= 1.0:
            phase -= math.floor(phase)
        env *= decay_step


def add_chord(bus, start, dur, notes, amp, timbre="pad", spread=0.5,
              attack=0.08, release=0.20, decay=0.15):
    if not notes:
        return
    for index, note in enumerate(notes):
        pan = 0.0 if len(notes) == 1 else -spread + 2.0 * spread * index / (len(notes) - 1)
        add_note(bus, start, note, dur, amp, pan, timbre,
                 attack, release, decay, phase0=index * 977)


def add_gliss(bus, start, dur, f0, f1, amp, pan0=0.0, pan1=0.0,
              timbre="sine", attack=0.02, release=0.08, vibrato=0.0,
              wobble=0.0):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, max(0, int(round(dur * SR))))
    if count <= 0 or i0 >= N or f0 <= 0 or f1 <= 0:
        return
    table = WAVES[timbre]
    ratio_step = math.exp(math.log(f1 / f0) / max(1, count - 1))
    freq = f0
    phase = 0.0
    attack_n = max(1, min(count, int(attack * SR)))
    release_n = max(1, min(count - attack_n, int(release * SR)))
    for j in range(count):
        u = j / float(max(1, count - 1))
        if j < attack_n:
            shape = j / float(attack_n)
        elif j >= count - release_n:
            shape = (count - j) / float(release_n)
        else:
            shape = 1.0
        vib = 1.0 + vibrato * math.sin(TAU * 5.2 * j / SR)
        vib *= 1.0 + wobble * math.sin(TAU * 11.0 * j / SR)
        phase += freq * vib / SR
        if phase >= 1.0:
            phase -= math.floor(phase)
        idx = int(phase * TABLE_SIZE) & TABLE_MASK
        pan = pan0 + (pan1 - pan0) * u
        gl, gr = pan_gains(pan)
        value = table[idx] * shape * amp
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr
        freq *= ratio_step


def add_noise_sweep(bus, start, dur, amp, pan0=0.0, pan1=0.0, seed=1,
                    bright=0.22, dark=0.035, power=1.4):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, max(0, int(round(dur * SR))))
    if count <= 0 or i0 >= N:
        return
    rng = random.Random(seed)
    fast = slow = 0.0
    denom = float(max(1, count - 1))
    for j in range(count):
        u = j / denom
        white = rng.uniform(-1.0, 1.0)
        fast += bright * (white - fast)
        slow += dark * (white - slow)
        shape = math.sin(math.pi * u) ** power
        value = (fast - slow) * shape * amp
        pan = pan0 + (pan1 - pan0) * u
        gl, gr = pan_gains(pan)
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr


def add_pop(bus, start, amp=0.22, pan=0.0, seed=7, dur=0.36):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, int(dur * SR))
    if count <= 0:
        return
    rng = random.Random(seed)
    gl, gr = pan_gains(pan)
    phase = 0.0
    for j in range(count):
        u = j / SR
        freq = 58.0 + 205.0 * math.exp(-u * 24.0)
        phase += freq / SR
        if phase >= 1.0:
            phase -= 1.0
        click = rng.uniform(-1.0, 1.0) * math.exp(-u * 85.0) * 0.55
        body = math.sin(TAU * phase) * math.exp(-u * 13.0)
        value = (body + click) * amp * min(1.0, j / 24.0)
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr


def add_thump(bus, start, amp=0.12, pan=0.0, seed=11, pitch=92.0):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, int(0.30 * SR))
    if count <= 0:
        return
    rng = random.Random(seed)
    gl, gr = pan_gains(pan)
    phase = lp = 0.0
    for j in range(count):
        u = j / SR
        phase += (pitch - 34.0 * min(1.0, u * 8.0)) / SR
        if phase >= 1.0:
            phase -= 1.0
        white = rng.uniform(-1.0, 1.0)
        lp += 0.09 * (white - lp)
        env = math.exp(-u * 18.0) * min(1.0, j / 36.0)
        value = (math.sin(TAU * phase) * 0.80 + lp * 0.55) * env * amp
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr


def add_wood_hit(bus, start, amp=0.10, pan=0.0, pitch=1.0, seed=19, dur=0.20):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, int(dur * SR))
    if count <= 0:
        return
    rng = random.Random(seed)
    gl, gr = pan_gains(pan)
    p1 = p2 = p3 = 0.0
    f1, f2, f3 = 610.0 * pitch, 977.0 * pitch, 1483.0 * pitch
    for j in range(count):
        u = j / SR
        p1 += f1 / SR
        p2 += f2 / SR
        p3 += f3 / SR
        if p1 >= 1.0:
            p1 -= 1.0
        if p2 >= 1.0:
            p2 -= 1.0
        if p3 >= 1.0:
            p3 -= 1.0
        click = rng.uniform(-1.0, 1.0) * math.exp(-u * 120.0) * 0.35
        value = (math.sin(TAU * p1) * math.exp(-u * 34.0)
                 + 0.55 * math.sin(TAU * p2) * math.exp(-u * 43.0)
                 + 0.30 * math.sin(TAU * p3) * math.exp(-u * 55.0)
                 + click) * amp * min(1.0, j / 18.0)
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr


def add_beep(bus, start, freq, amp=0.085, pan=-0.32, dur=0.10):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, int(dur * SR))
    if count <= 0:
        return
    gl, gr = pan_gains(pan)
    phase = 0.0
    for j in range(count):
        u = j / SR
        env = min(1.0, j / 80.0) * min(1.0, (count - j) / 240.0)
        env *= math.exp(-u * 6.0)
        phase += freq / SR
        if phase >= 1.0:
            phase -= 1.0
        value = (math.sin(TAU * phase) + 0.16 * math.sin(TAU * 3.0 * phase))
        value *= env * amp
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr


def add_footstep(bus, start, amp=0.07, pan=0.0, pitch=1.0, seed=1):
    add_thump(bus, start, amp, pan, seed, pitch=190.0 * pitch)
    add_wood_hit(bus, start, amp * 0.32, pan, pitch=1.35 * pitch, seed=seed + 1, dur=0.075)


def add_metal_hit(bus, start, amp, pan=0.0, base=520.0, seed=1, dur=0.85):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, int(dur * SR))
    if count <= 0:
        return
    rng = random.Random(seed)
    gl, gr = pan_gains(pan)
    ratios = (1.0, 1.503, 2.263, 3.137, 4.41)
    weights = (1.0, 0.66, 0.48, 0.26, 0.13)
    decays = (6.0, 8.5, 11.0, 15.0, 19.0)
    phases = [rng.random() for _ in ratios]
    for j in range(count):
        u = j / SR
        env = min(1.0, j / 22.0)
        metal = 0.0
        for k, ratio in enumerate(ratios):
            phases[k] += base * ratio / SR
            if phases[k] >= 1.0:
                phases[k] -= 1.0
            metal += weights[k] * math.sin(TAU * phases[k]) * math.exp(-u * decays[k])
        transient = rng.uniform(-1.0, 1.0) * math.exp(-u * 150.0) * 0.40
        low = math.sin(TAU * 174.0 * u) * math.exp(-u * 15.0) * 0.28
        value = (metal * 0.43 + transient + low) * env * amp
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr


def add_boing(bus, start, amp=0.15, pan=0.0, up=True):
    if up:
        add_gliss(bus, start, 0.62, 155.0, 1680.0, amp, pan, pan,
                  "charge", 0.008, 0.18, 0.018, 0.11)
        add_gliss(bus, start + 0.08, 0.48, 310.0, 3360.0, amp * 0.30,
                  pan, pan, "sine", 0.005, 0.16, 0.03, 0.08)
    else:
        add_gliss(bus, start, 0.46, 690.0, 74.0, amp, pan, pan,
                  "charge", 0.005, 0.14, 0.025, 0.13)
    add_noise_sweep(bus, start, 0.42, amp * 0.23, pan, pan,
                    712 if up else 713, 0.30, 0.04, 1.1)


def add_whale_chirp(bus, start, amp=0.12, pan=0.22, seed=31, dur=0.70):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, int(dur * SR))
    if count <= 0:
        return
    rng = random.Random(seed)
    gl, gr = pan_gains(pan)
    phase = lp = 0.0
    denom = float(max(1, count - 1))
    for j in range(count):
        u = j / denom
        if u < 0.30:
            freq = 410.0 + 860.0 * (u / 0.30) ** 1.35
        else:
            freq = 1270.0 - 460.0 * ((u - 0.30) / 0.70) ** 0.85
        freq *= 1.0 + 0.020 * math.sin(TAU * 7.0 * j / SR)
        phase += freq / SR
        if phase >= 1.0:
            phase -= 1.0
        white = rng.uniform(-1.0, 1.0)
        lp += 0.16 * (white - lp)
        env = math.sin(math.pi * u) ** 1.10
        value = (math.sin(TAU * phase) * 0.78
                 + math.sin(TAU * 2.0 * phase) * 0.17
                 + lp * 0.10) * env * amp
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr


def add_sleigh_shake(bus, start, amp=0.025, pan=0.0, seed=37):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, int(0.12 * SR))
    if count <= 0:
        return
    rng = random.Random(seed)
    gl, gr = pan_gains(pan)
    base = rng.uniform(2850.0, 3900.0)
    ratios = (1.0, 1.413, 1.927, 2.573, 3.17)
    weights = (1.0, 0.62, 0.42, 0.25, 0.14)
    phases = [rng.random() for _ in ratios]
    for j in range(count):
        u = j / SR
        env = math.exp(-u * 34.0) * min(1.0, j / 30.0)
        metal = 0.0
        for k, ratio in enumerate(ratios):
            phases[k] += base * ratio / SR
            if phases[k] >= 1.0:
                phases[k] -= 1.0
            metal += weights[k] * math.sin(TAU * phases[k])
        noise = rng.uniform(-1.0, 1.0) * 0.22
        value = (metal * 0.24 + noise) * env * amp
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr


def add_tear_drop(bus, start, amp=0.10, pan=-0.18):
    add_gliss(bus, start, 0.16, 1250.0, 2550.0, amp * 0.70,
              pan, pan, "sine", 0.004, 0.05)
    add_gliss(bus, start + 0.055, 0.20, 2550.0, 1720.0, amp * 0.42,
              pan, pan, "sine", 0.004, 0.07)
    add_note(bus, start + 0.02, 96, 0.72, amp * 0.62, pan, "chime",
             0.003, 0.18, 4.6)


def add_crackle(bus, start, amp, seed=41):
    left, right = bus
    i0 = max(0, int(round(start * SR)))
    count = min(N - i0, int(0.065 * SR))
    if count <= 0:
        return
    rng = random.Random(seed)
    gl, gr = pan_gains(-0.82)
    for j in range(count):
        u = j / SR
        env = math.exp(-u * rng.uniform(65.0, 115.0)) * min(1.0, j / 8.0)
        value = rng.uniform(-1.0, 1.0) * env * amp
        left[i0 + j] += value * gl
        right[i0 + j] += value * gr * 0.42


def add_drum(bus, start, amp=0.06, pan=0.0, seed=1, bright=False):
    add_thump(bus, start, amp, pan, seed, pitch=105.0 if bright else 78.0)
    if bright:
        add_noise_sweep(bus, start, 0.12, amp * 0.30, pan, pan,
                        seed + 1, 0.52, 0.07, 1.8)


# ----------------------------------------------------------------------------
# 1. 环境底噪：偏左壁炉 + 冬夜微风；所有时间段共用同一稳定声场
# ----------------------------------------------------------------------------
def build_ambience():
    left, right = new_bus()
    rng = random.Random(20251225)
    lp_l = lp_r = 0.0
    for i in range(N):
        t = i / SR
        wl = rng.uniform(-1.0, 1.0)
        wr = rng.uniform(-1.0, 1.0)
        lp_l += 0.035 * (wl - lp_l)
        lp_r += 0.029 * (wr - lp_r)
        slow = 0.74 + 0.16 * math.sin(TAU * 0.19 * t) + 0.09 * math.sin(TAU * 0.43 * t + 1.2)
        rumble_l = (math.sin(TAU * 54.0 * t) * 0.55
                    + math.sin(TAU * 81.0 * t + 0.7) * 0.28
                    + math.sin(TAU * 109.0 * t + 1.9) * 0.17)
        rumble_r = (math.sin(TAU * 54.0 * t + 0.35) * 0.55
                    + math.sin(TAU * 81.0 * t + 1.05) * 0.28
                    + math.sin(TAU * 109.0 * t + 2.25) * 0.17)
        # 左声道壁炉明显强于右声道；右侧只保留少量串音与房间空气。
        left[i] = (lp_l * 0.078 + rumble_l * 0.021) * slow
        right[i] = (lp_r * 0.009 + rumble_r * 0.0034) * slow

    for k in range(185):
        start = rng.uniform(0.0, DURATION - 0.08)
        add_crackle((left, right), start, rng.uniform(0.016, 0.062), 1000 + k)
    return left, right


# ----------------------------------------------------------------------------
# 2. 原创配乐：危机拨弦 → 动作喜剧 → 英雄进行曲 → 史诗飙升 → 暖心终曲
# ----------------------------------------------------------------------------
FINALE_START = bt(624)  # 用户指定严格乐谱从 Shot 7 的 f624 进入。
FINALE_END = 29.0
FINALE_STEP = (FINALE_END - FINALE_START) / 29.0
FINALE_NOTES = (
    67,
    72, 72, 74, 72, 71,
    69, 69, 69,
    74, 74, 76, 74, 72,
    71, 67, 67,
    76, 76, 77, 76, 74,
    72, 69, 67, 67,
    69, 74, 71,
    72,
)
assert len(FINALE_NOTES) == 30


def build_music():
    music = new_bus()
    L, R = music

    # Shot 1：1% 低电量危机，A 小调紧张但俏皮的 pizzicato 冒险动机。
    add_chord(music, 0.02, 2.35, (45, 52, 57, 60, 64), 0.020,
              "pad", 0.60, 0.18, 0.40, 0.10)
    crisis = (69, 72, 76, 72, 71, 67, 69, 72, 76, 79, 76, 72, 71, 67)
    for idx, note in enumerate(crisis):
        start = 0.11 + idx * 0.185
        add_note(music, start, note, 0.24, 0.058, -0.18 + 0.05 * (idx % 4),
                 "pizz", 0.003, 0.06, 5.8, idx * 613)
        if idx % 2 == 0:
            add_note(music, start, 45 if idx < 8 else 41, 0.22, 0.045,
                     0.0, "bass", 0.004, 0.06, 4.0, idx * 71)

    # Shot 1–2：f036..f068 小短腿哒哒哒，音乐同步变成轻快跑步脉冲。
    run_t = bt("f036_spot_badge")
    for idx in range(14):
        start = run_t + idx * 0.091
        add_note(music, start, (57, 60, 64, 60)[idx % 4], 0.14, 0.050,
                 -0.10 if idx % 2 else 0.12, "pizz", 0.002, 0.035, 7.0,
                 idx * 431)
    add_chord(music, 2.65, 1.70, (41, 48, 53, 57, 60), 0.018,
              "pad", 0.58, 0.15, 0.30, 0.12)

    # f072：吃力抱起；软萌低滑音留出空间，音乐短暂收薄。
    heave_t = bt("f072_heave_badge")
    add_note(music, heave_t + 0.05, 52, 0.42, 0.038, -0.10,
             "pizz", 0.008, 0.12, 4.2)

    # f108..f140：沉重摇晃的小碎步，逐渐加速的低音 + 俏皮切分。
    waddle_t = bt("f108_waddle_sprint")
    waddle_pattern = (48, 55, 60, 55, 50, 57, 62, 57, 52, 59, 64, 59)
    for idx, note in enumerate(waddle_pattern):
        start = waddle_t + idx * 0.102
        add_note(music, start, note, 0.19, 0.058 + idx * 0.0015,
                 -0.16 if idx % 2 else 0.16, "pizz", 0.003, 0.045, 5.4,
                 idx * 733)
        add_note(music, start, 36 + (idx % 3) * 2, 0.16, 0.046,
                 0.0, "bass", 0.004, 0.045, 5.0, idx * 97)
    add_gliss(music, 4.34, 1.42, 130.0, 310.0, 0.018,
              -0.2, 0.2, "strings", 0.28, 0.24, 0.02)

    # f142..f158：压扁蓄力 → 冲天跳；音乐用短促上行音阶托起 BOING。
    squash_t = bt("f142_deep_squash")
    add_gliss(music, squash_t, 0.56, 240.0, 82.0, 0.045,
              -0.12, 0.0, "pizz", 0.015, 0.12, 0.03, 0.08)
    jump_t = bt("f158_jump_apex")
    for idx, note in enumerate((60, 64, 67, 72, 76, 79, 84)):
        add_note(music, jump_t + idx * 0.037, note, 0.34, 0.060,
                 -0.32 + idx * 0.105, "harp", 0.002, 0.10, 4.8, idx * 577)

    # f176：摔扁瞬间音乐急停；f186 BONK 后由自动化做全场留白。
    crash_t = bt("f176_crash_pancake")
    add_gliss(music, crash_t + 0.02, 0.42, 196.0, 65.0, 0.048,
              -0.18, 0.05, "marimba", 0.004, 0.14, 0.02, 0.05)
    for idx, note in enumerate((91, 88, 84, 88, 91, 96)):
        add_note(music, crash_t + 0.12 + idx * 0.075, note, 0.22, 0.018,
                 -0.5 + idx * 0.20, "celesta", 0.002, 0.06, 7.5, idx * 83)

    # Shot 3：f222 礼盒神秘狂抖；f232 POP 后英雄铜管与竖琴亮起。
    shake_t = bt("f222_box_shake")
    add_chord(music, shake_t, 0.82, (45, 52, 57, 60), 0.017,
              "strings", 0.55, 0.12, 0.18, 0.10)
    add_gliss(music, shake_t, 0.76, 510.0, 2650.0, 0.030,
              -0.35, 0.35, "celesta", 0.12, 0.20, 0.006)
    pop_t = bt("f232_box_explode")
    add_chord(music, pop_t, 0.90, (48, 55, 60, 64, 67, 72), 0.044,
              "brass", 0.68, 0.006, 0.26, 0.35)
    for idx, note in enumerate((60, 64, 67, 72, 76, 79, 84)):
        add_note(music, pop_t + idx * 0.045, note, 0.68, 0.068,
                 -0.45 + idx * 0.15, "harp", 0.002, 0.16, 4.0, idx * 419)
    hero_melody = (72, 76, 79, 76, 74, 77, 81, 77, 79, 83, 81, 79)
    for idx, note in enumerate(hero_melody):
        add_note(music, pop_t + 0.20 + idx * 0.175, note, 0.28, 0.060,
                 0.12, "brass", 0.008, 0.07, 2.5, idx * 719)

    # f252：360° 空中翻滚，木琴与竖琴转圈。
    roll_t = bt("f252_barrel_roll")
    for idx, note in enumerate((84, 88, 91, 88, 84, 88, 91, 96)):
        add_note(music, roll_t + idx * 0.066, note, 0.26, 0.052,
                 -0.55 + 0.15 * idx, "marimba", 0.002, 0.06, 6.0, idx * 227)
    add_gliss(music, roll_t, 0.58, 620.0, 1980.0, 0.028,
              -0.55, 0.55, "harp", 0.05, 0.18, 0.008)

    # f272..f292：12/22 思考摇尾，音乐故意变薄、加速。
    think_t = bt("f272_whale_think")
    offsets = (0.0, 0.10, 0.19, 0.27, 0.34, 0.40, 0.45, 0.49,
               0.53, 0.56, 0.59, 0.62, 0.64, 0.66, 0.68)
    pattern = (84, 88, 91, 88, 84, 91, 96, 91, 88, 96, 100, 96, 91, 96, 103)
    for idx, (offset, note) in enumerate(zip(offsets, pattern)):
        add_note(music, think_t + offset, note, 0.15, 0.047, 0.32,
                 "marimba", 0.0015, 0.035, 8.0, idx * 251)
    add_note(music, think_t, 45, 0.72, 0.038, 0.0, "bass", 0.01, 0.16, 1.2)

    # f296 俯冲 → f312 CLACK：和声悬住，给实体按键声最大空间。
    dive_t = bt("f296_dive_swoop")
    add_chord(music, dive_t, 0.62, (43, 50, 55, 59, 62), 0.022,
              "strings", 0.62, 0.06, 0.10, 0.16)
    add_gliss(music, dive_t, 0.64, 1240.0, 120.0, 0.028,
              0.55, -0.25, "pizz", 0.02, 0.12, 0.01)

    # f316：RESET 100% 上行翡翠和弦 + 电子充能；切换 Deck the Halls 燃向变奏。
    surge_t = bt("f316_green_surge")
    add_chord(music, surge_t, 0.88, (48, 55, 60, 64, 67, 72), 0.055,
              "brass", 0.72, 0.004, 0.25, 0.30)
    for idx, note in enumerate((60, 64, 67, 72, 76, 79, 84, 88, 91)):
        add_note(music, surge_t + idx * 0.038, note, 0.60, 0.062,
                 -0.50 + idx * 0.125, "organ", 0.002, 0.16, 2.6, idx * 547)

    march_start = surge_t + 0.16
    march_step = 0.18
    # 公有领域 Deck the Halls 的 C 大调燃向八度变奏，非终曲旋律。
    deck_melody = (79, 77, 76, 74, 76, 77, 79, 74, 76, 77, 79, 76, 74, 76,
                   79, 77, 76, 74, 76, 77, 79, 74, 74, 71, 74, 79, 77, 76,
                   74, 76, 77, 79, 76, 77, 79, 84, 83, 79, 76, 74)
    for idx, note in enumerate(deck_melody):
        start = march_start + idx * march_step
        if start >= bt("f520_slowmo_hush") - 0.22:
            break
        add_note(music, start, note, 0.24, 0.062, 0.08,
                 "brass", 0.004, 0.055, 3.2, idx * 727)
        if idx % 4 == 0:
            add_drum(music, start, 0.060, 0.0, 8000 + idx, bright=False)
        if idx % 4 == 2:
            add_drum(music, start, 0.038, 0.10, 8100 + idx, bright=True)
        if idx % 2 == 0:
            add_sleigh_shake(music, start, 0.018, -0.35 if idx % 4 else 0.38, 9000 + idx)

    # f342 击掌重音 + f360 精确交接；f378 鲸鲸邀请。
    high_t = bt("f342_high_five")
    add_chord(music, high_t, 0.52, (48, 55, 60, 64, 67), 0.045,
              "brass", 0.68, 0.003, 0.15, 0.40)
    add_note(music, high_t, 84, 0.60, 0.060, 0.0, "chime", 0.002, 0.20, 3.6)
    handoff_t = bt("f360_act1_handoff")
    add_chord(music, handoff_t, 0.75, (48, 55, 60, 64), 0.028,
              "strings", 0.62, 0.04, 0.22, 0.20)
    kneel_t = bt("f378_whale_kneel")
    for idx, note in enumerate((67, 72, 76)):
        add_note(music, kneel_t + idx * 0.12, note, 0.36, 0.052,
                 -0.25 + idx * 0.25, "celesta", 0.004, 0.12, 4.2, idx * 311)

    # f404 骑鲸兴奋起飞；f436 起弦乐阶梯式史诗推进。
    mount_t = bt("f404_mount_whale")
    add_chord(music, mount_t, 1.05, (48, 55, 60, 64, 67, 72), 0.050,
              "brass", 0.74, 0.005, 0.28, 0.25)
    add_note(music, mount_t, 36, 0.55, 0.070, 0.0, "bass", 0.006, 0.16, 2.6)
    soar_t = bt("f436_spiral_soar")
    progression = (
        (48, 55, 60, 64, 67),
        (41, 48, 53, 57, 60),
        (43, 50, 55, 59, 62),
        (45, 52, 57, 60, 64),
        (41, 48, 53, 57, 60),
        (43, 50, 55, 59, 62),
        (48, 55, 60, 64, 67),
    )
    for bar, notes in enumerate(progression):
        start = soar_t + bar * 0.49
        amp = 0.030 + bar * 0.0032
        add_chord(music, start, 0.55, notes, amp, "strings", 0.80,
                  0.035, 0.11, 0.18)
        add_note(music, start, notes[0] - 12, 0.36, 0.064, 0.0,
                 "bass", 0.005, 0.10, 2.2, bar * 43)
        add_note(music, start + 0.245, notes[0] - 12, 0.25, 0.050, 0.0,
                 "bass", 0.004, 0.08, 2.8, bar * 47)
        if bar >= 2:
            add_drum(music, start, 0.056 + bar * 0.004, 0.0, 9200 + bar)
            add_drum(music, start + 0.245, 0.034, 0.12, 9300 + bar, bright=True)
    # 最后四秒加密的高音弦乐与魔法气流动机，正好推到 f520。
    rise_melody = (72, 76, 79, 84, 79, 76, 74, 77, 81, 86, 81, 77, 76, 79, 84, 88)
    for idx, note in enumerate(rise_melody):
        start = 19.32 + idx * 0.135
        if start >= bt("f520_slowmo_hush") - 0.12:
            break
        add_note(music, start, note, 0.27, 0.050 + idx * 0.0015,
                 -0.35 + 0.045 * idx, "strings", 0.018, 0.07, 1.6, idx * 823)
    for idx in range(24):
        start = soar_t + idx * 0.137
        if start >= bt("f520_slowmo_hush") - 0.08:
            break
        add_sleigh_shake(music, start, 0.015 + idx * 0.0006,
                         -0.48 if idx % 2 else 0.48, 10000 + idx)
    add_gliss(music, 19.50, 2.04, 180.0, 960.0, 0.030,
              -0.25, 0.25, "strings", 0.35, 0.08, 0.01)

    # f528：金勾入槽，全屋大爆发；f548：STEP 5 PRO 晶体升空。
    apex_t = bt("f528_apex_click")
    add_chord(music, apex_t, 2.45, (36, 48, 55, 60, 64, 67, 72, 76), 0.062,
              "strings", 0.84, 0.003, 0.70, 0.10)
    add_chord(music, apex_t, 1.55, (48, 55, 60, 64, 67, 72), 0.052,
              "brass", 0.76, 0.002, 0.46, 0.22)
    for idx, note in enumerate((60, 64, 67, 72, 76, 79, 84, 88, 91, 96)):
        add_note(music, apex_t + idx * 0.043, note, 1.35, 0.072,
                 -0.65 + idx * 0.14, "harp", 0.0015, 0.30, 2.6, idx * 929)
    for idx in range(18):
        add_sleigh_shake(music, apex_t + idx * 0.105, 0.024,
                         -0.65 + (idx % 7) * 0.22, 11000 + idx)
    crystal_t = bt("f548_step5_rise")
    add_chord(music, crystal_t, 2.30, (36, 48, 55, 60, 64, 67, 72), 0.050,
              "strings", 0.82, 0.025, 0.58, 0.08)
    add_chord(music, crystal_t + 0.02, 2.05, (60, 64, 67, 72, 76, 79), 0.034,
              "crystal", 0.75, 0.004, 0.48, 0.18)
    for idx, note in enumerate((72, 76, 79, 84, 88, 91, 96, 100)):
        add_note(music, crystal_t + idx * 0.050, note, 1.45, 0.058,
                 -0.58 + idx * 0.165, "harp", 0.002, 0.34, 3.0, idx * 643)

    # Shot 6：f584 喜极而泣，f612 贴贴，f644 标题；伴奏主动让位终曲旋律。
    cry_t = bt("f584_happy_cry")
    add_chord(music, cry_t, 1.20, (41, 48, 53, 57, 60, 65), 0.028,
              "strings", 0.72, 0.14, 0.38, 0.12)
    for idx, note in enumerate((84, 88, 91, 88, 84)):
        add_note(music, cry_t + 0.12 + idx * 0.10, note, 0.34, 0.024,
                 -0.45 + idx * 0.22, "celesta", 0.002, 0.10, 5.5, idx * 97)
    nuzzle_t = bt("f612_cheek_nuzzle")
    add_chord(music, nuzzle_t, 1.05, (48, 55, 60, 64, 67, 72), 0.030,
              "pad", 0.70, 0.12, 0.36, 0.16)
    add_note(music, nuzzle_t, 84, 0.90, 0.042, 0.0, "chime", 0.004, 0.30, 3.0)
    title_t = bt("f644_title_reveal")
    add_gliss(music, title_t, 0.80, 880.0, 3520.0, 0.016,
              -0.35, 0.35, "sine", 0.14, 0.28, 0.003)

    # Shot 7：严格照谱的 We Wish You a Merry Christmas；最后一个 C5 在 29.0s。
    accompaniment = (
        (0, (48, 55, 60, 64)),
        (1, (48, 55, 60, 64)),
        (6, (41, 48, 53, 57, 60)),
        (9, (43, 50, 55, 59, 62)),
        (14, (48, 55, 60, 64)),
        (17, (48, 55, 60, 64)),
        (22, (48, 55, 60, 64)),
        (24, (43, 50, 55, 59, 62)),
        (26, (43, 50, 55, 59, 62)),
    )
    for idx, notes in accompaniment:
        start = FINALE_START + idx * FINALE_STEP
        add_chord(music, start, 0.43, notes, 0.0155, "strings", 0.68,
                  0.025, 0.13, 0.35)
        add_note(music, start, notes[0] - 12, 0.30, 0.032, 0.0,
                 "bass", 0.006, 0.10, 2.8)
    for idx, note in enumerate(FINALE_NOTES):
        start = FINALE_START + idx * FINALE_STEP
        if idx == len(FINALE_NOTES) - 1:
            dur, amp, release, decay = 0.995, 0.115, 0.46, 0.55
        else:
            dur, amp, release, decay = 0.100, 0.105, 0.018, 2.80
        add_exact_note(music, start, note, dur, amp, -0.05 + 0.035 * (idx % 3),
                       attack=0.0035, release=release, decay=decay, harmonic=0.10)
    for idx in (0, 6, 9, 14, 17, 22, 26):
        add_sleigh_shake(music, FINALE_START + idx * FINALE_STEP, 0.008,
                         -0.35 if idx % 2 else 0.35, 12000 + idx)

    # 29.0s：饱满 C 大三和弦；精确基频层确保 C4/E4/G4 可被独立检出。
    add_chord(music, FINALE_END, 0.995, (36, 48, 55, 60, 64, 67, 72), 0.055,
              "strings", 0.82, 0.010, 0.56, 0.16)
    add_chord(music, FINALE_END, 0.990, (60, 64, 67, 72, 76), 0.042,
              "chime", 0.68, 0.003, 0.54, 1.00)
    for idx, note in enumerate((60, 64, 67)):
        add_exact_note(music, FINALE_END, note, 0.995, 0.025,
                       -0.30 + idx * 0.30, attack=0.008, release=0.55,
                       decay=0.40, harmonic=0.06)
    add_exact_note(music, FINALE_END, 84, 0.995, 0.040, 0.0,
                   attack=0.003, release=0.52, decay=0.50, harmonic=0.08)
    for idx in range(5):
        add_sleigh_shake(music, FINALE_END + idx * 0.055, 0.013,
                         -0.40 + idx * 0.20, 13000 + idx)

    # 动态自动化：危机淡入；f176 急停；f186 BONK 后全场留白；f520 瞬间抽离。
    bonk_t = bt("f186_gold_bonk")
    hush_start = bt("f520_slowmo_hush")
    hush_end = bt("f528_apex_click")
    for i in range(N):
        t = i / SR
        gain = 1.0
        if t < 0.35:
            gain *= 0.40 + 0.60 * (0.5 - 0.5 * math.cos(math.pi * min(1.0, t / 0.35)))
        if bt("f176_crash_pancake") <= t < bonk_t:
            gain *= 0.16
        if bonk_t <= t < bt(194):
            gain = 0.0
        elif bt(194) <= t < bt(202):
            u = (t - bt(194)) / (bt(202) - bt(194))
            gain *= 0.32 * (0.5 - 0.5 * math.cos(math.pi * u))
        elif bt(202) <= t < bt("f222_box_shake"):
            u = (t - bt(202)) / (bt("f222_box_shake") - bt(202))
            gain *= 0.32 + 0.68 * (0.5 - 0.5 * math.cos(math.pi * u))
        if hush_start <= t < hush_end:
            gain = 0.0
        L[i] *= gain
        R[i] *= gain
    return music


# ----------------------------------------------------------------------------
# 3. 逐帧 Foley：每个事件均由 film_spec.beat_time 驱动
# ----------------------------------------------------------------------------
BEAT_LABELS = {
    "f001_crisis_open": "低电量蜂鸣 + 危机 pizzicato",
    "f036_spot_badge": "小短腿发现金勾 / 哒哒哒",
    "f072_heave_badge": "软萌嘿咻 + 金属微响",
    "f108_waddle_sprint": "沉重摇晃小碎步逐渐加速",
    "f142_deep_squash": "弹簧压缩蓄力",
    "f158_jump_apex": "卡通 BOING 冲天",
    "f176_crash_pancake": "咚！噗叽 + 星星眩晕",
    "f186_gold_bonk": "哐当 BONK + 低落八音盒 / 留白",
    "f222_box_shake": "红金礼盒木质狂抖 + 魔法光柱",
    "f232_box_explode": "砰 POP + 英雄铜管竖琴",
    "f252_barrel_roll": "小蓝鲸 360° 翻滚嗖-呜",
    "f272_whale_think": "12/22 摇尾思考加速哒哒哒",
    "f296_dive_swoop": "战斗机俯冲嗖——",
    "f312_reset_slap": "神龙摆尾 RESET CLACK",
    "f316_green_surge": "RESET 100% 翡翠能量爆发",
    "f342_high_five": "击掌啪 + 开心铃铛",
    "f360_act1_handoff": "Act1→Act2 温暖交接铃",
    "f378_whale_kneel": "小蓝鲸低伏邀请",
    "f404_mount_whale": "咻-咚骑鲸 + 起飞和弦",
    "f436_spiral_soar": "史诗弦乐 + 雪橇铃 + 涡轮气流",
    "f520_slowmo_hush": "0.3 秒黄金屏息静音",
    "f528_apex_click": "树顶咔哒 DING + 全屋大爆发",
    "f548_step5_rise": "STEP 5 PRO 水晶破盒升空",
    "f584_happy_cry": "晶莹水滴 + 暖金星星颤音",
    "f612_cheek_nuzzle": "小蓝鲸治愈贴贴",
    "f644_title_reveal": "Merry Christmas 标题 shimmer",
    "f700_hero_hold": "黄金终幕构图定格",
    "f720_end": "30.000 秒精确收尾",
}
# 所有键名严格沿用 film_spec 冻结契约。


def build_foley():
    fx = new_bus()
    events = {key: [] for key in film_spec.KEY_BEATS}

    def mark(key, label):
        events[key].append(label)

    # f001：低电量警示双蜂鸣。
    t = bt("f001_crisis_open")
    mark("f001_crisis_open", "battery_beeps")
    add_beep(fx, t, 1567.98, 0.090, -0.34)
    add_beep(fx, t + 0.18, 2093.00, 0.086, -0.34)

    # f036..f068：急促可爱的小短腿哒哒哒哒，逐帧区间取自 KEY_BEATS。
    t = bt("f036_spot_badge")
    mark("f036_spot_badge", "tiny_run_steps")
    for idx in range(15):
        start = t + idx * 0.086
        add_footstep(fx, start, 0.050 + idx * 0.0012,
                     -0.24 if idx % 2 else 0.24,
                     1.10 + 0.025 * (idx % 3), 300 + idx)

    # f072：软萌「嘿咻」低滑音 + 金属微响。
    t = bt("f072_heave_badge")
    mark("f072_heave_badge", "heave_grunt_and_jingle")
    add_gliss(fx, t, 0.46, 182.0, 92.0, 0.105,
              -0.15, -0.05, "pizz", 0.018, 0.16, 0.035, 0.08)
    add_noise_sweep(fx, t, 0.32, 0.030, -0.12, 0.02, 72, 0.10, 0.02, 1.2)
    add_sleigh_shake(fx, t + 0.26, 0.040, -0.20, 720)

    # f108..f140：沉重摇晃的小碎步冲刺，间隔逐渐缩短。
    t = bt("f108_waddle_sprint")
    mark("f108_waddle_sprint", "heavy_waddle_accel")
    elapsed = 0.0
    for idx in range(12):
        start = t + elapsed
        add_footstep(fx, start, 0.070 + idx * 0.003,
                     -0.18 if idx % 2 else 0.20,
                     0.88 + idx * 0.012, 400 + idx)
        add_wood_hit(fx, start + 0.018, 0.020, 0.28 if idx % 2 else -0.25,
                     0.72, 500 + idx, dur=0.10)
        elapsed += 0.155 - idx * 0.0050

    # f142..f158：弹簧压缩蓄力 → 清脆卡通 BOING! 上行。
    squash_t = bt("f142_deep_squash")
    mark("f142_deep_squash", "spring_compress")
    add_boing(fx, squash_t, 0.095, -0.06, up=False)
    add_thump(fx, squash_t + 0.44, 0.080, 0.0, 142, pitch=68.0)
    jump_t = bt("f158_jump_apex")
    mark("f158_jump_apex", "boing_jump")
    add_boing(fx, jump_t, 0.165, 0.05, up=True)

    # f176：咚！噗叽！摔扁青团 + 卡通星星眩晕滑音。
    t = bt("f176_crash_pancake")
    mark("f176_crash_pancake", "pancake_crash_and_stars")
    add_thump(fx, t, 0.230, -0.10, 176, pitch=105.0)
    add_gliss(fx, t + 0.015, 0.34, 135.0, 43.0, 0.140,
              -0.08, 0.04, "sine", 0.003, 0.12, 0.02, 0.06)
    add_noise_sweep(fx, t, 0.30, 0.115, -0.10, 0.14, 177, 0.13, 0.025, 0.85)
    add_gliss(fx, t + 0.10, 0.62, 1560.0, 330.0, 0.042,
              -0.45, 0.40, "celesta", 0.02, 0.22, 0.035, 0.16)
    for idx, note in enumerate((91, 88, 84, 88, 91, 96)):
        add_note(fx, t + 0.17 + idx * 0.075, note, 0.22, 0.021,
                 -0.50 + idx * 0.20, "celesta", 0.002, 0.06, 7.5, idx * 83)

    # f186：哐当 BONK！暖金属大金勾扣头 + 委屈低落八音盒单音。
    t = bt("f186_gold_bonk")
    mark("f186_gold_bonk", "gold_bonk_and_sad_musicbox")
    add_metal_hit(fx, t, 0.400, 0.04, base=520.0, seed=186, dur=0.92)
    add_note(fx, t + 0.14, 57, 0.78, 0.046, -0.06, "celesta",
             0.004, 0.28, 3.4, phase0=186)

    # f222：红金礼盒剧烈木质狂抖 + 神秘魔法光柱上扬。
    t = bt("f222_box_shake")
    mark("f222_box_shake", "box_rattle_and_magic_beam")
    for idx, offset in enumerate((0.0, 0.045, 0.10, 0.17, 0.25, 0.34, 0.44, 0.55)):
        add_wood_hit(fx, t + offset, 0.105 - idx * 0.006,
                     -0.42 if idx % 2 else 0.32,
                     0.90 + 0.06 * (idx % 3), 220 + idx, dur=0.13)
    add_gliss(fx, t + 0.04, 0.78, 680.0, 3100.0, 0.055,
              -0.35, 0.38, "charge", 0.16, 0.24, 0.006)
    add_noise_sweep(fx, t + 0.08, 0.64, 0.040, -0.25, 0.30, 221, 0.30, 0.05)
    for idx, note in enumerate((84, 88, 91, 96)):
        add_note(fx, t + 0.20 + idx * 0.13, note, 0.60, 0.026,
                 -0.35 + idx * 0.23, "chime", 0.004, 0.18, 4.5, idx * 173)

    # f232：砰 POP！礼盒盖炸飞。
    t = bt("f232_box_explode")
    mark("f232_box_explode", "gift_lid_pop")
    add_pop(fx, t, 0.300, 0.18, 232, dur=0.42)
    add_noise_sweep(fx, t, 0.42, 0.095, 0.10, 0.58, 233, 0.42, 0.07, 1.2)

    # f252：小蓝鲸 360° 空翻「嗖-呜！」+ 可爱鲸歌滑音。
    t = bt("f252_barrel_roll")
    mark("f252_barrel_roll", "whale_barrel_roll")
    add_whale_chirp(fx, t, 0.150, 0.20, 252, dur=0.80)
    add_noise_sweep(fx, t, 0.72, 0.095, -0.62, 0.62, 253, 0.30, 0.045)
    add_gliss(fx, t + 0.08, 0.62, 520.0, 2160.0, 0.036,
              -0.55, 0.55, "sine", 0.05, 0.20, 0.012)

    # f272..f292：12/22 思考摇尾巴，高频拨弦 / 木琴哒哒哒哒哒加速。
    t = bt("f272_whale_think")
    mark("f272_whale_think", "thinking_tail_accel")
    offsets = (0.0, 0.09, 0.17, 0.24, 0.30, 0.35, 0.39, 0.43,
               0.46, 0.49, 0.51, 0.53, 0.55, 0.57, 0.59, 0.61, 0.63)
    pattern = (84, 88, 91, 88, 84, 91, 96, 91, 88, 96, 100, 96, 91, 96, 100, 103, 108)
    for idx, (offset, note) in enumerate(zip(offsets, pattern)):
        add_note(fx, t + offset, note, 0.17, 0.062, 0.36,
                 "marimba", 0.0015, 0.045, 7.0, idx * 251)
        if idx % 3 == 0:
            add_gliss(fx, t + offset, 0.075, 1450.0, 900.0, 0.017,
                      0.35, 0.22, "sine", 0.001, 0.025)

    # f296：战斗机俯冲「嗖——」呼啸。
    t = bt("f296_dive_swoop")
    mark("f296_dive_swoop", "fighter_dive_swoop")
    add_noise_sweep(fx, t, 0.88, 0.145, 0.62, -0.22, 296, 0.38, 0.05, 1.25)
    add_gliss(fx, t, 0.82, 1880.0, 145.0, 0.070,
              0.58, -0.20, "charge", 0.02, 0.18, 0.01)

    # f312：啪！CLACK！实体街机 RESET 大按钮，清脆硬核按键。
    t = bt("f312_reset_slap")
    mark("f312_reset_slap", "reset_button_clack")
    add_wood_hit(fx, t, 0.220, -0.12, pitch=1.55, seed=312, dur=0.16)
    add_metal_hit(fx, t, 0.100, -0.12, base=940.0, seed=313, dur=0.26)
    add_thump(fx, t, 0.150, -0.12, 314, pitch=132.0)

    # f316：超级爽快 RESET 100% 上行翡翠和弦 + 电子充能飙满。
    t = bt("f316_green_surge")
    mark("f316_green_surge", "emerald_reset_surge")
    add_chord(fx, t, 1.05, (60, 64, 67, 72, 76, 79), 0.072,
              "organ", 0.72, 0.002, 0.30, 2.0)
    add_gliss(fx, t, 0.88, 120.0, 4400.0, 0.105,
              -0.48, 0.48, "charge", 0.008, 0.20, 0.008)
    add_noise_sweep(fx, t, 0.82, 0.115, -0.50, 0.50, 316, 0.42, 0.06)
    add_pop(fx, t + 0.34, 0.125, 0.0, 317)

    # f342：击掌「啪！」+ 开心铃铛。
    t = bt("f342_high_five")
    mark("f342_high_five", "high_five_clap_and_bells")
    add_noise_sweep(fx, t, 0.10, 0.210, -0.10, 0.10, 342, 0.62, 0.05, 0.65)
    add_thump(fx, t, 0.110, 0.0, 343, pitch=155.0)
    for idx, note in enumerate((84, 88, 91)):
        add_note(fx, t + 0.015 + idx * 0.035, note, 0.70, 0.045,
                 -0.35 + idx * 0.35, "chime", 0.002, 0.22, 3.8, idx * 601)

    # f360：Act 1 → Act 2 零跳变交接的一声温暖小铃。
    t = bt("f360_act1_handoff")
    mark("f360_act1_handoff", "handoff_warm_chime")
    add_note(fx, t, 79, 0.75, 0.044, 0.0, "chime", 0.004, 0.24, 3.4)

    # f378：小蓝鲸低伏邀请，温柔两音鲸歌。
    t = bt("f378_whale_kneel")
    mark("f378_whale_kneel", "whale_invitation")
    add_whale_chirp(fx, t, 0.072, 0.26, 378, dur=0.55)
    add_note(fx, t + 0.22, 72, 0.38, 0.030, -0.20, "celesta", 0.004, 0.14, 4.0)

    # f404：团子助跑跃上鲸背「咻-咚！」+ 兴奋起飞和弦。
    t = bt("f404_mount_whale")
    mark("f404_mount_whale", "mount_whoosh_and_landing")
    add_noise_sweep(fx, t, 0.24, 0.120, -0.35, 0.12, 404, 0.34, 0.05, 1.2)
    add_gliss(fx, t, 0.20, 420.0, 1180.0, 0.048,
              -0.30, 0.10, "sine", 0.006, 0.06)
    add_thump(fx, t + 0.10, 0.170, 0.12, 405, pitch=118.0)
    add_chord(fx, t + 0.10, 0.90, (60, 64, 67, 72), 0.050,
              "brass", 0.62, 0.004, 0.28, 0.40)

    # f436..f519：涡轮摇尾高频魔法气流 + 雪橇铃，持续推进至屏息。
    t = bt("f436_spiral_soar")
    mark("f436_spiral_soar", "spiral_turbine_airflow")
    for idx, (offset, dur) in enumerate(((0.0, 1.00), (0.95, 1.05),
                                        (1.95, 1.10), (3.00, 0.48))):
        add_noise_sweep(fx, t + offset, dur, 0.055 + idx * 0.008,
                        -0.60 if idx % 2 else 0.60,
                        0.60 if idx % 2 else -0.60,
                        4360 + idx, 0.32, 0.055, 1.15)
        add_gliss(fx, t + offset, dur, 760.0 + idx * 160.0,
                  2450.0 + idx * 180.0, 0.022 + idx * 0.003,
                  -0.45 if idx % 2 else 0.45,
                  0.45 if idx % 2 else -0.45,
                  "charge", 0.20, 0.16, 0.012)
    for idx in range(34):
        start = t + idx * 0.126
        if start >= bt("f520_slowmo_hush") - 0.13:
            break
        add_sleigh_shake(fx, start, 0.014 + idx * 0.00045,
                         -0.55 if idx % 2 else 0.55, 14000 + idx)

    # f520..f527：常规乐器全部抽离；这里只留极弱心跳 / 魔法微光。
    t = bt("f520_slowmo_hush")
    mark("f520_slowmo_hush", "hush_heartbeat_and_magic")
    add_thump(fx, t + 0.050, 0.0022, 0.0, 520, pitch=58.0)
    add_thump(fx, t + 0.205, 0.0018, 0.0, 521, pitch=54.0)
    add_note(fx, t + 0.255, 96, 0.10, 0.0016, 0.0, "sine",
             0.010, 0.035, 3.0)

    # f528：树顶绝杀 CLICK + 金勾入槽「咔哒 DING！」+ 全屋大爆发。
    t = bt("f528_apex_click")
    mark("f528_apex_click", "apex_click_ding_and_room_burst")
    add_wood_hit(fx, t, 0.180, 0.08, pitch=1.90, seed=528, dur=0.12)
    add_metal_hit(fx, t + 0.004, 0.230, 0.0, base=660.0, seed=529, dur=1.15)
    add_pop(fx, t + 0.010, 0.285, 0.0, 530, dur=0.48)
    add_noise_sweep(fx, t, 1.20, 0.175, -0.68, 0.68, 531, 0.48, 0.06, 1.10)
    add_gliss(fx, t, 1.05, 110.0, 3520.0, 0.115,
              -0.55, 0.55, "charge", 0.004, 0.28, 0.006)
    for idx, note in enumerate((84, 88, 91, 96, 100, 103, 108)):
        add_note(fx, t + 0.020 + idx * 0.030, note, 1.45, 0.055,
                 -0.62 + idx * 0.205, "chime", 0.0015, 0.38, 2.4, idx * 709)

    # f548：STEP 5 PRO 晶体破盒升空的璀璨水晶和弦。
    t = bt("f548_step5_rise")
    mark("f548_step5_rise", "step5pro_crystal_rise")
    add_pop(fx, t, 0.210, -0.10, 548, dur=0.42)
    add_noise_sweep(fx, t, 1.05, 0.125, -0.55, 0.55, 549, 0.38, 0.055)
    add_gliss(fx, t, 1.00, 150.0, 2980.0, 0.075,
              -0.50, 0.50, "crystal", 0.008, 0.26, 0.006)
    add_chord(fx, t, 1.75, (84, 88, 91, 96, 100), 0.050,
              "crystal", 0.78, 0.003, 0.48, 1.20)

    # f584：喜极而泣水滴「滴铃」+ 暖金星星颤音。
    t = bt("f584_happy_cry")
    mark("f584_happy_cry", "happy_tear_and_gold_star")
    add_tear_drop(fx, t, 0.105, -0.20)
    for idx, note in enumerate((100, 103, 108, 103, 100)):
        add_note(fx, t + 0.12 + idx * 0.105, note, 0.38, 0.026,
                 -0.45 + idx * 0.22, "celesta", 0.002, 0.10, 5.5, idx * 97)

    # f612：小蓝鲸贴贴的治愈和弦拥抱。
    t = bt("f612_cheek_nuzzle")
    mark("f612_cheek_nuzzle", "healing_nuzzle_hug")
    add_chord(fx, t, 1.00, (60, 64, 67, 72), 0.040,
              "pad", 0.58, 0.10, 0.38, 0.28)
    add_whale_chirp(fx, t + 0.03, 0.055, 0.24, 612, dur=0.48)
    add_thump(fx, t + 0.02, 0.042, 0.0, 613, pitch=76.0)
    add_note(fx, t, 84, 0.90, 0.052, -0.10, "chime", 0.005, 0.32, 2.8)

    # f644：标题华丽渐显的金粉 shimmer。
    t = bt("f644_title_reveal")
    mark("f644_title_reveal", "title_gold_shimmer")
    add_gliss(fx, t, 0.80, 880.0, 3520.0, 0.024,
              -0.38, 0.38, "sine", 0.14, 0.28, 0.003)
    for idx, note in enumerate((84, 91, 96)):
        add_note(fx, t + 0.08 + idx * 0.11, note, 0.70, 0.020,
                 -0.40 + idx * 0.40, "chime", 0.003, 0.24, 4.0, idx * 337)

    # f700：终幕定格，仅加一声很轻的金色星光，不遮挡 29.0s 和弦。
    t = bt("f700_hero_hold")
    mark("f700_hero_hold", "hero_hold_sparkle")
    add_note(fx, t, 91, 0.55, 0.014, 0.22, "celesta", 0.006, 0.26, 3.4)
    mark("f720_end", "exact_end_no_new_event")
    return fx, events


# ----------------------------------------------------------------------------
# 4. 立体声 Schroeder 混响、屏息自动化、tanh 软限幅、首尾 5ms 归零
# ----------------------------------------------------------------------------
def schroeder_channel(samples, comb_specs, allpass_specs):
    wet = array.array("d", [0.0]) * N
    for delay, feedback, damp in comb_specs:
        buf = array.array("d", [0.0]) * delay
        pos = 0
        last = 0.0
        keep = 1.0 - damp
        for i in range(N):
            delayed = buf[pos]
            filtered = keep * delayed + damp * last
            buf[pos] = samples[i] + feedback * filtered
            last = filtered
            wet[i] += filtered * 0.25
            pos += 1
            if pos == delay:
                pos = 0
    for delay, feedback in allpass_specs:
        buf = array.array("d", [0.0]) * delay
        pos = 0
        for i in range(N):
            delayed = buf[pos]
            buf[pos] = wet[i] + feedback * delayed
            wet[i] = delayed - feedback * buf[pos]
            pos += 1
            if pos == delay:
                pos = 0
    return wet


def master_audio(dry_left, dry_right):
    comb_left = ((1693, 0.775, 0.28), (1757, 0.771, 0.30),
                 (1621, 0.779, 0.26), (1546, 0.773, 0.32))
    comb_right = ((1721, 0.776, 0.29), (1789, 0.772, 0.31),
                  (1653, 0.780, 0.27), (1577, 0.774, 0.33))
    wet_left = schroeder_channel(dry_left, comb_left, ((245, 0.50), (604, 0.50)))
    wet_right = schroeder_channel(dry_right, comb_right, ((257, 0.50), (617, 0.50)))

    hush_start = bt("f520_slowmo_hush")
    hush_end = bt("f528_apex_click")
    mix_left = array.array("d", [0.0]) * N
    mix_right = array.array("d", [0.0]) * N
    peak = 0.0
    for i in range(N):
        t = i / SR
        wet_gain = 1.0
        if hush_start - 0.025 <= t < hush_start:
            u = (t - (hush_start - 0.025)) / 0.025
            wet_gain = 1.0 - 0.9997 * u
        elif hush_start <= t < hush_end:
            wet_gain = 0.0003
        elif hush_end <= t < hush_end + 0.025:
            u = (t - hush_end) / 0.025
            wet_gain = 0.0003 + 0.9997 * u
        l = dry_left[i] + 0.32 * wet_left[i] * wet_gain
        r = dry_right[i] + 0.32 * wet_right[i] * wet_gain
        mix_left[i] = l
        mix_right[i] = r
        peak = max(peak, abs(l), abs(r))
    if peak < 1e-12:
        raise RuntimeError("合成结果为全零，无法母带处理")

    drive = 1.65 / peak
    output_scale = 0.885 / math.tanh(1.65)
    out_left = array.array("d", [0.0]) * N
    out_right = array.array("d", [0.0]) * N
    tail_start = int(round(29.15 * SR))
    zero_edge_n = int(round(0.005 * SR))
    fade_in_n = int(round(0.005 * SR))
    for i in range(N):
        l = math.tanh(mix_left[i] * drive) * output_scale
        r = math.tanh(mix_right[i] * drive) * output_scale
        if i >= tail_start:
            u = (i - tail_start) / float(max(1, N - 1 - tail_start))
            tail = 0.5 * (1.0 + math.cos(math.pi * u))
            l *= tail
            r *= tail
        if i < zero_edge_n:
            l = r = 0.0
        elif i < zero_edge_n + fade_in_n:
            fade = (i - zero_edge_n) / float(fade_in_n)
            l *= fade
            r *= fade
        if i >= N - zero_edge_n:
            l = r = 0.0
        out_left[i] = l
        out_right[i] = r
    return out_left, out_right


def write_wav(left, right):
    pcm = array.array("h", [0]) * (N * 2)
    for i in range(N):
        l = int(round(max(-1.0, min(1.0, left[i])) * 32767.0))
        r = int(round(max(-1.0, min(1.0, right[i])) * 32767.0))
        pcm[2 * i] = l
        pcm[2 * i + 1] = r
    if sys.byteorder != "little":
        pcm.byteswap()
    raw = pcm.tobytes()
    with wave.open(film_spec.SOUNDTRACK_WAV, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SR)
        wav.setnframes(N)
        wav.writeframes(raw)
    return pcm


# ----------------------------------------------------------------------------
# 5. 内置自测：格式、峰值、RMS、边缘、声场、关键动态、Goertzel 音高
# ----------------------------------------------------------------------------
def read_back_pcm():
    with wave.open(film_spec.SOUNDTRACK_WAV, "rb") as wav:
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        rate = wav.getframerate()
        frames = wav.getnframes()
        raw = wav.readframes(frames)
    pcm = array.array("h")
    pcm.frombytes(raw)
    if sys.byteorder != "little":
        pcm.byteswap()
    return channels, width, rate, frames, pcm


def window_rms(pcm, start, dur):
    i0 = max(0, int(round(start * SR)))
    i1 = min(N, int(round((start + dur) * SR)))
    if i1 <= i0:
        return 1e-15
    total = 0.0
    count = 0
    for i in range(i0, i1):
        l = pcm[2 * i] / 32768.0
        r = pcm[2 * i + 1] / 32768.0
        total += l * l + r * r
        count += 2
    return math.sqrt(total / max(1, count))


def channel_rms(pcm, start, dur, channel):
    i0 = max(0, int(round(start * SR)))
    i1 = min(N, int(round((start + dur) * SR)))
    total = 0.0
    count = 0
    for i in range(i0, i1):
        value = pcm[2 * i + channel] / 32768.0
        total += value * value
        count += 1
    return math.sqrt(total / max(1, count))


def goertzel_power(samples, start, count, freq):
    coeff = 2.0 * math.cos(TAU * freq / SR)
    s1 = s2 = energy = 0.0
    denom = max(1, count - 1)
    for j in range(count):
        window = 0.5 - 0.5 * math.cos(TAU * j / denom)
        x = samples[start + j] * window
        energy += x * x
        s0 = x + coeff * s1 - s2
        s2 = s1
        s1 = s0
    power = s1 * s1 + s2 * s2 - coeff * s1 * s2
    return max(0.0, power), energy


def self_test(pcm, events, elapsed):
    checks = []

    def check(name, condition, detail):
        checks.append((name, bool(condition), detail))

    channels, width, rate, frames, reread = read_back_pcm()
    check("format_48k_16bit_stereo", channels == 2 and width == 2 and rate == SR,
          "channels=%d width=%d rate=%d" % (channels, width, rate))
    check("exact_1440000_frames", frames == N,
          "frames=%d duration=%.6fs" % (frames, frames / float(rate)))
    check("exact_30_seconds", abs(frames / float(rate) - 30.0) < 1e-12,
          "duration=%.9fs" % (frames / float(rate)))
    check("runtime_5_to_18_seconds", elapsed <= 18.0,
          "runtime=%.3fs" % elapsed)
    check("all_frozen_key_beats_mapped", all(events.get(key) for key in film_spec.KEY_BEATS),
          "mapped=%d/%d" % (sum(bool(events.get(key)) for key in film_spec.KEY_BEATS),
                             len(film_spec.KEY_BEATS)))

    finite = True
    peak = 0.0
    total = 0.0
    for i in range(N):
        l = pcm[2 * i] / 32768.0
        r = pcm[2 * i + 1] / 32768.0
        if not (math.isfinite(l) and math.isfinite(r)):
            finite = False
        peak = max(peak, abs(l), abs(r))
        total += l * l + r * r
    rms = math.sqrt(total / (2.0 * N))
    rms_db = db(rms)
    check("finite_nan_inf_free", finite, "finite=%s" % finite)
    check("peak_le_0_90", peak <= 0.90,
          "peak=%.6f (%.3f dBFS)" % (peak, db(peak)))
    check("rms_minus22_to_minus14", -22.0 <= rms_db <= -14.0,
          "rms=%.6f (%.3f dBFS)" % (rms, rms_db))

    edge_n = int(0.005 * SR)
    head_max = 0.0
    tail_max = 0.0
    for i in range(edge_n):
        head_max = max(head_max, abs(pcm[2 * i] / 32768.0), abs(pcm[2 * i + 1] / 32768.0))
        j = N - 1 - i
        tail_max = max(tail_max, abs(pcm[2 * j] / 32768.0), abs(pcm[2 * j + 1] / 32768.0))
    edge_ok = head_max == 0.0 and tail_max == 0.0
    check("head_tail_5ms_exact_zero", edge_ok,
          "head_peak=%.7f tail_peak=%.7f endpoints=0" % (head_max, tail_max))

    open_l = channel_rms(pcm, 0.0, 0.80, 0)
    open_r = channel_rms(pcm, 0.0, 0.80, 1)
    open_delta = db(open_l / open_r)
    check("fireplace_left_plus3db", open_delta >= 3.0,
          "L=%.6f R=%.6f delta=%.3f dB" % (open_l, open_r, open_delta))

    bonk_t = bt("f186_gold_bonk")
    bonk_before = window_rms(pcm, bonk_t - 0.18, 0.14)
    bonk_hit = window_rms(pcm, bonk_t, 0.10)
    bonk_gap = window_rms(pcm, bonk_t + 0.32, 0.16)
    bonk_rise = db(bonk_hit / bonk_before)
    bonk_drop = db(bonk_hit / bonk_gap)
    check("f186_gold_bonk_impact", bonk_rise >= 5.0 and bonk_drop >= 5.0,
          "rise=%+.3fdB post_gap_drop=%.3fdB" % (bonk_rise, bonk_drop))

    reset_t = bt("f312_reset_slap")
    surge_t = bt("f316_green_surge")
    reset_before = window_rms(pcm, reset_t - 0.12, 0.10)
    reset_clack = window_rms(pcm, reset_t, 0.10)
    reset_surge = window_rms(pcm, surge_t, 0.24)
    reset_rise = db(reset_surge / reset_before)
    check("f312_to_f316_reset_burst", reset_rise >= 7.0 and reset_clack > reset_before,
          "before=%.6f clack=%.6f surge=%.6f rise=%+.3fdB"
          % (reset_before, reset_clack, reset_surge, reset_rise))

    hush_start = bt("f520_slowmo_hush")
    hush_end = bt("f528_apex_click")
    hush_dur = (film_spec.KEY_BEATS["f528_apex_click"]
                - film_spec.KEY_BEATS["f520_slowmo_hush"]) / float(FPS)
    apex_dur = (536 - film_spec.KEY_BEATS["f528_apex_click"]) / float(FPS)
    hush_rms = window_rms(pcm, hush_start, hush_dur)
    apex_rms = window_rms(pcm, hush_end, apex_dur)
    hush_db = db(hush_rms)
    apex_jump = db(apex_rms / hush_rms)
    check("f520_f527_hush_le_minus32dbfs", hush_db <= -32.0,
          "rms=%.7f (%.3f dBFS)" % (hush_rms, hush_db))
    check("f528_f536_energy_jump_plus20db", apex_jump >= 20.0,
          "hush=%.7f apex=%.7f jump=%+.3fdB" % (hush_rms, apex_rms, apex_jump))

    # 从最终 PCM 独立做 Goertzel；终曲主旋律在合成阶段使用精确相位累加。
    names = {60: "C4", 64: "E4", 67: "G4", 69: "A4", 71: "B4", 72: "C5",
             74: "D5", 76: "E5", 77: "F5"}
    core_indices = (0, 1, 3, 5, 6, 9, 11, 14, 17, 19, 22, 26, 27, 28, 29)
    mono_start = int(25.45 * SR)
    mono = array.array("d", [0.0]) * (N - mono_start)
    for j, i in enumerate(range(mono_start, N)):
        mono[j] = 0.5 * (pcm[2 * i] + pcm[2 * i + 1]) / 32768.0

    pitch_results = []
    all_pitch_ok = True
    offsets = (-30, -20, -10, 0, 10, 20, 30)
    for note_index in core_indices:
        midi = FINALE_NOTES[note_index]
        expected = midi_hz(midi)
        event_t = FINALE_START + note_index * FINALE_STEP
        count = int((0.180 if note_index == 29 else 0.078) * SR)
        local_start = int(round((event_t + 0.012) * SR)) - mono_start
        local_start = max(0, min(len(mono) - count, local_start))
        powers = []
        for cents in offsets:
            freq = expected * (2.0 ** (cents / 1200.0))
            power, energy = goertzel_power(mono, local_start, count, freq)
            powers.append((power, energy))
        best_pos = max(range(len(offsets)), key=lambda k: powers[k][0])
        best_cents = offsets[best_pos]
        p_target, energy = powers[offsets.index(0)]
        concentration = p_target / max(1e-30, count * energy)
        semitone_below = expected * (2.0 ** (-1.0 / 12.0))
        semitone_above = expected * (2.0 ** (1.0 / 12.0))
        p_below, _ = goertzel_power(mono, local_start, count, semitone_below)
        p_above, _ = goertzel_power(mono, local_start, count, semitone_above)
        side_ratio = p_target / max(1e-30, p_below, p_above)
        ok = best_cents == 0 and concentration >= 0.004 and side_ratio >= 1.5
        all_pitch_ok = all_pitch_ok and ok
        pitch_results.append((note_index, names[midi], expected, best_cents,
                              concentration, side_ratio, ok))
    passed = sum(r[-1] for r in pitch_results)
    check("goertzel_finale_core_pitch_15_of_15_0cents",
          len(pitch_results) == 15 and passed == 15,
          "core_notes=%d passed=%d zero_cent=%d"
          % (len(pitch_results), passed, sum(r[3] == 0 for r in pitch_results)))

    chord_start = int(29.02 * SR) - mono_start
    chord_count = int(0.32 * SR)
    chord_ok = True
    chord_detail = []
    for midi in (60, 64, 67):
        power, energy = goertzel_power(mono, chord_start, chord_count, midi_hz(midi))
        concentration = power / max(1e-30, chord_count * energy)
        chord_ok = chord_ok and concentration >= 0.002
        chord_detail.append("%s:%.4f" % (names[midi], concentration))
    check("final_29s_c_major_chord", chord_ok, " ".join(chord_detail))

    return checks, {
        "peak": peak, "peak_db": db(peak), "rms": rms, "rms_db": rms_db,
        "head_max": head_max, "tail_max": tail_max,
        "open_left": open_l, "open_right": open_r, "open_delta": open_delta,
        "bonk_rise": bonk_rise, "bonk_drop": bonk_drop,
        "reset_rise": reset_rise, "hush_rms": hush_rms, "hush_db": hush_db,
        "apex_rms": apex_rms, "apex_jump": apex_jump,
        "pitch_results": pitch_results, "elapsed": elapsed,
    }


def main():
    started = os.times().elapsed
    os.makedirs(film_spec.OUTPUT_DIR, exist_ok=True)
    print("[SPEC] FPS=%d FRAME_END=%d SR=%d CH=2 BITS=16 FRAMES=%d DURATION=%.6fs"
          % (FPS, FRAME_END, SR, N, DURATION))
    print("[SOURCE] 100% Python stdlib; no external samples; film_spec imported read-only")
    print("[FINAL SCORE] We Wish You a Merry Christmas: %.6fs..29.000000s, step=%.6fs, notes=30"
          % (FINALE_START, FINALE_STEP))

    print("[BUILD] fireplace-left ambience + winter wind ...")
    ambience = build_ambience()
    print("[BUILD] original action-comedy score + exact public-domain finale ...")
    music = build_music()
    print("[BUILD] frame-locked high-dynamic Foley ...")
    foley, events = build_foley()

    print("[TIMELINE] all frozen KEY_BEATS:")
    for key in film_spec.KEY_BEATS:
        frame = film_spec.KEY_BEATS[key]
        print("  f%03d %8.5fs  %-44s %s"
              % (frame, BEAT_TIMES[key], BEAT_LABELS[key], ",".join(events[key])))

    print("[MIX] ambience + music + Foley with hush automation ...")
    dry_left = array.array("d", [0.0]) * N
    dry_right = array.array("d", [0.0]) * N
    a_l, a_r = ambience
    m_l, m_r = music
    f_l, f_r = foley
    hush_start = bt("f520_slowmo_hush")
    hush_end = bt("f528_apex_click")
    for i in range(N):
        t = i / SR
        ambience_gain = 0.020 if hush_start <= t < hush_end else 1.0
        dry_left[i] = a_l[i] * ambience_gain + 0.92 * m_l[i] + f_l[i]
        dry_right[i] = a_r[i] * ambience_gain + 0.92 * m_r[i] + f_r[i]

    print("[MASTER] stereo Schroeder reverb + tanh soft limit + exact 5ms zero edges ...")
    out_left, out_right = master_audio(dry_left, dry_right)
    pcm = write_wav(out_left, out_right)
    print("[WAV] %s" % film_spec.SOUNDTRACK_WAV)

    elapsed = os.times().elapsed - started
    checks, metrics = self_test(pcm, events, elapsed)
    print("[SELF-TEST]")
    for name, ok, detail in checks:
        print("  %s  %-42s %s" % ("PASS" if ok else "FAIL", name, detail))
    print("[GOERTZEL] independent final-PCM pitch verification:")
    for note_index, name, expected, cents, concentration, side_ratio, ok in metrics["pitch_results"]:
        print("  %s note[%02d] %-2s expected=%8.3fHz best_offset=%+3dcents "
              "concentration=%.4f target/side=%.2f"
              % ("PASS" if ok else "FAIL", note_index, name, expected, cents,
                 concentration, side_ratio))
    failed = [name for name, ok, _ in checks if not ok]
    if failed:
        print("[RESULT] FAIL: " + ", ".join(failed))
        return 1
    print("[RESULT] ALL SELF-TESTS PASS")
    print("[MASTER DATA] peak=%.6f (%.3f dBFS) rms=%.6f (%.3f dBFS) "
          "fireplace_L-R=%+.3f dB head5ms=%.7f tail5ms=%.7f runtime=%.3fs"
          % (metrics["peak"], metrics["peak_db"], metrics["rms"], metrics["rms_db"],
             metrics["open_delta"], metrics["head_max"], metrics["tail_max"], elapsed))
    print("[DYNAMIC DATA] f186_rise=%+.3fdB f186_gap_drop=%.3fdB "
          "f312_to_f316=%+.3fdB hush=%.3fdBFS f528_jump=%+.3fdB"
          % (metrics["bonk_rise"], metrics["bonk_drop"], metrics["reset_rise"],
             metrics["hush_db"], metrics["apex_jump"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
