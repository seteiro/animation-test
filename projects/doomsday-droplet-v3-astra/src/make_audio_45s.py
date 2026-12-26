#!/usr/bin/env python3
"""Black Meridian — The Last Roll Call. Run with Python 3, NumPy and SciPy.

Standalone synthesis, mix, 24-bit print and readback check. All editorial marks
are elapsed seconds at 48 kHz (2000 samples per picture frame). The D pedal,
glass, stick-slip, laser and plate models develop the five-second lookdev.
"""

from pathlib import Path
import wave

import numpy as np
from numpy import exp, sin, pi
from scipy import signal, ndimage


SR = 48_000
N = 45 * SR
TAU = 2 * pi
CUT, IGNITION = 22.38, 23.
TURNS = (32.75, 34.58, 36.67)
HITS = (26., 33.50, 35.50, 37.50, 39.25)
OUT = Path(__file__).resolve().parents[2] / "output/film_45s/doomsday_45s.wav"


def rise(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2*x)


def window(t, attack, release):
    return rise(t/attack) * rise((t[-1]-t)/release)


def clock(start, stop):
    return np.arange(round(stop*SR)-round(start*SR)) / SR


def add(bus, start, voice, pan=0):
    i = round(SR*start)
    dst = bus[i:i+len(voice)]
    dst[:, 0] += voice * np.sqrt(1-pan)
    dst[:, 1] += voice * np.sqrt(1+pan)


def phase(hz):
    return np.cumsum(hz) * (TAU/SR)


def band(x, low, high):
    filt = signal.butter(3, [low, high], fs=SR, btype="bandpass", output="sos")
    return signal.sosfilt(filt, x, axis=0)


def air(rng, t, low, high):
    x = band(rng.normal(size=len(t)), low, high)
    return x / x.std()


def pitch(midi):
    return 440 * 2**((midi-69)/12)


def spectra(rng, family, hz):
    """Two band-limited wave tables per player. Crossfade as breath/bow develops."""
    k = np.arange(1, min(100, int(10300/hz)))
    f = hz*k
    def peak(center, width):
        return exp(-((f-center)/width)**2)
    if family == "horn":
        # Late bloom of the bell around 620 Hz as the brass opens up.
        dark = (1+1.3*peak(460, 280)) / k**.98 * exp(-f/810)
        bright = (1+2.1*peak(620, 320)+.48*peak(1380, 450)) / k**.76 * exp(-f/2320)
        angle = .35*k+rng.normal(0,.19,len(f))
    elif family == "voice":
        # A covered 'oo' opening into 'ah'. Vary tract length between singers.
        f = f*rng.uniform(.93,1.08)
        dark = (.37+2.7*peak(376,134)+1.3*peak(855,160)+.95*peak(2460,310))/k**1.22
        bright = (.4+3.6*peak(780,170)+2.2*peak(1180,195)+1.45*peak(2670,275))/k**1.1
        angle = -.28*k+rng.normal(0,.36,len(f))
    else:
        body = (1+1.3*peak(485,190)+1.52*peak(2370,660))*rng.uniform(.67,1.32,len(f))
        dark = body/k**1.12 * exp(-f/2100)
        bright = body/k**.93 * exp(-f/5400)
        angle = rng.uniform(0, TAU, len(f))
    def table(level):
        c = np.zeros(1025, complex)
        c[k] = level*exp(1j*angle)
        wavelet = np.fft.irfft(c)
        return wavelet/wavelet.std()
    return table(dark), table(bright)


