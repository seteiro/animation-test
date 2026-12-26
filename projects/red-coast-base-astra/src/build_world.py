"""Red Coast Base, 1971. Run with blender -b --factory-startup -P src/build_world.py."""
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_movie import configure_cycles
import world_spec as spec


# Unobstructed South-to-Southeast 3/4 front-side cinema crane arc.
# Dish faces az=+118 deg (ESE), so every frame showcases the weathered 28m
# parabolic interior, 1971 weathered brick/plaster command bunker on the left,
# watchtower on the right, and the full 260m blazing microwave beam piercing the Milky Way!
CAMERA_KEYS = (
    (1,   (-9.5, -35.5, 6.2),  (-3.5, 0.5, 10.2),   0.000),
    (96,  (1.5,  -28.5, 8.5),  (-1.0, 2.0, 12.8),  -0.020),
    (175, (8.5,  -25.5, 11.5), (1.0,  3.0, 16.5),  -0.045),
    (288, (10.0, -37.0, 16.8), (0.5,  2.0, 21.5),  -0.080),
)


def linear_rgb(hex_color):
    """Convert display sRGB light swatches to Blender's linear light values."""
    def channel(byte):
        x = byte / 255.0
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    return tuple(channel(v) for v in bytes.fromhex(hex_color.lstrip("#")))


def director_lights():
    collection = spec.ensure_collection("RedCoast_DirectorLights")

    def new_light(name, kind, color, power, position, aim):
        data = bpy.data.lights.new(name, kind)
        data.color = linear_rgb(color)
        data.energy = power
        obj = bpy.data.objects.new(name, data)
        collection.objects.link(obj)
        obj.location = position
        obj.rotation_euler = (Vector(aim) - Vector(position)).to_track_quat("-Z", "Y").to_euler()
        return data

    # -35 degrees from +Y towards +X places the source northeast of the site.
    az, el = math.radians(-35.0), math.radians(26.0)
    northeast = Vector((-math.sin(az) * math.cos(el),
                        math.cos(az) * math.cos(el), math.sin(el)))
    moon = new_light("RedCoast_MoonRim", "SUN", "#79a8e8", 1.6,
                     northeast * 95.0, (0, 0, 0))
    moon.angle = math.radians(1.5)
    fill = new_light("RedCoast_SnowSky", "AREA", "#94bbef", 1900.0,
                     (-14, -24, 32), (0, 2, 6))
    fill.shape = "DISK"
    fill.size = 43.0


def hero_camera(scene):
    collection = spec.ensure_collection("RedCoast_Direction")
    target = bpy.data.objects.new("RedCoast_CamTarget", None)
    target.empty_display_type = "SPHERE"
    target.empty_display_size = 0.35
    collection.objects.link(target)
    lens = bpy.data.cameras.new("RedCoast_HeroCam")
    lens.lens = 32.0
    lens.sensor_fit = "HORIZONTAL"
    lens.sensor_width = 60.0
    lens.clip_start, lens.clip_end = 0.1, 2000.0
    lens.dof.use_dof = True
    lens.dof.focus_object = target
    lens.dof.aperture_fstop = 3.2
    lens.dof.aperture_blades = 9
    camera = bpy.data.objects.new("RedCoast_HeroCam", lens)
    collection.objects.link(camera)
    aim = camera.constraints.new("TRACK_TO")
    aim.target = target
    aim.track_axis = "TRACK_NEGATIVE_Z"
    aim.up_axis = "UP_Y"
    scene.camera = camera

    for frame, location, interest, shift in CAMERA_KEYS:
        camera.location, target.location = location, interest
        camera.keyframe_insert(data_path="location", frame=frame)
        target.keyframe_insert(data_path="location", frame=frame)
        lens.shift_y = shift
        lens.keyframe_insert(data_path="shift_y", frame=frame)
    for animated in (camera, target, lens):
        for curve in animated.animation_data.action.fcurves:
            curve.auto_smoothing = "CONT_ACCEL"
            for point in curve.keyframe_points:
                point.interpolation = "BEZIER"
                point.handle_left_type = point.handle_right_type = "AUTO_CLAMPED"
            curve.update()
    return camera


