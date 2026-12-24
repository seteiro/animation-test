# -*- coding: utf-8 -*-
# ============================================================================
#  mod_festive.py — 《圣诞老人的百年玩具工坊》圣诞装饰模块
#  Blender 4.3 / 纯 CPU 构建 / 全部使用 bpy.data + bmesh（不调用 bpy.ops 建模）
#
#  导出:  build_festive(scene) -> dict   （创建 Collection 'Festive_Decor'）
#
#  内容:
#   1) 客厅右后角巨型圣诞树 (TREE: cx=2.25, cy=2.10, 高 2.55m, 底半径 0.82m)
#      - 红金裙布树座 + 实例化下垂松枝(枝梢薄雪) + 螺旋金珠链
#      - 48 颗金属红/金/祖母绿彩球(实例化) + 88 颗呼吸闪烁暖金小灯珠(1-240 帧)
#      - 树顶立体发光金色八芒星 + 树脚 14 个丝带蝴蝶结礼盒堆
#   2) 壁炉架与墙面装饰 (FIREPLACE: cx=-1.65, cy=2.82, mantel_z=1.28, w=1.65)
#      - 台面垂落常青松枝花环(冬青果+暖金灯珠) + 正上方厚实大门花环(大红蝴蝶结)
#      - 4 只红白毛边圣诞袜 + 5 根高低错落融蜡粗蜡烛(微颤烛火动画+点光)
#      - 2 条天花板木梁→窗框上方的 catenary 暖金小灯串(实例化灯珠)
#   3) 地面: 工作台下方红绿格纹地毯(Z=0.005) + 壁炉旁一筐劈好的原木柴火
#
#  自测:  /Applications/Blender.app/Contents/MacOS/Blender --background --python src/mod_festive.py
#  (可选预览, 纯 CPU 低采样):  FESTIVE_PREVIEW=1 ... --python src/mod_festive.py
# ============================================================================
import bpy
import bmesh
import math
import os
import random
import sys

from mathutils import Vector, Matrix

_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import world_spec as WS  # noqa: E402

COL_NAME = "Festive_Decor"
FRAME_START = 1
FRAME_END = int(getattr(WS, "FRAMES", 240))

TREE = WS.TREE
FP = WS.FIREPLACE
WIN = WS.WINDOW
WB = WS.WORKBENCH
ROOM = WS.ROOM

# ---------------------------------------------------------------- 树体参数
TREE_Z_BOT = 0.56          # 最低一层松枝根部高度（下方露出树干 + 礼盒堆）
TREE_Z_TOP = 2.36          # 松枝顶端（八芒星中心 2.41, 星尖 2.55 = TREE.height）
BOUGH_DROOP = 0.10         # 单位松枝网格自带的相对下垂量
SKIRT_R = 0.92             # 裙布半径（墙 x=3.2 / y=3.2 留 0.03m 余量）
SKIRT_H = 0.030
STAR_R = 0.140
STAR_Z = TREE["height"] - STAR_R

# ---------------------------------------------------------------- 壁炉参数
GAR_R = 0.042              # 花环松枝管半径（真实壁炉台板外挑仅 ~7cm，需自适应）
WREATH_RING = 0.270        # 大花环中心环半径
WREATH_TUBE = 0.075
STOCK_TOP_OFF = 0.040      # 袜子原点(腿顶)相对袜口顶的下移量

# 调色板 (线性 RGB)
C_RED = (0.62, 0.030, 0.035)
C_GOLD = (0.92, 0.62, 0.18)
C_EMERALD = (0.015, 0.33, 0.16)
C_CREAM = (0.90, 0.84, 0.70)
C_FOREST = (0.030, 0.16, 0.075)
C_WARM = (1.00, 0.66, 0.26)


# ============================================================================
#  小工具
# ============================================================================
def _lerp(a, b, t):
    return a + (b - a) * t


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _rgba(c, a=1.0):
    return (c[0], c[1], c[2], a)


def _ensure_col(scene, name):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
    if col.name not in scene.collection.children:
        try:
            scene.collection.children.link(col)
        except Exception:
            pass
    return col


def _purge_collection(col):
    """幂等重建：清空集合内旧对象与本模块遗留的孤立数据块。"""
    datas = set()
    for ob in list(col.objects):
        if ob.data is not None:
            datas.add(ob.data)
        bpy.data.objects.remove(ob, do_unlink=True)
    for d in datas:
        try:
            if d.users == 0:
                if isinstance(d, bpy.types.Mesh):
                    bpy.data.meshes.remove(d)
                elif isinstance(d, bpy.types.Curve):
                    bpy.data.curves.remove(d)
                elif isinstance(d, bpy.types.Light):
                    bpy.data.lights.remove(d)
        except Exception:
            pass


# ============================================================================
#  网格构建器 + 基本体（全部返回 (verts, faces)）
# ============================================================================
class _MB:
    """极简网格构建器：累积顶点/面并携带材质槽索引。"""

    def __init__(self):
        self.v = []
        self.f = []
        self.m = []

    def add(self, part, mat=0, offset=None, rot=None, scale=None):
        verts, faces = part[0], part[1]
        base = len(self.v)
        for p in verts:
            p = Vector(p)
            if scale is not None:
                p = Vector((p.x * scale[0], p.y * scale[1], p.z * scale[2]))
            if rot is not None:
                p = rot @ p
            if offset is not None:
                p = p + Vector(offset)
            self.v.append(p)
        for k, fc in enumerate(faces):
            self.f.append(tuple(base + i for i in fc))
            if isinstance(mat, (list, tuple)):
                self.m.append(mat[k] if k < len(mat) else mat[-1])
            else:
                self.m.append(mat)
        return self

    def build(self, name, mats, smooth=True, recalc=True):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(p) for p in self.v], [], self.f)
        me.update()
        for mt in mats:
            me.materials.append(mt)
        for poly, mi in zip(me.polygons, self.m):
            poly.material_index = mi
            poly.use_smooth = smooth
        if recalc:
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            bm.to_mesh(me)
            bm.free()
        try:
            me.validate(verbose=False)
        except Exception:
            pass
        me.update()
        return me


def _p_sphere(r=1.0, segs=16, rings=10, sx=1.0, sy=1.0, sz=1.0):
    verts, faces = [(0.0, 0.0, r * sz)], []
    for i in range(1, rings):
        phi = math.pi * i / rings
        z = math.cos(phi)
        rr = math.sin(phi)
        for k in range(segs):
            a = 2 * math.pi * k / segs
            verts.append((rr * math.cos(a) * r * sx, rr * math.sin(a) * r * sy, z * r * sz))
    verts.append((0.0, 0.0, -r * sz))
    for k in range(segs):
        k2 = (k + 1) % segs
        faces.append((0, 1 + k, 1 + k2))
    for i in range(rings - 2):
        r0 = 1 + i * segs
        r1 = r0 + segs
        for k in range(segs):
            k2 = (k + 1) % segs
            faces.append((r0 + k, r1 + k, r1 + k2, r0 + k2))
    last = len(verts) - 1
    r0 = 1 + (rings - 2) * segs
    for k in range(segs):
        k2 = (k + 1) % segs
        faces.append((last, r0 + k2, r0 + k))
    return verts, faces


def _p_cyl(r0, r1, h, segs=16, cap0=True, cap1=True, z0=0.0, flip=False):
    verts, faces = [], []
    for k in range(segs):
        a = 2 * math.pi * k / segs
        verts.append((r0 * math.cos(a), r0 * math.sin(a), z0))
    for k in range(segs):
        a = 2 * math.pi * k / segs
        verts.append((r1 * math.cos(a), r1 * math.sin(a), z0 + h))
    for k in range(segs):
        k2 = (k + 1) % segs
        f = (k, k2, segs + k2, segs + k)
        faces.append(tuple(reversed(f)) if flip else f)
    if cap0:
        f = tuple(reversed(range(segs)))
        faces.append(tuple(reversed(f)) if flip else f)
    if cap1:
        f = tuple(range(segs, 2 * segs))
        faces.append(tuple(reversed(f)) if flip else f)
    return verts, faces


def _p_disc(r, z=0.0, segs=20):
    verts = [(0.0, 0.0, z)]
    for k in range(segs):
        a = 2 * math.pi * k / segs
        verts.append((r * math.cos(a), r * math.sin(a), z))
    faces = [(0, 1 + k, 1 + (k + 1) % segs) for k in range(segs)]
    return verts, faces


def _p_box(sx, sy, sz, z0=0.0):
    hx, hy = sx / 2.0, sy / 2.0
    verts = [(-hx, -hy, z0), (hx, -hy, z0), (hx, hy, z0), (-hx, hy, z0),
             (-hx, -hy, z0 + sz), (hx, -hy, z0 + sz), (hx, hy, z0 + sz), (-hx, hy, z0 + sz)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return verts, faces


def _p_bevel_box(sx, sy, sz, z0=0.0, bevel=0.006, segs=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z = (v.co.z + 0.5) * sz + z0
    if bevel > 0.0:
        try:
            bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, offset_type='OFFSET',
                            segments=segs, profile=0.5, affect='EDGES')
        except Exception:
            pass
    bm.verts.index_update()
    verts = [tuple(v.co) for v in bm.verts]
    faces = [[v.index for v in f.verts] for f in bm.faces]
    bm.free()
    return verts, faces


def _p_torus(R, r, seg_major=32, seg_minor=10):
    verts, faces = [], []
    for i in range(seg_major):
        a = 2 * math.pi * i / seg_major
        for k in range(seg_minor):
            b = 2 * math.pi * k / seg_minor
            rr = R + r * math.cos(b)
            verts.append((rr * math.cos(a), rr * math.sin(a), r * math.sin(b)))
    for i in range(seg_major):
        i2 = (i + 1) % seg_major
        for k in range(seg_minor):
            k2 = (k + 1) % seg_minor
            faces.append((i * seg_minor + k, i2 * seg_minor + k,
                          i2 * seg_minor + k2, i * seg_minor + k2))
    return verts, faces


def _p_tube(points, radii, segs=10, cap_start=True, cap_end=True):
    """沿折线扫掠圆截面（平行输运标架，避免扭转）。"""
    pts = [Vector(p) for p in points]
    n = len(pts)
    verts, faces, rings = [], [], []
    t0 = (pts[1] - pts[0]).normalized()
    up = Vector((0.0, 0.0, 1.0))
    if abs(t0.dot(up)) > 0.9:
        up = Vector((1.0, 0.0, 0.0))
    nrm = (up - t0 * up.dot(t0)).normalized()
    prev_t = t0
    for i in range(n):
        if i == 0:
            t = (pts[1] - pts[0]).normalized()
        elif i == n - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t = (pts[i + 1] - pts[i - 1]).normalized()
        axis = prev_t.cross(t)
        if axis.length > 1e-8:
            try:
                ang = prev_t.angle(t)
                nrm = Matrix.Rotation(ang, 3, axis.normalized()) @ nrm
            except Exception:
                pass
        nrm = (nrm - t * nrm.dot(t))
        if nrm.length < 1e-8:
            nrm = t.orthogonal()
        nrm.normalize()
        b = t.cross(nrm).normalized()
        r = radii[i] if isinstance(radii, (list, tuple)) else radii
        ring = []
        for k in range(segs):
            a = 2 * math.pi * k / segs
            ring.append(len(verts))
            verts.append(pts[i] + (nrm * math.cos(a) + b * math.sin(a)) * r)
        rings.append(ring)
        prev_t = t
    for i in range(n - 1):
        for k in range(segs):
            k2 = (k + 1) % segs
            faces.append((rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]))
    if cap_start:
        faces.append(tuple(reversed(rings[0])))
    if cap_end:
        faces.append(tuple(rings[-1]))
    return verts, faces


def _p_ribbon(path, width, thick, axis, mode="A_width", closed=False):
    """沿平面路径扫掠矩形截面。
    mode='A_width' : 丝带宽度方向 = axis（丝带面垂直于 axis）
    mode='A_normal': 丝带法线方向 = axis（丝带平躺在 axis 的法平面内）
    """
    pts = [Vector(p) for p in path]
    n = len(pts)
    A = Vector(axis).normalized()
    verts, faces, rings = [], [], []
    for i in range(n):
        if closed:
            t = (pts[(i + 1) % n] - pts[i - 1]).normalized()
        elif i == 0:
            t = (pts[1] - pts[0]).normalized()
        elif i == n - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t = (pts[i + 1] - pts[i - 1]).normalized()
        if mode == "A_width":
            w = A.copy()
            nn = t.cross(A)
        else:
            nn = A.copy()
            w = A.cross(t)
        if nn.length < 1e-8:
            nn = t.orthogonal()
        nn.normalize()
        if w.length < 1e-8:
            w = t.orthogonal()
        w.normalize()
        ring = []
        for off in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            ring.append(len(verts))
            verts.append(pts[i] + w * (off[0] * width / 2.0) + nn * (off[1] * thick / 2.0))
        rings.append(ring)
    m = n if closed else n - 1
    for i in range(m):
        a = rings[i]
        b = rings[(i + 1) % n]
        for k in range(4):
            k2 = (k + 1) % 4
            faces.append((a[k], a[k2], b[k2], b[k]))
    if not closed:
        faces.append(tuple(reversed(rings[0])))
        faces.append(tuple(rings[-1]))
    return verts, faces


