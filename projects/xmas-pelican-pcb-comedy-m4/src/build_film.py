#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M4-DIRECTOR-06 · 五幕电影级运镜 / 灯光情绪弧线 / Compositor 柔晕 / 总装配管线
==============================================================================

总装配顺序（严格）::

    清空场景 → CYCLES 1920x1080 30fps f1..900 AgX(Medium High Contrast)
      → mod_pelican_bike.build_pelican_bike(scene)
      → mod_workbench_press_pcb.build_workbench_press_pcb(scene)
      → acting_acts123.animate_acts123(scene, hero, stage)
      → acting_acts45.animate_acts45(scene, hero, stage)
      → Director 灯光情绪弧线（全关键帧，零 Python Driver）
      → Director 运镜（Cam_Rig + Cam_Main + Cam_Target，真实浅景深）
      → Compositor：Fog Glow 柔晕 + 极轻暗角
      → 零 FONT 文字红线检查 + 零 Driver 检查 + 6 关键帧 NDC 构图自检
      → pack_all() → 保存 _m4_comedy/xmas_pelican_m4.blend

命令行::

    blender -b --factory-startup --python build_film.py -- \
        [--no-acts] [--out PATH] [--report PATH] [--no-save] [--samples N]

* ``--no-acts``  跳过 acting_acts123/45（仅用于其余模块落盘后的分段冒烟验证）
* ``--report``   写出 6 张验收关键帧的 NDC 构图 + 灯光能量 + 相机参数 JSON
* ``--no-save``  只构建与自检，不落盘 .blend

