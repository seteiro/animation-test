# -*- coding: utf-8 -*-
"""
mod_room.py — 《圣诞老人的百年玩具工坊》房间建筑模块 (Blender 4.3, 单位: 米, Z 向上)

导出:
    build_room(scene) -> dict

创建两个 Collection:
    'Room_Architecture' : 胡桃木地板 / 原木墙板 / 天花板斜木梁 / 踢脚线与护墙板 /
                          左侧石砌拱形大壁炉 / 北墙结霜格子拱窗
    'Outdoor_Snow'      : 窗外雪夜松林 (雪丘陵 + 实例化覆雪冷杉 + 飘落雪花 + 冷蓝月光)

所有材质均为程序化节点, 节点输入名按 Blender 4.3 的 Principled BSDF 规范
('Subsurface Weight' / 'Coat Weight' / 'Emission Color' / 'Emission Strength' ...)。

自测 (纯 CPU, 不渲染, 不启用 GPU):
    /Applications/Blender.app/Contents/MacOS/Blender --background --python src/mod_room.py
"""
import os
import sys
import math
import random

import bpy
import bmesh
from mathutils import Vector, Matrix
from mathutils import noise as mnoise

_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from world_spec import (  # noqa: E402
    ROOM, FIREPLACE, WINDOW, FPS, FRAMES, ensure_collection, link_obj, set_smooth,
)

# ----------------------------------------------------------------------------
#  常量
# ----------------------------------------------------------------------------
WALL_T = 0.18                 # 结构墙厚 (向外)
PLANK_T = 0.04                # 原木墙板厚度 (向室内凸出)
ROW_H = 0.22                  # 原木墙板行高

WIN_A = WINDOW["w"] / 2.0     # 窗半宽 0.925
WIN_B = 0.55                  # 窗拱高
WIN_SPRING = WINDOW["z_top"] - WIN_B   # 拱起拱线 2.10

FIRE_HALF_W = 0.48            # 炉膛开口半宽
FIRE_SPRING = 0.52            # 炉膛起拱线
FIRE_APEX = FIRE_SPRING + FIRE_HALF_W  # 炉膛拱顶 1.00

FP_WALL_X0 = FIREPLACE["cx"] - 0.66     # 北墙上壁炉开口 (被壁炉体遮挡)
FP_WALL_X1 = FIREPLACE["cx"] + 0.66
FP_WALL_Z = 1.20

SNOWFLAKE_COUNT = 340
TREE_COUNT = 22

NODE_WARNINGS = []            # 节点兼容性告警 (自测时必须为空)

BOX_FACES = ((0, 2, 6, 4), (1, 5, 7, 3), (0, 4, 5, 1), (2, 3, 7, 6), (0, 1, 3, 2), (4, 6, 7, 5))


def _warn(msg):
    NODE_WARNINGS.append(str(msg))


def _seed(text):
    return sum((i + 1) * ord(c) for i, c in enumerate(str(text)))


# ----------------------------------------------------------------------------
#  节点小工具 (全部按 Blender 4.3 的 socket 名称访问, 缺失即告警)
# ----------------------------------------------------------------------------
def new_material(name):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, m.node_tree


def N(nt, idname, loc=(0.0, 0.0), **props):
    node = nt.nodes.new(idname)
    node.location = loc
    for k, v in props.items():
        try:
            setattr(node, k, v)
        except Exception as e:  # pragma: no cover
            _warn("节点属性 %s.%s=%r 设置失败: %s" % (idname, k, v, e))
    return node


def S(node, name, value):
    sock = node.inputs.get(name)
    if sock is None:
        _warn("节点 %s 缺少输入 '%s'" % (node.bl_idname, name))
        return None
    try:
        sock.default_value = value
    except Exception as e:  # pragma: no cover
        _warn("设置 %s.%s=%r 失败: %s" % (node.bl_idname, name, value, e))
    return sock


def LK(nt, src, node, name):
    if src is None:
        return None
    sock = node.inputs.get(name)
    if sock is None:
        _warn("节点 %s 缺少输入 '%s'" % (node.bl_idname, name))
        return None
    nt.links.new(src, sock)
    return sock


def _set_or_link(nt, sock, v):
    if v is None:
        return
    if isinstance(v, bpy.types.NodeSocket):
        nt.links.new(v, sock)
    else:
        sock.default_value = v


def MATH(nt, op, a, b=None, c=None, loc=(0.0, 0.0), clamp=False):
    n = N(nt, "ShaderNodeMath", loc, operation=op)
    n.use_clamp = clamp
    for i, v in enumerate((a, b, c)):
        if v is None:
            continue
        _set_or_link(nt, n.inputs[i], float(v) if isinstance(v, (int, float)) else v)
    return n.outputs[0]


def MIXC(nt, blend, fac, a, b, loc=(0.0, 0.0)):
    """颜色混合 (ShaderNodeMix, data_type='RGBA' -> 输入 0/6/7, 输出 2)。"""
    n = N(nt, "ShaderNodeMix", loc, data_type="RGBA", blend_type=blend)
    n.clamp_factor = True
    _set_or_link(nt, n.inputs[0], fac)
    _set_or_link(nt, n.inputs[6], a)
    _set_or_link(nt, n.inputs[7], b)
    return n.outputs[2]


def MIXF(nt, fac, a, b, loc=(0.0, 0.0)):
    """浮点混合 (data_type='FLOAT' -> 输入 0/2/3, 输出 0)。"""
    n = N(nt, "ShaderNodeMix", loc, data_type="FLOAT")
    n.clamp_factor = True
    _set_or_link(nt, n.inputs[0], fac)
    _set_or_link(nt, n.inputs[2], a)
    _set_or_link(nt, n.inputs[3], b)
    return n.outputs[0]


def RAMP(nt, fac, stops, loc=(0.0, 0.0), interp="LINEAR"):
    n = N(nt, "ShaderNodeValToRGB", loc)
    cr = n.color_ramp
    cr.interpolation = interp
    stops = sorted(stops, key=lambda s: s[0])
    while len(cr.elements) < len(stops):
        cr.elements.new(stops[len(cr.elements)][0])
    for el, (p, c) in zip(cr.elements, stops):
        el.position = p
        el.color = c
    _set_or_link(nt, n.inputs[0], fac)
    return n


def MAPRANGE(nt, value, fmin, fmax, tmin, tmax, loc=(0.0, 0.0), interp="LINEAR"):
    n = N(nt, "ShaderNodeMapRange", loc)
    try:
        n.interpolation_type = interp
    except Exception as e:  # pragma: no cover
        _warn("MapRange interpolation_type=%s 失败: %s" % (interp, e))
    S(n, "From Min", fmin)
    S(n, "From Max", fmax)
    S(n, "To Min", tmin)
    S(n, "To Max", tmax)
    LK(nt, value, n, "Value")
    return n.outputs[0]


def BUMP(nt, height, strength, distance=0.01, loc=(0.0, 0.0)):
    n = N(nt, "ShaderNodeBump", loc)
    S(n, "Strength", strength)
    S(n, "Distance", distance)
    LK(nt, height, n, "Height")
    return n.outputs[0]


def _principled(nt, loc=(600.0, 0.0)):
    out = N(nt, "ShaderNodeOutputMaterial", (loc[0] + 320.0, loc[1]))
    bsdf = N(nt, "ShaderNodeBsdfPrincipled", loc)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return bsdf, out


def _safe_mat_settings(mat, blend=False):
    for attr, val in (("blend_method", "BLEND" if blend else "OPAQUE"),
                      ("surface_render_method", "BLENDED" if blend else "DITHERED"),
                      ("use_backface_culling", False),
                      ("use_transparent_shadow", True)):
        try:
            setattr(mat, attr, val)
        except Exception:
            pass


# ----------------------------------------------------------------------------
#  动画小工具 (legacy action API, Blender 4.3 可用)
# ----------------------------------------------------------------------------
def add_fcurve(idblock, data_path, index, points, interp="BEZIER", cyclic=True, action_name=None):
    if idblock.animation_data is None:
        idblock.animation_data_create()
    act = idblock.animation_data.action
    if act is None:
        act = bpy.data.actions.new(action_name or (idblock.name + "_Action"))
        idblock.animation_data.action = act
    fc = act.fcurves.new(data_path, index=index)
    fc.keyframe_points.add(len(points))
    for kp, (f, v) in zip(fc.keyframe_points, points):
        kp.co = (float(f), float(v))
        kp.interpolation = interp
        if interp == "BEZIER":
            kp.handle_left_type = "AUTO_CLAMPED"
            kp.handle_right_type = "AUTO_CLAMPED"
    fc.update()
    if cyclic:
        fc.modifiers.new("CYCLES")
    return fc


def loop_phase(frame):
    """1..240 帧严格循环的相位 (frame 1 与 frame 240 取相同值)。"""
    return (frame - 1.0) / (FRAMES - 1.0) * 2.0 * math.pi


# ----------------------------------------------------------------------------
#  材质
# ----------------------------------------------------------------------------
def make_wood_material(name, dark, light, grain_axis="X", ring_scale=7.0, noise_scale=2.4,
                       rough=(0.34, 0.6), bump=0.22, coat=0.0, coat_rough=0.25,
                       plank=None, rand_offset=0.0, sheen=0.0):
    """程序化胡桃木/原木: Wave+Noise 木纹 -> ColorRamp, Bump/Roughness;
    plank = dict(u='X', v='Z', width=, length=, gap=, tone=) 时叠加 Brick 板缝。"""
    m, nt = new_material(name)
    bsdf, _out = _principled(nt)

    tc = N(nt, "ShaderNodeTexCoord", (-1500.0, 0.0))
    oi = N(nt, "ShaderNodeObjectInfo", (-1500.0, -320.0))
    mp = N(nt, "ShaderNodeMapping", (-1200.0, 0.0))
    if grain_axis == "X":
        S(mp, "Scale", (0.4, 5.0, 5.0))
        band_dir = "Y"
    else:
        S(mp, "Scale", (5.0, 0.4, 5.0))
        band_dir = "X"
    LK(nt, tc.outputs["Object"], mp, "Vector")
    if rand_offset > 0.0:
        comb = N(nt, "ShaderNodeCombineXYZ", (-1300.0, -320.0))
        LK(nt, MATH(nt, "MULTIPLY", oi.outputs["Random"], rand_offset, loc=(-1400.0, -420.0)), comb, "X")
        LK(nt, MATH(nt, "MULTIPLY", oi.outputs["Random"], rand_offset * 0.7, loc=(-1400.0, -560.0)), comb, "Y")
        LK(nt, comb.outputs[0], mp, "Location")

    nz = N(nt, "ShaderNodeTexNoise", (-950.0, 160.0))
    S(nz, "Scale", noise_scale)
    S(nz, "Detail", 7.0)
    S(nz, "Roughness", 0.55)
    S(nz, "Distortion", 0.9)
    LK(nt, mp.outputs[0], nz, "Vector")

    wv = N(nt, "ShaderNodeTexWave", (-950.0, -160.0), wave_type="BANDS", wave_profile="SIN")
    try:
        wv.bands_direction = band_dir
    except Exception as e:  # pragma: no cover
        _warn("Wave bands_direction 失败: %s" % e)
    S(wv, "Scale", ring_scale)
    S(wv, "Distortion", 4.5)
    S(wv, "Detail", 3.0)
    S(wv, "Detail Scale", 1.8)
    S(wv, "Detail Roughness", 0.55)
    LK(nt, mp.outputs[0], wv, "Vector")

    grain = MATH(nt, "ADD",
                 MATH(nt, "MULTIPLY", wv.outputs["Fac"], 0.55, loc=(-720.0, -160.0)),
                 MATH(nt, "MULTIPLY", nz.outputs["Fac"], 0.45, loc=(-720.0, 160.0)),
                 loc=(-540.0, 0.0))
    mid = tuple((d + l) * 0.5 for d, l in zip(dark, light))
    ramp = RAMP(nt, grain, [(0.0, dark), (0.5, mid), (1.0, light)], loc=(-360.0, 120.0))
    base_col = ramp.outputs["Color"]
    height = grain
    rough_sock = MAPRANGE(nt, grain, 0.0, 1.0, rough[0], rough[1], loc=(-360.0, -220.0))

    if plank:
        sep = N(nt, "ShaderNodeSeparateXYZ", (-1250.0, -640.0))
        LK(nt, tc.outputs["Object"], sep, "Vector")
        cmb = N(nt, "ShaderNodeCombineXYZ", (-1080.0, -640.0))
        LK(nt, sep.outputs[plank.get("u", "X")], cmb, "X")
        LK(nt, sep.outputs[plank.get("v", "Z")], cmb, "Y")
        bk = N(nt, "ShaderNodeTexBrick", (-900.0, -640.0))
        bk.offset = 0.5
        bk.offset_frequency = 2
        bk.squash = 1.0
        bk.squash_frequency = 2
        S(bk, "Scale", 1.0)
        S(bk, "Mortar Size", plank.get("gap", 0.005))
        S(bk, "Mortar Smooth", 0.2)
        S(bk, "Bias", 0.0)
        S(bk, "Brick Width", plank.get("length", 2.4))
        S(bk, "Row Height", plank.get("width", 0.24))
        S(bk, "Color1", (1.0, 1.0, 1.0, 1.0))
        S(bk, "Color2", (0.74, 0.74, 0.74, 1.0))
        S(bk, "Mortar", (0.02, 0.02, 0.02, 1.0))
        LK(nt, cmb.outputs[0], bk, "Vector")
        # 每块板的明暗差
        base_col = MIXC(nt, "MULTIPLY", plank.get("tone", 0.6), base_col, bk.outputs["Color"],
                        loc=(-80.0, 160.0))
        # 板缝压暗
        gapf = MATH(nt, "MULTIPLY", bk.outputs["Fac"], 0.92, loc=(-360.0, -480.0))
        base_col = MIXC(nt, "MIX", gapf, base_col, (0.012, 0.010, 0.008, 1.0), loc=(120.0, 160.0))
        height = MATH(nt, "SUBTRACT",
                      MATH(nt, "MULTIPLY", grain, 0.35, loc=(-360.0, -640.0)),
                      bk.outputs["Fac"], loc=(-160.0, -640.0))
        rough_sock = MATH(nt, "ADD", rough_sock,
                          MATH(nt, "MULTIPLY", bk.outputs["Fac"], 0.28, loc=(-360.0, -800.0)),
                          loc=(-160.0, -800.0), clamp=True)

    LK(nt, base_col, bsdf, "Base Color")
    LK(nt, rough_sock, bsdf, "Roughness")
    LK(nt, BUMP(nt, height, bump, 0.012, loc=(300.0, -400.0)), bsdf, "Normal")
    S(bsdf, "Specular IOR Level", 0.5)
    S(bsdf, "Coat Weight", coat)
    S(bsdf, "Coat Roughness", coat_rough)
    S(bsdf, "Sheen Weight", sheen)
    return m


