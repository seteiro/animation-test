# -*- coding: utf-8 -*-
"""M4-STAGE-PCB-02 — 暖橡木电子工作台 + 重型液压压板与特效 + 真实导入 xmas_pelican.glb
+ USB-C / 遮光帽 / 6 颗真实 LED 点亮系统。

只允许创建/修改本文件与 output/stage_pcb_check.png（验收图）。
严禁修改 film_spec.py / build/xmas_pelican.glb。

导出 API 契约（供主片脚本调用）::

    assets = build_workbench_press_pcb(scene)
    set_pcb_visible(assets, frame, visible)
    set_pcb_leds(assets, frame, steady_power, phase_a, phase_b)
    set_bokeh_power(assets, frame, power)
    set_impact_fx(assets, frame, spark_t, smoke_t)

额外辅助（不在契约内，但主片脚本可能需要）::

    set_act5_props_visible(assets, frame, visible)   # USB-C 线缆 / 遮光帽 显隐
    assets["usbc_seated_loc"] / assets["usbc_retracted_loc"]
    assets["ldr_seated_loc"]
    assets["smd_rest"] / assets["solder_rest"]       # 弹跳小件的静止位姿
    assets["press_hover_z"] / assets["press_slam_z"] / assets["press_parked_z"]

所有动画通道一律用关键帧（Shader Value 节点 / 灯光 energy / 物体 loc-scale /
hide_render），**零 Python Driver**。全场景 **零文字物体**（无 FONT）。
"""
import json
import math
import os
import random
import sys

import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import film_spec as SPEC  # noqa: E402  (frozen contract, read-only)

# --------------------------------------------------------------------------- #
# 常量
# --------------------------------------------------------------------------- #
COLL_NAMES = ("Stage_Workbench", "Stage_Press_FX", "Real_PCB", "Act5_Props")

BENCH_T = 0.046                      # 桌面厚度（顶面严格 Z = 0.000）
SAFE_X, SAFE_Y = 0.14, 0.11          # 中央安全区（道具/弹跳件不得进入）
RAM_X, RAM_Y, RAM_Z = SPEC.PRESS_CONTRACT["ram_size_xyz"]

SPARK_COUNT = 24
SMOKE_COUNT = 14
SMD_COUNT = 10
SOLDER_COUNT = 8
BOKEH_COUNT = 60

SPARK_LIFE = 0.55                    # spark_t 0..1 对应的秒数
SMOKE_LIFE = 2.40                    # smoke_t 0..1 对应的秒数
SPARK_GRAVITY = -3.2

LED_SPECS = {
    # ref: (color rgb, phase, lens emission strength, point light energy W, light radius)
    "D1": ((0.82, 0.90, 1.00), "steady", 14.0, 0.020, 0.0020),
    "D2": ((1.00, 0.06, 0.03), "steady", 12.0, 0.006, 0.0020),
    "D3": ((1.00, 0.05, 0.03), "A", 12.0, 0.010, 0.0010),
    "D4": ((0.08, 1.00, 0.22), "B", 12.0, 0.010, 0.0010),
    "D5": ((1.00, 0.80, 0.52), "A", 12.0, 0.010, 0.0010),
    "D6": ((1.00, 0.05, 0.03), "B", 12.0, 0.010, 0.0010),
}

BOKEH_COLORS = [
    (1.00, 0.60, 0.16),   # 暖金
    (1.00, 0.60, 0.16),
    (1.00, 0.10, 0.05),   # 圣诞红
    (1.00, 0.10, 0.05),
    (1.00, 0.42, 0.07),   # 琥珀
    (0.10, 0.85, 0.28),   # 翡翠绿
    (1.00, 0.86, 0.62),   # 暖白
]


# --------------------------------------------------------------------------- #
# 通用工具
# --------------------------------------------------------------------------- #
def _ensure_collection(name, scene):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
    if coll.name not in scene.collection.children:
        try:
            scene.collection.children.link(coll)
        except RuntimeError:
            pass
    return coll


def _purge_collection(coll):
    for ob in list(coll.objects):
        data = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if data is not None and getattr(data, "users", 1) == 0:
            try:
                if isinstance(data, bpy.types.Mesh):
                    bpy.data.meshes.remove(data)
                elif isinstance(data, bpy.types.Light):
                    bpy.data.lights.remove(data)
                elif isinstance(data, bpy.types.Curve):
                    bpy.data.curves.remove(data)
            except Exception:
                pass


def _obj(name, data, coll, loc=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0), parent=None):
    ob = bpy.data.objects.new(name, data)
    coll.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = rot
    if parent is not None:
        ob.parent = parent
    return ob


def _empty(name, coll, loc=(0.0, 0.0, 0.0), parent=None, size=0.02):
    ob = _obj(name, None, coll, loc=loc, parent=parent)
    ob.empty_display_size = size
    ob.empty_display_type = 'PLAIN_AXES'
    return ob


def _mesh_obj(name, verts, faces, coll, mats=(), smooth=False, sharp=None,
              face_mats=None, uvs=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.update()
    for m in mats:
        me.materials.append(m)
    if face_mats is not None:
        for poly, mi in zip(me.polygons, face_mats):
            poly.material_index = mi
    if uvs is not None:
        uvl = me.uv_layers.new(name="UVMap")
        k = 0
        for poly in me.polygons:
            for li in poly.loop_indices:
                uvl.data[li].uv = uvs[k]
                k += 1
    if smooth:
        me.shade_smooth()
        if sharp is not None:
            me.set_sharp_from_angle(angle=math.radians(sharp))
    return _obj(name, me, coll)


def _bm_obj(name, bm, coll, mats=(), smooth=True, sharp=40.0, loc=(0, 0, 0),
            rot=(0, 0, 0), parent=None):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    if smooth:
        me.shade_smooth()
        if sharp is not None:
            me.set_sharp_from_angle(angle=math.radians(sharp))
    return _obj(name, me, coll, loc=loc, rot=rot, parent=parent)


def _rrect_pts(w, d, r, n=6, inset=0.0):
    """圆角矩形轮廓（CCW，4*(n+1) 点）。"""
    w2, d2 = w - 2.0 * inset, d - 2.0 * inset
    r2 = max(r - inset, 1e-5)
    hw, hd = w2 / 2.0 - r2, d2 / 2.0 - r2
    pts = []
    for cx, cy, a0 in ((hw, hd, 0.0), (-hw, hd, 90.0), (-hw, -hd, 180.0), (hw, -hd, 270.0)):
        for i in range(n + 1):
            a = math.radians(a0 + 90.0 * i / n)
            pts.append((cx + r2 * math.cos(a), cy + r2 * math.sin(a)))
    return pts


def _extrude_rrect(name, w, d, r, z0, z1, coll, n=6, chamfer=0.0, mats=(),
                   caps=(True, True), smooth=True, sharp=35.0, parent=None):
    """圆角矩形柱体（可选上下倒角）。顶/底面严格在 z0/z1。"""
    rings = []
    if chamfer > 0.0:
        rings = [(z0, _rrect_pts(w, d, r, n, chamfer)),
                 (z0 + chamfer, _rrect_pts(w, d, r, n)),
                 (z1 - chamfer, _rrect_pts(w, d, r, n)),
                 (z1, _rrect_pts(w, d, r, n, chamfer))]
    else:
        rings = [(z0, _rrect_pts(w, d, r, n)), (z1, _rrect_pts(w, d, r, n))]
    m = len(rings[0][1])
    verts, faces = [], []
    for z, prof in rings:
        for x, y in prof:
            verts.append((x, y, z))
    for k in range(len(rings) - 1):
        a, b = k * m, (k + 1) * m
        for i in range(m):
            j = (i + 1) % m
            faces.append((a + i, a + j, b + j, b + i))
    if caps[0]:
        faces.append(tuple(reversed(range(0, m))))
    if caps[1]:
        base = (len(rings) - 1) * m
        faces.append(tuple(range(base, base + m)))
    ob = _mesh_obj(name, verts, faces, coll, mats=mats, smooth=smooth, sharp=sharp)
    if parent is not None:
        ob.parent = parent
    return ob


def _cylinder(name, r, z0, z1, coll, segs=32, mats=(), smooth=True, sharp=40.0,
              r2=None, parent=None, cap=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=cap, cap_tris=False, segments=segs,
                          radius1=r, radius2=(r if r2 is None else r2),
                          depth=(z1 - z0))
    bmesh.ops.translate(bm, verts=bm.verts, vec=(0.0, 0.0, (z0 + z1) / 2.0))
    return _bm_obj(name, bm, coll, mats=mats, smooth=smooth, sharp=sharp, parent=parent)


def _ico(name, r, coll, subdiv=2, mats=(), smooth=True, loc=(0, 0, 0), scale=None,
         parent=None):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=r)
    if scale is not None:
        bmesh.ops.scale(bm, vec=scale, verts=bm.verts)
    return _bm_obj(name, bm, coll, mats=mats, smooth=smooth, sharp=None, loc=loc,
                   parent=parent)


def _box(name, size, coll, loc=(0, 0, 0), mats=(), parent=None, rot=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    return _bm_obj(name, bm, coll, mats=mats, smooth=False, sharp=None, loc=loc,
                   rot=rot, parent=parent)


def _sweep(name, pts, sizes, coll, mats=(), up=(0, 0, 1), cap=True, smooth=False,
           sharp=35.0, parent=None):
    """沿折线扫掠矩形截面。pts: 3D 点；sizes: 每点 (宽, 高)。"""
    up = Vector(up).normalized()
    pts = [Vector(p) for p in pts]
    verts, faces = [], []
    n = len(pts)
    for i, p in enumerate(pts):
        if i == 0:
            t = (pts[1] - pts[0])
        elif i == n - 1:
            t = (pts[-1] - pts[-2])
        else:
            t = (pts[i + 1] - pts[i - 1])
        t.normalize()
        s = up.cross(t)
        if s.length < 1e-6:
            s = Vector((1, 0, 0))
        s.normalize()
        u = t.cross(s).normalized()
        w, h = sizes[i]
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            verts.append(p + s * (sx * w / 2.0) + u * (sy * h / 2.0))
    for i in range(n - 1):
        a, b = i * 4, (i + 1) * 4
        for k in range(4):
            k2 = (k + 1) % 4
            faces.append((a + k, a + k2, b + k2, b + k))
    if cap:
        faces.append((3, 2, 1, 0))
        base = (n - 1) * 4
        faces.append((base, base + 1, base + 2, base + 3))
    ob = _mesh_obj(name, verts, faces, coll, mats=mats, smooth=smooth, sharp=sharp)
    if parent is not None:
        ob.parent = parent
    return ob


def _tube(name, pts, radius, coll, segs=12, mats=(), cap=True, parent=None,
          radius_end=None, uv_scale=1.0):
    """沿折线扫掠圆截面（平行输运标架 + UV，用于编织纹理）。"""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    tangents = []
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized())
    # 初始标架
    t0 = tangents[0]
    ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
    nrm = (ref - t0 * ref.dot(t0)).normalized()
    verts, faces, uvs = [], [], []
    arc = 0.0
    arcs = []
    for i in range(n):
        t = tangents[i]
        nrm = (nrm - t * nrm.dot(t))
        if nrm.length < 1e-6:
            nrm = t.orthogonal()
        nrm.normalize()
        bn = t.cross(nrm).normalized()
        if i > 0:
            arc += (pts[i] - pts[i - 1]).length
        arcs.append(arc)
        rr = radius if radius_end is None else radius + (radius_end - radius) * (i / (n - 1))
        for k in range(segs):
            a = 2.0 * math.pi * k / segs
            verts.append(pts[i] + (nrm * math.cos(a) + bn * math.sin(a)) * rr)
    for i in range(n - 1):
        a, b = i * segs, (i + 1) * segs
        for k in range(segs):
            k2 = (k + 1) % segs
            faces.append((a + k, a + k2, b + k2, b + k))
            u0, u1 = arcs[i] * uv_scale, arcs[i + 1] * uv_scale
            v0, v1 = k / segs, (k + 1) / segs
            uvs.extend([(u0, v0), (u0, v1), (u1, v1), (u1, v0)])
    if cap:
        faces.append(tuple(reversed(range(0, segs))))
        uvs.extend([(0.0, 0.0)] * segs)
        base = (n - 1) * segs
        faces.append(tuple(range(base, base + segs)))
        uvs.extend([(0.0, 0.0)] * segs)
    ob = _mesh_obj(name, verts, faces, coll, mats=mats, smooth=True, sharp=50.0, uvs=uvs)
    if parent is not None:
        ob.parent = parent
    return ob