def section(bus, rng, family, start, end, notes, level, attack, release, color=.8, pan=0):
    """Divisi with independent entrances, vibrato, pitch centre and dynamics."""
    count = {"bow": 5, "horn": 3, "voice": 7}[family]
    for i, note in enumerate(notes):
        hz = pitch(note)
        pos = pan + (.42*(-1)**i if len(notes)>1 else 0)
        for seat in np.linspace(-1,1,count):
            on = start + rng.uniform(0, min(.088,attack*.36))+.014*i
            t = clock(on, end)
            a = attack*rng.uniform(.8,1.18)
            swell = window(t, a, release*rng.uniform(.84,1.15))
            swell *= .87+.09*sin(t*rng.uniform(1.3,2.4)+rng.uniform(0,TAU))
            swell += .13*window(t, a, release)*exp(-((t-a)/.35)**2)
            vibrato = sin(TAU*rng.uniform(4.4,5.8)*t + .34*sin(4*t)+rng.uniform(0,TAU))
            pitch_motion = (.0014 if family=="horn" else .0046)*vibrato*rise(t/.43)
            pitch_motion += .0017*sin(t*3.1+rng.uniform(0,TAU))-.027*exp(-t/.065)
            cycles = np.cumsum(hz/SR*(1+.0034*seat+pitch_motion))+rng.random()
            idx = np.mod(cycles*2048,2048)
            lo, hi = spectra(rng, family, hz)
            # Periodic tables with a guard sample for interpolation.
            soft = np.interp(idx,np.arange(2049),np.r_[lo,lo[0]])
            loud = np.interp(idx,np.arange(2049),np.r_[hi,hi[0]])
            timbre = color*swell**1.5*(.9+.1*sin(5*t+.6*seat))
            grain = air(rng,t,650,5400)*(.05 if family=="bow" else .021)
            x = soft+(loud-soft)*timbre+grain*(1+exp(-6*t))
            amp = level / np.sqrt(count*len(notes)) * (.91**i)
            add(bus,on,amp*x*swell,np.clip(pos+.39*seat,-.94,.94))


def score(bus,rng):
    def play(*args):
        section(bus, rng, *args)

    # Eight slow beats on D. Fifth, suspended fourth, third, then the ninth
    # left hanging like a reflection when the fleet drops away.
    play("bow",0,8.85,[38,45,50],.086,.46,1.72,.62)
    play("horn",.07,4.54,[38,45,50],.112,.72,1.06,.87)
    play("horn",1.34,3.36,[57],.063,.59,.54,.77,-.19)
    play("horn",2.96,4.37,[62],.068,.38,.51,.82,.09)
    play("horn",3.97,7.99,[34,41,50],.118,.36,1.08,1.)
    play("bow",3.71,6.19,[67,58],.048,.74,.46,.74)
    play("bow",5.69,8.29,[65,57],.066,.57,.88,.65)
    play("horn",5.87,8.19,[53,57],.064,.59,1.26,.68)
    play("bow",7.21,10.61,[64],.034,.72,2.19,.22,-.39)

    # Submerged strings close in by a semitone as the gunners acquire range.
    play("bow",10.61,17.65,[45,52],.029,2.08,1.17,.3)
    play("bow",13.23,18.54,[53,58],.029,2.49,1.96,.46)
    play("bow",16.82,CUT,[38,45,52],.056,.59,.2,.81)
    for i, at in enumerate([17,18,19,19.75,20.5,21,21.5,21.875]):
        play("bow",at,at+.42,[38,50 if i%2==0 else 51],.04+i*.003,.073,.23,.82)

    # The returning horn call has lost its rising fifth. Descend D–C–Bb–A.
    play("horn",26.16,30.02,[38,45,50],.131,.77,1.47,.92)
    play("horn",26.95,29.6,[53,57],.077,.64,.91,.74)
    play("bow",27.12,29.71,[62,69],.063,.95,.82,.58)
    play("bow",29.02,30.82,[60,67],.071,.46,.53,.61)
    play("horn",29.13,32.72,[34,41,48],.117,.7,.92,.79)
    play("bow",30.38,31.77,[58,65],.076,.39,.44,.7)
    play("bow",31.35,32.92,[57,64],.089,.38,.51,.85)
    play("voice",30.57,33.83,[57,62,65],.057,1.72,.71,.56)

    # Accelerate to two beats per second, stretching each change across a cut.
    # Bbmaj7 – Cadd9 – Dm9 – Gm9 – A(sus4,b9), resolving to Dm(add9).
    changes = [
        (32.,33.88,[34,41,50],[53,57,62],[65,69]),
        (33.50,35.88,[36,43,48],[55,60,64],[62,67]),
        (35.50,37.88,[38,45,50],[57,62,65],[69,72]),
        (37.50,39.59,[31,43,50],[55,58,65],[69,74]),
        (39.25,40.52,[33,45,52],[57,62,64],[70,76]),
    ]
    for i,(on,off,bass,vowels,top) in enumerate(changes):
        play("horn",on,off,bass,.084+i*.006,.24,.44,.88)
        play("voice",on-.08,off+.11,vowels,.076+i*.011,.46,.49,.9)
        play("bow",on-.17,off,top,.083+i*.011,.45,.45,.94)
        for j in range(4 if i<4 else 2):
            s = on+j*.5
            play("bow",s,s+.47,[bass[j%3]],.053,.086,.24,.88,-.2)
    for on,off,note in [(32.61,33.72,70),(34.56,35.82,74),(36.71,37.76,76),
                        (37.47,38.69,77),(38.46,39.42,79),(39.22,40.39,76)]:
        play("bow",on,off,[note],.052,.29,.42,.96,-.28)
    play("horn",39.99,42.48,[38,45,50],.093,.28,1.87,.46)
    play("voice",40.,42.81,[50,57,65],.083,.49,2.12,.46)
    play("bow",39.99,43.1,[62,64,69,74],.072,.48,2.27,.36)


