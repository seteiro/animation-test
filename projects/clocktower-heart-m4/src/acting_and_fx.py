#!/usr/bin/env python3
"""CLOCK-ACTING-FX-05 — 720 帧机械啮合联动 / 崩齿火花 / 开胸取心演技 / 气刷金色光束。

导出 API
--------
    animate_clocktower_film(scene, robot, tower, city) -> dict

        1) 9 颗齿轮 + 钟面时针/分针: 精确齿比啮合 (dir * ratio * hero_angle), 零打滑零穿模
           f1..180   稳健节奏 (Gear_HeroPinion ω = 0.45 rad/s)
           f181..195 整组高频颤动 (幅度递增, 抖动施加在 hero_angle 上 → 啮合恒成立)
           f196..204 小齿轮隐藏 + 14 块 Pinion_Shard 抛物线飞溅落地静止 + 48 颗 FX_Spark_* + 爆闪
           f204      齿轮组剧烈回弹后卡死; f205..555 完全静止
           f556..720 Hero_HeartGear 精准卡入 (0, 1.28, 0.86), 相位 = phase_offset + hero_angle,
                     平滑加速并带动 8 颗青铜巨轮与钟面指针重新转动
        2) 断电 / 复电灯光联动: lantern_power + Lantern_Light.energy + tower_dim + clock_backlight
        3) FX_GoldenRays (穿透玻璃钟面的暖金气刷光束片) + FX_HeartMotes (飘浮金色光尘)
        4) 小机器人 4 幕表演 (FK 关键帧 + 解析 IK, 拍二区间 apply_on_twos)

严格约束: 零 Driver / 零 FONT / 零 NaN; 绝不重新开启描边物体的 visible_shadow;
只读使用 Wave-1 模块 (mod_clock_robot / mod_clocktower_gears / mod_city_rain_sky)。

自测 (纯 CPU)
-------------
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
        --python-exit-code 1 -P src/acting_and_fx.py
"""
from __future__ import annotations

import hashlib
import math
import os
import random
import sys
import time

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
    import mod_clock_robot as R  # noqa: E402  (只读使用其私有求值工具)
    import mod_city_rain_sky as C  # noqa: E402  (只读使用其时间常量)
finally:
    sys.dont_write_bytecode = _prev_bytecode

try:
    import bpy
    import numpy as np
    from mathutils import Euler, Matrix, Quaternion, Vector
except ImportError:  # 允许在 Blender 之外做 py_compile
    bpy = None
    np = None
    Euler = Matrix = Quaternion = Vector = None


# ===========================================================================
# 0. 时间轴常量 (全部来自 film_spec 冻结契约)
# ===========================================================================
PAL = FS.PALETTE
FPS = float(FS.FPS)
F0 = int(FS.FRAME_START)
F1 = int(FS.FRAME_END)
B = FS.BEATS

F_STRAIN = int(B["pinion_strain"])        # 180
F_SHATTER = int(B["pinion_shatter"])      # 196
F_JAM = int(B["gears_jam"])               # 204
F_BLACK0 = int(B["blackout_start"])       # 212
F_BLACK1 = int(B["blackout_end"])         # 272
F_HATCH = int(B["hatch_open"])            # 372
F_REVEAL = int(B["heart_reveal"])         # 396
F_EXTRACT = int(B["heart_extract"])       # 444
F_CUT4 = int(B["cut_a04"])                # 529
F_SEAT = int(B["heart_click_in"])         # 556
F_RESTART = int(B["gears_restart"])       # 564
F_REK0 = int(B["city_rekindle_0"])        # 570
F_SIT = int(B["robot_sit_rest"])          # 630
F_EYES = int(B["eyes_dim_peace"])         # 666

OMEGA0 = 0.45                             # rad/s 稳健钟楼节奏
HAND_RATIO = 1.0 / 12.0                   # 分针角速度 = 小齿轮角速度 / 12
_RAMP = 44                                # f556..f600 平滑加速
_RECOIL_W = (0.22, 0.18, 0.14, 0.10, -0.55, -1.25, -1.05, -0.45)   # f196..f203 角速度
GRAV = 9.81

SOCKET = tuple(FS.GEARS_CONTRACT["hero_socket_xyz"])            # (0.0, 1.28, 0.86)
CLOCK_C = tuple(FS.STAGE_CONTRACT["clock_center"])              # (0.0, 4.20, 2.35)
ACT1_POS = tuple(FS.ROBOT_CONTRACT["act1_stand_pos"])           # (-0.18, 0.62, 0.0)
REST_POS = tuple(FS.ROBOT_CONTRACT["act4_rest_pos"])            # (1.18, 0.38, 0.0)

# 机器人几何 (与 mod_clock_robot 契约一致)
GEAR_RA = R.GEAR_RA                       # 0.1404 齿顶圆
PALM_HALF_THICK = R.PALM_HALF_THICK       # 0.015
# Act 3 托捧抓握半径: 掌心离齿顶圆留 4.0 cm, 使前臂及腕部袖口 (r≈0.050) 完全避开齿顶圆 (r=0.1404)
ACT3_GRIP_R = GEAR_RA + 0.004 + PALM_HALF_THICK + 0.040
PALM_CENTER_DIST = R.PALM_CENTER_DIST     # 0.040
HEART_REST = tuple(R.HEART_REST)          # (0.0, 0.08, 0.63)
SHARD_HALF_T = 0.11 * 0.46                # Pinion_Shard 半厚 (prism_xz ±thick*0.46)

# 机器人表演坐标 (机器人静止坐标系: 原点 = 双脚中心, 正脸朝 +Y)
ACT3_ROOT = (-0.18, 0.50, 0.0)
ACT3_YAW = 180.0                          # Act 3 面向相机 (-Y), 背景为巨型钟面
ACT4_ROOT0 = (0.0, 0.66, 0.0)
ACT4_ROOT1 = (0.0, 0.96, 0.0)             # 推入轴心时的站位 (v5: 再向前 6 cm, 双手可一直推到 Y>=1.265)

# ---- Act 3 探入式抓握 (v5.1 导演精修: 零悬空自飘 + 前臂绝不戳向镜头) ----
# 物理约束 (实测 mod_clock_robot 几何):
#   · 胸腔口 = 半径 0.156 的圆孔, 门框环 Torso_Collar 占 r∈[0.150, 0.166] / y∈[0.100, 0.206]
#   · 心脏齿轮齿顶圆 r=0.1404, 半厚 0.045 → 腔内时手指只能走 r<0.135 的通道, 即只能「贴心脏正面」
#   · 前臂袖口 r≈0.050 → 掌心离齿顶圆必须 ≥ 4 cm (ACT3_GRIP_R) 才不穿模
# 因此双手分三段带动心脏, 全程与心脏实体接触 (零悬空自飘), 且手腕绝不超前于心脏表面:
#   S1 f418..420  手指朝内伸入胸腔口, 指尖贴心脏正面 (f418 姿态保持不动)
#   A  f420..432  指尖持续贴心脏正面, 掌心外移到齿缘外侧 + 手指逐步卷起 (轴向缩短 →
#                 手腕 y_rel 由 +0.2015 单调降到 +0.1305, 前臂由「正对镜头」转为自然斜向内收)
#   B  f432..436  绕掌心法线转腕 180° → v4 经典托举位 (手指朝前微卷托住, 腕在心脏后下方 2 cm)
#   T  f436..528  与 v4 f0432 完全一致的干净美观左右下侧托捧 (θ=55°, r=0.1994, y_c=0.020)
ACT3_TH_IN = 88.0         # 探入阶段抓握角 (自正下方向外偏, 度) — 腕最接近肩, 手臂可达性最好
ACT3_TH_A = 62.0          # 阶段 A 终点抓握角 (手指贴心脏正面, 掌心已外移到齿缘外侧)
ACT3_TH_OUT = 55.0        # v4 经典托举位抓握角 (与 v4 f0432 完全一致)
ACT3_R_IN = 0.110         # 探入阶段掌心径向位置 (手掌半厚 0.015 → 外缘 r=0.125 < 环内缘 0.150)
ACT3_R_A = 0.1928         # 阶段 A 终点掌心径向位置 (手指贴心脏正面, 手掌已在门框环外)
ACT3_R_OUT = ACT3_GRIP_R  # 0.1994 v4 托举位 (前臂袖口 r=0.050 避开齿顶圆)
ACT3_TIP_GAP_IN = 0.010   # f418 指尖与心脏正面的间隙 (前臂袖口需避开胸甲前缘)
ACT3_TIP_GAP_OUT = 0.004  # f430 指尖与心脏正面的间隙
ACT3_TIP_AX = 0.045       # 心脏齿轮半厚 (正面 y)
ACT3_YC_OUT = 0.020       # v4 托举位掌心 y (齿轮局部) — 腕在心脏后下方 2 cm, 手指沿前侧微卷托住
HAND_REACH = 0.152        # 腕 → 指尖 (直指)
CURL_IN = (16.0, 12.0)    # 探入阶段手指微扣 (指尖贴心脏正面)
CURL_OUT = (62.0, 55.0)   # v4 托举位手指弯曲 (指尖扣住齿顶圆外缘 / 齿槽, 与 v4 f0432 完全一致)


def _act3_axial(curl):
    """腕 → 指尖 的轴向长度 (手指弯曲后缩短)。"""
    return (0.080 + 0.037 * math.cos(math.radians(curl[0]))
            + 0.035 * math.cos(math.radians(curl[0] + curl[1])))


ACT3_YC_A = ACT3_TIP_AX + ACT3_TIP_GAP_OUT + _act3_axial(CURL_OUT) - PALM_CENTER_DIST   # 阶段 A 终点掌心 y

# ---- Act 1 / Act 2: 3/4 侧脸可读性 (yaw 正 = 向左转, 相机在机器人左侧) ----
ACT1_YAW = 30.0                           # Act 1 站姿身体微侧 (仍面向并伸手维护青铜齿轮)
ACT2_YAW_SHOCK = 44.0                     # Act 2 崩齿后惊愕偏转 (脸朝向左侧机位, 背朝右后方退开)

# ---- Act 4: 让开心脏视线 → 步履渐缓走向右侧 → 原地转身 → 面向镜头坐下合眼 ----
F_CLEAR0, F_CLEAR1 = 558, 574             # 心脏咬合锁入后立即向左让开
F_WALK0, F_WALK1 = 576, 630               # 步履渐缓走向 act4_rest_pos + 转身 + 落座 (f630 坐稳)
F_SIT0, F_SIT1 = 612, 630                 # 站 → 坐 过渡
F_PEACE0 = 650                            # 头部温柔侧垂 / 眼睑合上 / 眼灯暗淡起点
ACT4_CLEAR_X = -0.34                      # 让开量: 头部右缘在 f576 完全让出「相机 → 金色心脏」视线
ACT4_CLEAR_YAW = 32.0                     # 让开时身体微侧 (脸仍朝向心脏)
SIT_YAW = 145.0                           # 落座朝向: 面向镜头 (-Y) 并微微朝向中央发光心脏 (-X), 侧 3/4 轮廓更立体
STRIDE = 0.196                            # 步幅 (m) = 2·腿长·sin(17°), 腿摆相位与累计位移严格同步 → 零滑步

# Act 4 宽景机位 (与 build_film.CAM_ACTS["A04_rekindle"] 的 f576 插值位置一致)
# 仅用于自检的「f576 金色心脏无遮挡」视线判定
ACT4_CAM_F576 = (0.0, -3.564, 1.492)

# 崩齿飞溅轨迹必须避开的小机器人包络 (f196..f214 惊愕后退 + 张臂, 实测 bbox + 描边余量)
FLIGHT_X0, FLIGHT_X1 = -0.83, 0.49
FLIGHT_Y0, FLIGHT_Y1 = 0.03, 1.12
FLIGHT_Z = 1.23


# ===========================================================================
# 1. 小工具
# ===========================================================================
def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, float(x)))


def _smooth(u):
    u = _clamp(u)
    return u * u * (3.0 - 2.0 * u)


def _lerp(a, b, u):
    return a + (b - a) * u


def _rad(d):
    return math.radians(d)


def _set_interp(ob, interp, paths=None):
    """把物体 F-Curve 关键帧插值统一设为 interp (paths=None → 全部)。"""
    for fc in NPR._iter_fcurves(ob):
        if paths is not None and fc.data_path not in paths:
            continue
        for kp in fc.keyframe_points:
            kp.interpolation = interp
        fc.update()


def _key_vis(ob, keys):
    """可见性关键帧 (CONSTANT 插值)。keys = [(frame, hidden), ...]"""
    for f, hidden in keys:
        ob.hide_render = bool(hidden)
        ob.hide_viewport = bool(hidden)
        ob.keyframe_insert("hide_render", frame=f)
        ob.keyframe_insert("hide_viewport", frame=f)
    for fc in NPR._iter_fcurves(ob):
        if fc.data_path in ("hide_render", "hide_viewport"):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"
            fc.update()


def _key_socket(sock, keys, interp="LINEAR"):
    """给 Value 节点输出打关键帧。keys = [(frame, value), ...]"""
    for f, v in keys:
        sock.default_value = float(v)
        sock.keyframe_insert("default_value", frame=int(f))
    path = sock.path_from_id("default_value")
    for fc in NPR._iter_fcurves(sock.id_data):
        if fc.data_path != path:
            continue
        for kp in fc.keyframe_points:
            kp.interpolation = interp
        fc.update()


def _key_prop(idb, prop, keys, interp="LINEAR"):
    for f, v in keys:
        setattr(idb, prop, v)
        idb.keyframe_insert(prop, frame=int(f))
    for fc in NPR._iter_fcurves(idb):
        if fc.data_path != prop:
            continue
        for kp in fc.keyframe_points:
            kp.interpolation = interp
        fc.update()


def _apply_on_twos(objects, step=2, offset=1, frame_ranges=None):
    """拍二 (STEPPED F-Modifier, 仅指定帧区间生效, 区间外保持拍一)。

    anime_npr_kit.apply_on_twos 在 Blender 4.3 上使用已废弃的 `use_frame_range` 属性而报错,
    因此这里用 4.3 的 `use_frame_start / use_frame_end` 重新实现同一语义 (先清理残留 STEPPED)。
    """
    count = 0
    for item in objects:
        ob = bpy.data.objects[item] if isinstance(item, str) else item
        if ob.type == "CAMERA":
            continue
        for fc in NPR._iter_fcurves(ob):
            for m in [m for m in fc.modifiers if m.type == "STEPPED"]:
                fc.modifiers.remove(m)
            for fs, fe in (frame_ranges or [(None, None)]):
                m = fc.modifiers.new("STEPPED")
                m.frame_step = step
                m.frame_offset = offset
                if fs is not None:
                    m.use_frame_start = True
                    m.frame_start = float(fs)
                    m.use_frame_end = True
                    m.frame_end = float(fe)
            count += 1
    return {"fcurves": count, "step": step}


def _nmath(nt, op, a, b=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = float(v)
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


# ===========================================================================
# 2. 齿轮组 hero_angle 时间表 (整组共用同一 θ → 啮合恒成立, 零穿模)
# ===========================================================================
def _build_theta():
    """返回 (theta, omega): 每帧小齿轮转角 (rad) 与角速度 (rad/s)。"""
    w = {}
    for f in range(F0, F1 + 1):
        if f <= F_STRAIN:
            w[f] = OMEGA0
        elif f < F_SHATTER:                       # f181..195 迟滞挣扎 (角速度衰减)
            u = (f - F_STRAIN) / float(F_SHATTER - 1 - F_STRAIN)
            w[f] = OMEGA0 * (1.0 - 0.55 * u)
        elif f < F_JAM:                           # f196..203 崩齿后惯性 + 剧烈回弹
            w[f] = _RECOIL_W[f - F_SHATTER]
        elif f < F_SEAT:                          # f204..555 卡死
            w[f] = 0.0
        else:                                     # f556.. 心脏咬合 → 平滑加速
            u = min(1.0, (f - F_SEAT) / float(_RAMP))
            w[f] = OMEGA0 * _smooth(u)
    th = {F0: 0.0}
    for f in range(F0 + 1, F1 + 1):
        th[f] = th[f - 1] + 0.5 * (w[f - 1] + w[f]) / FPS
    for f in range(F_STRAIN + 1, F_SHATTER):      # 高频颤动 (幅度递增, 逐帧交替)
        u = (f - F_STRAIN) / float(F_SHATTER - 1 - F_STRAIN)
        th[f] += (0.004 + 0.030 * u * u) * (1.0 if f % 2 else -1.0)
    return th, w


def _train_frames():
    return ([F0, F_STRAIN] + list(range(F_STRAIN + 1, F_JAM + 1)) + [F_SEAT - 1]
            + list(range(F_SEAT, F_SEAT + _RAMP + 1)) + [F1])


def _hero_frames():
    return [F0, F_STRAIN] + list(range(F_STRAIN + 1, F_SHATTER + 1)) + [F1]


def _key_gear_train(tower, th):
    """9 颗齿轮: rotation_euler.y = phase_offset + dir * ratio * hero_angle。"""
    gears = tower["gears"]
    tf, hf = _train_frames(), _hero_frames()
    for name, ob in gears.items():
        ph = float(ob["phase_offset"])
        d = float(ob["dir"])
        r = float(ob["ratio"])
        hero = name == "Gear_HeroPinion"
        for f in (hf if hero else tf):
            ang = th[min(f, F_SHATTER)] if hero else th[f]
            ob.rotation_euler = (0.0, ph + d * r * ang, 0.0)
            ob.keyframe_insert("rotation_euler", frame=f)
        _set_interp(ob, "LINEAR", paths=("rotation_euler",))
    # 小齿轮 f181..195 的径向松动 (≤0.9 mm, 落在齿侧间隙内, 不产生穿模)
    pin = gears["Gear_HeroPinion"]
    x0, y0, z0 = SOCKET
    for f in hf:
        u = _clamp((f - F_STRAIN) / float(F_SHATTER - 1 - F_STRAIN))
        if F_STRAIN < f < F_SHATTER:
            a = 0.0009 * u * u * (1.0 if f % 2 else -1.0)
            loc = (x0 + a, y0, z0 - 0.6 * a)
        else:
            loc = (x0, y0, z0)
        pin.location = loc
        pin.keyframe_insert("location", frame=f)
    _set_interp(pin, "LINEAR", paths=("location",))


def _key_clock_hands(tower, th):
    """钟面时针 / 分针 + 中央饰环随齿轮组转动 (正角 = 相机视角顺时针)。"""
    hands = tower["clock_hands"]
    center = tower["clock"].get("center_gear") if isinstance(tower.get("clock"), dict) else None
    for f in _train_frames():
        d = th[f] - th[F0]
        hands["minute"].rotation_euler = (0.0, _rad(60.0) + d * HAND_RATIO, 0.0)
        hands["minute"].keyframe_insert("rotation_euler", frame=f)
        hands["hour"].rotation_euler = (0.0, _rad(305.0) + d * HAND_RATIO / 12.0, 0.0)
        hands["hour"].keyframe_insert("rotation_euler", frame=f)
        if center is not None:
            center.rotation_euler = (0.0, d * HAND_RATIO * 3.0, 0.0)
            center.keyframe_insert("rotation_euler", frame=f)
    for ob in [hands["minute"], hands["hour"]] + ([center] if center is not None else []):
        _set_interp(ob, "LINEAR", paths=("rotation_euler",))


# ===========================================================================
# 3. 崩齿爆点: 小齿轮隐藏 + 14 块碎片抛物线 + 48 颗火花 + 瞬时爆闪
# ===========================================================================
def _fx_collection(scene):
    coll = bpy.data.collections.get("ClockFX")
    if coll is None:
        coll = bpy.data.collections.new("ClockFX")
        scene.collection.children.link(coll)
    return coll


def _emit_mat(name, rgb, strength):
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    emit = N.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*NPR.srgb_to_linear(rgb), 1.0)
    emit.inputs["Strength"].default_value = strength
    L.new(emit.outputs[0], out.inputs["Surface"])
    mat.cycles.emission_sampling = "NONE"
    return mat