def _torus(name, R, r, coll, seg_major=32, seg_minor=8, mats=(), loc=(0, 0, 0),
           parent=None):
    verts, faces = [], []
    for i in range(seg_major):
        a = 2 * math.pi * i / seg_major
        for k in range(seg_minor):
            b = 2 * math.pi * k / seg_minor
            verts.append(((R + r * math.cos(b)) * math.cos(a),
                          (R + r * math.cos(b)) * math.sin(a),
                          r * math.sin(b)))
    for i in range(seg_major):
        i2 = (i + 1) % seg_major
        for k in range(seg_minor):
            k2 = (k + 1) % seg_minor
            faces.append((i * seg_minor + k, i2 * seg_minor + k,
                          i2 * seg_minor + k2, i * seg_minor + k2))
    ob = _mesh_obj(name, verts, faces, coll, mats=mats, smooth=True, sharp=None)
    ob.location = loc
    if parent is not None:
        ob.parent = parent
    return ob


def _stadium_pts(w, h, seg=10):
    """跑道形（两端半圆）轮廓，w>=h。"""
    r = h / 2.0
    hw = w / 2.0 - r
    pts = []
    for i in range(seg + 1):
        a = -math.pi / 2 + math.pi * i / seg
        pts.append((hw + r * math.cos(a), r * math.sin(a)))
    for i in range(seg + 1):
        a = math.pi / 2 + math.pi * i / seg
        pts.append((-hw + r * math.cos(a), r * math.sin(a)))
    return pts


# --------------------------------------------------------------------------- #
# 材质
# --------------------------------------------------------------------------- #
def _new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    return m, nt, bsdf


def _set(bsdf, **kw):
    for k, v in kw.items():
        sock = bsdf.inputs.get(k)
        if sock is not None:
            sock.default_value = v


def _mat_simple(name, color, metallic=0.0, rough=0.5, coat=0.0, coat_rough=0.1,
                emission=None, emission_strength=0.0, alpha=1.0):
    m, nt, bsdf = _new_mat(name)
    _set(bsdf, **{"Base Color": (color[0], color[1], color[2], 1.0),
                  "Metallic": metallic, "Roughness": rough,
                  "Coat Weight": coat, "Coat Roughness": coat_rough,
                  "Alpha": alpha})
    if emission is not None:
        _set(bsdf, **{"Emission Color": (emission[0], emission[1], emission[2], 1.0),
                      "Emission Strength": emission_strength})
    return m


def _mat_oak():
    """暖橡木：板缝 + 木纹脉络 + 缎面清漆。"""
    m, nt, bsdf = _new_mat("WB_OakWood")
    N, L = nt.nodes, nt.links
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(tc.outputs["Object"], sep.inputs[0])

    PLANK = 0.18
    # plank id / 板缝
    div = N.new("ShaderNodeMath"); div.operation = 'DIVIDE'
    L.new(sep.outputs["Y"], div.inputs[0]); div.inputs[1].default_value = PLANK
    flr = N.new("ShaderNodeMath"); flr.operation = 'FLOOR'
    L.new(div.outputs[0], flr.inputs[0])
    frc = N.new("ShaderNodeMath"); frc.operation = 'FRACT'
    L.new(div.outputs[0], frc.inputs[0])
    sub = N.new("ShaderNodeMath"); sub.operation = 'SUBTRACT'
    L.new(frc.outputs[0], sub.inputs[0]); sub.inputs[1].default_value = 0.5
    ab = N.new("ShaderNodeMath"); ab.operation = 'ABSOLUTE'
    L.new(sub.outputs[0], ab.inputs[0])
    seam = N.new("ShaderNodeMapRange")
    seam.inputs["From Min"].default_value = 0.486
    seam.inputs["From Max"].default_value = 0.4975
    seam.inputs["To Min"].default_value = 0.0
    seam.inputs["To Max"].default_value = 1.0
    L.new(ab.outputs[0], seam.inputs["Value"])

    wn = N.new("ShaderNodeTexWhiteNoise"); wn.noise_dimensions = '1D'
    L.new(flr.outputs[0], wn.inputs["W"])

    # 坐标：每块板偏移 + 沿 X 拉长
    off = N.new("ShaderNodeMath"); off.operation = 'MULTIPLY'
    L.new(wn.outputs["Value"], off.inputs[0]); off.inputs[1].default_value = 37.0
    comb = N.new("ShaderNodeCombineXYZ")
    addx = N.new("ShaderNodeMath"); addx.operation = 'ADD'
    L.new(sep.outputs["X"], addx.inputs[0]); L.new(off.outputs[0], addx.inputs[1])
    L.new(addx.outputs[0], comb.inputs["X"])
    L.new(sep.outputs["Y"], comb.inputs["Y"])
    L.new(sep.outputs["Z"], comb.inputs["Z"])

    # 坐标扭曲：让木纹呈现自然弯曲（山形 / 年轮走向）
    warp = N.new("ShaderNodeTexNoise")
    warp.inputs["Scale"].default_value = 0.55
    warp.inputs["Detail"].default_value = 2.0
    L.new(comb.outputs[0], warp.inputs["Vector"])
    wmap = N.new("ShaderNodeMapRange")
    wmap.inputs["From Min"].default_value = 0.25
    wmap.inputs["From Max"].default_value = 0.75
    wmap.inputs["To Min"].default_value = -0.030
    wmap.inputs["To Max"].default_value = 0.030
    L.new(warp.outputs["Fac"], wmap.inputs["Value"])
    addy = N.new("ShaderNodeMath"); addy.operation = 'ADD'
    L.new(sep.outputs["Y"], addy.inputs[0]); L.new(wmap.outputs[0], addy.inputs[1])
    comb2 = N.new("ShaderNodeCombineXYZ")
    L.new(addx.outputs[0], comb2.inputs["X"])
    L.new(addy.outputs[0], comb2.inputs["Y"])
    L.new(sep.outputs["Z"], comb2.inputs["Z"])

    def stretched(sx, sy, sz):
        mp = N.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (sx, sy, sz)
        L.new(comb2.outputs[0], mp.inputs["Vector"])
        return mp

    mp_fine = stretched(1.1, 55.0, 55.0)
    n_fine = N.new("ShaderNodeTexNoise")
    n_fine.inputs["Scale"].default_value = 1.0
    n_fine.inputs["Detail"].default_value = 12.0
    n_fine.inputs["Roughness"].default_value = 0.68
    L.new(mp_fine.outputs[0], n_fine.inputs["Vector"])

    mp_fig = stretched(0.55, 3.2, 3.2)
    n_fig = N.new("ShaderNodeTexNoise")
    n_fig.inputs["Scale"].default_value = 1.0
    n_fig.inputs["Detail"].default_value = 3.0
    L.new(mp_fig.outputs[0], n_fig.inputs["Vector"])

    mp_wave = stretched(0.28, 2.0, 2.0)
    wave = N.new("ShaderNodeTexWave")
    wave.wave_type = 'BANDS'
    wave.bands_direction = 'Y'
    wave.inputs["Scale"].default_value = 3.6
    wave.inputs["Distortion"].default_value = 11.0
    wave.inputs["Detail"].default_value = 2.0
    wave.inputs["Detail Scale"].default_value = 1.6
    L.new(mp_wave.outputs[0], wave.inputs["Vector"])

    # 混合
    m1 = N.new("ShaderNodeMath"); m1.operation = 'MULTIPLY'
    L.new(n_fine.outputs["Fac"], m1.inputs[0]); m1.inputs[1].default_value = 0.50
    m2 = N.new("ShaderNodeMath"); m2.operation = 'MULTIPLY'
    L.new(n_fig.outputs["Fac"], m2.inputs[0]); m2.inputs[1].default_value = 0.42
    m3 = N.new("ShaderNodeMath"); m3.operation = 'MULTIPLY'
    L.new(wave.outputs["Fac"], m3.inputs[0]); m3.inputs[1].default_value = 0.34
    a1 = N.new("ShaderNodeMath"); a1.operation = 'ADD'
    L.new(m1.outputs[0], a1.inputs[0]); L.new(m2.outputs[0], a1.inputs[1])
    a2 = N.new("ShaderNodeMath"); a2.operation = 'ADD'
    L.new(a1.outputs[0], a2.inputs[0]); L.new(m3.outputs[0], a2.inputs[1])

    ramp = N.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.elements[0].position = 0.30
    cr.elements[0].color = (0.085, 0.038, 0.015, 1.0)
    cr.elements[1].position = 0.92
    cr.elements[1].color = (0.500, 0.320, 0.160, 1.0)
    e = cr.elements.new(0.52); e.color = (0.250, 0.135, 0.058, 1.0)
    e = cr.elements.new(0.72); e.color = (0.390, 0.225, 0.100, 1.0)
    L.new(a2.outputs[0], ramp.inputs["Fac"])

    # 每块板的色调偏移
    tone = N.new("ShaderNodeMapRange")
    tone.inputs["To Min"].default_value = 0.84
    tone.inputs["To Max"].default_value = 1.14
    L.new(wn.outputs["Value"], tone.inputs["Value"])
    hue = N.new("ShaderNodeMixRGB"); hue.blend_type = 'MULTIPLY'
    hue.inputs["Fac"].default_value = 1.0
    L.new(ramp.outputs["Color"], hue.inputs["Color1"])
    L.new(tone.outputs[0], hue.inputs["Color2"])

    # 板缝压暗
    seam_dark = N.new("ShaderNodeMixRGB"); seam_dark.blend_type = 'MULTIPLY'
    L.new(seam.outputs[0], seam_dark.inputs["Fac"])
    L.new(hue.outputs[0], seam_dark.inputs["Color1"])
    seam_dark.inputs["Color2"].default_value = (0.20, 0.13, 0.08, 1.0)
    L.new(seam_dark.outputs[0], bsdf.inputs["Base Color"])

    # 粗糙度（缎面清漆 0.34 附近）
    rr = N.new("ShaderNodeMapRange")
    rr.inputs["From Min"].default_value = 0.2
    rr.inputs["From Max"].default_value = 0.8
    rr.inputs["To Min"].default_value = 0.30
    rr.inputs["To Max"].default_value = 0.38
    L.new(n_fine.outputs["Fac"], rr.inputs["Value"])
    L.new(rr.outputs[0], bsdf.inputs["Roughness"])

    # 微凹凸
    hsum = N.new("ShaderNodeMath"); hsum.operation = 'ADD'
    L.new(a2.outputs[0], hsum.inputs[0]); L.new(seam.outputs[0], hsum.inputs[1])
    bump = N.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.10
    bump.inputs["Distance"].default_value = 0.0006
    L.new(hsum.outputs[0], bump.inputs["Height"])
    L.new(bump.outputs[0], bsdf.inputs["Normal"])

    _set(bsdf, **{"Metallic": 0.0, "Coat Weight": 0.32, "Coat Roughness": 0.14})
    return m


def _mat_brushed(name, base=(0.60, 0.61, 0.63), rough=0.26, streak=(2.0, 260.0, 260.0),
                 bump=0.06):
    m, nt, bsdf = _new_mat(name)
    N, L = nt.nodes, nt.links
    tc = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = streak
    L.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = N.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.0
    nz.inputs["Detail"].default_value = 6.0
    L.new(mp.outputs[0], nz.inputs["Vector"])
    rr = N.new("ShaderNodeMapRange")
    rr.inputs["To Min"].default_value = max(rough - 0.07, 0.02)
    rr.inputs["To Max"].default_value = rough + 0.09
    L.new(nz.outputs["Fac"], rr.inputs["Value"])
    L.new(rr.outputs[0], bsdf.inputs["Roughness"])
    bp = N.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = bump
    bp.inputs["Distance"].default_value = 0.0004
    L.new(nz.outputs["Fac"], bp.inputs["Height"])
    L.new(bp.outputs[0], bsdf.inputs["Normal"])
    _set(bsdf, **{"Base Color": (base[0], base[1], base[2], 1.0), "Metallic": 1.0})
    return m


