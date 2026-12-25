# ============================================================================
#  mod_step_duo.py — STEP-DUO-01 / Step Blob + DeepSeek 小蓝鲸
#  Blender 4.3+ / Cycles CPU / AgX / 米制 / 正面 -Y / Z 向上
#
#  纯 FK 局部旋转轴约定（所有姿势均写 pose_bone.rotation_euler，单位弧度）：
#  StepBlob_Rig 的 Root / Body / Head / Arm_L/R / Hand_L/R / Foot_L/R /
#  Tear_L / Sparkle_L/R 均为竖直骨骼：局部 +Y=世界 +Z，局部 +X=世界 +X，
#  局部 +Z=世界 -Y。因此：
#    * rotation_euler.x < 0  : 竖直下垂的肢体向前(-Y)摆动；>0 向后(+Y)。
#    * rotation_euler.z > 0  : 肢体向自身左侧(+X)外摆；<0 向自身右侧(-X)。
#    * rotation_euler.y      : 沿世界 Z 轴的扭转（正=逆时针，从上往下看）。
#    * Head 的 x<0 低头、x>0 抬头；Head 的 z 是左右歪头。
#    * Arm_L 在 +X（画面右），Arm_R 在 -X（画面左）；外展用 L 的 z>0 / R 的 z<0。
#    * Foot 的 x<0 脚尖向上/抬跟，x>0 脚尖下压。
#  DSWhale_Rig 的 Root / Body / Fin_L/R / HatBase / HatTip 同样使用上述竖直轴。
#  TailBase / TailFluke 的局部 +Y=世界 +Y（指向尾鳍），局部 +X=世界 +X，
#  局部 +Z=世界 +Z：rotation_euler.z 正是左右摇尾，x 是上下摆尾，y 是滚转。
#  Fin_L 的 z>0 / Fin_R 的 z<0 为外展；HatBase 的 x/y 是歪帽，HatTip 可独立轻弹。
#
#  表情、眨眼、腮红、鲸鱼 aura 全部是材质中的 Shader Value 节点；零 Python
#  Driver、零 STRETCH_TO。API 只给 Value 输出与 FK 欧拉角打关键帧。
# ============================================================================

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from typing import Callable, Dict, Iterable, List, Sequence, Tuple

import bpy
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import tessellate_polygon
from mathutils.kdtree import KDTree

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import film_spec as SPEC  # noqa: E402


# ---------------------------------------------------------------------------
#  基础数学 / 颜色
# ---------------------------------------------------------------------------

def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _smoothstep(e0: float, e1: float, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _hex_rgb(value: str) -> Tuple[float, float, float]:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float32)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _linear_rgba(value: str, alpha: float = 1.0):
    return tuple(float(v) for v in _srgb_to_linear(_hex_rgb(value))) + (float(alpha),)


# ---------------------------------------------------------------------------
#  Collection / Mesh / Armature 工具
# ---------------------------------------------------------------------------

def _collection(name: str):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return col


def _move_to_collection(obj, col):
    for owner in list(obj.users_collection):
        owner.objects.unlink(obj)
    col.objects.link(obj)


def _recalc_normals(obj):
    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def _mesh_object(name: str, verts, faces, col, material=None, smooth=True):
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    if material is not None:
        mesh.materials.append(material)
    if smooth:
        for poly in mesh.polygons:
            poly.use_smooth = True
    _recalc_normals(obj)
    return obj


def _ellipsoid(name, center, scale, col, material, segments=48, rings=24):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=segments, ring_count=rings, radius=1.0,
        location=(0.0, 0.0, 0.0),
    )
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.location = center
    _move_to_collection(obj, col)
    if material is not None:
        obj.data.materials.append(material)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def _add_armature_bind(obj, rig, weights: Callable):
    """weights(vertex_co) -> {bone_name: weight}，自动归一化。"""
    groups: Dict[str, List[Tuple[int, float]]] = {}
    for v in obj.data.vertices:
        for bone_name, weight in weights(v.co).items():
            if weight > 1.0e-8:
                groups.setdefault(bone_name, []).append((v.index, float(weight)))
    for bone_name, items in groups.items():
        vg = obj.vertex_groups.get(bone_name) or obj.vertex_groups.new(name=bone_name)
        for index, weight in items:
            vg.add([index], weight, "REPLACE")
    mod = obj.modifiers.new("PureFK_Armature", "ARMATURE")
    mod.object = rig
    mod.use_vertex_groups = True
    mod.use_deform_preserve_volume = True
    obj.parent = rig
    return obj


def _single_bone(bone_name: str):
    return lambda co: {bone_name: 1.0}


def _make_armature(name: str, bone_specs: Sequence[dict], col):
    data = bpy.data.armatures.new(name + "_Armature")
    rig = bpy.data.objects.new(name, data)
    col.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    created = {}
    for spec in bone_specs:
        bone = data.edit_bones.new(spec["name"])
        bone.head = spec["head"]
        bone.tail = spec["tail"]
        bone.use_deform = True
        created[spec["name"]] = bone
    for spec in bone_specs:
        if spec.get("parent"):
            created[spec["name"]].parent = created[spec["parent"]]
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.select_set(False)
    data.display_type = "OCTAHEDRAL"
    rig.show_in_front = True
    for pb in rig.pose.bones:
        pb.rotation_mode = "XYZ"
    return rig


# ---------------------------------------------------------------------------
#  Step Blob 曲面
# ---------------------------------------------------------------------------

def _blob_raw_profile(z: float):
    h = SPEC.STEP_BLOB["height"]
    t = _clamp(z / h)
    s = max(0.0, math.sin(math.pi * t))
    rx = (SPEC.STEP_BLOB["width"] * 0.5) * (s ** 0.42) * (1.10 - 0.30 * t)
    ry = (SPEC.STEP_BLOB["depth"] * 0.5) * (s ** 0.50) * (1.10 - 0.26 * t)
    return rx, ry


def _blob_norm_factors():
    zs = np.linspace(0.0, SPEC.STEP_BLOB["height"], 4001)
    vals = np.array([_blob_raw_profile(float(z)) for z in zs])
    return SPEC.STEP_BLOB["width"] * 0.5 / float(vals[:, 0].max()), SPEC.STEP_BLOB["depth"] * 0.5 / float(vals[:, 1].max())


_BLOB_NX, _BLOB_NY = _blob_norm_factors()


def _blob_profile(z: float):
    rx, ry = _blob_raw_profile(z)
    return rx * _BLOB_NX, ry * _BLOB_NY


def _blob_front_y(x: float, z: float) -> float:
    rx, ry = _blob_profile(z)
    q = 1.0 - (x / max(rx, 1.0e-9)) ** 2
    return -ry * math.sqrt(max(0.0, q))


def _blob_front_frame(x: float, z: float):
    """返回前腹表面点与朝 -Y 的法线。"""
    e = 2.0e-5
    y = _blob_front_y(x, z)
    yx = (_blob_front_y(x + e, z) - _blob_front_y(x - e, z)) / (2.0 * e)
    yz = (_blob_front_y(x, z + e) - _blob_front_y(x, z - e)) / (2.0 * e)
    n = Vector((yx, -1.0, yz))
    n.normalize()
    return Vector((x, y, z)), n


def _blob_body_mesh(col, material):
    z0, z1 = 0.006, SPEC.STEP_BLOB["height"]
    rings, segs = 72, 96
    verts = [(0.0, 0.0, z0)]
    for i in range(1, rings):
        z = z0 + (z1 - z0) * i / rings
        rx, ry = _blob_profile(z)
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            verts.append((rx * math.cos(a), ry * math.sin(a), z))
    top = len(verts)
    verts.append((0.0, 0.0, z1))
    faces = []
    for j in range(segs):
        faces.append((0, 1 + (j + 1) % segs, 1 + j))
    for i in range(rings - 2):
        a0 = 1 + i * segs
        a1 = a0 + segs
        for j in range(segs):
            k = (j + 1) % segs
            faces.append((a0 + j, a0 + k, a1 + k, a1 + j))
    last = 1 + (rings - 2) * segs
    for j in range(segs):
        faces.append((last + j, last + (j + 1) % segs, top))
    return _mesh_object("Step_Body", verts, faces, col, material)


def _capsule_z(name, side, col, material):
    """单段圆润手臂；肩端深入躯干，腕端埋入手球，整条手臂围绕肩关节运动。"""
    rings, segs = 30, 48
    # 腕端比手球中心低 4mm，肩端比肩关节高 12mm；两端均完全包覆在
    # Step_Hand / Step_Body 内，避免 Body 压扁或手臂旋转时出现缝隙。
    z0, z1 = 0.032, 0.142
    verts = []
    for i in range(rings):
        t = i / (rings - 1)
        z = z0 + (z1 - z0) * t
        # 腕端 x=0.100 对准手球中心；肩端 x=0.086 深入 z=0.142 处躯干侧壁。
        cx = side * (0.100 - 0.014 * t)
        cy = -0.010 + 0.007 * t
        r = 0.0195 * (math.sin(math.pi * t) ** 0.22) + 0.002
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            verts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))
    faces = []
    for i in range(rings - 1):
        for j in range(segs):
            k = (j + 1) % segs
            a = i * segs + j
            b = i * segs + k
            faces.append((a, b, b + segs, a + segs))
    # 端盖埋在手部 / 躯干内。
    faces.append(tuple(range(segs - 1, -1, -1)))
    faces.append(tuple((rings - 1) * segs + j for j in range(segs)))
    return _mesh_object(name, verts, faces, col, material)


def _rounded_rect_perimeter(hx: float, hz: float, radius: float, corner_steps: int = 10):
    pts = []
    corners = [
        (hx - radius, hz - radius, 0.0),
        (-hx + radius, hz - radius, 90.0),
        (-hx + radius, -hz + radius, 180.0),
        (hx - radius, -hz + radius, 270.0),
    ]
    for cx, cz, a0 in corners:
        for k in range(corner_steps + 1):
            a = math.radians(a0 + 90.0 * k / corner_steps)
            pts.append((cx + radius * math.cos(a), cz + radius * math.sin(a)))
    return pts


def _curved_logo_tile(name, col, material, cx: float, cz: float, col_id: int, row_id: int):
    size, radius, depth = 0.0180, 0.0036, 0.00125
    perimeter = _rounded_rect_perimeter(size * 0.5, size * 0.5, radius)
    n = len(perimeter)
    verts, faces = [], []

    def add_ring(scale, offset):
        start = len(verts)
        for px, pz in perimeter:
            x, z = cx + px * scale, cz + pz * scale
            p, normal = _blob_front_frame(x, z)
            verts.append(tuple(p + normal * offset))
        return start

    outer = add_ring(1.0, 0.00040)
    inner = add_ring(0.84, 0.00030)
    front_center = len(verts)
    p, normal = _blob_front_frame(cx, cz)
    verts.append(tuple(p + normal * 0.00028))
    back = add_ring(1.0, depth)
    back_center = len(verts)
    p, normal = _blob_front_frame(cx, cz)
    verts.append(tuple(p + normal * (depth + 0.00008)))
    for j in range(n):
        k = (j + 1) % n
        faces.append((outer + j, outer + k, inner + k, inner + j))
        faces.append((inner + j, inner + k, front_center))
        faces.append((back + k, back + j, back_center))
        faces.append((outer + k, outer + j, back + j, back + k))
    obj = _mesh_object(name, verts, faces, col, material)
    obj["logo_col"] = col_id
    obj["logo_row"] = row_id
    obj["logo_center_x"] = cx
    obj["logo_center_z"] = cz
    return obj


def _decal_mesh(name, xmin, xmax, zmin, zmax, front_frame, col, material, nx=64, nz=56, width_scale=None):
    verts, faces, uvs = [], [], []
    for iz in range(nz + 1):
        v = iz / nz
        z = zmin + (zmax - zmin) * v
        for ix in range(nx + 1):
            u = ix / nx
            x = xmin + (xmax - xmin) * u
            if width_scale is not None:
                x *= float(width_scale(z))
            p, normal = front_frame(x, z)
            verts.append(tuple(p + normal * 0.00032))
            uvs.append((u, v))
    for iz in range(nz):
        for ix in range(nx):
            a = iz * (nx + 1) + ix
            b = a + 1
            faces.append((a, b, b + nx + 1, a + nx + 1))
    obj = _mesh_object(name, verts, faces, col, material)
    layer = obj.data.uv_layers.new(name="FaceUV")
    for poly in obj.data.polygons:
        for li in poly.loop_indices:
            layer.data[li].uv = uvs[obj.data.loops[li].vertex_index]
    obj.visible_shadow = False
    return obj


