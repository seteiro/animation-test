#!/usr/bin/env python3
"""Black Meridian | 48 s director's cut. Run locally with Python, NumPy and SciPy.

Use the approved film_45s print as the source reel and its instrument library
for orchestral continuity. No resampling, gain, dither or edits before 32 s.
All cue times refer to the picture clock in seconds, with 2000 samples/frame.
"""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import re
import runpy
import subprocess
import wave

import numpy as np
from numpy import exp, sin, pi
from scipy import ndimage, signal

import os
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/doomsday_48s_v2.wav"
FFMPEG = os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "ffmpeg"
v1 = SimpleNamespace(**runpy.run_path(str(ROOT / "src/make_audio_45s.py")))
SOURCE_SHA = "50bd0b4af428465a3b2286366ae03ea55af58f3256c1f5081e66f3476f0efb14"
SR, TAU, FULL = 48000, 2*pi, 2**23
clock, phase, rise, window, db = v1.clock, v1.phase, v1.rise, v1.window, v1.db
LOCK, BLAST, WIDE, VACUUM, END = 32, 40, 43, 45.5, 48
N = END * SR
BREACHES = (33.5, 35.5, 37.5, 39.25)


def idx(at):
    return round(at*SR)


def place(bus, at, voice, pan=0):
    v1.add(bus, at-LOCK, voice, pan)


def read24(path, frames):
    with wave.open(str(path), "rb") as wav:
        assert wav.getparams()[:4] == (2, 3, SR, frames)
        b = np.frombuffer(wav.readframes(frames), np.uint8).reshape(frames, 2, 3).astype(np.int32)
    return (b[:, :, 0] << 8 | b[:, :, 1] << 16 | b[:, :, 2] << 24) >> 8


def overload(bus, rng):
    # Each puncture leaves another motor running. Staggered phases of the
    # almost-unison coils beat faster as the pitch climbs out of the A pedal.
    for i, at in enumerate(BREACHES):
        t = clock(at, BLAST)
        u = (t+at-LOCK)/8
        a = phase((55 + 33*u**5)*(1+.009*i) + .33*sin(9*t))
        pulse = (.5+.5*sin(TAU*(1.1*t+.31*t**2)))**3
        coil = sin(a)+.42*sin(2*a)+.24*sin(5*a+.8*sin(2*a))+.14*sin(11*a)
        place(bus, at, .047*coil*window(t,.24,.015)*(.4+.6*u+.28*pulse), .22*(-1)**i)
        # A close Doppler pass with a sharp change of bearing at the breach.
        start = at-.23
        t = clock(start, at+.31)
        p = np.tanh((t-.23)/.031)
        sweep = phase((1420-1120*p)*(1-.063*i))
        jet = .041*sin(sweep+.8*sin(1.53*sweep))+.034*v1.air(rng,t,2000,9700)
        cone = 1/(1+((t-.23)/.057)**2)
        place(bus, start, jet*window(t,.17,.24)*cone, .94*(-1)**i*p)
    t = clock(38.5, BLAST)
    p = phase(220+585*(t/1.5)**3)
    place(bus, 38.5, .034*window(t,1.47,.009)*(sin(p)+.6*sin(p*1.014)+.26*sin(p*3)))


def pressure(bus, rng, at, strength, hz, pan, far=False):
    # Coherent, centred compression front with a disordered turbulent wake.
    length = min(VACUUM-at, 1.42 if far else 1.08)
    t = clock(at, at+length)
    noise = lambda lo, hi: v1.air(rng, t, lo, hi)
    a = phase(hz+(64-hz)*exp(-t/.094)+.65*sin(19*t))
    body = .34*sin(a)+.104*sin(2*a+.12)+.057*sin(3*a+.31)
    body += .118*noise(32,90)*rise(t/.049)
    place(bus, at, strength*window(t,.0012,.26)*body*exp(-2.31*t))
    snap = .31*sin(phase(92+656*exp(-t/.009)))+.26*noise(183,1850)
    if not far:
        snap += .39*noise(1810,11500)*exp(-98*t)
    place(bus, at, strength*window(t,.0019 if far else .00013,.02)*snap*exp(-27*t), pan)
    for side in (-1,1):
        wavefront = .135*noise(112,396)+.084*noise(340,1450)*exp(-3*t)
        place(bus, at, strength*wavefront*window(t,.018,.29)*exp(-2*t), .7*side+.25*pan)


