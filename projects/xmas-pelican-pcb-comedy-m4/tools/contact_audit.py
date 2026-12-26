#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M4-AUDIT-07 · 独立纯 CPU 物理接触 / 真实 PCB 对齐 / 6 关键帧构图硬质检器

只读审计器：**不渲染、不修改、不保存** 任何场景数据（纯 CPU，零 GPU）。
唯一允许创建/修改的文件就是本文件；绝不触碰 film_spec.py / 其它模块 / 不做 git 操作。

用法（在 Blender 内运行，-- 之后是本脚本参数）::

    blender -b --factory-startup -P contact_audit.py -- --blend /path/x.blend --report /path/r.json

也可以直接对已打开的 blend 运行::

    blender -b /path/x.blend -P contact_audit.py -- --report /path/r.json

`--help` / `--list-checks` 无需 bpy，可在普通 python3 下运行（打印完整检查项清单）。

退出码：0 = 零 FAIL；1 = 存在 FAIL（含 blend 无法打开 / 无法 import bpy）。
WARN / SKIP 不影响退出码（`--strict-warn` 可让 WARN 也返回 1）。

7 大类硬核质检（详见 CHECKS 注册表）::

    C0  前置：blend 可打开、契约（film_spec / components_manifest）加载
    C1  资产与零文字红线：FONT == 0、零 Driver、零 NaN、真实 xmas_pelican.glb 已导入且正面朝 +Z
    C2  3D 鹈鹕 + 单车接地 / Wheelie 物理（Acts 1–2）
    C3  液压压板猛砸与隐蔽硬切（Act 3）
    C4  真实 PCB 揭晓贴桌零漂移（Acts 4–5）
    C5  6 颗真实 LED 精确对齐 components_manifest.json + 通电闪烁（Act 5）
    C6  USB-C 线缆与 LDR 遮光帽精准对位（Act 5）
    C7  6 张强制验收关键帧 NDC 构图安全区
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import re
import sys
import time

TOOL_NAME = "contact_audit.py"
TOOL_VERSION = "1.0.0"

# --------------------------------------------------------------------------- #
# 检查项注册表（--help / --list-checks 汇报的完整清单）
# --------------------------------------------------------------------------- #
# level: FAIL = 硬约束（触发退出码 1）；WARN = 软提示（不影响退出码）
CHECKS = [
    # ---- C0 前置 ----
    {"id": "C0-01", "cat": "C0 前置", "level": "FAIL",
     "title": "blend 文件可打开且场景存在",
     "expect": "bpy 可用、--blend（或当前已打开文件 / film_spec.BLEND_PATH）成功载入"},
    {"id": "C0-02", "cat": "C0 前置", "level": "WARN",
     "title": "film_spec.py 契约成功加载",
     "expect": "从 ../src/film_spec.py 读取 PCB_COMPONENTS_WORLD / QA_KEYFRAMES 等；失败则回退内置常量"},
    {"id": "C0-03", "cat": "C0 前置", "level": "WARN",
     "title": "components_manifest.json 成功加载",
     "expect": "读取 build/components_manifest.json 的 ref / side / x_mm / y_mm / thickness_mm"},

    # ---- C1 资产与零文字红线 ----
    {"id": "C1-01", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "全场景 FONT 文字对象数量严格 == 0",
     "expect": "bpy.data.objects 中 type == 'FONT' 的对象数 == 0（零字幕 / 零文字叠加红线）"},
    {"id": "C1-02", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "零文字补充：VSE 文本条 == 0 且渲染戳记关闭",
     "expect": "sequencer 无 TEXT strip；scene.render.use_stamp == False；无 FONT 类型 Curve 数据块"},
    {"id": "C1-03", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "零 Python Driver",
     "expect": "全部 ID（含 object / data / material node_tree / world / scene / shape_key / node_group）animation_data.drivers 总数 == 0"},
    {"id": "C1-04", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "零 NaN / Inf 顶点（含形态键 + 关键帧帧上 evaluated 抽查）",
     "expect": "所有 mesh 顶点坐标与 shape key 坐标均为有限值；QA 帧 evaluated 网格亦无 NaN"},
    {"id": "C1-05", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "零 NaN / Inf 关键帧",
     "expect": "所有 action 的 fcurve keyframe co / handle_left / handle_right 均为有限值"},
    {"id": "C1-06", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "真实 xmas_pelican.glb 已导入（RealPCB_Root 存在）",
     "expect": "存在 RealPCB_Root 空物体且其下挂有真实导入网格"},
    {"id": "C1-07", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "RealPCB_Root 子网格数 >= 25",
     "expect": "真实导入（排除 FX_/LED_ 本地新建物）的后代 MESH 数量 >= 25"},
    {"id": "C1-08", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "真实 PCB 尺寸与 0.1315 × 0.1081 m 误差 < 3 mm",
     "expect": "|ΔX| < 0.003 且 |ΔY| < 0.003（对照 film_spec.PCB_SIZE_M）"},
    {"id": "C1-09", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "真实 PCB 正面朝 +Z 未翻面",
     "expect": "无镜像（det > 0）+ Root Z 轴朝上 + manifest F.Cu 元件主体在板顶之上 / B.Cu 元件在板底之下"},
    {"id": "C1-10", "cat": "C1 资产/零文字", "level": "FAIL",
     "title": "渲染契约 1920×1080 / 30 fps / 帧 1..900",
     "expect": "resolution 1920×1080@100%，fps 30，frame_start 1，frame_end 900"},

    # ---- C2 接地 / Wheelie ----
    {"id": "C2-01", "cat": "C2 接地/Wheelie", "level": "FAIL",
     "title": "f1..f68 后轮轮胎底面贴桌",
     "expect": "Z ∈ [-0.004, +0.006] m（零穿桌零浮空）"},
    {"id": "C2-02", "cat": "C2 接地/Wheelie", "level": "FAIL",
     "title": "f1..f68 前轮轮胎底面贴桌",
     "expect": "Z ∈ [-0.004, +0.006] m"},
    {"id": "C2-03", "cat": "C2 接地/Wheelie", "level": "FAIL",
     "title": "f125..f345 后轮轮胎底面贴桌",
     "expect": "Z ∈ [-0.004, +0.006] m"},
    {"id": "C2-04", "cat": "C2 接地/Wheelie", "level": "FAIL",
     "title": "f125..f345 前轮轮胎底面贴桌",
     "expect": "Z ∈ [-0.004, +0.006] m"},
    {"id": "C2-05", "cat": "C2 接地/Wheelie", "level": "FAIL",
     "title": "f90（wheelie 峰值）后轮仍贴桌",
     "expect": "后轮底面 Z ∈ [-0.004, +0.006] m"},
    {"id": "C2-06", "cat": "C2 接地/Wheelie", "level": "FAIL",
     "title": "f90（wheelie 峰值）前轮明显离地",
     "expect": "前轮底面 Z >= 0.015 m"},
    {"id": "C2-07", "cat": "C2 接地/Wheelie", "level": "WARN",
     "title": "Acts 1–2 鹈鹕 + 单车整体零穿桌（抽样）",
     "expect": "hero 全部网格 min_z >= -0.004 m"},

    # ---- C3 压板猛砸 / 隐蔽硬切 ----
    {"id": "C3-01", "cat": "C3 猛砸/硬切", "level": "FAIL",
     "title": "f260 压板悬停于画面上方",
     "expect": "压板底面 z ∈ [0.14, 0.22] m"},
    {"id": "C3-02", "cat": "C3 猛砸/硬切", "level": "FAIL",
     "title": "f350..f450 压板底面严丝合缝贴桌",
     "expect": "压板底面 z ∈ [-0.003, +0.003] m（逐帧）"},
    {"id": "C3-03", "cat": "C3 猛砸/硬切", "level": "FAIL",
     "title": "f350 鹈鹕仍可见或恰在 f350/f351 切换",
     "expect": "f350 可见；或 f349 可见且 f351 已隐藏（硬切零穿帮）"},
    {"id": "C3-04", "cat": "C3 猛砸/硬切", "level": "FAIL",
     "title": "f351..f900 鹈鹕严格隐藏",
     "expect": "全部 hero 网格 hide_render == True 且 hide_viewport == True（逐帧）"},
    {"id": "C3-05", "cat": "C3 猛砸/硬切", "level": "FAIL",
     "title": "f351..f900 真实 PCB 严格显示",
     "expect": "全部真实 PCB 网格 + LED 特效网格 hide_render == False 且 hide_viewport == False（逐帧）"},
    {"id": "C3-06", "cat": "C3 猛砸/硬切", "level": "FAIL",
     "title": "显隐通道 CONSTANT 插值（防布尔插值泄漏）",
     "expect": "hero 与 PCB 的 hide_render / hide_viewport fcurve 所有关键帧 interpolation == 'CONSTANT'"},
    {"id": "C3-07", "cat": "C3 猛砸/硬切", "level": "FAIL",
     "title": "f370 至少 6 颗贴片电阻 / 焊锡珠处于桌面上方弹跳态",
     "expect": "FX_BounceSMD_* / FX_BounceSolder_* 中世界 min_z >= 0.001 m 的数量 >= 6"},
    {"id": "C3-08", "cat": "C3 猛砸/硬切", "level": "FAIL",
     "title": "f350..f450 全部弹跳件零穿桌",
     "expect": "所有 FX_BounceSMD_* / FX_BounceSolder_* 世界 min_z >= -0.0005 m"},

    # ---- C4 PCB 揭晓贴桌零漂移 ----
    {"id": "C4-01", "cat": "C4 PCB 贴桌", "level": "FAIL",
     "title": "f515/540/660/740/860 真实 PCB 整体底面严格贴桌",
     "expect": "PCB 整体 min_z ∈ [-0.003, +0.003] m"},
    {"id": "C4-02", "cat": "C4 PCB 贴桌", "level": "FAIL",
     "title": "f515/540/660/740/860 压板完全退出",
     "expect": "压板底面 z >= 0.30 m"},
    {"id": "C4-03", "cat": "C4 PCB 贴桌", "level": "FAIL",
     "title": "真实 PCB 零漂移",
     "expect": "上述 5 帧 PCB 世界包围盒 6 个面极差 < 0.0002 m"},

    # ---- C5 LED 对齐 / 通电 ----
    {"id": "C5-01", "cat": "C5 LED 对齐", "level": "FAIL",
     "title": "D1–D6 透镜发光锚点对齐 manifest",
     "expect": "透镜几何中心（slot0 面顶部 60% 区域 XY 中心）与 film_spec.PCB_COMPONENTS_WORLD 水平距离 <= 0.002 m"},
    {"id": "C5-02", "cat": "C5 LED 对齐", "level": "FAIL",
     "title": "D1–D6 点光源锚点对齐 manifest",
     "expect": "LED_D{n}_Point 世界 XY 与 film_spec.PCB_COMPONENTS_WORLD 水平距离 <= 0.002 m"},
    {"id": "C5-03", "cat": "C5 LED 对齐", "level": "WARN",
     "title": "D1–D6 footprint（glb 空物体）参考偏差",
     "expect": "记录 footprint 与 manifest 的水平偏差（仅参考，不判定）"},
    {"id": "C5-04", "cat": "C5 LED 对齐", "level": "FAIL",
     "title": "f740 及之前 6 颗 LED 全灭",
     "expect": "材质 led_D{n} Value == 0、点光源 energy == 0、D1 聚光 energy == 0、光束 beam_power == 0"},
    {"id": "C5-05", "cat": "C5 LED 对齐", "level": "WARN",
     "title": "f779（DING 前一刻）仍全灭",
     "expect": "f779 全部 LED 通道为 0"},
    {"id": "C5-06", "cat": "C5 LED 对齐", "level": "FAIL",
     "title": "f783..f900 D1/D2 常亮",
     "expect": "点亮过渡（f780..786）后 D1/D2 功率持续 >= 0.05，且 f787..f900 稳态 min >= 0.5、波动 <= 0.35"},
    {"id": "C5-07", "cat": "C5 LED 对齐", "level": "FAIL",
     "title": "f780..f900 D3–D6 存在真实明暗交替闪烁",
     "expect": "每颗峰值 >= 0.5、峰谷幅度 >= 0.3，且明暗状态切换次数 >= 2"},
    {"id": "C5-08", "cat": "C5 LED 对齐", "level": "WARN",
     "title": "Phase A（D3/D5）与 Phase B（D4/D6）反相交替",
     "expect": "存在 A 明显亮于 B 的帧，也存在 B 明显亮于 A 的帧（各 >= 3 帧）"},

    # ---- C6 USB-C / LDR 帽 ----
    {"id": "C6-01", "cat": "C6 道具对位", "level": "FAIL",
     "title": "f735/740/860 USB-C 线缆前端距 J1 <= 5 mm",
     "expect": "Prop_USBC_Cable 插头前端（网格 +Y 极值点与物体原点）到 film_spec J1 的距离 <= 0.005 m"},
    {"id": "C6-02", "cat": "C6 道具对位", "level": "FAIL",
     "title": "f775/860 LDR 遮光帽中心距 LDR1 <= 4 mm",
     "expect": "Prop_LDR_Cap 水平中心与 film_spec LDR1 的水平距离 <= 0.004 m"},
    {"id": "C6-03", "cat": "C6 道具对位", "level": "FAIL",
     "title": "f775/860 遮光帽底面贴板且零穿桌",
     "expect": "cap 世界 min_z ∈ [-0.0005, board_top + 0.0015] m"},

    # ---- C7 关键帧构图 ----
    {"id": "C7-01", "cat": "C7 关键帧构图", "level": "FAIL",
     "title": "f90 hero（鹈鹕 + 单车）NDC 安全区",
     "expect": "全部顶点 NDC x/y ∈ [0.03, 0.97] 且位于相机前方"},
    {"id": "C7-02", "cat": "C7 关键帧构图", "level": "FAIL",
     "title": "f260 hero + 压板本体（ram）NDC 安全区",
     "expect": "hero 与 Press_RamBlock(+HazardBand) 全部顶点 NDC ∈ [0.03, 0.97]"},
    {"id": "C7-03", "cat": "C7 关键帧构图", "level": "FAIL",
     "title": "f370 压板本体（ram）NDC 安全区",
     "expect": "Press_RamBlock(+HazardBand) 全部顶点 NDC ∈ [0.03, 0.97]"},
    {"id": "C7-04", "cat": "C7 关键帧构图", "level": "FAIL",
     "title": "f540 真实 PCB NDC 安全区",
     "expect": "真实 PCB 全部顶点 NDC ∈ [0.03, 0.97]"},
    {"id": "C7-05", "cat": "C7 关键帧构图", "level": "FAIL",
     "title": "f740 真实 PCB + USB-C 插头 NDC 安全区",
     "expect": "PCB 与插头（线缆局部 y >= -0.020 m 段）全部顶点 NDC ∈ [0.03, 0.97]"},
    {"id": "C7-06", "cat": "C7 关键帧构图", "level": "FAIL",
     "title": "f860 真实 PCB + 遮光帽 + USB-C 插头 NDC 安全区",
     "expect": "PCB / Prop_LDR_Cap / 插头全部顶点 NDC ∈ [0.03, 0.97]"},
    {"id": "C7-07", "cat": "C7 关键帧构图", "level": "FAIL",
     "title": "6 张关键帧均存在激活相机",
     "expect": "scene.camera（或 timeline marker 绑定相机）非空"},
    {"id": "C7-08", "cat": "C7 关键帧构图", "level": "WARN",
     "title": "关键帧次要主体 NDC 明细（法兰 / 弹跳件 / 火花 / 烟 / LED）",
     "expect": "仅记录 NDC 包围盒与出画比例，不判定"},
]