def _extruded_polygon(name, outline, z_center, thickness, col, material, bevel=0.0):
    vecs = [Vector((x, y, 0.0)) for x, y in outline]
    tris = tessellate_polygon([vecs])
    n = len(outline)
    verts = [(x, y, z_center - thickness * 0.5) for x, y in outline]
    verts += [(x, y, z_center + thickness * 0.5) for x, y in outline]
    faces = [tuple(t) for t in tris]
    faces += [tuple(n + i for i in reversed(t)) for t in tris]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    obj = _mesh_object(name, verts, faces, col, material, smooth=False)
    if bevel > 0:
        mod = obj.modifiers.new("SoftEdge", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        mod.limit_method = "ANGLE"
    return obj


def _star_outline(outer: float, inner: float, points: int = 4, steps: int = 12):
    """经典四角星：每两条直边用内凹二次贝塞尔弧线连接。"""
    out = []
    control_scale = _clamp(inner / max(outer, 1e-9))
    for i in range(points):
        a0 = math.pi * 0.5 + i * 2.0 * math.pi / points
        a1 = math.pi * 0.5 + (i + 1) * 2.0 * math.pi / points
        ax, ay = outer * math.cos(a0), outer * math.sin(a0)
        bx, by = outer * math.cos(a1), outer * math.sin(a1)
        cx, cy = (ax + bx) * 0.5 * control_scale, (ay + by) * 0.5 * control_scale
        for k in range(steps):
            t = k / steps
            u = 1.0 - t
            out.append((u * u * ax + 2.0 * u * t * cx + t * t * bx,
                        u * u * ay + 2.0 * u * t * cy + t * t * by))
    return out


def _teardrop_mesh(name, col, material):
    # 顶部尖、底部圆；局部原点在眼角挂点。
    profile = [
        (0.0022, 0.0150), (0.0048, 0.0105), (0.0062, 0.0055),
        (0.0065, 0.0000), (0.0057, -0.0050), (0.0040, -0.0090),
        (0.0018, -0.0115),
    ]
    rings, segs = len(profile), 40
    verts = [(0.0, 0.0, 0.0180)]
    for r, z in profile:
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            verts.append((r * math.cos(a), r * math.sin(a), z))
    bottom = len(verts)
    verts.append((0.0, 0.0, -0.0120))
    faces = []
    for j in range(segs):
        faces.append((0, 1 + (j + 1) % segs, 1 + j))
    for i in range(rings - 1):
        for j in range(segs):
            k = (j + 1) % segs
            a = 1 + i * segs + j
            b = 1 + i * segs + k
            faces.append((a, b, b + segs, a + segs))
    last = 1 + (rings - 1) * segs
    for j in range(segs):
        faces.append((last + j, last + (j + 1) % segs, bottom))
    return _mesh_object(name, verts, faces, col, material)


# ---------------------------------------------------------------------------
#  DeepSeek 大肥鱼曲面（1.65× 宽厚坐骑；团子几何与材质保持原样）
# ---------------------------------------------------------------------------

_DS_BODY_Y0, _DS_BODY_Y1 = -0.105, 0.100
_DS_BODY_WIDTH = 0.216
_DS_BODY_HEIGHT = 0.168
_DS_TOTAL_LENGTH = 0.3133
_DS_TOTAL_HEIGHT = 0.264
_DS_CUSHION_Y_RANGE = (-0.010, 0.064)
_DS_RIDER_OFFSET = (0.0, 0.048, 0.170)
_DS_TAIL_JOIN_Y = _DS_BODY_Y1
_DS_TAIL_TIP_Y = 0.162
_DS_FLUKE_SPAN = 0.140
_DS_BODY_RINGS = 96
_DS_BODY_SEGS = 96

# 一条从圆额头、软背垫一直延伸到尾柄末端的 C1 连续中心轴。
# 躯干与尾柄调用同一条剖面曲线，避免旧版“高背顶插圆柱”的错位接缝。
_WHALE_PROFILE_STATIONS = (
    (-0.105, 0.000, 0.000, 0.078),
    (-0.101, 0.026, 0.028, 0.079),
    (-0.092, 0.058, 0.054, 0.081),
    (-0.075, 0.086, 0.072, 0.083),
    (-0.050, 0.103, 0.083, 0.084),
    (-0.020, 0.110, 0.087, 0.084),
    ( 0.010, 0.111, 0.088, 0.084),
    ( 0.035, 0.107, 0.086, 0.083),
    ( 0.055, 0.098, 0.082, 0.0835),
    ( 0.072, 0.083, 0.072, 0.0785),
    ( 0.086, 0.063, 0.047, 0.071),
    ( 0.100, 0.044, 0.033, 0.069),
    ( 0.112, 0.034, 0.027, 0.074),
    ( 0.128, 0.026, 0.021, 0.081),
    ( 0.145, 0.020, 0.016, 0.087),
    ( 0.162, 0.017, 0.013, 0.092),
)
_WHALE_XS = np.asarray([s[0] for s in _WHALE_PROFILE_STATIONS], dtype=np.float64)
_WHALE_VALUES = np.asarray([s[1:] for s in _WHALE_PROFILE_STATIONS], dtype=np.float64)


def _pchip_slopes(xs, values):
    """保形三次 Hermite 斜率：平滑但不产生剖面过冲。"""
    h = np.diff(xs)
    d = np.diff(values) / h
    m = np.zeros_like(values)
    if len(values) == 2:
        m[:] = d[0]
        return m
    for i in range(1, len(values) - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    m0 = ((2.0 * h[0] + h[1]) * d[0] - h[0] * d[1]) / (h[0] + h[1])
    if np.sign(m0) != np.sign(d[0]):
        m0 = 0.0
    elif np.sign(d[0]) != np.sign(d[1]) and abs(m0) > 3.0 * abs(d[0]):
        m0 = 3.0 * d[0]
    mn = ((2.0 * h[-1] + h[-2]) * d[-1] - h[-1] * d[-2]) / (h[-1] + h[-2])
    if np.sign(mn) != np.sign(d[-1]):
        mn = 0.0
    elif np.sign(d[-1]) != np.sign(d[-2]) and abs(mn) > 3.0 * abs(d[-1]):
        mn = 3.0 * d[-1]
    m[0], m[-1] = m0, mn
    return m


_WHALE_SLOPES = np.column_stack([_pchip_slopes(_WHALE_XS, _WHALE_VALUES[:, i]) for i in range(3)])


def _sample_whale_profile(y: float):
    y = float(_clamp(y, _WHALE_XS[0], _WHALE_XS[-1]))
    i = int(np.searchsorted(_WHALE_XS, y, side="right") - 1)
    i = max(0, min(i, len(_WHALE_XS) - 2))
    h = _WHALE_XS[i + 1] - _WHALE_XS[i]
    t = (y - _WHALE_XS[i]) / h
    t2, t3 = t * t, t * t * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * _WHALE_VALUES[i] + h10 * h * _WHALE_SLOPES[i] + h01 * _WHALE_VALUES[i + 1] + h11 * h * _WHALE_SLOPES[i + 1]


def _whale_raw_profile(y: float):
    """胖白鲸流线母剖面：圆额头、宽软背、低腰尾柄与微上翘末梢。"""
    return tuple(float(v) for v in _sample_whale_profile(y))


def _whale_norm_factors():
    # 用实际躯干环采样归一化，保证离散网格的宽度、背顶与肚皮零点
    # 与元数据严格一致，而不是仅连续函数意义上相等。
    ys = _DS_BODY_Y0 + (_DS_BODY_Y1 - _DS_BODY_Y0) * np.arange(1, _DS_BODY_RINGS) / (_DS_BODY_RINGS - 1)
    vals = np.array([_whale_raw_profile(float(y)) for y in ys])
    sx = _DS_BODY_WIDTH / float(vals[:, 0].max() * 2.0)
    zmin = float((vals[:, 2] - vals[:, 1]).min())
    zmax = float((vals[:, 2] + vals[:, 1]).max())
    sz = _DS_BODY_HEIGHT / (zmax - zmin)
    return sx, sz, zmin


_WHALE_SX, _WHALE_SZ, _WHALE_ZMIN = _whale_norm_factors()


def _whale_profile(y: float):
    rx, rz, cz = _whale_raw_profile(y)
    return rx * _WHALE_SX, rz * _WHALE_SZ, cz * _WHALE_SZ - _WHALE_ZMIN * _WHALE_SZ


def _whale_tail_outer_profile(y: float):
    """尾柄外轮廓直接复用躯干母剖面，连接处函数值与导数均连续。"""
    return _whale_profile(y)


def _whale_front_y(x: float, z: float):
    """身体前侧(-Y)根，二分求解，与 _whale_body_mesh 截面指数严格一致。"""
    ys = np.linspace(_DS_BODY_Y0, 0.015, 160)
    prev_y = float(ys[0])
    prev_f = float("inf")
    for yy in ys[1:]:
        y = float(yy)
        rx, rz, cz = _whale_profile(y)
        q = max(0.0, 1.0 - (x / max(rx, 1e-9)) ** 2)
        f = abs(z - cz) / max(rz, 1e-9) - q ** 0.44
        if f <= 0.0 and prev_f > 0.0:
            lo, hi = prev_y, y
            for _ in range(40):
                mid = 0.5 * (lo + hi)
                rx, rz, cz = _whale_profile(mid)
                q = max(0.0, 1.0 - (x / max(rx, 1e-9)) ** 2)
                fm = abs(z - cz) / max(rz, 1e-9) - q ** 0.44
                if fm > 0.0:
                    lo = mid
                else:
                    hi = mid
            return 0.5 * (lo + hi)
        prev_y, prev_f = y, f
    # 边界退让，保证 decal 不产生 NaN。
    return _DS_BODY_Y0


def _whale_front_frame(x: float, z: float):
    e = 2.0e-5
    y = _whale_front_y(x, z)
    yx = (_whale_front_y(x + e, z) - _whale_front_y(x - e, z)) / (2.0 * e)
    yz = (_whale_front_y(x, z + e) - _whale_front_y(x, z - e)) / (2.0 * e)
    n = Vector((yx, -1.0, yz))
    if n.length < 1e-8:
        n = Vector((0.0, -1.0, 0.0))
    n.normalize()
    return Vector((x, y, z)), n


def _whale_body_mesh(col, material):
    """前端封闭圆额、后端留出与尾柄共用的开放剖面。"""
    y0, y1 = _DS_BODY_Y0, _DS_BODY_Y1
    rings, segs = _DS_BODY_RINGS, _DS_BODY_SEGS
    pole_front_z = _whale_profile(y0)[2]
    verts = [(0.0, y0, pole_front_z)]
    for i in range(1, rings):
        y = y0 + (y1 - y0) * i / (rings - 1)
        rx, rz, cz = _whale_profile(y)
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            sn = math.sin(a)
            ca = math.cos(a)
            vertical = math.copysign(abs(sn) ** 0.88, sn)
            verts.append((rx * ca, y, cz + rz * vertical))
    faces = []
    for j in range(segs):
        faces.append((0, 1 + j, 1 + (j + 1) % segs))
    for i in range(rings - 2):
        a0 = 1 + i * segs
        a1 = a0 + segs
        for j in range(segs):
            k = (j + 1) % segs
            faces.append((a0 + j, a1 + j, a1 + k, a0 + k))
    # 不封后盖：DS_TailStem 在 y=0.100 处使用完全相同的剖面继续延伸。
    return _mesh_object("DS_Body", verts, faces, col, material)


def _whale_tail_stem(col, material):
    """低位 S 形尾柄；根环埋入躯干，在 join 环与身体外轮廓精确相接。"""
    segs = 48
    ys = list(np.linspace(0.072, _DS_TAIL_JOIN_Y, 18))
    ys += list(np.linspace(_DS_TAIL_JOIN_Y, _DS_TAIL_TIP_Y, 35)[1:])
    verts, faces = [], []
    for y in ys:
        rx, rz, cz = _whale_tail_outer_profile(float(y))
        if y < _DS_TAIL_JOIN_Y:
            hidden = 1.0 - float(_smoothstep(0.092, _DS_TAIL_JOIN_Y, y))
            rx -= 0.00080 * hidden
            rz -= 0.00065 * hidden
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            sn = math.sin(a)
            verts.append((rx * math.cos(a), float(y), cz + rz * math.copysign(abs(sn) ** 0.88, sn)))
    for i in range(len(ys) - 1):
        for j in range(segs):
            k = (j + 1) % segs
            a = i * segs + j
            b = i * segs + k
            faces.append((a, b, b + segs, a + segs))
    faces.append(tuple(range(segs - 1, -1, -1)))
    faces.append(tuple((len(ys) - 1) * segs + j for j in range(segs)))
    return _mesh_object("DS_TailStem", verts, faces, col, material)


def _whale_fluke_mesh(col, material):
    """单片参数化放样新月尾鳍：后缘柔凹、翼尖后掠、中心龙骨渐薄。"""
    rings, segs = 65, 48
    half_span = _DS_FLUKE_SPAN * 0.5
    verts, faces = [], []
    for i in range(rings):
        s = -1.0 + 2.0 * i / (rings - 1)
        q = abs(s)
        leading = 0.158 + 0.028 * q ** 1.55
        trailing = 0.194 - 0.005 * q ** 1.5 + 0.016 * max(0.0, math.sin(math.pi * q)) ** 1.3
        trailing = max(trailing, leading + 0.0035)
        half_chord = 0.5 * (trailing - leading)
        center_y = 0.5 * (leading + trailing)
        half_thick = 0.0015 + 0.0055 * max(0.0, 1.0 - q ** 1.35) ** 0.72
        center_z = 0.092 + 0.0035 * q ** 1.7
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            verts.append((half_span * s, center_y + half_chord * math.cos(a), center_z + half_thick * math.sin(a)))
    for i in range(rings - 1):
        for j in range(segs):
            k = (j + 1) % segs
            a = i * segs + j
            b = i * segs + k
            faces.append((a, b, b + segs, a + segs))
    faces.append(tuple(range(segs - 1, -1, -1)))
    faces.append(tuple((rings - 1) * segs + j for j in range(segs)))
    fluke = _mesh_object("DS_TailFluke", verts, faces, col, material)
    fluke.data.name = "DS_TailFluke_Mesh"
    fluke["fluke_style"] = "single_parametric_crescent_loft"
    fluke["wingspan_m"] = _DS_FLUKE_SPAN
    fluke["center_keel_thickness_m"] = 0.014
    fluke["rounded_edge_thickness_m"] = 0.003
    return fluke


def _whale_fin_mesh(name, side, col, material):
    """单片放样水滴胸鳍：厚实圆根、饱满弦长与球形收尖，不再像细刺。"""
    rings, segs = 36, 48
    verts, faces = [], []
    for i in range(rings):
        t = i / (rings - 1)
        cx = side * (0.096 + 0.043 * t)
        cy = -0.032 + 0.040 * t * t
        cz = 0.044 - 0.006 * t + 0.0018 * math.sin(math.pi * t)
        tip_u = _clamp((t - 0.78) / 0.22)
        tip_round = math.sqrt(max(0.0004, 1.0 - tip_u * tip_u))
        half_chord = (0.0055 + 0.0185 * (1.0 - t) ** 0.58) * tip_round
        half_thick = (0.0028 + 0.0047 * (1.0 - t) ** 0.65) * tip_round
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            verts.append((cx, cy + half_chord * math.cos(a), cz + half_thick * math.sin(a)))
    for i in range(rings - 1):
        for j in range(segs):
            k = (j + 1) % segs
            a = i * segs + j
            b = i * segs + k
            faces.append((a, b, b + segs, a + segs))
    faces.append(tuple(range(segs - 1, -1, -1)))
    tip = len(verts)
    verts.append((side * 0.139, 0.008, 0.038))
    last = (rings - 1) * segs
    for j in range(segs):
        faces.append((last + j, tip, last + (j + 1) % segs))
    return _mesh_object(name, verts, faces, col, material)


def _hat_cone_mesh(col, material):
    """柔和弯垂的绒布帽身，带轻微织物起伏而非僵硬直锥。"""
    rings, segs = 32, 64
    verts, faces = [], []
    for i in range(rings):
        t = i / (rings - 1)
        z = 0.145 + 0.103 * t
        cx = 0.002 + 0.016 * t + 0.019 * t * t
        cy = -0.045 - 0.013 * t - 0.013 * t * t
        r = 0.037 * ((1.0 - t) ** 0.80) + 0.0022
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            fold = 1.0 + 0.018 * math.cos(3.0 * a + 0.4) * math.sin(math.pi * t)
            verts.append((cx + r * fold * math.cos(a), cy + r * fold * math.sin(a), z))
    tip = len(verts)
    verts.append((0.037, -0.071, 0.248))
    for j in range(segs):
        faces.append((j, (j + 1) % segs, tip))
    for i in range(rings - 1):
        for j in range(segs):
            k = (j + 1) % segs
            a = i * segs + j
            b = i * segs + k
            faces.append((a, b, b + segs, a + segs))
    return _mesh_object("DS_HatCone", verts, faces, col, material)


# ---------------------------------------------------------------------------
#  程序化表情贴图（numpy，1024²，全部 pack）
# ---------------------------------------------------------------------------

_TEX = 1024
_STEP_FACE_LIFT = 0.012
_PX, _PY = np.meshgrid(
    (np.arange(_TEX, dtype=np.float32) + 0.5) / _TEX,
    (np.arange(_TEX, dtype=np.float32) + 0.5) / _TEX,
)


def _canvas():
    return np.zeros((_TEX, _TEX, 4), dtype=np.float32)


def _ellipse_mask(cx, cy, rx, ry, soft=0.012):
    d = np.sqrt((( _PX - cx) / max(rx, 1e-6)) ** 2 + ((_PY - cy) / max(ry, 1e-6)) ** 2) - 1.0
    return 1.0 - _smoothstep(-soft, soft, d)


def _segment_mask(x1, y1, x2, y2, width, soft=0.10):
    vx, vy = x2 - x1, y2 - y1
    wx, wy = _PX - x1, _PY - y1
    t = np.clip((wx * vx + wy * vy) / max(vx * vx + vy * vy, 1e-8), 0.0, 1.0)
    dx, dy = wx - t * vx, wy - t * vy
    d = np.sqrt(dx * dx + dy * dy) / max(width, 1e-6)
    return 1.0 - _smoothstep(1.0 - soft, 1.0 + soft, d)


def _arc_mask(points, width, soft=0.10):
    mask = np.zeros((_TEX, _TEX), dtype=np.float32)
    for a, b in zip(points[:-1], points[1:]):
        mask = np.maximum(mask, _segment_mask(a[0], a[1], b[0], b[1], width, soft))
    return mask


def _polygon_mask(points):
    inside = np.zeros((_TEX, _TEX), dtype=bool)
    dist2 = np.full((_TEX, _TEX), np.inf, dtype=np.float32)
    for a, b in zip(points[:-1], points[1:]):
        x1, y1 = a
        x2, y2 = b
        # 射线奇偶规则。
        cond = ((y1 > _PY) != (y2 > _PY))
        xcross = (x2 - x1) * (_PY - y1) / (y2 - y1 + 1e-12) + x1
        inside ^= cond & (_PX < xcross)
        vx, vy = x2 - x1, y2 - y1
        t = np.clip(((_PX - x1) * vx + (_PY - y1) * vy) / max(vx * vx + vy * vy, 1e-8), 0.0, 1.0)
        dx, dy = _PX - (x1 + t * vx), _PY - (y1 + t * vy)
        dist2 = np.minimum(dist2, dx * dx + dy * dy)
    edge = 1.0 - _smoothstep(0.0015, 0.0040, np.sqrt(dist2))
    return np.maximum(inside.astype(np.float32), edge)


def _paint(canvas, mask, color, opacity=1.0):
    a = np.clip(mask.astype(np.float32) * opacity, 0.0, 1.0)[..., None]
    canvas[..., :3] = canvas[..., :3] * (1.0 - a) + np.asarray(color, dtype=np.float32) * a
    canvas[..., 3] = a[..., 0] + canvas[..., 3] * (1.0 - a[..., 0])


def _draw_open_eye(canvas, u, v, rx, ry, sparkle=False):
    dark = _linear_rgba("#111722")[:3]
    white = _linear_rgba("#FFFFFF")[:3]
    _paint(canvas, _ellipse_mask(u, v, rx, ry), dark)
    _paint(canvas, _ellipse_mask(u - rx * 0.30, v + ry * 0.34, rx * 0.27, ry * 0.24), white)
    _paint(canvas, _ellipse_mask(u + rx * 0.30, v - ry * 0.28, rx * 0.13, ry * 0.13), white)
    if sparkle:
        _paint(canvas, _ellipse_mask(u + rx * 0.38, v + ry * 0.48, rx * 0.10, ry * 0.10), white)


def _draw_closed_eye(canvas, u, v, width=0.012, span=0.065):
    pts = []
    for k in range(17):
        t = k / 16.0
        pts.append((u - span + 2.0 * span * t, v - 0.018 + 0.052 * math.sin(math.pi * t)))
    dark = _linear_rgba("#18202A")[:3]
    _paint(canvas, _arc_mask(pts, width), dark)


def _draw_brow(canvas, u1, v1, u2, v2, width=0.010):
    _paint(canvas, _segment_mask(u1, v1, u2, v2, width), _linear_rgba("#27313B")[:3])


def _step_expression_image(expr_id: int, blink: bool):
    c = _canvas()
    dark = _linear_rgba("#17131B")[:3]
    tongue = _linear_rgba("#FF7896")[:3]
    teeth = _linear_rgba("#FFF7F3")[:3]
    tear = _linear_rgba("#9FE9FF")[:3]
    eye_u = (0.27, 0.73)
    eye_v = 0.64
    closed = blink or expr_id in (2, 4)

    if expr_id == 0:  # sad
        for idx, u in enumerate(eye_u):
            outer = 0.20 if idx == 0 else 0.80
            inner = 0.38 if idx == 0 else 0.62
            _draw_brow(c, outer, 0.78, inner, 0.86, 0.010)
            if closed:
                _draw_closed_eye(c, u, eye_v - 0.015)
            else:
                _draw_open_eye(c, u, eye_v - 0.018, 0.052, 0.095)
                _draw_brow(c, u - 0.060, 0.715, u + 0.060, 0.735, 0.008)
        _paint(c, _ellipse_mask(0.79, 0.56, 0.018, 0.032), tear, 0.85)
        pts = []
        for k in range(17):
            t = k / 16.0
            pts.append((0.455 + 0.09 * t, 0.255 + 0.035 * math.sin(math.pi * t)))
        _paint(c, _arc_mask(pts, 0.009), dark)
    elif expr_id == 1:  # surprised
        for u in eye_u:
            _draw_brow(c, u - 0.055, 0.84, u + 0.055, 0.86, 0.008)
            if closed:
                _draw_closed_eye(c, u, eye_v)
            else:
                _draw_open_eye(c, u, eye_v, 0.066, 0.155, sparkle=True)
        ring = np.maximum(0.0, _ellipse_mask(0.50, 0.255, 0.036, 0.052) - _ellipse_mask(0.50, 0.255, 0.020, 0.033))
        _paint(c, ring, dark)
    elif expr_id == 2:  # happy_cry
        for u in eye_u:
            _draw_closed_eye(c, u, eye_v, width=0.013, span=0.072)
        _paint(c, _ellipse_mask(0.79, 0.55, 0.020, 0.034), tear, 0.95)
        mouth = _ellipse_mask(0.50, 0.255, 0.115, 0.105)
        _paint(c, mouth, dark)
        _paint(c, _ellipse_mask(0.50, 0.205, 0.078, 0.052) * mouth, tongue)
        _paint(c, _polygon_mask([(0.40, 0.305), (0.60, 0.305), (0.58, 0.335), (0.42, 0.335)]) * mouth, teeth)
    elif expr_id == 3:  # excited
        for u in eye_u:
            _draw_brow(c, u - 0.055, 0.82, u + 0.055, 0.87, 0.008)
            if closed:
                _draw_closed_eye(c, u, eye_v)
            else:
                _draw_open_eye(c, u, eye_v, 0.064, 0.150, sparkle=True)
        mouth = _ellipse_mask(0.50, 0.245, 0.090, 0.125)
        _paint(c, mouth, dark)
        _paint(c, _ellipse_mask(0.50, 0.175, 0.060, 0.050) * mouth, tongue)
        _paint(c, _polygon_mask([(0.425, 0.315), (0.575, 0.315), (0.555, 0.345), (0.445, 0.345)]) * mouth, teeth)
    else:  # cozy_nuzzle
        for u in eye_u:
            _draw_closed_eye(c, u, eye_v, width=0.012, span=0.068)
        _paint(c, _arc_mask([(0.43, 0.27), (0.46, 0.225), (0.50, 0.27)], 0.009), dark)
        _paint(c, _arc_mask([(0.50, 0.27), (0.54, 0.225), (0.57, 0.27)], 0.009), dark)
    return c


def _step_blush_image():
    c = _canvas()
    pink = _linear_rgba("#FF8FA3")[:3]
    coral = _linear_rgba("#FF6F86")[:3]
    for u in (0.16, 0.84):
        _paint(c, _ellipse_mask(u, 0.38, 0.072, 0.060, soft=0.08), pink, 0.62)
        for k in range(3):
            uu = u - 0.026 + k * 0.026
            _paint(c, _segment_mask(uu - 0.008, 0.345, uu + 0.008, 0.415, 0.006), coral, 0.95)
    return c


def _draw_whale_open_eye(canvas, u, v, rx, ry):
    """圆润深海蓝眼睛：一大一小双高光 + 细碎星光，保持 Step Blob 画笔不变。"""
    dark = _linear_rgba("#0B1738")[:3]
    white = _linear_rgba("#FFFFFF")[:3]
    ice = _linear_rgba("#9FD8FF")[:3]
    _paint(canvas, _ellipse_mask(u, v, rx, ry, soft=0.010), dark)
    _paint(canvas, _ellipse_mask(u - rx * 0.30, v + ry * 0.33, rx * 0.30, ry * 0.25, soft=0.012), white)
    _paint(canvas, _ellipse_mask(u + rx * 0.32, v - ry * 0.30, rx * 0.15, ry * 0.14, soft=0.012), white)
    _paint(canvas, _ellipse_mask(u + rx * 0.42, v + ry * 0.48, rx * 0.085, ry * 0.085, soft=0.010), white)
    _paint(canvas, _ellipse_mask(u + rx * 0.04, v - ry * 0.56, rx * 0.20, ry * 0.09, soft=0.020), ice, 0.42)


def _whale_smile(canvas, width=0.0085):
    pts = []
    for k in range(25):
        t = k / 24.0
        pts.append((0.425 + 0.150 * t, 0.292 - 0.048 * math.sin(math.pi * t)))
    _paint(canvas, _arc_mask(pts, width, soft=0.12), _linear_rgba("#0B1738")[:3])


def _whale_expression_image(expr_id: int, blink: bool):
    c = _canvas()
    dark = _linear_rgba("#0B1738")[:3]
    pink = _linear_rgba("#FF9CB7")[:3]
    eye_u = (0.27, 0.73)
    eye_v = 0.665
    closed = blink or expr_id == 2
    for idx, u in enumerate(eye_u):
        if expr_id == 1:
            _draw_brow(c, u - 0.060, 0.84 + idx * 0.018, u + 0.055, 0.82 + idx * 0.010, 0.009)
            if closed:
                _draw_closed_eye(c, u, eye_v - 0.01, span=0.058)
            else:
                _draw_whale_open_eye(c, u, eye_v - 0.020, 0.073, 0.118)
                _draw_brow(c, u - 0.056, 0.718, u + 0.056, 0.742, 0.008)
        else:
            if closed:
                _draw_closed_eye(c, u, eye_v, width=0.011, span=0.064)
            else:
                _draw_whale_open_eye(c, u, eye_v, 0.070, 0.112)
    # 双层柔粉腮红：外圈晕染、内圈微透，正面与 3/4 侧面都柔和贴合。
    for u in (0.14, 0.86):
        _paint(c, _ellipse_mask(u, 0.40, 0.058, 0.047, soft=0.12), pink, 0.52)
        _paint(c, _ellipse_mask(u, 0.395, 0.034, 0.028, soft=0.14), pink, 0.30)
    if expr_id == 1:
        ring = np.maximum(0.0, _ellipse_mask(0.50, 0.255, 0.026, 0.034) - _ellipse_mask(0.50, 0.255, 0.013, 0.020))
        _paint(c, ring, dark, 0.92)
    elif expr_id == 2:
        _whale_smile(c, width=0.0095)
    else:
        _whale_smile(c, width=0.0085)
    return c


def _image_from_canvas(name: str, canvas):
    img = bpy.data.images.new(name, width=_TEX, height=_TEX, alpha=True, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    pixels = np.ascontiguousarray(canvas, dtype=np.float32).reshape(-1)
    img.pixels.foreach_set(pixels)
    img.update()
    img.pack()
    img["procedural_1024"] = True
    return img


# ---------------------------------------------------------------------------
#  材质 / Shader Value 节点
# ---------------------------------------------------------------------------

def _value_node(nt, name, default, location):
    node = nt.nodes.new("ShaderNodeValue")
    node.name = name
    node.label = name
    node.outputs[0].default_value = float(default)
    node.location = location
    return node


def _principled_material(
    name, color_hex, roughness, subsurface=0.0, sheen=0.0, metallic=0.0,
    coat=0.0, micro_bump=False, subsurface_scale=0.012,
    subsurface_radius=(0.35, 0.18, 0.12), coat_roughness=0.30,
    micro_bump_strength=0.035,
):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = _linear_rgba(color_hex)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = subsurface
        bsdf.inputs["Subsurface Radius"].default_value = subsurface_radius
        bsdf.inputs["Subsurface Scale"].default_value = subsurface_scale
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = sheen
        bsdf.inputs["Sheen Roughness"].default_value = 0.55
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if micro_bump:
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.name = "MicroVinyl"
        noise.inputs["Scale"].default_value = 240.0
        noise.inputs["Detail"].default_value = 2.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.name = "MicroVinylBump"
        bump.inputs["Strength"].default_value = micro_bump_strength
        bump.inputs["Distance"].default_value = 0.00006
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _whale_body_material(rig):
    """钴蓝躯干 + 奶白下腹；Object 坐标让身体、尾柄、尾鳍与胸鳍共用同一色场。"""
    mat = _principled_material(
        "DS_CobaltBodyWithBelly", SPEC.DS_WHALE["color_hex"], 0.18,
        subsurface=0.34, subsurface_scale=0.022,
        subsurface_radius=(0.28, 0.52, 0.96), sheen=0.12, coat=0.56,
        coat_roughness=0.10, micro_bump=True, micro_bump_strength=0.012,
    )
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    texcoord = nt.nodes.new("ShaderNodeTexCoord")
    texcoord.name = "WhaleRigLocalCoordinates"
    texcoord.object = rig
    separate = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(texcoord.outputs["Object"], separate.inputs[0])

    # 把骨骼局部坐标映射到旧版 Generated 的归一化范围，再执行相同的
    # 腹色阈值；这样独立网格之间不会因各自包围盒不同而出现色差接缝。
    ynorm = nt.nodes.new("ShaderNodeMapRange")
    ynorm.name = "WhaleLengthNormalize"
    ynorm.interpolation_type = "LINEAR"
    ynorm.inputs["From Min"].default_value = _DS_BODY_Y0
    ynorm.inputs["From Max"].default_value = _DS_BODY_Y0 + _DS_TOTAL_LENGTH
    nt.links.new(separate.outputs["Y"], ynorm.inputs["Value"])
    znorm = nt.nodes.new("ShaderNodeMapRange")
    znorm.name = "WhaleHeightNormalize"
    znorm.interpolation_type = "LINEAR"
    znorm.inputs["From Min"].default_value = 0.0
    znorm.inputs["From Max"].default_value = _DS_BODY_HEIGHT
    nt.links.new(separate.outputs["Z"], znorm.inputs["Value"])

    zmap = nt.nodes.new("ShaderNodeMapRange")
    zmap.name = "WhaleBellyHeightMask"
    zmap.interpolation_type = "SMOOTHERSTEP"
    zmap.inputs["From Min"].default_value = 0.02
    zmap.inputs["From Max"].default_value = 0.56
    zmap.inputs["To Min"].default_value = 1.0
    zmap.inputs["To Max"].default_value = 0.0
    nt.links.new(znorm.outputs["Result"], zmap.inputs["Value"])

    ymap = nt.nodes.new("ShaderNodeMapRange")
    ymap.name = "WhaleBellyLengthMask"
    ymap.interpolation_type = "SMOOTHERSTEP"
    ymap.inputs["From Min"].default_value = 0.02
    ymap.inputs["From Max"].default_value = 0.66
    ymap.inputs["To Min"].default_value = 1.0
    ymap.inputs["To Max"].default_value = 0.0
    nt.links.new(ynorm.outputs["Result"], ymap.inputs["Value"])

    mul = nt.nodes.new("ShaderNodeMath")
    mul.name = "WhaleBellyMask"
    mul.operation = "MULTIPLY"
    nt.links.new(zmap.outputs["Result"], mul.inputs[0])
    nt.links.new(ymap.outputs["Result"], mul.inputs[1])
    mix = nt.nodes.new("ShaderNodeMixRGB")
    mix.name = "WhaleCobaltAndMilkBelly"
    mix.blend_type = "MIX"
    mix.inputs[1].default_value = _linear_rgba(SPEC.DS_WHALE["color_hex"])
    mix.inputs[2].default_value = _linear_rgba(SPEC.DS_WHALE["belly_hex"])
    nt.links.new(mul.outputs[0], mix.inputs[0])
    nt.links.new(mix.outputs[0], bsdf.inputs["Base Color"])
    return mat


def _face_material(name, pairs, expr_name, blink_name, expr_default, blush_image=None, blush_name=None, blush_default=0.7):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.blend_method = "BLEND"
    mat.use_backface_culling = False
    nt = mat.node_tree
    nt.nodes.clear()
    expr_node = _value_node(nt, expr_name, expr_default, (-1100, 1000))
    blink_node = _value_node(nt, blink_name, 0.0, (-1100, 850))
    blush_node = _value_node(nt, blush_name, blush_default, (-1100, 700)) if blush_name else None
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1100, 0)
    transparent = nt.nodes.new("ShaderNodeBsdfTransparent")
    transparent.location = (-200, 0)
    current = transparent.outputs[0]
    y = 420
    for expr_id, (img_open, img_closed) in enumerate(pairs):
        for img, is_closed in ((img_open, False), (img_closed, True)):
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.interpolation = "Linear"
            tex.extension = "CLIP"
            tex.location = (-900, y)
            sub = nt.nodes.new("ShaderNodeMath")
            sub.operation = "SUBTRACT"
            nt.links.new(expr_node.outputs[0], sub.inputs[0])
            sub.inputs[1].default_value = float(expr_id)
            sub.location = (-680, y + 20)
            ab = nt.nodes.new("ShaderNodeMath")
            ab.operation = "ABSOLUTE"
            nt.links.new(sub.outputs[0], ab.inputs[0])
            ab.location = (-500, y + 20)
            inv = nt.nodes.new("ShaderNodeMath")
            inv.operation = "SUBTRACT"
            inv.inputs[0].default_value = 1.0
            nt.links.new(ab.outputs[0], inv.inputs[1])
            inv.location = (-340, y + 20)
            expr_w = nt.nodes.new("ShaderNodeMath")
            expr_w.operation = "MAXIMUM"
            expr_w.inputs[1].default_value = 0.0
            nt.links.new(inv.outputs[0], expr_w.inputs[0])
            expr_w.location = (-180, y + 20)
            blink_w = nt.nodes.new("ShaderNodeMath")
            if is_closed:
                blink_w.operation = "MULTIPLY"
                nt.links.new(expr_w.outputs[0], blink_w.inputs[0])
                nt.links.new(blink_node.outputs[0], blink_w.inputs[1])
            else:
                one_minus = nt.nodes.new("ShaderNodeMath")
                one_minus.operation = "SUBTRACT"
                one_minus.inputs[0].default_value = 1.0
                nt.links.new(blink_node.outputs[0], one_minus.inputs[1])
                one_minus.location = (-180, y - 80)
                blink_w.operation = "MULTIPLY"
                nt.links.new(expr_w.outputs[0], blink_w.inputs[0])
                nt.links.new(one_minus.outputs[0], blink_w.inputs[1])
            blink_w.location = (0, y)
            alpha_mul = nt.nodes.new("ShaderNodeMath")
            alpha_mul.operation = "MULTIPLY"
            nt.links.new(blink_w.outputs[0], alpha_mul.inputs[0])
            nt.links.new(tex.outputs["Alpha"], alpha_mul.inputs[1])
            alpha_mul.location = (170, y)
            emit = nt.nodes.new("ShaderNodeEmission")
            emit.inputs["Strength"].default_value = 1.0
            nt.links.new(tex.outputs["Color"], emit.inputs["Color"])
            emit.location = (170, y + 100)
            mix = nt.nodes.new("ShaderNodeMixShader")
            nt.links.new(alpha_mul.outputs[0], mix.inputs[0])
            nt.links.new(current, mix.inputs[1])
            nt.links.new(emit.outputs[0], mix.inputs[2])
            mix.location = (520 + expr_id * 20, y)
            current = mix.outputs[0]
            # current 是 socket；下一次 links 可直接使用。
            y -= 150
    if blush_image is not None and blush_node is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = blush_image
        tex.interpolation = "Linear"
        tex.location = (-900, -900)
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        nt.links.new(tex.outputs["Alpha"], mul.inputs[0])
        nt.links.new(blush_node.outputs[0], mul.inputs[1])
        emit = nt.nodes.new("ShaderNodeEmission")
        emit.inputs["Strength"].default_value = 0.9
        nt.links.new(tex.outputs["Color"], emit.inputs["Color"])
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(mul.outputs[0], mix.inputs[0])
        nt.links.new(current, mix.inputs[1])
        nt.links.new(emit.outputs[0], mix.inputs[2])
        mix.location = (950, -700)
        current = mix.outputs[0]
    nt.links.new(current, out.inputs["Surface"])
    return mat, {"expr": expr_node, "blink": blink_node, "blush": blush_node}


def _glass_material():
    mat = bpy.data.materials.new("Step_Tear_Glass")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = _linear_rgba("#BDF4FF")
    bsdf.inputs["Roughness"].default_value = 0.045
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Transmission Weight"].default_value = 1.0
    bsdf.inputs["Coat Weight"].default_value = 0.35
    bsdf.inputs["Emission Color"].default_value = _linear_rgba("#6DDAFF")
    bsdf.inputs["Emission Strength"].default_value = 0.08
    return mat


def _aura_material():
    mat = bpy.data.materials.new("DS_Aura_Glow")
    mat.use_nodes = True
    mat.blend_method = "BLEND"
    nt = mat.node_tree
    nt.nodes.clear()
    aura_node = _value_node(nt, "DS_Aura", 0.0, (-500, 300))
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = _linear_rgba("#4B7FFF")
    emit.inputs["Strength"].default_value = 4.0
    layer = nt.nodes.new("ShaderNodeLayerWeight")
    layer.inputs["Blend"].default_value = 0.35
    power = nt.nodes.new("ShaderNodeMath")
    power.operation = "POWER"
    power.inputs[1].default_value = 2.0
    nt.links.new(layer.outputs["Fresnel"], power.inputs[0])
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    nt.links.new(power.outputs[0], mul.inputs[0])
    nt.links.new(aura_node.outputs[0], mul.inputs[1])
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mul.outputs[0], mix.inputs[0])
    nt.links.new(trans.outputs[0], mix.inputs[1])
    nt.links.new(emit.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return mat, aura_node


# ---------------------------------------------------------------------------
#  构建两位主角
# ---------------------------------------------------------------------------

def build_step_duo(scene) -> dict:
    """构建 Hero_Step_Duo；不保存 .blend，不触碰 film_spec。"""
    col = _collection(SPEC.STEP_BLOB["collection"])

    step_bones = [
        {"name": "Root", "head": (0, 0, 0), "tail": (0, 0, 0.040)},
        {"name": "Body", "head": (0, 0, 0.040), "tail": (0, 0, 0.120), "parent": "Root"},
        {"name": "Head", "head": (0, 0, 0.120), "tail": (0, 0, 0.210), "parent": "Body"},
        {"name": "Arm_L", "head": (0.094, -0.003, 0.130), "tail": (0.094, -0.003, 0.170), "parent": "Body"},
        {"name": "Hand_L", "head": (0.100, -0.010, 0.052), "tail": (0.100, -0.010, 0.077), "parent": "Arm_L"},
        {"name": "Arm_R", "head": (-0.094, -0.003, 0.130), "tail": (-0.094, -0.003, 0.170), "parent": "Body"},
        {"name": "Hand_R", "head": (-0.100, -0.010, 0.052), "tail": (-0.100, -0.010, 0.077), "parent": "Arm_R"},
        {"name": "Foot_L", "head": (0.043, -0.020, 0.026), "tail": (0.043, -0.020, 0.058), "parent": "Root"},
        {"name": "Foot_R", "head": (-0.043, -0.020, 0.026), "tail": (-0.043, -0.020, 0.058), "parent": "Root"},
        {"name": "Tear_L", "head": (0.052, -0.071, 0.176 + _STEP_FACE_LIFT), "tail": (0.052, -0.071, 0.196 + _STEP_FACE_LIFT), "parent": "Head"},
        {"name": "Sparkle_L", "head": (0.102, -0.010, 0.214), "tail": (0.102, -0.010, 0.238), "parent": "Head"},
        {"name": "Sparkle_R", "head": (-0.102, -0.010, 0.202), "tail": (-0.102, -0.010, 0.226), "parent": "Head"},
    ]
    step_rig = _make_armature(SPEC.STEP_BLOB["rig_name"], step_bones, col)
    # 肢体与五官只继承 Body/Head 的平均等比缩放，仍跟随其位移和旋转，
    # 但呼吸弹性不会把圆手、眼泪或星星压成非等比扁片。
    for bone_name in ("Arm_L", "Arm_R", "Hand_L", "Hand_R", "Tear_L", "Sparkle_L", "Sparkle_R"):
        step_rig.data.bones[bone_name].inherit_scale = "AVERAGE"
    step_rig["front_axis"] = "-Y"
    step_rig["rig_type"] = "PURE_FK_XYZ"

    step_mat = _principled_material(
        "Step_SoftMintVinyl", SPEC.STEP_BLOB["color_hex"], 0.21,
        subsurface=0.56, subsurface_scale=0.028,
        subsurface_radius=(0.48, 0.92, 0.86), sheen=0.18, coat=0.58,
        coat_roughness=0.12, micro_bump=True, micro_bump_strength=0.012,
    )
    white_mat = _principled_material("Step_Logo_Ceramic", "#F7FAFC", 0.24, subsurface=0.03, sheen=0.12, coat=0.30)
    gold_mat = _principled_material("Step_Sparkle_WarmGold", "#FFC95C", 0.20, metallic=0.82, coat=0.25)
    tear_mat = _glass_material()

    step_meshes = []
    body = _blob_body_mesh(col, step_mat)
    step_meshes.append(body)
    _add_armature_bind(body, step_rig, lambda co: {
        "Head": float(_smoothstep(0.145, 0.205, co.z)),
        "Body": 1.0 - float(_smoothstep(0.145, 0.205, co.z)),
    })

    step_pairs = [
        (_image_from_canvas(f"Step_Expr_{i}_Open", _step_expression_image(i, False)),
         _image_from_canvas(f"Step_Expr_{i}_Closed", _step_expression_image(i, True)))
        for i in range(5)
    ]
    step_blush_img = _image_from_canvas("Step_Blush_Decals", _step_blush_image())
    face_mat, step_nodes = _face_material(
        "Step_Face_Expressions", step_pairs,
        "Step_Expression", "Step_Blink", 2.0,
        blush_image=step_blush_img, blush_name="Step_Blush", blush_default=0.7,
    )
    step_expr, step_blink, step_blush = step_nodes["expr"], step_nodes["blink"], step_nodes["blush"]
    face = _decal_mesh(
        "Step_FaceDecal", -0.067, 0.067,
        0.122 + _STEP_FACE_LIFT, 0.203 + _STEP_FACE_LIFT,
        _blob_front_frame, col, face_mat,
        width_scale=lambda z: min(1.0, 0.97 * _blob_profile(z)[0] / 0.067),
    )
    step_meshes.append(face)
    _add_armature_bind(face, step_rig, _single_bone("Head"))

    # 官方 5 格 S 形阶梯 Logo：3×3 网格，位置严格按 film_spec。
    pitch = 0.0215
    logo_x, logo_z = 0.048, 0.077
    logo_objects = []
    for idx, (cc, rr) in enumerate(SPEC.STEP_BLOB["logo_squares"]):
        cx = logo_x + (cc - 1) * pitch
        cz = logo_z + (rr - 1) * pitch
        tile = _curved_logo_tile(f"Step_Logo_{idx:02d}", col, white_mat, cx, cz, cc, rr)
        logo_objects.append(tile)
        step_meshes.append(tile)
        _add_armature_bind(tile, step_rig, _single_bone("Body"))

    for side, suffix in ((1, "L"), (-1, "R")):
        arm = _capsule_z(f"Step_Arm_{suffix}", side, col, step_mat)
        step_meshes.append(arm)
        bone = f"Arm_{suffix}"
        _add_armature_bind(arm, step_rig, _single_bone(bone))
        hand = _ellipsoid(f"Step_Hand_{suffix}", (side * 0.100, -0.010, 0.036), (0.0235, 0.0225, 0.0255), col, step_mat)
        step_meshes.append(hand)
        _add_armature_bind(hand, step_rig, _single_bone(f"Hand_{suffix}"))
        foot = _ellipsoid(f"Step_Foot_{suffix}", (side * 0.043, -0.026, 0.018), (0.032, 0.042, 0.018), col, step_mat)
        step_meshes.append(foot)
        _add_armature_bind(foot, step_rig, _single_bone(f"Foot_{suffix}"))

    tear = _teardrop_mesh("Step_Tear_L", col, tear_mat)
    tear.location = (0.052, -0.071, 0.176 + _STEP_FACE_LIFT)
    step_meshes.append(tear)
    _add_armature_bind(tear, step_rig, _single_bone("Tear_L"))
    for suffix, pos, scale in (("L", (0.102, -0.010, 0.214), 1.0), ("R", (-0.102, -0.010, 0.202), 0.78)):
        star = _extruded_polygon(f"Step_Sparkle_{suffix}", _star_outline(0.014 * scale, 0.0042 * scale), 0.0, 0.0045, col, gold_mat, bevel=0.0012)
        star.rotation_euler.x = math.pi * 0.5
        star.location = pos
        step_meshes.append(star)
        _add_armature_bind(star, step_rig, _single_bone(f"Sparkle_{suffix}"))

    step_rig.location = SPEC.STEP_BLOB["start_pos"]
    step_rig.rotation_euler.z = SPEC.STEP_BLOB["start_yaw"]

    # ---------------- DeepSeek 大肥鱼坐骑 ----------------
    whale_bones = [
        {"name": "Root", "head": (0, 0, 0), "tail": (0, 0, 0.040)},
        {"name": "Body", "head": (0, 0, 0.020), "tail": (0, 0, 0.115), "parent": "Root"},
        {"name": "Fin_L", "head": (0.0995, -0.027, 0.044), "tail": (0.0995, -0.027, 0.074), "parent": "Body"},
        {"name": "Fin_R", "head": (-0.0995, -0.027, 0.044), "tail": (-0.0995, -0.027, 0.074), "parent": "Body"},
        {"name": "TailBase", "head": (0, 0.098, 0.069), "tail": (0, 0.135, 0.081), "parent": "Body"},
        {"name": "TailFluke", "head": (0, 0.155, 0.092), "tail": (0, 0.190, 0.095), "parent": "TailBase"},
        {"name": "HatBase", "head": (0.002, -0.045, 0.145), "tail": (0.002, -0.045, 0.175), "parent": "Body"},
        {"name": "HatTip", "head": (0.037, -0.071, 0.248), "tail": (0.037, -0.071, 0.262), "parent": "HatBase"},
    ]
    whale_rig = _make_armature(SPEC.DS_WHALE["rig_name"], whale_bones, col)
    # 鱼鳍与圣诞帽同样只继承平均等比缩放，保持呼吸弹性下的圆润轮廓。
    for bone_name in ("Fin_L", "Fin_R", "HatBase", "HatTip"):
        whale_rig.data.bones[bone_name].inherit_scale = "AVERAGE"
    whale_rig["front_axis"] = "-Y"
    whale_rig["rig_type"] = "PURE_FK_XYZ"
    whale_rig["rider_offset_local"] = _DS_RIDER_OFFSET
    whale_rig["cushion_y_range"] = _DS_CUSHION_Y_RANGE

    whale_mat = _principled_material(
        "DS_CobaltSoftVinyl", SPEC.DS_WHALE["color_hex"], 0.18,
        subsurface=0.34, subsurface_scale=0.022,
        subsurface_radius=(0.28, 0.52, 0.96), sheen=0.12, coat=0.56,
        coat_roughness=0.10, micro_bump=True, micro_bump_strength=0.012,
    )
    # 旧材质数据契约保留，但所有鲸鱼表面统一使用共享色场的 whale_body_mat。
    whale_body_mat = _whale_body_material(whale_rig)
    hat_mat = _principled_material("DS_Hat_RedVelvet", SPEC.DS_WHALE["hat_hex"], 0.78, sheen=0.35, micro_bump=True)
    fur_mat = _principled_material("DS_Hat_SnowFur", "#FFF9F4", 0.86, sheen=0.45, micro_bump=True)

    whale_meshes = []
    wbody = _whale_body_mesh(col, whale_body_mat)
    wbody["belly_mode"] = "conformal_shader"
    wbody["rider_offset_local"] = _DS_RIDER_OFFSET
    wbody["cushion_y_range"] = _DS_CUSHION_Y_RANGE
    wbody["body_width_m"] = _DS_BODY_WIDTH
    wbody["body_height_m"] = _DS_BODY_HEIGHT
    whale_meshes.append(wbody)
    _add_armature_bind(wbody, whale_rig, _single_bone("Body"))

    for side, suffix in ((1, "L"), (-1, "R")):
        fin = _whale_fin_mesh(f"DS_Fin_{suffix}", side, col, whale_body_mat)
        fin["fin_style"] = "single_parametric_teardrop_loft"
        fin["root_to_tip_m"] = 0.043
        fin["tip_x_m"] = side * 0.139
        whale_meshes.append(fin)
        _add_armature_bind(fin, whale_rig, lambda co, side=side: {
            "Fin_L" if side > 0 else "Fin_R": float(_smoothstep(0.096, 0.111, side * co.x)),
            "Body": 1.0 - float(_smoothstep(0.096, 0.111, side * co.x)),
        })

    tail = _whale_tail_stem(col, whale_body_mat)
    tail["rider_offset_local"] = _DS_RIDER_OFFSET
    tail["cushion_y_range"] = _DS_CUSHION_Y_RANGE
    tail["join_y_m"] = _DS_TAIL_JOIN_Y
    tail["root_y_m"] = 0.072
    tail["join_center_z_m"] = _whale_profile(_DS_TAIL_JOIN_Y)[2]
    tail["tip_radius_m"] = _whale_profile(_DS_TAIL_TIP_Y)[0]
    whale_meshes.append(tail)
    _add_armature_bind(tail, whale_rig, lambda co: {
        "Body": 1.0 - float(_smoothstep(0.100, 0.118, co.y)),
        "TailBase": float(_smoothstep(0.100, 0.118, co.y)) * (1.0 - float(_smoothstep(0.135, 0.150, co.y))),
        "TailFluke": float(_smoothstep(0.135, 0.150, co.y)),
    })
    fluke = _whale_fluke_mesh(col, whale_body_mat)
    fluke["rider_offset_local"] = _DS_RIDER_OFFSET
    fluke["cushion_y_range"] = _DS_CUSHION_Y_RANGE
    whale_meshes.append(fluke)
    _add_armature_bind(fluke, whale_rig, _single_bone("TailFluke"))

    # 歪戴圣诞帽：红绒锥 + 雪白绒边 + 圆球。
    cone = _hat_cone_mesh(col, hat_mat)
    whale_meshes.append(cone)
    _add_armature_bind(cone, whale_rig, lambda co: {
        "HatTip": float(_smoothstep(0.225, 0.248, co.z)),
        "HatBase": 1.0 - float(_smoothstep(0.225, 0.248, co.z)),
    })
    bpy.ops.mesh.primitive_torus_add(major_segments=64, minor_segments=20, location=(0.002, -0.045, 0.147), major_radius=0.0365, minor_radius=0.0070)
    rim = bpy.context.object
    rim.name = "DS_HatFurRim"
    rim.rotation_euler = (0.06, -0.16, 0.0)
    _move_to_collection(rim, col)
    rim.data.materials.append(fur_mat)
    for poly in rim.data.polygons:
        poly.use_smooth = True
    whale_meshes.append(rim)
    _add_armature_bind(rim, whale_rig, _single_bone("HatBase"))
    pom = _ellipsoid("DS_HatPom", (0.037, -0.071, 0.253), (0.0110, 0.0110, 0.0110), col, fur_mat, segments=40, rings=20)
    whale_meshes.append(pom)
    _add_armature_bind(pom, whale_rig, _single_bone("HatTip"))

    whale_pairs = [
        (_image_from_canvas(f"DS_Expr_{i}_Open", _whale_expression_image(i, False)),
         _image_from_canvas(f"DS_Expr_{i}_Closed", _whale_expression_image(i, True)))
        for i in range(3)
    ]
    whale_face_mat, whale_nodes = _face_material(
        "DS_Face_Expressions", whale_pairs,
        "DS_Expression", "DS_Blink", 0.0,
    )
    whale_expr, whale_blink = whale_nodes["expr"], whale_nodes["blink"]
    wface = _decal_mesh(
        "DS_FaceDecal", -0.066, 0.066, 0.064, 0.142,
        _whale_front_frame, col, whale_face_mat, nx=64, nz=56,
        width_scale=lambda z: 1.0 - 0.14 * float(_smoothstep(0.118, 0.142, z)),
    )
    whale_meshes.append(wface)
    _add_armature_bind(wface, whale_rig, _single_bone("Body"))

    aura = wbody.copy()
    aura.data = wbody.data.copy()
    aura.name = "DS_AuraShell"
    aura.modifiers.clear()
    col.objects.link(aura)
    for v in aura.data.vertices:
        v.co.x *= 1.025
        v.co.y *= 1.020
        v.co.z = max(0.0, 0.084 + (v.co.z - 0.084) * 1.040)
    aura.data.materials.clear()
    aura_mat, whale_aura = _aura_material()
    aura.data.materials.append(aura_mat)
    aura.visible_shadow = False
    aura["rider_offset_local"] = _DS_RIDER_OFFSET
    aura["cushion_y_range"] = _DS_CUSHION_Y_RANGE
    whale_meshes.append(aura)
    _add_armature_bind(aura, whale_rig, _single_bone("Body"))

    whale_rig.location = SPEC.DS_WHALE["inside_box_pos"]
    whale_rig.rotation_euler.z = 0.0

    return {
        "collection": col,
        "step_rig": step_rig,
        "whale_rig": whale_rig,
        "step_meshes": step_meshes,
        "whale_meshes": whale_meshes,
        "nodes": {
            "step_expr": step_expr,
            "step_blink": step_blink,
            "step_blush": step_blush,
            "whale_expr": whale_expr,
            "whale_blink": whale_blink,
            "whale_aura": whale_aura,
        },
    }


# ---------------------------------------------------------------------------
#  表情 / 姿势 API
# ---------------------------------------------------------------------------

def _socket_key(socket, frame: int):
    socket.keyframe_insert(data_path="default_value", frame=int(frame))
    if socket.id_data.animation_data and socket.id_data.animation_data.action:
        for fc in socket.id_data.animation_data.action.fcurves:
            if fc.data_path == socket.path_from_id("default_value"):
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"


def set_step_expression(assets, frame, expr_id, blink=0.0, blush=0.7):
    expr_id = int(expr_id)
    if expr_id not in SPEC.STEP_BLOB["expressions"]:
        raise ValueError(f"Invalid Step expression {expr_id}")
    values = (
        ("step_expr", float(expr_id)),
        ("step_blink", float(_clamp(blink))),
        ("step_blush", float(_clamp(blush))),
    )
    for key, value in values:
        socket = assets["nodes"][key].outputs[0]
        socket.default_value = value
        _socket_key(socket, frame)


def set_whale_expression(assets, frame, expr_id, blink=0.0, aura=0.0):
    expr_id = int(expr_id)
    if expr_id not in SPEC.DS_WHALE["expressions"]:
        raise ValueError(f"Invalid DeepSeek expression {expr_id}")
    values = (
        ("whale_expr", float(expr_id)),
        ("whale_blink", float(_clamp(blink))),
        ("whale_aura", float(_clamp(aura))),
    )
    for key, value in values:
        socket = assets["nodes"][key].outputs[0]
        socket.default_value = value
        _socket_key(socket, frame)


def _bone_euler_key(rig, bone_name, frame, values):
    pb = rig.pose.bones[bone_name]
    pb.rotation_mode = "XYZ"
    pb.rotation_euler = values
    pb.keyframe_insert(data_path="rotation_euler", frame=int(frame))
    if rig.animation_data and rig.animation_data.action:
        for fc in rig.animation_data.action.fcurves:
            if fc.data_path == f'pose.bones["{bone_name}"].rotation_euler':
                for kp in fc.keyframe_points:
                    kp.interpolation = "BEZIER"


def pose_step_hug_badge(step_rig, frame=None):
    """双臂前合环抱；返回左右手掌中心世界坐标。

    示范抱位比冻结 hug_badge_local 略偏左(-X)、偏下，给上移后的五官与肚皮 Logo 留出视线。
    """
    step_rig["hug_badge_demo_local"] = (-0.052, SPEC.STEP_BLOB["hug_badge_local"][1], 0.092)
    _bone_euler_key(step_rig, "Arm_L", frame if frame is not None else bpy.context.scene.frame_current, (-0.55, 0.0, -1.25))
    _bone_euler_key(step_rig, "Hand_L", frame if frame is not None else bpy.context.scene.frame_current, (-0.18, 0.0, -0.16))
    _bone_euler_key(step_rig, "Arm_R", frame if frame is not None else bpy.context.scene.frame_current, (-1.50, 0.0, 1.25))
    _bone_euler_key(step_rig, "Hand_R", frame if frame is not None else bpy.context.scene.frame_current, (-0.18, 0.0, 0.16))
    bpy.context.view_layer.update()
    out = {}
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for suffix in ("L", "R"):
        obj = bpy.data.objects.get(f"Step_Hand_{suffix}")
        if obj is None:
            raise RuntimeError(f"Missing Step_Hand_{suffix}")
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        center = sum((evaluated.matrix_world @ v.co for v in mesh.vertices), Vector()) / len(mesh.vertices)
        evaluated.to_mesh_clear()
        out[suffix] = tuple(float(v) for v in center)
    return out


def pose_whale_wag_tail(whale_rig, frame, phase=0.0, amp=0.55):
    """高速摇尾巴：TailBase 与 TailFluke 错相，形成柔软追尾。"""
    amp = float(_clamp(amp, -1.0, 1.0))
    _bone_euler_key(whale_rig, "TailBase", frame, (0.06 * math.sin(phase * 0.5), 0.0, amp * math.sin(phase)))
    _bone_euler_key(whale_rig, "TailFluke", frame, (0.04 * math.sin(phase * 0.5 - 0.4), 0.0, amp * 0.92 * math.sin(phase - 0.62)))
    return {
        "TailBase": tuple(float(v) for v in whale_rig.pose.bones["TailBase"].rotation_euler),
        "TailFluke": tuple(float(v) for v in whale_rig.pose.bones["TailFluke"].rotation_euler),
    }


# ---------------------------------------------------------------------------
#  强制自测
# ---------------------------------------------------------------------------

def _local_vertices(obj, rig, evaluated=False):
    if evaluated:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        eobj = obj.evaluated_get(depsgraph)
        mesh = eobj.to_mesh()
        mat = eobj.matrix_world
        verts = [tuple(rig.matrix_world.inverted() @ mat @ v.co) for v in mesh.vertices]
        eobj.to_mesh_clear()
        return verts
    inv = rig.matrix_world.inverted()
    return [tuple(inv @ obj.matrix_world @ v.co) for v in obj.data.vertices]


def _bounds(verts):
    arr = np.asarray(verts, dtype=np.float64)
    return arr.min(axis=0), arr.max(axis=0)


def _assert(condition, message):
    if not condition:
        raise AssertionError(message)


def _check_mesh(name, obj):
    arr = np.array([tuple(v.co) for v in obj.data.vertices], dtype=np.float64)
    _assert(np.isfinite(arr).all(), f"{name}: NaN/Inf vertex")
    obj.data.calc_loop_triangles()
    min_area = float("inf")
    for tri in obj.data.loop_triangles:
        a, b, c = (obj.data.vertices[i].co for i in tri.vertices)
        area = (b - a).cross(c - a).length * 0.5
        min_area = min(min_area, area)
    _assert(min_area > 1.0e-13, f"{name}: degenerate triangle area={min_area}")
    return min_area


def _evaluated_world_mesh(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    verts = [evaluated.matrix_world @ v.co for v in mesh.vertices]
    faces = [tuple(poly.vertices) for poly in mesh.polygons]
    evaluated.to_mesh_clear()
    return verts, faces


def _nearest_vertex_distance(point, verts):
    tree = KDTree(len(verts))
    for index, vert in enumerate(verts):
        tree.insert(vert, index)
    tree.balance()
    return float(tree.find(point)[2])


def _mesh_surface_distance(verts_a, faces_a, verts_b, faces_b):
    tree_a = BVHTree.FromPolygons(verts_a, faces_a, all_triangles=False)
    tree_b = BVHTree.FromPolygons(verts_b, faces_b, all_triangles=False)
    if tree_a.overlap(tree_b):
        return 0.0
    return float(min(
        [tree_b.find_nearest(vert)[3] for vert in verts_a]
        + [tree_a.find_nearest(vert)[3] for vert in verts_b]
    ))


def _validate_step_attachments(step_rig):
    """用 depsgraph 实测压扁/拉伸时手-臂-身、脚-身的连续贴合。"""
    body_pb = step_rig.pose.bones["Body"]
    arm_l_pb = step_rig.pose.bones["Arm_L"]
    arm_r_pb = step_rig.pose.bones["Arm_R"]
    saved = (body_pb.scale.copy(), arm_l_pb.rotation_euler.copy(), arm_r_pb.rotation_euler.copy())
    report = {}
    try:
        for label, body_scale in (
            ("breath", (1.08, 0.86, 1.08)),
            ("squash", (1.44, 0.46, 1.44)),
            ("squash_max", (1.45, 0.46, 1.45)),
            ("stretch", (0.82, 1.38, 0.82)),
        ):
            body_pb.scale = body_scale
            arm_l_pb.rotation_euler = (-0.72, 0.0, 0.98)
            arm_r_pb.rotation_euler = (-0.72, 0.0, -0.98)
            bpy.context.view_layer.update()
            body_verts, body_faces = _evaluated_world_mesh(bpy.data.objects["Step_Body"])
            _assert(
                np.isfinite(np.asarray(body_verts, dtype=np.float64)).all(),
                f"{label} Step_Body contains NaN/Inf after non-uniform scale",
            )
            report[label] = {}
            for suffix in ("L", "R"):
                arm_verts, arm_faces = _evaluated_world_mesh(bpy.data.objects[f"Step_Arm_{suffix}"])
                hand_verts, _ = _evaluated_world_mesh(bpy.data.objects[f"Step_Hand_{suffix}"])
                foot_verts, foot_faces = _evaluated_world_mesh(bpy.data.objects[f"Step_Foot_{suffix}"])
                _assert(
                    np.isfinite(np.asarray(arm_verts + hand_verts + foot_verts, dtype=np.float64)).all(),
                    f"{label} Step_{suffix} limbs contain NaN/Inf after non-uniform scale",
                )
                hand_center = sum(hand_verts, Vector()) / len(hand_verts)
                hand_to_arm = _nearest_vertex_distance(hand_center, arm_verts)
                arm_to_body = _mesh_surface_distance(arm_verts, arm_faces, body_verts, body_faces)
                foot_to_body = _mesh_surface_distance(foot_verts, foot_faces, body_verts, body_faces)
                foot_local = _local_vertices(bpy.data.objects[f"Step_Foot_{suffix}"], step_rig, evaluated=True)
                sole_z = min(vert[2] for vert in foot_local)
                _assert(hand_to_arm < 0.008, f"{label} Step_Hand_{suffix} detached from arm: {hand_to_arm:.6f}m")
                _assert(arm_to_body < 0.008, f"{label} Step_Arm_{suffix} detached from body: {arm_to_body:.6f}m")
                _assert(foot_to_body < 0.008, f"{label} Step_Foot_{suffix} detached from body: {foot_to_body:.6f}m")
                _assert(abs(sole_z) < 2.0e-5, f"{label} Step_Foot_{suffix} sole_z={sole_z:.6f}")
                report[label][suffix] = {
                    "hand_center_to_arm_vertex_m": hand_to_arm,
                    "arm_to_body_surface_m": arm_to_body,
                    "foot_to_body_surface_m": foot_to_body,
                    "foot_sole_local_z_m": float(sole_z),
                }
    finally:
        body_pb.scale, arm_l_pb.rotation_euler, arm_r_pb.rotation_euler = saved
        bpy.context.view_layer.update()
    return report


def _validate_whale_rider_clearance(assets):
    """实测团子脚底贴合宽背垫，并与前移圣诞帽保持零穿模。"""
    whale_rig, step_rig = assets["whale_rig"], assets["step_rig"]
    offset = Vector(_DS_RIDER_OFFSET)
    body_obj = bpy.data.objects["DS_Body"]
    body_verts = _local_vertices(body_obj, whale_rig)
    body_faces = [tuple(poly.vertices) for poly in body_obj.data.polygons]
    hat_objects = [bpy.data.objects[name] for name in ("DS_HatCone", "DS_HatFurRim", "DS_HatPom")]
    hat_meshes = []
    for obj in hat_objects:
        hat_meshes.append((
            _local_vertices(obj, whale_rig),
            [tuple(poly.vertices) for poly in obj.data.polygons],
        ))

    report = {"feet_to_back": {}, "feet_to_hat": {}, "body_to_hat": None}
    for suffix in ("L", "R"):
        foot_obj = bpy.data.objects[f"Step_Foot_{suffix}"]
        foot_verts = [offset + Vector(co) for co in _local_vertices(foot_obj, step_rig)]
        foot_faces = [tuple(poly.vertices) for poly in foot_obj.data.polygons]
        back_gap = _mesh_surface_distance(foot_verts, foot_faces, body_verts, body_faces)
        _assert(back_gap > 1.0e-6, f"Ride Step_Foot_{suffix} intersects whale back: {back_gap:.6f}m")
        _assert(back_gap < 0.012, f"Ride Step_Foot_{suffix} floats above back: {back_gap:.6f}m")
        hat_gap = min(_mesh_surface_distance(foot_verts, foot_faces, hv, hf) for hv, hf in hat_meshes)
        _assert(hat_gap > 5.0e-4, f"Ride Step_Foot_{suffix} intersects hat: {hat_gap:.6f}m")
        report["feet_to_back"][suffix] = float(back_gap)
        report["feet_to_hat"][suffix] = float(hat_gap)

    step_body_obj = bpy.data.objects["Step_Body"]
    step_body_verts = [offset + Vector(co) for co in _local_vertices(step_body_obj, step_rig)]
    step_body_faces = [tuple(poly.vertices) for poly in step_body_obj.data.polygons]
    body_hat_gap = min(_mesh_surface_distance(step_body_verts, step_body_faces, hv, hf) for hv, hf in hat_meshes)
    _assert(body_hat_gap > 5.0e-4, f"Ride Step_Body intersects hat: {body_hat_gap:.6f}m")
    report["body_to_hat"] = float(body_hat_gap)

    cushion_tops = [
        co for co in body_verts
        if abs(co[0]) < 1.0e-6 and _DS_CUSHION_Y_RANGE[0] <= co[1] <= _DS_CUSHION_Y_RANGE[1] and co[2] > 0.13
    ]
    _assert(len(cushion_tops) >= 8, f"Whale cushion too short: {len(cushion_tops)} rings")
    cushion_min = min(co[2] for co in cushion_tops)
    cushion_max = max(co[2] for co in cushion_tops)
    _assert(cushion_max - cushion_min < 0.045, f"Whale back slope too steep: {cushion_max - cushion_min:.6f}m")
    hat_verts = [co for hv, _ in hat_meshes for co in hv]
    _assert(max(co[1] for co in hat_verts) < 0.010, "Whale hat intrudes into rear cushion")
    report["cushion_rings"] = len(cushion_tops)
    report["cushion_top_z"] = float(cushion_max)
    report["hat_max_y"] = float(max(co[1] for co in hat_verts))
    report["rider_offset_local"] = list(_DS_RIDER_OFFSET)
    return report


def _validate_whale_face_projection(assets):
    """用实际 BVH 验证眼睛、腮红与嘴巴贴在身体表面外侧，并锁定 q**0.44 根方程。"""
    whale_rig = assets["whale_rig"]
    body = bpy.data.objects["DS_Body"]
    face = bpy.data.objects["DS_FaceDecal"]
    body_verts = _local_vertices(body, whale_rig)
    face_verts = _local_vertices(face, whale_rig)
    body_bvh = BVHTree.FromPolygons(body_verts, [tuple(p.vertices) for p in body.data.polygons], all_triangles=False)
    face_bvh = BVHTree.FromPolygons(face_verts, [tuple(p.vertices) for p in face.data.polygons], all_triangles=False)
    samples = {
        "eye_L": (0.27, 0.665),
        "eye_R": (0.73, 0.665),
        "blush_L": (0.14, 0.40),
        "blush_R": (0.86, 0.40),
        "smile": (0.50, 0.255),
    }
    report = {}
    for label, (u, v) in samples.items():
        z = 0.064 + 0.078 * v
        width_scale = 1.0 - 0.14 * float(_smoothstep(0.118, 0.142, z))
        x = (u - 0.5) * 0.132 * width_scale
        origin = Vector((x, -0.5, z))
        direction = Vector((0.0, 1.0, 0.0))
        body_hit, _, _, body_dist = body_bvh.ray_cast(origin, direction, 1.0)
        face_hit, _, _, face_dist = face_bvh.ray_cast(origin, direction, 1.0)
        _assert(body_hit is not None, f"{label}: body projection ray missed")
        _assert(face_hit is not None, f"{label}: face decal ray missed")
        root_error = abs(float(body_hit.y) - _whale_front_y(x, z))
        _assert(root_error < 1.5e-4, f"{label}: front root equation mismatch={root_error:.8f}")
        nearest, normal, _, clearance = body_bvh.find_nearest(face_hit)
        outward = float((face_hit - nearest).dot(normal))
        _assert(clearance > 5.0e-5 and outward > 0.0,
                f"{label}: decal buried in body clearance={clearance:.8f} outward={outward:.8f}")
        _assert(face_dist < body_dist, f"{label}: decal is behind body surface")
        report[label] = {
            "surface_clearance_m": float(clearance),
            "front_root_error_m": root_error,
            "decal_in_front": True,
        }
    sample_report = dict(report)
    report["min_surface_clearance_m"] = min(item["surface_clearance_m"] for item in sample_report.values())
    report["max_front_root_error_m"] = max(item["front_root_error_m"] for item in sample_report.values())
    return report


def _validate_whale_surface_continuity(assets):
    """验证低位尾柄、共用剖面、单一尾鳍与统一材质，杜绝旧版拼接回归。"""
    whale_rig = assets["whale_rig"]
    body = bpy.data.objects["DS_Body"]
    stem = bpy.data.objects["DS_TailStem"]
    fluke = bpy.data.objects["DS_TailFluke"]
    fins = (bpy.data.objects["DS_Fin_L"], bpy.data.objects["DS_Fin_R"])
    surfaces = (body, stem, fluke) + fins
    body_mat = body.data.materials[0]
    for obj in surfaces:
        _assert(len(obj.data.materials) == 1 and obj.data.materials[0] == body_mat,
                f"{obj.name}: whale surface material seam")
    _assert(not any(name in bpy.data.objects for name in ("DS_FlukeLobe_L", "DS_FlukeLobe_R", "DS_FlukeBridge")),
            "Legacy three-part fluke objects found")
    _assert(fluke.get("fluke_style") == "single_parametric_crescent_loft", "Fluke is not a single parametric loft")

    join_rx, join_rz, join_cz = _whale_profile(_DS_TAIL_JOIN_Y)
    eps = 1.0e-5
    join_point = np.asarray(_whale_profile(_DS_TAIL_JOIN_Y))
    left_tangent = (join_point - np.asarray(_whale_profile(_DS_TAIL_JOIN_Y - eps))) / eps
    right_tangent = (np.asarray(_whale_tail_outer_profile(_DS_TAIL_JOIN_Y + eps)) - join_point) / eps
    _assert(np.allclose(left_tangent, right_tangent, atol=2.0e-3),
            "Tail join tangent mismatch")
    body_ring = [v.co for v in body.data.vertices if abs(v.co.y - _DS_TAIL_JOIN_Y) < 1.0e-6]
    stem_ring = [v.co for v in stem.data.vertices if abs(v.co.y - _DS_TAIL_JOIN_Y) < 1.0e-6]
    _assert(len(body_ring) == 96 and len(stem_ring) == 48, "Tail join rings missing")
    for ring in (body_ring, stem_ring):
        _assert(abs(max(v.x for v in ring) - join_rx) < 1.0e-6, "Tail join radius X mismatch")
        _assert(abs(max(v.z for v in ring) - (join_cz + join_rz)) < 1.0e-6, "Tail join radius Z mismatch")
        _assert(abs(min(v.z for v in ring) - (join_cz - join_rz)) < 1.0e-6, "Tail join radius Z mismatch")
    _assert(join_cz < 0.075, f"Tail join grows from high back: cz={join_cz:.6f}")
    cushion_top = _whale_profile(0.0)[2] + _whale_profile(0.0)[1]
    _assert(join_cz + join_rz < cushion_top - 0.045, "Rear back does not taper below cushion")
    tip_rx, tip_rz, tip_cz = _whale_profile(_DS_TAIL_TIP_Y)
    _assert(0.016 <= tip_rx <= 0.018, f"Tail tip radius={tip_rx:.6f}")

    fluke_verts = _local_vertices(fluke, whale_rig)
    fmin, fmax = _bounds(fluke_verts)
    span = float(fmax[0] - fmin[0])
    center_z = [co[2] for co in fluke_verts if abs(co[0]) < 1.0e-7]
    edge_z = [co[2] for co in fluke_verts if abs(abs(co[0]) - _DS_FLUKE_SPAN * 0.5) < 1.0e-7]
    center_thickness = max(center_z) - min(center_z)
    edge_thickness = max(edge_z) - min(edge_z)
    _assert(0.130 <= span <= 0.148, f"Fluke span={span:.6f}")
    _assert(0.013 <= center_thickness <= 0.015, f"Fluke keel thickness={center_thickness:.6f}")
    _assert(0.0025 <= edge_thickness <= 0.0035, f"Fluke edge thickness={edge_thickness:.6f}")
    _assert(float(fmax[1] - fmin[1]) >= 0.030, "Fluke chord too shallow")

    fin = fins[0]
    fin_verts = _local_vertices(fin, whale_rig)
    fin_tip_x = max(co[0] for co in fin_verts)
    root_ring = [co for co in fin_verts if abs(co[0] - 0.096) < 1.0e-6]
    _assert(len(root_ring) == 48, "Rounded fin root ring missing")
    root_chord = max(co[1] for co in root_ring) - min(co[1] for co in root_ring)
    root_thickness = max(co[2] for co in root_ring) - min(co[2] for co in root_ring)
    rx, rz, cz = _whale_profile(-0.032)
    sin_abs = abs((0.044 - cz) / rz) ** (1.0 / 0.88)
    body_side_x = rx * math.sqrt(max(0.0, 1.0 - sin_abs * sin_abs))
    outreach = fin_tip_x - body_side_x
    _assert(abs(fin_tip_x - 0.139) < 1.0e-6, f"Fin tip x={fin_tip_x:.6f}")
    _assert(0.035 <= outreach <= 0.045, f"Fin outreach={outreach:.6f}")
    _assert(0.040 <= root_chord <= 0.055, f"Fin root chord={root_chord:.6f}")
    _assert(0.012 <= root_thickness <= 0.017, f"Fin root thickness={root_thickness:.6f}")

    for obj in (body, stem, fluke):
        _assert(tuple(obj.get("rider_offset_local", ())) == tuple(_DS_RIDER_OFFSET), f"{obj.name}: rider metadata mismatch")
        _assert(tuple(obj.get("cushion_y_range", ())) == tuple(_DS_CUSHION_Y_RANGE), f"{obj.name}: cushion metadata mismatch")
    _assert(tuple(whale_rig.get("rider_offset_local", ())) == tuple(_DS_RIDER_OFFSET), "Rig rider metadata mismatch")
    _assert(tuple(whale_rig.get("cushion_y_range", ())) == tuple(_DS_CUSHION_Y_RANGE), "Rig cushion metadata mismatch")
    texcoord = body_mat.node_tree.nodes.get("WhaleRigLocalCoordinates")
    _assert(texcoord is not None and texcoord.object == whale_rig, "Whale material is not using shared rig-local coordinates")
    return {
        "tail_join_y_m": _DS_TAIL_JOIN_Y,
        "tail_join_center_z_m": float(join_cz),
        "tail_join_radius_x_m": float(join_rx),
        "tail_join_radius_z_m": float(join_rz),
        "tail_tip_radius_m": float(tip_rx),
        "fluke_span_m": span,
        "fluke_center_thickness_m": float(center_thickness),
        "fluke_edge_thickness_m": float(edge_thickness),
        "fin_outreach_m": float(outreach),
        "fin_root_chord_m": float(root_chord),
        "fin_root_thickness_m": float(root_thickness),
        "shared_material": body_mat.name,
        "legacy_fluke_parts": 0,
    }


def _validate_soft_materials():
    expected = {
        "Step_SoftMintVinyl": (0.21, 0.56, 0.028, (0.48, 0.92, 0.86), 0.58, 0.12),
        "DS_CobaltBodyWithBelly": (0.18, 0.34, 0.022, (0.28, 0.52, 0.96), 0.56, 0.10),
        "DS_CobaltSoftVinyl": (0.18, 0.34, 0.022, (0.28, 0.52, 0.96), 0.56, 0.10),
    }
    report = {}
    for name, values in expected.items():
        mat = bpy.data.materials[name]
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        roughness, subsurface, subsurface_scale, subsurface_radius, coat, coat_roughness = values
        _assert(abs(bsdf.inputs["Roughness"].default_value - roughness) < 1.0e-6, f"{name}: Roughness mismatch")
        _assert(abs(bsdf.inputs["Subsurface Weight"].default_value - subsurface) < 1.0e-6, f"{name}: Subsurface Weight mismatch")
        _assert(abs(bsdf.inputs["Subsurface Scale"].default_value - subsurface_scale) < 1.0e-6, f"{name}: Subsurface Scale mismatch")
        _assert(all(abs(a - b) < 1.0e-6 for a, b in zip(bsdf.inputs["Subsurface Radius"].default_value, subsurface_radius)), f"{name}: Subsurface Radius mismatch")
        _assert(abs(bsdf.inputs["Coat Weight"].default_value - coat) < 1.0e-6, f"{name}: Coat Weight mismatch")
        _assert(abs(bsdf.inputs["Coat Roughness"].default_value - coat_roughness) < 1.0e-6, f"{name}: Coat Roughness mismatch")
        bump = mat.node_tree.nodes.get("MicroVinylBump")
        _assert(bump is not None, f"{name}: MicroVinylBump missing")
        _assert(abs(bump.inputs["Strength"].default_value - 0.012) < 1.0e-6, f"{name}: MicroVinyl bump mismatch")
        report[name] = {
            "roughness": roughness,
            "subsurface_weight": subsurface,
            "subsurface_scale": subsurface_scale,
            "subsurface_radius": subsurface_radius,
            "coat_weight": coat,
            "coat_roughness": coat_roughness,
            "micro_bump_strength": 0.012,
        }
    return report


def _validate_assets(assets):
    step_rig, whale_rig = assets["step_rig"], assets["whale_rig"]
    _assert(set(b.name for b in step_rig.data.bones) == set(SPEC.STEP_BLOB["bones"]), "Step bone contract mismatch")
    _assert(set(b.name for b in whale_rig.data.bones) == set(SPEC.DS_WHALE["bones"]), "Whale bone contract mismatch")
    _assert(len(step_rig.data.bones) == 12 and len(whale_rig.data.bones) == 8, "Bone count mismatch")
    average_scale_bones = {
        "step": ("Arm_L", "Arm_R", "Hand_L", "Hand_R", "Tear_L", "Sparkle_L", "Sparkle_R"),
        "whale": ("Fin_L", "Fin_R", "HatBase", "HatTip"),
    }
    for label, rig in (("step", step_rig), ("whale", whale_rig)):
        for bone_name in average_scale_bones[label]:
            _assert(
                rig.data.bones[bone_name].inherit_scale == "AVERAGE",
                f"{rig.name}/{bone_name}: inherit_scale != AVERAGE",
            )
    for rig in (step_rig, whale_rig):
        for pb in rig.pose.bones:
            _assert(pb.rotation_mode == "XYZ", f"{pb.name}: rotation mode != XYZ")
        for pb in rig.pose.bones:
            _assert(all(c.type != "STRETCH_TO" for c in pb.constraints), f"{pb.name}: STRETCH_TO found")
    _assert(not step_rig.animation_data or not step_rig.animation_data.drivers, "Step Python driver found")
    _assert(not whale_rig.animation_data or not whale_rig.animation_data.drivers, "Whale Python driver found")
    for obj in bpy.data.objects:
        _assert(not obj.animation_data or not obj.animation_data.drivers, f"{obj.name}: Python driver found")
    for mat in bpy.data.materials:
        if mat.node_tree is not None:
            _assert(not mat.node_tree.animation_data or not mat.node_tree.animation_data.drivers, f"{mat.name}: Python driver found")

    bpy.context.view_layer.update()
    step_main = [o for o in assets["step_meshes"] if o.name in ("Step_Body", "Step_Foot_L", "Step_Foot_R")]
    sv = []
    for obj in step_main:
        sv.extend(_local_vertices(obj, step_rig))
    smin, smax = _bounds(sv)
    _assert(abs(float(smin[2])) < 2e-5, f"Step sole min_z={smin[2]}")
    _assert(abs(float(smax[2]) - SPEC.STEP_BLOB["height"]) < 2e-5, f"Step top max_z={smax[2]}")
    _assert(abs(float(smax[0] - smin[0]) - SPEC.STEP_BLOB["width"]) < 3e-4, "Step width contract mismatch")
    body_verts = _local_vertices(bpy.data.objects["Step_Body"], step_rig)
    bmin, bmax = _bounds(body_verts)
    _assert(abs(float(bmax[1] - bmin[1]) - SPEC.STEP_BLOB["depth"]) < 3e-4, "Step depth contract mismatch")

    logos = sorted([o for o in assets["step_meshes"] if o.name.startswith("Step_Logo_")], key=lambda o: o.name)
    _assert(len(logos) == 5, f"Logo count={len(logos)}")
    grid = sorted((int(o["logo_col"]), int(o["logo_row"])) for o in logos)
    _assert(grid == sorted(SPEC.STEP_BLOB["logo_squares"]), f"Logo grid mismatch: {grid}")

    whale_main = [o for o in assets["whale_meshes"] if o.name in ("DS_Body", "DS_Fin_L", "DS_Fin_R", "DS_HatCone", "DS_HatFurRim", "DS_HatPom", "DS_TailStem", "DS_TailFluke")]
    wv = []
    for obj in whale_main:
        wv.extend(_local_vertices(obj, whale_rig))
    wmin, wmax = _bounds(wv)
    wb = _bounds(_local_vertices(bpy.data.objects["DS_Body"], whale_rig))
    _assert(abs(float(wmin[2])) < 3e-5, f"Whale belly min_z={wmin[2]}")
    _assert(0.165 <= float(wb[1][2]) <= 0.175, f"Whale body height={wb[1][2]}")
    _assert(abs(float(wb[1][2]) - _DS_BODY_HEIGHT) < 5e-4, "Whale body height mismatch")
    _assert(0.240 <= float(wmax[2]) <= 0.280, f"Whale total height={wmax[2]}")
    _assert(abs(float(wmax[2]) - _DS_TOTAL_HEIGHT) < 1.0e-3, f"Whale total height={wmax[2]}")
    whale_length = float(wmax[1] - wmin[1])
    _assert(0.280 <= whale_length <= 0.320, f"Whale length={whale_length}")
    _assert(abs(whale_length - _DS_TOTAL_LENGTH) < 2.0e-3, f"Whale length={whale_length}")
    width_verts = []
    for obj in assets["whale_meshes"]:
        if obj.name in ("DS_Body", "DS_Fin_L", "DS_Fin_R"):
            width_verts.extend(_local_vertices(obj, whale_rig))
    wwmin, wwmax = _bounds(width_verts)
    whale_width = float(wwmax[0] - wwmin[0])
    _assert(0.274 <= whale_width <= 0.286, f"Whale body/fin width={whale_width}")
    _assert(abs(whale_width - 0.280) < 3.0e-3, f"Whale body/fin width={whale_width}")
    _assert(abs(float(wb[1][0] - wb[0][0]) - _DS_BODY_WIDTH) < 3.0e-4, "Whale torso width mismatch")
    hat_base = whale_rig.data.bones["HatBase"]
    _assert(abs(hat_base.head_local.y + 0.045) < 1.0e-6 and abs(hat_base.head_local.z - 0.145) < 1.0e-6, "Whale HatBase mismatch")

    min_area = float("inf")
    for obj in assets["step_meshes"] + assets["whale_meshes"]:
        min_area = min(min_area, _check_mesh(obj.name, obj))
    images = [img for img in bpy.data.images if img.name.startswith(("Step_Expr_", "Step_Blush_", "DS_Expr_"))]
    _assert(len(images) == 17, f"Expected 17 packed expression textures, got {len(images)}")
    for img in images:
        _assert(img.packed_file is not None, f"Texture not packed: {img.name}")
        _assert(img.size[0] >= 1024 and img.size[1] >= 1024, f"Texture too small: {img.name}")

    attachment_report = _validate_step_attachments(step_rig)
    rider_report = _validate_whale_rider_clearance(assets)
    whale_face_report = _validate_whale_face_projection(assets)
    whale_surface_report = _validate_whale_surface_continuity(assets)
    material_report = _validate_soft_materials()

    # API 打点回归。
    for i in range(5):
        set_step_expression(assets, 10 + i, i, blink=0.0 if i % 2 == 0 else 1.0, blush=0.7)
    for i in range(3):
        set_whale_expression(assets, 30 + i, i, blink=0.0, aura=1.0 if i == 1 else 0.0)
    palms = pose_step_hug_badge(step_rig, 50)
    _assert(all(np.isfinite(list(p)).all() for p in palms.values()), "Hug palms contain NaN")
    pose_whale_wag_tail(whale_rig, 60, phase=1.1, amp=0.55)
    bpy.context.view_layer.update()
    for obj in (bpy.data.objects["DS_TailStem"], bpy.data.objects["DS_TailFluke"]):
        ev = _local_vertices(obj, whale_rig, evaluated=True)
        _assert(np.isfinite(np.asarray(ev)).all(), f"{obj.name}: NaN after tail wag")

    # 清空回归关键帧，避免污染验收渲染。
    step_rig.animation_data_clear()
    whale_rig.animation_data_clear()
    for node in assets["nodes"].values():
        node.id_data.animation_data_clear()
    assets["nodes"]["step_expr"].outputs[0].default_value = 2.0
    assets["nodes"]["step_blink"].outputs[0].default_value = 0.0
    assets["nodes"]["step_blush"].outputs[0].default_value = 0.7
    assets["nodes"]["whale_expr"].outputs[0].default_value = 0.0
    assets["nodes"]["whale_blink"].outputs[0].default_value = 0.0
    assets["nodes"]["whale_aura"].outputs[0].default_value = 0.0
    for rig in (step_rig, whale_rig):
        for pb in rig.pose.bones:
            pb.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    return {
        "step_bones": 12, "whale_bones": 8,
        "step_bounds_local": {"min": smin.tolist(), "max": smax.tolist()},
        "step_body_depth": float(bmax[1] - bmin[1]),
        "logo_grid": grid,
        "whale_bounds_local": {"min": wmin.tolist(), "max": wmax.tolist()},
        "whale_body_width": float(wb[1][0] - wb[0][0]),
        "whale_total_width": whale_width,
        "whale_total_length": whale_length,
        "whale_total_height": float(wmax[2]),
        "whale_body_height": float(wb[1][2]),
        "rider_clearance": rider_report,
        "whale_face_projection": whale_face_report,
        "whale_surface_continuity": whale_surface_report,
        "packed_textures": len(images),
        "attachment_checks": attachment_report,
        "soft_materials": material_report,
        "min_triangle_area": min_area,
        "hug_palms_world": palms,
        "tail_wag_nan": False,
        "constraints_stretch_to": 0,
        "python_drivers": 0,
        "inherit_scale_average": {label: list(names) for label, names in average_scale_bones.items()},
    }


# ---------------------------------------------------------------------------
#  CPU 验收渲染
# ---------------------------------------------------------------------------

def _cpu_render_setup(scene):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "NONE"
    except Exception:
        pass
    scene.cycles.samples = 8
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.max_bounces = 8
    scene.cycles.transmission_bounces = 8
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.0
    scene.render.use_file_extension = True


def _studio(scene, col):
    # 清空默认物体，仅保留两位主角。
    for obj in list(bpy.data.objects):
        if obj.name not in {o.name for o in col.objects}:
            bpy.data.objects.remove(obj, do_unlink=True)
    world = bpy.data.worlds.new("StepDuo_StudioWorld")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = _linear_rgba("#D9E3EA")
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.16
    scene.world = world

    floor_mat = bpy.data.materials.new("Studio_WarmFloor")
    floor_mat.use_nodes = True
    floor_mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = _linear_rgba("#E9E2D8")
    floor_mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.82
    bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0.0, 0.0, -0.0008))
    floor = bpy.context.object
    floor.name = "Studio_Ground"
    floor.data.materials.append(floor_mat)

    def area(name, loc, energy, size, color):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = energy
        data.shape = "DISK"
        data.size = size
        data.color = _hex_rgb(color)
        obj = bpy.data.objects.new(name, data)
        col.objects.link(obj)
        obj.location = loc
        obj.rotation_euler = (Vector((0.0, 0.0, 0.10)) - obj.location).to_track_quat("-Z", "Y").to_euler()

    area("Key_Softbox", (-0.42, -0.55, 0.72), 2.5, 0.65, "#FFF1DC")
    area("Fill_Softbox", (0.55, -0.30, 0.42), 1.2, 0.55, "#DCE9FF")
    area("Rim_Softbox", (0.10, 0.48, 0.62), 1.8, 0.45, "#FFE3C2")

    cam_data = bpy.data.cameras.new("Acceptance_Camera")
    cam = bpy.data.objects.new("Acceptance_Camera", cam_data)
    col.objects.link(cam)
    cam_data.type = "ORTHO"
    cam_data.lens = 55
    cam_data.clip_start = 0.01
    cam_data.clip_end = 20.0
    scene.camera = cam

    label_mat = bpy.data.materials.new("Acceptance_Label")
    label_mat.use_nodes = True
    nt = label_mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = _linear_rgba("#243447")
    emit.inputs["Strength"].default_value = 1.0
    nt.links.new(emit.outputs[0], out.inputs["Surface"])
    text_data = bpy.data.curves.new("Acceptance_LabelFont", "FONT")
    text_data.size = 0.015
    text_data.align_x = "LEFT"
    text_data.align_y = "TOP"
    text_obj = bpy.data.objects.new("Acceptance_Label", text_data)
    col.objects.link(text_obj)
    text_obj.parent = cam
    text_obj.data.materials.append(label_mat)
    text_obj.visible_shadow = False
    return cam, text_obj


def _set_camera(cam, target, width, distance=0.85, elevation=0.10):
    target = Vector(target)
    cam.location = target + Vector((0.0, -distance, elevation))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = width
    bpy.context.view_layer.update()


def _set_label(text_obj, cam, text, width):
    # 竖幅渲染下 Blender 的 ortho_scale 是高度；实际视野宽度需按画幅换算。
    height = width
    view_width = width * 480.0 / 600.0
    text_obj.data.body = text
    text_obj.location = (-view_width * 0.5 + view_width * 0.045, height * 0.5 - height * 0.055, -0.30)
    text_obj.data.size = height * 0.038
    text_obj.data.space_character = 1.05


def _visibility(assets, which):
    for key in ("step_meshes", "whale_meshes"):
        visible = which == "both" or key == which
        for obj in assets[key]:
            obj.hide_render = not visible
    assets["step_rig"].hide_render = which not in ("step_meshes", "both")
    assets["whale_rig"].hide_render = which not in ("whale_meshes", "both")


def _reset_rig(rig):
    rig.animation_data_clear()
    rig.location = (0.0, 0.0, 0.0)
    rig.rotation_euler = (0.0, 0.0, 0.0)
    for pb in rig.pose.bones:
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)


