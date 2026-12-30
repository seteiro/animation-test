"""Original 27.000s V3 5-Shot Score 'Light Wells (V3 Cathedral)'. Pure Python 3 + NumPy.

Shot timing (24 fps, 648 frames = 27.000s):
  S01  0.0 -  5.0s (120f): Wake Room — cryo hum + crystalline wake chimes
  S02  5.0 - 10.0s (120f): Skyway Overlook — cavern wind + first city swell + shuttle pass
  S03 10.0 - 15.0s (120f): Calyx & Sky-Garden Glide — glass-chime shimmer + architectural pulse
  S04 15.0 - 21.0s (144f): 700m High-Altitude City Overlook — soaring cathedral brass/strings climax
  S05 21.0 - 27.0s (144f): Zenith Sky Dome & Artificial Sun — celestial D-major resolution + pure bell tail
"""
import hashlib
import json
import wave
from pathlib import Path
import numpy as np

R = 48000
DURATION_SEC = 27.0
N = int(R * DURATION_SEC)  # 1,296,000 samples exact
TAU = 2 * np.pi
SEED = 20527
OUT = Path(__file__).resolve().parents[1] / "output/darkforest_205_v3_27s.wav"


def rise(x):
    return 0.5 - 0.5 * np.cos(np.pi * np.clip(x, 0.0, 1.0))


def synth():
    rng = np.random.default_rng(SEED)
    mix = np.zeros((N, 2), dtype=np.float64)

    # 5-shot cue timestamps (seconds)
    start, wake, wind, s02, shuttle, s03, s04, climax, s05, ring, fade = (
        0.0, 1.15, 3.6, 5.0, 7.3, 10.0, 15.0, 17.8, 21.0, 24.4, 25.4
    )

    def event(a, b, attack, release):
        s = slice(round(a * R), round(b * R))
        t = np.arange(s.stop - s.start) / R
        return s, t, rise(t / attack) * rise((b - a - t) / release)

    def add(s, x, pan=0.0):
        mix[s, 0] += x * np.sqrt(1.0 - pan)
        mix[s, 1] += x * np.sqrt(1.0 + pan)

    def air(a, b, lo, hi, gain, attack, release, moving=False):
        s, t, e = event(a, b, attack, release)
        f = np.fft.rfftfreq(t.size, 1.0 / R)
        filt = np.exp(-(f / hi) ** 4) * (1.0 - np.exp(-(f / lo) ** 4))
        for pan in (-0.85, 0.85):
            x = np.fft.irfft(np.fft.rfft(rng.normal(size=t.size)) * filt, n=t.size)
            add(s, gain * e * x / x.std(), pan if not moving else 0.93 * np.tanh(4.0 * t - 2.0))

    # S01 Wake Room bed & glass wake chimes
    s, t, e = event(start, s02 + 0.9, 0.55, 1.5)
    add(s, 0.085 * e * (np.sin(TAU * 46.0 * t) + 0.23 * np.sin(TAU * 92.2 * t)))
    air(start, s02 + 0.6, 1100, 7400, 0.009, 0.7, 1.0)
    air(wind, s02 + 2.2, 45, 260, 0.055, 1.6, 1.8)
    for i, hz in enumerate([587.33, 880.0, 1318.51, 1396.91]):
        s, t, e = event(wake + i * 0.18, s02 + 0.2, 0.009, 0.85)
        for h, level in [(1.0, 1.0), (2.006, 0.32), (3.91, 0.09)]:
            add(s, 0.068 * level * e * np.exp(-1.7 * h * t) * np.sin(TAU * h * hz * t), -0.5 + i * 0.3)

    # S02 Skyway open canyon air + sleek Sky Shuttle Doppler glide
    air(s02, ring, 260, 4700, 0.017, 0.75, 1.8)
    air(shuttle - 0.55, shuttle + 0.55, 140, 1650, 0.036, 0.5, 0.5, True)
    s, t, e = event(shuttle - 0.55, shuttle + 0.55, 0.5, 0.5)
    add(s, 0.028 * e * np.sin(TAU * (410.0 * t - 46.0 * t * t)), 0.94 * np.tanh(5.0 * t - 2.5))

    # S03 Calyx & Sky-Garden shimmer + second close shuttle glide at 12.2s
    air(s03, s05 + 1.0, 40, 175, 0.036, 1.0, 2.0)
    air(s03, s05 + 0.6, 3800, 8600, 0.011, 0.8, 1.5)
    air(11.6, 12.8, 160, 1400, 0.026, 0.55, 0.55, True)

    # S03 -> S04 deep architectural pulse building into 700m aerial overlook climax
    for i in range(18):
        a = s03 + i * 0.60
        if a + 0.59 > s05:
            break
        s, t, e = event(a, a + 0.59, 0.025, 0.56)
        freq = 49.0 if a < s04 else (55.0 if a < climax else 58.27)
        amp = 0.19 if a < s04 else 0.23
        add(s, e * amp * np.sin(TAU * (freq * t - 0.8 * np.exp(-42.0 * t))))

    # 5-shot harmonic progression (strings + bowed vibrato + brass overtones)
    chords = [
        (s02, 10.6, [38, 45, 53, 64, 69], 0.74),          # S02: Dm9 wonder
        (s03, 15.6, [41, 48, 57, 64, 72], 0.82),          # S03: Fmaj7 warm glass gardens
        (s04, climax + 0.8, [31, 46, 50, 57, 65], 0.90),  # S04a: Gm9 vast overlook plunge
        (climax, s05 + 0.85, [33, 48, 53, 60, 69, 74], 1.04),  # S04b: Aerial cathedral climax
        (s05, ring + 0.45, [26, 38, 45, 54, 64, 69, 76], 1.22),  # S05: Radiant Dmaj9 artificial sun
    ]
    for a, b, notes, power in chords:
        s, t, e = event(a, b, 0.72, 0.75 if a != s05 else 0.60)
        swell = rise(t / max(0.3, b - a - 0.45))
        for i, note in enumerate(notes):
            hz = 440.0 * 2.0 ** ((note - 69) / 12.0)
            for side in (-1, 1):
                phase = TAU * (hz * (1.0 + side * 0.0015) * t + rng.random())
                phase += 0.07 * np.sin(TAU * (4.8 + 0.11 * i) * t)
                voice = np.sin(phase)
                for h in range(2, 9):
                    voice += (0.21 + 0.72 * swell) * np.sin(h * phase) / (h ** 1.34)
                add(s, power * e * (0.44 + 0.56 * swell) * voice * (0.16 if i == 0 else 0.088),
                    side * (0.08 if i == 0 else 0.65))
            if i >= 3:
                add(s, e * 0.015 * swell * np.sin(4.0 * TAU * hz * t), rng.uniform(-0.8, 0.8))

    # Cross-channel cathedral reverb tail fading cleanly before final sine bell
    for ch in (0, 1):
        t = np.arange(R * 2) / R
        ir = rng.normal(size=t.size) * np.exp(-4.0 * t) * rise(t / 0.043)
        ir /= np.linalg.norm(ir)
        ir[int(R * (0.078 + 0.014 * ch))] += 0.52
        size = N + t.size
        room = np.fft.irfft(np.fft.rfft(mix[:, 1 - ch], size) * np.fft.rfft(ir, size), size)
        mix[:, ch] += 0.23 * room[:N] * rise((ring + 0.94 - np.arange(N) / R) / 0.96)

    # Pure crystalline D6 closing bell resonance
    s, t, e = event(ring, DURATION_SEC, 0.22, DURATION_SEC - fade)
    add(s, 0.084 * e * np.exp(-0.39 * t) * np.sin(TAU * 1174.66 * t))
    return mix


