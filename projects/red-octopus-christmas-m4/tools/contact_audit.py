# -*- coding: utf-8 -*-
"""
contact_audit.py — 《麦芽糖的圣诞礼物工坊》独立自动化 QA 审计脚本
================================================================================
用法 (纯 CPU, 零渲染, 不启用任何 GPU):

    /Applications/Blender.app/Contents/MacOS/Blender -b maiyatang_christmas_short.blend \
        -P tools/contact_audit.py -- [--report output/audit_report.json] [--quiet]

    /Applications/Blender.app/Contents/MacOS/Blender -b red_octopus_christmas_short.blend \
        -P tools/contact_audit.py -- [--report output/audit_report_red_octopus.json] [--quiet]

    两版 .blend 兼容: 穿透 / 取景扫描不再硬编码子网格名, 而是扫描 Hero_Maiyatang 集合内
    **全部 MESH 对象** (∪ MYT_ 前缀), 红章鱼把子网格改名为触手网格也不会漏检。
    不指定 --report 时按主角自动分流 (maiyatang -> audit_report.json,
    red_octopus -> audit_report_red_octopus.json), 互不覆盖。

审计内容:
    1. 场景完整性: 19 根骨骼 / 全部道具对象 / timeline_markers 覆盖 f1..f720 / 贴图已 pack
    2. 逐关键帧穿透审计: f1..f720 每 8 帧 + 全部 KEY_BEATS
       - 主角世界网格最低点不得穿桌 (< 0.814)
       - f550..f720 不得穿 Gift #3 顶面 (< 1.084)
    3. f355 -> f356 Act1/Act2 交接连续性 (角色位置/旋转/表情/三件宝物位移差 <= 0.01 m)
    4. 关键接触: f470 Gift #2 落位 / f518 Gift #3 堆叠高度 0.960 /
       f568 Prop_TreeStar 落位 (0.58,0.50,1.395) + 麦芽糖手尖距星 <= 0.04 m
    5. 6 机位安全区 + 核心主体入画 NDC 检查 (不裁切)
    输出 JSON -> output/audit_report.json
"""
import os
import sys
import json
import argparse
import datetime

import bpy
import numpy as np
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import film_spec as FS  # noqa: E402

K = FS.KEY_BEATS
BENCH_Z = FS.BENCH_Z
TOTAL = FS.TOTAL_FRAMES

# ----------------------------------------------------------------------------
#  阈值
# ----------------------------------------------------------------------------
SOLE_PENETRATE_Z = 0.814          # 麦芽糖世界网格最低点低于此值即判定穿桌
GIFT3_TOP_Z = 0.960 + 0.130       # Gift #2 顶 0.960 + Gift #3 高 0.130 = 1.090
GIFT3_PENETRATE_Z = 1.084         # f550..f720 麦芽糖不得低于此值
GIFT_TOL = 0.004                  # 礼盒落位容差
HANDOFF_TOL = 0.010               # f355 -> f356 交接位移容差
STAR_TOUCH_PASS = 0.035           # f568 指尖触星 PASS 阈值
STAR_TOUCH_WARN = 0.040
NDC_SAFE = 0.02                   # 画面安全区内边距 (2%)
ROOM_BOX = ((-3.2, 3.2), (-2.8, 3.2), (0.0, 3.3))
ROOM_MARGIN = 0.05
BENCH_BOX = (FS.BENCH_X_MIN - 0.02, FS.BENCH_X_MAX + 0.02,
             FS.BENCH_Y_MIN - 0.02, FS.BENCH_Y_MAX + 0.02)

EXPECTED_MARKERS = [("Shot1_WorkshopIntro", 1), ("Shot2_StuffOverload", 111),
                    ("Shot3_LidBounce", 226), ("Shot4_MoreThanOne", 356),
                    ("Shot5_StackAndStar", 476), ("Shot6_MerryFinale", 589)]
EXPECTED_CAMERAS = ["Cam_Shot1", "Cam_Shot2", "Cam_Shot3",
                    "Cam_Shot4", "Cam_Shot5", "Cam_Shot6"]

REQUIRED_OBJECTS = [
    "Maiyatang_Rig",
    FS.GREETING_CARD["name"], FS.GIFT_1["base_name"], FS.GIFT_1["lid_name"],
    "Prop_Gift1_Bow", FS.RESET_CARD["name"], FS.M4_CORE["name"], FS.MINI_GLOBE["name"],
    FS.GIFT_2["name"], FS.GIFT_3["name"], "Prop_Gift3_Bow",
    FS.DESK_TREE["star_name"], "Tree_Root", "Prop_DeskTree_Foliage",
    "Light_TreeStar", "Prop_TreeStardust",
    "Title_Group", "Title_Main", "Title_Sub", "Title_Stars", "Title_Stardust",
    "Light_HeroKey",
    "Cam_Shot1", "Cam_Shot2", "Cam_Shot3", "Cam_Shot4", "Cam_Shot5", "Cam_Shot6",
]

#  逐帧穿透扫描帧: f1..f720 每 8 帧 + 全部 KEY_BEATS
SCAN_FRAMES = sorted(set(list(range(1, TOTAL + 1, 8)) + list(K.values()) + [TOTAL]))