# ============================================================================
#  材质（全部 4.3 兼容：按名字取插槽，缺失即跳过）
# ============================================================================
def _set_in(node, key, val):
    sock = node.inputs.get(key)
    if sock is None:
        return None
    try:
        sock.default_value = val
    except Exception:
        pass
    return sock


def _mat_new(name, viewport=(0.8, 0.8, 0.8)):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (420, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (120, 0)
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    try:
        m.diffuse_color = _rgba(viewport)
    except Exception:
        pass
    return m, nt, bsdf, out


def _mat_basic(name, color, metallic=0.0, rough=0.5, emis=None, emis_strength=0.0, **extra):
    m, nt, bsdf, out = _mat_new(name, viewport=color)
    _set_in(bsdf, "Base Color", _rgba(color))
    _set_in(bsdf, "Metallic", metallic)
    _set_in(bsdf, "Roughness", rough)
    if emis is not None:
        _set_in(bsdf, "Emission Color", _rgba(emis))
        _set_in(bsdf, "Emission Strength", emis_strength)
    for k, v in extra.items():
        _set_in(bsdf, k, v)
    return m


def _mix_rgba(nt, blend='MIX'):
    """4.3: ShaderNodeMix(RGBA) 插槽索引 0/6/7 -> 输出 2；旧版回退 MixRGB。"""
    try:
        n = nt.nodes.new("ShaderNodeMix")
        n.data_type = 'RGBA'
        n.blend_type = blend
        return n, n.inputs[0], n.inputs[6], n.inputs[7], n.outputs[2]
    except Exception:
        n = nt.nodes.new("ShaderNodeMixRGB")
        n.blend_type = blend
        return n, n.inputs[0], n.inputs[1], n.inputs[2], n.outputs[0]


def _put(nt, sock, val):
    if val is None:
        return
    if isinstance(val, bpy.types.NodeSocket):
        nt.links.new(val, sock)
    else:
        sock.default_value = val


def _mat_pine():
    """松枝：Object Info.Random 做枝叶深浅变化 + 法线朝上处结霜薄雪。"""
    m, nt, bsdf, out = _mat_new("FEST_Pine", viewport=(0.05, 0.22, 0.09))
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.010, 0.070, 0.026, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.040, 0.190, 0.070, 1.0)
    nt.links.new(oi.outputs["Random"], ramp.inputs[0])
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sep.inputs[0])
    frost = nt.nodes.new("ShaderNodeValToRGB")
    frost.color_ramp.elements[0].position = 0.72
    frost.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    frost.color_ramp.elements[1].position = 0.97
    frost.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(sep.outputs["Z"], frost.inputs[0])
    n, f, a, b, r = _mix_rgba(nt, 'MIX')
    _put(nt, f, frost.outputs[0])
    _put(nt, a, ramp.outputs[0])
    _put(nt, b, (0.86, 0.92, 0.98, 1.0))
    nt.links.new(r, bsdf.inputs["Base Color"])
    _set_in(bsdf, "Roughness", 0.55)
    _set_in(bsdf, "Sheen Weight", 0.25)
    return m


def _mat_bulb():
    """暖金小灯珠：发光强度 = Object Info.Alpha * 26（逐对象关键帧呼吸闪烁）。"""
    m, nt, bsdf, out = _mat_new("FEST_BulbGlow", viewport=(1.0, 0.72, 0.30))
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    alpha = oi.outputs.get("Alpha")
    if alpha is None:
        alpha = oi.outputs[2]
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = 'MULTIPLY'
    nt.links.new(alpha, mul.inputs[0])
    mul.inputs[1].default_value = 26.0
    _set_in(bsdf, "Base Color", (1.0, 0.78, 0.45, 1.0))
    _set_in(bsdf, "Emission Color", _rgba(C_WARM))
    nt.links.new(mul.outputs[0], bsdf.inputs["Emission Strength"])
    _set_in(bsdf, "Roughness", 0.22)
    return m


def _mat_object_color(name, metallic=1.0, rough=0.14, coat=0.6, sheen=0.0):
    """金属/缎面：基色取 Object Info.Color（逐对象上色，共享同一网格与材质）。"""
    m, nt, bsdf, out = _mat_new(name, viewport=(0.8, 0.6, 0.3))
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    nt.links.new(oi.outputs["Color"], bsdf.inputs["Base Color"])
    _set_in(bsdf, "Metallic", metallic)
    _set_in(bsdf, "Roughness", rough)
    _set_in(bsdf, "Coat Weight", coat)
    _set_in(bsdf, "Coat Roughness", 0.06)
    _set_in(bsdf, "Sheen Weight", sheen)
    return m


def _mat_flame():
    """烛火：物体空间 Z 渐变（底亮黄 -> 尖橙红）。"""
    m, nt, bsdf, out = _mat_new("FEST_Flame", viewport=(1.0, 0.6, 0.15))
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    e = ramp.color_ramp.elements
    e[0].position = 0.0
    e[0].color = (1.0, 0.88, 0.50, 1.0)
    e[1].position = 1.0
    e[1].color = (0.95, 0.20, 0.03, 1.0)
    mid = e.new(0.50)
    mid.color = (1.0, 0.52, 0.10, 1.0)
    nt.links.new(sep.outputs["Z"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], bsdf.inputs["Emission Color"])
    _set_in(bsdf, "Emission Strength", 28.0)
    _set_in(bsdf, "Base Color", (1.0, 0.6, 0.2, 1.0))
    _set_in(bsdf, "Roughness", 0.6)
    return m


def _mat_rug():
    """红绿格纹编织地毯：物体坐标条纹叠加 + 细金线 + 织物凹凸。"""
    m, nt, bsdf, out = _mat_new("FEST_RugPlaid", viewport=(0.55, 0.08, 0.08))
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])

    def mnode(op, a=None, b=None):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        if a is not None:
            _put(nt, n.inputs[0], a)
        if b is not None and len(n.inputs) > 1:
            _put(nt, n.inputs[1], b)
        return n.outputs[0]

    def stripe(coord, period, duty):
        s = mnode('DIVIDE', coord, period)
        s = mnode('FRACT', s)
        s = mnode('SUBTRACT', s, 0.5)
        s = mnode('ABSOLUTE', s)
        s = mnode('LESS_THAN', s, duty * 0.5)
        return s

    P = 0.21
    fx = stripe(sep.outputs["X"], P, 0.44)
    fy = stripe(sep.outputs["Y"], P, 0.44)
    tx = stripe(sep.outputs["X"], P, 0.075)
    ty = stripe(sep.outputs["Y"], P, 0.075)
    both = mnode('MULTIPLY', fx, fy)
    thin = mnode('MAXIMUM', tx, ty)

    def mixc(fac, a, b, blend='MIX'):
        n, f, A, B, R = _mix_rgba(nt, blend)
        _put(nt, f, fac)
        _put(nt, A, a)
        _put(nt, B, b)
        return R

    c = mixc(fx, (0.50, 0.035, 0.035, 1.0), (0.030, 0.200, 0.085, 1.0))
    c = mixc(both, c, (0.012, 0.085, 0.040, 1.0))
    c = mixc(thin, c, (0.85, 0.60, 0.20, 1.0))
    nt.links.new(c, bsdf.inputs["Base Color"])
    _set_in(bsdf, "Roughness", 0.92)
    _set_in(bsdf, "Sheen Weight", 0.45)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    _set_in(noise, "Scale", 240.0)
    bump = nt.nodes.new("ShaderNodeBump")
    _set_in(bump, "Strength", 0.22)
    nt.links.new(noise.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs[0], bsdf.inputs["Normal"])
    return m


