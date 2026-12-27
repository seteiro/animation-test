#!/usr/bin/env python3
"""CLOCK-ROBOT-01 — 吉卜力二渲三黄铜铜绿小机器人 + 可开胸舱门 + 金色发光发条心脏。

导出 API
--------
    build_clock_robot(scene) -> dict
        collection  : bpy.types.Collection ("ClockRobot")
        rig         : bpy.types.Object  ("Robot_Rig", 纯 FK 骨架, 零 Driver / 零 STRETCH_TO)
        meshes      : [全部硬表面部件 (BONE 父级, 零蒙皮)]
        heart_gear  : "Hero_HeartGear" (独立对象, 默认停在胸腔 (0, 0.08, 0.63), 轴向 +Y)
        heart_gear_ink : "Hero_HeartGear_Ink" (齿面 Inverted Hull + 前后两面内轮廓墨线,
                      以 heart_gear 为父级; 隐藏心脏请用 set_heart_gear_visible)
        heart_light : "Heart_Light" (点光源, 父级 = heart_gear, 能量随 heart_glow 关键帧)
        nodes       : {"eye_power": Value, "heart_glow": Value}  (节点组 Robot_Controls 内)
        helpers     : {set_robot_eye_power, set_heart_glow, set_hatch_angle, set_eyelid_close,
                       set_robot_root, pose_robot, aim_arm, grip_heart_gear,
                       set_heart_gear_local, set_heart_gear_world, set_heart_gear_visible,
                       set_robot_key_light, check_clearance}

坐标与比例 (契约)
-----------------
* 原点 = 双脚底中心 (Z = 0.0), 正脸朝 +Y, 机器人右手侧 = +X, 总高严格 1.12 m。
* 胸腔中心 (0, *, 0.63), 胸舱门半径 0.155 m, 眼高 0.94 m。
* 心脏齿轮: teeth = 10, module = 0.024 m, R_pitch = 0.120 m, 齿顶圆 0.1404 m (外径 0.2808 m),
  厚 0.09 m, 齿廓与 mod_clocktower_gears.gear_profile 完全一致 (同一套渐开线常量),
  齿 0 中心位于局部角 0 (局部 XZ 平面, 自 +X 逆时针)。嵌入钟楼轴心 (0, 1.28, 0.86) 时
  rotation_euler.y 取 HEART_SEAT_PHASE + θ (f1 静止相位 = -90°, 即一颗齿正指 12 点)。

骨骼旋转约定 (全部 rotation_mode = 'XYZ', 角度单位: 度)
------------------------------------------------------
* 竖直向上骨 (Root/Pelvis/Torso/Neck/Head/ChestHatch): 局部 X = 世界 +X, 局部 Y = 世界 +Z,
  局部 Z = 世界 -Y。
      rot X 负 = 前倾 (鞠躬), 正 = 后仰;  rot Y 正 = 向左转 (俯视逆时针);
      rot Z 正 = 向机器人左侧 (-X) 倾倒。
* 手臂 / 腿 (自然下垂骨): 局部 X = 世界 +X, 局部 Z = 世界 +Y。
      rot X 正 = 向前 (+Y) 摆;  rot Z 正 = 向机器人左侧摆 (左臂外展 / 右臂内收);
      rot Y 正 = 绕骨轴自旋。
* 手指骨 (Fingers/FingerTip/Thumb): 局部 X = 指节轴, rot X 正 = 向掌心卷曲 (左右手同号)。
* Eyelid_L/R (上眼睑) 与 EyelidLow_L/R (下眼睑): 骨轴 = 眼部局部 X 轴, rot Y 正 = 闭合。
* ChestHatch: 骨轴 = 底部水平铰链轴 (沿 -X, 位于胸口正下方 z = 0.458), rot Y 正 = 炉门式向下翻开
      (0° → 135°)。关闭 0° 时门板外观与旧版完全一致, 铰链小节在门下缘, 门扣在门上缘。
* Root 位移: 局部 (x, y, z) = 世界 (X, Z, -Y); 建议用 set_robot_root() 直接给世界坐标。

自测 (纯 CPU)
-------------
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
        --python-exit-code 1 -P src/mod_clock_robot.py [-- --no-render]
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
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
finally:
    sys.dont_write_bytecode = _prev_bytecode

try:
    import bpy
    import bmesh
    from mathutils import Euler, Matrix, Vector
    from mathutils.bvhtree import BVHTree
except ImportError:  # 允许在 Blender 之外做 py_compile / 纯 Python 导入
    bpy = None
    bmesh = None
    Euler = Matrix = Vector = BVHTree = None


# ===========================================================================
# 0. 契约常量与关节布局
# ===========================================================================
PAL = FS.PALETTE
ROBOT = FS.ROBOT_CONTRACT
GEARS = FS.GEARS_CONTRACT
HERO_GEAR = GEARS["gears"][0]                     # Gear_HeroPinion: teeth 10, module 0.024

H_TOTAL = float(ROBOT["height_m"])                # 1.12
Z_EYE = float(ROBOT["eye_local_z"])               # 0.94
Z_CHEST = float(ROBOT["chest_center_local_z"])    # 0.63
HATCH_R = float(ROBOT["chest_hatch_radius"])      # 0.155
HEART_REST = (0.0, 0.08, Z_CHEST)                 # 心脏齿轮默认停放点 (胸腔内)
SOCKET_POS = tuple(GEARS["hero_socket_xyz"])      # (0.0, 1.28, 0.86) 钟楼轴心

# ---- 齿轮渐开线常量 (与 mod_clocktower_gears.py 完全一致, 保证啮合零穿模) ----
PRESSURE_ANGLE = math.radians(20.0)
BACKLASH_K = 0.045
ADDENDUM_K = 0.85
DEDENDUM_K = 1.05
ROOT_FILLET_K = 0.82
GEAR_TEETH = int(HERO_GEAR["teeth"])
GEAR_MODULE = float(HERO_GEAR["module"])
GEAR_RP = GEAR_MODULE * GEAR_TEETH / 2.0                       # 0.120
GEAR_RA = GEAR_RP + ADDENDUM_K * GEAR_MODULE                   # 0.1404
GEAR_RF = GEAR_RP - DEDENDUM_K * GEAR_MODULE                   # 0.0948
GEAR_RIM_W = 0.022
GEAR_RIN = GEAR_RF - GEAR_RIM_W                                # 0.0728
GEAR_HUB_R = 0.048
GEAR_BORE_R = 0.0252                                           # 可套入 Hero_Pinion_Shaft (r = 0.024)
HEART_THICK = 0.09
HEART_SEAT_PHASE = -math.radians(90.0)                         # f1 静止啮合相位

# 与环境 (mod_clocktower_gears) 一致的默认主光方向 (世界空间, 指向光源)
KEY_LIGHT_DIR = Vector((0.45, -0.55, 0.70)).normalized()

HEART_LIGHT_W = 55.0
EYE_LIGHT_W = 6.0
OUTLINE_FRAC = 0.009
OUTLINE_MIN = 0.0016
OUTLINE_MAX = 0.0036

# ---- 头部 ----
HEAD_C = Vector((0.0, 0.0, 0.955))
HEAD_RX = 0.178
HEAD_RZ_TOP = 0.161          # 顶点 1.116 (+ 顶盖 0.004 = 1.120)
HEAD_RZ_BOT = 0.123          # 底 0.832
EYE_C = Vector((0.080, 0.122, Z_EYE))   # 右眼球心 (左眼镜像)
EYE_TOE = math.radians(10.0)            # 双眼外八
EYE_R_LENS = 0.050
EYE_R_LID_UP = 0.0535
EYE_R_LID_LOW = 0.0555
EYE_CAP_DEG = 62.0                       # 镜片球冠半角

# ---- 躯干 / 胸舱 ----
TORSO_Z0, TORSO_Z1 = 0.44, 0.80
TORSO_EXP = 2.6
TORSO_ASPECT = 0.93
TORSO_WALL = 0.012
COLLAR_Y0, COLLAR_Y1 = 0.100, 0.206
COLLAR_R_IN = 0.150
COLLAR_R_OUT = 0.162
COLLAR_FLANGE = 0.166
DOOR_Y0, DOOR_Y1 = 0.208, 0.225
HINGE = Vector((0.0, 0.215, Z_CHEST - HATCH_R - 0.017))   # 底部水平铰链轴 (沿 X, 蒸汽朋克炉门式向下翻开)

# ---- 右臂 (左臂镜像) ----
SH = Vector((0.250, 0.0, 0.735))
EL = Vector((0.272, 0.0, 0.535))
WR = Vector((0.290, 0.008, 0.346))
KN = Vector((0.292, 0.010, 0.266))
FM = Vector((0.292, 0.010, 0.229))
FT = Vector((0.292, 0.010, 0.194))
TH0 = Vector((0.282, 0.048, 0.315))
TH1 = Vector((0.280, 0.084, 0.260))
PALM_HALF_THICK = 0.015
PALM_CENTER_DIST = 0.040        # 腕 → 掌心 (沿手指方向)
HAND_LEN = 0.080                # 腕 → 指节

# ---- 右腿 (左腿镜像) ----
HIP = Vector((0.085, 0.0, 0.420))
KNEE = Vector((0.085, 0.0, 0.265))
ANK = Vector((0.085, 0.0, 0.085))
TOE = Vector((0.085, 0.095, 0.015))


def _mx(v):
    """右 → 左 镜像 (x 取反)。"""
    return Vector((-v[0], v[1], v[2]))


def _eye_axes(sg: float):
    """眼部局部坐标系 (世界空间): 返回 (x_e, fwd, up), 右手系。"""
    c, s = math.cos(EYE_TOE), math.sin(EYE_TOE)
    fwd = Vector((sg * s, c, 0.0))
    up = Vector((0.0, 0.0, 1.0))
    x_e = fwd.cross(up).normalized()
    return x_e, fwd, up


# ===========================================================================
# 1. 网格基元 (纯数学, 返回 (verts, faces))
# ===========================================================================
def prim_revolve(profile, segments=32, exponent=2.0, aspect=1.0, closed=False, phase=0.0):
    """旋转体 (绕 Z)。profile: [(r, h), ...]; r == 0 处生成极点; closed=True 时首尾相接成环。"""
    verts, rings = [], []
    e = 2.0 / exponent
    for r, h in profile:
        if r < 1e-7:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, h))
            continue
        idx = []
        for k in range(segments):
            a = phase + 2.0 * math.pi * k / segments
            c, s = math.cos(a), math.sin(a)
            if exponent != 2.0:
                c = math.copysign(abs(c) ** e, c)
                s = math.copysign(abs(s) ** e, s)
            idx.append(len(verts))
            verts.append((r * c, r * aspect * s, h))
        rings.append(idx)
    pairs = [(i, i + 1) for i in range(len(rings) - 1)]
    if closed:
        pairs.append((len(rings) - 1, 0))
    faces = []
    for i, j in pairs:
        A, B = rings[i], rings[j]
        if len(A) == 1 and len(B) == 1:
            continue
        for k in range(segments):
            k2 = (k + 1) % segments
            if len(A) == 1:
                faces.append((A[0], B[k], B[k2]))
            elif len(B) == 1:
                faces.append((A[k], B[0], A[k2]))
            else:
                faces.append((A[k], B[k], B[k2], A[k2]))
    return verts, faces


def _basis_from_z(z_dir, x_hint=(1.0, 0.0, 0.0)):
    """返回 3x3 矩阵, 其第三列 = z_dir (把局部 +Z 映到 z_dir)。"""
    z = Vector(z_dir).normalized()
    x = Vector(x_hint)
    if abs(x.dot(z)) > 0.95:
        x = Vector((0.0, 1.0, 0.0)) if abs(z.y) < 0.9 else Vector((0.0, 0.0, 1.0))
    x = (x - z * x.dot(z)).normalized()
    y = z.cross(x)
    return Matrix((x, y, z)).transposed()


def _xf(verts, M):
    return [tuple(M @ Vector(v)) for v in verts]


def prim_sphere(center, radius, segments=20, rings=10, scale=(1.0, 1.0, 1.0)):
    prof = [(radius * math.sin(math.pi * i / rings), -radius * math.cos(math.pi * i / rings))
            for i in range(rings + 1)]
    prof[0] = (0.0, -radius)
    prof[-1] = (0.0, radius)
    v, f = prim_revolve(prof, segments)
    c = Vector(center)
    return [(p[0] * scale[0] + c.x, p[1] * scale[1] + c.y, p[2] * scale[2] + c.z) for p in v], f


def prim_lathe_axis(p0, p1, profile, segments=24, x_hint=(1.0, 0.0, 0.0)):
    """沿 p0→p1 的旋转体。profile: [(r, t)], t ∈ [0, 1] 为沿轴比例; 首尾建议 r = 0 封口。"""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    v, f = prim_revolve([(r, t * d.length) for r, t in profile], segments)
    M = Matrix.Translation(p0) @ _basis_from_z(d, x_hint).to_4x4()
    return _xf(v, M), f


def prim_cylinder(p0, p1, r0, r1=None, segments=16):
    r1 = r0 if r1 is None else r1
    return prim_lathe_axis(p0, p1, [(0.0, 0.0), (r0, 0.0), (r1, 1.0), (0.0, 1.0)], segments)


def prim_box(center, size, bevel=0.0, rot=None, segments=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, offset_type='OFFSET',
                        segments=segments, profile=0.5, affect='EDGES')
    bm.verts.index_update()
    verts = [tuple(v.co) for v in bm.verts]
    faces = [tuple(v.index for v in fc.verts) for fc in bm.faces]
    bm.free()
    M = Matrix.Translation(Vector(center))
    if rot is not None:
        M = M @ rot.to_4x4()
    return _xf(verts, M), faces


def prim_rivet(center, normal, radius, segments=8):
    """半球形铆钉 (底面埋入表面)。"""
    prof = [(0.0, radius)]
    for k in (1, 2, 3):
        ph = math.pi * 0.5 * k / 3.0
        prof.append((radius * math.sin(ph), radius * math.cos(ph)))
    prof.append((0.0, 0.0))
    v, f = prim_revolve(prof, segments)
    M = Matrix.Translation(Vector(center)) @ _basis_from_z(normal).to_4x4()
    return _xf(v, M), f


def prim_hemisphere(radius, segments=24, rings=8):
    """半球 (极点在 +Z, 平底在 z = 0), 闭合。"""
    prof = [(0.0, radius)]
    for k in range(1, rings + 1):
        ph = math.pi * 0.5 * k / rings
        prof.append((radius * math.sin(ph), radius * math.cos(ph)))
    prof.append((0.0, 0.0))
    return prim_revolve(prof, segments)


def prim_y_lathe(profile, segments=32, center=(0.0, 0.0), closed=False, scale_xz=(1.0, 1.0)):
    """绕世界 Y 轴的旋转体 (轴过 (center_x, center_z))。profile: [(r, y_abs), ...]。"""
    v, f = prim_revolve(profile, segments, closed=closed)
    sx, sz = scale_xz
    cx, cz = center
    return [(p[0] * sx + cx, p[2], -p[1] * sz + cz) for p in v], f


def prim_sweep_rect(path, normals, wvec, width, thickness, sink=0.002):
    """沿路径扫掠矩形截面 (闭合): 底面下沉 sink, 顶面外凸 thickness。"""
    w = Vector(wvec).normalized() * (width * 0.5)
    verts, faces = [], []
    for p, n in zip(path, normals):
        p, n = Vector(p), Vector(n).normalized()
        b = p - n * sink
        verts += [tuple(b - w), tuple(b + w), tuple(p + w + n * thickness), tuple(p - w + n * thickness)]
    for i in range(len(path) - 1):
        a, b = 4 * i, 4 * (i + 1)
        for k in range(4):
            k2 = (k + 1) % 4
            faces.append((a + k, a + k2, b + k2, b + k))
    faces.append((0, 1, 2, 3))
    e = 4 * (len(path) - 1)
    faces.append((e + 3, e + 2, e + 1, e))
    return verts, faces


def prim_spiral(r0, r1, turns, width, y0, y1, steps_per_turn=36):
    """XZ 平面内的阿基米德螺线簧片 (发条), 轴向 Y, y0..y1。"""
    n = max(8, int(turns * steps_per_turn))
    verts, faces = [], []
    for i in range(n + 1):
        t = i / n
        a = 2.0 * math.pi * turns * t
        r = r0 + (r1 - r0) * t
        c, s = math.cos(a), math.sin(a)
        for rr, y in ((r - width * 0.5, y0), (r + width * 0.5, y0), (r + width * 0.5, y1), (r - width * 0.5, y1)):
            verts.append((rr * c, y, rr * s))
    for i in range(n):
        a, b = 4 * i, 4 * (i + 1)
        for k in range(4):
            k2 = (k + 1) % 4
            faces.append((a + k, a + k2, b + k2, b + k))
    faces.append((0, 1, 2, 3))
    e = 4 * n
    faces.append((e + 3, e + 2, e + 1, e))
    return verts, faces


# ---- 渐开线齿廓 (与 mod_clocktower_gears.gear_profile 逐点一致) --------------
def _inv(a: float) -> float:
    return math.tan(a) - a


def gear_radii(teeth: int, module: float):
    rp = module * teeth / 2.0
    return rp, rp + ADDENDUM_K * module, rp - DEDENDUM_K * module


def gear_profile(teeth: int, module: float, flank_pts: int = 4):
    """返回 [(angle, radius), ...], 角度递增; 每齿齿中心位于 2πk/N。"""
    rp, ra, rf = gear_radii(teeth, module)
    rb = rp * math.cos(PRESSURE_ANGLE)
    s = math.pi * module / 2.0 - BACKLASH_K * module
    half_pitch = math.pi / teeth
    th_p = s / (2.0 * rp)
    inv0 = _inv(PRESSURE_ANGLE)

    def th(r: float) -> float:
        if r <= rb:
            return th_p + inv0
        return th_p + inv0 - _inv(math.acos(rb / r))

    th_root = (th_p + inv0) * ROOT_FILLET_K
    th_tip = th(ra)
    one = [(-half_pitch, rf), (-0.5 * (half_pitch + th_root), rf), (-th_root, rf), (-th(rb), rb)]
    for i in range(1, flank_pts + 1):
        r = rb + (ra - rb) * i / flank_pts
        one.append((-th(r), r))
    one.append((th_tip, ra))
    for i in range(flank_pts - 1, 0, -1):
        r = rb + (ra - rb) * i / flank_pts
        one.append((th(r), r))
    one.append((th(rb), rb))
    one.append((th_root, rf))
    one.append((0.5 * (half_pitch + th_root), rf))
    pts = []
    for k in range(teeth):
        c = 2.0 * math.pi * k / teeth
        for a, r in one:
            pts.append((c + a, r))
    return pts


def prim_gear_rim(teeth, module, r_in, y0, y1, cham, center=(0.0, 0.0)):
    """带倒角的齿圈 (XZ 平面齿廓, 轴向 Y), 闭合实体。"""
    prof = gear_profile(teeth, module)
    per = len(prof) // teeth
    outer = [(r * math.cos(a), r * math.sin(a)) for a, r in prof]
    inset = [((r - cham) * math.cos(a), (r - cham) * math.sin(a)) for a, r in prof]
    inner = []
    for k in range(teeth):
        c = 2.0 * math.pi * k / teeth
        for j in range(per):
            a = c + (j / (per - 1) - 0.5) * (2.0 * math.pi / teeth)
            inner.append((r_in * math.cos(a), r_in * math.sin(a)))
    n = len(outer)
    cx, cz = center
    v = ([(x + cx, y0, z + cz) for x, z in inset] + [(x + cx, y0 + cham, z + cz) for x, z in outer]
         + [(x + cx, y1 - cham, z + cz) for x, z in outer] + [(x + cx, y1, z + cz) for x, z in inset]
         + [(x + cx, y0, z + cz) for x, z in inner] + [(x + cx, y1, z + cz) for x, z in inner])
    f = []
    for i in range(n):
        j = (i + 1) % n
        f.append((i, j, 4 * n + j, 4 * n + i))
        f.append((3 * n + i, 5 * n + i, 5 * n + j, 3 * n + j))
        f.append((i, n + i, n + j, j))
        f.append((n + i, 2 * n + i, 2 * n + j, n + j))
        f.append((2 * n + i, 3 * n + i, 3 * n + j, 2 * n + j))
        f.append((4 * n + i, 4 * n + j, 5 * n + j, 5 * n + i))
    return v, f


def prim_gear_disc(teeth, module, thickness, center=(0.0, 0.0), y0=0.0, hub_r=None, hub_h=0.004):
    """实心小齿轮 (胸腔微齿轮): 齿廓圆盘 + 凸起轮毂。"""
    prof = gear_profile(teeth, module, flank_pts=3)
    outer = [(r * math.cos(a), r * math.sin(a)) for a, r in prof]
    n = len(outer)
    cx, cz = center
    y1 = y0 + thickness
    v = [(x + cx, y0, z + cz) for x, z in outer] + [(x + cx, y1, z + cz) for x, z in outer]
    v += [(cx, y0, cz), (cx, y1, cz)]
    f = []
    c0, c1 = 2 * n, 2 * n + 1
    for i in range(n):
        j = (i + 1) % n
        f.append((i, j, n + j, n + i))
        f.append((c0, j, i))
        f.append((c1, n + i, n + j))
    if hub_r is None:
        hub_r = 0.34 * (module * teeth / 2.0)
    hv, hf = prim_y_lathe([(0.0, y1 - 0.001), (hub_r, y1 - 0.001), (hub_r, y1 + hub_h),
                           (hub_r * 0.8, y1 + hub_h + 0.001), (0.0, y1 + hub_h + 0.001)],
                          segments=14, center=center)
    return v + hv, f + [tuple(i + len(v) for i in fc) for fc in hf]


def prim_prism_xz(poly, y0, y1, center=(0.0, 0.0)):
    """XZ 平面多边形沿 Y 拉伸 (闭合棱柱)。poly: [(x, z), ...] 逆时针。"""
    n = len(poly)
    cx, cz = center
    v = [(x + cx, y0, z + cz) for x, z in poly] + [(x + cx, y1, z + cz) for x, z in poly]
    f = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    f.append(tuple(range(n - 1, -1, -1)))
    f.append(tuple(range(n, 2 * n)))
    return v, f


def _mirror_x(vf):
    verts, faces = vf
    return [(-x, y, z) for x, y, z in verts], [tuple(reversed(fc)) for fc in faces]


class _MB:
    """网格累加器: 每个基元单独做外法线重算 (闭合流形), 支持逐面材质槽。"""

    def __init__(self):
        self.v, self.f, self.m = [], [], []

    def add(self, vf, mat=0, flip=False):
        verts, faces = vf
        bm = bmesh.new()
        bv = [bm.verts.new(p) for p in verts]
        for fc in faces:
            try:
                bm.faces.new([bv[i] for i in fc])
            except ValueError:
                pass
        bm.normal_update()
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.verts.index_update()
        out = [tuple(vv.index for vv in fc.verts) for fc in bm.faces]
        bm.free()
        if flip:
            out = [tuple(reversed(fc)) for fc in out]
        off = len(self.v)
        self.v.extend(tuple(p) for p in verts)
        self.f.extend(tuple(i + off for i in fc) for fc in out)
        self.m.extend([mat] * len(out))
        return self

    def add_mirrored(self, vf, mat=0):
        return self.add(_mirror_x(vf), mat)


# ===========================================================================
# 2. 材质 (anime_npr_kit 三阶赛璐璐 + 程序化铜绿 / 磨亮边 / 气刷柔光 / 心脏暖光)
# ===========================================================================
def _lin(rgb, a=1.0):
    r, g, b = NPR.srgb_to_linear(rgb)
    return (r, g, b, a)


def _node(nt, type_, loc=(0.0, 0.0), **props):
    n = nt.nodes.new(type_)
    n.location = loc
    for k, v in props.items():
        setattr(n, k, v)
    return n


def _set(nt, sock, val):
    if val is None:
        return
    if isinstance(val, (int, float)):
        sock.default_value = float(val)
    elif isinstance(val, (tuple, list)):
        sock.default_value = tuple(float(c) for c in val)
    else:
        nt.links.new(val, sock)


def _math(nt, op, a, b=None, c=None, clamp=False):
    n = _node(nt, "ShaderNodeMath", operation=op, use_clamp=clamp)
    for i, v in enumerate((a, b, c)):
        _set(nt, n.inputs[i], v)
    return n.outputs[0]


def _vmath(nt, op, a, b=None):
    n = _node(nt, "ShaderNodeVectorMath", operation=op)
    _set(nt, n.inputs[0], a)
    if b is not None:
        _set(nt, n.inputs[1], b)
    return n.outputs["Value"] if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else n.outputs["Vector"]


def _mixc(nt, fac, a, b, blend="MIX"):
    n = _node(nt, "ShaderNodeMix", data_type="RGBA", blend_type=blend)
    _set(nt, n.inputs["Factor"], fac)
    _set(nt, n.inputs["A"], a)
    _set(nt, n.inputs["B"], b)
    return n.outputs["Result"]


def _maprange(nt, val, fmin, fmax, tmin=0.0, tmax=1.0, interp="LINEAR"):
    n = _node(nt, "ShaderNodeMapRange", interpolation_type=interp, clamp=True)
    _set(nt, n.inputs["Value"], val)
    n.inputs["From Min"].default_value = fmin
    n.inputs["From Max"].default_value = fmax
    n.inputs["To Min"].default_value = tmin
    n.inputs["To Max"].default_value = tmax
    return n.outputs["Result"]


def _find(nodes, type_):
    for n in nodes:
        if n.type == type_:
            return n
    raise RuntimeError(f"anime_npr_kit 节点缺失: {type_}")


def _ctrl_group():
    """Robot_Controls: 零 Driver 的全局控制量 (eye_power / heart_glow / heart_pos / chest_pos)。"""
    ng = bpy.data.node_groups.get("Robot_Controls")
    if ng is not None:
        return ng
    ng = bpy.data.node_groups.new("Robot_Controls", "ShaderNodeTree")
    for nm, st in (("eye_power", "NodeSocketFloat"), ("heart_glow", "NodeSocketFloat"),
                   ("heart_pos", "NodeSocketVector"), ("chest_pos", "NodeSocketVector")):
        ng.interface.new_socket(nm, in_out="OUTPUT", socket_type=st)
    out = ng.nodes.new("NodeGroupOutput")
    out.location = (400, 0)
    for nm, val, y in (("eye_power", 1.0, 200), ("heart_glow", 1.0, 0)):
        n = ng.nodes.new("ShaderNodeValue")
        n.name = nm
        n.label = nm
        n.outputs[0].default_value = val
        n.location = (0, y)
        ng.links.new(n.outputs[0], out.inputs[nm])
    for nm, vec, y in (("heart_pos", HEART_REST, -200), ("chest_pos", (0.0, 0.0, Z_CHEST), -400)):
        n = ng.nodes.new("ShaderNodeCombineXYZ")
        n.name = nm
        n.label = nm
        n.location = (0, y)
        for i in range(3):
            n.inputs[i].default_value = vec[i]
        ng.links.new(n.outputs[0], out.inputs[nm])
    return ng


def _cavity_group():
    """胸腔内衬 / 舷窗 / 微齿轮的暖光量 = heart_glow × 心脏与胸腔的邻近度。"""
    ng = bpy.data.node_groups.get("Robot_CavityGlow")
    if ng is not None:
        return ng
    ng = bpy.data.node_groups.new("Robot_CavityGlow", "ShaderNodeTree")
    for nm, st in (("heart_glow", "NodeSocketFloat"), ("heart_pos", "NodeSocketVector"),
                   ("chest_pos", "NodeSocketVector")):
        ng.interface.new_socket(nm, in_out="INPUT", socket_type=st)
    ng.interface.new_socket("cavity_glow", in_out="OUTPUT", socket_type="NodeSocketFloat")
    gi = ng.nodes.new("NodeGroupInput")
    gi.location = (-400, 0)
    go = ng.nodes.new("NodeGroupOutput")
    go.location = (400, 0)
    dist = _vmath(ng, "DISTANCE", gi.outputs["heart_pos"], gi.outputs["chest_pos"])
    near = _maprange(ng, dist, 0.34, 0.95, 1.0, 0.0, "SMOOTHSTEP")
    mul = _math(ng, "MULTIPLY", near, gi.outputs["heart_glow"])
    ng.links.new(mul, go.inputs["cavity_glow"])
    return ng


# 材质配置表 (sRGB 颜色)
_CFG = {
    "body": dict(                       # 做旧黄铜 + 斑驳铜绿 (机身大壳)
        base=PAL["brass_warm"], edge=(0.97, 0.82, 0.50), shadow=PAL["brass_shadow"], high=(1.00, 0.84, 0.52),
        v_base=(0.34, 0.53, 0.47), v_shadow=PAL["teal_shadow"], v_high=(0.50, 0.74, 0.66),
        edge_hi=(1.00, 0.95, 0.74), rim=(1.00, 0.90, 0.62), thr=0.565, noise_scale=13.0, wear=0.85,
        highlight_threshold=0.93, glow_gain=0.80, glow_range=0.85),
    "polish": dict(                     # 抛光黄铜 (镜圈 / 关节 / 铰链 / 手指)
        base=(0.82, 0.62, 0.32), edge=(0.98, 0.86, 0.56), shadow=(0.30, 0.27, 0.45), high=(1.00, 0.88, 0.58),
        v_base=(0.34, 0.53, 0.47), v_shadow=PAL["teal_shadow"], v_high=(0.52, 0.76, 0.68),
        edge_hi=(1.00, 0.96, 0.78), rim=(1.00, 0.92, 0.66), thr=0.640, noise_scale=18.0, wear=0.9,
        highlight_threshold=0.92, glow_gain=0.80, glow_range=0.85),
    "iron": dict(                       # 深铁 (靴底)
        base=PAL["iron_dark"], edge=(0.52, 0.57, 0.68), shadow=(0.10, 0.12, 0.22), high=(0.48, 0.54, 0.66),
        edge_hi=(0.66, 0.72, 0.82), rim=(0.80, 0.88, 1.00), rim_strength=0.45, wear=0.7,
        glow_gain=0.55, glow_range=0.80),
    "lining": dict(                     # 胸腔内衬 (深靛青铜 + 暖光)
        base=(0.24, 0.20, 0.26), edge=(0.42, 0.34, 0.36), shadow=(0.09, 0.09, 0.18), high=(0.46, 0.36, 0.34),
        edge_hi=(0.60, 0.48, 0.40), rim=(1.00, 0.82, 0.50), rim_strength=0.35, wear=0.6,
        cavity_gain=0.55, glow_gain=0.6, glow_range=0.6),
    "micro": dict(                      # 胸腔微齿轮
        base=PAL["bronze_dark"], edge=(0.90, 0.72, 0.42), shadow=(0.22, 0.19, 0.36), high=(1.00, 0.86, 0.56),
        edge_hi=(1.00, 0.94, 0.70), rim=(1.00, 0.90, 0.62), wear=0.8,
        cavity_gain=0.70, glow_gain=0.5, glow_range=0.5),
    "gold": dict(                       # 金色心脏齿轮
        base=PAL["heart_gold"], edge=(1.00, 0.93, 0.62), shadow=(0.66, 0.40, 0.16), high=(1.00, 0.96, 0.74),
        edge_hi=(1.00, 0.99, 0.86), rim=(1.00, 0.97, 0.82), rim_strength=0.7, wear=0.9,
        gold=True, glow_gain=0.0),
}


def _make_cel(name, cfg, ctrl, cav):
    """复用 anime_npr_kit.apply_toon_shader 的三阶赛璐璐树, 再注入程序化颜色与气刷层。"""
    mat = bpy.data.materials.new(name)
    NPR.apply_toon_shader(
        mat, base_color=cfg["base"], shadow_tint=(1.0, 1.0, 1.0), rim_color=cfg.get("rim", (1.0, 0.9, 0.62)),
        rim_width=cfg.get("rim_width", 0.14), rim_strength=cfg.get("rim_strength", 0.6),
        shadow_threshold=cfg.get("shadow_threshold", 0.42), highlight_threshold=cfg.get("highlight_threshold", 0.86),
        highlight_boost=1.0, hatch_amount=0.0, key_light_dir=tuple(KEY_LIGHT_DIR),
        engine="cycles", preserve_texture=False)
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    rgb = _find(N, "RGB")
    hsv = _find(N, "HUE_SAT")
    mul = next(n for n in N if n.type == "MIX" and n.blend_type == "MULTIPLY")
    emit = _find(N, "EMISSION")
    key_node = next(n for n in N if n.type == "VECT_MATH" and n.operation == "DOT_PRODUCT")

    tc = _node(nt, "ShaderNodeTexCoord", (-1700, 300))
    geo = _node(nt, "ShaderNodeNewGeometry", (-1700, -200))
    g = _node(nt, "ShaderNodeGroup", (-1700, -600))
    g.node_tree = ctrl

    # ---- 程序化铜绿斑块 (3D 噪声, 硬边) ----
    base, shad, high = _lin(cfg["base"]), _lin(cfg["shadow"]), _lin(cfg["high"])
    if cfg.get("v_base"):
        n1 = _node(nt, "ShaderNodeTexNoise", (-1500, 400))
        n1.inputs["Scale"].default_value = cfg.get("noise_scale", 11.0)
        n1.inputs["Detail"].default_value = 3.0
        n1.inputs["Roughness"].default_value = 0.55
        n1.inputs["Distortion"].default_value = 0.45
        L.new(tc.outputs["Object"], n1.inputs["Vector"])
        n2 = _node(nt, "ShaderNodeTexNoise", (-1500, 120))
        n2.inputs["Scale"].default_value = cfg.get("noise_scale", 11.0) * 4.3
        n2.inputs["Detail"].default_value = 2.0
        L.new(tc.outputs["Object"], n2.inputs["Vector"])
        d = _math(nt, "SUBTRACT", n1.outputs[0], cfg.get("thr", 0.55))
        j = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", n2.outputs[0], 0.5), 0.11)
        mask = _maprange(nt, _math(nt, "ADD", d, j), 0.0, 0.014)
        base = _mixc(nt, mask, base, _lin(cfg["v_base"]))
        shad = _mixc(nt, mask, shad, _lin(cfg["v_shadow"]))
        high = _mixc(nt, mask, high, _lin(cfg["v_high"]))

    # ---- 棱边磨亮黄铜 (Bevel 法线差 → 硬边磨损) ----
    bev = _node(nt, "ShaderNodeBevel", (-1500, -180), samples=4)
    bev.inputs["Radius"].default_value = cfg.get("wear_radius", 0.007)
    edge = _maprange(nt, _vmath(nt, "DOT_PRODUCT", bev.outputs[0], geo.outputs["Normal"]), 0.995, 0.88)
    wn = _node(nt, "ShaderNodeTexNoise", (-1500, -420))
    wn.inputs["Scale"].default_value = 24.0
    wn.inputs["Detail"].default_value = 1.0
    L.new(tc.outputs["Object"], wn.inputs["Vector"])
    wear = _math(nt, "MULTIPLY", edge, _maprange(nt, wn.outputs[0], 0.36, 0.62, 0.2, 1.0))
    wear = _math(nt, "MULTIPLY", wear, cfg.get("wear", 0.85))
    base = _mixc(nt, wear, base, _lin(cfg["edge"]))
    high = _mixc(nt, wear, high, _lin(cfg["edge_hi"]))

    # ---- 注入 kit 赛璐璐树: 基础色 / 阴影色 / 高光色 ----
    for l in list(rgb.outputs[0].links):
        L.new(base, l.to_socket)
    for l in list(hsv.inputs["Color"].links):
        L.remove(l)
    L.new(high, hsv.inputs["Color"])
    hsv.inputs["Saturation"].default_value = 1.0
    hsv.inputs["Value"].default_value = 1.0
    for l in list(mul.inputs["A"].links):
        L.remove(l)
    _set(nt, mul.inputs["A"], shad)
    mul.inputs["B"].default_value = (1.0, 1.0, 1.0, 1.0)
    mul.inputs["Factor"].default_value = 1.0

    # ---- 气刷柔光层 (插在最终颜色与 Emission 之间) ----
    cur = emit.inputs["Color"].links[0].from_socket
    kd = _vmath(nt, "DOT_PRODUCT", geo.outputs["Normal"], tuple(KEY_LIGHT_DIR))
    soft = _maprange(nt, kd, -0.2, 1.0, 0.0, 1.0, "SMOOTHSTEP")
    cur = _mixc(nt, _math(nt, "MULTIPLY", soft, 0.10), cur, _lin((1.00, 0.92, 0.74)))
    sep = _node(nt, "ShaderNodeSeparateXYZ", (-1400, -700))
    L.new(geo.outputs["Normal"], sep.inputs[0])
    sky = _maprange(nt, sep.outputs["Z"], 0.35, 1.0, 0.0, 0.10, "SMOOTHSTEP")
    cur = _mixc(nt, sky, cur, _lin((0.78, 0.88, 1.00)))
    low = _maprange(nt, sep.outputs["Z"], 0.15, -1.0, 0.0, 0.14, "SMOOTHSTEP")
    cur = _mixc(nt, low, cur, _lin((0.10, 0.10, 0.22)))

    if cfg.get("glow_gain", 0.0) > 0.0:      # 心脏暖光 (按距离 / 朝向的 airbrush 泛光)
        lv = _vmath(nt, "SUBTRACT", g.outputs["heart_pos"], geo.outputs["Position"])
        dist = _vmath(nt, "LENGTH", lv)
        ndl = _vmath(nt, "DOT_PRODUCT", geo.outputs["Normal"], _vmath(nt, "NORMALIZE", lv))
        wrap = _maprange(nt, ndl, -0.55, 0.95, 0.0, 1.0, "SMOOTHSTEP")
        fall = _maprange(nt, dist, 0.03, cfg["glow_range"], 1.0, 0.0, "SMOOTHSTEP")
        gl = _math(nt, "MULTIPLY", _math(nt, "MULTIPLY", wrap, fall),
                   _math(nt, "MULTIPLY", g.outputs["heart_glow"], cfg["glow_gain"]))
        cur = _mixc(nt, gl, cur, _lin((1.00, 0.80, 0.42)))

    if cfg.get("cavity_gain", 0.0) > 0.0:    # 胸腔暖光
        cg = _node(nt, "ShaderNodeGroup", (-1400, -900))
        cg.node_tree = cav
        L.new(g.outputs["heart_glow"], cg.inputs["heart_glow"])
        L.new(g.outputs["heart_pos"], cg.inputs["heart_pos"])
        L.new(g.outputs["chest_pos"], cg.inputs["chest_pos"])
        cur = _mixc(nt, _math(nt, "MULTIPLY", cg.outputs["cavity_glow"], cfg["cavity_gain"]),
                    cur, _lin((1.00, 0.74, 0.34)))

    if cfg.get("gold"):                      # 金色心脏: 自发光强度随 heart_glow
        cur = _mixc(nt, _math(nt, "MULTIPLY", g.outputs["heart_glow"], 0.15), cur, _lin((1.00, 0.88, 0.50)))
        L.new(_math(nt, "MULTIPLY_ADD", g.outputs["heart_glow"], 0.25, 0.85), emit.inputs["Strength"])
    else:
        mat.cycles.emission_sampling = "NONE"
    L.new(cur, emit.inputs["Color"])
    return mat, key_node


def _make_lens(ctrl):
    """暖白 / 琥珀自发光球面镜片: 亮度由 Value 节点 eye_power 控制 (零 Driver)。"""
    mat = bpy.data.materials.new("MAT_Robot_EyeLens")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = _node(nt, "ShaderNodeOutputMaterial", (700, 0))
    g = _node(nt, "ShaderNodeGroup", (-700, 200))
    g.node_tree = ctrl
    lw = _node(nt, "ShaderNodeLayerWeight", (-700, -100))
    lw.inputs["Blend"].default_value = 0.5
    on = _mixc(nt, _maprange(nt, lw.outputs["Facing"], 0.12, 0.88), _lin((1.00, 0.96, 0.84)), _lin((1.00, 0.70, 0.26)))
    off = _mixc(nt, _maprange(nt, lw.outputs["Facing"], 0.15, 0.9), _lin((0.24, 0.18, 0.16)), _lin((0.07, 0.06, 0.10)))
    col = _mixc(nt, g.outputs["eye_power"], off, on)
    emit = _node(nt, "ShaderNodeEmission", (300, 100))
    L.new(col, emit.inputs["Color"])
    L.new(_math(nt, "MULTIPLY_ADD", g.outputs["eye_power"], 0.95, 0.25), emit.inputs["Strength"])
    diff = _node(nt, "ShaderNodeBsdfDiffuse", (300, -100))
    L.new(col, diff.inputs["Color"])
    lp = _node(nt, "ShaderNodeLightPath", (300, 300))
    mix = _node(nt, "ShaderNodeMixShader", (500, 0))
    L.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    L.new(diff.outputs[0], mix.inputs[1])
    L.new(emit.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    mat.cycles.emission_sampling = "NONE"
    return mat


def _make_core(ctrl):
    """心脏中心璀璨金白发条核心 (纯自发光, 强度随 heart_glow)。"""
    mat = bpy.data.materials.new("MAT_Robot_HeartCore")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = _node(nt, "ShaderNodeOutputMaterial", (500, 0))
    g = _node(nt, "ShaderNodeGroup", (-400, 0))
    g.node_tree = ctrl
    emit = _node(nt, "ShaderNodeEmission", (200, 0))
    emit.inputs["Color"].default_value = _lin((1.00, 0.93, 0.70))
    L.new(_math(nt, "MULTIPLY_ADD", g.outputs["heart_glow"], 2.4, 0.35), emit.inputs["Strength"])
    L.new(emit.outputs[0], out.inputs["Surface"])
    return mat


def _make_glass(ctrl, cav):
    """胸舱门小舷窗: 透出心脏暖光 (cavity_glow)。"""
    mat = bpy.data.materials.new("MAT_Robot_HatchGlass")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = _node(nt, "ShaderNodeOutputMaterial", (700, 0))
    g = _node(nt, "ShaderNodeGroup", (-700, 100))
    g.node_tree = ctrl
    cg = _node(nt, "ShaderNodeGroup", (-500, -100))
    cg.node_tree = cav
    L.new(g.outputs["heart_glow"], cg.inputs["heart_glow"])
    L.new(g.outputs["heart_pos"], cg.inputs["heart_pos"])
    L.new(g.outputs["chest_pos"], cg.inputs["chest_pos"])
    lw = _node(nt, "ShaderNodeLayerWeight", (-700, -300))
    lw.inputs["Blend"].default_value = 0.45
    warm = _mixc(nt, _maprange(nt, lw.outputs["Facing"], 0.1, 0.9), _lin((1.00, 0.90, 0.62)), _lin((1.00, 0.66, 0.24)))
    col = _mixc(nt, cg.outputs["cavity_glow"], _lin((0.13, 0.11, 0.15)), warm)
    emit = _node(nt, "ShaderNodeEmission", (300, 0))
    L.new(col, emit.inputs["Color"])
    L.new(_math(nt, "MULTIPLY_ADD", cg.outputs["cavity_glow"], 0.85, 0.30), emit.inputs["Strength"])
    diff = _node(nt, "ShaderNodeBsdfDiffuse", (300, -200))
    L.new(col, diff.inputs["Color"])
    lp = _node(nt, "ShaderNodeLightPath", (300, 250))
    mix = _node(nt, "ShaderNodeMixShader", (500, 0))
    L.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    L.new(diff.outputs[0], mix.inputs[1])
    L.new(emit.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    mat.cycles.emission_sampling = "NONE"
    return mat


def _build_materials(ctrl, cav):
    mats, key_nodes = {}, []
    for key in ("body", "polish", "iron", "lining", "micro", "gold"):
        m, kn = _make_cel("MAT_Robot_" + key.capitalize(), _CFG[key], ctrl, cav)
        mats[key] = m
        key_nodes.append(kn)
    mats["lens"] = _make_lens(ctrl)
    mats["core"] = _make_core(ctrl)
    mats["glass"] = _make_glass(ctrl, cav)
    return mats, key_nodes


# ===========================================================================
# 3. 骨架 (纯 FK, 零 Driver / 零 STRETCH_TO)
# ===========================================================================
def _bones_spec():
    B = []   # (name, head, tail, parent, connect, roll_z)

    def bone(name, head, tail, parent=None, connect=False, roll_z=(0.0, -1.0, 0.0)):
        B.append((name, tuple(head), tuple(tail), parent, connect, roll_z))

    bone("Root", (0, 0, 0), (0, 0, 0.10))
    bone("Pelvis", (0, 0, TORSO_Z0), (0, 0, 0.50), "Root")
    bone("Torso", (0, 0, 0.50), (0, 0, TORSO_Z1), "Pelvis")
    bone("Neck", (0, 0, 0.795), (0, 0, 0.838), "Torso")
    bone("Head", (0, 0, 0.838), (0, 0, H_TOTAL), "Neck")
    bone("ChestHatch", HINGE, (HINGE.x - 0.09, HINGE.y, HINGE.z), "Torso")
    for s, sg in (("R", 1.0), ("L", -1.0)):
        m = (lambda v, sg=sg: Vector((v[0] * sg, v[1], v[2])))
        ec = m(EYE_C)
        x_e, _fwd, _up = _eye_axes(sg)
        bone(f"Eyelid_{s}", ec, ec - x_e * 0.04, "Head", False, (0, 0, 1))
        bone(f"EyelidLow_{s}", ec, ec + x_e * 0.04, "Head", False, (0, 0, 1))
        bone(f"Shoulder_{s}", m((0.175, 0.0, 0.735)), m(SH), "Torso", False, (0, 0, 1))
        bone(f"UpperArm_{s}", m(SH), m(EL), f"Shoulder_{s}", True, (0, 1, 0))
        bone(f"Forearm_{s}", m(EL), m(WR), f"UpperArm_{s}", True, (0, 1, 0))
        bone(f"Hand_{s}", m(WR), m(KN), f"Forearm_{s}", True, (0, 1, 0))
        bone(f"Fingers_{s}", m(KN), m(FM), f"Hand_{s}", True, (-sg, 0, 0))
        bone(f"FingerTip_{s}", m(FM), m(FT), f"Fingers_{s}", True, (-sg, 0, 0))
        bone(f"Thumb_{s}", m(TH0), m(TH1), f"Hand_{s}", False, (-sg, 0, 0))
        bone(f"Thigh_{s}", m(HIP), m(KNEE), "Pelvis", False, (0, 1, 0))
        bone(f"Shin_{s}", m(KNEE), m(ANK), f"Thigh_{s}", True, (0, 1, 0))
        bone(f"Foot_{s}", m(ANK), m(TOE), f"Shin_{s}", True, (0, 0, 1))
    return B


def _build_rig(coll):
    arm = bpy.data.armatures.new("Robot_Rig")
    rig = bpy.data.objects.new("Robot_Rig", arm)
    coll.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones
    for name, head, tail, parent, connect, roll_z in _bones_spec():
        b = eb.new(name)
        b.head = head
        b.tail = tail
        if parent:
            b.parent = eb[parent]
            b.use_connect = connect
        b.align_roll(Vector(roll_z))
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.select_set(False)
    for pb in rig.pose.bones:
        pb.rotation_mode = "XYZ"
    arm.display_type = "STICK"
    rig.show_in_front = True
    return rig


def _parent_to_bone(ob, rig, bone_name):
    """BONE 父级 (零蒙皮): 保持世界静止姿态, 且物体 location 仍等于静止世界坐标。"""
    bone = rig.data.bones[bone_name]
    pm = rig.matrix_world @ bone.matrix_local @ Matrix.Translation((0.0, bone.length, 0.0))
    basis = Matrix.Translation(ob.location) @ ob.rotation_euler.to_matrix().to_4x4()
    ob.parent = rig
    ob.parent_type = "BONE"
    ob.parent_bone = bone_name
    ob.matrix_parent_inverse = pm.inverted()
    ob.matrix_basis = basis


# ===========================================================================
# 4. 部件几何
# ===========================================================================
def _head_profile(n=28):
    pts = []
    for i in range(n + 1):
        th = -math.pi * 0.5 + math.pi * i / n
        c, s = math.cos(th), math.sin(th)
        r = HEAD_RX * c
        z = HEAD_C.z + (HEAD_RZ_TOP if s >= 0 else HEAD_RZ_BOT) * s
        if s < 0:
            z = max(z, HEAD_C.z - HEAD_RZ_BOT)
            r *= 1.0 + 0.03 * math.exp(-((z - 0.862) / 0.014) ** 2)     # 翻边
        pts.append((r, z))
    pts[0] = (0.0, pts[0][1])
    pts[-1] = (0.0, pts[-1][1])
    return pts


def _head_r_at(z):
    """头部外壳在高度 z 的半径 (线性插值 _head_profile)。"""
    pts = _head_profile(30)
    for (r0, z0), (r1, z1) in zip(pts[:-1], pts[1:]):
        if z0 <= z <= z1 and z1 > z0:
            return r0 + (r1 - r0) * (z - z0) / (z1 - z0)
    return pts[-1][0]


def _head_surface(phi):
    """头部椭球在 XZ 平面 (y = 0) 经线上的点与外法线。"""
    c, s = math.cos(phi), math.sin(phi)
    rz = HEAD_RZ_TOP if s >= 0 else HEAD_RZ_BOT
    p = Vector((HEAD_RX * c, 0.0, HEAD_C.z + rz * s))
    n = Vector((c / HEAD_RX, 0.0, s / rz)).normalized()
    return p, n


def _part(name, mb, bone, mats, outline=True, origin=None, sharp=40.0, hull_keep=None):
    """hull_keep(normal, center) -> bool: 仅保留满足条件的面的描边外壳 (镂空件防止背面外壳从孔洞透出)。"""
    return {"name": name, "mb": mb, "bone": bone, "mats": mats, "outline": outline,
            "origin": origin, "sharp": sharp, "hull_keep": hull_keep}


def _build_head_parts():
    parts = []
    # --- 圆顶头盔 + 顶盖 ---
    mb = _MB()
    mb.add(prim_revolve(_head_profile(30), 48))
    mb.add(prim_revolve([(0.0, 1.104), (0.043, 1.104), (0.043, 1.1165), (0.036, H_TOTAL), (0.0, H_TOTAL)], 24))
    parts.append(_part("Head_Shell", mb, "Head", ["body"], origin=(0, 0, HEAD_C.z)))

    # --- 顶缝带 + 铆钉 ---
    path, normals = [], []
    for k in range(41):
        phi = math.radians(-13.0 + 206.0 * k / 40.0)
        p, n = _head_surface(phi)
        path.append(p)
        normals.append(n)
    mb = _MB()
    mb.add(prim_sweep_rect(path, normals, (0, 1, 0), 0.020, 0.0030))
    parts.append(_part("Head_SeamBand", mb, "Head", ["polish"], origin=(0, 0, HEAD_C.z)))
    mb = _MB()
    for k in range(13):
        phi = math.radians(8.0 + 164.0 * k / 12.0)
        if abs(math.degrees(phi) - 90.0) < 22.0:               # 顶盖下方不布铆钉 (保证总高严格 1.12)
            continue
        p, n = _head_surface(phi)
        mb.add(prim_rivet(p + n * 0.0028, n, 0.0058))
    for k in range(18):                                  # 翻边一圈铆钉
        a = 2.0 * math.pi * (k + 0.5) / 18.0
        rr = _head_r_at(0.862) - 0.0008
        c, s = math.cos(a), math.sin(a)
        mb.add(prim_rivet((rr * c, rr * s, 0.862), (c, s, -0.25), 0.0052))
    parts.append(_part("Head_Rivets", mb, "Head", ["polish"], outline=False, origin=(0, 0, HEAD_C.z)))

    # --- 耳盖 ---
    ear = prim_revolve([(0.0, 0.0), (0.050, 0.0), (0.050, 0.022), (0.045, 0.029), (0.034, 0.029),
                        (0.031, 0.035), (0.015, 0.035), (0.012, 0.039), (0.0, 0.039)], 28)
    M = Matrix.Translation((0.158, 0.0, 0.925)) @ _basis_from_z((1, 0, 0)).to_4x4()
    ear = _xf(ear[0], M), ear[1]
    for s, sg in (("R", 1.0), ("L", -1.0)):
        mb = _MB()
        mb.add(ear if sg > 0 else _mirror_x(ear))
        parts.append(_part(f"Ear_{s}", mb, "Head", ["polish"], origin=(sg * 0.158, 0, 0.925)))

    # --- 双眼: 黄铜镜圈 + 发光镜片 + 上下半月形机械眼睑 ---
    Rx = Matrix.Rotation(-math.pi * 0.5, 4, "X")            # 旋转体轴 Z → 局部 Y
    cap = EYE_CAP_DEG * math.pi / 180.0
    lens_prof = [(0.0, EYE_R_LENS)]
    for k in range(1, 6):
        ph = cap * k / 5.0
        lens_prof.append((EYE_R_LENS * math.sin(ph), EYE_R_LENS * math.cos(ph)))
    lens_prof += [(0.0475, 0.020), (0.0475, 0.006), (0.0, 0.006)]
    rim_prof = [(0.047, -0.004), (0.062, -0.004), (0.064, 0.030), (0.061, 0.048), (0.054, 0.054), (0.047, 0.050)]
    for s, sg in (("R", 1.0), ("L", -1.0)):
        x_e, fwd, up = _eye_axes(sg)
        ec = Vector((sg * EYE_C.x, EYE_C.y, EYE_C.z))
        M_eye = Matrix((x_e, fwd, up)).transposed().to_4x4()
        M_eye.translation = ec
        mb = _MB()
        v, f = prim_revolve(rim_prof, 32, closed=True)
        mb.add((_xf(_xf(v, Rx), M_eye), f), 0)
        parts.append(_part(f"Eye_Rim_{s}", mb, "Head", ["polish"], origin=tuple(ec)))
        mb = _MB()
        v, f = prim_revolve(lens_prof, 32)
        mb.add((_xf(_xf(v, Rx), M_eye), f), 0)
        parts.append(_part(f"Eye_Lens_{s}", mb, "Head", ["lens"], origin=tuple(ec), sharp=60.0))
        # 上眼睑 (半圆球壳, 静止 = 全开藏在镜圈内), 绕眼部局部 X 轴下旋闭合
        n_up = Vector((0.0, -math.sin(cap), math.cos(cap)))
        n_low = Vector((0.0, -math.sin(cap), -math.cos(cap)))     # 静止 = 全开 (藏在镜圈下缘)
        for nm, nvec, rad, bone in (("Eyelid_Upper", n_up, EYE_R_LID_UP, f"Eyelid_{s}"),
                                    ("Eyelid_Lower", n_low, EYE_R_LID_LOW, f"EyelidLow_{s}")):
            v, f = prim_hemisphere(rad, 28, 8)
            M = M_eye @ _basis_from_z(nvec, (1, 0, 0)).to_4x4()
            mb = _MB()
            mb.add((_xf(v, M), f), 0)
            parts.append(_part(f"{nm}_{s}", mb, bone, ["polish"], origin=tuple(ec), sharp=50.0))

    # --- 颈环 ---
    mb = _MB()
    mb.add(prim_revolve([(0.0, 0.790), (0.088, 0.790), (0.088, 0.806), (0.066, 0.810), (0.066, 0.824),
                         (0.082, 0.828), (0.082, 0.842), (0.0, 0.842)], 32))
    parts.append(_part("Neck_Rings", mb, "Neck", ["polish"], origin=(0, 0, 0.795)))
    return parts


_TORSO_OUT = [(0.0, 0.440), (0.100, 0.441), (0.150, 0.447), (0.178, 0.462), (0.194, 0.488), (0.203, 0.525),
              (0.207, 0.565), (0.208, 0.630), (0.206, 0.690), (0.199, 0.730), (0.187, 0.760), (0.168, 0.782),
              (0.140, 0.795), (0.090, 0.800), (0.0, 0.800)]
_TORSO_IN = [(0.0, 0.452), (0.090, 0.453), (0.135, 0.458), (0.166, 0.470), (0.182, 0.490), (0.191, 0.525),
             (0.195, 0.565), (0.196, 0.630), (0.194, 0.690), (0.187, 0.730), (0.175, 0.755), (0.156, 0.772),
             (0.130, 0.783), (0.085, 0.788), (0.0, 0.788)]


def _torso_r_at(z):
    """躯干外壁在高度 z 的半宽 (线性插值 _TORSO_OUT)。"""
    pts = _TORSO_OUT
    for (r0, z0), (r1, z1) in zip(pts[:-1], pts[1:]):
        if z0 <= z <= z1:
            t = (z - z0) / max(z1 - z0, 1e-9)
            return r0 + (r1 - r0) * t
    return pts[-1][0]


def _superellipse(r, a, exponent=TORSO_EXP, aspect=TORSO_ASPECT):
    e = 2.0 / exponent
    c, s = math.cos(a), math.sin(a)
    return (r * math.copysign(abs(c) ** e, c), r * aspect * math.copysign(abs(s) ** e, s))


def _build_torso_parts():
    parts = []
    # --- 圆筒胸甲外壳 + 内衬 (超椭圆截面, 胸腔真实挖空) ---
    mb = _MB()
    mb.add(prim_revolve(_TORSO_OUT, 64, exponent=TORSO_EXP, aspect=TORSO_ASPECT), 0)
    mb.add(prim_revolve(_TORSO_IN, 64, exponent=TORSO_EXP, aspect=TORSO_ASPECT), 1, flip=True)
    parts.append(_part("Torso_Shell", mb, "Torso", ["body", "lining"], origin=(0, 0, 0.50)))

    # --- 胸舱门框 (铜环) ---
    mb = _MB()
    mb.add(prim_y_lathe([(COLLAR_R_IN, COLLAR_Y0), (COLLAR_R_OUT, COLLAR_Y0), (COLLAR_R_OUT, 0.188),
                         (COLLAR_FLANGE, 0.191), (COLLAR_FLANGE, 0.204), (0.163, COLLAR_Y1), (COLLAR_R_IN, COLLAR_Y1)],
                        56, center=(0.0, Z_CHEST), closed=True))
    parts.append(_part("Torso_Collar", mb, "Torso", ["polish"], origin=(0, 0.15, Z_CHEST)))

    # --- 胸腔深处: 背板 + 微齿轮群 + 心脏插座 ---
    mb = _MB()
    mb.add(prim_y_lathe([(0.0, -0.012), (1.0, -0.012), (1.0, 0.0), (0.0, 0.0)], 40,
                        center=(0.0, Z_CHEST), scale_xz=(0.200, 0.156)))
    parts.append(_part("Torso_BackPlate", mb, "Torso", ["lining"], outline=False, origin=(0, 0, Z_CHEST)))
    mb = _MB()
    for dx, dz, teeth in ((-0.105, 0.072, 18), (0.098, 0.088, 14), (-0.062, -0.098, 14), (0.092, -0.070, 20),
                          (0.004, 0.128, 12), (-0.006, -0.128, 12), (-0.148, -0.012, 12), (0.150, 0.016, 12)):
        mb.add(prim_gear_disc(teeth, 0.004, 0.011, center=(dx, Z_CHEST + dz), y0=0.0, hub_h=0.004))
    parts.append(_part("Torso_MicroGears", mb, "Torso", ["micro"], origin=(0, 0, Z_CHEST), sharp=30.0))
    mb = _MB()
    mb.add(prim_y_lathe([(0.0, 0.0), (0.030, 0.0), (0.030, 0.006), (0.020, 0.008), (0.020, 0.0345), (0.0, 0.0345)],
                        20, center=(0.0, Z_CHEST)))
    parts.append(_part("Torso_HeartSocket", mb, "Torso", ["polish"], origin=(0, 0, Z_CHEST)))

    # --- 铰链固定座 (底部水平门轴, 炉门式向下翻开; 左右对称 → 双臂通道 100% 畅通) ---
    mb = _MB()
    for x0, x1 in ((-0.092, -0.062), (0.062, 0.092)):          # 固定座在两侧外端, 与门侧轴套沿 X 错开 5 mm
        mb.add(prim_cylinder((x0, HINGE.y, HINGE.z), (x1, HINGE.y, HINGE.z), 0.011, segments=14))
        mb.add(prim_box((0.5 * (x0 + x1), 0.2075, HINGE.z + 0.004), (x1 - x0 - 0.004, 0.014, 0.022), bevel=0.002))
    parts.append(_part("Torso_HingeLugs", mb, "Torso", ["polish"], origin=tuple(HINGE)))

    # --- 背部检修板 + 铆钉 ---
    mb = _MB()
    mb.add(prim_box((0.0, -0.196, 0.63), (0.150, 0.014, 0.120), bevel=0.004))
    parts.append(_part("Torso_BackPanel", mb, "Torso", ["polish"], origin=(0, -0.196, 0.63)))
    mb = _MB()
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            mb.add(prim_rivet((sx * 0.060, -0.203, 0.63 + sz * 0.045), (0, -1, 0), 0.006))
    for k in range(12):                                   # 门框法兰铆钉
        a = 2.0 * math.pi * (k + 0.5) / 12.0
        mb.add(prim_rivet((0.1605 * math.cos(a), COLLAR_Y1, Z_CHEST + 0.1605 * math.sin(a)), (0, 1, 0), 0.0042))
    for k in range(22):                                   # 底缘一圈铆钉
        a = 2.0 * math.pi * k / 22.0
        x, y = _superellipse(_torso_r_at(0.470) + 0.001, a)
        if y > 0.10 and abs(x) < 0.10:
            continue
        mb.add(prim_rivet((x, y, 0.470), (x, y / TORSO_ASPECT ** 2, -0.35), 0.0058))
    parts.append(_part("Torso_Rivets", mb, "Torso", ["polish"], outline=False, origin=(0, 0, 0.5)))

    # --- 肩座 (随 Shoulder 骨) ---
    for s, sg in (("R", 1.0), ("L", -1.0)):
        mb = _MB()
        v, f = prim_lathe_axis((0.165, 0, 0.735), (0.225, 0, 0.735),
                               [(0.0, 0.0), (0.052, 0.0), (0.052, 0.30), (0.060, 0.34), (0.060, 0.52), (0.052, 0.56),
                                (0.052, 1.0), (0.0, 1.0)], 24)
        mb.add((v, f) if sg > 0 else _mirror_x((v, f)))
        parts.append(_part(f"Shoulder_Socket_{s}", mb, f"Shoulder_{s}", ["polish"], origin=(sg * 0.175, 0, 0.735)))
    return parts


def _build_hatch_parts():
    parts = []
    mb = _MB()
    mb.add(prim_y_lathe([(0.0, DOOR_Y0), (0.150, DOOR_Y0), (HATCH_R, 0.212), (HATCH_R, 0.221), (0.151, DOOR_Y1),
                         (0.140, DOOR_Y1), (0.136, 0.222), (0.064, 0.225), (0.050, 0.230), (0.044, 0.231),
                         (0.040, 0.229), (0.0, 0.229)], 56, center=(0.0, Z_CHEST)))
    parts.append(_part("ChestHatch_Door", mb, "ChestHatch", ["body"], origin=tuple(HINGE)))
    mb = _MB()
    mb.add(prim_y_lathe([(0.0, 0.2285), (0.040, 0.2285), (0.040, 0.2320), (0.034, 0.2340), (0.0, 0.2345)],
                        28, center=(0.0, Z_CHEST)))
    parts.append(_part("ChestHatch_Glass", mb, "ChestHatch", ["glass"], origin=tuple(HINGE), sharp=60.0))
    mb = _MB()
    for k in range(12):                                   # 门缘铆钉
        a = 2.0 * math.pi * (k + 0.5) / 12.0
        mb.add(prim_rivet((0.1455 * math.cos(a), DOOR_Y1, Z_CHEST + 0.1455 * math.sin(a)), (0, 1, 0), 0.0048))
    for xc in (-0.0425, 0.0425):                          # 铰链页片 + 门侧轴套 (底部水平铰链, 位于固定座内侧)
        mb.add(prim_box((xc, 0.2165, HINGE.z + 0.012), (0.024, 0.010, 0.030), bevel=0.002))
        mb.add(prim_cylinder((xc - 0.0125, HINGE.y, HINGE.z), (xc + 0.0125, HINGE.y, HINGE.z), 0.0125, segments=14))
    mb.add(prim_box((0.0, 0.2315, Z_CHEST + 0.126), (0.052, 0.014, 0.012), bevel=0.003))   # 顶部门扣把手
    parts.append(_part("ChestHatch_Hardware", mb, "ChestHatch", ["polish"], origin=tuple(HINGE)))
    return parts


def _build_heart_gear():
    """金色发光发条心脏齿轮 (局部坐标: 中心在原点, 轴向 +Y, 齿 0 中心在局部角 0)。"""
    h = HEART_THICK * 0.5
    mb = _MB()
    mb.add(prim_gear_rim(GEAR_TEETH, GEAR_MODULE, GEAR_RIN, -h, h, 0.0035), 0)
    mb.add(prim_y_lathe([(GEAR_BORE_R, -h), (0.044, -h), (GEAR_HUB_R, -h + 0.004), (GEAR_HUB_R, h - 0.004),
                         (0.044, h), (GEAR_BORE_R, h)], 32, closed=True), 0)
    for poly in _heart_spoke_polys():                      # 镂空精雕辐条 (轮毂端宽 → 收腰 → 轮缘端外扩)
        mb.add(prim_prism_xz(poly, -0.028, 0.028), 0)
    for sg in (1.0, -1.0):                                # 中心金白发条核心 (环形, 让出轴孔)
        y0, y1, y2 = sg * (h - 0.0008), sg * (h + 0.0010), sg * (h + 0.0020)
        mb.add(prim_y_lathe([(0.0275, y0), (0.0425, y0), (0.0425, y1), (0.0400, y2), (0.0300, y2), (0.0275, y1)],
                            32, closed=True), 1)
        v, f = prim_spiral(0.0295, 0.0405, 2.2, 0.0026, min(y1, y2 - sg * 0.0002), max(y1, y2 - sg * 0.0002))
        mb.add((v, f), 0)
    return mb


def _heart_spoke_polys():
    """5 根收腰辐条在 XZ 平面的轮廓 (CCW)。"""
    out = []
    r0, r1 = GEAR_HUB_R * 0.90, GEAR_RIN + 0.006
    ln = r1 - r0
    for i in range(5):
        a = 2.0 * math.pi * (i + 0.5) / 5
        poly = [(r0, -0.0135), (r0 + 0.30 * ln, -0.0075), (r0 + 0.70 * ln, -0.0075), (r1, -0.0135),
                (r1, 0.0135), (r0 + 0.70 * ln, 0.0075), (r0 + 0.30 * ln, 0.0075), (r0, 0.0135)]
        ca, sa = math.cos(a), math.sin(a)
        out.append([(u * ca - v * sa, u * sa + v * ca) for u, v in poly])
    return out


def _offset_poly(pts, d):
    """CCW 多边形向内等距偏移 d (斜接, 夹角过尖时截断), 返回同序点列。"""
    n = len(pts)
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    sg = 1.0 if area > 0.0 else -1.0
    out = []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        e1 = (p1[0] - p0[0], p1[1] - p0[1])
        e2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = math.hypot(*e1) or 1e-9
        l2 = math.hypot(*e2) or 1e-9
        n1 = (-sg * e1[1] / l1, sg * e1[0] / l1)
        n2 = (-sg * e2[1] / l2, sg * e2[0] / l2)
        m = (n1[0] + n2[0], n1[1] + n2[1])
        lm = math.hypot(*m)
        m = (m[0] / lm, m[1] / lm) if lm > 1e-6 else n1
        k = d / max(0.5, m[0] * n1[0] + m[1] * n1[1])
        out.append((p1[0] + m[0] * k, p1[1] + m[1] * k))
    return out


def _strip_ring(outer, inner, y, ny):
    """outer/inner 两条同序闭合点列之间的平面环带 (法线朝 ny 方向)。"""
    n = len(outer)
    v = [(x, y, z) for x, z in outer] + [(x, y, z) for x, z in inner]
    f = []
    for i in range(n):
        j = (i + 1) % n
        f.append((i, j, n + j, n + i))
    a, b, c = Vector(v[f[0][0]]), Vector(v[f[0][1]]), Vector(v[f[0][3]])
    if (b - a).cross(c - a).y * ny < 0.0:
        f = [tuple(reversed(q)) for q in f]
    return v, f


def _circle(r, n=56):
    return [(r * math.cos(2.0 * math.pi * i / n), r * math.sin(2.0 * math.pi * i / n)) for i in range(n)]


def _build_heart_gear_lines():
    """心脏齿轮的 "画上去的" 内轮廓墨线 (前后两面各一圈, 贴在面上方 0.4 mm)。

    镂空齿轮不能用 Inverted Hull 描辐条/内圈: 外壳的背面会从辐条缝里透出来变成黑块。
    """
    h = HEART_THICK * 0.5
    w = 0.0024
    out = []
    for sg in (1.0, -1.0):
        y = sg * (h + 0.0004)
        out.append(_strip_ring(_circle(GEAR_RIN + w), _circle(GEAR_RIN), y, sg))            # 齿圈内圆
        out.append(_strip_ring(_circle(GEAR_BORE_R + 0.0014), _circle(GEAR_BORE_R), y, sg))  # 轴孔
        for poly in _heart_spoke_polys():                                                    # 辐条轮廓
            out.append(_strip_ring(poly, _offset_poly(poly, w), sg * (0.028 + 0.0004), sg))
    return out


def _append_geometry(ob, vf_list):
    """把若干 (verts, faces) 追加进物体网格 (材质槽 0)。"""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    for v, f in vf_list:
        bv = [bm.verts.new(p) for p in v]
        for face in f:
            try:
                bm.faces.new([bv[i] for i in face])
            except ValueError:
                pass
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()


def _heart_hull_keep(n, c):
    """心脏齿轮外壳只保留齿面与齿顶 (r > 0.08 且法线非纯径向): 齿根/内圆/轮毂/辐条的外壳都会从镂空处透出。"""
    r = math.hypot(c.x, c.z)
    if r < 0.08 or abs(n.y) >= 0.5:
        return False
    return (n.x * c.x + n.z * c.z) / r < 0.6


def _build_arm_parts():
    parts = []
    for s, sg in (("R", 1.0), ("L", -1.0)):
        def m(v):
            return Vector((v[0] * sg, v[1], v[2]))

        def add(name, vf, bone, mats, outline=True, origin=None, sharp=40.0):
            mb = _MB()
            mb.add(vf if sg > 0 else _mirror_x(vf))
            parts.append(_part(name, mb, bone, mats, outline, origin if origin is not None else tuple(m(origin)), sharp))

        add(f"Shoulder_Ball_{s}", prim_sphere(SH, 0.058, 24, 12), f"Shoulder_{s}", ["polish"], origin=SH)
        add(f"UpperArm_{s}", prim_lathe_axis(SH, EL, [(0.0, 0.0), (0.034, 0.0), (0.036, 0.10), (0.036, 0.20),
                                                       (0.030, 0.24), (0.028, 0.50), (0.027, 0.86), (0.031, 0.88),
                                                       (0.031, 0.96), (0.027, 1.0), (0.0, 1.0)], 24),
            f"UpperArm_{s}", ["body"], origin=SH)
        add(f"Elbow_Ball_{s}", prim_sphere(EL, 0.038, 20, 10), f"UpperArm_{s}", ["polish"], origin=EL)
        add(f"Forearm_{s}", prim_lathe_axis(EL, WR, [(0.0, 0.03), (0.030, 0.03), (0.033, 0.12), (0.038, 0.45),
                                                      (0.044, 0.80), (0.049, 0.84), (0.050, 0.95), (0.044, 1.0),
                                                      (0.0, 1.0)], 24),
            f"Forearm_{s}", ["body"], origin=EL)
        # 袖口铆钉
        mb = _MB()
        d = (WR - EL).normalized()
        B = _basis_from_z(d)
        c = EL + d * ((WR - EL).length * 0.895)
        for k in range(8):
            a = 2.0 * math.pi * (k + 0.5) / 8.0
            dirv = B @ Vector((math.cos(a), math.sin(a), 0.0))
            mb.add(prim_rivet(c + dirv * 0.0495, dirv, 0.0046))
        if sg < 0:
            mb.v = [(-x, y, z) for x, y, z in mb.v]
            mb.f = [tuple(reversed(fc)) for fc in mb.f]
        parts.append(_part(f"Forearm_Rivets_{s}", mb, f"Forearm_{s}", ["polish"], outline=False, origin=tuple(m(EL))))
        add(f"Wrist_Ball_{s}", prim_sphere(WR, 0.030, 18, 9), f"Forearm_{s}", ["polish"], origin=WR)
        # 手掌 + 指节轴
        palm_c = (WR + KN) * 0.5
        mb = _MB()
        mb.add(prim_box(palm_c, (0.030, 0.074, 0.086), bevel=0.007))
        mb.add(prim_cylinder((KN.x, KN.y - 0.038, KN.z), (KN.x, KN.y + 0.038, KN.z), 0.0125, segments=14))
        if sg < 0:
            mb.v = [(-x, y, z) for x, y, z in mb.v]
            mb.f = [tuple(reversed(fc)) for fc in mb.f]
        parts.append(_part(f"Palm_{s}", mb, f"Hand_{s}", ["polish"], origin=tuple(m(WR))))
        # 四指 (并指联动): 近节 + 远节
        for nm, zc, size, bone, org in (("Fingers", (KN.z + FM.z) * 0.5, (0.020, 0.0155, 0.040), f"Fingers_{s}", KN),
                                        ("FingerTips", (FM.z + FT.z) * 0.5, (0.019, 0.0150, 0.038), f"FingerTip_{s}", FM)):
            mb = _MB()
            for i in range(4):
                y = KN.y + (i - 1.5) * 0.0175
                mb.add(prim_box((KN.x, y, zc), size, bevel=0.0052))
            if sg < 0:
                mb.v = [(-x, y, z) for x, y, z in mb.v]
                mb.f = [tuple(reversed(fc)) for fc in mb.f]
            parts.append(_part(f"{nm}_{s}", mb, bone, ["polish"], origin=tuple(m(org))))
        # 拇指
        mb = _MB()
        mb.add(prim_sphere(TH0, 0.0135, 14, 7))
        mb.add(prim_lathe_axis(TH0, TH1, [(0.0, 0.0), (0.0115, 0.0), (0.0115, 0.46), (0.0135, 0.50), (0.0135, 0.56),
                                          (0.0105, 0.60), (0.0100, 0.92), (0.0060, 1.0), (0.0, 1.0)], 14))
        if sg < 0:
            mb.v = [(-x, y, z) for x, y, z in mb.v]
            mb.f = [tuple(reversed(fc)) for fc in mb.f]
        parts.append(_part(f"Thumb_{s}", mb, f"Thumb_{s}", ["polish"], origin=tuple(m(TH0))))
    return parts


def _build_leg_parts():
    parts = []
    mb = _MB()
    mb.add(prim_revolve([(0.0, 0.365), (0.050, 0.367), (0.095, 0.379), (0.122, 0.400), (0.132, 0.425),
                         (0.132, 0.445), (0.120, 0.458), (0.0, 0.462)], 32))
    parts.append(_part("Pelvis_Bowl", mb, "Pelvis", ["body"], origin=(0, 0, TORSO_Z0)))
    for s, sg in (("R", 1.0), ("L", -1.0)):
        def m(v):
            return Vector((v[0] * sg, v[1], v[2]))

        def add(name, vf, bone, mats, outline=True, origin=None, sharp=40.0):
            mb2 = _MB()
            mb2.add(vf if sg > 0 else _mirror_x(vf))
            parts.append(_part(name, mb2, bone, mats, outline, origin if origin is not None else tuple(m(origin)), sharp))

        add(f"Hip_Ball_{s}", prim_sphere(HIP, 0.050, 20, 10), f"Thigh_{s}", ["polish"], origin=HIP)
        add(f"Thigh_{s}", prim_lathe_axis(HIP, KNEE, [(0.0, 0.0), (0.050, 0.0), (0.052, 0.08), (0.052, 0.16),
                                                      (0.046, 0.20), (0.044, 0.50), (0.042, 0.90), (0.045, 0.93),
                                                      (0.045, 1.0), (0.0, 1.0)], 24),
            f"Thigh_{s}", ["body"], origin=HIP)
        mb = _MB()
        mb.add(prim_sphere(KNEE, 0.046, 20, 10))
        mb.add(prim_lathe_axis((KNEE.x, 0.034, KNEE.z), (KNEE.x, 0.056, KNEE.z),
                               [(0.0, 0.0), (0.027, 0.0), (0.027, 0.70), (0.022, 1.0), (0.0, 1.0)], 18))
        if sg < 0:
            mb.v = [(-x, y, z) for x, y, z in mb.v]
            mb.f = [tuple(reversed(fc)) for fc in mb.f]
        parts.append(_part(f"Knee_Ball_{s}", mb, f"Thigh_{s}", ["polish"], origin=tuple(m(KNEE))))
        add(f"Shin_{s}", prim_lathe_axis(KNEE, ANK, [(0.0, 0.05), (0.037, 0.05), (0.040, 0.20), (0.046, 0.55),
                                                     (0.054, 0.82), (0.058, 0.86), (0.058, 0.97), (0.052, 1.0),
                                                     (0.0, 1.0)], 24),
            f"Shin_{s}", ["body"], origin=KNEE)
        mb = _MB()
        d = (ANK - KNEE).normalized()
        B = _basis_from_z(d)
        c = KNEE + d * ((ANK - KNEE).length * 0.915)
        for k in range(8):
            a = 2.0 * math.pi * (k + 0.5) / 8.0
            dirv = B @ Vector((math.cos(a), math.sin(a), 0.0))
            mb.add(prim_rivet(c + dirv * 0.0575, dirv, 0.0046))
        if sg < 0:
            mb.v = [(-x, y, z) for x, y, z in mb.v]
            mb.f = [tuple(reversed(fc)) for fc in mb.f]
        parts.append(_part(f"Shin_Rivets_{s}", mb, f"Shin_{s}", ["polish"], outline=False, origin=tuple(m(KNEE))))
        add(f"Ankle_Ball_{s}", prim_sphere(ANK, 0.036, 18, 9), f"Shin_{s}", ["polish"], origin=ANK)
        # 圆头铁靴 (靴底严格贴 Z = 0.0)
        v, f = prim_revolve([(0.0, 0.078), (0.022, 0.076), (0.042, 0.066), (0.054, 0.048), (0.058, 0.028),
                             (0.058, 0.012), (0.0, 0.012)], 28)
        boot = [(p[0] + ANK.x, p[1] * 1.75 + 0.022, p[2]) for p in v], f
        add(f"Boot_{s}", boot, f"Foot_{s}", ["body"], origin=ANK)
        v, f = prim_revolve([(0.0, 0.0), (0.061, 0.0), (0.061, 0.010), (0.058, 0.013), (0.0, 0.013)], 28)
        sole = [(p[0] + ANK.x, p[1] * 1.75 + 0.022, p[2]) for p in v], f
        add(f"Boot_Sole_{s}", sole, f"Foot_{s}", ["iron"], origin=ANK)
    return parts


def _instantiate(part, coll, rig, mats):
    mb = part["mb"]
    origin = Vector(part["origin"]) if part["origin"] is not None else Vector((0.0, 0.0, 0.0))
    verts = [(v[0] - origin.x, v[1] - origin.y, v[2] - origin.z) for v in mb.v]
    me = bpy.data.meshes.new(part["name"])
    me.from_pydata(verts, [], mb.f)
    me.update()
    for key in part["mats"]:
        me.materials.append(mats[key])
    me.polygons.foreach_set("material_index", mb.m)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.set_sharp_from_angle(angle=math.radians(part["sharp"]))
    me.update()
    ob = bpy.data.objects.new(part["name"], me)
    coll.objects.link(ob)
    ob.location = origin
    _parent_to_bone(ob, rig, part["bone"])
    return ob


def _cut_chest_hole(ob, coll):
    """在胸甲正面 (及内衬) 真实挖出半径 0.156 的圆孔 (EXACT 布尔, 烘焙为网格)。"""
    v, f = prim_y_lathe([(0.0, 0.04), (0.156, 0.04), (0.156, 0.30), (0.0, 0.30)], 48, center=(0.0, Z_CHEST))
    me = bpy.data.meshes.new("Robot_HoleCutter")
    me.from_pydata(v, [], f)
    me.update()
    bm = bmesh.new()                                    # 刀具法线必须朝外, 否则 EXACT 求解器会把 "A - B" 算成 "A ∩ B"
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(me)
    bm.free()
    me.update()
    cutter = bpy.data.objects.new("Robot_HoleCutter", me)
    coll.objects.link(cutter)
    mod = ob.modifiers.new("ChestHole", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.solver = "EXACT"
    mod.object = cutter
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    new_me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    ob.modifiers.remove(mod)
    old = ob.data
    new_me.name = old.name
    ob.data = new_me
    bpy.data.meshes.remove(old)
    bpy.data.objects.remove(cutter)
    bpy.data.meshes.remove(me)
    new_me.polygons.foreach_set("use_smooth", [True] * len(new_me.polygons))
    new_me.set_sharp_from_angle(angle=math.radians(40.0))
    new_me.update()


def _add_outlines(meshes, parts_by_name, coll):
    """统一细锐深靛蓝 Inverted Hull 描边 (anime_npr_kit, frac ≈ 0.009)。

    关键避坑: Cycles 的 AO 节点射线按 "shadow" 可见性求交 —— 若把 Solidify 外壳留在本体上,
    外壳会把自己的表面完全遮住, 赛璐璐光照项恒为 0 (整只机器人掉进暗部)。因此这里把 kit 生成的
    外壳烘焙成独立物体 "*_Ink" 并关闭其 shadow 可见性: 本体 AO 缝隙暗部正常, 且本体仍能投影。
    """
    bpy.context.view_layer.update()
    ink = NPR._get_or_create_ink_material(PAL["ink_indigo"])
    out, hulls = [], []
    for ob in meshes:
        p = parts_by_name.get(ob.name, {})
        if not p.get("outline", True):
            continue
        t = max(OUTLINE_MIN, min(OUTLINE_MAX, max(ob.dimensions) * OUTLINE_FRAC))
        hull = ob.copy()
        hull.data = ob.data.copy()
        hull.name = ob.name + "_Ink"
        hull.data.name = hull.name
        coll.objects.link(hull)
        NPR.apply_inverted_hull_outline([hull], thickness_override=t, ink_rgb=PAL["ink_indigo"])
        if ob.name == "Torso_Shell":                       # 躯干仅外壁描边
            for md in hull.modifiers:
                if md.name == "NPR_Outline":
                    md.vertex_group = "Outer"
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        new_me = bpy.data.meshes.new_from_object(hull.evaluated_get(dg), depsgraph=dg)
        base = hull.data
        n_base = len(base.polygons)
        base_mats = [pl.material_index for pl in base.polygons]
        keep_fn = p.get("hull_keep")
        keep = [pl.material_index == 0 and (keep_fn is None or keep_fn(pl.normal, pl.center))
                for pl in base.polygons]
        bm = bmesh.new()
        bm.from_mesh(new_me)
        bm.faces.ensure_lookup_table()
        kill = [f for f in bm.faces if f.index < n_base or (f.index < 2 * n_base and not keep[f.index - n_base])]
        bmesh.ops.delete(bm, geom=kill, context="FACES")
        bm.to_mesh(new_me)
        bm.free()
        new_me.materials.clear()
        new_me.materials.append(ink)
        new_me.polygons.foreach_set("material_index", [0] * len(new_me.polygons))
        new_me.update()
        old = hull.data
        hull.modifiers.clear()
        hull.data = new_me
        bpy.data.meshes.remove(old)
        for flag in ("visible_shadow", "visible_diffuse", "visible_glossy", "visible_transmission",
                     "visible_volume_scatter"):
            setattr(hull, flag, False)
        hulls.append(hull)
        out.append((ob.name, t))
    return out, hulls


# ===========================================================================
# 5. 导出 API: build_clock_robot
# ===========================================================================
def build_clock_robot(scene) -> dict:
    """构建小机器人 (骨架 + 全部硬表面部件 + 材质 + 心脏齿轮 + 灯光)。"""
    if bpy is None:
        raise RuntimeError("build_clock_robot 必须在 Blender 内运行")
    t0 = time.time()
    coll = bpy.data.collections.new("ClockRobot")
    scene.collection.children.link(coll)
    ctrl = _ctrl_group()
    cav = _cavity_group()
    mats, key_nodes = _build_materials(ctrl, cav)

    parts = []
    parts += _build_head_parts()
    parts += _build_torso_parts()
    parts += _build_hatch_parts()
    parts += _build_arm_parts()
    parts += _build_leg_parts()
    parts_by_name = {p["name"]: p for p in parts}

    rig = _build_rig(coll)
    meshes = [_instantiate(p, coll, rig, mats) for p in parts]
    by_name = {ob.name: ob for ob in meshes}

    # 胸甲挖孔 (布尔) + 仅对外壁描边
    torso = by_name["Torso_Shell"]
    vg = torso.vertex_groups.new(name="Outer")
    n_outer = sum(1 if r < 1e-7 else 64 for r, _h in _TORSO_OUT)
    vg.add(list(range(min(n_outer, len(torso.data.vertices)))), 1.0, "REPLACE")
    _cut_chest_hole(torso, coll)

    # 心脏齿轮 (独立对象, BONE 父级 = Torso, 默认停在胸腔内)
    hg_mb = _build_heart_gear()
    hg_part = _part("Hero_HeartGear", hg_mb, "Torso", ["gold", "core"], origin=(0.0, 0.0, 0.0), sharp=32.0,
                    hull_keep=_heart_hull_keep)
    parts_by_name["Hero_HeartGear"] = hg_part
    heart = _instantiate(hg_part, coll, rig, mats)
    heart.location = HEART_REST
    heart.visible_shadow = False                     # 让心脏点光源能穿透齿轮照亮环境
    meshes.append(heart)

    # 灯光
    hl_data = bpy.data.lights.new("Heart_Light", "POINT")
    hl_data.color = (1.0, 0.76, 0.30)
    hl_data.energy = HEART_LIGHT_W
    hl_data.shadow_soft_size = 0.06
    heart_light = bpy.data.objects.new("Heart_Light", hl_data)
    coll.objects.link(heart_light)
    heart_light.parent = heart
    heart_light.location = (0.0, 0.0, 0.0)

    el_data = bpy.data.lights.new("Eye_Light", "POINT")
    el_data.color = (1.0, 0.82, 0.50)
    el_data.energy = EYE_LIGHT_W
    el_data.shadow_soft_size = 0.05
    eye_light = bpy.data.objects.new("Eye_Light", el_data)
    coll.objects.link(eye_light)
    eye_light.location = (0.0, 0.275, Z_EYE)
    _parent_to_bone(eye_light, rig, "Head")

    anchor = bpy.data.objects.new("Robot_ChestAnchor", None)   # 胸腔中心锚点 (供暖光着色器同步)
    anchor.empty_display_size = 0.05
    coll.objects.link(anchor)
    anchor.location = (0.0, 0.0, Z_CHEST)
    _parent_to_bone(anchor, rig, "Torso")

    outlines, hulls = _add_outlines(meshes, parts_by_name, coll)
    heart_ink = next((h for h in hulls if h.name == "Hero_HeartGear_Ink"), None)
    if heart_ink is not None:
        # 外壳必须跟着齿轮自身的位移/自转关键帧走: 改成以齿轮为父级 (骨骼父级只跟随躯干)。
        heart_ink.parent = heart
        heart_ink.parent_type = "OBJECT"
        heart_ink.parent_bone = ""
        heart_ink.matrix_parent_inverse = Matrix.Identity(4)
        heart_ink.location = (0.0, 0.0, 0.0)
        heart_ink.rotation_euler = (0.0, 0.0, 0.0)
        heart_ink.scale = (1.0, 1.0, 1.0)
        _append_geometry(heart_ink, _build_heart_gear_lines())     # 齿面外壳 + 面上内轮廓墨线

    assets = {
        "collection": coll,
        "rig": rig,
        "meshes": meshes,
        "heart_gear": heart,
        "heart_light": heart_light,
        "eye_light": eye_light,
        "nodes": {"eye_power": ctrl.nodes["eye_power"], "heart_glow": ctrl.nodes["heart_glow"]},
        "helpers": {
            "set_robot_eye_power": set_robot_eye_power,
            "set_heart_glow": set_heart_glow,
            "set_hatch_angle": set_hatch_angle,
            "set_eyelid_close": set_eyelid_close,
            "set_robot_root": set_robot_root,
            "pose_robot": pose_robot,
            "aim_arm": aim_arm,
            "grip_heart_gear": grip_heart_gear,
            "set_heart_gear_visible": set_heart_gear_visible,
            "set_heart_gear_local": set_heart_gear_local,
            "set_heart_gear_world": set_heart_gear_world,
            "set_heart_gear_seated": set_heart_gear_seated,
            "set_robot_key_light": set_robot_key_light,
            "check_clearance": check_clearance,
        },
        "controls": ctrl,
        "materials": mats,
        "outlines": outlines,
        "ink_hulls": hulls,
        "heart_gear_ink": heart_ink,
        "scene": scene,
        "_key_nodes": key_nodes,
        "_chest_anchor": anchor,
    }
    print(f"[robot] build_clock_robot: {len(meshes)} meshes, {len(rig.data.bones)} bones, "
          f"{len(outlines)} outlines, {time.time() - t0:.2f}s")
    return assets


# ===========================================================================
# 6. 动画控制辅助 (全部纯关键帧, 零 Driver)
# ===========================================================================
def _clamp01(x):
    return max(0.0, min(1.0, float(x)))


def _key_rot(pb, euler, frame):
    pb.rotation_euler = euler
    pb.keyframe_insert("rotation_euler", frame=frame)


def set_robot_eye_power(assets, frame: int, power: float):
    """眼灯亮度 0.0 → 1.0 (Shader Value 节点 eye_power + Eye_Light 能量)。"""
    n = assets["controls"].nodes["eye_power"]
    n.outputs[0].default_value = _clamp01(power)
    n.outputs[0].keyframe_insert("default_value", frame=frame)
    el = assets.get("eye_light")
    if el is not None:
        el.data.energy = EYE_LIGHT_W * _clamp01(power)
        el.data.keyframe_insert("energy", frame=frame)


def _fcurve_values(idblock, frame: int) -> dict:
    """在给定帧求值 idblock 的全部 F-Curve (不触发 frame_set, 无副作用)。"""
    out = {}
    ad = getattr(idblock, "animation_data", None)
    if not ad or not ad.action:
        return out
    for fcv in NPR._iter_fcurves(idblock):
        out[(fcv.data_path, fcv.array_index)] = fcv.evaluate(frame)
    return out


def _basis_from_values(vals: dict, prefix: str) -> Matrix:
    loc = [vals.get((prefix + ".location", i), 0.0) for i in range(3)]
    rot = [vals.get((prefix + ".rotation_euler", i), 0.0) for i in range(3)]
    M = Euler(rot, "XYZ").to_matrix().to_4x4()
    M.translation = loc
    return M


def _pose_mat(rig, name: str, vals: dict, cache: dict | None = None) -> Matrix:
    """骨骼在给定帧的骨架空间姿态矩阵 (递归, 默认骨骼设置)。"""
    if cache is None:
        cache = {}
    if name in cache:
        return cache[name]
    bone = rig.data.bones[name]
    B = _basis_from_values(vals, f'pose.bones["{name}"]')
    if bone.parent is None:
        M = bone.matrix_local @ B
    else:
        M = _pose_mat(rig, bone.parent.name, vals, cache) @ bone.parent.matrix_local.inverted() @ bone.matrix_local @ B
    cache[name] = M
    return M


def _object_world_at(assets, ob, frame: int, vals=None, cache=None):
    """物体在给定帧的世界矩阵 (BONE 父级 → 骨骼姿态增量 × 静止基矩阵)。"""
    rig = assets["rig"]
    if vals is None:
        vals = _fcurve_values(rig, frame)
    if cache is None:
        cache = {}
    if ob.parent_type == "BONE":
        bone = rig.data.bones[ob.parent_bone]
        delta = _pose_mat(rig, bone.name, vals, cache) @ bone.matrix_local.inverted()
        return rig.matrix_world @ delta @ ob.matrix_basis
    if ob.parent is not None:
        return _object_world_at(assets, ob.parent, frame, vals, cache) @ ob.matrix_parent_inverse @ ob.matrix_basis
    return ob.matrix_basis.copy()


def _heart_world_at(assets, frame: int, vals=None, cache=None):
    hg = assets["heart_gear"]
    rig = assets["rig"]
    if vals is None:
        vals = _fcurve_values(rig, frame)
    if cache is None:
        cache = {}
    gv = _fcurve_values(hg, frame)
    basis = _basis_from_values(gv, "") if gv else hg.matrix_basis.copy()
    bone = rig.data.bones[hg.parent_bone]
    delta = _pose_mat(rig, bone.name, vals, cache) @ bone.matrix_local.inverted()
    return rig.matrix_world @ delta @ basis


def set_heart_glow(assets, frame: int, power: float, sync_positions: bool = True):
    """心脏自发光 0.0 → 1.0 (Shader Value 节点 heart_glow + Heart_Light 能量)。

    sync_positions=True 时, 同时把该帧心脏齿轮与胸腔的世界坐标写入节点组
    (heart_pos / chest_pos), 供机身暖光 / 胸腔内衬 / 舷窗使用。
    约定: 先给该帧打好心脏齿轮与机身姿态关键帧, 再调用本函数。
    """
    power = _clamp01(power)
    ng = assets["controls"]
    n = ng.nodes["heart_glow"]
    n.outputs[0].default_value = power
    n.outputs[0].keyframe_insert("default_value", frame=frame)
    hl = assets.get("heart_light")
    if hl is not None:
        hl.data.energy = HEART_LIGHT_W * power
        hl.data.keyframe_insert("energy", frame=frame)
    if sync_positions:
        rig = assets["rig"]
        vals = _fcurve_values(rig, frame)
        cache = {}
        hp = _heart_world_at(assets, frame, vals, cache).translation
        cp = _object_world_at(assets, assets["_chest_anchor"], frame, vals, cache).translation
        for nm, vec in (("heart_pos", hp), ("chest_pos", cp)):
            c = ng.nodes[nm]
            for i in range(3):
                c.inputs[i].default_value = vec[i]
                c.inputs[i].keyframe_insert("default_value", frame=frame)


def set_heart_gear_visible(assets, frame: int, visible: bool):
    """心脏齿轮及其描边外壳 "Hero_HeartGear_Ink" 的渲染可见性关键帧。

    外壳以齿轮为父级 (跟随齿轮自身的位移/自转), 而 hide_render 不会自动传给子级,
    因此隐藏心脏时必须用本函数一并处理。
    """
    for ob in (assets.get("heart_gear"), assets.get("heart_gear_ink")):
        if ob is None:
            continue
        ob.hide_render = not bool(visible)
        ob.hide_viewport = not bool(visible)
        ob.keyframe_insert("hide_render", frame=frame)
        ob.keyframe_insert("hide_viewport", frame=frame)


def set_hatch_angle(assets, frame: int, deg: float):
    """胸舱门绕底部水平铰链轴 (沿 -X) 向下翻开 0° → 135° (ChestHatch 骨 rot Y, 炉门式)。"""
    pb = assets["rig"].pose.bones["ChestHatch"]
    _key_rot(pb, Euler((0.0, math.radians(deg), 0.0), "XYZ"), frame)


def set_eyelid_close(assets, frame: int, amt: float):
    """机械眼睑闭合量: 0.0 = 全开, 0.5 = 温柔半眯, 1.0 = 安宁闭合, 负值 = 惊讶睁大。

    上眼睑下旋 102°·amt, 下眼睑上旋 37°·amt (两者在闭合时于眼下 25° 处交叠)。
    """
    amt = max(-0.35, min(1.0, float(amt)))
    rig = assets["rig"]
    for s in ("L", "R"):
        _key_rot(rig.pose.bones[f"Eyelid_{s}"], Euler((0.0, math.radians(102.0 * amt), 0.0), "XYZ"), frame)
        _key_rot(rig.pose.bones[f"EyelidLow_{s}"], Euler((0.0, math.radians(37.0 * amt), 0.0), "XYZ"), frame)


def set_robot_root(assets, frame: int, world_xyz=(0.0, 0.0, 0.0), yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0):
    """Root 骨世界位移 + 朝向。yaw 正 = 向左转; pitch 正 = 前倾; roll 正 = 向右倾。"""
    pb = assets["rig"].pose.bones["Root"]
    pb.location = (world_xyz[0], world_xyz[2], -world_xyz[1])
    pb.keyframe_insert("location", frame=frame)
    _key_rot(pb, Euler((math.radians(-pitch_deg), math.radians(yaw_deg), math.radians(-roll_deg)), "XYZ"), frame)


def pose_robot(assets, frame: int, pose: dict):
    """批量打 FK 关键帧。pose = {骨名: (rx, ry, rz) 度} 或 {骨名: {"rot": (...), "loc": (...)}}。"""
    rig = assets["rig"]
    for name, val in pose.items():
        pb = rig.pose.bones[name]
        rot, loc = (val, None) if isinstance(val, (tuple, list)) else (val.get("rot"), val.get("loc"))
        if rot is not None:
            _key_rot(pb, Euler([math.radians(a) for a in rot], "XYZ"), frame)
        if loc is not None:
            pb.location = loc
            pb.keyframe_insert("location", frame=frame)


def set_robot_key_light(assets, frame: int, direction):
    """逐镜头改写机身赛璐璐主光方向 (世界空间, 指向光源), 纯关键帧。"""
    d = Vector(direction).normalized()
    for n in assets["_key_nodes"]:
        n.inputs[1].default_value = (d.x, d.y, d.z)
        n.inputs[1].keyframe_insert("default_value", frame=frame)


# ---- 心脏齿轮位姿 ----------------------------------------------------------
def set_heart_gear_local(assets, frame: int, location, rot_deg=(0.0, 0.0, 0.0)):
    """心脏齿轮在机器人静止坐标系中的位姿 (BONE 父级 = Torso, 随手躯干运动)。"""
    hg = assets["heart_gear"]
    hg.location = location
    hg.rotation_euler = [math.radians(a) for a in rot_deg]
    hg.keyframe_insert("location", frame=frame)
    hg.keyframe_insert("rotation_euler", frame=frame)


def set_heart_gear_world(assets, frame: int, location, rot_deg=(0.0, 0.0, 0.0)):
    """心脏齿轮的世界位姿 (自动换算为相对 Torso 骨的局部关键帧)。"""
    hg = assets["heart_gear"]
    rig = assets["rig"]
    vals = _fcurve_values(rig, frame)
    bone = rig.data.bones[hg.parent_bone]
    P = rig.matrix_world @ _pose_mat(rig, bone.name, vals) @ Matrix.Translation((0.0, bone.length, 0.0))
    target = Matrix.Translation(Vector(location)) @ Euler([math.radians(a) for a in rot_deg], "XYZ").to_matrix().to_4x4()
    local = (P @ hg.matrix_parent_inverse).inverted() @ target
    hg.location = local.translation
    hg.rotation_euler = local.to_euler("XYZ", hg.rotation_euler)
    hg.keyframe_insert("location", frame=frame)
    hg.keyframe_insert("rotation_euler", frame=frame)


def set_heart_gear_seated(assets, frame: int, hero_angle: float = 0.0, location=None):
    """把心脏齿轮嵌入钟楼轴心 (0, 1.28, 0.86), 啮合相位 = HEART_SEAT_PHASE + hero_angle (弧度)。"""
    loc = SOCKET_POS if location is None else location
    set_heart_gear_world(assets, frame, loc, (0.0, math.degrees(HEART_SEAT_PHASE + hero_angle), 0.0))


# ---- 双骨解析 IK → FK 关键帧 ----------------------------------------------
def _arm_ik(rig, side, wrist, pole, hand_f=None, hand_p=None, vals=None, cache=None):
    """肩-肘-腕解析 IK。输入均为骨架空间向量; 返回 ({骨名: Euler}, {"shoulder","elbow","wrist"})。"""
    b_sh, b_up, b_fo, b_ha = (rig.data.bones[n] for n in
                              (f"Shoulder_{side}", f"UpperArm_{side}", f"Forearm_{side}", f"Hand_{side}"))
    P_sh = _pose_mat(rig, b_sh.name, vals, cache)
    rest_sh, rest_up, rest_fo, rest_ha = (b.matrix_local for b in (b_sh, b_up, b_fo, b_ha))
    S = (P_sh @ rest_sh.inverted() @ rest_up).translation
    L1, L2 = b_up.length, b_fo.length
    dv = Vector(wrist) - S
    d = max(abs(L1 - L2) + 1e-4, min(L1 + L2 - 1e-4, dv.length))
    u = dv.normalized()
    w = Vector(pole) - u * Vector(pole).dot(u)
    if w.length < 1e-6:
        w = u.orthogonal()
    w.normalize()
    a = (L1 * L1 - L2 * L2 + d * d) / (2.0 * d)
    h = math.sqrt(max(L1 * L1 - a * a, 0.0))
    E = S + u * a + w * h
    Wp = S + u * d
    d1 = (E - S).normalized()
    d2 = (Wp - E).normalized()
    n = w.cross(u).normalized()
    R1 = Matrix((n, d1, n.cross(d1))).transposed()
    R2 = Matrix((n, d2, n.cross(d2))).transposed()
    out = {}
    U0 = P_sh.to_3x3() @ rest_sh.to_3x3().inverted() @ rest_up.to_3x3()
    out[b_up.name] = (U0.inverted() @ R1).to_euler("XYZ")
    F0 = R1 @ rest_up.to_3x3().inverted() @ rest_fo.to_3x3()
    out[b_fo.name] = (F0.inverted() @ R2).to_euler("XYZ")
    if hand_f is not None:
        H0 = R2 @ rest_fo.to_3x3().inverted() @ rest_ha.to_3x3()
        f = Vector(hand_f).normalized()
        p = Vector(hand_p)
        p = (p - f * p.dot(f)).normalized()
        X = p if side == "L" else -p
        R3 = Matrix((X, f, X.cross(f))).transposed()
        out[b_ha.name] = (H0.inverted() @ R3).to_euler("XYZ")
    return out, {"shoulder": S, "elbow": E, "wrist": Wp, "reach": d, "target": Vector(wrist)}


def _fib_sphere(n):
    pts = []
    ga = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(n):
        z = 1.0 - 2.0 * (i + 0.5) / n
        r = math.sqrt(max(0.0, 1.0 - z * z))
        pts.append(Vector((r * math.cos(ga * i), r * math.sin(ga * i), z)))
    return pts


def _world_bvh(assets, ob, frame, vals=None, cache=None):
    M = _object_world_at(assets, ob, frame, vals, cache)
    verts = [M @ v.co for v in ob.data.vertices]
    polys = [tuple(p.vertices) for p in ob.data.polygons]
    return BVHTree.FromPolygons(verts, polys, epsilon=0.0)


def _best_pole(rig, side, wrist, trees, default_pole, vals, cache, prefer_down=0.020):
    """在候选极向量中搜索使前臂 / 肘 / 上臂离障碍 (门 / 门框 / 胸甲 / 头) 最远的肘位。"""
    b_sh, b_up, b_fo = (rig.data.bones[n] for n in (f"Shoulder_{side}", f"UpperArm_{side}", f"Forearm_{side}"))
    P_sh = _pose_mat(rig, b_sh.name, vals, cache)
    S = (P_sh @ b_sh.matrix_local.inverted() @ b_up.matrix_local).translation
    L1, L2 = b_up.length, b_fo.length
    dv = Vector(wrist) - S
    d = max(abs(L1 - L2) + 1e-4, min(L1 + L2 - 1e-4, dv.length))
    u = dv.normalized()
    a = (L1 * L1 - L2 * L2 + d * d) / (2.0 * d)
    h = math.sqrt(max(L1 * L1 - a * a, 0.0))
    Mw = rig.matrix_world
    best, best_score, best_info = Vector(default_pole), -1e9, None
    cands = [Vector(default_pole)] + _fib_sphere(72)
    for c in cands:
        w = c - u * c.dot(u)
        if w.length < 1e-4:
            continue
        w.normalize()
        E = S + u * a + w * h
        Wp = S + u * d
        clr = 1.0
        if trees:
            for p, rad in ((E, 0.040), (E.lerp(Wp, 0.25), 0.040), (E.lerp(Wp, 0.5), 0.042),
                           (E.lerp(Wp, 0.75), 0.046), (S.lerp(E, 0.5), 0.032), (S.lerp(E, 0.9), 0.034)):
                q = Mw @ p
                dn = min(t.find_nearest(q)[3] for t in trees)
                clr = min(clr, dn - rad)
        score = 3.0 * min(clr, 0.03) - prefer_down * c.z       # 净空 ≥ 3 cm 即视为等价, 优先肘部自然下垂
        if score > best_score:
            best_score, best, best_info = score, c, {"elbow": E, "clearance": clr}
    return best, best_info


def aim_arm(assets, side, frame, wrist_world, pole=None, hand_f=None, hand_p=None, key=True):
    """把指定手臂 (L/R) 的腕部摆到世界坐标 wrist_world (解析 IK → 纯 FK 关键帧)。

    pole: 肘部偏向 (世界空间方向); hand_f / hand_p: 手指方向与掌心法线 (世界空间), 省略则手随前臂。
    """
    rig = assets["rig"]
    vals = _fcurve_values(rig, frame)
    Mi = rig.matrix_world.inverted()
    sg = 1.0 if side == "R" else -1.0
    pole_w = Vector(pole) if pole is not None else Vector((sg * 0.75, -0.35, -0.55))
    eulers, info = _arm_ik(rig, side, Mi @ Vector(wrist_world), Mi.to_3x3() @ pole_w,
                           (Mi.to_3x3() @ Vector(hand_f)) if hand_f is not None else None,
                           (Mi.to_3x3() @ Vector(hand_p)) if hand_p is not None else None, vals, {})
    for name, e in eulers.items():
        pb = rig.pose.bones[name]
        e = e.copy()
        e.make_compatible(pb.rotation_euler)
        if key:
            _key_rot(pb, e, frame)
        else:
            pb.rotation_euler = e
    return info


def grip_heart_gear(assets, frame, gear_loc=None, gear_rot_deg=(0.0, 0.0, 0.0), grip_deg=(-115.0, 105.0),
                    curl_deg=(62.0, 55.0), thumb_deg=28.0, auto_pole=True, key_gear=True):
    """双手稳稳捧住金色心脏齿轮: 设定齿轮位姿 + 双臂 IK + 手指抓握, 全部纯 FK 关键帧。

    gear_loc / gear_rot_deg : 心脏齿轮在机器人静止坐标系中的位姿 (可省略 = 不改齿轮)。
    grip_deg               : 左 / 右手在齿顶圆上的抓握角 (自正下方起, 向 +X 为正; ±90 = 左右两侧)。
    auto_pole              : 胸舱门打开时自动搜索不与门 / 门框 / 胸甲相撞的肘位。
    """
    rig, hg = assets["rig"], assets["heart_gear"]
    if gear_loc is not None:
        hg.location = gear_loc
        hg.rotation_euler = [math.radians(a) for a in gear_rot_deg]
        if key_gear:
            hg.keyframe_insert("location", frame=frame)
            hg.keyframe_insert("rotation_euler", frame=frame)
    vals = _fcurve_values(rig, frame)
    cache = {}
    T = rig.matrix_world @ (_pose_mat(rig, "Torso", vals, cache) @ rig.data.bones["Torso"].matrix_local.inverted())
    G = T @ hg.matrix_basis
    Rg = G.to_3x3()
    by = {ob.name: ob for ob in assets["meshes"]}
    hatch = vals.get(('pose.bones["ChestHatch"].rotation_euler', 1), 0.0)
    trees = None
    if auto_pole and abs(hatch) > math.radians(20.0):
        trees = [_world_bvh(assets, by[n], frame, vals, cache)
                 for n in ("ChestHatch_Door", "ChestHatch_Hardware", "Torso_Collar", "Torso_Shell", "Head_Shell")
                 if n in by]
    out = {}
    for side, ang in zip(("L", "R"), grip_deg):
        th = math.radians(ang)
        r_hat = Vector((math.sin(th), 0.0, -math.cos(th)))
        f = (Rg @ Vector((0.0, 1.0, 0.0))).normalized()           # 手指方向 = 齿轮轴向 (朝正面)
        p = -(Rg @ r_hat).normalized()                             # 掌心法线 = 指向齿轮中心
        rr = (Rg @ r_hat).normalized()
        # 掌心贴齿顶圆外缘 (留 4 mm), 掌心位于齿轮中面前移 0.020, 使指节越过正面棱边
        wrist = G @ (r_hat * (GEAR_RA + 0.004 + PALM_HALF_THICK) + Vector((0.0, 0.020 - PALM_CENTER_DIST, 0.0)))
        sg = 1.0 if side == "R" else -1.0
        default_pole = Vector((sg * 0.75, -0.35, -0.55))
        pole, pinfo = default_pole, None
        if trees:
            pole, pinfo = _best_pole(rig, side, wrist, trees, default_pole, vals, cache)
        eulers, info = _arm_ik(rig, side, wrist, pole, f, p, vals, cache)
        for name, e in eulers.items():
            pb = rig.pose.bones[name]
            e = e.copy()
            e.make_compatible(pb.rotation_euler)
            _key_rot(pb, e, frame)
        pose_robot(assets, frame, {
            f"Fingers_{side}": (curl_deg[0], 0.0, 0.0),
            f"FingerTip_{side}": (curl_deg[1], 0.0, 0.0),
            f"Thumb_{side}": (thumb_deg, 0.0, 0.0),
        })
        out[side] = {"wrist": tuple(wrist), "pole": tuple(pole), "clearance": None if pinfo is None else pinfo["clearance"]}
    return out


# ---- 穿模检查 --------------------------------------------------------------
_GROUPS = {
    "door": ("ChestHatch_Door", "ChestHatch_Hardware", "ChestHatch_Glass"),
    "torso": ("Torso_Shell", "Torso_Collar", "Torso_HingeLugs"),
    "head": ("Head_Shell", "Head_SeamBand", "Ear_L", "Ear_R"),
    "arm_L": ("UpperArm_L", "Elbow_Ball_L", "Forearm_L", "Wrist_Ball_L", "Palm_L",
              "Fingers_L", "FingerTips_L", "Thumb_L"),      # 肩球本就嵌在肩座里, 不参与穿模判定
    "arm_R": ("UpperArm_R", "Elbow_Ball_R", "Forearm_R", "Wrist_Ball_R", "Palm_R",
              "Fingers_R", "FingerTips_R", "Thumb_R"),
    "leg_L": ("Hip_Ball_L", "Thigh_L", "Knee_Ball_L", "Shin_L", "Ankle_Ball_L", "Boot_L", "Boot_Sole_L"),
    "leg_R": ("Hip_Ball_R", "Thigh_R", "Knee_Ball_R", "Shin_R", "Ankle_Ball_R", "Boot_R", "Boot_Sole_R"),
    "heart": ("Hero_HeartGear",),
}


def check_clearance(assets, frame: int, pairs=None):
    """返回给定帧互相穿模的 (物体 A, 物体 B) 列表 (BVH 表面相交检测, 逐物体粒度)。"""
    by = {ob.name: ob for ob in assets["meshes"]}
    vals = _fcurve_values(assets["rig"], frame)
    cache = {}
    trees = {}
    for names in _GROUPS.values():
        for n in names:
            if n not in by:
                continue
            M = _heart_world_at(assets, frame, vals, cache) if n == "Hero_HeartGear" else \
                _object_world_at(assets, by[n], frame, vals, cache)
            trees[n] = BVHTree.FromPolygons([M @ v.co for v in by[n].data.vertices],
                                            [tuple(p.vertices) for p in by[n].data.polygons], epsilon=0.0)
    if pairs is None:
        pairs = [("door", "heart"), ("door", "torso"), ("door", "arm_L"), ("door", "arm_R"), ("door", "head"),
                 ("heart", "torso"), ("heart", "arm_L"), ("heart", "arm_R"), ("arm_L", "torso"), ("arm_R", "torso"),
                 ("arm_L", "head"), ("arm_R", "head"), ("arm_L", "leg_L"), ("arm_R", "leg_R")]
    hits = []
    for a, b in pairs:
        for na in _GROUPS.get(a, ()):
            for nb in _GROUPS.get(b, ()):
                if na in trees and nb in trees and trees[na].overlap(trees[nb]):
                    hits.append((na, nb))
    return hits


# ===========================================================================
# 7. 纯 CPU 自测 + QA 四宫格
# ===========================================================================
def _count_drivers():
    n = 0
    for coll in (bpy.data.objects, bpy.data.materials, bpy.data.node_groups, bpy.data.meshes, bpy.data.armatures,
                 bpy.data.lights, bpy.data.cameras, bpy.data.worlds, bpy.data.scenes, bpy.data.images,
                 bpy.data.shape_keys, bpy.data.curves, bpy.data.collections):
        for idb in coll:
            ad = getattr(idb, "animation_data", None)
            if ad:
                n += len(ad.drivers)
    return n


def _world_verts(assets, frame=None):
    pts = []
    for ob in assets["meshes"]:
        M = _object_world_at(assets, ob, frame) if frame is not None else ob.matrix_world
        pts += [M @ v.co for v in ob.data.vertices]
    return pts


def _stage(scene):
    """QA 摄影棚: 石板地 + 冷靛蓝背景 + 太阳 (给地面投影) + 相机。"""
    NPR.configure_anime_color_management(scene, "vibrant")
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.max_bounces = 3
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    bg = (0.105, 0.140, 0.235)
    world = bpy.data.worlds.new("QA_World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (*bg, 1.0)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0
    scene.world = world

    me = bpy.data.meshes.new("QA_Floor")
    n = 72
    verts = [(0.0, 0.0, 0.0)] + [(7.0 * math.cos(2 * math.pi * k / n), 7.0 * math.sin(2 * math.pi * k / n), 0.0) for k in range(n)]
    faces = [(0, 1 + k, 1 + (k + 1) % n) for k in range(n)]
    me.from_pydata(verts, [], faces)
    me.update()
    floor = bpy.data.objects.new("QA_Floor", me)
    scene.collection.objects.link(floor)
    mat = bpy.data.materials.new("QA_FloorMat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = _node(nt, "ShaderNodeOutputMaterial", (600, 0))
    geo = _node(nt, "ShaderNodeNewGeometry", (-600, 0))
    dist = _vmath(nt, "LENGTH", geo.outputs["Position"])
    fac = _maprange(nt, dist, 0.9, 4.2, 0.0, 1.0, "SMOOTHSTEP")
    diff = _node(nt, "ShaderNodeBsdfDiffuse", (0, 100))
    diff.inputs["Color"].default_value = _lin((0.36, 0.29, 0.25))
    emit = _node(nt, "ShaderNodeEmission", (0, -100))
    emit.inputs["Color"].default_value = (*bg, 1.0)
    mix = _node(nt, "ShaderNodeMixShader", (300, 0))
    nt.links.new(fac, mix.inputs[0])
    nt.links.new(diff.outputs[0], mix.inputs[1])
    nt.links.new(emit.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    me.materials.append(mat)

    sun_data = bpy.data.lights.new("QA_Sun", "SUN")
    sun_data.energy = 2.6
    sun_data.angle = math.radians(6.0)
    sun_data.color = (1.0, 0.93, 0.82)
    sun = bpy.data.objects.new("QA_Sun", sun_data)
    scene.collection.objects.link(sun)
    sun.rotation_euler = Vector((0.50, 0.55, 0.67)).normalized().to_track_quat("Z", "Y").to_euler()

    cam_data = bpy.data.cameras.new("QA_Cam")
    cam_data.lens = 50.0
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 100.0
    cam = bpy.data.objects.new("QA_Cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return cam


def _shoot(scene, cam, loc, target, lens, path, res):
    cam.location = loc
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def _compose_sheet(paths_layout, out_path, W=1920, H=1080):
    import numpy as np
    sheet = np.zeros((H, W, 4), dtype=np.float32)
    sheet[..., 3] = 1.0
    for path, (x, y, w, h) in paths_layout:
        img = bpy.data.images.load(path)
        px = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(px)
        sheet[y:y + h, x:x + w, :] = px.reshape(h, w, 4)
        bpy.data.images.remove(img)
    sheet[538:542, :, :3] = 0.02
    sheet[:, 958:962, :3] = 0.02
    sheet[538:542, 1438:1442, :3] = 0.02
    out = bpy.data.images.new("robot_qa_sheet", W, H, alpha=False)
    out.pixels.foreach_set(sheet.ravel())
    out.filepath_raw = out_path
    out.file_format = "PNG"
    out.save()
    bpy.data.images.remove(out)


def _pose_reset(assets, frame: int):
    """把全部骨骼在给定帧重置为静止姿态并打关键帧 (防止上一姿的残留通道渗入)。"""
    for pb in assets["rig"].pose.bones:
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)
        pb.keyframe_insert("rotation_euler", frame=frame)
        pb.keyframe_insert("location", frame=frame)


def _qa_poses(assets):
    """四姿: f1 正面站立 / f2 背侧 (同 f1) / f3 胸舱打开捧出心脏 / f4 坐姿闭眼休眠 (f5 = 开门亮心)。"""
    for f in (1, 3, 5, 4):
        _pose_reset(assets, f)
    # ---- f1 / f2: 站立 ----
    pose_robot(assets, 1, {
        "Pelvis": {"rot": (0.0, 0.0, 0.0), "loc": (0.0, 0.0, 0.0)},
        "Torso": (-2.0, 4.0, 0.0), "Neck": (-3.0, 0.0, 0.0), "Head": (-6.0, -8.0, -5.0),
        "UpperArm_R": (8.0, 0.0, -7.0), "Forearm_R": (18.0, 0.0, 0.0), "Hand_R": (6.0, 0.0, 0.0),
        "Fingers_R": (14.0, 0.0, 0.0), "FingerTip_R": (22.0, 0.0, 0.0), "Thumb_R": (12.0, 0.0, 0.0),
        "UpperArm_L": (10.0, 0.0, 7.0), "Forearm_L": (24.0, 0.0, 0.0), "Hand_L": (8.0, 0.0, 0.0),
        "Fingers_L": (16.0, 0.0, 0.0), "FingerTip_L": (24.0, 0.0, 0.0), "Thumb_L": (14.0, 0.0, 0.0),
        "Thigh_L": (3.0, 0.0, 2.0), "Shin_L": (-5.0, 0.0, 0.0), "Foot_L": (2.0, 0.0, 0.0),
        "Thigh_R": (-2.0, 0.0, -2.0), "Shin_R": (-3.0, 0.0, 0.0), "Foot_R": (5.0, 0.0, 0.0),
    })
    set_hatch_angle(assets, 1, 0.0)
    set_eyelid_close(assets, 1, 0.06)
    set_robot_eye_power(assets, 1, 1.0)
    set_heart_gear_local(assets, 1, HEART_REST, (0.0, 0.0, 0.0))
    set_heart_glow(assets, 1, 0.85)
    for pb in assets["rig"].pose.bones:                       # f2 复制 f1 姿态
        for prop in ("rotation_euler", "location"):
            pb.keyframe_insert(prop, frame=2)
    for fn, args in ((set_hatch_angle, (assets, 2, 0.0)), (set_eyelid_close, (assets, 2, 0.06)),
                     (set_robot_eye_power, (assets, 2, 1.0)),
                     (set_heart_gear_local, (assets, 2, HEART_REST, (0.0, 0.0, 0.0))), (set_heart_glow, (assets, 2, 0.85))):
        fn(*args)

    # ---- f3: 胸舱门打开 105°, 双手捧出金色心脏 ----
    pose_robot(assets, 3, {
        "Pelvis": {"rot": (0.0, 0.0, 0.0), "loc": (0.0, 0.0, 0.0)},
        "Torso": (-4.0, -6.0, 0.0), "Neck": (-4.0, 0.0, 0.0), "Head": (-12.0, 6.0, 4.0),
        "Thigh_L": (0.0, 0.0, 2.0), "Thigh_R": (0.0, 0.0, -2.0),
        "Shin_L": (-2.0, 0.0, 0.0), "Shin_R": (-2.0, 0.0, 0.0), "Foot_L": (2.0, 0.0, 0.0), "Foot_R": (2.0, 0.0, 0.0),
    })
    set_hatch_angle(assets, 3, 105.0)
    set_eyelid_close(assets, 3, 0.22)
    set_robot_eye_power(assets, 3, 0.82)
    grip = grip_heart_gear(assets, 3, gear_loc=(0.040, 0.290, 0.715), gear_rot_deg=(-10.0, 0.0, -5.0),
                           grip_deg=(-124.0, 100.0))
    set_heart_glow(assets, 3, 1.0)

    # ---- f5: 胸舱门打开, 心脏仍在胸腔内发光 (reveal) ----
    pose_robot(assets, 5, {
        "Pelvis": {"rot": (0.0, 0.0, 0.0), "loc": (0.0, 0.0, 0.0)},
        "Torso": (-3.0, 0.0, 0.0), "Neck": (-5.0, 0.0, 0.0), "Head": (-17.0, 5.0, 2.0),
        "UpperArm_R": (26.0, 0.0, -6.0), "Forearm_R": (72.0, 0.0, 0.0), "Hand_R": (10.0, 0.0, 0.0),
        "Fingers_R": (22.0, 0.0, 0.0), "FingerTip_R": (30.0, 0.0, 0.0), "Thumb_R": (18.0, 0.0, 0.0),
        "UpperArm_L": (6.0, 0.0, 9.0), "Forearm_L": (22.0, 0.0, 0.0), "Hand_L": (8.0, 0.0, 0.0),
        "Fingers_L": (16.0, 0.0, 0.0), "FingerTip_L": (24.0, 0.0, 0.0), "Thumb_L": (14.0, 0.0, 0.0),
    })
    set_hatch_angle(assets, 5, 105.0)
    set_eyelid_close(assets, 5, 0.18)
    set_robot_eye_power(assets, 5, 0.95)
    set_heart_gear_local(assets, 5, HEART_REST, (0.0, 20.0, 0.0))
    set_heart_glow(assets, 5, 1.0)

    # ---- f4: 坐姿闭眼休眠 (心脏已嵌入钟楼轴心) ----
    pose_robot(assets, 4, {
        "Torso": (9.0, 0.0, 0.0), "Neck": (4.0, 0.0, 0.0), "Head": (6.0, 10.0, -9.0),
        "Pelvis": (0.0, 0.0, 0.0),
        "Thigh_L": (84.0, 0.0, 6.0), "Shin_L": (-8.0, 0.0, 0.0), "Foot_L": (29.0, 0.0, 0.0),
        "Thigh_R": (82.0, 0.0, -6.0), "Shin_R": (-6.0, 0.0, 0.0), "Foot_R": (19.0, 0.0, 0.0),
        "Shoulder_L": (0.0, 0.0, 0.0), "Shoulder_R": (0.0, 0.0, 0.0),
    })
    # 二分求骨盆下沉量, 使坐姿最低点严格贴 Z = 0
    pb = assets["rig"].pose.bones["Pelvis"]

    def min_z_at(drop):
        pb.location = (0.0, drop, 0.0)
        pb.keyframe_insert("location", frame=4)
        return min(p.z for p in _world_verts(assets, 4))

    lo, hi = -0.45, 0.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if min_z_at(mid) > 0.0:
            hi = mid
        else:
            lo = mid
    min_z_at(0.5 * (lo + hi))
    set_hatch_angle(assets, 4, 0.0)
    set_eyelid_close(assets, 4, 1.0)
    set_robot_eye_power(assets, 4, 0.14)
    set_heart_gear_seated(assets, 4, 0.0)
    set_heart_glow(assets, 4, 0.0)
    set_heart_gear_visible(assets, 1, True)                  # QA 图中隐藏已嵌入钟楼的心脏
    set_heart_gear_visible(assets, 4, False)
    set_heart_gear_visible(assets, 5, True)
    # 双手自然垂放于身侧地面
    for side, sg in (("L", -1.0), ("R", 1.0)):
        aim_arm(assets, side, 4, (sg * 0.335, 0.105, 0.040), pole=(sg * 0.8, -0.55, -0.1),
                hand_f=(sg * 0.25, 0.95, -0.12), hand_p=(0.0, 0.0, -1.0))
        pose_robot(assets, 4, {f"Fingers_{side}": (10.0, 0.0, 0.0), f"FingerTip_{side}": (14.0, 0.0, 0.0),
                               f"Thumb_{side}": (8.0, 0.0, 0.0)})
    return grip


def _selftest(render=True):
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    assets = build_clock_robot(scene)
    rig = assets["rig"]
    errors = []

    # 1) 零 Driver / 零 FONT
    nd = _count_drivers()
    if nd:
        errors.append(f"存在 {nd} 个 Driver")
    fonts = [o.name for o in bpy.data.objects if o.type == "FONT"]
    if fonts:
        errors.append(f"存在 FONT 物体: {fonts}")

    # 2) 静止姿态: 总高 / 脚底 / NaN
    bpy.context.view_layer.update()
    pts = _world_verts(assets)
    bad = [p for p in pts if not all(math.isfinite(c) for c in p)]
    if bad:
        errors.append(f"NaN/Inf 顶点 {len(bad)} 个")
    min_z = min(p.z for p in pts)
    max_z = max(p.z for p in pts)
    height = max_z - min_z
    if not (1.05 <= height <= 1.18):
        errors.append(f"总高 {height:.4f} m 超出 [1.05, 1.18]")
    if abs(min_z) >= 0.005:
        errors.append(f"脚底 min_z = {min_z:.5f} m")
    for ob in assets["meshes"]:
        if any(not math.isfinite(c) for row in ob.matrix_world for c in row):
            errors.append(f"{ob.name} 矩阵含 NaN")

    # 3) 姿态与穿模
    grip = _qa_poses(assets)
    for f in (1, 3, 4):
        for pb in rig.pose.bones:
            if any(not math.isfinite(c) for row in pb.matrix for c in row):
                errors.append(f"f{f} 骨骼 {pb.name} 矩阵含 NaN")
    # 胸舱门 105° 与心脏齿轮零穿模 (同时检查 0°)
    for f, ang in ((1, 0.0), (3, 105.0)):
        hits = check_clearance(assets, f, pairs=[("door", "heart"), ("door", "torso"), ("heart", "torso")])
        if hits:
            errors.append(f"f{f} (舱门 {ang:.0f}°) 穿模: {hits}")
    hits3 = check_clearance(assets, 3, pairs=[("door", "arm_L"), ("door", "arm_R"), ("heart", "arm_L"),
                                             ("heart", "arm_R"), ("arm_L", "torso"), ("arm_R", "torso")])
    if hits3:
        errors.append(f"f3 捧心姿态穿模: {hits3}")
    hits4 = check_clearance(assets, 4, pairs=[("arm_L", "leg_L"), ("arm_R", "leg_R"), ("arm_L", "torso"), ("arm_R", "torso")])
    if hits4:
        errors.append(f"f4 坐姿穿模: {hits4}")

    # 4) 关键帧行为校验
    scene.frame_set(3)
    bpy.context.view_layer.update()
    door = next(o for o in assets["meshes"] if o.name == "ChestHatch_Door")
    dc = sum((door.matrix_world @ Vector(c) for c in door.bound_box), Vector()) / 8.0
    if not (dc.y > 0.25 and dc.z < 0.50):
        errors.append(f"舱门 105° 开启方向错误 (应向下翻开): 门心 {tuple(round(c, 3) for c in dc)}")
    lid = next(o for o in assets["meshes"] if o.name == "Eyelid_Upper_L")
    rim = next(o for o in assets["meshes"] if o.name == "Eye_Rim_L")
    rel = {}
    for f in (1, 4):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        lid_c = sum((lid.matrix_world @ Vector(c) for c in lid.bound_box), Vector()) / 8.0
        rel[f] = lid_c.y - rim.matrix_world.translation.y
    if not (rel[4] > rel[1] + 0.010):
        errors.append(f"眼睑闭合方向错误: 相对眼心 y 偏移 f1={rel[1]:.4f} f4={rel[4]:.4f}")
    scene.frame_set(1)
    nd = _count_drivers()
    if nd:
        errors.append(f"打关键帧后出现 {nd} 个 Driver")
    fonts = [o.name for o in bpy.data.objects if o.type == "FONT"]
    if fonts:
        errors.append(f"打关键帧后出现 FONT 物体: {fonts}")

    print(f"[robot] rest height = {height:.4f} m, min_z = {min_z:.5f} m, max_z = {max_z:.4f} m")
    print(f"[robot] grip f3: {grip}")
    print(f"[robot] drivers = {nd}, FONT = {len(fonts)}, meshes = {len(assets['meshes'])}, bones = {len(rig.data.bones)}")

    # 5) 四姿渲染 → output/robot_qa_sheet.png
    out_path = os.path.join(FS.OUT_DIR, "robot_qa_sheet.png")
    if render:
        os.makedirs(FS.OUT_DIR, exist_ok=True)
        cam = _stage(scene)
        tmp = tempfile.mkdtemp(prefix="robot_qa_")
        front_key = (0.52, 0.55, 0.65)
        set_robot_key_light(assets, 1, front_key)
        set_robot_key_light(assets, 2, tuple(KEY_LIGHT_DIR))
        set_robot_key_light(assets, 3, front_key)
        set_robot_key_light(assets, 4, front_key)
        set_robot_key_light(assets, 5, front_key)
        for fc in NPR._iter_fcurves(rig):                    # 姿态关键帧保持线性 (本自测不做缓动)
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
        shots = [
            (1, (1.10, 3.05, 0.80), (0.0, 0.0, 0.57), 50.0, (960, 540), (0, 540)),
            (2, (-1.45, -3.15, 0.86), (0.0, 0.0, 0.57), 85.0, (480, 540), (960, 540)),
            (2, (3.70, 0.35, 0.72), (0.0, 0.03, 0.57), 85.0, (480, 540), (1440, 540)),
            (5, (0.40, 1.02, 0.84), (0.0, 0.18, 0.67), 50.0, (480, 540), (0, 0)),
            (3, (0.62, 1.45, 1.00), (0.02, 0.22, 0.76), 50.0, (480, 540), (480, 0)),
            (4, (1.55, 2.35, 0.62), (0.0, 0.14, 0.37), 50.0, (960, 540), (960, 0)),
        ]
        layout = []
        for i, (f, loc, tgt, lens, res, (x, y)) in enumerate(shots):
            scene.frame_set(f)
            bpy.context.view_layer.update()
            p = os.path.join(tmp, f"panel_{i}.png")
            _shoot(scene, cam, loc, tgt, lens, p, res)
            layout.append((p, (x, y, res[0], res[1])))
            print(f"[robot] rendered panel {i} (frame {f}) {res}")
        _compose_sheet(layout, out_path)
        for p, _ in layout:
            try:
                os.remove(p)
            except OSError:
                pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass
        print(f"[robot] QA sheet -> {out_path} ({os.path.getsize(out_path)} bytes)")

    if errors:
        for e in errors:
            print("[robot][FAIL]", e)
        raise AssertionError("CLOCK-ROBOT-01 自测未通过: " + "; ".join(errors))
    print(f"[robot] SELFTEST PASS ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    if bpy is None:
        print("mod_clock_robot: 纯 Python 导入 OK (在 Blender 内运行以执行完整自测)")
    else:
        _selftest(render="--no-render" not in sys.argv)