CHECK_IDS = [c["id"] for c in CHECKS]
CHECK_BY_ID = {c["id"]: c for c in CHECKS}

# --------------------------------------------------------------------------- #
# 阈值常量
# --------------------------------------------------------------------------- #
TH = {
    # C1
    "pcb_min_meshes": 25,
    "pcb_size_tol": 0.003,
    # C2
    "wheel_z_lo": -0.004,
    "wheel_z_hi": 0.006,
    "wheelie_front_lift": 0.015,
    # C3
    "press_hover_lo": 0.14,
    "press_hover_hi": 0.22,
    "press_slam_lo": -0.003,
    "press_slam_hi": 0.003,
    "bounce_air_min": 0.001,
    "bounce_floor_min": -0.0005,
    "bounce_min_count": 6,
    # C4
    "pcb_z_lo": -0.003,
    "pcb_z_hi": 0.003,
    "press_exit_min": 0.30,
    "pcb_drift_tol": 0.0002,
    # C5
    "led_align_tol": 0.002,
    "led_off_eps": 1e-4,
    "led_light_off_eps": 1e-6,
    "led_blink_amp": 0.3,
    "led_blink_peak": 0.5,
    "led_blink_min_transitions": 2,
    "steady_min": 0.5,
    "steady_range": 0.35,
    "lit_min": 0.05,
    # C6
    "usbc_tol": 0.005,
    "ldr_tol": 0.004,
    "cap_floor_min": -0.0005,
    "cap_seat_above": 0.0015,
    # C7
    "ndc_lo": 0.03,
    "ndc_hi": 0.97,
}

# 契约回退常量（仅当 ../src/film_spec.py 无法 import 时使用）
FALLBACK = {
    "PROJECT_ROOT": os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "WIDTH": 1920,
    "HEIGHT": 1080,
    "FPS": 30,
    "FRAME_START": 1,
    "FRAME_END": 900,
    "PCB_SIZE_M": (0.131528, 0.108095, 0.016540),
    "PCB_OFFSET_WORLD": (-0.146817, 0.103443, 0.003350),
    "QA_KEYFRAMES": [90, 260, 370, 540, 740, 860],
    "BLEND_PATH": "",
}


# --------------------------------------------------------------------------- #
# 小工具（不依赖 bpy / numpy）
# --------------------------------------------------------------------------- #
def _conv(o):
    """把任意测量值转换成可 JSON 序列化的结构。"""
    if o is None or isinstance(o, (str, bool)):
        return o
    if isinstance(o, int):
        return o
    if isinstance(o, float):
        return o if math.isfinite(o) else str(o)
    if isinstance(o, dict):
        return {str(k): _conv(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_conv(v) for v in o]
    try:
        import numpy as np  # noqa: WPS433
        if isinstance(o, np.generic):
            return _conv(o.item())
        if isinstance(o, np.ndarray):
            return _conv(o.tolist())
    except Exception:
        pass
    if hasattr(o, "__float__"):
        try:
            return _conv(float(o))
        except Exception:
            pass
    return str(o)


def _r(x, nd=6):
    try:
        v = float(x)
        return round(v, nd) if math.isfinite(v) else None
    except Exception:
        return None


def _fmt_list(vals, nd=4, limit=8):
    out = []
    for v in list(vals)[:limit]:
        out.append(_r(v, nd))
    if len(vals) > limit:
        out.append("...(+%d)" % (len(vals) - limit))
    return out


class Audit(object):
    """检查项收集器：未 add 的注册项在 finalize 时补 SKIP。"""

    def __init__(self, only=None):
        self.items = {}
        self.only = set(only) if only else None

    def wanted(self, cid):
        if self.only is None:
            return True
        cat = CHECK_BY_ID.get(cid, {}).get("cat", "")
        return any(cid.startswith(prefix) or cat.startswith(prefix) for prefix in self.only)

    def add(self, cid, status, expected=None, measured=None, detail=""):
        if not self.wanted(cid):
            return
        meta = CHECK_BY_ID.get(cid, {"id": cid, "cat": "?", "title": cid, "level": "FAIL"})
        self.items[cid] = {
            "id": cid,
            "category": meta["cat"],
            "title": meta["title"],
            "level": meta["level"],
            "status": status,
            "expected": expected if expected is not None else meta.get("expect", ""),
            "measured": _conv(measured) if measured is not None else None,
            "detail": detail,
        }

    def fail(self, cid, measured=None, detail="", expected=None):
        self.add(cid, "FAIL", expected, measured, detail)

    def warn(self, cid, measured=None, detail="", expected=None):
        self.add(cid, "WARN", expected, measured, detail)

    def ok(self, cid, measured=None, detail="", expected=None):
        self.add(cid, "PASS", expected, measured, detail)

    def force(self, cid, status, expected=None, measured=None, detail=""):
        """无视 --only 过滤强制写入（用于前置致命错误）。"""
        meta = CHECK_BY_ID.get(cid, {"id": cid, "cat": "?", "title": cid, "level": "FAIL"})
        self.items[cid] = {
            "id": cid,
            "category": meta["cat"],
            "title": meta["title"],
            "level": meta["level"],
            "status": status,
            "expected": expected if expected is not None else meta.get("expect", ""),
            "measured": _conv(measured) if measured is not None else None,
            "detail": detail,
        }

    def finalize(self):
        out = []
        for cid in CHECK_IDS:
            if cid in self.items:
                out.append(self.items[cid])
            else:
                meta = CHECK_BY_ID[cid]
                out.append({
                    "id": cid,
                    "category": meta["cat"],
                    "title": meta["title"],
                    "level": meta["level"],
                    "status": "SKIP",
                    "expected": meta.get("expect", ""),
                    "measured": None,
                    "detail": "未执行（被 --only 过滤或前置步骤失败）",
                })
        return out


# --------------------------------------------------------------------------- #
# 契约加载（film_spec.py + components_manifest.json，只读）
# --------------------------------------------------------------------------- #
def load_contract():
    """返回 (contract dict, warnings list)。不依赖 bpy。"""
    warns = []
    here = os.path.dirname(os.path.abspath(__file__))
    work_dir = os.path.dirname(here)
    src_dir = os.path.join(work_dir, "src")
    project_root = os.path.dirname(work_dir)

    spec = dict(FALLBACK)
    spec["source"] = "fallback"
    try:
        prev = sys.dont_write_bytecode
        sys.dont_write_bytecode = True  # 绝不往项目 src/ 里写 .pyc
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)
        import film_spec  # noqa: WPS433
        for key in ("PROJECT_ROOT", "WIDTH", "HEIGHT", "FPS", "FRAME_START", "FRAME_END",
                    "PCB_SIZE_M", "PCB_OFFSET_WORLD", "PCB_RAW_MIN_Z", "QA_KEYFRAMES",
                    "PCB_COMPONENTS_WORLD", "BLEND_PATH", "REAL_PCB_GLB", "MANIFEST_JSON",
                    "BEATS", "HERO_CONTRACT", "PRESS_CONTRACT", "ACTS"):
            if hasattr(film_spec, key):
                spec[key] = getattr(film_spec, key)
        spec["source"] = os.path.join(src_dir, "film_spec.py")
        sys.dont_write_bytecode = prev
    except Exception as exc:  # pragma: no cover
        warns.append("film_spec.py 加载失败，使用内置回退常量: %r" % (exc,))
        # 回退：用 manifest 公式现算 PCB_COMPONENTS_WORLD
        spec["PCB_COMPONENTS_WORLD"] = _fallback_components_world(spec)

    manifest = None
    mpath = spec.get("MANIFEST_JSON") or os.path.join(project_root, "build", "components_manifest.json")
    try:
        with open(mpath, "r") as fh:
            manifest = json.load(fh)
    except Exception as exc:
        warns.append("components_manifest.json 加载失败: %r" % (exc,))
        manifest = None

    return {"spec": spec, "manifest": manifest, "manifest_path": mpath}, warns


def _fallback_components_world(spec):
    out = {}
    off = spec.get("PCB_OFFSET_WORLD", (-0.146817, 0.103443, 0.003350))
    table = {
        "D1": (172.73, 102.50, 0.0125), "D2": (86.73, 97.80, 0.0125),
        "D3": (119.044773, 70.227384, 0.0058), "D4": (132.150041, 60.351856, 0.0058),
        "D5": (148.000472, 56.104746, 0.0058), "D6": (100.60, 83.80, 0.0058),
        "LDR1": (129.46, 97.00, 0.0085), "J1": (90.50, 108.35, 0.0018),
    }
    for ref, (xm, ym, z) in table.items():
        out[ref] = (xm / 1000.0 + off[0], -ym / 1000.0 + off[1], z)
    return out


# --------------------------------------------------------------------------- #
# bpy 辅助（全部延迟 import，保证 --help 在无 bpy 环境可用）
# --------------------------------------------------------------------------- #
def _bpy():
    import bpy  # noqa: WPS433
    return bpy


def find_object(name):
    bpy = _bpy()
    ob = bpy.data.objects.get(name)
    if ob is not None:
        return ob
    pat = re.compile(r"^" + re.escape(name) + r"\.\d{3}$")
    for o in bpy.data.objects:
        if pat.match(o.name):
            return o
    return None


def iter_all_ids():
    bpy = _bpy()
    for attr in dir(bpy.data):
        if attr.startswith("_"):
            continue
        try:
            coll = getattr(bpy.data, attr)
        except Exception:
            continue
        if not hasattr(coll, "rna_type"):
            continue
        try:
            iterator = iter(coll)
        except TypeError:
            continue
        for idb in iterator:
            if isinstance(idb, bpy.types.ID):
                yield idb


def iter_id_fcurves(id_data):
    """兼容 legacy action.fcurves 与 4.4+ layered action channelbag。"""
    ad = getattr(id_data, "animation_data", None)
    if ad is None or ad.action is None:
        return []
    act = ad.action
    out = []
    try:
        out = list(act.fcurves)
    except Exception:
        out = []
    if not out:
        for layer in getattr(act, "layers", []):
            for strip in getattr(layer, "strips", []):
                for cb in getattr(strip, "channelbags", []):
                    out.extend(list(cb.fcurves))
    return out


def iter_action_fcurves(act):
    out = []
    try:
        out = list(act.fcurves)
    except Exception:
        out = []
    if not out:
        for layer in getattr(act, "layers", []):
            for strip in getattr(layer, "strips", []):
                for cb in getattr(strip, "channelbags", []):
                    out.extend(list(cb.fcurves))
    return out


def get_depsgraph(scene):
    try:
        dg = _bpy().context.evaluated_depsgraph_get()
        if dg is not None:
            return dg
    except Exception:
        pass
    try:
        return scene.view_layers[0].depsgraph
    except Exception:
        return None


def set_frame(scene, f):
    scene.frame_set(int(f))
    try:
        _bpy().context.view_layer.update()
    except Exception:
        pass


def world_verts(ob, dg=None, use_eval=None):
    """返回 (N,3) float64 世界坐标顶点数组。

    use_eval=None 时自动判断（有修改器/骨架则用 evaluated）。
    hide_viewport=True 的对象在 viewport depsgraph 中不参与求值，evaluated 数据不可信，
    因此此时强制回退到原始网格 + matrix_world。
    """
    import numpy as np
    if use_eval is None:
        use_eval = bool(len(ob.modifiers)) or (ob.parent_type == 'ARMATURE')
    if bool(getattr(ob, "hide_viewport", False)):
        use_eval = False
    me = None
    ob_eval = None
    if use_eval and dg is not None:
        try:
            ob_eval = ob.evaluated_get(dg)
            me = ob_eval.to_mesh()
        except Exception:
            ob_eval = None
            me = None
    if me is None:
        me = ob.data
        mw = ob.matrix_world
    else:
        mw = ob_eval.matrix_world
    n = len(me.vertices)
    if n == 0:
        if ob_eval is not None:
            try:
                ob_eval.to_mesh_clear()
            except Exception:
                pass
        return np.zeros((0, 3), dtype=np.float64)
    arr = np.empty(n * 3, dtype=np.float32)
    me.vertices.foreach_get("co", arr)
    if ob_eval is not None:
        try:
            ob_eval.to_mesh_clear()
        except Exception:
            pass
    M = np.array(mw, dtype=np.float64)
    with np.errstate(all="ignore"):
        return arr.reshape(n, 3).astype(np.float64) @ M[:3, :3].T + M[:3, 3]


