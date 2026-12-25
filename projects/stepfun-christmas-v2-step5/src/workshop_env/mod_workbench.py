# -*- coding: utf-8 -*-
# ============================================================================
#  mod_workbench.py — 《圣诞老人的百年玩具工坊》核心场景：百年胡桃木玩具匠工作台
#  Blender 4.3 (4.3.2 ARM64) / 单位: 米 / Z 向上
#  导出:  build_workbench(scene=None) -> dict   (Collection: 'Hero_Workbench')
#  ⚠️ 本模块只做几何/材质构建，绝不触发任何渲染（纯 CPU 校验）。
# ============================================================================
import math
import os
import sys

import bpy
import bmesh
from mathutils import Vector, Matrix

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import world_spec as WS  # noqa: E402

TABLE_Z = float(WS.WORKBENCH["top_z"])          # 0.82
TABLE_CX = float(WS.WORKBENCH["cx"])            # -0.15
TABLE_CY = float(WS.WORKBENCH["cy"])            # 0.45
TABLE_W = float(WS.WORKBENCH["w"])              # 2.15
TABLE_D = float(WS.WORKBENCH["d"])              # 0.96

_MATS = {}


# ============================================================================
#  0. 节点小工具（全部使用 Blender 4.3 合法节点）
# ============================================================================
def _set(node, key, val):
    if key in node.inputs:
        node.inputs[key].default_value = val


def _sock(nt, src, dst):
    if isinstance(src, bpy.types.NodeSocket):
        nt.links.new(src, dst)
    elif src is not None:
        try:
            dst.default_value = src
        except Exception:
            pass


def _math(nt, op, a, b=None, c=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    _sock(nt, a, n.inputs[0])
    if b is not None:
        _sock(nt, b, n.inputs[1])
    if c is not None:
        _sock(nt, c, n.inputs[2])
    return n.outputs[0]


def _mixcol(nt, fac, a, b, blend="MIX"):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = blend
    n.clamp_factor = True
    _sock(nt, fac, n.inputs[0])
    _sock(nt, a, n.inputs[6])
    _sock(nt, b, n.inputs[7])
    return n.outputs[2]


def _mixf(nt, fac, a, b):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "FLOAT"
    n.clamp_factor = True
    _sock(nt, fac, n.inputs[0])
    _sock(nt, a, n.inputs[2])
    _sock(nt, b, n.inputs[3])
    return n.outputs[0]


def _ramp(nt, fac, stops):
    n = nt.nodes.new("ShaderNodeValToRGB")
    cr = n.color_ramp
    while len(cr.elements) < len(stops):
        cr.elements.new(0.5)
    for el, (pos, col) in zip(cr.elements, stops):
        el.position = pos
        el.color = (col[0], col[1], col[2], 1.0)
    _sock(nt, fac, n.inputs["Fac"])
    return n.outputs["Color"]


# ============================================================================
#  1. 材质
# ============================================================================
def _pbr(name, color=(0.8, 0.8, 0.8), metallic=0.0, rough=0.5, coat=0.0, coat_rough=0.05,
         emit=None, emit_strength=0.0, transmission=0.0, alpha=1.0, ior=1.45, spec=0.5):
    if name in _MATS:
        return _MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (420, 0)
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    b.location = (100, 0)
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
    _set(b, "Base Color", (color[0], color[1], color[2], 1.0))
    _set(b, "Metallic", metallic)
    _set(b, "Roughness", rough)
    _set(b, "Coat Weight", coat)
    _set(b, "Coat Roughness", coat_rough)
    _set(b, "Transmission Weight", transmission)
    _set(b, "Alpha", alpha)
    _set(b, "IOR", ior)
    _set(b, "Specular IOR Level", spec)
    if emit is not None:
        _set(b, "Emission Color", (emit[0], emit[1], emit[2], 1.0))
        _set(b, "Emission Strength", emit_strength)
    try:
        m.diffuse_color = (color[0], color[1], color[2], 1.0)
        m.metallic = metallic
        m.roughness = rough
    except Exception:
        pass
    _MATS[name] = m
    return m


def mat_walnut(name="WB_Walnut", c_dark=(0.075, 0.032, 0.014), c_mid=(0.20, 0.092, 0.040),
               c_light=(0.34, 0.18, 0.085), grain_scale=1.0, wear=0.6, rough_base=0.52):
    """百年胡桃木：程序化年轮 + 纤维 + 磨损（发亮/发白）+ 轻微清漆。"""
    if name in _MATS:
        return _MATS[name]
    m = _pbr(name, c_mid, rough=rough_base)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    off = nt.nodes.new("ShaderNodeMath")
    off.operation = "MULTIPLY"
    off.inputs[1].default_value = 41.7
    nt.links.new(oi.outputs["Random"], off.inputs[0])
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(off.outputs[0], comb.inputs["X"])
    nt.links.new(off.outputs[0], comb.inputs["Y"])
    nt.links.new(off.outputs[0], comb.inputs["Z"])
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.45 * grain_scale, 6.5 * grain_scale, 6.5 * grain_scale)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(comb.outputs[0], mp.inputs["Location"])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "RINGS"
    wave.rings_direction = "X"
    wave.inputs["Scale"].default_value = 2.2
    wave.inputs["Distortion"].default_value = 7.5
    wave.inputs["Detail"].default_value = 4.0
    wave.inputs["Detail Scale"].default_value = 1.2
    wave.inputs["Detail Roughness"].default_value = 0.6
    nt.links.new(mp.outputs[0], wave.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 9.0
    noise.inputs["Detail"].default_value = 10.0
    noise.inputs["Roughness"].default_value = 0.7
    noise.inputs["Distortion"].default_value = 0.8
    nt.links.new(mp.outputs[0], noise.inputs["Vector"])

    fac = _mixf(nt, 0.45, wave.outputs["Fac"], noise.outputs["Fac"])
    grain = _ramp(nt, fac, [(0.18, c_dark), (0.52, c_mid), (0.86, c_light)])

    wn = nt.nodes.new("ShaderNodeTexNoise")
    wn.inputs["Scale"].default_value = 2.6
    wn.inputs["Detail"].default_value = 5.0
    wn.inputs["Roughness"].default_value = 0.55
    nt.links.new(tc.outputs["Object"], wn.inputs["Vector"])
    wfac = _ramp(nt, wn.outputs["Fac"], [(0.42, (0.0, 0.0, 0.0)), (0.72, (1.0, 1.0, 1.0))])
    wfac = _math(nt, "MULTIPLY", wfac, wear)

    worn_col = _mixcol(nt, 0.55, grain, (0.46, 0.29, 0.16, 1.0))
    col = _mixcol(nt, wfac, grain, worn_col)
    nt.links.new(col, b.inputs["Base Color"])
    rough = _mixf(nt, wfac, rough_base, 0.26)
    nt.links.new(rough, b.inputs["Roughness"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.002
    nt.links.new(fac, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    _set(b, "Coat Weight", 0.25)
    _set(b, "Coat Roughness", 0.12)
    return m


def mat_blueprint():
    """羊皮纸玩具蓝图：程序化网格线 + 同心圆 + 方框 + 十字中心线。"""
    if "WB_Parchment" in _MATS:
        return _MATS["WB_Parchment"]
    m = _pbr("WB_Parchment", (0.78, 0.68, 0.48), rough=0.72)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")

    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 6.0
    n1.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], n1.inputs["Vector"])
    paper = _ramp(nt, n1.outputs["Fac"], [(0.25, (0.60, 0.48, 0.29)), (0.75, (0.87, 0.77, 0.56))])

    wx = nt.nodes.new("ShaderNodeTexWave")
    wx.wave_type = "BANDS"
    wx.bands_direction = "X"
    wx.inputs["Scale"].default_value = 7.85
    wx.inputs["Distortion"].default_value = 0.0
    wy = nt.nodes.new("ShaderNodeTexWave")
    wy.wave_type = "BANDS"
    wy.bands_direction = "Y"
    wy.inputs["Scale"].default_value = 7.85
    wy.inputs["Distortion"].default_value = 0.0
    nt.links.new(tc.outputs["Object"], wx.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], wy.inputs["Vector"])
    lx = _math(nt, "GREATER_THAN", wx.outputs["Fac"], 0.986)
    ly = _math(nt, "GREATER_THAN", wy.outputs["Fac"], 0.986)
    grid = _math(nt, "MAXIMUM", lx, ly)

    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    ax = _math(nt, "ABSOLUTE", sep.outputs["X"])
    ay = _math(nt, "ABSOLUTE", sep.outputs["Y"])

    # 同心圆环（玩具图纸上的圆形轮廓）
    sx = _math(nt, "MULTIPLY", sep.outputs["X"], sep.outputs["X"])
    sy = _math(nt, "MULTIPLY", sep.outputs["Y"], sep.outputs["Y"])
    ln = _math(nt, "SQRT", _math(nt, "ADD", sx, sy))
    rings = None
    for rad, wdt in ((0.105, 0.0016), (0.062, 0.0013)):
        d = _math(nt, "ABSOLUTE", _math(nt, "SUBTRACT", ln, rad))
        ring = _math(nt, "LESS_THAN", d, wdt)
        rings = ring if rings is None else _math(nt, "MAXIMUM", rings, ring)

    # 方框
    mx = _math(nt, "MAXIMUM", ax, ay)
    rect = _math(nt, "MULTIPLY", _math(nt, "GREATER_THAN", mx, 0.136),
                 _math(nt, "LESS_THAN", mx, 0.1392))
    # 十字中心线
    cross = _math(nt, "MAXIMUM", _math(nt, "LESS_THAN", ax, 0.0011),
                  _math(nt, "LESS_THAN", ay, 0.0011))
    # 标题栏
    tl = _math(nt, "MULTIPLY",
               _math(nt, "MULTIPLY", _math(nt, "GREATER_THAN", ax, 0.105),
                     _math(nt, "LESS_THAN", ax, 0.155)),
               _math(nt, "MULTIPLY", _math(nt, "GREATER_THAN", ay, 0.100),
                     _math(nt, "LESS_THAN", ay, 0.125)))

    mask = _math(nt, "MAXIMUM", _math(nt, "MAXIMUM", _math(nt, "MULTIPLY", grid, 0.55), rings),
                 _math(nt, "MAXIMUM", _math(nt, "MAXIMUM", rect, cross), tl))
    col = _mixcol(nt, _math(nt, "MULTIPLY", mask, 0.88), paper, (0.07, 0.12, 0.25, 1.0))
    nt.links.new(col, b.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.001
    nt.links.new(n1.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def mat_steam():
    """极淡热气：噪声 × 纵向渐隐 → Alpha。"""
    if "WB_Steam" in _MATS:
        return _MATS["WB_Steam"]
    m = _pbr("WB_Steam", (1.0, 1.0, 1.0), rough=1.0, emit=(1.0, 0.97, 0.92), emit_strength=0.25)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (22.0, 22.0, 9.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.6
    nz.inputs["Detail"].default_value = 3.0
    nz.inputs["Distortion"].default_value = 1.6
    nt.links.new(mp.outputs[0], nz.inputs["Vector"])
    grad = _math(nt, "SUBTRACT", 1.0, _math(nt, "DIVIDE", sep.outputs["Z"], 0.11), clamp=True)
    grad = _math(nt, "MULTIPLY", grad, _math(nt, "DIVIDE", sep.outputs["Z"], 0.012), clamp=True)
    a = _math(nt, "MULTIPLY", _math(nt, "MULTIPLY", nz.outputs["Fac"], grad), 0.26, clamp=True)
    nt.links.new(a, b.inputs["Alpha"])
    try:
        m.blend_method = "BLEND"
    except Exception:
        pass
    try:
        m.surface_render_method = "BLENDED"
    except Exception:
        pass
    return m


# ============================================================================
#  2. 几何小工具（全部 bmesh，无 bpy.ops，CPU 友好）
# ============================================================================
def _finish(bm, name, col, mats, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1),
            smooth=True, sharp=40.0, recalc=True):
    if recalc:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if smooth:
        lim = math.radians(sharp)
        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            if len(e.link_faces) == 2:
                try:
                    ang = e.calc_face_angle()
                except Exception:
                    ang = 0.0
                e.smooth = ang < lim
            else:
                e.smooth = False
    else:
        for f in bm.faces:
            f.smooth = False
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if not isinstance(mats, (list, tuple)):
        mats = [mats]
    for m in mats:
        if m is not None:
            me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = rot
    ob.scale = scale
    if parent is not None:
        ob.parent = parent
    return ob


def _box_bm(sx, sy, sz, bevel=0.0, segs=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts[:])
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=segs,
                        profile=0.5, affect="EDGES")
    return bm


def _cyl_bm(r, h, segs=24, r2=None, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                          radius1=r, radius2=(r if r2 is None else r2), depth=h)
    if bevel > 0.0:
        edges = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-6]
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=2, profile=0.5, affect="EDGES")
    return bm