def atmosphere(bus,rng):
    # Pressure is mono. Wind and opposing glass harmonics are decorrelated.
    for start,end,level,hz,attack,release in [
        (0,8.87,.129,36.71,.37,1.33),(7.52,17.21,.064,36.71,1.13,1.47),
        (14.15,CUT,.085,34.65,2.83,.13),(27.5,30.36,.089,36.71,.79,.91),
        (29.34,33.51,.09,29.14,.81,.58),(40.,44.75,.064,36.71,.31,3.47)]:
        t = clock(start,end)
        phi = phase(hz+2.3*exp(-4*t)+.19*sin(3*t))
        bed = level*window(t,attack,release)
        add(bus,start,bed*(sin(phi)+.42*sin(2*phi+.15)+.22*sin(3*phi+.4)
                           +.21*air(rng,t,38,85)))
        for side in (-1,1):
            wind = .12*air(rng,t,88,307)+.028*air(rng,t,520,3050)
            add(bus,start,wind*bed,.91*side)
    for start, end, level in [(3.62,4.1,.073),(7.11,8.01,.063),(15.68,17.24,.089),
                              (18.31,18.76,.073),(20.16,20.62,.066),(21.3,CUT,.118)]:
        t = clock(start,end)
        u = t/(end-start)
        add(bus,start,level*window(t,.86*t[-1],.027)*(
            .62*air(rng,t,124,850)+sin(phase(68+143*u**2))))
    # The E from the horns hangs suspended as glass, becoming almost pure
    # in the coda where the last player is replaced by a single oscillator.
    for side in (-1,1):
        for i,(hz,amp) in enumerate([(293.66,.026),(440,.021),(659.25,.019),
                                     (1174.66,.01),(1760,.005),(3063,.0025)]):
            start = 7.66+.39*i
            t = clock(start,CUT)
            bow = .71+.29*sin(t*(1.8+i*.25)-i*1.34)
            tone = sin(TAU*t*(hz+side*(.19+i*.087))+i+.26*sin(3*t))
            env = window(t,2.49+.32*i,.39)*(.58+.64*rise(t/7))
            add(bus,start,amp*bow*tone*env,side*.81)
    t = clock(41.11,45.)
    add(bus,41.11,.021*sin(TAU*659.25*t+.12*sin(6*t))*window(t,.99,1.63),.23)
    for side in (-1,1):
        t = clock(40.,45.)
        add(bus,40.,window(t,.68,2.85)*(.017*air(rng,t,73,219)+
            .0028*air(rng,t,490,1900)),side*.93)
    # Stick-slip rattles of a hull heard from inside.
    for start,length,hz,pan in [(8.31,1.12,107,-.59),(10.86,.79,161,.68),
            (11.44,.41,211,.54),(13.28,1.19,83,-.79),(15.36,.66,194,.61),
            (16.16,.84,133,-.46),(30.81,.89,93,.72),(40.66,.77,91,-.69)]:
        t = clock(start, start+length)
        exc = np.zeros(len(t))
        u = .006
        while u < length*.72:
            exc[round(u*SR)] = rng.uniform(.3,1)
            u += rng.uniform(.009,.034)*(1.6-u/length)
        ring = np.zeros_like(t)
        for ratio, level in [(1,1),(1.65,.7),(3.27,.38),(5.51,.24),(9.53,.14)]:
            m = sin(phase(hz*ratio*(1-.15*t+.011*sin(35*t))))
            ring += level*signal.fftconvolve(exc, m*exp(-t*(19+4*ratio)))[:len(t)]
        add(bus, start, .018*window(t,.021,.14)*(ring+.22*air(rng,t,230,880)), pan)


