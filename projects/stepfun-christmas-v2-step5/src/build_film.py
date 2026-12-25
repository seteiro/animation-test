# -*- coding: utf-8 -*-
"""build_film.py — 《抢救金勾大作战》v2 电影级七机位总装配。

纯 CPU 构建，绝不启用 GPU / Metal。装配顺序严格保持：
  A 清场与 Cycles CPU 安全配置 + Compositor 暖光柔晕/暗角
  B 双主角 + 高定互动舞台
  C 临时挂起 SUBSURF，执行 acting_act1 / acting_act2（缺失仅告警）
  D 恢复 SUBSURF，再构建 room / workbench / festive
  E 只隐藏核心舞台区冲突杂物，保护木桌、墙、壁炉、窗与圣诞树
  F 全屋戏剧化情绪灯光曲线
  G 七台动态电影相机 + timeline_markers 自动切镜 + NDC 审计
  H pack_all 并保存 stepfun_christmas_v2_short.blend
"""
from __future__ import annotations

import argparse
import importlib
import inspect
import math
import os
import sys
import time
import traceback

import bpy
from mathutils import Vector

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for _path in (_HERE, os.path.join(_HERE, "workshop_env")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import film_spec as FS  # noqa: E402

TOTAL = FS.FRAME_END
BENCH_Z = FS.BENCH_Z
ROOM_BOX = FS.ROOM_SAFE_BOUNDS
CORE_STAGE = (-0.85, 0.88, -0.02, 0.92, 0.805, 1.85)

# 工作台本体与家具保留；其余桌面旧道具只按“核心舞台区相交”条件隐藏。
KEEP_WORKBENCH_GROUPS = {"Workbench", "BenchVise", "BankerLamp"}
PROTECTED_NAME_PARTS = (
    "Room_", "Outdoor_", "FP_", "Window_", "FEST_Tree", "FEST_Star",
    "FEST_Ornament", "FEST_Bead", "FEST_Bough", "FEST_Stocking",
    "FEST_Garland", "FEST_Wreath", "FEST_LightString",
    "Hero_Step_", "StepBlob_", "DSWhale_", "Step_", "DS_", "Prop_",
    "Title_", "TokenMeter_", "GoldCheck_", "ResetRibbon_", "DeskTree_",
)

# 冻结剧情节点：危机 62% → 炸盒 82% → 满血 102% → 屏息 72% → 圣诞爆发 125%。
MOOD_KEYS = (
    (1, 0.62), (216, 0.62), (232, 0.82), (315, 0.82),
    (316, 1.02), (519, 1.02), (520, 0.72), (527, 0.72),
    (528, 1.25), (720, 1.25),
)
MOOD_BOUNDARY_FRAMES = {frame for frame, _ in MOOD_KEYS}

# 两大动作爆点的阻尼微震；位置/旋转均在相机局部 right/up 轴上。
# decay_frames 为指数衰减有效帧数，窗口内余下帧精确归零。
IMPACT_SHAKES = (
    dict(name="RESET_Slap", start=312, end=317, decay_frames=4,
         position=(0.0056, -0.0056, 0.0), rotation=(0.00424, -0.00424)),
    dict(name="Crown_Click_Stardust", start=528, end=534, decay_frames=5,
         position=(0.00636, -0.00636, 0.0), rotation=(0.00424, -0.00424)),
)
BREATH_POSITION_LIMIT = 0.0016  # 低于契约上限 0.0018m
BREATH_ROTATION_LIMIT = 0.00125  # 低于契约上限 0.0015rad


def log(message):
    print("[build_film] %s" % message, flush=True)


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    parser = argparse.ArgumentParser(description="装配《抢救金勾大作战》v2 七机位完整工程")
    parser.add_argument("--out", "--output", dest="out", default=FS.BLEND_PATH,
                        help="输出 .blend 路径（默认项目根目录 stepfun_christmas_v2_short.blend）")
    return parser.parse_args(argv)


def import_module(name):
    try:
        module = importlib.import_module(name)
        log("模块就绪: %s" % name)
        return module
    except Exception as exc:
        log("WARNING: 模块 %s 导入失败（%s: %s），将优雅降级。" %
            (name, type(exc).__name__, exc))
        return None


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "StepFunChristmasV2Short"
    scene.render.fps = FS.FPS
    scene.render.fps_base = 1.0
    scene.frame_start = FS.FRAME_START
    scene.frame_end = TOTAL
    scene.frame_set(FS.FRAME_START)
    log("默认场景已清空；时间轴 1..%d @ %dfps" % (TOTAL, FS.FPS))
    return scene


def setup_color_and_cycles(scene):
    """Step A：AgX + Cycles CPU 安全默认。"""
    view = scene.view_settings
    try:
        scene.display_settings.display_device = "sRGB"
    except Exception:
        pass
    view.view_transform = FS.RENDER_CFG["view_transform"]
    for look in (FS.RENDER_CFG["look"], "AgX - Base Contrast", "None"):
        try:
            view.look = look
            break
        except Exception:
            continue
    view.exposure = FS.RENDER_CFG["exposure"]
    view.gamma = 1.0

    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    cycles.device = "CPU"
    cycles.samples = FS.RENDER_CFG["samples_final"]
    cycles.use_adaptive_sampling = True
    cycles.adaptive_min_samples = FS.RENDER_CFG["adaptive_min_samples"]
    cycles.adaptive_threshold = FS.RENDER_CFG["adaptive_threshold"]
    cycles.max_bounces = FS.RENDER_CFG["max_bounces"]
    cycles.diffuse_bounces = 4
    cycles.glossy_bounces = 4
    cycles.transmission_bounces = 6
    cycles.volume_bounces = 1
    cycles.transparent_max_bounces = 8
    cycles.use_denoising = True
    try:
        cycles.denoiser = FS.RENDER_CFG["denoiser"]
        cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        cycles.denoising_prefilter = "ACCURATE"
    except Exception as exc:
        log("WARNING: 降噪配置回退（%s）" % exc)
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "NONE"
    except Exception as exc:
        log("WARNING: 无法强制 Cycles compute_device_type=NONE（%s）" % exc)

    render = scene.render
    render.resolution_x = FS.RENDER_CFG["res_x"]
    render.resolution_y = FS.RENDER_CFG["res_y"]
    render.resolution_percentage = 100
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.image_settings.color_depth = "8"
    render.image_settings.compression = 15
    render.film_transparent = False
    render.use_persistent_data = True
    render.use_motion_blur = False
    render.filepath = "//frames/frame_"
    log("色彩/渲染: AgX %s exposure=%.2f | Cycles CPU 64 samples (min 24), threshold %.2f, bounces 8, OIDN"
        % (view.look, view.exposure, cycles.adaptive_threshold))


def setup_cinematic_compositor(scene):
    """Step A2：AgX 之前的场景线性暖光柔晕 + 仅 10% 的四角压暗。"""
    scene.use_nodes = True
    scene.render.use_compositing = True
    tree = scene.node_tree
    if tree is None:
        raise RuntimeError("当前 Blender 未提供 scene.node_tree，无法构建 Compositor")

    # 重复总装时保持节点树干净，避免旧管线叠加。
    tree.nodes.clear()
    render_layers = tree.nodes.new("CompositorNodeRLayers")
    render_layers.name = "Render_Layers"
    render_layers.label = "Scene Linear · AgX Preserved"

    glare = tree.nodes.new("CompositorNodeGlare")
    glare.name = "Pixar_Warm_FogGlow"
    glare.label = "Warm Fog Glow · Restrained"
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    glare.threshold = 1.35
    glare.size = 7
    glare.mix = -0.72

    ellipse = tree.nodes.new("CompositorNodeEllipseMask")
    ellipse.name = "Cinema_Vignette_Mask"
    ellipse.label = "0.88 Ellipse"
    ellipse.mask_width = 0.88
    ellipse.mask_height = 0.88

    blur = tree.nodes.new("CompositorNodeBlur")
    blur.name = "Vignette_Feather"
    blur.label = "Relative Feather 0.28"
    blur.use_relative = True
    blur.filter_type = "GAUSS"
    # 4.3 的 size_x/size_y 是整数像素半径；相对模糊必须写 Size 输入。
    # 4.5 仍保留该输入，因此统一走 socket，避免 API 类型差异。
    size_socket = blur.inputs.get("Size")
    if size_socket is not None:
        size_socket.default_value = 0.28
    else:
        blur.size_x = 0.28
        blur.size_y = 0.28

    multiply = tree.nodes.new("CompositorNodeMixRGB")
    multiply.name = "Subtle_Vignette_Multiply"
    multiply.label = "Corners −10% Max"
    multiply.blend_type = "MULTIPLY"
    multiply.use_clamp = False
    multiply.inputs[0].default_value = 0.10

    composite = tree.nodes.new("CompositorNodeComposite")
    composite.name = "Composite_Output"
    composite.label = "Composite · AgX"

    # MULTIPLY 的 Fac=0.10：中心 mask=1 → 1.00；四角 mask=0 → 0.90。
    tree.links.new(render_layers.outputs["Image"], glare.inputs["Image"])
    tree.links.new(glare.outputs["Image"], multiply.inputs[1])
    tree.links.new(ellipse.outputs["Mask"], blur.inputs["Image"])
    tree.links.new(blur.outputs["Image"], multiply.inputs[2])
    tree.links.new(multiply.outputs["Image"], composite.inputs["Image"])

    # 简单从左到右排版，便于导演在合成器里一眼审计。
    for node, x in ((render_layers, -520), (glare, -280), (ellipse, -280),
                    (blur, -60), (multiply, 170), (composite, 410)):
        node.location = (x, 0 if node != ellipse else -220)

    report = {
        "nodes": [node.bl_idname for node in tree.nodes],
        "links": len(tree.links),
        "glare": {"type": glare.glare_type, "quality": glare.quality,
                  "threshold": glare.threshold, "size": glare.size, "mix": glare.mix},
        "vignette": {"width": ellipse.mask_width, "height": ellipse.mask_height,
                     "blur_relative": size_socket.default_value if size_socket is not None else blur.size_x,
                     "multiply_factor": multiply.inputs[0].default_value},
    }
    scene["film_compositor"] = (
        "FOG_GLOW HIGH threshold=1.35 size=7 mix=-0.72; "
        "Ellipse 0.88x0.88 + relative blur 0.28 + MULTIPLY 0.10"
    )
    log("Compositor: Render Layers → FOG_GLOW(HIGH,1.35,7,-0.72) → "
        "Ellipse 0.88² → Blur 0.28 → MULTIPLY 0.10 → Composite（AgX 保留）")
    return report


def build_heroes(scene):
    """Step B：先建主角与舞台，保证 acting 求解只面对约 150 个物体。"""
    duo_mod = import_module("mod_step_duo")
    stage_mod = import_module("mod_step_stage")
    if duo_mod is None or stage_mod is None:
        raise RuntimeError("mod_step_duo / mod_step_stage 不可用，无法继续总装配")
    duo = duo_mod.build_step_duo(scene)
    stage = stage_mod.build_step_stage(scene)

    # 兼容 acting 可能使用的常见 assets 键名；不改变两个模块的返回契约。
    duo_view = dict(duo)
    duo_view.update({
        "rig": duo["step_rig"],
        "step": duo["step_rig"],
        "whale": duo["whale_rig"],
        "meshes": {
            "step": duo["step_meshes"],
            "whale": duo["whale_meshes"],
            "step_meshes": duo["step_meshes"],
            "whale_meshes": duo["whale_meshes"],
        },
    })
    stage_view = dict(stage)
    stage_view["props"] = stage["objects"]
    stage_view["rig"] = duo["step_rig"]
    log("主角/舞台就绪: StepBlob=%d 骨骼, DSWhale=%d 骨骼, 舞台对象=%d, 星尘=%d"
        % (len(duo["step_rig"].data.bones), len(duo["whale_rig"].data.bones),
           len(stage["collection"].objects), len(stage["stardust"])))
    return duo, stage, duo_view, stage_view


def _merged_assets(duo, stage):
    merged = dict(stage)
    merged.update(duo)
    merged.update({
        "duo": duo, "char": duo, "characters": duo,
        "stage": stage, "props": stage["objects"], "prop_assets": stage,
        "rig": duo["step_rig"], "step": duo["step_rig"], "whale": duo["whale_rig"],
    })
    return merged


def _call_acting(fn, module_name, scene, duo, stage):
    """优先按 (scene, duo_assets, stage_assets)，并兼容 2/1 参数与关键字签名。"""
    merged = _merged_assets(duo, stage)
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(scene, duo, stage)

    params = list(signature.parameters.values())
    positional = [p for p in params if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    if len(positional) >= 3:
        return fn(scene, duo, stage)
    if len(positional) == 2:
        return fn(scene, merged)

    kwargs = {}
    values = {
        "scene": scene, "duo": duo, "duo_assets": duo, "char_assets": duo,
        "stage": stage, "stage_assets": stage, "prop_assets": stage,
        "props": stage["objects"], "assets": merged, "char": duo,
    }
    for param in params:
        if param.name in values and param.kind != param.VAR_POSITIONAL:
            kwargs[param.name] = values[param.name]
        elif param.default is param.empty:
            raise TypeError("%s 参数 %s 无法匹配总装配 assets" % (module_name, param.name))
    if kwargs:
        return fn(**kwargs)
    return fn(merged)


def run_acting(scene, duo, stage):
    """Step C：SUBSURF 视口细分临时挂起，acting 缺失/报错只告警不崩溃。"""
    report = {"act1": False, "act2": False, "errors": []}
    suspended = []
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        for modifier in obj.modifiers:
            if modifier.type == "SUBSURF" and modifier.show_viewport:
                modifier.show_viewport = False
                suspended.append(modifier)
    log("acting 求解提速: 临时挂起 %d 个 SUBSURF 视口细分" % len(suspended))
    try:
        for key, module_name, function_name in (
            ("act1", "acting_act1", "animate_act1"),
            ("act2", "acting_act2", "animate_act2"),
        ):
            module = import_module(module_name)
            fn = getattr(module, function_name, None) if module is not None else None
            if fn is None:
                message = "%s 尚未提供 %s()" % (module_name, function_name)
                report["errors"].append(message)
                log("WARNING: %s；该幕保持已有关键帧，继续装配。" % message)
                continue
            try:
                _call_acting(fn, module_name, scene, duo, stage)
                report[key] = True
                log("已执行 %s.%s(scene, duo_assets, stage_assets)" % (module_name, function_name))
            except Exception as exc:
                message = "%s.%s 抛出 %s: %s" % (module_name, function_name, type(exc).__name__, exc)
                report["errors"].append(message)
                log("WARNING: %s；继续装配。" % message)
                traceback.print_exc()
    finally:
        for modifier in suspended:
            modifier.show_viewport = True
        if suspended:
            bpy.context.view_layer.update()
        log("SUBSURF 视口细分已全部恢复: %d/%d" % (len(suspended), len(suspended)))
    log("acting 状态: act1_ok=%s, act2_ok=%s" % (report["act1"], report["act2"]))
    return report


def ensure_fallback_story_nodes(scene, stage, acting):
    """acting 全部缺失时，只补静态剧情节点，保证终幕道具与标题不会消失。

    这不是表演替代：不写角色骨骼、不伪造动作；仅让礼盒、RESET、树冠、晶体与标题
    在故事板中保持可读。一旦 acting_act1/act2 正常执行，本函数不会运行。
    """
    if acting["act1"] or acting["act2"]:
        return False
    stage_mod = import_module("mod_step_stage")
    if stage_mod is None:
        return False
    log("acting 两幕均缺失：启用静态剧情节点降级（不写角色表演）。")
    stage_mod.set_token_meter(stage, 1, 0.01, 0.0)
    stage_mod.set_token_meter(stage, 315, 0.01, 0.0)
    stage_mod.set_token_meter(stage, 316, 1.0, 1.0)
    stage_mod.set_token_meter(stage, TOTAL, 1.0, 1.0)
    stage_mod.set_reset_button(stage, 1, 0.0)
    stage_mod.set_reset_button(stage, 312, 1.0)
    stage_mod.set_reset_button(stage, TOTAL, 1.0)
    stage_mod.set_box_glow(stage, 1, 0.12)
    stage_mod.set_box_glow(stage, 222, 0.85)
    stage_mod.set_box_glow(stage, 232, 1.0)
    stage_mod.set_box_glow(stage, TOTAL, 0.45)
    stage_mod.set_gold_check_glow(stage, 1, 0.25)
    stage_mod.set_gold_check_glow(stage, 528, 1.2)
    stage_mod.set_gold_check_glow(stage, TOTAL, 0.8)
    stage_mod.set_reset_ribbon(stage, 1, 0.0)
    stage_mod.set_reset_ribbon(stage, 315, 0.0)
    stage_mod.set_reset_ribbon(stage, 316, 1.0)
    stage_mod.set_reset_ribbon(stage, 395, 0.0)
    stage_mod.set_reset_ribbon(stage, TOTAL, 0.0)
    stage_mod.set_tree_crown(stage, 1, 0.0)
    stage_mod.set_tree_crown(stage, 527, 0.0)
    stage_mod.set_tree_crown(stage, 528, 1.0)
    stage_mod.set_tree_crown(stage, TOTAL, 1.0)
    stage_mod.set_step5_cube(stage, 1, 0.0, 0.0, 0.0)
    stage_mod.set_step5_cube(stage, 547, 0.0, 0.0, 0.0)
    stage_mod.set_step5_cube(stage, 548, 1.0, 0.18, 0.62)
    stage_mod.set_step5_cube(stage, TOTAL, 1.0, 0.65, 1.0)
    cube = stage["objects"]["step5_cube"]
    for frame, location in ((1, FS.PROPS["step5_cube"]["start_pos"]),
                            (547, FS.PROPS["step5_cube"]["start_pos"]),
                            (548, FS.PROPS["step5_cube"]["finale_pos"]),
                            (TOTAL, FS.PROPS["step5_cube"]["finale_pos"])):
        cube.location = location
        cube.keyframe_insert("location", frame=frame)
    stage_mod.set_title_reveal(stage, 1, 0.0)
    stage_mod.set_title_reveal(stage, 643, 0.0)
    stage_mod.set_title_reveal(stage, 644, 1.0)
    stage_mod.set_title_reveal(stage, TOTAL, 1.0)
    stage_mod.set_tree_lighting(stage, 1, 0.72)
    stage_mod.set_tree_lighting(stage, 315, 0.80)
    stage_mod.set_tree_lighting(stage, 316, 1.02)
    stage_mod.set_tree_lighting(stage, 519, 1.02)
    stage_mod.set_tree_lighting(stage, 520, 0.72)
    stage_mod.set_tree_lighting(stage, 528, 1.25)
    stage_mod.set_tree_lighting(stage, TOTAL, 1.25)
    return True


def _key_root_transform(obj, frame, location, yaw):
    obj.location = location
    obj.rotation_euler = (0.0, 0.0, float(yaw))
    obj.keyframe_insert("location", frame=frame)
    obj.keyframe_insert("rotation_euler", frame=frame)


def _smooth_root_curves(obj):
    for curve in _iter_fcurves(obj):
        if curve.data_path not in {"location", "rotation_euler"}:
            continue
        for key in curve.keyframe_points:
            key.interpolation = "BEZIER"
            key.handle_left_type = "AUTO_CLAMPED"
            key.handle_right_type = "AUTO_CLAMPED"
        curve.update()


def ensure_missing_act2_fallback(scene, duo, stage, acting):
    """Act 2 缺失时补最小可读 blocking：骑鲸升空、按勾、抱勾落桌与终幕道具。

    只写根变换、少量表情/抱姿与剧情节点；不修改冻结模块。若 acting_act2 正常执行，
    本函数立即返回，绝不会覆盖正式 Act 2 表演。
    """
    if acting["act2"]:
        return False
    # acting_act2 可能在写键途中报错；先清除 361..720 的残留，再写最小 blocking，
    # 避免半套正式动作与降级根变换叠加。Act 1 的 f1..f360 全部保留。
    id_blocks = list(bpy.data.objects)
    id_blocks.extend(material.node_tree for material in bpy.data.materials if material.node_tree)
    id_blocks.extend(bpy.data.node_groups)
    removed_keys = 0
    for id_block in id_blocks:
        for curve in _iter_fcurves(id_block):
            stale = [key for key in curve.keyframe_points if key.co.x > FS.ACT1_END + 1e-6]
            for key in reversed(stale):
                curve.keyframe_points.remove(key)
                removed_keys += 1
            if stale:
                curve.update()
    log("acting_act2 缺失/失败：已清除 %d 个 f361..f720 残留关键帧。" % removed_keys)
    log("acting_act2 缺失：启用 Act 2 最小可读 blocking 降级（正式 Act 2 存在时不会运行）。")
    step = duo["step_rig"]
    whale = duo["whale_rig"]
    gold = stage["objects"]["gold_check"]

    whale_keys = (
        (361, (-0.200, 0.360, 0.980), 0.45),
        (378, (-0.180, 0.380, 0.950), 0.55),
        (404, (-0.120, 0.400, 0.980), 0.70),
        (436, (0.000, 0.450, 1.250), 1.10),
        (469, (0.150, 0.500, 1.450), 1.35),
        (528, (0.450, 0.540, 1.550), 1.55),
        (548, (0.250, 0.550, 1.350), 1.20),
        (584, (-0.120, 0.400, 1.050), 0.75),
        (612, (-0.280, 0.350, 1.020), 0.55),
        (700, (0.350, 0.500, 1.250), 0.90),
        (720, (0.450, 0.520, 1.280), 1.00),
    )
    step_keys = (
        (361, FS.HANDOFF_F360["step_pos"], FS.HANDOFF_F360["step_yaw"]),
        (404, (-0.120, 0.415, 1.090), 0.70),
        (436, (0.000, 0.465, 1.360), 1.10),
        (469, (0.150, 0.515, 1.560), 1.35),
        (528, (0.450, 0.555, 1.660), 1.55),
        (548, (0.250, 0.565, 1.460), 1.20),
        (584, (-0.160, 0.420, BENCH_Z), 0.05),
        (612, (-0.160, 0.420, BENCH_Z), 0.05),
        (700, (-0.160, 0.420, BENCH_Z), 0.05),
        (720, (-0.160, 0.420, BENCH_Z), 0.05),
    )
    for frame, location, yaw in whale_keys:
        _key_root_transform(whale, frame, location, yaw)
    for frame, location, yaw in step_keys:
        _key_root_transform(step, frame, location, yaw)

    gold_keys = (
        (361, FS.HANDOFF_F360["gold_check_pos"], FS.HANDOFF_F360["gold_check_rot"]),
        (404, (-0.120, 0.330, 1.150), (0.0, 0.0, -0.18)),
        (436, (0.000, 0.390, 1.420), (0.0, 0.0, -0.18)),
        (528, FS.PROPS["gold_check"]["socket_click_pos"], (0.0, 0.0, 0.0)),
        (548, (0.250, 0.480, 1.520), (0.0, 0.0, -0.18)),
        (584, FS.PROPS["gold_check"]["finale_hug_pos"], (0.0, 0.0, -0.18)),
        (612, FS.PROPS["gold_check"]["finale_hug_pos"], (0.0, 0.0, -0.18)),
        (700, FS.PROPS["gold_check"]["finale_hug_pos"], (0.0, 0.0, -0.18)),
        (720, FS.PROPS["gold_check"]["finale_hug_pos"], (0.0, 0.0, -0.18)),
    )
    for frame, location, rotation in gold_keys:
        gold.location = location
        gold.rotation_euler = rotation
        gold.keyframe_insert("location", frame=frame)
        gold.keyframe_insert("rotation_euler", frame=frame)

    duo_mod = import_module("mod_step_duo")
    if duo_mod is not None:
        duo_mod.set_step_expression(duo, 361, 3, blink=0.0, blush=0.90)
        duo_mod.set_step_expression(duo, 436, 3, blink=0.0, blush=0.95)
        duo_mod.set_step_expression(duo, 528, 3, blink=0.0, blush=1.0)
        duo_mod.set_step_expression(duo, 584, 2, blink=0.0, blush=1.0)
        duo_mod.set_step_expression(duo, 612, 4, blink=0.0, blush=1.0)
        duo_mod.set_step_expression(duo, 720, 4, blink=0.0, blush=1.0)
        duo_mod.set_whale_expression(duo, 361, 0, blink=0.0, aura=0.40)
        duo_mod.set_whale_expression(duo, 436, 0, blink=0.0, aura=0.75)
        duo_mod.set_whale_expression(duo, 584, 0, blink=0.0, aura=0.80)
        duo_mod.set_whale_expression(duo, 612, 2, blink=0.0, aura=0.90)
        duo_mod.set_whale_expression(duo, 720, 2, blink=0.0, aura=0.85)
        duo_mod.pose_step_hug_badge(step, 584)
        duo_mod.pose_step_hug_badge(step, 720)

    stage_mod = import_module("mod_step_stage")
    if stage_mod is not None:
        stage_mod.set_reset_ribbon(stage, 361, 1.0)
        stage_mod.set_reset_ribbon(stage, 395, 0.0)
        stage_mod.set_reset_ribbon(stage, TOTAL, 0.0)
        stage_mod.set_tree_crown(stage, 361, 0.0)
        stage_mod.set_tree_crown(stage, 527, 0.0)
        stage_mod.set_tree_crown(stage, 528, 1.0)
        stage_mod.set_tree_crown(stage, TOTAL, 1.0)
        stage_mod.set_step5_cube(stage, 361, 0.0, 0.0, 0.0)
        stage_mod.set_step5_cube(stage, 547, 0.0, 0.0, 0.0)
        stage_mod.set_step5_cube(stage, 548, 1.0, 0.18, 0.62)
        stage_mod.set_step5_cube(stage, TOTAL, 1.0, 0.65, 1.0)
        cube = stage["objects"]["step5_cube"]
        for frame, location in ((361, FS.PROPS["step5_cube"]["start_pos"]),
                                (547, FS.PROPS["step5_cube"]["start_pos"]),
                                (548, FS.PROPS["step5_cube"]["finale_pos"]),
                                (TOTAL, FS.PROPS["step5_cube"]["finale_pos"])):
            cube.location = location
            cube.keyframe_insert("location", frame=frame)
        stage_mod.set_title_reveal(stage, 361, 0.0)
        stage_mod.set_title_reveal(stage, 643, 0.0)
        stage_mod.set_title_reveal(stage, 644, 1.0)
        stage_mod.set_title_reveal(stage, TOTAL, 1.0)
        stage_mod.set_tree_lighting(stage, 361, 0.80)
        stage_mod.set_tree_lighting(stage, 519, 1.02)
        stage_mod.set_tree_lighting(stage, 520, 0.72)
        stage_mod.set_tree_lighting(stage, 528, 1.25)
        stage_mod.set_tree_lighting(stage, TOTAL, 1.25)
        stage_mod.set_gold_check_glow(stage, 361, 0.65)
        stage_mod.set_gold_check_glow(stage, 528, 1.20)
        stage_mod.set_gold_check_glow(stage, 584, 0.90)
        stage_mod.set_gold_check_glow(stage, TOTAL, 0.80)

    for obj in (step, whale, gold, stage["objects"]["step5_cube"]):
        _smooth_root_curves(obj)
    scene.frame_set(FS.FRAME_START)
    return True


def build_workshop(scene):
    """Step D：表演关键帧完成后才构建房间、工作台与圣诞装饰。"""
    room_mod = import_module("workshop_env.mod_room")
    workbench_mod = import_module("workshop_env.mod_workbench")
    festive_mod = import_module("workshop_env.mod_festive")
    infos = {}
    for key, module, function in (
        ("room", room_mod, "build_room"),
        ("workbench", workbench_mod, "build_workbench"),
        ("festive", festive_mod, "build_festive"),
    ):
        if module is None:
            log("WARNING: %s 模块缺失，工坊可能不完整。" % key)
            continue
        try:
            infos[key] = getattr(module, function)(scene)
            log("工坊模块完成: %s.%s()" % (module.__name__, function))
        except Exception as exc:
            log("WARNING: %s.%s() 失败（%s: %s），继续装配。" %
                (module.__name__, function, type(exc).__name__, exc))
            traceback.print_exc()
    return infos


def _world_bbox(obj):
    if obj.type not in {"MESH", "CURVE", "FONT"} or not getattr(obj, "bound_box", None):
        return None
    points = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    return (Vector(tuple(min(p[i] for p in points) for i in range(3))),
            Vector(tuple(max(p[i] for p in points) for i in range(3))))


def _intersects_core(bounds):
    if bounds is None:
        return False
    lo, hi = bounds
    x0, x1, y0, y1, z0, z1 = CORE_STAGE
    return not (hi.x < x0 or lo.x > x1 or hi.y < y0 or lo.y > y1 or hi.z < z0 or lo.z > z1)


def _protected_object(obj, protected_groups):
    if obj.name in protected_groups:
        return True
    return any(part in obj.name for part in PROTECTED_NAME_PARTS)


def clean_desktop(scene, workshop):
    """Step E：只隐藏与核心舞台相交的旧桌面杂物，绝不误伤主体/房间/壁炉/窗/大圣诞树。"""
    bpy.context.view_layer.update()
    protected_groups = set()
    wb_info = workshop.get("workbench") or {}
    for group_name in KEEP_WORKBENCH_GROUPS:
        group = (wb_info.get("groups") or {}).get(group_name) or {}
        protected_groups.update(group.get("objects") or [])
        if group.get("root"):
            protected_groups.add(group["root"])

    candidates = []
    for collection_name in ("Hero_Workbench", "Festive_Decor"):
        collection = bpy.data.collections.get(collection_name)
        if collection:
            candidates.extend(collection.all_objects)

    hidden = []
    skipped_protected = 0
    for obj in candidates:
        if _protected_object(obj, protected_groups):
            skipped_protected += 1
            continue
        if _intersects_core(_world_bbox(obj)):
            obj.hide_render = True
            obj.hide_viewport = True
            hidden.append(obj.name)
    log("智能桌面清场: 隐藏冲突物体 %d 个；保留受保护对象 %d 个" % (len(hidden), skipped_protected))
    if hidden:
        log("  隐藏清单: %s" % ", ".join(hidden[:24]) + (" ..." if len(hidden) > 24 else ""))
    return hidden


def trim_finale_upper_frame(scene):
    """Shot7 电影裁切：仅终幕隐藏顶部木梁/天花与斜灯串，不隐藏墙体或任何主体。"""
    trimmed = []
    for obj in bpy.data.objects:
        if not (obj.name == "Room_Ceiling" or obj.name.startswith("Room_Beams_")
                or obj.name.startswith("FEST_LightString")):
            continue
        for frame, hidden in ((FS.SHOTS[-1]["start"] - 1, False),
                              (FS.SHOTS[-1]["start"], True)):
            obj.hide_render = hidden
            obj.hide_viewport = hidden
            obj.keyframe_insert("hide_render", frame=frame)
            obj.keyframe_insert("hide_viewport", frame=frame)
        for curve in _iter_fcurves(obj):
            if curve.data_path in {"hide_render", "hide_viewport"}:
                for key in curve.keyframe_points:
                    key.interpolation = "CONSTANT"
                curve.update()
        trimmed.append(obj.name)
    log("终幕上部裁切: f637 起隐藏 %d 个木梁/天花/斜灯串对象（含 Room_Beams_Diagonal 与两条 FEST_LightString，墙体与主体保留）。" % len(trimmed))
    return trimmed


def ensure_world(scene):
    world = scene.world
    if world is None:
        world = bpy.data.worlds.new("ChristmasSnowNightWorld")
        scene.world = world
    world.use_nodes = True
    nodes = world.node_tree.nodes
    background = nodes.get("Background")
    if background is None:
        background = nodes.new("ShaderNodeBackground")
        output = nodes.get("World Output") or nodes.new("ShaderNodeOutputWorld")
        world.node_tree.links.new(background.outputs[0], output.inputs[0])
    background.inputs[0].default_value = (0.012, 0.022, 0.055, 1.0)
    background.inputs[1].default_value = 0.28
    log("World: %s（冷蓝雪夜环境）" % world.name)


def _ensure_collection(scene, name):
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
        scene.collection.children.link(collection)
    return collection


def _aim_rotation(location, target):
    return (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()


def build_fill_lights(scene):
    """Step F-1：右前上方暖白 Hero Key + 左后柔冷 Hero Rim，保证脸、Logo 与文字通透。"""
    collection = _ensure_collection(scene, "Film_Lights")
    specs = (
        ("Light_HeroKey", (1.15, -0.95, 1.78), (-0.02, 0.38, 1.02),
         65.0, (1.0, 0.93, 0.82), 1.35, 0.90),
        ("Light_HeroRim", (-1.10, 0.78, 1.62), (0.02, 0.40, 1.04),
         55.0, (0.62, 0.78, 1.0), 1.10, 0.75),
    )
    lights = []
    for name, location, target, energy, color, size_x, size_y in specs:
        data = bpy.data.lights.new(name, "AREA")
        data.shape = "RECTANGLE"
        data.size = size_x
        data.size_y = size_y
        data.energy = energy
        data.color = color
        obj = bpy.data.objects.new(name, data)
        collection.objects.link(obj)
        obj.location = location
        obj.rotation_euler = _aim_rotation(location, target)
        obj["film_light"] = name
        lights.append(obj)
        log("%s: loc=%s energy=%.1fW size=%.2fx%.2f color=%s" %
            (name, location, energy, size_x, size_y, color))
    return lights


def _iter_fcurves(id_data):
    animation = getattr(id_data, "animation_data", None)
    if animation is None or animation.action is None:
        return []
    action = animation.action
    try:
        return list(action.fcurves)
    except Exception:
        pass
    curves = []
    for layer in getattr(action, "layers", []):
        for strip in getattr(layer, "strips", []):
            for bag in getattr(strip, "channelbags", []):
                curves.extend(list(bag.fcurves))
    return curves


def _find_fcurve(id_data, data_path, index=None):
    for curve in _iter_fcurves(id_data):
        if curve.data_path == data_path and (index is None or curve.array_index == index):
            return curve
    return None


def _remove_fcurve(id_data, curve):
    animation = getattr(id_data, "animation_data", None)
    if animation is None or animation.action is None:
        return
    try:
        animation.action.fcurves.remove(curve)
    except Exception:
        try:
            _iter_fcurves(id_data).remove(curve)
        except Exception:
            pass


def _mood(frame):
    if frame <= 216:
        return 0.62
    if frame <= 315:
        # f217..f231 为危机→炸盒的短过渡；f232 起严格 82%。
        if frame < 232:
            t = (frame - 216) / 16.0
            return 0.62 + 0.20 * t
        return 0.82
    if frame <= 519:
        return 1.02
    if frame <= 527:
        return 0.72
    return 1.25


def _source_curve_value(curve, frame):
    if curve is None:
        return None
    # mod_room 的曲线带 CYCLES；mod_festive 的短曲线手动循环，
    # 避免 30 秒长片在 f241 之后火光/灯珠闪烁突然定格。
    has_cycles = any(modifier.type == "CYCLES" for modifier in curve.modifiers)
    if not has_cycles:
        points = curve.keyframe_points
        if len(points) >= 2:
            fmin = min(point.co.x for point in points)
            fmax = max(point.co.x for point in points)
            if fmax <= 241.0 and fmax > fmin:
                frame = fmin + (frame - fmin) % (fmax - fmin)
    return float(curve.evaluate(frame))


def _mood_rekey(id_block, data_path, index, base_value, source_values=None, step=3,
                hero_fill=False):
    """保留原闪烁细节，再乘以冻结的五段式情绪曲线。"""
    frames = set(range(1, TOTAL + 1, step))
    frames.update(MOOD_BOUNDARY_FRAMES)
    frames.update((216, 217, 231, 232, 315, 316, 519, 520, 527, 528, TOTAL))
    for frame in sorted(frames):
        source = source_values.get(frame, base_value) if source_values is not None else base_value
        factor = _mood(frame)
        if hero_fill:
            # 电影补光不参与室内灯具的断电压暗，仅做极轻微呼吸，确保脸与文字可读。
            factor = 0.88 + 0.12 * factor
        value = float(source) * factor
        if index is None or data_path == "energy":
            setattr(id_block, data_path, value)
            id_block.keyframe_insert(data_path, frame=frame)
        else:
            channels = list(getattr(id_block, data_path))
            channels[index] = value
            setattr(id_block, data_path, channels)
            id_block.keyframe_insert(data_path, index=index, frame=frame)
    curve = _find_fcurve(id_block, data_path, index)
    if curve is not None:
        for key in curve.keyframe_points:
            key.interpolation = "BEZIER"
            key.handle_left_type = "AUTO_CLAMPED"
            key.handle_right_type = "AUTO_CLAMPED"
            # f528 的 72%→125% 是一帧爆发，不做长慢渐变。
            if int(round(key.co.x)) in (527, 528):
                key.interpolation = "CONSTANT"
        curve.update()
    return curve


def apply_mood_lighting(scene):
    """Step F-2：冻结五段式全屋情绪灯光；窗外冷蓝 SUN 保持不变。"""
    light_names = []
    bulb_count = 0
    for obj in bpy.data.objects:
        if obj.type != "LIGHT":
            continue
        if obj.data.type == "SUN":
            continue
        source = _find_fcurve(obj.data, "energy", 0)
        base = float(obj.data.energy)
        sample_frames = set(range(1, TOTAL + 1, 3))
        sample_frames.update(MOOD_BOUNDARY_FRAMES)
        sample_frames.update((216, 217, 231, 232, 315, 316, 519, 520, 527, 528, TOTAL))
        source_values = {frame: _source_curve_value(source, frame)
                         for frame in sample_frames} if source is not None else None
        _remove_fcurve(obj.data, source)
        _mood_rekey(obj.data, "energy", 0, base, source_values, step=3,
                    hero_fill=obj.name in {"Light_HeroKey", "Light_HeroRim"})
        light_names.append(obj.name)

    for obj in bpy.data.objects:
        if obj.type != "MESH" or not obj.name.startswith(("FEST_TreeLight", "FEST_GarlandLight")):
            continue
        source = _find_fcurve(obj, "color", 3)
        base = float(obj.color[3])
        sample_frames = set(range(1, TOTAL + 1, 6))
        sample_frames.update(MOOD_BOUNDARY_FRAMES)
        sample_frames.update((216, 217, 231, 232, 315, 316, 519, 520, 527, 528, TOTAL))
        source_values = {frame: _source_curve_value(source, frame)
                         for frame in sample_frames} if source is not None else None
        _remove_fcurve(obj, source)
        _mood_rekey(obj, "color", 3, base, source_values, step=6)
        bulb_count += 1

    # 树顶星与火焰自发光材质做同样的情绪乘数；BulbGlow 已由 object.color 联动。
    material_names = []
    for material in bpy.data.materials:
        if material.name not in {"FEST_StarGold", "FEST_Flame"}:
            continue
        if material.node_tree is None:
            continue
        for node in material.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                socket = node.inputs.get("Emission Strength")
            elif node.type == "EMISSION":
                socket = node.inputs.get("Strength")
            else:
                continue
            if socket is None:
                continue
            if socket.is_linked:
                source_socket = socket.links[0].from_socket
                multiply = material.node_tree.nodes.new("ShaderNodeMath")
                multiply.name = "Film_Mood_Multiply"
                multiply.operation = "MULTIPLY"
                material.node_tree.links.new(source_socket, multiply.inputs[0])
                material.node_tree.links.new(multiply.outputs[0], socket)
                mood_socket = multiply.inputs[1]
            else:
                mood_socket = socket
            for frame, factor in MOOD_KEYS:
                mood_socket.default_value = float(factor)
                mood_socket.keyframe_insert("default_value", frame=frame)
            curve = _find_fcurve(mood_socket.id_data, mood_socket.path_from_id("default_value"))
            if curve is not None:
                for key in curve.keyframe_points:
                    key.interpolation = "BEZIER"
                    key.handle_left_type = "AUTO_CLAMPED"
                    key.handle_right_type = "AUTO_CLAMPED"
                    if int(round(key.co.x)) in (527, 528):
                        key.interpolation = "CONSTANT"
                curve.update()
            material_names.append(material.name)
            break
    log("情绪灯光: %d 盏灯联动, %d 颗树/花环灯珠, 自发光材质 %s" %
        (len(light_names), bulb_count, material_names))
    log("  情绪曲线: f1..216=62% | f232..315=82% | f316..519=102% | f520..527=72% | f528..720=125%")
    return {"lights": light_names, "bulbs": bulb_count, "materials": material_names}


# 七台相机全部位于 -Y 安全侧；Shot7 使用 35mm + 70mm 大幅面，严格单调 -Y 拉远。
# 焦点不使用手写估值：build_cameras 会逐帧读取双主角 evaluated body center，
# 把 focus_distance 精确写到双主角实际距离均值，避免浅景深下主角失焦。
CAMERA_SHOTS = [
    dict(name="Cam_Shot1", start=1, end=96, lens=38.0, sensor=36.0, fstop=2.4,
         desc="低机位仰拍 0.82m 高塔空卡槽，随后下摇跟拍团子冲刺抱勾",
         keys=[(1, (-0.86, -1.30, 0.94), (0.16, 0.52, 1.27)),
               (34, (-0.66, -1.38, 0.94), (0.16, 0.52, 1.27)),
               (48, (-0.40, -1.30, 0.98), (0.00, 0.44, 1.20)),
               (72, (-0.34, -1.12, 1.01), (-0.20, 0.39, 0.97)),
               (96, (-0.28, -1.08, 1.03), (-0.20, 0.39, 0.97))],
         lens_keys=[(1, 36.0), (34, 36.0), (48, 36.0), (72, 39.0), (96, 40.0)]),
    dict(name="Cam_Shot2", start=97, end=216, lens=36.0, sensor=36.0, fstop=2.2,
         desc="横移扛勾冲刺；起跳最高点与树顶空槽同框；金帽扣扁后温柔推进委屈泪目特写",
         keys=[(97, (-0.30, -1.38, 1.02), (-0.14, 0.40, 1.02)),
               (142, (0.02, -1.70, 0.96), (0.22, 0.46, 1.24)),
               (158, (0.08, -1.76, 0.97), (0.26, 0.46, 1.30)),
               (166, (0.10, -1.74, 1.00), (0.28, 0.46, 1.32)),
               (176, (0.08, -1.48, 1.00), (0.24, 0.43, 1.12)),
               (186, (0.08, -1.34, 1.00), (0.22, 0.43, 1.04)),
               (198, (0.08, -1.22, 1.01), (0.22, 0.43, 1.00)),
               (216, (0.08, -1.14, 1.02), (0.22, 0.43, 0.98))],
         lens_keys=[(97, 36.0), (166, 36.0), (176, 38.0), (190, 40.0), (216, 42.0)]),
    dict(name="Cam_Shot3", start=217, end=360, lens=36.0, sensor=36.0, fstop=2.4,
         desc="贴脸拍礼盒炸盖与蓝鲸翻滚；RESET 按钮微距拍压；再回拉击掌",
         keys=[(217, (-0.20, -1.28, 1.30), (-0.05, 0.45, 1.12)),
               (232, (-0.22, -1.24, 1.32), (-0.12, 0.45, 1.14)),
               (236, (-0.22, -1.32, 1.38), (-0.05, 0.44, 1.22)),
               (240, (-0.15, -1.30, 1.40), (0.00, 0.44, 1.25)),
               (244, (-0.18, -1.26, 1.34), (-0.02, 0.44, 1.22)),
               (248, (-0.05, -1.18, 1.20), (0.06, 0.42, 1.18)),
               (252, (0.05, -1.10, 1.08), (0.12, 0.40, 1.16)),
               (272, (0.06, -1.05, 1.00), (0.10, 0.40, 1.10)),
               (294, (0.48, -0.82, 1.04), (0.06, 0.30, 1.04)),
               (312, (0.55, -0.74, 1.01), (0.05, 0.26, 0.96)),
               (316, (0.28, -0.86, 1.04), (0.00, 0.34, 1.03)),
               (322, (-0.08, -1.04, 1.10), (0.02, 0.36, 1.02)),
               (342, (-0.06, -1.14, 1.18), (0.00, 0.38, 1.02)),
               (360, (0.02, -1.24, 1.20), (0.02, 0.40, 1.02))],
         lens_keys=[(217, 36.0), (232, 36.0), (236, 30.0), (244, 30.0),
                    (248, 33.0), (252, 36.0), (360, 36.0)]),
    dict(name="Cam_Shot4", start=361, end=468, lens=34.0, sensor=36.0, fstop=2.8,
         desc="柔和轨道式抬升滑移，宽收团子、宽背大肥鱼与树顶卡槽",
         keys=[(361, (-0.24, -1.46, 1.02), (-0.10, 0.40, 1.15)),
               (384, (-0.18, -1.50, 1.02), (-0.06, 0.40, 1.23)),
               (404, (-0.16, -1.54, 1.08), (-0.04, 0.39, 1.35)),
               (420, (-0.10, -1.62, 1.22), (-0.04, 0.36, 1.45)),
               (436, (-0.05, -1.70, 1.38), (0.02, 0.37, 1.55)),
               (452, (0.05, -1.76, 1.56), (0.12, 0.38, 1.62)),
               (468, (0.18, -1.82, 1.74), (0.26, 0.42, 1.65))]),
    dict(name="Cam_Shot5", start=469, end=556, lens=34.0, sensor=36.0, fstop=2.8,
         desc="高机位树顶冲刺；宽收骑鲸双主角与卡槽，慢动作按勾后微拉展示星尘",
         keys=[(469, (0.62, -1.66, 2.50), (0.28, 0.54, 1.50)),
               (519, (0.46, -1.48, 2.34), (0.40, 0.54, 1.54)),
               (520, (0.45, -1.47, 2.33), (0.41, 0.54, 1.54)),
               (527, (0.34, -1.28, 2.14), (0.42, 0.54, 1.56)),
               (528, (0.34, -1.28, 2.14), (0.42, 0.54, 1.56)),
               (540, (0.42, -1.44, 2.28), (0.40, 0.56, 1.56)),
               (556, (0.66, -1.70, 2.50), (0.34, 0.58, 1.56))]),
    dict(name="Cam_Shot6", start=557, end=636, lens=32.0, sensor=36.0, fstop=2.0,
         desc="温柔推近团子喜极而泣；32mm 与注视点微抬完整保住后景晶体顶边",
         keys=[(557, (-0.18, -1.72, 1.05), (0.10, 0.42, 1.40)),
               (584, (-0.18, -1.60, 0.96), (-0.02, 0.42, 1.24)),
               (594, (-0.17, -1.56, 0.95), (-0.01, 0.42, 1.25)),
               (612, (-0.16, -1.52, 0.94), (-0.03, 0.43, 1.24)),
               (636, (-0.14, -1.48, 0.92), (-0.03, 0.43, 1.24))]),
    dict(name="Cam_Shot7", start=637, end=720, lens=35.0, sensor=70.0, fstop=5.6,
         desc="大摇臂严格单调 -1.32→-1.94 收紧拉远，放大双主角、0.82m 树、晶体与双标题",
         keys=[(637, (0.24, -1.32, 1.30), (0.42, 0.86, 1.40)),
               (700, (0.24, -1.70, 1.30), (0.42, 0.86, 1.40)),
               (720, (0.24, -1.94, 1.30), (0.42, 0.86, 1.40))],
         shift_x=0.03, shift_y=-0.10),
]


def _set_bezier_keyframes(*id_blocks):
    """所有相机/注视点曲线统一 AUTO_CLAMPED，避免密集呼吸键产生过冲。"""
    for id_block in id_blocks:
        for curve in _iter_fcurves(id_block):
            for key in curve.keyframe_points:
                key.interpolation = "BEZIER"
                key.handle_left_type = "AUTO_CLAMPED"
                key.handle_right_type = "AUTO_CLAMPED"
            curve.update()


def _breath_envelope(frame):
    """撞击前后 6 帧平滑关闭呼吸，保证爆点首帧幅度可复现。"""
    envelope = 1.0
    for impact in IMPACT_SHAKES:
        if impact["start"] <= frame <= impact["end"]:
            return 0.0
        distance = min(abs(frame - impact["start"]), abs(frame - impact["end"]))
        if distance <= 6:
            envelope = min(envelope, 0.5 - 0.5 * math.cos(math.pi * distance / 6.0))
    return envelope


def _raw_breath(frame, shot_index, start, end):
    """每镜头独立相位的低频非周期复合正弦；返回局部位置与 yaw/pitch。"""
    span = max(end - start, 1)
    t = frame - start
    phase = 0.79 + shot_index * 1.37

    def wave(cycles, offset):
        return math.sin(2.0 * math.pi * cycles * t / span + phase + offset)

    position = Vector((
        0.55 * wave(0.73, 0.0) + 0.45 * wave(1.91, 1.1),
        0.50 * wave(0.61, 1.7) + 0.50 * wave(1.63, 0.4),
        0.42 * wave(0.89, 2.2) + 0.58 * wave(2.17, 0.8),
    ))
    rotation = (
        0.58 * wave(0.67, 0.3) + 0.42 * wave(1.79, 1.9),
        0.55 * wave(0.83, 2.4) + 0.45 * wave(2.03, 0.9),
    )
    return position, rotation


def _impact_envelope(frame, impact):
    if frame < impact["start"] or frame > impact["end"]:
        return 0.0
    step = frame - impact["start"]
    if step >= impact["decay_frames"]:
        return 0.0
    return math.exp(-4.0 * step / float(impact["decay_frames"]))


def _bake_camera_micro_motion(scene, camera, aim, spec, shot_index):
    """烘焙 Shot1–6 呼吸与两次撞击；Shot7 绝不调用此函数。"""
    base_states = []
    for frame in range(spec["start"], spec["end"] + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        base_states.append((frame, camera.location.copy(), aim.location.copy(),
                            camera.matrix_world.to_quaternion().copy()))

    raw_states = []
    max_position = 0.0
    max_rotation = 0.0
    for frame, _, _, _ in base_states:
        position, rotation = _raw_breath(frame, shot_index, spec["start"], spec["end"])
        envelope = _breath_envelope(frame)
        position *= envelope
        rotation = (rotation[0] * envelope, rotation[1] * envelope)
        max_position = max(max_position, position.length)
        max_rotation = max(max_rotation, math.hypot(*rotation))
        raw_states.append((frame, position, rotation))

    position_scale = BREATH_POSITION_LIMIT / max_position if max_position > 1e-12 else 0.0
    rotation_scale = BREATH_ROTATION_LIMIT / max_rotation if max_rotation > 1e-12 else 0.0

    for (frame, base_camera, base_aim, _), (_, raw_position, raw_rotation) in zip(base_states, raw_states):
        local_position = raw_position * position_scale
        yaw = raw_rotation[0] * rotation_scale
        pitch = raw_rotation[1] * rotation_scale
        for impact in IMPACT_SHAKES:
            envelope = _impact_envelope(frame, impact)
            if envelope > 0.0:
                local_position += Vector(impact["position"]) * envelope
                yaw += impact["rotation"][0] * envelope
                pitch += impact["rotation"][1] * envelope

        quaternion = base_states[frame - spec["start"]][3]
        right = quaternion @ Vector((1.0, 0.0, 0.0))
        up = quaternion @ Vector((0.0, 1.0, 0.0))
        forward = quaternion @ Vector((0.0, 0.0, -1.0))
        world_position = right * local_position.x + up * local_position.y + forward * local_position.z
        distance = (base_aim - base_camera).length
        # 注视点同步跟随位置偏移，使位移本身不额外改变构图角度；
        # 右侧/上侧目标偏移再精确产生 yaw/pitch 微震。
        aim_offset = (world_position + right * (distance * math.tan(yaw)) +
                      up * (distance * math.tan(pitch)))
        camera.location = base_camera + world_position
        camera.keyframe_insert("location", frame=frame)
        aim.location = base_aim + aim_offset
        aim.keyframe_insert("location", frame=frame)

    _set_bezier_keyframes(camera, aim)

    # 实测 evaluated transform，而不是只报告设计值。
    breath_position = 0.0
    breath_rotation = 0.0
    shot_impacts = [impact for impact in IMPACT_SHAKES
                    if impact["start"] <= spec["end"] and impact["end"] >= spec["start"]]
    impact_measured = {impact["name"]: {"position": 0.0, "rotation": 0.0}
                       for impact in shot_impacts}
    active_impact_frames = {impact["name"]: set(range(impact["start"], impact["start"] + impact["decay_frames"]))
                            for impact in shot_impacts}
    for frame, base_camera, _, base_quaternion in base_states:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        position_delta = (camera.location - base_camera).length
        current_quaternion = camera.matrix_world.to_quaternion()
        rotation_delta = base_quaternion.rotation_difference(current_quaternion).angle
        in_impact = False
        for impact in shot_impacts:
            if frame in active_impact_frames[impact["name"]]:
                in_impact = True
                measured = impact_measured[impact["name"]]
                measured["position"] = max(measured["position"], position_delta)
                measured["rotation"] = max(measured["rotation"], rotation_delta)
        if not in_impact:
            breath_position = max(breath_position, position_delta)
            breath_rotation = max(breath_rotation, rotation_delta)

    return {
        "shot": spec["name"],
        "frames": len(base_states),
        "breath_position_m": breath_position,
        "breath_rotation_rad": breath_rotation,
        "impacts": impact_measured,
    }


def _inside_room(point, margin=0.0):
    return (ROOM_BOX["x_min"] + margin <= point[0] <= ROOM_BOX["x_max"] - margin and
            ROOM_BOX["y_min"] + margin <= point[1] <= ROOM_BOX["y_max"] - margin and
            ROOM_BOX["z_min"] + margin <= point[2] <= ROOM_BOX["z_max"] - margin)


def _body_focus_center(obj):
    """返回经骨骼/修改器求值后的主角 body 世界包围盒中心；隐藏身体返回 None。"""
    if obj is None or obj.type != "MESH" or obj.hide_render:
        return None
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    if evaluated is None or not getattr(evaluated, "bound_box", None):
        return None
    world_scale = evaluated.matrix_world.to_scale()
    if max(abs(value) for value in world_scale) < 0.01:
        return None
    corners = [evaluated.matrix_world @ Vector(corner) for corner in evaluated.bound_box]
    return sum(corners, Vector((0.0, 0.0, 0.0))) / len(corners)


def apply_precision_focus(scene, cameras):
    """逐帧把焦点放到双主角 body 距离均值，并审计两位主角各自的径向误差。"""
    step_body = bpy.data.objects.get("Step_Body")
    whale_body = bpy.data.objects.get("DS_Body")
    report = {"frames": 0, "max_error": 0.0, "worst": None, "issues": []}
    for spec in CAMERA_SHOTS:
        camera = cameras[spec["name"]]
        for frame in range(spec["start"], spec["end"] + 1):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            if not _inside_room(camera.location, margin=0.01):
                report["issues"].append(
                    "%s f%d 位置越界 %s" % (spec["name"], frame, tuple(camera.location)))
            centers = [center for center in
                       (_body_focus_center(step_body), _body_focus_center(whale_body))
                       if center is not None]
            if not centers:
                report["issues"].append("%s f%d 无可见主角焦点" % (spec["name"], frame))
                continue
            camera_origin = camera.matrix_world.translation
            distances = [(center - camera_origin).length for center in centers]
            # 两主角有横向间隔时，几何中点不等于径向距离均值；取均值可把
            # focus_distance 到两位主角的最大误差压到 |d1-d2|/2。
            distance = sum(distances) / len(distances)
            camera.data.dof.focus_distance = distance
            camera.data.dof.keyframe_insert("focus_distance", frame=frame)
            report["frames"] += 1
            for actual_distance in distances:
                error = abs(actual_distance - distance)
                if error > report["max_error"]:
                    report["max_error"] = error
                    report["worst"] = (spec["name"], frame, error, distance)
                if error >= 0.08:
                    report["issues"].append(
                        "%s f%d 主角焦点误差 %.4fm (focus=%.4fm)" %
                        (spec["name"], frame, error, distance))
        curve = _find_fcurve(camera.data, "focus_distance", 0)
        if curve is not None:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
            curve.update()
        log("%s 逐帧焦点: f%d..%d，双主角 body 实际距离均值自动对焦" %
            (spec["name"], spec["start"], spec["end"]))
    scene.frame_set(1)
    log("焦点审计: %d 帧，最大双主角径向误差 %.4fm @ %s f%d (focus=%.4fm)" %
        (report["frames"], report["max_error"], report["worst"][0],
         report["worst"][1], report["worst"][3]))
    return report


def build_cameras(scene):
    """Step G：7 台相机 + timeline_markers 自动切镜。"""
    camera_collection = _ensure_collection(scene, "Film_Cameras")
    aim_collection = _ensure_collection(scene, "Film_Camera_Aim")
    cameras = {}
    issues = []
    motion_reports = []
    for shot_index, spec in enumerate(CAMERA_SHOTS):
        data = bpy.data.cameras.new(spec["name"])
        data.lens = spec["lens"]
        data.sensor_width = spec["sensor"]
        data.sensor_fit = "HORIZONTAL"
        data.shift_x = float(spec.get("shift_x", 0.0))
        data.shift_y = float(spec.get("shift_y", 0.0))
        data.clip_start = 0.02
        data.clip_end = 80.0
        data.dof.use_dof = True
        data.dof.aperture_fstop = spec["fstop"]
        data.dof.aperture_blades = 7
        data["shot_desc"] = spec["desc"]
        camera = bpy.data.objects.new(spec["name"], data)
        camera_collection.objects.link(camera)

        aim = bpy.data.objects.new(spec["name"] + "_Aim", None)
        aim.empty_display_type = "SPHERE"
        aim.empty_display_size = 0.025
        aim_collection.objects.link(aim)
        constraint = camera.constraints.new("TRACK_TO")
        constraint.target = aim
        constraint.track_axis = "TRACK_NEGATIVE_Z"
        constraint.up_axis = "UP_Y"

        for frame, location, target in spec["keys"]:
            camera.location = location
            camera.keyframe_insert("location", frame=frame)
            aim.location = target
            aim.keyframe_insert("location", frame=frame)
            if not _inside_room(location, margin=0.01):
                issues.append("%s f%d 位置越界 %s" % (spec["name"], frame, location))
        for frame, lens in spec.get("lens_keys", []):
            data.lens = float(lens)
            data.keyframe_insert("lens", frame=frame)

        _set_bezier_keyframes(camera, aim, data)
        if spec["name"] != "Cam_Shot7":
            motion_reports.append(_bake_camera_micro_motion(scene, camera, aim, spec, shot_index))
        cameras[spec["name"]] = camera
        log("%s f%d..%d %.0fmm f/%.1f sensor=%.0f: %s" %
            (spec["name"], spec["start"], spec["end"], spec["lens"], spec["fstop"],
             spec["sensor"], spec["desc"]))

    if len(CAMERA_SHOTS) != len(FS.SHOTS):
        issues.append("相机数与冻结 SHOTS 不一致")
    scene.timeline_markers.clear()
    for spec, shot in zip(CAMERA_SHOTS, FS.SHOTS):
        if spec["name"] != shot["cam"] or spec["start"] != shot["start"] or spec["end"] != shot["end"]:
            issues.append("相机 %s 与冻结 SHOTS 不一致" % spec["name"])
        marker = scene.timeline_markers.new(shot["name"], frame=shot["start"])
        marker.camera = cameras[shot["cam"]]
    scene.camera = cameras[FS.SHOTS[0]["cam"]]

    focus_report = apply_precision_focus(scene, cameras)
    issues.extend(focus_report["issues"])

    # Shot7 逐帧确认 Y 严格单调向 -Y，绝不折返或停留。
    y_values = []
    for frame in range(637, 721):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        y_values.append(float(cameras["Cam_Shot7"].location.y))
    y_steps = [b - a for a, b in zip(y_values, y_values[1:])]
    if any(step >= -1e-7 for step in y_steps):
        issues.append("Cam_Shot7 的 Y 曲线未严格单调递减")
    scene.frame_set(1)
    log("相机检查: %d 台 / %d 个切镜标记；Shot7 Y %.3f -> %.3f（严格单调，最小步长 %.6fm）" %
        (len(cameras), len(scene.timeline_markers), y_values[0], y_values[-1], min(y_steps)))

    impact_summary = {}
    for motion in motion_reports:
        impact_summary.update(motion["impacts"])
        log("微动 %s: 呼吸位移 %.6fm / 旋转 %.6frad" %
            (motion["shot"], motion["breath_position_m"], motion["breath_rotation_rad"]))
    for name, measured in impact_summary.items():
        log("撞击 %s: 峰值位移 %.6fm / 旋转 %.6frad" %
            (name, measured["position"], measured["rotation"]))
    motion_report = {"shots": motion_reports, "impacts": impact_summary,
                     "shot7_min_y_step": min(y_steps)}
    if issues:
        for issue in issues:
            log("WARNING: %s" % issue)
    return {"cameras": cameras, "issues": issues, "focus": focus_report, "motion": motion_report}


def _hierarchy_objects(root):
    result = []
    stack = [root]
    while stack:
        obj = stack.pop()
        result.append(obj)
        stack.extend(obj.children)
    return result


def _projected_ndc_bounds(scene, camera, objects):
    from bpy_extras.object_utils import world_to_camera_view
    points = []
    for obj in objects:
        if obj.type not in {"MESH", "CURVE", "FONT"} or not getattr(obj, "bound_box", None):
            continue
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            points.append(world_to_camera_view(scene, camera, world))
    if not points:
        return None
    return (min(p.x for p in points), max(p.x for p in points),
            min(p.y for p in points), max(p.y for p in points))


def _ndc_ok(bounds, margin=0.04):
    return bounds is not None and all(margin <= value <= 1.0 - margin for value in bounds)


def audit_storyboard_framing(scene, stage):
    """对 8 个冻结故事板帧做关键对象 NDC 审计，提前发现裁头裁字。"""
    step = bpy.data.objects.get(FS.STEP_BLOB["rig_name"])
    whale = bpy.data.objects.get(FS.DS_WHALE["rig_name"])
    objects = stage["objects"]
    groups = {
        "step": _hierarchy_objects(step) if step else [],
        "whale": _hierarchy_objects(whale) if whale else [],
        "tree": _hierarchy_objects(objects["hero_tree"]),
        "socket": _hierarchy_objects(objects["tree_socket"]),
        "gold": _hierarchy_objects(objects["gold_check"]),
        "gift": _hierarchy_objects(objects["gift_box"]),
        "meter": _hierarchy_objects(objects["token_meter"]),
        "cube": _hierarchy_objects(objects["step5_cube"]),
        "title": _hierarchy_objects(objects["title_group"]),
    }
    issues = []
    for frame, label in FS.STORYBOARD_FRAMES:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        camera = scene.camera
        for marker in scene.timeline_markers:
            if marker.frame <= frame and marker.camera is not None:
                camera = marker.camera
        if camera is None:
            continue
        log("故事板 NDC f%03d %s camera=%s" % (frame, label, camera.name))
        for name in ("step", "whale", "tree", "socket", "gold", "gift", "meter", "cube", "title"):
            bounds = _projected_ndc_bounds(scene, camera, groups[name])
            if bounds is None:
                continue
            # 非当前镜头对象允许出画；只对叙事主对象做严格判定。
            primary = {
                48: {"step", "tree", "socket"}, 158: {"step", "socket"},
                190: {"step", "gold"}, 314: {"whale", "meter"},
                436: {"step", "whale", "socket"}, 528: {"step", "whale", "socket", "gold", "tree"},
                594: {"step", "whale", "cube"}, 700: {"step", "whale", "tree", "cube", "title"},
            }.get(frame, set())
            if name in primary:
                ok = _ndc_ok(bounds, 0.04)
                log("  %-7s x[%.3f,%.3f] y[%.3f,%.3f] %s" %
                    (name, bounds[0], bounds[1], bounds[2], bounds[3], "OK" if ok else "CHECK"))
                if not ok:
                    issues.append("f%d %s NDC=%s" % (frame, name, tuple(round(v, 3) for v in bounds)))
    scene.frame_set(1)
    return issues


def audit_finale_framing(scene, stage):
    """Shot7 标题/主角/桌面关键道具 NDC 审计；冻结安全区为 [0.04, 0.96]。"""
    camera = bpy.data.objects.get("Cam_Shot7")
    if camera is None:
        return []
    objects = stage["objects"]
    groups = {
        "step": _hierarchy_objects(bpy.data.objects[FS.STEP_BLOB["rig_name"]]),
        "whale": _hierarchy_objects(bpy.data.objects[FS.DS_WHALE["rig_name"]]),
        "hero_tree": _hierarchy_objects(objects["hero_tree"]),
        "gold_check": _hierarchy_objects(objects["gold_check"]),
        "token_meter": _hierarchy_objects(objects["token_meter"]),
        "step5_cube": _hierarchy_objects(objects["step5_cube"]),
        "title": _hierarchy_objects(objects["title_group"]),
        "stockings": [obj for obj in bpy.data.objects if obj.name.startswith("FEST_Stocking")],
        "big_tree": [obj for obj in bpy.data.objects if obj.name.startswith("FEST_Tree")],
    }
    issues = []
    for frame in (700, 720):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        log("终幕 NDC 审计 f%d" % frame)
        for name, objs in groups.items():
            bounds = _projected_ndc_bounds(scene, camera, objs)
            if bounds is None:
                continue
            ok = _ndc_ok(bounds, 0.04)
            log("  %-12s x[%.3f,%.3f] y[%.3f,%.3f] %s" %
                (name, bounds[0], bounds[1], bounds[2], bounds[3], "OK" if ok else "OUT_OF_SAFE_AREA"))
            if not ok:
                issues.append("f%d %s NDC=%s" % (frame, name, tuple(round(v, 3) for v in bounds)))
    scene.frame_set(1)
    return issues


def save_project(scene, out_path):
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    try:
        bpy.ops.file.pack_all()
        log("已执行 bpy.ops.file.pack_all()")
    except Exception as exc:
        log("WARNING: pack_all 告警（%s）" % exc)
    bpy.ops.wm.save_as_mainfile(filepath=out_path, compress=True)
    log("工程已保存: %s" % out_path)


def main():
    started = time.perf_counter()
    args = parse_args()
    scene = reset_scene()
    setup_color_and_cycles(scene)
    compositor = setup_cinematic_compositor(scene)

    duo, stage, duo_view, stage_view = build_heroes(scene)
    acting = run_acting(scene, duo_view, stage_view)
    fallback = ensure_fallback_story_nodes(scene, stage, acting)
    act2_fallback = ensure_missing_act2_fallback(scene, duo, stage, acting)
    # acting 模块可能把 Timeline 临时缩到自己的一幕；导演装配必须恢复冻结全片范围。
    scene.frame_start = FS.FRAME_START
    scene.frame_end = TOTAL
    scene.render.fps = FS.FPS
    scene.render.fps_base = 1.0
    scene.frame_set(FS.FRAME_START)

    workshop = build_workshop(scene)
    hidden = clean_desktop(scene, workshop)
    finale_trim = trim_finale_upper_frame(scene)
    ensure_world(scene)
    build_fill_lights(scene)
    mood = apply_mood_lighting(scene)
    cameras = build_cameras(scene)
    storyboard_issues = audit_storyboard_framing(scene, stage)
    finale_issues = audit_finale_framing(scene, stage)

    scene["film_title"] = "抢救金勾大作战 · Christmas is Saved · Step 5 Pro × DeepSeek"
    scene["film_acting"] = "act1_ok=%s act2_ok=%s fallback_static_nodes=%s act2_minimal_blocking=%s" % (
        acting["act1"], acting["act2"], fallback, act2_fallback)
    scene["film_mood"] = "f1..216=62%; f232..315=82%; f316..519=102%; f520..527=72%; f528..720=125%"
    scene["film_shots"] = ",".join("%s:%d-%d" % (s["name"], s["start"], s["end"]) for s in CAMERA_SHOTS)
    scene["film_hidden_conflicts"] = len(hidden)
    scene["film_compositor_nodes"] = len(compositor["nodes"])
    scene["film_compositor_links"] = compositor["links"]
    scene["film_finale_upper_trim"] = len(finale_trim)
    scene["film_storyboard_ndc_issues"] = len(storyboard_issues)
    scene["film_finale_ndc_issues"] = len(finale_issues)

    bpy.context.view_layer.update()
    save_project(scene, args.out)
    elapsed = time.perf_counter() - started
    log("=" * 76)
    log("装配摘要: act1_ok=%s | act2_ok=%s | fallback=%s | act2_blocking=%s | 相机=%d | 隐藏冲突物体=%d | 总耗时=%.2fs" %
        (acting["act1"], acting["act2"], fallback, act2_fallback,
         len(cameras["cameras"]), len(hidden), elapsed))
    log("场景对象=%d | 联动灯=%d | 灯珠=%d | 故事板 NDC 告警=%d | 终幕 NDC 告警=%d" %
        (len(bpy.data.objects), len(mood["lights"]), mood["bulbs"],
         len(storyboard_issues), len(finale_issues)))
    log("镜头微动: Shot1–6 呼吸 %.6fm / %.6frad | Shot7 最小 -Y 步长 %.6fm" %
        (max(item["breath_position_m"] for item in cameras["motion"]["shots"]),
         max(item["breath_rotation_rad"] for item in cameras["motion"]["shots"]),
         cameras["motion"]["shot7_min_y_step"]))
    log("=" * 76)


if __name__ == "__main__":
    main()