def _sphere_bm(r, u=24, v=12, scale=(1, 1, 1)):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=r)
    if scale != (1, 1, 1):
        bmesh.ops.scale(bm, vec=scale, verts=bm.verts[:])
    return bm


def _torus_bm(R, r, seg_major=32, seg_minor=10):
    bm = bmesh.new()
    rings = []
    for i in range(seg_major):
        a = 2 * math.pi * i / seg_major
        ring = []
        for j in range(seg_minor):
            b = 2 * math.pi * j / seg_minor
            ring.append(bm.verts.new(((R + r * math.cos(b)) * math.cos(a),
                                      (R + r * math.cos(b)) * math.sin(a),
                                      r * math.sin(b))))
        rings.append(ring)
    for i in range(seg_major):
        r1 = rings[i]
        r2 = rings[(i + 1) % seg_major]
        for j in range(seg_minor):
            j2 = (j + 1) % seg_minor
            bm.faces.new((r1[j], r2[j], r2[j2], r1[j2]))
    return bm


def _lathe_bm(profile, segs=32, cap_bottom=True, cap_top=True, closed=False):
    bm = bmesh.new()
    rings = []
    for (r, z) in profile:
        if r < 1e-6:
            rings.append([bm.verts.new((0.0, 0.0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / segs),
                                        r * math.sin(2 * math.pi * i / segs), z))
                          for i in range(segs)])
    pairs = [(rings[j], rings[j + 1]) for j in range(len(rings) - 1)]
    if closed:
        pairs.append((rings[-1], rings[0]))
    for a, b in pairs:
        for i in range(segs):
            i2 = (i + 1) % segs
            if len(a) == 1 and len(b) == 1:
                continue
            if len(a) == 1:
                bm.faces.new((a[0], b[i2], b[i]))
            elif len(b) == 1:
                bm.faces.new((a[i], a[i2], b[0]))
            else:
                bm.faces.new((a[i], a[i2], b[i2], b[i]))
    if not closed:
        if cap_bottom and len(rings[0]) > 1:
            bm.faces.new(list(reversed(rings[0])))
        if cap_top and len(rings[-1]) > 1:
            bm.faces.new(rings[-1])
    return bm


def _tube_bm(pts, radius, segs=10, cap=True, radii=None):
    bm = bmesh.new()
    pts = [Vector(p) for p in pts]
    n = len(pts)
    rings = []
    prev_n = None
    for i, p in enumerate(pts):
        t = pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]
        if t.length < 1e-9:
            t = Vector((0, 0, 1))
        t.normalize()
        if prev_n is None:
            ref = Vector((0, 0, 1)) if abs(t.z) < 0.95 else Vector((1, 0, 0))
            nrm = t.cross(ref).normalized()
        else:
            nrm = prev_n - t * prev_n.dot(t)
            if nrm.length < 1e-9:
                nrm = t.cross(Vector((0, 0, 1)))
            nrm.normalize()
        bn = t.cross(nrm)
        prev_n = nrm
        r = radii[i] if radii else radius
        rings.append([bm.verts.new(p + r * (math.cos(2 * math.pi * k / segs) * nrm +
                                            math.sin(2 * math.pi * k / segs) * bn))
                      for k in range(segs)])
    for j in range(n - 1):
        a, b = rings[j], rings[j + 1]
        for k in range(segs):
            k2 = (k + 1) % segs
            bm.faces.new((a[k], a[k2], b[k2], b[k]))
    if cap:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
    return bm


def _catmull(ctrl, samples=10):
    P = [Vector(c) for c in ctrl]
    P = [P[0] + (P[0] - P[1])] + P + [P[-1] + (P[-1] - P[-2])]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for s in range(samples):
            t = s / samples
            t2 = t * t
            t3 = t2 * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 +
                              (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2].copy())
    return out


def _gear_bm(r_out, r_root, teeth, thick, hole_r, phase=0.0):
    """带齿廓的黄铜齿轮（梯形齿）。"""
    bm = bmesh.new()
    pts = []
    for i in range(teeth):
        base = phase + 2 * math.pi * i / teeth
        st = 2 * math.pi / teeth
        for frac, r in ((0.0, r_root), (0.20, r_root), (0.34, r_out), (0.66, r_out), (0.80, r_root)):
            a = base + frac * st
            pts.append((a, r))
    n = len(pts)
    ob_ = [bm.verts.new((r * math.cos(a), r * math.sin(a), 0.0)) for a, r in pts]
    ot_ = [bm.verts.new((r * math.cos(a), r * math.sin(a), thick)) for a, r in pts]
    ib_ = [bm.verts.new((hole_r * math.cos(a), hole_r * math.sin(a), 0.0)) for a, r in pts]
    it_ = [bm.verts.new((hole_r * math.cos(a), hole_r * math.sin(a), thick)) for a, r in pts]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((ob_[i], ob_[j], ot_[j], ot_[i]))
        bm.faces.new((ib_[j], ib_[i], it_[i], it_[j]))
        bm.faces.new((ot_[i], ot_[j], it_[j], it_[i]))
        bm.faces.new((ob_[j], ob_[i], ib_[i], ib_[j]))
    return bm


def _wheel_bm(r, thick, spokes=6, hub_r=None, rim_w=None):
    """车轮：轮轴沿 Y，轮辋(材质0) + 金色轮辐与轮毂(材质1)。"""
    bm = bmesh.new()
    hub_r = hub_r or r * 0.30
    rim_w = rim_w or r * 0.22
    ri = r - rim_w
    segs = 32
    ring = _lathe_bm([(ri, -thick / 2), (r, -thick / 2), (r, thick / 2), (ri, thick / 2)],
                     segs=segs, closed=True)
    for v in ring.verts:
        ring.verts.ensure_lookup_table()
    bmesh.ops.rotate(ring, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, "X"),
                     verts=ring.verts[:])
    me_tmp = bpy.data.meshes.new("_tmp_ring")
    ring.to_mesh(me_tmp)
    ring.free()
    bm.from_mesh(me_tmp)
    bpy.data.meshes.remove(me_tmp)
    n0 = len(bm.faces)
    # 轮辐
    for k in range(spokes):
        ang = 2 * math.pi * k / spokes
        L = ri - hub_r * 0.55
        sb = bmesh.new()
        bmesh.ops.create_cube(sb, size=1.0)
        bmesh.ops.scale(sb, vec=(L, thick * 0.55, r * 0.10), verts=sb.verts[:])
        bmesh.ops.translate(sb, vec=(hub_r * 0.55 + L / 2, 0, 0), verts=sb.verts[:])
        bmesh.ops.rotate(sb, cent=(0, 0, 0), matrix=Matrix.Rotation(ang, 3, "Y"), verts=sb.verts[:])
        tm = bpy.data.meshes.new("_tmp_sp")
        sb.to_mesh(tm)
        sb.free()
        bm.from_mesh(tm)
        bpy.data.meshes.remove(tm)
    hb = bmesh.new()
    bmesh.ops.create_cone(hb, cap_ends=True, cap_tris=False, segments=20,
                          radius1=hub_r, radius2=hub_r, depth=thick * 1.35)
    bmesh.ops.rotate(hb, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, "X"), verts=hb.verts[:])
    tm = bpy.data.meshes.new("_tmp_hb")
    hb.to_mesh(tm)
    hb.free()
    bm.from_mesh(tm)
    bpy.data.meshes.remove(tm)
    bm.faces.ensure_lookup_table()
    for f in bm.faces[n0:]:
        f.material_index = 1
    return bm


def _arc_rail_bm(s0, s1, R, lat, w, h, z0, n=28):
    """弧形铁轨（组内局部坐标：圆心 (0,R)，弧中点 (0,0)）。"""
    bm = bmesh.new()
    secs = []
    for i in range(n + 1):
        s = s0 + (s1 - s0) * i / n
        a = s / R
        cx = R * math.sin(a)
        cy = R - R * math.cos(a)
        rx = math.sin(a)
        ry = -math.cos(a)
        px = cx + rx * lat
        py = cy + ry * lat
        secs.append([bm.verts.new((px - rx * w / 2, py - ry * w / 2, z0)),
                     bm.verts.new((px + rx * w / 2, py + ry * w / 2, z0)),
                     bm.verts.new((px + rx * w / 2, py + ry * w / 2, z0 + h)),
                     bm.verts.new((px - rx * w / 2, py - ry * w / 2, z0 + h))])
    for i in range(n):
        a, b = secs[i], secs[i + 1]
        for k in range(4):
            k2 = (k + 1) % 4
            bm.faces.new((a[k], a[k2], b[k2], b[k]))
    bm.faces.new(secs[0])
    bm.faces.new(list(reversed(secs[-1])))
    return bm