def group_world_verts(objs, dg=None, use_eval=None):
    import numpy as np
    chunks = []
    for ob in objs:
        if ob is None or ob.type != 'MESH':
            continue
        try:
            v = world_verts(ob, dg, use_eval)
        except Exception:
            continue
        if v.shape[0]:
            chunks.append(v)
    if not chunks:
        return np.zeros((0, 3), dtype=np.float64)
    return np.vstack(chunks)


def group_bbox(objs, dg=None, use_eval=None):
    import numpy as np
    v = group_world_verts(objs, dg, use_eval)
    if v.shape[0] == 0:
        return None
    return v.min(axis=0), v.max(axis=0)


def group_min_z(objs, dg=None, use_eval=None):
    v = group_world_verts(objs, dg, use_eval)
    if v.shape[0] == 0:
        return None
    return float(v[:, 2].min())


def local_verts(ob):
    import numpy as np
    me = ob.data
    n = len(me.vertices)
    if n == 0:
        return np.zeros((0, 3), dtype=np.float64)
    arr = np.empty(n * 3, dtype=np.float32)
    me.vertices.foreach_get("co", arr)
    return arr.reshape(n, 3).astype(np.float64)


def lens_center(mesh_ob, slot=0):
    """透镜几何中心：slot 材质面的顶点，取顶部 60% 高度区间的 XY 包围盒中心 + 顶 Z。"""
    me = mesh_ob.data
    mw = mesh_ob.matrix_world
    idx = set()
    nfaces = 0
    for poly in me.polygons:
        if poly.material_index == slot:
            nfaces += 1
            idx.update(poly.vertices)
    if not idx:
        return None, 0
    pts = [mw @ me.vertices[i].co for i in idx]
    zs = [p.z for p in pts]
    zmin, zmax = min(zs), max(zs)
    thr = zmin + 0.60 * (zmax - zmin)
    top = [p for p in pts if p.z >= thr]
    cx = (min(p.x for p in top) + max(p.x for p in top)) / 2.0
    cy = (min(p.y for p in top) + max(p.y for p in top)) / 2.0
    return (float(cx), float(cy), float(zmax)), nfaces


def read_value_node(mat_name, node_name, dg=None):
    """读取材质 Value 节点当前值：返回 dict(original, evaluated)。"""
    bpy = _bpy()
    out = {}
    mat = bpy.data.materials.get(mat_name)
    if mat is None or not getattr(mat, "use_nodes", False) or mat.node_tree is None:
        return out
    node = mat.node_tree.nodes.get(node_name)
    if node is not None:
        try:
            out["original"] = float(node.outputs[0].default_value)
        except Exception:
            pass
    if dg is not None:
        try:
            meval = mat.evaluated_get(dg)
            nt = meval.node_tree
            if nt is not None:
                n2 = nt.nodes.get(node_name)
                if n2 is not None:
                    out["evaluated"] = float(n2.outputs[0].default_value)
        except Exception:
            pass
    return out


def read_light_energy(ob, dg=None):
    out = {}
    if ob is None or ob.type != 'LIGHT':
        return out
    try:
        out["original"] = float(ob.data.energy)
    except Exception:
        pass
    if dg is not None:
        try:
            out["evaluated"] = float(ob.evaluated_get(dg).data.energy)
        except Exception:
            pass
    return out


def ndc_points(scene, cam_ob, pts):
    """批量世界坐标 -> NDC（0..1，y 向上）+ 相机深度 z（>0 在相机前方）。"""
    import numpy as np
    mw = np.array(cam_ob.matrix_world, dtype=np.float64)
    R = mw[:3, :3].copy()
    t = mw[:3, 3].copy()
    sc = np.linalg.norm(R, axis=0)
    sc[sc == 0.0] = 1.0
    R = R / sc
    with np.errstate(all="ignore"):
        local = (pts - t) @ R
    z = -local[:, 2]
    cam = cam_ob.data
    frame = cam.view_frame(scene=scene)
    vx = np.array([v[0] for v in frame], dtype=np.float64)
    vy = np.array([v[1] for v in frame], dtype=np.float64)
    vz = float(frame[0][2])
    minx, maxx = float(vx.min()), float(vx.max())
    miny, maxy = float(vy.min()), float(vy.max())
    if cam.type == 'ORTHO':
        with np.errstate(divide="ignore", invalid="ignore"):
            x = (local[:, 0] - minx) / (maxx - minx)
            y = (local[:, 1] - miny) / (maxy - miny)
    else:
        with np.errstate(divide="ignore", invalid="ignore"):
            k = z / (-vz)
            x = (local[:, 0] / k - minx) / (maxx - minx)
            y = (local[:, 1] / k - miny) / (maxy - miny)
    return x, y, z


def active_camera(scene, frame):
    cam = scene.camera
    if cam is not None:
        return cam
    best = None
    try:
        for m in sorted(scene.timeline_markers, key=lambda mm: mm.frame):
            if m.camera is not None and m.frame <= frame:
                best = m.camera
    except Exception:
        pass
    return best


class _ResOverride(object):
    """临时把渲染分辨率设为契约 1920×1080（只影响 view_frame 的画幅，不渲染，退出即还原）。"""

    def __init__(self, scene, w, h):
        self.scene = scene
        self.w = int(w)
        self.h = int(h)
        self.saved = None

    def __enter__(self):
        r = self.scene.render
        self.saved = (r.resolution_x, r.resolution_y, r.resolution_percentage,
                      r.pixel_aspect_x, r.pixel_aspect_y)
        r.resolution_x = self.w
        r.resolution_y = self.h
        r.resolution_percentage = 100
        r.pixel_aspect_x = 1.0
        r.pixel_aspect_y = 1.0
        return self

    def __exit__(self, *exc):
        r = self.scene.render
        (r.resolution_x, r.resolution_y, r.resolution_percentage,
         r.pixel_aspect_x, r.pixel_aspect_y) = self.saved
        return False


# --------------------------------------------------------------------------- #
# 场景解析
# --------------------------------------------------------------------------- #
def resolve_scene(scene, spec):
    bpy = _bpy()
    ctx = {"warnings": []}

    rig = find_object("PelicanBike_Rig")
    ctx["rig"] = rig

    hero = []
    coll = bpy.data.collections.get("Hero_Pelican_Bike")
    if coll is not None:
        hero = [o for o in coll.all_objects if o.type == 'MESH']
    if not hero and rig is not None:
        for o in bpy.data.objects:
            if o.type != 'MESH':
                continue
            if o.parent == rig:
                hero.append(o)
                continue
            for m in o.modifiers:
                if m.type == 'ARMATURE' and m.object == rig:
                    hero.append(o)
                    break
    ctx["hero_meshes"] = hero

    def pick_wheel(tag):
        cands = [o for o in hero if "wheel" in o.name.lower() and tag in o.name.lower()]
        if cands:
            return cands[0], "name"
        vg = [o for o in hero
              if any(g.name.lower() == ("wheel_" + tag) for g in o.vertex_groups)]
        if vg:
            return vg[0], "vertex_group"
        return None, "none"

    ctx["wheel_rear"], ctx["wheel_rear_method"] = pick_wheel("rear")
    ctx["wheel_front"], ctx["wheel_front_method"] = pick_wheel("front")

    press_root = find_object(spec.get("PRESS_CONTRACT", {}).get("root_name", "HydraulicPress_Root")
                             if isinstance(spec.get("PRESS_CONTRACT"), dict) else "HydraulicPress_Root")
    if press_root is None:
        press_root = find_object("HydraulicPress_Root")
    ctx["press_root"] = press_root
    press_parts = []
    if press_root is not None:
        press_parts = [o for o in press_root.children_recursive if o.type == 'MESH']
    ctx["press_parts"] = press_parts
    ctx["press_ram"] = find_object("Press_RamBlock")
    ctx["press_band"] = find_object("Press_HazardBand")
    ctx["press_flange"] = find_object("Press_Flange")
    ctx["press_bolts"] = [o for o in press_parts if o.name.startswith("Press_Bolt")]
    ctx["press_upper"] = [o for o in press_parts
                          if o.name.startswith(("Press_CylinderBarrel", "Press_ChromeCollar",
                                                "Press_PistonRod"))]

    pcb_root = find_object("RealPCB_Root")
    ctx["pcb_root"] = pcb_root
    pcb_meshes = []
    if pcb_root is not None:
        for o in pcb_root.children_recursive:
            if o.type != 'MESH':
                continue
            if o.name.startswith(("FX_", "LED_")):
                continue
            pcb_meshes.append(o)
    ctx["pcb_meshes"] = pcb_meshes
    ctx["pcb_fx_meshes"] = [o for o in (find_object("FX_HeadlightBeam"),) if o is not None]
    ctx["pcb_show_meshes"] = pcb_meshes + ctx["pcb_fx_meshes"]

    ctx["led_refs"] = ["D1", "D2", "D3", "D4", "D5", "D6"]
    ctx["led_points"] = {ref: find_object("LED_%s_Point" % ref) for ref in ctx["led_refs"]}
    ctx["led_spot"] = find_object("LED_D1_Spot")

    ctx["bouncers"] = [o for o in bpy.data.objects
                       if o.type == 'MESH' and o.name.startswith(("FX_BounceSMD", "FX_BounceSolder"))]
    ctx["sparks"] = [o for o in bpy.data.objects
                     if o.type == 'MESH' and o.name.startswith("FX_Spark")]
    ctx["smokes"] = [o for o in bpy.data.objects
                     if o.type == 'MESH' and o.name.startswith("FX_Smoke")]

    ctx["usbc"] = find_object("Prop_USBC_Cable")
    ctx["ldr_cap"] = find_object("Prop_LDR_Cap")

    return ctx


