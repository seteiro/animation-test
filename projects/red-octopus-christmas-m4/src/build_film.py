# -*- coding: utf-8 -*-
"""
build_film.py — 《麦芽糖的圣诞礼物工坊 · Preparing Christmas Gifts》30 秒短片总导演装配
=====================================================================================
运行 (纯 CPU 构建, 零渲染, 严禁启用 Metal / CUDA / OptiX GPU):

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
        -P src/build_film.py -- [--hero red_octopus|maiyatang] [--output <blend>] \
                                 [--no-save] [--no-baseline]

    主角切换 (两版 .blend 互不覆盖):
        --hero red_octopus -> red_octopus_christmas_short.blend
        --hero maiyatang   -> maiyatang_christmas_short.blend
        (默认: src/mod_red_octopus.py 存在则 red_octopus, 否则 maiyatang)

    红小章鱼兼容垫片: 在导入 acting_act1 / acting_act2 之前执行
        sys.modules["mod_maiyatang"] = mod_red_octopus
    两个动画文件零改动即可驱动小红章鱼 (REACH_POSE / HAT_SLIDE / 表情 / 帽子滑落)。

流程:
    1. 清空场景 -> 24fps / f1..f720
    2. 复用百年玩具工坊资产: mod_room.build_room / mod_workbench.build_workbench /
       mod_festive.build_festive  (来自 santa-workshop-blender-m4/src)
    3. 精准清场: 隐藏 Hero_Workbench 台面中央/右侧的旧冲突道具 (胡桃夹子 / 发条火车 /
       蓝图 / 热可可 / 姜饼人盘 / 颜料罐 / 黄铜齿轮 / 凿子 / 画笔),
       保留 胡桃木工作台本体 + 抽屉拉手 + 左侧台钳 + 左后方祖母绿银行家台灯(含聚光);
       台灯整体平移到 Gift #2 起点的左后方安全位 (零穿模, 仍是主暖琥珀顶光)
    4. 主角 (mod_maiyatang.build_maiyatang 或 mod_red_octopus.build_red_octopus)
       + mod_gifts_and_stage.build_gifts_and_stage(scene)
    5. 优雅导入并调用 acting_act1.animate_act1 / acting_act2.animate_act2
       (模块缺失/未完成时仅告警并降级为 "契约 baseline 动画", 绝不中断装配)
    6. Light_HeroKey 柔和前侧暖白补光 + f572 顶星爆发全屋情绪灯光联动 (100% -> 120%)
    7. 6 机位电影剪辑 (timeline_markers 自动切镜, 逐帧数学验证过的构图)
    8. Blender 4.3 AgX + Cycles 自适应采样, pack_all 后保存
"""
import os
import sys
import math
import argparse
import importlib

import bpy
from mathutils import Vector

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for _p in (_HERE, "/Users/seteiro/Desktop/素材/测试/santa-workshop-blender-m4/src"):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import film_spec as FS  # noqa: E402

TOTAL = FS.TOTAL_FRAMES
BENCH_Z = FS.BENCH_Z
K = FS.KEY_BEATS

# ----------------------------------------------------------------------------
#  工作台道具清理策略
# ----------------------------------------------------------------------------
# 保留: 百年胡桃木工作台本体(含抽屉拉手) / 左侧台钳 / 祖母绿银行家台灯(及其聚光)
KEEP_WORKBENCH_GROUPS = ("Workbench", "BenchVise", "BankerLamp")
# 隐藏: 占据桌面表演区、与 麦芽糖 / 三大礼盒 / 桌上圣诞树 / 贺卡 / 宝物 抢位的旧道具
HIDE_WORKBENCH_GROUPS = (
    "Nutcracker",     # 旧胡桃夹子   (与麦芽糖开场站位 (-0.24,0.44) 直接重叠)
    "WindupTrain",    # 旧发条火车   (横压 Gift #1 (0,0.44) 与 Gift #2 落点 (0.28,0.48))
    "Blueprint",      # 旧蓝图       (压在桌上圣诞树 (0.58,0.50) 上)
    "CocoaMug",       # 旧热可可     (桌前右, 贴树裙 / 挡小雪球滚出位)
    "CookiePlate",    # 旧姜饼人盘   (桌前右, 贴顶星待命位 (0.34,0.24))
    "PaintCans",      # 旧颜料罐     (与 Gift #3 起点 (-0.72,0.76) 直接重叠)
    "BrassGears",     # 黄铜齿轮     (Gift #1 正后方, 挡 Gift #2 绕行路线)
    "Chisel",         # 凿子         (压在烫金贺卡 (-0.56,0.16) 上)
    "PaintBrush",     # 画笔         (挡 Gift #2 / Gift #3 搬运路线)
)

# 银行家台灯整体平移量: 原位 (-0.88,0.66) 与 Gift #2 起点 (-0.86,0.56) 穿模,
# 移到左后角 (-1.02,0.83) -> 底座 y∈[0.76,0.90] / x∈[-1.09,-0.95], 台面内且零冲突
LAMP_SHIFT = Vector((-0.14, 0.17, 0.0))
LAMP_SPOT_AIM = Vector((-0.12, 0.42, 0.90))     # 聚光重新瞄准舞台中心 (麦芽糖 + Gift #1)

# ----------------------------------------------------------------------------
#  情绪联动灯光曲线 (f1..f571 温暖圣诞夜 100% -> f572 顶星点亮瞬间 120%)
# ----------------------------------------------------------------------------
MOOD_BURST = K["star_ignite_burst"]             # 572 叮! 顶星点亮
MOOD_BOOST = 1.20                               # 柔和辉煌, 不爆白
MOOD_SAMPLE_STEP = 2                            # 灯光重采样步长 (保留火焰/彩灯闪烁细节)


def mood(f):
    """全屋情绪系数: f<=571 -> 1.0; f>=572 瞬间 1.20 (常量, 不做缓动)。"""
    return 1.0 if f < MOOD_BURST else MOOD_BOOST


def log(msg):
    print("[build_film] %s" % msg)
    try:
        sys.stdout.flush()
    except Exception:
        pass


# ----------------------------------------------------------------------------
#  主角 (hero) 切换: maiyatang (默认原版) / red_octopus (圣诞小红章鱼)
# ----------------------------------------------------------------------------
HERO_CHOICES = ("maiyatang", "red_octopus")
HERO_MODULE = {"maiyatang": "mod_maiyatang", "red_octopus": "mod_red_octopus"}
HERO_BUILD_FN = {"maiyatang": "build_maiyatang", "red_octopus": "build_red_octopus"}
HERO_DEFAULT_BLEND = {
    "maiyatang": "maiyatang_christmas_short.blend",
    "red_octopus": "red_octopus_christmas_short.blend",
}
HERO_LABEL = {"maiyatang": "麦芽糖", "red_octopus": "圣诞小红章鱼"}


def default_hero():
    """默认主角: src/mod_red_octopus.py 已落盘则优先 red_octopus, 否则 maiyatang。"""
    return "red_octopus" if os.path.exists(os.path.join(_HERE, "mod_red_octopus.py")) else "maiyatang"


def hero_output_path(hero):
    return os.path.join(_ROOT, HERO_DEFAULT_BLEND[hero])


# ----------------------------------------------------------------------------
#  参数
# ----------------------------------------------------------------------------
def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    p = argparse.ArgumentParser(prog="build_film.py", description="装配《麦芽糖的圣诞礼物工坊》完整工程")
    p.add_argument("--hero", default=None, choices=HERO_CHOICES,
                   help="主角: red_octopus / maiyatang (默认: mod_red_octopus.py 存在则 red_octopus)")
    p.add_argument("--output", default=None,
                   help="输出 .blend 路径 (默认按主角: red_octopus_christmas_short.blend / "
                        "maiyatang_christmas_short.blend, 两版互不覆盖)")
    p.add_argument("--out", default=None, help="--output 的旧别名 (向后兼容)")
    p.add_argument("--no-save", action="store_true")
    p.add_argument("--no-baseline", action="store_true",
                   help="acting 模块缺失时也不要写契约 baseline 动画")
    args = p.parse_args(argv)
    args.hero = args.hero or default_hero()
    args.out = args.output or args.out or hero_output_path(args.hero)
    return args


