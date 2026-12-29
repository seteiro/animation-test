"""Audit the integrated STEP-KEY 65 Blender scene.

Run with:
    /Applications/Blender.app/Contents/MacOS/Blender -b output/stepkey65.blend \
        --python tools/contact_audit.py

The script never saves the blend.  It writes output/audit_report.json and exits
nonzero if any check fails or warns.
"""
from __future__ import annotations

import json
import math
import sys
import traceback
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Sequence

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

SCRIPT_PATH = Path(__file__).resolve()
PROJECT_ROOT = SCRIPT_PATH.parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import film_spec as spec

POSITION_TOL = 1e-6
ROTATION_TOL = 1e-6
CONTACT_TOL = 1e-9
KNOB_ANGLE_TOL = 1e-3
KNOB_AXIS_TOL = 1e-3
PULSE_EPSILON = 1e-9
NDC_MIN = 0.03
NDC_MAX = 0.97
NDC_TOL = 1e-9
REPORT_PATH = PROJECT_ROOT / "output" / "audit_report.json"


def _close(a: float, b: float, tolerance: float = POSITION_TOL) -> bool:
    return math.isfinite(a) and math.isfinite(b) and abs(a - b) <= tolerance


def _json_safe(value: Any) -> Any:
    """Convert Blender values and non-finite floats to strict JSON values."""
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, Vector)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "to_list"):
        return [_json_safe(item) for item in value.to_list()]
    return str(value)


@contextmanager
def _frame_at(scene: bpy.types.Scene, frame: int) -> Iterator[None]:
    original = scene.frame_current
    scene.frame_set(int(frame))
    bpy.context.view_layer.update()
    try:
        yield
    finally:
        scene.frame_set(original)
        bpy.context.view_layer.update()


def _objects_with_prefix(prefix: str) -> list[bpy.types.Object]:
    return [obj for obj in bpy.data.objects if obj.name.startswith(prefix)]


def _exact_objects(name: str) -> list[bpy.types.Object]:
    return [obj for obj in bpy.data.objects if obj.name == name]


def _resolve_key_objects(
    prefix: str, keys: Sequence[spec.KeySpec]
) -> tuple[dict[str, bpy.types.Object], list[bpy.types.Object]]:
    """Resolve UID-suffixed names, with a spatial fallback for renamed assets."""
    objects = _objects_with_prefix(prefix)
    by_name = {obj.name: obj for obj in objects}
    resolved: dict[str, bpy.types.Object] = {}
    used: set[str] = set()

    for key in keys:
        obj = by_name.get(f"{prefix}{key.uid}")
        if obj is not None:
            resolved[key.uid] = obj
            used.add(obj.name)

    remaining_keys = [key for key in keys if key.uid not in resolved]
    remaining_objects = [obj for obj in objects if obj.name not in used]
    candidates: list[tuple[float, str, str, bpy.types.Object]] = []
    for key in remaining_keys:
        for obj in remaining_objects:
            distance = math.hypot(obj.location.x - key.x, obj.location.y - key.y)
            candidates.append((distance, key.uid, obj.name, obj))
    for _, uid, _, obj in sorted(candidates, key=lambda item: (item[0], item[1], item[2])):
        if uid not in resolved and obj.name not in used:
            resolved[uid] = obj
            used.add(obj.name)
    return resolved, objects


def _keycap_objects() -> tuple[dict[str, bpy.types.Object], list[bpy.types.Object]]:
    glass, objects = _resolve_key_objects("Keycap_", spec.GLASS_KEYS)
    hero_matches = _exact_objects("Hero_Step_Enter")
    if hero_matches:
        glass[spec.HERO_KEY.uid] = hero_matches[0]
    return glass, objects


def _world_bbox(obj: bpy.types.Object, depsgraph: bpy.types.Depsgraph) -> list[Vector]:
    evaluated = obj.evaluated_get(depsgraph)
    return [evaluated.matrix_world @ Vector(corner) for corner in evaluated.bound_box]


def _root_local_z_bounds(
    obj: bpy.types.Object, root: bpy.types.Object, depsgraph: bpy.types.Depsgraph
) -> tuple[float, float]:
    evaluated = obj.evaluated_get(depsgraph)
    root_world = root.evaluated_get(depsgraph).matrix_world
    to_root = root_world.inverted() @ evaluated.matrix_world
    corners = [to_root @ Vector(corner) for corner in evaluated.bound_box]
    return min(point.z for point in corners), max(point.z for point in corners)


