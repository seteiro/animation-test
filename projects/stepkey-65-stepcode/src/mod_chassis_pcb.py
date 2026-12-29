"""Procedural chassis and PCB assembly for STEP-KEY 65.

All geometry is authored in the keyboard's orthogonal local frame.  The only
global transform remains the tilt already applied to ``Keyboard_Root``.
"""
from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

import bpy
from mathutils import Vector

try:
    from .blender_utils import (
        cylinder,
        emission_material,
        hex_rgba,
        link_object_only,
        principled_material,
        rounded_box,
        rounded_rectangle_points,
    )
    from .film_spec import (
        BOARD_DEPTH,
        BOARD_WIDTH,
        KEYS,
        LED_ORDER,
        PCB_REST_Z,
        PCB_SIZE,
        SWITCH_PLATE_BOTTOM_Z,
        SWITCH_PLATE_HOLE_DEPTH,
        SWITCH_PLATE_HOLE_WIDTH,
        SWITCH_PLATE_THICKNESS,
        V3_MATERIAL_HEX,
    )
except ImportError:
    from blender_utils import (
        cylinder,
        emission_material,
        hex_rgba,
        link_object_only,
        principled_material,
        rounded_box,
        rounded_rectangle_points,
    )
    from film_spec import (
        BOARD_DEPTH,
        BOARD_WIDTH,
        KEYS,
        LED_ORDER,
        PCB_REST_Z,
        PCB_SIZE,
        SWITCH_PLATE_BOTTOM_Z,
        SWITCH_PLATE_HOLE_DEPTH,
        SWITCH_PLATE_HOLE_WIDTH,
        SWITCH_PLATE_THICKNESS,
        V3_MATERIAL_HEX,
    )

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEXTURE_DIR = PROJECT_ROOT / "output" / "textures"
DIFFUSE_PATH = TEXTURE_DIR / "pcb_enig_diffuse.png"
ROUGHNESS_PATH = TEXTURE_DIR / "pcb_enig_roughness.png"

SHELL_WALL = 0.0022
SHELL_OUTER_RADIUS = 0.0045
SHELL_BOTTOM_Z = 0.0025
SHELL_FLOOR_Z = 0.0055
SHELL_TOP_Z = 0.0212
SHELL_OUTER_CHAMFER = 0.00065
SHELL_INNER_CHAMFER = 0.00055
SHELL_RIM_STEP = 0.0018
SHELL_UPPER_STEP_Z = 0.0187
SHELL_LOWER_STEP_Z = 0.0162
SCREW_HEAD_RADIUS = 0.00066
SCREW_SHANK_RADIUS = 0.00030
SCREW_SEAT_RADIUS = 0.00070
SCREW_SEAT_CLEARANCE = 0.000025
SCREW_SEAT_DEPTH = 0.00036


def _collection_for(collections, key: str) -> bpy.types.Collection:
    target = collections.get(key) if isinstance(collections, dict) else None
    if isinstance(target, str):
        target = bpy.data.collections.get(target)
        if target is None:
            target = bpy.data.collections.new(target)
            bpy.context.scene.collection.children.link(target)
    return target or bpy.context.collection


def _link(obj, collection, parent) -> bpy.types.Object:
    obj.parent = parent
    link_object_only(obj, collection)
    return obj


def _mesh_object(name, verts, faces, material, collection, parent, smooth=True):
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.data.materials.append(material)
    if smooth:
        for polygon in mesh.polygons:
            polygon.use_smooth = True
    return _link(obj, collection, parent)


def _ensure_textures() -> tuple[Path, Path]:
    if DIFFUSE_PATH.is_file() and ROUGHNESS_PATH.is_file():
        return DIFFUSE_PATH, ROUGHNESS_PATH
    python = shutil.which("python3")
    if not python:
        raise RuntimeError("system python3 is required to generate PCB textures")
    result = subprocess.run(
        [python, str(PROJECT_ROOT / "src" / "enig_texture.py"), "--out", str(TEXTURE_DIR)],
        cwd=str(PROJECT_ROOT),
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"PCB texture generation failed:\n{result.stderr.strip()}")
    if not DIFFUSE_PATH.is_file() or not ROUGHNESS_PATH.is_file():
        raise RuntimeError("PCB texture generator did not create both PNG files")
    return DIFFUSE_PATH, ROUGHNESS_PATH


