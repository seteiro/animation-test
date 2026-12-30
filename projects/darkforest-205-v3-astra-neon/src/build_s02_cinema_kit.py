#!/usr/bin/env python3
"""Build all 12 high-detail organic-futurist Nanite GLBs for S02 Cinema (Blender 4.3.2).

Run:
  /Applications/Blender.app/Contents/MacOS/Blender -b -P s02_cinema/src/build_s02_cinema_kit.py
  /Applications/Blender.app/Contents/MacOS/Blender -b -P s02_cinema/src/build_s02_cinema_kit.py -- --only hero_skyway_deck_v2.glb
  /Applications/Blender.app/Contents/MacOS/Blender -b -P s02_cinema/src/build_s02_cinema_kit.py -- --verify-only

Outputs:
  s02_cinema/assets/glb/<name>.glb       (12 Z-up metric GLBs matching s02_cinema_contract.py)
  s02_cinema/assets/kit_manifest.json    (SHA-256, verts, tris, bounds, UV/normal/slot audit)
  s02_cinema/assets/kit_showcase.png     (12-panel visual QA showcase board)
"""
from __future__ import annotations

import hashlib
import json
import math
import struct
import sys
from math import cos, pi, sin, sqrt, tau
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "s02_cinema"))
import s02_cinema_contract as contract

GLB_DIR = contract.CINEMA_DIR / "assets" / "glb"
POLYHAVEN_DIR = contract.CINEMA_DIR / "assets" / "polyhaven"
TEX2D_DIR = contract.CINEMA_DIR / "assets" / "textures_2d"
MANIFEST_PATH = contract.CINEMA_DIR / "assets" / "kit_manifest.json"
SHOWCASE_PATH = contract.CINEMA_DIR / "assets" / "kit_showcase.png"

X_AXIS = Vector((1.0, 0.0, 0.0))
Y_AXIS = Vector((0.0, 1.0, 0.0))
Z_AXIS = Vector((0.0, 0.0, 1.0))


# ---------------------------------------------------------------------------
# Material Factory (exact MAT_SLOTS names, lightweight PBR for UE Interchange)
# ---------------------------------------------------------------------------
def make_material(name: str, attach_textures: bool = False) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")

    presets = {
        "MI_BrushedTitanium_Light": ((0.64, 0.69, 0.75), 0.86, 0.24, 1.0, None),
        "MI_BrushedTitanium_Dark": ((0.11, 0.14, 0.18), 0.82, 0.34, 1.0, None),
        "MI_ChromeHandrail": ((0.84, 0.88, 0.92), 0.97, 0.11, 1.0, None),
        "MI_WetDeckPaving": ((0.22, 0.25, 0.29), 0.38, 0.26, 1.0, None),
        "MI_ArchGlass_Clear": ((0.24, 0.42, 0.50), 0.10, 0.07, 0.32, None),
        "MI_CurtainWall_Tower": ((0.12, 0.20, 0.28), 0.35, 0.12, 1.0, None),
        "MI_Concrete_Weathered": ((0.44, 0.45, 0.44), 0.05, 0.68, 1.0, None),
        "MI_WarmInterior_Emissive": ((1.00, 0.78, 0.46), 0.00, 0.20, 1.0, (1.00, 0.74, 0.40, 4.5)),
        "MI_Signage_Metal": ((0.18, 0.22, 0.26), 0.72, 0.28, 1.0, None),
        "MI_Bark_Tree": ((0.18, 0.13, 0.09), 0.00, 0.82, 1.0, None),
        "MI_Foliage_Leaf": ((0.08, 0.19, 0.07), 0.00, 0.46, 1.0, None),
    }
    col, met, rough, alpha, emis = presets.get(name, ((0.5, 0.5, 0.5), 0.5, 0.4, 1.0, None))
    bsdf.inputs["Base Color"].default_value = (*col, 1.0)
    bsdf.inputs["Metallic"].default_value = met
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Alpha"].default_value = alpha
    if alpha < 0.99:
        mat.surface_render_method = "BLENDED"
    if emis:
        bsdf.inputs["Emission Color"].default_value = (emis[0], emis[1], emis[2], 1.0)
        bsdf.inputs["Emission Strength"].default_value = emis[3]
    mat.diffuse_color = (*col, alpha)

    if attach_textures:
        def _link_img(path: Path, input_name: str, colorspace: str = "sRGB"):
            if not path.exists():
                return
            img = bpy.data.images.load(str(path), check_existing=True)
            img.colorspace_settings.name = colorspace
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            nt.links.new(tex.outputs["Color"], bsdf.inputs[input_name])

        if name == "MI_CurtainWall_Tower":
            _link_img(TEX2D_DIR / "curtain_wall_diff.png", "Base Color", "sRGB")
            _link_img(TEX2D_DIR / "curtain_wall_emissive.png", "Emission Color", "sRGB")
            bsdf.inputs["Emission Strength"].default_value = 1.6
        elif name == "MI_WetDeckPaving":
            _link_img(TEX2D_DIR / "deck_panel_diff.png", "Base Color", "sRGB")
        elif name == "MI_Signage_Metal":
            _link_img(TEX2D_DIR / "signage_07_14.png", "Base Color", "sRGB")
        elif name == "MI_Bark_Tree":
            bark_p = POLYHAVEN_DIR / "textures" / "bark_brown_02" / "bark_brown_02_diff_4k.jpg"
            _link_img(bark_p, "Base Color", "sRGB")
    return mat