def make_stone_material(name, c_dark, c_light, bump=0.55, scale=9.0):
    """卵石/粗切石块: Noise+Voronoi 表面起伏, Object Info Random 做逐实例明度变化。"""
    m, nt = new_material(name)
    bsdf, _out = _principled(nt)
    tc = N(nt, "ShaderNodeTexCoord", (-1200.0, 0.0))
    oi = N(nt, "ShaderNodeObjectInfo", (-1200.0, -300.0))
    mp = N(nt, "ShaderNodeMapping", (-1000.0, 0.0))
    S(mp, "Scale", (1.0, 1.0, 1.0))
    LK(nt, tc.outputs["Object"], mp, "Vector")
    nz = N(nt, "ShaderNodeTexNoise", (-780.0, 120.0))
    S(nz, "Scale", scale)
    S(nz, "Detail", 8.0)
    S(nz, "Roughness", 0.62)
    LK(nt, mp.outputs[0], nz, "Vector")
    vo = N(nt, "ShaderNodeTexVoronoi", (-780.0, -220.0))
    S(vo, "Scale", scale * 0.8)
    LK(nt, mp.outputs[0], vo, "Vector")
    ramp = RAMP(nt, nz.outputs["Fac"], [(0.25, c_dark), (0.75, c_light)], loc=(-520.0, 120.0))
    val = MATH(nt, "ADD", 0.70, MATH(nt, "MULTIPLY", oi.outputs["Random"], 0.55, loc=(-780.0, -480.0)),
               loc=(-560.0, -480.0))
    hsv = N(nt, "ShaderNodeHueSaturation", (-240.0, 120.0))
    S(hsv, "Hue", 0.5)
    S(hsv, "Saturation", 1.0)
    LK(nt, val, hsv, "Value")
    LK(nt, ramp.outputs["Color"], hsv, "Color")
    LK(nt, hsv.outputs["Color"], bsdf, "Base Color")
    h = MATH(nt, "ADD", MATH(nt, "MULTIPLY", nz.outputs["Fac"], 0.6, loc=(-520.0, -220.0)),
             MATH(nt, "MULTIPLY", vo.outputs["Distance"], 0.4, loc=(-520.0, -360.0)), loc=(-320.0, -260.0))
    LK(nt, BUMP(nt, h, bump, 0.02, loc=(240.0, -300.0)), bsdf, "Normal")
    LK(nt, MAPRANGE(nt, nz.outputs["Fac"], 0.0, 1.0, 0.74, 0.92, loc=(-240.0, -120.0)), bsdf, "Roughness")
    S(bsdf, "Specular IOR Level", 0.35)
    return m


def make_iron_material(name):
    m, nt = new_material(name)
    bsdf, _out = _principled(nt)
    tc = N(nt, "ShaderNodeTexCoord", (-900.0, 0.0))
    nz = N(nt, "ShaderNodeTexNoise", (-680.0, 0.0))
    S(nz, "Scale", 42.0)
    S(nz, "Detail", 4.0)
    LK(nt, tc.outputs["Object"], nz, "Vector")
    S(bsdf, "Base Color", (0.035, 0.035, 0.04, 1.0))
    S(bsdf, "Metallic", 1.0)
    LK(nt, MAPRANGE(nt, nz.outputs["Fac"], 0.0, 1.0, 0.38, 0.62, loc=(-420.0, -140.0)), bsdf, "Roughness")
    LK(nt, BUMP(nt, nz.outputs["Fac"], 0.3, 0.004, loc=(240.0, -300.0)), bsdf, "Normal")
    return m


def make_bark_material(name):
    m, nt = new_material(name)
    bsdf, _out = _principled(nt)
    tc = N(nt, "ShaderNodeTexCoord", (-1100.0, 0.0))
    mp = N(nt, "ShaderNodeMapping", (-880.0, 0.0))
    S(mp, "Scale", (6.0, 6.0, 0.6))       # 沿原木轴向 (局部 Z) 拉伸
    LK(nt, tc.outputs["Object"], mp, "Vector")
    nz = N(nt, "ShaderNodeTexNoise", (-660.0, 0.0))
    S(nz, "Scale", 6.0)
    S(nz, "Detail", 9.0)
    S(nz, "Roughness", 0.7)
    LK(nt, mp.outputs[0], nz, "Vector")
    ramp = RAMP(nt, nz.outputs["Fac"],
                [(0.3, (0.022, 0.013, 0.008, 1.0)), (0.7, (0.11, 0.062, 0.035, 1.0))], loc=(-400.0, 80.0))
    LK(nt, ramp.outputs["Color"], bsdf, "Base Color")
    S(bsdf, "Roughness", 0.86)
    LK(nt, BUMP(nt, nz.outputs["Fac"], 0.9, 0.012, loc=(240.0, -300.0)), bsdf, "Normal")
    return m


def make_endgrain_material(name):
    """原木端面年轮 (Wave RINGS, 绕局部 Z 轴)。"""
    m, nt = new_material(name)
    bsdf, _out = _principled(nt)
    tc = N(nt, "ShaderNodeTexCoord", (-1000.0, 0.0))
    wv = N(nt, "ShaderNodeTexWave", (-760.0, 0.0), wave_type="RINGS", wave_profile="SIN")
    try:
        wv.rings_direction = "Z"
    except Exception as e:  # pragma: no cover
        _warn("Wave rings_direction 失败: %s" % e)
    S(wv, "Scale", 9.0)
    S(wv, "Distortion", 2.2)
    S(wv, "Detail", 2.0)
    LK(nt, tc.outputs["Object"], wv, "Vector")
    ramp = RAMP(nt, wv.outputs["Fac"],
                [(0.2, (0.10, 0.052, 0.024, 1.0)), (0.8, (0.30, 0.17, 0.085, 1.0))], loc=(-480.0, 80.0))
    LK(nt, ramp.outputs["Color"], bsdf, "Base Color")
    S(bsdf, "Roughness", 0.72)
    LK(nt, BUMP(nt, wv.outputs["Fac"], 0.35, 0.006, loc=(240.0, -300.0)), bsdf, "Normal")
    return m


def make_ember_material(name):
    """余烬: 炭黑基底 + 橘红 Emission, 强度 1-240 帧循环脉动。"""
    m, nt = new_material(name)
    bsdf, _out = _principled(nt)
    tc = N(nt, "ShaderNodeTexCoord", (-1200.0, 0.0))
    oi = N(nt, "ShaderNodeObjectInfo", (-1200.0, -300.0))
    mp = N(nt, "ShaderNodeMapping", (-980.0, 0.0))
    LK(nt, tc.outputs["Object"], mp, "Vector")
    LK(nt, MATH(nt, "MULTIPLY", oi.outputs["Random"], 17.0, loc=(-1200.0, -460.0)), mp, "Location")
    nz = N(nt, "ShaderNodeTexNoise", (-760.0, 0.0))
    S(nz, "Scale", 16.0)
    S(nz, "Detail", 5.0)
    LK(nt, mp.outputs[0], nz, "Vector")
    ramp = RAMP(nt, nz.outputs["Fac"],
                [(0.30, (0.35, 0.02, 0.005, 1.0)),
                 (0.55, (1.0, 0.24, 0.03, 1.0)),
                 (0.82, (1.0, 0.68, 0.18, 1.0))], loc=(-480.0, 100.0))
    pulse = N(nt, "ShaderNodeValue", (-980.0, -520.0))
    pulse.name = "EmberPulse"
    pulse.label = "EmberPulse"
    pulse.outputs[0].default_value = 1.0
    pts = []
    for f in range(1, FRAMES + 1, 8):
        ph = loop_phase(f)
        pts.append((f, 5.2 * (1.0 + 0.22 * math.sin(2.0 * ph + 0.6) + 0.12 * math.sin(5.0 * ph + 2.0))))
    pts.append((FRAMES, pts[0][1]))
    add_fcurve(nt, 'nodes["EmberPulse"].outputs[0].default_value', 0, pts, interp="BEZIER",
               cyclic=True, action_name="M_Ember_Action")
    strength = MATH(nt, "MULTIPLY", pulse.outputs[0],
                    MAPRANGE(nt, nz.outputs["Fac"], 0.25, 0.85, 0.15, 1.0, loc=(-480.0, -240.0)),
                    loc=(-200.0, -300.0))
    S(bsdf, "Base Color", (0.02, 0.014, 0.011, 1.0))
    S(bsdf, "Roughness", 0.9)
    LK(nt, ramp.outputs["Color"], bsdf, "Emission Color")
    LK(nt, strength, bsdf, "Emission Strength")
    return m


def make_flame_material(name, strength=2.2, noise_scale=3.2, scroll=2.2, edge_pow=1.3,
                        core_gain=0.45, back_dim=0.55):
    """柴火火舌材质 (AgX 下不发粉白):

    Mix Shader( Transparent BSDF, Emission ) —— 混合系数 = 羽化 alpha
      alpha = (1 - LayerWeight.Facing)^edge_pow  (轮廓边缘柔和透明)
            * 高度渐隐 (根部略收 / 中段最实 / 尖端消散)
            * 3D Noise 循环扰动 (1-240 帧严格循环交叉淡入)
            * (1 - back_dim * Backfacing)  (背面压暗, 让火舌像体积而非薄壳)
    颜色: Generated Z + Noise -> ColorRamp
      根部深橘红 #ff3300 -> 中段炽热暖金 #ff8c1a -> 尖端淡黄 (同时 alpha 趋 0)
    """
    m, nt = new_material(name)
    out = N(nt, "ShaderNodeOutputMaterial", (760.0, 0.0))
    tr = N(nt, "ShaderNodeBsdfTransparent", (300.0, 220.0))
    S(tr, "Color", (1.0, 0.55, 0.26, 1.0))        # 透过火舌的背景被染成暖色 (避免边缘发粉白)
    em = N(nt, "ShaderNodeEmission", (300.0, -60.0))
    mix = N(nt, "ShaderNodeMixShader", (540.0, 80.0))

    tc = N(nt, "ShaderNodeTexCoord", (-1700.0, 0.0))
    sep = N(nt, "ShaderNodeSeparateXYZ", (-1480.0, 160.0))
    LK(nt, tc.outputs["Generated"], sep, "Vector")

    # ---- 1-240 帧严格循环的时间值 (frame1 与 frame240 噪声场完全一致) ------
    tval = N(nt, "ShaderNodeValue", (-1700.0, -460.0))
    tval.name = "FlameTime"
    tval.label = "FlameTime"
    tval.outputs[0].default_value = 0.0
    add_fcurve(nt, 'nodes["FlameTime"].outputs[0].default_value', 0,
               [(1, 0.0), (FRAMES, 1.0)], interp="LINEAR", cyclic=True,
               action_name=name + "_Action")

    def _noisy(loc_y, offset_socket, scale):
        cmb = N(nt, "ShaderNodeCombineXYZ", (-1480.0, loc_y))
        LK(nt, offset_socket, cmb, "Z")
        mp = N(nt, "ShaderNodeMapping", (-1280.0, loc_y))
        LK(nt, tc.outputs["Generated"], mp, "Vector")
        LK(nt, cmb.outputs[0], mp, "Location")
        nz = N(nt, "ShaderNodeTexNoise", (-1060.0, loc_y))
        nz.noise_dimensions = "3D"
        S(nz, "Scale", scale)
        S(nz, "Detail", 4.0)
        S(nz, "Roughness", 0.6)
        S(nz, "Distortion", 0.6)
        LK(nt, mp.outputs[0], nz, "Vector")
        return nz.outputs["Fac"]

    off_a = MATH(nt, "MULTIPLY", tval.outputs[0], -scroll, loc=(-1600.0, -600.0))
    off_b = MATH(nt, "MULTIPLY", MATH(nt, "SUBTRACT", 1.0, tval.outputs[0], loc=(-1600.0, -740.0)),
                 scroll, loc=(-1480.0, -740.0))
    na = _noisy(-320.0, off_a, noise_scale)
    nb = _noisy(-600.0, off_b, noise_scale)
    nval = MIXF(nt, tval.outputs[0], na, nb, loc=(-820.0, -440.0))          # 3D 噪声主扰动

    # ---- 沿火舌高度的色彩渐变 (根部深橘红 -> 中段暖金 -> 尖端淡黄) --------
    grad = MATH(nt, "ADD", MATH(nt, "MULTIPLY", sep.outputs["Z"], 0.86, loc=(-1060.0, 160.0)),
                MATH(nt, "MULTIPLY", MATH(nt, "SUBTRACT", nval, 0.5, loc=(-620.0, -300.0)),
                     0.34, loc=(-440.0, -300.0)),
                loc=(-260.0, 60.0), clamp=True)
    ramp = RAMP(nt, grad,
                [(0.00, (1.000, 0.070, 0.000, 1.0)),     # #ff3300 根部深橘红
                 (0.34, (1.000, 0.260, 0.010, 1.0)),
                 (0.60, (1.000, 0.500, 0.030, 1.0)),     # 中段炽热暖金 (≈#ff8c1a)
                 (0.86, (1.000, 0.740, 0.220, 1.0)),     # 尖端淡黄
                 (1.00, (1.000, 0.860, 0.400, 1.0))],
                loc=(-60.0, 220.0))

    # ---- Layer Weight / Facing: 轮廓边缘柔和透明羽化 ------------------------
    lw = N(nt, "ShaderNodeLayerWeight", (-1060.0, 460.0))
    S(lw, "Blend", 0.38)
    facing = lw.outputs["Facing"]
    core = MATH(nt, "SUBTRACT", 1.0, facing, loc=(-820.0, 460.0), clamp=True)
    edge = MATH(nt, "POWER", core, edge_pow, loc=(-620.0, 460.0))

    # ---- 高度渐隐: 根部略透 / 中段最实 / 尖端消散 ---------------------------
    hfade = RAMP(nt, grad,
                 [(0.00, (0.75, 0.75, 0.75, 1.0)), (0.12, (1.0, 1.0, 1.0, 1.0)),
                  (0.60, (0.95, 0.95, 0.95, 1.0)), (0.86, (0.50, 0.50, 0.50, 1.0)),
                  (1.00, (0.0, 0.0, 0.0, 1.0))], loc=(-60.0, -40.0))
    hfade_v = N(nt, "ShaderNodeSeparateColor", (220.0, -240.0))
    LK(nt, hfade.outputs["Color"], hfade_v, "Color")

    geo = N(nt, "ShaderNodeNewGeometry", (-1060.0, 700.0))
    back = MATH(nt, "SUBTRACT", 1.0,
                MATH(nt, "MULTIPLY", geo.outputs["Backfacing"], back_dim, loc=(-820.0, 700.0)),
                loc=(-620.0, 700.0), clamp=True)

    n_alpha = MATH(nt, "ADD", 0.66, MATH(nt, "MULTIPLY", nval, 0.60, loc=(-620.0, -560.0)),
                   loc=(-440.0, -560.0))
    alpha = MATH(nt, "MULTIPLY",
                 MATH(nt, "MULTIPLY", edge, hfade_v.outputs[0], loc=(380.0, -380.0)),
                 MATH(nt, "MULTIPLY", n_alpha, back, loc=(380.0, -560.0)),
                 loc=(560.0, -440.0), clamp=True)

    # ---- Emission 强度 (克制, AgX 下保持饱和橘金而不爆白) -------------------
    estr = MATH(nt, "MULTIPLY",
                MATH(nt, "ADD", 0.35, MATH(nt, "MULTIPLY", nval, 1.20, loc=(-440.0, -760.0)),
                     loc=(-260.0, -760.0)),
                MATH(nt, "ADD", 1.0 - core_gain, MATH(nt, "MULTIPLY", core, core_gain * 2.0,
                                                      loc=(-620.0, -900.0)),
                     loc=(-440.0, -900.0)),
                loc=(-60.0, -820.0))
    estr = MATH(nt, "MULTIPLY", estr, strength, loc=(120.0, -820.0))
    # 根部深橘红保持低强度 (AgX 下不淡化成粉白), 中段暖金提亮
    estr = MATH(nt, "MULTIPLY", estr,
                MAPRANGE(nt, grad, 0.05, 0.58, 0.55, 1.35, loc=(120.0, -1020.0)),
                loc=(300.0, -900.0))

    LK(nt, ramp.outputs["Color"], em, "Color")
    LK(nt, estr, em, "Strength")
    LK(nt, alpha, mix, "Fac")
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    _safe_mat_settings(m, blend=True)
    return m


