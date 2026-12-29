"""Procedural switch and keycap assets for the STEP-KEY 65 film build.

The two production assets are shared mesh datablocks.  Every placed key receives
its own object so downstream animation can address it by the frozen key UID.
"""
from __future__ import annotations

import math
from collections.abc import Mapping

import bmesh
import bpy
from mathutils import Vector

from blender_utils import (
    hex_rgba,
    mesh_from_loops,
    principled_material,
    rounded_box,
    rounded_rectangle_points,
)
from film_spec import (
    GLASS_KEYS,
    HERO_KEY,
    HERO_KEYCAP_HEIGHT,
    KEYS,
    KEYCAP_HEIGHT,
    KEYCAP_REST_Z,
    MATERIAL_HEX,
    SWITCH_HEIGHT,
    SWITCH_REST_Z,
    UNIT,
    V3_MATERIAL_HEX,
)


_ESC_KEY_UID = "R0K00"
_ARROW_KEY_UIDS = frozenset({"R3K12", "R4K07", "R4K08", "R4K09"})


def _transparent_pc(name: str, tint: str) -> bpy.types.Material:
    material = principled_material(
        name,
        tint,
        metallic=0.0,
        roughness=0.040,
        transmission=1.0,
        ior=1.49,
        alpha=1.0,
    )
    if hasattr(material, "blend_method"):
        material.blend_method = "HASHED"
    if hasattr(material, "use_screen_refraction"):
        material.use_screen_refraction = True
    material["finish"] = "transparent polycarbonate"
    return material


