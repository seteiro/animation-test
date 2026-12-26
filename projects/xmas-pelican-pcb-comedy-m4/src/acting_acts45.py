#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M4-ACT45-05 · 五幕喜剧后半程表演模块（Acts 4–5，帧 451..900）

Act 4（f451–660）反转揭晓：压板泄压抬升退出画面，残余松香烟散尽，硬切后的真实
`xmas_pelican.glb` 平躺在暖橡木桌面上（pcb_root 零漂移）。
Act 5（f661–900）通电高光：背景圣诞 Bokeh 拉升、USB-C 线缆插入尾部 J1（CLICK @ f735）、
哑光黑金属遮光帽扣住胸口 LDR1（CLINK @ f775）、DING! @ f780 六颗真实 LED 点亮并按
圣诞节拍交替闪烁（含验收帧 f860 六颗全亮）。

约束：
* 只写帧 [451, 900] 的关键帧，绝不触碰 film_spec.py 或其他文件；
* 全程零 Python Driver（关键帧 + CONSTANT/LINEAR 插值）；
* 严格读取 film_spec 的 ACTS / BEATS / PCB_COMPONENTS_WORLD / PRESS_CONTRACT。

导出入口::

    info = animate_acts45(scene, hero_assets, stage_assets)
"""
import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import film_spec as SPEC  # noqa: E402  (frozen contract, read-only)

try:  # 真实舞台模块（Blender 内）
    from mod_workbench_press_pcb import (  # noqa: E402
        set_pcb_leds, set_bokeh_power, set_impact_fx,
    )
    HAVE_STAGE_API = True
    STAGE_IMPORT_ERROR = None
except Exception as exc:  # 纯 Python mock 自测（无 bpy）时走 fallback
    HAVE_STAGE_API = False
    STAGE_IMPORT_ERROR = repr(exc)

    def _fb_key(target, path, value, frame):
        try:
            setattr(target, path, value)
        except Exception:
            pass
        try:
            target.keyframe_insert(path, frame=frame)
        except Exception:
            pass

    def set_pcb_leds(assets, frame, steady_power, phase_a, phase_b):
        """fallback：仅记录调用 + 对 mock 目标写关键帧。"""
        assets.setdefault("_calls", []).append(
            ("leds", frame, float(steady_power), float(phase_a), float(phase_b)))
        for ref, p in (("D1", steady_power), ("D2", steady_power), ("D3", phase_a),
                       ("D5", phase_a), ("D4", phase_b), ("D6", phase_b)):
            node = (assets.get("_led_nodes") or {}).get(ref)
            if node is not None:
                _fb_key(node.outputs[0], "default_value", float(p), frame)
            lo = (assets.get("_led_lights") or {}).get("%s_point" % ref)
            if lo is not None and getattr(lo, "data", None) is not None:
                _fb_key(lo.data, "energy", float(p), frame)
        beam = (assets.get("nodes") or {}).get("beam_power")
        if beam is not None:
            _fb_key(beam.outputs[0], "default_value", float(steady_power), frame)

    def set_bokeh_power(assets, frame, power):
        assets.setdefault("_calls", []).append(("bokeh", frame, float(power)))
        node = (assets.get("nodes") or {}).get("bokeh_power")
        if node is not None:
            _fb_key(node.outputs[0], "default_value", float(power), frame)

    def set_impact_fx(assets, frame, spark_t, smoke_t):
        assets.setdefault("_calls", []).append(("fx", frame, float(spark_t), float(smoke_t)))
        for ob in list(assets.get("sparks", [])) + list(assets.get("smokes", [])):
            _fb_key(ob, "scale", (0.0, 0.0, 0.0), frame)
            _fb_key(ob, "location", (0.0, 0.0, 0.0), frame)
        for key, val in (("smoke_alpha", 0.0), ("spark_strength", 0.0)):
            node = (assets.get("nodes") or {}).get(key)
            if node is not None:
                _fb_key(node.outputs[0], "default_value", float(val), frame)

try:  # 可选：确保真实 PCB 在 Act 4/5 全程可见（set_pcb_leds 依赖 _state["pcb_visible"]）
    from mod_workbench_press_pcb import set_pcb_visible  # noqa: E402
except Exception:  # pragma: no cover
    set_pcb_visible = None

try:  # 可选：Act 4/5 初始把 USB-C 线缆 / 遮光帽一起隐藏（对齐 mod 契约）
    from mod_workbench_press_pcb import set_act5_props_visible  # noqa: E402
except Exception:  # pragma: no cover
    set_act5_props_visible = None

try:  # 可选：确保鹈鹕在 Act 4/5 保持隐藏，绝不穿帮
    from mod_pelican_bike import set_pelican_visible  # noqa: E402
except Exception:  # pragma: no cover
    set_pelican_visible = None


# --------------------------------------------------------------------------- #
# 帧契约（严格取自 film_spec）
# --------------------------------------------------------------------------- #
F_START = int(SPEC.ACTS["act4_reveal"][0])        # 451
F_END = int(SPEC.ACTS["act5_poweron"][1])         # 900
F_HANDOVER = F_START - 1                          # 450（acts123 交接帧）

BEATS = SPEC.BEATS
F_PRESS_LIFT = int(BEATS["press_lift_start"])     # 451
F_PRESS_EXIT = int(BEATS["press_exit_top"])       # 515
F_REVEAL_PEAK = int(BEATS["reveal_macro_peak"])   # 540
F_NIGHT = int(BEATS["night_shift_start"])         # 661
F_USBC_START = int(BEATS["usbc_slide_start"])     # 690
F_USBC_CLICK = int(BEATS["usbc_click"])           # 735
F_CAP_START = int(BEATS["ldr_cap_start"])         # 745
F_CAP_SEAT = int(BEATS["ldr_cap_seat"])           # 775
F_DING = int(BEATS["magic_ding_leds_on"])         # 780
F_FINALE = int(BEATS["finale_end"])               # 900

PRESS_PARKED_Z = float(SPEC.PRESS_CONTRACT["parked_z"])   # 0.340

# 泄压缓起（f451..f460）：抬 1.2cm + 微小气压回弹
PRESS_RELIEF = (
    (451, 0.0000), (452, 0.0004), (453, 0.0014), (454, 0.0030), (455, 0.0050),
    (456, 0.0072), (457, 0.0094), (458, 0.0114), (459, 0.0132), (460, 0.0120),
)
PRESS_RELIEF_END = 460
PRESS_RELIEF_Z = 0.0120

SMOKE_CLEAR_END = 475          # f451..f475 残余松香烟散尽
SMOKE_ALPHA_GAIN = 0.82        # 与 mod_workbench_press_pcb.set_impact_fx 一致

USBC_FAR_Y = -0.35             # f451..f689 画外远端
USBC_APPROACH = 0.14           # f690 位于 J1 正前方 -Y 0.14m
USBC_ALIGN_FRAME = 731         # f731 对口（插头前端顶在母座前端面）
USBC_PAUSE_FRAME = 732         # 停顿 1 帧
USBC_OVERSHOOT = 0.0010        # 1mm 微回弹

CAP_FAR_Z = 0.25               # f451..f744 画外高空
CAP_DROP = 0.12                # f745 从 LDR1 正上方 +0.12m 降落
CAP_SOFT_END = 772             # smoothstep 段终点
CAP_SOFT_REST = 0.0060         # f772 剩余高度
CAP_PRESS = ((773, 0.0040), (774, 0.0016))   # 最后 2 帧干脆压实

BOKEH_FROM = 0.35
BOKEH_TO = 1.15
BOKEH_END = 740                # f661..f740 平滑拉升

LED_PEAK = 1.15
LED_LOW = 0.18
LED_STEADY_ON = (
    (780, 0.30), (781, 0.72), (782, 1.15), (783, 1.12),
    (784, 1.06), (785, 1.02), (786, 1.00),
)
LED_BEAT = 15                  # 每 15 帧一次相位切换（≈2Hz 交替）
LED_CROSS = (0.90, 0.85)       # 切换瞬间两组齐亮（避免死黑）
LED_MID = 0.30                 # 过渡中间值
LED_F860_SEGMENT = 855         # f855..f869 段：保证验收帧 f860 六颗全亮

QA_FRAMES = tuple(int(f) for f in getattr(SPEC, "QA_KEYFRAMES", ()))


def _assert_contract():
    """严格校验本模块硬编码帧与 film_spec 契约一致（防止契约漂移）。"""
    if F_PRESS_LIFT != F_START:
        raise ValueError("BEATS.press_lift_start(%d) != ACTS.act4_reveal 起始帧(%d)"
                         % (F_PRESS_LIFT, F_START))
    if F_FINALE != F_END:
        raise ValueError("BEATS.finale_end(%d) != ACTS.act5_poweron 结束帧(%d)"
                         % (F_FINALE, F_END))
    if PRESS_RELIEF[0][0] != F_START or PRESS_RELIEF[0][1] != 0.0:
        raise ValueError("泄压缓起曲线必须从 f%d z=0.000 承接" % F_START)
    if F_END - F_START < 1:
        raise ValueError("帧范围非法")
    order = (F_START, F_PRESS_EXIT, F_REVEAL_PEAK, F_NIGHT, F_USBC_START, F_USBC_CLICK,
             F_CAP_START, F_CAP_SEAT, F_DING, F_END)
    if any(order[i] >= order[i + 1] for i in range(len(order) - 1)):
        raise ValueError("BEATS 帧序与 ACTS 边界不一致：%s" % (order,))
    for f in (F_REVEAL_PEAK, 740, 860):
        if QA_FRAMES and f not in QA_FRAMES:
            raise ValueError("验收帧 f%d 不在 film_spec.QA_KEYFRAMES %s 中" % (f, QA_FRAMES))


# --------------------------------------------------------------------------- #
# 通用小工具
# --------------------------------------------------------------------------- #
def _smoothstep(u):
    u = 0.0 if u < 0.0 else (1.0 if u > 1.0 else u)
    return u * u * (3.0 - 2.0 * u)


def _smootherstep(u):
    u = 0.0 if u < 0.0 else (1.0 if u > 1.0 else u)
    return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


def _iter_fcurves(id_block):
    """兼容 4.2/4.3 经典 Action 与 4.4+ 分层 Action 的 fcurve 遍历。"""
    if id_block is None:
        return
    ad = getattr(id_block, "animation_data", None)
    act = getattr(ad, "action", None) if ad is not None else None
    if act is None:
        return
    seen = False
    try:
        for fc in act.fcurves:
            seen = True
            yield fc
    except Exception:
        pass
    if seen:
        return
    try:  # layered actions
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for fc in bag.fcurves:
                        yield fc
    except Exception:
        return


def _fcurve_value(id_block, data_path, frame, index=0, default=None):
    if id_block is None or not data_path:
        return default
    for fc in _iter_fcurves(id_block):
        if fc.data_path != data_path:
            continue
        if index is not None and fc.array_index != index:
            continue
        try:
            return float(fc.evaluate(float(frame)))
        except Exception:
            return default
    return default


def _node_value_at(node, frame, default=None):
    if node is None:
        return default
    try:
        path = node.outputs[0].path_from_id("default_value")
    except Exception:
        return default
    return _fcurve_value(node.id_data, path, frame, index=None, default=default)


def _note_block(info, id_block, interp="LINEAR"):
    if id_block is None:
        return
    lst = info.setdefault("_blocks", [])
    for blk, _ in lst:
        if blk is id_block:
            return
    lst.append((id_block, interp))


def _call_api(info, name, fn, assets, *args):
    """安全调用舞台 API（缺键 / 缺对象时只警告，不崩溃）。"""
    try:
        fn(assets, *args)
        return True
    except Exception as exc:
        warn = "%s 调用失败：%r" % (name, exc)
        if warn not in info.setdefault("warnings", []):
            info["warnings"].append(warn)
        return False


def _note_key(info, channel, frame, value):
    frame = int(frame)
    if frame < F_START or frame > F_END:
        raise AssertionError("[M4-ACT45] 关键帧 %d 越界（只允许 [%d, %d]）"
                             % (frame, F_START, F_END))
    if isinstance(value, (int, float)):
        if math.isnan(float(value)) or math.isinf(float(value)):
            raise AssertionError("[M4-ACT45] 通道 %s 帧 %d 出现 NaN/Inf" % (channel, frame))
    else:
        for v in value:
            if math.isnan(float(v)) or math.isinf(float(v)):
                raise AssertionError("[M4-ACT45] 通道 %s 帧 %d 出现 NaN/Inf" % (channel, frame))
    info.setdefault("_written", []).append((channel, frame, value))


def _key_loc(info, ob, frame, loc, channel):
    ob.location = tuple(float(v) for v in loc)
    ob.keyframe_insert("location", frame=int(frame))
    _note_key(info, channel, frame, tuple(float(v) for v in loc))
    _note_block(info, ob, "LINEAR")


def _key_vis(info, ob, frame, visible, channel):
    ob.hide_render = not visible
    ob.hide_viewport = not visible
    ob.keyframe_insert("hide_render", frame=int(frame))
    ob.keyframe_insert("hide_viewport", frame=int(frame))
    _note_key(info, channel, frame, bool(visible))
    _note_block(info, ob, "MIXED")


def _key_node(info, node, frame, value, channel):
    if node is None:
        return
    node.outputs[0].default_value = float(value)
    node.outputs[0].keyframe_insert("default_value", frame=int(frame))
    _note_key(info, channel, frame, float(value))
    _note_block(info, node.id_data, "LINEAR")


def _apply_interpolations(info):
    """把本模块写入的（>= f451）关键帧统一设为 LINEAR / hide_* 用 CONSTANT。"""
    for id_block, _ in info.get("_blocks", []):
        for fc in _iter_fcurves(id_block):
            const = ("hide_render" in fc.data_path) or ("hide_viewport" in fc.data_path)
            for kp in fc.keyframe_points:
                if kp.co[0] < F_START - 0.5:
                    continue          # acts123 的帧，绝不触碰
                kp.interpolation = 'CONSTANT' if const else 'LINEAR'
            try:
                fc.update()
            except Exception:
                pass


def _lerp_keys(keys, frame):
    """按帧线性插值（与 LINEAR fcurve 一致），keys = [(frame, value_or_tuple), ...]。"""
    keys = sorted(keys, key=lambda kv: kv[0])
    if frame <= keys[0][0]:
        return keys[0][1]
    if frame >= keys[-1][0]:
        return keys[-1][1]
    for i in range(len(keys) - 1):
        f0, v0 = keys[i]
        f1, v1 = keys[i + 1]
        if f0 <= frame <= f1:
            if f1 == f0:
                return v1
            t = (frame - f0) / float(f1 - f0)
            if isinstance(v0, (tuple, list)):
                return tuple(a + (b - a) * t for a, b in zip(v0, v1))
            return v0 + (v1 - v0) * t
    return keys[-1][1]


# --------------------------------------------------------------------------- #
# 1) Act 4：压板泄压抬升（f451..f515）
# --------------------------------------------------------------------------- #
def _anim_press_lift(stage_assets, info):
    press_root = stage_assets.get("press_root")
    if press_root is None:
        info.setdefault("warnings", []).append("stage_assets 缺少 press_root，跳过压板抬升")
        return
    for frame, z in PRESS_RELIEF:
        press_root.location.z = float(z)
        press_root.keyframe_insert("location", index=2, frame=int(frame))
        _note_key(info, "press_root.z", frame, float(z))
    # f460..f515 平稳匀速升至 parked_z（LINEAR）
    press_root.location.z = float(PRESS_RELIEF_Z)
    press_root.keyframe_insert("location", index=2, frame=PRESS_RELIEF_END)
    press_root.location.z = PRESS_PARKED_Z
    press_root.keyframe_insert("location", index=2, frame=F_PRESS_EXIT)
    _note_key(info, "press_root.z", PRESS_RELIEF_END, float(PRESS_RELIEF_Z))
    _note_key(info, "press_root.z", F_PRESS_EXIT, PRESS_PARKED_Z)
    # f515..f900 停泊在画外上方，零漂移
    press_root.keyframe_insert("location", index=2, frame=F_END)
    _note_key(info, "press_root.z", F_END, PRESS_PARKED_Z)
    _note_block(info, press_root, "LINEAR")
    info["press"] = {
        "relief_keys": list(PRESS_RELIEF),
        "relief_end_frame": PRESS_RELIEF_END,
        "exit_frame": F_PRESS_EXIT,
        "parked_z": PRESS_PARKED_Z,
        "speed_m_per_frame": round((PRESS_PARKED_Z - PRESS_RELIEF_Z)
                                   / float(F_PRESS_EXIT - PRESS_RELIEF_END), 6),
    }


# --------------------------------------------------------------------------- #
# 2) Act 4：残余松香烟轻柔散尽（f451..f475），绝不遮挡真 PCB
# --------------------------------------------------------------------------- #
def _solve_smoke_t(alpha):
    """由 set_impact_fx 的 alpha 公式反解 smoke_t（0..1）。"""
    a = float(alpha) / SMOKE_ALPHA_GAIN
    if a <= 0.0:
        return 1.0
    mt = 1.0 - (a ** (1.0 / 1.15))          # 假设 mt > 1/6
    if mt < 1.0 / 6.0:                      # 线性段近似
        mt = max(0.0, a / 6.0)
    return max(0.0, min(1.0, mt))


def _anim_smoke_clear(stage_assets, info):
    nodes = stage_assets.get("nodes") or {}
    alpha450 = _node_value_at(nodes.get("smoke_alpha"), F_HANDOVER, default=0.0) or 0.0
    mt0 = _solve_smoke_t(alpha450)
    info["smoke"] = {"alpha_at_f450": round(float(alpha450), 6),
                     "smoke_t_at_f450": round(mt0, 4)}
    if alpha450 <= 1e-4 or mt0 >= 0.995:
        # f450 交接时烟已散尽 → 直接锁定隐藏（零遮挡真 PCB）
        for frame in (F_START, SMOKE_CLEAR_END, F_END):
            _call_api(info, "set_impact_fx", set_impact_fx, stage_assets, frame, 0.0, 0.0)
            _note_key(info, "smoke_t", frame, 0.0)
        info["smoke"]["mode"] = "already_clear"
    else:
        # 残余淡烟从 f450 状态平滑线性散尽到 f475（mt → 1.0 = 结束隐藏）
        span = float(SMOKE_CLEAR_END - F_START)
        for frame in range(F_START, SMOKE_CLEAR_END + 1):
            mt = mt0 + (1.0 - mt0) * (frame - F_START) / span
            _call_api(info, "set_impact_fx", set_impact_fx, stage_assets, frame, 0.0, mt)
            _note_key(info, "smoke_t", frame, mt)
        _call_api(info, "set_impact_fx", set_impact_fx, stage_assets, F_END, 0.0, 1.0)
        _note_key(info, "smoke_t", F_END, 1.0)
        info["smoke"]["mode"] = "fade_out"
    for ob in list(stage_assets.get("sparks", [])) + list(stage_assets.get("smokes", [])):
        _note_block(info, ob, "LINEAR")
    for key in ("smoke_alpha", "spark_strength"):
        _note_block(info, getattr(nodes.get(key), "id_data", None), "LINEAR")


# --------------------------------------------------------------------------- #
# 3) Act 5：USB-C 线缆插入尾部 J1（f690..f735，CLICK @ f735）
# --------------------------------------------------------------------------- #
def _usbc_geometry(stage_assets):
    j1 = SPEC.PCB_COMPONENTS_WORLD["J1"]
    j1info = stage_assets.get("usbc_j1") or {}
    seated = stage_assets.get("usbc_seated_loc")
    insert_depth = float(j1info.get("insert_depth", 0.0046))
    if seated is None:
        front_y = float(j1info.get("front_y", -0.11175 + SPEC.PCB_OFFSET_WORLD[1]))
        cav_z = float(j1info.get("cavity_z", -0.00175 + SPEC.PCB_OFFSET_WORLD[2]))
        seated = (j1[0], front_y + insert_depth, cav_z)
    seated = (float(seated[0]), float(seated[1]), float(seated[2]))
    front_y = float(j1info.get("front_y", seated[1] - insert_depth))
    retracted = stage_assets.get("usbc_retracted_loc")
    return {
        "seated": seated,
        "front_y": front_y,
        "insert_depth": insert_depth,
        "j1_world": tuple(float(v) for v in j1),
        "retracted_loc": tuple(float(v) for v in retracted) if retracted else None,
    }


def _anim_usbc(stage_assets, info):
    usbc = stage_assets.get("usbc_cable")
    geo = _usbc_geometry(stage_assets)
    info["usbc"] = dict(geo)
    if usbc is None:
        info.setdefault("warnings", []).append("stage_assets 缺少 usbc_cable，跳过 USB-C 插入")
        return
    sx, sy, sz = geo["seated"]
    front_y = geo["front_y"]
    y_far = USBC_FAR_Y
    y_start = sy - USBC_APPROACH

    # f451..f689：隐藏（f451 由 _hide_act5_props 统一写入）+ 画外远端，绝不提前剧透
    _key_loc(info, usbc, F_START, (sx, y_far, sz), "usbc.location")
    _key_loc(info, usbc, F_USBC_START - 1, (sx, y_far, sz), "usbc.location")
    _key_vis(info, usbc, F_USBC_START - 1, False, "usbc.visible")

    # f690：显现于 J1 正前方 -Y 0.14m，水平高度对齐 J1 插口中心
    _key_vis(info, usbc, F_USBC_START, True, "usbc.visible")
    span = float(USBC_ALIGN_FRAME - F_USBC_START)
    for frame in range(F_USBC_START, USBC_ALIGN_FRAME + 1):
        u = (frame - F_USBC_START) / span
        y = y_start + (front_y - y_start) * _smootherstep(u)   # 优雅缓入缓出滑入
        _key_loc(info, usbc, frame, (sx, y, sz), "usbc.location")

    # f731 对口 → f732 停顿 1 帧
    _key_loc(info, usbc, USBC_PAUSE_FRAME, (sx, front_y, sz), "usbc.location")
    # f732..f735：干脆利落推入插紧（f734 过冲 1mm → f735 CLICK 回弹落位）
    _key_loc(info, usbc, 733, (sx, front_y + 0.55 * (sy - front_y), sz), "usbc.location")
    _key_loc(info, usbc, 734, (sx, sy + USBC_OVERSHOOT, sz), "usbc.location")
    _key_loc(info, usbc, F_USBC_CLICK, (sx, sy, sz), "usbc.location")
    # f735..f900：稳稳插牢，零漂移
    _key_loc(info, usbc, F_END, (sx, sy, sz), "usbc.location")

    info["usbc"].update({
        "far_y": y_far,
        "start_y": round(y_start, 6),
        "align_frame": USBC_ALIGN_FRAME,
        "pause_frame": USBC_PAUSE_FRAME,
        "click_frame": F_USBC_CLICK,
        "overshoot_mm": USBC_OVERSHOOT * 1000.0,
    })
    # 记录 y 轨迹供报告使用
    info["_usbc_y_keys"] = sorted(
        [(f, v[1]) for ch, f, v in info["_written"] if ch == "usbc.location"],
        key=lambda kv: kv[0])


# --------------------------------------------------------------------------- #
# 4) Act 5：遮光帽扣住胸口 LDR1（f745..f775，CLINK @ f775）
# --------------------------------------------------------------------------- #
def _ldr_geometry(stage_assets):
    ldr = SPEC.PCB_COMPONENTS_WORLD["LDR1"]
    seat = stage_assets.get("ldr_seated_loc")
    if seat is None:
        board_top = 0.00158 + SPEC.PCB_OFFSET_WORLD[2]
        seat = (ldr[0], ldr[1], board_top + 0.00005)
    return {"seat": (float(seat[0]), float(seat[1]), float(seat[2])),
            "ldr_world": tuple(float(v) for v in ldr),
            "ldr_info": stage_assets.get("ldr_info")}


def _anim_ldr_cap(stage_assets, info):
    cap = stage_assets.get("ldr_cap")
    geo = _ldr_geometry(stage_assets)
    info["ldr_cap"] = dict(geo)
    if cap is None:
        info.setdefault("warnings", []).append("stage_assets 缺少 ldr_cap，跳过遮光帽")
        return
    cx, cy, cz = geo["seat"]

    # f451..f744：隐藏（f451 由 _hide_act5_props 统一写入）+ 画外高空
    _key_loc(info, cap, F_START, (cx, cy, CAP_FAR_Z), "ldr_cap.location")
    _key_loc(info, cap, F_CAP_START - 1, (cx, cy, CAP_FAR_Z), "ldr_cap.location")
    _key_vis(info, cap, F_CAP_START - 1, False, "ldr_cap.visible")

    # f745：从 LDR1 正上方 +0.12m 优雅降落
    _key_vis(info, cap, F_CAP_START, True, "ldr_cap.visible")
    span = float(CAP_SOFT_END - F_CAP_START)
    for frame in range(F_CAP_START, CAP_SOFT_END + 1):
        u = (frame - F_CAP_START) / span
        dz = CAP_SOFT_REST + (CAP_DROP - CAP_SOFT_REST) * (1.0 - _smoothstep(u))
        _key_loc(info, cap, frame, (cx, cy, cz + dz), "ldr_cap.location")
    # f773..f775：最后 2 帧干脆压实（1 帧轻巧落座弹性，f775 精准扣合）
    for frame, dz in CAP_PRESS:
        _key_loc(info, cap, frame, (cx, cy, cz + dz), "ldr_cap.location")
    _key_loc(info, cap, F_CAP_SEAT, (cx, cy, cz), "ldr_cap.location")
    # f775..f900：稳稳盖牢，零漂移
    _key_loc(info, cap, F_END, (cx, cy, cz), "ldr_cap.location")

    info["ldr_cap"].update({
        "far_z": CAP_FAR_Z,
        "drop_height": CAP_DROP,
        "seat_frame": F_CAP_SEAT,
    })
    info["_cap_z_keys"] = sorted(
        [(f, v[2]) for ch, f, v in info["_written"] if ch == "ldr_cap.location"],
        key=lambda kv: kv[0])


# --------------------------------------------------------------------------- #
# 5) Act 5：背景圣诞 Bokeh 彩灯（f661..f740：0.35 → 1.15）
# --------------------------------------------------------------------------- #
def _anim_bokeh(stage_assets, info):
    nodes = stage_assets.get("nodes") or {}
    p0 = _node_value_at(nodes.get("bokeh_power"), F_HANDOVER, default=BOKEH_FROM)
    if p0 is None or math.isnan(p0):
        p0 = BOKEH_FROM
    span = float(BOKEH_END - F_NIGHT)
    keys = []
    for frame in range(F_NIGHT, BOKEH_END + 1):
        u = (frame - F_NIGHT) / span
        p = p0 + (BOKEH_TO - p0) * _smoothstep(u)
        _call_api(info, "set_bokeh_power", set_bokeh_power, stage_assets, frame, p)
        _note_key(info, "bokeh_power", frame, p)
        keys.append((frame, p))
    _call_api(info, "set_bokeh_power", set_bokeh_power, stage_assets, F_END, BOKEH_TO)
    _note_key(info, "bokeh_power", F_END, BOKEH_TO)
    keys.append((F_END, BOKEH_TO))
    _note_block(info, getattr(nodes.get("bokeh_power"), "id_data", None), "LINEAR")
    info["bokeh"] = {"from": round(float(p0), 4), "to": BOKEH_TO,
                     "start_frame": F_NIGHT, "end_frame": BOKEH_END,
                     "keys": keys}


# --------------------------------------------------------------------------- #
# 6) Act 5：DING! @ f780 六颗真实 LED 点亮 + 圣诞节拍交替闪烁
# --------------------------------------------------------------------------- #
def _build_led_schedule():
    """返回 {frame: (steady, phase_a, phase_b)}，仅含本模块需要写入的帧。

    节拍：f780 DING 齐亮 → 每 15 帧一次相位切换（≈2Hz 交替）：
      f780..f794  A 高 / B 低
      f795..f809  B 高 / A 低
      f810..f824  A 高 / B 低
      f825..f839  B 高 / A 低
      f840..f854  A 高 / B 低
      f855..f869  B 高 / A 低（f860 验收帧两组交错高光，6 颗全亮）
      f870..f884  A 高 / B 低
      f885..f899  B 高 / A 低 → f900 齐亮收尾
    """
    steady_keys = list(LED_STEADY_ON) + [(F_END, 1.00)]

    def steady_at(frame):
        return _lerp_keys(steady_keys, frame)

    phase = {}
    # 初始段 f780..f794：Phase A 高（DING 瞬间两组齐亮）
    phase[F_DING] = (0.70, 0.70)
    phase[F_DING + 2] = (LED_PEAK, LED_MID)
    phase[F_DING + 4] = (LED_PEAK, LED_LOW)
    phase[F_DING + LED_BEAT - 1] = (LED_PEAK, LED_LOW)          # f794

    f = F_DING + LED_BEAT                                       # 795
    seg = 0
    while f < F_END:
        hi_a = (seg % 2 == 1)          # f795→B 高，f810→A 高，f825→B 高 ...
        if f == LED_F860_SEGMENT:
            # 验收帧 f860：两组均有清晰可见光晕（交错高光，6 颗一眼全亮）
            phase[855] = (0.95, 0.90)
            phase[857] = (1.00, 1.05)
            phase[860] = (1.00, 0.65)
            phase[862] = (0.60, LED_PEAK)
            phase[864] = (0.25, LED_PEAK)
            phase[866] = (LED_LOW, LED_PEAK)
            phase[869] = (LED_LOW, LED_PEAK)
        elif f + LED_BEAT - 1 < F_END - 2:
            # 常规段：切换瞬间两组齐亮 → 3 帧内完成交替 → 段末保持
            phase[f] = LED_CROSS
            phase[f + 2] = (LED_PEAK, LED_MID) if hi_a else (LED_MID, LED_PEAK)
            phase[f + 4] = (LED_PEAK, LED_LOW) if hi_a else (LED_LOW, LED_PEAK)
            phase[f + LED_BEAT - 1] = (LED_PEAK, LED_LOW) if hi_a else (LED_LOW, LED_PEAK)
        else:
            # 收尾段 f885..f899 + f900 齐亮定格
            phase[f] = LED_CROSS
            phase[f + 2] = (LED_PEAK, LED_MID) if hi_a else (LED_MID, LED_PEAK)
            phase[f + 4] = (LED_PEAK, LED_LOW) if hi_a else (LED_LOW, LED_PEAK)
            phase[896] = (LED_PEAK, LED_LOW) if hi_a else (LED_LOW, LED_PEAK)
            phase[898] = (0.70, 1.12)
            phase[F_END] = (LED_PEAK, 0.95)
        f += LED_BEAT
        seg += 1

    sched = {F_START: (0.0, 0.0, 0.0), F_DING - 1: (0.0, 0.0, 0.0)}
    phase_keys = sorted(phase.items())
    frames = set(phase.keys()) | {f for f, _ in steady_keys} | {F_DING, F_END}
    for frame in sorted(frames):
        if frame < F_DING or frame > F_END:
            continue
        if frame in phase:
            a, b = phase[frame]
        else:                       # steady 关键帧（如 f781/f783/f785/f786）沿用节拍插值
            a, b = _lerp_keys(phase_keys, frame)
        sched[frame] = (steady_at(frame), a, b)
    return sched


def _anim_leds(stage_assets, info):
    sched = _build_led_schedule()
    for frame in sorted(sched):
        s, a, b = sched[frame]
        _call_api(info, "set_pcb_leds", set_pcb_leds, stage_assets, frame, s, a, b)
        _note_key(info, "leds", frame, (float(s), float(a), float(b)))
    nodes = stage_assets.get("nodes") or {}
    for node in nodes.values():
        _note_block(info, getattr(node, "id_data", None), "LINEAR")
    for lo in (stage_assets.get("_led_lights") or {}).values():
        _note_block(info, getattr(lo, "data", None), "LINEAR")
    info["led"] = {
        "schedule": sched,
        "steady_keys": list(LED_STEADY_ON) + [(F_END, 1.00)],
        "beat_frames": LED_BEAT,
        "peak": LED_PEAK,
        "low": LED_LOW,
    }


# --------------------------------------------------------------------------- #
# 7) 交接保险：真实 PCB 全程可见 / 鹈鹕全程隐藏
# --------------------------------------------------------------------------- #
def _ensure_pcb_visible(stage_assets, info):
    pcb_root = stage_assets.get("pcb_root")
    if pcb_root is not None:
        info["pcb_root_location"] = tuple(round(float(v), 6) for v in pcb_root.location)
    if set_pcb_visible is not None:
        try:
            set_pcb_visible(stage_assets, F_START, True)
            _note_key(info, "pcb_visible", F_START, True)
            for ob in list(stage_assets.get("pcb_meshes", [])) + \
                    list(stage_assets.get("led_fx_objects", [])):
                _note_block(info, ob, "MIXED")
        except Exception as exc:
            info.setdefault("warnings", []).append("set_pcb_visible 失败：%r" % (exc,))
    else:
        state = stage_assets.setdefault("_state", {})
        state["pcb_visible"] = True


def _hide_act5_props(stage_assets, info):
    """f451：USB-C 线缆 / 遮光帽一起隐藏（优先用 mod 的 set_act5_props_visible）。"""
    if set_act5_props_visible is not None:
        if _call_api(info, "set_act5_props_visible", set_act5_props_visible,
                     stage_assets, F_START, False):
            for ch in ("usbc.visible", "ldr_cap.visible"):
                _note_key(info, ch, F_START, False)
            for key in ("usbc_cable", "ldr_cap"):
                _note_block(info, stage_assets.get(key), "MIXED")
            return
    for key, ch in (("usbc_cable", "usbc.visible"), ("ldr_cap", "ldr_cap.visible")):
        ob = stage_assets.get(key)
        if ob is not None:
            _key_vis(info, ob, F_START, False, ch)


def _ensure_hero_hidden(hero_assets, info):
    if set_pelican_visible is None or not isinstance(hero_assets, dict):
        return
    if "rig" not in hero_assets or "meshes" not in hero_assets:
        return
    try:
        set_pelican_visible(hero_assets, F_START, False)
        _note_key(info, "pelican_visible", F_START, False)
        for ob in list(hero_assets.get("meshes", [])) + [hero_assets["rig"]]:
            _note_block(info, ob, "MIXED")
    except Exception as exc:
        info.setdefault("warnings", []).append("set_pelican_visible 失败：%r" % (exc,))


# --------------------------------------------------------------------------- #
# 8) 自检：帧范围 / 零 NaN / 零 Driver
# --------------------------------------------------------------------------- #
def _self_check(stage_assets, info):
    problems = []
    frames = [f for _, f, _ in info.get("_written", [])]
    lo = min(frames) if frames else None
    hi = max(frames) if frames else None
    if frames and (lo < F_START or hi > F_END):
        problems.append("关键帧越界：min=%s max=%s（应落在 [%d, %d]）"
                        % (lo, hi, F_START, F_END))
    for ch, f, v in info.get("_written", []):
        vals = v if isinstance(v, (tuple, list)) else (v,)
        for x in vals:
            if isinstance(x, bool):
                continue
            if math.isnan(float(x)) or math.isinf(float(x)):
                problems.append("NaN/Inf：%s @ f%d" % (ch, f))

    driver_count = 0
    kp_count = 0
    for id_block, _ in info.get("_blocks", []):
        ad = getattr(id_block, "animation_data", None)
        if ad is not None:
            try:
                driver_count += len(ad.drivers)
            except Exception:
                pass
        for fc in _iter_fcurves(id_block):
            for kp in fc.keyframe_points:
                if kp.co[0] < F_START - 0.5:
                    continue
                kp_count += 1
                if kp.co[0] < F_START - 1e-4 or kp.co[0] > F_END + 1e-4:
                    problems.append("fcurve 关键帧越界：%s @ %.3f"
                                    % (fc.data_path, kp.co[0]))
                if math.isnan(kp.co[1]) or math.isnan(kp.co[0]):
                    problems.append("fcurve NaN：%s @ %.3f" % (fc.data_path, kp.co[0]))
    if driver_count:
        problems.append("检测到 %d 个 Driver（必须为零）" % driver_count)

    checks = {
        "frame_min": lo,
        "frame_max": hi,
        "in_range": bool(frames) and lo >= F_START and hi <= F_END,
        "keys_logged": len(frames),
        "fcurve_keys_after_451": kp_count,
        "nan_free": not any("NaN" in p for p in problems),
        "driver_count": driver_count,
        "problems": problems,
        "ok": not problems,
    }
    return checks


def _key_positions(stage_assets, info):
    """汇报用：f540 / f735 / f740 / f775 / f780 / f860 的关键位置与 LED 功率。"""
    sched = info.get("led", {}).get("schedule", {})
    bokeh_keys = info.get("bokeh", {}).get("keys", [])
    usbc_keys = info.get("_usbc_y_keys", [])
    cap_keys = info.get("_cap_z_keys", [])
    press_keys = [(f, z) for f, z in PRESS_RELIEF] + \
        [(PRESS_RELIEF_END, PRESS_RELIEF_Z), (F_PRESS_EXIT, PRESS_PARKED_Z),
         (F_END, PRESS_PARKED_Z)]
    led_frames = sorted(sched)

    def led_at(frame):
        if frame in sched:
            return sched[frame]
        lo = [f for f in led_frames if f <= frame]
        hi = [f for f in led_frames if f >= frame]
        if not lo or not hi:
            return (0.0, 0.0, 0.0)
        return _lerp_keys([(f, sched[f]) for f in sorted(set(lo[-1:] + hi[:1]))], frame)

    out = {}
    for frame in (F_REVEAL_PEAK, F_USBC_CLICK, 740, F_CAP_SEAT, F_DING, 860):
        s, a, b = led_at(frame)
        out[frame] = {
            "press_root_z": round(float(_lerp_keys(press_keys, frame)), 6),
            "usbc_y": round(float(_lerp_keys(usbc_keys, frame)), 6) if usbc_keys else None,
            "usbc_visible": frame >= F_USBC_START,
            "ldr_cap_z": round(float(_lerp_keys(cap_keys, frame)), 6) if cap_keys else None,
            "ldr_cap_visible": frame >= F_CAP_START,
            "bokeh_power": round(float(_lerp_keys(bokeh_keys, frame)), 4) if bokeh_keys else None,
            "led_steady": round(float(s), 4),
            "led_phase_a": round(float(a), 4),
            "led_phase_b": round(float(b), 4),
        }
    return out


# --------------------------------------------------------------------------- #
# 导出入口
# --------------------------------------------------------------------------- #
def animate_acts45(scene, hero_assets: dict, stage_assets: dict) -> dict:
    """为帧 451..900 写入压板抬升、真 PCB 揭晓、USB-C 插入、遮光帽盖下与 6 颗 LED 圣诞闪烁关键帧。"""
    info = {
        "module": "M4-ACT45-05",
        "frame_range": (F_START, F_END),
        "handover_frame": F_HANDOVER,
        "stage_api": HAVE_STAGE_API,
        "scene_frames": (getattr(scene, "frame_start", None), getattr(scene, "frame_end", None)),
        "warnings": [],
    }
    if not HAVE_STAGE_API:
        info["warnings"].append("mod_workbench_press_pcb 导入失败（%s），使用 fallback API"
                                % STAGE_IMPORT_ERROR)

    _assert_contract()
    _ensure_pcb_visible(stage_assets, info)     # 必须先于 LED（set_pcb_leds 读 _state）
    _hide_act5_props(stage_assets, info)       # f451 统一隐藏 Act 5 道具
    _anim_press_lift(stage_assets, info)
    _anim_smoke_clear(stage_assets, info)
    _anim_usbc(stage_assets, info)
    _anim_ldr_cap(stage_assets, info)
    _anim_bokeh(stage_assets, info)
    _anim_leds(stage_assets, info)
    _ensure_hero_hidden(hero_assets, info)

    _apply_interpolations(info)
    info["key_positions"] = _key_positions(stage_assets, info)
    info["checks"] = _self_check(stage_assets, info)
    return info


# --------------------------------------------------------------------------- #
# 纯 Python mock 冒烟自测（无需 bpy）
# --------------------------------------------------------------------------- #
class _MockSocket(object):
    def __init__(self):
        self.default_value = 0.0
        self.keys = []

    def keyframe_insert(self, path, frame=None, **kw):
        self.keys.append((path, int(frame)))


class _MockNode(object):
    def __init__(self, name):
        self.name = name
        self.outputs = [_MockSocket()]
        self.id_data = self


class _MockData(object):
    def __init__(self):
        self.energy = 0.0
        self.keys = []

    def keyframe_insert(self, path, frame=None, **kw):
        self.keys.append((path, int(frame)))


class _MockVec(object):
    """最小 Vector 替身（支持 x/y/z 与索引赋值）。"""

    def __init__(self, v=(0.0, 0.0, 0.0)):
        self._v = [float(v[0]), float(v[1]), float(v[2])]

    def __getitem__(self, i):
        return self._v[i]

    def __setitem__(self, i, val):
        self._v[i] = float(val)

    def __iter__(self):
        return iter(self._v)

    def __repr__(self):
        return "MockVec(%r)" % (self._v,)

    @property
    def x(self):
        return self._v[0]

    @x.setter
    def x(self, val):
        self._v[0] = float(val)

    @property
    def y(self):
        return self._v[1]

    @y.setter
    def y(self, val):
        self._v[1] = float(val)

    @property
    def z(self):
        return self._v[2]

    @z.setter
    def z(self, val):
        self._v[2] = float(val)


class _MockObj(object):
    def __init__(self, name, loc=(0.0, 0.0, 0.0)):
        self.name = name
        self.location = _MockVec(loc)
        self.hide_render = False
        self.hide_viewport = False
        self.scale = (1.0, 1.0, 1.0)
        self.data = _MockData()
        self.keys = []

    def keyframe_insert(self, path, frame=None, index=-1, **kw):
        self.keys.append((path, int(frame), index))


def _mock_assets():
    stage = {
        "press_root": _MockObj("HydraulicPress_Root", (0.0, 0.0, 0.0)),
        "pcb_root": _MockObj("RealPCB_Root", (0.0, 0.0, 0.0)),
        "usbc_cable": _MockObj("Prop_USBC_Cable"),
        "ldr_cap": _MockObj("Prop_LDR_Cap"),
        "sparks": [_MockObj("FX_Spark_%02d" % i) for i in range(2)],
        "smokes": [_MockObj("FX_Smoke_%02d" % i) for i in range(2)],
        "nodes": {k: _MockNode(k) for k in
                  ("bokeh_power", "smoke_alpha", "spark_strength", "beam_power")},
        "_led_nodes": {r: _MockNode("led_%s" % r) for r in
                       ("D1", "D2", "D3", "D4", "D5", "D6")},
        "_led_lights": {"%s_point" % r: _MockObj("LED_%s_Point" % r) for r in
                        ("D1", "D2", "D3", "D4", "D5", "D6")},
        "_state": {"pcb_visible": True},
    }
    stage["nodes"]["bokeh_power"].outputs[0].default_value = BOKEH_FROM
    hero = {"rig": _MockObj("PelicanBike_Rig"), "meshes": [_MockObj("HeroMesh")]}
    return hero, stage


def _main():
    hero, stage = _mock_assets()
    scene = type("S", (), {"frame_start": SPEC.FRAME_START, "frame_end": SPEC.FRAME_END})()
    info = animate_acts45(scene, hero, stage)
    chk = info["checks"]
    print("[M4-ACT45] 帧范围 %s | 写入关键帧 %d | fcurve kp(>=451) %d | Driver %d | ok=%s"
          % (info["frame_range"], chk["keys_logged"], chk["fcurve_keys_after_451"],
             chk["driver_count"], chk["ok"]))
    for frame, d in sorted(info["key_positions"].items()):
        print("[M4-ACT45] f%-4d press_z=%.4f usbc_y=%s(%s) cap_z=%s(%s) bokeh=%s "
              "LED steady=%.2f A=%.2f B=%.2f"
              % (frame, d["press_root_z"], d["usbc_y"], d["usbc_visible"], d["ldr_cap_z"],
                 d["ldr_cap_visible"], d["bokeh_power"], d["led_steady"],
                 d["led_phase_a"], d["led_phase_b"]))
    for w in info["warnings"]:
        print("[M4-ACT45][WARN]", w)
    for p in chk["problems"]:
        print("[M4-ACT45][PROBLEM]", p)
    return 0 if chk["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(_main())