# ---------------------------------------------------------------------------
# Organic Architectural Mesh Builder (multi-material + per-face UV modes)
# ---------------------------------------------------------------------------
class OrganicBuilder:
    """Fast manifold geometry accumulator with smooth spline lofts, sweeps, bevels, and exact UV0."""

    def __init__(self, slot_names: list[str]):
        self.slot_names = list(slot_names)
        self.slot_map = {n: i for i, n in enumerate(slot_names)}
        self.verts: list[tuple[float, float, float]] = []
        self.faces: list[tuple[int, ...]] = []
        self.mat_ids: list[int] = []
        self.uv_modes: list[str] = []
        self.face_uvs: dict[int, list[tuple[float, float]]] = {}

    def _mid(self, slot: str) -> int:
        if slot not in self.slot_map:
            raise KeyError(f"Slot {slot!r} not in asset slots {self.slot_names}")
        return self.slot_map[slot]

    def add_quad(self, pts: list[Vector], slot: str, uv_mode: str = "metric", explicit_uvs=None):
        base = len(self.verts)
        for p in pts:
            self.verts.append((float(p.x), float(p.y), float(p.z)))
        f_idx = len(self.faces)
        self.faces.append(tuple(range(base, base + len(pts))))
        self.mat_ids.append(self._mid(slot))
        self.uv_modes.append(uv_mode)
        if explicit_uvs is not None:
            self.face_uvs[f_idx] = list(explicit_uvs)

    def loft(
        self,
        rings: list[list[Vector]],
        slot: str,
        cyclic_v: bool = False,
        cyclic_u: bool = True,
        caps: bool = True,
        uv_mode: str = "metric",
        uv_u_scale: float = 1.0,
        uv_v_scale: float = 1.0,
    ):
        """Loft a sequence of K rings (each N points) into clean quads with optional caps."""
        k = len(rings)
        n = len(rings[0])
        assert k >= 2 and n >= 3
        start = len(self.verts)
        for ring in rings:
            assert len(ring) == n
            for p in ring:
                self.verts.append((float(p.x), float(p.y), float(p.z)))

        mid = self._mid(slot)
        v_steps = k if cyclic_v else k - 1
        u_steps = n if cyclic_u else n - 1
        for i in range(v_steps):
            a = start + i * n
            b = start + ((i + 1) % k) * n
            v0 = (i / max(1, v_steps)) * uv_v_scale
            v1 = ((i + 1) / max(1, v_steps)) * uv_v_scale
            for j in range(u_steps):
                h = (j + 1) % n
                f_idx = len(self.faces)
                self.faces.append((a + j, a + h, b + h, b + j))
                self.mat_ids.append(mid)
                self.uv_modes.append(uv_mode)
                if uv_mode == "param":
                    u0 = (j / max(1, u_steps)) * uv_u_scale
                    u1 = ((j + 1) / max(1, u_steps)) * uv_u_scale
                    self.face_uvs[f_idx] = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]

        if caps and not cyclic_v and cyclic_u:
            # Bottom cap (reversed winding)
            f0 = len(self.faces)
            self.faces.append(tuple(reversed(range(start, start + n))))
            self.mat_ids.append(mid)
            self.uv_modes.append("metric")
            # Top cap
            f1 = len(self.faces)
            self.faces.append(tuple(range(start + (k - 1) * n, start + k * n)))
            self.mat_ids.append(mid)
            self.uv_modes.append("metric")

    def box(
        self,
        center: Vector | tuple,
        size: tuple[float, float, float],
        slot: str,
        rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
        uv_mode: str = "metric",
    ):
        c = Vector(center)
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        R = Euler(rot_euler, "XYZ").to_matrix()
        bot = [
            c + R @ Vector((-hx, -hy, -hz)),
            c + R @ Vector((hx, -hy, -hz)),
            c + R @ Vector((hx, hy, -hz)),
            c + R @ Vector((-hx, hy, -hz)),
        ]
        top = [
            c + R @ Vector((-hx, -hy, hz)),
            c + R @ Vector((hx, -hy, hz)),
            c + R @ Vector((hx, hy, hz)),
            c + R @ Vector((-hx, hy, hz)),
        ]
        self.loft([bot, top], slot, cyclic_v=False, cyclic_u=True, caps=True, uv_mode=uv_mode)

    def sweep_tube(
        self,
        points: list[Vector],
        radii: list[float] | float,
        slot: str,
        n_sides: int = 12,
        aspect: float = 1.0,
        caps: bool = True,
        uv_mode: str = "metric",
    ):
        """Parallel-transport (Bishop frame) curved tube sweep with zero twist."""
        m = len(points)
        assert m >= 2
        if isinstance(radii, (int, float)):
            r_list = [float(radii)] * m
        else:
            r_list = [float(x) for x in radii]

        # Tangents
        tangs = []
        for i in range(m):
            if i == 0:
                t = points[1] - points[0]
            elif i == m - 1:
                t = points[-1] - points[-2]
            else:
                t = points[i + 1] - points[i - 1]
            if t.length < 1e-8:
                t = Z_AXIS.copy()
            else:
                t.normalize()
            tangs.append(t)

        # Initial normal perpendicular to tangs[0]
        ref = Z_AXIS if abs(tangs[0].dot(Z_AXIS)) < 0.9 else X_AXIS
        norm = (ref - tangs[0] * ref.dot(tangs[0])).normalized()
        rings = []
        for i in range(m):
            t = tangs[i]
            if i > 0:
                # Rotate previous normal into plane perpendicular to new tangent
                rot_axis = tangs[i - 1].cross(t)
                sin_a = rot_axis.length
                cos_a = max(-1.0, min(1.0, tangs[i - 1].dot(t)))
                if sin_a > 1e-6:
                    rot_axis.normalize()
                    ang = math.atan2(sin_a, cos_a)
                    norm = (Matrix.Rotation(ang, 3, rot_axis) @ norm).normalized()
                norm = (norm - t * norm.dot(t)).normalized()
            binorm = t.cross(norm).normalized()
            rx = r_list[i]
            ry = r_list[i] * aspect
            ring = [
                points[i] + norm * (cos(k * tau / n_sides) * rx) + binorm * (sin(k * tau / n_sides) * ry)
                for k in range(n_sides)
            ]
            rings.append(ring)

        self.loft(rings, slot, cyclic_v=False, cyclic_u=True, caps=caps, uv_mode=uv_mode)

    def sweep_profile(
        self,
        profile_yz: list[tuple[float, float]],
        path_pts: list[Vector],
        slot: str,
        scale_yz: list[tuple[float, float]] | None = None,
        caps: bool = True,
        uv_mode: str = "metric",
    ):
        """Sweep a 2D (local_y, local_z) closed architectural profile along a 3D path (+X tangent)."""
        m = len(path_pts)
        rings = []
        for i, p in enumerate(path_pts):
            if i == 0:
                t = (path_pts[1] - path_pts[0]).normalized()
            elif i == m - 1:
                t = (path_pts[-1] - path_pts[-2]).normalized()
            else:
                t = (path_pts[i + 1] - path_pts[i - 1]).normalized()
            up = Z_AXIS.copy()
            side = up.cross(t)
            if side.length < 1e-6:
                side = Y_AXIS.copy()
            else:
                side.normalize()
            up = t.cross(side).normalized()
            sy, sz = scale_yz[i] if scale_yz is not None else (1.0, 1.0)
            rings.append([p + side * (py * sy) + up * (pz * sz) for py, pz in profile_yz])
        self.loft(rings, slot, cyclic_v=False, cyclic_u=True, caps=caps, uv_mode=uv_mode)

    def revolve_organic(
        self,
        profile_rz: list[tuple[float, float]],
        slot: str,
        n_seg: int = 64,
        lobe_amp: float = 0.0,
        lobe_freq: int = 0,
        twist_rad: float = 0.0,
        caps: bool = True,
        uv_mode: str = "metric",
        uv_u_scale: float = 1.0,
        uv_v_scale: float = 1.0,
    ):
        """Revolve (r, z) profile with optional organic floral lobes & helical twist."""
        rings = []
        k = len(profile_rz)
        for i, (r, z) in enumerate(profile_rz):
            frac = i / max(1, k - 1)
            tw = twist_rad * frac
            ring = []
            for j in range(n_seg):
                a = j * tau / n_seg
                mod = 1.0 + lobe_amp * cos(lobe_freq * (a + tw)) if lobe_freq > 0 else 1.0
                rr = max(0.015, r * mod)
                ring.append(Vector((rr * cos(a), rr * sin(a), z)))
            rings.append(ring)
        self.loft(
            rings,
            slot,
            cyclic_v=False,
            cyclic_u=True,
            caps=caps,
            uv_mode=uv_mode,
            uv_u_scale=uv_u_scale,
            uv_v_scale=uv_v_scale,
        )

    def add_foliage_cluster(
        self,
        center: Vector,
        radius_xy: float,
        height: float,
        slot: str,
        n_leaves: int = 120,
        seed: int = 42,
    ):
        """Add organic angled botanical leaf-card cluster (never a smooth green sphere!)."""
        rng = np.random.default_rng(seed)
        mid = self._mid(slot)
        for _ in range(n_leaves):
            # Distribute inside upper dome/ellipsoid crown
            u = rng.uniform(0.0, tau)
            v = rng.uniform(-0.15, 0.95)
            r_frac = rng.uniform(0.35, 1.0) ** 0.55
            rad = radius_xy * r_frac * sqrt(max(0.08, 1.0 - max(0.0, v) ** 1.6))
            pos = center + Vector((rad * cos(u), rad * sin(u), v * height))
            # Leaf blade dimensions (~0.35m - 0.75m architectural canopy cluster card)
            lw = float(rng.uniform(0.28, 0.62))
            ll = float(rng.uniform(0.45, 0.95))
            # Outward + randomized natural botanical pitch/roll
            rot = Euler(
                (
                    float(rng.uniform(-0.85, 0.85)),
                    float(rng.uniform(-0.85, 0.85)),
                    float(u + rng.uniform(-0.9, 0.9)),
                ),
                "XYZ",
            ).to_matrix()
            # Gently arched 4-point diamond/rhombus botanical frond
            p0 = pos + rot @ Vector((0.0, 0.0, 0.0))
            p1 = pos + rot @ Vector((ll * 0.45, lw * 0.5, 0.06 * ll))
            p2 = pos + rot @ Vector((ll, 0.0, -0.05 * ll))
            p3 = pos + rot @ Vector((ll * 0.45, -lw * 0.5, 0.06 * ll))
            self.add_quad([p0, p1, p2, p3], slot, uv_mode="param", explicit_uvs=[(0.5, 0.0), (1.0, 0.45), (0.5, 1.0), (0.0, 0.45)])

    def finish(
        self,
        name: str,
        bevel_width: float = 0.015,
        bevel_segments: int = 2,
        bevel_angle: float = 0.52,
        attach_textures: bool = False,
    ) -> bpy.types.Object:
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.verts, [], self.faces)
        for s in self.slot_names:
            mesh.materials.append(make_material(s, attach_textures=attach_textures))
        mesh.polygons.foreach_set("material_index", np.asarray(self.mat_ids, dtype="i"))

        # Preserve per-face UV mode and explicit UVs across bmesh bevel via integer face layer!
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        uv_layer = bm.loops.layers.uv.new("UVMap")
        mode_layer = bm.faces.layers.int.new("uv_mode")
        mode_ids = {"metric": 0, "curtain_cyl": 1, "curtain_planar": 2, "param": 3, "signage": 4}

        for idx, f in enumerate(bm.faces):
            m_str = self.uv_modes[idx]
            f[mode_layer] = mode_ids.get(m_str, 0)
            if idx in self.face_uvs:
                uvs = self.face_uvs[idx]
                for loop, uv in zip(f.loops, uvs):
                    loop[uv_layer].uv = uv

        # Recalculate outward normals on closed solids (skip open leaf cards where recalc may flip)
        closed_faces = [f for f in bm.faces if f[mode_layer] != 3 or all(len(e.link_faces) == 2 for e in f.edges)]
        if closed_faces:
            bmesh.ops.recalc_face_normals(bm, faces=closed_faces)

        if bevel_width > 0.0:
            sharp_edges = [
                e
                for e in bm.edges
                if e.is_manifold
                and len(e.link_faces) == 2
                and all(lf[mode_layer] != 4 for lf in e.link_faces)  # keep signage plaque face crisp
                and e.calc_face_angle(0.0) > bevel_angle
            ]
            if sharp_edges:
                bmesh.ops.bevel(
                    bm,
                    geom=sharp_edges,
                    offset=bevel_width,
                    segments=bevel_segments,
                    profile=0.5,
                    affect="EDGES",
                    clamp_overlap=True,
                )

        bm.normal_update()

        # Assign clean UVs for metric / curtain_cyl / curtain_planar faces (including newly created bevel strips!)
        for f in bm.faces:
            m_id = f[mode_layer]
            if m_id in (3, 4):
                # Keep explicit param/signage UVs if non-degenerate; fallback if bevel created zero-area UV
                coords = [l[uv_layer].uv for l in f.loops]
                us = [c.x for c in coords]
                vs = [c.y for c in coords]
                if (max(us) - min(us)) > 1e-5 or (max(vs) - min(vs)) > 1e-5:
                    continue
            n = f.normal
            if m_id == 1:
                # Cylindrical architectural curtain-wall UV (48m circumference repeat, 64m height = 16 floors x 4m)
                # Handle wrap-around seam cleanly per face
                angles = [math.atan2(l.vert.co.y, l.vert.co.x) for l in f.loops]
                a_min, a_max = min(angles), max(angles)
                wrap = (a_max - a_min) > pi
                for l, a in zip(f.loops, angles):
                    if wrap and a < 0.0:
                        a += tau
                    r = max(1.0, math.hypot(l.vert.co.x, l.vert.co.y))
                    u = (a * r) / 48.0
                    v = l.vert.co.z / 64.0
                    l[uv_layer].uv = (u, v)
            elif m_id == 2:
                # Planar architectural curtain-wall elevation UV (48m horiz, 64m vert)
                an = (abs(n.x), abs(n.y), abs(n.z))
                for l in f.loops:
                    co = l.vert.co
                    if an[0] >= an[1]:
                        u = co.y / 48.0
                    else:
                        u = co.x / 48.0
                    v = co.z / 64.0
                    l[uv_layer].uv = (u, v)
            else:
                # Signed metric triplanar box UV (1 tile per 4 meters = 0.25)
                an = (abs(n.x), abs(n.y), abs(n.z))
                if an[0] >= an[1] and an[0] >= an[2]:
                    sgn = 1.0 if n.x >= 0 else -1.0
                    for l in f.loops:
                        co = l.vert.co
                        l[uv_layer].uv = (co.y * sgn * 0.25, co.z * 0.25)
                elif an[1] >= an[0] and an[1] >= an[2]:
                    sgn = -1.0 if n.y >= 0 else 1.0
                    for l in f.loops:
                        co = l.vert.co
                        l[uv_layer].uv = (co.x * sgn * 0.25, co.z * 0.25)
                else:
                    sgn = 1.0 if n.z >= 0 else -1.0
                    for l in f.loops:
                        co = l.vert.co
                        l[uv_layer].uv = (co.x * 0.25, co.y * sgn * 0.25)

        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            e.smooth = e.is_manifold and e.calc_face_angle(0.0) < 0.85

        bm.to_mesh(mesh)
        bm.free()
        mesh.update()

        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        if bevel_width > 0.0:
            mod = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
            mod.keep_sharp = True
        return obj