def make_glass_material(name):
    """薄玻璃: Transparent 为主 (低反射高透光, 窗外雪林不发黑),
    边缘冰霜由顶点属性 'frost_edge' 驱动粗糙度/颜色渐变。"""
    m, nt = new_material(name)
    out = N(nt, "ShaderNodeOutputMaterial", (900.0, 0.0))
    tr = N(nt, "ShaderNodeBsdfTransparent", (300.0, 160.0))
    S(tr, "Color", (0.97, 0.985, 1.0, 1.0))
    frost = N(nt, "ShaderNodeBsdfPrincipled", (300.0, -160.0))
    S(frost, "Base Color", (0.82, 0.90, 1.0, 1.0))
    S(frost, "Subsurface Weight", 0.25)
    S(frost, "Specular IOR Level", 0.35)

    att = N(nt, "ShaderNodeAttribute", (-900.0, 0.0))
    att.attribute_name = "frost_edge"
    tc = N(nt, "ShaderNodeTexCoord", (-900.0, -260.0))
    nz = N(nt, "ShaderNodeTexNoise", (-680.0, -260.0))
    S(nz, "Scale", 28.0)
    S(nz, "Detail", 6.0)
    S(nz, "Roughness", 0.7)
    LK(nt, tc.outputs["Object"], nz, "Vector")
    edge = MATH(nt, "SUBTRACT", MATH(nt, "MULTIPLY", att.outputs["Fac"], 1.45, loc=(-680.0, 0.0)),
                MATH(nt, "MULTIPLY", nz.outputs["Fac"], 0.42, loc=(-480.0, -260.0)),
                loc=(-280.0, -60.0), clamp=True)
    LK(nt, MAPRANGE(nt, edge, 0.0, 1.0, 0.25, 0.85, loc=(0.0, -260.0)), frost, "Roughness")
    LK(nt, BUMP(nt, edge, 0.35, 0.004, loc=(0.0, -480.0)), frost, "Normal")
    lw = N(nt, "ShaderNodeLayerWeight", (-680.0, 260.0))
    S(lw, "Blend", 0.3)
    fac = MATH(nt, "ADD", MATH(nt, "MULTIPLY", edge, 0.86, loc=(0.0, 200.0)),
               MATH(nt, "MULTIPLY", lw.outputs["Fresnel"], 0.05, loc=(-280.0, 260.0)),
               loc=(300.0, 320.0), clamp=True)
    mix = N(nt, "ShaderNodeMixShader", (620.0, 0.0))
    LK(nt, fac, mix, "Fac")
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(frost.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    _safe_mat_settings(m, blend=True)
    return m


def make_snow_material(name, base=(0.86, 0.90, 0.97, 1.0), sss=0.35, bump=0.25, rough=0.55, coat=0.12):
    m, nt = new_material(name)
    bsdf, _out = _principled(nt)
    tc = N(nt, "ShaderNodeTexCoord", (-1000.0, 0.0))
    nz = N(nt, "ShaderNodeTexNoise", (-760.0, 0.0))
    S(nz, "Scale", 5.0)
    S(nz, "Detail", 6.0)
    LK(nt, tc.outputs["Object"], nz, "Vector")
    fine = N(nt, "ShaderNodeTexNoise", (-760.0, -280.0))
    S(fine, "Scale", 60.0)
    S(fine, "Detail", 3.0)
    LK(nt, tc.outputs["Object"], fine, "Vector")
    ramp = RAMP(nt, nz.outputs["Fac"],
                [(0.3, (base[0] * 0.86, base[1] * 0.88, base[2] * 0.94, 1.0)), (0.8, base)], loc=(-480.0, 120.0))
    LK(nt, ramp.outputs["Color"], bsdf, "Base Color")
    S(bsdf, "Roughness", rough)
    S(bsdf, "Subsurface Weight", sss)
    S(bsdf, "Subsurface Radius", (0.6, 0.8, 1.0))
    S(bsdf, "Subsurface Scale", 0.06)
    S(bsdf, "Coat Weight", coat)
    S(bsdf, "Coat Roughness", 0.15)
    h = MATH(nt, "ADD", nz.outputs["Fac"], MATH(nt, "MULTIPLY", fine.outputs["Fac"], 0.25,
                                               loc=(-520.0, -280.0)), loc=(-320.0, -200.0))
    LK(nt, BUMP(nt, h, bump, 0.03, loc=(240.0, -300.0)), bsdf, "Normal")
    return m


def make_fir_material(name):
    """覆雪冷杉: 法线朝上的面自动积雪 (Geometry Normal Z + Noise)。"""
    m, nt = new_material(name)
    bsdf, _out = _principled(nt)
    geo = N(nt, "ShaderNodeNewGeometry", (-1200.0, 0.0))
    sep = N(nt, "ShaderNodeSeparateXYZ", (-980.0, 0.0))
    LK(nt, geo.outputs["Normal"], sep, "Vector")
    tc = N(nt, "ShaderNodeTexCoord", (-1200.0, -300.0))
    nz = N(nt, "ShaderNodeTexNoise", (-980.0, -300.0))
    S(nz, "Scale", 14.0)
    S(nz, "Detail", 5.0)
    LK(nt, tc.outputs["Object"], nz, "Vector")
    up = MATH(nt, "ADD", sep.outputs["Z"], MATH(nt, "MULTIPLY", nz.outputs["Fac"], 0.35,
                                               loc=(-760.0, -300.0)), loc=(-560.0, -60.0))
    snow = MAPRANGE(nt, up, 0.12, 0.52, 0.0, 1.0, loc=(-360.0, -60.0), interp="SMOOTHSTEP")
    green = RAMP(nt, nz.outputs["Fac"],
                 [(0.25, (0.008, 0.030, 0.016, 1.0)), (0.8, (0.030, 0.095, 0.045, 1.0))], loc=(-560.0, 200.0))
    col = MIXC(nt, "MIX", snow, green.outputs["Color"], (0.86, 0.91, 0.98, 1.0), loc=(-120.0, 120.0))
    LK(nt, col, bsdf, "Base Color")
    LK(nt, MAPRANGE(nt, snow, 0.0, 1.0, 0.78, 0.5, loc=(-120.0, -120.0)), bsdf, "Roughness")
    LK(nt, MATH(nt, "MULTIPLY", snow, 0.3, loc=(-120.0, -300.0)), bsdf, "Subsurface Weight")
    S(bsdf, "Subsurface Radius", (0.6, 0.8, 1.0))
    S(bsdf, "Subsurface Scale", 0.05)
    LK(nt, BUMP(nt, nz.outputs["Fac"], 0.6, 0.02, loc=(240.0, -320.0)), bsdf, "Normal")
    return m


def make_spark_material(name):
    """升腾的橘红小火星 (纯 Emission, 不透明)。"""
    m, nt = new_material(name)
    out = N(nt, "ShaderNodeOutputMaterial", (500.0, 0.0))
    em = N(nt, "ShaderNodeEmission", (200.0, 0.0))
    S(em, "Color", (1.0, 0.30, 0.04, 1.0))
    S(em, "Strength", 2.4)
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return m


def make_snowflake_material(name):
    m, nt = new_material(name)
    bsdf, _out = _principled(nt)
    S(bsdf, "Base Color", (0.92, 0.95, 1.0, 1.0))
    S(bsdf, "Roughness", 0.4)
    S(bsdf, "Emission Color", (0.72, 0.84, 1.0, 1.0))
    S(bsdf, "Emission Strength", 0.85)
    return m


def build_materials():
    M = {}
    M["floor"] = make_wood_material(
        "M_WoodFloor", (0.040, 0.020, 0.011, 1.0), (0.20, 0.105, 0.052, 1.0),
        grain_axis="X", ring_scale=9.0, rough=(0.26, 0.5), bump=0.18, coat=0.28,
        plank=dict(u="X", v="Y", width=0.24, length=2.6, gap=0.005, tone=0.55))
    M["logwall_x"] = make_wood_material(
        "M_LogWall_X", (0.050, 0.026, 0.014, 1.0), (0.215, 0.118, 0.056, 1.0),
        grain_axis="X", ring_scale=7.0, rough=(0.46, 0.72), bump=0.38,
        plank=dict(u="X", v="Z", width=ROW_H, length=2.9, gap=0.004, tone=0.5))
    M["logwall_y"] = make_wood_material(
        "M_LogWall_Y", (0.050, 0.026, 0.014, 1.0), (0.215, 0.118, 0.056, 1.0),
        grain_axis="Y", ring_scale=7.0, rough=(0.46, 0.72), bump=0.38,
        plank=dict(u="Y", v="Z", width=ROW_H, length=2.9, gap=0.004, tone=0.5))
    M["ceiling"] = make_wood_material(
        "M_WoodCeiling", (0.030, 0.016, 0.009, 1.0), (0.13, 0.070, 0.034, 1.0),
        grain_axis="Y", ring_scale=8.0, rough=(0.5, 0.75), bump=0.3,
        plank=dict(u="Y", v="X", width=0.26, length=2.8, gap=0.005, tone=0.5))
    M["beam_x"] = make_wood_material(
        "M_WoodBeam_X", (0.028, 0.014, 0.008, 1.0), (0.12, 0.062, 0.030, 1.0),
        grain_axis="X", ring_scale=6.0, rough=(0.55, 0.8), bump=0.55)
    M["beam_y"] = make_wood_material(
        "M_WoodBeam_Y", (0.028, 0.014, 0.008, 1.0), (0.12, 0.062, 0.030, 1.0),
        grain_axis="Y", ring_scale=6.0, rough=(0.55, 0.8), bump=0.55)
    M["wainscot"] = make_wood_material(
        "M_Wainscot", (0.045, 0.018, 0.012, 1.0), (0.165, 0.070, 0.040, 1.0),
        grain_axis="X", ring_scale=8.0, rough=(0.3, 0.48), bump=0.14, coat=0.2)
    M["wainscot_y"] = make_wood_material(
        "M_Wainscot_Y", (0.045, 0.018, 0.012, 1.0), (0.165, 0.070, 0.040, 1.0),
        grain_axis="Y", ring_scale=8.0, rough=(0.3, 0.48), bump=0.14, coat=0.2)
    M["mantel"] = make_wood_material(
        "M_WoodMantel", (0.030, 0.014, 0.008, 1.0), (0.15, 0.072, 0.034, 1.0),
        grain_axis="X", ring_scale=8.0, rough=(0.25, 0.42), bump=0.12, coat=0.35)
    M["winframe"] = make_wood_material(
        "M_WindowFrame", (0.018, 0.010, 0.007, 1.0), (0.075, 0.038, 0.022, 1.0),
        grain_axis="X", ring_scale=7.0, rough=(0.35, 0.55), bump=0.16, coat=0.1)
    M["stone"] = make_stone_material(
        "M_Stone", (0.105, 0.095, 0.088, 1.0), (0.42, 0.385, 0.345, 1.0))
    M["stone_dark"] = make_stone_material(
        "M_StoneDark", (0.020, 0.018, 0.017, 1.0), (0.085, 0.078, 0.072, 1.0), bump=0.7, scale=14.0)
    M["iron"] = make_iron_material("M_WroughtIron")
    M["bark"] = make_bark_material("M_LogBark")
    M["endgrain"] = make_endgrain_material("M_LogEndGrain")
    M["ember"] = make_ember_material("M_Ember")
    # 柴火火舌材质: 深橘红根部 / 暖金中段 / 淡黄消散尖端 (Mix Shader: Transparent + Emission)
    M["flame_outer"] = make_flame_material(
        "M_Flame_Outer", strength=0.62, noise_scale=2.8, edge_pow=1.60, core_gain=0.30)
    M["flame_mid"] = make_flame_material(
        "M_Flame_Mid", strength=0.78, noise_scale=3.4, edge_pow=1.90, core_gain=0.40)
    M["flame_inner"] = make_flame_material(
        "M_Flame_Inner", strength=0.95, noise_scale=4.0, edge_pow=2.20, core_gain=0.50)
    M["glass"] = make_glass_material("M_WindowGlass")
    M["frost"] = make_snow_material("M_Frost", base=(0.84, 0.90, 0.99, 1.0), sss=0.4, bump=0.35)
    M["snow"] = make_snow_material("M_Snow", base=(0.87, 0.91, 0.98, 1.0), sss=0.35, bump=0.22)
    # 窗外雪丘陵: 略偏冰蓝、更亮、略光滑 -> 月光下有柔和的冰蓝雪坡反光
    M["snow_hill"] = make_snow_material("M_SnowHills", base=(0.80, 0.89, 1.0, 1.0), sss=0.42,
                                        bump=0.16, rough=0.40, coat=0.28)
    M["fir"] = make_fir_material("M_FirSnowy")
    M["spark"] = make_spark_material("M_Spark")
    M["snowflake"] = make_snowflake_material("M_Snowflake")
    return M


# ----------------------------------------------------------------------------
#  网格小工具
# ----------------------------------------------------------------------------
def add_box(bm, x0, x1, y0, y1, z0, z1):
    """轴对齐盒体 (顶点序: ix*4 + iy*2 + iz)。"""
    vs = [bm.verts.new(p) for p in (
        (x0, y0, z0), (x0, y0, z1), (x0, y1, z0), (x0, y1, z1),
        (x1, y0, z0), (x1, y0, z1), (x1, y1, z0), (x1, y1, z1))]
    for f in BOX_FACES:
        bm.faces.new([vs[i] for i in f])
    return vs


def add_oriented_box(bm, matrix, lx, ly, lz):
    """以 matrix 为局部坐标系的盒体 (中心在原点, 尺寸 lx/ly/lz)。"""
    vs = []
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                vs.append(bm.verts.new(matrix @ Vector((sx * lx * 0.5, sy * ly * 0.5, sz * lz * 0.5))))
    for f in BOX_FACES:
        bm.faces.new([vs[i] for i in f])
    return vs


def bm_to_obj(bm, name, col, mats=None, smooth=False, bevel=None, recalc=True):
    if recalc:
        try:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        except Exception as e:  # pragma: no cover
            _warn("recalc_face_normals 失败 (%s): %s" % (name, e))
    if bevel:
        try:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, offset_type="OFFSET",
                            segments=2, profile=0.5, affect="EDGES", clamp_overlap=True)
        except Exception as e:  # pragma: no cover
            _warn("bevel 失败 (%s): %s" % (name, e))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.update()
    ob = bpy.data.objects.new(name, me)
    link_obj(ob, col)
    if mats is not None:
        if isinstance(mats, (list, tuple)):
            for mm in mats:
                me.materials.append(mm)
        else:
            me.materials.append(mats)
    if smooth:
        set_smooth(ob)
    return ob