def _parchment_bm(sx, sy, nx=28, ny=20, t=0.0014):
    """略微卷边的羊皮纸（中心贴合桌面，四边/四角上翘）。"""
    bm = bmesh.new()
    top, bot = [], []
    for j in range(ny + 1):
        v = -1 + 2 * j / ny
        rt, rb = [], []
        for i in range(nx + 1):
            u = -1 + 2 * i / nx
            eu = max(0.0, abs(u) - 0.72) / 0.28
            ev = max(0.0, abs(v) - 0.72) / 0.28
            curl = 0.008 * eu * eu + 0.005 * ev * ev + 0.007 * eu * ev
            wav = 0.0012 * (1.0 + math.sin(3.1 * u + 1.7 * v)) * (max(eu, ev) + 0.15 * (u * u + v * v))
            z = curl + wav
            x = u * sx / 2
            y = v * sy / 2
            rb.append(bm.verts.new((x, y, z)))
            rt.append(bm.verts.new((x, y, z + t)))
        bot.append(rb)
        top.append(rt)
    for j in range(ny):
        for i in range(nx):
            bm.faces.new((top[j][i], top[j][i + 1], top[j + 1][i + 1], top[j + 1][i]))
            bm.faces.new((bot[j][i + 1], bot[j][i], bot[j + 1][i], bot[j + 1][i + 1]))
    for i in range(nx):
        bm.faces.new((bot[0][i], bot[0][i + 1], top[0][i + 1], top[0][i]))
        bm.faces.new((bot[ny][i + 1], bot[ny][i], top[ny][i], top[ny][i + 1]))
    for j in range(ny):
        bm.faces.new((bot[j + 1][0], bot[j][0], top[j][0], top[j + 1][0]))
        bm.faces.new((bot[j][nx], bot[j + 1][nx], top[j + 1][nx], top[j][nx]))
    return bm


def _shade_bm(R, r, length, n=20):
    """半圆筒玻璃灯罩（开口朝下，轴沿 X）。"""
    bm = bmesh.new()

    def arc(rad, x):
        return [bm.verts.new((x, rad * math.cos(math.pi * i / n), rad * math.sin(math.pi * i / n)))
                for i in range(n + 1)]
    x0, x1 = -length / 2, length / 2
    o0, o1 = arc(R, x0), arc(R, x1)
    i0, i1 = arc(r, x0), arc(r, x1)
    for i in range(n):
        bm.faces.new((o0[i], o0[i + 1], o1[i + 1], o1[i]))
        bm.faces.new((i0[i + 1], i0[i], i1[i], i1[i + 1]))
        bm.faces.new((o0[i], i0[i], i0[i + 1], o0[i + 1]))
        bm.faces.new((o1[i + 1], i1[i + 1], i1[i], o1[i]))
    bm.faces.new((o0[0], o1[0], i1[0], i0[0]))
    bm.faces.new((o1[n], o0[n], i0[n], i1[n]))
    return bm


def _half_disc_bm(R, n=20, thick=0.002):
    bm = bmesh.new()

    def arc(x):
        return [bm.verts.new((x, R * math.cos(math.pi * i / n), R * math.sin(math.pi * i / n)))
                for i in range(n + 1)]
    a = arc(-thick / 2)
    b = arc(thick / 2)
    bm.faces.new(a)
    bm.faces.new(list(reversed(b)))
    for i in range(n):
        bm.faces.new((a[i], b[i], b[i + 1], a[i + 1]))
    bm.faces.new((a[0], a[n], b[n], b[0]))
    return bm


def _steam_bm(w=0.05, h=0.11, nx=6, nz=14, seed=0.0):
    bm = bmesh.new()
    rows = []
    for j in range(nz + 1):
        t = j / nz
        row = []
        for i in range(nx + 1):
            u = -0.5 + i / nx
            x = u * w * (0.55 + 1.0 * t) + 0.012 * math.sin(6.0 * t + seed) * t
            y = 0.010 * math.sin(5.0 * t + 1.3 * seed + 3.0 * u) * t
            row.append(bm.verts.new((x, y, t * h)))
        rows.append(row)
    for j in range(nz):
        for i in range(nx):
            bm.faces.new((rows[j][i], rows[j][i + 1], rows[j + 1][i + 1], rows[j + 1][i]))
    return bm


def _prof_r(profile, z):
    for i in range(len(profile) - 1):
        (r0, z0), (r1, z1) = profile[i], profile[i + 1]
        if z0 <= z <= z1 and abs(z1 - z0) > 1e-9:
            t = (z - z0) / (z1 - z0)
            return r0 + (r1 - r0) * t
    return profile[-1][0]


# ============================================================================
#  3. 道具容器
# ============================================================================
class _Prop:
    def __init__(self, ctx, name, root):
        self.ctx = ctx
        self.name = name
        self.root = root
        self.cur = root
        self.objs = []

    # ---- 父子层级 ----
    def child(self, name, loc=(0, 0, 0), rot=(0, 0, 0)):
        e = bpy.data.objects.new(name, None)
        e.empty_display_type = "PLAIN_AXES"
        e.empty_display_size = 0.02
        self.ctx.col.objects.link(e)
        e.parent = self.cur
        e.location = loc
        e.rotation_euler = rot
        self.objs.append(e)
        return e

    def use(self, parent):
        self.cur = parent or self.root
        return self.cur

    def reset(self):
        self.cur = self.root

    # ---- 网格 ----
    def mesh(self, name, bm, mats, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1),
             smooth=True, sharp=40.0, recalc=True, parent=None):
        ob = _finish(bm, name, self.ctx.col, mats, parent=parent or self.cur, loc=loc, rot=rot,
                     scale=scale, smooth=smooth, sharp=sharp, recalc=recalc)
        ob["wb_group"] = self.name
        self.objs.append(ob)
        return ob

    def box(self, name, size, loc, mat, bevel=0.0, rot=(0, 0, 0), **kw):
        return self.mesh(name, _box_bm(size[0], size[1], size[2], bevel=bevel), mat,
                         loc=loc, rot=rot, smooth=False, **kw)

    def cyl(self, name, r, h, loc, mat, segs=24, r2=None, rot=(0, 0, 0), bevel=0.0, **kw):
        return self.mesh(name, _cyl_bm(r, h, segs=segs, r2=r2, bevel=bevel), mat,
                         loc=loc, rot=rot, **kw)

    def sphere(self, name, r, loc, mat, scale=(1, 1, 1), rot=(0, 0, 0), u=24, v=12, **kw):
        return self.mesh(name, _sphere_bm(r, u=u, v=v, scale=scale), mat, loc=loc, rot=rot, **kw)

    def lathe(self, name, profile, loc, mat, segs=32, rot=(0, 0, 0), caps=(True, True),
              closed=False, **kw):
        return self.mesh(name, _lathe_bm(profile, segs=segs, cap_bottom=caps[0], cap_top=caps[1],
                                         closed=closed), mat, loc=loc, rot=rot, **kw)

    def torus(self, name, R, r, loc, mat, rot=(0, 0, 0), seg_major=32, seg_minor=10, **kw):
        return self.mesh(name, _torus_bm(R, r, seg_major, seg_minor), mat, loc=loc, rot=rot, **kw)

    def tube(self, name, pts, radius, mat, segs=10, radii=None, cap=True, **kw):
        return self.mesh(name, _tube_bm(pts, radius, segs=segs, cap=cap, radii=radii), mat, **kw)

    def between(self, name, p0, p1, r0, mat, r1=None, segs=16, bevel=0.0, **kw):
        p0 = Vector(p0)
        p1 = Vector(p1)
        d = p1 - p0
        bm = _cyl_bm(r0, d.length, segs=segs, r2=r1, bevel=bevel)
        q = d.to_track_quat("Z", "Y")
        return self.mesh(name, bm, mat, loc=(p0 + p1) / 2, rot=q.to_euler(), **kw)


class _Ctx:
    def __init__(self, col):
        self.col = col
        self.props = []
        self.table_objs = []

    def prop(self, name, loc, rot_z=0.0):
        root = bpy.data.objects.new(name, None)
        root.empty_display_type = "PLAIN_AXES"
        root.empty_display_size = 0.05
        self.col.objects.link(root)
        root.location = (loc[0], loc[1], loc[2] if len(loc) > 2 else TABLE_Z)
        root.rotation_euler = (0.0, 0.0, rot_z)
        p = _Prop(self, name, root)
        self.props.append(p)
        return p


def _world_min_z(objs):
    mn = 1e9
    for ob in objs:
        if ob.type != "MESH":
            continue
        mw = ob.matrix_world
        for v in ob.data.vertices:
            z = (mw @ v.co).z
            if z < mn:
                mn = z
    return mn


def _world_bbox(objs):
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for ob in objs:
        if ob.type != "MESH":
            continue
        mw = ob.matrix_world
        for v in ob.data.vertices:
            w = mw @ v.co
            for i in range(3):
                if w[i] < lo[i]:
                    lo[i] = w[i]
                if w[i] > hi[i]:
                    hi[i] = w[i]
    return lo, hi