# First seven ports enter three frames apart. Hit the strongest even-frame
# reflections and the common flash at 480. The last reply lands at 536.
SALVOS = ((414,417,420,423,426,429,432), (434,437,440,443,446,449,452,455,458),
          (464,467,470,473,476,480,482,485,488,490,492,494),
          (497,500,502,504,506,508,510,512,514,516,518,520,522,524,526,528,530,532,533,535))
DELAYS = (.039,.031,.044,.034,.028,.038)


def barrage(bus,rng):
    for j,frame in enumerate(f for group in SALVOS for f in group):
        start = frame/24
        pan = (-.76,.62,-.35,.82,-.72,.26,.54,-.61)[j%8]
        hz = pitch((86,93,88,89,98,91,95,100)[j%8])
        amp = rng.uniform(.67,1.04)*(1.19 if frame in (414,434,464,480,497,535) else .91)
        t = clock(start, min(start+.165,CUT))
        arc = phase(162 + (2550+110*(j%7))*exp(-t/.012) + 510*exp(-t/.036))
        plasma = sin(arc + .68*exp(-30*t)*sin(2.41*arc))
        ticks = np.maximum(0,air(rng,t,120,430))**1.4
        fizz = (.26+.48*ticks)*air(rng,t,2600,12400)
        zap = .152*plasma*exp(-29*t) + .087*fizz*exp(-47*t)
        zap += .19*air(rng,t,780,6800)*exp(-470*t)
        add(bus,start,amp*zap*window(t,.00038,.019),pan*exp(-32*t))
        punch = sin(phase(74+190*exp(-t/.011))) + .33*air(rng,t,106,412)
        add(bus,start,amp*.182*punch*window(t,.001,.034)*exp(-19*t))
        hit = start + DELAYS[j%len(DELAYS)]
        t = clock(hit, min(hit+.244,CUT))
        glass = np.zeros_like(t)
        for ratio,gain in [(1,1),(1.006,.33),(2.32,.38),(3.49,.23),(5.18,.13)]:
            glide = hz*ratio*(1+.19*exp(-t/.0023)-.015*rise(t/.066))
            glass += gain*sin(phase(glide))*exp(-(12+4*ratio)*t)
        ping = .119*glass + .084*sin(phase(770+4920*exp(-t/.019)))*exp(-52*t)
        add(bus,hit,amp*ping*window(t,.00045,.029),-np.sign(pan)*.91*rise(t/.036))



def ignition(bus,rng):
    t = clock(IGNITION,24)
    u = t
    engine = phase(29+37*u**2)
    add(bus,IGNITION,window(t,.84,.025)*(.31*sin(engine)+.114*sin(2*engine)))
    pilot = sin(phase(2260-1530*rise(t/.17)))
    add(bus,IGNITION,(.08*pilot+.1*air(rng,t,670,4500))*exp(-18*t)*window(t,.00065,.04))
    for side in (-1,1):
        phi = phase((225+1280*u**2.45)*(1+side*.003))
        whine = .049*sin(phi+.34*sin(2.1*phi))+.017*sin(2.997*phi)
        jet = .043*air(rng,t,670,4300)+.038*air(rng,t,150,340)
        add(bus,IGNITION,(whine+jet)*window(t,.74,.011),.66*side)
    # Launch, then stretch time to expose the contracting bow wave.
    t = clock(24.,26.)
    phi = phase(93+190*exp(-6*t)-53*rise(t/1.81))
    env = window(t,.015,.12)*(.83-.51*rise(t/.77)+.46*rise((t-1.23)/.6))
    add(bus,24.,env*(.21*sin(phi)+.082*air(rng,t,67,210)))
    add(bus,24.,.18*window(t,.0007,.23)*exp(-15*t)*air(rng,t,240,2110))
    for side in (-1,1):
        airfoil = (.069*air(rng,t,340,1140)+.025*air(rng,t,2140,5700)
                   +.043*sin(phase((170+1180*exp(-2.6*t))*(1+.009*side))))
        add(bus,24.,airfoil*env,.81*side)
    for i,r in enumerate((1,1.64,3.91,7.78)):
        t = clock(24.79,25.95)
        s = sin(phase(117*r*(1+.56*t**3+.011*sin(59*t))))
        add(bus,24.79,.048*s*window(t,1.06,.041)/np.sqrt(r),.6*(-1)**i)


