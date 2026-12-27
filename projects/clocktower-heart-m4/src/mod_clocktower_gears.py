#!/usr/bin/env python3
"""CLOCK-TOWER-GEARS-02 — 哥特雨夜钟楼内景 / 巨型玻璃罗马钟面 / 精确啮合青铜齿轮群。

导出 API
--------
    build_clocktower_gears(scene) -> dict
        collection      : bpy.types.Collection ("ClockTower_Gears")
        gears           : {"Gear_HeroPinion": obj, ...}  共 9 颗 (全部来自 GEARS_CONTRACT)
        pinion_shards   : [Pinion_Shard_00 .. 13]  (14 块断裂铁齿 / 轮缘碎片, f1..195 隐藏, f196 起可见)
        hero_shaft      : Hero_Pinion_Shaft (空心钢心轴, 机器人金色心脏齿轮的套入目标)
        clock_hands     : {"hour": Clock_Hand_Hour, "minute": Clock_Hand_Min}
        lantern         : Prop_Lantern
        lantern_light   : Lantern_Light (点光源)
        props           : {"lantern": obj, "oilcan": obj, "wrench": obj}
        nodes           : {"lantern_power": Value, "clock_backlight": Value, "tower_dim": Value}
        decor_gears / deck / clock / frames / hero_shaft_info / gear_phases / mesh_pairs (附加信息)

导演使用须知
------------
* 齿轮全部绕世界 +Y 轴旋转; f1 静止姿态已按啮合相位解算 (零齿牙穿模)。
  任意帧只需给 hero 角度 θ (弧度, 正 = 顺时针), 再调用 `apply_gear_train(gears, θ)`,
  或按 `ob["phase_offset"] + ob["dir"] * ob["ratio"] * θ` 逐颗写 rotation_euler.y。
* `nodes["lantern_power"]` 是节点组 NG_LanternPower 内的 Value 节点 (默认 1.0):
  同时驱动提灯火焰自发光 / 提灯玻璃暖晕 / 栈道与墙面上的解析暖光池 (airbrush 光)。
  断电时把它与 `lantern_light.data.energy` 一起打关键帧即可 (零 Driver)。
* `nodes["clock_backlight"]` (NG_ClockBacklight 内 Value, 默认 1.0) 驱动钟面玻璃的柔和冷光。
* `nodes["tower_dim"]` (NG_TowerDim 内 Value, 默认 1.0) 可整体压暗钟楼内景 (断电 / 熄灯)。
* Pinion_Shard_* 是 Gear_HeroPinion 的子物体 (自动跟随小齿轮旋转), f196 崩碎时隐藏小齿轮即可。
* 钟面罗马数字为纯 MESH 矩形条 (ZERO_TEXT_POLICY: 全场景零 FONT 物体)。
* 钟针原点 = 钟心, 绕世界 +Y 轴旋转, 正角 = 相机视角顺时针; f1 指向 10:10。
* 金色心脏齿轮: 用本模块导出的 `make_gear_object(..., teeth=10, module=0.024, thickness=0.11,
  hero=True)` 生成 (自带 0.0248 m 轴孔, 可直接套上 Hero_Pinion_Shaft); 套入瞬间的
  rotation_euler.y = `gears["Gear_HeroPinion"]["phase_offset"] + hero_angle_at_click` (保证与
  Fine_A / Fine_B 严格啮合)。轴径 / 孔径 / 相位见 `hero_shaft_info`。
* 描边物体已关闭 `visible_shadow`: Cycles 的 AO 射线按 shadow 可见性求交, 否则 Inverted-Hull
  外壳会把赛璐璐光照项全部压成暗部 (kit 的 AO 缝隙暗部仍正常生效)。

自测 (纯 CPU)
-------------
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
        --python-exit-code 1 -P src/mod_clocktower_gears.py [-- --no-render]

校验项: py_compile / 零 Driver / 零 FONT / 零 NaN / 栈道顶面 Z=0 / 9 颗齿轮位置误差 <1 mm /
道具贴 Z=0 / 碎片 f1 隐藏 f196 可见且与小齿轮齿圈重合 / 镂空辐条非实心圆盘 / BVH 几何穿帮检测 /
6 对啮合齿轮 f1 与整齿周期扫描零穿模 / 渲染 output/tower_qa_sheet.png (4 宫格 16spp)。
"""
from __future__ import annotations

import math
import os
import random
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

# 绝不向 src/ 或技能目录写入 __pycache__ (严格文件所有权边界)
_prev_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    import film_spec as FS  # noqa: E402

    if FS.NPR_KIT_DIR not in sys.path:
        sys.path.insert(0, FS.NPR_KIT_DIR)
    import anime_npr_kit as NPR  # noqa: E402
finally:
    sys.dont_write_bytecode = _prev_bytecode

try:
    import bpy
    import bmesh
    from mathutils import Vector
except ImportError:  # 允许在 Blender 之外做 py_compile / 纯 Python 导入
    bpy = None
    bmesh = None
    Vector = None


# ===========================================================================
# 0. 契约常量
# ===========================================================================
PAL = FS.PALETTE
STAGE = FS.STAGE_CONTRACT
GEAR_LIST = FS.GEARS_CONTRACT["gears"]
GEAR_BY_NAME = {g["name"]: g for g in GEAR_LIST}

CLOCK_C = tuple(STAGE["clock_center"])          # (0.0, 4.20, 2.35)
CLOCK_R = float(STAGE["clock_radius"])          # 2.30
WALL_Y = float(STAGE["clock_wall_y"])           # 4.20
DECK_X = tuple(STAGE["catwalk_x"])              # (-3.6, 3.6)
DECK_Y = tuple(STAGE["catwalk_y"])              # (-3.0, 1.8)
DECK_Z = float(STAGE["catwalk_z"])              # 0.0
RAIL_Y = float(STAGE["railing_y"])              # 1.75
LANTERN_POS = tuple(STAGE["lantern_pos"])
OILCAN_POS = tuple(STAGE["oilcan_pos"])
WRENCH_POS = tuple(STAGE["wrench_pos"])
LANTERN_FLAME_POS = (LANTERN_POS[0], LANTERN_POS[1], 0.165)
HERO_SOCKET = tuple(FS.GEARS_CONTRACT["hero_socket_xyz"])

TOWER_X = 4.4            # 塔内半宽
TOWER_Y0 = -5.5          # 南墙 (相机身后)
TOWER_Z0 = -6.0          # 深渊底
TOWER_Z1 = 9.0           # 塔顶

# 齿轮井: 巨型右齿轮 Gear_Giant_3 自栈道北缘穿出
WELL_X = (1.42, 2.98)
WELL_Y = (1.44, 1.72)

# 渐开线齿轮参数
PRESSURE_ANGLE = math.radians(20.0)
BACKLASH_K = 0.045        # 单侧齿侧间隙 = 0.045 * module (留离散化余量, 杜绝穿模)
ADDENDUM_K = 0.85         # 齿顶高
DEDENDUM_K = 1.05         # 齿根高
ROOT_FILLET_K = 0.82      # 齿根过渡处收窄 (加宽齿槽, 杜绝根切干涉)
HERO_PHASE = math.radians(90.0)   # 小齿轮 f1: 一颗齿正指 12 点方向

MESH_PAIRS = (
    ("Gear_HeroPinion", "Gear_Fine_A"),
    ("Gear_HeroPinion", "Gear_Fine_B"),
    ("Gear_Fine_B", "Gear_Fine_C"),
    ("Gear_Giant_1", "Gear_Giant_2"),
    ("Gear_Giant_2", "Gear_Giant_3"),
    ("Gear_Giant_L1", "Gear_Giant_L2"),
)
COAXIAL_PAIRS = (("Gear_Fine_A", "Gear_Giant_L1"), ("Gear_Fine_B", "Gear_Giant_1"))

OUTLINE = {
    "wall": 0.020, "deck": 0.004, "beam": 0.012, "rail": 0.0035, "fine": 0.0035,
    "hero": 0.003, "giant": 0.006, "decor": 0.008, "frame": 0.005, "clock": 0.007,
    "numeral": 0.004, "hand": 0.006, "prop": 0.0025,
}

ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII",
         9: "IX", 10: "X", 11: "XI", 12: "XII"}


# ===========================================================================
# 1. 齿轮数学 (纯 Python, 不依赖 bpy)
# ===========================================================================
def _inv(a: float) -> float:
    return math.tan(a) - a


def gear_radii(teeth: int, module: float):
    """返回 (分度圆半径, 齿顶圆半径, 齿根圆半径)。"""
    rp = module * teeth / 2.0
    return rp, rp + ADDENDUM_K * module, rp - DEDENDUM_K * module


def gear_profile(teeth: int, module: float, flank_pts: int = 4):
    """精确渐开线齿廓 (角度递增, 逆时针)。

    返回 [(angle, radius), ...], 每齿 flank_pts*2+7 个点, 齿中心位于 2πk/N。
    齿厚 = πm/2 - 0.06m (留齿侧间隙), 齿顶/齿根严格按契约 0.85m / 1.05m。
    """
    rp, ra, rf = gear_radii(teeth, module)
    rb = rp * math.cos(PRESSURE_ANGLE)
    s = math.pi * module / 2.0 - BACKLASH_K * module
    half_pitch = math.pi / teeth
    th_p = s / (2.0 * rp)
    inv0 = _inv(PRESSURE_ANGLE)

    def th(r: float) -> float:
        if r <= rb:
            return th_p + inv0
        return th_p + inv0 - _inv(math.acos(rb / r))

    th_root = (th_p + inv0) * ROOT_FILLET_K
    th_tip = th(ra)
    one = [(-half_pitch, rf), (-0.5 * (half_pitch + th_root), rf), (-th_root, rf), (-th(rb), rb)]
    for i in range(1, flank_pts + 1):
        r = rb + (ra - rb) * i / flank_pts
        one.append((-th(r), r))
    one.append((th_tip, ra))
    for i in range(flank_pts - 1, 0, -1):
        r = rb + (ra - rb) * i / flank_pts
        one.append((th(r), r))
    one.append((th(rb), rb))
    one.append((th_root, rf))
    one.append((0.5 * (half_pitch + th_root), rf))

    pts = []
    for k in range(teeth):
        c = 2.0 * math.pi * k / teeth
        for a, r in one:
            pts.append((c + a, r))
    return pts


def mesh_phase(phi1: float, n1: int, n2: int, beta: float) -> float:
    """已知齿轮 1 的齿中心相位 phi1 (世界 XZ 平面, 自 +X 逆时针量), 求与之啮合的齿轮 2 的相位。

    beta = 齿轮 1 中心指向齿轮 2 中心的方位角。啮合不变量: s1 + s2 ≡ 0.5 (mod 1)。
    """
    s1 = ((beta - phi1) * n1 / (2.0 * math.pi)) % 1.0
    s2 = (0.5 - s1) % 1.0
    return beta + math.pi - s2 * 2.0 * math.pi / n2


def solve_gear_phases() -> dict:
    """由 GEARS_CONTRACT 解算 9 颗齿轮的 f1 啮合相位 (世界齿中心角 phi 与物体 rotation_euler.y)。"""
    table = {}
    for name, g in GEAR_BY_NAME.items():
        rp, ra, rf = gear_radii(g["teeth"], g["module"])
        table[name] = {"x": g["x"], "y": g["y"], "z": g["z"], "teeth": g["teeth"],
                       "module": g["module"], "dir": g["dir"], "ratio": g["ratio"],
                       "rp": rp, "ra": ra, "rf": rf}
    phi = {"Gear_HeroPinion": HERO_PHASE}

    def solve(a: str, b: str) -> None:
        ga, gb = table[a], table[b]
        beta = math.atan2(gb["z"] - ga["z"], gb["x"] - ga["x"])
        phi[b] = mesh_phase(phi[a], ga["teeth"], gb["teeth"], beta)

    solve("Gear_HeroPinion", "Gear_Fine_A")
    solve("Gear_HeroPinion", "Gear_Fine_B")
    solve("Gear_Fine_B", "Gear_Fine_C")
    phi["Gear_Giant_1"] = 0.0            # 与 Fine_B 同轴刚性连接, 相位自由
    solve("Gear_Giant_1", "Gear_Giant_2")
    solve("Gear_Giant_2", "Gear_Giant_3")
    phi["Gear_Giant_L1"] = 0.0           # 与 Fine_A 同轴刚性连接
    solve("Gear_Giant_L1", "Gear_Giant_L2")

    for name, g in table.items():
        g["phi"] = phi[name]
        g["theta0"] = -phi[name]          # 世界齿中心角 = 局部角 - rotation_euler.y
    return table


def gear_train_angles(hero_angle: float, phases: dict | None = None) -> dict:
    """给定 hero 小齿轮转角 θ (弧度), 返回 9 颗齿轮的 rotation_euler.y。"""
    ph = phases or solve_gear_phases()
    return {n: g["theta0"] + g["dir"] * g["ratio"] * hero_angle for n, g in ph.items()}


def apply_gear_train(gears: dict, hero_angle: float, phases: dict | None = None) -> None:
    for name, th in gear_train_angles(hero_angle, phases).items():
        ob = gears.get(name)
        if ob is not None:
            ob.rotation_euler = (0.0, th, 0.0)


# ---- 啮合数值校验 (世界 XZ 平面多边形互穿检测) ------------------------------
_PROFILE_CACHE: dict = {}


def _profile_arrays(teeth: int, module: float):
    key = (teeth, module)
    if key not in _PROFILE_CACHE:
        import numpy as np
        prof = gear_profile(teeth, module)
        _PROFILE_CACHE[key] = (np.array([a for a, _ in prof]), np.array([r for _, r in prof]))
    return _PROFILE_CACHE[key]


def _profile_world(g: dict, theta_obj: float):
    import numpy as np
    ang, r = _profile_arrays(g["teeth"], g["module"])
    a = ang - theta_obj
    return np.stack([g["x"] + r * np.cos(a), g["z"] + r * np.sin(a)], axis=1)


def _in_poly(P, Q):
    import numpy as np
    x, y = P[:, 0][:, None], P[:, 1][:, None]
    x1, y1 = Q[:, 0][None, :], Q[:, 1][None, :]
    x2, y2 = np.roll(Q[:, 0], -1)[None, :], np.roll(Q[:, 1], -1)[None, :]
    dy = np.where(np.abs(y2 - y1) < 1e-15, 1e-15, (y2 - y1))
    cond = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / dy + x1)
    return (cond.sum(axis=1) % 2) == 1