class Wall(object):
    """墙面局部坐标系: u = 沿墙水平方向, z = 高度, d = 朝室内的深度。"""

    def __init__(self, name, origin, u_dir, n_dir):
        self.name = name
        self.o = Vector(origin)
        self.u = Vector(u_dir).normalized()
        self.n = Vector(n_dir).normalized()

    def P(self, u, z, d):
        return self.o + self.u * u + Vector((0.0, 0.0, z)) + self.n * d

    def add_box(self, bm, u0, u1, z0, z1, d0, d1):
        """矩形棱柱 (无斜边)。"""
        return self.add_prism(bm, u0, u1, u0, u1, z0, z1, d0, d1)

    def add_prism(self, bm, ua0, ub0, ua1, ub1, z0, z1, d0, d1):
        """底边 [ua0,ub0] (z0) / 顶边 [ua1,ub1] (z1) 的棱柱, 可做斜边。"""
        pts = [self.P(ua0, z0, d0), self.P(ub0, z0, d0), self.P(ua0, z0, d1), self.P(ub0, z0, d1),
               self.P(ua1, z1, d0), self.P(ub1, z1, d0), self.P(ua1, z1, d1), self.P(ub1, z1, d1)]
        vs = [bm.verts.new(p) for p in pts]
        for f in BOX_FACES:
            bm.faces.new([vs[i] for i in f])
        return vs


def row_bounds(z0, z1, step, extra=()):
    b = [z0]
    while b[-1] + step < z1 - 1e-6:
        b.append(b[-1] + step)
    b.append(z1)
    for e in sorted(extra):
        if e <= z0 + 1e-6 or e >= z1 - 1e-6:
            continue
        b = [x for x in b if abs(x - e) > 0.06 or x in (z0, z1)]
        b.append(e)
    return sorted(set(round(x, 5) for x in b))


def row_segments(u0, u1, z0, z1, holes):
    """把 [u0,u1] 行区间减去开口; 返回 [(ua0,ub0,ua1,ub1)] (底边/顶边可斜)。"""
    segs = [(u0, u1, u0, u1)]
    for h in holes:
        r0 = h(z0)
        r1 = h(z1)
        if r0 is None and r1 is None:
            continue
        if r0 is None:
            r0 = r1
        if r1 is None:
            r1 = r0
        a0, b0 = r0
        a1, b1 = r1
        nxt = []
        for (s0, e0, s1, e1) in segs:
            if b0 <= s0 and b1 <= s1:
                nxt.append((s0, e0, s1, e1))
                continue
            if a0 >= e0 and a1 >= e1:
                nxt.append((s0, e0, s1, e1))
                continue
            if a0 > s0 or a1 > s1:
                nxt.append((s0, min(a0, e0), s1, min(a1, e1)))
            if b0 < e0 or b1 < e1:
                nxt.append((max(b0, s0), e0, max(b1, s1), e1))
        segs = [s for s in nxt if (s[1] - s[0]) > 0.03 and (s[3] - s[2]) > 0.03]
    return segs


def add_arch_infill(bm, cx, spring, a, b, z_top, y0, y1, segs=22):
    """拱形开口与矩形上沿之间的拱肩填充 (含拱腹面), 沿 Y 拉伸。"""
    pts = []
    for i in range(segs + 1):
        ang = math.pi * i / segs
        pts.append((cx - a * math.cos(ang), spring + b * math.sin(ang)))
    fb = [bm.verts.new((x, y0, z)) for (x, z) in pts]
    ft = [bm.verts.new((x, y0, z_top)) for (x, z) in pts]
    bb = [bm.verts.new((x, y1, z)) for (x, z) in pts]
    bt = [bm.verts.new((x, y1, z_top)) for (x, z) in pts]
    for i in range(segs):
        bm.faces.new((fb[i], fb[i + 1], ft[i + 1], ft[i]))
        bm.faces.new((bb[i + 1], bb[i], bt[i], bt[i + 1]))
        bm.faces.new((fb[i + 1], fb[i], bb[i], bb[i + 1]))
        bm.faces.new((ft[i], ft[i + 1], bt[i + 1], bt[i]))
    bm.faces.new((fb[0], ft[0], bt[0], bb[0]))
    bm.faces.new((fb[-1], bb[-1], bt[-1], ft[-1]))


def _wainscot_segments(u0, u1, skips):
    segs = [(u0, u1)]
    for (a, b) in skips:
        nxt = []
        for (s, e) in segs:
            if b <= s or a >= e:
                nxt.append((s, e))
                continue
            if a > s:
                nxt.append((s, a))
            if b < e:
                nxt.append((b, e))
        segs = nxt
    return [s for s in segs if s[1] - s[0] > 0.05]


# ----------------------------------------------------------------------------
#  1) 房间建筑: 地板 / 原木墙板 / 天花板斜木梁 / 踢脚线与护墙板
# ----------------------------------------------------------------------------
def build_architecture(scene, col, M):
    info = {}
    x0, x1 = ROOM["x_min"], ROOM["x_max"]
    y0, y1 = ROOM["y_min"], ROOM["y_max"]
    zt = ROOM["z_max"]

    # ---- 地板 -------------------------------------------------------------
    bm = bmesh.new()
    add_box(bm, x0 - 0.12, x1 + 0.12, y0 - 0.12, y1 + 0.12, -0.12, 0.0)
    info["floor"] = bm_to_obj(bm, "Room_Floor", col, M["floor"])

    walls = {
        "N": Wall("N", (0.0, y1, 0.0), (1, 0, 0), (0, -1, 0)),
        "S": Wall("S", (0.0, y0, 0.0), (1, 0, 0), (0, 1, 0)),
        "W": Wall("W", (x0, 0.0, 0.0), (0, 1, 0), (1, 0, 0)),
        "E": Wall("E", (x1, 0.0, 0.0), (0, 1, 0), (-1, 0, 0)),
    }
    ranges = {"N": (x0, x1), "S": (x0, x1), "W": (y0, y1), "E": (y0, y1)}

    def win_hole(z):
        if z < WINDOW["z_bot"] or z > WINDOW["z_top"]:
            return None
        if z <= WIN_SPRING:
            return (WINDOW["cx"] - WIN_A, WINDOW["cx"] + WIN_A)
        t = (z - WIN_SPRING) / WIN_B
        hw = WIN_A * math.sqrt(max(0.0, 1.0 - t * t))
        return (WINDOW["cx"] - hw, WINDOW["cx"] + hw)

    def fp_hole(z):
        if z > FP_WALL_Z:
            return None
        return (FP_WALL_X0, FP_WALL_X1)

    holes = {"N": [win_hole, fp_hole], "S": [], "W": [], "E": []}

    # ---- 结构墙体 ---------------------------------------------------------
    bm = bmesh.new()
    for key in ("S", "W", "E"):
        w = walls[key]
        s, e = ranges[key]
        w.add_box(bm, s - WALL_T, e + WALL_T, 0.0, zt, -WALL_T, 0.0)
    wn = walls["N"]
    wx0, wx1 = WINDOW["cx"] - WIN_A, WINDOW["cx"] + WIN_A
    for (s, e, za, zb) in (
            (x0 - WALL_T, FP_WALL_X0, 0.0, zt),
            (FP_WALL_X1, wx0, 0.0, zt),
            (wx1, x1 + WALL_T, 0.0, zt),
            (FP_WALL_X0, FP_WALL_X1, FP_WALL_Z, zt),
            (wx0, wx1, 0.0, WINDOW["z_bot"]),
            (wx0, wx1, WINDOW["z_top"], zt)):
        wn.add_box(bm, s, e, za, zb, -WALL_T, 0.0)
    add_arch_infill(bm, WINDOW["cx"], WIN_SPRING, WIN_A, WIN_B, WINDOW["z_top"] + 0.002,
                    y1, y1 + WALL_T)
    info["walls"] = bm_to_obj(bm, "Room_WallStructure", col, M["logwall_x"])

    # ---- 原木墙板 (真实几何, 拱形开口精确) --------------------------------
    zs = row_bounds(0.0, zt, ROW_H, extra=(WINDOW["z_bot"], WIN_SPRING, WINDOW["z_top"], FP_WALL_Z))
    for key in ("N", "S", "W", "E"):
        w = walls[key]
        rnd = random.Random(_seed("planks" + key))
        s, e = ranges[key]
        bm = bmesh.new()
        for i in range(len(zs) - 1):
            za, zb = zs[i], zs[i + 1]
            for (sa, ea, sb, eb) in row_segments(s, e, za, zb, holes[key]):
                u = sa
                first = True
                while u < ea - 0.02:
                    ln = rnd.uniform(1.5, 3.1)
                    if u + ln > ea - 0.25:
                        ln = ea - u
                    if ln < 0.05:
                        break
                    last = (u + ln) >= (ea - 1e-6)
                    ua0 = sa if first else u + 0.003
                    ua1 = sb if first else u + 0.003
                    ub0 = ea if last else u + ln - 0.003
                    ub1 = eb if last else u + ln - 0.003
                    d = PLANK_T + rnd.uniform(-0.007, 0.007)
                    w.add_prism(bm, ua0, ub0, ua1, ub1, za + 0.002, zb - 0.002, 0.0, d)
                    first = False
                    u += ln
        mat = M["logwall_x"] if key in ("N", "S") else M["logwall_y"]
        info["planks_" + key] = bm_to_obj(bm, "Room_LogPlanks_" + key, col, mat)

    # ---- 踢脚线 + 复古护墙板 ----------------------------------------------
    fp_body0 = FIREPLACE["cx"] - FIREPLACE["w"] / 2.0 - 0.02
    fp_body1 = FIREPLACE["cx"] + FIREPLACE["w"] / 2.0 + 0.02
    for key in ("N", "S", "W", "E"):
        w = walls[key]
        s, e = ranges[key]
        skips = [(fp_body0, fp_body1)] if key == "N" else []
        bm = bmesh.new()
        for (sa, ea) in _wainscot_segments(s, e, skips):
            w.add_box(bm, sa, ea, 0.0, 0.14, PLANK_T, PLANK_T + 0.032)              # 踢脚线
            w.add_box(bm, sa, ea, 0.14, 1.0, PLANK_T, PLANK_T + 0.018)              # 护墙板
            w.add_box(bm, sa, ea, 1.0, 1.05, PLANK_T, PLANK_T + 0.036)              # 压顶线
            n = max(1, int(round((ea - sa) / 0.42)))
            for k in range(n + 1):                                                  # 竖向压条
                u = sa + (ea - sa) * k / n
                ua, ub = max(sa, u - 0.025), min(ea, u + 0.025)
                if ub - ua > 0.012:
                    w.add_box(bm, ua, ub, 0.14, 1.0, PLANK_T + 0.018, PLANK_T + 0.030)
        mat = M["wainscot"] if key in ("N", "S") else M["wainscot_y"]
        info["wainscot_" + key] = bm_to_obj(bm, "Room_Wainscot_" + key, col, mat, bevel=0.004)

    # ---- 天花板 -----------------------------------------------------------
    bm = bmesh.new()
    add_box(bm, x0 - 0.2, x1 + 0.2, y0 - 0.2, y1 + 0.2, zt, zt + 0.12)
    info["ceiling"] = bm_to_obj(bm, "Room_Ceiling", col, M["ceiling"])

    # ---- 粗犷斜木梁 -------------------------------------------------------
    beam_ys = [-1.95, -0.65, 0.65, 1.95]
    bm = bmesh.new()
    for by in beam_ys:
        add_box(bm, x0, x1, by - 0.11, by + 0.11, zt - 0.26, zt)
    info["beams_x"] = bm_to_obj(bm, "Room_Beams_Main", col, M["beam_x"], bevel=0.012)

    bm = bmesh.new()
    for px in (-2.5, -1.5, -0.5, 0.5, 1.5, 2.5):
        add_box(bm, px - 0.06, px + 0.06, y0, y1, zt - 0.14, zt)
    info["beams_y"] = bm_to_obj(bm, "Room_Beams_Purlins", col, M["beam_y"], bevel=0.008)

    def add_diag(bm_target, p0, p1, w=0.12, h=0.14):
        p0 = Vector(p0)
        p1 = Vector(p1)
        d = p1 - p0
        quat = d.normalized().to_track_quat("X", "Z")
        mat = Matrix.Translation((p0 + p1) * 0.5) @ quat.to_matrix().to_4x4()
        add_oriented_box(bm_target, mat, d.length, w, h)

    bm = bmesh.new()
    for by in beam_ys:                      # 东西墙斜撑 (45°)
        for sx in (-1.0, 1.0):
            xw = sx * (x1 - 0.03)
            add_diag(bm, (xw, by, zt - 0.76), (xw - sx * 0.55, by, zt - 0.26))
    for px in (-2.5, 2.5):                  # 南墙斜撑
        add_diag(bm, (px, y0 + 0.03, zt - 0.62), (px, y0 + 0.52, zt - 0.14), w=0.10, h=0.12)
    info["braces"] = bm_to_obj(bm, "Room_Beams_Diagonal", col, M["beam_x"], bevel=0.008)

    return info


