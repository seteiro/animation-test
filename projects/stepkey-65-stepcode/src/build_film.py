"""Build the complete STEP-KEY 65 Blender film scene.

Run with Blender 4.3+:
    blender -b --factory-startup --python src/build_film.py
"""
from __future__ import annotations

import json
import math
import os
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import film_spec as spec
from blender_utils import (
    add_area_light,
    animate_location,
    animate_rotation,
    animate_value,
    create_keyboard_root,
    emission_material,
    hex_rgba,
    point_at,
    principled_material,
    rounded_box,
    uv_sphere,
)

OUTPUT_DIR = ROOT_DIR / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def reset_scene() -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "STEP_KEY_65"
    return scene


def make_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    collection = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(collection)
    return collection


def move_to_collection(obj: bpy.types.Object, collection: bpy.types.Collection) -> None:
    for old in list(obj.users_collection):
        old.objects.unlink(obj)
    collection.objects.link(obj)


def set_interpolation(id_block, frames: set[int], interpolation: str) -> None:
    animation = getattr(id_block, "animation_data", None)
    if not animation or not animation.action:
        return
    for curve in animation.action.fcurves:
        for point in curve.keyframe_points:
            if round(point.co.x) in frames:
                point.interpolation = interpolation


def make_slate_material() -> bpy.types.Material:
    mat = principled_material("Stage_Slate", "#020304", roughness=0.94)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.18

    fine = nodes.new("ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = 520.0
    fine.inputs["Detail"].default_value = 2.0
    fine.inputs["Roughness"].default_value = 0.68
    broad = nodes.new("ShaderNodeTexNoise")
    broad.inputs["Scale"].default_value = 42.0
    broad.inputs["Detail"].default_value = 4.0
    broad.inputs["Roughness"].default_value = 0.82
    stone_mix = nodes.new("ShaderNodeMixRGB")
    stone_mix.blend_type = "MULTIPLY"
    stone_mix.inputs[0].default_value = 0.55
    roughness_map = nodes.new("ShaderNodeMapRange")
    roughness_map.inputs["From Min"].default_value = 0.0
    roughness_map.inputs["From Max"].default_value = 1.0
    roughness_map.inputs["To Min"].default_value = 0.78
    roughness_map.inputs["To Max"].default_value = 0.98
    links.new(fine.outputs["Fac"], stone_mix.inputs[1])
    links.new(broad.outputs["Fac"], stone_mix.inputs[2])
    links.new(stone_mix.outputs["Color"], roughness_map.inputs["Value"])
    links.new(roughness_map.outputs["Result"], bsdf.inputs["Roughness"])

    broad_bump = nodes.new("ShaderNodeBump")
    broad_bump.inputs["Strength"].default_value = 0.10
    broad_bump.inputs["Distance"].default_value = 0.00042
    fine_bump = nodes.new("ShaderNodeBump")
    fine_bump.inputs["Strength"].default_value = 0.12
    fine_bump.inputs["Distance"].default_value = 0.00016
    links.new(broad.outputs["Fac"], broad_bump.inputs["Height"])
    links.new(broad_bump.outputs["Normal"], fine_bump.inputs["Normal"])
    links.new(fine.outputs["Fac"], fine_bump.inputs["Height"])
    links.new(fine_bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def build_stage(collections: dict[str, bpy.types.Collection]) -> None:
    slate = make_slate_material()
    bpy.ops.mesh.primitive_plane_add(size=2.4, location=(0, 0, 0))
    table = bpy.context.object
    table.name = "Slate_Desktop"
    table.data.materials.append(slate)
    move_to_collection(table, collections["Stage"])
    table["surface_z"] = 0.0

    world = bpy.data.worlds.new("Dark_Studio_World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = hex_rgba("#050607")
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.03
    bpy.context.scene.world = world

    key = add_area_light("Key_Softbox", (0.02, -0.32, 0.42), 38, "#FFF1DC", 0.32, (-0.02, 0, 0.02))
    top = add_area_light("Top_Strip", (0.28, 0.28, 0.55), 32, "#F4F6FF", 0.42, (0, 0, 0.02), shape="RECTANGLE")
    amber = add_area_light("Amber_Edge", (-0.38, 0.10, 0.12), 8, "#FF9E3D", 0.22, (-0.08, 0, 0.02))
    violet = add_area_light("Violet_Rim", (0.36, 0.25, 0.22), 12, "#A78BFA", 0.26, (0.08, 0.02, 0.02))
    front = add_area_light("Front_Fill", (-0.05, -0.42, 0.20), 2.5, "#FFE7C7", 0.30, (0, 0, 0.02))
    for light, spread in ((key, 55), (top, 60), (amber, 70), (violet, 65), (front, 75)):
        if hasattr(light.data, "spread"):
            light.data.spread = math.radians(spread)
    for obj in bpy.data.objects:
        if obj.type == "LIGHT":
            move_to_collection(obj, collections["Lights"])


def build_dust(collections: dict[str, bpy.types.Collection]) -> list[bpy.types.Object]:
    rng = random.Random(65067)
    dust_mat = emission_material("Dust_Warm", spec.AMBER_HEX, 2.4)
    value = dust_mat[1]
    animate_value(value, 1, 1.7)
    animate_value(value, 144, 2.8)
    animate_value(value, 145, 0.0)
    dust = []
    shared = None
    for i in range(74):
        radius = rng.uniform(0.000045, 0.00014)
        if shared is None:
            obj = uv_sphere(
                f"Dust_{i:03d}",
                radius,
                (rng.uniform(-0.22, 0.22), rng.uniform(-0.16, 0.18), rng.uniform(0.025, 0.24)),
                dust_mat[0],
                segments=8,
                rings=4,
            )
            shared = obj.data
        else:
            obj = bpy.data.objects.new(f"Dust_{i:03d}", shared)
            collections["Stage"].objects.link(obj)
            obj.location = (rng.uniform(-0.22, 0.22), rng.uniform(-0.16, 0.18), rng.uniform(0.025, 0.24))
        obj.rotation_euler = (rng.random() * math.pi, rng.random() * math.pi, rng.random() * math.pi)
        base = obj.location.copy()
        animate_location(obj, 1, base)
        animate_location(obj, 144, base + Vector((rng.uniform(-0.006, 0.006), rng.uniform(-0.004, 0.004), rng.uniform(0.004, 0.014))))
        animate_location(obj, 145, base + Vector((0, 0, 0.025)))
        obj.scale = (1, 1, 1)
        obj.keyframe_insert(data_path="scale", frame=1)
        obj.keyframe_insert(data_path="scale", frame=144)
        obj.scale = (0, 0, 0)
        obj.keyframe_insert(data_path="scale", frame=145)
        dust.append(obj)
    return dust


def build_camera(collections: dict[str, bpy.types.Collection]):
    camera_data = bpy.data.cameras.new("Camera_Master_Data")
    camera_data.sensor_width = 36.0
    camera_data.clip_start = 0.001
    camera_data.clip_end = 20.0
    camera = bpy.data.objects.new("Camera_Master", camera_data)
    collections["Cameras"].objects.link(camera)
    bpy.context.scene.camera = camera

    focus = bpy.data.objects.new("Camera_Focus", None)
    focus.empty_display_type = "SPHERE"
    focus.empty_display_size = 0.004
    collections["Cameras"].objects.link(focus)
    camera_data.dof.use_dof = True
    camera_data.dof.focus_object = focus
    camera_data.dof.aperture_blades = 9
    return camera, focus


def camera_key(camera, focus, frame: int, position, target, lens: float, fstop: float, focus_target=None) -> None:
    camera.location = position
    point_at(camera, target)
    camera.keyframe_insert(data_path="location", frame=frame, group="Shot_Camera")
    camera.keyframe_insert(data_path="rotation_euler", frame=frame, group="Shot_Camera")
    camera.data.lens = lens
    camera.data.keyframe_insert(data_path="lens", frame=frame)
    camera.data.dof.aperture_fstop = fstop
    camera.data.dof.keyframe_insert(data_path="aperture_fstop", frame=frame)
    focus.location = focus_target if focus_target is not None else target
    focus.keyframe_insert(data_path="location", frame=frame, group="Shot_Focus")


def animate_camera(camera, focus) -> None:
    camera_key(camera, focus, 1, (0.460, -0.480, 0.330), (0.000, 0.000, 0.135), 85, 2.8)
    camera_key(camera, focus, 72, (0.450, -0.470, 0.320), (0.005, 0.002, 0.135), 85, 2.8)
    camera_key(camera, focus, 144, (0.420, -0.440, 0.300), (0.015, 0.004, 0.135), 85, 2.8)

    camera_key(camera, focus, 145, (0.365, -0.405, 0.305), (0.000, 0.000, 0.005), 50, 2.4)
    camera_key(camera, focus, 146, (0.3648, -0.4048, 0.3048), (0.000, 0.000, 0.005), 50, 2.4)
    camera_key(camera, focus, 230, (0.335, -0.375, 0.280), (0.008, 0.000, 0.005), 50, 2.4)
    camera_key(camera, focus, 312, (0.305, -0.345, 0.255), (0.014, 0.002, 0.005), 50, 2.4)

    camera_key(camera, focus, 313, (0.275, -0.225, 0.200), (0.105, 0.020, 0.024), 65, 2.4)
    camera_key(camera, focus, 314, (0.2748, -0.2248, 0.1998), (0.105, 0.020, 0.024), 65, 2.4)
    camera_key(camera, focus, 390, (0.248, -0.198, 0.174), (0.128, 0.040, 0.018), 65, 2.4, spec.V3_SHOT3_FOCUS)
    camera_key(camera, focus, 456, (0.228, -0.172, 0.148), (0.140, 0.048, 0.016), 65, 2.4, spec.V3_SHOT3_FOCUS)

    hero = spec.HERO_KEY
    camera_key(camera, focus, 457, (0.188, -0.220, 0.145), (hero.x, hero.y, 0.034), 60, 2.4)
    camera_key(camera, focus, 458, (0.1878, -0.2198, 0.1448), (hero.x, hero.y, 0.034), 60, 2.4)
    camera_key(camera, focus, 500, (0.182, -0.212, 0.138), (hero.x, hero.y, 0.031), 60, 2.4)
    camera_key(camera, focus, 536, (0.255, -0.300, 0.205), (0.025, 0.000, 0.015), 50, 3.2)
    camera_key(camera, focus, 576, (0.345, -0.385, 0.285), (0.000, 0.000, 0.015), 45, 4.0)

    for obj in (camera, camera.data, focus):
        set_interpolation(obj, {144, 145, 312, 313, 456, 457}, "CONSTANT")


def animate_assembly(chassis: dict, keycap_data: dict, smd_data: dict | None = None) -> None:
    pcb = chassis["pcb"]
    animate_location(pcb, 1, (0, 0, spec.PCB_FLOAT_Z))
    animate_location(pcb, 144, (0, 0, spec.PCB_FLOAT_Z))
    animate_location(pcb, 145, (0, 0, spec.PCB_FLOAT_Z))
    animate_location(pcb, spec.PCB_LAND_END, (0, 0, spec.PCB_REST_Z))

    key_by_uid = {key.uid: key for key in spec.KEYS}
    led_float_z = spec.PCB_FLOAT_Z + spec.PCB_SIZE[2] * 0.5 + 0.00015
    led_rest_z = spec.PCB_REST_Z + spec.PCB_SIZE[2] * 0.5 + 0.00015
    for led in chassis["leds"]:
        key = key_by_uid[led["uid"]]
        animate_location(led, 1, (key.x, key.y, led_float_z))
        animate_location(led, 144, (key.x, key.y, led_float_z))
        animate_location(led, 145, (key.x, key.y, led_float_z))
        animate_location(led, spec.PCB_LAND_END, (key.x, key.y, led_rest_z))
        animate_location(led, 576, (key.x, key.y, led_rest_z))

    pcb_delta = spec.PCB_FLOAT_Z - spec.PCB_REST_Z
    pcb_layer_objects = list(smd_data.get("all_objects", [])) if smd_data else []
    if chassis.get("switch_plate") is not None:
        pcb_layer_objects.append(chassis["switch_plate"])
    for obj in pcb_layer_objects:
        base = obj.location.copy()
        animate_location(obj, 1, (base.x, base.y, base.z + pcb_delta))
        animate_location(obj, 144, (base.x, base.y, base.z + pcb_delta))
        animate_location(obj, 145, (base.x, base.y, base.z + pcb_delta))
        animate_location(obj, spec.PCB_LAND_END, (base.x, base.y, base.z))
        animate_location(obj, 576, (base.x, base.y, base.z))

    for key in spec.KEYS:
        switch = bpy.data.objects[f"Switch_{key.uid}"]
        contact = spec.SWITCH_CONTACT_FRAMES[key.uid]
        start = max(spec.SWITCH_PRESS_START, contact - 12)
        animate_location(switch, 1, (key.x, key.y, spec.SWITCH_FLOAT_Z))
        animate_location(switch, 144, (key.x, key.y, spec.SWITCH_FLOAT_Z))
        animate_location(switch, 145, (key.x, key.y, spec.SWITCH_FLOAT_Z))
        animate_location(switch, start, (key.x, key.y, spec.SWITCH_FLOAT_Z))
        animate_location(switch, contact, (key.x, key.y, spec.SWITCH_REST_Z))
        animate_location(switch, 576, (key.x, key.y, spec.SWITCH_REST_Z))

    for key in spec.GLASS_KEYS:
        cap = bpy.data.objects[f"Keycap_{key.uid}"]
        land = spec.KEYCAP_LAND_FRAMES[key.uid]
        start = max(193, land - 12)
        animate_location(cap, 1, (key.x, key.y, spec.KEYCAP_FLOAT_Z))
        animate_location(cap, 144, (key.x, key.y, spec.KEYCAP_FLOAT_Z))
        animate_location(cap, 145, (key.x, key.y, spec.KEYCAP_FLOAT_Z))
        animate_location(cap, start, (key.x, key.y, spec.KEYCAP_FLOAT_Z))
        animate_location(cap, land - 1, (key.x, key.y, spec.KEYCAP_REST_Z + 0.00045))
        animate_location(cap, land, (key.x, key.y, spec.KEYCAP_REST_Z))
        animate_location(cap, land + 1, (key.x, key.y, spec.KEYCAP_REST_Z + 0.00016))
        animate_location(cap, land + 2, (key.x, key.y, spec.KEYCAP_REST_Z))
        animate_location(cap, 576, (key.x, key.y, spec.KEYCAP_REST_Z))

    hero = bpy.data.objects["Hero_Step_Enter"]
    key = spec.HERO_KEY
    animate_location(hero, 1, (key.x, key.y, spec.KEYCAP_FLOAT_Z + 0.018))
    animate_location(hero, 144, (key.x, key.y, spec.KEYCAP_FLOAT_Z + 0.018))
    animate_location(hero, 459, (key.x, key.y, spec.KEYCAP_FLOAT_Z + 0.018))
    animate_location(hero, spec.HERO_FALL_START, (key.x, key.y, spec.KEYCAP_FLOAT_Z + 0.018))
    animate_location(hero, spec.HERO_FALL_END, (key.x, key.y, spec.KEYCAP_REST_Z))
    animate_location(hero, spec.HERO_PRESS_START, (key.x, key.y, spec.KEYCAP_REST_Z))
    animate_location(hero, spec.HERO_PRESS_BOTTOM, (key.x, key.y, spec.KEYCAP_REST_Z - spec.HERO_PRESS_METRES))
    animate_location(hero, spec.HERO_REBOUND_END, (key.x, key.y, spec.KEYCAP_REST_Z))
    animate_location(hero, 576, (key.x, key.y, spec.KEYCAP_REST_Z))


def animate_leds(chassis: dict) -> None:
    for key in spec.KEYS:
        mat = bpy.data.materials[f"LED_Mat_{key.uid}"]
        value = mat.node_tree.nodes["Pulse_Value"]
        start, peak, end = spec.LED_WAVE_FRAMES[key.uid]
        final_start, final_peak, final_end = spec.FINAL_WAVE_FRAMES[key.uid]
        animate_value(value, 1, 0.18)
        animate_value(value, 144, 0.18)
        animate_value(value, 315, 0.18)
        animate_value(value, start, 0.18)
        animate_value(value, peak, 34.0 if key.uid != spec.HERO_KEY.uid else 40.0)
        animate_value(value, end, 0.18)
        animate_value(value, 503, 0.18)
        animate_value(value, final_start, 0.18)
        animate_value(value, final_peak, 44.0 if key.uid == spec.HERO_KEY.uid else 38.0)
        animate_value(value, final_end, 5.0)
        animate_value(value, 576, 5.0)


def animate_knobs(chassis: dict) -> None:
    for knob_name, direction in (("Knob_Main", 1.0), ("Knob_Secondary", -1.0)):
        knob = bpy.data.objects[knob_name]
        base_x, base_y = knob.rotation_euler.x, knob.rotation_euler.y
        animate_rotation(knob, 1, (base_x, base_y, 0.0))
        animate_rotation(knob, 367, (base_x, base_y, 0.0))
        for i, frame in enumerate(spec.KNOB_STEP_FRAMES):
            angle = direction * math.pi * i / spec.KNOB_RATCHET_STEPS
            animate_rotation(knob, frame, (base_x, base_y, angle))
        animate_rotation(knob, 576, (base_x, base_y, direction * math.pi))


def add_internal_glow(root: bpy.types.Object, collections: dict[str, bpy.types.Collection]) -> None:
    for name, color, position, gain in (
        ("Internal_Amber_Glow", spec.V3_MATERIAL_HEX["amber_led"], (-0.080, -0.005, 0.008), 1.0),
        ("Internal_Violet_Glow", spec.V3_MATERIAL_HEX["violet_led"], (0.105, 0.015, 0.008), 1.25),
    ):
        data = bpy.data.lights.new(name, "POINT")
        data.color = hex_rgba(color)[:3]
        data.shadow_soft_size = 0.026
        obj = bpy.data.objects.new(name, data)
        collections["Lights"].objects.link(obj)
        obj.parent = root
        obj.location = position
        for frame, energy in ((1, 0.0), (315, 0.0), (338, 6.0), (385, 12.0), (500, 2.0), (520, 20.0), (552, 9.0), (576, 7.0)):
            data.energy = energy
            data.keyframe_insert(data_path="energy", frame=frame)
        for curve in data.animation_data.action.fcurves:
            for point in curve.keyframe_points:
                point.co.y *= gain


def setup_compositor(scene: bpy.types.Scene) -> None:
    scene.use_nodes = True
    scene.render.compositor_device = "CPU"
    tree = scene.node_tree
    tree.nodes.clear()
    render_layers = tree.nodes.new("CompositorNodeRLayers")
    glare = tree.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    glare.threshold = 1.15
    glare.size = 7
    glare.mix = -0.82

    ellipse = tree.nodes.new("CompositorNodeEllipseMask")
    ellipse.width = 0.94
    ellipse.height = 0.92
    blur = tree.nodes.new("CompositorNodeBlur")
    blur.filter_type = "GAUSS"
    blur.size_x = 180
    blur.size_y = 180
    invert = tree.nodes.new("CompositorNodeInvert")
    ramp = tree.nodes.new("CompositorNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.52, 0.52, 0.52, 1.0)
    vignette = tree.nodes.new("CompositorNodeMixRGB")
    vignette.blend_type = "MULTIPLY"
    vignette.inputs[0].default_value = 1.0

    grain_texture = bpy.data.textures.new("Film_Grain_Noise", type="NOISE")
    grain_texture.intensity = 0.5
    grain_texture.contrast = 1.15
    noise = tree.nodes.new("CompositorNodeTexture")
    noise.texture = grain_texture
    noise.inputs["Scale"].default_value = (760.0, 760.0, 760.0)
    noise.inputs["Offset"].default_value = (0.0, 0.0, 0.0)
    noise.inputs["Offset"].keyframe_insert(data_path="default_value", frame=1)
    noise.inputs["Offset"].default_value = (spec.DURATION_SECONDS, spec.DURATION_SECONDS * 0.37, spec.DURATION_SECONDS * 0.19)
    noise.inputs["Offset"].keyframe_insert(data_path="default_value", frame=spec.FRAME_END)
    grain = tree.nodes.new("CompositorNodeMixRGB")
    grain.blend_type = "OVERLAY"
    grain.inputs[0].default_value = 0.028
    composite = tree.nodes.new("CompositorNodeComposite")

    links = tree.links
    links.new(render_layers.outputs["Image"], glare.inputs["Image"])
    links.new(glare.outputs["Image"], vignette.inputs[1])
    links.new(ellipse.outputs["Mask"], blur.inputs["Image"])
    links.new(blur.outputs["Image"], invert.inputs["Color"])
    links.new(invert.outputs["Color"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Image"], vignette.inputs[2])
    links.new(vignette.outputs["Image"], grain.inputs[1])
    links.new(noise.outputs["Color"], grain.inputs[2])
    links.new(grain.outputs["Image"], composite.inputs["Image"])


def configure_render(scene: bpy.types.Scene) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = spec.V3_RENDER["samples"]
    scene.cycles.use_adaptive_sampling = spec.V3_RENDER["use_adaptive_sampling"]
    scene.cycles.adaptive_threshold = spec.V3_RENDER["adaptive_threshold"]
    scene.cycles.adaptive_min_samples = spec.V3_RENDER["adaptive_min_samples"]
    scene.cycles.sample_clamp_direct = spec.V3_RENDER["sample_clamp_direct"]
    scene.cycles.sample_clamp_indirect = spec.V3_RENDER["sample_clamp_indirect"]
    scene.cycles.pixel_filter_type = spec.V3_RENDER["pixel_filter_type"]
    scene.cycles.filter_width = spec.V3_RENDER["filter_width"]
    scene.cycles.use_animated_seed = spec.V3_RENDER["use_animated_seed"]
    scene.cycles.denoising_input_passes = spec.V3_RENDER["denoising_input_passes"]
    scene.cycles.denoising_prefilter = spec.V3_RENDER["denoising_prefilter"]
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = spec.V3_RENDER["max_bounces"]
    scene.cycles.diffuse_bounces = spec.V3_RENDER["diffuse_bounces"]
    scene.cycles.glossy_bounces = spec.V3_RENDER["glossy_bounces"]
    scene.cycles.transmission_bounces = spec.V3_RENDER["transmission_bounces"]
    scene.cycles.transparent_max_bounces = spec.V3_RENDER["transparent_max_bounces"]
    scene.cycles.volume_bounces = spec.V3_RENDER["volume_bounces"]
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.use_light_tree = True

    scene.render.resolution_x = spec.RESOLUTION[0]
    scene.render.resolution_y = spec.RESOLUTION[1]
    scene.render.resolution_percentage = 100
    scene.render.fps = spec.FPS
    scene.render.fps_base = 1.0
    scene.frame_start = spec.FRAME_START
    scene.frame_end = spec.FRAME_END
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.25
    scene.render.motion_blur_position = "START"
    scene.render.film_transparent = False
    scene.render.use_file_extension = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.filepath = str(OUTPUT_DIR / "frames" / "f_")
    scene.render.use_sequencer = False

    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -0.35
    scene.view_settings.gamma = 1.0


def add_timeline_markers(scene: bpy.types.Scene) -> None:
    for name, frame in (
        ("S01_ZERO_G", 1),
        ("S02_ASSEMBLY", 145),
        ("S03_POWER", 313),
        ("S04_HERO", 457),
        ("PCB_LAND", 170),
        ("KEYCAP_WAVE", 205),
        ("LED_WAVE", 316),
        ("KNOB_TURN", 368),
        ("HERO_PRESS", 496),
        ("FINAL_WAVE", 504),
    ):
        scene.timeline_markers.new(name, frame=frame)


def iter_driver_ids():
    for datablocks in (
        bpy.data.objects,
        bpy.data.materials,
        bpy.data.node_groups,
        bpy.data.cameras,
        bpy.data.lights,
        bpy.data.shape_keys,
    ):
        for block in datablocks:
            yield block
            node_tree = getattr(block, "node_tree", None)
            if node_tree is not None:
                yield node_tree


def preflight_contract(scene: bpy.types.Scene, chassis: dict, keycap_data: dict, smd_data: dict | None = None) -> dict:
    errors = []
    switches = [obj for obj in bpy.data.objects if obj.name.startswith("Switch_")]
    caps = [obj for obj in bpy.data.objects if obj.name.startswith("Keycap_")]
    leds = [obj for obj in bpy.data.objects if obj.name.startswith("LED_")]
    if len(switches) != 67:
        errors.append(f"expected 67 switches, got {len(switches)}")
    if len(caps) != 66:
        errors.append(f"expected 66 glass caps, got {len(caps)}")
    if len(leds) != 67:
        errors.append(f"expected 67 LEDs, got {len(leds)}")
    if any(obj.type == "FONT" for obj in bpy.data.objects):
        errors.append("FONT object present")
    for block in iter_driver_ids():
        animation = getattr(block, "animation_data", None)
        if animation:
            for curve in animation.drivers:
                errors.append(f"driver on {block.name}: {curve.data_path}")
    for image in bpy.data.images:
        if image.source == "FILE" and not image.packed_file:
            errors.append(f"unpacked image: {image.name}")
    if abs(bpy.data.objects["Keyboard_Root"].rotation_euler.x - spec.ROOT_TILT_RADIANS) > 1e-8:
        errors.append("root tilt mismatch")
    report = {
        "blender": bpy.app.version_string,
        "keys": len(spec.KEYS),
        "switches": len(switches),
        "glass_keycaps": len(caps),
        "hero_keycaps": 1,
        "smd_leds": len(leds),
        "smd_components": len(smd_data.get("all_objects", [])) if smd_data else 0,
        "qa_version": spec.QA_VERSION,
        "packed_images": sum(1 for image in bpy.data.images if image.packed_file),
        "drivers": sum(1 for block in iter_driver_ids() if getattr(block, "animation_data", None) for _ in block.animation_data.drivers),
        "fonts": sum(1 for obj in bpy.data.objects if obj.type == "FONT"),
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "fps": scene.render.fps,
        "frame_range": [scene.frame_start, scene.frame_end],
        "render_samples": scene.cycles.samples,
        "adaptive_threshold": scene.cycles.adaptive_threshold,
        "bounces": {
            "max": scene.cycles.max_bounces,
            "diffuse": scene.cycles.diffuse_bounces,
            "glossy": scene.cycles.glossy_bounces,
            "transmission": scene.cycles.transmission_bounces,
            "transparent": scene.cycles.transparent_max_bounces,
            "volume": scene.cycles.volume_bounces,
        },
        "errors": errors,
        "status": "PASS" if not errors else "FAIL",
    }
    return report


def cut_smd_windows_into_switch_plate(switch_plate, smd_objects) -> None:
    if switch_plate is None or not smd_objects:
        return
    root = switch_plate.parent
    if root is None:
        raise RuntimeError("switch plate must be parented to Keyboard_Root")
    bottom = float(switch_plate["bottom_z_m"]) - 0.00010
    top = float(switch_plate["top_z_m"]) + 0.00010
    clearance = 0.00012
    verts = []
    faces = []
    for obj in smd_objects:
        corners = [obj.matrix_basis @ Vector(corner) for corner in obj.bound_box]
        min_x = min(point.x for point in corners) - clearance
        max_x = max(point.x for point in corners) + clearance
        min_y = min(point.y for point in corners) - clearance
        max_y = max(point.y for point in corners) + clearance
        component_top = max(point.z for point in corners) + clearance
        cutter_top = max(top, component_top)
        base = len(verts)
        verts.extend(
            (
                (min_x, min_y, bottom),
                (max_x, min_y, bottom),
                (max_x, max_y, bottom),
                (min_x, max_y, bottom),
                (min_x, min_y, cutter_top),
                (max_x, min_y, cutter_top),
                (max_x, max_y, cutter_top),
                (min_x, max_y, cutter_top),
            )
        )
        faces.extend(
            (
                (base, base + 3, base + 2, base + 1),
                (base + 4, base + 5, base + 6, base + 7),
                (base, base + 1, base + 5, base + 4),
                (base + 1, base + 2, base + 6, base + 5),
                (base + 2, base + 3, base + 7, base + 6),
                (base + 3, base, base + 4, base + 7),
            )
        )
    mesh = bpy.data.meshes.new("SMD_SwitchPlate_Window_Cutters_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    cutter = bpy.data.objects.new("SMD_SwitchPlate_Window_Cutters", mesh)
    bpy.context.scene.collection.objects.link(cutter)
    cutter.parent = root
    modifier = switch_plate.modifiers.new("SMD_Service_Windows", "BOOLEAN")
    modifier.operation = "DIFFERENCE"
    modifier.solver = "EXACT"
    modifier.object = cutter
    bpy.context.view_layer.objects.active = switch_plate
    bpy.ops.object.modifier_apply(modifier=modifier.name)
    bpy.data.objects.remove(cutter, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    switch_plate["smd_service_windows"] = len(smd_objects)
    switch_plate.data.update()


def main() -> None:
    scene = reset_scene()
    keyboard_collection = make_collection("Keyboard")
    collections = {
        "Keyboard": keyboard_collection,
        "Chassis": make_collection("Chassis", keyboard_collection),
        "PCB": make_collection("PCB", keyboard_collection),
        "Switches": make_collection("Switches", keyboard_collection),
        "Keycaps": make_collection("Keycaps", keyboard_collection),
        "LEDs": make_collection("LEDs", keyboard_collection),
        "Knobs": make_collection("Knobs", keyboard_collection),
        "Stage": make_collection("Stage"),
        "Cameras": make_collection("Cameras"),
        "Lights": make_collection("Lights"),
    }

    root = create_keyboard_root()
    move_to_collection(root, collections["Keyboard"])

    from mod_chassis_pcb import build_chassis_pcb
    from mod_pcb_smd_components import build_pcb_smd_components
    from mod_switches_keycaps import build_switches_keycaps
    from mod_lighting_cinema import build_cinema_lighting_and_grade

    chassis = build_chassis_pcb(root, collections)
    switch_plate = chassis.get("switch_plate")
    if switch_plate is not None and switch_plate.name.startswith("Switch_"):
        switch_plate.name = "CNC_Switch_Plate"
    smd_data = build_pcb_smd_components(root, collections)
    cut_smd_windows_into_switch_plate(switch_plate, smd_data.get("all_objects", []))
    keycap_data = build_switches_keycaps(root, collections)

    for obj in chassis["feet"] + chassis["screws"] + [chassis["shell"], chassis["panel"], chassis["usb_c"]]:
        move_to_collection(obj, collections["Chassis"])
    move_to_collection(chassis["pcb"], collections["PCB"])
    for obj in chassis["leds"]:
        move_to_collection(obj, collections["LEDs"])
    for obj in chassis["knobs"]:
        move_to_collection(obj, collections["Knobs"])
    for extra in (chassis.get("switch_plate"), chassis.get("weight_plate")):
        if extra is not None:
            move_to_collection(extra, collections["Chassis"])
    cnc_details = chassis.get("cnc_details", [])
    if isinstance(cnc_details, bpy.types.Object):
        cnc_details = [cnc_details]
    elif isinstance(cnc_details, dict):
        cnc_details = []
    for obj in cnc_details:
        move_to_collection(obj, collections["Chassis"])
    for obj in smd_data.get("all_objects", []):
        move_to_collection(obj, collections["PCB"])
    for obj in keycap_data["switches"]:
        move_to_collection(obj, collections["Switches"])
    for obj in keycap_data["keycaps"] + [keycap_data["hero"]]:
        move_to_collection(obj, collections["Keycaps"])

    build_stage(collections)
    build_dust(collections)
    camera, focus = build_camera(collections)
    animate_camera(camera, focus)
    animate_assembly(chassis, keycap_data, smd_data)
    animate_leds(chassis)
    animate_knobs(chassis)
    add_internal_glow(root, collections)
    setup_compositor(scene)
    configure_render(scene)
    build_cinema_lighting_and_grade(scene, collections)
    add_timeline_markers(scene)

    bpy.context.view_layer.update()
    scene.frame_set(560)
    bpy.context.view_layer.update()
    report = preflight_contract(scene, chassis, keycap_data, smd_data)
    report["objects"] = len(bpy.data.objects)
    report["materials"] = len(bpy.data.materials)
    report["meshes"] = len(bpy.data.meshes)
    (OUTPUT_DIR / "build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    bpy.ops.file.pack_all()
    blend_path = OUTPUT_DIR / "stepkey65.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path), compress=True)
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path), compress=True)
    print("STEPKEY_BUILD_REPORT", json.dumps(report, sort_keys=True))
    print("STEPKEY_BLEND", blend_path)
    if report["errors"]:
        raise RuntimeError("build preflight failed: " + "; ".join(report["errors"]))


if __name__ == "__main__":
    main()