def _edge_crossings(A0, A1, Q):
    """线段 A0[i]→A1[i] 与闭合多边形 Q 的边之间的真交点个数。"""
    import numpy as np
    B = Q[None, :, :]; B2 = np.roll(Q, -1, axis=0)[None, :, :]
    A = A0[:, None, :]; A2 = A1[:, None, :]

    def orient(P0, P1, P2):
        return (P1[..., 0] - P0[..., 0]) * (P2[..., 1] - P0[..., 1]) - \
               (P1[..., 1] - P0[..., 1]) * (P2[..., 0] - P0[..., 0])

    d1 = orient(B, B2, A)
    d2 = orient(B, B2, A2)
    d3 = orient(A, A2, B)
    d4 = orient(A, A2, B2)
    cross = ((d1 > 0) != (d2 > 0)) & ((d3 > 0) != (d4 > 0)) & (d1 != 0) & (d2 != 0) & (d3 != 0) & (d4 != 0)
    return int(cross.sum())


def _pt_seg_dist(P, Q):
    import numpy as np
    A = Q[None, :, :]
    B = np.roll(Q, -1, axis=0)[None, :, :]
    ab = B - A
    ap = P[:, None, :] - A
    t = np.clip((ap * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-18), 0.0, 1.0)
    proj = A + t[..., None] * ab
    return np.sqrt(((P[:, None, :] - proj) ** 2).sum(-1)).min(axis=1)


def verify_meshing(hero_angles=(0.0,), phases: dict | None = None) -> list:
    """对每对啮合齿轮在世界 XZ 平面做多边形互穿检测。

    返回 [{"pair", "penetrations", "max_depth_mm", "min_gap_mm", "steps"}, ...]
    penetrations = 顶点落入对方多边形内部 + 边真交点 (必须为 0)。
    """
    import numpy as np
    ph = phases or solve_gear_phases()
    reports = []
    for a, b in MESH_PAIRS:
        ga, gb = ph[a], ph[b]
        m = ga["module"]
        beta = math.atan2(gb["z"] - ga["z"], gb["x"] - ga["x"])
        px = ga["x"] + ga["rp"] * math.cos(beta)
        pz = ga["z"] + ga["rp"] * math.sin(beta)
        zone = 3.6 * m
        pen_total = 0
        max_depth = 0.0
        min_gap = 1e9
        for th in hero_angles:
            Pa = _profile_world(ga, ga["theta0"] + ga["dir"] * ga["ratio"] * th)
            Pb = _profile_world(gb, gb["theta0"] + gb["dir"] * gb["ratio"] * th)
            ma = np.hypot(Pa[:, 0] - px, Pa[:, 1] - pz) < zone
            mb_ = np.hypot(Pb[:, 0] - px, Pb[:, 1] - pz) < zone
            da = _pt_seg_dist(Pa[ma], Pb)
            db = _pt_seg_dist(Pb[mb_], Pa)
            gap = float(min(da.min(), db.min()))
            min_gap = min(min_gap, gap)
            ina = _in_poly(Pa[ma], Pb)
            inb = _in_poly(Pb[mb_], Pa)
            pen = int(ina.sum()) + int(inb.sum())
            if ina.any():
                max_depth = max(max_depth, float(da[ina].max()))
            if inb.any():
                max_depth = max(max_depth, float(db[inb].max()))
            # 边-边真交点 (仅取啮合区内连续边)
            idx = np.where(ma & np.roll(ma, -1))[0]
            if len(idx):
                pen += _edge_crossings(Pa[idx], Pa[(idx + 1) % len(Pa)], Pb)
            idx = np.where(mb_ & np.roll(mb_, -1))[0]
            if len(idx):
                pen += _edge_crossings(Pb[idx], Pb[(idx + 1) % len(Pb)], Pa)
            pen_total += pen
        reports.append({
            "pair": f"{a} <-> {b}",
            "penetrations": pen_total,
            "max_depth_mm": round(max_depth * 1000.0, 4),
            "min_gap_mm": round(min_gap * 1000.0, 4),
            "steps": len(hero_angles),
        })
    return reports


# ===========================================================================
# 2. 网格构建器
# ===========================================================================
class MeshBuilder:
    """轻量级网格累加器 (全部生成闭合实体, 便于 Inverted-Hull 描边)。"""

    def __init__(self):
        self.verts = []
        self.faces = []
        self.mats = []

    def add(self, verts, faces, mat: int = 0):
        base = len(self.verts)
        self.verts.extend(tuple(v) for v in verts)
        for f in faces:
            self.faces.append(tuple(base + i for i in f))
            self.mats.append(mat)

    # ---- 基本体 ----------------------------------------------------------
    def box(self, lo, hi, mat: int = 0):
        x0, y0, z0 = lo
        x1, y1, z1 = hi
        v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        self.add(v, f, mat)

    def prism_xz(self, poly, y0: float, y1: float, mat: int = 0):
        """XZ 平面多边形沿 Y 拉伸。"""
        n = len(poly)
        v = [(x, y0, z) for x, z in poly] + [(x, y1, z) for x, z in poly]
        f = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
        for i in range(n):
            j = (i + 1) % n
            f.append((i, i + n, j + n, j))
        self.add(v, f, mat)

    def prism_yz(self, poly, x0: float, x1: float, mat: int = 0):
        """YZ 平面多边形沿 X 拉伸。"""
        n = len(poly)
        v = [(x0, y, z) for y, z in poly] + [(x1, y, z) for y, z in poly]
        f = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
        for i in range(n):
            j = (i + 1) % n
            f.append((i, i + n, j + n, j))
        self.add(v, f, mat)

    def prism_xy(self, poly, z0: float, z1: float, mat: int = 0):
        """XY 平面多边形沿 Z 拉伸。"""
        n = len(poly)
        v = [(x, y, z0) for x, y in poly] + [(x, y, z1) for x, y in poly]
        f = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
        for i in range(n):
            j = (i + 1) % n
            f.append((i, j, j + n, i + n))
        self.add(v, f, mat)

    def bar_xz(self, p0, p1, width: float, y0: float, y1: float, mat: int = 0):
        """XZ 平面内 p0→p1 的矩形条 (宽 width), 沿 Y 拉伸。"""
        dx, dz = p1[0] - p0[0], p1[1] - p0[1]
        length = math.hypot(dx, dz) or 1e-9
        nx, nz = -dz / length * width * 0.5, dx / length * width * 0.5
        poly = [(p0[0] + nx, p0[1] + nz), (p1[0] + nx, p1[1] + nz),
                (p1[0] - nx, p1[1] - nz), (p0[0] - nx, p0[1] - nz)]
        self.prism_xz(poly, y0, y1, mat)

    def ring_profile_xz(self, outer, inner, y0: float, y1: float, mat: int = 0):
        """外轮廓 + 内轮廓 (点数相同) 构成的环状实体。"""
        n = len(outer)
        v = ([(x, y0, z) for x, z in outer] + [(x, y0, z) for x, z in inner]
             + [(x, y1, z) for x, z in outer] + [(x, y1, z) for x, z in inner])
        f = []
        for i in range(n):
            j = (i + 1) % n
            f.append((i, j, n + j, n + i))
            f.append((2 * n + i, 3 * n + i, 3 * n + j, 2 * n + j))
            f.append((i, 2 * n + i, 2 * n + j, j))
            f.append((n + i, n + j, 3 * n + j, 3 * n + i))
        self.add(v, f, mat)

    def ring_xz(self, r_in: float, r_out: float, y0: float, y1: float, segs: int = 64,
                mat: int = 0, center=(0.0, 0.0)):
        cx, cz = center
        outer, inner = [], []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            ca, sa = math.cos(a), math.sin(a)
            outer.append((cx + r_out * ca, cz + r_out * sa))
            inner.append((cx + r_in * ca, cz + r_in * sa))
        self.ring_profile_xz(outer, inner, y0, y1, mat)

    def gear_rim(self, inset, outer, inner, y0: float, y1: float, cham: float, mat: int = 0):
        """带倒角轮缘的齿圈: inset/outer 为齿廓 (内缩 / 完整), inner 为轮缘内圆。"""
        n = len(outer)
        v = ([(x, y0, z) for x, z in inset] + [(x, y0 + cham, z) for x, z in outer]
             + [(x, y1 - cham, z) for x, z in outer] + [(x, y1, z) for x, z in inset]
             + [(x, y0, z) for x, z in inner] + [(x, y1, z) for x, z in inner])
        f = []
        for i in range(n):
            j = (i + 1) % n
            f.append((i, j, 4 * n + j, 4 * n + i))               # 前端面
            f.append((3 * n + i, 5 * n + i, 5 * n + j, 3 * n + j))  # 后端面
            f.append((i, n + i, n + j, j))                       # 前倒角
            f.append((n + i, 2 * n + i, 2 * n + j, n + j))       # 齿面
            f.append((2 * n + i, 3 * n + i, 3 * n + j, 2 * n + j))  # 后倒角
            f.append((4 * n + i, 4 * n + j, 5 * n + j, 5 * n + i))  # 内壁
        self.add(v, f, mat)

    def lathe(self, profile, segs: int = 24, axis: str = "Y", center=(0.0, 0.0, 0.0),
              mat: int = 0, closed: bool = False, phase: float = 0.0):
        """旋转体。profile: [(r, h), ...]; r==0 处生成极点。"""
        cx, cy, cz = center

        def P(r, h, a):
            c, s = r * math.cos(a), r * math.sin(a)
            if axis == "Z":
                return (cx + c, cy + s, cz + h)
            if axis == "Y":
                return (cx + c, cy + h, cz + s)
            return (cx + h, cy + c, cz + s)

        verts, rings = [], []
        for r, h in profile:
            if r <= 1e-9:
                rings.append([len(verts)])
                verts.append(P(0.0, h, 0.0))
            else:
                idx = []
                for i in range(segs):
                    idx.append(len(verts))
                    verts.append(P(r, h, phase + 2.0 * math.pi * i / segs))
                rings.append(idx)
        pairs = [(k, k + 1) for k in range(len(rings) - 1)]
        if closed:
            pairs.append((len(rings) - 1, 0))
        faces = []
        for a, b in pairs:
            ra, rb = rings[a], rings[b]
            if len(ra) == 1 and len(rb) == 1:
                continue
            for i in range(segs):
                j = (i + 1) % segs
                if len(ra) == 1:
                    faces.append((ra[0], rb[i], rb[j]))
                elif len(rb) == 1:
                    faces.append((ra[i], rb[0], ra[j]))
                else:
                    faces.append((ra[i], rb[i], rb[j], ra[j]))
        self.add(verts, faces, mat)

    def cyl(self, r: float, h0: float, h1: float, segs: int = 24, axis: str = "Y",
            center=(0.0, 0.0, 0.0), mat: int = 0, chamfer: float = 0.0, bore: float = 0.0):
        """圆柱 / 空心管 (bore>0), 两端可倒角。"""
        c = min(chamfer, 0.45 * (h1 - h0), 0.45 * max(r - bore, 1e-4))
        if bore > 0.0:
            if c > 1e-9:
                prof = [(bore, h0), (r - c, h0), (r, h0 + c), (r, h1 - c), (r - c, h1), (bore, h1)]
            else:
                prof = [(bore, h0), (r, h0), (r, h1), (bore, h1)]
            self.lathe(prof, segs, axis, center, mat, closed=True)
        else:
            if c > 1e-9:
                prof = [(0.0, h0), (r - c, h0), (r, h0 + c), (r, h1 - c), (r - c, h1), (0.0, h1)]
            else:
                prof = [(0.0, h0), (r, h0), (r, h1), (0.0, h1)]
            self.lathe(prof, segs, axis, center, mat)

    def tube(self, p0, p1, r0: float, r1: float, segs: int = 10, mat: int = 0):
        """任意朝向的锥形管 (两端封口)。"""
        p0 = Vector(p0)
        p1 = Vector(p1)
        ax = (p1 - p0).normalized()
        up = Vector((0.0, 0.0, 1.0)) if abs(ax.z) < 0.9 else Vector((1.0, 0.0, 0.0))
        u = ax.cross(up).normalized()
        v = ax.cross(u)
        verts, faces = [], []
        for p, r in ((p0, r0), (p1, r1)):
            for i in range(segs):
                a = 2.0 * math.pi * i / segs
                verts.append(tuple(p + (u * math.cos(a) + v * math.sin(a)) * r))
        for i in range(segs):
            j = (i + 1) % segs
            faces.append((i, j, segs + j, segs + i))
        faces.append(tuple(range(segs - 1, -1, -1)))
        faces.append(tuple(range(segs, 2 * segs)))
        self.add(verts, faces, mat)

    # ---- 输出 ------------------------------------------------------------
    def to_object(self, name: str, collection, materials=(), smooth_angle: float | None = 35.0):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.verts, [], self.faces)
        for m in materials:
            me.materials.append(m)
        if materials:
            me.polygons.foreach_set("material_index", self.mats)
        me.update()
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(me)
        bm.free()
        me.update()
        ob = bpy.data.objects.new(name, me)
        collection.objects.link(ob)
        if smooth_angle is not None:
            for p in me.polygons:
                p.use_smooth = True
            try:
                me.set_sharp_from_angle(angle=math.radians(smooth_angle))
            except Exception:
                pass
        return ob


def _spoke_poly(a: float, r0: float, r1: float, w_hub: float, w_mid: float, w_rim: float):
    """哥特/蒸汽朋克镂空辐条轮廓 (轮毂端宽 → 中段收腰 → 轮缘端外扩)。"""
    length = r1 - r0
    pts = [(r0, -w_hub / 2), (r0 + 0.30 * length, -w_mid / 2), (r0 + 0.70 * length, -w_mid / 2),
           (r1, -w_rim / 2), (r1, w_rim / 2), (r0 + 0.70 * length, w_mid / 2),
           (r0 + 0.30 * length, w_mid / 2), (r0, w_hub / 2)]
    ca, sa = math.cos(a), math.sin(a)
    return [(u * ca - v * sa, u * sa + v * ca) for u, v in pts]