def install_hero_module(hero):
    """导入主角模块; red_octopus 时安装 100% 兼容垫片:

        sys.modules["mod_maiyatang"] = mod_red_octopus

    必须在导入 acting_act1 / acting_act2 **之前** 完成, 这样两个动画文件里所有的
    `import mod_maiyatang as MM` 都会自动绑定到小红章鱼 (REACH_POSE / HAT_SLIDE /
    set_maiyatang_expression / pose_maiyatang_hat_slide 全部走红章鱼实现),
    两个动画文件零改动。"""
    modname = HERO_MODULE[hero]
    if hero == "maiyatang":
        mod = import_module(modname)
        if mod is None:
            raise RuntimeError("mod_maiyatang 不可用, 无法继续装配")
        return mod

    path = os.path.join(_HERE, "mod_red_octopus.py")
    if not os.path.exists(path):
        raise SystemExit("[build_film] --hero red_octopus 需要 %s, 但该文件尚未落盘。\n"
                         "  请先改用 --hero maiyatang 验证管线。" % path)
    mod = import_module(modname)
    if mod is None:
        raise SystemExit("[build_film] mod_red_octopus 导入失败, 无法继续装配 (详见上方日志)。")
    sys.modules["mod_maiyatang"] = mod          # <<< 关键兼容垫片
    log("已安装兼容垫片: sys.modules['mod_maiyatang'] = mod_red_octopus "
        "(acting_act1 / acting_act2 零改动驱动小红章鱼)")
    return mod


def build_hero(mod, hero, scene):
    """调用主角构建函数 (red_octopus 优先用 build_red_octopus, 回退 build_maiyatang 别名)。"""
    for fn_name in (HERO_BUILD_FN[hero], "build_maiyatang", "build_red_octopus"):
        fn = getattr(mod, fn_name, None)
        if fn is None:
            continue
        assets = fn(scene)
        log("已执行 %s.%s(scene) -> 主角 %s" % (mod.__name__, fn_name, HERO_LABEL[hero]))
        return assets
    raise RuntimeError("%s 未提供 build_red_octopus / build_maiyatang" % mod.__name__)


# ----------------------------------------------------------------------------
#  场景重置 / 模块导入
# ----------------------------------------------------------------------------
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "MaiyatangChristmasShort"
    scene.render.fps = FS.FPS
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = TOTAL
    scene.frame_set(1)
    log("默认场景已清空")
    return scene


def import_module(name):
    try:
        mod = importlib.import_module(name)
        log("模块就绪: %s" % name)
        return mod
    except Exception as exc:  # ImportError / 模块内部未完成 -> 优雅跳过
        log("提示: 模块 %s 暂未就绪（%s: %s），已跳过。" % (name, type(exc).__name__, exc))
        return None


def call_builder(mod, func_name, scene):
    if mod is None:
        return None
    fn = getattr(mod, func_name, None)
    if fn is None:
        log("提示: 模块 %s 未提供 %s()，已跳过。" % (mod.__name__, func_name))
        return None
    try:
        res = fn(scene)
        log("已执行 %s.%s(scene)" % (mod.__name__, func_name))
        return res
    except Exception as exc:
        log("警告: %s.%s(scene) 抛出 %s: %s（继续装配）" % (mod.__name__, func_name, type(exc).__name__, exc))
        return None


# ----------------------------------------------------------------------------
#  工作台台面清场 + 台灯避让
# ----------------------------------------------------------------------------
def clean_workbench(wb_info):
    """隐藏台面旧冲突道具, 给 麦芽糖 + 三大礼盒 + 桌上圣诞树 + 贺卡 腾出干净舞台。"""
    hidden, missing = [], []
    groups = (wb_info or {}).get("groups") or {}
    for gname in HIDE_WORKBENCH_GROUPS:
        g = groups.get(gname)
        if g is None:
            missing.append(gname)
            continue
        for oname in g.get("objects", []):
            ob = bpy.data.objects.get(oname)
            if ob is None:
                continue
            ob.hide_render = True
            ob.hide_viewport = True
            hidden.append(oname)
    kept = [g for g in groups if g in KEEP_WORKBENCH_GROUPS]
    log("工作台清场: 隐藏 %d 个对象 (组: %s)" % (len(hidden), ", ".join(HIDE_WORKBENCH_GROUPS)))
    if missing:
        log("  (未找到的道具组, 已忽略: %s)" % ", ".join(missing))
    log("  保留组: %s" % ", ".join(kept))
    return {"hidden_objects": hidden, "hidden_groups": list(HIDE_WORKBENCH_GROUPS),
            "kept_groups": kept, "missing_groups": missing}


def relocate_banker_lamp(wb_info):
    """把祖母绿银行家台灯整体平移到左后角, 消除与 Gift #2 起点的穿模, 保留暖琥珀顶光。"""
    groups = (wb_info or {}).get("groups") or {}
    g = groups.get("BankerLamp")
    if g is None:
        log("警告: 未找到 BankerLamp 组, 跳过台灯避让")
        return None
    root = bpy.data.objects.get(g.get("root"))
    moved = []
    if root is not None:
        root.location = root.location + LAMP_SHIFT
        moved.append(root.name)
    spot = bpy.data.objects.get("WB_LampSpot")
    if spot is not None:
        spot.location = spot.location + LAMP_SHIFT
        spot.rotation_euler = (LAMP_SPOT_AIM - spot.location).to_track_quat("-Z", "Y").to_euler()
        moved.append(spot.name)
    bpy.context.view_layer.update()
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for oname in g.get("objects", []):
        ob = bpy.data.objects.get(oname)
        if ob is None or ob.type != 'MESH':
            continue
        for c in ob.bound_box:
            p = ob.matrix_world @ Vector(c)
            lo = Vector((min(lo.x, p.x), min(lo.y, p.y), min(lo.z, p.z)))
            hi = Vector((max(hi.x, p.x), max(hi.y, p.y), max(hi.z, p.z)))
    log("银行家台灯避让: 平移 %s -> root=(%.3f, %.3f) bbox x[%.3f,%.3f] y[%.3f,%.3f] z[%.3f,%.3f]"
        % (tuple(round(v, 3) for v in LAMP_SHIFT),
           root.location.x if root else 0.0, root.location.y if root else 0.0,
           lo.x, hi.x, lo.y, hi.y, lo.z, hi.z))
    return {"moved": moved, "shift": tuple(LAMP_SHIFT),
            "bbox": [[round(v, 4) for v in lo], [round(v, 4) for v in hi]]}


def check_volume_dust():
    """确认室内没有会糊住镜头的体积微尘 (如有则报告并压暗)。"""
    found = []
    for mat in bpy.data.materials:
        if mat.node_tree is None:
            continue
        for node in mat.node_tree.nodes:
            if node.type in ("VOLUME_SCATTER", "VOLUME_PRINCIPLED"):
                dens = node.inputs.get("Density")
                d = dens.default_value if dens is not None else 0.0
                found.append((mat.name, node.type, round(float(d), 5)))
                if dens is not None and d > 0.02:
                    dens.default_value = 0.02
    if found:
        log("体积微尘材质 %d 个 (已把过亮密度压到 <=0.02): %s" % (len(found), found[:6]))
    else:
        log("体积微尘检查: 场景内无 Volume Scatter 材质 (不会遮挡镜头)")
    return found


# ----------------------------------------------------------------------------
#  表演动画 (优雅导入 acting_act1 / acting_act2)
# ----------------------------------------------------------------------------
def _call_acting(fn, modname, scene, char_assets, prop_assets):
    """按冻结契约 animate_actX(scene, char_assets, prop_assets) 调用; 兼容 (scene, assets) 旧签名。"""
    try:
        return fn(scene, char_assets, prop_assets)
    except TypeError as exc:
        log("  提示: %s 签名不匹配 (%s), 改用 (scene, assets) 重试" % (modname, exc))
        merged = dict(prop_assets)
        merged.update(char_assets)
        return fn(scene, merged)