def fracture(bus, rng, at, hz, pan, level):
    # Stick-slip strain in the truss. Modes bend, then collapse at the
    # shear point. The tanker rings in a much closer pair of shell modes.
    t = clock(at, at+1.03)
    bend = 1+.26*exp(-9*t)-.38*rise((t-.15)/.57)+.024*v1.air(rng,t,9,63)
    modes = (1,1.034,2.18,3.14,4.75,7.91) if hz>200 else (1,1.63,2.87,5.42,8.13,13.67)
    metal = sum(sin(phase(hz*r*bend))*exp(-.37*r*t)/r**.49 for r in modes)
    grip = np.clip(.64+.41*v1.air(rng,t,13,59),.04,1)
    grind = np.tanh(metal*grip+.29*v1.air(rng,t,511,3100)*grip)
    place(bus, at, level*grind*window(t,.001,.37)*exp(-1.92*t), pan)


def debris(bus, rng):
    # Grain density follows the second detonation. Alternate the direction
    # of hot fragments passing across the camera with fixed metal impacts.
    times = np.r_[rng.uniform(0,2.77,128), np.clip(rng.normal(1.48,.28,123),0,2.7)]
    for i, offset in enumerate(times):
        at = BLAST+offset
        t = clock(at, at+.201)
        side = rng.choice([-1,1])
        hz = rng.uniform(555,2980)
        grit = v1.air(rng,t,2700,14900)*exp(-380*t)
        if i%5:
            pan = side*rng.uniform(.31,.96)
            x = grit + .44*sin(TAU*hz*t)*exp(-62*t)+.25*sin(TAU*hz*2.71*t)*exp(-94*t)
        else:
            pan = side*.95*np.tanh((t-.048)/.022)
            a = phase(hz*(1-.73*side*pan))
            x = .43*(sin(a)+.25*sin(2.4*a)+.53*v1.air(rng,t,1720,7300))
            x *= exp(-((t-.048)/.034)**2)
        place(bus, at, rng.uniform(.027,.109)*x*window(t,.0001,.035), pan)


def inferno(bus, rng):
    # The three primary ruptures fit inside a single picture frame.
    for at, level, hz, pan in [
        (40,1.15,38,-.42), (40.015,.72,32,.59), (40.037,.62,47,.07),
        (40.39,.64,35,.81), (40.77,.78,42,-.71), (41.12,.65,31,.28),
        (41.29,1.17,36,-.52), (41.51,1.08,29,.56), (41.72,.85,39,-.21),
        (42.08,.74,34,.66), (42.56,.52,30,-.35),
        (43,1.0,33,0), (43.27,.59,38,-.77), (43.68,.71,31,.6),
        (44.03,.63,42,-.4), (44.39,.66,35,.51), (44.72,.58,30,-.68),
        (45.02,.62,37,.76), (45.32,.44,29,0)]:
        pressure(bus, rng, at, level, hz, pan, at>=WIDE)
    for at, hz, pan, amount in [(40,131,-.73,.17),(40.015,84,.6,.2),(40.037,253,.21,.124),
                                (40.57,175,.86,.138),(40.93,99,-.78,.162),(41.24,116,.43,.22),
                                (41.47,153,-.66,.19),(41.78,222,.72,.135),(42.1,76,-.51,.15)]:
        fracture(bus, rng, at, hz, pan, amount)
    debris(bus, rng)
    t = clock(BLAST, VACUUM)
    crest = exp(-((t-1.49)/.48)**2)
    far = rise((t-2.93)/.14)
    envelope = window(t,.024,.012)*(.69+.66*crest+.23*far)
    place(bus, BLAST, envelope*(.11*v1.air(rng,t,28,65)+.07*sin(phase(34+4*sin(5*t)))))
    for side in (-1,1):
        turbulence = .96+.11*np.tanh(v1.air(rng,t,3,19))
        fire = .102*v1.air(rng,t,98,314)+.055*v1.air(rng,t,295,980)
        fire += (.033-.025*far)*v1.air(rng,t,985,3660)
        fire += .017*(1-far)*v1.air(rng,t,3300,10400)
        place(bus, BLAST, envelope*turbulence*fire, .84*side)


