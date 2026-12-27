#!/usr/bin/env python3
"""
Blender 4.3+ Two-Stage Anime-Cinema Post-Production Pipeline:
  - Pass 1 (VSE Kinetic Cut):
      Assembles clips with damped impact camera shake, kinetic zoom-punch,
      and 100% white-core overexposure flash transitions.
  - Pass 2a (CPU Compositor Optical Bloom & Grade):
      Applies Lift/Gamma/Gain S-curve contrast punch, optical FOG_GLOW Bloom,
      and subtle horizontal anamorphic lens STREAKS (forced CPU compositor for headless safety).
  - Pass 2b (VSE Sharp Overlays & Audio Mux):
      Composites razor-sharp un-bloomed watermark, subtitles, black fades,
      and stereo SFX master WAV -> H.264 High + AAC 256kbps MP4.

Usage:
  blender -b --python scripts/blender_post_pipeline.py -- --config timeline.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Blender Two-Stage Optical Bloom + Kinetic Post Pipeline")
    ap.add_argument("--config", required=True, help="JSON timeline configuration file")
    return ap.parse_args(argv)


def key_alpha(strip, keys):
    for frame, val in keys:
        strip.blend_alpha = val
        strip.keyframe_insert(data_path="blend_alpha", frame=frame)


def add_kinetic_punch_and_shake(strip, base_scale, f_start, f_end, hit_frames):
    safe_base = base_scale * 1.038
    strip.transform.scale_x = safe_base
    strip.transform.scale_y = safe_base
    strip.transform.offset_x = 0.0
    strip.transform.offset_y = 0.0
    for f in (f_start, f_end):
        for prop in ("scale_x", "scale_y", "offset_x", "offset_y"):
            strip.transform.keyframe_insert(data_path=prop, frame=f)

    for hit in hit_frames:
        f_hit = int(hit["frame"])
        amp_px = float(hit.get("shake_px", 15.0))
        zoom_bump = float(hit.get("zoom_bump", 0.048))
        dur = int(hit.get("dur", 12))
        if f_hit < f_start - 2 or f_hit > f_end:
            continue
        if f_hit - 1 >= f_start:
            strip.transform.scale_x = safe_base
            strip.transform.scale_y = safe_base
            strip.transform.offset_x = 0.0
            strip.transform.offset_y = 0.0
            for prop in ("scale_x", "scale_y", "offset_x", "offset_y"):
                strip.transform.keyframe_insert(data_path=prop, frame=f_hit - 1)
        for k in range(dur + 1):
            f = f_hit + k
            if f < f_start or f > f_end:
                continue
            decay = math.exp(-k * 0.32) if k < dur else 0.0
            strip.transform.offset_x = amp_px * decay * math.sin(k * 2.65)
            strip.transform.offset_y = amp_px * 0.75 * decay * math.cos(k * 3.25)
            sc = safe_base * (1.0 + zoom_bump * decay)
            strip.transform.scale_x = sc
            strip.transform.scale_y = sc
            for prop in ("scale_x", "scale_y", "offset_x", "offset_y"):
                strip.transform.keyframe_insert(data_path=prop, frame=f)


def main():
    args = parse_args()
    cfg = json.load(open(args.config, "r", encoding="utf-8"))
    base_dir = os.path.dirname(os.path.abspath(args.config))

    def res(p):
        return p if os.path.isabs(p) else os.path.abspath(os.path.join(base_dir, p))

    fps = int(cfg.get("fps", 24))
    total_frames = int(cfg["total_frames"])
    out_mp4 = res(cfg["output_mp4"])
    audio_wav = res(cfg["audio_wav"])
    os.makedirs(os.path.dirname(out_mp4), exist_ok=True)
    tmp1 = out_mp4 + ".pass1_kinetic.mp4"
    tmp2 = out_mp4 + ".pass2_bloomed.mp4"

    shots = cfg["shots"]
    paths = [res(s["file"]) for s in shots]
    if cfg.get("assert_unique_clips", True):
        assert len(paths) == len(set(paths)), "Duplicate clip detected in shots!"

    # --- PASS 1: VSE Kinetic Cut + Shake + Overexposure Flashes ---
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.use_sequencer = True
    scene.render.use_compositing = False
    scene.sequence_editor_create()
    seq = scene.sequence_editor
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.render.resolution_x = int(cfg.get("width", 1920))
    scene.render.resolution_y = int(cfg.get("height", 1080))
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    scene.render.ffmpeg.ffmpeg_preset = "REALTIME"
    scene.render.ffmpeg.gopsize = 6
    scene.render.ffmpeg.audio_codec = "NONE"
    scene.render.filepath = tmp1

    base_scale_fill = float(cfg.get("base_scale_fill", 1.012))
    hits = cfg.get("impact_hits", [])
    for i, s in enumerate(shots):
        fpath = res(s["file"])
        f_start, f_dur, f_trim = int(s["start"]), int(s["dur"]), int(s.get("trim_in", 0))
        extra_scale = float(s.get("scale", 1.0))
        st = seq.sequences.new_movie(name=f"shot_{i+1:02d}", filepath=fpath, channel=2, frame_start=f_start - f_trim)
        st.frame_offset_start = f_trim
        st.frame_final_start = f_start
        st.frame_final_end = f_start + f_dur
        add_kinetic_punch_and_shake(st, base_scale_fill * extra_scale, f_start, f_start + f_dur - 1, hits)

    for idx_fl, fl_cfg in enumerate(cfg.get("flashes", [])):
        f_hit = int(fl_cfg["frame"])
        peak_a = float(fl_cfg.get("peak", 1.0))
        dur_fl = int(fl_cfg.get("dur", 7))
        col = tuple(fl_cfg.get("color", [1.0, 0.98, 0.92]))
        fl = seq.sequences.new_effect(name=f"flash_{idx_fl+1}", type="COLOR", channel=3, frame_start=f_hit, frame_end=f_hit + dur_fl)
        fl.color = col
        fl.blend_type = "ALPHA_OVER"
        if fl_cfg.get("mega", False):
            key_alpha(fl, [(f_hit, 0.55), (f_hit + 1, peak_a), (f_hit + 2, peak_a), (f_hit + 4, peak_a * 0.6), (f_hit + dur_fl - 1, 0.0)])
        else:
            key_alpha(fl, [(f_hit, peak_a), (f_hit + 1, peak_a * 0.65), (f_hit + dur_fl - 1, 0.0)])

    print(f"[pass1] Rendering kinetic intermediate -> {tmp1}", flush=True)
    bpy.ops.render.render(animation=True)

    # --- PASS 2a: CPU Compositor Optical Fog Glow + Anamorphic Streaks + S-Curve ---
    grade = cfg.get("grade", {})
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc_g = bpy.context.scene
    sc_g.render.use_sequencer = False
    sc_g.render.use_compositing = True
    sc_g.render.compositor_device = "CPU"
    sc_g.view_settings.view_transform = "Standard"
    sc_g.view_settings.look = "None"
    sc_g.render.resolution_x = int(cfg.get("width", 1920))
    sc_g.render.resolution_y = int(cfg.get("height", 1080))
    sc_g.render.resolution_percentage = 100
    sc_g.render.fps = fps
    sc_g.frame_start = 1
    sc_g.frame_end = total_frames

    sc_g.use_nodes = True
    nt = sc_g.node_tree
    nt.nodes.clear()
    clip_img = bpy.data.images.load(tmp1)
    clip_img.source = "MOVIE"
    n_mov = nt.nodes.new("CompositorNodeImage")
    n_mov.image = clip_img
    n_mov.frame_duration = total_frames
    n_mov.frame_start = 1
    n_mov.use_auto_refresh = True

    n_cb = nt.nodes.new("CompositorNodeColorBalance")
    n_cb.correction_method = "LIFT_GAMMA_GAIN"
    n_cb.lift = tuple(grade.get("lift", [0.942, 0.948, 0.960]))
    n_cb.gamma = tuple(grade.get("gamma", [1.035, 1.035, 1.035]))
    n_cb.gain = tuple(grade.get("gain", [1.16, 1.15, 1.14]))

    n_hsv = nt.nodes.new("CompositorNodeHueSat")
    n_hsv.inputs["Saturation"].default_value = float(grade.get("saturation", 1.08))

    n_glare = nt.nodes.new("CompositorNodeGlare")
    n_glare.glare_type = "FOG_GLOW"
    n_glare.quality = "HIGH"
    n_glare.threshold = float(grade.get("bloom_threshold", 0.70))
    n_glare.size = int(grade.get("bloom_size", 8))
    n_glare.mix = float(grade.get("bloom_mix", -0.34))

    n_streak = nt.nodes.new("CompositorNodeGlare")
    n_streak.glare_type = "STREAKS"
    n_streak.quality = "MEDIUM"
    n_streak.streaks = 2
    n_streak.angle_offset = 0.0
    n_streak.threshold = float(grade.get("streak_threshold", 0.91))
    n_streak.fade = 0.88
    n_streak.mix = float(grade.get("streak_mix", -0.66))

    n_comp = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(n_mov.outputs["Image"], n_cb.inputs["Image"])
    nt.links.new(n_cb.outputs["Image"], n_hsv.inputs["Image"])
    nt.links.new(n_hsv.outputs["Image"], n_glare.inputs["Image"])
    nt.links.new(n_glare.outputs["Image"], n_streak.inputs["Image"])
    nt.links.new(n_streak.outputs["Image"], n_comp.inputs["Image"])

    sc_g.render.image_settings.file_format = "FFMPEG"
    sc_g.render.ffmpeg.format = "MPEG4"
    sc_g.render.ffmpeg.codec = "H264"
    sc_g.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    sc_g.render.ffmpeg.ffmpeg_preset = "REALTIME"
    sc_g.render.ffmpeg.gopsize = 12
    sc_g.render.ffmpeg.audio_codec = "NONE"
    sc_g.render.filepath = tmp2

    print(f"[pass2a] Applying CPU Compositor Optical Bloom + Streaks -> {tmp2}", flush=True)
    bpy.ops.render.render(animation=True)

    # --- PASS 2b: Crisp Un-Bloomed Overlays & Audio Mux ---
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.use_sequencer = True
    sc.render.use_compositing = False
    sc.sequence_editor_create()
    seq = sc.sequence_editor
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.render.resolution_x = int(cfg.get("width", 1920))
    sc.render.resolution_y = int(cfg.get("height", 1080))
    sc.render.resolution_percentage = 100
    sc.render.fps = fps
    sc.frame_start = 1
    sc.frame_end = total_frames
    sc.render.image_settings.file_format = "FFMPEG"
    sc.render.ffmpeg.format = "MPEG4"
    sc.render.ffmpeg.codec = "H264"
    sc.render.ffmpeg.constant_rate_factor = "HIGH"
    sc.render.ffmpeg.ffmpeg_preset = "GOOD"
    sc.render.ffmpeg.gopsize = 12
    sc.render.ffmpeg.audio_codec = "AAC"
    sc.render.ffmpeg.audio_bitrate = 256
    sc.render.ffmpeg.audio_mixrate = 44100
    sc.render.ffmpeg.audio_channels = "STEREO"
    sc.render.filepath = out_mp4

    seq.sequences.new_movie(name="bloomed", filepath=tmp2, channel=2, frame_start=1)
    for idx_ov, ov in enumerate(cfg.get("overlays", [])):
        st = seq.sequences.new_image(name=f"overlay_{idx_ov+1}", filepath=res(ov["file"]), channel=int(ov.get("channel", 4)), frame_start=int(ov["start"]))
        st.frame_final_end = int(ov["end"])
        st.blend_type = "ALPHA_OVER"
        key_alpha(st, [(int(k[0]), float(k[1])) for k in ov["alpha_keys"]])

    b_in = seq.sequences.new_effect(name="fade_in", type="COLOR", channel=6, frame_start=1, frame_end=13)
    b_in.color = (0.0, 0.0, 0.0)
    b_in.blend_type = "ALPHA_OVER"
    key_alpha(b_in, [(1, 1.0), (12, 0.0)])

    b_out = seq.sequences.new_effect(name="fade_out", type="COLOR", channel=6, frame_start=total_frames - 26, frame_end=total_frames + 1)
    b_out.color = (0.0, 0.0, 0.0)
    b_out.blend_type = "ALPHA_OVER"
    key_alpha(b_out, [(total_frames - 26, 0.0), (total_frames, 1.0)])

    snd = seq.sequences.new_sound(name="master_audio", filepath=audio_wav, channel=1, frame_start=1)
    snd.volume = 1.0

    print(f"[pass2b] Muxing sharp overlays & stereo audio -> {out_mp4}", flush=True)
    bpy.ops.render.render(animation=True)
    print(f"[done] {out_mp4} ({os.path.getsize(out_mp4)/(1024*1024):.2f} MB)", flush=True)

    for f in (tmp1, tmp2):
        if os.path.exists(f):
            os.remove(f)


if __name__ == "__main__":
    main()