def run_acting(scene, char_assets, prop_assets, allow_baseline=True):
    """优雅导入动画师模块; 缺失或抛错时降级为契约 baseline 动画 (绝不中断装配)。"""
    report = {"act1": False, "act2": False, "fallback": False, "errors": []}
    # 动画求解阶段临时关闭 SUBSURF 视口细分 (66x 提速 view_layer.update, 结束后完整恢复, 渲染零影响)
    suspended_subsurf = []
    for ob in bpy.data.objects:
        if ob.type != 'MESH':
            continue
        for mod in ob.modifiers:
            if mod.type == 'SUBSURF' and mod.show_viewport:
                mod.show_viewport = False
                suspended_subsurf.append(mod)
    try:
        for key, modname, func in (("act1", "acting_act1", "animate_act1"),
                                   ("act2", "acting_act2", "animate_act2")):
            mod = import_module(modname)
            fn = getattr(mod, func, None) if mod is not None else None
            if fn is None:
                report["errors"].append("%s: 模块或 %s() 缺失" % (modname, func))
                continue
            try:
                _call_acting(fn, modname, scene, char_assets, prop_assets)
                report[key] = True
                log("已执行 %s.%s(scene, char_assets, prop_assets)" % (modname, func))
            except Exception as exc:
                report["errors"].append("%s: %s: %s" % (modname, type(exc).__name__, exc))
                log("警告: %s.%s 抛出 %s: %s（继续装配）" % (modname, func, type(exc).__name__, exc))
    finally:
        for mod in suspended_subsurf:
            mod.show_viewport = True
        if suspended_subsurf:
            bpy.context.view_layer.update()
    log("acting 状态: act1=%s, act2=%s" % (report["act1"], report["act2"]))
    n_ok = int(report["act1"]) + int(report["act2"])
    if n_ok == 2:
        log("acting 两个模块均已就绪 -> 不启用 baseline, 工程使用正式表演动画")
    elif n_ok == 1:
        # 只落盘了一半: 绝不能跑全片 baseline, 否则会覆写已落盘那一幕的关键帧!
        report["fallback"] = True
        report["partial"] = True
        log("!! 警告: acting 只就绪了一半 (act1=%s, act2=%s)。" % (report["act1"], report["act2"]))
        log("!! 为避免覆写已落盘那一幕的关键帧, 本次不启用契约 baseline;")
        log("!! 未就绪的那一幕在工程里将保持静止, 请待其落盘后重新运行 build_film.py。")
    else:
        report["fallback"] = True
        if allow_baseline:
            log("!! acting 均未就绪 -> 启用契约 baseline 动画 (仅用于预览/机位审计, acting 落盘后自动失效)")
            _contract_baseline(scene, char_assets, prop_assets)
        else:
            log("!! acting 均未就绪 -> --no-baseline, 工程内角色/道具保持静止")
    return report


def _key_loc(ob, f, loc):
    ob.location = loc
    ob.keyframe_insert("location", frame=f)


def _key_rot(ob, f, rot):
    ob.rotation_euler = rot
    ob.keyframe_insert("rotation_euler", frame=f)


def _key_scale(ob, f, sc):
    ob.scale = sc
    ob.keyframe_insert("scale", frame=f)


def _baseline_reach_pose(rig, meshes, target_world, f_in, f_hold, f_out):
    """仅 baseline 使用: 用坐标下降法解一个 踮脚 + 拉伸 + 前倾 + 单臂上举 的够星姿势,
    使 Hand_L 指尖尽量贴近 DESK_TREE['star_touch_point']; 并把该姿势打上关键帧。
    这同时验证了 film_spec 的几何契约 (Gift #3 顶 1.090 + reach 0.305 = 1.395) 是否可达。"""
    import mod_maiyatang as MM
    pb = rig.pose.bones
    RP = MM.REACH_POSE
    tip = math.radians(RP["tiptoe_deg"])
    leg_len = MM.HIP_Z - MM.ANKLE_Z
    rig_z = rig.location.z
    target = Vector(target_world)

    def apply(p):
        MM._reset_pose(rig)
        for side in ("L", "R"):
            pb["Foot_" + side].rotation_euler = (-tip, 0.0, 0.0)
        bpy.context.view_layer.update()
        zmin = min(float(MM._world_verts(meshes["MYT_Foot_L"])[:, 2].min()),
                   float(MM._world_verts(meshes["MYT_Foot_R"])[:, 2].min()))
        # 与 mod_maiyatang.pose_maiyatang_reach_check 一致: 腿拉伸使脚尖恰好不离地
        s = max(0.5, (leg_len + p["lift"] + (zmin - rig_z)) / leg_len)
        pb["Pelvis"].location = MM._local_delta(rig, "Pelvis", (0.0, 0.0, p["lift"]))
        pb["Pelvis"].rotation_euler = (p["lean"], 0.0, 0.0)
        pb["Pelvis"].scale = (1.0, p["ps"], 1.0)
        # 前倾主要打在 Torso 上 -> 双腿保持竖直站姿, 不会变成 "跳水" 姿势
        pb["Torso"].rotation_euler = (p["tlean"], 0.0, 0.0)
        pb["Torso"].scale = (1.0, p["ts"], 1.0)
        for side in ("L", "R"):
            pb["Leg_" + side].scale = (1.0, s, 1.0)
        for side, sx in (("L", 1.0), ("R", -1.0)):
            b = pb["Arm_%s_Upper" % side]
            b.rotation_euler = (p["arx"], 0.0, sx * p["arz"])
            b.location = MM._local_delta(rig, b.name, (sx * RP["shrug_out"], 0.0, RP["shrug_up"]))
            pb["Arm_%s_Lower" % side].rotation_euler = (p["alx"], 0.0, 0.0)
        bpy.context.view_layer.update()
        zlo = min(float(MM._world_verts(meshes["MYT_Foot_L"])[:, 2].min()),
                  float(MM._world_verts(meshes["MYT_Foot_R"])[:, 2].min()))
        d = (MM._bone_world(rig, "Hand_L", tail=True) - target).length
        if zlo < rig_z - 0.0005:          # 脚尖穿入支撑面 -> 罚分, 引导求解器避开
            d += 10.0 * (rig_z - zlo)
        return d

    p = {"lean": 0.10, "tlean": 0.55, "lift": RP["pelvis_lift"], "ps": RP["pelvis_scale"],
         "ts": RP["torso_scale"], "arx": 1.60, "arz": 0.60, "alx": 0.0}
    steps = {"lean": 0.08, "tlean": 0.15, "lift": 0.012, "ps": 0.10, "ts": 0.15,
             "arx": 0.20, "arz": 0.25, "alx": 0.20}
    best = apply(p)
    for _round in range(3):
        for k in ("tlean", "arx", "arz", "alx", "lean", "ps", "ts", "lift"):
            st = steps[k]
            improved = True
            guard = 0
            while improved and guard < 12:
                improved = False
                guard += 1
                for sign in (1.0, -1.0):
                    cand = dict(p)
                    cand[k] = p[k] + sign * st
                    if k in ("ps", "ts") and not (1.0 <= cand[k] <= (1.9 if k == "ps" else 2.2)):
                        continue
                    if k == "lean" and not (-0.05 <= cand[k] <= 0.20):
                        continue
                    if k == "tlean" and not (-0.10 <= cand[k] <= 1.25):
                        continue
                    if k == "lift" and not (0.0 <= cand[k] <= 0.115):
                        continue
                    d = apply(cand)
                    if d < best - 1e-5:
                        best, p, improved = d, cand, True
                        break
            steps[k] = st * 0.5
    final = apply(p)
    log("  baseline 够星姿势求解: Hand_L 指尖距 star_touch_point = %.4f m  params=%s"
        % (final, {k: round(v, 3) for k, v in p.items()}))

    # 关键帧: f1 / f_in-6 零姿态 -> f_in 够星 -> f_hold 保持 -> f_out 复位
    # (必须在 f1 也打零姿态关键帧, 否则 F-curve 常量外推会让全片都保持够星姿势!)
    def key_all(f, use_pose):
        if not use_pose:
            MM._reset_pose(rig)
        bpy.context.view_layer.update()
        for b in pb:
            b.keyframe_insert("location", frame=f)
            b.keyframe_insert("rotation_euler", frame=f)
            b.keyframe_insert("scale", frame=f)

    key_all(1, False)
    key_all(max(2, f_in - 6), False)
    apply(p)
    key_all(f_in, True)
    key_all(f_hold, True)
    MM._reset_pose(rig)
    key_all(f_out, False)
    MM._reset_pose(rig)
    return final