def _mat_wicker():
    m, nt, bsdf, out = _mat_new("FEST_Wicker", viewport=(0.45, 0.26, 0.12))
    tc = nt.nodes.new("ShaderNodeTexCoord")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = 'BANDS'
    wave.bands_direction = 'Z'
    _set_in(wave, "Scale", 26.0)
    _set_in(wave, "Distortion", 1.2)
    nt.links.new(tc.outputs["Object"], wave.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.16, 0.085, 0.035, 1.0)
    ramp.color_ramp.elements[1].color = (0.42, 0.25, 0.11, 1.0)
    nt.links.new(wave.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    _set_in(bump, "Strength", 0.6)
    nt.links.new(wave.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs[0], bsdf.inputs["Normal"])
    _set_in(bsdf, "Roughness", 0.7)
    return m


def _make_materials():
    M = {}
    M["pine"] = _mat_pine()
    M["snow"] = _mat_basic("FEST_Snow", (0.88, 0.93, 0.98), rough=0.45,
                           **{"Subsurface Weight": 0.15})
    M["trunk"] = _mat_basic("FEST_Trunk", (0.11, 0.055, 0.028), rough=0.85)
    M["skirt_red"] = _mat_basic("FEST_SkirtRed", C_RED, rough=0.85, **{"Sheen Weight": 0.6})
    M["skirt_gold"] = _mat_basic("FEST_SkirtGold", C_GOLD, metallic=0.85, rough=0.32)
    M["gold"] = _mat_basic("FEST_GoldMetal", (0.95, 0.66, 0.20), metallic=1.0, rough=0.20)
    M["star"] = _mat_basic("FEST_StarGold", (1.0, 0.74, 0.24), metallic=1.0, rough=0.18,
                           emis=(1.0, 0.72, 0.25), emis_strength=4.0)
    M["orn"] = _mat_object_color("FEST_Ornament", metallic=1.0, rough=0.13, coat=0.7)
    M["bow"] = _mat_object_color("FEST_RibbonBow", metallic=0.25, rough=0.34, coat=0.3, sheen=0.4)
    M["bulb"] = _mat_bulb()
    M["berry"] = _mat_basic("FEST_HollyBerry", (0.72, 0.02, 0.03), rough=0.16,
                            **{"Coat Weight": 0.8})
    M["stock_red"] = _mat_basic("FEST_StockingRed", (0.60, 0.030, 0.040), rough=0.9,
                                **{"Sheen Weight": 0.8})
    M["stock_white"] = _mat_basic("FEST_StockingFur", (0.93, 0.92, 0.88), rough=0.95,
                                  **{"Sheen Weight": 1.0, "Subsurface Weight": 0.1})
    M["wax"] = _mat_basic("FEST_CandleWax", (0.93, 0.86, 0.70), rough=0.42,
                          emis=(1.0, 0.72, 0.40), emis_strength=0.35,
                          **{"Subsurface Weight": 0.35})
    M["wick"] = _mat_basic("FEST_Wick", (0.03, 0.025, 0.02), rough=0.9)
    M["flame"] = _mat_flame()
    M["wire"] = _mat_basic("FEST_Wire", (0.012, 0.035, 0.018), rough=0.6)
    M["rug"] = _mat_rug()
    M["wicker"] = _mat_wicker()
    M["bark"] = _mat_basic("FEST_Bark", (0.085, 0.045, 0.024), rough=0.9)
    M["wood"] = _mat_basic("FEST_SplitWood", (0.62, 0.42, 0.22), rough=0.7)
    # 礼盒 / 丝带调色板
    M["gift_red"] = _mat_basic("FEST_GiftRed", C_RED, rough=0.42, **{"Coat Weight": 0.3})
    M["gift_green"] = _mat_basic("FEST_GiftGreen", C_FOREST, rough=0.40, **{"Coat Weight": 0.3})
    M["gift_cream"] = _mat_basic("FEST_GiftCream", C_CREAM, rough=0.45, **{"Coat Weight": 0.2})
    M["gift_gold"] = _mat_basic("FEST_GiftGold", C_GOLD, metallic=0.85, rough=0.28)
    M["rib_gold"] = _mat_basic("FEST_RibGold", (0.95, 0.70, 0.22), metallic=0.75, rough=0.28)
    M["rib_red"] = _mat_basic("FEST_RibRed", (0.78, 0.03, 0.04), rough=0.35, **{"Sheen Weight": 0.5})
    M["rib_white"] = _mat_basic("FEST_RibWhite", (0.94, 0.93, 0.90), rough=0.4)
    M["rib_green"] = _mat_basic("FEST_RibGreen", (0.03, 0.24, 0.10), rough=0.38)
    return M


# ============================================================================
#  场景探测（自适应壁炉/木梁/墙面实际几何，避免悬空与穿模）
# ============================================================================
class _Probe:
    _DIRS = ((0, 1, 0), (0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1))

    def __init__(self, scene):
        self.scene = scene
        self.dg = None
        try:
            vl = scene.view_layers[0]
            vl.update()
            dg = vl.depsgraph
            if dg is None:
                dg = bpy.context.evaluated_depsgraph_get()
            self.dg = dg
        except Exception:
            self.dg = None

    def _cast(self, o, d, dist):
        if self.dg is None:
            return None
        try:
            hit, loc, nrm, _idx, _ob, _mt = self.scene.ray_cast(
                self.dg, Vector(o), Vector(d), distance=dist)
        except Exception:
            return None
        if not hit:
            return None
        return Vector(loc), Vector(nrm)

    def z_down(self, x, y, z_from, default=None):
        r = self._cast((x, y, z_from), (0, 0, -1), 60.0)
        return r[0].z if r else default

    def beam_z(self, x, y):
        """木梁/天花底面高度：只认靠近天花板的命中（否则视为无梁，取天花底面）。"""
        top = ROOM["z_max"]
        z = self.z_down(x, y, top - 0.02, None)
        if z is None or z < top - 0.35:
            return top
        return z

    def y_front(self, x, z, y_from, default=None):
        r = self._cast((x, y_from, z), (0, 1, 0), 60.0)
        return r[0].y if r else default

    def inside(self, p):
        # 起点上抬 2mm：恰好贴在台面/地板上的顶点不算"嵌入"
        q = Vector(p) + Vector((0.0, 0.0, 0.002))
        for d in self._DIRS:
            r = self._cast(q, d, 60.0)
            if r is None:
                continue
            if (r[0] - q).length < 1e-4:
                continue
            if r[1].dot(Vector(d)) > 0.05:
                return True
        return False

    def clear(self, p, r, rv=None):
        """六向净空检查；rv 给定时竖直方向单独用 rv（贴台面物体不能向下探测到台面）。"""
        for d in self._DIRS:
            rr = r
            if rv is not None and d[2] != 0:
                rr = rv
            if self._cast(p, d, rr) is not None:
                return False
        return True

    def clear_h(self, p, r, rv=0.06):
        """水平方向净空 r、竖直方向净空 rv（贴地物体不能向下探测到地板）。"""
        for d in ((0, 1, 0), (0, -1, 0), (1, 0, 0), (-1, 0, 0)):
            if self._cast(p, d, r) is not None:
                return False
        for d in ((0, 0, 1), (0, 0, -1)):
            if self._cast(p, d, rv) is not None:
                return False
        return True


class _Layout:
    """把所有依赖实际几何的坐标一次性解析完（在创建任何本模块对象之前）。"""

    def __init__(self, probe):
        self.p = probe
        self.fp_cx = FP["cx"]
        self.fp_cy = FP["cy"]
        self.fp_w = FP["w"]
        self.fp_d = FP["d"]
        self.mantel_z = FP["mantel_z"]
        self.x0 = self.fp_cx - self.fp_w / 2.0
        self.x1 = self.fp_cx + self.fp_w / 2.0
        self.y_front_nom = self.fp_cy - self.fp_d / 2.0
        self.y_back = self.fp_cy + self.fp_d / 2.0
        self.probe_from_y = self.y_front_nom - 0.35
        self.notes = []

        # --- 台面实际高度（沿台板前沿内侧向下探测）
        z = probe.z_down(self.fp_cx, self.y_front_nom + 0.02, self.mantel_z + 0.10, None)
        if z is not None and abs(z - self.mantel_z) <= 0.03:
            self.mantel_z = z

        # --- 台板实际左右端（沿 x 方向探测台板本体）
        self.mx0, self.mx1 = self._mantel_x_range()

        # --- 壁炉正面最前表面（台板前沿 / 凸出线脚）
        self.front_y = self._front_y(self.fp_cx)
        self.front_y_l = self._front_y(self.x0 + 0.075)
        self.front_y_r = self._front_y(self.x1 - 0.075)

        # --- 台面花环的 y：骑在台板前沿，净空不足则整体前移
        self.garland_y = self._garland_y()

        # --- 大花环挂墙位置（圆周多点探测，取最靠前的表面）
        self.wreath_z = self.mantel_z + 0.30 + WREATH_RING + WREATH_TUBE
        ys = []
        for k in range(10):
            a = 2 * math.pi * k / 10
            rr = WREATH_RING + WREATH_TUBE
            y = probe.y_front(self.fp_cx + rr * math.cos(a),
                              self.wreath_z + rr * math.sin(a),
                              self.probe_from_y, None)
            if y is not None:
                ys.append(y)
        self.wall_y = min(ys) if ys else ROOM["y_max"]

        # --- 柴火筐位置（壁炉左侧地面）
        self.basket_xy = self._basket_xy()

        # --- 树座裙布半径：不得穿入真实墙体/墙裙
        self.skirt_r = self._skirt_r()
        self.finalize()

    def _skirt_r(self):
        cx, cy = TREE["cx"], TREE["cy"]
        dists = []
        for d in ((1, 0, 0), (0, 1, 0)):
            r = self.p._cast((cx, cy, 0.02), d, 60.0)
            if r is not None:
                dists.append((r[0] - Vector((cx, cy, 0.02))).length)
        if not dists:
            return SKIRT_R
        r = min(SKIRT_R, min(dists) - 0.02)
        if r < SKIRT_R - 1e-4:
            self.notes.append("skirt radius reduced to %.3f (wall)" % r)
        return r

    def _mantel_x_range(self):
        """台板左右端：z 取台板厚度中部，沿 x 从两侧向内探测。"""
        y = self.y_front_nom + 0.05
        z = self.mantel_z - 0.02
        mx0, mx1 = self.x0 - 0.125, self.x1 + 0.125
        try:
            r = self.p._cast((ROOM["x_min"] + 0.05, y, z), (1, 0, 0), 60.0)
            if r is not None and r[0].x > self.x0 - 0.30:
                mx0 = r[0].x
            r = self.p._cast((0.0, y, z), (-1, 0, 0), 60.0)
            if r is not None and r[0].x < self.x1 + 0.30:
                mx1 = r[0].x
        except Exception:
            pass
        return mx0, mx1

    def _garland_y(self):
        """花环顶段中心 y：默认紧贴台板前沿内侧，净空不足则前移（保证不碰烟道贴面）。"""
        rho = GAR_R + 0.004
        z_top = self.mantel_z + rho
        for dy in (0.008, 0.000, -0.008, -0.016, -0.024, -0.032):
            y = self.front_y + dy
            ok = True
            for x in (self.x0 + 0.075, self.fp_cx, self.x1 - 0.075):
                if not self.p.clear(Vector((x, y, z_top)), GAR_R + 0.012, rv=GAR_R * 0.8):
                    ok = False
                    break
            if ok:
                return y
        self.notes.append("garland y fallback used")
        return self.front_y

    def _front_y(self, x):
        best = self.y_front_nom
        for z in (self.mantel_z - 0.02, self.mantel_z - 0.10, self.mantel_z - 0.22,
                  self.mantel_z - 0.36, self.mantel_z - 0.50):
            y = self.p.y_front(x, z, self.probe_from_y, None)
            if y is not None:
                best = min(best, y)
        return best

    def _basket_xy(self):
        bx = ROOM["x_min"] + 0.33
        by = self.y_back - 0.46
        # 若左侧被占用则退到壁炉右侧
        p = Vector((bx, by, 0.16))
        if self.p.inside(p) or not self.p.clear_h(p, 0.27):
            bx2 = self.x1 + 0.36
            p2 = Vector((bx2, by, 0.16))
            if not (self.p.inside(p2) or not self.p.clear_h(p2, 0.27)):
                self.notes.append("basket moved to right side of fireplace")
                return (bx2, by)
            self.notes.append("basket kept at nominal left position (probe blocked)")
        return (bx, by)

    def mantel_cands(self, x_nom, y_nom, r, x_lo=None, x_hi=None):
        """台板可用区域网格候选点，按到标称位置的加权距离排序。"""
        cands = []
        x = max(self.mx0 + 0.015 + r, self.x0 - 0.14 if x_lo is None else x_lo)
        xmax = min(self.mx1 - 0.015 - r, self.x1 + 0.14 if x_hi is None else x_hi)
        y_lo = self.front_y + 0.06 + r
        y_hi = self.y_back - 0.04 - r
        while x <= xmax + 1e-6:
            y = y_lo
            while y <= y_hi + 1e-6:
                cands.append((x, y))
                y += 0.04
            x += 0.04
        cands.sort(key=lambda c: abs(c[0] - x_nom) + 0.6 * abs(c[1] - y_nom))
        return cands

    def free_spot(self, cands, z_mid, r, taken, min_d):
        for (x, y) in cands:
            p = Vector((x, y, z_mid))
            if self.p.inside(p):
                continue
            if not self.p.clear(p, r):
                continue
            if any(math.hypot(x - tx, y - ty) < min_d for (tx, ty) in taken):
                continue
            return (x, y)
        # 二级回退：只保证不嵌入房间几何（放弃净空/间距）
        for (x, y) in cands:
            if not self.p.inside(Vector((x, y, z_mid))):
                self.notes.append("free_spot relaxed at %s" % (cands[0],))
                return (x, y)
        self.notes.append("free_spot fallback used at %s" % (cands[0],))
        return cands[0]

    def finalize(self):
        """把探测值取整到 0.1mm，避免浮点残差把"贴面"变成"嵌入"。"""
        for k in ("mantel_z", "garland_y", "front_y", "front_y_l", "front_y_r",
                  "wall_y", "mx0", "mx1", "skirt_r"):
            v = getattr(self, k, None)
            if isinstance(v, float):
                setattr(self, k, round(v, 4))
        bx, by = self.basket_xy
        self.basket_xy = (round(bx, 4), round(by, 4))

    def wall_y_at(self, x, z, default=None):
        y = self.p.y_front(x, z, self.probe_from_y, None)
        return y if y is not None else default


# ============================================================================
#  实例化网格
# ============================================================================
def _make_bough_mesh(m_pine, m_snow):
    """单位长度(沿 +X)下垂松枝：枝干 + 34 束针叶锥 + 枝梢薄雪。"""
    mb = _MB()
    n = 10
    spine = [Vector((i / n, 0.0, -BOUGH_DROOP * (i / n) ** 2)) for i in range(n + 1)]
    radii = [0.020 * (1.0 - 0.75 * i / n) for i in range(n + 1)]
    mb.add(_p_tube(spine, radii, segs=5), 0)

    def add_sprig(base, direction, length, radius, mat):
        d = Vector(direction).normalized()
        up = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((1, 0, 0))
        a1 = d.cross(up).normalized()
        a2 = d.cross(a1).normalized()
        b0 = len(mb.v)
        for k in range(3):
            a = 2 * math.pi * k / 3
            mb.v.append(base + (a1 * math.cos(a) + a2 * math.sin(a)) * radius)
        mb.v.append(base + d * length)
        for k in range(3):
            mb.f.append((b0 + k, b0 + (k + 1) % 3, b0 + 3))
            mb.m.append(mat)
        mb.f.append((b0, b0 + 2, b0 + 1))
        mb.m.append(mat)

    stations = [0.07 + 0.084 * i for i in range(11)]
    for u in stations:
        base = Vector((u, 0.0, -BOUGH_DROOP * u * u))
        t = Vector((1.0, 0.0, -2.0 * BOUGH_DROOP * u)).normalized()
        s = Vector((0.0, 1.0, 0.0))
        nn = t.cross(s).normalized()
        ln = 0.27 * (1.0 - 0.38 * u)
        rd = 0.042 * (1.0 - 0.30 * u)
        add_sprig(base, t * 0.62 + s * 0.72 + nn * 0.16, ln, rd, 0)
        add_sprig(base, t * 0.62 - s * 0.72 + nn * 0.16, ln, rd, 0)
        add_sprig(base, t * 0.72 + nn * 0.62, ln * 0.92, rd, 0)
        if u > 0.40:
            add_sprig(base, t * 0.78 - nn * 0.55, ln * 0.8, rd * 0.9, 0)
            add_sprig(base + nn * 0.012, nn * 0.9 + t * 0.35, 0.085, rd * 0.85, 1)
    # 枝梢薄雪：3 个小雪团（不用大圆盘，避免近看像蘑菇）
    tip = spine[-1]
    for (du, dy, r) in ((0.0, 0.0, 0.030), (-0.11, 0.035, 0.022), (-0.17, -0.035, 0.018)):
        mb.add(_p_sphere(r, 7, 5, sx=1.45, sy=1.0, sz=0.62), 1,
               offset=tip + Vector((du, dy, 0.004)))
    return mb.build("FEST_BoughMesh", [m_pine, m_snow], smooth=True, recalc=True)


def _make_ornament_mesh(m_orn, m_gold):
    mb = _MB()
    mb.add(_p_sphere(1.0, 20, 12), 0)
    mb.add(_p_cyl(0.22, 0.20, 0.24, segs=10, cap0=False, cap1=True, z0=0.92), 1)
    mb.add(_p_torus(0.16, 0.035, 10, 6), 1, offset=(0, 0, 1.20))
    return mb.build("FEST_OrnamentMesh", [m_orn, m_gold], smooth=True, recalc=True)


def _make_bulb_mesh(m_bulb, m_gold):
    """微型圣诞灯珠：单位球 + 金色灯头（整体缩放到 ~1.5cm）。"""
    mb = _MB()
    mb.add(_p_sphere(1.0, 10, 6, sx=1.0, sy=1.0, sz=1.25), 0)
    mb.add(_p_cyl(0.45, 0.40, 0.75, segs=8, cap0=False, cap1=True, z0=1.0), 1)
    return mb.build("FEST_BulbMesh", [m_bulb, m_gold], smooth=True, recalc=True)


def _make_bead_mesh(m_gold):
    mb = _MB()
    mb.add(_p_sphere(1.0, 8, 6), 0)
    return mb.build("FEST_BeadMesh", [m_gold], smooth=True, recalc=True)


def _make_berry_mesh(m_berry):
    mb = _MB()
    mb.add(_p_sphere(1.0, 10, 7), 0)
    return mb.build("FEST_BerryMesh", [m_berry], smooth=True, recalc=True)


def _make_star_mesh(m_star):
    """立体八芒星：4 长芒 + 4 短芒，前后各一个尖顶。"""
    verts, faces = [], []
    n = 8
    R_long, R_short, r_in = STAR_R, STAR_R * 0.70, 0.046
    depth = 0.042
    for i in range(2 * n):
        a = math.pi * i / n
        if i % 2 == 0:
            rr = R_long if (i // 2) % 2 == 0 else R_short
        else:
            rr = r_in
        verts.append((rr * math.cos(a), 0.0, rr * math.sin(a)))
    front = len(verts)
    verts.append((0.0, -depth, 0.0))
    back = len(verts)
    verts.append((0.0, depth, 0.0))
    for i in range(2 * n):
        j = (i + 1) % (2 * n)
        faces.append((i, j, front))
        faces.append((j, i, back))
    mb = _MB()
    mb.add((verts, faces), 0)
    return mb.build("FEST_StarMesh", [m_star], smooth=False, recalc=True)


def _make_bow_mesh(m_bow):
    """立体丝带蝴蝶结：2 只外翘环 + 结心 + 2 条飘带（正面朝 +Z，飘带朝 -Y）。"""
    mb = _MB()
    for sx in (-1.0, 1.0):
        path = []
        for i in range(22):
            a = 2 * math.pi * i / 22
            path.append((sx * (0.19 + 0.19 * math.cos(a)), 0.115 * math.sin(a), 0.0))
        tilt = Matrix.Rotation(-sx * math.radians(20.0), 3, 'Y')
        mb.add(_p_ribbon(path, 0.095, 0.013, (0, 0, 1), mode="A_normal", closed=True),
               0, rot=tilt)
        tail = [(sx * 0.03, -0.02, -0.008), (sx * 0.085, -0.12, -0.014),
                (sx * 0.14, -0.23, -0.018), (sx * 0.19, -0.34, -0.020)]
        mb.add(_p_ribbon(tail, 0.105, 0.012, (0, 0, 1), mode="A_normal"), 0)
    mb.add(_p_sphere(1.0, 12, 8, sx=0.075, sy=0.062, sz=0.062), 0, offset=(0, 0, 0.012))
    return mb.build("FEST_BowMesh", [m_bow], smooth=True, recalc=True)


def _make_stocking_mesh(m_red, m_white, rnd):
    """红白毛边圣诞袜：原点 = 腿顶，腿沿 -Z 下垂，脚尖朝 +X。"""
    mb = _MB()
    pts = [(0, 0, 0.0), (0, 0, -0.06), (0, 0, -0.13), (0, 0, -0.20), (0.0, 0, -0.25),
           (0.025, 0, -0.285), (0.06, 0, -0.305), (0.10, 0, -0.315), (0.14, 0, -0.318),
           (0.165, 0, -0.318), (0.182, 0, -0.317)]
    rad = [0.052, 0.052, 0.050, 0.048, 0.047, 0.047, 0.046, 0.045, 0.044, 0.040, 0.026]
    mb.add(_p_tube(pts, rad, segs=12), 0)
    # 毛边袜口：多圈 + 顶点随机抖动模拟蓬松绒毛
    cuff_pts = [(0, 0, 0.035), (0, 0, 0.012), (0, 0, -0.012), (0, 0, -0.036), (0, 0, -0.058)]
    cuff_r = [0.050, 0.066, 0.068, 0.066, 0.052]
    cv, cf = _p_tube(cuff_pts, cuff_r, segs=14)
    cv = [Vector(p) * (1.0 + rnd.uniform(-0.06, 0.09)) if abs(p[2]) < 0.05 else Vector(p)
          for p in cv]
    mb.add((cv, cf), 1)
    return mb.build("FEST_StockingMesh", [m_red, m_white], smooth=True, recalc=True)


def _make_candle_mesh(r, h, m_wax, m_wick, rnd):
    mb = _MB()
    mb.add(_p_cyl(r, r * 0.96, h, segs=20), 0)
    mb.add(_p_torus(r * 0.80, r * 0.17, 20, 6), 0, offset=(0, 0, h))
    for _ in range(rnd.randint(2, 3)):
        a = rnd.uniform(0, 2 * math.pi)
        dz = rnd.uniform(0.28, 0.62) * h
        p0 = Vector((r * 0.97 * math.cos(a), r * 0.97 * math.sin(a), h))
        p1 = Vector((r * 1.03 * math.cos(a), r * 1.03 * math.sin(a), h - dz))
        mb.add(_p_tube([p0, p0.lerp(p1, 0.5), p1], [r * 0.17, r * 0.14, r * 0.10], segs=6), 0)
    mb.add(_p_cyl(0.0032, 0.0032, 0.018, segs=6, z0=h - 0.004), 1)
    return mb.build("FEST_CandleMesh", [m_wax, m_wick], smooth=True, recalc=True)


def _make_flame_mesh(m_flame):
    """泪滴形烛火：物体空间 z ∈ [0,1]（材质按此做渐变）。"""
    verts, faces = [], []
    segs, rings = 10, 8
    for i in range(rings):
        u = i / rings
        r = 0.5 * math.sin(math.pi * min(1.0, u * 1.15 + 0.06)) ** 0.8 * (1.0 - 0.5 * u)
        for k in range(segs):
            a = 2 * math.pi * k / segs
            verts.append((r * math.cos(a), r * math.sin(a), u))
    tip = len(verts)
    verts.append((0.0, 0.0, 1.0))
    for i in range(rings - 1):
        r0 = i * segs
        r1 = r0 + segs
        for k in range(segs):
            k2 = (k + 1) % segs
            faces.append((r0 + k, r0 + k2, r1 + k2, r1 + k))
    r0 = (rings - 1) * segs
    for k in range(segs):
        faces.append((r0 + k, r0 + (k + 1) % segs, tip))
    faces.append(tuple(reversed(range(segs))))
    mb = _MB()
    mb.add((verts, faces), 0)
    return mb.build("FEST_FlameMesh", [m_flame], smooth=True, recalc=True)


def _make_gift_mesh(w, d, h, m_box, m_rib, rnd):
    """礼盒：倒角盒体 + 盒盖 + 十字丝带。"""
    mb = _MB()
    lid_h = min(0.065, h * 0.30)
    mb.add(_p_bevel_box(w, d, h - lid_h * 0.5, z0=0.0, bevel=0.006), 0)
    mb.add(_p_bevel_box(w + 0.014, d + 0.014, lid_h, z0=h - lid_h, bevel=0.006), 0)
    bw = _clamp(min(w, d) * 0.20, 0.022, 0.042)
    mb.add(_p_box(bw, d + 0.024, h + 0.006, z0=0.0), 1)
    mb.add(_p_box(w + 0.024, bw, h + 0.006, z0=0.0), 1)
    return mb.build("FEST_GiftMesh", [m_box, m_rib], smooth=False, recalc=True)


def _make_log_mesh(r, length, arc_deg, m_bark, m_wood):
    """劈好的原木：扇形截面棱柱，弧面=树皮，劈面/端面=木芯。"""
    half = math.radians(arc_deg) / 2.0
    segs = 6
    pts2d = [(0.0, 0.0)]
    for i in range(segs + 1):
        a = -half + 2 * half * i / segs
        pts2d.append((r * math.cos(a), r * math.sin(a)))
    n = len(pts2d)
    verts = [(x, y, 0.0) for (x, y) in pts2d] + [(x, y, length) for (x, y) in pts2d]
    faces, mats = [], []
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
        mats.append(0 if 1 <= i <= segs else 1)
    faces.append(tuple(reversed(range(n))))
    mats.append(1)
    faces.append(tuple(range(n, 2 * n)))
    mats.append(1)
    mb = _MB()
    mb.add((verts, faces), mats)
    return mb.build("FEST_LogMesh", [m_bark, m_wood], smooth=False, recalc=True)


# ============================================================================
#  动画
# ============================================================================
def _anim_glow(ob, rnd, base=1.0):
    """1-240 帧柔和呼吸闪烁：写入 object.color 的 alpha 通道（材质读取它）。"""
    per = rnd.uniform(54.0, 92.0)
    ph = rnd.uniform(0.0, 2 * math.pi)
    per2 = rnd.uniform(9.0, 16.0)
    ph2 = rnd.uniform(0.0, 2 * math.pi)
    frames = list(range(FRAME_START, FRAME_END, 6))
    if frames[-1] != FRAME_END:
        frames.append(FRAME_END)
    for f in frames:
        slow = 0.5 + 0.5 * math.sin(2 * math.pi * f / per + ph)
        fast = 0.5 + 0.5 * math.sin(2 * math.pi * f / per2 + ph2)
        v = base * (0.40 + 0.52 * slow + 0.08 * fast)
        ob.color = (1.0, 1.0, 1.0, v)
        ob.keyframe_insert("color", index=3, frame=f)


def _anim_flame(ob, light, rnd, base_energy):
    """烛火微颤：火苗缩放抖动 + 点光能量抖动。"""
    ph = rnd.uniform(0.0, 2 * math.pi)
    sx, sy, sz = ob.scale
    frames = list(range(FRAME_START, FRAME_END, 3))
    if frames[-1] != FRAME_END:
        frames.append(FRAME_END)
    for f in frames:
        w = math.sin(f * 0.85 + ph)
        ob.scale = (sx * (1.0 + 0.06 * rnd.uniform(-1, 1)),
                    sy * (1.0 + 0.06 * rnd.uniform(-1, 1)),
                    sz * (1.0 + 0.11 * w + 0.06 * rnd.uniform(-1, 1)))
        ob.keyframe_insert("scale", frame=f)
        light.energy = base_energy * (1.0 + 0.16 * w + 0.07 * rnd.uniform(-1, 1))
        light.keyframe_insert("energy", frame=f)


# ============================================================================
#  1) 圣诞树
# ============================================================================
def _tree_radius(z):
    t = _clamp((z - TREE_Z_BOT) / (TREE_Z_TOP - TREE_Z_BOT), 0.0, 1.0)
    return TREE["base_r"] * (1.0 - t) ** 0.88


def _build_tree(col, M, rnd, info, lay):
    cx, cy = TREE["cx"], TREE["cy"]
    info["tree_center"] = (cx, cy)
    skirt_r = getattr(lay, "skirt_r", SKIRT_R)

    # --- 红金裙布树座
    mb = _MB()
    mb.add(_p_cyl(skirt_r, skirt_r - 0.02, SKIRT_H, segs=48), 0)
    mb.add(_p_torus(skirt_r - 0.022, 0.012, 48, 8), 1, offset=(0, 0, SKIRT_H))
    mb.add(_p_torus(min(0.46, skirt_r * 0.5), 0.008, 40, 6), 1, offset=(0, 0, SKIRT_H))
    skirt = bpy.data.objects.new("FEST_TreeSkirt", mb.build(
        "FEST_TreeSkirtMesh", [M["skirt_red"], M["skirt_gold"]], smooth=True, recalc=True))
    skirt.location = (cx, cy, 0.0)
    col.objects.link(skirt)
    info["skirt"] = skirt

    # --- 树干
    mb = _MB()
    mb.add(_p_cyl(0.078, 0.022, STAR_Z - 0.01, segs=12), 0)
    trunk = bpy.data.objects.new("FEST_TreeTrunk", mb.build(
        "FEST_TrunkMesh", [M["trunk"]], smooth=True, recalc=True))
    trunk.location = (cx, cy, 0.0)
    col.objects.link(trunk)

    # --- 实例化下垂松枝
    bough_me = _make_bough_mesh(M["pine"], M["snow"])
    n_tiers = 27
    step = (TREE_Z_TOP - TREE_Z_BOT) / n_tiers
    boughs = []

    def add_bough(z, a, reach, t):
        r0 = 0.045
        L = max(0.06, reach - r0 - 0.045)   # 预留针叶/雪帽的外伸量，树冠不超 base_r
        drop_rel = (0.05 + 0.09 * (1.0 - t)) / max(L, 0.12)
        pitch = math.asin(_clamp(drop_rel - BOUGH_DROOP, -0.35, 0.55))
        ob = bpy.data.objects.new("FEST_Bough", bough_me)
        ob.location = (cx + r0 * math.cos(a), cy + r0 * math.sin(a), z)
        ob.rotation_euler = (rnd.uniform(-0.10, 0.10),
                             pitch + rnd.uniform(-0.05, 0.05),
                             a + rnd.uniform(-0.08, 0.08))
        s = L * rnd.uniform(0.95, 1.04)
        ob.scale = (s, s * rnd.uniform(0.9, 1.1), s * rnd.uniform(0.9, 1.1))
        col.objects.link(ob)
        boughs.append(ob)

    for ti in range(n_tiers):
        z = TREE_Z_BOT + ti * step
        R = _tree_radius(z)
        t = ti / (n_tiers - 1)
        n = max(6, int(2 * math.pi * R / 0.112))
        a0 = rnd.uniform(0, 2 * math.pi)
        for k in range(n):
            add_bough(z + rnd.uniform(-0.02, 0.02),
                      a0 + 2 * math.pi * k / n + rnd.uniform(-0.06, 0.06), R, t)
        nf = max(4, int(n * 0.6))
        a1 = a0 + math.pi / nf
        for k in range(nf):
            add_bough(z + step * 0.5 + rnd.uniform(-0.02, 0.02),
                      a1 + 2 * math.pi * k / nf + rnd.uniform(-0.10, 0.10), R * 0.62, t)
    info["boughs"] = len(boughs)
    info["bough_mesh"] = bough_me

    # --- 金属彩球（实例化，Object Info.Color 上色）
    orn_me = _make_ornament_mesh(M["orn"], M["gold"])
    palette = [C_RED, C_GOLD, C_EMERALD]
    placed = []
    tries = 0
    orns = []
    while len(orns) < 48 and tries < 8000:
        tries += 1
        z = rnd.uniform(0.64, 2.02)
        a = rnd.uniform(0, 2 * math.pi)
        rad = rnd.uniform(0.036, 0.056)
        R = _tree_radius(z)
        r = R - 0.020 - rad * 0.25
        if r + rad > R + 0.030:
            continue
        p = Vector((cx + r * math.cos(a), cy + r * math.sin(a), z))
        if any((p - q).length < (rad + qr) * 1.30 for (q, qr) in placed):
            continue
        placed.append((p, rad))
        ob = bpy.data.objects.new("FEST_Ornament", orn_me)
        ob.location = p
        ob.scale = (rad, rad, rad)
        ob.rotation_euler = (rnd.uniform(-0.25, 0.25), rnd.uniform(-0.25, 0.25),
                             rnd.uniform(0, 2 * math.pi))
        c = palette[len(orns) % 3]
        ob.color = _rgba(c)
        col.objects.link(ob)
        orns.append(ob)
    info["ornaments"] = len(orns)

    # --- 螺旋金色珠链（实例化）
    bead_me = _make_bead_mesh(M["gold"])
    z_hi, z_lo, turns, N = 2.16, 0.60, 6.0, 3000
    pts = []
    for i in range(N + 1):
        u = i / N
        z = _lerp(z_hi, z_lo, u)
        a = 2 * math.pi * turns * u + 0.7
        r = _tree_radius(z) + 0.004 + 0.006 * math.sin(a * 3.0)
        pts.append(Vector((cx + r * math.cos(a), cy + r * math.sin(a), z)))
    beads, acc, step_b = [], 0.0, 0.050
    for i in range(1, len(pts)):
        acc += (pts[i] - pts[i - 1]).length
        if acc >= step_b:
            acc -= step_b
            ob = bpy.data.objects.new("FEST_Bead", bead_me)
            ob.location = pts[i]
            ob.scale = (0.0135, 0.0135, 0.0135)
            col.objects.link(ob)
            beads.append(ob)
    info["beads"] = len(beads)

    # --- 呼吸闪烁暖金小灯珠（实例化 + 逐对象关键帧）
    bulb_me = _make_bulb_mesh(M["bulb"], M["gold"])
    placed_b, tries, bulbs = [], 0, []
    while len(bulbs) < 88 and tries < 12000:
        tries += 1
        z = rnd.uniform(0.58, 2.20)
        a = rnd.uniform(0, 2 * math.pi)
        R = _tree_radius(z)
        r = R * 0.97 + 0.012
        rad = rnd.uniform(0.015, 0.021)
        p = Vector((cx + r * math.cos(a), cy + r * math.sin(a), z))
        if any((p - q).length < 0.105 for q in placed_b):
            continue
        placed_b.append(p)
        ob = bpy.data.objects.new("FEST_TreeLight", bulb_me)
        ob.location = p
        ob.scale = (rad, rad, rad)
        ob.rotation_euler = (rnd.uniform(-0.5, 0.5), rnd.uniform(-0.5, 0.5),
                             rnd.uniform(0, 2 * math.pi))
        col.objects.link(ob)
        _anim_glow(ob, rnd)
        bulbs.append(ob)
    info["tree_lights"] = len(bulbs)
    info["bulb_mesh"] = bulb_me

    # --- 树顶立体发光八芒星
    star = bpy.data.objects.new("FEST_TreeStar", _make_star_mesh(M["star"]))
    star.location = (cx, cy, STAR_Z)
    star.rotation_euler = (0.0, 0.0, math.radians(28.0))
    col.objects.link(star)
    li = bpy.data.lights.new("FEST_StarGlow", 'POINT')
    li.color = (1.0, 0.78, 0.42)
    li.energy = 14.0
    li.shadow_soft_size = 0.12
    try:
        li.use_shadow = False
    except Exception:
        pass
    lo = bpy.data.objects.new("FEST_StarGlow", li)
    lo.location = (cx - 0.10, cy - 0.10, STAR_Z - 0.02)
    col.objects.link(lo)
    info["star"] = star

    # --- 树脚礼盒堆
    info["gifts"] = _build_gifts(col, M, rnd, info, skirt_r)
    return info


def _build_gifts(col, M, rnd, info, skirt_r):
    cx, cy = TREE["cx"], TREE["cy"]
    box_mats = [M["gift_red"], M["gift_green"], M["gift_cream"], M["gift_gold"]]
    rib_mats = [M["rib_gold"], M["rib_red"], M["rib_white"], M["rib_green"]]
    rib_cols = [C_GOLD, (0.78, 0.03, 0.04), (0.94, 0.93, 0.90), (0.03, 0.24, 0.10)]
    bow_me = _make_bow_mesh(M["bow"])
    info["bow_mesh"] = bow_me

    ground = []
    # 先堆在朝向客厅的扇形（可见面），再补齐整个裙布圆周
    for (a_lo, a_hi, target) in ((140.0, 330.0, 9), (0.0, 360.0, 13)):
        tries = 0
        while len(ground) < target and tries < 8000:
            tries += 1
            w = rnd.uniform(0.14, 0.30)
            d = rnd.uniform(0.14, 0.30)
            h = rnd.uniform(0.10, 0.25)
            rho = 0.5 * math.hypot(w, d) + 0.006
            a = math.radians(rnd.uniform(a_lo, a_hi))
            r = rnd.uniform(0.11 + rho, skirt_r - 0.03 - rho)
            if r < 0.11 + rho or r > skirt_r - 0.03 - rho:
                continue
            x = cx + r * math.cos(a)
            y = cy + r * math.sin(a)
            if any(math.hypot(x - g["x"], y - g["y"]) < rho + g["rho"] + 0.014 for g in ground):
                continue
            ground.append({"x": x, "y": y, "z": SKIRT_H, "w": w, "d": d, "h": h,
                           "rho": rho, "rot": rnd.uniform(0, math.pi)})

    # 叠放：只叠在靠近树干（枝叶更高）的大礼盒上，总高不超过 0.33m
    stacked = []
    cands = sorted([g for g in ground if g["w"] > 0.20 and g["d"] > 0.20 and
                    math.hypot(g["x"] - cx, g["y"] - cy) < 0.62],
                   key=lambda g: math.hypot(g["x"] - cx, g["y"] - cy))
    for g in cands:
        if len(ground) + len(stacked) >= 14:
            break
        w = g["w"] * rnd.uniform(0.48, 0.62)
        d = g["d"] * rnd.uniform(0.48, 0.62)
        h = rnd.uniform(0.09, 0.13)
        if g["z"] + g["h"] + h > 0.33:
            continue
        off = min(g["w"], g["d"]) * 0.12
        stacked.append({"x": g["x"] + rnd.uniform(-off, off), "y": g["y"] + rnd.uniform(-off, off),
                        "z": g["z"] + g["h"], "w": w, "d": d, "h": h,
                        "rho": 0.5 * math.hypot(w, d), "rot": rnd.uniform(0, math.pi)})

    gifts = []
    for k, g in enumerate(ground + stacked):
        bm_i = (k * 3 + rnd.randint(0, 1)) % 4
        rb_i = (bm_i + 1 + rnd.randint(0, 1)) % 4
        if bm_i == rb_i:
            rb_i = (rb_i + 1) % 4
        me = _make_gift_mesh(g["w"], g["d"], g["h"], box_mats[bm_i], rib_mats[rb_i], rnd)
        ob = bpy.data.objects.new("FEST_Gift", me)
        ob.location = (g["x"], g["y"], g["z"])
        ob.rotation_euler = (0.0, 0.0, g["rot"])
        col.objects.link(ob)
        gifts.append(ob)
        # 立体蝴蝶结（实例化，Object Info.Color = 丝带色）
        bow = bpy.data.objects.new("FEST_GiftBow", bow_me)
        s = min(g["w"], g["d"]) * 0.95
        bow.location = (g["x"], g["y"], g["z"] + g["h"] + 0.004)
        bow.rotation_euler = (0.0, 0.0, g["rot"] + rnd.uniform(-0.5, 0.5))
        bow.scale = (s, s, s)
        bow.color = _rgba(rib_cols[rb_i])
        col.objects.link(bow)
        gifts.append(bow)
    info["gift_boxes"] = len(ground) + len(stacked)
    info["gift_list"] = ground + stacked
    info["gift_max_top"] = max(g["z"] + g["h"] for g in (ground + stacked))
    return gifts


# ============================================================================
#  2) 壁炉架与墙面装饰
# ============================================================================
def _build_garland(col, M, lay, rnd, info, bough_me, bulb_me, berry_me):
    """壁炉台面垂落常青松枝花环：台面横铺 + 两端翻过台唇垂落。"""
    xa, xb = lay.x0 + 0.075, lay.x1 - 0.075
    y_top = lay.garland_y
    rho = GAR_R + 0.004
    z_top = lay.mantel_z + rho
    z_end = 0.70
    n = 36
    path = []
    # 左侧垂落段（自下而上）
    yl = lay.front_y_l - GAR_R - 0.004
    path += [Vector((xa - 0.035, yl, z_end)), Vector((xa - 0.022, yl, 0.95)),
             Vector((xa - 0.008, yl, 1.14))]
    for k in range(7):
        ang = math.pi - (math.pi / 2.0) * k / 6.0
        path.append(Vector((xa, lay.front_y_l + rho * math.cos(ang),
                            lay.mantel_z + rho * math.sin(ang))))
    path.append(Vector((xa, y_top, z_top)))
    # 台面横铺段
    for i in range(1, n):
        x = _lerp(xa, xb, i / n)
        path.append(Vector((x, y_top + 0.012 * math.sin(x * 7.0),
                            z_top + 0.005 * (1.0 + math.sin(x * 11.0)))))
    path.append(Vector((xb, y_top, z_top)))
    # 右侧垂落段（自上而下：绕台唇前角，从台面翻到正面）
    for k in range(7):
        ang = math.pi / 2.0 + (math.pi / 2.0) * k / 6.0
        path.append(Vector((xb, lay.front_y_r + rho * math.cos(ang),
                            lay.mantel_z + rho * math.sin(ang))))
    yr = lay.front_y_r - GAR_R - 0.004
    path += [Vector((xb + 0.008, yr, 1.14)), Vector((xb + 0.022, yr, 0.95)),
             Vector((xb + 0.035, yr, z_end))]

    mb = _MB()
    mb.add(_p_tube(path, [GAR_R * 0.82] * len(path), segs=8), 0)
    core = bpy.data.objects.new("FEST_MantelGarland", mb.build(
        "FEST_GarlandCore", [M["pine"]], smooth=True, recalc=True))
    col.objects.link(core)

    # 沿路径的实例化松枝（整体沿"外法线"外推，避免针叶扎进台面/壁炉）
    dense = []
    for i in range(1, len(path)):
        seg = path[i] - path[i - 1]
        ln = seg.length
        cnt = max(1, int(ln / 0.02))
        for k in range(cnt):
            dense.append(path[i - 1].lerp(path[i], k / cnt))
    dense.append(path[-1])

    def out_normal(p):
        # 台面段：朝前上方（面向客厅）；垂落段：朝房间
        if p.z > lay.mantel_z - 0.01:
            return Vector((0.0, -0.85, 0.53)).normalized()
        return Vector((0.0, -1.0, 0.0))

    boughs, acc = [], 0.0
    for i in range(1, len(dense)):
        acc += (dense[i] - dense[i - 1]).length
        if acc < 0.058:
            continue
        acc = 0.0
        t = (dense[i] - dense[i - 1]).normalized()
        # 标架固定：side 始终朝房间（-Y），针叶只向前/上/下伸展，不向烟道贴面扎
        side = Vector((0.0, -1.0, 0.0))
        side = (side - t * side.dot(t))
        if side.length < 1e-6:
            side = t.orthogonal()
        side.normalize()
        upv = side.cross(t).normalized()
        Mx = Matrix((t, side, upv)).transposed() @ Matrix.Rotation(
            rnd.uniform(-0.35, 0.35), 3, 'X')
        ob = bpy.data.objects.new("FEST_GarlandBough", bough_me)
        ob.location = dense[i] + out_normal(dense[i]) * 0.030
        ob.rotation_euler = Mx.to_euler()
        s = rnd.uniform(0.11, 0.14)
        ob.scale = (s, s, s)
        col.objects.link(ob)
        boughs.append(ob)

    # 冬青果（3 颗一簇）
    berries, acc = [], 0.0
    for i in range(1, len(dense)):
        acc += (dense[i] - dense[i - 1]).length
        if acc < 0.21:
            continue
        acc = 0.0
        base = dense[i]
        nrm = out_normal(base)
        for k in range(3):
            off = Vector((rnd.uniform(-0.022, 0.022), rnd.uniform(-0.012, 0.012),
                          rnd.uniform(-0.018, 0.018)))
            ob = bpy.data.objects.new("FEST_HollyBerry", berry_me)
            ob.location = base + nrm * (GAR_R * 0.92) + off
            ob.scale = (0.016, 0.016, 0.016)
            col.objects.link(ob)
            berries.append(ob)

    # 暖金小灯珠
    lights, acc = [], 0.0
    for i in range(1, len(dense)):
        acc += (dense[i] - dense[i - 1]).length
        if acc < 0.24:
            continue
        acc = 0.0
        ob = bpy.data.objects.new("FEST_GarlandLight", bulb_me)
        ob.location = dense[i] + out_normal(dense[i]) * (GAR_R * 0.98)
        ob.rotation_euler = (math.radians(180.0), 0.0, rnd.uniform(0, 6.28))
        s = 0.013
        ob.scale = (s, s, s)
        col.objects.link(ob)
        _anim_glow(ob, rnd)
        lights.append(ob)

    info["garland"] = {"core": core, "boughs": len(boughs), "berries": len(berries),
                       "lights": len(lights), "length": sum(
                           (dense[i] - dense[i - 1]).length for i in range(1, len(dense)))}
    return core


def _build_wreath(col, M, lay, rnd, info, bough_me, berry_me, bow_me):
    cx = lay.fp_cx
    cz = lay.wreath_z
    cy = lay.wall_y - WREATH_TUBE - 0.008
    mb = _MB()
    mb.add(_p_torus(WREATH_RING, WREATH_TUBE * 0.85, 40, 10), 0)
    core = bpy.data.objects.new("FEST_WallWreath", mb.build(
        "FEST_WreathCore", [M["pine"]], smooth=True, recalc=True))
    core.location = (cx, cy, cz)
    core.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    col.objects.link(core)

    nb = 44
    boughs = []
    for i in range(nb):
        a = 2 * math.pi * i / nb + rnd.uniform(-0.05, 0.05)
        radial = Vector((math.cos(a), 0.0, math.sin(a)))
        tang = Vector((-math.sin(a), 0.0, math.cos(a)))
        d = (tang * math.cos(math.radians(24.0)) +
             radial * math.sin(math.radians(24.0))).normalized()
        out = Vector((0.0, -1.0, 0.0))
        side = d.cross(out).normalized()
        upv = side.cross(d).normalized()
        Mx = Matrix((d, side, upv)).transposed() @ Matrix.Rotation(
            rnd.uniform(-0.7, 0.7), 3, 'X')
        ob = bpy.data.objects.new("FEST_WreathBough", bough_me)
        ob.location = Vector((cx, cy, cz)) + radial * (WREATH_RING + rnd.uniform(-0.01, 0.02))
        ob.rotation_euler = Mx.to_euler()
        s = rnd.uniform(0.17, 0.20)
        ob.scale = (s, s, s)
        col.objects.link(ob)
        boughs.append(ob)

    berries = []
    for i in range(18):
        a = rnd.uniform(0, 2 * math.pi)
        rr = WREATH_RING + rnd.uniform(-0.045, 0.045)
        for k in range(3):
            ob = bpy.data.objects.new("FEST_WreathBerry", berry_me)
            ob.location = (cx + rr * math.cos(a) + rnd.uniform(-0.02, 0.02),
                           cy - WREATH_TUBE * 0.80,
                           cz + rr * math.sin(a) + rnd.uniform(-0.02, 0.02))
            ob.scale = (0.017, 0.017, 0.017)
            col.objects.link(ob)
            berries.append(ob)

    # 大红丝带蝴蝶结（挂在花环正下方，飘带自然下垂）
    bow = bpy.data.objects.new("FEST_WreathBow", bow_me)
    bow.location = (cx, cy - WREATH_TUBE * 0.9, cz - WREATH_RING - 0.02)
    bow.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    s = 0.46
    bow.scale = (s, s, s)
    bow.color = _rgba((0.72, 0.02, 0.03))
    col.objects.link(bow)

    info["wreath"] = {"core": core, "boughs": len(boughs), "berries": len(berries),
                      "bow": bow, "center": (cx, cy, cz)}
    return core


def _build_stockings(col, M, lay, rnd, info):
    xs = [lay.x0 + 0.269 + 0.337 * i for i in range(4)]
    objs = []
    for i, x in enumerate(xs):
        me = _make_stocking_mesh(M["stock_red"], M["stock_white"], rnd)
        ob = bpy.data.objects.new("FEST_Stocking", me)
        s = rnd.uniform(0.93, 1.06)
        y_front = lay._front_y(x)
        ob.location = (x, y_front - 0.078, lay.mantel_z - STOCK_TOP_OFF)
        ob.rotation_euler = (0.0, 0.0, math.radians(rnd.uniform(-7.0, 7.0)))
        ob.scale = (s, s, s)
        col.objects.link(ob)
        objs.append(ob)
    info["stockings"] = len(objs)
    info["stocking_objs"] = objs
    return objs


def _build_candles(col, M, lay, rnd, info):
    flame_me = _make_flame_mesh(M["flame"])
    # 前矮后高：正面视角下 5 根蜡烛的错落高度都能看到
    spec = [(lay.mx0 + 0.040, lay.y_back - 0.68, 0.13, 0.029),
            (lay.mx0 + 0.040, lay.y_back - 0.45, 0.21, 0.031),
            (lay.mx0 + 0.040, lay.y_back - 0.22, 0.29, 0.034),
            (lay.mx1 - 0.040, lay.y_back - 0.60, 0.16, 0.030),
            (lay.mx1 - 0.040, lay.y_back - 0.30, 0.25, 0.033)]
    taken, objs, lights = [], [], []
    for (x, y, h, r) in spec:
        cands = lay.mantel_cands(x, y, r)
        if not cands:
            cands = [(x, y)]
        px, py = lay.free_spot(cands, lay.mantel_z + 0.12, r + 0.02, taken, r * 2 + 0.035)
        taken.append((px, py))
        me = _make_candle_mesh(r, h, M["wax"], M["wick"], rnd)
        ob = bpy.data.objects.new("FEST_Candle", me)
        ob.location = (px, py, lay.mantel_z)
        col.objects.link(ob)
        objs.append(ob)
        fl = bpy.data.objects.new("FEST_CandleFlame", flame_me)
        fl.location = (px, py, lay.mantel_z + h + 0.010)
        fl.scale = (0.017, 0.017, 0.052)
        fl.rotation_euler = (0.0, 0.0, rnd.uniform(0, 6.28))
        col.objects.link(fl)
        li = bpy.data.lights.new("FEST_CandleLight", 'POINT')
        li.color = (1.0, 0.62, 0.26)
        li.energy = 3.2
        li.shadow_soft_size = 0.035
        lo = bpy.data.objects.new("FEST_CandleLight", li)
        lo.location = (px, py - 0.004, lay.mantel_z + h + 0.045)
        col.objects.link(lo)
        _anim_flame(fl, li, rnd, 3.2)
        lights.append(lo)
    info["candles"] = len(objs)
    info["candle_lights"] = len(lights)
    info["candle_objs"] = objs
    return objs


def _catenary_points(p0, p1, sag, n=48):
    """两端点间、垂度为 sag 的悬链线（数值求解 catenary 参数 a）。"""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    L = math.hypot(d.x, d.y)
    if L < 1e-6:
        return [p0.lerp(p1, i / n) for i in range(n + 1)]
    target = min(p0.z, p1.z) - sag

    def solve(a):
        s = 2.0 * math.sinh(L / (2.0 * a))
        if abs(s) < 1e-12:
            return None
        k = (p1.z - p0.z) / a
        u0 = (L - 2.0 * a * math.asinh(k / s)) / 2.0
        c = p0.z - a * math.cosh(u0 / a)
        return a + c, u0, c

    lo, hi = 0.05, 400.0
    for _ in range(90):
        mid = 0.5 * (lo + hi)
        r = solve(mid)
        if r is None:
            lo = mid
            continue
        if r[0] < target:
            lo = mid
        else:
            hi = mid
    a = 0.5 * (lo + hi)
    r = solve(a)
    if r is None:
        return [p0.lerp(p1, i / n) for i in range(n + 1)]
    _zmin, u0, c = r
    pts = []
    for i in range(n + 1):
        u = L * i / n
        z = a * math.cosh((u - u0) / a) + c
        t = u / L
        pts.append(Vector((p0.x + d.x * t, p0.y + d.y * t, z)))
    return pts


def _build_light_strings(col, M, lay, rnd, info, bulb_me):
    """2 条天花板木梁 → 窗框上方的 catenary 暖金小灯串。"""
    win_top = WIN["z_top"] + 0.28
    specs = [((-0.95, 1.95), (-0.10, None), 0.42),
             ((2.05, 1.95), (1.60, None), 0.38)]
    strands = []
    for si, (a_xy, b_xy, sag) in enumerate(specs):
        start = None
        for attempt in range(7):
            ax, ay = a_xy[0], a_xy[1] - 0.22 * attempt
            zc = lay.p.beam_z(ax, ay)
            start = Vector((ax, ay, zc - 0.004))
            ey = b_xy[1]
            wall_y = ROOM["y_max"]
            if ey is None:
                wall_y = lay.wall_y_at(b_xy[0], win_top, ROOM["y_max"])
                ey = wall_y
            end = Vector((b_xy[0], ey - 0.032, win_top))
            pts = _catenary_points(start, end, sag, n=56)
            ok = True
            for p in pts[6:-5]:
                if lay.p.inside(p) or not lay.p.clear(p, 0.03):
                    ok = False
                    break
            if ok:
                break
        cu = bpy.data.curves.new("FEST_LightStringWire", 'CURVE')
        cu.dimensions = '3D'
        sp = cu.splines.new('POLY')
        sp.points.add(len(pts) - 1)
        for cp, v in zip(sp.points, pts):
            cp.co = (v.x, v.y, v.z, 1.0)
        cu.bevel_depth = 0.0035
        cu.bevel_resolution = 2
        cu.use_fill_caps = True
        cu.materials.append(M["wire"])
        wire = bpy.data.objects.new("FEST_LightString", cu)
        col.objects.link(wire)

        bulbs, acc, total = [], 0.0, 0.0
        for i in range(1, len(pts)):
            seg = (pts[i] - pts[i - 1]).length
            acc += seg
            total += seg
            if acc >= 0.078:
                acc -= 0.078
                ob = bpy.data.objects.new("FEST_StringBulb", bulb_me)
                ob.location = pts[i] + Vector((0, 0, -0.024))
                ob.rotation_euler = (math.radians(180.0), 0.0, rnd.uniform(0, 6.28))
                s = rnd.uniform(0.015, 0.019)
                ob.scale = (s, s, s)
                col.objects.link(ob)
                _anim_glow(ob, rnd)
                bulbs.append(ob)
        strands.append({"wire": wire, "bulbs": len(bulbs), "length": total,
                        "start": tuple(start), "end": tuple(pts[-1]),
                        "wall_y": wall_y})
    info["light_strings"] = strands
    return strands


# ============================================================================
#  3) 地面与周边
# ============================================================================
def _build_floor(col, M, lay, rnd, info):
    # --- 红绿格纹编织地毯（工作台下方，Z=0.005）
    w, d, th = 2.60, 1.45, 0.004
    mb = _MB()
    mb.add(_p_box(w, d, th, z0=0.0), 0)
    rug = bpy.data.objects.new("FEST_Rug", mb.build(
        "FEST_RugMesh", [M["rug"]], smooth=False, recalc=True))
    rug.location = (WB["cx"], WB["cy"], 0.005)
    col.objects.link(rug)
    info["rug"] = rug

    # --- 一筐劈好的原木柴火
    bx, by = lay.basket_xy
    r0, r1, h = 0.21, 0.25, 0.26
    mb = _MB()
    mb.add(_p_cyl(r0, r1, h, segs=28, cap0=True, cap1=False), 0)
    mb.add(_p_cyl(r0 - 0.012, r1 - 0.014, 0.06, segs=28, cap0=False, cap1=False,
                  z0=h - 0.06, flip=True), 0)
    mb.add(_p_disc(r0 - 0.012, h - 0.06, 28), 0)
    mb.add(_p_torus(r1 - 0.008, 0.014, 28, 8), 0, offset=(0, 0, h))
    basket = bpy.data.objects.new("FEST_FirewoodBasket", mb.build(
        "FEST_BasketMesh", [M["wicker"]], smooth=True, recalc=False))
    basket.location = (bx, by, 0.0)
    col.objects.link(basket)

    logs = []
    n_logs = 11
    for i in range(n_logs):
        r = rnd.uniform(0.045, 0.066)
        ln = rnd.uniform(0.36, 0.50)
        arc = rnd.uniform(85.0, 130.0)
        me = _make_log_mesh(r, ln, arc, M["bark"], M["wood"])
        ob = bpy.data.objects.new("FEST_Firewood", me)
        a = 2 * math.pi * i / n_logs + rnd.uniform(-0.2, 0.2)
        rr = rnd.uniform(0.0, 0.085)
        tilt = math.radians(rnd.uniform(4.0, 17.0))
        base = Vector((bx + rr * math.cos(a), by + rr * math.sin(a), h - 0.055))
        dirv = Vector((math.sin(tilt) * math.cos(a), math.sin(tilt) * math.sin(a),
                       math.cos(tilt)))
        q = Vector((0, 0, 1)).rotation_difference(dirv)
        Mx = q.to_matrix() @ Matrix.Rotation(rnd.uniform(0, 6.28), 3, 'Z')
        ob.location = base
        ob.rotation_euler = Mx.to_euler()
        col.objects.link(ob)
        logs.append(ob)
    info["firewood"] = {"basket": basket, "logs": len(logs)}
    return rug


# ============================================================================
#  对外入口
# ============================================================================
def build_festive(scene):
    """构建全部圣诞装饰，返回统计信息 dict（Collection = 'Festive_Decor'）。"""
    rnd = random.Random(20241225)
    col = _ensure_col(scene, COL_NAME)
    _purge_collection(col)

    # 自适应坐标必须在创建本模块任何对象之前探测完成
    lay = _Layout(_Probe(scene))
    M = _make_materials()

    info = {"collection": col, "collection_name": COL_NAME}
    bough_me = _make_bough_mesh(M["pine"], M["snow"])
    bulb_me = _make_bulb_mesh(M["bulb"], M["gold"])
    bead_me = _make_bead_mesh(M["gold"])
    berry_me = _make_berry_mesh(M["berry"])
    bow_me = _make_bow_mesh(M["bow"])

    _build_tree(col, M, rnd, info, lay)
    _build_garland(col, M, lay, rnd, info, bough_me, bulb_me, berry_me)
    _build_wreath(col, M, lay, rnd, info, bough_me, berry_me, bow_me)
    _build_stockings(col, M, lay, rnd, info)
    _build_candles(col, M, lay, rnd, info)
    _build_light_strings(col, M, lay, rnd, info, bulb_me)
    _build_floor(col, M, lay, rnd, info)

    info["materials"] = sorted({m.name for m in M.values()})
    info["layout"] = {"mantel_z": lay.mantel_z, "garland_y": lay.garland_y,
                      "front_y": lay.front_y, "wall_y": lay.wall_y,
                      "mantel_x": (lay.mx0, lay.mx1), "skirt_r": lay.skirt_r,
                      "basket_xy": lay.basket_xy, "notes": lay.notes}
    info["object_count"] = len(col.objects)
    return info


# ============================================================================
#  自测（纯 CPU、零渲染、零 GPU）
# ============================================================================
def _proxy_room(scene):
    """仅供自测的代理房间：地面/墙/天花/壁炉(体+台板+烟道)/窗框/工作台/木梁。"""
    col = _ensure_col(scene, "PROXY_Room")

    def box(name, x0, x1, y0, y1, z0, z1):
        v, f = _p_box(x1 - x0, y1 - y0, z1 - z0)
        me = bpy.data.meshes.new(name)
        me.from_pydata([(p[0] + (x0 + x1) / 2.0, p[1] + (y0 + y1) / 2.0, p[2] + z0)
                        for p in v], [], f)
        me.update()
        ob = bpy.data.objects.new(name, me)
        col.objects.link(ob)

    R, fp, win, wb = ROOM, FP, WIN, WB
    box("floor", R["x_min"], R["x_max"], R["y_min"], R["y_max"], -0.1, 0.0)
    box("ceil", R["x_min"], R["x_max"], R["y_min"], R["y_max"], R["z_max"], R["z_max"] + 0.1)
    box("wall_back", R["x_min"], R["x_max"], R["y_max"], R["y_max"] + 0.1, 0.0, R["z_max"])
    box("wall_front", R["x_min"], R["x_max"], R["y_min"] - 0.1, R["y_min"], 0.0, R["z_max"])
    box("wall_l", R["x_min"] - 0.1, R["x_min"], R["y_min"], R["y_max"], 0.0, R["z_max"])
    box("wall_r", R["x_max"], R["x_max"] + 0.1, R["y_min"], R["y_max"], 0.0, R["z_max"])
    x0, x1 = fp["cx"] - fp["w"] / 2.0, fp["cx"] + fp["w"] / 2.0
    y0, y1 = fp["cy"] - fp["d"] / 2.0, fp["cy"] + fp["d"] / 2.0
    box("fp_body", x0, x1, y0, y1, 0.0, fp["mantel_z"] - 0.08)
    box("fp_mantel", x0 - 0.05, x1 + 0.05, y0 - 0.06, y1, fp["mantel_z"] - 0.08, fp["mantel_z"])
    box("fp_breast", x0 + 0.18, x1 - 0.18, y0 + 0.16, y1, fp["mantel_z"], R["z_max"])
    box("fp_hearth", x0 - 0.10, x1 + 0.10, y0 - 0.25, y0, 0.0, 0.05)
    box("win_frame", win["cx"] - win["w"] / 2.0 - 0.06, win["cx"] + win["w"] / 2.0 + 0.06,
        win["y"] - 0.05, win["y"], win["z_bot"] - 0.06, win["z_top"] + 0.06)
    box("bench", wb["cx"] - wb["w"] / 2.0, wb["cx"] + wb["w"] / 2.0,
        wb["cy"] - wb["d"] / 2.0, wb["cy"] + wb["d"] / 2.0, 0.0, wb["top_z"])
    box("beam_a", R["x_min"], R["x_max"], 1.53, 1.67, R["z_max"] - 0.18, R["z_max"])
    box("beam_b", R["x_min"], R["x_max"], -0.40, -0.26, R["z_max"] - 0.18, R["z_max"])
    return col


def _world_bbox(ob):
    pts = []
    try:
        mw = ob.matrix_world
        if ob.type in {'MESH', 'CURVE'} and ob.bound_box:
            pts = [mw @ Vector(c) for c in ob.bound_box]
    except Exception:
        return None
    if not pts:
        return None
    return (Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
            Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))))