# ============================================================================
#  4. 工作台本体
# ============================================================================
def _build_table(ctx):
    wood = mat_walnut("WB_Walnut")
    P = ctx.prop("Workbench", (0.0, 0.0, 0.0))
    x0 = TABLE_CX - TABLE_W / 2
    y0 = TABLE_CY - TABLE_D / 2
    thick = 0.085
    planks = 4
    gap = 0.0012
    pd = (TABLE_D - gap * (planks - 1)) / planks
    for i in range(planks):
        y = y0 + pd / 2 + i * (pd + gap)
        P.box(f"WB_TopPlank_{i}", (TABLE_W, pd, thick), (TABLE_CX, y, TABLE_Z - thick / 2),
              wood, bevel=0.004)
    # 台面下的围框
    inset = 0.09
    leg = 0.11
    ap_t, ap_h = 0.032, 0.115
    zc = TABLE_Z - thick - ap_h / 2
    lx = TABLE_W / 2 - inset - leg / 2
    ly = TABLE_D / 2 - inset - leg / 2
    leg_x = (TABLE_CX - lx, TABLE_CX + lx)
    leg_y = (TABLE_CY - ly, TABLE_CY + ly)
    span_x = 2 * lx - leg
    span_y = 2 * ly - leg
    P.box("WB_ApronFront", (span_x, ap_t, ap_h), (TABLE_CX, leg_y[0] - leg / 2 + ap_t / 2, zc),
          wood, bevel=0.003)
    P.box("WB_ApronBack", (span_x, ap_t, ap_h), (TABLE_CX, leg_y[1] + leg / 2 - ap_t / 2, zc),
          wood, bevel=0.003)
    P.box("WB_ApronLeft", (ap_t, span_y, ap_h), (leg_x[0] - leg / 2 + ap_t / 2, TABLE_CY, zc),
          wood, bevel=0.003)
    P.box("WB_ApronRight", (ap_t, span_y, ap_h), (leg_x[1] + leg / 2 - ap_t / 2, TABLE_CY, zc),
          wood, bevel=0.003)

    # 抽屉（带黄铜拉手）
    brass = _pbr("WB_Brass", (0.80, 0.58, 0.24), metallic=1.0, rough=0.28)
    yf = leg_y[0] - leg / 2
    for i, dx in enumerate((-0.44, 0.44)):
        cx = TABLE_CX + dx
        P.box(f"WB_Drawer_{i}", (0.72, 0.014, 0.088), (cx, yf - 0.005, zc), wood, bevel=0.003)
        for sx in (-0.06, 0.06):
            P.between(f"WB_DrawerPost_{i}_{int(sx*1000)}", (cx + sx, yf - 0.012, zc),
                      (cx + sx, yf - 0.030, zc), 0.0045, brass)
        P.between(f"WB_DrawerBar_{i}", (cx - 0.075, yf - 0.030, zc), (cx + 0.075, yf - 0.030, zc),
                  0.0055, brass, bevel=0.001)
        P.cyl(f"WB_DrawerLock_{i}", 0.008, 0.004, (cx, yf - 0.013, zc + 0.022), brass,
              rot=(math.pi / 2, 0, 0), bevel=0.001)

    # 车削粗桌腿
    leg_prof = [(0.032, 0.0), (0.042, 0.012), (0.044, 0.040), (0.037, 0.070), (0.047, 0.100),
                (0.057, 0.160), (0.059, 0.220), (0.051, 0.300), (0.041, 0.360), (0.039, 0.400),
                (0.047, 0.430), (0.047, 0.460), (0.037, 0.490), (0.043, 0.520), (0.053, 0.560),
                (0.053, 0.600)]
    for ix, px in enumerate(leg_x):
        for iy, py in enumerate(leg_y):
            P.lathe(f"WB_Leg_{ix}{iy}", leg_prof, (px, py, 0.0), wood, segs=32)
            P.box(f"WB_LegBlock_{ix}{iy}", (leg, leg, TABLE_Z - thick - 0.60),
                  (px, py, 0.60 + (TABLE_Z - thick - 0.60) / 2), wood, bevel=0.004)
    # 横撑
    zs = 0.20
    for ix, px in enumerate(leg_x):
        P.box(f"WB_SideStretcher_{ix}", (0.05, span_y, 0.05), (px, TABLE_CY, zs), wood, bevel=0.004)
    P.box("WB_CenterStretcher", (2 * lx - 0.05, 0.06, 0.05), (TABLE_CX, TABLE_CY, zs), wood,
          bevel=0.004)
    # 底部横档
    P.box("WB_BackRail", (span_x, 0.03, 0.09), (TABLE_CX, leg_y[1] + leg / 2 - 0.015, 0.30), wood,
          bevel=0.003)
    ctx.table_objs = list(P.objs)
    ctx.table = P
    return P


def _build_vise(ctx):
    iron = _pbr("WB_ViseIron", (0.05, 0.085, 0.13), metallic=0.35, rough=0.42, coat=0.35,
                coat_rough=0.2)
    steel = _pbr("WB_Steel", (0.62, 0.63, 0.65), metallic=1.0, rough=0.30)
    P = ctx.prop("BenchVise", (-1.05, 0.16, TABLE_Z))
    P.box("Vise_Base", (0.11, 0.10, 0.012), (0, 0, 0.006), iron, bevel=0.002)
    for sx in (-0.042, 0.042):
        for sy in (-0.038, 0.038):
            P.cyl(f"Vise_Bolt_{int(sx*1000)}_{int(sy*1000)}", 0.006, 0.004,
                  (sx, sy, 0.014), steel, segs=12, bevel=0.0008)
    P.box("Vise_Body", (0.075, 0.062, 0.040), (-0.012, 0, 0.032), iron, bevel=0.004)
    P.box("Vise_FixedJaw", (0.024, 0.086, 0.046), (-0.034, 0, 0.075), iron, bevel=0.003)
    P.box("Vise_MoveJaw", (0.024, 0.086, 0.046), (0.006, 0, 0.075), iron, bevel=0.003)
    P.box("Vise_JawPlateA", (0.004, 0.080, 0.020), (-0.020, 0, 0.088), steel)
    P.box("Vise_JawPlateB", (0.004, 0.080, 0.020), (-0.008, 0, 0.088), steel)
    P.box("Vise_Slide", (0.090, 0.030, 0.022), (0.035, 0, 0.063), iron, bevel=0.002)
    P.between("Vise_Screw", (0.018, 0, 0.063), (0.106, 0, 0.063), 0.006, steel, bevel=0.001)
    P.between("Vise_Hub", (0.106, 0, 0.063), (0.118, 0, 0.063), 0.0095, steel, bevel=0.001)
    P.between("Vise_Handle", (0.112, -0.046, 0.063), (0.112, 0.046, 0.063), 0.0035, steel)
    P.sphere("Vise_HandleBallA", 0.006, (0.112, -0.048, 0.063), steel, u=16, v=8)
    P.sphere("Vise_HandleBallB", 0.006, (0.112, 0.048, 0.063), steel, u=16, v=8)
    return P


def _build_blueprint(ctx):
    P = ctx.prop("Blueprint", (0.66, 0.68, TABLE_Z), rot_z=math.radians(6.0))
    P.mesh("Blueprint_Sheet", _parchment_bm(0.44, 0.32), mat_blueprint(), loc=(0, 0, 0),
           smooth=True, sharp=60.0)
    return P


