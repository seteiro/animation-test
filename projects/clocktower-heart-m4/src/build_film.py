#!/usr/bin/env python3
"""CLOCK-DIRECTOR-06 — 《钟楼小机器人换心》4 幕电影导演 + 赛璐璐/气刷柔光后期 + 总装 + v1 关键帧 QA。

用法 (全程本机轻量 CPU, 零 SSH / 零 git 写操作):
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python-exit-code 1 \
        -P src/build_film.py -- [--tag v2] [--no-render] [--no-save] [--frames 84,198,288,432,576,684]

产出 (严格文件所有权):
    clocktower_heart.blend            (pack_all() + compress 保存)
    keyframes/{tag}/f{frame:04d}.png  (960x540, 16spp Cycles CPU)
    output/qa_{tag}/{tag}_sheet.jpg   (PIL 3x2 总览图, 带帧号角标)
    output/qa_{tag}/ab_v1_vs_{tag}.jpg (PIL v1/v2 逐格 A/B 对照, 仅当 keyframes/v1 基线存在时生成)

  * --tag (默认 v2) 决定关键帧 / QA 目录, 绝不覆盖 keyframes/v1 与 output/qa_v1 基线。

设计要点:
  * 色彩管理: Standard 视图变换 (与 mod_city_rain_sky / concept_4panel.jpg 的冷蓝-暖金反差一致),
    合成器强制 CPU (scene.render.compositor_device = 'CPU')。
  * 后期: FOG_GLOW 高阈值气刷柔光 + 极轻胶片颗粒 + <=10% 柔和暗角 + f196..197 两帧纯关键帧冲击微闪。
  * 机位: 单一 HeroCam + CamTarget (TRACK_TO), 逐帧烘焙关键帧; 每幕末帧插值严格 CONSTANT (硬切),
    镜内 24fps 丝滑缓推 / 缓拉; 零 Driver / 零 FONT。
  * 兼容性: 绝不重新开启任何 Inverted-Hull 描边物体的 visible_shadow; 绝不覆盖 mod_city_rain_sky 的
    scene.world 与 Standard 视图变换。
"""
from __future__ import annotations

import argparse
import math
import os
import random
import subprocess
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

# 绝不向 src/ 或技能目录写入 __pycache__ (严格文件所有权边界)
_prev_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    import film_spec as FS  # noqa: E402

    if FS.NPR_KIT_DIR not in sys.path:
        sys.path.insert(0, FS.NPR_KIT_DIR)
    import anime_npr_kit as NPR  # noqa: E402
    import mod_clock_robot as R  # noqa: E402
    import mod_clocktower_gears as G  # noqa: E402
    import mod_city_rain_sky as C  # noqa: E402
    import acting_and_fx as A  # noqa: E402
finally:
    sys.dont_write_bytecode = _prev_bytecode

try:
    import bpy
    from mathutils import Vector
except ImportError:  # 允许在 Blender 之外做 py_compile
    bpy = None
    Vector = None


# ===========================================================================
# 0. 时间轴 / 几何常量 (全部来自 film_spec 冻结契约)
# ===========================================================================
F0 = int(FS.FRAME_START)
F1 = int(FS.FRAME_END)
FPS = float(FS.FPS)
BEATS = FS.BEATS
QA_KEYFRAMES = [int(f) for f in FS.QA_KEYFRAMES]

F_SHATTER = int(BEATS["pinion_shatter"])      # 196
F_BLACK0 = int(BEATS["blackout_start"])       # 212

BLEND_PATH = FS.BLEND_PATH
TAG = "v2"                                             # 运行时由 --tag 覆盖 (见 main())
KEY_DIR_V1 = os.path.join(FS.KEYFRAMES_DIR, TAG)
QA_DIR = os.path.join(FS.OUT_DIR, f"qa_{TAG}")
SHEET_PATH = os.path.join(QA_DIR, f"{TAG}_sheet.jpg")
BASELINE_TAG = "v1"
BASELINE_KEY_DIR = os.path.join(FS.KEYFRAMES_DIR, BASELINE_TAG)
AB_SHEET_PATH = os.path.join(QA_DIR, f"ab_{BASELINE_TAG}_vs_{TAG}.jpg")


def _set_tag(tag: str) -> None:
    """把输出目录切换到 keyframes/{tag}/ 与 output/qa_{tag}/ (绝不触碰 v1 基线)。"""
    global TAG, KEY_DIR_V1, QA_DIR, SHEET_PATH, AB_SHEET_PATH
    tag = str(tag).strip() or "v2"
    if tag == BASELINE_TAG:
        raise ValueError(f"--tag {BASELINE_TAG} 会覆盖 v1 基线, 已拒绝 (请使用 v2 及以后的标签)")
    TAG = tag
    KEY_DIR_V1 = os.path.join(FS.KEYFRAMES_DIR, TAG)
    QA_DIR = os.path.join(FS.OUT_DIR, f"qa_{TAG}")
    SHEET_PATH = os.path.join(QA_DIR, f"{TAG}_sheet.jpg")
    AB_SHEET_PATH = os.path.join(QA_DIR, f"ab_{BASELINE_TAG}_vs_{TAG}.jpg")