def _contract_baseline(scene, char_assets, prop_assets):
    """仅在 acting 模块缺失时使用: 严格按 film_spec / act1+act2 分镜契约写入最小关键帧,
    让机位构图审计与故事板预览有意义。acting 落盘后本函数不会被调用。"""
    import mod_maiyatang as MM
    import mod_gifts_and_stage as GS

    rig = char_assets["rig"]
    rig.rotation_mode = 'XYZ'
    g1b, g1l, g1bow = prop_assets["gift1_base"], prop_assets["gift1_lid"], prop_assets["gift1_bow"]
    rc, m4, gl = prop_assets["reset_card"], prop_assets["m4_core"], prop_assets["mini_globe"]
    g2, g3 = prop_assets["gift2"], prop_assets["gift3"]
    star = prop_assets["tree_star"]
    SP = FS.MAIYATANG_SPEC["start_pos"]
    G1 = FS.GIFT_1["pos"]
    G2S, G2T = FS.GIFT_2["start_pos"], FS.GIFT_2["target_pos"]
    G3S, G3T = FS.GIFT_3["start_pos"], FS.GIFT_3["target_pos"]
    ST_S, ST_M = FS.DESK_TREE["star_start_pos"], FS.DESK_TREE["star_mount_pos"]

    # ---- 麦芽糖根位移 (契约轨迹) ----
    for f, loc, rz in (
            (1, SP, 0.15), (K["intro_wave_smile"], SP, 0.05), (110, (-0.20, 0.30, BENCH_Z), 0.10),
            (K["stuff_reset_card"], (-0.20, 0.30, BENCH_Z), 0.20),
            (K["stuff_m4_core"], (-0.14, 0.30, BENCH_Z), 0.15),
            (K["stuff_globe"], (0.06, 0.30, BENCH_Z), 0.0),
            (K["lid_bulge_teeter"], (0.02, 0.30, BENCH_Z), 0.0),
            (K["puff_cheeks"], (-0.22, 0.44, BENCH_Z), 1.20),
            (K["jump_onto_lid"], (0.00, 0.44, 0.985), 1.57),
            (K["lid_spring_boing"] + 2, (0.00, 0.44, 0.990), 1.57),
            (280, (-0.18, 0.44, 1.240), 0.60),
            (K["butt_land_oof"], (-0.34, 0.44, BENCH_Z), 0.28),
            (355, (-0.34, 0.44, BENCH_Z), 0.28),
            (K["push_hat_up"], (-0.34, 0.44, BENCH_Z), 0.28),
            (K["idea_ding"], (-0.34, 0.44, BENCH_Z), 0.20),
            (K["hop_up_ready"], (-0.40, 0.46, BENCH_Z), 0.60),
            (K["push_gift2_start"], (-1.03, 0.56, BENCH_Z), 1.57),
            (432, (-0.72, 0.62, BENCH_Z), 1.57),
            (446, (-0.27, 0.68, BENCH_Z), 1.57),
            (458, (0.00, 0.58, BENCH_Z), 1.57),
            (K["push_gift2_done"], (0.12, 0.48, BENCH_Z), 1.57),
            (K["stack_gift3_start"], (-0.50, 0.76, BENCH_Z), 1.57),
            (492, (-0.55, 0.74, BENCH_Z), 1.57),
            (508, (0.06, 0.62, BENCH_Z), 1.45),
            (K["stack_gift3_done"], (0.10, 0.48, BENCH_Z), 1.45),
            (530, (0.24, 0.26, BENCH_Z), 0.30),
            (540, (0.20, 0.40, 1.000), 1.20),
            (K["climb_with_star_done"], (0.28, 0.48, 1.090), 1.50),
            (560, (0.355, 0.48, 1.090), 1.50),
            (K["star_touch_freeze"], (0.355, 0.48, 1.090), 1.52),
            (K["star_ignite_burst"], (0.355, 0.48, 1.090), 1.45),
            (K["finale_card_float"], (0.28, 0.48, 1.090), -0.10),
            (TOTAL, (0.28, 0.48, 1.090), -0.10)):
        _key_loc(rig, f, loc)
        _key_rot(rig, f, (0.0, 0.0, rz))

    # ---- Gift #1 盒盖 / 蝴蝶结 ----
    for f, loc, rot in ((1, (0.22, 0.56, BENCH_Z), (0.0, 0.0, 0.35)),
                        (206, (0.22, 0.56, BENCH_Z), (0.0, 0.0, 0.35)),
                        (K["lid_bulge_teeter"], (0.02, 0.44, 0.972), (0.05, -0.06, 0.0)),
                        (K["jump_onto_lid"], (0.00, 0.44, 0.952), (0.0, 0.0, 0.0)),
                        (K["lid_spring_boing"] + 6, (0.06, 0.46, 1.060), (0.30, -0.30, 0.10)),
                        (286, (0.02, 0.44, 0.968), (0.18, -0.24, 0.12)),
                        (K["finale_card_float"] - 8, (0.02, 0.44, 0.968), (0.18, -0.24, 0.12)),
                        (K["finale_card_float"], (0.00, 0.64, BENCH_Z), (0.35, 0.0, 0.0)),
                        (TOTAL, (0.00, 0.64, BENCH_Z), (0.35, 0.0, 0.0))):
        _key_loc(g1l, f, loc)
        _key_rot(g1l, f, rot)
    for f, sc in ((1, (1, 1, 1)), (K["jump_onto_lid"], (1, 1, 0.10)), (K["lid_spring_boing"] + 2, (1, 1, 1)),
                  (TOTAL, (1, 1, 1))):
        _key_scale(g1bow, f, sc)
    for f, sc in ((1, (1, 1, 1)), (K["lid_bulge_teeter"], (1.04, 1.04, 0.98)),
                  (K["jump_onto_lid"], (1.09, 1.09, 0.88)), (K["lid_spring_boing"], (0.95, 0.95, 1.08)),
                  (K["lid_spring_boing"] + 8, (1, 1, 1)), (TOTAL, (1, 1, 1))):
        _key_scale(g1b, f, sc)

    # ---- 三件宝物 (f124 / f158 / f188 先亮给镜头看一眼, 再塞进 Gift #1) ----
    for f, loc, rot in ((1, FS.RESET_CARD["start_pos"], (0, 0, 0)),
                        (118, FS.RESET_CARD["start_pos"], (0, 0, 0)),
                        (K["stuff_reset_card"] - 8, (-0.090, 0.240, 1.005), (1.35, 0.0, 0.0)),
                        (K["stuff_reset_card"] + 2, (-0.090, 0.240, 1.005), (1.35, 0.0, 0.0)),
                        (K["stuff_reset_card"] + 12, (0.00, 0.41, 0.915), (0.45, 0.0, 0.10)),
                        (K["finale_card_float"] - 10, (0.00, 0.41, 0.915), (0.45, 0.0, 0.10)),
                        (K["finale_card_float"], FS.RESET_CARD["finale_pos"], (1.57, 0.0, 0.0)),
                        (TOTAL, FS.RESET_CARD["finale_pos"], (1.57, 0.0, 0.35))):
        _key_loc(rc, f, loc)
        _key_rot(rc, f, rot)
    for f, loc, rz in ((1, FS.M4_CORE["start_pos"], 0.0),
                       (152, FS.M4_CORE["start_pos"], 0.0),
                       (K["stuff_m4_core"] - 8, (-0.060, 0.240, 1.000), 0.4),
                       (K["stuff_m4_core"] + 2, (-0.060, 0.240, 1.000), 0.9),
                       (K["stuff_m4_core"] + 10, (-0.048, 0.468, 0.905), 1.2),
                       (K["finale_card_float"] - 10, (-0.048, 0.468, 0.905), 1.2),
                       (K["finale_card_float"], FS.M4_CORE["finale_pos"], 1.5),
                       (TOTAL, FS.M4_CORE["finale_pos"], 6.0)):
        _key_loc(m4, f, loc)
        _key_rot(m4, f, (0, 0, rz))
    for f, loc in ((1, FS.MINI_GLOBE["start_pos"]),
                   (182, FS.MINI_GLOBE["start_pos"]),
                   (K["stuff_globe"] - 8, (0.030, 0.250, 0.985)),
                   (K["stuff_globe"] + 2, (0.030, 0.250, 0.985)),
                   (K["stuff_globe"] + 10, (0.052, 0.468, 0.898)),
                   (K["finale_card_float"] - 10, (0.052, 0.468, 0.898)),
                   (K["finale_card_float"] + 6, FS.MINI_GLOBE["finale_pos"]),
                   (TOTAL, FS.MINI_GLOBE["finale_pos"])):
        _key_loc(gl, f, loc)

    # ---- Gift #2 / Gift #3 / 顶星 ----
    for f, loc in ((1, G2S), (K["push_gift2_start"], G2S), (432, (-0.55, 0.62, BENCH_Z)),
                   (446, (-0.10, 0.68, BENCH_Z)), (458, (0.15, 0.58, BENCH_Z)),
                   (K["push_gift2_done"], G2T), (TOTAL, G2T)):
        _key_loc(g2, f, loc)
    for f, loc in ((1, G3S), (486, G3S), (500, (-0.30, 0.74, BENCH_Z)),
                   (510, (0.20, 0.56, 0.900)), (K["stack_gift3_done"], G3T), (TOTAL, G3T)):
        _key_loc(g3, f, loc)
    for f, sc in ((1, 1.0), (542, 1.0), (548, 0.02), (TOTAL, 0.02)):
        GS.set_gift3_bow_squash(prop_assets, f, sc)
    for f, loc in ((1, ST_S), (530, ST_S), (K["climb_with_star_done"], (0.36, 0.48, 1.240)),
                   (560, (0.48, 0.49, 1.330)), (K["star_touch_freeze"], ST_M),
                   (TOTAL, ST_M)):
        _key_loc(star, f, loc)

    # ---- 桌上圣诞树灯光 / 星尘 / 祝福字 / 宝物辉光 ----
    for f, p, s in ((1, 0.12, 0.35), (K["star_touch_freeze"], 0.14, 0.50),
                    (K["star_ignite_burst"], 2.0, 6.0), (K["star_ignite_burst"] + 12, 1.65, 4.2),
                    (TOTAL, 1.65, 4.2)):
        GS.set_tree_lighting(prop_assets, f, power=p, star_glow=s)
    for f, p in ((1, 0.0), (K["star_ignite_burst"] - 1, 0.0), (K["star_ignite_burst"] + 4, 0.65),
                 (615, 1.0), (TOTAL, 1.0)):
        GS.set_stardust(prop_assets, f, p)
    for f, p in ((1, 0.0), (K["title_form_start"] - 1, 0.0), (K["title_form_start"], 0.05),
                 (635, 0.72), (K["title_fully_lit"], 1.0), (TOTAL, 1.0)):
        GS.set_title_reveal(prop_assets, f, p)
    for f, c, m in ((1, 0.45, 1.1), (K["stuff_m4_core"], 0.55, 1.5),
                    (K["finale_card_float"], 1.4, 2.2), (TOTAL, 1.4, 2.2)):
        GS.set_treasure_glow(prop_assets, f, card_glow=c, m4_glow=m)

    # ---- 表情 / 眨眼 / 发卡辉光 ----
    for f, mode, blink, glow in (
            (1, 0, 0.0, 0.2), (K["intro_blink"] - 3, 0, 0.0, 0.2), (K["intro_blink"], 0, 1.0, 0.2),
            (K["intro_blink"] + 3, 0, 0.0, 0.2), (K["lid_bulge_teeter"], 0, 0.0, 0.2),
            (K["puff_cheeks"], 1, 0.0, 0.2), (K["lid_spring_boing"] + 4, 2, 0.0, 0.2),
            (355, 2, 0.0, 0.2), (K["push_hat_up"] + 6, 0, 0.0, 0.2),
            (K["idea_ding"], 3, 0.0, 2.4), (K["hop_up_ready"], 3, 0.0, 1.6),
            (K["push_gift2_start"], 1, 0.0, 0.6), (K["push_gift2_done"], 0, 0.0, 0.4),
            (K["stack_gift3_start"], 1, 0.0, 0.4), (K["climb_with_star_done"], 3, 0.0, 1.2),
            (K["star_touch_freeze"], 3, 0.0, 1.4), (K["star_ignite_burst"], 4, 0.0, 2.0),
            (680, 4, 1.0, 2.0), (683, 4, 0.0, 2.0), (TOTAL, 4, 0.0, 2.0)):
        MM.set_maiyatang_expression(char_assets, f, mode, blink, glow)
    log("  baseline 已写入: 角色轨迹 / 礼盒 / 宝物 / 顶星 / 树灯 / 标题 / 表情")

    # ---- f560..f571 够星姿势 (踮脚 + 拉伸 + 前倾 + 左手上举) ----
    try:
        scene.frame_set(K["star_touch_freeze"])
        _baseline_reach_pose(rig, char_assets["meshes"], FS.DESK_TREE["star_touch_point"],
                             562, K["star_touch_freeze"], K["star_ignite_burst"] + 2)
    except Exception as exc:
        log("  警告: baseline 够星姿势求解失败 (%s: %s), 保持默认站姿" % (type(exc).__name__, exc))
    scene.frame_set(1)