# --------------------------------------------------------------------------- #
# C1 静态检查
# --------------------------------------------------------------------------- #
def check_c1_static(scene, ctx, contract, audit):
    bpy = _bpy()
    spec = contract["spec"]

    # ---- C1-01 FONT ----
    fonts = [o.name for o in bpy.data.objects if o.type == 'FONT']
    if len(fonts) == 0:
        audit.ok("C1-01", {"font_objects": 0}, "全场景零 FONT 文字对象")
    else:
        audit.fail("C1-01", {"font_objects": len(fonts), "names": fonts[:20]},
                   "发现 %d 个 FONT 文字对象（违反零文字红线）：%s" % (len(fonts), ", ".join(fonts[:10])))

    # ---- C1-02 零文字补充 ----
    text_strips = []
    try:
        seq = scene.sequence_editor
        strips = getattr(seq, "strips", None) if seq is not None else None
        if strips is None and seq is not None:
            strips = getattr(seq, "sequences", None)
        if strips is not None:
            text_strips = [s.name for s in strips if getattr(s, "type", "") == 'TEXT']
    except Exception:
        text_strips = []
    font_curves = []
    try:
        font_curves = [c.name for c in bpy.data.curves if getattr(c, "type", "") == 'FONT']
    except Exception:
        font_curves = []
    use_stamp = bool(getattr(scene.render, "use_stamp", False))
    measured = {"vse_text_strips": text_strips, "font_curve_datablocks": font_curves,
                "render_use_stamp": use_stamp}
    if not text_strips and not font_curves and not use_stamp:
        audit.ok("C1-02", measured, "无 VSE 文本条 / 无 FONT 曲线数据块 / 渲染戳记关闭")
    else:
        audit.fail("C1-02", measured,
                   "存在画面文字风险：VSE 文本条 %d、字体曲线数据块 %d、use_stamp=%s"
                   % (len(text_strips), len(font_curves), use_stamp))

    # ---- C1-03 Driver ----
    total = 0
    scripted = 0
    details = []
    try:
        for idb in iter_all_ids():
            for holder, label in ((idb, idb.name), (getattr(idb, "node_tree", None), idb.name + ".node_tree")):
                if holder is None:
                    continue
                ad = getattr(holder, "animation_data", None)
                if ad is None:
                    continue
                for d in ad.drivers:
                    total += 1
                    try:
                        dtype = d.driver.type
                    except Exception:
                        dtype = "?"
                    if dtype == 'SCRIPTED':
                        scripted += 1
                    if len(details) < 20:
                        details.append("%s::%s[%d] type=%s" % (label, d.data_path,
                                                             getattr(d, "array_index", 0), dtype))
    except Exception as exc:
        audit.fail("C1-03", {"error": repr(exc)}, "Driver 扫描异常: %r" % (exc,))
        total = None
    if total is not None:
        if total == 0:
            audit.ok("C1-03", {"drivers_total": 0, "scripted": 0}, "零 Driver（含全部节点树）")
        else:
            audit.fail("C1-03", {"drivers_total": total, "scripted": scripted, "sample": details},
                       "发现 %d 个 Driver（其中 SCRIPTED %d 个）" % (total, scripted))

    # ---- C1-04 NaN 顶点 ----
    import numpy as np
    bad_meshes = []
    n_verts = 0
    try:
        for me in bpy.data.meshes:
            n = len(me.vertices)
            if n == 0:
                continue
            n_verts += n
            arr = np.empty(n * 3, dtype=np.float32)
            me.vertices.foreach_get("co", arr)
            if not np.all(np.isfinite(arr)):
                bad_meshes.append(me.name)
        for key in bpy.data.shape_keys:
            for kb in key.key_blocks:
                n = len(kb.data)
                if n == 0:
                    continue
                arr = np.empty(n * 3, dtype=np.float32)
                kb.data.foreach_get("co", arr)
                if not np.all(np.isfinite(arr)):
                    bad_meshes.append("%s/%s" % (key.name, kb.name))
    except Exception as exc:
        audit.fail("C1-04", {"error": repr(exc)}, "顶点 NaN 扫描异常: %r" % (exc,))
        bad_meshes = None
    if bad_meshes is not None:
        if not bad_meshes:
            audit.ok("C1-04", {"mesh_vertices_checked": n_verts, "nan_meshes": 0},
                     "全部 %d 个顶点坐标为有限值" % n_verts)
        else:
            audit.fail("C1-04", {"nan_meshes": bad_meshes[:20], "count": len(bad_meshes)},
                       "%d 个网格 / 形态键含 NaN/Inf 顶点" % len(bad_meshes))

    # ---- C1-05 NaN 关键帧 ----
    bad_fc = []
    n_keys = 0
    try:
        for act in bpy.data.actions:
            for fc in iter_action_fcurves(act):
                n = len(fc.keyframe_points)
                if n == 0:
                    continue
                n_keys += n
                for attr in ("co", "handle_left", "handle_right"):
                    arr = np.empty(n * 2, dtype=np.float32)
                    fc.keyframe_points.foreach_get(attr, arr)
                    if not np.all(np.isfinite(arr)):
                        bad_fc.append("%s::%s[%d].%s" % (act.name, fc.data_path,
                                                         getattr(fc, "array_index", 0), attr))
                        break
    except Exception as exc:
        audit.fail("C1-05", {"error": repr(exc)}, "关键帧 NaN 扫描异常: %r" % (exc,))
        bad_fc = None
    if bad_fc is not None:
        if not bad_fc:
            audit.ok("C1-05", {"keyframes_checked": n_keys, "nan_fcurves": 0},
                     "全部 %d 个关键帧为有限值" % n_keys)
        else:
            audit.fail("C1-05", {"nan_fcurves": bad_fc[:20], "count": len(bad_fc)},
                       "%d 条 fcurve 含 NaN/Inf 关键帧" % len(bad_fc))

    # ---- C1-10 渲染契约 ----
    r = scene.render
    measured = {
        "resolution": [r.resolution_x, r.resolution_y],
        "resolution_percentage": r.resolution_percentage,
        "fps": r.fps / (r.fps_base if getattr(r, "fps_base", 1.0) else 1.0),
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "engine": r.engine,
    }
    exp_w = int(spec.get("WIDTH", 1920))
    exp_h = int(spec.get("HEIGHT", 1080))
    exp_fps = int(spec.get("FPS", 30))
    exp_s = int(spec.get("FRAME_START", 1))
    exp_e = int(spec.get("FRAME_END", 900))
    problems = []
    if (r.resolution_x, r.resolution_y) != (exp_w, exp_h):
        problems.append("分辨率 %dx%d != %dx%d" % (r.resolution_x, r.resolution_y, exp_w, exp_h))
    if r.resolution_percentage != 100:
        problems.append("resolution_percentage=%d != 100" % r.resolution_percentage)
    if abs(measured["fps"] - exp_fps) > 1e-6:
        problems.append("fps=%s != %d" % (measured["fps"], exp_fps))
    if scene.frame_start != exp_s or scene.frame_end != exp_e:
        problems.append("帧范围 %d..%d != %d..%d" % (scene.frame_start, scene.frame_end, exp_s, exp_e))
    if problems:
        audit.fail("C1-10", measured, "；".join(problems))
    else:
        audit.ok("C1-10", measured, "渲染契约一致")


def check_pcb_geometry(scene, ctx, contract, audit, frame):
    """C1-06/07/08/09：真实 glb 导入确认（在指定帧上测几何）。"""
    spec = contract["spec"]
    manifest = contract["manifest"]
    pcb_root = ctx["pcb_root"]
    meshes = ctx["pcb_meshes"]

    if pcb_root is None:
        audit.fail("C1-06", {"pcb_root": None}, "未找到 RealPCB_Root（真实 xmas_pelican.glb 未导入）")
        for cid in ("C1-07", "C1-08", "C1-09"):
            audit.fail(cid, None, "前置 C1-06 失败：RealPCB_Root 缺失")
        return
    audit.ok("C1-06", {"pcb_root": pcb_root.name, "type": pcb_root.type,
                       "children": len(pcb_root.children_recursive)},
             "RealPCB_Root 存在")

    if len(meshes) < TH["pcb_min_meshes"]:
        audit.fail("C1-07", {"mesh_count": len(meshes), "sample": [m.name for m in meshes[:10]]},
                   "真实 PCB 子网格数 %d < %d" % (len(meshes), TH["pcb_min_meshes"]))
    else:
        audit.ok("C1-07", {"mesh_count": len(meshes)},
                 "真实 PCB 子网格数 %d >= %d" % (len(meshes), TH["pcb_min_meshes"]))

    set_frame(scene, frame)
    dg = get_depsgraph(scene)
    bb = group_bbox(meshes, dg, use_eval=False)
    if bb is None:
        audit.fail("C1-08", None, "PCB 网格无顶点，无法测尺寸")
        audit.fail("C1-09", None, "PCB 网格无顶点，无法判定朝向")
        return
    mn, mx = bb
    size = [float(mx[i] - mn[i]) for i in range(3)]
    exp = spec.get("PCB_SIZE_M", (0.131528, 0.108095, 0.016540))
    dx = abs(size[0] - float(exp[0]))
    dy = abs(size[1] - float(exp[1]))
    dz = abs(size[2] - float(exp[2])) if len(exp) > 2 else 0.0
    measured = {"frame": frame, "bbox_min": [_r(v) for v in mn], "bbox_max": [_r(v) for v in mx],
                "size_m": [_r(v) for v in size], "expected_m": [_r(v) for v in exp],
                "err_x_mm": _r(dx * 1000, 4), "err_y_mm": _r(dy * 1000, 4),
                "err_z_mm": _r(dz * 1000, 4)}
    if dx < TH["pcb_size_tol"] and dy < TH["pcb_size_tol"]:
        audit.ok("C1-08", measured, "尺寸误差 X=%.3fmm Y=%.3fmm < 3mm" % (dx * 1000, dy * 1000))
    else:
        audit.fail("C1-08", measured,
                   "尺寸误差超限：X=%.3fmm Y=%.3fmm（需 < 3mm）" % (dx * 1000, dy * 1000))

    # ---- C1-09 正面朝 +Z ----
    import numpy as np
    dets = []
    try:
        for ob in [pcb_root] + list(pcb_root.children_recursive):
            M = np.array(ob.matrix_world, dtype=np.float64)[:3, :3]
            dets.append(float(np.linalg.det(M)))
    except Exception:
        dets = []
    no_mirror = bool(dets) and all(d > 0.0 for d in dets)
    root_up = float(np.array(pcb_root.matrix_world, dtype=np.float64)[2, 2]) > 0.9

    off = spec.get("PCB_OFFSET_WORLD", (-0.146817, 0.103443, 0.003350))
    thickness = 0.0016
    if manifest and isinstance(manifest.get("thickness_mm"), (int, float)):
        thickness = float(manifest["thickness_mm"]) / 1000.0
    board_bot = float(off[2])
    board_top = board_bot + thickness

    refs = {}
    if manifest and isinstance(manifest.get("components"), list):
        for comp in manifest["components"]:
            ref = comp.get("ref")
            if ref:
                refs[ref] = {"side": comp.get("side", ""), "x_mm": comp.get("x_mm"),
                             "y_mm": comp.get("y_mm")}
    if not refs:
        refs = {"D1": {"side": "F.Cu"}, "D2": {"side": "F.Cu"}, "D3": {"side": "F.Cu"},
                "D4": {"side": "F.Cu"}, "D5": {"side": "F.Cu"}, "D6": {"side": "F.Cu"},
                "LDR1": {"side": "F.Cu"}, "R1": {"side": "B.Cu"}, "R2": {"side": "B.Cu"},
                "C1": {"side": "B.Cu"}, "J1": {"side": "B.Cu"}}

    fcu_hard = ["D1", "D2", "D3", "D4", "D5", "D6", "LDR1"]
    bcu_hard = ["R1", "R2", "C1"]
    comp_report = {}
    fcu_ok = True
    fcu_checked = 0
    bcu_ok = True
    bcu_checked = 0
    for ref, info in refs.items():
        emp = find_object(ref)
        if emp is None:
            continue
        child_meshes = [o for o in emp.children_recursive if o.type == 'MESH']
        if not child_meshes:
            continue
        zs = []
        for mo in child_meshes:
            v = world_verts(mo, dg, use_eval=False)
            if v.shape[0]:
                zs.append((float(v[:, 2].min()), float(v[:, 2].max())))
        if not zs:
            continue
        zmin = min(a for a, _ in zs)
        zmax = max(b for _, b in zs)
        zcen = (zmin + zmax) / 2.0
        side = info.get("side", "")
        entry = {"side": side, "z_min": _r(zmin), "z_max": _r(zmax), "z_center": _r(zcen)}
        if ref in fcu_hard:
            # F.Cu：元件主体必须在板顶之上（THT 引脚可穿过板子，故不要求 z_min）
            ok = (zmax > board_top + 0.0004) and (zcen > board_top)
            entry["fcu_ok"] = bool(ok)
            fcu_ok = fcu_ok and ok
            fcu_checked += 1
        elif ref in bcu_hard:
            ok = (zmin < board_bot - 0.0004) and (zcen < board_bot)
            entry["bcu_ok"] = bool(ok)
            bcu_ok = bcu_ok and ok
            bcu_checked += 1
        comp_report[ref] = entry

    measured = {
        "frame": frame,
        "board_bottom_z": _r(board_bot), "board_top_z": _r(board_top),
        "matrix_determinants": {"min": _r(min(dets), 6) if dets else None,
                                "max": _r(max(dets), 6) if dets else None,
                                "count": len(dets)},
        "no_mirror": no_mirror,
        "root_z_axis_up": root_up,
        "fcu_checked": fcu_checked, "fcu_ok": bool(fcu_ok),
        "bcu_checked": bcu_checked, "bcu_ok": bool(bcu_ok),
        "components": comp_report,
    }
    problems = []
    if not no_mirror:
        problems.append("存在镜像/负缩放矩阵（det <= 0）")
    if not root_up:
        problems.append("RealPCB_Root 世界 Z 轴未朝上（疑似翻面）")
    if fcu_checked == 0:
        problems.append("找不到任何 F.Cu 元件节点，无法确认正面朝向")
    elif not fcu_ok:
        problems.append("F.Cu 元件未位于板顶之上（疑似翻面）")
    if bcu_checked > 0 and not bcu_ok:
        problems.append("B.Cu 元件未位于板底之下（疑似翻面）")
    if problems:
        audit.fail("C1-09", measured, "；".join(problems))
    else:
        audit.ok("C1-09", measured,
                 "正面朝 +Z：det>0、Root Z 轴朝上、F.Cu 元件在板顶之上（%d 颗）%s"
                 % (fcu_checked, ("、B.Cu 元件在板底之下（%d 颗）" % bcu_checked) if bcu_checked else ""))


# --------------------------------------------------------------------------- #
# 主扫描：逐帧收集标志位 / LED / 压板 / 车轮 / 弹跳件
# --------------------------------------------------------------------------- #
def build_frame_plan(step):
    frames = set()
    for f in range(1, 69, step):
        frames.add(f)
    for f in range(125, 346, step):
        frames.add(f)
    for f in range(350, 901, step):
        frames.add(f)
    for f in range(1, 741, step):
        frames.add(f)
    for f in range(780, 901, step):
        frames.add(f)
    frames.update([1, 68, 90, 122, 125, 145, 180, 205, 255, 260, 315, 330, 331, 342,
                   345, 349, 350, 351, 370, 450, 451, 515, 540, 660, 661, 690, 705,
                   735, 740, 745, 775, 779, 780, 781, 787, 860, 900])
    return sorted(frames)