GRAIN_NAME = "FX_FilmGrain"
VIGNETTE_NAME = "FX_Vignette"


# ===========================================================================
# 1. 小工具
# ===========================================================================
def _smooth(u: float) -> float:
    u = max(0.0, min(1.0, float(u)))
    return u * u * (3.0 - 2.0 * u)


def _lerp3(a, b, u: float):
    return tuple(a[i] + (b[i] - a[i]) * u for i in range(3))


def _log(msg: str) -> None:
    print(f"[director] {msg}", flush=True)


# ===========================================================================
# 2. 4 幕电影机位表 (对标 refs/concept_4panel.jpg 的 4 格经典构图)
# ===========================================================================
# 每幕: lens (mm) / 相机起止 / 目标起止 / 是否浅景深
CAM_ACTS = (
    # Act 1 (左上格): 栈道偏左前方中远景, 左侧巨型雨夜罗马钟面 + 城市灯火, 中间偏右提灯旁的小机器人,
    #                  右侧雄伟转动的巨型青铜齿轮 —— 缓缓推进。
    #                  机位压低到 z≈0.85 (低机位令「机器人全身 + 钟面 XII」同时落在 30mm 视野内)。
    dict(name="A01_routine", f0=1, f1=168, lens=30.0, dof=False, fstop=8.0,
         cam=((-2.15, -3.60, 0.85), (-2.05, -3.05, 0.85)),
         tgt=((0.90, 4.20, 1.78), (0.85, 4.20, 1.74))),
    # Act 2 (右上格): 紧凑戏剧性双主体中近景 —— 画面左半区 = 暗铁小齿轮崩裂点 SOCKET + 飞溅火花 + 碎齿,
    #                  画面右半区 = 惊愕后退的小机器人 (3/4 正脸, 两只发光圆灯眼 + 微张后缩的双臂);
    #                  f196 崩齿瞬间高频震颤; f212..336 微微拉退感受全城熄灯的窒息冷寂。
    #                  机位紧贴齿轮平面前方 (y≈1.15) 并落在 Gear_Fine_A 左缘之外 (x<-0.86),
    #                  避免 A 齿轮盘贴脸遮挡; 30mm 是「左崩裂点 + 右机器人脸」同框所需的最长焦距
    #                  (实测 f198 两者方位夹角 48.6°, 38-45mm 无法同框)。
    dict(name="A02_shatter", f0=169, f1=336, lens=30.0, dof=False, fstop=8.0,
         cam=((-0.98, 1.08, 1.04), (-1.00, 1.00, 1.12)),
         tgt=((-0.20, 0.78, 0.96), (-0.10, 0.70, 1.05))),
    # Act 3 (左下格): 极致温柔的浅景深特写, 小机器人半身 + 胸口舱门, 背景斜虚化巨型雨夜钟面。
    #                  f/1.4 大光圈 + 对焦在 CamTarget (机器人胸口), 背景齿轮群 / 钟面冷光明显虚化。
    dict(name="A03_sacrifice", f0=337, f1=528, lens=55.0, dof=True, fstop=1.4,
         cam=((0.95, -2.55, 0.95), (0.80, -2.15, 0.93)),
         tgt=((-0.15, 0.50, 0.90), (-0.15, 0.50, 0.88))),
    # Act 4 (右下格): 宏大史诗宽景正对巨型发光玻璃钟面缓缓后拉 —— 中央金色心脏齿轮光芒万丈,
    #                  窗外星空与万家灯火次第重燃, 右下角小机器人背靠齿轮井护沿与右下青铜巨轮坐下合眼休眠。
    #                  f529..f576 严格沿用 v3 轨迹 (f576 金色心脏 100% 无遮挡), f576..f684 压低机位 + 26mm
    #                  广角, 使 f684 完整框住机器人「从头到两只靴底」的全身坐靠剪影 (不被底边裁切)。
    dict(name="A04_rekindle", f0=529, f1=720, lens=28.0, dof=False, fstop=8.0,
         cam=((0.00, -3.45, 1.50), (0.00, -4.20, 1.45)),
         tgt=((0.00, 4.20, 1.76), (0.00, 4.20, 1.80))),
)