def _pcb_material():
    diffuse_path, roughness_path = _ensure_textures()
    mat = principled_material(
        "PCB_ENIG_Mat",
        "#080B0D",
        metallic=0.68,
        roughness=0.48,
    )
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    diffuse = bpy.data.images.load(str(diffuse_path), check_existing=False)
    diffuse.name = "PCB_ENIG_Diffuse"
    diffuse.colorspace_settings.name = "sRGB"
    roughness = bpy.data.images.load(str(roughness_path), check_existing=False)
    roughness.name = "PCB_ENIG_Roughness"
    roughness.colorspace_settings.name = "Non-Color"
    diffuse.pack()
    roughness.pack()
    diffuse.use_fake_user = True
    roughness.use_fake_user = True
    diffuse_node = nodes.new("ShaderNodeTexImage")
    diffuse_node.name = "ENIG_Diffuse"
    diffuse_node.image = diffuse
    roughness_node = nodes.new("ShaderNodeTexImage")
    roughness_node.name = "ENIG_Roughness"
    roughness_node.image = roughness
    links.new(diffuse_node.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(roughness_node.outputs["Color"], bsdf.inputs["Roughness"])
    return mat


def _brushed_material():
    mat = principled_material(
        "Champagne_Brushed_Mat",
        V3_MATERIAL_HEX["champagne"],
        metallic=1.0,
        roughness=0.25,
    )
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    texcoord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (3.0, 220.0, 3.0)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.0
    noise.inputs["Detail"].default_value = 2.0
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.16
    bump.inputs["Distance"].default_value = 0.000035
    links.new(texcoord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    for socket_name in ("Anisotropic", "Anisotropic IOR Level"):
        if socket_name in bsdf.inputs:
            bsdf.inputs[socket_name].default_value = 0.82
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.38
    mat["finish"] = "brushed cold champagne"
    return mat


def _brass_material():
    mat = principled_material(
        "Solid_Brass_Mat",
        V3_MATERIAL_HEX["brass"],
        metallic=1.0,
        roughness=0.18,
    )
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    texcoord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.0, 1.0, 90.0)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.0
    noise.inputs["Detail"].default_value = 2.0
    micro_bump = nodes.new("ShaderNodeBump")
    micro_bump.inputs["Strength"].default_value = 0.06
    micro_bump.inputs["Distance"].default_value = 0.000012
    links.new(texcoord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], micro_bump.inputs["Height"])

    geometry = nodes.new("ShaderNodeNewGeometry")
    separate = nodes.new("ShaderNodeSeparateXYZ")
    top_mask = nodes.new("ShaderNodeMapRange")
    top_mask.inputs["From Min"].default_value = 0.72
    top_mask.inputs["From Max"].default_value = 0.95
    top_mask.inputs["To Min"].default_value = 0.0
    top_mask.inputs["To Max"].default_value = 1.0
    rings = nodes.new("ShaderNodeTexWave")
    rings.wave_type = "RINGS"
    rings.rings_direction = "Z"
    rings.inputs["Scale"].default_value = 160.0
    rings.inputs["Distortion"].default_value = 0.0
    rings.inputs["Detail"].default_value = 1.0
    ring_mask = nodes.new("ShaderNodeMath")
    ring_mask.operation = "MULTIPLY"
    lathe_bump = nodes.new("ShaderNodeBump")
    lathe_bump.inputs["Strength"].default_value = 0.10
    lathe_bump.inputs["Distance"].default_value = 0.000018
    links.new(geometry.outputs["Normal"], separate.inputs["Vector"])
    links.new(separate.outputs["Z"], top_mask.inputs["Value"])
    links.new(texcoord.outputs["Generated"], rings.inputs["Vector"])
    links.new(top_mask.outputs["Result"], ring_mask.inputs[0])
    links.new(rings.outputs["Fac"], ring_mask.inputs[1])
    links.new(ring_mask.outputs[0], lathe_bump.inputs["Height"])
    links.new(micro_bump.outputs["Normal"], lathe_bump.inputs["Normal"])
    links.new(lathe_bump.outputs["Normal"], bsdf.inputs["Normal"])
    for socket_name in ("Anisotropic", "Anisotropic IOR Level"):
        if socket_name in bsdf.inputs:
            bsdf.inputs[socket_name].default_value = 0.58
    mat["finish"] = "cold champagne solid brass / diamond knurl / flat concentric lathe top"
    return mat


def _build_pcb(root, collection, material):
    pcb = rounded_box(
        "PCB",
        PCB_SIZE,
        (0.0, 0.0, PCB_REST_Z),
        material,
        bevel=0.00045,
        segments=3,
        parent=root,
    )
    _link(pcb, collection, root)
    uv_layer = pcb.data.uv_layers.active or pcb.data.uv_layers.new(name="PCB_Planar_UV")
    for loop in pcb.data.loops:
        co = pcb.data.vertices[loop.vertex_index].co
        uv_layer.data[loop.index].uv = (
            co.x / PCB_SIZE[0] + 0.5,
            co.y / PCB_SIZE[1] + 0.5,
        )
    pcb["size_m"] = tuple(PCB_SIZE)
    pcb["finish"] = "black soldermask / ENIG gold"
    return pcb