def main_scan(scene, ctx, audit, step, hero_step, verbose=False):
    """返回 records: {frame: {...}}。"""
    import numpy as np
    plan = build_frame_plan(step)
    wheel_frames = set(range(1, 69, step)) | set(range(125, 346, step)) | {90}
    press_frames = set(range(350, 451, step)) | {260, 370, 515, 540, 660, 740, 860}
    bouncer_frames = set(range(350, 451, step)) | {370}
    led_frames = set(range(1, 741, step)) | set(range(780, 901, step)) | {779}
    hero_frames = set(range(1, 346, max(1, hero_step)))

    hero = ctx["hero_meshes"]
    pcb_show = ctx["pcb_show_meshes"]
    press_parts = ctx["press_parts"]
    bouncers = ctx["bouncers"]
    led_refs = ctx["led_refs"]

    records = {}
    t0 = time.time()
    for i, f in enumerate(plan):
        set_frame(scene, f)
        dg = get_depsgraph(scene)
        rec = {"frame": f}

        # 可见性（原始标志位）
        rec["hero_hidden_render"] = bool(hero) and all(bool(o.hide_render) for o in hero)
        rec["hero_hidden_viewport"] = bool(hero) and all(bool(o.hide_viewport) for o in hero)
        rec["hero_any_visible"] = bool(hero) and any(not bool(o.hide_render) for o in hero)
        rec["pcb_shown_render"] = bool(pcb_show) and all(not bool(o.hide_render) for o in pcb_show)
        rec["pcb_shown_viewport"] = bool(pcb_show) and all(not bool(o.hide_viewport) for o in pcb_show)

        # 压板底面
        if f in press_frames and press_parts:
            try:
                v = group_world_verts(press_parts, dg, use_eval=False)
                if v.shape[0] and not np.all(np.isfinite(v)):
                    ctx.setdefault("nan_events", []).append({"frame": f, "object": "HydraulicPress_Root"})
                    rec["press_z"] = None
                else:
                    rec["press_z"] = float(v[:, 2].min()) if v.shape[0] else None
            except Exception as exc:
                rec["press_z"] = None
                rec["press_err"] = repr(exc)

        # 车轮底面
        if f in wheel_frames:
            for key, ob in (("wheel_rear_z", ctx["wheel_rear"]), ("wheel_front_z", ctx["wheel_front"])):
                if ob is None:
                    rec[key] = None
                    continue
                try:
                    v = world_verts(ob, dg, use_eval=True)
                    if v.shape[0] and not np.all(np.isfinite(v)):
                        ctx.setdefault("nan_events", []).append({"frame": f, "object": ob.name})
                        rec[key] = None
                    else:
                        rec[key] = float(v[:, 2].min()) if v.shape[0] else None
                except Exception as exc:
                    rec[key] = None
                    rec[key + "_err"] = repr(exc)

        # hero 整体 min_z（抽样）
        if f in hero_frames and hero:
            try:
                rec["hero_min_z"] = group_min_z(hero, dg, use_eval=True)
            except Exception:
                rec["hero_min_z"] = None

        # 弹跳件
        if f in bouncer_frames and bouncers:
            bz = {}
            for ob in bouncers:
                try:
                    v = world_verts(ob, dg, use_eval=False)
                    bz[ob.name] = float(v[:, 2].min()) if v.shape[0] else None
                except Exception:
                    bz[ob.name] = None
            rec["bouncers"] = bz

        # LED 通道
        if f in led_frames:
            led = {}
            for ref in led_refs:
                vals = read_value_node("PCB_LED_%s_Lens" % ref, "led_%s" % ref, dg)
                node = max([v for v in vals.values() if v is not None], default=None)
                le = read_light_energy(ctx["led_points"].get(ref), dg)
                light = max([v for v in le.values() if v is not None], default=None)
                led[ref] = {"node": node, "light": light}
            spot = read_light_energy(ctx["led_spot"], dg)
            beam = read_value_node("FX_HeadlightBeam", "beam_power", dg)
            rec["led"] = led
            rec["led_spot"] = max([v for v in spot.values() if v is not None], default=None)
            rec["beam_power"] = max([v for v in beam.values() if v is not None], default=None)

        records[f] = rec
        if verbose and (i % 50 == 0):
            sys.stderr.write("[M4-AUDIT] scan %d/%d (frame %d)\n" % (i + 1, len(plan), f))
    ctx["scan_seconds"] = time.time() - t0
    ctx["scan_frames"] = plan
    return records


def _range_stats(records, frames, key):
    vals = []
    missing = []
    for f in frames:
        rec = records.get(f)
        if rec is None or key not in rec or rec[key] is None:
            missing.append(f)
            continue
        try:
            z = float(rec[key])
        except Exception:
            missing.append(f)
            continue
        if not math.isfinite(z):
            missing.append(f)
            continue
        vals.append((f, z))
    return vals, missing


def _z_range_check(records, frames, key, lo, hi):
    vals, missing = _range_stats(records, frames, key)
    if not vals:
        return None
    worst_lo = min(vals, key=lambda t: t[1])
    worst_hi = max(vals, key=lambda t: t[1])
    bad = [(f, v) for f, v in vals if v < lo or v > hi]
    return {
        "frames_checked": len(vals),
        "frames_missing": missing[:10],
        "min": {"frame": worst_lo[0], "z": _r(worst_lo[1])},
        "max": {"frame": worst_hi[0], "z": _r(worst_hi[1])},
        "violations": len(bad),
        "violation_sample": [{"frame": f, "z": _r(v)} for f, v in bad[:12]],
        "lo": lo, "hi": hi,
    }


# --------------------------------------------------------------------------- #
# C2 / C3 / C4 / C5(时间序列) 判定
# --------------------------------------------------------------------------- #
def check_nan_evaluated(scene, ctx, audit, frames):
    """在 QA 关键帧上抽查 evaluated（含形变）网格顶点 NaN，结果并入 C1-04。"""
    import numpy as np
    it = audit.items.get("C1-04")
    if it is None:
        return
    bad = []
    objs = list(ctx["hero_meshes"]) + list(ctx["pcb_meshes"]) + list(ctx["press_parts"])
    for f in frames:
        set_frame(scene, f)
        dg = get_depsgraph(scene)
        for ob in objs:
            try:
                v = world_verts(ob, dg, use_eval=True)
            except Exception:
                continue
            if v.shape[0] and not np.all(np.isfinite(v)):
                bad.append({"frame": f, "object": ob.name})
    measured = it.get("measured")
    if not isinstance(measured, dict):
        measured = {}
    measured["evaluated_frames"] = frames
    measured["evaluated_objects"] = len(objs)
    measured["evaluated_nan"] = bad[:20]
    it["measured"] = measured
    if bad:
        it["status"] = "FAIL"
        it["detail"] = (it.get("detail", "") + "；evaluated 网格在 %d 处出现 NaN/Inf" % len(bad)).strip("；")


def merge_nan_events(ctx, audit):
    """把主扫描中发现的非有限几何并入 C1-04。"""
    events = ctx.get("nan_events") or []
    if not events:
        return
    it = audit.items.get("C1-04")
    if it is None:
        return
    measured = it.get("measured")
    if not isinstance(measured, dict):
        measured = {}
    measured["scan_non_finite"] = events[:20]
    measured["scan_non_finite_count"] = len(events)
    it["measured"] = measured
    it["status"] = "FAIL"
    it["detail"] = (it.get("detail", "") + "；主扫描在 %d 处发现非有限几何" % len(events)).strip("；")


def check_c2(records, ctx, audit, step):
    def frames_of(a, b):
        return [f for f in range(a, b + 1, step)]

    rear_method = ctx["wheel_rear_method"]
    front_method = ctx["wheel_front_method"]
    if ctx["wheel_rear"] is None or ctx["wheel_front"] is None:
        for cid in ("C2-01", "C2-02", "C2-03", "C2-04", "C2-05", "C2-06"):
            audit.fail(cid, {"wheel_rear": ctx["wheel_rear"] and ctx["wheel_rear"].name,
                             "wheel_front": ctx["wheel_front"] and ctx["wheel_front"].name},
                       "找不到前后车轮网格（Hero_Pelican_Bike 中无 Wheel 网格 / 顶点组）")
        return

    lo, hi = TH["wheel_z_lo"], TH["wheel_z_hi"]
    spec_map = [
        ("C2-01", frames_of(1, 68), "wheel_rear_z", "后轮"),
        ("C2-02", frames_of(1, 68), "wheel_front_z", "前轮"),
        ("C2-03", frames_of(125, 345), "wheel_rear_z", "后轮"),
        ("C2-04", frames_of(125, 345), "wheel_front_z", "前轮"),
    ]
    for cid, frames, key, label in spec_map:
        st = _z_range_check(records, frames, key, lo, hi)
        if st is None:
            audit.fail(cid, {"frames": [frames[0], frames[-1]]}, "无有效车轮数据（evaluated 网格为空？）")
            continue
        st["wheel_mesh"] = (ctx["wheel_rear"].name if "rear" in key else ctx["wheel_front"].name)
        st["method"] = rear_method if "rear" in key else front_method
        if st["violations"] == 0:
            audit.ok(cid, st, "%s 底面 Z ∈ [%.4f, %.4f] 全程合规（min=%.4f@f%d, max=%.4f@f%d）"
                     % (label, lo, hi, st["min"]["z"], st["min"]["frame"],
                        st["max"]["z"], st["max"]["frame"]))
        else:
            audit.fail(cid, st, "%s 底面 Z 有 %d 帧越界（区间 [%.4f, %.4f]）"
                       % (label, st["violations"], lo, hi))

    # f90 wheelie
    rec = records.get(90, {})
    rz = rec.get("wheel_rear_z")
    fz = rec.get("wheel_front_z")
    if rz is None or fz is None:
        audit.fail("C2-05", {"rear_z": rz, "front_z": fz}, "f90 车轮数据缺失")
        audit.fail("C2-06", {"rear_z": rz, "front_z": fz}, "f90 车轮数据缺失")
    else:
        if lo <= rz <= hi:
            audit.ok("C2-05", {"frame": 90, "rear_z": _r(rz)}, "f90 后轮贴桌 Z=%.4f" % rz)
        else:
            audit.fail("C2-05", {"frame": 90, "rear_z": _r(rz)},
                       "f90 后轮未贴桌 Z=%.4f（需 ∈ [%.4f, %.4f]）" % (rz, lo, hi))
        if fz >= TH["wheelie_front_lift"]:
            audit.ok("C2-06", {"frame": 90, "front_z": _r(fz),
                               "lift_vs_rear": _r(fz - rz)},
                     "f90 前轮离地 Z=%.4f >= %.3f" % (fz, TH["wheelie_front_lift"]))
        else:
            audit.fail("C2-06", {"frame": 90, "front_z": _r(fz)},
                       "f90 前轮离地不足 Z=%.4f < %.3f" % (fz, TH["wheelie_front_lift"]))

    # C2-07 hero 整体
    vals, missing = _range_stats(records, [f for f in records if "hero_min_z" in records[f]],
                                 "hero_min_z")
    if not vals:
        audit.warn("C2-07", None, "无 hero 整体采样数据")
    else:
        worst = min(vals, key=lambda t: t[1])
        measured = {"samples": len(vals), "min": {"frame": worst[0], "z": _r(worst[1])},
                    "limit": TH["wheel_z_lo"]}
        if worst[1] >= TH["wheel_z_lo"]:
            audit.ok("C2-07", measured, "hero 整体最低点 Z=%.4f@f%d（零穿桌）" % (worst[1], worst[0]))
        else:
            audit.warn("C2-07", measured, "hero 整体最低点 Z=%.4f@f%d 疑似穿桌" % (worst[1], worst[0]))