# Act 4 内部三段: f529..576 保持 v3 轨迹 → f576..684 压低机位 + 26mm 广角框住全身坐靠
#                 → f684..720 极缓后拉 (保持丝滑运动, 零静帧)
A4_HOLD, A4_REST = 576, 684
A4_CAM_A = ((0.00, -3.45, 1.50), (0.00, -3.5640, 1.4924))
A4_TGT_A = ((0.00, 4.20, 1.76), (0.00, 4.20, 1.7661))
A4_CAM_B = ((0.00, -3.5640, 1.4924), (0.70, -3.95, 1.25))
A4_TGT_B = ((0.00, 4.20, 1.7661), (0.15, 4.20, 1.56))
A4_CAM_C = ((0.70, -3.95, 1.25), (0.70, -4.03, 1.24))
A4_TGT_C = ((0.15, 4.20, 1.56), (0.15, 4.20, 1.57))
A4_LENS_A, A4_LENS_B, A4_LENS_C = 28.0, 26.0, 26.0

# Act 2 内部两段: f169..212 极缓推 (崩齿前后的紧凑凝视) -> f212..336 拉退
# 机位由 Blender 实测反算 (f198 / f288 机器人头 / 双眼世界坐标与脸朝向):
#   f198 头心 (-0.206, 0.577, 0.952), 眼 L (-0.300, 0.713, 0.908) / R (-0.176, 0.733, 1.014),
#        脸朝向 (-0.354, 0.904, 0.240)  → 相机落点使其与脸法线夹角 ≈ 35° (两只圆灯眼同时可见);
#   f288 头心 (-0.191, 0.451, 0.968), 脸朝向 (-0.369, 0.886, 0.279) → 夹角 ≈ 34° (双眼清晰)。
A2_HOLD = int(BEATS["blackout_start"])            # 212
A2_CAM_A = ((-0.98, 1.08, 1.04), (-0.85, 1.17, 1.00))
A2_TGT_A = ((-0.20, 0.74, 0.94), (-0.115, 0.898, 0.957))
A2_CAM_B = ((-0.85, 1.17, 1.00), (-1.00, 1.00, 1.12))
A2_TGT_B = ((-0.115, 0.898, 0.957), (-0.173, 0.696, 1.05))

# f196 崩齿瞬间的短促高频相机震颤 (确定性, 指数衰减, 逐帧换向)
SHAKE_FRAMES = 10
SHAKE_AMP = 0.030


def _shake_offset(frame: int):
    """f196..f206 崩齿瞬间的相机震颤位移 (m)。确定性伪随机 + 逐帧换向 → 真实高频抖动。"""
    k = frame - F_SHATTER
    if k < 0 or k > SHAKE_FRAMES:
        return (0.0, 0.0, 0.0)
    amp = SHAKE_AMP * math.exp(-k / 2.2)
    sx = 1.0 if k % 2 == 0 else -1.0
    sz = 1.0 if (k % 3 == 0) else -1.0
    rx = math.sin(k * 2.399963)          # 黄金角 → 不重复的高频相位
    rz = math.cos(k * 2.399963)
    return (amp * (0.62 * sx + 0.38 * rx), 0.0, amp * (0.62 * sz + 0.38 * rz))


def _cam_state(frame: int):
    """返回 (cam_xyz, tgt_xyz, lens_mm, use_dof, fstop)。"""
    act = next(a for a in CAM_ACTS if a["f0"] <= frame <= a["f1"])
    lens = float(act["lens"])
    if act["name"] == "A02_shatter":
        if frame <= A2_HOLD:
            u = _smooth((frame - act["f0"]) / float(A2_HOLD - act["f0"]))
            cam = _lerp3(A2_CAM_A[0], A2_CAM_A[1], u)
            tgt = _lerp3(A2_TGT_A[0], A2_TGT_A[1], u)
        else:
            u = _smooth((frame - A2_HOLD) / float(act["f1"] - A2_HOLD))
            cam = _lerp3(A2_CAM_B[0], A2_CAM_B[1], u)
            tgt = _lerp3(A2_TGT_B[0], A2_TGT_B[1], u)
    elif act["name"] == "A04_rekindle":
        if frame <= A4_HOLD:
            u = _smooth((frame - act["f0"]) / float(A4_HOLD - act["f0"]))
            cam = _lerp3(A4_CAM_A[0], A4_CAM_A[1], u)
            tgt = _lerp3(A4_TGT_A[0], A4_TGT_A[1], u)
            lens = A4_LENS_A
        elif frame <= A4_REST:
            u = _smooth((frame - A4_HOLD) / float(A4_REST - A4_HOLD))
            cam = _lerp3(A4_CAM_B[0], A4_CAM_B[1], u)
            tgt = _lerp3(A4_TGT_B[0], A4_TGT_B[1], u)
            lens = A4_LENS_A + (A4_LENS_B - A4_LENS_A) * u
        else:
            u = (frame - A4_REST) / float(act["f1"] - A4_REST)
            cam = _lerp3(A4_CAM_C[0], A4_CAM_C[1], u)
            tgt = _lerp3(A4_TGT_C[0], A4_TGT_C[1], u)
            lens = A4_LENS_C
    else:
        u = _smooth((frame - act["f0"]) / float(act["f1"] - act["f0"]))
        cam = _lerp3(act["cam"][0], act["cam"][1], u)
        tgt = _lerp3(act["tgt"][0], act["tgt"][1], u)
    dx, dy, dz = _shake_offset(frame)
    cam = (cam[0] + dx, cam[1] + dy, cam[2] + dz)
    return cam, tgt, float(lens), bool(act["dof"]), float(act["fstop"])