def _screw_positions():
    corner_x = BOARD_WIDTH * 0.5 - SHELL_OUTER_RADIUS
    corner_y = BOARD_DEPTH * 0.5 - SHELL_OUTER_RADIUS
    inner_corner_radius = SHELL_OUTER_RADIUS - SHELL_WALL
    offset = (inner_corner_radius + SCREW_SEAT_RADIUS + SCREW_SEAT_CLEARANCE) / math.sqrt(2.0)
    return (
        ("Screw_FL", -corner_x - offset, -corner_y - offset),
        ("Screw_FR", corner_x + offset, -corner_y - offset),
        ("Screw_RL", corner_x + offset, corner_y + offset),
        ("Screw_RR", -corner_x - offset, corner_y + offset),
    )


def _boolean_difference(target, cutter, name):
    bpy.ops.object.select_all(action="DESELECT")
    target.select_set(True)
    cutter.select_set(True)
    bpy.context.view_layer.objects.active = target
    modifier = target.modifiers.new(name, "BOOLEAN")
    modifier.operation = "DIFFERENCE"
    modifier.solver = "EXACT"
    modifier.object = cutter
    bpy.ops.object.modifier_apply(modifier=modifier.name)
    bpy.data.objects.remove(cutter, do_unlink=True)
    target.data.validate()
    target.data.update()


def _countersunk_seat_mesh(name, positions):
    segments = 64
    profile = (
        (SCREW_SHANK_RADIUS + 0.00004, SHELL_TOP_Z - 0.0031),
        (SCREW_SHANK_RADIUS + 0.00004, SHELL_TOP_Z - SCREW_SEAT_DEPTH),
        (SCREW_SEAT_RADIUS, SHELL_TOP_Z),
        (SCREW_SEAT_RADIUS + 0.00005, SHELL_TOP_Z + 0.00005),
    )
    verts = []
    faces = []
    for _, x, y in positions:
        base = len(verts)
        for radius, z in profile:
            for index in range(segments):
                angle = 2.0 * math.pi * index / segments
                verts.append((x + radius * math.cos(angle), y + radius * math.sin(angle), z))
        for layer in range(len(profile) - 1):
            _connect_loops(faces, base + layer * segments, base + (layer + 1) * segments, segments)
        faces.append(tuple(base + index for index in reversed(range(segments))))
        top = base + (len(profile) - 1) * segments
        faces.append(tuple(top + index for index in range(segments)))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def _switch_plate_cutter_mesh(name):
    if len(KEYS) != 67:
        raise ValueError(f"expected 67 switch clearances, got {len(KEYS)}")
    half_width = SWITCH_PLATE_HOLE_WIDTH * 0.5
    half_depth = SWITCH_PLATE_HOLE_DEPTH * 0.5
    z0 = SWITCH_PLATE_BOTTOM_Z - 0.0010
    z1 = SWITCH_PLATE_BOTTOM_Z + SWITCH_PLATE_THICKNESS + 0.0010
    verts = []
    faces = []
    for key in KEYS:
        x0, x1 = key.x - half_width, key.x + half_width
        y0, y1 = key.y - half_depth, key.y + half_depth
        base = len(verts)
        verts.extend(
            (
                (x0, y0, z0),
                (x1, y0, z0),
                (x1, y1, z0),
                (x0, y1, z0),
                (x0, y0, z1),
                (x1, y0, z1),
                (x1, y1, z1),
                (x0, y1, z1),
            )
        )
        faces.extend(
            (
                (base + 3, base + 2, base + 1, base),
                (base + 4, base + 5, base + 6, base + 7),
                (base, base + 1, base + 5, base + 4),
                (base + 1, base + 2, base + 6, base + 5),
                (base + 2, base + 3, base + 7, base + 6),
                (base + 3, base, base + 4, base + 7),
            )
        )
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def _build_switch_plate(root, collection, material):
    width, depth, _ = PCB_SIZE
    plate = rounded_box(
        "Champagne_Switch_Plate",
        (width, depth, SWITCH_PLATE_THICKNESS),
        (0.0, 0.0, SWITCH_PLATE_BOTTOM_Z + SWITCH_PLATE_THICKNESS * 0.5),
        material,
        bevel=0.00025,
        segments=3,
        parent=root,
    )
    _link(plate, collection, root)
    cutter_mesh = _switch_plate_cutter_mesh("Switch_Plate_Clearances_Mesh")
    cutter = bpy.data.objects.new("Switch_Plate_Clearances", cutter_mesh)
    collection.objects.link(cutter)
    cutter.parent = root
    _boolean_difference(plate, cutter, "67_Switch_Clearances")
    bpy.data.meshes.remove(cutter_mesh)
    plate["hole_count"] = len(KEYS)
    plate["hole_width_m"] = SWITCH_PLATE_HOLE_WIDTH
    plate["hole_depth_m"] = SWITCH_PLATE_HOLE_DEPTH
    plate["bottom_z_m"] = SWITCH_PLATE_BOTTOM_Z
    plate["top_z_m"] = SWITCH_PLATE_BOTTOM_Z + SWITCH_PLATE_THICKNESS
    plate["thickness_m"] = SWITCH_PLATE_THICKNESS
    plate["housing_clearance_per_side_m"] = (SWITCH_PLATE_HOLE_WIDTH - 0.0144) * 0.5
    plate["finish"] = "brushed cold champagne / 67 precision switch clearances"
    return plate


