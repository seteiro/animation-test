# ============================================================================
#  world_spec.py — 《圣诞老人的百年玩具工坊》共享空间契约 (Blender 4.3, 单位: 米, Z向上)
# ============================================================================
import bpy

BLENDER_BIN = "/Applications/Blender.app/Contents/MacOS/Blender"
FPS = 24
FRAMES = 240  # 10 秒电影长镜头

ROOM = {
    "x_min": -3.2, "x_max": 3.2,
    "y_min": -2.8, "y_max": 3.2,
    "z_min": 0.0,  "z_max": 3.3,
}

FIREPLACE = {
    "cx": -1.65, "cy": 2.82, "z0": 0.0,
    "w": 1.65, "d": 0.72, "mantel_z": 1.28,
}

WINDOW = {
    "cx": 0.75, "y": 3.20, "z_bot": 1.05, "z_top": 2.65, "w": 1.85,
}

WORKBENCH = {
    "cx": -0.15, "cy": 0.45,
    "w": 2.15, "d": 0.96, "top_z": 0.82,
}

TREE = {
    "cx": 2.25, "cy": 2.10, "z0": 0.0, "height": 2.55, "base_r": 0.82,
}


def ensure_collection(name, parent=None):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def link_obj(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
    return obj


def set_smooth(obj, angle_deg=35.0):
    if obj.type != "MESH" or not obj.data:
        return
    for p in obj.data.polygons:
        p.use_smooth = True