# ----------------------------------------------------------------------------
#  Light_HeroKey 柔和前侧暖白补光 (按主角微调)
# ----------------------------------------------------------------------------
HERO_KEY = {
    # 原版麦芽糖: 暖白小面光
    "maiyatang": dict(energy=16.0, color=(1.0, 0.93, 0.84), size=(0.90, 0.55), spread_deg=150.0),
    # 圣诞小红章鱼: 更大更柔、略偏中性, 珊瑚红软胶饱和通透 (不发黑 / 不过曝)
    "red_octopus": dict(energy=15.0, color=(1.0, 0.95, 0.88), size=(1.05, 0.65), spread_deg=150.0),
}


def build_hero_key(scene, hero="maiyatang"):
    """柔和面光: 从镜头侧前上方轻照 主角脸部 + 桌面贺卡 / RESET CARD, 避免壁炉背光下发灰。

    红小章鱼版 (珊瑚红哑光软胶 + 次表面散射) 用略大、略柔、略中性的面光:
    更大面积 -> 高光更散, 珊瑚红不被烤成橘黄也不出现死白过曝;
    能量略降 -> 保留暖橘壁炉主光的层次, 皮肤饱和通透不发黑。"""
    col = bpy.data.collections.get("Film_Lights")
    if col is None:
        col = bpy.data.collections.new("Film_Lights")
        scene.collection.children.link(col)
    k = HERO_KEY.get(hero, HERO_KEY["maiyatang"])
    ld = bpy.data.lights.new("Light_HeroKey", "AREA")
    ld.shape = 'RECTANGLE'
    ld.size = k["size"][0]
    ld.size_y = k["size"][1]
    ld.energy = k["energy"]
    ld.color = k["color"]
    try:
        ld.spread = math.radians(k["spread_deg"])
    except Exception:
        pass
    ob = bpy.data.objects.new("Light_HeroKey", ld)
    col.objects.link(ob)
    ob.location = (-0.16, -0.62, 1.58)
    target = Vector((-0.02, 0.40, 0.96))
    ob.rotation_euler = (target - ob.location).to_track_quat("-Z", "Y").to_euler()
    ob["film_light"] = "hero_key"
    ob["film_hero"] = hero
    log("Light_HeroKey (%s): 面光 %.2fm x %.2fm energy=%.1fW color=%s loc=%s"
        % (hero, ld.size, ld.size_y, ld.energy, tuple(round(c, 3) for c in ld.color),
           tuple(round(v, 3) for v in ob.location)))
    return ob


# ----------------------------------------------------------------------------
#  情绪联动全屋灯光
# ----------------------------------------------------------------------------
def _fcurve_of(idblock, data_path, index=None):
    ad = getattr(idblock, "animation_data", None)
    if ad is None or ad.action is None:
        return None
    for fc in _iter_fcurves(idblock):
        if fc.data_path == data_path and (index is None or fc.array_index == index):
            return fc
    return None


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


def _sample_source(fc, f):
    """按原曲线取值: 带 CYCLES modifier 直接求值; 1-240 短循环手动循环; 否则原样求值。"""
    for m in fc.modifiers:
        if m.type == 'CYCLES':
            return fc.evaluate(f)
    kps = fc.keyframe_points
    if len(kps) >= 2:
        fmax = max(kp.co[0] for kp in kps)
        fmin = min(kp.co[0] for kp in kps)
        if fmax <= 241.0 and fmax > fmin:
            span = fmax - fmin
            return fc.evaluate(fmin + (f - fmin) % span)
    return fc.evaluate(f)


