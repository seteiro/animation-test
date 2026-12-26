#!/usr/bin/env python3
"""Arrakis · The missing fourth beat. Original procedural score and Foley.

python3 src/make_dune_audio_48s.py
python3 src/make_dune_audio_48s.py --verify
Requires NumPy, SciPy and FFmpeg. All events use absolute picture time.
"""
from pathlib import Path
from hashlib import sha256
import sys
import re
import shutil
import subprocess
import wave

import numpy as np
from numpy import sin, cos, exp, pi
from scipy import signal, ndimage

SR, FULL, TAU = 48000, 2**23, 2*pi
N, CUT, THREAD = 48*SR, 42*SR, 42*SR+8640
OUT = Path(__file__).resolve().parents[1]/"output/dune_arrakis_48s.wav"
D, Eb, A = 146.832384, 155.563492, 220.
rng = np.random.default_rng(7451009)
mix = np.zeros((N, 2))
send = np.zeros_like(mix)


def ix(t):
    return round(t*SR)


def clock(duration):
    return np.arange(ix(duration))/SR


def curve(t, *nodes):
    """Cosine interpolation between (time, value) pairs."""
    points = np.asarray(nodes).reshape(-1, 2)
    pos = np.interp(t, points[:, 0], np.arange(len(points)))
    base = np.minimum(pos.astype(int), len(points)-2)
    return points[base, 1]+np.diff(points[:, 1])[base]*(.5-.5*cos(pi*(pos-base)))


def gate(t, attack=.008, release=.04):
    return (.5-.5*cos(pi*np.minimum(1, t/attack)))*(
        .5-.5*cos(pi*np.minimum(1, (t[-1]-t)/release)))


def wander(t, rate):
    k = np.arange(int(t[-1]*rate)+2)
    return np.interp(t*rate, k, rng.uniform(-1, 1, len(k)))


def phase(f):
    return TAU/SR*np.cumsum(f)


def norm(x):
    return x/np.sqrt(np.mean(x*x)+1e-20)


def filt(x, lo, hi, order=2):
    kind = "bandpass" if lo and hi else "highpass" if lo else "lowpass"
    sos = signal.butter(order, [lo, hi] if lo and hi else lo or hi, kind,
                        output="sos", fs=SR)
    return signal.sosfilt(sos, x, axis=0)


def air(t, lo, hi):
    return norm(filt(rng.normal(size=len(t)), lo, hi))


def place(at, x, pan=0., room=.16):
    k = ix(at)
    stop = min(k+len(x), N if k >= THREAD else CUT)
    p = pi/4*(1+np.clip(pan, -1., 1.))
    for c, a in enumerate((cos(p), sin(p))):
        v = (x*a)[:stop-k]
        mix[k:stop, c] += v
        if room:
            send[k:stop, c] += room*v


def canyon():
    # Sparse first returns, then a dark diffuse tail. Independent left/right ridges.
    t = clock(3.1)
    for c in range(2):
        ir = np.zeros_like(t)
        for band, tau, level in [((100, 1100), .64, .69), ((1100, 5200), .34, .32),
                                 ((5100, 9900), .17, .09)]:
            h = air(t, *band)*exp(-t/tau)*curve(t, .099, 0, .17, 1)
            ir += level*h/np.linalg.norm(h)
        for onset, level in [(.089, .46), (.135, -.32), (.171, .21)]:
            ir[ix(onset+rng.uniform(-.008, .008))] += level
        src = .66*send[:CUT, 1-c] + .54*send[:CUT, c]
        mix[:CUT, c] += signal.oaconvolve(src, ir)[:CUT]


def spray(at, duration, level, pan, density, size=1, sweep=0., shape=None):
    """Poisson grain collisions in three independently resonating size bands."""
    t = clock(duration)
    if shape is None:
        shape = gate(t, .018, min(.16, duration*.36)) * exp(-1.45*t/duration)
    for lo, hi, weight in [(850, 2100, .82), (2800, 6100, .69), (5900, 12600, .36)]:
        impulse = np.zeros_like(t)
        indices = rng.integers(len(t), size=max(2, int(duration*density)))
        impulse[indices] = rng.laplace(size=len(indices))
        grain = norm(filt(impulse, lo/size, hi/size, 2))
        place(at, level*shape*weight*grain, pan+sweep*t/duration, .08)