def _mat_paint(name, color, rough=0.42, bump=0.05):
    m, nt, bsdf = _new_mat(name)
    N, L = nt.nodes, nt.links
    tc = N.new("ShaderNodeTexCoord")
    nz = N.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 180.0
    nz.inputs["Detail"].default_value = 4.0
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    rr = N.new("ShaderNodeMapRange")
    rr.inputs["To Min"].default_value = rough - 0.08
    rr.inputs["To Max"].default_value = rough + 0.10
    L.new(nz.outputs["Fac"], rr.inputs["Value"])
    L.new(rr.outputs[0], bsdf.inputs["Roughness"])
    bp = N.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = bump
    bp.inputs["Distance"].default_value = 0.0005
    L.new(nz.outputs["Fac"], bp.inputs["Height"])
    L.new(bp.outputs[0], bsdf.inputs["Normal"])
    _set(bsdf, **{"Base Color": (color[0], color[1], color[2], 1.0), "Metallic": 0.0})
    return m


def _mat_hazard(name="Press_HazardStripes", period=0.022):
    """黄黑斜条纹（纯几何色块，无任何文字）。"""
    m, nt, bsdf = _new_mat(name)
    N, L = nt.nodes, nt.links
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(tc.outputs["Object"], sep.inputs[0])
    a = N.new("ShaderNodeMath"); a.operation = 'ADD'
    L.new(sep.outputs["X"], a.inputs[0]); L.new(sep.outputs["Y"], a.inputs[1])
    b = N.new("ShaderNodeMath"); b.operation = 'ADD'
    L.new(a.outputs[0], b.inputs[0]); L.new(sep.outputs["Z"], b.inputs[1])
    d = N.new("ShaderNodeMath"); d.operation = 'DIVIDE'
    L.new(b.outputs[0], d.inputs[0]); d.inputs[1].default_value = period
    f = N.new("ShaderNodeMath"); f.operation = 'FRACT'
    L.new(d.outputs[0], f.inputs[0])
    gt = N.new("ShaderNodeMath"); gt.operation = 'GREATER_THAN'
    L.new(f.outputs[0], gt.inputs[0]); gt.inputs[1].default_value = 0.5
    mix = N.new("ShaderNodeMixRGB")
    mix.inputs["Color1"].default_value = (0.015, 0.015, 0.016, 1.0)
    mix.inputs["Color2"].default_value = (0.900, 0.560, 0.020, 1.0)
    L.new(gt.outputs[0], mix.inputs["Fac"])
    L.new(mix.outputs[0], bsdf.inputs["Base Color"])
    _set(bsdf, **{"Metallic": 0.0, "Roughness": 0.42, "Coat Weight": 0.2})
    return m


def _mat_braided(name="Act5_BraidedCable"):
    m, nt, bsdf = _new_mat(name)
    N, L = nt.nodes, nt.links
    uv = N.new("ShaderNodeUVMap")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (260.0, 8.0, 1.0)
    L.new(uv.outputs["UV"], mp.inputs["Vector"])
    w1 = N.new("ShaderNodeTexWave"); w1.wave_type = 'BANDS'
    w1.bands_direction = 'DIAGONAL'
    w1.inputs["Scale"].default_value = 1.0
    L.new(mp.outputs[0], w1.inputs["Vector"])
    mp2 = N.new("ShaderNodeMapping")
    mp2.inputs["Scale"].default_value = (-260.0, 8.0, 1.0)
    L.new(uv.outputs["UV"], mp2.inputs["Vector"])
    w2 = N.new("ShaderNodeTexWave"); w2.wave_type = 'BANDS'
    w2.bands_direction = 'DIAGONAL'
    w2.inputs["Scale"].default_value = 1.0
    L.new(mp2.outputs[0], w2.inputs["Vector"])
    mx = N.new("ShaderNodeMath"); mx.operation = 'MAXIMUM'
    L.new(w1.outputs["Fac"], mx.inputs[0]); L.new(w2.outputs["Fac"], mx.inputs[1])
    bp = N.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.55
    bp.inputs["Distance"].default_value = 0.0004
    L.new(mx.outputs[0], bp.inputs["Height"])
    L.new(bp.outputs[0], bsdf.inputs["Normal"])
    col = N.new("ShaderNodeMixRGB")
    col.inputs["Color1"].default_value = (0.006, 0.006, 0.007, 1.0)
    col.inputs["Color2"].default_value = (0.030, 0.030, 0.034, 1.0)
    L.new(mx.outputs[0], col.inputs["Fac"])
    L.new(col.outputs[0], bsdf.inputs["Base Color"])
    _set(bsdf, **{"Metallic": 0.0, "Roughness": 0.52, "Sheen Weight": 0.25})
    return m


def _mat_emission_value(name, color, strength, node_name):
    """自发光材质，强度由名为 node_name 的 Value 节点（可关键帧）控制。"""
    m, nt, bsdf = _new_mat(name)
    N, L = nt.nodes, nt.links
    val = N.new("ShaderNodeValue")
    val.name = node_name
    val.label = node_name
    val.outputs[0].default_value = 1.0
    mul = N.new("ShaderNodeMath"); mul.operation = 'MULTIPLY'
    L.new(val.outputs[0], mul.inputs[0]); mul.inputs[1].default_value = strength
    _set(bsdf, **{"Base Color": (color[0] * 0.25, color[1] * 0.25, color[2] * 0.25, 1.0),
                  "Metallic": 0.0, "Roughness": 0.25,
                  "Emission Color": (color[0], color[1], color[2], 1.0)})
    L.new(mul.outputs[0], bsdf.inputs["Emission Strength"])
    return m, val


def _mat_bokeh():
    """散景彩灯：颜色取自 Object Color，亮度 = bokeh_power × 每球随机。"""
    m = bpy.data.materials.new("FX_BokehBulb")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    for n in list(N):
        N.remove(n)
    out = N.new("ShaderNodeOutputMaterial")
    em = N.new("ShaderNodeEmission")
    oi = N.new("ShaderNodeObjectInfo")
    val = N.new("ShaderNodeValue"); val.name = "bokeh_power"; val.label = "bokeh_power"
    val.outputs[0].default_value = 1.0
    rnd = N.new("ShaderNodeMapRange")
    rnd.inputs["To Min"].default_value = 5.0
    rnd.inputs["To Max"].default_value = 14.0
    L.new(oi.outputs["Random"], rnd.inputs["Value"])
    mul = N.new("ShaderNodeMath"); mul.operation = 'MULTIPLY'
    L.new(val.outputs[0], mul.inputs[0]); L.new(rnd.outputs[0], mul.inputs[1])
    L.new(oi.outputs["Color"], em.inputs["Color"])
    L.new(mul.outputs[0], em.inputs["Strength"])
    L.new(em.outputs[0], out.inputs["Surface"])
    return m, val


def _mat_smoke():
    """卡通松香烟：朝向相关的柔边半透明白云团，alpha 由 Value 节点控制。"""
    m = bpy.data.materials.new("FX_RosinSmoke")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    for n in list(N):
        N.remove(n)
    out = N.new("ShaderNodeOutputMaterial")
    tr = N.new("ShaderNodeBsdfTransparent")
    df = N.new("ShaderNodeBsdfDiffuse")
    df.inputs["Color"].default_value = (0.96, 0.96, 0.97, 1.0)
    em = N.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    em.inputs["Strength"].default_value = 0.50
    add = N.new("ShaderNodeAddShader")
    L.new(df.outputs[0], add.inputs[0]); L.new(em.outputs[0], add.inputs[1])
    lw = N.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    inv = N.new("ShaderNodeMath"); inv.operation = 'SUBTRACT'
    inv.inputs[0].default_value = 1.0
    L.new(lw.outputs["Facing"], inv.inputs[1])
    pw = N.new("ShaderNodeMath"); pw.operation = 'POWER'
    L.new(inv.outputs[0], pw.inputs[0]); pw.inputs[1].default_value = 2.6
    val = N.new("ShaderNodeValue"); val.name = "smoke_alpha"; val.label = "smoke_alpha"
    val.outputs[0].default_value = 0.0
    oi = N.new("ShaderNodeObjectInfo")
    rmap = N.new("ShaderNodeMapRange")
    rmap.inputs["To Min"].default_value = 0.65
    rmap.inputs["To Max"].default_value = 1.0
    L.new(oi.outputs["Random"], rmap.inputs["Value"])
    tc = N.new("ShaderNodeTexCoord")
    nz = N.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 2.6
    nz.inputs["Detail"].default_value = 3.0
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    nmap = N.new("ShaderNodeMapRange")
    nmap.inputs["From Min"].default_value = 0.32
    nmap.inputs["From Max"].default_value = 0.68
    nmap.inputs["To Min"].default_value = 0.45
    nmap.inputs["To Max"].default_value = 1.0
    L.new(nz.outputs["Fac"], nmap.inputs["Value"])
    m1 = N.new("ShaderNodeMath"); m1.operation = 'MULTIPLY'
    L.new(pw.outputs[0], m1.inputs[0]); L.new(val.outputs[0], m1.inputs[1])
    m1b = N.new("ShaderNodeMath"); m1b.operation = 'MULTIPLY'
    L.new(m1.outputs[0], m1b.inputs[0]); L.new(nmap.outputs[0], m1b.inputs[1])
    m2 = N.new("ShaderNodeMath"); m2.operation = 'MULTIPLY'; m2.use_clamp = True
    L.new(m1b.outputs[0], m2.inputs[0]); L.new(rmap.outputs[0], m2.inputs[1])
    mix = N.new("ShaderNodeMixShader")
    L.new(m2.outputs[0], mix.inputs["Fac"])
    L.new(tr.outputs[0], mix.inputs[1]); L.new(add.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    return m, val


def _mat_beam():
    """D1 前大灯柔和体积光束（半透明锥面，边缘/远端渐隐）。"""
    m = bpy.data.materials.new("FX_HeadlightBeam")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    for n in list(N):
        N.remove(n)
    out = N.new("ShaderNodeOutputMaterial")
    tr = N.new("ShaderNodeBsdfTransparent")
    em = N.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.80, 0.90, 1.0, 1.0)
    em.inputs["Strength"].default_value = 2.2
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(tc.outputs["Object"], sep.inputs[0])
    fall = N.new("ShaderNodeMapRange")
    fall.inputs["From Min"].default_value = 0.0
    fall.inputs["From Max"].default_value = 0.20
    fall.inputs["To Min"].default_value = 1.0
    fall.inputs["To Max"].default_value = 0.0
    L.new(sep.outputs["X"], fall.inputs["Value"])
    fp = N.new("ShaderNodeMath"); fp.operation = 'POWER'
    L.new(fall.outputs[0], fp.inputs[0]); fp.inputs[1].default_value = 1.5
    lw = N.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.30
    inv = N.new("ShaderNodeMath"); inv.operation = 'SUBTRACT'
    inv.inputs[0].default_value = 1.0
    L.new(lw.outputs["Facing"], inv.inputs[1])
    pw = N.new("ShaderNodeMath"); pw.operation = 'POWER'
    L.new(inv.outputs[0], pw.inputs[0]); pw.inputs[1].default_value = 1.4
    val = N.new("ShaderNodeValue"); val.name = "beam_power"; val.label = "beam_power"
    val.outputs[0].default_value = 0.0
    geo = N.new("ShaderNodeNewGeometry")
    front = N.new("ShaderNodeMath"); front.operation = 'SUBTRACT'
    front.inputs[0].default_value = 1.0
    L.new(geo.outputs["Backfacing"], front.inputs[1])
    m1 = N.new("ShaderNodeMath"); m1.operation = 'MULTIPLY'
    L.new(fp.outputs[0], m1.inputs[0]); L.new(pw.outputs[0], m1.inputs[1])
    m2 = N.new("ShaderNodeMath"); m2.operation = 'MULTIPLY'
    L.new(m1.outputs[0], m2.inputs[0]); L.new(val.outputs[0], m2.inputs[1])
    m3 = N.new("ShaderNodeMath"); m3.operation = 'MULTIPLY'; m3.use_clamp = True
    L.new(m2.outputs[0], m3.inputs[0]); L.new(front.outputs[0], m3.inputs[1])
    k = N.new("ShaderNodeMath"); k.operation = 'MULTIPLY'
    L.new(m3.outputs[0], k.inputs[0]); k.inputs[1].default_value = 0.55
    mix = N.new("ShaderNodeMixShader")
    L.new(k.outputs[0], mix.inputs["Fac"])
    L.new(tr.outputs[0], mix.inputs[1]); L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    return m, val


