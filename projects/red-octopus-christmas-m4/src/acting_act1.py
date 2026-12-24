# -*- coding: utf-8 -*-
"""
acting_act1.py — 《麦芽糖的圣诞礼物工坊》Act 1 表演动画 (Shot 1-3, f1..f355)
=============================================================================
纯关键帧表演: 麦芽糖打招呼 -> 疯狂塞礼 -> 坐盒盖被"啵"弹飞 -> 屁股墩 + 圣诞帽盖眼。

世界坐标契约 (film_spec.py):
  * 角色世界位移/朝向 -> rig.location / rig.rotation_euler.z (XYZ, rot.z=0 面向 -Y 镜头)
  * 表演 -> 19 根 pose bones (全部 XYZ 欧拉角)
  * 表情 -> mod_maiyatang.set_maiyatang_expression
  * 道具 -> mod_gifts_and_stage 返回的 assets 里的物体

硬约束:
  * 本文件写入的所有关键帧严格落在 1 <= frame <= 355
  * 全程麦芽糖世界网格 min_z >= 0.815 (零穿桌)
  * f355 交接契约 (见 _handoff() 返回值 / _self_test 逐项校验)

实现要点:
  * 姿势求解阶段 (无动画数据) 用数值 IK 把指尖对到世界目标, 写键阶段一次性落盘
  * 道具 (三件宝物 / 盒盖) 根据求值后的双手中点跟随, 保证零穿模
  * 发辫 / 圣诞帽 用二阶弹簧模拟做弹性跟随, 再过一道防穿模守卫

自测 (纯 CPU, 严禁 GPU):
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P src/acting_act1.py
"""
import math
import os
import sys

import bpy
from mathutils import Vector

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import film_spec as FS            # noqa: E402
import mod_maiyatang as MM        # noqa: E402
import mod_gifts_and_stage as GS  # noqa: E402

F0, F1 = 1, 355
BZ = FS.BENCH_Z
LEG_LEN = MM.HIP_Z - MM.ANKLE_Z          # 0.068

BODY_BONES = [b for b in FS.MAIYATANG_BONES
              if not b.startswith("Hair") and b != "SantaHat"]
HAIR_BONES = ["HairCurl_L", "HairCurl_R", "HairBack_L", "HairBack_R"]
_ARM_ERR = []          # (frame, side, 指尖目标误差 m) 调试用

# ---------------------------------------------------------------------------
#  舞台走位 (世界 XY) 与朝向 (rig.rotation_euler.z)
# ---------------------------------------------------------------------------
P_START = (-0.24, 0.44)      # 开场站在 Gift #1 左侧
S_CARD = (-0.28, 0.31)       # 站在 RESET CARD 正后方
S_BOX = (-0.185, 0.43)       # 站在 Gift #1 左侧 (踮脚塞礼位)
S_M4 = (-0.200, 0.270)       # 站在 M4 水晶核左后侧
S_GLOBE = (0.00, 0.19)       # 站在小雪球左侧
P_LIDBACK = (0.22, 0.755)    # 站在盒盖后方 (面向镜头)
P_LIDPUT = (0.05, 0.63)      # 盒盖后方放盖位
P_CROUCH = (0.08, 0.68)      # 礼盒后方蓄力位
P_LIDTOP = (0.00, 0.44)      # 坐在盒盖顶
P_APEX = (-0.18, 0.44)       # 弹飞最高点
P_LAND = (-0.34, 0.44)       # 屁股墩落点

H_START, H_CARD, H_BOX, H_M4 = 0.15, 0.00, 1.60, 0.75
H_GLOBE, H_LIDBACK, H_LIDPUT = 1.57, 0.00, -0.40
H_CROUCH, H_LIDTOP, H_LAND = 0.00, 0.12, 0.28

LID_OPEN_POS = (0.22, 0.56, BZ)          # f1 盒盖打开斜放位
LID_BULGE_Z = 0.972                      # 塞爆后盖不严的盒盖高度
LID_PRESS_Z = 0.952                      # 被麦芽糖压到最低
LID_TOP_LOCAL = 0.0245                   # 盒盖原点 -> 盒盖顶面
BOW_SQUASH = 0.10

CARD_FINAL = ((0.00, 0.41, 0.915), (0.45, 0.0, 0.10))
M4_FINAL = ((-0.048, 0.468, 0.905), (0.0, 0.0, 0.0))
GLOBE_FINAL = ((0.052, 0.468, 0.898), (0.0, 0.0, 0.0))
LID_FINAL = ((0.02, 0.44, 0.968), (0.18, -0.24, 0.12))

# ---------------------------------------------------------------------------
#  小工具
# ---------------------------------------------------------------------------
def _clamp01(t):
    return 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)


def _smooth(t):
    t = _clamp01(t)
    return t * t * (3.0 - 2.0 * t)


def _lerp(a, b, t):
    return a + (b - a) * t


def _vlerp(a, b, t):
    return tuple(_lerp(x, y, t) for x, y in zip(a, b))


def _fade(f, f0, f1):
    """f0 -> f1 之间 0->1 的平滑权重."""
    if f <= f0:
        return 0.0
    if f >= f1:
        return 1.0
    return _smooth((f - f0) / float(f1 - f0))