# ----------------------------------------------------------------------------
#  2) 左侧石砌拱形大壁炉
# ----------------------------------------------------------------------------
def make_stone_variants(mat, count=6, seed=7):
    """少量倒角 + 顶点扰动的单位石块网格, 供成百上千实例共享 (省内存)。"""
    meshes = []
    for i in range(count):
        rnd = random.Random(seed + i * 13)
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        try:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=0.14, offset_type="OFFSET",
                            segments=2, profile=0.5, affect="EDGES", clamp_overlap=True)
        except Exception as e:  # pragma: no cover
            _warn("石块 bevel 失败: %s" % e)
        for v in bm.verts:
            v.co += Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1))) * 0.04
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        me = bpy.data.meshes.new("StoneVar_%d" % i)
        bm.to_mesh(me)
        bm.free()
        for p in me.polygons:
            p.use_smooth = True
        me.materials.append(mat)
        me.update()
        meshes.append(me)
    return meshes


def stone_face(col, variants, origin, u_dir, v_dir, n_dir, u0, u1, v0, v1, hole=None,
               seed=1, prefix="Stone", row_range=(0.15, 0.21), w_range=(0.17, 0.36),
               depth=0.13, protrude=(0.012, 0.05), gap=0.012):
    """在 origin 平面上按错缝 (running bond) 排布立体石块实例。"""
    rnd = random.Random(seed)
    origin = Vector(origin)
    u = Vector(u_dir).normalized()
    v = Vector(v_dir).normalized()
    n = Vector(n_dir).normalized()
    base_rot = Matrix((u, v, n)).transposed()
    objs = []
    va = v0
    row = 0
    idx = 0
    while va < v1 - 0.04:
        rh = rnd.uniform(*row_range)
        vb = min(va + rh, v1)
        segs = row_segments(u0, u1, va, vb, [hole] if hole else [])
        for (sa, ea, _sb, _eb) in segs:
            uu = sa + (rnd.uniform(0.03, w_range[0]) if row % 2 else 0.0)
            while uu < ea - 0.05:
                w = rnd.uniform(*w_range)
                if uu + w > ea - 0.07:
                    w = ea - uu
                if w < 0.06:
                    break
                cu = uu + w * 0.5
                cv = (va + vb) * 0.5
                prot = rnd.uniform(*protrude)
                rot = base_rot @ Matrix.Rotation(rnd.uniform(-0.06, 0.06), 3, "Z") \
                    @ Matrix.Rotation(rnd.uniform(-0.04, 0.04), 3, "X") \
                    @ Matrix.Rotation(rnd.uniform(-0.04, 0.04), 3, "Y")
                me = rnd.choice(variants)
                ob = bpy.data.objects.new("%s_%s_%03d" % (prefix, "r%02d" % row, idx), me)
                link_obj(ob, col)
                ob.matrix_world = (Matrix.Translation(origin + u * cu + v * cv + n * (prot - depth * 0.5))
                                   @ rot.to_4x4()
                                   @ Matrix.Diagonal((w - gap, (vb - va) - gap, depth, 1.0)))
                objs.append(ob)
                idx += 1
                uu += w + gap
        va = vb
        row += 1
    return objs


def make_log_mesh(mat_bark, mat_end, segs=14):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                          radius1=1.0, radius2=0.93, depth=1.0)
    rnd = random.Random(99)
    for v in bm.verts:
        if abs(v.co.z) < 0.49:
            ang = math.atan2(v.co.y, v.co.x)
            k = 1.0 + 0.05 * math.sin(ang * 3.0) + rnd.uniform(-0.03, 0.03)
            v.co.x *= k
            v.co.y *= k
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    for f in bm.faces:
        f.material_index = 1 if abs(f.normal.z) > 0.8 else 0
        f.smooth = abs(f.normal.z) < 0.8
    me = bpy.data.meshes.new("LogMesh")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat_bark)
    me.materials.append(mat_end)
    me.update()
    return me


def make_ember_mesh(mat, seed=3):
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    for v in bm.verts:
        v.co *= 1.0 + rnd.uniform(-0.28, 0.28)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new("EmberMesh")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    me.update()
    return me


def make_flame_tongue_mesh(name, height, radius, segs=10, rings=22, seed=0, lean=(0.0, 0.0), curl=1.0):
    """细长扭曲的柴火火舌网格: 根部收窄 / 中下段最宽 / 细尖, 截面略扁,
    中轴线沿高度做 S 形扭摆 (真实火舌而不是水滴)。返回 (mesh, verts, height, radius)。"""
    rnd = random.Random(seed)
    p0 = rnd.uniform(0.0, 6.283)
    p1 = rnd.uniform(0.0, 6.283)
    k1 = rnd.uniform(2.4, 3.8)
    k2 = rnd.uniform(3.2, 4.6)
    amp = 1.10 * radius * curl
    flat = rnd.uniform(0.55, 0.80)

    def prof(t):
        grow = 0.30 + 0.70 * math.sin(min(1.0, t / 0.26) * math.pi * 0.5)
        return radius * grow * (0.86 * ((1.0 - t) ** 0.55) + 0.14 * ((1.0 - t) ** 0.15))

    def axis(t):
        w = 0.18 + 0.82 * (t ** 0.7)
        ax = lean[0] * (t ** 1.3) + amp * w * math.sin(3.6 * t + p0)
        ay = lean[1] * (t ** 1.3) + amp * 0.6 * w * math.cos(3.0 * t + p1)
        return ax, ay

    verts = [Vector((0.0, 0.0, 0.0))]                       # 底部封口中心
    for i in range(rings):
        t = i / float(rings)
        r = prof(t)
        ax, ay = axis(t)
        for j in range(segs):
            ang = 2.0 * math.pi * j / segs
            lob = 1.0 + 0.18 * math.sin(2.0 * ang + 7.0 * t + p0)
            verts.append(Vector((ax + r * lob * math.cos(ang),
                                 ay + r * lob * flat * math.sin(ang),
                                 height * t)))
    tx, ty = axis(1.0)
    verts.append(Vector((tx, ty, height)))                  # 细尖
    faces = []
    for j in range(segs):
        faces.append((0, 1 + j, 1 + (j + 1) % segs))
    for i in range(rings - 1):
        a = 1 + i * segs
        b = a + segs
        for j in range(segs):
            j2 = (j + 1) % segs
            faces.append((a + j, b + j, b + j2, a + j2))
    top = len(verts) - 1
    a = 1 + (rings - 1) * segs
    for j in range(segs):
        faces.append((a + j, top, a + (j + 1) % segs))
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    for p in me.polygons:
        p.use_smooth = True
    return me, verts, height, radius