def _set_obj_alpha(ob, v):
    c = list(ob.color)
    c[3] = v
    ob.color = c


def _rekey(idblock, data_path, index, setter, base_vals, step=MOOD_SAMPLE_STEP):
    """用 base_vals(逐帧原值) * mood(f) 重写一条曲线, 保留原有闪烁细节。"""
    frames = list(range(1, TOTAL + 1, step))
    if TOTAL not in frames:
        frames.append(TOTAL)
    for extra in (MOOD_BURST - 1, MOOD_BURST):
        if extra not in frames:
            frames.append(extra)
    frames.sort()
    for f in frames:
        setter(base_vals[f - 1] * mood(f))
        if index is None:
            idblock.keyframe_insert(data_path, frame=f)
        else:
            idblock.keyframe_insert(data_path, index=index, frame=f)
    fc = _fcurve_of(idblock, data_path, index)
    if fc is not None:
        for kp in fc.keyframe_points:
            kp.interpolation = 'BEZIER'
            kp.handle_left_type = 'AUTO_CLAMPED'
            kp.handle_right_type = 'AUTO_CLAMPED'
            if abs(kp.co[0] - (MOOD_BURST - 1)) < 1e-6:
                kp.interpolation = 'CONSTANT'     # f571 -> f572 瞬间爆发, 不做缓动
        fc.update()
    return fc


def _mood_key_socket(sock):
    base = sock.default_value
    frames = list(range(1, TOTAL + 1, MOOD_SAMPLE_STEP))
    for extra in (MOOD_BURST - 1, MOOD_BURST, TOTAL):
        if extra not in frames:
            frames.append(extra)
    for f in frames:
        sock.default_value = base * mood(f)
        sock.keyframe_insert("default_value", frame=f)
    fc = _fcurve_of(sock.id_data, sock.path_from_id("default_value"))
    if fc is not None:
        for kp in fc.keyframe_points:
            if abs(kp.co[0] - (MOOD_BURST - 1)) < 1e-6:
                kp.interpolation = 'CONSTANT'
        fc.update()


def _mood_scale_socket(nt, sock):
    """给 (可能已连线的) 发光强度输入套上 mood 系数, 不破坏原有闪烁节点结构。"""
    if not sock.is_linked:
        _mood_key_socket(sock)
        return "direct"
    src = sock.links[0].from_socket
    mul = nt.nodes.new("ShaderNodeMath")
    mul.name = "MoodMul"
    mul.label = "MoodMul"
    mul.operation = 'MULTIPLY'
    nt.links.new(src, mul.inputs[0])
    nt.links.new(mul.outputs[0], sock)
    _mood_key_socket(mul.inputs[1])
    return "multiplier"


def _hero_owned(ob):
    """麦芽糖 / 礼物舞台自己的灯与材质 (由 acting 负责), 不参与全屋情绪联动。"""
    for c in ob.users_collection:
        if c.name in ("Hero_Gifts_And_Stage", "Hero_Maiyatang"):
            return True
    return False


def apply_mood_lighting():
    """壁炉暖光 / 银行家台灯 / 大圣诞树彩灯 / Light_HeroKey 全屋情绪联动。"""
    stat = {"lights": [], "bulb_objects": 0, "materials": []}
    hero_mats = set()
    for ob in bpy.data.objects:
        if not _hero_owned(ob):
            continue
        for slot in getattr(ob, "material_slots", []):
            if slot.material is not None:
                hero_mats.add(slot.material.name)

    # --- 1) 所有点光/聚光/面光 (排除室外月光 SUN 与 麦芽糖/礼物舞台自带灯) ---
    for ob in list(bpy.data.objects):
        if ob.type != 'LIGHT':
            continue
        li = ob.data
        if li.type == 'SUN':
            continue                      # 窗外冷蓝月光保持不变
        if _hero_owned(ob):
            continue                      # Light_TreeStar 由 acting 负责
        fc = _fcurve_of(li, "energy", 0)
        if fc is not None:
            vals = [_sample_source(fc, f) for f in range(1, TOTAL + 1)]
            try:
                li.animation_data.action.fcurves.remove(fc)
            except Exception:
                try:
                    _iter_fcurves(li).remove(fc)
                except Exception:
                    continue
            _rekey(li, "energy", None, lambda v, _li=li: setattr(_li, "energy", v), vals)
        else:
            base = li.energy
            vals = [base] * TOTAL
            _rekey(li, "energy", None, lambda v, _li=li: setattr(_li, "energy", v), vals)
        stat["lights"].append(li.name)

    # --- 2) 大圣诞树 / 花环 / 灯串彩灯: 材质读 object.color[3] (呼吸闪烁), 重写并循环化 ---
    fest = bpy.data.collections.get("Festive_Decor")
    objs = list(fest.objects) if fest else list(bpy.data.objects)
    for ob in objs:
        if ob.type != 'MESH':
            continue
        fc = _fcurve_of(ob, "color", 3)
        if fc is None:
            continue
        vals = [_sample_source(fc, f) for f in range(1, TOTAL + 1)]
        try:
            ob.animation_data.action.fcurves.remove(fc)
        except Exception:
            try:
                _iter_fcurves(ob).remove(fc)
            except Exception:
                continue
        _rekey(ob, "color", 3, lambda v, _ob=ob: _set_obj_alpha(_ob, v), vals)
        stat["bulb_objects"] += 1

    # --- 3) 火焰 / 树顶星 / 灯泡 等自发光材质 (未连线 -> 直接关键帧; 已连线 -> 插入 mood 乘数) ---
    for mat in list(bpy.data.materials):
        nm = mat.name
        if nm in hero_mats:
            continue                      # 桌上圣诞树 / 祝福字 / 宝物 由 acting 负责
        if not any(k in nm for k in ("Flame", "Star", "Bulb", "Glow", "Ember", "Spark")):
            continue
        if "Window" in nm:                 # 窗外冷蓝月光辉光不参与情绪联动
            continue
        if mat.node_tree is None:
            continue
        for node in list(mat.node_tree.nodes):
            sock = None
            if node.type == 'BSDF_PRINCIPLED':
                sock = node.inputs.get("Emission Strength")
            elif node.type == 'EMISSION':
                sock = node.inputs.get("Strength")
            if sock is None:
                continue
            _mood_scale_socket(mat.node_tree, sock)
            stat["materials"].append(nm)
            break
    log("情绪联动灯光: %d 盏灯 (%s)" % (len(stat["lights"]), ", ".join(stat["lights"])))
    log("  彩灯对象 %d 个; 自发光材质 %s" % (stat["bulb_objects"], ", ".join(stat["materials"])))
    log("  曲线: f1..f%d 100%% -> f%d 瞬间 %.0f%%"
        % (MOOD_BURST - 1, MOOD_BURST, MOOD_BOOST * 100))
    return stat