def _iter_fcurves(id_data):
    ad = getattr(id_data, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    out = []
    try:
        out.extend(list(act.fcurves))
    except Exception:
        pass
    if not out:
        for layer in getattr(act, "layers", []):
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", []):
                    out.extend(list(bag.fcurves))
    return out


# ---------------------------------------------------------------------------
#  姿态构造块 (返回 {bone: {"loc"/"rot"/"scale"}} 增量字典)
# ---------------------------------------------------------------------------
def lean(pelvis_pitch, torso_pitch, sl=0.0, sr=0.0):
    """前倾: Pelvis/Torso 前倾, 双腿反向补偿保持竖直, 脚掌保持水平."""
    return {
        "Pelvis": {"rot": (pelvis_pitch, 0.0, 0.0)},
        "Torso": {"rot": (torso_pitch, 0.0, 0.0)},
        "Leg_L": {"rot": (pelvis_pitch + sl, 0.0, 0.0)},
        "Leg_R": {"rot": (pelvis_pitch + sr, 0.0, 0.0)},
        "Foot_L": {"rot": (-sl, 0.0, 0.0)},
        "Foot_R": {"rot": (-sr, 0.0, 0.0)},
    }


def crouch(d):
    """下蹲: Pelvis 下沉 d 米, 双腿等比缩短保证脚底不离地."""
    s = max(0.25, (LEG_LEN - d) / LEG_LEN)
    return {
        "Pelvis": {"loc": (0.0, -d, 0.0)},
        "Leg_L": {"scale": (1.0, s, 1.0)},
        "Leg_R": {"scale": (1.0, s, 1.0)},
    }


def sit_pose(pelvis_drop=0.055, pelvis_pitch=-0.28, legx=1.30, legz=0.22,
             torso=(0.05, 0.0, 0.0), head=(0.10, 0.0, 0.0)):
    """软萌坐姿 (f355 交接姿态的基底)."""
    return {
        "Pelvis": {"loc": (0.0, -pelvis_drop, 0.0), "rot": (pelvis_pitch, 0.0, 0.0),
                   "scale": (1.0, 1.0, 1.0)},
        "Torso": {"rot": torso},
        "Head": {"rot": head},
        "Leg_L": {"rot": (legx, 0.0, -legz)},
        "Leg_R": {"rot": (legx, 0.0, legz)},
        "Foot_L": {"rot": (0.0, 0.0, 0.0)},
        "Foot_R": {"rot": (0.0, 0.0, 0.0)},
    }


def lid_top_z(x, y, lid_loc, lid_rot):
    """盒盖顶面 (局部 z=0.0245 平面) 在世界 (x, y) 处的高度."""
    from mathutils import Euler, Matrix
    M = Matrix.Translation(lid_loc) @ Euler(lid_rot, "XYZ").to_matrix().to_4x4()
    n = (M.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    p0 = M @ Vector((0.0, 0.0, LID_TOP_LOCAL))
    return p0.z - (n.x * (x - p0.x) + n.y * (y - p0.y)) / n.z


def tiptoe(angle):
    """踮脚: 脚尖下压 angle 弧度, 骨盆同步抬升保证脚尖不离地."""
    lift = 0.037 * math.sin(angle) - 0.020 * (1.0 - math.cos(angle))
    return {
        "Pelvis": {"loc": (0.0, lift, 0.0)},
        "Foot_L": {"rot": (-angle, 0.0, 0.0)},
        "Foot_R": {"rot": (-angle, 0.0, 0.0)},
    }


def _merge(*dicts):
    out = {}
    for d in dicts:
        for k, v in d.items():
            if k not in out:
                out[k] = dict(v)
            else:
                out[k].update(v)
    return out


# ---------------------------------------------------------------------------
#  手臂两段式数值 IK (只做几何求解, 不写任何关键帧)
# ---------------------------------------------------------------------------
def _solve_arm(rig, side, target, seed=None, w_elbow=0.55, w_head=1.1, w_reg=1e-4):
    """数值求解 Arm_*_Upper / Arm_*_Lower 的 XYZ 欧拉角, 让 Hand 骨尾端 -> target (世界坐标).

    代价 = 指尖距离 + 肘部越位惩罚 + 大头避让惩罚 + 极小正则.
    """
    pb = rig.pose.bones
    up = pb["Arm_%s_Upper" % side]
    lo = pb["Arm_%s_Lower" % side]
    hand = pb["Hand_%s" % side]
    mw = rig.matrix_world
    head_c = mw @ (pb["Head"].matrix @ Vector((0.0, 0.059, 0.0)))
    rot3 = mw.to_3x3()
    fwd = (rot3 @ Vector((0.0, -1.0, 0.0))).normalized()
    target = Vector(target)

    def cost(p):
        up.rotation_euler = p[0:3]
        lo.rotation_euler = p[3:6]
        bpy.context.view_layer.update()
        tip = mw @ hand.tail
        elbow = mw @ lo.head
        c = (tip - target).length
        c += w_elbow * max(0.0, (elbow - (mw @ up.head)).dot(fwd) - 0.010)
        c += w_head * max(0.0, 0.082 - (elbow - head_c).length) * 0.5
        c += w_head * max(0.0, 0.074 - (tip - head_c).length)
        c += w_reg * sum(v * v for v in p)
        return c

    sx = 1.0 if side == "L" else -1.0
    seeds = []
    if seed is not None:
        seeds.append(list(seed))
    seeds += [
        [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        [0.9, 0.0, 0.0, 0.7, 0.0, 0.0],
        [1.3, 0.0, sx * 0.5, 0.9, 0.0, 0.0],
        [0.4, 0.0, sx * 1.3, 0.4, 0.0, 0.0],
        [1.0, 0.0, -sx * 0.7, 0.5, 0.0, 0.0],
        [1.6, 0.0, sx * 0.9, 1.2, 0.0, 0.0],
    ]
    best_p, best_c = None, 1e9
    for s in seeds:
        p = list(s)
        c = cost(p)
        step = 0.40
        while step > 0.004:
            improved = False
            for i in range(6):
                for sgn in (1.0, -1.0):
                    q = list(p)
                    q[i] += sgn * step
                    cq = cost(q)
                    if cq < c - 1e-7:
                        p, c, improved = q, cq, True
            if not improved:
                step *= 0.5
        if c < best_c:
            best_c, best_p = c, p
        if best_c < 0.0015:
            break
    up.rotation_euler = best_p[0:3]
    lo.rotation_euler = best_p[3:6]
    bpy.context.view_layer.update()
    return tuple(best_p[0:3]), tuple(best_p[3:6]), best_c


# ---------------------------------------------------------------------------
#  表演计划 (solve pass: 只在内存里摆姿势求数值, 绝不写关键帧)
# ---------------------------------------------------------------------------
class _Plan(object):
    def __init__(self, rig, meshes=None):
        self.rig = rig
        self.meshes = meshes or {}
        self.items = []                     # [(frame, loc, rot, bones_dict)]
        self.arm_seed = {"L": None, "R": None}
        self.arm_err = []

    # -- 摆一个全身姿态并记录 -------------------------------------------------
    def pose(self, frame, xy, heading, bones=None, arms=None, z=None,
             arm_frame="rig", hand_rot=None, arm_explicit=None, ground=False):
        rig = self.rig
        pb = rig.pose.bones
        zz = BZ if z is None else z
        rig.location = (xy[0], xy[1], zz)
        rig.rotation_euler = (0.0, 0.0, heading)
        bones = dict(bones or {})
        for name in BODY_BONES:
            spec = bones.get(name, {})
            b = pb[name]
            b.location = spec.get("loc", (0.0, 0.0, 0.0))
            b.rotation_euler = spec.get("rot", (0.0, 0.0, 0.0))
            b.scale = spec.get("scale", (1.0, 1.0, 1.0))
        for name in HAIR_BONES + ["SantaHat"]:
            b = pb[name]
            b.location = (0.0, 0.0, 0.0)
            b.rotation_euler = (0.0, 0.0, 0.0)
            b.scale = (1.0, 1.0, 1.0)
        bpy.context.view_layer.update()

        if ground and self.meshes:
            # 自动贴地: 平移 Pelvis 让脚底最低点严格落在 rig 原点高度
            for _ in range(3):
                zmin, _who = _char_min_z(self.meshes, only=("MYT_Foot_L", "MYT_Foot_R"))
                dz = zmin - zz
                if abs(dz) < 1e-5:
                    break
                loc = list(pb["Pelvis"].location)
                loc[1] -= dz
                pb["Pelvis"].location = tuple(loc)
                bpy.context.view_layer.update()

        rec = {}
        for name in BODY_BONES:
            b = pb[name]
            rec[name] = {"loc": tuple(b.location), "rot": tuple(b.rotation_euler),
                         "scale": tuple(b.scale)}

        if arm_explicit:
            for side, (urot, lrot, hrot) in arm_explicit.items():
                pb["Arm_%s_Upper" % side].rotation_euler = urot
                pb["Arm_%s_Lower" % side].rotation_euler = lrot
                pb["Hand_%s" % side].rotation_euler = hrot
                bpy.context.view_layer.update()
                for part, val in (("Upper", urot), ("Lower", lrot)):
                    nm = "Arm_%s_%s" % (side, part)
                    rec[nm]["rot"] = tuple(val)
                rec["Hand_%s" % side]["rot"] = tuple(hrot)
        elif arms:
            if arm_frame == "pelvis":
                base = rig.matrix_world @ pb["Pelvis"].matrix
            else:
                base = rig.matrix_world.copy()
            for side in ("L", "R"):
                if side not in arms:
                    continue
                tgt = base @ Vector(arms[side])
                urot, lrot, err = _solve_arm(rig, side, tgt, seed=self.arm_seed[side])
                self.arm_seed[side] = list(urot) + list(lrot)
                self.arm_err.append((frame, side, err))
                _ARM_ERR.append((frame, side, round(err, 4)))
                for part, val in (("Upper", urot), ("Lower", lrot)):
                    nm = "Arm_%s_%s" % (side, part)
                    rec[nm]["rot"] = tuple(val)
                rec["Hand_%s" % side]["rot"] = tuple((hand_rot or {}).get(side, (0.0, 0.0, 0.0)))
                pb["Hand_%s" % side].rotation_euler = rec["Hand_%s" % side]["rot"]
                bpy.context.view_layer.update()

        self.items.append((frame, (xy[0], xy[1], zz), (0.0, 0.0, heading), rec))
        return rec

    # -- 把计划写成关键帧 ----------------------------------------------------
    def write(self):
        rig = self.rig
        for frame, loc, rot, rec in sorted(self.items, key=lambda it: it[0]):
            rig.location = loc
            rig.rotation_euler = rot
            rig.keyframe_insert("location", frame=frame)
            rig.keyframe_insert("rotation_euler", frame=frame)
            for name, spec in rec.items():
                b = rig.pose.bones[name]
                b.location = spec["loc"]
                b.rotation_euler = spec["rot"]
                b.scale = spec["scale"]
                b.keyframe_insert("location", frame=frame)
                b.keyframe_insert("rotation_euler", frame=frame)
                b.keyframe_insert("scale", frame=frame)


def _char_min_z(meshes, only=None):
    dg = bpy.context.evaluated_depsgraph_get()
    lo, who = 1e9, None
    for name, ob in meshes.items():
        if only is not None and name not in only:
            continue
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        z = min((mw @ v.co).z for v in me.vertices)
        ev.to_mesh_clear()
        if z < lo:
            lo, who = z, name
    return lo, who


def _char_max_z(meshes):
    dg = bpy.context.evaluated_depsgraph_get()
    hi = -1e9
    for ob in meshes.values():
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        hi = max(hi, max((mw @ v.co).z for v in me.vertices))
        ev.to_mesh_clear()
    return hi


# ---------------------------------------------------------------------------
#  走路小碎步 (生成逐 2 帧的跳跃式走位关键)
# ---------------------------------------------------------------------------
def _walk(plan, f_a, f_b, pts, step_len=0.075, hop=0.007, arm_sw=0.30,
          arms=None, swing=0.014):
    """pts: [(t, x, y, heading)], t in [0,1] 沿路径的参数.
    arms: 若给出 {"L": (x,y,z), "R": (x,y,z)} (rig 局部), 走路时双手收在胸前 (避开礼盒)."""
    seg = []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        d = math.hypot(b[1] - a[1], b[2] - a[2])
        seg.append((a, b, d))
    total = sum(s[2] for s in seg) or 1e-6
    nsteps = max(2, int(round(total / step_len)))
    frames = list(range(f_a, f_b + 1, 2))
    if frames[-1] != f_b:
        frames.append(f_b)
    for f in frames:
        u = _smooth((f - f_a) / float(max(1, f_b - f_a)))
        dist = u * total
        cur = seg[-1][1]
        for a, b, d in seg:
            if dist <= d + 1e-9:
                k = 0.0 if d < 1e-9 else _clamp01(dist / d)
                cur = (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k,
                       a[2] + (b[2] - a[2]) * k, a[3] + (b[3] - a[3]) * k)
                break
            dist -= d
        x, y, hd = cur[1], cur[2], cur[3]
        ph = 2.0 * math.pi * nsteps * u
        sw = math.sin(ph)
        env = math.sin(math.pi * _clamp01(u)) ** 0.5 if 0.0 < u < 1.0 else 0.0
        amp = 0.30 * (0.35 + 0.65 * env)
        z = BZ + hop * abs(math.sin(ph * 0.5)) * env
        bones = _merge(
            lean(0.06 * env, 0.05 * env, sl=amp * sw, sr=-amp * sw),
            {"Torso": {"rot": (0.05 * env, 0.0, 0.04 * sw * env)},
             "Head": {"rot": (-0.04 * env, 0.0, -0.03 * sw * env)},
             "Arm_L_Upper": {"rot": (-arm_sw * sw * env, 0.0, 0.0)},
             "Arm_R_Upper": {"rot": (arm_sw * sw * env, 0.0, 0.0)},
             "Arm_L_Lower": {"rot": (0.25 * env, 0.0, 0.0)},
             "Arm_R_Lower": {"rot": (0.25 * env, 0.0, 0.0)},
             "Pelvis": {"scale": (1.0, 1.0 + 0.03 * abs(math.sin(ph * 0.5)) * env, 1.0)}})
        if arms:
            a = dict(arms)
            a["L"] = (arms["L"][0], arms["L"][1] + swing * sw, arms["L"][2])
            a["R"] = (arms["R"][0], arms["R"][1] - swing * sw, arms["R"][2])
            plan.pose(f, (x, y), hd, bones, arms=a, z=z, ground=True)
        else:
            plan.pose(f, (x, y), hd, bones, z=z, ground=True)


# ---------------------------------------------------------------------------
#  主流程
# ---------------------------------------------------------------------------
def animate_act1(scene, char_assets, prop_assets):
    """为帧 1..355 写入 Act 1 全套表演与道具关键帧, 返回 f355 交接状态字典."""
    rig = char_assets["rig"]
    meshes = char_assets["meshes"]
    pb = rig.pose.bones
    # 求解阶段必须没有动画数据 (否则 view_layer.update() 会把姿势重置成 F-curve 值)
    _rig_ad = rig.animation_data
    _rig_act = _rig_ad.action if _rig_ad else None
    if _rig_ad is not None and _rig_act is not None:
        _rig_ad.action = None
    MM._reset_pose(rig)
    rig.rotation_mode = "XYZ"
    rig.location = (P_START[0], P_START[1], BZ)
    rig.rotation_euler = (0.0, 0.0, H_START)
    bpy.context.view_layer.update()

    plan = _Plan(rig, meshes)

    # ---------------- 坐姿离地高度标定 (保证屁股墩零穿模) ----------------
    sit_bones = sit_pose()
    plan.pose(300, (0.0, 0.0), 0.0, sit_bones,
              arms={"L": (0.078, 0.005, 0.014), "R": (-0.078, 0.005, 0.014)}, z=0.0)
    sit_min, sit_who = _char_min_z(meshes)
    sit_off = -sit_min + 0.0040
    plan.items.pop()
    MM._reset_pose(rig)
    rig.location = (P_START[0], P_START[1], BZ)
    rig.rotation_euler = (0.0, 0.0, H_START)
    bpy.context.view_layer.update()

    # =====================================================================
    #  Shot 1  f1..f110  开场打招呼 & 准备打包
    # =====================================================================
    def idle(f, amp=1.0):
        ph = 2.0 * math.pi * (f - 1) / 24.0
        s = math.sin(ph)
        return _merge(
            lean(0.02 * amp * s, 0.03 * amp * s),
            {"Pelvis": {"scale": (1.0, 1.0 + 0.028 * amp * s, 1.0)},
             "Torso": {"rot": (0.03 * amp * s, 0.0, 0.0), "scale": (1.0, 1.0 + 0.02 * amp * s, 1.0)},
             "Head": {"rot": (-0.05 * amp * s, 0.0, 0.0)},
             "Arm_L_Upper": {"rot": (0.0, 0.0, 0.06)},
             "Arm_R_Upper": {"rot": (0.0, 0.0, -0.06)},
             "Arm_L_Lower": {"rot": (0.12, 0.0, 0.0)},
             "Arm_R_Lower": {"rot": (0.12, 0.0, 0.0)},
             "Hand_L": {"rot": (0.0, 0.0, 0.0)},
             "Hand_R": {"rot": (0.0, 0.0, 0.0)},
             "Leg_L": {"scale": (1.0, 1.0, 1.0)},
             "Leg_R": {"scale": (1.0, 1.0, 1.0)},
             "Pelvis": {"loc": (0.0, 0.0, 0.0)},
             })

    for f in (1, 7, 13, 19, 25, 31, 37, 43, 49, 55, 61):
        plan.pose(f, P_START, H_START, idle(f, 1.0))

    # f66..f92 右手举起热情招手两下 + f76 歪头甜笑
    wave_hi = (-0.098, -0.042, 0.180)
    wave_lo = (-0.118, -0.042, 0.160)
    plan.pose(64, P_START, H_START, idle(64, 1.0),
              arms={"R": (-0.085, -0.035, 0.085)})
    plan.pose(68, P_START, H_START,
              _merge(idle(68, 0.6), {"Head": {"rot": (-0.04, 0.0, 0.16)},
                                    "Torso": {"rot": (0.0, 0.0, 0.05)}}),
              arms={"R": wave_hi, "L": (0.060, -0.020, 0.075)},
              hand_rot={"R": (0.0, 0.0, 0.0)})
    for i, f in enumerate((72, 76, 80, 84, 88)):
        tgt = wave_hi if i % 2 == 0 else wave_lo
        hr = (0.0, 0.0, 0.42 if i % 2 == 0 else -0.42)
        plan.pose(f, P_START, H_START,
                  _merge(idle(f, 0.5), {"Head": {"rot": (-0.05, 0.0, 0.18)},
                                        "Torso": {"rot": (0.0, 0.0, 0.06)},
                                        "Pelvis": {"scale": (1.0, 1.0 + 0.02 * (1 if i % 2 else -1), 1.0)}}),
                  arms={"R": tgt, "L": (0.062, -0.022, 0.078)},
                  hand_rot={"R": hr})
    plan.pose(92, P_START, H_START,
              _merge(idle(92, 0.6), {"Head": {"rot": (-0.03, 0.0, 0.10)}}),
              arms={"R": (-0.090, -0.030, 0.090), "L": (0.064, -0.020, 0.070)})
    plan.pose(96, P_START, H_START, idle(96, 0.9),
              arms={"R": (-0.0826, 0.0, 0.0441), "L": (0.0826, 0.0, 0.0441)})

    # f95..f110 转向桌前宝物准备打包 (小碎步走到 RESET CARD 后方)
    _walk(plan, 98, 112, [(0.0, P_START[0], P_START[1], H_START),
                          (0.55, -0.265, 0.380, 0.08),
                          (1.0, S_CARD[0], S_CARD[1], H_CARD)])

    # =====================================================================
    #  Shot 2  f111..f225  疯狂塞礼, 越塞越满
    # =====================================================================
    TUCK = {"L": (0.062, -0.036, 0.138), "R": (-0.062, -0.036, 0.138)}   # 小碎步时双手收在胸前
    TIP = 0.45                                                             # 塞礼时踮脚角

    def stuff_pose(head=(-0.10, -0.30, 0.0)):
        """站在礼盒左侧踮脚, 双手举在盒口正上方 (手臂从盒沿上方越过, 零穿模)."""
        return _merge(lean(0.15, 0.10), tiptoe(TIP),
                      {"Head": {"rot": head}})

    # ---- 1) f112..f144 RESET CARD (核心节拍 f132) ----
    plan.pose(114, S_CARD, H_CARD,
              _merge(lean(0.12, 0.10), {"Head": {"rot": (0.30, 0.0, 0.0)}}),
              arms={"L": (0.052, -0.070, 0.085), "R": (-0.052, -0.070, 0.085)},
              ground=True)
    plan.pose(117, S_CARD, H_CARD,
              _merge(lean(0.90, 0.60), crouch(0.012),
                     {"Head": {"rot": (-0.45, 0.0, 0.0)}}),
              arms={"L": (0.052, -0.085, 0.016), "R": (-0.052, -0.085, 0.016)},
              ground=True)
    plan.pose(119, S_CARD, H_CARD,
              _merge(lean(0.86, 0.56), crouch(0.010),
                     {"Head": {"rot": (-0.40, 0.0, 0.0)}}),
              arms={"L": (0.052, -0.086, 0.022), "R": (-0.052, -0.086, 0.022)},
              ground=True)
    # f124 把 RESET CARD 亮给镜头看
    plan.pose(124, S_CARD, -0.04,
              _merge(lean(0.0, 0.0), {"Head": {"rot": (-0.08, 0.0, 0.10)},
                                      "Torso": {"rot": (0.0, 0.0, 0.05)}}),
              arms={"L": (0.052, -0.088, 0.132), "R": (-0.052, -0.088, 0.132)},
              ground=True)
    plan.pose(127, (-0.245, 0.365), 0.70,
              _merge(lean(0.06, 0.05), {"Head": {"rot": (-0.05, -0.25, 0.0)}}),
              arms={"L": (0.052, -0.088, 0.140), "R": (-0.052, -0.088, 0.140)},
              ground=True)
    plan.pose(130, S_BOX, H_BOX, stuff_pose((-0.08, -0.30, 0.0)),
              arms={"L": (0.052, -0.095, 0.150), "R": (-0.052, -0.095, 0.150)},
              ground=True)
    plan.pose(132, S_BOX, H_BOX, stuff_pose((-0.12, -0.35, 0.0)),
              arms={"L": (0.052, -0.092, 0.146), "R": (-0.052, -0.092, 0.146)},
              ground=True)
    plan.pose(136, S_BOX, H_BOX,
              _merge(lean(0.10, 0.08), {"Head": {"rot": (-0.06, -0.30, 0.0)}}),
              arms={"L": (0.062, -0.070, 0.135), "R": (-0.062, -0.070, 0.135)},
              ground=True)
    plan.pose(141, S_BOX, H_BOX,
              _merge(lean(0.0, 0.0), {"Head": {"rot": (-0.06, -0.20, 0.12)},
                                      "Torso": {"rot": (0.0, 0.0, 0.06)},
                                      "Pelvis": {"scale": (1.0, 1.05, 1.0)}}),
              arms={"L": (0.078, -0.030, 0.150), "R": (-0.078, -0.030, 0.150)},
              ground=True)
    plan.pose(144, S_BOX, H_BOX, idle(144, 0.7),
              arms={"L": (0.066, -0.030, 0.120), "R": (-0.066, -0.030, 0.120)},
              ground=True)

    # ---- 2) f146..f176 M4 水晶核 (核心节拍 f166) ----
    _walk(plan, 146, 152, [(0.0, S_BOX[0], S_BOX[1], H_BOX),
                           (0.5, -0.205, 0.350, 1.15),
                           (1.0, S_M4[0], S_M4[1], H_M4)], arms=TUCK)
    plan.pose(154, S_M4, H_M4,
              _merge(lean(0.88, 0.58), crouch(0.010),
                     {"Head": {"rot": (-0.40, 0.0, 0.0)}}),
              arms={"L": (0.046, -0.104, 0.046), "R": (-0.046, -0.104, 0.046)},
              ground=True)
    plan.pose(156, S_M4, H_M4,
              _merge(lean(0.80, 0.52), crouch(0.006),
                     {"Head": {"rot": (-0.35, 0.0, 0.0)}}),
              arms={"L": (0.046, -0.104, 0.056), "R": (-0.046, -0.104, 0.056)},
              ground=True)
    plan.pose(159, S_M4, 0.95,
              _merge(lean(0.0, 0.0), {"Head": {"rot": (-0.05, -0.15, 0.06)}}),
              arms={"L": (0.046, -0.088, 0.140), "R": (-0.046, -0.088, 0.140)},
              ground=True)
    plan.pose(162, (-0.205, 0.360), 1.30,
              _merge(lean(0.08, 0.06), {"Head": {"rot": (-0.05, -0.25, 0.0)}}),
              arms={"L": (0.046, -0.090, 0.142), "R": (-0.046, -0.090, 0.142)},
              ground=True)
    plan.pose(165, S_BOX, H_BOX, stuff_pose((-0.08, -0.30, 0.0)),
              arms={"L": (0.046, -0.095, 0.150), "R": (-0.046, -0.095, 0.150)},
              ground=True)
    plan.pose(166, S_BOX, H_BOX, stuff_pose((-0.12, -0.35, 0.0)),
              arms={"L": (0.046, -0.092, 0.146), "R": (-0.046, -0.092, 0.146)},
              ground=True)
    plan.pose(170, S_BOX, H_BOX,
              _merge(lean(0.08, 0.06), {"Head": {"rot": (-0.06, -0.30, 0.0)}}),
              arms={"L": (0.062, -0.070, 0.135), "R": (-0.062, -0.070, 0.135)},
              ground=True)
    plan.pose(174, S_BOX, H_BOX,
              _merge(lean(0.0, 0.0), {"Head": {"rot": (-0.05, -0.25, -0.10)},
                                      "Torso": {"rot": (0.0, 0.0, -0.05)}}),
              arms={"L": (0.078, -0.030, 0.148), "R": (-0.078, -0.030, 0.148)},
              ground=True)

    # ---- 3) f178..f206 小雪球 (核心节拍 f196) ----
    _walk(plan, 176, 184, [(0.0, S_BOX[0], S_BOX[1], H_BOX),
                           (0.35, -0.210, 0.300, 1.30),
                           (0.70, -0.100, 0.200, 1.45),
                           (1.0, S_GLOBE[0], S_GLOBE[1], H_GLOBE)], arms=TUCK)
    plan.pose(186, S_GLOBE, H_GLOBE,
              _merge(lean(0.88, 0.58), crouch(0.008),
                     {"Head": {"rot": (-0.40, -0.10, 0.0)}}),
              arms={"L": (0.040, -0.110, 0.046), "R": (-0.046, -0.110, 0.046)},
              ground=True)
    plan.pose(188, S_GLOBE, H_GLOBE,
              _merge(lean(0.76, 0.50), crouch(0.004),
                     {"Head": {"rot": (-0.32, -0.10, 0.0)}}),
              arms={"L": (0.040, -0.108, 0.062), "R": (-0.046, -0.108, 0.062)},
              ground=True)
    plan.pose(189, S_GLOBE, 1.40,
              _merge(lean(0.04, 0.03), {"Head": {"rot": (-0.05, -0.15, 0.0)}}),
              arms={"L": (0.040, -0.088, 0.140), "R": (-0.046, -0.088, 0.140)},
              ground=True)
    _walk(plan, 189, 194, [(0.0, S_GLOBE[0], S_GLOBE[1], 1.40),
                           (0.25, -0.060, 0.200, 1.50),
                           (0.55, -0.160, 0.260, 1.55),
                           (0.80, -0.210, 0.340, 1.58),
                           (1.0, S_BOX[0], S_BOX[1], H_BOX)], step_len=0.085,
          arms=TUCK)
    plan.pose(195, S_BOX, H_BOX, stuff_pose((-0.08, -0.30, 0.0)),
              arms={"L": (0.040, -0.095, 0.150), "R": (-0.046, -0.095, 0.150)},
              ground=True)
    plan.pose(196, S_BOX, H_BOX, stuff_pose((-0.12, -0.35, 0.0)),
              arms={"L": (0.040, -0.092, 0.146), "R": (-0.046, -0.092, 0.146)},
              ground=True)
    plan.pose(200, S_BOX, H_BOX,
              _merge(lean(0.08, 0.06), {"Head": {"rot": (-0.06, -0.30, 0.10)}}),
              arms={"L": (0.064, -0.070, 0.135), "R": (-0.064, -0.070, 0.135)},
              ground=True)
    plan.pose(204, S_BOX, H_BOX,
              _merge(lean(0.0, 0.0), {"Head": {"rot": (-0.04, -0.35, 0.14)},
                                      "Torso": {"rot": (0.0, 0.0, 0.07)}}),
              arms={"L": (0.080, -0.030, 0.150), "R": (-0.080, -0.030, 0.150)},
              ground=True)

    # ---- 4) f207..f225 拿盒盖盖不上 (核心节拍 f214) ----
    _walk(plan, 197, 205, [(0.0, S_BOX[0], S_BOX[1], H_BOX),
                           (0.30, -0.205, 0.600, 1.10),
                           (0.65, 0.020, 0.720, 0.55),
                           (1.0, P_LIDBACK[0], P_LIDBACK[1], H_LIDBACK)], arms=TUCK)
    plan.pose(207, P_LIDBACK, H_LIDBACK,
              _merge(lean(0.80, 0.52), crouch(0.010),
                     {"Head": {"rot": (-0.30, 0.0, 0.0)}}),
              arms={"L": (0.056, -0.079, 0.034), "R": (-0.056, -0.079, 0.034)},
              ground=True)
    plan.pose(209, P_LIDBACK, H_LIDBACK,
              _merge(lean(0.66, 0.44), crouch(0.004),
                     {"Head": {"rot": (-0.22, 0.0, 0.0)}}),
              arms={"L": (0.056, -0.080, 0.062), "R": (-0.056, -0.080, 0.062)},
              ground=True)
    # f210..f213 抱起盒盖转身放到 Gift #1 上 (盒盖在 f213 落位)
    plan.pose(210, (0.150, 0.705), -0.18,
              _merge(lean(0.08, 0.06), {"Head": {"rot": (-0.05, 0.10, 0.0)}}),
              arms={"L": (0.056, -0.076, 0.185), "R": (-0.056, -0.076, 0.185)},
              ground=True)
    plan.pose(212, P_LIDPUT, H_LIDPUT,
              _merge(lean(0.10, 0.08), {"Head": {"rot": (-0.02, 0.10, 0.0)}}),
              arms={"L": (0.056, -0.072, 0.180), "R": (-0.056, -0.072, 0.180)},
              ground=True)
    plan.pose(213, P_LIDPUT, H_LIDPUT,
              _merge(lean(0.12, 0.10), {"Head": {"rot": (0.05, 0.10, 0.0)}}),
              arms={"L": (0.056, -0.072, 0.185), "R": (-0.056, -0.072, 0.185)},
              ground=True)
    # f214..f225 使劲往下按, 盒盖跷跷板盖不下去 (核心节拍 f214)
    for i, f in enumerate((214, 215, 217, 219, 221, 223, 225)):
        down = (i % 2 == 1)
        plan.pose(f, P_LIDPUT, H_LIDPUT,
                  _merge(lean(0.20 if down else 0.08, 0.14 if down else 0.06),
                         {"Head": {"rot": (0.12 if down else 0.02, 0.08, 0.0)}}),
                  arms={"L": (0.056, -0.072, 0.172 if down else 0.186),
                        "R": (-0.056, -0.072, 0.172 if down else 0.186)},
                  ground=True)

    # =====================================================================
    #  Shot 3  f226..f355  坐盒盖被"啵"弹飞
    # =====================================================================
    # ---- f226..f244 双手叉腰 + 鼓腮使劲 (核心节拍 f236) ----
    _walk(plan, 226, 231, [(0.0, P_LIDPUT[0], P_LIDPUT[1], H_LIDPUT),
                           (1.0, P_CROUCH[0], P_CROUCH[1], H_CROUCH)], arms=TUCK)
    akimbo = {"L": (0.062, -0.012, 0.098), "R": (-0.062, -0.012, 0.098)}
    plan.pose(233, P_CROUCH, H_CROUCH,
              _merge(lean(0.0, 0.0), {"Head": {"rot": (-0.06, 0.10, 0.0)}}),
              arms=akimbo, ground=True)
    plan.pose(236, P_CROUCH, H_CROUCH,
              _merge(lean(0.20, 0.16), crouch(0.030),
                     {"Head": {"rot": (-0.22, 0.16, 0.0)},
                      "Pelvis": {"scale": (1.06, 0.90, 1.06)}}),
              arms=akimbo, ground=True)
    plan.pose(240, P_CROUCH, H_CROUCH,
              _merge(lean(0.26, 0.20), crouch(0.034),
                     {"Head": {"rot": (-0.28, 0.20, 0.0)},
                      "Pelvis": {"scale": (1.08, 0.86, 1.08)}}),
              arms=akimbo, ground=True)
    plan.pose(244, P_CROUCH, H_CROUCH,
              _merge(lean(0.30, 0.22), crouch(0.036),
                     {"Head": {"rot": (-0.32, 0.22, 0.0)},
                      "Pelvis": {"scale": (1.10, 0.84, 1.10)}}),
              arms=akimbo, ground=True)

    # ---- f245..f258 全力起跳坐上盒盖 (核心节拍 f258) ----
    plan.pose(245, P_CROUCH, H_CROUCH,
              _merge(lean(0.10, 0.08), tiptoe(0.20),
                     {"Pelvis": {"scale": (0.98, 1.04, 0.98)},
                      "Head": {"rot": (-0.20, 0.16, 0.0)}}),
              arms={"L": (0.080, -0.020, 0.130), "R": (-0.080, -0.020, 0.130)},
              ground=True)
    plan.pose(246, P_CROUCH, H_CROUCH,
              _merge(lean(-0.05, -0.04), tiptoe(TIP),
                     {"Pelvis": {"scale": (0.96, 1.10, 0.96)},
                      "Head": {"rot": (-0.15, 0.10, 0.0)}}),
              arms={"L": (0.085, -0.030, 0.190), "R": (-0.085, -0.030, 0.190)},
              ground=True)
    # f258 落坐在盒盖顶面 (z 由盒盖顶面 + 坐姿离地高度决定)
    LID_ROT_SIT = (0.12, -0.19, 0.08)
    z258 = lid_top_z(P_LIDTOP[0], P_LIDTOP[1], (0.02, 0.44, LID_BULGE_Z), LID_ROT_SIT) + sit_off
    jump_f = [248, 250, 252, 254, 256, 257, 258]
    jump_z = [0.870, 0.990, 1.090, 1.150, 1.155, 1.120, z258]
    jump_xy = [(0.070, 0.660), (0.050, 0.620), (0.030, 0.570), (0.015, 0.510),
               (0.005, 0.470), (0.000, 0.450), (0.000, 0.440)]
    for i, f in enumerate(jump_f):
        tuck = _clamp01((f - 248) / 6.0)
        bones = _merge(
            sit_pose(pelvis_drop=0.055 * tuck, pelvis_pitch=-0.28 * tuck,
                     legx=1.30 * tuck, legz=0.22 * tuck,
                     torso=(-0.10 * (1 - tuck) + 0.05 * tuck, 0.0, 0.0),
                     head=(-0.10 * (1 - tuck) + 0.05 * tuck, 0.0, 0.0)),
            {"Pelvis": {"loc": (0.0, -0.055 * tuck, 0.0)},
             "Foot_L": {"rot": (-0.45 * (1 - tuck), 0.0, 0.0)},
             "Foot_R": {"rot": (-0.45 * (1 - tuck), 0.0, 0.0)}})
        arms = {"L": (0.105, -0.020, 0.200 - 0.150 * tuck),
                "R": (-0.105, -0.020, 0.200 - 0.150 * tuck)}
        if i >= 5:
            arms = {"L": (0.078, 0.005, 0.014), "R": (-0.078, 0.005, 0.014)}
        plan.pose(f, jump_xy[i], H_LIDTOP, bones, arms=arms, z=jump_z[i])

    # ---- f259..f269 使劲往下压, 盒身压扁蓄能 ----
    press = [(259, 0.972, 1.00), (262, 0.964, 1.04), (265, 0.957, 1.08),
             (268, 0.952, 1.09), (269, 0.952, 1.09)]
    for f, lz, sq in press:
        bones = _merge(
            sit_pose(torso=(0.12, 0.0, 0.0), head=(0.06, 0.0, 0.0)),
            {"Pelvis": {"scale": (1.0 + 0.03 * (sq - 1.0) * 3.0,
                                  1.0 - 0.035 * (sq - 1.0) * 3.0,
                                  1.0 + 0.03 * (sq - 1.0) * 3.0)}})
        zz = lid_top_z(P_LIDTOP[0], P_LIDTOP[1], (0.02, 0.44, lz), LID_ROT_SIT) + sit_off
        plan.pose(f, P_LIDTOP, H_LIDTOP, bones,
                  arms={"L": (0.078, -0.004, 0.016), "R": (-0.078, -0.004, 0.016)},
                  z=zz)

    # ---- f270..f289 被"啵"弹飞, 后空翻滞空 (核心节拍 f270 / 最高点 f280) ----
    fly = [(270, 0.000, z258, -0.28), (271, -0.030, 1.050, -0.38),
           (272, -0.065, 1.105, -0.50), (274, -0.120, 1.180, -1.00),
           (276, -0.172, 1.218, -1.60), (278, -0.190, 1.234, -2.80),
           (280, -0.180, 1.240, -4.20), (282, -0.205, 1.228, -5.30),
           (284, -0.240, 1.185, -6.05), (286, -0.280, 1.110, -6.45),
           (288, -0.315, 1.000, -6.5632), (289, -0.330, 0.925, -6.5632)]
    for f, x, z, pr in fly:
        legs = 1.30 + 0.25 * math.sin(f * 1.7)
        bones = sit_pose(pelvis_pitch=pr, legx=legs, legz=0.22 + 0.12 * math.sin(f * 1.3),
                         torso=(0.10, 0.0, 0.10 * math.sin(f * 1.1)),
                         head=(0.10, 0.0, 0.10 * math.sin(f * 0.9)))
        if f <= 280:
            arms = {"L": (0.092, 0.085 + 0.030 * math.cos(f * 1.9), 0.035 * math.sin(f * 1.9)),
                    "R": (-0.092, 0.085 - 0.030 * math.cos(f * 1.9), -0.035 * math.sin(f * 1.9))}
        else:
            arms = {"L": (0.088, 0.090, 0.020), "R": (-0.088, 0.090, 0.020)}
        plan.pose(f, (x, P_LIDTOP[1]), H_LIDTOP + 0.16 * _fade(f, 270, 288),
                  bones, arms=arms, arm_frame="pelvis", z=z)

    # ---- f290..f355 软萌屁股墩 + 圣诞帽盖眼 + 搞笑定格 ----
    land_bones = _merge(sit_pose(), {"Pelvis": {"scale": (1.12, 0.88, 1.12)},
                                     "Torso": {"rot": (-0.10, 0.0, 0.0)},
                                     "Head": {"rot": (-0.16, 0.0, 0.0)}})
    plan.pose(290, P_LAND, H_LAND, land_bones,
              arms={"L": (0.090, 0.010, 0.060), "R": (-0.090, 0.010, 0.060)},
              z=BZ)
    plan.pose(292, P_LAND, H_LAND,
              _merge(sit_pose(), {"Pelvis": {"loc": (0.0, -0.057, 0.0),
                                             "scale": (1.10, 0.90, 1.10)},
                                  "Torso": {"rot": (0.10, 0.0, 0.0)},
                                  "Head": {"rot": (0.14, 0.0, 0.0)}}),
              arms={"L": (0.082, 0.006, 0.018), "R": (-0.082, 0.006, 0.018)},
              z=BZ)
    plan.pose(295, P_LAND, H_LAND,
              _merge(sit_pose(), {"Pelvis": {"scale": (0.97, 1.05, 0.97)},
                                  "Torso": {"rot": (0.02, 0.0, 0.0)},
                                  "Head": {"rot": (0.06, 0.0, 0.0)}}),
              arms={"L": (0.080, 0.005, 0.016), "R": (-0.080, 0.005, 0.016)},
              z=BZ)
    # f300..f340 晃小脚 + 喘气, 逐渐趋静
    for f in range(300, 341, 4):
        k = 1.0 - _fade(f, 300, 340)
        ph = (f - 300) * 0.55
        legx = 1.30 + 0.10 * k * math.sin(ph)
        plan.pose(f, P_LAND, H_LAND,
                  _merge(sit_pose(legx=legx, legz=0.22 + 0.05 * k * math.sin(ph * 0.8),
                                  torso=(0.05 + 0.03 * k * math.sin(ph * 0.5), 0.0, 0.0),
                                  head=(0.10 + 0.04 * k * math.sin(ph * 0.5 + 0.6), 0.0,
                                        0.05 * k * math.sin(ph * 0.4))),
                         {"Pelvis": {"scale": (1.0, 1.0 + 0.03 * k * math.sin(ph * 0.5), 1.0)},
                          "Foot_L": {"rot": (0.18 * k * math.sin(ph + 0.8), 0.0, 0.0)},
                          "Foot_R": {"rot": (-0.18 * k * math.sin(ph + 0.8), 0.0, 0.0)}}),
                  arms={"L": (0.078, 0.005, 0.014), "R": (-0.078, 0.005, 0.014)},
                  z=BZ)
    # f344 / f355 交接定姿 (与 f340 起的静止段完全一致)
    final_bones = sit_pose()
    for f in (344, 355):
        plan.pose(f, P_LAND, H_LAND, final_bones,
                  arms={"L": (0.078, 0.005, 0.014), "R": (-0.078, 0.005, 0.014)},
                  z=BZ)

    # ---------------- 写出角色关键帧 ----------------
    if _rig_ad is not None and _rig_act is not None:
        _rig_ad.action = _rig_act
    plan.write()

    # 后空翻 2π 回绕: f289 的 Pelvis.rot.x 关键设为 CONSTANT, 避免 f289->f290 插值出整圈回旋
    for fc in _iter_fcurves(rig):
        if fc.data_path == 'pose.bones["Pelvis"].rotation_euler' and fc.array_index == 0:
            for kp in fc.keyframe_points:
                if abs(kp.co.x - 289.0) < 0.5:
                    kp.interpolation = "CONSTANT"

    # ---------------- 道具 / 灯光 / 表情 ----------------
    hat_loc, hat_rot = _hat_slide_values(rig)
    _props_and_fx(scene, char_assets, prop_assets, rig)

    # ---------------- 发辫 / 圣诞帽 弹性跟随 (二阶弹簧 + 防穿模守卫) ----------
    _hair_and_hat(scene, rig, meshes, prop_assets, hat_loc, hat_rot, sit_off)

    return _handoff(scene, char_assets, prop_assets, rig, hat_loc, hat_rot)


def _hat_slide_values(rig):
    MM.pose_maiyatang_hat_slide(rig)
    pb = rig.pose.bones["SantaHat"]
    loc = tuple(pb.location)
    rot = tuple(pb.rotation_euler)
    pb.location = (0.0, 0.0, 0.0)
    pb.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    return loc, rot


# ---------------------------------------------------------------------------
#  发辫 / 圣诞帽 二阶弹性跟随
# ---------------------------------------------------------------------------
def _hair_and_hat(scene, rig, meshes, prop_assets, hat_loc, hat_rot, sit_off):
    pb = rig.pose.bones
    n = F1 - F0 + 1
    head = [None] * (n + 4)
    right = [None] * (n + 4)
    for f in range(F0 - 1, F1 + 2):
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        ev = rig.evaluated_get(dg)
        head[f] = ev.matrix_world @ (ev.pose.bones["Head"].matrix @ Vector((0.0, 0.059, 0.0)))
        right[f] = (ev.matrix_world.to_3x3() @ Vector((1.0, 0.0, 0.0))).normalized()
    fps2 = float(FS.FPS) ** 2

    def acc(i):
        a = (head[i + 1] - head[i] * 2.0 + head[i - 1]) * fps2
        return a

    K, C = 190.0, 7.5
    G_F, G_S, G_U = 5.0, 5.0, 1.6
    state = {}
    for nm in HAIR_BONES + ["SantaHat"]:
        state[nm] = {"ax": 0.0, "vx": 0.0, "az": 0.0, "vz": 0.0}
    out = {nm: [] for nm in HAIR_BONES + ["SantaHat"]}
    dt = 1.0 / float(FS.FPS)
    for f in range(F0, F1 + 1):
        i = f
        a = acc(i)
        r = right[i]
        a_side = a.dot(r)
        a_up = a.z
        a_fwd = -(a - r * a_side).y
        for nm in HAIR_BONES + ["SantaHat"]:
            sx = 1.0 if nm.endswith("_L") else -1.0
            st = state[nm]
            if nm == "SantaHat":
                drive_x, drive_z = -G_F * a_fwd * 0.55, -G_S * a_side * 0.55
            else:
                drive_x = -G_F * a_fwd
                drive_z = -G_S * a_side * sx + G_U * a_up * sx
            st["vx"] += (-K * st["ax"] - C * st["vx"] + drive_x) * dt
            st["ax"] += st["vx"] * dt
            st["vz"] += (-K * st["az"] - C * st["vz"] + drive_z) * dt
            st["az"] += st["vz"] * dt
            st["ax"] = max(-0.60, min(0.60, st["ax"]))
            st["az"] = max(-0.55, min(0.55, st["az"]))
            out[nm].append((st["ax"], st["az"]))

    for nm in HAIR_BONES + ["SantaHat"]:
        b = pb[nm]
        for k, f in enumerate(range(F0, F1 + 1)):
            ax, az = out[nm][k]
            settle = 1.0 - _fade(f, 330, 348)
            ax *= settle
            az *= settle
            if nm == "SantaHat":
                w = _fade(f, 292, 298)
                wob = 0.0
                if f > 298:
                    wob = 0.14 * math.exp(-(f - 298) / 5.0) * math.cos((f - 298) * 0.9)
                    wob *= (1.0 - _fade(f, 322, 338))
                loc = tuple(_lerp(0.0, hat_loc[j], w) for j in range(3))
                rot = (_lerp(0.0, hat_rot[0], w) + ax * 0.35 + wob,
                       _lerp(0.0, hat_rot[1], w),
                       _lerp(0.0, hat_rot[2], w) + az * 0.35)
                b.location = loc
                b.rotation_euler = rot
                b.keyframe_insert("location", frame=f)
                b.keyframe_insert("rotation_euler", frame=f)
            else:
                b.rotation_euler = (ax, 0.0, az)
                b.keyframe_insert("rotation_euler", frame=f)
        if nm == "SantaHat":
            b.location = hat_loc
            b.rotation_euler = hat_rot
            b.keyframe_insert("location", frame=F1)
            b.keyframe_insert("rotation_euler", frame=F1)
        else:
            b.rotation_euler = (0.0, 0.0, 0.0)
            b.keyframe_insert("rotation_euler", frame=F1)
    bpy.context.view_layer.update()

    # ---- 防穿模守卫: 发辫 / 帽子不得低于支撑面, 不得插进盒身墙体 / 盒盖 ----
    import numpy as np
    lid = prop_assets["gift1_lid"]
    base = prop_assets["gift1_base"]
    hair_mesh = {"HairCurl_L": ["MYT_HairCurl_L"], "HairCurl_R": ["MYT_HairCurl_R"],
                 "HairBack_L": ["MYT_HairBack_L"], "HairBack_R": ["MYT_HairBack_R"],
                 "SantaHat": ["MYT_SantaHat", "MYT_SantaHat_Fur"]}

    def wpts(names):
        dg = bpy.context.evaluated_depsgraph_get()
        out = []
        for nm in names:
            ev = meshes[nm].evaluated_get(dg)
            me = ev.to_mesh()
            mw = ev.matrix_world
            out.append(np.array([tuple(mw @ v.co) for v in me.vertices], dtype=np.float64))
            ev.to_mesh_clear()
        return np.concatenate(out)

    def floor_at(f):
        fl = BZ + 0.0015
        if 252 <= f <= 272:
            dg = bpy.context.evaluated_depsgraph_get()
            M = lid.evaluated_get(dg).matrix_world
            nz = (M.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
            p0 = M @ Vector((0.0, 0.0, LID_TOP_LOCAL))
            rx = rig.evaluated_get(dg).matrix_world.translation
            if nz.z > 1e-6:
                zl = p0.z - (nz.x * (rx.x - p0.x) + nz.y * (rx.y - p0.y)) / nz.z
                fl = max(fl, zl + 0.0005)
        return fl

    def violation(f, names):
        pts = wpts(names)
        score = 0.0
        zmin = float(pts[:, 2].min())
        fl = floor_at(f)
        if zmin < fl:
            score += (fl - zmin) * 10.0
        dg = bpy.context.evaluated_depsgraph_get()
        Mb = base.evaluated_get(dg).matrix_world
        Mi = np.array(Mb.inverted(), dtype=np.float64)
        if not np.isfinite(Mi).all() or not np.isfinite(pts).all():
            return 0.0
        M3 = np.ascontiguousarray(Mi[:3, :3].T)
        loc = np.empty_like(pts)
        np.dot(np.ascontiguousarray(pts), M3, out=loc)
        loc += Mi[:3, 3]
        inside = (np.abs(loc[:, 0]) <= 0.1100) & (np.abs(loc[:, 1]) <= 0.1100) & \
                 (loc[:, 2] >= -0.001) & (loc[:, 2] <= 0.1258)
        wall = inside & ((np.abs(loc[:, 0]) >= 0.1005) | (np.abs(loc[:, 1]) >= 0.1005))
        score += float(wall.sum()) * 0.02
        lp = wpts(["__lid__"]) if False else None
        ev = lid.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        lpts = np.array([tuple(mw @ v.co) for v in me.vertices], dtype=np.float64)
        ev.to_mesh_clear()
        lo = pts.min(axis=0) - 0.01
        hi = pts.max(axis=0) + 0.01
        if (lpts.min(axis=0) <= hi).all() and (lpts.max(axis=0) >= lo).all():
            d = float(np.min(np.linalg.norm(pts[:, None, :] - lpts[None, :, :], axis=2)))
            if d < 0.003:
                score += (0.003 - d) * 10.0
        return score

    cand = ((0.14, 0.0), (-0.14, 0.0), (0.0, 0.14), (0.0, -0.14),
            (0.14, 0.14), (0.28, 0.0), (-0.14, -0.14), (0.28, 0.28),
            (-0.28, 0.0), (0.0, 0.28))
    sim = {}
    for nm in HAIR_BONES + ["SantaHat"]:
        sim[nm] = {F0 + k: out[nm][k] for k in range(len(out[nm]))}

    def clamp_rot(nm, f, rot):
        ax, az = sim[nm][f]
        return (max(ax - 0.85, min(ax + 0.85, rot[0])), rot[1],
                max(az - 0.85, min(az + 0.85, rot[2])))

    nfix = 0
    for it in range(4):
        nfix = 0
        for f in range(F0, F1 + 1):
            if f >= 348:            # 交接静止段: 发辫保持归零, 不再微调
                continue
            scene.frame_set(f)
            for nm, mnames in hair_mesh.items():
                s0 = violation(f, mnames)
                if s0 <= 0.0:
                    continue
                b = pb[nm]
                base_rot = tuple(b.rotation_euler)
                best = (s0, None)
                for dx, dz in cand:
                    b.rotation_euler = (base_rot[0] + dx, base_rot[1], base_rot[2] + dz)
                    b.keyframe_insert("rotation_euler", frame=f)
                    bpy.context.view_layer.update()
                    s1 = violation(f, mnames)
                    if s1 < best[0] - 1e-6:
                        best = (s1, (base_rot[0] + dx, base_rot[1], base_rot[2] + dz))
                if best[1] is not None:
                    b.rotation_euler = clamp_rot(nm, f, best[1])
                    b.keyframe_insert("rotation_euler", frame=f)
                    bpy.context.view_layer.update()
                    nfix += 1
                else:
                    b.rotation_euler = base_rot
                    b.keyframe_insert("rotation_euler", frame=f)
                    bpy.context.view_layer.update()
        if nfix == 0:
            break
    bpy.context.view_layer.update()

# ---------------------------------------------------------------------------
#  道具 / 灯光 / 表情 / 交接
# ---------------------------------------------------------------------------
def _eval_rig(scene, rig, frame):
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    return rig.evaluated_get(dg)


def _hand_tip(ev, side):
    return ev.matrix_world @ ev.pose.bones["Hand_%s" % side].tail


def _key_obj(ob, frame, loc=None, rot=None, scale=None):
    if loc is not None:
        ob.location = loc
        ob.keyframe_insert("location", frame=frame)
    if rot is not None:
        ob.rotation_euler = rot
        ob.keyframe_insert("rotation_euler", frame=frame)
    if scale is not None:
        ob.scale = scale
        ob.keyframe_insert("scale", frame=frame)


def _props_and_fx(scene, char_assets, prop_assets, rig):
    A = prop_assets
    card, m4, globe = A["reset_card"], A["m4_core"], A["mini_globe"]
    base, lid, bow = A["gift1_base"], A["gift1_lid"], A["gift1_bow"]
    g2, g3, star = A["gift2"], A["gift3"], A["tree_star"]

    # ---------------- 静态道具 ----------------
    for ob, p in ((g2, FS.GIFT_2["start_pos"]), (g3, FS.GIFT_3["start_pos"]),
                  (star, FS.DESK_TREE["star_start_pos"])):
        _key_obj(ob, 1, loc=p, rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0))
        _key_obj(ob, F1, loc=p, rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0))
    _key_obj(base, 1, loc=FS.GIFT_1["pos"], rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0))
    _key_obj(base, F1, loc=FS.GIFT_1["pos"], rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0))

    # ---------------- 盒盖 (先打开斜放 -> 盖到盒上 -> 跷跷板 -> 被弹开 -> 歪斜落回) ----
    _key_obj(lid, 1, loc=LID_OPEN_POS, rot=(0.0, 0.0, 0.30), scale=(1.0, 1.0, 1.0))
    _key_obj(lid, 207, loc=LID_OPEN_POS, rot=(0.0, 0.0, 0.30), scale=(1.0, 1.0, 1.0))

    # f207..f213 盒盖被双手抱起 -> 转到 Gift #1 盒口上方 -> f213 落位
    start = Vector(LID_OPEN_POS)
    end = Vector((0.02, 0.44, LID_BULGE_Z))
    for f in range(207, 214):
        ev = _eval_rig(scene, rig, f)
        mid = (_hand_tip(ev, "L") + _hand_tip(ev, "R")) * 0.5
        rp = ev.matrix_world.translation
        d = Vector((mid.x - rp.x, mid.y - rp.y, 0.0))
        if d.length < 1e-6:
            d = Vector((0.0, -1.0, 0.0))
        d.normalize()
        tgt = Vector((mid.x + d.x * 0.118, mid.y + d.y * 0.118, mid.z - 0.0325))
        if f == 207:
            pos = start
        elif f <= 211:
            pos = tgt
        else:
            pos = tgt.lerp(end, _fade(f, 212, 213))
        rot = _vlerp((0.0, 0.0, 0.30), (0.10, -0.16, 0.06), _fade(f, 208, 213))
        _key_obj(lid, f, loc=tuple(pos), rot=rot)

    # f214..f230 盒盖跷跷板盖不下去 (核心节拍 f214)
    teeter = [(214, 0.972, (0.10, -0.16, 0.06)), (215, 0.978, (0.16, -0.26, 0.10)),
              (217, 0.969, (0.08, -0.12, 0.05)), (219, 0.980, (0.18, -0.27, 0.12)),
              (221, 0.970, (0.09, -0.14, 0.06)), (223, 0.976, (0.15, -0.23, 0.10)),
              (226, 0.972, (0.12, -0.19, 0.08)), (230, 0.972, (0.12, -0.19, 0.08))]
    for f, lz, rot in teeter:
        _key_obj(lid, f, loc=(0.02, 0.44, lz), rot=rot)
    _key_obj(lid, 258, loc=(0.02, 0.44, LID_BULGE_Z), rot=(0.12, -0.19, 0.08))
    for f, lz in ((262, 0.964), (265, 0.957), (268, 0.952), (269, 0.952)):
        _key_obj(lid, f, loc=(0.02, 0.44, lz), rot=(0.12, -0.19, 0.08))
    # f270 啵!! 弹开
    boing = [(270, 0.955, (0.10, -0.30, 0.10)), (272, 1.020, (-0.10, 0.20, -0.10)),
             (274, 1.052, (-0.14, 0.24, -0.12)), (276, 1.060, (-0.12, 0.20, -0.10)),
             (279, 1.035, (0.10, -0.10, 0.04)), (282, 0.995, (0.24, -0.30, 0.14)),
             (285, 0.975, (0.16, -0.22, 0.11)), (288, 0.970, (0.19, -0.25, 0.125))]
    for f, lz, rot in boing:
        _key_obj(lid, f, loc=(0.02, 0.44, lz), rot=rot)
    _key_obj(lid, 300, loc=(0.02, 0.44, 0.968), rot=LID_FINAL[1])
    _key_obj(lid, F1, loc=LID_FINAL[0], rot=LID_FINAL[1], scale=(1.0, 1.0, 1.0))

    # ---------------- 蝴蝶结 (麦芽糖坐上去时压扁) ----------------
    _key_obj(bow, 1, scale=(1.0, 1.0, 1.0))
    _key_obj(bow, 250, scale=(1.0, 1.0, 1.0))
    _key_obj(bow, 256, scale=(1.0, 1.0, 0.45))
    _key_obj(bow, 258, scale=(1.0, 1.0, BOW_SQUASH))
    _key_obj(bow, 269, scale=(1.0, 1.0, BOW_SQUASH))
    _key_obj(bow, 271, scale=(1.0, 1.0, 1.25))
    _key_obj(bow, 274, scale=(1.0, 1.0, 0.92))
    _key_obj(bow, 278, scale=(1.0, 1.0, 1.0))
    _key_obj(bow, F1, scale=(1.0, 1.0, 1.0))

    # ---------------- 盒身鼓胀 / 压扁 / 回弹 ----------------
    _key_obj(base, 214, scale=(1.0, 1.0, 1.0))
    for f, sc in ((218, (1.04, 1.04, 0.98)), (221, (1.02, 1.02, 0.99)),
                  (224, (1.04, 1.04, 0.98)), (228, (1.01, 1.01, 1.0)),
                  (234, (1.0, 1.0, 1.0)), (258, (1.0, 1.0, 1.0)),
                  (262, (1.04, 1.04, 0.95)), (265, (1.08, 1.08, 0.90)),
                  (268, (1.09, 1.09, 0.88)), (269, (1.09, 1.09, 0.88)),
                  (270, (0.95, 0.95, 1.08)), (272, (1.03, 1.03, 0.97)),
                  (275, (0.99, 0.99, 1.01)), (278, (1.0, 1.0, 1.0))):
        _key_obj(base, f, scale=sc)

    # ---------------- 三件宝物: 跟随双手 -> 落进 Gift #1 ----------------
    def carry(ob, f_a, f_b, final_loc, final_rot, release_f, offset_z=0.0,
              grab_rot=(0.0, 0.0, 0.0), show_rot=None, show_f=None, arc=0.03):
        """f_a..release_f 跟随双手中点, 之后落进盒内 final 位置."""
        for f in range(f_a, release_f + 1):
            ev = _eval_rig(scene, rig, f)
            mid = (_hand_tip(ev, "L") + _hand_tip(ev, "R")) * 0.5
            rot = grab_rot
            if show_rot is not None and show_f is not None:
                rot = _vlerp(grab_rot, show_rot, _fade(f, f_a, show_f))
                rot = _vlerp(rot, final_rot, _fade(f, show_f + 2, release_f))
            else:
                rot = _vlerp(grab_rot, final_rot, _fade(f, f_a, release_f))
            _key_obj(ob, f, loc=(mid.x, mid.y, mid.z + offset_z), rot=rot)
        ev = _eval_rig(scene, rig, release_f)
        mid = (_hand_tip(ev, "L") + _hand_tip(ev, "R")) * 0.5
        p0 = Vector((mid.x, mid.y, mid.z + offset_z))
        p1 = Vector(final_loc)
        rot0 = _vlerp(grab_rot if show_rot is None else show_rot, final_rot, 1.0)
        for f in range(release_f + 1, f_b + 1):
            t = (f - release_f) / float(f_b - release_f)
            p = p0.lerp(p1, _smooth(t))
            p.z += arc * math.sin(math.pi * t)
            _key_obj(ob, f, loc=tuple(p), rot=_vlerp(rot0, final_rot, _smooth(t)))

    _key_obj(card, 1, loc=FS.RESET_CARD["start_pos"], rot=(0.0, 0.0, 0.0))
    _key_obj(card, 117, loc=FS.RESET_CARD["start_pos"], rot=(0.0, 0.0, 0.0))
    carry(card, 118, 132, CARD_FINAL[0], CARD_FINAL[1], release_f=129,
          offset_z=-0.004, show_rot=(1.15, 0.0, 0.0), show_f=124, arc=0.012)
    _key_obj(card, F1, loc=CARD_FINAL[0], rot=CARD_FINAL[1])

    _key_obj(m4, 1, loc=FS.M4_CORE["start_pos"], rot=(0.0, 0.0, 0.0))
    _key_obj(m4, 155, loc=FS.M4_CORE["start_pos"], rot=(0.0, 0.0, 0.0))
    carry(m4, 156, 166, M4_FINAL[0], M4_FINAL[1], release_f=164,
          offset_z=0.0, show_rot=(0.25, 0.20, 0.0), show_f=160, arc=0.006)
    _key_obj(m4, F1, loc=M4_FINAL[0], rot=M4_FINAL[1])

    _key_obj(globe, 1, loc=FS.MINI_GLOBE["start_pos"], rot=(0.0, 0.0, 0.0))
    _key_obj(globe, 186, loc=FS.MINI_GLOBE["start_pos"], rot=(0.0, 0.0, 0.0))
    carry(globe, 187, 196, GLOBE_FINAL[0], GLOBE_FINAL[1], release_f=194,
          offset_z=0.0, show_rot=(0.0, 0.15, 0.0), show_f=190, arc=0.040)
    _key_obj(globe, F1, loc=GLOBE_FINAL[0], rot=GLOBE_FINAL[1])

    # ---------------- 灯光 / 标题 / 宝物辉光 ----------------
    GS.set_title_reveal(prop_assets, 1, 0.0)
    GS.set_tree_lighting(prop_assets, 1, power=0.12, star_glow=0.35)
    GS.set_treasure_glow(prop_assets, 1, card_glow=0.45, m4_glow=1.1)
    GS.set_stardust(prop_assets, 1, 0.0)
    for f, pw, sg in ((60, 0.15, 0.40), (120, 0.12, 0.35), (180, 0.15, 0.40),
                      (240, 0.12, 0.35), (300, 0.14, 0.38)):
        GS.set_tree_lighting(prop_assets, f, power=pw, star_glow=sg)
    GS.set_tree_lighting(prop_assets, F1, power=0.12, star_glow=0.35)
    GS.set_title_reveal(prop_assets, F1, 0.0)
    GS.set_stardust(prop_assets, F1, 0.0)
    for f, cg, mg in ((112, 0.45, 1.1), (124, 0.95, 1.1), (132, 0.60, 1.15),
                      (150, 0.55, 1.35), (160, 0.55, 1.50), (166, 0.55, 1.30),
                      (186, 0.50, 1.20), (196, 0.50, 1.15), (226, 0.45, 1.10)):
        GS.set_treasure_glow(prop_assets, f, card_glow=cg, m4_glow=mg)
    GS.set_treasure_glow(prop_assets, F1, card_glow=0.45, m4_glow=1.1)

    # ---------------- 表情 ----------------
    MM.set_maiyatang_expression(char_assets, 1, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 39, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 42, expr_mode=0, eye_blink=1.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 45, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 68, expr_mode=0, eye_blink=0.0, clip_glow=0.35)
    MM.set_maiyatang_expression(char_assets, 92, expr_mode=0, eye_blink=0.0, clip_glow=0.25)
    MM.set_maiyatang_expression(char_assets, 112, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 124, expr_mode=0, eye_blink=0.0, clip_glow=0.45)
    MM.set_maiyatang_expression(char_assets, 132, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 160, expr_mode=0, eye_blink=0.0, clip_glow=0.45)
    MM.set_maiyatang_expression(char_assets, 170, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 190, expr_mode=0, eye_blink=0.0, clip_glow=0.35)
    MM.set_maiyatang_expression(char_assets, 200, expr_mode=0, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 226, expr_mode=1, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 258, expr_mode=1, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, 270, expr_mode=2, eye_blink=0.0, clip_glow=0.2)
    MM.set_maiyatang_expression(char_assets, F1, expr_mode=2, eye_blink=0.0, clip_glow=0.2)