# ===========================================================================
# 3. 相机装配 + 逐帧烘焙关键帧 (切镜双侧严格 CONSTANT)
# ===========================================================================
def setup_camera(scene):
    """创建 HeroCam + CamTarget, 逐帧烘焙 4 幕运镜关键帧 (零 Driver)。"""
    coll = bpy.data.collections.get("ClockDirector")
    if coll is None:
        coll = bpy.data.collections.new("ClockDirector")
        scene.collection.children.link(coll)

    tgt = bpy.data.objects.new("CamTarget", None)
    tgt.empty_display_type = "SPHERE"
    tgt.empty_display_size = 0.08
    coll.objects.link(tgt)

    cd = bpy.data.cameras.new("HeroCam")
    cd.sensor_width = 36.0
    cd.sensor_fit = "HORIZONTAL"
    cd.clip_start = 0.05
    cd.clip_end = 400.0
    cam = bpy.data.objects.new("HeroCam", cd)
    coll.objects.link(cam)

    con = cam.constraints.new("TRACK_TO")
    con.name = "AimAtTarget"
    con.target = tgt
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"

    cd.dof.focus_object = tgt

    scene.camera = cam

    # ---- 逐帧烘焙 (镜内 LINEAR 丝滑, 幕末帧 CONSTANT 硬切) ----
    cut_frames = set()
    for act in CAM_ACTS:
        cut_frames.add(int(act["f1"]))

    for f in range(F0, F1 + 1):
        cam_xyz, tgt_xyz, lens, use_dof, fstop = _cam_state(f)
        cam.location = cam_xyz
        cam.keyframe_insert("location", frame=f)
        tgt.location = tgt_xyz
        tgt.keyframe_insert("location", frame=f)
        cd.lens = lens
        cd.keyframe_insert("lens", frame=f)
        cd.dof.use_dof = use_dof
        cd.dof.keyframe_insert("use_dof", frame=f)
        cd.dof.aperture_fstop = fstop
        cd.dof.keyframe_insert("aperture_fstop", frame=f)

    # 镜内全部 LINEAR; 每幕最后一帧严格 CONSTANT (切镜双侧不插值)
    for idb in (cam, tgt, cd):
        for fc in NPR._iter_fcurves(idb):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT" if int(round(kp.co[0])) in cut_frames else "LINEAR"
            fc.update()

    _log(f"相机烘焙完成: HeroCam + CamTarget, {F1 - F0 + 1} 帧, 切镜帧 {sorted(cut_frames)}")
    return cam, tgt


# ===========================================================================
# 4. 合成器: 赛璐璐 + 气刷柔光 (FOG_GLOW) + 胶片颗粒 + 暗角 + 冲击微闪
# ===========================================================================
def _scene_node_tree(scene):
    """兼容 Blender 4.3 (scene.node_tree) 与 4.5+ (scene.compositing_node_group)。"""
    scene.use_nodes = True
    nt = getattr(scene, "node_tree", None)
    if nt is None:
        nt = scene.compositing_node_group
    return nt


def _make_data_image(name: str, w: int, h: int, rgba, path: str):
    """用 numpy 生成一张数据图 (Non-Color), 落盘后立即 pack 进 blend (零外部依赖)。"""
    import numpy as np

    img = bpy.data.images.get(name)
    if img is not None:
        bpy.data.images.remove(img)
    img = bpy.data.images.new(name, w, h, alpha=False, float_buffer=False)
    buf = np.asarray(rgba, dtype=np.float32)
    img.pixels.foreach_set(buf.ravel())
    img.colorspace_settings.name = "Non-Color"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.pack()
    return img


def _build_grain_image(w: int, h: int):
    import numpy as np

    rng = np.random.default_rng(20261227)
    g = rng.normal(0.5, 0.16, (h, w)).clip(0.0, 1.0).astype(np.float32)
    rgba = np.empty((h, w, 4), dtype=np.float32)
    rgba[..., 0] = rgba[..., 1] = rgba[..., 2] = g
    rgba[..., 3] = 1.0
    return _make_data_image(GRAIN_NAME, w, h, rgba, os.path.join(QA_DIR, "film_grain.png"))


