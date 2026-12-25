#!/usr/bin/env python3
"""Generate English Pixar character voices via StepFun stepaudio-2.5-tts, mix with 48kHz orchestral WAV + ducking, and emit bilingual EN+ZH ASS subtitles."""
import glob, json, math, os, subprocess, sys, urllib.request, urllib.error, wave
import numpy as np

PROJ = "."
BASE_WAV = os.path.join(PROJ, "output/stepfun_christmas_v2_30s.wav")
OUT_WAV = os.path.join(PROJ, "output/stepfun_christmas_v24_tts_30s.wav")
OUT_ASS = os.path.join(PROJ, "output/stepfun_christmas_v24_subs.ass")
CLIPS_DIR = os.path.join(PROJ, "output/tts_v24")
FFMPEG = "ffmpeg"
os.makedirs(CLIPS_DIR, exist_ok=True)

def get_step_creds():
    key = os.environ.get("STEPFUN_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Please set STEPFUN_API_KEY environment variable")
    base = os.environ.get("STEPFUN_API_BASE", "https://api.stepfun.ai/step_plan/v1")
    return base, key

# Carefully timed to exact 24fps film beats (total 30.00s = 720 frames):
# f158 = 6.58s (jump peak miss), f190 = 7.92s (sad hug), f295 = 12.29s (whale swoop),
# f312 = 13.00s (RESET button slam!), f408 = 17.00s (riding takeoff!),
# f528 = 22.00s (treetop click!), f648 = 27.00s (finale title reveal!)
LINES = [
    {
        "id": "01_too_high",
        "speaker": "Step",
        "voice": "lively-girl",
        "tts_input": "(sad) Oh no... it's way too high!",
        "en": "Oh no... it's way too high!",
        "zh": "糟了……实在太高啦！",
        "start_sec": 6.45,
        "max_dur": 2.40,
        "gain": 1.05,
        "pan": -0.05,
        "pitch_shift": 1.06,  # subtle cute chibi lift
    },
    {
        "id": "02_reset",
        "speaker": "DeepSeek",
        "voice": "vibrant-youth",
        "tts_input": "(cheerful) I've got you! Time to RESET!",
        "en": "I've got you! Time to RESET!",
        "zh": "交给我！一键 RESET！",
        "start_sec": 11.40,
        "max_dur": 2.30,
        "gain": 1.08,
        "pan": -0.10,
        "pitch_shift": 1.00,
    },
    {
        "id": "03_flying",
        "speaker": "Step",
        "voice": "lively-girl",
        "tts_input": "(excited) Whoa! We're flying!",
        "en": "Whoa! We're flying!",
        "zh": "哇哦！我们起飞啦！",
        "start_sec": 16.95,
        "max_dur": 2.10,
        "gain": 1.05,
        "pan": 0.0,
        "pitch_shift": 1.06,
    },
    {
        "id": "04_we_did_it",
        "speaker": "Step",
        "voice": "lively-girl",
        "tts_input": "(cheerful) Yes! We saved Christmas!",
        "en": "Yes! We saved Christmas!",
        "zh": "耶！我们拯救了圣诞节！",
        "start_sec": 22.15,
        "max_dur": 2.35,
        "gain": 1.08,
        "pan": 0.05,
        "pitch_shift": 1.06,
    },
    {
        "id": "05_merry_christmas",
        "speaker": "Both",
        "voice": "lively-girl",
        "tts_input": "(cheerful) Merry Christmas, everyone!",
        "en": "Merry Christmas, everyone!",
        "zh": "祝大家圣诞快乐！",
        "start_sec": 26.65,
        "max_dur": 2.60,
        "gain": 1.05,
        "pan": 0.0,
        "pitch_shift": 1.03,
    },
]

base_url, api_key = get_step_creds()
speech_url = base_url.rstrip("/") + "/audio/speech"