def build_fireplace(scene, col, M):
    info = {}
    rnd = random.Random(4242)
    cx, cy = FIREPLACE["cx"], FIREPLACE["cy"]
    w, d, mz = FIREPLACE["w"], FIREPLACE["d"], FIREPLACE["mantel_z"]
    x0, x1 = cx - w / 2.0, cx + w / 2.0
    y0, y1 = cy - d / 2.0, cy + d / 2.0
    zt = ROOM["z_max"]
    fb0, fb1 = cx - FIRE_HALF_W, cx + FIRE_HALF_W
    fb_y1 = y0 + 0.50

    # ---- 炉体 (深色石, 后期被石块实例覆盖) --------------------------------
    bm = bmesh.new()
    add_box(bm, x0, fb0, y0, y1, 0.0, zt)
    add_box(bm, fb1, x1, y0, y1, 0.0, zt)
    add_box(bm, fb0, fb1, fb_y1, y1, 0.0, FIRE_APEX)
    add_box(bm, fb0, fb1, y0, fb_y1, FIRE_APEX, zt)
    add_arch_infill(bm, cx, FIRE_SPRING, FIRE_HALF_W, FIRE_HALF_W, FIRE_APEX + 0.002, y0, fb_y1)
    info["body"] = bm_to_obj(bm, "FP_Body", col, M["stone_dark"])

    # ---- 炉前石板 + 炉膛底 ------------------------------------------------
    bm = bmesh.new()
    add_box(bm, cx - 0.95, cx + 0.95, y0 - 0.44, y0 + 0.02, 0.0, 0.055)
    add_box(bm, fb0, fb1, y0, fb_y1, 0.0, 0.055)
    info["hearth"] = bm_to_obj(bm, "FP_Hearth", col, M["stone"], bevel=0.008)

    # ---- 错缝石块实例 -----------------------------------------------------
    variants = make_stone_variants(M["stone"])
    info["stone_variants"] = len(variants)

    def fb_hole(z):
        if z < 0.0 or z > FIRE_APEX:
            return None
        if z <= FIRE_SPRING:
            return (fb0, fb1)
        hw = math.sqrt(max(0.0, FIRE_HALF_W ** 2 - (z - FIRE_SPRING) ** 2))
        return (cx - hw, cx + hw)

    faces = [
        ("Front", (0.0, y0, 0.0), (1, 0, 0), (0, 0, 1), (0, -1, 0), x0, x1, 0.0, zt, fb_hole, 11),
        ("Left", (x0, 0.0, 0.0), (0, 1, 0), (0, 0, 1), (-1, 0, 0), y0, y1, 0.0, zt, None, 12),
        ("Right", (x1, 0.0, 0.0), (0, 1, 0), (0, 0, 1), (1, 0, 0), y0, y1, 0.0, zt, None, 13),
        ("InL", (fb0, 0.0, 0.0), (0, 1, 0), (0, 0, 1), (1, 0, 0), y0, fb_y1, 0.055, FIRE_SPRING, None, 14),
        ("InR", (fb1, 0.0, 0.0), (0, 1, 0), (0, 0, 1), (-1, 0, 0), y0, fb_y1, 0.055, FIRE_SPRING, None, 15),
        ("Back", (0.0, fb_y1, 0.0), (1, 0, 0), (0, 0, 1), (0, -1, 0), fb0, fb1, 0.055, FIRE_APEX, fb_hole, 16),
    ]
    stones = []
    for (nm, org, ud, vd, nd, ua, ub, va, vb, hole, sd) in faces:
        stones += stone_face(col, variants, org, ud, vd, nd, ua, ub, va, vb, hole=hole,
                             seed=sd, prefix="FP_Stone_" + nm)

    # ---- 拱券石 (voussoirs) + 门垛石 --------------------------------------
    n_v = 11
    ring_depth = 0.15
    ring_len = 0.15
    r_mid = FIRE_HALF_W + ring_len * 0.5
    for i in range(n_v):
        ang = math.pi * (i + 0.5) / n_v
        px = cx - r_mid * math.cos(ang)
        pz = FIRE_SPRING + r_mid * math.sin(ang)
        radial = Vector((-math.cos(ang), 0.0, math.sin(ang)))
        tangent = Vector((math.sin(ang), 0.0, math.cos(ang)))
        nrm = Vector((0.0, -1.0, 0.0))
        rot = Matrix((tangent, radial, nrm)).transposed()
        ob = bpy.data.objects.new("FP_Voussoir_%02d" % i, rnd.choice(variants))
        link_obj(ob, col)
        arc = math.pi * r_mid / n_v
        ob.matrix_world = (Matrix.Translation(Vector((px, y0, pz)) + nrm * (0.062 - ring_depth * 0.5))
                           @ rot.to_4x4()
                           @ Matrix.Diagonal((arc * 0.9, ring_len, ring_depth, 1.0)))
        stones.append(ob)
    for side in (-1.0, 1.0):
        za = 0.055
        k = 0
        while za < FIRE_SPRING - 0.05:
            hh = min(rnd.uniform(0.13, 0.19), FIRE_SPRING - za)
            ww = 0.20 if k % 2 else 0.27
            ob = bpy.data.objects.new("FP_Jamb_%s_%02d" % ("L" if side < 0 else "R", k),
                                      rnd.choice(variants))
            link_obj(ob, col)
            ob.matrix_world = (Matrix.Translation(Vector((cx + side * (FIRE_HALF_W + ww * 0.5),
                                                          y0, za + hh * 0.5))
                                                   + Vector((0.0, -1.0, 0.0)) * (0.058 - 0.075))
                               @ Matrix.Rotation(rnd.uniform(-0.03, 0.03), 4, "Y")
                               @ Matrix.Diagonal((ww, hh - 0.01, 0.15, 1.0)))
            stones.append(ob)
            za += hh
            k += 1
    info["stones"] = len(stones)

    # ---- 厚实胡桃木壁炉架台面 --------------------------------------------
    bm = bmesh.new()
    add_box(bm, cx - 0.95, cx + 0.95, y0 - 0.11, y1, mz - 0.09, mz)          # 台面 (顶面 z=1.28)
    add_box(bm, cx - 0.88, cx + 0.88, y0 - 0.055, y0 + 0.02, mz - 0.125, mz - 0.09)
    for sx in (-1.0, 1.0):                                                    # 托牛腿
        add_box(bm, cx + sx * 0.73 - 0.07, cx + sx * 0.73 + 0.07, y0 - 0.09, y0 + 0.02, mz - 0.22, mz - 0.09)
    info["mantel"] = bm_to_obj(bm, "FP_Mantel", col, M["mantel"], bevel=0.008)

    # ---- 锻铁炉栅 ---------------------------------------------------------
    gx0, gx1 = cx - 0.34, cx + 0.34
    gy0, gy1 = y0 + 0.12, y0 + 0.40
    gz = 0.17
    bm = bmesh.new()
    for i in range(9):                                                        # 炉条
        x = gx0 + (gx1 - gx0) * i / 8.0
        add_box(bm, x - 0.008, x + 0.008, gy0, gy1, gz - 0.008, gz + 0.008)
    for y in (gy0 + 0.03, gy1 - 0.03):                                        # 承重横条
        add_box(bm, gx0 - 0.02, gx1 + 0.02, y - 0.012, y + 0.012, gz - 0.03, gz - 0.008)
    for x in (gx0, gx1):                                                      # 支腿
        for y in (gy0 + 0.03, gy1 - 0.03):
            add_box(bm, x - 0.012, x + 0.012, y - 0.012, y + 0.012, 0.055, gz - 0.03)
    for i in range(7):                                                        # 前挡栏
        x = gx0 + (gx1 - gx0) * i / 6.0
        add_box(bm, x - 0.007, x + 0.007, gy0 - 0.014, gy0 + 0.002, gz, gz + 0.20)
    add_box(bm, gx0 - 0.012, gx1 + 0.012, gy0 - 0.016, gy0 + 0.004, gz + 0.20, gz + 0.216)
    info["grate"] = bm_to_obj(bm, "FP_Grate", col, M["iron"], bevel=0.003)

    # ---- 堆叠原木柴火 (共享网格实例) --------------------------------------
    log_mesh = make_log_mesh(M["bark"], M["endgrain"])
    logs = []
    log_specs = []
    for (yy, zz) in ((gy0 + 0.09, 0.0), (gy0 + 0.19, 0.0), (gy0 + 0.29, 0.0),
                     (gy0 + 0.14, 1.0), (gy0 + 0.24, 1.0), (gy0 + 0.19, 2.0)):
        log_specs.append((yy, zz))
    for i, (yy, lvl) in enumerate(log_specs):
        r = rnd.uniform(0.045, 0.058)
        ln = rnd.uniform(0.52, 0.64)
        ob = bpy.data.objects.new("FP_Log_%02d" % i, log_mesh)
        link_obj(ob, col)
        ob.location = (cx + rnd.uniform(-0.04, 0.04), yy, gz + 0.008 + r + lvl * 0.082)
        ob.rotation_euler = (0.0, math.pi / 2.0 + rnd.uniform(-0.05, 0.05), rnd.uniform(-0.10, 0.10))
        ob.scale = (r, r, ln)
        logs.append(ob)
    for i, (dx, yy) in enumerate(((-0.22, gy0 + 0.33), (0.24, gy0 + 0.34))):   # 斜靠的原木
        r = rnd.uniform(0.04, 0.05)
        ob = bpy.data.objects.new("FP_LogLean_%02d" % i, log_mesh)
        link_obj(ob, col)
        ob.location = (cx + dx, yy, gz + 0.20)
        ob.rotation_euler = (rnd.uniform(-0.5, 0.5), math.pi / 2.0 + rnd.uniform(-0.25, 0.25), 0.0)
        ob.scale = (r, r, rnd.uniform(0.45, 0.55))
        logs.append(ob)
    info["logs"] = len(logs)

    # ---- 余烬 (共享网格实例, 橘红炭火光) -----------------------------------
    ember_mesh = make_ember_mesh(M["ember"])
    embers = []
    for i in range(18):
        ob = bpy.data.objects.new("FP_Ember_%02d" % i, ember_mesh)
        link_obj(ob, col)
        s = rnd.uniform(0.022, 0.05)
        ob.location = (cx + rnd.uniform(-0.30, 0.30), gy0 + rnd.uniform(0.02, 0.30),
                       rnd.choice((0.075, 0.19, 0.24)) + rnd.uniform(-0.01, 0.02))
        ob.rotation_euler = (rnd.uniform(0, 6.28), rnd.uniform(0, 6.28), rnd.uniform(0, 6.28))
        ob.scale = (s, s * rnd.uniform(0.7, 1.2), s * rnd.uniform(0.5, 0.9))
        embers.append(ob)
    bed = bpy.data.objects.new("FP_EmberBed", ember_mesh)
    link_obj(bed, col)
    bed.location = (cx, gy0 + 0.16, 0.068)
    bed.scale = (0.33, 0.15, 0.028)
    embers.append(bed)
    info["embers"] = len(embers)

    # ---- 8 股高低错落、细长扭曲跳跃的柴火火舌 (整体宽度比旧版缩小 ~30%) ----
    #   (name, height, radius, mat, dx, dy, dz, phase, lean_x, lean_y)
    flames = []
    flame_specs = [
        ("FP_Flame_00", 0.36, 0.044, M["flame_inner"], -0.010, 0.00, 0.040, 0.0, 0.018, 0.000),
        ("FP_Flame_01", 0.29, 0.040, M["flame_mid"], 0.052, 0.03, 0.025, 1.3, -0.050, 0.004),
        ("FP_Flame_02", 0.24, 0.038, M["flame_mid"], -0.058, 0.01, 0.025, 2.4, 0.054, -0.004),
        ("FP_Flame_03", 0.19, 0.032, M["flame_outer"], 0.090, -0.02, 0.010, 3.6, -0.058, 0.000),
        ("FP_Flame_04", 0.15, 0.030, M["flame_outer"], -0.092, -0.03, 0.010, 4.7, 0.056, 0.006),
        ("FP_Flame_05", 0.26, 0.036, M["flame_outer"], 0.020, 0.07, 0.045, 5.5, 0.024, -0.014),
        ("FP_Flame_06", 0.13, 0.028, M["flame_outer"], -0.030, -0.06, 0.000, 0.9, 0.038, 0.010),
        ("FP_Flame_07", 0.17, 0.030, M["flame_mid"], 0.070, -0.06, 0.000, 2.9, -0.042, 0.008),
    ]
    for (nm, hgt, rad, mat, dx, dy, dz, ph, lx, ly) in flame_specs:
        me, verts, h, r = make_flame_tongue_mesh(nm, hgt, rad, seed=_seed(nm), lean=(lx, ly))
        me.materials.append(mat)
        ob = bpy.data.objects.new(nm, me)
        link_obj(ob, col)
        ob.location = (cx + dx, gy0 + 0.16 + dy, gz + 0.20 + dz)
        ob.shape_key_add(name="Basis")
        for axis, sk in ((0, "SwayX"), (1, "SwayY")):
            kb = ob.shape_key_add(name=sk)
            kb.slider_min = -1.0
            kb.slider_max = 1.0
            for i, v in enumerate(verts):
                t = v.z / h
                amp = 0.62 * r * (t ** 1.5) * (1.0 + 0.6 * t)
                off = Vector((0.0, 0.0, 0.0))
                off[axis] = amp
                off.z = -0.07 * h * (t ** 2)
                kb.data[i].co = v + off
        kb = ob.shape_key_add(name="Curl")          # 跳跃: 火舌拉伸 + 尖端卷曲
        kb.slider_min = -1.0
        kb.slider_max = 1.0
        for i, v in enumerate(verts):
            t = v.z / h
            off = Vector((0.34 * r * (t ** 2.2), -0.20 * r * (t ** 2.2), 0.20 * h * (t ** 1.3)))
            kb.data[i].co = v + off
        key = ob.data.shape_keys
        for k_i, sk in enumerate(("SwayX", "SwayY", "Curl")):
            pts = []
            for f in range(1, FRAMES + 1, 6):
                phs = loop_phase(f)
                pts.append((f, 0.80 * math.sin((2 + k_i) * phs + ph + 1.3 * k_i)
                            + 0.20 * math.sin((5 + 2 * k_i) * phs + ph * 2.0)))
            pts.append((FRAMES, pts[0][1]))
            add_fcurve(key, 'key_blocks["%s"].value' % sk, 0, pts, interp="BEZIER", cyclic=True,
                       action_name=nm + "_Sway")
        flames.append(ob)
    info["flames"] = [f.name for f in flames]

    # ---- 升腾的橘红火星 (共享网格, 1-240 帧严格循环) ----------------------
    spark_mesh = make_ember_mesh(M["spark"], seed=17)
    sparks = []
    for i in range(12):
        ob = bpy.data.objects.new("FP_Spark_%02d" % i, spark_mesh)
        link_obj(ob, col)
        s = rnd.uniform(0.006, 0.011)
        ob.scale = (s, s, s * 1.4)
        bx = cx + rnd.uniform(-0.13, 0.12)
        by = gy0 + 0.16 + rnd.uniform(-0.06, 0.06)
        bz = gz + rnd.uniform(0.34, 0.62)
        ob.location = (bx, by, bz)
        ph1 = rnd.uniform(0.0, 6.283)
        ph2 = rnd.uniform(0.0, 6.283)
        k1 = rnd.choice((1, 2, 3))
        amp = rnd.uniform(0.05, 0.14)
        frames = list(range(1, FRAMES, 12)) + [FRAMES]
        pz, px = [], []
        for f in frames:
            phs = loop_phase(f)
            pz.append((f, bz + amp * (0.5 + 0.5 * math.sin(k1 * phs + ph1))))
            px.append((f, bx + 0.03 * math.sin((k1 + 1) * phs + ph2)))
        add_fcurve(ob, "location", 2, pz, interp="BEZIER", cyclic=True,
                   action_name="FP_Spark_%02d_Action" % i)
        add_fcurve(ob, "location", 0, px, interp="BEZIER", cyclic=True)
        sparks.append(ob)
    info["sparks"] = len(sparks)

    # ---- 暖橘火焰点光 (1 盏, 1-240 帧柔和闪烁循环) ------------------------
    ld = bpy.data.lights.new("FP_FireLight", "POINT")
    ld.color = (1.0, 0.50, 0.19)
    ld.energy = 200.0
    ld.shadow_soft_size = 0.12
    lo = bpy.data.objects.new("FP_FireLight", ld)
    link_obj(lo, col)
    lo.location = (cx, gy0 + 0.16, gz + 0.30)
    pts = []
    for f in range(1, FRAMES + 1, 4):
        ph = loop_phase(f)
        v = 200.0 * (1.0 + 0.10 * math.sin(3.0 * ph + 0.4) + 0.07 * math.sin(7.0 * ph + 1.3)
                     + 0.05 * math.sin(13.0 * ph + 2.1) + 0.03 * math.sin(29.0 * ph + 0.7))
        pts.append((f, v))
    pts.append((FRAMES, pts[0][1]))
    add_fcurve(ld, "energy", 0, pts, interp="BEZIER", cyclic=True, action_name="FP_FireLight_Flicker")
    info["fire_light"] = lo
    info["fire_light_base_energy"] = 200.0
    return info


# ----------------------------------------------------------------------------
#  3) 北墙结霜格子拱窗
# ----------------------------------------------------------------------------
def _arch_points(cx, a, b, spring, zb, segs=22):
    pts = [(cx - a, zb), (cx + a, zb), (cx + a, spring)]
    for i in range(1, segs):
        ang = math.pi * i / segs
        pts.append((cx + a * math.cos(ang), spring + b * math.sin(ang)))
    pts.append((cx - a, spring))
    return pts


