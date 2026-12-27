"""Procedural Cycles AgX CRT phosphor subpixel & curved-glass shader helper.

Inspired by Gumball2415/subpixel-display-crt (Thomas Radeke / Persune TV CRT Emulator)
and adapted for zero-external-dependency Blender 4.3 & 4.5 Cycles + AgX rendering.
"""
from __future__ import annotations

import bpy


def make_crt_screen_material(
    name: str,
    image: bpy.types.Image,
    *,
    emission_strength: float = 3.2,
    scanline_count: float = 240.0,
    triad_count: float = 320.0,
    glass_coat: float = 0.85,
    glass_roughness: float = 0.06,
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> bpy.types.Material:
    """Create a physically plausible retro CRT screen shader with RGB phosphor triads,
    horizontal scanlines, dark phosphor backing, and glossy curved outer glass coat."""
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.015, 0.020, 0.018, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.14
    bsdf.inputs["Specular IOR Level"].default_value = 0.55
    bsdf.inputs["Coat Weight"].default_value = glass_coat
    bsdf.inputs["Coat Roughness"].default_value = glass_roughness
    bsdf.inputs["Coat IOR"].default_value = 1.52

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])

    # Source image texture
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = "CLIP"
    nt.links.new(tc.outputs["UV"], tex.inputs["Vector"])

    # Horizontal scanlines: 0.72 + 0.28 * sin(v * scanline_count * 2*pi)
    mul_y = nt.nodes.new("ShaderNodeMath")
    mul_y.operation = "MULTIPLY"
    mul_y.inputs[1].default_value = scanline_count * 6.2831853
    nt.links.new(sep.outputs["Y"], mul_y.inputs[0])

    sin_y = nt.nodes.new("ShaderNodeMath")
    sin_y.operation = "SINE"
    nt.links.new(mul_y.outputs["Value"], sin_y.inputs[0])

    scan = nt.nodes.new("ShaderNodeMapRange")
    scan.inputs["From Min"].default_value = -1.0
    scan.inputs["From Max"].default_value = 1.0
    scan.inputs["To Min"].default_value = 0.58
    scan.inputs["To Max"].default_value = 1.12
    nt.links.new(sin_y.outputs["Value"], scan.inputs["Value"])

    # RGB phosphor vertical subpixel aperture grille (Trinitron-style subtle triad)
    mul_x = nt.nodes.new("ShaderNodeMath")
    mul_x.operation = "MULTIPLY"
    mul_x.inputs[1].default_value = triad_count * 6.2831853
    nt.links.new(sep.outputs["X"], mul_x.inputs[0])

    comb_mask = nt.nodes.new("ShaderNodeCombineColor")
    for idx, phase in enumerate((0.0, 2.0943951, 4.1887902)):
        add_p = nt.nodes.new("ShaderNodeMath")
        add_p.operation = "ADD"
        add_p.inputs[1].default_value = phase
        nt.links.new(mul_x.outputs["Value"], add_p.inputs[0])

        s_p = nt.nodes.new("ShaderNodeMath")
        s_p.operation = "SINE"
        nt.links.new(add_p.outputs["Value"], s_p.inputs[0])

        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = -1.0
        mr.inputs["From Max"].default_value = 1.0
        mr.inputs["To Min"].default_value = 0.72
        mr.inputs["To Max"].default_value = 1.25
        nt.links.new(s_p.outputs["Value"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], comb_mask.inputs[idx])

    # Multiply texture * phosphor triad * scanline * tint
    mix1 = nt.nodes.new("ShaderNodeMix")
    mix1.data_type = "RGBA"
    mix1.blend_type = "MULTIPLY"
    mix1.inputs["Factor"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], mix1.inputs["A"])
    nt.links.new(comb_mask.outputs["Color"], mix1.inputs["B"])

    mix2 = nt.nodes.new("ShaderNodeMix")
    mix2.data_type = "RGBA"
    mix2.blend_type = "MULTIPLY"
    mix2.inputs["Factor"].default_value = 1.0
    nt.links.new(mix1.outputs["Result"], mix2.inputs["A"])
    nt.links.new(scan.outputs["Result"], mix2.inputs["B"])

    mix3 = nt.nodes.new("ShaderNodeMix")
    mix3.data_type = "RGBA"
    mix3.blend_type = "MULTIPLY"
    mix3.inputs["Factor"].default_value = 1.0
    mix3.inputs["B"].default_value = (*tint, 1.0)
    nt.links.new(mix2.outputs["Result"], mix3.inputs["A"])

    nt.links.new(mix3.outputs["Result"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = emission_strength
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m
