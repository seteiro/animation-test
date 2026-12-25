"""Contact, clearance, and rig-scale helpers for procedural Blender scenes.

All geometry queries are performed in world space on evaluated meshes, so
modifiers and armature deformation are included.  ``bpy`` is imported lazily
to keep this module usable by static tooling and ``py_compile``.
"""

from __future__ import annotations

import math
from typing import Iterable


def _as_object_list(objs: Iterable | object | None) -> list:
    if objs is None:
        return []
    if isinstance(objs, (str, bytes)):
        raise TypeError("objs must be a Blender object or an iterable of objects")
    try:
        return list(objs)
    except TypeError:
        return [objs]


def _evaluated_world_geometry(obj, depsgraph):
    """Return ``(vertices, polygons, bvh)`` for one evaluated MESH object."""
    import bpy
    from mathutils.bvhtree import BVHTree

    if getattr(obj, "type", None) != "MESH":
        raise TypeError(f"expected a MESH object, got {getattr(obj, 'type', None)!r}")

    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    if mesh is None:
        evaluated.to_mesh_clear()
        raise ValueError(f"could not evaluate mesh: {obj.name}")

    try:
        if not mesh.vertices or not mesh.polygons:
            raise ValueError(f"mesh has no renderable faces: {obj.name}")

        matrix = evaluated.matrix_world
        vertices = [matrix @ vertex.co for vertex in mesh.vertices]
        polygons = [tuple(polygon.vertices) for polygon in mesh.polygons]
        bvh = BVHTree.FromPolygons(
            vertices,
            polygons,
            all_triangles=False,
            epsilon=1.0e-7,
        )
        return vertices, polygons, bvh
    finally:
        evaluated.to_mesh_clear()


def evaluated_world_bvh(objs):
    """Build one world-space BVH per evaluated MESH object.

    Parameters
    ----------
    objs:
        A single Blender object or an iterable of objects.  Non-MESH objects
        are ignored so callers may pass a mixed collection directly.

    Returns
    -------
    list[tuple[object, object]]
        ``(source_object, world_space_bvh)`` pairs.  The source object is kept
        for naming and audit reports; the BVH already includes all modifiers.
    """
    import bpy

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    result = []
    seen = set()

    for obj in _as_object_list(objs):
        if getattr(obj, "type", None) != "MESH":
            continue
        pointer = obj.as_pointer()
        if pointer in seen:
            continue
        seen.add(pointer)
        _, _, bvh = _evaluated_world_geometry(obj, depsgraph)
        result.append((obj, bvh))

    return result


def bvh_overlap_count(objs_a, objs_b) -> int:
    """Return the number of intersecting triangle pairs between two groups.

    This is a fast broad-phase contact signal, not a physical simulation.  A
    non-zero result means at least one evaluated surface intersection exists.
    """
    bvhs_a = evaluated_world_bvh(objs_a)
    bvhs_b = evaluated_world_bvh(objs_b)
    overlap_count = 0

    for _, bvh_a in bvhs_a:
        for _, bvh_b in bvhs_b:
            overlap_count += len(bvh_a.overlap(bvh_b))

    return overlap_count


def _minimum_sampled_surface_distance(vertices_a, bvh_b, vertices_b, bvh_a) -> float:
    minimum = math.inf

    for point in vertices_a:
        nearest = bvh_b.find_nearest(point)
        if nearest[0] is not None:
            minimum = min(minimum, float(nearest[3]))

    for point in vertices_b:
        nearest = bvh_a.find_nearest(point)
        if nearest[0] is not None:
            minimum = min(minimum, float(nearest[3]))

    return minimum


def surface_clearance_shift(
    obj,
    blockers,
    clearance: float = 0.0,
    direction=(0.0, 0.0, 1.0),
    max_shift: float = 10.0,
    step: float = 0.02,
    tolerance: float = 1.0e-5,
    max_iterations: int = 10000,
):
    """Move ``obj`` along a world-space direction until it clears blockers.

    The function first removes any BVH overlap, then continues until the
    sampled surface-to-surface distance reaches ``clearance``.  ``direction``
    must point away from the blocking geometry; this helper does not guess an
    explosion normal.  It is intended for feet, props, decals, and simple
    contact repairs rather than general collision solving.

    Returns a dictionary containing ``passed``, ``shift``, ``overlap_count``,
    ``surface_distance``, ``iterations``, and ``direction``.
    """
    import bpy
    from mathutils import Vector

    if getattr(obj, "type", None) != "MESH":
        raise TypeError("obj must be a MESH object")
    if clearance < 0.0:
        raise ValueError("clearance must be non-negative")
    if max_shift <= 0.0 or step <= 0.0 or tolerance < 0.0:
        raise ValueError("max_shift and step must be positive; tolerance must be non-negative")
    if max_iterations <= 0:
        raise ValueError("max_iterations must be positive")

    world_direction = Vector(direction)
    if world_direction.length_squared < 1.0e-16:
        raise ValueError("direction must be non-zero")
    world_direction.normalize()

    blocker_items = evaluated_world_bvh(blockers)
    if not blocker_items:
        return {
            "passed": True,
            "shift": 0.0,
            "overlap_count": 0,
            "surface_distance": math.inf,
            "iterations": 0,
            "direction": tuple(world_direction),
        }

    blocker_geometry = []
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for blocker, _ in blocker_items:
        vertices, polygons, bvh = _evaluated_world_geometry(blocker, depsgraph)
        blocker_geometry.append((vertices, polygons, bvh))

    total_shift = 0.0
    overlap_count = 0
    surface_distance = math.inf
    iterations = 0

    for iterations in range(1, max_iterations + 1):
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        vertices, polygons, bvh = _evaluated_world_geometry(obj, depsgraph)

        overlap_count = sum(len(bvh.overlap(blocker_bvh)) for _, _, blocker_bvh in blocker_geometry)
        surface_distance = math.inf
        for blocker_vertices, blocker_polygons, blocker_bvh in blocker_geometry:
            surface_distance = min(
                surface_distance,
                _minimum_sampled_surface_distance(
                    vertices,
                    blocker_bvh,
                    blocker_vertices,
                    bvh,
                ),
            )

        if overlap_count == 0 and surface_distance >= clearance - tolerance:
            break

        if total_shift >= max_shift - tolerance:
            break

        delta = step
        if overlap_count == 0 and math.isfinite(surface_distance):
            delta = max(step, clearance - surface_distance + step * 0.25)
        delta = min(delta, max_shift - total_shift)

        matrix_world = obj.matrix_world.copy()
        matrix_world.translation += world_direction * delta
        obj.matrix_world = matrix_world
        total_shift += delta
    else:
        iterations = max_iterations

    passed = (
        overlap_count == 0
        and surface_distance >= clearance - tolerance
        and total_shift <= max_shift + tolerance
    )

    return {
        "passed": bool(passed),
        "shift": float(total_shift),
        "overlap_count": int(overlap_count),
        "surface_distance": float(surface_distance),
        "iterations": int(iterations),
        "direction": tuple(float(value) for value in world_direction),
    }