def check_c3(records, ctx, audit, step):
    lo_h, hi_h = TH["press_hover_lo"], TH["press_hover_hi"]
    lo_s, hi_s = TH["press_slam_lo"], TH["press_slam_hi"]

    # C3-01 f260 悬停
    rec = records.get(260, {})
    pz = rec.get("press_z")
    if pz is None:
        audit.fail("C3-01", {"frame": 260, "press_z": None}, "f260 压板数据缺失（HydraulicPress_Root 不存在？）")
    elif lo_h <= pz <= hi_h:
        audit.ok("C3-01", {"frame": 260, "press_bottom_z": _r(pz)},
                 "f260 压板悬停 Z=%.4f ∈ [%.2f, %.2f]" % (pz, lo_h, hi_h))
    else:
        audit.fail("C3-01", {"frame": 260, "press_bottom_z": _r(pz)},
                   "f260 压板高度 Z=%.4f 不在 [%.2f, %.2f]" % (pz, lo_h, hi_h))

    # C3-02 f350..f450 贴桌
    frames = [f for f in range(350, 451, step)]
    st = _z_range_check(records, frames, "press_z", lo_s, hi_s)
    if st is None:
        audit.fail("C3-02", None, "f350..f450 压板数据缺失")
    elif st["violations"] == 0:
        audit.ok("C3-02", st, "压板底面全程贴桌（min=%.4f@f%d, max=%.4f@f%d）"
                 % (st["min"]["z"], st["min"]["frame"], st["max"]["z"], st["max"]["frame"]))
    else:
        audit.fail("C3-02", st, "压板底面有 %d 帧未贴桌" % st["violations"])

    # C3-03 f350 可见或恰切换
    r349 = records.get(349, {})
    r350 = records.get(350, {})
    r351 = records.get(351, {})
    v349 = bool(r349.get("hero_any_visible"))
    v350 = bool(r350.get("hero_any_visible"))
    v351 = bool(r351.get("hero_any_visible"))
    measured = {"f349_visible": v349, "f350_visible": v350, "f351_visible": v351}
    if v350 or (v349 and not v351):
        audit.ok("C3-03", measured, "f350 鹈鹕%s" % ("仍可见" if v350 else "恰在 f350/f351 硬切"))
    else:
        audit.fail("C3-03", measured, "f350 鹈鹕既不可见也不是恰切换（f349=%s, f350=%s, f351=%s）"
                   % (v349, v350, v351))

    # C3-04 / C3-05 f351..f900
    frames = [f for f in range(351, 901, step)]
    hero_bad = []
    pcb_bad = []
    for f in frames:
        rec = records.get(f)
        if rec is None:
            continue
        if not (rec.get("hero_hidden_render") and rec.get("hero_hidden_viewport")):
            hero_bad.append(f)
        if not (rec.get("pcb_shown_render") and rec.get("pcb_shown_viewport")):
            pcb_bad.append(f)
    measured = {"frames_checked": len(frames), "hero_leak_frames": hero_bad[:20],
                "hero_leak_count": len(hero_bad), "hero_meshes": len(ctx["hero_meshes"])}
    if not ctx["hero_meshes"]:
        audit.fail("C3-04", measured, "hero 网格集合为空，无法验证隐藏")
    elif not hero_bad:
        audit.ok("C3-04", measured, "f351..f900 鹈鹕 %d 个网格逐帧严格隐藏" % len(ctx["hero_meshes"]))
    else:
        audit.fail("C3-04", measured, "鹈鹕在 %d 帧未被严格隐藏（如 f%s）"
                   % (len(hero_bad), ", ".join(str(x) for x in hero_bad[:8])))

    measured = {"frames_checked": len(frames), "pcb_hidden_frames": pcb_bad[:20],
                "pcb_hidden_count": len(pcb_bad), "pcb_meshes": len(ctx["pcb_show_meshes"])}
    if not ctx["pcb_show_meshes"]:
        audit.fail("C3-05", measured, "真实 PCB 网格集合为空，无法验证显示")
    elif not pcb_bad:
        audit.ok("C3-05", measured, "f351..f900 真实 PCB %d 个网格逐帧严格显示" % len(ctx["pcb_show_meshes"]))
    else:
        audit.fail("C3-05", measured, "真实 PCB 在 %d 帧未严格显示（如 f%s）"
                   % (len(pcb_bad), ", ".join(str(x) for x in pcb_bad[:8])))

    # C3-06 CONSTANT 插值
    bad = []
    checked = 0
    for ob in list(ctx["hero_meshes"]) + list(ctx["pcb_show_meshes"]):
        for fc in iter_id_fcurves(ob):
            if fc.data_path not in ("hide_render", "hide_viewport"):
                continue
            checked += 1
            for kp in fc.keyframe_points:
                if kp.interpolation != 'CONSTANT':
                    bad.append({"object": ob.name, "path": fc.data_path,
                                "frame": _r(kp.co[0], 3), "interp": kp.interpolation})
                    break
    measured = {"hide_fcurves_checked": checked, "non_constant": bad[:20], "count": len(bad)}
    if checked == 0:
        audit.warn("C3-06", measured, "未找到 hide_render/hide_viewport fcurve（显隐可能是静态值）")
    elif not bad:
        audit.ok("C3-06", measured, "%d 条显隐 fcurve 全部 CONSTANT 插值" % checked)
    else:
        audit.fail("C3-06", measured,
                   "%d 条显隐 fcurve 含非 CONSTANT 插值（布尔插值会导致中间帧穿帮泄漏）" % len(bad))

    # C3-07 / C3-08 弹跳件
    rec = records.get(370, {})
    bz = rec.get("bouncers") or {}
    if not bz:
        audit.fail("C3-07", {"frame": 370, "bouncers": 0},
                   "未找到 FX_BounceSMD_* / FX_BounceSolder_* 弹跳件")
        audit.fail("C3-08", None, "未找到弹跳件")
        return
    airborne = sorted([n for n, z in bz.items() if z is not None and z >= TH["bounce_air_min"]])
    measured = {"frame": 370, "total": len(bz), "airborne": len(airborne),
                "airborne_names": airborne[:20],
                "z_mm": {n: _r(z * 1000, 3) for n, z in list(bz.items())[:20]},
                "min_air_z": TH["bounce_air_min"]}
    if len(airborne) >= TH["bounce_min_count"]:
        audit.ok("C3-07", measured, "f370 有 %d 颗弹跳件处于桌面上方（>= %d）"
                 % (len(airborne), TH["bounce_min_count"]))
    else:
        audit.fail("C3-07", measured, "f370 仅 %d 颗弹跳件离地（需 >= %d）"
                   % (len(airborne), TH["bounce_min_count"]))

    worst = None
    violations = []
    for f in sorted(records):
        bb = records[f].get("bouncers")
        if not bb:
            continue
        for n, z in bb.items():
            if z is None:
                continue
            if worst is None or z < worst[2]:
                worst = (f, n, z)
            if z < TH["bounce_floor_min"]:
                violations.append({"frame": f, "name": n, "z": _r(z)})
    measured = {"frames_checked": len([f for f in records if records[f].get("bouncers")]),
                "floor_min": TH["bounce_floor_min"],
                "worst": {"frame": worst[0], "name": worst[1], "z": _r(worst[2])} if worst else None,
                "violations": len(violations), "violation_sample": violations[:12]}
    if not violations:
        audit.ok("C3-08", measured, "全部弹跳件零穿桌（最低 Z=%.5f）" % (worst[2] if worst else 0.0))
    else:
        audit.fail("C3-08", measured, "%d 处弹跳件穿桌" % len(violations))


def check_c4(scene, ctx, audit):
    frames = [515, 540, 660, 740, 860]
    pcb = ctx["pcb_meshes"]
    press = ctx["press_parts"]
    rows = []
    bbs = []
    pcb_bad = []
    press_bad = []
    for f in frames:
        set_frame(scene, f)
        dg = get_depsgraph(scene)
        bb = group_bbox(pcb, dg, use_eval=False) if pcb else None
        pz = group_min_z(press, dg, use_eval=False) if press else None
        row = {"frame": f,
               "pcb_min_z": _r(bb[0][2]) if bb else None,
               "pcb_bbox_min": [_r(v) for v in bb[0]] if bb else None,
               "pcb_bbox_max": [_r(v) for v in bb[1]] if bb else None,
               "press_bottom_z": _r(pz)}
        rows.append(row)
        if bb is not None:
            bbs.append((bb[0], bb[1]))
        if bb is None or not (TH["pcb_z_lo"] <= bb[0][2] <= TH["pcb_z_hi"]):
            pcb_bad.append(f)
        if pz is None or pz < TH["press_exit_min"]:
            press_bad.append(f)

    measured = {"frames": rows, "z_range": [TH["pcb_z_lo"], TH["pcb_z_hi"]]}
    if not pcb:
        audit.fail("C4-01", measured, "真实 PCB 网格为空")
    elif not pcb_bad:
        audit.ok("C4-01", measured, "5 帧 PCB 底面全部贴桌（min_z=%s）"
                 % ", ".join("f%d:%.5f" % (r["frame"], r["pcb_min_z"]) for r in rows))
    else:
        audit.fail("C4-01", measured, "PCB 底面在 f%s 未贴桌" % ", ".join(str(f) for f in pcb_bad))

    measured = {"frames": rows, "press_min": TH["press_exit_min"]}
    if not press:
        audit.fail("C4-02", measured, "压板部件为空")
    elif not press_bad:
        audit.ok("C4-02", measured, "5 帧压板全部退出（z >= %.2f）" % TH["press_exit_min"])
    else:
        audit.fail("C4-02", measured, "压板在 f%s 未完全退出" % ", ".join(str(f) for f in press_bad))

    if len(bbs) >= 2:
        import numpy as np
        mins = np.array([b[0] for b in bbs])
        maxs = np.array([b[1] for b in bbs])
        drift = np.maximum(mins.max(axis=0) - mins.min(axis=0),
                           maxs.max(axis=0) - maxs.min(axis=0))
        measured = {"drift_m": [_r(v) for v in drift], "tol": TH["pcb_drift_tol"],
                    "max_drift_mm": _r(float(drift.max()) * 1000, 4)}
        if float(drift.max()) < TH["pcb_drift_tol"]:
            audit.ok("C4-03", measured, "PCB 零漂移（最大 %.4f mm）" % (float(drift.max()) * 1000))
        else:
            audit.fail("C4-03", measured, "PCB 存在漂移（最大 %.4f mm > %.4f mm）"
                       % (float(drift.max()) * 1000, TH["pcb_drift_tol"] * 1000))
    else:
        audit.fail("C4-03", None, "PCB 包围盒数据不足，无法判定漂移")


def check_c5_series(records, ctx, audit, step):
    led_refs = ctx["led_refs"]

    # ---- C5-04 f740 及之前全灭 ----
    frames = [f for f in sorted(records) if f <= 740 and "led" in records[f]]
    on = []
    for f in frames:
        rec = records[f]
        led = rec["led"]
        for ref in led_refs:
            node = led[ref]["node"]
            light = led[ref]["light"]
            if (node is not None and node > TH["led_off_eps"]) or \
               (light is not None and light > TH["led_light_off_eps"]):
                on.append({"frame": f, "ref": ref, "node": _r(node), "light": _r(light, 8)})
        if rec.get("led_spot") is not None and rec["led_spot"] > TH["led_light_off_eps"]:
            on.append({"frame": f, "ref": "D1_spot", "light": _r(rec["led_spot"], 8)})
        if rec.get("beam_power") is not None and rec["beam_power"] > TH["led_off_eps"]:
            on.append({"frame": f, "ref": "beam", "node": _r(rec["beam_power"])})
    measured = {"frames_checked": len(frames), "lit_events": len(on),
                "lit_sample": on[:12], "eps": TH["led_off_eps"]}
    if not frames:
        audit.fail("C5-04", measured, "无 LED 通道数据（PCB_LED_*_Lens 材质或 led_* 节点缺失）")
    elif not on:
        audit.ok("C5-04", measured, "f1..f740 全部 LED / 聚光 / 光束通道为 0（全灭）")
    else:
        audit.fail("C5-04", measured, "f740 之前有 %d 处 LED 通道非零（提前点亮穿帮）" % len(on))

    # ---- C5-05 f779 ----
    rec = records.get(779)
    if rec and "led" in rec:
        vals = {ref: rec["led"][ref]["node"] for ref in led_refs}
        extra = {"spot": rec.get("led_spot"), "beam": rec.get("beam_power")}
        allzero = all((v is None or v <= TH["led_off_eps"]) for v in list(vals.values()) + list(extra.values()))
        measured = {"frame": 779, "nodes": {k: _r(v) for k, v in vals.items()},
                    "spot": _r(extra["spot"], 8), "beam": _r(extra["beam"])}
        if allzero:
            audit.ok("C5-05", measured, "f779 仍全灭")
        else:
            audit.warn("C5-05", measured, "f779 已有 LED 通道非零（与 f780 DING 点亮规范不符）")
    else:
        audit.warn("C5-05", None, "f779 无 LED 数据")

    # ---- C5-06 D1/D2 常亮（f780..786 为点亮过渡，故 lit 判据自 f783 起、稳态自 f787 起）----
    frames = [f for f in sorted(records) if 783 <= f <= 900 and "led" in records[f]]
    if not frames:
        audit.fail("C5-06", None, "f783..f900 无 LED 数据")
    else:
        detail = {}
        ok_all = True
        for ref in ("D1", "D2"):
            series = [(f, records[f]["led"][ref]["node"]) for f in frames
                      if records[f]["led"][ref]["node"] is not None]
            if not series:
                detail[ref] = {"error": "无数据"}
                ok_all = False
                continue
            lit_min = min(v for _, v in series)
            steady = [(f, v) for f, v in series if f >= 787]
            s_min = min(v for _, v in steady) if steady else None
            s_max = max(v for _, v in steady) if steady else None
            rng = (s_max - s_min) if steady else None
            good = (lit_min >= TH["lit_min"] and s_min is not None
                    and s_min >= TH["steady_min"] and rng is not None
                    and rng <= TH["steady_range"])
            ok_all = ok_all and good
            detail[ref] = {"lit_min": _r(lit_min), "steady_min": _r(s_min),
                           "steady_max": _r(s_max), "steady_range": _r(rng),
                           "samples": len(series), "ok": bool(good)}
        measured = {"frames": [frames[0], frames[-1]], "refs": detail,
                    "lit_min": TH["lit_min"], "steady_min": TH["steady_min"],
                    "steady_range": TH["steady_range"]}
        if ok_all:
            audit.ok("C5-06", measured, "D1/D2 点亮后常亮（稳态 min>=%.2f）" % TH["steady_min"])
        else:
            audit.fail("C5-06", measured, "D1/D2 未满足常亮判据")

    # ---- C5-07 D3–D6 闪烁 ----
    frames = [f for f in sorted(records) if 780 <= f <= 900 and "led" in records[f]]
    if not frames:
        audit.fail("C5-07", None, "f780..f900 无 LED 数据")
    else:
        detail = {}
        ok_all = True
        series_map = {}
        for ref in ("D3", "D4", "D5", "D6"):
            series = [(f, records[f]["led"][ref]["node"]) for f in frames
                      if records[f]["led"][ref]["node"] is not None]
            series_map[ref] = series
            if len(series) < 3:
                detail[ref] = {"error": "样本不足"}
                ok_all = False
                continue
            vals = [v for _, v in series]
            vmax, vmin = max(vals), min(vals)
            amp = vmax - vmin
            mid = (vmax + vmin) / 2.0
            transitions = 0
            prev = None
            for _, v in series:
                state = v >= mid
                if prev is not None and state != prev:
                    transitions += 1
                prev = state
            good = (amp >= TH["led_blink_amp"] and vmax >= TH["led_blink_peak"]
                    and transitions >= TH["led_blink_min_transitions"])
            ok_all = ok_all and good
            detail[ref] = {"peak": _r(vmax), "valley": _r(vmin), "amplitude": _r(amp),
                           "transitions": transitions, "samples": len(series), "ok": bool(good)}
        measured = {"frames": [frames[0], frames[-1]], "refs": detail,
                    "amp_min": TH["led_blink_amp"], "peak_min": TH["led_blink_peak"],
                    "transitions_min": TH["led_blink_min_transitions"]}
        if ok_all:
            audit.ok("C5-07", measured, "D3–D6 均存在真实明暗交替闪烁")
        else:
            audit.fail("C5-07", measured, "D3–D6 闪烁判据未全部满足")

        # ---- C5-08 Phase A / B 反相 ----
        a_refs = ("D3", "D5")
        b_refs = ("D4", "D6")
        common = set(f for f, _ in series_map.get("D3", []))
        for r in a_refs + b_refs:
            common &= set(f for f, _ in series_map.get(r, []))
        a_hi = b_hi = 0
        for f in sorted(common):
            a = sum(records[f]["led"][r]["node"] for r in a_refs) / 2.0
            b = sum(records[f]["led"][r]["node"] for r in b_refs) / 2.0
            if a - b > 0.2:
                a_hi += 1
            elif b - a > 0.2:
                b_hi += 1
        measured = {"frames_compared": len(common), "a_brighter": a_hi, "b_brighter": b_hi}
        if a_hi >= 3 and b_hi >= 3:
            audit.ok("C5-08", measured, "Phase A / Phase B 存在反相交替（A 亮 %d 帧 / B 亮 %d 帧）"
                     % (a_hi, b_hi))
        else:
            audit.warn("C5-08", measured, "Phase A / B 反相不明显（A 亮 %d 帧 / B 亮 %d 帧）"
                       % (a_hi, b_hi))


