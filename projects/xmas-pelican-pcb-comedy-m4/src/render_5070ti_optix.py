#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M4-DIRECTOR-06 · 远端 RTX 5070 Ti OptiX 渲染脚本（关键帧验收 / 全片 900 帧 + 近无损 MP4）
=====================================================================================

用法（远端 Windows `E:\\xmas_pelican_m4\\`）::

    blender -b E:\\xmas_pelican_m4\\xmas_pelican_m4.blend \
        --python E:\\xmas_pelican_m4\\src\\render_5070ti_optix.py -- \
        --mode keyframes --outdir E:\\xmas_pelican_m4\\keyframes --samples 48

    blender -b E:\\xmas_pelican_m4\\xmas_pelican_m4.blend \
        --python E:\\xmas_pelican_m4\\src\\render_5070ti_optix.py -- \
        --mode full --start 1 --end 900 --outdir E:\\xmas_pelican_m4\\frames --samples 48

特性
----
* 强制 CYCLES + OPTIX（不可用时回退 CUDA → CPU 并明确打印）+ OPENIMAGEDENOISE
  （RGB_ALBEDO_NORMAL / ACCURATE / denoising_use_gpu=True）+ BURLEY SSS
  + use_persistent_data=True
* 原子写帧：`.tmp_XXXX.png` → `frame_XXXX.png`（断电 / 中断不产生半截坏帧）
* 断点续渲：已存在且 > 50KB 的帧直接跳过（`--force` 可强制重渲）
* `--mode keyframes`：只渲 6 张验收关键帧（90, 260, 370, 540, 740, 860）并生成 3×2 拼图
* `--mode full`：渲完区间后用 Blender VSE（view_transform='Standard'，
  PERC_LOSSLESS H.264 30fps）封装近无损 MP4 并写出 DONE.json（便于跨网拉回本机
  与 48kHz WAV 混音）
