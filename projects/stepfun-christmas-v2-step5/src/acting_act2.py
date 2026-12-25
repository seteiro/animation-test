# ============================================================================
#  acting_act2.py — 《抢救金勾大作战 · Christmas is Saved!》v2 Act 2
#  Shot 4–7 / f361..f720 / 纯 FK + Shader Value / 零渲染 CPU 自测
#
#  V23-ACT2-03：团子轻跃坐上 1.65× 宽厚 DeepSeek 大肥鱼，双主角贴着柔软背垫
#  一起滑翔、盘旋、嵌标，再落桌喜极而泣并温柔贴贴。所有新关键帧严格位于
#  [361, 720]；本文件是唯一允许修改的交付物。
# ============================================================================
from __future__ import annotations

import json
import math
import os
import sys
from typing import Iterable, Sequence

sys.dont_write_bytecode = True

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

ACT2_START = int(SPEC.ACT2_START)
ACT2_END = int(SPEC.FRAME_END)
BENCH_Z = float(SPEC.BENCH_Z)
TAU = 2.0 * math.pi

STEP_SOLIDS = (
    "Step_Body", "Step_Arm_L", "Step_Arm_R", "Step_Hand_L", "Step_Hand_R",
    "Step_Foot_L", "Step_Foot_R",
)
WHALE_SOLIDS = (
    "DS_Body", "DS_Fin_L", "DS_Fin_R", "DS_TailStem", "DS_TailFluke",
    "DS_HatCone", "DS_HatFurRim", "DS_HatPom",
)
WHALE_HAT_SOLIDS = ("DS_HatCone", "DS_HatFurRim", "DS_HatPom")
STEP_BOTTOM_SOLIDS = ("Step_Body", "Step_Foot_L", "Step_Foot_R")

# 金勾契约：f528 必须命中 film_spec 的 socket_click_pos（不是视觉槽根节点）。
GOLD_CLICK = tuple(float(v) for v in SPEC.PROPS["gold_check"]["socket_click_pos"])
GOLD_HUG = tuple(float(v) for v in SPEC.PROPS["gold_check"]["finale_hug_pos"])
GOLD_APPROACH = (GOLD_CLICK[0] - 0.022, GOLD_CLICK[1] - 0.010, GOLD_CLICK[2] + 0.027)

STEP_FINALE = (-0.160, 0.420, BENCH_Z)
WHALE_NUZZLE = (0.0665, 0.420, 0.845)  # 新宽鱼实测：f612 脸颊净距约 9mm。
RIDE_LOCAL_OFFSET = (0.0, 0.064)     # 团子原点在鲸鱼 rig 局部 +Y 的宽背坐垫上。
RIDE_GAP = 0.002                     # 脚底/身体最低点高于实测 saddle 顶面 2mm。
RIDE_START = 404
RIDE_END = 556
_RETURN_SEAT: tuple[float, float, float] | None = None
_RESET_RIBBON_F360: dict | None = None
_LID_F360: dict | None = None
_GOLD_HANDOFF_GAP: float | None = None
_STEP_ROT_F360: dict | None = None
_GOLD_REL_QUAT = None

# f381..f404：微蹲后轻跃，f392 为抛物线最高点，f404 精确落入宽背坐垫。
STEP_JUMP_KEYS = [
    (361, SPEC.HANDOFF_F360["step_pos"]),
    (380, SPEC.HANDOFF_F360["step_pos"]),
    (388, SPEC.HANDOFF_F360["step_pos"]),
    (392, (0.020, 0.390, 1.100)),
    (398, (-0.020, 0.370, 1.100)),
    (404, (-0.106, 0.384, 1.020)),
]

# 大肥鱼先低伏邀请，再载着团子优雅爬升；f520..f527 只逼近最后几厘米。
WHALE_KEYS = [
    (361, SPEC.HANDOFF_F360["whale_pos"]),
    (372, (-0.220, 0.240, 0.900)),
    (380, (-0.220, 0.240, 0.835)),
    (388, (-0.210, 0.250, 0.850)),
    (404, (-0.100, 0.320, 0.875)),
    (412, (-0.080, 0.330, 0.890)),
    (428, (-0.020, 0.360, 0.980)),
    (444, (0.080, 0.380, 1.080)),
    (460, (0.180, 0.400, 1.160)),
    (468, (0.240, 0.420, 1.200)),
    (484, (0.280, 0.450, 1.220)),
    (500, (0.330, 0.480, 1.230)),
    (519, (0.360, 0.500, 1.230)),
    (527, (0.380, 0.505, 1.230)),
    (528, (0.380, 0.505, 1.245)),
    (532, (0.370, 0.500, 1.225)),
    (536, (0.360, 0.495, 1.230)),
    (548, (0.300, 0.470, 1.180)),
    (556, (0.250, 0.450, 1.120)),
    (557, (0.240, 0.440, 1.100)),
    (568, (0.220, 0.430, 1.000)),
    (576, (0.200, 0.420, 0.920)),
    (584, (0.160, 0.420, 0.850)),
    (600, (0.080, 0.420, 0.845)),
    (612, WHALE_NUZZLE),
    (636, WHALE_NUZZLE),
    (720, WHALE_NUZZLE),
]

# 由 f361 / f584 实测手掌中点推得的 Body 局部抱勾偏移；运行时再测一次。
HANDOFF_HUG_OFFSET = (-0.001, -0.050, 0.0365)
CARRY_OFFSET = (0.0, 0.015, 0.0)


# ---------------------------------------------------------------------------
# 数学 / 关键帧工具
# ---------------------------------------------------------------------------

def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(value)))


def _smooth(frame: float, start: float, end: float) -> float:
    if end <= start:
        return 1.0 if frame >= end else 0.0
    t = _clamp((frame - start) / (end - start))
    return t * t * (3.0 - 2.0 * t)


def _lerp(a: float, b: float, t: float) -> float:
    return float(a) + (float(b) - float(a)) * float(t)


def _mix3(a: Sequence[float], b: Sequence[float], t: float) -> tuple[float, float, float]:
    return (_lerp(a[0], b[0], t), _lerp(a[1], b[1], t), _lerp(a[2], b[2], t))


def _angle_lerp(a: float, b: float, t: float) -> float:
    delta = (float(b) - float(a) + math.pi) % TAU - math.pi
    return float(a) + delta * float(t)


def _catmull_path(frame: float, keys: Sequence[tuple[float, Sequence[float]]]) -> tuple[float, float, float]:
    """C1 连续三次 Hermite 路径；所有故事板检查点精确落在键值上。"""
    if frame <= keys[0][0]:
        return tuple(float(v) for v in keys[0][1])  # type: ignore[return-value]
    if frame >= keys[-1][0]:
        return tuple(float(v) for v in keys[-1][1])  # type: ignore[return-value]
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
    t = (float(frame) - float(f0)) / dt
    m0 = tuple((p1[k] - pm[k]) / max(1.0, float(f1 - keys[max(0, seg - 1)][0])) for k in range(3))
    m1 = tuple((pp[k] - p0[k]) / max(1.0, float(keys[min(len(keys) - 1, seg + 2)][0] - f0)) for k in range(3))
    h00 = 2.0 * t ** 3 - 3.0 * t ** 2 + 1.0
    h10 = t ** 3 - 2.0 * t ** 2 + t
    h01 = -2.0 * t ** 3 + 3.0 * t ** 2
    h11 = t ** 3 - t ** 2
    return tuple(h00 * p0[k] + h10 * dt * m0[k] + h01 * p1[k] + h11 * dt * m1[k] for k in range(3))


def _q_scale(sy: float) -> tuple[float, float, float]:
    """体积守恒果冻缩放：局部 +Y 为世界 +Z。"""
    sy = max(0.01, float(sy))
    side = 1.0 / math.sqrt(sy)
    return (side, sy, side)


def _piecewise(frame: float, keys: Sequence[tuple[float, float]]) -> float:
    if frame <= keys[0][0]:
        return float(keys[0][1])
    for (f0, v0), (f1, v1) in zip(keys[:-1], keys[1:]):
        if frame <= f1:
            return _lerp(v0, v1, _smooth(frame, f0, f1))
    return float(keys[-1][1])


def _key_transform(obj, frame: int, location, rotation=(0.0, 0.0, 0.0), scale=None) -> None:
    obj.location = tuple(float(v) for v in location)
    obj.rotation_euler = tuple(float(v) for v in rotation)
    obj.keyframe_insert(data_path="location", frame=frame)
    obj.keyframe_insert(data_path="rotation_euler", frame=frame)
    if scale is not None:
        _key_object_scale(obj, frame, scale)


def _key_bone(rig, bone_name: str, frame: int, rotation=(0.0, 0.0, 0.0), scale=None) -> None:
    pb = rig.pose.bones[bone_name]
    pb.rotation_mode = "XYZ"
    pb.rotation_euler = tuple(float(v) for v in rotation)
    pb.keyframe_insert(data_path="rotation_euler", frame=frame)
    if scale is not None:
        _key_bone_scale(rig, bone_name, frame, scale)


def _key_bone_scale(rig, bone_name: str, frame: int, scale) -> None:
    pb = rig.pose.bones[bone_name]
    if isinstance(scale, (int, float)):
        scale = (float(scale), float(scale), float(scale))
    pb.scale = tuple(float(v) for v in scale)
    pb.keyframe_insert(data_path="scale", frame=frame)


def _key_object_scale(obj, frame: int, scale) -> None:
    if isinstance(scale, (int, float)):
        scale = (float(scale), float(scale), float(scale))
    obj.scale = tuple(float(v) for v in scale)
    obj.keyframe_insert(data_path="scale", frame=frame)


def _iter_hierarchy(root):
    yield root
    for child in root.children:
        yield from _iter_hierarchy(child)


def _set_tree_power_raw(stage_assets, frame: int, power: float) -> None:
    """舞台 API 钳制到 1.0；f528 冻结要求 1.30，直接写同一 Value。"""
    set_tree_lighting(stage_assets, frame, power)
    socket = stage_assets["nodes"]["tree_power"].outputs[0]
    socket.default_value = float(power)
    socket.keyframe_insert(data_path="default_value", frame=frame)


def _node_value(assets, key: str) -> float:
    return float(assets["nodes"][key].outputs[0].default_value)


def _set_new_key_interpolation() -> None:
    """只调整 Act 2 新点：可见性/表情恒定，其余 Bezier 自动夹持防过冲。"""
    for action in bpy.data.actions:
        for fc in action.fcurves:
            constant = (
                fc.data_path in {"hide_render", "hide_viewport"}
                or any(name in fc.data_path for name in (
                    "Step_Expression", "Step_Blink", "DS_Expression", "DS_Blink",
                ))
            )
            for kp in fc.keyframe_points:
                if ACT2_START <= kp.co.x <= ACT2_END:
                    kp.interpolation = "CONSTANT" if constant else "BEZIER"
                    if not constant:
                        kp.handle_left_type = "AUTO_CLAMPED"
                        kp.handle_right_type = "AUTO_CLAMPED"


def _rotate_offset(local: Sequence[float], yaw: float) -> tuple[float, float, float]:
    c, s = math.cos(yaw), math.sin(yaw)
    return (c * local[0] - s * local[1], s * local[0] + c * local[1], local[2])


def _world_delta_to_local(delta: Sequence[float], yaw: float) -> tuple[float, float, float]:
    c, s = math.cos(yaw), math.sin(yaw)
    return (c * delta[0] + s * delta[1], -s * delta[0] + c * delta[1], delta[2])


def _step_body_frame(step_rig):
    """Step Body 在 world 中的完整线性框架（含前倾、侧倾与果冻缩放）。"""
    return (step_rig.matrix_world @ step_rig.pose.bones["Body"].matrix).to_3x3()


def _world_delta_to_body_local(delta: Sequence[float], step_rig) -> Vector:
    return _step_body_frame(step_rig).inverted() @ Vector(delta)


def _body_local_to_world(offset: Sequence[float], step_rig) -> Vector:
    return _step_body_frame(step_rig) @ Vector(offset)


def _seat_xy(whale_rig) -> tuple[float, float]:
    offset = _rotate_offset((RIDE_LOCAL_OFFSET[0], RIDE_LOCAL_OFFSET[1], 0.0), float(whale_rig.rotation_euler.z))
    return (float(whale_rig.location.x + offset[0]), float(whale_rig.location.y + offset[1]))


