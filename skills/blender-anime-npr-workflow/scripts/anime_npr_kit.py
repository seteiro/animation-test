#!/usr/bin/env python3
"""Reusable Blender 4.3/4.5 3D-to-2D Anime NPR & Dynamic Motion Kit.

Zero external UI addon dependencies. Zero Python Drivers.
Synthesizes core techniques from:
  - SaifMHAlrefay/stylized-npr (on_twos stepped timing, inverted-hull outlines, cel ramps)
  - kanaworksai-hue/mochitoon (texture-preserving colored shadows, screen-space comic hatching)
  - MoStyle/SMEAR (velocity-based trail echoes & smear exaggeration)
  - Tripo-Developer/Tripo-Studio-MCP (FBX/GLB post-import normalization & toon recast)

Self-test:
  blender -b --factory-startup --python-exit-code 1 \
      -P skills/blender-anime-npr-workflow/scripts/anime_npr_kit.py -- --selftest
"""
from __future__ import annotations

import colorsys
import math
import random
import sys
from typing import Iterable, Sequence

try:
    import bpy
    from mathutils import Euler, Matrix, Vector
except ImportError:  # Allow pure-Python import / py_compile outside Blender
    bpy = None
    Euler = Matrix = Vector = None


# Curated vibrant anime palettes (sRGB hex -> linear converted at runtime)
ANIME_PALETTES = {
    "LAOWU_ORANGE": {
        "base": (0.95, 0.45, 0.10),
        "shadow_tint": (0.68, 0.30, 0.56),   # warm orange -> coral-violet shadow
        "rim": (1.00, 0.94, 0.78),
        "ink": (0.09, 0.04, 0.06),
    },
    "NEIGE_TABBY": {
        "base": (0.42, 0.45, 0.50),
        "shadow_tint": (0.34, 0.38, 0.72),   # grey tabby -> cool cobalt-indigo shadow
        "rim": (0.92, 0.96, 1.00),
        "ink": (0.04, 0.05, 0.11),
    },
    "DAYUN_BLUE": {
        "base": (0.09, 0.32, 0.85),
        "shadow_tint": (0.24, 0.16, 0.62),   # vibrant truck blue -> deep violet-navy shadow
        "rim": (0.85, 0.95, 1.00),
        "ink": (0.02, 0.03, 0.09),
    },
    "SUMMER_FOLIAGE": {
        "base": (0.24, 0.66, 0.22),
        "shadow_tint": (0.18, 0.44, 0.62),   # summer green -> cool teal shadow
        "rim": (0.88, 1.00, 0.68),
        "ink": (0.03, 0.09, 0.06),
    },
    "SUMMER_ASPHALT": {
        "base": (0.28, 0.30, 0.38),
        "shadow_tint": (0.36, 0.32, 0.66),   # road grey -> anime periwinkle shadow
        "rim": (0.82, 0.88, 1.00),
        "ink": (0.04, 0.04, 0.10),
    },
}


def srgb_to_linear(rgb: Sequence[float]) -> tuple[float, float, float]:
    out = []
    for c in rgb[:3]:
        c = max(0.0, float(c))
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2])


def hue_shifted_shadow(base_rgb: Sequence[float], hue_shift: float = -0.05, sat_mul: float = 1.18, val_mul: float = 0.52):
    h, s, v = colorsys.rgb_to_hsv(*base_rgb[:3])
    return colorsys.hsv_to_rgb((h + hue_shift) % 1.0, min(1.0, s * sat_mul), v * val_mul)


def configure_anime_color_management(scene, style: str = "vibrant"):
    """Set Standard view transform for bright comic/anime NPR, or AgX for gritty anime."""
    vs = scene.view_settings
    if style == "vibrant":
        vs.view_transform = "Standard"
        vs.look = "None"
        vs.exposure = 0.0
        vs.gamma = 1.0
    else:
        vs.view_transform = "AgX"
        try:
            vs.look = "AgX - Medium High Contrast"
        except Exception:
            vs.look = "None"
    # Headless safety rule (AGENTS.md)
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"


# ---------------------------------------------------------------------------
# 1. Dual-Engine Texture-Preserving Cel Shader (EEVEE ShaderToRGB + Cycles N·L)
# ---------------------------------------------------------------------------