# ---------------------------------------------------------------------------
# 1. hero_skyway_deck_v2.glb (40m x 7m foreground cantilevered skyway)
# ---------------------------------------------------------------------------
def build_hero_skyway_deck_v2(b: OrganicBuilder):
    L = 40.0
    n_seg = 20
    seg_len = L / n_seg  # 2.0m modular architectural bays

    # A. Modular beveled deck paving plates (Y in [-2.36, 2.36], Z top = 0.0) with real 18mm expansion seams
    for i in range(n_seg):
        x0 = i * seg_len + 0.010
        x1 = (i + 1) * seg_len - 0.010
        xc = 0.5 * (x0 + x1)
        dx = x1 - x0
        # Center main deck slab + twin side slabs
        b.box((xc, 0.0, -0.09), (dx, 3.84, 0.18), "MI_WetDeckPaving")
        # Recessed structural sub-plate below seam so zero light leaks through gaps
        b.box((xc, 0.0, -0.22), (seg_len, 5.20, 0.12), "MI_BrushedTitanium_Dark")

    # B. Recessed slotted drainage channels + physical transverse grate bars along Y = +-2.16
    for s in (-1.0, 1.0):
        yc = s * 2.16
        # Recessed trough walls
        b.box((L * 0.5, yc, -0.065), (L, 0.36, 0.05), "MI_BrushedTitanium_Dark")
        b.box((L * 0.5, s * 1.95, -0.025), (L, 0.05, 0.05), "MI_BrushedTitanium_Light")
        b.box((L * 0.5, s * 2.37, -0.025), (L, 0.05, 0.05), "MI_BrushedTitanium_Light")
        # Transverse drainage grate ribs every 0.25m (160 ribs per side!)
        for k in range(int(L / 0.25)):
            xg = (k + 0.5) * 0.25
            b.box((xg, yc, -0.014), (0.045, 0.32, 0.024), "MI_BrushedTitanium_Dark")

    # C. Stepped titanium parapet walls (3-tier chamfered cladding matching S02_ref right skyway!)
    for s in (-1.0, 1.0):
        # Outer 3-step sculpted titanium cladding segmented every 2.0m with crisp beveled expansion joints!
        parapet_prof = [
            (s * 2.46, -0.18),
            (s * 3.48, -0.42),
            (s * 3.50, 0.12),
            (s * 3.24, 0.38),
            (s * 2.86, 0.44),
            (s * 2.66, 0.50),
            (s * 2.48, 0.46),
            (s * 2.46, 0.06),
        ]
        if s < 0:
            parapet_prof = list(reversed(parapet_prof))
        for i in range(n_seg):
            x0 = i * seg_len + 0.014
            x1 = (i + 1) * seg_len - 0.014
            b.sweep_profile(parapet_prof, [Vector((x0, 0.0, 0.0)), Vector((x1, 0.0, 0.0))], "MI_BrushedTitanium_Light")

        # Continuous dark anodized inner curb trim + coping shoe channel holding glass panels
        b.box((L * 0.5, s * 2.58, 0.50), (L, 0.18, 0.10), "MI_BrushedTitanium_Dark")
        b.box((L * 0.5, s * 2.44, 0.08), (L, 0.08, 0.16), "MI_BrushedTitanium_Dark")

        # Recessed linear floor light strip tucked cleanly along inner walkway curb
        b.box((L * 0.5, s * 2.41, 0.035), (L - 0.1, 0.045, 0.035), "MI_WarmInterior_Emissive")
        # Subtle outer under-shoulder warm cove strip
        b.box((L * 0.5, s * 3.42, -0.45), (L - 0.2, 0.06, 0.045), "MI_WarmInterior_Emissive")

        # Tempered physical glass balustrade panels (28mm thick, 1.94m wide, Z = 0.52..1.30)
        for i in range(n_seg):
            xc = (i + 0.5) * seg_len
            b.box((xc, s * 2.58, 0.91), (seg_len - 0.06, 0.028, 0.78), "MI_ArchGlass_Clear")

        # Twin polished tubular stainless handrails (Z=1.35 top 54mm, Z=1.06 mid 34mm)
        b.sweep_tube([Vector((0.0, s * 2.58, 1.35)), Vector((L, s * 2.58, 1.35))], 0.029, "MI_ChromeHandrail", n_sides=16)
        b.sweep_tube([Vector((0.0, s * 2.50, 1.06)), Vector((L, s * 2.50, 1.06))], 0.018, "MI_ChromeHandrail", n_sides=12)

        # Machined stainless glass clamp stanchions + dual bolt-boss glass spider clamps every 2.0m
        for i in range(n_seg + 1):
            xp = i * seg_len
            if i == 0:
                xp = 0.06
            elif i == n_seg:
                xp = L - 0.06
            # Vertical machined stanchion post
            b.box((xp, s * 2.58, 0.93), (0.045, 0.065, 0.86), "MI_ChromeHandrail")
            # Top saddle bracket connecting to upper handrail
            b.box((xp, s * 2.58, 1.31), (0.06, 0.08, 0.05), "MI_ChromeHandrail")
            # Two precision glass clamp plates with protruding machined bolt cylinders
            for zc in (0.72, 1.14):
                b.box((xp, s * 2.58, zc), (0.095, 0.075, 0.075), "MI_ChromeHandrail")
                b.sweep_tube(
                    [Vector((xp - 0.025, s * 2.53, zc)), Vector((xp - 0.025, s * 2.63, zc))],
                    0.011,
                    "MI_BrushedTitanium_Dark",
                    n_sides=8,
                )
                b.sweep_tube(
                    [Vector((xp + 0.025, s * 2.53, zc)), Vector((xp + 0.025, s * 2.63, zc))],
                    0.011,
                    "MI_BrushedTitanium_Dark",
                    n_sides=8,
                )

    # D. Sculpted Calatrava aerodynamic under-deck structural spine + 20 ribs + bolted splice plates
    keel_prof = [
        (-3.46, -0.40),
        (-2.85, -1.15),
        (-1.45, -2.05),
        (0.00, -2.45),
        (1.45, -2.05),
        (2.85, -1.15),
        (3.46, -0.40),
        (2.50, -0.26),
        (-2.50, -0.26),
    ]
    b.sweep_profile(keel_prof, [Vector((0.0, 0.0, 0.0)), Vector((L, 0.0, 0.0))], "MI_BrushedTitanium_Light")

    # Longitudinal dark torsion ribs + transverse stiffening bulkheads every 2.0m
    for y_str in (-1.95, 0.0, 1.95):
        z_str = -2.42 if y_str == 0.0 else -1.68
        b.box((L * 0.5, y_str, z_str), (L, 0.24, 0.34), "MI_BrushedTitanium_Dark")
    for i in range(n_seg + 1):
        xr = i * seg_len
        rib_prof = [
            (-3.42, -0.42),
            (-2.60, -1.42),
            (0.0, -2.62),
            (2.60, -1.42),
            (3.42, -0.42),
            (2.80, -0.35),
            (-2.80, -0.35),
        ]
        x0 = max(0.0, xr - 0.09)
        x1 = min(L, xr + 0.09)
        b.sweep_profile(rib_prof, [Vector((x0, 0.0, 0.0)), Vector((x1, 0.0, 0.0))], "MI_BrushedTitanium_Dark")

    # Heavy bolted splice plates every 10m along outer lower flange
    for xs in (0.4, 10.0, 20.0, 30.0, 39.6):
        for s in (-1.0, 1.0):
            b.box((xs, s * 3.49, -0.14), (0.68, 0.05, 0.42), "MI_BrushedTitanium_Dark")
            for dx in (-0.22, 0.0, 0.22):
                for dz in (-0.12, 0.12):
                    b.sweep_tube(
                        [Vector((xs + dx, s * 3.48, -0.14 + dz)), Vector((xs + dx, s * 3.535, -0.14 + dz))],
                        0.018,
                        "MI_ChromeHandrail",
                        n_sides=8,
                    )

    # E. Engraved brushed-metal signage plaques ("07树 · 14枝 · 观测廊桥") mounted inside rail facing walkway!
    for x_sign, side_s in ((5.0, -1.0), (21.0, 1.0)):
        pw, ph = 1.60, 0.80
        # Sleek brushed-dark architectural housing mounted just inside the glass balustrade (unobstructed!)
        yc = side_s * 2.43
        zc = 0.88
        b.box((x_sign, yc + side_s * 0.04, zc), (pw + 0.08, 0.07, ph + 0.08), "MI_BrushedTitanium_Dark")
        # Twin machined stainless standoffs anchoring cleanly to inner parapet curb
        for dx in (-0.56, 0.56):
            b.box((x_sign + dx, yc + side_s * 0.04, 0.40), (0.06, 0.06, 0.36), "MI_ChromeHandrail")
        # Exact front signage quad facing inward toward walkway center (-side_s along Y)
        yf = yc - side_s * 0.005
        x0, x1 = x_sign - pw * 0.5, x_sign + pw * 0.5
        z0, z1 = zc - ph * 0.5, zc + ph * 0.5
        if side_s < 0:
            pts = [Vector((x0, yf, z0)), Vector((x1, yf, z0)), Vector((x1, yf, z1)), Vector((x0, yf, z1))]
            uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        else:
            pts = [Vector((x1, yf, z0)), Vector((x0, yf, z0)), Vector((x0, yf, z1)), Vector((x1, yf, z1))]
            uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        b.add_quad(pts, "MI_Signage_Metal", uv_mode="signage", explicit_uvs=uvs)


# ---------------------------------------------------------------------------
# 2. hero_skyway_tip_v2.glb (24m aerodynamic tapered observation tip)
# ---------------------------------------------------------------------------
def build_hero_skyway_tip_v2(b: OrganicBuilder):
    L = 24.0
    n_u = 18

    def half_width(t: float) -> float:
        # Smooth aerodynamic taper from 3.5m at X=0 to rounded nose at X=24
        if t < 0.72:
            return 3.50 - 0.95 * (t / 0.72) ** 1.4
        u = (t - 0.72) / 0.28
        return 2.55 * sqrt(max(0.015, 1.0 - u ** 2.2))

    def keel_depth(t: float) -> float:
        return -2.45 * ((1.0 - t) ** 1.35) - 0.28

    # Sculpted curved aerodynamic titanium hull & deck lofted along X in [0..24]
    hull_rings = []
    deck_rings = []
    for i in range(n_u + 1):
        t = i / n_u
        x = t * L
        w = half_width(t)
        d = keel_depth(t)
        dw = max(0.35, w - 0.95)
        hull_rings.append([
            Vector((x, -w, 0.04)),
            Vector((x, -w * 0.85, d * 0.48)),
            Vector((x, -w * 0.42, d * 0.88)),
            Vector((x, 0.0, d)),
            Vector((x, w * 0.42, d * 0.88)),
            Vector((x, w * 0.85, d * 0.48)),
            Vector((x, w, 0.04)),
            Vector((x, dw, 0.0)),
            Vector((x, -dw, 0.0)),
        ])
        deck_rings.append([
            Vector((x, -dw, -0.14)),
            Vector((x, dw, -0.14)),
            Vector((x, dw, 0.0)),
            Vector((x, -dw, 0.0)),
        ])
    b.loft(hull_rings, "MI_BrushedTitanium_Light", caps=True)
    b.loft(deck_rings, "MI_WetDeckPaving", caps=True)

    # Perimeter curve tracing left side -> rounded prow -> right side
    perim_pts = []
    for i in range(n_u):
        t = i / n_u
        perim_pts.append(Vector((t * L, -max(0.45, half_width(t) - 0.78), 0.0)))
    # Rounded nose arc around X = 23.6
    for k in range(11):
        ang = -pi * 0.5 + k * pi / 10.0
        perim_pts.append(Vector((L - 1.15 + 1.05 * cos(ang), 0.72 * sin(ang), 0.0)))
    for i in range(n_u - 1, -1, -1):
        t = i / n_u
        perim_pts.append(Vector((t * L, max(0.45, half_width(t) - 0.78), 0.0)))

    # Stepped curved parapet curb, physical curved glass balustrade, twin chrome handrails, & perimeter LED cove
    curb_prof = [(-0.28, -0.10), (0.34, -0.12), (0.36, 0.36), (0.14, 0.48), (-0.18, 0.46), (-0.28, 0.08)]
    b.sweep_profile(curb_prof, perim_pts, "MI_BrushedTitanium_Light", caps=True)

    glass_prof = [(-0.015, 0.48), (0.015, 0.48), (0.015, 1.28), (-0.015, 1.28)]
    b.sweep_profile(glass_prof, perim_pts, "MI_ArchGlass_Clear", caps=True)

    top_rail = [p + Vector((0.0, 0.0, 1.34)) for p in perim_pts]
    mid_rail = [p + Vector((0.0, 0.0, 1.04)) for p in perim_pts]
    b.sweep_tube(top_rail, 0.029, "MI_ChromeHandrail", n_sides=14)
    b.sweep_tube(mid_rail, 0.018, "MI_ChromeHandrail", n_sides=10)

    # Warm perimeter floor light ribbon + glowing prow navigation strip
    light_pts = [p + Vector((0.0, 0.0, 0.04)) for p in perim_pts]
    b.sweep_tube(light_pts, 0.032, "MI_WarmInterior_Emissive", n_sides=8)
    b.box((L - 0.35, 0.0, -0.22), (0.65, 0.90, 0.14), "MI_WarmInterior_Emissive")

    # Machined chrome clamp stanchions every ~2.2m around curved perimeter
    for idx in range(0, len(perim_pts), 2):
        p = perim_pts[idx]
        b.box((p.x, p.y, 0.90), (0.055, 0.055, 0.88), "MI_ChromeHandrail")