def _mat_spark():
    m = bpy.data.materials.new("FX_Spark")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    for n in list(N):
        N.remove(n)
    out = N.new("ShaderNodeOutputMaterial")
    em = N.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.52, 0.10, 1.0)
    val = N.new("ShaderNodeValue"); val.name = "spark_strength"; val.label = "spark_strength"
    val.outputs[0].default_value = 24.0
    L.new(val.outputs[0], em.inputs["Strength"])
    L.new(em.outputs[0], out.inputs["Surface"])
    return m, val


# --------------------------------------------------------------------------- #
# 1) 工作台 + 圣诞散景背景 + 小道具
# --------------------------------------------------------------------------- #
def _build_bench(coll, assets):
    oak = _mat_oak()
    dark = _mat_simple("WB_DarkWood", (0.075, 0.042, 0.022), rough=0.55)
    top = _extrude_rrect("WB_OakTop", SPEC.BENCH_WIDTH, SPEC.BENCH_DEPTH, 0.010,
                         -BENCH_T, SPEC.BENCH_Z, coll, n=6, chamfer=0.003, mats=(oak,))
    # 围板 + 桌腿（全景时不至于悬空）
    W, D = SPEC.BENCH_WIDTH, SPEC.BENCH_DEPTH
    _box("WB_ApronFront", (W - 0.10, 0.030, 0.090), coll,
         loc=(0.0, -D / 2 + 0.055, -BENCH_T - 0.045), mats=(dark,))
    _box("WB_ApronBack", (W - 0.10, 0.030, 0.090), coll,
         loc=(0.0, D / 2 - 0.055, -BENCH_T - 0.045), mats=(dark,))
    for sx in (-1, 1):
        for sy in (-1, 1):
            _box("WB_Leg_%s%s" % ("L" if sx < 0 else "R", "F" if sy < 0 else "B"),
                 (0.060, 0.060, 0.75), coll,
                 loc=(sx * (W / 2 - 0.06), sy * (D / 2 - 0.06), -BENCH_T - 0.375),
                 mats=(dark,))
    assets["bench_top"] = top
    return top


def _build_bokeh_wall(coll, assets):
    wall_mat = _mat_simple("BG_WarmWall", (0.070, 0.038, 0.020), rough=0.75)
    pine_mat = _mat_simple("BG_PineSilhouette", (0.008, 0.040, 0.020), rough=0.85)
    orn_red = _mat_simple("BG_OrnamentRed", (0.30, 0.020, 0.020), metallic=0.6, rough=0.25)
    orn_gold = _mat_simple("BG_OrnamentGold", (0.55, 0.36, 0.08), metallic=1.0, rough=0.25)
    bulb_mat, bokeh_val = _mat_bokeh()
    assets["nodes"]["bokeh_power"] = bokeh_val

    y_wall = 0.78
    verts = [(-2.2, y_wall, -0.60), (2.2, y_wall, -0.60), (2.2, y_wall, 1.60), (-2.2, y_wall, 1.60)]
    _mesh_obj("BG_Wall", verts, [(0, 1, 2, 3)], coll, mats=(wall_mat,))

    rng = random.Random(20261225)
    # 失焦松枝剪影
    for i in range(12):
        x = rng.uniform(-1.25, 1.25)
        y = rng.uniform(0.46, 0.72)
        z = rng.uniform(0.20, 0.85)
        length = rng.uniform(0.30, 0.62)
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=0.085,
                              radius2=0.012, depth=length)
        ob = _bm_obj("BG_PineBranch_%02d" % i, bm, coll, mats=(pine_mat,),
                     smooth=True, sharp=None,
                     loc=(x, y, z),
                     rot=(rng.uniform(-0.5, 0.5), math.radians(rng.uniform(100, 160)),
                          rng.uniform(-0.6, 0.6)))
        ob.scale = (1.0, 0.45, 1.0)
    for i in range(16):
        _ico("BG_PineCluster_%02d" % i, rng.uniform(0.06, 0.13), coll, subdiv=2,
             mats=(pine_mat,), loc=(rng.uniform(-1.3, 1.3), rng.uniform(0.48, 0.74),
                                    rng.uniform(0.05, 0.80)),
             scale=(1.0, 0.5, 0.8))
    for i in range(8):
        _ico("BG_Ornament_%02d" % i, rng.uniform(0.028, 0.045), coll, subdiv=3,
             mats=(orn_red if i % 2 == 0 else orn_gold,),
             loc=(rng.uniform(-1.1, 1.1), rng.uniform(0.47, 0.70), rng.uniform(0.08, 0.62)))

    bulbs = []
    for i in range(BOKEH_COUNT):
        r = rng.uniform(0.0090, 0.0160)
        loc = (rng.uniform(-0.95, 0.95), rng.uniform(0.44, 0.76), rng.uniform(0.02, 0.58))
        col = BOKEH_COLORS[i % len(BOKEH_COLORS)]
        ob = _ico("BG_BokehBulb_%02d" % i, r, coll, subdiv=2, mats=(bulb_mat,), loc=loc)
        ob.color = (col[0], col[1], col[2], 1.0)
        bulbs.append(ob)
    assets["bokeh_bulbs"] = bulbs
    return bulbs


def _build_tweezers(coll):
    steel = _mat_brushed("Prop_TweezerSteel", base=(0.66, 0.67, 0.69), rough=0.22,
                         streak=(3.0, 420.0, 420.0), bump=0.04)
    root = _empty("Prop_Tweezers", coll, loc=(0.240, -0.160, 0.0), size=0.01)
    root.rotation_euler = (0.0, 0.0, math.radians(28.0))
    for sgn, tag in ((1.0, "A"), (-1.0, "B")):
        pts = [(-0.058, 0.0, 0.0042), (-0.020, sgn * 0.0022, 0.0042),
               (0.030, sgn * 0.0046, 0.0042), (0.058, sgn * 0.0040, 0.0042),
               (0.066, sgn * 0.0030, 0.0042), (0.073, sgn * 0.0002, 0.0042)]
        sizes = [(0.0012, 0.0075), (0.0012, 0.0084), (0.0011, 0.0080),
                 (0.0010, 0.0060), (0.0009, 0.0040), (0.0006, 0.0020)]
        _sweep("Prop_Tweezers_Blade%s" % tag, pts, sizes, coll, mats=(steel,),
               parent=root, smooth=False)
    _box("Prop_Tweezers_Joint", (0.012, 0.0030, 0.0080), coll,
         loc=(-0.054, 0.0, 0.0042), mats=(steel,), parent=root)
    return root


def _build_solder_spool(coll):
    fl_mat = _mat_simple("Prop_SpoolFlange", (0.03, 0.34, 0.16), rough=0.28, coat=0.3)
    tin = _mat_brushed("Prop_SolderTin", base=(0.82, 0.82, 0.80), rough=0.20,
                       streak=(60.0, 60.0, 400.0), bump=0.05)
    core_mat = _mat_simple("Prop_SpoolCore", (0.75, 0.72, 0.66), rough=0.5)
    root = _empty("Prop_SolderSpool", coll, loc=(0.285, 0.090, 0.0), size=0.01)
    R, H = 0.032, 0.046
    _cylinder("Prop_Spool_FlangeBottom", R, 0.0, 0.003, coll, segs=48, mats=(fl_mat,),
              parent=root)
    _cylinder("Prop_Spool_FlangeTop", R, H - 0.003, H, coll, segs=48, mats=(fl_mat,),
              parent=root)
    _cylinder("Prop_Spool_Core", 0.011, 0.003, H - 0.003, coll, segs=24,
              mats=(core_mat,), parent=root)
    n_turns = 20
    for i in range(n_turns):
        z = 0.0035 + 0.0011 + i * 0.00195
        _torus("Prop_Spool_Wire_%02d" % i, 0.0245, 0.00105, coll, seg_major=40,
               seg_minor=8, mats=(tin,), loc=(0.0, 0.0, z), parent=root)
    # 垂落在桌面的焊锡丝端
    tail = []
    for i in range(26):
        t = i / 25.0
        ang = math.radians(-55.0) + t * 1.25
        rad = 0.0245 + 0.004 + 0.052 * t
        z = max(0.0009, 0.0405 - 0.0400 * min(1.0, t * 1.6))
        tail.append((rad * math.cos(ang), rad * math.sin(ang), z))
    _tube("Prop_Spool_WireTail", tail, 0.0009, coll, segs=8, mats=(tin,), parent=root)
    return root


def _build_carrier_tape(coll):
    black = _mat_simple("Prop_TapeBlack", (0.016, 0.016, 0.018), rough=0.48)
    tin = _mat_simple("Prop_TapeTin", (0.72, 0.72, 0.70), metallic=1.0, rough=0.30)
    cover = _mat_simple("Prop_TapeCover", (0.85, 0.88, 0.90), rough=0.15, alpha=0.28)
    root = _empty("Prop_CarrierTape", coll, loc=(-0.245, -0.168, 0.0), size=0.01)
    root.rotation_euler = (0.0, 0.0, math.radians(-18.0))
    L = 0.124
    _box("Prop_Tape_Base", (L, 0.008, 0.0004), coll, loc=(0.0, 0.0, 0.0002),
         mats=(black,), parent=root)
    n = 28
    for i in range(n):
        x = -L / 2 + 0.004 + i * 0.0042
        _box("Prop_Tape_Part_%02d" % i, (0.0020, 0.00125, 0.00055), coll,
             loc=(x, 0.0, 0.00068), mats=(black,), parent=root)
        for sx in (-1, 1):
            _box("Prop_Tape_Cap_%02d_%d" % (i, sx), (0.0004, 0.00130, 0.00058), coll,
                 loc=(x + sx * 0.0008, 0.0, 0.00069), mats=(tin,), parent=root)
    _box("Prop_Tape_Cover", (L, 0.0080, 0.00012), coll, loc=(0.0, 0.0, 0.00110),
         mats=(cover,), parent=root)
    return root


def _build_smd_part(name, coll, mats):
    body, tin = mats
    L, W, H, C = 0.0020, 0.00125, 0.00055, 0.00042
    verts, faces, fm = [], [], []

    def add_box(x0, x1, y0, y1, z0, z1, mi):
        b = len(verts)
        for z in (z0, z1):
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                verts.append((x, y, z))
        quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        for q in quads:
            faces.append(tuple(b + i for i in q))
            fm.append(mi)

    add_box(-L / 2 + C, L / 2 - C, -W / 2, W / 2, 0.0, H, 0)
    add_box(-L / 2, -L / 2 + C, -W / 2, W / 2, 0.0, H + 0.00004, 1)
    add_box(L / 2 - C, L / 2, -W / 2, W / 2, 0.0, H + 0.00004, 1)
    return _mesh_obj(name, verts, faces, coll, mats=(body, tin), face_mats=fm)