def clang(at, pitch, level, length, pan, bend=1., rasp=0., bearing=False):
    """Independent flexural modes. Vibrating bearing sticks, releases and regrips."""
    t = clock(length)
    s = t/length
    velocity = 1+.003*wander(t, 20)+rasp*(.012*wander(t, 46)+.006*sin(173*t))
    f = pitch*velocity*curve(s, 0, 1 if not bearing else .81, .6, bend, 1, bend)
    w = phase(f)
    scrape = (.74+.31*wander(t, 52)+.17*sin(phase(32+27*wander(t, 6))))**2
    x = np.zeros_like(t)
    for i, (ratio, amp) in enumerate(zip(
            (1, 1.006, 1.994, 2.711, 4.17, 5.31, 7.07, 9.56, 13.8, 17.35, 21.12),
            (.9, .19, .44, .33, .36, .25, .27, .21, .15, .1, .06))):
        partial = sin(w*ratio*rng.uniform(.996, 1.004)+rng.random()*TAU)
        decay = exp(-s*(3.7+.64*i))
        x += amp*partial*(decay+rasp*scrape*(.36 if i < 3 else .76))
    x += .18*air(t, 780, 5100)*rasp*scrape
    x += (.78*air(t, 390, 3900)+.34*air(t, 4300, 11200))*exp(-t/.012)
    p = np.linspace(*pan, len(t)) if isinstance(pan, tuple) else pan
    place(at, level*x*gate(t, .00045, min(.12, length*.28)), p, .34)


def blow(at, hz, level, pan, length=1.48, skin=False):
    # Felt onset plus displaced air. The even partial is driven by an asymmetric transfer.
    t = clock(length)
    p = phase(hz*(1+.97*exp(-t/.035)+.016*wander(t, 9)))
    body = sin(p)+.26*sin(2*p)+.13*sin(3*p+.31)
    x = body*exp(-3.1*t/length)
    x += (.53*air(t, 44, 138)+.23*air(t, 160, 350))*exp(-t/.23)
    x += .23*air(t, 410, 1200)*exp(-t/.048)
    if skin:
        x += (.69*sin(2.28*p)+.35*sin(3.59*p)+.17*sin(5.78*p))*exp(-t/.28)
    place(at, level*gate(t, .002, .12)*x, pan, .25)


def dunes():
    t = clock(18.92)
    wind = curve(t, 0, 0, .8, .046, 2.4, .029, 4, .037, 6.4, .054, 7.8, .016,
                 10, .026, 12, .045, 14.5, .026, 15.85, .009, 18.5, .012, 18.92, 0)
    for side in (-1, 1):
        gust = 1+.34*wander(t, 2)+.12*wander(t, 13)
        x = air(t, 140, 390)+.45*air(t, 470, 790)*gust+.15*air(t, 1250, 4200)*gust**2
        x += .32*air(t, 759, 788)*(1+.7*wander(t, 1))
        place(0, wind*gust*x, side*curve(t, 0, .1, 2.5, .62, 5.8, .93), .04)
    spray(1.04, 1.35, .012, -.94, 1520, sweep=1.91)
    spray(6.03, .94, .017, .91, 730, 1.3, -1.72)
    clang(2, D, .27, 1.35, -.26)
    clang(2.034, 345, .067, .32, -.2)
    clang(3.5, Eb, .14, .65, .17, rasp=.73, bearing=True)
    blow(4.5, A/2, .148, .25, .67)
    clang(4.5, A/2, .23, 1.68, .19)
    t = clock(22.8)
    q = t+1
    throttle = curve(q, 1, 0, 2.1, .025, 4.8, .03, 6, .067, 8, .032, 14, .024,
                     15.7, .009, 18.78, .017, 19, 0, 20, 0, 20.68, .036, 23.72, .053, 23.75, 0)
    drive = phase(D/2*(1+.012*wander(t, 4)+.028*sin(2.4*t))*curve(q, 23.5, 1, 23.75, .47))
    for side in (-1, 1):
        shaft = drive+side*.63*sin(2*t)
        body = sin(shaft)+.45*sin(2*shaft)+.23*sin(3*shaft)+.52*air(t, 66, 178)
        body += curve(q, 4, 0, 6, 1, 14, .44, 16, 0)*(
            .13*sin(shaft*8.02)+.064*sin(shaft*12)+.29*air(t, 370, 780))
        place(1, throttle*body*(1+.16*sin(shaft/6)), side*curve(q, 4, .08, 7, .65), .09)