def flyby(bus,rng,at,span,direction,level):
    start = at-.55*span
    t = clock(start,start+span)
    offset = (t-.55*span)/span
    p = np.tanh(offset/.12)
    cone = 1/(1+(offset/.16)**2)
    env = level*window(t,.23*span,.27*span)*(.31+.84*cone)
    phi = phase(355-269*p+117*exp(-13*t))
    add(bus,start,env*(.15*sin(phase(76-31*p))+.066*air(rng,t,70,260)))
    add(bus,start,env*(.084*sin(phi+1.1*sin(phi*1.71))+
                       .035*sin(phase(1660-1400*p))),direction*p*.84)
    for side in (-1,1):
        hiss = .062*air(rng,t,290,1700)+.039*air(rng,t,1700,8200)*cone
        add(bus,start,env*hiss,direction*.56*p+.4*side)


def turns(bus,rng):
    flyby(bus,rng,24.31,.68,1,1.11)
    for i,at in enumerate(TURNS):
        d = (-1)**i
        flyby(bus,rng,at-.069,.61,d,.92)
        flyby(bus,rng,at+.116,.39,-d,.67)
        t = clock(at,at+.28)
        snap = sin(phase(385+4210*exp(-t/.011)))+.77*air(rng,t,900,8200)
        add(bus,at,.21*window(t,.00016,.04)*snap*exp(-78*t),.67*d)
        for offset in np.r_[0,np.sort(rng.uniform(.002,.181,27))]:
            t = clock(at+offset,at+offset+.027)
            arc = air(rng,t,1250,11300)+sin(phase(540+3200*exp(-t/.002)))
            add(bus,at+offset,.109*arc*window(t,.00013,.005)*exp(-410*t-9*offset),
                d*(.8-8*offset))
    for i,at in enumerate(HITS[1:]):
        flyby(bus,rng,at-.158,.43,(-1)**(i+1),.83)
    flyby(bus,rng,38.48,.54,1,.86)


def breach(bus,rng,index,at):
    hero = index==0
    length = (5.82,1.97,1.99,1.72,1.79)[index]
    pan = (0,-.45,.43,-.37,.28)[index]
    gain = (1.18,.81,.87,.84,.95)[index]
    t = clock(at,at+length)
    # Decreasing pitch, harmonics that translate to small speakers, then
    # turbulent low-frequency pressure behind the coherent first wave.
    base = (32.8,38.9,36.7,34.65,32.7)[index]
    phi = phase(base+(55-base)*exp(-t/(.28 if hero else .143)))
    pressure = .49*sin(phi)+.16*sin(2*phi)+.077*sin(3*phi)
    add(bus,at,gain*pressure*window(t,.002,.53)*exp(-(1.35 if hero else 2.27)*t))
    blow = .35*sin(phase(72+266*exp(-t/.017)))+.21*air(rng,t,160,1350)
    blow += .27*air(rng,t,1500,9100)*exp(-83*t)
    if hero:
        # Leading edge of the puncture before the slower hull modes excite.
        blow += .71*sin(phase(575+1910*exp(-t/.00094)))*exp(-410*t)
    add(bus,at,gain*blow*exp(-19*t)*window(t,.00018,.1),pan)
    roar = .151*air(rng,t,47,151)*window(t,.044,.43)*exp(-1.76*t)
    add(bus,at,gain*roar)
    for side in (-1,1):
        fire = .115*air(rng,t,128,493)+.087*air(rng,t,416,1380)*exp(-2.9*t)
        fire += .061*air(rng,t,1060,5040)*exp(-6*t)
        add(bus,at,gain*fire*exp(-(1.43 if hero else 2.48)*t)*window(t,.028,.5),.84*side)
        if hero:
            # The fireball blooms again well behind the hull fracture.
            slow = (.068*air(rng,t,53,217)+.031*air(rng,t,196,516))
            add(bus,at,slow*window(t,.68,3.82)*exp(-.44*t),side*.69)
    plates = [(.003,162,-.4),(.079,241,.75),(.19,104,-.86),(.38,181,.35)]
    if hero:
        plates += [(.76,96,-.53),(1.24,151,.68),(1.89,75,-.72),(2.85,124,.54)]
    for delay,hz,pos in plates:
        delay *= 1 if hero else rng.uniform(.75,1.32)
        start = at+delay
        t = clock(start,start+(1.69 if hero else .82))
        stress = 1+.39*exp(-11*t)+.024*sin(69*t)+.014*air(rng,t,18,82)
        stress *= rng.uniform(.84,1.16)*(1-.32*rise(t/1.64))
        plate = sum(sin(phase(hz*stress*r))*exp(-r*t*.74)/r**.54
                    for r in (1,1.57,2.86,4.37,6.28,10.77))
        tear = np.tanh(1.4*plate+.38*air(rng,t,394,2400))
        env = exp(-2.85*t-.84*delay)*window(t,.0018,.2)
        add(bus,start,gain*.17*tear*env,pos)
    for delay in np.sort(rng.uniform(.02,1,102 if hero else 29)**1.61)*(4.41 if hero else 1.16):
        start = at+delay
        t = clock(start,start+(.72 if hero else .31))
        f = rng.uniform(430,2260)/(1+.34*delay)
        chip = .74*air(rng,t,1100,7800)*exp(-240*t)
        for r in (1,1.48,2.93,4.19):
            chip += sin(TAU*f*r*t)*exp(-t*(19+8*r)/(1+delay*.75))/r
        level = rng.uniform(.022,.079)*exp(-(.53 if hero else 1.47)*delay)
        add(bus,start,gain*level*window(t,.00026,.055)*chip,rng.uniform(-.96,.96))