# ---------------------------------------------------------------------------
# 3. hero_glass_megatower_left.glb (R=24m, H=280m curved glass skyscraper)
# ---------------------------------------------------------------------------
def build_hero_glass_megatower_left(b: OrganicBuilder):
    R = 23.6
    z_min, z_max = -140.0, 140.0
    n_seg = 144

    # Sky-lobby setback Z intervals (4 recessed observation/mechanical sky-lobbies)
    lobbies = [(-92.0, -84.0), (-32.0, -24.0), (24.0, 32.0), (84.0, 92.0)]

    # Build curved curtain-wall glass facade segments with architectural cylindrical UV!
    z_breaks = [z_min]
    for a, c in lobbies:
        z_breaks.extend([a, c])
    z_breaks.append(z_max)

    for i in range(0, len(z_breaks) - 1):
        za, zb = z_breaks[i], z_breaks[i + 1]
        is_lobby = (i % 2 == 1)
        rad = R - 1.85 if is_lobby else R
        # Subtle organic vertical taper/entasis on the colossal cylinder
        prof = [(rad * (1.0 - 0.018 * abs(z) / 140.0), z) for z in np.linspace(za, zb, 5 if not is_lobby else 2)]
        b.revolve_organic(prof, "MI_CurtainWall_Tower", n_seg=n_seg, caps=True, uv_mode="curtain_cyl")

        if is_lobby:
            # Glowing warm sky-lobby ceiling soffit band + dark structural mega-columns
            b.revolve_organic(
                [(rad + 0.15, zb - 0.7), (R + 0.35, zb - 0.7), (R + 0.35, zb - 0.15), (rad + 0.15, zb - 0.15)],
                "MI_WarmInterior_Emissive",
                n_seg=n_seg,
                caps=False,
            )
            for k in range(24):
                ang = k * tau / 24.0
                px, py = (R - 0.55) * cos(ang), (R - 0.55) * sin(ang)
                b.box((px, py, 0.5 * (za + zb)), (0.75, 0.75, zb - za), "MI_BrushedTitanium_Dark", rot_euler=(0.0, 0.0, ang))

    # Physical horizontal floor slab spandrel rings every 4.5m across full 280m height!
    z_floors = np.arange(z_min + 2.25, z_max, 4.5)
    for idx, zf in enumerate(z_floors):
        if any(a + 0.5 < zf < c - 0.5 for a, c in lobbies):
            continue
        ent = 1.0 - 0.018 * abs(zf) / 140.0
        r_in = R * ent - 0.05
        is_major = (idx % 4 == 0)
        r_out = R * ent + (0.16 if is_major else 0.075)
        thick = 0.17 if is_major else 0.078
        slot = "MI_BrushedTitanium_Light" if is_major else "MI_BrushedTitanium_Dark"
        # Clean closed ring collar
        rings = []
        for rr, zz in [(r_in, zf - thick * 0.5), (r_out, zf - thick * 0.42), (r_out, zf + thick * 0.42), (r_in, zf + thick * 0.5)]:
            rings.append([Vector((rr * cos(k * tau / n_seg), rr * sin(k * tau / n_seg), zz)) for k in range(n_seg)])
        b.loft(rings, slot, cyclic_v=True, cyclic_u=True, caps=False)

    # 96 fine vertical exterior architectural aluminum fins / structural mullions
    for k in range(96):
        ang = k * tau / 96.0
        is_primary = (k % 3 == 0)
        depth = 0.30 if is_primary else 0.14
        width = 0.11 if is_primary else 0.068
        slot = "MI_BrushedTitanium_Light" if is_primary else "MI_BrushedTitanium_Dark"
        r_mid = R + depth * 0.35
        b.box((r_mid * cos(ang), r_mid * sin(ang), 0.0), (depth, width, 279.0), slot, rot_euler=(0.0, 0.0, ang))


# ---------------------------------------------------------------------------
# 4. hero_garden_cantilever_left.glb (75m sweeping Calatrava sky-promenade)
# ---------------------------------------------------------------------------
def build_hero_garden_cantilever_left(b: OrganicBuilder):
    L = 75.0
    n_u = 28

    def half_w(t: float) -> float:
        if t < 0.88:
            return 5.5 - 2.4 * (t / 0.88) ** 1.1
        u = (t - 0.88) / 0.12
        return 3.1 * sqrt(max(0.02, 1.0 - u ** 2.0))

    def under_z(t: float) -> float:
        # Sweeping Calatrava arch keel rising smoothly from -15.5m at trunk root to -0.55m at tip
        return -15.2 * ((1.0 - t) ** 2.35) - 0.55

    # A. Sculpted sweeping curved titanium under-shell + longitudinal fluted ribs
    shell_rings = []
    pave_rings = []
    for i in range(n_u + 1):
        t = i / n_u
        x = t * L
        w = half_w(t)
        zd = under_z(t)
        pw = max(0.8, w - 0.65)
        shell_rings.append([
            Vector((x, -w, 0.08)),
            Vector((x, -w * 0.94, zd * 0.28)),
            Vector((x, -w * 0.68, zd * 0.68)),
            Vector((x, -w * 0.30, zd * 0.94)),
            Vector((x, 0.0, zd)),
            Vector((x, w * 0.30, zd * 0.94)),
            Vector((x, w * 0.68, zd * 0.68)),
            Vector((x, w * 0.94, zd * 0.28)),
            Vector((x, w, 0.08)),
            Vector((x, pw, -0.04)),
            Vector((x, -pw, -0.04)),
        ])
        pave_rings.append([
            Vector((x, -pw, -0.18)),
            Vector((x, pw, -0.18)),
            Vector((x, pw, 0.0)),
            Vector((x, -pw, 0.0)),
        ])
    b.loft(shell_rings, "MI_BrushedTitanium_Light", caps=True)
    b.loft(pave_rings, "MI_WetDeckPaving", caps=True)

    # Sweeping Calatrava underside structural spine ribs (3 bold arched fins curving down toward trunk)
    for y_frac, rad in ((-0.52, 0.28), (0.0, 0.42), (0.52, 0.28)):
        pts = [Vector((i / n_u * L, half_w(i / n_u) * y_frac, under_z(i / n_u) * (1.0 - 0.22 * abs(y_frac)) - 0.12)) for i in range(n_u + 1)]
        rads = [rad * (1.15 - 0.65 * (i / n_u)) for i in range(n_u + 1)]
        b.sweep_tube(pts, rads, "MI_BrushedTitanium_Light", n_sides=10, aspect=1.45)

    # B. Curved weathered architectural concrete planter curbs & terraced garden beds (X = 6..62)
    for s in (-1.0, 1.0):
        curb_pts = []
        for i in range(3, n_u - 4):
            t = i / n_u
            x = t * L
            y_in = s * max(1.15, half_w(t) - 2.45)
            curb_pts.append(Vector((x, y_in, 0.0)))
        # Sculpted terraced concrete planter wall + soil terrace bed
        planter_prof = [
            (-0.18, 0.0),
            (1.45, 0.0),
            (1.50, 0.56),
            (1.30, 0.58),
            (1.22, 0.42),
            (0.14, 0.42),
            (0.08, 0.58),
            (-0.14, 0.54),
        ]
        if s < 0:
            planter_prof = [(-py, pz) for py, pz in reversed(planter_prof)]
        b.sweep_profile(planter_prof, curb_pts, "MI_Concrete_Weathered", caps=True)
        # Recessed warm under-curb garden lighting ribbon
        led_pts = [p + Vector((0.0, -s * 0.14, 0.06)) for p in curb_pts]
        b.sweep_tube(led_pts, 0.035, "MI_WarmInterior_Emissive", n_sides=8)

    # C. Continuous glass railing + polished chrome handrail wrapping full 75m perimeter & rounded prow
    perim = []
    for i in range(n_u - 2):
        t = i / n_u
        perim.append(Vector((t * L, -(half_w(t) - 0.32), 0.0)))
    # Rounded prow around X = 73.2
    for k in range(11):
        ang = -pi * 0.5 + k * pi / 10.0
        perim.append(Vector((L - 2.6 + 2.35 * cos(ang), 2.15 * sin(ang), 0.0)))
    for i in range(n_u - 3, -1, -1):
        t = i / n_u
        perim.append(Vector((t * L, (half_w(t) - 0.32), 0.0)))

    b.sweep_profile([(-0.02, 0.10), (0.02, 0.10), (0.02, 1.15), (-0.02, 1.15)], perim, "MI_ArchGlass_Clear", caps=True)
    b.sweep_tube([p + Vector((0.0, 0.0, 1.22)) for p in perim], 0.038, "MI_ChromeHandrail", n_sides=12)
    for idx in range(0, len(perim), 2):
        p = perim[idx]
        b.box((p.x, p.y, 0.65), (0.06, 0.06, 1.12), "MI_ChromeHandrail")

    # D. Architectural illuminated walkway bollards every 6.5m
    for xb in np.arange(5.0, 68.0, 6.5):
        t = xb / L
        for s in (-1.0, 1.0):
            yb = s * max(1.05, half_w(t) - 2.68)
            b.sweep_tube([Vector((xb, yb, 0.0)), Vector((xb, yb, 0.82))], 0.075, "MI_BrushedTitanium_Light", n_sides=10)
            b.sweep_tube([Vector((xb, yb, 0.72)), Vector((xb, yb, 0.86))], 0.082, "MI_WarmInterior_Emissive", n_sides=10)


