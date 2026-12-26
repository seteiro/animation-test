#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M4-HERO-01 · 皮克斯级白羽圣诞帽 3D 鹈鹕 + 镀铬迷你自行车
=====================================================================
纯程序化细分曲面建模（bmesh 放样 / 车削 / 环面 / 体素融合）+ 纯 FK 骨骼绑定。
零 Python Driver、零 STRETCH_TO、零 IK；所有骨骼 inherit_scale = 'AVERAGE'。

坐标契约（与 film_spec.HERO_CONTRACT 完全一致）
------------------------------------------------
* Collection = "Hero_Pelican_Bike"，骨架对象 = "PelicanBike_Rig"
* 桌面上表面 Z = 0.000；车头与鹈鹕巨喙统一朝 +X（向右），相机在 -Y 侧看侧面
* 轮胎外半径 R = 0.0255 m；后轮中心 x = -0.034 m；前轮中心 x = +0.038 m
* 整车（含喙 / 尾羽）长约 0.141 m，含圣诞帽高约 0.124 m，厚约 0.052 m
* 侧面剪影与真实 PCB (build/top.png) 呼应：长喙向右、帽子向左后方垂坠、
  6 辐镂空车轮、尾羽在左、头灯在前

骨骼层级（全部 rotation_mode = 'XYZ'）
------------------------------------------------
Root
├── Wheel_Rear          车轮，绕自身 Y(=世界 Y) 旋转 = 滚动（正值 = 向前滚）
└── BikeFrame           轴心在后轮轴；绕 Y 旋转 = 翘头 / 压车（负值 = 抬头）
    ├── Wheel_Front
    ├── Crank           绕 Y 旋转 = 踩踏
    │   ├── Pedal_L / Pedal_R   （set_crank_angle() 会自动反向保持踏板水平）
    └── PelicanBody
        ├── Neck → Head
        │           ├── Jaw（张喙，正 Y 旋转 = 下喙张开）、BeakUpper（负 Y = 喙尖上抬）
        │           ├── EyeLids（组骨骼，不形变）
        │           │     ├── EyelidUpper_L/R、EyelidLower_L/R（绕自身 X：正值 = 睁眼）
        │           │     └── Brow_L/R（location.z = 眉毛升降，rotation.y = 眉毛倾斜）
        │           ├── Pupils（组骨骼，不形变）
        │           │     └── PupilGaze_L/R（绕 X / Z = 视线上下 / 左右）
        │           │           └── Pupil_L/R（scale = 瞳孔缩放；骨骼头在瞳孔顶点）
        │           └── HatBase → HatMid → HatPom（绒球弹簧骨骼）
        ├── Wing_L / Wing_R     （轴心在肩；rotation.y 正值 = 翅尖上抬，rotation.z = 外展）
        └── Foot_L / Foot_R     （轴心在脚踝；腿为橡皮管蒙皮，随脚骨拉伸）

轴向约定：除眼睛相关骨骼外，所有骨骼静止姿态的局部轴 = 世界轴
（骨骼指向 +Y、roll = 0），因此 rotation_euler.x = 绕世界 X（侧倾），
.y = 绕世界 Y（侧视图平面内的俯仰 / 滚动），.z = 绕世界 Z（转向）。
眼睛骨骼（*_L/R）局部 Y = 视线方向、Z = 眼上方、X = 眼睑转轴。
所有网格均以物体级父级挂在 rig 对象下（整体移动 rig.location 即可带动全部网格）。

导出 API（供 build_film.py 直接调用）
------------------------------------------------
    assets = build_pelican_bike(scene)   # {"collection","rig","meshes","nodes","wheel_radius"}
    set_pelican_expression(assets, frame, mode)   # 0=happy 1=smug_grin 2=shocked_wide
    set_pelican_visible(assets, frame, visible)   # CONSTANT 关键帧 hide_render/hide_viewport
    set_crank_angle(assets, frame, angle)         # 附赠：曲柄 + 踏板 + 双脚联动

自测（纯 CPU）：
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P mod_pelican_bike.py
    环境变量 M4_HERO_QUICK=1（640x480 / 8 samples）、M4_HERO_VIEWS=side,shock,smug,happy 可做快速目检。