def gear_dimensions(teeth: int, module: float, hero: bool = False) -> dict:
    rp, ra, rf = gear_radii(teeth, module)
    rim_w = 0.022 if hero else max(0.030, 1.15 * module)
    r_in = rf - rim_w
    hub_r = 0.031 if hero else max(0.030, 0.20 * rp)
    shaft_r = 0.024 if hero else max(0.014, 0.36 * hub_r)
    return {"rp": rp, "ra": ra, "rf": rf, "rim_w": rim_w, "r_in": r_in, "hub_r": hub_r, "shaft_r": shaft_r}


def make_gear_object(name: str, collection, teeth: int, module: float, thickness: float,
                     materials, *, hero: bool = False, spokes: int | None = None,
                     shaft_y=None, shaft_r: float | None = None, phase: float = 0.0,
                     outline: float = 0.004, cracks: bool = False, brace: bool = True):
    """生成一颗精确渐开线齿轮 (齿圈 + 镂空辐条 + 轮毂 + 青铜轴套 + 钢轴)。

    materials: [齿圈/辐条, 青铜轴套, 钢轴, (裂纹墨线)]
    """
    d = gear_dimensions(teeth, module, hero)
    rp, ra, rf, r_in, hub_r = d["rp"], d["ra"], d["rf"], d["r_in"], d["hub_r"]
    shaft_r = shaft_r if shaft_r is not None else d["shaft_r"]
    bore = (shaft_r + 0.0008) if hero else 0.0
    cham = min(0.004, 0.16 * module)
    prof = gear_profile(teeth, module)
    per = len(prof) // teeth
    outer = [(r * math.cos(a), r * math.sin(a)) for a, r in prof]
    inset = [((r - cham) * math.cos(a), (r - cham) * math.sin(a)) for a, r in prof]
    inner = []
    for k in range(teeth):
        c = 2.0 * math.pi * k / teeth
        for j in range(per):
            a = c + (j / (per - 1) - 0.5) * (2.0 * math.pi / teeth)
            inner.append((r_in * math.cos(a), r_in * math.sin(a)))
    h = thickness * 0.5
    mb = MeshBuilder()
    mb.gear_rim(inset, outer, inner, -h, h, cham, mat=0)

    n_sp = spokes or (5 if (hero or teeth <= 32) else 6)
    length = r_in - hub_r
    w_mid = min(0.05, max(0.012, 0.20 * length))
    w_hub, w_rim = 1.5 * w_mid, 1.8 * w_mid
    ts = 0.62 * thickness
    for i in range(n_sp):
        a = 2.0 * math.pi * (i + 0.5) / n_sp
        mb.prism_xz(_spoke_poly(a, hub_r * 0.90, r_in + 0.006, w_hub, w_mid, w_rim), -ts / 2, ts / 2, mat=0)
    if brace and rp > 0.30:
        rm = 0.5 * (hub_r + r_in)
        mb.ring_xz(rm - 0.012, rm + 0.012, -0.25 * thickness, 0.25 * thickness, segs=48, mat=0)
    mb.cyl(hub_r, -(h + 0.015), h + 0.015, segs=32, axis="Y", mat=0, chamfer=0.005, bore=bore)
    bush_r = max(0.62 * hub_r, bore + 0.004)
    mb.cyl(bush_r, -(h + 0.022), h + 0.022, segs=24, axis="Y", mat=1, chamfer=0.003, bore=bore)
    if shaft_y is not None:
        mb.cyl(shaft_r, shaft_y[0], shaft_y[1], segs=20, axis="Y", mat=2, chamfer=0.003)
    if cracks:
        for path in _crack_paths(rf, hub_r):
            for p0, p1 in zip(path[:-1], path[1:]):
                mb.bar_xz(p0, p1, 0.0058, -h - 0.0016, -h + 0.0030, mat=3)
    ob = mb.to_object(name, collection, materials)
    ob.rotation_euler = (0.0, phase, 0.0)
    _outline(ob, outline)
    return ob


def _crack_paths(rf: float, hub_r: float, seed: int = 7):
    """小齿轮正面 (-Y) 的三道锯齿断裂缝纹。"""
    rng = random.Random(seed)
    paths = []
    for a0 in (0.35, 2.35, 4.45):
        pts = []
        r, a = rf - 0.002, a0
        while r > hub_r + 0.006:
            pts.append((r * math.cos(a), r * math.sin(a)))
            r -= rng.uniform(0.010, 0.018)
            a += rng.uniform(-0.24, 0.24)
        pts.append((hub_r * math.cos(a), hub_r * math.sin(a)))
        paths.append(pts)
    return paths


# ===========================================================================
# 3. 材质 (anime_npr_kit Cycles 三阶赛璐璐 + 解析暖光 / 冷窗光 / 深渊衰减)
# ===========================================================================
def _value_group(name: str, default: float):
    """含单个 Value 节点的节点组 (零 Driver 的全局控制量)。"""
    ng = bpy.data.node_groups.get(name)
    if ng is not None:
        return ng
    ng = bpy.data.node_groups.new(name, "ShaderNodeTree")
    if hasattr(ng, "interface"):
        ng.interface.new_socket(name="Value", in_out="OUTPUT", socket_type="NodeSocketFloat")
    else:  # Blender 3.x
        ng.outputs.new("NodeSocketFloat", "Value")
    val = ng.nodes.new("ShaderNodeValue")
    val.name = "value"
    val.label = name
    val.outputs[0].default_value = default
    out = ng.nodes.new("NodeGroupOutput")
    ng.links.new(val.outputs[0], out.inputs[0])
    return ng


def _group_node(nt, name: str):
    g = nt.nodes.new("ShaderNodeGroup")
    g.node_tree = bpy.data.node_groups[name]
    return g


def _base_rgb_node(mat):
    return next(n for n in mat.node_tree.nodes if n.type == "RGB")


def _relink_base(mat, sock):
    """把赛璐璐基础色源 (RGB 节点) 的全部下游改接到 sock, 然后移除 RGB 节点。"""
    nt = mat.node_tree
    rgb = _base_rgb_node(mat)
    targets = [l.to_socket for l in rgb.outputs[0].links]
    for link in list(rgb.outputs[0].links):
        nt.links.remove(link)
    for to in targets:
        nt.links.new(sock, to)
    nt.nodes.remove(rgb)


def _world_xz_vector(nt):
    """世界坐标 → (x+y, z, 0): 让砖石纹理在任意竖直墙面上都呈水平砌块。"""
    N, L = nt.nodes, nt.links
    geom = N.new("ShaderNodeNewGeometry")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(geom.outputs["Position"], sep.inputs[0])
    add = N.new("ShaderNodeMath")
    add.operation = "ADD"
    L.new(sep.outputs["X"], add.inputs[0])
    L.new(sep.outputs["Y"], add.inputs[1])
    comb = N.new("ShaderNodeCombineXYZ")
    L.new(add.outputs[0], comb.inputs["X"])
    L.new(sep.outputs["Z"], comb.inputs["Y"])
    return comb.outputs[0]


def _base_brick(mat, c1, c2, mortar, brick_w=0.95, row_h=0.44, mortar_size=0.022):
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    br = N.new("ShaderNodeTexBrick")
    br.inputs["Color1"].default_value = (*NPR.srgb_to_linear(c1), 1.0)
    br.inputs["Color2"].default_value = (*NPR.srgb_to_linear(c2), 1.0)
    br.inputs["Mortar"].default_value = (*NPR.srgb_to_linear(mortar), 1.0)
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Mortar Size"].default_value = mortar_size
    br.inputs["Brick Width"].default_value = brick_w
    br.inputs["Row Height"].default_value = row_h
    br.offset = 0.5
    L.new(_world_xz_vector(nt), br.inputs["Vector"])
    _relink_base(mat, br.outputs["Color"])


def _base_patina(mat, c_alt, scale: float = 3.2, threshold: float = 0.56, amount: float = 0.5,
                 radial=None, rim_light=None):
    """做旧: 物体空间噪声斑块 (随齿轮一起旋转, 绝不游移)。

    radial=(c_center, amount): 额外叠加 "airbrush for light" 径向渐变 ——
    借 Generated 坐标 (包围盒归一化, 与齿轮尺寸无关) 让轮毂附近压暗。
    rim_light=(c_light, amount): 齿圈外缘再提亮一条暖色高光带。
    """
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    rgb = _base_rgb_node(mat)
    tc = N.new("ShaderNodeTexCoord")
    nz = N.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 4.0
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    mr = N.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = threshold - 0.06
    mr.inputs["From Max"].default_value = threshold + 0.06
    mr.clamp = True
    L.new(nz.outputs["Fac"], mr.inputs["Value"])
    mul = N.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = amount
    L.new(mr.outputs["Result"], mul.inputs[0])
    mix = N.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    L.new(mul.outputs[0], mix.inputs["Factor"])
    mix.inputs["A"].default_value = rgb.outputs[0].default_value
    mix.inputs["B"].default_value = (*NPR.srgb_to_linear(c_alt), 1.0)
    src = mix.outputs["Result"]
    if radial is not None:
        c_center, amt = radial
        sep = N.new("ShaderNodeSeparateXYZ")
        L.new(tc.outputs["Generated"], sep.inputs[0])
        sub = N.new("ShaderNodeVectorMath")
        sub.operation = "SUBTRACT"
        sub.inputs[1].default_value = (0.5, 0.5, 0.5)
        L.new(tc.outputs["Generated"], sub.inputs[0])
        flat = N.new("ShaderNodeVectorMath")
        flat.operation = "MULTIPLY"
        flat.inputs[1].default_value = (2.0, 0.0, 2.0)
        L.new(sub.outputs["Vector"], flat.inputs[0])
        ln = N.new("ShaderNodeVectorMath")
        ln.operation = "LENGTH"
        L.new(flat.outputs["Vector"], ln.inputs[0])
        mr2 = N.new("ShaderNodeMapRange")
        mr2.inputs["From Min"].default_value = 0.18
        mr2.inputs["From Max"].default_value = 0.80
        mr2.inputs["To Min"].default_value = 1.0
        mr2.inputs["To Max"].default_value = 0.0
        mr2.clamp = True
        L.new(ln.outputs["Value"], mr2.inputs["Value"])
        mul2 = N.new("ShaderNodeMath")
        mul2.operation = "MULTIPLY"
        mul2.inputs[1].default_value = amt
        L.new(mr2.outputs["Result"], mul2.inputs[0])
        mix2 = N.new("ShaderNodeMix")
        mix2.data_type = "RGBA"
        mix2.blend_type = "MIX"
        L.new(mul2.outputs[0], mix2.inputs["Factor"])
        L.new(src, mix2.inputs["A"])
        mix2.inputs["B"].default_value = (*NPR.srgb_to_linear(c_center), 1.0)
        src = mix2.outputs["Result"]
        if rim_light is not None:
            c_light, amt_l = rim_light
            mr3 = N.new("ShaderNodeMapRange")
            mr3.inputs["From Min"].default_value = 0.80
            mr3.inputs["From Max"].default_value = 0.97
            mr3.inputs["To Min"].default_value = 0.0
            mr3.inputs["To Max"].default_value = 1.0
            mr3.clamp = True
            L.new(ln.outputs["Value"], mr3.inputs["Value"])
            mul3 = N.new("ShaderNodeMath")
            mul3.operation = "MULTIPLY"
            mul3.inputs[1].default_value = amt_l
            L.new(mr3.outputs["Result"], mul3.inputs[0])
            mix3 = N.new("ShaderNodeMix")
            mix3.data_type = "RGBA"
            mix3.blend_type = "MIX"
            L.new(mul3.outputs[0], mix3.inputs["Factor"])
            L.new(src, mix3.inputs["A"])
            mix3.inputs["B"].default_value = (*NPR.srgb_to_linear(c_light), 1.0)
            src = mix3.outputs["Result"]
    _relink_base(mat, src)


def _base_wood(mat, c_dark, scale=(0.35, 9.0, 9.0), amount: float = 0.5):
    """木纹: 沿木板长向 (X) 拉伸的噪声条纹。"""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    rgb = _base_rgb_node(mat)
    tc = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = scale
    L.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = N.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.0
    nz.inputs["Detail"].default_value = 3.0
    L.new(mp.outputs["Vector"], nz.inputs["Vector"])
    mr = N.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.52
    mr.inputs["From Max"].default_value = 0.62
    mr.clamp = True
    L.new(nz.outputs["Fac"], mr.inputs["Value"])
    mul = N.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = amount
    L.new(mr.outputs["Result"], mul.inputs[0])
    mix = N.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    L.new(mul.outputs[0], mix.inputs["Factor"])
    mix.inputs["A"].default_value = rgb.outputs[0].default_value
    mix.inputs["B"].default_value = (*NPR.srgb_to_linear(c_dark), 1.0)
    _relink_base(mat, mix.outputs["Result"])