#  NDC 入画检查: (帧, 相机, 主体对象名列表, 是否要求安全区)
NDC_CHECKS = [
    (1,   "Cam_Shot1", [FS.GREETING_CARD["name"]], True,  "开场烫金贺卡 For MiniMax Subscribers 完整入画"),
    (42,  "Cam_Shot1", ["MAIYATANG"], True,  "f42 麦芽糖眨眼入画"),
    (110, "Cam_Shot1", ["MAIYATANG", FS.GIFT_1["base_name"]], True, "f110 麦芽糖 + Gift #1 入画"),
    (132, "Cam_Shot2", [FS.RESET_CARD["name"]], True, "f132 RESET CARD 入画"),
    (132, "Cam_Shot2", ["MAIYATANG", FS.GIFT_1["base_name"]], False, "f132 麦芽糖 + Gift #1 入画"),
    (166, "Cam_Shot2", [FS.M4_CORE["name"]], True,  "f166 M4 核心入画"),
    (196, "Cam_Shot2", [FS.MINI_GLOBE["name"]], True, "f196 小雪球入画"),
    (214, "Cam_Shot2", [FS.GIFT_1["lid_name"], FS.GIFT_1["base_name"]], True, "f214 鼓胀盒盖入画"),
    (236, "Cam_Shot3", ["MAIYATANG"], True,  "f236 鼓腮蓄力入画"),
    (258, "Cam_Shot3", ["MAIYATANG", FS.GIFT_1["base_name"]], True, "f258 坐盒盖入画"),
    (280, "Cam_Shot3", ["MAIYATANG"], True,  "f280 弹飞最高点 (z=1.24) 不切头不切手"),
    (296, "Cam_Shot3", ["MAIYATANG"], True,  "f296 屁股墩 + 圣诞帽遮眼入画"),
    (355, "Cam_Shot3", ["MAIYATANG"], True,  "f355 定格入画"),
    (372, "Cam_Shot4", ["MAIYATANG"], True,  "f372 推开帽子特写入画"),
    (390, "Cam_Shot4", ["MAIYATANG"], True,  "f390 灵光一闪 + 发卡发光入画"),
    (416, "Cam_Shot4", ["MAIYATANG", FS.GIFT_2["name"]], False, "f416 起推 Gift #2 入画"),
    (446, "Cam_Shot4", ["MAIYATANG", FS.GIFT_2["name"]], False, "f446 绕行 Gift #1 入画"),
    (470, "Cam_Shot4", ["MAIYATANG", FS.GIFT_2["name"]], False, "f470 Gift #2 落位入画"),
    (480, "Cam_Shot5", ["MAIYATANG", FS.GIFT_3["name"]], False, "f480 抱起 Gift #3 入画"),
    (518, "Cam_Shot5", [FS.GIFT_3["name"], FS.GIFT_2["name"]], True, "f518 Gift #3 叠放入画"),
    (550, "Cam_Shot5", ["MAIYATANG", FS.DESK_TREE["star_name"]], True, "f550 抱星登顶入画"),
    (568, "Cam_Shot5", ["MAIYATANG", FS.DESK_TREE["star_name"]], True, "f568 指尖放星入画"),
    (574, "Cam_Shot5", ["MAIYATANG", FS.DESK_TREE["star_name"]], True, "f574 全树爆发入画"),
    (589, "Cam_Shot6", ["MAIYATANG", FS.RESET_CARD["name"]], True, "f589 拉远起幅入画"),
    (700, "Cam_Shot6", ["MAIYATANG", FS.RESET_CARD["name"], "Title_Main", "Title_Sub"], True,
     "f700 麦芽糖 + RESET CARD + 3D 祝福字全部在安全区内不裁切"),
    (700, "Cam_Shot6", [FS.GREETING_CARD["name"], FS.GIFT_1["base_name"], FS.GIFT_2["name"],
                        FS.GIFT_3["name"], FS.M4_CORE["name"]], False,
     "f700 前景贺卡 + Gift #1/#2/#3 + M4 核心同框"),
]


# ----------------------------------------------------------------------------
class Report(object):
    def __init__(self, quiet=False):
        self.checks = []
        self.quiet = quiet

    def add(self, name, status, detail="", data=None):
        rec = {"name": name, "status": status, "detail": detail}
        if data is not None:
            rec["data"] = data
        self.checks.append(rec)
        if not self.quiet or status in ("FAIL", "WARN"):
            print("[AUDIT] %-52s %-5s %s" % (name[:52], status, detail))
        return rec

    def counts(self):
        c = {"PASS": 0, "FAIL": 0, "WARN": 0, "INFO": 0}
        for r in self.checks:
            c[r["status"]] = c.get(r["status"], 0) + 1
        return c


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    p = argparse.ArgumentParser(prog="contact_audit.py")
    p.add_argument("--report", default=None,
                   help="报告 JSON 路径 (默认按主角自动选择: "
                        "output/audit_report.json / output/audit_report_red_octopus.json, 互不覆盖)")
    p.add_argument("--out", default=None, help="--report 的旧别名 (向后兼容)")
    p.add_argument("--quiet", action="store_true", help="只打印 FAIL / WARN")
    args = p.parse_args(argv)
    return args


