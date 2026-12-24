# ============================================================================
#  acting_act2.py — 《麦芽糖的圣诞礼物工坊》Act 2 表演动画 (Shot 4–6, 帧 356..720)
#
#  API:  animate_act2(scene, char_assets, prop_assets) -> dict
#  纪律: 只在 356 <= frame <= 720 写入关键帧, 绝不触碰 frame <= 355 的任何关键帧.
#  自测:  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
#             -P src/acting_act2.py        (纯 CPU, 不渲染任何图片)
# ============================================================================
import os
import sys
import math

import bpy
import numpy as np
from mathutils import Vector, Matrix

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import film_spec as FS          # noqa: E402
import mod_maiyatang as MM      # noqa: E402
import mod_gifts_and_stage as GS  # noqa: E402

F_START, F_END = 356, 720
Z = FS.BENCH_Z                  # 工作台面 0.820
G3_TOP = Z + 0.140 + 0.130      # Gift#2 顶 0.960 + Gift#3 高 0.130 = 1.090

_DEF = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
_IDX = {"loc": 0, "rot": 1, "scale": 2}


# ---------------------------------------------------------------------------
# 基础小工具
# ---------------------------------------------------------------------------
def _clamp01(t):
    return 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)


def _smooth(t):
    t = _clamp01(t)
    return t * t * (3.0 - 2.0 * t)


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp3(a, b, t):
    return tuple(_lerp(a[i], b[i], t) for i in range(3))


def mk(**kw):
    """mk(Pelvis_loc=(0,-0.055,0), Leg_L_rot=(1.3,0,-0.22)) -> {bone: {attr: value}}.

    只记录显式给定的通道, 这样 merge() 是"按通道覆盖", 不会把 stand() 算好的
    腿拉伸 / 脚踝补偿冲回默认值.
    """
    out = {}
    for k, v in kw.items():
        name, _, attr = k.rpartition("_")
        out.setdefault(name, {})[attr] = tuple(float(c) for c in v)
    return out


def merge(*poses):
    out = {}
    for p in poses:
        for name, chans in (p or {}).items():
            out.setdefault(name, {}).update(chans)
    return out


def _resolve(pose):
    """{bone: {attr: value}} -> {bone: (loc, rot, scale)} (缺省通道取默认值)."""
    res = {}
    for name, chans in (pose or {}).items():
        triple = list(_DEF)
        for attr, val in chans.items():
            triple[_IDX[attr]] = tuple(val)
        res[name] = tuple(triple)
    return res


def _apply(rig, pose, loc=None, rotz=None):
    """把 pose 直接打到骨骼上 (不写关键帧), 供测量 / 瞄准使用."""
    if loc is not None:
        rig.location = loc
    if rotz is not None:
        rig.rotation_euler = (0.0, 0.0, rotz)
    pb = rig.pose.bones
    for name, (l, r, s) in _resolve(pose).items():
        b = pb[name]
        b.location = l
        b.rotation_euler = r
        b.scale = s
    bpy.context.view_layer.update()


def _key_pose(rig, frame, pose, loc=None, rotz=None):
    """在 frame 帧为全部 19 根骨骼写入 loc/rot/scale 关键帧 (+ Rig Object 位移朝向)."""
    pb = rig.pose.bones
    res = _resolve(pose)
    for name in MM.BONES:
        l, r, s = res.get(name, _DEF)
        b = pb[name]
        b.location = l
        b.rotation_euler = r
        b.scale = s
        b.keyframe_insert("location", frame=frame)
        b.keyframe_insert("rotation_euler", frame=frame)
        b.keyframe_insert("scale", frame=frame)
    if loc is not None:
        rig.location = loc
        rig.keyframe_insert("location", frame=frame)
    if rotz is not None:
        rig.rotation_euler = (0.0, 0.0, rotz)
        rig.keyframe_insert("rotation_euler", frame=frame)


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