def _build_bouncers(coll, assets, cable_pts):
    body = _mat_simple("FX_SMDBody", (0.014, 0.014, 0.016), rough=0.42)
    tin = _mat_simple("FX_SMDTin", (0.76, 0.76, 0.74), metallic=1.0, rough=0.26)
    ball = _mat_simple("FX_SolderBall", (0.86, 0.86, 0.84), metallic=1.0, rough=0.16)
    rng = random.Random(4207)

    keepouts = [  # (cx, cy, r) 其它道具占位
        (0.240, -0.160, 0.075),   # 镊子
        (0.285, 0.090, 0.075),    # 焊锡卷
        (-0.245, -0.168, 0.080),  # 编带
    ]
    placed = []

    def ok(x, y, min_d):
        if abs(x) < SAFE_X + 0.012 and abs(y) < SAFE_Y + 0.012:
            return False
        r = math.hypot(x, y)
        if not (0.115 <= r <= 0.160):
            return False
        if abs(x) < RAM_X / 2 + 0.006 and abs(y) < RAM_Y / 2 + 0.006:
            return False
        for cx, cy, cr in keepouts:
            if math.hypot(x - cx, y - cy) < cr:
                return False
        for (px, py, _pz) in cable_pts:
            if math.hypot(x - px, y - py) < 0.016:
                return False
        for (px, py, pr) in placed:
            if math.hypot(x - px, y - py) < min_d + pr:
                return False
        return True

    def sample(min_d, tries=4000):
        for _ in range(tries):
            a = rng.uniform(0, 2 * math.pi)
            r = rng.uniform(0.115, 0.160)
            x, y = r * math.cos(a), r * math.sin(a)
            if ok(x, y, min_d):
                placed.append((x, y, min_d * 0.5))
                return x, y
        raise RuntimeError("bouncer placement failed")

    smd, solder = [], []
    smd_rest, solder_rest = [], []
    for i in range(SMD_COUNT):
        x, y = sample(0.016)
        ob = _build_smd_part("FX_BounceSMD_%02d" % i, coll, (body, tin))
        rot = rng.uniform(0, math.pi)
        ob.location = (x, y, 0.0)
        ob.rotation_euler = (0.0, 0.0, rot)
        smd.append(ob)
        smd_rest.append({"loc": (x, y, 0.0), "rot": (0.0, 0.0, rot)})
    for i in range(SOLDER_COUNT):
        x, y = sample(0.014)
        r = rng.uniform(0.00065, 0.00105)
        ob = _ico("FX_BounceSolder_%02d" % i, r, coll, subdiv=3, mats=(ball,),
                  loc=(x, y, 0.0), scale=(1.0, 1.0, 0.86))
        # 原点移到球底
        me = ob.data
        for v in me.vertices:
            v.co.z += r * 0.86
        me.update()
        solder.append(ob)
        solder_rest.append({"loc": (x, y, 0.0), "radius": r})
    assets["smd_bouncers"] = smd
    assets["solder_bouncers"] = solder
    assets["smd_rest"] = smd_rest
    assets["solder_rest"] = solder_rest
    return smd, solder


# --------------------------------------------------------------------------- #
# 2) 液压压板 + 火花 + 松香烟
# --------------------------------------------------------------------------- #
def _hex_ring(r, n_per_edge=4):
    pts = []
    for i in range(6):
        a0 = math.radians(60.0 * i)
        a1 = math.radians(60.0 * (i + 1))
        p0 = (r * math.cos(a0), r * math.sin(a0))
        p1 = (r * math.cos(a1), r * math.sin(a1))
        for k in range(n_per_edge):
            t = k / n_per_edge
            pts.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
    return pts


def _build_bolt(name, coll, mats, loc, r=0.0058, h=0.0052, hex_r=0.0030, hex_depth=0.0028,
                parent=None):
    segs = 24
    verts, faces = [], []
    for z in (0.0, h):
        for i in range(segs):
            a = 2 * math.pi * i / segs
            verts.append((r * math.cos(a), r * math.sin(a), z))
    hex_top = _hex_ring(hex_r)
    for x, y in hex_top:
        verts.append((x, y, h))
    for x, y in hex_top:
        verts.append((x, y, h - hex_depth))
    o_top, o_bot = segs, 0
    h_top, h_bot = 2 * segs, 3 * segs
    for i in range(segs):
        j = (i + 1) % segs
        faces.append((o_bot + i, o_bot + j, o_top + j, o_top + i))
        faces.append((o_top + i, o_top + j, h_top + j, h_top + i))
        faces.append((h_top + i, h_top + j, h_bot + j, h_bot + i))
    faces.append(tuple(reversed(range(o_bot, o_bot + segs))))
    faces.append(tuple(range(h_bot, h_bot + segs)))
    ob = _mesh_obj(name, verts, faces, coll, mats=mats, smooth=True, sharp=30.0)
    ob.location = loc
    if parent is not None:
        ob.parent = parent
    return ob


def _build_press(coll, assets):
    steel = _mat_brushed("Press_BrushedSteel", base=(0.42, 0.44, 0.47), rough=0.30,
                         streak=(2.0, 300.0, 300.0), bump=0.05)
    green = _mat_paint("Press_IndustrialGreen", (0.022, 0.105, 0.055), rough=0.50)
    chrome = _mat_simple("Press_Chrome", (0.86, 0.87, 0.89), metallic=1.0, rough=0.07)
    hazard = _mat_hazard()
    dark = _mat_simple("Press_BoltSteel", (0.30, 0.31, 0.33), metallic=1.0, rough=0.32)

    root = _empty(SPEC.PRESS_CONTRACT["root_name"], coll, loc=(0.0, 0.0, 0.0), size=0.05)
    ram = _extrude_rrect("Press_RamBlock", RAM_X, RAM_Y, 0.0045, 0.0, RAM_Z, coll,
                         n=6, chamfer=0.0016, mats=(steel,), parent=root)
    # 黄黑警示侧条纹（纯几何色块）
    band_pts = _rrect_pts(RAM_X, RAM_Y, 0.0045, 6, inset=-0.0004)
    m = len(band_pts)
    verts = [(x, y, 0.019) for x, y in band_pts] + [(x, y, 0.031) for x, y in band_pts]
    faces = [(i, (i + 1) % m, m + (i + 1) % m, m + i) for i in range(m)]
    band = _mesh_obj("Press_HazardBand", verts, faces, coll, mats=(hazard,), smooth=True,
                     sharp=35.0)
    band.parent = root
    # 法兰盘 + 4 颗六角内螺栓
    flange = _extrude_rrect("Press_Flange", 0.176, 0.144, 0.007, RAM_Z, RAM_Z + 0.022, coll,
                            n=6, chamfer=0.0014, mats=(green,), parent=root)
    bolts = []
    for i, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
        bolts.append(_build_bolt("Press_Bolt_%d" % i, coll, (dark,),
                                 (sx * 0.071, sy * 0.055, RAM_Z + 0.022), parent=root))
    barrel = _cylinder("Press_CylinderBarrel", 0.047, RAM_Z + 0.022, 0.215, coll, segs=48,
                       mats=(green,), parent=root)
    collar = _cylinder("Press_ChromeCollar", 0.037, 0.215, 0.236, coll, segs=48,
                       mats=(chrome,), parent=root)
    rod = _cylinder("Press_PistonRod", 0.0275, 0.236, 1.40, coll, segs=48, mats=(chrome,),
                    parent=root)
    assets["press_root"] = root
    assets["press_parts"] = {"ram": ram, "band": band, "flange": flange, "bolts": bolts,
                             "barrel": barrel, "collar": collar, "rod": rod}
    assets["press_parked_z"] = SPEC.PRESS_CONTRACT["parked_z"]
    assets["press_hover_z"] = SPEC.PRESS_CONTRACT["hover_z"]
    assets["press_slam_z"] = SPEC.PRESS_CONTRACT["slam_z"]
    return root


def _build_impact_fx(coll, assets):
    spark_mat, spark_val = _mat_spark()
    smoke_mat, smoke_val = _mat_smoke()
    assets["nodes"]["spark_strength"] = spark_val
    assets["nodes"]["smoke_alpha"] = smoke_val
    rng = random.Random(777)

    sparks_root = _empty("FX_Sparks_Root", coll, loc=(0, 0, 0), size=0.03)
    smoke_root = _empty("FX_Smoke_Root", coll, loc=(0, 0, 0), size=0.03)
    hx, hy = RAM_X / 2.0, RAM_Y / 2.0

    def perimeter_point(u):
        # 沿压板底缝四周取点（u ∈ [0,1)）
        per = 2 * (RAM_X + RAM_Y)
        s = u * per
        if s < RAM_X:
            return (-hx + s, -hy), (0.0, -1.0)
        s -= RAM_X
        if s < RAM_Y:
            return (hx, -hy + s), (1.0, 0.0)
        s -= RAM_Y
        if s < RAM_X:
            return (hx - s, hy), (0.0, 1.0)
        s -= RAM_X
        return (-hx, hy - s), (-1.0, 0.0)

    sparks, spark_params = [], []
    for i in range(SPARK_COUNT):
        u = (i + rng.uniform(0.1, 0.9)) / SPARK_COUNT
        (px, py), (nx, ny) = perimeter_point(u)
        elev = math.radians(rng.uniform(12.0, 58.0))
        speed = rng.uniform(0.30, 0.85)
        dirv = Vector((nx * math.cos(elev), ny * math.cos(elev), math.sin(elev)))
        # 轻微切向偏转
        tang = Vector((-ny, nx, 0.0)) * rng.uniform(-0.35, 0.35)
        dirv = (dirv + tang).normalized()
        length = rng.uniform(0.010, 0.022)
        ob = _box("FX_Spark_%02d" % i, (0.0007, 0.0007, length), coll, mats=(spark_mat,))
        ob.parent = sparks_root
        ob.rotation_mode = 'QUATERNION'
        ob.rotation_quaternion = dirv.to_track_quat('Z', 'Y')
        ob.location = (px, py, 0.0012)
        ob.scale = (0.0, 0.0, 0.0)
        sparks.append(ob)
        spark_params.append({
            "p0": Vector((px, py, 0.0012)),
            "v": dirv * speed,
            "life": rng.uniform(0.55, 1.0),
            "thick": rng.uniform(0.8, 1.5),
        })

    smokes, smoke_params = [], []
    for i in range(SMOKE_COUNT):
        u = (i + rng.uniform(0.15, 0.85)) / SMOKE_COUNT
        (px, py), (nx, ny) = perimeter_point(u)
        r = rng.uniform(0.013, 0.026)
        ob = _ico("FX_Smoke_%02d" % i, 1.0, coll, subdiv=3, mats=(smoke_mat,))
        ob.parent = smoke_root
        ob.location = (px, py, 0.006)
        ob.scale = (0.0, 0.0, 0.0)
        ob.rotation_euler = (rng.uniform(0, 6.28), rng.uniform(0, 6.28), rng.uniform(0, 6.28))
        smokes.append(ob)
        smoke_params.append({
            "p0": Vector((px, py, 0.006)),
            "drift": Vector((nx * rng.uniform(0.030, 0.085) + rng.uniform(-0.01, 0.01),
                             ny * rng.uniform(0.030, 0.085) + rng.uniform(-0.01, 0.01),
                             rng.uniform(0.035, 0.095))),
            "r": r,
            "delay": rng.uniform(0.0, 0.22),
            "grow": rng.uniform(1.25, 1.75),
        })

    assets["sparks"] = sparks
    assets["smokes"] = smokes
    assets["_spark_params"] = spark_params
    assets["_smoke_params"] = smoke_params
    assets["fx_roots"] = {"sparks": sparks_root, "smoke": smoke_root}
    return sparks, smokes