# ============================================================================
#  5. 主角 1 — 精雕彩绘木偶【胡桃夹子士兵】
# ============================================================================
def _build_nutcracker(ctx):
    red = _pbr("WB_LacquerRed", (0.56, 0.02, 0.02), rough=0.30, coat=1.0, coat_rough=0.03)
    blue = _pbr("WB_LacquerBlue", (0.03, 0.10, 0.36), rough=0.32, coat=1.0, coat_rough=0.03)
    black = _pbr("WB_LacquerBlack", (0.012, 0.012, 0.014), rough=0.22, coat=1.0, coat_rough=0.03)
    white = _pbr("WB_LacquerWhite", (0.88, 0.86, 0.80), rough=0.30, coat=1.0, coat_rough=0.04)
    skin = _pbr("WB_NC_Skin", (0.86, 0.62, 0.46), rough=0.34, coat=0.8, coat_rough=0.06)
    gold = _pbr("WB_Gold", (0.96, 0.70, 0.22), metallic=1.0, rough=0.16)
    fur_b = _pbr("WB_FurBlack", (0.010, 0.010, 0.012), rough=0.92, spec=0.2)
    fur_w = _pbr("WB_FurWhite", (0.90, 0.89, 0.86), rough=0.85, spec=0.3)
    green = _pbr("WB_LacquerGreen", (0.02, 0.20, 0.09), rough=0.30, coat=1.0, coat_rough=0.03)
    gem = _pbr("WB_GemRed", (0.75, 0.02, 0.05), rough=0.05, coat=1.0, coat_rough=0.01)

    P = ctx.prop("Nutcracker", (-0.32, 0.52, TABLE_Z), rot_z=math.radians(30.0))

    # --- 金边圆底座 ---
    P.lathe("NC_Base", [(0.060, 0.0), (0.060, 0.009), (0.054, 0.013), (0.050, 0.015), (0.0, 0.015)],
            (0, 0, 0), green, segs=40)
    P.lathe("NC_BaseGoldRim", [(0.058, 0.0025), (0.0625, 0.004), (0.0625, 0.0085), (0.058, 0.010)],
            (0, 0, 0), gold, segs=40, caps=(False, False))
    P.torus("NC_BaseGoldRing", 0.050, 0.0018, (0, 0, 0.015), gold, seg_major=40, seg_minor=8)

    base_top = 0.015
    # --- 黑高筒靴 + 蓝裤 ---
    for sx in (-1, 1):
        x = sx * 0.0175
        P.lathe(f"NC_Boot_{sx}", [(0.0165, base_top), (0.0175, base_top + 0.035),
                                  (0.0180, base_top + 0.070)], (x, 0, 0), black, segs=24)
        P.sphere(f"NC_BootFoot_{sx}", 0.017, (x, -0.011, base_top + 0.0105), black,
                 scale=(0.95, 1.55, 0.62), u=20, v=10)
        P.torus(f"NC_BootCuff_{sx}", 0.0180, 0.0020, (x, 0, base_top + 0.070), gold,
                seg_major=24, seg_minor=8)
        P.lathe(f"NC_Trouser_{sx}", [(0.0178, base_top + 0.068), (0.0186, base_top + 0.085),
                                     (0.0188, base_top + 0.112)], (x, 0, 0), blue, segs=24)
    # --- 大红军礼服 ---
    torso = [(0.0365, 0.122), (0.0345, 0.140), (0.0315, 0.155), (0.0330, 0.175), (0.0378, 0.195),
             (0.0400, 0.206), (0.0362, 0.216), (0.0245, 0.2225), (0.0170, 0.2245)]
    P.lathe("NC_Torso", torso, (0, 0, 0), red, segs=40)
    # 腰带 + 金扣
    P.lathe("NC_Belt", [(0.0300, 0.149), (0.0348, 0.150), (0.0348, 0.167), (0.0300, 0.168)],
            (0, 0, 0), black, segs=40, caps=(False, False))
    P.box("NC_BeltBuckle", (0.017, 0.005, 0.016), (0, -0.0348, 0.1585), gold, bevel=0.001)
    P.box("NC_BeltBuckleIn", (0.010, 0.004, 0.009), (0, -0.0368, 0.1585), black, bevel=0.0006)
    # 双排金扣
    for row, z in enumerate((0.1335, 0.1765, 0.1900, 0.2035)):
        r = _prof_r(torso, z)
        for sx in (-1, 1):
            x = sx * 0.0112
            y = -math.sqrt(max(r * r - x * x, 1e-9))
            P.sphere(f"NC_Button_{row}_{sx}", 0.0042, (x, y - 0.0012, z), gold, u=14, v=8)
    # 金肩章
    for sx in (-1, 1):
        P.cyl(f"NC_Epaulette_{sx}", 0.0175, 0.007, (sx * 0.0425, 0, 0.2135), gold, segs=24,
              rot=(0, sx * math.radians(16), 0), bevel=0.0015)
        P.torus(f"NC_EpauletteFringe_{sx}", 0.0175, 0.0022, (sx * 0.0425, 0, 0.2105), gold,
                rot=(0, sx * math.radians(16), 0), seg_major=24, seg_minor=8)
    # 修长双臂 + 白手套
    for sx in (-1, 1):
        sh = Vector((sx * 0.0455, 0.0, 0.2075))
        el = Vector((sx * 0.0535, -0.004, 0.1360))
        P.between(f"NC_Arm_{sx}", sh, el, 0.0118, red, r1=0.0100, segs=20)
        P.torus(f"NC_Cuff_{sx}", 0.0105, 0.0022, el, gold, rot=(0, 0, 0), seg_major=20, seg_minor=8)
        hand = el + (el - sh).normalized() * 0.010
        P.sphere(f"NC_Hand_{sx}", 0.0125, hand, white, scale=(0.85, 1.0, 1.05), u=18, v=10)
        P.sphere(f"NC_Thumb_{sx}", 0.0048, hand + Vector((0, -0.010, 0.002)), white, u=12, v=8)
    # --- 头脸 ---
    head = [(0.0120, 0.2225), (0.0222, 0.2285), (0.0282, 0.2400), (0.0302, 0.2550),
            (0.0292, 0.2700), (0.0245, 0.2830), (0.0140, 0.2900), (0.0, 0.2912)]
    P.lathe("NC_Head", head, (0, 0, 0), skin, segs=40)
    P.lathe("NC_Collar", [(0.0180, 0.2190), (0.0225, 0.2205), (0.0225, 0.2245), (0.0180, 0.2260)],
            (0, 0, 0), gold, segs=32, caps=(False, False))
    # 眼白 + 黑眼珠
    for sx in (-1, 1):
        P.sphere(f"NC_EyeWhite_{sx}", 0.0068, (sx * 0.0118, -0.0258, 0.2620), white,
                 scale=(1.0, 0.45, 1.0), u=16, v=8)
        P.sphere(f"NC_Eye_{sx}", 0.0046, (sx * 0.0118, -0.0282, 0.2620), black, u=16, v=8)
        P.sphere(f"NC_EyeGlint_{sx}", 0.0012, (sx * 0.0118 + 0.0014, -0.0322, 0.2638), white,
                 u=8, v=6)
        # 浓眉
        P.between(f"NC_Brow_{sx}", (sx * 0.0045, -0.0288, 0.2712), (sx * 0.0195, -0.0258, 0.2752),
                  0.0024, fur_b, segs=10)
        # 红脸颊
        P.sphere(f"NC_Cheek_{sx}", 0.0065, (sx * 0.0185, -0.0238, 0.2470), red,
                 scale=(1.0, 0.32, 1.0), u=16, v=8)
        # 白色八字胡
        P.sphere(f"NC_Mustache_{sx}", 0.0095, (sx * 0.0085, -0.0295, 0.2425), fur_w,
                 scale=(1.0, 0.42, 0.40), rot=(0, sx * math.radians(-18), 0), u=16, v=8)
    # 鼻子
    P.sphere("NC_Nose", 0.0052, (0, -0.0308, 0.2520), skin, scale=(0.95, 1.45, 1.05), u=16, v=8)
    # 嘴
    P.box("NC_Mouth", (0.013, 0.004, 0.0062), (0, -0.0285, 0.2400), red, bevel=0.001)
    P.box("NC_Teeth", (0.010, 0.003, 0.0028), (0, -0.0300, 0.2405), white)
    # 白胡须 + 后脑白发
    P.sphere("NC_Beard", 0.0165, (0, -0.0200, 0.2300), fur_w, scale=(1.0, 0.75, 1.0), u=20, v=12)
    P.sphere("NC_Hair", 0.0300, (0, 0.0100, 0.2460), fur_w, scale=(1.03, 0.85, 0.95), u=24, v=12)
    # --- 黑毛高筒熊皮帽 + 金色帽徽 ---
    hat = [(0.0305, 0.2830), (0.0322, 0.3000), (0.0326, 0.3300), (0.0300, 0.3450),
           (0.0222, 0.3540), (0.0100, 0.3585), (0.0, 0.3595)]
    P.lathe("NC_Hat", hat, (0, 0, 0), fur_b, segs=40)
    P.lathe("NC_HatBand", [(0.0295, 0.2810), (0.0338, 0.2825), (0.0338, 0.2895), (0.0295, 0.2910)],
            (0, 0, 0), gold, segs=40, caps=(False, False))
    P.cyl("NC_BadgeDisc", 0.0095, 0.004, (0, -0.0330, 0.3060), gold, segs=24,
          rot=(math.pi / 2, 0, 0), bevel=0.001)
    P.box("NC_BadgeStarA", (0.0150, 0.003, 0.0036), (0, -0.0352, 0.3060), gold,
          rot=(0, math.radians(45), 0))
    P.box("NC_BadgeStarB", (0.0150, 0.003, 0.0036), (0, -0.0352, 0.3060), gold,
          rot=(0, math.radians(-45), 0))
    P.sphere("NC_BadgeGem", 0.0032, (0, -0.0362, 0.3060), gem, u=12, v=8)
    return P


# ============================================================================
#  6. 主角 2 — 黄铜发条复古蒸汽小火车 + 迷你弧形铁轨
# ============================================================================
TRACK_R = 0.70


def _arc_point(s):
    a = s / TRACK_R
    return Vector((TRACK_R * math.sin(a), TRACK_R - TRACK_R * math.cos(a), 0.0)), a