def _build_vignette_image(w: int, h: int):
    import numpy as np

    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    u = (xs + 0.5) / w * 2.0 - 1.0
    v = (ys + 0.5) / h * 2.0 - 1.0
    r = np.sqrt(u * u * 0.82 + v * v * 0.82) / math.sqrt(1.64)      # 归一化到半对角线 = 1
    t = np.clip((r - 0.52) / (1.02 - 0.52), 0.0, 1.0)
    m = 1.0 - (t * t * (3.0 - 2.0 * t))                            # 中心 1.0 → 边缘 0.0
    rgba = np.empty((h, w, 4), dtype=np.float32)
    rgba[..., 0] = rgba[..., 1] = rgba[..., 2] = m
    rgba[..., 3] = 1.0
    return _make_data_image(VIGNETTE_NAME, w, h, rgba, os.path.join(QA_DIR, "vignette.png"))


def _set_glare(node, *, glare_type="FOG_GLOW", quality="HIGH", threshold=1.0, size=7, mix=0.0,
               smoothness=0.35, strength=1.0):
    """跨版本设置 Glare 节点 (4.3 用属性, 4.4+ 用输入插槽)。"""
    if hasattr(node, "glare_type"):
        node.glare_type = glare_type
    elif "Type" in node.inputs:
        node.inputs["Type"].default_value = glare_type
    if hasattr(node, "quality"):
        node.quality = quality
    for attr, sock, val in (("threshold", "Threshold", threshold),
                            ("smoothness", "Smoothness", smoothness),
                            ("strength", "Strength", strength)):
        if hasattr(node, attr):
            try:
                setattr(node, attr, val)
                continue
            except Exception:
                pass
        if sock in node.inputs:
            try:
                node.inputs[sock].default_value = val
            except Exception:
                pass
    if hasattr(node, "size"):
        try:
            node.size = int(size)
        except Exception:
            pass
    elif "Size" in node.inputs:
        try:
            node.inputs["Size"].default_value = 0.55
        except Exception:
            pass
    if hasattr(node, "mix"):
        try:
            node.mix = float(mix)
        except Exception:
            pass


def _mix_rgb(nt, blend: str, fac: float, loc=(0.0, 0.0)):
    n = nt.nodes.new("CompositorNodeMixRGB")
    n.blend_type = blend
    n.inputs[0].default_value = fac
    n.location = loc
    return n