# --------------------------------------------------------------------------- #
# 3) 真实 PCB 导入 + 6 颗 LED 系统
# --------------------------------------------------------------------------- #
def _retouch_pcb_materials():
    """保留原材质，仅微润色（金属粗糙度 / 塑料金属度）。不改动任何网格。"""
    for m in bpy.data.materials:
        if not m.name.startswith("mat_") or not m.use_nodes:
            continue
        bsdf = m.node_tree.nodes.get("Principled BSDF")
        if bsdf is None:
            continue
        base = bsdf.inputs["Base Color"].default_value
        rough = bsdf.inputs["Roughness"].default_value
        metal = bsdf.inputs["Metallic"].default_value
        if m.name in ("mat_0",):        # 红色 LED / LDR 壳体
            bsdf.inputs["Metallic"].default_value = 0.0
            bsdf.inputs["Roughness"].default_value = 0.28
        elif m.name in ("mat_5",):      # 0805 底部标记
            bsdf.inputs["Metallic"].default_value = 0.0
            bsdf.inputs["Roughness"].default_value = 0.45
        elif m.name in ("mat_6", "mat_10", "mat_11", "mat_9"):  # IC/电阻/连接器塑封
            bsdf.inputs["Metallic"].default_value = 0.0
            bsdf.inputs["Roughness"].default_value = 0.46
        elif m.name in ("mat_12",):     # 沉金
            bsdf.inputs["Roughness"].default_value = 0.26
        elif m.name in ("mat_13",):     # 铜/锡
            bsdf.inputs["Roughness"].default_value = 0.34
        elif m.name in ("mat_14", "mat_15"):  # 丝印
            bsdf.inputs["Roughness"].default_value = 0.72
        elif m.name in ("mat_16", "mat_17"):  # 阻焊：哑光深绿
            bsdf.inputs["Base Color"].default_value = (0.0, 0.165, 0.112, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.55
            bsdf.inputs["Alpha"].default_value = 0.975
        elif m.name in ("mat_18",):     # FR4 板材
            bsdf.inputs["Roughness"].default_value = 0.70
        elif metal > 0.5 and rough > 0.9:   # 镀锡引脚等
            bsdf.inputs["Roughness"].default_value = 0.34


def _lens_info(mesh_ob, slot=0):
    """返回 (透镜中心 XY, 透镜顶 Z, 透镜面数)。"""
    me = mesh_ob.data
    mw = mesh_ob.matrix_world
    pts = []
    nfaces = 0
    for poly in me.polygons:
        if poly.material_index == slot:
            nfaces += 1
            for vi in poly.vertices:
                pts.append(mw @ me.vertices[vi].co)
    if not pts:
        raise RuntimeError("LED 透镜材质槽为空: %s" % mesh_ob.name)
    zmin = min(p.z for p in pts)
    zmax = max(p.z for p in pts)
    thr = zmin + 0.60 * (zmax - zmin)
    top = [p for p in pts if p.z >= thr]
    cx = (min(p.x for p in top) + max(p.x for p in top)) / 2.0
    cy = (min(p.y for p in top) + max(p.y for p in top)) / 2.0
    return Vector((cx, cy, zmax)), nfaces


def _import_real_pcb(coll, assets, scene):
    before = set(bpy.data.objects)
    try:
        with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
            bpy.ops.import_scene.gltf(filepath=SPEC.REAL_PCB_GLB)
    except Exception:
        bpy.ops.import_scene.gltf(filepath=SPEC.REAL_PCB_GLB)
    new_objs = [o for o in bpy.data.objects if o not in before]
    if not new_objs:
        raise RuntimeError("glTF 导入失败: %s" % SPEC.REAL_PCB_GLB)
    for ob in new_objs:
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        coll.objects.link(ob)
    roots = [o for o in new_objs if o.parent is None]
    pcb_root = _empty("RealPCB_Root", coll, loc=(0.0, 0.0, 0.0), size=0.04)
    for r in roots:
        r.parent = pcb_root
        if r.name.startswith("Node_0") or r.type == 'EMPTY':
            r.location = Vector(SPEC.PCB_OFFSET_WORLD)
    bpy.context.view_layer.update()
    meshes = [o for o in new_objs if o.type == 'MESH']
    assets["pcb_root"] = pcb_root
    assets["pcb_meshes"] = meshes
    assets["pcb_empties"] = {o.name: o for o in new_objs if o.type == 'EMPTY'}
    assets["pcb_import_roots"] = roots
    return pcb_root, meshes, {o.name: o for o in new_objs if o.type == 'EMPTY'}


def _build_led_system(coll, assets, pcb_root, empties):
    """严格读取导入后真实 D1..D6 的透镜几何，建立自发光 + 灯光 + 光束。"""
    anchors, report, led_nodes, led_lights, led_fx = {}, {}, {}, {}, []
    beam_mat, beam_val = _mat_beam()
    assets["nodes"]["beam_power"] = beam_val
    for ref, (color, phase, emis, energy, lrad) in LED_SPECS.items():
        emp = empties.get(ref)
        if emp is None:
            raise RuntimeError("真实 PCB 中找不到 %s 空物体" % ref)
        mesh_ob = None
        for ch in emp.children:
            if ch.type == 'MESH':
                mesh_ob = ch
                break
        if mesh_ob is None:
            raise RuntimeError("%s 没有网格子物体" % ref)
        bpy.context.view_layer.update()
        lens_c, nfaces = _lens_info(mesh_ob, 0)
        foot = emp.matrix_world.translation.copy()
        exp = Vector(SPEC.PCB_COMPONENTS_WORLD[ref])
        err_lens = math.hypot(lens_c.x - exp.x, lens_c.y - exp.y) * 1000.0
        err_foot = math.hypot(foot.x - exp.x, foot.y - exp.y) * 1000.0
        anchors[ref] = lens_c
        report[ref] = {
            "lens_center": tuple(round(v, 6) for v in lens_c),
            "footprint": tuple(round(v, 6) for v in foot),
            "manifest": tuple(round(v, 6) for v in exp),
            "err_lens_mm": round(err_lens, 4),
            "err_footprint_mm": round(err_foot, 4),
            "lens_faces": nfaces,
            "mesh": mesh_ob.name,
        }
        # 透镜材质：复制原材质并加自发光（保留原网格）
        src = mesh_ob.material_slots[0].material
        mat = src.copy()
        mat.name = "PCB_LED_%s_Lens" % ref
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (color[0] * 0.85, color[1] * 0.85,
                                                   color[2] * 0.85, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = 0.18
        bsdf.inputs["Emission Color"].default_value = (color[0], color[1], color[2], 1.0)
        val = nt.nodes.new("ShaderNodeValue")
        val.name = "led_%s" % ref
        val.label = "led_%s" % ref
        val.outputs[0].default_value = 0.0
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = 'MULTIPLY'
        mul.inputs[1].default_value = emis
        nt.links.new(val.outputs[0], mul.inputs[0])
        nt.links.new(mul.outputs[0], bsdf.inputs["Emission Strength"])
        mesh_ob.material_slots[0].link = 'OBJECT'
        mesh_ob.material_slots[0].material = mat
        led_nodes[ref] = val
        # 点光
        ld = bpy.data.lights.new("LED_%s_Point" % ref, 'POINT')
        ld.color = color
        ld.energy = 0.0
        ld.shadow_soft_size = lrad
        lo = _obj("LED_%s_Point" % ref, ld, coll,
                  loc=(lens_c.x, lens_c.y, lens_c.z + (0.0022 if ref in ("D1", "D2") else 0.0014)),
                  parent=pcb_root)
        led_lights["%s_point" % ref] = lo
        led_fx.append(lo)
    # D1 前大灯：聚光灯 + 锥形光束
    a1 = anchors["D1"]
    sd = bpy.data.lights.new("LED_D1_Spot", 'SPOT')
    sd.color = LED_SPECS["D1"][0]
    sd.energy = 0.0
    sd.spot_size = math.radians(42.0)
    sd.spot_blend = 0.85
    sd.shadow_soft_size = 0.0025
    so = _obj("LED_D1_Spot", sd, coll, loc=(a1.x + 0.0020, a1.y, a1.z + 0.0010),
              parent=pcb_root)
    so.rotation_mode = 'QUATERNION'
    so.rotation_quaternion = Vector((1.0, 0.0, 0.14)).normalized().to_track_quat('-Z', 'Y')
    led_lights["D1_spot"] = so
    led_fx.append(so)
    # 光束锥：沿局部 +X
    L, r0, r1 = 0.200, 0.0020, 0.0215
    segs = 28
    verts, faces = [], []
    for k in range(segs):
        a = 2 * math.pi * k / segs
        verts.append((0.0, r0 * math.cos(a), r0 * math.sin(a)))
    for k in range(segs):
        a = 2 * math.pi * k / segs
        verts.append((L, r1 * math.cos(a), r1 * math.sin(a)))
    for k in range(segs):
        k2 = (k + 1) % segs
        faces.append((k, k2, segs + k2, segs + k))
    beam = _mesh_obj("FX_HeadlightBeam", verts, faces, coll, mats=(beam_mat,), smooth=True,
                     sharp=None)
    beam.parent = pcb_root
    beam.location = (a1.x + 0.0018, a1.y, a1.z - 0.0012)
    beam.rotation_euler = (0.0, math.radians(-8.0), 0.0)
    led_fx.append(beam)
    assets["led_anchors"] = anchors
    assets["led_report"] = report
    assets["nodes"].update({"led_%s" % k: v for k, v in led_nodes.items()})
    assets["lights"] = led_lights
    assets["led_fx_objects"] = led_fx
    assets["_led_nodes"] = led_nodes
    assets["_led_lights"] = led_lights
    return anchors


# --------------------------------------------------------------------------- #
# 4) USB-C 线缆 + 遮光帽
# --------------------------------------------------------------------------- #
def _cable_world_path():
    """插入状态下线缆在桌面上的走线（世界坐标，含末端垂出桌沿）。"""
    return [(-0.0563, -0.0300, 0.0016), (-0.0563, -0.0500, 0.0016),
            (-0.0700, -0.0750, 0.0016), (-0.1100, -0.0940, 0.0016),
            (-0.1700, -0.0960, 0.0016), (-0.2400, -0.0900, 0.0016),
            (-0.3100, -0.1000, 0.0016), (-0.3800, -0.1350, 0.0016),
            (-0.4400, -0.1900, 0.0016), (-0.4850, -0.2600, 0.0016),
            (-0.5150, -0.3350, 0.0016), (-0.5300, -0.3690, 0.0016),
            (-0.5380, -0.3900, -0.0100), (-0.5420, -0.4100, -0.0400),
            (-0.5450, -0.4200, -0.0750)]


def _build_usbc(coll, assets):
    shell_m = _mat_simple("Act5_USBC_Shell", (0.78, 0.79, 0.81), metallic=1.0, rough=0.16)
    over_m = _mat_simple("Act5_USBC_Overmold", (0.012, 0.012, 0.013), rough=0.55)
    braid_m = _mat_braided()

    # 实测 J1 母座（世界坐标）
    j1x = SPEC.PCB_COMPONENTS_WORLD["J1"][0]
    front_y = -0.11175 + SPEC.PCB_OFFSET_WORLD[1]      # 母座前端面
    cav_z = -0.00175 + SPEC.PCB_OFFSET_WORLD[2]        # 腔体中心高度
    insert_depth = 0.0046                              # 腔体净深 5.0mm
    seated = Vector((j1x, front_y + insert_depth, cav_z))

    W, H, T = 0.00825, 0.00240, 0.00035
    shell_len = 0.0065
    outer = _stadium_pts(W, H, 10)
    inner = _stadium_pts(W - 2 * T, H - 2 * T, 10)
    n = len(outer)
    verts, faces = [], []
    # 局部坐标：插头前端在原点，插头沿 -Y 延伸
    for x, z in outer:
        verts.append((x, 0.0, z))
    for x, z in outer:
        verts.append((x, -shell_len, z))
    for x, z in inner:
        verts.append((x, 0.0, z))
    for x, z in inner:
        verts.append((x, -shell_len + 0.0008, z))
    o_f, o_b, i_f, i_b = 0, n, 2 * n, 3 * n
    for i in range(n):
        j = (i + 1) % n
        faces.append((o_f + i, o_f + j, o_b + j, o_b + i))      # 外壁
        faces.append((o_f + j, o_f + i, i_f + i, i_f + j))      # 前端环
        faces.append((i_f + j, i_f + i, i_b + i, i_b + j))      # 内壁
    faces.append(tuple(range(i_b, i_b + n)))                    # 内腔底
    faces.append(tuple(reversed(range(o_b, o_b + n))))          # 后端面
    shell = _mesh_obj("USBC_Shell", verts, faces, coll, mats=(shell_m,), smooth=True,
                      sharp=35.0)

    # 护套（低矮型，避免穿桌面）：宽 10.4mm、高 3.1mm
    om_len, om_w, om_h = 0.0125, 0.0104, 0.0031
    om = _extrude_rrect("USBC_Overmold", om_w, om_len, 0.0012, 0.0, om_h, coll, n=4,
                        chamfer=0.0004, mats=(over_m,))
    om.location = (0.0, -shell_len - om_len / 2.0, -om_h / 2.0)
    # 应力释放
    sr_pts = [(0.0, -shell_len - om_len, 0.0), (0.0, -shell_len - om_len - 0.004, 0.0),
              (0.0, -shell_len - om_len - 0.0085, 0.0)]
    sr = _sweep("USBC_StrainRelief", sr_pts,
                [(0.0072, 0.0029), (0.0052, 0.0027), (0.0036, 0.0026)], coll,
                mats=(over_m,), smooth=False)
    # 编织线缆（局部坐标 = 世界 - seated）
    path_world = _cable_world_path()
    local = [(p[0] - seated.x, p[1] - seated.y, p[2] - seated.z) for p in path_world]
    local = [(0.0, -shell_len - om_len - 0.0075, 0.0)] + local
    cable = _tube("USBC_BraidedCable", local, 0.00155, coll, segs=14, mats=(braid_m,),
                  uv_scale=1.0)

    # 合并成单一物体（原点 = 插头最前端）
    parts = [shell, om, sr, cable]
    bm = bmesh.new()
    mat_list = [shell_m, over_m, braid_m]
    for ob in parts:
        me = ob.data
        tmp = bmesh.new()
        tmp.from_mesh(me)
        tmp.transform(ob.matrix_basis)
        for f in tmp.faces:
            f.material_index = mat_list.index(me.materials[f.material_index])
        tmpme = bpy.data.meshes.new("tmp")
        tmp.to_mesh(tmpme)
        tmp.free()
        bm.from_mesh(tmpme)
        bpy.data.meshes.remove(tmpme)
    merged = bpy.data.meshes.new("Prop_USBC_Cable")
    bm.to_mesh(merged)
    bm.free()
    for m in mat_list:
        merged.materials.append(m)
    merged.shade_smooth()
    merged.set_sharp_from_angle(angle=math.radians(38.0))
    for ob in parts:
        me = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.meshes.remove(me)
    cable_ob = _obj("Prop_USBC_Cable", merged, coll, loc=tuple(seated))
    assets["usbc_cable"] = cable_ob
    assets["usbc_seated_loc"] = tuple(seated)
    assets["usbc_retracted_loc"] = (seated.x, seated.y - 0.060, seated.z)
    assets["usbc_j1"] = {"x": j1x, "front_y": front_y, "cavity_z": cav_z,
                         "insert_depth": insert_depth}
    return cable_ob


def _build_ldr_cap(coll, assets, pcb_meshes):
    mat = _mat_simple("Act5_LDR_CapAnodized", (0.016, 0.016, 0.018), metallic=0.92,
                      rough=0.40)
    # 实测 LDR1 实体中心（世界坐标）
    ldr = None
    for ob in pcb_meshes:
        if ob.parent is not None and ob.parent.name == "LDR1":
            ldr = ob
            break
    if ldr is None:
        raise RuntimeError("找不到 LDR1 网格")
    bpy.context.view_layer.update()
    mw = ldr.matrix_world
    pts = [mw @ v.co for v in ldr.data.vertices]
    cx = (min(p.x for p in pts) + max(p.x for p in pts)) / 2.0
    cy = (min(p.y for p in pts) + max(p.y for p in pts)) / 2.0
    top_z = max(p.z for p in pts)
    board_top = 0.00158 + SPEC.PCB_OFFSET_WORLD[2]
    R_out, H, wall, top_t = 0.00530, 0.0080, 0.00050, 0.00080
    R_in = R_out - wall
    knurl = 72
    verts, faces = [], []
    # 外壁（滚花）+ 内壁 + 顶 + 底环
    for k in range(knurl):
        a = 2 * math.pi * k / knurl
        rr = R_out + (0.00014 if k % 2 == 0 else 0.0)
        verts.append((rr * math.cos(a), rr * math.sin(a), 0.0))
    for k in range(knurl):
        a = 2 * math.pi * k / knurl
        verts.append((rr * math.cos(a), rr * math.sin(a), H - 0.0006))
    for k in range(knurl):
        a = 2 * math.pi * k / knurl
        rr = R_out - 0.0005
        verts.append((rr * math.cos(a), rr * math.sin(a), H))
    for k in range(knurl):
        a = 2 * math.pi * k / knurl
        verts.append((R_in * math.cos(a), R_in * math.sin(a), 0.0))
    for k in range(knurl):
        a = 2 * math.pi * k / knurl
        verts.append((R_in * math.cos(a), R_in * math.sin(a), H - top_t))
    o0, o1, o2, i0, i1 = 0, knurl, 2 * knurl, 3 * knurl, 4 * knurl
    for k in range(knurl):
        j = (k + 1) % knurl
        faces.append((o0 + k, o0 + j, o1 + j, o1 + k))
        faces.append((o1 + k, o1 + j, o2 + j, o2 + k))
        faces.append((o0 + j, o0 + k, i0 + k, i0 + j))
        faces.append((i0 + j, i0 + k, i1 + k, i1 + j))
    faces.append(tuple(range(o2, o2 + knurl)))
    faces.append(tuple(reversed(range(i1, i1 + knurl))))
    cap = _mesh_obj("Prop_LDR_Cap", verts, faces, coll, mats=(mat,), smooth=True, sharp=30.0)
    seat = Vector((cx, cy, board_top + 0.00005))
    cap.location = seat
    assets["ldr_cap"] = cap
    assets["ldr_seated_loc"] = tuple(seat)
    assets["ldr_info"] = {"center_xy": (cx, cy), "top_z": top_z,
                          "half_diag_mm": round(math.hypot(0.0035, 0.0030) * 1000, 3),
                          "cap_inner_r_mm": round(R_in * 1000, 3)}
    return cap


# --------------------------------------------------------------------------- #
# 主构建入口
# --------------------------------------------------------------------------- #
def build_workbench_press_pcb(scene):
    """构建全部舞台资产，返回 assets 字典（见模块 docstring 的 API 契约）。"""
    assets = {"nodes": {}, "lights": {}, "collections": {}}
    colls = {}
    for name in COLL_NAMES:
        coll = _ensure_collection(name, scene)
        _purge_collection(coll)
        colls[name] = coll
        assets["collections"][name] = coll
    # 清理上一轮构建遗留的孤儿材质（重建幂等）
    for m in list(bpy.data.materials):
        if m.users == 0 and m.name.startswith(("mat_", "PCB_LED_", "FX_", "WB_", "BG_",
                                               "Prop_", "Press_", "Act5_")):
            bpy.data.materials.remove(m)

    cable_pts = _cable_world_path()
    _build_bench(colls["Stage_Workbench"], assets)
    _build_bokeh_wall(colls["Stage_Workbench"], assets)
    _build_tweezers(colls["Stage_Workbench"])
    _build_solder_spool(colls["Stage_Workbench"])
    _build_carrier_tape(colls["Stage_Workbench"])
    _build_bouncers(colls["Stage_Workbench"], assets, cable_pts)

    _build_press(colls["Stage_Press_FX"], assets)
    _build_impact_fx(colls["Stage_Press_FX"], assets)

    pcb_root, pcb_meshes, empties = _import_real_pcb(colls["Real_PCB"], assets, scene)
    _retouch_pcb_materials()
    _build_led_system(colls["Real_PCB"], assets, pcb_root, empties)

    _build_usbc(colls["Act5_Props"], assets)
    _build_ldr_cap(colls["Act5_Props"], assets, pcb_meshes)

    assets["_state"] = {"pcb_visible": True, "props_visible": True}
    bpy.context.view_layer.update()
    return assets


# --------------------------------------------------------------------------- #
# 动画控制 API（全部关键帧，零 Driver）
# --------------------------------------------------------------------------- #
def _key_node(node, frame, value):
    node.outputs[0].default_value = float(value)
    node.outputs[0].keyframe_insert("default_value", frame=frame)


def _key_light(light_ob, frame, energy):
    light_ob.data.energy = float(energy)
    light_ob.data.keyframe_insert("energy", frame=frame)


def set_pcb_visible(assets, frame: int, visible: bool):
    """真实 PCB（含 6 颗 LED 自发光 / 灯光 / 光束）显隐。"""
    state = assets.setdefault("_state", {})
    state["pcb_visible"] = bool(visible)
    targets = list(assets.get("pcb_meshes", [])) + list(assets.get("led_fx_objects", []))
    for ob in targets:
        if ob.type == 'MESH':
            ob.hide_render = not visible
            ob.hide_viewport = not visible
            ob.keyframe_insert("hide_render", frame=frame)
            ob.keyframe_insert("hide_viewport", frame=frame)
    if not visible:
        for ref, node in assets.get("_led_nodes", {}).items():
            _key_node(node, frame, 0.0)
        for key, lo in assets.get("_led_lights", {}).items():
            _key_light(lo, frame, 0.0)
        _key_node(assets["nodes"]["beam_power"], frame, 0.0)


def set_pcb_leds(assets, frame: int, steady_power: float, phase_a: float, phase_b: float):
    """D1/D2 = steady；D3/D5 = phase_a；D4/D6 = phase_b（0..1+）。"""
    visible = assets.get("_state", {}).get("pcb_visible", True)
    s = float(steady_power) if visible else 0.0
    a = float(phase_a) if visible else 0.0
    b = float(phase_b) if visible else 0.0
    powers = {"D1": s, "D2": s, "D3": a, "D4": b, "D5": a, "D6": b}
    for ref, p in powers.items():
        node = assets["_led_nodes"][ref]
        _key_node(node, frame, p)
        lo = assets["_led_lights"]["%s_point" % ref]
        _key_light(lo, frame, LED_SPECS[ref][3] * p)
    _key_light(assets["_led_lights"]["D1_spot"], frame, 0.22 * s)
    _key_node(assets["nodes"]["beam_power"], frame, s)


def set_bokeh_power(assets, frame: int, power: float):
    """圣诞散景彩灯亮度通道（0 灭 / 1 常态 / >1 璀璨）。"""
    _key_node(assets["nodes"]["bokeh_power"], frame, float(power))


def set_impact_fx(assets, frame: int, spark_t: float, smoke_t: float):
    """压板砸地火花 / 松香烟。spark_t、smoke_t ∈ [0,1]（<=0 隐藏，>=1 结束）。"""
    st, mt = float(spark_t), float(smoke_t)
    for ob, prm in zip(assets["sparks"], assets["_spark_params"]):
        if st <= 0.0 or st >= 1.0:
            ob.scale = (0.0, 0.0, 0.0)
            ob.location = prm["p0"]
        else:
            t = st * SPARK_LIFE * prm["life"]
            pos = prm["p0"] + prm["v"] * t + Vector((0, 0, 0.5 * SPARK_GRAVITY * t * t))
            if pos.z < 0.0007:
                pos.z = 0.0007
            k = 1.0 - (st * prm["life"]) ** 1.4
            k = max(0.0, k)
            ob.location = pos
            ob.scale = (prm["thick"] * (0.4 + 0.6 * k), prm["thick"] * (0.4 + 0.6 * k), max(k, 0.0))
        ob.keyframe_insert("location", frame=frame)
        ob.keyframe_insert("scale", frame=frame)
    for ob, prm in zip(assets["smokes"], assets["_smoke_params"]):
        if mt <= 0.0 or mt >= 1.0:
            ob.scale = (0.0, 0.0, 0.0)
            ob.location = prm["p0"]
        else:
            u = max(0.0, (mt - prm["delay"]) / max(1e-6, 1.0 - prm["delay"]))
            ease = 1.0 - (1.0 - u) ** 2.2
            ob.location = prm["p0"] + prm["drift"] * ease
            r = prm["r"] * (0.25 + prm["grow"] * ease)
            ob.scale = (r, r, r * 0.92)
        ob.keyframe_insert("location", frame=frame)
        ob.keyframe_insert("scale", frame=frame)
    a = 0.0 if (mt <= 0.0 or mt >= 1.0) else min(1.0, mt * 6.0) * (1.0 - mt) ** 1.15
    _key_node(assets["nodes"]["smoke_alpha"], frame, 0.82 * a)
    s = 0.0 if (st <= 0.0 or st >= 1.0) else 26.0 * (1.0 - st) ** 1.3 + 4.0
    _key_node(assets["nodes"]["spark_strength"], frame, s)


def set_act5_props_visible(assets, frame: int, visible: bool):
    """USB-C 线缆 / 遮光帽显隐（Act 5 之前应隐藏）。"""
    assets.setdefault("_state", {})["props_visible"] = bool(visible)
    for ob in (assets.get("usbc_cable"), assets.get("ldr_cap")):
        if ob is None:
            continue
        ob.hide_render = not visible
        ob.hide_viewport = not visible
        ob.keyframe_insert("hide_render", frame=frame)
        ob.keyframe_insert("hide_viewport", frame=frame)


# --------------------------------------------------------------------------- #
# 自测：校验 + 4 宫格 CPU 渲染
# --------------------------------------------------------------------------- #
def _validate(assets, scene):
    ok = True
    meshes = assets["pcb_meshes"]
    print("[M4-PCB] 真实 PCB 网格数 = %d" % len(meshes))
    if len(meshes) < 25:
        print("[M4-PCB][FAIL] 网格数 < 25"); ok = False

    mn = Vector((1e9, 1e9, 1e9)); mx = Vector((-1e9, -1e9, -1e9))
    nan = 0
    for ob in meshes:
        mw = ob.matrix_world
        for v in ob.data.vertices:
            p = mw @ v.co
            if any(math.isnan(c) or math.isinf(c) for c in p):
                nan += 1
            for i in range(3):
                mn[i] = min(mn[i], p[i]); mx[i] = max(mx[i], p[i])
    print("[M4-PCB] PCB 世界包围盒 min=(%.6f, %.6f, %.6f) max=(%.6f, %.6f, %.6f)"
          % (*mn, *mx))
    print("[M4-PCB] 中心 XY=(%.6f, %.6f)  底面 Z=%.6f" % ((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z))
    if abs(mn.z) > 0.001:
        print("[M4-PCB][FAIL] 底面未贴桌 Z=0 ±0.001"); ok = False
    if abs((mn.x + mx.x) / 2) > 0.002 or abs((mn.y + mx.y) / 2) > 0.002:
        print("[M4-PCB][FAIL] PCB 未居中"); ok = False
    if nan:
        print("[M4-PCB][FAIL] NaN 顶点数 = %d" % nan); ok = False
    else:
        print("[M4-PCB] 零 NaN ✓")

    # 正面 F.Cu 朝 +Z：F.SilkS 网格应高于 B.SilkS
    zs = {}
    for ob in meshes:
        if ob.parent is not None and ob.parent.name == "Node_0":
            z = max((ob.matrix_world @ v.co).z for v in ob.data.vertices)
            zs[ob.name] = (z, len(ob.data.vertices))
    top = max(zs.values(), key=lambda t: t[0])[0]
    print("[M4-PCB] 板面最高层 Z=%.6f（正面朝 +Z）" % top)
    d1 = assets["led_anchors"]["D1"]
    if d1.z < 0.010:
        print("[M4-PCB][FAIL] D1 灯帽不在 +Z 侧（正面朝上失败）"); ok = False
    if d1.x < 0.0:
        print("[M4-PCB][FAIL] 喙/车头未朝 +X"); ok = False
    print("[M4-PCB] 喙朝 +X（车灯 D1 位于 X=%+.4f）" % d1.x)

    worst = 0.0
    for ref, rep in assets["led_report"].items():
        print("[M4-PCB] %s lens=%s foot=%s err_lens=%.3fmm err_footprint=%.3fmm"
              % (ref, rep["lens_center"], rep["footprint"], rep["err_lens_mm"],
                 rep["err_footprint_mm"]))
        worst = max(worst, rep["err_lens_mm"], rep["err_footprint_mm"])
        if rep["err_lens_mm"] >= 1.5 or rep["err_footprint_mm"] >= 1.5:
            print("[M4-PCB][FAIL] %s 锚点误差 >= 1.5mm" % ref); ok = False
    print("[M4-PCB] LED 锚点最大误差 = %.3f mm" % worst)

    # 零 Driver
    drivers = 0
    for coll in (bpy.data.objects, bpy.data.materials, bpy.data.lights, bpy.data.meshes,
                 bpy.data.node_groups, bpy.data.worlds, bpy.data.cameras):
        for idb in coll:
            ad = getattr(idb, "animation_data", None)
            if ad is not None and len(ad.drivers) > 0:
                drivers += len(ad.drivers)
            nt = getattr(idb, "node_tree", None)
            if nt is not None and nt.animation_data is not None:
                drivers += len(nt.animation_data.drivers)
    print("[M4-PCB] Driver 数 = %d" % drivers)
    if drivers:
        print("[M4-PCB][FAIL] 存在 Driver"); ok = False

    fonts = [o.name for o in bpy.data.objects if o.type == 'FONT']
    print("[M4-PCB] 文字物体数 = %d" % len(fonts))
    if fonts:
        print("[M4-PCB][FAIL] 存在文字物体: %s" % fonts); ok = False

    # 压板底面
    ram = assets["press_parts"]["ram"]
    zb = min((ram.matrix_world @ v.co).z for v in ram.data.vertices)
    print("[M4-PCB] 压板最底面 Z=%.6f（root z=%.6f）" % (zb, assets["press_root"].location.z))
    if abs(zb) > 1e-5:
        print("[M4-PCB][FAIL] 压板底面未在 Z=0"); ok = False

    print("[M4-PCB] 弹跳件: SMD=%d 焊锡珠=%d 火花=%d 烟团=%d 散景灯=%d"
          % (len(assets["smd_bouncers"]), len(assets["solder_bouncers"]),
             len(assets["sparks"]), len(assets["smokes"]), len(assets["bokeh_bulbs"])))
    print("[M4-PCB] USB-C 插入位 = %s ; J1 = %s" % (assets["usbc_seated_loc"], assets["usbc_j1"]))
    print("[M4-PCB] 遮光帽 = %s ; LDR = %s" % (assets["ldr_seated_loc"], assets["ldr_info"]))
    print("[M4-PCB] 校验结果: %s" % ("PASS" if ok else "FAIL"))
    return ok


def _look_at(ob, target):
    d = Vector(target) - ob.location
    ob.rotation_mode = 'QUATERNION'
    ob.rotation_quaternion = d.to_track_quat('-Z', 'Y')


def _add_area(name, coll, loc, target, size, energy, color=(1, 1, 1)):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.shape = 'RECTANGLE'
    ld.size = size[0]
    ld.size_y = size[1]
    ld.energy = energy
    ld.color = color
    ob = _obj(name, ld, coll, loc=loc)
    _look_at(ob, target)
    return ob


def _render_check(assets, scene, out_path):
    import numpy as np
    import tempfile

    st = _ensure_collection("SelfTest_Rig", scene)
    _purge_collection(st)
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = False
    try:
        scene.cycles.use_denoising = True
        scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    except Exception:
        scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 6
    scene.cycles.transparent_max_bounces = 12
    scene.render.resolution_x = 960
    scene.render.resolution_y = 540
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.view_settings.view_transform = 'AgX'
    scene.render.threads_mode = 'AUTO'

    world = bpy.data.worlds.new("SelfTestWorld")
    world.use_nodes = True
    scene.world = world
    bg = world.node_tree.nodes["Background"]

    cam_data = bpy.data.cameras.new("SelfTestCam")
    cam = _obj("SelfTestCam", cam_data, st)
    scene.camera = cam
    cam_data.dof.use_dof = True

    key = _add_area("SelfTest_Key", st, (-0.55, -0.60, 0.75), (0.0, 0.0, 0.02),
                    (0.55, 0.40), 24.0, (1.0, 0.86, 0.68))
    fill = _add_area("SelfTest_Fill", st, (0.70, -0.45, 0.35), (0.0, 0.0, 0.02),
                     (0.50, 0.50), 7.0, (1.0, 0.90, 0.80))
    rim = _add_area("SelfTest_Rim", st, (0.15, 0.60, 0.55), (0.0, 0.0, 0.03),
                    (0.60, 0.30), 12.0, (1.0, 0.78, 0.55))
    night = _add_area("SelfTest_Night", st, (-0.40, -0.50, 0.55), (0.0, 0.0, 0.01),
                      (0.50, 0.50), 26.0, (0.15, 0.35, 1.0))

    def set_cam(loc, target, lens, fstop, focus):
        cam.location = loc
        _look_at(cam, target)
        cam_data.lens = lens
        cam_data.dof.aperture_fstop = fstop
        cam_data.dof.focus_distance = focus

    def set_world(col, strength):
        bg.inputs["Color"].default_value = (col[0], col[1], col[2], 1.0)
        bg.inputs["Strength"].default_value = strength

    tmpdir = tempfile.mkdtemp(prefix="m4_stage_pcb_")
    panels = []

    press = assets["press_root"]
    # ① 工作台全景 + 液压压板
    press.location.z = 0.100
    set_pcb_visible(assets, 1, False)
    set_act5_props_visible(assets, 1, False)
    set_bokeh_power(assets, 1, 1.0)
    set_impact_fx(assets, 1, 0.0, 0.0)
    key.data.energy = 24.0
    fill.data.energy = 7.0
    rim.data.energy = 12.0
    night.data.energy = 0.0
    set_world((0.020, 0.014, 0.010), 1.0)
    set_cam((0.03, -1.05, 0.23), (0.0, 0.02, 0.100), 45.0, 2.8, 1.05)
    scene.frame_set(1)
    p = os.path.join(tmpdir, "panel1.png")
    scene.render.filepath = p
    bpy.ops.render.render(write_still=True)
    panels.append(p)

    # ② 真实 PCB 3/4 微距（关闭 DOF，保证整板清晰验收）
    press.location.z = assets["press_parked_z"]
    set_pcb_visible(assets, 2, True)
    set_pcb_leds(assets, 2, 0.0, 0.0, 0.0)
    set_cam((0.115, -0.215, 0.150), (0.002, 0.004, 0.004), 62.0, 8.0, 0.268)
    cam_data.dof.use_dof = False
    scene.frame_set(2)
    p = os.path.join(tmpdir, "panel2.png")
    scene.render.filepath = p
    bpy.ops.render.render(write_still=True)
    panels.append(p)

    # ③ 暗蓝圣诞夜 + 6 颗 LED 全亮 + USB-C 已插 + 遮光帽
    set_act5_props_visible(assets, 3, True)
    set_pcb_leds(assets, 3, 1.0, 1.0, 1.0)
    set_bokeh_power(assets, 3, 3.0)
    key.data.energy = 0.0
    fill.data.energy = 0.0
    rim.data.energy = 3.0
    night.data.energy = 16.0
    set_world((0.004, 0.010, 0.032), 1.0)
    cam_data.dof.use_dof = True
    set_cam((-0.050, -0.290, 0.150), (-0.018, -0.002, 0.004), 55.0, 11.0, 0.320)
    scene.frame_set(3)
    p = os.path.join(tmpdir, "panel3.png")
    scene.render.filepath = p
    bpy.ops.render.render(write_still=True)
    panels.append(p)

    # ④ 压板砸地 + 火花 + 松香烟
    set_pcb_visible(assets, 4, False)
    set_act5_props_visible(assets, 4, False)
    press.location.z = assets["press_slam_z"]
    set_impact_fx(assets, 4, 0.22, 0.30)
    set_bokeh_power(assets, 4, 1.0)
    key.data.energy = 20.0
    fill.data.energy = 5.0
    rim.data.energy = 10.0
    night.data.energy = 0.0
    set_world((0.018, 0.012, 0.009), 1.0)
    cam_data.dof.use_dof = True
    set_cam((0.17, -0.40, 0.17), (0.0, -0.01, 0.035), 50.0, 2.8, 0.44)
    scene.frame_set(4)
    p = os.path.join(tmpdir, "panel4.png")
    scene.render.filepath = p
    bpy.ops.render.render(write_still=True)
    panels.append(p)

    # 合成 2x2
    arrs = []
    for path in panels:
        im = bpy.data.images.load(path)
        w, h = im.size
        buf = np.empty(w * h * 4, dtype=np.float32)
        im.pixels.foreach_get(buf)
        arrs.append(buf.reshape(h, w, 4))
        bpy.data.images.remove(im)
    H, W = arrs[0].shape[:2]
    out = np.zeros((H * 2, W * 2, 4), dtype=np.float32)
    out[..., 3] = 1.0
    # Blender 图像行序自下而上：上排 = 高行号
    out[H:, :W] = arrs[0]
    out[H:, W:] = arrs[1]
    out[:H, :W] = arrs[2]
    out[:H, W:] = arrs[3]
    img = bpy.data.images.new("stage_pcb_check", W * 2, H * 2, alpha=False)
    img.pixels.foreach_set(out.ravel())
    img.filepath_raw = out_path
    img.file_format = 'PNG'
    img.save()
    print("[M4-PCB] 4 宫格验收图已写入 %s" % out_path)


def _self_test():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    assets = build_workbench_press_pcb(scene)
    ok = _validate(assets, scene)
    if os.environ.get("M4_SKIP_RENDER") == "1":
        print("[M4-PCB] M4_SKIP_RENDER=1 → 跳过渲染")
        return
    out = os.path.join(SPEC.OUT_DIR, "stage_pcb_check.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    _render_check(assets, scene, out)
    if not ok:
        raise SystemExit("[M4-PCB] 校验失败")


if __name__ == "__main__":
    _self_test()