def _build_train(ctx):
    red = _pbr("WB_TrainBoilerRed", (0.30, 0.015, 0.018), rough=0.25, coat=1.0, coat_rough=0.04)
    green = _pbr("WB_TrainGreen", (0.015, 0.16, 0.075), rough=0.28, coat=1.0, coat_rough=0.04)
    brass = _pbr("WB_Brass", (0.80, 0.58, 0.24), metallic=1.0, rough=0.28)
    gold = _pbr("WB_Gold", (0.96, 0.70, 0.22), metallic=1.0, rough=0.16)
    steel = _pbr("WB_DarkSteel", (0.10, 0.10, 0.11), metallic=1.0, rough=0.38)
    glow = _pbr("WB_WindowGlow", (1.0, 0.80, 0.45), rough=0.4, emit=(1.0, 0.72, 0.32),
                emit_strength=6.0)
    wood = mat_walnut("WB_SleeperWood", c_dark=(0.04, 0.02, 0.01), c_mid=(0.11, 0.055, 0.025),
                      c_light=(0.20, 0.11, 0.05), wear=0.3)

    P = ctx.prop("WindupTrain", (0.28, 0.36, TABLE_Z))

    # ---------- 迷你弧形铁轨 ----------
    s0, s1 = -0.275, 0.245
    n_tie = 13
    for i in range(n_tie):
        s = s0 + (s1 - s0) * (i + 0.5) / n_tie
        p, a = _arc_point(s)
        P.box(f"Track_Tie_{i}", (0.014, 0.074, 0.004), (p.x, p.y, 0.002), wood, bevel=0.0006,
              rot=(0, 0, a))
    for k, lat in enumerate((-0.031, 0.031)):
        P.mesh(f"Track_Rail_{k}", _arc_rail_bm(s0 - 0.01, s1 + 0.01, TRACK_R, lat, 0.005, 0.006,
                                               0.004, n=30), steel, smooth=False)
    rail_top = 0.010

    wheel_r = 0.019
    wheel_me_cache = {}

    def add_wheel(name, parent, r, thick, loc, spokes=6):
        key = (round(r, 5), round(thick, 5), spokes)
        if key not in wheel_me_cache:
            bm = _wheel_bm(r, thick, spokes=spokes)
            ob0 = _finish(bm, name, ctx.col, [steel, gold], parent=None, smooth=True, sharp=35.0)
            wheel_me_cache[key] = ob0.data
            bpy.data.objects.remove(ob0)
        ob = bpy.data.objects.new(name, wheel_me_cache[key])
        ctx.col.objects.link(ob)
        ob.parent = parent
        ob.location = loc
        ob["wb_group"] = P.name
        P.objs.append(ob)
        return ob

    # ---------- 蒸汽机车 ----------
    p_loco, a_loco = _arc_point(-0.085)
    loco = P.child("Loco", (p_loco.x, p_loco.y, 0.0), (0, 0, a_loco))
    P.use(loco)
    for ix, wx in enumerate((-0.078, -0.024, 0.030)):
        for iy, wy in enumerate((-0.031, 0.031)):
            add_wheel(f"Loco_Wheel_{ix}_{iy}", loco, wheel_r, 0.008, (wx, wy, rail_top + wheel_r))
            P.between(f"Loco_Axle_{ix}", (wx, -0.027, rail_top + wheel_r),
                      (wx, 0.027, rail_top + wheel_r), 0.003, steel, segs=10)
    P.box("Loco_Chassis", (0.240, 0.044, 0.032), (-0.005, 0, 0.034), steel, bevel=0.002)
    P.box("Loco_Footplate", (0.250, 0.066, 0.005), (0.0, 0, 0.0525), red, bevel=0.0012)
    # 锅炉
    P.cyl("Loco_Boiler", 0.026, 0.150, (-0.030, 0, 0.081), red, segs=40,
          rot=(0, math.pi / 2, 0))
    for i, bx in enumerate((-0.078, -0.030, 0.018)):
        P.torus(f"Loco_Band_{i}", 0.0262, 0.0018, (bx, 0, 0.081), brass,
                rot=(0, math.pi / 2, 0), seg_major=40, seg_minor=8)
    P.cyl("Loco_Smokebox", 0.0272, 0.022, (-0.094, 0, 0.081), steel, segs=40,
          rot=(0, math.pi / 2, 0), bevel=0.0015)
    P.cyl("Loco_SmokeboxDoor", 0.0235, 0.005, (-0.1065, 0, 0.081), brass, segs=40,
          rot=(0, math.pi / 2, 0), bevel=0.0012)
    P.sphere("Loco_SmokeboxKnob", 0.0045, (-0.1105, 0, 0.081), gold, u=14, v=8)
    # 车头灯
    P.cyl("Loco_Headlamp", 0.0085, 0.012, (-0.112, 0, 0.103), brass, segs=20,
          rot=(0, math.pi / 2, 0), bevel=0.001)
    P.cyl("Loco_HeadlampLens", 0.0068, 0.002, (-0.1185, 0, 0.103), glow, segs=20,
          rot=(0, math.pi / 2, 0))
    # 黄铜烟囱
    P.lathe("Loco_Chimney", [(0.0095, 0.0), (0.0078, 0.006), (0.0072, 0.022), (0.0108, 0.034),
                             (0.0132, 0.040), (0.0118, 0.0445), (0.0085, 0.0445)],
            (-0.075, 0, 0.104), brass, segs=28)
    # 蒸汽穹顶
    P.lathe("Loco_SteamDome", [(0.0125, 0.0), (0.0125, 0.008), (0.0105, 0.016), (0.0062, 0.021),
                               (0.0, 0.0228)], (-0.025, 0, 0.104), brass, segs=28)
    # 安全阀
    P.lathe("Loco_Valve", [(0.0042, 0.0), (0.0042, 0.012), (0.0055, 0.013), (0.0055, 0.016),
                           (0.0, 0.0175)], (0.018, 0, 0.104), brass, segs=16)
    # 驾驶室
    P.box("Loco_Cab", (0.070, 0.060, 0.070), (0.080, 0, 0.090), green, bevel=0.003)
    P.box("Loco_CabRoof", (0.084, 0.070, 0.006), (0.080, 0, 0.128), red, bevel=0.002)
    P.box("Loco_CabRoofTrim", (0.086, 0.072, 0.002), (0.080, 0, 0.1245), brass)
    for sy in (-1, 1):
        P.box(f"Loco_WinFrame_{sy}", (0.036, 0.002, 0.030), (0.080, sy * 0.0305, 0.100), brass)
        P.box(f"Loco_Win_{sy}", (0.030, 0.002, 0.024), (0.080, sy * 0.0312, 0.100), glow)
    P.box("Loco_WinBack", (0.002, 0.036, 0.024), (0.1155, 0, 0.100), glow)
    # 排障器
    cow = bmesh.new()
    cv = [cow.verts.new(v) for v in ((-0.125, -0.028, 0.050), (-0.125, 0.028, 0.050),
                                     (-0.125, -0.028, 0.016), (-0.125, 0.028, 0.016),
                                     (-0.152, -0.020, 0.016), (-0.152, 0.020, 0.016))]
    cow.faces.new((cv[0], cv[1], cv[3], cv[2]))
    cow.faces.new((cv[0], cv[2], cv[4]))
    cow.faces.new((cv[1], cv[5], cv[3]))
    cow.faces.new((cv[2], cv[3], cv[5], cv[4]))
    cow.faces.new((cv[0], cv[4], cv[5], cv[1]))
    P.mesh("Loco_Cowcatcher", cow, red, smooth=False)
    P.box("Loco_CowcatcherTrim", (0.004, 0.044, 0.004), (-0.1515, 0, 0.018), brass)

    # ---------- 发条小钥匙（1-240 帧缓慢旋转） ----------
    key_root = P.child("WindupKey", (0.080, 0, 0.131))
    key_bm = bmesh.new()
    tmp = _cyl_bm(0.0030, 0.018, segs=14)
    tm = bpy.data.meshes.new("_tmp")
    tmp.to_mesh(tm)
    tmp.free()
    key_bm.from_mesh(tm)
    bpy.data.meshes.remove(tm)
    for sy in (-1, 1):
        tb = _torus_bm(0.0085, 0.0024, seg_major=24, seg_minor=8)
        bmesh.ops.rotate(tb, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, "Y"),
                         verts=tb.verts[:])
        bmesh.ops.translate(tb, vec=(0, sy * 0.0095, 0.0245), verts=tb.verts[:])
        tm = bpy.data.meshes.new("_tmp")
        tb.to_mesh(tm)
        tb.free()
        key_bm.from_mesh(tm)
        bpy.data.meshes.remove(tm)
    cb = _box_bm(0.006, 0.012, 0.008)
    bmesh.ops.translate(cb, vec=(0, 0, 0.021), verts=cb.verts[:])
    tm = bpy.data.meshes.new("_tmp")
    cb.to_mesh(tm)
    cb.free()
    key_bm.from_mesh(tm)
    bpy.data.meshes.remove(tm)
    key_ob = P.mesh("WindupKey_Mesh", key_bm, brass, parent=key_root, smooth=True, sharp=35.0)
    key_ob.rotation_euler = (0, 0, 0)
    key_ob.keyframe_insert("rotation_euler", frame=1)
    key_ob.rotation_euler = (0, 0, 2 * math.pi)
    key_ob.keyframe_insert("rotation_euler", frame=240)
    try:
        for fc in key_ob.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
            fc.extrapolation = "LINEAR"
    except Exception as exc:  # pragma: no cover
        print("[mod_workbench] fcurve 线性化跳过:", exc)
    P.use(loco)

    # ---------- 煤水车（装满迷你礼盒） ----------
    p_t, a_t = _arc_point(0.115)
    tender = P.child("Tender", (p_t.x, p_t.y, 0.0), (0, 0, a_t))
    P.use(tender)
    tw_r = 0.014
    for ix, wx in enumerate((-0.034, 0.034)):
        for iy, wy in enumerate((-0.031, 0.031)):
            add_wheel(f"Tender_Wheel_{ix}_{iy}", tender, tw_r, 0.007, (wx, wy, rail_top + tw_r),
                      spokes=5)
        P.between(f"Tender_Axle_{ix}", (wx, -0.027, rail_top + tw_r), (wx, 0.027, rail_top + tw_r),
                  0.0025, steel, segs=10)
    P.box("Tender_Chassis", (0.118, 0.044, 0.014), (0, 0, 0.023), steel, bevel=0.002)
    P.box("Tender_Body", (0.120, 0.056, 0.046), (0, 0, 0.052), green, bevel=0.003)
    P.box("Tender_Rim", (0.124, 0.060, 0.006), (0, 0, 0.074), brass, bevel=0.0012)
    P.box("Tender_Front", (0.004, 0.050, 0.030), (-0.0605, 0, 0.050), brass)
    gifts = [
        ("Red", (-0.030, 0.000), (0.030, 0.030, 0.028), (0.72, 0.03, 0.04)),
        ("Gold", (0.006, 0.012), (0.024, 0.024, 0.022), (0.90, 0.62, 0.12)),
        ("Blue", (0.036, -0.008), (0.022, 0.026, 0.020), (0.05, 0.18, 0.55)),
        ("White", (-0.002, -0.015), (0.020, 0.018, 0.018), (0.90, 0.88, 0.82)),
    ]
    for gname, (gx, gy), (sx, sy, sz), colr in gifts:
        gm = _pbr(f"WB_Gift{gname}", colr, rough=0.35, coat=0.6, coat_rough=0.08)
        P.box(f"Tender_Gift{gname}", (sx, sy, sz), (gx, gy, 0.075 + sz / 2), gm, bevel=0.0012)
        P.box(f"Tender_Gift{gname}Ribbon", (sx + 0.0012, sy * 0.22, sz + 0.0012),
              (gx, gy, 0.075 + sz / 2 + 0.0006), gold)
    gm = _pbr("WB_GiftPurple", (0.35, 0.06, 0.42), rough=0.35, coat=0.6, coat_rough=0.08)
    P.box("Tender_GiftPurple", (0.018, 0.018, 0.016), (-0.030, 0.0, 0.075 + 0.028 + 0.008), gm,
          bevel=0.001)

    # ---------- 车钩 ----------
    P.reset()
    p_r, _ = _arc_point(-0.085 + 0.125)
    p_f, _ = _arc_point(0.115 - 0.060)
    P.between("Train_Coupler", (p_r.x, p_r.y, 0.040), (p_f.x, p_f.y, 0.040), 0.0040, brass,
              segs=12)
    P.reset()
    return P


# ============================================================================
#  7. 主角 3 — 经典绿玻璃罩黄铜复古银行家台灯
# ============================================================================
def _build_lamp(ctx):
    brass = _pbr("WB_Brass", (0.80, 0.58, 0.24), metallic=1.0, rough=0.28)
    gold = _pbr("WB_Gold", (0.96, 0.70, 0.22), metallic=1.0, rough=0.16)
    glass = _pbr("WB_EmeraldGlass", (0.015, 0.42, 0.16), rough=0.06, transmission=0.88, ior=1.52,
                 emit=(0.02, 0.55, 0.22), emit_strength=0.55, coat=0.6, coat_rough=0.02)
    bulb = _pbr("WB_BulbGlow", (1.0, 0.85, 0.50), rough=0.3, emit=(1.0, 0.78, 0.42),
                emit_strength=14.0)

    lamp_rot = math.radians(-14.0)
    P = ctx.prop("BankerLamp", (-0.88, 0.66, TABLE_Z), rot_z=lamp_rot)

    # 雕花黄铜底座
    P.lathe("Lamp_Base", [(0.070, 0.0), (0.070, 0.006), (0.064, 0.010), (0.050, 0.014),
                          (0.046, 0.020), (0.030, 0.026), (0.022, 0.034), (0.014, 0.040),
                          (0.010, 0.046)], (0, 0, 0), brass, segs=48)
    P.torus("Lamp_BaseRing", 0.036, 0.0035, (0, 0, 0.0235), brass, seg_major=40, seg_minor=8)
    P.torus("Lamp_BaseRing2", 0.060, 0.0030, (0, 0, 0.0125), brass, seg_major=48, seg_minor=8)
    for i in range(16):
        a = 2 * math.pi * i / 16
        P.sphere(f"Lamp_Bead_{i}", 0.0042, (0.050 * math.cos(a), 0.050 * math.sin(a), 0.0165),
                 gold, u=12, v=8)
    # 弯颈支杆
    neck = _catmull([(0, 0, 0.040), (0, 0, 0.150), (0, 0.006, 0.250), (0, 0.020, 0.330),
                     (0, 0.010, 0.392), (0, -0.020, 0.412), (0, -0.045, 0.408)], samples=10)
    P.tube("Lamp_Neck", neck, 0.0058, brass, segs=14)
    P.sphere("Lamp_NeckCollar", 0.0085, (0, -0.046, 0.409), gold, u=16, v=10)
    P.lathe("Lamp_NeckBase", [(0.0125, 0.040), (0.0125, 0.046), (0.0085, 0.052), (0.0065, 0.058)],
            (0, 0, 0), brass, segs=24, caps=(False, False))

    # 灯罩（半圆筒，轴沿 X）
    shade = P.child("LampShade", (0, -0.050, 0.352))
    P.use(shade)
    R, r, L = 0.056, 0.053, 0.240
    P.mesh("Lamp_ShadeGlass", _shade_bm(R, r, L), glass, smooth=True, sharp=50.0)
    for sx in (-1, 1):
        P.mesh(f"Lamp_ShadeEnd_{sx}", _half_disc_bm(R - 0.001, thick=0.002), glass,
               loc=(sx * (L / 2 - 0.0015), 0, 0), smooth=False)
        arc = [(sx * (L / 2), R * math.cos(math.pi * i / 16), R * math.sin(math.pi * i / 16))
               for i in range(17)]
        P.tube(f"Lamp_ShadeRim_{sx}", arc, 0.0030, brass, segs=10)
    for sy in (-1, 1):
        P.box(f"Lamp_ShadeStrip_{sy}", (L, 0.0045, 0.0045), (0, sy * (R - 0.0015), 0.001), brass)
    P.cyl("Lamp_Socket", 0.0090, 0.046, (0, 0, 0.031), brass, segs=20)
    P.sphere("Lamp_Bulb", 0.0175, (0, 0, -0.008), bulb, u=24, v=14)
    for i in range(8):
        P.sphere(f"Lamp_Chain_{i}", 0.0022, (0.072, 0, -0.006 - i * 0.0062), gold, u=10, v=6)
    P.sphere("Lamp_ChainEnd", 0.0040, (0.072, 0, -0.058), gold, u=12, v=8)
    P.reset()

    # 柔和聚光：精准照亮胡桃夹子 + 发条火车 + 台面
    rz = Matrix.Rotation(lamp_rot, 4, "Z")
    bulb_local = Vector((0.0, -0.050, 0.352 - 0.008))
    bulb_world = Vector((-0.88, 0.66, TABLE_Z)) + (rz @ bulb_local)
    target = Vector((-0.06, 0.44, 0.90))
    ld = bpy.data.lights.new("WB_LampSpot", "SPOT")
    ld.energy = 55.0
    ld.color = (1.0, 0.82, 0.56)
    ld.spot_size = math.radians(112.0)
    ld.spot_blend = 0.75
    ld.shadow_soft_size = 0.045
    lo = bpy.data.objects.new("WB_LampSpot", ld)
    ctx.col.objects.link(lo)
    lo.location = bulb_world
    lo.rotation_euler = (target - bulb_world).to_track_quat("-Z", "Y").to_euler()
    lo["wb_group"] = P.name
    P.objs.append(lo)
    ctx.light = lo
    return P