class Audit:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []

    def run(self, check_id: str, function: Callable[[], tuple[bool, dict[str, Any]]]) -> None:
        try:
            passed, detail = function()
            status = "PASS" if passed else "FAIL"
        except Exception as exc:  # A broken scene should still produce a complete report.
            status = "FAIL"
            detail = {
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(limit=8),
            }
        self.checks.append({"id": check_id, "status": status, "detail": detail})

    def report(self, blend_path: str) -> dict[str, Any]:
        counts = {status: 0 for status in ("PASS", "WARN", "FAIL")}
        for check in self.checks:
            counts[check["status"]] += 1
        counts["total"] = len(self.checks)
        return {
            "schema_version": 1,
            "blend_file": blend_path,
            "blender_version": bpy.app.version_string,
            "status": "PASS" if counts["FAIL"] == 0 and counts["WARN"] == 0 else "FAIL",
            "checks": self.checks,
            "summary": counts,
        }


def check_resolution(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    render = scene.render
    effective = (
        round(render.resolution_x * render.resolution_percentage / 100.0),
        round(render.resolution_y * render.resolution_percentage / 100.0),
    )
    expected = spec.RESOLUTION
    passed = (
        (render.resolution_x, render.resolution_y) == expected
        and render.resolution_percentage == 100
        and effective == expected
    )
    return passed, {
        "configured": [render.resolution_x, render.resolution_y],
        "percentage": render.resolution_percentage,
        "effective": list(effective),
        "expected": list(expected),
    }


def check_fps(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    render = scene.render
    fps = render.fps / render.fps_base if render.fps_base else math.inf
    return _close(fps, spec.FPS, 1e-9), {
        "fps": fps,
        "fps_base": render.fps_base,
        "expected": spec.FPS,
    }


def check_frame_range(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    passed = scene.frame_start == spec.FRAME_START and scene.frame_end == spec.FRAME_END
    return passed, {
        "start": scene.frame_start,
        "end": scene.frame_end,
        "expected": [spec.FRAME_START, spec.FRAME_END],
    }


def check_render_engine(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    return scene.render.engine == "CYCLES", {
        "engine": scene.render.engine,
        "expected": "CYCLES",
    }


def check_color_management(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    view = scene.view_settings
    accepted_looks = {"AgX - Medium High Contrast", "Medium High Contrast"}
    passed = view.view_transform == "AgX" and view.look in accepted_looks
    return passed, {
        "view_transform": view.view_transform,
        "look": view.look,
        "expected_view_transform": "AgX",
        "expected_look": "AgX - Medium High Contrast",
    }


def check_compositor_device(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    device = getattr(scene.render, "compositor_device", None)
    return device == "CPU", {"compositor_device": device, "expected": "CPU"}


def check_motion_blur(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    render = scene.render
    passed = (
        bool(render.use_motion_blur)
        and _close(render.motion_blur_shutter, 0.25, 1e-9)
        and render.motion_blur_position == "START"
    )
    return passed, {
        "enabled": bool(render.use_motion_blur),
        "shutter": render.motion_blur_shutter,
        "position": render.motion_blur_position,
        "expected": {"enabled": True, "shutter": 0.25, "position": "START"},
    }


def _audited_id_blocks() -> list[Any]:
    """Include objects, materials, and every node tree, plus other animated IDs."""
    ids: list[Any] = []
    for collection_name in (
        "objects",
        "materials",
        "node_groups",
        "worlds",
        "scenes",
        "cameras",
        "lights",
        "meshes",
        "curves",
        "textures",
        "shape_keys",
    ):
        ids.extend(getattr(bpy.data, collection_name, ()))
    for material in bpy.data.materials:
        if material.node_tree is not None:
            ids.append(material.node_tree)
    for world in bpy.data.worlds:
        if world.node_tree is not None:
            ids.append(world.node_tree)
    for scene in bpy.data.scenes:
        if scene.node_tree is not None:
            ids.append(scene.node_tree)

    unique: list[Any] = []
    seen: set[int] = set()
    for id_block in ids:
        pointer = id_block.as_pointer()
        if pointer not in seen:
            seen.add(pointer)
            unique.append(id_block)
    return unique


def check_python_drivers() -> tuple[bool, dict[str, Any]]:
    drivers: list[dict[str, Any]] = []
    for id_block in _audited_id_blocks():
        animation = getattr(id_block, "animation_data", None)
        if animation is None:
            continue
        for fcurve in animation.drivers:
            driver = fcurve.driver
            drivers.append(
                {
                    "id_type": id_block.bl_rna.identifier,
                    "id_name": id_block.name,
                    "data_path": fcurve.data_path,
                    "driver_type": getattr(driver, "type", "UNKNOWN"),
                }
            )
    return not drivers, {"driver_count": len(drivers), "drivers": drivers[:50]}


def check_font_objects() -> tuple[bool, dict[str, Any]]:
    fonts = [obj.name for obj in bpy.data.objects if obj.type == "FONT"]
    return not fonts, {"font_object_count": len(fonts), "objects": fonts}


def _record_nonfinite(
    issues: list[dict[str, Any]],
    total: list[int],
    *,
    kind: str,
    owner: str,
    component: str,
    index: int,
    value: float,
) -> None:
    if math.isfinite(value):
        return
    total[0] += 1
    if len(issues) < 50:
        issues.append(
            {
                "kind": kind,
                "owner": owner,
                "component": component,
                "index": index,
                "value": str(value),
            }
        )


def check_finite_geometry(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    total = [0]
    transform_properties = (
        "location",
        "rotation_euler",
        "rotation_quaternion",
        "scale",
        "delta_location",
        "delta_rotation_euler",
        "delta_scale",
    )
    matrix_properties = ("matrix_basis", "matrix_local", "matrix_world")

    def inspect_vector(owner: str, kind: str, component: str, values: Iterable[float]) -> None:
        for index, value in enumerate(values):
            _record_nonfinite(
                issues,
                total,
                kind=kind,
                owner=owner,
                component=component,
                index=index,
                value=float(value),
            )

    def inspect_matrix(owner: str, kind: str, component: str, matrix: Any) -> None:
        for row_index, row in enumerate(matrix):
            for column_index, value in enumerate(row):
                _record_nonfinite(
                    issues,
                    total,
                    kind=kind,
                    owner=owner,
                    component=component,
                    index=row_index * 4 + column_index,
                    value=float(value),
                )

    for obj in bpy.data.objects:
        for prop in transform_properties:
            value = getattr(obj, prop, None)
            if value is not None:
                inspect_vector(obj.name, "transform", prop, value)
        for prop in matrix_properties:
            matrix = getattr(obj, prop, None)
            if matrix is not None:
                inspect_matrix(obj.name, "transform_matrix", prop, matrix)
        animation = getattr(obj, "animation_data", None)
        if animation is not None and animation.action is not None:
            for fcurve in animation.action.fcurves:
                if fcurve.data_path in transform_properties:
                    for point in fcurve.keyframe_points:
                        _record_nonfinite(
                            issues,
                            total,
                            kind="transform_keyframe",
                            owner=obj.name,
                            component=fcurve.data_path,
                            index=int(point.co.x),
                            value=float(point.co.y),
                        )

    for mesh in bpy.data.meshes:
        for vertex in mesh.vertices:
            inspect_vector(mesh.name, "mesh_vertex", "co", vertex.co)
        shape_keys = getattr(mesh, "shape_keys", None)
        if shape_keys is not None:
            for block in shape_keys.key_blocks:
                for vertex in block.data:
                    inspect_vector(
                        f"{mesh.name}:{block.name}",
                        "shape_key_vertex",
                        "co",
                        vertex.co,
                    )

    with _frame_at(scene, spec.FRAME_END):
        depsgraph = bpy.context.evaluated_depsgraph_get()
        for obj in bpy.data.objects:
            evaluated = obj.evaluated_get(depsgraph)
            inspect_matrix(obj.name, "evaluated_transform", "matrix_world", evaluated.matrix_world)
            if obj.type != "MESH":
                continue
            mesh = evaluated.to_mesh()
            try:
                for vertex in mesh.vertices:
                    inspect_vector(obj.name, "evaluated_mesh_vertex", "co", vertex.co)
            finally:
                evaluated.to_mesh_clear()

    return total[0] == 0, {
        "nonfinite_count": total[0],
        "issues": issues,
        "frames_evaluated": [spec.FRAME_END],
    }


def check_switch_count() -> tuple[bool, dict[str, Any]]:
    objects = _objects_with_prefix("Switch_")
    names = [obj.name for obj in objects]
    return len(objects) == len(spec.KEYS), {
        "actual": len(objects),
        "expected": len(spec.KEYS),
        "objects": names if len(objects) != len(spec.KEYS) else names[:5],
    }


def check_keycap_count() -> tuple[bool, dict[str, Any]]:
    keycaps = _objects_with_prefix("Keycap_")
    heroes = _exact_objects("Hero_Step_Enter")
    passed = len(keycaps) == len(spec.GLASS_KEYS) and len(heroes) == 1
    return passed, {
        "keycap_prefix_count": len(keycaps),
        "expected_keycap_prefix_count": len(spec.GLASS_KEYS),
        "hero_count": len(heroes),
        "hero_objects": [obj.name for obj in heroes],
        "unexpected_keycaps": (
            [obj.name for obj in keycaps] if len(keycaps) != len(spec.GLASS_KEYS) else []
        ),
    }


def check_led_count() -> tuple[bool, dict[str, Any]]:
    objects = _objects_with_prefix("LED_")
    names = [obj.name for obj in objects]
    return len(objects) == len(spec.KEYS), {
        "actual": len(objects),
        "expected": len(spec.KEYS),
        "objects": names if len(objects) != len(spec.KEYS) else names[:5],
    }


def check_local_xy_positions(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    switches, _ = _resolve_key_objects("Switch_", spec.KEYS)
    keycaps, _ = _keycap_objects()
    leds, _ = _resolve_key_objects("LED_", spec.KEYS)
    groups = (("Switch", switches), ("Keycap", keycaps), ("LED", leds))
    mismatches: list[dict[str, Any]] = []
    max_error = 0.0
    frames_to_check = sorted(
        {spec.FRAME_START, spec.FRAME_END, *spec.QA_FRAMES}
    )

    def record_mismatch(
        group_name: str,
        key: spec.KeySpec,
        obj: bpy.types.Object,
        actual_xy: Sequence[float],
        *,
        frame: int | None = None,
        source: str = "evaluated",
    ) -> None:
        nonlocal max_error
        error = max(
            abs(actual_xy[0] - key.x),
            abs(actual_xy[1] - key.y),
        )
        max_error = max(max_error, error)
        if error > POSITION_TOL:
            detail = {
                "group": group_name,
                "uid": key.uid,
                "object": obj.name,
                "actual_xy": list(actual_xy),
                "expected_xy": [key.x, key.y],
                "max_abs_error": error,
                "source": source,
            }
            if frame is not None:
                detail["frame"] = frame
            mismatches.append(detail)

    original_frame = scene.frame_current
    try:
        for frame in frames_to_check:
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            for group_name, resolved in groups:
                for key in spec.KEYS:
                    obj = resolved.get(key.uid)
                    if obj is None:
                        mismatches.append(
                            {
                                "group": group_name,
                                "uid": key.uid,
                                "error": "missing object",
                                "frame": frame,
                            }
                        )
                        continue
                    record_mismatch(
                        group_name,
                        key,
                        obj,
                        (obj.location.x, obj.location.y),
                        frame=frame,
                    )
    finally:
        scene.frame_set(original_frame)
        bpy.context.view_layer.update()

    for group_name, resolved in groups:
        for key in spec.KEYS:
            obj = resolved.get(key.uid)
            animation = getattr(obj, "animation_data", None) if obj else None
            if animation is None or animation.action is None:
                continue
            for fcurve in animation.action.fcurves:
                if fcurve.data_path != "location" or fcurve.array_index not in (0, 1):
                    continue
                for point in fcurve.keyframe_points:
                    actual_x = point.co.y if fcurve.array_index == 0 else key.x
                    actual_y = point.co.y if fcurve.array_index == 1 else key.y
                    record_mismatch(
                        group_name,
                        key,
                        obj,
                        (actual_x, actual_y),
                        frame=int(point.co.x),
                        source="location_keyframe",
                    )

    return not mismatches, {
        "tolerance": POSITION_TOL,
        "frames_checked": frames_to_check,
        "max_abs_error": max_error,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches[:50],
    }


def check_keycap_switch_contact(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    roots = _exact_objects("Keyboard_Root")
    if len(roots) != 1:
        return False, {"error": "expected exactly one Keyboard_Root", "count": len(roots)}
    switches, _ = _resolve_key_objects("Switch_", spec.KEYS)
    keycaps, _ = _keycap_objects()
    violations: list[dict[str, Any]] = []
    clearances: list[tuple[float, str]] = []

    with _frame_at(scene, spec.FRAME_END):
        depsgraph = bpy.context.evaluated_depsgraph_get()
        root = roots[0]
        for key in spec.KEYS:
            switch = switches.get(key.uid)
            keycap = keycaps.get(key.uid)
            if switch is None or keycap is None:
                violations.append(
                    {
                        "uid": key.uid,
                        "error": "missing switch or keycap",
                        "switch": switch.name if switch else None,
                        "keycap": keycap.name if keycap else None,
                    }
                )
                continue
            _, switch_top = _root_local_z_bounds(switch, root, depsgraph)
            keycap_base, _ = _root_local_z_bounds(keycap, root, depsgraph)
            clearance = keycap_base - switch_top
            clearances.append((clearance, key.uid))
            if not math.isfinite(clearance) or clearance < -CONTACT_TOL:
                violations.append(
                    {
                        "uid": key.uid,
                        "switch": switch.name,
                        "keycap": keycap.name,
                        "switch_top_root_z": switch_top,
                        "keycap_base_root_z": keycap_base,
                        "clearance": clearance,
                    }
                )

    worst_clearance, worst_uid = min(clearances) if clearances else (math.inf, None)
    return not violations, {
        "frame": spec.FRAME_END,
        "tolerance": CONTACT_TOL,
        "pairs_checked": len(clearances),
        "minimum_clearance": worst_clearance,
        "minimum_clearance_uid": worst_uid,
        "violation_count": len(violations),
        "violations": violations[:50],
    }


def check_foot_contact(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    feet = _objects_with_prefix("Foot_")
    details: list[dict[str, Any]] = []
    with _frame_at(scene, spec.FRAME_END):
        depsgraph = bpy.context.evaluated_depsgraph_get()
        for foot in feet:
            corners = _world_bbox(foot, depsgraph)
            min_z = min(point.z for point in corners) if corners else math.nan
            details.append(
                {
                    "object": foot.name,
                    "world_bbox_min_z": min_z,
                    "delta_from_zero": min_z,
                }
            )
    passed = len(feet) == 4 and all(
        math.isfinite(item["world_bbox_min_z"])
        and abs(item["world_bbox_min_z"]) <= POSITION_TOL
        for item in details
    )
    return passed, {
        "frame": spec.FRAME_END,
        "tolerance": POSITION_TOL,
        "foot_count": len(feet),
        "expected_foot_count": 4,
        "feet": details,
    }


def check_root_tilt(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    roots = _exact_objects("Keyboard_Root")
    if len(roots) != 1:
        return False, {"error": "expected exactly one Keyboard_Root", "count": len(roots)}
    with _frame_at(scene, spec.FRAME_START):
        rotation = roots[0].matrix_basis.to_euler("XYZ")
    actual = (rotation.x, rotation.y, rotation.z)
    expected = (spec.ROOT_TILT_RADIANS, 0.0, 0.0)
    passed = all(
        _close(value, target, ROTATION_TOL) for value, target in zip(actual, expected)
    )
    return passed, {
        "rotation_mode": roots[0].rotation_mode,
        "rotation_radians": list(actual),
        "rotation_degrees": [math.degrees(value) for value in actual],
        "expected_radians": list(expected),
        "expected_degrees": [spec.ROOT_TILT_DEGREES, 0.0, 0.0],
        "tolerance": ROTATION_TOL,
    }


def _local_rotation_delta(obj: bpy.types.Object, start: int, end: int) -> tuple[float, Vector]:
    scene = bpy.context.scene
    with _frame_at(scene, start):
        q_start = obj.matrix_basis.to_quaternion().normalized()
    with _frame_at(scene, end):
        q_end = obj.matrix_basis.to_quaternion().normalized()
    delta = (q_start.inverted() @ q_end).normalized()
    if delta.w < 0.0:
        delta.negate()
    angle = 2.0 * math.acos(max(-1.0, min(1.0, abs(delta.w))))
    sin_half = math.sqrt(max(0.0, 1.0 - delta.w * delta.w))
    if sin_half <= 1e-12:
        axis = Vector((0.0, 0.0, 1.0))
    else:
        axis = Vector((delta.x, delta.y, delta.z)) / sin_half
    return angle, axis


def check_knob_rotation(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    knobs = [obj for obj in bpy.data.objects if "knob" in obj.name.lower()]
    details: list[dict[str, Any]] = []
    passed = len(knobs) == 2
    for knob in knobs:
        angle, axis = _local_rotation_delta(
            knob, spec.KNOB_TURN_START, spec.KNOB_TURN_END
        )
        knob_passed = (
            abs(angle - math.pi) <= KNOB_ANGLE_TOL and abs(axis.z) >= 1.0 - KNOB_AXIS_TOL
        )
        passed = passed and knob_passed
        details.append(
            {
                "object": knob.name,
                "angle_radians": angle,
                "angle_degrees": math.degrees(angle),
                "axis": list(axis),
                "abs_axis_z": abs(axis.z),
            }
        )
    return passed, {
        "start_frame": spec.KNOB_TURN_START,
        "end_frame": spec.KNOB_TURN_END,
        "expected_angle_radians": math.pi,
        "angle_tolerance": KNOB_ANGLE_TOL,
        "axis_tolerance": KNOB_AXIS_TOL,
        "knob_count": len(knobs),
        "knobs": details,
    }


def _pulse_nodes(obj: bpy.types.Object) -> list[Any]:
    nodes: list[Any] = []
    for slot in obj.material_slots:
        material = slot.material
        if material is None or not material.use_nodes or material.node_tree is None:
            continue
        for node in material.node_tree.nodes:
            if node.name == "Pulse_Value" or node.name.startswith("Pulse_Value."):
                nodes.append(node)
    return nodes


def _pulse_fcurves(node: Any) -> list[Any]:
    tree = node.id_data
    animation = getattr(tree, "animation_data", None)
    if animation is None or animation.action is None:
        return []
    expected_path = f'nodes["{node.name}"].outputs[0].default_value'
    matches = [
        fcurve
        for fcurve in animation.action.fcurves
        if fcurve.data_path == expected_path
        or (
            node.name in fcurve.data_path
            and "outputs[0]" in fcurve.data_path
            and "default_value" in fcurve.data_path
        )
    ]
    return matches


def _pulse_drives_emission(node: Any) -> bool:
    for link in node.id_data.links:
        if link.from_node != node or link.from_socket != node.outputs[0]:
            continue
        if link.to_node.bl_idname == "ShaderNodeEmission" and link.to_socket.name in {
            "Strength",
            "Emission Strength",
        }:
            return True
    return False


def check_led_pulses() -> tuple[bool, dict[str, Any]]:
    leds, _ = _resolve_key_objects("LED_", spec.KEYS)
    failures: list[dict[str, Any]] = []
    checked = 0
    minimum_peak_margin = math.inf

    for key in spec.KEYS:
        obj = leds.get(key.uid)
        if obj is None:
            failures.append({"uid": key.uid, "error": "missing LED object"})
            continue
        nodes = _pulse_nodes(obj)
        if len(nodes) != 1:
            failures.append(
                {"uid": key.uid, "object": obj.name, "pulse_value_count": len(nodes)}
            )
            continue
        node = nodes[0]
        if not _pulse_drives_emission(node):
            failures.append(
                {
                    "uid": key.uid,
                    "object": obj.name,
                    "error": "Pulse_Value is not linked directly to emission strength",
                }
            )
            continue
        fcurves = _pulse_fcurves(node)
        if len(fcurves) != 1 or fcurves[0].mute or not fcurves[0].keyframe_points:
            failures.append(
                {
                    "uid": key.uid,
                    "object": obj.name,
                    "error": "Pulse_Value needs one active keyframed brightness curve",
                    "fcurve_count": len(fcurves),
                }
            )
            continue
        fcurve = fcurves[0]
        keyframe_frames = [point.co.x for point in fcurve.keyframe_points]
        led_failures: list[dict[str, Any]] = []
        for wave_name, frames in (
            ("led_wave", spec.LED_WAVE_FRAMES[key.uid]),
            ("final_wave", spec.FINAL_WAVE_FRAMES[key.uid]),
        ):
            start, peak, end = frames
            missing = [
                frame
                for frame in frames
                if not any(abs(keyframe - frame) <= POSITION_TOL for keyframe in keyframe_frames)
            ]
            if missing:
                led_failures.append({"wave": wave_name, "missing_keyframes": missing})
                continue
            values = [fcurve.evaluate(frame) for frame in frames]
            if not all(math.isfinite(value) for value in values):
                led_failures.append({"wave": wave_name, "error": "non-finite brightness"})
                continue
            start_value, peak_value, end_value = values
            margin = min(peak_value - start_value, peak_value - end_value)
            minimum_peak_margin = min(minimum_peak_margin, margin)
            if margin <= PULSE_EPSILON:
                led_failures.append(
                    {
                        "wave": wave_name,
                        "error": "peak is not brighter than both shoulders",
                        "values": [start_value, peak_value, end_value],
                    }
                )
        if led_failures:
            failures.append({"uid": key.uid, "object": obj.name, "waves": led_failures})
        else:
            checked += 1

    if not math.isfinite(minimum_peak_margin):
        minimum_peak_margin = None
    return not failures, {
        "leds_checked": checked,
        "expected_leds": len(spec.KEYS),
        "minimum_peak_margin": minimum_peak_margin,
        "failure_count": len(failures),
        "failures": failures[:50],
    }


def check_hero_press(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    heroes = _exact_objects("Hero_Step_Enter")
    if len(heroes) != 1:
        return False, {"error": "expected exactly one Hero_Step_Enter", "count": len(heroes)}
    hero = heroes[0]
    values: dict[int, float] = {}
    original_frame = scene.frame_current
    try:
        for frame in (
            spec.HERO_PRESS_START,
            spec.HERO_PRESS_BOTTOM,
            spec.HERO_REBOUND_END,
        ):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            values[frame] = hero.location.z
    finally:
        scene.frame_set(original_frame)
        bpy.context.view_layer.update()

    start = values[spec.HERO_PRESS_START]
    bottom = values[spec.HERO_PRESS_BOTTOM]
    rebound = values[spec.HERO_REBOUND_END]
    press_delta = bottom - start
    rebound_delta = rebound - start
    passed = (
        _close(press_delta, -spec.HERO_PRESS_METRES, POSITION_TOL)
        and _close(rebound_delta, 0.0, POSITION_TOL)
        and rebound > bottom
    )
    return passed, {
        "frames": values,
        "press_delta": press_delta,
        "expected_press_delta": -spec.HERO_PRESS_METRES,
        "rebound_delta_from_start": rebound_delta,
        "expected_rebound_delta": 0.0,
        "tolerance": POSITION_TOL,
    }


def _is_descendant(obj: bpy.types.Object, root: bpy.types.Object) -> bool:
    parent = obj.parent
    while parent is not None:
        if parent == root:
            return True
        parent = parent.parent
    return False


def check_camera_framing(scene: bpy.types.Scene) -> tuple[bool, dict[str, Any]]:
    roots = _exact_objects("Keyboard_Root")
    camera = scene.camera
    if len(roots) != 1:
        return False, {"error": "expected exactly one Keyboard_Root", "count": len(roots)}
    if camera is None or camera.type != "CAMERA":
        return False, {"error": "scene has no active camera", "camera": None}

    root = roots[0]
    ignored_types = {"EMPTY", "LIGHT", "CAMERA", "SPEAKER", "ARMATURE"}
    keyboard_objects = [
        obj
        for obj in bpy.data.objects
        if (obj == root or _is_descendant(obj, root)) and obj.type not in ignored_types
    ]
    by_name = {obj.name: obj for obj in keyboard_objects}

    def subjects_for_frame(frame: int) -> list[bpy.types.Object]:
        if frame == 60:
            names: set[str] = set()
            for key in spec.KEYS:
                if abs(key.x) <= 0.040 and abs(key.y) <= 0.030:
                    names.update((f"Switch_{key.uid}", f"Keycap_{key.uid}", f"LED_{key.uid}"))
            names.add(f"Keycap_{spec.HERO_KEY.uid}")
            return [by_name[name] for name in sorted(names) if name in by_name]
        if frame in (185, 250):
            subjects = [
                obj
                for obj in keyboard_objects
                if obj.name.startswith(
                    (
                        "Lower_Shell",
                        "PCB",
                        "Foot_",
                        "Screw_",
                        "Standoff_",
                        "Knob_",
                        "Champagne_Panel",
                        "USB_C_",
                    )
                )
            ]
            for key in spec.KEYS:
                switch = by_name.get(f"Switch_{key.uid}")
                if switch is not None and switch.location.z <= spec.SWITCH_REST_Z + 0.002:
                    subjects.append(switch)
                cap = by_name.get(f"Keycap_{key.uid}") or by_name.get("Hero_Step_Enter")
                if cap is not None and cap.location.z <= spec.KEYCAP_REST_Z + 0.002:
                    subjects.append(cap)
            return subjects
        if frame == 390:
            return [by_name[name] for name in ("Knob_Main", "Knob_Secondary", "Champagne_Panel") if name in by_name]
        if frame == 500:
            names = {"Hero_Step_Enter", f"Switch_{spec.HERO_KEY.uid}", f"LED_{spec.HERO_KEY.uid}"}
            return [by_name[name] for name in sorted(names) if name in by_name]
        return keyboard_objects

    frame_details: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []
    original_frame = scene.frame_current

    try:
        for frame in spec.QA_FRAMES:
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            depsgraph = bpy.context.evaluated_depsgraph_get()
            evaluated_camera = camera.evaluated_get(depsgraph)
            subjects = subjects_for_frame(frame)
            x_values: list[float] = []
            y_values: list[float] = []
            frame_violations: list[dict[str, Any]] = []

            for obj in subjects:
                evaluated = obj.evaluated_get(depsgraph)
                for corner in evaluated.bound_box:
                    world = evaluated.matrix_world @ Vector(corner)
                    projected = world_to_camera_view(scene, evaluated_camera, world)
                    if not all(math.isfinite(value) for value in projected):
                        frame_violations.append(
                            {"object": obj.name, "error": "non-finite projection"}
                        )
                        continue
                    if projected.z <= 0.0:
                        frame_violations.append(
                            {
                                "object": obj.name,
                                "error": "geometry is behind the active camera",
                                "depth": projected.z,
                            }
                        )
                    x_values.append(projected.x)
                    y_values.append(projected.y)
                    if not (
                        NDC_MIN - NDC_TOL <= projected.x <= NDC_MAX + NDC_TOL
                        and NDC_MIN - NDC_TOL <= projected.y <= NDC_MAX + NDC_TOL
                    ):
                        frame_violations.append(
                            {
                                "object": obj.name,
                                "ndc": [projected.x, projected.y, projected.z],
                            }
                        )

            bounds = {
                "x_min": min(x_values) if x_values else None,
                "x_max": max(x_values) if x_values else None,
                "y_min": min(y_values) if y_values else None,
                "y_max": max(y_values) if y_values else None,
            }
            frame_details.append(
                {
                    "frame": frame,
                    "subject_role": {
                        60: "central exploded stack",
                        185: "settled assembly body",
                        250: "settled assembly body",
                        390: "brass knob panel",
                        500: "hero Enter press",
                        560: "complete keyboard hero",
                    }[frame],
                    "subject_count": len(subjects),
                    "subjects": [obj.name for obj in subjects],
                    "projected_bounds": bounds,
                    "corner_count": len(x_values),
                    "violation_count": len(frame_violations),
                }
            )
            focus = bpy.data.objects.get("Camera_Focus")
            if focus is not None:
                focus_ndc = world_to_camera_view(scene, evaluated_camera, focus.matrix_world.translation)
                frame_details[-1]["focus_ndc"] = [focus_ndc.x, focus_ndc.y, focus_ndc.z]
                if not (
                    NDC_MIN <= focus_ndc.x <= NDC_MAX
                    and NDC_MIN <= focus_ndc.y <= NDC_MAX
                    and focus_ndc.z > 0.0
                ):
                    frame_violations.append(
                        {"object": focus.name, "error": "focus target outside NDC safe area", "ndc": [focus_ndc.x, focus_ndc.y, focus_ndc.z]}
                    )
            if not x_values or not y_values:
                violations.append({"frame": frame, "error": "no keyboard geometry projected"})
            elif frame_violations:
                violations.append(
                    {
                        "frame": frame,
                        "bounds": bounds,
                        "violations": frame_violations[:20],
                    }
                )
    finally:
        scene.frame_set(original_frame)
        bpy.context.view_layer.update()

    return not violations, {
        "camera": camera.name,
        "keyboard_object_count": len(keyboard_objects),
        "ndc_range": [NDC_MIN, NDC_MAX],
        "frames": frame_details,
        "failure_count": len(violations),
        "failures": violations,
    }


def build_report() -> dict[str, Any]:
    scene = bpy.context.scene
    audit = Audit()
    checks: list[tuple[str, Callable[[], tuple[bool, dict[str, Any]]]]] = [
        ("render_resolution", lambda: check_resolution(scene)),
        ("frame_rate", lambda: check_fps(scene)),
        ("frame_range", lambda: check_frame_range(scene)),
        ("render_engine", lambda: check_render_engine(scene)),
        ("color_management", lambda: check_color_management(scene)),
        ("compositor_device", lambda: check_compositor_device(scene)),
        ("motion_blur", lambda: check_motion_blur(scene)),
        ("python_drivers", check_python_drivers),
        ("font_objects", check_font_objects),
        ("finite_geometry", lambda: check_finite_geometry(scene)),
        ("switch_count", check_switch_count),
        ("keycap_count", check_keycap_count),
        ("led_count", check_led_count),
        ("local_xy_positions", lambda: check_local_xy_positions(scene)),
        ("keycap_switch_contact", lambda: check_keycap_switch_contact(scene)),
        ("foot_contact", lambda: check_foot_contact(scene)),
        ("root_tilt", lambda: check_root_tilt(scene)),
        ("knob_rotation", lambda: check_knob_rotation(scene)),
        ("led_pulses", check_led_pulses),
        ("hero_press", lambda: check_hero_press(scene)),
        ("camera_framing", lambda: check_camera_framing(scene)),
    ]
    for check_id, function in checks:
        audit.run(check_id, function)
    return audit.report(str(Path(bpy.data.filepath).resolve()))


def _write_report(report: dict[str, Any]) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(_json_safe(report), indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    scene = bpy.context.scene
    original_frame = scene.frame_current
    try:
        report = build_report()
    except Exception as exc:
        report = {
            "schema_version": 1,
            "blend_file": str(Path(bpy.data.filepath).resolve()),
            "blender_version": bpy.app.version_string,
            "status": "FAIL",
            "checks": [
                {
                    "id": "audit_internal_error",
                    "status": "FAIL",
                    "detail": {
                        "error": f"{type(exc).__name__}: {exc}",
                        "traceback": traceback.format_exc(limit=8),
                    },
                }
            ],
            "summary": {"PASS": 0, "WARN": 0, "FAIL": 1, "total": 1},
        }
    finally:
        scene.frame_set(original_frame)
        bpy.context.view_layer.update()

    try:
        _write_report(report)
    except Exception as exc:
        print(f"contact_audit: failed to write {REPORT_PATH}: {exc}", file=sys.stderr)
        return 1

    summary = report["summary"]
    print(
        "contact_audit: "
        + ", ".join(f"{key}={summary[key]}" for key in ("PASS", "WARN", "FAIL"))
        + f" -> {REPORT_PATH}"
    )
    return 0 if summary["FAIL"] == 0 and summary["WARN"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