绝对红线：全片零画面文字 / 字幕（场景内 FONT 对象数必须为 0）。
"""
import argparse
import json
import math
import os
import sys

import bpy
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import film_spec as SPEC  # noqa: E402  (frozen contract, read-only)

# --------------------------------------------------------------------------- #
# 导演常量（协调器可直接调参）
# --------------------------------------------------------------------------- #
DEFAULT_SAMPLES = 48

# 灯光基础功率（W，微缩场景 0.13m 主体；Area 轴向辐照度 E = 0.25·P/r²）
W_KEY = 7.5        # 暖白 3800K 主光
W_FILL = 1.9       # 柔和冷蓝天光补光
W_RIM = 3.5        # 轮廓金光
W_TOP = 14.0       # Act 2/3 顶部高对比投影光（投出压板矩形阴影）
W_SPARK = 1.5      # Act 3 砸地暖金电火花闪光脉冲
W_SOFT = 5.5       # Act 4 3/4 暖白柔光箱
W_GOLD = 3.6       # Act 4 沉金镜面高光补光
W_MOON = 6.5       # Act 5 深蓝夜色月光补光
W_BGWASH = 3.5     # 背景洗墙灯（松枝 / 装饰球层次）

# 导演调色：火花 / LED 透镜自发光增益（让 AgX 下保留金黄与圣诞彩色而不是过曝成纯白）
SPARK_EMIS_GAIN = 0.30
LED_EMIS_GAIN = 0.40

# 灯光颜色（线性 RGB）
COL_KEY = (1.0, 0.68, 0.38)        # 3800K 黑体 ≈ (1.0, 0.646, 0.319)，略去饱和保护白羽
COL_FILL = (0.60, 0.76, 1.00)      # 柔和冷蓝天光
COL_FILL_NIGHT = (0.05, 0.12, 0.34)  # Act 5 补光切深蓝
COL_RIM = (1.00, 0.70, 0.30)       # 轮廓金光
COL_TOP = (0.92, 0.95, 1.00)       # 顶部工业冷白
COL_SPARK = (1.00, 0.72, 0.28)     # 暖金电火花
COL_SOFT = (1.00, 0.93, 0.82)      # 摄影棚暖白
COL_GOLD = (1.00, 0.78, 0.45)      # 沉金高光
COL_MOON = (0.10, 0.22, 0.60)      # 午夜蓝月光

WORLD_WARM = (0.050, 0.036, 0.026)
WORLD_NIGHT_HEX = "#0A1633"
WORLD_NIGHT_STRENGTH = 4.0

# 镜头
CAM_SENSOR = 36.0
LENS_ACT1 = 50.0
LENS_ACT4 = 60.0
LENS_ACT5 = 50.0

# Compositor
GLARE_THRESHOLD = 1.25
GLARE_SIZE = 7
GLARE_MIX = -0.68
VIGNETTE = 0.09

# 镜头震动（f350..f364，峰值 5mm，指数衰减）
SHAKE_F0 = 350
SHAKE_F1 = 364
SHAKE_PEAK = 0.005
SHAKE_TAU = 3.5


def _srgb_hex_to_linear(hexstr):
    h = hexstr.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


WORLD_NIGHT = _srgb_hex_to_linear(WORLD_NIGHT_HEX)


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #
def _fcurves_of(id_block):
    ad = getattr(id_block, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    out = []
    try:
        out = list(act.fcurves)
    except Exception:
        out = []
    if not out:
        try:
            for layer in act.layers:
                for strip in layer.strips:
                    for cb in strip.channelbags:
                        out.extend(list(cb.fcurves))
        except Exception:
            pass
    return out


def _set_interp(id_block, interp='BEZIER', handle='AUTO_CLAMPED'):
    for fc in _fcurves_of(id_block):
        for kp in fc.keyframe_points:
            kp.interpolation = interp
            if interp == 'BEZIER':
                kp.handle_left_type = handle
                kp.handle_right_type = handle
        fc.update()


def _new_collection(scene, name):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
    if c.name not in scene.collection.children:
        try:
            scene.collection.children.link(c)
        except RuntimeError:
            pass
    return c


def _dir_from_angles(az_deg, el_deg):
    """az=0 → 相机在 -Y 侧；az<0 → 向 -X 偏；el>0 → 相机高于目标（俯视）。"""
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    return Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))


def _point_at(ob, target):
    d = Vector(target) - Vector(ob.location)
    ob.rotation_mode = 'XYZ'
    ob.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()


# --------------------------------------------------------------------------- #
# 1) 场景重置 + 渲染设置
# --------------------------------------------------------------------------- #
def _reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        import addon_utils
        addon_utils.enable("io_scene_gltf2", default_set=False)
    except Exception as exc:  # pragma: no cover
        print("[M4-DIR] glTF addon 启用警告:", exc)
    scene = bpy.context.scene
    scene.name = "M4_Film"
    return scene


def _setup_render(scene, samples=DEFAULT_SAMPLES):
    r = scene.render
    r.engine = 'CYCLES'
    r.resolution_x = SPEC.WIDTH
    r.resolution_y = SPEC.HEIGHT
    r.resolution_percentage = 100
    r.fps = SPEC.FPS
    r.fps_base = 1.0
    r.film_transparent = False
    r.use_persistent_data = True
    r.use_motion_blur = False          # 900 帧预算优先；需要时在渲染脚本里打开
    r.use_compositing = True
    r.use_sequencer = False
    r.image_settings.file_format = 'PNG'
    r.image_settings.color_mode = 'RGB'
    r.image_settings.color_depth = '8'

    scene.frame_start = SPEC.FRAME_START
    scene.frame_end = SPEC.FRAME_END
    scene.frame_set(SPEC.FRAME_START)

    vs = scene.view_settings
    vs.view_transform = 'AgX'
    for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
        try:
            vs.look = look
            break
        except Exception:
            continue
    vs.exposure = 0.0
    vs.gamma = 1.0
    try:
        scene.display_settings.display_device = 'sRGB'
    except Exception:
        pass

    c = scene.cycles
    c.device = 'GPU'
    c.samples = int(samples)
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.02
    c.use_denoising = True
    try:
        c.denoiser = 'OPENIMAGEDENOISE'
        c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
        c.denoising_prefilter = 'ACCURATE'
    except Exception:
        pass
    c.max_bounces = 8
    c.diffuse_bounces = 3
    c.glossy_bounces = 4
    c.transmission_bounces = 4
    c.transparent_max_bounces = 8
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.sample_clamp_indirect = 8.0
    print("[M4-DIR] 渲染设置：CYCLES %dx%d @%dfps f%d..%d  AgX/%s  samples=%d"
          % (r.resolution_x, r.resolution_y, r.fps, scene.frame_start, scene.frame_end,
             vs.look, c.samples))


# --------------------------------------------------------------------------- #
# 2) World（关键帧控制暖工坊 → 深午夜蓝圣诞夜）
# --------------------------------------------------------------------------- #
def _setup_world(scene):
    w = bpy.data.worlds.new("M4_World")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes.get("Background")
    if bg is None:
        bg = nt.nodes.new("ShaderNodeBackground")
        out = nt.nodes.new("ShaderNodeOutputWorld")
        nt.links.new(bg.outputs[0], out.inputs[0])
    bg.inputs[0].default_value = (*WORLD_WARM, 1.0)
    bg.inputs[1].default_value = 1.0
    return w, bg


def _key_world(bg, frame, color, strength):
    bg.inputs[0].default_value = (color[0], color[1], color[2], 1.0)
    bg.inputs[0].keyframe_insert("default_value", frame=frame)
    bg.inputs[1].default_value = float(strength)
    bg.inputs[1].keyframe_insert("default_value", frame=frame)


# --------------------------------------------------------------------------- #
# 3) 灯光
# --------------------------------------------------------------------------- #
def _add_area(name, coll, loc, target, size, energy, color, size_y=None):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.shape = 'RECTANGLE' if size_y else 'SQUARE'
    ld.size = float(size)
    if size_y:
        ld.size_y = float(size_y)
    ld.energy = float(energy)
    ld.color = color
    ob = bpy.data.objects.new(name, ld)
    coll.objects.link(ob)
    ob.location = Vector(loc)
    _point_at(ob, target)
    return ob


def _add_point(name, coll, loc, energy, color, radius=0.004):
    ld = bpy.data.lights.new(name, 'POINT')
    ld.energy = float(energy)
    ld.color = color
    ld.shadow_soft_size = float(radius)
    ob = bpy.data.objects.new(name, ld)
    coll.objects.link(ob)
    ob.location = Vector(loc)
    return ob


def _build_lights(scene):
    coll = _new_collection(scene, "Director_Lights")
    L = {}
    # Act 1 皮克斯电子工坊三点布光
    L["key"] = _add_area("LGT_Key_Warm3800K", coll, (-0.45, -0.55, 0.60), (0.0, 0.0, 0.05),
                         0.50, W_KEY, COL_KEY)
    L["fill"] = _add_area("LGT_Fill_SkyBlue", coll, (0.55, -0.50, 0.40), (0.0, 0.0, 0.04),
                          0.90, W_FILL, COL_FILL)
    L["rim"] = _add_area("LGT_Rim_Gold", coll, (0.28, 0.45, 0.40), (0.0, 0.0, 0.06),
                         0.30, W_RIM, COL_RIM)
    # Act 2/3 顶部高对比投影光：从后上方斜射，压板 ram 的矩形阴影先落在相机侧前方桌面，
    # 随压板下降（f220..f265）向后扫过并笼罩鹈鹕与单车正面 —— 真实投影，零假阴影。
    L["top"] = _add_area("LGT_Top_ShadowCaster", coll, (0.0, 0.45, 1.05), (0.0, 0.0, 0.03),
                         0.035, 0.0, COL_TOP)
    # Act 3 砸地火花闪光
    L["spark"] = _add_point("LGT_SparkFlash", coll, (0.0, -0.115, 0.030), 0.0, COL_SPARK)
    # Act 4 摄影棚柔光箱 + 沉金镜面高光（位于相机关于 PCB 法线的反射方向）
    L["soft"] = _add_area("LGT_Softbox_Act4", coll, (-0.36, -0.48, 0.55), (0.0, 0.0, 0.0),
                          0.70, 0.0, COL_SOFT)
    L["gold"] = _add_area("LGT_GoldSpec_Act4", coll, (0.29, 0.52, 0.49), (0.0, 0.0, 0.0),
                          0.40, 0.0, COL_GOLD)
    # Act 5 深蓝夜色月光
    L["moon"] = _add_area("LGT_Night_Moon", coll, (0.0, -0.35, 0.85), (0.0, 0.0, 0.0),
                          1.00, 0.0, COL_MOON)
    # 背景洗墙（松枝 / 装饰球层次）
    L["bgwash"] = _add_area("LGT_BG_Wash", coll, (0.0, 0.30, 0.75), (0.0, 0.72, 0.24),
                            1.60, W_BGWASH, (1.0, 0.80, 0.58), size_y=0.60)
    return L


# 五幕灯光情绪弧线（相对功率 0..1，全部关键帧）
LIGHT_ARC = {
    "key":     [(1, 1.00), (180, 1.00), (200, 0.45), (450, 0.45), (515, 0.45),
                (660, 0.45), (740, 0.22), (900, 0.22)],
    "fill":    [(1, 1.00), (180, 1.00), (200, 0.40), (450, 0.40), (515, 0.80),
                (660, 0.80), (740, 0.55), (900, 0.55)],
    "rim":     [(1, 1.00), (180, 1.00), (200, 0.70), (450, 0.70), (515, 0.70),
                (660, 0.70), (740, 0.35), (900, 0.35)],
    "top":     [(1, 0.00), (180, 0.00), (200, 1.00), (342, 1.00), (350, 0.50),
                (450, 0.50), (515, 0.00), (900, 0.00)],
    "soft":    [(1, 0.00), (450, 0.00), (515, 1.00), (660, 1.00), (740, 0.00), (900, 0.00)],
    "gold":    [(1, 0.00), (450, 0.00), (515, 1.00), (660, 1.00), (740, 0.08), (900, 0.08)],
    "moon":    [(1, 0.00), (660, 0.00), (740, 1.00), (900, 1.00)],
    "bgwash":  [(1, 1.00), (180, 1.00), (200, 0.35), (450, 0.35), (515, 0.80),
                (660, 0.80), (740, 0.10), (900, 0.10)],
}
SPARK_ARC = [(1, 0.0), (349, 0.0), (350, 1.00), (352, 0.80), (356, 0.30), (364, 0.10), (380, 0.0)]
WORLD_ARC = [(1, WORLD_WARM, 1.0), (180, WORLD_WARM, 1.0), (200, WORLD_WARM, 0.6),
             (450, WORLD_WARM, 0.6), (515, WORLD_WARM, 1.0), (660, WORLD_WARM, 1.0),
             (740, WORLD_NIGHT, WORLD_NIGHT_STRENGTH), (900, WORLD_NIGHT, WORLD_NIGHT_STRENGTH)]
FILL_COLOR_ARC = [(1, COL_FILL), (660, COL_FILL), (740, COL_FILL_NIGHT), (900, COL_FILL_NIGHT)]


def _key_lighting(L, bg):
    base = {"key": W_KEY, "fill": W_FILL, "rim": W_RIM, "top": W_TOP,
            "soft": W_SOFT, "gold": W_GOLD, "moon": W_MOON, "bgwash": W_BGWASH}
    for key, arc in LIGHT_ARC.items():
        ob = L[key]
        for f, k in arc:
            ob.data.energy = base[key] * k
            ob.data.keyframe_insert("energy", frame=f)
        _set_interp(ob.data)
    # 火花闪光脉冲
    sp = L["spark"]
    for f, k in SPARK_ARC:
        sp.data.energy = W_SPARK * k
        sp.data.keyframe_insert("energy", frame=f)
    _set_interp(sp.data, 'LINEAR')
    # 补光颜色：暖工坊冷蓝 → Act 5 深午夜蓝
    fl = L["fill"]
    for f, col in FILL_COLOR_ARC:
        fl.data.color = col
        fl.data.keyframe_insert("color", frame=f)
    _set_interp(fl.data)
    # World
    for f, col, st in WORLD_ARC:
        _key_world(bg, f, col, st)
    _set_interp(bg.id_data)


# --------------------------------------------------------------------------- #
# 4) 导演补充背景彩灯（红金圣诞散景，位于背景墙前低处，保证各幕构图上半有光斑）
# --------------------------------------------------------------------------- #
def _build_director_bokeh(scene):
    import random
    coll = _new_collection(scene, "Director_Bokeh")
    mat = bpy.data.materials.new("DIR_BokehBulb")
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    val = nt.nodes.new("ShaderNodeValue")
    val.name = "dir_bokeh_power"
    val.label = "dir_bokeh_power"
    val.outputs[0].default_value = 0.4
    rnd = nt.nodes.new("ShaderNodeMapRange")
    rnd.inputs["To Min"].default_value = 5.0
    rnd.inputs["To Max"].default_value = 14.0
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = 'MULTIPLY'
    nt.links.new(oi.outputs["Random"], rnd.inputs["Value"])
    nt.links.new(val.outputs[0], mul.inputs[0])
    nt.links.new(rnd.outputs[0], mul.inputs[1])
    nt.links.new(oi.outputs["Color"], em.inputs["Color"])
    nt.links.new(mul.outputs[0], em.inputs["Strength"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])

    colors = [(1.00, 0.60, 0.16), (1.00, 0.10, 0.05), (1.00, 0.42, 0.07),
              (1.00, 0.86, 0.62), (1.00, 0.10, 0.05), (1.00, 0.60, 0.16),
              (0.10, 0.85, 0.28)]
    rng = random.Random(20261226)
    bulbs = []
    for i in range(42):
        r = rng.uniform(0.0085, 0.0150)
        loc = (rng.uniform(-0.78, 0.78), rng.uniform(0.40, 0.74), rng.uniform(0.008, 0.26))
        me = bpy.data.meshes.new("DIR_BokehBulb_%02d" % i)
        import bmesh
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=r)
        bm.to_mesh(me)
        bm.free()
        for p in me.polygons:
            p.use_smooth = True
        me.materials.append(mat)
        ob = bpy.data.objects.new("DIR_BokehBulb_%02d" % i, me)
        ob.location = loc
        ob.color = (*colors[i % len(colors)], 1.0)
        coll.objects.link(ob)
        bulbs.append(ob)

    arc = [(1, 0.40), (180, 0.40), (200, 0.25), (450, 0.25), (515, 0.45),
           (660, 0.45), (740, 1.45), (900, 1.45)]
    for f, k in arc:
        val.outputs[0].default_value = k
        val.outputs[0].keyframe_insert("default_value", frame=f)
    _set_interp(nt)
    return bulbs, val


# --------------------------------------------------------------------------- #
# 4b) 导演调色：火花 / LED 自发光增益（仅在运行时材质节点树中插入增益，不改任何文件）
# --------------------------------------------------------------------------- #
def _scale_emission(mat, node_name, gain):
    nt = getattr(mat, "node_tree", None)
    if nt is None:
        return False
    val = nt.nodes.get(node_name)
    if val is None:
        return False
    links = [lk for lk in nt.links if lk.from_node == val]
    if not links:
        return False
    to_sock = links[0].to_socket
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = 'MULTIPLY'
    mul.name = "director_gain"
    mul.label = "director_gain"
    mul.inputs[1].default_value = float(gain)
    nt.links.remove(links[0])
    nt.links.new(val.outputs[0], mul.inputs[0])
    nt.links.new(mul.outputs[0], to_sock)
    return True


def _apply_director_color_grading():
    """火花 / 6 颗 LED 透镜自发光增益：保留金黄与圣诞彩色，避免 AgX 下过曝成纯白。
    acting 模块仍照常对 spark_strength / led_Dx 节点写关键帧，通道完全兼容。"""
    n = 0
    m = bpy.data.materials.get("FX_Spark")
    if m is not None and _scale_emission(m, "spark_strength", SPARK_EMIS_GAIN):
        n += 1
    for mat in bpy.data.materials:
        if not (mat.name.startswith("PCB_LED_") and mat.name.endswith("_Lens")):
            continue
        nt = getattr(mat, "node_tree", None)
        if nt is None:
            continue
        for node in nt.nodes:
            if node.type == 'VALUE' and node.name.startswith("led_"):
                if _scale_emission(mat, node.name, LED_EMIS_GAIN):
                    n += 1
                break
    print("[M4-DIR] 导演调色：自发光增益已注入 %d 个材质（spark x%.2f / LED lens x%.2f）"
          % (n, SPARK_EMIS_GAIN, LED_EMIS_GAIN))
    return n


# --------------------------------------------------------------------------- #
# 5) 相机（Cam_Rig 运镜 + Cam_Target 合焦目标 + Cam_Main 震动 / 浅景深）
# --------------------------------------------------------------------------- #
def _build_camera_rig(scene):
    coll = _new_collection(scene, "Director_Camera")
    target = bpy.data.objects.new("Cam_Target", None)
    target.empty_display_type = 'SPHERE'
    target.empty_display_size = 0.01
    coll.objects.link(target)

    rig = bpy.data.objects.new("Cam_Rig", None)
    rig.empty_display_type = 'ARROWS'
    rig.empty_display_size = 0.05
    coll.objects.link(rig)

    cd = bpy.data.cameras.new("Cam_Main")
    cd.sensor_fit = 'HORIZONTAL'
    cd.sensor_width = CAM_SENSOR
    cd.lens = LENS_ACT1
    cd.clip_start = 0.01
    cd.clip_end = 60.0
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 2.8
    cd.dof.aperture_blades = 0

    cam = bpy.data.objects.new("Cam_Main", cd)
    coll.objects.link(cam)
    cam.parent = rig
    con = cam.constraints.new('TRACK_TO')
    con.name = "Track_Cam_Target"
    con.target = target
    con.track_axis = 'TRACK_NEGATIVE_Z'
    con.up_axis = 'UP_Y'

    scene.camera = cam
    return rig, cam, target


def _bbox_points(objs, dg, clip=None, max_per_obj=400):
    pts = []
    for ob in objs:
        if ob is None or getattr(ob, "type", "") != 'MESH':
            continue
        try:
            oe = ob.evaluated_get(dg)
            me = oe.to_mesh()
        except Exception:
            continue
        try:
            mw = oe.matrix_world
            n = len(me.vertices)
            if n == 0:
                continue
            step = max(1, n // max_per_obj)
            for i in range(0, n, step):
                p = mw @ me.vertices[i].co
                if clip is not None:
                    lo, hi = clip
                    if not (lo[0] <= p.x <= hi[0] and lo[1] <= p.y <= hi[1]
                            and lo[2] <= p.z <= hi[2]):
                        continue
                pts.append(p.copy())
        finally:
            try:
                oe.to_mesh_clear()
            except Exception:
                pass
    return pts


def _bbox_dense(objs, dg, clip=None, n=18):
    """对顶点数极少的细长体（如光束锥只有两圈顶点）沿世界 AABB 最长轴插值加密采样。"""
    base = _bbox_points(objs, dg, clip=None, max_per_obj=1000000)
    if not base:
        return []
    lo = Vector((min(p.x for p in base), min(p.y for p in base), min(p.z for p in base)))
    hi = Vector((max(p.x for p in base), max(p.y for p in base), max(p.z for p in base)))
    size = hi - lo
    axis = max(range(3), key=lambda i: size[i])
    others = [i for i in range(3) if i != axis]
    pts = []
    for k in range(n + 1):
        t = k / float(n)
        for a in (0, 1):
            for b in (0, 1):
                c = [0.0, 0.0, 0.0]
                c[axis] = lo[axis] + size[axis] * t
                c[others[0]] = hi[others[0]] if a else lo[others[0]]
                c[others[1]] = hi[others[1]] if b else lo[others[1]]
                p = Vector(c)
                if clip is not None:
                    cl, ch = clip
                    if not (cl[0] <= p.x <= ch[0] and cl[1] <= p.y <= ch[1]
                            and cl[2] <= p.z <= ch[2]):
                        continue
                pts.append(p)
    return pts


def _ndc_of(scene, cam, pts):
    xs, ys = [], []
    for p in pts:
        v = world_to_camera_view(scene, cam, p)
        xs.append(v.x)
        ys.append(v.y)
    if not xs:
        return None
    return (min(xs), max(xs), min(ys), max(ys))


def _fit_distance(scene, rig, cam, target, pts, aim, dirv, lens,
                  fill=None, margin=0.07, d_range=(0.12, 4.0),
                  guard_pts=None, guard_margin=0.03):
    """解析求相机距离：fill 给定 → 主体 NDC 宽度占比；否则取主体刚好完整入画的最短距离。
    guard_pts（次要主体，如飞溅火花）仅保证落在 [guard_margin, 1-guard_margin] 内。"""
    def measure(d):
        rig.location = Vector(aim) + dirv * d
        target.location = Vector(aim)
        cam.data.lens = lens
        bpy.context.view_layer.update()
        return _ndc_of(scene, cam, pts)

    def inside(b):
        return (b is not None and b[0] >= margin and b[1] <= 1.0 - margin
                and b[2] >= margin and b[3] <= 1.0 - margin)

    def guard_ok(d):
        if not guard_pts:
            return True
        rig.location = Vector(aim) + dirv * d
        target.location = Vector(aim)
        cam.data.lens = lens
        bpy.context.view_layer.update()
        g = _ndc_of(scene, cam, guard_pts)
        return (g is not None and g[0] >= guard_margin and g[1] <= 1.0 - guard_margin
                and g[2] >= guard_margin and g[3] <= 1.0 - guard_margin)

    lo, hi = d_range
    if fill is not None:
        for _ in range(44):
            mid = 0.5 * (lo + hi)
            b = measure(mid)
            if b is None:
                lo = mid
                continue
            if (b[1] - b[0]) > fill:
                lo = mid
            else:
                hi = mid
        d = 0.5 * (lo + hi)
        for _ in range(60):
            if inside(measure(d)):
                break
            d *= 1.02
    else:
        if not inside(measure(hi)):
            d = hi
        else:
            for _ in range(44):
                mid = 0.5 * (lo + hi)
                if inside(measure(mid)):
                    hi = mid
                else:
                    lo = mid
            d = hi

    d_fit = d
    for _ in range(80):
        if guard_ok(d):
            break
        d *= 1.015
    if d > d_fit * 1.6:
        print("[M4-DIR][WARN] guard 约束使距离从 %.4f 放大到 %.4f，已回退到 1.6x"
              % (d_fit, d))
        d = d_fit * 1.6
    return d


def _subject_points(ctx, dg, spec):
    pts = []
    for key, clip in spec:
        item = ctx.get(key)
        if item is None:
            continue
        if key == "leds":
            pts.extend(Vector(a) for a in item)
        elif key == "beam":
            pts.extend(_bbox_dense(item, dg, clip=clip))
        else:
            pts.extend(_bbox_points(item, dg, clip=clip))
    return pts


def _aim_from_points(pts, bias=(0.0, 0.0, 0.0)):
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    return Vector(((min(xs) + max(xs)) / 2.0 + bias[0],
                   (min(ys) + max(ys)) / 2.0 + bias[1],
                   (min(zs) + max(zs)) / 2.0 + bias[2])), (min(zs), max(zs))


# 主体点集裁剪框（世界坐标）
CLIP_FX = ((-0.22, -0.20, -0.01), (0.22, 0.20, 0.13))      # 压板四周飞溅件
CLIP_SPARK = ((-0.30, -0.28, -0.01), (0.30, 0.28, 0.16))   # 四射电火花（仅作安全区卫戍）
CLIP_USBC = ((-0.125, -0.125, -0.01), (0.10, 0.10, 0.05))   # USB-C 线缆前段（含插头）
CLIP_BEAM = ((-0.10, -0.10, -0.01), (0.160, 0.10, 0.09))    # 前大灯光束前段


def _camera_shots():
    """镜头表；kind: fit（解析求距离）/ follow（跟拍 hero）/ closeup（臭屁笑特写）。
    ref=(frame, scale) → 复用已解出的参考帧距离 × scale，保证相邻镜头平滑不抖。"""
    S = []

    def add(frame, kind, az, el, lens, fstop, subjects=None, fill=None, margin=0.07,
            dist=None, bias=(0.0, 0.0, 0.0), ref=None, guard=None):
        S.append(dict(frame=frame, kind=kind, az=az, el=el, lens=lens, fstop=fstop,
                      subjects=subjects or [], fill=fill, margin=margin, dist=dist,
                      bias=bias, ref=ref, guard=guard or []))

    # ---------------- Act 1（f1–180）：低机位略斜侧面横向跟拍 + wheelie + 臭屁笑特写
    for f in range(1, 69, 6):
        add(f, "follow", -12.0, 3.0, LENS_ACT1, 2.8, dist=0.60)
    add(75, "follow", -12.0, 3.0, LENS_ACT1, 2.8, dist=0.58)
    add(90, "fit", -12.0, 3.0, LENS_ACT1, 2.8,
        subjects=[("hero", None)], margin=0.15, bias=(0.0, 0.0, 0.012))  # ★验收帧 f90
    add(105, "follow", -12.0, 3.0, LENS_ACT1, 2.8, dist=0.52)
    add(122, "follow", -12.0, 3.0, LENS_ACT1, 2.8, dist=0.50)
    add(145, "closeup", -16.0, 2.0, LENS_ACT1, 2.4, dist=0.27)        # 臭屁得意笑特写
    add(180, "follow", -12.0, 2.0, LENS_ACT1, 2.8, dist=0.50)

    # ---------------- Act 2（f181–330）：骤暗 + 微仰角把压板与鹈鹕完整同框
    add(181, "follow", -12.0, 2.0, LENS_ACT1, 2.8, dist=0.50)
    add(205, "fit", -11.0, -2.0, LENS_ACT1, 2.8,
        subjects=[("hero", None)], margin=0.12)
    add(260, "fit", -10.0, -5.0, LENS_ACT1, 2.8,
        subjects=[("hero", None), ("press", None)], margin=0.06)      # ★验收帧 f260
    add(315, "fit", -10.0, -5.0, LENS_ACT1, 2.8,
        subjects=[("hero", None), ("press", None)], margin=0.06, ref=(260, 0.94))
    add(330, "fit", -10.0, -5.0, LENS_ACT1, 2.8,
        subjects=[("hero", None), ("press", None)], margin=0.06, ref=(260, 0.95))
    add(342, "fit", -10.0, -4.0, LENS_ACT1, 2.8,
        subjects=[("hero", None), ("press", None)], margin=0.06, ref=(260, 0.97))  # 0.4s 气口

    # ---------------- Act 3（f331–450）：砸地 + 冲击微震 + 飞溅 / 火花 / 松香烟
    add(350, "fit", -11.0, 4.0, LENS_ACT1, 2.8,
        subjects=[("press", None)], margin=0.14, bias=(0.0, 0.0, 0.03))
    add(370, "fit", -13.0, 10.0, LENS_ACT1, 2.8,
        subjects=[("press", None), ("fx", CLIP_FX)], margin=0.07,
        guard=[("sparks", CLIP_SPARK), ("smokes", None)])             # ★验收帧 f370
    add(450, "fit", -13.0, 11.0, LENS_ACT1, 2.8,
        subjects=[("press", None)], margin=0.07, ref=(370, 0.96))

    # ---------------- Act 4（f451–660）：压板升起 → 3/4 俯视微距推近真 PCB
    add(451, "fit", -13.0, 11.0, LENS_ACT1, 2.8,
        subjects=[("press", None)], margin=0.07, ref=(370, 0.96))
    add(515, "fit", -30.0, 30.0, 55.0, 5.6,
        subjects=[("pcb", None)], margin=0.15)
    add(540, "fit", -35.0, 38.0, LENS_ACT4, 16.0,
        subjects=[("pcb", None)], fill=0.61, margin=0.06)             # ★验收帧 f540
    add(660, "fit", -35.0, 38.0, LENS_ACT4, 16.0,
        subjects=[("pcb", None)], fill=0.66, margin=0.05)

    # ---------------- Act 5（f661–900）：深蓝圣诞夜 + USB-C 插入 + LED 点亮微幅环绕
    add(661, "fit", -35.0, 38.0, LENS_ACT4, 16.0,
        subjects=[("pcb", None)], fill=0.66, margin=0.05)
    add(740, "fit", -18.0, 32.0, LENS_ACT5, 11.0,
        subjects=[("pcb", None), ("usbc", CLIP_USBC)], margin=0.08)    # ★验收帧 f740
    add(780, "fit", -25.0, 17.0, LENS_ACT5, 4.0,
        subjects=[("pcb", None), ("usbc", CLIP_USBC), ("beam", CLIP_BEAM),
                  ("cap", None), ("leds", None)], margin=0.09)
    add(860, "fit", -24.0, 12.0, LENS_ACT5, 2.8,
        subjects=[("pcb", None), ("usbc", CLIP_USBC), ("beam", CLIP_BEAM),
                  ("cap", None), ("leds", None)], margin=0.08)        # ★验收帧 f860
    add(900, "fit", -19.0, 13.0, LENS_ACT5, 2.8,
        subjects=[("pcb", None), ("usbc", CLIP_USBC), ("beam", CLIP_BEAM),
                  ("cap", None), ("leds", None)], margin=0.08)
    return S


def _plan_and_key_camera(scene, hero, stage, rig, cam, target):
    parts = stage.get("press_parts", {})
    press_core = [parts.get("ram"), parts.get("band"), parts.get("flange")]
    press_core += list(parts.get("bolts", []) or [])
    press_core = [o for o in press_core if o is not None]

    ctx = {
        "hero": [o for o in hero["meshes"] if o.type == 'MESH'],
        "press": press_core,
        "pcb": list(stage.get("pcb_meshes", [])),
        "fx": list(stage.get("smd_bouncers", [])) + list(stage.get("solder_bouncers", [])),
        "sparks": list(stage.get("sparks", [])),
        "smokes": list(stage.get("smokes", [])),
        "usbc": [stage.get("usbc_cable")] if stage.get("usbc_cable") else [],
        "beam": [o for o in stage.get("led_fx_objects", []) if o.name.startswith("FX_HeadlightBeam")],
        "cap": [stage.get("ldr_cap")] if stage.get("ldr_cap") else [],
        "leds": [tuple(a) for a in (stage.get("led_anchors") or {}).values()],
    }

    plan = []
    for shot in _camera_shots():
        f = shot["frame"]
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        bpy.context.view_layer.update()

        dirv = _dir_from_angles(shot["az"], shot["el"])
        lens = shot["lens"]
        if shot["kind"] == "fit":
            pts = _subject_points(ctx, dg, shot["subjects"])
            if not pts:
                print("[M4-DIR][WARN] f%d 主体点集为空，退回固定机位" % f)
                aim = Vector((0.0, 0.0, 0.05))
                d = 0.6
            else:
                aim, _ = _aim_from_points(pts, shot["bias"])
                ref = shot.get("ref")
                base = None
                if ref:
                    base = next((k for k in plan if k["frame"] == ref[0]), None)
                if base is not None:
                    d = base["dist"] * ref[1]
                else:
                    guard_pts = _subject_points(ctx, dg, shot.get("guard") or [])
                    d = _fit_distance(scene, rig, cam, target, pts, aim, dirv, lens,
                                      fill=shot["fill"], margin=shot["margin"],
                                      guard_pts=guard_pts or None)
        elif shot["kind"] in ("follow", "closeup"):
            pts = _bbox_points(ctx["hero"], dg)
            if not pts:
                aim = Vector((0.0, 0.0, 0.06))
            else:
                aim, (zmin, zmax) = _aim_from_points(pts)
                if shot["kind"] == "closeup":
                    aim = Vector((aim.x + 0.006, aim.y, zmax - 0.024))
            d = shot["dist"]
        else:
            raise ValueError(shot["kind"])

        pos = aim + dirv * d
        plan.append(dict(frame=f, aim=tuple(aim), pos=tuple(pos), lens=lens,
                         fstop=shot["fstop"], dist=d, az=shot["az"], el=shot["el"],
                         kind=shot["kind"]))
        print("[M4-DIR] 镜头 f%-4d %-8s az=%+6.1f el=%+5.1f lens=%4.1f dist=%.4f "
              "aim=(%.4f, %.4f, %.4f)" % (f, shot["kind"], shot["az"], shot["el"], lens, d,
                                           aim.x, aim.y, aim.z))

    # 写关键帧
    for k in plan:
        rig.location = k["pos"]
        rig.keyframe_insert("location", frame=k["frame"])
        target.location = k["aim"]
        target.keyframe_insert("location", frame=k["frame"])
        cam.data.lens = k["lens"]
        cam.data.keyframe_insert("lens", frame=k["frame"])
        cam.data.dof.aperture_fstop = k["fstop"]
        cam.data.dof.keyframe_insert("aperture_fstop", frame=k["frame"])
    _set_interp(rig)
    _set_interp(target)
    _set_interp(cam.data)

    # 冲击微震（Cam_Main 相对 Cam_Rig 的局部位移，逐帧 LINEAR）
    cam.location = (0.0, 0.0, 0.0)
    cam.keyframe_insert("location", frame=SHAKE_F0 - 1)
    peak = 0.0
    for f in range(SHAKE_F0, SHAKE_F1 + 1):
        k = f - SHAKE_F0
        amp = SHAKE_PEAK * math.exp(-k / SHAKE_TAU)
        sgn = 1.0 if (k % 2 == 0) else -1.0
        cam.location = (amp * 0.35 * sgn, 0.0, amp * sgn)
        cam.keyframe_insert("location", frame=f)
        peak = max(peak, math.hypot(cam.location.x, cam.location.z))
    cam.location = (0.0, 0.0, 0.0)
    cam.keyframe_insert("location", frame=SHAKE_F1 + 1)
    _set_interp(cam, 'LINEAR')
    print("[M4-DIR] 镜头震动 f%d..f%d 峰值位移 %.2f mm（指数衰减 tau=%.1f 帧）"
          % (SHAKE_F0, SHAKE_F1, peak * 1000.0, SHAKE_TAU))
    return plan, ctx, peak


# --------------------------------------------------------------------------- #
# 6) Compositor：Fog Glow 电影暖光柔晕 + 极轻暗角（兼容 4.2 / 4.3 / 4.5）
# --------------------------------------------------------------------------- #
def _try_set(obj, attr, value):
    try:
        setattr(obj, attr, value)
        return True
    except Exception:
        return False


def _try_input(node, names, value):
    for n in names:
        try:
            sock = node.inputs[n]
        except Exception:
            continue
        try:
            sock.default_value = value
            return True
        except Exception:
            continue
    return False


def _setup_compositor(scene):
    scene.use_nodes = True
    nt = getattr(scene, "node_tree", None)
    if nt is None:                                   # Blender 5.0+ 兜底
        nt = bpy.data.node_groups.new("M4_Compositor", "CompositorNodeTree")
        scene.compositing_node_group = nt
    N, Lk = nt.nodes, nt.links
    N.clear()

    rl = N.new("CompositorNodeRLayers")
    rl.location = (-600, 0)

    glare = N.new("CompositorNodeGlare")
    glare.name = "M4_FogGlow"
    glare.location = (-320, 0)
    _try_set(glare, "glare_type", 'FOG_GLOW')
    _try_set(glare, "quality", 'HIGH')
    _try_set(glare, "threshold", GLARE_THRESHOLD)
    _try_set(glare, "size", GLARE_SIZE)
    _try_set(glare, "mix", GLARE_MIX)
    # Blender 4.4+ 输入插槽式
    _try_input(glare, ("Threshold", "Highlights Threshold"), GLARE_THRESHOLD)
    _try_input(glare, ("Strength",), (GLARE_MIX + 1.0) * 0.5)
    _try_input(glare, ("Size",), 0.5)
    Lk.new(rl.outputs["Image"], glare.inputs["Image"])

    last = glare.outputs["Image"]
    vignette_ok = False
    try:
        mask = N.new("CompositorNodeEllipseMask")
        mask.name = "M4_VignetteMask"
        mask.location = (-320, -340)
        if not _try_set(mask, "width", 0.92):
            _try_input(mask, ("Size",), (0.92, 0.92))
        _try_set(mask, "height", 0.92)
        blur = N.new("CompositorNodeBlur")
        blur.name = "M4_VignetteBlur"
        blur.location = (-100, -340)
        _try_set(blur, "filter_type", 'FAST_GAUSS')
        if not _try_set(blur, "use_relative", True):
            _try_input(blur, ("Relative",), True)
        if not _try_set(blur, "factor_x", 30.0):
            _try_input(blur, ("Size",), (576.0, 324.0))
        _try_set(blur, "factor_y", 30.0)
        mix = N.new("CompositorNodeMixRGB")
        mix.name = "M4_VignetteMix"
        mix.location = (140, 0)
        _try_set(mix, "blend_type", 'MULTIPLY')
        mix.inputs[0].default_value = VIGNETTE
        Lk.new(mask.outputs[0], blur.inputs[0])
        Lk.new(last, mix.inputs[1])
        Lk.new(blur.outputs[0], mix.inputs[2])
        last = mix.outputs[0]
        vignette_ok = True
    except Exception as exc:  # pragma: no cover
        print("[M4-DIR][WARN] 暗角节点构造失败，仅保留 Fog Glow:", exc)

    try:
        comp = N.new("CompositorNodeComposite")
    except Exception:                                # Blender 5.0+
        comp = N.new("NodeGroupOutput")
        nt.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    comp.location = (400, 0)
    Lk.new(last, comp.inputs[0])
    print("[M4-DIR] Compositor：Fog Glow(threshold=%.2f, size=%d, mix=%.2f) + 暗角 %.2f (%s)"
          % (GLARE_THRESHOLD, GLARE_SIZE, GLARE_MIX, VIGNETTE,
             "OK" if vignette_ok else "SKIPPED"))
    return vignette_ok


# --------------------------------------------------------------------------- #
# 7) 红线检查
# --------------------------------------------------------------------------- #
def _assert_zero_text(scene):
    fonts = [o.name for o in bpy.data.objects if o.type == 'FONT']
    text_curves = [c.name for c in bpy.data.curves if isinstance(c, bpy.types.TextCurve)]
    strips = []
    se = getattr(scene, "sequence_editor", None)
    if se is not None:
        coll = getattr(se, "strips", None)
        if coll is None:
            coll = getattr(se, "sequences", None)
        if coll is not None:
            strips = [s.name for s in coll if getattr(s, "type", "") == 'TEXT']
    if fonts or text_curves or strips:
        raise RuntimeError("零文字红线违规：FONT 对象 %s / 文字曲线 %s / 字幕条 %s"
                           % (fonts, text_curves, strips))
    print("[M4-DIR] 零画面文字红线 ✓（FONT 对象 0 / TextCurve 0 / 字幕条 0）")
    return 0


def _count_drivers():
    n = 0
    pools = (bpy.data.objects, bpy.data.materials, bpy.data.lights, bpy.data.cameras,
             bpy.data.worlds, bpy.data.node_groups, bpy.data.meshes, bpy.data.images,
             bpy.data.scenes)
    for pool in pools:
        for idb in pool:
            ad = getattr(idb, "animation_data", None)
            if ad is not None and ad.drivers:
                n += len(ad.drivers)
            nt = getattr(idb, "node_tree", None)
            if nt is not None and nt.animation_data is not None and nt.animation_data.drivers:
                n += len(nt.animation_data.drivers)
    return n


# --------------------------------------------------------------------------- #
# 8) 6 张验收关键帧 NDC 构图自检
# --------------------------------------------------------------------------- #
def _composition_report(scene, cam, ctx):
    subjects = {
        90: [("hero", None)],
        260: [("hero", None), ("press", None)],
        370: [("press", None), ("fx", CLIP_FX), ("sparks", CLIP_SPARK), ("smokes", None)],
        540: [("pcb", None)],
        740: [("pcb", None), ("usbc", CLIP_USBC)],
        860: [("pcb", None), ("usbc", CLIP_USBC), ("beam", CLIP_BEAM),
              ("cap", None), ("leds", None)],
    }
    rep = {}
    ok = True
    for f in SPEC.QA_KEYFRAMES:
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        bpy.context.view_layer.update()
        rec = {"camera_loc": [round(v, 5) for v in cam.matrix_world.translation],
               "lens": round(cam.data.lens, 2),
               "fstop": round(cam.data.dof.aperture_fstop, 2),
               "subjects": {}}
        for key, clip in subjects[f]:
            pts = _subject_points(ctx, dg, [(key, clip)])
            b = _ndc_of(scene, cam, pts)
            if b is None:
                continue
            inside = (b[0] >= 0.03 and b[1] <= 0.97 and b[2] >= 0.03 and b[3] <= 0.97)
            rec["subjects"][key] = {"ndc_x": [round(b[0], 4), round(b[1], 4)],
                                    "ndc_y": [round(b[2], 4), round(b[3], 4)],
                                    "width_frac": round(b[1] - b[0], 4),
                                    "inside_safe": bool(inside)}
            ok = ok and inside
        rep[str(f)] = rec
        print("[M4-DIR] f%-4d lens=%.0f f/%.1f  %s" % (
            f, cam.data.lens, cam.data.dof.aperture_fstop,
            "  ".join("%s x[%.3f,%.3f] y[%.3f,%.3f]%s"
                      % (k, v["ndc_x"][0], v["ndc_x"][1], v["ndc_y"][0], v["ndc_y"][1],
                         "" if v["inside_safe"] else "  <<OUT OF SAFE AREA>>")
                      for k, v in rec["subjects"].items())))
    scene.frame_set(SPEC.FRAME_START)
    return rep, ok


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def _parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    p = argparse.ArgumentParser(prog="build_film.py")
    p.add_argument("--no-acts", action="store_true", help="跳过 acting_acts123/45（分段冒烟）")
    p.add_argument("--out", default=SPEC.BLEND_PATH)
    p.add_argument("--report", default="")
    p.add_argument("--no-save", action="store_true")
    p.add_argument("--samples", type=int, default=DEFAULT_SAMPLES)
    return p.parse_args(argv)


def main():
    args = _parse_args()
    scene = _reset_scene()
    _setup_render(scene, args.samples)

    import mod_pelican_bike
    import mod_workbench_press_pcb

    hero_assets = mod_pelican_bike.build_pelican_bike(scene)
    stage_assets = mod_workbench_press_pcb.build_workbench_press_pcb(scene)
    print("[M4-DIR] 资产构建完成：hero meshes=%d, pcb meshes=%d"
          % (len(hero_assets["meshes"]), len(stage_assets.get("pcb_meshes", []))))

    if args.no_acts:
        print("[M4-DIR][WARN] --no-acts：跳过 acting_acts123 / acting_acts45")
    else:
        try:
            import acting_acts123
            import acting_acts45
        except ImportError as exc:
            raise RuntimeError("acting_acts123.py / acting_acts45.py 尚未落盘，无法总装；"
                               "分段验证请加 --no-acts") from exc
        acting_acts123.animate_acts123(scene, hero_assets, stage_assets)
        acting_acts45.animate_acts45(scene, hero_assets, stage_assets)
        print("[M4-DIR] 五幕表演关键帧写入完成")

    world, bg = _setup_world(scene)
    lights = _build_lights(scene)
    _key_lighting(lights, bg)
    _build_director_bokeh(scene)
    _apply_director_color_grading()

    rig, cam, target = _build_camera_rig(scene)
    plan, ctx, shake_peak = _plan_and_key_camera(scene, hero_assets, stage_assets, rig, cam, target)

    _setup_compositor(scene)

    fonts = _assert_zero_text(scene)
    drivers = _count_drivers()
    print("[M4-DIR] Python Driver 数量 = %d（要求 0）" % drivers)

    comp_rep, comp_ok = _composition_report(scene, cam, ctx)

    report = {
        "blend": args.out,
        "resolution": [SPEC.WIDTH, SPEC.HEIGHT],
        "fps": SPEC.FPS,
        "frames": [SPEC.FRAME_START, SPEC.FRAME_END],
        "view_transform": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
        "font_objects": fonts,
        "python_drivers": drivers,
        "shake_peak_mm": round(shake_peak * 1000.0, 3),
        "camera_plan": [
            {"frame": k["frame"], "kind": k["kind"], "az": k["az"], "el": k["el"],
             "lens": k["lens"], "fstop": k["fstop"], "dist": round(k["dist"], 5),
             "pos": [round(v, 5) for v in k["pos"]], "aim": [round(v, 5) for v in k["aim"]]}
            for k in plan],
        "light_arc": {k: v for k, v in LIGHT_ARC.items()},
        "qa_composition": comp_rep,
        "qa_all_inside_safe": bool(comp_ok),
    }
    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print("[M4-DIR] 构图 / 灯光报告 → %s" % args.report)

    if not args.no_save:
        out = os.path.abspath(args.out)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        try:
            bpy.ops.file.pack_all()
        except Exception as exc:
            print("[M4-DIR][WARN] pack_all:", exc)
        bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
        print("[M4-DIR] 已打包保存 → %s" % out)

    if not comp_ok:
        raise RuntimeError("6 张验收关键帧存在主体出画（见上方 NDC 报告）")
    return report


if __name__ == "__main__":
    main()