# ---------------------------------------------------------------------------
# 5. hero_fluted_trunk_a.glb (R=10m, H=120m deeply fluted architectural trunk)
# ---------------------------------------------------------------------------
def build_hero_fluted_trunk_a(b: OrganicBuilder):
    H = 120.0
    n_seg = 96

    # A. Deep 24-flute dark-anodized structural core with subtle architectural base & crown flare
    def flare(z: float) -> float:
        f_bot = 1.0 + 0.14 * max(0.0, 1.0 - z / 18.0) ** 2.0
        f_top = 1.0 + 0.10 * max(0.0, (z - 102.0) / 18.0) ** 2.0
        return f_bot * f_top

    z_stations = np.linspace(0.0, H, 17)
    core_prof = [(8.45 * flare(z), z) for z in z_stations]
    b.revolve_organic(core_prof, "MI_BrushedTitanium_Dark", n_seg=n_seg, lobe_amp=0.045, lobe_freq=24, caps=True)

    # B. 20 bold sculpted vertical chrome-titanium structural flute ribs (leaving 4 elevator bays at 0,90,180,270 deg)
    for k in range(24):
        if k % 6 == 0:
            # Panoramic recessed glass elevator shaft ribbon at 90-deg intervals!
            ang = k * tau / 24.0
            span_a = tau / 48.0
            elev_rings = []
            for z in np.linspace(0.0, H, 13):
                r_e = 9.05 * flare(z)
                ring = []
                for a in np.linspace(ang - span_a, ang + span_a, 5):
                    ring.append(Vector((r_e * cos(a), r_e * sin(a), z)))
                for a in np.linspace(ang + span_a, ang - span_a, 5):
                    ring.append(Vector(((r_e - 0.55) * cos(a), (r_e - 0.55) * sin(a), z)))
                elev_rings.append(ring)
            b.loft(elev_rings, "MI_CurtainWall_Tower", caps=True, uv_mode="curtain_cyl")
            # Twin warm vertical service accent strips flanking elevator glass
            for sa in (-1.0, 1.0):
                a_led = ang + sa * (span_a * 1.15)
                pts = [Vector((9.25 * flare(z) * cos(a_led), 9.25 * flare(z) * sin(a_led), z)) for z in np.linspace(1.0, H - 1.0, 13)]
                b.sweep_tube(pts, 0.12, "MI_WarmInterior_Emissive", n_sides=8)
            continue

        ang = k * tau / 24.0
        # Proud sculpted vertical titanium flute fin curving outward with trunk flare
        pts = [Vector((9.55 * flare(z) * cos(ang), 9.55 * flare(z) * sin(ang), z)) for z in z_stations]
        rads = [(0.56 if k % 2 == 1 else 0.42) * flare(z) for z in z_stations]
        b.sweep_tube(pts, rads, "MI_BrushedTitanium_Light", n_sides=10, aspect=0.65)

    # C. 6 sculptural horizontal inspection ring collars every 20m
    for zr in (16.0, 36.0, 56.0, 76.0, 96.0, 114.0):
        fl = flare(zr)
        r0, r1 = 8.9 * fl, 10.25 * fl
        rings = []
        for rr, zz in [(r0, zr - 1.1), (r1, zr - 0.72), (r1, zr + 0.72), (r0, zr + 1.1)]:
            rings.append([Vector((rr * cos(i * tau / 48), rr * sin(i * tau / 48), zz)) for i in range(48)])
        b.loft(rings, "MI_BrushedTitanium_Light", cyclic_v=True, cyclic_u=True, caps=False)


# ---------------------------------------------------------------------------
# 6. hero_fluted_trunk_b.glb (R=6.5m, H=120m clustered diagrid mega-trunk)
# ---------------------------------------------------------------------------
def build_hero_fluted_trunk_b(b: OrganicBuilder):
    H = 120.0
    # Recessed dark inner core
    b.revolve_organic([(4.65, 0.0), (4.55, 60.0), (4.65, H)], "MI_BrushedTitanium_Dark", n_seg=48, caps=True)

    # 12 clustered slender vertical titanium columns around R = 5.9m
    n_col = 12
    for k in range(n_col):
        ang = k * tau / n_col
        r_c = 5.95
        pts = [Vector((r_c * cos(ang), r_c * sin(ang), z)) for z in np.linspace(0.0, H, 9)]
        b.sweep_tube(pts, 0.52, "MI_BrushedTitanium_Light", n_sides=12)

    # Diagonal cross-bracing diagrid struts spiraling cleanly between bays every 15m
    z_step = 15.0
    n_bays = int(H / z_step)
    for b_idx in range(n_bays):
        z0 = b_idx * z_step
        z1 = z0 + z_step
        for k in range(n_col):
            a0 = k * tau / n_col
            a1 = ((k + 1) % n_col) * tau / n_col
            p00 = Vector((5.85 * cos(a0), 5.85 * sin(a0), z0))
            p11 = Vector((5.85 * cos(a1), 5.85 * sin(a1), z1))
            p01 = Vector((5.85 * cos(a1), 5.85 * sin(a1), z0))
            p10 = Vector((5.85 * cos(a0), 5.85 * sin(a0), z1))
            b.sweep_tube([p00, p11], 0.19, "MI_BrushedTitanium_Dark", n_sides=8)
            b.sweep_tube([p01, p10], 0.19, "MI_BrushedTitanium_Dark", n_sides=8)

        # Horizontal tie-ring collar at each bay boundary
        if b_idx > 0:
            rings = []
            for rr, zz in [(5.0, z0 - 0.55), (6.48, z0 - 0.42), (6.48, z0 + 0.42), (5.0, z0 + 0.55)]:
                rings.append([Vector((rr * cos(i * tau / 36), rr * sin(i * tau / 36), zz)) for i in range(36)])
            b.loft(rings, "MI_BrushedTitanium_Light", cyclic_v=True, cyclic_u=True, caps=False)

    # 4 recessed warm vertical service light slits tucked inside the core
    for k in range(4):
        ang = (k + 0.5) * tau / 4.0
        pts = [Vector((4.88 * cos(ang), 4.88 * sin(ang), z)) for z in np.linspace(2.0, H - 2.0, 9)]
        b.sweep_tube(pts, 0.11, "MI_WarmInterior_Emissive", n_sides=8)


# ---------------------------------------------------------------------------
# 7. hero_flared_branch_junction.glb (Organic Calatrava/Zaha flared branch collar)
# ---------------------------------------------------------------------------
def build_hero_flared_branch_junction(b: OrganicBuilder):
    # A continuous shoulder turns into an airfoil with a curved leading edge.
    bright = "MI_BrushedTitanium_Light"
    neck = [(10.0 + .42 * math.exp(-(z / 4.8)**2), z) for z in range(-12, 9)]
    b.revolve_organic(neck, bright, n_seg=144, lobe_amp=.009, lobe_freq=18)
    for az, length, lift in [(0, 58, 1.1), (127, 43, .5), (-118, 36, 2.0)]:
        a = math.radians(az)
        ray = Vector((cos(a), sin(a), 0))
        across = Vector((-sin(a), cos(a), 0))
        sections = []
        for i in range(61):
            t = i / 60
            root = (1-t)**10
            r = 8.65 + (length-8.65)*t
            z = lift*(1-(1-t)**4) - 5.5*root
            w = (3.65-1.95*t) * (1-.88*t**24)
            h = (.81-.32*t + 10.6*root) * (1-.84*t**24)
            c = ray*r + Z_AXIS*z
            sections.append([c + across*(w*cos(j*tau/32)) + Z_AXIS*(h*sin(j*tau/32)) for j in range(32)])
        b.loft(sections, bright, caps=True)
        for j, radius, mat in [(0,.083,"MI_ChromeHandrail"),(16,.083,"MI_ChromeHandrail"),
                               (19,.13,"MI_BrushedTitanium_Dark"),(29,.13,"MI_BrushedTitanium_Dark"),
                               (14,.034,"MI_WarmInterior_Emissive"),(2,.034,"MI_WarmInterior_Emissive"),
                               (22,.18,bright),(26,.18,bright)]:
            b.sweep_tube([sec[j] for sec in sections], [radius*(1-.72*(i/60)) for i in range(61)], mat, n_sides=8)


def hollow_lens(profile):
    # Return along the interior of the shell. Join both surfaces at the neck,
    # leaving an air-filled atrium behind laminated glazing instead of solid glass.
    mid = (profile[0][1]+profile[-1][1])/2
    return profile + [(r*.996,mid+(z-mid)*.996) for r,z in reversed(profile)]


def add_glazing_bars(b, profile, amp, petals):
    # Thin cap strips follow each meridian and each circumferential joint.
    def point(i, a):
        r, z = profile[i]
        r = r * (1 + amp*cos(petals*a)) + .028
        return Vector((r*cos(a), r*sin(a), z))
    for k in range(40):
        b.sweep_tube([point(i, k*tau/40) for i in range(2,len(profile)-2)], .032, "MI_BrushedTitanium_Light", n_sides=5)
    for i in range(5,len(profile)-3,5):
        b.sweep_tube([point(i,j*tau/120) for j in range(121)], .038, "MI_BrushedTitanium_Light", n_sides=5)


def build_hero_biodome_calyx_a(b: OrganicBuilder):
    # Origin at top structural neck Z = 0; calyx crown rises to Z = +6.5, tapers to sculpted stem at Z = -21.5 (28m total!)
    z_top, z_bot = 6.5, -21.5

    def calyx_r(t: float) -> float:
        # t=0 at bottom stem (-21.5), t=1 at top crown (+6.5)
        # Organic lotus-bud silhouette matching S02_ref midground glass hero pod!
        return 16.4 * (sin(pi * (t ** 0.78)) ** 0.85) + 0.85

    n_v = 64
    prof_rz = [(calyx_r(i / n_v), z_bot + (z_top - z_bot) * (i / n_v)) for i in range(n_v + 1)]

    # A. Outer faceted/organic multi-lobed transparent glass calyx dome
    b.revolve_organic(
        hollow_lens(prof_rz),
        "MI_ArchGlass_Clear",
        n_seg=160,
        lobe_amp=0.022,
        lobe_freq=8,
        caps=True,
        uv_mode="param",
        uv_u_scale=6.0,
        uv_v_scale=4.0,
    )

    add_glazing_bars(b, prof_rz, .022, 8)
    # B. 16 sweeping intertwined geodesic Zaha-Hadid/Calatrava titanium exoskeleton ribs (CW + CCW spiral lattice!)
    for sign in (-1.0, 1.0):
        for k in range(8):
            a0 = k * tau / 8.0
            pts = []
            rads = []
            for i in range(n_v + 1):
                t = i / n_v
                z = z_bot + (z_top - z_bot) * t
                a = a0 + sign * 1.18 * t
                rr = (calyx_r(t) + 0.10) * (1.0 + 0.022 * cos(8 * a))
                pts.append(Vector((rr * cos(a), rr * sin(a), z)))
                rads.append(0.09 + 0.048 * sin(pi * t))
            b.sweep_tube(pts, rads, "MI_BrushedTitanium_Light", n_sides=10, aspect=1.35)

    # Sculpted top structural neck collar & 4 flaring organic petal-buttresses around Z=0..+6.5
    b.revolve_organic([(6.2, 4.8), (7.6, 5.8), (5.5, 6.8), (3.8, 6.8)], "MI_BrushedTitanium_Light", n_seg=36, caps=True)
    b.revolve_organic([(1.6, -21.8), (2.8, -19.2), (4.2, -16.2)], "MI_BrushedTitanium_Light", n_seg=24, caps=True)
    for k in range(4):
        ang = k * tau / 4.0
        petal_pts = []
        for i in range(13):
            t = i / 12.0
            z = 5.5 - 10.5 * t
            rr = 6.2 + 12.6 * sin(pi * 0.65 * t)
            petal_pts.append(Vector((rr * cos(ang), rr * sin(ang), z)))
        b.sweep_tube(petal_pts, [0.19 - .01*i for i in range(13)], "MI_BrushedTitanium_Light", n_sides=10, aspect=1.6)

    # C. 5 curved internal terraced architectural floor plates + inner curtain-wall atrium core + warm glow + indoor foliage!
    floor_zs = [-14.2, -10.4, -6.6, -2.8, 1.0]
    for idx, zf in enumerate(floor_zs):
        t = (zf - z_bot) / (z_top - z_bot)
        rf = calyx_r(t) * 0.82
        # Curved titanium floor slab ring
        b.revolve_organic([(rf * 0.28, zf - 0.32), (rf, zf - 0.24), (rf, zf + 0.16), (rf * 0.28, zf + 0.16)], "MI_BrushedTitanium_Light", n_seg=36, caps=True)
        # Warm glowing ceiling cove ring beneath each floor slab (visible right through the glass dome!)
        b.revolve_organic([(rf * 0.45, zf - 0.42), (rf * 0.94, zf - 0.38), (rf * 0.94, zf - 0.24), (rf * 0.45, zf - 0.24)], "MI_WarmInterior_Emissive", n_seg=32, caps=True)
        # Recessed glass curtain-wall office ring inside the middle 3 floors
        if 1 <= idx <= 3:
            b.revolve_organic([(rf * 0.64, zf + 0.16), (rf * 0.64, zf + 3.25)], "MI_CurtainWall_Tower", n_seg=36, caps=True, uv_mode="curtain_cyl")
        #Lush botanical garden foliage clusters along the terraced atrium ledges!
        for k in range(5):
            a = k * tau / 5.0 + idx * 0.6
            pos = Vector((rf * 0.78 * cos(a), rf * 0.78 * sin(a), zf + 0.15))
            b.add_foliage_cluster(pos, radius_xy=2.1, height=2.2, slot="MI_Foliage_Leaf", n_leaves=74, seed=800 + idx * 17 + k)