"""
import math
import os
import random
import sys
import tempfile

import bpy
import bmesh
from mathutils import Vector, Matrix

V = Vector

# ----------------------------------------------------------------------------- 契约常量
RIG_NAME = "PelicanBike_Rig"
COLL_NAME = "Hero_Pelican_Bike"

WHEEL_R = 0.0255
REAR_X = -0.034
FRONT_X = 0.038
AXLE_Z = WHEEL_R

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output")
TURNAROUND_PNG = os.path.join(OUT_DIR, "hero_pelican_turnaround.png")

# ----------------------------------------------------------------------------- 自行车几何
TIRE_R = 0.0027                       # 轮胎截面半径（外半径 = WHEEL_R）
BB = V((0.0010, 0.0, 0.0262))         # 中轴
SC = V((-0.0085, 0.0, 0.0490))        # 座管顶 / 上管后端
SEAT_TOP = V((-0.0103, 0.0, 0.0528))
HT_TOP = V((0.0222, 0.0, 0.0668))     # 头管顶
HT_BOT = V((0.0262, 0.0, 0.0562))     # 头管底 = 前叉肩
STEER_DIR = (HT_TOP - HT_BOT).normalized()
CROWN = HT_BOT.copy()
BAR_C = V((0.0168, 0.0, 0.0732))      # 车把夹持中心
BAR_HALF = [BAR_C, V((0.0172, 0.0080, 0.0736)), V((0.0166, 0.0145, 0.0744)),
            V((0.0140, 0.0195, 0.0751)), V((0.0100, 0.0225, 0.0755))]
DROPOUT_Y = 0.0064
CRANK_LEN = 0.0090
CRANK_ANG_R = math.radians(-25.0)     # 右曲柄（相机侧）初始角
CHAIN_Y = -0.0085
RING_R = 0.0078
COG_R = 0.0036
PEDAL_Y = 0.0172

# ----------------------------------------------------------------------------- 鹈鹕几何
BODY_SECTIONS = [  # x, zc, 上半高, 下半高, 半宽
    (-0.0640, 0.0790, 0.0030, 0.0030, 0.0035),
    (-0.0580, 0.0765, 0.0085, 0.0080, 0.0095),
    (-0.0500, 0.0745, 0.0125, 0.0120, 0.0150),
    (-0.0380, 0.0725, 0.0160, 0.0155, 0.0200),
    (-0.0260, 0.0715, 0.0170, 0.0170, 0.0222),
    (-0.0120, 0.0715, 0.0170, 0.0170, 0.0222),
    (-0.0020, 0.0730, 0.0160, 0.0155, 0.0200),
    (0.0060, 0.0760, 0.0130, 0.0125, 0.0160),
    (0.0110, 0.0790, 0.0085, 0.0085, 0.0105),
]
BODY_C = V((-0.0260, 0.0, 0.0715))
NECK_PTS = [V((0.0045, 0, 0.0800)), V((0.0040, 0, 0.0855)), V((0.0020, 0, 0.0910)), V((0.0000, 0, 0.0975))]
NECK_RAD = [0.0100, 0.0093, 0.0087, 0.0088]
HEAD_C = V((-0.0010, 0.0, 0.1025))
HZ = HEAD_C.z
HEAD_R = V((0.0145, 0.0138, 0.0150))
SNOUT_C = V((0.0085, 0.0, HZ - 0.0027))
SNOUT_R = V((0.0075, 0.0064, 0.0070))
THIGH_C = V((-0.0040, 0.0118, 0.0580))
THIGH_R = V((0.0065, 0.0055, 0.0060))

EYE_R = 0.0074
LID_R = EYE_R * 1.07
EYE_OFF = V((0.0030, 0.0094, -0.0030))          # 相对 HEAD_C，y 取 ±
LID_UP_REST = math.radians(46.0)
LID_LO_REST = math.radians(-34.0)
IRIS_LAT = 0.0031                            # 虹膜横向半径
PUPIL_LAT = 0.0025                           # 瞳孔横向半径

# 喙：上喙 / 下喙 / 喉囊（x, 相对头心 dz, 半宽, 上半高, 下半高）
BEAK_UP = [
    (0.0090, 0.0000, 0.0066, 0.0060, 0.0012),
    (0.0215, -0.0026, 0.0063, 0.0046, 0.0011),
    (0.0370, -0.0060, 0.0056, 0.0036, 0.0010),
    (0.0525, -0.0094, 0.0046, 0.0027, 0.0009),
    (0.0640, -0.0118, 0.0036, 0.0020, 0.0008),
    (0.0695, -0.0130, 0.0026, 0.0014, 0.0007),
]
BEAK_LO = [
    (0.0090, -0.0036, 0.0060, 0.0009, 0.0022),
    (0.0230, -0.0061, 0.0056, 0.0008, 0.0020),
    (0.0380, -0.0089, 0.0049, 0.0008, 0.0017),
    (0.0520, -0.0117, 0.0039, 0.0007, 0.0013),
    (0.0630, -0.0139, 0.0028, 0.0006, 0.0009),
]
POUCH = [  # x, 顶 dz, 下垂深度, 半宽
    (0.0040, -0.0053, 0.0115, 0.0058),
    (0.0120, -0.0058, 0.0150, 0.0066),
    (0.0240, -0.0075, 0.0128, 0.0063),
    (0.0360, -0.0097, 0.0090, 0.0053),
    (0.0480, -0.0117, 0.0052, 0.0041),
    (0.0580, -0.0133, 0.0026, 0.0030),
]
JAW_PIVOT = V((0.0095, 0.0, HZ - 0.0033))
BEAK_UP_PIVOT = V((0.0095, 0.0, HZ + 0.0005))

# 圣诞帽（向后 -X 垂坠，与 PCB 帽子方向一致）；脊线 z 相对头心
HAT_AXIS = V((-0.7071, 0.0, 0.7071))
HAT_BRIM_C = HEAD_C + HAT_AXIS * 0.0090
HAT_BRIM_R = 0.01126
HAT_SPINE = [(-0.0074, HZ + 0.0064), (-0.0109, HZ + 0.0099), (-0.0160, HZ + 0.0127), (-0.0225, HZ + 0.0137),
             (-0.0290, HZ + 0.0117), (-0.0348, HZ + 0.0074), (-0.0390, HZ + 0.0027), (-0.0415, HZ - 0.0024)]
HAT_RADII = [0.0104, 0.0100, 0.0089, 0.0074, 0.0058, 0.0044, 0.0034, 0.0028]
POM_C = V((-0.0428, 0.0, HZ - 0.0062))
POM_R = 0.0056

# 翅膀 / 尾羽
WING_SHOULDER = V((0.0020, 0.0200, 0.0795))
TAIL_BASE = V((-0.0560, 0.0, 0.0765))

# 腿脚
HIP = V((-0.0040, 0.0115, 0.0580))
PEDAL_R_C = BB + V((math.cos(CRANK_ANG_R), 0, math.sin(CRANK_ANG_R))) * CRANK_LEN + V((0, -PEDAL_Y, 0))
PEDAL_L_C = BB - V((math.cos(CRANK_ANG_R), 0, math.sin(CRANK_ANG_R))) * CRANK_LEN + V((0, PEDAL_Y, 0))
PEDAL_H = 0.0012
ANKLE_R = V((PEDAL_R_C.x - 0.0046, -PEDAL_Y, PEDAL_R_C.z + PEDAL_H + 0.0044))
ANKLE_L = V((PEDAL_L_C.x - 0.0046, PEDAL_Y, PEDAL_L_C.z + PEDAL_H + 0.0044))
KNEE_R = V((0.0050, -0.0150, 0.0425))
KNEE_L = V((-0.0090, 0.0150, 0.0470))


# ============================================================================= 基础数学
def _smoothstep(a, b, x):
    if a == b:
        return 0.0 if x < a else 1.0
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def _catmull(pts, per=5):
    pts = [V(p) for p in pts]
    if len(pts) < 3:
        return pts
    P = [pts[0] + (pts[0] - pts[1])] + pts + [pts[-1] + (pts[-1] - pts[-2])]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for j in range(per):
            t = j / per
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(pts[-1])
    return out


def _catmull_r(pts, radii, per=5):
    P = _catmull(pts, per)
    m = len(pts)
    out = []
    for i in range(len(P)):
        f = i / per
        i0 = min(int(f), m - 2)
        t = f - i0
        a, b = radii[i0], radii[i0 + 1]
        if isinstance(a, (int, float)):
            a = (a, a, a)
        if isinstance(b, (int, float)):
            b = (b, b, b)
        if len(a) == 2:
            a = (a[0], a[1], a[1])
        if len(b) == 2:
            b = (b[0], b[1], b[1])
        out.append(tuple(a[k] + (b[k] - a[k]) * t for k in range(3)))
    return P, out


def _polyline_param(P, co):
    """返回 co 在折线 P 上最近点的归一化弧长参数 [0,1]。"""
    best, bt, acc, total = 1e18, 0.0, 0.0, 0.0
    for i in range(len(P) - 1):
        total += (P[i + 1] - P[i]).length
    for i in range(len(P) - 1):
        a, b = P[i], P[i + 1]
        ab = b - a
        L2 = ab.length_squared
        t = max(0.0, min(1.0, (co - a).dot(ab) / L2)) if L2 > 0 else 0.0
        d = (co - (a + ab * t)).length_squared
        if d < best:
            best, bt = d, acc + t * ab.length
        acc += ab.length
    return bt / total if total > 0 else 0.0


def _ellipsoid_radius(center, radii, direction):
    d = V(direction).normalized()
    return 1.0 / math.sqrt((d.x / radii.x) ** 2 + (d.y / radii.y) ** 2 + (d.z / radii.z) ** 2)


# ============================================================================= 网格构建器
class _MB:
    """bmesh 构建器：几何 + 顶点组权重（deform layer）一次成型。"""

    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.dl = self.bm.verts.layers.deform.verify()
        self.groups = []

    def gi(self, bone):
        try:
            return self.groups.index(bone)
        except ValueError:
            self.groups.append(bone)
            return len(self.groups) - 1

    def w(self, verts, weights):
        if callable(weights):
            for v in verts:
                for b, val in weights(v.co).items():
                    if val > 1e-4:
                        v[self.dl][self.gi(b)] = val
        else:
            for v in verts:
                for b, val in weights.items():
                    if val > 1e-4:
                        v[self.dl][self.gi(b)] = val
        return verts

    def finish(self, coll, mats, rig, subsurf=0):
        bm = self.bm
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for m in mats:
            me.materials.append(m)
        for p in me.polygons:
            p.use_smooth = True
        obj = bpy.data.objects.new(self.name, me)
        coll.objects.link(obj)
        for g in self.groups:
            obj.vertex_groups.new(name=g)
        _attach_rig(obj, rig, subsurf)
        return obj


def _attach_rig(obj, rig, subsurf=0):
    for m in list(obj.modifiers):
        obj.modifiers.remove(m)
    obj.parent = rig            # 物体级父级：整体移动 / 旋转 / 缩放 rig 对象时网格跟随
    obj.matrix_parent_inverse = Matrix.Identity(4)
    mod = obj.modifiers.new("Armature", 'ARMATURE')
    mod.object = rig
    mod.use_vertex_groups = True
    if subsurf > 0:
        s = obj.modifiers.new("Subsurf", 'SUBSURF')
        s.levels = subsurf
        s.render_levels = subsurf
    return obj


def _ring(c, u, v, ru, rp, rn, n, e=2.0):
    pts = []
    for k in range(n):
        a = 2.0 * math.pi * k / n
        cs, sn = math.cos(a), math.sin(a)
        if e != 2.0:
            cs = math.copysign(abs(cs) ** (2.0 / e), cs)
            sn = math.copysign(abs(sn) ** (2.0 / e), sn)
        rv = rp if sn >= 0 else rn
        pts.append(c + u * (ru * cs) + v * (rv * sn))
    return pts


def _loft(mb, rings, cap0=None, cap1=None, mat=0, loop=False):
    bm = mb.bm
    vr = [[bm.verts.new(p) for p in ring] for ring in rings]
    n = len(rings[0])

    def stitch(a, b):
        for k in range(n):
            k2 = (k + 1) % n
            f = bm.faces.new((a[k], a[k2], b[k2], b[k]))
            f.material_index = mat
            f.smooth = True

    for i in range(len(vr) - 1):
        stitch(vr[i], vr[i + 1])
    if loop:
        stitch(vr[-1], vr[0])
    verts = [v for r in vr for v in r]
    if cap0 is not None:
        p = bm.verts.new(cap0)
        verts.append(p)
        for k in range(n):
            f = bm.faces.new((p, vr[0][(k + 1) % n], vr[0][k]))
            f.material_index = mat
            f.smooth = True
    if cap1 is not None:
        p = bm.verts.new(cap1)
        verts.append(p)
        for k in range(n):
            f = bm.faces.new((vr[-1][k], vr[-1][(k + 1) % n], p))
            f.material_index = mat
            f.smooth = True
    return verts


def _blob(mb, pts, radii, n=20, side=None, cap0=0.6, cap1=0.6, mat=0, e=2.0, cap0_dir=None, cap1_dir=None):
    """沿脊线放样的圆润体（超椭圆截面 + 圆头封口）。radii: 标量 / (ru, rv) / (ru, rvp, rvn)。"""
    pts = [V(p) for p in pts]
    m = len(pts)
    tans = []
    for i in range(m):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == m - 1:
            t = pts[-1] - pts[-2]
        else:
            t = (pts[i + 1] - pts[i]).normalized() + (pts[i] - pts[i - 1]).normalized()
        tans.append(t.normalized())
    frames = []
    u = None
    for i in range(m):
        t = tans[i]
        if u is None:
            u = (V(side) - t * V(side).dot(t)) if side is not None else t.orthogonal()
        else:
            u = u - t * u.dot(t)
        u = u.normalized()
        frames.append((u, t.cross(u).normalized()))
    rad = []
    for r in radii:
        if isinstance(r, (int, float)):
            rad.append((float(r), float(r), float(r)))
        elif len(r) == 2:
            rad.append((r[0], r[1], r[1]))
        else:
            rad.append(tuple(r))
    rings = []
    pole0 = pole1 = None
    if cap0 is not None:
        u0, v0 = frames[0]
        ru, rp, rn = rad[0]
        d = V(cap0_dir).normalized() if cap0_dir is not None else -tans[0]
        L = cap0 * 0.5 * (ru + 0.5 * (rp + rn))
        for th in (80.0, 60.0, 35.0):
            a = math.radians(th)
            k = math.cos(a)
            rings.append(_ring(pts[0] + d * (L * math.sin(a)), u0, v0, ru * k, rp * k, rn * k, n, e))
        pole0 = pts[0] + d * L
    for i in range(m):
        u, v = frames[i]
        ru, rp, rn = rad[i]
        rings.append(_ring(pts[i], u, v, ru, rp, rn, n, e))
    if cap1 is not None:
        u1, v1 = frames[-1]
        ru, rp, rn = rad[-1]
        d = V(cap1_dir).normalized() if cap1_dir is not None else tans[-1]
        L = cap1 * 0.5 * (ru + 0.5 * (rp + rn))
        for th in (35.0, 60.0, 80.0):
            a = math.radians(th)
            k = math.cos(a)
            rings.append(_ring(pts[-1] + d * (L * math.sin(a)), u1, v1, ru * k, rp * k, rn * k, n, e))
        pole1 = pts[-1] + d * L
    return _loft(mb, rings, pole0, pole1, mat)


def _tube(mb, a, b, r, n=12, mat=0, cap0=0.6, cap1=0.6):
    return _blob(mb, [a, b], [r, r], n=n, cap0=cap0, cap1=cap1, mat=mat)


def _lathe(mb, prof, origin, axis, n=24, mat=0, loop=False, u_hint=None):
    a = V(axis).normalized()
    u = (V(u_hint) - a * V(u_hint).dot(a)).normalized() if u_hint is not None else a.orthogonal().normalized()
    v = a.cross(u)
    bm = mb.bm
    rings, poles = [], {}
    for idx, (r, h) in enumerate(prof):
        c = V(origin) + a * h
        if r < 1e-9:
            poles[idx] = bm.verts.new(c)
            rings.append(None)
        else:
            rings.append([bm.verts.new(c + u * (r * math.cos(2 * math.pi * k / n)) + v * (r * math.sin(2 * math.pi * k / n)))
                          for k in range(n)])
    pairs = [(i, i + 1) for i in range(len(prof) - 1)]
    if loop:
        pairs.append((len(prof) - 1, 0))
    for i, j in pairs:
        A, B = rings[i], rings[j]
        if A is None and B is None:
            continue
        for k in range(n):
            k2 = (k + 1) % n
            if A is None:
                f = bm.faces.new((poles[i], B[k2], B[k]))
            elif B is None:
                f = bm.faces.new((A[k], A[k2], poles[j]))
            else:
                f = bm.faces.new((A[k], A[k2], B[k2], B[k]))
            f.material_index = mat
            f.smooth = True
    return [x for ring in rings if ring for x in ring] + list(poles.values())


def _torus(mb, c, axis, R, r, nmaj=64, nmin=14, mat=0, u_hint=None):
    prof = [(R + r * math.cos(2 * math.pi * j / nmin), r * math.sin(2 * math.pi * j / nmin)) for j in range(nmin)]
    return _lathe(mb, prof, c, axis, n=nmaj, mat=mat, loop=True, u_hint=u_hint)


def _sphere(mb, c, r, n=20, m=12, mat=0, axis=V((0, 0, 1))):
    prof = [(r * math.sin(math.pi * j / m), -r * math.cos(math.pi * j / m)) for j in range(m + 1)]
    prof[0] = (0.0, -r)
    prof[-1] = (0.0, r)
    return _lathe(mb, prof, c, axis, n=n, mat=mat)


def _ellipsoid(mb, c, rx, ry, rz, n=20, m=12, mat=0):
    prof = [(math.sin(math.pi * j / m), -math.cos(math.pi * j / m)) for j in range(m + 1)]
    prof[0] = (0.0, -1.0)
    prof[-1] = (0.0, 1.0)
    vs = _lathe(mb, prof, V((0, 0, 0)), V((0, 0, 1)), n=n, mat=mat)
    c = V(c)
    for v in vs:
        v.co = V((c.x + v.co.x * rx, c.y + v.co.y * ry, c.z + v.co.z * rz))
    return vs


def _feather(mb, base, tip, side, width, thick, mat=0, n=14, curl=0.0, pointed=False):
    base, tip = V(base), V(tip)
    axis = tip - base
    L = axis.length
    t = axis.normalized()
    u = (V(side) - t * V(side).dot(t)).normalized()
    v = t.cross(u)
    if pointed:
        prof = [(0.00, 0.35, 0.55), (0.14, 0.70, 0.85), (0.40, 1.00, 1.00), (0.66, 0.92, 0.90),
                (0.86, 0.62, 0.70), (0.96, 0.30, 0.45)]
    else:
        prof = [(0.00, 0.30, 0.50), (0.14, 0.62, 0.80), (0.38, 0.95, 1.00), (0.64, 1.00, 0.92),
                (0.84, 0.80, 0.74), (0.95, 0.50, 0.50)]
    pts = [base + t * (L * s) + v * (curl * L * s * s) for s, _w, _th in prof]
    radii = [(thick * 0.5 * th, width * 0.5 * w, width * 0.5 * w) for _s, w, th in prof]
    return _blob(mb, pts, radii, n=n, side=u, cap0=0.5, cap1=0.9, mat=mat)


def _sweep(mb, path, ru, rv, side, n=6, mat=0, loop=True):
    P = [V(p) for p in path]
    m = len(P)
    rings = []
    for i in range(m):
        if loop:
            t = (P[(i + 1) % m] - P[i - 1]).normalized()
        else:
            t = (P[min(i + 1, m - 1)] - P[max(i - 1, 0)]).normalized()
        u = (V(side) - t * V(side).dot(t)).normalized()
        v = t.cross(u)
        rings.append(_ring(P[i], u, v, ru, rv, rv, n))
    return _loft(mb, rings, None, None, mat=mat, loop=loop)


def _xform(verts, M):
    for v in verts:
        v.co = M @ v.co
    return verts


# ============================================================================= 材质
def _set(bsdf, names, val):
    for nm in names:
        if nm in bsdf.inputs:
            bsdf.inputs[nm].default_value = val
            return True
    return False


def _new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    return m, nt, nt.nodes["Principled BSDF"]


def _mat_basic(name, base, rough=0.5, metallic=0.0, sss=0.0, sss_scale=0.004, sss_radius=(1.0, 0.55, 0.35),
               sheen=0.0, sheen_rough=0.5, sheen_tint=(1, 1, 1, 1), coat=0.0, coat_rough=0.05,
               emission=None, emission_strength=0.0, spec=0.5):
    m, nt, b = _new_mat(name)
    _set(b, ("Base Color",), tuple(base) + (1.0,))
    _set(b, ("Roughness",), rough)
    _set(b, ("Metallic",), metallic)
    _set(b, ("Specular IOR Level", "Specular"), spec)
    if sss > 0:
        _set(b, ("Subsurface Weight", "Subsurface"), sss)
        _set(b, ("Subsurface Radius",), sss_radius)
        _set(b, ("Subsurface Scale",), sss_scale)
    if sheen > 0:
        _set(b, ("Sheen Weight", "Sheen"), sheen)
        _set(b, ("Sheen Roughness",), sheen_rough)
        _set(b, ("Sheen Tint",), sheen_tint)
    if coat > 0:
        _set(b, ("Coat Weight", "Clearcoat"), coat)
        _set(b, ("Coat Roughness", "Clearcoat Roughness"), coat_rough)
    if emission is not None:
        _set(b, ("Emission Color", "Emission"), tuple(emission) + (1.0,))
        _set(b, ("Emission Strength",), emission_strength)
    return m


def _mat_feather(name, base, dims, cell=0.0030, stretch=(0.72, 1.0, 1.0), bump=0.30, rough=0.72, sss=0.35,
                 sheen=0.45, tip=None, tip_axis=0, tip_pos=(0.0, 0.35)):
    """奶油象牙白哑光羽毛：SSS + 微绒毛 Sheen + 程序化羽毛法线凹凸（Voronoi 鳞片 + 细噪点）。"""
    m, nt, b = _new_mat(name)
    N, L = nt.nodes, nt.links
    _set(b, ("Base Color",), tuple(base) + (1.0,))
    _set(b, ("Roughness",), rough)
    _set(b, ("Subsurface Weight", "Subsurface"), sss)
    _set(b, ("Subsurface Radius",), (1.0, 0.62, 0.42))
    _set(b, ("Subsurface Scale",), 0.0035)
    _set(b, ("Sheen Weight", "Sheen"), sheen)
    _set(b, ("Sheen Roughness",), 0.42)
    _set(b, ("Sheen Tint",), (1.0, 0.97, 0.92, 1.0))
    _set(b, ("Specular IOR Level", "Specular"), 0.35)
    tc = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = tuple(dims[i] / cell * stretch[i] for i in range(3))
    vor = N.new("ShaderNodeTexVoronoi")
    vor.feature = 'F1'
    vor.inputs["Scale"].default_value = 1.0
    vor.inputs["Randomness"].default_value = 0.9
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.04
    ramp.color_ramp.elements[0].color = (1, 1, 1, 1)
    ramp.color_ramp.elements[1].position = 0.62
    ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
    b1 = N.new("ShaderNodeBump")
    b1.inputs["Strength"].default_value = bump
    b1.inputs["Distance"].default_value = 0.0007
    mp2 = N.new("ShaderNodeMapping")
    mp2.inputs["Scale"].default_value = tuple(dims[i] / 0.0007 for i in range(3))
    noi = N.new("ShaderNodeTexNoise")
    noi.inputs["Scale"].default_value = 1.0
    noi.inputs["Detail"].default_value = 3.0
    b2 = N.new("ShaderNodeBump")
    b2.inputs["Strength"].default_value = 0.10
    b2.inputs["Distance"].default_value = 0.0003
    L.new(tc.outputs["Generated"], mp.inputs["Vector"])
    L.new(mp.outputs["Vector"], vor.inputs["Vector"])
    L.new(vor.outputs["Distance"], ramp.inputs["Fac"])
    L.new(ramp.outputs["Color"], b1.inputs["Height"])
    L.new(tc.outputs["Generated"], mp2.inputs["Vector"])
    L.new(mp2.outputs["Vector"], noi.inputs["Vector"])
    L.new(noi.outputs["Fac"], b2.inputs["Height"])
    L.new(b1.outputs["Normal"], b2.inputs["Normal"])
    L.new(b2.outputs["Normal"], b.inputs["Normal"])
    if tip is not None:
        sep = N.new("ShaderNodeSeparateXYZ")
        cr = N.new("ShaderNodeValToRGB")
        cr.color_ramp.elements[0].position = tip_pos[0]
        cr.color_ramp.elements[0].color = tuple(tip) + (1.0,)
        cr.color_ramp.elements[1].position = tip_pos[1]
        cr.color_ramp.elements[1].color = tuple(base) + (1.0,)
        L.new(tc.outputs["Generated"], sep.inputs["Vector"])
        L.new(sep.outputs[tip_axis], cr.inputs["Fac"])
        L.new(cr.outputs["Color"], b.inputs["Base Color"])
    return m


def _mat_gradient(name, c0, c1, axis=0, pos=(0.0, 1.0), **kw):
    m, nt, b = _new_mat(name)
    N, L = nt.nodes, nt.links
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ")
    cr = N.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = pos[0]
    cr.color_ramp.elements[0].color = tuple(c0) + (1.0,)
    cr.color_ramp.elements[1].position = pos[1]
    cr.color_ramp.elements[1].color = tuple(c1) + (1.0,)
    L.new(tc.outputs["Generated"], sep.inputs["Vector"])
    L.new(sep.outputs[axis], cr.inputs["Fac"])
    L.new(cr.outputs["Color"], b.inputs["Base Color"])
    for k, v in kw.items():
        if k == "rough":
            _set(b, ("Roughness",), v)
        elif k == "sss":
            _set(b, ("Subsurface Weight", "Subsurface"), v)
            _set(b, ("Subsurface Radius",), (1.0, 0.45, 0.2))
            _set(b, ("Subsurface Scale",), 0.003)
        elif k == "coat":
            _set(b, ("Coat Weight", "Clearcoat"), v)
            _set(b, ("Coat Roughness", "Clearcoat Roughness"), 0.08)
        elif k == "sheen":
            _set(b, ("Sheen Weight", "Sheen"), v)
    return m


def _make_materials():
    M = {}
    M["feather"] = _mat_feather("Pelican_Feather", (0.93, 0.90, 0.82), (0.084, 0.045, 0.069), cell=0.0036,
                                stretch=(0.62, 1.0, 1.0), bump=0.55)
    M["wing"] = _mat_feather("Pelican_WingFeather", (0.92, 0.89, 0.81), (0.084, 0.055, 0.024), cell=0.0024,
                             stretch=(0.55, 1.0, 1.0), bump=0.40, tip=(0.62, 0.60, 0.58), tip_axis=0,
                             tip_pos=(0.02, 0.40))
    M["beak_up"] = _mat_gradient("Pelican_BeakUpper", (0.90, 0.33, 0.012), (0.78, 0.12, 0.008), axis=0,
                                 pos=(0.30, 1.0), rough=0.34, sss=0.10, coat=0.18)
    M["beak_lo"] = _mat_gradient("Pelican_BeakLower", (0.92, 0.40, 0.02), (0.84, 0.20, 0.012), axis=0,
                                 pos=(0.30, 1.0), rough=0.38, sss=0.12, coat=0.14)
    M["pouch"] = _mat_basic("Pelican_Pouch", (0.95, 0.45, 0.15), rough=0.44, sss=0.50, sss_scale=0.005,
                            sss_radius=(1.0, 0.42, 0.18), sheen=0.12, coat=0.12)
    M["eye"] = _mat_basic("Pelican_EyeWhite", (0.96, 0.97, 0.98), rough=0.07, sss=0.25, sss_scale=0.002,
                          sss_radius=(1.0, 0.8, 0.8), coat=1.0, coat_rough=0.02)
    M["iris"] = _mat_basic("Pelican_Iris", (0.13, 0.052, 0.014), rough=0.18, coat=1.0, coat_rough=0.03)
    M["pupil"] = _mat_basic("Pelican_Pupil", (0.008, 0.008, 0.010), rough=0.05, coat=1.0, coat_rough=0.02)
    M["hl"] = _mat_basic("Pelican_EyeHighlight", (1, 1, 1), rough=0.2, emission=(1.0, 1.0, 1.0), emission_strength=3.5)
    M["lid"] = _mat_feather("Pelican_Eyelid", (0.86, 0.83, 0.75), (0.03, 0.03, 0.03), cell=0.0016, bump=0.10,
                            sss=0.30, sheen=0.35)
    M["rim"] = _mat_basic("Pelican_EyeRim", (0.17, 0.14, 0.13), rough=0.55)
    M["brow"] = _mat_basic("Pelican_Brow", (0.10, 0.095, 0.10), rough=0.6, sheen=0.4)
    M["hat"] = _mat_basic("Hat_RedVelvet", (0.46, 0.010, 0.020), rough=0.80, sheen=0.65, sheen_rough=0.40,
                          sheen_tint=(0.95, 0.16, 0.16, 1.0), spec=0.25)
    M["fur"] = _mat_basic("Hat_WhiteFur", (0.96, 0.96, 0.97), rough=0.92, sss=0.35, sss_scale=0.003,
                          sss_radius=(1.0, 0.9, 0.9), sheen=1.0, sheen_rough=0.6, spec=0.2)
    M["chrome"] = _mat_basic("Bike_Chrome", (0.93, 0.94, 0.96), rough=0.07, metallic=1.0)
    M["rubber"] = _mat_basic("Bike_Rubber", (0.022, 0.022, 0.024), rough=0.62, spec=0.4)
    M["leather"] = _mat_basic("Bike_SaddleLeather", (0.32, 0.15, 0.06), rough=0.42, coat=0.25, coat_rough=0.25)
    M["bell"] = _mat_basic("Bike_BellChrome", (1.0, 0.93, 0.82), rough=0.06, metallic=1.0)
    M["lens"] = _mat_basic("Bike_LampLens", (1.0, 0.95, 0.82), rough=0.05, coat=1.0, emission=(1.0, 0.90, 0.66),
                           emission_strength=1.4)
    M["leg"] = _mat_basic("Pelican_LegOrange", (0.92, 0.36, 0.03), rough=0.42, sss=0.2, sss_scale=0.002,
                          sss_radius=(1.0, 0.45, 0.2), coat=0.15)
    return M


# ============================================================================= 骨骼
def _eye_frame(sy):
    c = HEAD_C + V((EYE_OFF.x, sy * EYE_OFF.y, EYE_OFF.z))
    g = V((0.72, sy * 0.68, 0.06)).normalized()
    u = (V((0, 0, 1)) - g * g.z).normalized()
    s = g.cross(u).normalized()
    return c, g, u, s


def _brow_center(sy):
    c, g, u, s = _eye_frame(sy)
    p = c + u * (EYE_R + 0.0022) + g * 0.0012
    d = (p - HEAD_C).normalized()
    return HEAD_C + d * (_ellipsoid_radius(HEAD_C, HEAD_R, d) + 0.0006), d


def _build_rig(coll):
    arm = bpy.data.armatures.new(RIG_NAME)
    rig = bpy.data.objects.new(RIG_NAME, arm)
    coll.objects.link(rig)
    try:
        for o in list(bpy.context.selected_objects):
            o.select_set(False)
        rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode='EDIT')
    except Exception:
        bpy.ops.object.mode_set(mode='EDIT', object=rig.name)
    ebs = arm.edit_bones

    def add(name, head, parent=None, length=0.012, deform=True, y_dir=None, z_dir=None):
        eb = ebs.new(name)
        eb.head = V(head)
        eb.tail = V(head) + (V(y_dir).normalized() if y_dir is not None else V((0, 1, 0))) * length
        eb.roll = 0.0
        if z_dir is not None:
            eb.align_roll(V(z_dir))
        if parent:
            eb.parent = ebs[parent]
            eb.use_connect = False
        eb.use_deform = deform
        eb.inherit_scale = 'AVERAGE'
        return eb

    add("Root", (0, 0, 0), None, 0.030, deform=False)
    add("Wheel_Rear", (REAR_X, 0, AXLE_Z), "Root")
    add("BikeFrame", (REAR_X, 0, AXLE_Z), "Root")
    add("Wheel_Front", (FRONT_X, 0, AXLE_Z), "BikeFrame")
    add("Crank", BB, "BikeFrame")
    add("Pedal_L", PEDAL_L_C, "Crank", 0.008)
    add("Pedal_R", PEDAL_R_C, "Crank", 0.008)
    add("PelicanBody", BODY_C, "BikeFrame", 0.016)
    add("Neck", NECK_PTS[1], "PelicanBody")
    add("Head", (0.0000, 0, HZ - 0.0080), "Neck")
    add("Jaw", JAW_PIVOT, "Head")
    add("BeakUpper", BEAK_UP_PIVOT, "Head")
    add("EyeLids", (0.0, 0, HEAD_C.z - 0.003), "Head", 0.008, deform=False)
    add("Pupils", (0.0, 0, HEAD_C.z - 0.003), "Head", 0.008, deform=False)
    for sfx, sy in (("L", 1.0), ("R", -1.0)):
        c, g, u, s = _eye_frame(sy)
        add("EyelidUpper_" + sfx, c, "EyeLids", 0.007, y_dir=g, z_dir=u)
        add("EyelidLower_" + sfx, c, "EyeLids", 0.007, y_dir=g, z_dir=u)
        add("PupilGaze_" + sfx, c, "Pupils", 0.007, y_dir=g, z_dir=u)
        add("Pupil_" + sfx, c + g * EYE_R, "PupilGaze_" + sfx, 0.005, y_dir=g, z_dir=u)
        bc, _d = _brow_center(sy)
        add("Brow_" + sfx, bc, "EyeLids", 0.006)
    add("HatBase", HAT_BRIM_C, "Head")
    add("HatMid", V((HAT_SPINE[3][0], 0, HAT_SPINE[3][1])), "HatBase")
    add("HatPom", V((HAT_SPINE[7][0], 0, HAT_SPINE[7][1])), "HatMid")
    add("Wing_L", V((WING_SHOULDER.x, WING_SHOULDER.y, WING_SHOULDER.z)), "PelicanBody")
    add("Wing_R", V((WING_SHOULDER.x, -WING_SHOULDER.y, WING_SHOULDER.z)), "PelicanBody")
    add("Foot_L", ANKLE_L, "PelicanBody", 0.008)
    add("Foot_R", ANKLE_R, "PelicanBody", 0.008)
    bpy.ops.object.mode_set(mode='OBJECT')
    for pb in rig.pose.bones:
        pb.rotation_mode = 'XYZ'
    for b in arm.bones:
        b.inherit_scale = 'AVERAGE'
    arm.display_type = 'STICK'
    rig.show_in_front = True
    return rig


# ============================================================================= 自行车
def _build_bike_frame(mb):
    R_MAIN, R_STAY, R_FORK, R_HEAD, R_STEM, R_BAR = 0.0016, 0.0011, 0.0013, 0.0023, 0.0017, 0.0013
    bb = BB
    tt_end = HT_BOT + (HT_TOP - HT_BOT) * 0.82
    dt_end = HT_BOT + (HT_TOP - HT_BOT) * 0.14
    _tube(mb, bb, SC, R_MAIN)
    _tube(mb, SC, tt_end, R_MAIN)
    _tube(mb, bb, dt_end, R_MAIN)
    _sphere(mb, SC, R_MAIN * 1.28, n=14, m=8)
    _sphere(mb, bb, R_MAIN * 1.55, n=14, m=8)
    _tube(mb, HT_BOT - STEER_DIR * 0.0008, HT_TOP + STEER_DIR * 0.0008, R_HEAD, n=16, cap0=0.18, cap1=0.18)
    _tube(mb, SC, SEAT_TOP, R_STEM * 0.85)
    for sy in (-1.0, 1.0):
        ax_r = V((REAR_X, sy * DROPOUT_Y, AXLE_Z))
        ax_f = V((FRONT_X, sy * DROPOUT_Y, AXLE_Z))
        _tube(mb, V((bb.x, sy * 0.0035, bb.z)), ax_r, R_STAY, n=10)
        _tube(mb, V((SC.x, sy * 0.0030, SC.z)), ax_r, R_STAY, n=10)
        _sphere(mb, ax_r, 0.0020, n=12, m=8)
        pts = _catmull([V((CROWN.x, sy * DROPOUT_Y, CROWN.z)), V((0.0310, sy * DROPOUT_Y, 0.0400)), ax_f], per=5)
        radii = [R_FORK + (0.0009 - R_FORK) * (i / (len(pts) - 1)) for i in range(len(pts))]
        _blob(mb, pts, radii, n=10, cap0=0.6, cap1=0.6)
        _sphere(mb, ax_f, 0.0020, n=12, m=8)
    _tube(mb, V((CROWN.x, -DROPOUT_Y, CROWN.z)), V((CROWN.x, DROPOUT_Y, CROWN.z)), R_FORK * 1.2, n=10)
    stem = _catmull([HT_TOP, V((0.0208, 0, 0.0695)), V((0.0186, 0, 0.0722)), BAR_C], per=5)
    _blob(mb, stem, [R_STEM] * len(stem), n=12, cap0=0.5, cap1=0.5)
    half = BAR_HALF
    full = [V((p.x, -p.y, p.z)) for p in reversed(half)] + half[1:]
    bar = _catmull(full, per=5)
    _blob(mb, bar, [R_BAR] * len(bar), n=10, cap0=0.6, cap1=0.6)
    mb.w(list(mb.bm.verts), {"BikeFrame": 1.0})


def _build_bike_dress(mb):
    # 把套（黑橡胶）
    for sy in (-1.0, 1.0):
        a = V((BAR_HALF[3].x, sy * BAR_HALF[3].y, BAR_HALF[3].z))
        b = V((BAR_HALF[4].x - 0.0012, sy * (BAR_HALF[4].y + 0.0009), BAR_HALF[4].z))
        _tube(mb, a, b, 0.0021, n=14, mat=0, cap0=0.35, cap1=0.35)
        _sphere(mb, b, 0.0024, n=12, m=8, mat=0)
    # 复古迷你车座（棕色皮革）
    secs = [(0.0000, 0.0540, 0.0018, 0.0012), (-0.0040, 0.0543, 0.0030, 0.0016),
            (-0.0120, 0.0546, 0.0052, 0.0019), (-0.0200, 0.0548, 0.0068, 0.0020),
            (-0.0255, 0.0548, 0.0060, 0.0018)]
    pts = [V((x, 0, z)) for x, z, _w, _h in secs]
    radii = [(w, h, h) for _x, _z, w, h in secs]
    P, R = _catmull_r(pts, radii, per=4)
    _blob(mb, P, R, n=16, side=V((0, 1, 0)), cap0=0.9, cap1=0.9, mat=1, e=2.6)
    _tube(mb, V((SEAT_TOP.x, 0, SEAT_TOP.z - 0.0004)), V((SEAT_TOP.x - 0.0004, 0, 0.0536)), 0.0020, n=12, mat=2)
    # 复古迷你前灯罩（呼应 PCB 上的 D1）
    lamp_o = V((0.0238, 0.0, 0.0684))
    shell = [(0.0, 0.0), (0.0018, 0.0004), (0.0030, 0.0016), (0.0037, 0.0034), (0.0040, 0.0056), (0.0041, 0.0074),
             (0.0037, 0.0076)]
    _lathe(mb, shell, lamp_o, V((1, 0, 0)), n=20, mat=2)
    lens = [(0.0037, 0.0075), (0.0030, 0.0082), (0.0016, 0.0086), (0.0, 0.0087)]
    _lathe(mb, lens, lamp_o, V((1, 0, 0)), n=20, mat=3)
    _tube(mb, HT_TOP + STEER_DIR * 0.0006, lamp_o + V((0.0004, 0, -0.0012)), 0.0011, n=10, mat=2)
    # 亮晶晶的小镀铬车铃
    bell_o = V((0.0170, -0.0102, 0.0748))
    bell = [(0.0, 0.0), (0.0033, 0.0), (0.0033, 0.0010), (0.0031, 0.0022), (0.0024, 0.0031), (0.0013, 0.0037), (0.0, 0.0039)]
    _lathe(mb, bell, bell_o, V((0, 0, 1)), n=20, mat=4)
    _sphere(mb, bell_o + V((0, 0, 0.0041)), 0.0007, n=10, m=6, mat=2)
    _tube(mb, bell_o + V((0, 0, 0.0002)), V((0.0170, -0.0102, 0.0740)), 0.0012, n=10, mat=2)
    # 链条
    c1, r1 = V((BB.x, 0, BB.z)), RING_R
    c2, r2 = V((REAR_X, 0, AXLE_Z)), COG_R
    d = (c2 - c1)
    dist = d.length
    e = d / dist
    nrm = V((-e.z, 0, e.x))
    sb = (r1 - r2) / dist
    cb = math.sqrt(max(0.0, 1.0 - sb * sb))
    m_up = (e * sb + nrm * cb).normalized()
    m_dn = (e * sb - nrm * cb).normalized()
    path = []
    a0 = math.atan2(m_up.z, m_up.x)
    a1 = math.atan2(m_dn.z, m_dn.x)
    # 链轮前弧：从 m_dn 经 +e 到 m_up
    for i in range(0, 13):
        a = a1 + (a0 - a1) * i / 12
        if i == 0:
            a = a1
        path.append(V((c1.x + r1 * math.cos(a), CHAIN_Y, c1.z + r1 * math.sin(a))))
    # 飞轮后弧：从 m_up 经 -e 到 m_dn
    for i in range(0, 9):
        a = a0 + (a1 - a0 + 2 * math.pi) * i / 8
        path.append(V((c2.x + r2 * math.cos(a), CHAIN_Y, c2.z + r2 * math.sin(a))))
    _sweep(mb, path, 0.0006, 0.00045, V((0, 1, 0)), n=6, mat=2, loop=True)
    mb.w(list(mb.bm.verts), {"BikeFrame": 1.0})


def _build_wheel(name, cx, bone, coll, mats, rig, cog=False):
    mb = _MB(name)
    c = V((cx, 0, AXLE_Z))
    _torus(mb, c, V((0, 1, 0)), WHEEL_R - TIRE_R, TIRE_R, nmaj=72, nmin=16, mat=0, u_hint=V((1, 0, 0)))
    rim = [(0.0206, -0.0021), (0.0187, -0.0021), (0.0181, -0.0011), (0.0181, 0.0011), (0.0187, 0.0021), (0.0206, 0.0021)]
    _lathe(mb, rim, c, V((0, 1, 0)), n=72, mat=1, loop=True, u_hint=V((1, 0, 0)))
    hub = [(0.0, -0.0098), (0.0011, -0.0098), (0.0011, -0.0074), (0.0022, -0.0074), (0.0022, -0.0056), (0.0011, -0.0056),
           (0.0011, -0.0040), (0.0042, -0.0040), (0.0042, -0.0031), (0.0027, -0.0031), (0.0027, 0.0031), (0.0042, 0.0031),
           (0.0042, 0.0040), (0.0011, 0.0040), (0.0011, 0.0056), (0.0022, 0.0056), (0.0022, 0.0074), (0.0011, 0.0074),
           (0.0011, 0.0098), (0.0, 0.0098)]
    _lathe(mb, hub, c, V((0, 1, 0)), n=20, mat=1, u_hint=V((1, 0, 0)))
    for k in range(6):
        a = math.radians(90.0 + 60.0 * k)
        dirv = V((math.cos(a), 0, math.sin(a)))
        sy = 1.0 if k % 2 == 0 else -1.0
        _tube(mb, c + dirv * 0.0038 + V((0, sy * 0.0034, 0)), c + dirv * 0.0184, 0.00072, n=8, mat=1, cap0=0.3, cap1=0.3)
    if cog:
        _lathe(mb, [(0.0, -0.0006), (COG_R, -0.0006), (COG_R, 0.0006), (0.0, 0.0006)], V((cx, CHAIN_Y, AXLE_Z)),
               V((0, 1, 0)), n=20, mat=1, u_hint=V((1, 0, 0)))
    mb.w(list(mb.bm.verts), {bone: 1.0})
    return mb.finish(coll, [mats["rubber"], mats["chrome"]], rig, subsurf=0)


def _build_crank(mb):
    bb = BB
    _lathe(mb, [(0.0, -0.0118), (0.0014, -0.0118), (0.0014, 0.0118), (0.0, 0.0118)], bb, V((0, 1, 0)), n=14, mat=0)
    _lathe(mb, [(0.0, -0.0030), (0.0034, -0.0030), (0.0034, 0.0030), (0.0, 0.0030)], bb, V((0, 1, 0)), n=18, mat=0)
    ring = [(RING_R, -0.0005), (RING_R - 0.0016, -0.0005), (RING_R - 0.0016, 0.0005), (RING_R, 0.0005)]
    _lathe(mb, ring, V((bb.x, CHAIN_Y, bb.z)), V((0, 1, 0)), n=40, mat=0, loop=True, u_hint=V((1, 0, 0)))
    for k in range(5):
        a = math.radians(18.0 + 72.0 * k)
        d = V((math.cos(a), 0, math.sin(a)))
        _blob(mb, [V((bb.x, CHAIN_Y, bb.z)) + d * 0.0022, V((bb.x, CHAIN_Y, bb.z)) + d * (RING_R - 0.0010)],
              [(0.0004, 0.0009), (0.0004, 0.0007)], n=8, side=V((0, 1, 0)), cap0=0.2, cap1=0.2, mat=0)
    for sy, ang, pc in ((-1.0, CRANK_ANG_R, PEDAL_R_C), (1.0, CRANK_ANG_R + math.pi, PEDAL_L_C)):
        y = sy * 0.0108
        a = V((bb.x, y, bb.z))
        b = V((pc.x, y, pc.z))
        _blob(mb, [a, b], [(0.0013, 0.0017), (0.0011, 0.0013)], n=10, side=V((0, 1, 0)), cap0=0.6, cap1=0.6, mat=0)
        _tube(mb, b, V((pc.x, sy * (PEDAL_Y + 0.0048), pc.z)), 0.0009, n=8, mat=0)
    mb.w(list(mb.bm.verts), {"Crank": 1.0})


def _build_pedals(mb):
    for sy, pc, bone in ((-1.0, PEDAL_R_C, "Pedal_R"), (1.0, PEDAL_L_C, "Pedal_L")):
        c = V((pc.x, pc.y, pc.z))
        vs = _blob(mb, [c - V((0, 0.0042, 0)), c + V((0, 0.0042, 0))], [(0.0055, PEDAL_H), (0.0055, PEDAL_H)],
                   n=16, side=V((1, 0, 0)), cap0=0.12, cap1=0.12, mat=0, e=5.0)
        mb.w(vs, {bone: 1.0})


# ============================================================================= 鹈鹕
def _feather_clumps(me, amp=0.00055, ramp=0.00040, sp=(0.0052, 0.0030, 0.0036), seed=7, calm=None):
    """在体素融合后的身体表面烘焙“羽毛簇”位移：抖动网格 Worley 胞元 + 沿 X 的叠瓦锯齿。"""
    import numpy as np
    n = len(me.vertices)
    co = np.empty(n * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(n, 3).astype(np.float64)
    nor = np.empty(n * 3, dtype=np.float32)
    me.vertices.foreach_get("normal", nor)
    nor = nor.reshape(n, 3).astype(np.float64)
    sp = np.array(sp, dtype=np.float64)
    lo = co.min(axis=0) - sp
    dims = np.ceil((co.max(axis=0) + sp - lo) / sp).astype(int) + 1
    rng = np.random.RandomState(seed)
    jitter = rng.rand(dims[0], dims[1], dims[2], 3)
    q = (co - lo) / sp
    qi = np.floor(q).astype(int)
    f1 = np.full(n, 1e9)
    dx_best = np.zeros(n)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                ci = np.clip(qi + np.array([dx, dy, dz]), 0, dims - 1)
                s = jitter[ci[:, 0], ci[:, 1], ci[:, 2]] + ci
                d = np.linalg.norm((q - s) * sp, axis=1)
                m = d < f1
                f1[m] = d[m]
                dx_best[m] = (q[:, 0] - s[:, 0])[m]
    r0 = float(sp[1]) * 1.05
    t = np.clip(1.0 - (f1 / r0) ** 2, 0.0, 1.0)
    disp = amp * t - ramp * np.clip(dx_best, -0.6, 0.6) * t
    if calm is not None:
        for cc, rad in calm:
            d = np.linalg.norm(co - np.array(cc), axis=1)
            disp *= np.clip((d - rad) / 0.005, 0.0, 1.0)
    co += nor * disp[:, None]
    me.vertices.foreach_set("co", co.astype(np.float32).ravel())
    me.update()


def _build_body(coll, mats, rig):
    mb = _MB("Pelican_Body")
    pts = [V((x, 0.0, zc)) for (x, zc, _u, _d, _w) in BODY_SECTIONS]
    radii = [(w, up, dn) for (_x, _zc, up, dn, w) in BODY_SECTIONS]
    _blob(mb, pts, radii, n=28, side=V((0, 1, 0)), cap0=1.1, cap1=1.0, mat=0, e=2.15)
    _blob(mb, NECK_PTS, NECK_RAD, n=24, side=V((0, 1, 0)), cap0=0.5, cap1=0.5, mat=0)
    _ellipsoid(mb, HEAD_C, HEAD_R.x, HEAD_R.y, HEAD_R.z, n=28, m=18)
    _ellipsoid(mb, SNOUT_C, SNOUT_R.x, SNOUT_R.y, SNOUT_R.z, n=20, m=12)
    for sy in (-1.0, 1.0):
        _ellipsoid(mb, V((THIGH_C.x, sy * THIGH_C.y, THIGH_C.z)), THIGH_R.x, THIGH_R.y, THIGH_R.z, n=16, m=10)
    # 先挂到上下文场景做体素融合（Remesh union + Smooth），再挪进目标 Collection
    tmp = bpy.data.collections.new("_tmp_body")
    bpy.context.scene.collection.children.link(tmp)
    obj = mb.finish(tmp, [mats["feather"]], rig, subsurf=0)
    rm = obj.modifiers.new("Remesh", 'REMESH')
    rm.mode = 'VOXEL'
    rm.voxel_size = 0.0007
    rm.adaptivity = 0.0
    rm.use_smooth_shade = True
    sm = obj.modifiers.new("Smooth", 'SMOOTH')
    sm.factor = 0.5
    sm.iterations = 10
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg), preserve_all_data_layers=False, depsgraph=dg)
    obj.modifiers.clear()
    old = obj.data
    obj.data = me
    bpy.data.meshes.remove(old)
    tmp.objects.unlink(obj)
    bpy.data.collections.remove(tmp)
    coll.objects.link(obj)
    for p in me.polygons:
        p.use_smooth = True
    calm = [(tuple(_eye_frame(sy)[0]), 0.0105) for sy in (1.0, -1.0)]
    _feather_clumps(me, calm=calm)

    def wfn(co):
        z = co.z
        dxy = math.hypot(co.x - 0.0025, co.y)
        near = 1.0 - _smoothstep(0.0105, 0.0185, dxy)
        w_head = _smoothstep(0.0905, 0.0965, z)
        w_neck = _smoothstep(0.0835, 0.0900, z) * near * (1.0 - w_head)
        return {"PelicanBody": max(0.0, 1.0 - w_head - w_neck), "Neck": w_neck, "Head": w_head}

    groups = {}
    for v in me.vertices:
        for b, val in wfn(v.co).items():
            if val <= 1e-4:
                continue
            g = groups.get(b)
            if g is None:
                g = groups[b] = obj.vertex_groups.new(name=b)
            g.add([v.index], val, 'REPLACE')
    _attach_rig(obj, rig, subsurf=1)
    return obj


def _build_beak(mb):
    up_pts = [V((x, 0, HZ + dz)) for x, dz, _w, _t, _b in BEAK_UP]
    up_rad = [(w, t, b) for _x, _dz, w, t, b in BEAK_UP]
    P, R = _catmull_r(up_pts, up_rad, per=4)
    vs = _blob(mb, P, R, n=22, side=V((0, 1, 0)), cap0=0.5, cap1=1.0, mat=0, e=2.3, cap1_dir=V((0.86, 0, -0.5)))
    mb.w(vs, {"BeakUpper": 1.0})
    lo_pts = [V((x, 0, HZ + dz)) for x, dz, _w, _t, _b in BEAK_LO]
    lo_rad = [(w, t, b) for _x, _dz, w, t, b in BEAK_LO]
    P, R = _catmull_r(lo_pts, lo_rad, per=4)
    vs = _blob(mb, P, R, n=20, side=V((0, 1, 0)), cap0=0.5, cap1=1.0, mat=1, e=2.3)
    mb.w(vs, {"Jaw": 1.0})
    po_pts = [V((x, 0, HZ + dz - dp * 0.5)) for x, dz, dp, _w in POUCH]
    po_rad = [(w, dp * 0.5, dp * 0.5) for _x, _dz, dp, w in POUCH]
    P, R = _catmull_r(po_pts, po_rad, per=4)
    vs = _blob(mb, P, R, n=22, side=V((0, 1, 0)), cap0=0.5, cap1=0.8, mat=2, e=2.1)
    mb.w(vs, {"Jaw": 1.0})


def _meniscus(mb, S, g, u, lat, Rp, apex_off, mat, n=28):
    """贴合眼球的弯月透镜：外表面曲率半径 Rp（> 眼球），内表面 = 眼球面。
    绕顶点 S 缩放 f 后外表面曲率半径 = f·Rp，只要 f·Rp > 眼球半径就始终浮在眼球之上。"""
    R = EYE_R
    th = math.asin(min(0.999, lat / Rp))
    prof = [(0.0, Rp + apex_off)]
    for j in range(1, 7):
        a = th * j / 6
        prof.append((Rp * math.sin(a), Rp * math.cos(a) + apex_off))
    ph_e = math.asin(min(0.999, lat / R))
    for j in range(6, -1, -1):
        ph = ph_e * j / 6
        prof.append((R * math.sin(ph), Rp - R + R * math.cos(ph) - 0.0002))
    prof[-1] = (0.0, Rp - 0.0002)
    return _lathe(mb, prof, S - g * Rp, g, n=n, mat=mat, u_hint=u)


def _socket_ring(c, out, n=48):
    """眼球与头部表面的真实交线（眼窝轮廓）。"""
    f = (V((0, 0, 1)) - out * out.z).normalized()
    s2 = out.cross(f)
    pts = []
    for k in range(n):
        ph = 2 * math.pi * k / n
        side = f * math.cos(ph) + s2 * math.sin(ph)
        lo, hi = 0.0, math.radians(95.0)
        for _ in range(24):
            mid = 0.5 * (lo + hi)
            q = c + (out * math.cos(mid) + side * math.sin(mid)) * EYE_R - HEAD_C
            if (q.x / HEAD_R.x) ** 2 + (q.y / HEAD_R.y) ** 2 + (q.z / HEAD_R.z) ** 2 < 1.0:
                lo = mid
            else:
                hi = mid
        beta = 0.5 * (lo + hi)
        pts.append(c + (out * math.cos(beta) + side * math.sin(beta)) * (EYE_R + 0.00010))
    return pts


def _build_eyes(mb):
    for sfx, sy in (("L", 1.0), ("R", -1.0)):
        c, g, u, s = _eye_frame(sy)
        # 巩膜
        vs = _sphere(mb, c, EYE_R, n=32, m=18, mat=0, axis=g)
        mb.w(vs, {"Head": 1.0})
        # 眼窝线（深色细线，让眼睛从白色头部里跳出来）
        out = (c - HEAD_C).normalized()
        vs = _sweep(mb, _socket_ring(c, out), 0.00030, 0.00030, out, n=6, mat=5, loop=True)
        mb.w(vs, {"Head": 1.0})
        # 虹膜 + 瞳孔（可缩放）+ 高光
        S = c + g * EYE_R
        vs = _meniscus(mb, S, g, u, IRIS_LAT, EYE_R * 2.0, 0.00005, mat=1)
        mb.w(vs, {"Pupil_" + sfx: 1.0})
        vs = _meniscus(mb, S, g, u, PUPIL_LAT, EYE_R * 2.0, 0.00012, mat=2)
        mb.w(vs, {"Pupil_" + sfx: 1.0})
        hd = (g + u * 0.15 + V((-0.10, 0, 0))).normalized()
        vs = _sphere(mb, S + hd * 0.00030, 0.00085, n=12, m=8, mat=3)
        mb.w(vs, {"Pupil_" + sfx: 1.0})
        # 上眼睑 / 下眼睑（半球壳，绕眼心 s 轴转动）
        for bone, axis, ang in (("EyelidUpper_" + sfx, u, LID_UP_REST), ("EyelidLower_" + sfx, -u, LID_LO_REST)):
            prof = [(0.0, 0.0), (LID_R, 0.0)]
            for j in range(1, 13):
                a = math.radians(90.0 * j / 12)
                prof.append((LID_R * math.cos(a), LID_R * math.sin(a)))
            prof[-1] = (0.0, LID_R)
            vs = _lathe(mb, prof, c, axis, n=32, mat=4)
            M = Matrix.Translation(c) @ Matrix.Rotation(ang, 4, s) @ Matrix.Translation(-c)
            _xform(vs, M)
            mb.w(vs, {bone: 1.0})
            if bone.startswith("EyelidUpper"):
                vs = _torus(mb, c, u, LID_R * 0.995, 0.00030, nmaj=40, nmin=6, mat=5)
                _xform(vs, M)
                mb.w(vs, {bone: 1.0})
        # 眉毛
        bc, d = _brow_center(sy)
        vs = _blob(mb, [bc - s * 0.0044, bc, bc + s * 0.0044],
                   [(0.0008, 0.0011), (0.0012, 0.0016), (0.0008, 0.0011)], n=12, side=d, cap0=0.9, cap1=0.9, mat=6)
        mb.w(vs, {"Brow_" + sfx: 1.0})


def _build_hat(mb):
    a = HAT_AXIS
    rng = random.Random(20241225)
    vs = _torus(mb, HAT_BRIM_C, a, HAT_BRIM_R, 0.0026, nmaj=48, nmin=12, mat=1)
    mb.w(vs, {"HatBase": 1.0})
    # 帽檐绒毛
    f = V((0.7071, 0.0, 0.7071))
    yv = V((0, 1, 0))
    for i in range(104):
        ph = 2 * math.pi * (i + rng.uniform(-0.3, 0.3)) / 104
        ps = rng.uniform(0, 2 * math.pi)
        rad = 0.0026 * 0.80
        p = HAT_BRIM_C + (f * math.cos(ph) + yv * math.sin(ph)) * (HAT_BRIM_R + rad * math.cos(ps)) + a * (rad * math.sin(ps))
        vs = _sphere(mb, p, rng.uniform(0.0011, 0.0016), n=8, m=5, mat=1)
        mb.w(vs, {"HatBase": 1.0})
    # 帽身（向后弯垂）
    pts = [V((x, 0, z)) for x, z in HAT_SPINE]
    P, R = _catmull_r(pts, HAT_RADII, per=5)
    vs = _blob(mb, P, R, n=22, side=V((0, 1, 0)), cap0=0.3, cap1=0.7, mat=0)

    def wfn(co):
        s = _polyline_param(P, co)
        w_base = 1.0 - _smoothstep(0.20, 0.46, s)
        w_pom = _smoothstep(0.70, 1.0, s) * 0.55
        return {"HatBase": w_base, "HatMid": max(0.0, 1.0 - w_base - w_pom), "HatPom": w_pom}

    mb.w(vs, wfn)
    # 大白绒球
    vs = _sphere(mb, POM_C, POM_R, n=20, m=12, mat=1)
    mb.w(vs, {"HatPom": 1.0})
    N = 84
    for i in range(N):
        zc = 1.0 - 2.0 * (i + 0.5) / N
        rr = math.sqrt(max(0.0, 1.0 - zc * zc))
        ph = math.pi * (1.0 + 5.0 ** 0.5) * i + rng.uniform(-0.2, 0.2)
        d = V((rr * math.cos(ph), rr * math.sin(ph), zc))
        vs = _sphere(mb, POM_C + d * (POM_R * 0.93), rng.uniform(0.0012, 0.0017), n=8, m=5, mat=1)
        mb.w(vs, {"HatPom": 1.0})


def _body_halfwidth(x):
    xs = [s[0] for s in BODY_SECTIONS]
    ws = [s[4] for s in BODY_SECTIONS]
    if x <= xs[0]:
        return ws[0]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            t = (x - xs[i]) / (xs[i + 1] - xs[i])
            return ws[i] + (ws[i + 1] - ws[i]) * t
    return ws[-1]


def _build_wings(mb):
    for sy in (1.0, -1.0):
        bone = "Wing_L" if sy > 0 else "Wing_R"

        def yw(x, off, sy=sy):
            return sy * (max(_body_halfwidth(x) * 0.97, 0.0120) + off)

        # 翅膀底板（前端的“手腕”伸向车把）
        spine = [V((0.0108, sy * 0.0225, 0.0756)), V((0.0050, sy * 0.0212, 0.0782)), V((-0.0060, yw(-0.006, 0.0002), 0.0792)),
                 V((-0.0240, yw(-0.024, 0.0002), 0.0776)), V((-0.0400, yw(-0.040, 0.0002), 0.0764)),
                 V((-0.0520, yw(-0.052, 0.0002), 0.0758))]
        radii = [(0.0020, 0.0028), (0.0022, 0.0060), (0.0012, 0.0094), (0.0012, 0.0094), (0.0012, 0.0080), (0.0010, 0.0046)]
        P, R = _catmull_r(spine, radii, per=4)
        vs = _blob(mb, P, R, n=18, side=V((0, 1, 0)), cap0=0.9, cap1=0.9, mat=0)
        mb.w(vs, {bone: 1.0})
        # 四层叠瓦式羽毛：覆羽（前三层）+ 飞羽（最后一层）
        rows = [(0.0010, 0.0740, 0.0848, -0.0125, 4, 0.0058, 0.0044),
                (-0.0090, 0.0708, 0.0870, -0.0270, 5, 0.0064, 0.0036),
                (-0.0205, 0.0692, 0.0872, -0.0425, 5, 0.0072, 0.0028),
                (-0.0330, 0.0696, 0.0858, -0.0630, 5, 0.0070, 0.0020)]
        for ri, (xb, zlo, zhi, xt, n, w, off) in enumerate(rows):
            for k in range(n):
                t = (k + 0.5) / n
                zb = zlo + (zhi - zlo) * t
                zt = zb + (t - 0.5) * (0.012 if ri == 3 else 0.004)
                dx = xt - xb
                if ri == 3:
                    dx *= (1.0 - 0.30 * abs(t - 0.42) * 2.0)
                base = V((xb, yw(xb, off), zb))
                tip = V((xb + dx, yw(xb + dx, off * 0.92), zt))
                tdir = (tip - base).normalized()
                upp = (V((0, 0, 1)) - tdir * tdir.z).normalized()
                vs = _feather(mb, base, tip, V((0, 1, 0)) + upp * 0.24, w, 0.0017, mat=1, pointed=True)
                mb.w(vs, {bone: 1.0})
    tails = [((-0.0690, 0.0872), 0.0, 0.0070), ((-0.0692, 0.0820), 0.0046, 0.0072),
             ((-0.0692, 0.0820), -0.0046, 0.0072), ((-0.0672, 0.0768), 0.0, 0.0066)]
    for (tx, tz), yo, w in tails:
        tip = V((tx, yo, tz))
        b0 = TAIL_BASE + V((0.0015, yo * 0.4, 0.0))
        vs = _feather(mb, b0, tip, V((0, 1, 0)), w, 0.0026, mat=1)
        mb.w(vs, {"PelicanBody": 1.0})


def _build_legs(mb):
    for sy, hip, knee, ankle, pc, bone in ((-1.0, HIP, KNEE_R, ANKLE_R, PEDAL_R_C, "Foot_R"),
                                           (1.0, HIP, KNEE_L, ANKLE_L, PEDAL_L_C, "Foot_L")):
        hip = V((hip.x, sy * hip.y, hip.z))
        P = _catmull([hip, knee, ankle], per=6)
        radii = [0.0028 - 0.0009 * (i / (len(P) - 1)) for i in range(len(P))]

        def wfn(co, P=P, bone=bone):
            s = _polyline_param(P, co)
            wf = _smoothstep(0.18, 0.85, s)
            return {"PelicanBody": 1.0 - wf, bone: wf}

        vs = _blob(mb, P, radii, n=12, cap0=0.8, cap1=0.8, mat=0)
        mb.w(vs, wfn)
        fz = pc.z + PEDAL_H
        heel = V((ankle.x, ankle.y, fz + 0.0017))
        for ang, L in ((-27.0, 0.0112), (0.0, 0.0128), (27.0, 0.0112)):
            a = math.radians(ang)
            d = V((math.cos(a), math.sin(a), 0.0))
            vs = _blob(mb, [heel, heel + d * (L * 0.5), heel + d * (L * 0.92)],
                       [(0.0016, 0.0016), (0.0014, 0.0021), (0.0011, 0.0017)], n=10, side=V((0, 0, 1)),
                       cap0=0.8, cap1=0.9, mat=0)
            mb.w(vs, {bone: 1.0})
        vs = _blob(mb, [heel + V((0.0005, 0, 0)), heel + V((0.0050, 0, 0)), heel + V((0.0095, 0, 0)), heel + V((0.0115, 0, 0))],
                   [(0.0007, 0.0020), (0.0007, 0.0048), (0.0007, 0.0066), (0.0006, 0.0052)], n=14, side=V((0, 0, 1)),
                   cap0=0.5, cap1=0.8, mat=0)
        mb.w(vs, {bone: 1.0})


# ============================================================================= 公共 API
def build_pelican_bike(scene):
    """创建 Collection / 骨架 / 全部网格，返回 assets 字典。"""
    coll = bpy.data.collections.new(COLL_NAME)
    scene.collection.children.link(coll)
    mats = _make_materials()
    rig = _build_rig(coll)
    meshes = []

    mb = _MB("Bike_Frame")
    _build_bike_frame(mb)
    meshes.append(mb.finish(coll, [mats["chrome"]], rig, subsurf=1))
    mb = _MB("Bike_Dress")
    _build_bike_dress(mb)
    meshes.append(mb.finish(coll, [mats["rubber"], mats["leather"], mats["chrome"], mats["lens"], mats["bell"]], rig, subsurf=1))
    meshes.append(_build_wheel("Bike_Wheel_Rear", REAR_X, "Wheel_Rear", coll, mats, rig, cog=True))
    meshes.append(_build_wheel("Bike_Wheel_Front", FRONT_X, "Wheel_Front", coll, mats, rig, cog=False))
    mb = _MB("Bike_Crank")
    _build_crank(mb)
    meshes.append(mb.finish(coll, [mats["chrome"]], rig, subsurf=1))
    mb = _MB("Bike_Pedals")
    _build_pedals(mb)
    meshes.append(mb.finish(coll, [mats["rubber"]], rig, subsurf=1))

    meshes.append(_build_body(coll, mats, rig))
    mb = _MB("Pelican_Beak")
    _build_beak(mb)
    meshes.append(mb.finish(coll, [mats["beak_up"], mats["beak_lo"], mats["pouch"]], rig, subsurf=2))
    mb = _MB("Pelican_Eyes")
    _build_eyes(mb)
    meshes.append(mb.finish(coll, [mats["eye"], mats["iris"], mats["pupil"], mats["hl"], mats["lid"], mats["rim"], mats["brow"]],
                             rig, subsurf=1))
    mb = _MB("Pelican_Hat")
    _build_hat(mb)
    meshes.append(mb.finish(coll, [mats["hat"], mats["fur"]], rig, subsurf=1))
    mb = _MB("Pelican_Wings")
    _build_wings(mb)
    meshes.append(mb.finish(coll, [mats["feather"], mats["wing"]], rig, subsurf=2))
    mb = _MB("Pelican_Legs")
    _build_legs(mb)
    meshes.append(mb.finish(coll, [mats["leg"]], rig, subsurf=2))

    nodes = {b.name: rig.pose.bones[b.name] for b in rig.data.bones}
    return {"collection": coll, "rig": rig, "meshes": meshes, "nodes": nodes, "wheel_radius": WHEEL_R}


_EXPR = {
    0: dict(upper=0.0, lower=0.0, brow_dz=0.0, brow_rot=0.0, pupil=1.0, jaw=0.0, beak=0.0),
    1: dict(upper=math.radians(-30.0), lower=math.radians(14.0), brow_dz=-0.0011, brow_rot=math.radians(15.0),
            pupil=0.95, jaw=math.radians(2.5), beak=math.radians(-2.2)),
    2: dict(upper=math.radians(40.0), lower=math.radians(-44.0), brow_dz=0.0021, brow_rot=math.radians(-12.0),
            pupil=0.55, jaw=math.radians(9.0), beak=math.radians(-1.0)),
}


def set_pelican_expression(assets, frame, mode):
    """mode: 0=happy/normal, 1=smug_grin（臭屁得意眯眼）, 2=shocked_wide（惊恐瞪眼 + 瞳孔缩到 0.55×）。"""
    pb = assets["rig"].pose.bones
    cfg = _EXPR[int(mode)]
    for sfx, sign in (("L", 1.0), ("R", -1.0)):
        b = pb["EyelidUpper_" + sfx]
        b.rotation_euler = (cfg["upper"], 0.0, 0.0)
        b.keyframe_insert("rotation_euler", frame=frame)
        b = pb["EyelidLower_" + sfx]
        b.rotation_euler = (cfg["lower"], 0.0, 0.0)
        b.keyframe_insert("rotation_euler", frame=frame)
        b = pb["Brow_" + sfx]
        b.location = (0.0, 0.0, cfg["brow_dz"])
        b.rotation_euler = (0.0, sign * cfg["brow_rot"], 0.0)
        b.keyframe_insert("location", frame=frame)
        b.keyframe_insert("rotation_euler", frame=frame)
        b = pb["Pupil_" + sfx]
        par = pb["PupilGaze_" + sfx].scale             # inherit_scale = AVERAGE → 世界缩放 = 己 × 父级几何平均
        geo = (par.x * par.y * par.z) ** (1.0 / 3.0)
        loc = cfg["pupil"] / max(0.05, geo)
        b.scale = (loc, loc, loc)
        b.keyframe_insert("scale", frame=frame)
    b = pb["Jaw"]
    b.rotation_euler = (0.0, cfg["jaw"], 0.0)
    b.keyframe_insert("rotation_euler", frame=frame)
    b = pb["BeakUpper"]
    b.rotation_euler = (0.0, cfg["beak"], 0.0)
    b.keyframe_insert("rotation_euler", frame=frame)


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


def set_pelican_visible(assets, frame, visible):
    """关键帧控制整个 Hero_Pelican_Bike 所有网格的 hide_render & hide_viewport（CONSTANT 插值）。"""
    for o in assets["meshes"]:
        o.hide_render = not visible
        o.hide_viewport = not visible
        o.keyframe_insert("hide_render", frame=frame)
        o.keyframe_insert("hide_viewport", frame=frame)
        for fc in _fcurves_of(o):
            if fc.data_path in ("hide_render", "hide_viewport"):
                for kp in fc.keyframe_points:
                    kp.interpolation = 'CONSTANT'


def set_crank_angle(assets, frame, angle):
    """附赠：曲柄绕 Y 转 angle（弧度），踏板自动反向保持水平，双脚骨平移跟随踏板。"""
    pb = assets["rig"].pose.bones
    c = pb["Crank"]
    c.rotation_euler = (0.0, angle, 0.0)
    c.keyframe_insert("rotation_euler", frame=frame)
    R = Matrix.Rotation(angle, 3, 'Y')
    for sfx, rest in (("L", PEDAL_L_C), ("R", PEDAL_R_C)):
        p = pb["Pedal_" + sfx]
        p.rotation_euler = (0.0, -angle, 0.0)
        p.keyframe_insert("rotation_euler", frame=frame)
        f = pb["Foot_" + sfx]
        f.location = R @ (rest - BB) - (rest - BB)
        f.keyframe_insert("location", frame=frame)


# ============================================================================= 自测 + 四视图
def _eval_verts(obj, dg):
    import numpy as np
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    n = len(me.vertices)
    arr = np.empty(n * 3, dtype=np.float32)
    me.vertices.foreach_get("co", arr)
    arr = arr.reshape(n, 3)
    mw = np.array(ev.matrix_world)
    with np.errstate(all='ignore'):   # BLAS 可能残留 FPU 标志位，避免伪告警
        arr = arr @ mw[:3, :3].T + mw[:3, 3]
    ev.to_mesh_clear()
    return arr


def _studio(scene, res=(960, 720), samples=16):
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    except Exception:
        pass
    scene.cycles.max_bounces = 6
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.view_settings.view_transform = 'AgX'
    try:
        scene.view_settings.look = 'None'
    except Exception:
        pass
    world = bpy.data.worlds.new("HeroStudio")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes["Background"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    cr = nt.nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.35
    cr.color_ramp.elements[0].color = (0.10, 0.09, 0.085, 1)
    cr.color_ramp.elements[1].position = 0.75
    cr.color_ramp.elements[1].color = (0.95, 0.93, 0.90, 1)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], cr.inputs["Fac"])
    nt.links.new(cr.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.28

    bm = bmesh.new()
    prof = [(-1.8, 0.0)]
    R, y0 = 0.30, 0.46
    for i in range(0, 13):
        a = math.radians(-90 + 90 * i / 12)
        prof.append((y0 + R * math.cos(a), R + R * math.sin(a)))
    prof.append((y0 + R, 1.8))
    rows = [[bm.verts.new((-2.4, y, z)), bm.verts.new((2.4, y, z))] for (y, z) in prof]
    for i in range(len(rows) - 1):
        f = bm.faces.new((rows[i][0], rows[i][1], rows[i + 1][1], rows[i + 1][0]))
        f.smooth = True
    me = bpy.data.meshes.new("Studio_Cyc")
    bm.to_mesh(me)
    bm.free()
    mat = _mat_basic("Studio_Backdrop", (0.26, 0.22, 0.19), rough=0.85, spec=0.2)
    me.materials.append(mat)
    cyc = bpy.data.objects.new("Studio_Cyc", me)
    scene.collection.objects.link(cyc)

    def area(name, loc, target, size, power, color=(1, 1, 1)):
        ld = bpy.data.lights.new(name, 'AREA')
        ld.shape = 'DISK'
        ld.size = size
        ld.energy = power
        ld.color = color
        ob = bpy.data.objects.new(name, ld)
        scene.collection.objects.link(ob)
        ob.location = loc
        ob.rotation_euler = (V(target) - V(loc)).to_track_quat('-Z', 'Y').to_euler()
        return ob

    area("Key", (-0.30, -0.50, 0.42), (0, 0, 0.06), 0.38, 6.2, (1.0, 0.96, 0.90))
    area("Fill", (0.45, -0.35, 0.22), (0, 0, 0.06), 0.55, 2.0, (0.90, 0.94, 1.0))
    area("Rim", (0.18, 0.42, 0.36), (0, 0, 0.07), 0.35, 8.0, (1.0, 0.95, 0.88))
    area("Top", (0.0, -0.05, 0.65), (0, 0, 0.06), 0.60, 2.5)

    cd = bpy.data.cameras.new("HeroCam")
    cd.lens = 85.0
    cd.sensor_width = 36.0
    cd.clip_start = 0.01
    cd.clip_end = 20.0
    cam = bpy.data.objects.new("HeroCam", cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return cam


def _look(cam, loc, target, lens=85.0):
    cam.location = loc
    cam.data.lens = lens
    cam.rotation_euler = (V(target) - V(loc)).to_track_quat('-Z', 'Y').to_euler()


VIEWS = [
    ("side", (0.000, -0.52, 0.070), (0.000, 0.0, 0.0635), 1),
    ("front45", (0.375, -0.375, 0.165), (0.000, 0.0, 0.0620), 1),
    ("rear45", (-0.375, -0.375, 0.165), (-0.004, 0.0, 0.0620), 1),
    ("shock", (0.135, -0.215, 0.135), (0.012, 0.0, 0.1010), 21),
]
EXTRA_VIEWS = {
    "smug": ((0.135, -0.215, 0.135), (0.012, 0.0, 0.1010), 11),
    "happy": ((0.135, -0.215, 0.135), (0.012, 0.0, 0.1010), 1),
}


def _compose(paths, out_path, cols=2):
    import numpy as np
    tiles = []
    for p in paths:
        im = bpy.data.images.load(p)
        w, h = im.size
        arr = np.empty(w * h * 4, dtype=np.float32)
        im.pixels.foreach_get(arr)
        tiles.append(arr.reshape(h, w, 4))
        bpy.data.images.remove(im)
    h, w = tiles[0].shape[:2]
    rows = (len(tiles) + cols - 1) // cols
    grid = np.ones((rows * h, cols * w, 4), dtype=np.float32)
    for i, t in enumerate(tiles):
        r, c = i // cols, i % cols
        y0 = (rows - 1 - r) * h
        grid[y0:y0 + h, c * w:(c + 1) * w, :] = t
    out = bpy.data.images.new("hero_turnaround", cols * w, rows * h, alpha=False)
    out.pixels.foreach_set(grid.ravel())
    out.filepath_raw = out_path
    out.file_format = 'PNG'
    out.save()
    bpy.data.images.remove(out)


def _self_test():
    import numpy as np
    scene = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    assets = build_pelican_bike(scene)
    rig = assets["rig"]
    problems = []

    required = ["Root", "BikeFrame", "Wheel_Rear", "Wheel_Front", "Crank", "PelicanBody", "Neck", "Head", "Jaw",
                "Wing_L", "Wing_R", "Foot_L", "Foot_R", "HatBase", "HatMid", "HatPom", "EyeLids", "Pupils"]
    missing = [b for b in required if b not in rig.data.bones]
    if missing:
        problems.append("missing bones: %s" % missing)
    bad_mode = [pb.name for pb in rig.pose.bones if pb.rotation_mode != 'XYZ']
    if bad_mode:
        problems.append("non-XYZ bones: %s" % bad_mode)
    bad_scale = [b.name for b in rig.data.bones if b.inherit_scale != 'AVERAGE']
    if bad_scale:
        problems.append("inherit_scale != AVERAGE: %s" % bad_scale)
    n_drv = 0
    for coll_ in (bpy.data.objects, bpy.data.armatures, bpy.data.meshes, bpy.data.materials, bpy.data.node_groups,
                  bpy.data.scenes, bpy.data.worlds, bpy.data.lights, bpy.data.cameras, bpy.data.shape_keys):
        for idb in coll_:
            ad = getattr(idb, "animation_data", None)
            if ad:
                n_drv += len(ad.drivers)
    if n_drv:
        problems.append("drivers found: %d" % n_drv)
    n_stretch = sum(1 for pb in rig.pose.bones for c in pb.constraints if c.type == 'STRETCH_TO')
    n_ik = sum(1 for pb in rig.pose.bones for c in pb.constraints if c.type == 'IK')
    if n_stretch or n_ik:
        problems.append("constraints: STRETCH_TO=%d IK=%d" % (n_stretch, n_ik))

    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    lo = np.array([1e9] * 3)
    hi = np.array([-1e9] * 3)
    nan = 0
    per = {}
    for ob in assets["meshes"]:
        arr = _eval_verts(ob, dg)
        if not np.isfinite(arr).all():
            nan += 1
        lo = np.minimum(lo, arr.min(axis=0))
        hi = np.maximum(hi, arr.max(axis=0))
        per[ob.name] = (arr.min(axis=0), arr.max(axis=0))
    if nan:
        problems.append("NaN in %d meshes" % nan)
    tire_min = min(per["Bike_Wheel_Rear"][0][2], per["Bike_Wheel_Front"][0][2])
    if abs(tire_min) > 0.001:
        problems.append("tire min z = %.5f" % tire_min)
    wr, wf = per["Bike_Wheel_Rear"], per["Bike_Wheel_Front"]
    rear_cx, front_cx = 0.5 * (wr[0][0] + wr[1][0]), 0.5 * (wf[0][0] + wf[1][0])
    rear_r, front_r = 0.5 * (wr[1][2] - wr[0][2]), 0.5 * (wf[1][2] - wf[0][2])
    if abs(rear_cx - REAR_X) > 0.0005 or abs(front_cx - FRONT_X) > 0.0005:
        problems.append("wheel centers x = %.4f / %.4f" % (rear_cx, front_cx))
    if abs(rear_r - WHEEL_R) > 0.0005 or abs(front_r - WHEEL_R) > 0.0005:
        problems.append("wheel radius = %.4f / %.4f" % (rear_r, front_r))
    size = hi - lo
    if not (0.130 <= size[0] <= 0.148):
        problems.append("length x = %.4f" % size[0])
    if not (0.116 <= size[2] <= 0.131):
        problems.append("height z = %.4f" % size[2])
    beak_max_x = per["Pelican_Beak"][1][0]
    if not (beak_max_x > 0.060 and per["Bike_Wheel_Front"][1][0] > per["Bike_Wheel_Rear"][1][0]):
        problems.append("facing is not +X")

    for mode in (0, 1, 2):
        set_pelican_expression(assets, 1 + mode * 10, mode)
    set_pelican_visible(assets, 1, True)
    set_pelican_visible(assets, 351, False)
    set_pelican_visible(assets, 451, True)
    set_crank_angle(assets, 1, 0.0)
    bad_interp = 0
    for ob in assets["meshes"]:
        for fc in _fcurves_of(ob):
            if fc.data_path in ("hide_render", "hide_viewport"):
                bad_interp += sum(1 for kp in fc.keyframe_points if kp.interpolation != 'CONSTANT')
    if bad_interp:
        problems.append("visibility keys not CONSTANT: %d" % bad_interp)
    scene.frame_set(21)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    for ob in assets["meshes"]:
        if not np.isfinite(_eval_verts(ob, dg)).all():
            problems.append("NaN after expression: %s" % ob.name)
    scene.frame_set(1)

    print("[M4-HERO-01] bones=%d meshes=%d drivers=%d" % (len(rig.data.bones), len(assets["meshes"]), n_drv))
    print("[M4-HERO-01] bbox min=(%.4f, %.4f, %.4f) max=(%.4f, %.4f, %.4f) size=(%.4f, %.4f, %.4f)"
          % (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2], size[0], size[1], size[2]))
    print("[M4-HERO-01] tire_min_z=%.5f beak_tip_x=%.4f wheel_cx=(%.4f, %.4f) wheel_r=(%.4f, %.4f)"
          % (tire_min, beak_max_x, rear_cx, front_cx, rear_r, front_r))
    for k in sorted(per):
        a, b = per[k]
        print("    %-18s x[%.4f,%.4f] y[%.4f,%.4f] z[%.4f,%.4f]" % (k, a[0], b[0], a[1], b[1], a[2], b[2]))
    print("[M4-HERO-01] VALIDATION %s" % ("OK" if not problems else "FAILED: " + "; ".join(problems)))

    quick = os.environ.get("M4_HERO_QUICK", "")
    only = [s for s in os.environ.get("M4_HERO_VIEWS", "").split(",") if s]
    res = (640, 480) if quick else (960, 720)
    samples = 8 if quick else 16
    cam = _studio(scene, res=res, samples=samples)
    tmpdir = tempfile.mkdtemp(prefix="m4hero_")
    paths = []
    todo = [(n, l, t, f) for (n, l, t, f) in VIEWS if not only or n in only]
    todo += [(n,) + EXTRA_VIEWS[n] for n in only if n in EXTRA_VIEWS]
    for name, loc, tgt, frame in todo:
        _look(cam, loc, tgt)
        scene.frame_set(frame)
        p = os.path.join(tmpdir, name + ".png")
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        paths.append(p)
        print("[M4-HERO-01] rendered %s -> %s" % (name, p))
    if len(paths) == len(VIEWS) and not only:
        os.makedirs(OUT_DIR, exist_ok=True)
        _compose(paths, TURNAROUND_PNG)
        print("[M4-HERO-01] turnaround -> %s" % TURNAROUND_PNG)
        for p in paths:
            try:
                os.remove(p)
            except OSError:
                pass
        try:
            os.rmdir(tmpdir)
        except OSError:
            pass
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    _self_test()
