# -*- coding: utf-8 -*-
"""
mod_red_octopus.py — 3D 盲盒手办级「圣诞小红章鱼」
======================================================
100% 还原 @Shijie_MiniMax 2026 圣诞小章鱼官方徽章 + @YeYu_Yours 动图参考。
小飞象章鱼 (Dumbo Octopus) 圆滚滚珊瑚红身体 + 头顶一对小圆耳鳍 +
超大深棕星星眼 + 奶油白眼眶 + 白斜杠腮红 + 歪戴红白奶油毛球圣诞帽 + 金四角星徽章。

**Drop-in 替换 `mod_maiyatang.py`**: 全部常量 / 函数签名 / 骨骼名 / 局部轴约定 /
网格命名 100% 兼容, `acting_act1.py` / `acting_act2.py` / `build_film.py` /
`tools/contact_audit.py` 零改动即可直接驱动本角色.

世界坐标契约:
  * 默认朝向 -Y (面向镜头), Rig 对象原点在脚底中心 (0,0,0)
  * 世界位移/朝向 -> Rig Object 的 location / rotation_euler.z
  * 表演动作 -> pose bones

骨骼局部轴约定 (与 mod_maiyatang 完全一致, 全部 align_roll 到"前方"):
  * 脊柱类 (Root/Pelvis/Torso/Head/SantaHat, 骨头朝上):
      local X = 世界 +X, local Y = 世界 +Z(上), local Z = 世界 -Y(前)
      rot.x = 前倾(+)/后仰(-)  rot.y = 左转(+)/右转(-)  rot.z = 左歪(+)/右歪(-)
  * 手臂 (Arm_*_Upper/Lower, Hand_*): 骨头沿手臂方向, local Z = 前
      rot.x > 0 向前摆 (左右手一致)
      rot.z > 0 左臂外展上举 / 右臂内收 (右臂上举请用 rot.z < 0)
  * 腿 (Leg_*, 骨头朝下): rot.x > 0 向前踢/坐姿
  * 脚 (Foot_*, 骨头朝脚尖): rot.x < 0 踮脚(脚尖下压)
  * HairCurl_* = 头顶小飞象耳鳍, HairBack_* = 后侧胖触手
  * 全部骨骼 inherit_scale='NONE'

必须导出的 API:
  build_red_octopus(scene) -> dict  (build_maiyatang = build_red_octopus)
  set_red_octopus_expression(assets, frame, expr_mode, eye_blink, clip_glow)
  pose_maiyatang_reach_check(rig, meshes=None) -> float
  pose_maiyatang_hat_slide(rig)
  _reset_pose(rig)

自测 (纯 CPU, 严禁 GPU):
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P src/mod_red_octopus.py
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
# 骨架尺寸 (米) — 必须与 mod_maiyatang.py 完全一致 (acting 硬编码依赖)
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# 身体 (圆滚滚珊瑚红小团子) 解析曲面
# ---------------------------------------------------------------------------
BODY_C = Vector((0.0, 0.0, 0.165))
BODY_RX, BODY_RY, BODY_RZ = 0.078, 0.070, 0.090     # 宽 0.156 / 厚 0.140 / z 0.075..0.255
BODY_Z0, BODY_Z1 = BODY_C.z - BODY_RZ, BODY_C.z + BODY_RZ

FACE_PHI_MAX = math.radians(70.0)                    # 脸贴图覆盖的方位角半宽
FACE_Z0, FACE_Z1 = 0.100, 0.262                      # 脸贴图覆盖的 Z 范围
FACE_R_REF = 0.0700                                  # 贴图 s 坐标参考半径
CELL = 512                                           # 表情图集单格分辨率

EYE_S = 0.0290          # 眼睛中心 (贴图弧长坐标)  -> 世界 x = ±0.029
EYE_Z = 0.1750
EYE_RX = 0.0225         # 奶油白眼眶外缘
EYE_RZ = 0.0240
MOUTH_Z = 0.1480
BLUSH_S = 0.0560
BLUSH_Z = 0.1500

# 颜色
SKIN_HEX = "#d93e3e"        # 饱满珊瑚圣诞红主体
SKIN_LIGHT_HEX = "#f08a80"  # 触手底端极柔和的浅暖粉过渡 (不发白)
EYE_DARK_HEX = "#3e2018"    # 深巧克力棕瞳孔
EYE_CREAM_HEX = "#fff6e8"   # 奶油白眼眶 / 白斜杠腮红
LINE_HEX = "#4a241c"        # 嘴 / 眼线 深棕
HAT_RED_HEX = "#c41e28"     # 浓郁圣诞绯红 (与身体拉开层次)
FUR_HEX = "#fff8ec"
GOLD_HEX = "#ffc94a"

# 踮脚 + 伸展 + 双臂上举 的 reach 姿势参数 (与 mod_maiyatang 一致)
REACH_POSE = {
    "tiptoe_deg": 38.0,
    "pelvis_lift": 0.055,
    "pelvis_scale": 1.70,
    "torso_scale": 2.00,
    "shrug_up": 0.014,
    "shrug_out": 0.008,
    "arm_raise_deg": 35.0,
}

# 圣诞帽 (歪戴, 帽身向 +X 弯垂)
HAT_BASE = Vector((0.002, 0.002, 0.2430))
HAT_AXIS = Vector((0.17, 0.03, 0.985)).normalized()
HAT_BRIM_R = 0.0500
HAT_BRIM_TUBE = 0.0150

# 圣诞帽滑落盖眼姿势 (世界空间目标: 帽底中心 + 前倾角)
HAT_SLIDE = {"center": (0.0, -0.090, 0.176), "pitch_deg": 78.0}

# 耳鳍 (小飞象圆耳鳍, 绑定 HairCurl_L/R)
FIN_ROOT = Vector((0.0580, 0.0220, 0.2000))
FIN_TIP = Vector((0.0960, 0.0440, 0.2140))
FIN_CENTER = Vector((0.0790, 0.0400, 0.2050))

# 底部触手
SIDE_TENT_ROOT = Vector((0.0500, 0.0240, 0.0880))    # 绑 Pelvis (蒙皮 Root 压扁)
SIDE_TENT_TIP = Vector((0.0710, 0.0300, 0.0100))
BACK_TENT_ROOT = Vector((0.0300, 0.0460, 0.0880))    # 绑 HairBack_L/R
BACK_TENT_TIP = Vector((0.0530, 0.0600, 0.0240))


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


def torus(center, R, r, rot=None, nu=40, nv=12, squash=1.0, mod=None):
    """圆环 (rot 把局部 Z 轴转到环轴向). mod(phi, a) -> (dR, dr) 半径调制."""
    c = Vector(center)
    rot = rot if rot is not None else Matrix.Identity(3)
    rows = []
    for j in range(nv):
        a = 2.0 * math.pi * j / nv
        row = []
        for i in range(nu):
            b = 2.0 * math.pi * i / nu
            dR, dr = mod(b, a) if mod else (0.0, 0.0)
            rr = R + dR + (r + dr) * math.cos(a)
            p = Vector((rr * math.cos(b), rr * math.sin(b), (r + dr) * squash * math.sin(a)))
            row.append(c + rot @ p)
        rows.append(row)
    return build_grid(rows, close_u=True, close_v=True)


def dome(center, normal, radius, height, seg=14, rings=5, skirt=0.0012):
    """吸盘凸起: 贴表面的扁圆顶 (含一圈埋入裙边)."""
    c = Vector(center)
    n = Vector(normal).normalized()
    t1 = n.orthogonal().normalized()
    t2 = n.cross(t1)
    rows = []
    row = [c + (t1 * math.cos(2 * math.pi * i / seg) + t2 * math.sin(2 * math.pi * i / seg))
           * (radius * 1.06) - n * skirt for i in range(seg)]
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


def skin_to_bones(ob, rig, weights):
    """weights: {bone_name: [(vertex_index, w), ...]} -> Armature modifier 蒙皮."""
    ob.parent = rig
    ob.parent_type = "OBJECT"
    ob.matrix_parent_inverse = rig.matrix_world.inverted()
    for bone, items in weights.items():
        vg = ob.vertex_groups.new(name=bone)
        for vi, w in items:
            if w > 1e-5:
                vg.add([vi], float(w), "REPLACE")
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    return mod


def add_skin_attr(ob, fn=None):
    """写入顶点色属性 SkinT (0=触手底端浅粉 .. 1=珊瑚红主体), 材质据此做柔和渐变."""
    me = ob.data
    n = len(me.vertices)
    attr = me.color_attributes.new("SkinT", "FLOAT_COLOR", "POINT")
    vals = np.ones((n, 4), np.float32)
    for i, v in enumerate(me.vertices):
        t = fn(v.co) if fn else smooth01((v.co.z - 0.004) / 0.042)
        vals[i, 0] = vals[i, 1] = vals[i, 2] = float(t)
        vals[i, 3] = 1.0
    attr.data.foreach_set("color", vals.ravel())
    return attr


# ---------------------------------------------------------------------------
# 身体解析曲面 (脸 / 身体 / 耳鳍 / 帽檐 全部共用, 保证零穿插)
# ---------------------------------------------------------------------------
def body_point(phi, theta, offset=0.0):
    """phi: 方位角 (0=正前方 -Y, +X 为正); theta: 仰角. 返回身体表面点."""
    ct = math.cos(theta)
    st = math.sin(theta)
    dx = math.sin(phi) * ct
    dy = -math.cos(phi) * ct
    dz = st
    r = 1.0 / math.sqrt((dx / BODY_RX) ** 2 + (dy / BODY_RY) ** 2 + (dz / BODY_RZ) ** 2)
    p = Vector((dx * r, dy * r, dz * r))
    if dz > 0.0:                      # 上圆: 头顶略微收窄 (下宽上圆的小团子)
        k = smooth01(dz / 0.95)
        p.x *= 1.0 - 0.180 * k
        p.y *= 1.0 - 0.085 * k
    else:                             # 下宽: 腮帮鼓鼓, 底部收进触手裙
        t = -dz
        cheek = 1.0 + 0.045 * math.exp(-((t - 0.34) / 0.24) ** 2) - 0.10 * t ** 2.2
        p.x *= cheek
        p.y *= 1.0 - 0.06 * t ** 2.2
    if offset:
        p += p.normalized() * offset
    return BODY_C + p


def body_radius_at(z, phi=math.pi / 2.0):
    """身体在高度 z 处沿方位角 phi 的水平半径 (用于帽檐/耳鳍贴合计算)."""
    dz = (z - BODY_C.z) / BODY_RZ
    dz = max(-0.999, min(0.999, dz))
    theta = math.asin(dz)
    p = body_point(phi, theta)
    return math.hypot(p.x - BODY_C.x, p.y - BODY_C.y)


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


def _paint_blush_marks(img, S, Z, px, side, color=EYE_CREAM_HEX, alpha=0.96, scale=1.0):
    """眼睛斜下方两条俏皮的奶油白斜杠腮红 (//)."""
    cx = side * BLUSH_S
    cz = BLUSH_Z
    for k in (-1.0, 1.0):
        x0 = cx + k * 0.0042 * scale
        pts = [(x0 - 0.0028 * scale, cz - 0.0052 * scale),
               (x0 + 0.0028 * scale, cz + 0.0052 * scale)]
        _over(img, hexrgb(color), _stroke(S, Z, pts, 0.0030 * scale, px) * alpha)


def _paint_blush_glow(img, S, Z, color, strength, brx=0.0125, brz=0.0078, cz=None):
    """眼睛斜下方的柔和红晕 (粉红微鼓腮帮 / 幸福红扑扑)."""
    cz = BLUSH_Z if cz is None else cz
    for side in (-1, 1):
        cx = side * BLUSH_S
        g = np.exp(-(((S - cx) / brx) ** 2 + ((Z - cz) / brz) ** 2))
        _over(img, hexrgb(color), g * strength)


def _paint_eye(img, S, Z, px, side, mode):
    cx = side * EYE_S
    Sm = (S - cx) * side          # 外眼角方向为 +
    Zm = Z - EYE_Z
    rx, rz = EYE_RX, EYE_RZ

    if mode == 1:                 # puffed_effort: 眯紧的 > <
        pts = [(rx * 0.86, rz * 0.56), (-rx * 0.60, 0.0), (rx * 0.86, -rz * 0.56)]
        _over(img, hexrgb(EYE_DARK_HEX), _stroke(Sm, Zm, pts, 0.0058, px))
        _over(img, hexrgb(EYE_DARK_HEX),
              _aa(_m_ellipse(Sm, Zm, rx * 0.86, rz * 0.56, 0.0036, 0.0036), px))
        _over(img, hexrgb(EYE_DARK_HEX),
              _aa(_m_ellipse(Sm, Zm, rx * 0.86, -rz * 0.56, 0.0036, 0.0036), px))
        return

    # 奶油白眼眶
    _over(img, hexrgb(EYE_CREAM_HEX), _aa(_m_ellipse(Sm, Zm, 0.0, 0.0, rx, rz), px))

    if mode == 2:                 # dizzy_oof: 可爱深棕 @ @ 蚊香圈
        n = 220
        pts = []
        for k in range(n + 1):
            t = k / n
            ang = t * 2.0 * math.pi * 2.35 + 0.6
            rr = rx * 0.76 * (1.0 - t * 0.90)
            pts.append((rr * math.cos(ang), rr * math.sin(ang)))
        _over(img, hexrgb(EYE_DARK_HEX), _stroke(Sm, Zm, pts, 0.0030, px))
        _over(img, hexrgb(EYE_DARK_HEX),
              _aa(_m_ellipse(Sm, Zm, 0.0, 0.0, 0.0028, 0.0028), px))
        return

    if mode == 4:                 # star_happy: 大眼睛里盛开璀璨暖金四角大星
        d = _m_star(Sm, Zm, 0.0, 0.0, rx * 0.98, rz * 0.98, 0.52)
        a = _aa(d, px)
        t = np.clip((Zm + rz) / (2.0 * rz), 0.0, 1.0)
        _over(img, _mix3(t, hexrgb("#f08a00"), hexrgb("#ffb81a"), hexrgb("#ffe270")), a)
        _over(img, hexrgb("#c06400"), _aa(np.abs(d + 0.0005) - 0.0011, px) * 0.9)
        _over(img, hexrgb("#fffbe6"),
              _aa(_m_star(Sm, Zm, 0.0, 0.0, rx * 0.40, rz * 0.40, 0.52), px) * 0.96)
        for (sx, sz, sr) in ((-0.0105, 0.0110, 0.0030), (0.0110, -0.0105, 0.0022)):
            _over(img, hexrgb("#fffbe0"), _aa(_m_star(Sm, Zm, sx, sz, sr, sr * 1.25, 0.5), px))
        return

    # 深巧克力棕瞳孔 (mode 0 / 3)
    k = 1.06 if mode == 3 else 1.0
    irx, irz = rx * 0.82 * k, rz * 0.84 * k
    d = _m_ellipse(Sm, Zm, 0.0, -0.0004, irx, irz)
    a = _aa(d, px)
    t = np.clip((Zm + irz) / (2.0 * irz), 0.0, 1.0)
    _over(img, _mix3(t, hexrgb("#4a241a"), hexrgb(EYE_DARK_HEX), hexrgb("#24100c")), a)
    # 瞳孔下缘的柔和暖光
    g = np.exp(-((Sm / (irx * 0.66)) ** 2 + ((Zm + irz * 0.64) / (irz * 0.26)) ** 2))
    _over(img, hexrgb("#7a3c2a"), g * a * 0.30)
    if mode == 3:                 # 灵光一闪: 暖金光晕 + 超大四角星高光
        gg = np.exp(-((Sm / (irx * 0.92)) ** 2 + (Zm / (irz * 0.92)) ** 2))
        _over(img, hexrgb("#ffb52e"), gg * a * 0.30)
        _over(img, (1, 1, 1), _aa(_m_star(Sm, Zm, 0.0, 0.0010, 0.0128, 0.0142, 0.5), px) * 0.99)
        _over(img, hexrgb("#fff4c0"),
              _aa(_m_star(Sm, Zm, 0.0, 0.0010, 0.0058, 0.0066, 0.5), px) * 0.9)
        for (sx, sz, sr) in ((-0.0125, -0.0100, 0.0032), (0.0125, -0.0105, 0.0022)):
            _over(img, (1, 1, 1), _aa(_m_ellipse(Sm, Zm, sx, sz, sr, sr * 1.05), px))
        return

    # mode 0: 标志性白色四角星高光 + 两颗圆高光点
    _over(img, (1, 1, 1), _aa(_m_star(Sm, Zm, -0.0012, 0.0030, 0.0105, 0.0118, 0.5), px) * 0.99)
    _over(img, (1, 1, 1), _aa(_m_ellipse(Sm, Zm, -0.0098, -0.0098, 0.0030, 0.0032), px) * 0.97)
    _over(img, (1, 1, 1), _aa(_m_ellipse(Sm, Zm, 0.0092, -0.0106, 0.0019, 0.0021), px) * 0.95)


def _paint_mouth(img, S, Z, px, mode):
    cz = MOUTH_Z
    if mode == 0:                 # 甜甜小小的深棕微笑弧线 (嘴角向上翘)
        pts = []
        for k in range(41):
            t = k / 40.0
            x = -0.0080 + 0.0160 * t
            u = 1.0 - (2.0 * t - 1.0) ** 2
            pts.append((x, cz + 0.0036 - 0.0040 * u))
        _over(img, hexrgb(LINE_HEX), _stroke(S, Z, pts, 0.0027, px))
        for sx in (-1.0, 1.0):
            _over(img, hexrgb(LINE_HEX),
                  _aa(_m_ellipse(S, Z, sx * 0.0080, cz + 0.0038, 0.0017, 0.0017), px))
    elif mode == 1:               # 抿紧可爱小嘴 (嘴角微翘)
        pts = [(-0.0066, cz + 0.0018), (-0.0033, cz - 0.0004), (0.0, cz + 0.0002),
               (0.0033, cz - 0.0004), (0.0066, cz + 0.0018)]
        _over(img, hexrgb(LINE_HEX), _stroke(S, Z, pts, 0.0027, px))
    elif mode == 2:               # 惊讶小 o 嘴
        _over(img, hexrgb(LINE_HEX),
              _aa(_m_ellipse(S, Z, 0.0, cz - 0.0004, 0.0046, 0.0056), px))
        _over(img, hexrgb("#c0504a"),
              _aa(_m_ellipse(S, Z, 0.0, cz - 0.0004, 0.0030, 0.0038), px))
    elif mode == 3:               # 惊喜开心小张嘴
        gate = np.clip((cz + 0.0022 - Z) / px, 0.0, 1.0)
        _over(img, hexrgb(LINE_HEX),
              _aa(_m_ellipse(S, Z, 0.0, cz + 0.0022, 0.0092, 0.0088), px) * gate)
        _over(img, hexrgb("#c8484a"),
              _aa(_m_ellipse(S, Z, 0.0, cz + 0.0018, 0.0076, 0.0072), px) * gate)
        _over(img, hexrgb("#ff9a9a"),
              _aa(_m_ellipse(S, Z, 0.0, cz - 0.0040, 0.0054, 0.0034), px) * gate)
    else:                         # 幸福弯弯大笑嘴
        gate = np.clip((cz + 0.0016 - Z) / px, 0.0, 1.0)
        d = _m_ellipse(S, Z, 0.0, cz + 0.0040, 0.0140, 0.0128)
        _over(img, hexrgb(LINE_HEX), _aa(d, px) * gate)
        _over(img, hexrgb("#c8484a"),
              _aa(_m_ellipse(S, Z, 0.0, cz + 0.0036, 0.0120, 0.0108), px) * gate)
        _over(img, (1, 1, 1),
              _aa(_m_ellipse(S, Z, 0.0, cz + 0.0036, 0.0120, 0.0108), px) * gate *
              np.clip((Z - (cz - 0.0020)) / px, 0.0, 1.0) * 0.94)
        _over(img, hexrgb("#ff9a9a"),
              _aa(_m_ellipse(S, Z, 0.0, cz - 0.0052, 0.0080, 0.0046), px) * gate)


def _paint_expression(mode):
    S, Z, pxs, pxz = _cell_ctx()
    px = 0.5 * (pxs + pxz)
    img = np.zeros((CELL, CELL, 4), np.float32)

    if mode == 0:
        _paint_blush_glow(img, S, Z, "#ff7a72", 0.30)
    elif mode == 1:
        _paint_blush_glow(img, S, Z, "#ff5a52", 0.72, brx=0.0150, brz=0.0100)
        for side in (-1, 1):      # 粉红微鼓腮帮的弧线
            cx = side * BLUSH_S
            pts = [(cx + side * 0.0060, BLUSH_Z + 0.0082), (cx + side * 0.0128, BLUSH_Z + 0.0010),
                   (cx + side * 0.0108, BLUSH_Z - 0.0074)]
            _over(img, hexrgb("#d8403c"), _stroke(S, Z, pts, 0.0018, px) * 0.85)
    elif mode == 2:
        _paint_blush_glow(img, S, Z, "#ff7a72", 0.26)
    elif mode == 3:
        _paint_blush_glow(img, S, Z, "#ff8a78", 0.40, brx=0.0130, brz=0.0082)
    else:
        _paint_blush_glow(img, S, Z, "#ff4a48", 0.66, brx=0.0150, brz=0.0098)

    for side in (-1, 1):
        _paint_eye(img, S, Z, px, side, mode)
    for side in (-1, 1):
        _paint_blush_marks(img, S, Z, px, side,
                           alpha=0.97 if mode != 1 else 0.92,
                           scale=1.0 if mode != 4 else 1.08)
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
    hw = EYE_RX * 1.40
    zt0 = EYE_Z + EYE_RZ * 1.25
    zb0 = EYE_Z - EYE_RZ * 1.05
    for side in (-1, 1):
        x = (S - side * EYE_S) / hw
        dip = 0.0062 * (1.0 - np.clip(x * x, 0.0, 1.0))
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
def _mat(name, base, rough=0.5, coat=0.0, sss=0.0, metallic=0.0, sheen=0.0,
         coat_rough=0.08, sss_scale=0.004):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (base[0], base[1], base[2], 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = coat_rough
    if sss > 0.0:
        b.inputs["Subsurface Weight"].default_value = sss
        b.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.25)
        b.inputs["Subsurface Scale"].default_value = sss_scale
    if sheen > 0.0:
        b.inputs["Sheen Weight"].default_value = sheen
        b.inputs["Sheen Roughness"].default_value = 0.5
    return mat


def _skin_ramp(nt):
    """SkinT 顶点色 -> 珊瑚红 / 浅暖粉 渐变 (哑光软胶 + 微丝绒)."""
    N, L = nt.nodes, nt.links
    at = N.new("ShaderNodeAttribute")
    at.attribute_name = "SkinT"
    ramp = N.new("ShaderNodeValToRGB")
    e = ramp.color_ramp.elements
    e[0].position = 0.0
    e[0].color = (*srgb(SKIN_LIGHT_HEX), 1.0)
    e[1].position = 1.0
    e[1].color = (*srgb(SKIN_HEX), 1.0)
    mid = e.new(0.50)
    mid.color = (*srgb("#e2504a"), 1.0)
    L.new(at.outputs["Fac"], ramp.inputs["Fac"])
    return ramp.outputs["Color"]


def _make_skin_material(name):
    """高定 Pop Mart 哑光软胶 / 微丝绒珊瑚红皮肤."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    L = nt.links
    L.new(_skin_ramp(nt), b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.38
    b.inputs["Subsurface Weight"].default_value = 0.22
    b.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.25)
    b.inputs["Subsurface Scale"].default_value = 0.004
    b.inputs["Coat Weight"].default_value = 0.14
    b.inputs["Coat Roughness"].default_value = 0.28
    b.inputs["Sheen Weight"].default_value = 0.08
    b.inputs["Sheen Roughness"].default_value = 0.45
    return mat


def _make_face_material(atlas, lid):
    """珊瑚红皮肤 + 5 格表情图集 + 眨眼眼睑, 全部由着色器 Value 节点关键帧驱动."""
    mat = bpy.data.materials.new("MYT_FaceSkin")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    b = N["Principled BSDF"]
    b.inputs["Subsurface Weight"].default_value = 0.22
    b.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.25)
    b.inputs["Subsurface Scale"].default_value = 0.004
    b.inputs["Coat Roughness"].default_value = 0.20
    b.inputs["Sheen Weight"].default_value = 0.08
    b.inputs["Sheen Roughness"].default_value = 0.45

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
                 mnode("DIVIDE", mnode("ABSOLUTE", mnode("SUBTRACT", M, mb)), 0.085),
                 clamp=True)
    gate = mnode("MULTIPLY", mnode("MULTIPLY", blink, 12.0, clamp=True), lid_a)
    a2 = mnode("MULTIPLY", line, gate)
    a_all = mnode("MAXIMUM", a1, a2)
    fac = mnode("DIVIDE", a2, mnode("MAXIMUM", a_all, 1e-4), clamp=True)

    mixc = N.new("ShaderNodeMixRGB")
    L.new(fac, mixc.inputs["Fac"])
    L.new(tex.outputs["Color"], mixc.inputs["Color1"])
    mixc.inputs["Color2"].default_value = (*srgb(LINE_HEX), 1.0)

    base = N.new("ShaderNodeMixRGB")
    L.new(a_all, base.inputs["Fac"])
    L.new(_skin_ramp(nt), base.inputs["Color1"])
    L.new(mixc.outputs["Color"], base.inputs["Color2"])
    L.new(base.outputs["Color"], b.inputs["Base Color"])

    # 轻微清漆角膜高光层: 眼睛处更亮更光滑
    rough = N.new("ShaderNodeMapRange")
    L.new(a_all, rough.inputs["Value"])
    rough.inputs["To Min"].default_value = 0.38
    rough.inputs["To Max"].default_value = 0.10
    L.new(rough.outputs["Result"], b.inputs["Roughness"])
    coat = N.new("ShaderNodeMapRange")
    L.new(a_all, coat.inputs["Value"])
    coat.inputs["To Min"].default_value = 0.14
    coat.inputs["To Max"].default_value = 0.48
    L.new(coat.outputs["Result"], b.inputs["Coat Weight"])

    L.new(mixc.outputs["Color"], b.inputs["Emission Color"])
    L.new(mnode("MULTIPLY", a_all, 0.12), b.inputs["Emission Strength"])
    return mat, {"expr_mode": v_expr, "eye_blink": v_blink}


def _make_clip_material():
    """帽檐上的暖金四角星小徽章 (emission 由 clip_glow 驱动)."""
    mat = bpy.data.materials.new("MYT_Clip")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    b = N["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*srgb("#ffb81c"), 1.0)
    b.inputs["Metallic"].default_value = 0.45
    b.inputs["Roughness"].default_value = 0.26
    b.inputs["Coat Weight"].default_value = 0.5
    b.inputs["Emission Color"].default_value = (1.0, 0.70, 0.18, 1.0)
    v = N.new("ShaderNodeValue")
    v.name = v.label = "clip_glow"
    v.outputs[0].default_value = 0.2
    add = N.new("ShaderNodeMath")
    add.operation = "ADD"
    L.new(v.outputs[0], add.inputs[0])
    add.inputs[1].default_value = 0.22
    L.new(add.outputs[0], b.inputs["Emission Strength"])
    return mat


def _make_clip_glow_material():
    """金星徽章光晕片: 径向衰减的半透明自发光, 强度由 clip_glow 驱动."""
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
    fall = mnode("MULTIPLY", mnode("SUBTRACT", 1.0, r, clamp=True),
                 mnode("SUBTRACT", 1.0, r, clamp=True))
    v = N.new("ShaderNodeValue")
    v.name = v.label = "clip_glow"
    v.outputs[0].default_value = 0.2
    k = mnode("MULTIPLY", mnode("DIVIDE", mnode("SUBTRACT", v.outputs[0], 0.35), 1.2, clamp=True),
              0.55)
    alpha = mnode("MULTIPLY", fall, k)
    em.inputs["Color"].default_value = (1.0, 0.86, 0.45, 1.0)
    L.new(mnode("MULTIPLY", v.outputs[0], 1.8), em.inputs["Strength"])
    L.new(alpha, mix.inputs[0])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def make_materials():
    atlas = build_expression_atlas()
    lid = build_blink_lid_map()
    M = {}
    face, nodes = _make_face_material(atlas, lid)
    M["face"] = face
    M["skin"] = _make_skin_material("MYT_Skin")
    M["sucker"] = _mat("MYT_Sucker", srgb("#ffd2cc"), rough=0.30, coat=0.30, sss=0.15)
    M["sucker_in"] = _mat("MYT_SuckerIn", srgb("#f79a92"), rough=0.30, coat=0.30, sss=0.15)
    M["hat"] = _mat("MYT_HatRed", srgb(HAT_RED_HEX), rough=0.58, sheen=0.5)
    M["fur"] = _mat("MYT_Fur", srgb(FUR_HEX), rough=0.86, sheen=0.9, sss=0.10)
    M["clip"] = _make_clip_material()
    M["clip_glow"] = _make_clip_glow_material()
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
        # HairCurl_* = 头顶小飞象圆耳鳍 (弹性扑扇)
        add("HairCurl_" + side, (sx * FIN_ROOT.x, FIN_ROOT.y, FIN_ROOT.z),
            (sx * FIN_TIP.x, FIN_TIP.y, FIN_TIP.z), "Head")
        # HairBack_* = 后侧胖圆触手 (与 mod_maiyatang 一致: Head 的子骨)
        add("HairBack_" + side, (sx * BACK_TENT_ROOT.x, BACK_TENT_ROOT.y, BACK_TENT_ROOT.z),
            (sx * BACK_TENT_TIP.x, BACK_TENT_TIP.y, BACK_TENT_TIP.z), "Head")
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


def _body_weights(co):
    """按高度把身体顶点平滑分配给 Pelvis / Torso / Head (挤压拉伸不断节)."""
    z = co.z
    w_pelvis = 1.0 - smooth01((z - 0.092) / (0.118 - 0.092))
    w_head = smooth01((z - 0.140) / (0.166 - 0.140))
    w_torso = max(0.0, 1.0 - w_pelvis - w_head)
    return {"Pelvis": w_pelvis, "Torso": w_torso, "Head": w_head}


def _tentacle_weights(co, bone="Pelvis", z0=0.030, z1=0.074):
    """辅助触手: 根部跟随骨骼, 末端 100% 跟 Root (坐屁股墩时被压扁而不是穿进桌面)."""
    w_root = 1.0 - smooth01((co.z - z0) / (z1 - z0))
    return {bone: 1.0 - w_root, "Root": w_root}


def _build_body(coll, M, rig, meshes):
    nu, nv = 80, 48
    rows = []
    for j in range(nv + 1):
        th = -math.pi / 2.0 + math.pi * j / nv
        rows.append([body_point(2.0 * math.pi * i / nu, th) for i in range(nu)])
    v, f = build_grid(rows, close_u=True, collapse_first=True, collapse_last=True)
    mb = MeshBuilder()
    mb.add(v, f, 0)
    ob = mb.build("MYT_Head", [M["face"]], coll, subsurf=1)
    _assign_face_uv(ob)
    add_skin_attr(ob)
    w = {"Pelvis": [], "Torso": [], "Head": []}
    for i, vert in enumerate(ob.data.vertices):
        ww = _body_weights(vert.co)
        for k in w:
            w[k].append((i, ww[k]))
    skin_to_bones(ob, rig, w)
    meshes[ob.name] = ob
    return ob


def _build_side_tentacle(coll, M, rig, meshes, sx, side):
    """两侧胖圆辅助触手 (绑 Pelvis, 末端蒙皮 Root -> 坐姿压扁不穿地)."""
    root = Vector((sx * SIDE_TENT_ROOT.x, SIDE_TENT_ROOT.y, SIDE_TENT_ROOT.z))
    tip = Vector((sx * SIDE_TENT_TIP.x, SIDE_TENT_TIP.y, SIDE_TENT_TIP.z))
    n = 9
    path, radii = [], []
    for i in range(n):
        t = i / (n - 1.0)
        p = root.lerp(tip, t)
        p.x += sx * 0.006 * math.sin(t * math.pi)          # 微微外鼓
        path.append(p)
        radii.append(lerp(0.0235, 0.0190, t))
    mb = MeshBuilder()
    v, f = tube(path, radii, seg=20, cap_start=True, cap_end=True, up=Vector((0, -1, 0)))
    for p in v:                                             # 底端略微修平
        if p.z < 0.0085:
            p.z = 0.0085
    mb.add(v, f, 0)
    _add_suckers(mb, path, radii, (3, 5, 7), (sx * 0.5, -1.0, 0.0), scale=0.36)
    ob = mb.build("MYT_Tentacle_Side_" + side, [M["skin"], M["sucker"], M["sucker_in"]],
                  coll, subsurf=1)
    add_skin_attr(ob)
    w = {"Pelvis": [], "Root": []}
    for i, vert in enumerate(ob.data.vertices):
        ww = _tentacle_weights(vert.co)
        for k in w:
            w[k].append((i, ww[k]))
    skin_to_bones(ob, rig, w)
    meshes[ob.name] = ob
    return ob


def _build_back_tentacle(coll, M, rig, meshes, sx, side):
    """后侧胖圆触手 (绑 HairBack_L/R, 底部俏皮翘起 >= 0.014m)."""
    root = Vector((sx * BACK_TENT_ROOT.x, BACK_TENT_ROOT.y, BACK_TENT_ROOT.z))
    tip = Vector((sx * BACK_TENT_TIP.x, BACK_TENT_TIP.y, BACK_TENT_TIP.z))
    n = 9
    path, radii = [], []
    for i in range(n):
        t = i / (n - 1.0)
        p = root.lerp(tip, t)
        p.y += 0.005 * math.sin(t * math.pi)
        path.append(p)
        radii.append(lerp(0.0225, 0.0180, t))
    mb = MeshBuilder()
    v, f = tube(path, radii, seg=20, cap_start=True, cap_end=True, up=Vector((0, 0, 1)))
    for p in v:
        if p.z < 0.0180:
            p.z = 0.0180
    mb.add(v, f, 0)
    _add_suckers(mb, path, radii, (4, 6), (sx * 0.4, 1.0, 0.2), scale=0.36)
    ob = mb.build("MYT_HairBack_" + side, [M["skin"], M["sucker"], M["sucker_in"]],
                  coll, subsurf=1)
    add_skin_attr(ob)
    # 根部跟随 HairBack 骨骼 (弹性摆动), 末端蒙皮 Root (坐屁股墩压扁不穿桌面)
    w = {"HairBack_" + side: [], "Root": []}
    for i, vert in enumerate(ob.data.vertices):
        ww = _tentacle_weights(vert.co, "HairBack_" + side, 0.034, 0.080)
        for k in w:
            w[k].append((i, ww[k]))
    skin_to_bones(ob, rig, w)
    meshes[ob.name] = ob
    return ob


def _build_fin(coll, M, rig, meshes, sx, side):
    """头顶小飞象圆耳鳍 (短圆厚实, 微微向上向外翘起), 绑 HairCurl_L/R."""
    c = Vector((sx * FIN_CENTER.x, FIN_CENTER.y, FIN_CENTER.z))
    axis = (Vector((sx * FIN_TIP.x, FIN_TIP.y, FIN_TIP.z)) -
            Vector((sx * FIN_ROOT.x, FIN_ROOT.y, FIN_ROOT.z))).normalized()
    rot = frame_from(axis, Vector((0.0, 0.0, 1.0)))
    mb = MeshBuilder()
    v, f = ellipsoid(c, (0.0240, 0.0200, 0.0110), rot, nu=26, nv=14)
    mb.add(v, f, 0)
    # 耳鳍根部: 粗壮圆润的过渡圆球, 一半埋进头侧 -> 平滑贴入头侧, 不像蘑菇头
    r0 = Vector((sx * 0.0640, 0.0320, 0.2020))
    v, f = ellipsoid(r0, (0.0200, 0.0185, 0.0170), rot, nu=22, nv=14)
    mb.add(v, f, 0)
    r1 = Vector((sx * 0.0700, 0.0360, 0.2035))
    v, f = ellipsoid(r1, (0.0180, 0.0170, 0.0145), rot, nu=20, nv=12)
    mb.add(v, f, 0)
    ob = mb.build("MYT_HairCurl_" + side, [M["skin"]], coll, subsurf=1)
    add_skin_attr(ob, lambda co: 1.0)
    parent_to_bone(ob, rig, "HairCurl_" + side)
    meshes[ob.name] = ob
    return ob


def _build_arm(coll, M, rig, meshes, sx, side):
    """前侧红触手臂: 圆润锥形 Q 弹触手, 关节球过渡 -> 零断节."""
    sh, el, wr, tip = _arm_points(sx)
    d = (el - sh).normalized()
    inward = Vector((-sx * 0.55, -1.0, 0.0)).normalized()   # 吸盘朝前内侧 (上举时不戳进身体)

    mb = MeshBuilder()
    v, f = ellipsoid(sh + d * 0.006, (0.0175, 0.0175, 0.0175), None, nu=20, nv=12)
    mb.add(v, f, 0)
    v, f = tube([sh, sh.lerp(el, 0.5), el], [0.0172, 0.0166, 0.0158], seg=20)
    mb.add(v, f, 0)
    ob = mb.build("MYT_Arm%s_Upper" % side, [M["skin"]], coll)
    add_skin_attr(ob, lambda co: 1.0)
    parent_to_bone(ob, rig, "Arm_%s_Upper" % side)
    meshes[ob.name] = ob

    mb = MeshBuilder()
    v, f = ellipsoid(el, (0.0158, 0.0158, 0.0158), None, nu=18, nv=10)
    mb.add(v, f, 0)
    path = [el, el.lerp(wr, 0.5), wr]
    radii = [0.0156, 0.0146, 0.0134]
    v, f = tube(path, radii, seg=20)
    mb.add(v, f, 0)
    _add_suckers(mb, path, radii, (1,), inward, scale=0.40)
    ob = mb.build("MYT_Arm%s_Lower" % side, [M["skin"], M["sucker"], M["sucker_in"]], coll)
    add_skin_attr(ob, lambda co: 1.0)
    parent_to_bone(ob, rig, "Arm_%s_Lower" % side)
    meshes[ob.name] = ob

    mb = MeshBuilder()
    v, f = ellipsoid(wr, (0.0132, 0.0132, 0.0132), None, nu=18, nv=10)
    mb.add(v, f, 0)
    path = [wr, wr.lerp(tip, 0.55), tip]
    radii = [0.0130, 0.0124, 0.0110]
    v, f = tube(path, radii, seg=20)
    mb.add(v, f, 0)
    _add_suckers(mb, path, radii, (1,), inward, scale=0.42)
    ob = mb.build("MYT_Hand_" + side, [M["skin"], M["sucker"], M["sucker_in"]], coll)
    add_skin_attr(ob, lambda co: 1.0)
    parent_to_bone(ob, rig, "Hand_" + side)
    meshes[ob.name] = ob
    return ob


def _build_leg(coll, M, rig, meshes, sx, side):
    """主短圆触手脚: 胖嘟嘟, 底面修平严格 min_z = 0.000."""
    x = sx * HIP_X
    hip = Vector((x, 0.0, HIP_Z))
    ankle = Vector((x, 0.0, ANKLE_Z))
    mb = MeshBuilder()
    path = [hip + Vector((0, 0, 0.014)), hip.lerp(ankle, 0.45), ankle + Vector((0, 0, 0.006))]
    radii = [0.0260, 0.0245, 0.0215]
    v, f = tube(path, radii, seg=22, up=Vector((0, -1, 0)))
    for p in v:                                             # 半球封口不得伸到脚底以下
        if p.z < 0.004:
            p.z = 0.004
    mb.add(v, f, 0)
    ob = mb.build("MYT_Leg_" + side, [M["skin"]], coll)
    add_skin_attr(ob)
    parent_to_bone(ob, rig, "Leg_" + side)
    meshes[ob.name] = ob

    mb = MeshBuilder()
    c = Vector((x + sx * 0.0040, -0.0130, 0.0185))
    v, f = ellipsoid(c, (0.0245, 0.0340, 0.0230), None, nu=30, nv=16)
    for p in v:
        if p.z < 0.0:
            p.z = 0.0
    mb.add(v, f, 0)
    # 脚掌与腿的过渡圆球
    v, f = ellipsoid(Vector((x, -0.002, 0.0250)), (0.0235, 0.0235, 0.0165), None, nu=22, nv=12)
    for p in v:
        if p.z < 0.0:
            p.z = 0.0
    mb.add(v, f, 0)
    # 脚尖内侧 2 颗精致小吸盘
    path = [Vector((x + sx * 0.0040, -0.022, 0.018)), Vector((x + sx * 0.0040, -0.034, 0.013)),
            Vector((x + sx * 0.0040, -0.044, 0.010))]
    radii = [0.0215, 0.0180, 0.0150]
    _add_suckers(mb, path, radii, (1,), (0.0, -0.55, 0.85), scale=0.34)
    ob = mb.build("MYT_Foot_" + side, [M["skin"], M["sucker"], M["sucker_in"]], coll)
    add_skin_attr(ob)
    parent_to_bone(ob, rig, "Foot_" + side)
    meshes[ob.name] = ob
    return ob


def _hat_star_mesh(center, normal, r_out=0.0125, r_in=0.0050, thick=0.0042, seg=32):
    """立体暖金四角星小徽章."""
    n = Vector(normal).normalized()
    up = Vector((0.0, 0.0, 1.0))
    t1 = up.cross(n).normalized()          # 水平切向 -> 四角星的左右尖角
    t2 = n.cross(t1).normalized()          # 向上 -> 四角星的上下尖角
    rows = []
    # 正面: 中心鼓起 (首行重复 seg 个相同点, 让 build_grid 塌缩成极点)
    rows.append([center + n * (thick * 1.15)] * seg)
    ring = []
    for i in range(seg):
        a = 2.0 * math.pi * i / seg
        k = 0.5 + 0.5 * math.cos(4.0 * a)
        rr = lerp(r_in, r_out, k ** 1.6)
        ring.append(center + (t1 * math.cos(a) + t2 * math.sin(a)) * (rr * 0.62) + n * thick)
    rows.append(ring)
    ring = []
    for i in range(seg):
        a = 2.0 * math.pi * i / seg
        k = 0.5 + 0.5 * math.cos(4.0 * a)
        rr = lerp(r_in, r_out, k ** 1.6)
        ring.append(center + (t1 * math.cos(a) + t2 * math.sin(a)) * rr + n * (thick * 0.35))
    rows.append(ring)
    ring = []
    for i in range(seg):
        a = 2.0 * math.pi * i / seg
        k = 0.5 + 0.5 * math.cos(4.0 * a)
        rr = lerp(r_in, r_out, k ** 1.6) * 0.92
        ring.append(center + (t1 * math.cos(a) + t2 * math.sin(a)) * rr - n * 0.0015)
    rows.append(ring)
    return build_grid(rows, close_u=True, collapse_first=True, collapse_last=False)


def _build_hat(coll, M, rig, meshes):
    """歪戴红白奶油毛球圣诞帽 + 帽檐右前侧暖金四角星徽章."""
    a = HAT_AXIS
    rot = frame_from(a)
    mb = MeshBuilder()
    # 帽身: 饱满软萌, 向右 (+X) 自然弯垂
    p = [HAT_BASE + a * 0.002,
         HAT_BASE + a * 0.020,
         HAT_BASE + Vector((0.0080, 0.0010, 0.0400)),
         HAT_BASE + Vector((0.0280, 0.0030, 0.0610)),
         HAT_BASE + Vector((0.0500, 0.0050, 0.0630)),
         HAT_BASE + Vector((0.0660, 0.0070, 0.0500))]
    radii = [0.0440, 0.0400, 0.0310, 0.0220, 0.0140, 0.0090]
    v, f = tube(p, radii, seg=30, cap_start=False, cap_end=True, up=Vector((0, -1, 0)))
    mb.add(v, f, 0)
    # 帽底薄封盖 (不能向后鼓成半球, 否则滑落盖眼时会插进脸面)
    v, f = ellipsoid(HAT_BASE + a * 0.0040, (0.0430, 0.0430, 0.0040), rot, nu=28, nv=10)
    mb.add(v, f, 0)
    ob = mb.build("MYT_SantaHat", [M["hat"]], coll, subsurf=1)
    parent_to_bone(ob, rig, "SantaHat")
    meshes[ob.name] = ob

    # 帽檐: 云朵 / 奶油泡芙一样波浪状蓬松圆润的奶白厚毛绒
    mb = MeshBuilder()
    nb = 10

    def brim_mod(phi, ang):
        w = math.sin(nb * phi + 0.4)
        return (0.0030 * w, 0.0042 * w)

    v, f = torus(HAT_BASE + a * 0.0030, HAT_BRIM_R, HAT_BRIM_TUBE, rot, nu=96, nv=14,
                 mod=brim_mod)
    mb.add(v, f, 0)
    for i in range(nb):                      # 泡芙圆球 (云朵一样蓬松圆润)
        ph = 2.0 * math.pi * (i - 0.35) / nb
        cc = HAT_BASE + a * 0.0030 + rot @ Vector((HAT_BRIM_R * math.cos(ph),
                                                   HAT_BRIM_R * math.sin(ph), 0.0))
        rr = 0.0182 + 0.0014 * math.sin(i * 2.1)
        v, f = ellipsoid(cc, (rr, rr, rr * 0.94), rot, nu=20, nv=12)
        mb.add(v, f, 0)
    # 顶端圆滚滚的奶白大毛球
    v, f = ellipsoid(p[-1] + Vector((0.0040, 0.0, -0.0050)), (0.0150, 0.0150, 0.0150),
                     None, nu=24, nv=14)
    mb.add(v, f, 0)
    ob = mb.build("MYT_SantaHat_Fur", [M["fur"]], coll, subsurf=1)
    fluffify(ob, amp=0.0011, freq=380.0, seed=3.7)
    parent_to_bone(ob, rig, "SantaHat")
    meshes[ob.name] = ob

    # 帽檐右前侧的暖金四角星小徽章 (世界坐标: 方位角 +20° = 角色右前方, 明显突出帽檐外缘)
    az = math.radians(20.0)
    radial = Vector((math.sin(az), -math.cos(az), 0.0))
    ring_c = HAT_BASE + a * 0.0030
    star_n = (radial + a * 0.15).normalized()
    star_c = ring_c + radial * (HAT_BRIM_R + 0.0260) + a * 0.0020
    mb = MeshBuilder()
    v, f = _hat_star_mesh(star_c, star_n, r_out=0.0190, r_in=0.0078, thick=0.0056)
    mb.add(v, f, 0)
    ob = mb.build("MYT_HatStar", [M["clip"]], coll)
    parent_to_bone(ob, rig, "SantaHat")
    meshes[ob.name] = ob

    # 金星光晕片 (clip_glow_halo)
    me = bpy.data.meshes.new("MYT_HatStarGlow")
    s = 0.024
    cc = star_c + star_n * 0.0075
    t1 = star_n.orthogonal().normalized()
    t2 = star_n.cross(t1)
    vs = [cc + t1 * s + t2 * s, cc - t1 * s + t2 * s, cc - t1 * s - t2 * s, cc + t1 * s - t2 * s]
    me.from_pydata([tuple(v_) for v_ in vs], [], [(0, 1, 2, 3)])
    me.materials.append(M["clip_glow"])
    uvl = me.uv_layers.new(name="GlowUV")
    for li, uv in enumerate(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))):
        uvl.data[li].uv = uv
    me.update()
    ob = bpy.data.objects.new("MYT_HatStarGlow", me)
    coll.objects.link(ob)
    parent_to_bone(ob, rig, "SantaHat")
    meshes[ob.name] = ob
    return ob


# ---------------------------------------------------------------------------
# 对外 API
# ---------------------------------------------------------------------------
def build_red_octopus(scene):
    """创建 Collection 'Hero_Maiyatang' 与完整角色, 返回 assets 字典."""
    coll = bpy.data.collections.new(COLL_NAME)
    scene.collection.children.link(coll)
    M, nodes = make_materials()
    rig = build_armature(coll)
    meshes = {}
    _build_body(coll, M, rig, meshes)
    for side, sx in (("L", 1.0), ("R", -1.0)):
        _build_fin(coll, M, rig, meshes, sx, side)
        _build_side_tentacle(coll, M, rig, meshes, sx, side)
        _build_back_tentacle(coll, M, rig, meshes, sx, side)
        _build_arm(coll, M, rig, meshes, sx, side)
        _build_leg(coll, M, rig, meshes, sx, side)
    _build_hat(coll, M, rig, meshes)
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


def set_red_octopus_expression(assets, frame, expr_mode=0, eye_blink=0.0, clip_glow=0.2):
    """在 frame 帧为 表情模式 / 眨眼 / 金星徽章发光强度 打关键帧."""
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
    """摆出 踮脚 + 身体拉伸 + 双臂上举 的够星姿势, 返回世界空间指尖最高 Z."""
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
    """圣诞帽滑落盖住两只大眼睛 (Shot3 f296 喜剧姿势), 之后用 _reset_pose 复位."""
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
def _mesh_min_dist(pts_a, pts_b):
    d = np.linalg.norm(pts_a[:, None, :] - pts_b[None, :, :], axis=2)
    return float(d.min())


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

    # ---- 1 骨骼契约 ----
    names = set(rig.data.bones.keys())
    check("01_bones_contract", names == set(BONES) and len(names) == len(BONES),
          "%d bones (film_spec.MAIYATANG_BONES)" % len(names))
    check("02_rotation_mode_XYZ",
          all(pb.rotation_mode == "XYZ" for pb in rig.pose.bones))
    check("03_no_STRETCH_TO",
          not any(c.type == "STRETCH_TO" for pb in rig.pose.bones for c in pb.constraints))
    check("04_inherit_scale_NONE",
          all(_get_inherit_scale(b) == "NONE" for b in rig.data.bones if b.parent))

    # ---- 2 几何 ----
    rest = {k: _world_verts(o) for k, o in meshes.items()}
    zmin = min(float(v[:, 2].min()) for v in rest.values())
    check("05_sole_min_z", abs(zmin) <= 1e-4, "min_z=%.6f" % zmin)
    body = rest["MYT_Head"]
    bz0, bz1 = float(body[:, 2].min()), float(body[:, 2].max())
    check("06_body_height", 0.070 <= bz0 <= 0.085 and 0.250 <= bz1 <= 0.270,
          "body z=%.4f..%.4f" % (bz0, bz1))
    zmax = max(float(v[:, 2].max()) for v in rest.values())
    check("07_total_height", zmax <= 0.345, "max_z=%.4f (含圣诞帽)" % zmax)
    bw = float(body[:, 0].max() - body[:, 0].min())
    bd = float(body[:, 1].max() - body[:, 1].min())
    check("08_body_width", 0.148 <= bw <= 0.164, "width=%.4f" % bw)
    check("09_body_depth", 0.130 <= bd <= 0.150, "depth=%.4f" % bd)
    sh = _bone_world(rig, "Arm_L_Upper")
    check("10_shoulder_z", abs(sh.z - SPEC["shoulder_z"]) < 0.002, "shoulder_z=%.4f" % sh.z)
    alen = sum(rig.data.bones[n].length for n in ("Arm_L_Upper", "Arm_L_Lower", "Hand_L"))
    check("11_arm_len", abs(alen - SPEC["arm_len"]) < 0.002, "arm_len=%.4f" % alen)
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

    # ---- 3 灵魂特征 ----
    fin_ok = True
    fin_info = []
    for side, sx in (("L", 1.0), ("R", -1.0)):
        fin = rest["MYT_HairCurl_" + side]
        cx = float(fin[:, 0].mean())
        cz = float(fin[:, 2].mean())
        fin_ok = fin_ok and (0.070 <= abs(cx) <= 0.100) and (0.195 <= cz <= 0.232)
        fin_info.append("%s x=%.3f z=%.3f" % (side, cx, cz))
    check("15_dumbo_ear_fins", fin_ok, " ".join(fin_info))
    hbl = rest["MYT_HairBack_L"]
    hbr = rest["MYT_HairBack_R"]
    hb_min = min(float(hbl[:, 2].min()), float(hbr[:, 2].min()))
    check("16_back_tentacle_lifted", hb_min >= 0.014, "min_z=%.4f" % hb_min)
    tents = [n for n in meshes if n.startswith("MYT_Tentacle_Side_")]
    check("17_tentacle_count", len(tents) == 2 and len(meshes) >= 14,
          "%d meshes" % len(meshes))
    # 严禁凸起鼻子: 脸面顶点必须严格落在解析曲面上 (无任何向外凸起)
    me = meshes["MYT_Head"].data
    over = 0.0
    for v in me.vertices:
        if v.co.y < -0.02:
            dv = v.co - BODY_C
            ln = dv.length
            if ln < 1e-6:
                continue
            phi = math.atan2(dv.x, -dv.y)
            th = math.asin(max(-1.0, min(1.0, dv.z / ln)))
            p = body_point(phi, th)
            over = max(over, ln - (p - BODY_C).length)
    check("18_no_nose_smooth_face", over < 0.0012, "max_bulge=%.5f" % over)
    skin_b = M["skin"].node_tree.nodes["Principled BSDF"]
    ramp = [n for n in M["skin"].node_tree.nodes if n.type == "VALTORGB"][0]
    c1 = ramp.color_ramp.elements[-1].color
    exp = srgb(SKIN_HEX)
    hx = hexrgb(SKIN_HEX)
    check("19_coral_red_skin",
          all(abs(c1[i] - exp[i]) < 1e-3 for i in range(3)) and hx[0] > 0.80 and hx[1] < 0.32
          and hx[2] < 0.32 and hexrgb(SKIN_LIGHT_HEX)[1] > 0.45,
          "main=%s light=%s hat=%s" % (SKIN_HEX, SKIN_LIGHT_HEX, HAT_RED_HEX))
    check("20_skin_material_spec",
          abs(skin_b.inputs["Subsurface Weight"].default_value - 0.22) < 1e-4 and
          abs(skin_b.inputs["Roughness"].default_value - 0.38) < 1e-4 and
          abs(skin_b.inputs["Coat Weight"].default_value - 0.14) < 1e-4,
          "sss=%.2f rough=%.2f coat=%.2f" % (
              skin_b.inputs["Subsurface Weight"].default_value,
              skin_b.inputs["Roughness"].default_value,
              skin_b.inputs["Coat Weight"].default_value))

    # ---- 4 手臂链连续性 (休息 + 上举) ----
    def chain(side):
        up = _world_verts(meshes["MYT_Arm%s_Upper" % side])
        lo = _world_verts(meshes["MYT_Arm%s_Lower" % side])
        ha = _world_verts(meshes["MYT_Hand_" + side])
        p_sh = np.array(_bone_world(rig, "Arm_%s_Upper" % side), np.float32)
        p_el = np.array(_bone_world(rig, "Arm_%s_Lower" % side), np.float32)
        p_wr = np.array(_bone_world(rig, "Hand_%s" % side), np.float32)

        def dmin(pts, p):
            return float(np.min(np.linalg.norm(pts - p, axis=1)))
        return (dmin(up, p_sh), dmin(up, p_el), dmin(lo, p_el), dmin(lo, p_wr), dmin(ha, p_wr))

    def chain_ok(g):
        return (g[0] <= 0.0190 and g[1] <= 0.0180 and g[2] <= 0.0180
                and g[3] <= 0.0150 and g[4] <= 0.0150)

    g_rest = {s: chain(s) for s in ("L", "R")}
    check("21_arm_chain_rest", all(chain_ok(g) for g in g_rest.values()),
          "L=%s" % (" ".join("%.4f" % x for x in g_rest["L"])))

    reach = pose_maiyatang_reach_check(rig, meshes)
    check("22_reach_z", reach >= 0.305, "reach_z=%.4f" % reach)
    g_up = {s: chain(s) for s in ("L", "R")}
    check("23_arm_chain_raised", all(chain_ok(g) for g in g_up.values()),
          "L=%s" % (" ".join("%.4f" % x for x in g_up["L"])))
    d_fin, d_head, d_tip = 1e9, 1e9, 1e9
    for side in ("L", "R"):
        hand = _world_verts(meshes["MYT_Hand_" + side])
        lower = _world_verts(meshes["MYT_Arm%s_Lower" % side])
        d_fin = min(d_fin, _mesh_min_dist(hand, _world_verts(meshes["MYT_HairCurl_" + side])),
                    _mesh_min_dist(lower, _world_verts(meshes["MYT_HairCurl_" + side])))
        # 手臂根部本来就埋在圆身体里 (肩关节在体内), 只审计手掌 / 指尖部分不得插进脸面
        wr = np.array(_bone_world(rig, "Hand_" + side), np.float32)
        far = hand[np.linalg.norm(hand - wr, axis=1) > 0.016]
        d_head = min(d_head, _mesh_min_dist(hand, _world_verts(meshes["MYT_Head"])))
        if len(far):
            d_tip = min(d_tip, _mesh_min_dist(far, _world_verts(meshes["MYT_Head"])))
    check("24_raised_arm_clear", d_fin > 0.0015 and d_tip > 0.0030 and d_head > 0.0,
          "fin=%.4f palm_body=%.4f wrist_body=%.4f" % (d_fin, d_tip, d_head))
    fz = min(float(_world_verts(meshes["MYT_Foot_L"])[:, 2].min()),
             float(_world_verts(meshes["MYT_Foot_R"])[:, 2].min()))
    check("25_tiptoe_foot_on_ground", abs(fz) < 0.0015, "foot_min_z=%.5f" % fz)
    _reset_pose(rig)
    bpy.context.view_layer.update()

    # ---- 5 表情系统 ----
    ok = True
    for mode in range(5):
        set_red_octopus_expression(assets, 10 + mode, expr_mode=mode, eye_blink=0.0,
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
    check("26_expr_modes_0_4", ok)
    set_red_octopus_expression(assets, 1, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    scene.frame_set(1)
    bpy.context.view_layer.update()

    # ---- 6 圣诞帽滑落遮眼 ----
    try:
        pose_maiyatang_hat_slide(rig)
        hat = _world_verts(meshes["MYT_SantaHat"])
        fur = _world_verts(meshes["MYT_SantaHat_Fur"])
        hb = _bone_world(rig, "SantaHat")
        body_p = _world_verts(meshes["MYT_Head"])
        d_hat = _mesh_min_dist(np.concatenate([hat, fur]), body_p)
        check("27_santa_hat_slide", hb.y < -0.045 and float(fur[:, 1].min()) < -0.070
              and d_hat > 0.0005,
              "brim_y=%.4f hat_min_y=%.4f clear_body=%.4f" % (hb.y, float(fur[:, 1].min()), d_hat))
    except Exception as exc:  # pragma: no cover
        check("27_santa_hat_slide", False, repr(exc))
    _reset_pose(rig)
    bpy.context.view_layer.update()

    # ---- 7 契约 ----
    check("28_rig_origin", rig.location.length < 1e-6 and rig.rotation_euler.z == 0.0)
    head_me = meshes["MYT_Head"].data
    uv = head_me.uv_layers["FaceUV"].data
    front_i = min(range(len(head_me.vertices)), key=lambda i: head_me.vertices[i].co.y)
    fuv = None
    for poly in head_me.polygons:
        for li in poly.loop_indices:
            if head_me.loops[li].vertex_index == front_i:
                fuv = uv[li].uv
    check("29_faces_minus_Y", fuv is not None and 0.35 < fuv[0] < 0.65 and 0.2 < fuv[1] < 0.8,
          "front_uv=%s" % (str(tuple(fuv)) if fuv else "None"))
    check("30_collection_name", assets["collection"].name == COLL_NAME)
    check("31_spec_contract", assets["spec"] == SPEC and len(meshes) >= 14,
          "%d meshes / %d materials" % (len(meshes), len(M)))
    clip_b = M["clip"].node_tree.nodes["Principled BSDF"]
    check("32_clip_glow_linked",
          clip_b.inputs["Emission Strength"].is_linked and
          nodes["clip_glow"].id_data == M["clip"].node_tree)
    # 戴帽状态: 帽檐与耳鳍 / 头顶不穿模
    d_fur_fin = min(_mesh_min_dist(_world_verts(meshes["MYT_SantaHat_Fur"]),
                                   _world_verts(meshes["MYT_HairCurl_" + s]))
                    for s in ("L", "R"))
    check("33_hat_clear_fins", d_fur_fin > 0.001, "clear=%.4f" % d_fur_fin)
    star = rest["MYT_HatStar"]
    star_ob = meshes["MYT_HatStar"]
    check("34_hat_star_front_visible",
          float(star[:, 1].min()) < -0.045 and float(star[:, 0].mean()) > 0.010
          and len(star_ob.data.polygons) > 60,
          "star y_min=%.4f x_mean=%.4f faces=%d" % (
              float(star[:, 1].min()), float(star[:, 0].mean()), len(star_ob.data.polygons)))
    return results


def _smoke_test(assets, scene):
    """只读兼容性冒烟: 把本模块伪装成 mod_maiyatang 注入, 让 acting_act1/act2 直接驱动本角色."""
    rig = assets["rig"]
    meshes = assets["meshes"]
    results = []

    def check(name, ok, info=""):
        results.append((name, bool(ok), str(info)))
        print("[%s] %-42s %s" % ("PASS" if ok else "FAIL", name, info))

    sys.modules["mod_maiyatang"] = sys.modules[__name__]
    import acting_act1 as A1   # noqa: E402
    import acting_act2 as A2   # noqa: E402

    def min_z():
        return min(float(_world_verts(o)[:, 2].min()) for o in meshes.values())

    def reset():
        _reset_pose(rig)
        rig.location = (0.0, 0.0, 0.0)
        rig.rotation_euler = (0.0, 0.0, 0.0)
        bpy.context.view_layer.update()

    try:
        reset()
        check("S1_import_acting", A1.MM is sys.modules[__name__] and A2.MM is sys.modules[__name__],
              "acting_act1/act2 绑定到 mod_red_octopus")
        check("S2_rest_pose", min_z() >= -0.002, "min_z=%.5f" % min_z())

        # 举起双手 (act1 _Plan + 数值 IK)
        plan = A1._Plan(rig, meshes)
        plan.pose(1, (0.0, 0.0), 0.0,
                  {"Arm_L_Upper": {"rot": (0.0, 0.0, 2.2)},
                   "Arm_R_Upper": {"rot": (0.0, 0.0, -2.2)}}, z=0.0)
        check("S3_raise_both_arms", min_z() >= -0.002, "min_z=%.5f" % min_z())
        reset()

        # 坐屁股墩 (手臂同时前抬, 与 act1 实际用法一致)
        sit = A1._merge(A1.sit_pose(),
                        {"Arm_L_Upper": {"rot": (0.95, 0.0, 0.45)},
                         "Arm_R_Upper": {"rot": (0.95, 0.0, -0.45)},
                         "Arm_L_Lower": {"rot": (0.55, 0.0, 0.0)},
                         "Arm_R_Lower": {"rot": (0.55, 0.0, 0.0)}})
        plan.pose(2, (0.0, 0.0), 0.0, sit, z=0.0)
        check("S4_sit_pose", min_z() >= -0.002, "min_z=%.5f" % min_z())
        reset()

        # 前倾 / 下蹲
        plan.pose(3, (0.0, 0.0), 0.0, A1._merge(A1.lean(0.30, 0.20), A1.crouch(0.020)), z=0.0)
        check("S5_lean_crouch", min_z() >= -0.002, "min_z=%.5f" % min_z())
        reset()

        # 帽子滑落
        loc, rot = A2._hat_slide_values(rig)
        check("S6_hat_slide_values", len(loc) == 3 and len(rot) == 3,
              "loc=%s" % (" ".join("%.4f" % v for v in loc)))
        reset()

        # 踮脚放星 (act2 PoseLib)
        PL = A2._PoseLib(rig, meshes)
        pose = PL.stand(tiptoe=38.0, lift=0.055, sp=1.7, st=2.0, shrug_up=0.014, shrug_out=0.008)
        pose = A2._aim_arms(rig, pose, (0.0, 0.0, 0.0), 0.0,
                            {"L": ((0.02, -0.02, 0.335), 1.30),
                             "R": ((-0.02, -0.02, 0.335), 1.30)})
        A2._apply(rig, pose, (0.0, 0.0, 0.0), 0.0)
        tip = A2._hand_tip(rig, "L")
        check("S7_tiptoe_star_reach", min_z() >= -0.002 and tip.z > 0.28,
              "min_z=%.5f tip_z=%.4f" % (min_z(), tip.z))
        reset()

        # 走路小碎步 (腿摆动 + 贴地)
        plan2 = A1._Plan(rig, meshes)
        A1._walk(plan2, 1, 9, [(0.0, 0.0, 0.0, 0.0), (1.0, 0.15, 0.0, 0.0)],
                 arms={"L": (0.0826, 0.0, 0.0441), "R": (-0.0826, 0.0, 0.0441)})
        plan2.items.sort(key=lambda it: it[0])
        frame, loc, rot, rec = plan2.items[0]
        rig.location = loc
        rig.rotation_euler = rot
        for nm, spec in rec.items():
            b = rig.pose.bones[nm]
            b.location = spec["loc"]
            b.rotation_euler = spec["rot"]
            b.scale = spec["scale"]
        bpy.context.view_layer.update()
        z = min(float(_world_verts(meshes["MYT_Foot_L"])[:, 2].min()),
                float(_world_verts(meshes["MYT_Foot_R"])[:, 2].min())) - rig.location.z
        check("S8_walk_grounded", z >= -0.002, "foot_min_z=%.5f" % z)
        reset()
    except Exception as exc:
        import traceback
        traceback.print_exc()
        check("S9_smoke_exception", False, repr(exc))
    reset()
    return results


# ---------------------------------------------------------------------------
# 纯 CPU 验收渲染
# ---------------------------------------------------------------------------
def _render_setup(scene):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 20
    scene.cycles.use_denoising = True
    scene.cycles.use_adaptive_sampling = True
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "NONE"
    except Exception:
        pass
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
    e[0].color = (*srgb("#e9a878"), 1.0)
    e[1].position = 1.0
    e[1].color = (*srgb("#f8d2ae"), 1.0)
    L.new(tc.outputs["Window"], sep.inputs[0])
    L.new(sep.outputs["Y"], ramp.inputs["Fac"])
    L.new(ramp.outputs["Color"], bg_cam.inputs["Color"])
    bg_cam.inputs["Strength"].default_value = 0.92
    bg_env.inputs["Color"].default_value = (*srgb("#fff1e0"), 1.0)
    bg_env.inputs["Strength"].default_value = 0.26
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

    light("MYT_Key", (-0.55, -0.80, 0.80), (0, 0, 0.18), 17.0, 0.60, (1.0, 0.95, 0.88))
    light("MYT_Fill", (0.80, -0.65, 0.34), (0, 0, 0.17), 5.0, 0.85, (0.96, 0.97, 1.0))
    light("MYT_BackKey", (-0.45, 0.85, 0.75), (0, 0, 0.18), 15.0, 0.55, (1.0, 0.94, 0.86))
    light("MYT_Rim", (0.55, 0.80, 0.55), (0, 0, 0.18), 8.0, 0.45, (1.0, 0.92, 0.84))

    me = bpy.data.meshes.new("MYT_Floor")
    r = 1.6
    me.from_pydata([(-r, -r, 0), (r, -r, 0), (r, r, 0), (-r, r, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(_mat("MYT_FloorMat", srgb("#e8b48c"), rough=0.70))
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
    rig.location = (0.0, 0.0, 0.0)
    set_red_octopus_expression(assets, 1, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    scene.frame_set(1)
    bpy.context.view_layer.update()

    turn = [("front", (0.0, -0.86, 0.200), (0.0, 0.0, 0.175), 85.0),
            ("tq45", (0.60, -0.62, 0.210), (0.0, 0.0, 0.172), 85.0),
            ("back", (0.24, 0.80, 0.290), (0.0, 0.0, 0.175), 85.0)]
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
    out1 = _stitch(paths, os.path.join(out_dir, "red_octopus_turnaround.png"))

    cam = _add_camera(studio, "MYT_Cam_Expr", (0.0, -0.52, 0.200), (0.0, 0.0, 0.196), 85.0)
    scene.camera = cam
    scene.render.resolution_x = 200
    scene.render.resolution_y = 240
    paths = []
    for mode in range(5):
        set_red_octopus_expression(assets, 1 + mode, expr_mode=mode, eye_blink=0.0,
                                   clip_glow=2.5 if mode == 3 else (1.2 if mode == 4 else 0.2))
        scene.frame_set(1 + mode)
        p = os.path.join(tmp_dir, "expr_%d.png" % mode)
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        paths.append(p)
    out2 = _stitch(paths, os.path.join(out_dir, "red_octopus_expr_sheet.png"))

    for ob in list(studio.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.collections.remove(studio)
    scene.frame_set(1)
    set_red_octopus_expression(assets, 1, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    return out1, out2


# ---------------------------------------------------------------------------
# Drop-in 兼容别名
# ---------------------------------------------------------------------------
build_maiyatang = build_red_octopus
set_maiyatang_expression = set_red_octopus_expression


if __name__ == "__main__":
    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    assets = build_red_octopus(scene)
    results = _self_test(assets, scene)
    results += _smoke_test(assets, scene)
    n_fail = sum(1 for (_, ok, _) in results if not ok)
    print("=== SELF TEST: %d checks, %d failed ===" % (len(results), n_fail))
    out_dir = os.path.join(film_spec.PROJECT_ROOT, "output")
    if "--no-render" not in sys.argv:
        out1, out2 = _render_views(assets, scene, out_dir)
        print("RENDERED:", out1, out2)
    if n_fail:
        sys.exit(1)