def ornithopter(at, length, cross, direction, level, detune):
    t = clock(length)
    q = t+at
    dist = q-cross
    path = dist/np.sqrt(dist**2+.26**2)
    pan = .91*direction*path
    near = 1/np.sqrt(1+(dist/.62)**2)
    passby = level*near*gate(t, .73, .6)
    doppler = detune*(1-.22*path)
    speed = curve(dist, -3, 620, -1.15, 820, -.28, 1110, .57, 1020, 1.62, 701)
    p = phase(speed*doppler*(1+.002*wander(t, 16)))
    motor = .026*sin(p)+.013*sin(1.18*p)+.008*sin(p*1.503)+.044*sin(.25*p)
    motor += .037*air(t, 320, 2010)+.092*air(t, 90, 242)
    # Four mirrored wing pairs, continuous 8.7 Hz phase and staggered roots.
    cycle = (q-(8 if direction == 1 else 13))*8.7
    place(at, passby*motor*(1+.28*sin(TAU*cycle)), pan, .19)
    for pair in range(4):
        crossings = np.flatnonzero(np.diff(np.floor(cycle+pair*70/360))>0)+1
        for j in crossings:
            if q[j] < (8 if direction == 1 else 12.998):
                continue
            g = passby[j]*(1.16 if not pair else .56)*rng.uniform(.76, 1.19)
            for side in (-1, 1):
                z = clock(.068)
                f = (208+pair*29+side*3)*doppler[j]*rng.uniform(.971, 1.03)
                w = TAU*f*(z+.009*(1-exp(-110*z)))
                x = (.16*sin(w)+.073*sin(w*2.78)+.055*sin(w*5.19))*exp(-z/.017)
                x += (.109*air(z, 470, 2630)+.076*air(z, 3300, 9400))*exp(-z/.006)
                place(q[j], x*gate(z, .00024, .007)*g, pan[j]+side*.2*near[j], .14)
            if not pair:
                z = clock(.122)
                x = air(z, 105, 470)*.09+.078*sin(TAU*(106*z+.8*(1-exp(-72*z))))
                place(q[j], g*x*exp(-z/.041)*gate(z, .002, .02), pan[j], .19)


def flyby():
    ornithopter(7, 8.25, 11, 1, 1.18, 1)
    ornithopter(12.25, 3.34, 13.26, -1, .81, .953)
    for at, f, level, p in [(8, 242, .15, -.75), (13, 230, .104, .67)]:
        clang(at, f, level, .21, p)
        spray(at, .205, .042, p, 2110, 1.58)
    blow(11, 54, .35, -.06, 1.02)
    blow(12, 82, .19, .43, .53)
    t = clock(2.49)
    for side in (-1, 1):
        env = gate(t, .012, .44)*exp(-t/.71)
        place(12, env*(.128*air(t, 170, 660)+.043*air(t, 770, 4700)),
              side*curve(t, 0, .15, .44, .97), .16)
        spray(12, 1.69, .03, .09*side, 2700, 1.25, .84*side)