# 1. Generate raw clips via StepAudio-2.5-TTS
clip_meta = []
for item in LINES:
    raw_mp3 = os.path.join(CLIPS_DIR, f"{item['id']}_raw.mp3")
    proc_wav = os.path.join(CLIPS_DIR, f"{item['id']}_48k.wav")
    payload = json.dumps({
        "model": "stepaudio-2.5-tts",
        "input": item["tts_input"],
        "voice": item["voice"],
        "response_format": "mp3",
    }).encode("utf-8")
    req = urllib.request.Request(speech_url, data=payload, headers={
        "Authorization": "Bearer " + api_key.strip(),
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        audio_bytes = r.read()
    with open(raw_mp3, "wb") as f:
        f.write(audio_bytes)

    # Trim leading/trailing silence, normalize loudness, optional subtle cute pitch lift -> 48kHz mono PCM16 WAV
    ps = item["pitch_shift"]
    af_parts = [
        "silenceremove=start_periods=1:start_silence=0.02:start_threshold=-42dB",
        "areverse",
        "silenceremove=start_periods=1:start_silence=0.03:start_threshold=-42dB",
        "areverse",
    ]
    if abs(ps - 1.0) > 1e-3:
        af_parts.append(f"asetrate=48000*{ps:.4f},aresample=48000,atempo={1.0/ps:.4f}")
    af_parts.append("highpass=f=95,acompressor=threshold=-16dB:ratio=3:attack=5:release=60,alimiter=limit=0.92")

    subprocess.run([
        FFMPEG, "-y", "-i", raw_mp3,
        "-ar", "48000", "-ac", "1",
        "-af", ",".join(af_parts),
        "-c:a", "pcm_s16le", proc_wav
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    with wave.open(proc_wav, "rb") as w:
        nframes = w.getnframes()
        sr = w.getframerate()
        dur = nframes / float(sr)
        pcm = np.frombuffer(w.readframes(nframes), dtype=np.int16).astype(np.float32) / 32768.0

    # If clip is slightly longer than max_dur, gently speed up via atempo
    if dur > item["max_dur"]:
        tempo = min(1.22, dur / item["max_dur"])
        subprocess.run([
            FFMPEG, "-y", "-i", proc_wav,
            "-af", f"atempo={tempo:.4f}",
            "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", proc_wav + ".tmp.wav"
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.replace(proc_wav + ".tmp.wav", proc_wav)
        with wave.open(proc_wav, "rb") as w:
            nframes = w.getnframes()
            dur = nframes / float(w.getframerate())
            pcm = np.frombuffer(w.readframes(nframes), dtype=np.int16).astype(np.float32) / 32768.0

    # Normalize clip RMS to clean dialogue level (~0.24 RMS, peak <= 0.85)
    rms = float(np.sqrt(np.mean(pcm * pcm) + 1e-12))
    if rms > 1e-5:
        pcm = pcm * (0.24 / rms)
    peak = float(np.max(np.abs(pcm)) + 1e-12)
    if peak > 0.82:
        pcm = pcm * (0.82 / peak)

    clip_meta.append({**item, "dur": dur, "pcm": pcm})
    print(f"[TTS] {item['id']} voice={item['voice']} dur={dur:.2f}s start={item['start_sec']:.2f}s..{item['start_sec']+dur:.2f}s")

# 2. Load 30s orchestral WAV and mix with smooth music ducking (-5.5 dB during dialogue)
with wave.open(BASE_WAV, "rb") as w:
    assert w.getframerate() == 48000 and w.getnchannels() == 2 and w.getsampwidth() == 2
    n_total = w.getnframes()
    music = np.frombuffer(w.readframes(n_total), dtype=np.int16).astype(np.float32).reshape(-1, 2) / 32768.0

duck = np.ones(n_total, dtype=np.float32)
voice_bus = np.zeros((n_total, 2), dtype=np.float32)
sr = 48000
fade_in_n = int(0.16 * sr)
fade_out_n = int(0.26 * sr)

for c in clip_meta:
    i0 = int(round(c["start_sec"] * sr))
    pcm = c["pcm"] * float(c["gain"])
    i1 = min(n_total, i0 + len(pcm))
    L = i1 - i0
    if L <= 0:
        continue
    # Smooth micro fade on voice edges
    edge = min(400, L // 4)
    if edge > 1:
        ramp = np.linspace(0.0, 1.0, edge, dtype=np.float32)
        pcm[:edge] *= ramp
        pcm[L - edge:L] *= ramp[::-1]
    pan = float(c["pan"])
    gl = math.sqrt(0.5 * (1.0 - pan)) * math.sqrt(2.0)
    gr = math.sqrt(0.5 * (1.0 + pan)) * math.sqrt(2.0)
    voice_bus[i0:i1, 0] += pcm[:L] * gl
    voice_bus[i0:i1, 1] += pcm[:L] * gr

    # Smooth ducking envelope (~0.52 = -5.7 dB under speech)
    d0 = max(0, i0 - fade_in_n)
    d1 = min(n_total, i1 + fade_out_n)
    env = np.full(d1 - d0, 0.54, dtype=np.float32)
    fi = i0 - d0
    if fi > 1:
        env[:fi] = np.linspace(1.0, 0.54, fi, dtype=np.float32)
    fo = d1 - i1
    if fo > 1:
        env[len(env) - fo:] = np.linspace(0.54, 1.0, fo, dtype=np.float32)
    duck[d0:d1] = np.minimum(duck[d0:d1], env)

mix = music * duck[:, None] + voice_bus
# Soft-clip limiter at 0.92 for clean headroom
peak = float(np.max(np.abs(mix)))
if peak > 0.90:
    mix = np.tanh(mix / 0.90) * 0.90
# Strict 5ms fade-in/out to zero
edge_n = int(0.005 * sr)
mix[:edge_n] *= np.linspace(0.0, 1.0, edge_n, dtype=np.float32)[:, None]
mix[-edge_n:] *= np.linspace(1.0, 0.0, edge_n, dtype=np.float32)[:, None]

pcm16 = np.clip(np.round(mix * 32767.0), -32768, 32767).astype(np.int16)
with wave.open(OUT_WAV, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(48000)
    w.writeframes(pcm16.tobytes())

print(f"[MIX] Wrote {OUT_WAV} frames={n_total} peak={float(np.max(np.abs(mix))):.4f} rms={float(np.sqrt(np.mean(mix*mix))):.4f}")

# 3. Generate sleek Pixar bilingual EN + ZH ASS subtitles
def ass_ts(sec: float) -> str:
    sec = max(0.0, min(29.96, sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60.0
    return f"{h}:{m:02d}:{s:05.2f}"

ass_header = """[Script Info]
Title: StepFun x DeepSeek Christmas v2.4 Bilingual Subtitles
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ZH,PingFang SC,44,&H00FFF8E7,&H000000FF,&H00141822,&H88000000,1,0,0,0,100,100,1.2,0,1,3.2,1.6,2,80,80,58,1
Style: EN,Helvetica Neue,30,&H00DCE8FF,&H000000FF,&H00141822,&H88000000,1,0,0,0,100,100,0.4,0,1,2.6,1.2,2,80,80,22,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

events = []
for c in clip_meta:
    t0 = max(0.0, c["start_sec"] - 0.05)
    t1 = min(29.85, c["start_sec"] + max(c["dur"] + 0.25, 1.85))
    events.append(f"Dialogue: 0,{ass_ts(t0)},{ass_ts(t1)},ZH,{c['speaker']},0,0,0,,{{\\fad(120,160)}}{c['zh']}")
    events.append(f"Dialogue: 0,{ass_ts(t0)},{ass_ts(t1)},EN,{c['speaker']},0,0,0,,{{\\fad(120,160)}}{c['en']}")

with open(OUT_ASS, "w", encoding="utf-8") as f:
    f.write(ass_header + "\n".join(events) + "\n")
print(f"[SUBS] Wrote {OUT_ASS} ({len(clip_meta)} bilingual cues)")