# ---------------------------------------------------------------------------
# 9. hero_biodome_teardrop_b.glb (22m W x 38m H elongated hanging crystal spire)
# ---------------------------------------------------------------------------
def build_hero_biodome_teardrop_b(b: OrganicBuilder):
    # Origin at top suspension collar Z = 0; spans Z in [-36.0, +2.0] (38m tall, 22m max diameter!)
    z_top, z_bot = 2.0, -36.0

    def drop_r(t: float) -> float:
        # t=0 at bottom needle spire (-36.0), t=1 at top neck (+2.0)
        # Swells gracefully to R=10.6m around t=0.68 (Z=-10m), tapers sharply downward into crystal finial!
        if t < 0.18:
            return 0.22 + 1.85 * (t / 0.18) ** 1.35
        return 10.65 * (sin(pi * ((t - 0.04) / 0.96) ** 1.35) ** 0.92) + 0.35

    n_v = 70
    prof_rz = [(drop_r(i / n_v), z_bot + (z_top - z_bot) * (i / n_v)) for i in range(n_v + 1)]

    # A. Sleek vertical aerodynamic glass crystal shell
    b.revolve_organic(hollow_lens(prof_rz), "MI_ArchGlass_Clear", n_seg=160, lobe_amp=0.03, lobe_freq=10, caps=True, uv_mode="param", uv_u_scale=5.0, uv_v_scale=5.0)

    add_glazing_bars(b, prof_rz, .03, 10)
    # B. 10 sweeping meridional exterior titanium structural ribs
    for k in range(10):
        ang = k * tau / 10.0
        pts = []
        rads = []
        for i in range(n_v + 1):
            t = i / n_v
            z = z_bot + (z_top - z_bot) * t
            a = ang + 0.28 * sin(pi * t)
            rr = drop_r(t) * (1 + .03*cos(10*a)) + .09
            pts.append(Vector((rr * cos(a), rr * sin(a), z)))
            rads.append(0.08 + 0.057 * sin(pi * t))
        b.sweep_tube(pts, rads, "MI_BrushedTitanium_Light", n_sides=10, aspect=1.5)

    # C. Dark anodized tension belt rings + lower needle spire fins + top suspension crown
    b.revolve_organic([(2.4, 0.2), (4.6, 1.2), (3.8, 2.2), (1.8, 2.2)], "MI_BrushedTitanium_Dark", n_seg=32, caps=True)
    b.revolve_organic([(0.12, -36.2), (0.65, -32.0), (2.2, -26.5), (1.4, -26.5)], "MI_BrushedTitanium_Dark", n_seg=24, caps=True)
    for z_ring in (-22.0, -14.5, -7.0):
        t = (z_ring - z_bot) / (z_top - z_bot)
        rr = drop_r(t)
        rings = []
        for r_off, dz in [(-0.25, -0.35), (0.48, -0.22), (0.48, 0.22), (-0.25, 0.35)]:
            rings.append([Vector(((rr + r_off) * cos(i * tau / 40), (rr + r_off) * sin(i * tau / 40), z_ring + dz)) for i in range(40)])
        b.loft(rings, "MI_BrushedTitanium_Dark", cyclic_v=True, cyclic_u=True, caps=False)

    # D. 6 tiered internal luminous floor plates + central vertical warm light atrium column
    b.sweep_tube([Vector((0.0, 0.0, -25.0)), Vector((0.0, 0.0, -2.0))], [0.35, 1.15], "MI_WarmInterior_Emissive", n_sides=14)
    for zf in (-23.0, -19.0, -15.0, -11.0, -7.0, -3.5):
        t = (zf - z_bot) / (z_top - z_bot)
        rf = drop_r(t) * 0.83
        for k in range(5):
            a = k*tau/5 + zf
            b.add_foliage_cluster(Vector((.74*rf*cos(a), .74*rf*sin(a), zf+.2)), radius_xy=1.35,
                                  height=1.85, slot="MI_Foliage_Leaf", n_leaves=52, seed=int(920+zf*7+k))
        b.revolve_organic([(rf * 0.25, zf - 0.25), (rf, zf - 0.18), (rf, zf + 0.18), (rf * 0.25, zf + 0.25)], "MI_BrushedTitanium_Light", n_seg=32, caps=True)
        b.revolve_organic([(rf * 0.55, zf - 0.34), (rf * 0.90, zf - 0.30), (rf * 0.90, zf - 0.18), (rf * 0.55, zf - 0.18)], "MI_WarmInterior_Emissive", n_seg=28, caps=True)


# ---------------------------------------------------------------------------
# 10. hero_biodome_terrace_c.glb (38m x 20m x 18m stepped terrace pavilions)
# ---------------------------------------------------------------------------
def build_hero_biodome_terrace_c(b: OrganicBuilder):
    # Asymmetric cantilevered residential terrace cluster (X in [-19, 19], Y in [-10, 10], Z in [-9, +9])
    # A. Deep sweeping curved asymmetric titanium structural keel underneath (Z = -9.0 .. 0.0)
    n_u = 20
    keel_rings = []
    for i in range(n_u + 1):
        t = i / n_u
        x = -19.0 + 38.0 * t
        # Asymmetric hull swelling toward -X/-Y side and tapering gracefully toward +X cantilevered prow
        env = sin(pi * (t ** 0.82)) ** 0.72
        hy = max(1.2, 9.6 * env)
        z_bot = -8.8 * (sin(pi * (t ** 0.75)) ** 1.15) - 0.45
        y_shift = 1.4 * sin(pi * t) - 0.6
        keel_rings.append([
            Vector((x, y_shift - hy, 0.0)),
            Vector((x, y_shift - hy * 0.78, z_bot * 0.52)),
            Vector((x, y_shift - hy * 0.25, z_bot * 0.96)),
            Vector((x, y_shift + hy * 0.25, z_bot * 0.96)),
            Vector((x, y_shift + hy * 0.78, z_bot * 0.52)),
            Vector((x, y_shift + hy, 0.0)),
        ])
    b.loft(keel_rings, "MI_BrushedTitanium_Light", caps=True)

    # B. Three asymmetric stepped concrete garden terrace decks + glass curtain-wall pavilions + curved titanium roofs
    levels = [
        # (x_center, y_center, deck_w, deck_d, z_base, pav_w, pav_d, pav_h)
        (0.0, 0.0, 34.0, 16.5, 0.0, 22.0, 10.2, 3.3),
        (-3.5, -1.2, 24.0, 12.2, 3.4, 15.5, 7.6, 3.2),
        (-6.2, -2.0, 14.5, 8.4, 6.7, 9.4, 5.2, 2.3),
    ]
    for idx, (xc, yc, dw, dd, zb, pw, pd, ph) in enumerate(levels):
        # Weathered concrete cantilevered terrace deck with rounded/chamfered corners
        n_c = 28
        deck_rings = []
        for dz, sc in [(-0.42, 0.96), (0.0, 1.0), (0.32, 1.0)]:
            ring = []
            for k in range(n_c):
                a = k * tau / n_c
                # Superellipse architectural deck outline (smoothly rounded rectangle!)
                ca, sa = cos(a), sin(a)
                sx = math.copysign(abs(ca) ** 0.58, ca) * (dw * 0.5 * sc)
                sy = math.copysign(abs(sa) ** 0.58, sa) * (dd * 0.5 * sc)
                ring.append(Vector((xc + sx, yc + sy, zb + dz)))
            deck_rings.append(ring)
        b.loft(deck_rings, "MI_Concrete_Weathered", caps=True)

        # Curved glass curtain-wall residential pavilion recessed on the terrace
        pav_rings = []
        for zz in (zb + 0.28, zb + 0.28 + ph):
            ring = []
            for k in range(n_c):
                a = k * tau / n_c
                ca, sa = cos(a), sin(a)
                sx = math.copysign(abs(ca) ** 0.55, ca) * (pw * 0.5)
                sy = math.copysign(abs(sa) ** 0.55, sa) * (pd * 0.5)
                ring.append(Vector((xc - 1.2 + sx, yc - 0.6 + sy, zz)))
            pav_rings.append(ring)
        b.loft(pav_rings, "MI_CurtainWall_Tower", caps=True, uv_mode="curtain_planar")

        # Sweeping sculpted titanium roof canopy overhanging the pavilion
        roof_rings = []
        for dz, sc in [(0.0, 1.06), (0.38, 1.10), (0.56, 0.94)]:
            ring = []
            for k in range(n_c):
                a = k * tau / n_c
                ca, sa = cos(a), sin(a)
                sx = math.copysign(abs(ca) ** 0.55, ca) * (pw * 0.52 * sc)
                sy = math.copysign(abs(sa) ** 0.55, sa) * (pd * 0.52 * sc)
                ring.append(Vector((xc - 0.8 + sx, yc - 0.4 + sy, zb + 0.28 + ph + dz)))
            roof_rings.append(ring)
        b.loft(roof_rings, "MI_BrushedTitanium_Light", caps=True)

        # Recessed warm soffit glow strip under roof overhang
        b.box((xc - 0.8, yc + pd * 0.42, zb + 0.22 + ph), (pw * 0.82, 0.28, 0.12), "MI_WarmInterior_Emissive")

        # Open-air garden terrace greenery clusters lining the sunny cantilevered edges
        for g in range(7 - idx):
            gx = xc + dw * 0.40 - g * (dw * 0.12)
            gy = yc + dd * 0.34 * (1.0 if g % 2 == 0 else -0.82)
            b.add_foliage_cluster(Vector((gx, gy, zb + 0.28)), radius_xy=2.15, height=1.95, slot="MI_Foliage_Leaf", n_leaves=88, seed=1000 + idx * 31 + g)