def _post_fx(mat, *, lantern_glow: float = 0.0, lantern_radius: float = 2.8,
             window_glow: float = 0.0, depth_fade: bool = False, dim: bool = True):
    """在赛璐璐输出前串接: 提灯解析暖光池 / 钟面冷窗光 / 深渊衰减 / 全局压暗。"""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    emit = next(n for n in N if n.type == "EMISSION")
    cur = emit.inputs["Color"].links[0].from_socket
    x, y = 760, -320

    if lantern_glow > 0.0:
        geom = N.new("ShaderNodeNewGeometry")
        geom.location = (x, y)
        dist = N.new("ShaderNodeVectorMath")
        dist.operation = "DISTANCE"
        dist.inputs[1].default_value = LANTERN_FLAME_POS
        L.new(geom.outputs["Position"], dist.inputs[0])
        mr = N.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = lantern_radius
        mr.inputs["To Min"].default_value = 1.0
        mr.inputs["To Max"].default_value = 0.0
        mr.clamp = True
        L.new(dist.outputs["Value"], mr.inputs["Value"])
        pw = N.new("ShaderNodeMath")
        pw.operation = "POWER"
        pw.inputs[1].default_value = 1.5
        L.new(mr.outputs["Result"], pw.inputs[0])
        g = _group_node(nt, "NG_LanternPower")
        m1 = N.new("ShaderNodeMath")
        m1.operation = "MULTIPLY"
        L.new(pw.outputs[0], m1.inputs[0])
        L.new(g.outputs[0], m1.inputs[1])
        m2 = N.new("ShaderNodeMath")
        m2.operation = "MULTIPLY"
        m2.use_clamp = True
        m2.inputs[1].default_value = lantern_glow
        L.new(m1.outputs[0], m2.inputs[0])
        warm = N.new("ShaderNodeMix")
        warm.data_type = "RGBA"
        warm.blend_type = "MULTIPLY"
        warm.inputs["Factor"].default_value = 1.0
        L.new(cur, warm.inputs["A"])
        warm.inputs["B"].default_value = (3.6, 2.2, 0.9, 1.0)
        mix = N.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MIX"
        L.new(m2.outputs[0], mix.inputs["Factor"])
        L.new(cur, mix.inputs["A"])
        L.new(warm.outputs["Result"], mix.inputs["B"])
        cur = mix.outputs["Result"]

    if window_glow > 0.0:
        geom2 = N.new("ShaderNodeNewGeometry")
        dist2 = N.new("ShaderNodeVectorMath")
        dist2.operation = "DISTANCE"
        dist2.inputs[1].default_value = CLOCK_C
        L.new(geom2.outputs["Position"], dist2.inputs[0])
        mr2 = N.new("ShaderNodeMapRange")
        mr2.inputs["From Min"].default_value = 2.4
        mr2.inputs["From Max"].default_value = 7.5
        mr2.inputs["To Min"].default_value = 1.0
        mr2.inputs["To Max"].default_value = 0.0
        mr2.clamp = True
        L.new(dist2.outputs["Value"], mr2.inputs["Value"])
        g2 = _group_node(nt, "NG_ClockBacklight")
        n1 = N.new("ShaderNodeMath")
        n1.operation = "MULTIPLY"
        L.new(mr2.outputs["Result"], n1.inputs[0])
        L.new(g2.outputs[0], n1.inputs[1])
        n2 = N.new("ShaderNodeMath")
        n2.operation = "MULTIPLY"
        n2.use_clamp = True
        n2.inputs[1].default_value = window_glow
        L.new(n1.outputs[0], n2.inputs[0])
        cool = N.new("ShaderNodeMix")
        cool.data_type = "RGBA"
        cool.blend_type = "MULTIPLY"
        cool.inputs["Factor"].default_value = 1.0
        L.new(cur, cool.inputs["A"])
        cool.inputs["B"].default_value = (0.80, 1.02, 1.42, 1.0)
        mix2 = N.new("ShaderNodeMix")
        mix2.data_type = "RGBA"
        mix2.blend_type = "MIX"
        L.new(n2.outputs[0], mix2.inputs["Factor"])
        L.new(cur, mix2.inputs["A"])
        L.new(cool.outputs["Result"], mix2.inputs["B"])
        cur = mix2.outputs["Result"]

    if depth_fade:
        geom3 = N.new("ShaderNodeNewGeometry")
        sep = N.new("ShaderNodeSeparateXYZ")
        L.new(geom3.outputs["Position"], sep.inputs[0])
        mr3 = N.new("ShaderNodeMapRange")
        mr3.inputs["From Min"].default_value = -4.5
        mr3.inputs["From Max"].default_value = 0.0
        mr3.inputs["To Min"].default_value = 0.16
        mr3.inputs["To Max"].default_value = 1.0
        mr3.clamp = True
        L.new(sep.outputs["Z"], mr3.inputs["Value"])
        mr4 = N.new("ShaderNodeMapRange")
        mr4.inputs["From Min"].default_value = 4.6
        mr4.inputs["From Max"].default_value = 9.0
        mr4.inputs["To Min"].default_value = 1.0
        mr4.inputs["To Max"].default_value = 0.42
        mr4.clamp = True
        L.new(sep.outputs["Z"], mr4.inputs["Value"])
        fmul = N.new("ShaderNodeMath")
        fmul.operation = "MULTIPLY"
        L.new(mr3.outputs["Result"], fmul.inputs[0])
        L.new(mr4.outputs["Result"], fmul.inputs[1])
        fade = N.new("ShaderNodeMix")
        fade.data_type = "RGBA"
        fade.blend_type = "MULTIPLY"
        fade.inputs["Factor"].default_value = 1.0
        L.new(cur, fade.inputs["A"])
        L.new(fmul.outputs[0], fade.inputs["B"])
        cur = fade.outputs["Result"]

    if dim:
        gd = _group_node(nt, "NG_TowerDim")
        dm = N.new("ShaderNodeMix")
        dm.data_type = "RGBA"
        dm.blend_type = "MULTIPLY"
        dm.inputs["Factor"].default_value = 1.0
        L.new(cur, dm.inputs["A"])
        L.new(gd.outputs[0], dm.inputs["B"])
        cur = dm.outputs["Result"]

    L.new(cur, emit.inputs["Color"])


def _cel(name: str, base, shadow, *, rim=(1.0, 0.94, 0.82), rim_strength: float = 0.0,
         rim_width: float = 0.16, fx=None):
    """三阶赛璐璐材质: shadow_tint 由目标阴影色反推 (保证暗部是可见的冷靛蓝而非死黑)。"""
    mat = bpy.data.materials.new(name)
    base_lin = NPR.srgb_to_linear(base)
    sh_lin = NPR.srgb_to_linear(shadow)
    tint = tuple(min(4.0, s / max(b, 1e-4)) for b, s in zip(base_lin, sh_lin))
    NPR.apply_toon_shader(mat, base_color=base_lin, shadow_tint=tint,
                          rim_color=NPR.srgb_to_linear(rim), rim_strength=rim_strength,
                          rim_width=rim_width, hatch_amount=0.0, engine="cycles",
                          preserve_texture=False, srgb_inputs=False)
    if fx:
        _post_fx(mat, **fx)
    return mat


