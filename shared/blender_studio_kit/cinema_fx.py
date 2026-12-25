"""Compositor and camera secondary-motion helpers for Blender 4.3/4.5+.

The module has no third-party dependencies.  Blender types are imported only
when a function is called, so static syntax checks do not require Blender.
"""

from __future__ import annotations

import math


def _tag(node, label: str, location):
    node["_blender_studio_kit_fx"] = True
    node.label = label
    node.location = location
    return node


def setup_pixar_compositor(
    scene,
    glow_threshold: float = 1.35,
    glow_mix: float = -0.72,
    vignette_factor: float = 0.10,
):
    """Install a subtle fog-glow and soft-vignette compositor chain.

    The chain is idempotent: nodes previously created by this function are
    replaced, while unrelated compositor nodes are left in place.  The final
    mix is connected to the scene's Composite node.  Both Blender 4.3 and 4.5
    expose the node types used here.
    """
    if scene is None:
        import bpy

        scene = bpy.context.scene
    if glow_threshold < 0.0:
        raise ValueError("glow_threshold must be non-negative")
    if not -1.0 <= glow_mix <= 1.0:
        raise ValueError("glow_mix must be in [-1, 1]")
    if not 0.0 <= vignette_factor <= 1.0:
        raise ValueError("vignette_factor must be in [0, 1]")

    scene.use_nodes = True
    scene.render.use_compositing = True
    tree = scene.node_tree
    if tree is None:
        raise RuntimeError("scene has no compositor node tree")

    for node in list(tree.nodes):
        if node.get("_blender_studio_kit_fx", False):
            tree.nodes.remove(node)

    render_layers = next(
        (node for node in tree.nodes if node.bl_idname == "CompositorNodeRLayers"),
        None,
    )
    if render_layers is None:
        render_layers = _tag(
            tree.nodes.new("CompositorNodeRLayers"),
            "Studio Kit Render Layers",
            (-900, 120),
        )
    source = render_layers.outputs.get("Image")
    if source is None:
        raise RuntimeError("Render Layers node has no Image output")

    composite = next(
        (node for node in tree.nodes if node.bl_idname == "CompositorNodeComposite"),
        None,
    )
    if composite is None:
        composite = _tag(
            tree.nodes.new("CompositorNodeComposite"),
            "Studio Kit Composite",
            (760, 120),
        )

    glare = _tag(tree.nodes.new("CompositorNodeGlare"), "Pixar Fog Glow", (-620, 120))
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    if hasattr(glare, "threshold"):
        glare.threshold = float(glow_threshold)
    if hasattr(glare, "size"):
        glare.size = 7
    if hasattr(glare, "mix"):
        glare.mix = float(glow_mix)
    tree.links.new(source, glare.inputs["Image"])

    ellipse = _tag(
        tree.nodes.new("CompositorNodeEllipseMask"),
        "Soft Vignette Mask",
        (-620, -180),
    )
    ellipse.width = 0.92
    ellipse.height = 0.92
    ellipse.x = 0.5
    ellipse.y = 0.5

    blur = _tag(tree.nodes.new("CompositorNodeBlur"), "Vignette Feather", (-400, -180))
    blur.filter_type = "GAUSS"
    blur.use_relative = True
    blur.size_x = 0.12
    blur.size_y = 0.12
    tree.links.new(ellipse.outputs["Mask"], blur.inputs["Image"])

    invert = _tag(tree.nodes.new("CompositorNodeMath"), "Invert Vignette", (-180, -180))
    invert.operation = "SUBTRACT"
    invert.inputs[0].default_value = 1.0
    tree.links.new(blur.outputs["Image"], invert.inputs[1])

    strength = _tag(
        tree.nodes.new("CompositorNodeMath"),
        "Vignette Strength",
        (20, -180),
    )
    strength.operation = "MULTIPLY"
    strength.inputs[1].default_value = float(vignette_factor)
    tree.links.new(invert.outputs[0], strength.inputs[0])

    black = _tag(tree.nodes.new("CompositorNodeRGB"), "Vignette Black", (20, -400))
    black.outputs[0].default_value = (0.0, 0.0, 0.0, 1.0)

    mix = _tag(tree.nodes.new("CompositorNodeMixRGB"), "Glow + Vignette", (250, 120))
    mix.blend_type = "MIX"
    mix.use_alpha = False
    tree.links.new(glare.outputs["Image"], mix.inputs[1])
    tree.links.new(black.outputs[0], mix.inputs[2])
    tree.links.new(strength.outputs[0], mix.inputs[0])

    for link in list(composite.inputs["Image"].links):
        tree.links.remove(link)
    tree.links.new(mix.outputs[0], composite.inputs["Image"])

    return {
        "glare": glare,
        "vignette_mask": ellipse,
        "vignette_mix": mix,
        "composite": composite,
    }


