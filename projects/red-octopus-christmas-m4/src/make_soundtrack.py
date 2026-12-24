#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_soundtrack.py — 《麦芽糖的圣诞礼物工坊 · Preparing Christmas Gifts》
30.000 s / 48 kHz / 16-bit 立体声 配乐 + 精准 Foley 合成器。

纯 Python 标准库: math / random / wave / array / struct / os / sys
  - 零外部音频素材, 零第三方依赖, 不触碰 GPU。
  - 时间轴全部由 film_spec.FPS / TOTAL_FRAMES / DURATION / KEY_BEATS 驱动,
    帧 -> 秒: t = frame / FPS  (与 spec_w3_audio.md 的 f572 = 23.83 s 口径一致)。

旋律来源 (传统圣诞歌谣, 逐音符校对, 未做任何走音改编):
  * Deck the Halls (威尔士传统, 4/4, C 大调)
      | G3F E2D2 | C2D2 E2C2 | DEFD E3D | C2B,2 C2 |
      | G3F E2D2 | C2D2 E2C2 | AAAA G3F | E2D2 C2 |
  * We Wish You a Merry Christmas (英格兰传统, 3/4, G 大调 -> C 大调移调)
      | G G/A/ G/F/ | E E E | A A/B/ A/G/ | F D D |
      | B B/c/ B/A/ | G E D/D/ | E A F | G2 |
    => C 大调: | C C D C B | A A A | D D E D C | B G G |
               | E E F E D | C A G G | A D B | C |

音轨分层:
  1. 环境床: 左侧壁炉柴火噼啪 + 低频炉火嗡鸣 / 右侧极轻窗外微风哨声
  2. Act 1 (f1-f225)     Deck the Halls 八音盒 + 木琴拨弦
     喜剧段 (f226-f355)  鼓腮弦乐上滑 / 起跳哨音 / BOING / 屁股墩 / 帽盖眼 + 冷场
  3. Act 2 (f356-f567)   灵光一闪 + 精灵忙碌进行曲 (渐快) + 推盒/叠盒/脚步 Foley
  4. 高潮 (f568-f720)    屏息 0.17 s -> 星光爆发 -> We Wish You a Merry Christmas 终曲
  5. 母带: Schroeder 立体声混响 + 前视限幅/软拐点 + 首尾淡入淡出 + 全项自检