def setup_compositor(scene):
    """气刷柔光 (FOG_GLOW 高阈值) + 极轻胶片颗粒 + <=10% 柔和暗角 + f196..197 冲击微闪。"""
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"          # 无头环境铁律
    scene.render.use_compositing = True
    scene.render.use_sequencer = False

    nt = _scene_node_tree(scene)
    N, L = nt.nodes, nt.links
    N.clear()

    rl = N.new("CompositorNodeRLayers")
    rl.location = (-900, 0)

    # ---- 1) 气刷柔光: 高阈值只点亮提灯 / 火花 / 金色心脏 / 重燃钟面 ----
    glare = N.new("CompositorNodeGlare")
    glare.location = (-620, 0)
    _set_glare(glare, glare_type="FOG_GLOW", quality="HIGH", threshold=1.0, size=7, mix=0.0,
               smoothness=0.35, strength=1.0)
    L.new(rl.outputs["Image"], glare.inputs["Image"])

    # ---- 2) f196..197 崩齿瞬时冲击微闪 (纯关键帧, 零 Driver / 零 FONT) ----
    expo = N.new("CompositorNodeExposure")
    expo.location = (-380, -220)
    expo.inputs["Exposure"].default_value = 1.6
    L.new(glare.outputs["Image"], expo.inputs["Image"])

    impact = _mix_rgb(nt, "MIX", 0.0, (-160, 0))
    L.new(glare.outputs["Image"], impact.inputs[1])
    L.new(expo.outputs["Image"], impact.inputs[2])

    fac_sock = impact.inputs[0]
    for fr, val in ((F0, 0.0), (F_SHATTER - 1, 0.0), (F_SHATTER, 0.55), (F_SHATTER + 1, 0.36),
                    (F_SHATTER + 2, 0.0), (F1, 0.0)):
        fac_sock.default_value = val
        fac_sock.keyframe_insert("default_value", frame=fr)

    # ---- 3) 极轻胶片颗粒 (numpy 生成数据图, 逐 2 帧随机平移, wrap 平铺) ----
    W, H = FS.WIDTH, FS.HEIGHT
    grain_img = _build_grain_image(W, H)
    vig_img = _build_vignette_image(W, H)

    g_node = N.new("CompositorNodeImage")
    g_node.image = grain_img
    g_node.location = (-900, -520)

    g_tr = N.new("CompositorNodeTranslate")
    g_tr.location = (-680, -520)
    if hasattr(g_tr, "wrap_axis"):
        g_tr.wrap_axis = "BOTH"
    if hasattr(g_tr, "use_relative"):
        g_tr.use_relative = False
    L.new(g_node.outputs["Image"], g_tr.inputs["Image"])

    g_sc = N.new("CompositorNodeScale")
    g_sc.location = (-460, -520)
    if hasattr(g_sc, "space"):
        g_sc.space = "RENDER_SIZE"
    if hasattr(g_sc, "frame_method"):
        g_sc.frame_method = "STRETCH"
    L.new(g_tr.outputs["Image"], g_sc.inputs["Image"])

    grain_mix = _mix_rgb(nt, "OVERLAY", 0.05, (60, 0))
    L.new(impact.outputs["Image"], grain_mix.inputs[1])
    L.new(g_sc.outputs["Image"], grain_mix.inputs[2])

    # ---- 4) <=10% 柔和暗角 ----
    v_node = N.new("CompositorNodeImage")
    v_node.image = vig_img
    v_node.location = (-900, -800)

    v_sc = N.new("CompositorNodeScale")
    v_sc.location = (-680, -800)
    if hasattr(v_sc, "space"):
        v_sc.space = "RENDER_SIZE"
    if hasattr(v_sc, "frame_method"):
        v_sc.frame_method = "STRETCH"
    L.new(v_node.outputs["Image"], v_sc.inputs["Image"])

    vig_mix = _mix_rgb(nt, "MULTIPLY", 0.10, (300, 0))
    L.new(grain_mix.outputs["Image"], vig_mix.inputs[1])
    L.new(v_sc.outputs["Image"], vig_mix.inputs[2])

    comp = N.new("CompositorNodeComposite")
    comp.location = (560, 0)
    L.new(vig_mix.outputs["Image"], comp.inputs["Image"])

    # ---- 颗粒平移关键帧 (确定性伪随机, 逐帧切换 → 零 12fps 频闪) ----
    rng = random.Random(196)
    for f in range(F0, F1 + 1):
        g_tr.inputs["X"].default_value = float(rng.randrange(-W, W))
        g_tr.inputs["Y"].default_value = float(rng.randrange(-H, H))
        g_tr.inputs["X"].keyframe_insert("default_value", frame=f)
        g_tr.inputs["Y"].keyframe_insert("default_value", frame=f)

    # 合成器关键帧插值: 冲击微闪严格 CONSTANT, 颗粒平移 CONSTANT
    if nt.animation_data and nt.animation_data.action:
        for fc in NPR._iter_fcurves(nt):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"
            fc.update()

    _log("合成器装配完成: FOG_GLOW 气刷柔光 + 胶片颗粒(0.05) + 暗角(0.10) + f196..197 冲击微闪")
    return {"glare": glare, "impact": impact, "grain": grain_mix, "vignette": vig_mix}


# ===========================================================================
# 5. 场景总装
# ===========================================================================
def _configure_render(scene):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 24
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False

    scene.render.resolution_x = FS.WIDTH
    scene.render.resolution_y = FS.HEIGHT
    scene.render.resolution_percentage = 100
    scene.render.fps = FS.FPS
    scene.render.fps_base = 1.0
    scene.frame_start = F0
    scene.frame_end = F1
    scene.frame_set(F0)
    scene.render.film_transparent = False
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.25
    scene.render.motion_blur_position = "START"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 15

    # 色彩管理: Standard (温润冷蓝 / 暖金反差, 与 concept_4panel.jpg 一致)。
    # 注意: mod_clocktower_gears.build_clocktower_gears() 内部会再次调用
    #       NPR.configure_anime_color_management(scene, "vibrant") 统一重置 Standard / exposure=0.0,
    #       因此此处与 build_all() 末尾保持完全一致, 绝不覆盖 mod_city_rain_sky 的 scene.world。
    vs = scene.view_settings
    vs.view_transform = "Standard"
    vs.look = "None"
    vs.exposure = 0.0
    vs.gamma = 1.0
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"