def _frame_bounds(scene, start, end):
    start = scene.frame_start if start is None else int(start)
    end = scene.frame_end if end is None else int(end)
    if start > end:
        raise ValueError("start must be less than or equal to end")
    return start, end


def _capture_camera_basis(camera, scene, frames):
    """Capture local animated transforms before any new keys are inserted."""
    import bpy

    depsgraph = bpy.context.evaluated_depsgraph_get()
    current_frame = scene.frame_current
    captured = {}
    try:
        for frame in frames:
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            evaluated = camera.evaluated_get(depsgraph)
            location, rotation, _scale = evaluated.matrix_basis.decompose()
            captured[frame] = (location.copy(), rotation.to_euler("XYZ").copy())
    finally:
        scene.frame_set(current_frame)
        bpy.context.view_layer.update()
    return captured


def _key_camera(camera, frame, location, rotation):
    camera.location = location
    camera.rotation_mode = "XYZ"
    camera.rotation_euler = rotation
    camera.keyframe_insert(data_path="location", frame=frame, group="Studio Kit")
    camera.keyframe_insert(data_path="rotation_euler", frame=frame, group="Studio Kit")


def apply_handheld_breathing(
    camera,
    start=None,
    end=None,
    amplitude: float = 0.012,
    rotation_amplitude: float = 0.0035,
    interval: int = 2,
    phase: float = 0.0,
):
    """Bake subtle deterministic handheld breathing onto a camera.

    ``amplitude`` is in scene units and ``rotation_amplitude`` is in radians.
    Existing animation is sampled first and preserved as the base transform,
    so this function can be layered before or after other camera work.
    """
    import bpy

    if getattr(camera, "type", None) != "CAMERA":
        raise TypeError("camera must be a CAMERA object")
    if amplitude < 0.0 or rotation_amplitude < 0.0:
        raise ValueError("amplitudes must be non-negative")
    if interval <= 0:
        raise ValueError("interval must be positive")

    scene = bpy.context.scene
    start, end = _frame_bounds(scene, start, end)
    frames = list(range(start, end + 1, interval))
    if frames[-1] != end:
        frames.append(end)
    captured = _capture_camera_basis(camera, scene, frames)
    fps = max(float(scene.render.fps), 1.0)

    try:
        for frame in frames:
            seconds = (frame - start) / fps
            base_location, base_rotation = captured[frame]

            offset_x = amplitude * (
                0.55 * math.sin(0.73 * seconds + phase)
                + 0.25 * math.sin(1.91 * seconds + phase * 1.7)
            )
            offset_y = amplitude * (
                0.80 * math.sin(0.41 * seconds + phase * 0.6)
                + 0.20 * math.sin(1.37 * seconds + phase * 1.3)
            )
            offset_z = amplitude * 0.45 * math.sin(0.29 * seconds + phase * 0.4)

            rotation_x = rotation_amplitude * (
                0.55 * math.sin(0.37 * seconds + phase)
                + 0.20 * math.sin(1.13 * seconds + phase * 0.8)
            )
            rotation_y = rotation_amplitude * (
                0.65 * math.sin(0.31 * seconds + phase * 1.1)
                + 0.18 * math.sin(1.47 * seconds + phase * 0.5)
            )
            rotation_z = rotation_amplitude * 0.50 * math.sin(0.23 * seconds + phase * 1.4)

            from mathutils import Euler, Vector

            location = base_location + Vector((offset_x, offset_y, offset_z))
            rotation = Euler(
                (
                    base_rotation.x + rotation_x,
                    base_rotation.y + rotation_y,
                    base_rotation.z + rotation_z,
                ),
                "XYZ",
            )
            _key_camera(camera, frame, location, rotation)
    finally:
        scene.frame_set(start)
        bpy.context.view_layer.update()

    return {
        "keyframes": len(frames),
        "start": start,
        "end": end,
        "amplitude": float(amplitude),
        "rotation_amplitude": float(rotation_amplitude),
    }


