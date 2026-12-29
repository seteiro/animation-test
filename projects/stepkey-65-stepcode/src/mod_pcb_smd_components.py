"""High-density procedural PCB SMD details for STEP-KEY 65.

The module creates shared component meshes and places independent object
instances in safe channels around the 67 switch footprints.  All coordinates
are orthogonal Keyboard_Root-local metres and every part is seated at
``film_spec.PCB_TOP_Z``.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import bmesh
import bpy
from mathutils import Vector

try:
    from .blender_utils import link_object_only, principled_material
    from .film_spec import KEYS, PCB_SIZE, PCB_TOP_Z
except ImportError:
    from blender_utils import link_object_only, principled_material
    from film_spec import KEYS, PCB_SIZE, PCB_TOP_Z


SWITCH_BODY_SIZE = 0.0144
SWITCH_CLEARANCE = 0.00015
LED_RADIUS = 0.00155
LED_CLEARANCE = 0.00015
BOARD_MARGIN = 0.00020
PLACEMENT_TOL = 1e-9

QFN_BODY_SIZE = (0.0070, 0.0070, 0.00090)
QFN_PIN_COUNT_PER_SIDE = 12
QFN_PIN_PITCH = 0.00045
QFN_PIN_LENGTH = 0.00050
QFN_PIN_WIDTH = 0.00022
QFN_PIN_THICKNESS = 0.00010

OSCILLATOR_CAN_SIZE = (0.0032, 0.0025, 0.00155)
USB_IC_BODY_SIZE = (0.0020, 0.0020, 0.00055)

DIODE_BODY_SIZE = (0.00265, 0.00165, 0.00105)
DIODE_END_LENGTH = 0.00045
DIODE_FOOTPRINT = (
    DIODE_BODY_SIZE[0] + 2.0 * DIODE_END_LENGTH,
    DIODE_BODY_SIZE[1],
)

PASSIVE_BODY_SIZE = (0.00105, 0.00080, 0.00052)
PASSIVE_END_LENGTH = 0.000325
PASSIVE_FOOTPRINT = (
    PASSIVE_BODY_SIZE[0] + 2.0 * PASSIVE_END_LENGTH,
    PASSIVE_BODY_SIZE[1],
)

TEST_POST_DIAMETER = 0.0022
TEST_POST_HEIGHT = 0.0024
CAPACITOR_COUNT = 36
RESISTOR_COUNT = 36


@dataclass(frozen=True)
class _Rect:
    name: str
    min_x: float
    max_x: float
    min_y: float
    max_y: float


@dataclass(frozen=True)
class _Candidate:
    x: float
    y: float
    rotation: float
    score: tuple[float, ...]


def _collection_for(collections, key: str, default_name: str) -> bpy.types.Collection:
    target = collections.get(key) if isinstance(collections, Mapping) else None
    if target is None and key == "smd":
        target = collections.get("components") if isinstance(collections, Mapping) else None
    if isinstance(target, str):
        target = bpy.data.collections.get(target)
        if target is None:
            target = bpy.data.collections.new(target)
            bpy.context.scene.collection.children.link(target)
    if isinstance(target, bpy.types.Collection):
        return target
    target = bpy.data.collections.get(default_name)
    if target is None:
        target = bpy.data.collections.new(default_name)
        bpy.context.scene.collection.children.link(target)
    return target


def _material(name: str, color: str, *, metallic: float, roughness: float) -> bpy.types.Material:
    return principled_material(name, color, metallic=metallic, roughness=roughness)


def _make_materials() -> dict[str, bpy.types.Material]:
    return {
        "epoxy": _material("SMD_Black_Epoxy_Mat", "#080A0D", metallic=0.05, roughness=0.34),
        "epoxy_soft": _material("SMD_Soft_Epoxy_Mat", "#11151A", metallic=0.02, roughness=0.46),
        "silver": _material("SMD_Silver_Terminal_Mat", "#C9D0D6", metallic=1.0, roughness=0.20),
        "can": _material("SMD_Oscillator_Can_Mat", "#AAB1B7", metallic=1.0, roughness=0.25),
        "can_dark": _material("SMD_Oscillator_Recess_Mat", "#676F76", metallic=1.0, roughness=0.32),
        "ceramic": _material("SMD_Ceramic_Capacitor_Mat", "#B9854E", metallic=0.0, roughness=0.52),
        "resistor": _material("SMD_Resistor_Body_Mat", "#202A35", metallic=0.03, roughness=0.48),
        "copper": _material("SMD_Copper_TestPost_Mat", "#B96A3C", metallic=1.0, roughness=0.18),
        "mark": _material("SMD_Pin1_Mark_Mat", "#30363D", metallic=0.15, roughness=0.50),
    }


def _add_box(
    bm: bmesh.types.BMesh,
    center: Sequence[float],
    size: Sequence[float],
    material_index: int,
    *,
    bevel: float = 0.0,
    bevel_segments: int = 2,
) -> None:
    old_verts = set(bm.verts)
    old_edges = set(bm.edges)
    old_faces = set(bm.faces)
    bmesh.ops.create_cube(bm, size=1.0)
    new_verts = [vert for vert in bm.verts if vert not in old_verts]
    for vert in new_verts:
        vert.co.x *= size[0]
        vert.co.y *= size[1]
        vert.co.z *= size[2]
    bmesh.ops.translate(bm, verts=new_verts, vec=Vector(center))
    if bevel > 0.0:
        new_edges = [edge for edge in bm.edges if edge not in old_edges]
        bmesh.ops.bevel(
            bm,
            geom=new_edges,
            offset=min(bevel, min(size) * 0.24),
            segments=bevel_segments,
            affect="EDGES",
        )
    for face in bm.faces:
        if face not in old_faces:
            face.material_index = material_index


def _add_cylinder(
    bm: bmesh.types.BMesh,
    center: Sequence[float],
    radius: float,
    depth: float,
    material_index: int,
    *,
    segments: int = 32,
) -> None:
    old_verts = set(bm.verts)
    old_faces = set(bm.faces)
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=radius,
        radius2=radius,
        depth=depth,
    )
    new_verts = [vert for vert in bm.verts if vert not in old_verts]
    bmesh.ops.translate(bm, verts=new_verts, vec=Vector(center))
    for face in bm.faces:
        if face not in old_faces:
            face.material_index = material_index


def _mesh_from_bmesh(
    name: str,
    bm: bmesh.types.BMesh,
    materials: Sequence[bpy.types.Material],
) -> bpy.types.Mesh:
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    minimum_z = min(vertex.co.z for vertex in mesh.vertices)
    if abs(minimum_z) > 1e-12:
        for vertex in mesh.vertices:
            vertex.co.z -= minimum_z
    for material in materials:
        mesh.materials.append(material)
    mesh.validate()
    mesh.update()
    return mesh


def _build_qfn_mesh(materials: dict[str, bpy.types.Material]) -> bpy.types.Mesh:
    bm = bmesh.new()
    epoxy = 0
    silver = 1
    mark = 2
    pad_height = 0.00005
    _add_box(
        bm,
        (0.0, 0.0, pad_height * 0.5),
        (0.0035, 0.0035, pad_height),
        silver,
        bevel=0.00008,
    )
    _add_box(
        bm,
        (0.0, 0.0, pad_height + QFN_BODY_SIZE[2] * 0.5),
        QFN_BODY_SIZE,
        epoxy,
        bevel=0.00011,
        bevel_segments=3,
    )
    half_body_x = QFN_BODY_SIZE[0] * 0.5
    half_body_y = QFN_BODY_SIZE[1] * 0.5
    pin_z = QFN_PIN_THICKNESS * 0.5
    for index in range(QFN_PIN_COUNT_PER_SIDE):
        offset = (index - (QFN_PIN_COUNT_PER_SIDE - 1) * 0.5) * QFN_PIN_PITCH
        for side in (-1.0, 1.0):
            _add_box(
                bm,
                (offset, side * (half_body_y + QFN_PIN_LENGTH * 0.5), pin_z),
                (QFN_PIN_WIDTH, QFN_PIN_LENGTH, QFN_PIN_THICKNESS),
                silver,
                bevel=0.000018,
                bevel_segments=1,
            )
            _add_box(
                bm,
                (side * (half_body_x + QFN_PIN_LENGTH * 0.5), offset, pin_z),
                (QFN_PIN_LENGTH, QFN_PIN_WIDTH, QFN_PIN_THICKNESS),
                silver,
                bevel=0.000018,
                bevel_segments=1,
            )
    body_top = pad_height + QFN_BODY_SIZE[2]
    _add_cylinder(
        bm,
        (-0.00275, -0.00275, body_top + 0.00001),
        0.00013,
        0.00002,
        mark,
        segments=20,
    )
    mesh = _mesh_from_bmesh(
        "SMD_QFN48_Shared_Mesh",
        bm,
        (materials["epoxy"], materials["silver"], materials["mark"]),
    )
    mesh["package"] = "QFN-48"
    mesh["pins"] = QFN_PIN_COUNT_PER_SIDE * 4
    mesh["body_mm"] = tuple(value * 1000.0 for value in QFN_BODY_SIZE)
    return mesh


def _build_oscillator_mesh(materials: dict[str, bpy.types.Material]) -> bpy.types.Mesh:
    bm = bmesh.new()
    base_height = 0.00012
    _add_box(
        bm,
        (0.0, 0.0, base_height * 0.5),
        (0.0022, 0.0016, base_height),
        0,
        bevel=0.00005,
    )
    for side_x in (-1.0, 1.0):
        for side_y in (-1.0, 1.0):
            _add_box(
                bm,
                (side_x * 0.00145, side_y * 0.00080, 0.00005),
                (0.00050, 0.00055, 0.00010),
                1,
                bevel=0.00002,
                bevel_segments=1,
            )
    can_height = OSCILLATOR_CAN_SIZE[2]
    _add_box(
        bm,
        (0.0, 0.0, base_height + can_height * 0.5),
        OSCILLATOR_CAN_SIZE,
        2,
        bevel=0.00018,
        bevel_segments=3,
    )
    can_top = base_height + can_height
    _add_box(
        bm,
        (0.0, 0.0, can_top + 0.00001),
        (0.00155, 0.00072, 0.00002),
        3,
        bevel=0.00008,
        bevel_segments=2,
    )
    mesh = _mesh_from_bmesh(
        "SMD_Metal_Can_Oscillator_Shared_Mesh",
        bm,
        (
            materials["epoxy_soft"],
            materials["silver"],
            materials["can"],
            materials["can_dark"],
        ),
    )
    mesh["package"] = "metal-can oscillator"
    mesh["can_mm"] = tuple(value * 1000.0 for value in OSCILLATOR_CAN_SIZE)
    return mesh


def _build_usb_ic_mesh(materials: dict[str, bpy.types.Material]) -> bpy.types.Mesh:
    bm = bmesh.new()
    body_bottom = 0.00006
    _add_box(
        bm,
        (0.0, 0.0, body_bottom + USB_IC_BODY_SIZE[2] * 0.5),
        USB_IC_BODY_SIZE,
        0,
        bevel=0.00007,
        bevel_segments=2,
    )
    for side in (-1.0, 1.0):
        for index in range(3):
            offset = (index - 1) * 0.00050
            _add_box(
                bm,
                (side * 0.00115, offset, 0.00005),
                (0.00045, 0.00022, 0.00010),
                1,
                bevel=0.000018,
                bevel_segments=1,
            )
    _add_cylinder(
        bm,
        (-0.00065, -0.00065, body_bottom + USB_IC_BODY_SIZE[2] + 0.00001),
        0.00010,
        0.00002,
        2,
        segments=16,
    )
    mesh = _mesh_from_bmesh(
        "SMD_USB_C_Protection_Shared_Mesh",
        bm,
        (materials["epoxy"], materials["silver"], materials["mark"]),
    )
    mesh["package"] = "USB-C protection IC / 6-pin DFN"
    mesh["body_mm"] = tuple(value * 1000.0 for value in USB_IC_BODY_SIZE)
    return mesh


def _build_diode_mesh(materials: dict[str, bpy.types.Material]) -> bpy.types.Mesh:
    bm = bmesh.new()
    body_length, body_width, body_height = DIODE_BODY_SIZE
    body_bottom = 0.00006
    _add_box(
        bm,
        (0.0, 0.0, body_bottom + body_height * 0.5),
        DIODE_BODY_SIZE,
        0,
        bevel=0.00008,
        bevel_segments=2,
    )
    for side in (-1.0, 1.0):
        _add_box(
            bm,
            (side * (body_length * 0.5 + DIODE_END_LENGTH * 0.5), 0.0, body_height * 0.5),
            (DIODE_END_LENGTH, body_width, body_height),
            1,
            bevel=0.000025,
            bevel_segments=1,
        )
    _add_box(
        bm,
        (body_length * 0.34, 0.0, body_bottom + body_height + 0.00001),
        (0.00018, body_width * 0.82, 0.00002),
        2,
        bevel=0.00001,
        bevel_segments=1,
    )
    mesh = _mesh_from_bmesh(
        "SMD_SOD123_Shared_Mesh",
        bm,
        (materials["epoxy"], materials["silver"], materials["mark"]),
    )
    mesh["package"] = "SOD-123"
    mesh["body_mm"] = tuple(value * 1000.0 for value in DIODE_BODY_SIZE)
    return mesh


def _build_passive_mesh(
    name: str,
    package: str,
    body_material: bpy.types.Material,
    materials: dict[str, bpy.types.Material],
) -> bpy.types.Mesh:
    bm = bmesh.new()
    body_length, body_width, body_height = PASSIVE_BODY_SIZE
    body_bottom = 0.00006
    _add_box(
        bm,
        (0.0, 0.0, body_bottom + body_height * 0.5),
        PASSIVE_BODY_SIZE,
        0,
        bevel=0.000055,
        bevel_segments=2,
    )
    for side in (-1.0, 1.0):
        _add_box(
            bm,
            (side * (body_length * 0.5 + PASSIVE_END_LENGTH * 0.5), 0.0, body_height * 0.5),
            (PASSIVE_END_LENGTH, body_width, body_height),
            1,
            bevel=0.000018,
            bevel_segments=1,
        )
    mesh = _mesh_from_bmesh(name, bm, (body_material, materials["silver"]))
    mesh["package"] = package
    mesh["body_mm"] = tuple(value * 1000.0 for value in PASSIVE_BODY_SIZE)
    return mesh


def _build_test_post_mesh(materials: dict[str, bpy.types.Material]) -> bpy.types.Mesh:
    bm = bmesh.new()
    _add_cylinder(bm, (0.0, 0.0, 0.00006), 0.0011, 0.00012, 0, segments=40)
    _add_cylinder(bm, (0.0, 0.0, 0.00021), 0.00090, 0.00018, 0, segments=40)
    _add_cylinder(
        bm,
        (0.0, 0.0, 0.00012 + (TEST_POST_HEIGHT - 0.00030) * 0.5),
        0.00072,
        TEST_POST_HEIGHT - 0.00030,
        0,
        segments=40,
    )
    _add_cylinder(bm, (0.0, 0.0, TEST_POST_HEIGHT - 0.00009), 0.00058, 0.00018, 0, segments=40)
    _add_cylinder(bm, (0.0, 0.0, TEST_POST_HEIGHT + 0.00001), 0.00020, 0.00002, 1, segments=24)
    mesh = _mesh_from_bmesh(
        "SMD_Copper_TestPost_Shared_Mesh",
        bm,
        (materials["copper"], materials["mark"]),
    )
    mesh["package"] = "precision copper test post"
    mesh["height_mm"] = TEST_POST_HEIGHT * 1000.0
    return mesh


def _expanded_rect(
    name: str,
    x: float,
    y: float,
    width: float,
    depth: float,
    rotation: float,
    expansion: float = 0.0,
) -> _Rect:
    quarter_turns = int(round(rotation / (math.pi * 0.5))) % 4
    half_x = (depth if quarter_turns % 2 else width) * 0.5 + expansion
    half_y = (width if quarter_turns % 2 else depth) * 0.5 + expansion
    return _Rect(name, x - half_x, x + half_x, y - half_y, y + half_y)


def _rects_overlap(first: _Rect, second: _Rect, tolerance: float = PLACEMENT_TOL) -> bool:
    return (
        first.min_x < second.max_x - tolerance
        and first.max_x > second.min_x + tolerance
        and first.min_y < second.max_y - tolerance
        and first.max_y > second.min_y + tolerance
    )


def _rect_circle_overlap(rect: _Rect, x: float, y: float, radius: float) -> bool:
    nearest_x = min(max(x, rect.min_x), rect.max_x)
    nearest_y = min(max(y, rect.min_y), rect.max_y)
    return math.hypot(x - nearest_x, y - nearest_y) < radius - PLACEMENT_TOL


def _switch_exclusions() -> list[_Rect]:
    half = SWITCH_BODY_SIZE * 0.5 + SWITCH_CLEARANCE
    return [
        _Rect(key.uid, key.x - half, key.x + half, key.y - half, key.y + half)
        for key in KEYS
    ]


def _led_exclusions() -> list[tuple[float, float, float]]:
    radius = LED_RADIUS + LED_CLEARANCE
    return [(key.x, key.y, radius) for key in KEYS]


def _safe_rect(
    rect: _Rect,
    switch_rects: Sequence[_Rect],
    led_exclusions: Sequence[tuple[float, float, float]],
    occupied: Sequence[_Rect],
) -> bool:
    half_board_x = PCB_SIZE[0] * 0.5 - BOARD_MARGIN
    half_board_y = PCB_SIZE[1] * 0.5 - BOARD_MARGIN
    if (
        rect.min_x < -half_board_x
        or rect.max_x > half_board_x
        or rect.min_y < -half_board_y
        or rect.max_y > half_board_y
    ):
        return False
    if any(_rects_overlap(rect, switch) for switch in switch_rects):
        return False
    if any(_rect_circle_overlap(rect, x, y, radius) for x, y, radius in led_exclusions):
        return False
    return not any(_rects_overlap(rect, other) for other in occupied)


def _instance(
    name: str,
    mesh: bpy.types.Mesh,
    collection: bpy.types.Collection,
    root: bpy.types.Object,
    x: float,
    y: float,
    rotation: float,
    footprint: Sequence[float],
    component_type: str,
) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.parent = root
    obj.location = (x, y, PCB_TOP_Z)
    obj.rotation_euler = (0.0, 0.0, rotation)
    obj["component_type"] = component_type
    obj["footprint_m"] = tuple(footprint)
    obj["seated_z_m"] = PCB_TOP_Z
    obj["local_frame"] = "Keyboard_Root orthogonal metres"
    link_object_only(obj, collection)
    return obj


def _reserve(
    occupied: list[_Rect],
    name: str,
    x: float,
    y: float,
    footprint: Sequence[float],
    rotation: float = 0.0,
) -> _Rect:
    rect = _expanded_rect(name, x, y, footprint[0], footprint[1], rotation, 0.00010)
    occupied.append(rect)
    return rect


def _place_controllers(
    root: bpy.types.Object,
    collection: bpy.types.Collection,
    materials: dict[str, bpy.types.Material],
    switch_rects: Sequence[_Rect],
    led_exclusions: Sequence[tuple[float, float, float]],
    occupied: list[_Rect],
) -> tuple[list[bpy.types.Object], dict[str, bpy.types.Mesh]]:
    qfn_mesh = _build_qfn_mesh(materials)
    oscillator_mesh = _build_oscillator_mesh(materials)
    usb_mesh = _build_usb_ic_mesh(materials)
    qfn_footprint = (
        QFN_BODY_SIZE[0] + 2.0 * QFN_PIN_LENGTH,
        QFN_BODY_SIZE[1] + 2.0 * QFN_PIN_LENGTH,
    )
    oscillator_footprint = (0.0036, 0.0027)
    usb_footprint = (0.0028, 0.0022)
    placements = (
        ("SMD_QFN48_Controller", qfn_mesh, -0.1050, 0.0496, qfn_footprint, "qfn48_controller"),
        (
            "SMD_Metal_Can_Oscillator",
            oscillator_mesh,
            -0.0920,
            0.0497,
            oscillator_footprint,
            "metal_can_oscillator",
        ),
        (
            "SMD_USB_C_Protection_IC",
            usb_mesh,
            -0.0845,
            0.0497,
            usb_footprint,
            "usb_c_protection_ic",
        ),
    )
    controllers = []
    for name, mesh, x, y, footprint, component_type in placements:
        rect = _expanded_rect(name, x, y, footprint[0], footprint[1], 0.0, 0.00010)
        if not _safe_rect(rect, switch_rects, led_exclusions, occupied):
            raise RuntimeError(f"unsafe controller placement: {name}")
        controllers.append(
            _instance(name, mesh, collection, root, x, y, 0.0, footprint, component_type)
        )
        occupied.append(rect)
    return controllers, {
        "qfn": qfn_mesh,
        "oscillator": oscillator_mesh,
        "usb_ic": usb_mesh,
    }


def _place_test_posts(
    root: bpy.types.Object,
    collection: bpy.types.Collection,
    mesh: bpy.types.Mesh,
    switch_rects: Sequence[_Rect],
    led_exclusions: Sequence[tuple[float, float, float]],
    occupied: list[_Rect],
) -> list[bpy.types.Object]:
    posts = []
    for index, (x, y) in enumerate(
        ((-0.1510, -0.0495), (-0.1510, 0.0495), (0.1510, -0.0495), (0.1510, 0.0495)),
        start=1,
    ):
        name = f"SMD_TestPost_TP{index}"
        rect = _expanded_rect(
            name,
            x,
            y,
            TEST_POST_DIAMETER,
            TEST_POST_DIAMETER,
            0.0,
            0.00010,
        )
        if not _safe_rect(rect, switch_rects, led_exclusions, occupied):
            raise RuntimeError(f"unsafe test post placement: {name}")
        posts.append(
            _instance(
                name,
                mesh,
                collection,
                root,
                x,
                y,
                0.0,
                (TEST_POST_DIAMETER, TEST_POST_DIAMETER),
                "copper_test_post",
            )
        )
        occupied.append(rect)
    return posts


def _diode_candidates(
    key,
    switch_rects: Sequence[_Rect],
    led_exclusions: Sequence[tuple[float, float, float]],
    occupied: Sequence[_Rect],
) -> list[_Candidate]:
    candidates: dict[tuple[float, float, float], _Candidate] = {}
    radii = (0.009525, 0.0105, 0.0115, 0.0125, 0.0135, 0.0150)
    for radius in radii:
        for angle_index in range(24):
            angle = 2.0 * math.pi * angle_index / 24.0
            x = key.x + radius * math.cos(angle)
            y = key.y + radius * math.sin(angle)
            for rotation in (0.0, math.pi * 0.5):
                rect = _expanded_rect(
                    key.uid,
                    x,
                    y,
                    DIODE_FOOTPRINT[0],
                    DIODE_FOOTPRINT[1],
                    rotation,
                    0.00010,
                )
                if not _safe_rect(rect, switch_rects, led_exclusions, occupied):
                    continue
                delta_x = abs(x - key.x)
                delta_y = abs(y - key.y)
                if delta_x >= delta_y:
                    alignment = 0 if abs(rotation - math.pi * 0.5) < 1e-9 else 1
                else:
                    alignment = 0 if abs(rotation) < 1e-9 else 1
                diagonal_error = abs(delta_x - delta_y)
                score = (radius, alignment, diagonal_error, angle_index, int(rotation > 0.0))
                candidate_key = (round(x, 10), round(y, 10), round(rotation, 10))
                candidates[candidate_key] = _Candidate(x, y, rotation, score)
    return sorted(candidates.values(), key=lambda candidate: candidate.score)


def _place_diodes(
    root: bpy.types.Object,
    collection: bpy.types.Collection,
    mesh: bpy.types.Mesh,
    switch_rects: Sequence[_Rect],
    led_exclusions: Sequence[tuple[float, float, float]],
    occupied: Sequence[_Rect],
) -> list[bpy.types.Object]:
    candidates = {
        key.uid: _diode_candidates(key, switch_rects, led_exclusions, occupied)
        for key in KEYS
    }
    empty = [uid for uid, values in candidates.items() if not values]
    if empty:
        raise RuntimeError(f"no safe diode candidates for: {', '.join(empty[:8])}")

    orderings = (
        sorted(KEYS, key=lambda key: (len(candidates[key.uid]), key.y, key.x)),
        sorted(KEYS, key=lambda key: (len(candidates[key.uid]), key.x, key.y)),
        sorted(KEYS, key=lambda key: (len(candidates[key.uid]), -(key.x + key.y), key.uid)),
    )
    chosen: dict[str, tuple[_Candidate, _Rect]] | None = None
    for attempt, ordering in enumerate(orderings):
        trial_occupied = list(occupied)
        trial: dict[str, tuple[_Candidate, _Rect]] = {}
        for key in ordering:
            values = candidates[key.uid]
            if attempt == 1:
                values = list(reversed(values))
            for candidate in values:
                rect = _expanded_rect(
                    key.uid,
                    candidate.x,
                    candidate.y,
                    DIODE_FOOTPRINT[0],
                    DIODE_FOOTPRINT[1],
                    candidate.rotation,
                    0.00010,
                )
                if _safe_rect(rect, switch_rects, led_exclusions, trial_occupied):
                    trial[key.uid] = (candidate, rect)
                    trial_occupied.append(rect)
                    break
        if len(trial) == len(KEYS):
            chosen = trial
            break

    if chosen is None:
        ordering = orderings[0]
        trial_occupied = list(occupied)
        trial: dict[str, tuple[_Candidate, _Rect]] = {}
        nodes = 0

        def search(index: int) -> bool:
            nonlocal nodes
            nodes += 1
            if nodes > 250000:
                return False
            if index == len(ordering):
                return True
            key = ordering[index]
            for candidate in candidates[key.uid]:
                rect = _expanded_rect(
                    key.uid,
                    candidate.x,
                    candidate.y,
                    DIODE_FOOTPRINT[0],
                    DIODE_FOOTPRINT[1],
                    candidate.rotation,
                    0.00010,
                )
                if not _safe_rect(rect, switch_rects, led_exclusions, trial_occupied):
                    continue
                trial[key.uid] = (candidate, rect)
                trial_occupied.append(rect)
                if search(index + 1):
                    return True
                trial_occupied.pop()
                del trial[key.uid]
            return False

        if search(0):
            chosen = trial

    if chosen is None or len(chosen) != len(KEYS):
        raise RuntimeError("unable to place one non-overlapping SOD-123 diode beside every key")

    diodes = []
    for key in KEYS:
        candidate, rect = chosen[key.uid]
        obj = _instance(
            f"SMD_Diode_{key.uid}",
            mesh,
            collection,
            root,
            candidate.x,
            candidate.y,
            candidate.rotation,
            DIODE_FOOTPRINT,
            "sod123_diode",
        )
        obj["key_uid"] = key.uid
        obj["distance_from_key_m"] = math.hypot(candidate.x - key.x, candidate.y - key.y)
        diodes.append(obj)
        occupied.append(rect)
    return diodes


def _channel_lines() -> tuple[list[float], list[float]]:
    row_y = sorted({key.y for key in KEYS})
    horizontal = [(first + second) * 0.5 for first, second in zip(row_y, row_y[1:])]
    horizontal.extend((-0.0495, 0.0495))
    vertical: set[float] = set()
    for row in range(5):
        row_x = sorted(key.x for key in KEYS if key.row == row)
        vertical.update((first + second) * 0.5 for first, second in zip(row_x, row_x[1:]))
    vertical.update((-0.1545, 0.1545))
    return sorted(horizontal), sorted(vertical)


def _passive_candidates(
    switch_rects: Sequence[_Rect],
    led_exclusions: Sequence[tuple[float, float, float]],
    occupied: Sequence[_Rect],
) -> list[_Candidate]:
    horizontal_lines, vertical_lines = _channel_lines()
    candidates: list[_Candidate] = []
    x_steps = 172
    y_steps = 56
    for x_index in range(x_steps + 1):
        x = -0.1540 + 0.3080 * x_index / x_steps
        for y_index in range(y_steps + 1):
            y = -0.0495 + 0.0990 * y_index / y_steps
            horizontal_distance = min(abs(y - line) for line in horizontal_lines)
            vertical_distance = min(abs(x - line) for line in vertical_lines)
            for rotation in (0.0, math.pi * 0.5):
                rect = _expanded_rect(
                    "passive",
                    x,
                    y,
                    PASSIVE_FOOTPRINT[0],
                    PASSIVE_FOOTPRINT[1],
                    rotation,
                    0.00010,
                )
                if not _safe_rect(rect, switch_rects, led_exclusions, occupied):
                    continue
                score = (
                    min(horizontal_distance, vertical_distance),
                    horizontal_distance,
                    abs(y),
                    abs(x),
                    x,
                    y,
                    int(rotation > 0.0),
                )
                candidates.append(_Candidate(x, y, rotation, score))
    return sorted(candidates, key=lambda candidate: candidate.score)


def _place_passives(
    root: bpy.types.Object,
    collection: bpy.types.Collection,
    capacitor_mesh: bpy.types.Mesh,
    resistor_mesh: bpy.types.Mesh,
    switch_rects: Sequence[_Rect],
    led_exclusions: Sequence[tuple[float, float, float]],
    occupied: list[_Rect],
) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    total = CAPACITOR_COUNT + RESISTOR_COUNT
    candidates = _passive_candidates(switch_rects, led_exclusions, occupied)
    selected: list[tuple[_Candidate, _Rect]] = []
    for candidate in candidates:
        rect = _expanded_rect(
            "passive",
            candidate.x,
            candidate.y,
            PASSIVE_FOOTPRINT[0],
            PASSIVE_FOOTPRINT[1],
            candidate.rotation,
            0.00010,
        )
        if _safe_rect(rect, switch_rects, led_exclusions, occupied):
            selected.append((candidate, rect))
            occupied.append(rect)
            if len(selected) == total:
                break
    if len(selected) != total:
        raise RuntimeError(f"only found {len(selected)} safe 0603 placements, need {total}")

    capacitors = []
    resistors = []
    passives = []
    for index, (candidate, rect) in enumerate(selected):
        is_capacitor = index % 2 == 0
        kind = "Cap" if is_capacitor else "Res"
        mesh = capacitor_mesh if is_capacitor else resistor_mesh
        obj = _instance(
            f"SMD_{kind}_{index // 2 + 1:03d}",
            mesh,
            collection,
            root,
            candidate.x,
            candidate.y,
            candidate.rotation,
            PASSIVE_FOOTPRINT,
            "0603_capacitor" if is_capacitor else "0603_resistor",
        )
        obj["package"] = "0603"
        if is_capacitor:
            capacitors.append(obj)
        else:
            resistors.append(obj)
        passives.append(obj)
    return passives, capacitors, resistors


def _object_root_local_bounds(obj: bpy.types.Object) -> tuple[Vector, Vector]:
    points = [obj.matrix_basis @ vertex.co for vertex in obj.data.vertices]
    minimum = Vector(tuple(min(point[axis] for point in points) for axis in range(3)))
    maximum = Vector(tuple(max(point[axis] for point in points) for axis in range(3)))
    return minimum, maximum


def _object_world_bounds(obj: bpy.types.Object) -> tuple[Vector, Vector]:
    points = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
    minimum = Vector(tuple(min(point[axis] for point in points) for axis in range(3)))
    maximum = Vector(tuple(max(point[axis] for point in points) for axis in range(3)))
    return minimum, maximum


def _rect_from_bounds(name: str, minimum: Vector, maximum: Vector) -> _Rect:
    return _Rect(name, minimum.x, maximum.x, minimum.y, maximum.y)


def _rect_distance(first: _Rect, second: _Rect) -> float:
    delta_x = max(first.min_x - second.max_x, second.min_x - first.max_x, 0.0)
    delta_y = max(first.min_y - second.max_y, second.min_y - first.max_y, 0.0)
    return math.hypot(delta_x, delta_y)


def _validate_build(
    root: bpy.types.Object,
    controllers: Sequence[bpy.types.Object],
    diodes: Sequence[bpy.types.Object],
    passives: Sequence[bpy.types.Object],
    test_points: Sequence[bpy.types.Object],
) -> dict:
    if len(controllers) != 3:
        raise RuntimeError(f"expected 3 controllers, got {len(controllers)}")
    if len(diodes) != len(KEYS):
        raise RuntimeError(f"expected {len(KEYS)} diodes, got {len(diodes)}")
    if len(passives) < 60:
        raise RuntimeError(f"expected at least 60 passives, got {len(passives)}")
    if len(test_points) != 4:
        raise RuntimeError(f"expected 4 test posts, got {len(test_points)}")

    objects = list(controllers) + list(diodes) + list(passives) + list(test_points)
    actual_switch_rects = [
        _Rect(
            key.uid,
            key.x - SWITCH_BODY_SIZE * 0.5,
            key.x + SWITCH_BODY_SIZE * 0.5,
            key.y - SWITCH_BODY_SIZE * 0.5,
            key.y + SWITCH_BODY_SIZE * 0.5,
        )
        for key in KEYS
    ]
    local_bounds: dict[str, tuple[Vector, Vector]] = {}
    for obj in objects:
        if obj.parent is not root:
            raise RuntimeError(f"{obj.name} is not parented to Keyboard_Root")
        if obj.type != "MESH":
            raise RuntimeError(f"{obj.name} is not a mesh object")
        if obj.animation_data is not None:
            raise RuntimeError(f"{obj.name} unexpectedly contains animation data")
        if abs(obj.location.z - PCB_TOP_Z) > PLACEMENT_TOL:
            raise RuntimeError(f"{obj.name} is not seated at PCB_TOP_Z")
        if abs(obj.rotation_euler.x) > 1e-9 or abs(obj.rotation_euler.y) > 1e-9:
            raise RuntimeError(f"{obj.name} has a non-orthogonal local rotation")
        quarter_turns = obj.rotation_euler.z / (math.pi * 0.5)
        if abs(quarter_turns - round(quarter_turns)) > 1e-6:
            raise RuntimeError(f"{obj.name} has a non-orthogonal Z rotation")
        if any(abs(value - 1.0) > 1e-9 for value in obj.scale):
            raise RuntimeError(f"{obj.name} has non-unit scale")
        for value in (*obj.location, *obj.rotation_euler, *obj.scale):
            if not math.isfinite(value):
                raise RuntimeError(f"{obj.name} has a non-finite transform")
        for vertex in obj.data.vertices:
            if not all(math.isfinite(value) for value in vertex.co):
                raise RuntimeError(f"{obj.name} has non-finite mesh coordinates")

        minimum, maximum = _object_root_local_bounds(obj)
        local_bounds[obj.name] = (minimum, maximum)
        if abs(minimum.z - PCB_TOP_Z) > PLACEMENT_TOL:
            raise RuntimeError(f"{obj.name} has floating or intrusive Z bounds")
        rect = _rect_from_bounds(obj.name, minimum, maximum)
        for switch in actual_switch_rects:
            if _rects_overlap(rect, switch, tolerance=0.0):
                raise RuntimeError(f"{obj.name} intrudes into switch footprint {switch.name}")
        for key in KEYS:
            if _rect_circle_overlap(rect, key.x, key.y, LED_RADIUS):
                raise RuntimeError(f"{obj.name} overlaps LED center {key.uid}")
        half_board_x = PCB_SIZE[0] * 0.5
        half_board_y = PCB_SIZE[1] * 0.5
        if (
            minimum.x < -half_board_x
            or maximum.x > half_board_x
            or minimum.y < -half_board_y
            or maximum.y > half_board_y
        ):
            raise RuntimeError(f"{obj.name} extends beyond the PCB")

    ordered_names = list(local_bounds)
    for first_index, first_name in enumerate(ordered_names):
        first_min, first_max = local_bounds[first_name]
        first_rect = _rect_from_bounds(first_name, first_min, first_max)
        for second_name in ordered_names[first_index + 1 :]:
            second_min, second_max = local_bounds[second_name]
            second_rect = _rect_from_bounds(second_name, second_min, second_max)
            if _rects_overlap(first_rect, second_rect, tolerance=0.0):
                raise RuntimeError(f"{first_name} overlaps {second_name}")

    diode_meshes = {obj.data.as_pointer() for obj in diodes}
    passive_meshes = {obj.data.as_pointer() for obj in passives}
    test_meshes = {obj.data.as_pointer() for obj in test_points}
    if len(diode_meshes) != 1:
        raise RuntimeError("SOD-123 instances do not share one mesh datablock")
    if len(passive_meshes) != 2:
        raise RuntimeError("0603 capacitors/resistors must share one mesh per type")
    if len(test_meshes) != 1:
        raise RuntimeError("test posts do not share one mesh datablock")

    all_points = [
        point
        for minimum, maximum in local_bounds.values()
        for point in (minimum, maximum)
    ]
    local_min = Vector(tuple(min(point[axis] for point in all_points) for axis in range(3)))
    local_max = Vector(tuple(max(point[axis] for point in all_points) for axis in range(3)))
    world_bounds = [_object_world_bounds(obj) for obj in objects]
    world_min = Vector(
        tuple(min(bounds[0][axis] for bounds in world_bounds) for axis in range(3))
    )
    world_max = Vector(
        tuple(max(bounds[1][axis] for bounds in world_bounds) for axis in range(3))
    )
    minimum_switch_clearance = min(
        _rect_distance(_rect_from_bounds(obj.name, *local_bounds[obj.name]), switch)
        for obj in objects
        for switch in actual_switch_rects
    )
    return {
        "status": "PASS",
        "counts": {
            "controllers": len(controllers),
            "diodes": len(diodes),
            "passives": len(passives),
            "test_points": len(test_points),
            "all_objects": len(objects),
        },
        "shared_mesh_datablocks": {
            "diodes": len(diode_meshes),
            "passives": len(passive_meshes),
            "test_points": len(test_meshes),
        },
        "pcb_top_z_m": PCB_TOP_Z,
        "minimum_z_m": local_min.z,
        "maximum_z_m": local_max.z,
        "minimum_switch_clearance_m": minimum_switch_clearance,
        "local_bounds_m": {"min": list(local_min), "max": list(local_max)},
        "world_bounds_m": {"min": list(world_min), "max": list(world_max)},
        "finite_geometry": True,
        "zero_floating": True,
        "zero_switch_intrusion": True,
        "zero_led_overlap": True,
        "orthogonal_local_transforms": True,
        "drivers": 0,
        "font_objects": 0,
    }


def build_pcb_smd_components(root, collections=None) -> dict:
    """Build shared-mesh SMD details seated on the PCB top plane.

    ``collections`` may map ``controllers``, ``passives``, ``diodes`` and
    ``test_points`` to existing Blender collections or collection names.
    """
    if not isinstance(root, bpy.types.Object):
        raise TypeError("root must be a bpy.types.Object")
    if collections is not None and not isinstance(collections, Mapping):
        raise TypeError("collections must be a mapping or None")

    controller_collection = _collection_for(
        collections, "controllers", "SMD_Controllers"
    )
    passive_collection = _collection_for(collections, "passives", "SMD_Passives")
    diode_collection = _collection_for(collections, "diodes", "SMD_Diodes")
    test_collection = _collection_for(
        collections, "test_points", "SMD_Test_Points"
    )

    materials = _make_materials()
    switch_rects = _switch_exclusions()
    led_exclusions = _led_exclusions()
    occupied: list[_Rect] = []

    controllers, controller_meshes = _place_controllers(
        root,
        controller_collection,
        materials,
        switch_rects,
        led_exclusions,
        occupied,
    )
    test_post_mesh = _build_test_post_mesh(materials)
    test_points = _place_test_posts(
        root,
        test_collection,
        test_post_mesh,
        switch_rects,
        led_exclusions,
        occupied,
    )
    diode_mesh = _build_diode_mesh(materials)
    diodes = _place_diodes(
        root,
        diode_collection,
        diode_mesh,
        switch_rects,
        led_exclusions,
        occupied,
    )
    capacitor_mesh = _build_passive_mesh(
        "SMD_0603_Capacitor_Shared_Mesh",
        "0603 ceramic capacitor",
        materials["ceramic"],
        materials,
    )
    resistor_mesh = _build_passive_mesh(
        "SMD_0603_Resistor_Shared_Mesh",
        "0603 resistor",
        materials["resistor"],
        materials,
    )
    passives, capacitors, resistors = _place_passives(
        root,
        passive_collection,
        capacitor_mesh,
        resistor_mesh,
        switch_rects,
        led_exclusions,
        occupied,
    )

    bpy.context.view_layer.update()
    all_objects = controllers + test_points + diodes + passives
    report = _validate_build(root, controllers, diodes, passives, test_points)
    root["pcb_smd_built"] = True
    root["smd_controller_count"] = len(controllers)
    root["smd_diode_count"] = len(diodes)
    root["smd_passive_count"] = len(passives)
    root["smd_test_point_count"] = len(test_points)
    return {
        "controllers": controllers,
        "controller": controllers[0],
        "oscillator": controllers[1],
        "usb_c_protection": controllers[2],
        "diodes": diodes,
        "passives": passives,
        "capacitors": capacitors,
        "resistors": resistors,
        "test_points": test_points,
        "all_objects": all_objects,
        "meshes": {
            **controller_meshes,
            "diode": diode_mesh,
            "capacitor": capacitor_mesh,
            "resistor": resistor_mesh,
            "test_post": test_post_mesh,
        },
        "report": report,
    }


__all__ = ["build_pcb_smd_components"]