"""
import math
import random
import wave
import array
import struct
import os
import sys

# ---------------------------------------------------------------------------
# 0. 冻结契约 (只读导入, 绝不修改 film_spec.py)
# ---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import film_spec as FS  # noqa: E402

FPS = float(FS.FPS)
TOTAL_FRAMES = int(FS.TOTAL_FRAMES)
DUR = float(FS.DURATION)
SR = 48000
N = int(round(SR * DUR))          # 1,440,000
KB = FS.KEY_BEATS
OUT_WAV = os.path.join(FS.PROJECT_ROOT, "output", "maiyatang_christmas_30s.wav")

TWO_PI = 2.0 * math.pi


def T(frame):
    """帧号 -> 秒 (f572 = 23.8333 s)"""
    return float(frame) / FPS


# ---------------------------------------------------------------------------
# 1. 音高工具
# ---------------------------------------------------------------------------
_NOTE_IDX = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def hz(name):
    """'C4' / 'F#5' / 'Bb3' -> Hz (A4 = 440.0)"""
    letter = name[0].upper()
    rest = name[1:]
    acc = 0
    while rest and rest[0] in "#b":
        acc += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    octave = int(rest)
    midi = 12 * (octave + 1) + _NOTE_IDX[letter] + acc
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


# ---------------------------------------------------------------------------
# 2. 混音总线
# ---------------------------------------------------------------------------
L = [0.0] * N      # 左声道 dry
R = [0.0] * N      # 右声道 dry
S = [0.0] * N      # 混响发送 (mono)


def mix_into(dst, src, i0, g):
    """把 src 以增益 g 叠加到 dst 的 i0 处 (切片 + zip, 走 C 层速度)"""
    if not src:
        return
    if i0 < 0:
        src = src[-i0:]
        i0 = 0
    n = len(src)
    if i0 + n > N:
        n = N - i0
        if n <= 0:
            return
        src = src[:n]
    seg = dst[i0:i0 + n]
    dst[i0:i0 + n] = [a + b * g for a, b in zip(seg, src)]


def put(t, mono, gain=1.0, pan=0.0, send=0.22):
    """在 t 秒放置一个单声道素材: 等功率声像 + 混响发送"""
    if not mono:
        return
    i0 = int(round(t * SR))
    th = (pan + 1.0) * math.pi / 4.0
    gl = gain * math.cos(th) * 1.41421356
    gr = gain * math.sin(th) * 1.41421356
    mix_into(L, mono, i0, gl)
    mix_into(R, mono, i0, gr)
    if send > 0.0:
        mix_into(S, mono, i0, gain * send)


# ---------------------------------------------------------------------------
# 3. 基础 DSP
# ---------------------------------------------------------------------------
def _attack(x, ms=1.5):
    k = int(SR * ms / 1000.0)
    n = len(x)
    if 0 < k < n:
        for i in range(k):
            x[i] *= i / float(k)
    return x


def _release(x, ms=8.0):
    k = int(SR * ms / 1000.0)
    n = len(x)
    if 0 < k < n:
        for i in range(k):
            x[n - 1 - i] *= i / float(k)
    return x


def _partials(freq, n, spec):
    """spec = [(倍频, 幅度, 衰减时间常数 tau 秒)] -> 指数衰减分音叠加"""
    out = [0.0] * n
    sn = math.sin
    for mult, amp, tau in spec:
        f = freq * mult
        if f >= 0.45 * SR or f < 20.0:
            continue
        m = n
        lim = int(tau * SR * 7.0)
        if lim < m:
            m = lim
        if m <= 8:
            continue
        w = TWO_PI * f / SR
        d = math.exp(-1.0 / (tau * SR))
        e = amp
        part = []
        ap = part.append
        for i in range(m):
            ap(sn(w * i) * e)
            e *= d
        seg = out[:m]
        out[:m] = [a + b for a, b in zip(seg, part)]
    return out


def onepole_lp(x, fc):
    a = math.exp(-TWO_PI * fc / SR)
    b = 1.0 - a
    y = 0.0
    out = []
    ap = out.append
    for v in x:
        y = b * v + a * y
        ap(y)
    return out


def onepole_hp(x, fc):
    lp = onepole_lp(x, fc)
    return [a - b for a, b in zip(x, lp)]


def biquad_bp(x, f0, q):
    """RBJ 带通 (constant 0 dB peak gain)"""
    w0 = TWO_PI * f0 / SR
    alpha = math.sin(w0) / (2.0 * q)
    a0 = 1.0 + alpha
    b0 = alpha / a0
    b2 = -alpha / a0
    a1 = -2.0 * math.cos(w0) / a0
    a2 = (1.0 - alpha) / a0
    x1 = x2 = y1 = y2 = 0.0
    out = []
    ap = out.append
    for v in x:
        y = b0 * v + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1
        x1 = v
        y2 = y1
        y1 = y
        ap(y)
    return out


def svf_bp_sweep(x, f0, f1, q):
    """状态变量带通, 中心频率 f0 -> f1 指数扫频 (whoosh 用)"""
    n = len(x)
    if n < 2:
        return list(x)
    ratio = (f1 / f0) ** (1.0 / n)
    fc = f0
    low = band = 0.0
    damp = 1.0 / q
    out = []
    ap = out.append
    for v in x:
        f = 2.0 * math.sin(math.pi * fc / SR)
        low += f * band
        high = v - low - damp * band
        band += f * high
        ap(band)
        fc *= ratio
    return out


def noise(n, seed):
    rnd = random.Random(seed)
    u = rnd.uniform
    return [u(-1.0, 1.0) for _ in range(n)]


def rms_of(buf):
    if not buf:
        return 0.0
    s = 0.0
    for v in buf:
        s += v * v
    return math.sqrt(s / len(buf))


def scale_to_rms(buf, target):
    r = rms_of(buf)
    if r <= 1e-12:
        return buf
    g = target / r
    return [v * g for v in buf]


def burst(dur, tau, seed, hp=0.0, lp=0.0, attack_ms=0.5):
    """指数衰减滤波噪声脉冲"""
    n = int(dur * SR)
    if n <= 8:
        return []
    x = noise(n, seed)
    if hp > 0.0:
        x = onepole_hp(x, hp)
    if lp > 0.0:
        x = onepole_lp(x, lp)
    d = math.exp(-1.0 / (tau * SR))
    e = 1.0
    out = []
    ap = out.append
    for v in x:
        ap(v * e)
        e *= d
    _attack(out, attack_ms)
    _release(out, 5.0)
    return out


def glide(f0, f1, dur, tau, harm=((1.0, 1.0),), curve=1.0, vib=0.0, vib_hz=0.0,
          swell=0.0, attack_ms=1.0):
    """音高滑动音: f0 -> f1 (指数), 指数衰减 tau, 可选颤音 / 渐强 swell"""
    n = int(dur * SR)
    if n <= 8:
        return []
    ph = 0.0
    d = math.exp(-1.0 / (tau * SR)) if tau > 0 else 1.0
    e = 1.0
    ratio = (f1 / f0) ** (1.0 / n)
    f = f0
    sn = math.sin
    out = []
    ap = out.append
    wv = TWO_PI * vib_hz / SR
    for i in range(n):
        ff = f
        if vib:
            ff = f * (1.0 + vib * sn(wv * i))
        ph += TWO_PI * ff / SR
        s = 0.0
        for h, a in harm:
            s += a * sn(ph * h)
        env = e
        if swell:
            u = i / float(n)
            env = e * ((1.0 - swell) + swell * u * u)
        ap(s * env)
        e *= d
        f *= ratio
    _attack(out, attack_ms)
    _release(out, min(12.0, dur * 1000.0 * 0.3))
    return out


# ---------------------------------------------------------------------------
# 4. 乐器 (带缓存, 重复音高只渲染一次)
# ---------------------------------------------------------------------------
_CACHE = {}


def _cached(key, fn):
    v = _CACHE.get(key)
    if v is None:
        v = fn()
        _CACHE[key] = v
    return v


def mbox(freq, dur=1.0, tau=0.42, tail=0.0, tail_tau=0.45):
    """八音盒 / 钢片琴: 基音 + 少量非谐泛音, 清脆温暖。
    tail > 0 时叠加一个慢衰减的低幅基音尾音 (快起音保证旋律清晰, 尾巴保留八音盒余韵)"""
    key = ("mbox", round(freq, 3), round(dur, 3), round(tau, 3), round(tail, 3), round(tail_tau, 3))

    def mk():
        n = int(dur * SR)
        spec = [(1.0, 1.0, tau), (2.0, 0.36, tau * 0.55),
                (3.0, 0.13, tau * 0.32), (4.0, 0.07, tau * 0.20),
                (5.4, 0.04, tau * 0.12)]
        if tail > 0.0:
            spec.append((1.0, tail, tail_tau))
        x = _partials(freq, n, tuple(spec))
        _attack(x, 1.2)
        _release(x, 12.0)
        return x
    return _cached(key, mk)


def xylo(freq, dur=0.35):
    """柔和木琴 / 马林巴拨弦"""
    key = ("xylo", round(freq, 3), round(dur, 3))

    def mk():
        n = int(dur * SR)
        x = _partials(freq, n, ((1.0, 1.0, 0.13), (4.0, 0.30, 0.05), (9.2, 0.10, 0.02)))
        _attack(x, 1.0)
        _release(x, 8.0)
        return x
    return _cached(key, mk)


def glock(freq, dur=1.6, tau=0.80, tail=0.0, tail_tau=0.50):
    """钟琴 / 铝板琴: 明亮金属泛音"""
    key = ("glock", round(freq, 3), round(dur, 3), round(tau, 3), round(tail, 3), round(tail_tau, 3))

    def mk():
        n = int(dur * SR)
        spec = [(1.0, 1.0, tau), (2.76, 0.45, tau * 0.56),
                (5.40, 0.22, tau * 0.28), (8.93, 0.10, tau * 0.15)]
        if tail > 0.0:
            spec.append((1.0, tail, tail_tau))
        x = _partials(freq, n, tuple(spec))
        _attack(x, 0.8)
        _release(x, 15.0)
        return x
    return _cached(key, mk)


def pizz(freq, dur=0.45):
    """拨弦 (低音提琴 / 大提琴拨奏)"""
    key = ("pizz", round(freq, 3), round(dur, 3))

    def mk():
        n = int(dur * SR)
        spec = []
        for h in range(1, 9):
            if freq * h > 6000.0:
                break
            spec.append((float(h), 1.0 / h, 0.20 / (1.0 + 0.35 * (h - 1))))
        x = _partials(freq, n, tuple(spec))
        _attack(x, 2.0)
        _release(x, 10.0)
        return x
    return _cached(key, mk)


def bass(freq, dur=0.6):
    """温暖低音: 正弦 + 少量 2/3 次谐波"""
    key = ("bass", round(freq, 3), round(dur, 3))

    def mk():
        n = int(dur * SR)
        x = _partials(freq, n, ((1.0, 1.0, 0.38), (2.0, 0.35, 0.22), (3.0, 0.12, 0.14)))
        _attack(x, 4.0)
        _release(x, 15.0)
        return x
    return _cached(key, mk)


def pad(freq, dur, att=0.09, rel=0.30):
    """温暖弦乐/铜管 Pad: 两个微失谐锯齿加法合成 (1/h^2 柔和滚降)"""
    key = ("pad", round(freq, 3), round(dur, 3), att, rel)

    def mk():
        n = int((dur + rel) * SR)
        out = [0.0] * n
        sn = math.sin
        for det in (-0.0035, 0.0035):
            f = freq * (1.0 + det)
            w = TWO_PI * f / SR
            for h in range(1, 6):
                fh = f * h
                if fh > 9000.0:
                    break
                a = 1.0 / (h * h)
                wm = w * h
                ph = 0.7 * h + (1.3 if det > 0 else 0.0)
                out = [x + a * sn(wm * i + ph) for i, x in enumerate(out)]
        na = int(att * SR)
        nr = int(rel * SR)
        env = [1.0] * n
        for i in range(min(na, n)):
            env[i] = 0.5 - 0.5 * math.cos(math.pi * i / float(na))
        for i in range(min(nr, n)):
            env[n - 1 - i] = min(env[n - 1 - i], 0.5 - 0.5 * math.cos(math.pi * i / float(nr)))
        return [x * e for x, e in zip(out, env)]
    return _cached(key, mk)


def harp(freq, dur=0.9):
    """竖琴拨弦"""
    key = ("harp", round(freq, 3), round(dur, 3))

    def mk():
        n = int(dur * SR)
        x = _partials(freq, n, ((1.0, 1.0, 0.45), (2.0, 0.42, 0.26), (3.0, 0.18, 0.15),
                                (4.0, 0.09, 0.10)))
        _attack(x, 1.0)
        _release(x, 15.0)
        return x
    return _cached(key, mk)


def sleigh(dur=0.15, bright=1.0):
    """雪橇铃: 高频非谐正弦簇 + 沙沙噪声"""
    key = ("sleigh", round(dur, 3), bright)

    def mk():
        n = int(dur * SR)
        out = [0.0] * n
        sn = math.sin
        tau = 0.045 * bright
        d = math.exp(-1.0 / (tau * SR))
        for k, f in enumerate((2850.0, 3720.0, 4460.0, 5290.0, 6180.0, 7350.0, 8620.0)):
            w = TWO_PI * f / SR
            ph = 0.9 * k
            e = 1.0 / (1.0 + 0.15 * k)
            for i in range(n):
                out[i] += sn(w * i + ph) * e
                e *= d
        nz = onepole_hp(noise(n, 4242), 5000.0)
        d2 = math.exp(-1.0 / (0.03 * SR))
        e2 = 0.8
        for i in range(n):
            out[i] += nz[i] * e2
            e2 *= d2
        _attack(out, 0.6)
        _release(out, 6.0)
        return out
    return _cached(key, mk)


def snare(dur=0.12, seed=5):
    key = ("snare", round(dur, 3), seed)

    def mk():
        n = int(dur * SR)
        x = onepole_hp(noise(n, seed), 1500.0)
        d = math.exp(-1.0 / (0.035 * SR))
        e = 1.0
        out = []
        ap = out.append
        for v in x:
            ap(v * e)
            e *= d
        w = TWO_PI * 190.0 / SR
        d2 = math.exp(-1.0 / (0.025 * SR))
        e2 = 0.8
        for i in range(n):
            out[i] += math.sin(w * i) * e2
            e2 *= d2
        _attack(out, 0.5)
        _release(out, 5.0)
        return out
    return _cached(key, mk)


def kick(dur=0.18):
    return glide(125.0, 48.0, dur, 0.05, harm=((1.0, 1.0), (2.0, 0.25)))


# ---------------------------------------------------------------------------
# 5. 特效音 (Foley)
# ---------------------------------------------------------------------------
def sfx_boing(dur=1.15):
    """经典皮克斯喜剧弹簧 BOING: 调频弹性低频 + 谐波滑音"""
    n = int(dur * SR)
    sn = math.sin
    ph = 0.0
    out = []
    ap = out.append
    for i in range(n):
        t = i / float(SR)
        wob = math.exp(-t * 3.0) * sn(TWO_PI * (11.5 - 3.0 * t) * t)
        base = 96.0 + 230.0 * math.exp(-t * 7.5) + 58.0 * math.exp(-t * 1.7) * sn(TWO_PI * 5.5 * t)
        f = base * (1.0 + 0.60 * wob)
        ph += TWO_PI * f / SR
        env = math.exp(-t * 3.3) * (1.0 - math.exp(-t * 500.0))
        s = (sn(ph) + 0.55 * sn(2.0 * ph) + 0.34 * sn(3.0 * ph)
             + 0.20 * sn(4.0 * ph) + 0.12 * sn(5.0 * ph) + 0.07 * sn(7.0 * ph))
        ap(s * env)
    _release(out, 25.0)
    click = burst(0.05, 0.008, 270, hp=1200.0)
    mix_into(out, click, 0, 0.9)
    hi = glide(900.0, 2100.0, 0.22, 0.07, harm=((1.0, 1.0), (2.0, 0.4)), vib=0.25, vib_hz=38.0)
    mix_into(out, hi, 0, 0.22)
    return out


def sfx_tension_pad(t0, t1):
    """鼓腮憋气前的低弦乐颤音渐强 (f226 -> f270)"""
    n = int((t1 - t0) * SR)
    out = [0.0] * n
    sn = math.sin
    for f, a in ((98.0, 1.0), (147.0, 0.6), (196.0, 0.8), (294.0, 0.35)):
        w = TWO_PI * f / SR
        for h in range(1, 4):
            out = [x + (a / h) * sn(w * h * i) for i, x in enumerate(out)]
    res = []
    ap = res.append
    for i, x in enumerate(out):
        u = i / float(n)
        trem = 0.55 + 0.45 * sn(TWO_PI * 12.0 * i / SR)
        ap(x * trem * (0.06 + 0.94 * u * u))
    _release(res, 18.0)
    return res


def sfx_whoosh(dur=0.22, f0=260.0, f1=2600.0, seed=372):
    n = int(dur * SR)
    x = svf_bp_sweep(noise(n, seed), f0, f1, 2.2)
    out = []
    ap = out.append
    for i, v in enumerate(x):
        u = i / float(n)
        ap(v * math.sin(math.pi * u) ** 1.5)
    _release(out, 6.0)
    return out


def sfx_scrape(dur, seed=416):
    """木桌推盒摩擦声: 带通噪声 + 粘滑抖动 + 低频木头共振"""
    n = int(dur * SR)
    x = noise(n, seed)
    a = biquad_bp(x, 820.0, 1.6)
    b = biquad_bp(x, 1650.0, 2.5)
    low = onepole_lp(x, 180.0)
    out = []
    ap = out.append
    for i in range(n):
        t = i / float(SR)
        stick = 0.55 + 0.45 * math.sin(TWO_PI * 7.3 * t + 1.7 * math.sin(TWO_PI * 1.3 * t))
        env = min(1.0, t / 0.12) * min(1.0, (dur - t) / 0.15)
        ap((a[i] * 1.0 + b[i] * 0.55 + low[i] * 1.4) * stick * env)
    return out


def sfx_step(seed, pitch=1.0):
    """小脚步哒哒声"""
    pat = burst(0.05, 0.010, seed, hp=700.0, lp=4200.0)
    th = glide(210.0 * pitch, 140.0 * pitch, 0.06, 0.018, harm=((1.0, 1.0), (2.0, 0.3)))
    out = [0.0] * int(0.08 * SR)
    mix_into(out, pat, 0, 0.9)
    mix_into(out, th, 0, 0.8)
    return out


# ---------------------------------------------------------------------------
# 6. 和声字典 + 旋律数据 (逐音符校对)
# ---------------------------------------------------------------------------
CH_BASS = {"C": "C3", "G": "G2", "G7": "G2", "F": "F2", "Am": "A2", "D7": "D3"}
CH_TRIAD = {"C": ("E4", "G4", "C5"), "G": ("D4", "G4", "B4"), "G7": ("F4", "G4", "B4"),
            "F": ("F4", "A4", "C5"), "Am": ("E4", "A4", "C5"), "D7": ("F#4", "A4", "C5")}

# Deck the Halls (C 大调 4/4): 每小节 = (旋律[(音名, 起拍, 时值拍)], 每拍和弦)
DECK_BARS = [
    ([("G5", 0.0, 1.5), ("F5", 1.5, 0.5), ("E5", 2.0, 1.0), ("D5", 3.0, 1.0)],
     ["C", "C", "G", "G"]),
    ([("C5", 0.0, 1.0), ("D5", 1.0, 1.0), ("E5", 2.0, 1.0), ("C5", 3.0, 1.0)],
     ["Am", "Am", "Am", "Am"]),
    ([("D5", 0.0, 0.5), ("E5", 0.5, 0.5), ("F5", 1.0, 0.5), ("D5", 1.5, 0.5),
      ("E5", 2.0, 1.5), ("D5", 3.5, 0.5)],
     ["G7", "G7", "C", "C"]),
    ([("C5", 0.0, 1.0), ("B4", 1.0, 1.0), ("C5", 2.0, 1.0)],
     ["G7", "G7", "C", "C"]),
    ([("G5", 0.0, 1.5), ("F5", 1.5, 0.5), ("E5", 2.0, 1.0), ("D5", 3.0, 1.0)],
     ["C", "C", "G", "G"]),
    ([("C5", 0.0, 1.0), ("D5", 1.0, 1.0), ("E5", 2.0, 1.0), ("C5", 3.0, 1.0)],
     ["Am", "Am", "Am", "Am"]),
    ([("A5", 0.0, 0.5), ("A5", 0.5, 0.5), ("A5", 1.0, 0.5), ("A5", 1.5, 0.5),
      ("G5", 2.0, 1.5), ("F5", 3.5, 0.5)],
     ["F", "F", "C", "C"]),
    ([("E5", 0.0, 1.0), ("D5", 1.0, 1.0), ("C5", 2.0, 2.0)],
     ["G7", "G7", "C", "C"]),
]

# We Wish You a Merry Christmas (C 大调 3/4): 7 小节 + 29.0 s 主和弦收束
WISH_BARS = [
    ([("C5", 0.0, 1.0), ("C5", 1.0, 0.5), ("D5", 1.5, 0.5), ("C5", 2.0, 0.5), ("B4", 2.5, 0.5)],
     ["C", "C", "C"]),
    ([("A4", 0.0, 1.0), ("A4", 1.0, 1.0), ("A4", 2.0, 1.0)],
     ["F", "F", "F"]),
    ([("D5", 0.0, 1.0), ("D5", 1.0, 0.5), ("E5", 1.5, 0.5), ("D5", 2.0, 0.5), ("C5", 2.5, 0.5)],
     ["D7", "D7", "D7"]),
    ([("B4", 0.0, 1.0), ("G4", 1.0, 1.0), ("G4", 2.0, 1.0)],
     ["G", "G", "G"]),
    ([("E5", 0.0, 1.0), ("E5", 1.0, 0.5), ("F5", 1.5, 0.5), ("E5", 2.0, 0.5), ("D5", 2.5, 0.5)],
     ["C", "C", "C"]),
    ([("C5", 0.0, 1.0), ("A4", 1.0, 1.0), ("G4", 2.0, 0.5), ("G4", 2.5, 0.5)],
     ["Am", "Am", "Am"]),
    ([("A4", 0.0, 1.0), ("D5", 1.0, 1.0), ("B4", 2.0, 1.0)],
     ["F", "F", "G7"]),
]


# ---------------------------------------------------------------------------
# 7. 环境床 (全程 0-30 s)
# ---------------------------------------------------------------------------
def build_ambience():
    rnd = random.Random(1225)
    u = rnd.uniform
    print("  [ambience] 壁炉 / 微风 ...")

    # --- 壁炉低频嗡鸣 + 柴火"呼"声 ---
    w = [u(-1.0, 1.0) for _ in range(N)]
    low = onepole_lp(w, 95.0)
    mid = onepole_lp(w, 430.0)
    fire = []
    ap = fire.append
    sn = math.sin
    for i in range(N):
        t = i / float(SR)
        lfo = (0.78 + 0.14 * sn(TWO_PI * 0.37 * t) + 0.08 * sn(TWO_PI * 1.13 * t + 0.7))
        ap((low[i] * 3.2 + mid[i] * 0.30) * lfo)
    fire = scale_to_rms(fire, 0.014)          # 约 -37 dBFS, 轻柔
    put(0.0, fire, gain=1.0, pan=-0.55, send=0.10)

    # --- 柴火噼啪 (稀疏脉冲, 左偏) ---
    t = 0.15
    k = 0
    while t < DUR - 0.3:
        t += rnd.expovariate(9.0)
        k += 1
        big = (k % 11 == 0)
        amp = (0.20 + 0.55 * rnd.random() ** 2.2) * (1.7 if big else 1.0)
        dur = 0.012 + 0.030 * rnd.random() * (1.6 if big else 1.0)
        c = burst(dur, dur * 0.28, 1000 + k, hp=900.0 + 2500.0 * rnd.random(),
                  lp=9000.0, attack_ms=0.2)
        put(t, c, gain=0.16 * amp, pan=-0.55 + 0.35 * (rnd.random() - 0.5), send=0.18)
        if big:
            th = glide(150.0, 70.0, 0.09, 0.03)
            put(t, th, gain=0.07 * amp, pan=-0.5, send=0.12)

    # --- 窗外圣诞夜微风哨声 (右偏, 极轻) ---
    w2 = [u(-1.0, 1.0) for _ in range(N)]
    whistle = biquad_bp(w2, 1040.0, 22.0)      # 窄带哨音
    air = biquad_bp(w2, 470.0, 2.5)           # 空气流动
    wind = []
    ap = wind.append
    for i in range(N):
        t = i / float(SR)
        lfo = (0.60 + 0.25 * sn(TWO_PI * 0.13 * t + 0.4)
               + 0.15 * sn(TWO_PI * 0.41 * t + 1.9))
        ap((whistle[i] * 1.0 + air[i] * 0.45) * lfo)
    wind = scale_to_rms(wind, 0.0065)         # 约 -44 dBFS
    put(0.0, wind, gain=1.0, pan=0.55, send=0.08)


# ---------------------------------------------------------------------------
# 8. Act 1 — Deck the Halls 八音盒 + 木琴 (f1-f225)
# ---------------------------------------------------------------------------
def build_act1():
    print("  [act1] Deck the Halls 八音盒 + 木琴 ...")
    beat = T(225) / 32.0                       # 8 小节 x 4 拍 = f225 (9.375 s)
    for b, (notes, chords) in enumerate(DECK_BARS):
        t0 = b * 4.0 * beat
        last_bar = (b == len(DECK_BARS) - 1)
        for nm, sb, db in notes:
            t = t0 + sb * beat
            hold = (last_bar and sb >= 2.0)
            d = 1.7 if hold else min(1.3, db * beat * 2.5 + 0.20)
            # 快起音 (tau 0.11) + 低幅慢尾音: 旋律线条清晰, 仍保留八音盒余韵
            put(t, mbox(hz(nm), d, 0.11, 0.14, 0.45), gain=0.30, pan=-0.12, send=0.34)
            put(t, xylo(hz(nm) / 2.0, 0.34), gain=0.10, pan=0.24, send=0.22)
        for k in range(4):
            tk = t0 + k * beat
            ch = chords[k]
            if k % 2 == 0:                     # 低音拨弦 1/3 拍
                put(tk, pizz(hz(CH_BASS[ch]), 0.50), gain=0.21 if k == 0 else 0.16,
                    pan=0.0, send=0.10)
            else:                              # 木琴和弦 2/4 拍 + 轻雪橇铃
                for j, nn in enumerate(CH_TRIAD[ch]):
                    put(tk + j * 0.012, xylo(hz(nn), 0.30), gain=0.085, pan=0.32, send=0.26)
                put(tk, sleigh(0.14), gain=0.032, pan=0.38, send=0.25)
    # 收尾钟琴琶音 (落在 f225 前)
    t9 = 7 * 4.0 * beat + 2.0 * beat
    for j, nm in enumerate(("C6", "E6", "G6", "C7")):
        put(t9 + 0.10 + j * 0.055, glock(hz(nm), 1.2), gain=0.11, pan=-0.2 + 0.15 * j, send=0.40)

    # 塞礼物点缀: f132 啵 / f166 叮 / f196 铃
    t = T(KB["stuff_reset_card"])
    pop = glide(560.0, 170.0, 0.10, 0.030, harm=((1.0, 1.0), (2.0, 0.35), (3.0, 0.12)))
    put(t, pop, gain=0.34, pan=-0.25, send=0.25)
    put(t, burst(0.03, 0.006, 132, hp=1500.0), gain=0.10, pan=-0.25, send=0.2)

    t = T(KB["stuff_m4_core"])
    put(t, glock(hz("E6"), 1.3), gain=0.26, pan=0.05, send=0.42)
    put(t + 0.07, glock(hz("B6"), 1.1), gain=0.17, pan=0.12, send=0.42)
    put(t, burst(0.04, 0.008, 166, hp=3000.0), gain=0.07, pan=0.05, send=0.3)

    t = T(KB["stuff_globe"])
    put(t, sleigh(0.18, 1.4), gain=0.16, pan=0.22, send=0.35)
    put(t + 0.075, sleigh(0.18, 1.4), gain=0.12, pan=0.30, send=0.35)
    put(t, glock(hz("G6"), 0.9), gain=0.10, pan=0.22, send=0.40)

    # 盒盖鼓胀摇晃 f214
    t = T(KB["lid_bulge_teeter"])
    wob = glide(300.0, 250.0, 0.34, 0.20, harm=((1.0, 1.0), (2.0, 0.4), (3.0, 0.2)),
                vib=0.07, vib_hz=7.0)
    put(t, wob, gain=0.085, pan=0.05, send=0.20)
    put(t + 0.05, burst(0.05, 0.012, 214, hp=400.0, lp=3000.0), gain=0.06, pan=0.05, send=0.2)


# ---------------------------------------------------------------------------
# 9. 喜剧爆点 (f226-f355)
# ---------------------------------------------------------------------------
def build_comedy():
    print("  [comedy] 鼓腮 / 起跳 / BOING / 屁股墩 / 帽盖眼 ...")
    t_boing = T(KB["lid_spring_boing"])

    # f226-f270 低弦乐颤音渐强, 到 BOING 戛然而止
    put(T(226), sfx_tension_pad(T(226), t_boing), gain=0.085, pan=0.0, send=0.30)

    # f236 鼓腮憋气短促弦乐上滑
    gl = glide(196.0, 587.3, 0.42, 0.0,
               harm=((1.0, 1.0), (2.0, 0.55), (3.0, 0.38), (4.0, 0.25), (5.0, 0.16), (6.0, 0.10)),
               swell=0.85, attack_ms=25.0)
    put(T(KB["puff_cheeks"]), gl, gain=0.22, pan=-0.08, send=0.30)

    # f258 跳起轻盈上扬哨音
    wh = glide(480.0, 1560.0, 0.30, 0.0, harm=((1.0, 1.0), (2.0, 0.16)),
               vib=0.018, vib_hz=28.0, swell=0.35, attack_ms=12.0)
    put(T(KB["jump_onto_lid"]), wh, gain=0.21, pan=0.06, send=0.32)
    put(T(KB["jump_onto_lid"]), burst(0.30, 0.12, 258, hp=2500.0), gain=0.035, pan=0.06, send=0.3)

    # f270 弹簧 BOING!
    put(t_boing, sfx_boing(1.15), gain=0.56, pan=0.0, send=0.26)
    put(t_boing, burst(0.06, 0.012, 270, hp=300.0, lp=6000.0), gain=0.16, pan=0.0, send=0.2)

    # f276-f288 翻跟头下落哨音
    fall = glide(1420.0, 360.0, 0.56, 0.0, harm=((1.0, 1.0), (2.0, 0.14)),
                 vib=0.02, vib_hz=24.0, swell=0.25, attack_ms=15.0)
    put(T(276), fall, gain=0.13, pan=-0.10, send=0.32)

    # f290 软萌屁股墩 "噗通" + 小铃铛
    t = T(KB["butt_land_oof"])
    put(t, glide(150.0, 52.0, 0.26, 0.085, harm=((1.0, 1.0), (2.0, 0.35), (3.0, 0.12))),
        gain=0.55, pan=-0.05, send=0.14)
    put(t, burst(0.14, 0.045, 290, hp=120.0, lp=900.0), gain=0.26, pan=-0.05, send=0.2)
    put(t + 0.045, sleigh(0.16, 1.3), gain=0.11, pan=0.18, send=0.35)
    put(t + 0.115, sleigh(0.16, 1.3), gain=0.08, pan=0.24, send=0.35)

    # f296 圣诞帽滑落盖眼 "啪嗒" (轻柔布料) -> 之后 2 s 冷场只剩壁炉
    t = T(KB["hat_flop_eyes"])
    put(t, burst(0.10, 0.028, 296, hp=250.0, lp=1800.0), gain=0.22, pan=0.05, send=0.22)
    put(t, glide(130.0, 72.0, 0.10, 0.035), gain=0.20, pan=0.05, send=0.15)
    put(t + 0.055, burst(0.08, 0.022, 297, hp=300.0, lp=1500.0), gain=0.12, pan=0.08, send=0.22)


# ---------------------------------------------------------------------------
# 10. Act 2 — 灵光一闪 + 精灵忙碌进行曲 (f356-f567)
# ---------------------------------------------------------------------------
def build_act2():
    print("  [act2] 灵光一闪 + 精灵进行曲 (渐快) + Foley ...")

    # f356 轻声 "?" 拨弦, 打破冷场
    put(T(356), pizz(hz("G3"), 0.5), gain=0.13, pan=-0.1, send=0.25)
    put(T(356) + 0.22, pizz(hz("B3"), 0.5), gain=0.12, pan=0.1, send=0.25)

    # f372 小帽翻起 "呼噗"
    t = T(KB["push_hat_up"])
    put(t, sfx_whoosh(0.20, 280.0, 2800.0, 372), gain=0.28, pan=0.0, send=0.25)
    put(t + 0.15, burst(0.16, 0.05, 373, hp=200.0, lp=2200.0), gain=0.24, pan=0.02, send=0.25)
    put(t + 0.16, glide(240.0, 520.0, 0.09, 0.04, harm=((1.0, 1.0), (2.0, 0.3))),
        gain=0.10, pan=0.02, send=0.25)

    # f390 灵光一闪 "叮—✨" 钟琴 + 微弱和弦闪耀
    t = T(KB["idea_ding"])
    put(t, glock(hz("C7"), 2.0), gain=0.42, pan=0.0, send=0.48)
    put(t, glock(hz("G6"), 1.8), gain=0.24, pan=-0.15, send=0.48)
    put(t + 0.045, glock(hz("E7"), 1.6), gain=0.20, pan=0.15, send=0.48)
    put(t, burst(0.05, 0.010, 390, hp=5000.0), gain=0.10, pan=0.0, send=0.35)
    for j, nm in enumerate(("C5", "E5", "G5", "C6")):
        put(t + 0.05 + j * 0.045, pad(hz(nm), 0.55, att=0.05, rel=0.45), gain=0.055,
            pan=-0.3 + 0.2 * j, send=0.45)
    rnd = random.Random(390)
    for j in range(10):
        tt = t + 0.10 + 0.09 * j + 0.03 * rnd.random()
        nm = ("E6", "G6", "C7", "E7", "G7", "D7")[(j * 3) % 6]
        put(tt, glock(hz(nm), 0.7), gain=0.055 * (1.0 - j / 14.0),
            pan=-0.5 + rnd.random(), send=0.45)

    # ---------------- 精灵忙碌进行曲 (渐快) ----------------
    # 旋律 = Deck the Halls 前 4 小节 (16 拍) + 属七和弦上行 8 拍 = 24 拍
    t_start = T(KB["hop_up_ready"])                       # f404
    t_end = T(KB["climb_with_star_done"]) - 0.40          # 22.517 s
    nbeats = 24
    w = [1.0 - 0.24 * (i / float(nbeats - 1)) for i in range(nbeats)]
    tot = sum(w)
    span = t_end - t_start
    bt = [t_start + span * sum(w[:i]) / tot for i in range(nbeats)]
    bl = [span * w[i] / tot for i in range(nbeats)]

    vamp = ["G4", "A4", "B4", "C5", "D5", "E5", "F5", "G5"]
    for b in range(4):
        notes, chords = DECK_BARS[b]
        for nm, sb, db in notes:
            t = bt[b * 4] + sb * bl[b * 4]
            d = max(0.20, db * bl[b * 4] * 2.2 + 0.12)
            put(t, xylo(hz(nm), min(0.45, d)), gain=0.25, pan=-0.15, send=0.24)
            put(t, mbox(hz(nm) * 2.0, d, 0.10, 0.10, 0.30), gain=0.15, pan=0.15, send=0.30)
        for k in range(4):
            i = b * 4 + k
            t = bt[i]
            ch = chords[k]
            if k % 2 == 0:
                put(t, pizz(hz(CH_BASS[ch]), 0.45), gain=0.24 if k == 0 else 0.17,
                    pan=0.0, send=0.10)
                put(t, kick(0.16 if k == 0 else 0.14), gain=0.22 if k == 0 else 0.15,
                    pan=0.0, send=0.08)
                put(t, sleigh(0.16, 1.2 if k == 0 else 1.0), gain=0.085 if k == 0 else 0.060,
                    pan=0.35, send=0.25)
            else:
                for j, nn in enumerate(CH_TRIAD[ch]):
                    put(t + j * 0.010, pizz(hz(nn), 0.28), gain=0.085, pan=-0.30, send=0.22)
                put(t, snare(0.11, 5 + (i % 3)), gain=0.075, pan=0.18, send=0.20)
                put(t, sleigh(0.13), gain=0.050, pan=0.35, send=0.25)
    for j in range(8):                                    # 属七和弦上行, 推向悬停
        i = 16 + j
        t = bt[i]
        put(t, xylo(hz(vamp[j]), 0.30), gain=0.20 + 0.012 * j, pan=-0.20 + 0.05 * j, send=0.26)
        put(t, mbox(hz(vamp[j]) * 2.0, 0.40, 0.10, 0.10, 0.30), gain=0.11 + 0.008 * j, pan=0.20, send=0.30)
        if j % 2 == 0:
            put(t, pizz(hz("G2"), 0.45), gain=0.24, pan=0.0, send=0.10)
            put(t, kick(0.16), gain=0.22, pan=0.0, send=0.08)
            put(t, sleigh(0.16, 1.2), gain=0.085, pan=0.35, send=0.25)
        else:
            for jj, nn in enumerate(CH_TRIAD["G7"]):
                put(t + jj * 0.010, pizz(hz(nn), 0.28), gain=0.085, pan=-0.30, send=0.22)
            put(t, snare(0.11, 9 + (j % 3)), gain=0.075, pan=0.18, send=0.20)
            put(t, sleigh(0.13), gain=0.050, pan=0.35, send=0.25)

    # f416-f470 推绿盒: 木桌轻微摩擦
    t0 = T(KB["push_gift2_start"])
    t1 = T(KB["push_gift2_done"])
    put(t0, sfx_scrape(t1 - t0, 416), gain=0.085, pan=0.15, send=0.18)

    # f518 抱放蓝盒轻墩声
    t = T(KB["stack_gift3_done"])
    put(t, glide(118.0, 62.0, 0.20, 0.075, harm=((1.0, 1.0), (2.0, 0.3))),
        gain=0.30, pan=0.20, send=0.14)
    put(t, burst(0.07, 0.016, 518, hp=300.0, lp=2500.0), gain=0.15, pan=0.20, send=0.2)
    put(t, biquad_bp(noise(int(0.05 * SR), 519), 780.0, 3.0), gain=0.07, pan=0.20, send=0.2)

    # f524-f550 小脚步哒哒声 (爬顶, 略微加速)
    t0 = T(524)
    t1 = T(KB["climb_with_star_done"])
    tt = t0
    k = 0
    while tt < t1 - 0.02:
        put(tt, sfx_step(2400 + k, 1.0 + 0.06 * (k % 2)), gain=0.15,
            pan=0.25 - 0.5 * (k % 2), send=0.18)
        tt += 0.150 - 0.012 * min(k, 6)
        k += 1

    # f550 之后: 属七和弦悬停渐强 -> f568 屏息
    t0 = t_end
    t1 = T(KB["star_touch_freeze"]) - 0.055
    dur = t1 - t0
    for nm, g in (("G2", 0.10), ("D3", 0.075), ("F3", 0.075), ("B3", 0.070), ("G4", 0.045)):
        put(t0, pad(hz(nm), dur, att=0.10, rel=0.04), gain=g, pan=0.0, send=0.30)
    rise = glide(620.0, 1240.0, dur, 0.0, harm=((1.0, 1.0), (2.0, 0.2)),
                 vib=0.012, vib_hz=9.0, swell=0.9, attack_ms=40.0)
    put(t0, rise, gain=0.045, pan=0.0, send=0.35)


# ---------------------------------------------------------------------------
# 11. 高潮 — 屏息 / 星光爆发 / We Wish You a Merry Christmas 终曲
# ---------------------------------------------------------------------------
def build_finale():
    print("  [finale] 星光爆发 + We Wish You a Merry Christmas ...")
    t_burst = T(KB["star_ignite_burst"])          # f572 = 23.8333 s
    t_mel = T(580)                                # 24.1667 s
    t_final = 29.0                                # 终和弦落点

    # --- f572 轰然绽放 ---
    scale = ["C3", "D3", "E3", "F3", "G3", "A3", "B3",
             "C4", "D4", "E4", "F4", "G4", "A4", "B4",
             "C5", "D5", "E5", "F5", "G5", "A5", "B5", "C6"]
    step = 0.0205
    for j, nm in enumerate(scale):
        put(t_burst + j * step, harp(hz(nm), 1.1), gain=0.11 + 0.004 * j,
            pan=-0.6 + 1.2 * j / (len(scale) - 1.0), send=0.40)
    put(t_burst, glock(hz("C6"), 2.6), gain=0.34, pan=-0.1, send=0.50)
    put(t_burst, glock(hz("C7"), 2.2), gain=0.22, pan=0.1, send=0.50)
    put(t_burst, glock(hz("G6"), 2.0), gain=0.16, pan=0.0, send=0.50)
    put(t_burst, burst(1.6, 0.42, 572, hp=4500.0, attack_ms=3.0), gain=0.13, pan=0.0, send=0.40)
    put(t_burst, glide(110.0, 55.0, 0.45, 0.16, harm=((1.0, 1.0), (2.0, 0.3))),
        gain=0.30, pan=0.0, send=0.12)
    put(t_burst, sleigh(0.22, 1.6), gain=0.14, pan=0.3, send=0.35)
    put(t_burst + 0.06, sleigh(0.22, 1.6), gain=0.11, pan=-0.3, send=0.35)
    swell = t_mel - t_burst
    for nm, g in (("C3", 0.13), ("G3", 0.10), ("C4", 0.10), ("E4", 0.09), ("G4", 0.08), ("C5", 0.06)):
        put(t_burst, pad(hz(nm), swell, att=0.03, rel=0.35), gain=g, pan=0.0, send=0.38)

    # --- We Wish You a Merry Christmas (C 大调 3/4, 逐音符精准) ---
    beat = (t_final - t_mel) / 21.0               # 7 小节 = 21 拍 -> 终和弦恰在 29.0 s
    for b, (notes, chords) in enumerate(WISH_BARS):
        tb = t_mel + b * 3.0 * beat
        for nm, sb, db in notes:
            t = tb + sb * beat
            d = max(0.22, min(1.3, db * beat * 2.5 + 0.20))
            put(t, mbox(hz(nm), d, 0.12, 0.15, 0.50), gain=0.30, pan=-0.10, send=0.36)
            put(t, glock(hz(nm) * 2.0, d, 0.14, 0.10, 0.40), gain=0.085, pan=0.12, send=0.42)
            put(t, xylo(hz(nm), 0.32), gain=0.085, pan=0.25, send=0.24)
        for k in range(3):
            put(tb + k * beat, sleigh(0.15, 1.2 if k == 0 else 1.0),
                gain=0.085 if k == 0 else 0.055, pan=0.35, send=0.28)
        # 和声 Pad + 低音 (小节内换和弦按拍切分)
        k = 0
        while k < 3:
            ch = chords[k]
            k2 = k
            while k2 + 1 < 3 and chords[k2 + 1] == ch:
                k2 += 1
            t0 = tb + k * beat
            d = (k2 - k + 1) * beat
            put(t0, bass(hz(CH_BASS[ch]), max(0.5, d * 1.05)), gain=0.22, pan=0.0, send=0.08)
            for j, nn in enumerate(CH_TRIAD[ch]):
                put(t0, pad(hz(nn), d, att=0.06, rel=0.30), gain=0.085,
                    pan=-0.35 + 0.35 * j, send=0.36)
            top = CH_TRIAD[ch][2]
            put(t0, pad(hz(top) * 2.0, d, att=0.08, rel=0.30), gain=0.040, pan=0.0, send=0.40)
            k = k2 + 1

    # --- 29.0 s 饱满主和弦收束 ---
    for j, nm in enumerate(("C3", "G3", "C4", "E4", "G4", "C5")):
        put(t_final, pad(hz(nm), 0.95, att=0.05, rel=0.35), gain=0.11,
            pan=-0.4 + 0.16 * j, send=0.40)
    put(t_final, bass(hz("C2"), 1.0), gain=0.26, pan=0.0, send=0.08)
    put(t_final, bass(hz("C3"), 1.0), gain=0.16, pan=0.0, send=0.08)
    put(t_final, glock(hz("C6"), 1.6), gain=0.17, pan=-0.1, send=0.48)
    put(t_final, glock(hz("C7"), 1.4), gain=0.10, pan=0.1, send=0.48)
    put(t_final, mbox(hz("C5"), 1.3, 0.45), gain=0.32, pan=-0.1, send=0.36)
    put(t_final, sleigh(0.22, 1.5), gain=0.10, pan=0.35, send=0.30)
    for j, nm in enumerate(("C5", "E5", "G5", "C6", "E6", "G6", "C7")):
        put(t_final + 0.03 + j * 0.045, harp(hz(nm), 0.9), gain=0.075,
            pan=-0.5 + 1.0 * j / 6.0, send=0.42)

    # 星屑点缀 (终曲全程)
    rnd = random.Random(602)
    tt = t_mel + 0.3
    while tt < t_final - 0.2:
        nm = ("C6", "E6", "G6", "C7", "E7", "D7", "G7")[rnd.randrange(7)]
        put(tt, glock(hz(nm), 0.8), gain=0.035 + 0.02 * rnd.random(),
            pan=-0.6 + 1.2 * rnd.random(), send=0.45)
        tt += 0.22 + 0.28 * rnd.random()


def freeze_shimmer():
    """f568-f571 屏息段唯一保留的一丝空灵微光高频"""
    t0 = T(KB["star_touch_freeze"])
    t1 = T(KB["star_ignite_burst"])
    n = int((t1 - t0 + 0.02) * SR)
    out = [0.0] * n
    sn = math.sin
    for f, a in ((5274.0, 1.0), (7040.0, 0.8), (8372.0, 0.6), (10548.0, 0.4)):
        w = TWO_PI * f / SR
        out = [x + a * sn(w * i) for i, x in enumerate(out)]
    env = []
    for i in range(n):
        u = i / float(n)
        env.append(0.5 - 0.5 * math.cos(TWO_PI * u))
    return [x * e * 0.0011 for x, e in zip(out, env)]


# ---------------------------------------------------------------------------
# 12. 母带: Schroeder 混响 + 限幅 + 淡入淡出
# ---------------------------------------------------------------------------
def _comb(x, d, fb, damp):
    n = len(x)
    buf = [0.0] * d
    out = [0.0] * n
    idx = 0
    filt = 0.0
    k = 1.0 - damp
    for i in range(n):
        y = buf[idx]
        filt = y * k + filt * damp
        buf[idx] = x[i] + filt * fb
        out[i] = y
        idx += 1
        if idx == d:
            idx = 0
    return out


def _allpass(x, d, g=0.5):
    n = len(x)
    buf = [0.0] * d
    out = [0.0] * n
    idx = 0
    for i in range(n):
        b = buf[idx]
        v = x[i] + b * g
        buf[idx] = v
        out[i] = b - v * g
        idx += 1
        if idx == d:
            idx = 0
    return out


def schroeder(x, spread=0):
    combs = (1293, 1390, 1548, 1694)
    aps = (605, 480)
    acc = [0.0] * len(x)
    for d in combs:
        c = _comb(x, d + spread, 0.82, 0.30)
        acc = [a + b for a, b in zip(acc, c)]
    for d in aps:
        acc = _allpass(acc, d + spread, 0.5)
    return acc


def limiter(Lb, Rb, ceil=0.89, block=64, k=6):
    """前视峰值限幅 (块最大值 + 前后 min 滤波 + 一阶平滑 + 线性插值)"""
    n = len(Lb)
    nb = (n + block - 1) // block
    pk = [0.0] * nb
    for b in range(nb):
        i0 = b * block
        i1 = min(n, i0 + block)
        m = 0.0
        for i in range(i0, i1):
            a = Lb[i]
            if a < 0.0:
                a = -a
            c = Rb[i]
            if c < 0.0:
                c = -c
            if a > m:
                m = a
            if c > m:
                m = c
        pk[b] = m
    g = [1.0 if p <= ceil else ceil / p for p in pk]
    gm = [1.0] * nb
    for b in range(nb):
        lo = b - k
        if lo < 0:
            lo = 0
        hi = b + k + 1
        if hi > nb:
            hi = nb
        m = 1.0
        for j in range(lo, hi):
            if g[j] < m:
                m = g[j]
        gm[b] = m
    sm = [1.0] * nb
    cur = 1.0
    for b in range(nb):
        tgt = gm[b]
        if tgt < cur:
            cur = tgt
        else:
            cur = cur + (tgt - cur) * 0.20
        sm[b] = cur
    gain = [1.0] * n
    for b in range(nb):
        i0 = b * block
        i1 = min(n, i0 + block)
        g0 = sm[b]
        g1 = sm[b + 1] if b + 1 < nb else g0
        for i in range(i0, i1):
            gain[i] = g0 + (g1 - g0) * ((i - i0) / float(block))
    return [a * g for a, g in zip(Lb, gain)], [a * g for a, g in zip(Rb, gain)]


def soft_clip(x, th=0.80, ceil=0.89):
    """软拐点安全网: |x| <= th 线性, 以上 tanh 压缩到 ceil"""
    out = []
    ap = out.append
    span = ceil - th
    for v in x:
        a = v if v >= 0.0 else -v
        if a <= th:
            ap(v)
        else:
            y = th + span * math.tanh((a - th) / span)
            ap(y if v >= 0.0 else -y)
    return out


def master():
    print("  [master] Schroeder 立体声混响 ...")
    wetL = schroeder(S, 0)
    wetR = schroeder(S, 23)
    WET = 0.30
    Lb = [a + WET * b for a, b in zip(L, wetL)]
    Rb = [a + WET * b for a, b in zip(R, wetR)]

    # --- f568-f571 屏息: 全场收静, 仅留微光高频 ---
    i_a = int(round(T(KB["star_touch_freeze"]) * SR))
    i_b = int(round(T(KB["star_ignite_burst"]) * SR))
    gd = 0.02
    ramp = int(0.012 * SR)
    for i in range(i_a - ramp, i_a + 8):
        if 0 <= i < N:
            u = (i - (i_a - ramp)) / float(ramp + 8)
            u = 0.0 if u < 0.0 else (1.0 if u > 1.0 else u)
            gk = 1.0 + (gd - 1.0) * (0.5 - 0.5 * math.cos(math.pi * u))
            Lb[i] *= gk
            Rb[i] *= gk
    for i in range(i_a + 8, i_b):
        Lb[i] *= gd
        Rb[i] *= gd
    rel = int(0.002 * SR)
    for i in range(i_b - rel // 2, i_b + rel // 2 + 1):
        if 0 <= i < N:
            u = (i - (i_b - rel // 2)) / float(rel)
            u = 0.0 if u < 0.0 else (1.0 if u > 1.0 else u)
            gk = gd + (1.0 - gd) * u
            Lb[i] *= gk
            Rb[i] *= gk
    sh = freeze_shimmer()
    mix_into(Lb, sh, i_a, 1.0)
    mix_into(Rb, sh, i_a, 1.0)

    # --- 响度归一 (目标 RMS -18.5 dBFS) ---
    s = 0.0
    for a, b in zip(Lb, Rb):
        s += a * a + b * b
    cur = math.sqrt(s / (2.0 * N))
    target = 10.0 ** (-18.5 / 20.0)
    g = target / cur
    print("  [master] 归一前 RMS = %.2f dBFS, 增益 x%.3f" % (20.0 * math.log10(cur), g))
    Lb = [a * g for a in Lb]
    Rb = [a * g for a in Rb]

    # --- 限幅 + 软拐点 ---
    print("  [master] 前视限幅 + 软拐点 ...")
    Lb, Rb = limiter(Lb, Rb, ceil=0.885)
    Lb = soft_clip(Lb)
    Rb = soft_clip(Rb)

    # --- 首 0.12 s 淡入 / 尾 0.6 s cos 淡出至严格 0 ---
    n_in = int(0.12 * SR)
    for i in range(n_in):
        u = i / float(n_in)
        gk = 0.5 - 0.5 * math.cos(math.pi * u)
        Lb[i] *= gk
        Rb[i] *= gk
    n_out = int(0.6 * SR)
    for i in range(n_out):
        idx = N - 1 - i
        u = i / float(n_out)
        gk = 0.5 - 0.5 * math.cos(math.pi * u)
        Lb[idx] *= gk
        Rb[idx] *= gk
    Lb[N - 1] = 0.0
    Rb[N - 1] = 0.0
    Lb[0] = 0.0
    Rb[0] = 0.0
    return Lb, Rb


def write_wav(Lb, Rb):
    out = array.array("h", [0]) * (2 * N)
    for i in range(N):
        a = Lb[i]
        b = Rb[i]
        if a > 0.889:
            a = 0.889
        elif a < -0.889:
            a = -0.889
        if b > 0.889:
            b = 0.889
        elif b < -0.889:
            b = -0.889
        out[2 * i] = int(round(a * 32767.0))
        out[2 * i + 1] = int(round(b * 32767.0))
    d = os.path.dirname(OUT_WAV)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    w = wave.open(OUT_WAV, "wb")
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(out.tobytes())
    w.close()


# ---------------------------------------------------------------------------
# 13. 自检
# ---------------------------------------------------------------------------
def _win_rms(data, i0, i1):
    i0 = max(0, i0)
    i1 = min(len(data) // 2, i1)
    if i1 <= i0:
        return 0.0
    s = 0.0
    for i in range(i0, i1):
        a = data[2 * i] / 32768.0
        b = data[2 * i + 1] / 32768.0
        s += a * a + b * b
    return math.sqrt(s / (2.0 * (i1 - i0)))


def _db(x):
    return 20.0 * math.log10(x) if x > 1e-12 else -240.0


def selfcheck():
    print("")
    print("=" * 68)
    print(" 自检报告  %s" % os.path.basename(OUT_WAV))
    print("=" * 68)
    ok_all = True

    def item(name, ok, detail):
        nonlocal ok_all
        print(" [%s] %-34s %s" % ("PASS" if ok else "FAIL", name, detail))
        if not ok:
            ok_all = False

    w = wave.open(OUT_WAV, "rb")
    nch = w.getnchannels()
    sw = w.getsampwidth()
    fr = w.getframerate()
    nf = w.getnframes()
    raw = w.readframes(nf)
    w.close()
    data = array.array("h")
    data.frombytes(raw)

    with open(OUT_WAV, "rb") as f:
        hdr = f.read(44)
    riff, rsize, wave_id = struct.unpack("<4sI4s", hdr[0:12])
    fmt_id, fmt_size, fmt_tag, ch2, sr2, byte_rate, align, bits = struct.unpack("<4sIHHIIHH", hdr[12:36])

    item("帧数 1,440,000 = 30.000000 s",
         nf == 1440000 and abs(nf / float(fr) - 30.0) < 1e-9,
         "frames=%d  dur=%.6f s" % (nf, nf / float(fr)))
    item("采样率 48000 Hz", fr == 48000 and sr2 == 48000, "wave=%d header=%d" % (fr, sr2))
    item("位深 16-bit", sw == 2 and bits == 16, "sampwidth=%d bits=%d" % (sw, bits))
    item("2 声道立体声", nch == 2 and ch2 == 2, "channels=%d header=%d" % (nch, ch2))
    item("RIFF/WAVE 头合法",
         riff == b"RIFF" and wave_id == b"WAVE" and fmt_id == b"fmt " and fmt_tag == 1,
         "riff=%s wave=%s fmt=%s pcm=%d" % (riff, wave_id, fmt_id, fmt_tag))

    bad = 0
    peak = 0
    s = 0.0
    for i in range(nf):
        a = data[2 * i]
        b = data[2 * i + 1]
        if a == -32768 or b == -32768:
            bad += 1
        aa = abs(a)
        bb = abs(b)
        if aa > peak:
            peak = aa
        if bb > peak:
            peak = bb
        s += (a / 32768.0) ** 2 + (b / 32768.0) ** 2
    peak_f = peak / 32768.0
    rms_f = math.sqrt(s / (2.0 * nf))
    item("无 NaN/Inf / 无满幅削波", bad == 0, "saturated=%d" % bad)
    item("峰值 <= 0.95 (零削波)", peak_f <= 0.95,
         "peak=%.4f (%.2f dBFS)" % (peak_f, _db(peak_f)))
    item("整体 RMS -22 ~ -14 dBFS", -22.0 <= _db(rms_f) <= -14.0,
         "rms=%.4f (%.2f dBFS)" % (rms_f, _db(rms_f)))

    def at(f, span_frames):
        i0 = int(round(T(f) * SR))
        return i0, i0 + int(round(span_frames / FPS * SR))

    i0, i1 = at(KB["lid_spring_boing"], 6)
    pre = _win_rms(data, i0 - int(0.25 * SR), i0)
    post = _win_rms(data, i0, i1)
    item("f270 弹簧 BOING 爆点", _db(post) - _db(pre) >= 6.0,
         "前 %.1f dB -> 后 %.1f dB (跃升 %+.1f dB)" % (_db(pre), _db(post), _db(post) - _db(pre)))

    i0, i1 = at(KB["idea_ding"], 6)
    pre = _win_rms(data, i0 - int(0.25 * SR), i0)
    post = _win_rms(data, i0, i1)
    item("f390 灵光一闪 叮", _db(post) - _db(pre) >= 6.0,
         "前 %.1f dB -> 后 %.1f dB (跃升 %+.1f dB)" % (_db(pre), _db(post), _db(post) - _db(pre)))

    fz0, fz1 = at(KB["star_touch_freeze"], 4)
    bz0, bz1 = at(KB["star_ignite_burst"], 18)
    fr_rms = _win_rms(data, fz0 + int(0.02 * SR), fz1 - int(0.004 * SR))
    bu_rms = _win_rms(data, bz0, bz1)
    jump = _db(bu_rms) - _db(fr_rms)
    item("f568 屏息 << f572 爆发 (>= +15 dB)", jump >= 15.0,
         "屏息 %.1f dB -> 爆发 %.1f dB (跃升 %+.1f dB)" % (_db(fr_rms), _db(bu_rms), jump))

    i0 = int(round(29.0 * SR))
    ch_rms = _win_rms(data, i0, i0 + int(0.3 * SR))
    item("29.0 s 主和弦饱满", _db(ch_rms) > -30.0, "rms=%.1f dBFS" % _db(ch_rms))

    k = int(0.005 * SR)
    head = 0
    tail = 0
    for i in range(k):
        head = max(head, abs(data[2 * i]), abs(data[2 * i + 1]))
        j = nf - 1 - i
        tail = max(tail, abs(data[2 * j]), abs(data[2 * j + 1]))
    item("首 5 ms 无咔嗒", head / 32768.0 < 0.02,
         "max=%.5f (%.1f dBFS)" % (head / 32768.0, _db(head / 32768.0)))
    item("尾 5 ms 无咔嗒", tail / 32768.0 < 0.02,
         "max=%.5f (%.1f dBFS)" % (tail / 32768.0, _db(tail / 32768.0)))

    # 环境声像: 冷场段 (f300-f344) 只有环境床, 壁炉应左强于右
    a0 = int(round(T(300) * SR))
    a1 = int(round(T(344) * SR))
    sl = 0.0
    sr_ = 0.0
    for i in range(a0, a1):
        sl += (data[2 * i] / 32768.0) ** 2
        sr_ += (data[2 * i + 1] / 32768.0) ** 2
    item("环境床左声道略强 (壁炉)", sl >= sr_,
         "L=%.1f dB  R=%.1f dB" % (_db(math.sqrt(sl / (a1 - a0))), _db(math.sqrt(sr_ / (a1 - a0)))))

    print("=" * 68)
    print(" 结论: %s" % ("全部通过 ✅" if ok_all else "存在未通过项 ❌"))
    print(" 输出: %s" % OUT_WAV)
    print("=" * 68)
    return ok_all


def main():
    print("MAIYATANG-AUDIO-M4  配乐合成  (SR=%d, N=%d, %.3f s)" % (SR, N, DUR))
    print("  时间轴来自 film_spec: FPS=%d TOTAL_FRAMES=%d DURATION=%.1f" %
          (int(FPS), TOTAL_FRAMES, DUR))
    build_ambience()
    build_act1()
    build_comedy()
    build_act2()
    build_finale()
    Lb, Rb = master()
    print("  [write] %s ..." % OUT_WAV)
    write_wav(Lb, Rb)
    ok = selfcheck()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
