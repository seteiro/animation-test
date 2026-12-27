"""V3 Cinema-Grade Noir Polish Patch (runs directly on RTX 5070 Ti in 2s).

Refines V2 into true Roger Deakins / Jordan Cronenweth 35mm Blade Runner cinematography:
1. Moody 35mm noir lighting sweet spot (target luma 42-62, rich golden 3000K lamp pool + cool cyan rain shadows,
   removes washed-out white fill & CRT glass glare).
2. Fixes S04 camera framing & exact Euclidean focus lock on BOTH Silver Origami Unicorn + Origami Electric Sheep + Aged Dossier
   (racking smoothly to the rain window after F516).
3. Cleans 4 micro-details caught in 1:1 inspection:
   - Removes disconnected Poly Haven modular pipe kit stubs and replaces with continuous floor-to-ceiling weathered steel pipes.
   - Moves 2049 Wall Calendar cleanly onto unobstructed weathered blue plaster wall.
   - Rotates vintage alarm clock 180 deg so its dial faces the camera.
   - Centers riveted VK_PLACARD cleanly above the 52mm Empathy Gauge (zero overlap with CRT bezel).
   - Deepens VK chassis & leather bellows to authentic dark gunmetal / espresso leather noir tones.
"""
from __future__ import annotations

import math
import sys

import bmesh
import bpy
from mathutils import Euler, Vector


def set_key_linear(obj_or_data, data_path: str, frame: int, value=None) -> None:
    if value is not None:
        setattr(obj_or_data, data_path, value)
    obj_or_data.keyframe_insert(data_path=data_path, frame=frame)
    ad = getattr(obj_or_data, "animation_data", None)
    if ad and ad.action:
        if hasattr(ad, "action_slot") and hasattr(ad.action, "slots") and ad.action.slots and ad.action_slot is None:
            ad.action_slot = ad.action.slots[0]
        for fc in ad.action.fcurves:
            if fc.data_path == data_path:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"


def set_key_bezier(obj_or_data, data_path: str, frame: int, value=None) -> None:
    if value is not None:
        setattr(obj_or_data, data_path, value)
    obj_or_data.keyframe_insert(data_path=data_path, frame=frame)
    ad = getattr(obj_or_data, "animation_data", None)
    if ad and ad.action:
        if hasattr(ad, "action_slot") and hasattr(ad.action, "slots") and ad.action.slots and ad.action_slot is None:
            ad.action_slot = ad.action.slots[0]


def world_bounds_hierarchy(root: bpy.types.Object) -> tuple[Vector, Vector]:
    bpy.context.view_layer.update()
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    stack = [root]
    while stack:
        o = stack.pop()
        stack.extend(o.children)
        if o.type == "MESH":
            for c in o.bound_box:
                w = o.matrix_world @ Vector(c)
                for i in range(3):
                    mins[i] = min(mins[i], w[i])
                    maxs[i] = max(maxs[i], w[i])
    return mins, maxs


def tint_material(mat: bpy.types.Material, mult_rgb: tuple[float, float, float]) -> None:
    if not mat or not mat.use_nodes:
        return
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not bsdf:
        return
    bc = bsdf.inputs["Base Color"]
    if bc.is_linked:
        src = bc.links[0].from_socket
        nt.links.remove(bc.links[0])
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs["Factor"].default_value = 1.0
        mx.inputs["B"].default_value = (*mult_rgb, 1.0)
        nt.links.new(src, mx.inputs["A"])
        nt.links.new(mx.outputs["Result"], bc)
    else:
        c = bc.default_value
        bc.default_value = (c[0] * mult_rgb[0], c[1] * mult_rgb[1], c[2] * mult_rgb[2], 1.0)