def _world_verts(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    mw = ev.matrix_world
    pts = np.array([tuple(mw @ v.co) for v in me.vertices], dtype=np.float64)
    ev.to_mesh_clear()
    return pts


def _spline(pts, f):
    """非均匀 Catmull-Rom (Hermite) 插值. pts = [(frame, x, y), ...] -> (x, y, tx, ty)."""
    n = len(pts)
    if f <= pts[0][0]:
        d = (pts[1][0] - pts[0][0])
        return pts[0][1], pts[0][2], (pts[1][1] - pts[0][1]) / d, (pts[1][2] - pts[0][2]) / d
    if f >= pts[-1][0]:
        d = (pts[-1][0] - pts[-2][0])
        return pts[-1][1], pts[-1][2], (pts[-1][1] - pts[-2][1]) / d, (pts[-1][2] - pts[-2][2]) / d
    i = 0
    while i < n - 2 and pts[i + 1][0] <= f:
        i += 1
    f0, x0, y0 = pts[i]
    f1, x1, y1 = pts[i + 1]
    h = f1 - f0

    def tang(j):
        a = max(0, j - 1)
        b = min(n - 1, j + 1)
        return ((pts[b][1] - pts[a][1]) / (pts[b][0] - pts[a][0]),
                (pts[b][2] - pts[a][2]) / (pts[b][0] - pts[a][0]))
    m0 = tang(i)
    m1 = tang(i + 1)
    t = (f - f0) / h
    t2, t3 = t * t, t * t * t
    h00 = 2 * t3 - 3 * t2 + 1
    h10 = t3 - 2 * t2 + t
    h01 = -2 * t3 + 3 * t2
    h11 = t3 - t2
    x = h00 * x0 + h10 * h * m0[0] + h01 * x1 + h11 * h * m1[0]
    y = h00 * y0 + h10 * h * m0[1] + h01 * y1 + h11 * h * m1[1]
    dx = ((6 * t2 - 6 * t) * x0 + (3 * t2 - 4 * t + 1) * h * m0[0]
          + (-6 * t2 + 6 * t) * x1 + (3 * t2 - 2 * t) * h * m1[0]) / h
    dy = ((6 * t2 - 6 * t) * y0 + (3 * t2 - 4 * t + 1) * h * m0[1]
          + (-6 * t2 + 6 * t) * y1 + (3 * t2 - 2 * t) * h * m1[1]) / h
    return x, y, dx, dy


# ---------------------------------------------------------------------------
# 姿势库 (全部以 pose dict 表达, 由 _key_pose 统一落关键帧)
# ---------------------------------------------------------------------------
class _PoseLib(object):
    """站立类姿势: 自动解算 Pelvis 位移 / 腿拉伸 / 脚踝补偿, 保证鞋底严格贴地."""

    def __init__(self, rig, meshes):
        self.rig = rig
        self.meshes = meshes
        self.rise = {0.0: 0.0, 38.0: self._measure_rise(38.0)}

    def _measure_rise(self, tiptoe_deg):
        rig = self.rig
        MM._reset_pose(rig)
        rig.location = (0.0, 0.0, 0.0)
        rig.rotation_euler = (0.0, 0.0, 0.0)
        tip = math.radians(tiptoe_deg)
        for s in ("L", "R"):
            rig.pose.bones["Foot_" + s].rotation_euler = (-tip, 0.0, 0.0)
        bpy.context.view_layer.update()
        zmin = min(float(_world_verts(self.meshes["MYT_Foot_L"])[:, 2].min()),
                   float(_world_verts(self.meshes["MYT_Foot_R"])[:, 2].min()))
        MM._reset_pose(rig)
        bpy.context.view_layer.update()
        return -zmin

    def stand(self, lift=0.0, d=0.0, tiptoe=0.0, sp=1.0, st=1.0, tlean=0.0,
              head=(0.0, 0.0, 0.0), swing_l=0.0, swing_r=0.0, pelvis_rot=(0.0, 0.0, 0.0),
              shrug_up=0.0, shrug_out=0.0, **extra):
        rise = self.rise[float(tiptoe)]
        tip = math.radians(tiptoe)
        hip_z = MM.HIP_Z + lift
        ank_z = MM.ANKLE_Z + rise
        phi = math.atan2(d, hip_z - ank_z)
        # 每条腿按自己的摆动角单独解算拉伸量, 保证鞋底严格贴住支撑面
        def leg_scale(sw):
            c = math.cos(phi - sw)
            return (hip_z - ank_z) / ((MM.HIP_Z - MM.ANKLE_Z) * max(c, 0.35))
        p = mk(Pelvis_loc=(0.0, lift, d), Pelvis_rot=pelvis_rot, Pelvis_scale=(1.0, sp, 1.0),
               Torso_scale=(1.0, st, 1.0), Torso_rot=(tlean, 0.0, 0.0),
               Head_rot=head,
               Leg_L_scale=(1.0, leg_scale(swing_l), 1.0),
               Leg_R_scale=(1.0, leg_scale(swing_r), 1.0),
               Leg_L_rot=(-phi + swing_l, 0.0, 0.0), Leg_R_rot=(-phi + swing_r, 0.0, 0.0),
               Foot_L_rot=(phi - tip - swing_l, 0.0, 0.0),
               Foot_R_rot=(phi - tip - swing_r, 0.0, 0.0))
        if shrug_up or shrug_out:
            _apply(self.rig, p)
            add = {}
            for side, sx in (("L", 1.0), ("R", -1.0)):
                nm = "Arm_%s_Upper" % side
                add[nm + "_loc"] = tuple(MM._local_delta(self.rig, nm,
                                                         (sx * shrug_out, 0.0, shrug_up)))
            p = merge(p, mk(**add))
        return merge(p, mk(**extra)) if extra else p


def _aim_bone_dir(rig, bone, dir_world):
    """返回让 bone (head->tail) 指向 dir_world 的局部 XYZ 欧拉角."""
    pb = rig.pose.bones[bone]
    pb.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    B = pb.matrix.to_3x3()
    Rr = rig.matrix_world.to_3x3()
    cur = (Rr @ B.col[1]).normalized()
    W = cur.rotation_difference(Vector(dir_world).normalized()).to_matrix()
    Rl = B.inverted() @ (Rr.inverted() @ W @ Rr) @ B
    return tuple(Rl.to_euler("XYZ"))


def _aim_arm(rig, side, target_world, max_stretch=1.30, hint=None):
    """让 side 侧手臂的指尖 (Hand bone tail) 精确落在 target_world.

    距离 >= 臂长时伸直并按需拉伸 (上限 max_stretch); 距离 < 臂长时弯肘解算二段 IK.
    """
    pb = rig.pose.bones
    names = ["Arm_%s_Upper" % side, "Arm_%s_Lower" % side, "Hand_%s" % side]
    for n in names:
        pb[n].rotation_euler = (0.0, 0.0, 0.0)
        pb[n].scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    up, lo, ha = (pb[n] for n in names)
    sh = rig.matrix_world @ up.head
    dv = Vector(target_world) - sh
    L = dv.length
    a = rig.data.bones[names[0]].length
    b = rig.data.bones[names[1]].length + rig.data.bones[names[2]].length
    sx = 1.0 if side == "L" else -1.0
    if L >= (a + b) * 0.999:
        s = min(max_stretch, max(1.0, L / (a + b)))
        rot_up = _aim_bone_dir(rig, names[0], dv)
        up.rotation_euler = rot_up
        bpy.context.view_layer.update()
        return mk(**{"Arm_%s_Upper_rot" % side: rot_up,
                     "Arm_%s_Upper_scale" % side: (1.0, s, 1.0),
                     "Arm_%s_Lower_rot" % side: (0.0, 0.0, 0.0),
                     "Arm_%s_Lower_scale" % side: (1.0, s, 1.0),
                     "Hand_%s_rot" % side: (0.0, 0.0, 0.0),
                     "Hand_%s_scale" % side: (1.0, s, 1.0)})
    # 二段 IK: 肩角 alpha + 肘角
    cos_a = (a * a + L * L - b * b) / (2.0 * a * max(L, 1e-6))
    alpha = math.acos(max(-1.0, min(1.0, cos_a)))
    dh = dv.normalized()
    Rr = rig.matrix_world.to_3x3()
    h = Vector(hint) if hint is not None else (Rr @ Vector((sx * 0.60, 0.25, -1.0)))
    e = h - h.dot(dh) * dh
    if e.length < 1e-6:
        e = dh.orthogonal()
    e.normalize()
    u = (math.cos(alpha) * dh + math.sin(alpha) * e).normalized()
    rot_up = _aim_bone_dir(rig, names[0], u)
    up.rotation_euler = rot_up
    bpy.context.view_layer.update()
    elbow = rig.matrix_world @ lo.head
    rot_lo = _aim_bone_dir(rig, names[1], Vector(target_world) - elbow)
    return mk(**{"Arm_%s_Upper_rot" % side: rot_up,
                 "Arm_%s_Upper_scale" % side: (1.0, 1.0, 1.0),
                 "Arm_%s_Lower_rot" % side: rot_lo,
                 "Arm_%s_Lower_scale" % side: (1.0, 1.0, 1.0),
                 "Hand_%s_rot" % side: (0.0, 0.0, 0.0),
                 "Hand_%s_scale" % side: (1.0, 1.0, 1.0)})


def _aim_arms(rig, body, loc, rotz, aims):
    """先摆好身体, 再按世界目标点瞄准手臂; 返回合并后的 pose."""
    _apply(rig, body, loc, rotz)
    out = dict(body)
    for side, spec in aims.items():
        tgt = spec[0] if isinstance(spec, (tuple, list)) else spec
        ms = spec[1] if isinstance(spec, (tuple, list)) and len(spec) > 1 else 1.30
        out = merge(out, _aim_arm(rig, side, tgt, ms))
    return out


def _hand_tip(rig, side):
    return rig.matrix_world @ rig.pose.bones["Hand_%s" % side].tail


def _hat_slide_values(rig):
    MM._reset_pose(rig)
    MM.pose_maiyatang_hat_slide(rig)
    pb = rig.pose.bones["SantaHat"]
    loc = tuple(pb.location)
    rot = tuple(pb.rotation_euler)
    return loc, rot


# ---------------------------------------------------------------------------
#  主入口
# ---------------------------------------------------------------------------
def animate_act2(scene, char_assets, prop_assets):
    """为帧 356..720 写入 Act 2 全套表演、推叠礼盒、放星爆发与贺岁收尾关键帧."""
    rig = char_assets["rig"]
    meshes = char_assets["meshes"]
    PL = _PoseLib(rig, meshes)
    stand = PL.stand

    g1_base = prop_assets["gift1_base"]
    g1_lid = prop_assets["gift1_lid"]
    g1_bow = prop_assets["gift1_bow"]
    g2 = prop_assets["gift2"]
    g3 = prop_assets["gift3"]
    g3_bow = prop_assets["gift3_bow"]
    card = prop_assets["reset_card"]
    m4 = prop_assets["m4_core"]
    globe = prop_assets["mini_globe"]
    star = prop_assets["tree_star"]

    # =======================================================================
    # 0. f356 交接起点 (与 Act 1 f355 零跳变)
    # =======================================================================
    hat_loc, hat_rot = _hat_slide_values(rig)
    SIT = mk(Pelvis_loc=(0.0, -0.055, 0.0), Pelvis_rot=(-0.28, 0.0, 0.0),
             Leg_L_rot=(1.30, 0.0, -0.22), Leg_R_rot=(1.30, 0.0, 0.22),
             SantaHat_loc=hat_loc, SantaHat_rot=hat_rot)
    P0 = (-0.34, 0.44, Z)
    R0 = 0.28
    _key_pose(rig, 356, SIT, P0, R0)

    # 道具交接值 (只写 f356, 不动 f<=355)
    _key_obj(g1_base, 356, (0.00, 0.44, Z), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
    _key_obj(g1_lid, 356, (0.02, 0.44, 0.968), (0.18, -0.24, 0.12), (1.0, 1.0, 1.0))
    _key_obj(g1_bow, 356, scale=(1.0, 1.0, 1.0))
    _key_obj(card, 356, (0.00, 0.41, 0.915), (0.45, 0.0, 0.10))
    _key_obj(m4, 356, (-0.048, 0.468, 0.905), (0.0, 0.0, 0.0))
    _key_obj(globe, 356, (0.052, 0.468, 0.898), (0.0, 0.0, 0.0))
    _key_obj(g2, 356, (-0.86, 0.56, Z), (0.0, 0.0, 0.0))
    _key_obj(g3, 356, (-0.72, 0.76, Z), (0.0, 0.0, 0.0))
    _key_obj(star, 356, (0.34, 0.24, 0.852), (0.0, 0.0, 0.0))
    GS.set_gift3_bow_squash(prop_assets, 356, 1.0)
    GS.set_tree_lighting(prop_assets, 356, power=0.12, star_glow=0.35)
    GS.set_stardust(prop_assets, 356, 0.0)
    GS.set_title_reveal(prop_assets, 356, 0.0)
    GS.set_treasure_glow(prop_assets, 356, card_glow=0.45, m4_glow=1.1)

    # =======================================================================
    # 1. Shot 4 — 掀帽灵光一闪
    # =======================================================================
    # 帽子在 f356 姿态下的世界位置 (双手去够帽檐)
    _apply(rig, SIT, P0, R0)
    hat_w = rig.matrix_world @ rig.pose.bones["SantaHat"].head

    def hat_blend(w):
        return mk(SantaHat_loc=_lerp3(hat_loc, (0.0, 0.0, 0.0), w),
                  SantaHat_rot=_lerp3(hat_rot, (0.0, 0.0, 0.0), w))

    sit_arms = lambda rx, tz=0.0, **kw: merge(  # noqa: E731
        SIT, mk(Torso_rot=(tz, 0.0, 0.0),
                Arm_L_Upper_rot=(rx, 0.0, 0.0), Arm_R_Upper_rot=(rx, 0.0, 0.0)), kw)

    _key_pose(rig, 359, sit_arms(0.55, 0.04), P0, R0)
    _key_pose(rig, 363, sit_arms(1.05, 0.12), P0, R0)
    body366 = merge(SIT, mk(Torso_rot=(0.16, 0.0, 0.0)))
    aim366 = {s: (hat_w + Vector((0.0, 0.0, -0.030)), 1.20) for s in ("L", "R")}
    _key_pose(rig, 367, _aim_arms(rig, body366, P0, R0, aim366), P0, R0)
    _key_pose(rig, 371, _aim_arms(rig, body366, P0, R0, aim366), P0, R0)
    # f372 push_hat_up: 帽子被推回, 双手上送
    _key_pose(rig, 374, merge(sit_arms(1.25, 0.12), hat_blend(0.38)), P0, R0)
    _key_pose(rig, 378, merge(sit_arms(1.15, 0.08), hat_blend(0.86)), P0, R0)
    _key_pose(rig, 382, merge(sit_arms(0.80, 0.04), hat_blend(1.0)), P0, R0)
    _key_pose(rig, 384, merge(sit_arms(0.55, 0.0), hat_blend(1.0),
                              mk(SantaHat_rot=(0.0, 0.10, 0.0), Head_rot=(0.0, -0.10, 0.0),
                                 Pelvis_loc=(0.0, -0.049, 0.0))),
              P0, R0)
    # f384..f398 歪头看向左边角落的 Gift #2 / Gift #3
    # (坐姿灵光一闪段整体把 Pelvis 抬高 1.2cm, 保证后发辫/小手不碰桌)
    look = merge(SIT, hat_blend(1.0), mk(
        Pelvis_loc=(0.0, -0.043, 0.0),
        Head_rot=(0.06, -0.55, -0.10), Torso_rot=(0.06, 0.0, -0.12),
        Arm_L_Upper_rot=(0.45, 0.0, 0.10), Arm_R_Upper_rot=(0.45, 0.0, -0.10),
        HairCurl_L_rot=(0.10, 0.0, 0.10), HairCurl_R_rot=(0.10, 0.0, 0.10),
        HairBack_L_rot=(0.24, 0.0, 0.14), HairBack_R_rot=(0.20, 0.0, -0.12)))
    _key_pose(rig, 387, look, P0, 0.05)
    _key_pose(rig, 389, merge(look, mk(Head_rot=(0.12, -0.60, -0.12), Torso_rot=(0.10, 0.0, -0.14))),
              P0, -0.05)
    # f390 idea_ding!! 灵光一闪: 右手高举小指头, 头与卷发欢快一抖
    idea = merge(SIT, hat_blend(1.0), mk(
        Pelvis_loc=(0.0, -0.043, 0.0),
        Pelvis_scale=(1.05, 1.10, 1.05), Torso_rot=(-0.05, 0.0, 0.0),
        Head_rot=(-0.14, -0.20, 0.12),
        Arm_R_Upper_rot=(0.15, 0.0, -2.05), Arm_R_Lower_rot=(0.0, 0.0, -0.25),
        Hand_R_rot=(0.0, 0.0, -0.20),
        Arm_L_Upper_rot=(0.35, 0.0, 0.30), Arm_L_Lower_rot=(0.0, 0.0, 0.35),
        HairCurl_L_rot=(0.32, 0.0, 0.22), HairCurl_R_rot=(0.32, 0.0, -0.22),
        HairBack_L_rot=(0.30, 0.0, 0.18), HairBack_R_rot=(0.30, 0.0, -0.18)))
    _key_pose(rig, 390, idea, P0, -0.08)
    _key_pose(rig, 393, merge(idea, mk(Pelvis_scale=(1.0, 1.0, 1.0),
                                       Head_rot=(-0.08, -0.22, 0.08),
                                       HairCurl_L_rot=(0.12, 0.0, 0.10),
                                       HairCurl_R_rot=(0.12, 0.0, -0.10),
                                       HairBack_L_rot=(0.24, 0.0, 0.14),
                                       HairBack_R_rot=(0.24, 0.0, -0.14))),
              P0, -0.08)
    _key_pose(rig, 396, merge(idea, mk(Pelvis_scale=(1.03, 1.05, 1.03),
                                       Head_rot=(-0.12, -0.24, 0.10),
                                       HairCurl_L_rot=(0.24, 0.0, 0.16),
                                       HairCurl_R_rot=(0.24, 0.0, -0.16),
                                       HairBack_L_rot=(0.32, 0.0, 0.18),
                                       HairBack_R_rot=(0.32, 0.0, -0.18))),
              P0, -0.10)

    # f399..f415 活力弹起站稳 + 小碎步噔噔噔跑到 Gift #2 左侧
    # f397 半起半坐过渡 (保证双脚不穿桌)
    _key_pose(rig, 397, merge(stand(lift=-0.010, swing_l=0.65, swing_r=0.65, tlean=0.10,
                                    head=(0.0, -0.20, 0.0)),
                              mk(Leg_L_rot=(0.65, 0.0, -0.11), Leg_R_rot=(0.65, 0.0, 0.11),
                                 Arm_L_Upper_rot=(0.30, 0.0, 0.30), Arm_R_Upper_rot=(0.30, 0.0, -0.30))),
              P0, -0.15)
    # f398 过渡帧: 逐帧用 stand() 解算, 保证起身过程中鞋底不穿桌
    _key_pose(rig, 398, merge(stand(lift=-0.015, swing_l=0.32, swing_r=0.32, tlean=0.14,
                                    head=(-0.02, -0.10, 0.0)),
                              mk(Leg_L_rot=(0.32, 0.0, -0.05), Leg_R_rot=(0.32, 0.0, 0.05),
                                 Arm_L_Upper_rot=(0.10, 0.0, 0.20), Arm_R_Upper_rot=(0.10, 0.0, -0.20))),
              P0, -0.22)
    _key_pose(rig, 399, stand(lift=-0.020, tlean=0.18, head=(-0.05, 0.0, 0.0),
                              Arm_L_Upper_rot=(-0.45, 0.0, 0.10),
                              Arm_R_Upper_rot=(-0.45, 0.0, -0.10)), P0, -0.30)
    _key_pose(rig, 401, stand(lift=-0.028, tlean=0.22, head=(-0.02, 0.0, 0.0),
                              Arm_L_Upper_rot=(-0.70, 0.0, 0.12),
                              Arm_R_Upper_rot=(-0.70, 0.0, -0.12),
                              HairCurl_L_rot=(-0.15, 0.0, 0.0), HairCurl_R_rot=(-0.15, 0.0, 0.0)),
              (-0.34, 0.44, Z), -0.75)
    _key_pose(rig, 403, stand(sp=1.06, st=1.10, head=(-0.10, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.35, 0.0, 1.55), Arm_R_Upper_rot=(0.35, 0.0, -1.55),
                              Leg_L_rot=(0.35, 0.0, 0.0), Leg_R_rot=(-0.25, 0.0, 0.0),
                              Foot_L_rot=(-0.35, 0.0, 0.0), Foot_R_rot=(0.25, 0.0, 0.0),
                              HairCurl_L_rot=(0.30, 0.0, 0.10), HairCurl_R_rot=(0.30, 0.0, -0.10)),
              (-0.36, 0.43, Z + 0.060), -1.20)
    _key_pose(rig, 404, stand(lift=-0.016, tlean=0.10, head=(-0.04, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.20, 0.0, 0.75), Arm_R_Upper_rot=(0.20, 0.0, -0.75),
                              HairCurl_L_rot=(0.18, 0.0, 0.06), HairCurl_R_rot=(0.18, 0.0, -0.06)),
              (-0.40, 0.42, Z), -1.45)
    # 小碎步 (逐帧: 距离驱动步态)
    run_pts = [(404, -0.40, 0.42), (406, -0.58, 0.365), (408, -0.80, 0.335),
               (410, -0.99, 0.33), (412, -1.05, 0.40)]
    dist = 0.0
    prev = None
    for f in range(405, 413):
        x, y, tx, ty = _spline(run_pts, f)
        if prev is not None:
            dist += math.hypot(x - prev[0], y - prev[1])
        prev = (x, y)
        ph = 2.0 * math.pi * dist / 0.16
        sw = 0.42 * math.sin(ph)
        rotz = math.atan2(tx, -ty)
        _key_pose(rig, f, stand(lift=0.004 * math.cos(2 * ph), tlean=0.20, head=(-0.06, 0.0, 0.0),
                                swing_l=sw, swing_r=-sw,
                                Arm_L_Upper_rot=(0.55 * math.sin(ph + math.pi), 0.0, 0.20),
                                Arm_R_Upper_rot=(0.55 * math.sin(ph), 0.0, -0.20),
                                HairCurl_L_rot=(0.22 + 0.14 * math.sin(2 * ph), 0.0, 0.08),
                                HairCurl_R_rot=(0.22 - 0.14 * math.sin(2 * ph), 0.0, -0.08),
                                HairBack_L_rot=(0.20 + 0.12 * math.sin(2 * ph), 0.0, 0.06),
                                HairBack_R_rot=(0.20 - 0.12 * math.sin(2 * ph), 0.0, -0.06)),
                  (x, y, Z), rotz)
    # f412..f416 原地小跳转体 180° 面向 +X, 双手就位
    _key_pose(rig, 413, stand(lift=-0.022, tlean=0.15, head=(-0.02, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.30, 0.0, 0.45), Arm_R_Upper_rot=(0.30, 0.0, -0.45)),
              (-1.05, 0.44, Z), -0.90)
    _key_pose(rig, 414, stand(sp=1.05, st=1.08, tlean=0.10,
                              Arm_L_Upper_rot=(0.30, 0.0, 0.35), Arm_R_Upper_rot=(0.30, 0.0, -0.35),
                              Leg_L_rot=(0.30, 0.0, 0.0), Leg_R_rot=(-0.20, 0.0, 0.0),
                              Foot_L_rot=(-0.30, 0.0, 0.0), Foot_R_rot=(0.20, 0.0, 0.0),
                              HairCurl_L_rot=(0.30, 0.0, 0.20), HairCurl_R_rot=(0.30, 0.0, -0.20)),
              (-1.09, 0.50, Z + 0.050), 0.35)
    _key_pose(rig, 415, stand(lift=-0.014, tlean=0.18,
                              Arm_L_Upper_rot=(0.60, 0.0, 0.30), Arm_R_Upper_rot=(0.60, 0.0, -0.30)),
              (-1.075, 0.548, Z), 1.35)

    # =======================================================================
    # 2. f416..f470 推 Gift #2 (逐帧: 礼盒走弧线绕到 Gift #1 后方再就位)
    # =======================================================================
    PUSH_BODY = dict(lift=-0.008, d=0.022, tlean=0.24, head=(-0.16, 0.0, 0.0))
    PUSH_ARMS = mk(Arm_L_Upper_rot=(1.12, 0.0, 0.30), Arm_L_Lower_rot=(0.38, 0.0, 0.0),
                   Hand_L_rot=(0.22, 0.0, 0.0),
                   Arm_R_Upper_rot=(1.12, 0.0, -0.30), Arm_R_Lower_rot=(0.38, 0.0, 0.0),
                   Hand_R_rot=(0.22, 0.0, 0.0))
    # 实测推姿下双手的前伸量, 以保证双掌离盒面 1~5mm 且零穿模
    _apply(rig, merge(stand(**PUSH_BODY), PUSH_ARMS), (0.0, 0.0, 0.0), 0.0)
    hand_fwd = 0.0
    for nm in ("MYT_Hand_L", "MYT_Hand_R"):
        # 局部 -Y 为正前方: 手球最前点 = -min(y)
        hand_fwd = max(hand_fwd, float(-_world_verts(meshes[nm])[:, 1].min()))
    G2_HALF = FS.GIFT_2["size"][0] / 2.0

    # 礼盒路径: 先贴前 (y<=0.58, 避开 Gift#3) 再绕到 Gift#1 后方 (y>=0.66) 最后下压就位
    push_pts = [(410, -0.86, 0.56), (416, -0.86, 0.56), (421, -0.76, 0.562), (428, -0.62, 0.565),
                (436, -0.42, 0.60), (444, -0.20, 0.665), (452, 0.02, 0.70), (458, 0.16, 0.70),
                (464, 0.26, 0.60), (470, 0.28, 0.48), (476, 0.28, 0.48)]
    G2_TARGET = (0.28, 0.48, Z)
    dist = 0.0
    prev = None
    for f in range(416, 471):
        x, y, tx, ty = _spline(push_pts, f)
        if f >= 470:
            x, y, tx, ty = G2_TARGET[0], G2_TARGET[1], 0.0, -1.0
        n = math.hypot(tx, ty) or 1.0
        ux, uy = tx / n, ty / n
        if prev is not None:
            dist += math.hypot(x - prev[0], y - prev[1])
        prev = (x, y)
        # 盒沿推方向的支撑距离 (轴对齐盒, 含 0.4mm 缎带) + 4.5mm 间隙 + 手前伸量
        off = (G2_HALF + 0.0005) * (abs(ux) + abs(uy)) + 0.0045 + hand_fwd
        hx, hy = x - ux * off, y - uy * off
        rotz = math.atan2(ux, -uy)
        ph = 2.0 * math.pi * dist / 0.17
        sw = 0.36 * math.sin(ph)
        _key_pose(rig, f, merge(stand(lift=-0.008 + 0.004 * math.cos(2 * ph), d=0.022, tlean=0.24,
                                      head=(-0.16, 0.0, 0.0), swing_l=sw, swing_r=-sw),
                                PUSH_ARMS),
                  (hx, hy, Z), rotz)
        _key_obj(g2, f, (x, y, Z))
    sw_last = sw
    _key_obj(g2, 470, G2_TARGET)
    _key_obj(g2, 720, G2_TARGET)

    # f470..f476 喘气微笑, 转身去抱 Gift #3
    _key_pose(rig, 471, merge(stand(lift=-0.007, d=0.011, tlean=0.17, head=(-0.05, 0.0, 0.0),
                                    swing_l=sw_last * 0.5, swing_r=-sw_last * 0.5),
                              mk(Arm_L_Upper_rot=(1.05, 0.0, 0.28), Arm_R_Upper_rot=(1.05, 0.0, -0.28),
                                 Arm_L_Lower_rot=(0.20, 0.0, 0.0), Arm_R_Lower_rot=(0.20, 0.0, 0.0))),
              (0.248, 0.706, Z), -0.05)
    _key_pose(rig, 472, stand(lift=-0.006, tlean=0.10, head=(0.06, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.20, 0.0, 0.25), Arm_R_Upper_rot=(0.20, 0.0, -0.25),
                              HairCurl_L_rot=(0.14, 0.0, 0.05), HairCurl_R_rot=(0.14, 0.0, -0.05)),
              (0.238, 0.716, Z), -0.45)
    _key_pose(rig, 475, stand(tlean=0.12, head=(0.0, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.30, 0.0, 0.20), Arm_R_Upper_rot=(0.30, 0.0, -0.20)),
              (0.18, 0.73, Z), -1.55)

    # =======================================================================
    # 3. Shot 5 — 抱起 Gift #3, 叠到 Gift #2 上
    # =======================================================================
    carry_pts = [(475, 0.18, 0.73), (480, -0.10, 0.75), (484, -0.42, 0.76), (486, -0.545, 0.76)]
    dist = 0.0
    prev = None
    for f in range(476, 487):
        x, y, tx, ty = _spline(carry_pts, f)
        if prev is not None:
            dist += math.hypot(x - prev[0], y - prev[1])
        prev = (x, y)
        ph = 2.0 * math.pi * dist / 0.17
        sw = 0.40 * math.sin(ph)
        rotz = math.atan2(tx, -ty)
        if f < 486:
            rotz = _lerp(-1.55, -1.5708, (f - 475) / 11.0)
        _key_pose(rig, f, stand(lift=0.004 * math.cos(2 * ph), tlean=0.18, head=(-0.05, 0.0, 0.0),
                                swing_l=sw, swing_r=-sw,
                                Arm_L_Upper_rot=(0.50 * math.sin(ph + math.pi), 0.0, 0.20),
                                Arm_R_Upper_rot=(0.50 * math.sin(ph), 0.0, -0.20),
                                HairCurl_L_rot=(0.20 + 0.14 * math.sin(2 * ph), 0.0, 0.08),
                                HairCurl_R_rot=(0.20 - 0.14 * math.sin(2 * ph), 0.0, -0.08)),
                  (x, y, Z), rotz)

    # 抱盒姿势: Gift#3 的物体原点在盒底中心 -> 盒底 = rig 局部 (0, -0.160, 0.190),
    # 双手托在盒底近侧两角下方 1.8cm (手球半径 1.3cm, 贴合不穿)
    CARRY_OFF = Vector((0.0, -0.160, 0.190))
    CARRY_HANDS = (Vector((0.055, -0.092, 0.172)), Vector((-0.055, -0.092, 0.172)))
    CARRY_BODY = dict(tlean=0.10, head=(-0.06, 0.0, 0.0), shrug_up=0.020)
    # 手臂只需解算一次 (目标点在身体局部系, 与世界位姿无关)
    _apply(rig, stand(**CARRY_BODY), (0.0, 0.0, 0.0), 0.0)
    CARRY_ARMS = merge(_aim_arm(rig, "L", CARRY_HANDS[0], 1.30),
                       _aim_arm(rig, "R", CARRY_HANDS[1], 1.30))
    # f484..f488 弯腰抱起 (正对 -X 面向盒子, 盒身保持世界轴对齐)
    _key_pose(rig, 484, stand(lift=-0.012, tlean=0.26, head=(0.10, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.95, 0.0, 0.30), Arm_R_Upper_rot=(0.95, 0.0, -0.30)),
              (-0.51, 0.76, Z), -1.5708)
    grab_body = stand(lift=-0.030, tlean=0.15, head=(0.14, 0.0, 0.0))
    _apply(rig, grab_body, (-0.545, 0.76, Z), -1.5708)
    grab_targets = {}
    for side, sx in (("L", 1.0), ("R", -1.0)):
        # 双手贴在盒子近侧面外侧 1.4cm (手球半径 1.3cm, 刚好贴合不穿)
        lw = rig.matrix_world @ Vector((sx * 0.055, -0.067, 0.090))
        grab_targets[side] = (lw, 1.20)
    _key_pose(rig, 486, _aim_arms(rig, grab_body, (-0.545, 0.76, Z), -1.5708, grab_targets),
              (-0.545, 0.76, Z), -1.5708)
    # f486..f494 抱着盒子原地转身 180° (经由镜头方向)
    spin_loc = (-0.545, 0.76, Z)
    for f in range(487, 495):
        t = (f - 486) / 8.0
        rotz = _lerp(-1.5708, 1.5708, _smooth(t))
        ph = 2.0 * math.pi * (f - 486) / 6.0
        _key_pose(rig, f, merge(stand(lift=0.004 * math.cos(2 * ph), **CARRY_BODY),
                                CARRY_ARMS,
                                mk(HairCurl_L_rot=(0.20, 0.0, 0.25 * math.cos(ph)),
                                   HairCurl_R_rot=(0.20, 0.0, -0.25 * math.cos(ph)),
                                   HairBack_L_rot=(0.18, 0.0, 0.20 * math.cos(ph)),
                                   HairBack_R_rot=(0.18, 0.0, -0.20 * math.cos(ph)))),
                  spin_loc, rotz)
    # f494..f504 抱盒走向 Gift #2 后方
    walk_pts = [(494, -0.545, 0.76), (498, -0.22, 0.76), (502, 0.06, 0.76), (504, 0.16, 0.76)]
    dist = 0.0
    prev = None
    for f in range(495, 505):
        x, y, tx, ty = _spline(walk_pts, f)
        if prev is not None:
            dist += math.hypot(x - prev[0], y - prev[1])
        prev = (x, y)
        ph = 2.0 * math.pi * dist / 0.17
        sw = 0.34 * math.sin(ph)
        _key_pose(rig, f, merge(stand(lift=0.004 * math.cos(2 * ph), swing_l=sw, swing_r=-sw,
                                      **CARRY_BODY), CARRY_ARMS,
                                mk(HairCurl_L_rot=(0.16 + 0.12 * math.sin(2 * ph), 0.0, 0.06),
                                   HairCurl_R_rot=(0.16 - 0.12 * math.sin(2 * ph), 0.0, -0.06))),
                  (x, y, Z), 1.5708)
    # f504..f509 斜向走到 (0.28, 0.64) 同时转成面向 -Y, 盒子正对 Gift #2 上方
    for f in range(505, 510):
        t = (f - 504) / 5.0
        x = _lerp(0.16, 0.28, _smooth(t))
        y = _lerp(0.76, 0.64, _smooth(t))
        rotz = _lerp(1.5708, 0.0, _smooth(t))
        ph = 2.0 * math.pi * (f - 504) / 5.0
        sw = 0.26 * math.sin(ph)
        _key_pose(rig, f, merge(stand(lift=0.003 * math.cos(2 * ph), swing_l=sw, swing_r=-sw,
                                      **CARRY_BODY), CARRY_ARMS),
                  (x, y, Z), rotz)
    # f510..f518 举起并抛物线落位到 Gift #2 正上方 (盒位显式给出, 双手逐帧瞄准盒底近角)
    PLACE = (0.28, 0.48, Z + 0.140)
    _key_pose(rig, 510, merge(stand(**CARRY_BODY), CARRY_ARMS), (0.28, 0.64, Z), 0.0)
    carry_start = Vector((0.28, 0.64, Z)) + CARRY_OFF
    place_pos = {}
    for f in range(512, 519):
        t = (f - 512) / 6.0
        pos = carry_start.lerp(Vector(PLACE), _smooth(t)) + Vector((0.0, 0.0, 0.030 * math.sin(math.pi * t)))
        place_pos[f] = pos
        _key_obj(g3, f, tuple(pos), (0.0, 0.0, 0.0))
        body = stand(lift=_lerp(0.0, -0.010, t) + 0.014 * math.sin(math.pi * t),
                     tlean=0.06, head=(0.0, 0.0, 0.0), shrug_up=0.020)
        _apply(rig, body, (0.28, 0.64, Z), 0.0)
        aims = {}
        for side, sx in (("L", 1.0), ("R", -1.0)):
            # 双手托盒底近角; 盒子下落时手自动上移到近侧面 (不低于 Gift#2 顶面 +2cm)
            aim_z = max(pos.z - 0.018, Z + 0.140 + 0.020)
            aims[side] = (Vector((pos.x + sx * 0.055, pos.y + 0.094, aim_z)), 1.30)
        _key_pose(rig, f, _aim_arms(rig, body, (0.28, 0.64, Z), 0.0, aims), (0.28, 0.64, Z), 0.0)
    _key_obj(g3, 518, PLACE, (0.0, 0.0, 0.0))
    _key_obj(g3, 720, PLACE, (0.0, 0.0, 0.0))

    # =======================================================================
    # 4. f519..f550 跳上 Gift #1 -> 桌前拿顶星 -> 跳回 -> 跃上 Gift #3 顶
    # =======================================================================
    LID_FLAT = (0.0, 0.44, 0.955)
    LID_TOP = 0.986
    _key_obj(g1_lid, 523, (0.02, 0.44, 0.968), (0.18, -0.24, 0.12), (1.0, 1.0, 1.0))
    _key_obj(g1_lid, 526, LID_FLAT, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
    _key_obj(g1_bow, 519, scale=(1.0, 1.0, 1.0))
    _key_obj(g1_bow, 522, scale=(1.25, 1.25, 0.10))
    _key_obj(g1_bow, 527, scale=(1.25, 1.25, 0.10))
    _key_obj(g1_bow, 530, scale=(1.0, 1.0, 1.0))     # 离开盒盖后蝴蝶结回弹
    _key_obj(g1_bow, 720, scale=(1.0, 1.0, 1.0))

    hop = dict(sp=1.05, st=1.08, head=(-0.06, 0.0, 0.0),
               Arm_L_Upper_rot=(0.30, 0.0, 0.95), Arm_R_Upper_rot=(0.30, 0.0, -0.95),
               Leg_L_rot=(0.35, 0.0, 0.0), Leg_R_rot=(-0.20, 0.0, 0.0),
               Foot_L_rot=(-0.35, 0.0, 0.0), Foot_R_rot=(0.20, 0.0, 0.0),
               HairCurl_L_rot=(0.30, 0.0, 0.12), HairCurl_R_rot=(0.30, 0.0, -0.12),
               HairBack_L_rot=(0.26, 0.0, 0.10), HairBack_R_rot=(0.26, 0.0, -0.10))
    land = dict(lift=-0.016, tlean=0.10, head=(0.02, 0.0, 0.0),
                Arm_L_Upper_rot=(0.20, 0.0, 0.35), Arm_R_Upper_rot=(0.20, 0.0, -0.35),
                HairCurl_L_rot=(0.16, 0.0, 0.06), HairCurl_R_rot=(0.16, 0.0, -0.06))

    # f519..f526 跳上 Gift #1 盖 (把鼓着的盒盖踩平)
    _key_pose(rig, 519, stand(lift=-0.024, tlean=0.08), (0.28, 0.685, Z), 0.0)
    _key_pose(rig, 520, stand(**hop), (0.21, 0.69, Z + 0.160), -0.35)
    _key_pose(rig, 521, stand(**hop), (0.14, 0.62, Z + 0.240), -0.75)
    _key_pose(rig, 522, stand(**hop), (0.06, 0.52, Z + 0.250), -1.00)
    _key_pose(rig, 523, stand(**land), (0.02, 0.44, 1.038), -1.10)
    _key_pose(rig, 524, stand(lift=-0.018, tlean=0.12), (0.02, 0.44, 1.021), -1.10)
    _key_pose(rig, 525, stand(lift=-0.020, tlean=0.13), (0.02, 0.44, 1.000), -1.10)
    _key_pose(rig, 526, stand(lift=-0.022, tlean=0.14), (0.02, 0.44, LID_TOP), -1.10)
    # f526..f531 跳到桌前, 蹲下抓起发光的顶星
    _key_pose(rig, 529, stand(**hop), (0.17, 0.25, Z + 0.130), -2.40)
    STAR_PICK = (0.34, 0.16, Z)
    pick_body = stand(lift=-0.040, tlean=0.35, head=(0.16, 0.0, 0.0))
    _apply(rig, pick_body, STAR_PICK, math.pi)
    star_w0 = Vector(FS.DESK_TREE["star_start_pos"])
    pick_aim = {"R": (star_w0, 1.20)}
    _key_pose(rig, 531, _aim_arms(rig, pick_body, STAR_PICK, math.pi, pick_aim), STAR_PICK, math.pi)
    # f532..f541 举着顶星跳回 Gift #1 盖
    hold_star = mk(Arm_R_Upper_rot=(1.20, 0.0, -0.45), Arm_R_Lower_rot=(0.15, 0.0, 0.0),
                   Hand_R_rot=(0.10, 0.0, 0.0))
    _key_pose(rig, 533, merge(stand(lift=-0.010, tlean=0.10, head=(-0.04, 0.0, 0.0)), hold_star),
              STAR_PICK, math.pi)
    _key_pose(rig, 535, merge(stand(sp=1.05, st=1.08, head=(-0.06, 0.0, 0.0),
                                    Leg_L_rot=(0.35, 0.0, 0.0), Leg_R_rot=(-0.20, 0.0, 0.0),
                                    Foot_L_rot=(-0.35, 0.0, 0.0), Foot_R_rot=(0.20, 0.0, 0.0),
                                    Arm_L_Upper_rot=(0.30, 0.0, 0.95)), hold_star),
              (0.28, 0.20, Z + 0.160), 2.70)
    _key_pose(rig, 537, merge(stand(sp=1.05, st=1.08, head=(-0.06, 0.0, 0.0),
                                    Leg_L_rot=(0.35, 0.0, 0.0), Leg_R_rot=(-0.20, 0.0, 0.0),
                                    Foot_L_rot=(-0.35, 0.0, 0.0), Foot_R_rot=(0.20, 0.0, 0.0),
                                    Arm_L_Upper_rot=(0.30, 0.0, 0.95)), hold_star),
              (0.16, 0.30, Z + 0.240), 2.25)
    _key_pose(rig, 539, merge(stand(sp=1.04, st=1.06, head=(-0.04, 0.0, 0.0),
                                    Leg_L_rot=(0.25, 0.0, 0.0), Leg_R_rot=(-0.15, 0.0, 0.0),
                                    Foot_L_rot=(-0.25, 0.0, 0.0), Foot_R_rot=(0.15, 0.0, 0.0),
                                    Arm_L_Upper_rot=(0.25, 0.0, 0.60)), hold_star),
              (0.06, 0.40, Z + 0.210), 1.95)
    _key_pose(rig, 541, merge(stand(lift=-0.016, tlean=0.10, head=(0.0, 0.0, 0.0),
                                    Arm_L_Upper_rot=(0.20, 0.0, 0.35)), hold_star),
              (0.02, 0.44, LID_TOP), 1.75)
    _key_pose(rig, 542, merge(stand(lift=-0.024, tlean=0.14, head=(0.0, 0.0, 0.0),
                                    Arm_L_Upper_rot=(0.25, 0.0, 0.30)), hold_star),
              (0.02, 0.44, LID_TOP), 1.65)
    # f542..f548 一跃跳上 Gift #3 顶 (蝴蝶结同步压扁)
    GS.set_gift3_bow_squash(prop_assets, 542, 1.0)
    _key_pose(rig, 545, merge(stand(sp=1.06, st=1.10, head=(-0.08, 0.0, 0.0),
                                    Leg_L_rot=(0.40, 0.0, 0.0), Leg_R_rot=(-0.25, 0.0, 0.0),
                                    Foot_L_rot=(-0.40, 0.0, 0.0), Foot_R_rot=(0.25, 0.0, 0.0),
                                    Arm_L_Upper_rot=(0.30, 0.0, 1.10)), hold_star),
              (0.15, 0.46, G3_TOP + 0.115), 1.60)
    _key_pose(rig, 548, merge(stand(lift=-0.018, tlean=0.10, head=(0.02, 0.0, 0.0),
                                    Arm_L_Upper_rot=(0.20, 0.0, 0.40)), hold_star),
              (0.28, 0.48, G3_TOP), 1.5708)
    GS.set_gift3_bow_squash(prop_assets, 548, 0.02)
    _key_pose(rig, 550, merge(stand(lift=-0.006, tlean=0.06, head=(-0.04, 0.0, 0.0),
                                    Arm_L_Upper_rot=(0.15, 0.0, 0.25)), hold_star),
              (0.28, 0.48, G3_TOP), 1.5708)

    # =======================================================================
    # 5. f551..f571 踮脚拉伸上举, f568 放星微顿
    # =======================================================================
    REACH_LOC = (0.352, 0.50, G3_TOP)
    REACH_BODY = dict(lift=0.040, d=0.075, tiptoe=38.0, sp=1.8, st=2.2, tlean=0.32,
                      head=(-0.30, 0.0, 0.0), shrug_up=0.022, shrug_out=0.008)
    TOUCH = Vector(FS.DESK_TREE["star_touch_point"])
    MOUNT = Vector(FS.DESK_TREE["star_mount_pos"])
    reach_body = stand(**REACH_BODY)
    _key_pose(rig, 554, merge(stand(lift=0.010, d=0.020, tlean=0.12, head=(-0.12, 0.0, 0.0),
                                    shrug_up=0.010), hold_star),
              (0.31, 0.49, G3_TOP), 1.5708)
    _key_pose(rig, 558, merge(stand(lift=0.024, d=0.045, tiptoe=0.0, sp=1.35, st=1.55, tlean=0.22,
                                    head=(-0.22, 0.0, 0.0), shrug_up=0.018, shrug_out=0.006),
                              hold_star),
              (0.335, 0.495, G3_TOP), 1.5708)
    _key_pose(rig, 562, merge(stand(lift=0.036, d=0.066, tiptoe=38.0, sp=1.70, st=2.00, tlean=0.30,
                                    head=(-0.28, 0.0, 0.0), shrug_up=0.022, shrug_out=0.008,
                                    Arm_L_Upper_rot=(0.20, 0.0, 1.70)), hold_star),
              (0.348, 0.50, G3_TOP), 1.5708)
    # f566..f571 完全伸展: 右手精确伸向 star_touch_point
    _apply(rig, reach_body, REACH_LOC, 1.5708)
    l_up = rig.matrix_world @ rig.pose.bones["Arm_L_Upper"].head
    reach_pose = _aim_arms(rig, reach_body, REACH_LOC, 1.5708,
                           {"R": (TOUCH, 1.30),
                            "L": (l_up + Vector((0.03, 0.06, 0.09)), 1.0)})
    for f in (566, 568, 571):
        _key_pose(rig, f, reach_pose, REACH_LOC, 1.5708)

    # =======================================================================
    # 6. f572 叮!! 奇迹大爆发 + 开心小跳
    # =======================================================================
    joy = dict(head=(-0.16, 0.0, 0.0), sp=1.04, st=1.06,
               Arm_L_Upper_rot=(0.25, 0.0, 1.95), Arm_R_Upper_rot=(0.25, 0.0, -1.95),
               Arm_L_Lower_rot=(0.0, 0.0, 0.25), Arm_R_Lower_rot=(0.0, 0.0, -0.25),
               HairCurl_L_rot=(0.30, 0.0, 0.20), HairCurl_R_rot=(0.30, 0.0, -0.20),
               HairBack_L_rot=(0.26, 0.0, 0.16), HairBack_R_rot=(0.26, 0.0, -0.16))
    JOY_LOC = (0.30, 0.48, G3_TOP)
    _key_pose(rig, 572, stand(lift=-0.020, tlean=0.06, **{k: v for k, v in joy.items()
                                                          if k not in ("sp", "st")}),
              (0.34, 0.495, G3_TOP), 1.5708)
    _key_pose(rig, 575, stand(**joy), (0.32, 0.49, G3_TOP + 0.062), 1.20)
    _key_pose(rig, 578, stand(lift=-0.018, tlean=0.08, head=(-0.10, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.25, 0.0, 1.70), Arm_R_Upper_rot=(0.25, 0.0, -1.70),
                              HairCurl_L_rot=(0.14, 0.0, 0.08), HairCurl_R_rot=(0.14, 0.0, -0.08)),
              JOY_LOC, 0.80)
    _key_pose(rig, 581, stand(**joy), (JOY_LOC[0], JOY_LOC[1], JOY_LOC[2] + 0.045), 0.45)
    _key_pose(rig, 584, stand(lift=-0.014, tlean=0.06, head=(-0.10, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.25, 0.0, 1.75), Arm_R_Upper_rot=(0.25, 0.0, -1.75)),
              JOY_LOC, 0.20)
    _key_pose(rig, 587, stand(**joy), (JOY_LOC[0], JOY_LOC[1], JOY_LOC[2] + 0.028), 0.05)
    _key_pose(rig, 590, stand(lift=-0.010, tlean=0.04, head=(-0.08, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.20, 0.0, 1.40), Arm_R_Upper_rot=(0.20, 0.0, -1.40)),
              JOY_LOC, 0.0)

    # =======================================================================
    # 7. Shot 6 — 贺岁收尾: 转身正对镜头, 双手交替热情招手
    # =======================================================================
    FIN_LOC = (0.28, 0.48, G3_TOP)
    FIN_ROT = -0.10
    _key_pose(rig, 596, stand(head=(-0.06, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.20, 0.0, 0.90), Arm_R_Upper_rot=(0.20, 0.0, -0.90)),
              (0.29, 0.48, G3_TOP), -0.20)
    _key_pose(rig, 604, stand(head=(-0.04, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.10, 0.0, 0.35), Arm_R_Upper_rot=(0.10, 0.0, -0.35)),
              FIN_LOC, FIN_ROT)
    _key_pose(rig, 610, stand(lift=-0.012, tlean=0.04, head=(0.04, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.15, 0.0, 0.50), Arm_R_Upper_rot=(0.15, 0.0, -0.50)),
              FIN_LOC, FIN_ROT)
    # f625..f715 规律招手 (左右手交替) + 轻快点头 + 卷发摇摆
    for f in range(625, 716, 5):
        k = (f - 625) // 5
        ph = k * math.pi / 2.0
        wr = math.sin(ph)
        wl = -wr
        nod = 0.07 * math.cos(ph * 2.0)
        bob = 0.006 * math.cos(ph * 2.0)
        wave_r = -2.15 - 0.30 * wr
        wave_l = 2.15 + 0.30 * wl
        _key_pose(rig, f, stand(lift=-0.004 + bob, tlean=0.03, head=(-0.04 + nod, 0.06 * wr, 0.05 * wr),
                                Arm_R_Upper_rot=(0.18, 0.0, wave_r),
                                Arm_R_Lower_rot=(0.0, 0.0, -0.35 - 0.35 * wr),
                                Hand_R_rot=(0.0, 0.0, -0.25 * wr),
                                Arm_L_Upper_rot=(0.18, 0.0, wave_l),
                                Arm_L_Lower_rot=(0.0, 0.0, 0.35 + 0.35 * wl),
                                Hand_L_rot=(0.0, 0.0, 0.25 * wl),
                                HairCurl_L_rot=(0.14 + 0.12 * wl, 0.0, 0.12 * wl),
                                HairCurl_R_rot=(0.14 + 0.12 * wr, 0.0, 0.12 * wr),
                                HairBack_L_rot=(0.12 + 0.10 * wl, 0.0, 0.10 * wl),
                                HairBack_R_rot=(0.12 + 0.10 * wr, 0.0, 0.10 * wr)),
                  FIN_LOC, FIN_ROT)
    _key_pose(rig, 720, stand(head=(-0.04, 0.0, 0.0),
                              Arm_L_Upper_rot=(0.18, 0.0, 2.15), Arm_R_Upper_rot=(0.18, 0.0, -2.15),
                              Arm_L_Lower_rot=(0.0, 0.0, 0.35), Arm_R_Lower_rot=(0.0, 0.0, -0.35)),
              FIN_LOC, FIN_ROT)

    # =======================================================================
    # 8. 表情 / 眨眼 / 发卡高光
    # =======================================================================
    E = MM.set_maiyatang_expression
    E(char_assets, 356, 2, 0.0, 0.2)
    E(char_assets, 374, 2, 0.0, 0.2)
    E(char_assets, 378, 0, 0.0, 0.2)
    E(char_assets, 381, 0, 1.0, 0.2)
    E(char_assets, 384, 0, 0.0, 0.2)
    E(char_assets, 389, 0, 0.0, 0.2)
    E(char_assets, 390, 3, 0.0, 2.4)     # DING! 灵光一闪
    E(char_assets, 392, 3, 0.0, 3.0)
    E(char_assets, 396, 3, 0.0, 2.0)
    E(char_assets, 404, 3, 0.0, 1.2)
    E(char_assets, 413, 3, 0.0, 0.7)
    E(char_assets, 416, 1, 0.0, 0.6)     # 鼓腮使劲推箱
    E(char_assets, 436, 1, 0.0, 0.40)
    E(char_assets, 464, 1, 0.0, 0.35)
    E(char_assets, 468, 0, 0.0, 0.30)    # 到位喘气微笑
    E(char_assets, 472, 0, 1.0, 0.30)
    E(char_assets, 475, 0, 0.0, 0.30)
    E(char_assets, 484, 0, 0.0, 0.35)
    E(char_assets, 486, 1, 0.0, 0.40)
    E(char_assets, 494, 0, 0.0, 0.45)
    E(char_assets, 508, 0, 0.0, 0.50)
    E(char_assets, 512, 1, 0.0, 0.50)
    E(char_assets, 519, 0, 0.0, 0.55)
    E(char_assets, 528, 0, 0.0, 0.60)
    E(char_assets, 531, 0, 0.0, 0.90)    # 抓起发光的顶星
    E(char_assets, 545, 0, 0.0, 0.90)
    E(char_assets, 552, 0, 0.0, 0.95)
    E(char_assets, 566, 1, 0.0, 1.00)    # 屏息凝神
    E(char_assets, 571, 1, 0.0, 1.00)
    E(char_assets, 572, 4, 0.0, 2.0)     # 叮!! 星星眼
    E(char_assets, 600, 4, 0.0, 1.7)
    E(char_assets, 676, 4, 0.0, 1.5)
    E(char_assets, 679, 4, 1.0, 1.5)     # f680 可爱眨眼
    E(char_assets, 683, 4, 0.0, 1.5)
    E(char_assets, 720, 4, 0.0, 1.5)

    # =======================================================================
    # 9. 逐帧道具跟随 (Gift #3 抱持 / 顶星托举) — 在角色关键帧写完后求值
    # =======================================================================
    # --- Gift #3: f485 静止 -> f486..f511 跟随双手 (盒身始终世界轴对齐, 吊牌朝向镜头)
    #     -> f512..f518 显式抛物线落位 ---
    _key_obj(g3, 485, (-0.72, 0.76, Z), (0.0, 0.0, 0.0))
    g3_carry = {}
    for f in range(486, 512):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        rotz = rig.rotation_euler.z
        R = Matrix.Rotation(rotz, 3, "Z")
        mid = (_hand_tip(rig, "L") + _hand_tip(rig, "R")) * 0.5
        g3_carry[f] = (mid, R, rotz)
    scene.frame_set(493)
    bpy.context.view_layer.update()
    ref_mid = (_hand_tip(rig, "L") + _hand_tip(rig, "R")) * 0.5
    ref_R = Matrix.Rotation(rig.rotation_euler.z, 3, "Z")
    ref_box = rig.location.copy() + ref_R @ CARRY_OFF
    carry_delta = ref_R.inverted() @ (ref_box - ref_mid)
    G3_START = Vector((-0.72, 0.76, Z))
    G3_HALF = FS.GIFT_3["size"][0] / 2.0
    for f in range(486, 512):
        mid, R, rotz = g3_carry[f]
        # 盒身不随身体转向: 斜向时盒角会靠近身体, 按支撑函数额外外推保证零穿模
        c = abs(math.cos(rotz)) + abs(math.sin(rotz))
        extra = max(0.0, G3_HALF * c - G3_HALF + 0.004)
        pos = mid + R @ (carry_delta + Vector((0.0, -extra, 0.0)))
        w_in = _smooth((f - 485) / 3.0)
        p = G3_START.lerp(pos, w_in)
        _key_obj(g3, f, tuple(p), (0.0, 0.0, 0.0))

    # --- Prop_TreeStar: f528 静止 -> f529..f568 跟随右手 -> f568 精确落位树顶 ---
    _key_obj(star, 528, tuple(FS.DESK_TREE["star_start_pos"]))
    scene.frame_set(568)
    bpy.context.view_layer.update()
    R568 = Matrix.Rotation(rig.rotation_euler.z, 3, "Z")
    star_delta = R568.inverted() @ (MOUNT - _hand_tip(rig, "R"))
    for f in range(529, 569):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        R = Matrix.Rotation(rig.rotation_euler.z, 3, "Z")
        pos = _hand_tip(rig, "R") + R @ star_delta
        w = _smooth((f - 528) / 4.0)
        p = Vector(FS.DESK_TREE["star_start_pos"]).lerp(pos, w)
        _key_obj(star, f, tuple(p))
    _key_obj(star, 568, tuple(MOUNT))
    _key_obj(star, 720, tuple(MOUNT))

    # =======================================================================
    # 10. 灯光 / 星尘 / 标题 / 宝物辉光
    # =======================================================================
    GS.set_tree_lighting(prop_assets, 571, power=0.14, star_glow=0.5)
    GS.set_tree_lighting(prop_assets, 572, power=2.0, star_glow=6.0)
    GS.set_tree_lighting(prop_assets, 584, power=1.65, star_glow=4.2)
    GS.set_tree_lighting(prop_assets, 720, power=1.65, star_glow=4.2)

    GS.set_stardust(prop_assets, 571, 0.0)
    GS.set_stardust(prop_assets, 576, 0.65)
    GS.set_stardust(prop_assets, 615, 1.0)
    GS.set_stardust(prop_assets, 720, 1.0)

    GS.set_title_reveal(prop_assets, 609, 0.0)
    GS.set_title_reveal(prop_assets, 610, 0.05)
    GS.set_title_reveal(prop_assets, 635, 0.72)
    GS.set_title_reveal(prop_assets, 655, 1.0)
    GS.set_title_reveal(prop_assets, 720, 1.0)

    GS.set_treasure_glow(prop_assets, 589, card_glow=0.45, m4_glow=1.1)
    GS.set_treasure_glow(prop_assets, 602, card_glow=1.4, m4_glow=2.2)
    GS.set_treasure_glow(prop_assets, 720, card_glow=1.4, m4_glow=2.2)

    # =======================================================================
    # 11. 魔法开箱展示 (f592..f720)
    # =======================================================================
    # 盒盖优雅弹落/滑到 Gift #1 后方桌面
    _key_obj(g1_lid, 590, LID_FLAT, (0.0, 0.0, 0.0))
    _key_obj(g1_lid, 594, (0.0, 0.53, 1.030), (0.62, 0.0, 0.06))
    _key_obj(g1_lid, 598, (0.0, 0.64, Z), (0.35, 0.0, 0.0))
    _key_obj(g1_lid, 720, (0.0, 0.64, Z), (0.35, 0.0, 0.0))
    # RESET CARD 从盒内升起, 正面面向镜头并缓慢轻摆
    _key_obj(card, 594, (0.00, 0.41, 0.915), (0.45, 0.0, 0.10))
    _key_obj(card, 598, (0.00, 0.43, 1.060), (1.15, 0.0, 0.05))
    _key_obj(card, 602, tuple(FS.RESET_CARD["finale_pos"]), (1.57, 0.0, 0.0))
    for f, rz in ((628, 0.24), (656, -0.24), (684, 0.24), (712, -0.18), (720, -0.10)):
        _key_obj(card, f, (0.00, 0.44, 1.160 + 0.008 * math.sin(f * 0.2)), (1.57, 0.0, rz))
    # M4 水晶核升起并缓慢自转
    _key_obj(m4, 596, (-0.048, 0.468, 0.905), (0.0, 0.0, 0.0))
    _key_obj(m4, 604, tuple(FS.M4_CORE["finale_pos"]), (0.0, 0.0, 0.0))
    for f in (640, 680, 720):
        _key_obj(m4, f, (-0.14, 0.34, 1.080 + 0.006 * math.sin(f * 0.15)),
                 (0.0, 0.0, 2.0 * math.pi * (f - 604) / 58.0))
    # 迷你水晶球轻巧滚出到桌面右前
    _key_obj(globe, 596, (0.052, 0.468, 0.898), (0.0, 0.0, 0.0))
    _key_obj(globe, 601, (0.105, 0.36, 0.990), (0.0, 0.0, 0.0))
    _key_obj(globe, 606, tuple(FS.MINI_GLOBE["finale_pos"]), (0.0, 0.0, 0.0))
    _key_obj(globe, 720, tuple(FS.MINI_GLOBE["finale_pos"]), (0.0, 0.0, 0.0))

    # =======================================================================
    # 12. 关键帧手柄整饰 (只动 frame >= 356 的关键帧点, 绝不触碰 Act 1)
    # =======================================================================
    _polish(rig)
    for ob in (g1_base, g1_lid, g1_bow, g2, g3, g3_bow, card, m4, globe, star,
               prop_assets["tree_stardust"], prop_assets["title_group"],
               prop_assets["star_light"]):
        _polish(ob)
    for coll in (bpy.data.materials, bpy.data.node_groups, bpy.data.lights):
        for idb in coll:
            _polish(idb)

    scene.frame_set(356)
    bpy.context.view_layer.update()
    return {
        "frame_range": (F_START, F_END),
        "keyframes": F_END - F_START + 1,
        "gift2_target": G2_TARGET,
        "gift3_place": PLACE,
        "star_mount": tuple(MOUNT),
        "star_touch": tuple(TOUCH),
        "reach_loc": REACH_LOC,
        "lid_flat": LID_FLAT,
        "hand_fwd_push": hand_fwd,
    }


def _polish(id_data):
    """把 frame >= 356 的关键帧点统一成 BEZIER + AUTO_CLAMPED (防过冲穿模)."""
    skip = ("expr_mode", "hide_render", "hide_viewport")
    for fc in _iter_fcurves(id_data):
        if any(s in fc.data_path for s in skip):
            continue
        touched = False
        for kp in fc.keyframe_points:
            if kp.co.x >= F_START - 0.5:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = "AUTO_CLAMPED"
                kp.handle_right_type = "AUTO_CLAMPED"
                touched = True
        if touched:
            fc.update()


# ============================================================================
#  纯 CPU 自测 (不渲染任何图片)
# ============================================================================
def _snapshot_keys():
    out = set()
    for coll in (bpy.data.objects, bpy.data.materials, bpy.data.node_groups, bpy.data.lights):
        for idb in coll:
            for fc in _iter_fcurves(idb):
                for kp in fc.keyframe_points:
                    out.add((idb.name, fc.data_path, fc.array_index, round(kp.co.x, 3)))
    return out


def _selftest():
    scene = bpy.context.scene
    char_assets = MM.build_maiyatang(scene)
    prop_assets = GS.build_gifts_and_stage(scene)
    rig = char_assets["rig"]
    meshes = char_assets["meshes"]
    results = []

    def check(name, ok, info=""):
        results.append((name, bool(ok), str(info)))
        print("[%s] %-46s %s" % ("PASS" if ok else "FAIL", name, info))

    act1 = False
    try:
        import acting_act1
        acting_act1.animate_act1(scene, char_assets, prop_assets)
        act1 = True
        print("[ACT2 SELFTEST] acting_act1 已串联")
    except Exception as exc:                                   # noqa: BLE001
        print("[ACT2 SELFTEST] 未串联 acting_act1 (%s), 单独验证 animate_act2" % exc)

    before = _snapshot_keys()
    info = animate_act2(scene, char_assets, prop_assets)
    after = _snapshot_keys()
    new_keys = after - before

    # 1) 所有新写入的关键帧必须严格落在 [356, 720]
    frames = sorted({k[3] for k in new_keys})
    check("01_keyframes_in_356_720", bool(frames) and frames[0] >= 356 and frames[-1] <= 720,
          "new=%d  frames=[%s..%s]" % (len(new_keys), frames[0] if frames else "-",
                                       frames[-1] if frames else "-"))
    # 2) 无 NaN / Inf
    bad = 0
    for coll in (bpy.data.objects, bpy.data.materials, bpy.data.node_groups, bpy.data.lights):
        for idb in coll:
            for fc in _iter_fcurves(idb):
                for kp in fc.keyframe_points:
                    if not (np.isfinite(kp.co.x) and np.isfinite(kp.co.y)):
                        bad += 1
    check("02_no_nan_inf", bad == 0, "bad=%d" % bad)

    def eval_at(f):
        scene.frame_set(f)
        bpy.context.view_layer.update()

    def foot_min():
        return min(float(_world_verts(meshes["MYT_Foot_L"])[:, 2].min()),
                   float(_world_verts(meshes["MYT_Foot_R"])[:, 2].min()))

    def all_min():
        return min(float(_world_verts(o)[:, 2].min()) for o in meshes.values())

    # 3) f470 Gift#2 / f518 Gift#3 精确到位
    eval_at(470)
    p = prop_assets["gift2"].location
    check("03_f470_gift2_target", max(abs(p.x - 0.28), abs(p.y - 0.48), abs(p.z - 0.820)) < 1e-4,
          "gift2=(%.4f %.4f %.4f)" % (p.x, p.y, p.z))
    eval_at(518)
    p = prop_assets["gift3"].location
    check("04_f518_gift3_stacked", max(abs(p.x - 0.28), abs(p.y - 0.48), abs(p.z - 0.960)) < 1e-4,
          "gift3=(%.4f %.4f %.4f)" % (p.x, p.y, p.z))

    # 4) f568 顶星落位 + 持有星星的手 <= 0.035m
    eval_at(568)
    star = prop_assets["tree_star"]
    p = star.location
    mount = FS.DESK_TREE["star_mount_pos"]
    touch = Vector(FS.DESK_TREE["star_touch_point"])
    d_star = max(abs(p.x - mount[0]), abs(p.y - mount[1]), abs(p.z - mount[2]))
    tip_r = _hand_tip(rig, "R")
    tip_l = _hand_tip(rig, "L")
    d_tip = min((tip_r - touch).length, (tip_l - touch).length)
    hv = np.vstack([_world_verts(meshes["MYT_Hand_R"]), _world_verts(meshes["MYT_Hand_L"])])
    d_mesh = float(np.min(np.linalg.norm(hv - np.array(tuple(touch)), axis=1)))
    check("05_f568_star_on_mount", d_star < 1e-4, "star=(%.4f %.4f %.4f)" % (p.x, p.y, p.z))
    check("06_f568_hand_reaches_touch", d_tip <= 0.035 and d_mesh <= 0.035,
          "tip=%.4f mesh=%.4f" % (d_tip, d_mesh))

    # 5) 鞋底零穿模
    worst_g3 = 9.0
    worst_desk = 9.0
    for f in range(550, 721):
        eval_at(f)
        worst_g3 = min(worst_g3, foot_min())
    for f in range(356, 541):
        eval_at(f)
        worst_desk = min(worst_desk, foot_min())
    check("07_f550_720_sole_on_gift3", worst_g3 >= 1.085, "min_sole_z=%.4f" % worst_g3)
    check("08_f356_540_sole_on_desk", worst_desk >= 0.815, "min_sole_z=%.4f" % worst_desk)

    # 6) f655..f720 RESET CARD 在 finale_pos 附近 + 标题已显形
    ok_card = True
    ok_title = True
    fin = Vector(FS.RESET_CARD["finale_pos"])
    for f in range(655, 721, 5):
        eval_at(f)
        if (prop_assets["reset_card"].location - fin).length > 0.05:
            ok_card = False
        for ob in prop_assets["title_objects"]:
            if ob.hide_render:
                ok_title = False
    check("09_f655_720_reset_card_finale", ok_card,
          "card=(%.3f %.3f %.3f)" % tuple(prop_assets["reset_card"].location))
    check("10_f655_720_title_visible", ok_title)

    # 附加审计 (不计入断言): 全角色网格最低点 / 关键节拍状态
    beats = {}
    for name, f in (("push_hat_up", 372), ("idea_ding", 390), ("hop_up_ready", 404),
                    ("push_gift2_start", 416), ("push_gift2_done", 470),
                    ("stack_gift3_start", 480), ("stack_gift3_done", 518),
                    ("climb_with_star_done", 550), ("star_touch_freeze", 568),
                    ("star_ignite_burst", 572), ("finale_card_float", 602),
                    ("title_fully_lit", 655), ("finale_wave_cheer", 642)):
        eval_at(f)
        beats[name] = (f, round(all_min(), 4), int(rig["expr_mode"]),
                       round(float(rig["clip_glow"]), 2),
                       tuple(round(c, 3) for c in rig.location))
    for k, v in beats.items():
        print("    beat %-22s f=%3d min_z=%.4f expr=%d clip=%.2f loc=%s" % ((k,) + v))

    if act1:
        eval_at(355)
        a = (tuple(round(c, 4) for c in rig.location), round(rig.rotation_euler.z, 4),
             tuple(round(c, 4) for c in rig.pose.bones["Pelvis"].location),
             tuple(round(c, 4) for c in rig.pose.bones["Leg_L"].rotation_euler))
        eval_at(356)
        b = (tuple(round(c, 4) for c in rig.location), round(rig.rotation_euler.z, 4),
             tuple(round(c, 4) for c in rig.pose.bones["Pelvis"].location),
             tuple(round(c, 4) for c in rig.pose.bones["Leg_L"].rotation_euler))
        check("11_f355_f356_zero_jump", a == b, "%s vs %s" % (a, b))

    eval_at(356)
    ok = all(r[1] for r in results)
    print("[ACT2 SELFTEST] %s  (%d/%d)" % ("ALL PASS" if ok else "FAILED",
                                           sum(1 for r in results if r[1]), len(results)))
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    _selftest()