def _build_weight_plate(root, collection, material):
    plate = rounded_box(
        "Internal_Weight_Plate",
        (0.3000, 0.0900, 0.0018),
        (0.0, 0.0, 0.0071),
        material,
        bevel=0.00045,
        segments=4,
        parent=root,
    )
    _link(plate, collection, root)
    plate["bottom_z_m"] = 0.0062
    plate["top_z_m"] = 0.0080
    plate["thickness_m"] = 0.0018
    plate["finish"] = "subtly visible brushed cold-champagne internal ballast"
    return plate


def _build_shell(root, collection, material):
    width = BOARD_WIDTH
    depth = BOARD_DEPTH
    wall = SHELL_WALL
    radius = SHELL_OUTER_RADIUS
    segments = 10

    def loop(loop_width, loop_depth, loop_radius, z):
        return rounded_rectangle_points(loop_width, loop_depth, loop_radius, z, segments)

    outer_bottom = loop(
        width - 2.0 * SHELL_OUTER_CHAMFER,
        depth - 2.0 * SHELL_OUTER_CHAMFER,
        radius - SHELL_OUTER_CHAMFER,
        SHELL_BOTTOM_Z,
    )
    outer_full_bottom = loop(width, depth, radius, SHELL_BOTTOM_Z + SHELL_OUTER_CHAMFER)
    outer_full_top = loop(width, depth, radius, SHELL_TOP_Z - SHELL_OUTER_CHAMFER)
    outer_top = loop(
        width - 2.0 * SHELL_OUTER_CHAMFER,
        depth - 2.0 * SHELL_OUTER_CHAMFER,
        radius - SHELL_OUTER_CHAMFER,
        SHELL_TOP_Z,
    )
    inner_top = loop(width - 2.0 * wall, depth - 2.0 * wall, radius - wall, SHELL_TOP_Z)
    inner_chamfer = loop(
        width - 2.0 * wall + 2.0 * SHELL_INNER_CHAMFER,
        depth - 2.0 * wall + 2.0 * SHELL_INNER_CHAMFER,
        radius - wall + SHELL_INNER_CHAMFER,
        SHELL_TOP_Z - SHELL_INNER_CHAMFER,
    )
    inner_upper_wall = loop(
        width - 2.0 * wall + 2.0 * SHELL_INNER_CHAMFER,
        depth - 2.0 * wall + 2.0 * SHELL_INNER_CHAMFER,
        radius - wall + SHELL_INNER_CHAMFER,
        SHELL_UPPER_STEP_Z,
    )
    inner_upper_step = loop(
        width - 2.0 * (wall + SHELL_RIM_STEP),
        depth - 2.0 * (wall + SHELL_RIM_STEP),
        radius - wall - SHELL_RIM_STEP,
        SHELL_UPPER_STEP_Z,
    )
    inner_lower_step = loop(
        width - 2.0 * (wall + SHELL_RIM_STEP),
        depth - 2.0 * (wall + SHELL_RIM_STEP),
        radius - wall - SHELL_RIM_STEP,
        SHELL_LOWER_STEP_Z,
    )
    inner_lower_wall = loop(
        width - 2.0 * wall + 2.0 * SHELL_INNER_CHAMFER,
        depth - 2.0 * wall + 2.0 * SHELL_INNER_CHAMFER,
        radius - wall + SHELL_INNER_CHAMFER,
        SHELL_LOWER_STEP_Z,
    )
    inner_floor_wall = loop(
        width - 2.0 * wall + 2.0 * SHELL_INNER_CHAMFER,
        depth - 2.0 * wall + 2.0 * SHELL_INNER_CHAMFER,
        radius - wall + SHELL_INNER_CHAMFER,
        SHELL_FLOOR_Z + SHELL_INNER_CHAMFER,
    )
    inner_floor = loop(
        width - 2.0 * wall - 2.0 * SHELL_INNER_CHAMFER,
        depth - 2.0 * wall - 2.0 * SHELL_INNER_CHAMFER,
        radius - wall - SHELL_INNER_CHAMFER,
        SHELL_FLOOR_Z,
    )
    loops = (
        outer_bottom,
        outer_full_bottom,
        outer_full_top,
        outer_top,
        inner_top,
        inner_chamfer,
        inner_upper_wall,
        inner_upper_step,
        inner_lower_step,
        inner_lower_wall,
        inner_floor_wall,
        inner_floor,
    )
    count = len(loops[0])
    verts = [vertex for loop_points in loops for vertex in loop_points]
    faces = []
    for layer in range(len(loops) - 1):
        _connect_loops(faces, layer * count, (layer + 1) * count, count)
    faces.append(tuple(reversed(range(count))))
    floor_offset = (len(loops) - 1) * count
    faces.append(tuple(floor_offset + index for index in range(count)))
    shell = _mesh_object("Lower_Shell", verts, faces, material, collection, root, smooth=False)

    positions = _screw_positions()
    seat_mesh = _countersunk_seat_mesh("Lower_Shell_Countersunk_Seats_Mesh", positions)
    seats = bpy.data.objects.new("Lower_Shell_Countersunk_Seats", seat_mesh)
    collection.objects.link(seats)
    seats.parent = root
    _boolean_difference(shell, seats, "CNC_Countersunk_Seats")
    bpy.data.meshes.remove(seat_mesh)

    for polygon in shell.data.polygons:
        polygon.use_smooth = abs(polygon.normal.z) < 0.75
    shell.name = "Lower_Shell"
    shell.data.name = "Lower_Shell_Mesh"
    shell["components"] = "watertight CNC shell / dual 45-degree chamfers / stepped internal rim"
    shell["component_count"] = 1
    shell["cnc_chamfer_stages"] = 2
    shell["cnc_chamfer_degrees"] = 45.0
    shell["internal_rim_steps"] = 2
    shell["countersunk_seats"] = len(positions)
    return shell