def wormsign():
    t = clock(9.04)
    base = phase(D/4*(1+.009*wander(t, 3)+.005*sin(31*t)))
    pedal = curve(t, 3.86, 1, 4, 0, 5, 0, 5.14, 1)
    hum = sin(2*base)+pedal*(sin(base)*.65+.15*sin(4*base))
    envelope = curve(t, 0, 0, .93, .044, 3.86, .046, 4.04, .029, 4.98, .041,
                     6.53, .082, 8.71, .079, 8.75, 0)
    place(15, envelope*hum, 0, .11)
    for i, at in enumerate([16, 17.5, 18.5, 20, 21.5, 22.5]):
        length = [1.44, .95, .53, 1.7, 1.28, 1.44][i]
        pan = [-.18, .33, -.31, .08, .22, -.1][i]
        blow(at, 38 if i<3 else 36, [.3, .27, .31, .48, .38, .49][i], pan, length, i==3)
        for s in (-1, 1):
            spray(at+.018, length*.82, .014+.002*i, pan, 170+i*130, 1.45, .68*s)
    for j in range(6):
        clang(17.53+.053*j, 242+3*j, .081*exp(-j*.3), .205, .48)
    for f in (D/2, Eb/2):
        t = clock(1.22)
        w = TAU*f*t
        place(22.5, gate(t, .026, .135)*(.107*sin(w)+.053*sin(w*2)+
              .037*sin(w*5.03))*(1+.19*wander(t, 30)), .11, .12)
    clang(23.21, 126, .116, .53, -.44, 1.27, .58)
    clang(23.75, 95, .14, .19, -.16, .64)


def avalanche(at, length, times, spread):
    t = clock(length)
    env = curve(t, *times)*gate(t, .013, .08)
    for side in (-1, 1):
        pan = spread*side
        a = 1+.24*wander(t, 3)+.12*wander(t, 23)
        low = air(t, 54, 182)+.62*air(t, 210, 544)
        high = .42*air(t, 490, 4100)+.19*air(t, 3900, 9800)
        high *= curve(t, 0, .33, 1.87, 1, 5.91, .82, 9.25, 1.12)
        x = env*a*(low+high*a)
        b, d = signal.iirpeak(1732, .86, fs=SR)
        x -= (1-10**(-2.6/20))*signal.lfilter(b, d, x)
        place(at, x, pan, .135)


def lip(at, length, f, level, pan, nodes, high=False):
    """Bowed onset into lip buzz. Upper harmonics bloom with increasing pressure."""
    t = clock(length)
    e = curve(t, *nodes)
    pressure = e*(1+.043*wander(t, 9))
    w = phase(f*(1+.003*wander(t, 6)+.002*sin(29*t)+.0014*wander(t, 34))
              *curve(t, 0, .958, .31, 1))
    brassy = curve(t+at, 28, .13, 31, .27, 36, .32, 38.5, .84, 40, 1)
    z = sin(w+.48*sin(w)+.38*brassy*sin(2*w))
    x = np.tanh(1.45*z)+.31*sin(2*w)
    for n in range(3, 16):
        x += (.86+brassy)*n**(-1.04)*sin(n*w+.33*n)*(brassy+.12)**(n/9)
    x += .041*air(t, 421, 2100)*(.38+brassy)
    place(at, level*pressure*x, pan, .51 if high else .39)


def collapse():
    blow(24, 43, .49, -.2, 1.91, True)
    clang(24, 97, .33, 2.04, -.24, .84)
    clang(24.071, 337, .138, .84, .43, .88)
    avalanche(24, 6.32, [0, .107, 1, .049, 2.8, .072, 4.74, .111, 5.6, .069, 6.2, 0], .85)
    clang(25, 206, .122, 1.58, (0, -.79), 1.65, .97)
    for i in range(11):
        clang(25+.092*i+rng.uniform(0, .04), rng.uniform(196, 443),
              .071, .26, -.069*i, .79)
    for side in (-1, 1):
        spray(26, 2.68, .039, side*.95, 510, 3.7, -side*.76)
        spray(26.29, 1.69, .026, side*.73, 1003, 1.34, -side*.65)
    for f, g, pan in [(D, .138, -.35), (D/2*1.011, .17, .12), (D*1.49, .072, .32)]:
        clang(27, f, g, 2.41, pan, 2**(-3/12), .79)
    for r in (-1, 1):
        lip(28, 2.67, D/2+r*.32, .143, .37*r, [0, 0, 1.33, 1, 1.95, .77, 2.5, 0])
    t = clock(1.04)
    w = phase(83*curve(t, 0, 1, .46, 1.18, .93, .45))
    place(29, (.093*sin(w)+.051*sin(w*4)+.077*air(t, 68, 232))*gate(t, .12, .12)
          *(.79+.4*sin(w/7)), .1)
    for i, at in enumerate((29.03, 29.27, 29.41, 29.82)):
        clang(at, 348-38*i, .184, .47, (-1)**i*.58, .86)
    clang(30, 278, .083, 1.08, (.19, .037), 1.39, .95, True)