def apply_damped_impact_shake(
    camera,
    impact_frame: int,
    amplitude: float = 0.08,
    rotation_amplitude: float = 0.02,
    duration: int = 24,
    frequency: float = 2.4,
    damping: float = 5.0,
    interval: int = 1,
):
    """Bake an exponentially decaying impact shake starting at a frame.

    The shake uses several incommensurate frequencies to avoid a mechanical
    single-axis jitter.  Existing camera animation is sampled and retained.
    """
    import bpy

    if getattr(camera, "type", None) != "CAMERA":
        raise TypeError("camera must be a CAMERA object")
    if amplitude < 0.0 or rotation_amplitude < 0.0:
        raise ValueError("amplitudes must be non-negative")
    if duration <= 0 or interval <= 0:
        raise ValueError("duration and interval must be positive")
    if frequency <= 0.0 or damping <= 0.0:
        raise ValueError("frequency and damping must be positive")

    scene = bpy.context.scene
    impact_frame = int(impact_frame)
    end_frame = impact_frame + int(duration)
    frames = list(range(impact_frame, end_frame + 1, interval))
    if frames[-1] != end_frame:
        frames.append(end_frame)
    captured = _capture_camera_basis(camera, scene, frames)
    fps = max(float(scene.render.fps), 1.0)

    try:
        for frame in frames:
            seconds = (frame - impact_frame) / fps
            decay = math.exp(-damping * seconds)
            primary = math.sin(2.0 * math.pi * frequency * seconds)
            secondary = math.sin(2.0 * math.pi * frequency * 0.83 * seconds + 0.8)
            vertical = math.sin(2.0 * math.pi * frequency * 1.37 * seconds + 1.7)

            offset_x = amplitude * decay * (0.80 * primary + 0.20 * secondary)
            offset_y = amplitude * decay * (0.65 * secondary + 0.15 * primary)
            offset_z = amplitude * decay * 0.45 * vertical

            rotation_x = rotation_amplitude * decay * (
                0.70 * primary + 0.20 * secondary
            )
            rotation_y = rotation_amplitude * decay * (
                0.60 * secondary + 0.15 * vertical
            )
            rotation_z = rotation_amplitude * decay * 0.35 * primary

            from mathutils import Euler, Vector

            base_location, base_rotation = captured[frame]
            location = base_location + Vector((offset_x, offset_y, offset_z))
            rotation = Euler(
                (
                    base_rotation.x + rotation_x,
                    base_rotation.y + rotation_y,
                    base_rotation.z + rotation_z,
                ),
                "XYZ",
            )
            _key_camera(camera, frame, location, rotation)
    finally:
        scene.frame_set(impact_frame)
        bpy.context.view_layer.update()

    return {
        "keyframes": len(frames),
        "impact_frame": impact_frame,
        "end_frame": end_frame,
        "amplitude": float(amplitude),
        "rotation_amplitude": float(rotation_amplitude),
    }