def _lathe_mesh(name, profile, material, collection, parent, segments=64):
    verts = []
    faces = []
    for radius, z in profile:
        for i in range(segments):
            angle = 2.0 * math.pi * i / segments
            verts.append((radius * math.cos(angle), radius * math.sin(angle), z))
    for layer in range(len(profile) - 1):
        for i in range(segments):
            j = (i + 1) % segments
            a = layer * segments + i
            b = layer * segments + j
            c = (layer + 1) * segments + j
            d = (layer + 1) * segments + i
            faces.append((a, b, c, d))
    faces.append(tuple(reversed(range(segments))))
    offset = (len(profile) - 1) * segments
    faces.append(tuple(offset + i for i in range(segments)))
    return _mesh_object(name, verts, faces, material, collection, parent)


def _build_feet(root, collection, material):
    bpy.context.view_layer.update()
    matrix = root.matrix_world
    sy = matrix[2][1]
    sz = matrix[2][2]
    tz = matrix[2][3]
    if abs(sz) < 1e-8:
        raise ValueError("Keyboard_Root must not have a horizontal local Z axis")
    radius = 0.006
    top_z = 0.0025
    placements = (
        ("Foot_FL", -0.145, -0.050),
        ("Foot_FR", 0.145, -0.050),
        ("Foot_RL", 0.145, 0.050),
        ("Foot_RR", -0.145, 0.050),
    )
    feet = []
    for name, x, y in placements:
        y_extreme = -radius if sy >= 0.0 else radius
        depth = top_z + (tz + (y + y_extreme) * sy) / sz
        if depth <= 0.0004:
            raise ValueError(f"{name} compensated depth is too small: {depth}")
        chamfer = min(0.00035, depth * 0.15)
        profile = (
            (radius, -depth * 0.5),
            (radius, -depth * 0.5 + chamfer),
            (radius * 0.84, depth * 0.5 - chamfer),
            (radius * 0.84, depth * 0.5),
        )
        foot = _lathe_mesh(name, profile, material, collection, parent=root, segments=64)
        foot.location = (x, y, top_z - depth * 0.5)
        foot["compensated_depth_m"] = depth
        foot["ground_plane"] = "world Z = 0"
        feet.append(foot)

    # Remove the last floating-point residue from the exact analytic placement.
    for _ in range(2):
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        for foot in feet:
            evaluated = foot.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            min_z = min((evaluated.matrix_world @ vertex.co).z for vertex in mesh.vertices)
            evaluated.to_mesh_clear()
            foot.location.z -= min_z / sz
    bpy.context.view_layer.update()
    return feet