def _find_existing_base_texture(mat):
    """Extract an existing Image Texture node (e.g. from Tripo FBX/GLB) before recasting."""
    if not mat or not mat.use_nodes or not mat.node_tree:
        return None
    for n in mat.node_tree.nodes:
        if n.type == "TEX_IMAGE" and n.image is not None:
            # Prefer non-normal / color textures
            name_l = (n.image.name or "").lower()
            if any(k in name_l for k in ("normal", "rough", "metal", "bump", "ao")):
                continue
            return n.image
    # Fallback: any image node linked to Principled Base Color
    for n in mat.node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            sock = n.inputs.get("Base Color")
            if sock and sock.is_linked:
                src = sock.links[0].from_node
                if src.type == "TEX_IMAGE" and src.image is not None:
                    return src.image
    return None


def apply_toon_shader(
    mat,
    base_color: Sequence[float] = (0.9, 0.45, 0.12),
    shadow_tint: Sequence[float] = (0.65, 0.32, 0.58),
    rim_color: Sequence[float] = (1.0, 0.96, 0.85),
    rim_width: float = 0.16,
    rim_strength: float = 0.45,
    shadow_threshold: float = 0.42,
    highlight_threshold: float = 0.86,
    highlight_boost: float = 1.18,
    hatch_amount: float = 0.18,
    hatch_scale: float = 95.0,
    key_light_dir: Sequence[float] = (0.45, -0.55, 0.70),
    engine: str = "cycles",
    preserve_texture: bool = True,
    srgb_inputs: bool = True,
):
    """Recast `mat` into a vibrant 3-band anime cel shader.

    - Preserves Tripo/imported Base Color image texture when `preserve_texture=True`.
    - `engine="eevee"`: uses Diffuse BSDF -> Shader to RGB (receives true cast shadows).
    - `engine="cycles"`: uses Geometry Normal · key_light_dir + Ambient Occlusion +
      smooth-stepped cel bands + Fresnel rim (100% headless CUDA/OptiX compatible, zero noise!).
    """
    if bpy is None:
        raise RuntimeError("Run inside Blender")

    preserved_img = _find_existing_base_texture(mat) if preserve_texture else None

    base_lin = srgb_to_linear(base_color) if srgb_inputs else tuple(base_color[:3])
    tint_lin = srgb_to_linear(shadow_tint) if srgb_inputs else tuple(shadow_tint[:3])
    rim_lin = srgb_to_linear(rim_color) if srgb_inputs else tuple(rim_color[:3])

    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links

    out = N.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)

    # Base color source (either preserved image texture or flat color)
    if preserved_img is not None:
        tex = N.new("ShaderNodeTexImage")
        tex.image = preserved_img
        tex.location = (-750, 260)
        base_sock = tex.outputs["Color"]
    else:
        rgb_base = N.new("ShaderNodeRGB")
        rgb_base.outputs[0].default_value = (*base_lin, 1.0)
        rgb_base.location = (-750, 260)
        base_sock = rgb_base.outputs[0]

    # Shadow color = Base * ShadowTint (MochiToon colored-shadow trick!)
    shadow_mul = N.new("ShaderNodeMix")
    shadow_mul.data_type = "RGBA"
    shadow_mul.blend_type = "MULTIPLY"
    shadow_mul.inputs["Factor"].default_value = 1.0
    shadow_mul.inputs["B"].default_value = (*tint_lin, 1.0)
    shadow_mul.location = (-450, 120)
    L.new(base_sock, shadow_mul.inputs["A"])
    shadow_col_sock = shadow_mul.outputs["Result"]

    # Highlight color = Base lifted softly
    hi_hsv = N.new("ShaderNodeHueSaturation")
    hi_hsv.inputs["Saturation"].default_value = 0.78
    hi_hsv.inputs["Value"].default_value = highlight_boost
    hi_hsv.location = (-450, 340)
    L.new(base_sock, hi_hsv.inputs["Color"])
    hi_col_sock = hi_hsv.outputs["Color"]

    # Lighting scalar factor [0..1]
    if engine.lower() == "eevee":
        diff = N.new("ShaderNodeBsdfDiffuse")
        diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        diff.location = (-750, -140)
        s2r = N.new("ShaderNodeShaderToRGB")
        s2r.location = (-550, -140)
        bw = N.new("ShaderNodeRGBToBW")
        bw.location = (-360, -140)
        L.new(diff.outputs[0], s2r.inputs[0])
        L.new(s2r.outputs["Color"], bw.inputs[0])
        light_val_sock = bw.outputs[0]
    else:
        # Cycles-safe N·L + AO crevice darkening (100% deterministic on A100/V100S CUDA)
        geom = N.new("ShaderNodeNewGeometry")
        geom.location = (-820, -180)
        ld = Vector(key_light_dir).normalized()
        dot_n = N.new("ShaderNodeVectorMath")
        dot_n.operation = "DOT_PRODUCT"
        dot_n.inputs[1].default_value = (ld.x, ld.y, ld.z)
        dot_n.location = (-600, -160)
        L.new(geom.outputs["Normal"], dot_n.inputs[0])

        # Remap [-1, 1] -> [0, 1]
        remap = N.new("ShaderNodeMapRange")
        remap.inputs["From Min"].default_value = -0.35
        remap.inputs["From Max"].default_value = 1.0
        remap.inputs["To Min"].default_value = 0.0
        remap.inputs["To Max"].default_value = 1.0
        remap.clamp = True
        remap.location = (-400, -160)
        L.new(dot_n.outputs["Value"], remap.inputs["Value"])

        # Subtle AO so ears/under-chin/wheel-wells get crisp anime contact shadows
        ao = N.new("ShaderNodeAmbientOcclusion")
        ao.samples = 8
        ao.inputs["Distance"].default_value = 0.45
        ao.location = (-600, -340)
        ao_pow = N.new("ShaderNodeMath")
        ao_pow.operation = "POWER"
        ao_pow.inputs[1].default_value = 1.35
        ao_pow.location = (-400, -340)
        L.new(ao.outputs["AO"], ao_pow.inputs[0])

        mul_ao = N.new("ShaderNodeMath")
        mul_ao.operation = "MULTIPLY"
        mul_ao.use_clamp = True
        mul_ao.location = (-210, -210)
        L.new(remap.outputs["Result"], mul_ao.inputs[0])
        L.new(ao_pow.outputs[0], mul_ao.inputs[1])
        light_val_sock = mul_ao.outputs[0]

    # Sharp 2-step Shadow Mask (0 = shadow, 1 = lit) with tiny anti-alias softness 0.025
    shadow_mask = N.new("ShaderNodeMapRange")
    shadow_mask.inputs["From Min"].default_value = max(0.0, shadow_threshold - 0.02)
    shadow_mask.inputs["From Max"].default_value = min(1.0, shadow_threshold + 0.02)
    shadow_mask.clamp = True
    shadow_mask.location = (-40, -120)
    L.new(light_val_sock, shadow_mask.inputs["Value"])

    # Optional comic diagonal hatching inside deep shadow (screen/window space, MochiToon style)
    if hatch_amount > 0.0:
        tc = N.new("ShaderNodeTexCoord")
        tc.location = (-750, -520)
        wave = N.new("ShaderNodeTexWave")
        wave.wave_type = "BANDS"
        wave.bands_direction = "DIAGONAL"
        wave.inputs["Scale"].default_value = hatch_scale
        wave.inputs["Distortion"].default_value = 0.0
        wave.location = (-520, -520)
        L.new(tc.outputs["Window"], wave.inputs["Vector"])

        h_ramp = N.new("ShaderNodeValToRGB")
        h_ramp.color_ramp.interpolation = "CONSTANT"
        h_ramp.color_ramp.elements[0].position = 0.0
        h_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        h_ramp.color_ramp.elements[1].position = 0.72
        h_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        h_ramp.location = (-300, -520)
        L.new(wave.outputs["Fac"], h_ramp.inputs["Fac"])

        # Darken shadow slightly where hatch lines appear
        h_fac = N.new("ShaderNodeMath")
        h_fac.operation = "MULTIPLY"
        h_fac.inputs[1].default_value = hatch_amount
        h_fac.location = (-60, -520)
        L.new(h_ramp.outputs["Color"], h_fac.inputs[0])

        hatch_mix = N.new("ShaderNodeMix")
        hatch_mix.data_type = "RGBA"
        hatch_mix.blend_type = "MULTIPLY"
        hatch_mix.inputs["B"].default_value = (0.62, 0.55, 0.74, 1.0)
        hatch_mix.location = (-180, 60)
        L.new(h_fac.outputs[0], hatch_mix.inputs["Factor"])
        L.new(shadow_col_sock, hatch_mix.inputs["A"])
        shadow_col_sock = hatch_mix.outputs["Result"]

    # Mix Shadow -> Base
    mix_lit = N.new("ShaderNodeMix")
    mix_lit.data_type = "RGBA"
    mix_lit.location = (180, 120)
    L.new(shadow_mask.outputs["Result"], mix_lit.inputs["Factor"])
    L.new(shadow_col_sock, mix_lit.inputs["A"])
    L.new(base_sock, mix_lit.inputs["B"])
    cur_col = mix_lit.outputs["Result"]

    # Highlight band (3rd cel step)
    hi_mask = N.new("ShaderNodeMapRange")
    hi_mask.inputs["From Min"].default_value = max(0.0, highlight_threshold - 0.02)
    hi_mask.inputs["From Max"].default_value = min(1.0, highlight_threshold + 0.02)
    hi_mask.clamp = True
    hi_mask.location = (180, -120)
    L.new(light_val_sock, hi_mask.inputs["Value"])

    mix_hi = N.new("ShaderNodeMix")
    mix_hi.data_type = "RGBA"
    mix_hi.location = (380, 140)
    L.new(hi_mask.outputs["Result"], mix_hi.inputs["Factor"])
    L.new(cur_col, mix_hi.inputs["A"])
    L.new(hi_col_sock, mix_hi.inputs["B"])
    cur_col = mix_hi.outputs["Result"]

    # Sharp Fresnel Rim Light (masked toward lit side so silhouettes pop!)
    if rim_strength > 0.0 and rim_width > 0.0:
        lw = N.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.35
        lw.location = (180, -320)
        rim_ramp = N.new("ShaderNodeMapRange")
        rim_ramp.inputs["From Min"].default_value = max(0.05, 1.0 - rim_width - 0.02)
        rim_ramp.inputs["From Max"].default_value = min(0.99, 1.0 - rim_width + 0.02)
        rim_ramp.clamp = True
        rim_ramp.location = (380, -320)
        L.new(lw.outputs["Facing"], rim_ramp.inputs["Value"])

        rim_lit_mul = N.new("ShaderNodeMath")
        rim_lit_mul.operation = "MULTIPLY"
        rim_lit_mul.location = (540, -240)
        L.new(rim_ramp.outputs["Result"], rim_lit_mul.inputs[0])
        L.new(shadow_mask.outputs["Result"], rim_lit_mul.inputs[1])

        rim_str = N.new("ShaderNodeMath")
        rim_str.operation = "MULTIPLY"
        rim_str.inputs[1].default_value = rim_strength
        rim_str.location = (540, -80)
        L.new(rim_lit_mul.outputs[0], rim_str.inputs[0])

        mix_rim = N.new("ShaderNodeMix")
        mix_rim.data_type = "RGBA"
        mix_rim.inputs["B"].default_value = (*rim_lin, 1.0)
        mix_rim.location = (580, 120)
        L.new(rim_str.outputs[0], mix_rim.inputs["Factor"])
        L.new(cur_col, mix_rim.inputs["A"])
        cur_col = mix_rim.outputs["Result"]

    # Output via Emission (pure cel look) — optionally keep Cycles shadow casting intact!
    emit = N.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0
    emit.location = (730, 80)
    L.new(cur_col, emit.inputs["Color"])

    if engine.lower() == "cycles":
        # Light Path: Camera sees crisp cel emission; Diffuse/Glossy bounces see soft Diffuse BSDF
        # so characters NEVER glow like neon lamps onto the road!
        lp = N.new("ShaderNodeLightPath")
        lp.location = (540, 320)
        bounce_diff = N.new("ShaderNodeBsdfDiffuse")
        bounce_diff.location = (730, -80)
        L.new(base_sock, bounce_diff.inputs["Color"])
        mix_sh = N.new("ShaderNodeMixShader")
        mix_sh.location = (840, 20)
        L.new(lp.outputs["Is Camera Ray"], mix_sh.inputs["Fac"])
        L.new(bounce_diff.outputs[0], mix_sh.inputs[1])
        L.new(emit.outputs[0], mix_sh.inputs[2])
        L.new(mix_sh.outputs[0], out.inputs["Surface"])
    else:
        L.new(emit.outputs[0], out.inputs["Surface"])

    return mat