def _mat_clock_glass():
    mat = bpy.data.materials.new("MAT_Clock_Glass")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    transp = N.new("ShaderNodeBsdfTransparent")
    transp.inputs["Color"].default_value = (0.86, 0.93, 1.0, 1.0)
    emit = N.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (0.40, 0.56, 0.92, 1.0)
    geom = N.new("ShaderNodeNewGeometry")
    dist = N.new("ShaderNodeVectorMath")
    dist.operation = "DISTANCE"
    dist.inputs[1].default_value = CLOCK_C
    L.new(geom.outputs["Position"], dist.inputs[0])
    mr = N.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = CLOCK_R
    mr.inputs["To Min"].default_value = 1.0
    mr.inputs["To Max"].default_value = 0.55
    mr.clamp = True
    L.new(dist.outputs["Value"], mr.inputs["Value"])
    g = _group_node(nt, "NG_ClockBacklight")
    m1 = N.new("ShaderNodeMath")
    m1.operation = "MULTIPLY"
    L.new(mr.outputs["Result"], m1.inputs[0])
    L.new(g.outputs[0], m1.inputs[1])
    m2 = N.new("ShaderNodeMath")
    m2.operation = "MULTIPLY"
    m2.inputs[1].default_value = 1.55
    L.new(m1.outputs[0], m2.inputs[0])
    L.new(m2.outputs[0], emit.inputs["Strength"])
    mix = N.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 0.22
    L.new(transp.outputs[0], mix.inputs[1])
    L.new(emit.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def _mat_lantern_glass():
    mat = bpy.data.materials.new("MAT_Lantern_Glass")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    transp = N.new("ShaderNodeBsdfTransparent")
    transp.inputs["Color"].default_value = (1.0, 0.95, 0.86, 1.0)
    emit = N.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (1.0, 0.70, 0.30, 1.0)
    g = _group_node(nt, "NG_LanternPower")
    m = N.new("ShaderNodeMath")
    m.operation = "MULTIPLY"
    m.inputs[1].default_value = 2.6
    L.new(g.outputs[0], m.inputs[0])
    L.new(m.outputs[0], emit.inputs["Strength"])
    mix = N.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 0.20
    L.new(transp.outputs[0], mix.inputs[1])
    L.new(emit.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def _mat_flame():
    mat = bpy.data.materials.new("MAT_Lantern_Flame")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    emit = N.new("ShaderNodeEmission")
    lw = N.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.45
    mixc = N.new("ShaderNodeMix")
    mixc.data_type = "RGBA"
    mixc.blend_type = "MIX"
    L.new(lw.outputs["Facing"], mixc.inputs["Factor"])
    mixc.inputs["A"].default_value = (1.0, 0.93, 0.70, 1.0)   # 焰心
    mixc.inputs["B"].default_value = (1.0, 0.56, 0.14, 1.0)   # 焰缘
    L.new(mixc.outputs["Result"], emit.inputs["Color"])
    g = _group_node(nt, "NG_LanternPower")
    m = N.new("ShaderNodeMath")
    m.operation = "MULTIPLY"
    m.inputs[1].default_value = 14.0
    L.new(g.outputs[0], m.inputs[0])
    L.new(m.outputs[0], emit.inputs["Strength"])
    L.new(emit.outputs[0], out.inputs["Surface"])
    return mat


def _mat_emit(name: str, color, strength: float = 1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    emit = N.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*NPR.srgb_to_linear(color), 1.0)
    emit.inputs["Strength"].default_value = strength
    L.new(emit.outputs[0], out.inputs["Surface"])
    return mat


def _build_materials() -> dict:
    _value_group("NG_LanternPower", 1.0)
    _value_group("NG_ClockBacklight", 1.0)
    _value_group("NG_TowerDim", 1.0)
    M = {}
    warm = {"lantern_glow": 1.0, "lantern_radius": 3.4}
    cool = {"window_glow": 0.30}

    # 青铜齿轮 (做旧黄铜 + 冷靛蓝暗部)
    M["bronze"] = _cel("MAT_Gear_Bronze", (0.70, 0.52, 0.28), (0.27, 0.24, 0.40),
                       rim=(1.0, 0.92, 0.72), rim_strength=0.35, rim_width=0.14, fx=dict(warm))
    _base_patina(M["bronze"], (0.44, 0.31, 0.18), scale=3.0, threshold=0.55, amount=0.55,
                 radial=((0.36, 0.24, 0.16), 0.72), rim_light=((0.88, 0.70, 0.40), 0.42))
    M["brass"] = _cel("MAT_Brass_Bushing", PAL["brass_warm"], (0.32, 0.26, 0.42),
                      rim=(1.0, 0.95, 0.80), rim_strength=0.30, rim_width=0.16, fx=dict(warm))
    M["steel"] = _cel("MAT_Steel_Shaft", (0.47, 0.50, 0.57), (0.18, 0.20, 0.33),
                      rim=(0.92, 0.96, 1.0), rim_strength=0.30, rim_width=0.16, fx=dict(warm))
    M["iron"] = _cel("MAT_Iron_Dark", PAL["iron_dark"], (0.10, 0.11, 0.20),
                     rim=(0.80, 0.88, 1.0), rim_strength=0.40, rim_width=0.14, fx=dict(warm))
    _base_patina(M["iron"], (0.17, 0.19, 0.26), scale=9.0, threshold=0.56, amount=0.5,
                 radial=((0.13, 0.15, 0.22), 0.60), rim_light=((0.40, 0.45, 0.56), 0.45))
    M["iron_shard"] = _cel("MAT_Iron_Shard", (0.28, 0.31, 0.39), (0.11, 0.12, 0.22),
                           rim=(0.86, 0.92, 1.0), rim_strength=0.45, rim_width=0.16, fx=dict(warm))
    M["frame"] = _cel("MAT_Iron_Frame", (0.17, 0.19, 0.27), (0.07, 0.08, 0.16),
                      rim=(0.75, 0.84, 1.0), rim_strength=0.25, rim_width=0.14, fx=dict(warm))
    M["rail"] = _cel("MAT_Iron_Railing", (0.19, 0.21, 0.29), (0.08, 0.09, 0.17),
                     rim=(0.80, 0.88, 1.0), rim_strength=0.30, rim_width=0.16,
                     fx=dict(warm, **cool))
    M["crack"] = _mat_emit("MAT_Crack_Ink", (0.03, 0.03, 0.07), 1.0)

    # 木
    M["wood_a"] = _cel("MAT_Wood_Deck_A", PAL["wood_warm"], (0.17, 0.13, 0.23),
                       fx=dict(warm, **cool))
    _base_wood(M["wood_a"], (0.30, 0.20, 0.13))
    M["wood_b"] = _cel("MAT_Wood_Deck_B", (0.38, 0.27, 0.18), (0.15, 0.12, 0.21),
                       fx=dict(warm, **cool))
    _base_wood(M["wood_b"], (0.27, 0.18, 0.12))
    M["wood_c"] = _cel("MAT_Wood_Deck_C", (0.46, 0.33, 0.22), (0.18, 0.14, 0.24),
                       fx=dict(warm, **cool))
    _base_wood(M["wood_c"], (0.33, 0.22, 0.14))
    M["beam"] = _cel("MAT_Wood_Beam", (0.27, 0.19, 0.13), (0.10, 0.09, 0.18),
                     fx=dict(warm, **cool, depth_fade=True))

    # 石
    M["stone"] = _cel("MAT_Stone_Indigo", PAL["stone_indigo"], (0.07, 0.09, 0.18),
                      fx=dict(warm, **cool, depth_fade=True))
    _base_brick(M["stone"], (0.17, 0.22, 0.33), (0.14, 0.18, 0.28), (0.085, 0.11, 0.19))
    M["stone_trim"] = _cel("MAT_Stone_Trim", (0.23, 0.29, 0.41), (0.10, 0.12, 0.23),
                           fx=dict(warm, **cool, depth_fade=True))

    # 钟面
    M["clock_bronze"] = _cel("MAT_Clock_Bronze", (0.62, 0.46, 0.26), (0.24, 0.21, 0.37),
                             rim=(1.0, 0.93, 0.75), rim_strength=0.30, rim_width=0.14)
    _base_patina(M["clock_bronze"], (0.40, 0.29, 0.18), scale=1.6, threshold=0.58, amount=0.45,
                 radial=((0.36, 0.25, 0.16), 0.40))
    M["numeral"] = _cel("MAT_Clock_Numeral", (0.09, 0.10, 0.17), (0.04, 0.05, 0.10))
    M["gold"] = _cel("MAT_Clock_Gold", PAL["heart_gold"], (0.62, 0.36, 0.22),
                     rim=(1.0, 0.97, 0.85), rim_strength=0.45, rim_width=0.16)
    M["hand"] = _cel("MAT_Clock_Hand", (0.12, 0.13, 0.21), (0.05, 0.06, 0.12),
                     rim=(0.82, 0.90, 1.0), rim_strength=0.35, rim_width=0.14)
    M["clock_glass"] = _mat_clock_glass()

    # 道具
    M["lantern_brass"] = _cel("MAT_Lantern_Brass", (0.82, 0.62, 0.30), (0.34, 0.26, 0.40),
                              rim=(1.0, 0.96, 0.82), rim_strength=0.45, rim_width=0.18,
                              fx=dict(lantern_glow=0.55, lantern_radius=1.2))
    M["lantern_glass"] = _mat_lantern_glass()
    M["flame"] = _mat_flame()
    M["oilcan"] = _cel("MAT_OilCan_Brass", (0.74, 0.55, 0.27), (0.30, 0.24, 0.40),
                       rim=(1.0, 0.95, 0.80), rim_strength=0.45, rim_width=0.18,
                       fx=dict(lantern_glow=0.55, lantern_radius=1.2))
    M["wrench"] = _cel("MAT_Wrench_Iron", (0.38, 0.40, 0.47), (0.15, 0.16, 0.27),
                       rim=(0.88, 0.93, 1.0), rim_strength=0.40, rim_width=0.18,
                       fx=dict(lantern_glow=0.55, lantern_radius=1.2))
    return M


def _outline(ob, thickness: float):
    """Inverted-Hull 墨线。

    注意: Cycles 的 AO 节点射线按 "shadow" 可见性求交, 描边外壳会把自己的表面完全遮住,
    导致赛璐璐光照项恒为 0 (整场景落入暗部)。因此关闭该物体的阴影可见性 (纯自发光赛璐璐
    材质对投影无需求), 让 kit 的 AO 缝隙暗部正常生效。
    """
    if thickness > 0.0:
        NPR.apply_inverted_hull_outline([ob], thickness_override=thickness, ink_rgb=PAL["ink_indigo"])
        ob.visible_shadow = False


# ===========================================================================
# 4. 齿轮群 / 崩齿碎片 / 心轴 / 机架
# ===========================================================================
def _build_gears(coll, M, phases):
    gears = {}
    for spec in GEAR_LIST:
        name = spec["name"]
        ph = phases[name]
        hero = name == "Gear_HeroPinion"
        y = spec["y"]
        if hero:
            shaft_y = None                       # 心轴为独立物体 (崩齿后保留)
            mats = [M["iron"], M["brass"], M["steel"], M["crack"]]
            ob = make_gear_object(name, coll, spec["teeth"], spec["module"], spec["thickness"],
                                  mats, hero=True, spokes=5, shaft_y=None, phase=ph["theta0"],
                                  outline=OUTLINE["hero"], cracks=True)
        else:
            if name in ("Gear_Fine_A", "Gear_Fine_B"):
                shaft_y = (1.17 - y, 1.92 - y)   # 贯穿细齿轮机架与同轴巨轮
            elif name == "Gear_Fine_C":
                shaft_y = (1.19 - y, 1.44 - y)
            elif name in ("Gear_Giant_1", "Gear_Giant_L1"):
                shaft_y = None                   # 与同轴细齿轮共用一根轴
            else:
                shaft_y = (1.50 - y, 1.92 - y)
            giant = name.startswith("Gear_Giant")
            mats = [M["bronze"], M["brass"], M["steel"]]
            ob = make_gear_object(name, coll, spec["teeth"], spec["module"], spec["thickness"],
                                  mats, spokes=6 if giant else None, shaft_y=shaft_y,
                                  phase=ph["theta0"],
                                  outline=OUTLINE["giant"] if giant else OUTLINE["fine"])
        ob.location = (spec["x"], y, spec["z"])
        ob["teeth"] = int(spec["teeth"])
        ob["module"] = float(spec["module"])
        ob["pitch_radius"] = float(ph["rp"])
        ob["phase_offset"] = float(ph["theta0"])
        ob["dir"] = float(spec["dir"])
        ob["ratio"] = float(spec["ratio"])
        ob["breakable"] = bool(spec["breakable"])
        gears[name] = ob
    return gears


def _key_visibility(ob, keys):
    for frame, hidden in keys:
        ob.hide_render = hidden
        ob.hide_viewport = hidden
        ob.keyframe_insert("hide_render", frame=frame)
        ob.keyframe_insert("hide_viewport", frame=frame)
    for fc in NPR._iter_fcurves(ob):
        for kp in fc.keyframe_points:
            kp.interpolation = "CONSTANT"


def _build_pinion_shards(coll, M, pinion):
    """14 块可飞溅碎片: 10 颗断齿 + 4 块轮缘残片 (父物体 = 小齿轮, 自动跟随其旋转)。"""
    spec = GEAR_BY_NAME["Gear_HeroPinion"]
    teeth, module, thick = spec["teeth"], spec["module"], spec["thickness"]
    prof = gear_profile(teeth, module)
    per = len(prof) // teeth
    rp, ra, rf = gear_radii(teeth, module)
    rng = random.Random(20240229)
    shards = []
    jobs = [("tooth", k) for k in range(teeth)] + [("rim", i) for i in range(4)]
    for idx, (kind, k) in enumerate(jobs):
        if kind == "tooth":
            c = 2.0 * math.pi * k / teeth
            pts = [(r * math.cos(a), r * math.sin(a)) for a, r in prof[k * per:(k + 1) * per]]
            r_in = rf - rng.uniform(0.010, 0.020)
            half = math.pi / teeth * rng.uniform(0.62, 0.85)
            pts.append((r_in * math.cos(c + half), r_in * math.sin(c + half)))
            pts.append(((r_in - 0.004) * math.cos(c), (r_in - 0.004) * math.sin(c)))
            pts.append((r_in * math.cos(c - half), r_in * math.sin(c - half)))
        else:
            a0 = rng.uniform(0.0, 2.0 * math.pi)
            span = rng.uniform(0.6, 1.1)
            n = 6
            pts = [((rf - 0.0005) * math.cos(a0 + span * i / n),
                    (rf - 0.0005) * math.sin(a0 + span * i / n)) for i in range(n + 1)]
            for i in range(n, -1, -1):
                rr = rf - 0.022 + rng.uniform(-0.006, 0.006)
                aa = a0 + span * i / n + rng.uniform(-0.05, 0.05)
                pts.append((rr * math.cos(aa), rr * math.sin(aa)))
        cx = sum(p[0] for p in pts) / len(pts)
        cz = sum(p[1] for p in pts) / len(pts)
        local = [(p[0] - cx, p[1] - cz) for p in pts]
        mb = MeshBuilder()
        mb.prism_xz(local, -thick * 0.46, thick * 0.46, mat=0)
        ob = mb.to_object("Pinion_Shard_%02d" % idx, coll, [M["iron_shard"]])
        ob.parent = pinion
        ob.location = (cx, 0.0, cz)
        ob["shard_kind"] = kind
        ob["shard_index"] = idx
        _outline(ob, OUTLINE["hero"])
        f_break = FS.BEATS["pinion_shatter"]
        _key_visibility(ob, ((FS.FRAME_START, True), (f_break - 1, True), (f_break, False)))
        shards.append(ob)
    return shards


def _build_hero_shaft(coll, M):
    """露出半截的空心钢心轴 (Act 2 崩齿后裸露, Act 4 金色心脏齿轮套入)。"""
    mb = MeshBuilder()
    mb.cyl(0.024, -0.23, 0.18, segs=24, axis="Y", mat=0, chamfer=0.003, bore=0.013)
    ob = mb.to_object("Hero_Pinion_Shaft", coll, [M["steel"]])
    ob.location = HERO_SOCKET
    _outline(ob, OUTLINE["hero"])
    info = {"outer_radius": 0.024, "bore_radius": 0.013, "y_front": HERO_SOCKET[1] - 0.23,
            "y_back": HERO_SOCKET[1] + 0.18, "socket_xyz": HERO_SOCKET,
            "heart_gear_thickness": GEAR_BY_NAME["Gear_HeroPinion"]["thickness"],
            "heart_gear_teeth": GEAR_BY_NAME["Gear_HeroPinion"]["teeth"],
            "heart_gear_module": GEAR_BY_NAME["Gear_HeroPinion"]["module"],
            "heart_gear_phase_offset": -HERO_PHASE}
    return ob, info


def _build_frames(coll, M, phases):
    """细齿轮机架 (Y=1.40..1.44) 与巨轮立柱 (Y=1.86..1.98) — 全部铁艺, 绝不遮挡钟面。"""
    mb = MeshBuilder()
    y0, y1 = 1.40, 1.44
    pts = {n: (GEAR_BY_NAME[n]["x"], GEAR_BY_NAME[n]["z"])
           for n in ("Gear_HeroPinion", "Gear_Fine_A", "Gear_Fine_B", "Gear_Fine_C")}
    for a, b in (("Gear_Fine_A", "Gear_HeroPinion"), ("Gear_HeroPinion", "Gear_Fine_B"),
                 ("Gear_Fine_B", "Gear_Fine_C")):
        mb.bar_xz(pts[a], pts[b], 0.11, y0, y1, mat=0)
    for n in ("Gear_Fine_A", "Gear_Fine_B", "Gear_Fine_C"):
        p = pts[n]
        mb.bar_xz((p[0], DECK_Z), (p[0], p[1] + 0.06), 0.10, y0, y1, mat=0)
    for n, p in pts.items():
        d = gear_dimensions(GEAR_BY_NAME[n]["teeth"], GEAR_BY_NAME[n]["module"], n == "Gear_HeroPinion")
        mb.cyl(0.052, y0 - 0.015, y1 + 0.015, segs=24, axis="Y", center=(p[0], 0.0, p[1]),
               mat=1, chamfer=0.004, bore=d["shaft_r"] + 0.0008)
    fine = mb.to_object("Frame_Fine_Movement", coll, [M["frame"], M["brass"]])
    _outline(fine, OUTLINE["frame"])

    mb = MeshBuilder()
    for n in ("Gear_Giant_L2", "Gear_Giant_L1", "Gear_Giant_1", "Gear_Giant_2", "Gear_Giant_3"):
        x, z = GEAR_BY_NAME[n]["x"], GEAR_BY_NAME[n]["z"]
        d = gear_dimensions(GEAR_BY_NAME[n]["teeth"], GEAR_BY_NAME[n]["module"])
        mb.box((x - 0.065, 1.86, TOWER_Z0), (x + 0.065, 1.98, z + 0.25), mat=0)
        mb.cyl(0.090, 1.84, 2.00, segs=24, axis="Y", center=(x, 0.0, z), mat=1, chamfer=0.006,
               bore=d["shaft_r"] + 0.001)
    mb.box((-TOWER_X, 1.86, -0.72), (TOWER_X, 1.98, -0.58), mat=0)      # 栈道下方横拉梁
    mb.box((-TOWER_X, 1.86, -3.30), (TOWER_X, 1.98, -3.16), mat=0)
    giant = mb.to_object("Frame_Giant_Posts", coll, [M["frame"], M["brass"]])
    _outline(giant, OUTLINE["frame"])
    return {"fine": fine, "giant": giant}


def _build_decor_gears(coll, M):
    """栈道下方深渊中露出的大齿轮 (纯背景装饰, 不属于 9 颗契约齿轮)。"""
    specs = (
        ("Decor_AbyssGear_01", (-1.55, 2.70, -1.30), 44, 0.056, 0.16, (2.55, 3.38)),
        ("Decor_AbyssGear_02", (1.75, 3.05, -1.95), 30, 0.056, 0.14, (2.95, 3.38)),
        ("Decor_AbyssGear_03", (3.25, 2.70, -0.95), 22, 0.056, 0.14, (2.58, 3.38)),
    )
    out = {}
    for name, loc, teeth, module, thick, shaft_world in specs:
        shaft_y = (shaft_world[0] - loc[1], shaft_world[1] - loc[1])
        ob = make_gear_object(name, coll, teeth, module, thick, [M["bronze"], M["brass"], M["steel"]],
                              spokes=6, shaft_y=shaft_y, phase=0.0, outline=OUTLINE["decor"])
        ob.location = loc
        out[name] = ob
    mb = MeshBuilder()
    for z in (-0.95, -1.30, -1.95):
        mb.box((-TOWER_X, 3.30, z - 0.08), (TOWER_X, 3.46, z + 0.08), mat=0)
    beams = mb.to_object("Tower_Abyss_Beams", coll, [M["frame"]])
    _outline(beams, OUTLINE["frame"])
    return out, beams


# ===========================================================================
# 5. 哥特木石钟楼内景
# ===========================================================================
def _build_walls(coll, M):
    mb = MeshBuilder()
    cx, cz = CLOCK_C[0], CLOCK_C[2]
    x0, x1, z0, z1 = -TOWER_X, TOWER_X, TOWER_Z0, TOWER_Z1
    angles = [2.0 * math.pi * i / 96 for i in range(96)]
    for px, pz in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)):
        angles.append(math.atan2(pz - cz, px - cx) % (2.0 * math.pi))
    angles = sorted(set(round(a, 9) for a in angles))
    outer, inner = [], []
    for a in angles:
        ca, sa = math.cos(a), math.sin(a)
        ts = []
        if ca > 1e-9:
            ts.append((x1 - cx) / ca)
        if ca < -1e-9:
            ts.append((x0 - cx) / ca)
        if sa > 1e-9:
            ts.append((z1 - cz) / sa)
        if sa < -1e-9:
            ts.append((z0 - cz) / sa)
        t = min(ts)
        outer.append((cx + ca * t, cz + sa * t))
        inner.append((cx + ca * CLOCK_R, cz + sa * CLOCK_R))
    mb.ring_profile_xz(outer, inner, WALL_Y, WALL_Y + 0.60, mat=0)          # 北墙 (带圆洞)
    mb.box((TOWER_X, TOWER_Y0, z0), (TOWER_X + 0.6, WALL_Y + 0.6, z1), mat=0)   # 东墙
    mb.box((x0 - 0.6, TOWER_Y0, z0), (x0, WALL_Y + 0.6, z1), mat=0)            # 西墙
    mb.box((x0 - 0.6, TOWER_Y0 - 0.6, z0), (x1 + 0.6, TOWER_Y0, z1), mat=0)    # 南墙 (相机身后)
    mb.box((x0 - 0.6, TOWER_Y0 - 0.6, z1), (x1 + 0.6, WALL_Y + 0.6, z1 + 0.5), mat=0)   # 塔顶
    mb.box((x0 - 0.6, TOWER_Y0 - 0.6, z0 - 0.5), (x1 + 0.6, WALL_Y + 0.6, z0), mat=0)   # 深渊底
    walls = mb.to_object("Tower_Stone_Walls", coll, [M["stone"]])
    _outline(walls, OUTLINE["wall"])

    mb = MeshBuilder()
    mb.ring_xz(CLOCK_R, CLOCK_R + 0.26, WALL_Y - 0.14, WALL_Y, segs=96, mat=0,
               center=(cx, cz))
    trim = mb.to_object("Tower_Clock_Molding", coll, [M["stone_trim"]])
    _outline(trim, 0.010)
    return walls, trim