# ============================================================================
#  8. 匠人生活细节
# ============================================================================
def _build_details(ctx):
    brass = _pbr("WB_Brass", (0.80, 0.58, 0.24), metallic=1.0, rough=0.28)
    gold = _pbr("WB_Gold", (0.96, 0.70, 0.22), metallic=1.0, rough=0.16)
    steel = _pbr("WB_Steel", (0.62, 0.63, 0.65), metallic=1.0, rough=0.30)

    # ---------- 散落的黄铜小齿轮 ----------
    P = ctx.prop("BrassGears", (0.08, 0.66, TABLE_Z))
    specs = [(-0.030, -0.040, 0.000, 0.024, 0.0200, 14, 0.005, 0.0050),
             (0.050, 0.040, 0.000, 0.016, 0.0132, 10, 0.004, 0.0035),
             (-0.100, 0.060, 0.000, 0.012, 0.0098, 8, 0.004, 0.0030),
             (-0.015, -0.025, 0.005, 0.018, 0.0150, 12, 0.004, 0.0040)]
    for i, (x, y, z, ro, rr, teeth, th, hole) in enumerate(specs):
        P.mesh(f"Gear_{i}", _gear_bm(ro, rr, teeth, th, hole, phase=0.37 * i), brass,
               loc=(x, y, z), smooth=False)
        P.torus(f"Gear_{i}_Hub", hole + 0.0022, 0.0012, (x, y, z + th), gold,
                seg_major=20, seg_minor=8)

    # ---------- 木柄雕刻凿子 ----------
    P = ctx.prop("Chisel", (-0.62, 0.20, TABLE_Z), rot_z=math.radians(8.0))
    tilt = 0.07393   # 让手柄最粗处与凿刃尖端同时贴合桌面
    ch = P.child("ChiselTilt", (0, 0, 0.0115), (0, tilt, 0))
    P.use(ch)
    wood_h = mat_walnut("WB_ChiselWood", c_dark=(0.16, 0.07, 0.025), c_mid=(0.34, 0.17, 0.07),
                        c_light=(0.50, 0.29, 0.14), wear=0.35, rough_base=0.42)
    P.lathe("Chisel_Handle", [(0.0058, -0.055), (0.0098, -0.045), (0.0115, -0.020),
                              (0.0110, -0.005), (0.0086, 0.010), (0.0076, 0.030)],
            (0, 0, 0), wood_h, segs=24, rot=(0, math.pi / 2, 0))
    P.cyl("Chisel_Ferrule", 0.0082, 0.016, (0.038, 0, 0), brass, segs=24, rot=(0, math.pi / 2, 0),
          bevel=0.0008)
    P.box("Chisel_Blade", (0.070, 0.012, 0.0030), (0.080, 0, 0), steel, bevel=0.0006)
    P.box("Chisel_Edge", (0.008, 0.012, 0.0016), (0.118, 0, 0), steel)
    P.reset()

    # ---------- 小油漆罐 + 画笔 ----------
    P = ctx.prop("PaintCans", (-0.60, 0.78, TABLE_Z))
    tin = _pbr("WB_Tin", (0.72, 0.73, 0.75), metallic=1.0, rough=0.22)
    paint_r = _pbr("WB_PaintRed", (0.62, 0.03, 0.03), rough=0.15, coat=1.0, coat_rough=0.02)
    paint_g = _pbr("WB_PaintGreen", (0.03, 0.32, 0.12), rough=0.15, coat=1.0, coat_rough=0.02)
    P.lathe("PaintCan_A", [(0.0290, 0.0), (0.0300, 0.002), (0.0300, 0.046), (0.0312, 0.047),
                           (0.0312, 0.049), (0.0290, 0.049), (0.0290, 0.008), (0.0, 0.008)],
            (0, 0, 0), tin, segs=32)
    P.lathe("PaintCan_A_Paint", [(0.0288, 0.040), (0.0, 0.040)], (0, 0, 0), paint_r, segs=32)
    P.lathe("PaintCan_B", [(0.0250, 0.0), (0.0260, 0.002), (0.0260, 0.038), (0.0272, 0.039),
                           (0.0272, 0.041), (0.0250, 0.041), (0.0250, 0.008), (0.0, 0.008)],
            (0.085, 0.040, 0), tin, segs=32)
    P.lathe("PaintCan_B_Paint", [(0.0248, 0.033), (0.0, 0.033)], (0.085, 0.040, 0), paint_g,
            segs=32)
    P.cyl("PaintCan_Lid", 0.0300, 0.0030, (-0.075, -0.090, 0.0015), tin, segs=32, bevel=0.0008)
    P.sphere("PaintCan_LidKnob", 0.0045, (-0.075, -0.090, 0.0045), gold, scale=(1, 1, 0.7),
             u=14, v=8)
    P.reset()

    P = ctx.prop("PaintBrush", (-0.40, 0.72, TABLE_Z), rot_z=math.radians(25.0))
    bh = P.child("BrushTilt", (0, 0, 0.0049375), (0, -0.0125, 0))
    P.use(bh)
    # 手柄锥度与倾角匹配 → 整条手柄底边 + 铜箍底边同时贴合桌面
    P.lathe("Brush_Handle", [(0.0040, -0.075), (0.0044, -0.040), (0.0050, 0.000), (0.0055, 0.045)],
            (0, 0, 0), wood_h, segs=16, rot=(0, math.pi / 2, 0))
    P.cyl("Brush_Ferrule", 0.0055, 0.020, (0.055, 0, 0), tin, segs=16, rot=(0, math.pi / 2, 0))
    P.lathe("Brush_Bristle", [(0.0055, 0.0), (0.0050, 0.010), (0.0030, 0.022), (0.0, 0.026)],
            (0.065, 0, 0), paint_r, segs=16, rot=(0, math.pi / 2, 0))
    P.reset()

    # ---------- 圣诞红陶瓷热可可杯 + 棉花糖 + 热气 ----------
    P = ctx.prop("CocoaMug", (0.68, 0.24, TABLE_Z), rot_z=math.radians(-20.0))
    cer_r = _pbr("WB_CeramicRed", (0.62, 0.03, 0.03), rough=0.18, coat=1.0, coat_rough=0.03)
    cer_w = _pbr("WB_CeramicWhite", (0.92, 0.90, 0.86), rough=0.18, coat=1.0, coat_rough=0.03)
    cocoa = _pbr("WB_Cocoa", (0.20, 0.085, 0.035), rough=0.18, coat=0.5, coat_rough=0.05)
    marsh = _pbr("WB_Marshmallow", (0.96, 0.94, 0.90), rough=0.75)
    P.lathe("Mug_Body", [(0.0300, 0.0), (0.0360, 0.004), (0.0400, 0.014), (0.0420, 0.045),
                         (0.0430, 0.078), (0.0445, 0.084), (0.0445, 0.088), (0.0425, 0.0895),
                         (0.0405, 0.088), (0.0390, 0.078), (0.0380, 0.045), (0.0360, 0.016),
                         (0.0300, 0.010)], (0, 0, 0), cer_r, segs=40)
    P.lathe("Mug_Band", [(0.0415, 0.056), (0.0437, 0.057), (0.0440, 0.068), (0.0420, 0.069)],
            (0, 0, 0), cer_w, segs=40, caps=(False, False))
    P.torus("Mug_GoldRim", 0.0445, 0.0014, (0, 0, 0.0885), gold, seg_major=40, seg_minor=8)
    P.lathe("Mug_Cocoa", [(0.0388, 0.0740), (0.0, 0.0740)], (0, 0, 0), cocoa, segs=40)
    for i, (mx, my, mz, rz) in enumerate(((0.013, 0.008, 0.0745, 0.3), (-0.012, 0.010, 0.0745, 1.1),
                                          (-0.006, -0.014, 0.0745, 2.0), (0.016, -0.011, 0.0745, 0.7))):
        P.cyl(f"Mug_Marshmallow_{i}", 0.0078, 0.0085, (mx, my, mz), marsh, segs=16,
              rot=(0.10 * math.sin(i * 2.1), 0.08 * math.cos(i * 1.7), rz), bevel=0.0012)
    handle = _catmull([(0.0410, 0, 0.070), (0.0600, 0, 0.068), (0.0690, 0, 0.050),
                       (0.0600, 0, 0.031), (0.0405, 0, 0.027)], samples=8)
    P.tube("Mug_Handle", handle, 0.0052, cer_r, segs=12)
    steam = mat_steam()
    for i, (sx, sy, rz) in enumerate(((0.0, 0.0, 0.0), (0.006, -0.004, 1.05), (-0.005, 0.005, 2.1))):
        P.mesh(f"Mug_Steam_{i}", _steam_bm(0.05, 0.11, seed=1.7 * i), steam,
               loc=(sx, sy, 0.090), rot=(0, 0, rz), smooth=True, sharp=80.0)
    P.reset()

    # ---------- 小瓷盘 + 两块姜饼人 ----------
    P = ctx.prop("CookiePlate", (0.44, 0.13, TABLE_Z))
    P.lathe("Plate_Body", [(0.0, 0.0), (0.040, 0.0), (0.046, 0.003), (0.070, 0.010),
                           (0.085, 0.014), (0.087, 0.016), (0.085, 0.0175), (0.070, 0.0125),
                           (0.046, 0.0065), (0.0, 0.0065)], (0, 0, 0), cer_w, segs=48)
    P.torus("Plate_GoldRim", 0.0862, 0.0012, (0, 0, 0.0165), gold, seg_major=48, seg_minor=8)
    gb = _pbr("WB_Gingerbread", (0.42, 0.20, 0.075), rough=0.78)
    icing = _pbr("WB_Icing", (0.96, 0.95, 0.92), rough=0.45)
    for gi, (gx, gy, grz) in enumerate(((0.022, 0.004, math.radians(20)),
                                       (-0.022, -0.004, math.radians(200)))):
        man = P.child(f"Gingerbread_{gi}", (gx, gy, 0.0065), (0, 0, grz))
        man.scale = (0.70, 0.70, 0.70)
        P.use(man)
        P.cyl(f"GB{gi}_Head", 0.0110, 0.0054, (0, 0.0180, 0.0027), gb, segs=20, bevel=0.0010)
        P.box(f"GB{gi}_Body", (0.0200, 0.0240, 0.0050), (0, 0, 0.0025), gb, bevel=0.0014)
        for sx in (-1, 1):
            P.box(f"GB{gi}_Arm_{sx}", (0.0220, 0.0080, 0.0046), (sx * 0.0155, 0.0060, 0.0023),
                  gb, bevel=0.0012, rot=(0, 0, sx * math.radians(22)))
            P.box(f"GB{gi}_Leg_{sx}", (0.0090, 0.0200, 0.0046), (sx * 0.0062, -0.0150, 0.0023),
                  gb, bevel=0.0012, rot=(0, 0, sx * math.radians(-14)))
            P.sphere(f"GB{gi}_Eye_{sx}", 0.0013, (sx * 0.0035, 0.0200, 0.0054), icing, u=8, v=6)
            P.box(f"GB{gi}_IcingArm_{sx}", (0.0030, 0.0085, 0.0006),
                  (sx * 0.0230, 0.0085, 0.0048), icing, rot=(0, 0, sx * math.radians(22)))
            P.box(f"GB{gi}_IcingLeg_{sx}", (0.0092, 0.0030, 0.0006),
                  (sx * 0.0085, -0.0215, 0.0048), icing, rot=(0, 0, sx * math.radians(-14)))
        P.sphere(f"GB{gi}_Button0", 0.0018, (0, 0.0040, 0.0050), icing, u=8, v=6)
        P.sphere(f"GB{gi}_Button1", 0.0018, (0, -0.0030, 0.0050), icing, u=8, v=6)
        P.box(f"GB{gi}_Smile", (0.0060, 0.0012, 0.0006), (0, 0.0150, 0.0055), icing)
    P.reset()
    return P