def build_window(scene, col, M):
    info = {}
    cx = WINDOW["cx"]
    yw = WINDOW["y"]
    zb = WINDOW["z_bot"]
    zt = WINDOW["z_top"]
    a, b, spring = WIN_A, WIN_B, WIN_SPRING
    frame_w = 0.075
    yf, yb = yw - 0.07, yw + 0.07

    outer = _arch_points(cx, a + 0.03, b + 0.03, spring, zb - 0.03)
    inner = _arch_points(cx, a - frame_w, b - frame_w, spring, zb + frame_w)
    bm = bmesh.new()
    n = len(outer)
    of = [bm.verts.new((x, yf, z)) for (x, z) in outer]
    ob_ = [bm.verts.new((x, yb, z)) for (x, z) in outer]
    inf = [bm.verts.new((x, yf, z)) for (x, z) in inner]
    inb = [bm.verts.new((x, yb, z)) for (x, z) in inner]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((of[i], of[j], inf[j], inf[i]))
        bm.faces.new((ob_[j], ob_[i], inb[i], inb[j]))
        bm.faces.new((of[j], of[i], ob_[i], ob_[j]))
        bm.faces.new((inf[i], inf[j], inb[j], inb[i]))
    info["frame"] = bm_to_obj(bm, "Win_Frame", col, M["winframe"], bevel=0.006)

    # ---- 窗台 + 托板 ------------------------------------------------------
    bm = bmesh.new()
    add_box(bm, cx - a - 0.08, cx + a + 0.08, yw - 0.14, yw + 0.07, zb - 0.045, zb)
    add_box(bm, cx - a + 0.02, cx + a - 0.02, yw - 0.10, yw - 0.03, zb - 0.11, zb - 0.045)
    info["sill"] = bm_to_obj(bm, "Win_Sill", col, M["winframe"], bevel=0.006)

    # ---- 十字格子棂 -------------------------------------------------------
    a_in, b_in = a - frame_w, b - frame_w
    bm = bmesh.new()
    for vx in (cx - a_in / 3.0, cx + a_in / 3.0):
        z_top = spring + b_in * math.sqrt(max(0.0, 1.0 - ((vx - cx) / a_in) ** 2))
        add_box(bm, vx - 0.017, vx + 0.017, yw - 0.03, yw + 0.02, zb + frame_w, z_top)
    for hz in (zb + 0.52, spring):
        add_box(bm, cx - a_in, cx + a_in, yw - 0.03, yw + 0.02, hz - 0.017, hz + 0.017)
    info["muntins"] = bm_to_obj(bm, "Win_Muntins", col, M["winframe"], bevel=0.004)

    # ---- 薄玻璃片 (带 frost_edge 顶点属性) --------------------------------
    step = 0.055
    nx = int(round((2.0 * a) / step))
    nz = int(round((zt - zb) / step))
    verts = []
    edges = []
    for j in range(nz + 1):
        for i in range(nx + 1):
            x = cx - a + 2.0 * a * i / nx
            z = zb + (zt - zb) * j / nz
            verts.append((x, yw, z))
            d_side = a - abs(x - cx)
            d_bot = z - zb
            if z <= spring:
                d_arch = 10.0
            else:
                rho = math.sqrt(((x - cx) / a) ** 2 + ((z - spring) / b) ** 2)
                d_arch = (1.0 - rho) * min(a, b)
            d = max(0.0, min(d_side, d_bot, d_arch))
            f_edge = max(0.0, min(1.0, 1.0 - d / 0.24))
            f_bot = max(0.0, min(1.0, 1.0 - (z - zb) / 0.34)) * 0.85
            edges.append(max(f_edge, f_bot))
    faces = []
    for j in range(nz):
        for i in range(nx):
            v0 = j * (nx + 1) + i
            faces.append((v0, v0 + 1, v0 + nx + 2, v0 + nx + 1))
    me = bpy.data.meshes.new("Win_Glass")
    me.from_pydata(verts, [], faces)
    me.update()
    att = me.attributes.new("frost_edge", "FLOAT", "POINT")
    for i, v in enumerate(edges):
        att.data[i].value = v
    me.materials.append(M["glass"])
    gob = bpy.data.objects.new("Win_Glass", me)
    link_obj(gob, col)
    info["glass"] = gob

    # ---- 窗台薄霜/雪边 ----------------------------------------------------
    bm = bmesh.new()
    sx0, sx1 = cx - a - 0.06, cx + a + 0.06
    sy0, sy1 = yw - 0.13, yw + 0.06
    nx2, ny2 = 40, 8
    grid = []
    for j in range(ny2 + 1):
        row = []
        for i in range(nx2 + 1):
            x = sx0 + (sx1 - sx0) * i / nx2
            yy = sy0 + (sy1 - sy0) * j / ny2
            ex = min(x - sx0, sx1 - x) / 0.10
            ey = min(yy - sy0, sy1 - yy) / 0.035
            k = max(0.0, min(1.0, min(ex, ey)))
            hgt = (0.012 + 0.014 * (0.5 + 0.5 * mnoise.noise(Vector((x * 5.0, yy * 5.0, 0.7))))) * k
            row.append(bm.verts.new((x, yy, zb + 0.001 + hgt)))
        grid.append(row)
    for j in range(ny2):
        for i in range(nx2):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    info["frost"] = bm_to_obj(bm, "Win_SillFrost", col, M["frost"], smooth=True)
    return info


# ----------------------------------------------------------------------------
#  4) 窗外圣诞雪夜松林
# ----------------------------------------------------------------------------
OUT_X0, OUT_X1 = -9.0, 9.0
OUT_Y0, OUT_Y1 = 4.2, 17.0
TREE_Y0, TREE_Y1 = 6.2, 16.5          # 室外松树全部后移到这里, 不贴在窗户上


def terrain_h(x, y):
    """窗外雪丘陵高度 (靠近木屋处压平, 保证窗内视野不被遮挡)。"""
    t = max(0.0, min(1.0, (y - OUT_Y0) / (OUT_Y1 - OUT_Y0)))
    base = 0.90 + 0.62 * t
    h = (base + 0.55 * mnoise.noise(Vector((x * 0.17, y * 0.17, 0.3)))
         + 0.16 * mnoise.noise(Vector((x * 0.52, y * 0.52, 1.7))))
    if t < 0.08:
        k = t / 0.08
        h = 0.90 + (h - 0.90) * k
    return h


def _add_fir_branch(bm, base, ang, length, lift, droop, width, bend, segs=4, sides=4):
    """单根下垂细枝: 从树干向外先微扬后下垂, 截面扁圆并向枝梢收细。"""
    ca, sa = math.cos(ang), math.sin(ang)
    rings = []
    for i in range(segs + 1):
        s = i / float(segs)
        rad = length * s
        z = base.z + length * (lift * s - droop * (s ** 1.9))
        off = bend * length * math.sin(s * math.pi)
        cx = base.x + ca * rad - sa * off
        cy = base.y + sa * rad + ca * off
        w = width * (1.0 - 0.86 * s)
        ring = []
        for j in range(sides):
            a2 = 2.0 * math.pi * j / sides
            u = math.cos(a2) * w
            v = math.sin(a2) * w * 0.58
            ring.append(bm.verts.new((cx - sa * u, cy + ca * u, z + v)))
        rings.append(ring)
    tip = bm.verts.new((base.x + ca * length * 1.03, base.y + sa * length * 1.03,
                        base.z + length * (lift - droop * 1.08)))
    for i in range(segs):
        for j in range(sides):
            j2 = (j + 1) % sides
            bm.faces.new((rings[i][j], rings[i][j2], rings[i + 1][j2], rings[i + 1][j]))
    for j in range(sides):
        bm.faces.new((rings[segs][j], rings[segs][(j + 1) % sides], tip))


def _add_snow_puff(bm, center, size, rnd):
    """枝条上方蓬松的雪团 (法线朝上 -> 覆雪材质自动发白)。"""
    mtx = (Matrix.Translation(center)
           @ Matrix.Rotation(rnd.uniform(0.0, 6.283), 4, "Z")
           @ Matrix.Diagonal((size * rnd.uniform(1.0, 1.5), size * rnd.uniform(0.9, 1.3),
                              size * 0.62, 1.0)))
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0, matrix=mtx)