def _pointed_arch_poly(half_span: float, z0: float, half_w: float, n: int = 16):
    """等边尖拱肋轮廓 (局部 2D: u 横向, z 竖向), 拱脚位于 (±half_span, z0), 拱顶在 u=0。"""
    radius = 2.0 * half_span
    ro, ri = radius + half_w, radius - half_w
    a_out = math.degrees(math.acos(-half_span / ro))     # 外弧在 u=0 处交汇
    a_in = math.degrees(math.acos(-half_span / ri))

    def arc(cu, r, a_from, a_to):
        pts = []
        for i in range(n + 1):
            a = math.radians(a_from + (a_to - a_from) * i / n)
            pts.append((cu + r * math.cos(a), z0 + r * math.sin(a)))
        return pts

    return (arc(half_span, ro, 180.0, a_out) + arc(-half_span, ro, 180.0 - a_out, 0.0)
            + arc(-half_span, ri, 0.0, 180.0 - a_in) + arc(half_span, ri, a_in, 180.0))


def _build_gothic_arch(coll, M):
    """钟面外围的哥特尖拱木梁 (等边尖拱, 距钟心 ≥ 2.69 m, 绝不遮挡钟面)。"""
    mb = MeshBuilder()
    span = 2.80
    z0 = 1.60
    half_w = 0.13
    mb.prism_xz(_pointed_arch_poly(span, z0, half_w, n=22), 3.94, 4.18, mat=0)
    for sx in (-1.0, 1.0):
        mb.box((sx * span - half_w, 3.94, TOWER_Z0), (sx * span + half_w, 4.18, z0), mat=0)
    arch = mb.to_object("Tower_Gothic_Arch", coll, [M["beam"]])
    _outline(arch, OUTLINE["beam"])
    return arch


def _build_blind_arches(coll, M):
    """东西石墙上的哥特盲拱肋 (青石线脚, 仅贴墙凸出 0.10 m, 不遮挡任何视线)。"""
    mb = MeshBuilder()
    half_span, z0, half_w, sill = 1.00, 2.20, 0.09, 0.60
    for sx in (-1.0, 1.0):
        xa, xb = sorted((sx * (TOWER_X - 0.10), sx * TOWER_X))
        for yc in (-1.00, 1.60):
            poly = [(yc + u, z) for u, z in _pointed_arch_poly(half_span, z0, half_w, n=14)]
            mb.prism_yz(poly, xa, xb, mat=0)
            for sy in (-1.0, 1.0):
                ya, yb = sorted((yc + sy * half_span - half_w, yc + sy * half_span + half_w))
                mb.box((xa, ya, sill), (xb, yb, z0), mat=0)
            mb.box((xa, yc - half_span - half_w - 0.06, sill - 0.10),
                   (xb, yc + half_span + half_w + 0.06, sill), mat=0)
    ob = mb.to_object("Tower_Blind_Arches", coll, [M["stone_trim"]])
    _outline(ob, 0.008)
    return ob


def _build_timber_frames(coll, M):
    """三榀深棕木构拱架 (立柱 + 拉梁 + 斜撑 + 中柱), 全部位于相机视野之外或边缘。"""
    mb = MeshBuilder()
    for y in (-2.4, 0.4, 2.8):
        for sx in (-1.0, 1.0):
            xa, xb = sorted((sx * 4.03, sx * 4.37))
            mb.box((xa, y - 0.17, TOWER_Z0), (xb, y + 0.17, 5.20), mat=0)
            mb.bar_xz((sx * 4.03, 3.70), (sx * 2.90, 5.22), 0.22, y - 0.12, y + 0.12, mat=0)
        mb.box((-4.37, y - 0.17, 5.20), (4.37, y + 0.17, 5.56), mat=0)
        mb.box((-0.15, y - 0.13, 5.56), (0.15, y + 0.13, TOWER_Z1), mat=0)
    ob = mb.to_object("Tower_Timber_Frames", coll, [M["beam"]])
    _outline(ob, OUTLINE["beam"])
    return ob


def _build_deck(coll, M):
    """木栈道: 19 块厚木板 (顶面严格 Z=0.0), 齿轮井处断开。"""
    mb = MeshBuilder()
    x0, x1 = DECK_X
    y0, y1 = DECK_Y
    n = 19
    gap = 0.012
    w = (y1 - y0 - (n - 1) * gap) / n
    rng = random.Random(11)
    for i in range(n):
        ya = y0 + i * (w + gap)
        yb = ya + w
        mat = rng.choice((0, 1, 2))
        cuts = sorted({ya, yb} | {v for v in WELL_Y if ya < v < yb})
        for a, b in zip(cuts[:-1], cuts[1:]):
            mid = 0.5 * (a + b)
            if WELL_Y[0] < mid < WELL_Y[1]:
                mb.box((x0, a, -0.07), (WELL_X[0], b, DECK_Z), mat)
                mb.box((WELL_X[1], a, -0.07), (x1, b, DECK_Z), mat)
            else:
                mb.box((x0, a, -0.07), (x1, b, DECK_Z), mat)
    deck = mb.to_object("Tower_Catwalk_Deck", coll, [M["wood_a"], M["wood_b"], M["wood_c"]])
    _outline(deck, OUTLINE["deck"])

    mb = MeshBuilder()
    for x in (-3.3, -2.2, -1.1, 0.0, 1.1, 3.3):
        mb.box((x - 0.06, y0, -0.25), (x + 0.06, y1, -0.07), mat=0)
    mb.box((2.2 - 0.06, y0, -0.25), (2.2 + 0.06, WELL_Y[0] - 0.04, -0.07), mat=0)
    mb.box((x0, y1, -0.28), (x1, y1 + 0.05, -0.002), mat=0)
    for x in (-3.3, 3.3):
        for y in (-2.8, 1.6):
            mb.box((x - 0.09, y - 0.09, TOWER_Z0), (x + 0.09, y + 0.09, -0.25), mat=0)
    support = mb.to_object("Tower_Deck_Support", coll, [M["beam"]])
    _outline(support, 0.006)
    return deck, support


def _build_railing(coll, M):
    mb = MeshBuilder()
    y = RAIL_Y
    x0, x1 = DECK_X
    zc = 0.015
    # 齿轮井铁护沿
    mb.box((WELL_X[0] - 0.02, WELL_Y[0] - 0.04, -0.07), (WELL_X[1] + 0.02, WELL_Y[0], zc), mat=0)
    mb.box((WELL_X[0] - 0.02, WELL_Y[1], -0.07), (WELL_X[1] + 0.02, WELL_Y[1] + 0.02, zc), mat=0)
    mb.box((WELL_X[0] - 0.02, WELL_Y[0], -0.07), (WELL_X[0], WELL_Y[1], zc), mat=0)
    mb.box((WELL_X[1], WELL_Y[0], -0.07), (WELL_X[1] + 0.02, WELL_Y[1], zc), mat=0)
    # 扶手 / 横档
    mb.box((x0, y - 0.035, 0.94), (x1, y + 0.035, 1.00), mat=0)
    mb.box((x0, y - 0.02, 0.10), (WELL_X[0] - 0.02, y + 0.02, 0.14), mat=0)
    mb.box((WELL_X[1] + 0.02, y - 0.02, 0.10), (x1, y + 0.02, 0.14), mat=0)
    mb.box((WELL_X[0] - 0.02, y - 0.02, 0.26), (WELL_X[1] + 0.02, y + 0.02, 0.30), mat=0)
    # 望柱
    newels = (x0 + 0.04, -1.2, WELL_X[0] - 0.02, WELL_X[1] + 0.02, x1 - 0.04)
    for nx in newels:
        mb.box((nx - 0.035, y - 0.035, DECK_Z), (nx + 0.035, y + 0.035, 1.04), mat=0)
        mb.box((nx - 0.048, y - 0.048, 1.04), (nx + 0.048, y + 0.048, 1.075), mat=0)
    # 竖栏杆
    x = x0 + 0.16
    while x < x1 - 0.05:
        if all(abs(x - nx) > 0.06 for nx in newels):
            zb = 0.30 if (WELL_X[0] < x < WELL_X[1]) else 0.14
            mb.box((x - 0.013, y - 0.013, zb), (x + 0.013, y + 0.013, 0.94), mat=0)
        x += 0.24
    rail = mb.to_object("Tower_Railing", coll, [M["rail"]])
    _outline(rail, OUTLINE["rail"])
    return rail


# ===========================================================================
# 6. 巨型透光罗马数字玻璃钟面 (零 FONT: 数字全部为纯 MESH 矩形条)
# ===========================================================================
def roman_strokes(num: int, h: float, w: float):
    """罗马数字 I..XII 的笔画列表 (局部坐标: u 向右, v 向上, 原点在字形中心)。"""
    a = 0.30 * h
    glyphs = []
    for ch in ROMAN[num]:
        glyphs.append((ch, w if ch == "I" else 2.0 * a + w))
    gap = 0.42 * w
    total = sum(g[1] for g in glyphs) + gap * (len(glyphs) - 1)
    x = -total * 0.5
    strokes = []
    for ch, gw in glyphs:
        cx = x + gw * 0.5
        if ch == "I":
            strokes.append(((cx, -h * 0.5), (cx, h * 0.5)))
        elif ch == "V":
            strokes.append(((cx - a, h * 0.5), (cx, -h * 0.5)))
            strokes.append(((cx, -h * 0.5), (cx + a, h * 0.5)))
        else:
            strokes.append(((cx - a, -h * 0.5), (cx + a, h * 0.5)))
            strokes.append(((cx - a, h * 0.5), (cx + a, -h * 0.5)))
        x += gw + gap
    return strokes


def _build_clock_face(coll, M):
    cx, cy, cz = CLOCK_C
    out = {}

    # --- 青铜铁艺: 外框环 / 同心刻度环 / 60 分钟刻度 / 12 根内辐条
    mb = MeshBuilder()
    mb.ring_xz(2.16, 2.30, -0.18, 0.10, segs=96, mat=0)
    mb.ring_xz(1.90, 1.96, -0.10, 0.04, segs=96, mat=0)
    mb.ring_xz(1.40, 1.45, -0.10, 0.04, segs=96, mat=0)
    mb.ring_xz(0.40, 0.45, -0.10, 0.04, segs=48, mat=0)
    for i in range(60):
        a = 2.0 * math.pi * i / 60
        w = 0.050 if i % 5 == 0 else 0.026
        ca, sa = math.cos(a), math.sin(a)
        mb.bar_xz((1.955 * ca, 1.955 * sa), (2.165 * ca, 2.165 * sa), w, -0.08, 0.02, mat=0)
    for i in range(12):
        a = 2.0 * math.pi * (i + 0.5) / 12
        ca, sa = math.cos(a), math.sin(a)
        mb.bar_xz((0.445 * ca, 0.445 * sa), (1.405 * ca, 1.405 * sa), 0.045, -0.08, 0.02, mat=0)
    iron = mb.to_object("Clock_Face_Ironwork", coll, [M["clock_bronze"]])
    iron.location = (cx, cy, cz)
    _outline(iron, OUTLINE["clock"])
    out["ironwork"] = iron

    # --- 12 个罗马数字 (纯 MESH 矩形条, 径向排布, 字顶朝外)
    mb = MeshBuilder()
    h = 0.40
    w = 0.155 * h
    r_num = 1.67
    for i in range(1, 13):
        th = math.radians(30.0 * i)             # 自 12 点方向顺时针
        sx, sz = math.sin(th), math.cos(th)     # 外法向 (字顶方向)
        rx, rz = math.cos(th), -math.sin(th)    # 字形右向
        for (u0, v0), (u1, v1) in roman_strokes(i, h, w):
            p0 = (r_num * sx + u0 * rx + v0 * sx, r_num * sz + u0 * rz + v0 * sz)
            p1 = (r_num * sx + u1 * rx + v1 * sx, r_num * sz + u1 * rz + v1 * sz)
            mb.bar_xz(p0, p1, w, -0.030, -0.015, mat=0)
    numerals = mb.to_object("Clock_Numerals", coll, [M["numeral"]])
    numerals.location = (cx, cy, cz)
    _outline(numerals, OUTLINE["numeral"])
    out["numerals"] = numerals

    # --- 半透明微磨砂玻璃 (清晰透出窗外雨夜城市)
    mb = MeshBuilder()
    mb.cyl(2.295, 0.060, 0.075, segs=96, axis="Y", mat=0)
    glass = mb.to_object("Clock_Face_Glass", coll, [M["clock_glass"]], smooth_angle=None)
    glass.location = (cx, cy, cz)
    out["glass"] = glass

    # --- 中央金色齿轮饰环
    center = make_gear_object("Clock_Center_Gear", coll, 16, 0.0425, 0.05,
                              [M["gold"], M["brass"], M["steel"]], spokes=6,
                              shaft_y=(-0.20, 0.0), shaft_r=0.022, phase=0.0, outline=0.004)
    center.location = (cx, cy - 0.10, cz)
    out["center_gear"] = center

    # --- 哥特雕花时针 / 分针 (物体原点 = 钟心, 绕世界 Y 轴旋转; 正角 = 顺时针)
    def hand(name, length, w_base, w_tip, tail, y0, y1, cap):
        mb2 = MeshBuilder()
        mb2.prism_xz([(-w_base / 2, -tail * 0.2), (w_base / 2, -tail * 0.2),
                      (w_tip / 2, length * 0.78), (-w_tip / 2, length * 0.78)], y0, y1, mat=0)
        c = length * 0.86
        hw = w_base * 1.35
        mb2.prism_xz([(0.0, c - hw * 1.5), (hw, c), (0.0, c + hw * 1.9), (-hw, c)], y0, y1, mat=0)
        mb2.prism_xz([(-w_tip / 2, length * 0.78), (w_tip / 2, length * 0.78),
                      (0.0, length)], y0, y1, mat=0)
        mb2.prism_xz([(-w_base * 0.8, -tail), (w_base * 0.8, -tail),
                      (w_base * 0.45, -tail * 0.15), (-w_base * 0.45, -tail * 0.15)], y0, y1, mat=0)
        if cap:
            mb2.cyl(0.075, y0 - 0.035, y0, segs=24, axis="Y", mat=1, chamfer=0.006)
        ob = mb2.to_object(name, coll, [M["hand"], M["gold"]])
        ob.location = (cx, cy, cz)
        _outline(ob, OUTLINE["hand"])
        return ob

    hour = hand("Clock_Hand_Hour", 1.12, 0.11, 0.05, 0.28, -0.17, -0.14, False)
    minute = hand("Clock_Hand_Min", 1.86, 0.085, 0.034, 0.34, -0.21, -0.18, True)
    hour.rotation_euler = (0.0, math.radians(305.0), 0.0)    # 10:10
    minute.rotation_euler = (0.0, math.radians(60.0), 0.0)
    out["hands"] = {"hour": hour, "minute": minute}
    return out