def vowel(at, length, f, level, pan, nodes, breath=False):
    """Unison singers through two fixed formant banks, lip rounding automated in time."""
    t = clock(length)
    e = curve(t, *nodes)
    opened = curve(t+at, 35.6, 0, 37.4, .17, 38.73, .79, 40.23, 1)
    if breath:
        opened *= .43
    for offset in (-.007, .0004, .006):
        vibrato = sin(TAU*rng.uniform(4.37, 5.54)*t+rng.random()*TAU)
        w = phase(f*(1+offset+.0043*wander(t, 3)+.0041*vibrato+.001*wander(t, 29)))
        w += rng.random()*TAU
        source = np.zeros_like(w)
        for n in range(1, min(28, int(5800/f))):
            source += sin(n*w+.08*n)/n**1.12
        source += (.26 if breath else .092)*air(t, 230, 4100)
        x = .39*source
        for vowels, morph in [(((333, 89, 1), (781, 116, .85), (2270, 245, .39)), 1-opened),
                              (((731, 143, 1), (1172, 159, .87), (2740, 221, .52)), opened)]:
            for center, width, strength in vowels:
                b, a = signal.iirpeak(center*rng.uniform(.965, 1.04), center/width, fs=SR)
                x += morph*strength*signal.lfilter(b, a, source)*3.7
        place(at, level*.58*norm(x)*e*(1+.097*wander(t, 5)), pan+offset*31,
              0 if breath else .61)


def reed():
    t = clock(9.1)
    # A single air column, grace dip before the leap, vibrato widens on the high A.
    f = curve(t, 0, 267, .25, D*2, 1.19, D*2, 1.84, Eb*2, 2.82, Eb*2, 3.05, 305,
              3.26, Eb*2, 4.14, Eb*2, 4.39, D*2, 5.53, D*2, 5.89, Eb*2,
              5.99, 301, 6.23, A*2, 7.1, A*2, 7.32, 434, 7.54, A*2)
    e = curve(t, 0, 0, .29, .62, 1.85, .91, 2.7, .77, 3.06, .26, 3.41, .74,
              4.13, .63, 4.49, .54, 5.42, .76, 5.99, .31, 6.24, .89, 7.62, 1, 9, .78)
    vib = sin(phase(4.95+.67*wander(t, 3)))
    w = phase(f*(1+.0028*wander(t, 14)+.0082*e*vib+.0012*wander(t, 54)))
    tone = .88*sin(w)+.57*sin(2*w+.48)+.28*sin(3*w+.67)+.12*sin(4*w)
    tone += (.63+.27*vib)*(.15*sin(5*w+.8)+.094*sin(6*w)+.041*sin(9*w))
    hiss = (.138*air(t, 760, 2240)+.06*air(t, 2700, 6300))*(1+.37*sin(w))
    place(33, .146*e*(1+.062*vib+.066*wander(t, 9))*(tone+hiss), -.12, .49)


