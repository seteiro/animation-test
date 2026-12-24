# -*- coding: utf-8 -*-
"""
render_film.py — 《麦芽糖的圣诞礼物工坊》渲染管线
================================================================================
三种模式 (全部默认纯 CPU; 正式 GPU 渲染只生成脚本, 绝不自动执行):

  1) --mode preview-cpu    强制 CPU, 480x270, 12 samples, OIDN
                           渲染 8 张关键故事板帧 (f42, f124, f214, f276, f298, f390, f574, f700)
                           并拼成带帧号 + 镜头标题的 4x2 联系表 output/storyboard_sheet.png
                           (--out-prefix red_octopus -> output/preview_red_octopus/ +
                            output/storyboard_sheet_red_octopus.png, 两版互不覆盖)

  2) --mode animatic-cpu   强制 CPU, 640x360, 4 samples, 支持 --step / --start / --end
                           低采动态预览 + 合成音轨 output/maiyatang_christmas_30s.wav

  3) --mode render-script  只生成脚本, 不执行任何 GPU 渲染:
                             output/render_gpu_setup.py
                             output/render_remote_optix.ps1
                             output/render_final_win5070ti_optix.sh   (ssh win-5070ti, RTX 5070 Ti OptiX)
                             output/render_final_local_metal.sh       (本机 Metal 备用)
                             output/render_colab_optix.py             (Colab NVIDIA H100/A100/L4/T4,
                                                                       Blender 4.3.2, OPTIX>CUDA 自动探测,
                                                                       --start/--end/--outdir + 断点续渲)
                           正式 1080p / 24fps / 720 帧, 断点续渲, 音画合并输出到
                           /Users/seteiro/Desktop/还没发x的测试/maiyatang-christmas-m4-麦芽糖的圣诞礼物工坊.mp4

用法:
    /Applications/Blender.app/Contents/MacOS/Blender -b maiyatang_christmas_short.blend \
        -P src/render_film.py -- --mode preview-cpu

    /Applications/Blender.app/Contents/MacOS/Blender -b red_octopus_christmas_short.blend \
        -P src/render_film.py -- --mode preview-cpu --blend red_octopus_christmas_short.blend \
        --out-prefix red_octopus
"""
import os
import sys
import stat
import json
import shutil
import argparse
import subprocess
import tempfile

import bpy

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC = _HERE
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import film_spec as FS  # noqa: E402

DEFAULT_BLEND = os.path.join(_ROOT, "maiyatang_christmas_short.blend")
RED_OCTOPUS_BLEND = os.path.join(_ROOT, "red_octopus_christmas_short.blend")
DEFAULT_OUT = os.path.join(_ROOT, "output")
DEFAULT_WAV = os.path.join(DEFAULT_OUT, "maiyatang_christmas_30s.wav")
FINAL_MP4 = "/Users/seteiro/Desktop/还没发x的测试/maiyatang-christmas-m4-麦芽糖的圣诞礼物工坊.mp4"

# 8 帧导演审片故事板 (4x2 联系表)
PREVIEW_FRAMES = [42, 124, 214, 276, 298, 390, 574, 700]
PREVIEW_RES = (480, 270)
PREVIEW_SAMPLES = 12
ANIMATIC_RES = (640, 360)
ANIMATIC_SAMPLES = 4

SYS_PY = "/usr/bin/python3"

_DIGITS = {
    "0": ["111", "101", "101", "101", "111"],
    "1": ["010", "110", "010", "010", "111"],
    "2": ["111", "001", "111", "100", "111"],
    "3": ["111", "001", "111", "001", "111"],
    "4": ["101", "101", "111", "001", "001"],
    "5": ["111", "100", "111", "001", "111"],
    "6": ["111", "100", "111", "101", "111"],
    "7": ["111", "001", "001", "001", "001"],
    "8": ["111", "101", "111", "101", "111"],
    "9": ["111", "101", "111", "001", "111"],
    "f": ["011", "100", "110", "100", "100"],
    " ": ["000", "000", "000", "000", "000"],
}