def _octa(cx, cy, cz, rx, ry, rz):
    v = [(cx + rx, cy, cz), (cx - rx, cy, cz), (cx, cy + ry, cz), (cx, cy - ry, cz),
         (cx, cy, cz + rz), (cx, cy, cz - rz)]
    f = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]
    return v, f


def _mesh_object(name, verts, faces, coll, mat, uvs=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    if uvs is not None:
        uvl = me.uv_layers.new(name="UVMap")
        for poly in me.polygons:
            for li in poly.loop_indices:
                uvl.data[li].uv = uvs[me.loops[li].vertex_index]
    if mat is not None:
        me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    ob.visible_shadow = False
    ob.visible_diffuse = False
    ob.visible_glossy = False
    return ob


def _seg_dist(x, y, a, b):
    """点 (x, y) 到线段 a-b 的平面距离。"""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 < 1e-12:
        return math.hypot(x - ax, y - ay)
    t = _clamp(((x - ax) * dx + (y - ay) * dy) / L2)
    return math.hypot(x - (ax + t * dx), y - (ay + t * dy))


def _robot_clear(x, y):
    """落点是否避开小机器人全片活动包络 (站位 / 走位 / 落座双腿伸展区)。

    半径 = 机器人身体半径 0.30 (含手臂) + 碎齿占地 0.14 + 余量。
    """
    segs = (
        ((ACT1_POS[0], ACT1_POS[1]), (-0.16, 0.68), 0.46),          # Act 1 站位 / 倾身维护
        ((-0.16, 0.68), (-0.08, 0.52), 0.46),                       # Act 2 惊愕后退
        ((-0.08, 0.52), (ACT3_ROOT[0], ACT3_ROOT[1]), 0.46),        # Act 2 → Act 3 落点
        ((ACT4_ROOT0[0], ACT4_ROOT0[1]), (ACT4_ROOT1[0], ACT4_ROOT1[1]), 0.46),   # Act 4 推入
        ((ACT4_ROOT1[0], ACT4_ROOT1[1]), (ACT4_CLEAR_X, ACT4_ROOT1[1]), 0.46),    # f558..574 让开
        ((ACT4_CLEAR_X, ACT4_ROOT1[1]), (REST_POS[0], REST_POS[1]), 0.46),        # f576..630 走位
        # 落座后双腿伸向镜头方向 (-Y 略偏 -X, SIT_YAW = 160°)
        ((REST_POS[0], REST_POS[1]), (REST_POS[0] - 0.17, REST_POS[1] - 0.46), 0.34),
    )
    return all(_seg_dist(x, y, a, b) >= r for a, b, r in segs)


def _deck_free(x, y, robot_xy=None):
    """落点是否在木栈道上且不压机器人 / 道具 / 齿轮井。"""
    if not (-3.3 < x < 3.3 and -2.8 < y < 1.15):
        return False
    if not _robot_clear(x, y):
        return False
    if robot_xy is not None and abs(x - robot_xy[0]) < 0.46 and abs(y - robot_xy[1]) < 0.50:
        return False
    for pos in (FS.STAGE_CONTRACT["lantern_pos"], FS.STAGE_CONTRACT["oilcan_pos"],
                FS.STAGE_CONTRACT["wrench_pos"]):
        if math.hypot(x - pos[0], y - pos[1]) < 0.20:
            return False
    return True


def _flight_free(W0, tx, ty, n_frames):
    """碎齿抛物线飞行轨迹是否避开小机器人 (f196..f214 惊愕后退 / 张臂包络, 含描边余量)。"""
    T = n_frames / FPS
    vx = (tx - W0.x) / T
    vy = (ty - W0.y) / T
    vz0 = (SHARD_HALF_T - W0.z + 0.5 * GRAV * T * T) / T
    for k in range(0, n_frames + 1):
        t = k / FPS
        x = W0.x + vx * t
        y = W0.y + vy * t
        z = W0.z + vz0 * t - 0.5 * GRAV * t * t
        if z < FLIGHT_Z and FLIGHT_X0 < x < FLIGHT_X1 and FLIGHT_Y0 < y < FLIGHT_Y1:
            return False
    return True


def _key_shards(tower, th):
    """14 块 Pinion_Shard: 抛物线重力弹射 → 砸落木栈道 → 弹跳 → 静止 (Z = 半厚)。"""
    pin = tower["gears"]["Gear_HeroPinion"]
    shards = tower["pinion_shards"]
    # 小齿轮 f196 后旋转冻结在 phase_offset + theta(196), 碎片世界矩阵 = P @ 局部
    P = Matrix.Translation(Vector(SOCKET)) @ \
        Matrix.Rotation(float(pin["phase_offset"]) + th[F_SHATTER], 4, "Y")
    Pinv = P.inverted()
    Prot_inv = P.to_3x3().inverted()
    Q0 = P.to_quaternion()
    rng = random.Random(20261227)
    robot_xy = (ACT3_ROOT[0], ACT3_ROOT[1])
    out = []
    for i, sh in enumerate(shards):
        W0 = P @ sh.location
        n_frames = int(rng.uniform(10, 18))
        tx = ty = None
        # 优先: 落点 + 飞行轨迹都避开小机器人; 退化: 仅落点避开 (不低于 v1 基线)
        for _ in range(300):
            ang = rng.uniform(-1.40, 1.40)
            dist = rng.uniform(0.55, 1.75)
            tx = SOCKET[0] + dist * math.sin(ang)
            ty = SOCKET[1] - dist * math.cos(ang)
            if _deck_free(tx, ty, robot_xy) and _flight_free(W0, tx, ty, n_frames):
                break
        else:
            for _ in range(300):
                ang = rng.uniform(-1.40, 1.40)
                dist = rng.uniform(0.55, 1.75)
                tx = SOCKET[0] + dist * math.sin(ang)
                ty = SOCKET[1] - dist * math.cos(ang)
                if _deck_free(tx, ty, robot_xy):
                    break
        T = n_frames / FPS
        z_land = SHARD_HALF_T
        vz0 = (z_land - W0.z + 0.5 * GRAV * T * T) / T
        vx = (tx - W0.x) / T
        vy = (ty - W0.y) / T
        axis = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))).normalized()
        spins = float(rng.choice((1, 2)))
        q_land = Quaternion((0.0, 0.0, 1.0), rng.uniform(0.0, 2.0 * math.pi)) @ \
            Quaternion((1.0, 0.0, 0.0), _rad(90.0))
        prev = sh.rotation_euler.copy()
        f_land = F_SHATTER + n_frames
        # --- 飞行段 (逐帧) ---
        for k in range(0, n_frames + 1):
            f = F_SHATTER + k
            t = k / FPS
            pos = Vector((W0.x + vx * t, W0.y + vy * t, W0.z + vz0 * t - 0.5 * GRAV * t * t))
            u = k / float(n_frames)
            q = Quaternion(axis, 2.0 * math.pi * spins * u) @ Q0.slerp(q_land, u)
            Rw = q.to_matrix()
            loc = Pinv @ pos
            e = (Prot_inv @ Rw).to_euler("XYZ", prev)
            prev = e.copy()
            sh.location = loc
            sh.rotation_euler = e
            sh.keyframe_insert("location", frame=f)
            sh.keyframe_insert("rotation_euler", frame=f)
        # --- 落地弹跳 (两段衰减) + 滑行 ---
        slide = Vector((vx, vy, 0.0)).normalized() * 0.045
        for k, (hop, n) in enumerate(((0.050, 5), (0.014, 3))):
            for j in range(1, n + 1):
                f = f_land + sum((5, 3)[:k]) + j
                u = j / float(n)
                pos = Vector((tx, ty, z_land)) + slide * (0.6 * u if k == 0 else 0.6 + 0.4 * u)
                pos.z = z_land + hop * math.sin(math.pi * u)
                q = q_land if k == 0 else q_land
                loc = Pinv @ pos
                e = (Prot_inv @ q.to_matrix()).to_euler("XYZ", prev)
                prev = e.copy()
                sh.location = loc
                sh.rotation_euler = e
                sh.keyframe_insert("location", frame=f)
                sh.keyframe_insert("rotation_euler", frame=f)
        f_rest = f_land + 8
        _set_interp(sh, "LINEAR", paths=("location", "rotation_euler"))
        out.append({"name": sh.name, "f_land": f_land, "f_rest": f_rest,
                    "rest": (round(tx, 3), round(ty, 3), round(z_land, 4))})
    return out


def _key_sparks(coll):
    """48 颗蓝白 / 琥珀电火花流光碎片 (f196 起, 沿速度方向拉伸, 落地前缩灭)。"""
    mats = (_emit_mat("MAT_FX_Spark_BlueWhite", (0.72, 0.88, 1.00), 16.0),
            _emit_mat("MAT_FX_Spark_Amber", (1.00, 0.70, 0.26), 14.0))
    rng = random.Random(196)
    sparks = []
    for i in range(48):
        mat = mats[i % 2]
        ln = rng.uniform(0.045, 0.075)
        wd = rng.uniform(0.0050, 0.0085)
        v, fcs = _octa(0.0, 0.0, 0.0, wd, ln, wd)
        ob = _mesh_object("FX_Spark_%02d" % i, v, fcs, coll, mat)
        ob.visible_transmission = False
        start = Vector((SOCKET[0] + rng.uniform(-0.06, 0.06),
                        SOCKET[1] - 0.07 + rng.uniform(-0.03, 0.02),
                        SOCKET[2] + rng.uniform(-0.06, 0.06)))
        vel = Vector((rng.uniform(-2.6, 2.6), rng.uniform(-5.2, -1.2), rng.uniform(-0.4, 3.6)))
        life = int(rng.uniform(8, 15))
        prev = Euler((0.0, 0.0, 0.0), "XYZ")
        for k in range(0, life + 1):
            fr = F_SHATTER + k
            t = k / FPS
            pos = start + vel * t + Vector((0.0, 0.0, -0.5 * GRAV * t * t))
            if pos.z < 0.012:
                pos.z = 0.012
            vv = vel + Vector((0.0, 0.0, -GRAV * t))
            if vv.length < 1e-4:
                vv = Vector((0.0, -1.0, 0.0))
            e = vv.to_track_quat("Y", "Z").to_euler("XYZ", prev)
            prev = e.copy()
            s = max(0.02, 1.0 - (k / float(life)) ** 1.6)
            ob.location = pos
            ob.rotation_euler = e
            ob.scale = (s, s * (0.7 + 0.9 * min(1.0, vv.length / 4.0)), s)
            ob.keyframe_insert("location", frame=fr)
            ob.keyframe_insert("rotation_euler", frame=fr)
            ob.keyframe_insert("scale", frame=fr)
        _key_vis(ob, [(F0, True), (F_SHATTER - 1, True), (F_SHATTER, False), (F_SHATTER + life + 1, True)])
        _set_interp(ob, "LINEAR", paths=("location", "rotation_euler", "scale"))
        sparks.append(ob)
    return sparks


def _build_impact_fx(coll):
    """瞬时爆闪点光源 + 2 帧冲击星芒 (f196..197)。"""
    ld = bpy.data.lights.new("FX_ImpactFlash", "POINT")
    ld.color = (0.80, 0.90, 1.00)
    ld.shadow_soft_size = 0.08
    light = bpy.data.objects.new("FX_ImpactFlash", ld)
    coll.objects.link(light)
    light.location = (SOCKET[0], SOCKET[1] - 0.16, SOCKET[2])
    _key_prop(ld, "energy", [(F0, 0.0), (F_SHATTER - 1, 0.0), (F_SHATTER, 900.0), (F_SHATTER + 1, 1500.0),
                             (F_SHATTER + 2, 520.0), (F_SHATTER + 4, 140.0), (F_SHATTER + 8, 0.0), (F1, 0.0)])

    n = 11
    verts = [(0.0, 0.0, 0.0)]
    for i in range(2 * n):
        a = 2.0 * math.pi * i / (2 * n)
        r = (0.20 * (0.62 + 0.38 * ((i * 7) % 5) / 4.0)) if i % 2 == 0 else 0.050
        verts.append((r * math.cos(a), 0.0, r * math.sin(a)))
    faces = [(0, 1 + i, 1 + (i + 1) % (2 * n)) for i in range(2 * n)]
    star = _mesh_object("FX_ImpactStar", verts, faces, coll,
                        _emit_mat("MAT_FX_ImpactStar", (0.86, 0.94, 1.00), 22.0))
    star.location = (SOCKET[0], SOCKET[1] - 0.10, SOCKET[2])
    star.rotation_euler = (0.0, _rad(17.0), 0.0)
    for fr, s in ((F_SHATTER, 0.70), (F_SHATTER + 1, 1.15)):
        star.scale = (s, s, s)
        star.keyframe_insert("scale", frame=fr)
    _key_vis(star, [(F0, True), (F_SHATTER - 1, True), (F_SHATTER, False), (F_SHATTER + 2, True)])
    _set_interp(star, "CONSTANT", paths=("scale",))
    return light, star


def _key_pinion_break(tower, th, coll):
    pin = tower["gears"]["Gear_HeroPinion"]
    _key_vis(pin, [(F0, False), (F_SHATTER - 1, False), (F_SHATTER, True)])
    shards = _key_shards(tower, th)
    sparks = _key_sparks(coll)
    light, star = _build_impact_fx(coll)
    return {"shards": shards, "sparks": sparks, "impact_light": light, "impact_star": star}


# ===========================================================================
# 4. 断电 / 复电灯光联动
# ===========================================================================
def _key_power(tower, city):
    nodes = tower["nodes"]
    ll = tower["lantern_light"]
    base_e = float(ll.data.energy)
    # 提灯: f212..224 闪烁熄灭, f556 后随心脏咬合复电
    flicker = ((212, 1.00), (214, 0.28), (216, 0.86), (218, 0.16), (220, 0.58), (222, 0.10),
               (223, 0.34), (224, 0.0))
    keys = [(F0, 1.0)] + list(flicker) + [(F_SEAT, 0.0), (F_SEAT + 6, 1.25), (F_SEAT + 22, 1.0), (F1, 1.0)]
    _key_socket(nodes["lantern_power"].outputs[0], keys)
    _key_prop(ll.data, "energy", [(f, base_e * v) for f, v in keys])
    # 全塔失电暗蓝寂静 → 心脏咬合后金色复燃
    dim = [(F0, 1.0), (F_BLACK0, 1.0), (F_BLACK0 + 4, 0.72), (F_BLACK0 + 8, 0.86), (F_BLACK0 + 12, 0.42),
           (F_BLACK1, 0.40), (F_SEAT, 0.40), (F_SEAT + 6, 1.12), (F_SEAT + 26, 1.0), (F1, 1.0)]
    _key_socket(nodes["tower_dim"].outputs[0], dim)
    # 钟面冷窗光跟随窗外城市灯火 (城市模块自带熄灭 / 重燃时间表)
    back = [(F0, 1.0), (F_BLACK0, 1.0), (F_BLACK1, 0.22), (F_REK0, 0.22),
            (F_REK0 + 78, 1.10), (F1, 1.10)]
    _key_socket(nodes["clock_backlight"].outputs[0], back)
    return {"lantern_keys": keys, "dim_keys": dim}