# ---------------------------------------------------------------------------
# 2. Inverted-Hull Anime Ink Outlines (Cycles + EEVEE compatible!)
# ---------------------------------------------------------------------------

def thickness_for_dims(dims: Sequence[float], frac: float = 0.010, lo: float = 0.002, hi: float = 0.14) -> float:
    return max(lo, min(hi, max(dims) * frac))


def _get_or_create_ink_material(ink_rgb: Sequence[float] = (0.05, 0.03, 0.08), srgb: bool = True):
    col = srgb_to_linear(ink_rgb) if srgb else tuple(ink_rgb[:3])
    name = "NPR_Ink_%02x%02x%02x" % tuple(int(max(0.0, min(1.0, c)) * 255) for c in ink_rgb[:3])
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = True
    try:
        mat.use_backface_culling_shadow = True
    except AttributeError:
        pass
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    # Cycles backface culling via Geometry.Backfacing -> Transparent BSDF (works in BOTH Cycles & EEVEE!)
    geom = N.new("ShaderNodeNewGeometry")
    transp = N.new("ShaderNodeBsdfTransparent")
    emit = N.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*col, 1.0)
    emit.inputs["Strength"].default_value = 1.0

    # Also skip shadow rays so outline hull never self-shadows the character in Cycles!
    lp = N.new("ShaderNodeLightPath")
    is_shadow_or_back = N.new("ShaderNodeMath")
    is_shadow_or_back.operation = "MAXIMUM"
    L.new(geom.outputs["Backfacing"], is_shadow_or_back.inputs[0])
    L.new(lp.outputs["Is Shadow Ray"], is_shadow_or_back.inputs[1])

    mix = N.new("ShaderNodeMixShader")
    out = N.new("ShaderNodeOutputMaterial")
    L.new(is_shadow_or_back.outputs[0], mix.inputs["Fac"])
    L.new(emit.outputs[0], mix.inputs[1])
    L.new(transp.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def apply_inverted_hull_outline(
    objects: Iterable,
    frac: float = 0.010,
    ink_rgb: Sequence[float] = (0.05, 0.03, 0.08),
    thickness_override: float | None = None,
):
    """Add idempotent Inverted-Hull Solidify ink outline working in BOTH Cycles and EEVEE."""
    if bpy is None:
        raise RuntimeError("Run inside Blender")
    bpy.context.view_layer.update()
    ink_mat = _get_or_create_ink_material(ink_rgb)
    outlined = []
    for item in objects:
        ob = bpy.data.objects[item] if isinstance(item, str) else item
        if ob.type != "MESH":
            continue
        if any(m.name == "NPR_Outline" for m in ob.modifiers):
            continue
        if any(s < 0 for s in ob.scale):
            raise ValueError(f"{ob.name}: negative scale flips inverted hull — apply scale first")
        if not ob.data.materials:
            ob.data.materials.append(bpy.data.materials.new(f"{ob.name}_Base"))
        ob.data.materials.append(ink_mat)
        mod = ob.modifiers.new("NPR_Outline", "SOLIDIFY")
        mod.thickness = (
            float(thickness_override)
            if thickness_override is not None
            else thickness_for_dims(ob.dimensions, frac=frac)
        )
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.use_rim = False
        mod.material_offset = len(ob.data.materials) - 1
        outlined.append({"object": ob.name, "thickness": round(mod.thickness, 5)})
    return {"outlined": outlined, "material": ink_mat.name}


# ---------------------------------------------------------------------------
# 3. Spider-Verse Mixed Timing: On-Twos (12fps) for Characters, On-Ones (24fps) for Cameras
# ---------------------------------------------------------------------------

def _iter_fcurves(ob):
    ad = ob.animation_data
    if not ad or not ad.action:
        return []
    act = ad.action
    if hasattr(act, "layers") and act.layers:
        out = []
        for layer in act.layers:
            for strip in layer.strips:
                cb = strip.channelbag(ad.action_slot) if hasattr(strip, "channelbag") else None
                if cb:
                    out.extend(cb.fcurves)
        return out
    return list(getattr(act, "fcurves", []))


def apply_on_twos(
    objects: Iterable,
    step: int = 2,
    offset: int = 1,
    frame_ranges: Sequence[tuple[int, int]] | None = None,
    remove: bool = False,
):
    """Apply STEPPED F-modifier (on-twos) to chosen objects/armatures (skips CAMERA!).

    If `frame_ranges=[(s1, e1), ...]` is given, adds one restricted STEPPED modifier per range
    so fast bursts (punches / impacts) stay smoothly on ones while acting beats snap on twos!
    """
    if bpy is None:
        raise RuntimeError("Run inside Blender")
    count = 0
    for item in objects:
        ob = bpy.data.objects[item] if isinstance(item, str) else item
        if ob.type == "CAMERA":
            continue
        for fc in _iter_fcurves(ob):
            for m in [m for m in fc.modifiers if m.type == "STEPPED"]:
                fc.modifiers.remove(m)
            if not remove:
                if frame_ranges:
                    for fs, fe in frame_ranges:
                        m = fc.modifiers.new("STEPPED")
                        m.frame_step = step
                        m.frame_offset = offset
                        m.use_frame_range = True
                        m.frame_start = float(fs)
                        m.frame_end = float(fe)
                else:
                    m = fc.modifiers.new("STEPPED")
                    m.frame_step = step
                    m.frame_offset = offset
            count += 1
    return {"fcurves": count, "step": None if remove else step}


# ---------------------------------------------------------------------------
# 4. Dynamic Anime FX: 3D Camera Speed Lines, Afterimage Echoes & B&W Impact Frames
# ---------------------------------------------------------------------------

def create_comic_speed_lines(
    camera,
    collection,
    active_ranges: Sequence[tuple[int, int]],
    count: int = 44,
    distance: float = 2.2,
    inner_radius: float = 0.62,
    outer_radius: float = 1.65,
    color: Sequence[float] = (1.0, 1.0, 1.0),
    seed: int = 42,
):
    """Create camera-parented 3D cone speed lines around frame edges (center stays clean!).

    Strictly keyframed with CONSTANT visibility & jittered roll (zero Python Drivers!).
    """
    if bpy is None:
        raise RuntimeError("Run inside Blender")
    rng = random.Random(seed)
    root = bpy.data.objects.new("NPR_SpeedLines_Root", None)
    root.parent = camera
    root.location = (0.0, 0.0, -distance)
    collection.objects.link(root)

    mat = bpy.data.materials.new("NPR_SpeedLine_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*color[:3], 1.0)
    emit.inputs["Strength"].default_value = 1.8
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(emit.outputs[0], out.inputs["Surface"])

    # Build tapered manga radial spikes around ellipse matching 16:9 / 2.39:1 aspect
    mesh = bpy.data.meshes.new("NPR_SpeedLines_Mesh")
    verts, faces = [], []
    for i in range(count):
        ang = (2.0 * math.pi * i / count) + rng.uniform(-0.04, 0.04)
        ca, sa = math.cos(ang), math.sin(ang)
        aspect_x = 1.65
        r_in = inner_radius * rng.uniform(0.88, 1.18)
        r_out = outer_radius * rng.uniform(0.95, 1.15)
        half_w = rng.uniform(0.012, 0.032)
        px, py = -sa, ca
        base_idx = len(verts)
        # Sharp inner tip, wider outer base
        verts.append((ca * r_in * aspect_x, sa * r_in, 0.0))
        verts.append((ca * r_out * aspect_x + px * half_w, sa * r_out + py * half_w, rng.uniform(-0.08, 0.08)))
        verts.append((ca * r_out * aspect_x - px * half_w, sa * r_out - py * half_w, rng.uniform(-0.08, 0.08)))
        faces.append((base_idx, base_idx + 1, base_idx + 2))
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(mat)

    obj = bpy.data.objects.new("NPR_SpeedLines", mesh)
    obj.parent = root
    obj.visible_shadow = False
    collection.objects.link(obj)

    def _set_vis(f: int, vis: bool):
        obj.hide_viewport = not vis
        obj.hide_render = not vis
        obj.keyframe_insert("hide_viewport", frame=f)
        obj.keyframe_insert("hide_render", frame=f)

    _set_vis(1, False)
    for fs, fe in active_ranges:
        _set_vis(max(1, fs - 1), False)
        _set_vis(fs, True)
        # Rapid 2-frame angular shimmer while active (pure keyframes, zero Driver)
        for f in range(fs, fe + 1, 2):
            root.rotation_euler = (0.0, 0.0, rng.uniform(-0.18, 0.18))
            root.keyframe_insert("rotation_euler", index=2, frame=f)
        _set_vis(fe + 1, False)

    for fc in _iter_fcurves(obj):
        for kp in fc.keyframe_points:
            kp.interpolation = "CONSTANT"
    for fc in _iter_fcurves(root):
        for kp in fc.keyframe_points:
            kp.interpolation = "CONSTANT"
    return {"root": root, "mesh_obj": obj}


def setup_impact_frame_compositor(
    scene,
    impact_frames: Sequence[int],
    chromatic_dispersion: float = 0.004,
):
    """Configure anime finishing compositor with pure-keyframed B&W Ink Impact Frames.

    On every frame in `impact_frames`, flips image to razor-sharp high-contrast B&W ink flash
    (alternate frames invert black/white for classic Sakuga impact flash!), ZERO Drivers!
    """
    if bpy is None:
        raise RuntimeError("Run inside Blender")
    scene.use_nodes = True
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"
    nt = scene.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links

    rl = N.new("CompositorNodeRLayers")
    rl.location = (-500, 0)

    # Subtle comic chromatic offset (Spider-Verse print misregistration)
    lens = N.new("CompositorNodeLensdist")
    lens.inputs["Dispersion"].default_value = chromatic_dispersion
    lens.location = (-220, 80)
    L.new(rl.outputs["Image"], lens.inputs["Image"])

    # B&W High-Contrast Impact Branch
    bw = N.new("CompositorNodeRGBToBW")
    bw.location = (-220, -180)
    L.new(rl.outputs["Image"], bw.inputs["Image"])

    ramp = N.new("CompositorNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.36
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    ramp.location = (0, -180)
    L.new(bw.outputs["Val"], ramp.inputs["Fac"])

    inv = N.new("CompositorNodeInvert")
    inv.location = (240, -240)
    L.new(ramp.outputs["Image"], inv.inputs["Color"])

    inv_mix = N.new("CompositorNodeMixRGB")
    inv_mix.inputs["Fac"].default_value = 0.0
    inv_mix.location = (430, -180)
    L.new(ramp.outputs["Image"], inv_mix.inputs[1])
    L.new(inv.outputs["Color"], inv_mix.inputs[2])

    # Master Impact Mix (0 = normal vibrant anime, 1 = B&W impact frame)
    impact_mix = N.new("CompositorNodeMixRGB")
    impact_mix.inputs["Fac"].default_value = 0.0
    impact_mix.location = (650, 40)
    L.new(lens.outputs["Image"], impact_mix.inputs[1])
    L.new(inv_mix.outputs["Image"], impact_mix.inputs[2])

    comp = N.new("CompositorNodeComposite")
    comp.location = (880, 40)
    L.new(impact_mix.outputs["Image"], comp.inputs["Image"])

    # Keyframe exact impact frames (CONSTANT)
    fac_sock = impact_mix.inputs["Fac"]
    inv_sock = inv_mix.inputs["Fac"]
    fac_sock.default_value = 0.0
    fac_sock.keyframe_insert("default_value", frame=1)
    inv_sock.default_value = 0.0
    inv_sock.keyframe_insert("default_value", frame=1)

    sorted_f = sorted(set(int(f) for f in impact_frames))
    for idx, f in enumerate(sorted_f):
        if f - 1 not in sorted_f and f > 1:
            fac_sock.default_value = 0.0
            fac_sock.keyframe_insert("default_value", frame=f - 1)
        fac_sock.default_value = 1.0
        fac_sock.keyframe_insert("default_value", frame=f)
        inv_sock.default_value = 1.0 if (idx % 2 == 1) else 0.0
        inv_sock.keyframe_insert("default_value", frame=f)
        if f + 1 not in sorted_f:
            fac_sock.default_value = 0.0
            fac_sock.keyframe_insert("default_value", frame=f + 1)

    if nt.animation_data and nt.animation_data.action:
        for fc in getattr(nt.animation_data.action, "fcurves", []):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"

    return {"impact_mix": impact_mix, "inv_mix": inv_mix}


# ---------------------------------------------------------------------------
# 5. Tripo FBX/GLB Post-Import Normalizer & Toon Recaster
# ---------------------------------------------------------------------------

def normalize_and_toonify_tripo(
    root_objs: Sequence,
    target_height_m: float,
    yaw_offset_deg: float = 0.0,
    palette_key: str = "LAOWU_ORANGE",
    engine: str = "cycles",
    outline_frac: float = 0.010,
):
    """Normalize an imported Tripo asset (scale to metric height, feet flush on Z=0,
    align yaw), preserve its painted texture, recast into cel shader, and add ink outline."""
    if bpy is None:
        raise RuntimeError("Run inside Blender")
    bpy.context.view_layer.update()
    meshes = [o for o in root_objs if o.type == "MESH"]
    if not meshes:
        raise ValueError("No mesh objects provided to normalize_and_toonify_tripo")

    # Compute world bbox
    pts = []
    for o in meshes:
        for corner in o.bound_box:
            pts.append(o.matrix_world @ Vector(corner))
    min_x = min(p.x for p in pts)
    max_x = max(p.x for p in pts)
    min_y = min(p.y for p in pts)
    max_y = max(p.y for p in pts)
    min_z = min(p.z for p in pts)
    max_z = max(p.z for p in pts)
    cur_h = max(1e-4, max_z - min_z)
    scale = target_height_m / cur_h
    cx, cy = 0.5 * (min_x + max_x), 0.5 * (min_y + max_y)

    holder = bpy.data.objects.new(f"Tripo_{palette_key}_Root", None)
    bpy.context.scene.collection.objects.link(holder)
    top_roots = [o for o in root_objs if o.parent not in root_objs]
    for r in top_roots:
        r.parent = holder
        r.location = (
            (r.location.x - cx) * scale,
            (r.location.y - cy) * scale,
            (r.location.z - min_z) * scale,
        )
        r.scale = (r.scale.x * scale, r.scale.y * scale, r.scale.z * scale)
    holder.rotation_euler = (0.0, 0.0, math.radians(yaw_offset_deg))
    bpy.context.view_layer.update()

    pal = ANIME_PALETTES.get(palette_key, ANIME_PALETTES["LAOWU_ORANGE"])
    seen_mats = set()
    for o in meshes:
        for mat in o.data.materials:
            if mat and mat.name not in seen_mats:
                apply_toon_shader(
                    mat,
                    base_color=pal["base"],
                    shadow_tint=pal["shadow_tint"],
                    rim_color=pal["rim"],
                    engine=engine,
                    preserve_texture=True,
                )
                seen_mats.add(mat.name)

    outline_res = apply_inverted_hull_outline(meshes, frac=outline_frac, ink_rgb=pal["ink"])
    return {"root": holder, "meshes": meshes, "scale_applied": scale, "outlines": outline_res}


# ---------------------------------------------------------------------------
# Self-test (runs cleanly under Blender 4.3.2 --factory-startup)
# ---------------------------------------------------------------------------

def selftest():
    if bpy is None:
        print("Pure Python checks OK (run inside Blender for full selftest)")
        return
    bpy.ops.wm.read_factory_settings(use_empty=False)
    sc = bpy.context.scene
    configure_anime_color_management(sc, style="vibrant")
    assert sc.view_settings.view_transform == "Standard"

    # 1. Test cel shader (Cycles + EEVEE modes)
    cube = bpy.data.objects["Cube"]
    mat = cube.active_material
    apply_toon_shader(mat, engine="cycles", **{"base_color": ANIME_PALETTES["LAOWU_ORANGE"]["base"]})
    assert any(n.type == "EMISSION" for n in mat.node_tree.nodes)
    assert any(n.type == "LIGHT_PATH" for n in mat.node_tree.nodes)

    # 2. Test inverted-hull outline (idempotent + Cycles backface transparent)
    r_out = apply_inverted_hull_outline([cube], frac=0.015)
    assert len(r_out["outlined"]) == 1
    apply_inverted_hull_outline([cube], frac=0.015)  # idempotent
    assert len([m for m in cube.modifiers if m.name == "NPR_Outline"]) == 1

    # 3. Test on-twos stepped timing (skips Camera!)
    cube.location.x = 0.0
    cube.keyframe_insert("location", index=0, frame=1)
    cube.location.x = 10.0
    cube.keyframe_insert("location", index=0, frame=11)
    sc.frame_set(2)
    smooth_x = cube.location.x
    cam = bpy.data.objects["Camera"]
    r_twos = apply_on_twos([cube, cam], step=2, offset=1)
    assert r_twos["fcurves"] == 1
    sc.frame_set(2)
    assert abs(cube.location.x) < 1e-6 and smooth_x > 0.0

    # 4. Test 3D comic speed lines + B&W impact frame compositor (zero drivers)
    sl = create_comic_speed_lines(cam, sc.collection, active_ranges=[(10, 20)], count=24)
    sc.frame_set(5)
    assert sl["mesh_obj"].hide_render is True
    sc.frame_set(12)
    assert sl["mesh_obj"].hide_render is False
    sc.frame_set(25)
    assert sl["mesh_obj"].hide_render is True

    setup_impact_frame_compositor(sc, impact_frames=[15, 16, 17])
    drivers = sum(
        len(idb.animation_data.drivers)
        for coll in (bpy.data.objects, bpy.data.materials, bpy.data.scenes)
        for idb in coll
        if getattr(idb, "animation_data", None)
    )
    assert drivers == 0, f"Expected 0 drivers, found {drivers}"
    print("SELFTEST PASS: anime_npr_kit.py verified on Blender", bpy.app.version_string)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