def verify_decal_outside_surface(
    decal_obj,
    surface_objs,
    min_offset: float = 0.0,
    max_offset: float | None = None,
    tolerance: float = 1.0e-4,
    sample_stride: int = 1,
):
    """Verify that decal vertices sit outside a closed surface.

    Each sampled decal vertex is projected onto the nearest evaluated surface
    point.  The signed offset along that surface's outward normal detects
    buried eyes, mouths, badges, and other face-applied geometry.  The surface
    must have consistent outward normals; open or double-sided surfaces are
    not suitable for this signed-distance test.

    Returns a report dictionary with ``passed``, ``overlap_pairs``,
    ``min_signed_offset``, ``max_signed_offset``, ``checked_vertices``, and
    ``offending_vertices``.
    """
    import bpy

    if getattr(decal_obj, "type", None) != "MESH":
        raise TypeError("decal_obj must be a MESH object")
    if sample_stride <= 0:
        raise ValueError("sample_stride must be positive")
    if min_offset < 0.0:
        raise ValueError("min_offset must be non-negative")
    if max_offset is not None and max_offset < min_offset:
        raise ValueError("max_offset must be greater than or equal to min_offset")

    surface_items = evaluated_world_bvh(surface_objs)
    if not surface_items:
        return {
            "passed": False,
            "min_signed_offset": None,
            "max_signed_offset": None,
            "checked_vertices": 0,
            "offending_vertices": [],
            "reason": "no surface meshes supplied",
        }

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    decal_vertices, _, decal_bvh = _evaluated_world_geometry(decal_obj, depsgraph)
    sampled = [
        (vertex_index, decal_vertices[vertex_index])
        for vertex_index in range(0, len(decal_vertices), sample_stride)
    ]
    overlap_pairs = sum(
        len(decal_bvh.overlap(surface_bvh)) for _, surface_bvh in surface_items
    )

    minimum = math.inf
    maximum = -math.inf
    offending = []

    for vertex_index, point in sampled:
        nearest_location = None
        nearest_normal = None
        nearest_distance = math.inf

        for _, surface_bvh in surface_items:
            location, normal, _, distance = surface_bvh.find_nearest(point)
            if location is not None and distance < nearest_distance:
                nearest_location = location
                nearest_normal = normal
                nearest_distance = distance

        if nearest_location is None or nearest_normal is None:
            offending.append({"vertex": vertex_index, "reason": "no nearest surface point"})
            continue

        normal = nearest_normal.normalized()
        signed_offset = float((point - nearest_location).dot(normal))
        minimum = min(minimum, signed_offset)
        maximum = max(maximum, signed_offset)

        below = signed_offset < min_offset - tolerance
        above = max_offset is not None and signed_offset > max_offset + tolerance
        if below or above:
            offending.append(
                {
                    "vertex": vertex_index,
                    "signed_offset": signed_offset,
                    "surface_distance": float(nearest_distance),
                    "reason": "below_min_offset" if below else "above_max_offset",
                }
            )

    passed = bool(sampled) and not offending and overlap_pairs == 0
    return {
        "passed": passed,
        "overlap_pairs": int(overlap_pairs),
        "min_signed_offset": None if not math.isfinite(minimum) else float(minimum),
        "max_signed_offset": None if not math.isfinite(maximum) else float(maximum),
        "checked_vertices": len(sampled),
        "offending_vertices": offending[:32],
        "offending_count": len(offending),
    }


def enable_average_inherit_scale(rig, bone_names=None) -> list[str]:
    """Force ``inherit_scale='AVERAGE'`` on the requested pose bones.

    ``bone_names=None`` updates every pose bone.  Missing names raise instead
    of failing silently, which keeps rig contracts auditable.
    """
    if getattr(rig, "type", None) != "ARMATURE":
        raise TypeError("rig must be an ARMATURE object")

    if bone_names is None:
        names = [bone.name for bone in rig.pose.bones]
    elif isinstance(bone_names, str):
        names = [bone_names]
    else:
        names = list(bone_names)

    missing = [name for name in names if name not in rig.pose.bones]
    if missing:
        raise ValueError(f"bones not found on rig {rig.name!r}: {', '.join(missing)}")

    changed = []
    for name in names:
        pose_bone = rig.pose.bones[name]
        pose_bone.inherit_scale = "AVERAGE"
        changed.append(name)

    return changed