# ============================================================================
#  9. 对外入口
# ============================================================================
def build_workbench(scene=None):
    """构建 百年胡桃木玩具匠工作台 + 三大主角 + 匠人细节。返回信息字典。"""
    if scene is None:
        scene = bpy.context.scene
    _MATS.clear()
    col = WS.ensure_collection("Hero_Workbench")
    ctx = _Ctx(col)
    ctx.light = None
    ctx.table = None

    _build_table(ctx)
    _build_vise(ctx)
    _build_blueprint(ctx)
    _build_nutcracker(ctx)
    _build_train(ctx)
    _build_lamp(ctx)
    _build_details(ctx)

    # 桌面道具：严格贴合 Z=0.82（零悬空）
    bpy.context.view_layer.update()
    seat_report = {}
    for p in ctx.props:
        if p.name == "Workbench":
            continue
        mn = _world_min_z(p.objs)
        dz = TABLE_Z - mn
        if abs(dz) > 1e-9:
            p.root.location.z += dz
        seat_report[p.name] = round(dz, 9)
    bpy.context.view_layer.update()

    groups = {}
    for p in ctx.props:
        groups[p.name] = {
            "root": p.root.name,
            "objects": [o.name for o in p.objs],
            "min_z": round(_world_min_z(p.objs), 6),
        }
    return {
        "collection": col,
        "groups": groups,
        "seat_report": seat_report,
        "light": ctx.light,
        "table_objects": [o.name for o in ctx.table_objs],
        "object_count": len(col.objects),
        "materials": sorted(_MATS.keys()),
        "table_top_z": TABLE_Z,
    }


# ============================================================================
#  10. 自测（纯 CPU 构建校验，不渲染）
# ============================================================================
_ALLOWED_NODES = {
    "ShaderNodeOutputMaterial", "ShaderNodeBsdfPrincipled", "ShaderNodeTexCoord",
    "ShaderNodeMapping", "ShaderNodeTexNoise", "ShaderNodeTexWave", "ShaderNodeValToRGB",
    "ShaderNodeMath", "ShaderNodeMix", "ShaderNodeBump", "ShaderNodeObjectInfo",
    "ShaderNodeCombineXYZ", "ShaderNodeSeparateXYZ",
}


def _self_test():
    print("=" * 72)
    print("[mod_workbench] 自测开始 (Blender %s, 纯 CPU, 不渲染)" % bpy.app.version_string)
    assert bpy.app.version >= (4, 3, 0), "需要 Blender 4.3+"
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    except Exception:
        pass
    scene = bpy.context.scene
    try:
        scene.cycles.device = "CPU"      # 绝不启用 GPU
    except Exception:
        pass

    info = build_workbench(scene)
    col = info["collection"]
    assert col.name == "Hero_Workbench", col.name
    bpy.context.view_layer.update()

    problems = []
    # 1) 材质节点兼容性
    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        nt = m.node_tree
        outs = [n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial"]
        if not outs or not outs[0].inputs["Surface"].links:
            problems.append("材质 %s 缺少有效输出" % m.name)
        for n in nt.nodes:
            if n.bl_idname not in _ALLOWED_NODES:
                problems.append("材质 %s 使用了未登记节点 %s" % (m.name, n.bl_idname))
        for l in nt.links:
            if l.from_socket is None or l.to_socket is None:
                problems.append("材质 %s 存在无效连线" % m.name)
    # 2) 桌面道具底面贴合 Z=0.82
    tol = 1e-6
    boxes = {}
    for pname, g in info["groups"].items():
        if pname == "Workbench":
            continue
        mn = _world_min_z([bpy.data.objects[n] for n in g["objects"]])
        if abs(mn - TABLE_Z) > tol:
            problems.append("道具 %s 底面 z=%.8f 未贴合 %.3f" % (pname, mn, TABLE_Z))
        lo, hi = _world_bbox([bpy.data.objects[n] for n in g["objects"]])
        boxes[pname] = (lo, hi)
        print("  [贴合] %-14s min_z=%.6f  XY=[%.3f..%.3f] x [%.3f..%.3f]  物体数=%d"
              % (pname, mn, lo.x, hi.x, lo.y, hi.y, len(g["objects"])))
    # 3) 道具之间零穿模（XY 包围盒不相交）
    names = sorted(boxes.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a_lo, a_hi = boxes[names[i]]
            b_lo, b_hi = boxes[names[j]]
            if (a_lo.x < b_hi.x - 1e-4 and b_lo.x < a_hi.x - 1e-4 and
                    a_lo.y < b_hi.y - 1e-4 and b_lo.y < a_hi.y - 1e-4):
                problems.append("道具 %s 与 %s 的 XY 包围盒相交" % (names[i], names[j]))
    # 3b) 所有道具都在台面范围内（不悬出桌面边缘）
    tx0, tx1 = TABLE_CX - TABLE_W / 2, TABLE_CX + TABLE_W / 2
    ty0, ty1 = TABLE_CY - TABLE_D / 2, TABLE_CY + TABLE_D / 2
    for pname, (lo, hi) in boxes.items():
        if lo.x < tx0 + 0.004 or hi.x > tx1 - 0.004 or lo.y < ty0 + 0.004 or hi.y > ty1 - 0.004:
            problems.append("道具 %s 超出桌面范围" % pname)
    # 3c) 网格健全性
    for ob in col.objects:
        if ob.type != "MESH":
            continue
        if len(ob.data.vertices) == 0 or len(ob.data.polygons) == 0:
            problems.append("网格 %s 为空" % ob.name)
        if ob.parent is None and ob.name not in [g["root"] for g in info["groups"].values()]:
            problems.append("物体 %s 未挂载到道具根节点" % ob.name)
    # 4) 台面顶面
    top = [bpy.data.objects[n] for n in info["table_objects"] if "TopPlank" in n]
    mx = max((o.matrix_world @ v.co).z for o in top for v in o.data.vertices)
    if abs(mx - TABLE_Z) > tol:
        problems.append("台面顶面 z=%.8f != %.3f" % (mx, TABLE_Z))
    print("  [台面] 顶面 z=%.6f (期望 %.3f)" % (mx, TABLE_Z))
    # 5) 发条钥匙动画
    key = bpy.data.objects.get("WindupKey_Mesh")
    if key is None or key.animation_data is None or key.animation_data.action is None:
        problems.append("发条钥匙缺少动画")
    else:
        fcs = list(key.animation_data.action.fcurves)
        fr = sorted({int(kp.co[0]) for fc in fcs for kp in fc.keyframe_points})
        if fr != [1, 240]:
            problems.append("钥匙关键帧范围 %s != [1,240]" % fr)
        print("  [动画] WindupKey_Mesh 关键帧=%s 曲线数=%d" % (fr, len(fcs)))
    # 6) 灯光
    if info["light"] is None or info["light"].data.type != "SPOT":
        problems.append("缺少台灯聚光")
    else:
        print("  [灯光] %s energy=%.1f spot=%.0f°" % (info["light"].name, info["light"].data.energy,
                                                   math.degrees(info["light"].data.spot_size)))
    print("  [统计] 物体总数=%d  材质=%d  道具组=%d"
          % (info["object_count"], len(info["materials"]), len(info["groups"])))
    print("  [贴合修正] %s" % info["seat_report"])
    if problems:
        for p in problems:
            print("  !! 问题:", p)
        raise SystemExit("SELF-TEST FAILED (%d)" % len(problems))
    print("[mod_workbench] SELF-TEST OK — 零报错 / 节点兼容 / 桌面道具全部贴合 Z=%.2f" % TABLE_Z)
    print("=" * 72)


if __name__ == "__main__":
    _self_test()