"""
import argparse
import json
import os
import platform
import shutil
import sys
import time

import bpy

QA_KEYFRAMES = [90, 260, 370, 540, 740, 860]
MIN_FRAME_BYTES = 50 * 1024


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    p = argparse.ArgumentParser(prog="render_5070ti_optix.py")
    p.add_argument("--blend", default="", help="要渲染的 .blend（缺省用当前已打开文件）")
    p.add_argument("--mode", choices=("keyframes", "full"), default="keyframes")
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--end", type=int, default=900)
    p.add_argument("--outdir", required=True)
    p.add_argument("--samples", type=int, default=48)
    p.add_argument("--frames", default="", help="自定义帧列表，逗号分隔（覆盖 mode 默认）")
    p.add_argument("--exposure", type=float, default=None, help="覆盖 view_settings.exposure")
    p.add_argument("--mp4", default="", help="full 模式输出 MP4 路径（缺省 <outdir>/xmas_pelican_comedy_30s_m4.mp4）")
    p.add_argument("--no-video", action="store_true", help="full 模式只渲帧，不封装 MP4")
    p.add_argument("--force", action="store_true", help="忽略断点续渲，强制重渲")
    p.add_argument("--min-size", type=int, default=MIN_FRAME_BYTES)
    p.add_argument("--device", default="AUTO", choices=("AUTO", "OPTIX", "CUDA", "CPU"))
    return p.parse_args(argv)


# --------------------------------------------------------------------------- #
# 渲染设备 / 降噪强制
# --------------------------------------------------------------------------- #
def _refresh_devices(prefs):
    try:
        prefs.refresh_devices()
        return
    except Exception:
        pass
    try:
        prefs.get_devices()
    except Exception:
        pass


def _force_cycles_optix(scene, samples, want="AUTO"):
    scene.render.engine = 'CYCLES'
    c = scene.cycles
    c.samples = int(samples)
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.02
    c.use_denoising = True
    for attr, val in (("denoiser", 'OPENIMAGEDENOISE'),
                      ("denoising_input_passes", 'RGB_ALBEDO_NORMAL'),
                      ("denoising_prefilter", 'ACCURATE'),
                      ("denoising_use_gpu", True)):
        try:
            setattr(c, attr, val)
        except Exception as exc:
            print("[M4-RENDER][WARN] cycles.%s = %s 失败：%s" % (attr, val, exc))

    # BURLEY SSS（4.x 已迁移到 Principled 节点属性）
    try:
        c.subsurface_method = 'BURLEY'
    except Exception:
        pass
    n_sss = 0
    for m in bpy.data.materials:
        nt = getattr(m, "node_tree", None)
        if nt is None:
            continue
        for node in nt.nodes:
            if node.type == 'BSDF_PRINCIPLED':
                try:
                    node.subsurface_method = 'BURLEY'
                    n_sss += 1
                except Exception:
                    pass

    scene.render.use_persistent_data = True

    order = ("OPTIX", "CUDA") if want == "AUTO" else (want,)
    used = "CPU"
    if "CPU" not in order:
        try:
            prefs = bpy.context.preferences.addons['cycles'].preferences
        except Exception as exc:
            prefs = None
            print("[M4-RENDER][WARN] 取不到 Cycles 偏好设置：%s" % exc)
        if prefs is not None:
            for dt in order:
                try:
                    prefs.compute_device_type = dt
                    _refresh_devices(prefs)
                    devs = [d for d in prefs.devices if d.type == dt]
                    if not devs:
                        continue
                    for d in prefs.devices:
                        d.use = (d.type == dt)
                    c.device = 'GPU'
                    used = dt
                    print("[M4-RENDER] GPU 后端 = %s，设备：%s"
                          % (dt, ", ".join("%s(%s)" % (d.name, d.type) for d in devs)))
                    break
                except Exception as exc:
                    print("[M4-RENDER][WARN] 尝试 %s 失败：%s" % (dt, exc))
    if used == "CPU":
        c.device = 'CPU'
        print("[M4-RENDER][WARN] 未找到 GPU 后端，回退 CPU 渲染（会很慢）")
    print("[M4-RENDER] CYCLES/%s samples=%d  OIDN(RGB_ALBEDO_NORMAL, ACCURATE, gpu)  "
          "BURLEY SSS 节点=%d  persistent_data=ON" % (used, c.samples, n_sss))
    return used


# --------------------------------------------------------------------------- #
# 原子写帧 + 断点续渲
# --------------------------------------------------------------------------- #
def _frame_path(outdir, f):
    return os.path.join(outdir, "frame_%04d.png" % f)


def _render_frame(scene, f, outdir, min_size, force):
    final = _frame_path(outdir, f)
    if (not force and os.path.exists(final)
            and os.path.getsize(final) > min_size):
        return "skip"
    tmp = os.path.join(outdir, ".tmp_%04d.png" % f)
    if os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
    scene.frame_set(f)
    scene.render.filepath = tmp
    bpy.ops.render.render(write_still=True)
    if not os.path.exists(tmp):
        raise RuntimeError("帧 %d 渲染未产出文件：%s" % (f, tmp))
    os.replace(tmp, final)
    return "render"


# --------------------------------------------------------------------------- #
# 3x2 关键帧拼图（纯 bpy + numpy，不依赖 PIL）
# --------------------------------------------------------------------------- #
def _load_pixels(path):
    import numpy as np
    im = bpy.data.images.load(path)
    try:
        w, h = im.size
        buf = np.empty(w * h * 4, dtype=np.float32)
        im.pixels.foreach_get(buf)
        return buf.reshape(h, w, 4)
    finally:
        bpy.data.images.remove(im)


def _downsample(arr, f):
    import numpy as np
    if f <= 1:
        return arr
    h, w = arr.shape[:2]
    h2, w2 = h // f, w // f
    a = arr[:h2 * f, :w2 * f].reshape(h2, f, w2, f, arr.shape[2])
    return a.mean(axis=(1, 3)).astype(np.float32)


def _make_sheet(frame_paths, out_path, cols=3, scale=None):
    import numpy as np
    imgs = [_load_pixels(p) for p in frame_paths]
    h, w = imgs[0].shape[:2]
    if scale is None:
        scale = max(1, w // 960)
    small = [_downsample(a, scale) for a in imgs]
    sh, sw = small[0].shape[:2]
    rows = []
    for i in range(0, len(small), cols):
        row = small[i:i + cols]
        while len(row) < cols:
            row.append(np.zeros_like(small[0]))
        rows.append(np.concatenate(row, axis=1))
    # Blender 像素行 0 在底部：最后一行关键帧放底部
    sheet = np.concatenate(list(reversed(rows)), axis=0)
    out = bpy.data.images.new("M4_KeyframeSheet", sheet.shape[1], sheet.shape[0],
                              alpha=False)
    out.pixels.foreach_set(sheet.ravel())
    out.filepath_raw = out_path
    out.file_format = 'PNG'
    out.save()
    bpy.data.images.remove(out)
    print("[M4-RENDER] 3x2 关键帧拼图 → %s (%dx%d)" % (out_path, sheet.shape[1], sheet.shape[0]))
    return out_path


# --------------------------------------------------------------------------- #
# VSE 近无损 MP4 封装
# --------------------------------------------------------------------------- #
def _encode_mp4(scene, frame_dir, start, end, out_mp4):
    files = [_frame_path(frame_dir, f) for f in range(start, end + 1)]
    missing = [p for p in files if not os.path.exists(p)]
    if missing:
        raise RuntimeError("缺帧 %d 张，无法封装 MP4（首缺：%s）" % (len(missing), missing[0]))

    scene.frame_start = start
    scene.frame_end = end
    se = scene.sequence_editor_create()
    strips = getattr(se, "strips", None)
    if strips is None:
        strips = se.sequences
    for s in list(strips):
        strips.remove(s)
    strip = strips.new_image(name="M4_Film", filepath=files[0], channel=1,
                             frame_start=start)
    for p in files[1:]:
        strip.elements.append(os.path.basename(p))

    r = scene.render
    r.resolution_percentage = 100
    r.fps = 30
    r.fps_base = 1.0
    r.use_sequencer = True
    r.use_compositing = False
    scene.view_settings.view_transform = 'Standard'
    try:
        scene.view_settings.look = 'None'
    except Exception:
        pass
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    r.image_settings.file_format = 'FFMPEG'
    r.image_settings.color_mode = 'RGB'
    r.ffmpeg.format = 'MPEG4'
    r.ffmpeg.codec = 'H264'
    r.ffmpeg.constant_rate_factor = 'PERC_LOSSLESS'
    r.ffmpeg.ffmpeg_preset = 'GOOD'
    r.ffmpeg.gopsize = 15
    r.ffmpeg.audio_codec = 'NONE'
    r.use_file_extension = True
    r.filepath = out_mp4

    t0 = time.time()
    bpy.ops.render.render(animation=True)
    print("[M4-RENDER] VSE 封装 MP4 完成 %.1fs → %s" % (time.time() - t0, out_mp4))

    if not os.path.exists(out_mp4):
        d = os.path.dirname(out_mp4) or "."
        cands = sorted((os.path.join(d, n) for n in os.listdir(d)
                        if n.lower().endswith(".mp4")),
                       key=lambda p: os.path.getmtime(p))
        if cands:
            shutil.move(cands[-1], out_mp4)
            print("[M4-RENDER] 实际输出已重命名 → %s" % out_mp4)
        else:
            raise RuntimeError("MP4 封装后未找到输出文件")
    return out_mp4


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main():
    args = _parse_args()
    if args.blend:
        want = os.path.abspath(args.blend)
        cur = bpy.data.filepath
        if not cur or os.path.abspath(cur) != want:
            if not os.path.exists(want):
                raise RuntimeError("--blend 指定的文件不存在：%s" % want)
            bpy.ops.wm.open_mainfile(filepath=want)
            print("[M4-RENDER] 已打开 %s" % want)

    scene = bpy.context.scene
    outdir = os.path.abspath(args.outdir)
    os.makedirs(outdir, exist_ok=True)

    if args.exposure is not None:
        scene.view_settings.exposure = float(args.exposure)
        print("[M4-RENDER] 覆盖 exposure = %.3f" % scene.view_settings.exposure)

    backend = _force_cycles_optix(scene, args.samples, args.device)
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.use_file_extension = True

    if args.frames:
        frames = [int(x) for x in args.frames.replace(" ", "").split(",") if x]
    elif args.mode == "keyframes":
        frames = list(QA_KEYFRAMES)
    else:
        frames = list(range(args.start, args.end + 1))

    t_all = time.time()
    done, skipped = [], []
    for i, f in enumerate(frames):
        t0 = time.time()
        res = _render_frame(scene, f, outdir, args.min_size, args.force)
        (done if res == "render" else skipped).append(f)
        print("[M4-RENDER] (%d/%d) f%-4d %s  %.1fs"
              % (i + 1, len(frames), f, "RENDER" if res == "render" else "SKIP",
                 time.time() - t0))
        sys.stdout.flush()

    sheet = ""
    if args.mode == "keyframes":
        paths = [_frame_path(outdir, f) for f in frames]
        paths = [p for p in paths if os.path.exists(p)]
        if paths:
            sheet = _make_sheet(paths, os.path.join(outdir, "keyframes_sheet_3x2.png"))

    mp4 = ""
    if args.mode == "full" and not args.no_video:
        mp4 = args.mp4 or os.path.join(outdir, "xmas_pelican_comedy_30s_m4.mp4")
        mp4 = _encode_mp4(scene, outdir, args.start, args.end, os.path.abspath(mp4))

    info = {
        "mode": args.mode,
        "blend": bpy.data.filepath,
        "outdir": outdir,
        "frames_requested": frames,
        "frames_rendered": done,
        "frames_skipped": skipped,
        "samples": args.samples,
        "backend": backend,
        "device": scene.cycles.device,
        "denoiser": getattr(scene.cycles, "denoiser", ""),
        "sheet": sheet,
        "mp4": mp4,
        "host": platform.node(),
        "platform": platform.platform(),
        "elapsed_sec": round(time.time() - t_all, 2),
        "status": "DONE",
    }
    done_path = os.path.join(outdir, "DONE.json")
    with open(done_path, "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=2)
    print("[M4-RENDER] DONE.json → %s" % done_path)
    print("[M4-RENDER] 全部完成：渲染 %d 帧 / 跳过 %d 帧 / 用时 %.1fs"
          % (len(done), len(skipped), time.time() - t_all))
    return info


if __name__ == "__main__":
    main()
