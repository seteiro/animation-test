"""Small Blender 4.3 helpers shared by the procedural build modules."""
from __future__ import annotations

import math
from typing import Iterable, Sequence

import bpy
from mathutils import Vector

from film_spec import ROOT_TILT_RADIANS, ROOT_Z


def srgb_to_linear(value: float) -> float:
    value = value / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def hex_rgba(value: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    value = value.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"expected #RRGGBB, got {value!r}")
    return tuple(srgb_to_linear(int(value[i : i + 2], 16)) for i in (0, 2, 4)) + (alpha,)


def principled_material(
    name: str,
    color: str | Sequence[float],
    *,
    metallic: float = 0.0,
    roughness: float = 0.4,
    transmission: float = 0.0,
    ior: float = 1.45,
    emission: str | Sequence[float] | None = None,
    emission_strength: float = 0.0,
    alpha: float = 1.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    base = hex_rgba(color, alpha) if isinstance(color, str) else tuple(color)
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["IOR"].default_value = ior
    bsdf.inputs["Alpha"].default_value = alpha
    if "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    else:
        bsdf.inputs["Transmission"].default_value = transmission
    if emission is not None:
        emit = hex_rgba(emission) if isinstance(emission, str) else tuple(emission)
        bsdf.inputs["Emission Color"].default_value = emit
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    mat.diffuse_color = base
    return mat


def emission_material(name: str, color: str, initial_strength: float = 0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    value = nodes.new("ShaderNodeValue")
    value.name = "Pulse_Value"
    value.label = "Frame-locked LED pulse"
    value.outputs[0].default_value = initial_strength
    emit.inputs["Color"].default_value = hex_rgba(color)
    links.new(value.outputs[0], emit.inputs["Strength"])
    links.new(emit.outputs[0], out.inputs["Surface"])
    return mat, value


def apply_modifier(obj: bpy.types.Object, modifier: bpy.types.Modifier) -> None:
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=modifier.name)


def rounded_box(
    name: str,
    dimensions: Sequence[float],
    location: Sequence[float],
    material: bpy.types.Material | None = None,
    *,
    bevel: float = 0.001,
    segments: int = 3,
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0.0:
        modifier = obj.modifiers.new("Precision_Bevel", "BEVEL")
        modifier.width = min(bevel, min(dimensions) * 0.45)
        modifier.segments = segments
        modifier.limit_method = "ANGLE"
        apply_modifier(obj, modifier)
    if material is not None:
        obj.data.materials.append(material)
    if parent is not None:
        obj.parent = parent
    obj.location = location
    return obj


def cylinder(
    name: str,
    radius: float,
    depth: float,
    location: Sequence[float],
    material: bpy.types.Material | None = None,
    *,
    vertices: int = 64,
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=(0, 0, 0))
    obj = bpy.context.object
    obj.name = name
    if material is not None:
        obj.data.materials.append(material)
    if parent is not None:
        obj.parent = parent
    obj.location = location
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


def uv_sphere(
    name: str,
    radius: float,
    location: Sequence[float],
    material: bpy.types.Material | None = None,
    *,
    segments: int = 24,
    rings: int = 12,
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=rings, radius=radius, location=(0, 0, 0))
    obj = bpy.context.object
    obj.name = name
    if material is not None:
        obj.data.materials.append(material)
    if parent is not None:
        obj.parent = parent
    obj.location = location
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


def torus(
    name: str,
    major_radius: float,
    minor_radius: float,
    location: Sequence[float],
    material: bpy.types.Material | None = None,
    *,
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_torus_add(
        major_radius=major_radius,
        minor_radius=minor_radius,
        major_segments=64,
        minor_segments=8,
        location=(0, 0, 0),
    )
    obj = bpy.context.object
    obj.name = name
    if material is not None:
        obj.data.materials.append(material)
    if parent is not None:
        obj.parent = parent
    obj.location = location
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


def create_keyboard_root() -> bpy.types.Object:
    root = bpy.data.objects.new("Keyboard_Root", None)
    bpy.context.collection.objects.link(root)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.04
    root.location = (0.0, 0.0, ROOT_Z)
    root.rotation_euler = (ROOT_TILT_RADIANS, 0.0, 0.0)
    root["contract"] = "All parts local; root-only 5 degree ergonomic tilt"
    root["unit_metres"] = 0.01905
    return root


def link_object_only(obj: bpy.types.Object, collection: bpy.types.Collection) -> None:
    for old in list(obj.users_collection):
        old.objects.unlink(obj)
    collection.objects.link(obj)


def animate_location(
    obj: bpy.types.Object,
    frame: int,
    location: Sequence[float],
    interpolation: str = "BEZIER",
) -> None:
    obj.location = location
    obj.keyframe_insert(data_path="location", frame=frame, group="Assembly")
    for curve in obj.animation_data.action.fcurves:
        for point in curve.keyframe_points:
            point.interpolation = interpolation


def animate_rotation(
    obj: bpy.types.Object,
    frame: int,
    rotation: Sequence[float],
    interpolation: str = "BEZIER",
) -> None:
    obj.rotation_euler = rotation
    obj.keyframe_insert(data_path="rotation_euler", frame=frame, group="Mechanism")
    for curve in obj.animation_data.action.fcurves:
        for point in curve.keyframe_points:
            point.interpolation = interpolation


def animate_value(node, frame: int, value: float, interpolation: str = "BEZIER") -> None:
    node.outputs[0].default_value = value
    node.outputs[0].keyframe_insert(data_path="default_value", frame=frame)
    if node.id_data.animation_data and node.id_data.animation_data.action:
        for curve in node.id_data.animation_data.action.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = interpolation


def point_at(obj: bpy.types.Object, target: Sequence[float]) -> None:
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def add_area_light(
    name: str,
    location: Sequence[float],
    energy: float,
    color: str | Sequence[float],
    size: float,
    target: Sequence[float],
    *,
    shape: str = "DISK",
) -> bpy.types.Object:
    data = bpy.data.lights.new(name, "AREA")
    data.energy = energy
    data.shape = shape
    data.size = size
    data.color = hex_rgba(color)[:3] if isinstance(color, str) else tuple(color)
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    point_at(obj, target)
    return obj


def rounded_rectangle_points(width: float, depth: float, radius: float, z: float, segments: int = 8) -> list[Vector]:
    if radius <= 0.0:
        return [
            Vector((-width / 2, -depth / 2, z)),
            Vector((width / 2, -depth / 2, z)),
            Vector((width / 2, depth / 2, z)),
            Vector((-width / 2, depth / 2, z)),
        ]
    points: list[Vector] = []
    corners = (
        (width / 2 - radius, depth / 2 - radius, 0.0),
        (-width / 2 + radius, depth / 2 - radius, math.pi / 2),
        (-width / 2 + radius, -depth / 2 + radius, math.pi),
        (width / 2 - radius, -depth / 2 + radius, 3 * math.pi / 2),
    )
    for cx, cy, start in corners:
        for i in range(segments + 1):
            angle = start + (math.pi / 2) * i / segments
            points.append(Vector((cx + radius * math.cos(angle), cy + radius * math.sin(angle), z)))
    return points


def mesh_from_loops(name: str, loops: Sequence[Sequence[Vector]], close: bool = True) -> bpy.types.Mesh:
    verts = [vertex for loop in loops for vertex in loop]
    faces = []
    loop_size = len(loops[0])
    if any(len(loop) != loop_size for loop in loops):
        raise ValueError("all loops must have equal vertex counts")
    for layer in range(len(loops) - 1):
        for i in range(loop_size):
            j = (i + 1) % loop_size
            a = layer * loop_size + i
            b = layer * loop_size + j
            c = (layer + 1) * loop_size + j
            d = (layer + 1) * loop_size + i
            faces.append((a, b, c, d))
    if close:
        faces.append(tuple(reversed(range(loop_size))))
        offset = (len(loops) - 1) * loop_size
        faces.append(tuple(offset + i for i in range(loop_size)))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh
