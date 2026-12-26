# -*- coding: utf-8 -*-
"""Shared constants, coordinates, and Blender 4.3 safe utilities for Red Coast Base (1971)."""
import math
import os
import shutil

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")
OUT_DIR = os.path.join(ROOT_DIR, "output")
BLEND_PATH = os.path.join(ROOT_DIR, "red_coast_base.blend")

BLENDER_BIN = os.environ.get("BLENDER_BIN") or shutil.which("blender") or "blender"
FFMPEG_BIN = os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "ffmpeg"

# Timeline
FPS = 24
FRAME_START = 1
FRAME_END = 288  # 12.0 seconds

# Exact Shared Coordinates (meters, Z=0 is flat summit plateau)
ANTENNA_CENTER = (0.0, 4.0, 0.0)
ANTENNA_PEDESTAL_RADIUS = 8.5
ANTENNA_PEDESTAL_TOP_Z = 3.6
ANTENNA_PIVOT = (0.0, 4.0, 12.2)
ANTENNA_DISH_RADIUS = 14.0
ANTENNA_AZIMUTH_DEG = 118.0
ANTENNA_ELEV_START_DEG = 34.0
ANTENNA_ELEV_END_DEG = 56.0
ANTENNA_SLEW_END_FRAME = 155
BEAM_CHARGE_START = 135
BEAM_FIRE_FRAME = 172

WAVEGUIDE_BUNKER_PORT = (-9.5, -1.8, 2.2)
WAVEGUIDE_ANTENNA_PORT = (-7.4, 1.5, 2.2)

BUNKER_CENTER = (-16.75, -7.5, 0.0)
TOWER_CENTER = (16.0, -7.5, 0.0)
GUARDHOUSE_CENTER = (13.8, -15.5, 0.0)
TRUCK_CENTER = (8.0, -10.0, 0.0)
TRUCK_YAW_DEG = 22.0

FLOODLIGHT_POSITIONS = [
    (-11.5, 11.5, 0.0),
    (12.0, 11.0, 0.0),
    (18.5, 2.0, 0.0),
    (-13.5, -15.0, 0.0),
]

PLATEAU_X = (-26.0, 26.0)
PLATEAU_Y = (-18.0, 18.0)


def ensure_collection(name: str, parent=None):
    import bpy
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        target = parent if parent is not None else bpy.context.scene.collection
        target.children.link(col)
    return col


def link_obj(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
    return obj


def set_bsdf(bsdf, name: str, value):
    sock = bsdf.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def make_material(name: str, base_color=(0.5, 0.5, 0.5, 1.0), metallic=0.0,
                  roughness=0.5, specular=0.5, coat=0.0,
                  emission_color=None, emission_strength=0.0, alpha=1.0):
    import bpy
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (300, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, 0)
    set_bsdf(bsdf, "Base Color", base_color)
    set_bsdf(bsdf, "Metallic", metallic)
    set_bsdf(bsdf, "Roughness", roughness)
    set_bsdf(bsdf, "Specular IOR Level", specular)
    set_bsdf(bsdf, "Coat Weight", coat)
    set_bsdf(bsdf, "Alpha", alpha)
    if emission_color is not None and emission_strength > 0.0:
        set_bsdf(bsdf, "Emission Color", emission_color)
        set_bsdf(bsdf, "Emission Strength", emission_strength)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def add_noise_weathering(mat, scale=8.0, detail=6.0, rough_min=0.35, rough_max=0.85,
                         bump_strength=0.12, color_a=(0.35, 0.36, 0.38, 1.0),
                         color_b=(0.22, 0.23, 0.25, 1.0), snow_top=False, snow_thresh=0.68):
    """Add rich procedural weathering + optional snow dusting on upward normals."""
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return mat

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-900, 0)

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-680, 120)
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = detail
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    # Color variation
    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.location = (-420, 220)
    mix_col.inputs["A"].default_value = color_a
    mix_col.inputs["B"].default_value = color_b
    nt.links.new(noise.outputs["Fac"], mix_col.inputs["Factor"])

    # Roughness variation
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (-420, -40)
    mr.inputs["From Min"].default_value = 0.25
    mr.inputs["From Max"].default_value = 0.75
    mr.inputs["To Min"].default_value = rough_min
    mr.inputs["To Max"].default_value = rough_max
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])

    # Bump
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-220, -240)
    bump.inputs["Strength"].default_value = bump_strength
    bump.inputs["Distance"].default_value = 0.04
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    if snow_top:
        geom = nt.nodes.new("ShaderNodeNewGeometry")
        geom.location = (-900, 380)
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        sep.location = (-700, 380)
        nt.links.new(geom.outputs["Normal"], sep.inputs["Vector"])

        snow_ramp = nt.nodes.new("ShaderNodeMapRange")
        snow_ramp.location = (-480, 420)
        snow_ramp.inputs["From Min"].default_value = snow_thresh
        snow_ramp.inputs["From Max"].default_value = min(0.98, snow_thresh + 0.18)
        snow_ramp.inputs["To Min"].default_value = 0.0
        snow_ramp.inputs["To Max"].default_value = 0.88
        nt.links.new(sep.outputs["Z"], snow_ramp.inputs["Value"])

        mix_snow = nt.nodes.new("ShaderNodeMix")
        mix_snow.data_type = "RGBA"
        mix_snow.location = (-200, 260)
        mix_snow.inputs["B"].default_value = (0.86, 0.90, 0.96, 1.0)
        nt.links.new(snow_ramp.outputs["Result"], mix_snow.inputs["Factor"])
        nt.links.new(mix_col.outputs["Result"], mix_snow.inputs["A"])
        nt.links.new(mix_snow.outputs["Result"], bsdf.inputs["Base Color"])

        mix_rough = nt.nodes.new("ShaderNodeMix")
        mix_rough.data_type = "FLOAT"
        mix_rough.location = (-200, 0)
        mix_rough.inputs["B"].default_value = 0.72
        nt.links.new(snow_ramp.outputs["Result"], mix_rough.inputs["Factor"])
        nt.links.new(mr.outputs["Result"], mix_rough.inputs["A"])
        nt.links.new(mix_rough.outputs["Result"], bsdf.inputs["Roughness"])
    else:
        nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

    return mat


def smooth_shade(obj, angle_deg=35.0):
    if obj.type != "MESH" or not obj.data:
        return
    mesh = obj.data
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
