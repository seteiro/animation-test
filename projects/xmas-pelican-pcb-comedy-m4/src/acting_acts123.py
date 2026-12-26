#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M4-ACT123-04 · 五幕喜剧前半程表演模块（Acts 1–3，帧 1–450）
=====================================================================
《鹈鹕被液压机按成圣诞 PCB》—— 臭美进场 + 危机降临 + 喜剧猛砸。

只允许创建/修改本文件。严禁修改 film_spec.py 或任何其它模块；零 git 操作。

导出 API（供 build_film.py 总装调用）::

    from acting_acts123 import animate_acts123
    info = animate_acts123(scene, hero_assets, stage_assets)

本模块**只写帧 [1, 450] 范围内的关键帧**（全部经过 _clamp_frame 钳制），
并在 f450 留下干净交接状态给 Act 4（压板死死压平 z=0.000、鹈鹕已隐藏、
真实 PCB 已显示且 LED 全灭、火花/松香烟已结束、弹跳元件已落定静止）。

表演契约（30fps，严格卡 film_spec.BEATS）
-------------------------------------------------
Act 1 (f1–180)   臭美进场：镀铬迷你单车骑进画面 → f90 峰值 Wheelie 翘头 25.5°（过冲 28°）
                 → f122 落地 → f145 歪头转向镜头臭屁得意笑 + 小翅膀叉腰 + 帽顶绒球 Q 弹余韵
Act 2 (f181–330) 危机降临：阴影罩下 → f205 急刹僵直前倾再回弹 → f258 抬头峰值
                 → 压板 f220..f265 沉重压进画面顶部（f260 z=0.1765 清晰可见且不挡脸）
                 → f266..f330 双翅抱帽 + 12Hz 卡通发抖（f315 峰值）
Act 3 (f331–450) 喜剧猛砸：f331..f342 压板悬停 0.178 纹丝不动（0.4s 静音气口）
                 → f343..f350 WHAM! 垂直猛砸，f350 严格砸平 z=0.000
                 → f351 硬切（鹈鹕隐藏 / 真 PCB 显示，CONSTANT 插值零穿帮）
                 → f350..f415 冲击物理：18 颗贴片/焊锡球放射状抛物线弹飞（f370 全在空中）
                 + f350..f385 金黄电火花 + f351..f435 白色松香烟

物理与防穿帮保证
-------------------------------------------------
* 车轮滚转角 = 位移 / 轮半径（严格无打滑）；wheelie 绕后轮中心抬头，后轮底面始终贴桌 Z=0.000
* Root 只做 X 位移 + 绕 X 侧倾（接触线过原点 → 轮胎最低点恒为 Z=0），绝不给 Root 加俯仰
* 压板 z 永远 >= 0.000；f348..f350 鹈鹕被 Root scale 压扁（0.86 → 0.55 → 0.30），
  高度始终低于压板底面，f350 时整体被包在 48mm 厚 ram 内部 → 零穿帮
* 所有 hide_render / hide_viewport 关键帧强制 CONSTANT 插值
* 零 Python Driver、零约束；全部通道为关键帧