# ----------------------------------------------------------------------------
#  6 机位电影剪辑 (timeline_markers 自动切镜)
# ----------------------------------------------------------------------------
#  坐标约定: 麦芽糖默认面向 -Y (镜头方向), 左手侧 = +X; 台面 Z=0.820, x∈[-1.20,0.90], y∈[-0.03,0.93]
#  房间安全包围盒: x∈[-3.2,3.2] y∈[-2.8,3.2] z∈[0,3.3]
#  所有机位都放在台面前沿 (y < -0.05) 之外 -> 绝不穿桌 / 穿礼盒 / 穿台灯
CAMERA_SHOTS = [
    dict(name="Cam_Shot1", marker="Shot1_WorkshopIntro", start=1, end=110, lens=42.0,
         fstop=3.2,
         desc="42mm f/3.2 优雅右移推进: 前景左烫金贺卡 For MiniMax Subscribers -> 中景 Gift #1 旁的麦芽糖微笑招手",
         keys=[(1,   (-0.720, -0.620, 0.950), (-0.420, 0.200, 0.930)),
               (42,  (-0.600, -0.640, 0.990), (-0.360, 0.300, 0.960)),
               (110, (-0.200, -0.620, 1.040), (-0.120, 0.440, 0.960))],
         focus=[(1, 0.800), (26, 0.800), (40, 1.140), (76, 1.100), (110, 1.050)]),

    dict(name="Cam_Shot2", marker="Shot2_StuffOverload", start=111, end=225, lens=45.0,
         fstop=4.0,
         desc="45mm f/4.0 中近景特写: 麦芽糖 + Gift #1 + 桌前宝物, 清晰看清 RESET CARD / 发光 M4 核心 / 小雪球塞进礼盒 + 盒盖鼓得盖不上",
         keys=[(111, (-0.140, -0.880, 1.060), (-0.120, 0.300, 0.960)),
               (170, (-0.100, -0.880, 1.070), (-0.060, 0.340, 0.970)),
               (225, (-0.060, -0.820, 1.070), (-0.030, 0.420, 0.990))],
         focus=[(111, 1.200), (132, 1.180), (146, 1.240), (196, 1.260), (214, 1.300), (225, 1.300)]),

    dict(name="Cam_Shot3", marker="Shot3_LidBounce", start=226, end=355, lens=34.0,
         fstop=4.0,
         desc="34mm 偏广角喜剧全景中景: 完整覆盖 Gift #1 顶部 / 弹飞最高点 z=1.24 / 左侧 (-0.34,0.44) 屁股墩落地 + 圣诞帽滑落遮眼, 不切头不切手",
         keys=[(226, (-0.110, -1.250, 1.220), (-0.110, 0.440, 1.220)),
               (270, (-0.130, -1.250, 1.230), (-0.130, 0.440, 1.230)),
               (296, (-0.200, -1.250, 1.220), (-0.200, 0.440, 1.210)),
               (355, (-0.230, -1.250, 1.210), (-0.230, 0.440, 1.200))],
         focus=[(226, 1.690), (270, 1.690), (355, 1.690)]),

    dict(name="Cam_Shot4", marker="Shot4_MoreThanOne", start=356, end=475, lens=36.0,
         fstop=3.5,
         desc="36mm f/3.5: 推开帽子 + 波形发卡叮地发光特写起幅 -> 丝滑跟摇看她推着祖母绿 Gift #2 绕过 Gift #1 推到圣诞树旁",
         keys=[(356, (-0.340, -0.450, 1.020), (-0.340, 0.440, 1.000)),
               (404, (-0.340, -0.480, 1.040), (-0.340, 0.440, 1.000)),
               (409, (-0.480, -0.720, 1.140), (-0.700, 0.420, 0.980)),
               (416, (-0.620, -0.850, 1.300), (-0.950, 0.560, 0.950)),
               (446, (-0.250, -0.920, 1.350), (-0.180, 0.680, 0.950)),
               (470, (0.100, -0.860, 1.330), (0.200, 0.480, 0.950)),
               (475, (0.110, -0.860, 1.330), (0.200, 0.480, 0.950))],
         focus=[(356, 0.890), (390, 0.920), (409, 1.130), (416, 1.450), (446, 1.620), (470, 1.350), (475, 1.350)]),

    dict(name="Cam_Shot5", marker="Shot5_StackAndStar", start=476, end=588, lens=38.0,
         fstop=3.5,
         desc="38mm 仰角英雄机位: 左摇跟拍抱起星空蓝 Gift #3 -> 叠上礼盒山 -> 抱顶星登顶 -> 踮脚伸手放星 + f572 全树爆发震撼特写",
         keys=[(476, (-0.150, -1.150, 0.960), (-0.300, 0.740, 0.950)),
               (518, (0.400, -1.000, 0.960), (0.360, 0.480, 1.100)),
               (550, (0.420, -1.100, 0.970), (0.420, 0.480, 1.220)),
               (568, (0.440, -1.150, 0.980), (0.450, 0.480, 1.260)),
               (572, (0.440, -1.150, 0.980), (0.450, 0.480, 1.260)),
               (588, (0.470, -1.200, 1.010), (0.460, 0.480, 1.260))],
         focus=[(476, 1.900), (518, 1.480), (550, 1.580), (568, 1.630), (588, 1.680)]),

    dict(name="Cam_Shot6", marker="Shot6_MerryFinale", start=589, end=720, lens=33.0,
         fstop=4.0,
         desc="33mm 电影拉远 (主体较旧版放大约 24%): 前景贺卡 + 中央打开的 Gift #1 与悬浮 RESET CARD / M4 + 右侧礼盒山与树 + 顶上星星眼招手的麦芽糖 + 3D Merry Christmas / Stay Tuned + 左侧壁炉与雪夜拱窗",
         keys=[(589, (-0.030, -1.350, 1.200), (0.020, 0.550, 1.220)),
               (640, (-0.010, -1.650, 1.270), (0.020, 0.800, 1.300)),
               (700, (0.000, -2.000, 1.300), (0.020, 0.900, 1.300)),
               (720, (0.000, -2.030, 1.300), (0.020, 0.900, 1.300))],
         focus=[(589, 1.800), (640, 2.100), (700, 2.450), (720, 2.500)]),
]

ROOM_BOX = ((-3.2, 3.2), (-2.8, 3.2), (0.0, 3.3))
ROOM_MARGIN = 0.12
BENCH_BOX = (FS.BENCH_X_MIN - 0.02, FS.BENCH_X_MAX + 0.02, FS.BENCH_Y_MIN - 0.02, FS.BENCH_Y_MAX + 0.02)


def _ensure_coll(scene, name):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        scene.collection.children.link(col)
    return col


def _inside_room(p, margin=ROOM_MARGIN):
    (x0, x1), (y0, y1), (z0, z1) = ROOM_BOX
    return (x0 + margin <= p[0] <= x1 - margin and
            y0 + margin <= p[1] <= y1 - margin and
            z0 + margin <= p[2] <= z1 - margin)


def _inside_bench(p):
    x0, x1, y0, y1 = BENCH_BOX
    return x0 <= p[0] <= x1 and y0 <= p[1] <= y1 and p[2] < BENCH_Z - 0.005


def build_cameras(scene):
    """创建 6 台专用电影相机并精确绑定到 timeline_markers (构图均经逐帧数学验证)。"""
    col = _ensure_coll(scene, "Film_Cameras")
    aim_coll = _ensure_coll(scene, "Film_Camera_Aim")
    cams = {}
    issues = []
    for spec in CAMERA_SHOTS:
        cd = bpy.data.cameras.new(spec["name"])
        cd.lens = spec["lens"]
        cd.sensor_width = 36.0
        cd.sensor_fit = 'HORIZONTAL'
        cd.clip_start = 0.02
        cd.clip_end = 60.0
        ob = bpy.data.objects.new(spec["name"], cd)
        col.objects.link(ob)

        aim = bpy.data.objects.new(spec["name"] + "_Aim", None)
        aim.empty_display_type = 'SPHERE'
        aim.empty_display_size = 0.02
        aim_coll.objects.link(aim)

        con = ob.constraints.new('TRACK_TO')
        con.target = aim
        con.track_axis = 'TRACK_NEGATIVE_Z'
        con.up_axis = 'UP_Y'

        for (f, loc, tgt) in spec["keys"]:
            ob.location = loc
            ob.keyframe_insert("location", frame=f)
            aim.location = tgt
            aim.keyframe_insert("location", frame=f)
            if not _inside_room(loc):
                issues.append("%s f%d 相机位置出房间安全区 %s" % (spec["name"], f, tuple(round(v, 3) for v in loc)))
            elif _inside_bench(loc):
                issues.append("%s f%d 相机钻进工作台实体 %s" % (spec["name"], f, tuple(round(v, 3) for v in loc)))

        # 关键帧统一 AUTO_CLAMPED, 保证滑轨运动平滑无过冲
        for idb in (ob, aim):
            for fc in _iter_fcurves(idb):
                for kp in fc.keyframe_points:
                    kp.interpolation = 'BEZIER'
                    kp.handle_left_type = 'AUTO_CLAMPED'
                    kp.handle_right_type = 'AUTO_CLAMPED'
                fc.update()

        if spec.get("fstop"):
            cd.dof.use_dof = True
            cd.dof.aperture_fstop = spec["fstop"]
            cd.dof.aperture_blades = 7
            for (f, dist) in spec.get("focus", []):
                cd.dof.focus_distance = dist
                cd.dof.keyframe_insert("focus_distance", frame=f)

        cams[spec["name"]] = ob

    # --- timeline_markers 自动切镜 ---
    scene.timeline_markers.clear()
    for spec in CAMERA_SHOTS:
        mk = scene.timeline_markers.new(spec["marker"], frame=spec["start"])
        mk.camera = cams[spec["name"]]
    scene.camera = cams[CAMERA_SHOTS[0]["name"]]

    for spec in CAMERA_SHOTS:
        log("镜头 %-20s f%3d-%3d %4.0fmm f/%.1f  %s"
            % (spec["marker"], spec["start"], spec["end"], spec["lens"], spec["fstop"] or 0.0, spec["desc"]))
    if issues:
        for it in issues:
            log("!! 相机安全告警: %s" % it)
    else:
        log("6 台相机全部位于房间安全包围盒内, 且不钻工作台实体")
    return {"cameras": cams, "issues": issues}