def build_all(scene):
    t0 = time.time()
    _configure_render(scene)
    tower = G.build_clocktower_gears(scene)
    _log(f"钟楼 + 9 齿轮 + 钟面 完成 ({time.time() - t0:.1f}s)")
    robot = R.build_clock_robot(scene)
    _log(f"小机器人 完成 ({time.time() - t0:.1f}s)")
    city = C.build_city_rain_sky(scene)          # 接管 scene.world (动态夜空), 绝不再覆盖
    _log(f"雨夜都市 + 动态夜空 完成 ({time.time() - t0:.1f}s)")
    info = A.animate_clocktower_film(scene, robot, tower, city)
    _log(f"720 帧机械联动 + 演技 + FX 关键帧 完成 ({time.time() - t0:.1f}s)")

    cam, tgt = setup_camera(scene)
    comp = setup_compositor(scene)

    # 最终守护: 保持 Standard 视图变换 + CPU 合成器 (绝不覆盖 city 的 world)
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"
    assert scene.world is not None and scene.world.name == C.WORLD_NAME, "scene.world 被意外覆盖"

    return {"tower": tower, "robot": robot, "city": city, "acting": info,
            "camera": cam, "target": tgt, "compositor": comp}


# ===========================================================================
# 6. 关键帧渲染 + PIL 总览图
# ===========================================================================
def render_keyframes(scene, frames):
    os.makedirs(KEY_DIR_V1, exist_ok=True)
    scene.render.resolution_percentage = 50            # 1920x1080 -> 960x540 (契约分辨率保持不变)
    outs = []
    for f in frames:
        final = os.path.join(KEY_DIR_V1, f"f{f:04d}.png")
        tmp = os.path.join(KEY_DIR_V1, f".tmp_{f:04d}_{os.getpid()}.png")
        if os.path.isfile(final) and os.path.getsize(final) > 50_000:
            _log(f"f{f:04d} 已存在有效帧, 跳过")
            outs.append(final)
            continue
        t0 = time.time()
        scene.frame_set(f)
        scene.render.filepath = tmp
        bpy.ops.render.render(write_still=True)
        if not (os.path.isfile(tmp) and os.path.getsize(tmp) > 50_000):
            raise RuntimeError(f"f{f} 渲染失败或产物过小: {tmp}")
        os.replace(tmp, final)
        outs.append(final)
        _log(f"f{f:04d} 渲染完成 -> {final} ({os.path.getsize(final) // 1024} KB, {time.time() - t0:.1f}s)")
    scene.render.resolution_percentage = 100
    return outs


SHEET_CODE = r'''
import sys
from PIL import Image, ImageDraw, ImageFont

out = sys.argv[1]
paths = sys.argv[2:]
W, H = 960, 540
sheet = Image.new("RGB", (W * 3, H * 2), (8, 10, 16))
font = None
for cand in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
             "/System/Library/Fonts/Helvetica.ttc",
             "/Library/Fonts/Arial.ttf"):
    try:
        font = ImageFont.truetype(cand, 30)
        break
    except Exception:
        font = None
if font is None:
    font = ImageFont.load_default()
for i, p in enumerate(paths):
    im = Image.open(p).convert("RGB").resize((W, H), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    label = p.split("/")[-1].rsplit(".", 1)[0].upper()
    d.rectangle([0, 0, 178, 46], fill=(10, 12, 20))
    d.text((12, 8), label, fill=(255, 214, 120), font=font)
    sheet.paste(im, ((i % 3) * W, (i // 3) * H))
sheet.save(out, quality=92)
print("sheet ->", out, sheet.size)
'''


def _detect_pil_python():
    cands = [os.environ.get("PIL_PYTHON"), "python3", "/usr/bin/python3", "/opt/homebrew/bin/python3"]
    for c in cands:
        if not c:
            continue
        try:
            r = subprocess.run([c, "-c", "import PIL"], capture_output=True, timeout=60)
            if r.returncode == 0:
                return c
        except Exception:
            continue
    return None


def make_sheet(paths):
    os.makedirs(QA_DIR, exist_ok=True)
    py = _detect_pil_python()
    if py is None:
        raise RuntimeError(f"未找到带 PIL 的系统 python3, 无法拼装 {TAG}_sheet.jpg")
    r = subprocess.run([py, "-c", SHEET_CODE, SHEET_PATH] + list(paths), capture_output=True, text=True)
    if r.returncode != 0 or not os.path.isfile(SHEET_PATH):
        raise RuntimeError(f"PIL 拼图失败: {r.stdout}\n{r.stderr}")
    _log(f"3x2 总览图 -> {SHEET_PATH} ({os.path.getsize(SHEET_PATH) // 1024} KB)")
    return SHEET_PATH


