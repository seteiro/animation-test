# ============================================================================
#  acting_act1.py — 《抢救金勾大作战》v2.4 Act 1 自然皮克斯表演
#  Shot 1–3 / frames 1..360 / pure FK + shader-value keyframes / CPU only
#
#  V24-ACT1-CLIP-05:
#    - 金勾按 depsgraph 实测前腹外轮廓前推，低腹抱标零三角面穿模。
#    - 礼盒盖改走 +Y 右后安全弧线，避开左侧 BankerLamp 并稳落桌面。
#    - RESET 飘带抬到双主角脸上方，并前移避免鲸鱼上升时穿模。
#    - 重订 v2.4 新月尾鳍拍钮轨迹，DS_Body 与 TokenMeter 保持安全净空。
#    - f354..f360 严格冻结交接窗口，whale_rig.scale 恒为 (1,1,1)。
# ============================================================================
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import math
import os
from typing import Iterable, Sequence

import bpy
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import film_spec as SPEC  # noqa: E402
from mod_step_duo import (  # noqa: E402
    build_step_duo,
    set_step_expression,
    set_whale_expression,
)
from mod_step_stage import (  # noqa: E402
    build_step_stage,
    set_box_glow,
    set_gold_check_glow,
    set_reset_button,
    set_reset_ribbon,
    set_step5_cube,
    set_title_reveal,
    set_token_meter,
    set_tree_crown,
    set_tree_lighting,
)

BENCH_Z = float(SPEC.BENCH_Z)
ACT1_START = 1
ACT1_END = int(SPEC.ACT1_END)
FPS = float(SPEC.FPS)
TAU = math.tau

SY_MIN = 0.86
SY_MAX = 1.12
GOLD_HOLD_START = 91
GOLD_TABLE_END = 87
LOW_HOLD_START = 177
LOW_HOLD_END = 316
LOW_GOLD_Z_MIN = 0.088
LOW_GOLD_Z_MAX = 0.095
LOW_GOLD_TILT = -0.90
LOW_GOLD_BACK_GAP = 0.004
LOW_GOLD_BACK_GAP_MIN = 0.002
LOW_GOLD_BACK_GAP_MAX = 0.006
LOW_PALM_CENTER_MAX = 0.108
RESET_RIBBON_Z = BENCH_Z + 0.38
RESET_RIBBON_Y = float(SPEC.PROPS["reset_ribbon"]["pos"][1]) - 0.43
LID_OPEN_XY = (-0.405, 0.785)
HANDOFF_START = 354
WHALE_POP_SCALE_KEYS = (
    (231, 0.45), (232, 0.45), (234, 1.06), (237, 0.98), (242, 1.00),
    (243, 1.00), (353, 1.00), (360, 1.00),
)
FLUKE_SLAP_WIDTH_KEYS = (
    (303, 1.0), (310, 1.0), (311, 0.58), (312, 0.50),
    (313, 0.62), (314, 1.0), (318, 1.0),
)

# 金标圆心相对双掌中点的温柔承托偏移。它让手掌托在金标后下方，
# 而不是把圆心硬塞进手掌中心；f354..f360 仍优先遵守冻结契约。
GOLD_HOLD_FRONT = 0.050
GOLD_HOLD_UP = 0.0365
GOLD_HOLD_SIDE = -0.001

STEP_BLINK_CENTERS = (19, 65, 111, 156, 203, 249, 295, 341)
STEP_EVENT_BLINKS = (220,)
WHALE_BLINK_CENTERS = (244, 289, 334)

STEP_SOLIDS = (
    "Step_Body", "Step_Arm_L", "Step_Arm_R", "Step_Hand_L", "Step_Hand_R",
    "Step_Foot_L", "Step_Foot_R",
)
WHALE_SOLIDS = (
    "DS_Body", "DS_Fin_L", "DS_Fin_R", "DS_TailStem", "DS_TailFluke",
    "DS_HatCone", "DS_HatFurRim", "DS_HatPom",
)


# ---------------------------------------------------------------------------
#  small math / keyframe helpers
# ---------------------------------------------------------------------------

def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(value)))


def _lerp(a: float, b: float, t: float) -> float:
    return float(a) + (float(b) - float(a)) * float(t)


def _smooth(t: float) -> float:
    t = _clamp(t)
    return t * t * (3.0 - 2.0 * t)


def _mix3(a, b, t: float) -> tuple[float, float, float]:
    t = _smooth(t)
    return tuple(_lerp(a[i], b[i], t) for i in range(3))  # type: ignore[return-value]


def _track(frame: float, keys: Sequence[tuple[float, float]]) -> float:
    """Sparse story keys with soft ease; exact at every authored key."""
    if frame <= keys[0][0]:
        return float(keys[0][1])
    for (f0, v0), (f1, v1) in zip(keys[:-1], keys[1:]):
        if frame <= f1:
            return _lerp(v0, v1, _smooth((float(frame) - f0) / float(f1 - f0)))
    return float(keys[-1][1])


def _catmull_path(frame: float, keys: Sequence[tuple[float, Sequence[float]]]):
    """C1 continuous path for the whale's graceful dolphin arc."""
    if frame <= keys[0][0]:
        return tuple(float(v) for v in keys[0][1])
    if frame >= keys[-1][0]:
        return tuple(float(v) for v in keys[-1][1])
    seg = 0
    for index in range(len(keys) - 1):
        if keys[index][0] <= frame <= keys[index + 1][0]:
            seg = index
            break
    f0, p0 = keys[seg]
    f1, p1 = keys[seg + 1]
    pm = keys[max(0, seg - 1)][1]
    pp = keys[min(len(keys) - 1, seg + 2)][1]
    dt = float(f1 - f0)
    t = (float(frame) - f0) / dt
    span0 = max(1.0, float(f1 - keys[max(0, seg - 1)][0]))
    span1 = max(1.0, float(keys[min(len(keys) - 1, seg + 2)][0] - f0))
    m0 = tuple((p1[k] - pm[k]) / span0 for k in range(3))
    m1 = tuple((pp[k] - p0[k]) / span1 for k in range(3))
    h00 = 2.0 * t ** 3 - 3.0 * t ** 2 + 1.0
    h10 = t ** 3 - 2.0 * t ** 2 + t
    h01 = -2.0 * t ** 3 + 3.0 * t ** 2
    h11 = t ** 3 - t ** 2
    return tuple(
        h00 * p0[k] + h10 * dt * m0[k] + h01 * p1[k] + h11 * dt * m1[k]
        for k in range(3)
    )


def q_scale(sy: float) -> tuple[float, float, float]:
    """Gentle volume-preserving mochi scale; never a pancake or a sausage."""
    sy = float(sy)
    if not math.isfinite(sy) or not SY_MIN - 1.0e-9 <= sy <= SY_MAX + 1.0e-9:
        raise ValueError("Body.scale.y outside gentle range [0.86, 1.12]: %.6f" % sy)
    sy = _clamp(sy, SY_MIN, SY_MAX)
    side = 1.0 / math.sqrt(sy)
    return (side, sy, side)


def _breath(frame: float, period: float = 40.0, amp: float = 0.022,
            phase: float = 0.0) -> float:
    return amp * math.sin(TAU * (float(frame) - 1.0) / float(period) + phase)


def _blink(frame: int, centers: Iterable[int]) -> float:
    return 1.0 if any(abs(frame - int(center)) <= 1 for center in centers) else 0.0


def _assert_frame(frame: int) -> int:
    frame = int(frame)
    if not ACT1_START <= frame <= ACT1_END:
        raise ValueError("Act 1 keyframe outside [1, 360]: %d" % frame)
    return frame


def _fcurves_for(id_block, data_path: str):
    anim = getattr(id_block, "animation_data", None)
    if anim is None or anim.action is None:
        return []
    return [fc for fc in anim.action.fcurves if fc.data_path == data_path]


def _interpolation(id_block, data_path: str, mode: str, frame: int | None = None) -> None:
    for fc in _fcurves_for(id_block, data_path):
        for kp in fc.keyframe_points:
            if frame is None or abs(kp.co.x - float(frame)) < 1.0e-6:
                kp.interpolation = mode
                if mode == "BEZIER":
                    kp.handle_left_type = "AUTO_CLAMPED"
                    kp.handle_right_type = "AUTO_CLAMPED"


def _key_transform(obj, frame: int, location=None, rotation=None, scale=None) -> None:
    frame = _assert_frame(frame)
    if location is not None:
        obj.location = tuple(float(v) for v in location)
        obj.keyframe_insert(data_path="location", frame=frame)
        _interpolation(obj, "location", "BEZIER")
    if rotation is not None:
        obj.rotation_euler = tuple(float(v) for v in rotation)
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)
        _interpolation(obj, "rotation_euler", "BEZIER")
    if scale is not None:
        obj.scale = tuple(float(v) for v in scale)
        obj.keyframe_insert(data_path="scale", frame=frame)
        _interpolation(obj, "scale", "BEZIER")


def _bone_rot(rig, bone_name: str, frame: int, rotation) -> None:
    frame = _assert_frame(frame)
    pb = rig.pose.bones[bone_name]
    pb.rotation_mode = "XYZ"
    pb.rotation_euler = tuple(float(v) for v in rotation)
    path = 'pose.bones["%s"].rotation_euler' % bone_name
    pb.keyframe_insert(data_path="rotation_euler", frame=frame)
    _interpolation(rig, path, "BEZIER")


def _bone_scale(rig, bone_name: str, frame: int, scale) -> None:
    frame = _assert_frame(frame)
    pb = rig.pose.bones[bone_name]
    pb.scale = tuple(float(v) for v in scale)
    path = 'pose.bones["%s"].scale' % bone_name
    pb.keyframe_insert(data_path="scale", frame=frame)
    _interpolation(rig, path, "BEZIER")


def _bone_location(rig, bone_name: str, frame: int, location) -> None:
    frame = _assert_frame(frame)
    pb = rig.pose.bones[bone_name]
    pb.location = tuple(float(v) for v in location)
    path = 'pose.bones["%s"].location' % bone_name
    pb.keyframe_insert(data_path="location", frame=frame)
    _interpolation(rig, path, "BEZIER")


def _mesh_scale(obj, frame: int, scale) -> None:
    if isinstance(scale, (int, float)):
        scale = (float(scale),) * 3
    _key_transform(obj, frame, scale=scale)


def _rig_pose(rig, frame: int, pos, yaw: float) -> None:
    """World motion lives only on the rig; all performance lives in FK bones."""
    _key_transform(rig, frame, location=tuple(pos), rotation=(0.0, 0.0, float(yaw)))


def _hierarchy(root) -> Iterable:
    yield root
    for child in root.children:
        yield from _hierarchy(child)


def _visibility(root, frame: int, visible: bool) -> None:
    frame = _assert_frame(frame)
    hidden = not bool(visible)
    for obj in _hierarchy(root):
        obj.hide_render = hidden
        obj.hide_viewport = hidden
        obj.keyframe_insert(data_path="hide_render", frame=frame)
        obj.keyframe_insert(data_path="hide_viewport", frame=frame)
        _interpolation(obj, "hide_render", "CONSTANT")
        _interpolation(obj, "hide_viewport", "CONSTANT")


def _all_neutral(rig, frame: int) -> None:
    for pb in rig.pose.bones:
        _bone_location(rig, pb.name, frame, (0.0, 0.0, 0.0))
        _bone_rot(rig, pb.name, frame, (0.0, 0.0, 0.0))
        _bone_scale(rig, pb.name, frame, (1.0, 1.0, 1.0))


def _step_face(assets, frame: int, expr: int, blink: float = 0.0, blush: float = 0.7) -> None:
    set_step_expression(assets, frame, expr, blink=blink, blush=blush)


def _whale_face(assets, frame: int, expr: int, blink: float = 0.0, aura: float = 0.0) -> None:
    set_whale_expression(assets, frame, expr, blink=blink, aura=aura)


def _step_expression(frame: int) -> int:
    if frame < 40:
        return 1
    if frame < 73:
        return 3
    if frame < 90:
        return 1
    if frame < 132:
        return 3
    if frame < 139 or 146 <= frame <= 149:
        return 1
    if frame < 169:
        return 3
    if frame < 217:
        return 0
    if frame < 317:
        return 1
    return 3


def _step_blush(frame: int) -> float:
    return _track(frame, ((1, 0.45), (35, 0.55), (72, 0.76), (96, 0.84),
                          (132, 0.86), (169, 0.58), (192, 0.50), (216, 0.48),
                          (232, 0.58), (312, 0.68), (326, 0.92), (360, 0.90)))


def _whale_expression(frame: int) -> int:
    return 1 if 271 <= frame <= 302 else 0


def _whale_aura(frame: int) -> float:
    return _track(frame, ((231, 0.20), (244, 0.55), (270, 0.72), (302, 0.88),
                          (312, 1.0), (326, 0.72), (353, 0.40), (360, 0.40)))


def _step_face_frame(duo, frame: int) -> None:
    blink = _blink(frame, STEP_BLINK_CENTERS + STEP_EVENT_BLINKS)
    _step_face(duo, frame, _step_expression(frame), blink=blink, blush=_step_blush(frame))


def _whale_face_frame(duo, frame: int) -> None:
    _whale_face(duo, frame, _whale_expression(frame),
                blink=_blink(frame, WHALE_BLINK_CENTERS), aura=_whale_aura(frame))


def _ribbon_bloom(stage, frame: int, alpha: float, scale: float = 1.0,
                  twist: float = 0.0) -> None:
    set_reset_ribbon(stage, frame, alpha)
    root = stage["objects"]["reset_ribbon"]
    root.scale = (scale, scale, scale)
    root.rotation_euler.z = twist
    root.keyframe_insert(data_path="scale", frame=frame)
    root.keyframe_insert(data_path="rotation_euler", frame=frame)
    _interpolation(root, "scale", "BEZIER")
    _interpolation(root, "rotation_euler", "BEZIER")


# ---------------------------------------------------------------------------
#  depsgraph measurement / real palm contact
# ---------------------------------------------------------------------------

def _evaluated_world_points(objects) -> list[Vector]:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    points: list[Vector] = []
    for obj in objects:
        evaluated = obj.evaluated_get(depsgraph)
        if evaluated.type != "MESH":
            continue
        mesh = evaluated.to_mesh()
        if mesh is None or len(mesh.vertices) == 0:
            continue
        matrix = evaluated.matrix_world
        points.extend(matrix @ vertex.co for vertex in mesh.vertices)
        evaluated.to_mesh_clear()
    return points


def _evaluated_world_min_z(objects) -> float:
    points = _evaluated_world_points(objects)
    if not points:
        return float("inf")
    return min(float(point.z) for point in points)


def _evaluated_world_max_z(objects) -> float:
    points = _evaluated_world_points(objects)
    if not points:
        return float("-inf")
    return max(float(point.z) for point in points)


