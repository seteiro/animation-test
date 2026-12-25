# ============================================================================
#  mod_step_stage.py — V2-STAGE-01 高耸主角圣诞树与高定互动舞台道具
#  Collection: Hero_Step_Stage
#  单位: 米; Z 向上; 相机在 -Y 侧; 所有动画仅使用 Shader Value / 关键帧.
#  本模块不写入 .blend，不生成外链图片；PIL 可用时文字贴图直接打包进 .blend.
# ============================================================================

import os
import sys
import math
import json
import random
from array import array

sys.dont_write_bytecode = True

import bpy
import bmesh
from mathutils import Vector

# ---- frozen contract -------------------------------------------------------
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)
import film_spec as SPEC  # noqa: E402

BENCH_Z = SPEC.BENCH_Z
PROPS = SPEC.PROPS
OUTPUT_DIR = SPEC.OUTPUT_DIR

try:  # Blender 官方构建通常没有 PIL；此时自动使用 Blender 3D 字体网格.
    from PIL import Image, ImageDraw, ImageFont, ImageFilter  # noqa: F401
    _HAS_PIL = True
except Exception:
    _HAS_PIL = False

try:
    import numpy as _np
except Exception:
    _np = None

_FONT_CACHE = {}


# ---------------------------------------------------------------------------
# generic scene / mesh helpers
# ---------------------------------------------------------------------------

def _link(obj, collection):
    for col in list(obj.users_collection):
        col.objects.unlink(obj)
    collection.objects.link(obj)
    return obj


def _empty(name, collection, location=(0.0, 0.0, 0.0), parent=None):
    obj = bpy.data.objects.new(name, None)
    _link(obj, collection)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.008
    obj.location = location
    if parent is not None:
        obj.parent = parent
    return obj


def _mesh_object(name, bm, collection, material=None, parent=None, location=(0.0, 0.0, 0.0)):
    bm.normal_update()
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    _link(obj, collection)
    obj.location = location
    if parent is not None:
        obj.parent = parent
    if material is not None:
        mesh.materials.append(material)
    return obj


def _beveled_box(name, size, location, material, collection, parent=None,
                 bevel=0.002, segments=3, origin_bottom=False):
    sx, sy, sz = (float(v) for v in size)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts[:])
    zoff = sz * 0.5 if origin_bottom else 0.0
    bmesh.ops.translate(bm, vec=(location[0], location[1], location[2] + zoff), verts=bm.verts[:])
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges[:]),
            offset=min(float(bevel), min(sx, sy, sz) * 0.22),
            segments=segments,
            affect="EDGES",
        )
    return _mesh_object(name, bm, collection, material, parent, location=(0.0, 0.0, 0.0))


def _plain_box(name, size, location, material, collection, parent=None):
    return _beveled_box(name, size, location, material, collection, parent, bevel=0.0, segments=1)


def _icosphere(name, radius, location, material, collection, parent=None, subdivisions=2):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=float(radius))
    bmesh.ops.translate(bm, vec=location, verts=bm.verts[:])
    return _mesh_object(name, bm, collection, material, parent)


def _cone(name, radius, height, location, material, collection, parent=None, vertices=40):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=vertices,
        radius1=float(radius),
        radius2=0.0,
        depth=float(height),
    )
    bmesh.ops.translate(bm, vec=location, verts=bm.verts[:])
    return _mesh_object(name, bm, collection, material, parent)


def _cylinder(name, radius, height, location, material, collection, parent=None, vertices=32):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=vertices,
        radius1=float(radius),
        radius2=float(radius),
        depth=float(height),
    )
    bmesh.ops.translate(bm, vec=location, verts=bm.verts[:])
    return _mesh_object(name, bm, collection, material, parent)


def _lathe(name, profile, location, material, collection, parent=None, segments=48):
    """绕 Z 轴旋转闭合剖面；profile 为 (radius, z) 列表。"""
    verts = []
    for radius, z in profile:
        for i in range(segments):
            a = 2.0 * math.pi * i / segments
            verts.append((float(radius) * math.cos(a), float(radius) * math.sin(a), float(z)))
    faces = []
    for ring in range(len(profile) - 1):
        for i in range(segments):
            j = (i + 1) % segments
            a = ring * segments + i
            b = ring * segments + j
            c = (ring + 1) * segments + j
            d = (ring + 1) * segments + i
            faces.append((a, b, c, d))
    top_center = len(verts)
    verts.append((0.0, 0.0, float(profile[0][1])))
    bottom_center = len(verts)
    verts.append((0.0, 0.0, float(profile[-1][1])))
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((top_center, j, i))
        a = (len(profile) - 1) * segments + i
        b = (len(profile) - 1) * segments + j
        faces.append((bottom_center, a, b))
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bpy.data.meshes.remove(mesh)
    return _mesh_object(name, bm, collection, material, parent, location)


def _torus(name, major_radius, minor_radius, location, material, collection,
           parent=None, major_segments=48, minor_segments=8):
    verts = []
    faces = []
    for i in range(major_segments):
        u = 2.0 * math.pi * i / major_segments
        cu, su = math.cos(u), math.sin(u)
        for j in range(minor_segments):
            v = 2.0 * math.pi * j / minor_segments
            cv, sv = math.cos(v), math.sin(v)
            r = major_radius + minor_radius * cv
            verts.append((r * cu, r * su, minor_radius * sv))
    for i in range(major_segments):
        ni = (i + 1) % major_segments
        for j in range(minor_segments):
            nj = (j + 1) % minor_segments
            a = i * minor_segments + j
            b = ni * minor_segments + j
            c = ni * minor_segments + nj
            d = i * minor_segments + nj
            faces.append((a, b, c, d))
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    _link(obj, collection)
    obj.location = location
    if parent is not None:
        obj.parent = parent
    mesh.materials.append(material)
    return obj


def _plane(name, width, height, location, rotation, material, collection, parent=None):
    w, h = float(width) * 0.5, float(height) * 0.5
    verts = [(-w, -h, 0.0), (w, -h, 0.0), (w, h, 0.0), (-w, h, 0.0)]
    faces = [(0, 1, 2, 3)]
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    uv = mesh.uv_layers.new(name="UVMap")
    for loop, co in zip(uv.data, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]):
        loop.uv = co
    obj = bpy.data.objects.new(name, mesh)
    _link(obj, collection)
    obj.location = location
    obj.rotation_euler = rotation
    if parent is not None:
        obj.parent = parent
    mesh.materials.append(material)
    return obj


def _polygon_xz_prism(name, points, thickness, location, material, collection,
                      parent=None, bevel=0.0):
    """在 XZ 平面挤出多边形，正面朝向 -Y。"""
    n = len(points)
    verts = []
    for y in (-thickness * 0.5, thickness * 0.5):
        verts.extend((float(x), y, float(z)) for x, z in points)
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges[:]), offset=bevel, segments=2, affect="EDGES")
    bpy.data.meshes.remove(mesh)
    return _mesh_object(name, bm, collection, material, parent, location)


def _star_points(outer, inner, count=4, phase=math.pi * 0.5):
    pts = []
    for i in range(count * 2):
        a = phase + math.pi * i / count
        r = outer if i % 2 == 0 else inner
        pts.append((r * math.cos(a), r * math.sin(a)))
    return pts


def _scalloped_ring(name, outer_r, inner_r, depth, lobes, location, material,
                    collection, parent=None, segments=128):
    """8 瓣波浪环，位于 XZ 平面，用于徽章槽与金勾细亮边。"""
    verts = []
    for y in (-depth * 0.5, depth * 0.5):
        for r in (outer_r, inner_r):
            for i in range(segments):
                a = 2.0 * math.pi * i / segments
                rr = r * (0.965 + 0.035 * math.cos(lobes * a))
                verts.append((rr * math.cos(a), y, rr * math.sin(a)))
    faces = []
    for i in range(segments):
        j = (i + 1) % segments
        # front / back annular faces
        faces.append((i, j, segments + j, segments + i))
        faces.append((2 * segments + i, 3 * segments + i, 3 * segments + j, 2 * segments + j))
        # outer / inner walls
        faces.append((i, 2 * segments + i, 2 * segments + j, j))
        faces.append((segments + i, segments + j, 3 * segments + j, 3 * segments + i))
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bpy.data.meshes.remove(mesh)
    return _mesh_object(name, bm, collection, material, parent, location)


def _poly_curve(name, points, bevel_depth, material, collection, parent=None):
    curve = bpy.data.curves.new(name + "_Curve", type="CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = 1
    curve.bevel_depth = bevel_depth
    curve.bevel_resolution = 2
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for p, co in zip(spline.points, points):
        p.co = (co[0], co[1], co[2], 1.0)
    obj = bpy.data.objects.new(name, curve)
    _link(obj, collection)
    if parent is not None:
        obj.parent = parent
    curve.materials.append(material)
    return obj


def _iter_hierarchy(root):
    yield root
    for child in root.children:
        yield from _iter_hierarchy(child)


def _world_bounds(objects, depsgraph=None):
    depsgraph = depsgraph or bpy.context.evaluated_depsgraph_get()
    mins = Vector((float("inf"), float("inf"), float("inf")))
    maxs = Vector((-float("inf"), -float("inf"), -float("inf")))
    for obj in objects:
        for node in _iter_hierarchy(obj):
            eval_obj = node.evaluated_get(depsgraph)
            if eval_obj.type in {"MESH", "CURVE", "FONT", "SURFACE", "META"}:
                for corner in eval_obj.bound_box:
                    p = eval_obj.matrix_world @ Vector(corner)
                    for k in range(3):
                        mins[k] = min(mins[k], p[k])
                        maxs[k] = max(maxs[k], p[k])
    return mins, maxs


# ---------------------------------------------------------------------------
# color / material / shader-control helpers
# ---------------------------------------------------------------------------

def _srgb(hex_color):
    h = hex_color.lstrip("#")
    vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals) + (1.0,)


def _set_input(node, name, value):
    try:
        node.inputs[name].default_value = value
    except Exception:
        pass