def elegy(bus, rng):
    # Return to the opening D, now with the minor third, then suspend the
    # ninth over the basses. Only the soloist will survive the pressure cut.
    for family, on, off, notes, level, attack, release, color in [
        ("bow",42.84,45.5,[26,38,45],.118,.48,.052,.85),
        ("horn",43,45.5,[38,45,50],.154,1.15,.044,.93),
        ("horn",43.18,44.74,[53,57],.089,.62,.49,.76),
        ("bow",43.32,44.61,[62,69],.073,.63,.43,.72),
        ("horn",44.29,45.5,[52,57],.098,.69,.048,.78),
        ("bow",44.1,45.5,[60,64],.084,.85,.039,.82)]:
        v1.section(bus,rng,family,on-LOCK,off-LOCK,notes,level,attack,release,color)
    # Short diffuse returns for the brass and the close metal. Cut both
    # returns with the dry sound at vacuum.
    dry = v1.band(bus,149,8300)
    t = clock(0,1.65)
    for side in range(2):
        ir = rise((t-.021)/.042)*exp(-4.6*t)*v1.air(rng,t,172,4700)
        ir /= np.linalg.norm(ir)
        source = dry[:,side]*.72+dry[:,1-side]*.28
        bus[:,side] += .18*signal.oaconvolve(source,ir)[:len(bus)]


def vacuum(rng):
    t = clock(VACUUM, END)
    # E7 is the fourth harmonic of the cold E5 glass in Act 2.
    ring = sin(phase(2637.02+26*exp(-12*t)+1.7*sin(5*t)))
    ring *= .013*window(t,.008,1.12)*exp(-1.41*t)
    a = phase(36.71+.65*exp(-4*t))
    orbit = .045*(sin(a)+.24*sin(2*a)+.21*v1.air(rng,t,28,63))
    orbit *= window(t,.027,1.1)*exp(-1.25*t)
    # A single bow on the C string. Relax through the ninth to D2.
    hz = 73.416*(1+.122*exp(-((t/.32)**3))+.004*sin(29*t)*rise(t/.31))
    a = phase(hz)
    tone = sum(amp*sin((i+1)*a+rng.uniform(0,TAU)) for i,amp in
               enumerate([1,.81,.44,.26,.41,.28,.15,.18,.12,.08,.07,.05]))
    cello = .027*(tone+.063*v1.air(rng,t,535,3570))
    cello *= window(t,.23,1.53)*exp(-.88*t)
    return np.column_stack([orbit+ring*.96+cello*1.09, orbit+ring*1.04+cello*.89])


