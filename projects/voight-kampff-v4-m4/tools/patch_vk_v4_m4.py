"""V4 Photorealism Polish Patch for Day 4: Voight-Kampff Rain-Night Interrogation Room.

Usage (identical CLI to patch_vk_v3.py; runs on macOS Blender 4.3.2 and Windows RTX 5070 Ti / Blender 4.5):
    blender --background --factory-startup --python patch_vk_v4_m4.py -- <in_blend> <out_blend>

Applies five focused cinema refinements to the verified V3 master and self-verifies before saving:
  1. ORIGAMI_SHEEP rebuilt as a diamond-folded origami sheep (two overlapping faceted diamond body shells,
     dorsal crease ridge, tapered folded legs, folded diamond head, drooping ears, stubby tail) and
     ORIGAMI_UNICORN subtly refined (folded mane pleats, thinner tapered legs / horn tip); foil micro-creases enhanced.
  2. Macro cigarette realism: char ring, craggy ash cone, scorched paper, ashtray ash bed + crushed stub.
  3. Tactile micro-detail: alarm clock dial faces CAM_S01, bent steel paperclip, worn LAPD rubber stamp,
     coiled braided power cord to the north-wall conduit, damp window-sill seepage.
  4. S01 framing: hanging enamel lamp lowered so its lower rim and glowing bulb edge sit in the upper frame.
  5. Strict verification assertions (grounding, clock facing, timeline, compositor device, zero NaN).

The patch is idempotent: re-running it on an already patched file replaces its own objects/materials cleanly.
"""
from __future__ import annotations

import math
import os
import random
import sys

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector, noise
from mathutils.bvhtree import BVHTree

LAMP_DROP = 0.080  # m: hanging lamp lowered so its rim/bulb edge reads in the upper third of S01
CORD_RADIUS = 0.0035  # m: 7 mm braided mains cord
CLIP_WIRE_RADIUS = 0.00045  # m: 0.9 mm steel paperclip wire


# =============================================================================== generic helpers
def sock(sockets, identifier: str):
    """Socket lookup by identifier (stable across Blender 4.3 / 4.5, unlike duplicate socket names)."""
    for s in sockets:
        if s.identifier == identifier:
            return s
    raise KeyError(f"socket identifier {identifier!r} not found in {[s.identifier for s in sockets]}")


def mix_color(nt, blend: str = "MIX"):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = blend
    return n, sock(n.inputs, "Factor_Float"), sock(n.inputs, "A_Color"), sock(n.inputs, "B_Color"), sock(n.outputs, "Result_Color")


def mix_float(nt):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "FLOAT"
    return n, sock(n.inputs, "Factor_Float"), sock(n.inputs, "A_Float"), sock(n.inputs, "B_Float"), sock(n.outputs, "Result_Float")


def principled(nt):
    return next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")


def new_material(name: str):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    return m, nt, principled(nt)


def color_ramp(nt, stops, interpolation: str = "LINEAR"):
    """stops: [(pos, (r, g, b)), ...] -> (node, input socket, output socket)."""
    n = nt.nodes.new("ShaderNodeValToRGB")
    cr = n.color_ramp
    cr.interpolation = interpolation
    while len(cr.elements) < len(stops):
        cr.elements.new(0.5)
    for el, (pos, col) in zip(cr.elements, stops):
        el.position = pos
        el.color = (col[0], col[1], col[2], 1.0)
    return n, n.inputs[0], n.outputs[0]


def map_range(nt, src, fmin, fmax, tmin=0.0, tmax=1.0, smooth: bool = False):
    """Clamped map range fed by `src` (socket or float) -> result socket."""
    n = nt.nodes.new("ShaderNodeMapRange")
    n.clamp = True
    n.interpolation_type = "SMOOTHSTEP" if smooth else "LINEAR"
    n.inputs["From Min"].default_value = fmin
    n.inputs["From Max"].default_value = fmax
    n.inputs["To Min"].default_value = tmin
    n.inputs["To Max"].default_value = tmax
    if isinstance(src, (int, float)):
        n.inputs[0].default_value = float(src)
    else:
        nt.links.new(src, n.inputs[0])
    return n.outputs[0]


def noise_tex(nt, vec_socket, scale, detail=4.0, roughness=0.6):
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = roughness
    nt.links.new(vec_socket, n.inputs["Vector"])
    return n, n.outputs[0]


def bump_node(nt, height_socket, strength, distance):
    n = nt.nodes.new("ShaderNodeBump")
    n.inputs["Strength"].default_value = strength
    n.inputs["Distance"].default_value = distance
    nt.links.new(height_socket, n.inputs["Height"])
    return n, n.outputs[0]


def math_node(nt, op, a=None, b=None, c=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for idx, val in enumerate((a, b, c)):
        if val is None:
            continue
        if isinstance(val, (int, float)):
            n.inputs[idx].default_value = float(val)
        else:
            nt.links.new(val, n.inputs[idx])
    return n, n.outputs[0]


def remove_object(name: str) -> None:
    ob = bpy.data.objects.get(name)
    if ob is None:
        return
    data = ob.data
    bpy.data.objects.remove(ob, do_unlink=True)
    if data is not None and getattr(data, "users", 1) == 0:
        if isinstance(data, bpy.types.Mesh):
            bpy.data.meshes.remove(data)
        elif isinstance(data, bpy.types.Curve):
            bpy.data.curves.remove(data)


def remove_material(name: str) -> None:
    m = bpy.data.materials.get(name)
    if m is not None and m.users == 0:
        bpy.data.materials.remove(m)


def mesh_from_bmesh(name: str, bm: bmesh.types.BMesh, materials, smooth: bool | None, sharp_angle_deg: float | None = None, recalc: bool = True) -> bpy.types.Mesh:
    """Finalise a bmesh into a mesh datablock: optional sharp edges by angle, shading, validation.
    smooth=True/False forces all faces; smooth=None keeps the per-face flags set by the caller.
    recalc=False keeps hand-oriented open sheets (flaps) as they are."""
    if recalc:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if sharp_angle_deg is not None:
        lim = math.radians(sharp_angle_deg)
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > lim:
                e.smooth = False
    if smooth is not None:
        for f in bm.faces:
            f.smooth = smooth
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for m in materials:
        me.materials.append(m)
    me.validate(verbose=False)
    me.update()
    return me


def add_object(name: str, data, collection: bpy.types.Collection, parent: bpy.types.Object | None = None) -> bpy.types.Object:
    ob = bpy.data.objects.new(name, data)
    collection.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    return ob


def mesh_world_z_range(ob: bpy.types.Object) -> tuple[float, float]:
    mw = ob.matrix_world
    zs = [(mw @ v.co).z for v in ob.data.vertices]
    return min(zs), max(zs)


def hierarchy_meshes(root: bpy.types.Object) -> list[bpy.types.Object]:
    out, stack = [], [root]
    while stack:
        o = stack.pop()
        stack.extend(o.children)
        if o.type == "MESH":
            out.append(o)
    return out


def ground_object(ob: bpy.types.Object, desk_z: float) -> float:
    """Shift ob in world Z so its lowest vertex rests exactly on desk_z. Returns final (min_z - desk_z)."""
    bpy.context.view_layer.update()
    lo, _ = mesh_world_z_range(ob)
    ob.location.z += desk_z - lo
    bpy.context.view_layer.update()
    lo2, _ = mesh_world_z_range(ob)
    return lo2 - desk_z


def desk_top_z() -> float:
    desk = bpy.data.objects["FURN_METAL_DESK"]
    bpy.context.view_layer.update()
    return max(mesh_world_z_range(m)[1] for m in hierarchy_meshes(desk))


def catmull_rom(ctrl: list[Vector], step: float) -> list[Vector]:
    """Uniform Catmull-Rom through control points, sampled roughly every `step` metres."""
    P = [Vector(p) for p in ctrl]
    P = [P[0] * 2.0 - P[1]] + P + [P[-1] * 2.0 - P[-2]]
    out: list[Vector] = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        nseg = max(2, int(math.ceil((p2 - p1).length / step)))
        for k in range(nseg):
            t = k / float(nseg)
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2.0 * p1) + (-p0 + p2) * t + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2 + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3))
    out.append(P[-2].copy())
    return out