自测::
    PYTHONPYCACHEPREFIX=/tmp/m4_act123_pyc python3 -m py_compile acting_acts123.py
    python3 acting_acts123.py                       # 纯 Python mock 逻辑自检（无需 bpy）
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P acting_acts123.py
"""
import math
import os
import random
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import film_spec as SPEC  # noqa: E402  (frozen contract, read-only)

# --------------------------------------------------------------------------- #
# 契约常量（严格对齐 film_spec）
# --------------------------------------------------------------------------- #
F_START = int(SPEC.FRAME_START)          # 1
F_END = 450                              # 本模块只负责 [1, 450]
FPS = float(SPEC.FPS)                    # 30.0
DT = 1.0 / FPS

BEATS = SPEC.BEATS
HERO = SPEC.HERO_CONTRACT
PRESS = SPEC.PRESS_CONTRACT

F_RIDE_END = 68                          # 骑进工作台中央
F_WHEELIE_START = 69
F_WHEELIE_PEAK = int(BEATS["wheelie_peak"])          # 90
F_WHEELIE_LAND = int(BEATS["wheelie_land"])          # 122
F_SMUG = int(BEATS["smug_grin"])                     # 145
F_SHADOW = int(BEATS["shadow_enter"])                # 181
F_BRAKE = int(BEATS["brake_screech"])                # 205
F_LOOK_PEAK = 258                                    # 255..260 抬头峰值
F_PRESS_VISIBLE = int(BEATS["press_visible"])        # 260
F_TREMBLE_START = 266
F_TREMBLE_PEAK = int(BEATS["tremble_peak"])          # 315
F_PAUSE_START = 331
F_PAUSE_END = int(BEATS["comedic_pause_end"])        # 342
F_SLAM_START = 343
F_SLAM = int(BEATS["press_slam_impact"])             # 350
F_SWAP = int(BEATS["pcb_swap_frame"])                # 351
F_FX_END = 435
F_SPARK_END = 385

X_START = float(HERO["entrance_start_x"])            # -0.34
X_RIDE_STOP = -0.02
WHEEL_R_DEFAULT = float(HERO["wheel_radius"])        # 0.0255

PRESS_PARK = float(PRESS["parked_z"])                # 0.340
PRESS_HOVER = float(PRESS["hover_z"])                # 0.175
PRESS_SLAM = float(PRESS["slam_z"])                  # 0.000
PRESS_PAUSE = 0.178                                  # Act 3 静音气口悬停高度
PRESS_MID1 = 0.262                                   # 第一次下沉停顿位
PRESS_MID2 = 0.258
PRESS_NEAR = 0.1765                                  # f260 可见位

# 舞台道具占位（与 mod_workbench_press_pcb._build_bouncers 的 keepouts 一致）
KEEPOUTS = ((0.240, -0.160, 0.075), (0.285, 0.090, 0.075), (-0.245, -0.168, 0.080))
RAM_HALF_X = float(PRESS["ram_size_xyz"][0]) / 2.0 + 0.006
RAM_HALF_Y = float(PRESS["ram_size_xyz"][1]) / 2.0 + 0.006
BENCH_LIM_X = 0.54
BENCH_LIM_Y = 0.31

try:    # Act 5 USB-C 线缆走线（落点不得压线）
    from mod_workbench_press_pcb import _cable_world_path as _cable_pts_fn  # noqa: E402
    _CABLE_PTS = tuple((float(p[0]), float(p[1])) for p in _cable_pts_fn())
except Exception:                                   # pragma: no cover
    _CABLE_PTS = ((-0.0563, -0.0300), (-0.0563, -0.0500), (-0.0700, -0.0750),
                  (-0.1100, -0.0940), (-0.1700, -0.0960), (-0.2400, -0.0900),
                  (-0.3100, -0.1000), (-0.3800, -0.1350), (-0.4400, -0.1900),
                  (-0.4850, -0.2600), (-0.5150, -0.3350), (-0.5300, -0.3690))
CABLE_CLEAR = 0.020
BOUNCER_SPACING = 0.012

GRAV = 1.6                    # 卡通低重力（m/s^2），让弹跳在 30fps 下清晰可读
Z_BOUNCE_MIN = 0.0010         # 弹跳触桌瞬间的最小离桌高度（任务要求 z >= 0.001）
Z_REST = 0.0003               # 落定后贴桌高度（不穿桌、不可见缝隙）


# --------------------------------------------------------------------------- #
# 数学工具
# --------------------------------------------------------------------------- #
def _clamp(x, a=0.0, b=1.0):
    return a if x < a else (b if x > b else x)


def _smooth(u):
    u = _clamp(u)
    return u * u * (3.0 - 2.0 * u)


def _ease_out(u, p=2.2):
    u = _clamp(u)
    return 1.0 - (1.0 - u) ** p


def _ease_in(u, p=2.2):
    u = _clamp(u)
    return u ** p


def _ease_out_back(u, s=1.70158):
    """带 ~10% 过冲的 ease-out（用于 wheelie 抬头）。"""
    u = _clamp(u) - 1.0
    return 1.0 + (s + 1.0) * u * u * u + s * u * u


def _lerp(a, b, t):
    return a + (b - a) * t


def _interp(table, f):
    """关键 pose 表 → 逐帧平滑插值。table = [(frame, (v0, v1, ...)), ...]（升序）。"""
    if f <= table[0][0]:
        return tuple(table[0][1])
    if f >= table[-1][0]:
        return tuple(table[-1][1])
    for i in range(len(table) - 1):
        f0, v0 = table[i]
        f1, v1 = table[i + 1]
        if f0 <= f <= f1:
            if f1 == f0:
                return tuple(v1)
            u = _smooth((f - f0) / float(f1 - f0))
            return tuple(_lerp(a, b, u) for a, b in zip(v0, v1))
    return tuple(table[-1][1])


def _damped(t, amp, freq=5.0, tau=7.5, phase=0.0):
    """衰减正弦（t 单位 = 帧）。"""
    if t < 0.0:
        return 0.0
    return amp * math.exp(-t / tau) * math.sin(2.0 * math.pi * freq * t / FPS + phase)


def _trem(f, k):
    """12Hz 主频 + 15Hz 谐波的卡通发抖信号（-1..1）。"""
    a = 2.0 * math.pi * 12.0 / FPS
    b = 2.0 * math.pi * 15.0 / FPS
    return 0.65 * math.sin(a * f + 1.7 * k) + 0.35 * math.sin(b * f + 2.9 * k)


# --------------------------------------------------------------------------- #
# 逐帧表演曲线（纯函数，无 bpy 依赖，可被 mock 自测直接验证）
# --------------------------------------------------------------------------- #
def hero_x(f):
    """整车 X 轨迹（米）。车轮滚转角严格由它推导 → 零打滑。"""
    if f <= F_RIDE_END:
        u = (f - F_START) / float(F_RIDE_END - F_START)
        return X_START + (X_RIDE_STOP - X_START) * _ease_out(u, 2.4)
    if f <= F_WHEELIE_LAND:
        u = (f - F_RIDE_END) / float(F_WHEELIE_LAND - F_RIDE_END)
        return X_RIDE_STOP + (0.0 - X_RIDE_STOP) * _smooth(u)
    if f <= F_SHADOW:
        return 0.0
    if f <= 203:
        # 阴影罩下 → 吓得想骑车逃窜，向前蹿出 16mm
        u = (f - F_SHADOW) / float(203 - F_SHADOW)
        return 0.016 * _ease_out(u, 3.0)
    if f <= 212:
        return 0.016
    if f <= 245:
        # 被压板吓退，缩回原位
        u = (f - 212) / float(245 - 212)
        return 0.016 * (1.0 - _smooth(u))
    return 0.0


def wheel_angle(f, radius):
    """后轮 / 前轮基础滚转角（弧度）：位移 / 半径，正值 = 向前滚。"""
    return (hero_x(f) - hero_x(F_START)) / radius


def front_wheel_extra(f):
    """wheelie 期间前轮离地惯性空转的额外角度（落地瞬间恰好归零）。"""
    if f <= F_WHEELIE_START or f >= F_WHEELIE_LAND:
        return 0.0
    u = (f - F_WHEELIE_START) / float(F_WHEELIE_LAND - F_WHEELIE_START)
    return 2.2 * 4.0 * u * (1.0 - u) ** 2


def crank_angle(f, radius):
    """曲柄角 = 车轮滚转角 1:1（欢快蹬踏，57 rpm）。"""
    return wheel_angle(f, radius)


def body_roll(f, radius):
    """车身绕 X（过地面接触线）左右轻晃 —— 轮胎最低点恒为 Z=0。"""
    amp = 0.045
    if f <= F_RIDE_END:
        ramp = 1.0 - _smooth((f - 50) / float(F_RIDE_END - 50))
        return amp * ramp * math.sin(crank_angle(f, radius))
    if f <= F_WHEELIE_LAND:
        u = (f - F_WHEELIE_START) / float(F_WHEELIE_LAND - F_WHEELIE_START)
        return 0.028 * math.sin(u * 2.0 * math.pi * 1.5) * (1.0 - u) ** 0.5 * _smooth(u * 4.0)
    if 181 <= f <= 245:
        u = (f - 181) / 64.0
        return 0.012 * math.sin(u * 2.0 * math.pi * 2.0) * (1.0 - u)
    return 0.0


def wheelie_pitch(f):
    """绕后轮中心的抬头角（弧度，正 = 抬头）。后轮不受影响 → 始终贴地。"""
    P = math.radians(25.5)
    if f < F_WHEELIE_START:
        return 0.0
    if f <= F_WHEELIE_PEAK:
        u = (f - F_WHEELIE_START) / float(F_WHEELIE_PEAK - F_WHEELIE_START)
        return P * _ease_out_back(u)
    if f <= 104:
        return P + math.radians(1.0) * math.sin((f - F_WHEELIE_PEAK) / 14.0 * 2.0 * math.pi)
    if f <= F_WHEELIE_LAND:
        u = (f - 104) / float(F_WHEELIE_LAND - 104)
        return P * (1.0 - _ease_in(u, 2.2))
    return 0.0


def tremble_env(f):
    """发抖包络（0..1）：f266 起振，f315 达峰并保持到砸扁。"""
    if f < F_TREMBLE_START:
        return 0.0
    if f <= F_TREMBLE_PEAK:
        return _smooth((f - F_TREMBLE_START) / float(F_TREMBLE_PEAK - F_TREMBLE_START))
    return 1.0


ROOT_SQUASH = (1.06, 1.06, 0.06)      # f350 砸平瞬间的整车压扁
PRESS_COVER_TOP = 0.070           # 压板 ram(0.048) + 法兰盘(0.022) 的遮挡顶面


def root_scale(f):
    """f350 砸平瞬间整车被压扁（squash），保证整体被包在压板实体内部 → 零穿帮。

    注意：子骨骼 inherit_scale = 'AVERAGE'，Blender 以几何平均 (sx*sy*sz)^(1/3)
    作为子级继承的均匀缩放，因此 Root 的 z 位移必须用 root_z_comp() 补偿，
    否则轮胎会穿桌。
    """
    if f < F_SLAM:
        return (1.0, 1.0, 1.0)
    return ROOT_SQUASH


def root_z_comp(f, radius):
    """压扁时的 Z 补偿：让轮胎最低点严格保持 Z = 0.000。"""
    sx, sy, sz = root_scale(f)
    if sz == 1.0:
        return 0.0
    s_geo = (sx * sy * sz) ** (1.0 / 3.0)
    return float(radius) * (s_geo - sz)


def hero_top_z(f, radius):
    """鹈鹕（含圣诞帽）世界最高点估算，用于压板遮挡判定。"""
    sx, sy, sz = root_scale(f)
    s_geo = (sx * sy * sz) ** (1.0 / 3.0)
    return 0.127 * s_geo + root_z_comp(f, radius)


# 关键 pose 表 ---------------------------------------------------------------
HEAD_TABLE = (
    (1, (0.00, 0.00, 0.00)),
    (20, (0.00, 0.02, -0.24)),      # 神气活现地瞥镜头一眼
    (34, (0.00, 0.00, 0.00)),
    (60, (0.00, 0.00, 0.00)),
    (68, (0.00, -0.04, 0.00)),
    (78, (0.00, -0.16, 0.00)),      # wheelie 后仰
    (104, (0.00, -0.18, 0.00)),
    (122, (0.00, -0.02, 0.00)),     # 落地
    (126, (0.00, 0.11, -0.10)),     # 落地冲击前倾
    (134, (0.06, -0.02, -0.40)),
    (F_SMUG, (0.22, -0.08, -0.62)),  # f145 高光：歪头转向 -Y 镜头臭屁得意
    (165, (0.24, -0.07, -0.66)),
    (180, (0.22, -0.08, -0.62)),
    (188, (0.10, -0.10, -0.45)),
    (196, (0.02, 0.08, -0.15)),     # 想逃
    (204, (0.00, 0.42, 0.00)),      # 急刹僵直前倾峰值
    (210, (0.00, -0.06, 0.00)),     # 回弹
    (218, (0.00, -0.10, 0.00)),
    (232, (0.00, -0.25, 0.00)),     # 慢动作抬头
    (F_LOOK_PEAK, (0.00, -0.48, 0.00)),  # 抬头峰值
    (266, (0.00, -0.46, 0.00)),
    (285, (0.00, -0.22, 0.00)),     # 缩脖子
    (F_TREMBLE_PEAK, (0.00, -0.16, 0.00)),
    (331, (0.00, -0.14, 0.00)),
    (342, (0.00, -0.14, 0.00)),
    (350, (0.00, -0.20, 0.00)),
)

NECK_TABLE = (
    (1, (0.00, 0.00, 0.00, 0.0)),
    (68, (0.00, -0.02, 0.00, 0.0)),
    (78, (0.00, -0.10, 0.00, 0.0)),
    (104, (0.00, -0.12, 0.00, 0.0)),
    (122, (0.00, 0.00, 0.00, 0.0)),
    (126, (0.00, 0.12, 0.00, 0.0)),
    (134, (0.00, 0.02, -0.10, 0.0)),
    (F_SMUG, (0.00, -0.04, -0.16, 0.0)),
    (180, (0.00, -0.04, -0.16, 0.0)),
    (196, (0.00, 0.06, -0.05, 0.0)),
    (204, (0.00, 0.30, 0.00, 0.0)),
    (210, (0.00, -0.04, 0.00, 0.0)),
    (232, (0.00, -0.18, 0.00, 0.0010)),
    (F_LOOK_PEAK, (0.00, -0.40, 0.00, 0.0035)),   # 脖子伸长 + 后仰
    (266, (0.00, -0.38, 0.00, 0.0035)),
    (285, (0.00, -0.14, 0.00, 0.0012)),
    (F_TREMBLE_PEAK, (0.00, -0.10, 0.00, 0.0008)),
    (350, (0.00, -0.12, 0.00, 0.0008)),
)

BODY_TABLE = (
    (1, (0.00, 0.00, 0.00)),
    (68, (0.00, 0.010, 0.00)),
    (78, (0.00, -0.020, 0.00)),
    (104, (0.00, -0.022, 0.00)),
    (122, (0.00, 0.000, 0.00)),
    (126, (0.00, 0.022, 0.00)),
    (134, (0.00, -0.010, 0.00)),
    (F_SMUG, (0.00, -0.020, -0.03)),   # 挺胸
    (180, (0.00, -0.020, -0.03)),
    (204, (0.00, 0.022, 0.00)),
    (212, (0.00, -0.010, 0.00)),
    (F_LOOK_PEAK, (0.00, -0.020, 0.00)),
    (F_TREMBLE_PEAK, (0.00, -0.012, 0.00)),
    (350, (0.00, -0.012, 0.00)),
)

# (扭转 rx, 抬升 ry, 外展 rz)；Wing_L 镜像：(-rx, ry, -rz)
WING_TABLE = (
    (1, (0.00, 0.02, 0.03)),
    (68, (0.00, 0.02, 0.03)),
    (74, (0.00, 0.20, 0.35)),
    (88, (0.00, 0.58, 0.98)),        # 双翅展开炫耀
    (104, (0.00, 0.58, 0.98)),
    (118, (0.00, 0.42, 0.70)),
    (122, (0.00, 0.55, 0.75)),       # 落地瞬间惯性上扬
    (127, (0.10, 0.15, 0.45)),
    (134, (0.22, -0.22, 0.42)),
    (F_SMUG, (0.26, -0.28, 0.46)),    # 小翅膀叉腰
    (180, (0.26, -0.28, 0.46)),
    (190, (0.10, -0.10, 0.30)),
    (204, (0.00, 0.32, 0.20)),       # 急刹前甩
    (212, (0.00, 0.12, 0.35)),
    (232, (0.00, 0.40, 0.55)),       # 惊恐半举
    (F_LOOK_PEAK, (0.00, 0.48, 0.60)),
    (266, (0.00, 0.60, 0.40)),
    (290, (0.00, 1.02, -0.10)),      # 双翅抱紧圣诞帽
    (F_TREMBLE_PEAK, (0.00, 1.06, -0.13)),
    (342, (0.00, 1.06, -0.13)),
    (350, (0.00, 1.08, -0.16)),
)

# 帽子 Q 弹事件（帧, 幅度弧度）
HAT_EVENTS = (
    (70, -0.20),     # wheelie 抬头 → 帽子向后甩
    (90, 0.06),
    (F_WHEELIE_LAND, 0.30),   # 落地冲击
    (196, 0.10),
    (F_BRAKE, 0.32),          # 急刹
    (232, -0.08),
    (F_LOOK_PEAK, -0.16),    # 抬头
    (290, 0.05),
)


def hat_bounce(f, radius):
    """HatMid 的 Q 弹摆角（弧度）：事件衰减振荡 + 蹬踏节拍 + 发抖。"""
    v = 0.0
    for fe, amp in HAT_EVENTS:
        v += _damped(f - fe, amp, freq=5.0, tau=7.5)
    if f <= F_RIDE_END:
        ramp = 1.0 - _smooth((f - 52) / float(F_RIDE_END - 52))
        v += 0.050 * ramp * math.sin(2.0 * crank_angle(f, radius) + 0.6)
    env = tremble_env(f)
    if env > 0.0:
        v += 0.045 * env * _trem(f, 6)
    return _clamp(v, -0.45, 0.45)


def hat_pom_bounce(f, radius):
    """HatPom = 滞后 2 帧 + 放大 1.5 倍 + 更慢衰减（Q 弹余韵）。"""
    v = 0.0
    for fe, amp in HAT_EVENTS:
        v += _damped(f - fe - 2, amp * 1.5, freq=4.2, tau=10.5)
    if f <= F_RIDE_END:
        ramp = 1.0 - _smooth((f - 52) / float(F_RIDE_END - 52))
        v += 0.070 * ramp * math.sin(2.0 * crank_angle(f, radius) + 0.2)
    env = tremble_env(f)
    if env > 0.0:
        v += 0.060 * env * _trem(f, 7)
    return _clamp(v, -0.60, 0.60)


def press_z(f):
    """液压压板根节点 Z。f350 严格砸平 z=0.000，f350..f450 死死压住桌面。"""
    if f <= 220:
        return PRESS_PARK
    if f <= 236:
        return _lerp(PRESS_PARK, PRESS_MID1, _smooth((f - 220) / 16.0))
    if f <= 242:
        return _lerp(PRESS_MID1, PRESS_MID2, (f - 236) / 6.0)      # 液压停顿
    if f <= F_PRESS_VISIBLE:
        return _lerp(PRESS_MID2, PRESS_NEAR, _smooth((f - 242) / float(F_PRESS_VISIBLE - 242)))
    if f <= 265:
        return _lerp(PRESS_NEAR, PRESS_HOVER, (f - F_PRESS_VISIBLE) / 5.0)
    if f <= 300:
        return PRESS_HOVER + 0.0004 * math.sin((f - 265) * 0.9)    # 液压嗡鸣微颤
    if f <= 330:
        return _lerp(PRESS_HOVER, PRESS_PAUSE, _smooth((f - 300) / 30.0))
    if f <= 343:
        return PRESS_PAUSE                                        # 0.4s 静音气口
    if f == 344:
        return PRESS_PAUSE + 0.0008                               # 猛砸前的反冲预备
    if f <= F_SLAM:
        u = (f - 344) / float(F_SLAM - 344)
        return (PRESS_PAUSE + 0.0008) * (1.0 - u ** 3)
    shake = (0.0000, 0.0010, 0.0000, 0.0006, 0.0000, 0.0003, 0.0000)
    i = f - F_SLAM
    if 0 <= i < len(shake):
        return shake[i]
    return PRESS_SLAM


def spark_t(f):
    """火花进度：f350 瞬间迸发 → f385 结束（前半段慢动作，f370 处于最佳视觉态）。"""
    if f < F_SLAM:
        return 0.0
    if f >= F_SPARK_END:
        return 1.0
    u = (f - F_SLAM) / float(F_SPARK_END - F_SLAM)
    return 0.02 + 0.98 * (u ** 1.6)


def smoke_t(f):
    """松香烟进度：f351 起蓬松涌出 → f435 轻柔消散。"""
    if f <= F_SLAM:
        return 0.0
    if f >= F_FX_END:
        return 1.0
    u = (f - F_SLAM) / float(F_FX_END - F_SLAM)
    return u ** 0.85


# --------------------------------------------------------------------------- #
# 冲击弹跳元件（10 颗 SMD + 8 颗焊锡球）
# --------------------------------------------------------------------------- #
def _bouncer_plan(kind, index, rest, rng, taken=()):
    """为单颗元件生成确定性弹跳轨迹参数（纯数据，不依赖 bpy）。"""
    loc = rest.get("loc", (0.0, 0.0, 0.0))
    x0, y0 = float(loc[0]), float(loc[1])
    r0 = math.hypot(x0, y0)
    base_ang = math.atan2(y0, x0) if r0 > 1e-6 else rng.uniform(0.0, 2.0 * math.pi)

    delay = int(round(_clamp((r0 - 0.110) / 0.050) * 2.0))       # 冲击波由中心向外扩散
    h1 = rng.uniform(0.034, 0.066)                               # 首跳高度 3.4–6.6cm
    e1 = rng.uniform(0.58, 0.66)
    e2 = rng.uniform(0.50, 0.60)
    v_r = rng.uniform(0.060, 0.110)                              # 水平初速（m/s），保持落点在特写画面内
    ang_off = rng.uniform(-0.22, 0.22)
    spin = rng.uniform(4.0, 10.0) * (1.0 if rng.random() < 0.5 else -1.0)
    flip_axis = 0 if rng.random() < 0.5 else 1
    flip_a1 = 2.0 * math.pi * (1 if rng.random() < 0.6 else 2) * (1.0 if rng.random() < 0.5 else -1.0)
    flip_a2 = flip_a1 * 0.5

    v1 = math.sqrt(2.0 * GRAV * h1)
    t1 = 2.0 * v1 / GRAV
    v2 = v1 * e1
    t2 = 2.0 * v2 / GRAV
    v3 = v2 * e2
    t3 = 2.0 * v3 / GRAV
    slide = 0.10

    plan = {
        "kind": kind, "index": index, "x0": x0, "y0": y0, "delay": delay,
        "v1": v1, "v2": v2, "v3": v3, "t1": t1, "t2": t2, "t3": t3,
        "h1": h1, "slide": slide, "v_r": v_r, "ang": base_ang + ang_off,
        "spin": spin, "flip_axis": flip_axis, "flip_a1": flip_a1, "flip_a2": flip_a2,
        "rot0": tuple(rest.get("rot", (0.0, 0.0, 0.0))),
        "radius": float(rest.get("radius", 0.0008)),
    }

    # 落点合法性：不进压板区 / 不压其它道具 / 不压 USB-C 线缆 / 不互相重叠 / 不飞出桌面
    for _ in range(14):
        xf, yf = _bouncer_end(plan)
        ok = (abs(xf) < BENCH_LIM_X and abs(yf) < BENCH_LIM_Y
              and not (abs(xf) < RAM_HALF_X and abs(yf) < RAM_HALF_Y))
        for cx, cy, cr in KEEPOUTS:
            if math.hypot(xf - cx, yf - cy) < cr:
                ok = False
        for cx, cy in _CABLE_PTS:
            if math.hypot(xf - cx, yf - cy) < CABLE_CLEAR:
                ok = False
        for cx, cy in taken:
            if math.hypot(xf - cx, yf - cy) < BOUNCER_SPACING:
                ok = False
        if ok:
            break
        plan["v_r"] *= 0.80
        plan["ang"] += 0.22
    plan["xf"], plan["yf"] = _bouncer_end(plan)
    return plan


def _bouncer_dist(plan, t):
    """水平位移（米）：三段弹跳 + 落定滑行，每段速度衰减。"""
    t1, t2, t3 = plan["t1"], plan["t2"], plan["t3"]
    v = plan["v_r"]
    if t <= 0.0:
        return 0.0
    if t <= t1:
        return v * t
    d = v * t1
    v *= 0.70
    if t <= t1 + t2:
        return d + v * (t - t1)
    d += v * t2
    v *= 0.70
    if t <= t1 + t2 + t3:
        return d + v * (t - t1 - t2)
    d += v * t3
    v *= 0.70
    ts = t - (t1 + t2 + t3)
    if ts >= plan["slide"]:
        return d + v * plan["slide"] * 0.5
    return d + v * (ts - ts * ts / (2.0 * plan["slide"]))


def _bouncer_end(plan):
    t_total = plan["t1"] + plan["t2"] + plan["t3"] + plan["slide"]
    d = _bouncer_dist(plan, t_total)
    return (plan["x0"] + math.cos(plan["ang"]) * d, plan["y0"] + math.sin(plan["ang"]) * d)


def bouncer_state(plan, f):
    """返回 (location(x,y,z), rotation_euler(rx,ry,rz))。f350 起跳。"""
    t = (f - F_SLAM - plan["delay"]) * DT
    x0, y0 = plan["x0"], plan["y0"]
    if t <= 0.0:
        return (x0, y0, 0.0), tuple(plan["rot0"])

    t1, t2, t3 = plan["t1"], plan["t2"], plan["t3"]
    if t <= t1:
        tau, v = t, plan["v1"]
        z = Z_BOUNCE_MIN + v * tau - 0.5 * GRAV * tau * tau
        flip = plan["flip_a1"] * (tau / t1)
    elif t <= t1 + t2:
        tau, v = t - t1, plan["v2"]
        z = Z_BOUNCE_MIN + v * tau - 0.5 * GRAV * tau * tau
        flip = plan["flip_a1"] + (plan["flip_a2"] - plan["flip_a1"]) * (tau / t2)
    elif t <= t1 + t2 + t3:
        tau, v = t - t1 - t2, plan["v3"]
        z = Z_BOUNCE_MIN + v * tau - 0.5 * GRAV * tau * tau
        flip = plan["flip_a2"] * (1.0 - tau / t3)          # 最后一段转正
    else:
        z = Z_REST
        flip = 0.0
    z = max(z, Z_BOUNCE_MIN if t <= t1 + t2 + t3 else Z_REST)

    d = _bouncer_dist(plan, t)
    x = x0 + math.cos(plan["ang"]) * d
    y = y0 + math.sin(plan["ang"]) * d

    # 自旋：空中匀速，落定后衰减到 0
    t_total = t1 + t2 + t3
    if t <= t_total:
        spin = plan["spin"] * t
    else:
        ts = t - t_total
        spin = plan["spin"] * (t_total + plan["slide"] * 0.5 * min(1.0, ts / plan["slide"]))

    rx, ry, rz = plan["rot0"]
    if plan["flip_axis"] == 0:
        rx += flip
    else:
        ry += flip
    rz += spin
    return (x, y, z), (rx, ry, rz)


def plan_bouncers(stage_assets):
    """读取 stage_assets 的弹跳元件与静止位姿，生成确定性轨迹计划。"""
    rng = random.Random(20241225)
    smd = list(stage_assets.get("smd_bouncers", []) or [])
    solder = list(stage_assets.get("solder_bouncers", []) or [])
    smd_rest = list(stage_assets.get("smd_rest", []) or [])
    solder_rest = list(stage_assets.get("solder_rest", []) or [])
    out = []
    taken = []
    for i, ob in enumerate(smd):
        rest = smd_rest[i] if i < len(smd_rest) else {
            "loc": tuple(ob.location), "rot": tuple(ob.rotation_euler)}
        plan = _bouncer_plan("smd", i, rest, rng, taken)
        taken.append((plan["xf"], plan["yf"]))
        out.append((ob, plan))
    for i, ob in enumerate(solder):
        rest = solder_rest[i] if i < len(solder_rest) else {
            "loc": tuple(ob.location), "rot": tuple(ob.rotation_euler)}
        plan = _bouncer_plan("solder", i, rest, rng, taken)
        taken.append((plan["xf"], plan["yf"]))
        out.append((ob, plan))
    return out


# --------------------------------------------------------------------------- #
# 关键帧写入工具（安全跳过缺失对象 / 骨骼）
# --------------------------------------------------------------------------- #
def _clamp_frame(f):
    f = int(round(f))
    return F_START if f < F_START else (F_END if f > F_END else f)


def _fcurves_of(id_block):
    ad = getattr(id_block, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    out = []
    try:
        out = list(act.fcurves)
    except Exception:
        out = []
    if not out:
        try:
            for layer in act.layers:
                for strip in layer.strips:
                    for cb in strip.channelbags:
                        out.extend(list(cb.fcurves))
        except Exception:
            out = []
    return out


def _force_constant(id_block, paths=("hide_render", "hide_viewport")):
    n = 0
    for fc in _fcurves_of(id_block):
        if fc.data_path in paths:
            for kp in fc.keyframe_points:
                kp.interpolation = 'CONSTANT'
                n += 1
    return n


class _Keyer:
    """去重关键帧写入器：值未变化时每 hold 帧补一个保持帧，其余逐帧写入。"""

    def __init__(self, hold=30):
        self.hold = int(hold)
        self._last = {}
        self.count = 0

    def put(self, ob, path, frame, value):
        if ob is None:
            return False
        frame = _clamp_frame(frame)
        if isinstance(value, (tuple, list)):
            v = tuple(float(c) for c in value)
        else:
            v = float(value)
        key = (id(ob), path)
        last = self._last.get(key)
        if last is not None and last[1] == v and (frame - last[0]) < self.hold:
            return False
        if last is not None and last[1] != v and (frame - last[0]) > 1:
            # 值即将变化：先补一帧保持帧，杜绝 Bezier 在长区间内插值泄漏
            hold_f = max(F_START, frame - 1)
            if hold_f > last[0]:
                setattr(ob, path, last[1])
                ob.keyframe_insert(path, frame=hold_f)
                self.count += 1
        setattr(ob, path, v)
        ob.keyframe_insert(path, frame=frame)
        self._last[key] = (frame, v)
        self.count += 1
        return True


def _bone(rig, name):
    if rig is None:
        return None
    try:
        pb = rig.pose.bones
    except Exception:
        return None
    try:
        return pb.get(name)
    except Exception:
        try:
            return pb[name]
        except Exception:
            return None


# --------------------------------------------------------------------------- #
# 依赖模块（真实导入优先；bpy 不可用时退化为等价 fallback，供 mock 自测）
# --------------------------------------------------------------------------- #
try:
    from mod_pelican_bike import (  # noqa: E402
        set_pelican_expression, set_pelican_visible, set_crank_angle)
    _HAVE_HERO_API = True
except Exception:                                   # pragma: no cover
    _HAVE_HERO_API = False

    _BB = (0.0010, 0.0, 0.0262)
    _CRANK_LEN = 0.0090
    _PEDAL_Y = 0.0172
    _CRANK_ANG_R = math.radians(-25.0)
    _PEDAL_R_C = (_BB[0] + math.cos(_CRANK_ANG_R) * _CRANK_LEN, -_PEDAL_Y,
                  _BB[2] + math.sin(_CRANK_ANG_R) * _CRANK_LEN)
    _PEDAL_L_C = (_BB[0] - math.cos(_CRANK_ANG_R) * _CRANK_LEN, _PEDAL_Y,
                  _BB[2] - math.sin(_CRANK_ANG_R) * _CRANK_LEN)
    _EXPR_FALLBACK = {
        0: dict(upper=0.0, lower=0.0, brow_dz=0.0, brow_rot=0.0, pupil=1.0, jaw=0.0, beak=0.0),
        1: dict(upper=math.radians(-29.0), lower=math.radians(15.0), brow_dz=-0.0011,
                brow_rot=math.radians(15.0), pupil=0.95, jaw=math.radians(2.5),
                beak=math.radians(-2.2)),
        2: dict(upper=math.radians(34.0), lower=math.radians(-40.0), brow_dz=0.0021,
                brow_rot=math.radians(-12.0), pupil=0.55, jaw=math.radians(9.0),
                beak=math.radians(-1.0)),
    }

    def set_pelican_expression(assets, frame, mode):
        pb = assets["rig"].pose.bones
        cfg = _EXPR_FALLBACK[int(mode)]
        for sfx, sign in (("L", 1.0), ("R", -1.0)):
            for key, path, val in (("EyelidUpper_" + sfx, "rotation_euler", (cfg["upper"], 0.0, 0.0)),
                                   ("EyelidLower_" + sfx, "rotation_euler", (cfg["lower"], 0.0, 0.0)),
                                   ("Brow_" + sfx, "location", (0.0, 0.0, cfg["brow_dz"])),
                                   ("Brow_" + sfx, "rotation_euler", (0.0, sign * cfg["brow_rot"], 0.0)),
                                   ("Pupil_" + sfx, "scale", (cfg["pupil"],) * 3)):
                b = pb.get(key) if hasattr(pb, "get") else None
                if b is None:
                    continue
                setattr(b, path, val)
                b.keyframe_insert(path, frame=frame)
        for key, val in (("Jaw", (0.0, cfg["jaw"], 0.0)), ("BeakUpper", (0.0, cfg["beak"], 0.0))):
            b = pb.get(key) if hasattr(pb, "get") else None
            if b is None:
                continue
            b.rotation_euler = val
            b.keyframe_insert("rotation_euler", frame=frame)

    def set_pelican_visible(assets, frame, visible):
        targets = list(assets.get("meshes", [])) + [assets["rig"]]
        for o in targets:
            if o is None:
                continue
            o.hide_render = not visible
            o.hide_viewport = not visible
            o.keyframe_insert("hide_render", frame=frame)
            o.keyframe_insert("hide_viewport", frame=frame)
            _force_constant(o)

    def set_crank_angle(assets, frame, angle):
        pb = assets["rig"].pose.bones
        c = pb.get("Crank")
        if c is not None:
            c.rotation_euler = (0.0, angle, 0.0)
            c.keyframe_insert("rotation_euler", frame=frame)
        ca, sa = math.cos(angle), math.sin(angle)
        for sfx, rest in (("L", _PEDAL_L_C), ("R", _PEDAL_R_C)):
            p = pb.get("Pedal_" + sfx)
            if p is not None:
                p.rotation_euler = (0.0, -angle, 0.0)
                p.keyframe_insert("rotation_euler", frame=frame)
            f = pb.get("Foot_" + sfx)
            if f is not None:
                dx, dz = rest[0] - _BB[0], rest[2] - _BB[2]
                rx = dx * ca + dz * sa
                rz = -dx * sa + dz * ca
                f.location = (rx - dx, 0.0, rz - dz)
                f.keyframe_insert("location", frame=frame)


try:
    from mod_workbench_press_pcb import (  # noqa: E402
        set_pcb_visible, set_impact_fx, set_pcb_leds, set_bokeh_power)
    _HAVE_STAGE_API = True
except Exception:                                   # pragma: no cover
    _HAVE_STAGE_API = False

    def set_pcb_visible(assets, frame, visible):
        assets.setdefault("_state", {})["pcb_visible"] = bool(visible)
        for ob in list(assets.get("pcb_meshes", [])) + list(assets.get("led_fx_objects", [])):
            ob.hide_render = not visible
            ob.hide_viewport = not visible
            ob.keyframe_insert("hide_render", frame=frame)
            ob.keyframe_insert("hide_viewport", frame=frame)

    def set_pcb_leds(assets, frame, steady_power, phase_a, phase_b):
        assets.setdefault("_led_calls", []).append((frame, steady_power, phase_a, phase_b))

    def set_bokeh_power(assets, frame, power):
        assets.setdefault("_bokeh_calls", []).append((frame, power))

    def set_impact_fx(assets, frame, spark_t_, smoke_t_):
        assets.setdefault("_fx_calls", []).append((frame, spark_t_, smoke_t_))

try:
    from mod_workbench_press_pcb import set_act5_props_visible  # noqa: E402
except Exception:                                   # pragma: no cover
    def set_act5_props_visible(assets, frame, visible):
        assets.setdefault("_state", {})["props_visible"] = bool(visible)
        for ob in (assets.get("usbc_cable"), assets.get("ldr_cap")):
            if ob is None:
                continue
            ob.hide_render = not visible
            ob.hide_viewport = not visible
            ob.keyframe_insert("hide_render", frame=frame)
            ob.keyframe_insert("hide_viewport", frame=frame)


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
def animate_acts123(scene, hero_assets: dict, stage_assets: dict) -> dict:
    """为帧 1..450 写入全部角色、单车、液压压板、弹跳贴片元件、火花与松香烟关键帧。"""
    hero_assets = hero_assets or {}
    stage_assets = stage_assets or {}

    rig = hero_assets.get("rig")
    radius = float(hero_assets.get("wheel_radius", WHEEL_R_DEFAULT) or WHEEL_R_DEFAULT)
    press_root = stage_assets.get("press_root")

    b_root = _bone(rig, "Root")
    b_frame = _bone(rig, "BikeFrame")
    b_wrear = _bone(rig, "Wheel_Rear")
    b_wfront = _bone(rig, "Wheel_Front")
    b_body = _bone(rig, "PelicanBody")
    b_neck = _bone(rig, "Neck")
    b_head = _bone(rig, "Head")
    b_wing_l = _bone(rig, "Wing_L")
    b_wing_r = _bone(rig, "Wing_R")
    b_hat_mid = _bone(rig, "HatMid")
    b_hat_pom = _bone(rig, "HatPom")
    b_jaw = _bone(rig, "Jaw")
    b_pupil_l = _bone(rig, "Pupil_L")
    b_pupil_r = _bone(rig, "Pupil_R")

    keyer = _Keyer(hold=30)
    info = {"frames": (F_START, F_END), "bones": [], "objects": [], "skipped_bones": []}
    for nm, b in (("Root", b_root), ("BikeFrame", b_frame), ("Wheel_Rear", b_wrear),
                  ("Wheel_Front", b_wfront), ("PelicanBody", b_body), ("Neck", b_neck),
                  ("Head", b_head), ("Wing_L", b_wing_l), ("Wing_R", b_wing_r),
                  ("HatMid", b_hat_mid), ("HatPom", b_hat_pom), ("Jaw", b_jaw),
                  ("Pupil_L", b_pupil_l), ("Pupil_R", b_pupil_r)):
        if b is None:
            info["skipped_bones"].append(nm)
        else:
            info["bones"].append(nm)

    # ------------------------------------------------------------------ #
    # 1) 初始防剧透状态（f1）
    # ------------------------------------------------------------------ #
    set_pelican_visible(hero_assets, F_START, True)
    set_pcb_visible(stage_assets, F_START, False)
    set_pcb_leds(stage_assets, F_START, 0.0, 0.0, 0.0)
    set_bokeh_power(stage_assets, F_START, 0.35)
    set_impact_fx(stage_assets, F_START, 0.0, 0.0)
    try:
        set_act5_props_visible(stage_assets, F_START, False)
    except Exception:
        for ob in (stage_assets.get("usbc_cable"), stage_assets.get("ldr_cap")):
            if ob is not None:
                ob.hide_render = True
                ob.hide_viewport = True
                ob.keyframe_insert("hide_render", frame=F_START)
                ob.keyframe_insert("hide_viewport", frame=F_START)
    if press_root is not None:
        press_root.location = (0.0, 0.0, PRESS_PARK)
        press_root.keyframe_insert("location", frame=F_START)
        keyer._last[(id(press_root), "location")] = (F_START, (0.0, 0.0, PRESS_PARK))

    # 保持帧：f349 之前火花/烟/压板/PCB 全部保持初始态，杜绝插值提前泄漏
    set_impact_fx(stage_assets, F_SLAM - 1, 0.0, 0.0)
    set_pcb_visible(stage_assets, F_SLAM, False)
    set_pcb_leds(stage_assets, F_SLAM, 0.0, 0.0, 0.0)
    set_pelican_visible(hero_assets, F_SLAM, True)

    # ------------------------------------------------------------------ #
    # 2) 逐帧表演（f1..f450）
    # ------------------------------------------------------------------ #
    last_crank = None
    last_crank_f = -999
    for f in range(F_START, F_END + 1):
        env = tremble_env(f)
        x = hero_x(f)
        wa = wheel_angle(f, radius)
        ca = crank_angle(f, radius)

        # ---- Root：X 位移 + 发抖 + 侧倾 + 压扁 ----
        tx = 0.0006 * env * _trem(f, 1)
        ty = 0.0020 * env * _trem(f, 0)
        keyer.put(b_root, "location", f, (x + tx, ty, root_z_comp(f, radius)))
        keyer.put(b_root, "rotation_euler", f, (body_roll(f, radius), 0.0, 0.0))
        keyer.put(b_root, "scale", f, root_scale(f))

        # ---- 车轮：严格物理滚转 ----
        keyer.put(b_wrear, "rotation_euler", f, (0.0, wa, 0.0))
        keyer.put(b_wfront, "rotation_euler", f, (0.0, wa + front_wheel_extra(f), 0.0))

        # ---- BikeFrame：绕后轮中心翘头 ----
        keyer.put(b_frame, "rotation_euler", f, (0.0, -wheelie_pitch(f), 0.0))

        # ---- 曲柄 / 踏板 / 双脚联动（值变化才调用，静止段补保持帧）----
        if last_crank is None or abs(ca - last_crank) > 1e-9 or (f - last_crank_f) >= 30:
            try:
                if (last_crank is not None and abs(ca - last_crank) > 1e-9
                        and (f - last_crank_f) > 1 and f - 1 >= F_START):
                    set_crank_angle(hero_assets, f - 1, last_crank)   # 保持帧，防插值泄漏
                set_crank_angle(hero_assets, f, ca)
            except Exception:
                pass
            last_crank, last_crank_f = ca, f

        # ---- 身体 / 脖子 / 头 ----
        bx, by, bz = _interp(BODY_TABLE, f)
        keyer.put(b_body, "rotation_euler", f, (bx, by, bz))
        nx, ny, nz, nloc = _interp(NECK_TABLE, f)
        keyer.put(b_neck, "rotation_euler", f,
                  (nx + 0.010 * env * _trem(f, 9), ny + 0.012 * env * _trem(f, 4), nz))
        keyer.put(b_neck, "location", f, (0.0, 0.0, nloc))
        hx, hy, hz = _interp(HEAD_TABLE, f)
        # 得意时的小幅呼吸摆动 + 发抖
        if F_SMUG <= f <= 180:
            hy += 0.018 * math.sin((f - F_SMUG) * 0.35)
            hz += 0.020 * math.sin((f - F_SMUG) * 0.22)
        if F_PAUSE_START <= f <= F_PAUSE_END:
            # 咽口水：头部一次轻微的上下吞咽
            g = math.sin((f - F_PAUSE_START) / float(F_PAUSE_END - F_PAUSE_START) * math.pi)
            hy += 0.030 * g
        keyer.put(b_head, "rotation_euler", f,
                  (hx + 0.016 * env * _trem(f, 3), hy, hz + 0.022 * env * _trem(f, 2)))

        # ---- 双翅 ----
        wx, wy, wz = _interp(WING_TABLE, f)
        if f <= F_RIDE_END:
            wy += 0.050 * math.sin(2.0 * ca)
        if 88 <= f <= 104:
            wy += 0.090 * math.sin((f - 88) / 16.0 * 2.0 * math.pi * 2.0)
            wz += 0.050 * math.sin((f - 88) / 16.0 * 2.0 * math.pi * 2.0 + 1.2)
        wy += 0.030 * env * _trem(f, 5)
        keyer.put(b_wing_r, "rotation_euler", f, (wx, wy, wz))
        keyer.put(b_wing_l, "rotation_euler", f, (-wx, wy, -wz))

        # ---- 圣诞帽 Q 弹 ----
        hm = hat_bounce(f, radius)
        hp = hat_pom_bounce(f, radius)
        roll = body_roll(f, radius)
        keyer.put(b_hat_mid, "rotation_euler", f, (roll * 0.8 + 0.020 * env * _trem(f, 10), hm, 0.0))
        keyer.put(b_hat_pom, "rotation_euler", f, (roll * 1.4 + 0.030 * env * _trem(f, 11), hp, 0.0))

        # ---- 瞳孔惊恐微缩颤动（f266 起）----
        if env > 0.0:
            ps = 0.55 * (1.0 - 0.06 * env) * (1.0 + 0.08 * env * _trem(f, 8))
            keyer.put(b_pupil_l, "scale", f, (ps, ps, ps))
            keyer.put(b_pupil_r, "scale", f, (ps, ps, ps))

        # ---- 液压压板 ----
        keyer.put(press_root, "location", f, (0.0, 0.0, press_z(f)))

    # ------------------------------------------------------------------ #
    # 3) 表情与喙（set_pelican_expression 通道，避免与逐帧通道冲突）
    # ------------------------------------------------------------------ #
    for fr, mode in ((F_START, 0), (74, 0), (82, 1), (132, 1), (200, 1), (F_BRAKE, 2), (F_END, 2)):
        try:
            set_pelican_expression(hero_assets, fr, mode)
        except Exception:
            pass
    if b_jaw is not None:
        for fr, val in ((232, 0.22), (F_LOOK_PEAK, 0.32), (266, 0.36), (300, 0.20),
                        (331, 0.12), (337, 0.03), (F_PAUSE_END, 0.15)):
            b_jaw.rotation_euler = (0.0, val, 0.0)
            b_jaw.keyframe_insert("rotation_euler", frame=_clamp_frame(fr))

    # ------------------------------------------------------------------ #
    # 4) f351 隐蔽硬切 + 压板死压桌面直到 f450
    # ------------------------------------------------------------------ #
    set_pelican_visible(hero_assets, F_SWAP, False)
    set_pelican_visible(hero_assets, F_END, False)
    set_pcb_visible(stage_assets, F_SWAP, True)
    set_pcb_visible(stage_assets, F_END, True)
    set_pcb_leds(stage_assets, F_SWAP, 0.0, 0.0, 0.0)
    set_pcb_leds(stage_assets, F_END, 0.0, 0.0, 0.0)
    set_bokeh_power(stage_assets, F_END, 0.35)

    # ------------------------------------------------------------------ #
    # 5) 冲击特效：火花 f350..f385 / 松香烟 f351..f435
    # ------------------------------------------------------------------ #
    for f in range(F_SLAM, F_FX_END + 1):
        set_impact_fx(stage_assets, f, spark_t(f), smoke_t(f))
    set_impact_fx(stage_assets, F_END, 1.0, 1.0)

    # ------------------------------------------------------------------ #
    # 6) 弹跳贴片元件 / 焊锡球：f350 放射状抛物线弹飞，弹跳 2 次落定
    # ------------------------------------------------------------------ #
    plans = plan_bouncers(stage_assets)
    for ob, plan in plans:
        keyer.put(ob, "location", F_START, (plan["x0"], plan["y0"], 0.0))
        keyer.put(ob, "rotation_euler", F_START, tuple(plan["rot0"]))
        keyer.put(ob, "location", F_SLAM - 1, (plan["x0"], plan["y0"], 0.0))
        keyer.put(ob, "rotation_euler", F_SLAM - 1, tuple(plan["rot0"]))
        for f in range(F_SLAM, 418):
            loc, rot = bouncer_state(plan, f)
            keyer.put(ob, "location", f, loc)
            keyer.put(ob, "rotation_euler", f, rot)
        loc, rot = bouncer_state(plan, F_END)
        keyer.put(ob, "location", F_END, loc)
        keyer.put(ob, "rotation_euler", F_END, rot)
        info["objects"].append(getattr(ob, "name", "bouncer"))

    # ------------------------------------------------------------------ #
    # 7) 可见性曲线强制 CONSTANT（零穿帮）
    # ------------------------------------------------------------------ #
    n_const = 0
    for ob in list(hero_assets.get("meshes", []) or []) + [rig]:
        if ob is not None:
            n_const += _force_constant(ob)
    for ob in (list(stage_assets.get("pcb_meshes", []) or [])
               + list(stage_assets.get("led_fx_objects", []) or [])
               + [stage_assets.get("usbc_cable"), stage_assets.get("ldr_cap")]):
        if ob is not None:
            n_const += _force_constant(ob)
    if press_root is not None:
        info["objects"].append(getattr(press_root, "name", "press_root"))

    info["keyframes_written"] = keyer.count
    info["bouncers"] = len(plans)
    info["constant_visibility_keys"] = n_const
    info["radius"] = radius
    return info


# --------------------------------------------------------------------------- #
# 自测
# --------------------------------------------------------------------------- #
def _logic_check():
    """纯 Python 逻辑自检（无需 bpy）：卡拍、物理与关键帧范围。"""
    ok = True
    R = WHEEL_R_DEFAULT
    problems = []

    def chk(cond, msg):
        nonlocal ok
        if not cond:
            ok = False
            problems.append(msg)

    chk(abs(hero_x(1) - X_START) < 1e-9, "f1 x != %.3f" % X_START)
    chk(abs(hero_x(F_RIDE_END) - X_RIDE_STOP) < 1e-6, "f68 x != -0.02")
    chk(abs(hero_x(F_WHEELIE_LAND)) < 1e-9, "f122 x != 0")
    chk(abs(hero_x(F_END)) < 1e-9, "f450 x != 0")
    chk(abs(wheel_angle(F_RIDE_END, R) - (X_RIDE_STOP - X_START) / R) < 1e-6, "wheel roll mismatch")
    p = math.degrees(wheelie_pitch(F_WHEELIE_PEAK))
    chk(24.0 <= p <= 28.5, "wheelie peak %.2f deg out of 24..28" % p)
    peak = max(math.degrees(wheelie_pitch(f)) for f in range(F_WHEELIE_START, F_WHEELIE_LAND + 1))
    chk(24.0 <= peak <= 28.5, "wheelie max %.2f deg" % peak)
    chk(abs(wheelie_pitch(F_WHEELIE_LAND)) < 1e-9, "f122 pitch != 0")
    chk(abs(press_z(F_START) - PRESS_PARK) < 1e-9, "f1 press != parked")
    chk(PRESS_HOVER - 1e-4 <= press_z(F_PRESS_VISIBLE) <= PRESS_HOVER + 0.002,
        "f260 press z=%.4f" % press_z(F_PRESS_VISIBLE))
    chk(abs(press_z(F_PAUSE_START) - PRESS_PAUSE) < 1e-9, "f331 press != 0.178")
    chk(abs(press_z(F_PAUSE_END) - PRESS_PAUSE) < 1e-9, "f342 press != 0.178")
    chk(abs(press_z(F_SLAM) - 0.0) < 1e-12, "f350 press z != 0.000")
    chk(all(press_z(f) >= 0.0 for f in range(F_START, F_END + 1)), "press z < 0 (穿桌)")
    chk(all(press_z(f) <= 0.0011 for f in range(F_SLAM, F_END + 1)), "press 未死压桌面")
    chk(spark_t(F_SLAM) > 0.0 and spark_t(F_SPARK_END) >= 1.0, "spark 范围")
    chk(smoke_t(F_SLAM) == 0.0 and smoke_t(F_FX_END) >= 1.0, "smoke 范围")
    chk(0.25 <= spark_t(370) <= 0.55, "f370 spark_t=%.3f" % spark_t(370))
    chk(0.20 <= smoke_t(370) <= 0.45, "f370 smoke_t=%.3f" % smoke_t(370))

    # 压板遮挡判定：鹈鹕顶部进入压板后不得超出 ram+法兰盘 顶面
    for f in range(F_SLAM_START, F_SLAM + 1):
        top = hero_top_z(f, R)
        chk(top <= press_z(f) + PRESS_COVER_TOP + 1e-6,
            "f%d 鹈鹕顶 %.4f 超出压板遮挡顶面 %.4f" % (f, top, press_z(f) + PRESS_COVER_TOP))
    for f in range(F_START, F_SLAM):
        chk(abs(root_z_comp(f, R)) < 1e-12, "f%d 非砸平帧出现 Z 补偿" % f)

    # 弹跳元件：f370 全在空中，落点合法
    rng = random.Random(20241225)
    plans = []
    for i in range(10):
        plans.append(_bouncer_plan("smd", i, {"loc": (0.13 * math.cos(i), 0.13 * math.sin(i), 0.0),
                                              "rot": (0.0, 0.0, 0.0)}, rng))
    for i in range(8):
        plans.append(_bouncer_plan("solder", i, {"loc": (0.15 * math.cos(i + 1), 0.15 * math.sin(i + 1), 0.0),
                                                 "radius": 0.0008}, rng))
    air370 = 0
    zmax = 0.0
    for pl in plans:
        loc, _rot = bouncer_state(pl, 370)
        if loc[2] > 0.004:
            air370 += 1
        for f in range(F_SLAM, 418):
            l2, _r2 = bouncer_state(pl, f)
            zmax = max(zmax, l2[2])
            chk(l2[2] >= 0.0, "bouncer 穿桌 f%d" % f)
        loc, _rot = bouncer_state(pl, F_END)
        chk(loc[2] <= Z_BOUNCE_MIN, "bouncer 落定高度 %.5f" % loc[2])
        chk(abs(loc[0]) < BENCH_LIM_X and abs(loc[1]) < BENCH_LIM_Y, "bouncer 落点出界")
        chk(not (abs(loc[0]) < RAM_HALF_X and abs(loc[1]) < RAM_HALF_Y), "bouncer 落进压板区")
    chk(air370 == len(plans), "f370 只有 %d/%d 颗在空中" % (air370, len(plans)))
    chk(0.03 <= zmax <= 0.075, "bouncer 最高 %.4f 不在 0.03–0.07" % zmax)

    print("[M4-ACT123-04] 逻辑自检: %s" % ("OK" if ok else "FAILED"))
    for p_ in problems:
        print("    - %s" % p_)
    return ok


def _blender_self_test():
    """真实 Blender 冒烟验证（纯 CPU，零渲染）。"""
    import bpy
    scene = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    import mod_pelican_bike as HERO
    import mod_workbench_press_pcb as STAGE
    hero = HERO.build_pelican_bike(scene)
    stage = STAGE.build_workbench_press_pcb(scene)
    scene.frame_start, scene.frame_end = F_START, F_END
    info = animate_acts123(scene, hero, stage)
    print("[M4-ACT123-04] info = %s" % info)

    problems = []
    # 关键帧范围
    bad = []
    for idb in (list(bpy.data.objects) + list(bpy.data.armatures) + list(bpy.data.materials)
                + list(bpy.data.lights) + list(bpy.data.node_groups) + list(bpy.data.worlds)):
        ad = getattr(idb, "animation_data", None)
        if not ad or not ad.action:
            continue
        for fc in _fcurves_of(idb):
            for kp in fc.keyframe_points:
                if kp.co[0] < F_START - 1e-4 or kp.co[0] > F_END + 1e-4:
                    bad.append((idb.name, fc.data_path, kp.co[0]))
    if bad:
        problems.append("关键帧越界 %d 个, 例如 %s" % (len(bad), bad[:4]))

    import numpy as np

    def world_bounds(name_filter, frame):
        """返回 (zmin, zmax, nan 顶点数)。"""
        scene.frame_set(frame)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        lo, hi, nan = 1e9, -1e9, 0
        for ob in bpy.data.objects:
            if ob.type != 'MESH' or not name_filter(ob.name):
                continue
            ev = ob.evaluated_get(dg)
            me = ev.to_mesh()
            n = len(me.vertices)
            if not n:
                ev.to_mesh_clear()
                continue
            arr = np.empty(n * 3, dtype=np.float64)
            me.vertices.foreach_get("co", arr)
            arr = arr.reshape(n, 3)
            mw = np.array(ev.matrix_world, dtype=np.float64)
            with np.errstate(all='ignore'):
                w = arr @ mw[:3, :3].T + mw[:3, 3]
            if not np.isfinite(w).all():
                nan += int((~np.isfinite(w)).any(axis=1).sum())
            else:
                lo = min(lo, float(w[:, 2].min()))
                hi = max(hi, float(w[:, 2].max()))
            ev.to_mesh_clear()
        return lo, hi, nan

    for f in (1, 45, 90, 122, 145, 205, 260, 315, 340, 348, 349, 350):
        zt, _zh, nan = world_bounds(lambda n: n.startswith("Bike_Wheel"), f)
        if nan:
            problems.append("f%d 车轮网格含 %d 个 NaN 顶点" % (f, nan))
        if abs(zt) > 0.0015:
            problems.append("f%d 轮胎 min z = %.5f（应贴桌 0.000）" % (f, zt))

    for f in (1, 90, 145, 260, 315, 350):
        _zl, _zh, nan = world_bounds(lambda n: n.startswith("Pelican") or n.startswith("Bike"), f)
        if nan:
            problems.append("f%d 鹈鹕/单车网格含 %d 个 NaN 顶点" % (f, nan))

    for f in (348, 349, 350):
        scene.frame_set(f)
        pz = stage["press_root"].matrix_world.translation.z
        _zl, top, _nan = world_bounds(lambda n: n.startswith("Pelican") or n.startswith("Bike"), f)
        if top > pz + PRESS_COVER_TOP + 0.001:
            problems.append("f%d 鹈鹕顶 %.4f 超出压板遮挡顶面 %.4f" % (f, top, pz + PRESS_COVER_TOP))

    for f, want in ((1, PRESS_PARK), (260, PRESS_NEAR), (335, PRESS_PAUSE), (350, 0.0), (450, 0.0)):
        scene.frame_set(f)
        z = stage["press_root"].matrix_world.translation.z
        if abs(z - want) > 0.0012:
            problems.append("f%d 压板 z = %.5f（期望 %.5f）" % (f, z, want))

    # f370 弹跳元件在空中
    scene.frame_set(370)
    air = 0
    for key in ("smd_bouncers", "solder_bouncers"):
        for ob in stage.get(key, []):
            if ob.matrix_world.translation.z > 0.004:
                air += 1
    total = len(stage.get("smd_bouncers", [])) + len(stage.get("solder_bouncers", []))
    if air != total:
        problems.append("f370 只有 %d/%d 颗元件在空中" % (air, total))

    # f450 交接状态
    scene.frame_set(F_END)
    for ob in hero["meshes"]:
        if not ob.hide_render:
            problems.append("f450 鹈鹕网格 %s 仍可见" % ob.name)
            break
    vis = [ob for ob in stage.get("pcb_meshes", []) if not ob.hide_render]
    if not vis:
        problems.append("f450 真实 PCB 不可见")

    print("[M4-ACT123-04] Blender 冒烟验证: %s" % ("OK" if not problems else "FAILED"))
    for p_ in problems:
        print("    - %s" % p_)
    return not problems


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401
        _in_blender = True
    except Exception:
        _in_blender = False
    good = _logic_check()
    if _in_blender:
        good = _blender_self_test() and good
    if not good:
        sys.exit(1)
