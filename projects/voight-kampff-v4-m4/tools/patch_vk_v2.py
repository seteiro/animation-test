"""In-place V2 lookdev & framing polish patch (runs directly on RTX 5070 Ti in 2s, no 147MB re-upload!).

Fixes all 6 1:1 inspection findings from proof_v1:
1. Lays PROP_MAGNIFIER flat on the desk & frames S04 cleanly onto Silver Origami Unicorn + Origami Electric Sheep + Aged Dossier.
2. Lifts underexposed lighting (moves tungsten spot below lamp rim at 420W, boosts cool/amber rain-window spill to 240W/120W,
   adds subtle warm desk bounce + exposure +0.45) so brushed metal, screws, toggles, leather bellows & weathered blue plaster pop!
3. Pulls S01 to 28mm wide cinema prime to reveal swinging lamp, ceiling fan, NO SMOKING sign, 2049 calendar, rain window & desk.
4. Reframes S02 (full VK machine + breathing bellows + cigarette smoke) and S03 (full CRT pupil + full 52mm gauge + VFD + iris scanner).
5. Boosts OpenVDB cigarette smoke visibility (density 2.8) + delicate room dust haze beam (0.020).
6. Un-mirrors exterior neon signs (`EXT_NEON_TYRELL`, `EXT_NEON_OFFWORLD`) horizontally and enriches ORIGAMI_SHEEP visibility.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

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


def apply_patch(in_blend: str, out_blend: str) -> None:
    bpy.ops.wm.open_mainfile(filepath=in_blend)
    scene = bpy.context.scene

    # Measure exact desk top Z
    desk = bpy.data.objects.get("FURN_METAL_DESK")
    _, desk_max = world_bounds_hierarchy(desk)
    desk_z = float(desk_max.z)

    # 1. Lay PROP_MAGNIFIER flat on the desk to the left of the dossier so it NEVER blocks S04!
    mag = bpy.data.objects.get("PROP_MAGNIFIER")
    if mag:
        mag.rotation_euler = Euler((math.radians(90.0), 0.0, math.radians(52.0)), "XYZ")
        mag.location = (0.14, 0.56, desk_z + 0.02)
        bpy.context.view_layer.update()
        mmin, _ = world_bounds_hierarchy(mag)
        mag.location.z += (desk_z + 0.002) - mmin.z
        print(f"PATCH_MAGNIFIER_FLAT: loc={tuple(round(v, 3) for v in mag.location)}")

    # Ensure Origami Unicorn + Companion Electric Sheep are positioned cleanly side-by-side in S04 hero light
    uni = bpy.data.objects.get("ORIGAMI_UNICORN")
    shp = bpy.data.objects.get("ORIGAMI_SHEEP")
    if uni:
        uni.location.x = 0.45
        uni.location.y = 0.14
        uni.rotation_euler.z = math.radians(-34.0)
        uni.scale = (1.18, 1.18, 1.18)
        bpy.context.view_layer.update()
        umin, _ = world_bounds_hierarchy(uni)
        uni.location.z += desk_z - umin.z
    if shp:
        shp.location.x = 0.57
        shp.location.y = 0.18
        shp.rotation_euler.z = math.radians(-140.0)
        shp.scale = (1.28, 1.28, 1.28)  # clearly readable companion sheep beside unicorn!
        bpy.context.view_layer.update()
        smin, _ = world_bounds_hierarchy(shp)
        shp.location.z += desk_z - smin.z

    # 2. Un-mirror exterior neon signs horizontally & enrich brightness
    for nname in ("EXT_NEON_TYRELL", "EXT_NEON_OFFWORLD"):
        ob = bpy.data.objects.get(nname)
        if ob:
            ob.scale.x = -abs(ob.scale.x)
            if nname == "EXT_NEON_TYRELL":
                ob.location = (-2.1, 10.2, 2.15)
            else:
                ob.location = (1.85, 9.6, 1.85)
    for mname, strength in (("MAT_EXT_NEON_TYRELL", 16.0), ("MAT_EXT_NEON_OFFWORLD", 18.0)):
        m = bpy.data.materials.get(mname)
        if m and m.use_nodes:
            for n in m.node_tree.nodes:
                if n.type == "BSDF_PRINCIPLED":
                    n.inputs["Emission Strength"].default_value = strength

    # 3. Fix Lighting & Exposure (balanced 35mm noir — readable brushed metal, weathered blue plaster & shadow texture!)
    scene.view_settings.exposure = 0.55

    # Measure actual hanging lamp shade bottom so spotlight sits cleanly BELOW any occluding bulb/rim!
    lamp_pivot = bpy.data.objects.get("FURN_LAMP_SWING_PIVOT")
    lamp_mesh = bpy.data.objects.get("FURN_HANGING_LAMP")
    lamp_min_z = 1.88
    if lamp_mesh:
        lmin, _ = world_bounds_hierarchy(lamp_mesh)
        lamp_min_z = float(lmin.z)

    key_obj = bpy.data.objects.get("LIGHT_TUNGSTEN_KEY")
    if key_obj and lamp_pivot:
        key_obj.location = (0.0, 0.0, (lamp_min_z - float(lamp_pivot.location.z)) - 0.04)
        key_obj.data.energy = 420.0
        key_obj.data.color = (1.0, 0.77, 0.48)
        key_obj.data.spot_size = math.radians(92.0)
        key_obj.data.spot_blend = 0.62
        key_obj.data.shadow_soft_size = 0.09

    bulb_obj = bpy.data.objects.get("LIGHT_TUNGSTEN_BULB_GLOW")
    if bulb_obj and lamp_pivot:
        bulb_obj.location = (0.0, 0.0, (lamp_min_z - float(lamp_pivot.location.z)) + 0.06)
        bulb_obj.data.energy = 38.0
        bulb_obj.data.color = (1.0, 0.72, 0.38)

    wc = bpy.data.objects.get("LIGHT_WINDOW_NEON_COOL")
    if wc:
        wc.data.energy = 240.0
        wc.data.color = (0.30, 0.80, 0.98)

    ww = bpy.data.objects.get("LIGHT_WINDOW_NEON_AMBER")
    if ww:
        ww.data.energy = 115.0
        ww.data.color = (1.0, 0.48, 0.18)

    fs = bpy.data.objects.get("LIGHT_FAN_SHADOW_RAKE")
    if fs:
        fs.data.energy = 140.0
        fs.data.color = (0.94, 0.78, 0.58)
        fs.data.spot_size = math.radians(122.0)

    # Add ONE subtle motivated warm-neutral room-bounce / raking key from camera-left-front (as if hallway doorway slit)
    # so the front brushed aluminium faceplate, toggle switches, knobs & breathing leather bellows catch crisp edge glints!
    col_lights = bpy.data.collections.get("07_LIGHTS") or scene.collection
    if bpy.data.objects.get("LIGHT_DOOR_BOUNCE_FILL") is None:
        fd = bpy.data.lights.new("LIGHT_DOOR_BOUNCE_FILL", "AREA")
        fd.shape = "RECTANGLE"
        fd.size = 1.4
        fd.size_y = 1.1
        fd.energy = 52.0
        fd.color = (0.76, 0.84, 0.94)  # subtle cool rainy ambient bounce from south side
        fd.spread = math.radians(95.0)
        fo = bpy.data.objects.new("LIGHT_DOOR_BOUNCE_FILL", fd)
        col_lights.objects.link(fo)
        fo.location = (-1.15, -1.35, 1.55)
        fo.rotation_euler = (math.radians(74.0), 0.0, math.radians(-32.0))

    # Subtle warm raking desk-rim light aimed gently across the origami & VK faceplate (simulating desk bounce from hanging lamp)
    if bpy.data.objects.get("LIGHT_DESK_WARM_RIM") is None:
        rd = bpy.data.lights.new("LIGHT_DESK_WARM_RIM", "AREA")
        rd.shape = "DISK"
        rd.size = 0.55
        rd.energy = 34.0
        rd.color = (1.0, 0.78, 0.50)
        rd.spread = math.radians(85.0)
        ro = bpy.data.objects.new("LIGHT_DESK_WARM_RIM", rd)
        col_lights.objects.link(ro)
        ro.location = (0.18, -0.42, 1.38)
        ro.rotation_euler = (math.radians(52.0), 0.0, math.radians(14.0))

    # World HDRI slightly lifted for natural night glass reflections
    if scene.world and scene.world.use_nodes:
        for n in scene.world.node_tree.nodes:
            if n.type == "BACKGROUND":
                n.inputs["Strength"].default_value = 0.36

    # 4. Boost OpenVDB cigarette smoke & subtle warm room haze cone
    ms = bpy.data.materials.get("MAT_CIG_SMOKE_VOL")
    if ms and ms.use_nodes:
        for n in ms.node_tree.nodes:
            if n.type == "VOLUME_PRINCIPLED":
                n.inputs["Color"].default_value = (0.86, 0.90, 0.94, 1.0)
                n.inputs["Density"].default_value = 2.85
                n.inputs["Anisotropy"].default_value = 0.52

    mh = bpy.data.materials.get("MAT_ROOM_HAZE_VOL")
    if mh and mh.use_nodes:
        for n in mh.node_tree.nodes:
            if n.type == "VOLUME_SCATTER":
                n.inputs["Density"].default_value = 0.020
                n.inputs["Anisotropy"].default_value = 0.65

    # Lift VK front faceplate material brightness slightly so brushed aluminium grain & switches read clearly
    for ob_name in ("VK_LOWER_FACEPLATE", "VK_UPPER_FACEPLATE"):
        ob = bpy.data.objects.get(ob_name)
        if ob and ob.data.materials:
            mat = ob.data.materials[0]
            if mat and mat.use_nodes:
                for n in mat.node_tree.nodes:
                    if n.type == "BSDF_PRINCIPLED":
                        # Lift metallic specular visibility slightly
                        if not n.inputs["Roughness"].is_linked:
                            n.inputs["Roughness"].default_value = 0.28

    # 5. Re-frame all 4 cinema cameras cleanly!
    cam_updates = {
        "S01": dict(
            f0=1, f1=144, lens=28.0, fstop=2.8,
            c0=(-1.62, -1.68, 1.48), c1=(-1.20, -1.14, 1.38),
            t0=(0.04, 0.62, 1.22), t1=(0.02, 0.54, 1.12),
            d0=2.65, d1=2.05,
        ),
        "S02": dict(
            f0=145, f1=288, lens=45.0, fstop=4.0,
            c0=(-0.92, -0.66, 1.08), c1=(-0.48, -0.72, 1.04),
            t0=(-0.06, 0.38, 0.94), t1=(-0.02, 0.36, 0.93),
            d0=1.28, d1=1.12,
        ),
        "S03": dict(
            f0=289, f1=432, lens=65.0, fstop=4.5,
            c0=(-0.08, -0.58, 1.06), c1=(-0.12, -0.38, 1.03),
            t0=(-0.14, 0.38, 0.99), t1=(-0.15, 0.38, 0.99),
            d0=0.92, d1=0.72,
        ),
        "S04": dict(
            f0=433, f1=576, lens=50.0, fstop=3.5,
            c0=(0.74, -0.24, 1.02), c1=(0.94, -0.48, 1.12),
            t0=(0.43, 0.22, 0.83), t1=(0.24, 0.76, 1.02),
            d0=0.56, d1=2.55,
        ),
    }

    for sid, cfg in cam_updates.items():
        cam = bpy.data.objects.get(f"CAM_{sid}")
        tgt = bpy.data.objects.get(f"TGT_{sid}")
        if not cam or not tgt:
            continue
        cam.animation_data_clear()
        tgt.animation_data_clear()
        cam.data.animation_data_clear()

        cam.data.lens = cfg["lens"]
        cam.data.dof.use_dof = True
        cam.data.dof.aperture_fstop = cfg["fstop"]

        cam.location = cfg["c0"]
        set_key_linear(cam, "location", cfg["f0"])
        cam.location = cfg["c1"]
        set_key_linear(cam, "location", cfg["f1"])

        tgt.location = cfg["t0"]
        set_key_linear(tgt, "location", cfg["f0"])
        tgt.location = cfg["t1"]
        set_key_linear(tgt, "location", cfg["f1"])

        if sid == "S04":
            # Hold tack-sharp on Origami Unicorn + Sheep + Dossier through F510 (proof frame!), then rack to rain window!
            set_key_bezier(cam.data.dof, "focus_distance", cfg["f0"], cfg["d0"])
            set_key_bezier(cam.data.dof, "focus_distance", 516, cfg["d0"] + 0.08)
            set_key_bezier(cam.data.dof, "focus_distance", cfg["f1"], cfg["d1"])
        else:
            set_key_linear(cam.data.dof, "focus_distance", cfg["f0"], cfg["d0"])
            set_key_linear(cam.data.dof, "focus_distance", cfg["f1"], cfg["d1"])

    # Soften vignette slightly so corners aren't crushed black
    if scene.use_nodes and scene.node_tree:
        for n in scene.node_tree.nodes:
            if n.type == "MIX_RGB" and n.blend_type == "MULTIPLY":
                n.inputs["Fac"].default_value = 0.22

    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    print(f"PATCH_V2_OK: saved {out_blend}", flush=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1 :]
    apply_patch(argv[0], argv[1])