# ---------------------------------------------------------------------------
# 11. hero_foliage_tree.glb (Real Poly Haven CC0 3D botanical tree!)
# ---------------------------------------------------------------------------
def build_hero_foliage_tree_object(attach_textures: bool = False) -> bpy.types.Object:
    """Import Poly Haven CC0 island_tree_01_2k.gltf, normalize to ~8m height at Z=0,
    optimize to Nanite/Path-Tracer sweet spot (~160k tris), and bind exact MAT_SLOTS."""
    gltf_path = POLYHAVEN_DIR / "models" / "island_tree_01" / "island_tree_01_2k.gltf"
    assert gltf_path.exists(), f"Missing Poly Haven tree model: {gltf_path}"

    bpy.ops.import_scene.gltf(filepath=str(gltf_path))
    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]
    assert len(mesh_objs) >= 1
    obj = mesh_objs[0]
    if len(mesh_objs) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for o in mesh_objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.join()

    # Apply transforms cleanly
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Remap materials strictly to contract slots: [MI_Bark_Tree, MI_Foliage_Leaf]
    m = obj.data
    old_names = [mat.name.lower() if mat else "" for mat in m.materials]
    leaf_old_indices = {i for i, nm in enumerate(old_names) if "leaf" in nm or "leaves" in nm or "foliage" in nm}
    mi = np.empty(len(m.polygons), dtype="i")
    m.polygons.foreach_get("material_index", mi)
    new_mi = np.where(np.isin(mi, list(leaf_old_indices)), 1, 0).astype("i")

    m.materials.clear()
    m.materials.append(make_material("MI_Bark_Tree", attach_textures=attach_textures))
    m.materials.append(make_material("MI_Foliage_Leaf", attach_textures=attach_textures))
    m.polygons.foreach_set("material_index", new_mi)

    # Normalize scale to height = 8.0m and base grounded cleanly at (0, 0, 0)
    co = np.empty(len(m.vertices) * 3, dtype="f")
    m.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    z_min, z_max = float(co[:, 2].min()), float(co[:, 2].max())
    scale_f = 8.0 / max(0.1, z_max - z_min)
    # Center trunk base around X=0, Y=0 using lower 15% of vertices
    trunk_pts = co[co[:, 2] < z_min + 0.15 * (z_max - z_min)]
    cx = float(trunk_pts[:, 0].mean()) if len(trunk_pts) > 0 else float(co[:, 0].mean())
    cy = float(trunk_pts[:, 1].mean()) if len(trunk_pts) > 0 else float(co[:, 1].mean())
    co[:, 0] = (co[:, 0] - cx) * scale_f
    co[:, 1] = (co[:, 1] - cy) * scale_f
    co[:, 2] = (co[:, 2] - z_min) * scale_f
    m.vertices.foreach_set("co", co.ravel())
    m.update()

    # Optimize from 1.6M raw photogrammetry polys to ~140k crisp Path-Tracer-friendly 3D leaf & bark triangles
    dec = obj.modifiers.new("DecimateNanite", "DECIMATE")
    dec.decimate_type = "COLLAPSE"
    dec.ratio = 0.09
    dec.use_collapse_triangulate = True
    bpy.ops.object.modifier_apply(modifier=dec.name)

    # Ensure clean unit normals & non-NaN UVs
    obj.name = "SM_HeroFoliageTree"
    obj.data.name = "SM_HeroFoliageTree"
    # Remove any extra non-mesh objects imported from gltf
    for o in list(bpy.data.objects):
        if o != obj:
            bpy.data.objects.remove(o, do_unlink=True)
    return obj


# ---------------------------------------------------------------------------
# 12. hero_canyon_flyer.glb (6.5m sleek aerodynamic teardrop aero-craft)
# ---------------------------------------------------------------------------
def build_hero_canyon_flyer(b: OrganicBuilder):
    L = 6.5
    n_u = 28
    n_s = 28

    # A. Smooth organic lofted teardrop fuselage (X in [-3.25, +3.25], nose at +X)
    body_rings = []
    for i in range(n_u + 1):
        t = i / n_u  # 0 = tail (-3.25), 1 = nose (+3.25)
        x = -L * 0.5 + L * t
        # Teardrop aerodynamic width & height profile peaking at t=0.62
        env = sin(pi * (t ** 0.72)) ** 0.80
        rx = max(0.03, 1.18 * env)
        rz_top = max(0.02, 0.66 * env)
        rz_bot = max(0.02, 0.44 * env)
        z_camber = 0.10 * sin(pi * t) - 0.04
        ring = []
        for j in range(n_s):
            a = j * tau / n_s
            sa = sin(a)
            ca = cos(a)
            # Flattened aerodynamic belly, arched upper fuselage with subtle side chine crease
            z_off = rz_top * sa if sa >= 0 else rz_bot * sa
            y_off = rx * ca * (1.0 + 0.06 * cos(2 * a))
            ring.append(Vector((x, y_off, z_camber + z_off)))
        body_rings.append(ring)
    b.loft(body_rings, "MI_BrushedTitanium_Light", caps=True, uv_mode="param", uv_u_scale=2.0, uv_v_scale=3.0)

    # B. Flush curved panoramic tinted cockpit canopy recessed cleanly into upper front fuselage
    canopy_rings = []
    for i in range(13):
        t = i / 12.0  # spans x in [-0.7, +2.45]
        x = -0.70 + 3.15 * t
        env = sin(pi * t) ** 0.75
        ry = max(0.03, 0.86 * env)
        rz = max(0.02, 0.44 * env)
        z_base = 0.24 + 0.06 * sin(pi * t)
        ring = []
        for j in range(18):
            a = j * tau / 18.0
            sa = sin(a)
            ca = cos(a)
            z_off = rz * sa if sa >= 0 else -0.06 * abs(sa)
            ring.append(Vector((x, ry * ca, z_base + z_off)))
        canopy_rings.append(ring)
    b.loft(canopy_rings, "MI_ArchGlass_Clear", caps=True, uv_mode="param")

    # C. Sleek sculpted twin lateral aero-strakes / winglets + ventral stabilizer fins
    for s in (-1.0, 1.0):
        wing_rings = []
        for i in range(7):
            t = i / 6.0
            y = s * (0.88 + 0.56 * t)
            x_lead = 0.55 - 1.55 * t
            x_trail = -2.35 - 0.45 * t
            thick = 0.14 * (1.0 - 0.65 * t)
            z_off = -0.06 + 0.18 * (t ** 1.4)
            wing_rings.append([
                Vector((x_lead, y, z_off)),
                Vector((0.5 * (x_lead + x_trail), y, z_off + thick)),
                Vector((x_trail, y, z_off)),
                Vector((0.5 * (x_lead + x_trail), y, z_off - thick * 0.7)),
            ])
        b.loft(wing_rings, "MI_BrushedTitanium_Light", caps=True)

    # D. Crisp glowing rear propulsion ring & flush wingtip navigation bars
    tail_pts = [Vector((-2.92, 0.46 * cos(k * tau / 20), -0.02 + 0.21 * sin(k * tau / 20))) for k in range(21)]
    b.sweep_tube(tail_pts, 0.055, "MI_WarmInterior_Emissive", n_sides=10)
    for s in (-1.0, 1.0):
        b.sweep_tube([Vector((-1.05, s * 1.43, 0.12)), Vector((-2.62, s * 1.43, 0.12))], 0.024, "MI_WarmInterior_Emissive", n_sides=8)


# ---------------------------------------------------------------------------
# Registry mapping contract asset name -> builder + bevel settings
# ---------------------------------------------------------------------------
BUILDERS = {
    "hero_skyway_deck_v2.glb": (build_hero_skyway_deck_v2, 0.010, 2),
    "hero_skyway_tip_v2.glb": (build_hero_skyway_tip_v2, 0.012, 2),
    "hero_glass_megatower_left.glb": (build_hero_glass_megatower_left, 0.035, 1),
    "hero_garden_cantilever_left.glb": (build_hero_garden_cantilever_left, 0.018, 2),
    "hero_fluted_trunk_a.glb": (build_hero_fluted_trunk_a, 0.028, 1),
    "hero_fluted_trunk_b.glb": (build_hero_fluted_trunk_b, 0.022, 1),
    "hero_flared_branch_junction.glb": (build_hero_flared_branch_junction, 0.025, 1),
    "hero_biodome_calyx_a.glb": (build_hero_biodome_calyx_a, 0.020, 1),
    "hero_biodome_teardrop_b.glb": (build_hero_biodome_teardrop_b, 0.018, 1),
    "hero_biodome_terrace_c.glb": (build_hero_biodome_terrace_c, 0.022, 1),
    "hero_foliage_tree.glb": (None, 0.0, 0),  # Special Poly Haven CC0 importer
    "hero_canyon_flyer.glb": (build_hero_canyon_flyer, 0.008, 2),
}