def grade(scene):
    settings = scene.view_settings
    settings.view_transform = "AgX"
    for look in ("AgX - Punchy", "AgX - Medium High Contrast", "None"):
        try:
            settings.look = look
            break
        except (TypeError, ValueError):
            continue
    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    layers = tree.nodes.new("CompositorNodeRLayers")
    glow = tree.nodes.new("CompositorNodeGlare")
    glow.glare_type = "FOG_GLOW"
    glow.quality = "HIGH"
    glow.threshold, glow.mix, glow.size = 1.05, -0.25, 8
    balance = tree.nodes.new("CompositorNodeColorBalance")
    balance.correction_method = "LIFT_GAMMA_GAIN"
    # 1971 archival film palette: crisp arctic cyan-blue shadows, warm tungsten highlights
    balance.lift = (0.985, 0.998, 1.014)
    balance.gamma = (0.998, 1.000, 1.004)
    balance.gain = (1.035, 1.006, 0.978)
    # Subtle cinematic lens vignette
    vmask = tree.nodes.new("CompositorNodeEllipseMask")
    vmask.width, vmask.height = 0.88, 0.84
    vblur = tree.nodes.new("CompositorNodeBlur")
    vblur.filter_type = "FAST_GAUSS"
    vblur.use_relative = True
    vblur.factor_x, vblur.factor_y = 22.0, 22.0
    vmix = tree.nodes.new("CompositorNodeMixRGB")
    vmix.blend_type = "MULTIPLY"
    vmix.inputs["Fac"].default_value = 0.24
    output = tree.nodes.new("CompositorNodeComposite")
    layers.location = (-720, 100)
    glow.location = (-440, 100)
    balance.location = (-160, 100)
    vmask.location = (-440, -220)
    vblur.location = (-160, -220)
    vmix.location = (160, 100)
    output.location = (440, 100)
    tree.links.new(layers.outputs["Image"], glow.inputs["Image"])
    tree.links.new(glow.outputs["Image"], balance.inputs["Image"])
    tree.links.new(vmask.outputs["Mask"], vblur.inputs["Image"])
    tree.links.new(balance.outputs["Image"], vmix.inputs[1])
    tree.links.new(vblur.outputs["Image"], vmix.inputs[2])
    tree.links.new(vmix.outputs["Image"], output.inputs["Image"])
    print(f"[Grade] {settings.view_transform} / {settings.look}", flush=True)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Red Coast Base | 1971"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.frame_start, scene.frame_end = spec.FRAME_START, spec.FRAME_END
    configure_cycles(scene)
    import mod_terrain
    import mod_antenna
    import mod_base

    for module in (mod_terrain, mod_antenna, mod_base):
        print(f"[Build] {module.__name__}", flush=True)
        module.build()
    director_lights()
    hero_camera(scene)
    grade(scene)
    for frame, name in ((1, "Establish"), (96, "Orbit"),
                        (spec.BEAM_CHARGE_START, "Charge"),
                        (spec.BEAM_FIRE_FRAME, "Ignition"), (175, "Pull back")):
        scene.timeline_markers.new(name, frame=frame)
    scene.frame_set(spec.FRAME_START)
    scene.render.filepath = "//output/frames/1920x1080_s48/frame_"
    # Convert 3D FONT curves to pure MESH so Chinese glyphs render identically on Linux Colab
    font_objs = [o for o in list(scene.objects) if o.type == "FONT"]
    if font_objs:
        bpy.ops.object.select_all(action="DESELECT")
        for o in font_objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = font_objs[0]
        bpy.ops.object.convert(target="MESH")
        bpy.ops.object.select_all(action="DESELECT")
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=spec.BLEND_PATH, compress=True):
        raise RuntimeError(f"Could not save {spec.BLEND_PATH}")
    print(f"[Build] Saved {spec.BLEND_PATH} with {len(scene.objects)} objects.", flush=True)


if __name__ == "__main__":
    main()