def log(msg):
    print("[render_film] %s" % msg)


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    p = argparse.ArgumentParser(prog="render_film.py", description="《麦芽糖的圣诞礼物工坊》渲染管线")
    p.add_argument("--mode", required=True, choices=("preview-cpu", "animatic-cpu", "render-script"))
    p.add_argument("--blend", default=DEFAULT_BLEND,
                   help="工程 .blend (也可直接 `blender -b xxx.blend -P src/render_film.py -- ...`)")
    p.add_argument("--out-prefix", default="",
                   help="输出前缀 (例: red_octopus) -> output/preview_<prefix>/ + "
                        "output/storyboard_sheet_<prefix>.png, 两版互不覆盖")
    p.add_argument("--out-dir", default=DEFAULT_OUT)
    p.add_argument("--wav", default=DEFAULT_WAV)
    p.add_argument("--frames", default=",".join(str(f) for f in PREVIEW_FRAMES),
                   help="preview-cpu 关键帧列表, 逗号分隔")
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--end", type=int, default=FS.TOTAL_FRAMES)
    p.add_argument("--step", type=int, default=1)
    p.add_argument("--samples", type=int, default=0, help="覆盖默认采样数")
    p.add_argument("--threads", type=int, default=0, help="CPU 线程数, 0=自动")
    p.add_argument("--no-audio", action="store_true")
    p.add_argument("--no-resume", action="store_true", help="animatic 忽略已存在帧, 全部重渲")
    p.add_argument("--mp4", default="", help="输出 mp4 路径 (默认 output/<mode>.mp4)")
    p.add_argument("--final-mp4", default=FINAL_MP4, help="正式成片输出路径 (render-script 用)")
    return p.parse_args(argv)


# ----------------------------------------------------------------------------
#  公共
# ----------------------------------------------------------------------------
def ensure_blend(args):
    if bpy.data.filepath:
        return bpy.context.scene
    if (os.path.abspath(args.blend) == os.path.abspath(DEFAULT_BLEND)
            and not os.path.exists(args.blend) and os.path.exists(RED_OCTOPUS_BLEND)):
        args.blend = RED_OCTOPUS_BLEND          # 默认工程缺失时自动回退到红章鱼版
    if not os.path.exists(args.blend):
        raise SystemExit("[render_film] 找不到工程: %s\n  请先运行 src/build_film.py, "
                         "或用 `blender -b <xxx>.blend -P src/render_film.py -- ...`"
                         % args.blend)
    log("打开工程: %s" % args.blend)
    bpy.ops.wm.open_mainfile(filepath=args.blend)
    return bpy.context.scene


def resolve_prefix(args):
    """输出前缀: 显式 --out-prefix 优先; 否则红章鱼工程自动加 red_octopus 前缀 (互不覆盖)。"""
    pre = (args.out_prefix or "").strip().strip("_")
    if pre:
        return pre
    blend = bpy.data.filepath or args.blend or ""
    if "red_octopus" in os.path.basename(blend).lower():
        return "red_octopus"
    return ""


def shot_title_for_frame(scene, f):
    """返回该帧所属镜头的 marker 名 (与 timeline_markers 自动切镜一致)。"""
    best, name = -10 ** 9, "?"
    for m in scene.timeline_markers:
        if m.frame <= f and m.frame >= best:
            best, name = m.frame, m.name
    return name


def camera_for_frame(scene, f):
    cam, best = None, -10 ** 9
    for m in scene.timeline_markers:
        if m.camera is not None and m.frame <= f and m.frame >= best:
            best, cam = m.frame, m.camera
    return cam or scene.camera