def _render_panel(scene, cam, label, text, width=0.31, target=(0.0, 0.0, 0.115), distance=0.85, elevation=0.10):
    _set_camera(cam, target, width, distance, elevation)
    _set_label(label, cam, text, width)
    scene.render.resolution_x = 480
    scene.render.resolution_y = 600
    fd, tmp_path = tempfile.mkstemp(prefix="step_duo_panel_", suffix=".png")
    os.close(fd)
    scene.render.filepath = tmp_path
    bpy.ops.render.render(write_still=True)
    panel_img = bpy.data.images.load(tmp_path, check_existing=False)
    arr = np.empty(480 * 600 * 4, dtype=np.float32)
    panel_img.pixels.foreach_get(arr)
    bpy.data.images.remove(panel_img)
    os.unlink(tmp_path)
    scene.render.filepath = ""
    return arr.reshape(600, 480, 4).copy()


def _sheet(panels, columns, path, scene, center_last=False):
    pw, ph, margin = 480, 600, 18
    rows = int(math.ceil(len(panels) / columns))
    width = columns * pw + (columns + 1) * margin
    height = rows * ph + (rows + 1) * margin
    canvas = np.ones((height, width, 4), dtype=np.float32)
    canvas[..., :3] = _srgb_to_linear(_hex_rgb("#F3EEE7"))
    for i, panel in enumerate(panels):
        r, c = divmod(i, columns)
        if center_last and i == len(panels) - 1 and len(panels) % columns:
            c = columns // 2
        y0 = height - margin - ph - r * (ph + margin)
        x0 = margin + c * (pw + margin)
        canvas[y0:y0 + ph, x0:x0 + pw] = panel
    out = bpy.data.images.new(os.path.basename(path), width=width, height=height, alpha=True, float_buffer=True)
    out.colorspace_settings.name = "Linear Rec.709"
    out.pixels.foreach_set(np.ascontiguousarray(canvas, dtype=np.float32).reshape(-1))
    out.update()
    # 子面板已经按 AgX 输出为 PNG；合成阶段用 Standard 直通，避免二次 AgX 洗白。
    old_view = scene.view_settings.view_transform
    old_look = scene.view_settings.look
    old_exposure = scene.view_settings.exposure
    old_gamma = scene.view_settings.gamma
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    out.save_render(path, scene=scene)
    scene.view_settings.view_transform = old_view
    scene.view_settings.look = old_look
    scene.view_settings.exposure = old_exposure
    scene.view_settings.gamma = old_gamma
    return {"path": path, "width": width, "height": height, "panels": len(panels)}