def check_c5_alignment(scene, ctx, contract, audit):
    """C5-01/02/03：LED 发光锚点 vs film_spec.PCB_COMPONENTS_WORLD。"""
    spec = contract["spec"]
    world = spec.get("PCB_COMPONENTS_WORLD", {})
    frames = [740, 860]
    lens_err = {}
    point_err = {}
    foot_err = {}
    worst_lens = (0.0, None)
    worst_point = (0.0, None)
    missing = []
    lens_info = {}

    for f in frames:
        set_frame(scene, f)
        dg = get_depsgraph(scene)
        for ref in ctx["led_refs"]:
            exp = world.get(ref)
            if exp is None:
                missing.append(ref)
                continue
            emp = find_object(ref)
            mesh_ob = None
            if emp is not None:
                for ch in emp.children:
                    if ch.type == 'MESH':
                        mesh_ob = ch
                        break
                if mesh_ob is None:
                    for ch in emp.children_recursive:
                        if ch.type == 'MESH':
                            mesh_ob = ch
                            break
            if mesh_ob is None:
                missing.append(ref)
                continue
            lc, nfaces = lens_center(mesh_ob, 0)
            if lc is None:
                missing.append(ref)
                continue
            err = math.hypot(lc[0] - float(exp[0]), lc[1] - float(exp[1]))
            lens_err.setdefault(ref, {})[f] = err
            worst = lens_err[ref].get("worst", 0.0)
            if err > worst:
                lens_err[ref]["worst"] = err
            if err > worst_lens[0]:
                worst_lens = (err, ref)
            lens_info.setdefault(ref, {})[f] = {
                "lens_center": [_r(lc[0]), _r(lc[1]), _r(lc[2])],
                "manifest": [_r(exp[0]), _r(exp[1]), _r(exp[2])],
                "err_mm": _r(err * 1000, 4), "lens_faces": nfaces,
                "mesh": mesh_ob.name,
            }
            pt = ctx["led_points"].get(ref)
            if pt is not None:
                p = pt.matrix_world.translation
                e2 = math.hypot(p.x - float(exp[0]), p.y - float(exp[1]))
                point_err.setdefault(ref, {})[f] = e2
                if e2 > point_err[ref].get("worst", 0.0):
                    point_err[ref]["worst"] = e2
                if e2 > worst_point[0]:
                    worst_point = (e2, ref)
            if emp is not None:
                fp = emp.matrix_world.translation
                e3 = math.hypot(fp.x - float(exp[0]), fp.y - float(exp[1]))
                foot_err.setdefault(ref, {})[f] = e3
                if e3 > foot_err[ref].get("worst", 0.0):
                    foot_err[ref]["worst"] = e3

    tol = TH["led_align_tol"]
    measured = {"frames": frames, "tolerance_m": tol,
                "per_ref_err_mm": {r: {str(f): _r(v * 1000, 4) for f, v in d.items()
                                       if isinstance(f, int)} for r, d in lens_err.items()},
                "worst": {"ref": worst_lens[1], "err_mm": _r(worst_lens[0] * 1000, 4)},
                "detail": lens_info}
    if missing:
        audit.fail("C5-01", measured, "缺少 LED 几何：%s" % ", ".join(sorted(set(missing))))
    elif worst_lens[0] <= tol:
        audit.ok("C5-01", measured, "6 颗 LED 透镜锚点最大偏差 %.3f mm <= 2 mm" % (worst_lens[0] * 1000))
    else:
        audit.fail("C5-01", measured, "LED 透镜锚点偏差超限：%s %.3f mm > 2 mm"
                   % (worst_lens[1], worst_lens[0] * 1000))

    measured = {"frames": frames, "tolerance_m": tol,
                "per_ref_err_mm": {r: {str(f): _r(v * 1000, 4) for f, v in d.items()
                                       if isinstance(f, int)} for r, d in point_err.items()},
                "worst": {"ref": worst_point[1], "err_mm": _r(worst_point[0] * 1000, 4)}}
    if not point_err:
        audit.fail("C5-02", measured, "未找到 LED_D{n}_Point 点光源对象")
    elif worst_point[0] <= tol:
        audit.ok("C5-02", measured, "6 颗 LED 点光源最大偏差 %.3f mm <= 2 mm" % (worst_point[0] * 1000))
    else:
        audit.fail("C5-02", measured, "LED 点光源偏差超限：%s %.3f mm > 2 mm"
                   % (worst_point[1], worst_point[0] * 1000))

    measured = {"per_ref_err_mm": {r: _r(d.get("worst", 0.0) * 1000, 4) for r, d in foot_err.items()}}
    audit.warn("C5-03", measured, "footprint 参考偏差（仅记录）")


def check_c6(scene, ctx, contract, audit):
    import numpy as np
    spec = contract["spec"]
    world = spec.get("PCB_COMPONENTS_WORLD", {})
    usbc = ctx["usbc"]
    cap = ctx["ldr_cap"]

    # ---- C6-01 USB-C ----
    j1 = world.get("J1")
    if usbc is None or j1 is None:
        audit.fail("C6-01", {"usbc": usbc and usbc.name, "j1": j1},
                   "Prop_USBC_Cable 或 J1 契约坐标缺失")
    else:
        rows = []
        worst = 0.0
        for f in (735, 740, 860):
            set_frame(scene, f)
            dg = get_depsgraph(scene)
            origin = usbc.matrix_world.translation
            M = np.array(usbc.matrix_world, dtype=np.float64)
            lv = local_verts(usbc)
            if lv.shape[0]:
                ymax = float(lv[:, 1].max())
                mask = lv[:, 1] >= ymax - 1e-6
                with np.errstate(all="ignore"):
                    front_pts = lv[mask] @ M[:3, :3].T + M[:3, 3]
                front = front_pts.mean(axis=0)
            else:
                front = np.array([origin.x, origin.y, origin.z])
            d_origin = math.sqrt((origin.x - j1[0]) ** 2 + (origin.y - j1[1]) ** 2 + (origin.z - j1[2]) ** 2)
            d_front = math.sqrt((front[0] - j1[0]) ** 2 + (front[1] - j1[1]) ** 2 + (front[2] - j1[2]) ** 2)
            d = max(d_origin, d_front)
            worst = max(worst, d)
            rows.append({"frame": f, "origin": [_r(origin.x), _r(origin.y), _r(origin.z)],
                         "mesh_front": [_r(front[0]), _r(front[1]), _r(front[2])],
                         "j1": [_r(j1[0]), _r(j1[1]), _r(j1[2])],
                         "dist_origin_mm": _r(d_origin * 1000, 4),
                         "dist_front_mm": _r(d_front * 1000, 4),
                         "hidden": bool(usbc.hide_render)})
        measured = {"frames": rows, "tolerance_m": TH["usbc_tol"],
                    "worst_mm": _r(worst * 1000, 4)}
        if worst <= TH["usbc_tol"]:
            audit.ok("C6-01", measured, "USB-C 前端距 J1 最大 %.3f mm <= 5 mm" % (worst * 1000))
        else:
            audit.fail("C6-01", measured, "USB-C 前端距 J1 最大 %.3f mm > 5 mm" % (worst * 1000))

    # ---- C6-02 / C6-03 LDR 帽 ----
    ldr = world.get("LDR1")
    if cap is None or ldr is None:
        audit.fail("C6-02", {"cap": cap and cap.name, "ldr1": ldr}, "Prop_LDR_Cap 或 LDR1 契约坐标缺失")
        audit.fail("C6-03", None, "Prop_LDR_Cap 缺失")
        return
    off = spec.get("PCB_OFFSET_WORLD", (-0.146817, 0.103443, 0.003350))
    thickness = 0.0016
    manifest = contract.get("manifest")
    if manifest and isinstance(manifest.get("thickness_mm"), (int, float)):
        thickness = float(manifest["thickness_mm"]) / 1000.0
    board_top = float(off[2]) + thickness

    rows = []
    worst_c = 0.0
    z_bad = []
    for f in (775, 860):
        set_frame(scene, f)
        dg = get_depsgraph(scene)
        v = world_verts(cap, dg, use_eval=False)
        origin = cap.matrix_world.translation
        if v.shape[0]:
            cxy = ((v[:, 0].min() + v[:, 0].max()) / 2.0, (v[:, 1].min() + v[:, 1].max()) / 2.0)
            zmin = float(v[:, 2].min())
        else:
            cxy = (origin.x, origin.y)
            zmin = float(origin.z)
        d = math.hypot(cxy[0] - ldr[0], cxy[1] - ldr[1])
        d_origin = math.hypot(origin.x - ldr[0], origin.y - ldr[1])
        worst_c = max(worst_c, d, d_origin)
        ok_z = TH["cap_floor_min"] <= zmin <= board_top + TH["cap_seat_above"]
        if not ok_z:
            z_bad.append(f)
        rows.append({"frame": f, "cap_center": [_r(cxy[0]), _r(cxy[1])],
                     "origin_xy": [_r(origin.x), _r(origin.y)],
                     "ldr1": [_r(ldr[0]), _r(ldr[1]), _r(ldr[2])],
                     "dist_mm": _r(d * 1000, 4), "dist_origin_mm": _r(d_origin * 1000, 4),
                     "cap_min_z": _r(zmin), "board_top_z": _r(board_top),
                     "hidden": bool(cap.hide_render), "z_ok": bool(ok_z)})
    measured = {"frames": rows, "tolerance_m": TH["ldr_tol"], "worst_mm": _r(worst_c * 1000, 4)}
    if worst_c <= TH["ldr_tol"]:
        audit.ok("C6-02", measured, "遮光帽中心距 LDR1 最大 %.3f mm <= 4 mm" % (worst_c * 1000))
    else:
        audit.fail("C6-02", measured, "遮光帽中心距 LDR1 最大 %.3f mm > 4 mm" % (worst_c * 1000))

    measured = {"frames": rows, "board_top_z": _r(board_top),
                "z_range": [TH["cap_floor_min"], _r(board_top + TH["cap_seat_above"])]}
    if not z_bad:
        audit.ok("C6-03", measured, "遮光帽底面贴板且零穿桌")
    else:
        audit.fail("C6-03", measured, "遮光帽底面在 f%s 未贴板或穿桌" % ", ".join(str(f) for f in z_bad))


# --------------------------------------------------------------------------- #
# C7 关键帧构图
# --------------------------------------------------------------------------- #
def _subject_ndc(scene, cam, pts, lo, hi):
    import numpy as np
    if pts.shape[0] == 0:
        return None
    x, y, z = ndc_points(scene, cam, pts)
    finite = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    if not bool(np.any(finite)):
        return {"verts": int(pts.shape[0]), "error": "全部顶点投影非有限（NaN/Inf）",
                "outside": int(pts.shape[0]), "outside_ratio": 1.0,
                "behind_camera": 0, "level": None}
    front = z > 0
    inside = finite & front & (x >= lo) & (x <= hi) & (y >= lo) & (y <= hi)
    out = {
        "verts": int(pts.shape[0]),
        "ndc_min": [_r(np.nanmin(x[finite]), 4), _r(np.nanmin(y[finite]), 4)],
        "ndc_max": [_r(np.nanmax(x[finite]), 4), _r(np.nanmax(y[finite]), 4)],
        "depth_min": _r(np.nanmin(z[finite]), 5),
        "depth_max": _r(np.nanmax(z[finite]), 5),
        "outside": int((~inside).sum()),
        "outside_ratio": _r(float((~inside).sum()) / float(pts.shape[0]), 5),
        "behind_camera": int((~front).sum()),
        "non_finite": int((~finite).sum()),
    }
    if out["outside"]:
        bad = np.where(~inside)[0]
        out["outside_sample"] = [
            {"ndc": [_r(x[i], 4), _r(y[i], 4)], "depth": _r(z[i], 5)} for i in bad[:6]]
    return out


