#!/usr/bin/env python3
"""
Blender 4.3+ Three-Pass Cinema Assembly — Dragon Raja Four Heroines (v3)
Usage:
  blender -b --python src/assemble_v3.py -- \
    --clips-dir ./clips --assets-dir ./assets --out ./dragonraja_four_heroines_v3_1080p.mp4
"""
import argparse
import math
import os
import sys
import bpy

TOTAL_FRAMES = 912  # 38.00s @ 24fps


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips-dir", default="./clips")
    ap.add_argument("--assets-dir", default="./assets")
    ap.add_argument("--out", default="./dragonraja_four_heroines_v3_1080p.mp4")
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

    for f_hit, amp_px, zoom_bump, dur in hit_frames:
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
            decay = math.exp(-k * 0.34) if k < dur else 0.0
            strip.transform.offset_x = amp_px * decay * math.sin(k * 2.7)
            strip.transform.offset_y = amp_px * 0.70 * decay * math.cos(k * 3.3)
            sc = safe_base * (1.0 + zoom_bump * decay)
            strip.transform.scale_x = sc
            strip.transform.scale_y = sc
            for prop in ("scale_x", "scale_y", "offset_x", "offset_y"):
                strip.transform.keyframe_insert(data_path=prop, frame=f)


def run_pipeline(clips_dir: str, assets_dir: str, out_mp4: str):
    shots = [
        (os.path.join(clips_dir, "01_nono_dragon_omni.mp4"),          1, 120,  0, 1.518),
        (os.path.join(clips_dir, "02_nono_blade_h3_768p.mp4"),      121, 120,  0, 1.446),
        (os.path.join(clips_dir, "03_xiami_ruin_kinetic_v2.mp4"),   241, 108, 14, 1.446),
        (os.path.join(clips_dir, "04_xiami_ice_slash_h3_768p.mp4"), 349, 120,  0, 1.446),
        (os.path.join(clips_dir, "05_zero_fire_eye_v3_h3.mp4"),     469, 108, 16, 1.446),
        (os.path.join(clips_dir, "06_zero_wings_unfurl_v2.mp4"),    577, 108, 16, 1.446),
        (os.path.join(clips_dir, "07_erii_bridge_slash_h3_2k.mp4"), 685, 114,  0, 0.759),
        (os.path.join(clips_dir, "08_erii_overcast_gaze_omni.mp4"), 799, 114,  0, 1.518),
    ]
    tmp_pass1 = os.path.join(assets_dir, "_v3_pass1.mp4")
    tmp_pass2 = os.path.join(assets_dir, "_v3_pass2.mp4")
    master_wav = os.path.join(assets_dir, "master_v3_38s.wav")
    wm_png = os.path.join(assets_dir, "watermark.png")
    sub_open = os.path.join(assets_dir, "sub_open_world.png")
    sub_close = os.path.join(assets_dir, "sub_close_ruins.png")

    # Pass 1: Kinetic timeline + punches + optical flashes
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.use_sequencer = True
    scene.render.use_compositing = False
    scene.sequence_editor_create()
    seq = scene.sequence_editor
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 1920, 1080, 100
    scene.render.fps = 24
    scene.frame_start, scene.frame_end = 1, TOTAL_FRAMES
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    scene.render.ffmpeg.ffmpeg_preset = "REALTIME"
    scene.render.ffmpeg.gopsize = 6
    scene.render.ffmpeg.audio_codec = "NONE"
    scene.render.filepath = tmp_pass1

    all_hits = [
        (121, 18.0, 0.052, 11),
        (171, 13.0, 0.040,  9),
        (297, 22.0, 0.064, 12),
        (349, 17.0, 0.050, 11),
        (400, 15.0, 0.044, 10),
        (518, 14.0, 0.040, 11),
        (622, 24.0, 0.072, 14),
        (685, 20.0, 0.058, 12),
        (742, 22.0, 0.065, 13),
    ]
    for i, (fpath, f_start, f_dur, f_trim, bscale) in enumerate(shots):
        if not os.path.exists(fpath):
            raise FileNotFoundError(f"Missing clip: {fpath}")
        st = seq.sequences.new_movie(name=f"shot{i+1:02d}", filepath=fpath, channel=2, frame_start=f_start - f_trim)
        st.frame_offset_start = f_trim
        st.frame_final_start = f_start
        st.frame_final_end = f_start + f_dur
        add_kinetic_punch_and_shake(st, bscale, f_start, f_start + f_dur - 1, all_hits)

    flashes = [
        (120, 0.92,  6, (1.00, 0.97, 0.92)),
        (295, 0.72,  7, (0.90, 0.96, 1.00)),
        (348, 0.85,  6, (0.92, 0.97, 1.00)),
        (576, 0.55,  7, (0.96, 0.98, 1.00)),
        (621, 0.96,  9, (0.97, 0.99, 1.00)),
        (684, 0.95,  7, (1.00, 0.95, 0.88)),
        (797, 0.75, 11, (0.98, 0.99, 1.00)),
    ]
    for idx_fl, (f_hit, peak_a, dur_fl, col) in enumerate(flashes):
        fl = seq.sequences.new_effect(name=f"flash_{idx_fl+1}", type="COLOR", channel=3, frame_start=f_hit, frame_end=f_hit + dur_fl)
        fl.color = col
        fl.blend_type = "ALPHA_OVER"
        if peak_a >= 0.95 and dur_fl >= 9:
            key_alpha(fl, [(f_hit, 0.55), (f_hit + 1, 0.96), (f_hit + 2, 0.92), (f_hit + 4, 0.50), (f_hit + dur_fl - 1, 0.0)])
        else:
            key_alpha(fl, [(f_hit, peak_a * 0.65), (f_hit + 1, peak_a), (f_hit + dur_fl - 1, 0.0)])
    bpy.ops.render.render(animation=True)

    # Pass 2a: CPU Compositor overcast grade + restrained FOG_GLOW & anamorphic streaks
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.use_sequencer = False
    sc.render.use_compositing = True
    sc.render.compositor_device = "CPU"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1920, 1080, 100
    sc.render.fps = 24
    sc.frame_start, sc.frame_end = 1, TOTAL_FRAMES
    sc.use_nodes = True
    nt = sc.node_tree
    nt.nodes.clear()

    clip_img = bpy.data.images.load(tmp_pass1)
    clip_img.source = "MOVIE"
    n_mov = nt.nodes.new("CompositorNodeImage")
    n_mov.image = clip_img
    n_mov.frame_duration = TOTAL_FRAMES
    n_mov.frame_start = 1
    n_mov.use_auto_refresh = True

    n_cb = nt.nodes.new("CompositorNodeColorBalance")
    n_cb.correction_method = "LIFT_GAMMA_GAIN"
    n_cb.lift = (0.955, 0.962, 0.976)
    n_cb.gamma = (1.022, 1.026, 1.032)
    n_cb.gain = (1.09, 1.10, 1.12)

    n_hsv = nt.nodes.new("CompositorNodeHueSat")
    n_hsv.inputs["Saturation"].default_value = 0.92

    n_glare = nt.nodes.new("CompositorNodeGlare")
    n_glare.glare_type = "FOG_GLOW"
    n_glare.quality = "HIGH"
    n_glare.threshold = 0.78
    n_glare.size = 7
    n_glare.mix = -0.44

    n_streak = nt.nodes.new("CompositorNodeGlare")
    n_streak.glare_type = "STREAKS"
    n_streak.quality = "MEDIUM"
    n_streak.streaks = 2
    n_streak.angle_offset = 0.0
    n_streak.threshold = 0.92
    n_streak.fade = 0.86
    n_streak.mix = -0.74

    n_comp = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(n_mov.outputs["Image"], n_cb.inputs["Image"])
    nt.links.new(n_cb.outputs["Image"], n_hsv.inputs["Image"])
    nt.links.new(n_hsv.outputs["Image"], n_glare.inputs["Image"])
    nt.links.new(n_glare.outputs["Image"], n_streak.inputs["Image"])
    nt.links.new(n_streak.outputs["Image"], n_comp.inputs["Image"])

    sc.render.image_settings.file_format = "FFMPEG"
    sc.render.ffmpeg.format = "MPEG4"
    sc.render.ffmpeg.codec = "H264"
    sc.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    sc.render.ffmpeg.ffmpeg_preset = "REALTIME"
    sc.render.ffmpeg.gopsize = 12
    sc.render.ffmpeg.audio_codec = "NONE"
    sc.render.filepath = tmp_pass2
    bpy.ops.render.render(animation=True)

    # Pass 2b: Crisp un-bloomed overlays + stereo audio mux
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.use_sequencer = True
    scene.render.use_compositing = False
    scene.sequence_editor_create()
    seq = scene.sequence_editor
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 1920, 1080, 100
    scene.render.fps = 24
    scene.frame_start, scene.frame_end = 1, TOTAL_FRAMES
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    scene.render.ffmpeg.gopsize = 12
    scene.render.ffmpeg.audio_codec = "AAC"
    scene.render.ffmpeg.audio_bitrate = 256
    scene.render.ffmpeg.audio_mixrate = 44100
    scene.render.ffmpeg.audio_channels = "STEREO"
    scene.render.filepath = out_mp4

    seq.sequences.new_movie(name="graded", filepath=tmp_pass2, channel=2, frame_start=1)
    if os.path.exists(wm_png):
        wm = seq.sequences.new_image(name="wm", filepath=wm_png, channel=4, frame_start=1)
        wm.frame_final_end = TOTAL_FRAMES
        wm.blend_type = "ALPHA_OVER"
        key_alpha(wm, [(1, 0.0), (14, 0.78), (TOTAL_FRAMES - 24, 0.78), (TOTAL_FRAMES, 0.0)])
    if os.path.exists(sub_open):
        sub1 = seq.sequences.new_image(name="sub_open", filepath=sub_open, channel=5, frame_start=18)
        sub1.frame_final_end = 108
        sub1.blend_type = "ALPHA_OVER"
        key_alpha(sub1, [(18, 0.0), (32, 0.92), (94, 0.92), (108, 0.0)])
    if os.path.exists(sub_close):
        sub2 = seq.sequences.new_image(name="sub_close", filepath=sub_close, channel=5, frame_start=816)
        sub2.frame_final_end = 900
        sub2.blend_type = "ALPHA_OVER"
        key_alpha(sub2, [(816, 0.0), (832, 0.94), (884, 0.94), (900, 0.0)])

    b_in = seq.sequences.new_effect(name="fade_in", type="COLOR", channel=6, frame_start=1, frame_end=13)
    b_in.color = (0.0, 0.0, 0.0)
    b_in.blend_type = "ALPHA_OVER"
    key_alpha(b_in, [(1, 1.0), (12, 0.0)])

    b_out = seq.sequences.new_effect(name="fade_out", type="COLOR", channel=6, frame_start=888, frame_end=TOTAL_FRAMES + 1)
    b_out.color = (0.0, 0.0, 0.0)
    b_out.blend_type = "ALPHA_OVER"
    key_alpha(b_out, [(888, 0.0), (TOTAL_FRAMES, 1.0)])

    if os.path.exists(master_wav):
        snd = seq.sequences.new_sound(name="master_audio_v3", filepath=master_wav, channel=1, frame_start=1)
        snd.volume = 1.0

    bpy.ops.render.render(animation=True)
    for tmpf in (tmp_pass1, tmp_pass2):
        if os.path.exists(tmpf):
            os.remove(tmpf)
    print(f"[assemble-v3] Complete -> {out_mp4} ({os.path.getsize(out_mp4)/(1024*1024):.2f} MB)")


if __name__ == "__main__":
    args = parse_args()
    run_pipeline(args.clips_dir, args.assets_dir, args.out)