def _extent(ob, step=1):
    """由真实顶点（而非 bbox 角点）求世界坐标范围，避免旋转造成的虚高。"""
    try:
        mw = ob.matrix_world
        if ob.type == 'MESH':
            src = [v.co.copy() for v in ob.data.vertices]
        elif ob.type == 'CURVE':
            src = [Vector(p.co[:3]) for sp in ob.data.splines for p in sp.points]
        else:
            return None
    except Exception:
        return None
    if not src:
        return None
    st = max(1, int(step))
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for i in range(0, len(src), st):
        p = mw @ src[i]
        lo.x = min(lo.x, p.x)
        lo.y = min(lo.y, p.y)
        lo.z = min(lo.z, p.z)
        hi.x = max(hi.x, p.x)
        hi.y = max(hi.y, p.y)
        hi.z = max(hi.z, p.z)
    return lo, hi


def _world_points(ob, step=1):
    try:
        mw = ob.matrix_world
        if ob.type == 'MESH':
            src = [v.co.copy() for v in ob.data.vertices]
        elif ob.type == 'CURVE':
            src = [Vector(p.co[:3]) for sp in ob.data.splines for p in sp.points]
        else:
            return []
    except Exception:
        return []
    st = max(1, int(step))
    return [mw @ src[i] for i in range(0, len(src), st)]


