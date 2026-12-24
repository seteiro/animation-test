# -*- coding: utf-8 -*-
"""
render_colab_optix.py — Colab NVIDIA GPU (H100 / A100 / L4 / T4) 无交互一键渲染脚本
====================================================================================
由 src/render_film.py --mode render-script 生成 (针对 Blender 4.3.2 Linux x86_64)。

Colab 单元格示例:
    !wget -q https://download.blender.org/release/Blender4.3/blender-4.3.2-linux-x64.tar.xz
    !tar -xf blender-4.3.2-linux-x64.tar.xz
    !./blender-4.3.2-linux-x64/blender -b red_octopus_christmas_short.blend \
        -P render_colab_optix.py -- --start 1 --end 720 --outdir /content/drive/MyDrive/frames

特性:
    * 自动探测 OPTIX (优先) -> CUDA, 开启全部 GPU 设备并禁用 CPU (不拖慢)
    * 1920x1080 / 24fps / samples=64 / adaptive_min_samples=24 / threshold=0.01 /
      max_bounces=8 / OIDN 降噪 / AgX - Medium High Contrast
    * 断点续渲: frame_XXXX.png 已存在且 > 50KB 自动跳过 (先渲临时文件再原子改名,
      中断也不会留下半张坏帧)
    * 每渲完 1 帧立刻 print(..., flush=True) 打印帧号 / 耗时 / 预计剩余时间 (Colab 日志不缓冲)
    * 逐帧按 timeline_markers 自动切镜 (与 build_film.py 的 6 机位剪辑一致)
"""
import os
import sys
import time
import argparse

import bpy

MIN_FRAME_BYTES = 50 * 1024          # 断点续渲阈值: > 50KB 才算有效帧


def log(msg):
    print("[colab] %s" % msg, flush=True)
    try:
        sys.stdout.flush()
    except Exception:
        pass


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(prog="render_colab_optix.py")
    p.add_argument("--start", type=int, default=None, help="起始帧 (默认 scene.frame_start)")
    p.add_argument("--end", type=int, default=None, help="结束帧 (默认 scene.frame_end)")
    p.add_argument("--step", type=int, default=1, help="帧步长")
    p.add_argument("--outdir", default=os.environ.get("COLAB_OUTDIR", "/content/frames"))
    p.add_argument("--samples", type=int, default=64)
    p.add_argument("--threads", type=int, default=0, help="CPU 线程数 (0=自动; 仅 CPU 回退时有用)")
    p.add_argument("--no-resume", action="store_true", help="忽略已存在帧, 全部重渲")
    p.add_argument("--allow-cpu", action="store_true", help="探测不到 GPU 时允许 CPU 渲染")
    return p.parse_args(argv)


# ----------------------------------------------------------------------------
#  GPU 探测: OPTIX 优先 -> CUDA, 开启全部 GPU 设备, 禁用 CPU
# ----------------------------------------------------------------------------
def setup_gpu(scene, allow_cpu=False):
    c = scene.cycles
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
    except Exception as exc:
        raise SystemExit("[colab] 无法读取 Cycles 偏好设置: %s" % exc)

    chosen, gpus = None, []
    for dev_type in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = dev_type
        except Exception as exc:
            log("compute_device_type=%s 不可用: %s" % (dev_type, exc))
            continue
        for refresh in ("refresh_devices", "get_devices"):
            fn = getattr(prefs, refresh, None)
            if fn is None:
                continue
            try:
                fn()
                break
            except Exception:
                continue
        devs = [d for d in prefs.devices if d.type == dev_type]
        if devs:
            chosen, gpus = dev_type, devs
            break

    if not chosen:
        msg = "未探测到 OPTIX / CUDA GPU 设备 (Colab 请确认已开启 GPU 运行时: 运行时 -> 更改运行时类型 -> GPU)"
        if not allow_cpu:
            raise SystemExit("[colab] " + msg + "; 如确实要用 CPU 请加 --allow-cpu")
        log("!! " + msg + " -> 回退 CPU 渲染")
        c.device = "CPU"
        return "CPU"

    for d in prefs.devices:
        d.use = (d.type == chosen)          # 开启全部同类型 GPU, 关闭 CPU / 其它后端
    c.device = "GPU"
    log("GPU 后端=%s  设备数=%d" % (chosen, len(gpus)))
    for d in prefs.devices:
        log("  device: name=%s type=%s use=%s" % (d.name, d.type, d.use))
    return chosen