def configure_cpu(scene, res, samples, threads=0, fast=False):
    """纯 CPU 渲染配置 (绝不触碰 GPU)。"""
    r = scene.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y = res
    r.resolution_percentage = 100
    r.fps = FS.FPS
    r.fps_base = 1.0
    r.film_transparent = False
    r.use_persistent_data = True
    r.use_motion_blur = False
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    if threads and threads > 0:
        r.threads_mode = "FIXED"
        r.threads = threads
    c = scene.cycles
    c.device = "CPU"
    c.samples = samples
    if fast:
        c.use_adaptive_sampling = False
        c.max_bounces = 3
        c.diffuse_bounces = 2
        c.glossy_bounces = 2
        c.transmission_bounces = 3
        c.transparent_max_bounces = 4
        c.volume_bounces = 0
        c.use_denoising = True
        try:
            c.denoiser = "OPENIMAGEDENOISE"
            c.denoising_prefilter = "FAST"
        except Exception:
            pass
    else:
        c.use_adaptive_sampling = True
        c.adaptive_threshold = 0.05
        c.adaptive_min_samples = max(4, samples // 2)
        c.max_bounces = 4
        c.use_denoising = True
        try:
            c.denoiser = "OPENIMAGEDENOISE"
            c.denoising_prefilter = "ACCURATE"
        except Exception:
            pass
    try:                                     # 双重保险: 后台绝不误用 Metal
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "NONE"
    except Exception:
        pass
    log("CPU 配置: %dx%d samples=%d threads=%s denoise=%s device=%s"
        % (res[0], res[1], samples, threads or "auto", c.use_denoising, c.device))


# ----------------------------------------------------------------------------
#  模式 1: preview-cpu -> 4x2 导演审片联系表
# ----------------------------------------------------------------------------
SHEET_TOOL = r'''# -*- coding: utf-8 -*-
"""由 src/render_film.py 生成: 用 PIL 拼带帧号 + 镜头标题的 4x2 联系表。"""
import json
import sys
from PIL import Image, ImageDraw, ImageFont

spec = json.load(open(sys.argv[1], "r", encoding="utf-8"))
items = spec["items"]
cols = spec.get("cols", 4)
out_path = spec["out"]
title = spec.get("title", "")

tiles = [Image.open(it["path"]).convert("RGB") for it in items]
tw, th = tiles[0].size
rows = (len(tiles) + cols - 1) // cols
PAD = 6
HEAD = 26
sheet_w = cols * tw + (cols + 1) * PAD
sheet_h = rows * (th + HEAD) + (rows + 1) * PAD + (30 if title else 0)
sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 16, 22))
d = ImageDraw.Draw(sheet)


def load_font(size, cjk=False):
    cands = []
    if cjk:
        cands += ["/System/Library/Fonts/PingFang.ttc",
                  "/System/Library/Fonts/STHeiti Medium.ttc",
                  "/System/Library/Fonts/Hiragino Sans GB.ttc",
                  "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"]
    cands += ["/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf",
              "/System/Library/Fonts/Helvetica.ttc"]
    for p in cands:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()


f_big = load_font(15)
f_small = load_font(12)
f_title = load_font(18, cjk=True)

y_off = 0
if title:
    d.text((PAD, 6), title, font=f_title, fill=(255, 214, 120))
    y_off = 30

for i, (tile, it) in enumerate(zip(tiles, items)):
    r = i // cols
    c = i % cols
    x0 = PAD + c * (tw + PAD)
    y0 = y_off + PAD + r * (th + HEAD + PAD)
    d.rectangle([x0, y0, x0 + tw - 1, y0 + HEAD - 1], fill=(26, 30, 40))
    d.text((x0 + 6, y0 + 4), it["label"], font=f_big, fill=(255, 214, 120))
    d.text((x0 + 78, y0 + 7), it["shot"], font=f_small, fill=(190, 205, 235))
    sheet.paste(tile, (x0, y0 + HEAD))
    d.rectangle([x0, y0 + HEAD, x0 + tw - 1, y0 + HEAD + th - 1], outline=(60, 66, 84))

sheet.save(out_path)
print("[sheet] %s (%dx%d, %d tiles)" % (out_path, sheet_w, sheet_h, len(tiles)))
'''


def _stamp_text(buf, x, y, text, scale=3, color=(1.0, 0.86, 0.35, 1.0)):
    """numpy 兜底: 在 RGBA 缓冲 (行序自下而上) 上画 3x5 点阵文字。"""
    h, w, _ = buf.shape
    cx = x
    for ch in text:
        glyph = _DIGITS.get(ch, _DIGITS[" "])
        for row, line in enumerate(glyph):
            for col, bit in enumerate(line):
                if bit != "1":
                    continue
                for dy in range(scale):
                    for dx in range(scale):
                        px = cx + col * scale + dx
                        py = y - row * scale - dy
                        if 0 <= px < w and 0 <= py < h:
                            buf[py, px] = color
        cx += 4 * scale


def make_contact_sheet(paths, labels, shots, out_path, cols=4, title=""):
    """把若干 PNG 拼成 cols 列联系表 (每格顶部条: 帧号 + 镜头标题)。优先 PIL, 兜底 numpy。"""
    spec = {"items": [{"path": p, "label": l, "shot": s} for p, l, s in zip(paths, labels, shots)],
            "cols": cols, "out": out_path, "title": title}
    tmp_dir = tempfile.mkdtemp(prefix="myt_sheet_")
    try:
        spec_path = os.path.join(tmp_dir, "spec.json")
        tool_path = os.path.join(tmp_dir, "sheet_tool.py")
        with open(spec_path, "w", encoding="utf-8") as fh:
            json.dump(spec, fh, ensure_ascii=False)
        with open(tool_path, "w", encoding="utf-8") as fh:
            fh.write(SHEET_TOOL)
        for py in (SYS_PY, shutil.which("python3") or "python3"):
            try:
                res = subprocess.run([py, tool_path, spec_path], capture_output=True, text=True, timeout=180)
                if res.returncode == 0 and os.path.exists(out_path):
                    log(res.stdout.strip() or ("联系表已写出: %s" % out_path))
                    return out_path
                log("PIL 拼图失败 (%s): %s" % (py, (res.stderr or "").strip()[-300:]))
            except Exception as exc:
                log("PIL 拼图不可用 (%s): %s" % (py, exc))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # ---- numpy 兜底 (只有帧号, 无镜头标题) ----
    import numpy as np
    tiles = []
    for p in paths:
        img = bpy.data.images.load(p, check_existing=False)
        w, h = img.size
        arr = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(arr)
        tiles.append(arr.reshape(h, w, 4).copy())
        bpy.data.images.remove(img)
    if not tiles:
        raise RuntimeError("没有可用于拼图的帧")
    th, tw = tiles[0].shape[:2]
    rows = (len(tiles) + cols - 1) // cols
    sheet = np.zeros((rows * th, cols * tw, 4), dtype=np.float32)
    sheet[..., 3] = 1.0
    for i, (tile, label) in enumerate(zip(tiles, labels)):
        r, c = i // cols, i % cols
        y0 = (rows - 1 - r) * th
        x0 = c * tw
        sheet[y0:y0 + th, x0:x0 + tw] = tile
        sheet[y0 + th - 34:y0 + th, x0:x0 + 130, :3] *= 0.25
        _stamp_text(sheet, x0 + 8, y0 + th - 8, label, scale=4)
    out = bpy.data.images.new("storyboard_sheet", cols * tw, rows * th, alpha=False)
    out.pixels.foreach_set(sheet.reshape(-1))
    out.filepath_raw = out_path
    out.file_format = "PNG"
    out.save()
    bpy.data.images.remove(out)
    log("联系表已写出 (numpy 兜底, 无标题): %s" % out_path)
    return out_path


def mode_preview_cpu(args):
    scene = ensure_blend(args)
    frames = [int(x) for x in str(args.frames).split(",") if x.strip()]
    prefix = resolve_prefix(args)
    tag = ("_" + prefix) if prefix else ""
    out_dir = os.path.join(args.out_dir, "preview" + tag)
    os.makedirs(out_dir, exist_ok=True)
    samples = args.samples or PREVIEW_SAMPLES
    configure_cpu(scene, PREVIEW_RES, samples, args.threads, fast=False)

    paths, labels, shots = [], [], []
    for f in frames:
        scene.frame_set(f)
        cam = camera_for_frame(scene, f)
        if cam is not None:
            scene.camera = cam
        path = os.path.join(out_dir, "frame_%04d.png" % f)
        scene.render.filepath = path
        log("渲染 f%d  相机=%s ..." % (f, scene.camera.name if scene.camera else "None"))
        bpy.ops.render.render(write_still=True)
        paths.append(path)
        labels.append("f%d" % f)
        shots.append(shot_title_for_frame(scene, f))

    sheet = os.path.join(args.out_dir, "storyboard_sheet%s.png" % tag)
    title = "%s Christmas Workshop · storyboard %d frames  (CPU 480x270 / %d spp)" % (
        prefix or "Maiyatang", len(frames), samples)
    make_contact_sheet(paths, labels, shots, sheet, cols=4, title=title)
    return sheet


# ----------------------------------------------------------------------------
#  模式 2: animatic-cpu -> 极速全片动态预演 + 合并音轨
# ----------------------------------------------------------------------------
def build_mp4_from_frames(frames, wav, out_mp4, res, fps, audio=True):
    """用 Blender VSE 把 PNG 序列 + wav 合成为 MP4 (纯 CPU, 无需系统 ffmpeg)。"""
    scn = bpy.data.scenes.new("FilmMerge")
    scn.render.fps = int(round(fps))
    scn.render.fps_base = 1.0
    scn.frame_start = 1
    scn.frame_end = len(frames)
    scn.render.resolution_x, scn.render.resolution_y = res
    scn.render.resolution_percentage = 100
    se = scn.sequence_editor_create()
    seqs = getattr(se, "sequences", None)
    if seqs is None:                        # Blender 4.4+ 改名 strips
        seqs = se.strips
    strip = seqs.new_image("frames", frames[0], 1, 1)
    for p in frames[1:]:
        strip.elements.append(os.path.basename(p))
    if audio and wav and os.path.exists(wav):
        seqs.new_sound("soundtrack", wav, 2, 1)
        log("已挂载音轨: %s" % wav)
    else:
        log("未挂载音轨 (无声输出)")
    r = scn.render
    r.image_settings.file_format = "FFMPEG"
    r.ffmpeg.format = "MPEG4"
    r.ffmpeg.codec = "H264"
    r.ffmpeg.constant_rate_factor = "MEDIUM"
    r.ffmpeg.gopsize = 12
    if audio and wav and os.path.exists(wav):
        r.ffmpeg.audio_codec = "AAC"
        r.ffmpeg.audio_bitrate = 192
    r.filepath = out_mp4
    log("合成 MP4: %s (%d 帧 @ %.3f fps)" % (out_mp4, len(frames), fps))
    bpy.ops.render.render(animation=True, scene=scn.name)
    bpy.data.scenes.remove(scn)
    return out_mp4


def mode_animatic_cpu(args):
    scene = ensure_blend(args)
    prefix = resolve_prefix(args)
    tag = ("_" + prefix) if prefix else ""
    frames_dir = os.path.join(args.out_dir, "animatic" + tag, "frames")
    os.makedirs(frames_dir, exist_ok=True)
    samples = args.samples or ANIMATIC_SAMPLES
    configure_cpu(scene, ANIMATIC_RES, samples, args.threads, fast=True)

    step = max(1, args.step)
    todo = list(range(args.start, args.end + 1, step))
    done = []
    for f in todo:
        path = os.path.join(frames_dir, "frame_%04d.png" % f)
        if (not args.no_resume) and os.path.exists(path) and os.path.getsize(path) > 1024:
            done.append(path)
            continue
        scene.frame_set(f)
        cam = camera_for_frame(scene, f)
        if cam is not None:
            scene.camera = cam
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        done.append(path)
        if len(done) % 12 == 0:
            log("进度 %d/%d (f%d)" % (len(done), len(todo), f))

    out_mp4 = args.mp4 or os.path.join(args.out_dir, "animatic%s.mp4" % tag)
    if not done:
        raise RuntimeError("没有渲染任何帧")
    # step>1 时按 24/step fps 合成, 保持真实时长与音轨对齐
    build_mp4_from_frames(done, args.wav, out_mp4, ANIMATIC_RES, FS.FPS / float(step),
                          audio=not args.no_audio)
    return out_mp4


# ----------------------------------------------------------------------------
#  模式 3: render-script -> 生成一键正式渲染脚本 (不执行任何 GPU 渲染)
# ----------------------------------------------------------------------------
GPU_SETUP_PY = '''# -*- coding: utf-8 -*-
# render_gpu_setup.py — 由 src/render_film.py --mode render-script 生成
# 用法: blender -b maiyatang_christmas_short.blend --python render_gpu_setup.py -o <dir>/frame_#### -s 1 -e 720 -a
# 环境变量: CYCLES_DEVICE = OPTIX | METAL | CUDA | HIP ; CYCLES_SAMPLES ; CYCLES_THREADS
import os
import bpy

dev = os.environ.get("CYCLES_DEVICE", "OPTIX").upper()
samples = int(os.environ.get("CYCLES_SAMPLES", "%(samples)d"))
threads = int(os.environ.get("CYCLES_THREADS", "0"))

s = bpy.context.scene
s.render.engine = "CYCLES"
c = s.cycles
c.device = "GPU"
prefs = bpy.context.preferences.addons["cycles"].preferences
try:
    prefs.compute_device_type = dev
except Exception as exc:
    print("[render] compute_device_type=%%s 失败: %%s" %% (dev, exc))
try:
    prefs.get_devices()
except Exception:
    pass
for d in prefs.devices:
    d.use = (d.type == dev)
print("[render] GPU devices:", [(d.name, d.type, d.use) for d in prefs.devices])

c.samples = samples
c.use_adaptive_sampling = True
c.adaptive_threshold = 0.01
c.adaptive_min_samples = 24
c.max_bounces = 8
c.use_denoising = True
try:
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
except Exception:
    pass

r = s.render
r.resolution_x = 1920
r.resolution_y = 1080
r.resolution_percentage = 100
r.fps = %(fps)d
r.fps_base = 1.0
r.use_overwrite = False          # 断点续渲: 已存在的帧跳过
r.use_placeholder = True         # 断点续渲 / 多进程抢帧
r.use_persistent_data = True
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGB"
r.image_settings.color_depth = "8"
if threads > 0:
    r.threads_mode = "FIXED"
    r.threads = threads
print("[render] 1080p 24fps samples=%%d device=%%s frames=%%d..%%d"
      %% (samples, dev, s.frame_start, s.frame_end))
'''


def _merge_tail(out_frames_expr, wav_expr, mp4_expr, end):
    """脚本尾部: 缺帧校验 + 合并 maiyatang_christmas_30s.wav -> MP4 (ffmpeg 优先, 否则 Blender VSE)。"""
    return """
# ---- 校验缺帧 (断点续渲: 缺帧时重跑本脚本即可补渲) ----
missing=0
for f in $(seq 1 %(end)d); do
  file=$(printf "%%s/frame_%%04d.png" "$OUT" "$f")
  [ -s "$file" ] || { echo "[render] 缺帧 f$f"; missing=$((missing+1)); }
done
echo "[render] 缺帧数: $missing  (若 >0 请重跑本脚本续渲)"

# ---- 合并 maiyatang_christmas_30s.wav 输出最终 MP4 ----
mkdir -p "$(dirname "$MP4")"
if command -v ffmpeg >/dev/null 2>&1; then
  ffmpeg -y -framerate %(fps)d -start_number 1 -i "$OUT/frame_%%04d.png" -i "$WAV" \\
      -c:v libx264 -pix_fmt yuv420p -crf 16 -preset slow \\
      -c:a aac -b:a 192k -shortest "$MP4"
  echo "[render] 最终成片: $MP4"
else
  echo "[render] 未找到 ffmpeg, 改用 Blender VSE 合成 (纯 CPU)"
  OUT="$OUT" WAV="$WAV" MP4="$MP4" "$BLENDER" -b --factory-startup --python-expr "
import bpy, os
out = os.environ['OUT']; wav = os.environ.get('WAV'); mp4 = os.environ['MP4']
s = bpy.data.scenes.new('Merge'); s.render.fps = %(fps)d
s.frame_start = 1; s.frame_end = %(end)d
s.render.resolution_x = 1920; s.render.resolution_y = 1080
se = s.sequence_editor_create()
seqs = getattr(se, 'sequences', None) or se.strips
st = seqs.new_image('f', os.path.join(out, 'frame_0001.png'), 1, 1)
for i in range(2, %(end)d + 1):
    st.elements.append('frame_%%04d.png' %% i)
if wav and os.path.exists(wav):
    seqs.new_sound('wav', wav, 2, 1)
r = s.render; r.image_settings.file_format = 'FFMPEG'
r.ffmpeg.format = 'MPEG4'; r.ffmpeg.codec = 'H264'; r.ffmpeg.audio_codec = 'AAC'
r.filepath = mp4
bpy.ops.render.render(animation=True, scene=s.name)
"
  echo "[render] 最终成片: $MP4"
fi
""" % {"end": end, "fps": FS.FPS}


def _local_script(blend, out_dir, wav, setup_py, mp4, samples, procs):
    frames_dir = os.path.join(out_dir, "final")
    head = """#!/bin/bash
# ===========================================================================
#  《麦芽糖的圣诞礼物工坊》正式渲染 — 本地 Metal GPU (1080p / 24fps / %(end)d 帧)
#  断点续渲: use_overwrite=False + use_placeholder=True, 可随时中断后重跑
#  生成者: src/render_film.py --mode render-script
#  注意: 本脚本会真正启用 GPU 渲染, 请确认宿主机 GPU 空闲后再执行!
# ===========================================================================
set -euo pipefail
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
BLEND="${BLEND:-%(blend)s}"
SETUP="${SETUP:-%(setup)s}"
OUT="${OUT:-%(frames)s}"
WAV="${WAV:-%(wav)s}"
MP4="${MP4:-%(mp4)s}"
PROCS="${PROCS:-%(procs)d}"          # 并行 Blender 进程数 (placeholder 机制自动抢帧)
export CYCLES_DEVICE="${CYCLES_DEVICE:-METAL}"
export CYCLES_SAMPLES="${CYCLES_SAMPLES:-%(samples)d}"
mkdir -p "$OUT"

echo "[render] device=$CYCLES_DEVICE samples=$CYCLES_SAMPLES frames=1..%(end)d PROCS=$PROCS"
pids=()
for i in $(seq 1 "$PROCS"); do
  "$BLENDER" -b "$BLEND" --python "$SETUP" \\
      -o "$OUT/frame_####" -s 1 -e %(end)d -a > "$OUT/render_$i.log" 2>&1 &
  pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
""" % {"blend": blend, "setup": setup_py, "frames": frames_dir, "wav": wav,
       "mp4": mp4, "procs": procs, "samples": samples, "end": FS.TOTAL_FRAMES}
    return head + _merge_tail(None, None, None, FS.TOTAL_FRAMES)


REMOTE_PS1 = """# render_remote_optix.ps1 — 由 src/render_film.py --mode render-script 生成
param(
  [string]$Blender = "E:\\blender\\blender.exe",
  [string]$Blend   = "E:\\maiyatang_render\\maiyatang_christmas_short.blend",
  [string]$Setup   = "E:\\maiyatang_render\\render_gpu_setup.py",
  [string]$Out     = "E:\\maiyatang_render\\final",
  [int]$Start      = 1,
  [int]$End        = %(end)d,
  [int]$Samples    = %(samples)d,
  [int]$Procs      = %(procs)d
)
$env:CYCLES_DEVICE = "OPTIX"
$env:CYCLES_SAMPLES = "$Samples"
New-Item -ItemType Directory -Force -Path $Out | Out-Null
Write-Host "[render] OptiX samples=$Samples frames=$Start..$End procs=$Procs"
$procs = @()
for ($i = 1; $i -le $Procs; $i++) {
  $log = Join-Path $Out ("render_$i.log")
  $p = Start-Process -FilePath $Blender -PassThru -NoNewWindow -RedirectStandardOutput $log -ArgumentList @(
    "-b", $Blend, "--python", $Setup, "-o", "$Out\\frame_####", "-s", "$Start", "-e", "$End", "-a")
  $procs += $p
}
$procs | Wait-Process
Write-Host "[render] 远程渲染结束: $Out"
""" % {"end": FS.TOTAL_FRAMES, "samples": 64, "procs": 2}


def _remote_script(blend, out_dir, wav, setup_py, ps1_path, mp4, samples, procs):
    frames_dir = os.path.join(out_dir, "final")
    remote_dir = "E:/maiyatang_render"
    head = """#!/bin/bash
# ===========================================================================
#  《麦芽糖的圣诞礼物工坊》正式渲染 — 局域网 Windows RTX 5070 Ti (OptiX)
#  主机: ssh win-5070ti (<user>@<lan-gpu-host>)  大文件一律放 E: 盘
#  断点续渲: use_overwrite=False + use_placeholder=True, 可随时中断后重跑
#  生成者: src/render_film.py --mode render-script
# ===========================================================================
set -euo pipefail
HOST="${HOST:-win-5070ti}"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
BLEND="${BLEND:-%(blend)s}"
SETUP="${SETUP:-%(setup)s}"
PS1="${PS1:-%(ps1)s}"
OUT="${OUT:-%(frames)s}"
WAV="${WAV:-%(wav)s}"
MP4="${MP4:-%(mp4)s}"
REMOTE_DIR="${REMOTE_DIR:-%(rdir)s}"
REMOTE_OUT="${REMOTE_OUT:-%(rdir)s/final}"
mkdir -p "$OUT"

echo "[render] 检查 GPU 工作站 ..."
ssh -o ConnectTimeout=6 "$HOST" "hostname && nvidia-smi --query-gpu=name,memory.total --format=csv,noheader"

echo "[render] 上传工程 / setup / ps1 到 $REMOTE_DIR ..."
ssh "$HOST" 'powershell -NoProfile -Command "New-Item -ItemType Directory -Force -Path %(rdir)s | Out-Null; New-Item -ItemType Directory -Force -Path %(rdir)s/final | Out-Null"'
scp "$BLEND"  "$HOST:%(rdir)s/maiyatang_christmas_short.blend"
scp "$SETUP"  "$HOST:%(rdir)s/render_gpu_setup.py"
scp "$PS1"    "$HOST:%(rdir)s/render_remote_optix.ps1"

echo "[render] 远程 OptiX 渲染 f1..%(end)d ..."
ssh "$HOST" "powershell -NoProfile -ExecutionPolicy Bypass -File '%(rdir)s/render_remote_optix.ps1' -Blend '%(rdir)s/maiyatang_christmas_short.blend' -Setup '%(rdir)s/render_gpu_setup.py' -Out '%(rdir)s/final' -Start 1 -End %(end)d -Samples %(samples)d -Procs ${PROCS:-%(procs)d}"

echo "[render] 回传渲染帧 ..."
scp -r "$HOST:%(rdir)s/final/frame_*.png" "$OUT/" || true
""" % {"blend": blend, "setup": setup_py, "ps1": ps1_path, "frames": frames_dir,
       "wav": wav, "mp4": mp4, "rdir": remote_dir, "procs": procs,
       "samples": samples, "end": FS.TOTAL_FRAMES}
    return head + _merge_tail(None, None, None, FS.TOTAL_FRAMES)


COLAB_OPTIX_PY = r'''# -*- coding: utf-8 -*-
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
'''


def mode_render_script(args):
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    blend = os.path.abspath(args.blend)
    wav = os.path.abspath(args.wav)
    mp4 = args.final_mp4
    samples = args.samples or 64
    procs = 2

    setup_py = os.path.join(out_dir, "render_gpu_setup.py")
    with open(setup_py, "w", encoding="utf-8") as fh:
        fh.write(GPU_SETUP_PY % {"samples": samples, "fps": FS.FPS})
    ps1_path = os.path.join(out_dir, "render_remote_optix.ps1")
    with open(ps1_path, "w", encoding="utf-8") as fh:
        fh.write(REMOTE_PS1 % {"end": FS.TOTAL_FRAMES, "samples": samples, "procs": procs})
    log("已生成 GPU 配置脚本: %s / %s" % (setup_py, ps1_path))

    colab_py = os.path.join(out_dir, "render_colab_optix.py")
    with open(colab_py, "w", encoding="utf-8") as fh:
        fh.write(COLAB_OPTIX_PY)
    log("已生成 Colab GPU (OPTIX/CUDA) 无交互渲染脚本: %s" % colab_py)

    targets = [
        ("render_final_local_metal.sh",
         _local_script(blend, out_dir, wav, setup_py, mp4, samples, procs)),
        ("render_final_win5070ti_optix.sh",
         _remote_script(blend, out_dir, wav, setup_py, ps1_path, mp4, samples, procs)),
    ]
    written = []
    for name, text in targets:
        path = os.path.join(out_dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        try:
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except Exception:
            pass
        written.append(path)
        log("已生成渲染脚本: %s" % path)
    written.append(colab_py)
    log("1080p / 24fps / %d 帧 / samples=%d / 断点续渲(overwrite=False + placeholder=True)" % (FS.TOTAL_FRAMES, samples))
    log("Colab 用法: blender -b <xxx>.blend -P %s -- --start 1 --end %d --outdir /content/frames"
        % (os.path.basename(colab_py), FS.TOTAL_FRAMES))
    log("成片输出: %s" % mp4)
    log("!! 本模式只生成脚本, 未执行任何 GPU 渲染。")
    return written


# ----------------------------------------------------------------------------
def main():
    args = parse_args()
    if args.mode == "render-script":
        mode_render_script(args)
    elif args.mode == "preview-cpu":
        mode_preview_cpu(args)
    elif args.mode == "animatic-cpu":
        mode_animatic_cpu(args)
    else:
        raise SystemExit("未知模式: %s" % args.mode)


if __name__ == "__main__":
    main()