def _evaluated_world_bvh(objects) -> BVHTree:
    """Evaluated world-space BVH for exact surface-intersection checks."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    vertices: list[Vector] = []
    faces: list[tuple[int, ...]] = []
    for obj in objects:
        evaluated = obj.evaluated_get(depsgraph)
        if evaluated.type != "MESH":
            continue
        mesh = evaluated.to_mesh()
        if mesh is None or len(mesh.vertices) == 0:
            continue
        offset = len(vertices)
        matrix = evaluated.matrix_world
        vertices.extend(matrix @ vertex.co for vertex in mesh.vertices)
        faces.extend(
            tuple(offset + int(index) for index in polygon.vertices)
            for polygon in mesh.polygons
        )
        evaluated.to_mesh_clear()
    if not vertices or not faces:
        raise RuntimeError("cannot build BVH from empty mesh set")
    return BVHTree.FromPolygons(vertices, faces)


def _gold_body_separation(gold, body, location, rotation, front) -> float:
    """Front-axis translation that leaves a measured 2–6mm back-face gap.

    The badge geometry and the belly contour both come from the evaluated
    depsgraph.  Candidate badge BVHs are translated in world space, so the
    solve is deterministic and never leaves a half-written pose in the scene.
    """
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mesh_object = (gold if gold.type == "MESH" else
                   bpy.data.objects["GoldCheck_EightPetalBody"])
    evaluated = mesh_object.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    if mesh is None or len(mesh.vertices) == 0:
        raise RuntimeError("GoldCheck_EightPetalBody has no evaluated mesh")
    local_vertices = [vertex.co.copy() for vertex in mesh.vertices]
    faces = [tuple(int(index) for index in polygon.vertices) for polygon in mesh.polygons]
    back_local = [vertex.co.copy() for vertex in mesh.vertices if vertex.co.y >= 0.009]
    evaluated.to_mesh_clear()
    if not back_local:
        raise RuntimeError("GoldCheck_EightPetalBody has no back-face samples")

    parent_matrix = (gold.parent.matrix_world @ gold.matrix_parent_inverse
                     if gold.parent is not None else Matrix.Identity(4))
    matrix = (parent_matrix @ Matrix.Translation(Vector(location)) @
              Euler(tuple(rotation), "XYZ").to_matrix().to_4x4() @
              Matrix.Diagonal(Vector((float(gold.scale.x), float(gold.scale.y),
                                      float(gold.scale.z), 1.0))))
    vertices = [matrix @ point for point in local_vertices]
    back_points = [matrix @ point for point in back_local]
    body_bvh = _evaluated_world_bvh((body,))
    front = Vector(front).normalized()

    def overlaps(shift: float) -> bool:
        candidate = BVHTree.FromPolygons(
            [point + front * float(shift) for point in vertices], faces)
        return bool(candidate.overlap(body_bvh))

    if overlaps(0.0):
        lo, hi = 0.0, 0.04
        while overlaps(hi) and hi < 0.30:
            hi *= 2.0
        if overlaps(hi):
            raise AssertionError("GoldCheck cannot clear Step_Body within 0.30m")
        for _ in range(20):
            mid = 0.5 * (lo + hi)
            if overlaps(mid):
                lo = mid
            else:
                hi = mid
        shift = hi + 0.0002
    else:
        gap = min(float(body_bvh.find_nearest(point)[3]) for point in back_points)
        shift = max(0.0, LOW_GOLD_BACK_GAP_MIN - gap + 0.001)

    # The nearest sampled back point is not always normal to the translation
    # axis, so trim the solved offset against the measured 2–6mm band.
    for _ in range(8):
        gap = min(float(body_bvh.find_nearest(point + front * shift)[3])
                  for point in back_points)
        if LOW_GOLD_BACK_GAP_MIN <= gap <= LOW_GOLD_BACK_GAP_MAX:
            break
        candidate = shift + (LOW_GOLD_BACK_GAP - gap)
        if candidate < 0.0 or overlaps(candidate):
            if gap < LOW_GOLD_BACK_GAP_MIN:
                candidate = shift + max(0.001, LOW_GOLD_BACK_GAP_MIN - gap)
            else:
                break
        shift = candidate

    # Guarantee the final sampled surface is strictly outside, not merely
    # tangent to the belly BVH.
    while overlaps(shift):
        shift += 0.001
    return float(shift)


def _gold_back_surface_gap(gold, body) -> float:
    """Minimum evaluated GoldCheck-back to Step_Body surface distance."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = gold.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    if mesh is None or len(mesh.vertices) == 0:
        raise RuntimeError("GoldCheck_EightPetalBody has no evaluated mesh")
    points = [evaluated.matrix_world @ vertex.co for vertex in mesh.vertices
              if vertex.co.y >= 0.009]
    evaluated.to_mesh_clear()
    if not points:
        raise RuntimeError("GoldCheck_EightPetalBody has no back-face samples")
    body_bvh = _evaluated_world_bvh((body,))
    return min(float(body_bvh.find_nearest(point)[3]) for point in points)


def _lid_open_location(lid) -> tuple[float, float, float]:
    """Measured rear-right landing pose with the lowest bow point 1mm above Z."""
    original_location = lid.location.copy()
    original_rotation = lid.rotation_euler.copy()
    try:
        lid.location = (LID_OPEN_XY[0], LID_OPEN_XY[1], 0.0)
        lid.rotation_euler = tuple(float(v) for v in SPEC.PROPS["gift_box"]["lid_open_rot"])
        bpy.context.view_layer.update()
        meshes = tuple(obj for obj in _hierarchy(lid) if obj.type == "MESH")
        min_z = _evaluated_world_min_z(meshes)
        return (float(LID_OPEN_XY[0]), float(LID_OPEN_XY[1]),
                float(BENCH_Z + 0.001 - min_z))
    finally:
        lid.location = original_location
        lid.rotation_euler = original_rotation
        bpy.context.view_layer.update()


def _handoff_contract(stage) -> dict:
    """Frozen handoff plus the explicitly authorised rear-right lid landing."""
    contract = dict(SPEC.HANDOFF_F360)
    cached = stage.get("_act1_lid_open_pos")
    contract["lid_pos"] = (tuple(float(v) for v in cached) if cached is not None else
                            _lid_open_location(stage["objects"]["gift_lid"]))
    return contract


