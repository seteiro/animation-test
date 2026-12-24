# -*- coding: utf-8 -*-
"""
mod_maiyatang.py — 3D 盲盒手办级「麦芽糖」(MiniMax 官方桌宠 octopus-girl-v2)
===========================================================================
建模 / 绑定 / 5 套表情系统 / 纯 CPU 自测与三视图验收渲染。

冻结契约 (src/film_spec.py):
  * MAIYATANG_SPEC   身高/头半径/肩高/臂长/reach_z
  * MAIYATANG_BONES  20 根骨骼, 全部 rotation_mode='XYZ'
  * expr_mode 0..4 / eye_blink 0..1 / clip_glow 0.2..2.5

世界坐标契约:
  * 麦芽糖默认朝向 -Y (面向镜头), Rig 对象原点在脚底中心 (0,0,0)
  * 世界位移/朝向 -> Rig Object 的 location / rotation_euler.z
  * 表演动作 -> pose bones

骨骼局部轴约定 (全部 align_roll 到"前方"):
  * 脊柱类 (Root/Pelvis/Torso/Head/SantaHat, 骨头朝上):
      local X = 世界 +X, local Y = 世界 +Z(上), local Z = 世界 -Y(前)
      location = (右, 上, 前)   rot.x = 前倾(+)/后仰(-)  rot.y = 左转(+)/右转(-)
      rot.z = 左歪(+)/右歪(-)
  * 手臂 (Arm_*_Upper/Lower, Hand_*): 骨头沿手臂方向, local Z = 前
      rot.x > 0 向前摆 (左右手一致)
      rot.z > 0 左臂外展上举 / 右臂内收 (右臂上举请用 rot.z < 0)
  * 腿 (Leg_*, 骨头朝下): rot.x > 0 向前踢/坐姿
  * 脚 (Foot_*, 骨头朝脚尖): rot.x < 0 踮脚(脚尖下压)
  * 发辫 (HairCurl_*/HairBack_*): 骨头沿发辫向下, rot.x/rot.z 摆动
  * 全部骨骼 inherit_scale='NONE' -> 只有自身 scale 会拉伸自己的网格,
    Pelvis/Torso/Leg 可以自由做挤压拉伸而不会把头/手脚拉变形。

必须导出的 API:
  build_maiyatang(scene) -> dict
      返回 {"rig", "collection", "meshes", "materials", "nodes", "spec"}
      nodes = {"expr_mode", "eye_blink", "clip_glow", "clip_glow_halo"} 着色器 Value 节点
  set_maiyatang_expression(assets, frame, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
      expr_mode 阶跃插值, eye_blink / clip_glow 平滑插值; 同时写 rig["expr_*"] 便于审计
  pose_maiyatang_reach_check(rig) -> 世界空间指尖最高 Z (踮脚 + 拉伸 + 双臂上举)
  pose_maiyatang_hat_slide(rig)   -> 圣诞帽滑落盖住眼睛 (Shot3 f296)
  _reset_pose(rig)                -> 全部 pose bone 归零

表情贴图: numpy 逐像素程序化绘制 5 格 512x512 图集 + 眨眼眼睑图,
  全部 bpy.data.images.new + pack() 进 .blend, 零外部依赖, CPU/GPU 渲染都稳定.
  着色器 Value 节点直接打关键帧 (无 Python driver, 不触发 autoexec 限制).

注意: film_spec.MAIYATANG_BONES 实际是 19 根骨骼 (任务书写的 "20 根" 为笔误),
  本模块严格按 film_spec 的 19 根实现, 自测按 film_spec 列表逐根校验.

自测 (纯 CPU, 严禁 GPU):
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P src/mod_maiyatang.py
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import film_spec  # noqa: E402

SPEC = film_spec.MAIYATANG_SPEC
BONES = film_spec.MAIYATANG_BONES

COLL_NAME = "Hero_Maiyatang"
RIG_NAME = "Maiyatang_Rig"

# ---------------------------------------------------------------------------
# 尺寸常量 (米)
# ---------------------------------------------------------------------------
HEAD_C = Vector((0.0, 0.0, 0.209))
HEAD_RX, HEAD_RY, HEAD_RZ = 0.062, 0.058, 0.060      # 头宽 0.124
FACE_PHI_MAX = math.radians(70.0)                    # 脸贴图覆盖的方位角半宽
FACE_Z0, FACE_Z1 = 0.152, 0.268                      # 脸贴图覆盖的 Z 范围
FACE_R_REF = 0.0595                                  # 贴图 s 坐标参考半径
CELL = 512                                           # 表情图集单格分辨率

EYE_S = 0.0260          # 眼睛中心 (贴图弧长坐标)
EYE_Z = 0.1970
EYE_RX = 0.0172
EYE_RZ = 0.0195

SHOULDER_X = 0.038
SHOULDER_Z = 0.128
ARM_UPPER = 0.036
ARM_LOWER = 0.034
HAND_LEN = 0.025
ARM_LEN = ARM_UPPER + ARM_LOWER + HAND_LEN           # 0.095
ARM_REST_OUT_DEG = 28.0                              # 休息姿态手臂外张角

HIP_X = 0.017
HIP_Z = 0.088
ANKLE_Z = 0.020
PELVIS_TOP = 0.108
TORSO_TOP = 0.150

SKIN_HEX = "#ffd0b8"
HAIR_TOP_HEX = "#ff86a8"
HAIR_TIP_HEX = "#ee4a78"

# 踮脚 + 伸展 + 双臂上举 的 reach 姿势参数 (动画师可直接照抄)
REACH_POSE = {
    "tiptoe_deg": 38.0,      # 脚尖下压角 (脚尖不离地)
    "pelvis_lift": 0.055,    # Pelvis 向上位移 (m)
    "pelvis_scale": 1.70,    # Pelvis 沿自身 Y 拉伸
    "torso_scale": 2.00,     # Torso 沿自身 Y 拉伸
    "shrug_up": 0.014,       # 肩关节上提
    "shrug_out": 0.008,      # 肩关节外展
    "arm_raise_deg": 35.0,   # 上举后手臂与竖直向上的夹角 (避开大头)
}

# 圣诞帽滑落盖眼姿势 (世界空间目标: 帽底中心 + 前倾角)
HAT_SLIDE = {"center": (0.0, -0.062, 0.211), "pitch_deg": 78.0}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _clamp01(t):
    return 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)


def smooth01(t):
    t = _clamp01(t)
    return t * t * (3.0 - 2.0 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def srgb_to_lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hexrgb(h):
    """'#rrggbb' -> sRGB 浮点三元组 (贴图用, 不做线性化)."""
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def srgb(h):
    """'#rrggbb' -> 线性 RGB (材质用)."""
    return tuple(srgb_to_lin(c) for c in hexrgb(h))


def wrap_pi(a):
    while a > math.pi:
        a -= 2.0 * math.pi
    while a < -math.pi:
        a += 2.0 * math.pi
    return a


# ---------------------------------------------------------------------------
# 网格构建器
# ---------------------------------------------------------------------------
class MeshBuilder:
    """累积顶点/面/材质槽, 最后一次性生成 Object."""

    def __init__(self):
        self.verts = []
        self.faces = []
        self.fmat = []

    def add(self, verts, faces, mat=0):
        base = len(self.verts)
        self.verts.extend(Vector(v) for v in verts)
        for f in faces:
            self.faces.append(tuple(base + i for i in f))
            self.fmat.append(mat)
        return base

    def build(self, name, mats, collection, subsurf=0, smooth=True):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(v) for v in self.verts], [], self.faces)
        for m in mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.fmat)
        me.polygons.foreach_set("use_smooth", [bool(smooth)] * len(me.polygons))
        me.update()
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
        me.update()
        ob = bpy.data.objects.new(name, me)
        collection.objects.link(ob)
        if subsurf:
            mod = ob.modifiers.new("Subsurf", "SUBSURF")
            mod.levels = subsurf
            mod.render_levels = subsurf
        return ob


def build_grid(rows, close_u=False, close_v=False, collapse_first=False,
               collapse_last=False, flip=False):
    """rows: List[List[Vector]] -> (verts, faces). 首/末行可塌缩成极点."""
    nu = len(rows[0])
    nv = len(rows)
    verts = []
    idx = []
    for j, row in enumerate(rows):
        if (j == 0 and collapse_first) or (j == nv - 1 and collapse_last):
            c = Vector((0.0, 0.0, 0.0))
            for p in row:
                c += Vector(p)
            c /= len(row)
            idx.append([len(verts)] * nu)
            verts.append(c)
        else:
            base = len(verts)
            idx.append(list(range(base, base + nu)))
            verts.extend(Vector(p) for p in row)
    faces = []
    for j in range(nv if close_v else nv - 1):
        a_row = idx[j]
        b_row = idx[(j + 1) % nv]
        for i in range(nu if close_u else nu - 1):
            i2 = (i + 1) % nu
            quad = [a_row[i], a_row[i2], b_row[i2], b_row[i]]
            q = []
            for v in quad:
                if v not in q:
                    q.append(v)
            if len(q) >= 3:
                faces.append(tuple(q) if not flip else tuple(reversed(q)))
    return verts, faces


def tube(path, radii, seg=16, cap_start=True, cap_end=True,
         up=Vector((0.0, 0.0, 1.0)), twist=0.0, cap_steps=4):
    """沿折线放样圆管 (椭圆截面), 两端半球封口."""
    P = [Vector(p) for p in path]
    n = len(P)
    if not isinstance(radii, (list, tuple)):
        radii = [radii] * n
    rad = []
    for r in radii:
        if isinstance(r, (list, tuple)):
            rad.append((float(r[0]), float(r[1])))
        else:
            rad.append((float(r), float(r)))

    T = []
    for i in range(n):
        if i == 0:
            t = P[1] - P[0]
        elif i == n - 1:
            t = P[-1] - P[-2]
        else:
            t = P[i + 1] - P[i - 1]
        T.append(t.normalized())

    u = Vector(up)
    if abs(T[0].dot(u)) > 0.95:
        u = Vector((1.0, 0.0, 0.0))
    N = (u - T[0] * u.dot(T[0])).normalized()
    frames = []
    for i in range(n):
        t = T[i]
        N = N - t * N.dot(t)
        if N.length < 1e-7:
            N = t.orthogonal()
        N.normalize()
        B = t.cross(N)
        frames.append((N.copy(), B.copy()))

    rows = []
    if cap_start:
        ra, rb = rad[0]
        rm = min(ra, rb)
        for k in range(cap_steps, 0, -1):
            a = (k / cap_steps) * math.pi / 2.0
            rows.append((P[0] - T[0] * (math.sin(a) * rm), frames[0][0], frames[0][1],
                         math.cos(a) * ra, math.cos(a) * rb))
    for i in range(n):
        rows.append((P[i], frames[i][0], frames[i][1], rad[i][0], rad[i][1]))
    if cap_end:
        ra, rb = rad[-1]
        rm = min(ra, rb)
        for k in range(1, cap_steps + 1):
            a = (k / cap_steps) * math.pi / 2.0
            rows.append((P[-1] + T[-1] * (math.sin(a) * rm), frames[-1][0], frames[-1][1],
                         math.cos(a) * ra, math.cos(a) * rb))

    ring_rows = []
    for (c, nn, bb, ra, rb) in rows:
        ring = []
        for j in range(seg):
            a = 2.0 * math.pi * j / seg + twist
            ring.append(c + nn * (ra * math.cos(a)) + bb * (rb * math.sin(a)))
        ring_rows.append(ring)
    return build_grid(ring_rows, close_u=True,
                      collapse_first=cap_start, collapse_last=cap_end)


def ellipsoid(center, radii, rot=None, nu=28, nv=14):
    """UV 椭球 (rot 为 3x3 矩阵)."""
    c = Vector(center)
    rot = rot if rot is not None else Matrix.Identity(3)
    rx, ry, rz = radii
    rows = []
    for j in range(nv + 1):
        th = -math.pi / 2.0 + math.pi * j / nv
        ct, st = math.cos(th), math.sin(th)
        row = []
        for i in range(nu):
            ph = 2.0 * math.pi * i / nu
            p = Vector((rx * ct * math.cos(ph), ry * ct * math.sin(ph), rz * st))
            row.append(c + rot @ p)
        rows.append(row)
    return build_grid(rows, close_u=True, collapse_first=True, collapse_last=True)


def torus(center, R, r, rot=None, nu=40, nv=12, squash=1.0):
    """圆环 (rot 把局部 Z 轴转到环轴向)."""
    c = Vector(center)
    rot = rot if rot is not None else Matrix.Identity(3)
    rows = []
    for j in range(nv):
        a = 2.0 * math.pi * j / nv
        row = []
        for i in range(nu):
            b = 2.0 * math.pi * i / nu
            rr = R + r * math.cos(a)
            p = Vector((rr * math.cos(b), rr * math.sin(b), r * squash * math.sin(a)))
            row.append(c + rot @ p)
        rows.append(row)
    return build_grid(rows, close_u=True, close_v=True)


def revolve(profile, nu=40, y_scale=1.0, mod=None, cap_top=False, cap_bottom=False):
    """绕 Z 轴旋转成型. profile: [(r, z), ...]; mod(phi, k) -> 半径倍率."""
    rows = []
    for k, (r, z) in enumerate(profile):
        row = []
        for i in range(nu):
            ph = 2.0 * math.pi * i / nu
            rr = r * (mod(ph, k) if mod else 1.0)
            row.append(Vector((rr * math.cos(ph), rr * math.sin(ph) * y_scale, z)))
        rows.append(row)
    return build_grid(rows, close_u=True, collapse_first=cap_top, collapse_last=cap_bottom)


def dome(center, normal, radius, height, seg=14, rings=5, skirt=0.0012):
    """吸盘凸起: 贴表面的扁圆顶 (含一圈埋入裙边)."""
    c = Vector(center)
    n = Vector(normal).normalized()
    t1 = n.orthogonal().normalized()
    t2 = n.cross(t1)
    rows = []
    row = [c + (t1 * math.cos(2 * math.pi * i / seg) + t2 * math.sin(2 * math.pi * i / seg)) * (radius * 1.06)
           - n * skirt for i in range(seg)]
    rows.append(row)
    for k in range(rings + 1):
        a = (k / rings) * math.pi / 2.0
        row = []
        for i in range(seg):
            ph = 2 * math.pi * i / seg
            row.append(c + (t1 * math.cos(ph) + t2 * math.sin(ph)) * (radius * math.cos(a))
                       + n * (height * math.sin(a)))
        rows.append(row)
    return build_grid(rows, close_u=True, collapse_last=True)


def frame_from(normal, up_hint=Vector((0.0, 0.0, 1.0))):
    """返回 3x3 矩阵: 列 = (right, up, normal)."""
    n = Vector(normal).normalized()
    u = Vector(up_hint)
    if abs(n.dot(u)) > 0.95:
        u = Vector((0.0, -1.0, 0.0))
    r = u.cross(n).normalized()
    up = n.cross(r).normalized()
    return Matrix((r, up, n)).transposed()


def fluffify(ob, amp=0.0012, freq=320.0, seed=0.0):
    """沿法线做平滑噪声位移 -> 蓬松绒毛/毛球质感."""
    me = ob.data
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    no = np.empty(n * 3, np.float32)
    me.vertices.foreach_get("normal", no)
    no = no.reshape(-1, 3)
    p = co * freq + seed
    d = (np.sin(p[:, 0] + np.cos(p[:, 1] * 1.3 + seed)) *
         np.sin(p[:, 1] * 1.1 + np.cos(p[:, 2] * 0.9 + seed)) *
         np.sin(p[:, 2] * 1.2 + np.cos(p[:, 0] * 1.4 + seed * 2.0)))
    co = co + no * (d * amp)[:, None]
    me.vertices.foreach_set("co", co.ravel())
    me.update()


def parent_to_bone(ob, rig, bone_name):
    """刚性骨骼父子 (无权重), 保持世界静止姿态不变."""
    b = rig.data.bones[bone_name]
    ob.parent = rig
    ob.parent_type = "BONE"
    ob.parent_bone = bone_name
    ob.matrix_parent_inverse = (
        rig.matrix_world @ b.matrix_local @ Matrix.Translation((0.0, b.length, 0.0))
    ).inverted()


# ---------------------------------------------------------------------------
# 头部解析曲面 (头壳 / 发壳 / 刘海 / 发卡 全部共用, 保证零穿插)
# ---------------------------------------------------------------------------
def head_point(phi, theta, offset=0.0):
    """phi: 方位角 (0=正前方 -Y, +X 为正); theta: 仰角. 返回头部表面点."""
    ct = math.cos(theta)
    st = math.sin(theta)
    dx = math.sin(phi) * ct
    dy = -math.cos(phi) * ct
    dz = st
    r = 1.0 / math.sqrt((dx / HEAD_RX) ** 2 + (dy / HEAD_RY) ** 2 + (dz / HEAD_RZ) ** 2)
    p = Vector((dx * r, dy * r, dz * r))
    if dz < 0.0:
        t = -dz
        cheek = 1.0 + 0.05 * math.exp(-((t - 0.30) / 0.22) ** 2) - 0.13 * t ** 2.2
        p.x *= cheek
        p.y *= (1.0 - 0.08 * t ** 2.2)
        if dy < 0.0:
            p.y -= 0.0035 * t * (-dy)          # 柔和下巴略微前翘
    if offset:
        p += p.normalized() * offset
    return HEAD_C + p


def hairline_theta(phi):
    """发际线 (发壳下缘) 仰角: 齐刘海 5 簇 + 鬓角 + 后发."""
    deg = abs(math.degrees(wrap_pi(phi)))
    if deg <= 50.0:
        th = 15.5 - 4.6 * math.cos(deg / 50.0 * math.pi * 2.5)
    elif deg <= 68.0:
        th = 15.5 + (-46.0 - 15.5) * smooth01((deg - 50.0) / 18.0)
    elif deg <= 105.0:
        th = -46.0
    else:
        th = -46.0 + (-52.0 + 46.0) * smooth01((deg - 105.0) / 75.0)
    return math.radians(th)


def hair_shell_point(phi, v):
    """v: 0=头顶极点 .. 1=发际线."""
    th = math.pi / 2.0 + (hairline_theta(phi) - math.pi / 2.0) * v
    off = 0.0045 + 0.0030 * smooth01((v - 0.45) / 0.55)
    return head_point(phi, th, off)


# ---------------------------------------------------------------------------
# 表情图集 (numpy 逐像素程序化绘制 -> bpy.data.images.new -> pack())
# ---------------------------------------------------------------------------
def _cell_ctx():
    n = CELL
    s = ((np.arange(n) + 0.5) / n * 2.0 - 1.0) * (FACE_PHI_MAX * FACE_R_REF)
    z = FACE_Z0 + (np.arange(n) + 0.5) / n * (FACE_Z1 - FACE_Z0)
    S, Z = np.meshgrid(s.astype(np.float32), z.astype(np.float32))
    return S, Z, float(s[1] - s[0]), float(z[1] - z[0])


def _aa(d, px):
    return np.clip(0.5 - d / px, 0.0, 1.0)


def _m_ellipse(S, Z, cx, cz, rx, rz):
    return (np.sqrt(((S - cx) / rx) ** 2 + ((Z - cz) / rz) ** 2) - 1.0) * min(rx, rz)


def _m_poly(S, Z, pts):
    d = np.full(S.shape, 1e9, np.float32)
    for (x0, z0), (x1, z1) in zip(pts[:-1], pts[1:]):
        dx, dz = x1 - x0, z1 - z0
        L2 = dx * dx + dz * dz
        if L2 < 1e-14:
            d = np.minimum(d, np.hypot(S - x0, Z - z0))
            continue
        t = np.clip(((S - x0) * dx + (Z - z0) * dz) / L2, 0.0, 1.0)
        d = np.minimum(d, np.hypot(S - (x0 + t * dx), Z - (z0 + t * dz)))
    return d


def _stroke(S, Z, pts, width, px):
    return _aa(_m_poly(S, Z, pts) - width * 0.5, px)


def _m_star(S, Z, cx, cz, a, b, p=0.55):
    x = np.abs(S - cx) / a
    y = np.abs(Z - cz) / b
    return (np.power(np.power(x, p) + np.power(y, p), 1.0 / p) - 1.0) * min(a, b)


def _mix3(t, c0, c1, c2):
    c0 = np.asarray(c0, np.float32)
    c1 = np.asarray(c1, np.float32)
    c2 = np.asarray(c2, np.float32)
    w0 = np.clip(1.0 - 2.0 * t, 0.0, 1.0)[..., None]
    w2 = np.clip(2.0 * t - 1.0, 0.0, 1.0)[..., None]
    w1 = 1.0 - w0 - w2
    return c0 * w0 + c1 * w1 + c2 * w2


def _over(img, rgb, a):
    a = np.clip(a, 0.0, 1.0).astype(np.float32)
    oa = img[..., 3]
    na = a + oa * (1.0 - a)
    rgb = np.asarray(rgb, np.float32)
    if rgb.ndim == 1:
        rgb = np.broadcast_to(rgb, img[..., :3].shape)
    num = rgb * a[..., None] + img[..., :3] * (oa * (1.0 - a))[..., None]
    img[..., :3] = np.where(na[..., None] > 1e-6, num / np.maximum(na[..., None], 1e-6), 0.0)
    img[..., 3] = na


LASH_HEX = "#2b1222"

BLUSH = {
    0: ("#ff8a8a", 0.44, 0.0125, 0.0075),
    1: ("#ff4a44", 0.82, 0.0155, 0.0105),
    2: ("#ff8a8a", 0.34, 0.0120, 0.0070),
    3: ("#ff8a8a", 0.48, 0.0130, 0.0080),
    4: ("#ff5a5a", 0.68, 0.0150, 0.0095),
}


def _paint_iris(img, Sm, Zm, px, irx, irz, icz, c_top, c_mid, c_bot,
                pupil=0.38, ring="#7a1444", glow=0.8):
    d = _m_ellipse(Sm, Zm, 0.0, icz, irx, irz)
    a = _aa(d, px)
    t = np.clip((Zm - (icz - irz)) / (2.0 * irz), 0.0, 1.0)
    _over(img, _mix3(t, hexrgb(c_bot), hexrgb(c_mid), hexrgb(c_top)), a)
    _over(img, hexrgb(ring), _aa(np.abs(d + 0.0005) - 0.0008, px) * 0.85)
    sh = np.clip((Zm - icz - irz * 0.28) / (irz * 0.62), 0.0, 1.0)
    _over(img, hexrgb("#4a0c30"), sh * a * 0.55)
    d = _m_ellipse(Sm, Zm, 0.0, icz + irz * 0.06, irx * pupil, irz * pupil * 1.12)
    _over(img, hexrgb("#4e0c30"), _aa(d, px) * 0.90)
    if glow > 0.0:
        g = np.exp(-((Sm / (irx * 0.72)) ** 2 + ((Zm - (icz - irz * 0.62)) / (irz * 0.30)) ** 2))
        _over(img, hexrgb("#fff3b8"), g * a * glow)


def _paint_lashes(img, Sm, Zm, px, rx, rz, wing=1.0, band=1.075):
    outer = _aa(_m_ellipse(Sm, Zm, 0.0, 0.0006, rx * band, rz * band * 1.02), px)
    inner = _aa(_m_ellipse(Sm, Zm, 0.0, -0.0010, rx * 0.985, rz * 0.975), px)
    gate = np.clip((Zm + rz * 0.30) / (rz * 0.45), 0.0, 1.0)
    _over(img, hexrgb(LASH_HEX), outer * (1.0 - inner) * gate)
    _over(img, hexrgb(LASH_HEX),
          _stroke(Sm, Zm, [(rx * 0.90, rz * 0.36), (rx * 1.30, rz * 0.66)], 0.0030 * wing, px))
    _over(img, hexrgb(LASH_HEX),
          _stroke(Sm, Zm, [(rx * 0.98, rz * 0.12), (rx * 1.22, rz * 0.28)], 0.0022 * wing, px))
    low = _aa(np.abs(_m_ellipse(Sm, Zm, 0.0, 0.0, rx, rz)) - 0.0003, px)
    gate2 = (np.clip((-Zm - rz * 0.35) / (rz * 0.40), 0.0, 1.0) *
             np.clip((Sm + rx * 0.10) / (rx * 0.50), 0.0, 1.0))
    _over(img, hexrgb(LASH_HEX), low * gate2 * 0.8)


def _paint_highlights(img, Sm, Zm, px, side, scale=1.0):
    _over(img, (1, 1, 1),
          _aa(_m_ellipse(Sm, Zm, -0.0058 * side, 0.0080, 0.0042 * scale, 0.0048 * scale), px))
    _over(img, (1, 1, 1),
          _aa(_m_ellipse(Sm, Zm, 0.0062, -0.0070, 0.0020 * scale, 0.0022 * scale), px))
    _over(img, (1, 1, 1),
          _aa(_m_ellipse(Sm, Zm, 0.0050, 0.0062, 0.0011, 0.0012), px) * 0.9)


def _paint_eye(img, S, Z, px, side, mode):
    cx = side * EYE_S
    Sm = (S - cx) * side          # 外眼角方向为 +
    Zm = Z - EYE_Z
    rx, rz = EYE_RX, EYE_RZ

    if mode == 1:                 # puffed_effort: > <
        pts = [(rx * 0.92, rz * 0.60), (-rx * 0.62, 0.0), (rx * 0.92, -rz * 0.60)]
        _over(img, hexrgb(LASH_HEX), _stroke(Sm, Zm, pts, 0.0036, px))
        return

    if mode == 2:                 # dizzy_oof: 螺旋圈眼 + 泪珠
        n = 170
        pts = []
        for k in range(n + 1):
            t = k / n
            ang = t * 2.0 * math.pi * 2.6 + 0.6
            rr = 0.0170 * (1.0 - t * 0.93)
            pts.append((rr * math.cos(ang), rr * math.sin(ang)))
        _over(img, hexrgb("#3a1830"), _stroke(Sm, Zm, pts, 0.0023, px))
        tx, tz = rx * 0.98, -rz * 0.78
        _over(img, hexrgb("#9ad8ff"), _aa(_m_ellipse(Sm, Zm, tx, tz, 0.0034, 0.0044), px))
        _over(img, (1, 1, 1),
              _aa(_m_ellipse(Sm, Zm, tx - 0.0010, tz + 0.0014, 0.0011, 0.0013), px))
        return

    if mode == 3:                 # idea_spark: 瞪圆发亮
        rx *= 1.03
        rz *= 1.03

    _over(img, hexrgb("#fff8fb"), _aa(_m_ellipse(Sm, Zm, 0.0, 0.0, rx, rz), px))

    if mode == 4:                 # star_happy: 璀璨金色四角星
        d = _m_star(Sm, Zm, 0.0, 0.0, rx * 1.14, rz * 1.14, 0.62)
        a = _aa(d, px)
        t = np.clip((Zm + rz) / (2.0 * rz), 0.0, 1.0)
        _over(img, _mix3(t, hexrgb("#d95a00"), hexrgb("#ff9d0a"), hexrgb("#ffd040")), a)
        _over(img, hexrgb("#9c4a06"), _aa(np.abs(d + 0.0004) - 0.0010, px) * 0.9)
        _over(img, hexrgb("#fffbe6"),
              _aa(_m_star(Sm, Zm, 0.0, 0.0, rx * 0.36, rz * 0.36, 0.60), px) * 0.95)
        _paint_lashes(img, Sm, Zm, px, rx, rz, wing=1.0, band=1.06)
        for (sx, sz, sr) in ((0.0125, 0.0125, 0.0030), (-0.0115, -0.0115, 0.0022)):
            _over(img, hexrgb("#fffbe0"),
                  _aa(_m_star(Sm, Zm, sx, sz, sr, sr * 1.3, 0.5), px))
        return

    if mode == 3:
        _paint_iris(img, Sm, Zm, px, rx * 0.95, rz * 0.96, -0.0004,
                    "#e02068", "#ff6a9c", "#ffd24a", pupil=0.34, ring="#a01a52", glow=0.70)
        _over(img, (1, 1, 1),
              _aa(_m_star(Sm, Zm, 0.0, 0.0005, 0.0068, 0.0082, 0.5), px) * 0.95)
        _paint_highlights(img, Sm, Zm, px, side, scale=1.10)
        _paint_lashes(img, Sm, Zm, px, rx, rz, wing=1.05, band=1.055)
        for (sx, sz, sr) in ((0.0185, 0.0150, 0.0036), (0.0205, 0.0040, 0.0022)):
            _over(img, hexrgb("#ffe066"),
                  _aa(_m_star(Sm, Zm, sx, sz, sr, sr * 1.3, 0.5), px))
        return

    # mode 0: cute_normal 水灵渐变粉金大眼
    _paint_iris(img, Sm, Zm, px, rx * 0.88, rz * 0.93, -0.0006,
                "#a01850", "#f04878", "#ffb52e", pupil=0.38, ring="#6a1040", glow=0.55)
    _paint_highlights(img, Sm, Zm, px, side, scale=1.0)
    _paint_lashes(img, Sm, Zm, px, rx, rz, wing=1.0, band=1.075)


def _paint_mouth(img, S, Z, px, mode):
    cz = 0.1712
    if mode == 0:                 # 甜美猫猫微笑 w
        pts = []
        for k in range(33):
            t = k / 32.0
            x = -0.0074 + 0.0148 * t
            u = (t * 2.0) % 1.0
            pts.append((x, cz - 0.0036 * math.sin(u * math.pi)))
        _over(img, hexrgb("#b84a5c"), _stroke(S, Z, pts, 0.0017, px))
    elif mode == 1:               # 抿紧小嘴
        pts = [(-0.0050, cz + 0.0008), (-0.0025, cz - 0.0006), (0.0, cz - 0.0002),
               (0.0025, cz - 0.0006), (0.0050, cz + 0.0008)]
        _over(img, hexrgb("#9a3c4c"), _stroke(S, Z, pts, 0.0019, px))
    elif mode == 2:               # 可爱小 o 嘴
        _over(img, hexrgb("#8a2a3a"), _aa(_m_ellipse(S, Z, 0.0, cz - 0.0012, 0.0042, 0.0052), px))
        _over(img, hexrgb("#f08090"),
              _aa(_m_ellipse(S, Z, 0.0, cz - 0.0034, 0.0026, 0.0022), px))
    elif mode == 3:               # 惊喜微张笑嘴
        gate = np.clip((cz + 0.0016 - Z) / px, 0.0, 1.0)
        _over(img, hexrgb("#b8324c"),
              _aa(_m_ellipse(S, Z, 0.0, cz + 0.0020, 0.0080, 0.0078), px) * gate)
        _over(img, hexrgb("#ff8a9a"),
              _aa(_m_ellipse(S, Z, 0.0, cz - 0.0036, 0.0052, 0.0032), px) * gate)
    else:                         # 弯弯大笑嘴
        gate = np.clip((cz + 0.0010 - Z) / px, 0.0, 1.0)
        d = _m_ellipse(S, Z, 0.0, cz + 0.0034, 0.0128, 0.0118)
        _over(img, hexrgb("#b83a52"), _aa(d, px) * gate)
        _over(img, (1, 1, 1),
              _aa(d, px) * gate * np.clip((Z - (cz - 0.0012)) / px, 0.0, 1.0) * 0.92)
        _over(img, hexrgb("#ff8a9a"),
              _aa(_m_ellipse(S, Z, 0.0, cz - 0.0046, 0.0082, 0.0050), px) * gate)


def _paint_expression(mode):
    S, Z, pxs, pxz = _cell_ctx()
    px = 0.5 * (pxs + pxz)
    img = np.zeros((CELL, CELL, 4), np.float32)

    col, strength, brx, brz = BLUSH[mode]
    for side in (-1, 1):
        cx = side * 0.0372
        cz = 0.1762
        g = np.exp(-(((S - cx) / brx) ** 2 + ((Z - cz) / brz) ** 2))
        _over(img, hexrgb(col), g * strength)
        if mode == 1:             # 鼓腮帮子
            pts = [(cx + side * 0.0030, cz + 0.0060), (cx + side * 0.0090, cz + 0.0010),
                   (cx + side * 0.0075, cz - 0.0058)]
            _over(img, hexrgb("#d83a3a"), _stroke(S, Z, pts, 0.0013, px) * 0.8)
        if mode == 4:             # 幸福红晕斜线
            for k in (-1, 0, 1):
                x0 = cx + k * 0.0042
                _over(img, hexrgb("#e0404a"),
                      _stroke(S, Z, [(x0 - 0.0016, cz - 0.0030), (x0 + 0.0016, cz + 0.0030)],
                              0.0011, px) * 0.75)

    for side in (-1, 1):
        _paint_eye(img, S, Z, px, side, mode)
    _paint_mouth(img, S, Z, px, mode)
    return img


def build_expression_atlas():
    atlas = np.concatenate([_paint_expression(m) for m in range(5)], axis=1)
    return _make_image("MYT_ExprAtlas", atlas, "sRGB")


def build_blink_lid_map():
    """眨眼眼睑图: R = 该像素被眼睑遮住所需的 eye_blink 阈值, A = 眼框掩膜."""
    S, Z, pxs, pxz = _cell_ctx()
    R = np.zeros_like(S)
    A = np.zeros_like(S)
    hw = EYE_RX * 1.45
    zt0 = EYE_Z + EYE_RZ * 1.28
    zb0 = EYE_Z - EYE_RZ * 1.08
    for side in (-1, 1):
        x = (S - side * EYE_S) / hw
        dip = 0.0052 * (1.0 - np.clip(x * x, 0.0, 1.0))
        zt = zt0
        zb = zb0 - dip
        u = (Z - zb) / (zt - zb)
        inside = (np.abs(x) < 1.0) & (u > 0.0) & (u < 1.0)
        M = 0.03 + 0.94 * (1.0 - np.clip(u, 0.0, 1.0))
        R = np.where(inside, M, R)
        A = np.where(inside, 1.0, A)
    arr = np.stack([R, R, R, A], axis=-1).astype(np.float32)
    return _make_image("MYT_BlinkLid", arr, "Non-Color")


def _make_image(name, arr, colorspace):
    h, w = arr.shape[:2]
    img = bpy.data.images.new(name, w, h, alpha=True, float_buffer=False)
    img.colorspace_settings.name = colorspace
    img.alpha_mode = "CHANNEL_PACKED"
    img.pixels.foreach_set(np.ascontiguousarray(arr, dtype=np.float32).ravel())
    img.file_format = "PNG"
    img.pack()
    return img


# ---------------------------------------------------------------------------
# 材质
# ---------------------------------------------------------------------------
def _mat(name, base, rough=0.5, coat=0.0, sss=0.0, metallic=0.0, sheen=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (base[0], base[1], base[2], 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = 0.08
    if sss > 0.0:
        b.inputs["Subsurface Weight"].default_value = sss
        b.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.22)
        b.inputs["Subsurface Scale"].default_value = 0.004
    if sheen > 0.0:
        b.inputs["Sheen Weight"].default_value = sheen
        b.inputs["Sheen Roughness"].default_value = 0.5
    return mat


def _make_hair_material(name, top_hex, tip_hex):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    b = N["Principled BSDF"]
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ")
    mr = N.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.085
    mr.inputs["From Max"].default_value = 0.290
    ramp = N.new("ShaderNodeValToRGB")
    e = ramp.color_ramp.elements
    e[0].position = 0.0
    e[0].color = (*srgb(tip_hex), 1.0)
    e[1].position = 1.0
    e[1].color = (*srgb(top_hex), 1.0)
    mid = e.new(0.55)
    mid.color = (*srgb("#f76a94"), 1.0)
    L.new(tc.outputs["Object"], sep.inputs[0])
    L.new(sep.outputs["Z"], mr.inputs["Value"])
    L.new(mr.outputs["Result"], ramp.inputs["Fac"])

    def mnode(op, a=None, b_=None, clamp=False):
        n = N.new("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        for idx, val in enumerate((a, b_)):
            if val is None:
                continue
            if isinstance(val, (int, float)):
                n.inputs[idx].default_value = val
            else:
                L.new(val, n.inputs[idx])
        return n.outputs[0]

    # 发丝: 绕头轴的方位角正弦 -> 细暗沟
    phi = mnode("ARCTAN2", sep.outputs["X"], mnode("MULTIPLY", sep.outputs["Y"], -1.0))
    wave = mnode("SINE", mnode("ADD", mnode("MULTIPLY", phi, 30.0),
                               mnode("MULTIPLY", sep.outputs["Z"], 55.0)))
    groove = mnode("DIVIDE", mnode("SUBTRACT", wave, 0.80), 0.20, clamp=True)
    dark = N.new("ShaderNodeMixRGB")
    dark.blend_type = "MULTIPLY"
    L.new(mnode("MULTIPLY", groove, 0.34), dark.inputs["Fac"])
    L.new(ramp.outputs["Color"], dark.inputs["Color1"])
    dark.inputs["Color2"].default_value = (0.72, 0.42, 0.52, 1.0)
    L.new(dark.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.34
    b.inputs["Coat Weight"].default_value = 0.22
    b.inputs["Coat Roughness"].default_value = 0.14
    return mat


def _make_clip_material():
    mat = bpy.data.materials.new("MYT_Clip")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    b = N["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*srgb("#ffd6e6"), 1.0)
    b.inputs["Roughness"].default_value = 0.25
    b.inputs["Coat Weight"].default_value = 0.5
    b.inputs["Emission Color"].default_value = (1.0, 0.90, 0.94, 1.0)
    v = N.new("ShaderNodeValue")
    v.name = v.label = "clip_glow"
    v.outputs[0].default_value = 0.2
    L.new(v.outputs[0], b.inputs["Emission Strength"])
    return mat


def _make_clip_glow_material():
    """发卡光晕片: 径向衰减的半透明自发光, 强度由 clip_glow 驱动."""
    mat = bpy.data.materials.new("MYT_ClipGlow")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    em = N.new("ShaderNodeEmission")
    tr = N.new("ShaderNodeBsdfTransparent")
    mix = N.new("ShaderNodeMixShader")
    uv = N.new("ShaderNodeUVMap")
    uv.uv_map = "GlowUV"
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(uv.outputs["UV"], sep.inputs[0])

    def mnode(op, a=None, b_=None, clamp=False):
        n = N.new("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        for idx, val in enumerate((a, b_)):
            if val is None:
                continue
            if isinstance(val, (int, float)):
                n.inputs[idx].default_value = val
            else:
                L.new(val, n.inputs[idx])
        return n.outputs[0]

    dx = mnode("SUBTRACT", sep.outputs["X"], 0.5)
    dy = mnode("SUBTRACT", sep.outputs["Y"], 0.5)
    r = mnode("MULTIPLY", mnode("SQRT", mnode("ADD", mnode("MULTIPLY", dx, dx),
                                             mnode("MULTIPLY", dy, dy))), 2.0)
    fall = mnode("MULTIPLY", mnode("SUBTRACT", 1.0, r, clamp=True), mnode("SUBTRACT", 1.0, r, clamp=True))
    v = N.new("ShaderNodeValue")
    v.name = v.label = "clip_glow"
    v.outputs[0].default_value = 0.2
    k = mnode("MULTIPLY", mnode("DIVIDE", mnode("SUBTRACT", v.outputs[0], 0.35), 1.2, clamp=True), 0.92)
    alpha = mnode("MULTIPLY", fall, k)
    em.inputs["Color"].default_value = (1.0, 0.94, 0.97, 1.0)
    L.new(mnode("MULTIPLY", v.outputs[0], 1.8), em.inputs["Strength"])
    L.new(alpha, mix.inputs[0])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def _make_face_material(atlas, lid, skin):
    """皮肤 + 5 格表情图集 + 眨眼眼睑, 全部由着色器 Value 节点关键帧驱动."""
    mat = bpy.data.materials.new("MYT_FaceSkin")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    b = N["Principled BSDF"]
    b.inputs["Subsurface Weight"].default_value = 0.18
    b.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.22)
    b.inputs["Subsurface Scale"].default_value = 0.004
    b.inputs["Coat Roughness"].default_value = 0.05

    uv = N.new("ShaderNodeUVMap")
    uv.uv_map = "FaceUV"
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(uv.outputs["UV"], sep.inputs[0])

    v_expr = N.new("ShaderNodeValue")
    v_expr.name = v_expr.label = "expr_mode"
    v_expr.outputs[0].default_value = 0.0
    v_blink = N.new("ShaderNodeValue")
    v_blink.name = v_blink.label = "eye_blink"
    v_blink.outputs[0].default_value = 0.0

    def mnode(op, a=None, b_=None, clamp=False):
        n = N.new("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        for idx, val in enumerate((a, b_)):
            if val is None:
                continue
            if isinstance(val, (int, float)):
                n.inputs[idx].default_value = val
            else:
                L.new(val, n.inputs[idx])
        return n.outputs[0]

    u_atlas = mnode("DIVIDE", mnode("ADD", sep.outputs["X"], v_expr.outputs[0]), 5.0)
    comb = N.new("ShaderNodeCombineXYZ")
    L.new(u_atlas, comb.inputs["X"])
    L.new(sep.outputs["Y"], comb.inputs["Y"])
    tex = N.new("ShaderNodeTexImage")
    tex.image = atlas
    tex.extension = "CLIP"
    L.new(comb.outputs[0], tex.inputs["Vector"])

    lidt = N.new("ShaderNodeTexImage")
    lidt.image = lid
    lidt.extension = "CLIP"
    L.new(uv.outputs["UV"], lidt.inputs["Vector"])
    msep = N.new("ShaderNodeSeparateColor")
    L.new(lidt.outputs["Color"], msep.inputs[0])
    M = msep.outputs[0]
    lid_a = lidt.outputs["Alpha"]

    blink = v_blink.outputs[0]
    mb = mnode("ADD", mnode("MULTIPLY", blink, 0.94), 0.03)
    cover = mnode("DIVIDE", mnode("SUBTRACT", mb, M), 0.03, clamp=True)
    cover = mnode("MULTIPLY", cover, lid_a)
    a1 = mnode("MULTIPLY", tex.outputs["Alpha"], mnode("SUBTRACT", 1.0, cover))
    line = mnode("SUBTRACT", 1.0,
                 mnode("DIVIDE", mnode("ABSOLUTE", mnode("SUBTRACT", M, mb)), 0.075),
                 clamp=True)
    gate = mnode("MULTIPLY", mnode("MULTIPLY", blink, 12.0, clamp=True), lid_a)
    a2 = mnode("MULTIPLY", line, gate)
    a_all = mnode("MAXIMUM", a1, a2)
    fac = mnode("DIVIDE", a2, mnode("MAXIMUM", a_all, 1e-4), clamp=True)

    mixc = N.new("ShaderNodeMixRGB")
    L.new(fac, mixc.inputs["Fac"])
    L.new(tex.outputs["Color"], mixc.inputs["Color1"])
    mixc.inputs["Color2"].default_value = (*srgb(LASH_HEX), 1.0)

    base = N.new("ShaderNodeMixRGB")
    L.new(a_all, base.inputs["Fac"])
    base.inputs["Color1"].default_value = (skin[0], skin[1], skin[2], 1.0)
    L.new(mixc.outputs["Color"], base.inputs["Color2"])
    L.new(base.outputs["Color"], b.inputs["Base Color"])

    rough = N.new("ShaderNodeMapRange")
    L.new(a_all, rough.inputs["Value"])
    rough.inputs["To Min"].default_value = 0.36
    rough.inputs["To Max"].default_value = 0.05
    L.new(rough.outputs["Result"], b.inputs["Roughness"])
    coat = N.new("ShaderNodeMapRange")
    L.new(a_all, coat.inputs["Value"])
    coat.inputs["To Min"].default_value = 0.12
    coat.inputs["To Max"].default_value = 1.0
    L.new(coat.outputs["Result"], b.inputs["Coat Weight"])

    L.new(mixc.outputs["Color"], b.inputs["Emission Color"])
    L.new(mnode("MULTIPLY", a_all, 0.10), b.inputs["Emission Strength"])
    return mat, {"expr_mode": v_expr, "eye_blink": v_blink}


def make_materials():
    atlas = build_expression_atlas()
    lid = build_blink_lid_map()
    skin = srgb(SKIN_HEX)
    M = {}
    face, nodes = _make_face_material(atlas, lid, skin)
    M["face"] = face
    M["skin"] = _mat("MYT_Skin", skin, rough=0.36, coat=0.12, sss=0.18)
    M["hair"] = _make_hair_material("MYT_Hair", HAIR_TOP_HEX, HAIR_TIP_HEX)
    M["hair_inner"] = _mat("MYT_HairInner", srgb("#a868c8"), rough=0.38, coat=0.15)
    M["sucker"] = _mat("MYT_Sucker", srgb("#ffc6d6"), rough=0.30, coat=0.30)
    M["sucker_in"] = _mat("MYT_SuckerIn", srgb("#f08aa6"), rough=0.30, coat=0.30)
    M["bow"] = _mat("MYT_Bow", srgb("#c9a6f0"), rough=0.42, coat=0.10, sheen=0.3)
    M["clip"] = _make_clip_material()
    M["clip_glow"] = _make_clip_glow_material()
    M["white"] = _mat("MYT_White", srgb("#fbf6f4"), rough=0.45, coat=0.10, sheen=0.2)
    M["pink"] = _mat("MYT_Pink", srgb("#ff7fa8"), rough=0.42, coat=0.15)
    M["lavender"] = _mat("MYT_Lavender", srgb("#b99ae8"), rough=0.45)
    M["red"] = _mat("MYT_Red", srgb("#cc1c28"), rough=0.58, sheen=0.4)
    M["fur"] = _mat("MYT_Fur", srgb("#ffffff"), rough=0.88, sheen=0.8)
    M["gold"] = _mat("MYT_Gold", srgb("#ffc94a"), rough=0.22, metallic=1.0)
    M["strap"] = _mat("MYT_Strap", srgb("#2c2630"), rough=0.50)
    M["sole"] = _mat("MYT_Sole", srgb("#c8b4e8"), rough=0.50)
    M["hat"] = _mat("MYT_HatRed", srgb("#c8161f"), rough=0.62, sheen=0.5)
    nodes["clip_glow"] = M["clip"].node_tree.nodes["clip_glow"]
    nodes["clip_glow_halo"] = M["clip_glow"].node_tree.nodes["clip_glow"]
    return M, nodes


# ---------------------------------------------------------------------------
# 骨架
# ---------------------------------------------------------------------------
def _arm_points(sx):
    a = math.radians(ARM_REST_OUT_DEG)
    d = Vector((sx * math.sin(a), 0.0, -math.cos(a)))
    sh = Vector((sx * SHOULDER_X, 0.0, SHOULDER_Z))
    el = sh + d * ARM_UPPER
    wr = el + d * ARM_LOWER
    tip = wr + d * HAND_LEN
    return sh, el, wr, tip


def _curl_path(sx, front=True):
    if front:
        pts = [(0.055, -0.034, 0.212, 0.0100), (0.067, -0.036, 0.186, 0.0138),
               (0.076, -0.036, 0.156, 0.0158), (0.073, -0.037, 0.126, 0.0162),
               (0.077, -0.037, 0.098, 0.0152), (0.088, -0.035, 0.080, 0.0128),
               (0.099, -0.032, 0.078, 0.0095), (0.107, -0.030, 0.088, 0.0062),
               (0.105, -0.029, 0.100, 0.0034)]
    else:
        pts = [(0.050, 0.030, 0.208, 0.0110), (0.062, 0.034, 0.178, 0.0148),
               (0.070, 0.036, 0.148, 0.0165), (0.066, 0.037, 0.116, 0.0165),
               (0.070, 0.037, 0.088, 0.0150), (0.081, 0.035, 0.070, 0.0122),
               (0.093, 0.032, 0.068, 0.0088), (0.100, 0.030, 0.078, 0.0054),
               (0.098, 0.029, 0.090, 0.0030)]
    return [(Vector((sx * x, y, z)), r) for (x, y, z, r) in pts]


HAT_BASE = Vector((-0.006, 0.004, 0.262))
HAT_AXIS = Vector((-0.26, 0.08, 0.96)).normalized()


def _set_inherit_scale(bone, mode="NONE"):
    for attr in ("inherit_scale", "use_inherit_scale"):
        if hasattr(bone, attr):
            setattr(bone, attr, mode)
            return True
    return False


def _get_inherit_scale(bone):
    for attr in ("inherit_scale", "use_inherit_scale"):
        if hasattr(bone, attr):
            return getattr(bone, attr)
    return None


def build_armature(collection):
    arm = bpy.data.armatures.new(RIG_NAME + "_Data")
    rig = bpy.data.objects.new(RIG_NAME, arm)
    collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones

    def add(name, head, tail, parent=None, roll=(0.0, -1.0, 0.0)):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent:
            b.parent = eb[parent]
            b.use_connect = False
        b.align_roll(Vector(roll))
        return b

    add("Root", (0, 0, 0), (0, 0, 0.030))
    add("Pelvis", (0, 0, HIP_Z), (0, 0, PELVIS_TOP), "Root")
    add("Torso", (0, 0, PELVIS_TOP), (0, 0, TORSO_TOP), "Pelvis")
    add("Head", (0, 0, TORSO_TOP), (0, 0, 0.275), "Torso")
    add("SantaHat", HAT_BASE, HAT_BASE + HAT_AXIS * 0.066, "Head")
    for side, sx in (("L", 1.0), ("R", -1.0)):
        p = _curl_path(sx, True)
        add("HairCurl_" + side, p[0][0], p[3][0], "Head")
        p = _curl_path(sx, False)
        add("HairBack_" + side, p[0][0], p[3][0], "Head")
        sh, el, wr, tip = _arm_points(sx)
        add("Arm_%s_Upper" % side, sh, el, "Torso")
        add("Arm_%s_Lower" % side, el, wr, "Arm_%s_Upper" % side)
        add("Hand_" + side, wr, tip, "Arm_%s_Lower" % side)
        add("Leg_" + side, (sx * HIP_X, 0, HIP_Z), (sx * HIP_X, 0, ANKLE_Z), "Pelvis")
        add("Foot_" + side, (sx * HIP_X, 0, ANKLE_Z), (sx * HIP_X, -0.030, 0.006),
            "Leg_" + side, roll=(0.0, 0.0, 1.0))
    bpy.ops.object.mode_set(mode="OBJECT")
    for b in arm.bones:
        if b.parent is not None:
            _set_inherit_scale(b)
    for pb in rig.pose.bones:
        pb.rotation_mode = "XYZ"
    for name in ("expr_mode", "eye_blink", "clip_glow"):
        rig[name] = 0 if name == "expr_mode" else 0.0
    rig["expr_mode"] = 0
    rig["eye_blink"] = 0.0
    rig["clip_glow"] = 0.2
    return rig


# ---------------------------------------------------------------------------
# 部件
# ---------------------------------------------------------------------------
def _assign_face_uv(ob):
    me = ob.data
    uvl = me.uv_layers.new(name="FaceUV")
    for poly in me.polygons:
        c = poly.center
        is_back = abs(math.atan2(c.x, -c.y)) > math.radians(95.0)
        for li in poly.loop_indices:
            v = me.vertices[me.loops[li].vertex_index].co
            if is_back:
                uvl.data[li].uv = (2.0, 2.0)
            else:
                phi = math.atan2(v.x, -v.y)
                uvl.data[li].uv = (0.5 + phi / (2.0 * FACE_PHI_MAX),
                                   (v.z - FACE_Z0) / (FACE_Z1 - FACE_Z0))


def _add_suckers(mb, path, radii, indices, dir_hint, scale=0.42, mat_ring=1, mat_in=2):
    for i in indices:
        p = path[i]
        r = radii[i]
        t = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        d = Vector(dir_hint)
        d = (d - t * d.dot(t)).normalized()
        c = p + d * (r * 0.90)
        v, f = dome(c, d, r * scale, r * 0.17, seg=16, rings=5)
        mb.add(v, f, mat_ring)
        v, f = dome(c + d * (r * 0.10), d, r * scale * 0.46, r * 0.13, seg=12, rings=4,
                    skirt=0.0004)
        mb.add(v, f, mat_in)


def _build_head(coll, M, rig, meshes):
    nu, nv = 72, 44
    rows = []
    for j in range(nv + 1):
        th = -math.pi / 2.0 + math.pi * j / nv
        rows.append([head_point(2.0 * math.pi * i / nu, th) for i in range(nu)])
    v, f = build_grid(rows, close_u=True, collapse_first=True, collapse_last=True)
    mb = MeshBuilder()
    mb.add(v, f, 0)
    ob = mb.build("MYT_Head", [M["face"]], coll, subsurf=1)
    _assign_face_uv(ob)
    parent_to_bone(ob, rig, "Head")
    meshes[ob.name] = ob
    return ob


def _build_hair_shell(coll, M, rig, meshes):
    nu, nv = 96, 18
    rows = []
    for j in range(nv + 1):
        v = j / nv
        rows.append([hair_shell_point(-math.pi + 2.0 * math.pi * i / nu, v) for i in range(nu)])
    v, f = build_grid(rows, close_u=True, collapse_first=True)
    mb = MeshBuilder()
    mb.add(v, f, 0)
    ob = mb.build("MYT_HairShell", [M["hair"]], coll, subsurf=1)
    sol = ob.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.0045
    sol.offset = 0.0
    parent_to_bone(ob, rig, "Head")
    meshes[ob.name] = ob
    return ob


def _build_bun(coll, M, rig, meshes, sx, side):
    c = Vector((sx * 0.056, 0.004, 0.258))
    R = 0.029
    rot = frame_from(Vector((sx * 0.55, 0.0, 0.83)))
    nu, nv = 32, 20
    rows = []
    for j in range(nv + 1):
        th = -math.pi / 2.0 + math.pi * j / nv
        pol = math.pi / 2.0 - th
        row = []
        for i in range(nu):
            ph = 2.0 * math.pi * i / nu
            d = Vector((math.cos(th) * math.cos(ph), math.cos(th) * math.sin(ph), math.sin(th)))
            k = 1.0 + 0.062 * math.sin(5.2 * pol + ph)      # 螺旋纹
            row.append(c + rot @ (d * (R * k)))
        rows.append(row)
    v, f = build_grid(rows, close_u=True, collapse_first=True, collapse_last=True)
    mb = MeshBuilder()
    mb.add(v, f, 0)
    for d in (Vector((sx * 0.20, -0.90, 0.38)), Vector((sx * -0.34, -0.86, 0.18)),
              Vector((sx * 0.62, -0.55, 0.56))):
        d = d.normalized()
        cc = c + d * (R * 0.99)
        v, f = dome(cc, d, 0.0088, 0.0028, seg=18, rings=5)
        mb.add(v, f, 1)
        v, f = dome(cc + d * 0.0018, d, 0.0042, 0.0018, seg=12, rings=4, skirt=0.0004)
        mb.add(v, f, 2)
    ob = mb.build("MYT_Bun_" + side, [M["hair"], M["sucker"], M["sucker_in"]], coll)
    parent_to_bone(ob, rig, "Head")
    meshes[ob.name] = ob
    return ob


def _build_bow(coll, M, rig, meshes, sx, side):
    c = Vector((sx * 0.072, 0.000, 0.226))
    n = Vector((sx * 0.45, -0.89, 0.05)).normalized()
    fr = frame_from(n)
    size = 0.0215
    mb = MeshBuilder()
    for sgn in (-1.0, 1.0):
        lc = c + fr @ Vector((sgn * size * 0.64, size * 0.12, 0.0))
        rot = fr @ Matrix.Rotation(math.radians(-sgn * 18.0), 3, "Z")
        v, f = ellipsoid(lc, (size * 0.62, size * 0.40, size * 0.17), rot, nu=20, nv=10)
        mb.add(v, f, 0)
        path = [c + fr @ Vector((sgn * size * 0.10, -size * 0.05, 0.0)),
                c + fr @ Vector((sgn * size * 0.34, -size * 0.55, 0.0)),
                c + fr @ Vector((sgn * size * 0.56, -size * 1.05, 0.0))]
        v, f = tube(path, [(size * 0.21, size * 0.07), (size * 0.18, size * 0.06),
                           (size * 0.11, size * 0.05)], seg=12, up=n)
        mb.add(v, f, 0)
    v, f = ellipsoid(c, (size * 0.24, size * 0.24, size * 0.19), fr, nu=14, nv=8)
    mb.add(v, f, 0)
    ob = mb.build("MYT_Bow_" + side, [M["bow"]], coll)
    parent_to_bone(ob, rig, "Head")
    meshes[ob.name] = ob
    return ob


def _build_ahoge(coll, M, rig, meshes):
    path = [Vector((0.004, -0.028, 0.266)), Vector((0.002, -0.040, 0.281)),
            Vector((-0.002, -0.053, 0.289)), Vector((-0.007, -0.061, 0.284)),
            Vector((-0.005, -0.059, 0.275)), Vector((-0.001, -0.053, 0.273))]
    radii = [0.0050, 0.0048, 0.0042, 0.0036, 0.0028, 0.0020]
    v, f = tube(path, radii, seg=14, up=Vector((1, 0, 0)))
    mb = MeshBuilder()
    mb.add(v, f, 0)
    ob = mb.build("MYT_Ahoge", [M["hair"]], coll)
    parent_to_bone(ob, rig, "Head")
    meshes[ob.name] = ob
    return ob


def _build_clip(coll, M, rig, meshes):
    """MiniMax 标志性白色波形发卡 (心电图 M 波形 + 尾端小环)."""
    phi = 0.030 / FACE_R_REF
    th = math.asin((0.2445 - HEAD_C.z) / HEAD_RZ)
    p = head_point(phi, th, 0.0112)
    n = (p - HEAD_C).normalized()
    fr = frame_from(n)
    fr = fr @ Matrix.Rotation(math.radians(-12.0), 3, "Z")
    k = 0.00125
    wave = [(-10.5, 0.0), (-6.2, 0.0), (-4.2, 5.2), (-1.6, -4.6), (1.0, 5.6),
            (3.6, -3.4), (5.6, 0.0), (9.0, 0.0)]
    path = [p + fr @ Vector((x * k, y * k, 0.0)) for (x, y) in wave]
    mb = MeshBuilder()
    v, f = tube(path, 0.00145, seg=10, up=n)
    mb.add(v, f, 0)
    ring_c = p + fr @ Vector((10.6 * k, 0.0, 0.0))
    v, f = torus(ring_c, 0.0019, 0.00100, fr, nu=18, nv=8)
    mb.add(v, f, 0)
    ob = mb.build("MYT_WaveClip", [M["clip"]], coll)
    parent_to_bone(ob, rig, "Head")
    meshes[ob.name] = ob

    # 光晕片 (灵光一闪时浮现)
    seg = 32
    c = p - n * 0.0012
    hv = [c]
    for i in range(seg):
        a = 2.0 * math.pi * i / seg
        hv.append(c + fr @ Vector((0.0250 * math.cos(a), 0.0150 * math.sin(a), 0.0)))
    hf = [(0, i + 1, ((i + 1) % seg) + 1) for i in range(seg)]
    mb = MeshBuilder()
    mb.add(hv, hf, 0)
    ob = mb.build("MYT_WaveClip_Glow", [M["clip_glow"]], coll, smooth=False)
    uvl = ob.data.uv_layers.new(name="GlowUV")
    for poly in ob.data.polygons:
        for li in poly.loop_indices:
            vi = ob.data.loops[li].vertex_index
            if vi == 0:
                uvl.data[li].uv = (0.5, 0.5)
            else:
                a = 2.0 * math.pi * (vi - 1) / seg
                uvl.data[li].uv = (0.5 + 0.5 * math.cos(a), 0.5 + 0.5 * math.sin(a))
    parent_to_bone(ob, rig, "Head")
    meshes[ob.name] = ob
    return ob


def _build_curl(coll, M, rig, meshes, sx, side, front):
    pr = _curl_path(sx, front)
    path = [p for (p, r) in pr]
    radii = [r for (p, r) in pr]
    v, f = tube(path, radii, seg=20, up=Vector((0, -1, 0)) if front else Vector((0, 1, 0)))
    mb = MeshBuilder()
    mb.add(v, f, 0)
    dy = -0.89 if front else 0.89
    _add_suckers(mb, path, radii, (2, 3, 4, 5), (sx * 0.45, dy, 0.0), scale=0.44)
    name = ("MYT_HairCurl_" if front else "MYT_HairBack_") + side
    ob = mb.build(name, [M["hair"], M["sucker"], M["sucker_in"]], coll)
    bone = ("HairCurl_" if front else "HairBack_") + side
    parent_to_bone(ob, rig, bone)
    meshes[ob.name] = ob
    return ob


def _build_back_hair(coll, M, rig, meshes):
    mb = MeshBuilder()
    v, f = ellipsoid((0.0, 0.052, 0.160), (0.058, 0.022, 0.062), None, nu=32, nv=18)
    mb.add(v, f, 0)
    ob = mb.build("MYT_HairBackMass", [M["hair"]], coll)
    parent_to_bone(ob, rig, "Head")
    meshes[ob.name] = ob
    mb = MeshBuilder()
    for sx in (-1.0, 1.0):
        v, f = ellipsoid((sx * 0.040, 0.020, 0.150), (0.022, 0.016, 0.042), None, nu=24, nv=14)
        mb.add(v, f, 0)
    ob = mb.build("MYT_HairInner", [M["hair_inner"]], coll)
    parent_to_bone(ob, rig, "Head")
    meshes[ob.name] = ob
    return ob


def _build_hat(coll, M, rig, meshes):
    a = HAT_AXIS
    rot = frame_from(a)
    up = a * 0.070
    p = [HAT_BASE, HAT_BASE + a * 0.030, HAT_BASE + up + Vector((-0.012, 0.0, 0.0)),
         HAT_BASE + up + Vector((-0.034, 0.002, 0.006)),
         HAT_BASE + up + Vector((-0.052, 0.004, -0.006)),
         HAT_BASE + up + Vector((-0.062, 0.006, -0.020))]
    radii = [0.027, 0.024, 0.018, 0.013, 0.009, 0.006]
    v, f = tube(p, radii, seg=26, cap_start=False, cap_end=True, up=Vector((0, -1, 0)))
    mb = MeshBuilder()
    mb.add(v, f, 0)
    ob = mb.build("MYT_SantaHat", [M["hat"]], coll, subsurf=1)
    parent_to_bone(ob, rig, "SantaHat")
    meshes[ob.name] = ob

    mb = MeshBuilder()
    v, f = torus(HAT_BASE + a * 0.004, 0.028, 0.0085, rot, nu=48, nv=14)
    mb.add(v, f, 0)
    v, f = ellipsoid(p[-1], (0.0108, 0.0108, 0.0108), None, nu=22, nv=12)
    mb.add(v, f, 0)
    ob = mb.build("MYT_SantaHat_Fur", [M["fur"]], coll, subsurf=1)
    fluffify(ob, amp=0.0013, freq=380.0, seed=3.7)
    parent_to_bone(ob, rig, "SantaHat")
    meshes[ob.name] = ob
    return ob


def _jacket_r(z):
    prof = [(0.024, 0.1535), (0.031, 0.148), (0.036, 0.138), (0.038, 0.125),
            (0.040, 0.112), (0.0425, 0.102), (0.0430, 0.098)]
    for (r0, z0), (r1, z1) in zip(prof[:-1], prof[1:]):
        if z1 <= z <= z0:
            t = (z - z0) / (z1 - z0)
            return lerp(r0, r1, t)
    return prof[0][0] if z > prof[0][1] else prof[-1][0]


def _build_torso(coll, M, rig, meshes):
    mb = MeshBuilder()
    prof = [(0.0, 0.1545), (0.024, 0.1535), (0.031, 0.148), (0.036, 0.138),
            (0.038, 0.125), (0.040, 0.112), (0.0425, 0.102), (0.0430, 0.098),
            (0.0405, 0.0962)]
    v, f = revolve(prof, nu=48, y_scale=0.88, cap_top=True)
    mb.add(v, f, 0)
    v, f = torus((0, 0, 0.0985), 0.0425, 0.0034, None, nu=48, nv=10)
    for p in v:
        p.y *= 0.88
    mb.add(v, f, 1)
    zs = [0.147, 0.135, 0.120, 0.106, 0.099]
    path = [Vector((0.0, -(_jacket_r(z) * 0.88 + 0.0010), z)) for z in zs]
    v, f = tube(path, [(0.0052, 0.0016)] * len(path), seg=12, up=Vector((1, 0, 0)))
    mb.add(v, f, 1)
    for z in (0.129, 0.114):
        v, f = ellipsoid((0.0, -(_jacket_r(z) * 0.88 + 0.0028), z), (0.0024, 0.0024, 0.0024),
                         None, nu=12, nv=8)
        mb.add(v, f, 4)
    # 斜挎包带
    n = 44
    rot = Matrix.Rotation(math.radians(38.0), 3, "Y")
    path = []
    for i in range(n + 1):
        t = -0.06 + (2.0 * math.pi + 0.12) * i / n
        q = rot @ Vector((0.0398 * math.cos(t), 0.0338 * math.sin(t), 0.0))
        path.append(Vector((q.x, q.y, 0.124 + q.z)))
    v, f = tube(path, [(0.0013, 0.0034)] * len(path), seg=8, cap_start=True, cap_end=True,
                up=rot @ Vector((0, 0, 1)))
    mb.add(v, f, 5)
    # 脖子
    v, f = tube([Vector((0, 0, 0.144)), Vector((0, 0, 0.162))], [0.0115, 0.0110], seg=16)
    mb.add(v, f, 6)
    # 围巾
    v, f = torus((0, 0, 0.1495), 0.0295, 0.0080, None, nu=48, nv=14)
    for p in v:
        p.y *= 0.92
    mb.add(v, f, 3)
    for (x0, x1, z1) in ((0.010, 0.015, 0.112), (0.019, 0.027, 0.119)):
        path = [Vector((x0, -0.0300, 0.1470)), Vector(((x0 + x1) * 0.5, -0.0370, 0.1330)),
                Vector((x1, -0.0405, z1))]
        v, f = tube(path, [(0.0058, 0.0021), (0.0056, 0.0020), (0.0050, 0.0018)], seg=12,
                    up=Vector((1, 0, 0)))
        mb.add(v, f, 3)
    # 胸前小金铃铛
    v, f = ellipsoid((0.0, -0.0410, 0.1365), (0.0052, 0.0052, 0.0052), None, nu=16, nv=10)
    mb.add(v, f, 4)
    v, f = torus((0.0, -0.0405, 0.1425), 0.0019, 0.0007, frame_from(Vector((0, -1, 0))),
                 nu=14, nv=6)
    mb.add(v, f, 4)
    ob = mb.build("MYT_Torso", [M["white"], M["pink"], M["fur"], M["red"], M["gold"],
                                M["strap"], M["skin"]], coll)
    parent_to_bone(ob, rig, "Torso")
    meshes[ob.name] = ob

    # 领口 / 围巾雪白绒毛镶边 (独立对象做蓬松)
    mb = MeshBuilder()
    v, f = torus((0, 0, 0.1432), 0.0338, 0.0062, None, nu=48, nv=12)
    for p in v:
        p.y *= 0.90
    mb.add(v, f, 0)
    for (x0, x1, z1) in ((0.010, 0.015, 0.112), (0.019, 0.027, 0.119)):
        v, f = ellipsoid((x1, -0.0408, z1 - 0.002), (0.0062, 0.0030, 0.0048), None, nu=14, nv=8)
        mb.add(v, f, 0)
    ob = mb.build("MYT_Torso_Fur", [M["fur"]], coll, subsurf=1)
    fluffify(ob, amp=0.0011, freq=420.0, seed=1.3)
    parent_to_bone(ob, rig, "Torso")
    meshes[ob.name] = ob
    return ob


def _build_skirt(coll, M, rig, meshes):
    def pleat(ph, k):
        t = (ph * 16.0 / (2.0 * math.pi)) % 1.0
        tri = abs(t - 0.5) * 2.0 - 0.5
        return 1.0 + (0.02 + 0.05 * (k / 5.0)) * tri * 2.0

    prof = [(0.0300, 0.1070), (0.0340, 0.1000), (0.0385, 0.0920), (0.0430, 0.0840),
            (0.0470, 0.0760), (0.0500, 0.0705)]
    v, f = revolve(prof, nu=64, y_scale=0.92, mod=pleat)
    mb = MeshBuilder()
    mb.add(v, f, 0)
    v, f = revolve([(0.0440, 0.0780), (0.0475, 0.0700), (0.0490, 0.0660)], nu=48, y_scale=0.92)
    mb.add(v, f, 1)
    v, f = torus((0, 0, 0.0718), 0.0512, 0.0030, None, nu=64, nv=8)
    for p in v:
        p.y *= 0.92
    mb.add(v, f, 2)
    ob = mb.build("MYT_Skirt", [M["pink"], M["white"], M["lavender"]], coll)
    parent_to_bone(ob, rig, "Pelvis")
    meshes[ob.name] = ob

    mb = MeshBuilder()
    v, f = ellipsoid((0, 0, 0.094), (0.0300, 0.0260, 0.0165), None, nu=24, nv=12)
    mb.add(v, f, 0)
    ob = mb.build("MYT_Pelvis", [M["white"]], coll)
    parent_to_bone(ob, rig, "Pelvis")
    meshes[ob.name] = ob
    return ob


def _build_arm(coll, M, rig, meshes, sx, side):
    sh, el, wr, tip = _arm_points(sx)
    d = (el - sh).normalized()
    mb = MeshBuilder()
    v, f = ellipsoid(sh, (0.0135, 0.0135, 0.0135), None, nu=20, nv=12)
    mb.add(v, f, 0)
    v, f = tube([sh, el], [0.0125, 0.0118], seg=18)
    mb.add(v, f, 0)
    ob = mb.build("MYT_Arm%s_Upper" % side, [M["white"]], coll)
    parent_to_bone(ob, rig, "Arm_%s_Upper" % side)
    meshes[ob.name] = ob

    mb = MeshBuilder()
    v, f = ellipsoid(el, (0.0120, 0.0120, 0.0120), None, nu=18, nv=10)
    mb.add(v, f, 0)
    v, f = tube([el, wr], [0.0118, 0.0108], seg=18)
    mb.add(v, f, 0)
    v, f = torus(wr - d * 0.0035, 0.0106, 0.0030, frame_from(d), nu=24, nv=8)
    mb.add(v, f, 1)
    ob = mb.build("MYT_Arm%s_Lower" % side, [M["white"], M["pink"]], coll)
    parent_to_bone(ob, rig, "Arm_%s_Lower" % side)
    meshes[ob.name] = ob

    mb = MeshBuilder()
    v, f = torus(wr - d * 0.0008, 0.0110, 0.0042, frame_from(d), nu=24, nv=10)
    mb.add(v, f, 0)
    ob = mb.build("MYT_Arm%s_CuffFur" % side, [M["fur"]], coll, subsurf=1)
    fluffify(ob, amp=0.0009, freq=430.0, seed=2.0 + sx)
    parent_to_bone(ob, rig, "Arm_%s_Lower" % side)
    meshes[ob.name] = ob

    mb = MeshBuilder()
    v, f = ellipsoid(wr + d * 0.0105, (0.0088, 0.0068, 0.0128), frame_from(d, Vector((0, -1, 0))),
                     nu=20, nv=12)
    mb.add(v, f, 0)
    v, f = ellipsoid(wr + d * 0.0070 + Vector((0.0, -0.0072, 0.0)), (0.0036, 0.0036, 0.0052),
                     frame_from(d, Vector((0, -1, 0))), nu=12, nv=8)
    mb.add(v, f, 0)
    ob = mb.build("MYT_Hand_" + side, [M["skin"]], coll)
    parent_to_bone(ob, rig, "Hand_" + side)
    meshes[ob.name] = ob
    return ob


def _build_leg(coll, M, rig, meshes, sx, side):
    hip = Vector((sx * HIP_X, 0.0, HIP_Z))
    ankle = Vector((sx * HIP_X, 0.0, ANKLE_Z))
    mb = MeshBuilder()
    v, f = tube([hip, Vector((sx * HIP_X, 0, 0.040))], [0.0125, 0.0112], seg=18)
    mb.add(v, f, 0)
    v, f = tube([Vector((sx * HIP_X, 0, 0.0485)), Vector((sx * HIP_X, 0, 0.0160))],
                [0.0121, 0.0118], seg=18)
    mb.add(v, f, 1)
    for z in (0.0425, 0.0345):
        v, f = torus((sx * HIP_X, 0, z), 0.0121, 0.0012, None, nu=24, nv=6)
        mb.add(v, f, 2)
    v, f = torus((sx * HIP_X, 0, 0.0488), 0.0121, 0.0016, None, nu=24, nv=6)
    mb.add(v, f, 1)
    ob = mb.build("MYT_Leg_" + side, [M["skin"], M["white"], M["red"]], coll)
    parent_to_bone(ob, rig, "Leg_" + side)
    meshes[ob.name] = ob

    x = sx * HIP_X
    mb = MeshBuilder()
    v, f = ellipsoid((x, -0.010, 0.0050), (0.0158, 0.0270, 0.0058), None, nu=28, nv=12)
    for p in v:
        if p.z < 0.0:
            p.z = 0.0
    mb.add(v, f, 0)
    v, f = ellipsoid((x, -0.008, 0.0125), (0.0142, 0.0248, 0.0128), None, nu=28, nv=14)
    for p in v:
        if p.z < 0.0040:
            p.z = 0.0040
    mb.add(v, f, 1)
    v, f = ellipsoid((x, -0.0235, 0.0105), (0.0128, 0.0110, 0.0088), None, nu=22, nv=12)
    for p in v:
        if p.z < 0.0045:
            p.z = 0.0045
    mb.add(v, f, 2)
    v, f = torus((x, 0.0, 0.0262), 0.0112, 0.0036, None, nu=24, nv=8)
    mb.add(v, f, 2)
    for (y, z, w) in ((-0.0185, 0.0215, 0.0085), (-0.0125, 0.0245, 0.0080)):
        v, f = tube([Vector((x - w, y, z)), Vector((x + w, y, z))], 0.0017, seg=8)
        mb.add(v, f, 2)
    v, f = ellipsoid((x + sx * 0.0135, 0.006, 0.0170), (0.0030, 0.0060, 0.0050), None, nu=12, nv=8)
    mb.add(v, f, 1)
    ob = mb.build("MYT_Foot_" + side, [M["sole"], M["pink"], M["white"]], coll)
    parent_to_bone(ob, rig, "Foot_" + side)
    meshes[ob.name] = ob
    return ob


# ---------------------------------------------------------------------------
# 对外 API
# ---------------------------------------------------------------------------
def build_maiyatang(scene):
    """创建 Collection 'Hero_Maiyatang' 与完整角色, 返回 assets 字典."""
    coll = bpy.data.collections.new(COLL_NAME)
    scene.collection.children.link(coll)
    M, nodes = make_materials()
    rig = build_armature(coll)
    meshes = {}
    _build_head(coll, M, rig, meshes)
    _build_hair_shell(coll, M, rig, meshes)
    for side, sx in (("L", 1.0), ("R", -1.0)):
        _build_bun(coll, M, rig, meshes, sx, side)
        _build_bow(coll, M, rig, meshes, sx, side)
        _build_curl(coll, M, rig, meshes, sx, side, True)
        _build_curl(coll, M, rig, meshes, sx, side, False)
        _build_arm(coll, M, rig, meshes, sx, side)
        _build_leg(coll, M, rig, meshes, sx, side)
    _build_ahoge(coll, M, rig, meshes)
    _build_clip(coll, M, rig, meshes)
    _build_back_hair(coll, M, rig, meshes)
    _build_hat(coll, M, rig, meshes)
    _build_torso(coll, M, rig, meshes)
    _build_skirt(coll, M, rig, meshes)
    return {"rig": rig, "collection": coll, "meshes": meshes, "materials": M,
            "nodes": nodes, "spec": dict(SPEC)}


def _iter_fcurves(id_data):
    ad = getattr(id_data, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    out = []
    try:
        out.extend(list(act.fcurves))
    except Exception:
        pass
    if not out:
        for layer in getattr(act, "layers", []):
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", []):
                    out.extend(list(bag.fcurves))
    return out


def set_maiyatang_expression(assets, frame, expr_mode=0, eye_blink=0.0, clip_glow=0.2):
    """在 frame 帧为 表情模式 / 眨眼 / 波形发卡发光 强度打关键帧.

    expr_mode 用阶跃 (CONSTANT) 插值, eye_blink / clip_glow 用平滑插值.
    同时写入 rig["expr_mode"] / rig["eye_blink"] / rig["clip_glow"] 便于审计.
    """
    rig = assets["rig"]
    nodes = assets["nodes"]
    expr_mode = int(max(0, min(4, round(float(expr_mode)))))
    eye_blink = float(max(0.0, min(1.0, float(eye_blink))))
    clip_glow = float(max(0.0, min(4.0, float(clip_glow))))
    vals = {"expr_mode": float(expr_mode), "eye_blink": eye_blink, "clip_glow": clip_glow}
    for key, val in vals.items():
        sock = nodes[key].outputs[0]
        sock.default_value = val
        sock.keyframe_insert("default_value", frame=frame)
    if "clip_glow_halo" in nodes:
        sock = nodes["clip_glow_halo"].outputs[0]
        sock.default_value = clip_glow
        sock.keyframe_insert("default_value", frame=frame)
    rig["expr_mode"] = expr_mode
    rig["eye_blink"] = eye_blink
    rig["clip_glow"] = clip_glow
    for key in ("expr_mode", "eye_blink", "clip_glow"):
        rig.keyframe_insert('["%s"]' % key, frame=frame)
    for id_data in (nodes["expr_mode"].id_data, rig,
                    nodes["clip_glow_halo"].id_data if "clip_glow_halo" in nodes else None):
        if id_data is None:
            continue
        for fc in _iter_fcurves(id_data):
            if "expr_mode" in fc.data_path:
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"
    return vals


def _reset_pose(rig):
    for pb in rig.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)


def _world_verts(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    mw = ev.matrix_world
    pts = np.array([tuple(mw @ v.co) for v in me.vertices], dtype=np.float32)
    ev.to_mesh_clear()
    return pts


def _bone_world(rig, name, tail=False):
    pb = rig.pose.bones[name]
    return rig.matrix_world @ (pb.tail if tail else pb.head)


def _local_delta(rig, bone_name, world_delta):
    """世界空间位移 -> pose bone 的 location (已扣除父骨骼拉伸带来的放大)."""
    bone = rig.data.bones[bone_name]
    m3 = bone.matrix_local.to_3x3()
    if bone.parent is not None:
        pb = rig.pose.bones[bone.parent.name]
        x3 = (pb.matrix @ bone.parent.matrix_local.inverted()).to_3x3()
        return (x3 @ m3).inverted() @ Vector(world_delta)
    return m3.transposed() @ Vector(world_delta)


def pose_maiyatang_reach_check(rig, meshes=None):
    """摆出 踮脚 + 身体拉伸 + 双臂上举 的够星姿势, 返回世界空间指尖最高 Z.

    动画师复刻要点 (全部写在 pose bones 上, Rig Object 保持在脚底原点):
      Pelvis.location = (0, lift, 0); Pelvis.scale.y / Torso.scale.y 拉伸
      Leg_L/R.scale.y 拉伸 (脚踝被踮脚抬起, 脚尖不离地)
      Foot_L/R.rotation_euler.x = -tiptoe_deg
      Arm_L_Upper.rotation_euler.z = +raise ; Arm_R_Upper.rotation_euler.z = -raise
      Arm_*_Upper.location = 肩关节上提 + 外展
    """
    if meshes is None:
        meshes = {o.name: o for o in bpy.data.objects if o.name.startswith("MYT_")}
    pb = rig.pose.bones
    _reset_pose(rig)
    tip = math.radians(REACH_POSE["tiptoe_deg"])
    for side in ("L", "R"):
        pb["Foot_" + side].rotation_euler = (-tip, 0.0, 0.0)
    bpy.context.view_layer.update()
    zmin = min(float(_world_verts(meshes["MYT_Foot_L"])[:, 2].min()),
               float(_world_verts(meshes["MYT_Foot_R"])[:, 2].min()))
    ankle_rise = -zmin
    lift = REACH_POSE["pelvis_lift"]
    leg_len = HIP_Z - ANKLE_Z
    s = (leg_len + lift - ankle_rise) / leg_len
    pb["Pelvis"].location = _local_delta(rig, "Pelvis", (0.0, 0.0, lift))
    pb["Pelvis"].scale = (1.0, REACH_POSE["pelvis_scale"], 1.0)
    pb["Torso"].scale = (1.0, REACH_POSE["torso_scale"], 1.0)
    for side in ("L", "R"):
        pb["Leg_" + side].scale = (1.0, s, 1.0)
    bpy.context.view_layer.update()
    raise_rad = math.radians(180.0 - ARM_REST_OUT_DEG - REACH_POSE["arm_raise_deg"])
    for side, sx in (("L", 1.0), ("R", -1.0)):
        b = pb["Arm_%s_Upper" % side]
        b.rotation_euler = (0.0, 0.0, sx * raise_rad)
        b.location = _local_delta(rig, b.name,
                                  (sx * REACH_POSE["shrug_out"], 0.0, REACH_POSE["shrug_up"]))
    bpy.context.view_layer.update()
    z = 0.0
    for side in ("L", "R"):
        z = max(z, _bone_world(rig, "Hand_" + side, tail=True).z)
        z = max(z, float(_world_verts(meshes["MYT_Hand_" + side])[:, 2].max()))
    return z


def pose_maiyatang_hat_slide(rig):
    """圣诞帽滑落盖住眼睛 (Shot3 f296 喜剧姿势), 之后用 _reset_pose 复位."""
    pb = rig.pose.bones["SantaHat"]
    m3 = rig.data.bones["SantaHat"].matrix_local.to_3x3()
    delta = Vector(HAT_SLIDE["center"]) - HAT_BASE
    pb.location = m3.transposed() @ delta
    target = Vector((0.0, -math.cos(math.radians(15.0)), math.sin(math.radians(15.0))))
    rw = HAT_AXIS.rotation_difference(target).to_matrix()
    pb.rotation_euler = (m3.transposed() @ rw @ m3).to_euler("XYZ")
    bpy.context.view_layer.update()


# ---------------------------------------------------------------------------
# 纯 CPU 自测
# ---------------------------------------------------------------------------
def _self_test(assets, scene):
    rig = assets["rig"]
    meshes = assets["meshes"]
    M = assets["materials"]
    nodes = assets["nodes"]
    results = []

    def check(name, ok, info=""):
        results.append((name, bool(ok), str(info)))
        print("[%s] %-42s %s" % ("PASS" if ok else "FAIL", name, info))

    bpy.context.view_layer.update()

    # 1 骨骼
    names = set(rig.data.bones.keys())
    check("01_bones_contract", names == set(BONES) and len(names) == len(BONES),
          "%d bones (film_spec.MAIYATANG_BONES)" % len(names))
    check("02_rotation_mode_XYZ",
          all(pb.rotation_mode == "XYZ" for pb in rig.pose.bones))
    check("03_no_STRETCH_TO",
          not any(c.type == "STRETCH_TO" for pb in rig.pose.bones for c in pb.constraints))
    check("04_inherit_scale_NONE",
          all(_get_inherit_scale(b) == "NONE" for b in rig.data.bones if b.parent))

    # 2 几何
    rest = {k: _world_verts(o) for k, o in meshes.items()}
    zmin = min(float(v[:, 2].min()) for v in rest.values())
    check("05_sole_min_z", -0.001 <= zmin <= 0.001, "min_z=%.5f" % zmin)
    crown = float(rest["MYT_HairShell"][:, 2].max())
    check("06_hair_crown_z", 0.265 <= crown <= 0.285, "crown=%.4f" % crown)
    zmax = max(float(v[:, 2].max()) for v in rest.values())
    check("07_total_height", zmax <= 0.365, "max_z=%.4f" % zmax)
    bun = max(float(rest["MYT_Bun_L"][:, 2].max()), float(rest["MYT_Bun_R"][:, 2].max()))
    check("08_bun_top", 0.283 <= bun <= 0.305, "bun_top=%.4f" % bun)
    sh = _bone_world(rig, "Arm_L_Upper")
    check("09_shoulder_z", abs(sh.z - SPEC["shoulder_z"]) < 0.002, "shoulder_z=%.4f" % sh.z)
    alen = sum(rig.data.bones[n].length for n in ("Arm_L_Upper", "Arm_L_Lower", "Hand_L"))
    check("10_arm_len", abs(alen - SPEC["arm_len"]) < 0.002, "arm_len=%.4f" % alen)
    hw = float(rest["MYT_Head"][:, 0].max() - rest["MYT_Head"][:, 0].min())
    check("11_head_width", abs(hw - 2.0 * SPEC["head_radius"]) < 0.006, "width=%.4f" % hw)
    nan_ok = all(np.isfinite(v).all() for v in rest.values())
    check("12_no_nan_vertices", nan_ok)
    deg = 0
    for o in meshes.values():
        for p in o.data.polygons:
            if p.area < 1e-12:
                deg += 1
    check("13_no_degenerate_faces", deg == 0, "degenerate=%d" % deg)
    imgs = [i for i in bpy.data.images if i.name.startswith("MYT_")]
    check("14_images_packed", len(imgs) >= 2 and all(i.packed_file is not None for i in imgs),
          ",".join(i.name for i in imgs))

    # 3 手臂链连续性 (休息 + 上举)
    def chain(side):
        sx = 1.0 if side == "L" else -1.0
        up = _world_verts(meshes["MYT_Arm%s_Upper" % side])
        lo = _world_verts(meshes["MYT_Arm%s_Lower" % side])
        ha = _world_verts(meshes["MYT_Hand_" + side])
        to = _world_verts(meshes["MYT_Torso"])
        p_sh = np.array(_bone_world(rig, "Arm_%s_Upper" % side), np.float32)
        p_el = np.array(_bone_world(rig, "Arm_%s_Lower" % side), np.float32)
        p_wr = np.array(_bone_world(rig, "Hand_" + side), np.float32)

        def dmin(pts, p):
            return float(np.min(np.linalg.norm(pts - p, axis=1)))
        return (dmin(to, p_sh), dmin(up, p_sh), dmin(up, p_el), dmin(lo, p_el),
                dmin(lo, p_wr), dmin(ha, p_wr))

    def chain_ok(g):
        # 关节必须落在相邻两段网格的体内 (到最近顶点距离 <= 该段半径)
        # 肩球(r=0.0135)仍咬住躯干; 肘/腕关节落在相邻两段网格体内
        return (g[0] <= 0.0135 and g[1] <= 0.0150 and g[2] <= 0.0140 and g[3] <= 0.0140
                and g[4] <= 0.0125 and g[5] <= 0.0100)

    g_rest = {s: chain(s) for s in ("L", "R")}
    check("15_arm_chain_rest", all(chain_ok(g) for g in g_rest.values()),
          "L=%s" % (" ".join("%.4f" % x for x in g_rest["L"])))

    reach = pose_maiyatang_reach_check(rig, meshes)
    check("16_reach_z", reach >= 0.302, "reach_z=%.4f" % reach)
    g_up = {s: chain(s) for s in ("L", "R")}
    check("17_arm_chain_raised", all(chain_ok(g) for g in g_up.values()),
          "L=%s" % (" ".join("%.4f" % x for x in g_up["L"])))
    head_c = np.array(_bone_world(rig, "Head") + Vector((0, 0, 0.059)), np.float32)
    dmin_head = 1e9
    dmin_bun = 1e9
    for side in ("L", "R"):
        for nm in ("MYT_Arm%s_Upper" % side, "MYT_Arm%s_Lower" % side, "MYT_Hand_" + side):
            pts = _world_verts(meshes[nm])
            dmin_head = min(dmin_head, float(np.min(np.linalg.norm(pts - head_c, axis=1))))
            for sx in (-1.0, 1.0):
                bc = np.array(_bone_world(rig, "Head") + Vector((sx * 0.054, 0.004, 0.112)),
                              np.float32)
                dmin_bun = min(dmin_bun, float(np.min(np.linalg.norm(pts - bc, axis=1))))
    check("18_raised_arm_clear_head", dmin_head > 0.0725 and dmin_bun > 0.0275,
          "head=%.4f bun=%.4f" % (dmin_head, dmin_bun))
    fz = min(float(_world_verts(meshes["MYT_Foot_L"])[:, 2].min()),
             float(_world_verts(meshes["MYT_Foot_R"])[:, 2].min()))
    check("19_tiptoe_foot_on_ground", abs(fz) < 0.0015, "foot_min_z=%.5f" % fz)
    _reset_pose(rig)
    bpy.context.view_layer.update()

    # 4 表情系统
    ok = True
    for mode in range(5):
        set_maiyatang_expression(assets, 10 + mode, expr_mode=mode, eye_blink=0.0,
                                 clip_glow=2.5 if mode == 3 else 0.2)
        scene.frame_set(10 + mode)
        ok = ok and abs(nodes["expr_mode"].outputs[0].default_value - mode) < 1e-4
        ok = ok and int(rig["expr_mode"]) == mode
        ok = ok and abs(nodes["clip_glow"].outputs[0].default_value -
                        (2.5 if mode == 3 else 0.2)) < 1e-4
    scene.frame_set(13)
    ok = ok and abs(nodes["clip_glow"].outputs[0].default_value - 2.5) < 1e-4
    scene.frame_set(14)
    ok = ok and abs(nodes["expr_mode"].outputs[0].default_value - 4.0) < 1e-4
    check("20_expr_modes_0_4", ok)
    set_maiyatang_expression(assets, 1, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    scene.frame_set(1)
    bpy.context.view_layer.update()

    # 5 圣诞帽滑落遮眼
    try:
        pose_maiyatang_hat_slide(rig)
        hat = _world_verts(meshes["MYT_SantaHat_Fur"])
        hb = _bone_world(rig, "SantaHat")
        ok = hb.y < -0.045 and float(hat[:, 1].min()) < -0.070
        check("21_santa_hat_slide", ok, "brim_y=%.4f hat_min_y=%.4f" % (hb.y, float(hat[:, 1].min())))
    except Exception as exc:  # pragma: no cover
        check("21_santa_hat_slide", False, repr(exc))
    _reset_pose(rig)
    bpy.context.view_layer.update()

    # 6 契约
    check("22_rig_origin", rig.location.length < 1e-6 and rig.rotation_euler.z == 0.0)
    head_me = meshes["MYT_Head"].data
    uv = head_me.uv_layers["FaceUV"].data
    front_i = min(range(len(head_me.vertices)), key=lambda i: head_me.vertices[i].co.y)
    fuv = None
    for poly in head_me.polygons:
        for li in poly.loop_indices:
            if head_me.loops[li].vertex_index == front_i:
                fuv = uv[li].uv
    check("23_faces_minus_Y", fuv is not None and 0.35 < fuv[0] < 0.65 and 0.3 < fuv[1] < 0.7,
          "front_uv=%s" % (str(tuple(fuv)) if fuv else "None"))
    check("24_collection_name", assets["collection"].name == COLL_NAME)
    check("25_spec_contract", assets["spec"] == SPEC and len(meshes) >= 20,
          "%d meshes / %d materials" % (len(meshes), len(M)))
    clip_b = M["clip"].node_tree.nodes["Principled BSDF"]
    check("26_clip_glow_linked",
          clip_b.inputs["Emission Strength"].is_linked and
          nodes["clip_glow"].id_data == M["clip"].node_tree)
    return results


# ---------------------------------------------------------------------------
# 纯 CPU 验收渲染
# ---------------------------------------------------------------------------
def _render_setup(scene):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.cycles.use_adaptive_sampling = True
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"


def _build_studio(scene):
    coll = bpy.data.collections.new("MYT_TestStudio")
    scene.collection.children.link(coll)
    world = bpy.data.worlds.new("MYT_Studio")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputWorld")
    bg_env = N.new("ShaderNodeBackground")
    bg_cam = N.new("ShaderNodeBackground")
    mix = N.new("ShaderNodeMixShader")
    lp = N.new("ShaderNodeLightPath")
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ")
    ramp = N.new("ShaderNodeValToRGB")
    e = ramp.color_ramp.elements
    e[0].position = 0.0
    e[0].color = (*srgb("#cdbfb2"), 1.0)
    e[1].position = 1.0
    e[1].color = (*srgb("#f6efe8"), 1.0)
    L.new(tc.outputs["Window"], sep.inputs[0])
    L.new(sep.outputs["Y"], ramp.inputs["Fac"])
    L.new(ramp.outputs["Color"], bg_cam.inputs["Color"])
    bg_cam.inputs["Strength"].default_value = 1.0
    bg_env.inputs["Color"].default_value = (*srgb("#fff3e8"), 1.0)
    bg_env.inputs["Strength"].default_value = 0.38
    L.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    L.new(bg_env.outputs[0], mix.inputs[1])
    L.new(bg_cam.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])

    def light(name, loc, target, power, size, color):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = power
        ld.size = size
        ld.color = color
        ob = bpy.data.objects.new(name, ld)
        coll.objects.link(ob)
        ob.location = loc
        ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        return ob

    light("MYT_Key", (-0.55, -0.75, 0.78), (0, 0, 0.20), 26.0, 0.55, (1.0, 0.95, 0.88))
    light("MYT_Fill", (0.78, -0.62, 0.34), (0, 0, 0.18), 8.0, 0.80, (0.95, 0.97, 1.0))
    light("MYT_BackKey", (-0.45, 0.85, 0.72), (0, 0, 0.20), 24.0, 0.50, (1.0, 0.94, 0.86))
    light("MYT_Rim", (0.55, 0.80, 0.55), (0, 0, 0.20), 12.0, 0.40, (1.0, 0.92, 0.84))

    me = bpy.data.meshes.new("MYT_Floor")
    r = 1.6
    me.from_pydata([(-r, -r, 0), (r, -r, 0), (r, r, 0), (-r, r, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(_mat("MYT_FloorMat", srgb("#d9cfc5"), rough=0.75))
    floor = bpy.data.objects.new("MYT_Floor", me)
    coll.objects.link(floor)
    return coll


def _add_camera(coll, name, loc, target, lens=85.0):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.sensor_width = 36.0
    ob = bpy.data.objects.new(name, cd)
    coll.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return ob


def _load_pixels(path):
    img = bpy.data.images.load(path)
    w, h = img.size
    arr = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(arr)
    bpy.data.images.remove(img)
    return arr.reshape(h, w, 4)


def _stitch(paths, out_path):
    arr = np.concatenate([_load_pixels(p) for p in paths], axis=1)
    h, w = arr.shape[:2]
    img = bpy.data.images.new("MYT_Stitch", w, h, alpha=True)
    img.pixels.foreach_set(np.ascontiguousarray(arr, np.float32).ravel())
    img.filepath_raw = out_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return out_path


def _render_views(assets, scene, out_dir, tmp_dir="/tmp/myt_render"):
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(tmp_dir, exist_ok=True)
    _render_setup(scene)
    studio = _build_studio(scene)
    rig = assets["rig"]
    _reset_pose(rig)
    set_maiyatang_expression(assets, 1, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    scene.frame_set(1)
    bpy.context.view_layer.update()

    turn = [("front", (0.0, -0.60, 0.225), (0.0, 0.0, 0.220), 85.0),
            ("tq45", (0.68, -0.68, 0.215), (0.0, 0.0, 0.170), 85.0),
            ("back", (0.22, 0.92, 0.300), (0.0, 0.0, 0.185), 85.0)]
    paths = []
    for name, loc, tgt, lens in turn:
        cam = _add_camera(studio, "MYT_Cam_" + name, loc, tgt, lens)
        scene.camera = cam
        scene.render.resolution_x = 320
        scene.render.resolution_y = 360
        p = os.path.join(tmp_dir, "turn_%s.png" % name)
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        paths.append(p)
    out1 = _stitch(paths, os.path.join(out_dir, "maiyatang_turnaround.png"))

    cam = _add_camera(studio, "MYT_Cam_Expr", (0.0, -0.50, 0.215), (0.0, 0.0, 0.208), 85.0)
    scene.camera = cam
    scene.render.resolution_x = 200
    scene.render.resolution_y = 240
    paths = []
    for mode in range(5):
        set_maiyatang_expression(assets, 1 + mode, expr_mode=mode, eye_blink=0.0,
                                 clip_glow=2.5 if mode == 3 else 0.5)
        scene.frame_set(1 + mode)
        p = os.path.join(tmp_dir, "expr_%d.png" % mode)
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        paths.append(p)
    out2 = _stitch(paths, os.path.join(out_dir, "maiyatang_expr_sheet.png"))

    for ob in list(studio.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.collections.remove(studio)
    scene.frame_set(1)
    set_maiyatang_expression(assets, 1, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    return out1, out2


if __name__ == "__main__":
    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    assets = build_maiyatang(scene)
    results = _self_test(assets, scene)
    n_fail = sum(1 for (_, ok, _) in results if not ok)
    print("=== SELF TEST: %d checks, %d failed ===" % (len(results), n_fail))
    out_dir = os.path.join(film_spec.PROJECT_ROOT, "output")
    out1, out2 = _render_views(assets, scene, out_dir)
    print("RENDERED:", out1, out2)
    if n_fail:
        sys.exit(1)