def _connect_loops(faces, lower, upper, count):
    for i in range(count):
        j = (i + 1) % count
        faces.append((lower + i, lower + j, upper + j, upper + i))


def _hex_loop(radius, z, count=72):
    points = []
    per_edge = count // 6
    for edge in range(6):
        a0 = 2.0 * math.pi * edge / 6.0
        a1 = 2.0 * math.pi * (edge + 1) / 6.0
        p0 = Vector((radius * math.cos(a0), radius * math.sin(a0), z))
        p1 = Vector((radius * math.cos(a1), radius * math.sin(a1), z))
        for j in range(per_edge):
            points.append(p0.lerp(p1, j / per_edge))
    return points


def _build_screws(root, collection, material):
    segments = 96
    loops = []
    for radius, z in (
        (SCREW_SHANK_RADIUS, -0.0030),
        (SCREW_SHANK_RADIUS, -SCREW_SEAT_DEPTH),
        (SCREW_HEAD_RADIUS, 0.0),
    ):
        loops.append([Vector((radius * math.cos(2 * math.pi * i / segments), radius * math.sin(2 * math.pi * i / segments), z)) for i in range(segments)])
    loops.append(_hex_loop(0.00033, 0.0, segments))
    loops.append(_hex_loop(0.00027, -0.00026, segments))
    verts = [vertex for loop in loops for vertex in loop]
    faces = []
    for layer in range(len(loops) - 1):
        _connect_loops(faces, layer * segments, (layer + 1) * segments, segments)
    faces.append(tuple(reversed(range(segments))))
    socket_offset = (len(loops) - 1) * segments
    faces.append(tuple(socket_offset + i for i in range(segments)))
    screws = []
    for name, x, y in _screw_positions():
        screw = _mesh_object(name, verts, faces, material, collection, root, smooth=False)
        for polygon in screw.data.polygons[: 2 * segments]:
            polygon.use_smooth = True
        screw.location = (x, y, SHELL_TOP_Z)
        screw["head"] = "90-degree countersunk cold-champagne hex"
        screw["countersink_angle_degrees"] = 90.0
        screw["hex_socket"] = True
        screw["head_radius_m"] = SCREW_HEAD_RADIUS
        screws.append(screw)
    return screws


def _build_usb_c(root, collection, metal, cavity, tongue):
    segments = 10
    outer = rounded_rectangle_points(0.0118, 0.0046, 0.0018, 0.0, segments=segments)
    inner = rounded_rectangle_points(0.0094, 0.0026, 0.0011, 0.0, segments=segments)
    count = len(outer)
    half_depth = 0.0003
    loops = (
        [Vector((-half_depth, p.x, p.y)) for p in outer],
        [Vector((half_depth, p.x, p.y)) for p in outer],
        [Vector((-half_depth, p.x, p.y)) for p in inner],
        [Vector((half_depth, p.x, p.y)) for p in inner],
    )
    verts = [vertex for loop in loops for vertex in loop]
    faces = []
    for i in range(count):
        j = (i + 1) % count
        faces.append((i, count + i, count + j, j))
        faces.append((2 * count + i, 2 * count + j, 3 * count + j, 3 * count + i))
        faces.append((i, j, 2 * count + j, 2 * count + i))
        faces.append((count + i, 3 * count + i, 3 * count + j, count + j))
    rim = _mesh_object("USB_C_Metal_Slot", verts, faces, metal, collection, root, smooth=False)
    rim.location = (-0.1650, -0.0300, 0.0145)
    rim["process"] = "CNC metal USB-C slot"
    cavity_obj = rounded_box(
        "USB_C_Cavity",
        (0.00022, 0.0095, 0.0027),
        (-0.16516, -0.0300, 0.0145),
        cavity,
        bevel=0.00010,
        segments=3,
        parent=root,
    )
    _link(cavity_obj, collection, root)
    tongue_obj = rounded_box(
        "USB_C_Tongue",
        (0.00008, 0.0064, 0.00055),
        (-0.16528, -0.0300, 0.01442),
        tongue,
        bevel=0.00004,
        segments=2,
        parent=root,
    )
    _link(tongue_obj, collection, root)
    return rim