def resolve_report_path(args, scene):
    """报告路径: 显式 --report / --out 优先; 否则按主角自动分流, 两版 .blend 互不覆盖。"""
    explicit = getattr(args, "report", None) or getattr(args, "out", None)
    if explicit:
        return os.path.abspath(explicit)
    hero = str(scene.get("film_hero", "") or "")
    blend = os.path.basename(bpy.data.filepath or "")
    if hero == "red_octopus" or "red_octopus" in blend.lower():
        return os.path.join(_ROOT, "output", "audit_report_red_octopus.json")
    return os.path.join(_ROOT, "output", "audit_report.json")


# ----------------------------------------------------------------------------
#  几何工具
# ----------------------------------------------------------------------------
def _eval_world_verts(ob, dg):
    oe = ob.evaluated_get(dg)
    me = oe.data
    if me is None or len(me.vertices) == 0:
        return None
    n = len(me.vertices)
    co = np.empty(n * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(n, 3)
    mw = np.array(oe.matrix_world, dtype=np.float32)
    return co @ mw[:3, :3].T + mw[:3, 3]


def _bbox_of(ob, dg):
    pts = _eval_world_verts(ob, dg)
    if pts is None:
        return None, None
    return pts.min(axis=0), pts.max(axis=0)


def _bbox_corners(lo, hi):
    return [Vector((x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]


HERO_COLL_NAME = "Hero_Maiyatang"


def _hero_collection_meshes():
    """主角集合 (Hero_Maiyatang) 内的 **全部** MESH 对象 (含子集合), 不依赖任何硬编码名字。

    红小章鱼版会把部分子网格改名 (例: MYT_HairBack_L/R -> 触手网格), 所以穿透 / 取景扫描
    必须按集合全量扫描, 才能做到零漏检。"""
    col = bpy.data.collections.get(HERO_COLL_NAME)
    if col is None:
        return []
    out, seen = [], set()
    for ob in col.all_objects:
        if ob.type != 'MESH' or ob.name in seen:
            continue
        seen.add(ob.name)
        out.append(ob)
    return out


def _maiyatang_meshes():
    """主角网格全集 = Hero_Maiyatang 集合内所有 MESH ∪ 所有 MYT_ 前缀 MESH (零漏检)。"""
    out, seen = [], set()
    for ob in _hero_collection_meshes() + [o for o in bpy.data.objects
                                           if o.type == 'MESH' and o.name.startswith("MYT_")]:
        if ob.name in seen:
            continue
        seen.add(ob.name)
        out.append(ob)
    return out


def _maiyatang_bbox(dg, meshes):
    lo = np.array([1e9, 1e9, 1e9], dtype=np.float64)
    hi = np.array([-1e9, -1e9, -1e9], dtype=np.float64)
    for ob in meshes:
        pts = _eval_world_verts(ob, dg)
        if pts is None:
            continue
        lo = np.minimum(lo, pts.min(axis=0))
        hi = np.maximum(hi, pts.max(axis=0))
    return lo, hi


def bone_tail_world(rig, bone_name, dg):
    re = rig.evaluated_get(dg)
    pb = re.pose.bones.get(bone_name)
    if pb is None:
        return None
    return re.matrix_world @ pb.tail


def in_room(p, margin=ROOM_MARGIN):
    (x0, x1), (y0, y1), (z0, z1) = ROOM_BOX
    return (x0 + margin <= p[0] <= x1 - margin and
            y0 + margin <= p[1] <= y1 - margin and
            z0 + margin <= p[2] <= z1 - margin)


def inside_bench(p):
    x0, x1, y0, y1 = BENCH_BOX
    return x0 <= p[0] <= x1 and y0 <= p[1] <= y1 and p[2] < BENCH_Z - 0.005


def ndc_of(scene, cam, p):
    """返回 (x, y, depth), x/y ∈ [0,1] 为画面内。"""
    v = world_to_camera_view(scene, cam, Vector(p))
    return (v.x, v.y, v.z)


# ----------------------------------------------------------------------------
#  1. 场景完整性
# ----------------------------------------------------------------------------
def audit_integrity(scene, rep):
    out = {}
    rep.add("帧范围 / 帧率", "PASS" if (scene.frame_start == 1 and scene.frame_end == TOTAL
                                     and scene.render.fps == FS.FPS) else "FAIL",
            "f%d..f%d @ %dfps" % (scene.frame_start, scene.frame_end, scene.render.fps))
    rep.add("渲染引擎 / 色彩", "INFO", "engine=%s view=%s look=%s device=%s"
            % (scene.render.engine, scene.view_settings.view_transform, scene.view_settings.look,
               scene.cycles.device))
    if scene.cycles.device != "CPU":
        rep.add("CPU 安全 (未启用 GPU)", "WARN", "scene.cycles.device=%s" % scene.cycles.device)
    else:
        rep.add("CPU 安全 (未启用 GPU)", "PASS", "scene.cycles.device=CPU")

    # --- 19 根骨骼 ---
    rig = bpy.data.objects.get("Maiyatang_Rig")
    if rig is None or rig.type != 'ARMATURE':
        rep.add("Maiyatang_Rig 存在", "FAIL", "未找到骨架对象")
    else:
        have = [b.name for b in rig.data.bones]
        want = list(FS.MAIYATANG_BONES)
        missing = [b for b in want if b not in have]
        extra = [b for b in have if b not in want]
        rep.add("19 根骨骼齐全", "PASS" if (not missing and len(have) == 19) else "FAIL",
                "骨骼数=%d 缺=%s 多=%s" % (len(have), missing, extra))
        out["bones"] = have

    # --- 道具对象 ---
    missing = [n for n in REQUIRED_OBJECTS if bpy.data.objects.get(n) is None]
    rep.add("全部道具 / 相机 / 灯光对象存在", "PASS" if not missing else "FAIL",
            "检查 %d 个, 缺: %s" % (len(REQUIRED_OBJECTS), missing or "无"))
    out["required_objects"] = len(REQUIRED_OBJECTS)
    out["missing_objects"] = missing

    # --- 隐藏的工作台旧道具 (不得重新出现在渲染里) ---
    leaked = []
    for gname in ("Nutcracker", "WindupTrain", "Blueprint", "CocoaMug", "CookiePlate",
                  "PaintCans", "BrassGears", "Chisel", "PaintBrush"):
        for o in bpy.data.objects:
            if o.get("wb_group") != gname:
                continue
            if o.type in ("MESH", "LIGHT", "CURVE") and not o.hide_render:
                leaked.append(o.name)
    rep.add("旧冲突道具已隐藏 (hide_render)", "PASS" if not leaked else "FAIL",
            "泄露对象: %s" % (leaked[:6] or "无"))
    keep_ok = []
    for gname in ("Workbench", "BenchVise", "BankerLamp"):
        ob = bpy.data.objects.get(gname)
        keep_ok.append(ob is not None and not ob.hide_render)
    rep.add("工作台本体 / 台钳 / 银行家台灯保留", "PASS" if all(keep_ok) else "FAIL",
            "Workbench=%s BenchVise=%s BankerLamp=%s" % tuple(keep_ok))

    # --- timeline_markers 覆盖 1..720 ---
    markers = sorted(scene.timeline_markers, key=lambda m: m.frame)
    by_name = {m.name: m for m in markers}
    bad = []
    for name, frame in EXPECTED_MARKERS:
        m = by_name.get(name)
        if m is None or m.camera is None or m.frame != frame:
            bad.append("%s@f%d" % (name, frame))
    rep.add("6 个切镜标记齐全且绑定相机", "PASS" if not bad else "FAIL", "异常: %s" % (bad or "无"))
    spans = []
    for i, m in enumerate(markers):
        end = (markers[i + 1].frame - 1) if i + 1 < len(markers) else TOTAL
        spans.append((m.name, m.frame, end, m.camera.name if m.camera else None))
    contiguous = bool(spans) and spans[0][1] == 1 and all(
        spans[i][2] + 1 == spans[i + 1][1] for i in range(len(spans) - 1))
    rep.add("镜头区间连续覆盖 f1..f%d" % TOTAL, "PASS" if contiguous else "FAIL",
            " | ".join("%s %d-%d" % (s[0], s[1], s[2]) for s in spans))
    out["spans"] = [{"shot": s[0], "start": s[1], "end": s[2], "camera": s[3]} for s in spans]

    # --- 贴图全部 pack ---
    unpacked = []
    for img in bpy.data.images:
        if img.name in ("Render Result", "Viewer Node"):
            continue
        if img.packed_file is not None:
            continue
        if img.source in ("GENERATED", "VIEWER"):
            continue
        if img.source == "FILE" and not img.filepath:
            continue
        unpacked.append("%s(%s)" % (img.name, img.source))
    rep.add("全部贴图已 pack 进 .blend", "PASS" if not unpacked else "FAIL",
            "共 %d 张贴图, 未 pack: %s" % (len(bpy.data.images), unpacked[:6] or "无"))
    out["images"] = len(bpy.data.images)
    out["unpacked_images"] = unpacked

    acting = scene.get("film_acting", "unknown")
    baseline = bool(scene.get("film_baseline", False))
    rep.add("acting 动画就绪", "WARN" if baseline else "PASS", str(acting))
    out["acting"] = str(acting)
    out["baseline"] = baseline
    return out


# ----------------------------------------------------------------------------
#  2. 逐关键帧穿透审计
# ----------------------------------------------------------------------------
def audit_penetration(scene, rep, baseline):
    rig = bpy.data.objects.get("Maiyatang_Rig")
    meshes = _maiyatang_meshes()
    if rig is None or not meshes:
        rep.add("主角网格可审计", "FAIL", "缺少 Maiyatang_Rig / Hero_Maiyatang 网格")
        return []
    coll_names = sorted(set(c.name for ob in meshes for c in ob.users_collection))
    rep.add("主角网格可审计 (集合全量扫描)", "PASS",
            "%d 个 MESH (Hero_Maiyatang 集合全量 ∪ MYT_ 前缀), 所属集合: %s"
            % (len(meshes), ", ".join(coll_names[:4]) or "无"))

    per_frame = []
    worst_desk = (1e9, None)
    worst_g3 = (1e9, None)
    fail_desk, fail_g3 = [], []
    for f in SCAN_FRAMES:
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        lo, hi = _maiyatang_bbox(dg, meshes)
        rec = {"frame": f, "min_z": round(float(lo[2]), 5), "max_z": round(float(hi[2]), 5),
               "x": [round(float(lo[0]), 4), round(float(hi[0]), 4)],
               "y": [round(float(lo[1]), 4), round(float(hi[1]), 4)]}
        if lo[2] < worst_desk[0]:
            worst_desk = (float(lo[2]), f)
        if lo[2] < SOLE_PENETRATE_Z:
            fail_desk.append((f, round(float(lo[2]), 5)))
        if f >= K["climb_with_star_done"]:
            if lo[2] < worst_g3[0]:
                worst_g3 = (float(lo[2]), f)
            if lo[2] < GIFT3_PENETRATE_Z:
                fail_g3.append((f, round(float(lo[2]), 5)))
        per_frame.append(rec)

    rep.add("麦芽糖全程不穿工作台 (min_z >= %.3f)" % SOLE_PENETRATE_Z,
            "PASS" if not fail_desk else "FAIL",
            "扫描 %d 帧, 最低点 z=%.4f @f%d, 违规帧: %s"
            % (len(SCAN_FRAMES), worst_desk[0], worst_desk[1], fail_desk[:8] or "无"))
    rep.add("f%d..f%d 麦芽糖不穿 Gift #3 (min_z >= %.3f)" % (K["climb_with_star_done"], TOTAL,
                                                            GIFT3_PENETRATE_Z),
            "PASS" if not fail_g3 else "FAIL",
            "最低点 z=%.4f @f%d, 违规帧: %s" % (worst_g3[0], worst_g3[1], fail_g3[:8] or "无"))

    # 悬空 / 异常检查 (支撑面贴合)
    float_bad = []
    for rec in per_frame:
        f = rec["frame"]
        if 244 <= f <= 292:                          # 起跳 -> 坐盒盖 -> 弹簧弹飞 -> 屁股墩落地
            continue
        if 516 <= f < K["climb_with_star_done"]:     # 跑去拿顶星 + 两步蹦跳登顶
            continue
        if f >= K["climb_with_star_done"] and f < K["star_ignite_burst"] + 6:
            continue                                  # 踮脚 / 欢呼小跳窗口
        z = rec["min_z"]
        if z > 0.03 + BENCH_Z and z < GIFT3_PENETRATE_Z - 0.006:
            float_bad.append((f, z))
    rep.add("麦芽糖无异常悬空", "PASS" if not float_bad else "WARN",
            "可疑帧: %s" % (float_bad[:8] or "无"))
    scene.frame_set(1)
    return per_frame


# ----------------------------------------------------------------------------
#  3. Act1 -> Act2 交接连续性 (f355 -> f356)
# ----------------------------------------------------------------------------
def audit_handoff(scene, rep):
    rig = bpy.data.objects.get("Maiyatang_Rig")
    if rig is None:
        rep.add("f355->f356 交接", "FAIL", "缺少 Maiyatang_Rig")
        return {}
    props = [FS.RESET_CARD["name"], FS.M4_CORE["name"], FS.MINI_GLOBE["name"]]

    def snap(f):
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        re = rig.evaluated_get(dg)
        d = {
            "loc": tuple(re.matrix_world.translation),
            "rot": tuple(re.rotation_euler),
            "expr": float(re.get("expr_mode", -1)),
            "blink": float(re.get("eye_blink", -1)),
            "glow": float(re.get("clip_glow", -1)),
            "props": {},
        }
        for n in props:
            o = bpy.data.objects.get(n)
            if o is not None:
                d["props"][n] = tuple(o.evaluated_get(dg).matrix_world.translation)
        return d

    a, b = snap(355), snap(356)
    dloc = (Vector(b["loc"]) - Vector(a["loc"])).length
    drot = max(abs(b["rot"][i] - a["rot"][i]) for i in range(3))
    dexp = abs(b["expr"] - a["expr"])
    dblink = abs(b["blink"] - a["blink"])
    dglow = abs(b["glow"] - a["glow"])
    dp = {}
    for n in props:
        if n in a["props"] and n in b["props"]:
            dp[n] = round((Vector(b["props"][n]) - Vector(a["props"][n])).length, 6)

    ok = (dloc <= HANDOFF_TOL and drot <= 0.02 and dexp < 0.5 and dblink <= 0.05
          and dglow <= 0.05 and all(v <= HANDOFF_TOL for v in dp.values()))
    rep.add("f355->f356 角色位置/旋转连续", "PASS" if (dloc <= HANDOFF_TOL and drot <= 0.02) else "FAIL",
            "dloc=%.5f m  drot=%.5f rad" % (dloc, drot))
    rep.add("f355->f356 表情/眨眼/发卡辉光连续", "PASS" if (dexp < 0.5 and dblink <= 0.05 and dglow <= 0.05) else "FAIL",
            "expr %s->%s  blink %.3f->%.3f  glow %.3f->%.3f" % (a["expr"], b["expr"], a["blink"], b["blink"],
                                                               a["glow"], b["glow"]))
    rep.add("f355->f356 三件宝物位移差 <= %.3f m" % HANDOFF_TOL,
            "PASS" if all(v <= HANDOFF_TOL for v in dp.values()) else "FAIL", str(dp))
    scene.frame_set(1)
    return {"f355": {k: v for k, v in a.items() if k != "props"}, "f356": {k: v for k, v in b.items() if k != "props"},
            "dloc": round(dloc, 6), "drot": round(drot, 6), "prop_delta": dp, "ok": ok}


# ----------------------------------------------------------------------------
#  4. 关键接触审计
# ----------------------------------------------------------------------------
def audit_contacts(scene, rep):
    out = {}
    rig = bpy.data.objects.get("Maiyatang_Rig")
    g2 = bpy.data.objects.get(FS.GIFT_2["name"])
    g3 = bpy.data.objects.get(FS.GIFT_3["name"])
    star = bpy.data.objects.get(FS.DESK_TREE["star_name"])
    if None in (rig, g2, g3, star):
        rep.add("关键接触审计对象", "FAIL", "缺少 Gift #2 / Gift #3 / TreeStar / Rig")
        return out

    # --- f470 Gift #2 落位 ---
    scene.frame_set(K["push_gift2_done"])
    dg = bpy.context.evaluated_depsgraph_get()
    p2 = g2.evaluated_get(dg).matrix_world.translation
    tgt2 = Vector(FS.GIFT_2["target_pos"])
    err2 = (p2 - tgt2).length
    lo2, hi2 = _bbox_of(g2, dg)
    rep.add("f%d Gift #2 落位 (0.28, 0.48, 0.820)" % K["push_gift2_done"],
            "PASS" if err2 <= GIFT_TOL else "FAIL",
            "pos=(%.4f, %.4f, %.4f) err=%.5f m 底面 z=%.4f" % (p2.x, p2.y, p2.z, err2, lo2[2]))
    out["gift2_f470"] = {"pos": [round(v, 5) for v in p2], "err": round(err2, 6),
                         "min_z": round(float(lo2[2]), 5), "top_z": round(float(hi2[2]), 5)}

    # --- f518 Gift #3 堆叠高度 0.960 ---
    scene.frame_set(K["stack_gift3_done"])
    dg = bpy.context.evaluated_depsgraph_get()
    p3 = g3.evaluated_get(dg).matrix_world.translation
    tgt3 = Vector(FS.GIFT_3["target_pos"])
    err3 = (p3 - tgt3).length
    lo3, hi3 = _bbox_of(g3, dg)
    rep.add("f%d Gift #3 堆叠高度 0.960" % K["stack_gift3_done"],
            "PASS" if (err3 <= GIFT_TOL and abs(lo3[2] - 0.960) <= GIFT_TOL) else "FAIL",
            "pos=(%.4f, %.4f, %.4f) err=%.5f 底面 z=%.4f 顶面 z=%.4f"
            % (p3.x, p3.y, p3.z, err3, lo3[2], hi3[2]))
    out["gift3_f518"] = {"pos": [round(v, 5) for v in p3], "err": round(err3, 6),
                         "min_z": round(float(lo3[2]), 5), "top_z": round(float(hi3[2]), 5)}

    # --- f568 顶星落位 + 手尖距星 ---
    scene.frame_set(K["star_touch_freeze"])
    dg = bpy.context.evaluated_depsgraph_get()
    ps = star.evaluated_get(dg).matrix_world.translation
    tgt_s = Vector(FS.DESK_TREE["star_mount_pos"])
    err_s = (ps - tgt_s).length
    rep.add("f%d Prop_TreeStar 落位 (0.58, 0.50, 1.395)" % K["star_touch_freeze"],
            "PASS" if err_s <= GIFT_TOL else "FAIL",
            "pos=(%.4f, %.4f, %.4f) err=%.5f m" % (ps.x, ps.y, ps.z, err_s))
    touch = Vector(FS.DESK_TREE["star_touch_point"])
    best = None
    for bn in ("Hand_L", "Hand_R"):
        tip = bone_tail_world(rig, bn, dg)
        if tip is None:
            continue
        d = (tip - touch).length
        if best is None or d < best[1]:
            best = (bn, d, tip)
    if best is None:
        rep.add("f%d 麦芽糖手尖触星" % K["star_touch_freeze"], "FAIL", "缺少 Hand_L / Hand_R")
    else:
        st = "PASS" if best[1] <= STAR_TOUCH_PASS else ("WARN" if best[1] <= STAR_TOUCH_WARN else "FAIL")
        rep.add("f%d 手尖距星 <= %.3f m" % (K["star_touch_freeze"], STAR_TOUCH_WARN), st,
                "%s 指尖=(%.4f, %.4f, %.4f) dist=%.4f m" % (best[0], best[2].x, best[2].y, best[2].z, best[1]))
        out["star_touch"] = {"frame": K["star_touch_freeze"], "bone": best[0],
                             "tip": [round(v, 5) for v in best[2]], "dist": round(best[1], 6),
                             "star_pos": [round(v, 5) for v in ps], "star_err": round(err_s, 6)}
    scene.frame_set(1)
    return out


# ----------------------------------------------------------------------------
#  5. 机位安全区 + 核心主体入画 NDC
# ----------------------------------------------------------------------------
def audit_cameras(scene, rep):
    out = {"markers": [], "cameras": {}, "ndc": []}
    markers = sorted(scene.timeline_markers, key=lambda m: m.frame)
    spans = []
    for i, m in enumerate(markers):
        end = (markers[i + 1].frame - 1) if i + 1 < len(markers) else TOTAL
        spans.append((m.name, m.frame, end, m.camera.name if m.camera else None))

    for cam_name in EXPECTED_CAMERAS:
        cam = bpy.data.objects.get(cam_name)
        if cam is None or cam.type != 'CAMERA':
            rep.add("相机 %s 存在" % cam_name, "FAIL", "未找到")
            continue
        span = next((s for s in spans if s[3] == cam_name), None)
        if span is None:
            rep.add("相机 %s 绑定 marker" % cam_name, "FAIL", "没有任何 marker 绑定该相机")
            continue
        rep.add("相机 %s 绑定 marker" % cam_name, "PASS", "%s f%d-%d" % (span[0], span[1], span[2]))

        ad = cam.animation_data
        fcs = {}
        if ad is not None and ad.action is not None:
            for fc in ad.action.fcurves:
                if fc.data_path == "location":
                    fcs[fc.array_index] = fc
        bad = []
        samples = list(range(span[1], span[2] + 1, 6))
        if span[2] not in samples:
            samples.append(span[2])
        for f in samples:
            p = tuple(fcs[i].evaluate(f) if i in fcs else cam.location[i] for i in range(3))
            if not in_room(p):
                bad.append((f, "出房间安全区", p))
            elif inside_bench(p):
                bad.append((f, "钻进工作台实体", p))
        info = {"span": [span[1], span[2]], "lens": round(cam.data.lens, 2),
                "dof": bool(cam.data.dof.use_dof),
                "fstop": round(cam.data.dof.aperture_fstop, 2) if cam.data.dof.use_dof else None,
                "sampled_frames": len(samples)}
        out["cameras"][cam_name] = info
        if bad:
            rep.add("相机 %s 不穿墙/不钻台面" % cam_name, "FAIL",
                    "; ".join("f%d %s %s" % (b[0], b[1], [round(v, 3) for v in b[2]]) for b in bad[:4]))
        else:
            rep.add("相机 %s 不穿墙/不钻台面" % cam_name, "PASS",
                    "%d 个采样帧全部安全, lens=%.0fmm f/%.1f"
                    % (len(samples), cam.data.lens,
                       cam.data.dof.aperture_fstop if cam.data.dof.use_dof else 0.0))

    # --- NDC 入画检查 ---
    meshes = _maiyatang_meshes()
    for (f, cam_name, subjects, safe, desc) in NDC_CHECKS:
        cam = bpy.data.objects.get(cam_name)
        if cam is None:
            rep.add("NDC f%d %s" % (f, desc), "FAIL", "相机不存在")
            continue
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        cam_e = cam.evaluated_get(dg)
        bad, xs, ys = [], [], []
        for subj in subjects:
            if subj == "MAIYATANG":
                lo, hi = _maiyatang_bbox(dg, meshes)
                pts = _bbox_corners(lo, hi)
            else:
                ob = bpy.data.objects.get(subj)
                if ob is None or ob.type != 'MESH':
                    bad.append("%s 缺失" % subj)
                    continue
                if ob.hide_render:
                    bad.append("%s 当前帧隐藏" % subj)
                    continue
                lo, hi = _bbox_of(ob, dg)
                pts = _bbox_corners(lo, hi)
            out_pts = []
            for p in pts:
                x, y, z = ndc_of(scene, cam_e, p)
                xs.append(x)
                ys.append(y)
                lim = NDC_SAFE if safe else 0.0
                if z <= 0:
                    out_pts.append("在相机背后")
                elif not (lim <= x <= 1.0 - lim and lim <= y <= 1.0 - lim):
                    out_pts.append("(%.3f, %.3f)" % (x, y))
            if out_pts:
                bad.append("%s 出画 %s" % (subj, out_pts[:3]))
        if xs:
            rng = "x[%.3f,%.3f] y[%.3f,%.3f]" % (min(xs), max(xs), min(ys), max(ys))
        else:
            rng = "n/a"
        rep.add("NDC f%-3d %-14s %s" % (f, cam_name, desc[:40]),
                "PASS" if not bad else "FAIL", "%s  %s" % (rng, ("问题: %s" % bad[:4]) if bad else ""))
        out["ndc"].append({"frame": f, "camera": cam_name, "subjects": subjects,
                           "safe": safe, "desc": desc, "x_range": [round(min(xs), 4), round(max(xs), 4)] if xs else None,
                           "y_range": [round(min(ys), 4), round(max(ys), 4)] if ys else None,
                           "problems": bad})
    scene.frame_set(1)
    return out


# ----------------------------------------------------------------------------
#  5b. 逐镜头取景扫描 (主角全身不裁切)
# ----------------------------------------------------------------------------
STRICT_SHOTS = ("Shot3_LidBounce", "Shot6_MerryFinale")     # 任务书明确要求 "不切头不切手"


def audit_framing_scan(scene, rep):
    """每个镜头每 4 帧扫描: 麦芽糖全身 bbox 是否完整在画内 (Shot3 / Shot6 判 FAIL, 其余判 WARN)。"""
    out = {}
    meshes = _maiyatang_meshes()
    markers = sorted(scene.timeline_markers, key=lambda m: m.frame)
    for i, m in enumerate(markers):
        if m.camera is None:
            continue
        end = (markers[i + 1].frame - 1) if i + 1 < len(markers) else TOTAL
        cam = m.camera
        bad = []
        worst = None
        frames = list(range(m.frame, end + 1, 4))
        if end not in frames:
            frames.append(end)
        for f in frames:
            scene.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            lo, hi = _maiyatang_bbox(dg, meshes)
            cam_e = cam.evaluated_get(dg)
            xs, ys, back = [], [], False
            for p in _bbox_corners(lo, hi):
                x, y, z = ndc_of(scene, cam_e, p)
                if z <= 0:
                    back = True
                xs.append(x)
                ys.append(y)
            if back or min(xs) < 0.0 or max(xs) > 1.0 or min(ys) < 0.0 or max(ys) > 1.0:
                bad.append((f, round(min(xs), 3), round(max(xs), 3), round(min(ys), 3), round(max(ys), 3)))
            if worst is None or (max(xs) - min(xs)) > worst[1]:
                worst = (f, round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3))
        st = "FAIL" if (bad and m.name in STRICT_SHOTS) else ("WARN" if bad else "PASS")
        out[m.name] = {"camera": cam.name, "frames": len(frames), "bad": bad[:10],
                       "worst": worst}
        rep.add("取景扫描 %-20s f%3d-%3d 主角全身不裁切" % (m.name, m.frame, end), st,
                "%d 帧扫描, 出画帧 %d 个 %s" % (len(frames), len(bad), bad[:3] or ""))
    scene.frame_set(1)
    return out


# ----------------------------------------------------------------------------
#  情绪联动灯光抽查
# ----------------------------------------------------------------------------
def audit_mood(scene, rep):
    res = {}
    for name in ("FP_FireLight", "WB_LampSpot", "Light_HeroKey"):
        ob = bpy.data.objects.get(name)
        if ob is None or ob.type != 'LIGHT':
            continue
        vals = {}
        for f in (100, 300, 560, 571, 572, 700):
            scene.frame_set(f)
            vals[f] = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.energy
        res[name] = {str(k): round(v, 3) for k, v in vals.items()}
        base = max(vals[100], 1e-6)
        r_burst = vals[572] / max(vals[571], 1e-6)
        ok = (0.95 <= vals[571] / base <= 1.05) and (1.10 <= r_burst <= 1.35)
        rep.add("f572 情绪联动 %s" % name, "PASS" if ok else "WARN",
                "f571/f100=%.2f  f572/f571=%.2f" % (vals[571] / base, r_burst))
    scene.frame_set(1)
    return res


# ----------------------------------------------------------------------------
def main():
    args = parse_args()
    scene = bpy.context.scene
    rep = Report(quiet=args.quiet)
    baseline = bool(scene.get("film_baseline", False))
    hero = str(scene.get("film_hero", "") or ("red_octopus" if "red_octopus" in
                                              os.path.basename(bpy.data.filepath or "").lower() else "maiyatang"))

    if bpy.data.filepath:
        rep.add("工程文件", "INFO", "%s (hero=%s)" % (bpy.data.filepath, hero))
    if baseline:
        print("[AUDIT] !! 注意: 工程处于 baseline 模式 (acting_act1/acting_act2 未落盘), "
              "物理/接触数值仅代表契约 baseline 动画, 不代表最终表演。")

    integ = audit_integrity(scene, rep)
    frames = audit_penetration(scene, rep, baseline)
    handoff = audit_handoff(scene, rep)
    contacts = audit_contacts(scene, rep)
    cams = audit_cameras(scene, rep)
    framing = audit_framing_scan(scene, rep)
    mood = audit_mood(scene, rep)

    counts = rep.counts()
    report = {
        "film": scene.get("film_title", "麦芽糖的圣诞礼物工坊"),
        "hero": hero,
        "blend": bpy.data.filepath,
        "blender": bpy.app.version_string,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "baseline_mode": baseline,
        "thresholds": {
            "sole_penetrate_z": SOLE_PENETRATE_Z,
            "gift3_penetrate_z": GIFT3_PENETRATE_Z,
            "gift_tolerance_m": GIFT_TOL,
            "handoff_tolerance_m": HANDOFF_TOL,
            "star_touch_pass_m": STAR_TOUCH_PASS,
            "star_touch_warn_m": STAR_TOUCH_WARN,
            "ndc_safe_margin": NDC_SAFE,
        },
        "integrity": integ,
        "frames": frames,
        "handoff": handoff,
        "contacts": contacts,
        "cameras": cams,
        "framing_scan": framing,
        "mood_lighting": mood,
        "checks": rep.checks,
        "summary": {
            "total": len(rep.checks),
            "pass": counts.get("PASS", 0),
            "fail": counts.get("FAIL", 0),
            "warn": counts.get("WARN", 0),
            "info": counts.get("INFO", 0),
            "ok": counts.get("FAIL", 0) == 0,
        },
    }

    out = resolve_report_path(args, scene)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print("[AUDIT] 报告已写出: %s" % out)
    print("[AUDIT] 汇总: PASS=%d FAIL=%d WARN=%d INFO=%d -> %s"
          % (counts.get("PASS", 0), counts.get("FAIL", 0), counts.get("WARN", 0),
             counts.get("INFO", 0), "OK" if report["summary"]["ok"] else "HAS FAILURES"))
    print("[AUDIT] 失败项:")
    for r in rep.checks:
        if r["status"] == "FAIL":
            print("   FAIL  %s | %s" % (r["name"], r["detail"]))
    print("[AUDIT] 警告项:")
    for r in rep.checks:
        if r["status"] == "WARN":
            print("   WARN  %s | %s" % (r["name"], r["detail"]))


if __name__ == "__main__":
    main()
