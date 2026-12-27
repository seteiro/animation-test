"""Master photorealistic scene builder for Day 4: Voight-Kampff Rain-Night Interrogation Room.

Integrates:
- NVIDIA NVlabs/nanolize (Apache-2.0): fitout/panels.py, fitout/parts.py, fitout/wear.py, craft.py, wet.py
- Poly Haven CC0 real-scanned 2K GLTF models & 2K 4-map PBR materials
- Procedural Cycles AgX RGB phosphor-triad CRT shader (shared_kit/crt_shader.py)
- PIL multilingual weathered 2D textures & 48-frame CRT pupil dilation sequence
- OpenVDB curling cigarette smoke plume (cache/smoke_vdb/smoke_0001..0072.vdb)
- Dual silver-foil origami tributes (Unicorn + Electric Sheep)

Usage:
  Blender --background --factory-startup --python src/build_vk_room.py -- --verify
"""
from __future__ import annotations

import math
import os
import random
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for p in (PROJECT_ROOT / "third_party" / "nvidia", PROJECT_ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import craft
import crt_shader
import film_spec as spec
import wet
from fitout import panels, parts, wear


# ------------------------------------------------------------------ setup helpers
def _configure_panel_fonts() -> None:
    """Point NVIDIA panels.FACES at local macOS/Linux system TTFs when /home/c2v/assets is absent."""
    if os.path.isdir(panels.ASSETS):
        return
    candidates = {
        "sans": [
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ],
        "sans-bold": [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        "mono": [
            "/System/Library/Fonts/Supplemental/Courier New.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ],
        "mono-bold": [
            "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        ],
    }

    def pick(key: str) -> str:
        for path in candidates[key]:
            if os.path.isfile(path):
                return path
        raise FileNotFoundError(f"No TTF font found for {key}")

    s, sb, m, mb = pick("sans"), pick("sans-bold"), pick("mono"), pick("mono-bold")
    for k in list(panels.FACES):
        if "mono" in k:
            panels.FACES[k] = mb if "bold" in k else m
        else:
            panels.FACES[k] = sb if ("bold" in k or "semibold" in k) else s
    panels.FONT_SHA256.clear()


def ensure_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(col)
    return col


def link_to(obj: bpy.types.Object, col: bpy.types.Collection) -> bpy.types.Object:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
    return obj


def set_key_linear(obj_or_data, data_path: str, frame: int, value=None, index: int = -1) -> None:
    if value is not None:
        setattr(obj_or_data, data_path, value)
    obj_or_data.keyframe_insert(data_path=data_path, frame=frame, index=index)
    ad = getattr(obj_or_data, "animation_data", None)
    if ad and ad.action:
        # Blender 4.4/4.5 Slotted Actions safe binding
        if hasattr(ad, "action_slot") and hasattr(ad.action, "slots") and ad.action.slots and ad.action_slot is None:
            ad.action_slot = ad.action.slots[0]
        for fc in ad.action.fcurves:
            if fc.data_path == data_path:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"


def set_key_bezier(obj_or_data, data_path: str, frame: int, value=None, index: int = -1) -> None:
    if value is not None:
        setattr(obj_or_data, data_path, value)
    obj_or_data.keyframe_insert(data_path=data_path, frame=frame, index=index)
    ad = getattr(obj_or_data, "animation_data", None)
    if ad and ad.action:
        if hasattr(ad, "action_slot") and hasattr(ad.action, "slots") and ad.action.slots and ad.action_slot is None:
            ad.action_slot = ad.action.slots[0]


def world_bounds(objs: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    bpy.context.view_layer.update()
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        if o.type != "MESH":
            continue
        for corner in o.bound_box:
            w = o.matrix_world @ Vector(corner)
            for i in range(3):
                mins[i] = min(mins[i], w[i])
                maxs[i] = max(maxs[i], w[i])
    return mins, maxs


def import_polyhaven_gltf(
    root_name: str,
    model_folder: str,
    col: bpy.types.Collection,
    target_xy: tuple[float, float],
    target_z: float,
    *,
    yaw_deg: float = 0.0,
    scale: float = 1.0,
    align_z: str = "bottom",
    extra_rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> tuple[bpy.types.Object, Vector, Vector]:
    """Import a Poly Haven 2K GLTF cleanly, ground its exact world bounds, and return (root, mins, maxs)."""
    folder = spec.ASSETS_POLYHAVEN / "models" / model_folder
    gltfs = sorted(list(folder.glob("*.gltf")) + list(folder.glob("*.glb")))
    if not gltfs:
        raise FileNotFoundError(f"No GLTF found in {folder}")

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(gltfs[0]))
    imported = [o for o in bpy.data.objects if o not in before]
    top_level = [o for o in imported if o.parent is None]

    root = bpy.data.objects.new(root_name, None)
    root.empty_display_size = 0.15
    col.objects.link(root)

    for o in imported:
        link_to(o, col)
    for o in top_level:
        o.parent = root

    root.scale = (scale, scale, scale)
    root.rotation_euler = Euler(
        (
            math.radians(extra_rot_deg[0]),
            math.radians(extra_rot_deg[1]),
            math.radians(extra_rot_deg[2] + yaw_deg),
        ),
        "XYZ",
    )
    bpy.context.view_layer.update()

    meshes = [o for o in imported if o.type == "MESH"]
    mins, maxs = world_bounds(meshes)
    cx = 0.5 * (mins.x + maxs.x)
    cy = 0.5 * (mins.y + maxs.y)
    ref_z = mins.z if align_z == "bottom" else maxs.z
    root.location = Vector((target_xy[0] - cx, target_xy[1] - cy, target_z - ref_z))
    bpy.context.view_layer.update()
    mins2, maxs2 = world_bounds(meshes)
    return root, mins2, maxs2


def make_pbr_material(
    name: str,
    tex_folder: str,
    *,
    uv_scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
    box_proj: bool = True,
    normal_strength: float = 0.85,
    bump_distance: float = 0.012,
    rough_mult: float = 1.0,
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0),
    metallic: float = 0.0,
) -> bpy.types.Material:
    """Build a Cycles AgX material from a Poly Haven 2K 4-map texture folder."""
    folder = spec.ASSETS_POLYHAVEN / "textures" / tex_folder
    files = list(folder.iterdir())

    def find_map(keys: tuple[str, ...]) -> Path | None:
        for f in files:
            low = f.name.lower()
            if any(k in low for k in keys):
                return f
        return None

    diff_p = find_map(("diff", "albedo", "col"))
    rough_p = find_map(("rough",))
    nor_p = find_map(("nor_gl", "normal"))
    disp_p = find_map(("disp", "bump"))

    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = metallic
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = uv_scale
    nt.links.new(tc.outputs["Object" if box_proj else "UV"], mp.inputs["Vector"])

    def add_img(path: Path, is_color: bool):
        n = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(str(path), check_existing=True)
        img.colorspace_settings.name = "sRGB" if is_color else "Non-Color"
        n.image = img
        if box_proj:
            n.projection = "BOX"
            n.projection_blend = 0.22
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        return n

    if diff_p:
        dn = add_img(diff_p, True)
        if tint != (1.0, 1.0, 1.0):
            mx = nt.nodes.new("ShaderNodeMix")
            mx.data_type = "RGBA"
            mx.blend_type = "MULTIPLY"
            mx.inputs["Factor"].default_value = 1.0
            mx.inputs["B"].default_value = (*tint, 1.0)
            nt.links.new(dn.outputs["Color"], mx.inputs["A"])
            nt.links.new(mx.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(dn.outputs["Color"], bsdf.inputs["Base Color"])

    if rough_p:
        rn = add_img(rough_p, False)
        if abs(rough_mult - 1.0) > 1e-3:
            ml = nt.nodes.new("ShaderNodeMath")
            ml.operation = "MULTIPLY"
            ml.use_clamp = True
            ml.inputs[1].default_value = rough_mult
            nt.links.new(rn.outputs["Color"], ml.inputs[0])
            nt.links.new(ml.outputs["Value"], bsdf.inputs["Roughness"])
        else:
            nt.links.new(rn.outputs["Color"], bsdf.inputs["Roughness"])

    nor_socket = None
    if nor_p:
        nn = add_img(nor_p, False)
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(nn.outputs["Color"], nmap.inputs["Color"])
        nor_socket = nmap.outputs["Normal"]

    if disp_p:
        dp = add_img(disp_p, False)
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.42
        bump.inputs["Distance"].default_value = bump_distance
        nt.links.new(dp.outputs["Color"], bump.inputs["Height"])
        if nor_socket is not None:
            nt.links.new(nor_socket, bump.inputs["Normal"])
        nor_socket = bump.outputs["Normal"]

    if nor_socket is not None:
        nt.links.new(nor_socket, bsdf.inputs["Normal"])

    return m


def make_image_card_material(
    name: str,
    image_path: Path,
    *,
    roughness: float = 0.82,
    metallic: float = 0.0,
    coat: float = 0.0,
    emission_strength: float = 0.0,
    emission_none: bool = False,
) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Coat Weight"].default_value = coat
    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(str(image_path), check_existing=True)
    img.colorspace_settings.name = "sRGB"
    tex.image = img
    tex.extension = "CLIP"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if emission_strength > 0.0:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emission_strength
        if emission_none and hasattr(m.cycles, "emission_sampling"):
            m.cycles.emission_sampling = "NONE"
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m


def add_box(
    name: str,
    size: tuple[float, float, float],
    loc: tuple[float, float, float],
    col: bpy.types.Collection,
    mat: bpy.types.Material | None = None,
    *,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel_w: float = 0.003,
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    if parent:
        obj.parent = parent
    if mat:
        obj.data.materials.append(mat)
    if bevel_w > 0.0:
        craft.bevel(obj, width=bevel_w, segments=2)
    return obj


def add_cyl(
    name: str,
    radius: float,
    depth: float,
    loc: tuple[float, float, float],
    col: bpy.types.Collection,
    mat: bpy.types.Material | None = None,
    *,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    verts: int = 32,
    bevel_w: float = 0.0012,
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=verts, radius1=radius, radius2=radius, depth=depth)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    if parent:
        obj.parent = parent
    if mat:
        obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    if bevel_w > 0.0:
        craft.bevel(obj, width=bevel_w, segments=2)
    return obj


def add_cable(
    name: str,
    points: list[tuple[float, float, float]],
    radius: float,
    col: bpy.types.Collection,
    mat: bpy.types.Material,
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    cu = bpy.data.curves.new(name + "_Curve", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 4
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for i, pt in enumerate(points):
        sp.points[i].co = (pt[0], pt[1], pt[2], 1.0)
    sp.use_smooth = True
    obj = bpy.data.objects.new(name, cu)
    col.objects.link(obj)
    obj.data.materials.append(mat)
    if parent:
        obj.parent = parent
    return obj


# ------------------------------------------------------------------ Room & Rain Window
def build_room_architecture(col: bpy.types.Collection) -> tuple[bpy.types.Object, list[bpy.types.Object]]:
    """Build the tight 4.5 x 4.2 x 3.0 m weathered interrogation room with recessed steel-mullion window."""
    W, D, H = spec.ROOM_W, spec.ROOM_D, spec.ROOM_H
    hw, hd = W * 0.5, D * 0.5
    thick = 0.24

    mat_wall = make_pbr_material(
        "MAT_ROOM_WALL_BLUE_PLASTER",
        "blue_plaster_weathered",
        uv_scale=(0.55, 0.55, 0.55),
        normal_strength=0.95,
        bump_distance=0.015,
        rough_mult=1.05,
        tint=(0.76, 0.80, 0.84),
    )
    craft.grime(mat_wall, color=(0.025, 0.024, 0.022), amount=0.52, height=0.85, streaks=True, seed=11)

    mat_ceil = make_pbr_material(
        "MAT_ROOM_CEIL_DAMAGED_PLASTER",
        "damaged_plaster",
        uv_scale=(0.50, 0.50, 0.50),
        normal_strength=0.90,
        bump_distance=0.014,
        tint=(0.58, 0.57, 0.54),
    )
    craft.grime(mat_ceil, color=(0.02, 0.02, 0.018), amount=0.40, height=0.40, streaks=False, seed=19)

    mat_floor = make_pbr_material(
        "MAT_ROOM_FLOOR_LINOLEUM",
        "old_linoleum_flooring_01",
        uv_scale=(0.65, 0.65, 0.65),
        normal_strength=0.75,
        bump_distance=0.008,
        rough_mult=0.82,
        tint=(0.72, 0.70, 0.66),
    )
    craft.grime(mat_floor, color=(0.02, 0.02, 0.018), amount=0.35, height=0.15, streaks=False, seed=23)

    mat_trim = wear.material("powdercoat", color=(0.07, 0.08, 0.09))
    mat_steel_frame = wear.material("steel", finish="brushed")
    mat_sill = make_pbr_material(
        "MAT_WINDOW_SILL_CONCRETE",
        "damaged_plaster",
        uv_scale=(1.2, 1.2, 1.2),
        normal_strength=1.0,
        rough_mult=0.65,  # damp sill near window
        tint=(0.45, 0.46, 0.44),
    )
    craft.grime(mat_sill, amount=0.65, height=1.2, streaks=True, seed=31)

    room_objs: list[bpy.types.Object] = []

    # Floor & Ceiling
    room_objs.append(add_box("ROOM_FLOOR", (W + 0.4, D + 0.4, 0.16), (0.0, 0.0, -0.08), col, mat_floor, bevel_w=0.0))
    room_objs.append(add_box("ROOM_CEILING", (W + 0.4, D + 0.4, 0.16), (0.0, 0.0, H + 0.08), col, mat_ceil, bevel_w=0.0))

    # Left (-X), Right (+X), South (-Y behind camera) solid walls
    room_objs.append(add_box("ROOM_WALL_WEST", (thick, D + 0.4, H + 0.2), (-hw - thick * 0.5, 0.0, H * 0.5), col, mat_wall, bevel_w=0.0))
    room_objs.append(add_box("ROOM_WALL_EAST", (thick, D + 0.4, H + 0.2), (hw + thick * 0.5, 0.0, H * 0.5), col, mat_wall, bevel_w=0.0))
    room_objs.append(add_box("ROOM_WALL_SOUTH", (W + 0.4, thick, H + 0.2), (0.0, -hd - thick * 0.5, H * 0.5), col, mat_wall, bevel_w=0.0))

    # North wall (+Y) split around large recessed industrial window opening
    ww, wh, sz = spec.WINDOW_W, spec.WINDOW_H, spec.WINDOW_SILL_Z
    top_z = sz + wh
    side_w = (W - ww) * 0.5
    ny = hd + thick * 0.5
    room_objs.append(add_box("ROOM_WALL_N_BOTTOM", (W + 0.4, thick, sz), (0.0, ny, sz * 0.5), col, mat_wall, bevel_w=0.004))
    room_objs.append(add_box("ROOM_WALL_N_TOP", (W + 0.4, thick, H - top_z + 0.1), (0.0, ny, top_z + (H - top_z + 0.1) * 0.5), col, mat_wall, bevel_w=0.004))
    room_objs.append(add_box("ROOM_WALL_N_LEFT", (side_w + 0.2, thick, wh), (-ww * 0.5 - (side_w + 0.2) * 0.5, ny, sz + wh * 0.5), col, mat_wall, bevel_w=0.004))
    room_objs.append(add_box("ROOM_WALL_N_RIGHT", (side_w + 0.2, thick, wh), (ww * 0.5 + (side_w + 0.2) * 0.5, ny, sz + wh * 0.5), col, mat_wall, bevel_w=0.004))

    # Window concrete sill + steel outer frame + industrial 3x2 mullions
    room_objs.append(add_box("WINDOW_SILL", (ww + 0.16, thick + 0.08, 0.055), (0.0, ny - 0.03, sz + 0.02), col, mat_sill, bevel_w=0.004))
    fy = hd + thick * 0.55
    frame_objs = [
        add_box("WIN_FRAME_TOP", (ww + 0.04, 0.07, 0.05), (0.0, fy, top_z - 0.025), col, mat_trim, bevel_w=0.003),
        add_box("WIN_FRAME_BOT", (ww + 0.04, 0.07, 0.05), (0.0, fy, sz + 0.065), col, mat_trim, bevel_w=0.003),
        add_box("WIN_FRAME_L", (0.05, 0.07, wh), (-ww * 0.5 + 0.025, fy, sz + wh * 0.5), col, mat_trim, bevel_w=0.003),
        add_box("WIN_FRAME_R", (0.05, 0.07, wh), (ww * 0.5 - 0.025, fy, sz + wh * 0.5), col, mat_trim, bevel_w=0.003),
        # Vertical mullions (3 bays)
        add_box("WIN_MULLION_V1", (0.034, 0.055, wh - 0.08), (-ww / 6.0, fy, sz + wh * 0.5), col, mat_trim, bevel_w=0.002),
        add_box("WIN_MULLION_V2", (0.034, 0.055, wh - 0.08), (ww / 6.0, fy, sz + wh * 0.5), col, mat_trim, bevel_w=0.002),
        # Horizontal transoms (2 tiers)
        add_box("WIN_MULLION_H1", (ww - 0.06, 0.055, 0.032), (0.0, fy, sz + wh * 0.52), col, mat_trim, bevel_w=0.002),
    ]
    room_objs.extend(frame_objs)

    # Dark wood/metal baseboards & wainscot rail around perimeter
    for bname, bsize, bloc in [
        ("BASEBOARD_W", (0.025, D, 0.13), (-hw + 0.012, 0.0, 0.065)),
        ("BASEBOARD_E", (0.025, D, 0.13), (hw - 0.012, 0.0, 0.065)),
        ("BASEBOARD_N", (W, 0.025, 0.13), (0.0, hd - 0.012, 0.065)),
        ("CHAIR_RAIL_W", (0.022, D, 0.045), (-hw + 0.011, 0.0, 1.05)),
        ("CHAIR_RAIL_E", (0.022, D, 0.045), (hw - 0.011, 0.0, 1.05)),
        # Exposed steel ceiling beam + electrical conduit
        ("CEIL_BEAM_1", (W, 0.14, 0.16), (0.0, 0.42, H - 0.08)),
        ("CEIL_BEAM_2", (W, 0.14, 0.16), (0.0, 1.65, H - 0.08)),
    ]:
        room_objs.append(add_box(bname, bsize, bloc, col, mat_trim, bevel_w=0.002))

    # Wall-mounted steel electrical conduit pipes on West & North walls
    add_cyl("CONDUIT_W_VERT", 0.011, 2.8, (-hw + 0.025, 1.15, 1.45), col, mat_steel_frame, verts=16, bevel_w=0.0)
    add_cyl("CONDUIT_N_HORIZ", 0.011, 1.6, (-1.45, hd - 0.025, 2.68), col, mat_steel_frame, rot_deg=(0, 90, 0), verts=16, bevel_w=0.0)
    add_box("WALL_JUNCTION_BOX", (0.09, 0.05, 0.12), (-hw + 0.03, 1.15, 1.42), col, mat_trim, bevel_w=0.002)

    # Single-sheet glass window pane whose outward normal strictly points +Y (outside)
    gmesh = bpy.data.meshes.new("WINDOW_GLASS_Mesh")
    bm = bmesh.new()
    gx0, gx1 = -ww * 0.5 + 0.04, ww * 0.5 - 0.04
    gz0, gz1 = sz + 0.08, top_z - 0.04
    v0 = bm.verts.new((gx0, 0.0, gz0))
    v1 = bm.verts.new((gx0, 0.0, gz1))
    v2 = bm.verts.new((gx1, 0.0, gz1))
    v3 = bm.verts.new((gx1, 0.0, gz0))
    # Winding order so face normal points strictly +Y: (v1-v0)x(v3-v0) = (0,0,+)x(+,0,0) = (0,+,0)
    bm.faces.new((v0, v1, v2, v3))
    bm.to_mesh(gmesh)
    bm.free()
    glass_pane = bpy.data.objects.new("WINDOW_GLASS", gmesh)
    col.objects.link(glass_pane)
    glass_pane.location = (0.0, fy + 0.012, 0.0)
    bpy.context.view_layer.update()
    assert glass_pane.data.polygons[0].normal.y > 0.99, f"Bad glass normal: {glass_pane.data.polygons[0].normal}"

    return glass_pane, frame_objs


def build_outside_rain_city_bokeh(col: bpy.types.Collection) -> None:
    """Create out-of-focus nocturnal wet cityscape silhouettes & multilingual neon billboards beyond the rain window."""
    mat_dark_bldg = wear.material("powdercoat", color="black")
    # Distant wet dark tower silhouettes behind window (Y = +10 .. +22 m)
    for idx, (bx, by, bz, bw, bd, bh) in enumerate([
        (-5.2, 14.5, 4.0, 3.8, 3.2, 16.0),
        (0.6, 18.5, 5.0, 4.4, 3.6, 18.0),
        (5.6, 13.5, 4.0, 4.0, 3.2, 16.0),
        (-2.2, 11.8, -1.5, 2.8, 2.2, 7.0),
        (3.1, 10.8, -1.2, 2.6, 2.2, 6.5),
    ]):
        add_box(f"EXT_TOWER_{idx:02d}", (bw, bd, bh), (bx, by, bz), col, mat_dark_bldg, bevel_w=0.0)

    # Glowing multilingual neon billboard 1 (Cool cyan-teal TYRELL CORP / 泰瑞爾) — visible upper-left through window
    mat_n1 = make_image_card_material(
        "MAT_EXT_NEON_TYRELL",
        spec.TEXTURES_2D_DIR / "neon_sign_tyrell.png",
        roughness=0.3,
        emission_strength=11.5,
        emission_none=False,
    )
    m1 = bpy.data.meshes.new("EXT_NEON_TYRELL_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0)
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for l in f.loops:
            l[uv].uv = (0.5 - 0.5 * l.vert.co.x, 0.5 + 0.5 * l.vert.co.y)
    bm.to_mesh(m1)
    bm.free()
    n1 = bpy.data.objects.new("EXT_NEON_TYRELL", m1)
    col.objects.link(n1)
    n1.scale = (2.8, 1.4, 1.0)
    n1.rotation_euler = (math.radians(90.0), 0.0, math.radians(-8.0))
    n1.location = (-2.6, 10.6, 2.35)
    n1.data.materials.append(mat_n1)

    # Glowing multilingual neon billboard 2 (Warm amber/crimson 新殖民地 / OFF-WORLD) — visible right through window
    mat_n2 = make_image_card_material(
        "MAT_EXT_NEON_OFFWORLD",
        spec.TEXTURES_2D_DIR / "neon_sign_offworld.png",
        roughness=0.3,
        emission_strength=12.5,
        emission_none=False,
    )
    m2 = bpy.data.meshes.new("EXT_NEON_OFFWORLD_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0)
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for l in f.loops:
            l[uv].uv = (0.5 - 0.5 * l.vert.co.x, 0.5 + 0.5 * l.vert.co.y)
    bm.to_mesh(m2)
    bm.free()
    n2 = bpy.data.objects.new("EXT_NEON_OFFWORLD", m2)
    col.objects.link(n2)
    n2.scale = (1.15, 2.3, 1.0)
    n2.rotation_euler = (math.radians(90.0), 0.0, math.radians(10.0))
    n2.location = (2.15, 9.8, 1.95)
    n2.data.materials.append(mat_n2)

    # Extra distant city bokeh light dots outside (soft colored spheres that turn into gorgeous rain-refracted orbs)
    bokeh_colors = [
        ((0.12, 0.85, 1.0), 28.0, (-0.4, 13.5, 1.45), 0.24),
        ((1.0, 0.42, 0.14), 32.0, (0.85, 12.2, 2.55), 0.22),
        ((1.0, 0.20, 0.18), 26.0, (-1.1, 14.8, 2.85), 0.18),
        ((0.25, 0.92, 0.82), 24.0, (1.15, 15.0, 1.25), 0.26),
        ((1.0, 0.72, 0.28), 22.0, (-3.6, 12.5, 1.15), 0.20),
    ]
    for i, (rgb, strength, loc, rad) in enumerate(bokeh_colors):
        bm_s = bmesh.new()
        bmesh.ops.create_uvsphere(bm_s, u_segments=16, v_segments=10, radius=rad)
        sm = bpy.data.meshes.new(f"EXT_BOKEH_{i}_Mesh")
        bm_s.to_mesh(sm)
        bm_s.free()
        ob = bpy.data.objects.new(f"EXT_BOKEH_{i}", sm)
        col.objects.link(ob)
        ob.location = loc
        em = bpy.data.materials.new(f"MAT_EXT_BOKEH_{i}")
        em.use_nodes = True
        bsdf = em.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.02, 0.02, 0.02, 1.0)
        bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Emission Strength"].default_value = strength
        if hasattr(em.cycles, "emission_sampling"):
            em.cycles.emission_sampling = "NONE"
        ob.data.materials.append(em)


# ------------------------------------------------------------------ Hero Voight-Kampff Machine
def build_voight_kampff_machine(col: bpy.types.Collection, desk_z: float) -> tuple[bpy.types.Object, list[bpy.types.Object]]:
    """Build the MIL-STD Voight-Kampff Empathy Test Machine using NVIDIA fitout/panels, parts, wear + CRT shader."""
    root = bpy.data.objects.new("VK_ROOT", None)
    root.empty_display_size = 0.2
    col.objects.link(root)
    root.location = (spec.VK_ANCHOR[0], spec.VK_ANCHOR[1], desk_z)
    root.rotation_euler = (0.0, 0.0, math.radians(spec.VK_YAW_DEG))

    # Materials from NVIDIA wear.py (real-scale 18-material library!)
    mat_chassis = wear.material("powdercoat", color=(0.11, 0.12, 0.13))
    mat_face = wear.material("anodised", color="grey", finish="machined")
    mat_dark_alu = wear.material("anodised", color="black", finish="machined")
    mat_brass = wear.material("anodised", color="gold", finish="machined")
    mat_steel = wear.material("steel", finish="brushed")
    mat_rubber = wear.material("rubber")
    mat_leather = wear.material("leather")
    mat_bezel = wear.material("abs", color="black")

    static_age_objs: list[bpy.types.Object] = []

    # 4 rubber feet (height = 0.012 m) so chassis sits authentically with a shadow gap on desk
    for ix, fx in enumerate((-0.18, 0.18)):
        for iy, fy in enumerate((-0.11, 0.11)):
            add_cyl(f"VK_FOOT_{ix}{iy}", 0.016, 0.012, (fx, fy, 0.006), col, mat_rubber, parent=root)

    # Lower main instrument chassis (0.42 W x 0.27 D x 0.115 H, Z = 0.012..0.127)
    base_box = add_box("VK_CHASSIS_BASE", (0.42, 0.27, 0.115), (0.0, 0.0, 0.0695), col, mat_chassis, bevel_w=0.004, parent=root)
    static_age_objs.append(base_box)

    # Heavy corner bumper strips & side carry handles
    for sx in (-0.212, 0.212):
        static_age_objs.append(add_box(f"VK_SIDE_TRIM_{sx:+.2f}", (0.010, 0.24, 0.095), (sx, 0.0, 0.070), col, mat_dark_alu, bevel_w=0.002, parent=root))
    # Right brass carry handle
    add_cyl("VK_HANDLE_R_TOP", 0.006, 0.045, (0.228, -0.06, 0.088), col, mat_steel, rot_deg=(0, 90, 0), parent=root)
    add_cyl("VK_HANDLE_R_BOT", 0.006, 0.045, (0.228, 0.06, 0.088), col, mat_steel, rot_deg=(0, 90, 0), parent=root)
    add_cyl("VK_HANDLE_R_BAR", 0.007, 0.132, (0.248, 0.0, 0.088), col, mat_rubber, rot_deg=(90, 0, 0), parent=root)

    # Upper sloped instrument turret (housing CRT monitor + 52 mm gauge + VFD readout)
    # Center around (0.0, 0.015, 0.205), front face tilted 14 deg back toward camera (-Y)
    turret = add_box("VK_UPPER_HOUSING", (0.38, 0.20, 0.165), (0.0, 0.025, 0.206), col, mat_chassis, bevel_w=0.004, parent=root)
    static_age_objs.append(turret)

    # Recessed machined aluminium lower front control plate (at Y = -0.136, Z = 0.070)
    lower_plate = add_box("VK_LOWER_FACEPLATE", (0.385, 0.006, 0.092), (0.0, -0.136, 0.070), col, mat_face, bevel_w=0.0015, parent=root)
    static_age_objs.append(lower_plate)

    # Upper machined aluminium instrument panel (at Y = -0.076, Z = 0.206)
    upper_plate = add_box("VK_UPPER_FACEPLATE", (0.352, 0.006, 0.142), (0.0, -0.076, 0.206), col, mat_dark_alu, bevel_w=0.0015, parent=root)
    static_age_objs.append(upper_plate)

    # Real M4 screws on faceplates using NVIDIA fitout/parts.py!
    for sx in (-0.178, 0.178):
        for sz in (0.036, 0.104):
            sc = parts.screw(at=(sx, -0.1395, sz), normal=(0, -1, 0), collection=col)
            if sc:
                sc.parent = root
                static_age_objs.append(sc)
    for sx in (-0.162, 0.162):
        for sz in (0.148, 0.264):
            sc = parts.screw(at=(sx, -0.0795, sz), normal=(0, -1, 0), collection=col)
            if sc:
                sc.parent = root
                static_age_objs.append(sc)

    # ---- Curved RGB Phosphor-Triad CRT Pupil Monitor (left-center of upper faceplate) ----
    crt_cx, crt_cy, crt_cz = -0.068, -0.080, 0.206
    crt_w, crt_h = 0.156, 0.118
    # Deep chamfered Bakelite CRT bezel hood
    for bname, bsize, bloc in [
        ("VK_CRT_BEZEL_T", (crt_w + 0.022, 0.024, 0.011), (crt_cx, crt_cy - 0.009, crt_cz + crt_h * 0.5 + 0.005)),
        ("VK_CRT_BEZEL_B", (crt_w + 0.022, 0.024, 0.011), (crt_cx, crt_cy - 0.009, crt_cz - crt_h * 0.5 - 0.005)),
        ("VK_CRT_BEZEL_L", (0.011, 0.024, crt_h + 0.012), (crt_cx - crt_w * 0.5 - 0.005, crt_cy - 0.009, crt_cz)),
        ("VK_CRT_BEZEL_R", (0.011, 0.024, crt_h + 0.012), (crt_cx + crt_w * 0.5 + 0.005, crt_cy - 0.009, crt_cz)),
    ]:
        static_age_objs.append(add_box(bname, bsize, bloc, col, mat_bezel, bevel_w=0.0015, parent=root))

    # Gently pillowed CRT glass screen mesh facing -Y
    crt_mesh = bpy.data.meshes.new("VK_CRT_SCREEN_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=14, y_segments=10, size=1.0)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for v in bm.verts:
        nx = v.co.x  # -1..1
        ny = v.co.y  # -1..1
        bulge = 0.009 * (1.0 - 0.45 * nx * nx - 0.45 * ny * ny)
        v.co = Vector((nx * crt_w * 0.5, -bulge, ny * crt_h * 0.5))
    for f in bm.faces:
        f.smooth = True
        for l in f.loops:
            u = 0.5 + (l.vert.co.x / crt_w)
            v = 0.5 + (l.vert.co.z / crt_h)
            l[uv_layer].uv = (u, v)
    # Ensure normal faces -Y
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.faces[0].normal.y > 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(crt_mesh)
    bm.free()
    crt_obj = bpy.data.objects.new("VK_CRT_SCREEN", crt_mesh)
    col.objects.link(crt_obj)
    crt_obj.parent = root
    crt_obj.location = (crt_cx, crt_cy - 0.001, crt_cz)

    # Load 48-frame looping CRT pupil PNG sequence & shade with RGB phosphor triad shader!
    first_crt_png = spec.TEXTURES_2D_DIR / "crt_pupil_seq" / "crt_pupil_0001.png"
    crt_img = bpy.data.images.load(str(first_crt_png), check_existing=True)
    crt_img.source = "SEQUENCE"
    crt_mat = crt_shader.make_crt_screen_material(
        "MAT_VK_CRT_PHOSPHOR",
        crt_img,
        emission_strength=3.6,
        scanline_count=180.0,
        triad_count=240.0,
        glass_coat=0.92,
        glass_roughness=0.05,
        tint=(1.0, 0.98, 0.92),
    )
    # Configure Image Texture node for 48-frame cyclic sequence
    for node in crt_mat.node_tree.nodes:
        if node.type == "TEX_IMAGE":
            node.image_user.frame_duration = 48
            node.image_user.frame_start = 1
            node.image_user.frame_offset = 0
            node.image_user.use_cyclic = True
            node.image_user.use_auto_refresh = True
    crt_obj.data.materials.append(crt_mat)

    # ---- NVIDIA fitout/panels.py Live Instruments (Gauge + VFD + Toggles + Knobs + Lamps + BNC) ----
    # Empathy response waveform over 24s @ 4 Hz (97 samples): calm -> rising tension -> S03 spike
    rate_hz = 4.0
    n_samples = int(spec.DURATION_S * rate_hz) + 4
    empathy_vals = []
    vfd_vals = []
    for k in range(n_samples):
        t = k / rate_hz
        base = 24.0 + 7.5 * math.sin(t * 0.9) + 3.2 * math.sin(t * 2.7)
        # S03 spike between 12s and 18s (frames 289..432)
        spike = 56.0 * math.exp(-((t - 15.2) / 1.8) ** 2) + 22.0 * math.exp(-((t - 13.4) / 0.9) ** 2)
        val = max(5.0, min(98.0, base + spike))
        empathy_vals.append(val)
        vfd_vals.append(3.15 + (val / 100.0) * 1.95)

    # 52 mm Damped Analog Empathy Gauge (right-top of upper faceplate)
    panels.display(
        "gauge",
        (empathy_vals, rate_hz),
        at=(0.088, -0.080, 0.226),
        normal=(0, -1, 0),
        up=(0, 0, 1),
        parent=root,
        collection=col,
        name="VK_EMPATHY_GAUGE",
        lo=0.0,
        hi=100.0,
        unit="EMP",
        title="EMPATHY",
        zones=[(70.0, 100.0, (0.88, 0.18, 0.08))],
        face="dark",
        rim="chrome",
        glow=0.85,
        seen_m=0.45,
    )

    # Glowing VFD 4-digit digital readout right below gauge
    panels.display(
        "seg7",
        (vfd_vals, rate_hz),
        at=(0.088, -0.080, 0.166),
        normal=(0, -1, 0),
        up=(0, 0, 1),
        parent=root,
        collection=col,
        name="VK_VFD_READOUT",
        fmt="{:4.2f}",
        digits=4,
        tech="vfd",
        nits=680.0,
    )

    # Lower faceplate real physical controls (MIL-STD spacing)
    toggle_states = ["up", "up", "down", "up"]
    for i, tx in enumerate((-0.145, -0.110, -0.075, -0.040)):
        tg = panels.toggle(
            at=(tx, -0.140, 0.082),
            normal=(0, -1, 0),
            up=(0, 0, 1),
            parent=root,
            collection=col,
            name=f"VK_TOGGLE_{i+1}",
        )
        panels.set_state(tg, toggle_states[i], frame=1)

    for i, (kx, rot_a) in enumerate(((0.015, 35.0), (0.068, -48.0), (0.121, 18.0))):
        kn = panels.knob(
            at=(kx, -0.140, 0.076),
            normal=(0, -1, 0),
            up=(0, 0, 1),
            parent=root,
            collection=col,
            name=f"VK_KNOB_{i+1}",
        )
        kn.rotation_euler.y += math.radians(rot_a)

    # Indicator jewel lamps (green ready, amber scanning, red anomaly) — explicitly state='on' so they glow!
    panels.lamp("green", state="on", lens="dome", at=(-0.145, -0.140, 0.046), normal=(0, -1, 0), up=(0, 0, 1), parent=root, collection=col, name="VK_LAMP_PWR", nits=900.0)
    panels.lamp("amber", state="on", lens="dome", at=(-0.110, -0.140, 0.046), normal=(0, -1, 0), up=(0, 0, 1), parent=root, collection=col, name="VK_LAMP_SCAN", nits=1100.0)
    panels.lamp("red", state="on", lens="dome", at=(-0.075, -0.140, 0.046), normal=(0, -1, 0), up=(0, 0, 1), parent=root, collection=col, name="VK_LAMP_ALERT", nits=1250.0)

    # BNC coaxial sockets on lower-right corner
    bnc_xs = (0.158, 0.158)
    bnc_zs = (0.086, 0.050)
    for i, (bx, bz) in enumerate(zip(bnc_xs, bnc_zs)):
        panels.socket(style="bnc", at=(bx, -0.140, bz), normal=(0, -1, 0), up=(0, 0, 1), parent=root, collection=col, name=f"VK_BNC_{i+1}")

    # Riveted metal serial placard on top front rim
    panels.placard(
        ["VOIGHT-KAMPFF MK-09", "L.A.P.D. EMPATHY UNIT"],
        stamped={"SER": "VK-004417"},
        at=(0.0, -0.0795, 0.274),
        normal=(0, -1, 0),
        up=(0, 0, 1),
        parent=root,
        collection=col,
        name="VK_PLACARD",
        seen_m=0.45,
    )

    # Braided coaxial patch cable looping from BNC socket down onto the desk
    add_cable(
        "VK_COAX_CABLE_1",
        [
            (0.158, -0.155, 0.086),
            (0.195, -0.185, 0.055),
            (0.245, -0.150, 0.012),
            (0.275, -0.040, 0.008),
            (0.240, 0.105, 0.008),
            (0.180, 0.145, 0.055),
        ],
        0.0042,
        col,
        mat_rubber,
        parent=root,
    )

    # ---- Animated Breathing Black Leather Accordion Bellows (Left Flank of VK Machine) ----
    bellows_root = bpy.data.objects.new("VK_BELLOWS_ROOT", None)
    col.objects.link(bellows_root)
    bellows_root.parent = root
    bellows_root.location = (-0.214, 0.010, 0.088)

    # Mounting brass collar
    add_cyl("VK_BELLOWS_FLANGE_IN", 0.054, 0.014, (-0.007, 0.0, 0.0), col, mat_brass, rot_deg=(0, 90, 0), parent=bellows_root)

    # Accordion pleated leather mesh (7 sharp-creased folds extending along -X)
    bmesh_b = bmesh.new()
    n_pleats = 7
    n_seg = 24
    pleat_len = 0.018
    rings = []
    for k in range(n_pleats * 2 + 1):
        x = -0.014 - k * (pleat_len * 0.5)
        rad = 0.050 if (k % 2 == 1) else 0.036
        ring = []
        for s in range(n_seg):
            a = (s / n_seg) * 2.0 * math.pi
            # Slightly squarish-octagonal vintage bellows profile
            r_mod = rad * (1.0 + 0.05 * math.cos(4 * a))
            ring.append(bmesh_b.verts.new((x, r_mod * math.cos(a), r_mod * math.sin(a))))
        rings.append(ring)
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for s in range(n_seg):
            sn = (s + 1) % n_seg
            bmesh_b.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
    # Cap outer end
    bmesh_b.faces.new(rings[-1])
    bellows_mesh = bpy.data.meshes.new("VK_BELLOWS_LEATHER_Mesh")
    bmesh_b.to_mesh(bellows_mesh)
    bmesh_b.free()
    bellows_obj = bpy.data.objects.new("VK_BELLOWS_LEATHER", bellows_mesh)
    col.objects.link(bellows_obj)
    bellows_obj.parent = bellows_root
    bellows_obj.data.materials.append(mat_leather)

    # Brass outer end cap + breathing valve nozzle moving with bellows
    add_cyl("VK_BELLOWS_CAP_OUT", 0.044, 0.014, (-0.014 - n_pleats * pleat_len - 0.006, 0.0, 0.0), col, mat_brass, rot_deg=(0, 90, 0), parent=bellows_obj)
    add_cyl("VK_BELLOWS_VALVE", 0.012, 0.024, (-0.014 - n_pleats * pleat_len - 0.020, 0.0, 0.0), col, mat_steel, rot_deg=(0, 90, 0), parent=bellows_obj)

    # Animate eerie breathing expansion/contraction across all 576 frames (4.0s breath cycle, faster in S03!)
    for f in range(1, spec.TOTAL_FRAMES + 1, 12):
        t = (f - 1) / float(spec.FPS)
        # Deeper, slightly quicker breathing during S03 interrogation peak
        amp = 0.22 if (11.0 <= t <= 18.5) else 0.14
        sx = 1.0 + amp * math.sin(t * 2.0 * math.pi / 3.6)
        bellows_obj.scale = (sx, 1.0 - 0.06 * (sx - 1.0), 1.0 - 0.06 * (sx - 1.0))
        set_key_bezier(bellows_obj, "scale", f)

    # ---- Articulated Brass & Glass Optical Iris Scanner Arm (Top-Right of VK Machine) ----
    arm_base = bpy.data.objects.new("VK_IRIS_ARM_ROOT", None)
    col.objects.link(arm_base)
    arm_base.parent = root
    arm_base.location = (0.145, 0.065, 0.292)

    add_cyl("VK_ARM_TURRET", 0.024, 0.028, (0.0, 0.0, 0.014), col, mat_dark_alu, parent=arm_base)
    add_cyl("VK_ARM_POST", 0.010, 0.110, (0.0, 0.0, 0.072), col, mat_steel, parent=arm_base)
    add_cyl("VK_ARM_KNUCKLE", 0.016, 0.032, (0.0, 0.0, 0.128), col, mat_brass, rot_deg=(0, 90, 0), parent=arm_base)

    # Pivoting optical scanner barrel head (points forward-left / angled toward S03 viewer + testee)
    head_piv = bpy.data.objects.new("VK_IRIS_HEAD_PIVOT", None)
    col.objects.link(head_piv)
    head_piv.parent = arm_base
    head_piv.location = (0.0, 0.0, 0.128)
    head_piv.rotation_euler = (math.radians(-6.0), 0.0, math.radians(18.0))

    add_cyl("VK_SCANNER_ARM_EXT", 0.008, 0.135, (0.0, -0.068, 0.0), col, mat_brass, rot_deg=(90, 0, 0), parent=head_piv)
    add_cyl("VK_SCANNER_BODY", 0.028, 0.092, (0.0, -0.142, 0.0), col, mat_dark_alu, rot_deg=(90, 0, 0), parent=head_piv)
    add_cyl("VK_SCANNER_RING_BRASS", 0.0305, 0.016, (0.0, -0.172, 0.0), col, mat_brass, rot_deg=(90, 0, 0), parent=head_piv)
    add_cyl("VK_SCANNER_HOOD", 0.026, 0.024, (0.0, -0.194, 0.0), col, mat_bezel, rot_deg=(90, 0, 0), parent=head_piv)

    # Glass objective lens + subtle warm tungsten micro-target ring inside hood
    lens_obj = add_cyl("VK_SCANNER_LENS", 0.021, 0.005, (0.0, -0.186, 0.0), col, wear.material("glass"), rot_deg=(90, 0, 0), bevel_w=0.0, parent=head_piv)
    wear.on_clear(lens_obj, 0.35)

    # Subtle warm amber targeting filament ring around scanner lens
    em_ring = bpy.data.materials.new("MAT_VK_SCANNER_RING_LED")
    em_ring.use_nodes = True
    bsdf_r = em_ring.node_tree.nodes.get("Principled BSDF")
    bsdf_r.inputs["Base Color"].default_value = (0.08, 0.04, 0.01, 1.0)
    bsdf_r.inputs["Emission Color"].default_value = (1.0, 0.56, 0.16, 1.0)
    bsdf_r.inputs["Emission Strength"].default_value = 9.0
    add_cyl("VK_SCANNER_LED_RING", 0.012, 0.002, (0.0, -0.189, 0.0), col, em_ring, rot_deg=(90, 0, 0), bevel_w=0.0, parent=head_piv)

    # Subtle mechanical tracking motion on the optical iris scanner across S01-S04
    for f, yaw_d, pitch_d in [(1, 14.0, -4.0), (145, 22.0, -8.0), (289, 26.0, -10.0), (370, 19.0, -6.5), (433, 21.0, -7.0), (576, 16.0, -5.0)]:
        head_piv.rotation_euler = (math.radians(pitch_d), 0.0, math.radians(yaw_d))
        set_key_bezier(head_piv, "rotation_euler", f)

    return root, static_age_objs


# ------------------------------------------------------------------ Dual Silver-Foil Origami Tributes
def _make_foil_material(name: str, base_rgb: tuple[float, float, float], roughness: float = 0.24) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*base_rgb, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.94
    bsdf.inputs["Roughness"].default_value = roughness

    # Micro-crinkled aluminium foil bump
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 48.0
    n1.inputs["Detail"].default_value = 5.0
    n1.inputs["Roughness"].default_value = 0.65
    nt.links.new(tc.outputs["Object"], n1.inputs["Vector"])

    n2 = nt.nodes.new("ShaderNodeTexVoronoi")
    n2.feature = "F1"
    n2.inputs["Scale"].default_value = 26.0
    nt.links.new(tc.outputs["Object"], n2.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMath")
    mix.operation = "MULTIPLY_ADD"
    mix.inputs[1].default_value = 0.55
    nt.links.new(n1.outputs["Fac"], mix.inputs[0])
    nt.links.new(n2.outputs["Distance"], mix.inputs[2])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.16
    bump.inputs["Distance"].default_value = 0.0012
    nt.links.new(mix.outputs["Value"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # Slight roughness variation across creases
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = max(0.12, roughness - 0.07)
    mr.inputs["To Max"].default_value = min(0.45, roughness + 0.09)
    nt.links.new(n1.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m


def _create_faceted_part(bm: bmesh.types.BMesh, verts_coords: list[tuple[float, float, float]], faces_idx: list[tuple[int, ...]]) -> None:
    vs = [bm.verts.new(c) for c in verts_coords]
    for f in faces_idx:
        try:
            bm.faces.new([vs[i] for i in f])
        except ValueError:
            pass


def build_origami_unicorn(col: bpy.types.Collection, pos: tuple[float, float, float], yaw_deg: float = -32.0) -> bpy.types.Object:
    """Crisp faceted silver-foil Gaff Origami Unicorn (~9.2 cm tall, grounded at Z = pos[2])."""
    bm = bmesh.new()

    def prism(p0, p1, w0, h0, w1, h1):
        d = Vector(p1) - Vector(p0)
        up = Vector((0, 0, 1))
        if abs(d.normalized().dot(up)) > 0.95:
            up = Vector((1, 0, 0))
        side = d.cross(up).normalized()
        u = side.cross(d).normalized()
        c0 = [
            Vector(p0) + side * w0 - u * h0,
            Vector(p0) - side * w0 - u * h0,
            Vector(p0) - side * w0 + u * h0,
            Vector(p0) + side * w0 + u * h0,
        ]
        c1 = [
            Vector(p1) + side * w1 - u * h1,
            Vector(p1) - side * w1 - u * h1,
            Vector(p1) - side * w1 + u * h1,
            Vector(p1) + side * w1 + u * h1,
        ]
        vs = [bm.verts.new(p) for p in c0 + c1]
        for i in range(4):
            ni = (i + 1) % 4
            bm.faces.new((vs[i], vs[ni], vs[4 + ni], vs[4 + i]))
        bm.faces.new((vs[3], vs[2], vs[1], vs[0]))
        bm.faces.new((vs[4], vs[5], vs[6], vs[7]))

    # Torso (faceted folded diamond body)
    prism((-0.026, 0.0, 0.038), (0.024, 0.0, 0.044), 0.011, 0.014, 0.013, 0.016)
    # 4 crisp triangular folded legs reaching Z = 0.000
    prism((0.018, 0.008, 0.040), (0.025, 0.011, 0.000), 0.006, 0.005, 0.002, 0.002)
    prism((0.018, -0.008, 0.040), (0.022, -0.011, 0.000), 0.006, 0.005, 0.002, 0.002)
    prism((-0.020, 0.008, 0.036), (-0.028, 0.011, 0.000), 0.006, 0.005, 0.002, 0.002)
    prism((-0.020, -0.008, 0.036), (-0.025, -0.011, 0.000), 0.006, 0.005, 0.002, 0.002)
    # Erect folded neck
    prism((0.019, 0.0, 0.046), (0.033, 0.0, 0.078), 0.009, 0.011, 0.006, 0.007)
    # Angular folded head / muzzle
    prism((0.030, 0.0, 0.076), (0.052, 0.0, 0.068), 0.007, 0.008, 0.0025, 0.003)
    # Iconic sharp folded unicorn horn pointing forward-up
    prism((0.035, 0.0, 0.079), (0.059, 0.0, 0.095), 0.0032, 0.0032, 0.0004, 0.0004)
    # Twin folded ears
    prism((0.027, 0.005, 0.078), (0.023, 0.009, 0.088), 0.003, 0.002, 0.0005, 0.0005)
    prism((0.027, -0.005, 0.078), (0.023, -0.009, 0.088), 0.003, 0.002, 0.0005, 0.0005)
    # Crisp swept folded tail
    prism((-0.025, 0.0, 0.042), (-0.048, 0.0, 0.026), 0.005, 0.006, 0.0012, 0.0015)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("ORIGAMI_UNICORN_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = False  # razor-crisp origami facets!

    obj = bpy.data.objects.new("ORIGAMI_UNICORN", mesh)
    col.objects.link(obj)
    obj.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    obj.location = (pos[0], pos[1], pos[2])
    bpy.context.view_layer.update()
    mins, _ = world_bounds([obj])
    obj.location.z += pos[2] - mins.z
    obj.data.materials.append(_make_foil_material("MAT_ORIGAMI_UNICORN_FOIL", (0.86, 0.88, 0.92), roughness=0.22))
    return obj


def build_origami_sheep(col: bpy.types.Collection, pos: tuple[float, float, float], yaw_deg: float = -128.0) -> bpy.types.Object:
    """Tiny companion silver-champagne foil Origami Electric Sheep (~5.4 cm tall, grounded at Z = pos[2])."""
    bm = bmesh.new()

    def prism(p0, p1, w0, h0, w1, h1):
        d = Vector(p1) - Vector(p0)
        up = Vector((0, 0, 1))
        if abs(d.normalized().dot(up)) > 0.95:
            up = Vector((1, 0, 0))
        side = d.cross(up).normalized()
        u = side.cross(d).normalized()
        c0 = [
            Vector(p0) + side * w0 - u * h0,
            Vector(p0) - side * w0 - u * h0,
            Vector(p0) - side * w0 + u * h0,
            Vector(p0) + side * w0 + u * h0,
        ]
        c1 = [
            Vector(p1) + side * w1 - u * h1,
            Vector(p1) - side * w1 - u * h1,
            Vector(p1) - side * w1 + u * h1,
            Vector(p1) + side * w1 + u * h1,
        ]
        vs = [bm.verts.new(p) for p in c0 + c1]
        for i in range(4):
            ni = (i + 1) % 4
            bm.faces.new((vs[i], vs[ni], vs[4 + ni], vs[4 + i]))
        bm.faces.new((vs[3], vs[2], vs[1], vs[0]))
        bm.faces.new((vs[4], vs[5], vs[6], vs[7]))

    # Plump diamond-faceted origami wool body (3 overlapping diamond pleats)
    prism((-0.022, 0.0, 0.028), (0.018, 0.0, 0.030), 0.014, 0.015, 0.016, 0.017)
    prism((-0.012, 0.0, 0.034), (0.010, 0.0, 0.035), 0.017, 0.015, 0.015, 0.015)
    # 4 short sturdy folded sheep legs touching Z = 0
    for lx, ly in ((0.012, 0.009), (0.012, -0.009), (-0.015, 0.009), (-0.015, -0.009)):
        prism((lx, ly, 0.024), (lx * 1.1, ly * 1.1, 0.000), 0.0042, 0.0042, 0.0018, 0.0018)
    # Folded sheep head tilted gently downward-forward (grazing/curious silhouette)
    prism((0.015, 0.0, 0.036), (0.034, 0.0, 0.032), 0.009, 0.0095, 0.0045, 0.005)
    # Twin folded drooping origami sheep ears (instant sheep silhouette!)
    prism((0.019, 0.008, 0.039), (0.016, 0.019, 0.030), 0.0038, 0.0022, 0.0012, 0.0010)
    prism((0.019, -0.008, 0.039), (0.016, -0.019, 0.030), 0.0038, 0.0022, 0.0012, 0.0010)
    # Little curled paper tail
    prism((-0.021, 0.0, 0.030), (-0.031, 0.0, 0.023), 0.005, 0.005, 0.0018, 0.0018)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("ORIGAMI_SHEEP_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = False

    obj = bpy.data.objects.new("ORIGAMI_SHEEP", mesh)
    col.objects.link(obj)
    obj.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    obj.location = (pos[0], pos[1], pos[2])
    bpy.context.view_layer.update()
    mins, _ = world_bounds([obj])
    obj.location.z += pos[2] - mins.z
    # Slightly warmer champagne-silver foil so the sheep & unicorn pair has subtle tonal contrast
    obj.data.materials.append(_make_foil_material("MAT_ORIGAMI_SHEEP_FOIL", (0.90, 0.84, 0.74), roughness=0.25))
    return obj


# ------------------------------------------------------------------ Dossier, Ashtray, Coffee & Wall Props
def build_desk_and_wall_props(col: bpy.types.Collection, desk_z: float) -> list[bpy.types.Object]:
    """Build multilingual aged dossiers, ashtray + glowing cigarette, coffee mug, pen, wall calendar & enamel sign."""
    age_targets: list[bpy.types.Object] = []

    # 1. Subdivided gently curled paper dossier sheets on desk
    def make_paper_sheet(name: str, img_path: Path, size_xy: tuple[float, float], pos: tuple[float, float, float], yaw_deg: float, curl: float):
        mesh = bpy.data.meshes.new(name + "_Mesh")
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=10, y_segments=14, size=1.0)
        uv = bm.loops.layers.uv.new("UVMap")
        for v in bm.verts:
            u = 0.5 + 0.5 * v.co.x
            vv = 0.5 + 0.5 * v.co.y
            # Subtle lifted corner curl so raking lamp light casts a 3 mm realistic shadow
            lift = curl * max(0.0, u - 0.55) ** 2 * max(0.0, 0.45 - vv) ** 2 * 18.0
            ripple = 0.0006 * math.sin(u * 5.2 + vv * 3.1)
            v.co = Vector((v.co.x * size_xy[0] * 0.5, v.co.y * size_xy[1] * 0.5, lift + ripple))
        for f in bm.faces:
            f.smooth = True
            for l in f.loops:
                l[uv].uv = (0.5 + l.vert.co.x / size_xy[0], 0.5 + l.vert.co.y / size_xy[1])
        bm.to_mesh(mesh)
        bm.free()
        ob = bpy.data.objects.new(name, mesh)
        col.objects.link(ob)
        ob.location = pos
        ob.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        ob.data.materials.append(make_image_card_material(f"MAT_{name}", img_path, roughness=0.84))
        return ob

    # Secondary transcript underneath, slightly skewed
    make_paper_sheet("DOSSIER_NOTES", spec.TEXTURES_2D_DIR / "dossier_page_notes.png", (0.215, 0.295), (0.43, 0.36, desk_z + 0.0012), -24.0, 0.004)
    # Main LAPD NEXUS-6 / ELECTRIC SHEEP dossier on top
    make_paper_sheet("DOSSIER_MAIN", spec.TEXTURES_2D_DIR / "dossier_page_main.png", (0.220, 0.308), (0.31, 0.33, desk_z + 0.0032), -9.0, 0.007)

    # 2. Heavy smoked-amber glass ashtray + ash mound + lit cigarette with glowing ember
    ax, ay = spec.ASHTRAY_POS[0], spec.ASHTRAY_POS[1]
    mat_amber_glass = bpy.data.materials.new("MAT_ASHTRAY_AMBER_GLASS")
    mat_amber_glass.use_nodes = True
    bsdf_g = mat_amber_glass.node_tree.nodes.get("Principled BSDF")
    bsdf_g.inputs["Base Color"].default_value = (0.42, 0.22, 0.06, 1.0)
    bsdf_g.inputs["Roughness"].default_value = 0.09
    bsdf_g.inputs["Transmission Weight"].default_value = 0.88
    bsdf_g.inputs["IOR"].default_value = 1.52

    bm_a = bmesh.new()
    # Lathe heavy round glass ashtray with recessed bowl
    prof = [(0.0, 0.0), (0.044, 0.0), (0.050, 0.024), (0.046, 0.028), (0.039, 0.028), (0.036, 0.009), (0.0, 0.008)]
    segs = 32
    rings = []
    for r, z in prof:
        if r < 1e-4:
            rings.append([bm_a.verts.new((0.0, 0.0, z))])
        else:
            rings.append([bm_a.verts.new((r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), z)) for i in range(segs)])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        if len(r0) == 1:
            for i in range(segs):
                bm_a.faces.new((r0[0], r1[(i + 1) % segs], r1[i]))
        elif len(r1) == 1:
            for i in range(segs):
                bm_a.faces.new((r0[i], r0[(i + 1) % segs], r1[0]))
        else:
            for i in range(segs):
                ni = (i + 1) % segs
                bm_a.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bmesh.ops.recalc_face_normals(bm_a, faces=bm_a.faces)
    am = bpy.data.meshes.new("ASHTRAY_Mesh")
    bm_a.to_mesh(am)
    bm_a.free()
    for p in am.polygons:
        p.use_smooth = True
    ashtray = bpy.data.objects.new("PROP_ASHTRAY", am)
    col.objects.link(ashtray)
    ashtray.location = (ax, ay, desk_z)
    ashtray.data.materials.append(mat_amber_glass)

    # Lit cigarette resting across ashtray rim, ember positioned at CIGARETTE_TIP_POS
    mat_filter = bpy.data.materials.new("MAT_CIG_FILTER")
    mat_filter.use_nodes = True
    mat_filter.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.64, 0.40, 0.16, 1.0)
    mat_filter.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.85

    mat_paper = bpy.data.materials.new("MAT_CIG_PAPER")
    mat_paper.use_nodes = True
    mat_paper.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.86, 0.84, 0.78, 1.0)
    mat_paper.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.88

    mat_ember = bpy.data.materials.new("MAT_CIG_EMBER")
    mat_ember.use_nodes = True
    be = mat_ember.node_tree.nodes["Principled BSDF"]
    be.inputs["Base Color"].default_value = (0.06, 0.05, 0.05, 1.0)
    be.inputs["Emission Color"].default_value = (1.0, 0.24, 0.03, 1.0)
    be.inputs["Emission Strength"].default_value = 14.0
    # Subtle ember glow pulse
    for f in range(1, spec.TOTAL_FRAMES + 1, 18):
        t = f / float(spec.FPS)
        be.inputs["Emission Strength"].default_value = 11.5 + 4.5 * math.sin(t * 1.4) ** 2
        set_key_bezier(be.inputs["Emission Strength"], "default_value", f)

    cig_root = bpy.data.objects.new("PROP_CIGARETTE", None)
    col.objects.link(cig_root)
    cig_root.location = (ax + 0.020, ay + 0.015, desk_z + 0.029)
    cig_root.rotation_euler = (math.radians(-8.0), math.radians(82.0), math.radians(-145.0))
    add_cyl("CIG_FILTER", 0.0041, 0.022, (0.0, 0.0, -0.028), col, mat_filter, verts=16, bevel_w=0.0, parent=cig_root)
    add_cyl("CIG_BODY", 0.0040, 0.044, (0.0, 0.0, 0.005), col, mat_paper, verts=16, bevel_w=0.0, parent=cig_root)
    ember_obj = add_cyl("CIG_EMBER", 0.0039, 0.007, (0.0, 0.0, 0.0305), col, mat_ember, verts=16, bevel_w=0.0, parent=cig_root)
    bpy.context.view_layer.update()
    ember_world = ember_obj.matrix_world.translation.copy()

    # 3. Scratched enamel coffee mug + glossy dark coffee meniscus (left-front desk)
    mat_enamel = wear.material("enamel", color=(0.76, 0.72, 0.62))
    mug_x, mug_y = -0.62, 0.14
    bm_m = bmesh.new()
    mprof = [(0.0, 0.0), (0.040, 0.0), (0.042, 0.094), (0.038, 0.094), (0.036, 0.008), (0.0, 0.008)]
    mrings = []
    for r, z in mprof:
        if r < 1e-4:
            mrings.append([bm_m.verts.new((0.0, 0.0, z))])
        else:
            mrings.append([bm_m.verts.new((r * math.cos(2 * math.pi * i / 28), r * math.sin(2 * math.pi * i / 28), z)) for i in range(28)])
    for k in range(len(mrings) - 1):
        r0, r1 = mrings[k], mrings[k + 1]
        if len(r0) == 1:
            for i in range(28):
                bm_m.faces.new((r0[0], r1[(i + 1) % 28], r1[i]))
        elif len(r1) == 1:
            for i in range(28):
                bm_m.faces.new((r0[i], r0[(i + 1) % 28], r1[0]))
        else:
            for i in range(28):
                ni = (i + 1) % 28
                bm_m.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    bmesh.ops.recalc_face_normals(bm_m, faces=bm_m.faces)
    mm = bpy.data.meshes.new("PROP_COFFEE_MUG_Mesh")
    bm_m.to_mesh(mm)
    bm_m.free()
    for p in mm.polygons:
        p.use_smooth = True
    mug = bpy.data.objects.new("PROP_COFFEE_MUG", mm)
    col.objects.link(mug)
    mug.location = (mug_x, mug_y, desk_z)
    mug.data.materials.append(mat_enamel)
    age_targets.append(mug)
    # Dark glossy coffee inside mug
    mat_coffee = bpy.data.materials.new("MAT_DARK_COFFEE")
    mat_coffee.use_nodes = True
    bc = mat_coffee.node_tree.nodes["Principled BSDF"]
    bc.inputs["Base Color"].default_value = (0.018, 0.008, 0.003, 1.0)
    bc.inputs["Roughness"].default_value = 0.03
    bc.inputs["Coat Weight"].default_value = 1.0
    add_cyl("PROP_COFFEE_LIQUID", 0.0365, 0.004, (mug_x, mug_y, desk_z + 0.068), col, mat_coffee, verts=28, bevel_w=0.0)
    # Mug handle loop
    add_cable("PROP_MUG_HANDLE", [(mug_x + 0.039, mug_y, desk_z + 0.074), (mug_x + 0.065, mug_y, desk_z + 0.065), (mug_x + 0.064, mug_y, desk_z + 0.028), (mug_x + 0.039, mug_y, desk_z + 0.022)], 0.0055, col, mat_enamel)

    # 4. Metal fountain pen resting diagonally beside dossier
    mat_pen = wear.material("anodised", color="black", finish="machined")
    mat_clip = wear.material("steel", finish="brushed")
    add_cyl("PROP_PEN_BODY", 0.0055, 0.142, (0.14, 0.14, desk_z + 0.0055), col, mat_pen, rot_deg=(0, 90, 26), verts=16, bevel_w=0.001)
    add_cyl("PROP_PEN_RING", 0.0059, 0.008, (0.15, 0.145, desk_z + 0.0055), col, mat_clip, rot_deg=(0, 90, 26), verts=16, bevel_w=0.0)

    # 5. Wall Props: Retro 2049 Multilingual Calendar (East-North wall) & NO SMOKING Enamel Plate (North-Left wall)
    # Wall calendar on North wall right of window (X = +1.76, Y = 2.085, Z = 1.62)
    cal_mesh = bpy.data.meshes.new("PROP_WALL_CALENDAR_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=6, y_segments=8, size=1.0)
    uv = bm.loops.layers.uv.new("UVMap")
    cw, ch = 0.36, 0.50
    for v in bm.verts:
        # Gentle bottom curl away from wall (-Y)
        u = 0.5 + 0.5 * v.co.x
        vv = 0.5 + 0.5 * v.co.y
        curl_y = -0.014 * max(0.0, 0.35 - vv) ** 2 * 10.0
        v.co = Vector((v.co.x * cw * 0.5, curl_y, v.co.y * ch * 0.5))
    for f in bm.faces:
        f.smooth = True
        for l in f.loops:
            l[uv].uv = (0.5 + l.vert.co.x / cw, 0.5 + l.vert.co.z / ch)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.faces[0].normal.y > 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(cal_mesh)
    bm.free()
    cal_obj = bpy.data.objects.new("PROP_WALL_CALENDAR", cal_mesh)
    col.objects.link(cal_obj)
    cal_obj.location = (1.72, spec.WINDOW_Y - 0.012, 1.66)
    cal_obj.rotation_euler = (0.0, math.radians(-1.8), 0.0)  # slight imperfect hang!
    cal_obj.data.materials.append(make_image_card_material("MAT_WALL_CALENDAR", spec.TEXTURES_2D_DIR / "wall_calendar_2049.png", roughness=0.78))

    # Aged Enamel "NO SMOKING / 嚴禁吸煙 / 禁煙" plate on North wall left of window (X = -1.72, Y = 2.088, Z = 1.72)
    sign_plate = add_box("PROP_ENAMEL_SIGN_BACK", (0.44, 0.008, 0.22), (-1.72, spec.WINDOW_Y - 0.008, 1.74), col, wear.material("steel", finish="brushed"), bevel_w=0.0015)
    sm = bpy.data.meshes.new("PROP_ENAMEL_SIGN_FACE_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0)
    uv = bm.loops.layers.uv.new("UVMap")
    for v in bm.verts:
        v.co = Vector((v.co.x * 0.216, 0.0, v.co.y * 0.108))
    for f in bm.faces:
        for l in f.loops:
            l[uv].uv = (0.5 + l.vert.co.x / 0.432, 0.5 + l.vert.co.z / 0.216)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.faces[0].normal.y > 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(sm)
    bm.free()
    sign_face = bpy.data.objects.new("PROP_ENAMEL_SIGN_FACE", sm)
    col.objects.link(sign_face)
    sign_face.location = (-1.72, spec.WINDOW_Y - 0.013, 1.74)
    sign_face.data.materials.append(make_image_card_material("MAT_ENAMEL_NOSMOKE", spec.TEXTURES_2D_DIR / "enamel_sign_nosmoke.png", roughness=0.28, coat=0.55))
    for sx in (-1.91, -1.53):
        for sz in (1.65, 1.83):
            parts.screw(at=(sx, spec.WINDOW_Y - 0.0135, sz), normal=(0, -1, 0), collection=col)

    # Save exact ember world position onto scene for smoke placement
    bpy.context.scene["vk_ember_world"] = tuple(ember_world)
    return age_targets


# ------------------------------------------------------------------ OpenVDB Smoke & Bounded Room Haze
def build_smoke_and_haze(col: bpy.types.Collection) -> None:
    """Load the 72-frame cyclic curling OpenVDB cigarette smoke plume + bounded room dust haze."""
    ember_pos = tuple(bpy.context.scene.get("vk_ember_world", spec.CIGARETTE_TIP_POS))
    first_vdb = spec.SMOKE_VDB_DIR / "smoke_0001.vdb"
    if not first_vdb.is_file():
        raise FileNotFoundError(f"Missing OpenVDB smoke cache: {first_vdb}")

    vdata = bpy.data.volumes.new("FX_CIG_SMOKE_Data")
    vdata.filepath = str(first_vdb)
    vdata.is_sequence = True
    vdata.frame_duration = 72
    vdata.frame_start = 1
    vdata.frame_offset = 0
    if hasattr(vdata, "sequence_mode"):
        vdata.sequence_mode = "REPEAT"

    vobj = bpy.data.objects.new("FX_CIG_SMOKE", vdata)
    col.objects.link(vobj)
    vobj.location = (ember_pos[0], ember_pos[1], ember_pos[2] + 0.002)

    m_smoke = bpy.data.materials.new("MAT_CIG_SMOKE_VOL")
    m_smoke.use_nodes = True
    nt = m_smoke.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    pv = nt.nodes.new("ShaderNodeVolumePrincipled")
    pv.inputs["Color"].default_value = (0.76, 0.80, 0.85, 1.0)  # authentic cool-blue backlit smoke
    pv.inputs["Density"].default_value = 0.82
    pv.inputs["Density Attribute"].default_value = "density"
    pv.inputs["Anisotropy"].default_value = 0.45
    nt.links.new(pv.outputs["Volume"], out.inputs["Volume"])
    vobj.data.materials.append(m_smoke)

    # Bounded subtle room dust haze (strictly inside room so exterior neon isn't killed)
    haze = add_box("FX_ROOM_HAZE", (spec.ROOM_W - 0.16, spec.ROOM_D - 0.16, spec.ROOM_H - 0.12), (0.0, 0.0, spec.ROOM_H * 0.5), col, bevel_w=0.0)
    m_haze = bpy.data.materials.new("MAT_ROOM_HAZE_VOL")
    m_haze.use_nodes = True
    nt = m_haze.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vs = nt.nodes.new("ShaderNodeVolumeScatter")
    vs.inputs["Color"].default_value = (0.86, 0.84, 0.80, 1.0)
    vs.inputs["Density"].default_value = 0.014
    vs.inputs["Anisotropy"].default_value = 0.62
    nt.links.new(vs.outputs["Volume"], out.inputs["Volume"])
    haze.data.materials.append(m_haze)


# ------------------------------------------------------------------ Lighting, Cameras & Compositor
def build_lighting_and_world(col: bpy.types.Collection, lamp_root: bpy.types.Object) -> None:
    """Strictly 3 motivated cinema light sources: swinging 3200K hanging lamp, window rain-neon spill, and CRT bounce."""
    # World: Poly Haven rooftop_night_2k.hdr at dark nocturnal strength (no infinite world volume!)
    world = bpy.data.worlds.get("World") or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.22
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    hdri_p = spec.ASSETS_POLYHAVEN / "hdri" / "rooftop_night_2k.hdr"
    env.image = bpy.data.images.load(str(hdri_p), check_existing=True)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(42.0))
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # 1. Primary Key: Warm 3200K tungsten spotlight inside the real hanging enamel lamp shade (sways with lamp!)
    key_data = bpy.data.lights.new("LIGHT_TUNGSTEN_KEY", "SPOT")
    key_data.energy = 155.0
    key_data.color = (1.0, 0.74, 0.44)  # rich 3200K warm tungsten
    key_data.spot_size = math.radians(74.0)
    key_data.spot_blend = 0.58
    key_data.shadow_soft_size = 0.065
    key_obj = bpy.data.objects.new("LIGHT_TUNGSTEN_KEY", key_data)
    col.objects.link(key_obj)
    key_obj.parent = lamp_root
    # Place inside lower bell of the hanging lamp (lamp hangs from Z=3.0 down ~1.12m)
    key_obj.location = (0.0, 0.0, -1.04)
    key_obj.rotation_euler = (0.0, 0.0, 0.0)

    # Subtle glowing tungsten filament core point light right inside the bulb so the enamel shade interior glows warmly
    bulb_data = bpy.data.lights.new("LIGHT_TUNGSTEN_BULB_GLOW", "POINT")
    bulb_data.energy = 12.0
    bulb_data.color = (1.0, 0.70, 0.36)
    bulb_data.shadow_soft_size = 0.035
    bulb_obj = bpy.data.objects.new("LIGHT_TUNGSTEN_BULB_GLOW", bulb_data)
    col.objects.link(bulb_obj)
    bulb_obj.parent = lamp_root
    bulb_obj.location = (0.0, 0.0, -0.96)

    # 2. Motivated Exterior Cool Cyan-Teal Neon / Rain Sky Window Spill (outside window shining in through rain glass)
    win_cool = bpy.data.lights.new("LIGHT_WINDOW_NEON_COOL", "AREA")
    win_cool.shape = "RECTANGLE"
    win_cool.size = 2.2
    win_cool.size_y = 1.35
    win_cool.energy = 95.0
    win_cool.color = (0.28, 0.78, 0.96)
    win_cool.spread = math.radians(82.0)
    wc_obj = bpy.data.objects.new("LIGHT_WINDOW_NEON_COOL", win_cool)
    col.objects.link(wc_obj)
    wc_obj.location = (-0.55, spec.WINDOW_Y + 0.95, 1.82)
    wc_obj.rotation_euler = (math.radians(78.0), 0.0, math.radians(-12.0))

    # Secondary warm amber street-sign rim spill from right side of window (subtle counter-color for noir depth)
    win_warm = bpy.data.lights.new("LIGHT_WINDOW_NEON_AMBER", "AREA")
    win_warm.shape = "RECTANGLE"
    win_warm.size = 1.1
    win_warm.size_y = 1.3
    win_warm.energy = 42.0
    win_warm.color = (1.0, 0.44, 0.16)
    win_warm.spread = math.radians(72.0)
    ww_obj = bpy.data.objects.new("LIGHT_WINDOW_NEON_AMBER", win_warm)
    col.objects.link(ww_obj)
    ww_obj.location = (0.95, spec.WINDOW_Y + 1.05, 1.72)
    ww_obj.rotation_euler = (math.radians(82.0), 0.0, math.radians(18.0))

    # 3. Overhead subtle fan-shadow raking light (above ceiling fan blades so rotating blades cast moving noir shadows on back wall!)
    fan_spot = bpy.data.lights.new("LIGHT_FAN_SHADOW_RAKE", "SPOT")
    fan_spot.energy = 48.0
    fan_spot.color = (0.94, 0.76, 0.56)
    fan_spot.spot_size = math.radians(110.0)
    fan_spot.spot_blend = 0.45
    fan_spot.shadow_soft_size = 0.025  # crisp fan blade shadow edges!
    fs_obj = bpy.data.objects.new("LIGHT_FAN_SHADOW_RAKE", fan_spot)
    col.objects.link(fs_obj)
    fs_obj.location = (-0.18, 1.08, spec.ROOM_H - 0.06)
    fs_obj.rotation_euler = (math.radians(14.0), 0.0, 0.0)


def build_cameras_and_timeline(col: bpy.types.Collection) -> list[bpy.types.Object]:
    """Create 4 slow prime-lens cinema cameras (f/2.8-f/4.5) with smooth linear motion, rack focus & subtle sway."""
    scene = bpy.context.scene
    scene.timeline_markers.clear()
    cams: list[bpy.types.Object] = []

    for shot in spec.SHOTS:
        cam_data = bpy.data.cameras.new(f"CAM_{shot.sid}")
        cam_data.lens = shot.lens_mm
        cam_data.sensor_width = 36.0
        cam_data.clip_start = 0.05
        cam_data.clip_end = 120.0
        cam_data.dof.use_dof = True
        cam_data.dof.aperture_fstop = shot.fstop
        cam_data.dof.aperture_blades = 7
        cam_data.dof.focus_distance = shot.focus_start_m

        cam_obj = bpy.data.objects.new(f"CAM_{shot.sid}", cam_data)
        col.objects.link(cam_obj)

        # Target empty so camera tracks smoothly without gimbal drift
        tgt = bpy.data.objects.new(f"TGT_{shot.sid}", None)
        tgt.empty_display_size = 0.08
        col.objects.link(tgt)

        con = cam_obj.constraints.new("TRACK_TO")
        con.target = tgt
        con.track_axis = "TRACK_NEGATIVE_Z"
        con.up_axis = "UP_Y"

        # Linear move from start to end of shot (plus 1-frame handles)
        cam_obj.location = shot.cam_start
        set_key_linear(cam_obj, "location", shot.frame_start)
        cam_obj.location = shot.cam_end
        set_key_linear(cam_obj, "location", shot.frame_end)

        tgt.location = shot.target_start
        set_key_linear(tgt, "location", shot.frame_start)
        tgt.location = shot.target_end
        set_key_linear(tgt, "location", shot.frame_end)

        # Smooth focus pull (especially S04 rack focus from origami to rain window!)
        if shot.sid == "S04":
            # Hold sharp on origami Unicorn+Sheep for first 2.0s, then rack focus gracefully to rain window
            f_hold = shot.frame_start + 48
            set_key_bezier(cam_data.dof, "focus_distance", shot.frame_start, shot.focus_start_m)
            set_key_bezier(cam_data.dof, "focus_distance", f_hold, shot.focus_start_m)
            set_key_bezier(cam_data.dof, "focus_distance", shot.frame_end, shot.focus_end_m)
        else:
            set_key_linear(cam_data.dof, "focus_distance", shot.frame_start, shot.focus_start_m)
            set_key_linear(cam_data.dof, "focus_distance", shot.frame_end, shot.focus_end_m)

        # Bind timeline marker to switch camera cleanly at shot boundary
        mk = scene.timeline_markers.new(f"{shot.sid}_CUT", frame=shot.frame_start)
        mk.camera = cam_obj
        cams.append(cam_obj)

    scene.camera = cams[0]
    return cams


def setup_render_and_compositor() -> None:
    """Configure Cycles AgX + Blender 4.3/4.5 safe CPU film compositor (warm Halation + subtle chromatic + vignette)."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 128
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 12
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 16
    scene.cycles.volume_bounces = 2
    scene.cycles.sample_clamp_direct = 14.0
    scene.cycles.sample_clamp_indirect = 7.0
    scene.cycles.use_persistent_data = True

    scene.render.resolution_x = spec.RES_X
    scene.render.resolution_y = spec.RES_Y
    scene.render.resolution_percentage = 100
    scene.render.fps = spec.FPS
    scene.frame_start = 1
    scene.frame_end = spec.TOTAL_FRAMES
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = spec.SHUTTER_FRAMES
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"

    # AgX Film Color Management
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.20
    scene.view_settings.gamma = 1.0

    # Blender 4.3 & 4.5 safe CPU film compositor (NEVER GPU in headless!)
    scene.use_nodes = True
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"
    nt = scene.node_tree
    nt.nodes.clear()

    rl = nt.nodes.new("CompositorNodeRLayers")
    out = nt.nodes.new("CompositorNodeComposite")

    # 1. Subtle warm 35mm Halation bloom around tungsten & neon highlights
    glare = nt.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    glare.threshold = 1.65
    glare.size = 7
    glare.mix = -0.80  # subtle, filmic halo
    nt.links.new(rl.outputs["Image"], glare.inputs["Image"])

    # 2. Delicate cinema lens dispersion / micro chromatic aberration
    ld = nt.nodes.new("CompositorNodeLensdist")
    ld.use_fit = True
    for k, val in (("Distortion", -0.004), ("Distort", -0.004), ("Dispersion", 0.0045)):
        if k in ld.inputs:
            ld.inputs[k].default_value = val
    nt.links.new(glare.outputs["Image"], ld.inputs["Image"])

    # 3. Gentle optical lens vignette (elliptical mask blurred)
    emask = nt.nodes.new("CompositorNodeEllipseMask")
    emask.width = 0.92
    emask.height = 0.90
    eb = nt.nodes.new("CompositorNodeBlur")
    eb.filter_type = "FAST_GAUSS"
    eb.use_relative = True
    eb.factor_x = 24.0
    eb.factor_y = 24.0
    nt.links.new(emask.outputs["Mask"], eb.inputs["Image"])

    vmix = nt.nodes.new("CompositorNodeMixRGB")
    vmix.blend_type = "MULTIPLY"
    vmix.inputs["Fac"].default_value = 0.34
    nt.links.new(ld.outputs["Image"], vmix.inputs[1])
    nt.links.new(eb.outputs["Image"], vmix.inputs[2])

    nt.links.new(vmix.outputs["Image"], out.inputs["Image"])


# ------------------------------------------------------------------ Main Assembly
def build_scene(skip_wet: bool = False) -> Path:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _configure_panel_fonts()
    setup_render_and_compositor()

    col_room = ensure_collection("01_ROOM_ARCH")
    col_ext = ensure_collection("02_EXTERIOR_NEON")
    col_furn = ensure_collection("03_FURNITURE_SCAN")
    col_hero = ensure_collection("04_VOIGHT_KAMPFF_HERO")
    col_props = ensure_collection("05_TRIBUTES_AND_PROPS")
    col_fx = ensure_collection("06_FX_RAIN_SMOKE_HAZE")
    col_lights = ensure_collection("07_LIGHTS")
    col_cams = ensure_collection("08_CAMERAS")

    # 1. Room Architecture + Glass Pane + Distant Rain City Bokeh
    glass_pane, frame_objs = build_room_architecture(col_room)
    build_outside_rain_city_bokeh(col_ext)

    # 2. Import Real-Scanned Poly Haven 2K Furniture & Overhead Fixtures
    desk_root, desk_min, desk_max = import_polyhaven_gltf(
        "FURN_METAL_DESK", "metal_office_desk", col_furn,
        target_xy=(spec.DESK_CENTER[0], spec.DESK_CENTER[1]), target_z=0.0, yaw_deg=0.0, scale=1.0, align_z="bottom"
    )
    desk_z = float(desk_max.z)
    print(f"GROUNDED_DESK: top_z={desk_z:.4f}m bounds=({desk_min.x:.2f}..{desk_max.x:.2f}, {desk_min.y:.2f}..{desk_max.y:.2f})")

    # Two real-scanned vintage interrogation chairs (testee far side, interrogator near-right)
    import_polyhaven_gltf("FURN_CHAIR_TESTEE", "SchoolChair_01", col_furn, (-0.16, 1.24), 0.0, yaw_deg=174.0, scale=1.0)
    import_polyhaven_gltf("FURN_CHAIR_EXAMINER", "SchoolChair_01", col_furn, (0.86, -0.46), 0.0, yaw_deg=-26.0, scale=1.0)

    # Real-scanned industrial pipes along north corners
    import_polyhaven_gltf("FURN_PIPES_NW", "modular_industrial_pipes_01", col_furn, (-1.98, 1.88), 0.0, yaw_deg=0.0, scale=1.15)
    import_polyhaven_gltf("FURN_PIPES_NE", "modular_industrial_pipes_01", col_furn, (1.96, 1.88), 0.0, yaw_deg=180.0, scale=1.08)

    # Hanging Industrial Enamel Lamp + real tungsten bulb inside (swaying gently from ceiling!)
    lamp_pivot = bpy.data.objects.new("FURN_LAMP_SWING_PIVOT", None)
    col_furn.objects.link(lamp_pivot)
    lamp_pivot.location = (0.02, 0.34, spec.ROOM_H)
    lamp_root, lamp_min, lamp_max = import_polyhaven_gltf(
        "FURN_HANGING_LAMP", "hanging_industrial_lamp", col_furn,
        target_xy=(0.02, 0.34), target_z=spec.ROOM_H, yaw_deg=12.0, scale=0.82, align_z="top"
    )
    # Reparent lamp cleanly under ceiling swing pivot keeping world transform
    lamp_mat_w = lamp_root.matrix_world.copy()
    lamp_root.parent = lamp_pivot
    lamp_root.matrix_world = lamp_mat_w

    # Real lightbulb seated inside enamel shade
    bulb_root, _, _ = import_polyhaven_gltf(
        "FURN_LIGHTBULB", "lightbulb_01", col_furn,
        target_xy=(0.02, 0.34), target_z=float(lamp_min.z) + 0.14, yaw_deg=0.0, scale=1.15, align_z="bottom"
    )
    bw = bulb_root.matrix_world.copy()
    bulb_root.parent = lamp_pivot
    bulb_root.matrix_world = bw

    # Animate gentle noir pendulum swing of hanging lamp (±1.4 deg over 24s)
    for f in range(1, spec.TOTAL_FRAMES + 1, 16):
        t = (f - 1) / float(spec.FPS)
        rx = math.radians(1.1 * math.sin(t * 2.0 * math.pi / 6.2))
        ry = math.radians(1.35 * math.cos(t * 2.0 * math.pi / 5.4))
        lamp_pivot.rotation_euler = (rx, ry, 0.0)
        set_key_bezier(lamp_pivot, "rotation_euler", f)

    # Real-scanned Ceiling Fan mounted clear of lamp rod, rotating smoothly at 18 RPM!
    fan_root, _, _ = import_polyhaven_gltf(
        "FURN_CEILING_FAN", "ceiling_fan", col_furn,
        target_xy=(-0.18, 1.12), target_z=spec.ROOM_H, yaw_deg=0.0, scale=0.92, align_z="top"
    )
    # Spin the fan smoothly (18 RPM = 7.2 revolutions over 24 seconds = 2592 deg)
    set_key_linear(fan_root, "rotation_euler", 1, (0.0, 0.0, 0.0))
    set_key_linear(fan_root, "rotation_euler", spec.TOTAL_FRAMES, (0.0, 0.0, math.radians(2592.0)))

    # Real-scanned Desk Micro-Clutter (all grounded to exact desk_z!)
    import_polyhaven_gltf("PROP_BINDER", "binder_notebook", col_props, (-0.76, 0.56), desk_z, yaw_deg=18.0, scale=0.88)
    import_polyhaven_gltf("PROP_ALARM_CLOCK", "alarm_clock_01", col_props, (-0.78, 0.24), desk_z, yaw_deg=-26.0, scale=1.0)
    import_polyhaven_gltf("PROP_VINTAGE_CAMERA", "Camera_01", col_props, (0.72, 0.54), desk_z, yaw_deg=-136.0, scale=1.0)
    import_polyhaven_gltf("PROP_MAGNIFIER", "magnifying_glass_01", col_props, (0.19, 0.44), desk_z + 0.005, yaw_deg=48.0, scale=0.92)

    # 3. Hero Voight-Kampff Empathy Machine
    vk_root, vk_age_objs = build_voight_kampff_machine(col_hero, desk_z)

    # 4. Dual Silver-Foil Origami Tributes (Unicorn + Companion Electric Sheep!)
    build_origami_unicorn(col_props, (spec.ORIGAMI_UNICORN_POS[0], spec.ORIGAMI_UNICORN_POS[1], desk_z), yaw_deg=-28.0)
    build_origami_sheep(col_props, (spec.ORIGAMI_SHEEP_POS[0], spec.ORIGAMI_SHEEP_POS[1], desk_z), yaw_deg=-134.0)

    # 5. Aged Multilingual Dossier, Ashtray + Lit Cigarette, Coffee Mug, Pen, Wall Calendar & Enamel Sign
    prop_age_objs = build_desk_and_wall_props(col_props, desk_z)

    # 6. OpenVDB Cigarette Smoke & Bounded Room Haze
    build_smoke_and_haze(col_fx)

    # 7. Motivated Lights & 4 Cinema Cameras
    build_lighting_and_world(col_lights, lamp_pivot)
    cams = build_cameras_and_timeline(col_cams)

    # 8. NVIDIA wear.age() selective aging + wear.clear() + wet.pane() physical rain window!
    wear.age(vk_age_objs, years=12, care="working", floor=desk_z, edge_mm=3.5, dust=0.22)
    wear.age(frame_objs, years=18, care="neglected", floor=0.0, edge_mm=10.0, dust=0.30)
    if prop_age_objs:
        wear.age(prop_age_objs, years=9, care="working", floor=desk_z, edge_mm=3.0, dust=0.12)

    # Misty dirty rain glass facing inside camera + NVIDIA wet.pane() real refractive raindrops & trails
    wear.clear(glass_pane, "glass", age=0.42, inside=cams[0], mist=0.26, thin=True)
    if not skip_wet:
        res = wet.pane(
            "W_RAIN_WINDOW",
            glass_pane,
            rain_mm_h=5.5,
            camera=cams[0],
            surface="filmed",
            warm=42,
            wind=(0.65, -3.6, 0.0),
            max_drops=32000,
            collection=col_fx,
        )
        wear.wet_state(glass_pane, 1.0, 0.0)
        print("WET_WINDOW_READY:", res.get("object").name if res.get("object") else None)

    # Verify zero Cycles-overflow black materials (NVIDIA CARD_wear.md rule #9!)
    bad = wear.too_big()
    assert not bad, f"Materials too big for Cycles: {bad}"

    # Settle NVIDIA panel displays so every keyframe matches scene FPS & shutter
    if hasattr(panels, "settle"):
        try:
            panels.settle()
        except Exception as e:
            print("PANELS_SETTLE_NOTE:", e)

    # Pack all 2D textures & HDRIs into .blend (OpenVDB stays external in cache/smoke_vdb/)
    bpy.ops.file.pack_all()

    spec.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_blend = spec.OUTPUT_DIR / "day4_voight_kampff.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print(f"BUILD_OK: {out_blend} ({out_blend.stat().st_size / (1024*1024):.1f} MB)")
    return out_blend


def verify_scene(blend_path: Path) -> None:
    bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    scene = bpy.context.scene
    required = [
        "VK_ROOT",
        "VK_CRT_SCREEN",
        "VK_BELLOWS_LEATHER",
        "VK_EMPATHY_GAUGE",
        "VK_VFD_READOUT",
        "ORIGAMI_UNICORN",
        "ORIGAMI_SHEEP",
        "DOSSIER_MAIN",
        "PROP_ASHTRAY",
        "FX_CIG_SMOKE",
        "WINDOW_GLASS",
        "CAM_S01",
        "CAM_S02",
        "CAM_S03",
        "CAM_S04",
    ]
    missing = [name for name in required if bpy.data.objects.get(name) is None]
    assert not missing, f"Missing required objects: {missing}"
    assert scene.frame_start == 1 and scene.frame_end == spec.TOTAL_FRAMES
    assert scene.render.resolution_x == spec.RES_X and scene.render.resolution_y == spec.RES_Y
    assert scene.render.compositor_device == "CPU"
    assert len(scene.timeline_markers) == 4
    print(f"VERIFY_PASS: objects={len(bpy.data.objects)} materials={len(bpy.data.materials)} markers={len(scene.timeline_markers)}")


if __name__ == "__main__":
    skip_wet = "--skip-wet" in sys.argv
    out = build_scene(skip_wet=skip_wet)
    if "--verify" in sys.argv:
        verify_scene(out)