def _build_panel(root, collection, material):
    panel = rounded_box(
        "Champagne_Panel",
        (0.0200, 0.0760, 0.0016),
        (0.1550, 0.0205, 0.0156),
        material,
        bevel=0.00065,
        segments=4,
        parent=root,
    )
    _link(panel, collection, root)
    panel["finish"] = "champagne brushed metal"
    panel["switch_plate_clearance_m"] = 0.0003
    return panel


def _knob_mesh(name, location, material, collection, root):
    segments = 224
    z0, z1 = 0.0008, 0.0118
    profile = [
        (0.0088, 0.0000, False),
        (0.0095, 0.0002, False),
        (0.0098, 0.00055, False),
    ]
    for i in range(57):
        profile.append((0.0098, z0 + (z1 - z0) * i / 56.0, True))
    profile.extend(
        (
            (0.00925, 0.01235, False),
            (0.00925, 0.01265, False),
            (0.00870, 0.01265, False),
            (0.00870, 0.01285, False),
            (0.00790, 0.01285, False),
            (0.00790, 0.01305, False),
            (0.00690, 0.01305, False),
            (0.00690, 0.01320, False),
            (0.00100, 0.01320, False),
            (0.00090, 0.01300, False),
            (0.00090, 0.01280, False),
            (0.00010, 0.01280, False),
        )
    )
    verts = []
    for base_radius, z, knurled in profile:
        for i in range(segments):
            angle = 2.0 * math.pi * i / segments
            radius = base_radius
            if knurled:
                u = angle / (2.0 * math.pi) * 28.0
                v = (z - z0) / (z1 - z0) * 6.0
                a = (u + v) % 1.0
                b = (u - v) % 1.0
                distance = min(a, 1.0 - a, b, 1.0 - b)
                groove = max(0.0, 1.0 - distance / 0.17)
                groove = groove * groove * (3.0 - 2.0 * groove)
                radius -= 0.00055 * groove
            verts.append((radius * math.cos(angle), radius * math.sin(angle), z))
    faces = []
    for layer in range(len(profile) - 1):
        for i in range(segments):
            j = (i + 1) % segments
            a = layer * segments + i
            b = layer * segments + j
            c = (layer + 1) * segments + j
            d = (layer + 1) * segments + i
            faces.append((a, b, c, d))
    faces.append(tuple(reversed(range(segments))))
    offset = (len(profile) - 1) * segments
    faces.append(tuple(offset + i for i in range(segments)))
    knob = _mesh_object(name, verts, faces, material, collection, root, smooth=False)
    for layer in range(len(profile) - 1):
        if profile[layer][2] and profile[layer + 1][2]:
            start = layer * segments
            for polygon in knob.data.polygons[start : start + segments]:
                polygon.use_smooth = True
    for vertex in knob.data.vertices:
        radius = math.hypot(vertex.co.x, vertex.co.y)
        angle = math.atan2(vertex.co.y, vertex.co.x)
        angular_distance = abs((angle - 0.30 + math.pi) % (2.0 * math.pi) - math.pi)
        if vertex.co.z > 0.0129 and 0.0030 < radius < 0.0075 and angular_distance < 0.17:
            vertex.co.z -= 0.00045 * (1.0 - angular_distance / 0.17)
    knob.data.update()
    knob.location = location
    knob["construction"] = "solid brass / diamond knurl / concentric lathe rings"
    knob["top_finish"] = "flat concentric lathe top / sharp 45-degree shoulder"
    knob["knurl_teeth"] = 28
    knob["knurl_rows"] = 6
    knob["positioning_dot_recess"] = True
    return knob


def _build_knobs(root, collection, material):
    return [
        _knob_mesh("Knob_Main", (0.1550, 0.0430, 0.0164), material, collection, root),
        _knob_mesh("Knob_Secondary", (0.1550, -0.0020, 0.0164), material, collection, root),
    ]


def _build_leds(root, collection):
    if len(KEYS) != 67:
        raise ValueError(f"expected 67 keys, got {len(KEYS)}")
    leds = []
    z = PCB_REST_Z + PCB_SIZE[2] * 0.5 + 0.00015
    for index, key in enumerate(LED_ORDER):
        violet = (index + 1) % 9 == 0
        color_hex = V3_MATERIAL_HEX["violet_led" if violet else "amber_led"]
        material, pulse = emission_material(f"LED_Mat_{key.uid}", color_hex, initial_strength=0.35)
        led = cylinder(
            f"LED_{key.uid}",
            0.00155,
            0.00070,
            (key.x, key.y, z),
            material,
            vertices=24,
            parent=root,
        )
        _link(led, collection, root)
        led["uid"] = key.uid
        led["led_index"] = index + 1
        led["default_color"] = "violet" if violet else "amber"
        led["pulse_node"] = "Pulse_Value"
        pulse.outputs[0].default_value = 0.35
        leds.append(led)
    return leds