def _saddle_world_point(whale_rig) -> Vector:
    """从真实评估网格取坐垫接触点，随鲸鱼俯仰/压弯一起移动。"""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    obj = bpy.data.objects["DS_Body"].evaluated_get(depsgraph)
    mesh = obj.to_mesh()
    if mesh is None or not mesh.vertices:
        obj.to_mesh_clear()
        raise RuntimeError("DS_Body has no evaluated saddle mesh")
    world = obj.matrix_world
    verts = [world @ v.co for v in mesh.vertices]
    faces = [tuple(poly.vertices) for poly in mesh.polygons]
    tree = BVHTree.FromPolygons(verts, faces)

    # 把 rest space 的坐垫点先映射到当前 Body 姿态，再找最近表面；
    # 这样压弯时接触点会真实横移，而不是继续压在原来的世界 X/Y 上。
    body = whale_rig.pose.bones["Body"]
    rest_point = Vector((0.0, RIDE_LOCAL_OFFSET[1], 0.190))
    body_local = body.bone.matrix_local.inverted() @ rest_point
    target = whale_rig.matrix_world @ (body.matrix @ body_local)
    hit, _normal, _index, _distance = tree.find_nearest(target)
    if hit is not None:
        obj.to_mesh_clear()
        return hit

    # 极端姿态下退化为沿鲸鱼局部上方射线，仍只使用 depsgraph 网格。
    inverse = whale_rig.matrix_world.inverted()
    up = (whale_rig.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    samples = []
    for x in (-0.045, 0.0, 0.045):
        for y in (0.040, RIDE_LOCAL_OFFSET[1], 0.088):
            origin = whale_rig.matrix_world @ Vector((x, y, 1.0))
            point, _normal, _index, _distance = tree.ray_cast(origin, -up, 2.0)
            if point is not None:
                local = inverse @ point
                score = local.x * local.x + 4.0 * (local.y - RIDE_LOCAL_OFFSET[1]) ** 2
                samples.append((score, point))
    obj.to_mesh_clear()
    if samples:
        return min(samples, key=lambda item: item[0])[1]

    local = [inverse @ p for p in verts]
    tops = [p for p, q in zip(verts, local) if abs(q.x) <= 0.065 and 0.020 <= q.y <= 0.100 and q.z > 0.12]
    if not tops:
        raise RuntimeError("Could not measure whale saddle top")
    return max(tops, key=lambda p: p.z)


def _saddle_world_z(whale_rig) -> float:
    """兼容原自测接口：返回真实评估坐垫接触点的世界高度。"""
    return float(_saddle_world_point(whale_rig).z)


# ---------------------------------------------------------------------------
# f360 完整采样 / f361 冻结交接
# ---------------------------------------------------------------------------

def _transform_state(obj) -> dict:
    return {
        "location": tuple(float(v) for v in obj.location),
        "rotation": tuple(float(v) for v in obj.rotation_euler),
        "scale": tuple(float(v) for v in obj.scale),
        "hide_render": bool(obj.hide_render),
        "hide_viewport": bool(obj.hide_viewport),
    }


def _bone_state(rig) -> dict:
    return {
        pb.name: {
            "rotation": tuple(float(v) for v in pb.rotation_euler),
            "scale": tuple(float(v) for v in pb.scale),
            "location": tuple(float(v) for v in pb.location),
        }
        for pb in rig.pose.bones
    }


def _snapshot(scene, duo_assets, stage_assets) -> dict:
    objs = stage_assets["objects"]
    return {
        "step": _transform_state(duo_assets["step_rig"]),
        "whale": _transform_state(duo_assets["whale_rig"]),
        "step_bones": _bone_state(duo_assets["step_rig"]),
        "whale_bones": _bone_state(duo_assets["whale_rig"]),
        "gold": _transform_state(objs["gold_check"]),
        "lid": _transform_state(objs["gift_lid"]),
        "ribbon": _transform_state(objs["reset_ribbon"]),
        "crown": _transform_state(objs["tree_crown"]),
        "cube": _transform_state(objs["step5_cube"]),
        "title": _transform_state(objs["title_group"]),
        "tear": _transform_state(bpy.data.objects["Step_Tear_L"]),
        "sparkle_l": _transform_state(bpy.data.objects["Step_Sparkle_L"]),
        "sparkle_r": _transform_state(bpy.data.objects["Step_Sparkle_R"]),
        "nodes": {
            **{key: _node_value(duo_assets, key) for key in duo_assets["nodes"]},
            **{key: _node_value(stage_assets, key) for key in stage_assets["nodes"]},
        },
    }


def _write_handoff(scene, duo_assets, stage_assets, f360: dict) -> None:
    global _RESET_RIBBON_F360, _LID_F360, _STEP_ROT_F360
    """把 f360 采样原样写到 f361，再用冻结契约覆盖具名字段。"""
    scene.frame_set(ACT2_START)
    step_rig = duo_assets["step_rig"]
    whale_rig = duo_assets["whale_rig"]
    objs = stage_assets["objects"]
    _RESET_RIBBON_F360 = dict(f360["ribbon"])
    _LID_F360 = dict(f360["lid"])
    _STEP_ROT_F360 = {name: tuple(state["rotation"]) for name, state in f360["step_bones"].items()}

    for rig, state in ((step_rig, f360["step"]), (whale_rig, f360["whale"])):
        rig.location = state["location"]
        rig.rotation_euler = state["rotation"]
        rig.scale = state["scale"]
        rig.keyframe_insert(data_path="location", frame=ACT2_START)
        rig.keyframe_insert(data_path="rotation_euler", frame=ACT2_START)
        rig.keyframe_insert(data_path="scale", frame=ACT2_START)

    for rig, bone_key in ((step_rig, "step_bones"), (whale_rig, "whale_bones")):
        for name, state in f360[bone_key].items():
            pb = rig.pose.bones[name]
            pb.location = state["location"]
            pb.rotation_euler = state["rotation"]
            pb.scale = state["scale"]
            pb.keyframe_insert(data_path="location", frame=ACT2_START)
            pb.keyframe_insert(data_path="rotation_euler", frame=ACT2_START)
            pb.keyframe_insert(data_path="scale", frame=ACT2_START)

    _key_bone(step_rig, "Head", ACT2_START, SPEC.HANDOFF_F360["step_head_rot"])
    _key_bone(step_rig, "Arm_L", ACT2_START, SPEC.HANDOFF_F360["step_arm_l_rot"])
    _key_bone(step_rig, "Hand_L", ACT2_START, SPEC.HANDOFF_F360["step_hand_l_rot"])
    _key_bone(step_rig, "Arm_R", ACT2_START, SPEC.HANDOFF_F360["step_arm_r_rot"])
    _key_bone(step_rig, "Hand_R", ACT2_START, SPEC.HANDOFF_F360["step_hand_r_rot"])

    step_rig.location = SPEC.HANDOFF_F360["step_pos"]
    step_rig.rotation_euler = (0.0, 0.0, SPEC.HANDOFF_F360["step_yaw"])
    step_rig.keyframe_insert(data_path="location", frame=ACT2_START)
    step_rig.keyframe_insert(data_path="rotation_euler", frame=ACT2_START)
    whale_rig.location = SPEC.HANDOFF_F360["whale_pos"]
    whale_rig.rotation_euler = (0.0, 0.0, SPEC.HANDOFF_F360["whale_yaw"])
    whale_rig.keyframe_insert(data_path="location", frame=ACT2_START)
    whale_rig.keyframe_insert(data_path="rotation_euler", frame=ACT2_START)

    set_step_expression(
        duo_assets, ACT2_START, SPEC.HANDOFF_F360["step_expr"],
        blink=f360["nodes"].get("step_blink", 0.0),
        blush=SPEC.HANDOFF_F360["step_blush"],
    )
    set_whale_expression(
        duo_assets, ACT2_START, SPEC.HANDOFF_F360["whale_expr"],
        blink=f360["nodes"].get("whale_blink", 0.0),
        aura=SPEC.HANDOFF_F360["whale_aura"],
    )
    _key_object_scale(bpy.data.objects["Step_Tear_L"], ACT2_START, SPEC.HANDOFF_F360["step_tear_scale"])
    for suffix in ("L", "R"):
        _key_object_scale(
            bpy.data.objects[f"Step_Sparkle_{suffix}"], ACT2_START,
            SPEC.HANDOFF_F360["step_sparkle_scale"],
        )

    gold_state = f360["gold"]
    _key_transform(objs["gold_check"], ACT2_START, gold_state["location"], gold_state["rotation"], gold_state["scale"])
    objs["gold_check"].hide_render = bool(gold_state["hide_render"])
    objs["gold_check"].hide_viewport = bool(gold_state["hide_viewport"])
    objs["gold_check"].keyframe_insert(data_path="hide_render", frame=ACT2_START)
    objs["gold_check"].keyframe_insert(data_path="hide_viewport", frame=ACT2_START)
    ribbon_state = f360["ribbon"]
    _key_transform(objs["reset_ribbon"], ACT2_START, ribbon_state["location"], ribbon_state["rotation"], ribbon_state["scale"])
    lid_state = f360["lid"]
    _key_transform(objs["gift_lid"], ACT2_START, lid_state["location"], lid_state["rotation"], lid_state["scale"])
    _key_object_scale(objs["gold_check"], ACT2_START, gold_state["scale"])
    _key_object_scale(objs["gift_lid"], ACT2_START, lid_state["scale"])
    set_token_meter(stage_assets, ACT2_START, SPEC.HANDOFF_F360["meter_fill"], SPEC.HANDOFF_F360["meter_hue"])
    set_reset_button(stage_assets, ACT2_START, SPEC.HANDOFF_F360["button_press"])
    set_box_glow(stage_assets, ACT2_START, SPEC.HANDOFF_F360["box_inner_glow"])
    set_gold_check_glow(stage_assets, ACT2_START, SPEC.HANDOFF_F360["gold_glow"])
    set_reset_ribbon(stage_assets, ACT2_START, SPEC.HANDOFF_F360["reset_ribbon_alpha"])
    set_tree_crown(stage_assets, ACT2_START, SPEC.HANDOFF_F360["tree_crown_alpha"])
    set_step5_cube(stage_assets, ACT2_START, SPEC.HANDOFF_F360["step5_cube_alpha"], 0.0, 0.0)
    set_title_reveal(stage_assets, ACT2_START, SPEC.HANDOFF_F360["title_alpha"])
    _set_tree_power_raw(stage_assets, ACT2_START, SPEC.HANDOFF_F360["tree_power"])


# ---------------------------------------------------------------------------
# 路径 / 节奏 / 表情
# ---------------------------------------------------------------------------

def _step_position(frame: int) -> tuple[float, float, float]:
    global _RETURN_SEAT
    if frame <= 380:
        return tuple(float(v) for v in SPEC.HANDOFF_F360["step_pos"])
    if frame < RIDE_START:
        p = _catmull_path(frame, STEP_JUMP_KEYS)
        return (p[0], p[1], max(BENCH_Z, p[2]))
    if frame <= 557:
        whale = _whale_position(frame)
        offset = _rotate_offset((RIDE_LOCAL_OFFSET[0], RIDE_LOCAL_OFFSET[1], 0.0), _whale_yaw(frame))
        return (whale[0] + offset[0], whale[1] + offset[1], 0.0)
    if _RETURN_SEAT is None:
        whale = _whale_position(557)
        offset = _rotate_offset((RIDE_LOCAL_OFFSET[0], RIDE_LOCAL_OFFSET[1], 0.0), _whale_yaw(557))
        _RETURN_SEAT = (whale[0] + offset[0], whale[1] + offset[1], whale[2] + 0.175)
    if frame >= 584:
        return STEP_FINALE
    t = _smooth(frame, 557, 584)
    p0 = Vector(_RETURN_SEAT)
    p1 = Vector((0.020, 0.400, 1.520))
    p2 = Vector(STEP_FINALE)
    u = 1.0 - t
    pos = u * u * p0 + 2.0 * u * t * p1 + t * t * p2
    return tuple(float(v) for v in pos)


def _whale_position(frame: int) -> tuple[float, float, float]:
    pos = _catmull_path(frame, WHALE_KEYS)
    if 505 <= frame <= 560:
        # 新 HeroTree 树冠更丰盛：悬停段整体向左外侧让位，给身体和帽尖留出安全廊道。
        hover_shift = _smooth(frame, 505, 515) * (1.0 - _smooth(frame, 550, 560))
        pos = (pos[0] - 0.08 * hover_shift, pos[1] - 0.10 * hover_shift, pos[2])
    if RIDE_START <= frame <= 412:
        # 落座时宽背真实下沉 1.5cm，再柔和回弹；团子会逐帧跟随实测坐垫。
        pos = (pos[0], pos[1], pos[2] + _piecewise(frame, [
            (404, -0.015), (407, -0.004), (410, -0.006), (412, 0.0),
        ]))
    if frame >= 637:
        env = _smooth(frame, 637, 645)
        phase = TAU * (frame - 637) / 44.0
        pos = (
            pos[0] + 0.002 * env * math.sin(phase),
            pos[1] + 0.0015 * env * math.sin(phase + 0.35),
            pos[2] + 0.004 * env * math.sin(phase + 0.15),
        )
    return pos


def _step_yaw(frame: int) -> float:
    if RIDE_START <= frame <= 557:
        relative = _piecewise(frame, [
            (404, 0.0), (436, 0.035), (468, -0.020), (519, 0.0),
            (528, 0.045), (536, 0.020), (556, 0.0),
        ])
        return _whale_yaw(frame) + relative
    if frame < RIDE_START:
        return _piecewise(frame, [
            (361, -0.180), (380, -0.180), (388, -0.120),
            (392, -0.060), (398, 0.020), (404, 0.100),
        ])
    if frame <= 584:
        return _lerp(_whale_yaw(557), 0.050, _smooth(frame, 557, 584))
    return 0.050


def _whale_yaw(frame: int) -> float:
    return _piecewise(frame, [
        (361, 0.450), (372, 0.550), (380, 0.250), (404, 0.100),
        (413, 0.120), (436, 0.450), (456, 0.900), (468, 1.200),
        (492, 1.300), (519, 1.300), (527, 1.300), (528, 1.250),
        (536, 1.100), (548, 0.800), (556, 0.550), (557, 0.500),
        (568, 0.250), (584, 0.050), (600, 0.0), (612, 0.0), (720, 0.0),
    ])


def _celebration_sy(frame: int) -> float:
    return _piecewise(frame, [
        (527, 1.0), (528, 0.90), (532, 1.10), (536, 0.96), (540, 1.00),
    ])


def _landing_sy(frame: int) -> float:
    return _piecewise(frame, [
        (583, 1.0), (584, 0.88), (590, 1.06), (594, 0.98), (598, 1.00),
    ])


def _step_body_sy(frame: int) -> float:
    if frame <= 380:
        return 1.0 + 0.015 * math.sin(TAU * (frame - 361) / 40.0) * _smooth(frame, 362, 376)
    if frame <= 403:
        return _piecewise(frame, [
            (381, 1.0), (388, 0.88), (392, 1.0), (398, 0.96), (403, 0.93),
        ])
    if frame <= 412:
        return _piecewise(frame, [
            (404, 0.89), (405, 0.95), (406, 1.01), (407, 1.06),
            (408, 1.03), (409, 0.995), (410, 0.98), (411, 0.99), (412, 1.00),
        ])
    if frame <= 519:
        return 1.0 + 0.018 * math.sin(TAU * (frame - 413) / 44.0)
    if frame <= 527:
        return _piecewise(frame, [(520, 1.0), (524, 1.0), (527, 0.95)])
    if frame <= 540:
        return _celebration_sy(frame)
    if frame <= 556:
        return 1.0 + 0.018 * math.sin(TAU * (frame - 541) / 44.0)
    if frame <= 583:
        return _piecewise(frame, [
            (557, 1.0), (576, 1.0), (580, 0.98), (582, 0.95), (583, 0.92),
        ])
    if frame <= 598:
        return _landing_sy(frame)
    if frame <= 636:
        return 1.0 + 0.018 * math.sin(TAU * (frame - 599) / 40.0)
    return 1.0 + 0.025 * math.sin(TAU * (frame - 637) / 44.0)


def _whale_body_sy(frame: int) -> float:
    if frame <= 380:
        return 1.0 + 0.014 * math.sin(TAU * (frame - 361) / 40.0) * _smooth(frame, 362, 376)
    if frame <= 403:
        return _piecewise(frame, [(381, 1.0), (388, 0.97), (403, 0.95)])
    if frame <= 412:
        return _piecewise(frame, [
            (404, 1.00), (405, 0.96), (406, 0.92), (407, 0.99),
            (408, 1.03), (409, 1.015), (410, 1.00), (411, 1.00), (412, 1.00),
        ])
    if frame <= 519:
        return 1.0 + 0.020 * math.sin(TAU * (frame - 413) / 44.0)
    if frame <= 527:
        return _piecewise(frame, [(520, 1.0), (524, 1.0), (527, 0.95)])
    if frame <= 540:
        return _celebration_sy(frame)
    if frame <= 556:
        return 1.0 + 0.020 * math.sin(TAU * (frame - 541) / 44.0)
    if frame <= 583:
        return 1.0 + 0.012 * math.sin(TAU * (frame - 557) / 40.0)
    if frame <= 598:
        return _piecewise(frame, [(584, 1.0), (590, 1.025), (594, 0.99), (598, 1.0)])
    if frame <= 636:
        return 1.0 + 0.018 * math.sin(TAU * (frame - 599) / 40.0)
    return 1.0 + 0.025 * math.sin(TAU * (frame - 637) / 44.0)


def _step_blink(frame: int) -> float:
    return 1.0 if frame in {378, 379, 438, 439, 506, 507, 678, 679, 704, 705} else 0.0


def _whale_blink(frame: int) -> float:
    return 1.0 if frame in {374, 375, 448, 449, 682, 683, 708, 709} else 0.0


# ---------------------------------------------------------------------------
# 双主角逐帧表演
# ---------------------------------------------------------------------------

def _blend_rot(a: Sequence[float], b: Sequence[float], t: float) -> tuple[float, float, float]:
    return tuple(_lerp(a[i], b[i], t) for i in range(3))  # type: ignore[return-value]


def _step_rotations(frame: int) -> dict[str, tuple[float, float, float]]:
    rot = {pb.name: (0.0, 0.0, 0.0) for pb in bpy.data.objects["StepBlob_Rig"].pose.bones}
    hug_l = (-0.55, 0.0, -1.25)
    hug_r = (-1.50, 0.0, 1.25)
    aim_l = (-2.75, 0.0, 0.22)
    aim_r = (-2.75, 0.0, -0.22)
    cheer_l = (-2.45, 0.0, 0.55)
    cheer_r = (-2.45, 0.0, -0.55)

    if frame <= 380:
        rot["Arm_L"], rot["Arm_R"] = hug_l, hug_r
        rot["Hand_L"], rot["Hand_R"] = (-0.18, 0.0, -0.16), (-0.18, 0.0, 0.16)
        rot["Head"] = (_piecewise(frame, [(361, 0.06), (372, -0.14), (380, -0.10)]), 0.0, -0.10)
        rot["Foot_L"], rot["Foot_R"] = (-0.04, 0.0, 0.04), (0.03, 0.0, -0.04)
    elif frame <= 403:
        rot["Arm_L"], rot["Arm_R"] = hug_l, hug_r
        rot["Hand_L"], rot["Hand_R"] = (-0.18, 0.0, -0.16), (-0.18, 0.0, 0.16)
        air = math.sin(math.pi * _smooth(frame, 381, 403))
        rot["Body"] = (-0.06 * air, 0.0, 0.0)
        # 起跳前先低头看鲸鱼背，落座前再把视线抬向树顶。
        rot["Head"] = (
            _piecewise(frame, [(381, -0.10), (388, -0.20), (398, -0.08), (403, 0.02)]),
            0.0, -0.04,
        )
        rot["Foot_L"], rot["Foot_R"] = (-0.24 * air, 0.0, 0.10 * air), (-0.18 * air, 0.0, -0.10 * air)
    elif frame <= 557:
        # 团子比鲸鱼慢两帧：先继承座垫姿态，再叠加自己的兴奋前倾。
        follow_pitch, follow_bank = _whale_body_attitude(frame - 2)
        tail_phase = TAU * (frame - 361) / 36.0
        yaw_look = _clamp(
            (_whale_yaw(min(720, frame + 1)) - _whale_yaw(max(361, frame - 1))) * 4.0,
            -0.10, 0.10,
        )

        if frame <= 424:
            rot["Arm_L"], rot["Arm_R"] = hug_l, hug_r
            rot["Hand_L"], rot["Hand_R"] = (-0.18, 0.0, -0.16), (-0.18, 0.0, 0.16)
            surprise = _piecewise(frame, [
                (404, -0.10), (408, -0.055), (414, 0.10), (424, 0.22),
            ])
            rot["Body"] = (
                follow_pitch + surprise + 0.012 * math.sin(tail_phase - 0.3),
                0.0,
                follow_bank + 0.018 * math.sin(tail_phase - 0.5),
            )
            rot["Head"] = (0.15, 0.015, -0.025 - 0.10 * follow_bank)
        elif frame <= 468:
            rot["Arm_L"], rot["Arm_R"] = hug_l, hug_r
            rot["Hand_L"], rot["Hand_R"] = (-0.18, 0.0, -0.16), (-0.18, 0.0, 0.16)
            bounce = 0.012 * math.sin(tail_phase - 0.45)
            rot["Body"] = (follow_pitch + 0.25 + bounce, 0.0, follow_bank + 0.018 * math.sin(tail_phase - 0.55))
            rot["Head"] = (0.12, yaw_look, -0.025 - 0.12 * follow_bank)
        elif frame <= 509:
            t = _smooth(frame, 468, 509)
            clear_l = (-1.25, 0.0, 0.95)
            clear_r = (-1.25, 0.0, -0.95)
            if frame <= 484:
                arm_t = _smooth(frame, 468, 484)
                rot["Arm_L"], rot["Arm_R"] = _blend_rot(hug_l, clear_l, arm_t), _blend_rot(hug_r, clear_r, arm_t)
            else:
                arm_t = _smooth(frame, 484, 509)
                rot["Arm_L"], rot["Arm_R"] = _blend_rot(clear_l, aim_l, arm_t), _blend_rot(clear_r, aim_r, arm_t)
            # 抱勾→托举途中先向两侧让开鲸鱼帽，再抬臂，避免手臂穿过帽尖。
            rot["Hand_L"] = _blend_rot((-0.18, 0.0, -0.16), (-0.10, 0.0, 0.05), t)
            rot["Hand_R"] = _blend_rot((-0.18, 0.0, 0.16), (-0.10, 0.0, -0.05), t)
            rot["Body"] = (
                follow_pitch + 0.25 + 0.014 * math.sin(tail_phase - 0.45),
                0.0,
                follow_bank + 0.024 * math.sin(tail_phase - 0.55),
            )
            rot["Head"] = (0.14, yaw_look, -0.020 - 0.12 * follow_bank)
        elif frame <= 527:
            rot["Arm_L"], rot["Arm_R"] = aim_l, aim_r
            rot["Hand_L"], rot["Hand_R"] = (-0.10, 0.0, 0.05), (-0.10, 0.0, -0.05)
            rot["Body"] = (
                follow_pitch + 0.26 + 0.008 * math.sin(tail_phase - 0.45),
                0.0,
                follow_bank,
            )
            rot["Head"] = (0.16, 0.0, 0.0)
        elif frame <= 536:
            cheer = math.sin(math.pi * _smooth(frame, 528, 540))
            rot["Arm_L"], rot["Arm_R"] = cheer_l, cheer_r
            rot["Hand_L"], rot["Hand_R"] = (-0.10, 0.0, 0.10), (-0.10, 0.0, -0.10)
            rot["Body"] = (
                follow_pitch + 0.10 * cheer + 0.018 * math.sin(tail_phase - 0.4),
                0.0,
                follow_bank + 0.050 * cheer * math.sin(TAU * (frame - 528) / 32.0),
            )
            look_back = _piecewise(frame, [(527, 0.0), (528, 0.90), (530, 1.25), (536, 0.85)])
            rot["Head"] = (0.14, look_back, 0.04 * math.sin(TAU * (frame - 528) / 40.0))
        elif frame <= 548:
            t = _smooth(frame, 536, 548)
            rot["Arm_L"], rot["Arm_R"] = _blend_rot(cheer_l, hug_l, t), _blend_rot(cheer_r, hug_r, t)
            rot["Hand_L"] = _blend_rot((-0.10, 0.0, 0.10), (-0.18, 0.0, -0.16), t)
            rot["Hand_R"] = _blend_rot((-0.10, 0.0, -0.10), (-0.18, 0.0, 0.16), t)
            rot["Body"] = (
                follow_pitch + 0.18 + 0.016 * math.sin(tail_phase - 0.45),
                0.0,
                follow_bank + 0.024 * math.sin(tail_phase - 0.55),
            )
            rot["Head"] = (0.12, 0.85 * (1.0 - t), 0.0)
        else:
            rot["Arm_L"], rot["Arm_R"] = hug_l, hug_r
            rot["Hand_L"], rot["Hand_R"] = (-0.18, 0.0, -0.16), (-0.18, 0.0, 0.16)
            rot["Body"] = (
                follow_pitch + 0.20 + 0.014 * math.sin(tail_phase - 0.45),
                0.0,
                follow_bank + 0.018 * math.sin(tail_phase - 0.55),
            )
            rot["Head"] = (0.10, 0.0, -0.02)

        # 小短腿向前外方舒展，爬升时跟着摆尾交替轻踢，不踩进背垫。
        kick_env = _smooth(frame, 404, 414) * (1.0 - _smooth(frame, 506, 518))
        kick_l = 0.105 * kick_env * math.sin(tail_phase)
        kick_r = 0.105 * kick_env * math.sin(tail_phase + math.pi)
        settle = 1.0 - _smooth(frame, 509, 527)
        rot["Foot_L"] = (-0.26 + kick_l + 0.04 * settle, 0.0, 0.35 + 0.018 * math.sin(tail_phase - 0.2))
        rot["Foot_R"] = (-0.26 + kick_r + 0.04 * settle, 0.0, -0.35 - 0.018 * math.sin(tail_phase - 0.2))
    elif frame <= 576:
        balance_l = (-1.65, 0.0, 0.75)
        balance_r = (-1.65, 0.0, -0.75)
        rot["Arm_L"], rot["Arm_R"] = balance_l, balance_r
        rot["Hand_L"], rot["Hand_R"] = (-0.12, 0.0, 0.08), (-0.12, 0.0, -0.08)
        air = _smooth(frame, 558, 566) * (1.0 - _smooth(frame, 570, 576))
        rot["Body"] = (0.0, 0.0, 0.0)
        rot["Foot_L"], rot["Foot_R"] = (-0.22 * air, 0.0, 0.08 * air), (-0.16 * air, 0.0, -0.08 * air)
        rot["Head"] = (0.10, 0.0, -0.02)
    elif frame <= 605:
        rot["Arm_L"], rot["Arm_R"] = cheer_l, cheer_r
        rot["Hand_L"], rot["Hand_R"] = (-0.10, 0.0, 0.10), (-0.10, 0.0, -0.10)
        rot["Body"] = (0.0, 0.0, 0.0)
        rot["Head"] = (0.14, 0.0, 0.035 * math.sin(TAU * (frame - 584) / 32.0))
    elif frame <= 636:
        t = _smooth(frame, 605, 612)
        nuzzle_l = (-0.40, 0.0, -0.65)
        nuzzle_r = (-0.40, 0.0, 0.65)
        rot["Arm_L"], rot["Arm_R"] = nuzzle_l, nuzzle_r
        rot["Hand_L"], rot["Hand_R"] = (-0.12, 0.0, 0.08), (-0.12, 0.0, -0.08)
        rot["Body"] = (0.0, 0.0, -0.030 * t)
        rot["Head"] = (0.06, 0.08 * t, -0.280 * t)
    else:
        phase = TAU * (frame - 637) / 44.0
        rot["Arm_L"], rot["Arm_R"] = hug_l, hug_r
        rot["Hand_L"], rot["Hand_R"] = (-0.18, 0.0, -0.16), (-0.18, 0.0, 0.16)
        rot["Body"] = (0.0, 0.0, -0.020 + 0.018 * math.sin(phase))
        rot["Head"] = (0.06, 0.06, -0.280 + 0.160 * _smooth(frame, 637, 656) + 0.018 * math.sin(phase - 0.3))
    return rot


def _apply_step(duo_assets, frame: int) -> None:
    global _RETURN_SEAT
    rig = duo_assets["step_rig"]
    whale = duo_assets["whale_rig"]
    riding = RIDE_START <= frame <= 557
    saddle = _saddle_world_point(whale) if riding else None
    if riding:
        location = (saddle.x, saddle.y, 0.0)
    else:
        location = _step_position(frame)
    rig.location = location
    rig.rotation_euler = (0.0, 0.0, _step_yaw(frame))
    rig.scale = (1.0, 1.0, 1.0)

    rotations = _step_rotations(frame)
    if 362 <= frame <= 372 and _STEP_ROT_F360 is not None:
        blend = _smooth(frame, 362, 372)
        rotations = {
            name: _blend_rot(_STEP_ROT_F360.get(name, (0.0, 0.0, 0.0)), values, blend)
            for name, values in rotations.items()
        }
    for name, values in rotations.items():
        _key_bone(rig, name, frame, values)
    _key_bone_scale(rig, "Body", frame, _q_scale(_step_body_sy(frame)))
    _key_bone_scale(rig, "Head", frame, (1.0, 1.0, 1.0))

    if riding:
        # 先按最低点贴住真实坐垫，再用三角面净距微调；侧倾时也不悬空、不穿模。
        bpy.context.view_layer.update()
        step_min_z = _world_min_z(STEP_BOTTOM_SOLIDS)
        rig.location.z = saddle.z + RIDE_GAP - step_min_z
        for _ in range(12):
            bpy.context.view_layer.update()
            bottom_v, bottom_f, _ = _mesh_data(STEP_BOTTOM_SOLIDS)
            body_v, body_f, _ = _mesh_data(("DS_Body",))
            bottom_tree = BVHTree.FromPolygons(bottom_v, bottom_f)
            body_tree = BVHTree.FromPolygons(body_v, body_f)
            if bottom_tree.overlap(body_tree):
                rig.location.z += 0.0008
                continue
            gap = _mesh_surface_distance(bottom_v, bottom_f, body_v, body_f)
            if gap < 0.001:
                rig.location.z += (0.001 - gap) + 0.00015
            elif gap > 0.014:
                rig.location.z -= min(0.002, gap - 0.012)
            else:
                break
        bpy.context.view_layer.update()
        if frame == 557:
            _RETURN_SEAT = tuple(float(v) for v in rig.location)

    rig.keyframe_insert(data_path="location", frame=frame)
    rig.keyframe_insert(data_path="rotation_euler", frame=frame)
    rig.keyframe_insert(data_path="scale", frame=frame)

    if frame <= 380:
        expr = 3
    elif frame <= 519:
        expr = 3
    elif frame <= 527:
        expr = 1
    elif frame <= 579:
        expr = 3
    elif frame <= 605:
        expr = 2
    else:
        expr = 4
    blush = _piecewise(frame, [
        (361, 0.90), (372, 0.82), (388, 0.90), (519, 0.88),
        (528, 1.0), (580, 1.0), (720, 1.0),
    ])
    set_step_expression(duo_assets, frame, expr, blink=_step_blink(frame), blush=blush)


def _whale_body_attitude(frame: int) -> tuple[float, float]:
    """由轨迹速度/切线角速度生成抬头俯仰与转弯压弯。"""
    f0, f1 = max(361, frame - 1), min(720, frame + 1)
    p0, p1 = _whale_position(f0), _whale_position(f1)
    dz = p1[2] - p0[2]
    yaw_rate = _whale_yaw(f1) - _whale_yaw(f0)
    path_pitch = _clamp(-dz * 8.5, -0.14, 0.20)
    path_bank = _clamp(-yaw_rate * 14.0, -0.24, 0.24)

    if frame <= 380:
        return (0.025 + 0.075 * _smooth(frame, 372, 380), 0.0)
    if frame <= 403:
        return (_piecewise(frame, [(381, 0.10), (388, 0.115), (403, 0.055)]), 0.0)
    if frame <= 412:
        t = _smooth(frame, 404, 412)
        return (_lerp(0.025, path_pitch, t), _lerp(0.0, path_bank, t))
    if frame <= 519:
        envelope = _smooth(frame, 413, 425)
        return (
            _clamp(path_pitch * envelope + 0.006 * envelope * math.sin(TAU * (frame - 413) / 44.0), -0.14, 0.20),
            _clamp(path_bank * envelope + 0.012 * envelope * math.sin(TAU * (frame - 413) / 44.0 - 0.2), -0.24, 0.24),
        )
    if frame <= 527:
        return (0.0, 0.0)
    if frame <= 540:
        cheer = math.sin(math.pi * _smooth(frame, 528, 540))
        return (-0.045 * cheer, 0.065 * cheer * math.sin(TAU * (frame - 528) / 32.0))
    if frame <= 556:
        settle = 1.0 - _smooth(frame, 541, 556)
        return (path_pitch * (0.35 + 0.65 * settle), path_bank * (0.45 + 0.55 * settle))
    if frame <= 584:
        t = _smooth(frame, 557, 584)
        return (_lerp(path_pitch, -0.015, t), _lerp(path_bank, 0.080, t))
    if frame <= 636:
        t = _smooth(frame, 584, 612)
        return (_lerp(-0.015, -0.020, t), 0.080)
    final_phase = TAU * (frame - 637) / 44.0
    return (0.015 * math.sin(final_phase), 0.050 + 0.015 * math.sin(final_phase - 0.2))


def _whale_rotations(frame: int) -> dict[str, tuple[float, float, float]]:
    rot = {pb.name: (0.0, 0.0, 0.0) for pb in bpy.data.objects["DSWhale_Rig"].pose.bones}
    phase = TAU * (frame - 361) / 44.0
    tail_phase = TAU * (frame - 361) / 36.0
    secondary = _smooth(frame, 362, 380)
    pitch, bank = _whale_body_attitude(frame)
    body_twist = 0.0 if frame >= 584 else 0.012 * secondary * math.sin(phase - 0.2)
    rot["Body"] = (pitch, body_twist, bank)

    # 主推进改为上下波浪；爬升有力，树顶屏息悬停时柔和收稳。
    amp = _piecewise(frame, [
        (361, 0.18), (380, 0.26), (403, 0.30), (413, 0.38), (507, 0.38),
        (515, 0.28), (519, 0.12), (520, 0.08), (527, 0.10),
        (528, 0.12), (529, 0.14), (530, 0.16), (531, 0.18), (532, 0.20),
        (533, 0.22), (534, 0.24), (535, 0.26), (536, 0.28), (537, 0.30),
        (538, 0.32), (539, 0.34), (540, 0.36), (541, 0.38),
        (548, 0.30), (556, 0.26), (600, 0.20), (612, 0.16), (636, 0.16),
        (648, 0.20), (720, 0.20),
    ])
    f0, f1 = max(361, frame - 1), min(720, frame + 1)
    yaw_rate = 0.5 * (_whale_yaw(min(720, frame + 2)) - _whale_yaw(max(361, frame - 2)))
    if frame <= 527:
        steer_env = _smooth(frame, 400, 413) * (1.0 - _smooth(frame, 508, 523))
    else:
        steer_env = _smooth(frame, 528, 536) * (1.0 - _smooth(frame, 556, 568))
    steer = _clamp(-yaw_rate * 9.0, -0.14, 0.14) * steer_env
    stroke = _smooth(frame, 361, 380)
    rot["TailBase"] = (amp * stroke * math.sin(tail_phase), 0.0, steer)
    # 0.75rad 相位滞后 + 1.25 倍振幅，形成柔软鞭梢 follow-through。
    rot["TailFluke"] = (
        1.25 * amp * stroke * math.sin(tail_phase - 0.75),
        0.0,
        0.65 * steer + 0.018 * secondary * math.sin(tail_phase - 0.95),
    )

    fin_base = _piecewise(frame, [
        (361, 0.24), (403, 0.32), (413, 0.42), (519, 0.34), (520, 0.18),
        (527, 0.18), (528, 0.46), (540, 0.32), (600, 0.10), (612, 0.0), (720, 0.02),
    ])
    flap_amp = 0.085 if frame < 600 else 0.020 * (1.0 - _smooth(frame, 600, 612))
    flap_l = flap_amp * secondary * math.sin(phase - 0.25)
    flap_r = flap_amp * secondary * math.sin(phase - 0.38)
    balance_env = 1.0 - _smooth(frame, 600, 612)
    balance = _clamp(-bank * 0.35, -0.07, 0.07) * balance_env
    nuzzle_tuck = 0.40 * _smooth(frame, 596, 608)
    rot["Fin_L"] = (0.08 * flap_l, -0.035 * bank * balance_env, fin_base + flap_l + balance)
    rot["Fin_R"] = (-0.08 * flap_r, -0.035 * bank * balance_env, -fin_base - flap_r + balance + nuzzle_tuck)
    rot["HatBase"] = (0.032 * secondary * math.sin(phase - 0.2), 0.0, 0.030 * secondary * math.sin(phase - 0.5))

    pos = _whale_position(frame)
    prev_pos = _whale_position(f0)
    next_pos = _whale_position(f1)
    acceleration = tuple(next_pos[i] - 2.0 * pos[i] + prev_pos[i] for i in range(3))
    rot["HatTip"] = (
        secondary * (_clamp(-acceleration[2] * 0.55, -0.16, 0.16) + 0.022 * math.sin(tail_phase - 1.0)),
        0.0,
        secondary * (_clamp(-yaw_rate * 7.5, -0.16, 0.16) + 0.016 * math.sin(tail_phase - 0.7)),
    )
    return rot


def _apply_whale(duo_assets, frame: int) -> None:
    rig = duo_assets["whale_rig"]
    rig.location = _whale_position(frame)
    rig.rotation_euler = (0.0, 0.0, _whale_yaw(frame))
    rig.scale = (1.0, 1.0, 1.0)

    for name, values in _whale_rotations(frame).items():
        _key_bone(rig, name, frame, values)
    _key_bone_scale(rig, "Body", frame, _q_scale(_whale_body_sy(frame)))
    rig.keyframe_insert(data_path="location", frame=frame)
    rig.keyframe_insert(data_path="rotation_euler", frame=frame)
    rig.keyframe_insert(data_path="scale", frame=frame)

    if 520 <= frame <= 527:
        expr = 1
    elif frame >= 606:
        expr = 2
    else:
        expr = 0
    aura = _piecewise(frame, [
        (361, 0.40), (372, 0.48), (388, 0.58), (468, 0.68),
        (519, 0.80), (527, 0.45), (528, 1.0), (556, 0.76),
        (612, 0.42), (637, 0.55), (720, 0.55),
    ])
    set_whale_expression(duo_assets, frame, expr, blink=_whale_blink(frame), aura=aura)


def _apply_step_fx(duo_assets, frame: int) -> None:
    if frame < 580:
        tear = 0.001
    elif frame <= 636:
        pop = _smooth(frame, 580, 584)
        tear = pop * (1.0 + 0.035 * math.sin(TAU * (frame - 580) / 44.0))
    else:
        tear = _lerp(1.0, 0.45, _smooth(frame, 637, 668))
    _key_object_scale(bpy.data.objects["Step_Tear_L"], frame, max(0.001, tear))

    if 366 <= frame <= 468:
        env = math.sin(math.pi * _smooth(frame, 366, 468))
        sparkle = 0.95 + 0.16 * env
    elif 528 <= frame <= 548:
        sparkle = 1.0 + 0.22 * math.sin(math.pi * _smooth(frame, 528, 548))
    else:
        sparkle = 0.90
    for suffix in ("L", "R"):
        _key_object_scale(bpy.data.objects[f"Step_Sparkle_{suffix}"], frame, sparkle)


# ---------------------------------------------------------------------------
# 手掌吸附 / 金勾 / 舞台逐帧表演
# ---------------------------------------------------------------------------

def _evaluated_world_points(objects: Iterable[str]) -> list[Vector]:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    points: list[Vector] = []
    for name in objects:
        obj = bpy.data.objects[name].evaluated_get(depsgraph)
        mesh = obj.to_mesh()
        if mesh is None or len(mesh.vertices) == 0:
            obj.to_mesh_clear()
            continue
        points.extend(obj.matrix_world @ v.co for v in mesh.vertices)
        obj.to_mesh_clear()
    return points


def _palm_midpoint(step_rig) -> Vector:
    centers = []
    for suffix in ("L", "R"):
        points = _evaluated_world_points((f"Step_Hand_{suffix}",))
        if not points:
            raise RuntimeError(f"Step_Hand_{suffix} has no evaluated vertices")
        centers.append(sum(points, Vector()) / len(points))
    return (centers[0] + centers[1]) * 0.5


def _gold_handoff_offset(scene, duo_assets, stage_assets) -> tuple[float, float, float]:
    global _GOLD_HANDOFF_GAP, _GOLD_REL_QUAT
    scene.frame_set(361)
    bpy.context.view_layer.update()
    step = duo_assets["step_rig"]
    gold = stage_assets["objects"]["gold_check"]
    delta = gold.location - _palm_midpoint(step)
    _GOLD_HANDOFF_GAP = _gold_back_surface_gap(step)
    body_world = step.matrix_world @ step.pose.bones["Body"].matrix
    _GOLD_REL_QUAT = body_world.to_quaternion().inverted() @ gold.matrix_world.to_quaternion()
    return tuple(float(v) for v in _world_delta_to_body_local(delta, step))


def _gold_clearance_shift(location, rotation, step_rig, enforce_gap: bool, gap_bounds=(0.002, 0.006)) -> float:
    """沿团子前方微推金勾，保证腹部 2–6mm 净距且零三角面相交。"""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    gold = bpy.data.objects["GoldCheck_EightPetalBody"].evaluated_get(depsgraph)
    mesh = gold.to_mesh()
    if mesh is None or not mesh.vertices:
        gold.to_mesh_clear()
        raise RuntimeError("GoldCheck_EightPetalBody has no evaluated mesh")
    local_vertices = [v.co.copy() for v in mesh.vertices]
    faces = [tuple(int(i) for i in poly.vertices) for poly in mesh.polygons]
    back_local = [v.co.copy() for v in mesh.vertices if v.co.y >= 0.009]
    gold.to_mesh_clear()
    if not back_local:
        raise RuntimeError("GoldCheck_EightPetalBody has no back-face samples")

    body_v, body_f, _ = _mesh_data(("Step_Body",))
    body_tree = BVHTree.FromPolygons(body_v, body_f)
    front = -(Euler(tuple(float(v) for v in rotation), "XYZ").to_matrix() @ Vector((0.0, 1.0, 0.0))).normalized()
    location = Vector(location)
    rotation_matrix = Euler(tuple(float(v) for v in rotation), "XYZ").to_matrix().to_4x4()

    def measure(shift: float):
        matrix = Matrix.Translation(location + front * float(shift)) @ rotation_matrix
        vertices = [matrix @ point for point in local_vertices]
        tree = BVHTree.FromPolygons(vertices, faces)
        if tree.overlap(body_tree):
            return False, 0.0, True
        back_points = [matrix @ point for point in back_local]
        gap = min(float(body_tree.find_nearest(point)[3]) for point in back_points)
        valid = (gap_bounds[0] <= gap <= gap_bounds[1]) if enforce_gap else True
        return valid, gap, False

    valid, gap, overlaps = measure(0.0)
    if valid:
        return 0.0
    if enforce_gap and not overlaps and gap > gap_bounds[1]:
        # 腹前法向的净距近似 1:1 随平移变化，先一步逼近再用二分收口。
        target_gap = 0.5 * (gap_bounds[0] + gap_bounds[1])
        shift = target_gap - gap
        for _ in range(8):
            valid, gap, overlaps = measure(shift)
            if valid:
                return float(shift)
            shift += target_gap - gap

    lo = None
    hi = None
    # 大多数姿态一次粗扫即可；果冻挤压/急转姿态用 1mm 细扫捕捉窄净距窗口。
    for step_size in (0.004, 0.001):
        for sign in (1.0, -1.0):
            previous = 0.0
            for step in range(1, int(0.24 / step_size) + 1):
                candidate = sign * step * step_size
                candidate_valid, _candidate_gap, _candidate_overlap = measure(candidate)
                if candidate_valid:
                    lo, hi = previous, candidate
                    break
                previous = candidate
            if hi is not None:
                break
        if hi is not None:
            break
    if hi is None:
        raise AssertionError("GoldCheck cannot clear Step_Body within 0.24m")
    for _ in range(18):
        mid = 0.5 * (lo + hi)
        mid_valid, _mid_gap, _mid_overlap = measure(mid)
        if mid_valid:
            hi = mid
        else:
            lo = mid
    sign = 1.0 if hi >= lo else -1.0
    return float(hi + sign * 0.0005)


def _gold_back_surface_gap(step_rig) -> float:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    gold = bpy.data.objects["GoldCheck_EightPetalBody"].evaluated_get(depsgraph)
    mesh = gold.to_mesh()
    if mesh is None or not mesh.vertices:
        gold.to_mesh_clear()
        raise RuntimeError("GoldCheck_EightPetalBody has no evaluated mesh")
    points = [gold.matrix_world @ v.co for v in mesh.vertices if v.co.y >= 0.009]
    gold.to_mesh_clear()
    if not points:
        raise RuntimeError("GoldCheck_EightPetalBody has no back-face samples")
    body_v, body_f, _ = _mesh_data(("Step_Body",))
    body_tree = BVHTree.FromPolygons(body_v, body_f)
    return min(float(body_tree.find_nearest(point)[3]) for point in points)


def _gold_position(frame: int, handoff_offset: Sequence[float]) -> tuple[float, float, float]:
    step = bpy.data.objects["StepBlob_Rig"]
    rotation = _gold_rotation(frame)
    if frame <= 508:
        palms = _palm_midpoint(step)
        attached = palms + _body_local_to_world(handoff_offset, step)
        transition = _smooth(frame, 362, 376)
        handoff_gap = _GOLD_HANDOFF_GAP if _GOLD_HANDOFF_GAP is not None else 0.004
        target_gap = _lerp(handoff_gap, 0.004, 0.35 * transition)
        gap_bounds = (max(0.002, target_gap - 0.001), min(0.025, target_gap + 0.001))
        try:
            shift = _gold_clearance_shift(attached, rotation, step, enforce_gap=True, gap_bounds=gap_bounds)
        except AssertionError as exc:
            raise AssertionError(f"f{frame} GoldCheck clearance failed at target {target_gap:.6f}m: {exc}") from exc
        front = -(Euler(tuple(float(v) for v in rotation), "XYZ").to_matrix() @ Vector((0.0, 1.0, 0.0))).normalized()
        return tuple(float(v) for v in attached + front * shift)

    palms = _palm_midpoint(step)
    attached = palms + _body_local_to_world(handoff_offset, step)
    if frame <= 519:
        proposed = attached.lerp(Vector(GOLD_APPROACH), _smooth(frame, 508, 519))
    elif frame <= 527:
        t = _smooth(frame, 520, 527)
        pre_click = (GOLD_CLICK[0] - 0.0015, GOLD_CLICK[1], GOLD_CLICK[2] + 0.0015)
        proposed = Vector(GOLD_APPROACH).lerp(Vector(pre_click), t)
    else:
        return GOLD_CLICK
    shift = _gold_clearance_shift(proposed, rotation, step, enforce_gap=False)
    front = -(Euler(tuple(float(v) for v in rotation), "XYZ").to_matrix() @ Vector((0.0, 1.0, 0.0))).normalized()
    return tuple(float(v) for v in proposed + front * shift)


def _gold_rotation(frame: int) -> tuple[float, float, float]:
    step = bpy.data.objects["StepBlob_Rig"]
    if _GOLD_REL_QUAT is not None and frame <= 519:
        body_world = step.matrix_world @ step.pose.bones["Body"].matrix
        rotation = (body_world.to_quaternion() @ _GOLD_REL_QUAT).to_euler()
        if frame <= 509:
            return tuple(float(v) for v in rotation)
        t = _smooth(frame, 509, 519)
        return _blend_rot(tuple(rotation), (0.0, 0.0, 0.0), t)
    return (0.0, 0.0, 0.0)


def _animate_reset_ribbon(stage_assets, frame: int) -> None:
    alpha = 1.0 - _smooth(frame, 374, 388)
    set_reset_ribbon(stage_assets, frame, alpha)
    root = stage_assets["objects"]["reset_ribbon"]
    handoff = _RESET_RIBBON_F360 or {
        "location": SPEC.PROPS["reset_ribbon"]["pos"],
        "rotation": (0.0, 0.0, 0.0),
        "scale": (1.0, 1.0, 1.0),
    }
    start = handoff["location"]
    start_rot = handoff["rotation"]
    start_scale = handoff["scale"]
    # RESET 丝带继承 f360 的高位姿态，只在原处轻微漂浮，避免压到角色头顶。
    drift = _smooth(frame, 362, 380)
    lift = 0.12 * _smooth(frame, 362, 366)
    pos = (start[0], start[1], start[2] + 0.018 * drift + lift)
    rot = (start_rot[0] + 0.035 * drift, start_rot[1], start_rot[2] + 0.080 * drift)
    root.location = pos
    root.rotation_euler = rot
    bloom = 1.0 + 0.28 * math.sin(math.pi * _smooth(frame, 362, 380))
    bloom_scale = (bloom, bloom, bloom)
    scale = _mix3(start_scale, bloom_scale, _smooth(frame, 362, 366)) if frame <= 366 else bloom_scale
    root.scale = scale if alpha > 0.001 else (0.001, 0.001, 0.001)
    root.keyframe_insert(data_path="location", frame=frame)
    root.keyframe_insert(data_path="rotation_euler", frame=frame)
    root.keyframe_insert(data_path="scale", frame=frame)


def _animate_cube_and_stardust(stage_assets, frame: int) -> None:
    objs = stage_assets["objects"]
    start = SPEC.PROPS["step5_cube"]["start_pos"]
    finale = SPEC.PROPS["step5_cube"]["finale_pos"]

    if frame < 528:
        alpha, spin, progress, cube_pos = 0.0, 0.0, 0.0, start
    elif frame <= 548:
        t = _smooth(frame, 528, 548)
        cube_pos = (
            _lerp(start[0], finale[0], t),
            _lerp(start[1], finale[1], t) + 0.035 * math.sin(math.pi * t),
            _lerp(start[2], finale[2], t) + 0.060 * math.sin(math.pi * t),
        )
        alpha = 0.55 + 0.45 * t
        spin = TAU * 0.85 * t
        progress = t
    else:
        cube_pos = finale
        alpha = 1.0
        spin = TAU * 0.85 + 0.12 * _smooth(frame, 548, 700)
        progress = 1.0

    set_step5_cube(stage_assets, frame, alpha, spin, progress)
    cube = objs["step5_cube"]
    cube.location = cube_pos
    cube.keyframe_insert(data_path="location", frame=frame)

    # f528 的 96 颗星尘从卡槽中心绽放，再沿柔和弧线回流到上升晶体。
    if 528 <= frame <= 568:
        root_pos = Vector(cube_pos)
        click = Vector(GOLD_CLICK)
        return_t = _smooth(frame, 536, 568)
        spread_env = 1.0 + 0.18 * math.sin(math.pi * _smooth(frame, 528, 544))
        for obj in stage_assets["stardust"]:
            target_local = obj.location.copy()
            angle = float(obj["orbit_angle"])
            spread = float(obj["spread_radius"])
            lift = float(obj["lift"])
            direction = Vector((
                math.cos(angle), math.sin(angle),
                0.35 + 0.65 * abs(math.sin(angle * 2.3)),
            )).normalized()
            burst_local = click - root_pos + direction * (0.055 + spread * 0.55 + lift * 0.18) * spread_env
            obj.location = burst_local.lerp(target_local, return_t)
            obj.keyframe_insert(data_path="location", frame=frame)


def _apply_gold_and_stage(stage_assets, frame: int, handoff_offset: Sequence[float]) -> None:
    objs = stage_assets["objects"]
    gold_pos = _gold_position(frame, handoff_offset)
    gold_rot = _gold_rotation(frame)
    gold_scale = 1.0
    if 528 <= frame <= 540:
        gold_scale += 0.08 * math.sin(math.pi * _smooth(frame, 528, 540))
    _key_transform(objs["gold_check"], frame, gold_pos, gold_rot, gold_scale)
    # f528 当帧可见入槽；f529 起藏入点亮树冠，终幕不再回到团子身上。
    gold_hidden = frame >= 529
    objs["gold_check"].hide_render = gold_hidden
    objs["gold_check"].hide_viewport = gold_hidden
    objs["gold_check"].keyframe_insert(data_path="hide_render", frame=frame)
    objs["gold_check"].keyframe_insert(data_path="hide_viewport", frame=frame)

    if frame in (362, 720):
        lid = _LID_F360 or {
            "location": SPEC.HANDOFF_F360["lid_pos"],
            "rotation": SPEC.HANDOFF_F360["lid_rot"],
            "scale": (1.0, 1.0, 1.0),
        }
        _key_transform(objs["gift_lid"], frame, lid["location"], lid["rotation"], lid["scale"])

    set_token_meter(stage_assets, frame, 1.0, 1.0)
    set_reset_button(stage_assets, frame, 1.0)
    set_box_glow(stage_assets, frame, _piecewise(frame, [
        (361, 0.45), (519, 0.52), (528, 1.0), (548, 0.82), (576, 1.0), (720, 1.0),
    ]))
    set_gold_check_glow(stage_assets, frame, _piecewise(frame, [
        (361, 0.65), (519, 0.95), (528, 1.0), (557, 1.0), (580, 0.90), (720, 0.90),
    ]))
    _animate_reset_ribbon(stage_assets, frame)

    # f528 当帧即点亮，不做延迟淡入。
    set_tree_crown(stage_assets, frame, 1.0 if frame >= 528 else 0.0)
    tree_power = _piecewise(frame, [
        (361, 0.80), (519, 0.80), (520, 0.72), (527, 0.50), (528, 1.30), (720, 1.30),
    ])
    _set_tree_power_raw(stage_assets, frame, tree_power)
    _animate_cube_and_stardust(stage_assets, frame)

    title_alpha = _piecewise(frame, [(637, 0.0), (644, 0.12), (680, 1.0), (720, 1.0)])
    set_title_reveal(stage_assets, frame, title_alpha)


# ---------------------------------------------------------------------------
# 公共入口
# ---------------------------------------------------------------------------

def animate_act2(scene, duo_assets, stage_assets) -> dict:
    """写入 Act 2（f361..f720），返回可序列化的表演摘要；从不渲染。"""
    scene.frame_set(int(SPEC.ACT1_END))
    bpy.context.view_layer.update()
    f360 = _snapshot(scene, duo_assets, stage_assets)
    _write_handoff(scene, duo_assets, stage_assets, f360)

    # 先完成双主角 FK，再用真实评估网格测手掌，保证金勾零浮空。
    for frame in range(ACT2_START + 1, ACT2_END + 1):
        scene.frame_set(frame)
        _apply_whale(duo_assets, frame)
        bpy.context.view_layer.update()
        _apply_step(duo_assets, frame)
        _apply_step_fx(duo_assets, frame)

    handoff_offset = _gold_handoff_offset(scene, duo_assets, stage_assets)

    for frame in range(ACT2_START + 1, ACT2_END + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        _apply_gold_and_stage(stage_assets, frame, handoff_offset)

    _set_new_key_interpolation()
    scene.frame_set(ACT2_END)
    bpy.context.view_layer.update()
    return {
        "act": 2,
        "frame_range": [ACT2_START, ACT2_END],
        "shots": [4, 5, 6, 7],
        "gold_click_pos": list(GOLD_CLICK),
        "cube_finale_pos": list(SPEC.PROPS["step5_cube"]["finale_pos"]),
        "title_final_alpha": 1.0,
        "tree_power_peak": 1.30,
        "render_calls": 0,
    }


# ---------------------------------------------------------------------------
# 纯 CPU 自测：不渲染、不写 .blend、不写图片、不启用 GPU
# ---------------------------------------------------------------------------

def _assert(condition, message: str) -> None:
    if not condition:
        raise AssertionError(message)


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
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)


def _seed_handoff_without_keys(scene, duo_assets, stage_assets) -> None:
    """Act 1 尚未落盘时，仅设置无关键帧的 f360 状态，供独立 CPU 自测。"""
    scene.frame_set(int(SPEC.ACT1_END))
    step_rig = duo_assets["step_rig"]
    whale_rig = duo_assets["whale_rig"]
    for rig in (step_rig, whale_rig):
        rig.location = (0.0, 0.0, 0.0)
        rig.rotation_euler = (0.0, 0.0, 0.0)
        rig.scale = (1.0, 1.0, 1.0)
        for pb in rig.pose.bones:
            pb.location = (0.0, 0.0, 0.0)
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
    step_rig.location = SPEC.HANDOFF_F360["step_pos"]
    step_rig.rotation_euler = (0.0, 0.0, SPEC.HANDOFF_F360["step_yaw"])
    whale_rig.location = SPEC.HANDOFF_F360["whale_pos"]
    whale_rig.rotation_euler = (0.0, 0.0, SPEC.HANDOFF_F360["whale_yaw"])
    step_rig.pose.bones["Head"].rotation_euler = SPEC.HANDOFF_F360["step_head_rot"]
    step_rig.pose.bones["Arm_L"].rotation_euler = SPEC.HANDOFF_F360["step_arm_l_rot"]
    step_rig.pose.bones["Hand_L"].rotation_euler = SPEC.HANDOFF_F360["step_hand_l_rot"]
    step_rig.pose.bones["Arm_R"].rotation_euler = SPEC.HANDOFF_F360["step_arm_r_rot"]
    step_rig.pose.bones["Hand_R"].rotation_euler = SPEC.HANDOFF_F360["step_hand_r_rot"]

    duo_assets["nodes"]["step_expr"].outputs[0].default_value = float(SPEC.HANDOFF_F360["step_expr"])
    duo_assets["nodes"]["step_blink"].outputs[0].default_value = 0.0
    duo_assets["nodes"]["step_blush"].outputs[0].default_value = float(SPEC.HANDOFF_F360["step_blush"])
    duo_assets["nodes"]["whale_expr"].outputs[0].default_value = float(SPEC.HANDOFF_F360["whale_expr"])
    duo_assets["nodes"]["whale_blink"].outputs[0].default_value = 0.0
    duo_assets["nodes"]["whale_aura"].outputs[0].default_value = float(SPEC.HANDOFF_F360["whale_aura"])
    bpy.data.objects["Step_Tear_L"].scale = (SPEC.HANDOFF_F360["step_tear_scale"],) * 3
    for suffix in ("L", "R"):
        bpy.data.objects[f"Step_Sparkle_{suffix}"].scale = (SPEC.HANDOFF_F360["step_sparkle_scale"],) * 3

    objs = stage_assets["objects"]
    objs["gold_check"].location = SPEC.HANDOFF_F360["gold_check_pos"]
    objs["gold_check"].rotation_euler = SPEC.HANDOFF_F360["gold_check_rot"]
    objs["gift_lid"].location = SPEC.HANDOFF_F360["lid_pos"]
    objs["gift_lid"].rotation_euler = SPEC.HANDOFF_F360["lid_rot"]
    objs["reset_button_cap"].location = (
        SPEC.PROPS["token_meter"]["button_world_pos"][0],
        SPEC.PROPS["token_meter"]["button_world_pos"][1],
        SPEC.PROPS["token_meter"]["button_world_pos"][2] + SPEC.PROPS["token_meter"]["button_press_dz"],
    )
    for key in ("tree_crown", "step5_cube", "title_group"):
        root = objs[key]
        root.scale = (0.001, 0.001, 0.001)
        for obj in _iter_hierarchy(root):
            obj.hide_render = True
            obj.hide_viewport = True
    objs["reset_ribbon"].scale = (1.0, 1.0, 1.0)
    for obj in _iter_hierarchy(objs["reset_ribbon"]):
        obj.hide_render = False
        obj.hide_viewport = False

    stage_values = {
        "meter_fill": SPEC.HANDOFF_F360["meter_fill"],
        "meter_hue": SPEC.HANDOFF_F360["meter_hue"],
        "button_hue": SPEC.HANDOFF_F360["button_press"],
        "box_inner_glow": SPEC.HANDOFF_F360["box_inner_glow"],
        "gold_glow": SPEC.HANDOFF_F360["gold_glow"],
        "ribbon_alpha": SPEC.HANDOFF_F360["reset_ribbon_alpha"],
        "crown_alpha": SPEC.HANDOFF_F360["tree_crown_alpha"],
        "cube_alpha": SPEC.HANDOFF_F360["step5_cube_alpha"],
        "title_alpha": SPEC.HANDOFF_F360["title_alpha"],
        "tree_power": SPEC.HANDOFF_F360["tree_power"],
    }
    for key, value in stage_values.items():
        stage_assets["nodes"][key].outputs[0].default_value = float(value)
    bpy.context.view_layer.update()
    # 独立 baseline 也复用 Act 2 的腹前净距求解，避免旧冻结金勾位置穿腹。
    gold_shift = _gold_clearance_shift(
        objs["gold_check"].location, objs["gold_check"].rotation_euler, step_rig, enforce_gap=True,
    )
    gold_front = Vector(_rotate_offset((0.0, -1.0, 0.0), float(objs["gold_check"].rotation_euler.z)))
    objs["gold_check"].location = Vector(objs["gold_check"].location) + gold_front * gold_shift
    bpy.context.view_layer.update()


def _key_snapshot() -> set[tuple]:
    snapshot = set()
    for action in bpy.data.actions:
        for fc in action.fcurves:
            for kp in fc.keyframe_points:
                snapshot.add((action.name, fc.data_path, int(fc.array_index), round(float(kp.co.x), 6)))
    return snapshot


def _max_numeric_jump(before, after) -> float:
    if isinstance(before, dict):
        return max((_max_numeric_jump(before[k], after[k]) for k in before), default=0.0)
    if isinstance(before, (tuple, list)):
        return max((abs(float(a) - float(b)) for a, b in zip(before, after)), default=0.0)
    if isinstance(before, bool):
        return 0.0 if before == after else 1.0
    return abs(float(before) - float(after))


def _assert_q_scale(scene, rig, bone_name: str, frame: int, sy: float) -> None:
    scene.frame_set(frame)
    bpy.context.view_layer.update()
    scale = rig.pose.bones[bone_name].scale
    _assert(abs(scale.y - sy) <= 1.0e-5, f"f{frame} {bone_name} sy={scale.y:.6f} != {sy}")
    _assert(abs(scale.x * scale.y * scale.z - 1.0) <= 1.0e-5, f"f{frame} {bone_name} volume not conserved")
    _assert(abs(scale.x - 1.0 / math.sqrt(sy)) <= 1.0e-5, f"f{frame} {bone_name} q_scale X mismatch")
    _assert(abs(scale.z - 1.0 / math.sqrt(sy)) <= 1.0e-5, f"f{frame} {bone_name} q_scale Z mismatch")


def _mesh_data(names: Iterable[str]):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    verts = []
    faces = []
    per_object = {}
    for name in names:
        obj = bpy.data.objects[name].evaluated_get(depsgraph)
        mesh = obj.to_mesh()
        offset = len(verts)
        world = [obj.matrix_world @ v.co for v in mesh.vertices]
        verts.extend(world)
        faces.extend(tuple(offset + i for i in poly.vertices) for poly in mesh.polygons)
        per_object[name] = world
        obj.to_mesh_clear()
    _assert(all(math.isfinite(v) for p in verts for v in p), "NaN/Inf evaluated mesh")
    return verts, faces, per_object


def _world_min_z(names: Iterable[str]) -> float:
    verts, _, _ = _mesh_data(names)
    return min(p.z for p in verts)


def _mesh_surface_distance(verts_a, faces_a, verts_b, faces_b) -> float:
    tree_a = BVHTree.FromPolygons(verts_a, faces_a)
    tree_b = BVHTree.FromPolygons(verts_b, faces_b)
    if tree_a.overlap(tree_b):
        return 0.0
    return float(min(
        [tree_b.find_nearest(vert)[3] for vert in verts_a]
        + [tree_a.find_nearest(vert)[3] for vert in verts_b]
    ))


def _self_test() -> dict:
    scene = bpy.context.scene
    scene.name = "V2_ACT2_CPU_SELFTEST"
    scene.frame_start = int(SPEC.FRAME_START)
    scene.frame_end = int(SPEC.FRAME_END)
    _clear_scene(scene)
    duo_assets = build_step_duo(scene)
    stage_assets = build_step_stage(scene)

    act1_path = os.path.join(_HERE, "acting_act1.py")
    force_baseline = os.environ.get("ACT2_SELFTEST_BASELINE") == "1"
    if os.path.exists(act1_path) and not force_baseline:
        import acting_act1  # type: ignore
        acting_act1.animate_act1(scene, duo_assets, stage_assets)
        act1_mode = "acting_act1"
    else:
        _seed_handoff_without_keys(scene, duo_assets, stage_assets)
        act1_mode = "f360_unkeyed_baseline"

    before_keys = _key_snapshot()
    summary = animate_act2(scene, duo_assets, stage_assets)
    after_keys = _key_snapshot()
    new_keys = after_keys - before_keys
    bad_keys = sorted(k[3] for k in new_keys if k[3] < ACT2_START or k[3] > ACT2_END)
    _assert(not bad_keys, f"Act 2 wrote keyframes outside [361,720]: {bad_keys[:8]}")
    _assert(len(new_keys) > 1000, "Act 2 keyframe count unexpectedly low")
    for action in bpy.data.actions:
        for fc in action.fcurves:
            for kp in fc.keyframe_points:
                _assert(math.isfinite(kp.co.x) and math.isfinite(kp.co.y), f"NaN/Inf keyframe in {fc.data_path}")
    animated_ids = list(bpy.data.objects)
    animated_ids.extend(mat.node_tree for mat in bpy.data.materials if mat.use_nodes)
    animated_ids.extend(bpy.data.node_groups)
    for id_block in animated_ids:
        anim = getattr(id_block, "animation_data", None)
        _assert(anim is None or not anim.drivers, f"Python driver forbidden: {id_block.name}")

    # f360 -> f361：位置、朝向、全部骨骼与全部 Shader Value 必须严格零差。
    scene.frame_set(360)
    bpy.context.view_layer.update()
    f360 = _snapshot(scene, duo_assets, stage_assets)
    scene.frame_set(361)
    bpy.context.view_layer.update()
    f361 = _snapshot(scene, duo_assets, stage_assets)
    handoff_jump = _max_numeric_jump(f360, f361)
    _assert(handoff_jump == 0.0, f"f360->f361 handoff jump {handoff_jump:.8f}")

    # 全 Act 2 Q 弹红线 + 体积守恒 + 温和逐帧变化。
    sy_values = {"step": [], "whale": []}
    max_sy_delta = 0.0
    max_tail_delta = 0.0
    previous_tail = None
    whale_pitch_values = []
    whale_bank_values = []
    tail_base_x_values = []
    tail_fluke_x_values = []
    tail_steer_z_values = []
    for frame in range(361, 721):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        for key, rig in (("step", duo_assets["step_rig"]), ("whale", duo_assets["whale_rig"])):
            sy = float(rig.pose.bones["Body"].scale.y)
            sy_values[key].append(sy)
            _assert(0.86 - 1.0e-6 <= sy <= 1.12 + 1.0e-6, f"f{frame} {key} Body.scale.y={sy:.6f} out of [0.86,1.12]")
            _assert(abs(rig.pose.bones["Body"].scale.x * sy * rig.pose.bones["Body"].scale.z - 1.0) <= 1.0e-5, f"f{frame} {key} volume not conserved")
        if len(sy_values["step"]) > 1:
            max_sy_delta = max(max_sy_delta, abs(sy_values["step"][-1] - sy_values["step"][-2]), abs(sy_values["whale"][-1] - sy_values["whale"][-2]))
        whale_bones = duo_assets["whale_rig"].pose.bones
        tail = (
            tuple(float(v) for v in whale_bones["TailBase"].rotation_euler),
            tuple(float(v) for v in whale_bones["TailFluke"].rotation_euler),
        )
        if previous_tail is not None:
            max_tail_delta = max(
                max_tail_delta,
                math.dist(previous_tail[0], tail[0]),
                math.dist(previous_tail[1], tail[1]),
            )
        previous_tail = tail
        tail_base_x_values.append(tail[0][0])
        tail_fluke_x_values.append(tail[1][0])
        tail_steer_z_values.append(tail[0][2])
        if 381 <= frame <= 584:
            whale_pitch_values.append(float(whale_bones["Body"].rotation_euler.x))
            whale_bank_values.append(float(whale_bones["Body"].rotation_euler.z))
    _assert(max_sy_delta <= 0.070, f"Body scale changes too abruptly: {max_sy_delta:.4f}")
    _assert(max_tail_delta <= 0.12, f"Whale tail moves too electrically: {max_tail_delta:.4f}")
    _assert(min(whale_pitch_values) >= -0.140001 and max(whale_pitch_values) <= 0.200001, "Whale pitch outside [-0.14,0.20]rad")
    _assert(min(whale_bank_values) >= -0.240001 and max(whale_bank_values) <= 0.240001, "Whale bank outside +/-0.24rad")
    _assert(max(abs(v) for v in whale_bank_values) >= 0.14, "Whale banking roll is not visually significant")
    _assert(min(tail_base_x_values) <= -0.24 and max(tail_base_x_values) >= 0.24, "Whale vertical tail stroke amplitude too small")
    _assert(min(tail_fluke_x_values) <= -0.30 and max(tail_fluke_x_values) >= 0.30, "Whale fluke follow-through amplitude too small")
    _assert(max(abs(v) for v in tail_steer_z_values) >= 0.08, "Whale tail steering missing")

    # 全程双主角实体零穿模；骑乘段逐帧验证真实坐垫吸附、桌面上空与零穿帽。
    total_overlap_pairs = 0
    overlap_events = []
    ride_overlap_pairs = 0
    ride_vertical_gaps = []
    ride_surface_gaps = []
    ride_center_distances = []
    ride_hat_overlaps = 0
    ride_step_pitch_values = []
    ride_step_bank_values = []
    ride_bank_follow_errors = []
    ride_foot_kick_separations = []
    ride_min_above_bench = float("inf")
    for frame in range(361, 721):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        sv, sf, _ = _mesh_data(STEP_SOLIDS)
        wv, wf, _ = _mesh_data(WHALE_SOLIDS)
        overlap_pairs = len(BVHTree.FromPolygons(sv, sf).overlap(BVHTree.FromPolygons(wv, wf)))
        total_overlap_pairs += overlap_pairs
        if overlap_pairs:
            overlap_events.append((frame, overlap_pairs))
        if RIDE_START <= frame <= RIDE_END:
            ride_overlap_pairs += overlap_pairs
            bv, bf, _ = _mesh_data(("DS_Body",))
            hv, hf, _ = _mesh_data(WHALE_HAT_SOLIDS)
            bottom_v, bottom_f, _ = _mesh_data(STEP_BOTTOM_SOLIDS)
            saddle_z = _saddle_world_z(duo_assets["whale_rig"])
            step_bottom_min = min(p.z for p in bottom_v)
            vertical_gap = step_bottom_min - saddle_z
            surface_gap = _mesh_surface_distance(bottom_v, bottom_f, bv, bf)
            hat_overlap = len(BVHTree.FromPolygons(sv, sf).overlap(BVHTree.FromPolygons(hv, hf)))
            center_distance = math.hypot(
                duo_assets["step_rig"].location.x - duo_assets["whale_rig"].location.x,
                duo_assets["step_rig"].location.y - duo_assets["whale_rig"].location.y,
            )
            above_bench = min(min(p.z for p in sv), min(p.z for p in wv)) - BENCH_Z
            step_bones = duo_assets["step_rig"].pose.bones
            follow_pitch, follow_bank = _whale_body_attitude(frame - 2)
            ride_step_pitch_values.append(float(step_bones["Body"].rotation_euler.x))
            ride_step_bank_values.append(float(step_bones["Body"].rotation_euler.z))
            ride_bank_follow_errors.append(float(step_bones["Body"].rotation_euler.z) - follow_bank)
            ride_foot_kick_separations.append(abs(step_bones["Foot_L"].rotation_euler.x - step_bones["Foot_R"].rotation_euler.x))
            ride_vertical_gaps.append(vertical_gap)
            ride_surface_gaps.append(surface_gap)
            ride_center_distances.append(center_distance)
            ride_hat_overlaps += hat_overlap
            ride_min_above_bench = min(ride_min_above_bench, above_bench)
            _assert(-0.002 <= vertical_gap <= 0.016, f"f{frame} saddle vertical gap {vertical_gap:.6f}m outside [-0.002,0.016]")
            _assert(0.001 <= surface_gap <= 0.014, f"f{frame} saddle surface gap {surface_gap:.6f}m outside [0.001,0.014]")
            _assert(hat_overlap == 0, f"f{frame} Step penetrates whale hat: {hat_overlap} triangle pairs")
            _assert(center_distance <= 0.120, f"f{frame} rider center distance {center_distance:.6f}m > 0.120m")
            _assert(above_bench > 0.010, f"f{frame} rider not above bench+1cm: {above_bench:.6f}m")
    _assert(total_overlap_pairs == 0, f"Act 2 hero mesh penetration: {total_overlap_pairs} intersecting triangle pairs; first events {overlap_events[:12]}")
    _assert(ride_overlap_pairs == 0, f"Ride hero mesh penetration: {ride_overlap_pairs} intersecting triangle pairs")
    _assert(ride_hat_overlaps == 0, "Act 2 rider hat penetration is not zero")
    _assert(max(abs(v) for v in ride_bank_follow_errors) <= 0.060, "Rider banking does not follow whale with two-frame lag")
    _assert(max(ride_foot_kick_separations) >= 0.150, "Rider alternating foot kick missing")

    # f392 是轻跃最高点；骑乘姿态的前倾、外八脚与两帧惯性跟随在整段保持。
    scene.frame_set(392)
    bpy.context.view_layer.update()
    jump_apex_z = float(duo_assets["step_rig"].location.z)
    _assert(jump_apex_z >= SPEC.HANDOFF_F360["step_pos"][2] + 0.200, f"f392 jump apex too low: {jump_apex_z:.6f}m")
    for frame in (404, 412, 424, 436, 468, 500, 520, 528, 556):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        step_bones = duo_assets["step_rig"].pose.bones
        if 425 <= frame <= 508:
            _assert(0.020 <= step_bones["Body"].rotation_euler.x <= 0.320, f"f{frame} riding Body forward lean missing")
        _assert(0.320 <= step_bones["Foot_L"].rotation_euler.z <= 0.380, f"f{frame} Foot_L not outward")
        _assert(-0.380 <= step_bones["Foot_R"].rotation_euler.z <= -0.320, f"f{frame} Foot_R not outward")
    scene.frame_set(404)
    bpy.context.view_layer.update()
    surprise_pitch = float(duo_assets["step_rig"].pose.bones["Body"].rotation_euler.x)
    scene.frame_set(424)
    bpy.context.view_layer.update()
    _assert(surprise_pitch + 0.10 <= float(duo_assets["step_rig"].pose.bones["Body"].rotation_euler.x), "Takeoff surprise lean missing")
    scene.frame_set(528)
    bpy.context.view_layer.update()
    _assert(duo_assets["step_rig"].pose.bones["Head"].rotation_euler.y >= 0.50, "f528 rider does not look back at whale")

    # 关键果冻节拍：落座、嵌标与落地都保持真实软糯缓冲。
    step_q_beats = {
        388: 0.88, 392: 1.0, 404: 0.89, 407: 1.06, 410: 0.98, 412: 1.00,
        528: 0.90, 532: 1.10, 536: 0.96, 540: 1.00,
        584: 0.88, 590: 1.06, 594: 0.98, 598: 1.00,
    }
    whale_q_beats = {
        404: 1.00, 406: 0.92, 408: 1.03, 412: 1.00,
        528: 0.90, 532: 1.10, 536: 0.96, 540: 1.00,
    }
    for frame, sy in step_q_beats.items():
        _assert_q_scale(scene, duo_assets["step_rig"], "Body", frame, sy)
    for frame, sy in whale_q_beats.items():
        _assert_q_scale(scene, duo_assets["whale_rig"], "Body", frame, sy)

    # 金勾贴身不穿腹：抱持段保持 2–6mm 净距，离手后只要求零相交。
    handoff_offset = _gold_handoff_offset(scene, duo_assets, stage_assets)
    palm_errors = []
    gold_body_gaps = []
    gold_body_overlaps = 0
    for frame in range(361, 528):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        gold_v, gold_f, _ = _mesh_data(("GoldCheck_EightPetalBody",))
        step_v, step_f, _ = _mesh_data(("Step_Body",))
        overlap_pairs = len(BVHTree.FromPolygons(gold_v, gold_f).overlap(BVHTree.FromPolygons(step_v, step_f)))
        gold_body_overlaps += overlap_pairs
        _assert(overlap_pairs == 0, f"f{frame} GoldCheck penetrates Step_Body: {overlap_pairs} triangle pairs")
        if frame <= 508:
            gap = _gold_back_surface_gap(duo_assets["step_rig"])
            gold_body_gaps.append(gap)
            _assert(0.002 <= gap <= 0.025, f"f{frame} GoldCheck back gap {gap:.6f}m outside [0.002,0.025]")
        if frame in (362, 366, 372, 388, 404, 436, 468, 500):
            step = duo_assets["step_rig"]
            expected = _palm_midpoint(step) + _body_local_to_world(handoff_offset, step)
            error = (stage_assets["objects"]["gold_check"].location - expected).length
            palm_errors.append(error)
            _assert(error <= 0.020, f"f{frame} gold palm attachment error {error:.9f}m")
    _assert(gold_body_overlaps == 0, "GoldCheck/Step_Body triangle intersection is not zero")
    max_gold_gap_delta = max(abs(b - a) for a, b in zip(gold_body_gaps[:-1], gold_body_gaps[1:]))
    _assert(max_gold_gap_delta <= 0.0025, f"GoldCheck belly gap transition too abrupt: {max_gold_gap_delta:.6f}m/frame")

    # f529 起金勾锁在树顶并藏入树冠，团子空手落地、自由欢呼贴贴。
    for frame in range(529, 721):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        gold = stage_assets["objects"]["gold_check"]
        _assert(gold.hide_render and gold.hide_viewport, f"f{frame} GoldCheck should be hidden inside TreeCrown")
        _assert((gold.location - Vector(GOLD_CLICK)).length <= 1.0e-6, f"f{frame} GoldCheck left the treetop socket")

    # 新 HeroTree 有 8.9 万面：BVH 只建一次，仅在 5 个关键帧做快速相交测试。
    tree_bough_names = ("HeroTree_BoughsDeep", "HeroTree_BoughsMid", "HeroTree_BoughsTip")
    tree_v, tree_f, _ = _mesh_data(tree_bough_names)
    tree_bvh = BVHTree.FromPolygons(tree_v, tree_f)
    tree_overlap_pairs = 0
    tree_overlap_events = []
    for frame in (515, 520, 524, 528, 536):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        whale_v, whale_f, _ = _mesh_data(("DS_Body",) + WHALE_HAT_SOLIDS)
        frame_overlap = len(BVHTree.FromPolygons(whale_v, whale_f).overlap(tree_bvh))
        tree_overlap_pairs += frame_overlap
        if frame_overlap:
            tree_overlap_events.append((frame, frame_overlap))
    _assert(tree_overlap_pairs == 0, f"Treetop hover intersects HeroTree boughs: {tree_overlap_pairs} triangle pairs; events {tree_overlap_events}")

    # f361 严格继承 f360；f362 起丝带平滑抬到鲸鱼帽尖之上。
    ribbon_root = stage_assets["objects"]["reset_ribbon"]
    ribbon_meshes = tuple(obj.name for obj in _iter_hierarchy(ribbon_root) if obj.type == "MESH")
    ribbon_clearances = []
    for frame in range(366, 381):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        ribbon_v, _ribbon_f, _ = _mesh_data(ribbon_meshes)
        step_head_v, _step_f, _ = _mesh_data(("Step_Body",))
        whale_head_v, _whale_f, _ = _mesh_data(WHALE_HAT_SOLIDS)
        clearance = min(p.z for p in ribbon_v) - max(max(p.z for p in step_head_v), max(p.z for p in whale_head_v))
        ribbon_clearances.append(clearance)
        _assert(clearance > 0.0, f"f{frame} RESET ribbon is not above both heads: {clearance:.6f}m")

    scene.frame_set(519)
    bpy.context.view_layer.update()
    _assert(abs(_node_value(duo_assets, "whale_aura") - 0.80) <= 1.0e-6, "f519 whale aura != 0.80")

    scene.frame_set(527)
    bpy.context.view_layer.update()
    _assert((stage_assets["objects"]["gold_check"].location - Vector(GOLD_CLICK)).length > 0.001, "f527 gold clicked one frame too early")

    # f528 咔哒入槽、常驻树冠、96 星尘与全树暖光。
    scene.frame_set(528)
    bpy.context.view_layer.update()
    gold = stage_assets["objects"]["gold_check"]
    click_error = (gold.location - Vector(GOLD_CLICK)).length
    _assert(click_error <= 0.005, f"f528 gold click error {click_error:.9f}m")
    _assert(not gold.hide_render and not gold.hide_viewport, "f528 GoldCheck hidden before click")
    _assert(_node_value(stage_assets, "crown_alpha") == 1.0, "f528 crown alpha != 1")
    _assert(not stage_assets["objects"]["tree_crown"].hide_render, "f528 crown hidden")
    _assert(_node_value(stage_assets, "tree_power") >= 1.299, "f528 tree power != 1.30")
    _assert(len(stage_assets["stardust"]) == 96, "stardust count != 96")
    star_distances = [(obj.matrix_world.translation - Vector(GOLD_CLICK)).length for obj in stage_assets["stardust"]]
    _assert(min(star_distances) >= 0.02 and max(star_distances) >= 0.12, "f528 stardust did not burst from socket")

    # f548 晶体已优雅升至终幕位；f700 保持终幕位。
    scene.frame_set(548)
    bpy.context.view_layer.update()
    _assert(not stage_assets["objects"]["step5_cube"].hide_render, "f548 crystal hidden")
    _assert((stage_assets["objects"]["step5_cube"].location - Vector(SPEC.PROPS["step5_cube"]["finale_pos"])).length <= 1.0e-6, "f548 crystal not at finale")
    scene.frame_set(568)
    bpy.context.view_layer.update()
    _assert(not stage_assets["objects"]["step5_cube"].hide_render, "f568 crystal hidden")
    _assert(stage_assets["objects"]["step5_cube"].location.z >= SPEC.PROPS["step5_cube"]["start_pos"][2] + 0.05, "f568 crystal has not risen")

    # 落桌不砸饼，且 f584 起所有帧最低点都不穿桌。
    ground_min = float("inf")
    ground_frame = -1
    ground_object = ""
    for frame in range(584, 721):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        for name in STEP_SOLIDS:
            object_min = _world_min_z((name,))
            if object_min < ground_min:
                ground_min = object_min
                ground_frame = frame
                ground_object = name
    _assert(ground_min >= BENCH_Z - 0.006, f"grounded Step min_z {ground_min:.6f} at f{ground_frame} {ground_object} < {BENCH_Z - 0.006:.6f}")
    scene.frame_set(584)
    bpy.context.view_layer.update()
    _assert((duo_assets["step_rig"].location - Vector(STEP_FINALE)).length <= 1.0e-6, "f584 Step not at finale mark")
    _assert(stage_assets["objects"]["gold_check"].hide_render, "f584 GoldCheck should stay hidden at treetop")
    _assert((stage_assets["objects"]["gold_check"].location - Vector(GOLD_CLICK)).length <= 1.0e-6, "f584 GoldCheck left treetop socket")
    _assert(_node_value(duo_assets, "step_expr") == 2.0, "f584 Step expression != happy_cry")
    _assert(min(bpy.data.objects["Step_Tear_L"].scale) >= 0.99, "f584 Tear_L not fully popped")

    # f612 温柔贴贴：新宽鱼中心距约 0.227m、零穿模、脸颊净距 2–10mm。
    scene.frame_set(612)
    bpy.context.view_layer.update()
    _assert(_node_value(duo_assets, "step_expr") == 4.0, "f612 Step expression != cozy_nuzzle")
    _assert(_node_value(duo_assets, "whale_expr") == 2.0, "f612 Whale expression != happy_nuzzle")
    center_distance = math.hypot(
        duo_assets["whale_rig"].location.x - duo_assets["step_rig"].location.x,
        duo_assets["whale_rig"].location.y - duo_assets["step_rig"].location.y,
    )
    _assert(0.220 - 1.0e-6 <= center_distance <= 0.235, f"f612 center distance {center_distance:.6f} outside 0.220..0.235m")
    sv, sf, _ = _mesh_data(STEP_SOLIDS)
    wv, wf, _ = _mesh_data(WHALE_SOLIDS)
    overlap = BVHTree.FromPolygons(sv, sf).overlap(BVHTree.FromPolygons(wv, wf))
    _assert(len(overlap) == 0, f"f612 nuzzle mesh penetration: {len(overlap)} intersecting triangle pairs")
    cheek_distance = _mesh_surface_distance(sv, sf, wv, wf)
    _assert(0.002 <= cheek_distance <= 0.010, f"f612 cheeks not gently touching: surface gap {cheek_distance:.6f}m")

    # 终幕双主角严格 44 帧呼吸，偶尔眨眼。
    for frame in range(637, 721):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        expected = 1.0 + 0.025 * math.sin(TAU * (frame - 637) / 44.0)
        _assert(abs(duo_assets["step_rig"].pose.bones["Body"].scale.y - expected) <= 1.0e-6, f"f{frame} Step finale breath mismatch")
        _assert(abs(duo_assets["whale_rig"].pose.bones["Body"].scale.y - expected) <= 1.0e-6, f"f{frame} Whale finale breath mismatch")
    scene.frame_set(678)
    bpy.context.view_layer.update()
    _assert(_node_value(duo_assets, "step_blink") == 1.0, "f678 natural blink missing")
    scene.frame_set(682)
    bpy.context.view_layer.update()
    _assert(_node_value(duo_assets, "whale_blink") == 1.0, "f682 whale natural blink missing")

    scene.frame_set(644)
    bpy.context.view_layer.update()
    _assert(not stage_assets["objects"]["title_group"].hide_render, "f644 title hidden")
    _assert(_node_value(stage_assets, "title_alpha") >= 0.10, "f644 title reveal missing")

    scene.frame_set(700)
    bpy.context.view_layer.update()
    _assert(not stage_assets["objects"]["title_group"].hide_render, "f700 title hidden")
    _assert(_node_value(stage_assets, "title_alpha") >= 0.999, "f700 title alpha != 1")
    _assert(not stage_assets["objects"]["step5_cube"].hide_render, "f700 crystal hidden")
    _assert((stage_assets["objects"]["step5_cube"].location - Vector(SPEC.PROPS["step5_cube"]["finale_pos"])).length <= 1.0e-6, "f700 cube not at finale")

    scene.frame_set(720)
    bpy.context.view_layer.update()
    _assert(_node_value(stage_assets, "title_alpha") >= 0.999, "f720 title alpha != 1")
    _assert(_node_value(stage_assets, "cube_alpha") >= 0.999, "f720 cube alpha != 1")
    _assert(_node_value(stage_assets, "meter_fill") >= 0.999 and _node_value(stage_assets, "meter_hue") >= 0.999, "f720 meter not full green")

    return {
        "status": "PASS",
        "act1_mode": act1_mode,
        "new_keyframe_points": len(new_keys),
        "new_keyframe_range": [min(k[3] for k in new_keys), max(k[3] for k in new_keys)],
        "out_of_range_keyframes": len(bad_keys),
        "nan_inf_keyframes": 0,
        "f360_f361_max_jump": handoff_jump,
        "body_scale_y_range_m": [min(sy_values["step"] + sy_values["whale"]), max(sy_values["step"] + sy_values["whale"])],
        "max_body_scale_delta_per_frame": max_sy_delta,
        "max_tail_delta_per_frame_rad": max_tail_delta,
        "whale_pitch_range_rad": [min(whale_pitch_values), max(whale_pitch_values)],
        "whale_bank_range_rad": [min(whale_bank_values), max(whale_bank_values)],
        "whale_tailbase_x_range_rad": [min(tail_base_x_values), max(tail_base_x_values)],
        "whale_tailfluke_x_range_rad": [min(tail_fluke_x_values), max(tail_fluke_x_values)],
        "whale_tail_steer_z_range_rad": [min(tail_steer_z_values), max(tail_steer_z_values)],
        "act2_intersecting_triangle_pairs_total": total_overlap_pairs,
        "ride_intersecting_triangle_pairs": ride_overlap_pairs,
        "ride_saddle_vertical_gap_range_m": [min(ride_vertical_gaps), max(ride_vertical_gaps)],
        "ride_saddle_surface_gap_range_m": [min(ride_surface_gaps), max(ride_surface_gaps)],
        "ride_step_follow_pitch_range_rad": [min(ride_step_pitch_values), max(ride_step_pitch_values)],
        "ride_step_follow_bank_range_rad": [min(ride_step_bank_values), max(ride_step_bank_values)],
        "ride_step_bank_follow_error_range_rad": [min(ride_bank_follow_errors), max(ride_bank_follow_errors)],
        "ride_step_follow_delay_frames": 2,
        "ride_foot_kick_max_separation_rad": max(ride_foot_kick_separations),
        "ride_center_distance_range_m": [min(ride_center_distances), max(ride_center_distances)],
        "ride_min_above_bench_m": ride_min_above_bench,
        "ride_hat_intersecting_triangle_pairs": ride_hat_overlaps,
        "f392_jump_apex_z_m": jump_apex_z,
        "max_gold_palm_attachment_error_m": max(palm_errors),
        "gold_body_back_gap_range_m": [min(gold_body_gaps), max(gold_body_gaps)],
        "gold_body_max_gap_delta_per_frame_m": max_gold_gap_delta,
        "gold_body_intersecting_triangle_pairs": gold_body_overlaps,
        "gold_locked_at_treetop_f529_f720": True,
        "treetop_hover_offset_m": [-0.08, -0.10],
        "treetop_hover_keyframes_tested": [515, 520, 524, 528, 536],
        "treetop_hover_bough_intersecting_triangle_pairs": tree_overlap_pairs,
        "reset_ribbon_head_clearance_range_m": [min(ribbon_clearances), max(ribbon_clearances)],
        "f528_gold_click_error_m": click_error,
        "f528_stardust_count": len(stage_assets["stardust"]),
        "f584_f720_step_min_z_m": ground_min,
        "f612_center_distance_m": center_distance,
        "f612_intersecting_triangle_pairs": len(overlap),
        "f612_cheek_surface_gap_m": cheek_distance,
        "f700_title_visible": True,
        "render_calls": summary["render_calls"],
    }


if __name__ == "__main__":
    try:
        report = _self_test()
        print("ACT2_SELFTEST_OK " + json.dumps(report, ensure_ascii=False, sort_keys=True))
    except Exception as exc:
        print("ACT2_SELFTEST_FAIL " + repr(exc))
        raise