def breach():
    t = clock(11.2)
    fr = curve(t, 0, 38, 3.47, 29, 5.39, 29, 6.37, 32.7, 9.45, 29)
    p = phase(fr*(1+.021*wander(t, 4)+.008*wander(t, 17)))
    pressure = curve(t, 0, 0, .03, 1, 1.57, .67, 2.78, .53, 3.12, .79, 4.87, .73,
                     5, .13, 5.38, .21, 6.18, .92, 7, .67, 9.55, 1, 11, .82)
    throat = sin(p)+.47*sin(2*p+.35)+.33*sin(3*p)+.22*sin(4*p+.86)
    for ratio in (2.08, 2.78, 3.67, 4.62):
        throat += .21*sin(phase(fr*(ratio+.13*wander(t, 5))))*curve(t, 0, .4, 5, .21, 6, 1)
    throat = np.tanh(1.44*throat)+.32*air(t, 59, 151)+.19*air(t, 178, 320)
    place(31, .315*pressure*throat, 0, .27)
    place(31, .095*gate(t, .35, .1)*sin(TAU*D/4*t)*pressure, 0, .04)
    for at, hz, pan, gain, pitch in [(31, 38, -.44, .62, D), (34, 43, .51, .49, Eb),
                                     (36, 62, -.23, .46, A/2)]:
        blow(at, hz, gain, pan, 1.79, True)
        clang(at, pitch, .243, .97, pan, .76)
        spray(at, 1.18, .044, pan, 2100, 2.34, pan)
        for side in (-1, 1):
            z = clock(1.66)
            puff = .156*air(z, 125, 531)+.071*air(z, 614, 3890)
            place(at, puff*gate(z, .027, .4)*exp(-z/.42), side*.8, .19)
    avalanche(31, 11.21, [0, .118, .59, .138, 2.11, .081, 4.63, .071,
                          5.8, .098, 7.36, .064, 9.67, .142, 11, .124], .89)
    for at, s in [(31.5, -1), (33, 1), (35.05, -1), (35.41, 1), (38.3, -1)]:
        z = clock(.95)
        stream = (.085*air(z, 250, 1230)+.04*air(z, 1480, 6370))*gate(z, .27, .67)
        place(at, stream, s*np.tanh(8*(z-.32)), .24)
    clang(36, 91, .29, 2.81, (-.07, .79), .59, .68)
    clang(36.031, 299, .131, 3.62, (.05, .83), 1.43, .68)
    for i, dt in enumerate((.056, .117, .211, .326, .42, .65, .941, 1.46)):
        clang(36+dt, 208-13*i, .181, .41, .14+.082*i, .69)
    clang(41.19, 306, .242, .65, .31, .62, .43)
    for side in (-1, 1):
        lip(31, 11.12, D/2+side*.3, .125, .24*side,
            [0, 0, .64, .87, 2.7, .43, 3.18, .92, 5, .61, 7.53, 1, 11, .92])
        lip(34, 8.14, A/2+side*.37, .119, .52*side,
            [0, 0, .22, .83, 1.76, .54, 2, .3, 4.2, .88, 6.37, 1, 8, .89])
        lip(38, 4.11, D+side*.67, .085, .65*side, [0, 0, .7, .33, 2.2, 1, 4, .83], True)
    reed()
    vowel(35, 7.15, D, .069, -.32, [0, 0, 1.06, .58, 2.8, .71, 5.6, 1, 7, .8])
    for f, pan in [(A, .49), (Eb*2, -.52)]:
        vowel(37.66, 4.55, f, .084, pan, [0, 0, .85, .55, 2.93, 1, 4.4, .71])


def residue():
    t = clock(5.82)
    e = curve(t, 0, 0, .27, .0048, 1.23, .009, 2.5, .0066, 4.16, .0044, 5.82, .002)
    for side in (-1, 1):
        wind = air(t, 356, 780)+.46*air(t, 1150, 4200)+.41*air(t, 1181, 1202)
        place(42.18, e*wind*(1+.33*wander(t, 4)), side*.53, 0)
    for at, pan, g in [(43.12, -.38, .037), (43.63, .53, .019), (45.86, .25, .011)]:
        z = clock(.062)
        place(at, g*air(z, 2600, 7700)*gate(z, .00018, .01)*exp(-z/.006), pan, 0)
    for f, pan, gain, length in [(D, 0, .018, 3.98), (A, .28, .014, 3.49), (2*Eb, -.31, .012, 2.42)]:
        vowel(44, length, f, gain, pan, [0, 0, 1.07, 1, length, 0], True)


def db(peak):
    return 20*np.log10(max(1e-15, peak))