def momentary(x):
    """BS.1770 stereo K-weighting and 400 ms blocks every 100 ms."""
    y = signal.lfilter([1.53512486,-2.69169619,1.19839281],
                       [1,-1.69065929,.73248077],x,axis=0)
    y = signal.lfilter([1,-2,1],[1,-1.99004745,.99007225],y,axis=0)
    powers = (y*y).reshape(-1,SR//10,2).sum(axis=2).mean(axis=1)
    return -.691+10*np.log10(np.maximum(1e-15,np.convolve(powers,np.full(4,.25),"valid")))


def integrated(x):
    levels = momentary(x)
    blocks = 10**(levels[levels>-70]/10)
    return 10*np.log10(blocks[blocks>blocks.mean()/10].mean())


def limit(x):
    # Linked reduction for pressure pulses, soft knee at 4x for the sparks.
    env = ndimage.maximum_filter1d(abs(x).max(axis=1),size=781)
    depth = np.maximum(0,1-(.75/np.maximum(env,1e-6))**.73)
    release = signal.lfilter([.00053],[1,-.99947],depth)
    attack = ndimage.uniform_filter1d(depth,283)
    y = x*(1-np.maximum(attack,release))[:,None]
    z = signal.resample_poly(y,4,1,axis=0)
    hot = abs(z)>.61
    z[hot] = np.sign(z[hot])*(.61+.15*np.tanh((abs(z[hot])-.61)/.15))
    return signal.resample_poly(z,1,4,axis=0)


def compose(source):
    rng = np.random.default_rng(74030848)
    fx = np.zeros((idx(VACUUM-LOCK),2))
    overload(fx,rng)
    inferno(fx,rng)
    elegy(fx,rng)
    fx = v1.band(fx,22,17300)
    original = source[:idx(BLAST)]/FULL
    act5 = original[idx(LOCK):]
    t = clock(LOCK,BLAST)
    # Preserve the source waveform over the splice, then open up headroom
    # over 380 ms for the chain reaction. Brief intake before the hard cut.
    ramp = rise(t/.38)
    act5 = act5*(1-.79*rise((t-7.879)/.104))[:,None]
    act5 += fx[:len(t)]
    act5 *= rise((t[-1]-t)/.007)[:,None]
    t6 = clock(BLAST,VACUUM)
    close = fx[len(t):]*rise((t6[-1]-t6)/.006)[:,None]
    finale = np.concatenate([close,vacuum(rng)])
    assert np.isfinite(finale).all() and np.isfinite(act5).all()
    gain = .746  # Calibrated on the complete gated programme at -15 LUFS.
    v2 = np.vstack([act5*(1+(gain-1)*ramp)[:,None],finale*gain])
    mastered = limit(v2)
    # Exact source up to the splice, transparent crossfade into limiter.
    w = rise(t[:4800]/.1)[:,None]
    mastered[:len(w)] = (1-w)*act5[:len(w)]+w*mastered[:len(w)]
    assert np.isfinite(mastered).all()
    dither = rng.random(mastered.shape)-rng.random(mastered.shape)
    q = np.rint(mastered*FULL+dither)
    assert np.max(abs(q)) < FULL-1
    q[-48:] = 0
    return np.vstack([source[:idx(LOCK)],q.astype('<i4')])


def audit(pcm,source):
    assert pcm.shape==(N,2) and abs(pcm).max()<FULL-1
    assert np.array_equal(pcm[:idx(LOCK)],source[:idx(LOCK)])
    assert not pcm[[0,-1]].any() and not pcm[idx(22.38):idx(23)].any()
    y = pcm/FULL
    shots = [f/24 for group in v1.SALVOS for f in group]
    assert len(shots)==48
    for i,at in enumerate(shots):
        for cue in (at,at+v1.DELAYS[i%len(v1.DELAYS)]):
            assert abs(y[idx(cue):idx(cue)+480]).max()>.05
    print("0–32 s bit-identical | 48 pairs | 29760 muted frames | endpoints [0, 0]")
    for cue in (23,24,26,*BREACHES,40,43):
        peak = abs(y[idx(cue):idx(cue)+1920]).max()
        print(f"{cue:5.2f} s | sample {idx(cue):7d} | first 40 ms {db(peak):6.2f} dBFS")
        assert peak>.05
    m = momentary(y)
    center = 40.2+np.argmax(m[400:427])/10
    print(f"Close-up maximum 400 ms loudness centred at {center:.2f} s")
    assert 41.2 <= center <= 41.8
    low = v1.band(y[idx(40):idx(43)].mean(axis=1),28,65)
    print(f"28–65 Hz RMS {db(np.mean(low**2)**.5):.2f} dBFS, pressure drop "
          f"{m[451]-m[455]:.2f} LU")
    assert m[451]-m[455] > 15 and m[-1] < -60
    lu = integrated(y)
    tp = db(max(abs(signal.resample_poly(ch,8,1)).max() for ch in y.T))
    print(f"{N/SR:.6f} s | {N} stereo frames | {SR} Hz PCM24 | {lu:.3f} LUFS | "
          f"{tp:.4f} dBTP (8x) | {db(abs(y).max()):.4f} dBFS")
    assert np.isfinite(y).all() and abs(lu+15)<=.3 and tp<=-1.8


def print_master():
    assert sha256(v1.OUT.read_bytes()).hexdigest()==SOURCE_SHA, "Unexpected film_45s source"
    source = read24(v1.OUT,idx(45))
    pcm = compose(source)
    OUT.parent.mkdir(exist_ok=True,parents=True)
    with wave.open(str(OUT),"wb") as wav:
        wav.setparams((2,3,SR,N,"NONE","not compressed"))
        wav.writeframes(pcm.view(np.uint8).reshape(-1,4)[:,:3].tobytes())
    readback = read24(OUT,N)
    assert np.array_equal(readback,pcm)
    audit(readback,source)
    cmd = [FFMPEG,"-hide_banner","-nostats","-i",str(OUT),"-af","ebur128=peak=true","-f","null","-"]
    report = subprocess.run(cmd,capture_output=True,text=True,check=True).stderr.split("Summary:")[-1]
    print(report)
    assert abs(float(re.search(r"I:\s+([-\d.]+) LUFS",report)[1])+15)<=.3
    assert float(re.search(r"Peak:\s+([-\d.]+) dBFS",report)[1])<=-1.8
    print("SHA-256",sha256(OUT.read_bytes()).hexdigest())


if __name__=="__main__":
    print_master()