# ===========================================================================
# 7. 栈道叙事道具 (严格贴 Z=0.0)
# ===========================================================================
def _build_lantern(coll, M):
    mb = MeshBuilder()
    mb.lathe([(0, 0), (0.076, 0), (0.082, 0.006), (0.082, 0.018), (0.074, 0.027), (0, 0.027)],
             segs=28, axis="Z", mat=0)
    mb.lathe([(0, 0.027), (0.064, 0.027), (0.072, 0.036), (0.072, 0.074), (0.058, 0.090),
              (0.032, 0.096), (0, 0.096)], segs=28, axis="Z", mat=0)
    mb.lathe([(0, 0.096), (0.030, 0.096), (0.033, 0.102), (0.033, 0.110), (0.027, 0.114), (0, 0.114)],
             segs=24, axis="Z", mat=0)
    mb.lathe([(0, 0.114), (0.030, 0.114), (0.047, 0.132), (0.058, 0.166), (0.058, 0.200),
              (0.046, 0.238), (0.032, 0.262), (0, 0.262)], segs=28, axis="Z", mat=1)   # 玻璃罩
    mb.lathe([(0, 0.262), (0.036, 0.262), (0.041, 0.269), (0.031, 0.290), (0.017, 0.306), (0, 0.306)],
             segs=24, axis="Z", mat=0)
    mb.lathe([(0, 0.306), (0.011, 0.306), (0.013, 0.316), (0.007, 0.327), (0, 0.327)],
             segs=16, axis="Z", mat=0)
    for sx in (-1.0, 1.0):
        mb.cyl(0.0065, 0.060, 0.276, segs=10, axis="Z", center=(sx * 0.070, 0.0, 0.0), mat=0)
    mb.box((-0.070, -0.006, 0.262), (0.070, 0.006, 0.274), mat=0)
    for z in (0.150, 0.212):
        mb.lathe([(0.0595, z - 0.0025), (0.0635, z - 0.0025), (0.0635, z + 0.0025), (0.0595, z + 0.0025)],
                 segs=28, axis="Z", mat=0, closed=True)
    n = 14
    arc = [(0.082 * math.cos(math.radians(180.0 * i / n)), 0.276 + 0.082 * math.sin(math.radians(180.0 * i / n)))
           for i in range(n + 1)]
    inner = [(0.076 * math.cos(math.radians(180.0 * i / n)), 0.276 + 0.076 * math.sin(math.radians(180.0 * i / n)))
             for i in range(n, -1, -1)]
    mb.prism_xz(arc + inner, -0.003, 0.003, mat=0)                                   # 提梁
    mb.lathe([(0, 0.128), (0.011, 0.136), (0.016, 0.150), (0.013, 0.168), (0.006, 0.188), (0, 0.200)],
             segs=16, axis="Z", mat=2)                                                # 火焰
    ob = mb.to_object("Prop_Lantern", coll, [M["lantern_brass"], M["lantern_glass"], M["flame"]])
    ob.location = LANTERN_POS
    ob.rotation_euler = (0.0, 0.0, math.radians(18.0))
    _outline(ob, OUTLINE["prop"])
    return ob


def _build_oilcan(coll, M):
    mb = MeshBuilder()
    mb.lathe([(0, 0), (0.060, 0), (0.063, 0.004), (0.060, 0.012), (0.043, 0.092), (0.034, 0.106),
              (0.012, 0.112), (0, 0.112)], segs=28, axis="Z", mat=0)
    mb.tube((0.010, 0.0, 0.104), (0.200, 0.0, 0.240), 0.0085, 0.0035, segs=10, mat=0)   # 长嘴
    mb.tube((0.200, 0.0, 0.240), (0.222, 0.0, 0.236), 0.0035, 0.0030, segs=8, mat=0)
    n = 12
    outer = [(-0.040 - 0.052 * math.cos(math.radians(-100 + 200 * i / n)),
              0.060 + 0.042 * math.sin(math.radians(-100 + 200 * i / n))) for i in range(n + 1)]
    inner = [(-0.040 - 0.044 * math.cos(math.radians(-100 + 200 * i / n)),
              0.060 + 0.034 * math.sin(math.radians(-100 + 200 * i / n))) for i in range(n, -1, -1)]
    mb.prism_xz(outer + inner, -0.004, 0.004, mat=0)                                   # D 形提手
    mb.box((-0.020, -0.006, 0.112), (0.012, 0.006, 0.122), mat=0)                      # 压泵
    ob = mb.to_object("Prop_OilCan", coll, [M["oilcan"]])
    ob.location = OILCAN_POS
    ob.rotation_euler = (0.0, 0.0, math.radians(32.0))
    _outline(ob, OUTLINE["prop"])
    return ob


def _build_wrench(coll, M):
    mb = MeshBuilder()
    z0, z1 = 0.0, 0.009
    mb.prism_xy([(-0.105, -0.012), (0.085, -0.0095), (0.085, 0.0095), (-0.105, 0.012)], z0, z1, mat=0)
    c = (0.105, 0.0)
    ro, ri = 0.040, 0.021
    half = math.radians(32.0)
    n = 18
    pts = []
    for i in range(n + 1):
        a = half + (2.0 * math.pi - 2.0 * half) * i / n
        pts.append((c[0] + ro * math.cos(a), c[1] + ro * math.sin(a)))
    for i in range(n, -1, -1):
        a = half + (2.0 * math.pi - 2.0 * half) * i / n
        pts.append((c[0] + ri * math.cos(a), c[1] + ri * math.sin(a)))
    mb.prism_xy(pts, z0, z1, mat=0)                                                    # 开口钳口
    mb.lathe([(0.016, z0), (0.030, z0), (0.030, z1), (0.016, z1)], segs=20, axis="Z",
             center=(-0.125, 0.0, 0.0), mat=0, closed=True)                            # 梅花端
    ob = mb.to_object("Prop_Wrench", coll, [M["wrench"]])
    ob.location = WRENCH_POS
    ob.rotation_euler = (0.0, 0.0, math.radians(28.0))
    _outline(ob, OUTLINE["prop"])
    return ob


def _build_lantern_light(coll):
    ld = bpy.data.lights.new("Lantern_Light", "POINT")
    ld.energy = 28.0
    ld.color = PAL["lantern_amber"]
    ld.shadow_soft_size = 0.035
    ob = bpy.data.objects.new("Lantern_Light", ld)
    coll.objects.link(ob)
    ob.location = LANTERN_FLAME_POS
    return ob


# ===========================================================================
# 8. 主入口
# ===========================================================================
def _ensure_collection(scene, name: str):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        scene.collection.children.link(coll)
    return coll


def _ensure_world(scene):
    if scene.world is None:      # 城市模块会自带动态夜空 World; 此处仅作兜底
        w = bpy.data.worlds.new("ClockTower_Fallback_World")
        w.use_nodes = True
        bg = w.node_tree.nodes.get("Background")
        if bg is not None:
            bg.inputs[0].default_value = (0.012, 0.018, 0.045, 1.0)
            bg.inputs[1].default_value = 1.0
        scene.world = w


def _purge_previous() -> None:
    """幂等重建: 清掉上一次 build 留下的物体 / 网格 / 材质 / 控制节点组。"""
    coll = bpy.data.collections.get("ClockTower_Gears")
    if coll is None:
        return
    for ob in list(coll.objects):
        data = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if data is not None and data.users == 0:
            if isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
            elif isinstance(data, bpy.types.Light):
                bpy.data.lights.remove(data)
    for mat in list(bpy.data.materials):
        if mat.name.startswith("MAT_") and mat.users == 0:
            bpy.data.materials.remove(mat)
    for name in ("NG_LanternPower", "NG_ClockBacklight", "NG_TowerDim"):
        ng = bpy.data.node_groups.get(name)
        if ng is not None and ng.users == 0:
            bpy.data.node_groups.remove(ng)


def build_clocktower_gears(scene) -> dict:
    """构建钟楼内景 + 钟面 + 9 颗精确啮合齿轮 + 叙事道具 (纯 CPU Cycles 友好, 零 Driver / 零 FONT)。"""
    if bpy is None:
        raise RuntimeError("build_clocktower_gears() 必须在 Blender 内运行")
    NPR.configure_anime_color_management(scene, style="vibrant")
    _ensure_world(scene)
    _purge_previous()
    coll = _ensure_collection(scene, "ClockTower_Gears")

    M = _build_materials()
    phases = solve_gear_phases()
    gears = _build_gears(coll, M, phases)
    shards = _build_pinion_shards(coll, M, gears["Gear_HeroPinion"])
    shaft, shaft_info = _build_hero_shaft(coll, M)
    frames = _build_frames(coll, M, phases)
    decor, abyss_beams = _build_decor_gears(coll, M)
    walls, trim = _build_walls(coll, M)
    blind = _build_blind_arches(coll, M)
    arch = _build_gothic_arch(coll, M)
    timbers = _build_timber_frames(coll, M)
    deck, support = _build_deck(coll, M)
    rail = _build_railing(coll, M)
    clock = _build_clock_face(coll, M)
    lantern = _build_lantern(coll, M)
    oilcan = _build_oilcan(coll, M)
    wrench = _build_wrench(coll, M)
    lantern_light = _build_lantern_light(coll)

    scene.cycles.transparent_max_bounces = max(scene.cycles.transparent_max_bounces, 24)

    return {
        "collection": coll,
        "gears": gears,
        "pinion_shards": shards,
        "hero_shaft": shaft,
        "clock_hands": clock["hands"],
        "lantern": lantern,
        "lantern_light": lantern_light,
        "props": {"lantern": lantern, "oilcan": oilcan, "wrench": wrench},
        "nodes": {
            "lantern_power": bpy.data.node_groups["NG_LanternPower"].nodes["value"],
            "clock_backlight": bpy.data.node_groups["NG_ClockBacklight"].nodes["value"],
            "tower_dim": bpy.data.node_groups["NG_TowerDim"].nodes["value"],
        },
        "clock": clock,
        "deck": deck,
        "railing": rail,
        "frames": frames,
        "decor_gears": decor,
        "architecture": {"walls": walls, "molding": trim, "arch": arch, "blind_arches": blind,
                         "timbers": timbers, "support": support, "abyss_beams": abyss_beams},
        "hero_shaft_info": shaft_info,
        "gear_phases": phases,
        "mesh_pairs": MESH_PAIRS,
        "materials": M,
    }


# ===========================================================================
# 9. 自测 (纯 CPU) + 4 宫格 QA 图
# ===========================================================================
def _count_drivers() -> int:
    n = 0
    for name in ("objects", "materials", "node_groups", "scenes", "worlds", "lights", "cameras",
                 "meshes", "collections", "curves", "images", "textures", "actions", "shape_keys",
                 "armatures", "linestyles", "palettes", "particles", "brushes"):
        coll = getattr(bpy.data, name, None)
        if coll is None:
            continue
        for idb in coll:
            ad = getattr(idb, "animation_data", None)
            if ad is not None:
                n += len(ad.drivers)
    return n


def _world_bbox(ob):
    pts = [ob.matrix_world @ v.co for v in ob.data.vertices]
    return (min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts),
            max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))