def check_c7(scene, ctx, contract, audit):
    import numpy as np
    spec = contract["spec"]
    qa = list(spec.get("QA_KEYFRAMES", [90, 260, 370, 540, 740, 860]))
    lo, hi = TH["ndc_lo"], TH["ndc_hi"]

    hero = ctx["hero_meshes"]
    pcb = ctx["pcb_meshes"]
    ram = [o for o in (ctx["press_ram"], ctx["press_band"]) if o is not None]
    flange = ([ctx["press_flange"]] if ctx["press_flange"] is not None else []) + list(ctx["press_bolts"])
    upper = ctx["press_upper"]
    usbc = ctx["usbc"]
    cap = ctx["ldr_cap"]

    # 帧 -> (check_id, [(主体名, 对象列表, use_eval, 级别)])
    plan = {
        90: ("C7-01", [("hero", hero, True, "FAIL")]),
        260: ("C7-02", [("hero", hero, True, "FAIL"), ("press_ram", ram, False, "FAIL"),
                        ("press_flange", flange, False, "WARN"), ("press_upper", upper, False, "WARN")]),
        370: ("C7-03", [("press_ram", ram, False, "FAIL"), ("press_flange", flange, False, "WARN"),
                        ("press_upper", upper, False, "WARN"),
                        ("bouncers", ctx["bouncers"], False, "WARN"),
                        ("sparks", ctx["sparks"], False, "WARN"),
                        ("smoke", ctx["smokes"], False, "WARN")]),
        540: ("C7-04", [("pcb", pcb, False, "FAIL")]),
        740: ("C7-05", [("pcb", pcb, False, "FAIL"), ("usbc_plug", [usbc] if usbc else [], False, "FAIL")]),
        860: ("C7-06", [("pcb", pcb, False, "FAIL"), ("ldr_cap", [cap] if cap else [], False, "FAIL"),
                        ("usbc_plug", [usbc] if usbc else [], False, "FAIL"),
                        ("led_points", [o for o in ctx["led_points"].values() if o is not None],
                         False, "WARN")]),
    }

    cam_rows = []
    warn_rows = []
    with _ResOverride(scene, spec.get("WIDTH", 1920), spec.get("HEIGHT", 1080)):
        for f in qa:
            set_frame(scene, f)
            dg = get_depsgraph(scene)
            cam = active_camera(scene, f)
            cam_rows.append({"frame": f, "camera": cam.name if cam else None,
                             "camera_type": cam.data.type if cam else None,
                             "lens_mm": _r(cam.data.lens, 3) if cam else None})
            if cam is None:
                cid = plan.get(f, (None, []))[0]
                if cid:
                    audit.fail(cid, {"frame": f, "camera": None}, "f%d 无激活相机" % f)
                continue
            cid, subjects = plan.get(f, (None, []))
            measured = {"frame": f, "camera": cam.name, "safe": [lo, hi], "subjects": {}}
            hard_bad = []
            for name, objs, use_eval, level in subjects:
                objs = [o for o in objs if o is not None]
                if name == "usbc_plug" and objs:
                    ob = objs[0]
                    lv = local_verts(ob)
                    M = np.array(ob.matrix_world, dtype=np.float64)
                    mask = lv[:, 1] >= -0.020
                    if mask.any():
                        with np.errstate(all="ignore"):
                            pts = lv[mask] @ M[:3, :3].T + M[:3, 3]
                    else:
                        pts = group_world_verts(objs, dg, use_eval=False)
                elif name == "led_points":
                    pts = np.array([[o.matrix_world.translation.x,
                                     o.matrix_world.translation.y,
                                     o.matrix_world.translation.z] for o in objs],
                                   dtype=np.float64).reshape(-1, 3)
                else:
                    pts = group_world_verts(objs, dg, use_eval=use_eval)
                res = _subject_ndc(scene, cam, pts, lo, hi)
                if res is None:
                    measured["subjects"][name] = {"error": "无顶点", "level": level}
                    if level == "FAIL":
                        hard_bad.append(name)
                    continue
                res["level"] = level
                measured["subjects"][name] = res
                if level == "FAIL" and res["outside"] > 0:
                    hard_bad.append(name)
                if level == "WARN":
                    warn_rows.append({"frame": f, "subject": name, "camera": cam.name,
                                      "ndc_min": res["ndc_min"], "ndc_max": res["ndc_max"],
                                      "outside": res["outside"], "verts": res["verts"]})
            if cid:
                if hard_bad:
                    audit.fail(cid, measured, "f%d 主体出画/裁切：%s" % (f, ", ".join(hard_bad)))
                else:
                    audit.ok(cid, measured, "f%d 主体全部落在 NDC [%.2f, %.2f] 安全区内" % (f, lo, hi))

    missing_cam = [r["frame"] for r in cam_rows if r["camera"] is None]
    measured = {"cameras": cam_rows, "missing": missing_cam}
    if missing_cam:
        audit.fail("C7-07", measured, "f%s 无激活相机" % ", ".join(str(f) for f in missing_cam))
    else:
        audit.ok("C7-07", measured, "6 张关键帧均有激活相机")

    audit.warn("C7-08", {"secondary_subjects": warn_rows}, "次要主体 NDC 明细（仅记录）")


# --------------------------------------------------------------------------- #
# 报告
# --------------------------------------------------------------------------- #
def _json_default(o):
    try:
        import numpy as np
        if isinstance(o, np.generic):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
    except Exception:
        pass
    if hasattr(o, "__float__"):
        try:
            return float(o)
        except Exception:
            pass
    return str(o)


def print_summary(items, quiet=False):
    if quiet:
        return
    for it in items:
        line = "[%-4s] %-6s %s" % (it["status"], it["id"], it["title"])
        if it.get("detail"):
            line += " | " + it["detail"]
        print(line)


def _print_totals(items, quiet, elapsed, exit_code):
    if quiet:
        return
    print("[M4-AUDIT] PASS=%d FAIL=%d WARN=%d SKIP=%d  (%.1fs) -> exit %d"
          % (sum(1 for it in items if it["status"] == "PASS"),
             sum(1 for it in items if it["status"] == "FAIL"),
             sum(1 for it in items if it["status"] == "WARN"),
             sum(1 for it in items if it["status"] == "SKIP"),
             elapsed, exit_code))


def build_argparser():
    lines = []
    for c in CHECKS:
        lines.append("  %-6s [%-4s] %-14s %s" % (c["id"], c["level"], c["cat"], c["title"]))
    checklist = "\n".join(lines)
    epilog = (
        "完整检查项清单（%d 项）：\n%s\n\n"
        "退出码：0 = 零 FAIL；1 = 存在 FAIL。WARN/SKIP 不影响退出码（--strict-warn 除外）。\n"
        "在 Blender 内运行：blender -b --factory-startup -P contact_audit.py -- --blend X --report Y\n"
    ) % (len(CHECKS), checklist)

    p = argparse.ArgumentParser(
        prog=TOOL_NAME,
        description=("M4-AUDIT-07 独立纯 CPU 物理接触 / 真实 PCB 对齐 / 6 关键帧构图硬质检器 "
                     "(v%s，只读、零渲染、零 GPU)" % TOOL_VERSION),
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--blend", default=None, help="待审计 .blend 路径（缺省用当前已打开文件或 film_spec.BLEND_PATH）")
    p.add_argument("--report", default=None, help="JSON 报告输出路径（缺省只打印摘要，不写文件）")
    p.add_argument("--only", default=None, help="只跑指定类别，逗号分隔，如 C1,C2,C7")
    p.add_argument("--sample-step", type=int, default=1, help="主扫描帧步长（默认 1 = 逐帧全扫）")
    p.add_argument("--hero-scan-step", type=int, default=10, help="hero 整体 min_z 抽样步长（默认 10）")
    p.add_argument("--safe-margin", default="0.03,0.97", help="NDC 安全区，默认 0.03,0.97")
    p.add_argument("--strict-warn", action="store_true", help="WARN 也计入失败（退出码 1）")
    p.add_argument("--list-checks", action="store_true", help="打印完整检查项清单后退出 0（无需 bpy）")
    p.add_argument("--json", action="store_true", help="把完整 JSON 报告打印到 stdout")
    p.add_argument("--quiet", action="store_true", help="不打印逐项摘要")
    p.add_argument("--verbose", action="store_true", help="打印扫描进度到 stderr")
    return p


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
        if "--" in sys.argv:
            argv = sys.argv[sys.argv.index("--") + 1:]
    parser = build_argparser()
    args = parser.parse_args(argv)

    if args.list_checks:
        for c in CHECKS:
            print("%-6s [%-4s] %-14s %s" % (c["id"], c["level"], c["cat"], c["title"]))
            print("       判据: %s" % c.get("expect", ""))
        print("共 %d 项检查（FAIL 级 %d 项）。"
              % (len(CHECKS), sum(1 for c in CHECKS if c["level"] == "FAIL")))
        return 0

    try:
        lo_s, hi_s = args.safe_margin.split(",")
        TH["ndc_lo"] = float(lo_s)
        TH["ndc_hi"] = float(hi_s)
    except Exception:
        print("[M4-AUDIT] --safe-margin 格式应为 lo,hi", file=sys.stderr)
        return 2

    only = [s.strip() for s in args.only.split(",") if s.strip()] if args.only else None
    audit = Audit(only)
    t_start = time.time()

    contract, warns = load_contract()
    spec = contract["spec"]
    if warns:
        for w in warns:
            sys.stderr.write("[M4-AUDIT][WARN] %s\n" % w)
    if spec.get("source") == "fallback":
        audit.warn("C0-02", {"source": "fallback"}, "film_spec.py 未能加载，已使用内置回退常量")
    else:
        audit.ok("C0-02", {"source": spec.get("source")}, "film_spec 契约已加载")
    if contract["manifest"] is None:
        audit.warn("C0-03", {"path": contract["manifest_path"]}, "components_manifest.json 未能加载")
    else:
        audit.ok("C0-03", {"path": contract["manifest_path"],
                           "components": len(contract["manifest"].get("components", []))},
                 "components_manifest.json 已加载")

    # ---- import bpy ----
    try:
        import bpy  # noqa: F401,WPS433
    except Exception as exc:
        audit.force("C0-01", "FAIL", measured={"error": repr(exc)},
                    detail="无法 import bpy：请在 Blender 内运行（blender -b -P contact_audit.py -- ...）")
        items = audit.finalize()
        print_summary(items, args.quiet)
        _print_totals(items, args.quiet, time.time() - t_start, 1)
        _write_report(args, items, {"blend": args.blend, "error": "no bpy"}, 1, time.time() - t_start)
        return 1

    # ---- 打开 blend ----
    blend = args.blend or bpy.data.filepath or spec.get("BLEND_PATH") or ""
    scene = None
    err = None
    if not blend:
        err = "未指定 --blend，当前也没有已打开的 .blend，且 film_spec.BLEND_PATH 为空"
    elif not os.path.isfile(blend):
        err = "blend 文件不存在：%s" % blend
    else:
        try:
            if os.path.abspath(blend) != os.path.abspath(bpy.data.filepath or ""):
                bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
            scene = bpy.context.scene
            if scene is None:
                scene = bpy.data.scenes[0]
        except Exception as exc:
            err = repr(exc)
            scene = None
    if scene is None:
        audit.force("C0-01", "FAIL", measured={"blend": blend, "error": err},
                    detail="blend 无法打开：%s" % err)
        items = audit.finalize()
        print_summary(items, args.quiet)
        _print_totals(items, args.quiet, time.time() - t_start, 1)
        _write_report(args, items, {"blend": blend, "error": err}, 1, time.time() - t_start)
        return 1
    audit.ok("C0-01", {"blend": bpy.data.filepath or blend, "scene": scene.name,
                       "objects": len(bpy.data.objects), "frame": scene.frame_current},
             "blend 已载入")
    audit.force("C0-01", "PASS", measured={"blend": bpy.data.filepath or blend,
                                          "scene": scene.name,
                                          "objects": len(bpy.data.objects),
                                          "frame": scene.frame_current},
                detail="blend 已载入")

    ctx = resolve_scene(scene, spec)
    step = max(1, int(args.sample_step))
    hero_step = max(1, int(args.hero_scan_step))

    # ---- C1 静态 ----
    check_c1_static(scene, ctx, contract, audit)
    check_pcb_geometry(scene, ctx, contract, audit, 540)
    check_nan_evaluated(scene, ctx, audit, list(spec.get("QA_KEYFRAMES", [90, 260, 370, 540, 740, 860])))

    # ---- 主扫描 ----
    records = main_scan(scene, ctx, audit, step, hero_step, verbose=args.verbose)
    merge_nan_events(ctx, audit)

    check_c2(records, ctx, audit, step)
    check_c3(records, ctx, audit, step)
    check_c4(scene, ctx, audit)
    check_c5_series(records, ctx, audit, step)
    check_c5_alignment(scene, ctx, contract, audit)
    check_c6(scene, ctx, contract, audit)
    check_c7(scene, ctx, contract, audit)

    items = audit.finalize()
    n_fail = sum(1 for it in items if it["status"] == "FAIL")
    n_warn = sum(1 for it in items if it["status"] == "WARN")
    n_pass = sum(1 for it in items if it["status"] == "PASS")
    n_skip = sum(1 for it in items if it["status"] == "SKIP")
    exit_code = 1 if (n_fail > 0 or (args.strict_warn and n_warn > 0)) else 0

    env = {
        "blender_version": bpy.app.version_string,
        "python": sys.version.split()[0],
        "blend": bpy.data.filepath or blend,
        "scene": scene.name,
        "objects": len(bpy.data.objects),
        "scan_frames": len(records),
        "scan_step": step,
        "scan_seconds": _r(ctx.get("scan_seconds", 0.0), 3),
        "safe_ndc": [TH["ndc_lo"], TH["ndc_hi"]],
    }
    print_summary(items, args.quiet)
    _print_totals(items, args.quiet, time.time() - t_start, exit_code)
    _write_report(args, items, env, exit_code, time.time() - t_start)
    return exit_code


def _write_report(args, items, env, exit_code, elapsed):
    summary = {
        "total": len(items),
        "pass": sum(1 for it in items if it["status"] == "PASS"),
        "fail": sum(1 for it in items if it["status"] == "FAIL"),
        "warn": sum(1 for it in items if it["status"] == "WARN"),
        "skip": sum(1 for it in items if it["status"] == "SKIP"),
    }
    report = {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "elapsed_seconds": _r(elapsed, 3),
        "environment": _conv(env),
        "thresholds": _conv(TH),
        "summary": summary,
        "exit_code": exit_code,
        "checks": items,
    }
    if args.report:
        try:
            d = os.path.dirname(os.path.abspath(args.report))
            if d and not os.path.isdir(d):
                os.makedirs(d, exist_ok=True)
            with open(args.report, "w") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2, default=_json_default)
            if not args.quiet:
                print("[M4-AUDIT] 报告已写入 %s" % args.report)
        except Exception as exc:
            sys.stderr.write("[M4-AUDIT][ERROR] 报告写入失败: %r\n" % (exc,))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=_json_default))
    return report


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover
        import traceback
        traceback.print_exc()
        sys.stderr.write("[M4-AUDIT][FATAL] %r\n" % (exc,))
        sys.exit(1)