def make_fir_mesh(name, height, base_r, tiers, mat, seed):
    """真实冷杉剪影: 细树干 + 多层轮生细密下垂分枝 + 枝上蓬松覆雪团。
    共享网格 -> 全部实例化, 内存占用极低。"""
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=7,
                          radius1=base_r * 0.085, radius2=base_r * 0.018, depth=height * 0.97,
                          matrix=Matrix.Translation((0.0, 0.0, height * 0.485)))
    z0 = height * 0.13
    span = height * 0.84
    for i in range(tiers):
        t = i / float(max(1, tiers - 1))
        zc = z0 + span * (t ** 0.93)                     # 下部层间距略大, 向上渐密
        skirt = 0.74 + 0.26 * min(1.0, i / 2.0)          # 最底层略收成自然裙摆
        r = (base_r * ((1.0 - t) ** 0.90) * skirt + 0.04) * rnd.uniform(0.90, 1.08)
        n_b = 7 if t < 0.55 else (6 if t < 0.82 else 5)
        a0 = rnd.uniform(0.0, 6.283)
        for k in range(n_b):
            ang = a0 + 2.0 * math.pi * k / n_b + rnd.uniform(-0.26, 0.26)
            ln = r * rnd.uniform(0.78, 1.12)
            droop = rnd.uniform(0.22, 0.42) * (0.55 + 0.45 * (1.0 - t))
            lift = rnd.uniform(0.04, 0.14)
            width = max(0.040, 0.105 * (1.0 - 0.55 * t)) * rnd.uniform(0.85, 1.20)
            bend = rnd.uniform(-0.10, 0.10)
            base = Vector((0.0, 0.0, zc + rnd.uniform(-0.05, 0.05) * span / tiers * 4.0))
            _add_fir_branch(bm, base, ang, ln, lift, droop, width, bend)
            if rnd.random() < 0.60:                       # 枝条中段上方的蓬松雪团
                s = rnd.uniform(0.28, 0.60)
                ca, sa = math.cos(ang), math.sin(ang)
                off = bend * ln * math.sin(s * math.pi)
                pz = base.z + ln * (lift * s - droop * (s ** 1.9)) + width * 0.40
                cen = Vector((base.x + ca * ln * s - sa * off, base.y + sa * ln * s + ca * off, pz))
                _add_snow_puff(bm, cen, width * rnd.uniform(0.95, 1.30), rnd)
    # 树尖细长雪顶
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=6,
                          radius1=base_r * 0.09, radius2=0.004, depth=height * 0.10,
                          matrix=Matrix.Translation((0.0, 0.0, height * 0.99)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    me.update()
    return me


def make_snowflake_meshes(mat):
    meshes = []
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    for v in bm.verts:
        v.co.y *= 0.35
    me = bpy.data.meshes.new("Snowflake_A")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    me.update()
    meshes.append(me)

    bm = bmesh.new()                                   # 六角星片
    verts = []
    for k in range(12):
        ang = 2.0 * math.pi * k / 12.0
        r = 1.0 if k % 2 == 0 else 0.42
        verts.append((r * math.cos(ang), 0.0, r * math.sin(ang)))
    vs = [bm.verts.new(p) for p in verts]
    c = bm.verts.new((0.0, 0.18, 0.0))
    for k in range(12):
        bm.faces.new((vs[k], vs[(k + 1) % 12], c))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me2 = bpy.data.meshes.new("Snowflake_B")
    bm.to_mesh(me2)
    bm.free()
    me2.materials.append(mat)
    me2.update()
    meshes.append(me2)
    return meshes


def build_outdoor(scene, col, M):
    info = {}
    rnd = random.Random(20241225)

    # ---- 起伏厚雪丘陵 -----------------------------------------------------
    nx, ny = 64, 56
    verts = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x = OUT_X0 + (OUT_X1 - OUT_X0) * i / nx
            y = OUT_Y0 + (OUT_Y1 - OUT_Y0) * j / ny
            verts.append((x, y, terrain_h(x, y)))
    faces = []
    for j in range(ny):
        for i in range(nx):
            v0 = j * (nx + 1) + i
            faces.append((v0, v0 + 1, v0 + nx + 2, v0 + nx + 1))
    me = bpy.data.meshes.new("Outdoor_SnowHills")
    me.from_pydata(verts, [], faces)
    me.update()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(M["snow_hill"])
    hills = bpy.data.objects.new("Outdoor_SnowHills", me)
    link_obj(hills, col)
    info["hills"] = hills

    # ---- 覆雪冷杉: 3 个共享网格 + N 个实例 (全部后移到 Y∈[6.2, 16.5]) ----
    variants = [make_fir_mesh("FirMesh_A", 4.2, 0.80, 11, M["fir"], 1),
                make_fir_mesh("FirMesh_B", 5.0, 0.90, 13, M["fir"], 2),
                make_fir_mesh("FirMesh_C", 3.6, 0.70, 10, M["fir"], 3)]
    base_h = [4.2, 5.0, 3.6]
    # 近处只放两侧, 留出正对窗户的冰蓝雪坡视野; 中远处才填补中间
    pts = [(-2.70, 7.5, 4.6), (4.30, 8.0, 4.2), (-3.90, 9.8, 5.2), (5.80, 10.4, 5.0),
           (0.15, 12.8, 6.0), (3.00, 13.6, 5.6), (-1.60, 15.4, 6.2), (1.40, 16.1, 5.4),
           (1.95, 14.6, 6.4), (-0.70, 16.2, 6.0)]
    while len(pts) < TREE_COUNT:
        x = rnd.uniform(-7.5, 7.5)
        y = rnd.uniform(TREE_Y0 + 0.1, TREE_Y1 - 0.1)
        if y < 10.6:
            if -1.9 < x < 3.7:                  # 近景中间留空 (不挡窗口)
                continue
            if rnd.random() < 0.45:             # 近景两侧也少放, 让更多树错落在远处
                continue
        if all((x - px) ** 2 + (y - py) ** 2 > 1.7 ** 2 for (px, py, _h) in pts):
            pts.append((x, y, rnd.uniform(3.6, 6.4)))
    trees = []
    for i, (x, y, h) in enumerate(pts):
        y = min(max(y, TREE_Y0), TREE_Y1)
        vi = i % len(variants)
        ob = bpy.data.objects.new("Outdoor_Fir_%02d" % i, variants[vi])
        link_obj(ob, col)
        s = h / base_h[vi]
        ob.location = (x, y, terrain_h(x, y) - 0.18)
        ob.rotation_euler = (0.0, 0.0, rnd.uniform(0.0, 6.283))
        ob.scale = (s, s, s)
        trees.append(ob)
    info["trees"] = len(trees)
    info["tree_meshes"] = len({t.data.name for t in trees})

    # ---- 300+ 片缓缓飘落的 3D 雪花 (1-240 帧位置动画, 共享网格) -----------
    flake_meshes = make_snowflake_meshes(M["snowflake"])
    flakes = []
    for i in range(SNOWFLAKE_COUNT):
        if i % 5 < 2:      # 约 40% 落在窗外视野走廊内 (更近更大 -> 清晰可见)
            x = rnd.uniform(-1.8, 3.6)
            y = rnd.uniform(4.4, 9.5)
            s = rnd.uniform(0.018, 0.036)
        else:
            x = rnd.uniform(OUT_X0 + 0.5, OUT_X1 - 0.5)
            y = rnd.uniform(OUT_Y0 + 0.1, OUT_Y1 - 0.4)
            s = rnd.uniform(0.014, 0.030)
        z_top = rnd.uniform(5.6, 7.2)
        z_bot = terrain_h(x, y) - 0.25
        ob = bpy.data.objects.new("Snowflake_%03d" % i, flake_meshes[i % 2])
        link_obj(ob, col)
        ob.scale = (s, s, s)
        ob.rotation_euler = (rnd.uniform(0, 6.283), rnd.uniform(0, 6.283), 0.0)
        amp_x = rnd.uniform(0.10, 0.42)
        amp_y = rnd.uniform(0.06, 0.25)
        ph1 = rnd.uniform(0.0, 6.283)
        ph2 = rnd.uniform(0.0, 6.283)
        k1 = rnd.choice((1, 2))
        k2 = rnd.choice((1, 2))
        z_off = rnd.uniform(0.0, 1.0)          # 让各片雪花在循环中错开
        z1 = z_top - (z_top - z_bot) * z_off
        z2 = z1 - (z_top - z_bot)
        ob.location = (x, y, z1)
        # Z: 线性下落 + 循环; X/Y: 正弦漂移 (整数倍周期 -> 严格循环)
        add_fcurve(ob, "location", 2, [(1, z1), (FRAMES, z2)], interp="LINEAR", cyclic=True,
                   action_name="Snowflake_%03d_Action" % i)
        frames = list(range(1, FRAMES, 20)) + [FRAMES]
        px, py = [], []
        for f in frames:
            ph = loop_phase(f)
            px.append((f, x + amp_x * math.sin(k1 * ph + ph1)))
            py.append((f, y + amp_y * math.sin(k2 * ph + ph2)))
        add_fcurve(ob, "location", 0, px, interp="BEZIER", cyclic=True)
        add_fcurve(ob, "location", 1, py, interp="BEZIER", cyclic=True)
        add_fcurve(ob, "rotation_euler", 2, [(1, 0.0), (FRAMES, 2.0 * math.pi)], interp="LINEAR",
                   cyclic=True)
        flakes.append(ob)
    info["snowflakes"] = len(flakes)
    info["snowflake_meshes"] = len({f.data.name for f in flakes})

    # ---- 冷冰蓝月光直射灯 (从窗外斜射进木屋) ------------------------------
    sd = bpy.data.lights.new("Moon_SunLight", "SUN")
    sd.color = (0.50, 0.72, 1.0)
    sd.energy = 3.9
    sd.angle = math.radians(1.6)
    so = bpy.data.objects.new("Moon_SunLight", sd)
    link_obj(so, col)
    d = Vector((-0.18, -1.0, -0.55)).normalized()
    so.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    so.location = (WINDOW["cx"] - 2.5, 12.0, 7.5)
    info["moon_light"] = so
    return info


# ----------------------------------------------------------------------------
#  对外入口
# ----------------------------------------------------------------------------
def build_room(scene):
    """构建房间建筑 + 壁炉 + 拱窗 + 窗外雪夜松林。返回信息字典。"""
    NODE_WARNINGS.clear()
    col_room = ensure_collection("Room_Architecture")
    col_out = ensure_collection("Outdoor_Snow")
    M = build_materials()

    info = {"collections": {"room": col_room.name, "outdoor": col_out.name}}
    info["architecture"] = build_architecture(scene, col_room, M)
    info["fireplace"] = build_fireplace(scene, col_room, M)
    info["window"] = build_window(scene, col_room, M)
    info["outdoor"] = build_outdoor(scene, col_out, M)
    try:
        bpy.context.view_layer.update()      # 让实例的 matrix_world 生效 (纯 CPU, 无渲染)
    except Exception as e:  # pragma: no cover
        _warn("view_layer.update 失败: %s" % e)
    info["materials"] = sorted(m.name for m in M.values())
    info["node_warnings"] = list(NODE_WARNINGS)
    info["frame_range"] = (1, FRAMES)
    info["fps"] = FPS
    return info


# ----------------------------------------------------------------------------
#  自测 (纯 CPU 构建校验, 不渲染, 不启用 GPU)
# ----------------------------------------------------------------------------
def _bbox(objs):
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for ob in objs:
        if ob.type != "MESH":
            continue
        for c in ob.bound_box:
            p = ob.matrix_world @ Vector(c)
            lo.x = min(lo.x, p.x)
            lo.y = min(lo.y, p.y)
            lo.z = min(lo.z, p.z)
            hi.x = max(hi.x, p.x)
            hi.y = max(hi.y, p.y)
            hi.z = max(hi.z, p.z)
    return lo, hi


def _self_test():
    print("=" * 72)
    print("[mod_room] 自测开始 — 纯 CPU 构建校验, 不渲染, 不启用 GPU")
    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for me in list(bpy.data.meshes):
        bpy.data.meshes.remove(me)
    scene.frame_start = 1
    scene.frame_end = FRAMES
    try:
        scene.cycles.device = "CPU"
    except Exception:
        pass

    errors = []
    info = build_room(scene)

    # 1) Collection
    for cn in ("Room_Architecture", "Outdoor_Snow"):
        if cn not in bpy.data.collections:
            errors.append("缺少 Collection: %s" % cn)
    col_room = bpy.data.collections["Room_Architecture"]
    col_out = bpy.data.collections["Outdoor_Snow"]
    n_room = len(col_room.objects)
    n_out = len(col_out.objects)
    print("[mod_room] Room_Architecture 物体数: %d" % n_room)
    print("[mod_room] Outdoor_Snow      物体数: %d" % n_out)
    if n_room < 50 or n_out < 300:
        errors.append("物体数量异常: room=%d outdoor=%d" % (n_room, n_out))

    # 2) 包围盒
    lo, hi = _bbox(col_room.objects)
    print("[mod_room] 室内包围盒: min=(%.2f, %.2f, %.2f) max=(%.2f, %.2f, %.2f)"
          % (lo.x, lo.y, lo.z, hi.x, hi.y, hi.z))
    if lo.x < ROOM["x_min"] - 1.0 or hi.x > ROOM["x_max"] + 1.0:
        errors.append("室内 X 越界: %s %s" % (lo.x, hi.x))
    if lo.z < -0.5 or hi.z > ROOM["z_max"] + 0.5:
        errors.append("室内 Z 越界: %s %s" % (lo.z, hi.z))
    lo2, hi2 = _bbox(col_out.objects)
    print("[mod_room] 室外包围盒: min=(%.2f, %.2f, %.2f) max=(%.2f, %.2f, %.2f)"
          % (lo2.x, lo2.y, lo2.z, hi2.x, hi2.y, hi2.z))
    if hi2.y < 10.0 or lo2.y > 5.0:
        errors.append("室外范围异常: y %.2f..%.2f" % (lo2.y, hi2.y))

    # 3) 材质节点兼容性 (Blender 4.3 Principled 输入名)
    required = ("Base Color", "Metallic", "Roughness", "Normal", "Subsurface Weight",
                "Coat Weight", "Emission Color", "Emission Strength", "Transmission Weight",
                "Specular IOR Level", "Sheen Weight", "Alpha")
    n_mat = 0
    n_link = 0
    for m in bpy.data.materials:
        if not m.use_nodes or m.node_tree is None:
            continue
        n_mat += 1
        for link in m.node_tree.links:
            n_link += 1
            if not link.is_valid:
                errors.append("无效节点连线: %s" % m.name)
        for node in m.node_tree.nodes:
            if node.bl_idname == "ShaderNodeBsdfPrincipled":
                for nm in required:
                    if node.inputs.get(nm) is None:
                        errors.append("材质 %s 的 Principled 缺少输入 '%s'" % (m.name, nm))
    print("[mod_room] 材质数: %d, 节点连线数: %d" % (n_mat, n_link))
    if info["node_warnings"]:
        errors.extend(info["node_warnings"])
    if n_mat < 15:
        errors.append("材质数量异常: %d" % n_mat)

    # 4) 实例化共享网格
    def _inst(col_objs, prefix):
        objs = [o for o in col_objs if o.name.startswith(prefix)]
        meshes = {o.data.name for o in objs}
        return len(objs), len(meshes)

    for prefix, lo_n, hi_n in (("Outdoor_Fir", 18, 24), ("Snowflake", 300, 400),
                               ("FP_Stone", 60, 2000)):
        n_o, n_m = _inst(col_out.objects if prefix != "FP_Stone" else col_room.objects, prefix)
        print("[mod_room] 实例 %-12s 物体=%d 共享网格=%d" % (prefix, n_o, n_m))
        if not (lo_n <= n_o <= hi_n):
            errors.append("%s 实例数 %d 不在 [%d,%d]" % (prefix, n_o, lo_n, hi_n))
        if n_m >= n_o:
            errors.append("%s 未共享网格数据" % prefix)

    # 5) 动画: 1-240 帧严格循环
    fire = bpy.data.objects.get("FP_FireLight")
    if fire is None or fire.type != "LIGHT":
        errors.append("缺少壁炉点光 FP_FireLight")
    else:
        fcs = fire.data.animation_data.action.fcurves
        has_cyc = any(m.type == "CYCLES" for fc in fcs for m in fc.modifiers)
        print("[mod_room] 壁炉点光 fcurve=%d 循环修改器=%s" % (len(fcs), has_cyc))
        if not has_cyc:
            errors.append("壁炉点光缺少循环修改器")
        scene.frame_set(1)
        e1 = fire.data.energy
        scene.frame_set(120)
        e2 = fire.data.energy
        scene.frame_set(FRAMES)
        e3 = fire.data.energy
        print("[mod_room] 火焰光能量 f1=%.2f f120=%.2f f240=%.2f" % (e1, e2, e3))
        if abs(e1 - e3) > 1e-3:
            errors.append("火焰光 1/240 帧不闭合: %.3f vs %.3f" % (e1, e3))
        if abs(e1 - e2) < 1e-3:
            errors.append("火焰光没有闪烁变化")
    moon = bpy.data.objects.get("Moon_SunLight")
    if moon is None or moon.type != "LIGHT" or moon.data.type != "SUN":
        errors.append("缺少冷蓝月光直射灯")
    else:
        print("[mod_room] 月光: color=(%.2f,%.2f,%.2f) energy=%.2f"
              % (moon.data.color[0], moon.data.color[1], moon.data.color[2], moon.data.energy))
    fl = [o for o in col_room.objects if o.name.startswith("FP_Flame")]
    print("[mod_room] 火焰层数: %d" % len(fl))
    if len(fl) < 3:
        errors.append("火焰层数不足: %d" % len(fl))
    for o in fl:
        if o.data.shape_keys is None or o.data.shape_keys.animation_data is None:
            errors.append("火焰 %s 缺少形态键动画" % o.name)
    sf = [o for o in col_out.objects if o.name.startswith("Snowflake")]
    bad = [o.name for o in sf if o.animation_data is None or len(o.animation_data.action.fcurves) < 3]
    if bad:
        errors.append("雪花缺少位置动画: %d 个" % len(bad))

    # 6) 玻璃: 必须是高透光 (Transparent 主导)
    glass = bpy.data.materials.get("M_WindowGlass")
    if glass is None:
        errors.append("缺少玻璃材质")
    else:
        kinds = [n.bl_idname for n in glass.node_tree.nodes]
        if "ShaderNodeBsdfTransparent" not in kinds:
            errors.append("玻璃材质缺少 Transparent BSDF")
        print("[mod_room] 玻璃节点: %s" % sorted(set(kinds)))

    print("[mod_room] 关键物体: 地板=%s 墙=%s 壁炉石块=%d 柴火=%d 余烬=%d"
          % (info["architecture"]["floor"].name, info["architecture"]["walls"].name,
             info["fireplace"]["stones"], info["fireplace"]["logs"], info["fireplace"]["embers"]))

    if errors:
        print("-" * 72)
        print("[mod_room] 自测失败:")
        for e in errors:
            print("   ! %s" % e)
        sys.exit(1)
    print("-" * 72)
    print("[mod_room] SELF_TEST_OK — 零报错, 材质节点兼容 Blender %s" % bpy.app.version_string)
    print("=" * 72)


if __name__ == "__main__":
    _self_test()