def _look_at(cam, target):
    d = Vector(target) - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def _qa_placeholder_city(scene):
    """自测专用: 窗外雨夜城市天际线替身 (不属于 build_clocktower_gears 产物)。"""
    coll = bpy.data.collections.new("QA_PlaceholderCity")
    scene.collection.children.link(coll)
    mat = bpy.data.materials.new("QA_Building")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    em = N.new("ShaderNodeEmission")
    br = N.new("ShaderNodeTexBrick")
    br.inputs["Color1"].default_value = (1.0, 0.72, 0.32, 1.0)
    br.inputs["Color2"].default_value = (0.80, 0.50, 0.20, 1.0)
    br.inputs["Mortar"].default_value = (0.010, 0.014, 0.032, 1.0)
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Mortar Size"].default_value = 0.16
    br.inputs["Brick Width"].default_value = 0.9
    br.inputs["Row Height"].default_value = 1.3
    L.new(_world_xz_vector(nt), br.inputs["Vector"])
    L.new(br.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = 2.4
    L.new(em.outputs[0], out.inputs["Surface"])

    sky = bpy.data.materials.new("QA_Sky")
    sky.use_nodes = True
    nt = sky.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    em = N.new("ShaderNodeEmission")
    geom = N.new("ShaderNodeNewGeometry")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(geom.outputs["Position"], sep.inputs[0])
    mr = N.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -6.0
    mr.inputs["From Max"].default_value = 26.0
    mr.clamp = True
    L.new(sep.outputs["Z"], mr.inputs["Value"])
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.045, 0.075, 0.16, 1.0)
    ramp.color_ramp.elements[1].color = (0.008, 0.014, 0.04, 1.0)
    L.new(mr.outputs["Result"], ramp.inputs["Fac"])
    L.new(ramp.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = 1.0
    L.new(em.outputs[0], out.inputs["Surface"])

    rng = random.Random(42)
    mb = MeshBuilder()
    y = 16.0
    while y < 92.0:
        depth = rng.uniform(3.0, 6.0)
        x = -52.0
        while x < 52.0:
            w = rng.uniform(2.6, 6.5)
            top = rng.uniform(-9.0, FS.CITY_CONTRACT["skyline_top_z"])
            mb.box((x, y, FS.CITY_CONTRACT["base_z"]), (x + w, y + depth * 0.9, top), mat=0)
            x += w + rng.uniform(0.2, 1.6)
        y += depth + rng.uniform(1.0, 4.0)
    ob = mb.to_object("QA_City_Proxy", coll, [mat], smooth_angle=None)
    mb = MeshBuilder()
    mb.box((-140.0, 97.0, -40.0), (140.0, 97.5, 80.0), mat=0)
    sky_ob = mb.to_object("QA_Sky_Proxy", coll, [sky], smooth_angle=None)
    return ob, sky_ob


def _render_qa_sheet(scene, res, out_path: str):
    import shutil
    import tempfile
    import numpy as np

    tmp = tempfile.mkdtemp(prefix="tower_qa_")
    try:
        _qa_placeholder_city(scene)
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 16
        scene.cycles.use_denoising = False
        scene.render.resolution_x = 960
        scene.render.resolution_y = 540
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.film_transparent = False
        cam_data = bpy.data.cameras.new("QA_Cam")
        cam = bpy.data.objects.new("QA_Cam", cam_data)
        scene.collection.objects.link(cam)
        scene.camera = cam

        pinion = res["gears"]["Gear_HeroPinion"]
        shards = res["pinion_shards"]
        rest = [(s.location.copy(), s.rotation_euler.copy()) for s in shards]

        def state_normal():
            scene.frame_set(FS.FRAME_START)
            pinion.hide_render = False
            pinion.hide_viewport = False
            for s, (loc, rot) in zip(shards, rest):
                s.location = loc
                s.rotation_euler = rot

        def state_shattered():
            scene.frame_set(FS.BEATS["pinion_shatter"])
            pinion.hide_render = True
            pinion.hide_viewport = True
            rng = random.Random(5)
            for s, (loc, rot) in zip(shards, rest):
                s.location = (loc.x * 2.5 + rng.uniform(-0.02, 0.02),
                              -0.16 - rng.uniform(0.0, 0.16),
                              loc.z * 2.5 + rng.uniform(-0.02, 0.02))
                s.rotation_euler = (rng.uniform(-0.9, 0.9), rng.uniform(-0.9, 0.9), rng.uniform(-0.9, 0.9))

        panels = (
            {"name": "wide_tower", "loc": (-2.15, -3.45, 1.28), "target": (0.45, 4.20, 2.00), "lens": 22.0,
             "state": state_normal},
            {"name": "pinion_mesh_closeup", "loc": (-0.16, -0.60, 1.00), "target": (0.00, 1.28, 0.89),
             "lens": 120.0, "state": state_normal},
            {"name": "shatter_exploded", "loc": (-0.32, -0.60, 1.06), "target": (0.00, 1.15, 0.90),
             "lens": 100.0, "state": state_shattered},
            {"name": "props_closeup", "loc": (0.18, -2.00, 0.62), "target": (0.03, -0.35, 0.11),
             "lens": 35.0, "state": state_normal},
        )
        files = []
        for i, p in enumerate(panels):
            p["state"]()
            cam.location = p["loc"]
            cam_data.lens = p["lens"]
            _look_at(cam, p["target"])
            fp = os.path.join(tmp, "panel_%d.png" % i)
            scene.render.filepath = fp
            bpy.ops.render.render(write_still=True)
            files.append(fp)
            print("  [QA] panel %d (%s) -> %s" % (i, p["name"], fp))
        state_normal()

        W, H = 960, 540
        sheet = np.zeros((H * 2, W * 2, 4), dtype=np.float32)
        sheet[..., 3] = 1.0
        for i, fp in enumerate(files):
            img = bpy.data.images.load(fp)
            px = np.empty(W * H * 4, dtype=np.float32)
            img.pixels.foreach_get(px)
            px = px.reshape(H, W, 4)
            r = 1 - i // 2
            c = i % 2
            sheet[r * H:(r + 1) * H, c * W:(c + 1) * W, :] = px
            bpy.data.images.remove(img)
        sheet[H - 2:H + 2, :, :3] = 0.85
        sheet[:, W - 2:W + 2, :3] = 0.85
        out = bpy.data.images.new("tower_qa_sheet", W * 2, H * 2, alpha=False)
        out.pixels.foreach_set(sheet.ravel())
        out.filepath_raw = out_path
        out.file_format = "PNG"
        out.save()
        bpy.data.images.remove(out)
        print("  [QA] sheet ->", out_path)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def selftest(render: bool = True):
    import py_compile
    import tempfile

    py_compile.compile(os.path.abspath(__file__),
                       cfile=os.path.join(tempfile.gettempdir(), "mod_clocktower_gears.pyc"), doraise=True)
    print("[1/8] py_compile OK")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    res = build_clocktower_gears(scene)
    print("[2/8] build OK: %d objects in %s" % (len(res["collection"].objects), res["collection"].name))

    errors = []

    n_drv = _count_drivers()
    print("[3/8] drivers = %d" % n_drv)
    if n_drv:
        errors.append("存在 %d 个 Driver" % n_drv)

    fonts = [o.name for o in bpy.data.objects if o.type == "FONT"]
    print("[4/8] FONT objects = %d" % len(fonts))
    if fonts:
        errors.append("存在 FONT 物体: %s" % fonts)

    bad = []
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        mw = ob.matrix_world
        for v in ob.data.vertices:
            p = mw @ v.co
            if not all(math.isfinite(c) for c in p):
                bad.append(ob.name)
                break
    print("[5/8] NaN/Inf meshes = %d" % len(bad))
    if bad:
        errors.append("非有限顶点: %s" % bad)

    deck = res["deck"]
    bb = _world_bbox(deck)
    print("[6/8] deck top Z = %.6f  (x %.3f..%.3f, y %.3f..%.3f)" % (bb[5], bb[0], bb[3], bb[1], bb[4]))
    if abs(bb[5] - DECK_Z) > 1e-4:
        errors.append("栈道顶面 Z=%.6f != 0" % bb[5])
    if abs(bb[0] - DECK_X[0]) > 1e-3 or abs(bb[3] - DECK_X[1]) > 1e-3:
        errors.append("栈道 X 范围越界")
    if abs(bb[1] - DECK_Y[0]) > 1e-3 or abs(bb[4] - DECK_Y[1]) > 1e-3:
        errors.append("栈道 Y 范围越界")

    max_err = 0.0
    for spec in GEAR_LIST:
        ob = res["gears"].get(spec["name"])
        if ob is None:
            errors.append("缺少齿轮 %s" % spec["name"])
            continue
        d = (Vector(ob.location) - Vector((spec["x"], spec["y"], spec["z"]))).length
        max_err = max(max_err, d)
        if d >= 1e-3:
            errors.append("%s 位置误差 %.4f m" % (spec["name"], d))
        if int(ob["teeth"]) != spec["teeth"] or abs(float(ob["module"]) - spec["module"]) > 1e-9:
            errors.append("%s 齿数/模数不符" % spec["name"])
    print("[7/8] gears = %d, max position error = %.6f mm" % (len(res["gears"]), max_err * 1000.0))
    if len(res["gears"]) != 9:
        errors.append("齿轮数量 != 9")

    for key, ob in res["props"].items():
        pb = _world_bbox(ob)
        print("      prop %-8s min Z = %.6f  height = %.3f" % (key, pb[2], pb[5] - pb[2]))
        if abs(pb[2] - DECK_Z) > 1e-4:
            errors.append("道具 %s 未贴 Z=0 (min Z=%.6f)" % (key, pb[2]))

    shaft_bb = _world_bbox(res["hero_shaft"])
    if (Vector(res["hero_shaft"].location) - Vector(HERO_SOCKET)).length > 1e-6:
        errors.append("Hero_Pinion_Shaft 位置错误")
    print("      hero shaft bbox Y %.3f..%.3f  (front exposed %.3f m)" %
          (shaft_bb[1], shaft_bb[4], GEAR_BY_NAME["Gear_HeroPinion"]["y"] - 0.055 - shaft_bb[1]))

    shards = res["pinion_shards"]
    scene.frame_set(FS.FRAME_START)
    hidden_ok = all(s.hide_render for s in shards)
    scene.frame_set(FS.BEATS["pinion_shatter"])
    shown_ok = all(not s.hide_render for s in shards)
    scene.frame_set(FS.FRAME_START)
    print("      shards = %d  hidden@f1=%s  visible@f196=%s" % (len(shards), hidden_ok, shown_ok))
    if len(shards) != 14 or not hidden_ok or not shown_ok:
        errors.append("碎片数量/可见性关键帧不符")

    # --- 碎片在 f196 就位时必须严格落在小齿轮齿圈上 (崩碎前与原齿重合)
    scene.frame_set(FS.BEATS["pinion_shatter"])
    bpy.context.view_layer.update()
    hero = res["gears"]["Gear_HeroPinion"]
    d_h = gear_dimensions(GEAR_BY_NAME["Gear_HeroPinion"]["teeth"],
                          GEAR_BY_NAME["Gear_HeroPinion"]["module"], True)
    r_min, r_max = 1e9, 0.0
    for sh in shards:
        for v in sh.data.vertices:
            p = sh.matrix_world @ v.co
            r = math.hypot(p.x - hero.location.x, p.z - hero.location.z)
            r_min, r_max = min(r_min, r), max(r_max, r)
    scene.frame_set(FS.FRAME_START)
    print("      shards in place: radial span %.4f..%.4f m (root %.4f / tip %.4f)" %
          (r_min, r_max, d_h["rf"], d_h["ra"]))
    if r_max > d_h["ra"] + 1e-3 or r_min < d_h["rf"] - 0.035:
        errors.append("碎片未与小齿轮齿圈重合 (%.4f..%.4f)" % (r_min, r_max))

    # --- 镂空辐条校验: 正面 (y=-t/2) 端面面积必须远小于实心圆盘
    for name, ob in res["gears"].items():
        spec = GEAR_BY_NAME[name]
        d = gear_dimensions(spec["teeth"], spec["module"], name == "Gear_HeroPinion")
        front = sum(p.area for p in ob.data.polygons if p.normal.y < -0.99)
        solid = math.pi * d["ra"] ** 2          # 实心圆盘 (齿顶圆) 的正面面积
        if front > 0.80 * solid:
            errors.append("%s 疑似实心圆盘 (正面面积 %.4f / 实心 %.4f)" % (name, front, solid))

    # --- BVH 穿帮检测: 齿轮 vs 栈道 / 栏杆 / 石墙 / 机架 / 心轴
    def _tree(ob, only_mat=None, skip_mat=None):
        from mathutils.bvhtree import BVHTree
        mw = ob.matrix_world
        polys = [tuple(p.vertices) for p in ob.data.polygons
                 if (only_mat is None or p.material_index == only_mat)
                 and (skip_mat is None or p.material_index != skip_mat)]
        return BVHTree.FromPolygons([mw @ v.co for v in ob.data.vertices], polys, epsilon=0.0)

    statics = {"deck": res["deck"], "railing": res["railing"], "walls": res["architecture"]["walls"],
               "timbers": res["architecture"]["timbers"], "arch": res["architecture"]["arch"]}
    trees = {k: _tree(v) for k, v in statics.items()}
    frames = {"frame_fine": res["frames"]["fine"], "frame_giant": res["frames"]["giant"]}
    frame_body = {k: _tree(v, skip_mat=1) for k, v in frames.items()}      # 机架本体 (不含轴承座)
    frame_boss = {k: _tree(v, only_mat=1) for k, v in frames.items()}      # 青铜轴承座 (带孔)
    hits = []
    for name, ob in res["gears"].items():
        t_all = _tree(ob)
        t_body = _tree(ob, skip_mat=2)                                     # 齿轮本体 (不含钢轴)
        t_shaft = _tree(ob, only_mat=2)
        for k, st in trees.items():
            n = len(t_all.overlap(st))
            if n:
                hits.append("%s x %s (%d)" % (name, k, n))
        for k in frames:
            n = len(t_body.overlap(frame_body[k]))
            if n:
                hits.append("%s body x %s (%d)" % (name, k, n))
            n = len(t_shaft.overlap(frame_boss[k]))                         # 钢轴必须从轴承孔穿过
            if n:
                hits.append("%s shaft x %s boss (%d)" % (name, k, n))
    n_shaft = len(_tree(hero).overlap(_tree(res["hero_shaft"])))
    if n_shaft:
        hits.append("Gear_HeroPinion x Hero_Pinion_Shaft (%d)" % n_shaft)
    print("      BVH interpenetration: %s" % (hits if hits else "none"))
    if hits:
        errors.append("几何穿帮: %s" % hits)

    for key in ("hour", "minute"):
        hnd = res["clock_hands"][key]
        if (Vector(hnd.location) - Vector(CLOCK_C)).length > 1e-6:
            errors.append("钟针 %s 原点不在钟心" % key)
    if res["lantern_light"] is None or res["lantern_light"].data.type != "POINT":
        errors.append("缺少提灯点光源")

    steps = [2.0 * math.pi / 10.0 * i / 12.0 for i in range(12)]
    reports = verify_meshing(hero_angles=(0.0,), phases=res["gear_phases"])
    sweep = verify_meshing(hero_angles=steps, phases=res["gear_phases"])
    for rep, sw in zip(reports, sweep):
        print("      mesh %-34s pen=%d  gap=%.3f mm | sweep(%d steps) pen=%d gap=%.3f mm" %
              (rep["pair"], rep["penetrations"], rep["min_gap_mm"], sw["steps"], sw["penetrations"],
               sw["min_gap_mm"]))
        if rep["penetrations"] or sw["penetrations"]:
            errors.append("啮合穿模: %s" % rep["pair"])

    if render:
        out_path = os.path.join(FS.OUT_DIR, "tower_qa_sheet.png")
        os.makedirs(FS.OUT_DIR, exist_ok=True)
        _render_qa_sheet(scene, res, out_path)
        print("[8/8] QA sheet rendered")
    else:
        print("[8/8] QA render skipped (--no-render)")

    if errors:
        print("SELFTEST FAILED:")
        for e in errors:
            print("   -", e)
        raise SystemExit(1)
    print("SELFTEST PASS: mod_clocktower_gears.py verified on Blender", bpy.app.version_string)


if __name__ == "__main__":
    selftest(render="--no-render" not in sys.argv)