def _render_acceptance(scene, assets):
    col = assets["collection"]
    cam, label = _studio(scene, col)
    _cpu_render_setup(scene)
    _reset_rig(assets["step_rig"])
    _reset_rig(assets["whale_rig"])

    # Turnaround：团子四视图、大肥鱼四视图、抱徽章与三视图骑乘验收。
    panels = []
    _visibility(assets, "step_meshes")
    for yaw, name in ((0.0, "FRONT"), (math.pi / 4, "45 DEG"), (math.pi / 2, "SIDE"), (math.pi, "BACK")):
        assets["step_rig"].rotation_euler.z = yaw
        panels.append(_render_panel(scene, cam, label, f"STEP BLOB / {name}", width=0.31, target=(0, 0, 0.118)))
    _visibility(assets, "whale_meshes")
    whale_views = (
        (0.0, "FRONT", 0.37, 0.085, 0.020),
        (math.pi / 4.0, "FRONT 45 DEG", 0.40, 0.090, 0.030),
        (math.pi / 2.0, "SIDE", 0.40, 0.075, 0.040),
        (3.0 * math.pi / 4.0, "REAR 45 DEG", 0.40, 0.110, 0.040),
        (math.pi, "BACK", 0.37, 0.090, 0.030),
    )
    for yaw, name, width, elevation, target_y in whale_views:
        assets["whale_rig"].rotation_euler.z = yaw
        panels.append(_render_panel(
            scene, cam, label, f"DEEPSEEK / {name}", width=width,
            target=(0.0, target_y, 0.125), elevation=elevation,
        ))

    _visibility(assets, "step_meshes")
    assets["step_rig"].rotation_euler.z = 0.0
    pose_step_hug_badge(assets["step_rig"], frame=1)
    gold = _principled_material("Acceptance_GoldPlaceholder", "#FFC95C", 0.22, metallic=0.82, coat=0.25)
    badge_local = tuple(assets["step_rig"].get("hug_badge_demo_local", SPEC.STEP_BLOB["hug_badge_local"]))
    badge = _ellipsoid("Acceptance_GoldBadgeSphere", badge_local, (0.0675, 0.012, 0.0675), col, gold, segments=64, rings=32)
    badge.parent = assets["step_rig"]
    panels.append(_render_panel(scene, cam, label, "STEP BLOB / HUG BADGE TEST", width=0.34, target=(0, -0.035, 0.120), elevation=0.08))
    bpy.data.objects.remove(badge, do_unlink=True)

    # 坐骑验收：团子几何完全不变，只摆到前移圣诞帽后方的宽背垫上。
    _reset_rig(assets["step_rig"])
    _reset_rig(assets["whale_rig"])
    _visibility(assets, "both")
    set_step_expression(assets, 1, 2, blink=0.0, blush=0.85)
    set_whale_expression(assets, 1, 0, blink=0.0, aura=0.12)
    _bone_euler_key(assets["step_rig"], "Arm_L", 1, (-0.28, 0.0, 0.58))
    _bone_euler_key(assets["step_rig"], "Arm_R", 1, (-0.28, 0.0, -0.58))
    _bone_euler_key(assets["step_rig"], "Hand_L", 1, (-0.12, 0.0, 0.12))
    _bone_euler_key(assets["step_rig"], "Hand_R", 1, (-0.12, 0.0, -0.12))
    for yaw, name in ((0.0, "FRONT"), (math.pi / 4, "45 DEG"), (math.pi / 2, "SIDE")):
        assets["whale_rig"].rotation_euler.z = yaw
        bpy.context.view_layer.update()
        assets["step_rig"].location = assets["whale_rig"].matrix_world @ Vector(_DS_RIDER_OFFSET)
        assets["step_rig"].rotation_euler.z = yaw
        panels.append(_render_panel(scene, cam, label, f"STEP + DEEPSEEK / RIDE {name}", width=0.46, target=(0, 0.020, 0.205), elevation=0.070))

    turnaround = _sheet(panels, 4, os.path.join(SPEC.OUTPUT_DIR, "step_duo_turnaround.png"), scene, center_last=True)

    # Expression sheet。
    _reset_rig(assets["step_rig"])
    _reset_rig(assets["whale_rig"])
    expr_panels = []
    _visibility(assets, "step_meshes")
    for i in range(5):
        set_step_expression(assets, 1, i, blink=0.0, blush=0.85)
        tear = bpy.data.objects["Step_Tear_L"]
        tear.scale = (1.0, 1.0, 1.0) if i in (0, 2) else (0.001, 0.001, 0.001)
        for suffix in ("L", "R"):
            star = bpy.data.objects[f"Step_Sparkle_{suffix}"]
            star.scale = (1.0, 1.0, 1.0) if i == 2 else (0.001, 0.001, 0.001)
        expr_panels.append(_render_panel(scene, cam, label, f"STEP / {SPEC.STEP_BLOB['expressions'][i].upper()}", width=0.285, target=(0, -0.01, 0.125), elevation=0.065))
    _visibility(assets, "whale_meshes")
    for i in range(3):
        set_whale_expression(assets, 1, i, blink=0.0, aura=0.0)
        assets["whale_rig"].rotation_euler.z = -0.10 if i == 1 else 0.0
        if i == 1:
            pose_whale_wag_tail(assets["whale_rig"], 1, phase=0.85, amp=0.50)
        expr_panels.append(_render_panel(scene, cam, label, f"DEEPSEEK / {SPEC.DS_WHALE['expressions'][i].upper()}", width=0.34, target=(0, 0.0, 0.125), elevation=0.065))
    expr_sheet = _sheet(expr_panels, 5, os.path.join(SPEC.OUTPUT_DIR, "step_duo_expr_sheet.png"), scene)
    return turnaround, expr_sheet


def _self_test_and_render():
    scene = bpy.context.scene
    scene.name = "STEP_DUO_Acceptance"
    _cpu_render_setup(scene)
    # 重建一个干净场景，保证重复运行结果确定。
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in list(bpy.data.collections):
        if col.name != scene.collection.name:
            bpy.data.collections.remove(col)
    assets = build_step_duo(scene)
    report = _validate_assets(assets)
    report["render_engine"] = scene.render.engine
    report["render_device"] = scene.cycles.device
    report["samples"] = scene.cycles.samples
    report["view_transform"] = scene.view_settings.view_transform
    report["turnaround"], report["expr_sheet"] = _render_acceptance(scene, assets)
    print("STEP_DUO_SELFTEST_OK " + json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    _self_test_and_render()