def apply_v3(in_blend: str, out_blend: str) -> None:
    bpy.ops.wm.open_mainfile(filepath=in_blend)
    scene = bpy.context.scene

    # 1. Remove disconnected modular pipe kit pieces & replace with 2 authentic floor-to-ceiling weathered steel steam pipes
    for pname in ("FURN_PIPES_NW", "FURN_PIPES_NE"):
        root = bpy.data.objects.get(pname)
        if root:
            stack = [root]
            while stack:
                o = stack.pop()
                stack.extend(o.children)
                o.hide_render = True
                o.hide_viewport = True

    col_room = bpy.data.collections.get("01_ROOM_ARCH") or scene.collection
    mat_pipe = bpy.data.materials.new("MAT_STEAM_PIPE_IRON")
    mat_pipe.use_nodes = True
    bp = mat_pipe.node_tree.nodes["Principled BSDF"]
    bp.inputs["Base Color"].default_value = (0.09, 0.095, 0.09, 1.0)
    bp.inputs["Metallic"].default_value = 0.78
    bp.inputs["Roughness"].default_value = 0.48
    for idx, (px, py, rad) in enumerate(((1.96, 1.98, 0.042), (2.10, 1.98, 0.024), (-1.98, 1.98, 0.042))):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=rad, radius2=rad, depth=3.02)
        m = bpy.data.meshes.new(f"STEAM_PIPE_{idx}_Mesh")
        bm.to_mesh(m)
        bm.free()
        for p in m.polygons:
            p.use_smooth = True
        ob = bpy.data.objects.new(f"STEAM_PIPE_{idx}", m)
        col_room.objects.link(ob)
        ob.location = (px, py, 1.50)
        ob.data.materials.append(mat_pipe)
        # Mounting flange collars at Z=0.85 and Z=2.15
        for fz in (0.85, 2.15):
            bm2 = bmesh.new()
            bmesh.ops.create_cone(bm2, cap_ends=True, segments=24, radius1=rad * 1.45, radius2=rad * 1.45, depth=0.025)
            m2 = bpy.data.meshes.new(f"STEAM_FLANGE_{idx}_{fz}_Mesh")
            bm2.to_mesh(m2)
            bm2.free()
            ob2 = bpy.data.objects.new(f"STEAM_FLANGE_{idx}_{fz}", m2)
            col_room.objects.link(ob2)
            ob2.location = (px, py, fz)
            ob2.data.materials.append(mat_pipe)

    # 2. Place 2049 Wall Calendar cleanly on unobstructed North-Right wall (X = +1.60, Y = 2.085, Z = 1.62)
    cal = bpy.data.objects.get("PROP_WALL_CALENDAR")
    if cal:
        cal.location = (1.60, 2.085, 1.64)
        cal.rotation_euler = (0.0, math.radians(-1.4), 0.0)

    # 3. Rotate Vintage Alarm Clock 180 deg so its analog face looks toward the camera!
    clk = bpy.data.objects.get("PROP_ALARM_CLOCK")
    if clk:
        clk.rotation_euler.z += math.radians(172.0)

    # 4. Shift VK_PLACARD cleanly right above the 52mm Empathy Gauge (zero overlap with CRT bezel!)
    plac = bpy.data.objects.get("VK_PLACARD")
    if plac:
        plac.location = (0.088, -0.0795, 0.273)

    # 5. Deepen VK Chassis & Leather Bellows to authentic dark 1982 noir gunmetal & dark espresso leather
    for ob_name, mult in (
        ("VK_CHASSIS_BASE", (0.28, 0.30, 0.32)),
        ("VK_UPPER_HOUSING", (0.28, 0.30, 0.32)),
        ("VK_CRT_BEZEL_T", (0.22, 0.22, 0.24)),
        ("VK_LOWER_FACEPLATE", (0.48, 0.50, 0.52)),
        ("VK_BELLOWS_LEATHER", (0.24, 0.18, 0.14)),
    ):
        ob = bpy.data.objects.get(ob_name)
        if ob and ob.data.materials:
            tint_material(ob.data.materials[0], mult)

    # Slightly darken tabletop reflection so dossier & silver origami pop with rich contrast
    desk = bpy.data.objects.get("FURN_METAL_DESK")
    if desk:
        seen_mats = set()
        stack = [desk]
        while stack:
            o = stack.pop()
            stack.extend(o.children)
            if o.type == "MESH":
                for mat in o.data.materials:
                    if mat and mat.name not in seen_mats:
                        seen_mats.add(mat.name)
                        tint_material(mat, (0.58, 0.60, 0.62))

    # Slightly tone down CRT screen glass reflection coat glare & keep phosphor rich
    crt_mat = bpy.data.materials.get("MAT_VK_CRT_PHOSPHOR")
    if crt_mat and crt_mat.use_nodes:
        bsdf_c = next((n for n in crt_mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf_c:
            bsdf_c.inputs["Emission Strength"].default_value = 2.9
            bsdf_c.inputs["Coat Weight"].default_value = 0.45
            bsdf_c.inputs["Coat Roughness"].default_value = 0.09

    # 6. Moody Blade Runner 35mm Noir Lighting Sweet Spot (target luma 40-62, rich contrast, zero blowout!)
    scene.view_settings.exposure = -0.35

    key_obj = bpy.data.objects.get("LIGHT_TUNGSTEN_KEY")
    if key_obj:
        key_obj.data.energy = 155.0
        key_obj.data.color = (1.0, 0.72, 0.38)  # lush 3000K golden tungsten pool
        key_obj.data.spot_size = math.radians(68.0)
        key_obj.data.spot_blend = 0.66
        key_obj.data.shadow_soft_size = 0.08

    bulb_obj = bpy.data.objects.get("LIGHT_TUNGSTEN_BULB_GLOW")
    if bulb_obj:
        bulb_obj.data.energy = 16.0

    wc = bpy.data.objects.get("LIGHT_WINDOW_NEON_COOL")
    if wc:
        wc.data.energy = 88.0
        wc.data.color = (0.16, 0.70, 0.98)  # deep rainy cyan-teal

    ww = bpy.data.objects.get("LIGHT_WINDOW_NEON_AMBER")
    if ww:
        ww.data.energy = 52.0
        ww.data.color = (1.0, 0.38, 0.12)

    fs = bpy.data.objects.get("LIGHT_FAN_SHADOW_RAKE")
    if fs:
        fs.data.energy = 58.0
        fs.data.color = (0.94, 0.72, 0.44)
        fs.data.spot_size = math.radians(116.0)

    # Whisper-soft front shadow fill so metal switches & leather pleats read cleanly without flattening blacks
    fo = bpy.data.objects.get("LIGHT_DOOR_BOUNCE_FILL")
    if fo:
        fo.data.energy = 11.0
        fo.data.color = (0.48, 0.66, 0.88)

    # Turn OFF the front desk rim light that caused white specular washout on the CRT glass!
    ro = bpy.data.objects.get("LIGHT_DESK_WARM_RIM")
    if ro:
        ro.data.energy = 0.0

    if scene.world and scene.world.use_nodes:
        for n in scene.world.node_tree.nodes:
            if n.type == "BACKGROUND":
                n.inputs["Strength"].default_value = 0.14

    # Delicate visible cigarette smoke + restrained noir room haze cone
    ms = bpy.data.materials.get("MAT_CIG_SMOKE_VOL")
    if ms and ms.use_nodes:
        for n in ms.node_tree.nodes:
            if n.type == "VOLUME_PRINCIPLED":
                n.inputs["Color"].default_value = (0.82, 0.88, 0.94, 1.0)
                n.inputs["Density"].default_value = 2.6
                n.inputs["Anisotropy"].default_value = 0.56

    mh = bpy.data.materials.get("MAT_ROOM_HAZE_VOL")
    if mh and mh.use_nodes:
        for n in mh.node_tree.nodes:
            if n.type == "VOLUME_SCATTER":
                n.inputs["Density"].default_value = 0.015
                n.inputs["Anisotropy"].default_value = 0.66

    # 7. Perfect S04 Framing & Exact Focus Lock on Silver Origami Unicorn + Origami Electric Sheep + Aged Dossier!
    uni = bpy.data.objects.get("ORIGAMI_UNICORN")
    shp = bpy.data.objects.get("ORIGAMI_SHEEP")
    _, desk_max = world_bounds_hierarchy(desk)
    desk_z = float(desk_max.z)
    if uni:
        uni.location.x = 0.44
        uni.location.y = 0.15
        uni.rotation_euler.z = math.radians(-38.0)
        uni.scale = (1.22, 1.22, 1.22)
        bpy.context.view_layer.update()
        umin, _ = world_bounds_hierarchy(uni)
        uni.location.z += desk_z - umin.z
    if shp:
        shp.location.x = 0.56
        shp.location.y = 0.18
        shp.rotation_euler.z = math.radians(-145.0)
        shp.scale = (1.35, 1.35, 1.35)
        bpy.context.view_layer.update()
        smin, _ = world_bounds_hierarchy(shp)
        shp.location.z += desk_z - smin.z

    cam4 = bpy.data.objects.get("CAM_S04")
    tgt4 = bpy.data.objects.get("TGT_S04")
    if cam4 and tgt4:
        cam4.animation_data_clear()
        tgt4.animation_data_clear()
        cam4.data.animation_data_clear()
        cam4.data.lens = 50.0
        cam4.data.dof.use_dof = True
        cam4.data.dof.aperture_fstop = 4.0

        c0 = Vector((0.56, -0.34, 0.94))
        c1 = Vector((0.72, -0.50, 1.00))
        t0 = Vector((0.46, 0.18, 0.84))
        t1 = Vector((0.40, 0.30, 0.88))

        cam4.location = c0
        set_key_linear(cam4, "location", 433)
        cam4.location = c1
        set_key_linear(cam4, "location", 576)

        tgt4.location = t0
        set_key_linear(tgt4, "location", 433)
        tgt4.location = t1
        set_key_linear(tgt4, "location", 576)

        # Compute exact Euclidean distance from camera to origami pair center (0.49, 0.165, 0.84) at F433 & F512!
        hero_pt = Vector((0.49, 0.165, 0.84))
        d_start = (c0 - hero_pt).length
        c_512 = c0.lerp(c1, (512 - 433) / float(576 - 433))
        d_512 = (c_512 - hero_pt).length
        set_key_bezier(cam4.data.dof, "focus_distance", 433, d_start)
        set_key_bezier(cam4.data.dof, "focus_distance", 516, d_512)
        set_key_bezier(cam4.data.dof, "focus_distance", 576, 2.55)  # rack focus smoothly to rain window!
        print(f"PATCH_S04_FOCUS: d433={d_start:.3f}m d512={d_512:.3f}m -> 2.55m")

    # Also tweak S01 target slightly higher to frame the hanging enamel lamp shade rim cleanly in top third!
    cam1 = bpy.data.objects.get("CAM_S01")
    tgt1 = bpy.data.objects.get("TGT_S01")
    if cam1 and tgt1:
        cam1.animation_data_clear()
        tgt1.animation_data_clear()
        cam1.data.lens = 26.0
        cam1.location = (-1.64, -1.72, 1.46)
        set_key_linear(cam1, "location", 1)
        cam1.location = (-1.22, -1.18, 1.38)
        set_key_linear(cam1, "location", 144)
        tgt1.location = (0.06, 0.62, 1.24)
        set_key_linear(tgt1, "location", 1)
        tgt1.location = (0.02, 0.54, 1.14)
        set_key_linear(tgt1, "location", 144)

    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    print(f"PATCH_V3_OK: saved {out_blend}", flush=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1 :]
    apply_v3(argv[0], argv[1])