def prepare():
    for section in (dunes, flyby, wormsign, collapse, breach, canyon, residue):
        section()
    # Clear the tail of the panel before the second underground approach.
    gap = clock(1.32)
    solo = curve(gap, 0, 0, .16, 1, 1.12, 1, 1.16, 0)
    segment = mix[ix(18.84):ix(20.16)]
    fundamental = signal.sosfiltfilt(signal.butter(3, (64, 83), fs=SR,
                                     btype="bandpass", output="sos"), segment, axis=0)
    segment += solo[:, None]*(fundamental-segment)
    # Narrow the cable and the disappearing wind. Fold low frequencies to mono.
    t = clock(48)
    width = curve(t, 0, 1, 29.79, 1, 30.44, .18, 30.989, .18, 31.028, 1,
                  45.75, 1, 47.74, .02)
    gain = curve(t, 30.717, 1, 30.75, 10**(-12/20), 30.999, 10**(-12/20), 31.001, 1)
    mid = mix.mean(axis=1)
    side = (mix[:, 0]-mix[:, 1])*.5*width
    sub = filt(mid, 26, 85, 3)
    octave = np.tanh(2.9*sub+.42)-np.tanh(.42)
    mid += .087*filt(octave, 56, 351, 2)
    side = signal.sosfiltfilt(signal.butter(12, 121, "highpass", fs=SR, output="sos"), side)
    mid = signal.sosfiltfilt(signal.butter(5, 23, "highpass", fs=SR, output="sos"), mid)
    x = np.column_stack((mid+side, mid-side))*gain[:, None]
    x[:CUT] *= gate(clock(42), .035, .012)[:, None]
    x[CUT:THREAD] = 0
    x[THREAD:-48] *= gate(clock(5.819), .103, .999)[:, None]
    x[-48:] = 0
    assert np.isfinite(x).all()
    return x