AB_SHEET_CODE = r'''
import os
import sys
from PIL import Image, ImageDraw, ImageFont

out, tag_a, tag_b = sys.argv[1], sys.argv[2], sys.argv[3]
pairs = sys.argv[4:]                       # a1 b1 a2 b2 ...

W, H = 960, 540
PAD, HEAD = 12, 62
COLS = 2                                   # 每个对比组占 2 列 (V1 | V2)
sheet = Image.new("RGB", (COLS * W + (COLS + 1) * PAD,
                          (len(pairs) // 2) * H + (len(pairs) // 2 + 1) * PAD + HEAD), (10, 12, 18))
font = None
for cand in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
             "/System/Library/Fonts/Helvetica.ttc",
             "/Library/Fonts/Arial.ttf"):
    try:
        font = ImageFont.truetype(cand, 34)
        break
    except Exception:
        font = None
if font is None:
    font = ImageFont.load_default()
small = font
d0 = ImageDraw.Draw(sheet)
d0.text((PAD, 12), "A/B  " + tag_a.upper() + " (baseline)  vs  " + tag_b.upper() + " (current)",
        fill=(255, 214, 120), font=font)
for i in range(len(pairs) // 2):
    y = HEAD + PAD + i * (H + PAD)
    for j, (tag, p) in enumerate(((tag_a, pairs[2 * i]), (tag_b, pairs[2 * i + 1]))):
        x = PAD + j * (W + PAD)
        im = Image.open(p).convert("RGB").resize((W, H), Image.LANCZOS)
        d = ImageDraw.Draw(im)
        label = tag.upper() + "  " + os.path.basename(p).rsplit(".", 1)[0].upper()
        tw = int(d.textlength(label, font=small)) + 24
        d.rectangle([0, 0, tw, 48], fill=(10, 12, 20))
        d.text((12, 6), label, fill=(120, 220, 255) if tag == tag_a else (255, 214, 120), font=small)
        sheet.paste(im, (x, y))
sheet.save(out, quality=90)
print("ab ->", out, sheet.size)
'''


def make_ab_sheet(paths):
    """v1 vs {tag} 逐格 A/B 对照图 (仅当 keyframes/v1 基线齐全时生成)。"""
    pairs = []
    for p in paths:
        base = os.path.basename(p)
        ref = os.path.join(BASELINE_KEY_DIR, base)
        if not (os.path.isfile(ref) and os.path.getsize(ref) > 50_000):
            _log(f"A/B 对照跳过 (缺少 {BASELINE_TAG} 基线帧 {base})")
            return None
        pairs += [ref, p]
    if not pairs:
        return None
    os.makedirs(QA_DIR, exist_ok=True)
    py = _detect_pil_python()
    if py is None:
        _log("未找到带 PIL 的系统 python3, 跳过 A/B 对照图")
        return None
    r = subprocess.run([py, "-c", AB_SHEET_CODE, AB_SHEET_PATH, BASELINE_TAG, TAG] + pairs,
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.isfile(AB_SHEET_PATH):
        raise RuntimeError(f"PIL A/B 拼图失败: {r.stdout}\n{r.stderr}")
    _log(f"A/B 对照图 -> {AB_SHEET_PATH} ({os.path.getsize(AB_SHEET_PATH) // 1024} KB)")
    return AB_SHEET_PATH


# ===========================================================================
# 7. 主入口
# ===========================================================================
def main(argv=None):
    argv = list(sys.argv[sys.argv.index("--") + 1:]) if argv is None and "--" in sys.argv else list(argv or [])
    ap = argparse.ArgumentParser(description="CLOCK-DIRECTOR-06 总装")
    ap.add_argument("--tag", default="v2", help="输出标签 (keyframes/{tag}/ + output/qa_{tag}/), 默认 v2")
    ap.add_argument("--no-render", action="store_true", help="只构建 + 保存, 不渲染关键帧")
    ap.add_argument("--no-save", action="store_true", help="不保存 blend")
    ap.add_argument("--no-ab", action="store_true", help="不生成 v1/v2 A/B 对照图")
    ap.add_argument("--frames", default=",".join(str(f) for f in QA_KEYFRAMES))
    args = ap.parse_args(argv)

    if bpy is None:
        print("build_film: 纯 Python 导入 OK (需在 Blender 内运行以执行总装)")
        return 0

    _set_tag(args.tag)
    frames = [int(x) for x in args.frames.split(",") if x.strip()]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    _log(f"Blender {bpy.app.version_string} | 目标 {FS.WIDTH}x{FS.HEIGHT}@{FS.FPS}fps f{F0}..f{F1} | tag={TAG}")

    build_all(scene)

    if not args.no_save:
        os.makedirs(os.path.dirname(BLEND_PATH), exist_ok=True)
        try:
            bpy.ops.file.pack_all()
        except Exception as exc:
            _log(f"pack_all 提示: {exc}")
        bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH, compress=True)
        _log(f"blend 已保存 (pack_all + compress) -> {BLEND_PATH} ({os.path.getsize(BLEND_PATH) // 1024} KB)")

    if not args.no_render:
        outs = render_keyframes(scene, frames)
        make_sheet(outs)
        if not args.no_ab:
            make_ab_sheet(outs)

    _log("CLOCK-DIRECTOR-06 总装完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