def _validate(scene, info, tag):
    errs = []
    col = info["collection"]
    try:
        scene.view_layers[0].update()
    except Exception:
        pass
    R = ROOM
    lay = info.get("layout", {})
    mantel_z = lay.get("mantel_z", FP["mantel_z"])
    front_y = lay.get("front_y", FP["cy"] - FP["d"] / 2.0)
    wall_y = lay.get("wall_y", R["y_max"])
    tol = 0.02
    n_anim = 0

    for ob in col.objects:
        bb = _world_bbox(ob)
        if bb is not None:
            lo, hi = bb
            if (lo.x < R["x_min"] - tol or hi.x > R["x_max"] + tol or
                    lo.y < R["y_min"] - tol or hi.y > R["y_max"] + tol or
                    lo.z < -tol or hi.z > R["z_max"] + tol):
                errs.append("out of room: %s %s %s" % (ob.name, tuple(round(c, 3) for c in lo),
                                                       tuple(round(c, 3) for c in hi)))
        if ob.animation_data and ob.animation_data.action:
            n_anim += 1
        if ob.type == 'MESH':
            for m in ob.data.materials:
                if m is None or not m.use_nodes:
                    errs.append("bad material on %s" % ob.name)
                    continue
                nt = m.node_tree
                if not any(n.bl_idname == "ShaderNodeOutputMaterial" for n in nt.nodes):
                    errs.append("no output node in %s" % m.name)
                if not any(n.bl_idname == "ShaderNodeBsdfPrincipled" for n in nt.nodes):
                    errs.append("no principled in %s" % m.name)

    # ---------------- 动画：1-240 帧呼吸闪烁 + 烛火微颤 ----------------
    n_glow, n_energy, n_scale = 0, 0, 0
    for ob in col.objects:
        ad = ob.animation_data
        if not (ad and ad.action):
            continue
        try:
            fcs = list(ad.action.fcurves)
        except Exception:
            fcs = []
        for fc in fcs:
            kfs = fc.keyframe_points
            if len(kfs) < 2:
                continue
            if kfs[0].co[0] > FRAME_START + 0.01 or kfs[-1].co[0] < FRAME_END - 0.01:
                errs.append("anim range %s on %s" % (fc.data_path, ob.name))
                continue
            if fc.data_path == "color" and fc.array_index == 3:
                n_glow += 1
            elif fc.data_path == "scale":
                n_scale += 1
    for li in bpy.data.lights:
        ad = li.animation_data
        if ad and ad.action:
            try:
                for fc in ad.action.fcurves:
                    if fc.data_path == "energy":
                        n_energy += 1
            except Exception:
                pass
    if n_glow < 80:
        errs.append("breathing glow fcurves < 80 (%d)" % n_glow)
    if n_scale < 5:
        errs.append("candle flame fcurves < 5 (%d)" % n_scale)
    if n_energy < 5:
        errs.append("candle light energy fcurves < 5 (%d)" % n_energy)

    # ---------------- 数量要求 ----------------
    if info.get("ornaments", 0) < 45:
        errs.append("ornaments < 45 (%s)" % info.get("ornaments"))
    if info.get("tree_lights", 0) < 80:
        errs.append("tree lights < 80 (%s)" % info.get("tree_lights"))
    if not (12 <= info.get("gift_boxes", 0) <= 16):
        errs.append("gift count out of 12..16 (%s)" % info.get("gift_boxes"))
    if info.get("stockings", 0) != 4:
        errs.append("stockings != 4")
    if info.get("candles", 0) != 5:
        errs.append("candles != 5")
    if len(info.get("light_strings", [])) != 2:
        errs.append("light strings != 2")
    if n_anim < 80:
        errs.append("animated objects < 80 (%s)" % n_anim)

    st = info.get("star")
    if st is not None:
        e = _extent(st)
        if e and e[1].z > TREE["height"] + 0.01:
            errs.append("star top %.3f > tree height" % e[1].z)

    # ---------------- 树冠 / 松枝 / 礼盒 ----------------
    boughs = [o for o in col.objects if o.name.startswith("FEST_Bough")]
    bpts = []
    for o in boughs[::2]:
        bpts += _world_points(o, 3)
    tcx, tcy = TREE["cx"], TREE["cy"]
    max_r = max(math.hypot(p.x - tcx, p.y - tcy) for p in bpts)
    min_z = min(p.z for p in bpts)
    if max_r > TREE["base_r"] + 0.06:
        errs.append("tree crown radius %.3f > base_r+0.06" % max_r)
    gift_top = info.get("gift_max_top", 0.3)
    if min_z < gift_top - 0.02:
        errs.append("bough min z %.3f below gift top %.3f" % (min_z, gift_top))

    gifts = [o for o in col.objects if o.name == "FEST_Gift" or
             (o.name.startswith("FEST_Gift") and not o.name.startswith("FEST_GiftBow"))]
    for g in gifts:
        e = _extent(g)
        if e is None:
            continue
        lo, hi = e
        if abs(g.location.z - SKIRT_H) < 1e-4 and abs(lo.z - SKIRT_H) > 0.003:
            errs.append("gift not on skirt: %s zmin=%.4f" % (g.name, lo.z))
        for p in bpts:
            if (lo.x - 0.01 <= p.x <= hi.x + 0.01 and lo.y - 0.01 <= p.y <= hi.y + 0.01 and
                    lo.z - 0.01 <= p.z <= hi.z + 0.01):
                errs.append("gift intersects bough: %s" % g.name)
                break
    gl = info.get("gift_list", [])
    for i in range(len(gl)):
        for j in range(i + 1, len(gl)):
            a, b = gl[i], gl[j]
            if abs(a["z"] - b["z"]) < 1e-6 and \
                    math.hypot(a["x"] - b["x"], a["y"] - b["y"]) < a["rho"] + b["rho"] - 0.001:
                errs.append("gifts overlap: %d/%d" % (i, j))
    for g in gl:
        r = math.hypot(g["x"] - tcx, g["y"] - tcy)
        if r - g["rho"] < 0.085:
            errs.append("gift too close to trunk: r=%.3f" % r)
        if r + g["rho"] > SKIRT_R - 0.03:
            errs.append("gift off skirt edge: r=%.3f" % r)

    # ---------------- 壁炉区：贴靠关系（真实顶点范围） ----------------
    for o in col.objects:
        nm = o.name
        e = _extent(o)
        if e is None:
            continue
        lo, hi = e
        if nm.startswith("FEST_Candle") and not nm.startswith("FEST_CandleLight") and \
                not nm.startswith("FEST_CandleFlame"):
            if abs(lo.z - mantel_z) > 0.003:
                errs.append("candle not on mantel: %s zmin=%.4f" % (nm, lo.z))
            mxx = lay.get("mantel_x", (FP["cx"] - FP["w"] / 2.0 - 0.125,
                                       FP["cx"] + FP["w"] / 2.0 + 0.125))
            if lo.x < mxx[0] - 0.002 or hi.x > mxx[1] + 0.002:
                errs.append("candle off mantel in x: %s [%.3f,%.3f] vs [%.3f,%.3f]"
                            % (nm, lo.x, hi.x, mxx[0], mxx[1]))
            if hi.z > mantel_z + 0.36:
                errs.append("candle too tall: %s" % nm)
        elif nm.startswith("FEST_Stocking"):
            if hi.y > front_y + 0.002:
                errs.append("stocking penetrates fireplace: %s ymax=%.4f front=%.4f"
                            % (nm, hi.y, front_y))
            if hi.z > mantel_z + 0.002:
                errs.append("stocking above mantel top: %s" % nm)
        elif nm.startswith("FEST_WallWreath"):
            if hi.y > wall_y + 0.002:
                errs.append("wreath penetrates wall: ymax=%.4f wall=%.4f" % (hi.y, wall_y))
            if lo.z < mantel_z + 0.03:
                errs.append("wreath touches mantel: zmin=%.4f" % lo.z)
        elif nm.startswith("FEST_WreathBow"):
            if hi.y > wall_y + 0.002:
                errs.append("wreath bow penetrates wall: ymax=%.4f" % hi.y)
            if lo.z < mantel_z + 0.02:
                errs.append("wreath bow touches mantel: zmin=%.4f" % lo.z)
        elif nm.startswith("FEST_FirewoodBasket"):
            if abs(lo.z) > 0.002:
                errs.append("basket not on floor: zmin=%.4f" % lo.z)
        elif nm.startswith("FEST_Firewood"):
            if lo.z < 0.18:
                errs.append("firewood below basket floor: %s zmin=%.4f" % (nm, lo.z))
        elif nm.startswith("FEST_Rug"):
            if abs(lo.z - 0.005) > 0.002:
                errs.append("rug z=%.4f (want 0.005)" % lo.z)

    # ---------------- 灯串锚点 ----------------
    for s in info.get("light_strings", []):
        sx, sy, sz = s["start"]
        ex, ey, ez = s["end"]
        wy = s.get("wall_y", R["y_max"])
        if not (R["z_max"] - 0.30 <= sz <= R["z_max"] + 0.001):
            errs.append("string start z=%.3f not at ceiling/beam" % sz)
        if not (wy - 0.06 <= ey <= wy + 0.005):
            errs.append("string end not on wall: y=%.3f wall=%.3f" % (ey, wy))
        if ez < WIN["z_top"]:
            errs.append("string end below window top: z=%.3f" % ez)

    # ---------------- 隐藏本集合后，对房间几何做穿透探测 ----------------
    try:
        col.hide_viewport = True
        scene.view_layers[0].update()
        pr = _Probe(scene)
        checks = []
        for o in col.objects:
            nm = o.name
            if nm.startswith("FEST_Bough"):
                step = 8
            elif nm.startswith(("FEST_Bead", "FEST_TreeLight", "FEST_Ornament",
                                "FEST_StringBulb", "FEST_GarlandLight", "FEST_HollyBerry",
                                "FEST_WreathBerry")):
                step = 40
            elif nm.startswith(("FEST_GarlandBough", "FEST_WreathBough")):
                step = 5
            else:
                step = 2
            for p in _world_points(o, step):
                checks.append((nm, p))
        bad = {}
        for nm, p in checks:
            if pr.inside(p):
                bad[nm] = bad.get(nm, 0) + 1
        for nm, cnt in sorted(bad.items()):
            errs.append("penetrates room geometry: %s (%d sample points)" % (nm, cnt))
    except Exception as ex:
        errs.append("penetration probe failed: %r" % (ex,))
    finally:
        try:
            col.hide_viewport = False
            scene.view_layers[0].update()
        except Exception:
            pass

    info["_stats"] = {"crown_max_r": round(max_r, 3), "bough_min_z": round(min_z, 3),
                      "probe_points": len(checks) if 'checks' in dir() else 0,
                      "glow_fcurves": n_glow, "flame_fcurves": n_scale,
                      "light_fcurves": n_energy}
    print("[%s] objects=%d boughs=%d ornaments=%d beads=%d tree_lights=%d gifts=%d "
          "garland=%s wreath=%s stockings=%d candles=%d strings=%s animated=%d"
          % (tag, len(col.objects), info.get("boughs", 0), info.get("ornaments", 0),
             info.get("beads", 0), info.get("tree_lights", 0), info.get("gift_boxes", 0),
             info.get("garland", {}).get("boughs"), info.get("wreath", {}).get("boughs"),
             info.get("stockings", 0), info.get("candles", 0),
             [s["bulbs"] for s in info.get("light_strings", [])], n_anim))
    print("[%s] layout=%s" % (tag, info.get("layout")))
    print("[%s] stats=%s" % (tag, info.get("_stats")))
    return errs