def sweep_tube(name: str, pts: list[Vector], radius: float, segs: int, collection, material, cap: bool = True) -> bpy.types.Object:
    """Sweep a circle along a polyline with parallel-transport frames; UV = (arc length in m, angle 0..1)."""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    tang = [(pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized() for i in range(n)]
    t0 = tang[0]
    ref = Vector((0.0, 0.0, 1.0)) if abs(t0.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    nrm = (ref - t0 * ref.dot(t0)).normalized()
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    rings, arcs, arc = [], [], 0.0
    for i in range(n):
        if i > 0:
            q = tang[i - 1].rotation_difference(tang[i])
            nrm = q @ nrm
            nrm = (nrm - tang[i] * nrm.dot(tang[i])).normalized()
            arc += (pts[i] - pts[i - 1]).length
        arcs.append(arc)
        bi = tang[i].cross(nrm)
        rings.append([bm.verts.new(pts[i] + radius * (math.cos(2.0 * math.pi * j / segs) * nrm + math.sin(2.0 * math.pi * j / segs) * bi)) for j in range(segs)])
    for i in range(n - 1):
        for j in range(segs):
            jn = (j + 1) % segs
            f = bm.faces.new((rings[i][j], rings[i][jn], rings[i + 1][jn], rings[i + 1][j]))
            f.smooth = True
            uvs = ((arcs[i], j / segs), (arcs[i], (j + 1) / segs), (arcs[i + 1], (j + 1) / segs), (arcs[i + 1], j / segs))
            for loop, uvv in zip(f.loops, uvs):
                loop[uv].uv = uvv
    if cap:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
    me = mesh_from_bmesh(name + "_Mesh", bm, [material], smooth=True, sharp_angle_deg=60.0)
    return add_object(name, me, collection)


def cylinder_mesh(name: str, radius: float, depth: float, segs: int, material, radius2: float | None = None) -> bpy.types.Mesh:
    """Z-axis cylinder/cone centred on its origin, smooth sides with sharp rims."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=radius, radius2=radius if radius2 is None else radius2, depth=depth)
    return mesh_from_bmesh(name, bm, [material], smooth=True, sharp_angle_deg=40.0)


def lathe_mesh(name: str, profile: list[tuple[float, float]], segs: int, material, smooth: bool = True, sharp_angle_deg: float | None = 35.0) -> bpy.types.Mesh:
    """Revolve a (radius, z) profile around Z; radius 0 collapses to a pole vertex."""
    bm = bmesh.new()
    rings = []
    for r, z in profile:
        if r < 1e-7:
            rings.append([bm.verts.new((0.0, 0.0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2.0 * math.pi * i / segs), r * math.sin(2.0 * math.pi * i / segs), z)) for i in range(segs)])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            if len(r0) == 1 and len(r1) == 1:
                continue
            if len(r0) == 1:
                bm.faces.new((r0[0], r1[ni], r1[i]))
            elif len(r1) == 1:
                bm.faces.new((r0[i], r0[ni], r1[0]))
            else:
                bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    return mesh_from_bmesh(name, bm, [material], smooth=smooth, sharp_angle_deg=sharp_angle_deg)


# =============================================================================== 1. origami sheep + unicorn
def _add_block(bm, stations) -> None:
    """Closed faceted shell lofted through hexagonal rings (x, z_top, y_upper, z_upper, y_lower, z_lower, z_bottom).
    Each ring is a diamond-like hexagon: dorsal ridge, upper flank, lower flank, belly ridge, mirrored."""
    rings = []
    for x, zt, yu, zu, yl, zl, zb in stations:
        rings.append([bm.verts.new(p) for p in ((x, 0.0, zt), (x, yu, zu), (x, yl, zl), (x, 0.0, zb), (x, -yl, zl), (x, -yu, zu))])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(6):
            ni = (i + 1) % 6
            bm.faces.new((r0[i], r0[ni], r1[i]))
            bm.faces.new((r0[ni], r1[ni], r1[i]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])


def _add_leg(bm, hip, foot, a0, b0, a1, b1) -> None:
    """Tapered folded leg: flat rhombus section (a along X, b along Y) at the hip -> tiny rhombus at the foot."""
    hx, hy, hz = hip
    fx, fy, fz = foot
    top = [bm.verts.new(p) for p in ((hx + a0, hy, hz), (hx, hy + b0, hz), (hx - a0, hy, hz), (hx, hy - b0, hz))]
    bot = [bm.verts.new(p) for p in ((fx + a1, fy, fz), (fx, fy + b1, fz), (fx - a1, fy, fz), (fx, fy - b1, fz))]
    for i in range(4):
        ni = (i + 1) % 4
        bm.faces.new((top[i], top[ni], bot[i]))
        bm.faces.new((top[ni], bot[ni], bot[i]))
    bm.faces.new(top)
    bm.faces.new(list(reversed(bot)))


def build_sheep_mesh(mat: bpy.types.Material) -> bpy.types.Mesh:
    """Museum-grade diamond-folded origami sheep, local frame: +X head, +Y left, Z up, feet exactly at Z = 0."""
    bm = bmesh.new()
    # --- body: two overlapping folded diamond shells (shoulder diamond sleeves over the hip diamond) ---
    hip = (  # x, z_top, y_upper, z_upper, y_lower, z_lower, z_bottom
        (-0.0255, 0.0345, 0.0045, 0.0270, 0.0030, 0.0200, 0.0165),
        (-0.0125, 0.0400, 0.0150, 0.0285, 0.0100, 0.0160, 0.0138),
        (-0.0005, 0.0372, 0.0118, 0.0270, 0.0082, 0.0165, 0.0145),
    )
    shoulder = (
        (-0.0045, 0.0388, 0.0138, 0.0276, 0.0097, 0.0166, 0.0138),
        (0.0080, 0.0412, 0.0158, 0.0295, 0.0105, 0.0155, 0.0135),
        (0.0200, 0.0340, 0.0060, 0.0285, 0.0045, 0.0200, 0.0170),
    )
    _add_block(bm, hip)
    _add_block(bm, shoulder)
    # --- four tapered folded legs, feet exactly on Z = 0 ---
    for s in (1.0, -1.0):
        _add_leg(bm, (0.0085, s * 0.0065, 0.0185), (0.0125, s * 0.0090, 0.0), 0.0040, 0.0014, 0.00050, 0.00035)
        _add_leg(bm, (-0.0125, s * 0.0065, 0.0185), (-0.0165, s * 0.0090, 0.0), 0.0040, 0.0014, 0.00050, 0.00035)
    # --- neck (diamond section) rising from the withers into the back of the head ---
    nt = bm.verts.new((0.0120, 0.0, 0.0378))
    nf = bm.verts.new((0.0185, 0.0, 0.0290))
    ns = {s: bm.verts.new((0.0150, s * 0.0050, 0.0320)) for s in (1.0, -1.0)}
    poll = bm.verts.new((0.0205, 0.0, 0.0470))  # top-back of the head
    jaw = bm.verts.new((0.0238, 0.0, 0.0340))  # throat / tucked jaw
    cheek = {s: bm.verts.new((0.0262, s * 0.0072, 0.0400)) for s in (1.0, -1.0)}
    snout = bm.verts.new((0.0352, 0.0, 0.0346))  # sharp tucked snout
    for s in (1.0, -1.0):
        c, o = cheek[s], cheek[-s]
        bm.faces.new((nt, ns[s], c, poll))
        bm.faces.new((ns[s], nf, jaw, c))
        bm.faces.new((poll, c, snout))
        bm.faces.new((c, jaw, snout))
        bm.faces.new((poll, jaw, c))
    bm.faces.new((ns[1.0], nt, ns[-1.0], nf))  # neck root cap (hidden inside the body)
    # --- crisp stubby folded tail ---
    ta = bm.verts.new((-0.0240, 0.0034, 0.0332))
    tb = bm.verts.new((-0.0240, -0.0034, 0.0332))
    tc = bm.verts.new((-0.0248, 0.0, 0.0272))
    tt = bm.verts.new((-0.0325, 0.0, 0.0335))
    bm.faces.new((ta, tb, tt))
    bm.faces.new((tb, tc, tt))
    bm.faces.new((tc, ta, tt))
    bm.faces.new((ta, tc, tb))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)  # closed shells are now outward-facing

    # --- overlapping folded diamond flanks: shallow 4-facet diamond pleats laid over each body shell ---
    bvh = BVHTree.FromBMesh(bm)

    def surf(x, z, s):
        hit = bvh.ray_cast(Vector((x, s * 0.1, z)), Vector((0.0, -s, 0.0)))
        return hit[0].y if hit[0] is not None else 0.0

    def tri_y(a, b, c, x, z):
        den = (b.z - c.z) * (a.x - c.x) + (c.x - b.x) * (a.z - c.z)
        if abs(den) < 1e-14:
            return None
        u = ((b.z - c.z) * (x - c.x) + (c.x - b.x) * (z - c.z)) / den
        v = ((c.z - a.z) * (x - c.x) + (a.x - c.x) * (z - c.z)) / den
        w = 1.0 - u - v
        return u * a.y + v * b.y + w * c.y if min(u, v, w) >= 0.0 else None

    bary = ((1 / 3, 1 / 3, 1 / 3), (0.6, 0.2, 0.2), (0.2, 0.6, 0.2), (0.2, 0.2, 0.6), (0.45, 0.45, 0.1), (0.45, 0.1, 0.45), (0.1, 0.45, 0.45))

    def add_diamond(s, corners, center, off, lift):
        cx, cz = center
        pts = [Vector((x, surf(x, z, s) + s * off, z)) for x, z in corners]
        c = Vector((cx, surf(cx, cz, s) + s * (off + lift), cz))
        for _ in range(10):  # raise the pleat apex until every facet clears the body underneath
            ok = True
            for i in range(4):
                a, b = pts[i], pts[(i + 1) % 4]
                for u, v, w in bary:
                    x, z = u * a.x + v * b.x + w * c.x, u * a.z + v * b.z + w * c.z
                    ty = tri_y(a, b, c, x, z)
                    if ty is not None and s * (ty - surf(x, z, s)) < 0.00025:
                        ok = False
            if ok:
                break
            c.y += s * 0.0004
        vs = [bm.verts.new(p) for p in pts] + [bm.verts.new(c)]
        for i in range(4):
            f = bm.faces.new((vs[i], vs[(i + 1) % 4], vs[4]))
            f.normal_update()
            if f.normal.y * s < 0.0:
                f.normal_flip()

    for s in (1.0, -1.0):
        add_diamond(s, ((-0.0128, 0.0352), (-0.0018, 0.0270), (-0.0128, 0.0192), (-0.0205, 0.0268)), (-0.0125, 0.0272), 0.0005, 0.0026)  # hip diamond
        add_diamond(s, ((0.0060, 0.0362), (0.0168, 0.0272), (0.0060, 0.0186), (-0.0062, 0.0270)), (0.0068, 0.0274), 0.0010, 0.0026)  # shoulder diamond (on top)
        # drooping angled triangular ear: two facets folded along the crease
        ea = Vector((0.0244, s * 0.0064, 0.0426))
        eb = Vector((0.0200, s * 0.0068, 0.0404))
        ec = Vector((0.0216, s * 0.0128, 0.0408))
        et = Vector((0.0186, s * 0.0172, 0.0332))
        va, vb, vc, vt = (bm.verts.new(p) for p in (ea, eb, ec, et))
        bm.faces.new((va, vc, vt))
        bm.faces.new((vc, vb, vt))
    return mesh_from_bmesh("ORIGAMI_SHEEP_Mesh", bm, [mat], smooth=False, recalc=False)


def _prism(bm, p0, p1, w0, h0, w1, h1, diamond: bool = False):
    """Tapered prism between two points (rectangular or folded-diamond section). Returns (side, up) frame."""
    p0, p1 = Vector(p0), Vector(p1)
    d = (p1 - p0).normalized()
    up = Vector((0.0, 0.0, 1.0))
    if abs(d.dot(up)) > 0.95:
        up = Vector((1.0, 0.0, 0.0))
    side = d.cross(up).normalized()
    u = side.cross(d).normalized()
    if diamond:
        c0 = [p0 + side * w0, p0 + u * h0, p0 - side * w0, p0 - u * h0]
        c1 = [p1 + side * w1, p1 + u * h1, p1 - side * w1, p1 - u * h1]
    else:
        c0 = [p0 + side * w0 - u * h0, p0 - side * w0 - u * h0, p0 - side * w0 + u * h0, p0 + side * w0 + u * h0]
        c1 = [p1 + side * w1 - u * h1, p1 - side * w1 - u * h1, p1 - side * w1 + u * h1, p1 + side * w1 + u * h1]
    vs = [bm.verts.new(p) for p in c0 + c1]
    for i in range(4):
        ni = (i + 1) % 4
        bm.faces.new((vs[i], vs[ni], vs[4 + ni], vs[4 + i]))
    bm.faces.new((vs[3], vs[2], vs[1], vs[0]))
    bm.faces.new((vs[4], vs[5], vs[6], vs[7]))
    return d, u


def build_unicorn_mesh(mat: bpy.types.Material) -> bpy.types.Mesh:
    """V3 unicorn silhouette refined: folded-diamond thinner tapered legs / horn / ears / tail + mane pleats."""
    bm = bmesh.new()
    _prism(bm, (-0.026, 0.0, 0.038), (0.024, 0.0, 0.044), 0.011, 0.014, 0.013, 0.016)  # torso
    for p0, p1 in (
        ((0.018, 0.008, 0.040), (0.025, 0.011, 0.0)),
        ((0.018, -0.008, 0.040), (0.022, -0.011, 0.0)),
        ((-0.020, 0.008, 0.036), (-0.028, 0.011, 0.0)),
        ((-0.020, -0.008, 0.036), (-0.025, -0.011, 0.0)),
    ):
        _prism(bm, p0, p1, 0.0042, 0.0058, 0.00050, 0.00070, diamond=True)  # thin folded legs tapering to a point
    d, u = _prism(bm, (0.019, 0.0, 0.046), (0.033, 0.0, 0.078), 0.009, 0.011, 0.006, 0.007)  # neck
    _prism(bm, (0.030, 0.0, 0.076), (0.052, 0.0, 0.068), 0.007, 0.008, 0.0025, 0.003)  # head / muzzle
    _prism(bm, (0.035, 0.0, 0.079), (0.059, 0.0, 0.095), 0.0027, 0.0027, 0.00016, 0.00016, diamond=True)  # horn
    for s in (1.0, -1.0):
        _prism(bm, (0.027, s * 0.005, 0.078), (0.023, s * 0.009, 0.088), 0.003, 0.002, 0.0005, 0.0005, diamond=True)
    _prism(bm, (-0.025, 0.0, 0.042), (-0.048, 0.0, 0.026), 0.005, 0.006, 0.0012, 0.0015, diamond=True)  # tail
    # crisp folded triangular mane pleats along the back edge of the neck (alternating V folds)
    a_root = Vector((0.019, 0.0, 0.046)) + u * 0.011
    b_root = Vector((0.033, 0.0, 0.078)) + u * 0.007
    sweep = (u * 0.95 - d * 0.30).normalized()
    n_pleats = 6
    for k in range(n_pleats):
        t0 = 0.05 + 0.90 * k / n_pleats
        t1 = 0.05 + 0.90 * (k + 0.86) / n_pleats
        pa = a_root.lerp(b_root, t0) - u * 0.0006
        pb = a_root.lerp(b_root, t1) - u * 0.0006
        pc = (pa + pb) * 0.5 + Vector((0.0, 0.0012, 0.0)) - u * 0.0004  # crease root
        pt = (pa + pb) * 0.5 + sweep * (0.0118 if k % 2 == 0 else 0.0095) + Vector((0.0, -0.0042 - 0.0006 * (k % 2), 0.0))  # tips fall to the camera side
        va, vb, vc, vt = (bm.verts.new(p) for p in (pa, pb, pc, pt))
        bm.faces.new((va, vc, vt))
        bm.faces.new((vc, vb, vt))
    return mesh_from_bmesh("ORIGAMI_UNICORN_Mesh", bm, [mat], smooth=False)


def enhance_foil(mat: bpy.types.Material, bump_strength: float, medium_weight: float, fine_weight: float, rough_min: float, rough_max: float) -> None:
    """Layer medium (4 mm) and fine (1 mm) crease noise onto the foil bump so highlights break up across every facet."""
    nt = mat.node_tree
    if nt.nodes.get("V4_FOIL_CREASE"):
        return
    bump = next(n for n in nt.nodes if n.type == "BUMP")
    tc = next(n for n in nt.nodes if n.type == "TEX_COORD")
    src = bump.inputs["Height"].links[0].from_socket
    _, med = noise_tex(nt, tc.outputs["Object"], 260.0, detail=4.0, roughness=0.65)
    _, fine = noise_tex(nt, tc.outputs["Object"], 900.0, detail=3.0, roughness=0.7)
    _, h1 = math_node(nt, "MULTIPLY_ADD", med, medium_weight, src)
    add, height = math_node(nt, "MULTIPLY_ADD", fine, fine_weight, h1)
    add.name = "V4_FOIL_CREASE"
    nt.links.new(height, bump.inputs["Height"])
    bump.inputs["Strength"].default_value = bump_strength
    mr = next(n for n in nt.nodes if n.type == "MAP_RANGE")
    mr.inputs["To Min"].default_value = rough_min
    mr.inputs["To Max"].default_value = rough_max


def upgrade_origami(desk_z: float) -> dict:
    bpy.context.view_layer.update()
    sheep = bpy.data.objects["ORIGAMI_SHEEP"]
    uni = bpy.data.objects["ORIGAMI_UNICORN"]
    sheep_mat = bpy.data.materials["MAT_ORIGAMI_SHEEP_FOIL"]
    uni_mat = bpy.data.materials["MAT_ORIGAMI_UNICORN_FOIL"]
    enhance_foil(sheep_mat, bump_strength=0.27, medium_weight=0.24, fine_weight=0.10, rough_min=0.20, rough_max=0.34)
    enhance_foil(uni_mat, bump_strength=0.21, medium_weight=0.14, fine_weight=0.06, rough_min=0.19, rough_max=0.33)
    for ob, builder, scale, yaw in ((sheep, build_sheep_mesh, 1.45, -145.0), (uni, build_unicorn_mesh, 1.22, -38.0)):
        old = ob.data
        old.name = ob.name + "_V3_old"
        ob.data = builder(ob.data.materials[0])
        bpy.data.meshes.remove(old)
        ob.scale = (scale, scale, scale)
        ob.rotation_euler = (0.0, 0.0, math.radians(yaw))
    sheep.location.x, sheep.location.y = 0.56, 0.18
    uni.location.x, uni.location.y = 0.44, 0.15
    err_s = ground_object(sheep, desk_z)
    err_u = ground_object(uni, desk_z)
    return {"sheep_err": err_s, "uni_err": err_u}


# =============================================================================== 2. macro cigarette & ashtray
def upgrade_cigarette_paper(mat: bpy.types.Material) -> None:
    """White paper -> toasted brown scorch over the last 4 mm before the char ring, plus faint mottling."""
    nt = mat.node_tree
    if nt.nodes.get("V4_CIG_PAPER"):
        return
    bsdf = principled(nt)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    t = map_range(nt, sep.outputs["Z"], 0.01725, 0.02125)
    ramp, rin, rout = color_ramp(nt, [(0.0, (0.84, 0.82, 0.75)), (0.55, (0.78, 0.66, 0.46)), (1.0, (0.34, 0.19, 0.09))])
    ramp.name = "V4_CIG_PAPER"
    nt.links.new(t, rin)
    _, n = noise_tex(nt, tc.outputs["Object"], 900.0, detail=3.0, roughness=0.6)
    mot = map_range(nt, n, 0.30, 0.70, 0.93, 1.0)
    _, fac, a, b, out = mix_color(nt, "MULTIPLY")
    fac.default_value = 1.0
    nt.links.new(rout, a)
    nt.links.new(mot, b)
    nt.links.new(out, bsdf.inputs["Base Color"])


def upgrade_ember_material(mat: bpy.types.Material) -> None:
    """Keep the animated emission pulse; drive colour by an axial heat ramp and a dark crusted-ash fleck layer."""
    nt = mat.node_tree
    if nt.nodes.get("V4_CIG_EMBER"):
        return
    bsdf = principled(nt)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    t = map_range(nt, sep.outputs["Z"], -0.0025, 0.0025)
    ramp, rin, rout = color_ramp(
        nt,
        [(0.0, (0.50, 0.045, 0.004)), (0.25, (1.0, 0.20, 0.02)), (0.5, (1.0, 0.44, 0.09)), (0.75, (1.0, 0.20, 0.02)), (1.0, (0.42, 0.035, 0.004))],
    )
    ramp.name = "V4_CIG_EMBER"
    nt.links.new(t, rin)
    _, n = noise_tex(nt, tc.outputs["Object"], 2200.0, detail=4.0, roughness=0.65)
    crust = map_range(nt, n, 0.32, 0.62, 0.30, 1.0)
    _, fac, a, b, out = mix_color(nt, "MULTIPLY")
    fac.default_value = 1.0
    nt.links.new(rout, a)
    nt.links.new(crust, b)
    nt.links.new(out, bsdf.inputs["Emission Color"])
    bsdf.inputs["Base Color"].default_value = (0.05, 0.04, 0.04, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.9


def make_char_ring_material() -> bpy.types.Material:
    """2.5 mm scorch ring: brown toasted paper -> black char -> dull red glow where it meets the ember."""
    m, nt, bsdf = new_material("MAT_CIG_CHAR_RING")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    t = map_range(nt, sep.outputs["Z"], -0.00125, 0.00125)
    _, rin, rout = color_ramp(
        nt, [(0.0, (0.22, 0.11, 0.05)), (0.30, (0.045, 0.026, 0.016)), (0.78, (0.018, 0.011, 0.009)), (1.0, (0.09, 0.016, 0.004))]
    )
    nt.links.new(t, rin)
    nt.links.new(rout, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.92
    glow = map_range(nt, t, 0.55, 1.0, 0.0, 3.0, smooth=True)
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.13, 0.02, 1.0)
    nt.links.new(glow, bsdf.inputs["Emission Strength"])
    _, n = noise_tex(nt, tc.outputs["Object"], 2600.0, detail=4.0, roughness=0.7)
    _, bout = bump_node(nt, n, 0.35, 0.0002)
    nt.links.new(bout, bsdf.inputs["Normal"])
    return m


def make_ash_material(name: str, scale: float, glow: bool) -> bpy.types.Material:
    """Craggy burned ash: dark-grey / off-white noise + voronoi flecks, strong fine bump, optional ember bleed."""
    m, nt, bsdf = new_material(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    _, n1 = noise_tex(nt, tc.outputs["Object"], scale, detail=6.0, roughness=0.7)
    _, rin, rout = color_ramp(nt, [(0.30, (0.15, 0.145, 0.14)), (0.50, (0.46, 0.45, 0.43)), (0.72, (0.78, 0.76, 0.72))])
    nt.links.new(n1, rin)
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "F1"
    vor.inputs["Scale"].default_value = scale * 1.6
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    fleck = map_range(nt, vor.outputs[0], 0.0, 0.30, 0.60, 1.0)
    _, fac, a, b, out = mix_color(nt, "MULTIPLY")
    fac.default_value = 1.0
    nt.links.new(rout, a)
    nt.links.new(fleck, b)
    nt.links.new(out, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.96
    _, h1 = math_node(nt, "MULTIPLY_ADD", vor.outputs[0], 0.45, n1)
    _, bout = bump_node(nt, h1, 0.65, 0.0003)
    nt.links.new(bout, bsdf.inputs["Normal"])
    if glow:
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Object"], sep.inputs[0])
        g = map_range(nt, sep.outputs["Z"], 0.0004, 0.0030, 1.4, 0.0, smooth=True)
        bsdf.inputs["Emission Color"].default_value = (1.0, 0.16, 0.02, 1.0)
        nt.links.new(g, bsdf.inputs["Emission Strength"])
    return m


def build_ash_cone_mesh(mat: bpy.types.Material) -> bpy.types.Mesh:
    """9 mm craggy burned ash tip: noisy tapered column, slightly bent, base at local Z = 0."""
    bm = bmesh.new()
    segs, rings, length = 20, 12, 0.009
    rows = []
    for k in range(rings + 1):
        t = k / float(rings)
        r = 0.00395 * (1.0 - 0.50 * t**1.7)
        droop = Vector((0.0007 * t * t, -0.0004 * t * t, 0.0))
        row = []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            ca, sa = math.cos(a), math.sin(a)
            n = noise.noise(Vector((ca * 2.3, sa * 2.3, t * 5.0 + 3.7)))
            rr = r * (1.0 + 0.085 * n * (0.35 + 0.65 * t)) + 0.00012 * n
            zz = length * t + 0.00028 * noise.noise(Vector((ca * 4.1, sa * 4.1, t * 9.0 + 11.3))) * t
            row.append(bm.verts.new(droop + Vector((rr * ca, rr * sa, zz))))
        rows.append(row)
    tip = bm.verts.new((0.0007, -0.0004, length + 0.0003))
    for k in range(rings):
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((rows[k][i], rows[k][ni], rows[k + 1][ni], rows[k + 1][i]))
    for i in range(segs):
        bm.faces.new((rows[-1][i], rows[-1][(i + 1) % segs], tip))
    bm.faces.new(list(reversed(rows[0])))
    return mesh_from_bmesh("CIG_ASH_CONE_Mesh", bm, [mat], smooth=True, sharp_angle_deg=60.0)


def upgrade_cigarette(col: bpy.types.Collection) -> dict:
    """Rebuild the lit cigarette tip: paper | 2.5 mm char ring | 5 mm glowing ember | 9 mm ash cone.
    The ember stays exactly where it was so the OpenVDB smoke plume keeps rising from the glowing tip."""
    root = bpy.data.objects["PROP_CIGARETTE"]
    mat_paper = bpy.data.materials["MAT_CIG_PAPER"]
    mat_ember = bpy.data.materials["MAT_CIG_EMBER"]
    upgrade_cigarette_paper(mat_paper)
    upgrade_ember_material(mat_ember)
    for name in ("CIG_CHAR_RING", "CIG_ASH_CONE"):
        remove_object(name)
    for name in ("MAT_CIG_CHAR_RING", "MAT_CIG_ASH"):
        remove_material(name)
    mat_char = make_char_ring_material()
    mat_ash = make_ash_material("MAT_CIG_ASH", 3200.0, glow=True)
    for name, radius, depth, zc, mat in (
        ("CIG_BODY", 0.0040, 0.0425, 0.00425, mat_paper),
        ("CIG_CHAR_RING", 0.00404, 0.0025, 0.02675, mat_char),
        ("CIG_EMBER", 0.00395, 0.0050, 0.0305, mat_ember),
    ):
        ob = bpy.data.objects.get(name)
        old = ob.data if ob is not None else None
        if old is not None:
            old.name = name + "_V3_old"
        me = cylinder_mesh(name + "_Mesh", radius, depth, 24, mat)
        if ob is None:
            ob = add_object(name, me, col, parent=root)
        else:
            ob.data = me
            if old.users == 0:
                bpy.data.meshes.remove(old)
        ob.location = (0.0, 0.0, zc)
    ash = add_object("CIG_ASH_CONE", build_ash_cone_mesh(mat_ash), col, parent=root)
    ash.location = (0.0, 0.0, 0.033)
    bpy.context.view_layer.update()
    ember_w = bpy.data.objects["CIG_EMBER"].matrix_world.translation.copy()
    smoke_w = bpy.data.objects["FX_CIG_SMOKE"].matrix_world.translation.copy()
    return {"ember_smoke_dist": (ember_w - smoke_w).length, "ash_len": 0.009, "char_len": 0.0025}


# --- ashtray contents (all in the ashtray's local frame; bowl floor is a cone from z=0.008 at r=0 to z=0.009 at r=0.036)
ASH_R_MAX = 0.0345  # strictly inside the 0.036 m inner bowl wall
ASH_FLOOR_R = 0.036


def ash_under_z(r: float) -> float:
    return 0.008 + 0.001 * min(r / ASH_FLOOR_R, 1.0) + 0.0002


def ash_bed_radius(theta: float) -> float:
    return ASH_R_MAX - 0.0012 * (0.5 + 0.5 * math.sin(3.0 * theta + 1.3))


def ash_bed_top(x: float, y: float) -> float:
    r = math.hypot(x, y)
    q = min(r / ash_bed_radius(math.atan2(y, x)), 1.0)
    n = noise.noise(Vector((x * 160.0 + 7.1, y * 160.0 - 3.3, 0.0)))
    n2 = noise.noise(Vector((x * 520.0 - 1.7, y * 520.0 + 9.4, 2.0)))
    return ash_under_z(r) + 0.00035 + 0.0019 * (1.0 - q * q) ** 0.8 * (0.78 + 0.22 * n) + 0.00022 * n2 * (1.0 - q)


def build_ash_bed_mesh(mat: bpy.types.Material) -> bpy.types.Mesh:
    """Thin bed of fine grey ash + a few ash crumbs, strictly inside the ashtray's inner bowl."""
    bm = bmesh.new()
    segs, nr = 48, 12
    c_top = bm.verts.new((0.0, 0.0, ash_bed_top(0.0, 0.0)))
    rows = []
    for k in range(1, nr + 1):
        row = []
        for i in range(segs):
            th = 2.0 * math.pi * i / segs
            r = ash_bed_radius(th) * k / nr
            x, y = r * math.cos(th), r * math.sin(th)
            row.append(bm.verts.new((x, y, ash_bed_top(x, y))))
        rows.append(row)
    for i in range(segs):
        bm.faces.new((c_top, rows[0][i], rows[0][(i + 1) % segs]))
    for k in range(nr - 1):
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((rows[k][i], rows[k + 1][i], rows[k + 1][ni], rows[k][ni]))
    under = [bm.verts.new((v.co.x, v.co.y, ash_under_z(math.hypot(v.co.x, v.co.y)))) for v in rows[-1]]
    c_bot = bm.verts.new((0.0, 0.0, ash_under_z(0.0)))
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((rows[-1][i], under[i], under[ni], rows[-1][ni]))
        bm.faces.new((c_bot, under[ni], under[i]))
    rng = random.Random(7)
    for _ in range(8):
        rr = 0.0007 + 0.0009 * rng.random()
        ang, rad = rng.random() * 2.0 * math.pi, 0.004 + 0.024 * rng.random()
        x, y = rad * math.cos(ang), rad * math.sin(ang)
        mtx = (
            Matrix.Translation((x, y, ash_bed_top(x, y) + 0.35 * rr))
            @ Matrix.Rotation(rng.random() * 6.283, 4, "Z")
            @ Matrix.Diagonal((1.0, 0.72 + 0.2 * rng.random(), 0.55, 1.0))
        )
        bmesh.ops.create_icosphere(bm, subdivisions=1, radius=rr, matrix=mtx)
    return mesh_from_bmesh("PROP_ASHTRAY_ASH_BED_Mesh", bm, [mat], smooth=True, sharp_angle_deg=50.0)


def make_stub_materials() -> tuple[bpy.types.Material, bpy.types.Material]:
    m, nt, bsdf = new_material("MAT_CIG_STUB_PAPER")  # yellowed, ash-smudged paper
    tc = nt.nodes.new("ShaderNodeTexCoord")
    _, n = noise_tex(nt, tc.outputs["Object"], 700.0, detail=5.0, roughness=0.7)
    _, rin, rout = color_ramp(nt, [(0.30, (0.36, 0.30, 0.22)), (0.55, (0.62, 0.56, 0.42)), (0.80, (0.74, 0.70, 0.58))])
    nt.links.new(n, rin)
    nt.links.new(rout, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.9
    _, bout = bump_node(nt, n, 0.25, 0.0002)
    nt.links.new(bout, bsdf.inputs["Normal"])
    c, cnt, cbsdf = new_material("MAT_CIG_STUB_CHAR")  # dead black char with grey ash flecks
    tc2 = cnt.nodes.new("ShaderNodeTexCoord")
    _, n2 = noise_tex(cnt, tc2.outputs["Object"], 2600.0, detail=5.0, roughness=0.7)
    _, rin2, rout2 = color_ramp(cnt, [(0.35, (0.020, 0.017, 0.015)), (0.62, (0.075, 0.070, 0.066)), (0.82, (0.38, 0.37, 0.35))])
    cnt.links.new(n2, rin2)
    cnt.links.new(rout2, cbsdf.inputs["Base Color"])
    cbsdf.inputs["Roughness"].default_value = 0.95
    _, bout2 = bump_node(cnt, n2, 0.5, 0.0003)
    cnt.links.new(bout2, cbsdf.inputs["Normal"])
    return m, c


def build_stub_mesh(mats) -> tuple[bpy.types.Mesh, dict]:
    """Crushed half-smoked stub (30 mm): cork filter, flattened bent paper, charred end; rests on the ash bed."""
    bm = bmesh.new()
    segs, n_rings, length = 14, 21, 0.0300
    x_filter, x_char = 0.0135, 0.0265
    ds = length / (n_rings - 1)

    def smooth(x):
        x = min(max(x, 0.0), 1.0)
        return x * x * (3.0 - 2.0 * x)

    cx, cz, rows, frames = 0.0, 0.0, [], []
    for k in range(n_rings):
        s = k * ds
        for _ in range(6):  # integrate the centreline with the kink (30 deg turn around s = 15..19 mm)
            phi = math.radians(30.0) * smooth((s - 0.0150) / 0.0040)
            cx += math.cos(phi) * ds / 6.0
            cz += math.sin(phi) * ds / 6.0
        phi = math.radians(30.0) * smooth((s - 0.0150) / 0.0040)
        crush = smooth((s - x_filter) / 0.0060)
        end = smooth((s - x_char) / 0.0035)
        r = (0.0041 if s < x_filter else 0.0040) * (1.0 - 0.30 * end)
        sy, sz = 1.0 + 0.24 * crush, 1.0 - 0.50 * crush
        nrm = Vector((-math.sin(phi), 0.0, math.cos(phi)))
        row = []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            jit = 1.0 + (0.012 if s < x_filter else 0.055) * noise.noise(Vector((math.cos(a) * 1.9 + 5.0, math.sin(a) * 1.9, s * 420.0)))
            row.append(bm.verts.new(Vector((cx, 0.0, cz)) + Vector((0.0, r * sy * jit * math.cos(a), 0.0)) + nrm * (r * sz * jit * math.sin(a))))
        rows.append(row)
        frames.append(s)
    for k in range(n_rings - 1):
        s_mid = (frames[k] + frames[k + 1]) * 0.5
        mi = 0 if s_mid < x_filter else (1 if s_mid < x_char else 2)
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((rows[k][i], rows[k][ni], rows[k + 1][ni], rows[k + 1][i]))
            f.material_index = mi
    f0 = bm.faces.new(list(reversed(rows[0])))
    f0.material_index = 0
    tip = bm.verts.new(Vector((cx, 0.0, cz)) + Vector((math.cos(math.radians(30.0)), 0.0, math.sin(math.radians(30.0)))) * 0.0009)
    for i in range(segs):
        f = bm.faces.new((rows[-1][i], rows[-1][(i + 1) % segs], tip))
        f.material_index = 2
    # settle: pitch about the filter end until the kink also touches, then yaw + place on the ash bed
    filt = [v for v in bm.verts if v.co.x < x_filter]
    paper = [v for v in bm.verts if v.co.x > 0.0150]

    def gap(theta):
        c, s_ = math.cos(theta), math.sin(theta)
        return min(v.co.z * c - v.co.x * s_ for v in paper) - min(v.co.z * c - v.co.x * s_ for v in filt)

    lo, hi = 0.0, math.radians(45.0)
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if gap(mid) > 0.0:
            lo = mid
        else:
            hi = mid
    pitch = 0.5 * (lo + hi)
    bmesh.ops.rotate(bm, cent=(0.0, 0.0, 0.0), matrix=Matrix.Rotation(pitch, 3, "Y"), verts=bm.verts)
    bmesh.ops.rotate(bm, cent=(0.0, 0.0, 0.0), matrix=Matrix.Rotation(math.radians(35.0), 3, "Z"), verts=bm.verts)
    xs, ys = [v.co.x for v in bm.verts], [v.co.y for v in bm.verts]
    bmesh.ops.translate(bm, vec=Vector((-0.003 - 0.5 * (min(xs) + max(xs)), 0.002 - 0.5 * (min(ys) + max(ys)), 0.0)), verts=bm.verts)
    lift = max(ash_bed_top(v.co.x, v.co.y) + 0.00008 - v.co.z for v in bm.verts)
    bmesh.ops.translate(bm, vec=Vector((0.0, 0.0, lift)), verts=bm.verts)
    for v in bm.verts:  # drape: never clip into the ash
        v.co.z = max(v.co.z, ash_bed_top(v.co.x, v.co.y) + 0.00006)
    r_max = max(math.hypot(v.co.x, v.co.y) for v in bm.verts)
    z_max = max(v.co.z for v in bm.verts)
    info = {"pitch_deg": math.degrees(pitch), "r_max": r_max, "z_max_local": z_max, "len": length}
    return mesh_from_bmesh("PROP_CIG_STUB_Mesh", bm, list(mats), smooth=True, sharp_angle_deg=55.0), info


def add_ashtray_contents(col: bpy.types.Collection) -> dict:
    ashtray = bpy.data.objects["PROP_ASHTRAY"]
    for name in ("PROP_ASHTRAY_ASH_BED", "PROP_CIG_STUB"):
        remove_object(name)
    for name in ("MAT_ASHTRAY_ASH_BED", "MAT_CIG_STUB_PAPER", "MAT_CIG_STUB_CHAR"):
        remove_material(name)
    bed = add_object("PROP_ASHTRAY_ASH_BED", build_ash_bed_mesh(make_ash_material("MAT_ASHTRAY_ASH_BED", 4200.0, glow=False)), col)
    bed.matrix_world = ashtray.matrix_world.copy()
    stub_mat, char_mat = make_stub_materials()
    stub_mesh, info = build_stub_mesh((bpy.data.materials["MAT_CIG_FILTER"], stub_mat, char_mat))
    stub = add_object("PROP_CIG_STUB", stub_mesh, col)
    stub.matrix_world = ashtray.matrix_world.copy()
    bpy.context.view_layer.update()
    info["bed_r_max"] = max(math.hypot(v.co.x, v.co.y) for v in bed.data.vertices)
    return info


# =============================================================================== 3. tactile bench & room micro-details
def clock_face_normal() -> Vector | None:
    """World-space, area-weighted normal of the alarm clock's dial glass (= the direction the clock face looks)."""
    n = Vector((0.0, 0.0, 0.0))
    for m in hierarchy_meshes(bpy.data.objects["PROP_ALARM_CLOCK"]):
        mats = m.data.materials
        for p in m.data.polygons:
            mat = mats[p.material_index] if p.material_index < len(mats) else None
            if mat is not None and mat.name.endswith("_Glass"):
                n += (m.matrix_world.to_3x3() @ p.normal) * p.area
    return n.normalized() if n.length > 1e-12 else None


def make_clock_glass_shadow_transparent() -> None:
    """The dial glass blocks shadow rays in Cycles, leaving the cream dial black: pass shadow rays through it."""
    for m in bpy.data.materials:
        if not (m.use_nodes and m.name.endswith("_Glass") and m.node_tree.nodes.get("V4_SHADOW_PASS") is None):
            continue
        nt = m.node_tree
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if out is None or not out.inputs["Surface"].is_linked:
            continue
        src = out.inputs["Surface"].links[0].from_socket
        if src.node.type == "BSDF_PRINCIPLED":  # glTF 'glass' is an opaque black disc: make it a clear thin glass
            for inp in ("Base Color", "Alpha", "Metallic", "Roughness"):
                for l in list(src.node.inputs[inp].links):
                    nt.links.remove(l)
            src.node.inputs["Base Color"].default_value = (0.92, 0.96, 0.94, 1.0)
            src.node.inputs["Alpha"].default_value = 1.0
            src.node.inputs["Metallic"].default_value = 0.0
            src.node.inputs["Roughness"].default_value = 0.04
            src.node.inputs["Transmission Weight"].default_value = 1.0
        lp = nt.nodes.new("ShaderNodeLightPath")
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.name = "V4_SHADOW_PASS"
        nt.links.new(lp.outputs["Is Shadow Ray"], mix.inputs[0])
        nt.links.new(src, mix.inputs[1])
        nt.links.new(tr.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])


def fix_alarm_clock(scene: bpy.types.Scene) -> dict:
    """V3's blind 172 deg turn showed the clock's back: rotate by the measured dial normal so the face looks at CAM_S01."""
    clk = bpy.data.objects["PROP_ALARM_CLOCK"]
    cam = bpy.data.objects["CAM_S01"]
    scene.frame_set(60)
    bpy.context.view_layer.update()
    n = clock_face_normal()
    if n is None:
        raise RuntimeError("PROP_ALARM_CLOCK: dial glass faces not found")
    n.z = 0.0
    n.normalize()
    to_cam = cam.matrix_world.translation - clk.matrix_world.translation
    to_cam.z = 0.0
    to_cam.normalize()
    ang = math.atan2(n.cross(to_cam).z, n.dot(to_cam))
    if clk.rotation_mode != "XYZ":
        clk.rotation_mode = "XYZ"
    clk.rotation_euler.z += ang
    make_clock_glass_shadow_transparent()
    bpy.context.view_layer.update()
    return {"clock_turn_deg": math.degrees(ang)}


def paperclip_path(w_top: float, w_bot: float) -> list[Vector]:
    """Gem paperclip in its own (u along length, v across, w normal to paper) frame, clipped over a paper edge at u ~ 5 mm."""
    def line(a, b, step=0.0015):
        n = max(1, int(round((b - a).length / step)))
        return [a.lerp(b, i / float(n)) for i in range(n)]

    def arc(n, fn):
        return [fn(-0.5 * math.pi + math.pi * i / float(n)) for i in range(n)]

    def smooth(x):
        x = min(max(x, 0.0), 1.0)
        return x * x * (3.0 - 2.0 * x)

    wc, rb = 0.5 * (w_top + w_bot), 0.5 * (w_top - w_bot)
    pts = line(Vector((0.0040, -0.00375, w_top)), Vector((0.0270, -0.00375, w_top)))
    pts += arc(10, lambda a: Vector((0.0270 + 0.00375 * math.cos(a), 0.00375 * math.sin(a), w_top)))
    pts += line(Vector((0.0270, 0.00375, w_top)), Vector((0.0055, 0.00375, w_top)))
    pts += [Vector((0.0055 + rb * math.cos(a), 0.00375, wc + rb * math.sin(a))) for a in (0.5 * math.pi + math.pi * i / 8.0 for i in range(8))]
    n3 = 16
    for i in range(n3):  # inner run below the paper, drifting across to the inner loop
        t = i / float(n3)
        pts.append(Vector((0.0055 + 0.0170 * t, 0.00375 - 0.0055 * smooth(t / 0.30), w_bot)))
    pts += arc(8, lambda a: Vector((0.0225 + 0.0014 * math.cos(a), -0.00035 + 0.0014 * math.sin(a), w_bot)))
    pts += line(Vector((0.0225, 0.00105, w_bot)), Vector((0.0115, 0.00105, w_bot)))
    pts.append(Vector((0.0115, 0.00105, w_bot)))
    return pts


def make_paperclip_material() -> bpy.types.Material:
    m, nt, bsdf = new_material("MAT_PAPERCLIP_STEEL")
    bsdf.inputs["Base Color"].default_value = (0.60, 0.61, 0.63, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    _, n = noise_tex(nt, tc.outputs["Object"], 900.0, detail=3.0, roughness=0.6)
    r = map_range(nt, n, 0.30, 0.70, 0.22, 0.40)
    nt.links.new(r, bsdf.inputs["Roughness"])
    return m


def add_paperclip(col: bpy.types.Collection) -> dict:
    """Bent brushed-steel paperclip slid over the upper-left corner of DOSSIER_MAIN (outer loop on top, inner loop beneath)."""
    remove_object("PROP_PAPERCLIP")
    remove_material("MAT_PAPERCLIP_STEEL")
    dos = bpy.data.objects["DOSSIER_MAIN"]
    bpy.context.view_layer.update()
    x_min = min(v.co.x for v in dos.data.vertices)
    y_max = max(v.co.y for v in dos.data.vertices)
    y_c = y_max - 0.0055 - 0.00375  # clip body sits 5.5..13 mm below the corner tip
    zs = []
    for x in (x_min + 0.002, x_min + 0.012, x_min + 0.022, x_min + 0.032):
        for y in (y_c - 0.0023, y_c + 0.0023):
            ok, loc, _n, _i = dos.ray_cast(Vector((x, y, 0.05)), Vector((0.0, 0.0, -1.0)))
            if ok:
                zs.append(loc.z)
    if not zs:
        raise RuntimeError("DOSSIER_MAIN: paper surface not found under the paperclip")
    zc = 0.5 * (min(zs) + max(zs))
    w_top, w_bot = (max(zs) - zc) + 0.0007, (min(zs) - zc) - 0.0007
    u_edge = 0.0055 - 0.5 * (w_top - w_bot) + CLIP_WIRE_RADIUS + 0.00005
    clip = sweep_tube("PROP_PAPERCLIP", paperclip_path(w_top, w_bot), CLIP_WIRE_RADIUS, 8, col, make_paperclip_material())
    clip.matrix_world = dos.matrix_world @ Matrix.Translation((x_min - u_edge, y_c, zc))
    bpy.context.view_layer.update()
    return {"clip_gap_mm": (w_top - CLIP_WIRE_RADIUS - (max(zs) - zc)) * 1000.0}


def make_stamp_materials() -> tuple[bpy.types.Material, bpy.types.Material, bpy.types.Material]:
    wood, nt, bsdf = new_material("MAT_STAMP_WOOD")  # worn dark walnut, grain along the handle
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (70.0, 70.0, 7.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    _, g = noise_tex(nt, mp.outputs["Vector"], 1.0, detail=5.0, roughness=0.65)
    _, rin, rout = color_ramp(nt, [(0.25, (0.085, 0.044, 0.022)), (0.55, (0.20, 0.115, 0.058)), (0.85, (0.34, 0.21, 0.115))])
    nt.links.new(g, rin)
    _, w = noise_tex(nt, tc.outputs["Object"], 140.0, detail=4.0, roughness=0.6)
    wf = map_range(nt, w, 0.55, 0.80, 0.0, 0.45)
    _, fac, a, b, out = mix_color(nt)
    b.default_value = (0.44, 0.32, 0.20, 1.0)
    nt.links.new(wf, fac)
    nt.links.new(rout, a)
    nt.links.new(out, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.48
    bsdf.inputs["Coat Weight"].default_value = 0.2
    bsdf.inputs["Coat Roughness"].default_value = 0.3
    rubber, rnt, rbsdf = new_material("MAT_STAMP_RUBBER")  # red-brown rubber die stained with blue-black ink
    tc2 = rnt.nodes.new("ShaderNodeTexCoord")
    _, n2 = noise_tex(rnt, tc2.outputs["Object"], 320.0, detail=4.0, roughness=0.65)
    f2 = map_range(rnt, n2, 0.42, 0.60, 0.0, 1.0)
    _, fac2, a2, b2, out2 = mix_color(rnt)
    a2.default_value = (0.085, 0.028, 0.026, 1.0)
    b2.default_value = (0.012, 0.012, 0.020, 1.0)
    rnt.links.new(f2, fac2)
    rnt.links.new(out2, rbsdf.inputs["Base Color"])
    rbsdf.inputs["Roughness"].default_value = 0.7
    ink, _int, ibsdf = new_material("MAT_STAMP_INK")
    ibsdf.inputs["Base Color"].default_value = (0.015, 0.014, 0.018, 1.0)
    ibsdf.inputs["Roughness"].default_value = 0.6
    return wood, rubber, ink


def make_label_mesh(text: str, size: float) -> bpy.types.Mesh | None:
    """Flat text mesh (built-in Bfont, no external file) for the stamp's inked LAPD label; None if unavailable."""
    try:
        cu = bpy.data.curves.new("STAMP_LABEL_TMP", "FONT")
        cu.body = text
        cu.size = size
        cu.align_x = "CENTER"
        cu.align_y = "CENTER"
        cu.extrude = 0.00004
        cu.resolution_u = 3
        ob = bpy.data.objects.new("STAMP_LABEL_TMP", cu)
        bpy.context.scene.collection.objects.link(ob)
        bpy.context.view_layer.update()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.curves.remove(cu)
        return me
    except Exception as exc:  # font/curve unavailable in this build: skip the label, keep the stamp
        print(f"V4_NOTE: stamp label skipped ({exc})")
        return None


def build_stamp_mesh(mats) -> bpy.types.Mesh:
    """Worn wooden hand stamp: rubber die (z 0..3 mm), beveled wooden base (3..15 mm), turned knob handle (to 52.5 mm)."""
    wood, rubber, ink = mats
    bm = bmesh.new()

    def box(sx, sy, z0, z1, mat_index):
        vs = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        for v in vs:
            v.co = Vector((v.co.x * sx, v.co.y * sy, z0 + (v.co.z + 0.5) * (z1 - z0)))
        for f in {f for v in vs for f in v.link_faces}:
            f.material_index = mat_index
            f.smooth = False
        return vs

    box(0.042, 0.024, 0.0, 0.003, 0)  # rubber die
    base = box(0.044, 0.026, 0.003, 0.015, 1)  # wooden base
    res = bmesh.ops.bevel(bm, geom=list({e for v in base for e in v.link_edges}), offset=0.0009, offset_type="OFFSET", segments=2, profile=0.5, affect="EDGES", clamp_overlap=True)
    for f in res["faces"]:
        f.material_index = 1
        f.smooth = False
    profile = [(0.0068, 0.0148), (0.0060, 0.0190), (0.0050, 0.0250), (0.0054, 0.0300), (0.0080, 0.0350), (0.0106, 0.0400), (0.0112, 0.0440), (0.0102, 0.0480), (0.0070, 0.0512), (0.0, 0.0525)]
    segs = 24
    rings = [[bm.verts.new((r * math.cos(2.0 * math.pi * i / segs), r * math.sin(2.0 * math.pi * i / segs), z)) for i in range(segs)] for r, z in profile[:-1]]
    for k in range(len(rings) - 1):
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((rings[k][i], rings[k][ni], rings[k + 1][ni], rings[k + 1][i]))
            f.material_index = 1
            f.smooth = True
    top = bm.verts.new((0.0, 0.0, profile[-1][1]))
    for i in range(segs):
        f = bm.faces.new((rings[-1][i], rings[-1][(i + 1) % segs], top))
        f.material_index = 1
        f.smooth = True
    label = make_label_mesh("LAPD", 0.0042)
    if label is not None and len(label.polygons) > 0:
        n_before = len(bm.faces)
        bm.from_mesh(label)
        bm.faces.ensure_lookup_table()
        for f in bm.faces[n_before:]:
            f.material_index = 2
            f.smooth = False
        bm.verts.ensure_lookup_table()
        for v in list(bm.verts)[-len(label.vertices):]:
            v.co += Vector((0.0, -0.0090, 0.01502))
        bpy.data.meshes.remove(label)
    return mesh_from_bmesh("PROP_RUBBER_STAMP_Mesh", bm, [rubber, wood, ink], smooth=None, sharp_angle_deg=40.0)


def add_rubber_stamp(col: bpy.types.Collection, desk_z: float) -> dict:
    remove_object("PROP_RUBBER_STAMP")
    for name in ("MAT_STAMP_WOOD", "MAT_STAMP_RUBBER", "MAT_STAMP_INK"):
        remove_material(name)
    stamp = add_object("PROP_RUBBER_STAMP", build_stamp_mesh(make_stamp_materials()), col)
    stamp.location = (0.15, 0.30, desk_z)
    stamp.rotation_euler = (0.0, 0.0, math.radians(28.0))
    bpy.context.view_layer.update()
    return {"stamp_err": ground_object(stamp, desk_z)}


def box_object(name: str, size, loc, col: bpy.types.Collection, mat: bpy.types.Material, bevel: float = 0.0) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, offset_type="OFFSET", segments=2, profile=0.5, affect="EDGES", clamp_overlap=True)
    ob = add_object(name, mesh_from_bmesh(name + "_Mesh", bm, [mat], smooth=False), col)
    ob.location = loc
    return ob


def make_cord_materials() -> tuple[bpy.types.Material, bpy.types.Material, bpy.types.Material]:
    braid, nt, bsdf = new_material("MAT_CORD_BRAIDED_BLACK")  # woven sleeve: crossed sine weave in UV space
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs[0])
    _, a = math_node(nt, "MULTIPLY", sep.outputs["X"], 2600.0)
    _, b = math_node(nt, "MULTIPLY", sep.outputs["Y"], 18.85)
    _, s1 = math_node(nt, "ADD", a, b)
    _, s2 = math_node(nt, "SUBTRACT", a, b)
    _, w1 = math_node(nt, "SINE", s1)
    _, w2 = math_node(nt, "SINE", s2)
    _, h = math_node(nt, "MULTIPLY", w1, w2)
    _, bout = bump_node(nt, h, 0.45, 0.0004)
    nt.links.new(bout, bsdf.inputs["Normal"])
    bsdf.inputs["Base Color"].default_value = (0.016, 0.016, 0.018, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.58
    bsdf.inputs["Sheen Weight"].default_value = 0.15
    rubber, _rnt, rbsdf = new_material("MAT_CORD_RUBBER")
    rbsdf.inputs["Base Color"].default_value = (0.02, 0.02, 0.02, 1.0)
    rbsdf.inputs["Roughness"].default_value = 0.5
    steel = bpy.data.materials.get("MAT_STEAM_PIPE_IRON")
    if steel is None:
        steel, _snt, sbsdf = new_material("MAT_CORD_CLAMP_STEEL")
        sbsdf.inputs["Base Color"].default_value = (0.10, 0.105, 0.10, 1.0)
        sbsdf.inputs["Metallic"].default_value = 0.8
        sbsdf.inputs["Roughness"].default_value = 0.5
    return braid, rubber, steel


def add_power_cord(col_hero: bpy.types.Collection, col_room: bpy.types.Collection, desk_z: float) -> dict:
    """Coiled braided mains cord: strain relief on the VK back panel -> coil on the desk -> off the back edge ->
    floor -> baseboard -> clamped up the north wall into a junction box on the horizontal conduit."""
    for name in ("VK_POWER_CORD", "VK_POWER_STRAIN_RELIEF", "WALL_CORD_JBOX", *(f"WALL_CORD_CLAMP_{i}" for i in range(5))):
        remove_object(name)
    for name in ("MAT_CORD_BRAIDED_BLACK", "MAT_CORD_RUBBER", "MAT_CORD_CLAMP_STEEL"):
        remove_material(name)
    braid, rubber, steel = make_cord_materials()
    vk = bpy.data.objects["VK_ROOT"]
    bpy.context.view_layer.update()
    mw = vk.matrix_world
    exit_w = mw @ Vector((0.150, 0.135, 0.035))  # back panel, right of the coax connector
    out = (mw.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    zc = desk_z + CORD_RADIUS + 0.0003
    coil_c, coil_r, th0, turns = Vector((0.185, 0.670, 0.0)), 0.030, math.radians(143.0), 1.9
    n_coil = 60
    coil = []
    for i in range(n_coil + 1):
        t = i / float(n_coil)
        th = th0 - turns * 2.0 * math.pi * t
        r = coil_r - 0.002 * t
        coil.append(Vector((coil_c.x + r * math.cos(th), coil_c.y + r * math.sin(th), zc + 0.0074 * turns * t)))
    part_a = catmull_rom(
        [
            exit_w - out * 0.006,
            exit_w + out * 0.016,
            exit_w + out * 0.034 + Vector((0.0, 0.0, -0.010)),
            Vector((0.040, 0.585, desk_z + 0.012)),
            Vector((0.052, 0.603, zc + 0.002)),
            Vector((0.090, 0.640, zc)),
            Vector((0.130, 0.668, zc)),
            coil[0],
        ],
        0.006,
    )
    part_c = catmull_rom(
        [
            coil[-1],
            Vector((0.160, 0.720, zc + 0.010)),
            Vector((0.172, 0.790, zc + 0.003)),
            Vector((0.196, 0.850, zc)),
            Vector((0.212, 0.884, zc)),
            Vector((0.2175, 0.8955, desk_z + 0.0030)),
            Vector((0.2195, 0.9005, desk_z - 0.0010)),
            Vector((0.2205, 0.9030, desk_z - 0.0120)),
            Vector((0.2215, 0.9050, 0.700)),
            Vector((0.2230, 0.9060, 0.300)),
            Vector((0.2250, 0.9080, 0.060)),
            Vector((0.2290, 0.9180, 0.0120)),
            Vector((0.2360, 0.9400, 0.0038)),
            Vector((0.2400, 1.0000, 0.0038)),
            Vector((0.2400, 1.6000, 0.0038)),
            Vector((0.2400, 2.0200, 0.0038)),
            Vector((0.2250, 2.0660, 0.0038)),
            Vector((0.1900, 2.0715, 0.0038)),
            Vector((0.0000, 2.0715, 0.0038)),
            Vector((-1.2500, 2.0715, 0.0038)),
            Vector((-1.3300, 2.0715, 0.0038)),
            Vector((-1.3570, 2.0715, 0.0100)),
            Vector((-1.3600, 2.0715, 0.0600)),
            Vector((-1.3600, 2.0715, 0.1200)),
            Vector((-1.3600, 2.0760, 0.1420)),
            Vector((-1.3600, 2.0880, 0.1560)),
            Vector((-1.3600, 2.0955, 0.1850)),
            Vector((-1.3600, 2.0960, 0.3000)),
            Vector((-1.3600, 2.0960, 1.5000)),
            Vector((-1.3600, 2.0960, 2.5800)),
            Vector((-1.3600, 2.0960, 2.6450)),
        ],
        0.008,
    )
    for pt in part_c:  # spline overshoot guard: the cord always rests on the floor, never through it
        pt.z = max(pt.z, CORD_RADIUS + 0.0003)
    path = part_a + coil[1:] + part_c[1:]
    cord = sweep_tube("VK_POWER_CORD", path, CORD_RADIUS, 12, col_hero, braid)
    relief = add_object(
        "VK_POWER_STRAIN_RELIEF",
        lathe_mesh("VK_POWER_STRAIN_RELIEF_Mesh", [(0.0, 0.0245), (0.0046, 0.0240), (0.0052, 0.0200), (0.0074, 0.0060), (0.0078, -0.0020)], 20, rubber, sharp_angle_deg=50.0),
        col_hero,
    )
    relief.matrix_world = Matrix.Translation(exit_w) @ out.to_track_quat("Z", "Y").to_matrix().to_4x4()
    box_object("WALL_CORD_JBOX", (0.080, 0.040, 0.100), (-1.36, 2.080, 2.680), col_room, steel, bevel=0.003)
    for i, z in enumerate((0.45, 0.95, 1.45, 1.95, 2.45)):
        box_object(f"WALL_CORD_CLAMP_{i}", (0.022, 0.008, 0.007), (-1.36, 2.096, z), col_room, steel, bevel=0.001)
    bpy.context.view_layer.update()
    length = sum((path[i + 1] - path[i]).length for i in range(len(path) - 1))
    return {"cord_len_m": length, "cord_verts": len(cord.data.vertices)}


def add_sill_condensation() -> None:
    """Dark damp seepage sheen on the sill top beside the glass channel: mottled wet film (low roughness)."""
    mat = bpy.data.materials["MAT_WINDOW_SILL_CONCRETE"]
    nt = mat.node_tree
    if nt.nodes.get("V4_SILL_WET"):
        return
    bsdf = principled(nt)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    g = map_range(nt, sep.outputs["Y"], 2.045, 2.197, 0.0, 1.0, smooth=True)  # world Y: front lip of the sill -> window frame face
    _, n = noise_tex(nt, geo.outputs["Position"], 11.0, detail=6.0, roughness=0.62)
    mot = map_range(nt, n, 0.40, 0.60, 0.0, 1.0, smooth=True)
    sepn = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sepn.inputs[0])
    _, top = math_node(nt, "GREATER_THAN", sepn.outputs["Z"], 0.6)
    _, w1 = math_node(nt, "MULTIPLY", g, mot)
    wet = math_node(nt, "MULTIPLY", w1, top, clamp=True)[1]
    wet.node.name = "V4_SILL_WET"
    _, dark = math_node(nt, "MULTIPLY", wet, 0.88)
    _, fac, a, b, out = mix_color(nt)
    b.default_value = (0.035, 0.037, 0.036, 1.0)
    nt.links.new(dark, fac)
    nt.links.new(bsdf.inputs["Base Color"].links[0].from_socket, a)
    nt.links.new(out, bsdf.inputs["Base Color"])
    _, ff, fa, fb, fout = mix_float(nt)
    fb.default_value = 0.07
    nt.links.new(wet, ff)
    nt.links.new(bsdf.inputs["Roughness"].links[0].from_socket, fa)
    nt.links.new(fout, bsdf.inputs["Roughness"])


# =============================================================================== 4. S01 hanging lamp framing
def lower_hanging_lamp(col: bpy.types.Collection, desk_z: float) -> dict:
    """Lower the swinging lamp 8 cm (stem extended to the ceiling) so its enamel rim + glowing bulb edge sit in S01's
    upper frame; the key spot stays strictly below the rim and its power is re-balanced for the shorter throw."""
    pivot = bpy.data.objects["FURN_LAMP_SWING_PIVOT"]
    key = bpy.data.objects["LIGHT_TUNGSTEN_KEY"]
    glow = bpy.data.objects["LIGHT_TUNGSTEN_BULB_GLOW"]
    remove_object("FURN_LAMP_STEM_EXT")
    remove_material("MAT_LAMP_STEM")
    bpy.context.view_layer.update()
    already = bool(pivot.get("v4_lamp_drop"))
    h0 = key.matrix_world.translation.z - desk_z + (LAMP_DROP if already else 0.0)  # original throw before the drop
    if not already:
        pivot.location.z -= LAMP_DROP
    m, _nt, bsdf = new_material("MAT_LAMP_STEM")
    bsdf.inputs["Base Color"].default_value = (0.035, 0.035, 0.035, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.85
    bsdf.inputs["Roughness"].default_value = 0.5
    stem = add_object("FURN_LAMP_STEM_EXT", cylinder_mesh("FURN_LAMP_STEM_EXT_Mesh", 0.034, 0.125, 20, m), col, parent=pivot)
    stem.location = (0.0, 0.0, 0.0275)  # pivot-local z -0.035 .. +0.090: laps the lamp canopy and the ceiling
    if not already:  # re-balance the shorter throw (inverse square) so the desk exposure stays in the V3 sweet spot
        k = ((h0 - LAMP_DROP) / h0) ** 2
        key.data.energy *= k
        glow.data.energy *= k * 0.05
        pivot["v4_lamp_drop"] = True
    for light in (key, glow):  # Cycles shows light emitters to the camera: they would read as clipped white shapes
        light.visible_camera = False
    for mname, strength in (("hanging_industrial_lamp", 1.5), ("lightbulb_01_base", 1.0)):  # warm glow, not clipped white
        m = bpy.data.materials.get(mname)
        if m is not None and m.use_nodes:
            principled(m.node_tree).inputs["Emission Strength"].default_value = strength
    bulb_mat = bpy.data.materials.get("lightbulb_01_base")
    if bulb_mat is not None and bulb_mat.use_nodes:
        principled(bulb_mat.node_tree).inputs["Emission Color"].default_value = (1.0, 0.58, 0.26, 1.0)
    bpy.context.view_layer.update()
    return {"key_energy": key.data.energy, "bulb_energy": glow.data.energy, "key_h0": h0}


# =============================================================================== 5. verification
def verify(scene: bpy.types.Scene, desk_z: float, info: dict) -> None:
    def check(name: str, ok: bool, detail: str) -> None:
        print(f"V4_CHECK {'PASS' if ok else 'FAIL'} | {name} | {detail}", flush=True)
        if not ok:
            raise AssertionError(f"{name}: {detail}")

    bpy.context.view_layer.update()
    check("desk_z", 0.75 < desk_z < 0.82, f"{desk_z:.6f}")
    for nm in ("ORIGAMI_SHEEP", "ORIGAMI_UNICORN"):
        ob = bpy.data.objects[nm]
        lo, hi = mesh_world_z_range(ob)
        flat = not any(p.use_smooth for p in ob.data.polygons)
        check(nm, abs(lo - desk_z) <= 0.0005 and flat, f"bottom_z={lo:.6f} err_mm={(lo - desk_z) * 1000:+.4f} verts={len(ob.data.vertices)} faces={len(ob.data.polygons)} height_mm={(hi - lo) * 1000:.1f} flat_shaded={flat}")
    for nm in ("CIG_BODY", "CIG_CHAR_RING", "CIG_EMBER", "CIG_ASH_CONE"):
        ob = bpy.data.objects.get(nm)
        ok = ob is not None and ob.parent is not None and ob.parent.name == "PROP_CIGARETTE"
        check(nm, ok, f"parent={ob.parent.name if ob is not None and ob.parent else None} verts={len(ob.data.vertices) if ob else 0}")
    ash = bpy.data.objects["CIG_ASH_CONE"]
    zs = [v.co.z for v in ash.data.vertices]
    ash_len = max(zs) - min(zs)
    check("CIG_ASH_CONE length", 0.0080 <= ash_len <= 0.0105, f"{ash_len * 1000:.2f} mm")
    ring = bpy.data.objects["CIG_CHAR_RING"]
    ring_len = max(v.co.z for v in ring.data.vertices) - min(v.co.z for v in ring.data.vertices)
    check("CIG_CHAR_RING length", abs(ring_len - 0.0025) < 1e-5, f"{ring_len * 1000:.2f} mm")
    check("ember aligned with FX_CIG_SMOKE", info["ember_smoke_dist"] < 0.004, f"dist={info['ember_smoke_dist'] * 1000:.2f} mm")
    check("ash bed inside bowl", info["bed_r_max"] < 0.0355, f"r_max={info['bed_r_max'] * 1000:.2f} mm < 36 mm bowl wall")
    check("stub inside bowl", info["r_max"] < 0.0355 and info["z_max_local"] < 0.027, f"r_max={info['r_max'] * 1000:.2f} mm z_max={info['z_max_local'] * 1000:.2f} mm pitch={info['pitch_deg']:.1f} deg")
    clip = bpy.data.objects.get("PROP_PAPERCLIP")
    lo, hi = mesh_world_z_range(clip) if clip else (1e9, -1e9)
    check("PROP_PAPERCLIP", clip is not None and desk_z - 1e-5 <= lo <= desk_z + 0.008, f"bottom_z={lo:.6f} above_desk_mm={(lo - desk_z) * 1000:.2f} verts={len(clip.data.vertices) if clip else 0}")
    stamp = bpy.data.objects.get("PROP_RUBBER_STAMP")
    lo, hi = mesh_world_z_range(stamp) if stamp else (1e9, -1e9)
    check("PROP_RUBBER_STAMP", stamp is not None and abs(lo - desk_z) <= 0.0005, f"bottom_z={lo:.6f} err_mm={(lo - desk_z) * 1000:+.4f} height_mm={(hi - lo) * 1000:.1f}")
    cord = bpy.data.objects.get("VK_POWER_CORD")
    lo, hi = mesh_world_z_range(cord) if cord else (1e9, -1e9)
    check("VK_POWER_CORD", cord is not None and lo >= -1e-4 and hi > 2.5, f"z={lo:.4f}..{hi:.4f} length={info['cord_len_m']:.2f} m verts={len(cord.data.vertices) if cord else 0}")

    scene.frame_set(60)
    bpy.context.view_layer.update()
    cam1 = bpy.data.objects["CAM_S01"]
    clk = bpy.data.objects["PROP_ALARM_CLOCK"]
    n = clock_face_normal()
    to_cam = (cam1.matrix_world.translation - clk.matrix_world.translation).normalized()
    dot = n.dot(to_cam) if n is not None else -1.0
    check("PROP_ALARM_CLOCK faces CAM_S01", dot > 0.5, f"dot={dot:.4f} turn={info['clock_turn_deg']:+.1f} deg")
    key = bpy.data.objects["LIGHT_TUNGSTEN_KEY"]
    lamp_min = min(mesh_world_z_range(m)[0] for m in hierarchy_meshes(bpy.data.objects["FURN_HANGING_LAMP"]))
    key_z = key.matrix_world.translation.z
    check("LIGHT_TUNGSTEN_KEY below lamp rim", key_z < lamp_min - 0.01, f"key_z={key_z:.4f} lamp_min_z={lamp_min:.4f}")
    lamp_axis = bpy.data.objects["FURN_HANGING_LAMP"].matrix_world.translation
    c = world_to_camera_view(scene, cam1, Vector((lamp_axis.x, lamp_axis.y, lamp_min)))
    y_px = (1.0 - c.y) * scene.render.resolution_y
    x_px = c.x * scene.render.resolution_x
    c_clk = world_to_camera_view(scene, cam1, clk.matrix_world.translation)
    check("S01 lamp in upper frame", 10.0 < y_px < 170.0 and 700.0 < x_px < 1300.0, f"lamp_bottom_px=({x_px:.0f},{y_px:.0f})")
    check("S01 clock in frame", (1.0 - c_clk.y) * scene.render.resolution_y < 790.0, f"clock_centre_y_px={(1.0 - c_clk.y) * scene.render.resolution_y:.0f}")
    check(
        "timeline/compositor",
        scene.frame_start == 1 and scene.frame_end == 576 and len(scene.timeline_markers) == 4 and scene.render.compositor_device == "CPU",
        f"frames={scene.frame_start}..{scene.frame_end} markers={len(scene.timeline_markers)} compositor_device={scene.render.compositor_device} view={scene.view_settings.view_transform} exposure={scene.view_settings.exposure:.2f}",
    )
    bad = [o.name for o in bpy.data.objects if any(math.isnan(x) or math.isinf(x) for row in o.matrix_world for x in row)]
    check("zero NaN transforms", not bad, f"objects={len(bpy.data.objects)} materials={len(bpy.data.materials)} bad={bad}")


def apply_v4(in_blend: str, out_blend: str) -> None:
    bpy.ops.wm.open_mainfile(filepath=in_blend)
    scene = bpy.context.scene
    orig_frame = scene.frame_current
    scene.frame_set(1)
    desk_z = desk_top_z()
    col_room = bpy.data.collections.get("01_ROOM_ARCH") or scene.collection
    col_furn = bpy.data.collections.get("03_FURNITURE_SCAN") or scene.collection
    col_hero = bpy.data.collections.get("04_VOIGHT_KAMPFF_HERO") or scene.collection
    col_props = bpy.data.collections.get("05_TRIBUTES_AND_PROPS") or scene.collection
    info: dict = {}
    info.update(upgrade_origami(desk_z))
    info.update(upgrade_cigarette(col_props))
    info.update(add_ashtray_contents(col_props))
    info.update(fix_alarm_clock(scene))
    info.update(add_paperclip(col_props))
    info.update(add_rubber_stamp(col_props, desk_z))
    info.update(add_power_cord(col_hero, col_room, desk_z))
    add_sill_condensation()
    info.update(lower_hanging_lamp(col_furn, desk_z))
    verify(scene, desk_z, info)
    scene.frame_set(orig_frame)
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    size = os.path.getsize(out_blend)
    assert size > 10_000_000, f"saved file too small: {size} bytes"
    print(f"PATCH_V4_OK: saved {out_blend} ({size / (1024.0 * 1024.0):.1f} MB)", flush=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1 :]
    apply_v4(argv[0], argv[1])