def _handoff(scene, char_assets, prop_assets, rig, hat_loc, hat_rot):
    """f355 交接状态字典 (Act 2 无缝接管用)."""
    A = prop_assets
    base, lid, bow = A["gift1_base"], A["gift1_lid"], A["gift1_bow"]
    card, m4, globe = A["reset_card"], A["m4_core"], A["mini_globe"]
    g2, g3, star = A["gift2"], A["gift3"], A["tree_star"]
    scene.frame_set(F1)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = rig.evaluated_get(dg)
    bones = {}
    for name in FS.MAIYATANG_BONES:
        b = ev.pose.bones[name]
        bones[name] = {"location": tuple(b.location),
                       "rotation_euler": tuple(b.rotation_euler),
                       "scale": tuple(b.scale)}

    def st(ob):
        e = ob.evaluated_get(dg)
        return {"location": tuple(e.matrix_world.translation),
                "rotation_euler": tuple(e.rotation_euler),
                "scale": tuple(e.scale)}

    handoff = {
        "frame": F1,
        "rig": {"location": tuple(rig.location), "rotation_euler": tuple(rig.rotation_euler)},
        "bones": bones,
        "hat_slide": {"location": tuple(hat_loc), "rotation_euler": tuple(hat_rot)},
        "expr_mode": int(rig["expr_mode"]),
        "eye_blink": float(rig["eye_blink"]),
        "clip_glow": float(rig["clip_glow"]),
        "props": {
            "Prop_Gift1_Base": st(base), "Prop_Gift1_Lid": st(lid),
            "Prop_Gift1_Bow": st(bow), "Prop_ResetCard": st(card),
            "Prop_M4Core": st(m4), "Prop_MiniSnowGlobe": st(globe),
            "Prop_Gift2_Emerald": st(g2), "Prop_Gift3_StarBlue": st(g3),
            "Prop_TreeStar": st(star),
        },
        "tree_power": float(A["tree_root"]["tree_power"]),
        "star_glow": float(A["nodes"]["star_glow"].outputs[0].default_value),
        "title_progress": float(A["title_group"]["title_alpha"]),
        "stardust_progress": float(A["tree_stardust"]["stardust_progress"]),
    }
    return handoff