def hall(bus,rng,rt,amount):
    # Diffuse stereo field, with a shorter high-frequency decay and
    # individually timed cross-channel reflections. Keep the sub image dry.
    t = clock(0,rt)
    send = band(bus,147,9150)
    wet = np.zeros_like(send)
    for ch in range(2):
        ir = (air(rng,t,128,1480)*exp(-6.91*t/rt)+air(rng,t,1280,7920)*exp(-13*t/rt))
        ir *= rise((t-.019)/.044)
        ir /= np.linalg.norm(ir)
        src = .77*send[:,ch]+.23*send[:,1-ch]
        wet[:,ch] = amount*signal.oaconvolve(src,ir)[:N]
        for d,level in [(.022,.12),(.041,.078),(.079,.063),(.117,.048)]:
            n = round((d+rng.uniform(-.006,.006))*SR)
            wet[n:,ch] += level*send[:-n,1-ch]
    # Gate the return, fading back in beneath ignition.
    a,b = round(CUT*SR),round(IGNITION*SR)
    wet[a:b] = 0
    wet[b:b+round(rt*SR)] *= rise(t/.36)[:,None]
    return bus+wet


def compose(rng):
    music = np.zeros((N,2))
    fx = np.zeros_like(music)
    score(music,rng)
    music = hall(music,rng,3.78,.17)
    atmosphere(fx,rng)
    barrage(fx,rng)
    ignition(fx,rng)
    turns(fx,rng)
    for i,at in enumerate(HITS):
        # Draw a breath before each hull fails. Preserve the full transient.
        t = clock(at-.119,at+.45)
        duck = window(t,.092,.436)
        idx = round((at-.119)*SR)
        music[idx:idx+len(t)] *= (1-.54*duck[:,None])
        breach(fx,rng,i,at)
    return music+hall(fx,rng,1.92,.079)