def momentary(x):
    """Stereo BS.1770 K-weighted 400 ms blocks. Block zero ends at 0.4 s."""
    y = signal.lfilter([1.53512486, -2.69169619, 1.19839281],
                       [1, -1.69065929, .73248077], x, axis=0)
    y = signal.lfilter([1, -2, 1], [1, -1.99004745, .99007225], y, axis=0)
    powers = (y*y).reshape(-1, SR//10, 2).sum(axis=2).mean(axis=1)
    return -.691+10*np.log10(np.maximum(1e-15, np.convolve(powers, np.full(4, .25), "valid")))


def integrated(m):
    blocks = 10**(m[m > -70]/10)
    return 10*np.log10(blocks[blocks > blocks.mean()/10].mean())


def master(x):
    # Reuse the oversampled envelope through all iterations. Look ahead 5 ms,
    # link both channels, let go gradually. No waveshaping on the master.
    peaks = np.zeros(N)
    for c in x.T:
        u = signal.resample_poly(c, 4, 1).reshape(N, 4)
        peaks = np.maximum(peaks, abs(u).max(axis=1))
    peaks = ndimage.maximum_filter1d(peaks, 583)
    gain = -15-integrated(momentary(x))
    for _ in range(10):
        over = np.maximum(0., 20*np.log10(np.maximum(1e-12, peaks))+gain+2.14)
        held = signal.lfilter([.00043], [1, -.99957], over)
        reduction = ndimage.uniform_filter1d(np.maximum(over, held), 433)
        y = x*10**((gain-reduction[:, None])/20)
        lu = integrated(momentary(y))
        print(f"Gain {gain:+.3f} dB, reduction max {max(reduction):.2f} dB, "
              f"mean {reduction.mean():.2f} dB, integrated {lu:.3f} LUFS")
        if abs(lu+15)<.02:
            break
        gain += -15-lu
    assert np.isfinite(y).all() and abs(y).max()<1
    dither = rng.random(y.shape)-rng.random(y.shape)
    pcm = np.rint(y*FULL+dither).astype("<i4")
    pcm[0] = pcm[-48:] = pcm[CUT:THREAD] = 0
    return pcm


def verify(pcm=None):
    with wave.open(str(OUT), "rb") as f:
        assert f.getparams()[:5] == (2, 3, SR, N, "NONE")
        b = np.frombuffer(f.readframes(N), np.uint8).reshape(N, 2, 3).astype(np.int32)
    data = (b[:, :, 0] << 8 | b[:, :, 1] << 16 | b[:, :, 2] << 24) >> 8
    if pcm is not None:
        assert np.array_equal(data, pcm)
    assert abs(data).max()<FULL-1
    assert not data[0].any() and not data[-48:].any() and not data[CUT:THREAD].any()
    x = data/FULL
    assert np.isfinite(x).all()
    m = momentary(x)
    lu = integrated(m)
    tp = db(max(abs(signal.resample_poly(ch, 8, 1)).max() for ch in x.T))
    for a, b in [(0, 8), (8, 16), (16, 24), (24, 31), (31, 42), (42, 48)]:
        print(f"Act {a:2d}–{b:2d}, max momentary {m[10*a:10*b-3].max():.2f} LUFS")
    for at in (2, 3.5, 4.5, 8, 11, 12, 13, 16, 17.5, 18.5, 20, 21.5, 22.5, 24, 31, 34, 36):
        peak = db(abs(x[ix(at):ix(at)+1920]).max())
        print(f"{at:5.2f} s, sample {ix(at):7d}, first 40 ms peak {peak:6.2f} dBFS")
        assert peak > -27
    print(f"{N/SR:.6f} s, {N} stereo frames, {SR} Hz PCM24, {lu:.3f} LUFS, "
          f"{tp:.4f} dBTP (8x), {db(abs(x).max()):.4f} dBFS")
    print("Zero first pair, last 48 pairs and silent pairs [2016000,2024640), zero clips.")
    # Include the cut in the bass fold-down check.
    band = signal.butter(12, 90, fs=SR, output="sos")
    low = signal.sosfiltfilt(band, x, axis=0)
    relative = db(np.linalg.norm(low[:, 0]-low[:, 1])/np.linalg.norm(low.sum(axis=1)))
    print(f"Low-band side relative to mid {relative:.2f} dB (90 Hz low pass)")
    assert relative < -45
    for k, label in [(411, "ending"), (413, "centred")]:
        print(f"400 ms {label} at 41.5 and 42.5 s: {m[k]:.3f} to {m[k+10]:.3f} LUFS, "
              f"drop {m[k]-m[k+10]:.3f} LU")
        assert m[k]-m[k+10]>=18
    assert abs(lu+15)<=.3 and tp<=-1.8
    ffmpeg = shutil.which("ffmpeg") or str(Path.home()/"tools/bin/ffmpeg")
    cmd = [ffmpeg, "-hide_banner", "-nostats", "-i", str(OUT), "-af",
           "ebur128=peak=true", "-f", "null", "-"]
    log = subprocess.run(cmd, capture_output=True, text=True, check=True).stderr
    report = log.split("Summary:")[-1]
    print(report)
    assert abs(float(re.search(r"I:\s+([-\d.]+) LUFS", report)[1])+15)<=.3
    assert float(re.search(r"Peak:\s+([-\d.]+) dBFS", report)[1])<=-1.8
    blocks = re.findall(r"t:\s*([\d.]+)\s+TARGET:.*?M:\s*([-\d.]+)", log)
    pair = [float(m) for t, m in blocks if round(float(t), 1) in (41.5, 42.5)]
    print("FFmpeg M", pair, "drop", round(pair[0]-pair[1], 2), "LU")
    assert pair[0]-pair[1]>=18
    print("SHA-256", sha256(OUT.read_bytes()).hexdigest())


def render():
    pcm = master(prepare())
    OUT.parent.mkdir(exist_ok=True, parents=True)
    with wave.open(str(OUT), "wb") as wav:
        wav.setparams((2, 3, SR, N, "NONE", "not compressed"))
        wav.writeframes(pcm.view(np.uint8).reshape(-1, 4)[:, :3].tobytes())
    verify(pcm)


if __name__ == "__main__":
    if sys.argv[1:] == ["--verify"]:
        verify()
    else:
        render()