def lufs(x):
    m = len(x) + R
    z = np.exp(-1j * TAU * np.fft.rfftfreq(m))
    h = (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z * z) / (
        1.0 - 1.69065929318241 * z + 0.73248077421585 * z * z
    )
    h *= (1.0 - 2.0 * z + z * z) / (1.0 - 1.99004745483398 * z + 0.99007225036621 * z * z)
    y = np.fft.irfft(np.fft.rfft(x, m, axis=0) * h[:, None], m, axis=0)[:N]
    blocks = np.sum(y * y, axis=1).reshape(-1, R // 10).mean(axis=1)
    p = np.convolve(blocks, np.ones(4) / 4.0, "valid")
    p = p[p >= 10.0 ** ((-70.0 + 0.691) / 10.0)]
    return float(-0.691 + 10.0 * np.log10(p[p >= p.mean() / 10.0].mean()))


def dbtp(x):
    n = np.arange(-32, 33)
    peak = 0.0
    for frac in (0.0, 0.25, 0.5, 0.75):
        h = np.sinc(n - frac) * np.kaiser(len(n), 10)
        for ch in x.T:
            peak = max(peak, float(np.abs(np.convolve(ch, h / h.sum(), "same")).max()))
    return float(20.0 * np.log10(peak))


def main():
    x = synth()
    head = x[: int(25.2 * R)]
    t = np.arange(len(head)) / R
    weight = rise((25.2 - t) / 0.4)[:, None]
    head += weight * (0.98 * np.tanh(head / 0.98) - head)
    weight *= rise(t / 0.5)[:, None]
    head -= weight * (x.sum(axis=0) / weight.sum())
    x[-1] = 0.0
    for _ in range(3):
        x *= 10.0 ** ((-15.0 - lufs(x)) / 20.0)
    assert np.max(np.abs(x)) < 1.0
    pcm = np.rint(x * (2 ** 23)).astype("<i4").view("u1").reshape(-1, 4)[:, :3]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setparams((2, 3, R, N, "NONE", "NONE"))
        w.writeframes(pcm.tobytes())
    with wave.open(str(tmp), "rb") as w:
        assert w.getparams()[:4] == (2, 3, R, N)
        data = np.frombuffer(w.readframes(N), "u1").reshape(-1, 3).astype(np.int32)
    q = (data[:, 2] << 24 | data[:, 1] << 16 | data[:, 0] << 8) >> 8
    xr = q.reshape(N, 2) / (2 ** 23)
    L, P, dc = lufs(xr), dbtp(xr), float(np.abs(xr.mean(axis=0)).max())
    clips = int(((q <= -(2 ** 23)) | (q >= 2 ** 23 - 1)).sum())
    info = dict(
        frames=N,
        seconds=N / R,
        LUFS=round(L, 4),
        dBTP=round(P, 4),
        dc=dc,
        clips=clips,
        last=xr[-1].tolist(),
        sha256=hashlib.sha256(tmp.read_bytes()).hexdigest(),
    )
    print(json.dumps(info, indent=2))
    assert abs(L + 15.0) <= 0.5 and P <= -1.8 and dc < 1e-4 and clips == 0 and not xr[-1].any()
    tmp.replace(OUT)


if __name__ == "__main__":
    main()