def _noise_surface(mat, scale, detail, roughness_range, bump_strength,
                  bump_distance, color_ramp=None, coordinate="Object"):
    """Attach compact procedural micro-surface detail to a Principled material."""
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = float(scale)
    noise.inputs["Detail"].default_value = float(detail)
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(tex.outputs[coordinate], noise.inputs["Vector"])

    remap = nt.nodes.new("ShaderNodeMapRange")
    remap.inputs["From Min"].default_value = 0.0
    remap.inputs["From Max"].default_value = 1.0
    remap.inputs["To Min"].default_value = float(roughness_range[0])
    remap.inputs["To Max"].default_value = float(roughness_range[1])
    nt.links.new(noise.outputs["Fac"], remap.inputs["Value"])
    nt.links.new(remap.outputs["Result"], bsdf.inputs["Roughness"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = float(bump_strength)
    bump.inputs["Distance"].default_value = float(bump_distance)
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    if color_ramp is not None:
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.22
        ramp.color_ramp.elements[0].color = _srgb(color_ramp[0])
        ramp.color_ramp.elements[1].position = 0.80
        ramp.color_ramp.elements[1].color = _srgb(color_ramp[1])
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return noise


def _material(name, color, metallic=0.0, roughness=0.4, emission=None,
              emission_strength=0.0, alpha=1.0, transmission=0.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    _set_input(bsdf, "Base Color", _srgb(color))
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Roughness", roughness)
    _set_input(bsdf, "Alpha", alpha)
    _set_input(bsdf, "Transmission Weight", transmission)
    _set_input(bsdf, "Coat Weight", coat)
    _set_input(bsdf, "Coat Roughness", max(0.08, roughness * 0.55))
    if emission is not None:
        _set_input(bsdf, "Emission Color", _srgb(emission))
        _set_input(bsdf, "Emission Strength", emission_strength)
    mat.diffuse_color = _srrgb_safe(color, alpha)
    return mat


def _srrgb_safe(color, alpha):
    try:
        c = _srgb(color)
        return (c[0], c[1], c[2], alpha)
    except Exception:
        return (0.5, 0.5, 0.5, alpha)


def _value_node(nt, name, default, minimum=0.0, maximum=1.0):
    node = nt.nodes.new("ShaderNodeValue")
    node.name = name
    node.label = name
    node.outputs[0].default_value = float(default)
    return node


def _control_group(name, value_name, default):
    group = bpy.data.node_groups.new(name, "ShaderNodeTree")
    out = group.nodes.new("NodeGroupOutput")
    val = _value_node(group, value_name, default)
    group.interface.new_socket(name="Value", in_out="OUTPUT", socket_type="NodeSocketFloat")
    group.links.new(val.outputs[0], out.inputs[0])
    return group, val


def _group_node(nt, group):
    node = nt.nodes.new("ShaderNodeGroup")
    node.node_tree = group
    node.name = "CTRL_" + group.name
    node.label = group.name
    return node, node.outputs[0]


def _dynamic_material(name, color, group, metallic=0.0, roughness=0.35,
                      emission_strength=0.0, alpha=True, transmission=0.0,
                      object_color=False, emission_color=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    ctrl, ctrl_out = _group_node(nt, group)
    if object_color:
        info = nt.nodes.new("ShaderNodeObjectInfo")
        nt.links.new(info.outputs["Color"], bsdf.inputs["Base Color"])
        if emission_strength > 0.0:
            nt.links.new(info.outputs["Color"], bsdf.inputs["Emission Color"])
    else:
        _set_input(bsdf, "Base Color", _srgb(color))
        if emission_strength > 0.0:
            _set_input(bsdf, "Emission Color", _srgb(emission_color or color))
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Roughness", roughness)
    _set_input(bsdf, "Transmission Weight", transmission)
    _set_input(bsdf, "Emission Strength", emission_strength)
    if alpha:
        nt.links.new(ctrl_out, bsdf.inputs["Alpha"])
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "DITHERED"
        mat.use_transparent_shadow = True
    mat.diffuse_color = _srrgb_safe(color, 1.0)
    return mat


def _emission_material(name, color, strength):
    return _material(name, color, metallic=0.0, roughness=0.28,
                     emission=color, emission_strength=strength)


# ---------------------------------------------------------------------------
# fonts / text. PIL 路径生成打包图像；无 PIL 路径生成真正 3D 字体网格.
# ---------------------------------------------------------------------------

def _font_candidates(style):
    if style == "display":
        return [
            "/System/Library/Fonts/Supplemental/SnellRoundhand.ttc",
            "/System/Library/Fonts/Supplemental/Georgia Italic.ttf",
            "/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf",
        ]
    if style == "serif":
        return [
            "/System/Library/Fonts/Supplemental/Georgia.ttf",
            "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
        ]
    return [
        "/System/Library/Fonts/Avenir Next.ttc",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]


def _get_font(style):
    if style in _FONT_CACHE:
        return _FONT_CACHE[style]
    font = None
    for path in _font_candidates(style):
        if not os.path.exists(path):
            continue
        try:
            font = bpy.data.fonts.load(path)
            try:
                font.pack()
            except Exception:
                pass
            break
        except Exception:
            continue
    if font is None:
        font = bpy.data.fonts.get("Bfont") or bpy.data.fonts.load("<builtin>")
    _FONT_CACHE[style] = font
    return font


def _pil_image_from_text(name, text, color, font_path, font_px, canvas_px, glow=True):
    from PIL import Image, ImageDraw, ImageFont, ImageFilter

    cw, ch = canvas_px
    image = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(font_path, font_px) if font_path else ImageFont.load_default()
    lines = text.split("\n")
    line_h = int(font_px * 1.18)
    total_h = line_h * len(lines)
    y0 = (ch - total_h) // 2
    rgba = tuple(int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    for idx, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font, stroke_width=0)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x = (cw - tw) // 2 - bbox[0]
        y = y0 + idx * line_h + (line_h - th) // 2 - bbox[1]
        draw.text((x, y), line, font=font, fill=rgba + (255,))
    if glow:
        alpha = image.getchannel("A")
        glow_img = Image.new("RGBA", image.size, rgba + (0,))
        glow_img.putalpha(alpha.filter(ImageFilter.GaussianBlur(max(2, font_px // 18))))
        glow_img.alpha_composite(image)
        image = glow_img
    return image


def _packed_pil_text(name, text, color, style, font_px, canvas_px, target_width):
    font_path = next((p for p in _font_candidates(style) if os.path.exists(p)), None)
    pil = _pil_image_from_text(name, text, color, font_path, font_px, canvas_px, glow=True)
    cw, ch = pil.size
    img = bpy.data.images.new(name, width=cw, height=ch, alpha=True)
    img.colorspace_settings.name = "sRGB"
    if _np is not None:
        arr = _np.asarray(pil, dtype=_np.float32)[:, :, :4] / 255.0
        img.pixels.foreach_set(arr[::-1, :, :].reshape(-1))
    else:
        vals = array("f")
        for px in reversed(list(pil.getdata())):
            vals.extend((px[0] / 255.0, px[1] / 255.0, px[2] / 255.0, px[3] / 255.0))
        img.pixels.foreach_set(vals)
    img.update()
    img.pack()
    img.filepath = ""
    return img, target_width * ch / cw


def _image_text_material(name, image, emission_strength=1.5, metallic=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.interpolation = "Linear"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    _set_input(bsdf, "Emission Strength", emission_strength)
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Roughness", 0.3)
    if hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    return mat


def _add_text(name, body, size, location, rotation, material, collection,
              parent=None, style="sans", target_width=None, extrude=0.0005,
              bevel=0.00012, force_3d=False, pil_color="#FFF3CF",
              pil_font_px=150, pil_canvas=(1024, 256)):
    """返回文字对象。PIL 存在时优先打包贴图，否则真正 3D FONT。"""
    if _HAS_PIL and not force_3d:
        img, height = _packed_pil_text(
            "TEX_" + name, body, pil_color, style, pil_font_px, pil_canvas,
            target_width if target_width is not None else size * 6.0,
        )
        mat = _image_text_material("MAT_" + name + "_Image", img, emission_strength=1.8)
        return _plane(name, target_width if target_width is not None else size * 6.0,
                      height, location, rotation, mat, collection, parent)

    curve = bpy.data.curves.new(name + "_Font", type="FONT")
    curve.body = body
    curve.font = _get_font(style)
    curve.size = float(size)
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.space_character = 1.0
    curve.extrude = float(extrude)
    curve.bevel_depth = float(bevel)
    curve.bevel_resolution = 2
    curve.resolution_u = 8
    obj = bpy.data.objects.new(name, curve)
    _link(obj, collection)
    if parent is not None:
        obj.parent = parent
    bpy.context.view_layer.update()
    if target_width is not None and obj.dimensions.x > 1e-8:
        obj.scale.x = min(1.0, float(target_width) / obj.dimensions.x)
    obj.location = location
    obj.rotation_euler = rotation
    curve.materials.append(material)
    return obj


# ---------------------------------------------------------------------------
# materials + shared shader controls
# ---------------------------------------------------------------------------

def _make_materials():
    mats = {}
    mats["walnut"] = _material("MAT_DarkWalnutMetal", "#281811", 0.32, 0.34, coat=0.25)
    mats["rock"] = _material("MAT_BasaltMetal", "#171E29", 0.72, 0.3)
    mats["titanium"] = _material("MAT_BrushedTitanium", "#66758B", 0.88, 0.24)
    mats["dark"] = _material("MAT_DeepNavy", "#08111F", 0.45, 0.3)
    mats["recess"] = _material("MAT_EmptySlotRecess", "#030509", 0.15, 0.5)
    mats["socket_bronze"] = _material("MAT_SocketDarkBronze", "#4B3523", 0.86, 0.29, coat=0.18)
    mats["socket_edge"] = _material("MAT_SocketAntiqueGold", "#9C7435", 0.92, 0.24,
                                      emission="#D8A84E", emission_strength=0.12)
    mats["measure"] = _emission_material("MAT_HeightMeasure", "#77E7FF", 1.8)
    mats["measure_gold"] = _emission_material("MAT_HeightMeasureGold", "#FFD66B", 1.6)
    mats["velvet"] = _material("MAT_ChristmasVelvet", "#8C0B18", 0.0, 0.60,
                                  emission="#C8222B", emission_strength=0.05, coat=0.0)
    velvet_bsdf = mats["velvet"].node_tree.nodes.get("Principled BSDF")
    velvet_bsdf.inputs["Sheen Weight"].default_value = 0.04
    velvet_bsdf.inputs["Specular IOR Level"].default_value = 0.12
    mats["velvet"]["design_color_hex"] = "#C8222B"
    mats["ribbon_gold"] = _material("MAT_ChampagneSilk", "#D9A94B", 0.72, 0.27, coat=0.3)
    mats["gold_foil"] = _material("MAT_GoldFoil", "#F5B81A", 0.9, 0.22,
                                  emission="#FFD56A", emission_strength=0.35)
    mats["white"] = _material("MAT_WhiteLacquer", "#FFFDF4", 0.05, 0.2,
                              emission="#FFFFFF", emission_strength=0.18, coat=0.5)
    mats["snow"] = _material("MAT_SnowFrost", "#EAF6FF", 0.0, 0.68)
    mats["wood"] = _material("MAT_TreeTrunk", "#5A321D", 0.0, 0.62)
    mats["pine"] = _material("MAT_PineNeedles", "#0D5B43", 0.0, 0.58)
    mats["pine_light"] = _material("MAT_PineNeedlesLight", "#17795A", 0.0, 0.52)
    mats["orn_red"] = _material("MAT_OrnamentRed", "#D52635", 0.55, 0.2, coat=0.5)
    mats["orn_green"] = _material("MAT_OrnamentGreen", "#13B979", 0.5, 0.2, coat=0.5)
    mats["orn_gold"] = _material("MAT_OrnamentGold", "#F5B81A", 0.8, 0.18, coat=0.4)

    # Hero-tree couture materials: bark, three needle depths, velvet, snow and
    # four lacquer / pearl ornament finishes.  These are deliberately separate
    # from the workshop materials so the frozen stage palette stays untouched.
    mats["hero_bark"] = _material("MAT_HeroTreeBark", "#4A2917", 0.0, 0.78)
    _noise_surface(
        mats["hero_bark"], 7.0, 5.0, (0.66, 0.92), 0.42, 0.0016,
        color_ramp=("#180B06", "#714323"),
    )
    mats["hero_core"] = _material("MAT_HeroTreeShadowCore", "#031A12", 0.0, 0.94)
    mats["hero_bough_deep"] = _material("MAT_HeroTreeNeedlesDeep", "#093827", 0.0, 0.72)
    mats["hero_bough_mid"] = _material("MAT_HeroTreeNeedlesMid", "#12593B", 0.0, 0.62)
    mats["hero_bough_tip"] = _material("MAT_HeroTreeNeedlesTip", "#1F7A4F", 0.0, 0.54)
    _noise_surface(mats["hero_bough_deep"], 74.0, 2.0, (0.62, 0.82), 0.12, 0.00022)
    _noise_surface(mats["hero_bough_mid"], 82.0, 2.0, (0.52, 0.74), 0.16, 0.00026)
    _noise_surface(mats["hero_bough_tip"], 96.0, 3.0, (0.43, 0.66), 0.22, 0.00032)
    for key in ("hero_bough_deep", "hero_bough_mid", "hero_bough_tip"):
        bough_bsdf = mats[key].node_tree.nodes.get("Principled BSDF")
        _set_input(bough_bsdf, "Specular IOR Level", 0.16)
        _set_input(bough_bsdf, "Sheen Weight", 0.03)
        _set_input(bough_bsdf, "Sheen Roughness", 0.78)
    mats["hero_velvet"] = _material("MAT_HeroTreeVelvet", "#790814", 0.0, 0.56)
    hero_velvet_bsdf = mats["hero_velvet"].node_tree.nodes.get("Principled BSDF")
    _set_input(hero_velvet_bsdf, "Sheen Weight", 0.62)
    _set_input(hero_velvet_bsdf, "Sheen Roughness", 0.42)
    _noise_surface(mats["hero_velvet"], 210.0, 2.0, (0.46, 0.68), 0.10, 0.00018)
    mats["hero_snow"] = _material("MAT_HeroTreeSnowDust", "#EAF6FF", 0.02, 0.72)
    _noise_surface(mats["hero_snow"], 135.0, 3.0, (0.52, 0.86), 0.16, 0.00028)
    mats["hero_champagne"] = _material("MAT_HeroTreeChampagne", "#D9B66D", 0.86, 0.24, coat=0.32)
    _set_input(mats["hero_champagne"].node_tree.nodes.get("Principled BSDF"), "Anisotropic", 0.62)
    _noise_surface(mats["hero_champagne"], 165.0, 2.0, (0.17, 0.34), 0.05, 0.00008)
    mats["hero_orn_ruby"] = _material("MAT_HeroTreeOrnamentRuby", "#A90B25", 0.38, 0.12, coat=0.82)
    mats["hero_orn_gold"] = _material("MAT_HeroTreeOrnamentChampagne", "#D8B56A", 0.74, 0.30, coat=0.42)
    mats["hero_orn_pearl"] = _material("MAT_HeroTreeOrnamentPearl", "#FFF1D2", 0.20, 0.19, coat=0.64)
    mats["hero_orn_emerald"] = _material("MAT_HeroTreeOrnamentEmerald", "#046B46", 0.46, 0.10, coat=0.86)
    _noise_surface(mats["hero_orn_gold"], 190.0, 2.0, (0.24, 0.38), 0.035, 0.00005)
    _noise_surface(mats["hero_orn_pearl"], 240.0, 2.0, (0.14, 0.24), 0.025, 0.00004)
    mats["glass"] = _material("MAT_MeterGlass", "#16324E", 0.05, 0.08,
                              alpha=0.32, transmission=0.55, coat=0.4)
    mats["board"] = _material("MAT_PreviewBoard", "#0A1830", 0.28, 0.4)
    mats["board_edge"] = _material("MAT_PreviewGoldEdge", "#9C7435", 0.8, 0.26,
                                   emission="#E7B75B", emission_strength=0.18)
    mats["bench"] = _material("MAT_PreviewBench", "#4A2B1B", 0.12, 0.38)
    mats["label"] = _emission_material("MAT_PreviewLabel", "#FFE6AC", 2.2)
    mats["label_blue"] = _emission_material("MAT_PreviewLabelBlue", "#9FDFFF", 2.0)
    mats["label_red"] = _emission_material("MAT_PreviewLabelRed", "#FF5364", 2.4)
    mats["label_green"] = _emission_material("MAT_PreviewLabelGreen", "#39F3AD", 2.4)

    # Exactly two Value nodes drive the complete 10-segment LED material.
    meter = bpy.data.materials.new("MAT_TokenMeter_LED")
    meter.use_nodes = True
    nt = meter.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    fill = _value_node(nt, "meter_fill", 0.08)
    hue = _value_node(nt, "meter_hue", 0.0)
    tex = nt.nodes.new("ShaderNodeTexCoord")
    tex.object = None  # assigned after LED space empty is created
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tex.outputs["Object"], sep.inputs[0])
    map_range = nt.nodes.new("ShaderNodeMapRange")
    map_range.inputs["From Min"].default_value = -0.040
    map_range.inputs["From Max"].default_value = 0.096
    map_range.inputs["To Min"].default_value = 0.0
    map_range.inputs["To Max"].default_value = 10.0
    nt.links.new(sep.outputs["X"], map_range.inputs["Value"])
    floor = nt.nodes.new("ShaderNodeMath")
    floor.operation = "FLOOR"
    nt.links.new(map_range.outputs["Result"], floor.inputs[0])
    div = nt.nodes.new("ShaderNodeMath")
    div.operation = "DIVIDE"
    div.inputs[1].default_value = 10.0
    nt.links.new(floor.outputs[0], div.inputs[0])
    greater = nt.nodes.new("ShaderNodeMath")
    greater.operation = "GREATER_THAN"
    nt.links.new(fill.outputs[0], greater.inputs[0])
    nt.links.new(div.outputs[0], greater.inputs[1])
    hue_mix = nt.nodes.new("ShaderNodeMixRGB")
    hue_mix.blend_type = "MIX"
    hue_mix.inputs[0].default_value = 0.0
    hue_mix.inputs[1].default_value = _srgb("#FF2E3B")
    hue_mix.inputs[2].default_value = _srgb("#10E898")
    nt.links.new(hue.outputs[0], hue_mix.inputs[0])
    lit_base = nt.nodes.new("ShaderNodeMixRGB")
    lit_base.inputs[0].default_value = 0.0
    lit_base.inputs[1].default_value = _srgb("#140A0E")
    nt.links.new(greater.outputs[0], lit_base.inputs[0])
    nt.links.new(hue_mix.outputs[0], lit_base.inputs[2])
    strength = nt.nodes.new("ShaderNodeMath")
    strength.operation = "MULTIPLY"
    strength.inputs[1].default_value = 3.2
    nt.links.new(greater.outputs[0], strength.inputs[0])
    nt.links.new(lit_base.outputs[0], bsdf.inputs["Base Color"])
    nt.links.new(hue_mix.outputs[0], bsdf.inputs["Emission Color"])
    nt.links.new(strength.outputs[0], bsdf.inputs["Emission Strength"])
    _set_input(bsdf, "Roughness", 0.22)
    _set_input(bsdf, "Metallic", 0.15)
    mats["meter_led"] = meter
    mats["meter_tex"] = tex

    # Physical arcade-button cap: one Value smoothly blends warning red to emerald.
    button = bpy.data.materials.new("MAT_ResetButtonCap")
    button.use_nodes = True
    nt = button.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    button_hue = _value_node(nt, "button_hue", 0.0)
    button_mix = nt.nodes.new("ShaderNodeMixRGB")
    button_mix.blend_type = "MIX"
    button_mix.inputs[1].default_value = _srgb("#E51D32")
    button_mix.inputs[2].default_value = _srgb("#10E898")
    nt.links.new(button_hue.outputs[0], button_mix.inputs[0])
    nt.links.new(button_mix.outputs[0], bsdf.inputs["Base Color"])
    nt.links.new(button_mix.outputs[0], bsdf.inputs["Emission Color"])
    button_strength = nt.nodes.new("ShaderNodeMath")
    button_strength.operation = "MULTIPLY_ADD"
    button_strength.inputs[1].default_value = 2.2
    button_strength.inputs[2].default_value = 2.0
    nt.links.new(button_hue.outputs[0], button_strength.inputs[0])
    nt.links.new(button_strength.outputs[0], bsdf.inputs["Emission Strength"])
    _set_input(bsdf, "Metallic", 0.18)
    _set_input(bsdf, "Roughness", 0.17)
    _set_input(bsdf, "Coat Weight", 0.72)
    _set_input(bsdf, "Coat Roughness", 0.10)
    button.diffuse_color = _srgb("#E51D32")
    mats["button_cap"] = button

    # Single shared Value node per animated subsystem, housed in a node group so
    # every related material fades in perfect sync without Python drivers.
    ribbon_group, ribbon_alpha = _control_group("CTRL_ResetRibbon", "ribbon_alpha", 0.0)
    cube_group, cube_alpha = _control_group("CTRL_Step5Cube", "cube_alpha", 0.0)
    tree_group, tree_power = _control_group("CTRL_HeroTree", "tree_power", 0.72)
    title_group, title_alpha = _control_group("CTRL_TitleReveal", "title_alpha", 0.0)
    crown_group, crown_alpha = _control_group("CTRL_TreeCrown", "crown_alpha", 0.0)

    mats["ribbon"] = _dynamic_material(
        "MAT_ResetRibbon", "#10E898", ribbon_group, metallic=0.38, roughness=0.24,
        emission_strength=1.2, object_color=True,
    )
    mats["cube_crystal"] = _dynamic_material(
        "MAT_Step5Crystal", "#0B3FAA", cube_group, metallic=0.04, roughness=0.06,
        emission_strength=0.35, alpha=True, transmission=0.58, emission_color="#2D8CFF",
    )
    crystal_nt = mats["cube_crystal"].node_tree
    crystal_ctrl = crystal_nt.nodes["CTRL_CTRL_Step5Cube"]
    crystal_alpha = crystal_nt.nodes.new("ShaderNodeMath")
    crystal_alpha.operation = "MULTIPLY"
    crystal_alpha.inputs[1].default_value = 0.42
    crystal_nt.links.new(crystal_ctrl.outputs[0], crystal_alpha.inputs[0])
    crystal_nt.links.new(crystal_alpha.outputs[0],
                         crystal_nt.nodes["Principled BSDF"].inputs["Alpha"])
    mats["cube_gold"] = _dynamic_material(
        "MAT_Step5GoldFrame", "#F5B81A", cube_group, metallic=0.92, roughness=0.2,
        emission_strength=1.1,
    )
    mats["cube_text"] = _dynamic_material(
        "MAT_Step5HoloText", "#BFEFFF", cube_group, metallic=0.2, roughness=0.2,
        emission_strength=2.2, object_color=True,
    )
    mats["cube_stair"] = _dynamic_material(
        "MAT_Step5Stair", "#FFC94A", cube_group, metallic=0.85, roughness=0.18,
        emission_strength=4.0,
    )
    mats["cube_ring"] = _dynamic_material(
        "MAT_Step5OrbitRing", "#F5B81A", cube_group, metallic=0.95, roughness=0.16,
        emission_strength=2.6,
    )
    mats["title_gold"] = _dynamic_material(
        "MAT_TitleGold", "#F5B81A", title_group, metallic=0.9, roughness=0.22,
        emission_strength=0.75, object_color=True,
    )
    mats["title_sub"] = _dynamic_material(
        "MAT_TitleSubtitle", "#FFF0C7", title_group, metallic=0.25, roughness=0.25,
        emission_strength=2.2, object_color=True,
    )
    mats["title_star"] = _dynamic_material(
        "MAT_TitleStar", "#FFD66B", title_group, metallic=0.72, roughness=0.18,
        emission_strength=3.2, object_color=True,
    )
    mats["crown_gold"] = _dynamic_material(
        "MAT_TreeCrownGold", "#F5B81A", crown_group, metallic=0.90, roughness=0.16,
        emission_strength=2.4, object_color=True,
    )
    mats["crown_ray"] = _dynamic_material(
        "MAT_TreeCrownRay", "#FFD35C", crown_group, metallic=0.70, roughness=0.14,
        emission_strength=4.2, object_color=True,
    )
    for key in ("crown_gold", "crown_ray"):
        nt = mats[key].node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        ctrl = nt.nodes["CTRL_CTRL_TreeCrown"]
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = 4.0 if key == "crown_ray" else 2.8
        nt.links.new(ctrl.outputs[0], mul.inputs[0])
        nt.links.new(mul.outputs[0], bsdf.inputs["Emission Strength"])
    mats["tree_light"] = {}
    for key, color in (("gold", "#FFE28F"), ("amber", "#FFB347"),
                       ("red", "#FF334D"), ("green", "#35F0A4")):
        mat = _dynamic_material(
            "MAT_TreeLight_" + key, color, tree_group, metallic=0.0, roughness=0.16,
            emission_strength=0.0, object_color=True,
        )
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        info = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeObjectInfo"), None)
        if info is not None:
            nt.links.new(info.outputs["Color"], bsdf.inputs["Emission Color"])
        _set_input(bsdf, "Coat Weight", 0.56)
        _set_input(bsdf, "Coat Roughness", 0.07)
        _set_input(bsdf, "Transmission Weight", 0.06)
        ctrl = nt.nodes["CTRL_CTRL_HeroTree"]
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = 5.0
        nt.links.new(ctrl.outputs[0], mul.inputs[0])
        nt.links.new(mul.outputs[0], bsdf.inputs["Emission Strength"])
        mat.diffuse_color = _srgb(color)
        mats["tree_light"][key] = mat
    mats["tree_star"] = _dynamic_material(
        "MAT_TreeTopStar", "#FFD35C", tree_group, metallic=0.82, roughness=0.18,
        emission_strength=0.0, object_color=True,
    )
    nt = mats["tree_star"].node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    ctrl = nt.nodes["CTRL_CTRL_HeroTree"]
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY_ADD"
    mul.inputs[1].default_value = 7.0
    mul.inputs[2].default_value = 0.8
    nt.links.new(ctrl.outputs[0], mul.inputs[0])
    nt.links.new(mul.outputs[0], bsdf.inputs["Emission Strength"])

    mats["gold_check"] = _material("MAT_GoldCheckSatin", "#F5B81A", 1.0, 0.23, coat=0.28)
    nt = mats["gold_check"].node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Anisotropic"].default_value = 0.55
    gold_glow = _value_node(nt, "gold_glow", 0.25)
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = 0.72
    nt.links.new(gold_glow.outputs[0], mul.inputs[0])
    add = nt.nodes.new("ShaderNodeMath")
    add.operation = "ADD"
    add.inputs[1].default_value = 0.06
    nt.links.new(mul.outputs[0], add.inputs[0])
    _set_input(bsdf, "Emission Color", _srgb("#F5B81A"))
    nt.links.new(add.outputs[0], bsdf.inputs["Emission Strength"])

    mats["box_inner"] = _material("MAT_BoxInnerGlow", "#2D7FFF", 0.05, 0.25,
                                  emission="#FFD978", emission_strength=0.2)
    nt = mats["box_inner"].node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    box_inner_glow = _value_node(nt, "box_inner_glow", 0.15)
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY_ADD"
    mul.inputs[1].default_value = 5.0
    mul.inputs[2].default_value = 0.05
    nt.links.new(box_inner_glow.outputs[0], mul.inputs[0])
    nt.links.new(mul.outputs[0], bsdf.inputs["Emission Strength"])

    controls = {
        "ribbon_group": ribbon_group,
        "cube_group": cube_group,
        "tree_group": tree_group,
        "title_group": title_group,
        "crown_group": crown_group,
    }
    nodes = {
        "meter_fill": fill,
        "meter_hue": hue,
        "button_hue": button_hue,
        "box_inner_glow": box_inner_glow,
        "gold_glow": gold_glow,
        "ribbon_alpha": ribbon_alpha,
        "crown_alpha": crown_alpha,
        "cube_alpha": cube_alpha,
        "tree_power": tree_power,
        "title_alpha": title_alpha,
    }
    return mats, controls, nodes


# ---------------------------------------------------------------------------
# prop builders
# ---------------------------------------------------------------------------

def _build_nameplate(collection, mats):
    spec = PROPS["nameplate"]
    root = _beveled_box(
        spec["name"], spec["size"], (0.0, 0.0, 0.0), mats["walnut"], collection,
        bevel=0.005, segments=4, origin_bottom=True,
    )
    root.location = spec["pos"]
    root.rotation_euler.z = spec["rot_z"]

    # Dark basalt top insert + fine gold pinstripe.
    _plain_box("Nameplate_BasaltInset", (0.190, 0.032, 0.003),
               (0.0, -0.002, 0.065), mats["rock"], collection, root)
    _plain_box("Nameplate_GoldPinstripe", (0.194, 0.0012, 0.0014),
               (0.0, -0.0205, 0.066), mats["gold_foil"], collection, root)
    _add_text(
        "Nameplate_AtStepFun", spec["text"], 0.020, (-0.027, -0.0238, 0.040),
        (math.pi / 2.0, 0.0, 0.0), mats["gold_foil"], collection, root,
        style="sans", target_width=0.126, extrude=0.0007, bevel=0.00016,
        pil_color="#FFD56A", pil_font_px=150, pil_canvas=(1024, 256),
    )
    # The joke: a deeply recessed, perfectly empty eight-lobed check slot.
    _scalloped_ring("Nameplate_EmptyBadgeRim", 0.0215, 0.0167, 0.0022, 8,
                    (0.073, -0.0237, 0.040), mats["gold_foil"], collection, root)
    _scalloped_ring("Nameplate_EmptyBadgeSlot", 0.0166, 0.0001, 0.0012, 8,
                    (0.073, -0.0232, 0.040), mats["recess"], collection, root)
    for x in (-0.091, 0.091):
        _icosphere("Nameplate_Rivet", 0.0018, (x, -0.0234, 0.056),
                   mats["gold_foil"], collection, root, subdivisions=1)
    return root


def _build_token_meter(collection, mats):
    spec = PROPS["token_meter"]
    root = _empty(spec["name"], collection, spec["pos"])
    root.rotation_euler.z = spec["rot_z"]

    # The full 0.240 m titanium shell keeps its frozen bounding dimensions,
    # but its left end has a real circular bay for the physical RESET button.
    shell = _beveled_box("TokenMeter_TitaniumShell", spec["size"], (0.0, 0.0, 0.0),
                         mats["titanium"], collection, root, bevel=0.006, segments=4,
                         origin_bottom=True)
    bpy.context.view_layer.update()
    button_local = root.matrix_world.inverted() @ Vector(spec["button_world_pos"])
    cutter = _cylinder("TokenMeter_ButtonBayCutter", 0.0365, 0.080,
                       (button_local.x, button_local.y, 0.024),
                       mats["recess"], collection, root, vertices=48)
    bpy.context.view_layer.update()
    boolean = shell.modifiers.new("Integrated_RESET_Bay", "BOOLEAN")
    boolean.operation = "DIFFERENCE"
    boolean.object = cutter
    bpy.context.view_layer.objects.active = shell
    bpy.ops.object.modifier_apply(modifier=boolean.name)
    bpy.data.objects.remove(cutter, do_unlink=True)

    _beveled_box("TokenMeter_Glass", (0.142, 0.0018, 0.026),
                 (0.028, -0.0350, 0.026), mats["glass"], collection, root,
                 bevel=0.0025, segments=3)
    _add_text(
        "TokenMeter_STEPPLAN", spec["label"], 0.0095, (0.028, -0.0361, 0.0105),
        (math.pi / 2.0, 0.0, 0.0), mats["white"], collection, root,
        style="sans", target_width=0.082, extrude=0.00035, bevel=0.00008,
        pil_color="#DCEBFF", pil_font_px=120, pil_canvas=(512, 128),
    )
    led_space = _empty("TokenMeter_LEDSpace", collection, (0.0, 0.0, 0.0), root)
    mats["meter_tex"].object = led_space
    for i in range(10):
        x = -0.0345 + i * 0.0140
        _beveled_box(
            "TokenMeter_LED_%02d" % (i + 1), (0.0110, 0.0016, 0.0090),
            (x, -0.0348, 0.0320), mats["meter_led"], collection, root,
            bevel=0.0012, segments=3,
        )
    _polygon_xz_prism(
        "TokenMeter_ChargeGlyph",
        [(0.108, 0.036), (0.102, 0.030), (0.107, 0.030), (0.104, 0.024),
         (0.113, 0.033), (0.108, 0.033)],
        0.0008, (0.0, -0.0360, 0.0), mats["white"], collection, root, bevel=0.0002,
    )

    # Independent, bench-fixed arcade-button base.
    button_base = _empty(spec["button_base_name"], collection,
                         (spec["button_world_pos"][0], spec["button_world_pos"][1], BENCH_Z))
    _lathe(
        "ResetButton_BaseShell",
        [(0.028, 0.0), (0.032, 0.0015), (0.032, 0.0085), (0.029, 0.011)],
        (0.0, 0.0, 0.0), mats["titanium"], collection, button_base, segments=48,
    )
    _cylinder("ResetButton_DarkWell", 0.026, 0.003, (0.0, 0.0, 0.011),
              mats["recess"], collection, button_base, vertices=48)
    _torus("ResetButton_ChromeCollar", 0.0265, 0.0018, (0.0, 0.0, 0.013),
           mats["gold_foil"], collection, button_base, major_segments=48, minor_segments=8)
    _cylinder("ResetButton_Stem", 0.0085, 0.017, (0.0, 0.0, 0.020),
              mats["dark"], collection, button_base, vertices=24)

    # Cap origin is exactly the frozen top-face centre; geometry hangs below it.
    button_cap = _empty(spec["button_cap_name"], collection, spec["button_world_pos"])
    cap = _lathe(
        "ResetButton_RedDome",
        [(0.019, 0.0), (0.022, -0.0018), (0.024, -0.0055),
         (0.024, -0.0140), (0.020, -0.019)],
        (0.0, 0.0, 0.0), mats["button_cap"], collection, button_cap, segments=64,
    )
    cap.color = _srgb("#E51D32")
    _add_text(
        "ResetButton_RESETRelief", "RESET", 0.0088, (0.0, 0.0, 0.0009),
        (0.0, 0.0, 0.0), mats["white"], collection, button_cap,
        style="sans", target_width=0.037, extrude=0.00055, bevel=0.00012,
        force_3d=True,
    )
    return root, button_base, button_cap


def _build_gift_box(collection, mats):
    spec = PROPS["gift_box"]
    w = d = 0.220
    h = spec["body_h"]
    wall = 0.010
    root = _empty(spec["name"], collection, spec["pos"])

    # Five real solids form an open cavity; no fake textured opening.
    _beveled_box("GiftBox_Bottom", (w, d, wall), (0.0, 0.0, wall * 0.5),
                 mats["velvet"], collection, root, bevel=0.0015, segments=2)
    wall_h = h - wall
    for name, size, loc in (
        ("GiftBox_FrontWall", (w, wall, wall_h), (0.0, -(d - wall) * 0.5, wall + wall_h * 0.5)),
        ("GiftBox_BackWall", (w, wall, wall_h), (0.0, (d - wall) * 0.5, wall + wall_h * 0.5)),
        ("GiftBox_LeftWall", (wall, d - 2 * wall, wall_h), (-(w - wall) * 0.5, 0.0, wall + wall_h * 0.5)),
        ("GiftBox_RightWall", (wall, d - 2 * wall, wall_h), ((w - wall) * 0.5, 0.0, wall + wall_h * 0.5)),
    ):
        _beveled_box(name, size, loc, mats["velvet"], collection, root,
                     bevel=0.0014, segments=2)

    # Cross-wrapped 24K champagne ribbons.
    _plain_box("GiftBox_RibbonFront", (0.028, 0.0016, h), (0.0, -d * 0.5 - 0.0008, h * 0.5),
               mats["ribbon_gold"], collection, root)
    _plain_box("GiftBox_RibbonBack", (0.028, 0.0016, h), (0.0, d * 0.5 + 0.0008, h * 0.5),
               mats["ribbon_gold"], collection, root)
    _plain_box("GiftBox_RibbonLeft", (0.0016, 0.028, h), (-w * 0.5 - 0.0008, 0.0, h * 0.5),
               mats["ribbon_gold"], collection, root)
    _plain_box("GiftBox_RibbonRight", (0.0016, 0.028, h), (w * 0.5 + 0.0008, 0.0, h * 0.5),
               mats["ribbon_gold"], collection, root)
    for z in (0.0012, h - 0.0012):
        _plain_box("GiftBox_RibbonTopX", (w, 0.028, 0.0016), (0.0, 0.0, z),
                   mats["ribbon_gold"], collection, root)
        _plain_box("GiftBox_RibbonTopY", (0.028, d, 0.0016), (0.0, 0.0, z),
                   mats["ribbon_gold"], collection, root)

    # Front gold-foil plaque.
    _beveled_box("GiftBox_Plaque", (0.142, 0.0022, 0.030), (0.0, -0.1120, 0.050),
                 mats["gold_foil"], collection, root, bevel=0.0022, segments=3)
    _add_text(
        "GiftBox_PlaqueText", spec["plaque_text"], 0.0102, (0.0, -0.1134, 0.050),
        (math.pi / 2.0, 0.0, 0.0), mats["velvet"], collection, root,
        style="sans", target_width=0.128, extrude=0.00045, bevel=0.0001,
        pil_color="#7B101B", pil_font_px=105, pil_canvas=(1024, 192), force_3d=True,
    )

    # Soft internal gold-blue light just above the floor.
    _plane("GiftBox_InnerGlow", 0.182, 0.182, (0.0, 0.0, wall + 0.0008),
           (0.0, 0.0, 0.0), mats["box_inner"], collection, root)

    # Independent lid; its origin is exactly the body/lid contact plane.
    lid = _empty(spec["lid_name"], collection, spec["lid_closed_pos"])
    _beveled_box("GiftLid_Cap", (0.228, 0.228, 0.015), (0.0, 0.0, 0.0075),
                 mats["velvet"], collection, lid, bevel=0.003, segments=3)
    _plain_box("GiftLid_GoldEdgeFront", (0.228, 0.0018, 0.0020), (0.0, -0.114, 0.0020),
               mats["ribbon_gold"], collection, lid)
    _plain_box("GiftLid_GoldEdgeBack", (0.228, 0.0018, 0.0020), (0.0, 0.114, 0.0020),
               mats["ribbon_gold"], collection, lid)
    _plain_box("GiftLid_GoldEdgeLeft", (0.0018, 0.228, 0.0020), (-0.114, 0.0, 0.0020),
               mats["ribbon_gold"], collection, lid)
    _plain_box("GiftLid_GoldEdgeRight", (0.0018, 0.228, 0.0020), (0.114, 0.0, 0.0020),
               mats["ribbon_gold"], collection, lid)
    _plain_box("GiftLid_RibbonX", (0.228, 0.028, 0.0018), (0.0, 0.0, 0.0152),
               mats["ribbon_gold"], collection, lid)
    _plain_box("GiftLid_RibbonY", (0.028, 0.228, 0.0018), (0.0, 0.0, 0.0154),
               mats["ribbon_gold"], collection, lid)

    bow = _empty(spec["bow_name"], collection, (0.0, 0.0, 0.0155), lid)
    for layer in range(2):
        for side in (-1.0, 1.0):
            loop = _torus(
                "GiftBow_Loop_%d_%s" % (layer + 1, "L" if side < 0 else "R"),
                0.030 - layer * 0.003, 0.0058 - layer * 0.0008,
                (side * (0.031 + layer * 0.002), 0.0, 0.031 + layer * 0.007),
                mats["ribbon_gold"], collection, bow,
            )
            loop.rotation_euler = (math.pi / 2.0, 0.0, side * (0.30 + layer * 0.08))
            loop.scale = (1.35, 0.78, 1.0)
    _icosphere("GiftBow_Knot", 0.0115, (0.0, -0.001, 0.035),
               mats["ribbon_gold"], collection, bow, subdivisions=2).scale = (1.15, 0.8, 0.9)
    _polygon_xz_prism(
        "GiftBow_TailL",
        [(-0.004, 0.006), (-0.018, -0.030), (-0.043, -0.039), (-0.031, -0.049),
         (-0.006, -0.036), (0.006, 0.004)],
        0.0022, (0.0, 0.001, 0.0), mats["ribbon_gold"], collection, bow, bevel=0.0008,
    )
    _polygon_xz_prism(
        "GiftBow_TailR",
        [(0.004, 0.006), (0.020, -0.027), (0.045, -0.034), (0.036, -0.047),
         (0.009, -0.038), (-0.006, 0.004)],
        0.0022, (0.0, -0.001, 0.0), mats["ribbon_gold"], collection, bow, bevel=0.0008,
    )
    return root, lid, bow


def _build_gold_check(collection, mats):
    spec = PROPS["gold_check"]
    radius = spec["diameter"] * 0.5
    body_half = 0.0102  # + proud white checks = exact total thickness 0.024
    root = _empty(spec["name"], collection, spec["fallen_pos"])
    root.rotation_euler = spec["fallen_rot"]
    segments = 128
    rings = [
        (-body_half, radius * 0.885),
        (-body_half + 0.0018, radius),
        (body_half - 0.0018, radius),
        (body_half, radius * 0.885),
    ]
    verts = []
    for y, r in rings:
        for i in range(segments):
            a = 2.0 * math.pi * i / segments
            rr = r * (0.895 + 0.105 * math.cos(8.0 * a))
            verts.append((rr * math.cos(a), y, rr * math.sin(a)))
    faces = []
    for ring in range(len(rings) - 1):
        for i in range(segments):
            j = (i + 1) % segments
            a = ring * segments + i
            b = ring * segments + j
            c = (ring + 1) * segments + j
            d = (ring + 1) * segments + i
            faces.append((a, b, c, d))
    front_center = len(verts)
    verts.append((0.0, -body_half, 0.0))
    back_center = len(verts)
    verts.append((0.0, body_half, 0.0))
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((front_center, j, i))
        faces.append((back_center, 3 * segments + i, 3 * segments + j))
    mesh = bpy.data.meshes.new("GoldCheck_EightPetal_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bpy.data.meshes.remove(mesh)
    _mesh_object("GoldCheck_EightPetalBody", bm, collection, mats["gold_check"], root)

    # Fine polished step-bevel highlights on both faces.
    _scalloped_ring("GoldCheck_FrontBevel", radius * 0.925, radius * 0.885, 0.0007, 8,
                    (0.0, -body_half - 0.0001, 0.0), mats["gold_foil"], collection, root)
    _scalloped_ring("GoldCheck_BackBevel", radius * 0.925, radius * 0.885, 0.0007, 8,
                    (0.0, body_half + 0.0001, 0.0), mats["gold_foil"], collection, root)

    check = [
        (-0.031, -0.004), (-0.015, -0.021), (0.031, 0.028), (0.040, 0.018),
        (-0.014, -0.037), (-0.039, -0.010),
    ]
    _polygon_xz_prism("GoldCheck_WhiteCheckFront", check, 0.0018,
                      (0.0, -0.0111, 0.0), mats["white"], collection, root, bevel=0.0012)
    _polygon_xz_prism("GoldCheck_WhiteCheckBack", [(-x, z) for x, z in check], 0.0018,
                      (0.0, 0.0111, 0.0), mats["white"], collection, root, bevel=0.0012)
    return root


def _build_reset_ribbon(collection, mats):
    spec = PROPS["reset_ribbon"]
    root = _empty(spec["name"], collection, spec["pos"])
    nx, nz = 40, 10
    half_w, half_h = spec["size"][0] * 0.5, spec["size"][2] * 0.5
    verts = []
    for back in (False, True):
        for iz in range(nz + 1):
            z = -half_h + 2.0 * half_h * iz / nz
            for ix in range(nx + 1):
                x = -half_w + 2.0 * half_w * ix / nx
                front_y = -0.009 + 0.006 * (1.0 - (x / half_w) ** 2)
                y = front_y + (0.012 if back else 0.0)
                verts.append((x, y, z))
    layer = (nx + 1) * (nz + 1)
    faces = []
    for iz in range(nz):
        for ix in range(nx):
            a = iz * (nx + 1) + ix
            b = a + 1
            c = a + nx + 2
            d = a + nx + 1
            faces.append((a, b, c, d))
            faces.append((layer + d, layer + c, layer + b, layer + a))
    for ix in range(nx):
        a = ix
        faces.append((layer + a, layer + a + 1, a + 1, a))
        a = nz * (nx + 1) + ix
        faces.append((a, a + 1, layer + a + 1, layer + a))
    for iz in range(nz):
        a = iz * (nx + 1)
        faces.append((a, layer + a, layer + a + nx + 1, a + nx + 1))
        a = iz * (nx + 1) + nx
        faces.append((a + nx + 1, layer + a + nx + 1, layer + a, a))
    mesh = bpy.data.meshes.new("ResetRibbon_CurvedCard_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bpy.data.meshes.remove(mesh)
    card = _mesh_object("ResetRibbon_CurvedCard", bm, collection, mats["ribbon"], root)
    card.color = _srgb("#0B9D72")

    # Gold perimeter follows the same gentle bow.
    perimeter = []
    corners = [
        (half_w - 0.010, half_h - 0.010, 0.0),
        (-half_w + 0.010, half_h - 0.010, 90.0),
        (-half_w + 0.010, -half_h + 0.010, 180.0),
        (half_w - 0.010, -half_h + 0.010, 270.0),
    ]
    for cx, cz, start in corners:
        for j in range(9):
            a = math.radians(start + 90.0 * j / 8.0)
            x = cx + 0.010 * math.cos(a)
            z = cz + 0.010 * math.sin(a)
            y = -0.009 + 0.006 * (1.0 - (x / half_w) ** 2) - 0.0008
            perimeter.append((x, y, z))
    perimeter.append(perimeter[0])
    border = _poly_curve("ResetRibbon_GoldBorder", perimeter, 0.0011,
                         mats["ribbon"], collection, root)
    border.color = _srgb("#F5C65A")

    text = _add_text(
        "ResetRibbon_RESET100", spec["text"], 0.055, (0.0, -0.0103, 0.001),
        (math.pi / 2.0, 0.0, 0.0), mats["ribbon"], collection, root,
        style="sans", target_width=0.246, extrude=0.0011, bevel=0.0003,
        pil_color="#FFF7D6", pil_font_px=170, pil_canvas=(1536, 384),
    )
    text.color = _srgb("#FFF4CE")
    for side in (-1.0, 1.0):
        star = _polygon_xz_prism(
            "ResetRibbon_Star_" + ("L" if side < 0 else "R"),
            _star_points(0.0115, 0.0032, 4), 0.0014,
            (side * 0.136, -0.0084, 0.0), mats["ribbon"], collection, root, bevel=0.0004,
        )
        star.color = _srgb("#FFD66B")
    return root


def _build_step5_cube(collection, mats):
    spec = PROPS["step5_cube"]
    edge = spec["edge"]
    root = _empty(spec["name"], collection, spec["start_pos"])
    body = _beveled_box("Step5Cube_CrystalCore", (edge, edge, edge), (0.0, 0.0, 0.0),
                        mats["cube_crystal"], collection, root, bevel=0.0065, segments=4)
    body.color = _srgb("#176BFF")

    # Twelve exquisite gold edges.
    e2 = edge * 0.5
    bar = 0.0024
    for sy in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            _plain_box("Step5Cube_FrameX", (edge + bar, bar, bar),
                       (0.0, sy * e2, sz * e2), mats["cube_gold"], collection, root)
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            _plain_box("Step5Cube_FrameY", (bar, edge + bar, bar),
                       (sx * e2, 0.0, sz * e2), mats["cube_gold"], collection, root)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _plain_box("Step5Cube_FrameZ", (bar, bar, edge + bar),
                       (sx * e2, sy * e2, 0.0), mats["cube_gold"], collection, root)

    face_specs = [
        ("Front", (0.0, -e2 - 0.0032, 0.0), (math.pi / 2.0, 0.0, 0.0)),
        ("Back", (0.0, e2 + 0.0032, 0.0), (math.pi / 2.0, 0.0, math.pi)),
        ("Right", (e2 + 0.0032, 0.0, 0.0), (math.pi / 2.0, 0.0, math.pi / 2.0)),
        ("Left", (-e2 - 0.0032, 0.0, 0.0), (math.pi / 2.0, 0.0, -math.pi / 2.0)),
    ]
    for label, loc, rot in face_specs:
        txt = _add_text(
            "Step5Cube_Text_" + label, spec["text"], 0.021, loc, rot,
            mats["cube_text"], collection, root, style="sans", target_width=0.116,
            extrude=0.00065, bevel=0.00014, pil_color="#C8F2FF",
            pil_font_px=145, pil_canvas=(512, 512),
        )
        txt.color = _srgb("#BFEFFF")

    # Mini five-level golden staircase suspended inside the crystal.
    for i in range(5):
        step_h = 0.008 + i * 0.008
        _beveled_box(
            "Step5Cube_Stair_%d" % (i + 1), (0.0125, 0.030, step_h),
            (-0.028 + i * 0.014, -0.027, -0.046 + step_h * 0.5),
            mats["cube_stair"], collection, root, bevel=0.0010, segments=2,
        )

    ring1 = _torus("Step5Cube_OrbitRing_1", 0.096, 0.00115, (0.0, 0.0, 0.0),
                   mats["cube_ring"], collection, root)
    ring1.rotation_euler = (math.radians(62.0), math.radians(12.0), math.radians(24.0))
    ring2 = _torus("Step5Cube_OrbitRing_2", 0.108, 0.00095, (0.0, 0.0, 0.0),
                   mats["cube_ring"], collection, root)
    ring2.rotation_euler = (math.radians(-48.0), math.radians(28.0), math.radians(-32.0))

    rng = random.Random(506)
    star_mats = []
    for i in range(5):
        strength = 3.5 + i * 0.25
        mat = _emission_material("MAT_Stardust_%d" % (i + 1), "#FFD36A", strength)
        # Stardust also fades with the cube through a shared alpha link.
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        ctrl, ctrl_out = _group_node(nt, bpy.data.node_groups["CTRL_Step5Cube"])
        nt.links.new(ctrl_out, bsdf.inputs["Alpha"])
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
        star_mats.append(mat)

    stardust = []
    for i in range(spec["stardust_count"]):
        radius = rng.uniform(0.0012, 0.0026)
        angle = rng.uniform(0.0, 2.0 * math.pi)
        orbit = rng.uniform(0.014, 0.034)
        z0 = rng.uniform(-0.042, 0.038)
        spread = rng.uniform(0.095, 0.255)
        lift = rng.uniform(0.06, 0.31)
        obj = _icosphere("Step5Cube_Stardust_%03d" % (i + 1), radius,
                         (orbit * math.cos(angle), orbit * math.sin(angle), z0),
                         star_mats[i % len(star_mats)], collection, root, subdivisions=1)
        obj["orbit_angle"] = angle
        obj["orbit_radius"] = orbit
        obj["spread_radius"] = spread
        obj["z0"] = z0
        obj["lift"] = lift
        obj["twinkle_phase"] = rng.uniform(0.0, 2.0 * math.pi)
        stardust.append(obj)
    return root, stardust


def _hero_tree_profile_radius(z):
    """Frozen silhouette envelope; needle tips remain inside the 0.242 m limit."""
    t = max(0.0, min(1.0, (float(z) - 0.020) / 0.800))
    return 0.220 * ((1.0 - t) ** 0.90) + 0.006


def _bm_add_tube(bm, points, radii, sides=6, cap=True, smooth=False):
    """Append a tapered polygonal tube to an existing bmesh."""
    if len(points) < 2:
        return []
    if isinstance(radii, (int, float)):
        radii = [float(radii)] * len(points)
    rings = []
    for i, point in enumerate(points):
        if i == 0:
            tangent = (points[1] - points[0]).normalized()
        elif i == len(points) - 1:
            tangent = (points[-1] - points[-2]).normalized()
        else:
            tangent = (points[i + 1] - points[i - 1]).normalized()
        ref = Vector((0.0, 0.0, 1.0))
        if abs(tangent.dot(ref)) > 0.92:
            ref = Vector((1.0, 0.0, 0.0))
        u = tangent.cross(ref).normalized()
        v = tangent.cross(u).normalized()
        ring = []
        for j in range(sides):
            a = 2.0 * math.pi * j / sides
            ring.append(bm.verts.new(point + (u * math.cos(a) + v * math.sin(a)) * radii[i]))
        rings.append(ring)
    face_start = len(bm.faces)
    for i in range(len(rings) - 1):
        for j in range(sides):
            nj = (j + 1) % sides
            bm.faces.new((rings[i][j], rings[i][nj], rings[i + 1][nj], rings[i + 1][j]))
    if cap:
        start_center = bm.verts.new(points[0])
        end_center = bm.verts.new(points[-1])
        for j in range(sides):
            nj = (j + 1) % sides
            bm.faces.new((start_center, rings[0][nj], rings[0][j]))
            bm.faces.new((end_center, rings[-1][j], rings[-1][nj]))
    if smooth:
        for face in list(bm.faces)[face_start:]:
            face.smooth = True
    return rings


def _bm_add_ellipsoid(bm, center, radii, segments=12, rings=6, smooth=True):
    """Append a compact UV ellipsoid without creating temporary Blender objects."""
    center = Vector(center)
    rx, ry, rz = (float(v) for v in radii)
    top = bm.verts.new(center + Vector((0.0, 0.0, rz)))
    bottom = bm.verts.new(center + Vector((0.0, 0.0, -rz)))
    bands = []
    for i in range(1, rings):
        theta = -math.pi * 0.5 + math.pi * i / rings
        band = []
        cr, sz = math.cos(theta), math.sin(theta)
        for j in range(segments):
            a = 2.0 * math.pi * j / segments
            band.append(bm.verts.new(center + Vector((rx * cr * math.cos(a),
                                                       ry * cr * math.sin(a), rz * sz))))
        bands.append(band)
    face_start = len(bm.faces)
    for j in range(segments):
        nj = (j + 1) % segments
        bm.faces.new((top, bands[0][j], bands[0][nj]))
        bm.faces.new((bottom, bands[-1][nj], bands[-1][j]))
    for i in range(len(bands) - 1):
        for j in range(segments):
            nj = (j + 1) % segments
            bm.faces.new((bands[i][j], bands[i][nj], bands[i + 1][nj], bands[i + 1][j]))
    if smooth:
        for face in list(bm.faces)[face_start:]:
            face.smooth = True


def _bm_add_torus(bm, center, major, minor, basis_u, basis_v,
                  major_segments=8, minor_segments=4):
    center = Vector(center)
    u = Vector(basis_u).normalized()
    v = Vector(basis_v).normalized()
    normal = u.cross(v).normalized()
    verts = []
    for i in range(major_segments):
        a = 2.0 * math.pi * i / major_segments
        radial = u * math.cos(a) + v * math.sin(a)
        for j in range(minor_segments):
            b = 2.0 * math.pi * j / minor_segments
            verts.append(bm.verts.new(center + radial * (major + minor * math.cos(b))
                                      + normal * (minor * math.sin(b))))
    face_start = len(bm.faces)
    for i in range(major_segments):
        ni = (i + 1) % major_segments
        for j in range(minor_segments):
            nj = (j + 1) % minor_segments
            a = i * minor_segments + j
            b = ni * minor_segments + j
            c = ni * minor_segments + nj
            d = i * minor_segments + nj
            bm.faces.new((verts[a], verts[b], verts[c], verts[d]))
    for face in list(bm.faces)[face_start:]:
        face.smooth = True


def _bm_add_needle(bm, base, direction, length, width, rng):
    """One slightly curled, double-sided triangular fir needle."""
    direction = Vector(direction).normalized()
    ref = Vector((0.0, 0.0, 1.0))
    if abs(direction.dot(ref)) > 0.94:
        ref = Vector((1.0, 0.0, 0.0))
    side = direction.cross(ref).normalized()
    normal = direction.cross(side).normalized()
    base = Vector(base)
    left = bm.verts.new(base - side * width * 0.5)
    right = bm.verts.new(base + side * width * 0.5)
    tip = bm.verts.new(base + direction * length
                       + normal * length * rng.uniform(-0.16, 0.16))
    bm.faces.new((left, right, tip))


def _bm_add_needle_spray(bm, base, direction, length, width, rng, stations=8):
    """A continuous feathered fir spray with saw-toothed edges and a raised rib."""
    direction = Vector(direction).normalized()
    side = Vector((-direction.y, direction.x, 0.0))
    if side.length < 1e-6:
        side = Vector((1.0, 0.0, 0.0))
    side.normalize()
    normal = direction.cross(side).normalized()
    if normal.z < 0.0:
        normal = -normal
    base = Vector(base)
    vert_start = len(bm.verts)
    rows = []
    for i in range(stations):
        t = i / (stations - 1)
        envelope = max(0.08, math.sin(math.pi * (0.08 + 0.84 * t)) ** 0.55)
        tooth_l = 1.0 if (i + 1) % 2 == 0 else 0.70
        tooth_r = 1.0 if i % 2 == 0 else 0.74
        half_l = width * 0.5 * envelope * tooth_l
        half_r = width * 0.5 * envelope * tooth_r
        if i == stations - 1:
            half_l = half_r = width * 0.035
        center = (base + direction * (length * t)
                  + normal * (0.0028 * math.sin(math.pi * t)
                              + rng.uniform(-0.00028, 0.00028)))
        rows.append((
            bm.verts.new(center - side * half_l - normal * 0.00045),
            bm.verts.new(center + normal * 0.00075),
            bm.verts.new(center + side * half_r - normal * 0.00045),
        ))
    for i in range(stations - 1):
        left0, axis0, right0 = rows[i]
        left1, axis1, right1 = rows[i + 1]
        bm.faces.new((left0, left1, axis1, axis0))
        bm.faces.new((axis0, axis1, right1, right0))
    # Outer sprays are trimmed to the frozen radial envelope instead of being
    # allowed to spike past the character / whale collision volume.
    for vert in list(bm.verts)[vert_start:]:
        rr = math.hypot(vert.co.x, vert.co.y)
        if rr > 0.239:
            vert.co.x *= 0.239 / rr
            vert.co.y *= 0.239 / rr


def _add_feather_cluster(bm, start, end, rng, length_scale=1.0):
    """A woody side shoot carrying three overlapping volumetric needle sprays."""
    start, end = Vector(start), Vector(end)
    stem_dir = (end - start).normalized()
    side = Vector((-stem_dir.y, stem_dir.x, 0.0))
    if side.length < 1e-6:
        side = Vector((1.0, 0.0, 0.0))
    side.normalize()
    up = Vector((0.0, 0.0, 1.0))
    middle = start.lerp(end, 0.52) + up * 0.0018
    _bm_add_tube(bm, (start, middle, end), (0.00125, 0.00082, 0.00032),
                 sides=4, smooth=True)
    for i, s in enumerate((0.16, 0.49, 0.82)):
        sign = -1.0 if i == 0 else (1.0 if i == 1 else 0.0)
        if i == 2:
            direction = (stem_dir * 0.88 + up * 0.30).normalized()
            spray_len = rng.uniform(0.038, 0.054) * length_scale
            spray_w = rng.uniform(0.015, 0.022) * length_scale
        else:
            direction = (stem_dir * 0.46 + side * sign * 0.76
                         + up * rng.uniform(0.22, 0.38)).normalized()
            spray_len = rng.uniform(0.034, 0.050) * length_scale
            spray_w = rng.uniform(0.014, 0.021) * length_scale
        _bm_add_needle_spray(bm, start.lerp(end, s), direction,
                             spray_len, spray_w, rng)
    # Two fine backward needles keep every tuft from reading as a cut paper shape.
    for sign in (-1.0, 1.0):
        direction = (-stem_dir * 0.55 + side * sign * 0.55 + up * 0.35).normalized()
        _bm_add_needle(bm, start, direction, 0.011 * length_scale, 0.0009, rng)
    return {
        "start": start,
        "end": end,
        "center": start.lerp(end, 0.58),
        "axis": (end - start).normalized(),
        "side": side,
        "length": (end - start).length,
        "z": end.z,
        "radius": math.hypot(end.x, end.y),
    }


def _bm_add_snow_patch(bm, center, axis, side, length, width, rng):
    """Irregular raised frost patch; deliberately never a ring or torus."""
    center = Vector(center)
    axis = Vector(axis).normalized()
    side = Vector(side).normalized()
    normal = axis.cross(side).normalized()
    if normal.z < 0.0:
        normal = -normal
    count = 9
    middle = bm.verts.new(center + normal * rng.uniform(0.0010, 0.0020))
    outline = []
    for i in range(count):
        a = 2.0 * math.pi * i / count
        wobble = rng.uniform(0.78, 1.18)
        outline.append(bm.verts.new(
            center + axis * (math.cos(a) * length * 0.5 * wobble)
            + side * (math.sin(a) * width * 0.5 * wobble)
            + normal * rng.uniform(-0.00025, 0.00055)
        ))
    for i in range(count):
        bm.faces.new((middle, outline[i], outline[(i + 1) % count]))


def _build_hero_tree(collection, mats):
    spec = PROPS["hero_tree"]
    root = _empty(spec["name"], collection, spec["pos"])
    root["whorls"] = 12
    root["design_height_m"] = 0.820
    rng = random.Random(241224)

    # Real flared, faceted bark trunk from the bench to the hidden leader.
    trunk_bm = bmesh.new()
    trunk_rings, trunk_sides = 12, 16
    trunk_bands = []
    for i in range(trunk_rings):
        t = i / (trunk_rings - 1)
        z = 0.760 * t
        base_r = 0.0235 * (1.0 - t) + 0.0052 * t + 0.0035 * math.exp(-t * 9.0)
        band = []
        for j in range(trunk_sides):
            a = 2.0 * math.pi * j / trunk_sides
            ridge = 1.0 + 0.11 * math.sin(5.0 * a + z * 21.0) + 0.045 * math.sin(9.0 * a - z * 37.0)
            band.append(trunk_bm.verts.new((base_r * ridge * math.cos(a),
                                            base_r * ridge * math.sin(a), z)))
        trunk_bands.append(band)
    for i in range(trunk_rings - 1):
        for j in range(trunk_sides):
            nj = (j + 1) % trunk_sides
            trunk_bm.faces.new((trunk_bands[i][j], trunk_bands[i][nj],
                                trunk_bands[i + 1][nj], trunk_bands[i + 1][j]))
    trunk_bm.faces.new(tuple(reversed(trunk_bands[0])))
    trunk_bm.faces.new(tuple(trunk_bands[-1]))
    for i in range(7):
        a = 2.0 * math.pi * i / 7.0 + 0.19
        _bm_add_tube(
            trunk_bm,
            (Vector((0.012 * math.cos(a), 0.012 * math.sin(a), 0.020)),
             Vector((0.033 * math.cos(a), 0.033 * math.sin(a), 0.007)),
             Vector((0.052 * math.cos(a), 0.052 * math.sin(a), 0.0018))),
            (0.0065, 0.0038, 0.0015), sides=5, smooth=True,
        )
    trunk = _mesh_object("HeroTree_Trunk", trunk_bm, collection, mats["hero_bark"], root)

    # Dark wood plinth, brushed-gold edge and a naturally folded velvet skirt.
    _lathe(
        "HeroTree_BaseWood",
        [(0.046, 0.000), (0.054, 0.002), (0.054, 0.010), (0.048, 0.014)],
        (0.0, 0.0, 0.0), mats["hero_bark"], collection, root, segments=64,
    )
    _torus("HeroTree_BaseGoldRim", 0.052, 0.00135, (0.0, 0.0, 0.0105),
           mats["hero_champagne"], collection, root, major_segments=64, minor_segments=8)

    skirt_bm = bmesh.new()
    skirt_profile = [(0.030, 0.030), (0.047, 0.026), (0.072, 0.020),
                     (0.103, 0.012), (0.140, 0.0015)]
    skirt_segments = 96
    skirt_bands = []
    for ring_i, (base_r, base_z) in enumerate(skirt_profile):
        band = []
        fold_amp = 0.0010 + ring_i * 0.00055
        for j in range(skirt_segments):
            a = 2.0 * math.pi * j / skirt_segments
            wave = math.sin(12.0 * a + 0.35) * 0.62 + math.sin(19.0 * a - 0.8) * 0.38
            rr = base_r * (1.0 + (0.010 + ring_i * 0.004) * wave)
            zz = max(0.0, base_z + fold_amp * wave + 0.0007 * math.sin(7.0 * a + ring_i))
            band.append(skirt_bm.verts.new((rr * math.cos(a), rr * math.sin(a), zz)))
        skirt_bands.append(band)
    for i in range(len(skirt_bands) - 1):
        for j in range(skirt_segments):
            nj = (j + 1) % skirt_segments
            skirt_bm.faces.new((skirt_bands[i][j], skirt_bands[i][nj],
                                skirt_bands[i + 1][nj], skirt_bands[i + 1][j]))
    for face in skirt_bm.faces:
        face.smooth = True
    _mesh_object("HeroTree_VelvetSkirt", skirt_bm, collection, mats["hero_velvet"], root)
    hem_points = []
    for j in range(skirt_segments):
        a = 2.0 * math.pi * j / skirt_segments
        wave = math.sin(12.0 * a + 0.35) * 0.62 + math.sin(19.0 * a - 0.8) * 0.38
        rr = 0.140 * (1.0 + 0.026 * wave)
        zz = max(0.0008, 0.0015 + 0.0032 * wave + 0.0007 * math.sin(7.0 * a + 4.0))
        hem_points.append(Vector((rr * math.cos(a), rr * math.sin(a), zz)))
    hem_points.append(hem_points[0].copy())
    hem_bm = bmesh.new()
    _bm_add_tube(hem_bm, hem_points, 0.00075, sides=4, smooth=True)
    _mesh_object("HeroTree_SkirtGoldTrim", hem_bm, collection, mats["hero_champagne"], root)

    # The only smooth cone-like form is a 45%-radius shadow core, fully buried
    # under the irregular needle silhouette and never visible as a cone edge.
    core_profile = []
    for i in range(10):
        z = 0.030 + i * 0.0865
        core_profile.append((_hero_tree_profile_radius(z) * 0.45, z))
    _lathe("HeroTree_FoliageCore", core_profile, (0.0, 0.0, 0.0),
           mats["hero_core"], collection, root, segments=32)

    bough_bms = {"deep": bmesh.new(), "mid": bmesh.new(), "tip": bmesh.new()}
    bough_counts = {"deep": 0, "mid": 0, "tip": 0}
    cluster_records = []
    main_counts = [15, 15, 14, 14, 13, 13, 12, 12, 11, 11, 10, 10]

    for whorl_i in range(12):
        t = whorl_i / 11.0
        z = 0.105 + whorl_i * 0.0595 + rng.uniform(-0.0050, 0.0050)
        envelope = _hero_tree_profile_radius(z)
        droop = 0.016 + 0.032 * (1.0 - t)
        count = main_counts[whorl_i]
        for branch_i in range(count):
            angle = (2.0 * math.pi * branch_i / count + whorl_i * 0.413
                     + rng.uniform(-0.140, 0.140))
            radial_dir = Vector((math.cos(angle), math.sin(angle), 0.0))
            tangent_dir = Vector((-math.sin(angle), math.cos(angle), 0.0))
            r0 = 0.010 + 0.010 * (1.0 - t)
            r1 = envelope * rng.uniform(0.93, 1.035)
            z_jitter = rng.uniform(-0.0055, 0.0055)
            branch_droop = droop * rng.uniform(0.84, 1.16)

            def main_point(s):
                rr = r0 + (r1 - r0) * s
                zz = (z + z_jitter + 0.025 * (1.0 - s) - branch_droop * (s ** 1.65)
                      + 0.006 * math.sin(math.pi * s))
                return radial_dir * rr + Vector((0.0, 0.0, zz))

            main_points = [main_point(s) for s in (0.0, 0.22, 0.48, 0.74, 1.0)]
            main_group = "deep" if whorl_i < 6 else "mid"
            _bm_add_tube(
                bough_bms[main_group], main_points,
                (0.0034 - 0.0014 * t, 0.0028 - 0.0012 * t,
                 0.0022 - 0.0009 * t, 0.0016 - 0.0007 * t,
                 0.0010 - 0.00045 * t),
                sides=5, smooth=True,
            )

            for fork_i in range(3):
                if fork_i < 2:
                    s = 0.37 if fork_i == 0 else 0.66
                    sign = -1.0 if fork_i == 0 else 1.0
                    fork_angle = angle + sign * rng.uniform(0.78, 1.08)
                    fork_len = (0.030 + 0.052 * (envelope / 0.210)) * rng.uniform(0.82, 1.14)
                    fork_start = main_point(s)
                    fork_end = fork_start + Vector((
                        math.cos(fork_angle) * fork_len,
                        math.sin(fork_angle) * fork_len,
                        (0.008 + 0.009 * (1.0 - t)) * rng.uniform(0.72, 1.18),
                    ))
                    fork_r = math.hypot(fork_end.x, fork_end.y)
                    if fork_r > 0.232:
                        fork_end.x *= 0.232 / fork_r
                        fork_end.y *= 0.232 / fork_r
                    if fork_i == 0:
                        group = "deep" if (whorl_i + branch_i) % 5 < 3 else "mid"
                    else:
                        group = "mid" if (whorl_i + branch_i) % 4 else "deep"
                    if whorl_i >= 9:
                        group = "tip" if (whorl_i + branch_i + fork_i) % 3 else "mid"
                else:
                    fork_start = main_point(0.84)
                    fork_end = main_point(1.025)
                    fork_r = math.hypot(fork_end.x, fork_end.y)
                    if fork_r > 0.232:
                        fork_end.x *= 0.232 / fork_r
                        fork_end.y *= 0.232 / fork_r
                    group = "tip" if (whorl_i + branch_i) % 5 else "mid"
                length_scale = 1.08 - 0.30 * t
                rec = _add_feather_cluster(
                    bough_bms[group], fork_start, fork_end, rng,
                    length_scale=length_scale,
                )
                rec["group"] = group
                rec["whorl"] = whorl_i
                rec["fork"] = fork_i
                cluster_records.append(rec)
                bough_counts[group] += 1

    # A fine terminal leader and a small irregular apex crown meet the socket at
    # exactly local Z=0.820 without adding a separate star or changing the crown.
    _bm_add_tube(bough_bms["tip"],
                 (Vector((0.0, 0.0, 0.742)), Vector((0.0, 0.0, 0.790)),
                  Vector((0.0, 0.0, 0.818))),
                 (0.0022, 0.0013, 0.00035), sides=6, smooth=True)
    for i in range(26):
        a = 2.0 * math.pi * i / 26.0 + 0.21
        base = Vector((0.006 * math.cos(a), 0.006 * math.sin(a), 0.798 + 0.003 * (i % 3)))
        direction = Vector((math.cos(a) * 0.72, math.sin(a) * 0.72, 0.70)).normalized()
        _bm_add_needle(bough_bms["tip"], base, direction, 0.0115 + 0.001 * (i % 3),
                       0.00080, rng)
    _bm_add_needle(bough_bms["tip"], Vector((0.0, 0.0, 0.807)),
                   Vector((0.0, 0.0, 1.0)), 0.013, 0.0008, rng)

    bough_objects = {}
    for key, name in (("deep", "HeroTree_BoughsDeep"),
                      ("mid", "HeroTree_BoughsMid"),
                      ("tip", "HeroTree_BoughsTip")):
        obj = _mesh_object(name, bough_bms[key], collection,
                           mats["hero_bough_" + key], root)
        obj["needle_clusters"] = bough_counts[key]
        obj["whorls"] = 12
        bough_objects[key] = obj

    # Fluffy, wind-scattered frost caps sit only on upward-facing outer shoots.
    snow_bm = bmesh.new()
    snow_count = 0
    for rec in cluster_records:
        if rec["z"] < 0.13 or rec["radius"] < 0.055:
            continue
        chance = 0.46 if rec["fork"] == 2 else 0.13
        if rng.random() > chance:
            continue
        axis = rec["axis"]
        center = rec["end"] - axis * min(0.010, rec["length"] * 0.22) + Vector((0.0, 0.0, 0.0022))
        _bm_add_snow_patch(
            snow_bm, center, axis, rec["side"],
            min(0.034, max(0.014, rec["length"] * 0.72)),
            rng.uniform(0.0060, 0.0115), rng,
        )
        snow_count += 1
    snow_obj = _mesh_object("HeroTree_SnowDust", snow_bm, collection, mats["hero_snow"], root)
    snow_obj["snow_patches"] = snow_count

    # 5.5 turns of champagne bead chain with a gravity bow in every turn.
    def spiral_point(u, turns, z0, z1, phase, radial_scale, sag):
        u = max(0.0, min(1.0, float(u)))
        angle = phase + u * turns * 2.0 * math.pi
        local_turn = (u * turns) % 1.0
        z = z0 + (z1 - z0) * u - sag * (math.sin(math.pi * local_turn) ** 2)
        radius = _hero_tree_profile_radius(z) * radial_scale + 0.009
        radius *= 1.0 + 0.012 * math.sin(angle * 3.0 + 0.7)
        return Vector((radius * math.cos(angle), radius * math.sin(angle), z))

    garland_bm = bmesh.new()
    garland_points = [spiral_point(i / 279.0, 5.5, 0.055, 0.780, 0.35, 0.92, 0.013)
                      for i in range(280)]
    _bm_add_tube(garland_bm, garland_points, 0.00072, sides=5, smooth=True)
    garland_beads = 0
    for i in range(0, 280, 2):
        p = garland_points[i]
        bead_r = 0.00130 + 0.00045 * (0.5 + 0.5 * math.sin(i * 1.71))
        _bm_add_ellipsoid(garland_bm, p, (bead_r, bead_r, bead_r * 1.08),
                          segments=5, rings=3)
        garland_beads += 1
    garland_obj = _mesh_object("HeroTree_Garland", garland_bm, collection,
                               mats["hero_champagne"], root)
    garland_obj["turns"] = 5.5
    garland_obj["bead_count"] = garland_beads

    # 68 ornaments are hung from real outer shoots, never sunk into the core.
    candidates = [rec for rec in cluster_records
                  if 0.055 < rec["radius"] < 0.234 and 0.105 < rec["z"] < 0.735]
    rng.shuffle(candidates)
    chosen = []
    for rec in candidates:
        if all((rec["end"] - other["end"]).length > 0.023 for other in chosen):
            chosen.append(rec)
        if len(chosen) == 68:
            break
    if len(chosen) < 68:
        for rec in candidates:
            if rec not in chosen:
                chosen.append(rec)
            if len(chosen) == 68:
                break

    ornament_bms = {key: bmesh.new() for key in ("ruby", "gold", "pearl", "emerald")}
    ornament_counts = {key: 0 for key in ornament_bms}
    cap_bm = bmesh.new()
    ornament_palette = ("ruby", "gold", "pearl", "emerald")
    for i, rec in enumerate(chosen):
        ball_r = 0.0068 + ((i * 17) % 47) / 47.0 * 0.0047
        radial = Vector((rec["end"].x, rec["end"].y, 0.0)).normalized()
        p = rec["end"] + radial * 0.0045 + Vector((0.0, 0.0, -(ball_r + 0.0038)))
        key = ornament_palette[(i + rng.randrange(4)) % 4]
        _bm_add_ellipsoid(ornament_bms[key], p, (ball_r, ball_r, ball_r * 0.96),
                          segments=12, rings=5)
        cap_base = p + Vector((0.0, 0.0, ball_r * 0.94))
        cap_top = p + Vector((0.0, 0.0, ball_r + 0.0015))
        _bm_add_tube(cap_bm, (cap_base, cap_top), ball_r * 0.25, sides=6, smooth=True)
        _bm_add_torus(cap_bm, p + Vector((0.0, 0.0, ball_r + 0.0024)),
                      ball_r * 0.23, max(0.00022, ball_r * 0.035),
                      radial, Vector((0.0, 0.0, 1.0)), major_segments=8, minor_segments=4)
        ornament_counts[key] += 1
    ornament_objects = {}
    for key, suffix in (("ruby", "Ruby"), ("gold", "Champagne"),
                        ("pearl", "Pearl"), ("emerald", "Emerald")):
        obj = _mesh_object("HeroTree_Ornaments" + suffix, ornament_bms[key], collection,
                           mats["hero_orn_" + key], root)
        obj["ornament_count"] = ornament_counts[key]
        ornament_objects[key] = obj
    cap_obj = _mesh_object("HeroTree_OrnamentCaps", cap_bm, collection,
                           mats["hero_champagne"], root)
    cap_obj["ornament_count"] = len(chosen)

    # 128 individually sized bulbs on a second, subtly offset sagging spiral.
    light_wire_bm = bmesh.new()
    light_points = [spiral_point(i / 179.0, 6.25, 0.045, 0.795, 1.10, 0.98, 0.010)
                    for i in range(180)]
    _bm_add_tube(light_wire_bm, light_points, 0.00042, sides=4, smooth=True)
    _mesh_object("HeroTree_LightWire", light_wire_bm, collection, mats["hero_core"], root)
    socket_bm = bmesh.new()
    light_bms = {key: bmesh.new() for key in ("gold", "amber", "red", "green")}
    light_counts = {key: 0 for key in light_bms}
    light_hex = {"gold": "#FFE28F", "amber": "#FFB347", "red": "#FF334D", "green": "#35F0A4"}
    for i in range(128):
        u = (i + 0.5) / 128.0
        p = spiral_point(u, 6.25, 0.045, 0.795, 1.10, 0.98, 0.010)
        bulb_r = 0.0032 + ((i * 29) % 41) / 41.0 * 0.0008
        center = p + Vector((0.0, 0.0, -0.0025))
        if i % 16 in (3, 11):
            key = "amber"
        elif i % 16 == 7:
            key = "red"
        elif i % 16 == 13:
            key = "green"
        else:
            key = "gold"
        _bm_add_ellipsoid(light_bms[key], center,
                          (bulb_r, bulb_r, bulb_r * 1.16), segments=6, rings=4)
        _bm_add_tube(socket_bm,
                     (p + Vector((0.0, 0.0, -0.0007)),
                      p + Vector((0.0, 0.0, -0.0019))),
                     bulb_r * 0.34, sides=6, smooth=True)
        light_counts[key] += 1
    socket_obj = _mesh_object("HeroTree_LightSockets", socket_bm, collection,
                              mats["hero_champagne"], root)
    socket_obj["bulb_count"] = 128
    light_objects = {}
    for key, suffix in (("gold", "Warm"), ("amber", "Amber"),
                        ("red", "Ruby"), ("green", "Emerald")):
        obj = _mesh_object("HeroTree_Lights" + suffix, light_bms[key], collection,
                           mats["tree_light"][key], root)
        obj.color = _srgb(light_hex[key])
        obj["bulb_count"] = light_counts[key]
        light_objects[key] = obj

    root["needle_clusters"] = sum(bough_counts.values())
    root["ornament_count"] = len(chosen)
    root["light_count"] = sum(light_counts.values())
    return root


def _build_tree_socket(collection, mats):
    spec = PROPS["hero_tree"]
    root = _empty(spec["socket_name"], collection, spec["socket_pos"])
    backplate = _cylinder("TreeSocket_DarkRockBack", 0.058, 0.010,
                          (0.0, 0.009, 0.0), mats["rock"], collection, root, vertices=64)
    backplate.rotation_euler.x = math.pi / 2.0
    cavity = _cylinder("TreeSocket_DeepRecess", 0.037, 0.004,
                       (0.0, 0.002, 0.0), mats["recess"], collection, root, vertices=64)
    cavity.rotation_euler.x = math.pi / 2.0
    _scalloped_ring("TreeSocket_EightPetalBronze", 0.060, 0.039, 0.014, 8,
                    (0.0, 0.0, 0.0), mats["socket_bronze"], collection, root, segments=128)
    _scalloped_ring("TreeSocket_AntiqueGoldOuter", 0.061, 0.0575, 0.0030, 8,
                    (0.0, -0.008, 0.0), mats["socket_edge"], collection, root, segments=128)
    _scalloped_ring("TreeSocket_AntiqueGoldInner", 0.0405, 0.0370, 0.0030, 8,
                    (0.0, -0.0085, 0.0), mats["socket_edge"], collection, root, segments=128)
    for i in range(8):
        a = 2.0 * math.pi * i / 8.0
        notch = _plain_box(
            "TreeSocket_PetalNotch_%02d" % (i + 1), (0.009, 0.0018, 0.0024),
            (0.047 * math.cos(a), -0.0088, 0.047 * math.sin(a)),
            mats["socket_edge"], collection, root,
        )
        notch.rotation_euler.y = -a
    return root


def _build_tree_crown(collection, mats):
    spec = PROPS["hero_tree"]
    root = _empty(spec["crown_name"], collection, spec["socket_pos"])
    disc = _cylinder("TreeCrown_CenterDisc", 0.035, 0.006,
                     (0.0, 0.002, 0.0), mats["crown_gold"], collection, root, vertices=64)
    disc.rotation_euler.x = math.pi / 2.0
    _scalloped_ring("TreeCrown_EightPetalGold", 0.052, 0.033, 0.010, 8,
                    (0.0, -0.002, 0.0), mats["crown_gold"], collection, root, segments=128)
    center_star = _polygon_xz_prism(
        "TreeCrown_CenterStar", _star_points(0.040, 0.017, 8), 0.006,
        (0.0, -0.009, 0.0), mats["crown_ray"], collection, root, bevel=0.0008,
    )
    center_star.color = _srgb("#FFD35C")
    for i in range(8):
        a = 2.0 * math.pi * i / 8.0
        ray = _polygon_xz_prism(
            "TreeCrown_Ray_%02d" % (i + 1),
            _star_points(0.030, 0.006, 4, phase=a), 0.0032,
            (0.061 * math.cos(a), -0.004, 0.061 * math.sin(a)),
            mats["crown_ray"], collection, root, bevel=0.0006,
        )
        ray.color = _srgb("#FFD66B")
        gem = _icosphere(
            "TreeCrown_Gem_%02d" % (i + 1), 0.0052,
            (0.043 * math.cos(a), -0.010, 0.043 * math.sin(a)),
            mats["crown_gold"], collection, root, subdivisions=1,
        )
        gem.color = _srgb("#F5B81A")
    return root


def _build_title(collection, mats):
    spec = PROPS["title_group"]
    root = _empty(spec["name"], collection, spec["pos"])
    main = _add_text(
        "Title_MerryChristmas", spec["main_text"], 0.220, (0.0, 0.0, 0.025),
        (math.pi / 2.0, 0.0, 0.0), mats["title_gold"], collection, root,
        style="display", target_width=1.05, extrude=0.006, bevel=0.0016,
        force_3d=True,
    )
    main.color = _srgb("#F5B81A")
    sub = _add_text(
        "Title_ChristmasIsSaved", spec["sub_text"], 0.045, (0.0, -0.001, -0.065),
        (math.pi / 2.0, 0.0, 0.0), mats["title_sub"], collection, root,
        style="sans", target_width=1.02, extrude=0.0008, bevel=0.00018,
        pil_color="#FFF1C9", pil_font_px=120, pil_canvas=(2048, 192),
    )
    sub.color = _srgb("#FFF0C7")

    star_positions = [
        (-0.560, -0.006, 0.090, 0.018),
        (0.560, -0.006, 0.090, 0.018),
        (-0.590, -0.006, -0.035, 0.014),
        (0.590, -0.006, -0.035, 0.014),
        (-0.300, -0.007, 0.155, 0.016),
        (0.300, -0.007, 0.155, 0.016),
    ]
    stars = []
    for i, (x, y, z, radius) in enumerate(star_positions):
        star = _polygon_xz_prism(
            "Title_Star_%02d" % (i + 1), _star_points(radius, radius * 0.20, 4),
            0.0022, (x, y, z), mats["title_star"], collection, root, bevel=0.0005,
        )
        star.color = _srgb("#FFD66B")
        stars.append(star)
    # Object-keyframe twinkle; no Python drivers.
    for i, star in enumerate(stars):
        phase = i * 3
        for frame, s in ((1, 0.82), (7 + phase, 1.18), (14 + phase, 0.90),
                         (22 + phase, 1.10), (31 + phase, 0.86)):
            star.scale = (s, s, s)
            star.keyframe_insert(data_path="scale", frame=frame)
    return root


# ---------------------------------------------------------------------------
# public build + animation API
# ---------------------------------------------------------------------------

def build_step_stage(scene) -> dict:
    """构建 Hero_Step_Stage 全部道具，返回对象 / 星尘 / Shader Value 契约。"""
    collection = bpy.data.collections.get(PROPS["collection"])
    if collection is not None:
        for obj in list(collection.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(collection)
    collection = bpy.data.collections.new(PROPS["collection"])
    scene.collection.children.link(collection)

    mats, controls, nodes = _make_materials()
    nameplate = _build_nameplate(collection, mats)
    token_meter, reset_button_base, reset_button_cap = _build_token_meter(collection, mats)
    gift_box, gift_lid, gift_bow = _build_gift_box(collection, mats)
    gold_check = _build_gold_check(collection, mats)
    reset_ribbon = _build_reset_ribbon(collection, mats)
    step5_cube, stardust = _build_step5_cube(collection, mats)
    hero_tree = _build_hero_tree(collection, mats)
    tree_socket = _build_tree_socket(collection, mats)
    tree_crown = _build_tree_crown(collection, mats)
    title_group = _build_title(collection, mats)

    objects = {
        "hero_tree": hero_tree,
        "tree_socket": tree_socket,
        "tree_crown": tree_crown,
        "nameplate": nameplate,
        "token_meter": token_meter,
        "reset_button_base": reset_button_base,
        "reset_button_cap": reset_button_cap,
        "gift_box": gift_box,
        "gift_lid": gift_lid,
        "gift_bow": gift_bow,
        "gold_check": gold_check,
        "reset_ribbon": reset_ribbon,
        "step5_cube": step5_cube,
        "title_group": title_group,
    }

    # Act 1 safety: late-story props are fully hidden before the first API call.
    for root in (tree_crown, reset_ribbon, step5_cube, title_group):
        for obj in _iter_hierarchy(root):
            obj.hide_render = True
            obj.hide_viewport = True
        root.scale = (0.001, 0.001, 0.001)

    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    return {
        "collection": collection,
        "objects": objects,
        "stardust": stardust,
        "nodes": nodes,
        "materials": mats,
        "controls": controls,
    }


def _key_node(node, frame):
    socket = node.outputs[0]
    socket.default_value = float(socket.default_value)
    socket.keyframe_insert(data_path="default_value", frame=frame)


def _key_visibility(root, frame, visible):
    hidden = not bool(visible)
    for obj in _iter_hierarchy(root):
        obj.hide_render = hidden
        obj.hide_viewport = hidden
        obj.keyframe_insert(data_path="hide_render", frame=frame)
        obj.keyframe_insert(data_path="hide_viewport", frame=frame)


def set_token_meter(assets, frame, fill, hue):
    fill = max(0.0, min(1.0, float(fill)))
    hue = max(0.0, min(1.0, float(hue)))
    assets["nodes"]["meter_fill"].outputs[0].default_value = fill
    assets["nodes"]["meter_hue"].outputs[0].default_value = hue
    _key_node(assets["nodes"]["meter_fill"], frame)
    _key_node(assets["nodes"]["meter_hue"], frame)


def set_reset_button(assets, frame, press):
    press = max(0.0, min(1.0, float(press)))
    spec = PROPS["token_meter"]
    cap = assets["objects"]["reset_button_cap"]
    cap.location = (
        spec["button_world_pos"][0],
        spec["button_world_pos"][1],
        spec["button_world_pos"][2] + press * spec["button_press_dz"],
    )
    cap.keyframe_insert(data_path="location", frame=frame)
    assets["nodes"]["button_hue"].outputs[0].default_value = press
    _key_node(assets["nodes"]["button_hue"], frame)


def set_box_glow(assets, frame, glow):
    glow = max(0.0, min(1.0, float(glow)))
    assets["nodes"]["box_inner_glow"].outputs[0].default_value = glow
    _key_node(assets["nodes"]["box_inner_glow"], frame)


def set_gold_check_glow(assets, frame, glow):
    glow = max(0.0, min(1.0, float(glow)))
    assets["nodes"]["gold_glow"].outputs[0].default_value = glow
    _key_node(assets["nodes"]["gold_glow"], frame)


def set_reset_ribbon(assets, frame, alpha):
    alpha = max(0.0, min(1.0, float(alpha)))
    assets["nodes"]["ribbon_alpha"].outputs[0].default_value = alpha
    _key_node(assets["nodes"]["ribbon_alpha"], frame)
    root = assets["objects"]["reset_ribbon"]
    visible = alpha > 0.001
    _key_visibility(root, frame, visible)
    scale = 1.0 if visible else 0.001
    root.scale = (scale, scale, scale)
    root.keyframe_insert(data_path="scale", frame=frame)


def set_tree_crown(assets, frame, alpha):
    alpha = max(0.0, min(1.0, float(alpha)))
    assets["nodes"]["crown_alpha"].outputs[0].default_value = alpha
    _key_node(assets["nodes"]["crown_alpha"], frame)
    root = assets["objects"]["tree_crown"]
    visible = alpha > 0.001
    _key_visibility(root, frame, visible)
    scale = 1.0 if visible else 0.001
    root.scale = (scale, scale, scale)
    root.keyframe_insert(data_path="scale", frame=frame)


def set_step5_cube(assets, frame, alpha, spin_rad=0.0, stardust_progress=0.0):
    alpha = max(0.0, min(1.0, float(alpha)))
    progress = max(0.0, min(1.0, float(stardust_progress)))
    assets["nodes"]["cube_alpha"].outputs[0].default_value = alpha
    _key_node(assets["nodes"]["cube_alpha"], frame)
    root = assets["objects"]["step5_cube"]
    visible = alpha > 0.001
    _key_visibility(root, frame, visible)
    scale = 1.0 if visible else 0.001
    root.scale = (scale, scale, scale)
    root.keyframe_insert(data_path="scale", frame=frame)
    root.rotation_euler.z = float(spin_rad)
    root.keyframe_insert(data_path="rotation_euler", frame=frame)

    # Deterministic box-mouth -> rotating rise / spread. Positions are local to
    # the cube root, so story code can move the root without rewriting 96 stars.
    for obj in assets["stardust"]:
        a0 = float(obj["orbit_angle"])
        r0 = float(obj["orbit_radius"])
        r1 = float(obj["spread_radius"])
        z0 = float(obj["z0"])
        lift = float(obj["lift"])
        a = a0 + progress * math.pi * 2.35
        radius = r0 + (r1 - r0) * progress
        obj.location = (
            radius * math.cos(a),
            radius * math.sin(a),
            z0 + lift * progress,
        )
        obj.keyframe_insert(data_path="location", frame=frame)


def set_tree_lighting(assets, frame, power):
    power = max(0.0, min(1.0, float(power)))
    assets["nodes"]["tree_power"].outputs[0].default_value = power
    _key_node(assets["nodes"]["tree_power"], frame)


def set_title_reveal(assets, frame, alpha):
    alpha = max(0.0, min(1.0, float(alpha)))
    assets["nodes"]["title_alpha"].outputs[0].default_value = alpha
    _key_node(assets["nodes"]["title_alpha"], frame)
    root = assets["objects"]["title_group"]
    visible = alpha > 0.001
    _key_visibility(root, frame, visible)
    scale = 1.0 if visible else 0.001
    root.scale = (scale, scale, scale)
    root.keyframe_insert(data_path="scale", frame=frame)


# ---------------------------------------------------------------------------
# mandatory CPU self-test
# ---------------------------------------------------------------------------

def _assert(condition, message):
    if not condition:
        raise AssertionError(message)


def _hero_tree_geometry_stats(root):
    """Measured local-to-world mesh budget and radial envelope for the hero tree."""
    vertices = triangles = 0
    min_z, max_z = float("inf"), -float("inf")
    max_radius = 0.0
    center = root.matrix_world.translation
    for obj in _iter_hierarchy(root):
        if obj.type != "MESH":
            continue
        mesh = obj.data
        vertices += len(mesh.vertices)
        triangles += sum(max(0, len(poly.vertices) - 2) for poly in mesh.polygons)
        for vert in mesh.vertices:
            world = obj.matrix_world @ vert.co
            min_z = min(min_z, world.z)
            max_z = max(max_z, world.z)
            max_radius = max(max_radius, math.hypot(world.x - center.x, world.y - center.y))
    return {
        "vertices": int(vertices),
        "triangles": int(triangles),
        "min_z": float(min_z),
        "max_z": float(max_z),
        "height": float(max_z - min_z),
        "max_radius": float(max_radius),
    }


def _collection_objects(assets):
    return list(assets["collection"].all_objects)


def _self_test(assets, scene):
    required = [
        "hero_tree", "tree_socket", "tree_crown", "nameplate", "token_meter",
        "reset_button_base", "reset_button_cap", "gift_box", "gift_lid", "gift_bow",
        "gold_check", "reset_ribbon", "step5_cube", "title_group",
    ]
    for key in required:
        _assert(assets["objects"].get(key) is not None, "missing object: " + key)
    _assert(len(assets["stardust"]) == 96, "stardust count must be exactly 96")

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    bottoms = {}
    for key in ("nameplate", "token_meter", "reset_button_base", "gift_box", "hero_tree"):
        mn, mx = _world_bounds([assets["objects"][key]], depsgraph)
        bottoms[key] = float(mn.z)
        _assert(abs(mn.z - BENCH_Z) <= 1e-3,
                "%s bottom %.6f != BENCH_Z %.6f" % (key, mn.z, BENCH_Z))

    lid_cap = bpy.data.objects["GiftLid_Cap"]
    lid_min, lid_max = _world_bounds([lid_cap], depsgraph)
    _assert(abs(lid_min.z - (BENCH_Z + PROPS["gift_box"]["body_h"])) <= 1e-3,
            "gift lid origin/contact plane mismatch")
    _assert(abs((lid_max.z - lid_min.z) - 0.015) <= 1e-3,
            "gift lid cap thickness must be 0.015 m")
    _assert(abs((BENCH_Z + PROPS["gift_box"]["body_h"] + 0.015)
                - (BENCH_Z + PROPS["gift_box"]["size"][2])) <= 1e-6,
            "closed gift total height must be 0.150 m")

    gold_root = assets["objects"]["gold_check"]
    _assert((gold_root.location - Vector(PROPS["gold_check"]["fallen_pos"])).length <= 1e-6,
            "gold check must default to fallen_pos")
    _assert(all(abs(gold_root.rotation_euler[i] - PROPS["gold_check"]["fallen_rot"][i]) <= 1e-6
                for i in range(3)), "gold check must default to fallen_rot")
    saved_gold_rot = gold_root.rotation_euler.copy()
    gold_root.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    gold_min, gold_max = _world_bounds([gold_root], depsgraph)
    diameter = max(gold_max.x - gold_min.x, gold_max.z - gold_min.z)
    thickness = gold_max.y - gold_min.y
    _assert(abs(diameter - 0.135) <= 1e-3, "gold check diameter mismatch: %.6f" % diameter)
    _assert(abs(thickness - 0.024) <= 1e-3, "gold check thickness mismatch: %.6f" % thickness)
    gold_center = (gold_min + gold_max) * 0.5
    _assert(abs(gold_center.x - gold_root.location.x) <= 1e-3
            and abs(gold_center.z - gold_root.location.z) <= 1e-3,
            "gold check origin must be the geometric center")
    gold_root.rotation_euler = saved_gold_rot
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()

    # Frozen dimensions and population counts.
    nameplate_dims = assets["objects"]["nameplate"].dimensions
    token_dims = bpy.data.objects["TokenMeter_TitaniumShell"].dimensions
    for key, dims, tol in (("nameplate", nameplate_dims, 0.001),
                           ("token_meter", token_dims, 0.001)):
        target = Vector(PROPS[key]["size"])
        _assert(all(abs(dims[i] - target[i]) <= tol for i in range(3)),
                "%s size contract mismatch: %s" % (key, tuple(dims)))
    gift_min, gift_max = _world_bounds([assets["objects"]["gift_box"]], depsgraph)
    gift_dims = gift_max - gift_min
    _assert(abs(gift_dims.x - 0.220) <= 0.006 and abs(gift_dims.y - 0.220) <= 0.006
            and abs(gift_dims.z - 0.135) <= 0.004,
            "gift body outer dimensions mismatch: %s" % (gift_dims,))
    _assert(assets["objects"]["gift_bow"].parent == assets["objects"]["gift_lid"],
            "gift bow must be a child of the independent lid")

    tree_min, tree_max = _world_bounds([assets["objects"]["hero_tree"]], depsgraph)
    tree_dims = tree_max - tree_min
    tree_stats = _hero_tree_geometry_stats(assets["objects"]["hero_tree"])
    _assert(abs(tree_stats["height"] - 0.820) <= 1e-3,
            "hero tree height mismatch: %.6f" % tree_stats["height"])
    _assert(abs(tree_stats["min_z"] - BENCH_Z) <= 1e-3,
            "hero tree must sit exactly on the bench")
    _assert(abs(tree_stats["max_z"] - (BENCH_Z + 0.820)) <= 1e-3,
            "hero tree apex must meet the socket at Z=1.640 m")
    _assert(0.225 <= tree_stats["max_radius"] <= 0.242,
            "hero tree radial envelope mismatch: %.6f" % tree_stats["max_radius"])
    _assert(25000 <= tree_stats["vertices"] <= 65000,
            "hero tree vertex budget mismatch: %d" % tree_stats["vertices"])
    _assert(40000 <= tree_stats["triangles"] <= 110000,
            "hero tree triangle budget mismatch: %d" % tree_stats["triangles"])

    stage_objects = _collection_objects(assets)
    expected_boughs = {"HeroTree_BoughsDeep", "HeroTree_BoughsMid", "HeroTree_BoughsTip"}
    actual_boughs = {o.name for o in stage_objects if o.name.startswith("HeroTree_Boughs")}
    _assert(actual_boughs == expected_boughs,
            "hero tree must merge needles into exactly three material meshes")
    _assert(not any(o.name.startswith(("HeroTree_FoliageTier_", "HeroTree_SnowRing_",
                                       "HeroTree_BranchCluster_")) for o in stage_objects),
            "legacy cone / snow-ring / ellipsoid tier construction must be absent")
    needle_clusters = sum(int(o.get("needle_clusters", 0)) for o in stage_objects
                          if o.name in expected_boughs)
    _assert(360 <= needle_clusters <= 480,
            "hero tree feather-cluster count mismatch: %d" % needle_clusters)
    ornament_count = sum(int(o.get("ornament_count", 0)) for o in stage_objects
                         if o.name.startswith("HeroTree_Ornaments"))
    _assert(ornament_count >= 64, "hero tree needs at least 64 ornaments")
    light_count = sum(int(o.get("bulb_count", 0)) for o in stage_objects
                      if o.name.startswith("HeroTree_Lights"))
    _assert(light_count >= 110, "hero tree needs at least 110 controlled lights")
    _assert(int(bpy.data.objects["HeroTree_SnowDust"].get("snow_patches", 0)) >= 48,
            "hero tree needs scattered natural snow patches")
    _assert(abs(float(bpy.data.objects["HeroTree_Garland"].get("turns", 0.0)) - 5.5) <= 1e-6,
            "hero tree garland must wrap 5.5 turns")
    for obj in stage_objects:
        if obj.name.startswith("HeroTree_Lights"):
            _assert(obj.data.materials and obj.data.materials[0].use_nodes
                    and obj.data.materials[0].node_tree.nodes.get("CTRL_CTRL_HeroTree") is not None,
                    "tree light material is not connected to CTRL_HeroTree: " + obj.name)
    socket_root = assets["objects"]["tree_socket"]
    crown_root = assets["objects"]["tree_crown"]
    socket_target = Vector(PROPS["hero_tree"]["socket_pos"])
    _assert((socket_root.location - socket_target).length <= 1e-6,
            "tree socket centre must equal socket_pos")
    _assert((crown_root.location - socket_target).length <= 1e-6,
            "tree crown must be concentric with socket_pos")

    cap_root = assets["objects"]["reset_button_cap"]
    button_target = Vector(PROPS["token_meter"]["button_world_pos"])
    _assert((cap_root.location - button_target).length <= 1e-6,
            "reset cap origin must equal button_world_pos")
    set_reset_button(assets, 900, 0.0)
    button_z0 = cap_root.location.z
    set_reset_button(assets, 901, 1.0)
    button_z1 = cap_root.location.z
    _assert(abs((button_z1 - button_z0) - PROPS["token_meter"]["button_press_dz"]) <= 1e-6,
            "reset cap press travel must be exactly -0.016 m")
    _assert(abs(cap_root.location.x - button_target.x) <= 1e-6
            and abs(cap_root.location.y - button_target.y) <= 1e-6,
            "reset cap must remain centred while pressing")
    set_reset_button(assets, 902, 0.0)

    _assert(sum(o.name.startswith("Title_Star_") for o in _collection_objects(assets)) == 6,
            "title group must have 6 four-point stars")

    ribbon_root = assets["objects"]["reset_ribbon"]
    ribbon_root.scale = (1.0, 1.0, 1.0)
    cube_root = assets["objects"]["step5_cube"]
    cube_root.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    ribbon_dims = bpy.data.objects["ResetRibbon_CurvedCard"].dimensions
    _assert(abs(ribbon_dims.x - 0.310) <= 0.001 and abs(ribbon_dims.z - 0.082) <= 0.001,
            "reset ribbon silhouette mismatch: %s" % (ribbon_dims,))
    cube_dims = bpy.data.objects["Step5Cube_CrystalCore"].dimensions
    _assert(all(abs(v - 0.140) <= 1e-3 for v in cube_dims),
            "STEP 5 crystal core edge mismatch: %s" % (cube_dims,))
    ribbon_root.scale = (0.001, 0.001, 0.001)
    cube_root.scale = (0.001, 0.001, 0.001)
    title_root = assets["objects"]["title_group"]
    _assert((title_root.location - Vector(PROPS["title_group"]["pos"])).length <= 1e-6,
            "title group placement mismatch")

    # Cavity: 0.200 x 0.200 x 0.125 open body; with the 0.015 lid closed the
    # usable height is exactly 0.140, enough for the STEP 5 crystal.
    inner_w = inner_d = 0.220 - 2 * 0.010
    inner_h = 0.135 - 0.010
    usable_h = inner_h + 0.015
    _assert(inner_w >= SPEC.DS_WHALE["width"] and inner_d >= SPEC.DS_WHALE["length"],
            "gift cavity cannot accommodate whale plan dimensions")
    _assert(inner_h >= SPEC.DS_WHALE["body_height"], "gift cavity cannot accommodate whale body")
    _assert(usable_h >= PROPS["step5_cube"]["edge"], "closed gift cannot accommodate STEP 5 cube")

    image_count = 0
    for img in bpy.data.images:
        if img.name in {"Render Result", "Viewer Node"} or img.source == "VIEWER":
            continue
        if img.users > 0:
            image_count += 1
            _assert(img.packed_file is not None, "unpacked image: " + img.name)

    vertex_count = 0
    for mesh in bpy.data.meshes:
        for v in mesh.vertices:
            vertex_count += 1
            _assert(all(math.isfinite(c) for c in v.co), "NaN/Inf vertex in " + mesh.name)

    # Exercise every exported API and verify actual F-curve keyframe points.
    calls = [
        (set_token_meter, (10, 0.08, 0.0)),
        (set_token_meter, (11, 1.0, 1.0)),
        (set_reset_button, (12, 0.0)),
        (set_reset_button, (13, 1.0)),
        (set_box_glow, (14, 1.0)),
        (set_box_glow, (22, 0.35)),
        (set_gold_check_glow, (15, 0.9)),
        (set_gold_check_glow, (23, 0.25)),
        (set_reset_ribbon, (16, 0.0)),
        (set_reset_ribbon, (17, 1.0)),
        (set_tree_crown, (18, 0.0)),
        (set_tree_crown, (19, 1.0)),
        (set_step5_cube, (20, 0.0, 0.0, 0.0)),
        (set_step5_cube, (21, 1.0, 0.65, 0.8)),
        (set_tree_lighting, (24, 1.0)),
        (set_tree_lighting, (25, 0.72)),
        (set_title_reveal, (26, 0.0)),
        (set_title_reveal, (27, 1.0)),
    ]
    for func, args in calls:
        func(assets, *args)

    node_keys = 0
    for key, node in assets["nodes"].items():
        nt = node.id_data
        _assert(nt.animation_data is not None and nt.animation_data.action is not None,
                "node has no keyframes: " + key)
        curves = [fc for fc in nt.animation_data.action.fcurves
                  if fc.data_path.endswith("outputs[0].default_value")]
        _assert(curves and all(len(fc.keyframe_points) >= 2 for fc in curves),
                "node keyframe points missing: " + key)
        node_keys += sum(len(fc.keyframe_points) for fc in curves)

    object_keys = 0
    for key in ("tree_crown", "reset_ribbon", "step5_cube", "title_group", "reset_button_cap"):
        root = assets["objects"][key]
        for obj in _iter_hierarchy(root):
            if obj.animation_data and obj.animation_data.action:
                object_keys += sum(len(fc.keyframe_points) for fc in obj.animation_data.action.fcurves)
    _assert(object_keys > 0, "visibility/scale/stardust object keyframes missing")

    driver_count = 0
    for obj in bpy.data.objects:
        if obj.animation_data:
            driver_count += len(obj.animation_data.drivers)
    for nt in list(bpy.data.node_groups) + [m.node_tree for m in bpy.data.materials if m.use_nodes]:
        if nt.animation_data:
            driver_count += len(nt.animation_data.drivers)
    for world in bpy.data.worlds:
        if world.use_nodes and world.node_tree.animation_data:
            driver_count += len(world.node_tree.animation_data.drivers)
    _assert(driver_count == 0, "Python drivers are forbidden")

    # Explicit Act-1 guard.
    set_reset_ribbon(assets, SPEC.ACT1_END, 0.0)
    set_tree_crown(assets, SPEC.ACT1_END, 0.0)
    set_step5_cube(assets, SPEC.ACT1_END, 0.0)
    set_title_reveal(assets, SPEC.ACT1_END, 0.0)
    for key in ("tree_crown", "reset_ribbon", "step5_cube", "title_group"):
        root = assets["objects"][key]
        _assert(root.hide_render and max(root.scale) <= 0.001001,
                "Act 1 visibility guard failed: " + key)

    return {
        "required_objects": len(required),
        "stardust": len(assets["stardust"]),
        "bottoms": bottoms,
        "hero_tree_height": float(tree_stats["height"]),
        "hero_tree_base_diameter": [float(tree_dims.x), float(tree_dims.y)],
        "hero_tree_max_radius": float(tree_stats["max_radius"]),
        "hero_tree_vertices": int(tree_stats["vertices"]),
        "hero_tree_triangles": int(tree_stats["triangles"]),
        "hero_tree_whorls": 12,
        "hero_tree_needle_clusters": int(needle_clusters),
        "hero_tree_ornaments": int(ornament_count),
        "hero_tree_lights": int(light_count),
        "hero_tree_snow_patches": int(bpy.data.objects["HeroTree_SnowDust"].get("snow_patches", 0)),
        "hero_tree_garland_turns": float(bpy.data.objects["HeroTree_Garland"].get("turns", 0.0)),
        "tree_socket_z": float(socket_root.location.z),
        "reset_button_travel": float(button_z1 - button_z0),
        "lid_contact_z": float(lid_min.z),
        "closed_gift_height": float(PROPS["gift_box"]["size"][2]),
        "gold_diameter": float(diameter),
        "gold_thickness": float(thickness),
        "gift_cavity": [inner_w, inner_d, inner_h],
        "gift_usable_height_with_lid": usable_h,
        "packed_images": image_count,
        "finite_vertices": vertex_count,
        "node_keyframe_points": node_keys,
        "object_keyframe_points": object_keys,
        "python_drivers": driver_count,
        "text_backend": "PIL packed image" if _HAS_PIL else "Blender 3D FONT fallback",
    }


# ---------------------------------------------------------------------------
# 3 x 3 CPU contact sheet. One orthographic nine-panel diorama avoids any
# temporary image files and keeps every label crisp at 1920 x 1920.
# ---------------------------------------------------------------------------

def _clone_hierarchy(roots, collection):
    mapping = {}
    clones = []

    def clone_one(obj, parent):
        new = obj.copy()
        new.data = obj.data
        new.animation_data_clear()
        _link(new, collection)
        if parent is not None:
            new.parent = parent
            new.matrix_parent_inverse = obj.matrix_parent_inverse.copy()
        mapping[obj] = new
        clones.append(new)
        for child in obj.children:
            clone_one(child, new)
        return new

    for root in roots:
        clone_one(root, None)
    return clones, mapping


def _duplicate_materials(root):
    remap = {}
    for obj in _iter_hierarchy(root):
        # Mesh/curve material slots live on the datablock. Clones initially
        # share that datablock, so make it private before changing slots.
        if getattr(obj, "data", None) is not None and obj.data.users > 1:
            obj.data = obj.data.copy()
        for slot in obj.material_slots:
            mat = slot.material
            if mat is None:
                continue
            if mat not in remap:
                remap[mat] = mat.copy()
            slot.material = remap[mat]
    return remap.values()


def _place_clone(root, location, scale=1.0, rotation=(0.0, 0.0, 0.0)):
    root.location = location
    root.rotation_euler = rotation
    root.scale = (scale, scale, scale)
    root.hide_render = False
    root.hide_viewport = False
    for obj in _iter_hierarchy(root):
        obj.hide_render = False
        obj.hide_viewport = False


def _add_area(name, location, energy, size, color, target=(0.0, 0.0, 0.0)):
    data = bpy.data.lights.new(name, type="AREA")
    data.energy = energy
    data.shape = "DISK"
    data.size = size
    data.color = color
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()
    return obj


def _setup_preview_v2(scene, assets):
    """V2 九宫格：高树/按钮/礼盒/双面金勾/晶体/标题与全场坐标。"""
    preview = bpy.data.collections.new("PREVIEW_V2_Stage_3x3")
    scene.collection.children.link(preview)
    mats = assets["materials"]
    objs = assets["objects"]

    # Heroic shared controls before cloning; source collection is hidden below.
    set_token_meter(assets, 1, 1.0, 1.0)
    set_reset_button(assets, 1, 0.0)
    set_box_glow(assets, 1, 1.0)
    set_gold_check_glow(assets, 1, 0.9)
    set_reset_ribbon(assets, 1, 1.0)
    set_tree_crown(assets, 1, 1.0)
    set_step5_cube(assets, 1, 1.0, 0.18, 0.62)
    set_tree_lighting(assets, 1, 1.0)
    set_title_reveal(assets, 1, 1.0)
    objs["step5_cube"].location = PROPS["step5_cube"]["finale_pos"]
    objs["gift_lid"].location = PROPS["gift_box"]["lid_open_pos"]
    objs["gift_lid"].rotation_euler = PROPS["gift_box"]["lid_open_rot"]
    assets["collection"].hide_render = True
    assets["collection"].hide_viewport = True

    labels = [
        "01  HERO TREE 0.820m  /  BLOB 0.240m",
        "02  RESET  ·  1% RED / 100% GREEN",
        "03  FOR STEPFUN USERS",
        "04  GOLD CHECK  ·  FRONT / BACK",
        "05  RESET 100%",
        "06  STEP 5 PRO  ·  96 STARDUST",
        "07  TREE TOP  ·  EMPTY / LIT CROWN",
        "08  MERRY CHRISTMAS",
        "09  FULL BENCH  ·  V2 PLACEMENT",
    ]
    centers_x = [-0.60, 0.0, 0.60]
    centers_z = [0.60, 0.0, -0.60]

    def add_label(body, x, z, width=0.505, material=None, y=0.146):
        return _add_text(
            "Preview_Label_" + str(len(preview.objects)), body, 0.0175,
            (x, y, z), (math.pi / 2.0, 0.0, 0.0),
            material or mats["label"], preview, style="sans", target_width=width,
            extrude=0.00035, bevel=0.00008, pil_color="#FFE6AC",
            pil_font_px=110, pil_canvas=(1024, 128),
        )

    for idx, label in enumerate(labels):
        cx = centers_x[idx % 3]
        cz = centers_z[idx // 3]
        bottom = cz - 0.25
        _beveled_box("Preview_Board_%02d" % (idx + 1), (0.560, 0.018, 0.560),
                     (cx, 0.160, cz), mats["board"], preview, bevel=0.010, segments=3)
        for sx in (-1.0, 1.0):
            _plain_box("Preview_FrameV_%02d" % (idx + 1), (0.0014, 0.0014, 0.520),
                       (cx + sx * 0.268, 0.149, cz), mats["board_edge"], preview)
        for sz in (-1.0, 1.0):
            _plain_box("Preview_FrameH_%02d" % (idx + 1), (0.520, 0.0014, 0.0014),
                       (cx, 0.149, cz + sz * 0.268), mats["board_edge"], preview)
        _beveled_box("Preview_Shelf_%02d" % (idx + 1), (0.540, 0.300, 0.012),
                     (cx, 0.020, bottom - 0.006), mats["bench"], preview,
                     bevel=0.003, segments=2)
        add_label(label, cx, cz + 0.242)

    # 01 — true 0.820 m tree, empty socket, lit crown and 0.240 m blob reference frame.
    tree_scale = 0.50
    tree_base = Vector((-0.630, 0.0, 0.350))
    roots, mapping = _clone_hierarchy([objs["hero_tree"]], preview)
    _place_clone(roots[0], tree_base, tree_scale)
    roots, mapping = _clone_hierarchy([objs["tree_socket"]], preview)
    _place_clone(roots[0], tree_base + Vector((0.0, 0.0, 0.820 * tree_scale)), tree_scale)
    _plain_box("Preview_TreeMeasureLine", (0.0015, 0.0015, 0.410),
               (-0.470, 0.140, 0.555), mats["measure"], preview)
    for z in (0.350, 0.470, 0.760):
        _plain_box("Preview_TreeMeasureTick", (0.024, 0.0015, 0.0015),
                   (-0.470, 0.139, z), mats["measure"], preview)
    blob_cx, blob_bottom, blob_w, blob_h = -0.420, 0.350, 0.1025, 0.120
    for sx in (-1.0, 1.0):
        _plain_box("Preview_BlobFrameV", (0.0015, 0.0015, blob_h),
                   (blob_cx + sx * blob_w * 0.5, 0.135, blob_bottom + blob_h * 0.5),
                   mats["measure"], preview)
    for sz in (0.0, 1.0):
        _plain_box("Preview_BlobFrameH", (blob_w, 0.0015, 0.0015),
                   (blob_cx, 0.135, blob_bottom + blob_h * sz), mats["measure"], preview)
    add_label("3.4x", -0.470, 0.610, 0.060, mats["measure"])
    add_label("BLOB 0.240m", blob_cx, 0.322, 0.112, mats["measure"])

    # 02 — two complete meter + physical-button states, independently shaded.
    for j, (fill, hue, press, dx) in enumerate(
            ((0.08, 0.0, 0.0, -0.135), (1.0, 1.0, 1.0, 0.135))):
        roots, mapping = _clone_hierarchy([objs["token_meter"]], preview)
        root = roots[0]
        led_space = next((o for o in _iter_hierarchy(root)
                          if o.name.startswith("TokenMeter_LEDSpace")), None)
        for mat in _duplicate_materials(root):
            nt = mat.node_tree
            if nt and nt.nodes.get("meter_fill") and nt.nodes.get("meter_hue"):
                if nt.animation_data:
                    nt.animation_data_clear()
                nt.nodes["meter_fill"].outputs[0].default_value = fill
                nt.nodes["meter_hue"].outputs[0].default_value = hue
                tex = nt.nodes.get("Texture Coordinate")
                if tex is not None and led_space is not None:
                    tex.object = led_space
        _place_clone(root, (dx, 0.0, 0.440), 0.90, (0.0, 0.0, PROPS["token_meter"]["rot_z"]))

        roots, mapping = _clone_hierarchy([objs["reset_button_base"]], preview)
        _place_clone(roots[0], (dx - 0.095 * 0.90, 0.0, 0.440), 0.90)
        roots, mapping = _clone_hierarchy([objs["reset_button_cap"]], preview)
        cap_root = roots[0]
        for mat in _duplicate_materials(cap_root):
            nt = mat.node_tree
            if nt and nt.nodes.get("button_hue"):
                if nt.animation_data:
                    nt.animation_data_clear()
                nt.nodes["button_hue"].outputs[0].default_value = hue
        _place_clone(cap_root,
                     (dx - 0.095 * 0.90, 0.0, 0.440 + (0.046 + press * -0.016) * 0.90),
                     0.90)
        add_label("1% · RED" if j == 0 else "100% · GREEN", dx, 0.378, 0.120,
                  mats["label_red"] if j == 0 else mats["label_green"])

    # 03 — open red-gold gift with a real cavity and readable foil plaque.
    roots, mapping = _clone_hierarchy([objs["gift_box"]], preview)
    _place_clone(mapping[objs["gift_box"]], (0.580, 0.0, 0.370), 1.25)
    roots, mapping = _clone_hierarchy([objs["gift_lid"]], preview)
    _place_clone(roots[0], (0.695, 0.055, 0.495), 1.25, (0.22, 0.32, -0.42))

    # 04 — both sides of the eight-lobed gold check.
    for j, (dx, yaw) in enumerate(((-0.135, 0.0), (0.135, math.pi))):
        roots, mapping = _clone_hierarchy([objs["gold_check"]], preview)
        _place_clone(roots[0], (-0.60 + dx, 0.0, -0.100), 1.80, (0.0, 0.0, yaw))
        add_label("FRONT" if j == 0 else "BACK", -0.60 + dx, -0.218, 0.070)

    # 05 — emerald reset ribbon.
    roots, mapping = _clone_hierarchy([objs["reset_ribbon"]], preview)
    _place_clone(roots[0], (0.0, 0.0, -0.080), 1.25)

    # 06 — sapphire crystal, gold stair, twin rings and all 96 stars.
    roots, mapping = _clone_hierarchy([objs["step5_cube"]], preview)
    cube_clone = roots[0]
    _place_clone(cube_clone, (0.60, 0.0, -0.070), 1.35, (0.0, 0.0, 0.18))
    for obj in _iter_hierarchy(cube_clone):
        if obj.name.startswith("Step5Cube_Text_") and "Front" not in obj.name:
            # Keep the contact-sheet hero face legible; the real cube retains all four.
            obj.hide_render = True
            obj.hide_viewport = True

    # 07 — empty eight-petal socket versus the permanently lit crown.
    roots, mapping = _clone_hierarchy([objs["tree_socket"]], preview)
    _place_clone(roots[0], (-0.130, 0.0, -0.020), 1.55)
    roots, mapping = _clone_hierarchy([objs["tree_crown"]], preview)
    _place_clone(roots[0], (0.130, 0.0, -0.020), 1.55)
    add_label("EMPTY SOCKET", -0.130, -0.222, 0.120)
    add_label("LIT CROWN", 0.130, -0.222, 0.120, mats["label_gold"] if "label_gold" in mats else mats["label"])

    # 08 — complete 3D title, safely above the tree in story space.
    roots, mapping = _clone_hierarchy([objs["title_group"]], preview)
    _place_clone(roots[0], (0.0, 0.0, -0.660), 0.48)

    # 09 — complete frozen bench placement, uniformly miniaturized.
    s = 0.23
    bench_cx = SPEC.BENCH_BOUNDS["cx"]
    bench_cy = SPEC.BENCH_BOUNDS["cy"]
    bench_w = SPEC.BENCH_BOUNDS["x_max"] - SPEC.BENCH_BOUNDS["x_min"]
    bench_d = SPEC.BENCH_BOUNDS["y_max"] - SPEC.BENCH_BOUNDS["y_min"]
    overview_bottom = -0.845
    _beveled_box("Preview_OverviewBench", (bench_w * s, bench_d * s, 0.012),
                 (0.60, 0.0, overview_bottom + 0.014), mats["bench"], preview,
                 bevel=0.002, segments=2)
    overview_roots = [
        objs["hero_tree"], objs["tree_socket"], objs["tree_crown"], objs["nameplate"],
        objs["token_meter"], objs["reset_button_base"], objs["reset_button_cap"],
        objs["gift_box"], objs["gift_lid"], objs["gold_check"], objs["reset_ribbon"],
        objs["step5_cube"], objs["title_group"],
    ]
    roots, mapping = _clone_hierarchy(overview_roots, preview)
    for original in overview_roots:
        clone = mapping[original]
        p = original.location
        clone.location = (
            0.60 + (p.x - bench_cx) * s,
            (p.y - bench_cy) * s,
            overview_bottom + 0.020 + (p.z - BENCH_Z) * s,
        )
        clone.scale = (s, s, s)
        clone.hide_render = False
        clone.hide_viewport = False

    cam_data = bpy.data.cameras.new("Cam_V2_StagePropsCheck")
    cam = bpy.data.objects.new("Cam_V2_StagePropsCheck", cam_data)
    scene.collection.objects.link(cam)
    cam.location = (0.0, -4.0, 0.85)
    target = Vector((0.0, 0.0, 0.0))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 1.96
    cam_data.lens = 50
    scene.camera = cam

    world = bpy.data.worlds.new("World_V2StagePreview") if not bpy.data.worlds else bpy.data.worlds[0]
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = _srgb("#07101F")
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.42
    _add_area("Preview_KeyWarm", (-2.2, -3.0, 3.6), 600.0, 3.0, (1.0, 0.95, 0.90))
    _add_area("Preview_FillBlue", (2.4, -2.0, 1.8), 350.0, 2.4, (0.55, 0.72, 1.0))
    _add_area("Preview_RimGold", (0.0, 1.8, 2.8), 520.0, 2.2, (1.0, 0.66, 0.30))
    _add_area("Preview_TopSoft", (0.0, -0.5, 4.2), 300.0, 2.8, (1.0, 0.93, 0.80))
    _add_area("Preview_MeterFill", (0.0, -1.6, 0.9), 140.0, 1.4,
              (0.78, 0.90, 1.0), target=(0.0, 0.0, -0.10))

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    try:
        bpy.context.preferences.addons["cycles"].preferences.compute_device_type = "NONE"
    except Exception:
        pass
    scene.cycles.samples = 12
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 8
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 8
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1920
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.12
    scene.render.filepath = os.path.join(OUTPUT_DIR, "v2_stage_props_check.png")
    return preview


def _clear_scene(scene):
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for group in list(bpy.data.node_groups):
        bpy.data.node_groups.remove(group)


if __name__ == "__main__":
    scene = bpy.context.scene
    _clear_scene(scene)
    assets = build_step_stage(scene)
    report = _self_test(assets, scene)
    _setup_preview_v2(scene, assets)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    bpy.ops.render.render(write_still=True)
    report["render"] = {
        "engine": scene.render.engine,
        "device": scene.cycles.device,
        "compute_device_type": bpy.context.preferences.addons["cycles"].preferences.compute_device_type,
        "samples": scene.cycles.samples,
        "view_transform": scene.view_settings.view_transform,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "path": scene.render.filepath,
    }
    print("STEP_STAGE_SELFTEST " + json.dumps(report, ensure_ascii=False, sort_keys=True))