# ===========================================================================
# 5. 心脏咬合重启 FX: 金色气刷光束片 + 飘浮光尘 + 锁合闪光 + 齿轮暖光池
# ===========================================================================
def _mat_golden_rays():
    mat = bpy.data.materials.new("MAT_FX_GoldenRays")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    emit = N.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*NPR.srgb_to_linear((1.00, 0.76, 0.32)), 1.0)
    emit.inputs["Strength"].default_value = 1.5
    transp = N.new("ShaderNodeBsdfTransparent")
    mix = N.new("ShaderNodeMixShader")
    uv = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(uv.outputs["UV"], sep.inputs[0])
    u, v = sep.outputs["X"], sep.outputs["Y"]
    # 宽度方向: sin(pi*u)^2 软边
    su = _nmath(nt, "SINE", _nmath(nt, "MULTIPLY", u, math.pi))
    edge = _nmath(nt, "MULTIPLY", su, su)
    # 长度方向: 近钟面渐入 → 向塔内渐隐
    near = nt.nodes.new("ShaderNodeMapRange")
    near.inputs["From Min"].default_value = 0.0
    near.inputs["From Max"].default_value = 0.10
    near.inputs["To Min"].default_value = 0.0
    near.inputs["To Max"].default_value = 1.0
    near.clamp = True
    L.new(v, near.inputs["Value"])
    far = _nmath(nt, "POWER", _nmath(nt, "SUBTRACT", 1.0, v), 1.35)
    val = N.new("ShaderNodeValue")
    val.name = "rays_strength"
    val.outputs[0].default_value = 0.0
    alpha = _nmath(nt, "MULTIPLY", _nmath(nt, "MULTIPLY", edge, near.outputs["Result"]),
                   _nmath(nt, "MULTIPLY", far, val.outputs[0]), clamp=True)
    L.new(alpha, mix.inputs["Fac"])
    L.new(transp.outputs[0], mix.inputs[1])
    L.new(emit.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    mat.cycles.emission_sampling = "NONE"
    return mat, val


def _build_golden_rays(coll):
    """穿透玻璃钟面的柔和暖金体积 / 气刷光束片 (9 片扇形光束, 自钟心射向轴心与栈道)。"""
    mat, val = _mat_golden_rays()
    C = Vector(CLOCK_C)
    main = (Vector(SOCKET) - C).normalized()
    side = Vector((1.0, 0.0, 0.0))
    upv = main.cross(side).normalized()
    verts, faces, uvs = [], [], []
    rng = random.Random(556)
    n = 9
    for i in range(n):
        a = rng.uniform(-0.16, 0.16)
        b = rng.uniform(-0.11, 0.11)
        d = (main + side * a + upv * b).normalized()
        phi = math.pi * (i + 0.5) / n
        ref = (side * math.cos(phi) + upv * math.sin(phi)).normalized()
        w = d.cross(ref).normalized()
        L0, L1 = 0.36, rng.uniform(4.6, 5.6)
        w0, w1 = 0.14, rng.uniform(0.55, 0.95)
        base = len(verts)
        for (t, half, uu) in ((L0, w0 * 0.5, 0.0), (L0, w0 * 0.5, 1.0), (L1, w1 * 0.5, 1.0), (L1, w1 * 0.5, 0.0)):
            p = C + d * t + w * (half * (1.0 if uu else -1.0))
            verts.append((p.x, p.y, p.z))
        uvs += [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        faces.append((base, base + 1, base + 2, base + 3))
    ob = _mesh_object("FX_GoldenRays", verts, faces, coll, mat, uvs=uvs)
    ob.visible_transmission = False
    _key_vis(ob, [(F0, True), (F_SEAT - 1, True), (F_SEAT, False)])
    _key_socket(val.outputs[0], [(F0, 0.0), (F_SEAT - 1, 0.0), (F_SEAT + 3, 0.16), (F_SEAT + 24, 0.26),
                                 (F_SEAT + 60, 0.22), (F_SEAT + 100, 0.26), (F1, 0.24)])
    return ob


def _build_motes(coll):
    """飘浮金色光尘粒子 (3 层视差, 自轴心向外绽开并缓缓上升旋转)。"""
    mat = _emit_mat("MAT_FX_HeartMotes", (1.00, 0.82, 0.38), 9.0)
    rng = random.Random(720)
    objs = []
    specs = (("FX_HeartMotes", 44, (0.0, 0.0, 0.055), 0.16),
             ("FX_HeartMotes_B", 28, (0.02, -0.01, 0.085), -0.22),
             ("FX_HeartMotes_C", 22, (-0.02, 0.015, 0.038), 0.30))
    for name, count, drift, spin in specs:
        verts, faces = [], []
        for _ in range(count):
            t = rng.random()
            base = Vector((0.0, 0.0, 0.0)).lerp(Vector(CLOCK_C) - Vector(SOCKET), t * 0.88)
            p = base + Vector((rng.gauss(0.0, 0.62), rng.gauss(0.0, 0.34), rng.gauss(0.0, 0.48)))
            r = rng.uniform(0.009, 0.024)
            v, f = _octa(p.x, p.y, p.z, r, r, r * 1.25)
            b = len(verts)
            verts += v
            faces += [tuple(i + b for i in fc) for fc in f]
        ob = _mesh_object(name, verts, faces, coll, mat)
        ob.location = SOCKET
        ob.visible_transmission = False
        for fr in (F_SEAT - 1, F_SEAT + 2, F_SEAT + 30, F_SEAT + 70, F1):
            u = _clamp((fr - F_SEAT) / float(F1 - F_SEAT))
            s = 0.001 if fr <= F_SEAT else (0.35 if fr == F_SEAT + 2 else (0.92 if fr == F_SEAT + 30 else 1.0))
            ob.scale = (s, s, s)
            ob.location = (SOCKET[0] + drift[0] * u * 8.0, SOCKET[1] + drift[1] * u * 8.0,
                           SOCKET[2] + drift[2] * (fr - F_SEAT))
            ob.rotation_euler = (0.0, spin * u, 0.0)
            ob.keyframe_insert("location", frame=fr)
            ob.keyframe_insert("rotation_euler", frame=fr)
            ob.keyframe_insert("scale", frame=fr)
        _key_vis(ob, [(F0, True), (F_SEAT - 1, True), (F_SEAT, False)])
        objs.append(ob)
    return objs


def _build_lock_flash(coll):
    ld = bpy.data.lights.new("FX_LockFlash", "POINT")
    ld.color = (1.00, 0.78, 0.34)
    ld.shadow_soft_size = 0.10
    ob = bpy.data.objects.new("FX_LockFlash", ld)
    coll.objects.link(ob)
    ob.location = (SOCKET[0], SOCKET[1] - 0.18, SOCKET[2])
    _key_prop(ld, "energy", [(F0, 0.0), (F_SEAT - 3, 0.0), (F_SEAT, 520.0), (F_SEAT + 4, 900.0),
                             (F_SEAT + 14, 260.0), (F_SEAT + 40, 120.0), (F1, 110.0)])
    return ob


def _inject_heart_pool(tower):
    """给钟楼齿轮材质注入 "金色心脏暖光池" (解析距离衰减, 零 Driver), 供 f556 后心脏照亮齿轮群。"""
    ng = bpy.data.node_groups.get("NG_HeartPool")
    if ng is None:
        ng = bpy.data.node_groups.new("NG_HeartPool", "ShaderNodeTree")
        if hasattr(ng, "interface"):
            ng.interface.new_socket(name="Value", in_out="OUTPUT", socket_type="NodeSocketFloat")
        else:
            ng.outputs.new("NodeSocketFloat", "Value")
        val = ng.nodes.new("ShaderNodeValue")
        val.name = "value"
        val.outputs[0].default_value = 0.0
        out = ng.nodes.new("NodeGroupOutput")
        ng.links.new(val.outputs[0], out.inputs[0])
    n_done = 0
    for mat in tower.get("materials", {}).values():
        if mat is None or not getattr(mat, "use_nodes", False):
            continue
        nt = mat.node_tree
        emit = next((n for n in nt.nodes if n.type == "EMISSION"), None)
        if emit is None or not emit.inputs["Color"].links:
            continue
        if any(n.type == "GROUP" and n.node_tree == ng for n in nt.nodes):
            continue
        src = emit.inputs["Color"].links[0].from_socket
        geom = nt.nodes.new("ShaderNodeNewGeometry")
        dist = nt.nodes.new("ShaderNodeVectorMath")
        dist.operation = "DISTANCE"
        dist.inputs[1].default_value = SOCKET
        nt.links.new(geom.outputs["Position"], dist.inputs[0])
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = 0.12
        mr.inputs["From Max"].default_value = 1.75
        mr.inputs["To Min"].default_value = 1.0
        mr.inputs["To Max"].default_value = 0.0
        mr.clamp = True
        try:
            mr.interpolation_type = "SMOOTHSTEP"
        except Exception:
            pass
        nt.links.new(dist.outputs["Value"], mr.inputs["Value"])
        g = nt.nodes.new("ShaderNodeGroup")
        g.node_tree = ng
        m1 = nt.nodes.new("ShaderNodeMath")
        m1.operation = "MULTIPLY"
        m1.use_clamp = True
        nt.links.new(mr.outputs["Result"], m1.inputs[0])
        nt.links.new(g.outputs[0], m1.inputs[1])
        warm = nt.nodes.new("ShaderNodeMix")
        warm.data_type = "RGBA"
        warm.blend_type = "MULTIPLY"
        warm.inputs["Factor"].default_value = 1.0
        nt.links.new(src, warm.inputs["A"])
        warm.inputs["B"].default_value = (3.3, 2.25, 1.02, 1.0)
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MIX"
        nt.links.new(m1.outputs[0], mix.inputs["Factor"])
        nt.links.new(src, mix.inputs["A"])
        nt.links.new(warm.outputs["Result"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], emit.inputs["Color"])
        n_done += 1
    _key_socket(ng.nodes["value"].outputs[0],
                [(F0, 0.0), (F_SEAT - 1, 0.0), (F_SEAT + 2, 0.85), (F_SEAT + 20, 0.62), (F1, 0.55)])
    return n_done


# ===========================================================================
# 6. 小机器人表演 (FK 身体 + 解析 IK 手臂 + 心脏齿轮)
# ===========================================================================
BODY_STAND = {
    "Pelvis": (0.0, 0.0, 0.0), "Torso": (-3.0, 0.0, 0.0), "Neck": (-2.0, 0.0, 0.0), "Head": (-6.0, -8.0, -4.0),
    "Thigh_L": (0.0, 0.0, 0.0), "Shin_L": (0.0, 0.0, 0.0), "Foot_L": (0.0, 0.0, 0.0),
    "Thigh_R": (0.0, 0.0, 0.0), "Shin_R": (0.0, 0.0, 0.0), "Foot_R": (0.0, 0.0, 0.0),
}
ARM_REST = {
    "Shoulder_L": (0.0, 0.0, 0.0), "Shoulder_R": (0.0, 0.0, 0.0),
    "UpperArm_R": (10.0, 0.0, -6.0), "Forearm_R": (25.0, 0.0, 0.0), "Hand_R": (5.0, 0.0, 0.0),
    "Fingers_R": (15.0, 0.0, 0.0), "FingerTip_R": (20.0, 0.0, 0.0), "Thumb_R": (10.0, 0.0, 0.0),
    "UpperArm_L": (8.0, 0.0, 6.0), "Forearm_L": (20.0, 0.0, 0.0), "Hand_L": (6.0, 0.0, 0.0),
    "Fingers_L": (14.0, 0.0, 0.0), "FingerTip_L": (20.0, 0.0, 0.0), "Thumb_L": (12.0, 0.0, 0.0),
}
ARM_LIMP = {   # 垂下肩膀 / 无助
    "Shoulder_L": (-9.0, 0.0, 0.0), "Shoulder_R": (-9.0, 0.0, 0.0),
    "UpperArm_R": (4.0, 0.0, -3.0), "Forearm_R": (9.0, 0.0, 0.0), "Hand_R": (2.0, 0.0, 0.0),
    "Fingers_R": (10.0, 0.0, 0.0), "FingerTip_R": (14.0, 0.0, 0.0), "Thumb_R": (8.0, 0.0, 0.0),
    "UpperArm_L": (3.0, 0.0, 3.0), "Forearm_L": (8.0, 0.0, 0.0), "Hand_L": (2.0, 0.0, 0.0),
    "Fingers_L": (10.0, 0.0, 0.0), "FingerTip_L": (14.0, 0.0, 0.0), "Thumb_L": (8.0, 0.0, 0.0),
}
ARM_SHIELD = {  # 双臂抬起护脸
    "Shoulder_L": (0.0, 0.0, 0.0), "Shoulder_R": (0.0, 0.0, 0.0),
    "UpperArm_R": (80.0, 0.0, 20.0), "Forearm_R": (110.0, 0.0, 0.0), "Hand_R": (-12.0, 0.0, 0.0),
    "Fingers_R": (22.0, 0.0, 0.0), "FingerTip_R": (26.0, 0.0, 0.0), "Thumb_R": (14.0, 0.0, 0.0),
    "UpperArm_L": (76.0, 0.0, -20.0), "Forearm_L": (106.0, 0.0, 0.0), "Hand_L": (-12.0, 0.0, 0.0),
    "Fingers_L": (22.0, 0.0, 0.0), "FingerTip_L": (26.0, 0.0, 0.0), "Thumb_L": (14.0, 0.0, 0.0),
}
ARM_SHOCK = {   # 崩齿瞬间震惊张开双臂 (对标 concept 右上格: 圆灯眼睁大 + 双臂向两侧张开, 绝不挡脸 / 不伸向齿轮)
    "Shoulder_L": (0.0, 0.0, 0.0), "Shoulder_R": (0.0, 0.0, 0.0),
    "UpperArm_R": (-12.0, 0.0, -46.0), "Forearm_R": (30.0, 0.0, 0.0), "Hand_R": (-10.0, 0.0, 0.0),
    "Fingers_R": (26.0, 0.0, 0.0), "FingerTip_R": (30.0, 0.0, 0.0), "Thumb_R": (16.0, 0.0, 0.0),
    "UpperArm_L": (-10.0, 0.0, 46.0), "Forearm_L": (26.0, 0.0, 0.0), "Hand_L": (-10.0, 0.0, 0.0),
    "Fingers_L": (26.0, 0.0, 0.0), "FingerTip_L": (30.0, 0.0, 0.0), "Thumb_L": (16.0, 0.0, 0.0),
}
ARM_WALK = {    # v5: 失去心脏后「死重」般无力垂荡的双臂 — 双肩垮塌 -18°, 肘几乎不弯, 手指松垮
    "Shoulder_L": (-18.0, 0.0, 0.0), "Shoulder_R": (-18.0, 0.0, 0.0),
    "UpperArm_R": (4.0, 0.0, -3.0), "Forearm_R": (6.0, 0.0, 0.0), "Hand_R": (2.0, 0.0, 0.0),
    "Fingers_R": (10.0, 0.0, 0.0), "FingerTip_R": (14.0, 0.0, 0.0), "Thumb_R": (8.0, 0.0, 0.0),
    "UpperArm_L": (3.0, 0.0, 3.0), "Forearm_L": (5.0, 0.0, 0.0), "Hand_L": (2.0, 0.0, 0.0),
    "Fingers_L": (10.0, 0.0, 0.0), "FingerTip_L": (14.0, 0.0, 0.0), "Thumb_L": (8.0, 0.0, 0.0),
}
ARM_WALK_SWING = 5.0     # v5: 死重手臂的摆幅 (原 9°) — 越走越沉, 几乎只是垂荡
SIT_POSE = {
    # 慵懒疲惫的向后斜靠坐姿: 躯干后仰 22° 靠向齿轮井护沿与右下青铜巨轮, 双腿不对称地向前舒展在木地板上。
    # (Thigh/Shin 角度经 BVH 实测标定: 两靴底同时贴 Z = 0.000 ± 0.004 m, 零穿地零悬空)
    "Pelvis": (0.0, 0.0, 0.0), "Torso": (24.0, 0.0, 0.0), "Neck": (-10.0, 0.0, 0.0), "Head": (-18.0, 17.0, -14.0),
    "Thigh_L": (87.0, 0.0, 15.0), "Shin_L": (-16.0, 0.0, 0.0), "Foot_L": (24.0, 0.0, 14.0),
    "Thigh_R": (87.0, 0.0, -11.0), "Shin_R": (-18.0, 0.0, 0.0), "Foot_R": (30.0, 0.0, -16.0),
}
# 落座后双臂彻底松弛 (纯世界坐标目标, 不随躯干后仰漂移):
#   双肩自然下沉 20° (Shoulder 骨下旋), 双肘微弯, 手掌/手指轻柔搭在身侧木地板上 (掌心贴地, 绝不悬空)
SIT_SHOULDER_DROP = -20.0
SIT_ARMS = {
    "L": dict(off=(-0.305, 0.010, 0.042), pole=(-0.85, -0.45, -0.20), fd=(-0.32, 0.94, -0.08), pn=(0.0, 0.0, -1.0)),
    "R": dict(off=(0.300, -0.020, 0.042), pole=(0.85, -0.45, -0.20), fd=(0.30, 0.94, -0.08), pn=(0.0, 0.0, -1.0)),
}


def _key_body(assets, f, root, yaw, pose=None, lid=0.06, hatch=0.0, pelvis_loc=(0.0, 0.0, 0.0)):
    p = dict(BODY_STAND)
    p.update(pose or {})
    pl = p.pop("Pelvis", (0.0, 0.0, 0.0))
    R.pose_robot(assets, f, p)
    R.pose_robot(assets, f, {"Pelvis": {"rot": pl, "loc": pelvis_loc}})
    R.set_eyelid_close(assets, f, lid)
    R.set_hatch_angle(assets, f, hatch)
    R.set_robot_root(assets, f, root, yaw_deg=yaw)


def _key_arms_fk(assets, f, pose=None):
    p = dict(ARM_REST)
    p.update(pose or {})
    R.pose_robot(assets, f, p)


def _torso_delta(assets, f):
    vals = R._fcurve_values(assets["rig"], f)
    return R._pose_mat(assets["rig"], "Torso", vals, {}) @ assets["rig"].data.bones["Torso"].matrix_local.inverted()


def _l2w(assets, f, v):
    """机器人静止坐标 → 世界坐标 (含 Root 位移 / 朝向 / 躯干姿态)。"""
    return _torso_delta(assets, f) @ Vector(v)


def _l2w_dir(assets, f, v):
    return (_torso_delta(assets, f).to_3x3() @ Vector(v)).normalized()


def _root_state(assets, f):
    """Root 骨在该帧的世界位移 (x, y, z) 与 yaw (rad) —— 不含躯干倾斜, 供落座手臂的世界坐标目标使用。"""
    vals = R._fcurve_values(assets["rig"], f)
    loc = [vals.get(('pose.bones["Root"].location', i), 0.0) for i in range(3)]
    rot = [vals.get(('pose.bones["Root"].rotation_euler', i), 0.0) for i in range(3)]
    return Vector((loc[0], -loc[2], loc[1])), rot[1]       # set_robot_root: location = (x, z, -y)


def _root_dir(assets, f, v):
    """机器人局部方向 → 世界方向 (仅 Root yaw, 不含躯干倾斜)。"""
    _, yaw = _root_state(assets, f)
    c, s = math.cos(yaw), math.sin(yaw)
    return Vector((v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2]))


def _hand_frame(assets, f, side):
    """当前帧手掌的腕部世界位置 / 手指方向 / 掌心法线。"""
    vals = R._fcurve_values(assets["rig"], f)
    M = R._pose_mat(assets["rig"], f"Hand_{side}", vals, {})
    R3 = M.to_3x3()
    fd = (R3 @ Vector((0.0, 1.0, 0.0))).normalized()
    pn = (R3 @ Vector((1.0, 0.0, 0.0))).normalized() * (1.0 if side == "L" else -1.0)
    return M.translation.copy(), fd, pn


def _key_robot_body(assets):
    """全身 FK 关键帧 (不含手臂): 4 幕走位 / 重心 / 头部 / 眼睑 / 胸舱门。"""
    A1 = ACT1_POS
    A1B = (-0.16, 0.68, 0.0)          # Act 1 倾身维护时的小步前移
    A2 = ACT3_ROOT                   # 崩齿后踉跄半步的落点
    # ---------------- Act 1: 呼吸 / 观察 / 维护齿轮 ----------------
    act1 = [
        (1,   A1,  dict(Torso=(-3.0, 0, 0), Neck=(-2.0, 0, 2.0), Head=(-6.0, -8.0, 4.0)), 0.06),
        (26,  A1,  dict(Torso=(-4.2, 0, 1.2), Neck=(-2.0, 0, 2.6), Head=(-9.0, -10.0, 5.0)), 0.06),
        (50,  A1,  dict(Torso=(-3.0, 0, -1.0), Neck=(-2.0, 0, 2.5), Head=(-5.0, -6.0, 6.0)), 0.06),
        (62,  A1,  dict(Torso=(-6.0, 0, 0), Neck=(-3.0, 0, 3.0), Head=(-10.0, -12.0, 8.0)), 0.02),
        (72,  A1B, dict(Torso=(-11.0, 0, 0.5), Neck=(-4.0, 0, 4.0), Head=(-13.0, -14.0, 10.0)), 0.00),
        (96,  A1B, dict(Torso=(-10.0, 0, -0.4), Neck=(-4.0, 0, 4.0), Head=(-11.0, -12.0, 10.0)), 0.04),
        (120, A1B, dict(Torso=(-11.0, 0, 0.4), Neck=(-4.0, 0, 4.0), Head=(-13.0, -15.0, 10.0)), 0.04),
        (140, A1B, dict(Torso=(-6.0, 0, 0), Neck=(-3.0, 0, 3.0), Head=(-8.0, -10.0, 8.0)), 0.08),
        (156, A1B, dict(Torso=(-3.0, 0, 0), Neck=(-2.0, 0, 2.0), Head=(-13.0, -6.0, 4.0)), 0.10),
        (168, A1B, dict(Torso=(-3.0, 0, 0), Neck=(-2.0, 0, 0.0), Head=(-5.0, -6.0, -2.0)), 0.06),
    ]
    # ---------------- Act 2: 警觉 → 崩齿爆闪后仰踉跄 (身体顺势向左偏转, 背朝右后方退开) → 仰望熄灯 ----------------
    #      头部额外向左转 (Head rz > 0) → 惊愕的圆灯眼正对左侧机位 (对标 concept 右上格)
    act2 = [
        (180, A1B, ACT1_YAW, dict(Torso=(-13.0, 0, 0), Neck=(-5.0, 0, 2.0), Head=(-16.0, -12.0, 4.0)), -0.10),
        (190, A1B, 24.0, dict(Torso=(-14.0, 0, 0), Neck=(-5.0, 0, 4.0), Head=(-17.0, -13.0, 16.0)), -0.18),
        (196, A1B, 18.0, dict(Torso=(-8.0, 0, 0), Neck=(-2.0, 0, 6.0), Head=(-8.0, -10.0, 30.0)), -0.35),
        (199, (-0.13, 0.64, 0.0), 30.0, dict(Torso=(9.0, 0, -2.0), Neck=(4.0, 0, 8.0), Head=(6.0, -6.0, 38.0),
                                             Thigh_R=(-16.0, 0, -2.0), Shin_R=(-22.0, 0, 0), Foot_R=(10.0, 0, 0),
                                             Thigh_L=(10.0, 0, 2.0), Shin_L=(-6.0, 0, 0)), -0.35),
        (204, (-0.09, 0.59, 0.0), 40.0, dict(Torso=(12.0, 0, -3.0), Neck=(5.0, 0, 9.0), Head=(8.0, -4.0, 42.0),
                                             Thigh_R=(-8.0, 0, -2.0), Shin_R=(-12.0, 0, 0), Foot_R=(6.0, 0, 0),
                                             Thigh_L=(14.0, 0, 2.0), Shin_L=(-10.0, 0, 0)), -0.30),
        (210, (-0.07, 0.54, 0.0), ACT2_YAW_SHOCK, dict(Torso=(7.0, 0, -2.0), Neck=(3.0, 0, 9.0),
                                                      Head=(4.0, -4.0, 42.0)), -0.20),
        (220, (-0.08, 0.51, 0.0), ACT2_YAW_SHOCK, dict(Torso=(4.0, 0, -1.0), Neck=(2.0, 0, 9.0),
                                                      Head=(0.0, -4.0, 42.0)), -0.08),
        (240, (-0.12, 0.50, 0.0), 42.0, dict(Torso=(2.0, 0, 0), Neck=(0.0, 0, 8.0), Head=(-2.0, -3.0, 36.0)), 0.02),
        (250, (-0.16, 0.50, 0.0), 38.0, dict(Torso=(1.0, 0, 0), Neck=(0.0, 0, 6.0), Head=(-4.0, -2.0, 26.0)), 0.05),
        (280, A2, 26.0, dict(Torso=(0.0, 0, 0), Neck=(3.0, 0, 2.0), Head=(10.0, -3.0, 12.0)), 0.12),
        (310, A2, 14.0, dict(Torso=(1.0, 0, 0), Neck=(4.0, 0, 0), Head=(14.0, -4.0, 6.0)), 0.16),
        (336, A2, 6.0, dict(Torso=(3.0, 0, 0), Neck=(4.0, 0, 0), Head=(8.0, -4.0, 2.0)), 0.20),
    ]
    # ---------------- Act 3: 面向相机 — 低头看胸口 / 犹豫 / 坚定点头 / 取心 ----------------
    A3 = ACT3_ROOT
    # v5: 取心后「油尽灯枯」的下肢姿态 — 双膝发软 (骨盆由 _solve_pelvis_drop 逐帧锁脚底贴 Z=0)
    WEAK3 = dict(Thigh_L=(15.0, 0.0, 0.0), Shin_L=(-28.0, 0.0, 0.0), Foot_L=(13.0, 0.0, 0.0),
                 Thigh_R=(16.0, 0.0, 0.0), Shin_R=(-30.0, 0.0, 0.0), Foot_R=(14.0, 0.0, 0.0))
    act3 = [
        (337, A3, dict(Torso=(0.0, 0, 0), Neck=(0.0, 0, 0), Head=(-4.0, 0, 0)), 0.18, 0.0),
        (345, A3, dict(Torso=(-2.0, 0, 0), Neck=(-3.0, 0, 0), Head=(-10.0, 0, 0)), 0.16, 0.0),
        (356, A3, dict(Torso=(-5.0, 0, 0), Neck=(-8.0, 0, 0), Head=(-26.0, 0, 0)), 0.14, 0.0),
        (362, A3, dict(Torso=(-5.0, 0, 1.5), Neck=(-8.0, 0, 2.0), Head=(-28.0, 0, 6.0)), 0.14, 0.0),
        (367, A3, dict(Torso=(-3.0, 0, 0), Neck=(-5.0, 0, 0), Head=(-18.0, 0, 0)), 0.10, 0.0),
        (371, A3, dict(Torso=(-6.0, 0, 0), Neck=(-9.0, 0, 0), Head=(-32.0, 0, 0)), 0.08, 0.0),
        (378, A3, dict(Torso=(-4.0, 0, 0), Neck=(-7.0, 0, 0), Head=(-26.0, 0, 0)), 0.08, 0.0),
        (384, A3, dict(Torso=(-3.5, 0, 0), Neck=(-6.5, 0, 0), Head=(-24.0, 0, 0)), 0.08, 0.0),
        (390, A3, dict(Torso=(-3.0, 0, 0), Neck=(-6.0, 0, 0), Head=(-23.0, 0, 0)), 0.07, 8.0),
        (396, A3, dict(Torso=(-2.5, 0, 0), Neck=(-5.5, 0, 0), Head=(-21.0, 0, -2.0)), 0.05, 42.0),
        (403, A3, dict(Torso=(-2.0, 0, 0), Neck=(-5.0, 0, 0), Head=(-20.0, 0, -3.0)), 0.04, 102.0),
        # v5: f408..420 俯身探向胸腔 — 躯干前倾 -10° 使肩前移 4 cm, 前臂完全落在门框环外 (零穿模),
        #     且肘基点更低 → 双肘可严格低于双肩 8 cm
        (410, A3, dict(Torso=(-6.0, 0, 0), Neck=(-6.0, 0, 0), Head=(-22.0, 0, -4.0)), 0.04, 135.0),
        (420, A3, dict(Torso=(-10.0, 0, 0), Neck=(-7.0, 0, 0), Head=(-24.0, 0, 0)), 0.06, 135.0),
        # v5: 心脏拔出胸腔的一刹那 (f424) 双膝一软 / 躯干佝偻 / 头沉重低垂 + 眼睑沉重半垂
        (424, A3, dict(Torso=(-11.0, 0, 0.3), Neck=(-7.0, 0, 0), Head=(-25.0, 0, 0.6),
                       Thigh_L=(8.0, 0, 0), Shin_L=(-15.0, 0, 0), Foot_L=(7.0, 0, 0),
                       Thigh_R=(9.0, 0, 0), Shin_R=(-16.0, 0, 0), Foot_R=(7.5, 0, 0)), 0.30, 135.0),
        (430, A3, dict(WEAK3, Torso=(-12.0, 0, 0.5), Neck=(-8.0, 0, 0), Head=(-26.0, 0, 1.4)), 0.44, 135.0),
        (442, A3, dict(WEAK3, Torso=(-13.5, 0, -1.0), Neck=(-9.0, 0, 0), Head=(-27.0, 0, -1.8)), 0.48, 135.0),
        (470, A3, dict(WEAK3, Torso=(-12.5, 0, 1.2), Neck=(-8.0, 0, 0), Head=(-25.0, 0, 2.0)), 0.50, 135.0),
        (505, A3, dict(WEAK3, Torso=(-11.5, 0, -0.9), Neck=(-7.0, 0, 0), Head=(-24.0, 0, -1.4)), 0.52, 135.0),
        (528, A3, dict(WEAK3, Torso=(-10.5, 0, 0.6), Neck=(-7.0, 0, 0), Head=(-24.0, 0, 1.0)), 0.55, 135.0),
    ]
    # ---------------- Act 4: 迈步上前推入轴心 ----------------
    # v5: 推心阶段带屈膝与前倾, 拼尽最后一口气把心推进轴心; 眼睑沉重半垂
    WEAK4 = dict(Thigh_L=(13.0, 0.0, 0.0), Shin_L=(-24.0, 0.0, 0.0), Foot_L=(11.0, 0.0, 0.0),
                 Thigh_R=(14.0, 0.0, 0.0), Shin_R=(-26.0, 0.0, 0.0), Foot_R=(12.0, 0.0, 0.0))
    act4 = [
        (529, ACT4_ROOT0, 0.0, dict(WEAK4, Torso=(-10.0, 0, 0), Neck=(-3.0, 0, 0), Head=(-4.0, 0, 0)), 0.55, 0.0),
        (536, (0.0, 0.76, 0.0), 0.0, dict(WEAK4, Torso=(-10.0, 0, 0), Neck=(-2.0, 0, 0), Head=(3.0, 0, 0)), 0.52, 0.0),
        (544, (0.0, 0.88, 0.0), 0.0, dict(WEAK4, Torso=(-10.0, 0, 0), Neck=(0.0, 0, 0), Head=(11.0, 0, 0)), 0.50, 0.0),
        (550, (0.0, 0.94, 0.0), 0.0, dict(WEAK4, Torso=(-10.0, 0, 0), Neck=(1.0, 0, 0), Head=(16.0, 0, 0)), 0.50, 0.0),
        (556, ACT4_ROOT1, 0.0, dict(WEAK4, Torso=(-10.0, 0, 0), Neck=(2.0, 0, 0), Head=(19.0, 0, 0)), 0.52, 0.0),
    ]
    for f, root, pose, lid in act1:
        _key_body(assets, f, root, ACT1_YAW, pose, lid, 0.0)
    for f, root, yaw, pose, lid in act2:
        _key_body(assets, f, root, yaw, pose, lid, 0.0)
    for f, root, pose, lid, hatch in act3:
        _key_body(assets, f, root, ACT3_YAW, pose, lid, hatch)
    for f, root, yaw, pose, lid, hatch in act4:
        _key_body(assets, f, root, yaw, pose, lid, hatch)
    # Act 2 f196..f250: 逐帧固化插值姿态 + 逐帧求解骨盆高度 → 踉跄后退全程严格贴地 (零穿地)
    for f in range(196, 251):
        _rekey_body_frame(assets, f, BODY_BONES)
        _solve_pelvis_drop(assets, f, hi=0.12)
    # v5: Act 3 f420..528 (取心后双膝发软) + Act 4 f529..557 (带屈膝推心) 逐帧锁脚底贴 Z=0
    for f in range(420, 558):
        _rekey_body_frame(assets, f, BODY_BONES)
        _solve_pelvis_drop(assets, f, hi=0.02)

    # 胸舱门: f372..410 由 0° 扳开到 112° (其余帧由上面各关键帧给定)
    for f, deg in ((372, 0.0), (378, 6.0), (388, 52.0), (398, 96.0), (410, 112.0)):
        R.set_hatch_angle(assets, f, deg)

    # 自然眨眼 (Act 1 两次 + Act 3 / Act 4 慢眨)
    for f0, dur, base in ((38, 4, 0.06), (128, 4, 0.06), (352, 5, 0.14), (462, 6, 0.50), (600, 6, 0.62)):
        for k, amt in ((0, None), (2, 1.0), (dur, None)):
            fr = f0 + k
            R.set_eyelid_close(assets, fr, base if amt is None else amt)

    # ---------------- Act 4: 让开心脏视线 → 步履渐缓走向右侧 → 原地转身 → 面向镜头坐下合眼 ----------------
    gait = {}
    # ---- f558..574: 心脏咬合锁入后立即向左让开 (使 f576 金色心脏 100% 无遮挡) ----
    for f in range(F_CLEAR0, F_CLEAR1 + 1):
        u = _smooth((f - F_CLEAR0) / float(F_CLEAR1 - F_CLEAR0))
        x = _lerp(ACT4_ROOT1[0], ACT4_CLEAR_X, u)
        y = _lerp(ACT4_ROOT1[1], ACT4_ROOT1[1] - 0.12, u)   # v5: 无力地向左后方踉跄退开 (头不碰 Fine_A)
        ph = 2.0 * math.pi * 2.0 * u                    # v5: 两个踉跄小步 (不再轻快碎步)
        s, c = math.sin(ph), math.cos(ph)
        amp = 9.0 * math.sin(math.pi * u)               # 起步 / 收步时收腿
        gait[f] = (s, amp)
        _key_body(assets, f, (x, y, 0.0), _lerp(0.0, ACT4_CLEAR_YAW, u),
                  dict(Torso=(-14.0, 0, 3.5 * s), Neck=(-5.0, 0, 0),
                       Head=(_lerp(19.0, 15.0, u), 0, _lerp(0.0, -18.0, u)),      # 脸始终朝向心脏
                       Thigh_L=(13.0 + amp * s, 0, 2.0), Shin_L=(-24.0 - 1.3 * amp * max(0.0, c), 0, 0),
                       Foot_L=(11.0 - 0.3 * amp * s, 0, 0),
                       Thigh_R=(14.0 - amp * s, 0, -2.0), Shin_R=(-26.0 - 1.3 * amp * max(0.0, -c), 0, 0),
                       Foot_R=(12.0 + 0.3 * amp * s, 0, 0)),
                  lid=_lerp(0.52, 0.60, u), hatch=0.0)

    # ---- f576..630: 步履渐缓走向右侧 → 原地转身约 120° 面向镜头 → 稳稳坐下 (f630 坐稳) ----
    # 路线: 先沿 y≈0.86 横移到齿轮井左侧 (让开 Gear_Fine_C / 齿轮支柱), 末段再向前贴近齿轮井护沿。
    p0 = (ACT4_CLEAR_X, ACT4_ROOT1[1] - 0.12)         # v5: 与让开段终点一致 (向左后方退开 12 cm)
    p1 = (REST_POS[0], REST_POS[1])
    _Y_DETOUR = 0.32                                  # 末段向前贴近护沿的位移量 (中段 y≈0.76 让开 Gear_Fine_C)

    def _walk_xy(u):
        sx = _smooth(u / 0.74)
        x = _lerp(p0[0], p1[0], sx)
        y = _lerp(p0[1], p1[1] - _Y_DETOUR, sx) + _Y_DETOUR * _smooth((u - 0.78) / 0.22)
        return x, y

    _key_body(assets, F_SIT1, REST_POS, SIT_YAW, SIT_POSE, lid=0.70, hatch=0.0, pelvis_loc=(0.0, 0.0, 0.0))
    drop = _solve_sit_drop(assets, F_SIT1)
    arc, prev = 0.0, p0
    for f in range(F_WALK0, F_WALK1 + 1):
        t = (f - F_WALK0) / float(F_WALK1 - F_WALK0)
        u = 0.6 * _smooth(t) + 0.4 * (1.0 - (1.0 - t) ** 1.4)     # 起步柔和 + 越走越慢 (步履渐缓)
        x, y = _walk_xy(u)
        arc += math.hypot(x - prev[0], y - prev[1])                # 实际弧长 → 腿摆相位严格同步
        prev = (x, y)
        yaw = _lerp(ACT4_CLEAR_YAW, SIT_YAW, _smooth(t))          # 转身面向镜头 (-Y 略偏 -X)
        w = _smooth((f - F_SIT0) / float(F_SIT1 - F_SIT0))        # 0 站 → 1 坐
        ph = 2.0 * math.pi * arc / (2.0 * STRIDE)                  # 腿摆相位与累计位移同步 → 零滑步
        s, c = math.sin(ph), math.cos(ph)
        amp = 17.0 * (1.0 - w)
        gait[f] = (s, amp)
        tl, tr = amp * s, -amp * s
        # v5: 明显佝偻驼背 (Torso 前倾 -17°) + 左右疲惫晃动 (roll ±5°) + 屈膝拖沓 + 头沉重
        walk = dict(Torso=(-17.0, 0, 5.0 * s), Neck=(-6.0, 0, 0),
                    Head=(_lerp(15.0, -3.0, _smooth(t / 0.6)), 0, -2.2 * s),
                    Thigh_L=(13.0 + tl, 0, 2.0), Shin_L=(-24.0 - 1.3 * amp * max(0.0, c), 0, 0),
                    Foot_L=(11.0 - 0.3 * tl, 0, 0),
                    Thigh_R=(14.0 + tr, 0, -2.0), Shin_R=(-26.0 - 1.3 * amp * max(0.0, -c), 0, 0),
                    Foot_R=(12.0 - 0.3 * tr, 0, 0))
        pose = {}
        for bone in ("Torso", "Neck", "Head", "Thigh_L", "Shin_L", "Foot_L", "Thigh_R", "Shin_R", "Foot_R"):
            a, b = walk[bone], SIT_POSE[bone]
            pose[bone] = tuple(_lerp(a[i], b[i], w) for i in range(3))
        drop_walk = -0.42 * (1.0 - math.cos(_rad(max(abs(tl), abs(tr)))))
        _key_body(assets, f, (x, y, 0.0), yaw, pose, lid=_lerp(0.60, 0.70, w), hatch=0.0,
                  pelvis_loc=(0.0, _lerp(drop_walk, drop, w), 0.0))
    # 落座过渡逐帧重新求解骨盆下沉量 → 全程严格贴 Z = 0 (零穿地)
    for f in range(F_CLEAR0, F_SIT1 + 1):
        _solve_pelvis_drop(assets, f, hi=0.12)        # 让开 / 行走 / 落座: 摆腿时允许骨盆微抬

    # ---- f630..720: 头部安详低垂侧歪, 机械眼睑轻轻合上, 眼灯温柔暗淡 ----
    for f, head, lid in ((F_PEACE0, (-13.0, 12.0, -11.0), 0.74),
                         (668, (-16.0, 15.0, -13.0), 0.90),
                         (684, (-18.0, 17.0, -14.0), 1.0),
                         (692, (-18.0, 17.0, -14.0), 1.0),
                         (F1, (-18.0, 17.0, -14.0), 1.0)):
        _key_body(assets, f, REST_POS, SIT_YAW, dict(SIT_POSE, Head=head), lid=lid, hatch=0.0,
                  pelvis_loc=(0.0, drop, 0.0))
    return {"sit_drop": drop, "clear": (F_CLEAR0, F_CLEAR1), "walk": (F_WALK0, F_WALK1),
            "sit": (F_SIT0, F_SIT1), "gait": gait}


_NP_VERTS = {}


def _np_verts(ob):
    """网格顶点 (N, 3) float64 numpy 缓存 (按 物体名 + 顶点数 校验, 安全跨场景复用)。"""
    n = len(ob.data.vertices)
    c = _NP_VERTS.get(ob.name)
    if c is None or c[0] != n:
        co = np.empty(n * 3, dtype=np.float32)
        ob.data.vertices.foreach_get("co", co)
        c = (n, co.reshape(-1, 3).astype(np.float64))
        _NP_VERTS[ob.name] = c
    return c[1]


def _min_z_body(assets, frame):
    """坐姿最低点 (仅统计腿 / 躯干 / 头部网格, 手臂由 IK 另行摆放)。"""
    by = {ob.name: ob for ob in assets["meshes"]}
    vals = R._fcurve_values(assets["rig"], frame)
    cache = {}
    best = float("inf")
    for g in ("leg_L", "leg_R", "torso", "head"):
        for n in R._GROUPS.get(g, ()):
            if n in by:
                M = np.array(R._object_world_at(assets, by[n], frame, vals, cache), dtype=np.float64)
                co = _np_verts(by[n])
                # 显式逐分量加权 (不用 BLAS matmul: 非连续视图会触发 numpy 虚假 FP 警告)
                z = co[:, 0] * M[2, 0] + co[:, 1] * M[2, 1] + co[:, 2] * M[2, 2] + M[2, 3]
                best = min(best, float(z.min()))
    return best


def _solve_pelvis_drop(assets, frame, iters=22, hi=0.0):
    """二分求该帧骨盆下沉量, 使最低点严格贴 Z = 0 (落座过渡 / 行走 / 后退逐帧调用 → 全程零穿地)。

    hi > 0 时允许骨盆上抬 (行走摆腿 / 后退踉跄时脚会短暂入地, 需上抬而非下沉)。
    """
    pb = assets["rig"].pose.bones["Pelvis"]

    def min_z_at(drop):
        pb.location = (0.0, drop, 0.0)
        pb.keyframe_insert("location", frame=frame)
        return _min_z_body(assets, frame)

    lo = -0.50
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        if min_z_at(mid) > 0.0:
            hi = mid
        else:
            lo = mid
    min_z_at(0.5 * (lo + hi))
    return 0.5 * (lo + hi)


def _rekey_body_frame(assets, f, bones):
    """把给定帧的插值姿态固化为关键帧 (供逐帧求解骨盆高度, 保持原关键帧曲线形状)。"""
    rig = assets["rig"]
    vals = R._fcurve_values(rig, f)
    for name in bones:
        pb = rig.pose.bones[name]
        pb.location = [vals.get((f'pose.bones["{name}"].location', i), 0.0) for i in range(3)]
        pb.rotation_euler = [vals.get((f'pose.bones["{name}"].rotation_euler', i), 0.0) for i in range(3)]
        pb.keyframe_insert("location", frame=f)
        pb.keyframe_insert("rotation_euler", frame=f)


BODY_BONES = ("Root", "Pelvis", "Torso", "Neck", "Head",
              "Thigh_L", "Shin_L", "Foot_L", "Thigh_R", "Shin_R", "Foot_R")


def _solve_sit_drop(assets, frame):
    """二分求骨盆下沉量, 使坐姿最低点严格贴 Z = 0 (与 mod_clock_robot._qa_poses 同法)。"""
    return _solve_pelvis_drop(assets, frame, iters=40)


def _grip_world(assets, frame, G, dirs, curl=(62.0, 55.0), thumb=28.0, palm_y=0.020, poles=None, grip_r=None):
    """世界空间双手捧心: G = 心脏齿轮世界矩阵, dirs = {"L": 世界方向, "R": 世界方向}。

    掌心贴齿顶圆外缘 (留 4 mm), 手指沿齿轮轴向越过正面棱边; 全部纯 FK 关键帧。
    """
    Rg = G.to_3x3()
    ex = (Rg @ Vector((1.0, 0.0, 0.0))).normalized()
    ez = (Rg @ Vector((0.0, 0.0, 1.0))).normalized()
    fdir = (Rg @ Vector((0.0, 1.0, 0.0))).normalized()
    out = {}
    for side in ("L", "R"):
        d = Vector(dirs[side]).normalized()
        th = math.atan2(d.dot(ex), -d.dot(ez))          # 世界方向 → 齿轮局部抓握角
        r_hat = Vector((math.sin(th), 0.0, -math.cos(th)))
        wrist = G @ (r_hat * (grip_r if grip_r is not None else GEAR_RA + 0.004 + PALM_HALF_THICK)
                     + Vector((0.0, palm_y - PALM_CENTER_DIST, 0.0)))
        pn = -(Rg @ r_hat).normalized()
        sg = 1.0 if side == "R" else -1.0
        pole = Vector(poles[side]) if poles and poles.get(side) is not None else Vector((sg * 0.75, -0.35, -0.55))
        info = R.aim_arm(assets, side, frame, wrist, pole=pole, hand_f=fdir, hand_p=pn)
        R.pose_robot(assets, frame, {f"Fingers_{side}": (curl[0], 0.0, 0.0),
                                     f"FingerTip_{side}": (curl[1], 0.0, 0.0),
                                     f"Thumb_{side}": (thumb, 0.0, 0.0)})
        out[side] = {"wrist": tuple(round(c, 4) for c in wrist), "reach": round(float(info["reach"]), 4)}
    return out


def _key_robot_arms(assets, tower, gait=None):
    """手臂: FK 段落 + 解析 IK 段落 (在拍二 STEPPED 生效后的骨架上求值, 双手严格贴合心脏)。"""
    gait = gait or {}
    # ---- FK 手臂 (全部身体关键帧处) ----
    fk = [(1, None), (26, None), (50, None), (62, None), (72, None), (96, None), (120, None), (140, None),
          (156, None), (168, None),
          (180, None), (190, None), (196, ARM_SHOCK), (199, ARM_SHOCK), (204, ARM_SHOCK),
          (210, ARM_SHOCK), (220, ARM_SHOCK), (240, ARM_SHOCK), (250, ARM_LIMP), (280, ARM_LIMP),
          (310, ARM_LIMP), (336, ARM_LIMP),
          (337, ARM_LIMP), (345, ARM_LIMP), (356, ARM_LIMP), (362, ARM_LIMP), (367, ARM_LIMP), (371, ARM_LIMP),
          (378, None), (396, None), (410, None), (420, None), (432, None), (470, None), (505, None),
          (528, None),
          (529, None), (536, None), (544, None), (550, None), (556, None)]
    for f, pose in fk:
        _key_arms_fk(assets, f, pose)
    # ---- Act 4: 让开 / 行走 / 转身 / 落座 手臂 (与腿摆同相位, 随步伐轻摆; 落座时缓缓收向身侧) ----
    for f in range(F_CLEAR0, F_WALK1 + 1):
        s, amp = gait.get(f, (0.0, 0.0))
        k = amp / 17.0                                   # 摆幅权重 (让开段 / 落座段自动收小)
        w = _smooth((f - F_SIT0) / float(F_SIT1 - F_SIT0))
        p = dict(ARM_WALK)
        p["Shoulder_L"] = (_lerp(-18.0, SIT_SHOULDER_DROP, w), 0.0, 0.0)    # v5: 双肩死沉垮塌 -18°
        p["Shoulder_R"] = (_lerp(-18.0, SIT_SHOULDER_DROP, w), 0.0, 0.0)
        p["UpperArm_R"] = (_lerp(4.0, 16.0, w) - ARM_WALK_SWING * s * k, 0.0, _lerp(-3.0, -8.0, w))
        p["UpperArm_L"] = (_lerp(3.0, 16.0, w) + ARM_WALK_SWING * s * k, 0.0, _lerp(3.0, 8.0, w))
        p["Forearm_R"] = (_lerp(6.0, 20.0, w) - 2.5 * s * k, 0.0, 0.0)
        p["Forearm_L"] = (_lerp(5.0, 19.0, w) + 2.5 * s * k, 0.0, 0.0)
        _key_arms_fk(assets, f, p)

    # ---- Act 4: 落座后双臂彻底松弛 (IK, f620..720) ----
    #   左手掌轻柔搭在大腿根 (肘明显弯曲), 右手臂近乎伸直撑在身侧木地板上 (掌心贴地, 绝不悬空)
    f_ik0 = F_SIT0 + 8
    for side in ("L", "R"):
        cfg = SIT_ARMS[side]
        w0, f0, p0 = _hand_frame(assets, f_ik0, side)
        for f in list(range(f_ik0, F_SIT1 + 1)) + [F_PEACE0, 668, 684, 692, F1]:
            u = _smooth((f - f_ik0) / float(F_SIT1 - f_ik0))
            root, _yaw = _root_state(assets, f)
            tw = root + _root_dir(assets, f, cfg["off"])
            tf = _root_dir(assets, f, cfg["fd"]).normalized()
            tp = _root_dir(assets, f, cfg["pn"]).normalized()
            R.aim_arm(assets, side, f, w0.lerp(tw, u), pole=_root_dir(assets, f, cfg["pole"]),
                      hand_f=f0.lerp(tf, u).normalized(), hand_p=p0.lerp(tp, u).normalized())
            R.pose_robot(assets, f, {f"Shoulder_{side}": (SIT_SHOULDER_DROP, 0.0, 0.0),
                                     f"Fingers_{side}": (_lerp(12.0, 4.0, u), 0.0, 0.0),
                                     f"FingerTip_{side}": (_lerp(16.0, 6.0, u), 0.0, 0.0),
                                     f"Thumb_{side}": (_lerp(9.0, 5.0, u), 0.0, 0.0)})

    # ---- Act 1: 右手抬起轻柔维护青铜齿轮 (IK, f60..140) ----
    w0, f0, p0 = _hand_frame(assets, 60, "R")
    w1, f1, p1 = _hand_frame(assets, 140, "R")
    reach = Vector((0.115, 1.010, 0.800))
    tf = Vector((0.05, 0.95, 0.30)).normalized()
    tp = Vector((-0.20, 0.25, -0.95)).normalized()
    for f in range(60, 141):
        if f <= 72:
            u = _smooth((f - 60) / 12.0)
            w = w0.lerp(reach, u)
            fd = f0.lerp(tf, u).normalized()
            pn = p0.lerp(tp, u).normalized()
        elif f <= 132:
            phi = 2.0 * math.pi * (f - 84) / 16.0
            amp = 0.022 * _smooth((f - 72) / 10.0)
            w = reach + Vector((amp * math.cos(phi), 0.0, amp * math.sin(phi)))
            fd, pn = tf, tp
        else:
            u = _smooth((f - 132) / 8.0)
            w = reach.lerp(w1, u)
            fd = tf.lerp(f1, u).normalized()
            pn = tp.lerp(p1, u).normalized()
        R.aim_arm(assets, "R", f, w, pole=Vector((0.75, -0.35, -0.55)), hand_f=fd, hand_p=pn)
        curl = _lerp(15.0, 26.0, _clamp((f - 60) / 12.0)) if f <= 132 else _lerp(26.0, 15.0, (f - 132) / 8.0)
        R.pose_robot(assets, f, {"Fingers_R": (curl, 0.0, 0.0), "FingerTip_R": (curl + 6.0, 0.0, 0.0),
                                 "Thumb_R": (14.0, 0.0, 0.0)})

    # ---- Act 3: 左手轻扳顶部门扣, 胸舱门绕底部水平铰链向下翻开 (f372..408, 炉门式) ----
    HINGE = Vector((0.0, 0.215, R.Z_CHEST - R.HATCH_R - 0.017))    # 底部水平铰链轴 (沿 X)
    S_CONTACT = 0.280                                               # 接触点沿门板自铰链向上的距离
    X_CONTACT = -0.095                                              # 接触点略偏左 (缩短肩腕距)
    TILT = _rad(20.0)                                               # 手指与门面的夹角 (避开腕球 / 袖口)
    TH_HOLD = math.radians(8.0)                                     # 手只护送门板到 8°, 之后松手
    for f in range(372, 409):
        vals = R._fcurve_values(assets["rig"], f)
        th = min(vals.get(('pose.bones["ChestHatch"].rotation_euler', 1), 0.0), TH_HOLD)
        rad = Vector((0.0, math.sin(th), math.cos(th)))             # 铰链 → 门扣方向 (门板径向)
        nrm = Vector((0.0, math.cos(th), -math.sin(th)))            # 门外表面法线
        contact = HINGE + Vector((X_CONTACT, 0.0, 0.0)) + rad * S_CONTACT + nrm * 0.020
        hand_dir = -(rad * math.cos(TILT) + nrm * math.sin(TILT))   # 腕 → 指尖 (朝下, 勾住门面)
        wrist_l = _l2w(assets, f, contact - hand_dir * 0.152)
        fd = _l2w_dir(assets, f, hand_dir)
        pn = _l2w_dir(assets, f, nrm * math.cos(TILT) - rad * math.sin(TILT))
        if f < 384:                                    # 从身侧抬到门扣前 (经左前方绕行, 不穿胸甲)
            u = _smooth((f - 372) / 12.0)
            w0, f0, p0 = _hand_frame(assets, 372, "L")
            via = _l2w(assets, f, (-0.42, 0.26, 0.70))
            wrist_l = w0.lerp(via, u).lerp(wrist_l, u * u)
            fd = f0.lerp(fd, u).normalized()
            pn = p0.lerp(pn, u).normalized()
        elif f > 388:                                 # 松手后撤回左前方, 门自行翻开到 135°
            u = _smooth((f - 388) / 20.0)
            w1, f1, p1 = _hand_frame(assets, 388, "L")
            wrist_l = w1.lerp(_l2w(assets, f, (-0.44, 0.34, 0.60)), u)
            fd = f1.lerp(_l2w_dir(assets, f, (0.10, 0.55, -0.80)), u).normalized()
            pn = p1.lerp(_l2w_dir(assets, f, (0.55, 0.75, 0.30)), u).normalized()
        R.aim_arm(assets, "L", f, wrist_l, pole=_l2w_dir(assets, f, (-0.95, 0.06, -0.30)),
                  hand_f=fd, hand_p=pn)
        R.pose_robot(assets, f, {"Fingers_L": (10.0, 0.0, 0.0), "FingerTip_L": (8.0, 0.0, 0.0),
                                 "Thumb_L": (10.0, 0.0, 0.0)})

    # ---- Act 3: 双手抓握 (f408..528) 全部在 _key_heart_gear 中以解析 IK 求解 (v5: 零悬空自飘) ----
    #      这里只补各身体关键帧的双肩 FK: 取心后 (f424..442) 双肩沉重垮塌 -12°..-16°,
    #      Act 4 推心时仍带 -10°..-12° 的吃力下垂 (手臂 IK 在 _key_heart_gear 中覆盖上臂/前臂/手)。
    for f, drop in ((410, 0.0), (418, 0.0), (424, -6.0), (430, -13.0), (442, -15.0), (470, -14.0),
                    (505, -13.0), (528, -13.0), (529, -11.0), (544, -10.0), (556, -12.0)):
        R.pose_robot(assets, f, {"Shoulder_L": (drop, 0.0, 0.0), "Shoulder_R": (drop, 0.0, 0.0)})
    return {"poles3": None}


# ===========================================================================
# 7. 心脏齿轮: 胸腔内自转 → 捧出 → 锁入轴心 (世界空间逐帧关键帧)
# ===========================================================================
def _heart_spin(f):
    """胸腔内自转角 (rad): 1.0 rad/s 匀速, f394..414 减速到 0 (双手 f418 抓握前完全停转)。"""
    v0 = 1.0
    if f <= 394:
        return v0 * (f - F0) / FPS
    if f >= 414:
        return v0 * (393 - F0) / FPS + v0 * 20.0 / FPS * 0.5
    u = (f - 394) / 20.0
    return v0 * (393 - F0) / FPS + v0 * 20.0 / FPS * (u - 0.5 * u * u)


def _act3_y_heart(f):
    """Act 3 心脏齿轮在躯干坐标系中的 y (f418..528)。

    v5: f418..420 纹丝不动留在胸腔内 (y=0.080) — 双手 f418..420 握紧后, f420 起才由双手带出。
    拉出曲线带「用力拔出的滞重感」: 前段慢 (手指贴正面, 手臂逐渐伸直), 后段顺势滑出胸腔口。
    """
    if f <= 420:
        return 0.080
    if f <= 425:                                   # 手指贴正面阶段: 双手把心脏带出 8.5 cm
        return _lerp(0.080, 0.165, _smooth((f - 420) / 5.0))
    if f <= 438:                                   # 手指贴齿顶圆外缘阶段: 引导心脏完全离开胸腔口
        return _lerp(0.165, 0.320, _smooth((f - 425) / 13.0))
    if f <= 450:
        return _lerp(0.320, 0.322, _smooth((f - 438) / 12.0))
    if f <= 470:
        return _lerp(0.322, 0.324, _smooth((f - 450) / 20.0))
    if f <= 505:
        return _lerp(0.324, 0.325, _smooth((f - 470) / 35.0))
    return 0.325


def _heart_act3_path(f):
    """Act 3 心脏齿轮在机器人静止坐标系中的位姿 (f418..528): 被双手带出胸腔 → 捧到胸前高举。"""
    y = _act3_y_heart(f)
    keys_z = [(418, 0.630, 0.0), (420, 0.630, 0.0), (430, 0.636, 0.0), (438, 0.658, 0.0),
              (450, 0.668, -3.0), (470, 0.678, -6.0), (505, 0.680, -8.0), (528, 0.680, -8.0)]
    z, rx = keys_z[-1][1], keys_z[-1][2]
    for (fa, za, ra), (fb, zb, rb) in zip(keys_z[:-1], keys_z[1:]):
        if fa <= f <= fb:
            u = _smooth((f - fa) / float(fb - fa))
            z, rx = _lerp(za, zb, u), _lerp(ra, rb, u)
            break
    if f < keys_z[0][0]:
        z, rx = keys_z[0][1], keys_z[0][2]
    return (0.0, y, z), (rx, 0.0, 0.0)


def _heart_act4_path(f):
    """Act 4 心脏齿轮世界位姿: 捧到轴心高度 → 双手持续托推 (f529..555) → f556 咬合咔哒精准到位。

    v5: 消灭「f545..556 心脏自己悬空磁吸飘进轴心」— 双手一直推到 f555 (Y>=1.265), f556 咬合瞬间才脱手。
    """
    keys = [(529, (0.0, 1.000, 0.780)),
            (536, (0.0, 1.070, 0.820)),
            (544, (0.0, 1.160, 0.855)),
            (550, (0.0, 1.225, 0.859)),
            (555, (0.0, 1.268, 0.860)),
            (556, SOCKET)]
    if f <= keys[0][0]:
        return keys[0][1]
    for (fa, la), (fb, lb) in zip(keys[:-1], keys[1:]):
        if fa <= f <= fb:
            u = (f - fa) / float(fb - fa)
            u = _smooth(u)
            return tuple(_lerp(la[i], lb[i], u) for i in range(3))
    return keys[-1][1]


def _act3_hand_spec(f):
    """Act 3 第 f 帧双手抓握参数 (左右对称)。

    返回 (theta_deg, r_c, y_c, phi, curl, thumb):
      theta_deg : 抓握角 (自正下方向外偏, 度)
      r_c       : 掌心径向位置 (齿轮局部 xz 平面内, 距齿轮轴)
      y_c       : 掌心在齿轮局部的 y (相对心脏中心)
      phi       : 手指方向角 (0 = 朝内 -Y, pi = 朝前 +Y)
      curl      : (Fingers, FingerTip) 弯曲角

    v5.1 (导演精修): 消灭「前臂戳向镜头」— 手腕绝不超前于心脏表面, 腕心 y 随心脏 y 平滑前移。
      f418..420  S1  手指朝内伸入胸腔口, 指尖贴心脏正面 (f418 姿态与 v5 完全一致, 保持不动)
      f420..432  A   指尖持续贴心脏正面, 掌心外移 + 手指逐步卷起 (轴向缩短 → 手腕 y_rel
                     由 +0.2015 单调降到 +0.1305, 前臂由「正对镜头」转为自然斜向内收)
      f432..436  B   绕掌心法线转腕 180° → v4 经典托举位 (手指朝前微卷托住, 腕在心脏后下方 2 cm)
      f436..528  T   与 v4 f0432 完全一致的干净美观左右下侧托捧 (θ=55°, r=0.1994, y_c=0.020)
    """
    if f <= 432:
        u = _smooth(_clamp((f - 420) / 12.0))
        curl = (_lerp(CURL_IN[0], CURL_OUT[0], u), _lerp(CURL_IN[1], CURL_OUT[1], u))
        y_tip = ACT3_TIP_AX + _lerp(ACT3_TIP_GAP_IN, ACT3_TIP_GAP_OUT, u)      # 指尖始终贴心脏正面
        y_c = y_tip + _act3_axial(curl) - PALM_CENTER_DIST
        return (_lerp(ACT3_TH_IN, ACT3_TH_A, u), _lerp(ACT3_R_IN, ACT3_R_A, u), y_c, 0.0, curl,
                _lerp(14.0, 28.0, u))
    if f <= 436:
        # 转腕放在心脏完全离开门框环之后 (f432 心脏后表面 y=0.2097 > 环外沿 0.206) →
        # 肘基点与整条前臂都在环外, 零穿模
        u = _smooth((f - 432) / 4.0)
        return (_lerp(ACT3_TH_A, ACT3_TH_OUT, u), _lerp(ACT3_R_A, ACT3_R_OUT, u),
                _lerp(ACT3_YC_A, ACT3_YC_OUT, u), math.pi * u, CURL_OUT, 28.0)
    return ACT3_TH_OUT, ACT3_R_OUT, ACT3_YC_OUT, math.pi, CURL_OUT, 28.0


def _act3_grip_targets(f, M):
    """Act 3 第 f 帧双手的世界坐标目标 {side: (wrist, hand_f, hand_p, curl, thumb)}。

    掌心 = M @ (r_hat * r_c + Y * y_c);  腕 = 掌心 - hand_f * PALM_CENTER_DIST
    hand_f = t_hat * sin(phi) - Y * cos(phi)   (phi=0 朝内 -Y, phi=pi 朝前 +Y)
    """
    th_deg, r_c, y_c, phi, curl, thumb = _act3_hand_spec(f)
    Rg = M.to_3x3()
    ex = (Rg @ Vector((1.0, 0.0, 0.0))).normalized()
    ez = (Rg @ Vector((0.0, 0.0, 1.0))).normalized()
    out = {}
    for side, sg in (("L", 1.0), ("R", -1.0)):
        th = _rad(th_deg)
        d = Vector((sg * math.sin(th), 0.0, -math.cos(th)))          # 世界抓握方向 (L 在 +x 侧)
        thl = math.atan2(d.dot(ex), -d.dot(ez))
        r_hat = Vector((math.sin(thl), 0.0, -math.cos(thl)))
        t_hat = Vector((math.cos(thl), 0.0, math.sin(thl)))
        hand_f = (t_hat * math.sin(phi) - Vector((0.0, 1.0, 0.0)) * math.cos(phi)).normalized()
        palm = M @ (r_hat * r_c + Vector((0.0, y_c, 0.0)))
        wrist = palm - (Rg @ hand_f) * PALM_CENTER_DIST
        hand_p = -(Rg @ r_hat).normalized()
        out[side] = (wrist, (Rg @ hand_f).normalized(), hand_p, curl, thumb)
    return out


def _solve_act3_poles(assets, frames, elbow_max=-0.105, prefer_down=0.06):
    """Act 3 双手极向量联合搜索 — 用精确 BVH overlap 校验上臂/肘/前臂/腕/掌/指不穿
    门 / 门框环 / 胸甲 / 头 / 铰链座; 零穿模候选中优先肘部低于肩 (elbow_z - shoulder_z 最小)。"""
    from mathutils.bvhtree import BVHTree
    rig = assets["rig"]
    scene = bpy.context.scene
    by = {ob.name: ob for ob in assets["meshes"]}
    OBST = ("ChestHatch_Door", "ChestHatch_Hardware", "Torso_Collar", "Torso_Shell", "Head_Shell",
            "Torso_HingeLugs")
    ARM = ("UpperArm", "Elbow_Ball", "Forearm", "Wrist_Ball", "Palm", "Fingers", "FingerTips", "Thumb")

    def _tree(ob, dg):
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        vs = [mw @ v.co for v in me.vertices]
        polys = [tuple(p.vertices) for p in me.polygons]
        ev.to_mesh_clear()
        return BVHTree.FromPolygons(vs, polys)

    obst, obst_names = {}, {}
    out = {}
    for side in ("L", "R"):
        sg = 1.0 if side == "R" else -1.0
        scene.frame_set(frames[0])
        bpy.context.view_layer.update()
        S_w = rig.matrix_world @ rig.pose.bones[f"UpperArm_{side}"].head
        sgn = 1.0 if S_w.x > 0.0 else -1.0            # 该肩在当前帧世界中的左右侧 (Act 3 机器人 yaw=180)
        sph = [Vector(c) for c in R._fib_sphere(200)]
        sph += [Vector((-c.x, c.y, c.z)) for c in sph]
        cands = [_l2w_dir(assets, frames[0], (sg * 0.75, -0.35, -0.55))] + sph
        def _eval(cands_local, frames_local):
            """评估候选极向量, 返回 (best, best_score, best_hits, best_dz, best_detail)。"""
            best_c, best_sc = Vector(cands_local[0]), -1e9
            b_hits, b_dz, b_det = 0, 0.0, []
            for c in cands_local:
                if sgn * c.x < 0.0 or c.z > 0.50:     # 肘必须在身体外侧; 肘低于肩 8 cm 由评分强制
                    continue
                hits, dz_max, detail = 0, -1e9, []
                for f in frames_local:
                    scene.frame_set(f)
                    M = _act3_Mf(assets, f)
                    wrist, hf, hp, curl, thumb = _act3_grip_targets(f, M)[side]
                    R.aim_arm(assets, side, f, wrist, pole=c, hand_f=hf, hand_p=hp, key=False)
                    R.pose_robot(assets, f, {f"Fingers_{side}": (curl[0], 0.0, 0.0),
                                             f"FingerTip_{side}": (curl[1], 0.0, 0.0),
                                             f"Thumb_{side}": (thumb, 0.0, 0.0)})
                    bpy.context.view_layer.update()
                    dg = bpy.context.evaluated_depsgraph_get()
                    if f not in obst:
                        obst_names[f] = [o for o in OBST if o in by]
                        obst[f] = [_tree(by[o], dg) for o in obst_names[f]]
                    for part in ARM:
                        nm = f"{part}_{side}"
                        if nm in by:
                            ta = _tree(by[nm], dg)
                            for tb, onm in zip(obst[f], obst_names[f]):
                                if ta.overlap(tb):
                                    hits += 1
                                    detail.append(f"f{f}:{nm}:{onm}")
                    sh = rig.matrix_world @ rig.pose.bones[f"UpperArm_{side}"].head
                    el = rig.matrix_world @ rig.pose.bones[f"Forearm_{side}"].head
                    dz_max = max(dz_max, el.z - sh.z)
                pen = 0.0 if dz_max <= elbow_max else 1000.0 * (dz_max - elbow_max)
                sc = -1000.0 * hits - pen - prefer_down * dz_max
                if sc > best_sc:
                    best_sc, best_c = sc, Vector(c)
                    b_hits, b_dz, b_det = hits, dz_max, detail
            return best_c, best_sc, b_hits, b_dz, b_det

        # 阶段 1: 粗搜索 (每 3 帧抽稀, 快速定位可行域)
        coarse = tuple(frames[::3]) or tuple(frames)
        best, best_score, best_hits, best_dz, best_detail = _eval(cands, coarse)
        # 阶段 2: 在粗解的切平面邻域 (±24°) 内做 15x15 网格细化, 全帧精确评估
        u0 = Vector((0.0, 0.0, 1.0))
        t1 = best.cross(u0)
        if t1.length < 1e-4:
            t1 = best.cross(Vector((1.0, 0.0, 0.0)))
        t1.normalize()
        t2 = best.cross(t1).normalized()
        fine = []
        for i in range(-9, 10):
            for j in range(-9, 10):
                a1, a2 = math.radians(34.0) * i / 9.0, math.radians(34.0) * j / 9.0
                v = (best + t1 * math.tan(a1) + t2 * math.tan(a2)).normalized()
                fine.append(v)
        b2, s2, h2, dz2, det2 = _eval(fine, tuple(frames))
        if s2 > best_score:
            best, best_score, best_hits, best_dz, best_detail = b2, s2, h2, dz2, det2
        out[side] = best
        print(f"[acting] act3_poles {side}: hits={best_hits} dz_max={best_dz:+.4f} "
              f"pole={tuple(round(v, 3) for v in best)} {best_detail[:6]}")
        continue
        for c in []:
            if sgn * c.x < 0.05 or c.z > 0.45:        # 肘必须在身体外侧; 肘低于肩 8 cm 由评分强制
                continue
            hits, dz_max, detail = 0, -1e9, []
            for f in frames:
                scene.frame_set(f)
                M = _act3_Mf(assets, f)
                wrist, hf, hp, curl, thumb = _act3_grip_targets(f, M)[side]
                R.aim_arm(assets, side, f, wrist, pole=c, hand_f=hf, hand_p=hp, key=False)
                R.pose_robot(assets, f, {f"Fingers_{side}": (curl[0], 0.0, 0.0),
                                         f"FingerTip_{side}": (curl[1], 0.0, 0.0),
                                         f"Thumb_{side}": (thumb, 0.0, 0.0)})
                bpy.context.view_layer.update()
                dg = bpy.context.evaluated_depsgraph_get()
                if f not in obst:
                    obst_names[f] = [o for o in OBST if o in by]
                    obst[f] = [_tree(by[o], dg) for o in obst_names[f]]
                for part in ARM:
                    nm = f"{part}_{side}"
                    if nm in by:
                        ta = _tree(by[nm], dg)
                        for tb, onm in zip(obst[f], obst_names[f]):
                            if ta.overlap(tb):
                                hits += 1
                                detail.append(f"f{f}:{nm}:{onm}")
                sh = rig.matrix_world @ rig.pose.bones[f"UpperArm_{side}"].head
                el = rig.matrix_world @ rig.pose.bones[f"Forearm_{side}"].head
                dz_max = max(dz_max, el.z - sh.z)
            pen = 0.0 if dz_max <= elbow_max else 1000.0 * (dz_max - elbow_max)
            score = -1000.0 * hits - pen - prefer_down * dz_max
            if score > best_score:
                best_score, best = score, Vector(c)
                best_hits, best_dz, best_detail = hits, dz_max, detail
        out[side] = best
        print(f"[acting] act3_poles {side}: hits={best_hits} dz_max={best_dz:+.4f} "
              f"pole={tuple(round(v, 3) for v in best)} {best_detail[:6]}")
    return out


def _key_heart_gear(assets, tower, th, gait=None):
    """心脏齿轮全部关键帧 + 双手捧心 IK (Act 3 捧出 / Act 4 推入 / f556 后随齿轮组旋转)。"""
    hg = assets["heart_gear"]
    phase = float(tower["gears"]["Gear_HeroPinion"]["phase_offset"])
    # ---- f1..417: 停在胸腔内并缓慢自转 (透过胸舱玻璃可见) ----
    for f in list(range(F0, 418, 4)) + [417]:
        R.set_heart_gear_local(assets, f, HEART_REST, (0.0, math.degrees(_heart_spin(f)), 0.0))
    # ---- f408..418: 双手从身侧探向胸腔口 (手指朝内伸入, f418 指尖贴上心脏正面, 零悬空) ----
    spin_hold = math.degrees(_heart_spin(430))
    grip_info = {}
    poles3 = _solve_act3_poles(assets, tuple(range(418, 456)) + (460, 470, 485, 505, 528))
    M418 = _act3_Mf(assets, 418)
    for side in ("L", "R"):
        sg = 1.0 if side == "R" else -1.0
        w0, f0, p0 = _hand_frame(assets, 408, side)
        wt, hf_t, hp_t, curl_t, th_t = _act3_grip_targets(418, M418)[side]
        via = _l2w(assets, 408, (sg * 0.30, 0.30, 0.56))      # 经胸腔口外侧绕行, 不穿胸甲
        for f in range(408, 419):
            u = _smooth((f - 408) / 10.0)
            wrist = w0.lerp(via, u).lerp(wt, u * u) if u < 1.0 else wt
            hf = f0.lerp(hf_t, u).normalized()
            hp = p0.lerp(hp_t, u).normalized()
            R.aim_arm(assets, side, f, wrist, pole=poles3[side], hand_f=hf, hand_p=hp)
            R.pose_robot(assets, f, {f"Fingers_{side}": (_lerp(14.0, curl_t[0], u), 0.0, 0.0),
                                     f"FingerTip_{side}": (_lerp(18.0, curl_t[1], u), 0.0, 0.0),
                                     f"Thumb_{side}": (_lerp(10.0, th_t, u), 0.0, 0.0)})
    # ---- f418..528: Act 3 双手带出心脏 (世界空间逐帧, 全程与心脏实体接触 — 零悬空自飘) ----
    for f in range(418, 529):
        loc, rot = _heart_act3_path(f)
        M = _torso_delta(assets, f) @ Matrix.Translation(Vector(loc)) @ \
            Euler((_rad(rot[0]), _rad(spin_hold + rot[1]), _rad(rot[2])), "XYZ").to_matrix().to_4x4()
        R.set_heart_gear_world(assets, f, M.translation,
                               tuple(math.degrees(a) for a in M.to_euler("XYZ")))
        tg = _act3_grip_targets(f, M)
        info = {}
        for side in ("L", "R"):
            wrist, hf, hp, curl, thumb = tg[side]
            inf = R.aim_arm(assets, side, f, wrist, pole=poles3[side], hand_f=hf, hand_p=hp)
            R.pose_robot(assets, f, {f"Fingers_{side}": (curl[0], 0.0, 0.0),
                                     f"FingerTip_{side}": (curl[1], 0.0, 0.0),
                                     f"Thumb_{side}": (thumb, 0.0, 0.0)})
            info[side] = {"wrist": tuple(round(c, 4) for c in wrist), "reach": round(float(inf["reach"]), 4)}
        grip_info[f] = info
    # ---- f529..556: Act 4 推入空心轴 (v5: 双手持续托推至 f555, f556 咬合咔哒瞬间才脱手) ----
    M555 = None
    for f in range(F_CUT4, F_SEAT + 1):
        loc = _heart_act4_path(f)
        ang = phase + th[min(f, F_SEAT - 1)]
        M = Matrix.Translation(Vector(loc)) @ Euler((0.0, ang, 0.0), "XYZ").to_matrix().to_4x4()
        R.set_heart_gear_world(assets, f, loc, (0.0, math.degrees(ang), 0.0))
        if f <= 555:
            grip_info[f] = _grip_world(assets, f, M, _grip_dirs_act4(), thumb=10.0, palm_y=0.012,
                                        poles=_poles_act4())
            M555 = M
    # ---- f557..720: 严格锁在轴心 (0, 1.28, 0.86) 并随齿轮组旋转 (逐帧世界关键帧) ----
    for f in range(F_SEAT + 1, F1 + 1):
        R.set_heart_gear_seated(assets, f, th[f])
    # ---- f556..562: 咬合瞬间脱手 (手指张开, 双手向外 / 向下 / 向后撤离) → f562 回到身体两侧 ----
    #      f558 起机器人向左让开, 手臂必须已随身体就位 (否则过渡弧线会扫过相邻青铜齿轮)
    Rg = M555.to_3x3()
    ex = (Rg @ Vector((1.0, 0.0, 0.0))).normalized()
    ez = (Rg @ Vector((0.0, 0.0, 1.0))).normalized()
    for f in range(556, 563):
        u = _smooth((f - 555) / 7.0)                  # 手指张开 + 双手撤离齿顶圆两侧
        c = _smooth((f - 557) / 5.0)
        kb = _smooth((f - 557) / 5.0)                 # 0 → 1 回到身体两侧
        for side, d in _grip_dirs_act4().items():
            sg = 1.0 if side == "R" else -1.0
            dd = Vector(d).normalized()
            thl = math.atan2(dd.dot(ex), -dd.dot(ez))
            r_hat = Vector((math.sin(thl), 0.0, -math.cos(thl)))
            wrist_g = M555 @ (r_hat * (GEAR_RA + 0.004 + PALM_HALF_THICK)
                              + Vector((0.0, 0.012 - PALM_CENTER_DIST - 0.050 * u, 0.0)))
            wrist_g = wrist_g + Vector((sg * 0.100 * u, 0.0, -0.050 * u))
            wrist_b = _l2w(assets, f, (sg * 0.290, 0.020, 0.350))
            wrist = wrist_g.lerp(wrist_b, kb)
            pole = _poles_act4()[side].lerp(_l2w_dir(assets, f, (sg * 0.75, -0.35, -0.55)), kb).normalized()
            hand_f = (Rg @ Vector((0.0, 1.0, 0.0))).normalized().lerp(
                _l2w_dir(assets, f, (0.0, 0.15, -0.99)), kb).normalized()
            hand_p = (-(Rg @ r_hat)).normalized().lerp(_l2w_dir(assets, f, (-sg, 0.0, 0.0)), kb).normalized()
            R.aim_arm(assets, side, f, wrist, pole=pole, hand_f=hand_f, hand_p=hand_p)
            R.pose_robot(assets, f, {f"Fingers_{side}": (_lerp(_lerp(62.0, 74.0, u), 14.0, c), 0.0, 0.0),
                                     f"FingerTip_{side}": (_lerp(_lerp(55.0, 62.0, u), 16.0, c), 0.0, 0.0),
                                     f"Thumb_{side}": (_lerp(28.0, 10.0, c), 0.0, 0.0)})
    # ---- f563..571: 机器人向左让开 → 手臂从撤离位平滑过渡到行走摆臂 FK 姿态 (绝不伸入相邻齿轮) ----
    gait = gait or {}
    arm_bones = ("Shoulder", "UpperArm", "Forearm", "Hand", "Fingers", "FingerTip", "Thumb")
    v562 = R._fcurve_values(assets["rig"], 562)
    for side in ("L", "R"):
        start = {b: Euler([v562.get((f'pose.bones["{b}_{side}"].rotation_euler', i), 0.0) for i in range(3)], "XYZ")
                 for b in arm_bones}
        for f in range(563, 572):
            k = _smooth((f - 562) / 9.0)
            s, amp = gait.get(f, (0.0, 0.0))
            kk = amp / 17.0
            tgt = dict(ARM_WALK)
            tgt["UpperArm_R"] = (6.0 - 9.0 * s * kk, 0.0, -4.0)
            tgt["UpperArm_L"] = (5.0 + 9.0 * s * kk, 0.0, 4.0)
            tgt["Forearm_R"] = (14.0 - 5.0 * s * kk, 0.0, 0.0)
            tgt["Forearm_L"] = (13.0 + 5.0 * s * kk, 0.0, 0.0)
            pose = {}
            for b in arm_bones:
                e0 = start[b]
                e1 = Euler([math.radians(a) for a in tgt[f"{b}_{side}"]], "XYZ")
                e1.make_compatible(e0)
                pose[f"{b}_{side}"] = tuple(math.degrees(_lerp(e0[i], e1[i], k)) for i in range(3))
            R.pose_robot(assets, f, pose)
    _set_interp(hg, "LINEAR")
    return grip_info


def _grip_dirs_act3():
    """Act 3 双手自左右下侧 (Z<0) 对称托捧金色心脏齿轮: 自正下方向外偏 55° (避开胸甲门框环, 肘自然下垂)。"""
    return {"L": Vector((0.819, 0.0, -0.574)), "R": Vector((-0.819, 0.0, -0.574))}


def _grip_dirs_act4():
    """Act 4 推入轴心: 双手托在齿顶圆两侧偏下 ±50°。

    v5: 双手要一直推到 f555 (Y>=1.265), 手会进入齿轮平面 (Y∈[1.23, 1.33]),
    故抓握角由 v4 的 ±62° 收到 ±50° — 腕到 Gear_Fine_A / Gear_Fine_B 中心距离
    由 0.431 增到 0.463 m (齿顶圆 0.4044 + 手掌半宽 0.037 = 0.4414), 零穿模。
    """
    return {"L": Vector((-0.669, 0.0, -0.743)), "R": Vector((0.669, 0.0, -0.743))}


def _poles_act4():
    """Act 4 推入轴心时的肘位 (机器人面向 +Y, 肘部向两侧外展并明显下沉)。

    v5: Gear_Fine_A / Gear_Fine_B 的齿顶圆 (r=0.4044) 在 Y∈[1.17, 1.92] 立体范围内,
    肘球若停在 z≈0.72 就会落进 Fine_B 的齿顶圆 (实测距其中心 0.394 < 0.4044);
    故把极向量压低 (z=-0.75) → 肘降到 z≈0.64 / y≈1.16, 完全在齿轮立体范围之外。
    """
    return {"L": Vector((-0.62, 0.23, -0.75)), "R": Vector((0.62, 0.23, -0.75))}


def _solve_poles(assets, frame, M, dirs):
    """胸舱门打开时搜索不与门 / 门框 / 胸甲 / 头相撞的肘位 (整段抓握复用同一组极向量, 避免肘部跳变)。"""
    Rg = M.to_3x3()
    ex = (Rg @ Vector((1.0, 0.0, 0.0))).normalized()
    ez = (Rg @ Vector((0.0, 0.0, 1.0))).normalized()
    wrists = {}
    for side in ("L", "R"):
        d = Vector(dirs[side]).normalized()
        th = math.atan2(d.dot(ex), -d.dot(ez))
        r_hat = Vector((math.sin(th), 0.0, -math.cos(th)))
        wrists[side] = M @ (r_hat * ACT3_GRIP_R
                            + Vector((0.0, 0.020 - PALM_CENTER_DIST, 0.0)))
    return _solve_poles_at(assets, frame, wrists)


def _solve_poles_at(assets, frame, wrists):
    rig = assets["rig"]
    vals = R._fcurve_values(rig, frame)
    cache = {}
    by = {ob.name: ob for ob in assets["meshes"]}
    trees = [R._world_bvh(assets, by[n], frame, vals, cache)
             for n in ("ChestHatch_Door", "ChestHatch_Hardware", "Torso_Collar", "Torso_Shell", "Head_Shell")
             if n in by]
    out = {}
    for side in ("L", "R"):
        sg = 1.0 if side == "R" else -1.0
        default = _l2w_dir(assets, frame, (sg * 0.75, -0.35, -0.55))
        pole, _info = R._best_pole(rig, side, wrists[side], trees, default, vals, cache, prefer_down=0.06)
        out[side] = pole
    return out


def _act3_Mf(assets, f):
    """Act 3 第 f 帧心脏齿轮的世界矩阵 (双手抓握位的参考)。"""
    spin_hold = math.degrees(_heart_spin(f))
    loc, rot = _heart_act3_path(f)
    return _torso_delta(assets, f) @ Matrix.Translation(Vector(loc)) @ \
        Euler((_rad(rot[0]), _rad(spin_hold + rot[1]), _rad(rot[2])), "XYZ").to_matrix().to_4x4()


def _act3_M430(assets):
    """Act 3 心脏齿轮滑出胸腔到位 (f430) 时的世界矩阵 (双手抓握位的参考)。"""
    return _act3_Mf(assets, 430)


def _solve_poles_exact(assets, frames, prefer_down=0.06):
    """Act 3 捧心: 在多帧上联合搜索双手极向量 — 用精确 BVH overlap 校验上臂/前臂/手/指不穿
    门 / 门框环 / 胸甲 / 头 / 铰链座 / 心脏; 零穿模候选中优先肘部自然下垂 (elbow_z - shoulder_z 最小)。"""
    from mathutils.bvhtree import BVHTree
    rig = assets["rig"]
    scene = bpy.context.scene
    by = {ob.name: ob for ob in assets["meshes"]}
    OBST = ("ChestHatch_Door", "ChestHatch_Hardware", "Torso_Collar", "Torso_Shell", "Head_Shell",
            "Torso_HingeLugs")
    ARM = ("UpperArm", "Forearm", "Hand", "Fingers", "FingerTip", "Thumb")
    HEART_HALF_T = 0.045

    def _heart_hit(ob, dg, M):
        """手臂部件是否有顶点落入心脏齿轮齿顶圆柱 (半径 GEAR_RA, 半厚 0.045) 内。"""
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        Mi = M.inverted()
        hit = False
        for v in me.vertices:
            L = Mi @ (mw @ v.co)
            if math.hypot(L.x, L.z) < GEAR_RA and abs(L.y) < HEART_HALF_T:
                hit = True
                break
        ev.to_mesh_clear()
        return hit

    def _tree(ob, dg):
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        vs = [mw @ v.co for v in me.vertices]
        polys = [tuple(p.vertices) for p in me.polygons]
        ev.to_mesh_clear()
        return BVHTree.FromPolygons(vs, polys)

    obst = {}
    out = {}
    for side in ("L", "R"):
        sg = 1.0 if side == "R" else -1.0
        scene.frame_set(frames[0])
        bpy.context.view_layer.update()
        S_w = rig.matrix_world @ rig.pose.bones[f"UpperArm_{side}"].head
        sgn = 1.0 if S_w.x > 0.0 else -1.0            # 该肩在当前帧世界中的左右侧 (Act 3 机器人 yaw=180)
        sph = [Vector(c) for c in R._fib_sphere(72)]
        # _fib_sphere 不是镜像对称的 → 补上 X 镜像, 保证左右手候选集完全对称
        sph += [Vector((-c.x, c.y, c.z)) for c in sph]
        cands = [_l2w_dir(assets, frames[0], (sg * 0.75, -0.35, -0.55))] + sph
        best, best_score = Vector(cands[0]), -1e9
        for c in cands:
            if sgn * c.x < 0.30 or c.z > 0.10:        # 肘必须在身体外侧且自然下垂 (不高于肩)
                continue
            hits, dz_max, detail = 0, -1e9, []
            for f in frames:
                scene.frame_set(f)
                M = _act3_Mf(assets, f)
                Rg = M.to_3x3()
                ex = (Rg @ Vector((1.0, 0.0, 0.0))).normalized()
                ez = (Rg @ Vector((0.0, 0.0, 1.0))).normalized()
                fdir_g = (Rg @ Vector((0.0, 1.0, 0.0))).normalized()
                d = Vector(_grip_dirs_act3()[side]).normalized()
                thl = math.atan2(d.dot(ex), -d.dot(ez))
                r_hat = Vector((math.sin(thl), 0.0, -math.cos(thl)))
                w_t = M @ (r_hat * ACT3_GRIP_R
                           + Vector((0.0, 0.020 - PALM_CENTER_DIST, 0.0)))
                R.aim_arm(assets, side, f, w_t, pole=c, hand_f=fdir_g,
                          hand_p=-(Rg @ r_hat).normalized(), key=False)
                bpy.context.view_layer.update()
                dg = bpy.context.evaluated_depsgraph_get()
                if f not in obst:
                    obst[f] = [_tree(by[o], dg) for o in OBST if o in by]
                for part in ARM:
                    nm = f"{part}_{side}"
                    if nm in by:
                        ta = _tree(by[nm], dg)
                        for tb in obst[f]:
                            if ta.overlap(tb):
                                hits += 1
                                detail.append(f"f{f}:{nm}:obst")
                        if part in ("UpperArm", "Forearm") and _heart_hit(by[nm], dg, M):
                            hits += 1
                            detail.append(f"f{f}:{nm}:heart")
                sh = rig.matrix_world @ rig.pose.bones[f"UpperArm_{side}"].head
                el = rig.matrix_world @ rig.pose.bones[f"Forearm_{side}"].head
                dz_max = max(dz_max, el.z - sh.z)
            score = -1000.0 * hits - prefer_down * dz_max
            if score > best_score:
                best_score, best, best_hits, best_dz, best_detail = score, Vector(c), hits, dz_max, detail
        out[side] = best
        print(f"[acting] poles_exact {side}: hits={best_hits} dz_max={best_dz:+.4f} pole={tuple(round(v, 3) for v in best)} {best_detail[:6]}")
    return out


def _key_eyes_and_glow(assets):
    """眼灯 (1.0 → 0.58 随心脏离体 → f650..692 温柔暗淡至 0.06) 与心脏暖光 (脉冲 → 捧出点亮 → 锁合过冲)。"""
    # v5: 取心瞬间 (f422..424 心脏脱离胸腔) 双眼像断电灯泡般虚弱闪烁并大幅变暗,
    #     彻底告别 v4「一直亮到 f650 的 0.58」健康感; f556 心脏入位放手瞬间再虚弱闪烁一次,
    #     踉跄走向栏杆途中持续渐暗, 靠坐闭眼时熄灭。
    for f, p in ((F0, 1.0), (420, 1.0), (425, 0.20), (428, 0.55), (431, 0.16), (436, 0.40), (446, 0.30),
                 (505, 0.25), (528, 0.24), (529, 0.24), (544, 0.22), (556, 0.20), (558, 0.09), (562, 0.20),
                 (574, 0.15), (600, 0.12), (630, 0.09), (F_PEACE0, 0.07), (668, 0.05), (684, 0.03),
                 (692, 0.03), (F1, 0.02)):
        R.set_robot_eye_power(assets, f, p)
    # 心脏暖光: f1..372 温柔心跳脉冲 → f396 点亮 → 锁合后金色过冲
    for f in range(F0, 373, 6):
        R.set_heart_glow(assets, f, 0.52 + 0.10 * math.sin(2.0 * math.pi * f / 26.0), sync_positions=False)
    for f, p in ((F_HATCH, 0.56), (F_REVEAL, 1.0), (440, 1.0), (F_SEAT - 1, 1.0)):
        R.set_heart_glow(assets, f, p, sync_positions=False)
    ng = assets["controls"]
    node = ng.nodes["heart_glow"]
    hl = assets["heart_light"]
    for f, v in ((F_SEAT, 1.0), (F_SEAT + 4, 2.2), (F_SEAT + 24, 1.75), (F_SEAT + 70, 1.6), (F1, 1.5)):
        node.outputs[0].default_value = v
        node.outputs[0].keyframe_insert("default_value", frame=f)
        hl.data.energy = R.HEART_LIGHT_W * v * 1.5
        hl.data.keyframe_insert("energy", frame=f)


def _sync_heart_nodes(assets):
    """逐帧同步 heart_pos / chest_pos (机身暖光 / 胸腔内衬 / 舷窗的气刷光跟随心脏与胸腔)。"""
    ng = assets["controls"]
    rig = assets["rig"]
    for f in range(F0, F1 + 1):
        vals = R._fcurve_values(rig, f)
        cache = {}
        hp = R._heart_world_at(assets, f, vals, cache).translation
        cp = R._object_world_at(assets, assets["_chest_anchor"], f, vals, cache).translation
        for nm, vec in (("heart_pos", hp), ("chest_pos", cp)):
            c = ng.nodes[nm]
            for i in range(3):
                c.inputs[i].default_value = vec[i]
                c.inputs[i].keyframe_insert("default_value", frame=f)


# ===========================================================================
# 8. 主入口
# ===========================================================================
def animate_clocktower_film(scene, robot, tower, city) -> dict:
    """给已构建的机器人 / 钟楼 / 城市打满 720 帧机械联动 + 演技 + FX 关键帧 (零 Driver / 零 FONT)。"""
    if bpy is None:
        raise RuntimeError("animate_clocktower_film() 必须在 Blender 内运行")
    t0 = time.time()
    th, w = _build_theta()
    fx = _fx_collection(scene)

    _key_gear_train(tower, th)
    _key_clock_hands(tower, th)
    brk = _key_pinion_break(tower, th, fx)
    power = _key_power(tower, city)
    rays = _build_golden_rays(fx)
    motes = _build_motes(fx)
    lock = _build_lock_flash(fx)
    n_pool = _inject_heart_pool(tower)

    body = _key_robot_body(robot)
    # 全片拍一 (24fps 丝滑模式): 清除任何残留 STEPPED 拍二修改器, 避免与 24fps 连续推镜产生奇偶顿挫
    for fc in NPR._iter_fcurves(robot["rig"]):
        for m in [m for m in fc.modifiers if m.type == "STEPPED"]:
            fc.modifiers.remove(m)
    twos = {"fcurves": 0, "step": 1, "disabled": True}
    _key_robot_arms(robot, tower, body.get("gait"))
    grip = _key_heart_gear(robot, tower, th, body.get("gait"))
    _key_eyes_and_glow(robot)
    _sync_heart_nodes(robot)

    info = {
        "fx_collection": fx,
        "fx": {"sparks": brk["sparks"], "impact_light": brk["impact_light"], "impact_star": brk["impact_star"],
               "golden_rays": rays, "heart_motes": motes, "lock_flash": lock},
        "shards": brk["shards"],
        "theta": th,
        "omega": w,
        "theta_jam": th[F_JAM],
        "phase_offset": float(tower["gears"]["Gear_HeroPinion"]["phase_offset"]),
        "hero_angle": {f: th[f] for f in (84, 198, 288, 432, 576, 684)},
        "power": power,
        "robot": body,
        "grip": grip,
        "heart_pool_materials": n_pool,
        "on_twos": twos,
        "frames": (F0, F1),
        "seconds": round(time.time() - t0, 2),
    }
    print(f"[acting] animate_clocktower_film: {len(brk['sparks'])} sparks, {len(brk['shards'])} shards, "
          f"{n_pool} heart-pool materials, sit_drop = {body['sit_drop']:.4f} m, "
          f"theta(f84) = {th[84]:.4f}, theta_jam = {th[F_JAM]:.4f} ({info['seconds']}s)")
    return info


# ===========================================================================
# 9. 自测 (纯 CPU)
# ===========================================================================
def _count_drivers():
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
            nt = getattr(idb, "node_tree", None)
            if nt is not None and getattr(nt, "animation_data", None):
                n += len(nt.animation_data.drivers)
    return n


def _count_fonts():
    return sum(1 for o in bpy.data.objects if o.type == "FONT") + \
        sum(1 for c in bpy.data.curves if isinstance(c, bpy.types.TextCurve))


def _finite_matrix(m):
    return all(math.isfinite(c) for row in m for c in row)


def _selftest():
    sys.dont_write_bytecode = True          # 绝不向 src/ 写入 __pycache__ (严格文件所有权边界)
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    import mod_clocktower_gears as G

    tower = G.build_clocktower_gears(scene)
    robot = R.build_clock_robot(scene)
    city = C.build_city_rain_sky(scene)
    info = animate_clocktower_film(scene, robot, tower, city)
    errors = []
    rig = robot["rig"]
    gears = tower["gears"]

    # ---- 1) 零 Driver / 零 FONT / 零 NaN ----
    nd = _count_drivers()
    if nd:
        errors.append(f"存在 {nd} 个 Driver")
    nf = _count_fonts()
    if nf:
        errors.append(f"存在 {nf} 个 FONT 物体")
    for f in (84, 198, 288, 432, 576, 684):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        for ob in bpy.data.objects:
            if not _finite_matrix(ob.matrix_world):
                errors.append(f"f{f} {ob.name} 矩阵含 NaN")
        for pb in rig.pose.bones:
            if not _finite_matrix(pb.matrix):
                errors.append(f"f{f} 骨骼 {pb.name} 矩阵含 NaN")

    # ---- 2) 齿轮转动 / 停转 / 重启 + 精确齿比 ----
    def rot_y(ob, f):
        scene.frame_set(f)
        return ob.rotation_euler.y

    hero = gears["Gear_HeroPinion"]
    if abs((rot_y(hero, 84) - rot_y(hero, 83)) - OMEGA0 / FPS) > 1e-4:
        errors.append("f84 小齿轮未按 0.45 rad/s 转动")
    for name, ob in gears.items():
        if name == "Gear_HeroPinion":
            continue
        d = (rot_y(ob, 84) - rot_y(ob, 83)) / (OMEGA0 / FPS)
        if abs(d - ob["dir"] * ob["ratio"]) > 1e-4:
            errors.append(f"{name} f84 齿比错误: {d:.5f} != {ob['dir'] * ob['ratio']:.5f}")
    for name, ob in gears.items():
        if name == "Gear_HeroPinion":
            continue
        if abs(rot_y(ob, 288) - rot_y(ob, 287)) > 1e-6 or abs(rot_y(ob, 288) - rot_y(ob, 204)) > 1e-6:
            errors.append(f"{name} f288 未停转")
    if abs(rot_y(hero, 288) - rot_y(hero, 204)) > 1e-6:
        errors.append("小齿轮 f288 旋转未冻结")
    if abs((rot_y(gears["Gear_Fine_A"], 576) - rot_y(gears["Gear_Fine_A"], 575))) < 1e-5:
        errors.append("f576 齿轮组未重启")
    hands = tower["clock_hands"]
    if abs(rot_y(hands["minute"], 288) - rot_y(hands["minute"], 204)) > 1e-6:
        errors.append("f288 分针未停")
    if abs(rot_y(hands["minute"], 576) - rot_y(hands["minute"], 555)) < 1e-6:
        errors.append("f576 分针未重启")

    # ---- 3) f288: 碎齿落地静止 / 小齿轮隐藏 ----
    scene.frame_set(288)
    bpy.context.view_layer.update()
    if not hero.hide_render:
        errors.append("f288 小齿轮未隐藏")
    for sh in tower["pinion_shards"]:
        if sh.hide_render:
            errors.append(f"{sh.name} f288 不可见")
        z = sh.matrix_world.translation.z
        if abs(z - SHARD_HALF_T) > 0.004:
            errors.append(f"{sh.name} f288 未落地: z = {z:.4f}")
    scene.frame_set(280)
    bpy.context.view_layer.update()
    p280 = {sh.name: sh.matrix_world.translation.copy() for sh in tower["pinion_shards"]}
    scene.frame_set(288)
    bpy.context.view_layer.update()
    for sh in tower["pinion_shards"]:
        if (sh.matrix_world.translation - p280[sh.name]).length > 1e-4:
            errors.append(f"{sh.name} f280..288 未静止")
    sparks = [o for o in bpy.data.objects if o.name.startswith("FX_Spark_")]
    if len(sparks) != 48:
        errors.append(f"火花数量 {len(sparks)} != 48")
    scene.frame_set(196)
    bpy.context.view_layer.update()
    if sum(1 for s in sparks if not s.hide_render) != 48:
        errors.append("f196 火花未全部激活")

    # ---- 4) f432 / f450: 胸舱门打开 + 心脏被双手带出胸腔并托举 ----
    hg = robot["heart_gear"]
    scene.frame_set(432)
    bpy.context.view_layer.update()
    hatch = rig.pose.bones["ChestHatch"].rotation_euler.y
    if not (math.radians(128.0) < hatch < math.radians(142.0)):
        errors.append(f"f432 胸舱门角度 {math.degrees(hatch):.1f}° 未打开 (应向下翻开 135°)")
    for f in (432, 450):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        hp = hg.matrix_world.translation
        chest = robot["_chest_anchor"].matrix_world.translation
        if f == 450 and (hp - chest).length < 0.20:
            errors.append(f"f450 心脏未离开胸腔: 距离 {((hp - chest).length):.3f} m")
        hits = R.check_clearance(robot, f, pairs=[("door", "heart"), ("door", "torso"), ("heart", "arm_L"),
                                                  ("heart", "arm_R"), ("arm_L", "torso"), ("arm_R", "torso")])
        if hits:
            errors.append(f"f{f} 穿模: {hits}")

    # ---- 5) f576: 金色心脏严格位于 (0, 1.28, 0.86) 且在旋转 ----
    scene.frame_set(576)
    bpy.context.view_layer.update()
    p576 = hg.matrix_world.translation.copy()
    if (p576 - Vector(SOCKET)).length > 1e-4:
        errors.append(f"f576 心脏位置 {tuple(round(c, 4) for c in p576)} != {SOCKET}")
    scene.frame_set(575)
    bpy.context.view_layer.update()
    r575 = hg.matrix_world.to_euler("XYZ").y
    scene.frame_set(576)
    bpy.context.view_layer.update()
    r576 = hg.matrix_world.to_euler("XYZ").y
    if abs(r576 - r575) < 1e-5:
        errors.append("f576 心脏未旋转")
    if abs(r576 - (info["phase_offset"] + info["theta"][576])) > 1e-4:
        errors.append("f576 心脏相位未对齐齿轮组")
    for f in (560, 600, 700):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        if (hg.matrix_world.translation - Vector(SOCKET)).length > 1e-4:
            errors.append(f"f{f} 心脏偏离轴心")

    # ---- 6) f684: 机器人坐稳于右侧 + 眼睑闭合 ----
    scene.frame_set(684)
    bpy.context.view_layer.update()
    root = rig.pose.bones["Root"].matrix.translation
    if abs(root.x - REST_POS[0]) > 0.02 or abs(root.y - REST_POS[1]) > 0.02:
        errors.append(f"f684 机器人未坐到右侧: root = {tuple(round(c, 3) for c in root)}")
    min_z = min(p.z for p in R._world_verts(robot, 684))
    if abs(min_z) > 0.006:
        errors.append(f"f684 坐姿最低点 z = {min_z:.5f}")
    lid = rig.pose.bones["Eyelid_L"].rotation_euler.y
    if lid < math.radians(95.0):
        errors.append(f"f684 眼睑未闭合: {math.degrees(lid):.1f}°")
    eye = robot["controls"].nodes["eye_power"].outputs[0].default_value
    if not (0.0 <= eye <= 0.12):
        errors.append(f"f684 eye_power = {eye:.3f} 未渐暗")

    # ---- 9) f576: 金色心脏 100% 无遮挡 (自 Act 4 宽景机位向心脏圆盘采样点投射线, 不得命中机器人) ----
    from mathutils.bvhtree import BVHTree

    def _bbox(ob):
        pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        return (min(p.x for p in pts), max(p.x for p in pts), min(p.y for p in pts),
                max(p.y for p in pts), min(p.z for p in pts), max(p.z for p in pts))

    def _tree(ob):
        M = ob.matrix_world
        return BVHTree.FromPolygons([M @ v.co for v in ob.data.vertices],
                                    [tuple(p.vertices) for p in ob.data.polygons], epsilon=0.0)

    def _min_z(ob):
        co = np.empty(len(ob.data.vertices) * 3, dtype=np.float32)
        ob.data.vertices.foreach_get("co", co)
        mw = np.array(ob.matrix_world, dtype=np.float64)
        co = co.reshape(-1, 3).astype(np.float64)
        z = co[:, 0] * mw[2, 0] + co[:, 1] * mw[2, 1] + co[:, 2] * mw[2, 2] + mw[2, 3]
        return float(z.min())

    scene.frame_set(576)
    bpy.context.view_layer.update()
    hp576 = hg.matrix_world.translation.copy()
    cam_p = Vector(ACT4_CAM_F576)
    body = [o for o in robot["meshes"]
            if not o.name.endswith("_Ink") and o.name != "Hero_HeartGear" and len(o.data.vertices)]
    trees = [(ob.name, _tree(ob)) for ob in body if not ob.hide_render]
    blocked = set()
    for k in range(24):
        a = 2.0 * math.pi * k / 24
        for rr in (0.0, 0.5, 0.99):
            tgt = hp576 + Vector((rr * GEAR_RA * math.cos(a), 0.0, rr * GEAR_RA * math.sin(a)))
            d = tgt - cam_p
            dist = d.length
            d.normalize()
            for name, t in trees:
                if t.ray_cast(cam_p, d, dist - 0.03)[0] is not None:
                    blocked.add(name)
    if blocked:
        errors.append(f"f576 金色心脏被机器人遮挡: {sorted(blocked)}")

    # ---- 10) f684: 机器人面向镜头 (-Y 略偏 -X, 1:1 复刻 concept 右下格) ----
    #      躯干后仰 22° 会使正脸方向上翘, 故只比较水平投影 (xz 归一化后的朝向)
    fwd = _l2w_dir(robot, 684, (0.0, 1.0, 0.0))
    fwd_h = Vector((fwd.x, fwd.y, 0.0)).normalized()
    if fwd_h.y > -0.80 or fwd_h.x > -0.10:
        errors.append(f"f684 未面向镜头 (-Y 略偏 -X): 正脸水平朝向 = ({fwd_h.x:+.3f}, {fwd_h.y:+.3f})")

    # ---- 11) Act 1 / Act 2: 3/4 侧脸可读性 (身体偏转角) ----
    for f, lo, hi in ((84, 28.0, 35.0), (120, 28.0, 35.0), (204, 35.0, 45.0), (210, 35.0, 45.0),
                      (220, 35.0, 45.0), (240, 35.0, 45.0)):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        yaw = math.degrees(rig.pose.bones["Root"].rotation_euler.y)
        if not (lo - 0.5 <= yaw <= hi + 0.5):
            errors.append(f"f{f} 身体偏转 {yaw:.1f}° 不在 [{lo}, {hi}]")

    # ---- 12) 机器人机身 vs 齿轮 / 碎齿 零穿模 + 全片贴地 (抽样) ----
    gear_like = [o for o in bpy.data.objects
                 if (o.name in gears or o.name.startswith("Pinion_Shard")) and o.type == "MESH"]
    hits, worst_z, worst_f = {}, 1e9, None
    sample = sorted(set(list(range(F0, F1 + 1, 6)) +
                        [84, 198, 204, 210, 240, 432, 550, 556, 560, 566, 576, 600, 612, 620, 630, 684, 720]))
    for f in sample:
        scene.frame_set(f)
        bpy.context.view_layer.update()
        gb = {g.name: _bbox(g) for g in gear_like if not g.hide_render}
        zf = 1e9
        for ob in body:
            if ob.hide_render:
                continue
            bb = _bbox(ob)
            zf = min(zf, _min_z(ob))
            for gname, gbb in gb.items():
                if bb[0] > gbb[1] or bb[1] < gbb[0] or bb[2] > gbb[3] or bb[3] < gbb[2] \
                        or bb[4] > gbb[5] or bb[5] < gbb[4]:
                    continue
                if _tree(ob).overlap(_tree(bpy.data.objects[gname])):
                    hits.setdefault((ob.name, gname), []).append(f)
        if zf < worst_z:
            worst_z, worst_f = zf, f
    for (a, b), fs in sorted(hits.items()):
        errors.append(f"穿模 {a} x {b}: f{fs[0]}..f{fs[-1]} ({len(fs)} 帧)")
    if worst_z < -0.006:
        errors.append(f"机器人穿地: min_z = {worst_z:+.5f} @ f{worst_f}")

    # ---- 7) 灯光联动 / FX ----
    scene.frame_set(84)
    bpy.context.view_layer.update()
    if abs(tower["lantern_light"].data.energy - 28.0) > 0.5:
        errors.append("f84 提灯未点亮")
    scene.frame_set(288)
    bpy.context.view_layer.update()
    if tower["lantern_light"].data.energy > 0.01:
        errors.append("f288 提灯未熄灭")
    if tower["nodes"]["tower_dim"].outputs[0].default_value > 0.5:
        errors.append("f288 全塔未压暗")
    scene.frame_set(684)
    bpy.context.view_layer.update()
    if tower["lantern_light"].data.energy < 20.0:
        errors.append("f684 提灯未复电")
    if not any(o.name == "FX_GoldenRays" for o in bpy.data.objects):
        errors.append("缺少 FX_GoldenRays")
    if not any(o.name == "FX_HeartMotes" for o in bpy.data.objects):
        errors.append("缺少 FX_HeartMotes")
    scene.frame_set(300)
    bpy.context.view_layer.update()
    if not bpy.data.objects["FX_GoldenRays"].hide_render:
        errors.append("f300 金色光束不应可见")

    # ---- 8) 描边物体 shadow 可见性未被重新开启 ----
    for ob in bpy.data.objects:
        if ob.name.endswith("_Ink") or ob.name.startswith("Pinion_Shard") or ob.name in gears:
            if ob.visible_shadow and ob.name not in ("Hero_Pinion_Shaft",):
                if ob.name.endswith("_Ink"):
                    errors.append(f"{ob.name} visible_shadow 被重新开启")

    # =======================================================================
    # v5 导演级精修专项验收
    # =======================================================================
    # ---- 13) 前 336 帧骨骼关键帧哈希 (与 v4 基线逐字节一致 → RTX 5070 Ti 只需重渲 f337..720) ----
    def _rig_hash(fmax):
        buf = []
        for fc in sorted(NPR._iter_fcurves(rig), key=lambda c: (c.data_path, c.array_index)):
            for kp in fc.keyframe_points:
                if kp.co[0] <= fmax:
                    buf.append(f"{fc.data_path}|{fc.array_index}|{kp.co[0]:.4f}|{kp.co[1]:.6f}")
        return hashlib.md5("\n".join(buf).encode("utf-8")).hexdigest()[:16]

    h336 = _rig_hash(336)
    print(f"[acting][v5] 前 336 帧骨骼关键帧哈希 = {h336} "
          f"(v4 基线 = 61af634a02bb5a45, 两者逐字节一致 → 前 336 帧 100% 未变动)")
    if h336 != "61af634a02bb5a45":
        errors.append(f"前 336 帧骨骼哈希 {h336} != v4 基线 61af634a02bb5a45")

    # ---- 14) Act 3 (f418..438) / Act 4 (f529..555) 双手与心脏齿轮的实体接触距离 (零悬空自飘) ----
    ARM_PARTS = ("UpperArm", "Forearm", "Palm", "Fingers", "FingerTips", "Thumb")

    def _hand_gap(f):
        """左右手各部件网格顶点到心脏齿顶圆柱 (半径 GEAR_RA, 半厚 0.045) 的最小距离 (m)。"""
        scene.frame_set(f)
        bpy.context.view_layer.update()
        Mi = hg.matrix_world.inverted()
        out = {}
        for side in ("L", "R"):
            d = 1e9
            for part in ARM_PARTS:
                ob = bpy.data.objects.get(f"{part}_{side}")
                if ob is None:
                    continue
                mw = ob.matrix_world
                for v in ob.data.vertices:
                    L = Mi @ (mw @ v.co)
                    dr = math.hypot(L.x, L.z) - GEAR_RA
                    dy = abs(L.y) - 0.045
                    gap = math.hypot(dr, dy) if (dr > 0 and dy > 0) else max(dr, dy)
                    d = min(d, gap)
            out[side] = d
        return out

    print("[acting][v5] 手 → 心脏齿顶圆外缘 最小距离 (m)  [0 = 贴合, 负 = 嵌入齿槽]:")
    worst_gap, worst_gap_f = -1e9, None
    for f in list(range(418, 439)) + list(range(529, 556)):
        g = _hand_gap(f)
        m = max(g["L"], g["R"])
        if f in (418, 420, 424, 430, 438, 529, 544, 550, 554, 555):
            print(f"           f{f}: L = {g['L']:+.4f}  R = {g['R']:+.4f}")
        if m > worst_gap:
            worst_gap, worst_gap_f = m, f
    print(f"[acting][v5] f418..438 / f529..555 全程最大手-心间隙 = {worst_gap:+.4f} m @ f{worst_gap_f} "
          f"(阈值 0.020 m → 全程实体接触, 零悬空自飘)")
    if worst_gap > 0.020:
        errors.append(f"手与心脏存在悬空: 最大间隙 {worst_gap:+.4f} m @ f{worst_gap_f}")

    # ---- 15) Act 3 (f420..528) 双肘严格低于双肩 ----
    worst_elbow, worst_elbow_f = -1e9, None
    for f in range(420, 529):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        for side in ("L", "R"):
            sh = rig.matrix_world @ rig.pose.bones[f"UpperArm_{side}"].head
            el = rig.matrix_world @ rig.pose.bones[f"Forearm_{side}"].head
            dz = el.z - sh.z
            if dz > worst_elbow:
                worst_elbow, worst_elbow_f = dz, f
    print(f"[acting][v5] f420..528 双肘 elbow_z - shoulder_z 最大值 = {worst_elbow:+.4f} m @ f{worst_elbow_f} "
          f"(硬约束 < -0.080 m)")
    if worst_elbow >= -0.08:
        errors.append(f"Act 3 肘未低于肩 8 cm: {worst_elbow:+.4f} @ f{worst_elbow_f}")

    # ---- 16) f420..684 眼灯亮度序列 / 眼睑闭合序列 (取心后断电闪烁变暗 + 沉重半垂) ----
    print("[acting][v5] 眼灯亮度 / 眼睑闭合序列:")
    eye_seq, lid_seq = {}, {}
    for f in (418, 420, 425, 428, 431, 436, 446, 470, 505, 528, 544, 556, 558, 562, 574, 600, 630, 668, 684, 720):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        eye = float(robot["controls"].nodes["eye_power"].outputs[0].default_value)
        lid = math.degrees(rig.pose.bones["Eyelid_L"].rotation_euler.y) / 102.0
        eye_seq[f], lid_seq[f] = eye, lid
        print(f"           f{f}: eye_power = {eye:.3f}   lid = {lid:.3f}")
    for f, lo, hi in ((425, 0.15, 0.26), (431, 0.12, 0.22), (528, 0.20, 0.30), (558, 0.06, 0.14),
                      (600, 0.09, 0.16), (684, 0.0, 0.06)):
        if not (lo - 1e-6 <= eye_seq[f] <= hi + 1e-6):
            errors.append(f"f{f} 眼灯亮度 {eye_seq[f]:.3f} 不在 [{lo}, {hi}] (取心后虚弱变暗)")
    for f, lo, hi in ((446, 0.40, 0.56), (505, 0.44, 0.60), (600, 0.56, 0.80), (684, 0.95, 1.01)):
        if not (lo - 1e-6 <= lid_seq[f] <= hi + 1e-6):
            errors.append(f"f{f} 眼睑闭合 {lid_seq[f]:.3f} 不在 [{lo}, {hi}] (疲惫半垂 / 合拢)")

    # ---- 17) Act 3 取心前后骨盆重心高度差 (双膝一软, 重心下沉) ----
    def _pelvis_z(f):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        return float((rig.matrix_world @ rig.pose.bones["Pelvis"].head).z)

    z420, z442 = _pelvis_z(420), _pelvis_z(442)
    print(f"[acting][v5] Act 3 取心前后骨盆重心高度: f420 = {z420:.4f} m → f442 = {z442:.4f} m "
          f"(下沉 {z420 - z442:+.4f} m, 双膝发软垮塌)")
    if z420 - z442 < 0.004:
        errors.append(f"Act 3 取心后重心未下沉: {z420 - z442:+.4f} m")

    # ---- 18) 全 720 帧零 STEPPED 修改器 (拍一 24fps 丝滑模式) ----
    n_step = 0
    for ob in list(bpy.data.objects) + [rig, hg]:
        for fc in NPR._iter_fcurves(ob):
            n_step += sum(1 for m in fc.modifiers if m.type == "STEPPED")
    print(f"[acting][v5] STEPPED 修改器 = {n_step} (全 720 帧拍一, 零 STEPPED)")
    if n_step:
        errors.append(f"存在 {n_step} 个 STEPPED 修改器")

    nd2 = _count_drivers()
    if nd2:
        errors.append(f"打关键帧后出现 {nd2} 个 Driver")
    nf2 = _count_fonts()
    if nf2:
        errors.append(f"打关键帧后出现 {nf2} 个 FONT 物体")

    print(f"[acting] drivers = {nd2}, FONT = {nf2}, sparks = {len(sparks)}, "
          f"shards = {len(tower['pinion_shards'])}, f684 min_z = {min_z:.5f}")
    if errors:
        for e in errors:
            print("[acting][FAIL]", e)
        raise AssertionError("CLOCK-ACTING-FX-05 自测未通过: " + "; ".join(errors))
    print(f"[acting] SELFTEST PASS ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    if bpy is None:
        print("acting_and_fx: 纯 Python 导入 OK (在 Blender 内运行以执行完整自测)")
    else:
        _selftest()