def _selftest():
    import time
    t0 = time.time()
    print("=== mod_festive selftest (CPU only) ===")
    all_errs = []

    # --- pass 1: 带代理房间（验证自适应坐标 + 穿模检查）
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = FRAME_START, FRAME_END
    _proxy_room(scene)
    info = build_festive(scene)
    all_errs += ["[proxy] " + e for e in _validate(scene, info, "proxy-room")]

    # --- 可选: 纯 CPU 低采样预览渲染（默认关闭；严禁 GPU / 高采样）
    if os.environ.get("FESTIVE_PREVIEW") and not all_errs:
        scene.render.engine = 'CYCLES'
        scene.cycles.device = 'CPU'
        scene.cycles.samples = int(os.environ.get("FESTIVE_PREVIEW_SAMPLES", "6"))
        scene.cycles.use_denoising = False
        scene.render.resolution_x = 480
        scene.render.resolution_y = 270
        scene.render.resolution_percentage = 100
        cam = bpy.data.cameras.new("preview")
        cam.lens = 24.0
        co = bpy.data.objects.new("preview", cam)
        co.location = (-1.9, -2.3, 1.55)
        co.rotation_euler = (math.radians(80.0), 0.0, math.radians(-40.0))
        scene.collection.objects.link(co)
        scene.camera = co
        scene.render.filepath = os.environ.get("FESTIVE_PREVIEW_PATH",
                                               "/tmp/festive_preview.png")
        bpy.ops.render.render(write_still=True)
        print("preview written:", scene.render.filepath)

    # --- pass 2: 空场景（验证探测回退路径不报错）
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = FRAME_START, FRAME_END
    info2 = build_festive(scene)
    all_errs += ["[empty] " + e for e in _validate(scene, info2, "empty-scene")]

    print("build time: %.1fs" % (time.time() - t0))
    if all_errs:
        print("SELFTEST FAILED:")
        for e in all_errs[:40]:
            print("  -", e)
        raise SystemExit(1)
    print("SELFTEST OK")


if __name__ == "__main__":
    _selftest()