def _brushed_champagne_metal() -> bpy.types.Material:
    material = principled_material(
        "Hero_Cold_Champagne_Relief_Metal",
        V3_MATERIAL_HEX["champagne"],
        metallic=1.0,
        roughness=0.26,
    )
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    texcoord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    noise = nodes.new("ShaderNodeTexNoise")
    bump = nodes.new("ShaderNodeBump")
    mapping.inputs["Scale"].default_value = (1.0, 180.0, 6.0)
    noise.inputs["Scale"].default_value = 2.0
    noise.inputs["Detail"].default_value = 2.0
    bump.inputs["Strength"].default_value = 0.16
    bump.inputs["Distance"].default_value = 0.000035
    links.new(texcoord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    for socket_name in ("Anisotropic", "Anisotropic IOR Level"):
        if socket_name in bsdf.inputs:
            bsdf.inputs[socket_name].default_value = 0.65
    material["finish"] = "cold-champagne brushed relief metal"
    return material


def _satin_champagne_metal() -> bpy.types.Material:
    material = principled_material(
        "Keycap_ESC_Satin_Cold_Champagne",
        V3_MATERIAL_HEX["champagne"],
        metallic=1.0,
        roughness=0.30,
    )
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    for socket_name in ("Anisotropic", "Anisotropic IOR Level"):
        if socket_name in bsdf.inputs:
            bsdf.inputs[socket_name].default_value = 0.25
    material["finish"] = "satin cold-champagne metal"
    return material


def _matte_titanium_metal() -> bpy.types.Material:
    material = principled_material(
        "Keycap_Arrow_Matte_Titanium",
        V3_MATERIAL_HEX["titanium"],
        metallic=0.90,
        roughness=0.34,
    )
    material["finish"] = "matte titanium metal"
    return material


def _polished_smoked_glass() -> bpy.types.Material:
    material = principled_material(
        "Keycap_Polished_Smoked_Glass",
        V3_MATERIAL_HEX["smoked_glass"],
        metallic=0.0,
        roughness=0.035,
        transmission=1.0,
        ior=1.46,
        alpha=1.0,
    )
    if hasattr(material, "blend_method"):
        material.blend_method = "OPAQUE"
    if hasattr(material, "use_screen_refraction"):
        material.use_screen_refraction = False
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.35
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.0
    absorption = material.node_tree.nodes.new("ShaderNodeVolumeAbsorption")
    absorption.inputs["Color"].default_value = hex_rgba("#D9A45F")
    absorption.inputs["Density"].default_value = 0.45
    material.node_tree.links.new(
        absorption.outputs["Volume"],
        material.node_tree.nodes["Material Output"].inputs["Volume"],
    )
    material["finish"] = "polished transparent smoked glass"
    material["base_hex"] = V3_MATERIAL_HEX["smoked_glass"]
    material["absorption"] = "light amber"
    return material


def _velvet_microfrost() -> bpy.types.Material:
    material = principled_material(
        "Keycap_Velvet_Microfrost",
        "#2B2825",
        metallic=0.0,
        roughness=0.18,
        transmission=0.0,
        ior=1.46,
        alpha=1.0,
    )
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    for socket_name, value in (
        ("Sheen Weight", 0.22),
        ("Sheen Roughness", 0.55),
        ("Specular IOR Level", 0.18),
    ):
        if socket_name in bsdf.inputs:
            bsdf.inputs[socket_name].default_value = value
    texcoord = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    bump = nodes.new("ShaderNodeBump")
    noise.inputs["Scale"].default_value = 850.0
    noise.inputs["Detail"].default_value = 2.0
    noise.inputs["Roughness"].default_value = 0.70
    bump.inputs["Strength"].default_value = 0.06
    bump.inputs["Distance"].default_value = 0.000006
    links.new(texcoord.outputs["Generated"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    material["finish"] = "fine velvet microfrost"
    material["roughness_target"] = 0.18
    return material


def _make_materials() -> dict[str, bpy.types.Material]:
    return {
        "pc_lower": _transparent_pc("Switch_PC_Lower_Clear", MATERIAL_HEX["pc_clear"]),
        "pc_upper": _transparent_pc("Switch_PC_Upper_Clear", MATERIAL_HEX["pc_clear"]),
        "gold": principled_material(
            "Switch_Stem_Gold",
            "#D8A93B",
            metallic=1.0,
            roughness=0.18,
        ),
        "copper": principled_material(
            "Switch_Spring_Copper",
            MATERIAL_HEX["copper"],
            metallic=1.0,
            roughness=0.22,
        ),
        "brass": principled_material(
            "Switch_Contact_Brass",
            MATERIAL_HEX["brass"],
            metallic=1.0,
            roughness=0.24,
        ),
        "glass": _polished_smoked_glass(),
        "frost": _velvet_microfrost(),
        "champagne": _satin_champagne_metal(),
        "titanium": _matte_titanium_metal(),
        "hero": _brushed_champagne_metal(),
    }


def _scene_object(name: str, mesh: bpy.types.Mesh) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _loop_object(
    name: str,
    loops: list[list[Vector]],
    material: bpy.types.Material,
    *,
    close: bool = True,
) -> bpy.types.Object:
    mesh = mesh_from_loops(name, loops, close=close)
    mesh.materials.append(material)
    return _scene_object(name, mesh)


def _join_to_mesh(name: str, parts: list[bpy.types.Object]) -> bpy.types.Mesh:
    if not parts:
        raise ValueError("at least one mesh part is required")
    bpy.ops.object.select_all(action="DESELECT")
    for part in parts:
        part.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.context.view_layer.update()
    bpy.ops.object.join()
    joined = bpy.context.object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    minimum_z = min(vertex.co.z for vertex in joined.data.vertices)
    if abs(minimum_z) > 1e-10:
        for vertex in joined.data.vertices:
            vertex.co.z -= minimum_z
    joined.data.name = name
    joined.data.validate()
    joined.data.update()
    mesh = joined.data
    bpy.data.objects.remove(joined, do_unlink=True)
    return mesh


def _lower_housing(material: bpy.types.Material) -> bpy.types.Object:
    segments = 8
    loops = [
        rounded_rectangle_points(0.0144, 0.0144, 0.00115, 0.0, segments),
        rounded_rectangle_points(0.0144, 0.0144, 0.00115, 0.0042, segments),
        rounded_rectangle_points(0.0128, 0.0128, 0.00072, 0.0042, segments),
        rounded_rectangle_points(0.0128, 0.0128, 0.00072, 0.00055, segments),
    ]
    return _loop_object("Switch_Lower_Housing", loops, material)


def _upper_housing(material: bpy.types.Material) -> bpy.types.Object:
    segments = 8
    loops = [
        rounded_rectangle_points(0.0140, 0.0140, 0.00105, 0.00425, segments),
        rounded_rectangle_points(0.0140, 0.0140, 0.00105, 0.0089, segments),
        rounded_rectangle_points(0.0134, 0.0134, 0.00105, 0.0095, segments),
        rounded_rectangle_points(0.0066, 0.0066, 0.00095, 0.0095, segments),
        rounded_rectangle_points(0.0066, 0.0066, 0.00095, 0.0089, segments),
        rounded_rectangle_points(0.0126, 0.0126, 0.00070, 0.0048, segments),
    ]
    return _loop_object("Switch_Upper_Housing", loops, material)


def _cross_stem(material: bpy.types.Material) -> bpy.types.Object:
    def outline(half_width: float, arm_half_width: float, z: float) -> list[Vector]:
        return [
            Vector((-arm_half_width, -half_width, z)),
            Vector((arm_half_width, -half_width, z)),
            Vector((arm_half_width, -arm_half_width, z)),
            Vector((half_width, -arm_half_width, z)),
            Vector((half_width, arm_half_width, z)),
            Vector((arm_half_width, arm_half_width, z)),
            Vector((arm_half_width, half_width, z)),
            Vector((-arm_half_width, half_width, z)),
            Vector((-arm_half_width, arm_half_width, z)),
            Vector((-half_width, arm_half_width, z)),
            Vector((-half_width, -arm_half_width, z)),
            Vector((-arm_half_width, -arm_half_width, z)),
        ]

    loops = [
        outline(0.0019, 0.00060, 0.00455),
        outline(0.0021, 0.000625, 0.00480),
        outline(0.0021, 0.000625, 0.00990),
        outline(0.00185, 0.00055, SWITCH_HEIGHT),
    ]
    return _loop_object("Switch_Gold_Cross_Stem", loops, material)


def _helix_spring(material: bpy.types.Material) -> bpy.types.Object:
    turns = 8
    path_steps = turns * 48
    radial_steps = 10
    coil_radius = 0.00315
    wire_radius = 0.00016
    z_start = 0.00095
    z_end = 0.00885

    def center(t: float) -> Vector:
        angle = 2.0 * math.pi * turns * t
        return Vector(
            (
                coil_radius * math.cos(angle),
                coil_radius * math.sin(angle),
                z_start + (z_end - z_start) * t,
            )
        )

    vertices: list[Vector] = []
    faces: list[tuple[int, ...]] = []
    epsilon = 1.0 / path_steps
    for path_index in range(path_steps + 1):
        t = path_index / path_steps
        point = center(t)
        if path_index == 0:
            tangent = center(t + epsilon) - point
        elif path_index == path_steps:
            tangent = point - center(t - epsilon)
        else:
            tangent = center(t + epsilon) - center(t - epsilon)
        tangent.normalize()
        angle = 2.0 * math.pi * turns * t
        normal = Vector((math.cos(angle), math.sin(angle), 0.0))
        binormal = tangent.cross(normal).normalized()
        for radial_index in range(radial_steps):
            radial_angle = 2.0 * math.pi * radial_index / radial_steps
            offset = wire_radius * (
                math.cos(radial_angle) * normal + math.sin(radial_angle) * binormal
            )
            vertices.append(point + offset)

    for path_index in range(path_steps):
        for radial_index in range(radial_steps):
            next_radial = (radial_index + 1) % radial_steps
            a = path_index * radial_steps + radial_index
            b = path_index * radial_steps + next_radial
            c = (path_index + 1) * radial_steps + next_radial
            d = (path_index + 1) * radial_steps + radial_index
            faces.append((a, b, c, d))
    faces.append(tuple(reversed(range(radial_steps))))
    offset = path_steps * radial_steps
    faces.append(tuple(offset + index for index in range(radial_steps)))

    mesh = bpy.data.meshes.new("Switch_Copper_8Turn_Helix")
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material)
    mesh.update()
    for polygon in mesh.polygons[:path_steps * radial_steps]:
        polygon.use_smooth = True
    return _scene_object("Switch_Copper_8Turn_Helix", mesh)


def _contact_leaf(material: bpy.types.Material) -> bpy.types.Object:
    centers = [
        Vector((-0.0050, -0.00355, 0.00115)),
        Vector((-0.0025, -0.00355, 0.00115)),
        Vector((0.0000, -0.00355, 0.00165)),
        Vector((0.0025, -0.00355, 0.00220)),
        Vector((0.0050, -0.00355, 0.00255)),
    ]
    width = 0.0011
    thickness = 0.00014
    vertices: list[Vector] = []
    faces: list[tuple[int, ...]] = []
    for index, point in enumerate(centers):
        if index == 0:
            tangent = centers[1] - point
        elif index == len(centers) - 1:
            tangent = point - centers[index - 1]
        else:
            tangent = centers[index + 1] - centers[index - 1]
        tangent.normalize()
        normal = Vector((-tangent.z, 0.0, tangent.x)).normalized()
        across = Vector((0.0, 1.0, 0.0))
        vertices.extend(
            [
                point - across * width * 0.5 - normal * thickness * 0.5,
                point + across * width * 0.5 - normal * thickness * 0.5,
                point + across * width * 0.5 + normal * thickness * 0.5,
                point - across * width * 0.5 + normal * thickness * 0.5,
            ]
        )
    for index in range(len(centers) - 1):
        for corner in range(4):
            next_corner = (corner + 1) % 4
            a = index * 4 + corner
            b = index * 4 + next_corner
            c = (index + 1) * 4 + next_corner
            d = (index + 1) * 4 + corner
            faces.append((a, b, c, d))
    faces.append((3, 2, 1, 0))
    offset = (len(centers) - 1) * 4
    faces.append((offset, offset + 1, offset + 2, offset + 3))

    mesh = bpy.data.meshes.new("Switch_Brass_Contact_Leaf")
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material)
    mesh.update()
    return _scene_object("Switch_Brass_Contact_Leaf", mesh)


def _build_switch_mesh(materials: dict[str, bpy.types.Material]) -> bpy.types.Mesh:
    parts = [
        _lower_housing(materials["pc_lower"]),
        _upper_housing(materials["pc_upper"]),
        _cross_stem(materials["gold"]),
        _helix_spring(materials["copper"]),
        _contact_leaf(materials["brass"]),
    ]
    for side in (-1.0, 1.0):
        parts.append(
            rounded_box(
                f"Switch_PC_Clip_{'L' if side < 0.0 else 'R'}",
                (0.0010, 0.0038, 0.0014),
                (side * 0.00735, 0.0, 0.0025),
                materials["pc_lower"],
                bevel=0.00012,
                segments=2,
            )
        )
    mesh = _join_to_mesh("Switch_Shared_HighDetail_Mesh", parts)
    mesh["spring_turns"] = 8
    mesh["height_m"] = SWITCH_HEIGHT
    mesh["construction"] = "PC shells, gold cross, copper helix, brass contact"
    return mesh


def _assign_keycap_finishes(
    mesh: bpy.types.Mesh,
    glass: bpy.types.Material,
    frost: bpy.types.Material,
    *,
    loop_count: int,
    outer_loop_index: int = 5,
) -> None:
    if loop_count < 2 or len(mesh.vertices) % loop_count:
        raise ValueError("keycap loop topology is invalid")
    loop_size = len(mesh.vertices) // loop_count
    side_face_count = (loop_count - 1) * loop_size
    if len(mesh.polygons) != side_face_count + 2:
        raise ValueError("keycap face topology is invalid")

    mesh.materials.clear()
    mesh.materials.append(glass)
    mesh.materials.append(frost)
    for polygon in mesh.polygons:
        polygon.material_index = 0
    for polygon in mesh.polygons[outer_loop_index * loop_size : side_face_count]:
        polygon.material_index = 1
    mesh.polygons[-1].material_index = 1
    mesh["shell_material"] = glass.name
    mesh["finger_zone_material"] = frost.name
    mesh.update()


def _single_material_mesh_copy(
    source: bpy.types.Mesh,
    name: str,
    material: bpy.types.Material,
) -> bpy.types.Mesh:
    mesh = source.copy()
    mesh.name = name
    mesh.materials.clear()
    mesh.materials.append(material)
    for polygon in mesh.polygons:
        polygon.material_index = 0
    mesh["finish_override"] = material.get("finish", material.name)
    mesh.update()
    return mesh


def _build_keycap_mesh(
    glass: bpy.types.Material,
    frost: bpy.types.Material,
) -> bpy.types.Mesh:
    segments = 10
    loops = [
        rounded_rectangle_points(UNIT - 0.00070, UNIT - 0.00070, 0.00100, 0.0, segments),
        rounded_rectangle_points(UNIT, UNIT, 0.00135, 0.00032, segments),
        rounded_rectangle_points(UNIT - 0.00070, UNIT - 0.00070, 0.00125, 0.00065, segments),
        rounded_rectangle_points(UNIT - 0.00150, UNIT - 0.00150, 0.00125, 0.00695, segments),
        rounded_rectangle_points(UNIT - 0.00210, UNIT - 0.00210, 0.00130, 0.00775, segments),
        rounded_rectangle_points(UNIT - 0.00270, UNIT - 0.00270, 0.00130, KEYCAP_HEIGHT, segments),
        rounded_rectangle_points(0.01520, 0.01520, 0.00125, 0.00817, segments),
        rounded_rectangle_points(0.01280, 0.01280, 0.00115, 0.00810, segments),
        rounded_rectangle_points(0.00950, 0.00950, 0.00100, 0.00800, segments),
        rounded_rectangle_points(0.00550, 0.00550, 0.00080, 0.00788, segments),
        rounded_rectangle_points(0.00120, 0.00120, 0.00025, 0.00780, segments),
    ]
    mesh = mesh_from_loops("Keycap_Smoked_Amber_Shared_Mesh", loops, close=True)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    _assign_keycap_finishes(mesh, glass, frost, loop_count=len(loops))
    mesh.update()
    for polygon in mesh.polygons:
        polygon.use_smooth = polygon.center.z > 1e-7
    mesh.validate()
    mesh["height_m"] = KEYCAP_HEIGHT
    mesh["top"] = "subtly concave dished surface"
    mesh["edge"] = "rounded CNC bevel"
    return mesh


def _build_spacebar_mesh(
    glass: bpy.types.Material,
    frost: bpy.types.Material,
) -> bpy.types.Mesh:
    width = 6.25 * UNIT
    depth = UNIT
    segments = 10
    loops = [
        rounded_rectangle_points(width - 0.00070, depth - 0.00070, 0.00100, 0.0, segments),
        rounded_rectangle_points(width, depth, 0.00135, 0.00032, segments),
        rounded_rectangle_points(width - 0.00070, depth - 0.00070, 0.00125, 0.00065, segments),
        rounded_rectangle_points(width - 0.00150, depth - 0.00150, 0.00125, 0.00695, segments),
        rounded_rectangle_points(width - 0.00210, depth - 0.00210, 0.00130, 0.00775, segments),
        rounded_rectangle_points(width - 0.00270, depth - 0.00270, 0.00130, KEYCAP_HEIGHT, segments),
        rounded_rectangle_points(width * 0.80, 0.01520, 0.00125, 0.00817, segments),
        rounded_rectangle_points(width * 0.67, 0.01280, 0.00115, 0.00810, segments),
        rounded_rectangle_points(width * 0.50, 0.00950, 0.00100, 0.00800, segments),
        rounded_rectangle_points(width * 0.29, 0.00550, 0.00080, 0.00788, segments),
        rounded_rectangle_points(width * 0.06, 0.00120, 0.00025, 0.00780, segments),
    ]
    mesh = mesh_from_loops("Keycap_Spacebar_6p25u_Mesh", loops, close=True)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    _assign_keycap_finishes(mesh, glass, frost, loop_count=len(loops))
    mesh.update()
    for polygon in mesh.polygons:
        polygon.use_smooth = polygon.center.z > 1e-7
    mesh.validate()
    mesh["height_m"] = KEYCAP_HEIGHT
    mesh["width_m"] = width
    mesh["construction"] = "unstretched 6.25u rounded spacebar"
    return mesh


def _stepped_plate(
    name: str,
    width: float,
    depth: float,
    radius: float,
    bottom_z: float,
    height: float,
    bevel: float,
    material: bpy.types.Material,
) -> bpy.types.Object:
    bevel = min(bevel, height * 0.45)
    segments = 10
    loops = [
        rounded_rectangle_points(
            width - 2.0 * bevel,
            depth - 2.0 * bevel,
            max(radius - bevel, bevel * 0.5),
            bottom_z,
            segments,
        ),
        rounded_rectangle_points(width, depth, radius, bottom_z + bevel, segments),
        rounded_rectangle_points(width, depth, radius, bottom_z + height - bevel, segments),
        rounded_rectangle_points(
            width - 2.0 * bevel,
            depth - 2.0 * bevel,
            max(radius - bevel, bevel * 0.5),
            bottom_z + height,
            segments,
        ),
    ]
    return _loop_object(name, loops, material)


def _build_hero_mesh(material: bpy.types.Material) -> bpy.types.Mesh:
    hero_width = HERO_KEY.width_u * UNIT
    parts = [
        _stepped_plate(
            "Hero_Base_Metal_Keycap",
            hero_width,
            UNIT,
            0.00160,
            0.0,
            0.00680,
            0.00055,
            material,
        ),
        _stepped_plate(
            "Hero_Relief_Layer_1",
            0.03650,
            0.01600,
            0.00140,
            0.00665,
            0.00060,
            0.00016,
            material,
        ),
        _stepped_plate(
            "Hero_Relief_Layer_2",
            0.03100,
            0.01360,
            0.00120,
            0.00715,
            0.00060,
            0.00016,
            material,
        ),
        _stepped_plate(
            "Hero_Relief_Layer_3",
            0.02550,
            0.01120,
            0.00100,
            0.00765,
            0.00060,
            0.00016,
            material,
        ),
        _stepped_plate(
            "Hero_Relief_Layer_4",
            0.02000,
            0.00880,
            0.00090,
            0.00815,
            HERO_KEYCAP_HEIGHT - 0.00815,
            0.00018,
            material,
        ),
    ]
    mesh = _join_to_mesh("Hero_Step_Enter_Mesh", parts)
    mesh["relief_layers"] = 4
    mesh["height_m"] = HERO_KEYCAP_HEIGHT
    mesh["width_m"] = hero_width
    return mesh


def _resolve_collection(name: str, supplied: bpy.types.Collection | None) -> bpy.types.Collection:
    if supplied is not None:
        if not isinstance(supplied, bpy.types.Collection):
            raise TypeError(f"{name} collection must be a bpy.types.Collection")
        return supplied
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(collection)
    return collection


def _place_instance(
    name: str,
    mesh: bpy.types.Mesh,
    collection: bpy.types.Collection,
    root: bpy.types.Object,
    key,
    rest_z: float,
    *,
    scale_x: float = 1.0,
    is_hero: bool = False,
) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.parent = root
    obj.location = (key.x, key.y, rest_z)
    obj.scale = (scale_x, 1.0, 1.0)
    obj["key_uid"] = key.uid
    obj["width_u"] = key.width_u
    obj["is_hero"] = is_hero
    obj["rest_z_m"] = rest_z
    return obj


def build_switches_keycaps(root, collections=None) -> dict:
    """Build shared switch/keycap meshes and place all 67 layout positions.

    ``collections`` may optionally map ``switches``, ``keycaps``, and ``hero`` to
    existing Blender collections.  Missing entries use same-named collections.
    """
    if not isinstance(root, bpy.types.Object):
        raise TypeError("root must be a bpy.types.Object")
    if collections is None:
        supplied: Mapping[str, bpy.types.Collection] = {}
    elif isinstance(collections, Mapping):
        supplied = collections
    else:
        raise TypeError("collections must be a mapping or None")

    switch_collection = _resolve_collection("Switches", supplied.get("switches"))
    keycap_collection = _resolve_collection("Keycaps", supplied.get("keycaps"))
    hero_collection = _resolve_collection("Hero_Keys", supplied.get("hero"))

    materials = _make_materials()
    switch_mesh = _build_switch_mesh(materials)
    keycap_mesh = _build_keycap_mesh(materials["glass"], materials["frost"])
    spacebar_mesh = _build_spacebar_mesh(materials["glass"], materials["frost"])
    esc_keycap_mesh = _single_material_mesh_copy(
        keycap_mesh,
        "Keycap_ESC_Satin_Cold_Champagne_Mesh",
        materials["champagne"],
    )
    arrow_keycap_mesh = _single_material_mesh_copy(
        keycap_mesh,
        "Keycap_Arrow_Matte_Titanium_Mesh",
        materials["titanium"],
    )
    hero_mesh = _build_hero_mesh(materials["hero"])

    switches = [
        _place_instance(
            f"Switch_{key.uid}",
            switch_mesh,
            switch_collection,
            root,
            key,
            SWITCH_REST_Z,
            is_hero=key.hero,
        )
        for key in KEYS
    ]
    keycaps = []
    for key in GLASS_KEYS:
        is_spacebar = key.name == "Space" and abs(key.width_u - 6.25) < 1e-9
        if is_spacebar:
            cap_mesh = spacebar_mesh
        elif key.uid == _ESC_KEY_UID:
            cap_mesh = esc_keycap_mesh
        elif key.uid in _ARROW_KEY_UIDS:
            cap_mesh = arrow_keycap_mesh
        else:
            cap_mesh = keycap_mesh
        cap = _place_instance(
            f"Keycap_{key.uid}",
            cap_mesh,
            keycap_collection,
            root,
            key,
            KEYCAP_REST_Z,
            scale_x=1.0 if is_spacebar else key.width_u,
            is_hero=False,
        )
        if is_spacebar:
            cap["mesh_construction"] = "unstretched 6.25u rounded mesh"
        keycaps.append(cap)
    hero = _place_instance(
        "Hero_Step_Enter",
        hero_mesh,
        hero_collection,
        root,
        HERO_KEY,
        KEYCAP_REST_Z,
        is_hero=True,
    )
    hero["relief_layers"] = 4

    bpy.ops.object.select_all(action="DESELECT")
    return {
        "switches": switches,
        "keycaps": keycaps,
        "hero": hero,
        "switch_mesh": switch_mesh,
        "keycap_mesh": keycap_mesh,
        "spacebar_mesh": spacebar_mesh,
        "esc_keycap_mesh": esc_keycap_mesh,
        "arrow_keycap_mesh": arrow_keycap_mesh,
    }
