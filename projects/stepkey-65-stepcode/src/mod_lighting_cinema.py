"""Cinema lighting and grade override for the STEP-KEY 65 film.

The exported entry point is intentionally self-contained: it replaces the
stage material and the hard-coded stage lights, animates one rectangular area
light, and rebuilds the compositor without changing geometry or cameras.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

import film_spec as spec
from blender_utils import hex_rgba

__all__ = ["build_cinema_lighting_and_grade"]

_SLATE_OBJECT = "Slate_Desktop"
_SLATE_MATERIAL = "Stage_Slate"
_SWEEP_LIGHT = "Cinema_Moving_Rect_Sweep"
_LEGACY_LIGHTS = (
    "Key_Softbox",
    "Top_Strip",
    "Amber_Edge",
    "Violet_Rim",
    "Front_Fill",
)
_CINEMA_LIGHTS = (
    "Cinema_Overhead_Gradient_Key",
    "Cinema_Left_Warm_Gold_Rim",
    "Cinema_Right_Step_Violet_Rim",
    _SWEEP_LIGHT,
)
_SWEEP_KEYS = (
    (145, (-0.240, -0.075, 0.185), (-0.120, -0.020, 0.024), 2.5),
    (205, (-0.180, -0.060, 0.160), (-0.060, -0.010, 0.023), 7.0),
    (296, (-0.090, -0.050, 0.140), (0.010, 0.000, 0.022), 10.0),
    (390, (-0.035, -0.040, 0.125), (0.075, 0.000, 0.021), 12.0),
    (456, (-0.020, -0.035, 0.115), (0.090, 0.000, 0.023), 10.0),
    (480, (0.005, -0.025, 0.115), (spec.HERO_KEY.x, spec.HERO_KEY.y, 0.024), 10.0),
    (504, (0.065, -0.005, 0.125), (0.145, 0.010, 0.022), 8.0),
    (536, (0.170, 0.035, 0.150), (0.220, 0.020, 0.020), 10.0),
    (576, (0.270, 0.085, 0.190), (0.320, 0.040, 0.016), 3.5),
)


def _finite(*values: float) -> bool:
    return all(math.isfinite(value) for value in values)


def _clear_animation(block) -> None:
    animation = getattr(block, "animation_data", None)
    if animation is None:
        return
    action = animation.action
    block.animation_data_clear()
    if action is not None and action.users == 0:
        bpy.data.actions.remove(action)


def _build_slate_material(slate: bpy.types.Object) -> bpy.types.Material:
    material = bpy.data.materials.get(_SLATE_MATERIAL)
    if material is None:
        material = bpy.data.materials.new(_SLATE_MATERIAL)
    material.use_nodes = True
    tree = material.node_tree
    _clear_animation(tree)
    tree.nodes.clear()

    nodes = tree.nodes
    links = tree.links
    output = nodes.new("ShaderNodeOutputMaterial")
    output.name = "Microstone_Output"
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.name = "Microstone_BSDF"
    base = hex_rgba("#040507")
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.84
    bsdf.inputs["IOR"].default_value = 1.45
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.14
    else:
        raise RuntimeError("Principled BSDF is missing Specular IOR Level")

    coordinates = nodes.new("ShaderNodeTexCoord")
    coordinates.name = "Microstone_Coordinates"
    fine = nodes.new("ShaderNodeTexNoise")
    fine.name = "Microstone_Fine"
    fine.inputs["Scale"].default_value = 1800.0
    fine.inputs["Detail"].default_value = 2.0
    fine.inputs["Roughness"].default_value = 0.70
    broad = nodes.new("ShaderNodeTexNoise")
    broad.name = "Microstone_Broad"
    broad.inputs["Scale"].default_value = 85.0
    broad.inputs["Detail"].default_value = 3.0
    broad.inputs["Roughness"].default_value = 0.75
    links.new(coordinates.outputs["Generated"], fine.inputs["Vector"])
    links.new(coordinates.outputs["Generated"], broad.inputs["Vector"])

    stone_mix = nodes.new("ShaderNodeMixRGB")
    stone_mix.name = "Microstone_Roughness_Mix"
    stone_mix.blend_type = "MULTIPLY"
    stone_mix.inputs[0].default_value = 0.55
    links.new(fine.outputs["Fac"], stone_mix.inputs[1])
    links.new(broad.outputs["Fac"], stone_mix.inputs[2])
    roughness = nodes.new("ShaderNodeMapRange")
    roughness.name = "Microstone_Roughness"
    roughness.inputs["From Min"].default_value = 0.0
    roughness.inputs["From Max"].default_value = 1.0
    roughness.inputs["To Min"].default_value = 0.74
    roughness.inputs["To Max"].default_value = 0.93
    roughness.clamp = True
    links.new(stone_mix.outputs["Color"], roughness.inputs["Value"])
    links.new(roughness.outputs["Result"], bsdf.inputs["Roughness"])

    broad_bump = nodes.new("ShaderNodeBump")
    broad_bump.name = "Microstone_Broad_Bump"
    broad_bump.inputs["Strength"].default_value = 0.08
    broad_bump.inputs["Distance"].default_value = 0.00018
    fine_bump = nodes.new("ShaderNodeBump")
    fine_bump.name = "Microstone_Fine_Bump"
    fine_bump.inputs["Strength"].default_value = 0.14
    fine_bump.inputs["Distance"].default_value = 0.00006
    links.new(broad.outputs["Fac"], broad_bump.inputs["Height"])
    links.new(broad_bump.outputs["Normal"], fine_bump.inputs["Normal"])
    links.new(fine.outputs["Fac"], fine_bump.inputs["Height"])
    links.new(fine_bump.outputs["Normal"], bsdf.inputs["Normal"])
    links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])

    material.diffuse_color = base
    if slate.data.materials:
        slate.data.materials[0] = material
    else:
        slate.data.materials.append(material)
    return material


def _remove_lights(names: tuple[str, ...]) -> None:
    for name in names:
        obj = bpy.data.objects.get(name)
        if obj is None or obj.type != "LIGHT":
            continue
        data = obj.data
        _clear_animation(obj)
        _clear_animation(data)
        bpy.data.objects.remove(obj, do_unlink=True)
        if data.users == 0:
            bpy.data.lights.remove(data)


def _area_light(
    name: str,
    collection: bpy.types.Collection,
    location: tuple[float, float, float],
    target: tuple[float, float, float],
    *,
    energy: float,
    color: str,
    size: float,
    size_y: float,
    role: str,
) -> bpy.types.Object:
    if not _finite(*location, *target, energy, size, size_y):
        raise ValueError(f"non-finite light definition: {name}")
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size = size
    data.size_y = size_y
    data.energy = energy
    data.color = hex_rgba(color)[:3]
    data.spread = math.radians(170.0)
    data.use_shadow = True
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.location = location
    direction = Vector(target) - Vector(location)
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    obj["look_role"] = role
    return obj


def _animate_sweep(collection: bpy.types.Collection) -> bpy.types.Object:
    sweep = _area_light(
        _SWEEP_LIGHT,
        collection,
        _SWEEP_KEYS[0][1],
        _SWEEP_KEYS[0][2],
        energy=_SWEEP_KEYS[0][3],
        color="#D5DAE0",
        size=0.240,
        size_y=0.055,
        role="Diagonal grazing chamfer, switch-plate, and hero Enter relief sweep",
    )
    sweep.rotation_mode = "XYZ"
    sweep["frame_range"] = [145, 576]
    for frame, location, target, energy in _SWEEP_KEYS:
        sweep.location = location
        direction = Vector(target) - Vector(location)
        rotation = direction.to_track_quat("-Z", "Y").to_euler()
        if not _finite(*sweep.location, *rotation, energy):
            raise ValueError(f"non-finite sweep key at frame {frame}")
        sweep.rotation_euler = rotation
        sweep.keyframe_insert(data_path="location", frame=frame, group="Cinema_Sweep")
        sweep.keyframe_insert(data_path="rotation_euler", frame=frame, group="Cinema_Sweep")
        sweep.data.energy = energy
        sweep.data.keyframe_insert(data_path="energy", frame=frame, group="Cinema_Sweep")

    for block in (sweep, sweep.data):
        animation = block.animation_data
        if animation is None or animation.action is None:
            raise RuntimeError(f"missing sweep animation on {block.name}")
        if animation.drivers:
            raise RuntimeError(f"drivers are not allowed on {block.name}")
        for curve in animation.action.fcurves:
            for point in curve.keyframe_points:
                if not _finite(point.co.x, point.co.y, point.handle_left.x, point.handle_left.y,
                               point.handle_right.x, point.handle_right.y):
                    raise RuntimeError(f"non-finite sweep keyframe on {block.name}")
                point.interpolation = "BEZIER"
                point.handle_left_type = "AUTO_CLAMPED"
                point.handle_right_type = "AUTO_CLAMPED"
    return sweep


def _configure_grade(scene: bpy.types.Scene) -> None:
    scene.render.compositor_device = "CPU"
    scene.render.use_compositing = True
    view = scene.view_settings
    view.view_transform = "AgX"
    view.look = "AgX - Medium High Contrast"
    view.exposure = -0.35
    view.gamma = 1.0


def _build_compositor(scene: bpy.types.Scene) -> list[str]:
    scene.use_nodes = True
    tree = scene.node_tree
    _clear_animation(tree)
    tree.nodes.clear()
    nodes = tree.nodes
    links = tree.links

    render_layers = nodes.new("CompositorNodeRLayers")
    render_layers.name = "Render_Layers"
    render_layers.label = "Cinema Render"

    glare = nodes.new("CompositorNodeGlare")
    glare.name = "Warm_Fog_Glow"
    glare.label = "Restrained Warm FOG GLOW"
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    glare.threshold = 1.35
    glare.size = 7
    glare.mix = -0.88

    warm = nodes.new("CompositorNodeColorBalance")
    warm.name = "Warm_Highlight_Tint"
    warm.label = "Subtle Warm Highlight Tint"
    warm.correction_method = "LIFT_GAMMA_GAIN"
    warm.lift = (1.0, 1.0, 1.0)
    warm.gamma = (1.004, 1.0, 0.992)
    warm.gain = (1.018, 1.002, 0.975)

    ellipse = nodes.new("CompositorNodeEllipseMask")
    ellipse.name = "Vignette_Ellipse"
    ellipse.width = 0.92
    ellipse.height = 0.88
    feather = nodes.new("CompositorNodeBlur")
    feather.name = "Vignette_Feather"
    feather.filter_type = "GAUSS"
    feather.size_x = 160
    feather.size_y = 160
    vignette_map = nodes.new("CompositorNodeMapRange")
    vignette_map.name = "Vignette_8pct_Map"
    vignette_map.label = "Maximum 8% Edge Falloff"
    vignette_map.inputs["From Min"].default_value = 0.0
    vignette_map.inputs["From Max"].default_value = 1.0
    vignette_map.inputs["To Min"].default_value = 0.92
    vignette_map.inputs["To Max"].default_value = 1.0
    vignette_map.use_clamp = True
    vignette = nodes.new("CompositorNodeMixRGB")
    vignette.name = "Vignette_8pct"
    vignette.blend_type = "MULTIPLY"
    vignette.inputs[0].default_value = 1.0

    grain_texture = bpy.data.textures.get("Cinema_Fine_35mm_Grain")
    if grain_texture is None:
        grain_texture = bpy.data.textures.new("Cinema_Fine_35mm_Grain", type="NOISE")
    grain_texture.intensity = 0.5
    grain_texture.contrast = 1.25
    noise = nodes.new("CompositorNodeTexture")
    noise.name = "Fine_35mm_Noise"
    noise.label = "Fine 35mm Grain"
    noise.texture = grain_texture
    noise.inputs["Scale"].default_value = (1150.0, 1150.0, 1150.0)
    noise.inputs["Offset"].default_value = (0.0, 0.0, 0.0)
    noise.inputs["Offset"].keyframe_insert(data_path="default_value", frame=spec.FRAME_START)
    noise.inputs["Offset"].default_value = (
        spec.DURATION_SECONDS,
        spec.DURATION_SECONDS * 0.37,
        spec.DURATION_SECONDS * 0.19,
    )
    noise.inputs["Offset"].keyframe_insert(data_path="default_value", frame=spec.FRAME_END)
    grain_center = nodes.new("CompositorNodeMapRange")
    grain_center.name = "Grain_Zero_Center"
    grain_center.label = "Zero-Centered Grain (No Black Lift)"
    grain_center.inputs["From Min"].default_value = 0.0
    grain_center.inputs["From Max"].default_value = 1.0
    grain_center.inputs["To Min"].default_value = -0.004
    grain_center.inputs["To Max"].default_value = 0.004
    grain_center.use_clamp = True
    grain = nodes.new("CompositorNodeMixRGB")
    grain.name = "Fine_35mm_Grain"
    grain.blend_type = "ADD"
    grain.inputs[0].default_value = 1.0
    composite = nodes.new("CompositorNodeComposite")
    composite.name = "Composite"

    links.new(render_layers.outputs["Image"], glare.inputs["Image"])
    links.new(glare.outputs["Image"], warm.inputs["Image"])
    links.new(warm.outputs["Image"], vignette.inputs[1])
    links.new(ellipse.outputs["Mask"], feather.inputs["Image"])
    links.new(feather.outputs["Image"], vignette_map.inputs["Value"])
    links.new(vignette_map.outputs["Value"], vignette.inputs[2])
    links.new(vignette.outputs["Image"], grain.inputs[1])
    links.new(noise.outputs["Color"], grain_center.inputs["Value"])
    links.new(grain_center.outputs["Value"], grain.inputs[2])
    links.new(grain.outputs["Image"], composite.inputs["Image"])

    if tree.animation_data is not None and tree.animation_data.drivers:
        raise RuntimeError("drivers are not allowed in the cinema compositor")
    for curve in tree.animation_data.action.fcurves:
        for point in curve.keyframe_points:
            if not _finite(point.co.x, point.co.y):
                raise RuntimeError("non-finite grain keyframe")
            point.interpolation = "LINEAR"
    return [node.name for node in nodes]


def build_cinema_lighting_and_grade(
    scene: bpy.types.Scene,
    collections: dict[str, bpy.types.Collection],
) -> dict[str, object]:
    """Replace the stage look with the idempotent STEP-KEY cinema treatment."""
    slate = bpy.data.objects.get(_SLATE_OBJECT)
    if slate is None or slate.type != "MESH":
        raise ValueError(f"expected a mesh named {_SLATE_OBJECT!r}")
    light_collection = collections.get("Lights", scene.collection)

    _remove_lights(_LEGACY_LIGHTS + _CINEMA_LIGHTS)
    material = _build_slate_material(slate)

    overhead = _area_light(
        "Cinema_Overhead_Gradient_Key",
        light_collection,
        (0.055, 0.105, 0.500),
        (0.235, -0.085, 0.012),
        energy=42.0,
        color="#C2CAD2",
        size=0.620,
        size_y=0.460,
        role="Broad cool-gray overhead gradient key angled away from the left columns",
    )
    left_rim = _area_light(
        "Cinema_Left_Warm_Gold_Rim",
        light_collection,
        (-0.275, 0.075, 0.105),
        (-0.075, 0.005, 0.024),
        energy=4.2,
        color="#D6A45F",
        size=0.320,
        size_y=0.018,
        role="Restrained warm-gold left rim strip",
    )
    right_rim = _area_light(
        "Cinema_Right_Step_Violet_Rim",
        light_collection,
        (0.285, 0.085, 0.120),
        (0.090, 0.005, 0.024),
        energy=3.0,
        color="#8873B8",
        size=0.300,
        size_y=0.014,
        role="Subtle step-violet right rim strip",
    )
    sweep = _animate_sweep(light_collection)
    _configure_grade(scene)
    compositor_nodes = _build_compositor(scene)

    return {
        "slate_material": material.name,
        "lights": [
            {"name": overhead.name, "shape": "RECTANGLE", "role": overhead["look_role"]},
            {"name": left_rim.name, "shape": "RECTANGLE", "role": left_rim["look_role"]},
            {"name": right_rim.name, "shape": "RECTANGLE", "role": right_rim["look_role"]},
            {"name": sweep.name, "shape": "RECTANGLE", "role": sweep["look_role"]},
        ],
        "sweep_frame_range": [145, 576],
        "sweep_keyframes": [key[0] for key in _SWEEP_KEYS],
        "sweep_peak_energy_w": max(key[3] for key in _SWEEP_KEYS),
        "compositor_device": scene.render.compositor_device,
        "view_transform": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
        "vignette_max": 0.08,
        "grain_amplitude": 0.004,
        "compositor_nodes": compositor_nodes,
    }