def integrated(x):
    # BS.1770 at 48 kHz, two channels, 400 ms blocks with 75% overlap.
    y = signal.lfilter([1.53512486,-2.69169619,1.19839281],
                       [1,-1.69065929,.73248077],x,axis=0)
    y = signal.lfilter([1,-2,1],[1,-1.99004745,.99007225],y,axis=0)
    powers = (y*y).reshape(N//(SR//10),-1).mean(axis=1)*2
    blocks = np.convolve(powers,np.full(4,.25),"valid")
    blocks = blocks[blocks > 10**((-70+.691)/10)]
    return -.691 + 10*np.log10(blocks[blocks > blocks.mean()/10].mean())


def master(x):
    t = clock(0,45)
    x = band(x,22,17500)
    before = rise((CUT-t)/.022)
    after = rise((t-IGNITION)/.00068)
    x *= (window(t,.029,.82)*(before+after))[:,None]
    assert np.isfinite(x).all()
    # A stereo-linked lookahead gain envelope ducks only peak clusters.
    # A final 4x soft knee catches single transients and intersample peaks.
    env = ndimage.maximum_filter1d(np.abs(x).max(axis=1),size=913)
    gain = 10**((-15-integrated(x))/20)
    for _ in range(7):
        reduction = np.maximum(0,1-(.771/np.maximum(env*gain,1.e-6))**.66)
        release = signal.lfilter([.00048],[1,-.99952],reduction)
        attack = ndimage.uniform_filter1d(reduction,305)
        limited = x*(gain*(1-np.maximum(attack,release)))[:,None]
        y = np.empty_like(x)
        for ch in range(2):
            z = signal.resample_poly(limited[:,ch],4,1)
            hot = np.abs(z)>.649
            z[hot] = np.sign(z[hot])*(.649+.135*np.tanh((np.abs(z[hot])-.649)/.135))
            y[:,ch] = signal.resample_poly(z,1,4)
        delta = -15-integrated(y)
        if abs(delta)<.002:
            break
        gain *= 10**(delta/20)
    assert np.isfinite(y).all() and abs(delta)<.05
    print(f"Gain {gain:.4f}, limiter >1 dB on {(reduction>.109).mean():.2%} of samples")
    return y


def db(value):
    return 20*np.log10(np.maximum(value,1.e-12))


def audit(y):
    peak = max(abs(signal.resample_poly(ch,8,1)).max() for ch in y.T)
    assert np.isfinite(y).all() and db(peak)<=-1.5 and abs(integrated(y)+15)<.5
    print(f"{OUT} | {N} stereo frames | PCM24 | {SR} Hz | {integrated(y):.3f} LUFS | "
          f"{db(peak):.3f} dBTP (8x) | {db(abs(y).max()):.3f} dBFS | no clips or NaN/Inf")
    print("First/last:",y[[0,-1]].tolist(),"| zero frames through cut:",round((IGNITION-CUT)*SR))
    assert not y[round(CUT*SR):round(IGNITION*SR)].any()
    shots = [f/24 for group in SALVOS for f in group]
    for i,sec in enumerate(shots):
        for mark in (sec,sec+DELAYS[i%len(DELAYS)]):
            s = round(mark*SR)
            assert abs(y[s:s+480]).max()>.05
    print(f"Verified {len(shots)} pulse and reply windows.")
    for sec in (shots[0],shots[-1],23.,24.,*sorted(HITS+TURNS)):
        s = round(sec*SR)
        span = abs(y[s:s+1920]).max(axis=1)
        print(f"{sec:5.2f} s | {s:7d} | first 40 ms {db(span.max()):6.2f} dBFS "
              f"at +{span.argmax()*1000/SR:5.2f} ms")
        assert span.max()>.05
    for at in HITS:
        s = round(at*SR)
        mono = y[s:s+SR//2].mean(axis=1)
        spec = abs(np.fft.rfft(mono*np.hanning(len(mono)),SR))
        hz = np.argmax(spec[24:64])+24
        print(f"{at:5.2f} s | low frequency peak {hz} Hz")
        assert 32<=hz<=55


def write_and_check(x,rng):
    dither = rng.random(x.shape)-rng.random(x.shape)
    q = np.rint(x*2**23+dither).astype("<i4", order="C")
    q[:48] = q[-48:] = 0
    q[round(CUT*SR):round(IGNITION*SR)] = 0
    assert abs(q).max() < 2**23-1
    OUT.parent.mkdir(exist_ok=True,parents=True)
    with wave.open(str(OUT),"wb") as wav:
        wav.setparams((2,3,SR,N,"NONE","not compressed"))
        wav.writeframes(q.view(np.uint8).reshape(-1,4)[:,:3].tobytes())
    with wave.open(str(OUT),"rb") as wav:
        assert wav.getparams()[:4] == (2,3,SR,N)
        b = np.frombuffer(wav.readframes(N),np.uint8).reshape(N,2,3).astype(np.int32)
    pcm = (b[:,:,0]<<8 | b[:,:,1]<<16 | b[:,:,2]<<24)>>8
    assert np.array_equal(pcm,q) and not pcm[[0,-1]].any()
    audit(pcm/2**23)


if __name__ == "__main__":
    random = np.random.default_rng(740308)
    write_and_check(master(compose(random)),random)