def _evaluated_face_region_points(obj, v_min: float, v_max: float) -> list[Vector]:
    """World points for a horizontal UV band of the expression decal."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    if mesh is None or mesh.uv_layers.active is None:
        evaluated.to_mesh_clear()
        return []
    uv = mesh.uv_layers.active.data
    points = []
    for polygon in mesh.polygons:
        for loop_index in polygon.loop_indices:
            if v_min <= uv[loop_index].uv.y <= v_max:
                loop = mesh.loops[loop_index]
                points.append(evaluated.matrix_world @ mesh.vertices[loop.vertex_index].co)
    evaluated.to_mesh_clear()
    return points


def _mesh_center(obj) -> Vector:
    points = _evaluated_world_points((obj,))
    if not points:
        raise RuntimeError("%s has no evaluated vertices" % obj.name)
    return sum(points, Vector()) / len(points)


def _palm_centers(step) -> tuple[Vector, Vector]:
    return (_mesh_center(bpy.data.objects["Step_Hand_L"]),
            _mesh_center(bpy.data.objects["Step_Hand_R"]))


def _palm_midpoint(step) -> Vector:
    left, right = _palm_centers(step)
    return (left + right) * 0.5


def _hold_location(step, yaw: float, frame: int) -> Vector:
    """Measured two-palm support point, with a soft front/lower-lip offset."""
    left, right = _palm_centers(step)
    midpoint = (left + right) * 0.5
    front = Vector((math.sin(float(yaw)), -math.cos(float(yaw)), 0.0))
    right_axis = Vector((math.cos(float(yaw)), math.sin(float(yaw)), 0.0))
    # A slightly tighter grip during travel keeps both palms on the rim; the
    # last 16 cheer frames open gently into the exact frozen handoff offset.
    grip = _track(float(frame), ((1.0, 0.72), (337.0, 0.72), (353.0, 1.0)))
    low_weight = (_smooth((frame - 169.0) / 8.0) *
                  (1.0 - _smooth((frame - 316.0) / 22.0)))
    hold_up = GOLD_HOLD_UP - 0.0055 * low_weight
    offset = front * GOLD_HOLD_FRONT + right_axis * GOLD_HOLD_SIDE + Vector((0.0, 0.0, hold_up))
    # When the arms open during a jump, cup the badge closer to the palm
    # midpoint instead of letting it hover in front of widely separated hands.
    for _ in range(10):
        candidate = midpoint + grip * offset
        if max((candidate - left).length, (candidate - right).length) <= 0.098:
            break
        grip *= 0.85
    location = midpoint + grip * offset
    if frame >= LOW_HOLD_START:
        if frame <= LOW_HOLD_END:
            location.z = _clamp(location.z, BENCH_Z + LOW_GOLD_Z_MIN,
                                BENCH_Z + LOW_GOLD_Z_MAX)
        gold = bpy.data.objects["Prop_GoldCheck"]
        body = bpy.data.objects["Step_Body"]
        shift = _gold_body_separation(
            gold, body, location, _hold_rotation(yaw, frame), front)
        location += front * shift
    return location


def _hold_rotation(yaw: float, frame: int) -> tuple[float, float, float]:
    fade = 1.0 - _smooth((frame - 348.0) / 6.0)
    low_weight = (_smooth((frame - 169.0) / 8.0) *
                  (1.0 - _smooth((frame - 316.0) / 22.0)))
    # Tip the low belly badge away from the lens just enough that its top rim
    # never covers the pout, while the white check remains clearly readable.
    return (0.020 * fade * math.sin(TAU * (frame - GOLD_HOLD_START) / 48.0) + LOW_GOLD_TILT * low_weight,
            0.014 * fade * math.sin(TAU * (frame - GOLD_HOLD_START) / 53.0 + 0.4),
            float(yaw))


def _ground_step(scene, duo) -> dict:
    """Keep every Step solid on/above the bench without crushing the pose."""
    step = duo["step_rig"]
    solids = tuple(bpy.data.objects[name] for name in STEP_SOLIDS)
    corrections = []
    for frame in range(ACT1_START, ACT1_END + 1):
        # The handoff window is explicitly neutral and must remain byte-exact.
        if frame >= HANDOFF_START:
            continue
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        min_z = _evaluated_world_min_z(solids)
        target_min = BENCH_Z - 0.0002
        if min_z < target_min:
            dz = target_min - min_z
            step.location.z += dz
            step.keyframe_insert(data_path="location", frame=frame)
            _interpolation(step, "location", "BEZIER")
            bpy.context.view_layer.update()
            corrected_min = _evaluated_world_min_z(solids)
            if corrected_min < BENCH_Z - 0.006:
                raise AssertionError("ground correction failed at f%d: %.6f" %
                                     (frame, corrected_min))
            corrections.append((frame, dz, corrected_min))
    return {"corrections": corrections}


def _bake_gold_hold(scene, duo, stage) -> dict:
    """Bake the gold to measured palms after the Step pose is final.

    f1..f87 it rests on the bench. f88..f90 is the real two-hand lift.
    f91..f353 it is attached to the measured palm support point every frame.
    f354..f360 uses the exact frozen handoff transform, which is still in
    geometric contact with both palms.
    """
    step = duo["step_rig"]
    gold = stage["objects"]["gold_check"]
    fallen = SPEC.PROPS["gold_check"]
    handoff = _handoff_contract(stage)
    table_pos = tuple(float(v) for v in fallen["fallen_pos"])
    table_rot = tuple(float(v) for v in fallen["fallen_rot"])

    max_hold_error = 0.0
    max_palm_distance = 0.0
    for frame in range(ACT1_START, ACT1_END + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        yaw = float(step.rotation_euler.z)
        if frame <= GOLD_TABLE_END:
            location = table_pos
            rotation = table_rot
        elif frame < GOLD_HOLD_START:
            u = _smooth((frame - GOLD_TABLE_END) / float(GOLD_HOLD_START - GOLD_TABLE_END))
            target = _hold_location(step, yaw, frame)
            location = _mix3(table_pos, target, u)
            rotation = _mix3(table_rot, _hold_rotation(yaw, frame), u)
        elif frame < HANDOFF_START:
            location = _hold_location(step, yaw, frame)
            rotation = _hold_rotation(yaw, frame)
            left, right = _palm_centers(step)
            max_palm_distance = max(max_palm_distance,
                                    (Vector(location) - left).length,
                                    (Vector(location) - right).length)
        else:
            location = Vector(tuple(float(v) for v in handoff["gold_check_pos"]))
            rotation = tuple(float(v) for v in handoff["gold_check_rot"])
            yaw = float(step.rotation_euler.z)
            front = Vector((math.sin(yaw), -math.cos(yaw), 0.0))
            shift = _gold_body_separation(
                gold, bpy.data.objects["Step_Body"], location, rotation, front)
            location += front * shift
        _key_transform(gold, frame, location=location, rotation=rotation)

    _key_transform(gold, 1, scale=(1.0, 1.0, 1.0))
    _key_transform(gold, ACT1_END, scale=(1.0, 1.0, 1.0))
    return {
        "hold_range": [GOLD_HOLD_START, ACT1_END],
        "table_range": [ACT1_START, GOLD_TABLE_END],
        "lift_range": [GOLD_TABLE_END + 1, GOLD_HOLD_START - 1],
        "max_hold_error_m": max_hold_error,
        "max_palm_center_distance_m": max_palm_distance,
    }


# ---------------------------------------------------------------------------
#  Pose writers
# ---------------------------------------------------------------------------

def _step_pose(step, frame: int, pos, yaw: float, sy: float,
               body=(0.0, 0.0, 0.0), head=(0.0, 0.0, 0.0),
               arm_l=(-0.55, 0.0, -1.25), arm_r=(-1.50, 0.0, 1.25),
               hand_l=(-0.18, 0.0, -0.16), hand_r=(-0.18, 0.0, 0.16),
               foot_l=(0.0, 0.0, 0.0), foot_r=(0.0, 0.0, 0.0)) -> None:
    _rig_pose(step, frame, pos, yaw)
    _bone_rot(step, "Body", frame, body)
    _bone_scale(step, "Body", frame, q_scale(sy))
    _bone_rot(step, "Head", frame, head)
    _bone_rot(step, "Arm_L", frame, arm_l)
    _bone_rot(step, "Arm_R", frame, arm_r)
    _bone_rot(step, "Hand_L", frame, hand_l)
    _bone_rot(step, "Hand_R", frame, hand_r)
    _bone_rot(step, "Foot_L", frame, foot_l)
    _bone_rot(step, "Foot_R", frame, foot_r)


def _whale_pose(whale, frame: int, pos, yaw: float, sy: float,
                body=(0.0, 0.0, 0.0),
                tail_base=(0.0, 0.0, 0.0), tail_fluke=(0.0, 0.0, 0.0),
                fin_l=(-0.20, 0.0, 0.34), fin_r=(-0.20, 0.0, -0.34),
                hat_tip=(0.0, 0.0, 0.0)) -> None:
    _rig_pose(whale, frame, pos, yaw)
    _bone_rot(whale, "Body", frame, body)
    _bone_scale(whale, "Body", frame, q_scale(sy))
    _bone_rot(whale, "TailBase", frame, tail_base)
    _bone_rot(whale, "TailFluke", frame, tail_fluke)
    _bone_rot(whale, "Fin_L", frame, fin_l)
    _bone_rot(whale, "Fin_R", frame, fin_r)
    _bone_rot(whale, "HatTip", frame, hat_tip)


# ---------------------------------------------------------------------------
#  Shot 1 — look up, spot the check, tiny steps, gentle pickup
# ---------------------------------------------------------------------------

def _animate_shot1(scene, duo, stage) -> None:
    step = duo["step_rig"]
    start = SPEC.STEP_BLOB["start_pos"]
    pick_end = (-0.230, 0.360, BENCH_Z)

    for frame in range(1, 97):
        scene.frame_set(frame)
        if frame <= 34:
            sy = 1.0 + _breath(frame, 40.0, 0.022)
            slow = math.sin(TAU * (frame - 1) / 56.0)
            _step_pose(
                step, frame, start, 0.35 + 0.018 * slow, sy,
                body=(0.008 * slow, 0.0, 0.010 * slow),
                head=(0.32 + 0.012 * _breath(frame, 44.0, 1.0), 0.0,
                      0.62 + 0.025 * slow),
                arm_l=(-0.42 + 0.025 * slow, 0.0, -0.72 + 0.035 * slow),
                arm_r=(-0.52 - 0.025 * slow, 0.0, 0.72 - 0.035 * slow),
                hand_l=(-0.16, 0.0, -0.12), hand_r=(-0.16, 0.0, 0.12),
            )
        elif frame <= 44:
            # Head leads the body by four frames: f35..f38 look, f39..f40 hold,
            # then the shoulders and feet follow.
            look = _smooth((frame - 35) / 3.0)
            follow = _smooth((frame - 40) / 4.0)
            sy = 1.0 + _breath(frame, 40.0, 0.020)
            _step_pose(
                step, frame, start, _lerp(0.35, 1.22, follow), sy,
                body=(-0.035 * follow, 0.0, -0.025 * follow),
                head=(_lerp(0.32, -0.42, look), 0.0, _lerp(0.62, 0.25, look)),
                arm_l=(-0.42, 0.0, _lerp(-0.72, -0.55, follow)),
                arm_r=(-0.52, 0.0, _lerp(0.72, 0.55, follow)),
                hand_l=(-0.16, 0.0, -0.12), hand_r=(-0.16, 0.0, 0.12),
            )
        elif frame <= 72:
            travel = _smooth((frame - 45) / 27.0)
            phase = TAU * (frame - 45) / 12.0
            envelope = _smooth((frame - 45) / 3.0) * (1.0 - _smooth((frame - 69) / 3.0))
            stride = math.sin(phase) * envelope
            lift = max(0.0, math.sin(phase)) * envelope
            sy = 1.0 + _breath(frame, 40.0, 0.018) + 0.022 * lift
            pos = (_lerp(start[0], pick_end[0], travel),
                   _lerp(start[1], pick_end[1], travel),
                   BENCH_Z + 0.006 * lift)
            _step_pose(
                step, frame, pos, _lerp(1.22, 0.05, travel), sy,
                body=(-0.045, 0.018 * stride, 0.035 * stride),
                head=(-0.06, 0.0, -0.03 * stride),
                arm_l=(-0.25 + 0.22 * stride, 0.0, -0.35),
                arm_r=(-0.25 - 0.22 * stride, 0.0, 0.35),
                hand_l=(-0.16, 0.0, -0.10), hand_r=(-0.16, 0.0, 0.10),
                foot_l=(-0.20 * stride, 0.0, 0.025),
                foot_r=(0.20 * stride, 0.0, -0.025),
            )
        else:
            sy = _track(frame, ((73, 1.0), (80, 0.88), (87, 0.88),
                                (91, 0.90), (94, 1.06), (95, 0.98), (96, 1.0)))
            body_x = _track(frame, ((73, -0.05), (80, -0.25), (87, -0.25),
                                    (91, -0.12), (96, 0.0)))
            head_x = _track(frame, ((73, -0.05), (80, -0.40), (87, -0.40),
                                    (91, -0.10), (96, 0.05)))
            arm_l = (_track(frame, ((73, -0.25), (80, -0.20), (87, -0.20),
                                    (91, -0.55), (96, -0.55))), 0.0,
                     _track(frame, ((73, -0.35), (80, -0.50), (87, -0.50),
                                    (91, -1.25), (96, -1.25))))
            arm_r = (_track(frame, ((73, -0.25), (80, -0.20), (87, -0.20),
                                    (91, -1.50), (96, -1.50))), 0.0,
                     _track(frame, ((73, 0.35), (80, 0.50), (87, 0.50),
                                    (91, 1.25), (96, 1.25))))
            _step_pose(
                step, frame, pick_end, 0.05, sy,
                body=(body_x, 0.0, 0.0), head=(head_x, 0.0, 0.0),
                arm_l=arm_l, arm_r=arm_r,
                hand_l=(-0.20 + 0.02 * _smooth((frame - 87) / 4.0), 0.0,
                        -0.12 - 0.04 * _smooth((frame - 87) / 4.0)),
                hand_r=(-0.20 + 0.02 * _smooth((frame - 87) / 4.0), 0.0,
                        0.12 + 0.04 * _smooth((frame - 87) / 4.0)),
            )
        _step_face_frame(duo, frame)

    # Small eye sparkle when the missing check is noticed.
    _mesh_scale(bpy.data.objects["Step_Tear_L"], 1, (0.001,) * 3)
    _mesh_scale(bpy.data.objects["Step_Sparkle_L"], 1, (0.001,) * 3)
    _mesh_scale(bpy.data.objects["Step_Sparkle_R"], 1, (0.001,) * 3)
    _mesh_scale(bpy.data.objects["Step_Sparkle_L"], 39, (0.001,) * 3)
    _mesh_scale(bpy.data.objects["Step_Sparkle_R"], 39, (0.001,) * 3)
    _mesh_scale(bpy.data.objects["Step_Sparkle_L"], 43, (0.72,) * 3)
    _mesh_scale(bpy.data.objects["Step_Sparkle_R"], 43, (0.58,) * 3)
    _mesh_scale(bpy.data.objects["Step_Sparkle_L"], 48, (0.001,) * 3)
    _mesh_scale(bpy.data.objects["Step_Sparkle_R"], 48, (0.001,) * 3)

    set_token_meter(stage, 1, 0.08, 0.0)
    set_reset_button(stage, 1, 0.0)
    set_tree_lighting(stage, 1, 0.38)
    set_tree_lighting(stage, 35, 0.34)
    set_tree_lighting(stage, 96, 0.38)
    set_gold_check_glow(stage, 1, 0.25)
    set_gold_check_glow(stage, 40, 0.52)
    set_gold_check_glow(stage, 96, 0.62)
    set_box_glow(stage, 1, 0.05)


# ---------------------------------------------------------------------------
#  Shot 2 — proud waddle, two gentle failed jumps, sad sigh
# ---------------------------------------------------------------------------

def _animate_shot2(scene, duo, stage) -> None:
    step = duo["step_rig"]
    tree_side = (0.210, 0.440, BENCH_Z)

    for frame in range(97, 217):
        scene.frame_set(frame)
        if frame <= 132:
            phase = TAU * (frame - 97) / 12.0
            envelope = _smooth((frame - 97) / 3.0) * (1.0 - _smooth((frame - 129) / 3.0))
            stride = math.sin(phase) * envelope
            lift = max(0.0, math.sin(phase)) * envelope
            sway = 0.020 * math.sin(phase * 0.5) * envelope
            sy = 1.0 + _breath(frame, 40.0, 0.018) + 0.018 * lift
            pos = _catmull_path(frame, (
                (97, (-0.230, 0.360, BENCH_Z)),
                (114, (-0.060, 0.395, BENCH_Z)),
                (132, tree_side),
            ))
            pos = (pos[0], pos[1] + 0.006 * sway, BENCH_Z + 0.005 * lift)
            _step_pose(
                step, frame, pos, _lerp(0.05, 1.55, _smooth((frame - 97) / 35.0)), sy,
                body=(-0.060, 0.018 * sway, 0.035 * sway),
                head=(0.08, 0.0, 0.10),
                arm_l=(-0.55 + 0.025 * sway, 0.0, -1.25 + 0.025 * sway),
                arm_r=(-1.50 - 0.025 * sway, 0.0, 1.25 + 0.025 * sway),
                hand_l=(-0.18, 0.0, -0.16), hand_r=(-0.18, 0.0, 0.16),
                foot_l=(-0.20 * stride, 0.0, 0.025),
                foot_r=(0.20 * stride, 0.0, -0.025),
            )
        elif frame <= 138:
            # Six-frame height check / courage beat. Only the breath moves.
            u = _smooth((frame - 132) / 6.0)
            sy = 1.0 + 0.020 * _breath(frame, 42.0, 1.0) + 0.018 * u
            _step_pose(
                step, frame, tree_side, 1.55, sy,
                body=(-0.02, 0.0, 0.0),
                head=(_lerp(0.08, 0.55, u), 0.0, _lerp(0.10, 0.25, u)),
                arm_l=(-0.58, 0.0, -1.25), arm_r=(-1.52, 0.0, 1.25),
            )
        elif frame <= 150:
            # First tiny hop: +0.10m, enough to be hopeful, not enough to win.
            z = _track(frame, ((139, BENCH_Z), (142, BENCH_Z),
                               (143, BENCH_Z + 0.020), (145, BENCH_Z + 0.090),
                               (146, BENCH_Z + 0.100), (147, BENCH_Z + 0.070),
                               (149, BENCH_Z + 0.010), (150, BENCH_Z)))
            sy = _track(frame, ((139, 1.0), (142, 0.88), (143, 0.90),
                                (145, 1.05), (146, 1.04), (148, 0.94), (150, 1.0)))
            raise_u = _smooth((frame - 142) / 3.0) * (1.0 - _smooth((frame - 146) / 4.0))
            arm_l_x = _track(frame, ((142, -0.58), (143, -0.80), (144, -0.80),
                                    (145, -2.55), (146, -2.55), (147, -1.20),
                                    (148, -0.70), (149, -0.60), (150, -0.55)))
            arm_r_x = _track(frame, ((142, -1.52), (143, -1.60), (144, -1.80),
                                    (145, -2.55), (146, -2.55), (147, -2.00),
                                    (148, -1.55), (149, -1.50), (150, -1.50)))
            arm_l_y = _track(frame, ((142, 0.0), (144, -0.35), (145, -0.55),
                                    (146, -0.55), (147, -0.45), (148, -0.15),
                                    (149, 0.0), (150, 0.0)))
            arm_r_y = -arm_l_y
            arm_l_z = _track(frame, ((142, -1.25), (143, -1.15), (144, -0.95),
                                    (145, 0.14), (146, 0.14), (147, -0.60),
                                    (148, -1.00), (149, -1.20), (150, -1.25)))
            arm_r_z = -arm_l_z
            _step_pose(
                step, frame, (0.210, 0.440, z), 1.55, sy,
                body=(-0.08 * raise_u, 0.0, 0.0),
                head=(_lerp(0.55, 0.64, raise_u), 0.0, 0.0),
                arm_l=(arm_l_x, arm_l_y, arm_l_z),
                arm_r=(arm_r_x, arm_r_y, arm_r_z),
                hand_l=(-0.18, 0.0, _track(frame, ((142, -0.16), (144, -0.16),
                                                    (145, 0.04), (146, 0.04),
                                                    (147, -0.04), (148, -0.12),
                                                    (149, -0.15), (150, -0.16)))),
                hand_r=(-0.18, 0.0, -_track(frame, ((142, -0.16), (144, -0.16),
                                                     (145, 0.04), (146, 0.04),
                                                     (147, -0.04), (148, -0.12),
                                                     (149, -0.15), (150, -0.16)))),
                foot_l=(-0.28 * raise_u, 0.0, 0.08 * raise_u),
                foot_r=(0.22 * raise_u, 0.0, -0.08 * raise_u),
            )
        elif frame <= 168:
            # Second jump: soft anticipation, long stretch, exact 0.990m apex.
            if frame <= 153:
                z = BENCH_Z
            elif frame <= 158:
                u = (frame - 154) / 4.0
                z = BENCH_Z + 0.170 * math.sin(0.5 * math.pi * _clamp(u))
            else:
                u = (frame - 158) / 11.0
                z = BENCH_Z + 0.170 * (1.0 - _clamp(u)) ** 2
            sy = _track(frame, ((151, 1.0), (153, 0.86), (154, 0.94),
                                (155, 1.04), (156, 1.10), (157, 1.12), (158, 1.12),
                                (159, 1.10), (162, 1.04), (166, 0.96), (168, 0.91)))
            raise_u = _smooth((frame - 153) / 4.0) * (1.0 - _smooth((frame - 158) / 10.0))
            arm_l_x = _track(frame, ((151, -0.58), (153, -0.58), (154, -1.00),
                                    (155, -0.90), (156, -1.00), (157, -2.78),
                                    (158, -2.78), (160, -2.40), (161, -1.90),
                                    (162, -1.20), (164, -1.00), (166, -0.90), (168, -1.40)))
            arm_r_x = _track(frame, ((151, -1.52), (153, -1.52), (154, -1.40),
                                    (155, -1.65), (156, -2.30), (157, -2.78),
                                    (158, -2.78), (160, -2.40), (161, -1.90),
                                    (162, -1.60), (164, -1.55), (166, -1.45), (168, -1.80)))
            arm_l_y = _track(frame, ((151, 0.0), (154, -0.20), (155, -0.40),
                                    (156, -0.55), (157, -0.60), (158, -0.60),
                                    (161, -0.45), (162, -0.20), (164, -0.10),
                                    (166, -0.15), (168, -0.20)))
            arm_r_y = -arm_l_y
            arm_l_z = _track(frame, ((151, -1.25), (153, -1.25), (154, -1.20),
                                    (155, -1.10), (156, -0.70), (157, 0.16),
                                    (158, 0.16), (160, 0.00), (161, -0.25),
                                    (162, -0.70), (164, -0.70), (166, -0.50), (168, -0.40)))
            arm_r_z = _track(frame, ((151, 1.25), (153, 1.25), (154, 1.20),
                                    (155, 1.10), (156, 0.70), (157, -0.16),
                                    (158, -0.16), (160, 0.00), (161, 0.25),
                                    (162, 0.70), (164, 0.70), (166, 0.50), (168, 0.40)))
            _step_pose(
                step, frame, (0.210, 0.440, z), 1.55, sy,
                body=(-0.08 * raise_u, 0.0, 0.0),
                head=(_lerp(0.55, 0.64, raise_u), 0.0, 0.0),
                arm_l=(arm_l_x, arm_l_y, arm_l_z),
                arm_r=(arm_r_x, arm_r_y, arm_r_z),
                hand_l=(-0.18, 0.0, _track(frame, ((151, -0.16), (153, -0.16),
                                                    (155, -0.16), (156, -0.10),
                                                    (157, 0.04), (158, 0.04),
                                                    (160, 0.00), (162, -0.12),
                                                    (166, -0.10), (168, -0.08)))),
                hand_r=(-0.18, 0.0, -_track(frame, ((151, -0.16), (153, -0.16),
                                                     (155, -0.16), (156, -0.10),
                                                     (157, 0.04), (158, 0.04),
                                                     (160, 0.00), (162, -0.12),
                                                     (166, -0.10), (168, -0.08)))),
                foot_l=(-0.30 * raise_u, 0.0, 0.10 * raise_u),
                foot_r=(0.24 * raise_u, 0.0, -0.10 * raise_u),
            )
        elif frame <= 176:
            # Two soft landing beats, never a pancake.
            sy = _track(frame, ((169, 0.90), (170, 0.87), (172, 1.05),
                                (174, 0.98), (176, 1.0)))
            settle = _smooth((frame - 169) / 7.0)
            _step_pose(
                step, frame, tree_side, 1.55, sy,
                body=(0.0, 0.0, 0.0),
                head=(_lerp(0.40, -0.10, settle), 0.0, 0.0),
                arm_l=(_lerp(-1.40, -0.60, settle), _lerp(-0.20, 0.0, settle),
                       _lerp(-0.40, -0.75, settle)),
                arm_r=(_lerp(-1.80, -0.60, settle), _lerp(0.20, 0.0, settle),
                       _lerp(0.40, 0.75, settle)),
                hand_l=(-0.18, 0.0, -_lerp(0.08, 0.12, settle)),
                hand_r=(-0.18, 0.0, _lerp(0.08, 0.12, settle)),
            )
        else:
            # Low belly hold: both arms hang forward and inward, leaving the
            # entire sad face (brows, eyes, pout and left tear) unobstructed.
            yaw = _track(frame, ((177, 1.55), (182, 1.35), (192, 0.15), (216, 0.15)))
            if frame <= 192:
                sy = _track(frame, ((177, 1.0), (192, 0.96)))
            else:
                sy = 0.96 + 0.030 * math.sin(TAU * (frame - 193) / 40.0)
            droop = _smooth((frame - 177) / 15.0)
            _step_pose(
                step, frame, tree_side, yaw, sy,
                body=(0.060 + 0.020 * droop, 0.0, 0.0),
                head=(-0.10, 0.0, _lerp(0.0, -0.14, droop)),
                arm_l=(-0.60, 0.0, -0.75), arm_r=(-0.60, 0.0, 0.75),
                hand_l=(-0.18, 0.0, -0.16), hand_r=(-0.18, 0.0, 0.16),
            )
        _step_face_frame(duo, frame)

    _mesh_scale(bpy.data.objects["Step_Tear_L"], 176, (0.001,) * 3)
    for frame in range(177, 217):
        tear = _track(frame, ((177, 0.001), (183, 0.001), (192, 0.62), (216, 0.62)))
        _mesh_scale(bpy.data.objects["Step_Tear_L"], frame, (tear,) * 3)

    set_token_meter(stage, 176, 0.08, 0.0)
    set_token_meter(stage, 216, 0.08, 0.0)
    set_gold_check_glow(stage, 158, 0.82)
    set_gold_check_glow(stage, 176, 0.90)
    set_gold_check_glow(stage, 216, 0.80)


# ---------------------------------------------------------------------------
#  Shot 3 — gift, graceful whale, thinking, tail RESET, cheer
# ---------------------------------------------------------------------------

def _animate_shot3(scene, duo, stage) -> None:
    step = duo["step_rig"]
    whale = duo["whale_rig"]
    box = stage["objects"]["gift_box"]
    lid = stage["objects"]["gift_lid"]

    # Step: curiosity leads the body; the gold never leaves the palms.
    for frame in range(217, 317):
        scene.frame_set(frame)
        if frame <= 231:
            look = _smooth((frame - 217) / 3.0)
            follow = _smooth((frame - 220) / 8.0)
            sy = 0.96 + _breath(frame, 42.0, 0.024)
            _step_pose(
                step, frame, (0.210, 0.440, BENCH_Z), _lerp(0.15, 0.05, follow), sy,
                body=(0.080, 0.0, -0.025 * follow),
                head=(_lerp(-0.10, -0.05, look), 0.0,
                      _lerp(-0.14, -0.65, look)),
                arm_l=(-0.60, 0.0, -0.75), arm_r=(-0.60, 0.0, 0.75),
            )
        else:
            sy = 0.97 + _breath(frame, 42.0, 0.024)
            _step_pose(
                step, frame, (0.210, 0.440, BENCH_Z), 0.05, sy,
                body=(0.080, 0.0, 0.0),
                head=(0.06 + 0.015 * _breath(frame, 46.0, 1.0), 0.0, -0.55),
                arm_l=(-0.60, 0.0, -0.75), arm_r=(-0.60, 0.0, 0.75),
            )
        _step_face_frame(duo, frame)
        if frame <= 222:
            tear = _track(frame, ((217, 0.62), (222, 0.001)))
        else:
            tear = 0.001
        _mesh_scale(bpy.data.objects["Step_Tear_L"], frame, (tear,) * 3)
        _mesh_scale(bpy.data.objects["Step_Sparkle_L"], frame, (0.001,) * 3)
        _mesh_scale(bpy.data.objects["Step_Sparkle_R"], frame, (0.001,) * 3)

    # Gentle gift rattle: one slow, restrained wobble rather than a shake bug.
    box_base = SPEC.PROPS["gift_box"]["pos"]
    _key_transform(box, 1, location=box_base, rotation=(0.0, 0.0, 0.0))
    _key_transform(box, 216, location=box_base, rotation=(0.0, 0.0, 0.0))
    for frame in range(217, 233):
        ramp = _smooth((frame - 217) / 14.0)
        phase = TAU * (frame - 217) / 18.0
        amp = 0.007 * ramp
        loc = (box_base[0] + amp * math.sin(phase),
               box_base[1] + 0.55 * amp * math.sin(phase + 0.5),
               box_base[2] + 0.45 * amp * (1.0 - math.cos(phase)))
        rot = (0.18 * amp * math.sin(phase + 0.2),
               0.15 * amp * math.sin(phase + 0.7),
               0.22 * amp * math.sin(phase))
        if frame >= 231:
            settle = 1.0 - _smooth((frame - 231) / 2.0)
            loc = tuple(_lerp(box_base[i], loc[i], settle) for i in range(3))
            rot = tuple(v * settle for v in rot)
        _key_transform(box, frame, location=loc, rotation=rot)
    _key_transform(box, 360, location=box_base, rotation=(0.0, 0.0, 0.0))

    set_box_glow(stage, 1, 0.05)
    set_box_glow(stage, 217, 0.05)
    set_box_glow(stage, 230, 0.78)
    set_box_glow(stage, 240, 0.90)
    set_box_glow(stage, 270, 0.72)
    set_box_glow(stage, 312, 0.58)
    set_box_glow(stage, 316, 0.55)

    # Whale is genuinely inside/hidden through f230.
    _visibility(whale, 1, False)
    _visibility(whale, 230, False)
    _visibility(whale, 231, True)
    _rig_pose(whale, 1, SPEC.DS_WHALE["inside_box_pos"], 0.0)
    _rig_pose(whale, 230, SPEC.DS_WHALE["inside_box_pos"], 0.0)
    _all_neutral(whale, 230)
    _key_transform(whale, 230, scale=(0.45, 0.45, 0.45))
    _whale_face(duo, 230, 0, blink=0.0, aura=0.0)

    # One Pixar-style pop: compact inside the cavity, overshoot to 1.06,
    # settle to 0.98, then lock at 1.00 before the graceful swim.
    for frame, pop_scale in WHALE_POP_SCALE_KEYS:
        _key_transform(whale, frame, scale=(pop_scale, pop_scale, pop_scale))

    # f231..f270: a smooth dolphin arc, ±14° bank, lazy tail, delayed hat pom.
    # The first three centres stay inside the 0.200m cavity until the belly
    # clears the 0.135m walls; only then does the big fish yaw outward.
    whale_path = (
        (231, (-0.460, 0.500, BENCH_Z + 0.01570)),
        (232, (-0.460, 0.500, 0.885)),
        (233, (-0.460, 0.500, 0.970)),
        (234, (-0.455, 0.498, 1.045)),
        (236, (-0.400, 0.480, 1.180)),
        (242, (-0.260, 0.430, 1.420)),
        (248, (-0.100, 0.390, 1.480)),
        (254, (0.000, 0.360, 1.320)),
        (260, (0.020, 0.360, 1.170)),
        (270, (0.020, 0.360, 1.150)),
    )
    for frame in range(231, 271):
        scene.frame_set(frame)
        u = _smooth((frame - 231) / 39.0)
        pop_pose = _smooth((frame - 231) / 3.0)
        sy = 1.0 + (0.055 * math.sin(math.pi * u) +
                    _breath(frame, 44.0, 0.018)) * pop_pose
        yaw = _track(frame, ((231, 0.0), (233, 0.0), (238, 1.20), (246, 1.65),
                             (256, 1.80), (270, 1.75)))
        bank = 0.22 * math.sin(TAU * u) * (1.0 - _smooth((frame - 256) / 10.0))
        if frame >= 260:
            bank = _lerp(bank, -0.16, _smooth((frame - 260) / 10.0))
        bank *= pop_pose
        phase = TAU * (frame - 231) / 18.0
        delayed = TAU * (frame - 233) / 22.0
        _whale_pose(
            whale, frame, _catmull_path(frame, whale_path), yaw, sy,
            body=((-0.18 + 0.20 * u) * pop_pose, bank,
                  0.04 * math.sin(math.pi * u) * pop_pose),
            tail_base=(0.06 * math.sin(phase * 0.5) * pop_pose, 0.0,
                       0.28 * math.sin(phase) * pop_pose),
            tail_fluke=(0.04 * math.sin(phase * 0.5 - 0.4) * pop_pose, 0.0,
                        0.24 * math.sin(phase - 0.62) * pop_pose),
            fin_l=(-0.20 + 0.10 * u, 0.0,
                   0.34 + 0.06 * math.sin(phase) * pop_pose),
            fin_r=(-0.20 + 0.10 * u, 0.0,
                   -0.34 - 0.06 * math.sin(phase) * pop_pose),
            hat_tip=(0.12 * math.sin(delayed) * pop_pose,
                     0.05 * math.sin(delayed + 0.6) * pop_pose,
                     0.10 * math.sin(delayed - 0.3) * pop_pose),
        )
        _whale_face_frame(duo, frame)

    # f271..f302: gold -> tree -> RESET. Slow thinking tail, one natural blink.
    for frame in range(271, 303):
        scene.frame_set(frame)
        bob = 0.007 * math.sin(TAU * (frame - 271) / 40.0)
        sy = 1.0 + _breath(frame, 42.0, 0.022)
        yaw = _track(frame, ((271, 1.75), (278, 1.65), (286, 1.95), (302, 2.55)))
        pitch = _track(frame, ((271, 0.12), (278, 0.16), (286, 0.32), (302, 0.18)))
        bank = _track(frame, ((271, -0.16), (280, -0.08), (290, 0.06), (302, 0.02)))
        phase = TAU * (frame - 271) / 16.0
        _whale_pose(
            whale, frame, (0.020, 0.360, 1.150 + bob), yaw, sy,
            body=(pitch, bank, 0.0),
            tail_base=(0.05 * math.sin(phase * 0.5), 0.0,
                       0.34 * math.sin(phase)),
            tail_fluke=(0.04 * math.sin(phase * 0.5 - 0.4), 0.0,
                        0.30 * math.sin(phase - 0.62)),
            fin_l=(-0.16, 0.0, 0.38), fin_r=(-0.16, 0.0, -0.38),
            hat_tip=(0.08 * math.sin(TAU * (frame - 273) / 24.0),
                     0.04 * math.sin(TAU * (frame - 273) / 26.0 + 0.5),
                     0.07 * math.sin(TAU * (frame - 273) / 25.0 - 0.4)),
        )
        _whale_face_frame(duo, frame)

    # f303..f318: glide, turn, and a crisp but tiny tail tap. The f312 pose is
    # geometry-tuned so the fluke underside meets the pressed cap top.
    slap_path = (
        (302, (0.020, 0.360, 1.150 + 0.007 * math.sin(TAU * (302 - 271) / 40.0))),
        (306, (-0.095, 0.255, 1.000)),
        (310, (-0.115, 0.230, 0.945)),
        (312, (-0.076884, 0.287208, 0.885)),
        (314, (-0.058, 0.302, 0.970)),
        (318, (-0.100, 0.334, 1.055)),
    )
    for frame in range(303, 319):
        scene.frame_set(frame)
        sy = _track(frame, ((303, 1.0), (310, 0.96), (312, 1.0),
                            (314, 1.08), (318, 1.0)))
        yaw = _track(frame, ((302, 2.55), (310, 2.80), (312, 2.80),
                             (314, 2.55), (318, 1.55)))
        body_x = _track(frame, ((302, 0.18), (310, 0.20), (312, 0.08),
                                (314, -0.10), (318, -0.08)))
        tail_x = _track(frame, ((302, -0.10), (306, -0.35), (310, -0.90),
                                (312, -1.70), (314, -0.20), (318, 0.0)))
        fluke_x = _track(frame, ((302, -0.05), (310, -0.08), (312, 0.0),
                                 (314, 0.10), (318, 0.0)))
        _whale_pose(
            whale, frame, _catmull_path(frame, slap_path), yaw, sy,
            body=(body_x, 0.0, 0.0),
            tail_base=(tail_x, 0.0, 0.0), tail_fluke=(fluke_x, 0.0, 0.0),
            fin_l=(-0.10, 0.0, 0.48), fin_r=(-0.10, 0.0, -0.48),
            hat_tip=(0.06 * math.sin(TAU * (frame - 305) / 22.0),
                     0.03 * math.sin(TAU * (frame - 305) / 24.0 + 0.4),
                     0.05 * math.sin(TAU * (frame - 305) / 23.0 - 0.3)),
        )
        _whale_face_frame(duo, frame)
        # The crescent tucks its wingtips into the real button bay for the
        # single contact frame, then opens immediately; the keel still lands
        # exactly on the cap and the fin never cuts the titanium shell.
        fluke = bpy.data.objects["DS_TailFluke"]
        fluke_width = _track(frame, FLUKE_SLAP_WIDTH_KEYS)
        _key_transform(fluke, frame, scale=(fluke_width, 1.0, 1.0))
    _key_transform(fluke, ACT1_END, scale=(1.0, 1.0, 1.0))

    set_reset_button(stage, 310, 0.0)
    set_reset_button(stage, 312, 1.0)
    set_reset_button(stage, 360, 1.0)
    set_token_meter(stage, 310, 0.08, 0.0)
    set_token_meter(stage, 312, 0.04, 0.0)
    set_token_meter(stage, 314, 0.28, 0.35)
    set_token_meter(stage, 316, 1.0, 1.0)
    set_token_meter(stage, 360, 1.0, 1.0)

    # The RESET card now lives above both faces.  A forward Y offset keeps
    # the blooming card out of the whale's rising body without changing its
    # frozen alpha/scale performance.
    ribbon = stage["objects"]["reset_ribbon"]
    ribbon_location = (float(SPEC.PROPS["reset_ribbon"]["pos"][0]),
                       float(RESET_RIBBON_Y), float(RESET_RIBBON_Z))
    _key_transform(ribbon, 1, location=ribbon_location)
    _key_transform(ribbon, 313, location=ribbon_location)
    _key_transform(ribbon, 360, location=ribbon_location)
    _ribbon_bloom(stage, 313, 0.0, 0.05, -0.08)
    _ribbon_bloom(stage, 315, 0.0, 0.05, -0.08)
    _ribbon_bloom(stage, 316, 0.15, 0.28, -0.05)
    _ribbon_bloom(stage, 318, 0.72, 0.88, 0.035)
    _ribbon_bloom(stage, 320, 1.0, 1.12, -0.018)
    _ribbon_bloom(stage, 322, 1.0, 0.96, 0.010)
    _ribbon_bloom(stage, 324, 1.0, 1.04, -0.005)
    _ribbon_bloom(stage, 328, 1.0, 1.0, 0.0)
    _ribbon_bloom(stage, 360, 1.0, 1.0, 0.0)
    set_tree_lighting(stage, 312, 0.52)
    set_tree_lighting(stage, 316, 0.82)
    set_tree_lighting(stage, 360, 0.80)
    set_gold_check_glow(stage, 316, 0.75)

    # Lid: elegant rear-right lift, well clear of the left BankerLamp, then a
    # measured soft landing on the rear tabletop.
    closed = SPEC.PROPS["gift_box"]["lid_closed_pos"]
    opened = _lid_open_location(lid)
    stage["_act1_lid_open_pos"] = opened
    open_rot = SPEC.PROPS["gift_box"]["lid_open_rot"]
    lid_path = (
        (231, closed),
        (232, (-0.455, 0.600, 1.080)),
        (233, (-0.445, 0.720, 1.300)),
        (234, (-0.430, 0.780, 1.380)),
        (236, (-0.420, 0.820, 1.320)),
        (242, (-0.410, 0.790, 1.180)),
        (250, (-0.407, 0.782, 1.020)),
        (256, opened),
        (360, opened),
    )
    lid_rot = (
        (231, (0.0, 0.0, 0.0)),
        (232, (0.12, 0.18, -0.12)),
        (233, (0.35, 0.35, -0.28)),
        (234, (0.62, 0.48, -0.42)),
        (236, (0.75, 0.55, -0.50)),
        (242, (0.62, 0.42, -0.38)),
        (250, (0.30, -0.10, -0.12)),
        (256, open_rot),
        (360, open_rot),
    )
    _key_transform(lid, 1, location=closed, rotation=(0.0, 0.0, 0.0))
    _key_transform(lid, 230, location=closed, rotation=(0.0, 0.0, 0.0))
    for frame in range(231, 257):
        rotation = tuple(
            _track(frame, tuple((f, r[i]) for f, r in lid_rot))
            for i in range(3)
        )
        _key_transform(lid, frame, location=_catmull_path(frame, lid_path),
                       rotation=rotation)
    _key_transform(lid, 360, location=opened, rotation=open_rot)


# ---------------------------------------------------------------------------
#  f317..f360 — one happy hop, mutual nod, exact frozen handoff
# ---------------------------------------------------------------------------

def _animate_handoff(scene, duo, stage) -> None:
    step = duo["step_rig"]
    whale = duo["whale_rig"]
    gold = stage["objects"]["gold_check"]
    handoff = _handoff_contract(stage)

    cheer_path = (
        (317, (0.210, 0.440, BENCH_Z)),
        (321, (0.210, 0.440, BENCH_Z)),
        (325, (0.190, 0.435, BENCH_Z + 0.035)),
        (329, (0.160, 0.425, BENCH_Z + 0.008)),
        (333, (0.120, 0.415, BENCH_Z)),
        (338, (0.080, 0.405, BENCH_Z)),
        (353, handoff["step_pos"]),
    )
    for frame in range(317, 354):
        scene.frame_set(frame)
        sy = _track(frame, ((317, 0.98), (321, 0.89), (325, 1.10),
                            (329, 0.95), (333, 1.02), (338, 1.0), (353, 1.0)))
        yaw = _track(frame, ((317, 0.05), (333, -0.05), (353, handoff["step_yaw"])))
        nod = math.sin(TAU * (frame - 317) / 18.0) * (1.0 - _smooth((frame - 338) / 15.0))
        converge = _smooth((frame - 338) / 15.0)
        _step_pose(
            step, frame, _catmull_path(frame, cheer_path), yaw, sy,
            body=(_lerp(0.080, 0.0, converge), 0.0, 0.0),
            head=(_lerp(0.06 + 0.10 * nod, handoff["step_head_rot"][0], converge), 0.0,
                  _lerp(-0.18, handoff["step_head_rot"][2], converge)),
            arm_l=(_lerp(-0.60, handoff["step_arm_l_rot"][0], converge), 0.0,
                   _lerp(-0.75, handoff["step_arm_l_rot"][2], converge)),
            arm_r=(_lerp(-0.60, handoff["step_arm_r_rot"][0], converge), 0.0,
                   _lerp(0.75, handoff["step_arm_r_rot"][2], converge)),
            hand_l=(_lerp(-0.18, handoff["step_hand_l_rot"][0], converge), 0.0,
                    _lerp(-0.16, handoff["step_hand_l_rot"][2], converge)),
            hand_r=(_lerp(-0.18, handoff["step_hand_r_rot"][0], converge), 0.0,
                    _lerp(0.16, handoff["step_hand_r_rot"][2], converge)),
        )
        _step_face_frame(duo, frame)
        _mesh_scale(bpy.data.objects["Step_Tear_L"], frame, (0.001,) * 3)
        _mesh_scale(bpy.data.objects["Step_Sparkle_L"], frame, (0.90,) * 3)
        _mesh_scale(bpy.data.objects["Step_Sparkle_R"], frame, (0.90,) * 3)

    whale_cheer_path = (
        (318, (-0.100, 0.334, 1.055)),
        (326, (-0.120, 0.350, 1.020)),
        (342, (-0.170, 0.370, 0.980)),
        (348, (-0.185, 0.364, 0.988)),
        (353, handoff["whale_pos"]),
    )
    for frame in range(319, 354):
        scene.frame_set(frame)
        sy = _track(frame, ((319, 1.0), (326, 0.96), (342, 1.06),
                            (348, 1.0), (353, 1.0)))
        yaw = _track(frame, ((319, 1.55), (326, 1.05), (342, 1.65),
                             (348, 0.52), (353, handoff["whale_yaw"])))
        nod = math.sin(TAU * (frame - 319) / 18.0 - 0.4) * (1.0 - _smooth((frame - 338) / 15.0))
        _whale_pose(
            whale, frame, _catmull_path(frame, whale_cheer_path), yaw, sy,
            body=(0.08 * nod, 0.0, 0.0),
            tail_base=(0.04 * math.sin(TAU * (frame - 319) / 20.0), 0.0,
                       0.22 * math.sin(TAU * (frame - 319) / 18.0)),
            tail_fluke=(0.03 * math.sin(TAU * (frame - 319) / 21.0 - 0.3), 0.0,
                        0.18 * math.sin(TAU * (frame - 319) / 19.0 - 0.6)),
            fin_l=(-0.20, 0.0, 0.42), fin_r=(-0.20, 0.0, -0.42),
            hat_tip=(0.07 * math.sin(TAU * (frame - 321) / 22.0),
                     0.03 * math.sin(TAU * (frame - 321) / 24.0 + 0.4),
                     0.06 * math.sin(TAU * (frame - 321) / 23.0 - 0.3)),
        )
        _whale_face_frame(duo, frame)

    # f354..f360: every channel is explicitly frozen to the Act 2 contract.
    for frame in range(HANDOFF_START, ACT1_END + 1):
        _rig_pose(step, frame, handoff["step_pos"], handoff["step_yaw"])
        _all_neutral(step, frame)
        _bone_rot(step, "Head", frame, handoff["step_head_rot"])
        _bone_rot(step, "Arm_L", frame, handoff["step_arm_l_rot"])
        _bone_rot(step, "Hand_L", frame, handoff["step_hand_l_rot"])
        _bone_rot(step, "Arm_R", frame, handoff["step_arm_r_rot"])
        _bone_rot(step, "Hand_R", frame, handoff["step_hand_r_rot"])
        _mesh_scale(bpy.data.objects["Step_Tear_L"], frame,
                    (handoff["step_tear_scale"],) * 3)
        _mesh_scale(bpy.data.objects["Step_Sparkle_L"], frame,
                    (handoff["step_sparkle_scale"],) * 3)
        _mesh_scale(bpy.data.objects["Step_Sparkle_R"], frame,
                    (handoff["step_sparkle_scale"],) * 3)
        _step_face(duo, frame, handoff["step_expr"], blink=0.0,
                   blush=handoff["step_blush"])

        _rig_pose(whale, frame, handoff["whale_pos"], handoff["whale_yaw"])
        _all_neutral(whale, frame)
        _key_transform(whale, frame, scale=(1.0, 1.0, 1.0))
        _whale_face(duo, frame, handoff["whale_expr"], blink=0.0,
                    aura=handoff["whale_aura"])

        _key_transform(gold, frame, handoff["gold_check_pos"], handoff["gold_check_rot"],
                       scale=(1.0, 1.0, 1.0))
        _key_transform(stage["objects"]["gift_lid"], frame,
                       handoff["lid_pos"], handoff["lid_rot"], scale=(1.0, 1.0, 1.0))
        _key_transform(stage["objects"]["gift_box"], frame,
                       SPEC.PROPS["gift_box"]["pos"], (0.0, 0.0, 0.0),
                       scale=(1.0, 1.0, 1.0))
        set_reset_button(stage, frame, handoff["button_press"])
        set_token_meter(stage, frame, handoff["meter_fill"], handoff["meter_hue"])
        set_box_glow(stage, frame, handoff["box_inner_glow"])
        set_gold_check_glow(stage, frame, handoff["gold_glow"])
        _ribbon_bloom(stage, frame, handoff["reset_ribbon_alpha"], 1.0, 0.0)
        set_tree_lighting(stage, frame, handoff["tree_power"])

    # Explicit anti-spoiler locks for the whole Act.
    set_tree_crown(stage, 1, 0.0)
    set_tree_crown(stage, ACT1_END, 0.0)
    set_step5_cube(stage, 1, 0.0, 0.0, 0.0)
    set_step5_cube(stage, ACT1_END, 0.0, 0.0, 0.0)
    set_title_reveal(stage, 1, 0.0)
    set_title_reveal(stage, ACT1_END, 0.0)


# ---------------------------------------------------------------------------
#  public animation entry point
# ---------------------------------------------------------------------------

def animate_act1(scene, duo_assets, stage_assets) -> dict:
    """Write the complete natural Act 1 performance and return f360 state."""
    scene.frame_start = ACT1_START
    scene.frame_end = max(int(SPEC.FRAME_END), ACT1_END)

    _animate_shot1(scene, duo_assets, stage_assets)
    _animate_shot2(scene, duo_assets, stage_assets)
    _animate_shot3(scene, duo_assets, stage_assets)
    _animate_handoff(scene, duo_assets, stage_assets)

    # Grounding first, then the gold is baked against the final measured palms.
    _ground_step(scene, duo_assets)
    _bake_gold_hold(scene, duo_assets, stage_assets)

    scene.frame_set(ACT1_END)
    bpy.context.view_layer.update()
    return _read_handoff(duo_assets, stage_assets)


# ---------------------------------------------------------------------------
#  measurement / mandatory no-render CPU self-test
# ---------------------------------------------------------------------------

def _node_value(assets, key) -> float:
    return float(assets["nodes"][key].outputs[0].default_value)


def _read_handoff(duo, stage) -> dict:
    step = duo["step_rig"]
    whale = duo["whale_rig"]
    gold = stage["objects"]["gold_check"]
    cap = stage["objects"]["reset_button_cap"]
    lid = stage["objects"]["gift_lid"]
    button_z = SPEC.PROPS["token_meter"]["button_world_pos"][2]
    press_dz = SPEC.PROPS["token_meter"]["button_press_dz"]
    return {
        "step_pos": tuple(float(v) for v in step.location),
        "step_yaw": float(step.rotation_euler.z),
        "step_expr": int(round(_node_value(duo, "step_expr"))),
        "step_blush": _node_value(duo, "step_blush"),
        "step_head_rot": tuple(float(v) for v in step.pose.bones["Head"].rotation_euler),
        "step_arm_l_rot": tuple(float(v) for v in step.pose.bones["Arm_L"].rotation_euler),
        "step_hand_l_rot": tuple(float(v) for v in step.pose.bones["Hand_L"].rotation_euler),
        "step_arm_r_rot": tuple(float(v) for v in step.pose.bones["Arm_R"].rotation_euler),
        "step_hand_r_rot": tuple(float(v) for v in step.pose.bones["Hand_R"].rotation_euler),
        "step_tear_scale": float(bpy.data.objects["Step_Tear_L"].scale.x),
        "step_sparkle_scale": float(bpy.data.objects["Step_Sparkle_L"].scale.x),
        "whale_pos": tuple(float(v) for v in whale.location),
        "whale_yaw": float(whale.rotation_euler.z),
        "whale_expr": int(round(_node_value(duo, "whale_expr"))),
        "whale_aura": _node_value(duo, "whale_aura"),
        "gold_check_pos": tuple(float(v) for v in gold.location),
        "gold_check_rot": tuple(float(v) for v in gold.rotation_euler),
        "gold_glow": _node_value(stage, "gold_glow"),
        "lid_pos": tuple(float(v) for v in lid.location),
        "lid_rot": tuple(float(v) for v in lid.rotation_euler),
        "button_press": float((cap.location.z - button_z) / press_dz),
        "meter_fill": _node_value(stage, "meter_fill"),
        "meter_hue": _node_value(stage, "meter_hue"),
        "box_inner_glow": _node_value(stage, "box_inner_glow"),
        "reset_ribbon_alpha": _node_value(stage, "ribbon_alpha"),
        "tree_crown_alpha": _node_value(stage, "crown_alpha"),
        "step5_cube_alpha": _node_value(stage, "cube_alpha"),
        "title_alpha": _node_value(stage, "title_alpha"),
        "tree_power": _node_value(stage, "tree_power"),
    }


def _full_handoff_signature(duo, stage) -> dict:
    state = _read_handoff(duo, stage)
    state["bones"] = {}
    for rig_name, rig in (("step", duo["step_rig"]), ("whale", duo["whale_rig"])):
        state["bones"][rig_name] = {
            pb.name: {
                "location": tuple(float(v) for v in pb.location),
                "rotation": tuple(float(v) for v in pb.rotation_euler),
                "scale": tuple(float(v) for v in pb.scale),
            }
            for pb in rig.pose.bones
        }
    state["nodes"] = {
        **{key: _node_value(duo, key) for key in duo["nodes"]},
        **{key: _node_value(stage, key) for key in stage["nodes"]},
    }
    state["objects"] = {}
    for name in ("Step_Tear_L", "Step_Sparkle_L", "Step_Sparkle_R"):
        obj = bpy.data.objects[name]
        state["objects"][name] = {
            "location": tuple(float(v) for v in obj.location),
            "rotation": tuple(float(v) for v in obj.rotation_euler),
            "scale": tuple(float(v) for v in obj.scale),
        }
    for key in ("gift_box", "gift_lid", "gold_check", "reset_button_cap", "reset_ribbon"):
        obj = stage["objects"][key]
        state["objects"][key] = {
            "location": tuple(float(v) for v in obj.location),
            "rotation": tuple(float(v) for v in obj.rotation_euler),
            "scale": tuple(float(v) for v in obj.scale),
            "hidden": float(obj.hide_render),
        }
    return state


def _flatten_numbers(value):
    if isinstance(value, dict):
        for key in sorted(value):
            yield from _flatten_numbers(value[key])
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _flatten_numbers(item)
    else:
        yield float(value)


def _compare_handoff(actual, expected, tol=1.0e-4) -> float:
    if set(actual) != set(expected):
        raise AssertionError("handoff keys differ: %s" % (set(actual) ^ set(expected)))
    worst = 0.0
    for key in expected:
        a = list(_flatten_numbers(actual[key]))
        e = list(_flatten_numbers(expected[key]))
        if len(a) != len(e):
            raise AssertionError("handoff shape differs: " + key)
        for av, ev in zip(a, e):
            worst = max(worst, abs(av - ev))
    if worst > tol:
        raise AssertionError("handoff max error %.9g > %.1e" % (worst, tol))
    return worst


def _all_animated_ids():
    ids = list(bpy.data.objects)
    ids.extend(mat.node_tree for mat in bpy.data.materials if mat.use_nodes)
    ids.extend(bpy.data.node_groups)
    return ids


def _validate_keyframes() -> dict:
    count = 0
    min_frame = 10 ** 9
    max_frame = -10 ** 9
    for id_block in _all_animated_ids():
        anim = getattr(id_block, "animation_data", None)
        if anim is None:
            continue
        if anim.drivers:
            raise AssertionError("Python drivers are forbidden: %s" % id_block.name)
        if anim.action is None:
            continue
        for fc in anim.action.fcurves:
            for kp in fc.keyframe_points:
                frame = float(kp.co.x)
                value = float(kp.co.y)
                if not math.isfinite(frame) or not math.isfinite(value):
                    raise AssertionError("NaN/Inf keyframe: %s %s" % (id_block.name, fc.data_path))
                if frame < ACT1_START - 1.0e-6 or frame > ACT1_END + 1.0e-6:
                    raise AssertionError("keyframe outside Act 1: %s %s f=%s" %
                                         (id_block.name, fc.data_path, frame))
                min_frame = min(min_frame, frame)
                max_frame = max(max_frame, frame)
                count += 1
    if count == 0:
        raise AssertionError("no Act 1 keyframes written")
    return {"keyframe_points": count, "min_frame": min_frame, "max_frame": max_frame}


def _hidden(root) -> bool:
    return all(bool(obj.hide_render) for obj in _hierarchy(root))


def _validate_story_beats(scene, duo, stage) -> dict:
    step = duo["step_rig"]
    whale = duo["whale_rig"]
    gold = stage["objects"]["gold_check"]
    cap = stage["objects"]["reset_button_cap"]
    ribbon = stage["objects"]["reset_ribbon"]

    scene.frame_set(1)
    bpy.context.view_layer.update()
    if (step.location - Vector(SPEC.STEP_BLOB["start_pos"])).length > 1.0e-6:
        raise AssertionError("f1 Step position contract failed")
    if not 0.28 <= step.pose.bones["Head"].rotation_euler.x <= 0.34:
        raise AssertionError("f1 Step is not looking up at the tall tree")
    if _node_value(duo, "step_expr") != 1 or abs(_node_value(stage, "meter_fill") - 0.08) > 1.0e-6:
        raise AssertionError("f1 worried face / low red meter contract failed")

    scene.frame_set(38)
    bpy.context.view_layer.update()
    if step.pose.bones["Head"].rotation_euler.x >= -0.20:
        raise AssertionError("f38 head did not look down first")
    if abs(step.rotation_euler.z - 0.35) > 1.0e-6:
        raise AssertionError("f38 body followed before the head lead")
    scene.frame_set(44)
    bpy.context.view_layer.update()
    if step.rotation_euler.z < 1.0 or _node_value(duo, "step_expr") != 3:
        raise AssertionError("f44 body/eyes did not follow the spotted check")

    scene.frame_set(72)
    bpy.context.view_layer.update()
    if (step.location - Vector((-0.230, 0.360, BENCH_Z))).length > 1.0e-6:
        raise AssertionError("f72 tiny-step arrival contract failed")

    scene.frame_set(91)
    bpy.context.view_layer.update()
    if (gold.location - _hold_location(step, step.rotation_euler.z, 91)).length > 1.0e-5:
        raise AssertionError("f91 gold is not in the measured two-palm hold")

    scene.frame_set(132)
    bpy.context.view_layer.update()
    if (step.location - Vector((0.210, 0.440, BENCH_Z))).length > 1.0e-6:
        raise AssertionError("f132 tree-side arrival contract failed")
    walk_bounces = {}
    for start_frame, end_frame in ((45, 72), (97, 132)):
        values = []
        for frame in range(start_frame, end_frame + 1):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            values.append(float(step.location.z - BENCH_Z))
        walk_bounces["f%d_f%d" % (start_frame, end_frame)] = max(values)
        if max(values) > 0.012 + 1.0e-6:
            raise AssertionError("tiny-step bounce exceeded 12mm: %.6f" % max(values))
    scene.frame_set(138)
    bpy.context.view_layer.update()
    if step.pose.bones["Head"].rotation_euler.x < 0.50:
        raise AssertionError("f138 height-check head-up beat failed")

    scene.frame_set(146)
    bpy.context.view_layer.update()
    first_jump_min = _evaluated_world_min_z(duo["step_meshes"])
    if first_jump_min < BENCH_Z + 0.08:
        raise AssertionError("f146 first hop clearance too small: %.6f" % first_jump_min)

    scene.frame_set(158)
    bpy.context.view_layer.update()
    jump_min = _evaluated_world_min_z(duo["step_meshes"])
    gold_top = _evaluated_world_max_z(tuple(_hierarchy(gold)))
    if abs(step.location.z - 0.990) > 1.0e-6:
        raise AssertionError("f158 apex height contract failed")
    if abs(step.pose.bones["Body"].scale.y - 1.12) > 1.0e-6:
        raise AssertionError("f158 gentle stretch contract failed")
    if jump_min < BENCH_Z + 0.10:
        raise AssertionError("f158 jump clearance too small: %.6f" % jump_min)
    if gold_top > SPEC.PROPS["hero_tree"]["socket_pos"][2] - 0.30 + 1.0e-6:
        raise AssertionError("f158 comedy gap collapsed: gold top %.6f" % gold_top)

    scene.frame_set(169)
    bpy.context.view_layer.update()
    if abs(step.location.z - BENCH_Z) > 1.0e-6:
        raise AssertionError("f169 feet did not return to the bench")
    landing_scales = {}
    for frame, expected in ((170, 0.87), (172, 1.05), (174, 0.98), (176, 1.0)):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        landing_scales[frame] = float(step.pose.bones["Body"].scale.y)
        if abs(landing_scales[frame] - expected) > 1.0e-6:
            raise AssertionError("f%d landing rebound %.6f != %.6f" %
                                 (frame, landing_scales[frame], expected))

    scene.frame_set(192)
    bpy.context.view_layer.update()
    if abs(step.rotation_euler.z - 0.15) > 1.0e-6:
        raise AssertionError("f192 camera-facing yaw contract failed")
    if abs(step.pose.bones["Head"].rotation_euler.x + 0.10) > 1.0e-6:
        raise AssertionError("f192 sad head pitch contract failed")
    if abs(step.pose.bones["Head"].rotation_euler.z + 0.14) > 1.0e-6:
        raise AssertionError("f192 shy head tilt contract failed")
    if abs(bpy.data.objects["Step_Tear_L"].scale.x - 0.62) > 1.0e-6:
        raise AssertionError("f192 tear did not gently reach 0.62")
    if _node_value(duo, "step_expr") != 0:
        raise AssertionError("f192 sad expression contract failed")

    sigh_values = []
    for frame in range(193, 217):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        sigh_values.append(float(step.pose.bones["Body"].scale.y))
    if max(sigh_values) - min(sigh_values) < 0.04:
        raise AssertionError("f193..f216 sad sigh breath froze")

    scene.frame_set(220)
    bpy.context.view_layer.update()
    if _node_value(duo, "step_blink") < 0.999 or _node_value(duo, "step_expr") != 1:
        raise AssertionError("f220 curious blink/surprise contract failed")

    scene.frame_set(252)
    bpy.context.view_layer.update()
    if abs(whale.pose.bones["Body"].rotation_euler.y) > math.radians(14.0) + 1.0e-6:
        raise AssertionError("f252 whale is barrel-rolling instead of gliding")
    if whale.location.z < 1.20:
        raise AssertionError("f252 dolphin arc is too low")

    scene.frame_set(270)
    bpy.context.view_layer.update()
    if (whale.location - Vector((0.020, 0.360, 1.150))).length > 1.0e-6:
        raise AssertionError("f270 whale greeting position contract failed")
    if _node_value(duo, "whale_expr") != 0:
        raise AssertionError("f270 whale greeting expression contract failed")

    scene.frame_set(289)
    bpy.context.view_layer.update()
    if _node_value(duo, "whale_expr") != 1 or _node_value(duo, "whale_blink") < 0.999:
        raise AssertionError("f289 thinking blink contract failed")

    scene.frame_set(312)
    bpy.context.view_layer.update()
    expected_cap_z = SPEC.PROPS["token_meter"]["button_world_pos"][2] - 0.016
    if abs(cap.location.z - expected_cap_z) > 1.0e-6:
        raise AssertionError("f312 RESET cap is not pressed by 16mm")
    fluke_points = _evaluated_world_points((bpy.data.objects["DS_TailFluke"],))
    fluke_center = sum(fluke_points, Vector()) / len(fluke_points)
    fluke_min_z = min(point.z for point in fluke_points)
    cap_top_z = _evaluated_world_max_z((bpy.data.objects["ResetButton_RedDome"],))
    button_xy = SPEC.PROPS["token_meter"]["button_world_pos"][:2]
    tail_xy_error = math.hypot(float(fluke_center.x) - button_xy[0],
                               float(fluke_center.y) - button_xy[1])
    if tail_xy_error > 0.006:
        raise AssertionError("f312 tail misses RESET button: %.6f" % tail_xy_error)
    if abs(fluke_min_z - cap_top_z) > 0.001:
        raise AssertionError("f312 tail/button contact gap: %.6f" % (fluke_min_z - cap_top_z))
    whale_min_z = _evaluated_world_min_z(duo["whale_meshes"])
    if whale_min_z < BENCH_Z - 0.006:
        raise AssertionError("f312 whale penetrates bench: %.6f" % whale_min_z)
    shell = bpy.data.objects["TokenMeter_TitaniumShell"]
    shell_points = _evaluated_world_points((shell,))
    body_points = _evaluated_world_points((bpy.data.objects["DS_Body"],))
    shell_min = Vector(tuple(min(p[i] for p in shell_points) for i in range(3)))
    shell_max = Vector(tuple(max(p[i] for p in shell_points) for i in range(3)))
    body_min = Vector(tuple(min(p[i] for p in body_points) for i in range(3)))
    body_max = Vector(tuple(max(p[i] for p in body_points) for i in range(3)))
    xy_overlap = not (body_max.x < shell_min.x or body_min.x > shell_max.x or
                      body_max.y < shell_min.y or body_min.y > shell_max.y)
    shell_bvh = _evaluated_world_bvh((shell,))
    body_bvh = _evaluated_world_bvh((bpy.data.objects["DS_Body"],))
    body_shell_clearance = (float(body_min.z - shell_max.z) if xy_overlap else
                            min(float(shell_bvh.find_nearest(p)[3])
                                for p in body_points[::max(1, len(body_points) // 800)]))
    if body_shell_clearance < 0.015 - 1.0e-6:
        raise AssertionError("f312 DS_Body/TokenMeter clearance: %.6f" %
                             body_shell_clearance)
    if body_bvh.overlap(shell_bvh):
        raise AssertionError("f312 DS_Body intersects TokenMeter shell")
    fluke_shell_overlap = len(_evaluated_world_bvh(
        (bpy.data.objects["DS_TailFluke"],)).overlap(shell_bvh))
    if fluke_shell_overlap:
        raise AssertionError("f312 tail fluke intersects TokenMeter shell: %d" %
                             fluke_shell_overlap)

    for frame in range(316, 361):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        if _node_value(stage, "meter_fill") < 0.999 or _node_value(stage, "meter_hue") < 0.999:
            raise AssertionError("meter is not full green at f%d" % frame)
        if _node_value(stage, "ribbon_alpha") <= 0.001 or ribbon.hide_render:
            raise AssertionError("RESET ribbon is not visible at f%d" % frame)

    scene.frame_set(325)
    bpy.context.view_layer.update()
    if step.location.z - BENCH_Z > 0.04 or abs(step.pose.bones["Body"].scale.y - 1.10) > 1.0e-6:
        raise AssertionError("f325 happy hop/stretch contract failed")

    for frame in (1, 158, 190, 314, 360):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        for key in ("tree_crown", "step5_cube", "title_group"):
            if not _hidden(stage["objects"][key]):
                raise AssertionError("Act 1 spoiler visible at f%d: %s" % (frame, key))
        if abs(_node_value(stage, "crown_alpha")) > 1.0e-6:
            raise AssertionError("tree crown alpha leaked at f%d" % frame)
        if abs(_node_value(stage, "cube_alpha")) > 1.0e-6:
            raise AssertionError("STEP 5 cube alpha leaked at f%d" % frame)
        if abs(_node_value(stage, "title_alpha")) > 1.0e-6:
            raise AssertionError("title alpha leaked at f%d" % frame)
    for frame in (1, 120, 225, 230):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        if not _hidden(whale):
            raise AssertionError("whale visible before f231 at f%d" % frame)
    scene.frame_set(231)
    bpy.context.view_layer.update()
    if _hidden(whale):
        raise AssertionError("whale is not visible at f231")

    return {
        "f146_first_jump_min_z": first_jump_min,
        "tiny_step_max_bounce_m": walk_bounces,
        "f158_jump_min_z": jump_min,
        "f158_gold_top_z": gold_top,
        "f158_tree_gap_m": SPEC.PROPS["hero_tree"]["socket_pos"][2] - gold_top,
        "f169_landing_scales": landing_scales,
        "f193_f216_sigh_sy_range": [min(sigh_values), max(sigh_values)],
        "f312_cap_z": expected_cap_z,
        "f312_tail_center": tuple(float(v) for v in fluke_center),
        "f312_tail_min_z": fluke_min_z,
        "f312_tail_contact_gap_m": fluke_min_z - cap_top_z,
        "f312_tail_xy_error": tail_xy_error,
        "f312_whale_min_z": whale_min_z,
        "f312_body_shell_clearance_m": body_shell_clearance,
        "f312_body_shell_required_m": 0.015,
        "f312_fluke_shell_overlap_pairs": fluke_shell_overlap,
        "whale_bank_limit_degrees": 14.0,
        "meter_green_f316_f360": True,
        "ribbon_visible_f316_f360": True,
    }


def _validate_gold_hold_contact(scene, duo, stage) -> dict:
    step = duo["step_rig"]
    gold = stage["objects"]["gold_check"]
    max_hold_error = 0.0
    max_midpoint_distance = 0.0
    max_palm_distance = 0.0
    worst_frame = None
    for frame in range(GOLD_HOLD_START, ACT1_END + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        left, right = _palm_centers(step)
        midpoint = (left + right) * 0.5
        center = gold.location.copy()
        midpoint_distance = (center - midpoint).length
        palm_distance = max((center - left).length, (center - right).length)
        if palm_distance > max_palm_distance:
            max_palm_distance = palm_distance
            worst_frame = frame
        max_midpoint_distance = max(max_midpoint_distance, midpoint_distance)
        if midpoint_distance > 0.110:
            raise AssertionError("gold left the palm midpoint at f%d: %.6f" %
                                 (frame, midpoint_distance))
        if palm_distance > LOW_PALM_CENTER_MAX:
            raise AssertionError("gold lost two-hand contact at f%d: %.6f" %
                                 (frame, palm_distance))
        if frame < HANDOFF_START:
            expected = _hold_location(step, float(step.rotation_euler.z), frame)
            error = (center - expected).length
            max_hold_error = max(max_hold_error, error)
            if error > 1.0e-5:
                raise AssertionError("gold/palm bake drift at f%d: %.9g" % (frame, error))
        else:
            expected = Vector(SPEC.HANDOFF_F360["gold_check_pos"])
            if (center - expected).length > 1.0e-6:
                raise AssertionError("f%d handoff gold drift" % frame)
    return {
        "frame_range": "f91..f360",
        "frames_checked": ACT1_END - GOLD_HOLD_START + 1,
        "max_hold_error_m": max_hold_error,
        "max_midpoint_distance_m": max_midpoint_distance,
        "max_palm_center_distance_m": max_palm_distance,
        "worst_frame": worst_frame,
        "allowed_palm_center_distance_m": LOW_PALM_CENTER_MAX,
    }


def _validate_low_gold_hold(scene, duo, stage) -> dict:
    """The sad-face badge stays on the low belly and tightly on both palms."""
    gold = stage["objects"]["gold_check"]
    min_dz = float("inf")
    max_dz = float("-inf")
    sad_max_dz = float("-inf")
    max_palm_distance = 0.0
    worst_frame = None
    for frame in range(LOW_HOLD_START, LOW_HOLD_END + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        dz = float(gold.location.z - BENCH_Z)
        min_dz = min(min_dz, dz)
        max_dz = max(max_dz, dz)
        if 186 <= frame <= 216:
            sad_max_dz = max(sad_max_dz, dz)
        if dz < LOW_GOLD_Z_MIN - 1.0e-6 or dz > LOW_GOLD_Z_MAX + 1.0e-6:
            raise AssertionError("f%d low gold center %.6f outside [%.3f,%.3f]" %
                                 (frame, dz, LOW_GOLD_Z_MIN, LOW_GOLD_Z_MAX))
        if 186 <= frame <= 216 and dz > 0.125 + 1.0e-6:
            raise AssertionError("f%d gold rises into the sad face: %.6f" % (frame, dz))
        left, right = _palm_centers(duo["step_rig"])
        palm_distance = max((gold.location - left).length,
                            (gold.location - right).length)
        if palm_distance > max_palm_distance:
            max_palm_distance = palm_distance
            worst_frame = frame
        if palm_distance > LOW_PALM_CENTER_MAX:
            raise AssertionError("f%d low gold lost palm contact: %.6f" %
                                 (frame, palm_distance))
    if max_dz >= 0.135:
        raise AssertionError("low gold reaches the chin plane: %.6f" % max_dz)
    return {
        "frame_range": "f177..f316",
        "frames_checked": LOW_HOLD_END - LOW_HOLD_START + 1,
        "gold_center_dz_range_m": [min_dz, max_dz],
        "required_center_range_m": [LOW_GOLD_Z_MIN, LOW_GOLD_Z_MAX],
        "f186_f216_max_center_dz_m": sad_max_dz,
        "chin_plane_dz_m": 0.135,
        "max_palm_center_distance_m": max_palm_distance,
        "worst_palm_frame": worst_frame,
        "face_plane_clear": True,
    }


def _validate_gold_body_clearance(scene, duo, stage) -> dict:
    """Every low-hold badge surface is strictly outside the evaluated belly."""
    gold_body = bpy.data.objects["GoldCheck_EightPetalBody"]
    body = bpy.data.objects["Step_Body"]
    samples = {}
    intersection_frames = []
    low_gap_min = float("inf")
    low_gap_max = float("-inf")
    for frame in range(LOW_HOLD_START, ACT1_END + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        overlap = len(_evaluated_world_bvh((gold_body,)).overlap(
            _evaluated_world_bvh((body,))))
        gap = _gold_back_surface_gap(gold_body, body)
        if overlap:
            intersection_frames.append((frame, overlap))
            raise AssertionError("f%d GoldCheck/Step_Body triangle overlaps: %d" %
                                 (frame, overlap))
        if frame <= LOW_HOLD_END:
            low_gap_min = min(low_gap_min, gap)
            low_gap_max = max(low_gap_max, gap)
            if not LOW_GOLD_BACK_GAP_MIN - 1.0e-6 <= gap <= LOW_GOLD_BACK_GAP_MAX + 1.0e-6:
                raise AssertionError("f%d GoldCheck back gap outside 2–6mm: %.6f" %
                                     (frame, gap))
        if frame in (190, 312, 360):
            samples[frame] = {
                "triangle_overlap_pairs": overlap,
                "back_surface_gap_m": gap,
                "gold_center_z": float(stage["objects"]["gold_check"].location.z),
            }
    return {
        "frame_range": "f177..f360",
        "frames_checked": ACT1_END - LOW_HOLD_START + 1,
        "intersection_frames": intersection_frames,
        "low_hold_back_gap_range_m": [low_gap_min, low_gap_max],
        "required_low_hold_back_gap_m": [LOW_GOLD_BACK_GAP_MIN, LOW_GOLD_BACK_GAP_MAX],
        "samples": samples,
    }


def _validate_lid_lamp_clearance(scene, duo, stage) -> dict:
    """Build the real BankerLamp geometry and audit the complete lid arc."""
    import workshop_env.mod_workbench as workbench

    collection = bpy.data.collections.new("Act1_LidLampAudit")
    scene.collection.children.link(collection)
    ctx = workbench._Ctx(collection)
    ctx.light = None
    ctx.table = None
    workbench._build_lamp(ctx)
    bpy.context.view_layer.update()
    lamp_meshes = tuple(obj for obj in ctx.props[0].objs if obj.type == "MESH")
    lamp_bvh = _evaluated_world_bvh(lamp_meshes)
    lid = stage["objects"]["gift_lid"]
    lid_meshes = tuple(obj for obj in _hierarchy(lid) if obj.type == "MESH")
    samples = {}
    intersections = []
    min_clearance = float("inf")
    min_clearance_frame = None
    try:
        for frame in range(231, ACT1_END + 1):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            lid_bvh = _evaluated_world_bvh(lid_meshes)
            overlap = len(lid_bvh.overlap(lamp_bvh))
            if overlap:
                intersections.append((frame, overlap))
                raise AssertionError("f%d GiftLid intersects BankerLamp: %d" %
                                     (frame, overlap))
            points = _evaluated_world_points(lid_meshes)
            clearance = min(float(lamp_bvh.find_nearest(point)[3])
                            for point in points[::max(1, len(points) // 800)])
            if clearance < min_clearance:
                min_clearance = clearance
                min_clearance_frame = frame
            if frame in (235, 240, 250):
                samples[frame] = {
                    "position": tuple(float(v) for v in lid.location),
                    "rotation": tuple(float(v) for v in lid.rotation_euler),
                    "triangle_overlap_pairs": overlap,
                    "lamp_surface_clearance_m": clearance,
                }
        if min_clearance < 0.03:
            raise AssertionError("GiftLid/BankerLamp safety gap too small: %.6f at f%d" %
                                 (min_clearance, min_clearance_frame))
        scene.frame_set(ACT1_END)
        bpy.context.view_layer.update()
        lid_points = _evaluated_world_points(lid_meshes)
        landing_min_z = min(float(point.z) for point in lid_points)
        landing_max_y = max(float(point.y) for point in lid_points)
        if not BENCH_Z + 0.0005 <= landing_min_z <= BENCH_Z + 0.003:
            raise AssertionError("GiftLid is not seated on the bench: %.6f" % landing_min_z)
        if landing_max_y > SPEC.BENCH_BOUNDS["y_max"] + 0.001:
            raise AssertionError("GiftLid overhangs the rear bench edge: %.6f" % landing_max_y)
        return {
            "obstacle": "BankerLamp",
            "frame_range": "f231..f360",
            "frames_checked": ACT1_END - 231 + 1,
            "triangle_overlap_pairs": 0,
            "min_lamp_clearance_m": min_clearance,
            "min_lamp_clearance_frame": min_clearance_frame,
            "required_lamp_clearance_m": 0.03,
            "samples": samples,
            "f360_landing_min_z": landing_min_z,
            "f360_landing_max_y": landing_max_y,
        }
    finally:
        for obj in list(collection.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(collection)


def _validate_ribbon_clearance(scene, duo, stage) -> dict:
    """Prove the raised RESET card is above both faces in world and screen space."""
    from bpy_extras.object_utils import world_to_camera_view
    from build_film import CAMERA_SHOTS

    ribbon = stage["objects"]["reset_ribbon"]
    ribbon_meshes = tuple(obj for obj in _hierarchy(ribbon) if obj.type == "MESH")
    hero_meshes = tuple(bpy.data.objects[name] for name in (
        "Step_Body", "Step_FaceDecal", "DS_Body", "DS_FaceDecal",
        "DS_HatCone", "DS_HatFurRim", "DS_HatPom",
    ))
    intersections = []
    for frame in range(316, ACT1_END + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        ribbon_bvh = _evaluated_world_bvh(ribbon_meshes)
        for obj in hero_meshes:
            overlap = len(ribbon_bvh.overlap(_evaluated_world_bvh((obj,))))
            if overlap:
                intersections.append((frame, obj.name, overlap))
                raise AssertionError("f%d RESET ribbon intersects %s: %d" %
                                     (frame, obj.name, overlap))

    spec = next(item for item in CAMERA_SHOTS if item["name"] == "Cam_Shot3")
    previous_camera = scene.camera
    camera_data = bpy.data.cameras.new("Act1_RibbonAuditCamera")
    camera_data.sensor_width = float(spec["sensor"])
    camera_data.sensor_fit = "HORIZONTAL"
    camera = bpy.data.objects.new("Act1_RibbonAuditCamera", camera_data)
    scene.collection.objects.link(camera)
    aim = bpy.data.objects.new("Act1_RibbonAuditAim", None)
    scene.collection.objects.link(aim)
    constraint = camera.constraints.new("TRACK_TO")
    constraint.target = aim
    constraint.track_axis = "TRACK_NEGATIVE_Z"
    constraint.up_axis = "UP_Y"
    try:
        for frame, location, target in spec["keys"]:
            camera.location = location
            camera.keyframe_insert(data_path="location", frame=frame)
            aim.location = target
            aim.keyframe_insert(data_path="location", frame=frame)
        for frame, lens in spec.get("lens_keys", ()):
            camera_data.lens = float(lens)
            camera_data.keyframe_insert(data_path="lens", frame=frame)
        scene.camera = camera
        worst_screen = (float("inf"), None)
        for frame in range(316, ACT1_END + 1):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            ribbon_points = _evaluated_world_points(ribbon_meshes)
            ribbon_min_y = min(world_to_camera_view(scene, camera, point).y
                               for point in ribbon_points)
            step_face = _evaluated_world_points((bpy.data.objects["Step_FaceDecal"],))
            whale_face = _evaluated_world_points((bpy.data.objects["DS_FaceDecal"],))
            face_max_y = max(
                max(world_to_camera_view(scene, camera, point).y for point in step_face),
                max(world_to_camera_view(scene, camera, point).y for point in whale_face),
            )
            clearance = ribbon_min_y - face_max_y
            if clearance < worst_screen[0]:
                worst_screen = (clearance, frame)
        if worst_screen[0] < 0.001:
            raise AssertionError("RESET ribbon covers a face at f%d: %.6f NDC" %
                                 (worst_screen[1], worst_screen[0]))
    finally:
        scene.camera = previous_camera
        bpy.data.objects.remove(camera, do_unlink=True)
        bpy.data.objects.remove(aim, do_unlink=True)
        bpy.data.cameras.remove(camera_data)

    scene.frame_set(ACT1_END)
    bpy.context.view_layer.update()
    ribbon_points = _evaluated_world_points(ribbon_meshes)
    step_head_top = _evaluated_world_max_z((bpy.data.objects["Step_Body"],))
    whale_head_top = _evaluated_world_max_z((bpy.data.objects["DS_Body"],))
    whale_hat_top = _evaluated_world_max_z(tuple(bpy.data.objects[name] for name in (
        "DS_HatCone", "DS_HatFurRim", "DS_HatPom")))
    ribbon_min_z = min(float(point.z) for point in ribbon_points)
    if ribbon_min_z <= max(step_head_top, whale_head_top) + 0.005:
        raise AssertionError("f360 RESET ribbon is not above both heads")
    return {
        "frame_range": "f316..f360",
        "triangle_intersections": intersections,
        "f360_root_z": float(ribbon.location.z),
        "f360_root_dz_m": float(ribbon.location.z - BENCH_Z),
        "f360_bottom_z": ribbon_min_z,
        "f360_top_z": max(float(point.z) for point in ribbon_points),
        "f360_step_head_top_z": step_head_top,
        "f360_whale_head_top_z": whale_head_top,
        "f360_whale_hat_top_z": whale_hat_top,
        "worst_face_screen_clearance_ndc": worst_screen,
        "required_face_screen_clearance_ndc": 0.001,
    }


def _validate_sad_face_screen_clearance(scene, duo, stage) -> dict:
    """Project the real Shot 2 camera and prove the gold never covers the face."""
    from bpy_extras.object_utils import world_to_camera_view
    from build_film import CAMERA_SHOTS

    spec = next(item for item in CAMERA_SHOTS if item["name"] == "Cam_Shot2")
    previous_camera = scene.camera
    camera_data = bpy.data.cameras.new("Act1_SadFaceAuditCamera")
    camera_data.sensor_width = float(spec["sensor"])
    camera_data.sensor_fit = "HORIZONTAL"
    camera = bpy.data.objects.new("Act1_SadFaceAuditCamera", camera_data)
    scene.collection.objects.link(camera)
    aim = bpy.data.objects.new("Act1_SadFaceAuditAim", None)
    scene.collection.objects.link(aim)
    constraint = camera.constraints.new("TRACK_TO")
    constraint.target = aim
    constraint.track_axis = "TRACK_NEGATIVE_Z"
    constraint.up_axis = "UP_Y"
    try:
        for frame, location, target in spec["keys"]:
            camera.location = location
            camera.keyframe_insert(data_path="location", frame=frame)
            aim.location = target
            aim.keyframe_insert(data_path="location", frame=frame)
        for frame, lens in spec.get("lens_keys", ()):
            camera_data.lens = float(lens)
            camera_data.keyframe_insert(data_path="lens", frame=frame)
        scene.camera = camera
        face = bpy.data.objects["Step_FaceDecal"]
        gold = stage["objects"]["gold_check"]
        tear = bpy.data.objects["Step_Tear_L"]
        regions = {
            "mouth": (0.20, 0.32),
            "eyes": (0.53, 0.75),
            "brows": (0.74, 0.91),
        }
        worst = {name: (float("inf"), None) for name in regions}
        worst["tear"] = (float("inf"), None)
        for frame in range(177, 217):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            gold_points = _evaluated_world_points(tuple(_hierarchy(gold)))
            gold_max_y = max(world_to_camera_view(scene, camera, point).y
                             for point in gold_points)
            for name, (v_min, v_max) in regions.items():
                points = _evaluated_face_region_points(face, v_min, v_max)
                feature_min_y = min(world_to_camera_view(scene, camera, point).y
                                    for point in points)
                clearance = feature_min_y - gold_max_y
                if clearance < worst[name][0]:
                    worst[name] = (clearance, frame)
            tear_points = _evaluated_world_points((tear,))
            tear_min_y = min(world_to_camera_view(scene, camera, point).y
                             for point in tear_points)
            clearance = tear_min_y - gold_max_y
            if clearance < worst["tear"][0]:
                worst["tear"] = (clearance, frame)
        for name, (clearance, frame) in worst.items():
            if clearance < 0.0015:
                raise AssertionError("f%d gold overlaps %s in Shot 2: %.6f NDC" %
                                     (frame, name, clearance))
        return {
            "camera": "Cam_Shot2",
            "frame_range": "f177..f216",
            "worst_vertical_clearance_ndc": worst,
            "required_clearance_ndc": 0.0015,
            "mouth_brows_eyes_left_tear_clear": True,
        }
    finally:
        scene.camera = previous_camera
        bpy.data.objects.remove(camera, do_unlink=True)
        bpy.data.objects.remove(aim, do_unlink=True)
        bpy.data.cameras.remove(camera_data)


def _validate_whale_pop_and_clearance(scene, duo, stage) -> dict:
    """Validate the 1.65× pop, cavity escape, bench clearance and Step safety."""
    whale = duo["whale_rig"]
    box = stage["objects"]["gift_box"]
    step_solids = tuple(bpy.data.objects[name] for name in STEP_SOLIDS)
    whale_solids = tuple(duo["whale_meshes"])
    box_walls = tuple(bpy.data.objects[name] for name in (
        "GiftBox_Bottom", "GiftBox_FrontWall", "GiftBox_BackWall",
        "GiftBox_LeftWall", "GiftBox_RightWall",
    ))
    lid_meshes = tuple(obj for obj in _hierarchy(stage["objects"]["gift_lid"])
                       if obj.type == "MESH")

    pop_scales = {}
    for frame, expected in WHALE_POP_SCALE_KEYS:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        measured = tuple(float(v) for v in whale.scale)
        pop_scales[frame] = measured
        if max(abs(measured[i] - expected) for i in range(3)) > 1.0e-6:
            raise AssertionError("f%d whale pop scale %s != %.6f" %
                                 (frame, measured, expected))

    min_all_z = float("inf")
    min_path_z = float("inf")
    min_path_frame = None
    cavity_frames = 0
    for frame in range(231, ACT1_END + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        whale_points = _evaluated_world_points(whale_solids)
        min_z = min(float(point.z) for point in whale_points)
        min_all_z = min(min_all_z, min_z)
        if min_z < BENCH_Z - 0.004 - 1.0e-6:
            raise AssertionError("f%d whale bench penetration: %.6f" % (frame, min_z))
        if 243 <= frame <= 353:
            if min_z < min_path_z:
                min_path_z = min_z
                min_path_frame = frame
            if min_z < BENCH_Z + 0.015 - 1.0e-6:
                raise AssertionError("f%d whale swim below safety plane: %.6f" %
                                     (frame, min_z))
        if frame <= 242:
            cavity_frames += 1
            inverse_box = box.matrix_world.inverted()
            for point in whale_points:
                local = inverse_box @ point
                # Vertices still below the wall top must remain in the real
                # 0.200×0.200×0.125 cavity, never inside a wall or the floor.
                if local.z < 0.135 - 1.0e-6:
                    if (abs(local.x) > 0.1005 or abs(local.y) > 0.1005 or
                            local.z < 0.0095):
                        raise AssertionError("f%d whale escapes gift cavity at %s" %
                                             (frame, tuple(round(v, 6) for v in local)))
            if frame == 231:
                whale_max_z = max(float(point.z) for point in whale_points)
                if whale_max_z > BENCH_Z + 0.1355:
                    raise AssertionError("f231 whale hits closed lid: %.6f" % whale_max_z)
            whale_bvh = _evaluated_world_bvh(whale_solids)
            for obstacle in box_walls + lid_meshes:
                if whale_bvh.overlap(_evaluated_world_bvh((obstacle,))):
                    raise AssertionError("f%d whale intersects %s during the pop" %
                                         (frame, obstacle.name))

    min_clearance = float("inf")
    min_clearance_frame = None
    intersection_frames = []
    for frame in range(243, ACT1_END + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        step_points = _evaluated_world_points(step_solids)
        whale_points = _evaluated_world_points(whale_solids)
        step_min = Vector(tuple(min(p[i] for p in step_points) for i in range(3)))
        step_max = Vector(tuple(max(p[i] for p in step_points) for i in range(3)))
        whale_min = Vector(tuple(min(p[i] for p in whale_points) for i in range(3)))
        whale_max = Vector(tuple(max(p[i] for p in whale_points) for i in range(3)))
        axis_gaps = (
            max(step_min.x - whale_max.x, whale_min.x - step_max.x, 0.0),
            max(step_min.y - whale_max.y, whale_min.y - step_max.y, 0.0),
            max(step_min.z - whale_max.z, whale_min.z - step_max.z, 0.0),
        )
        if max(axis_gaps) > 0.0:
            clearance = max(axis_gaps)
        else:
            step_bvh = _evaluated_world_bvh(step_solids)
            whale_bvh = _evaluated_world_bvh(whale_solids)
            if step_bvh.overlap(whale_bvh):
                intersection_frames.append(frame)
                raise AssertionError("f%d whale/Step surfaces intersect" % frame)
            clearance = min(
                float(step_bvh.find_nearest(point)[3])
                for point in step_points[::max(1, len(step_points) // 1200)]
            )
        if clearance < min_clearance:
            min_clearance = clearance
            min_clearance_frame = frame
        if frame <= 353 and clearance < 0.004 - 1.0e-6:
            raise AssertionError("f%d whale/Step safety gap too small: %.6f" %
                                 (frame, clearance))

    scene.frame_set(ACT1_END)
    bpy.context.view_layer.update()
    if max(abs(float(v) - 1.0) for v in whale.scale) > 1.0e-6:
        raise AssertionError("f360 whale rig scale is not exactly 1.0")
    return {
        "pop_scale_keys": pop_scales,
        "cavity_frames_checked": cavity_frames,
        "gift_wall_and_lid_intersections": [],
        "whale_min_z_all": min_all_z,
        "whale_min_z_f243_f353": min_path_z,
        "whale_min_z_frame": min_path_frame,
        "required_swim_min_dz_m": 0.015,
        "step_whale_min_clearance_m": min_clearance,
        "step_whale_min_clearance_frame": min_clearance_frame,
        "intersection_frames": intersection_frames,
        "f360_whale_scale": tuple(float(v) for v in whale.scale),
    }


def _bone_scale_keys(rig, bone_name: str) -> set[int]:
    path = 'pose.bones["%s"].scale' % bone_name
    frames = set()
    for fc in _fcurves_for(rig, path):
        frames.update(int(round(kp.co.x)) for kp in fc.keyframe_points)
    return frames


def _validate_jelly_motion(scene, duo) -> dict:
    step = duo["step_rig"]
    whale = duo["whale_rig"]
    step_keys = _bone_scale_keys(step, "Body")
    whale_keys = _bone_scale_keys(whale, "Body")
    if not set(range(1, 361)).issubset(step_keys):
        raise AssertionError("Step Body is not baked on every frame")
    if not set(range(231, 361)).issubset(whale_keys):
        raise AssertionError("Whale Body is not baked on every active frame")

    required_step = {
        80: 0.88, 87: 0.88, 91: 0.90, 94: 1.06, 95: 0.98,
        142: 0.88, 146: 1.04, 153: 0.86, 157: 1.12, 158: 1.12,
        170: 0.87, 172: 1.05, 174: 0.98, 176: 1.0,
        321: 0.89, 325: 1.10, 329: 0.95, 333: 1.02,
    }
    for frame, expected in required_step.items():
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        sy = float(step.pose.bones["Body"].scale.y)
        if abs(sy - expected) > 1.0e-6:
            raise AssertionError("f%d Step sy %.6f != %.6f" % (frame, sy, expected))

    required_whale = {248: None, 312: 1.0, 325: None}
    for frame, expected in required_whale.items():
        if expected is None:
            continue
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        sy = float(whale.pose.bones["Body"].scale.y)
        if abs(sy - expected) > 1.0e-6:
            raise AssertionError("f%d Whale sy %.6f != %.6f" % (frame, sy, expected))

    volume_error = 0.0
    step_min = float("inf")
    step_max = float("-inf")
    whale_min = float("inf")
    whale_max = float("-inf")
    max_step_delta = 0.0
    previous = None
    for frame in range(1, 361):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        scale = step.pose.bones["Body"].scale
        sy = float(scale.y)
        step_min = min(step_min, sy)
        step_max = max(step_max, sy)
        volume_error = max(volume_error, abs(scale.x * scale.y * scale.z - 1.0))
        if previous is not None:
            max_step_delta = max(max_step_delta, abs(sy - previous))
        previous = sy
    for frame in range(231, 361):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        scale = whale.pose.bones["Body"].scale
        sy = float(scale.y)
        whale_min = min(whale_min, sy)
        whale_max = max(whale_max, sy)
        volume_error = max(volume_error, abs(scale.x * scale.y * scale.z - 1.0))
    if step_min < SY_MIN - 1.0e-6 or step_max > SY_MAX + 1.0e-6:
        raise AssertionError("Step scale escaped [0.86,1.12]: %.6f..%.6f" %
                             (step_min, step_max))
    if whale_min < SY_MIN - 1.0e-6 or whale_max > SY_MAX + 1.0e-6:
        raise AssertionError("Whale scale escaped [0.86,1.12]: %.6f..%.6f" %
                             (whale_min, whale_max))
    if volume_error > 1.0e-6:
        raise AssertionError("volume-conserving scale drift: %.9g" % volume_error)
    if max_step_delta > 0.10:
        raise AssertionError("Step body scale snaps mechanically: %.6f" % max_step_delta)

    return {
        "step_body_keys": len(step_keys),
        "whale_body_keys": len(whale_keys),
        "step_sy_range": [step_min, step_max],
        "whale_sy_range": [whale_min, whale_max],
        "volume_max_error": volume_error,
        "max_step_frame_delta": max_step_delta,
        "required_scale_beats": "PASS",
    }


def _validate_grounding(scene, duo) -> dict:
    solids = tuple(bpy.data.objects[name] for name in STEP_SOLIDS)
    worst = float("inf")
    worst_frame = None
    for frame in range(1, 361):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        min_z = _evaluated_world_min_z(solids)
        if min_z < worst:
            worst = min_z
            worst_frame = frame
    if worst < BENCH_Z - 0.006:
        raise AssertionError("ground penetration at f%s: min_z=%.6f" % (worst_frame, worst))
    return {"ground_frames_checked": 360, "worst_min_z": worst,
            "worst_frame": worst_frame, "limit": BENCH_Z - 0.006}


def _clear_scene(scene) -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in list(bpy.data.collections):
        if col.name != scene.collection.name:
            bpy.data.collections.remove(col)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for group in list(bpy.data.node_groups):
        bpy.data.node_groups.remove(group)


def _self_test() -> dict:
    scene = bpy.context.scene
    scene.name = "V24_Act1_CPU_SelfTest"
    _clear_scene(scene)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    try:
        bpy.context.preferences.addons["cycles"].preferences.compute_device_type = "NONE"
    except Exception:
        pass

    duo = build_step_duo(scene)
    stage = build_step_stage(scene)
    snapshot = animate_act1(scene, duo, stage)

    key_report = _validate_keyframes()
    beat_report = _validate_story_beats(scene, duo, stage)
    gold_report = _validate_gold_hold_contact(scene, duo, stage)
    low_hold_report = _validate_low_gold_hold(scene, duo, stage)
    gold_body_report = _validate_gold_body_clearance(scene, duo, stage)
    face_report = _validate_sad_face_screen_clearance(scene, duo, stage)
    lid_lamp_report = _validate_lid_lamp_clearance(scene, duo, stage)
    ribbon_report = _validate_ribbon_clearance(scene, duo, stage)
    whale_report = _validate_whale_pop_and_clearance(scene, duo, stage)
    jelly_report = _validate_jelly_motion(scene, duo)
    ground_report = _validate_grounding(scene, duo)
    print("ACT1_GOLD_PALM_CONTACT " + json.dumps(gold_report, ensure_ascii=False, sort_keys=True))
    print("ACT1_GOLD_BODY_CLEARANCE " + json.dumps(gold_body_report, ensure_ascii=False, sort_keys=True))
    print("ACT1_LID_LAMP_CLEARANCE " + json.dumps(lid_lamp_report, ensure_ascii=False, sort_keys=True))
    print("ACT1_RESET_RIBBON_CLEARANCE " + json.dumps(ribbon_report, ensure_ascii=False, sort_keys=True))

    scene.frame_set(360)
    bpy.context.view_layer.update()
    measured = _read_handoff(duo, stage)
    handoff_error = _compare_handoff(measured, _handoff_contract(stage), tol=1.0e-4)
    if _compare_handoff(snapshot, measured, tol=1.0e-6) > 1.0e-6:
        raise AssertionError("returned snapshot is stale")

    full_360 = _full_handoff_signature(duo, stage)
    window_error = 0.0
    for frame in range(HANDOFF_START, ACT1_END):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        window_error = max(window_error, _compare_handoff(
            _full_handoff_signature(duo, stage), full_360, tol=1.0e-4))
    scene.frame_set(360)
    bpy.context.view_layer.update()

    report = {
        "status": "PASS",
        "render": "none",
        "render_device": scene.cycles.device,
        "compute_device_type": bpy.context.preferences.addons["cycles"].preferences.compute_device_type,
        "keyframes": key_report,
        "beats": beat_report,
        "gold_palm_contact": gold_report,
        "low_belly_gold_hold": low_hold_report,
        "gold_body_clearance": gold_body_report,
        "sad_face_screen_clearance": face_report,
        "lid_lamp_clearance": lid_lamp_report,
        "reset_ribbon_clearance": ribbon_report,
        "whale_pop_and_clearance": whale_report,
        "jelly_motion": jelly_report,
        "grounding": ground_report,
        "handoff_max_error": handoff_error,
        "handoff_window_max_error": window_error,
        "handoff": measured,
    }
    print("ACT1_SELFTEST_OK " + json.dumps(report, ensure_ascii=False, sort_keys=True))
    return report


if __name__ == "__main__":
    _self_test()
