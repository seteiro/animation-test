#!/usr/bin/env python3
"""CLOCK-DIRECTOR-06 — 独立纯 CPU 硬审计器 (0 FAIL 退出 0)。

用法 (两种等价方式):
    python3 tools/contact_audit.py --blend clocktower_heart.blend --report output/audit_report.json
    /Applications/Blender.app/Contents/MacOS/Blender -b clocktower_heart.blend \
        -P tools/contact_audit.py -- --report output/audit_report.json

审计覆盖 (全部为硬契约, 任一 FAIL → 退出码 1):
    C1 全局格式  1920x1080 / 24fps / f1..f720 / 零 FONT / 零 Driver / 零 NaN (+ Standard 视图 + CPU 合成器)
    C2 机器人    f84 站姿贴 Z=0 / f684 Act 4 坐姿贴 Z=0 / f684 落座于 act4_rest_pos
    C3 齿轮      9 颗契约齿轮位置对齐 / f84 转动 / f288 停转 / f576 重启
    C4 城区灯光  4 城区 f84 亮 → f288 熄 → f684 重燃
    C5 金色心脏  f576 精准锁入 (0.0, 1.28, 0.86) 且在旋转
    C6 关键帧    6 张 QA 关键帧主体 NDC 全部在视野内 + 相机无穿墙
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(os.path.dirname(_HERE), "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

_prev_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    import film_spec as FS  # noqa: E402
finally:
    sys.dont_write_bytecode = _prev_bytecode

try:
    import bpy
    import numpy as np
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
except ImportError:  # 允许在系统 python 下做 py_compile / 转发启动
    bpy = None
    np = None
    world_to_camera_view = None
    Vector = None


# ===========================================================================
# 契约常量
# ===========================================================================
F0, F1 = int(FS.FRAME_START), int(FS.FRAME_END)
QA_FRAMES = [int(f) for f in FS.QA_KEYFRAMES]
GEAR_LIST = FS.GEARS_CONTRACT["gears"]
SOCKET = tuple(FS.GEARS_CONTRACT["hero_socket_xyz"])
REST_POS = tuple(FS.ROBOT_CONTRACT["act4_rest_pos"])
ACT1_POS = tuple(FS.ROBOT_CONTRACT["act1_stand_pos"])
OMEGA0 = 0.45                      # rad/s (acting_and_fx 冻结节奏)
N_DISTRICTS = int(FS.CITY_CONTRACT["districts"])

# 塔内自由空间 (与 mod_clocktower_gears 几何一致)
TOWER_X, TOWER_Y0, TOWER_Z0, TOWER_Z1 = 4.4, -5.5, -6.0, 9.0
WALL_Y = float(FS.STAGE_CONTRACT["clock_wall_y"])

# 视为「墙」的遮挡物 (相机 → 主体视线若先撞上它们即判穿墙)
ARCH_OBJS = frozenset((
    "Tower_Stone_Walls", "Tower_Gothic_Arch", "Tower_Timber_Frames", "Tower_Catwalk_Deck",
    "Tower_Deck_Support", "Tower_Blind_Arches", "Tower_Clock_Molding", "Tower_Railing",
    "Tower_Abyss_Beams", "Frame_Fine_Movement", "Frame_Giant_Posts",
))

# 每张 QA 关键帧必须落在视野内的主体
SUBJECTS = {
    84:  ("Robot_ChestAnchor", "Head_Shell"),
    198: ("Hero_Pinion_Shaft", "Head_Shell"),
    288: ("Head_Shell",),
    432: ("Head_Shell", "Hero_HeartGear"),
    576: ("Hero_HeartGear",),
    684: ("Head_Shell", "Robot_ChestAnchor"),
}

NDC_LO, NDC_HI = 0.0, 1.0
Z_TOL = 0.006                      # 贴地容差 (m)


# ===========================================================================
# 报告器
# ===========================================================================
class Report:
    def __init__(self, blend_path: str):
        self.blend = blend_path
        self.checks = []

    def add(self, cid: str, group: str, title: str, status: str, detail: str = "") -> None:
        self.checks.append({"id": cid, "group": group, "title": title, "status": status, "detail": detail})
        tag = {"PASS": "PASS", "FAIL": "FAIL", "WARN": "WARN"}[status]
        print(f"[audit] {tag:4s} {cid:6s} {title}" + (f"  —  {detail}" if detail else ""), flush=True)

    def ok(self, cid, group, title, cond, detail_ok="", detail_bad="") -> bool:
        self.add(cid, group, title, "PASS" if cond else "FAIL", detail_ok if cond else detail_bad)
        return bool(cond)

    def summary(self) -> dict:
        n = {"PASS": 0, "FAIL": 0, "WARN": 0}
        for c in self.checks:
            n[c["status"]] += 1
        return {"total": len(self.checks), "pass": n["PASS"], "fail": n["FAIL"], "warn": n["WARN"]}

    def to_json(self) -> dict:
        return {
            "tool": "contact_audit.py",
            "task": "CLOCK-DIRECTOR-06",
            "blend": self.blend,
            "blender": bpy.app.version_string if bpy is not None else None,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "contract": {
                "resolution": [FS.WIDTH, FS.HEIGHT], "fps": FS.FPS,
                "frames": [F0, F1], "qa_keyframes": QA_FRAMES,
                "hero_socket_xyz": list(SOCKET),
            },
            "summary": self.summary(),
            "checks": self.checks,
        }


# ===========================================================================
# 通用工具
# ===========================================================================
def _frame(scene, f: int):
    scene.frame_set(int(f))
    bpy.context.view_layer.update()


def _count_drivers() -> int:
    total = 0
    for name in ("objects", "materials", "node_groups", "worlds", "lights", "cameras", "meshes",
                 "scenes", "collections", "images", "shape_keys", "armatures", "curves", "textures",
                 "actions", "linestyles", "palettes", "particles", "brushes"):
        pool = getattr(bpy.data, name, None)
        if pool is None:
            continue
        for idb in pool:
            ad = getattr(idb, "animation_data", None)
            if ad is not None:
                total += len(ad.drivers)
    return total


def _count_fonts() -> list:
    return [o.name for o in bpy.data.objects if o.type == "FONT"]


def _nan_report():
    """返回 (坏物体名列表, 坏关键帧描述列表)。"""
    bad_objs, bad_keys = [], []
    for ob in bpy.data.objects:
        mw = ob.matrix_world
        if any(not math.isfinite(c) for row in mw for c in row):
            bad_objs.append(ob.name + " (matrix)")
            continue
        if ob.type != "MESH" or ob.data is None:
            continue
        n = len(ob.data.vertices)
        if n == 0:
            continue
        co = np.empty(n * 3, dtype=np.float32)
        ob.data.vertices.foreach_get("co", co)
        if not np.isfinite(co).all():
            bad_objs.append(ob.name + " (verts)")
    for pool in (bpy.data.objects, bpy.data.lights, bpy.data.cameras, bpy.data.worlds,
                 bpy.data.materials, bpy.data.node_groups):
        for idb in pool:
            ad = getattr(idb, "animation_data", None)
            if not ad or not ad.action:
                continue
            act = ad.action
            fcs = []
            if hasattr(act, "layers") and act.layers:
                for layer in act.layers:
                    for strip in layer.strips:
                        cb = strip.channelbag(ad.action_slot) if hasattr(strip, "channelbag") else None
                        if cb:
                            fcs.extend(cb.fcurves)
            else:
                fcs = list(getattr(act, "fcurves", []))
            for fc in fcs:
                for kp in fc.keyframe_points:
                    if not (math.isfinite(kp.co[0]) and math.isfinite(kp.co[1])):
                        bad_keys.append(f"{idb.name}/{fc.data_path}[{fc.array_index}]")
                        break
    return bad_objs, bad_keys


def _robot_meshes():
    coll = bpy.data.collections.get("ClockRobot")
    if coll is None:
        return []
    return [o for o in coll.objects if o.type == "MESH" and not o.name.endswith("_Ink")]


def _min_z(objs) -> float:
    """机器人全部部件的世界最低点 (float64, 规避 float32 溢出 / 下溢警告)。"""
    best = float("inf")
    for ob in objs:
        n = len(ob.data.vertices)
        if n == 0:
            continue
        co = np.empty(n * 3, dtype=np.float32)
        ob.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(np.float64)
        mw = np.array(ob.matrix_world, dtype=np.float64)
        with np.errstate(all="ignore"):
            z = co @ mw[2, :3] + mw[2, 3]
        if not np.isfinite(z).all():
            raise ValueError(f"{ob.name} 世界 Z 含非有限值")
        best = min(best, float(z.min()))
    return best


def _world_center(ob):
    if ob.type != "MESH" or ob.data is None or len(ob.data.vertices) == 0:
        return ob.matrix_world.translation.copy()
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    c = Vector((0.0, 0.0, 0.0))
    for p in pts:
        c += p
    return c / len(pts)


def _rot_y(ob) -> float:
    return float(ob.rotation_euler.y)


# ===========================================================================
# C1 全局格式
# ===========================================================================
def check_c1(scene, rep: Report) -> None:
    g = "C1"
    r = scene.render
    rep.ok("C1.1", g, "分辨率 1920x1080 @100%",
           r.resolution_x == FS.WIDTH and r.resolution_y == FS.HEIGHT and r.resolution_percentage == 100,
           f"{r.resolution_x}x{r.resolution_y} @{r.resolution_percentage}%",
           f"{r.resolution_x}x{r.resolution_y} @{r.resolution_percentage}% != {FS.WIDTH}x{FS.HEIGHT} @100%")
    rep.ok("C1.2", g, "帧率 24 fps", abs(r.fps / max(r.fps_base, 1e-9) - FS.FPS) < 1e-6,
           f"{r.fps}/{r.fps_base}", f"{r.fps}/{r.fps_base} != {FS.FPS}")
    rep.ok("C1.3", g, "帧范围 1..720",
           scene.frame_start == F0 and scene.frame_end == F1,
           f"f{scene.frame_start}..f{scene.frame_end}", f"f{scene.frame_start}..f{scene.frame_end} != f{F0}..f{F1}")

    fonts = _count_fonts()
    rep.ok("C1.4", g, "零 FONT 物体", len(fonts) == 0, "0 个", f"{len(fonts)} 个: {fonts[:5]}")

    nd = _count_drivers()
    rep.ok("C1.5", g, "零 Driver", nd == 0, "0 个", f"{nd} 个 Driver")

    bad_objs, bad_keys = _nan_report()
    rep.ok("C1.6", g, "零 NaN / Inf (物体矩阵 / 顶点 / 关键帧)",
           not bad_objs and not bad_keys,
           "全部有限", f"物体 {bad_objs[:5]} 关键帧 {bad_keys[:5]}")

    vs = scene.view_settings
    rep.ok("C1.7", g, "视图变换 Standard (赛璐璐冷蓝/暖金反差)",
           vs.view_transform == "Standard", vs.view_transform, f"{vs.view_transform} != Standard")
    if hasattr(r, "compositor_device"):
        rep.ok("C1.8", g, "合成器锁定 CPU", r.compositor_device == "CPU",
               r.compositor_device, f"{r.compositor_device} != CPU")

    cam = scene.camera
    rep.ok("C1.9", g, "场景相机 = HeroCam",
           cam is not None and cam.name == "HeroCam",
           cam.name if cam else "None", f"{cam.name if cam else None} != HeroCam")


# ===========================================================================
# C2 机器人贴 Z=0
# ===========================================================================
def check_c2(scene, rep: Report) -> None:
    g = "C2"
    meshes = _robot_meshes()
    rep.ok("C2.0", g, "ClockRobot 网格可定位", len(meshes) > 0, f"{len(meshes)} 个部件", "未找到 ClockRobot 集合")
    if not meshes:
        return
    rig = bpy.data.objects.get("ClockRobot_Rig") or next(
        (o for o in bpy.data.objects if o.type == "ARMATURE"), None)

    _frame(scene, 84)
    z84 = _min_z(meshes)
    rep.ok("C2.1", g, "f84 站姿最低点贴 Z=0", abs(z84) <= Z_TOL, f"min_z = {z84:+.5f} m",
           f"min_z = {z84:+.5f} m (容差 ±{Z_TOL})")
    if rig is not None and "Root" in rig.pose.bones:
        p = rig.matrix_world @ rig.pose.bones["Root"].matrix.translation
        d = math.hypot(p.x - ACT1_POS[0], p.y - ACT1_POS[1])
        rep.ok("C2.2", g, "f84 站位 ≈ act1_stand_pos", d <= 0.15,
               f"root = ({p.x:.3f}, {p.y:.3f}, {p.z:.3f}), 偏差 {d:.3f} m",
               f"root = ({p.x:.3f}, {p.y:.3f}) 偏离 {d:.3f} m > 0.15")

    _frame(scene, 684)
    z684 = _min_z(meshes)
    rep.ok("C2.3", g, "f684 Act 4 坐姿最低点贴 Z=0", abs(z684) <= Z_TOL, f"min_z = {z684:+.5f} m",
           f"min_z = {z684:+.5f} m (容差 ±{Z_TOL})")
    if rig is not None and "Root" in rig.pose.bones:
        p = rig.matrix_world @ rig.pose.bones["Root"].matrix.translation
        d = math.hypot(p.x - REST_POS[0], p.y - REST_POS[1])
        rep.ok("C2.4", g, "f684 落座于 act4_rest_pos", d <= 0.02,
               f"root = ({p.x:.3f}, {p.y:.3f}, {p.z:.3f}), 偏差 {d:.4f} m",
               f"root = ({p.x:.3f}, {p.y:.3f}) 偏离 {d:.4f} m > 0.02")


# ===========================================================================
# C3 齿轮组
# ===========================================================================
def check_c3(scene, rep: Report) -> None:
    g = "C3"
    gears = {}
    for spec in GEAR_LIST:
        ob = bpy.data.objects.get(spec["name"])
        if ob is None:
            rep.add(f"C3.1.{spec['name']}", g, f"齿轮 {spec['name']} 存在", "FAIL", "缺失")
            continue
        gears[spec["name"]] = ob
    rep.ok("C3.1", g, "9 颗契约齿轮全部存在", len(gears) == 9, f"{len(gears)} / 9", f"仅 {len(gears)} / 9")
    if len(gears) != 9:
        return

    worst = 0.0
    for spec in GEAR_LIST:
        ob = gears[spec["name"]]
        d = (Vector(ob.location) - Vector((spec["x"], spec["y"], spec["z"]))).length
        worst = max(worst, d)
    rep.ok("C3.2", g, "齿轮位置对齐 GEARS_CONTRACT", worst < 1e-3, f"最大偏差 {worst * 1000:.4f} mm",
           f"最大偏差 {worst * 1000:.4f} mm >= 1 mm")

    meta_ok = all(int(gears[s["name"]].get("teeth", -1)) == s["teeth"]
                  and abs(float(gears[s["name"]].get("module", -1.0)) - s["module"]) < 1e-9
                  for s in GEAR_LIST)
    rep.ok("C3.3", g, "齿数 / 模数属性与契约一致", meta_ok, "9/9 一致", "存在不一致")

    # f84 转动 (逐帧角速度 = dir * ratio * OMEGA0 / fps)
    step = OMEGA0 / FS.FPS
    rot = {}
    for f in (83, 84, 204, 287, 288, 575, 576):
        _frame(scene, f)
        rot[f] = {n: _rot_y(o) for n, o in gears.items()}

    worst_ratio = 0.0
    for spec in GEAR_LIST:
        n = spec["name"]
        d = (rot[84][n] - rot[83][n]) / step
        worst_ratio = max(worst_ratio, abs(d - spec["dir"] * spec["ratio"]))
    rep.ok("C3.4", g, "f84 全组按契约齿比转动", worst_ratio < 1e-4,
           f"最大齿比误差 {worst_ratio:.2e}", f"最大齿比误差 {worst_ratio:.2e} >= 1e-4")

    moving = sum(1 for n in gears if abs(rot[84][n] - rot[83][n]) > 1e-7)
    rep.ok("C3.5", g, "f84 9 颗齿轮均在转动", moving == 9, f"{moving} / 9", f"仅 {moving} / 9 在转动")

    stopped = sum(1 for n in gears if abs(rot[288][n] - rot[287][n]) < 1e-6 and abs(rot[288][n] - rot[204][n]) < 1e-6)
    rep.ok("C3.6", g, "f288 全组停转 (且自 f204 卡死)", stopped == 9, f"{stopped} / 9", f"仅 {stopped} / 9 停转")

    restarted = sum(1 for n in gears if n != "Gear_HeroPinion" and abs(rot[576][n] - rot[575][n]) > 1e-6)
    rep.ok("C3.7", g, "f576 齿轮组重启 (小齿轮已被心脏齿轮取代)", restarted == 8, f"{restarted} / 8",
           f"仅 {restarted} / 8 重启")


# ===========================================================================
# C4 城区灯光
# ===========================================================================
def check_c4(scene, rep: Report) -> None:
    g = "C4"
    vals = {}
    for f in (84, 288, 684):
        _frame(scene, f)
        vals[f] = []
        for i in range(N_DISTRICTS):
            mat = bpy.data.materials.get(f"City_District_{i}")
            if mat is None or mat.node_tree is None:
                vals[f].append(None)
                continue
            node = mat.node_tree.nodes.get(f"district_power_{i}")
            vals[f].append(float(node.outputs[0].default_value) if node is not None else None)

    ok_exist = all(v is not None for f in vals for v in vals[f])
    rep.ok("C4.1", g, "4 个城区灯光功率节点可定位", ok_exist,
           f"{N_DISTRICTS} 个城区", "缺失 City_District_* / district_power_* 节点")
    if not ok_exist:
        return

    rep.ok("C4.2", g, "f84 四城区全部点亮 (power ≈ 1.0)",
           all(abs(v - 1.0) < 1e-4 for v in vals[84]),
           ", ".join(f"{v:.3f}" for v in vals[84]),
           ", ".join(f"{v:.3f}" for v in vals[84]) + " != 1.0")
    rep.ok("C4.3", g, "f288 四城区全部熄灭 (power ≤ 0.05)",
           all(v <= 0.05 for v in vals[288]),
           ", ".join(f"{v:.3f}" for v in vals[288]),
           ", ".join(f"{v:.3f}" for v in vals[288]) + " > 0.05")
    rep.ok("C4.4", g, "f684 四城区全部重燃 (power ≥ 1.2)",
           all(v >= 1.2 for v in vals[684]),
           ", ".join(f"{v:.3f}" for v in vals[684]),
           ", ".join(f"{v:.3f}" for v in vals[684]) + " < 1.2")


# ===========================================================================
# C5 金色心脏
# ===========================================================================
def check_c5(scene, rep: Report) -> None:
    g = "C5"
    hg = bpy.data.objects.get("Hero_HeartGear")
    rep.ok("C5.0", g, "Hero_HeartGear 存在", hg is not None, hg.name if hg else "", "缺失")
    if hg is None:
        return

    _frame(scene, 576)
    p = hg.matrix_world.translation.copy()
    d = (p - Vector(SOCKET)).length
    rep.ok("C5.1", g, "f576 心脏精准锁入 (0.0, 1.28, 0.86)", d < 1e-4,
           f"({p.x:.5f}, {p.y:.5f}, {p.z:.5f}) 偏差 {d * 1000:.4f} mm",
           f"({p.x:.5f}, {p.y:.5f}, {p.z:.5f}) 偏差 {d * 1000:.4f} mm >= 0.1 mm")

    _frame(scene, 575)
    r575 = hg.matrix_world.to_euler("XYZ").y
    _frame(scene, 576)
    r576 = hg.matrix_world.to_euler("XYZ").y
    rep.ok("C5.2", g, "f576 心脏随齿轮组旋转", abs(r576 - r575) > 1e-5,
           f"Δrot_y = {r576 - r575:+.6f} rad", "f575→f576 未旋转")

    worst = 0.0
    for f in (560, 600, 700, 720):
        _frame(scene, f)
        worst = max(worst, (hg.matrix_world.translation - Vector(SOCKET)).length)
    rep.ok("C5.3", g, "f560..f720 心脏始终锁在轴心", worst < 1e-4, f"最大偏差 {worst * 1000:.4f} mm",
           f"最大偏差 {worst * 1000:.4f} mm >= 0.1 mm")


# ===========================================================================
# C6 关键帧 NDC + 无穿墙
# ===========================================================================
def check_c6(scene, rep: Report) -> None:
    g = "C6"
    cam = scene.camera
    if cam is None:
        rep.add("C6.0", g, "场景相机存在", "FAIL", "scene.camera is None")
        return
    dg = bpy.context.evaluated_depsgraph_get()

    for f in QA_FRAMES:
        _frame(scene, f)
        dg = bpy.context.evaluated_depsgraph_get()
        cp = cam.matrix_world.translation.copy()

        inside = (abs(cp.x) < TOWER_X and TOWER_Y0 < cp.y < WALL_Y and TOWER_Z0 < cp.z < TOWER_Z1)
        rep.ok(f"C6.{f}.cam", g, f"f{f} 相机位于塔内自由空间 (无穿墙)", inside,
               f"cam = ({cp.x:.3f}, {cp.y:.3f}, {cp.z:.3f})",
               f"cam = ({cp.x:.3f}, {cp.y:.3f}, {cp.z:.3f}) 越出塔内空间")

        for name in SUBJECTS.get(f, ()):
            ob = bpy.data.objects.get(name)
            if ob is None:
                rep.add(f"C6.{f}.{name}", g, f"f{f} 主体 {name} 存在", "FAIL", "缺失")
                continue
            wp = _world_center(ob)
            ndc = world_to_camera_view(scene, cam, wp)
            in_view = (NDC_LO <= ndc.x <= NDC_HI and NDC_LO <= ndc.y <= NDC_HI and ndc.z > 0.0)
            rep.ok(f"C6.{f}.{name}", g, f"f{f} 主体 {name} NDC 在视野内", in_view,
                   f"ndc = ({ndc.x:.3f}, {ndc.y:.3f}, depth {ndc.z:.2f} m)",
                   f"ndc = ({ndc.x:.3f}, {ndc.y:.3f}, depth {ndc.z:.2f} m) 出画")

            # 相机 → 主体视线不得先撞上墙体 / 机架
            vec = wp - cp
            dist = vec.length
            if dist < 1e-6:
                continue
            hit, loc, _nor, _idx, hob, _mat = scene.ray_cast(dg, cp, vec.normalized(), distance=dist)
            blocked = bool(hit and hob is not None and hob.name in ARCH_OBJS
                           and (loc - cp).length < dist - 0.05)
            rep.ok(f"C6.{f}.{name}.los", g, f"f{f} 相机→{name} 视线无穿墙", not blocked,
                   "无建筑遮挡",
                   f"被 {hob.name if hob else '?'} 遮挡 @ {(loc - cp).length:.2f} m (主体 {dist:.2f} m)")


# ===========================================================================
# 主流程
# ===========================================================================
def run_audit(scene, blend_path: str, report_path: str) -> int:
    rep = Report(blend_path)
    t0 = time.time()
    check_c1(scene, rep)
    check_c2(scene, rep)
    check_c3(scene, rep)
    check_c4(scene, rep)
    check_c5(scene, rep)
    check_c6(scene, rep)

    data = rep.to_json()
    data["seconds"] = round(time.time() - t0, 2)
    if report_path:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        print(f"[audit] 报告 -> {report_path}")

    s = data["summary"]
    print(f"[audit] 合计 {s['total']} 项: PASS {s['pass']} / FAIL {s['fail']} / WARN {s['warn']} "
          f"({data['seconds']}s)")
    if s["fail"]:
        print("[audit] AUDIT FAILED:")
        for c in rep.checks:
            if c["status"] == "FAIL":
                print(f"   - {c['id']} {c['title']}: {c['detail']}")
        return 1
    print("[audit] AUDIT PASS (0 FAIL)")
    return 0


def _parse(argv):
    ap = argparse.ArgumentParser(description="CLOCK-DIRECTOR-06 独立硬审计器")
    ap.add_argument("--blend", default=None, help="待审计的 .blend 路径")
    ap.add_argument("--report", default=None, help="JSON 报告输出路径")
    ap.add_argument("--in-blender", action="store_true", help=argparse.SUPPRESS)
    return ap.parse_args(argv)


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = _parse(argv)

    blend = args.blend or FS.BLEND_PATH
    blend = os.path.abspath(blend)
    report = args.report

    if bpy is None:
        # 系统 python: 转发到 Blender 执行 (本审计器必须在 Blender 内求值场景)
        blender = os.environ.get("BLENDER_BIN") or "/Applications/Blender.app/Contents/MacOS/Blender"
        if not os.path.isfile(blender):
            print(f"[audit] 未找到 Blender: {blender}", file=sys.stderr)
            return 2
        if not os.path.isfile(blend):
            print(f"[audit] 未找到 blend: {blend}", file=sys.stderr)
            return 2
        cmd = [blender, "-b", blend, "--python-exit-code", "1", "-P", os.path.abspath(__file__), "--",
               "--blend", blend]
        if report:
            cmd += ["--report", report]
        print(f"[audit] 转发 -> {' '.join(cmd)}")
        return subprocess.call(cmd)

    if bpy.data.filepath and os.path.abspath(bpy.data.filepath) != blend:
        bpy.ops.wm.open_mainfile(filepath=blend)
    elif not bpy.data.filepath:
        bpy.ops.wm.open_mainfile(filepath=blend)

    scene = bpy.context.scene
    return run_audit(scene, blend, report)


if __name__ == "__main__":
    raise SystemExit(main())
