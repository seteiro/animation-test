#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
V24-AUDIT-04 — 适配 v2.4「高定大肥鱼 / 繁茂主角树 / 动态压弯骑乘」的零容忍几何与自然度审计器
（基于 V23-AUDIT-05 / V2-DS-AUDIT-07 升级：一体化流线鲸鱼尾柄轮廓 / 高定繁茂圣诞树工艺 /
  动态压弯骑乘表面净距零穿模 / 全套既有 C1-C8 + V21/V22/V23 红线零删减）
===========================================================================
致敬 @StepFun_ai 官推名言：
  "Try Step 5 for the implementation, then give DeepSeek your code to write edge-case tests"

运行方式（纯 CPU，不渲染图片、不启用 GPU）：
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \\
      -P tools/contact_audit.py -- \\
      --blend stepfun_christmas_v2_short.blend --report output/audit_report.json

若 --blend 指定的 .blend 尚不存在，脚本不会崩溃：会在内存中临时调用
mod_step_duo.build_step_duo(scene) + mod_step_stage.build_step_stage(scene)，
做资产级基础自检，并在报告/命令行明确标注 mode = "asset_only"。

审计 8 大类 + 元信息：
  C1 资产/骨骼/驱动/贴图/NaN 完整性（12+8 骨骼全 XYZ、零 STRETCH_TO、0 Python Driver、
     100% 打包贴图、全 14 舞台对象 + 96 星尘、DSWhale 含帽高度 0.21..0.32m / 体宽
     0.195..0.235m / 含尾长 0.27..0.35m / 肚皮最低点 0.000±0.004m、扫描全部几何零 NaN/Inf）
  C2 桌台接地与穿桌边界（落地窗口 f1..f148 / f176..f392 / f576..f720，每 12 帧 + KEY_BEATS
     抽查团子全网格 min_z >= 0.814；固定桌台道具底面贴 BENCH_Z ± 0.005，HeroTree ± 0.006）
  C3 戏剧高度差与动作喜剧验证（树槽 Z=1.640±0.015；f158 起跳离桌 +0.10m 且距 1.640m 仍差
     >=0.28m；f312 按下按钮 >=12mm；f316..f360 能量条满绿）
  C4 Act1 f360 -> Act2 f361 零跳变连续性（双主角/金勾/盒盖世界位姿、12+8 骨骼旋转/缩放/位移、
     全部核心 Shader Value 节点；位置 <=0.010m、旋转 <=0.08rad、Shader <=0.02）
  C5 大肥鱼骑乘零穿模 + 树顶绝杀按勾 + 贴贴安全间隙（f404/436/468/500/520/528 双主角离桌
     > BENCH_Z+0.02、团子实体与鲸鱼 DS_Body 表面最近距 ∈[0.000,0.022]m 且 0 相交三角面、
     与 DS_HatCone/DS_HatRim/DS_HatPom 0 相交三角面、记录 pitch/roll 与团子 Body 倾角；
     f528 金勾距 socket_click_pos <=0.010m；f612 贴贴中心距 ∈[0.17,0.30]、双主角网格
     0 相交三角面且脸颊表面净距 <=0.025m）
  C6 显隐防剧透纪律（Act1 树冠/晶体/标题隐藏、f1..f225 小蓝鲸隐藏不穿盒；Act2 按时可见）
  C7 7 机位安全区与 Cam_Shot7 严格单调拉远（全部相机 + 7 个 timeline_markers、全程在
     ROOM_SAFE_BOUNDS 内；Cam_Shot7 f637..f720 世界 Y 非增，允许 <=0.002m）
  C8 8 帧故事板 NDC 构图零裁切（当镜主角 + f700/f720 标题组全部顶点，NDC [0.01, 0.99]）
  V24 新增几何红线（全部纯 CPU 评估）：
    - V24_WHALE_TAIL_SILHOUETTE：DS_TailStem 起始根部中轴高度 <= DS_Body 高度 62%；
      DS_TailStem 与 DS_Body 共享无缝主体材质或零交叠表面接触净距 <=0.003m；
      DS_TailFluke 存在、左右对称展宽 X 跨度 >=0.10m 且零 NaN
    - V24_HERO_TREE_CRAFT：HeroTree 整体高度 0.805..0.835m、底面贴桌 BENCH_Z±0.006m、
      最大半径 <=0.255m、层级全部网格总顶点数 >=8000，并统计发光灯珠/彩球丰富度、
      报告具体顶点与面数
    - V24_RIDE_PITCH_ROLL_ACTIVITY：骑行采样帧记录鲸鱼 pitch/roll 与团子 Body 倾角，
      若 f420..f500 整段仍完全 0 倾斜则输出 WARN
  V23 自然度与硬核几何红线：
    - V23_SAD_FACE_CLEAR_AND_HUG：f186/190/198/210/216 金标质心紧贴双掌中点 <=0.10m 且
      金标中心高度 <= BENCH_Z+0.135m（露出委屈小脸与泪珠，零飞头）
    - V23_CHUBBY_WHALE_RIDE：f404/436/468/500/520/528 双主角 >桌+2cm、团子实体与
      DS_Body 表面最近距 ∈[0.000,0.022]m 且 0 相交三角面、与圣诞帽 0 相交三角面
    - V22_NATURAL_SCALE_GUARD：全 720 帧采样 StepBlob/DSWhale Body.scale.y ∈ [0.83, 1.16]
    - V21_ARM_HAND_ATTACH：手-臂-身零脱臼 <=0.015m + Arm_L/R & Hand_L/R inherit_scale=AVERAGE