# ---------------------------------------------------------------------------
# Strict Binary GLB Audit (glTF2 header, UV0, unit normals, slots, zero NaN)
# ---------------------------------------------------------------------------
def audit_glb(path: Path, expected_slots: list[str]) -> dict:
    data = path.read_bytes()
    assert len(data) > 64, f"GLB too small: {path}"
    magic, version, total_len, json_len, chunk_type = struct.unpack_from("<4sIII4s", data, 0)
    assert magic == b"glTF" and version == 2 and total_len == len(data) and chunk_type == b"JSON", f"Invalid GLB header: {path}"
    gl = json.loads(data[20 : 20 + json_len].decode("utf-8"))
    bin_base = 28 + json_len
    assert data[bin_base - 4 : bin_base] == b"BIN\0", f"Missing BIN chunk: {path}"

    def read_accessor(idx: int) -> np.ndarray:
        acc = gl["accessors"][idx]
        bv = gl["bufferViews"][acc["bufferView"]]
        n_comp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
        dtype = {5126: "<f4", 5123: "<u2", 5125: "<u4", 5121: "u1"}[acc["componentType"]]
        byte_off = bin_base + bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = bv.get("byteStride")
        item_sz = np.dtype(dtype).itemsize * n_comp
        if stride and stride != item_sz:
            raw = np.frombuffer(data, dtype=np.uint8, count=acc["count"] * stride, offset=byte_off).reshape(acc["count"], stride)
            return np.frombuffer(np.ascontiguousarray(raw[:, :item_sz]).tobytes(), dtype=dtype).reshape(acc["count"], n_comp)
        return np.frombuffer(data, dtype=dtype, count=acc["count"] * n_comp, offset=byte_off).reshape(acc["count"], n_comp)

    assert len(gl.get("meshes", [])) == 1, f"Expected 1 mesh in {path.name}, got {len(gl.get('meshes', []))}"
    slots = [m["name"] for m in gl.get("materials", [])]
    used_slots = []
    all_xyz = []
    total_verts = 0
    total_tris = 0
    uv_spans = []
    max_norm_err = 0.0

    for prim in gl["meshes"][0]["primitives"]:
        mat_idx = prim.get("material")
        assert mat_idx is not None, f"Primitive missing material in {path.name}"
        used_slots.append(slots[mat_idx])
        attrs = prim["attributes"]
        assert "POSITION" in attrs and "NORMAL" in attrs and "TEXCOORD_0" in attrs, f"Missing attrs in {path.name}: {attrs.keys()}"
        pos = read_accessor(attrs["POSITION"])
        nrm = read_accessor(attrs["NORMAL"])
        uv = read_accessor(attrs["TEXCOORD_0"])
        idx = read_accessor(prim["indices"]).reshape(-1, 3)

        assert len(pos) == len(nrm) == len(uv) and len(pos) > 0
        assert int(idx.max()) < len(pos)
        assert np.isfinite(pos).all(), f"NaN/Inf in POSITION of {path.name}"
        assert np.isfinite(nrm).all(), f"NaN/Inf in NORMAL of {path.name}"
        assert np.isfinite(uv).all(), f"NaN/Inf in TEXCOORD_0 of {path.name}"

        uv_span = np.ptp(uv, axis=0)
        assert float(uv_span.max()) > 1e-4, f"Degenerate UV0 in {path.name} slot {slots[mat_idx]}: span={uv_span}"
        uv_spans.append([round(float(uv_span[0]), 4), round(float(uv_span[1]), 4)])

        n_lens = np.linalg.norm(nrm, axis=1)
        err = float(np.max(np.abs(n_lens - 1.0)))
        max_norm_err = max(max_norm_err, err)
        assert err < 0.05, f"Non-unit normals in {path.name}: max_err={err}"

        # Convert glTF Y-up back to Blender Z-up for metric bounding box report: (x, -z, y)
        xyz_zup = np.stack([pos[:, 0], -pos[:, 2], pos[:, 1]], axis=1)
        all_xyz.append(xyz_zup)
        total_verts += len(pos)
        total_tris += len(idx)

    assert set(slots) == set(expected_slots), f"Slot mismatch in {path.name}: got {slots}, expected {expected_slots}"
    assert set(used_slots) == set(expected_slots), f"Unused slots in {path.name}: used {used_slots}, expected {expected_slots}"

    xyz = np.concatenate(all_xyz, axis=0)
    bmin = xyz.min(axis=0)
    bmax = xyz.max(axis=0)
    bsize = bmax - bmin
    sha256 = hashlib.sha256(data).hexdigest()

    return {
        "file": str(path.resolve()),
        "name": path.name,
        "bytes": len(data),
        "sha256": sha256,
        "vertices": int(total_verts),
        "triangles": int(total_tris),
        "bounds_min_m": [round(float(x), 3) for x in bmin],
        "bounds_max_m": [round(float(x), 3) for x in bmax],
        "dimensions_m": [round(float(x), 3) for x in bsize],
        "material_slots": slots,
        "uv0_valid": True,
        "uv0_spans": uv_spans,
        "normals_valid": True,
        "max_normal_err": round(max_norm_err, 5),
        "zero_nan": True,
    }


# ---------------------------------------------------------------------------
# Lightweight 12-Panel Asset Showcase Contact Sheet Renderer (Local Mac)
# ---------------------------------------------------------------------------
def render_showcase_board(specs: list[dict]):
    """Render a fast 12-panel (4x3) 3D visual QA contact sheet using EEVEE Next + system PIL stitch."""
    import subprocess

    tile_w, tile_h = 480, 320
    cols, rows = 4, 3
    tmp_dir = contract.CINEMA_DIR / "assets" / "_showcase_tiles"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tile_entries = []

    for idx, spec in enumerate(specs):
        glb_path = GLB_DIR / spec["name"]
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(glb_path))

        mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]
        # Re-link textures for rich visual inspection of curtain wall, deck, signage & foliage
        for o in mesh_objs:
            for i_m, m in enumerate(o.data.materials):
                if m:
                    o.data.materials[i_m] = make_material(m.name, attach_textures=True)

        # Compute world bounding box
        pts = []
        for o in mesh_objs:
            for corner in o.bound_box:
                pts.append(o.matrix_world @ Vector(corner))
        bmin = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        bmax = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        center = (bmin + bmax) * 0.5
        extent = bmax - bmin
        radius = max(0.5, extent.length * 0.52)

        scene = bpy.context.scene
        scene.render.engine = "BLENDER_EEVEE_NEXT"
        scene.eevee.taa_render_samples = 16
        scene.render.resolution_x = tile_w
        scene.render.resolution_y = tile_h
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.compositor_device = "CPU"

        # Clean studio sky world
        world = bpy.data.worlds.new("StudioWorld")
        scene.world = world
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        bg.inputs["Color"].default_value = (0.14, 0.21, 0.30, 1.0)
        bg.inputs["Strength"].default_value = 1.4

        # Key sun + cool rim sun
        sun_d = bpy.data.lights.new("KeySun", type="SUN")
        sun_d.energy = 4.2
        sun_d.color = (1.0, 0.96, 0.90)
        sun_o = bpy.data.objects.new("KeySun", sun_d)
        sun_o.rotation_euler = Euler((math.radians(52), 0.0, math.radians(-38)), "XYZ")
        scene.collection.objects.link(sun_o)

        rim_d = bpy.data.lights.new("RimSun", type="SUN")
        rim_d.energy = 1.6
        rim_d.color = (0.68, 0.84, 1.0)
        rim_o = bpy.data.objects.new("RimSun", rim_d)
        rim_o.rotation_euler = Euler((math.radians(30), 0.0, math.radians(145)), "XYZ")
        scene.collection.objects.link(rim_o)

        # Camera at 3/4 hero angle (closer dramatic view for skyway deck)
        cam_d = bpy.data.cameras.new("Cam")
        cam_d.lens = 42.0
        cam_d.clip_start = 0.05
        cam_d.clip_end = max(1000.0, radius * 20.0)
        cam_o = bpy.data.objects.new("Cam", cam_d)
        scene.collection.objects.link(cam_o)
        scene.camera = cam_o

        if spec["name"] == "hero_skyway_deck_v2.glb":
            # Dramatic perspective down the foreground skyway showing parapet, rails, glass, drainage & signage!
            cam_pos = Vector((0.8, 1.2, 2.2))
            look_at = Vector((14.0, -1.6, 0.4))
        elif spec["name"] == "hero_glass_megatower_left.glb":
            cam_pos = center + Vector((radius * 1.45, -radius * 1.45, radius * 0.35))
            look_at = center
        else:
            cam_pos = center + Vector((radius * 1.55, -radius * 1.65, radius * 0.72))
            look_at = center

        cam_o.location = cam_pos
        cam_o.rotation_euler = (look_at - cam_pos).to_track_quat("-Z", "Y").to_euler()

        tile_path = tmp_dir / f"tile_{idx:02d}.png"
        scene.render.filepath = str(tile_path)
        bpy.ops.render.render(write_still=True)
        tile_entries.append({"path": str(tile_path), "label": f"{idx+1:02d}. {spec['name'].replace('.glb', '')}"})

    # Stitch 4x3 showcase board with system python3 + PIL
    stitch_code = f"""
import json
from PIL import Image, ImageDraw
entries = json.loads({json.dumps(json.dumps(tile_entries))})
tw, th, cols, rows = {tile_w}, {tile_h}, {cols}, {rows}
board = Image.new("RGB", (cols * tw, rows * th), (18, 22, 28))
for idx, ent in enumerate(entries):
    img = Image.open(ent["path"]).convert("RGB")
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, tw, 28], fill=(10, 14, 20))
    draw.text((10, 8), ent["label"], fill=(230, 238, 246))
    r, c = divmod(idx, cols)
    board.paste(img, (c * tw, r * th))
board.save({json.dumps(str(SHOWCASE_PATH))})
"""
    subprocess.run(["python3", "-c", stitch_code], check=True)
    for f in tmp_dir.glob("*.png"):
        f.unlink()
    tmp_dir.rmdir()
    print(f"[SHOWCASE] Saved 12-panel QA board -> {SHOWCASE_PATH}")


# ---------------------------------------------------------------------------
# Main Build + Audit Entrypoint
# ---------------------------------------------------------------------------
def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    verify_only = "--verify-only" in argv
    skip_showcase = "--no-showcase" in argv
    only_filter = None
    if "--only" in argv:
        only_filter = argv[argv.index("--only") + 1]

    GLB_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "contract": str((contract.CINEMA_DIR / "s02_cinema_contract.py").resolve()),
        "asset_count": len(contract.BASE_SPECS),
        "assets": {},
    }

    for spec in contract.BASE_SPECS:
        name = spec["name"]
        if only_filter and name != only_filter:
            continue
        out_path = GLB_DIR / name
        if not verify_only:
            bpy.ops.wm.read_factory_settings(use_empty=True)
            builder_fn, bev_w, bev_seg = BUILDERS[name]
            if name == "hero_foliage_tree.glb":
                obj = build_hero_foliage_tree_object(attach_textures=False)
            else:
                b = OrganicBuilder(spec["slots"])
                builder_fn(b)
                obj = b.finish(spec["ue_mesh"], bevel_width=bev_w, bevel_segments=bev_seg, attach_textures=False)

            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj

            tmp_glb = out_path.with_suffix(".tmp.glb")
            bpy.ops.export_scene.gltf(
                filepath=str(tmp_glb),
                export_format="GLB",
                export_yup=True,
                export_apply=True,
                export_normals=True,
                export_texcoords=True,
                export_materials="EXPORT",
            )
            tmp_glb.replace(out_path)

        audit = audit_glb(out_path, spec["slots"])
        audit["ue_mesh"] = spec["ue_mesh"]
        manifest["assets"][name] = audit
        print(
            f"[GLB OK] {name:34s} | verts={audit['vertices']:7d} | tris={audit['triangles']:7d} "
            f"| dim={audit['dimensions_m']} | slots={len(audit['material_slots'])} | {audit['bytes']//1024}KB",
            flush=True,
        )

    if not only_filter:
        if MANIFEST_PATH.exists():
            previous = json.loads(MANIFEST_PATH.read_text())["assets"]
            for item in contract.V3_SPECS:
                if item["name"] in previous:
                    manifest["assets"][item["name"]] = previous[item["name"]]
            manifest["asset_count"] = len(manifest["assets"])
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
        print(f"[MANIFEST] Saved -> {MANIFEST_PATH} ({len(manifest['assets'])} assets indexed)")
        if not skip_showcase:
            render_showcase_board(contract.BASE_SPECS)


if __name__ == "__main__":
    main()