def setup_render(scene, samples, threads=0):
    r = scene.render
    r.engine = "CYCLES"
    r.resolution_x = 1920
    r.resolution_y = 1080
    r.resolution_percentage = 100
    r.fps = 24
    r.fps_base = 1.0
    r.film_transparent = False
    r.use_persistent_data = True
    r.use_motion_blur = False
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.image_settings.compression = 15
    if threads and threads > 0:
        r.threads_mode = "FIXED"
        r.threads = threads

    c = scene.cycles
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.01
    c.adaptive_min_samples = 24
    c.max_bounces = 8
    c.use_denoising = True
    try:
        c.denoiser = "OPENIMAGEDENOISE"
        c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception as exc:
        log("降噪配置回退: %s" % exc)

    vs = scene.view_settings
    for vt in ("AgX", "Filmic", "Standard"):
        try:
            vs.view_transform = vt
            break
        except Exception:
            continue
    for look in ("AgX - Medium High Contrast", "AgX - Base Contrast", "Medium High Contrast", "None"):
        try:
            vs.look = look
            break
        except Exception:
            continue
    log("渲染配置: 1920x1080 24fps samples=%d adaptive_min=24 threshold=0.01 bounces=8 "
        "denoise=%s view=%s look=%s"
        % (samples, c.denoiser, vs.view_transform, vs.look))


def camera_for_frame(scene, f):
    cam, best = None, -(10 ** 9)
    for m in scene.timeline_markers:
        if m.camera is not None and m.frame <= f and m.frame >= best:
            best, cam = m.frame, m.camera
    return cam or scene.camera


def fmt_eta(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return "%02d:%02d:%02d" % (h, m, s)


def frame_ok(path):
    try:
        return os.path.exists(path) and os.path.getsize(path) > MIN_FRAME_BYTES
    except OSError:
        return False


def main():
    args = parse_args()
    scene = bpy.context.scene
    start = args.start if args.start is not None else scene.frame_start
    end = args.end if args.end is not None else scene.frame_end
    step = max(1, args.step)
    outdir = os.path.abspath(args.outdir)
    os.makedirs(outdir, exist_ok=True)

    backend = setup_gpu(scene, allow_cpu=args.allow_cpu)
    setup_render(scene, args.samples, args.threads)

    frames = list(range(start, end + 1, step))
    if args.no_resume:
        pending = list(frames)
    else:
        pending = [f for f in frames if not frame_ok(os.path.join(outdir, "frame_%04d.png" % f))]
    skipped = len(frames) - len(pending)
    log("帧范围 f%d..f%d (step=%d) 共 %d 帧 | 已存在跳过 %d 帧 | 待渲 %d 帧 | outdir=%s"
        % (start, end, step, len(frames), skipped, len(pending), outdir))
    log("backend=%s device=%s" % (backend, scene.cycles.device))

    t_all = time.time()
    sum_dt = 0.0
    failed = []
    for i, f in enumerate(pending):
        path = os.path.join(outdir, "frame_%04d.png" % f)
        tmp = os.path.join(outdir, ".tmp_frame_%04d.png" % f)
        t0 = time.time()
        try:
            scene.frame_set(f)
            cam = camera_for_frame(scene, f)
            if cam is not None:
                scene.camera = cam
            scene.render.filepath = tmp
            bpy.ops.render.render(write_still=True)
            if os.path.exists(tmp):
                os.replace(tmp, path)        # 原子改名: 中断也不会留下半张坏帧
        except Exception as exc:
            failed.append(f)
            log("!! f%04d 渲染失败: %s: %s" % (f, type(exc).__name__, exc))
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            continue
        dt = time.time() - t0
        sum_dt += dt
        done = i + 1
        avg = sum_dt / max(1, done)
        eta = avg * (len(pending) - done)
        log("f%04d 完成  耗时 %.1fs  进度 %d/%d  已用 %s  预计剩余 %s"
            % (f, dt, done, len(pending), fmt_eta(time.time() - t_all), fmt_eta(eta)))

    total = time.time() - t_all
    missing = [f for f in frames if not frame_ok(os.path.join(outdir, "frame_%04d.png" % f))]
    log("全部结束: 渲染 %d 帧, 失败 %d 帧, 缺帧 %d 帧, 总耗时 %s"
        % (len(pending) - len(failed), len(failed), len(missing), fmt_eta(total)))
    if missing:
        log("缺帧: %s" % ", ".join("f%04d" % f for f in missing[:40]))
        log("断点续渲: 重新执行本脚本 (同样的 --start/--end/--outdir) 即可补渲缺帧")
    else:
        log("720 帧全部就绪 -> 可用 ffmpeg 合并音轨输出成片")


if __name__ == "__main__":
    main()