退出码：fail == 0 -> 0，否则 1。
"""

import argparse
import datetime
import json
import math
import os
import sys
import traceback

import bpy
import numpy as np
from mathutils import Vector, Matrix, kdtree
from mathutils.bvhtree import BVHTree

# ---------------------------------------------------------------------------
# 路径与冻结契约
# ---------------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

try:
    import film_spec as SPEC
except Exception as _spec_exc:  # pragma: no cover
    sys.stderr.write("[V2-DS-AUDIT-07] FATAL: cannot import src/film_spec.py: %r\n" % (_spec_exc,))
    raise

# ---- 审计阈值（严格对齐 V2-DS-AUDIT-07 任务契约）----
BENCH_Z = float(SPEC.BENCH_Z)                     # 0.820
STEP_GROUND_MIN = BENCH_Z - 0.006                 # 0.814 零穿桌
GROUND_MAX_WARN = BENCH_Z + 0.080                 # 0.900 落地窗口内明显悬空仅 WARN
FIXED_PROP_TOL = 0.005                            # 桌台固定道具 ±5mm
GIFTBOX_RATTLE_WINDOW = (217, 231)                # Act1 礼盒剧烈摇晃设计窗口

GROUND_WINDOWS = [(1, 148), (176, 392), (576, 720)]

SOCKET_Z_EXPECTED = float(SPEC.PROPS["hero_tree"]["socket_pos"][2])  # 1.640
SOCKET_Z_TOL = 0.015
JUMP_FRAME = 158
JUMP_MIN_LIFT = 0.10                              # min_z >= BENCH_Z + 0.10
JUMP_GAP_MIN = 0.28                               # 距 1.640m 树顶 >= 0.28m
BUTTON_PRESS_MIN = 0.012                          # f312 比 f1 至少下压 12mm
BUTTON_PRESS_CONTRACT = abs(float(SPEC.PROPS["token_meter"]["button_press_dz"]))  # 0.016
METER_FULL_MIN = 0.95
METER_GREEN_START = 316
METER_GREEN_END = 360

HANDOFF_POS_TOL = 0.010                           # m
HANDOFF_ROT_TOL = 0.08                            # rad
HANDOFF_SHADER_TOL = 0.02
BONE_SCALE_TOL = 0.02
BONE_LOC_TOL = 0.005
HANDOFF_CONTRACT_TOL_POS = 0.010
HANDOFF_CONTRACT_TOL_ROT = 0.02
HANDOFF_CONTRACT_TOL_SHADER = 0.02

# ---- V23/V24 大肥鱼尺寸 / 抱标露脸 / 骑鲸 / 贴贴红线 ----
WHALE_HEIGHT_MIN = 0.210                          # DSWhale 含帽总高 >= 0.21m
WHALE_HEIGHT_MAX = 0.320                          # DSWhale 含帽总高 <= 0.32m
WHALE_WIDTH_MIN = 0.195                           # v2.4 新鲸鱼体宽 (DS_Body X 跨度) >= 0.195m
WHALE_WIDTH_MAX = 0.235                           # v2.4 新鲸鱼体宽 <= 0.235m
WHALE_LENGTH_MIN = 0.270                          # v2.4 含尾总长 >= 0.27m
WHALE_LENGTH_MAX = 0.350                          # v2.4 含尾总长 <= 0.35m
WHALE_BELLY_Z_EXPECTED = 0.000                    # 肚皮最低点严格 z = 0.000m
WHALE_BELLY_Z_TOL = 0.004                         # v2.4 肚皮严格 0.000m ± 4mm
WHALE_TAIL_ROOT_HEIGHT_RATIO_MAX = 0.62           # DS_TailStem 根部中轴 <= DS_Body 高度 62%
WHALE_TAIL_CONTACT_GAP_MAX = 0.003                # 尾柄与躯干表面接触零断开 <= 3mm
WHALE_TAIL_FLUKE_XSPAN_MIN = 0.100                # 尾鳍左右对称展宽 X 跨度 >= 10cm
WHALE_TAIL_FLUKE_SYMMETRY_TOL = 0.020             # 尾鳍左右展开不对称容差 <= 2cm
V23_SAD_FACE_FRAMES = [186, 190, 198, 210, 216]
V23_SAD_FACE_PALM_DIST_MAX = 0.100                # 金标质心距 Step_Hand_L/R 中点 <= 10cm
V23_SAD_FACE_CENTER_Z_MAX_OFFSET = 0.135          # 金标中心 <= BENCH_Z + 0.135m（下巴/眼线以下）
V24_RIDE_FRAMES = [404, 436, 468, 500, 520, 528]
V23_RIDE_FRAMES = list(V24_RIDE_FRAMES)           # 兼容旧键名；v2.4 增加 f528 骑行帧
V23_RIDE_ABOVE_BENCH_MIN = 0.020                  # v2.4 动态压弯：双主角最低点 > BENCH_Z + 2cm
V23_RIDE_STEP_GAP_MIN = -0.035                    # legacy 竖直缝隙（仅记录，不再作为刚性约束）
V23_RIDE_STEP_GAP_MAX = 0.015                     # legacy 竖直缝隙（仅记录）
V23_RIDE_MAX_CENTER_DIST = 0.120                  # legacy 水平中心距参考阈值
V24_RIDE_STEP_BODY_GAP_MIN = 0.000                # 团子实体与 DS_Body 表面最近距 >= 0
V24_RIDE_STEP_BODY_GAP_MAX = 0.022                # 团子实体与 DS_Body 表面最近距 <= 2.2cm
V23_RIDE_HAT_PENETRATION_MAX = 0                  # 团子与圣诞帽网格相交三角面 == 0
V24_RIDE_BODY_PENETRATION_MAX = 0                 # 团子实体与 DS_Body 相交三角面 == 0
V24_RIDE_TILT_ACTIVITY_MIN_RAD = 1.0e-4           # 完全呆板 0 倾斜判定阈值
V24_RIDE_TILT_WINDOW = (420, 500)                 # 整段骑行倾角活跃度扫描窗口
V24_RIDE_TILT_SAMPLE_STEP = 4
# ---- V24 高定繁茂主角树工艺红线 ----
HERO_TREE_HEIGHT_MIN = 0.805
HERO_TREE_HEIGHT_MAX = 0.835
HERO_TREE_BOTTOM_TOL = 0.006                      # 底面贴桌 BENCH_Z ± 6mm
HERO_TREE_MAX_RADIUS = 0.255                      # 最大水平半径 <= 25.5cm
HERO_TREE_CRAFT_MIN_VERTS = 8000                  # 全树层级总顶点数 >= 8000
HERO_TREE_MIN_ORNAMENTS = 64                      # v2.4 高定彩球目标（低于目标输出 WARN）
HERO_TREE_MIN_LIGHTS = 110                        # v2.4 高定灯珠目标（低于目标输出 WARN）
V22_NATURAL_SCALE_MIN = 0.83                      # Body.scale.y 严格位于 [0.83, 1.16]
V22_NATURAL_SCALE_MAX = 1.16
V22_NATURAL_SCALE_BONE = "Body"
V22_NATURAL_SCALE_RIGS = [
    ("step", SPEC.STEP_BLOB["rig_name"]),
    ("whale", SPEC.DS_WHALE["rig_name"]),
]

APEX_CLICK_FRAME = 528
APEX_CLICK_POS = tuple(float(x) for x in SPEC.PROPS["gold_check"]["socket_click_pos"])  # (0.500, 0.525, 1.640)
APEX_CLICK_TOL = 0.010                            # v2.2 金勾精确入槽 <= 1cm

NUZZLE_FRAME = 612
NUZZLE_HORIZ_MAX = 0.300                         # 大肥鱼变宽后贴贴水平中心距范围 [0.17, 0.30]
NUZZLE_HORIZ_MIN = 0.170
NUZZLE_CHEEK_GAP_MAX = 0.025                      # 脸颊表面净距 <= 2.5cm
NUZZLE_INTERSECTING_TRI_MAX = 0                   # 双主角网格穿模三角面 == 0

ACT1_HIDDEN_SCALE_MAX = 0.01
ACT1_SPOT_FRAMES = [1, 158, 190, 314, 360]
ACT1_HIDDEN_PROPS = [
    ("tree_crown", "Prop_TreeCrown", "crown_alpha"),
    ("step5_cube", "Prop_Step5Cube", "cube_alpha"),
    ("title_group", "Title_Group", "title_alpha"),
]
WHALE_HIDDEN_START = 1
WHALE_HIDDEN_END = 225

ACT2_CROWN_FRAMES = [536, 700]
ACT2_CUBE_FRAMES = [568, 700]
ACT2_TITLE_FRAMES = [680, 700, 720]
TITLE_ALPHA_MIN = 0.90
VISIBLE_ALPHA_MIN = 0.02

SHOT7_START = 637
SHOT7_END = 720
SHOT7_MONO_TOL = 0.002

NDC_MIN = 0.01
NDC_MAX = 0.99

# ---- V21/V22 硬核几何质检契约（纯 CPU depsgraph 顶点评估）----
V21_ARM_HAND_FRAMES = [148, 158, 176, 186, 190, 216, 320, 450, 584, 612]
V21_ATTACH_GAP_MAX = 0.015                         # 手-臂 / 臂-身最近顶点距离 <= 15mm
V21_INHERIT_SCALE_BONES = ["Arm_L", "Arm_R", "Hand_L", "Hand_R"]
V21_INHERIT_SCALE_REQUIRED = "AVERAGE"

CATEGORY_NAMES = {
    0: "运行环境与模式",
    1: "资产/骨骼/驱动/贴图/NaN 完整性",
    2: "桌台接地与穿桌边界",
    3: "戏剧高度差与动作喜剧验证",
    4: "Act1->Act2 零跳变连续性",
    5: "大肥鱼骑乘/入槽/贴贴高难物理",
    6: "显隐防剧透纪律",
    7: "7 机位安全区与单调拉远",
    8: "8 帧故事板 NDC 构图",
    9: "V23/V24 几何硬质检与自然度红线（抱标/骑鲸/防压扁/尾柄无缝合/繁茂树/动态压弯）",
}

GEOM_TYPES = {"MESH", "CURVE", "FONT", "SURFACE", "META"}

# 核心 Shader Value 节点注册表：key -> (真实节点名, 所属 ID 类型, 首选 ID 名)
SHADER_NODE_SPECS = [
    ("step_expr", "Step_Expression", "material", "Step_Face_Expressions"),
    ("step_blink", "Step_Blink", "material", "Step_Face_Expressions"),
    ("step_blush", "Step_Blush", "material", "Step_Face_Expressions"),
    ("whale_expr", "DS_Expression", "material", "DS_Face_Expressions"),
    ("whale_blink", "DS_Blink", "material", "DS_Face_Expressions"),
    ("whale_aura", "DS_Aura", "material", "DS_Aura_Glow"),
    ("meter_fill", "meter_fill", "material", "MAT_TokenMeter_LED"),
    ("meter_hue", "meter_hue", "material", "MAT_TokenMeter_LED"),
    ("button_hue", "button_hue", "material", "MAT_ResetButtonCap"),
    ("box_inner_glow", "box_inner_glow", "material", "MAT_BoxInnerGlow"),
    ("gold_glow", "gold_glow", "material", "MAT_GoldCheckSatin"),
    ("ribbon_alpha", "ribbon_alpha", "group", "CTRL_ResetRibbon"),
    ("crown_alpha", "crown_alpha", "group", "CTRL_TreeCrown"),
    ("cube_alpha", "cube_alpha", "group", "CTRL_Step5Cube"),
    ("tree_power", "tree_power", "group", "CTRL_HeroTree"),
    ("title_alpha", "title_alpha", "group", "CTRL_TitleReveal"),
]

REQUIRED_STAGE_OBJECTS = [
    ("hero_tree", "Prop_HeroTree"),
    ("tree_socket", "Prop_TreeSocket"),
    ("tree_crown", "Prop_TreeCrown"),
    ("nameplate", "Prop_Nameplate"),
    ("token_meter", "Prop_TokenMeter"),
    ("reset_button_base", "Prop_ResetButtonBase"),
    ("reset_button_cap", "Prop_ResetButtonCap"),
    ("gift_box", "Prop_GiftBox"),
    ("gift_lid", "Prop_GiftLid"),
    ("gift_bow", "Prop_GiftBow"),
    ("gold_check", "Prop_GoldCheck"),
    ("reset_ribbon", "Prop_ResetRibbon"),
    ("step5_cube", "Prop_Step5Cube"),
    ("title_group", "Title_Group"),
]

STARDUST_EXPECTED = ["Step5Cube_Stardust_%03d" % i for i in range(1, int(SPEC.PROPS["step5_cube"]["stardust_count"]) + 1)]

FIXED_BENCH_PROPS = [
    ("hero_tree", "Prop_HeroTree"),
    ("nameplate", "Prop_Nameplate"),
    ("token_meter", "Prop_TokenMeter"),
    ("reset_button_base", "Prop_ResetButtonBase"),
    ("gift_box", "Prop_GiftBox"),
]

HANDOFF_OBJECTS = ["StepBlob_Rig", "DSWhale_Rig", "Prop_GoldCheck", "Prop_GiftLid"]
HANDOFF_SNAPSHOT_EXTRA = ["Prop_ResetButtonCap"]
HANDOFF_MESH_SCALE_OBJECTS = ["Step_Tear_L", "Step_Sparkle_L", "Step_Sparkle_R"]


def _build_sample_frames():
    frames = set(int(f) for f in SPEC.KEY_BEATS.values())
    frames.update(range(1, 721, 12))
    frames.add(1)
    frames.add(720)
    frames.add(int(SPEC.ACT2_START))
    for shot in SPEC.SHOTS:
        frames.add(int(shot["start"]))
        frames.add(int(shot["end"]))
    for frame, _ in SPEC.STORYBOARD_FRAMES:
        frames.add(int(frame))
    for a, b in GROUND_WINDOWS:
        frames.add(int(a))
        frames.add(int(b))
    return sorted(f for f in frames if 1 <= f <= 720)


SAMPLE_FRAMES = _build_sample_frames()
GROUND_FRAMES = [
    f for f in SAMPLE_FRAMES
    if any(a <= f <= b for a, b in GROUND_WINDOWS)
]
NAN_FRAMES = sorted(set(
    [int(f) for f in SPEC.KEY_BEATS.values()]
    + [int(f) for f, _ in SPEC.STORYBOARD_FRAMES]
    + [1, 360, 361, 720]
))


def _build_v22_natural_scale_frames():
    """全 720 帧扫描采样：每 6 帧 + 所有叙事关键节拍 + 边界/V22 检查帧。"""
    frames = set(range(int(SPEC.FRAME_START), int(SPEC.FRAME_END) + 1, 6))
    frames.update(int(f) for f in SPEC.KEY_BEATS.values())
    frames.update(int(f) for f, _ in SPEC.STORYBOARD_FRAMES)
    frames.update([
        int(SPEC.FRAME_START), int(SPEC.ACT1_END), int(SPEC.ACT2_START), int(SPEC.FRAME_END),
    ])
    frames.update(V23_SAD_FACE_FRAMES)
    frames.update(V23_RIDE_FRAMES)
    return sorted(f for f in frames if int(SPEC.FRAME_START) <= f <= int(SPEC.FRAME_END))


V22_NATURAL_SCALE_FRAMES = _build_v22_natural_scale_frames()

# 8 帧故事板中“当镜主角”策略：FAIL = 强制入画，WARN = 可选提示，SKIP = 按设计隐藏/不参演
NDC_STEP_POLICY = {
    48: "FAIL", 158: "FAIL", 190: "FAIL", 314: "WARN",
    436: "FAIL", 528: "FAIL", 594: "FAIL", 700: "FAIL", 720: "WARN",
}
NDC_WHALE_POLICY = {
    48: "SKIP", 158: "SKIP", 190: "SKIP", 314: "FAIL",
    436: "FAIL", 528: "FAIL", 594: "WARN", 700: "FAIL", 720: "WARN",
}
NDC_GOLD_POLICY = {
    48: "WARN", 158: "FAIL", 190: "FAIL", 314: "WARN",
    436: "FAIL", 528: "FAIL", 594: "FAIL", 700: "FAIL", 720: "WARN",
}
NDC_CUBE_WARN_FRAMES = [594, 700]                 # 故事板 S6 要求晶体清晰，仅作 WARN 提示
NDC_TITLE_FRAMES = [700, 720]


# ---------------------------------------------------------------------------
# 数值与几何工具
# ---------------------------------------------------------------------------
_LOCAL_VERTS_CACHE = {}
_STATIC_GEOM_CACHE = {}


def _py_value(v):
    """把 numpy / mathutils 数值安全转成 JSON 可序列化 Python 类型。"""
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, Vector):
        return [round(float(x), 6) for x in v]
    if isinstance(v, Matrix):
        return [[round(float(x), 6) for x in row] for row in v]
    if isinstance(v, float):
        if not math.isfinite(v):
            return str(v)
        return round(v, 6)
    if isinstance(v, (list, tuple)):
        return [_py_value(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _py_value(x) for k, x in v.items()}
    return v


def _wrap_pi(angle):
    return (float(angle) + math.pi) % (2.0 * math.pi) - math.pi


def _euler_diff(a, b):
    diffs = [abs(_wrap_pi(float(b[i]) - float(a[i]))) for i in range(3)]
    return max(diffs), diffs


def _fmt3(t):
    return "(%.4f, %.4f, %.4f)" % (float(t[0]), float(t[1]), float(t[2]))


def _iter_hierarchy(root):
    """递归遍历 root 及其全部子物体（含 root 本身），带去重防环。"""
    if root is None:
        return
    seen = set()
    stack = [root]
    while stack:
        obj = stack.pop()
        if obj is None:
            continue
        key = obj.as_pointer()
        if key in seen:
            continue
        seen.add(key)
        yield obj
        try:
            children = list(obj.children)
        except Exception:
            children = []
        stack.extend(children)


def _mesh_vertices_array(me):
    n = len(me.vertices)
    if n == 0:
        return np.zeros((0, 3), dtype=np.float64)
    raw = np.empty(n * 3, dtype=np.float32)
    me.vertices.foreach_get("co", raw)
    return raw.reshape(n, 3).astype(np.float64)


def _local_mesh_vertices(mesh):
    """原始/无修改器 MESH 本地顶点缓存。"""
    key = mesh.as_pointer()
    cached = _LOCAL_VERTS_CACHE.get(key)
    if cached is not None:
        return cached
    arr = _mesh_vertices_array(mesh)
    _LOCAL_VERTS_CACHE[key] = arr
    return arr


def _transform_points(arr, m):
    """等价于 (m @ vec) 的向量化变换；手写 3x3 乘法避开 Apple Accelerate matmul 误报警告。"""
    if arr.shape[0] == 0:
        return arr
    if not np.isfinite(m).all():
        return np.full(arr.shape, np.nan, dtype=np.float64)
    if not np.isfinite(arr).all():
        return np.full(arr.shape, np.nan, dtype=np.float64)
    return (
        arr[:, 0:1] * m[:3, 0][None, :]
        + arr[:, 1:2] * m[:3, 1][None, :]
        + arr[:, 2:3] * m[:3, 2][None, :]
        + m[:3, 3][None, :]
    )


def _world_vertices(obj, depsgraph):
    """返回物体经求值（含修改器/骨骼变形）后的世界空间顶点 Nx3 ndarray。

    性能优化：
      * 无修改器 MESH 直接使用本地顶点缓存 + 世界矩阵；
      * 有修改器 MESH 直接读取 evaluated_get(dg).data（Blender 4.3 已是求值后网格）；
      * 无修改器 CURVE/FONT 首次 to_mesh() 后缓存本地顶点，后续只做矩阵变换。
    """
    if obj is None:
        return None
    try:
        eobj = obj.evaluated_get(depsgraph)
    except Exception:
        return None
    if eobj is None:
        return None

    if eobj.type == "MESH":
        me = eobj.data
        if me is None:
            return None
        try:
            if len(eobj.modifiers) == 0:
                arr = _local_mesh_vertices(me)
            else:
                arr = _mesh_vertices_array(me)
            if arr.shape[0] == 0:
                return arr
            m = np.array(eobj.matrix_world, dtype=np.float64)
            return _transform_points(arr, m)
        except Exception:
            return None

    if eobj.type not in GEOM_TYPES:
        return None

    cache_key = None
    try:
        if len(eobj.modifiers) == 0 and eobj.data is not None:
            cache_key = (eobj.type, eobj.data.as_pointer())
        if cache_key is not None:
            cached = _STATIC_GEOM_CACHE.get(cache_key)
            if cached is not None:
                if cached.shape[0] == 0:
                    return cached
                m = np.array(eobj.matrix_world, dtype=np.float64)
                return _transform_points(cached, m)
    except Exception:
        cache_key = None

    me = None
    try:
        me = eobj.to_mesh()
        if me is None:
            return None
        arr = _mesh_vertices_array(me)
        if cache_key is not None:
            _STATIC_GEOM_CACHE[cache_key] = arr
        if arr.shape[0] == 0:
            return arr
        m = np.array(eobj.matrix_world, dtype=np.float64)
        return _transform_points(arr, m)
    except Exception:
        return None
    finally:
        if me is not None:
            try:
                eobj.to_mesh_clear()
            except Exception:
                pass


def _collect_points(objects, depsgraph):
    chunks = []
    for obj in objects:
        if obj is None or obj.type not in GEOM_TYPES:
            continue
        pts = _world_vertices(obj, depsgraph)
        if pts is not None and pts.size:
            chunks.append(pts)
    if not chunks:
        return np.zeros((0, 3), dtype=np.float64)
    return np.concatenate(chunks, axis=0)


def _hierarchy_points(root, depsgraph):
    if root is None:
        return np.zeros((0, 3), dtype=np.float64)
    objs = [o for o in _iter_hierarchy(root) if o.type in GEOM_TYPES]
    return _collect_points(objs, depsgraph)


def _aabb(pts):
    if pts is None or pts.shape[0] == 0:
        return None, None, None
    mn = pts.min(axis=0)
    mx = pts.max(axis=0)
    return mn, mx, (mn + mx) * 0.5


def _min_vertex_distance(pts_a, pts_b):
    """两组世界空间顶点之间的最小欧氏距离（KDTree 最近顶点查询）。

    返回 float；任一组为空/含 NaN/Inf 或查询失败返回 None。
    """
    if pts_a is None or pts_b is None:
        return None
    if pts_a.shape[0] == 0 or pts_b.shape[0] == 0:
        return None
    if not (np.isfinite(pts_a).all() and np.isfinite(pts_b).all()):
        return None
    # 在较小点集上建树、对较大点集查询，降低 Python 侧插入次数
    if pts_a.shape[0] <= pts_b.shape[0]:
        build, query = pts_a, pts_b
    else:
        build, query = pts_b, pts_a
    try:
        tree = kdtree.KDTree(build.shape[0])
        for i in range(build.shape[0]):
            tree.insert((float(build[i, 0]), float(build[i, 1]), float(build[i, 2])), i)
        tree.balance()
        best = float("inf")
        for j in range(query.shape[0]):
            _co, _idx, dist = tree.find(
                (float(query[j, 0]), float(query[j, 1]), float(query[j, 2])))
            d = float(dist)
            if d < best:
                best = d
        return best if math.isfinite(best) else None
    except Exception:
        return None


def _rest_local_points(objects):
    """返回一组 MESH 对象在父级（rig）静止坐标系下的顶点云（不应用骨骼姿态）。

    用于资产级尺寸契约检查：绕开动作层/隐藏状态，直接测量网格原始建模尺寸。
    """
    chunks = []
    for obj in objects:
        if obj is None or obj.type != "MESH" or obj.data is None:
            continue
        try:
            arr = _local_mesh_vertices(obj.data)
            if arr.shape[0] == 0:
                continue
            # 不依赖 depsgraph/缓存矩阵（打开 .blend 后未触发 frame_set 时 matrix_local
            # 可能仍是单位矩阵）；直接用存储的矩阵分解属性重建相对父 rig 的静止变换。
            basis = obj.matrix_basis.copy()
            parent_inv = obj.matrix_parent_inverse.copy() if obj.parent is not None else Matrix.Identity(4)
            mat = np.array(parent_inv @ basis, dtype=np.float64)
            pts = _transform_points(arr, mat)
            if pts.shape[0] == 0 or not np.isfinite(pts).all():
                return np.full((1, 3), np.nan, dtype=np.float64)
            chunks.append(pts)
        except Exception:
            return np.full((1, 3), np.nan, dtype=np.float64)
    if not chunks:
        return np.zeros((0, 3), dtype=np.float64)
    return np.concatenate(chunks, axis=0)


def _rest_local_mesh_data(objects):
    """返回一组 MESH 对象在父级（rig）静止坐标系下的顶点/面数据（不应用骨骼姿态/动画）。

    用于纯 CPU 资产级几何检查：BVH 相交/表面净距、材质无缝与轮廓测量不依赖帧求值。
    返回 dict: verts (list[tuple]), faces (list[tuple[int,...]]), points (Nx3 ndarray),
    object_names, errors。
    """
    verts = []
    faces = []
    chunks = []
    object_names = []
    errors = []
    for obj in objects:
        if obj is None or obj.type != "MESH" or obj.data is None:
            continue
        try:
            me = obj.data
            arr = _local_mesh_vertices(me)
            if arr.shape[0] == 0:
                errors.append("%s(empty)" % obj.name)
                continue
            basis = obj.matrix_basis.copy()
            parent_inv = obj.matrix_parent_inverse.copy() if obj.parent is not None else Matrix.Identity(4)
            mat = np.array(parent_inv @ basis, dtype=np.float64)
            pts = _transform_points(arr, mat)
            if pts.shape[0] == 0 or not np.isfinite(pts).all():
                errors.append("%s(NaN/Inf)" % obj.name)
                continue
            base = len(verts)
            verts.extend((float(p[0]), float(p[1]), float(p[2])) for p in pts)
            for poly in me.polygons:
                if len(poly.vertices) >= 3:
                    faces.append(tuple(base + int(i) for i in poly.vertices))
            chunks.append(pts)
            object_names.append(obj.name)
        except Exception as exc:
            errors.append("%s(%r)" % (obj.name, exc))
    points = np.concatenate(chunks, axis=0) if chunks else np.zeros((0, 3), dtype=np.float64)
    return {
        "verts": verts,
        "faces": faces,
        "points": points,
        "object_names": object_names,
        "errors": errors,
    }


_LIGHT_KEYWORDS = ("light", "bulb", "lamp", "glow", "emiss", "led")
_ORNAMENT_KEYWORDS = ("ornament", "orn_", "bauble", "ball", "sphere")
_DECORATION_EXCLUDE_KEYWORDS = (
    "socket", "holder", "cap", "base", "wire", "string", "cord", "hook", "stem",
)


def _has_any_keyword(text, keywords):
    low = (text or "").lower()
    return any(k in low for k in keywords)


def _mesh_component_stats(obj):
    """把 MESH 按连通分量拆分为独立装饰岛（用于统计合并网格里的灯珠/彩球数量）。"""
    if obj is None or obj.type != "MESH" or obj.data is None:
        return []
    me = obj.data
    n = len(me.vertices)
    if n == 0:
        return []
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    try:
        for edge in me.edges:
            a, b = edge.vertices
            union(int(a), int(b))
    except Exception:
        pass
    comp_verts = {}
    for i in range(n):
        r = find(i)
        comp_verts.setdefault(r, []).append(i)
    comp_faces = {}
    comp_mat = {}
    mat_names = [m.name if m is not None else "" for m in me.materials]
    try:
        for poly in me.polygons:
            if not poly.vertices:
                continue
            r = find(int(poly.vertices[0]))
            comp_faces[r] = comp_faces.get(r, 0) + 1
            if r not in comp_mat:
                mi = int(poly.material_index)
                comp_mat[r] = mat_names[mi] if 0 <= mi < len(mat_names) else ""
    except Exception:
        pass
    coords = np.empty(n * 3, dtype=np.float32)
    try:
        me.vertices.foreach_get("co", coords)
    except Exception:
        return []
    coords = coords.reshape(n, 3).astype(np.float64)
    out = []
    for r, idxs in comp_verts.items():
        pts = coords[idxs]
        mn = pts.min(axis=0)
        mx = pts.max(axis=0)
        extent = float(np.max(mx - mn))
        out.append({
            "vertex_count": int(len(idxs)),
            "face_count": int(comp_faces.get(r, 0)),
            "extent": extent,
            "centroid": tuple(float(v) for v in ((mn + mx) * 0.5)),
            "material_name": comp_mat.get(r, ""),
        })
    return out


def _analyze_tree_decoration_counts(meshes):
    """统计 HeroTree 层级下发光灯珠与圣诞彩球丰富度（兼容独立对象与 bmesh 合并网格）。"""
    ornament_count = 0
    light_count = 0
    breakdown = []
    for obj in meshes:
        if obj is None or obj.type != "MESH" or obj.data is None:
            continue
        obj_name = obj.name or ""
        mat_names = [m.name if m is not None else "" for m in obj.data.materials]
        mat_is_light_any = any(_has_any_keyword(m, _LIGHT_KEYWORDS) for m in mat_names)
        mat_is_ornament_any = any(_has_any_keyword(m, _ORNAMENT_KEYWORDS) for m in mat_names)
        obj_excluded = _has_any_keyword(obj_name, _DECORATION_EXCLUDE_KEYWORDS)
        if obj_excluded and not (mat_is_light_any or mat_is_ornament_any):
            continue
        name_is_light = _has_any_keyword(obj_name, _LIGHT_KEYWORDS) or mat_is_light_any
        name_is_ornament = _has_any_keyword(obj_name, _ORNAMENT_KEYWORDS) or mat_is_ornament_any
        if not (name_is_light or name_is_ornament):
            continue
        obj_lights = 0
        obj_ornaments = 0
        comps = _mesh_component_stats(obj)
        for comp in comps:
            mname = comp["material_name"]
            mat_light = _has_any_keyword(mname, _LIGHT_KEYWORDS)
            mat_orn = _has_any_keyword(mname, _ORNAMENT_KEYWORDS)
            extent = float(comp["extent"])
            if mat_light and not mat_orn:
                is_light, is_orn = True, False
            elif mat_orn and not mat_light:
                is_light, is_orn = False, True
            elif name_is_light and not name_is_ornament:
                is_light, is_orn = True, False
            elif name_is_ornament and not name_is_light:
                is_light, is_orn = False, True
            else:
                is_light, is_orn = mat_light, mat_orn
            if is_light and 0.0025 <= extent <= 0.025:
                obj_lights += 1
            elif is_orn and 0.0080 <= extent <= 0.055:
                obj_ornaments += 1
        light_count += obj_lights
        ornament_count += obj_ornaments
        if obj_lights or obj_ornaments:
            breakdown.append({
                "mesh": obj_name,
                "components": len(comps),
                "lights": obj_lights,
                "ornaments": obj_ornaments,
                "materials": mat_names,
            })
    return ornament_count, light_count, breakdown


def _collect_world_mesh_data(objects, depsgraph):
    """收集一组几何对象在指定 depsgraph 下的世界顶点/多边形面，用于 BVH 碰撞与表面净距。

    返回 dict: verts (list[tuple]), faces (list[tuple[int,...]]), points (Nx3 ndarray),
    object_names, errors。
    """
    verts = []
    faces = []
    chunks = []
    object_names = []
    errors = []
    for obj in objects:
        if obj is None or obj.type not in GEOM_TYPES:
            continue
        meshes_to_clear = []
        try:
            eobj = obj.evaluated_get(depsgraph)
            if eobj is None or eobj.type not in GEOM_TYPES:
                errors.append("%s(eval_missing)" % obj.name)
                continue
            me = None
            if eobj.type == "MESH":
                me = eobj.data
            else:
                me = eobj.to_mesh()
                meshes_to_clear.append(eobj)
            if me is None:
                errors.append("%s(mesh_none)" % obj.name)
                continue
            arr = _mesh_vertices_array(me)
            if arr.shape[0] == 0:
                errors.append("%s(empty)" % obj.name)
                continue
            try:
                mat = np.array(eobj.matrix_world, dtype=np.float64)
            except Exception:
                mat = np.eye(4, dtype=np.float64)
            pts = _transform_points(arr, mat)
            if not np.isfinite(pts).all():
                errors.append("%s(NaN/Inf)" % obj.name)
                continue
            base = len(verts)
            verts.extend((float(p[0]), float(p[1]), float(p[2])) for p in pts)
            for poly in me.polygons:
                if len(poly.vertices) >= 3:
                    faces.append(tuple(base + int(i) for i in poly.vertices))
            chunks.append(pts)
            object_names.append(obj.name)
        except Exception as exc:
            errors.append("%s(%r)" % (obj.name, exc))
        finally:
            for eobj in meshes_to_clear:
                try:
                    eobj.to_mesh_clear()
                except Exception:
                    pass
    points = np.concatenate(chunks, axis=0) if chunks else np.zeros((0, 3), dtype=np.float64)
    return {
        "verts": verts,
        "faces": faces,
        "points": points,
        "object_names": object_names,
        "errors": errors,
    }


def _bvh_overlap_count(verts_a, faces_a, verts_b, faces_b):
    """返回两组三角/多边形面的相交对数；无法构建 BVH 时返回 None。"""
    if not verts_a or not faces_a or not verts_b or not faces_b:
        return None
    try:
        tree_a = BVHTree.FromPolygons(verts_a, faces_a)
        tree_b = BVHTree.FromPolygons(verts_b, faces_b)
        return len(tree_a.overlap(tree_b))
    except Exception:
        return None


def _bvh_surface_distance(verts_a, faces_a, verts_b, faces_b):
    """两组网格的最小表面净距；存在相交时返回 0.0；失败返回 None。"""
    if not verts_a or not faces_a or not verts_b or not faces_b:
        return None
    try:
        tree_a = BVHTree.FromPolygons(verts_a, faces_a)
        tree_b = BVHTree.FromPolygons(verts_b, faces_b)
        if tree_a.overlap(tree_b):
            return 0.0
        best = float("inf")
        for v in verts_a:
            hit = tree_b.find_nearest(v)
            if hit is not None and hit[3] is not None and math.isfinite(float(hit[3])):
                best = min(best, float(hit[3]))
        for v in verts_b:
            hit = tree_a.find_nearest(v)
            if hit is not None and hit[3] is not None and math.isfinite(float(hit[3])):
                best = min(best, float(hit[3]))
        return best if math.isfinite(best) else None
    except Exception:
        return None


def _rig_meshes(rig, collection=None):
    out = []
    seen = set()
    if rig is not None:
        for obj in _iter_hierarchy(rig):
            if obj.type == "MESH" and obj.as_pointer() not in seen:
                seen.add(obj.as_pointer())
                out.append(obj)
    if collection is not None:
        try:
            all_objs = list(collection.all_objects)
        except Exception:
            all_objs = []
        for obj in all_objs:
            if obj.type != "MESH" or obj.as_pointer() in seen:
                continue
            try:
                if any(m.type == "ARMATURE" and m.object == rig for m in obj.modifiers):
                    seen.add(obj.as_pointer())
                    out.append(obj)
            except Exception:
                pass
    return out


def _discover_shader_nodes():
    found = {}
    for key, node_name, id_kind, id_name in SHADER_NODE_SPECS:
        node = None
        if id_kind == "material":
            mat = bpy.data.materials.get(id_name)
            if mat is not None and mat.node_tree is not None:
                node = mat.node_tree.nodes.get(node_name)
            if node is None:
                for mat in bpy.data.materials:
                    if mat.node_tree is None:
                        continue
                    cand = mat.node_tree.nodes.get(node_name)
                    if cand is not None:
                        node = cand
                        break
        else:
            ng = bpy.data.node_groups.get(id_name)
            if ng is not None:
                node = ng.nodes.get(node_name)
            if node is None:
                for ng in bpy.data.node_groups:
                    cand = ng.nodes.get(node_name)
                    if cand is not None:
                        node = cand
                        break
        found[key] = node
    return found


def _socket_value_at(node, frame):
    """读取 ShaderNodeValue 输出在指定帧的数值：优先 DC 曲线求值，避免依赖帧刷新。"""
    if node is None:
        return None
    try:
        sock = node.outputs[0]
    except Exception:
        return None
    idb = node.id_data
    ad = getattr(idb, "animation_data", None)
    if ad is not None:
        action = getattr(ad, "action", None)
        if action is not None:
            try:
                path = sock.path_from_id("default_value")
            except Exception:
                path = None
            if path is not None:
                try:
                    fcurves = action.fcurves
                except Exception:
                    fcurves = []
                for fc in fcurves:
                    if fc.data_path == path and fc.array_index == 0:
                        try:
                            return float(fc.evaluate(float(frame)))
                        except Exception:
                            break
    try:
        return float(sock.default_value)
    except Exception:
        return None


def _object_fcurve_value(obj, data_path, index, frame):
    """读取对象属性（如 location[i] / scale[i] / hide_render）在指定帧的曲线值；无曲线返回当前属性值。"""
    ad = getattr(obj, "animation_data", None)
    if ad is not None:
        action = getattr(ad, "action", None)
        if action is not None:
            try:
                fcurves = action.fcurves
            except Exception:
                fcurves = []
            for fc in fcurves:
                if fc.data_path == data_path and fc.array_index == index:
                    try:
                        return float(fc.evaluate(float(frame)))
                    except Exception:
                        break
    try:
        val = getattr(obj, data_path)
        if index is None:
            return float(val)
        return float(val[index])
    except Exception:
        return float("nan")


# ---------------------------------------------------------------------------
# 审计记录器
# ---------------------------------------------------------------------------
class AuditRecorder:
    def __init__(self):
        self.checks = []
        self.fatal_errors = []

    def add(self, cid, category, status, frame, detail, metrics=None, objects=None):
        status = str(status).upper()
        if status not in {"PASS", "FAIL", "WARN", "INFO"}:
            status = "INFO"
        entry = {
            "id": str(cid),
            "category": int(category),
            "category_name": CATEGORY_NAMES.get(int(category), "meta"),
            "status": status,
            "frame": frame if isinstance(frame, (int, str)) else str(frame),
            "detail": str(detail),
        }
        if metrics is not None:
            entry["metrics"] = _py_value(metrics)
        if objects is not None:
            entry["objects"] = _py_value(objects)
        self.checks.append(entry)
        return entry

    def add_fatal(self, message):
        self.fatal_errors.append(str(message))
        self.add("FATAL", 0, "FAIL", "all", str(message))

    def summarize(self):
        summary = {"pass": 0, "fail": 0, "warn": 0, "info": 0, "total": len(self.checks)}
        for c in self.checks:
            key = c["status"].lower()
            if key in summary:
                summary[key] += 1
        by_cat = {}
        for cat, name in CATEGORY_NAMES.items():
            by_cat[str(cat)] = {
                "name": name,
                "pass": 0, "fail": 0, "warn": 0, "info": 0, "total": 0,
            }
        for c in self.checks:
            cat_key = str(c["category"])
            bucket = by_cat.setdefault(cat_key, {
                "name": c["category_name"],
                "pass": 0, "fail": 0, "warn": 0, "info": 0, "total": 0,
            })
            status_key = c["status"].lower()
            if status_key in bucket:
                bucket[status_key] += 1
            bucket["total"] += 1
        return summary, by_cat


# ---------------------------------------------------------------------------
# 审计器主体
# ---------------------------------------------------------------------------
class ContactAuditor:
    def __init__(self, scene, mode, blend_requested, blend_exists, blend_loaded, recorder):
        self.scene = scene
        self.mode = mode
        self.blend_requested = blend_requested
        self.blend_exists = blend_exists
        self.blend_loaded = blend_loaded
        self.rec = recorder
        self.shader_nodes = _discover_shader_nodes()
        self._frame_dg = None

    # ---- 基础求值辅助 ----
    def set_frame(self, frame):
        frame = int(frame)
        self.scene.frame_set(frame)
        dg = bpy.context.evaluated_depsgraph_get()
        self._frame_dg = dg
        return dg

    def eobj(self, obj, dg):
        if obj is None:
            return None
        try:
            return obj.evaluated_get(dg)
        except Exception:
            return obj

    def obj_world_matrix(self, obj, dg):
        eo = self.eobj(obj, dg)
        if eo is None:
            return None
        try:
            return eo.matrix_world.copy()
        except Exception:
            return None

    def pose_bone_euler(self, rig_name, bone_name, dg):
        """读取指定骨骼在当前帧的局部 XYZ Euler（纯 CPU，缺失返回 None）。"""
        rig = bpy.data.objects.get(rig_name)
        if rig is None or rig.type != "ARMATURE":
            return None
        erig = self.eobj(rig, dg)
        if erig is None:
            erig = rig
        try:
            pb = erig.pose.bones.get(bone_name)
        except Exception:
            pb = None
        if pb is None:
            return None
        try:
            return (float(pb.rotation_euler[0]), float(pb.rotation_euler[1]), float(pb.rotation_euler[2]))
        except Exception:
            return None

    def object_rotation_euler(self, obj, dg):
        if obj is None:
            return None
        eo = self.eobj(obj, dg)
        if eo is None:
            eo = obj
        try:
            return (float(eo.rotation_euler[0]), float(eo.rotation_euler[1]), float(eo.rotation_euler[2]))
        except Exception:
            return None

    def object_hidden_reason(self, obj, dg):
        """返回 (is_hidden, detail_str)；满足 hide_render==True 或最大缩放<=0.01 即隐藏。"""
        eo = self.eobj(obj, dg)
        if eo is None:
            return True, "missing"
        hide_render = bool(getattr(eo, "hide_render", False))
        try:
            scale = eo.matrix_world.to_scale()
            max_scale = max(abs(float(s)) for s in scale)
        except Exception:
            max_scale = float("nan")
        hidden = hide_render or (math.isfinite(max_scale) and max_scale <= ACT1_HIDDEN_SCALE_MAX)
        detail = "hide_render=%s max_scale=%.5f" % (hide_render, max_scale)
        return hidden, detail

    def visible_geom_count(self, root, dg):
        count = 0
        visible_names = []
        for obj in _iter_hierarchy(root):
            if obj.type not in GEOM_TYPES:
                continue
            eo = self.eobj(obj, dg)
            if eo is None:
                continue
            hide = bool(getattr(eo, "hide_render", False))
            try:
                sc = max(abs(float(s)) for s in eo.matrix_world.to_scale())
            except Exception:
                sc = 0.0
            if (not hide) and sc > ACT1_HIDDEN_SCALE_MAX:
                count += 1
                if len(visible_names) < 4:
                    visible_names.append(obj.name)
        return count, visible_names

    def _visible_mesh_count(self, meshes, dg):
        count = 0
        names = []
        for obj in meshes or []:
            eo = self.eobj(obj, dg)
            if eo is None:
                continue
            hide = bool(getattr(eo, "hide_render", False))
            try:
                sc = max(abs(float(s)) for s in eo.matrix_world.to_scale())
            except Exception:
                sc = 0.0
            if (not hide) and sc > ACT1_HIDDEN_SCALE_MAX:
                count += 1
                if len(names) < 4:
                    names.append(obj.name)
        return count, names

    # =======================================================================
    # C1 资产/骨骼/驱动/贴图/NaN 完整性
    # =======================================================================
    def audit_category_1(self):
        rec = self.rec
        # 1.1 Collections
        col_duo = bpy.data.collections.get("Hero_Step_Duo")
        col_stage = bpy.data.collections.get("Hero_Step_Stage")
        missing_cols = [n for n, c in (("Hero_Step_Duo", col_duo), ("Hero_Step_Stage", col_stage)) if c is None]
        rec.add(
            "C1_collections", 1, "PASS" if not missing_cols else "FAIL", "all",
            "Collections present: Hero_Step_Duo (%d objects), Hero_Step_Stage (%d objects)" % (
                len(col_duo.all_objects) if col_duo else 0,
                len(col_stage.all_objects) if col_stage else 0,
            ) if not missing_cols else "Missing required collection(s): %s" % ", ".join(missing_cols),
            {"missing": missing_cols},
        )

        # 1.1b 时间轴冻结契约（1..720 @ 24fps）
        try:
            fs = int(self.scene.frame_start)
            fe = int(self.scene.frame_end)
            fps = float(self.scene.render.fps) / (float(self.scene.render.fps_base) or 1.0)
        except Exception:
            fs, fe, fps = -1, -1, -1.0
        timeline_ok = (
            fs == int(SPEC.FRAME_START) and fe == int(SPEC.FRAME_END)
            and abs(fps - float(SPEC.FPS)) < 1e-6
        )
        rec.add(
            "C1_timeline_contract", 1, "PASS" if timeline_ok else "FAIL", "all",
            "Scene timeline: frame_start=%d (expected %d), frame_end=%d (expected %d), fps=%.3f (expected %d)%s" % (
                fs, int(SPEC.FRAME_START), fe, int(SPEC.FRAME_END), fps, int(SPEC.FPS),
                "" if timeline_ok else " -> FROZEN TIMELINE CONTRACT VIOLATED",
            ),
            {
                "frame_start": fs, "frame_end": fe, "fps": fps,
                "expected_start": int(SPEC.FRAME_START),
                "expected_end": int(SPEC.FRAME_END),
                "expected_fps": int(SPEC.FPS),
            },
        )

        # 1.2 Rigs + bones (12 + 8)
        for cid, rig_name, spec_bones, coll in (
            ("C1_rig_step", SPEC.STEP_BLOB["rig_name"], SPEC.STEP_BLOB["bones"], col_duo),
            ("C1_rig_whale", SPEC.DS_WHALE["rig_name"], SPEC.DS_WHALE["bones"], col_duo),
        ):
            rig = bpy.data.objects.get(rig_name)
            if rig is None:
                rec.add(cid, 1, "FAIL", "all", "Missing required rig object: %s" % rig_name)
                continue
            if rig.type != "ARMATURE":
                rec.add(cid, 1, "FAIL", "all", "%s type is %s, expected ARMATURE" % (rig_name, rig.type))
                continue
            actual = set(b.name for b in rig.data.bones)
            expected = set(spec_bones)
            missing = sorted(expected - actual)
            extra = sorted(actual - expected)
            in_col = True
            try:
                if coll is not None:
                    in_col = rig.name in set(o.name for o in coll.all_objects)
            except Exception:
                in_col = False
            ok = (not missing) and (not extra) and len(rig.data.bones) == len(spec_bones) and in_col
            rec.add(
                cid, 1, "PASS" if ok else "FAIL", "all",
                "%s: %d bones (expected %d)%s; missing=%s extra=%s; in_collection=%s" % (
                    rig_name, len(rig.data.bones), len(spec_bones),
                    " [OK]" if ok else " [MISMATCH]", missing, extra, in_col,
                ),
                {"bone_count": len(rig.data.bones), "missing": missing, "extra": extra, "in_collection": in_col},
            )

        # 1.2b DSWhale「大肥鱼」静止尺寸契约：含帽高度 0.21..0.32m、体宽 0.195..0.235m、
        # 含尾长 0.27..0.35m，肚皮最低点严格 0.000m ± 0.004m
        whale_rig_c1 = bpy.data.objects.get(SPEC.DS_WHALE["rig_name"])
        whale_meshes_c1 = _rig_meshes(whale_rig_c1, col_duo) if whale_rig_c1 is not None else []
        cid_whale_dims = "C1_whale_dimensions"
        if whale_rig_c1 is None or not whale_meshes_c1:
            rec.add(
                cid_whale_dims, 1, "FAIL", "all",
                "DSWhale rig or meshes missing for dimension contract (rig=%s, meshes=%d)" % (
                    whale_rig_c1 is not None, len(whale_meshes_c1)),
            )
        else:
            # DS_AuraShell 是透明光晕外壳（略大于躯干），不代表实际建模尺寸；其余鲸鱼网格均纳入。
            dim_meshes = [o for o in whale_meshes_c1 if "aura" not in o.name.lower()]
            dim_pts = _rest_local_points(dim_meshes)
            if dim_pts.shape[0] == 0 or not np.isfinite(dim_pts).all():
                rec.add(
                    cid_whale_dims, 1, "FAIL", "all",
                    "DSWhale rest geometry points empty or non-finite (%d meshes: %s)" % (
                        len(dim_meshes), ", ".join(o.name for o in dim_meshes[:12])),
                )
            else:
                belly_min_z = float(dim_pts[:, 2].min())
                top_max_z = float(dim_pts[:, 2].max())
                whale_height = top_max_z - belly_min_z
                whale_length = float(dim_pts[:, 1].max() - dim_pts[:, 1].min())
                body_obj_c1 = bpy.data.objects.get("DS_Body")
                body_pts_c1 = (
                    _rest_local_points([body_obj_c1]) if body_obj_c1 is not None else np.zeros((0, 3))
                )
                if (body_pts_c1.shape[0] > 0 and np.isfinite(body_pts_c1).all()):
                    whale_width = float(body_pts_c1[:, 0].max() - body_pts_c1[:, 0].min())
                else:
                    whale_width = float("nan")
                ok_height = (
                    math.isfinite(whale_height)
                    and WHALE_HEIGHT_MIN - 1e-6 <= whale_height <= WHALE_HEIGHT_MAX + 1e-6
                )
                ok_width = (
                    math.isfinite(whale_width)
                    and WHALE_WIDTH_MIN - 1e-6 <= whale_width <= WHALE_WIDTH_MAX + 1e-6
                )
                ok_length = (
                    math.isfinite(whale_length)
                    and WHALE_LENGTH_MIN - 1e-6 <= whale_length <= WHALE_LENGTH_MAX + 1e-6
                )
                ok_belly = (
                    math.isfinite(belly_min_z)
                    and abs(belly_min_z - WHALE_BELLY_Z_EXPECTED) <= WHALE_BELLY_Z_TOL + 1e-9
                )
                ok_dims = ok_height and ok_width and ok_length and ok_belly
                issues = []
                if not ok_height:
                    issues.append("with-hat height=%.5f m outside [%.2f, %.2f]" % (
                        whale_height, WHALE_HEIGHT_MIN, WHALE_HEIGHT_MAX))
                if not ok_width:
                    issues.append("body width=%.5f m outside [%.3f, %.3f]" % (
                        whale_width, WHALE_WIDTH_MIN, WHALE_WIDTH_MAX))
                if not ok_length:
                    issues.append("total length with tail=%.5f m outside [%.2f, %.2f]" % (
                        whale_length, WHALE_LENGTH_MIN, WHALE_LENGTH_MAX))
                if not ok_belly:
                    issues.append("belly min_z=%.6f m deviates from %.3f (tol ±%.4f)" % (
                        belly_min_z, WHALE_BELLY_Z_EXPECTED, WHALE_BELLY_Z_TOL))
                rec.add(
                    cid_whale_dims, 1, "PASS" if ok_dims else "FAIL", "all",
                    "DSWhale rest dimensions (%d meshes, excl. DS_AuraShell): with-hat height=%.5f m "
                    "(required %.2f..%.2f); body width=%.5f m (required %.3f..%.3f); "
                    "total length with tail=%.5f m (required %.2f..%.2f); "
                    "belly min_z=%.6f m (required %.3f ± %.4f)%s" % (
                        len(dim_meshes), whale_height, WHALE_HEIGHT_MIN, WHALE_HEIGHT_MAX,
                        whale_width, WHALE_WIDTH_MIN, WHALE_WIDTH_MAX,
                        whale_length, WHALE_LENGTH_MIN, WHALE_LENGTH_MAX,
                        belly_min_z, WHALE_BELLY_Z_EXPECTED, WHALE_BELLY_Z_TOL,
                        "" if ok_dims else " -> " + "; ".join(issues),
                    ),
                    {
                        "height_m": whale_height,
                        "height_min": WHALE_HEIGHT_MIN,
                        "height_max": WHALE_HEIGHT_MAX,
                        "width_m": whale_width,
                        "width_min": WHALE_WIDTH_MIN,
                        "width_max": WHALE_WIDTH_MAX,
                        "length_m": whale_length,
                        "length_min": WHALE_LENGTH_MIN,
                        "length_max": WHALE_LENGTH_MAX,
                        "belly_min_z": belly_min_z,
                        "belly_expected_z": WHALE_BELLY_Z_EXPECTED,
                        "belly_tolerance": WHALE_BELLY_Z_TOL,
                        "top_max_z": top_max_z,
                        "mesh_count": len(dim_meshes),
                        "meshes": [o.name for o in dim_meshes],
                    },
                )

        # 1.3 Required 14 stage objects
        stage_objs = set()
        if col_stage is not None:
            try:
                stage_objs = set(o.name for o in col_stage.all_objects)
            except Exception:
                stage_objs = set()
        missing_props = []
        outside = []
        for _key, name in REQUIRED_STAGE_OBJECTS:
            obj = bpy.data.objects.get(name)
            if obj is None:
                missing_props.append(name)
                continue
            if col_stage is not None and name not in stage_objs:
                outside.append(name)
        rec.add(
            "C1_stage_objects_14", 1, "PASS" if not missing_props else "FAIL", "all",
            "All %d required stage objects present" % len(REQUIRED_STAGE_OBJECTS)
            if not missing_props else "Missing stage objects: %s" % ", ".join(missing_props),
            {"missing": missing_props, "outside_Hero_Step_Stage_collection": outside},
        )
        if outside:
            rec.add(
                "C1_stage_collection_membership", 1, "WARN", "all",
                "Required stage objects not linked to Hero_Step_Stage collection: %s" % ", ".join(outside),
                {"outside": outside},
            )

        # 1.4 96 stardust objects
        cube_root = bpy.data.objects.get("Prop_Step5Cube")
        cube_desc_names = set(o.name for o in _iter_hierarchy(cube_root)) if cube_root is not None else set()
        missing_stardust = []
        wrong_type = []
        wrong_parent = []
        for name in STARDUST_EXPECTED:
            obj = bpy.data.objects.get(name)
            if obj is None:
                missing_stardust.append(name)
                continue
            if obj.type != "MESH":
                wrong_type.append("%s(%s)" % (name, obj.type))
            if name not in cube_desc_names:
                wrong_parent.append(name)
        matched = len(STARDUST_EXPECTED) - len(missing_stardust)
        ok_stardust = (not missing_stardust) and (not wrong_type) and (not wrong_parent)
        rec.add(
            "C1_stardust_96", 1, "PASS" if ok_stardust else "FAIL", "all",
            "Stardust count under Prop_Step5Cube: %d/%d%s" % (
                matched, len(STARDUST_EXPECTED),
                "" if ok_stardust else " -> missing=%s wrong_type=%s outside_cube=%s" % (
                    missing_stardust[:8], wrong_type[:4], wrong_parent[:8]),
            ),
            {
                "expected": len(STARDUST_EXPECTED),
                "matched": matched,
                "missing": missing_stardust,
                "wrong_type": wrong_type,
                "outside_cube": wrong_parent,
            },
        )

        # 1.5 Core shader nodes exist
        missing_nodes = [spec[1] for spec in SHADER_NODE_SPECS if self.shader_nodes.get(spec[0]) is None]
        rec.add(
            "C1_shader_nodes", 1, "PASS" if not missing_nodes else "FAIL", "all",
            "All %d core Shader Value nodes discovered" % len(SHADER_NODE_SPECS)
            if not missing_nodes else "Missing core Shader Value node(s): %s" % ", ".join(missing_nodes),
            {"missing": missing_nodes, "resolved": sorted(k for k, v in self.shader_nodes.items() if v is not None)},
        )

        # 1.6 Bone rotation_mode == XYZ
        bad_modes = []
        checked_bones = 0
        for rig_name in (SPEC.STEP_BLOB["rig_name"], SPEC.DS_WHALE["rig_name"]):
            rig = bpy.data.objects.get(rig_name)
            if rig is None or rig.type != "ARMATURE":
                continue
            for pb in rig.pose.bones:
                checked_bones += 1
                if pb.rotation_mode != "XYZ":
                    bad_modes.append("%s.%s=%s" % (rig_name, pb.name, pb.rotation_mode))
        rec.add(
            "C1_bone_rotation_mode", 1, "PASS" if not bad_modes else "FAIL", "all",
            "All %d pose bones use rotation_mode XYZ" % checked_bones
            if not bad_modes else "Non-XYZ rotation_mode: %s" % ", ".join(bad_modes),
            {"checked_bones": checked_bones, "violations": bad_modes},
        )

        # 1.7 Zero STRETCH_TO constraints
        stretch_hits = []
        checked_constraints = 0
        for rig_name in (SPEC.STEP_BLOB["rig_name"], SPEC.DS_WHALE["rig_name"]):
            rig = bpy.data.objects.get(rig_name)
            if rig is None or rig.type != "ARMATURE":
                continue
            for con in rig.constraints:
                checked_constraints += 1
                if con.type == "STRETCH_TO":
                    stretch_hits.append("%s[object constraint %s]" % (rig_name, con.name))
            for pb in rig.pose.bones:
                for con in pb.constraints:
                    checked_constraints += 1
                    if con.type == "STRETCH_TO":
                        stretch_hits.append("%s.%s[constraint %s]" % (rig_name, pb.name, con.name))
        rec.add(
            "C1_no_stretch_to", 1, "PASS" if not stretch_hits else "FAIL", "all",
            "0 STRETCH_TO constraints across %d inspected constraints" % checked_constraints
            if not stretch_hits else "STRETCH_TO constraint(s) found: %s" % ", ".join(stretch_hits),
            {"checked_constraints": checked_constraints, "violations": stretch_hits},
        )

        # 1.8 Python drivers == 0（全场景）
        driver_sources = self._collect_drivers()
        total_drivers = sum(n for _, n in driver_sources)
        rec.add(
            "C1_zero_drivers", 1, "PASS" if total_drivers == 0 else "FAIL", "all",
            "Python drivers in scene: %d (must be 0)" % total_drivers
            + ("" if total_drivers == 0 else " -> " + "; ".join("%s:%d" % (k, n) for k, n in driver_sources[:12])),
            {"driver_count": total_drivers, "sources": driver_sources[:30]},
        )

        # 1.9 External images 100% packed
        external_images = []
        for img in bpy.data.images:
            if img.name in {"Render Result", "Viewer Node"}:
                continue
            try:
                source = img.source
            except Exception:
                source = "FILE"
            if source == "VIEWER":
                continue
            filepath = ""
            try:
                filepath = img.filepath or ""
            except Exception:
                filepath = ""
            has_pack = getattr(img, "packed_file", None) is not None
            if source in {"FILE", "MOVIE", "SEQUENCE"} or filepath or has_pack:
                external_images.append((img, source, filepath, has_pack))
        unpacked = [
            "%s(source=%s, filepath=%r)" % (img.name, source, filepath)
            for img, source, filepath, has_pack in external_images if not has_pack
        ]
        rec.add(
            "C1_images_packed", 1, "PASS" if not unpacked else "FAIL", "all",
            "External images: %d, packed: %d, unpacked: %d" % (
                len(external_images), len(external_images) - len(unpacked), len(unpacked),
            ) + ("" if not unpacked else " -> UNPACKED: " + ", ".join(unpacked[:12])),
            {
                "external_count": len(external_images),
                "packed_count": len(external_images) - len(unpacked),
                "unpacked": unpacked,
            },
        )

        # 1.10 NaN/Inf vertex scan（全场景全部 MESH + 几何对象）
        geom_objs = []
        mesh_objs = []
        for obj in bpy.data.objects:
            if obj.type in GEOM_TYPES:
                geom_objs.append(obj)
            if obj.type == "MESH":
                mesh_objs.append(obj)
        bad_base = []
        seen_mesh = set()
        for obj in mesh_objs:
            try:
                me = obj.data
                if me is None:
                    continue
                key = me.as_pointer()
                if key in seen_mesh:
                    continue
                seen_mesh.add(key)
                arr = _local_mesh_vertices(me)
                if arr.size and not np.isfinite(arr).all():
                    bad_base.append(obj.name)
            except Exception:
                bad_base.append(obj.name + "(read_error)")
        rec.add(
            "C1_nan_base_meshes", 1, "PASS" if not bad_base else "FAIL", "all",
            "Scanned %d MESH objects / %d unique mesh datablocks: %s" % (
                len(mesh_objs), len(seen_mesh),
                "zero NaN/Inf vertices" if not bad_base else "NaN/Inf in " + ", ".join(bad_base[:12]),
            ),
            {"mesh_object_count": len(mesh_objs), "unique_mesh_count": len(seen_mesh), "bad": bad_base},
        )

        nan_frames = [1] if self.mode != "blend" else NAN_FRAMES
        for frame in nan_frames:
            dg = self.set_frame(frame)
            bad = []
            for obj in geom_objs:
                try:
                    pts = _world_vertices(obj, dg)
                    if pts is not None and pts.size and not np.isfinite(pts).all():
                        bad.append(obj.name)
                except Exception:
                    bad.append(obj.name + "(eval_error)")
            rec.add(
                "C1_nan_eval_f%04d" % frame, 1, "PASS" if not bad else "FAIL", frame,
                "Evaluated NaN/Inf scan @f%d across %d geometry objects: %s" % (
                    frame, len(geom_objs), "clean" if not bad else "NaN/Inf in " + ", ".join(bad[:12]),
                ),
                {"geometry_count": len(geom_objs), "bad": bad},
            )

    def _collect_drivers(self):
        sources = []
        seen = set()

        def scan(id_block, label):
            if id_block is None:
                return
            try:
                key = id_block.as_pointer()
            except Exception:
                key = id(id_block)
            if key in seen:
                return
            seen.add(key)
            ad = getattr(id_block, "animation_data", None)
            if ad is not None:
                try:
                    n = len(ad.drivers)
                except Exception:
                    n = 0
                if n > 0:
                    sources.append((label, n))

        attr_names = (
            "objects", "meshes", "curves", "metaballs", "materials", "cameras", "lights",
            "worlds", "scenes", "collections", "node_groups", "images", "textures",
            "shape_keys", "armatures", "actions", "movieclips", "sounds", "masks",
            "linestyles", "palettes", "brushes", "particles", "fields", "lattices",
            "fonts", "texts", "volumes", "pointclouds", "hair_curves",
        )
        for attr in attr_names:
            coll = getattr(bpy.data, attr, None)
            if coll is None:
                continue
            try:
                for idb in coll:
                    scan(idb, "%s:%s" % (attr, getattr(idb, "name", "?")))
            except Exception:
                pass
        for mat in bpy.data.materials:
            nt = getattr(mat, "node_tree", None)
            if nt is not None:
                scan(nt, "material_node_tree:%s" % mat.name)
        for world in bpy.data.worlds:
            scan(world, "world:%s" % world.name)
            nt = getattr(world, "node_tree", None)
            if nt is not None:
                scan(nt, "world_node_tree:%s" % world.name)
        for sc in bpy.data.scenes:
            scan(sc, "scene:%s" % sc.name)
            scan(getattr(sc, "world", None), "scene_world:%s" % sc.name)
            nt = getattr(sc, "node_tree", None)
            if nt is not None:
                scan(nt, "scene_node_tree:%s" % sc.name)
        for cam in bpy.data.cameras:
            scan(cam, "camera_data:%s" % cam.name)
        for light in bpy.data.lights:
            scan(light, "light_data:%s" % light.name)
            nt = getattr(light, "node_tree", None)
            if nt is not None:
                scan(nt, "light_node_tree:%s" % light.name)
        return sources

    # =======================================================================
    # C2 桌台接地与穿桌边界
    # =======================================================================
    def audit_category_2(self, ground_frames, prop_frames):
        rec = self.rec
        col_duo = bpy.data.collections.get("Hero_Step_Duo")
        step_rig = bpy.data.objects.get(SPEC.STEP_BLOB["rig_name"])
        step_meshes = _rig_meshes(step_rig, col_duo)
        if step_rig is None or not step_meshes:
            rec.add(
                "C2_step_meshes_missing", 2, "FAIL", "all",
                "StepBlob_Rig or its MESH descendants not found (rig=%s, meshes=%d)" % (
                    step_rig is not None, len(step_meshes),
                ),
            )

        ground_set = set(int(f) for f in ground_frames)
        prop_set = set(int(f) for f in prop_frames)
        all_frames = sorted(ground_set | prop_set)

        # 缺失固定道具提前记录一次，避免逐帧刷屏
        missing_fixed = [name for _k, name in FIXED_BENCH_PROPS if bpy.data.objects.get(name) is None]
        if missing_fixed:
            rec.add(
                "C2_fixed_props_missing", 2, "FAIL", "all",
                "Missing fixed bench prop(s): %s" % ", ".join(missing_fixed),
                {"missing": missing_fixed},
            )

        for frame in all_frames:
            dg = self.set_frame(frame)

            # ---- 团子全网格接地 / 防穿桌 ----
            if frame in ground_set and step_meshes:
                pts = _collect_points(step_meshes, dg)
                if pts.shape[0] == 0:
                    rec.add("C2_step_ground_f%04d" % frame, 2, "FAIL", frame,
                            "StepBlob mesh point set empty @f%d" % frame)
                else:
                    if not np.isfinite(pts).all():
                        rec.add("C2_step_ground_f%04d" % frame, 2, "FAIL", frame,
                                "StepBlob world vertices contain NaN/Inf @f%d" % frame)
                    else:
                        min_z = float(pts[:, 2].min())
                        penetrated = min_z < STEP_GROUND_MIN - 1e-6
                        floating = (not penetrated) and min_z > GROUND_MAX_WARN + 1e-6
                        if penetrated:
                            status = "FAIL"
                            issue = " -> PENETRATES BENCH by %.5f m" % (STEP_GROUND_MIN - min_z)
                        elif floating:
                            status = "WARN"
                            issue = " -> high above bench by %.5f m (not penetration; check grounding)" % (
                                min_z - BENCH_Z)
                        else:
                            status = "PASS"
                            issue = ""
                        rec.add(
                            "C2_step_ground_f%04d" % frame, 2, status, frame,
                            "StepBlob full-mesh ground contact @f%d: min_z=%.5f (required >= %.3f, bench=%.3f)%s" % (
                                frame, min_z, STEP_GROUND_MIN, BENCH_Z, issue,
                            ),
                            {
                                "min_z": min_z,
                                "bench_z": BENCH_Z,
                                "required_min": STEP_GROUND_MIN,
                                "float_warn_above": GROUND_MAX_WARN,
                                "in_ground_window": True,
                            },
                        )

            # ---- 固定桌台道具底面接触 ----
            if frame in prop_set:
                for short_key, prop_name in FIXED_BENCH_PROPS:
                    prop = bpy.data.objects.get(prop_name)
                    if prop is None:
                        continue
                    pts = _hierarchy_points(prop, dg)
                    if pts.shape[0] == 0:
                        rec.add(
                            "C2_prop_contact_%s_f%04d" % (short_key, frame), 2, "FAIL", frame,
                            "%s has no geometry points @f%d" % (prop_name, frame),
                        )
                        continue
                    if not np.isfinite(pts).all():
                        rec.add(
                            "C2_prop_contact_%s_f%04d" % (short_key, frame), 2, "FAIL", frame,
                            "%s world vertices contain NaN/Inf @f%d" % (prop_name, frame),
                        )
                        continue
                    min_z = float(pts[:, 2].min())
                    dz = min_z - BENCH_Z
                    prop_tol = HERO_TREE_BOTTOM_TOL if prop_name == "Prop_HeroTree" else FIXED_PROP_TOL
                    in_rattle = (
                        self.mode == "blend"
                        and prop_name == "Prop_GiftBox"
                        and GIFTBOX_RATTLE_WINDOW[0] <= frame <= GIFTBOX_RATTLE_WINDOW[1]
                    )
                    if abs(dz) <= prop_tol + 1e-6:
                        status = "PASS"
                        issue = ""
                    elif in_rattle and dz > 0.0:
                        status = "WARN"
                        issue = "GiftBox rattle bounce lift (+%.5f m) within f%d..f%d design window (no bench penetration)" % (
                            dz, GIFTBOX_RATTLE_WINDOW[0], GIFTBOX_RATTLE_WINDOW[1])
                    else:
                        status = "FAIL"
                        issue = "bottom_z=%.5f deviates %+.5f m from BENCH_Z=%.3f (tol ±%.3f)" % (
                            min_z, dz, BENCH_Z, prop_tol,
                        )
                    rec.add(
                        "C2_prop_contact_%s_f%04d" % (short_key, frame), 2, status, frame,
                        "%s bottom @f%d: min_z=%.5f, delta=%+.5f m%s" % (
                            prop_name, frame, min_z, dz, "" if status == "PASS" else " -> " + issue,
                        ),
                        {"min_z": min_z, "delta": dz, "bench_z": BENCH_Z, "tolerance": prop_tol,
                         "rattle_window": in_rattle},
                    )

    # =======================================================================
    # C3 戏剧高度差与动作喜剧验证
    # =======================================================================
    def _check_tree_socket_height(self):
        rec = self.rec
        socket = bpy.data.objects.get("Prop_TreeSocket")
        if socket is None:
            rec.add("C3_tree_socket_height", 3, "FAIL", 1,
                    "Missing required tree socket object: Prop_TreeSocket")
            return
        dg = self.set_frame(1)
        m = self.obj_world_matrix(socket, dg)
        if m is None:
            rec.add("C3_tree_socket_height", 3, "FAIL", 1,
                    "Prop_TreeSocket world matrix unavailable @f1")
            return
        z = float(m.translation.z)
        pts = _hierarchy_points(socket, dg)
        _mn, _mx, center = _aabb(pts)
        center_z = float(center[2]) if center is not None else float("nan")
        dz = z - SOCKET_Z_EXPECTED
        ok = math.isfinite(z) and abs(dz) <= SOCKET_Z_TOL + 1e-6
        rec.add(
            "C3_tree_socket_height", 3, "PASS" if ok else "FAIL", 1,
            "Prop_TreeSocket world Z @f1 = %.5f m (expected %.3f ± %.3f); bbox_center_z=%.5f%s" % (
                z, SOCKET_Z_EXPECTED, SOCKET_Z_TOL, center_z,
                "" if ok else " -> TREE SOCKET HEIGHT VIOLATION (delta %+.5f m)" % dz,
            ),
            {
                "socket_z": z,
                "expected_z": SOCKET_Z_EXPECTED,
                "tolerance": SOCKET_Z_TOL,
                "delta": dz,
                "bbox_center_z": center_z,
                "world_pos": tuple(m.translation),
            },
        )

    def audit_category_3(self):
        rec = self.rec
        # 3.0 静态：树顶卡槽高度（资产级与 .blend 均检查）
        self._check_tree_socket_height()

        if self.mode != "blend":
            rec.add(
                "C3_animated_skip", 3, "INFO", "all",
                "Asset-only mode: f158 jump apex, f312 button press, "
                "f316..f360 full-green meter require baked acting layers; skipped",
            )
            return

        col_duo = bpy.data.collections.get("Hero_Step_Duo")
        step_rig = bpy.data.objects.get(SPEC.STEP_BLOB["rig_name"])
        step_meshes = _rig_meshes(step_rig, col_duo)
        gold = bpy.data.objects.get("Prop_GoldCheck")

        # ---- 3.1 f158 起跳最高点：离桌 + 距 1.640m 仍差 >= 0.28m ----
        frame = JUMP_FRAME
        dg = self.set_frame(frame)
        if not step_meshes:
            rec.add("C3_jump_f0158", 3, "FAIL", frame,
                    "StepBlob meshes missing @f%d" % frame)
        else:
            spts = _collect_points(step_meshes, dg)
            if spts.shape[0] == 0 or not np.isfinite(spts).all():
                rec.add("C3_jump_f0158", 3, "FAIL", frame,
                        "StepBlob mesh points empty or non-finite @f%d" % frame)
            else:
                step_min_z = float(spts[:, 2].min())
                step_max_z = float(spts[:, 2].max())
                lift = step_min_z - BENCH_Z
                gold_max_z = float("nan")
                gold_center_z = float("nan")
                if gold is not None:
                    gpts = _hierarchy_points(gold, dg)
                    if gpts.shape[0] > 0 and np.isfinite(gpts).all():
                        gold_max_z = float(gpts[:, 2].max())
                        gold_center_z = float((gpts[:, 2].min() + gpts[:, 2].max()) * 0.5)
                overall_max_z = max(step_max_z, gold_max_z if math.isfinite(gold_max_z) else -1e9)
                gap = SOCKET_Z_EXPECTED - overall_max_z
                ok_lift = lift >= JUMP_MIN_LIFT - 1e-6
                ok_gap = gap >= JUMP_GAP_MIN - 1e-6
                ok = ok_lift and ok_gap
                issues = []
                if not ok_lift:
                    issues.append("not lifted enough: min_z=%.5f (lift=%+.5f < +%.3f)" % (
                        step_min_z, lift, JUMP_MIN_LIFT))
                if not ok_gap:
                    issues.append("too close to tree socket: highest=%.5f, gap=%.5f < %.3f" % (
                        overall_max_z, gap, JUMP_GAP_MIN))
                rec.add(
                    "C3_jump_f0158", 3, "PASS" if ok else "FAIL", frame,
                    "Jump apex @f158: step_min_z=%.5f (lift=%+.5f, required >= +%.3f); "
                    "step_max_z=%.5f, gold_max_z=%.5f, highest=%.5f -> gap to 1.640m socket=%.5f (required >= %.3f)%s" % (
                        step_min_z, lift, JUMP_MIN_LIFT, step_max_z, gold_max_z,
                        overall_max_z, gap, JUMP_GAP_MIN,
                        "" if ok else " -> " + "; ".join(issues),
                    ),
                    {
                        "step_min_z": step_min_z,
                        "step_max_z": step_max_z,
                        "gold_max_z": gold_max_z,
                        "gold_center_z": gold_center_z,
                        "lift_above_bench": lift,
                        "highest_z": overall_max_z,
                        "socket_z_expected": SOCKET_Z_EXPECTED,
                        "gap_to_socket": gap,
                        "required_lift": JUMP_MIN_LIFT,
                        "required_gap": JUMP_GAP_MIN,
                    },
                )

        # ---- 3.2 f312 神龙摆尾拍按钮：按钮帽下压 >= 12mm ----
        cap = bpy.data.objects.get("Prop_ResetButtonCap")
        if cap is None:
            rec.add("C3_button_press_f0312", 3, "FAIL", 312, "Missing Prop_ResetButtonCap")
        else:
            dg1 = self.set_frame(1)
            m1 = self.obj_world_matrix(cap, dg1)
            dg312 = self.set_frame(312)
            m312 = self.obj_world_matrix(cap, dg312)
            if m1 is None or m312 is None:
                rec.add("C3_button_press_f0312", 3, "FAIL", 312,
                        "Prop_ResetButtonCap world matrix unavailable at f1/f312")
            else:
                z1 = float(m1.translation.z)
                z312 = float(m312.translation.z)
                press_dz = z1 - z312
                ok = math.isfinite(press_dz) and press_dz >= BUTTON_PRESS_MIN - 1e-6
                rec.add(
                    "C3_button_press_f0312", 3, "PASS" if ok else "FAIL", 312,
                    "Prop_ResetButtonCap Z f1=%.5f -> f312=%.5f; press_delta=%.5f m "
                    "(required >= %.3f m; contract full press %.3f m)%s" % (
                        z1, z312, press_dz, BUTTON_PRESS_MIN, BUTTON_PRESS_CONTRACT,
                        "" if ok else " -> BUTTON NOT PRESSED ENOUGH",
                    ),
                    {
                        "z_f1": z1,
                        "z_f312": z312,
                        "press_delta": press_dz,
                        "required_min_delta": BUTTON_PRESS_MIN,
                        "contract_full_press": BUTTON_PRESS_CONTRACT,
                    },
                )

        # ---- 3.4 f316..f360 能量条满格翡翠绿 ----
        fill_node = self.shader_nodes.get("meter_fill")
        hue_node = self.shader_nodes.get("meter_hue")
        if fill_node is None or hue_node is None:
            rec.add("C3_meter_full_green_f316_f360", 3, "FAIL", METER_GREEN_START,
                    "TokenMeter Shader Value node(s) missing: meter_fill=%s meter_hue=%s" % (
                        fill_node is not None, hue_node is not None))
        else:
            violations = []
            missing = []
            min_fill = float("inf")
            min_hue = float("inf")
            min_fill_frame = METER_GREEN_START
            min_hue_frame = METER_GREEN_START
            samples = {}
            for f in range(METER_GREEN_START, METER_GREEN_END + 1):
                vf = _socket_value_at(fill_node, f)
                vh = _socket_value_at(hue_node, f)
                if vf is None or vh is None:
                    missing.append(f)
                    continue
                if vf < min_fill:
                    min_fill, min_fill_frame = vf, f
                if vh < min_hue:
                    min_hue, min_hue_frame = vh, f
                if f in (316, 320, 328, 342, 360):
                    samples[str(f)] = {"fill": vf, "hue": vh}
                if vf < METER_FULL_MIN - 1e-6 or vh < METER_FULL_MIN - 1e-6:
                    violations.append("f%d:fill=%.4f,hue=%.4f" % (f, vf, vh))
            ok = (not missing) and (not violations)
            issues = []
            if missing:
                issues.append("missing shader value on frames %s" % missing[:8])
            if violations:
                issues.append("%d frame(s) below %.2f: %s" % (
                    len(violations), METER_FULL_MIN, ", ".join(violations[:6])))
            rec.add(
                "C3_meter_full_green_f316_f360", 3, "PASS" if ok else "FAIL", METER_GREEN_START,
                "TokenMeter f%d..f%d: min fill=%.5f @f%d, min hue=%.5f @f%d (both required >= %.2f)%s" % (
                    METER_GREEN_START, METER_GREEN_END, min_fill, min_fill_frame,
                    min_hue, min_hue_frame, METER_FULL_MIN,
                    "" if ok else " -> " + "; ".join(issues),
                ),
                {
                    "frame_range": [METER_GREEN_START, METER_GREEN_END],
                    "frames_checked": METER_GREEN_END - METER_GREEN_START + 1,
                    "min_fill": min_fill if math.isfinite(min_fill) else None,
                    "min_fill_frame": min_fill_frame,
                    "min_hue": min_hue if math.isfinite(min_hue) else None,
                    "min_hue_frame": min_hue_frame,
                    "required_min": METER_FULL_MIN,
                    "samples": samples,
                    "violations": violations[:30],
                    "missing_frames": missing[:30],
                },
            )

    # =======================================================================
    # C4 Act1 f360 -> Act2 f361 零跳变连续性
    # =======================================================================
    def _snapshot_frame(self, frame):
        dg = self.set_frame(frame)
        snap = {"objects": {}, "poses": {}, "shaders": {}}
        for name in HANDOFF_OBJECTS + HANDOFF_SNAPSHOT_EXTRA + HANDOFF_MESH_SCALE_OBJECTS:
            obj = bpy.data.objects.get(name)
            if obj is None:
                snap["objects"][name] = None
                continue
            m = self.obj_world_matrix(obj, dg)
            if m is None:
                snap["objects"][name] = None
                continue
            try:
                obj_scale = tuple(float(x) for x in m.to_scale())
            except Exception:
                obj_scale = (float("nan"),) * 3
            snap["objects"][name] = {
                "pos": tuple(float(x) for x in m.translation),
                "euler": tuple(float(x) for x in m.to_euler("XYZ")),
                "scale": obj_scale,
                "matrix": m,
            }
        for rig_name in (SPEC.STEP_BLOB["rig_name"], SPEC.DS_WHALE["rig_name"]):
            rig = bpy.data.objects.get(rig_name)
            if rig is None or rig.type != "ARMATURE":
                snap["poses"][rig_name] = None
                continue
            erig = self.eobj(rig, dg)
            bones = {}
            try:
                pbs = list(erig.pose.bones)
            except Exception:
                pbs = []
            for pb in pbs:
                bones[pb.name] = {
                    "rot": tuple(float(x) for x in pb.rotation_euler),
                    "loc": tuple(float(x) for x in pb.location),
                    "scale": tuple(float(x) for x in pb.scale),
                }
            snap["poses"][rig_name] = bones
        for key, node in self.shader_nodes.items():
            snap["shaders"][key] = _socket_value_at(node, frame) if node is not None else None
        return snap

    def audit_category_4(self):
        rec = self.rec
        if self.mode != "blend":
            rec.add(
                "C4_handoff_skip", 4, "INFO", "all",
                "Asset-only mode: f360->f361 zero-jump handoff continuity requires baked acting layers; skipped",
            )
            return

        s360 = self._snapshot_frame(360)
        s361 = self._snapshot_frame(361)

        # 4.1 世界位移与欧拉角（双主角 / 金勾 / 盒盖）
        id_names = {
            "StepBlob_Rig": "step",
            "DSWhale_Rig": "whale",
            "Prop_GoldCheck": "gold_check",
            "Prop_GiftLid": "gift_lid",
        }
        for obj_name in HANDOFF_OBJECTS:
            short = id_names.get(obj_name, obj_name)
            a = s360["objects"].get(obj_name)
            b = s361["objects"].get(obj_name)
            if a is None or b is None:
                rec.add("C4_%s_pos" % short, 4, "FAIL", 360,
                        "%s missing at f360 or f361 (f360=%s, f361=%s)" % (
                            obj_name, a is not None, b is not None))
                rec.add("C4_%s_euler" % short, 4, "FAIL", 360,
                        "%s missing at f360 or f361 (f360=%s, f361=%s)" % (
                            obj_name, a is not None, b is not None))
                continue
            dp = Vector(b["pos"]) - Vector(a["pos"])
            dist = float(dp.length)
            ok_pos = math.isfinite(dist) and dist <= HANDOFF_POS_TOL + 1e-6
            rec.add(
                "C4_%s_pos" % short, 4, "PASS" if ok_pos else "FAIL", 360,
                "%s world pos f360=%s -> f361=%s, delta=%.5f m (tol <= %.3f)%s" % (
                    obj_name, _fmt3(a["pos"]), _fmt3(b["pos"]), dist, HANDOFF_POS_TOL,
                    "" if ok_pos else " -> HANDOFF POSITION JUMP",
                ),
                {"pos_f360": a["pos"], "pos_f361": b["pos"], "delta_m": dist, "tolerance_m": HANDOFF_POS_TOL},
            )
            max_d, diffs = _euler_diff(a["euler"], b["euler"])
            try:
                q_angle = float(a["matrix"].to_quaternion().rotation_difference(
                    b["matrix"].to_quaternion()).angle)
            except Exception:
                q_angle = float("nan")
            rot_metric = max(max_d, q_angle) if math.isfinite(q_angle) else max_d
            ok_rot = math.isfinite(rot_metric) and rot_metric <= HANDOFF_ROT_TOL + 1e-6
            rec.add(
                "C4_%s_euler" % short, 4, "PASS" if ok_rot else "FAIL", 360,
                "%s world euler f360=%s -> f361=%s, max_component_delta=%.5f rad, quat_angle=%.5f rad "
                "(tol <= %.3f)%s" % (
                    obj_name, _fmt3(a["euler"]), _fmt3(b["euler"]), max_d, q_angle, HANDOFF_ROT_TOL,
                    "" if ok_rot else " -> HANDOFF ROTATION JUMP",
                ),
                {
                    "euler_f360": a["euler"], "euler_f361": b["euler"],
                    "max_euler_delta_rad": max_d, "diffs_rad": diffs,
                    "quat_angle_rad": q_angle, "rot_metric_rad": rot_metric,
                    "tolerance_rad": HANDOFF_ROT_TOL,
                },
            )

        # 4.2 骨骼姿态连续性（全部 12+8 根骨骼旋转 / 缩放 / 位移）
        for rig_name, short, expected_count in (
            ("StepBlob_Rig", "step", 12),
            ("DSWhale_Rig", "whale", 8),
        ):
            pa = s360["poses"].get(rig_name)
            pb = s361["poses"].get(rig_name)
            if not pa or not pb:
                rec.add("C4_%s_pose_bones" % short, 4, "FAIL", 360,
                        "%s pose bones missing at f360/f361" % rig_name)
                continue
            worst_rot = ("", 0.0)
            worst_scale = ("", 0.0)
            worst_loc = ("", 0.0)
            rot_jumps = []
            scale_jumps = []
            for bname in sorted(set(pa.keys()) & set(pb.keys())):
                d_rot, _ = _euler_diff(pa[bname]["rot"], pb[bname]["rot"])
                d_scale = max(abs(pb[bname]["scale"][i] - pa[bname]["scale"][i]) for i in range(3))
                d_loc = max(abs(pb[bname]["loc"][i] - pa[bname]["loc"][i]) for i in range(3))
                if d_rot > worst_rot[1]:
                    worst_rot = (bname, d_rot)
                if d_scale > worst_scale[1]:
                    worst_scale = (bname, d_scale)
                if d_loc > worst_loc[1]:
                    worst_loc = (bname, d_loc)
                if d_rot > HANDOFF_ROT_TOL + 1e-6:
                    rot_jumps.append("%s:%.4f" % (bname, d_rot))
                if d_scale > BONE_SCALE_TOL + 1e-6:
                    scale_jumps.append("%s:%.4f" % (bname, d_scale))
            common = sorted(set(pa.keys()) & set(pb.keys()))
            missing_bones = sorted(set(pa.keys()) ^ set(pb.keys()))
            ok_count = (len(pa) == expected_count and len(pb) == expected_count and not missing_bones)
            ok = (
                ok_count
                and worst_rot[1] <= HANDOFF_ROT_TOL + 1e-6
                and worst_scale[1] <= BONE_SCALE_TOL + 1e-6
                and worst_loc[1] <= BONE_LOC_TOL + 1e-6
            )
            issues = []
            if not ok_count:
                issues.append("bone count mismatch f360=%d f361=%d expected=%d missing=%s" % (
                    len(pa), len(pb), expected_count, missing_bones))
            if worst_rot[1] > HANDOFF_ROT_TOL + 1e-6:
                issues.append("rot jumps: %s" % ", ".join(rot_jumps[:6]))
            if worst_scale[1] > BONE_SCALE_TOL + 1e-6:
                issues.append("scale jumps: %s" % ", ".join(scale_jumps[:6]))
            if worst_loc[1] > BONE_LOC_TOL + 1e-6:
                issues.append("loc jump %s=%.5f" % (worst_loc[0], worst_loc[1]))
            rec.add(
                "C4_%s_pose_bones" % short, 4, "PASS" if ok else "FAIL", 360,
                "%s pose f360->f361 (%d/%d bones): worst_rot=%s(%.6f rad, tol %.3f), "
                "worst_scale=%s(%.6f, tol %.3f), worst_loc=%s(%.6f, tol %.3f)%s" % (
                    rig_name, len(common), expected_count,
                    worst_rot[0], worst_rot[1], HANDOFF_ROT_TOL,
                    worst_scale[0], worst_scale[1], BONE_SCALE_TOL,
                    worst_loc[0], worst_loc[1], BONE_LOC_TOL,
                    "" if ok else " -> POSE JUMP " + "; ".join(issues),
                ),
                {
                    "bones_compared": len(common),
                    "expected_bone_count": expected_count,
                    "missing_bones": missing_bones,
                    "worst_rot_bone": worst_rot[0], "worst_rot_rad": worst_rot[1],
                    "worst_scale_bone": worst_scale[0], "worst_scale_delta": worst_scale[1],
                    "worst_loc_bone": worst_loc[0], "worst_loc_delta": worst_loc[1],
                    "rot_jumps": rot_jumps, "scale_jumps": scale_jumps,
                },
            )

        # 4.3 核心 Shader Value 节点差值
        for key, node_name, _, _ in SHADER_NODE_SPECS:
            va = s360["shaders"].get(key)
            vb = s361["shaders"].get(key)
            if va is None or vb is None:
                rec.add("C4_shader_%s" % key, 4, "FAIL", 360,
                        "Shader Value node %s missing (f360=%s, f361=%s)" % (node_name, va, vb))
                continue
            diff = abs(float(vb) - float(va))
            ok = math.isfinite(diff) and diff <= HANDOFF_SHADER_TOL + 1e-9
            rec.add(
                "C4_shader_%s" % key, 4, "PASS" if ok else "FAIL", 360,
                "Shader[%s] f360=%.5f -> f361=%.5f, delta=%.5f (tol <= %.3f)%s" % (
                    node_name, float(va), float(vb), diff, HANDOFF_SHADER_TOL,
                    "" if ok else " -> SHADER VALUE JUMP",
                ),
                {"node": node_name, "f360": float(va), "f361": float(vb), "delta": diff,
                 "tolerance": HANDOFF_SHADER_TOL},
            )

        # 4.4 HANDOFF_F360 冻结契约对照（非连续性失败，仅 WARN 提示）
        H = SPEC.HANDOFF_F360
        deviations = []

        def cmp_pos(label, key_obj, expected, tol=HANDOFF_CONTRACT_TOL_POS):
            s = s360["objects"].get(key_obj)
            if s is None:
                deviations.append("%s missing" % label)
                return
            d = float((Vector(s["pos"]) - Vector(expected)).length)
            if d > tol:
                deviations.append("%s pos_delta=%.5f" % (label, d))

        def cmp_euler(label, key_obj, expected, tol=HANDOFF_CONTRACT_TOL_ROT):
            s = s360["objects"].get(key_obj)
            if s is None:
                deviations.append("%s missing" % label)
                return
            d, _ = _euler_diff(s["euler"], expected)
            if d > tol:
                deviations.append("%s rot_delta=%.5f" % (label, d))

        def cmp_shader(label, key, expected, tol=HANDOFF_CONTRACT_TOL_SHADER):
            v = s360["shaders"].get(key)
            if v is None:
                deviations.append("%s missing" % label)
                return
            d = abs(float(v) - float(expected))
            if d > tol:
                deviations.append("%s delta=%.5f (got %.4f exp %.4f)" % (label, d, float(v), float(expected)))

        def cmp_bone_rot(label, rig_name, bone_name, expected, tol=HANDOFF_CONTRACT_TOL_ROT):
            pose = s360["poses"].get(rig_name) or {}
            b = pose.get(bone_name)
            if b is None:
                deviations.append("%s missing" % label)
                return
            d, _ = _euler_diff(b["rot"], expected)
            if d > tol:
                deviations.append("%s rot_delta=%.5f" % (label, d))

        def cmp_mesh_scale(label, obj_name, expected, tol=HANDOFF_CONTRACT_TOL_SHADER):
            s = s360["objects"].get(obj_name)
            if s is None:
                deviations.append("%s missing" % label)
                return
            sc = s.get("scale") or (float("nan"),) * 3
            d = max(abs(sc[i] - float(expected)) for i in range(3))
            if d > tol:
                deviations.append("%s scale_delta=%.5f (got %s exp %.4f)" % (
                    label, d, _fmt3(sc), float(expected)))

        cmp_pos("step_pos", "StepBlob_Rig", H["step_pos"])
        st = s360["objects"].get("StepBlob_Rig")
        if st is not None:
            d = abs(_wrap_pi(st["euler"][2] - float(H["step_yaw"])))
            if d > HANDOFF_CONTRACT_TOL_ROT:
                deviations.append("step_yaw delta=%.5f" % d)
        cmp_bone_rot("step_head_rot", "StepBlob_Rig", "Head", H["step_head_rot"])
        cmp_bone_rot("step_arm_l_rot", "StepBlob_Rig", "Arm_L", H["step_arm_l_rot"])
        cmp_bone_rot("step_hand_l_rot", "StepBlob_Rig", "Hand_L", H["step_hand_l_rot"])
        cmp_bone_rot("step_arm_r_rot", "StepBlob_Rig", "Arm_R", H["step_arm_r_rot"])
        cmp_bone_rot("step_hand_r_rot", "StepBlob_Rig", "Hand_R", H["step_hand_r_rot"])
        # 实现层将 Tear/Sparkle 显隐打在网格对象 scale 上（与 mod_step_duo 绑定与 HANDOFF 导出字段一致）
        cmp_mesh_scale("step_tear_scale", "Step_Tear_L", H["step_tear_scale"])
        cmp_mesh_scale("step_sparkle_l_scale", "Step_Sparkle_L", H["step_sparkle_scale"])
        cmp_mesh_scale("step_sparkle_r_scale", "Step_Sparkle_R", H["step_sparkle_scale"])


        cmp_pos("whale_pos", "DSWhale_Rig", H["whale_pos"])
        wh = s360["objects"].get("DSWhale_Rig")
        if wh is not None:
            d = abs(_wrap_pi(wh["euler"][2] - float(H["whale_yaw"])))
            if d > HANDOFF_CONTRACT_TOL_ROT:
                deviations.append("whale_yaw delta=%.5f" % d)
        cmp_pos("gold_check_pos", "Prop_GoldCheck", H["gold_check_pos"])
        cmp_euler("gold_check_rot", "Prop_GoldCheck", H["gold_check_rot"])
        cmp_pos("lid_pos", "Prop_GiftLid", H["lid_pos"])
        cmp_euler("lid_rot", "Prop_GiftLid", H["lid_rot"])

        cmp_shader("step_expr", "step_expr", H["step_expr"])
        cmp_shader("step_blush", "step_blush", H["step_blush"])
        cmp_shader("whale_expr", "whale_expr", H["whale_expr"])
        cmp_shader("whale_aura", "whale_aura", H["whale_aura"])
        cmp_shader("gold_glow", "gold_glow", H["gold_glow"])
        cmp_shader("meter_fill", "meter_fill", H["meter_fill"])
        cmp_shader("meter_hue", "meter_hue", H["meter_hue"])
        cmp_shader("box_inner_glow", "box_inner_glow", H["box_inner_glow"])
        cmp_shader("reset_ribbon_alpha", "ribbon_alpha", H["reset_ribbon_alpha"])
        cmp_shader("tree_crown_alpha", "crown_alpha", H["tree_crown_alpha"])
        cmp_shader("step5_cube_alpha", "cube_alpha", H["step5_cube_alpha"])
        cmp_shader("title_alpha", "title_alpha", H["title_alpha"])
        cmp_shader("tree_power", "tree_power", H["tree_power"])

        # button_press: cap Z = button_world_pos.z + press * (-0.016)
        cap = s360["objects"].get("Prop_ResetButtonCap")
        bz = float(SPEC.PROPS["token_meter"]["button_world_pos"][2])
        if cap is None:
            deviations.append("button_cap missing")
        else:
            press_val = (bz - float(cap["pos"][2])) / max(BUTTON_PRESS_CONTRACT, 1e-9)
            if abs(press_val - float(H["button_press"])) > 0.05:
                deviations.append("button_press=%.4f (expected %.2f)" % (press_val, float(H["button_press"])))

        rec.add(
            "C4_handoff_contract", 4, "PASS" if not deviations else "WARN", 360,
            "f360 matches frozen HANDOFF_F360 contract" if not deviations
            else "f360 deviates from HANDOFF_F360: " + "; ".join(deviations[:12]),
            {"deviations": deviations},
        )

    # =======================================================================
    # C5 大肥鱼骑乘零穿模 + 树顶绝杀按勾 + 贴贴安全间隙
    # =======================================================================
    def audit_category_5(self):
        rec = self.rec
        if self.mode != "blend":
            rec.add(
                "C5_animated_skip", 5, "INFO", "all",
                "Asset-only mode: V24 dynamic chubby-whale ride frames f404/f436/f468/f500/f520/f528, "
                "f528 apex click and f612 nuzzle require baked acting layers; skipped",
            )
            return

        col_duo = bpy.data.collections.get("Hero_Step_Duo")
        step_rig = bpy.data.objects.get(SPEC.STEP_BLOB["rig_name"])
        whale_rig = bpy.data.objects.get(SPEC.DS_WHALE["rig_name"])
        step_meshes = _rig_meshes(step_rig, col_duo)
        whale_meshes = _rig_meshes(whale_rig, col_duo)

        # 实体网格分组：排除透明光晕壳 DS_AuraShell 与贴花后做真实碰撞/净距判定。
        step_solid_names = (
            "Step_Body", "Step_Arm_L", "Step_Arm_R", "Step_Hand_L", "Step_Hand_R",
            "Step_Foot_L", "Step_Foot_R",
        )
        step_solid_meshes = [o for o in step_meshes if o.name in step_solid_names]
        step_bottom_meshes = [
            o for o in step_meshes if o.name == "Step_Body" or o.name.startswith("Step_Foot")
        ]
        whale_hat_meshes = [o for o in whale_meshes if o.name.startswith("DS_Hat")]
        whale_torso_meshes = [o for o in whale_meshes if o.name == "DS_Body"]
        whale_solid_names = ("DS_Body", "DS_Fin_L", "DS_Fin_R", "DS_TailStem", "DS_TailFluke")
        whale_solid_meshes = [
            o for o in whale_meshes
            if o.name in whale_solid_names or o.name.startswith("DS_Hat")
        ]
        # v2.4 允许帽绒边命名为 DS_HatRim（兼容旧 DS_HatFurRim）
        hat_required_alias_groups = [
            ("DS_HatCone",),
            ("DS_HatRim", "DS_HatFurRim"),
            ("DS_HatPom",),
        ]

        # ---- 5.1 大肥鱼骑乘 f404/436/468/500/520/528（V24：动态压弯+俯仰，表面净距零穿模） ----
        ride_rows = []
        ride_violations = []
        floor_limit = BENCH_Z + V23_RIDE_ABOVE_BENCH_MIN
        for frame in V23_RIDE_FRAMES:
            dg = self.set_frame(frame)
            cid = "V23_CHUBBY_WHALE_RIDE_f%04d" % frame
            row = {
                "frame": frame,
                "step_min_z": None,
                "step_bottom_min_z": None,
                "whale_min_z": None,
                "whale_body_max_z": None,
                "step_to_whale_back_gap": None,
                "step_to_body_surface_gap": None,
                "body_intersecting_triangle_pairs": None,
                "floor_limit": floor_limit,
                "aabb_center_xy_dist": None,
                "centroid_xy_dist": None,
                "center_dist_xy": None,
                "legacy_center_ok": None,
                "rig_origin_xy_dist": None,
                "hat_intersecting_triangle_pairs": None,
                "hat_meshes": [o.name for o in whale_hat_meshes],
                "whale_body_euler": None,
                "whale_pitch_rad": None,
                "whale_roll_rad": None,
                "whale_yaw_rad": None,
                "whale_rig_euler": None,
                "step_body_euler": None,
                "step_body_tilt_rad": None,
                "step_body_tilt_deg": None,
                "status": "FAIL",
            }
            if step_rig is None or whale_rig is None:
                detail = "Missing StepBlob_Rig or DSWhale_Rig @f%d (step=%s, whale=%s)" % (
                    frame, step_rig is not None, whale_rig is not None)
                rec.add(cid, 5, "FAIL", frame, detail, row)
                row["error"] = detail
                ride_rows.append(row)
                ride_violations.append("f%d: %s" % (frame, detail))
                continue
            missing_geo = []
            if not step_solid_meshes:
                missing_geo.append("StepBlob solids")
            if not step_bottom_meshes:
                missing_geo.append("Step_Body/Step_Foot")
            if not whale_torso_meshes:
                missing_geo.append("DS_Body")
            for group in hat_required_alias_groups:
                if not any(bpy.data.objects.get(n) is not None for n in group):
                    missing_geo.append("/".join(group))
            if not whale_hat_meshes:
                missing_geo.append("DS_Hat*")
            if not whale_solid_meshes:
                missing_geo.append("DSWhale solids")
            if missing_geo:
                detail = "Missing chubby-whale ride geometry @f%d: %s" % (
                    frame, ", ".join(missing_geo))
                rec.add(cid, 5, "FAIL", frame, detail, row)
                row["error"] = detail
                ride_rows.append(row)
                ride_violations.append("f%d: %s" % (frame, detail))
                continue

            spts = _collect_points(step_solid_meshes, dg)
            sbpts = _collect_points(step_bottom_meshes, dg)
            wtpts = _collect_points(whale_torso_meshes, dg)
            wsp = _collect_points(whale_solid_meshes, dg)
            wpts_all = _collect_points(whale_meshes, dg)
            if any(p.shape[0] == 0 for p in (spts, sbpts, wtpts, wsp, wpts_all)):
                detail = "Empty evaluated ride mesh points @f%d (step=%d, bottom=%d, torso=%d, whale_solid=%d, whale_all=%d)" % (
                    frame, spts.shape[0], sbpts.shape[0], wtpts.shape[0],
                    wsp.shape[0], wpts_all.shape[0])
                rec.add(cid, 5, "FAIL", frame, detail, row)
                row["error"] = detail
                ride_rows.append(row)
                ride_violations.append("f%d: %s" % (frame, detail))
                continue
            if not all(np.isfinite(p).all() for p in (spts, sbpts, wtpts, wsp, wpts_all)):
                detail = "StepBlob/DSWhale evaluated vertices contain NaN/Inf @f%d" % frame
                rec.add(cid, 5, "FAIL", frame, detail, row)
                row["error"] = detail
                ride_rows.append(row)
                ride_violations.append("f%d: %s" % (frame, detail))
                continue

            step_min_z = float(spts[:, 2].min())
            step_bottom_min_z = float(sbpts[:, 2].min())
            whale_min_z = float(wpts_all[:, 2].min())
            whale_body_max_z = float(wtpts[:, 2].max())
            # legacy 竖直缝隙仅作诊断记录（动态压弯/俯仰时 AABB 顶面不再代表真实坐垫贴合）
            vertical_gap = step_bottom_min_z - whale_body_max_z

            ok_step_above = step_min_z > floor_limit
            ok_whale_above = whale_min_z > floor_limit

            _s_min, _s_max, s_center = _aabb(spts)
            _w_min, _w_max, w_center = _aabb(wsp)
            aabb_center_xy = float(math.hypot(
                float(s_center[0] - w_center[0]), float(s_center[1] - w_center[1])))
            s_centroid = spts.mean(axis=0)
            w_centroid = wsp.mean(axis=0)
            centroid_xy = float(math.hypot(
                float(s_centroid[0] - w_centroid[0]), float(s_centroid[1] - w_centroid[1])))
            center_dist_xy = max(aabb_center_xy, centroid_xy)
            legacy_center_ok = center_dist_xy <= V23_RIDE_MAX_CENTER_DIST + 1e-9

            sm = self.obj_world_matrix(step_rig, dg)
            wm = self.obj_world_matrix(whale_rig, dg)
            rig_origin_xy = None
            if sm is not None and wm is not None:
                rig_origin_xy = float(math.hypot(
                    float(wm.translation.x - sm.translation.x),
                    float(wm.translation.y - sm.translation.y)))

            # V24 骑行姿态活跃度：鲸鱼 Body pitch/roll + 团子 Body 倾角
            whale_body_euler = self.pose_bone_euler(SPEC.DS_WHALE["rig_name"], "Body", dg)
            step_body_euler = self.pose_bone_euler(SPEC.STEP_BLOB["rig_name"], "Body", dg)
            whale_rig_euler = self.object_rotation_euler(whale_rig, dg)
            whale_pitch = float(whale_body_euler[0]) if whale_body_euler is not None else None
            whale_yaw = float(whale_body_euler[1]) if whale_body_euler is not None else None
            whale_roll = float(whale_body_euler[2]) if whale_body_euler is not None else None
            step_body_tilt = None
            if step_body_euler is not None:
                step_body_tilt = max(abs(float(step_body_euler[0])), abs(float(step_body_euler[2])))

            step_data = _collect_world_mesh_data(step_solid_meshes, dg)
            body_data = _collect_world_mesh_data(whale_torso_meshes, dg)
            hat_data = _collect_world_mesh_data(whale_hat_meshes, dg)
            bvh_note = ""
            if step_data["errors"] or body_data["errors"] or hat_data["errors"]:
                body_overlap_pairs = None
                body_surface_gap = None
                overlap_pairs = None
                bvh_note = "; ".join(
                    step_data["errors"] + body_data["errors"] + hat_data["errors"])[:200]
            else:
                body_overlap_pairs = _bvh_overlap_count(
                    step_data["verts"], step_data["faces"],
                    body_data["verts"], body_data["faces"],
                )
                body_surface_gap = _bvh_surface_distance(
                    step_data["verts"], step_data["faces"],
                    body_data["verts"], body_data["faces"],
                )
                overlap_pairs = _bvh_overlap_count(
                    step_data["verts"], step_data["faces"],
                    hat_data["verts"], hat_data["faces"],
                )
                if body_overlap_pairs is None or body_surface_gap is None or overlap_pairs is None:
                    bvh_note = "BVH build/overlap/distance failed"
            ok_body_gap = (
                body_surface_gap is not None
                and math.isfinite(body_surface_gap)
                and V24_RIDE_STEP_BODY_GAP_MIN - 1e-9 <= body_surface_gap <= V24_RIDE_STEP_BODY_GAP_MAX + 1e-9
            )
            ok_body_zero = (
                body_overlap_pairs is not None
                and body_overlap_pairs <= V24_RIDE_BODY_PENETRATION_MAX
            )
            ok_hat_zero = (
                overlap_pairs is not None
                and overlap_pairs <= V23_RIDE_HAT_PENETRATION_MAX
            )

            ok = ok_step_above and ok_whale_above and ok_body_gap and ok_body_zero and ok_hat_zero
            issues = []
            if not ok_step_above:
                issues.append("StepBlob not above bench+%.3f: min_z=%.5f" % (
                    V23_RIDE_ABOVE_BENCH_MIN, step_min_z))
            if not ok_whale_above:
                issues.append("DSWhale not above bench+%.3f: min_z=%.5f" % (
                    V23_RIDE_ABOVE_BENCH_MIN, whale_min_z))
            if not ok_body_gap:
                issues.append("step-to-DS_Body surface gap=%s m outside [%.3f, %.3f]" % (
                    ("%.5f" % body_surface_gap) if body_surface_gap is not None else "n/a",
                    V24_RIDE_STEP_BODY_GAP_MIN, V24_RIDE_STEP_BODY_GAP_MAX))
            if not ok_body_zero:
                issues.append("StepBlob/DS_Body mesh penetration: %s intersecting triangle pair(s) (required 0)" % (
                    body_overlap_pairs if body_overlap_pairs is not None else "n/a"))
            if not ok_hat_zero:
                issues.append("StepBlob/DS_Hat mesh penetration: %s intersecting triangle pair(s) (required 0)%s" % (
                    overlap_pairs if overlap_pairs is not None else "n/a",
                    (" [" + bvh_note + "]") if bvh_note else ""))
            status = "PASS" if ok else "FAIL"
            row.update({
                "step_min_z": step_min_z,
                "step_bottom_min_z": step_bottom_min_z,
                "whale_min_z": whale_min_z,
                "whale_body_max_z": whale_body_max_z,
                "step_to_whale_back_gap": vertical_gap,
                "step_to_body_surface_gap": body_surface_gap,
                "body_intersecting_triangle_pairs": body_overlap_pairs,
                "floor_limit": floor_limit,
                "aabb_center_xy_dist": aabb_center_xy,
                "centroid_xy_dist": centroid_xy,
                "center_dist_xy": center_dist_xy,
                "legacy_center_ok": legacy_center_ok,
                "rig_origin_xy_dist": rig_origin_xy,
                "hat_intersecting_triangle_pairs": overlap_pairs,
                "whale_body_euler": list(whale_body_euler) if whale_body_euler is not None else None,
                "whale_pitch_rad": whale_pitch,
                "whale_roll_rad": whale_roll,
                "whale_yaw_rad": whale_yaw,
                "whale_rig_euler": list(whale_rig_euler) if whale_rig_euler is not None else None,
                "step_body_euler": list(step_body_euler) if step_body_euler is not None else None,
                "step_body_tilt_rad": step_body_tilt,
                "step_body_tilt_deg": (math.degrees(step_body_tilt) if step_body_tilt is not None else None),
                "step_centroid": tuple(float(v) for v in s_centroid),
                "whale_centroid": tuple(float(v) for v in w_centroid),
                "status": status,
            })
            if not ok:
                ride_violations.append("f%d: %s" % (frame, "; ".join(issues)))
            rec.add(
                cid, 5, status, frame,
                "V24 dynamic chubby-whale ride @f%d: step_min_z=%.5f, whale_min_z=%.5f (both required > %.3f); "
                "step_to_DS_Body_surface_gap=%s m (required in [%.3f, %.3f]), body_intersecting_triangles=%s (required 0); "
                "hat_meshes=%s, hat_intersecting_triangles=%s (required 0); "
                "whale_pitch=%s rad, whale_roll=%s rad, whale_yaw=%s rad; step_body_tilt=%s rad (%s deg); "
                "[legacy vertical_gap=%.5f, center_dist_xy=%.5f (ok=%s)]%s" % (
                    frame, step_min_z, whale_min_z, floor_limit,
                    ("%.5f" % body_surface_gap) if body_surface_gap is not None else "n/a",
                    V24_RIDE_STEP_BODY_GAP_MIN, V24_RIDE_STEP_BODY_GAP_MAX,
                    body_overlap_pairs if body_overlap_pairs is not None else "n/a",
                    row["hat_meshes"],
                    overlap_pairs if overlap_pairs is not None else "n/a",
                    ("%.4f" % whale_pitch) if whale_pitch is not None else "n/a",
                    ("%.4f" % whale_roll) if whale_roll is not None else "n/a",
                    ("%.4f" % whale_yaw) if whale_yaw is not None else "n/a",
                    ("%.4f" % step_body_tilt) if step_body_tilt is not None else "n/a",
                    ("%.2f" % math.degrees(step_body_tilt)) if step_body_tilt is not None else "n/a",
                    vertical_gap, center_dist_xy, legacy_center_ok,
                    "" if ok else " -> " + "; ".join(issues),
                ),
                row,
            )
            ride_rows.append(row)

        # ---- 5.1b V24 骑行倾角活跃度：f420..f500 整段团子与鲸鱼若仍 0 倾斜则 WARN ----
        window_start, window_end = V24_RIDE_TILT_WINDOW
        activity_frames = list(range(
            int(window_start), int(window_end) + 1, int(V24_RIDE_TILT_SAMPLE_STEP)))
        if activity_frames and activity_frames[-1] != int(window_end):
            activity_frames.append(int(window_end))
        max_whale_pitch = 0.0
        max_whale_roll = 0.0
        max_whale_rig_tilt = 0.0
        max_step_tilt = 0.0
        activity_samples = 0
        for af in activity_frames:
            dg_a = self.set_frame(af)
            w_e = self.pose_bone_euler(SPEC.DS_WHALE["rig_name"], "Body", dg_a)
            s_e = self.pose_bone_euler(SPEC.STEP_BLOB["rig_name"], "Body", dg_a)
            w_rig_e = self.object_rotation_euler(whale_rig, dg_a)
            if w_e is None and s_e is None:
                continue
            activity_samples += 1
            if w_e is not None:
                max_whale_pitch = max(max_whale_pitch, abs(float(w_e[0])))
                max_whale_roll = max(max_whale_roll, abs(float(w_e[2])))
            if w_rig_e is not None:
                max_whale_rig_tilt = max(
                    max_whale_rig_tilt, abs(float(w_rig_e[0])), abs(float(w_rig_e[1])))
            if s_e is not None:
                max_step_tilt = max(
                    max_step_tilt, abs(float(s_e[0])), abs(float(s_e[2])))
        max_whale_tilt = max(max_whale_pitch, max_whale_roll, max_whale_rig_tilt)
        stiff_ride = (
            activity_samples > 0
            and max_whale_tilt <= V24_RIDE_TILT_ACTIVITY_MIN_RAD
            and max_step_tilt <= V24_RIDE_TILT_ACTIVITY_MIN_RAD
        )
        if activity_samples <= 0:
            activity_status = "WARN"
            activity_issue = "unable to sample ride pose activity"
        elif stiff_ride:
            activity_status = "WARN"
            activity_issue = (
                " -> STIFF RIDE WARN: whale pitch/roll=%.5f/%.5f rad and step Body tilt=%.5f rad "
                "over entire f%d..f%d (both completely rigid 0 tilt)" % (
                    max_whale_pitch, max_whale_roll, max_step_tilt, window_start, window_end))
        else:
            activity_status = "PASS"
            activity_issue = ""
        rec.add(
            "V24_RIDE_PITCH_ROLL_ACTIVITY", 5, activity_status, int(window_start),
            "V24 ride pitch/roll activity f%d..f%d (%d sampled frames): max whale |pitch|=%.5f rad, "
            "|roll|=%.5f rad, |rig_tilt|=%.5f rad; max step Body tilt=%.5f rad (%.2f deg)%s" % (
                window_start, window_end, activity_samples,
                max_whale_pitch, max_whale_roll, max_whale_rig_tilt,
                max_step_tilt, math.degrees(max_step_tilt), activity_issue,
            ),
            {
                "window": [int(window_start), int(window_end)],
                "sample_step": int(V24_RIDE_TILT_SAMPLE_STEP),
                "sampled_frames": activity_frames,
                "activity_samples": activity_samples,
                "max_whale_pitch_rad": max_whale_pitch,
                "max_whale_roll_rad": max_whale_roll,
                "max_whale_rig_tilt_rad": max_whale_rig_tilt,
                "max_step_body_tilt_rad": max_step_tilt,
                "max_step_body_tilt_deg": math.degrees(max_step_tilt),
                "stiff_ride_warn": bool(stiff_ride),
                "activity_threshold_rad": V24_RIDE_TILT_ACTIVITY_MIN_RAD,
                "status": activity_status,
            },
        )

        failed_ride = [r["frame"] for r in ride_rows if r["status"] != "PASS"]
        ride_ok = not failed_ride
        first_ride_fail = failed_ride[0] if failed_ride else V23_RIDE_FRAMES[0]
        rec.add(
            "V23_CHUBBY_WHALE_RIDE", 5, "PASS" if ride_ok else "FAIL", first_ride_fail,
            "V24 dynamic chubby-whale ride @ %d sampled frames (f%s): both heroes > bench+%.3f m, "
            "step-to-DS_Body surface gap in [%.3f, %.3f] m, StepBlob/DS_Body & StepBlob/DS_Hat "
            "intersecting triangles == 0; pitch/roll window max whale pitch=%.4f roll=%.4f step tilt=%.4f rad%s" % (
                len(ride_rows), ", f".join(str(f) for f in V23_RIDE_FRAMES),
                V23_RIDE_ABOVE_BENCH_MIN, V24_RIDE_STEP_BODY_GAP_MIN, V24_RIDE_STEP_BODY_GAP_MAX,
                max_whale_pitch, max_whale_roll, max_step_tilt,
                "" if ride_ok else " -> %d/%d FRAME(S) VIOLATE: %s" % (
                    len(failed_ride), len(ride_rows), " | ".join(ride_violations[:12])),
            ),
            {
                "sampled_frames": list(V23_RIDE_FRAMES),
                "bench_z": BENCH_Z,
                "above_bench_min": V23_RIDE_ABOVE_BENCH_MIN,
                "required_step_body_surface_gap_range": [
                    V24_RIDE_STEP_BODY_GAP_MIN, V24_RIDE_STEP_BODY_GAP_MAX],
                "required_body_intersecting_triangles_max": V24_RIDE_BODY_PENETRATION_MAX,
                "required_hat_penetration_max": V23_RIDE_HAT_PENETRATION_MAX,
                "legacy_step_gap_range": [V23_RIDE_STEP_GAP_MIN, V23_RIDE_STEP_GAP_MAX],
                "legacy_max_center_dist": V23_RIDE_MAX_CENTER_DIST,
                "hat_mesh_names": [o.name for o in whale_hat_meshes],
                "ride_activity_window": [int(window_start), int(window_end)],
                "ride_activity_pitch_roll_summary": {
                    "max_whale_pitch_rad": max_whale_pitch,
                    "max_whale_roll_rad": max_whale_roll,
                    "max_whale_rig_tilt_rad": max_whale_rig_tilt,
                    "max_step_body_tilt_rad": max_step_tilt,
                    "stiff_ride_warn": bool(stiff_ride),
                },
                "per_frame": ride_rows,
                "failed_frames": failed_ride,
                "violations": ride_violations,
            },
        )

        # ---- 5.2 f528 树顶咔哒绝杀 ----
        frame = APEX_CLICK_FRAME
        dg = self.set_frame(frame)
        gold = bpy.data.objects.get("Prop_GoldCheck")
        cid = "C5_apex_click_f0528"
        if gold is None:
            rec.add(cid, 5, "FAIL", frame, "Missing Prop_GoldCheck @f%d" % frame)
        else:
            gpts = _hierarchy_points(gold, dg)
            gm = self.obj_world_matrix(gold, dg)
            if gpts.shape[0] == 0 or not np.isfinite(gpts).all():
                rec.add(cid, 5, "FAIL", frame,
                        "Prop_GoldCheck mesh points empty/non-finite @f%d" % frame)
            else:
                gmin, gmax, gcenter = _aabb(gpts)
                center = Vector((float(gcenter[0]), float(gcenter[1]), float(gcenter[2])))
                target = Vector(APEX_CLICK_POS)
                err = float((center - target).length)
                root_pos = gm.translation.copy() if gm is not None else center
                err_root = float((root_pos - target).length)
                socket_pos = SPEC.PROPS["hero_tree"]["socket_pos"]
                err_socket_pos = float((center - Vector(socket_pos)).length)
                ok = math.isfinite(err) and err <= APEX_CLICK_TOL + 1e-6
                rec.add(
                    cid, 5, "PASS" if ok else "FAIL", frame,
                    "Apex click @f528: GoldCheck center=%s -> dist to socket_click_pos=%s = %.5f m "
                    "(required <= %.3f); root_dist=%.5f; dist_to_tree_socket_pos=%.5f%s" % (
                        _fmt3(center), _fmt3(target), err, APEX_CLICK_TOL,
                        err_root, err_socket_pos,
                        "" if ok else " -> GOLD CHECK MISSED TREE SOCKET",
                    ),
                    {
                        "gold_center": tuple(center),
                        "gold_root_pos": tuple(root_pos),
                        "target_socket_click_pos": tuple(target),
                        "distance_error": err,
                        "root_distance_error": err_root,
                        "tree_socket_pos": tuple(socket_pos),
                        "distance_to_tree_socket_pos": err_socket_pos,
                        "tolerance": APEX_CLICK_TOL,
                        "gold_aabb_min": tuple(gmin),
                        "gold_aabb_max": tuple(gmax),
                    },
                )

        # ---- 5.3 f612 贴贴高光：亲密靠近但零严重躯干穿透 ----
        frame = NUZZLE_FRAME
        dg = self.set_frame(frame)
        cid = "C5_nuzzle_f0612"
        if step_rig is None or whale_rig is None:
            rec.add(cid, 5, "FAIL", frame,
                    "Missing StepBlob_Rig or DSWhale_Rig @f612")
        else:
            sm = self.obj_world_matrix(step_rig, dg)
            wm = self.obj_world_matrix(whale_rig, dg)
            spts = _collect_points(step_meshes, dg) if step_meshes else np.zeros((0, 3))
            wpts = _collect_points(whale_meshes, dg) if whale_meshes else np.zeros((0, 3))
            if sm is None or wm is None or spts.shape[0] == 0 or wpts.shape[0] == 0:
                rec.add(cid, 5, "FAIL", frame,
                        "Cannot compute nuzzle distances @f612 (matrices=%s/%s, step_pts=%d, whale_pts=%d)" % (
                            sm is not None, wm is not None, spts.shape[0], wpts.shape[0]))
            elif not (np.isfinite(spts).all() and np.isfinite(wpts).all()):
                rec.add(cid, 5, "FAIL", frame,
                        "StepBlob/DSWhale vertices contain NaN/Inf @f612")
            else:
                rig_xy = float(math.hypot(
                    float(wm.translation.x - sm.translation.x),
                    float(wm.translation.y - sm.translation.y),
                ))
                s_min, s_max, s_center = _aabb(spts)
                w_min, w_max, w_center = _aabb(wpts)
                aabb_xy = float(math.hypot(
                    float(w_center[0] - s_center[0]),
                    float(w_center[1] - s_center[1]),
                ))
                s_centroid = spts.mean(axis=0)
                w_centroid = wpts.mean(axis=0)
                centroid_xy = float(math.hypot(
                    float(w_centroid[0] - s_centroid[0]),
                    float(w_centroid[1] - s_centroid[1]),
                ))
                centroid_3d = float(np.linalg.norm(w_centroid - s_centroid))
                # 取三种“水平中心距”度量：全部必须落入 [0.170, 0.300]（大肥鱼变宽后放宽）
                metrics_list = [rig_xy, aabb_xy, centroid_xy]
                close_metric = max(metrics_list)
                penetration_metric = min(metrics_list)
                ok_close = close_metric <= NUZZLE_HORIZ_MAX + 1e-6
                ok_pen = penetration_metric >= NUZZLE_HORIZ_MIN - 1e-6

                # 双主角实体网格：零相交三角面 + 脸颊表面净距 <= 0.025m
                step_data = _collect_world_mesh_data(step_solid_meshes, dg)
                whale_data = _collect_world_mesh_data(whale_solid_meshes, dg)
                bvh_note = ""
                if step_data["errors"] or whale_data["errors"]:
                    tri_pairs = None
                    cheek_gap = None
                    bvh_note = "; ".join(step_data["errors"] + whale_data["errors"])[:200]
                else:
                    tri_pairs = _bvh_overlap_count(
                        step_data["verts"], step_data["faces"],
                        whale_data["verts"], whale_data["faces"],
                    )
                    if tri_pairs is None:
                        cheek_gap = None
                        bvh_note = "BVH build/overlap failed"
                    else:
                        cheek_gap = _bvh_surface_distance(
                            step_data["verts"], step_data["faces"],
                            whale_data["verts"], whale_data["faces"],
                        )
                ok_tri = (
                    tri_pairs is not None
                    and tri_pairs <= NUZZLE_INTERSECTING_TRI_MAX
                )
                ok_cheek = (
                    cheek_gap is not None and math.isfinite(cheek_gap)
                    and cheek_gap <= NUZZLE_CHEEK_GAP_MAX + 1e-6
                )
                ok = ok_close and ok_pen and ok_tri and ok_cheek
                issues = []
                if not ok_close:
                    issues.append("not close enough: max horizontal center dist=%.5f > %.3f m" % (
                        close_metric, NUZZLE_HORIZ_MAX))
                if not ok_pen:
                    issues.append("severe torso overlap: min horizontal center dist=%.5f < %.3f m" % (
                        penetration_metric, NUZZLE_HORIZ_MIN))
                if not ok_tri:
                    issues.append("StepBlob/DSWhale mesh penetration: %s intersecting triangle pair(s) (required 0)%s" % (
                        tri_pairs if tri_pairs is not None else "n/a",
                        (" [" + bvh_note + "]") if bvh_note else ""))
                if not ok_cheek:
                    issues.append("cheek surface gap=%s m exceeds %.3f m or unavailable%s" % (
                        ("%.5f" % cheek_gap) if cheek_gap is not None else "n/a",
                        NUZZLE_CHEEK_GAP_MAX,
                        (" [" + bvh_note + "]") if bvh_note else ""))
                rec.add(
                    cid, 5, "PASS" if ok else "FAIL", frame,
                    "Nuzzle @f612: rig_xy=%.5f m, aabb_center_xy=%.5f m, centroid_xy=%.5f m; "
                    "closeness max=%.5f (<= %.3f), penetration min=%.5f (>= %.3f); centroid_3d=%.5f; "
                    "intersecting_triangle_pairs=%s (required 0); cheek_surface_gap=%s m (<= %.3f)%s" % (
                        rig_xy, aabb_xy, centroid_xy, close_metric, NUZZLE_HORIZ_MAX,
                        penetration_metric, NUZZLE_HORIZ_MIN, centroid_3d,
                        tri_pairs if tri_pairs is not None else "n/a",
                        ("%.5f" % cheek_gap) if cheek_gap is not None else "n/a",
                        NUZZLE_CHEEK_GAP_MAX,
                        "" if ok else " -> " + "; ".join(issues),
                    ),
                    {
                        "rig_xy_dist": rig_xy,
                        "aabb_center_xy_dist": aabb_xy,
                        "centroid_xy_dist": centroid_xy,
                        "centroid_3d_dist": centroid_3d,
                        "close_metric": close_metric,
                        "penetration_metric": penetration_metric,
                        "required_range": [NUZZLE_HORIZ_MIN, NUZZLE_HORIZ_MAX],
                        "intersecting_triangle_pairs": tri_pairs,
                        "required_intersecting_triangles_max": NUZZLE_INTERSECTING_TRI_MAX,
                        "cheek_surface_gap_m": cheek_gap,
                        "required_cheek_gap_max": NUZZLE_CHEEK_GAP_MAX,
                        "step_collision_meshes": step_data["object_names"],
                        "whale_collision_meshes": whale_data["object_names"],
                        "step_aabb_min": tuple(s_min), "step_aabb_max": tuple(s_max),
                        "whale_aabb_min": tuple(w_min), "whale_aabb_max": tuple(w_max),
                        "step_centroid": tuple(s_centroid),
                        "whale_centroid": tuple(w_centroid),
                    },
                )

    # =======================================================================
    # C6 显隐防剧透纪律
    # =======================================================================
    def audit_category_6(self):
        rec = self.rec
        # ---- 6.1 Act1 后期道具严格隐藏 ----
        frames = ACT1_SPOT_FRAMES if self.mode == "blend" else [1]
        if self.mode != "blend":
            rec.add(
                "C6_act1_other_frames_skip", 6, "INFO", "all",
                "Asset-only mode: Act1 hidden spot frames f158/f190/f314/f360 require animated .blend; only f1 checked",
            )
        for frame in frames:
            dg = self.set_frame(frame)
            for short, prop_name, alpha_key in ACT1_HIDDEN_PROPS:
                cid = "C6_act1_hidden_%s_f%04d" % (short, frame)
                root = bpy.data.objects.get(prop_name)
                if root is None:
                    rec.add(cid, 6, "FAIL", frame, "Missing prop object: %s" % prop_name)
                    continue
                offenders = []
                hidden_objs = 0
                total_objs = 0
                for obj in _iter_hierarchy(root):
                    total_objs += 1
                    hidden, detail_str = self.object_hidden_reason(obj, dg)
                    if hidden:
                        hidden_objs += 1
                    else:
                        offenders.append("%s(%s)" % (obj.name, detail_str))
                alpha = _socket_value_at(self.shader_nodes.get(alpha_key), frame)
                alpha_ok = (alpha is None) or (alpha <= 0.02 + 1e-9)
                ok = (len(offenders) == 0) and alpha_ok
                issues = []
                if offenders:
                    issues.append("SPOILER VISIBLE: " + ", ".join(offenders[:6]))
                if not alpha_ok:
                    issues.append("shader %s=%.4f > 0.02 while hidden" % (alpha_key, alpha))
                rec.add(
                    cid, 6, "PASS" if ok else "FAIL", frame,
                    "%s hidden @Act1 f%d: %d/%d hierarchy objects hidden (hide_render or max_scale<=%.2f); "
                    "%s=%s%s" % (
                        prop_name, frame, hidden_objs, total_objs, ACT1_HIDDEN_SCALE_MAX,
                        alpha_key, ("%.4f" % alpha) if alpha is not None else "None",
                        "" if ok else " -> " + "; ".join(issues),
                    ),
                    {
                        "hidden_objects": hidden_objs,
                        "total_objects": total_objs,
                        "offenders": offenders[:20],
                        "alpha_key": alpha_key,
                        "alpha": alpha,
                    },
                )

        # ---- 6.2 f1..f225 DSWhale_Rig 隐藏不穿盒 ----
        if self.mode != "blend":
            rec.add(
                "C6_whale_hidden_skip", 6, "INFO", "all",
                "Asset-only mode: DSWhale_Rig hide discipline across f1..f225 requires animated .blend; skipped",
            )
        else:
            col_duo = bpy.data.collections.get("Hero_Step_Duo")
            whale_rig = bpy.data.objects.get(SPEC.DS_WHALE["rig_name"])
            whale_meshes = _rig_meshes(whale_rig, col_duo)
            if whale_rig is None or not whale_meshes:
                rec.add(
                    "C6_whale_hidden_f0001_f0225", 6, "FAIL", 1,
                    "DSWhale_Rig or whale meshes not found (rig=%s, meshes=%d)" % (
                        whale_rig is not None, len(whale_meshes)),
                )
            else:
                visible_frames = []
                samples = []
                for frame in range(WHALE_HIDDEN_START, WHALE_HIDDEN_END + 1):
                    dg = self.set_frame(frame)
                    vcount, vnames = self._visible_mesh_count(whale_meshes, dg)
                    if vcount > 0:
                        visible_frames.append(frame)
                        if len(samples) < 6:
                            samples.append({"frame": frame, "visible_geom": vcount, "sample": vnames})
                ok = not visible_frames
                rec.add(
                    "C6_whale_hidden_f0001_f0225", 6, "PASS" if ok else "FAIL",
                    visible_frames[0] if visible_frames else 1,
                    "DSWhale_Rig hidden across f%d..f%d: %d/%d frames show visible whale mesh%s" % (
                        WHALE_HIDDEN_START, WHALE_HIDDEN_END,
                        len(visible_frames), WHALE_HIDDEN_END - WHALE_HIDDEN_START + 1,
                        "" if ok else " -> VISIBLE AT %d FRAMES (e.g. %s)" % (
                            len(visible_frames), ", ".join("f%d" % f for f in visible_frames[:12])),
                    ),
                    {
                        "checked_frames": WHALE_HIDDEN_END - WHALE_HIDDEN_START + 1,
                        "visible_frame_count": len(visible_frames),
                        "visible_frames": visible_frames[:60],
                        "samples": samples,
                    },
                )

        # ---- 6.3 Act2 对应时刻可见性 ----
        if self.mode != "blend":
            rec.add(
                "C6_act2_visible_skip", 6, "INFO", "all",
                "Asset-only mode: Act2 visibility beats f536/f568/f680/f700/f720 require animated .blend; skipped",
            )
            return

        def check_visible(root, cid, frame, prop_name, alpha_key, min_alpha, require_all_geom):
            dg = self.set_frame(frame)
            if root is None:
                rec.add(cid, 6, "FAIL", frame, "Missing prop object: %s" % prop_name)
                return
            eo = self.eobj(root, dg)
            root_hide = bool(getattr(eo, "hide_render", False)) if eo is not None else True
            try:
                root_scale = max(abs(float(s)) for s in eo.matrix_world.to_scale()) if eo is not None else 0.0
            except Exception:
                root_scale = 0.0
            vcount, vnames = self.visible_geom_count(root, dg)
            total_geom = 0
            for obj in _iter_hierarchy(root):
                if obj.type in GEOM_TYPES:
                    total_geom += 1
            alpha = _socket_value_at(self.shader_nodes.get(alpha_key), frame) if alpha_key else None
            alpha_ok = (alpha is not None) and (alpha >= min_alpha - 1e-6)
            geom_ok = (vcount == total_geom and total_geom > 0) if require_all_geom else (vcount > 0)
            ok = (not root_hide) and root_scale > ACT1_HIDDEN_SCALE_MAX and geom_ok and alpha_ok
            issues = []
            if root_hide:
                issues.append("root hide_render=True")
            if root_scale <= ACT1_HIDDEN_SCALE_MAX:
                issues.append("root_scale=%.5f" % root_scale)
            if not geom_ok:
                issues.append("visible_geom=%d/%d" % (vcount, total_geom))
            if alpha is None:
                issues.append("shader %s missing" % alpha_key)
            elif alpha < min_alpha - 1e-6:
                issues.append("%s=%.4f < %.2f" % (alpha_key, alpha, min_alpha))
            rec.add(
                cid, 6, "PASS" if ok else "FAIL", frame,
                "%s visible @f%d: hide_render=%s root_scale=%.4f visible_geom=%d/%d %s=%s "
                "(required >= %.2f)%s" % (
                    prop_name, frame, root_hide, root_scale, vcount, total_geom,
                    alpha_key, ("%.4f" % alpha) if alpha is not None else "None", min_alpha,
                    "" if ok else " -> " + "; ".join(issues),
                ),
                {
                    "hide_render": root_hide,
                    "root_scale": root_scale,
                    "visible_geom_count": vcount,
                    "total_geom_count": total_geom,
                    "visible_geom_sample": vnames,
                    "alpha_key": alpha_key,
                    "alpha": alpha,
                    "min_alpha": min_alpha,
                },
            )

        crown = bpy.data.objects.get("Prop_TreeCrown")
        for frame in ACT2_CROWN_FRAMES:
            check_visible(crown, "C6_act2_visible_tree_crown_f%04d" % frame, frame,
                          "Prop_TreeCrown", "crown_alpha", VISIBLE_ALPHA_MIN, False)

        cube = bpy.data.objects.get("Prop_Step5Cube")
        for frame in ACT2_CUBE_FRAMES:
            check_visible(cube, "C6_act2_visible_step5_cube_f%04d" % frame, frame,
                          "Prop_Step5Cube", "cube_alpha", VISIBLE_ALPHA_MIN, False)

        title = bpy.data.objects.get("Title_Group")
        for frame in ACT2_TITLE_FRAMES:
            check_visible(title, "C6_act2_visible_title_f%04d" % frame, frame,
                          "Title_Group", "title_alpha", TITLE_ALPHA_MIN, True)

    # =======================================================================
    # C7 7 机位安全区与 Cam_Shot7 严格单调拉远
    # =======================================================================
    def _camera_world_location(self, cam, frame):
        """优先使用无父级/无位置约束相机的 location F-Curve，避免为每帧触发整场景 depsgraph。"""
        if cam is None:
            return None
        loc_constraint_types = {
            "FOLLOW_PATH", "COPY_LOCATION", "LIMIT_LOCATION", "CLAMP_TO",
            "TRANSFORM", "SHRINKWRAP", "ARMATURE", "CHILD_OF",
            "COPY_TRANSFORMS", "ACTION", "OBJECT_SOLVER",
        }
        try:
            loc_constraints = [c for c in cam.constraints if c.type in loc_constraint_types]
        except Exception:
            loc_constraints = []
        if cam.parent is None and not loc_constraints:
            x = _object_fcurve_value(cam, "location", 0, frame)
            y = _object_fcurve_value(cam, "location", 1, frame)
            z = _object_fcurve_value(cam, "location", 2, frame)
            if all(math.isfinite(v) for v in (x, y, z)):
                return Vector((x, y, z))
        dg = self.set_frame(frame)
        m = self.obj_world_matrix(cam, dg)
        return m.translation.copy() if m is not None else None

    def audit_category_7(self):
        rec = self.rec
        if self.mode != "blend":
            rec.add(
                "C7_cameras_skip", 7, "INFO", "all",
                "Asset-only mode: no .blend cameras / timeline markers; camera audit skipped",
            )
            return
        bounds = SPEC.ROOM_SAFE_BOUNDS
        sx_min, sx_max = float(bounds["x_min"]), float(bounds["x_max"])
        sy_min, sy_max = float(bounds["y_min"]), float(bounds["y_max"])
        sz_min, sz_max = float(bounds["z_min"]), float(bounds["z_max"])
        markers = list(self.scene.timeline_markers)

        # 7.1 相机对象存在 + 7.2 timeline_markers 存在/绑定 + 7.3 全程安全区
        for shot in SPEC.SHOTS:
            sid = int(shot["id"])
            cam_name = shot["cam"]
            cam = bpy.data.objects.get(cam_name)
            cam_ok = cam is not None and cam.type == "CAMERA"
            rec.add(
                "C7_cam_exist_shot%d" % sid, 7, "PASS" if cam_ok else "FAIL", int(shot["start"]),
                "Camera %s exists as CAMERA object" % cam_name if cam_ok
                else "Missing camera %s (found=%s)" % (
                    cam_name, cam.type if cam is not None else "None"),
                {"camera": cam_name, "type": cam.type if cam is not None else None},
            )

            start_f = int(shot["start"])
            at_start = [m for m in markers if int(m.frame) == start_f]

            def _marker_cam(m):
                return getattr(m, "camera", None) if hasattr(m, "camera") else None

            bound = [m for m in at_start if cam is not None and _marker_cam(m) == cam]
            named = [
                m for m in at_start
                if (cam_name in str(m.name)) or ("Shot%d" % sid in str(m.name))
                or (str(shot["name"]) in str(m.name))
            ]
            if not at_start:
                status = "FAIL"
                detail = "No timeline marker at frame %d for %s (markers present: %s)" % (
                    start_f, cam_name,
                    ", ".join("%s@%d" % (m.name, m.frame) for m in markers) or "none",
                )
            elif bound:
                status = "PASS"
                detail = "Timeline marker %s@%d bound to camera %s" % (bound[0].name, start_f, cam_name)
            elif any(_marker_cam(m) is None for m in at_start) and named:
                status = "WARN"
                detail = "Timeline marker %s@%d exists and matches shot name but marker.camera is unbound" % (
                    named[0].name, start_f)
            else:
                got_cams = [
                    "%s->%s" % (m.name, _marker_cam(m).name if _marker_cam(m) is not None else "None")
                    for m in at_start
                ]
                status = "FAIL"
                detail = "Timeline marker at f%d not bound to %s (found: %s)" % (
                    start_f, cam_name, ", ".join(got_cams))
            rec.add(
                "C7_marker_shot%d" % sid, 7, status, start_f, detail,
                {
                    "markers_count": len(markers),
                    "markers_at_start": [
                        {"name": m.name, "frame": int(m.frame),
                         "camera": _marker_cam(m).name if _marker_cam(m) is not None else None}
                        for m in at_start
                    ],
                },
            )

            if cam is not None and cam.type == "CAMERA":
                # 对纯关键帧相机做全 720 帧 F-Curve 采样；带父级/位置约束相机对 SAMPLE_FRAMES 做 depsgraph 采样
                loc_constraint_types = {
                    "FOLLOW_PATH", "COPY_LOCATION", "LIMIT_LOCATION", "CLAMP_TO",
                    "TRANSFORM", "SHRINKWRAP", "ARMATURE", "CHILD_OF",
                    "COPY_TRANSFORMS", "ACTION", "OBJECT_SOLVER",
                }
                try:
                    needs_dg = (cam.parent is not None) or any(
                        c.type in loc_constraint_types for c in cam.constraints)
                except Exception:
                    needs_dg = True
                check_frames = list(SAMPLE_FRAMES) if needs_dg else list(range(1, 721))
                violations = []
                worst = None
                for f in check_frames:
                    loc = self._camera_world_location(cam, f)
                    if loc is None:
                        violations.append("f%d: no world transform" % f)
                        continue
                    axes = []
                    if not math.isfinite(loc.x) or loc.x < sx_min - 1e-6 or loc.x > sx_max + 1e-6:
                        axes.append("x=%.4f not in [%.2f,%.2f]" % (loc.x, sx_min, sx_max))
                    if not math.isfinite(loc.y) or loc.y < sy_min - 1e-6 or loc.y > sy_max + 1e-6:
                        axes.append("y=%.4f not in [%.2f,%.2f]" % (loc.y, sy_min, sy_max))
                    if not math.isfinite(loc.z) or loc.z < sz_min - 1e-6 or loc.z > sz_max + 1e-6:
                        axes.append("z=%.4f not in [%.2f,%.2f]" % (loc.z, sz_min, sz_max))
                    if axes:
                        item = "f%d @ (%.4f, %.4f, %.4f): %s" % (f, loc.x, loc.y, loc.z, "; ".join(axes))
                        violations.append(item)
                        if worst is None:
                            worst = (f, tuple(loc), axes)
                ok = not violations
                rec.add(
                    "C7_cam_bounds_shot%d" % sid, 7, "PASS" if ok else "FAIL",
                    worst[0] if worst else start_f,
                    "Camera %s sampled at %d frames inside ROOM_SAFE_BOUNDS "
                    "x[%.2f,%.2f] y[%.2f,%.2f] z[%.2f,%.2f]%s" % (
                        cam_name, len(check_frames), sx_min, sx_max, sy_min, sy_max, sz_min, sz_max,
                        "" if ok else " -> OUT OF BOUNDS at %d frame(s): %s" % (
                            len(violations), " | ".join(violations[:4])),
                    ),
                    {
                        "sampled_frames": len(check_frames),
                        "all_720_frames": not needs_dg,
                        "violations": violations[:20],
                        "violation_count": len(violations),
                    },
                )

        # 7.4 Cam_Shot7 世界 Y 严格单调递减/保持（f637..f720，允许 <= 0.002m）
        cam7 = bpy.data.objects.get("Cam_Shot7")
        if cam7 is None:
            rec.add("C7_shot7_monotonic_y", 7, "FAIL", SHOT7_START,
                    "Missing Cam_Shot7 for f%d..%d monotonic pullback check" % (
                        SHOT7_START, SHOT7_END))
        else:
            ys = {}
            for f in range(SHOT7_START, SHOT7_END + 1):
                loc = self._camera_world_location(cam7, f)
                ys[f] = float(loc.y) if loc is not None else float("nan")
            violations = []
            max_increase = -float("inf")
            worst_frame = SHOT7_START
            for f in range(SHOT7_START, SHOT7_END):
                y0, y1 = ys[f], ys[f + 1]
                if not (math.isfinite(y0) and math.isfinite(y1)):
                    violations.append("f%d->f%d: non-finite Y" % (f, f + 1))
                    continue
                dy = y1 - y0
                if dy > max_increase:
                    max_increase = dy
                    worst_frame = f
                if dy > SHOT7_MONO_TOL + 1e-9:
                    violations.append("f%d->f%d: y %.5f -> %.5f (dy=%+.5f > +%.3f)" % (
                        f, f + 1, y0, y1, dy, SHOT7_MONO_TOL))
            ok = not violations
            y_start = ys.get(SHOT7_START, float("nan"))
            y_end = ys.get(SHOT7_END, float("nan"))
            rec.add(
                "C7_shot7_monotonic_y", 7, "PASS" if ok else "FAIL",
                worst_frame if not ok else SHOT7_START,
                "Cam_Shot7 world Y f%d=%.5f -> f%d=%.5f; net_delta=%+.5f m; "
                "max step increase=%+.5f m at f%d (allowed <= +%.3f)%s" % (
                    SHOT7_START, y_start, SHOT7_END, y_end, y_end - y_start,
                    max_increase, worst_frame, SHOT7_MONO_TOL,
                    "" if ok else " -> PULLBACK REVERSAL: " + " | ".join(violations[:6]),
                ),
                {
                    "y_start": y_start,
                    "y_end": y_end,
                    "net_delta_y": y_end - y_start,
                    "max_step_increase": max_increase,
                    "worst_frame": worst_frame,
                    "violations": violations[:30],
                    "tolerance": SHOT7_MONO_TOL,
                    "frames_checked": SHOT7_END - SHOT7_START + 1,
                },
            )

    # =======================================================================
    # C8 8 帧故事板 NDC 构图零裁切
    # =======================================================================
    def _project_ndc(self, cam, points):
        """向量化世界->NDC 投影（与 bpy_extras.object_utils.world_to_camera_view 数值一致到 1e-6）。"""
        if points is None or len(points) == 0:
            return np.zeros((0, 3), dtype=np.float64)
        pts = np.asarray(points, dtype=np.float64)
        try:
            frame = [tuple(v) for v in cam.data.view_frame(scene=self.scene)]
            min_x = min(v[0] for v in frame)
            max_x = max(v[0] for v in frame)
            min_y = min(v[1] for v in frame)
            max_y = max(v[1] for v in frame)
            d = -float(frame[0][2])
            m_inv = np.array(cam.matrix_world.normalized().inverted(), dtype=np.float64)
            pc = _transform_points(pts, m_inv)
            z = -pc[:, 2]
            out = np.empty((pts.shape[0], 3), dtype=np.float64)
            if cam.data.type == "ORTHO":
                out[:, 0] = (pc[:, 0] - min_x) / (max_x - min_x + 1e-30)
                out[:, 1] = (pc[:, 1] - min_y) / (max_y - min_y + 1e-30)
                out[:, 2] = z
            else:
                safe_z = np.where(np.abs(z) > 1e-12, z, 1e-12)
                scale = d / safe_z
                out[:, 0] = (pc[:, 0] * scale - min_x) / (max_x - min_x + 1e-30)
                out[:, 1] = (pc[:, 1] * scale - min_y) / (max_y - min_y + 1e-30)
                out[:, 2] = z
            return out
        except Exception:
            from bpy_extras.object_utils import world_to_camera_view
            out = np.empty((len(points), 3), dtype=np.float64)
            for i, p in enumerate(points):
                co = world_to_camera_view(
                    self.scene, cam, Vector((float(p[0]), float(p[1]), float(p[2]))))
                out[i, 0] = float(co.x)
                out[i, 1] = float(co.y)
                out[i, 2] = float(co.z)
            return out

    def _shot_for_frame(self, frame):
        for shot in SPEC.SHOTS:
            if int(shot["start"]) <= int(frame) <= int(shot["end"]):
                return shot
        return None

    def _ndc_box_check(self, cid, frame, label, pts, cam, ndc_min, ndc_max,
                       optional_warn=False):
        rec = self.rec
        mn, mx, center = _aabb(pts)
        if mn is None:
            rec.add(cid, 8, "WARN" if optional_warn else "FAIL", frame,
                    "%s has no geometry to project @f%d" % (label, frame))
            return
        if not (np.isfinite(mn).all() and np.isfinite(mx).all() and np.isfinite(center).all()):
            rec.add(cid, 8, "WARN" if optional_warn else "FAIL", frame,
                    "%s has NaN/Inf bounds @f%d" % (label, frame))
            return
        corners = np.array([
            [x, y, z] for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])
        ], dtype=np.float64)
        top_center = np.array([[center[0], center[1], mx[2]]], dtype=np.float64)
        bot_center = np.array([[center[0], center[1], mn[2]]], dtype=np.float64)
        pts_proj = np.concatenate(
            [corners, np.array([center], dtype=np.float64), top_center, bot_center], axis=0)
        ndc = self._project_ndc(cam, pts_proj)
        if not np.isfinite(ndc).all():
            rec.add(cid, 8, "WARN" if optional_warn else "FAIL", frame,
                    "%s NDC projection contains NaN/Inf @f%d" % (label, frame))
            return
        c_ndc = ndc[8]
        top_ndc = ndc[9]
        bot_ndc = ndc[10]
        corner_ndc = ndc[:8]
        x_min, x_max = float(corner_ndc[:, 0].min()), float(corner_ndc[:, 0].max())
        y_min, y_max = float(corner_ndc[:, 1].min()), float(corner_ndc[:, 1].max())
        z_min = float(ndc[:, 2].min())
        center_ok = (
            (ndc_min - 1e-9 <= c_ndc[0] <= ndc_max + 1e-9)
            and (ndc_min - 1e-9 <= c_ndc[1] <= ndc_max + 1e-9)
            and c_ndc[2] > 0.0
        )
        corners_ok = (
            x_min >= ndc_min - 1e-9 and x_max <= ndc_max + 1e-9
            and y_min >= ndc_min - 1e-9 and y_max <= ndc_max + 1e-9
            and z_min > 0.0
        )
        head_ok = (ndc_min - 1e-9 <= top_ndc[1] <= ndc_max + 1e-9) and \
                  (ndc_min - 1e-9 <= top_ndc[0] <= ndc_max + 1e-9)
        feet_ok = (ndc_min - 1e-9 <= bot_ndc[1] <= ndc_max + 1e-9) and \
                  (ndc_min - 1e-9 <= bot_ndc[0] <= ndc_max + 1e-9)
        ok = center_ok and corners_ok and head_ok and feet_ok
        issues = []
        if not center_ok:
            issues.append("center out of frame at NDC(%.4f, %.4f, z=%.4f)" % (
                c_ndc[0], c_ndc[1], c_ndc[2]))
        if x_min < ndc_min - 1e-9 or x_max > ndc_max + 1e-9:
            issues.append("horizontal crop: x[%.4f, %.4f] outside [%.3f, %.3f]" % (
                x_min, x_max, ndc_min, ndc_max))
        if y_min < ndc_min - 1e-9:
            issues.append("bottom crop: y_min=%.4f < %.3f" % (y_min, ndc_min))
        if y_max > ndc_max + 1e-9:
            issues.append("top crop: y_max=%.4f > %.3f" % (y_max, ndc_max))
        if z_min <= 0.0:
            issues.append("geometry behind camera: z_min=%.4f" % z_min)
        if not head_ok:
            issues.append("head NDC y=%.4f x=%.4f" % (top_ndc[1], top_ndc[0]))
        if not feet_ok:
            issues.append("feet NDC y=%.4f x=%.4f" % (bot_ndc[1], bot_ndc[0]))
        if optional_warn and not ok:
            status = "WARN"
        else:
            status = "PASS" if ok else "FAIL"
        rec.add(
            cid, 8, status, frame,
            "%s NDC @f%d [cam=%s]: x[%.4f, %.4f] y[%.4f, %.4f] (allowed [%.3f, %.3f]); "
            "center=(%.4f, %.4f); top_y=%.4f bottom_y=%.4f; z_min=%.4f%s" % (
                label, frame, cam.name if cam is not None else "None",
                x_min, x_max, y_min, y_max, ndc_min, ndc_max,
                c_ndc[0], c_ndc[1], top_ndc[1], bot_ndc[1], z_min,
                "" if ok else " -> " + "; ".join(issues),
            ),
            {
                "ndc_x_min": x_min, "ndc_x_max": x_max,
                "ndc_y_min": y_min, "ndc_y_max": y_max,
                "center_ndc": [float(c_ndc[0]), float(c_ndc[1]), float(c_ndc[2])],
                "top_ndc_y": float(top_ndc[1]), "bottom_ndc_y": float(bot_ndc[1]),
                "ndc_z_min": z_min, "allowed": [ndc_min, ndc_max],
                "optional_warn": optional_warn,
            },
        )

    def _ndc_all_vertices_check(self, cid, frame, label, root, cam, dg,
                                ndc_min, ndc_max, optional_warn=False):
        rec = self.rec
        if root is None:
            rec.add(cid, 8, "WARN" if optional_warn else "FAIL", frame,
                    "Missing object %s @f%d" % (label, frame))
            return
        if cam is None:
            rec.add(cid, 8, "WARN" if optional_warn else "FAIL", frame,
                    "No camera available for %s projection @f%d" % (label, frame))
            return
        per_obj = []
        all_ndc_chunks = []
        all_world_chunks = []
        for obj in _iter_hierarchy(root):
            if obj.type not in GEOM_TYPES:
                continue
            eo = self.eobj(obj, dg)
            if eo is None:
                continue
            hide = bool(getattr(eo, "hide_render", False))
            try:
                sc = max(abs(float(s)) for s in eo.matrix_world.to_scale())
            except Exception:
                sc = 0.0
            if hide or sc <= ACT1_HIDDEN_SCALE_MAX:
                continue
            pts = _world_vertices(obj, dg)
            if pts is None or pts.shape[0] == 0:
                continue
            ndc = self._project_ndc(cam, pts)
            all_ndc_chunks.append(ndc)
            all_world_chunks.append(pts)
            per_obj.append({
                "name": obj.name,
                "verts": int(pts.shape[0]),
                "x_min": float(ndc[:, 0].min()), "x_max": float(ndc[:, 0].max()),
                "y_min": float(ndc[:, 1].min()), "y_max": float(ndc[:, 1].max()),
                "z_min": float(ndc[:, 2].min()),
            })
        if not all_ndc_chunks:
            rec.add(cid, 8, "WARN" if optional_warn else "FAIL", frame,
                    "%s has no visible projectable geometry @f%d" % (label, frame))
            return
        ndc_all = np.concatenate(all_ndc_chunks, axis=0)
        world_all = np.concatenate(all_world_chunks, axis=0)
        if not (np.isfinite(ndc_all).all() and np.isfinite(world_all).all()):
            rec.add(cid, 8, "WARN" if optional_warn else "FAIL", frame,
                    "%s projection/world points contain NaN/Inf @f%d" % (label, frame))
            return
        x_min, x_max = float(ndc_all[:, 0].min()), float(ndc_all[:, 0].max())
        y_min, y_max = float(ndc_all[:, 1].min()), float(ndc_all[:, 1].max())
        z_min = float(ndc_all[:, 2].min())
        wmin, wmax, _ = _aabb(world_all)
        ok = (
            x_min >= ndc_min - 1e-9 and x_max <= ndc_max + 1e-9
            and y_min >= ndc_min - 1e-9 and y_max <= ndc_max + 1e-9
            and z_min > 0.0
        )
        issues = []
        if x_min < ndc_min - 1e-9:
            issues.append("left crop x_min=%.4f < %.2f" % (x_min, ndc_min))
        if x_max > ndc_max + 1e-9:
            issues.append("right crop x_max=%.4f > %.2f" % (x_max, ndc_max))
        if y_min < ndc_min - 1e-9:
            issues.append("bottom crop y_min=%.4f < %.2f" % (y_min, ndc_min))
        if y_max > ndc_max + 1e-9:
            issues.append("top crop y_max=%.4f > %.2f" % (y_max, ndc_max))
        if z_min <= 0.0:
            issues.append("title behind camera z_min=%.4f" % z_min)
        worst_child = None
        if not ok and per_obj:
            def _overflow(rec_obj):
                return max(
                    ndc_min - rec_obj["x_min"],
                    rec_obj["x_max"] - ndc_max,
                    ndc_min - rec_obj["y_min"],
                    rec_obj["y_max"] - ndc_max,
                )
            worst = max(per_obj, key=_overflow)
            worst_child = worst["name"]
        status = "WARN" if (not ok and optional_warn) else ("PASS" if ok else "FAIL")
        rec.add(
            cid, 8, status, frame,
            "%s ALL %d world verts NDC @f%d [cam=%s]: x[%.4f, %.4f] y[%.4f, %.4f] "
            "(required [%.2f, %.2f]); z_min=%.4f; world_bounds x[%.3f,%.3f] y[%.3f,%.3f] z[%.3f,%.3f]%s" % (
                label, int(ndc_all.shape[0]), frame, cam.name,
                x_min, x_max, y_min, y_max, ndc_min, ndc_max, z_min,
                float(wmin[0]), float(wmax[0]), float(wmin[1]), float(wmax[1]),
                float(wmin[2]), float(wmax[2]),
                "" if ok else " -> " + "; ".join(issues) + (
                    " (worst child: %s)" % worst_child if worst_child else ""),
            ),
            {
                "vertex_count": int(ndc_all.shape[0]),
                "ndc_x_min": x_min, "ndc_x_max": x_max,
                "ndc_y_min": y_min, "ndc_y_max": y_max,
                "ndc_z_min": z_min,
                "required": [ndc_min, ndc_max],
                "worst_child": worst_child,
                "per_object": per_obj,
                "optional_warn": optional_warn,
            },
        )

    def audit_category_8(self):
        rec = self.rec
        if self.mode != "blend":
            rec.add(
                "C8_ndc_skip", 8, "INFO", "all",
                "Asset-only mode: no .blend cameras/keyframes; 8-frame storyboard NDC framing audit skipped",
            )
            return
        col_duo = bpy.data.collections.get("Hero_Step_Duo")
        step_rig = bpy.data.objects.get(SPEC.STEP_BLOB["rig_name"])
        whale_rig = bpy.data.objects.get(SPEC.DS_WHALE["rig_name"])
        step_meshes = _rig_meshes(step_rig, col_duo)
        whale_meshes = _rig_meshes(whale_rig, col_duo)
        gold = bpy.data.objects.get("Prop_GoldCheck")
        cube = bpy.data.objects.get("Prop_Step5Cube")
        title = bpy.data.objects.get("Title_Group")

        for frame, label in SPEC.STORYBOARD_FRAMES:
            frame = int(frame)
            shot = self._shot_for_frame(frame)
            cam_name = shot["cam"] if shot is not None else "Cam_Shot7"
            cam = bpy.data.objects.get(cam_name)
            dg = self.set_frame(frame)
            if cam is None or cam.type != "CAMERA":
                rec.add("C8_cam_missing_f%04d" % frame, 8, "FAIL", frame,
                        "Shot camera %s missing/invalid at storyboard f%d (%s)" % (
                            cam_name, frame, label))
                continue
            cam_eval = self.eobj(cam, dg)

            # --- 主角 1：StepBlob ---
            policy = NDC_STEP_POLICY.get(frame, "FAIL")
            cid = "C8_ndc_step_f%04d" % frame
            optional = (policy == "WARN")
            if not step_meshes or step_rig is None:
                rec.add(cid, 8, "WARN" if optional else "FAIL", frame,
                        "StepBlob meshes missing @f%d (%s)" % (frame, label))
            else:
                vcount, vnames = self.visible_geom_count(step_rig, dg)
                if vcount == 0:
                    rec.add(cid, 8, "WARN" if optional else "FAIL", frame,
                            "StepBlob not visible @f%d (%s)" % (frame, label))
                else:
                    pts = _collect_points(step_meshes, dg)
                    self._ndc_box_check(
                        cid, frame, "StepBlob (%s)" % label,
                        pts, cam_eval, NDC_MIN, NDC_MAX, optional_warn=optional,
                    )

            # --- 主角 2：DSWhale ---
            policy = NDC_WHALE_POLICY.get(frame, "FAIL")
            cid = "C8_ndc_whale_f%04d" % frame
            if policy == "SKIP":
                rec.add(cid, 8, "INFO", frame,
                        "DSWhale skipped @f%d (%s): hidden inside closed gift box by design "
                        "(C6 whale hide discipline enforces f1..f225)" % (frame, label))
            elif whale_rig is None or not whale_meshes:
                rec.add(cid, 8, "WARN" if policy == "WARN" else "FAIL", frame,
                        "DSWhale_Rig / meshes missing @f%d (%s)" % (frame, label))
            else:
                vcount, vnames = self.visible_geom_count(whale_rig, dg)
                optional = (policy == "WARN")
                if vcount == 0:
                    rec.add(cid, 8, "WARN" if optional else "FAIL", frame,
                            "DSWhale not visible @f%d (%s) (hide_render or max_scale<=%.2f)" % (
                                frame, label, ACT1_HIDDEN_SCALE_MAX),
                            {"visible_geom_count": vcount})
                else:
                    pts = _collect_points(whale_meshes, dg)
                    self._ndc_box_check(
                        cid, frame, "DSWhale (%s)" % label,
                        pts, cam_eval, NDC_MIN, NDC_MAX, optional_warn=optional,
                    )

            # --- 主角 3/核心道具：Prop_GoldCheck ---
            policy = NDC_GOLD_POLICY.get(frame, "FAIL")
            cid = "C8_ndc_gold_f%04d" % frame
            optional = (policy == "WARN")
            if gold is None:
                rec.add(cid, 8, "WARN" if optional else "FAIL", frame,
                        "Missing Prop_GoldCheck @f%d (%s)" % (frame, label))
            else:
                vcount, vnames = self.visible_geom_count(gold, dg)
                if vcount == 0:
                    rec.add(cid, 8, "WARN" if optional else "FAIL", frame,
                            "Prop_GoldCheck not visible @f%d (%s)" % (frame, label))
                else:
                    pts = _hierarchy_points(gold, dg)
                    self._ndc_box_check(
                        cid, frame, "Prop_GoldCheck (%s)" % label,
                        pts, cam_eval, NDC_MIN, NDC_MAX, optional_warn=optional,
                    )

            # --- 故事板 S6/S7 晶体提示（非主角，仅 WARN） ---
            if frame in NDC_CUBE_WARN_FRAMES and cube is not None:
                cid_cube = "C8_ndc_step5cube_f%04d" % frame
                vcount, vnames = self.visible_geom_count(cube, dg)
                if vcount == 0:
                    rec.add(cid_cube, 8, "WARN", frame,
                            "Prop_Step5Cube not visible @f%d (%s) (storyboard expects crystal clear)" % (
                                frame, label))
                else:
                    pts = _hierarchy_points(cube, dg)
                    self._ndc_box_check(
                        cid_cube, frame, "Prop_Step5Cube [optional WARN] (%s)" % label,
                        pts, cam_eval, NDC_MIN, NDC_MAX, optional_warn=True,
                    )

        # --- f700 / f720 Title_Group 全部顶点 NDC [0.01, 0.99] ---
        for title_frame in NDC_TITLE_FRAMES:
            shot = self._shot_for_frame(title_frame)
            cam_name = shot["cam"] if shot is not None else "Cam_Shot7"
            cam = bpy.data.objects.get(cam_name)
            dg = self.set_frame(title_frame)
            if cam is None or cam.type != "CAMERA":
                self.rec.add("C8_ndc_title_f%04d" % title_frame, 8, "FAIL", title_frame,
                             "Shot camera %s missing/invalid for Title_Group @f%d" % (
                                 cam_name, title_frame))
                continue
            cam_eval = self.eobj(cam, dg)
            self._ndc_all_vertices_check(
                "C8_ndc_title_f%04d" % title_frame, title_frame,
                "Title_Group ALL VERTS",
                title, cam_eval, dg, NDC_MIN, NDC_MAX, optional_warn=False,
            )

    # =======================================================================
    # V23 硬核几何质检与自然度红线：抱标露委屈脸 / 手臂零脱臼 / 防暴力压扁
    # =======================================================================
    def audit_v23_sad_face_clear_and_hug(self):
        rec = self.rec
        if self.mode != "blend":
            rec.add(
                "V23_SAD_FACE_CLEAR_AND_HUG", 9, "INFO", "all",
                "Asset-only mode: V23 sad-face-clear gold hug across f%s requires baked acting layers; skipped" % (
                    ", f".join(str(f) for f in V23_SAD_FACE_FRAMES)),
            )
            return

        body = bpy.data.objects.get("Step_Body")
        gold = bpy.data.objects.get("Prop_GoldCheck")
        hand_l = bpy.data.objects.get("Step_Hand_L")
        hand_r = bpy.data.objects.get("Step_Hand_R")
        rows = []
        violations = []
        sad_face_line_z = BENCH_Z + V23_SAD_FACE_CENTER_Z_MAX_OFFSET

        for frame in V23_SAD_FACE_FRAMES:
            cid = "V23_SAD_FACE_CLEAR_AND_HUG_f%04d" % frame
            dg = self.set_frame(frame)
            row = {
                "frame": frame,
                "gold_centroid": None,
                "gold_aabb_center": None,
                "palms_midpoint": None,
                "gold_to_palm_dist": None,
                "head_top_z": None,
                "gold_centroid_z": None,
                "gold_center_z": None,
                "sad_face_line_z": sad_face_line_z,
                "status": "FAIL",
            }
            missing = []
            for label, obj in (("Step_Body", body), ("Step_Hand_L", hand_l), ("Step_Hand_R", hand_r)):
                if obj is None or obj.type != "MESH":
                    missing.append("%s(%s)" % (label, obj.type if obj is not None else "None"))
            if gold is None:
                missing.append("Prop_GoldCheck(None)")
            if missing:
                detail = "Missing/invalid hug geometry @f%d: %s" % (frame, ", ".join(missing))
                rec.add(cid, 9, "FAIL", frame, detail, row)
                row["error"] = detail
                rows.append(row)
                violations.append("f%d: %s" % (frame, detail))
                continue

            bpts = _world_vertices(body, dg)
            hlpts = _world_vertices(hand_l, dg)
            hrpts = _world_vertices(hand_r, dg)
            gpts = _hierarchy_points(gold, dg)
            bad = []
            if bpts is None or bpts.shape[0] == 0:
                bad.append("Step_Body(empty)")
            elif not np.isfinite(bpts).all():
                bad.append("Step_Body(NaN/Inf)")
            if hlpts is None or hlpts.shape[0] == 0:
                bad.append("Step_Hand_L(empty)")
            elif not np.isfinite(hlpts).all():
                bad.append("Step_Hand_L(NaN/Inf)")
            if hrpts is None or hrpts.shape[0] == 0:
                bad.append("Step_Hand_R(empty)")
            elif not np.isfinite(hrpts).all():
                bad.append("Step_Hand_R(NaN/Inf)")
            if gpts is None or gpts.shape[0] == 0:
                bad.append("Prop_GoldCheck(empty)")
            elif not np.isfinite(gpts).all():
                bad.append("Prop_GoldCheck(NaN/Inf)")
            if bad:
                detail = "Invalid evaluated vertices @f%d: %s" % (frame, ", ".join(bad))
                rec.add(cid, 9, "FAIL", frame, detail, row)
                row["error"] = detail
                rows.append(row)
                violations.append("f%d: %s" % (frame, detail))
                continue

            hand_l_center = hlpts.mean(axis=0)
            hand_r_center = hrpts.mean(axis=0)
            palms_mid = (hand_l_center + hand_r_center) * 0.5
            gold_centroid = gpts.mean(axis=0)
            gold_aabb_min, gold_aabb_max, gold_aabb_center = _aabb(gpts)
            dist = float(np.linalg.norm(gold_centroid - palms_mid))
            head_top_z = float(bpts[:, 2].max())
            gold_centroid_z = float(gold_centroid[2])
            gold_center_z = float(gold_aabb_center[2])
            gold_vis_count, _gold_vis_names = self.visible_geom_count(gold, dg)

            ok_dist = math.isfinite(dist) and dist <= V23_SAD_FACE_PALM_DIST_MAX + 1e-9
            ok_sad_face_clear = (
                math.isfinite(gold_center_z) and math.isfinite(gold_centroid_z)
                and gold_center_z <= sad_face_line_z + 1e-9
                and gold_centroid_z <= sad_face_line_z + 1e-9
            )
            ok = ok_dist and ok_sad_face_clear
            issues = []
            if not ok_dist:
                issues.append("GOLD FLOATED AWAY FROM HANDS: dist=%.5f m > %.3f" % (
                    dist, V23_SAD_FACE_PALM_DIST_MAX))
            if not ok_sad_face_clear:
                issues.append(
                    "GOLD BLOCKS SAD FACE/TEARS: gold_center_z=%.5f / centroid_z=%.5f > BENCH_Z+%.3f=%.5f" % (
                        gold_center_z, gold_centroid_z,
                        V23_SAD_FACE_CENTER_Z_MAX_OFFSET, sad_face_line_z))
            status = "PASS" if ok else "FAIL"
            row.update({
                "gold_centroid": tuple(float(x) for x in gold_centroid),
                "gold_aabb_center": tuple(float(x) for x in gold_aabb_center),
                "palms_midpoint": tuple(float(x) for x in palms_mid),
                "hand_l_center": tuple(float(x) for x in hand_l_center),
                "hand_r_center": tuple(float(x) for x in hand_r_center),
                "gold_to_palm_dist": dist,
                "allowed_dist_max": V23_SAD_FACE_PALM_DIST_MAX,
                "head_top_z": head_top_z,
                "gold_centroid_z": gold_centroid_z,
                "gold_center_z": gold_center_z,
                "gold_aabb_min": tuple(float(x) for x in gold_aabb_min),
                "gold_aabb_max": tuple(float(x) for x in gold_aabb_max),
                "sad_face_line_z": sad_face_line_z,
                "gold_center_z_minus_limit": gold_center_z - sad_face_line_z,
                "gold_centroid_z_minus_limit": gold_centroid_z - sad_face_line_z,
                "gold_visible_geom_count": gold_vis_count,
                "body_vertex_count": int(bpts.shape[0]),
                "gold_vertex_count": int(gpts.shape[0]),
                "status": status,
            })
            if not ok:
                violations.append("f%d: dist=%.5f m, gold_center_z=%.5f / centroid_z=%.5f vs limit=%.5f (%s)" % (
                    frame, dist, gold_center_z, gold_centroid_z, sad_face_line_z, "; ".join(issues)))
            rec.add(
                cid, 9, status, frame,
                "Sad-face-clear gold hug @f%d: gold_centroid=%s, palms_midpoint=%s, dist=%.5f m "
                "(required <= %.3f); gold_center_z=%.5f (AABB) / %.5f (centroid) <= BENCH_Z+%.3f=%.5f "
                "(Step_Body head_top_z=%.5f)%s" % (
                    frame, _fmt3(gold_centroid), _fmt3(palms_mid), dist, V23_SAD_FACE_PALM_DIST_MAX,
                    gold_center_z, gold_centroid_z,
                    V23_SAD_FACE_CENTER_Z_MAX_OFFSET, sad_face_line_z, head_top_z,
                    "" if ok else " -> " + "; ".join(issues),
                ),
                row,
            )
            rows.append(row)

        failed_frames = [r["frame"] for r in rows if r["status"] != "PASS"]
        ok_all = not failed_frames
        dist_summary = ", ".join(
            "f%d=%.5f" % (r["frame"], r["gold_to_palm_dist"])
            if r.get("gold_to_palm_dist") is not None else "f%d=N/A" % r["frame"]
            for r in rows
        )
        center_z_summary = ", ".join(
            "f%d=%.5f" % (r["frame"], r["gold_center_z"])
            if r.get("gold_center_z") is not None else "f%d=N/A" % r["frame"]
            for r in rows
        )
        first_fail = failed_frames[0] if failed_frames else V23_SAD_FACE_FRAMES[0]
        rec.add(
            "V23_SAD_FACE_CLEAR_AND_HUG", 9, "PASS" if ok_all else "FAIL", first_fail,
            "V23 sad-face-clear gold hug @ %d sampled frames: gold-to-palms dist %s "
            "(required <= %.3f m) & gold_center_z %s (required <= BENCH_Z+%.3f=%.5f m)%s" % (
                len(rows), dist_summary, V23_SAD_FACE_PALM_DIST_MAX,
                center_z_summary, V23_SAD_FACE_CENTER_Z_MAX_OFFSET, sad_face_line_z,
                "" if ok_all else " -> %d/%d FRAME(S) VIOLATE: %s" % (
                    len(failed_frames), len(rows), " | ".join(violations[:12])),
            ),
            {
                "sampled_frames": list(V23_SAD_FACE_FRAMES),
                "required_palm_dist_max": V23_SAD_FACE_PALM_DIST_MAX,
                "required_center_z_max": sad_face_line_z,
                "bench_z": BENCH_Z,
                "center_z_offset_max": V23_SAD_FACE_CENTER_Z_MAX_OFFSET,
                "per_frame": rows,
                "failed_frames": failed_frames,
                "violations": violations,
            },
        )

    def audit_v21_arm_hand_attach(self):
        rec = self.rec
        # 静态红线（资产级 + .blend 均检查）：Arm_L/R & Hand_L/R 只继承平均等比缩放，
        # 避免 Body 呼吸弹性把圆滚滚的小手压成扁面条/青蛙蹼。
        step_rig = bpy.data.objects.get(SPEC.STEP_BLOB["rig_name"])
        inherit_rows = []
        inherit_violations = []
        for bone_name in V21_INHERIT_SCALE_BONES:
            bone = None
            if step_rig is not None and step_rig.type == "ARMATURE":
                bone = step_rig.data.bones.get(bone_name)
            value = getattr(bone, "inherit_scale", None) if bone is not None else None
            ok_bone = value == V21_INHERIT_SCALE_REQUIRED
            inherit_rows.append({
                "bone": bone_name,
                "inherit_scale": value,
                "status": "PASS" if ok_bone else "FAIL",
            })
            if not ok_bone:
                inherit_violations.append("%s.inherit_scale=%r (required %r)" % (
                    bone_name, value, V21_INHERIT_SCALE_REQUIRED))
        inherit_ok = not inherit_violations
        rec.add(
            "V21_ARM_HAND_ATTACH_INHERIT_SCALE", 9, "PASS" if inherit_ok else "FAIL", "all",
            "StepBlob_Rig arm/hand inherit_scale: %s (required all %s)%s" % (
                ", ".join("%s=%s" % (r["bone"], r["inherit_scale"]) for r in inherit_rows),
                V21_INHERIT_SCALE_REQUIRED,
                "" if inherit_ok else " -> " + "; ".join(inherit_violations),
            ),
            {
                "required": V21_INHERIT_SCALE_REQUIRED,
                "bones": inherit_rows,
                "violations": inherit_violations,
            },
        )

        if self.mode != "blend":
            rec.add(
                "V21_ARM_HAND_ATTACH", 9, "INFO", "all",
                "Asset-only mode: V21 arm/hand attachment across f%s requires baked acting layers; skipped "
                "(static inherit_scale already verified above)" % (
                    ", ".join(str(f) for f in V21_ARM_HAND_FRAMES)),
            )
            return

        body = bpy.data.objects.get("Step_Body")
        rows = []
        violations = []

        for frame in V21_ARM_HAND_FRAMES:
            dg = self.set_frame(frame)
            bpts = None
            if body is not None and body.type == "MESH":
                bpts = _world_vertices(body, dg)
            for side in ("L", "R"):
                cid = "V21_ARM_HAND_ATTACH_f%04d_%s" % (frame, side)
                hand_name = "Step_Hand_%s" % side
                arm_name = "Step_Arm_%s" % side
                hand = bpy.data.objects.get(hand_name)
                arm = bpy.data.objects.get(arm_name)
                row = {
                    "frame": frame,
                    "side": side,
                    "hand_arm_gap": None,
                    "arm_body_gap": None,
                    "status": "FAIL",
                }
                missing = []
                if hand is None or hand.type != "MESH":
                    missing.append("%s(%s)" % (hand_name, hand.type if hand is not None else "None"))
                if arm is None or arm.type != "MESH":
                    missing.append("%s(%s)" % (arm_name, arm.type if arm is not None else "None"))
                if body is None or body.type != "MESH":
                    missing.append("Step_Body(%s)" % (body.type if body is not None else "None"))
                if missing:
                    detail = "Missing/invalid attachment geometry @f%d side=%s: %s" % (
                        frame, side, ", ".join(missing))
                    rec.add(cid, 9, "FAIL", frame, detail, row)
                    row["error"] = detail
                    rows.append(row)
                    violations.append("f%d/%s: %s" % (frame, side, detail))
                    continue

                hpts = _world_vertices(hand, dg)
                apts = _world_vertices(arm, dg)
                bad_pts = []
                if hpts is None or hpts.shape[0] == 0:
                    bad_pts.append(hand_name)
                elif not np.isfinite(hpts).all():
                    bad_pts.append(hand_name + "(NaN/Inf)")
                if apts is None or apts.shape[0] == 0:
                    bad_pts.append(arm_name)
                elif not np.isfinite(apts).all():
                    bad_pts.append(arm_name + "(NaN/Inf)")
                if bpts is None or bpts.shape[0] == 0:
                    bad_pts.append("Step_Body")
                elif not np.isfinite(bpts).all():
                    bad_pts.append("Step_Body(NaN/Inf)")
                if bad_pts:
                    detail = "Invalid evaluated vertices @f%d side=%s: %s" % (
                        frame, side, ", ".join(bad_pts))
                    rec.add(cid, 9, "FAIL", frame, detail, row)
                    row["error"] = detail
                    rows.append(row)
                    violations.append("f%d/%s: %s" % (frame, side, detail))
                    continue

                hand_arm_gap = _min_vertex_distance(hpts, apts)
                arm_body_gap = _min_vertex_distance(apts, bpts)
                if hand_arm_gap is None or arm_body_gap is None:
                    detail = "Failed to compute min vertex distances @f%d side=%s (hand_arm=%s, arm_body=%s)" % (
                        frame, side, hand_arm_gap, arm_body_gap)
                    rec.add(cid, 9, "FAIL", frame, detail, row)
                    row["error"] = detail
                    rows.append(row)
                    violations.append("f%d/%s: %s" % (frame, side, detail))
                    continue

                ok_hand = hand_arm_gap <= V21_ATTACH_GAP_MAX + 1e-9
                ok_arm = arm_body_gap <= V21_ATTACH_GAP_MAX + 1e-9
                ok = ok_hand and ok_arm
                issues = []
                if not ok_hand:
                    issues.append("HAND DETACHED FROM ARM: hand_arm_gap=%.5f m > %.3f" % (
                        hand_arm_gap, V21_ATTACH_GAP_MAX))
                if not ok_arm:
                    issues.append("ARM DETACHED FROM BODY: arm_body_gap=%.5f m > %.3f" % (
                        arm_body_gap, V21_ATTACH_GAP_MAX))
                status = "PASS" if ok else "FAIL"
                row.update({
                    "hand_arm_gap": hand_arm_gap,
                    "arm_body_gap": arm_body_gap,
                    "status": status,
                    "hand_vertex_count": int(hpts.shape[0]),
                    "arm_vertex_count": int(apts.shape[0]),
                    "body_vertex_count": int(bpts.shape[0]),
                })
                if not ok:
                    violations.append("f%d/%s: hand_arm=%.5f m, arm_body=%.5f m (%s)" % (
                        frame, side, hand_arm_gap, arm_body_gap, "; ".join(issues)))
                rec.add(
                    cid, 9, status, frame,
                    "Arm/hand attachment @f%d side=%s: %s-to-%s hand_arm_gap=%.5f m (<= %.3f), "
                    "%s-to-Step_Body arm_body_gap=%.5f m (<= %.3f)%s" % (
                        frame, side, hand_name, arm_name, hand_arm_gap, V21_ATTACH_GAP_MAX,
                        arm_name, arm_body_gap, V21_ATTACH_GAP_MAX,
                        "" if ok else " -> " + "; ".join(issues),
                    ),
                    row,
                )
                rows.append(row)

        failed = [r for r in rows if r["status"] != "PASS"]
        ok_all = (not failed) and inherit_ok
        gap_summary = ", ".join(
            "f%d/%s(ha=%s,ab=%s)" % (
                r["frame"], r["side"],
                ("%.5f" % r["hand_arm_gap"]) if r.get("hand_arm_gap") is not None else "N/A",
                ("%.5f" % r["arm_body_gap"]) if r.get("arm_body_gap") is not None else "N/A",
            )
            for r in rows
        )
        first_fail = failed[0]["frame"] if failed else V21_ARM_HAND_FRAMES[0]
        issue_parts = []
        if inherit_violations:
            issue_parts.append("inherit_scale: " + "; ".join(inherit_violations))
        if failed:
            issue_parts.append("%d/%d CHECK(S) VIOLATE: %s" % (
                len(failed), len(rows), " | ".join(violations[:12])))
        rec.add(
            "V21_ARM_HAND_ATTACH", 9, "PASS" if ok_all else "FAIL", first_fail,
            "V21 arm/hand attachment @ %d frames x L/R: %s (required both gaps <= %.3f m); "
            "Arm_L/R & Hand_L/R inherit_scale=%s%s" % (
                len(V21_ARM_HAND_FRAMES), gap_summary, V21_ATTACH_GAP_MAX,
                V21_INHERIT_SCALE_REQUIRED if inherit_ok else "VIOLATED",
                "" if ok_all else " -> " + " | ".join(issue_parts),
            ),
            {
                "sampled_frames": list(V21_ARM_HAND_FRAMES),
                "max_allowed_gap": V21_ATTACH_GAP_MAX,
                "inherit_scale_required": V21_INHERIT_SCALE_REQUIRED,
                "inherit_scale_ok": inherit_ok,
                "inherit_scale_bones": inherit_rows,
                "per_frame_side": rows,
                "failed_count": len(failed),
                "violations": violations,
            },
        )

    def audit_v22_natural_scale_guard(self):
        """V22 自然度红线：全 720 帧采样 Body.scale.y 严格位于 [0.83, 1.16]。"""
        rec = self.rec
        asset_static_only = self.mode != "blend"
        sample_frames = [int(SPEC.FRAME_START)] if asset_static_only else list(V22_NATURAL_SCALE_FRAMES)
        per_rig = {}
        all_violations = []
        bad_frames = []

        for key, rig_name in V22_NATURAL_SCALE_RIGS:
            rig = bpy.data.objects.get(rig_name)
            entry = {
                "rig": rig_name,
                "bone": V22_NATURAL_SCALE_BONE,
                "samples": 0,
                "min_scale_y": None,
                "min_frame": None,
                "max_scale_y": None,
                "max_frame": None,
                "bad_frames": [],
                "violations": [],
                "status": "FAIL",
            }
            if rig is None or rig.type != "ARMATURE":
                detail = "Missing/invalid rig %s for natural scale guard" % rig_name
                entry["error"] = detail
                entry["violations"].append(detail)
                all_violations.append(detail)
                bad_frames.append(sample_frames[0] if sample_frames else 1)
                per_rig[key] = entry
                continue
            if rig.data.bones.get(V22_NATURAL_SCALE_BONE) is None:
                detail = "%s missing pose bone %r" % (rig_name, V22_NATURAL_SCALE_BONE)
                entry["error"] = detail
                entry["violations"].append(detail)
                all_violations.append(detail)
                bad_frames.append(sample_frames[0] if sample_frames else 1)
                per_rig[key] = entry
                continue

            min_sy = float("inf")
            min_f = None
            max_sy = float("-inf")
            max_f = None
            samples = 0
            rig_viol = []
            rig_bad_frames = []
            for frame in sample_frames:
                dg = self.set_frame(frame)
                erig = self.eobj(rig, dg)
                pb = erig.pose.bones.get(V22_NATURAL_SCALE_BONE) if erig is not None else None
                sy = float(pb.scale.y) if pb is not None else float("nan")
                if not math.isfinite(sy):
                    msg = "%s f%d: Body.scale.y non-finite (%r)" % (rig_name, frame, sy)
                    rig_viol.append(msg)
                    all_violations.append(msg)
                    rig_bad_frames.append(frame)
                    bad_frames.append(frame)
                    continue
                samples += 1
                if sy < min_sy:
                    min_sy, min_f = sy, frame
                if sy > max_sy:
                    max_sy, max_f = sy, frame
                if sy < V22_NATURAL_SCALE_MIN - 1e-9 or sy > V22_NATURAL_SCALE_MAX + 1e-9:
                    msg = "%s f%d: Body.scale.y=%.5f outside [%.2f, %.2f]" % (
                        rig_name, frame, sy, V22_NATURAL_SCALE_MIN, V22_NATURAL_SCALE_MAX)
                    rig_viol.append(msg)
                    all_violations.append(msg)
                    rig_bad_frames.append(frame)
                    bad_frames.append(frame)
            entry.update({
                "samples": samples,
                "min_scale_y": min_sy if math.isfinite(min_sy) else None,
                "min_frame": min_f,
                "max_scale_y": max_sy if math.isfinite(max_sy) else None,
                "max_frame": max_f,
                "bad_frames": sorted(set(rig_bad_frames)),
                "violations": rig_viol,
                "status": "PASS" if (samples == len(sample_frames) and not rig_viol) else "FAIL",
            })
            per_rig[key] = entry

        ok_all = (
            not all_violations
            and all(entry.get("status") == "PASS" for entry in per_rig.values())
        )
        first_bad = min(bad_frames) if bad_frames else 1
        parts = []
        for key, _rig_name in V22_NATURAL_SCALE_RIGS:
            e = per_rig.get(key, {})
            parts.append("%s: samples=%s min=%s@f%s max=%s@f%s" % (
                e.get("rig", key),
                e.get("samples", 0),
                ("%.5f" % e["min_scale_y"]) if e.get("min_scale_y") is not None else "N/A",
                e.get("min_frame"),
                ("%.5f" % e["max_scale_y"]) if e.get("max_scale_y") is not None else "N/A",
                e.get("max_frame"),
            ))
        rec.add(
            "V22_NATURAL_SCALE_GUARD", 9, "PASS" if ok_all else "FAIL", first_bad,
            "V22 natural scale guard (%s, %d sampled frame(s)): StepBlob_Rig & DSWhale_Rig Body.scale.y "
            "required strictly in [%.2f, %.2f]; %s%s" % (
                "asset-only static frame 1" if asset_static_only else "every 6 frames + all KEY_BEATS + boundaries/V22 frames",
                len(sample_frames), V22_NATURAL_SCALE_MIN, V22_NATURAL_SCALE_MAX,
                "; ".join(parts),
                "" if ok_all else " -> %d VIOLATION(S): %s" % (
                    len(all_violations), " | ".join(all_violations[:12])),
            ),
            {
                "mode": "asset_static_only" if asset_static_only else "full_scene_sampling",
                "sampled_frame_count": len(sample_frames),
                "sampled_frames": sample_frames if asset_static_only else [sample_frames[0], sample_frames[-1]],
                "frame_sampling": (
                    "frame 1 static" if asset_static_only
                    else "every 6 frames in 1..720 + all KEY_BEATS + storyboard/boundary/V22 frames"
                ),
                "allowed_scale_y": [V22_NATURAL_SCALE_MIN, V22_NATURAL_SCALE_MAX],
                "per_rig": per_rig,
                "violations": all_violations,
                "failed_frames": sorted(set(bad_frames)),
            },
        )

    def audit_v24_whale_tail_silhouette(self):
        """V24 纯 CPU 几何检查：一体化流畅尾柄轮廓（非背上长怪尾巴）+ 无缝材质/零断开 + 对称新月尾鳍。"""
        rec = self.rec
        cid = "V24_WHALE_TAIL_SILHOUETTE"
        body = bpy.data.objects.get("DS_Body")
        stem = bpy.data.objects.get("DS_TailStem")
        fluke = bpy.data.objects.get("DS_TailFluke")
        missing = []
        if body is None or body.type != "MESH":
            missing.append("DS_Body")
        if stem is None or stem.type != "MESH":
            missing.append("DS_TailStem")
        if fluke is None or fluke.type != "MESH":
            missing.append("DS_TailFluke")
        if missing:
            rec.add(
                cid, 9, "FAIL", "all",
                "Missing required whale tail silhouette geometry: %s" % ", ".join(missing),
                {"missing": missing},
            )
            return

        body_data = _rest_local_mesh_data([body])
        stem_data = _rest_local_mesh_data([stem])
        fluke_data = _rest_local_mesh_data([fluke])
        errors = body_data["errors"] + stem_data["errors"] + fluke_data["errors"]
        body_pts = body_data["points"]
        stem_pts = stem_data["points"]
        fluke_pts = fluke_data["points"]
        if errors or any(p.shape[0] == 0 for p in (body_pts, stem_pts, fluke_pts)):
            rec.add(
                cid, 9, "FAIL", "all",
                "Invalid rest geometry for V24 whale tail silhouette: errors=%s; points(body=%d, stem=%d, fluke=%d)" % (
                    errors, body_pts.shape[0], stem_pts.shape[0], fluke_pts.shape[0]),
                {
                    "errors": errors,
                    "body_points": int(body_pts.shape[0]),
                    "stem_points": int(stem_pts.shape[0]),
                    "fluke_points": int(fluke_pts.shape[0]),
                },
            )
            return

        issues = []
        # 1) DS_TailStem 起始根部中轴高度 <= DS_Body 高度的 62%
        body_min_z = float(body_pts[:, 2].min())
        body_max_z = float(body_pts[:, 2].max())
        body_height = body_max_z - body_min_z
        body_y_center = 0.5 * float(body_pts[:, 1].min() + body_pts[:, 1].max())
        y_min = float(stem_pts[:, 1].min())
        y_max = float(stem_pts[:, 1].max())
        y_span = y_max - y_min
        slice_w = max(y_span * 0.02, 1.0e-4)
        low_sel = stem_pts[stem_pts[:, 1] <= y_min + slice_w]
        high_sel = stem_pts[stem_pts[:, 1] >= y_max - slice_w]
        root_sel = low_sel
        root_end = "min_y"
        if low_sel.shape[0] == 0 or high_sel.shape[0] == 0:
            root_sel = stem_pts
            root_end = "all"
        else:
            low_y = float(low_sel[:, 1].mean())
            high_y = float(high_sel[:, 1].mean())
            if abs(high_y - body_y_center) < abs(low_y - body_y_center):
                root_sel = high_sel
                root_end = "max_y"
        root_center_z = float(root_sel[:, 2].mean())
        root_center = tuple(float(v) for v in root_sel.mean(axis=0))
        body_height_valid = math.isfinite(body_height) and body_height > 1.0e-9
        root_ratio = (
            (root_center_z - body_min_z) / body_height if body_height_valid else float("nan"))
        ok_root_ratio = (
            body_height_valid and math.isfinite(root_ratio)
            and root_ratio <= WHALE_TAIL_ROOT_HEIGHT_RATIO_MAX + 1.0e-9
        )
        if not ok_root_ratio:
            issues.append(
                "DS_TailStem root centerline height=%.5f m is %.1f%% of DS_Body height %.5f m (> %.0f%%)" % (
                    root_center_z - body_min_z, root_ratio * 100.0, body_height,
                    WHALE_TAIL_ROOT_HEIGHT_RATIO_MAX * 100.0))

        # 2) 共享无缝主体材质 OR 无穿模表面接触净距 <= 0.003m
        body_mats = [m for m in body.data.materials if m is not None]
        stem_mats = [m for m in stem.data.materials if m is not None]
        body_mat_names = sorted(set(m.name for m in body_mats))
        stem_mat_names = sorted(set(m.name for m in stem_mats))
        shared_mat_names = sorted(set(body_mat_names) & set(stem_mat_names))
        shared_mat_ptrs = (
            set(m.as_pointer() for m in body_mats) & set(m.as_pointer() for m in stem_mats))
        shared_material = bool(shared_mat_names) or bool(shared_mat_ptrs)
        body_stem_overlap = _bvh_overlap_count(
            body_data["verts"], body_data["faces"], stem_data["verts"], stem_data["faces"])
        body_stem_gap = _bvh_surface_distance(
            body_data["verts"], body_data["faces"], stem_data["verts"], stem_data["faces"])
        clean_contact = (
            body_stem_overlap is not None and body_stem_overlap == 0
            and body_stem_gap is not None and math.isfinite(body_stem_gap)
            and body_stem_gap <= WHALE_TAIL_CONTACT_GAP_MAX + 1.0e-9
        )
        ok_seam = shared_material or clean_contact
        if not ok_seam:
            issues.append(
                "DS_TailStem/DS_Body not seamless: shared_material=False (body=%s, stem=%s), "
                "surface_gap=%s m, overlapping_triangles=%s (need shared material or zero-overlap contact <= %.3f m)" % (
                    body_mat_names, stem_mat_names,
                    ("%.5f" % body_stem_gap) if body_stem_gap is not None else "n/a",
                    body_stem_overlap if body_stem_overlap is not None else "n/a",
                    WHALE_TAIL_CONTACT_GAP_MAX))

        # 3) DS_TailFluke 存在、左右对称展宽 X 跨度 >= 0.10m 且零 NaN
        fluke_raw = _mesh_vertices_array(fluke.data)
        fluke_raw_nan = int(fluke_raw.size - np.isfinite(fluke_raw).sum())
        fluke_points_finite = bool(np.isfinite(fluke_pts).all()) and int(fluke_raw_nan) == 0
        fluke_xmin = float(fluke_pts[:, 0].min())
        fluke_xmax = float(fluke_pts[:, 0].max())
        fluke_xspan = fluke_xmax - fluke_xmin
        fluke_symmetry_delta = abs(fluke_xmax + fluke_xmin)
        ok_fluke_finite = fluke_points_finite
        ok_fluke_span = math.isfinite(fluke_xspan) and fluke_xspan >= WHALE_TAIL_FLUKE_XSPAN_MIN - 1.0e-9
        ok_fluke_sym = (
            math.isfinite(fluke_symmetry_delta)
            and fluke_symmetry_delta <= WHALE_TAIL_FLUKE_SYMMETRY_TOL + 1.0e-9
        )
        ok_fluke = ok_fluke_finite and ok_fluke_span and ok_fluke_sym
        if not ok_fluke_finite:
            issues.append("DS_TailFluke contains NaN/Inf (%d non-finite raw components)" % fluke_raw_nan)
        if not ok_fluke_span:
            issues.append("DS_TailFluke X span=%.5f m < %.3f m" % (
                fluke_xspan, WHALE_TAIL_FLUKE_XSPAN_MIN))
        if not ok_fluke_sym:
            issues.append("DS_TailFluke left/right extents asymmetric: x=[%.5f, %.5f], delta=%.5f m > %.3f m" % (
                fluke_xmin, fluke_xmax, fluke_symmetry_delta, WHALE_TAIL_FLUKE_SYMMETRY_TOL))

        ok_all = ok_root_ratio and ok_seam and ok_fluke
        if ok_seam:
            seam_mode = "shared_material" if shared_material else "clean_surface_contact"
            if shared_material and clean_contact:
                seam_mode = "shared_material+clean_surface_contact"
        else:
            seam_mode = "broken"
        rec.add(
            cid, 9, "PASS" if ok_all else "FAIL", "all",
            "V24 whale tail silhouette (pure CPU rest geometry): DS_TailStem root centerline=%.5f m "
            "(%.1f%% of DS_Body height %.5f m; required <= %.0f%%); seam mode=%s "
            "(shared_material=%s %s, surface_gap=%s m <= %.3f, overlapping_triangles=%s); "
            "DS_TailFluke exists, X span=%.5f m (>= %.3f), symmetry_delta=%.5f m (<= %.3f), NaN=%d%s" % (
                root_center_z - body_min_z, root_ratio * 100.0, body_height,
                WHALE_TAIL_ROOT_HEIGHT_RATIO_MAX * 100.0,
                seam_mode, shared_material, shared_mat_names,
                ("%.5f" % body_stem_gap) if body_stem_gap is not None else "n/a",
                WHALE_TAIL_CONTACT_GAP_MAX,
                body_stem_overlap if body_stem_overlap is not None else "n/a",
                fluke_xspan, WHALE_TAIL_FLUKE_XSPAN_MIN,
                fluke_symmetry_delta, WHALE_TAIL_FLUKE_SYMMETRY_TOL,
                fluke_raw_nan,
                "" if ok_all else " -> " + "; ".join(issues),
            ),
            {
                "body_height_m": body_height,
                "body_min_z": body_min_z,
                "body_max_z": body_max_z,
                "tail_stem_root_end": root_end,
                "tail_stem_root_centerline_z": root_center_z,
                "tail_stem_root_center": root_center,
                "tail_stem_root_relative_height": root_ratio,
                "tail_stem_root_ratio_max": WHALE_TAIL_ROOT_HEIGHT_RATIO_MAX,
                "tail_root_rest_y_range": [y_min, y_max],
                "body_materials": body_mat_names,
                "stem_materials": stem_mat_names,
                "shared_materials": shared_mat_names,
                "shared_material": bool(shared_material),
                "stem_body_surface_gap_m": body_stem_gap,
                "stem_body_overlapping_triangles": body_stem_overlap,
                "surface_contact_max_gap_m": WHALE_TAIL_CONTACT_GAP_MAX,
                "seam_mode": seam_mode,
                "fluke_exists": True,
                "fluke_vertex_count": int(fluke_pts.shape[0]),
                "fluke_x_min": fluke_xmin,
                "fluke_x_max": fluke_xmax,
                "fluke_x_span_m": fluke_xspan,
                "fluke_x_span_min_m": WHALE_TAIL_FLUKE_XSPAN_MIN,
                "fluke_symmetry_delta_m": fluke_symmetry_delta,
                "fluke_symmetry_tolerance_m": WHALE_TAIL_FLUKE_SYMMETRY_TOL,
                "fluke_nan_count": int(fluke_raw_nan),
                "status": "PASS" if ok_all else "FAIL",
            },
        )

    def audit_v24_hero_tree_craft(self):
        """V24 纯 CPU 检查：HeroTree 尺寸契约 + 总顶点数 >= 8000 + 灯珠/彩球丰富度与面数报告。"""
        rec = self.rec
        cid = "V24_HERO_TREE_CRAFT"
        root = bpy.data.objects.get("Prop_HeroTree")
        if root is None:
            rec.add(
                cid, 9, "FAIL", 1,
                "Missing required hero tree root object: Prop_HeroTree",
            )
            return
        dg = self.set_frame(1)
        meshes = [o for o in _iter_hierarchy(root) if o.type == "MESH"]
        per_mesh = []
        total_vertices = 0
        total_faces = 0
        for obj in meshes:
            me = obj.data
            v_count = int(len(me.vertices)) if me is not None else 0
            f_count = int(len(me.polygons)) if me is not None else 0
            total_vertices += v_count
            total_faces += f_count
            per_mesh.append({"name": obj.name, "vertices": v_count, "faces": f_count})
        ornament_count, light_count, decoration_breakdown = _analyze_tree_decoration_counts(meshes)

        pts = _hierarchy_points(root, dg)
        m_root = self.obj_world_matrix(root, dg)
        issues = []
        hard_fail = False
        height = float("nan")
        bottom_z = float("nan")
        bottom_delta = float("nan")
        max_radius = float("nan")
        root_xy = (float("nan"), float("nan"))
        if pts.shape[0] == 0 or not np.isfinite(pts).all():
            hard_fail = True
            issues.append("Prop_HeroTree evaluated vertices empty or contain NaN/Inf")
        elif m_root is None:
            hard_fail = True
            issues.append("Prop_HeroTree world matrix unavailable @f1")
        else:
            root_xy = (float(m_root.translation.x), float(m_root.translation.y))
            min_z = float(pts[:, 2].min())
            max_z = float(pts[:, 2].max())
            height = max_z - min_z
            bottom_z = min_z
            bottom_delta = bottom_z - BENCH_Z
            radial = np.hypot(pts[:, 0] - root_xy[0], pts[:, 1] - root_xy[1])
            max_radius = float(radial.max()) if radial.shape[0] > 0 else float("nan")
            ok_height = (
                math.isfinite(height)
                and HERO_TREE_HEIGHT_MIN - 1e-6 <= height <= HERO_TREE_HEIGHT_MAX + 1e-6
            )
            ok_bottom = (
                math.isfinite(bottom_delta)
                and abs(bottom_delta) <= HERO_TREE_BOTTOM_TOL + 1e-9
            )
            ok_radius = math.isfinite(max_radius) and max_radius <= HERO_TREE_MAX_RADIUS + 1e-9
            if not ok_height:
                hard_fail = True
                issues.append("height=%.5f m outside [%.3f, %.3f]" % (
                    height, HERO_TREE_HEIGHT_MIN, HERO_TREE_HEIGHT_MAX))
            if not ok_bottom:
                hard_fail = True
                issues.append("bottom_z=%.5f m deviates %+.5f m from BENCH_Z=%.3f (tol ±%.3f)" % (
                    bottom_z, bottom_delta, BENCH_Z, HERO_TREE_BOTTOM_TOL))
            if not ok_radius:
                hard_fail = True
                issues.append("max horizontal radius=%.5f m > %.3f m" % (
                    max_radius, HERO_TREE_MAX_RADIUS))
        if total_vertices < HERO_TREE_CRAFT_MIN_VERTS:
            hard_fail = True
            issues.append(
                "total mesh vertices=%d < %d (still a bare simplistic cone, not a crafted v2.4 hero tree)" % (
                    total_vertices, HERO_TREE_CRAFT_MIN_VERTS))
        richness_warn = (
            ornament_count < HERO_TREE_MIN_ORNAMENTS or light_count < HERO_TREE_MIN_LIGHTS)
        if richness_warn:
            issues.append(
                "decoration richness below v2.4 target: ornaments=%d (target >= %d), lights=%d (target >= %d)" % (
                    ornament_count, HERO_TREE_MIN_ORNAMENTS,
                    light_count, HERO_TREE_MIN_LIGHTS))
        if hard_fail:
            status = "FAIL"
        elif richness_warn:
            status = "WARN"
        else:
            status = "PASS"
        top_meshes = sorted(per_mesh, key=lambda d: -d["vertices"])[:6]
        rec.add(
            cid, 9, status, 1,
            "V24 hero tree craft @f1: total_vertices=%d (required >= %d), total_faces=%d, meshes=%d; "
            "height=%.5f m (required %.3f..%.3f), bottom_z=%.5f m (delta=%+.5f m, tol ±%.3f), "
            "max_radius=%.5f m (<= %.3f); ornaments=%d (target >= %d), lights=%d (target >= %d); "
            "top meshes (verts/faces)=%s%s" % (
                total_vertices, HERO_TREE_CRAFT_MIN_VERTS, total_faces, len(meshes),
                height, HERO_TREE_HEIGHT_MIN, HERO_TREE_HEIGHT_MAX,
                bottom_z, bottom_delta, HERO_TREE_BOTTOM_TOL,
                max_radius, HERO_TREE_MAX_RADIUS,
                ornament_count, HERO_TREE_MIN_ORNAMENTS,
                light_count, HERO_TREE_MIN_LIGHTS,
                ", ".join("%s(%d/%d)" % (d["name"], d["vertices"], d["faces"]) for d in top_meshes),
                "" if status == "PASS" else " -> " + "; ".join(issues),
            ),
            {
                "root_name": root.name,
                "root_world_xy": list(root_xy),
                "total_vertices": total_vertices,
                "required_min_vertices": HERO_TREE_CRAFT_MIN_VERTS,
                "total_faces": total_faces,
                "mesh_count": len(meshes),
                "height_m": height,
                "height_range_m": [HERO_TREE_HEIGHT_MIN, HERO_TREE_HEIGHT_MAX],
                "bottom_z_m": bottom_z,
                "bottom_delta_m": bottom_delta,
                "bottom_tolerance_m": HERO_TREE_BOTTOM_TOL,
                "max_radius_m": max_radius,
                "max_radius_limit_m": HERO_TREE_MAX_RADIUS,
                "ornament_count": ornament_count,
                "ornament_target_min": HERO_TREE_MIN_ORNAMENTS,
                "light_count": light_count,
                "light_target_min": HERO_TREE_MIN_LIGHTS,
                "decoration_breakdown": decoration_breakdown,
                "per_mesh": per_mesh,
                "issues": issues,
                "status": status,
            },
        )

    def audit_v23_geometry(self):
        self.audit_v23_sad_face_clear_and_hug()
        self.audit_v21_arm_hand_attach()
        self.audit_v22_natural_scale_guard()
        self.audit_v24_whale_tail_silhouette()
        self.audit_v24_hero_tree_craft()

    # =======================================================================
    # 运行入口
    # =======================================================================
    def run(self):
        rec = self.rec
        rec.add(
            "META_mode", 0, "INFO", "all",
            "Audit mode = %s | blend_requested = %s | blend_exists = %s | blend_loaded = %s" % (
                self.mode, self.blend_requested, self.blend_exists, self.blend_loaded,
            ),
            {
                "mode": self.mode,
                "blend_requested": self.blend_requested,
                "blend_exists": self.blend_exists,
                "blend_loaded": self.blend_loaded,
            },
        )
        # C1 始终执行（.blend 模式或资产级内存构建模式）
        self.audit_category_1()

        if self.mode == "blend":
            self.audit_category_2(GROUND_FRAMES, SAMPLE_FRAMES)
        else:
            self.audit_category_2([1], [1])

        self.audit_category_3()
        self.audit_category_4()
        self.audit_category_5()
        self.audit_category_6()
        self.audit_category_7()
        self.audit_category_8()
        self.audit_v23_geometry()


# ---------------------------------------------------------------------------
# 场景准备 / 打开 / 资产级回退
# ---------------------------------------------------------------------------
def _prepare_asset_only_scene(recorder):
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    except Exception as exc:
        recorder.add(
            "META_factory_reset", 0, "WARN", "all",
            "read_factory_settings failed (%r); continuing with current scene" % (exc,),
        )
    scene = bpy.context.scene
    try:
        scene.frame_start = int(SPEC.FRAME_START)
        scene.frame_end = int(SPEC.FRAME_END)
        scene.render.fps = int(SPEC.FPS)
        scene.render.fps_base = 1.0
    except Exception:
        pass
    # 确保 CPU 安全配置（不渲染、不启用 GPU）
    try:
        scene.render.engine = "CYCLES"
        if hasattr(scene, "cycles"):
            scene.cycles.device = "CPU"
    except Exception:
        pass
    import mod_step_duo
    import mod_step_stage
    duo = mod_step_duo.build_step_duo(scene)
    stage = mod_step_stage.build_step_stage(scene)
    return scene, {"duo": duo, "stage": stage}


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []
    parser = argparse.ArgumentParser(
        prog="contact_audit.py",
        description="V2-DS-AUDIT-07 action-comedy physical contact, handoff continuity & framing auditor",
    )
    parser.add_argument("--blend", default=None,
                        help="Path to .blend (default: <project>/stepfun_christmas_v2_short.blend)")
    parser.add_argument("--report", "--json", dest="report", default=None,
                        help="Path to JSON report, alias --json (default: <project>/output/audit_report.json)")
    parser.add_argument("--asset-only", action="store_true",
                        help="Force asset-only in-memory build even if .blend exists")
    return parser.parse_args(argv)


def _resolve(path_value, default_rel):
    p = path_value if path_value else default_rel
    if not os.path.isabs(p):
        p = os.path.join(PROJECT_ROOT, p)
    return os.path.abspath(p)


def main():
    args = parse_args()
    default_blend = getattr(SPEC, "BLEND_PATH", os.path.join(PROJECT_ROOT, "stepfun_christmas_v2_short.blend"))
    blend_path = _resolve(args.blend, default_blend)
    report_path = _resolve(args.report, os.path.join("output", "audit_report.json"))
    blend_exists = os.path.isfile(blend_path)
    requested_mode = "asset_only" if (args.asset_only or not blend_exists) else "blend"

    recorder = AuditRecorder()
    scene = None
    mode = requested_mode
    blend_loaded = False
    load_error = None

    if requested_mode == "blend":
        try:
            bpy.ops.wm.open_mainfile(filepath=blend_path)
            scene = bpy.context.scene
            blend_loaded = True
            mode = "blend"
            # 纯 CPU 保险：只读审计，不修改磁盘；强制 CPU 设备、不触发任何渲染
            try:
                if scene is not None and hasattr(scene, "cycles"):
                    scene.cycles.device = "CPU"
            except Exception:
                pass
        except Exception as exc:
            load_error = "Failed to open .blend '%s': %r" % (blend_path, exc)
            recorder.add("META_blend_load_error", 0, "FAIL", "all", load_error)
            # 回退资产级内存构建，保证不崩溃并仍输出结构化报告
            mode = "asset_only"
            try:
                scene, _assets = _prepare_asset_only_scene(recorder)
            except Exception as build_exc:
                recorder.add_fatal("Asset-only fallback build failed: %r\n%s" % (
                    build_exc, traceback.format_exc()))
    else:
        try:
            scene, _assets = _prepare_asset_only_scene(recorder)
        except Exception as build_exc:
            recorder.add_fatal("Asset-only in-memory build failed: %r\n%s" % (
                build_exc, traceback.format_exc()))

    if scene is None:
        recorder.add_fatal("No scene available for auditing (scene is None)")
    else:
        try:
            auditor = ContactAuditor(
                scene=scene,
                mode=mode,
                blend_requested=blend_path,
                blend_exists=blend_exists,
                blend_loaded=blend_loaded,
                recorder=recorder,
            )
            auditor.run()
        except Exception as exc:
            recorder.add_fatal("Audit crashed: %r\n%s" % (exc, traceback.format_exc()))

    summary, by_category = recorder.summarize()
    report = {
        "audit_id": "V2-DS-AUDIT-07",
        "audit_revision": "V24-AUDIT-04",
        "title": "V24-AUDIT-04 适配「高定大肥鱼/繁茂主角树/动态压弯骑乘 v2.4」的零容忍几何与自然度审计器",
        "tool": "tools/contact_audit.py",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "blender_version": bpy.app.version_string,
        "project_root": PROJECT_ROOT,
        "mode": mode,
        "mode_description": (
            "full .blend audit (8 categories + V23/V24 dynamic ride, whale tail silhouette & hero tree craft guard)" if mode == "blend"
            else "asset_only in-memory build (build_step_duo + build_step_stage); "
                 "animation/camera/storyboard categories skipped with INFO (V24 pure-CPU geometry checks active)"
        ),
        "blend_requested": blend_path,
        "blend_exists": bool(blend_exists),
        "blend_loaded": bool(blend_loaded),
        "load_error": load_error,
        "frame_ranges": {
            "ground_windows": GROUND_WINDOWS,
            "ground_sample_frames": GROUND_FRAMES,
            "sample_frames": SAMPLE_FRAMES,
            "nan_frames": NAN_FRAMES,
            "v23_sad_face_frames": V23_SAD_FACE_FRAMES,
            "v23_ride_frames": V23_RIDE_FRAMES,
            "v24_ride_frames": V24_RIDE_FRAMES,
            "v24_ride_tilt_window": list(V24_RIDE_TILT_WINDOW),
            "nuzzle_frame": NUZZLE_FRAME,
            "v22_natural_scale_frames": V22_NATURAL_SCALE_FRAMES,
            "v22_natural_scale_sample_count": len(V22_NATURAL_SCALE_FRAMES),
            "act1_hidden_spot_frames": ACT1_SPOT_FRAMES,
            "whale_hidden_frames": [WHALE_HIDDEN_START, WHALE_HIDDEN_END],
            "act2_crown_frames": ACT2_CROWN_FRAMES,
            "act2_cube_frames": ACT2_CUBE_FRAMES,
            "act2_title_frames": ACT2_TITLE_FRAMES,
            "shot7_monotonic_frames": [SHOT7_START, SHOT7_END],
            "storyboard_frames": [int(f) for f, _ in SPEC.STORYBOARD_FRAMES],
            "title_ndc_frames": NDC_TITLE_FRAMES,
            "v21_arm_hand_frames": V21_ARM_HAND_FRAMES,
            "v22_inherit_scale_bones": V21_INHERIT_SCALE_BONES,
        },
        "thresholds": {
            "bench_z": BENCH_Z,
            "step_ground_min": STEP_GROUND_MIN,
            "fixed_prop_tol": FIXED_PROP_TOL,
            "socket_z_expected": SOCKET_Z_EXPECTED,
            "socket_z_tol": SOCKET_Z_TOL,
            "jump_min_lift": JUMP_MIN_LIFT,
            "jump_gap_min": JUMP_GAP_MIN,
            "button_press_min": BUTTON_PRESS_MIN,
            "meter_full_min": METER_FULL_MIN,
            "handoff_pos_tol": HANDOFF_POS_TOL,
            "handoff_rot_tol": HANDOFF_ROT_TOL,
            "handoff_shader_tol": HANDOFF_SHADER_TOL,
            "bone_scale_tol": BONE_SCALE_TOL,
            "bone_loc_tol": BONE_LOC_TOL,
            "c1_whale_height_range_m": [WHALE_HEIGHT_MIN, WHALE_HEIGHT_MAX],
            "c1_whale_width_range_m": [WHALE_WIDTH_MIN, WHALE_WIDTH_MAX],
            "c1_whale_length_range_m": [WHALE_LENGTH_MIN, WHALE_LENGTH_MAX],
            "c1_whale_belly_expected_z": WHALE_BELLY_Z_EXPECTED,
            "c1_whale_belly_tolerance": WHALE_BELLY_Z_TOL,
            "v24_whale_tail_root_ratio_max": WHALE_TAIL_ROOT_HEIGHT_RATIO_MAX,
            "v24_whale_tail_contact_gap_max": WHALE_TAIL_CONTACT_GAP_MAX,
            "v24_whale_tail_fluke_x_span_min": WHALE_TAIL_FLUKE_XSPAN_MIN,
            "v24_whale_tail_fluke_symmetry_tol": WHALE_TAIL_FLUKE_SYMMETRY_TOL,
            "v24_hero_tree_height_range_m": [HERO_TREE_HEIGHT_MIN, HERO_TREE_HEIGHT_MAX],
            "v24_hero_tree_bottom_tol": HERO_TREE_BOTTOM_TOL,
            "v24_hero_tree_max_radius": HERO_TREE_MAX_RADIUS,
            "v24_hero_tree_min_vertices": HERO_TREE_CRAFT_MIN_VERTS,
            "v24_hero_tree_min_ornaments": HERO_TREE_MIN_ORNAMENTS,
            "v24_hero_tree_min_lights": HERO_TREE_MIN_LIGHTS,
            "v23_sad_face_palm_dist_max": V23_SAD_FACE_PALM_DIST_MAX,
            "v23_sad_face_center_z_max": BENCH_Z + V23_SAD_FACE_CENTER_Z_MAX_OFFSET,
            "v23_sad_face_center_z_max_offset": V23_SAD_FACE_CENTER_Z_MAX_OFFSET,
            "v23_ride_above_bench_min": V23_RIDE_ABOVE_BENCH_MIN,
            "v23_ride_step_gap_range": [V23_RIDE_STEP_GAP_MIN, V23_RIDE_STEP_GAP_MAX],
            "v23_ride_max_center_dist": V23_RIDE_MAX_CENTER_DIST,
            "v23_ride_hat_penetration_max": V23_RIDE_HAT_PENETRATION_MAX,
            "v24_ride_step_body_surface_gap_range": [
                V24_RIDE_STEP_BODY_GAP_MIN, V24_RIDE_STEP_BODY_GAP_MAX],
            "v24_ride_body_penetration_max": V24_RIDE_BODY_PENETRATION_MAX,
            "v24_ride_tilt_activity_min_rad": V24_RIDE_TILT_ACTIVITY_MIN_RAD,
            "v22_natural_scale_min": V22_NATURAL_SCALE_MIN,
            "v22_natural_scale_max": V22_NATURAL_SCALE_MAX,
            "apex_click_pos": APEX_CLICK_POS,
            "apex_click_tol": APEX_CLICK_TOL,
            "nuzzle_horiz_min": NUZZLE_HORIZ_MIN,
            "nuzzle_horiz_max": NUZZLE_HORIZ_MAX,
            "nuzzle_cheek_gap_max": NUZZLE_CHEEK_GAP_MAX,
            "nuzzle_intersecting_triangles_max": NUZZLE_INTERSECTING_TRI_MAX,
            "shot7_mono_tol": SHOT7_MONO_TOL,
            "ndc_min": NDC_MIN,
            "ndc_max": NDC_MAX,
            "v21_attach_gap_max": V21_ATTACH_GAP_MAX,
            "v21_inherit_scale_required": V21_INHERIT_SCALE_REQUIRED,
        },
        "summary": summary,
        "by_category": by_category,
        "checks": recorder.checks,
        "fatal_errors": recorder.fatal_errors,
    }

    try:
        report_dir = os.path.dirname(report_path)
        if report_dir:
            os.makedirs(report_dir, exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        report_written = True
    except Exception as exc:
        report_written = False
        sys.stderr.write("[V2-DS-AUDIT-07] ERROR: failed to write report '%s': %r\n" % (
            report_path, exc))

    # ------------------------------------------------------------------
    # 命令行汇总表
    # ------------------------------------------------------------------
    line_sep = "=" * 108
    print("")
    print(line_sep)
    print(" V24-AUDIT-04  Dynamic Ride / Whale Tail Silhouette / Hero Tree Craft Auditor (base V2-DS-AUDIT-07)")
    print(" Mode      : %s" % mode)
    print(" Blend     : %s (exists=%s, loaded=%s)" % (blend_path, blend_exists, blend_loaded))
    print(" Report    : %s (written=%s)" % (report_path, report_written))
    print(" Blender   : %s | CPU-only audit (no rendering, no GPU)" % bpy.app.version_string)
    print("-" * 108)
    print(" %-4s %-44s %6s %6s %6s %6s %6s" % ("Cat", "Category", "PASS", "FAIL", "WARN", "INFO", "TOTAL"))
    for cat in sorted(by_category.keys(), key=lambda x: int(x) if str(x).isdigit() else 999):
        b = by_category[cat]
        print(" %-4s %-44s %6d %6d %6d %6d %6d" % (
            cat, b["name"][:44], b["pass"], b["fail"], b["warn"], b["info"], b["total"]))
    print("-" * 108)
    print(" SUMMARY: PASS=%d  FAIL=%d  WARN=%d  INFO=%d  TOTAL=%d" % (
        summary["pass"], summary["fail"], summary["warn"], summary["info"], summary["total"]))

    problems = [c for c in recorder.checks if c["status"] in {"FAIL", "WARN"}]
    if problems:
        print("-" * 108)
        print(" DETAILED FAIL / WARN LIST (%d):" % len(problems))
        for c in problems:
            tag = c["status"]
            frame_txt = c["frame"] if isinstance(c["frame"], int) else str(c["frame"])
            print(" [%s] C%d %-38s frame=%-5s | %s" % (
                tag, c["category"], c["id"], frame_txt, c["detail"]))
    else:
        print("-" * 108)
        print(" No FAIL / WARN findings — all audited checks passed.")
    print(line_sep)
    print("")

    exit_code = 0 if summary["fail"] == 0 else 1
    return exit_code


if __name__ == "__main__":
    try:
        code = main()
    except SystemExit:
        raise
    except Exception:
        sys.stderr.write("[V2-DS-AUDIT-07] UNHANDLED EXCEPTION:\n%s\n" % traceback.format_exc())
        code = 1
    sys.exit(code)