def build_chassis_pcb(root, collections=None) -> dict:
    """Build and return the procedural chassis/PCB parts for ``root``."""
    if root is None:
        raise ValueError("Keyboard_Root is required")
    targets = {
        key: _collection_for(collections, key)
        for key in ("pcb", "leds", "knobs", "feet", "shell", "panel", "usb_c", "screws")
    }

    pcb_material = _pcb_material()
    pc_material = principled_material(
        "PC_Clear_Mat",
        "#2A2E35",
        roughness=0.11,
        transmission=0.92,
        ior=1.49,
        alpha=1.0,
    )
    pc_material["finish"] = "deep smoked transparent polycarbonate"
    pc_material["volume"] = "dark absorption only"
    if hasattr(pc_material, "surface_render_method"):
        pc_material.surface_render_method = "DITHERED"
    pc_bsdf = pc_material.node_tree.nodes.get("Principled BSDF")
    if "Specular IOR Level" in pc_bsdf.inputs:
        pc_bsdf.inputs["Specular IOR Level"].default_value = 0.32
    smoke = pc_material.node_tree.nodes.new("ShaderNodeVolumeAbsorption")
    smoke.name = "Smoked_PC_Absorption"
    smoke.label = "Dark smoked PC absorption"
    smoke.inputs["Color"].default_value = hex_rgba("#15181D")
    smoke.inputs["Density"].default_value = 0.35
    pc_material.node_tree.links.new(
        smoke.outputs["Volume"],
        pc_material.node_tree.nodes["Material Output"].inputs["Volume"],
    )
    silicone = principled_material("Silicone_Foot_Mat", "#171A1D", roughness=0.78)
    gold = principled_material("Gold_Screw_Mat", V3_MATERIAL_HEX["brass"], metallic=1.0, roughness=0.18)
    usb_metal = principled_material("USB_C_Metal_Mat", "#AAB0B5", metallic=1.0, roughness=0.22)
    cavity = principled_material("USB_C_Cavity_Mat", "#050607", roughness=0.52)
    tongue = principled_material("USB_C_Tongue_Mat", "#715629", metallic=0.8, roughness=0.32)
    brass = _brass_material()
    champagne = _brushed_material()

    pcb = _build_pcb(root, targets["pcb"], pcb_material)
    shell = _build_shell(root, targets["shell"], pc_material)
    detail_collection = (
        _collection_for(collections, "Chassis")
        if isinstance(collections, dict) and "Chassis" in collections
        else targets["shell"]
    )
    for name, x, y in (
        ("Standoff_FL", -0.145, -0.050),
        ("Standoff_FR", 0.145, -0.050),
        ("Standoff_RL", 0.145, 0.050),
        ("Standoff_RR", -0.145, 0.050),
    ):
        standoff = cylinder(
            name,
            0.0022,
            PCB_REST_Z - PCB_SIZE[2] * 0.5 - 0.0055,
            (x, y, (PCB_REST_Z - PCB_SIZE[2] * 0.5 + 0.0055) * 0.5),
            gold,
            vertices=48,
            parent=root,
        )
        _link(standoff, targets["shell"], root)
    weight_plate = _build_weight_plate(root, detail_collection, champagne)
    switch_plate = _build_switch_plate(root, detail_collection, champagne)
    feet = _build_feet(root, targets["feet"], silicone)
    screws = _build_screws(root, targets["screws"], gold)
    usb_c = _build_usb_c(root, targets["usb_c"], usb_metal, cavity, tongue)
    panel = _build_panel(root, targets["panel"], champagne)
    knobs = _build_knobs(root, targets["knobs"], brass)
    leds = _build_leds(root, targets["leds"])

    root["chassis_pcb_built"] = True
    root["led_count"] = len(leds)
    root["switch_plate_hole_count"] = len(KEYS)
    return {
        "pcb": pcb,
        "leds": leds,
        "knobs": knobs,
        "feet": feet,
        "shell": shell,
        "panel": panel,
        "usb_c": usb_c,
        "screws": screws,
        "switch_plate": switch_plate,
        "weight_plate": weight_plate,
        "cnc_details": {
            "screws": screws,
            "chamfer_stages": 2,
            "chamfer_degrees": 45.0,
            "internal_rim_steps": 2,
            "countersunk_seats": len(screws),
        },
    }