# ----------------------------------------------------------------------------
#  渲染 / 色彩管理配置 (Blender 4.3 AgX + Cycles 自适应采样)
# ----------------------------------------------------------------------------
def setup_color_management(scene):
    vs = scene.view_settings
    try:
        scene.display_settings.display_device = "sRGB"
    except Exception as exc:
        log("显示设备设置失败: %s" % exc)
    for vt in ("AgX", "Filmic", "Standard"):
        try:
            vs.view_transform = vt
            break
        except Exception:
            continue
    for look in ("AgX - Medium High Contrast", "AgX - Base Contrast", "Medium High Contrast", "None"):
        try:
            vs.look = look
            break
        except Exception:
            continue
    vs.exposure = 0.0
    vs.gamma = 1.0
    log("色彩管理: view_transform=%s look=%s" % (vs.view_transform, vs.look))


def setup_cycles(scene):
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.device = "CPU"                        # 构建阶段固定 CPU; GPU 交给 src/render_film.py
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.01
    c.adaptive_min_samples = 24
    c.samples = 64
    c.max_bounces = 8
    c.diffuse_bounces = min(4, 8)
    c.glossy_bounces = min(4, 8)
    c.transmission_bounces = min(6, 8)
    c.volume_bounces = min(1, 8)
    c.transparent_max_bounces = min(8, 8)
    c.sample_clamp_indirect = 8.0
    c.use_denoising = True
    try:
        c.denoiser = "OPENIMAGEDENOISE"
        c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        c.denoising_prefilter = "ACCURATE"
    except Exception as exc:
        log("降噪配置回退: %s" % exc)
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "NONE"    # 后台构建绝不误用 Metal
    except Exception:
        pass

    r = scene.render
    r.resolution_x = 1920
    r.resolution_y = 1080
    r.resolution_percentage = 100
    r.fps = FS.FPS
    r.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = TOTAL
    scene.frame_set(1)
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.image_settings.compression = 15
    r.film_transparent = False
    r.use_persistent_data = True
    r.use_motion_blur = False
    r.filepath = "//output/final/frame_"
    log("Cycles: 1920x1080 samples=64(min 24) threshold=0.01 bounces=8 denoise=OIDN device=CPU")


def ensure_world(scene):
    world = scene.world
    created = False
    if world is None:
        world = bpy.data.worlds.new("SnowNightWorld")
        scene.world = world
        created = True
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    if bg is None:
        bg = nt.nodes.new("ShaderNodeBackground")
        out = nt.nodes.get("World Output") or nt.nodes.new("ShaderNodeOutputWorld")
        nt.links.new(bg.outputs[0], out.inputs[0])
    if created:
        bg.inputs[0].default_value = (0.020, 0.036, 0.078, 1.0)   # 窗外雪夜冷蓝
        bg.inputs[1].default_value = 0.35
    log("World: %s" % world.name)


# ----------------------------------------------------------------------------
#  主流程
# ----------------------------------------------------------------------------
def build(args):
    hero = args.hero
    scene = reset_scene()

    # --- 先建主角 + 礼物舞台 + 表演动画 (此时场景只有 ~60 个物体, acting 里的
    #     view_layer.update() 极快; 若先建 2800 个物体的圣诞工坊房间会慢 50 倍!) ---
    # 关键: 必须在导入 acting_act1 / acting_act2 之前装好 hero 模块 (red_octopus 时
    #       sys.modules["mod_maiyatang"] = mod_red_octopus 兼容垫片)
    mod_char = install_hero_module(hero)
    mod_props = import_module("mod_gifts_and_stage")
    if mod_char is None or mod_props is None:
        raise RuntimeError("主角模块 / mod_gifts_and_stage 不可用, 无法继续装配")
    char_assets = build_hero(mod_char, hero, scene)
    prop_assets = mod_props.build_gifts_and_stage(scene)
    log("%s 就绪: rig=%s (%d 根骨骼, %d 个网格)"
        % (HERO_LABEL[hero], char_assets["rig"].name, len(char_assets["rig"].data.bones),
           len(char_assets["meshes"])))
    log("礼物舞台就绪: %d 个对象" % len(prop_assets["collection"].objects))

    acting = run_acting(scene, char_assets, prop_assets, allow_baseline=not args.no_baseline)
    scene.frame_set(1)

    # --- 再复用百年玩具工坊资产 ---
    mod_room = import_module("mod_room")
    mod_wb = import_module("mod_workbench")
    mod_fest = import_module("mod_festive")
    room_info = call_builder(mod_room, "build_room", scene)
    wb_info = call_builder(mod_wb, "build_workbench", scene)
    fest_info = call_builder(mod_fest, "build_festive", scene)
    if room_info is None or wb_info is None or fest_info is None:
        log("!! 警告: 工坊资产未全部就绪, 工程将不完整")

    clean = clean_workbench(wb_info)
    lamp = relocate_banker_lamp(wb_info)
    dust = check_volume_dust()

    # --- 补光 + 情绪联动灯光 + 相机 + 渲染配置 ---
    hero_key = build_hero_key(scene, hero)
    mood_stat = apply_mood_lighting()
    cam_stat = build_cameras(scene)
    ensure_world(scene)
    setup_color_management(scene)
    setup_cycles(scene)

    # 场景内保留一份装配清单, 供 contact_audit / render_film 读取
    scene["film_title"] = "麦芽糖的圣诞礼物工坊 · Preparing Christmas Gifts"
    scene["film_hero"] = hero
    scene["film_hero_module"] = HERO_MODULE[hero]
    scene["film_mood"] = "f1..f%d 100%% / f%d burst %.2f" % (MOOD_BURST - 1, MOOD_BURST, MOOD_BOOST)
    scene["film_shots"] = ",".join("%s:%d-%d" % (s["marker"], s["start"], s["end"]) for s in CAMERA_SHOTS)
    scene["film_acting"] = "act1=%s act2=%s fallback=%s" % (acting["act1"], acting["act2"], acting["fallback"])
    scene["film_baseline"] = bool(acting["fallback"])

    bpy.context.view_layer.update()

    out = os.path.abspath(args.out)
    if args.no_save:
        log("--no-save: 未保存工程")
    else:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        try:
            bpy.ops.file.pack_all()
            log("已执行 bpy.ops.file.pack_all()")
        except Exception as exc:
            log("pack_all 告警: %s" % exc)
        bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
        log("工程已保存: %s" % out)

    log("=" * 72)
    log("装配完成: 主角=%s (%s) | 帧 1..%d @ %dfps, %d 台相机 / %d 个切镜标记"
        % (hero, HERO_LABEL[hero], TOTAL, FS.FPS, len(cam_stat["cameras"]), len(scene.timeline_markers)))
    log("  工作台隐藏对象 %d 个 | 联动灯 %d 盏 | 彩灯对象 %d 个 | 体积微尘材质 %d 个"
        % (len(clean["hidden_objects"]), len(mood_stat["lights"]), mood_stat["bulb_objects"], len(dust)))
    log("  acting: act1=%s act2=%s fallback=%s" % (acting["act1"], acting["act2"], acting["fallback"]))
    log("=" * 72)
    return {"scene": scene, "char": char_assets, "props": prop_assets,
            "acting": acting, "cameras": cam_stat}


def main():
    args = parse_args()
    build(args)


if __name__ == "__main__":
    main()