# ===========================================================================
#  纯 CPU 自测
# ===========================================================================
def _self_test(scene, char_assets, prop_assets, handoff):
    rig = char_assets["rig"]
    meshes = char_assets["meshes"]
    A = prop_assets
    results = []

    def check(name, ok, info=""):
        results.append((name, bool(ok), str(info)))
        print("[%s] %-40s %s" % ("PASS" if ok else "FAIL", name, info))

    # 1) 关键帧范围 / 数值有限
    bad_range, bad_nan, n_keys = [], [], 0
    ids = list(bpy.data.objects) + list(bpy.data.materials) + list(bpy.data.lights)
    seen = set()
    for idb in ids:
        nt = getattr(idb, "node_tree", None)
        for tgt in (idb, nt):
            if tgt is None or id(tgt) in seen:
                continue
            seen.add(id(tgt))
            for fc in _iter_fcurves(tgt):
                for kp in fc.keyframe_points:
                    n_keys += 1
                    if not (F0 - 1e-6 <= kp.co.x <= F1 + 1e-6):
                        bad_range.append((tgt.name, fc.data_path, kp.co.x))
                    if not (math.isfinite(kp.co.x) and math.isfinite(kp.co.y)):
                        bad_nan.append((tgt.name, fc.data_path))
    check("01_keyframe_range_1_355", not bad_range,
          "keys=%d bad=%s" % (n_keys, bad_range[:4]))
    check("02_no_nan_inf", not bad_nan, "bad=%s" % bad_nan[:4])

    # 2) 逐帧扫描麦芽糖世界网格 min_z
    beats = [f for f in FS.KEY_BEATS.values() if F0 <= f <= F1]
    sample = sorted(set(list(range(F0, F1 + 1, 5)) + beats + [F1] +
                        [256, 257, 258, 259, 269, 270, 271, 272, 288, 289, 290, 291, 296, 298]))
    worst = (1e9, None, None)
    for f in sample:
        scene.frame_set(f)
        z, who = _char_min_z(meshes)
        if z < worst[0]:
            worst = (z, f, who)
    check("03_no_bench_penetration", worst[0] >= 0.815,
          "min_z=%.5f @f%d (%s)" % (worst[0], worst[1], worst[2]))

    # 3) 关键节拍几何
    scene.frame_set(258)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    lid_ev = A["gift1_lid"].evaluated_get(dg)
    M = lid_ev.matrix_world
    nz = (M.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    p0 = M @ Vector((0.0, 0.0, LID_TOP_LOCAL))
    rx = rig.evaluated_get(dg).matrix_world.translation
    lid_top = p0.z - (nz.x * (rx.x - p0.x) + nz.y * (rx.y - p0.y)) / nz.z
    z258, _ = _char_min_z(meshes)
    check("04_f258_sit_on_lid", z258 >= lid_top - 0.002 and z258 <= lid_top + 0.02,
          "char_min_z=%.4f lid_top_at_char=%.4f" % (z258, lid_top))

    scene.frame_set(280)
    zmax = _char_max_z(meshes)
    check("05_f280_apex_high", rig.location.z > 1.15 and zmax > 1.15,
          "rig_z=%.4f char_max_z=%.4f" % (rig.location.z, zmax))

    scene.frame_set(290)
    check("06_f290_butt_land", abs(rig.location.x - (-0.34)) < 0.01
          and abs(rig.location.y - 0.44) < 0.01 and abs(rig.location.z - BZ) < 1e-4,
          "rig=%s" % (tuple(round(v, 4) for v in rig.location),))

    # 4) f355 交接契约
    scene.frame_set(F1)
    bpy.context.view_layer.update()
    tol = 1e-4

    def near(a, b):
        return all(abs(x - y) <= tol for x, y in zip(a, b))

    pb = rig.pose.bones
    ok = near(tuple(rig.location), (-0.34, 0.44, 0.820)) and \
        near(tuple(rig.rotation_euler), (0.0, 0.0, 0.28))
    check("07_f355_rig", ok, "loc=%s rot=%s" % (tuple(round(v, 4) for v in rig.location),
                                                 tuple(round(v, 4) for v in rig.rotation_euler)))
    ok = near(tuple(pb["Pelvis"].location), (0.0, -0.055, 0.0)) and \
        near(tuple(pb["Pelvis"].rotation_euler), (-0.28, 0.0, 0.0)) and \
        near(tuple(pb["Pelvis"].scale), (1.0, 1.0, 1.0))
    check("08_f355_pelvis", ok, "loc=%s rot=%s scale=%s" % (
        tuple(round(v, 4) for v in pb["Pelvis"].location),
        tuple(round(v, 4) for v in pb["Pelvis"].rotation_euler),
        tuple(round(v, 4) for v in pb["Pelvis"].scale)))
    ok = near(tuple(pb["Leg_L"].rotation_euler), (1.30, 0.0, -0.22)) and \
        near(tuple(pb["Leg_R"].rotation_euler), (1.30, 0.0, 0.22))
    check("09_f355_legs", ok, "L=%s R=%s" % (tuple(round(v, 4) for v in pb["Leg_L"].rotation_euler),
                                              tuple(round(v, 4) for v in pb["Leg_R"].rotation_euler)))
    hl, hr = handoff["hat_slide"]["location"], handoff["hat_slide"]["rotation_euler"]
    ok = near(tuple(pb["SantaHat"].location), hl) and near(tuple(pb["SantaHat"].rotation_euler), hr)
    check("10_f355_santa_hat_slide", ok, "loc=%s rot=%s" % (
        tuple(round(v, 5) for v in pb["SantaHat"].location),
        tuple(round(v, 5) for v in pb["SantaHat"].rotation_euler)))
    ok = int(rig["expr_mode"]) == 2 and abs(float(rig["eye_blink"])) <= tol and \
        abs(float(rig["clip_glow"]) - 0.2) <= tol
    check("11_f355_expression", ok, "mode=%s blink=%.4f glow=%.4f" % (
        rig["expr_mode"], float(rig["eye_blink"]), float(rig["clip_glow"])))
    ok = near(tuple(A["gift1_base"].location), (0.0, 0.44, 0.820)) and \
        near(tuple(A["gift1_base"].rotation_euler), (0.0, 0.0, 0.0)) and \
        near(tuple(A["gift1_base"].scale), (1.0, 1.0, 1.0))
    check("12_f355_gift1_base", ok, "loc=%s scale=%s" % (
        tuple(round(v, 4) for v in A["gift1_base"].location),
        tuple(round(v, 4) for v in A["gift1_base"].scale)))
    ok = near(tuple(A["gift1_lid"].location), LID_FINAL[0]) and \
        near(tuple(A["gift1_lid"].rotation_euler), LID_FINAL[1])
    check("13_f355_gift1_lid", ok, "loc=%s rot=%s" % (
        tuple(round(v, 4) for v in A["gift1_lid"].location),
        tuple(round(v, 4) for v in A["gift1_lid"].rotation_euler)))
    ok = near(tuple(A["gift1_bow"].scale), (1.0, 1.0, 1.0))
    check("14_f355_gift1_bow", ok, "scale=%s" % (tuple(round(v, 4) for v in A["gift1_bow"].scale),))
    ok = near(tuple(A["reset_card"].location), CARD_FINAL[0]) and \
        near(tuple(A["reset_card"].rotation_euler), CARD_FINAL[1])
    check("15_f355_reset_card", ok, "loc=%s rot=%s" % (
        tuple(round(v, 4) for v in A["reset_card"].location),
        tuple(round(v, 4) for v in A["reset_card"].rotation_euler)))
    ok = near(tuple(A["m4_core"].location), M4_FINAL[0])
    check("16_f355_m4_core", ok, "loc=%s" % (tuple(round(v, 4) for v in A["m4_core"].location),))
    ok = near(tuple(A["mini_globe"].location), GLOBE_FINAL[0])
    check("17_f355_mini_globe", ok, "loc=%s" % (tuple(round(v, 4) for v in A["mini_globe"].location),))
    ok = near(tuple(A["gift2"].location), FS.GIFT_2["start_pos"]) and \
        near(tuple(A["gift3"].location), FS.GIFT_3["start_pos"]) and \
        near(tuple(A["tree_star"].location), FS.DESK_TREE["star_start_pos"])
    check("18_f355_static_props", ok, "g2=%s g3=%s star=%s" % (
        tuple(round(v, 4) for v in A["gift2"].location),
        tuple(round(v, 4) for v in A["gift3"].location),
        tuple(round(v, 4) for v in A["tree_star"].location)))
    z, who = _char_min_z(meshes)
    check("19_f355_char_above_bench", z >= 0.815, "min_z=%.5f (%s)" % (z, who))

    # 5) 附加: 麦芽糖不得插进盒身墙体 / 不得贴进盒盖 (抱盖阶段除外)
    import numpy as np
    wall_bad, lid_bad = [], []
    for f in range(F0, F1 + 1):
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        pts = []
        for ob in meshes.values():
            ev = ob.evaluated_get(dg)
            me = ev.to_mesh()
            mw = ev.matrix_world
            pts.append(np.array([tuple(mw @ v.co) for v in me.vertices], dtype=np.float64))
            ev.to_mesh_clear()
        pts = np.concatenate(pts)
        Mi = np.array(A["gift1_base"].evaluated_get(dg).matrix_world.inverted(),
                      dtype=np.float64)
        M3 = np.ascontiguousarray(Mi[:3, :3].T)
        loc = np.empty_like(pts)
        np.dot(pts, M3, out=loc)
        loc += Mi[:3, 3]
        inside = (np.abs(loc[:, 0]) <= 0.1100) & (np.abs(loc[:, 1]) <= 0.1100) & \
                 (loc[:, 2] >= -0.001) & (loc[:, 2] <= 0.1258)
        wall = inside & ((np.abs(loc[:, 0]) >= 0.1005) | (np.abs(loc[:, 1]) >= 0.1005))
        if wall.any():
            wall_bad.append(f)
        if 206 <= f <= 232:      # 抱盖 / 按盖阶段允许手贴盒盖
            continue
        lev = A["gift1_lid"].evaluated_get(dg)
        me = lev.to_mesh()
        mw = lev.matrix_world
        lpts = np.array([tuple(mw @ v.co) for v in me.vertices], dtype=np.float64)
        lev.to_mesh_clear()
        d = float(np.min(np.linalg.norm(pts[:, None, :] - lpts[None, :, :], axis=2)))
        if d < 0.0015:
            lid_bad.append((f, round(d, 5)))
    check("20_no_gift1_wall_penetration", not wall_bad, "frames=%s" % wall_bad[:8])
    check("21_lid_clearance_outside_hold", not lid_bad, "frames=%s" % lid_bad[:8])
    ok = abs(handoff["tree_power"] - 0.12) <= tol and abs(handoff["star_glow"] - 0.35) <= tol \
        and abs(handoff["title_progress"]) <= tol and abs(handoff["stardust_progress"]) <= tol
    check("22_f355_lighting_handoff", ok, "tree=%.3f star=%.3f title=%.3f dust=%.3f" % (
        handoff["tree_power"], handoff["star_glow"], handoff["title_progress"],
        handoff["stardust_progress"]))
    ok = handoff["expr_mode"] == 2 and abs(handoff["eye_blink"]) <= tol \
        and abs(handoff["clip_glow"] - 0.2) <= tol and handoff["frame"] == F1
    check("23_handoff_dict", ok, "frame=%s mode=%s" % (handoff["frame"], handoff["expr_mode"]))
    n_fail = sum(1 for (_, ok, _) in results if not ok)
    print("=== ACT1 SELF TEST: %d checks, %d failed ===" % (len(results), n_fail))
    if n_fail == 0:
        print("[ACT1 SELFTEST] ALL PASS")
    return n_fail


if __name__ == "__main__":
    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    scene.render.fps = FS.FPS
    char_assets = MM.build_maiyatang(scene)
    prop_assets = GS.build_gifts_and_stage(scene)
    handoff = animate_act1(scene, char_assets, prop_assets)
    nf = _self_test(scene, char_assets, prop_assets, handoff)
    if nf:
        sys.exit(1)
