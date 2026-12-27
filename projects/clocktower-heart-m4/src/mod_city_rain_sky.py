#!/usr/bin/env python3
"""CLOCK-CITY-SKY-03 — 窗外雨夜都市天际线（多米诺熄灯 / 金色重燃）+ 细雨云散星空。

导出 API
--------
    build_city_rain_sky(scene) -> dict
        collection      : bpy.types.Collection  ("City_Rain_Sky")
        districts       : {"District_0": obj, ... "District_3": obj}   (由近到远，各一个合并 Mesh)
        district_info   : 每区楼数 / 纵深范围 / 材质 / power 节点
        rain_objs       : [Rain_Layer_0_Near, Rain_Layer_1_Mid, Rain_Layer_2_Far]
        lights          : {"moon_rim": Sky_MoonRim, "dawn_gold": Sky_DawnGold, "city_glow": City_GlowFill}
        nodes           : {"district_powers": [Value×4], "sky_clear_fac": Value,
                           "city_glow_fac": Value, "rain_opacity": Value,
                           "city_time": Value, "sky_time": Value}
        world           : 动态夜空 World（本模块会接管 scene.world）
        building_count  : 楼体总数
        top_z_range     : 设计楼顶高度范围（应落在 [CITY_MIN_TOP_Z, CITY_TOP_Z] = [2.40, 9.30]）

设计要点（对标 refs/concept_4panel.jpg）
--------------------------------------
* 4 个纵深城区 District_0..3（Y 16→96 m），170+ 座欧式尖顶 / 古典塔楼 / 现代楼宇剪影。
  楼顶（含尖塔尖）按 **Act 4 主镜头透视** 换算成钟面投影带 z_w ∈ [1.87, 2.12] m
  （齿轮群遮挡上沿 ≈1.82 之上、钟面中线 2.35 之下），近低远高阶梯 → 近景 top ≈ 2.6~3.4 m、
  中景 ≈ 3.9~5.4 m、远景 ≈ 6.1~9.3 m；钟面上方恰好留出 55% 给明月 / 繁星 / 金色云隙。
* 每区一个独立材质 + 独立 Shader `Value` 节点 `district_power_i`（零 Python Driver）：
  f1..211 暖灯闪烁 → f212..272 多米诺逐区闪灭 → f273..569 全城死寂 → f570..648 金色浪潮重燃。
* 窗灯为纯 Shader 程序化点阵（UV 网格 + White Noise 随机熄灭掩码 + 逐窗微闪烁），
  `mat.cycles.emission_sampling = 'NONE'`，仅对相机 / 透射光线可见，绝不产生噪点。
* 细雨仅存在于钟面窗外 Y ∈ [4.6, 12.0] m（≤2.5 mm 冷银斜雨丝，不透明度 0.16），
  f1..540 循环下落，f545..580 渐隐，f582 起彻底隐藏。
* World 着色器：f1..540 靛蓝风暴云 → f560..660 乌云自视野中心优雅散开，露出深蓝夜空、
  璀璨星点、月晕与地平线一抹金色破晓。
* 额外提供 `City_GlowFill`（窗外暖色面光，随停电熄灭 / 随重燃增强）让室内也感受到全城灯火。

集成注意
--------
* 色彩按 `Standard` 视图变换调校（导演规格）；换 AgX 仍成立但饱和度会降低。
* 楼体 / 天空 / 雨丝均对 `Is Camera Ray` 与 `Is Transmission Ray` 可见，因此真实 Glass 钟窗也能透出。
* 灯光对象已关闭 `visible_transmission`（面光另关 `visible_glossy`），避免透过真实 Glass 时多出假光斑。

自测（纯 CPU）
--------------
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
        --python-exit-code 1 -P src/mod_city_rain_sky.py [-- --no-render]
"""
from __future__ import annotations

import math
import os
import random
import sys
import tempfile

sys.dont_write_bytecode = True  # 绝不向 src/ 写入 __pycache__

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import film_spec as FS  # noqa: E402

try:
    import bpy
    from mathutils import Vector
except ImportError:  # 允许在 Blender 之外做 py_compile / 纯 Python 导入
    bpy = None
    Vector = None


# ---------------------------------------------------------------------------
# 契约常量（全部来自 film_spec.CITY_CONTRACT）
# ---------------------------------------------------------------------------
COLLECTION_NAME = "City_Rain_Sky"
WORLD_NAME = "ClockCitySky_World"
FACADE_GROUP_NAME = "CityFacade"

CITY_Y0, CITY_Y1 = (float(v) for v in FS.CITY_CONTRACT["y_range"])   # 16.0 .. 96.0
CITY_BASE_Z = float(FS.CITY_CONTRACT["base_z"])                      # -14.0
CITY_TOP_Z = 9.30                               # 远景楼顶上限（Act 4 主镜头投影 z_w ≈ 2.12 → 上方留 55% 天空）
CITY_MIN_TOP_Z = 2.40                           # 近景楼顶下限
N_DISTRICTS = int(FS.CITY_CONTRACT["districts"])                     # 4
DISTRICT_NAMES = tuple(f"District_{i}" for i in range(N_DISTRICTS))

# 城区纵深分带（由近到远）与每带内的排布
DISTRICT_BANDS = ((16.0, 30.0), (30.0, 50.0), (50.0, 72.0), (72.0, 96.0))
DISTRICT_ROWS = (
    (19.3, 25.6),
    (33.2, 39.2, 45.2),
    (53.4, 59.4, 65.4),
    (75.4, 81.2, 87.0, 92.6),
)
DISTRICT_SPACING = (5.2, 4.9, 4.5, 4.2)          # 横向楼距（米）
DISTRICT_DEPTH = ((3.0, 3.8), (3.0, 4.2), (3.0, 4.2), (3.0, 4.2))
FAN_K = 1.90                                      # 扇形覆盖系数（覆盖斜向机位视野）
FAN_TAN = 0.345                                   # 钟窗对相机张角的正切（2.30 / 6.67）

# --- 主镜头透视基准（把楼顶“设计投影”到钟面墙上的目标高度带）-------------------
# build_film.CAM_ACTS["A04_rekindle"] 在 f684 的机位 (0, -4.13, 1.455)；钟面墙 Y = 4.20、
# 圆心 z = 2.35、半径 2.30。齿轮群（Y = 1.28 / 1.62）齿顶投影到钟面的遮挡上沿 ≈ z_w 1.82
# （中间竖带），两侧 Giant_L2 / Giant_2 更高 → 城市必须落在 1.82 之上才真正可见。
PROJ_CAM_Y, PROJ_CAM_Z = -4.13, 1.455
PROJ_WALL_Y = float(FS.STAGE_CONTRACT["clock_wall_y"])            # 4.20
SKYLINE_PROJ_LO, SKYLINE_PROJ_HI = 1.83, 2.14                     # 天际线在钟面上的目标带（m）
# 钟面 z ∈ [0.05, 4.65] → 最高楼顶 2.12 时上方天空占比 (4.65 - 2.12) / 4.60 = 55.0%


def _top_for_projection(y, f):
    """纵深 y 处、钟面投影落在 z_w = LO + f·(HI-LO) 的楼顶世界高度（近低远高阶梯）。

    f = 0 →  带底（近景，矮）；f = 1 → 带顶（远景，高）。
    Act 4 f684：z_w = 1.455 + (top - 1.455) · (4.20 + 4.13) / (y + 4.13)
    """
    f = min(max(float(f), 0.0), 1.0)
    z_wall = SKYLINE_PROJ_LO + (SKYLINE_PROJ_HI - SKYLINE_PROJ_LO) * f
    return PROJ_CAM_Z + (z_wall - PROJ_CAM_Z) * (y - PROJ_CAM_Y) / (PROJ_WALL_Y - PROJ_CAM_Y)

# 灯光功率时间轴
POWER_ON = 1.0
POWER_OFF = 0.02
POWER_REKINDLE = 1.75
BLACKOUT_WINDOWS = ((212, 224), (226, 240), (242, 256), (258, 272))
REKINDLE_STARTS = (570, 590, 610, 630)
REKINDLE_SETTLE = 18

# 细雨
RAIN_Y_MIN, RAIN_Y_MAX = 4.6, 12.0
RAIN_LOOP_H = 10.0
RAIN_WIDTH_MAX = 0.0025
RAIN_OPACITY = 0.16
RAIN_EMIT = 2.6
RAIN_FADE = ((1, 1.0), (545, 1.0), (580, 0.0), (582, 0.0))
RAIN_HIDE_FRAME = 582
RAIN_LAYERS = (
    # name, y0, y1, 每个循环周期的雨丝数, 循环帧数, 斜率(dx/dz), seed
    ("Rain_Layer_0_Near", 4.60, 6.40, 220, 16, 0.13, 1101),
    ("Rain_Layer_1_Mid", 6.30, 8.90, 280, 20, 0.15, 2203),
    ("Rain_Layer_2_Far", 8.80, 12.00, 340, 24, 0.17, 3307),
)

# 天空
SKY_CLEAR_KEYS = ((1, 0.0), (560, 0.0), (660, 1.0), (720, 1.0))
CITY_GLOW_KEYS = ((1, 1.0), (211, 1.0), (272, 0.0), (569, 0.0), (648, POWER_REKINDLE), (720, POWER_REKINDLE))
TIME_KEYS = ((1, 1.0), (720, 720.0))

# 赛璐璐楼体配色（线性空间）
CELL_W, CELL_H = 0.52, 0.72          # 窗格（米）
WINDOW_GAIN = 2.0
WINDOW_GAIN_MAX = 2.0               # 窗灯增益软上限（保持暖金色相）
KEY_DIR = (0.55, -0.35, 0.75)        # 楼体赛璐璐主光方向（月光自右后上方掠过）


# ---------------------------------------------------------------------------
# 关键帧工具（纯关键帧，零 Driver；兼容 Blender 4.3 / 4.4+ Slotted Actions）
# ---------------------------------------------------------------------------
def _fcurves_of(id_block):
    ad = getattr(id_block, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    if hasattr(act, "layers") and act.layers:
        out = []
        for layer in act.layers:
            for strip in layer.strips:
                try:
                    cb = strip.channelbag(ad.action_slot)
                except Exception:
                    cb = None
                if cb:
                    out.extend(cb.fcurves)
        return out
    return list(getattr(act, "fcurves", []))


def _key_socket(sock, keys, default_interp="LINEAR"):
    """给节点插槽（Value 节点输出）打关键帧。keys = [(frame, value[, interp]), ...]"""
    for k in keys:
        sock.default_value = float(k[1])
        sock.keyframe_insert("default_value", frame=int(k[0]))
    path = sock.path_from_id("default_value")
    interp_by_frame = {int(k[0]): (k[2] if len(k) > 2 else default_interp) for k in keys}
    for fc in _fcurves_of(sock.id_data):
        if fc.data_path != path:
            continue
        for kp in fc.keyframe_points:
            fr = int(round(kp.co[0]))
            if fr in interp_by_frame:
                kp.interpolation = interp_by_frame[fr]
        fc.update()


def _key_prop(id_block, prop, keys, default_interp="LINEAR", index=-1):
    """给任意 ID 属性打关键帧。keys = [(frame, value[, interp]), ...]"""
    for k in keys:
        setattr(id_block, prop, k[1])
        id_block.keyframe_insert(prop, frame=int(k[0]), index=index)
    interp_by_frame = {int(k[0]): (k[2] if len(k) > 2 else default_interp) for k in keys}
    for fc in _fcurves_of(id_block):
        if fc.data_path != prop:
            continue
        for kp in fc.keyframe_points:
            fr = int(round(kp.co[0]))
            if fr in interp_by_frame:
                kp.interpolation = interp_by_frame[fr]
        fc.update()


def _power_keys(i):
    """第 i 城区的灯光功率关键帧：暖灯 → 闪灭 → 死寂 → 金色重燃。"""
    fs, fe = BLACKOUT_WINDOWS[i]
    n = fe - fs
    flicker = (1.0, 0.30, 0.85, 0.18, 0.60, 0.12, 0.40, POWER_OFF)
    keys = [(1, POWER_ON, "CONSTANT"), (fs, POWER_ON, "CONSTANT")]
    for k, v in enumerate(flicker[1:], start=1):
        keys.append((fs + int(round(k * n / (len(flicker) - 1))), v, "CONSTANT"))
    rs = REKINDLE_STARTS[i]
    keys.append((rs, POWER_OFF, "LINEAR"))
    keys.append((rs + 4, POWER_REKINDLE * 1.20, "LINEAR"))      # 金色浪涌过冲 (2.10)
    keys.append((rs + 10, POWER_REKINDLE * 0.84, "LINEAR"))     # 回落 (1.47)
    keys.append((rs + REKINDLE_SETTLE, POWER_REKINDLE, "LINEAR"))
    keys.append((720, POWER_REKINDLE, "LINEAR"))
    return keys


# ---------------------------------------------------------------------------
# 极简节点图构建器
# ---------------------------------------------------------------------------
class _NT:
    def __init__(self, tree):
        self.t = tree
        self.N = tree.nodes
        self.L = tree.links
        self._i = 0

    def new(self, typ, **props):
        n = self.N.new(typ)
        for k, v in props.items():
            setattr(n, k, v)
        n.location = (190 * (self._i // 7), -190 * (self._i % 7))
        self._i += 1
        return n

    def link(self, a, b):
        self.L.new(a, b)

    def set(self, sock, val):
        if isinstance(val, bpy.types.NodeSocket):
            self.L.new(val, sock)
        elif isinstance(val, (tuple, list)):
            if sock.type == "RGBA" and len(val) == 3:
                sock.default_value = (val[0], val[1], val[2], 1.0)
            else:
                sock.default_value = val
        else:
            sock.default_value = val

    def value(self, name, v):
        n = self.new("ShaderNodeValue")
        n.name = name
        n.label = name
        n.outputs[0].default_value = float(v)
        return n

    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.new("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.set(n.inputs[0], a)
        if b is not None:
            self.set(n.inputs[1], b)
        if c is not None:
            self.set(n.inputs[2], c)
        return n.outputs[0]

    def vmath(self, op, a, b=None, scale=None):
        n = self.new("ShaderNodeVectorMath", operation=op)
        self.set(n.inputs[0], a)
        if b is not None:
            self.set(n.inputs[1], b)
        if scale is not None:
            self.set(n.inputs["Scale"], scale)
        return n

    def mix_rgb(self, fac, a, b, blend="MIX"):
        n = self.new("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        self.set(n.inputs[0], fac)      # Factor_Float
        self.set(n.inputs[6], a)        # A_Color
        self.set(n.inputs[7], b)        # B_Color
        return n.outputs[2]             # Result_Color

    def map_range(self, value, fmin, fmax, tmin, tmax, interp="LINEAR", clamp=True):
        n = self.new("ShaderNodeMapRange", interpolation_type=interp, clamp=clamp)
        self.set(n.inputs["Value"], value)
        self.set(n.inputs["From Min"], fmin)
        self.set(n.inputs["From Max"], fmax)
        self.set(n.inputs["To Min"], tmin)
        self.set(n.inputs["To Max"], tmax)
        return n.outputs[0]

    def ramp(self, fac, stops, interp="LINEAR"):
        n = self.new("ShaderNodeValToRGB")
        cr = n.color_ramp
        cr.interpolation = interp
        els = cr.elements
        while len(els) < len(stops):
            els.new(1.0)
        for e, (p, c) in zip(els, stops):
            e.position = float(p)
            e.color = (c[0], c[1], c[2], 1.0)
        self.set(n.inputs[0], fac)
        return n.outputs[0]

    def sep_xyz(self, v):
        n = self.new("ShaderNodeSeparateXYZ")
        self.set(n.inputs[0], v)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def sep_col(self, c):
        n = self.new("ShaderNodeSeparateColor")
        self.set(n.inputs[0], c)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def comb_xyz(self, x, y, z):
        n = self.new("ShaderNodeCombineXYZ")
        self.set(n.inputs[0], x)
        self.set(n.inputs[1], y)
        self.set(n.inputs[2], z)
        return n.outputs[0]

    def color_scale(self, col, fac):
        """返回 col * fac（颜色 × 标量插槽）。"""
        n = self.vmath("SCALE", tuple(col), scale=fac)
        return n.outputs["Vector"]


# ---------------------------------------------------------------------------
# 楼体网格构建器（每个城区合并为一个 Mesh）
# ---------------------------------------------------------------------------
def _poly_normal(pts):
    nx = ny = nz = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0, z0 = pts[i]
        x1, y1, z1 = pts[(i + 1) % n]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    return (nx, ny, nz)


class _MB:
    """收集顶点 / 面 / UV / 角点属性；支持每栋楼的局部坐标 + 偏航旋转。"""

    def __init__(self):
        self.verts = []
        self.faces = []
        self.uvs = []
        self.cols = []
        self._cx = 0.0
        self._cy = 0.0
        self._c = 1.0
        self._s = 0.0

    def set_xf(self, cx, cy, yaw_deg):
        self._cx, self._cy = float(cx), float(cy)
        a = math.radians(yaw_deg)
        self._c, self._s = math.cos(a), math.sin(a)

    def _xf(self, p):
        x, y, z = p
        return (x * self._c - y * self._s + self._cx, x * self._s + y * self._c + self._cy, z)

    def face(self, pts, uvs, col, outward):
        n = _poly_normal(pts)
        if n[0] * outward[0] + n[1] * outward[1] + n[2] * outward[2] < 0.0:
            pts = list(pts)[::-1]
            uvs = list(uvs)[::-1]
        base = len(self.verts)
        self.verts.extend(self._xf(p) for p in pts)
        self.faces.append(tuple(range(base, base + len(pts))))
        self.uvs.append(list(uvs))
        # 种子量化为整数（0..255+），避免 Cycles 角点插值的浮点微差让 White Noise 哈希逐像素跳变
        qcol = (float(round(col[0] * 255.0)), float(round(col[1] * 255.0)), float(col[2]), float(col[3]))
        self.cols.append(tuple(qcol for _ in pts))              # 每个角点一份属性

    def to_object(self, name, mat, coll):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.verts, [], self.faces)
        uvl = me.uv_layers.new(name="UVMap")
        uvl.data.foreach_set("uv", [c for f in self.uvs for uv in f for c in uv])
        ca = me.color_attributes.new(name="city_attr", type="FLOAT_COLOR", domain="CORNER")
        ca.data.foreach_set("color", [v for f in self.cols for col in f for v in col])
        me.materials.append(mat)
        me.update()
        ob = bpy.data.objects.new(name, me)
        coll.objects.link(ob)
        return ob


# --- 基本体（局部坐标：楼中心在原点，z 为世界高度） ---------------------------
# 角点属性 city_attr = (楼随机种子, 立面种子, 类别, 窗格缩放)
#   类别 0.0 = 带窗墙面；0.5 = 无窗墙面（山墙 / 女儿墙 / 烟囱）；1.0 = 屋顶（屋脊高光）
FLAG_WALL, FLAG_PLAIN, FLAG_ROOF = 0.0, 0.5, 1.0


def _wall_box(mb, x0, x1, y0, y1, z0, z1, seed, fseed, wscale, top=True, plain=False):
    h = z1 - z0
    flag = FLAG_PLAIN if plain else FLAG_WALL
    col = (seed, fseed, flag, wscale)
    wx, wy = (x1 - x0), (y1 - y0)
    mb.face([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
            [(0, h), (wx, h), (wx, 0), (0, 0)], col, (0, -1, 0))
    mb.face([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
            [(0, h), (wy, h), (wy, 0), (0, 0)], (seed, fseed + 0.17, flag, wscale), (1, 0, 0))
    mb.face([(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
            [(0, h), (wx, h), (wx, 0), (0, 0)], (seed, fseed + 0.41, flag, wscale), (0, 1, 0))
    mb.face([(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)],
            [(0, h), (wy, h), (wy, 0), (0, 0)], (seed, fseed + 0.63, flag, wscale), (-1, 0, 0))
    if top:
        mb.face([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
                [(0, 0.5), (1, 0.5), (1, 0.5), (0, 0.5)], (seed, fseed, FLAG_ROOF, wscale), (0, 0, 1))


def _gable_x(mb, x0, x1, y0, y1, zt, top, seed, fseed, wscale):
    """屋脊沿 X 的双坡屋顶。"""
    ym = 0.5 * (y0 + y1)
    wx = x1 - x0
    rc = (seed, fseed, FLAG_ROOF, wscale)
    mb.face([(x0, y0, zt), (x1, y0, zt), (x1, ym, top), (x0, ym, top)],
            [(0, 0), (wx, 0), (wx, 1), (0, 1)], rc, (0, -1, 0.6))
    mb.face([(x1, y1, zt), (x0, y1, zt), (x0, ym, top), (x1, ym, top)],
            [(0, 0), (wx, 0), (wx, 1), (0, 1)], rc, (0, 1, 0.6))
    pc = (seed, fseed, FLAG_PLAIN, wscale)
    mb.face([(x0, y1, zt), (x0, y0, zt), (x0, ym, top)], [(0, 0), (1, 0), (0.5, 1)], pc, (-1, 0, 0))
    mb.face([(x1, y0, zt), (x1, y1, zt), (x1, ym, top)], [(0, 0), (1, 0), (0.5, 1)], pc, (1, 0, 0))


def _gable_y(mb, x0, x1, y0, y1, zt, top, seed, fseed, wscale):
    """屋脊沿 Y 的双坡屋顶。"""
    xm = 0.5 * (x0 + x1)
    wy = y1 - y0
    rc = (seed, fseed, FLAG_ROOF, wscale)
    mb.face([(x0, y1, zt), (x0, y0, zt), (xm, y0, top), (xm, y1, top)],
            [(0, 0), (wy, 0), (wy, 1), (0, 1)], rc, (-1, 0, 0.6))
    mb.face([(x1, y0, zt), (x1, y1, zt), (xm, y1, top), (xm, y0, top)],
            [(0, 0), (wy, 0), (wy, 1), (0, 1)], rc, (1, 0, 0.6))
    pc = (seed, fseed, FLAG_PLAIN, wscale)
    mb.face([(x0, y0, zt), (x1, y0, zt), (xm, y0, top)], [(0, 0), (1, 0), (0.5, 1)], pc, (0, -1, 0))
    mb.face([(x1, y1, zt), (x0, y1, zt), (xm, y1, top)], [(0, 0), (1, 0), (0.5, 1)], pc, (0, 1, 0))


def _pyramid(mb, x0, x1, y0, y1, zt, top, seed, fseed, wscale):
    ax, ay = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    apex = (ax, ay, top)
    rc = (seed, fseed, FLAG_ROOF, wscale)
    mb.face([(x0, y0, zt), (x1, y0, zt), apex], [(0, 0), (x1 - x0, 0), (0.5 * (x1 - x0), 1)], rc, (0, -1, 0.5))
    mb.face([(x1, y0, zt), (x1, y1, zt), apex], [(0, 0), (y1 - y0, 0), (0.5 * (y1 - y0), 1)], rc, (1, 0, 0.5))
    mb.face([(x1, y1, zt), (x0, y1, zt), apex], [(0, 0), (x1 - x0, 0), (0.5 * (x1 - x0), 1)], rc, (0, 1, 0.5))
    mb.face([(x0, y1, zt), (x0, y0, zt), apex], [(0, 0), (y1 - y0, 0), (0.5 * (y1 - y0), 1)], rc, (-1, 0, 0.5))


def _dome(mb, cx, cy, r, zt, h, seed, fseed, wscale, seg=10, rings=3):
    rc = (seed, fseed, FLAG_ROOF, wscale)
    for i in range(rings):
        p0 = (0.5 * math.pi) * i / rings
        p1 = (0.5 * math.pi) * (i + 1) / rings
        r0, z0 = r * math.cos(p0), zt + h * math.sin(p0)
        r1, z1 = r * math.cos(p1), zt + h * math.sin(p1)
        v0, v1 = i / rings, (i + 1) / rings
        for j in range(seg):
            a0 = 2.0 * math.pi * j / seg
            a1 = 2.0 * math.pi * (j + 1) / seg
            am = 0.5 * (a0 + a1)
            out = (math.cos(am), math.sin(am), 0.6)
            if r1 < 1e-4:
                mb.face([(cx + r0 * math.cos(a0), cy + r0 * math.sin(a0), z0),
                         (cx + r0 * math.cos(a1), cy + r0 * math.sin(a1), z0),
                         (cx, cy, z1)],
                        [(0, v0), (1, v0), (0.5, v1)], rc, out)
            else:
                mb.face([(cx + r0 * math.cos(a0), cy + r0 * math.sin(a0), z0),
                         (cx + r0 * math.cos(a1), cy + r0 * math.sin(a1), z0),
                         (cx + r1 * math.cos(a1), cy + r1 * math.sin(a1), z1),
                         (cx + r1 * math.cos(a0), cy + r1 * math.sin(a0), z1)],
                        [(0, v0), (1, v0), (1, v1), (0, v1)], rc, out)


def _dormer(mb, xd, yf, zf, depth, seed, fseed):
    """欧式老虎窗：正面恰好一扇亮窗（窗格缩放固定 1.0）。"""
    hw = 0.26
    z0, z1 = zf - 0.20, zf + 0.72
    h = z1 - z0
    mb.face([(xd - hw, yf, z0), (xd + hw, yf, z0), (xd + hw, yf, z1), (xd - hw, yf, z1)],
            [(0, h), (2 * hw, h), (2 * hw, 0), (0, 0)], (seed, fseed, FLAG_WALL, 1.0), (0, -1, 0))
    pc = (seed, fseed, FLAG_PLAIN, 1.0)
    mb.face([(xd + hw, yf, z0), (xd + hw, yf + depth, z0), (xd + hw, yf + depth, z1), (xd + hw, yf, z1)],
            [(0, 0.5), (1, 0.5), (1, 0.5), (0, 0.5)], pc, (1, 0, 0))
    mb.face([(xd - hw, yf + depth, z0), (xd - hw, yf, z0), (xd - hw, yf, z1), (xd - hw, yf + depth, z1)],
            [(0, 0.5), (1, 0.5), (1, 0.5), (0, 0.5)], pc, (-1, 0, 0))
    mb.face([(xd - hw, yf, z1), (xd + hw, yf, z1), (xd + hw, yf + depth, z1), (xd - hw, yf + depth, z1)],
            [(0, 0.5), (1, 0.5), (1, 0.5), (0, 0.5)], (seed, fseed, FLAG_ROOF, 1.0), (0, 0, 1))


# --- 楼型 -------------------------------------------------------------------
def _b_townhouse(mb, rng, w, d, top, seed, near=False):
    ws = rng.uniform(0.85, 1.15)
    fs = rng.random()
    ridge_x = rng.random() < (0.85 if near else 0.55)
    span = d if ridge_x else w
    pitch = rng.uniform(0.30, 0.48) if near else rng.uniform(0.42, 0.68)
    roof_h = min(max(span * pitch, 1.0), 3.0) if near else min(max(span * pitch * 0.5, 0.7), 1.3)
    zt = top - roof_h
    _wall_box(mb, -w / 2, w / 2, -d / 2, d / 2, CITY_BASE_Z, zt, seed, fs, ws, top=False)
    if ridge_x:
        _gable_x(mb, -w / 2, w / 2, -d / 2, d / 2, zt, top, seed, fs + 0.11, ws)
    else:
        _gable_y(mb, -w / 2, w / 2, -d / 2, d / 2, zt, top, seed, fs + 0.11, ws)
    if near and ridge_x:                                    # 近景屋顶：欧式老虎窗
        n = rng.choice((1, 2, 2))
        for k in range(n):
            xd = (-0.30 + 0.60 * (k + 0.5) / n) * w + rng.uniform(-0.08, 0.08)
            yf = -d / 2 + 0.30
            zf = zt + roof_h * (0.30 / (d / 2))
            _dormer(mb, xd, yf, zf, 1.2, seed, fs + 0.31 + 0.19 * k)
    if rng.random() < 0.72:                                   # 烟囱
        cx = rng.uniform(-0.30, 0.30) * w
        cy = rng.uniform(0.05, 0.30) * d if ridge_x else rng.uniform(-0.24, 0.24) * d
        cw = 0.42
        z0 = zt + roof_h * 0.30
        z1 = top - rng.uniform(0.0, 0.35)
        if z1 > z0 + 0.3:
            _wall_box(mb, cx - cw / 2, cx + cw / 2, cy - cw / 2, cy + cw / 2, z0, z1, seed, fs + 0.77, ws,
                      top=True, plain=True)


def _b_spire(mb, rng, w, d, top, seed, near=False):
    ws = rng.uniform(0.85, 1.15)
    fs = rng.random()
    # 远景尖塔压矮（≤2.4 m）：主镜头齿轮上方只露出楼顶 2~3 m，矮尖塔才能让带窗墙面一并露出
    spire_h = (min(max(min(w, d) * rng.uniform(1.5, 2.5), 2.4), 6.5) if near
               else min(max(min(w, d) * rng.uniform(0.5, 0.9), 0.9), 1.5))
    zt = top - spire_h
    _wall_box(mb, -w / 2, w / 2, -d / 2, d / 2, CITY_BASE_Z, zt, seed, fs, ws, top=False)
    _pyramid(mb, -w / 2 * 1.05, w / 2 * 1.05, -d / 2 * 1.05, d / 2 * 1.05, zt, top, seed, fs + 0.11, ws)
    if rng.random() < 0.6:                                    # 四角小尖塔（不超过主尖塔高度）
        for sx in (-1, 1):
            for sy in (-1, 1):
                px, py = sx * w / 2 * 0.88, sy * d / 2 * 0.88
                _pyramid(mb, px - 0.24, px + 0.24, py - 0.24, py + 0.24, zt,
                         zt + min(rng.uniform(0.75, 1.35), spire_h * 0.8), seed, fs + 0.55, ws)


def _b_modern(mb, rng, w, d, top, seed, near=False):
    ws = rng.uniform(0.80, 1.05)
    fs = rng.random()
    ant = rng.uniform(0.6, 1.8) if rng.random() < 0.65 else 0.0
    if not near:
        ant = min(ant, 0.5)
    zt = top - ant - 0.55
    _wall_box(mb, -w / 2, w / 2, -d / 2, d / 2, CITY_BASE_Z, zt, seed, fs, ws, top=True)
    iw, idp = w * rng.uniform(0.45, 0.70), d * rng.uniform(0.45, 0.70)
    _wall_box(mb, -iw / 2, iw / 2, -idp / 2, idp / 2, zt, zt + 0.55, seed, fs + 0.3, ws, top=True, plain=True)
    if ant > 0.0:
        _wall_box(mb, -0.07, 0.07, -0.07, 0.07, zt + 0.55, top, seed, fs + 0.6, ws, top=True, plain=True)


def _b_stepped(mb, rng, w, d, top, seed, near=False):
    ws = rng.uniform(0.85, 1.10)
    fs = rng.random()
    cap = rng.uniform(1.2, 2.4) if near else rng.uniform(0.6, 1.1)
    z3 = top - cap
    z1 = z3 - rng.uniform(2.6, 3.8)
    z2 = z1 - rng.uniform(2.2, 3.2)
    _wall_box(mb, -w / 2, w / 2, -d / 2, d / 2, CITY_BASE_Z, z2, seed, fs, ws, top=True)
    _wall_box(mb, -w * 0.39, w * 0.39, -d * 0.39, d * 0.39, z2, z1, seed, fs + 0.2, ws, top=True)
    _wall_box(mb, -w * 0.28, w * 0.28, -d * 0.28, d * 0.28, z1, z3, seed, fs + 0.4, ws, top=False)
    _pyramid(mb, -w * 0.28, w * 0.28, -d * 0.28, d * 0.28, z3, top, seed, fs + 0.6, ws)


def _b_church(mb, rng, w, d, top, seed, near=False):
    ws = rng.uniform(0.90, 1.15)
    fs = rng.random()
    tw = min(w, d) * 0.50
    spire_h = (min(max(tw * rng.uniform(1.9, 2.6), 2.6), 7.0) if near
               else min(max(tw * rng.uniform(0.7, 1.0), 1.0), 1.6))
    zt = top - spire_h
    tx0, tx1 = -w / 2, -w / 2 + tw
    ty0, ty1 = -tw / 2, tw / 2
    _wall_box(mb, tx0, tx1, ty0, ty1, CITY_BASE_Z, zt, seed, fs, ws, top=False)
    _pyramid(mb, tx0 - 0.10, tx1 + 0.10, ty0 - 0.10, ty1 + 0.10, zt, top, seed, fs + 0.11, ws)
    nx0, nx1 = tx1, w / 2
    roof_h = d * 0.55
    zn = zt - rng.uniform(1.6, 2.6)
    _wall_box(mb, nx0, nx1, -d / 2, d / 2, CITY_BASE_Z, zn, seed, fs + 0.2, ws, top=False)
    _gable_x(mb, nx0, nx1, -d / 2, d / 2, zn, zn + roof_h, seed, fs + 0.2, ws)


def _b_dome(mb, rng, w, d, top, seed, near=False):
    ws = rng.uniform(0.90, 1.15)
    fs = rng.random()
    r = min(w, d) * 0.40
    lantern_h = 1.15 if near else 0.80
    dome_h = r * 0.95 if near else r * 0.45
    zt = top - lantern_h - dome_h
    _wall_box(mb, -w / 2, w / 2, -d / 2, d / 2, CITY_BASE_Z, zt, seed, fs, ws, top=True)
    _dome(mb, 0.0, 0.0, r, zt, dome_h, seed, fs + 0.1, ws)
    _wall_box(mb, -0.36, 0.36, -0.36, 0.36, zt + dome_h - 0.06, top - 0.48, seed, fs + 0.4, ws,
              top=False, plain=True)
    _pyramid(mb, -0.44, 0.44, -0.44, 0.44, top - 0.48, top, seed, fs + 0.4, ws)


def _b_cathedral(mb, rng, w, d, top, seed, near=False):
    """地标：双塔大教堂（长轴沿 X）。"""
    ws = 1.05
    fs = rng.random()
    tw = 2.7
    spire_h = 1.3
    zt = top - spire_h
    for k, (ya, yb) in enumerate(((-d / 2, 0.0), (0.0, d / 2))):
        t_top = top if k == 0 else top - 0.35
        z_k = t_top - spire_h
        _wall_box(mb, -w / 2, -w / 2 + tw, ya, yb, CITY_BASE_Z, z_k, seed, fs + 0.13 * k, ws, top=False)
        _pyramid(mb, -w / 2 - 0.10, -w / 2 + tw + 0.10, ya - 0.08, yb + 0.08, z_k, t_top,
                 seed, fs + 0.13 * k + 0.11, ws)
    nx0, nx1 = -w / 2 + tw, w / 2
    roof_h = 1.0                                             # 中殿屋脊压低 → 带窗墙面露在远景楼群之上
    zn = top - 1.2
    _wall_box(mb, nx0, nx1, -d / 2, d / 2, CITY_BASE_Z, zn, seed, fs + 0.4, ws, top=False)
    _gable_x(mb, nx0, nx1, -d / 2, d / 2, zn, zn + roof_h, seed, fs + 0.4, ws)
    fx = 0.5 * (nx0 + nx1)                                    # 交叉甬道尖塔
    _pyramid(mb, fx - 0.55, fx + 0.55, -0.55, 0.55, zn + roof_h - 0.25, top - 0.85, seed, fs + 0.7, ws)


def _b_belltower(mb, rng, w, d, top, seed, near=False):
    """地标：带钟室的高耸钟楼。"""
    ws = 1.0
    fs = rng.random()
    spire_h = 1.3
    zt = top - spire_h
    _wall_box(mb, -w / 2, w / 2, -d / 2, d / 2, CITY_BASE_Z, zt, seed, fs, ws, top=False)
    _pyramid(mb, -w / 2 * 1.06, w / 2 * 1.06, -d / 2 * 1.06, d / 2 * 1.06, zt, top, seed, fs + 0.11, ws)
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = sx * w / 2 * 0.9, sy * d / 2 * 0.9
            _pyramid(mb, px - 0.28, px + 0.28, py - 0.28, py + 0.28, zt, zt + min(1.5, spire_h * 0.8),
                     seed, fs + 0.55, ws)


_KINDS = {
    "townhouse": _b_townhouse,
    "spire": _b_spire,
    "modern": _b_modern,
    "stepped": _b_stepped,
    "church": _b_church,
    "dome": _b_dome,
    "cathedral": _b_cathedral,
    "belltower": _b_belltower,
}

_KIND_WEIGHTS = (
    (("townhouse", 0.65), ("modern", 0.20), ("stepped", 0.15)),
    (("townhouse", 0.45), ("spire", 0.20), ("stepped", 0.15), ("modern", 0.10), ("dome", 0.10)),
    (("townhouse", 0.35), ("spire", 0.25), ("stepped", 0.15), ("modern", 0.10), ("church", 0.08), ("dome", 0.07)),
    (("townhouse", 0.25), ("spire", 0.32), ("stepped", 0.20), ("modern", 0.10), ("church", 0.08), ("dome", 0.05)),
)

# 地标（district, kind, x, y, w, d, 钟面投影带位置 f, yaw）—— top 由 _top_for_projection() 换算
LANDMARKS = (
    (2, "cathedral", -7.5, 62.4, 11.0, 6.0, 0.95, 4.0),
    (3, "belltower", 9.5, 84.6, 3.6, 3.6, 1.00, -3.0),
    (1, "dome", 4.6, 41.6, 6.6, 6.2, 0.22, 6.0),
    (3, "modern", -16.0, 89.6, 5.4, 3.6, 0.92, 2.0),
    (2, "belltower", 15.5, 66.2, 3.2, 3.2, 0.95, 5.0),
    (3, "spire", -2.2, 91.0, 3.4, 3.4, 1.00, 0.0),
)


def _pick_kind(rng, di):
    table = _KIND_WEIGHTS[di]
    r = rng.random() * sum(w for _, w in table)
    acc = 0.0
    for name, w in table:
        acc += w
        if r <= acc:
            return name
    return table[-1][0]


def _layout_buildings(seed=20261227):
    """生成全部楼体描述（确定性随机）。"""
    rng = random.Random(seed)
    out = []
    for di in range(N_DISTRICTS):
        y_lo, y_hi = DISTRICT_BANDS[di]
        spacing = DISTRICT_SPACING[di]
        d_lo, d_hi = DISTRICT_DEPTH[di]
        for yr in DISTRICT_ROWS[di]:
            half = FAN_K * FAN_TAN * (yr + 2.6)
            ncol = int(half / spacing)
            xoff = rng.uniform(-0.5, 0.5) * spacing
            for c in range(-ncol, ncol + 1):
                if rng.random() < 0.08:
                    continue
                x = c * spacing + xoff + rng.uniform(-0.18, 0.18) * spacing
                d = rng.uniform(d_lo, d_hi)
                w = spacing * rng.uniform(0.62, 0.90)
                y = yr + rng.uniform(-0.6, 0.6)
                y = min(max(y, y_lo + d / 2 + 0.40), y_hi - d / 2 - 0.40)
                t = (y - CITY_Y0) / (CITY_Y1 - CITY_Y0)
                # 三层阶梯（主镜头齿轮上方只露出钟面 z_w 1.82~2.14 的窄带）：
                #   近景 / 中景压在带底（1.87~1.90，墙面透过齿轮镂空可见），
                #   远景独占带顶（2.11~2.14）→ 远景楼群连同带窗墙面整体露在齿轮上方。
                if t < 0.20:
                    f = rng.uniform(0.0, 0.05)          # 近景 Y<32
                elif t < 0.60:
                    f = rng.uniform(0.0, 0.08)          # 中景 32≤Y<64
                else:
                    f = rng.uniform(0.90, 1.00)         # 远景 Y≥64
                top = _top_for_projection(y, f)
                top = min(max(top, CITY_MIN_TOP_Z), CITY_TOP_Z)
                out.append({
                    "district": di, "kind": _pick_kind(rng, di), "x": x, "y": y,
                    "w": w, "d": d, "top": top, "yaw": rng.uniform(-6.0, 6.0), "seed": rng.random(),
                })
    for di, kind, x, y, w, d, f, yaw in LANDMARKS:
        y_lo, y_hi = DISTRICT_BANDS[di]
        top = min(max(_top_for_projection(y, f), CITY_MIN_TOP_Z), CITY_TOP_Z)
        assert y_lo + d / 2 <= y <= y_hi - d / 2, f"landmark {kind} 超出城区纵深带"
        assert CITY_MIN_TOP_Z <= top <= CITY_TOP_Z, f"landmark {kind} 楼顶越界"
        out.append({"district": di, "kind": kind, "x": x, "y": y, "w": w, "d": d, "top": top,
                    "yaw": yaw, "seed": rng.random(), "landmark": True})
    # 地标周围清场，避免楼体互相穿插
    landmarks = [bd for bd in out if bd.get("landmark")]
    kept = []
    for bd in out:
        if bd.get("landmark"):
            kept.append(bd)
            continue
        clash = any(
            abs(bd["x"] - ld["x"]) < 0.5 * (bd["w"] + ld["w"]) + 0.5
            and abs(bd["y"] - ld["y"]) < 0.5 * (bd["d"] + ld["d"]) + 0.5
            for ld in landmarks
        )
        if not clash:
            kept.append(bd)
    return kept


def _emit_building(mb, bd):
    rng = random.Random(int(bd["seed"] * 1e9) & 0x7FFFFFFF)
    mb.set_xf(bd["x"], bd["y"], bd["yaw"])
    _KINDS[bd["kind"]](mb, rng, bd["w"], bd["d"], bd["top"], bd["seed"], near=bd["district"] <= 1)


# ---------------------------------------------------------------------------
# 城市立面 Shader（节点组 + 每区材质）
# ---------------------------------------------------------------------------
def _build_facade_group():
    ng = bpy.data.node_groups.new(FACADE_GROUP_NAME, "ShaderNodeTree")
    ng.interface.new_socket(name="Power", in_out="INPUT", socket_type="NodeSocketFloat")
    ng.interface.new_socket(name="Body Color", in_out="OUTPUT", socket_type="NodeSocketColor")
    ng.interface.new_socket(name="Window Emit", in_out="OUTPUT", socket_type="NodeSocketColor")
    gi = ng.nodes.new("NodeGroupInput")
    go = ng.nodes.new("NodeGroupOutput")
    gi.location = (-400, 0)
    go.location = (2400, 0)
    b = _NT(ng)
    power = gi.outputs["Power"]
    time_node = b.value("city_time", 1.0)
    time = time_node.outputs[0]

    tc = b.new("ShaderNodeTexCoord")
    u, v, _ = b.sep_xyz(tc.outputs["UV"])
    attr = b.new("ShaderNodeAttribute", attribute_name="city_attr", attribute_type="GEOMETRY")
    seed, fseed, flag = b.sep_col(attr.outputs["Color"])
    wscale = attr.outputs["Alpha"]
    seed_n = b.math("DIVIDE", seed, 255.0)

    # --- 程序化窗格点阵 -----------------------------------------------------
    cu = b.math("DIVIDE", u, b.math("MULTIPLY", wscale, CELL_W))
    cv = b.math("DIVIDE", v, b.math("MULTIPLY", wscale, CELL_H))
    fu, fv = b.math("FRACT", cu), b.math("FRACT", cv)
    cellx, celly = b.math("FLOOR", cu), b.math("FLOOR", cv)
    win = b.math("MULTIPLY",
                 b.math("MULTIPLY", b.math("GREATER_THAN", fu, 0.20), b.math("LESS_THAN", fu, 0.80)),
                 b.math("MULTIPLY", b.math("GREATER_THAN", fv, 0.26), b.math("LESS_THAN", fv, 0.80)))
    is_wall = b.math("LESS_THAN", flag, 0.25)
    is_roof = b.math("GREATER_THAN", flag, 0.75)
    win = b.math("MULTIPLY", win, is_wall)

    seedv = b.math("ROUND", b.math("ADD", b.math("MULTIPLY", seed, 251.0), b.math("MULTIPLY", fseed, 17.0)))
    nvec = b.comb_xyz(cellx, celly, seedv)
    wn = b.new("ShaderNodeTexWhiteNoise", noise_dimensions="3D")
    b.link(nvec, wn.inputs["Vector"])
    r1 = wn.outputs["Value"]
    _, g, bl = b.sep_col(wn.outputs["Color"])
    thr = b.map_range(power, 1.0, POWER_REKINDLE, 0.42, 0.20)          # 重燃时点亮更多窗
    lit = b.math("GREATER_THAN", r1, thr)
    bright = b.math("ADD", 0.45, b.math("MULTIPLY", g, 0.55))
    tq = b.math("FLOOR", b.math("DIVIDE", time, 7.0))
    wn2 = b.new("ShaderNodeTexWhiteNoise", noise_dimensions="4D")
    b.link(nvec, wn2.inputs["Vector"])
    b.link(tq, wn2.inputs["W"])
    twinkle = b.math("ADD", 0.70, b.math("MULTIPLY", wn2.outputs["Value"], 0.30))
    wmask = b.math("MULTIPLY", b.math("MULTIPLY", win, lit), b.math("MULTIPLY", bright, twinkle))
    wcol = b.ramp(bl, [(0.0, (1.00, 0.70, 0.30)), (0.5, (1.00, 0.54, 0.15)), (1.0, (1.00, 0.36, 0.07))])
    wgain = b.math("MULTIPLY", b.math("MULTIPLY", wmask, power), WINDOW_GAIN)
    # 重燃 (power 1.75) 时软限幅：保留暖金琥珀色相, 避免 Standard 视图下高光窗被 clip 成纯白
    wgain = b.math("MINIMUM", wgain, WINDOW_GAIN_MAX)
    win_emit = b.mix_rgb(1.0, wcol, b.color_scale((1.0, 1.0, 1.0), wgain), blend="MULTIPLY")

    # --- 赛璐璐楼体（冷蓝暗影 + 屋顶轮廓） ----------------------------------
    geom = b.new("ShaderNodeNewGeometry")
    kd = Vector(KEY_DIR).normalized()
    ndl = b.vmath("DOT_PRODUCT", geom.outputs["Normal"], (kd.x, kd.y, kd.z)).outputs["Value"]
    litv = b.map_range(ndl, -0.25, 1.0, 0.0, 1.0)
    band1 = b.map_range(litv, 0.40, 0.44, 0.0, 1.0, interp="SMOOTHSTEP")
    band2 = b.map_range(litv, 0.72, 0.76, 0.0, 1.0, interp="SMOOTHSTEP")
    base = b.mix_rgb(seed_n, (0.016, 0.024, 0.055), (0.024, 0.030, 0.050))
    shadow = b.mix_rgb(1.0, base, (0.45, 0.50, 0.72), blend="MULTIPLY")
    hi = b.mix_rgb(1.0, base, (1.55, 1.60, 1.70), blend="MULTIPLY")
    body = b.mix_rgb(band2, b.mix_rgb(band1, shadow, base), hi)
    body = b.mix_rgb(is_roof, body, b.mix_rgb(1.0, body, (1.12, 1.16, 1.24), blend="MULTIPLY"))
    ridge = b.math("MULTIPLY", b.math("GREATER_THAN", v, 0.86), is_roof)
    body = b.mix_rgb(b.math("MULTIPLY", ridge, 0.85), body, (0.090, 0.135, 0.250))
    cornice = b.math("MULTIPLY", b.math("LESS_THAN", v, 0.16), is_wall)
    body = b.mix_rgb(b.math("MULTIPLY", cornice, 0.80), body, (0.060, 0.085, 0.160))
    # 未亮的窗洞：略微压暗偏冷，让立面在停电时仍读得出“楼”
    body = b.mix_rgb(b.math("MULTIPLY", win, 0.75), body, b.mix_rgb(1.0, body, (0.60, 0.64, 0.78), blend="MULTIPLY"))

    warm = b.color_scale((0.040, 0.022, 0.008), power)                # 城市灯火映在立面上
    body = b.mix_rgb(1.0, body, warm, blend="ADD")

    # --- 大气透视（越远越融入天际雾蓝） --------------------------------------
    _, py, _ = b.sep_xyz(geom.outputs["Position"])
    depth = b.map_range(py, 18.0, 100.0, 0.0, 1.0)
    boost = b.map_range(power, 1.0, POWER_REKINDLE, 0.0, 1.0)
    haze = b.mix_rgb(boost, (0.030, 0.048, 0.100), (0.040, 0.064, 0.130))
    haze = b.mix_rgb(1.0, haze, b.color_scale((0.040, 0.022, 0.008), power), blend="ADD")
    body = b.mix_rgb(b.math("MULTIPLY", depth, 0.15), body, haze)

    b.link(body, go.inputs["Body Color"])
    b.link(win_emit, go.inputs["Window Emit"])
    return ng, time_node


def _city_material(i, group):
    mat = bpy.data.materials.new(f"City_District_{i}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    b = _NT(nt)
    out = b.new("ShaderNodeOutputMaterial")
    pwr = b.value(f"district_power_{i}", POWER_ON)
    grp = b.new("ShaderNodeGroup")
    grp.node_tree = group
    grp.name = "CityFacade"
    b.link(pwr.outputs[0], grp.inputs["Power"])
    e_body = b.new("ShaderNodeEmission")
    b.link(grp.outputs["Body Color"], e_body.inputs["Color"])
    e_win = b.new("ShaderNodeEmission")
    b.link(grp.outputs["Window Emit"], e_win.inputs["Color"])
    add = b.new("ShaderNodeAddShader")
    b.link(e_body.outputs[0], add.inputs[0])
    b.link(e_win.outputs[0], add.inputs[1])
    lp = b.new("ShaderNodeLightPath")
    vis = b.math("MAXIMUM", lp.outputs["Is Camera Ray"], lp.outputs["Is Transmission Ray"])
    diff = b.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (0.030, 0.040, 0.070, 1.0)
    mix = b.new("ShaderNodeMixShader")
    b.link(vis, mix.inputs[0])
    b.link(diff.outputs[0], mix.inputs[1])
    b.link(add.outputs[0], mix.inputs[2])
    b.link(mix.outputs[0], out.inputs["Surface"])
    mat.cycles.emission_sampling = "NONE"       # 窗灯不参与直接光采样 → 零噪点
    return mat, pwr


# ---------------------------------------------------------------------------
# 细雨
# ---------------------------------------------------------------------------
def _rain_material():
    mat = bpy.data.materials.new("Rain_Streak_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    b = _NT(nt)
    out = b.new("ShaderNodeOutputMaterial")
    opac = b.value("rain_opacity", 1.0)
    tc = b.new("ShaderNodeTexCoord")
    _, vv, _ = b.sep_xyz(tc.outputs["UV"])
    grad = b.math("ADD", 0.30, b.math("MULTIPLY", vv, 0.70))          # 尾淡头亮
    fac = b.math("MULTIPLY", b.math("MULTIPLY", grad, opac.outputs[0]), RAIN_OPACITY, clamp=True)
    em = b.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.72, 0.83, 1.0, 1.0)
    em.inputs["Strength"].default_value = RAIN_EMIT
    tr = b.new("ShaderNodeBsdfTransparent")
    mix = b.new("ShaderNodeMixShader")
    b.link(fac, mix.inputs[0])
    b.link(tr.outputs[0], mix.inputs[1])
    b.link(em.outputs[0], mix.inputs[2])
    b.link(mix.outputs[0], out.inputs["Surface"])
    mat.cycles.emission_sampling = "NONE"
    for attr_name, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
        try:
            setattr(mat, attr_name, val)
        except Exception:
            pass
    return mat, opac


def _build_rain(coll):
    mat, opac = _rain_material()
    objs = []
    H = RAIN_LOOP_H
    for name, y0, y1, count, period, slant, seed in RAIN_LAYERS:
        rng = random.Random(seed)
        sdir = Vector((slant, 0.0, -1.0)).normalized()
        pdir = Vector((1.0, 0.0, slant)).normalized()
        period_vec = Vector((slant * H, 0.0, -H))
        verts, faces, uvs = [], [], []
        for _ in range(count):
            y = rng.uniform(y0, y1)
            half = 4.2 + 0.55 * (y - RAIN_Y_MIN)
            x = rng.uniform(-half, half)
            z = rng.uniform(0.0, H)
            length = rng.uniform(0.30, 0.75)
            wd = rng.uniform(0.0016, RAIN_WIDTH_MAX)
            for rep in (-2, -1, 0, 1):                       # 沿运动方向平铺，保证循环无缝
                tail = Vector((x, y, z)) - period_vec * rep
                head = tail + sdir * length
                hw = pdir * (wd * 0.5)
                base = len(verts)
                verts.extend([tuple(tail - hw), tuple(tail + hw), tuple(head + hw), tuple(head - hw)])
                faces.append((base, base + 1, base + 2, base + 3))
                uvs.extend([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts, [], faces)
        uvl = me.uv_layers.new(name="UVMap")
        uvl.data.foreach_set("uv", [c for uv in uvs for c in uv])
        me.materials.append(mat)
        me.update()
        ob = bpy.data.objects.new(name, me)
        coll.objects.link(ob)
        ob.visible_shadow = False
        ob.visible_diffuse = False
        ob.visible_glossy = False
        # 循环下落：纯关键帧 + CYCLES F-Modifier
        ob.location = (0.0, 0.0, 0.0)
        ob.keyframe_insert("location", frame=1)
        ob.location = tuple(period_vec)
        ob.keyframe_insert("location", frame=1 + period)
        for fc in _fcurves_of(ob):
            if fc.data_path == "location":
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
                fc.modifiers.new("CYCLES")
                fc.update()
        # f582 起彻底隐藏
        _key_prop(ob, "hide_render", [(1, False, "CONSTANT"), (RAIN_HIDE_FRAME, True, "CONSTANT")])
        _key_prop(ob, "hide_viewport", [(1, False, "CONSTANT"), (RAIN_HIDE_FRAME, True, "CONSTANT")])
        objs.append(ob)
    _key_socket(opac.outputs[0], [(f, v, "LINEAR") for f, v in RAIN_FADE])
    return objs, opac


# ---------------------------------------------------------------------------
# 动态夜空 World
# ---------------------------------------------------------------------------
def _build_world(scene):
    w = bpy.data.worlds.get(WORLD_NAME) or bpy.data.worlds.new(WORLD_NAME)
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    b = _NT(nt)
    out = b.new("ShaderNodeOutputWorld")
    tc = b.new("ShaderNodeTexCoord")
    d = b.vmath("NORMALIZE", tc.outputs["Generated"]).outputs["Vector"]
    dx, dy, dz = b.sep_xyz(d)
    clear = b.value("sky_clear_fac", 0.0).outputs[0]
    glow = b.value("city_glow_fac", 1.0).outputs[0]
    stime = b.value("sky_time", 1.0).outputs[0]
    lp = b.new("ShaderNodeLightPath")
    visible = b.math("MAXIMUM", lp.outputs["Is Camera Ray"], lp.outputs["Is Transmission Ray"])
    dzc = b.math("MAXIMUM", dz, 0.0)

    # 天顶渐变
    t = b.map_range(dz, -0.02, 0.55, 0.0, 1.0)
    grad_storm = b.ramp(t, [(0.0, (0.030, 0.048, 0.105)), (0.35, (0.016, 0.026, 0.062)), (1.0, (0.006, 0.010, 0.028))])
    grad_clear = b.ramp(t, [(0.0, (0.050, 0.105, 0.270)), (0.25, (0.026, 0.068, 0.215)),
                            (0.6, (0.012, 0.038, 0.135)), (1.0, (0.005, 0.016, 0.070))])
    sky_base = b.mix_rgb(clear, grad_storm, grad_clear)

    # 乌云：噪声密度 + 距视野中心的角距离 → 自中心向外散开
    drift = b.vmath("SCALE", (1.0, 0.0, 0.0), scale=b.math("MULTIPLY", stime, 0.0016)).outputs["Vector"]
    cvec = b.vmath("ADD", b.vmath("MULTIPLY", d, (5.5, 5.5, 13.0)).outputs["Vector"], drift).outputs["Vector"]
    n1 = b.new("ShaderNodeTexNoise", noise_dimensions="3D")
    b.link(cvec, n1.inputs["Vector"])
    n1.inputs["Scale"].default_value = 1.0
    n1.inputs["Detail"].default_value = 6.0
    n1.inputs["Roughness"].default_value = 0.55
    n1.inputs["Distortion"].default_value = 0.35
    dens = n1.outputs["Fac"]
    ax = b.math("SUBTRACT", dx, 0.02)
    az = b.math("SUBTRACT", dz, 0.16)
    ang = b.math("SQRT", b.math("ADD", b.math("MULTIPLY", ax, ax), b.math("MULTIPLY", az, az)))
    eff = b.math("ADD", dens, b.math("MULTIPLY", ang, 1.25))
    thr = b.map_range(clear, 0.0, 1.0, 0.30, 0.86)
    t_lo = b.math("SUBTRACT", thr, 0.05)
    t_hi = b.math("ADD", thr, 0.05)
    cloud = b.map_range(eff, t_lo, t_hi, 0.0, 1.0, interp="SMOOTHSTEP")
    over = b.math("SUBTRACT", eff, thr)
    edge = b.math("SUBTRACT", 1.0, b.map_range(over, 0.0, 0.10, 0.0, 1.0, interp="SMOOTHSTEP"))

    billow = b.map_range(dens, 0.35, 0.70, 0.0, 1.0, interp="SMOOTHSTEP")
    c_storm = b.mix_rgb(billow, (0.040, 0.058, 0.115), (0.012, 0.018, 0.040))
    n2 = b.new("ShaderNodeTexNoise", noise_dimensions="3D")
    b.link(b.vmath("ADD", b.vmath("MULTIPLY", d, (9.0, 9.0, 9.0)).outputs["Vector"], drift).outputs["Vector"],
           n2.inputs["Vector"])
    n2.inputs["Scale"].default_value = 1.0
    n2.inputs["Detail"].default_value = 4.0
    n2.inputs["Roughness"].default_value = 0.5
    bill2 = b.map_range(n2.outputs["Fac"], 0.42, 0.72, 0.0, 1.0, interp="SMOOTHSTEP")
    c_clear = b.mix_rgb(bill2, (0.075, 0.125, 0.280), (0.380, 0.480, 0.740))
    c_clear = b.mix_rgb(b.math("MULTIPLY", edge, 0.85), c_clear, (1.00, 0.70, 0.34))     # 金边云隙
    cloud_col = b.mix_rgb(clear, c_storm, c_clear)
    sky = b.mix_rgb(cloud, sky_base, cloud_col)
    not_cloud = b.math("SUBTRACT", 1.0, cloud)

    # 星点（Voronoi 距离场 + 随机亮度 / 闪烁）
    vor = b.new("ShaderNodeTexVoronoi", feature="F1", voronoi_dimensions="3D")
    b.link(d, vor.inputs["Vector"])
    vor.inputs["Scale"].default_value = 70.0
    vor.inputs["Randomness"].default_value = 1.0
    sr, sg, sb = b.sep_col(vor.outputs["Color"])
    srad = b.math("ADD", 0.055, b.math("MULTIPLY", b.math("MULTIPLY", sr, sr), 0.10))
    star = b.map_range(vor.outputs["Distance"], b.math("MULTIPLY", srad, 0.6), srad, 1.0, 0.0, interp="SMOOTHSTEP")
    has = b.math("GREATER_THAN", sg, 0.60)
    inten = b.math("ADD", 1.2, b.math("MULTIPLY", b.math("POWER", sb, 3.0), 8.0))
    wn4 = b.new("ShaderNodeTexWhiteNoise", noise_dimensions="4D")
    b.link(vor.outputs["Position"], wn4.inputs["Vector"])
    b.link(b.math("FLOOR", b.math("DIVIDE", stime, 3.0)), wn4.inputs["W"])
    twinkle = b.math("ADD", 0.65, b.math("MULTIPLY", wn4.outputs["Value"], 0.35))
    star_v = b.math("MULTIPLY", b.math("MULTIPLY", star, has),
                    b.math("MULTIPLY", b.math("MULTIPLY", inten, twinkle),
                           b.math("MULTIPLY", b.map_range(dz, 0.02, 0.20, 0.0, 1.0), not_cloud)))
    star_col = b.mix_rgb(sr, (0.78, 0.87, 1.0), (1.0, 0.92, 0.80))
    sky = b.mix_rgb(1.0, sky, b.color_scale((1.0, 1.0, 1.0), star_v), blend="ADD")
    sky = b.mix_rgb(1.0, sky, b.mix_rgb(1.0, star_col, b.color_scale((1.0, 1.0, 1.0), star_v), blend="MULTIPLY"),
                    blend="ADD")

    # 月晕
    mv = Vector((-0.152, 0.958, 0.242)).normalized()
    cosang = b.math("MINIMUM", b.math("MAXIMUM", b.vmath("DOT_PRODUCT", d, (mv.x, mv.y, mv.z)).outputs["Value"], -1.0), 1.0)
    mang = b.math("ARCCOSINE", cosang)
    disc = b.map_range(mang, 0.016, 0.020, 1.0, 0.0, interp="SMOOTHSTEP")
    halo = b.math("ADD", b.math("MULTIPLY", b.math("EXPONENT", b.math("MULTIPLY", mang, -18.0)), 0.40),
                  b.math("MULTIPLY", b.math("EXPONENT", b.math("MULTIPLY", mang, -5.0)), 0.06))
    moon_vis = b.math("MULTIPLY", b.map_range(clear, 0.0, 1.0, 0.20, 1.0),
                      b.math("SUBTRACT", 1.0, b.math("MULTIPLY", cloud, 0.80)))
    moon_v = b.math("MULTIPLY", b.math("ADD", b.math("MULTIPLY", disc, b.math("MULTIPLY", clear, 1.8)), halo), moon_vis)
    sky = b.mix_rgb(1.0, sky, b.color_scale((0.90, 0.95, 1.0), moon_v), blend="ADD")

    # 地平线：城市灯火暖雾（随停电熄灭）+ 破晓金光
    city_band = b.math("MULTIPLY", b.math("MULTIPLY", b.math("EXPONENT", b.math("MULTIPLY", dzc, -8.0)), glow), 0.13)
    city_col = b.color_scale((1.0, 0.58, 0.22), city_band)
    gx = b.math("MULTIPLY", b.math("ADD", dx, 0.14), 3.0)
    dawn_az = b.math("ADD", 0.25, b.math("MULTIPLY", b.math("EXPONENT", b.math("MULTIPLY", b.math("MULTIPLY", gx, gx), -1.0)), 0.75))
    dawn_band = b.math("MULTIPLY", b.math("MULTIPLY", b.math("EXPONENT", b.math("MULTIPLY", dzc, -9.0)), clear),
                       b.math("MULTIPLY", dawn_az, 0.38))
    dawn_col = b.color_scale((1.0, 0.66, 0.24), dawn_band)
    dawn_mix = b.math("MULTIPLY", b.math("MULTIPLY", b.math("EXPONENT", b.math("MULTIPLY", dzc, -16.0)), clear),
                      b.math("MULTIPLY", dawn_az, 0.55))
    sky = b.mix_rgb(dawn_mix, sky, (1.00, 0.72, 0.34))                  # 地平线一抹饱和金光
    sky = b.mix_rgb(1.0, sky, city_col, blend="ADD")
    sky = b.mix_rgb(1.0, sky, dawn_col, blend="ADD")

    # 非相机 / 透射光线：只给一盏平滑的冷色环境补光（无星点 → 零萤火噪点）
    ambient = b.mix_rgb(clear, (0.020, 0.030, 0.060), (0.050, 0.080, 0.150))
    ambient = b.mix_rgb(1.0, ambient, b.color_scale((0.35, 0.35, 0.35), city_band), blend="ADD")
    final = b.mix_rgb(visible, ambient, sky)
    bg = b.new("ShaderNodeBackground")
    b.link(final, bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 1.0
    b.link(bg.outputs[0], out.inputs["Surface"])

    scene.world = w
    return w


# ---------------------------------------------------------------------------
# 外景灯光
# ---------------------------------------------------------------------------
def _make_sun(name, coll, direction, color, angle_deg):
    ld = bpy.data.lights.new(name, "SUN")
    ld.color = color
    ld.angle = math.radians(angle_deg)
    ob = bpy.data.objects.new(name, ld)
    ob.rotation_euler = Vector(direction).normalized().to_track_quat("-Z", "Y").to_euler()
    ob.location = (0.0, 14.0, 9.0)
    # 太阳灯对相机光线不可见，但透过真实 Glass 钟窗的 BSDF 采样光线会把日盘当发光体拾取
    #（会在窗外多出一个“假月亮”）→ 关闭 transmission 可见性，保留 glossy 高光与漫反射照明
    ob.visible_transmission = False
    coll.objects.link(ob)
    return ob


def _build_lights(coll):
    moon = _make_sun("Sky_MoonRim", coll, (-0.30, -1.0, -0.50), (0.55, 0.72, 1.0), 2.5)
    _key_prop(moon.data, "energy", [(1, 2.2, "LINEAR"), (560, 2.2, "LINEAR"), (660, 1.5, "LINEAR"), (720, 1.5, "LINEAR")])
    dawn = _make_sun("Sky_DawnGold", coll, (0.22, -1.0, -0.20), (1.0, 0.76, 0.42), 3.0)
    _key_prop(dawn.data, "energy", [(1, 0.0, "LINEAR"), (556, 0.0, "LINEAR"), (680, 4.5, "LINEAR"), (720, 4.5, "LINEAR")])
    # 城市灯火溢入钟楼的暖色面光（随停电熄灭、随重燃增强）
    ld = bpy.data.lights.new("City_GlowFill", "AREA")
    ld.shape = "RECTANGLE"
    ld.size = 7.0
    ld.size_y = 3.5
    ld.color = (1.0, 0.66, 0.28)
    glow = bpy.data.objects.new("City_GlowFill", ld)
    glow.location = (0.0, 7.0, 0.6)
    glow.rotation_euler = Vector((0.0, -1.0, 0.12)).normalized().to_track_quat("-Z", "Y").to_euler()
    glow.visible_camera = False
    glow.visible_transmission = False     # 真实 Glass 钟窗会把面光当发光矩形透出来 → 必须关闭
    glow.visible_glossy = False
    coll.objects.link(glow)
    _key_prop(ld, "energy", [(1, 150.0, "LINEAR"), (211, 150.0, "LINEAR"), (272, 3.0, "LINEAR"),
                             (569, 3.0, "LINEAR"), (648, 220.0, "LINEAR"), (720, 220.0, "LINEAR")])
    return {"moon_rim": moon, "dawn_gold": dawn, "city_glow": glow}


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------
def _purge_previous():
    coll = bpy.data.collections.get(COLLECTION_NAME)
    if coll is not None:
        for ob in list(coll.objects):
            data = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if data is not None and data.users == 0:
                if isinstance(data, bpy.types.Mesh):
                    bpy.data.meshes.remove(data)
                elif isinstance(data, bpy.types.Light):
                    bpy.data.lights.remove(data)
        bpy.data.collections.remove(coll)
    for m in list(bpy.data.materials):
        if m.name.startswith("City_District_") or m.name.startswith("Rain_Streak"):
            bpy.data.materials.remove(m)
    ng = bpy.data.node_groups.get(FACADE_GROUP_NAME)
    if ng is not None:
        bpy.data.node_groups.remove(ng)


def build_city_rain_sky(scene):
    """构建窗外雨夜都市 + 细雨 + 动态夜空 + 外景灯光。返回见模块 docstring。"""
    if bpy is None:
        raise RuntimeError("build_city_rain_sky() 必须在 Blender 内运行")
    _purge_previous()
    coll = bpy.data.collections.new(COLLECTION_NAME)
    scene.collection.children.link(coll)

    group, city_time = _build_facade_group()
    _key_socket(city_time.outputs[0], [(f, v, "LINEAR") for f, v in TIME_KEYS])

    buildings = _layout_buildings()
    districts, district_info, power_nodes = {}, {}, []
    for di in range(N_DISTRICTS):
        mat, pwr = _city_material(di, group)
        mb = _MB()
        n = 0
        for bd in buildings:
            if bd["district"] == di:
                _emit_building(mb, bd)
                n += 1
        ob = mb.to_object(f"City_{DISTRICT_NAMES[di]}", mat, coll)
        ob["building_count"] = n
        _key_socket(pwr.outputs[0], _power_keys(di))
        districts[DISTRICT_NAMES[di]] = ob
        district_info[DISTRICT_NAMES[di]] = {
            "object": ob, "material": mat, "buildings": n,
            "y_range": DISTRICT_BANDS[di], "power_node": pwr,
        }
        power_nodes.append(pwr)

    rain_objs, rain_opacity = _build_rain(coll)
    world = _build_world(scene)
    wn = world.node_tree.nodes
    _key_socket(wn["sky_clear_fac"].outputs[0], [(f, v, "BEZIER") for f, v in SKY_CLEAR_KEYS])
    _key_socket(wn["city_glow_fac"].outputs[0], [(f, v, "LINEAR") for f, v in CITY_GLOW_KEYS])
    _key_socket(wn["sky_time"].outputs[0], [(f, v, "LINEAR") for f, v in TIME_KEYS])
    lights = _build_lights(coll)

    return {
        "collection": coll,
        "districts": districts,
        "district_info": district_info,
        "rain_objs": rain_objs,
        "lights": lights,
        "nodes": {
            "district_powers": power_nodes,
            "sky_clear_fac": wn["sky_clear_fac"],
            "city_glow_fac": wn["city_glow_fac"],
            "rain_opacity": rain_opacity,
            "city_time": city_time,
            "sky_time": wn["sky_time"],
        },
        "world": world,
        "building_count": len(buildings),
        "top_z_range": (min(b["top"] for b in buildings), max(b["top"] for b in buildings)),
    }


# ---------------------------------------------------------------------------
# 自测（纯 CPU）
# ---------------------------------------------------------------------------
def _count_drivers():
    total = 0
    pools = (bpy.data.objects, bpy.data.materials, bpy.data.node_groups, bpy.data.worlds,
             bpy.data.lights, bpy.data.meshes, bpy.data.scenes, bpy.data.cameras, bpy.data.collections)
    for pool in pools:
        for idb in pool:
            ad = getattr(idb, "animation_data", None)
            if ad:
                total += len(ad.drivers)
            nt = getattr(idb, "node_tree", None)
            if nt is not None and getattr(nt, "animation_data", None):
                total += len(nt.animation_data.drivers)
    return total


def _count_fonts():
    objs = sum(1 for o in bpy.data.objects if o.type == "FONT")
    curves = sum(1 for c in bpy.data.curves if isinstance(c, bpy.types.TextCurve))
    return objs + curves


def _finite(*vals):
    for v in vals:
        if isinstance(v, (int, float)):
            if not math.isfinite(v):
                return False
        elif isinstance(v, (tuple, list)):
            if not _finite(*v):
                return False
        else:
            try:
                for c in v:
                    if not math.isfinite(c):
                        return False
            except TypeError:
                return False
    return True


def _eval_socket(sock, frame):
    """直接对 F-Curve 求值（比 frame_set 后读回更稳）。"""
    path = sock.path_from_id("default_value")
    for fc in _fcurves_of(sock.id_data):
        if fc.data_path == path:
            return fc.evaluate(frame)
    return sock.default_value


def _eval_prop(id_block, prop, frame):
    for fc in _fcurves_of(id_block):
        if fc.data_path == prop:
            return fc.evaluate(frame)
    return getattr(id_block, prop)


def _qa_stage(scene):
    """自测用代理舞台：带圆孔的钟楼墙 + 窗框 + 玻璃 + 木栈道 + 机器人代理 + 提灯。"""
    def _mat(name, col, rough=0.8):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        bsdf = m.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (*col, 1.0)
        bsdf.inputs["Roughness"].default_value = rough
        return m

    def _plane(name, pts, mat):
        me = bpy.data.meshes.new(name)
        me.from_pydata(pts, [], [(0, 1, 2, 3)])
        me.materials.append(mat)
        me.update()
        ob = bpy.data.objects.new(name, me)
        scene.collection.objects.link(ob)
        return ob

    stone = _mat("QA_Stone", (0.045, 0.060, 0.105))
    wood = _mat("QA_Wood", (0.150, 0.095, 0.055))
    brass = _mat("QA_Brass", (0.55, 0.38, 0.16), 0.45)
    cx, cy, cz, R = FS.STAGE_CONTRACT["clock_center"][0], FS.STAGE_CONTRACT["clock_wall_y"], \
        FS.STAGE_CONTRACT["clock_center"][2], FS.STAGE_CONTRACT["clock_radius"]
    # 钟墙（带圆孔）
    seg, half = 72, 12.0
    verts, faces = [], []
    for i in range(seg):
        a = 2.0 * math.pi * i / seg
        ca, sa = math.cos(a), math.sin(a)
        verts.append((cx + R * ca, cy, cz + R * sa))
        k = half / max(abs(ca), abs(sa))
        verts.append((cx + k * ca, cy, cz + k * sa))
    for i in range(seg):
        j = (i + 1) % seg
        faces.append((2 * i, 2 * j, 2 * j + 1, 2 * i + 1))
    me = bpy.data.meshes.new("QA_ClockWall")
    me.from_pydata(verts, [], faces)
    me.materials.append(stone)
    me.update()
    scene.collection.objects.link(bpy.data.objects.new("QA_ClockWall", me))
    # 青铜窗框环
    verts, faces = [], []
    for i in range(seg):
        a = 2.0 * math.pi * i / seg
        for rr, yy in ((R, cy - 0.06), (R + 0.34, cy - 0.10), (R + 0.34, cy + 0.10), (R, cy + 0.06)):
            verts.append((cx + rr * math.cos(a), yy, cz + rr * math.sin(a)))
    for i in range(seg):
        j = (i + 1) % seg
        for k in range(4):
            faces.append((4 * i + k, 4 * j + k, 4 * j + (k + 1) % 4, 4 * i + (k + 1) % 4))
    me = bpy.data.meshes.new("QA_ClockRing")
    me.from_pydata(verts, [], faces)
    me.materials.append(brass)
    me.update()
    scene.collection.objects.link(bpy.data.objects.new("QA_ClockRing", me))
    # 玻璃（纯 Transparent 微染色：避免 16spp 下 Glossy 分量把室内灯光反射成暖色噪点；
    #   真实 Glass BSDF 路径由 iter.py 的 glass 机位另行验证 Is Transmission Ray 分支）
    glass = bpy.data.materials.new("QA_Glass")
    glass.use_nodes = True
    nt = glass.node_tree
    nt.nodes.clear()
    b = _NT(nt)
    out = b.new("ShaderNodeOutputMaterial")
    tr = b.new("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (0.94, 0.96, 0.98, 1.0)
    b.link(tr.outputs[0], out.inputs["Surface"])
    verts = [(cx + R * math.cos(2 * math.pi * i / seg), cy, cz + R * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    me = bpy.data.meshes.new("QA_Glass")
    me.from_pydata(verts, [], [tuple(range(seg))])
    me.materials.append(glass)
    me.update()
    scene.collection.objects.link(bpy.data.objects.new("QA_Glass", me))
    # 房间其余五面 + 木栈道
    _plane("QA_WallL", [(-4.4, -4.6, -3), (-4.4, cy, -3), (-4.4, cy, 7), (-4.4, -4.6, 7)], stone)
    _plane("QA_WallR", [(4.4, cy, -3), (4.4, -4.6, -3), (4.4, -4.6, 7), (4.4, cy, 7)], stone)
    _plane("QA_WallBack", [(4.4, -4.6, -3), (-4.4, -4.6, -3), (-4.4, -4.6, 7), (4.4, -4.6, 7)], stone)
    _plane("QA_Ceil", [(-4.4, cy, 7), (4.4, cy, 7), (4.4, -4.6, 7), (-4.4, -4.6, 7)], stone)
    _plane("QA_Pit", [(-4.4, -4.6, -3), (4.4, -4.6, -3), (4.4, cy, -3), (-4.4, cy, -3)], stone)
    x0, x1 = FS.STAGE_CONTRACT["catwalk_x"]
    y0, y1 = FS.STAGE_CONTRACT["catwalk_y"]
    _plane("QA_Catwalk", [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)], wood)
    # 机器人代理（Act 4 坐姿位置）
    rx, ry, _ = FS.ROBOT_CONTRACT["act4_rest_pos"]
    bpy.ops.mesh.primitive_cylinder_add(radius=0.24, depth=0.86, location=(rx, ry, 0.43))
    body = bpy.context.active_object
    body.name = "QA_RobotBody"
    body.data.materials.append(brass)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.25, location=(rx, ry, 0.98))
    head = bpy.context.active_object
    head.name = "QA_RobotHead"
    head.data.materials.append(brass)
    # 提灯代理（随全城断电熄灭）
    lx, ly, _ = FS.STAGE_CONTRACT["lantern_pos"]
    ld = bpy.data.lights.new("QA_Lantern", "POINT")
    ld.color = FS.PALETTE["lantern_amber"]
    ld.shadow_soft_size = 0.05
    lo = bpy.data.objects.new("QA_Lantern", ld)
    lo.location = (lx, ly, 0.45)
    lo.visible_transmission = False
    scene.collection.objects.link(lo)
    _key_prop(ld, "energy", [(1, 28.0, "LINEAR"), (211, 28.0, "LINEAR"), (224, 0.0, "LINEAR"),
                             (556, 0.0, "LINEAR"), (584, 28.0, "LINEAR"), (720, 28.0, "LINEAR")])
    # 相机（对标 Act 4 宽景：~28mm 正对钟面，完整收入整面钟窗）
    cam = bpy.data.cameras.new("QA_Cam")
    cam.lens = 28.0
    cam.sensor_width = 36.0
    co = bpy.data.objects.new("QA_Cam", cam)
    co.location = (0.0, -3.0, 1.50)
    co.rotation_euler = (Vector((0.0, cy, 2.10)) - Vector(co.location)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(co)
    scene.camera = co


def _stack_pngs(paths, out_path):
    import numpy as np
    arrs = []
    for p in paths:
        im = bpy.data.images.load(p)
        w, h = im.size
        arr = np.empty(w * h * 4, dtype=np.float32)
        im.pixels.foreach_get(arr)
        arrs.append(arr.reshape(h, w, 4))
        bpy.data.images.remove(im)
    for a in arrs:                                   # 面板间留 4px 亮色分隔线
        a[:4, :, :3] = 0.85
    sheet = np.concatenate(arrs[::-1], axis=0)        # 图像行自下而上 → 顶部面板放最高行
    H, W, _ = sheet.shape
    out = bpy.data.images.new("city_qa_sheet", W, H, alpha=True)
    out.pixels.foreach_set(sheet.ravel())
    out.filepath_raw = out_path
    out.file_format = "PNG"
    out.save()
    bpy.data.images.remove(out)


def selftest(render=True):
    import py_compile
    py_compile.compile(os.path.abspath(__file__), cfile=os.path.join(tempfile.gettempdir(), "mod_city_rain_sky.pyc"),
                       doraise=True)
    print("[1/6] py_compile OK")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = FS.FRAME_START, FS.FRAME_END
    scene.render.fps = FS.FPS
    res = build_city_rain_sky(scene)
    print(f"[2/6] build OK: {res['building_count']} 座楼, 城区 {list(res['districts'])}")

    # --- 硬校验 -----------------------------------------------------------
    assert _count_drivers() == 0, "存在 Python Driver！"
    assert _count_fonts() == 0, "存在 FONT 文字物体！"
    assert res["building_count"] >= 110, f"楼体数不足：{res['building_count']}"
    assert len(res["districts"]) == 4 and len(res["nodes"]["district_powers"]) == 4
    for ob in bpy.data.objects:
        assert _finite(tuple(ob.location), tuple(ob.rotation_euler), tuple(ob.scale)), f"NaN: {ob.name}"
        if ob.type == "MESH":
            for v in ob.data.vertices:
                assert _finite(tuple(v.co)), f"NaN 顶点: {ob.name}"
    for m in bpy.data.materials:
        tree = m.node_tree
        if not tree:
            continue
        for n in tree.nodes:
            for s in n.inputs:
                dv = getattr(s, "default_value", None)
                if dv is None:
                    continue
                if hasattr(dv, "__len__"):
                    assert _finite(tuple(dv)), f"NaN 插槽: {m.name}/{n.name}"
                elif isinstance(dv, float):
                    assert _finite(dv), f"NaN 插槽: {m.name}/{n.name}"
    for tree in [res["world"].node_tree] + list(bpy.data.node_groups):
        for n in tree.nodes:
            for s in n.inputs:
                dv = getattr(s, "default_value", None)
                if dv is None:
                    continue
                if hasattr(dv, "__len__"):
                    assert _finite(tuple(dv)), f"NaN 插槽: {tree.name}/{n.name}"
                elif isinstance(dv, float):
                    assert _finite(dv), f"NaN 插槽: {tree.name}/{n.name}"
    for idb in list(bpy.data.objects) + list(bpy.data.lights) + list(bpy.data.worlds):
        ad = getattr(idb, "animation_data", None)
        if ad and ad.action:
            for fc in _fcurves_of(idb):
                for kp in fc.keyframe_points:
                    assert _finite(kp.co[0], kp.co[1]), f"NaN 关键帧: {idb.name}/{fc.data_path}"
    for mat in bpy.data.materials:
        if mat.name.startswith("City_District_"):
            assert mat.cycles.emission_sampling == "NONE", f"{mat.name} 未关闭 emission_sampling"

    # 楼体包围盒：Y ∈ [16, 96]，楼顶 Z ∈ [-3.0, 1.55]
    ymin, ymax, zmax = 1e9, -1e9, -1e9
    for ob in res["districts"].values():
        for v in ob.data.vertices:
            ymin, ymax, zmax = min(ymin, v.co.y), max(ymax, v.co.y), max(zmax, v.co.z)
    assert ymin >= FS.CITY_CONTRACT["y_range"][0] - 1e-4 and ymax <= FS.CITY_CONTRACT["y_range"][1] + 1e-4, \
        f"城市 Y 越界: {ymin:.2f}..{ymax:.2f}"
    assert CITY_MIN_TOP_Z - 1e-4 <= zmax <= CITY_TOP_Z + 1e-4, f"楼顶越界: {zmax:.3f}"
    t_lo, t_hi = res["top_z_range"]
    assert CITY_MIN_TOP_Z <= t_lo and t_hi <= CITY_TOP_Z, f"楼顶设计高度越界: {t_lo:.2f}..{t_hi:.2f}"
    assert abs(zmax - t_hi) < 1e-3, f"网格最高点 {zmax:.3f} != 设计楼顶 {t_hi:.3f}"

    # 细雨几何：宽度 ≤ 2.5 mm；不透明度 f1=1 → f580=0
    for ob in res["rain_objs"]:
        me = ob.data
        for poly in me.polygons:
            vs = [me.vertices[i].co for i in poly.vertices]
            widths = [(vs[k] - vs[(k + 1) % len(vs)]).length for k in range(len(vs))]
            widths.sort()
            assert widths[0] <= RAIN_WIDTH_MAX + 1e-6 and widths[1] <= RAIN_WIDTH_MAX + 1e-6, \
                f"{ob.name} 雨丝过宽: {widths[0]*1000:.2f} mm"
    ro = res["nodes"]["rain_opacity"]
    assert abs(_eval_socket(ro.outputs[0], 1) - 1.0) < 1e-4 and _eval_socket(ro.outputs[0], 580) < 1e-4
    dg = res["lights"]["dawn_gold"].data
    assert abs(_eval_prop(dg, "energy", 556)) < 1e-4 and _eval_prop(dg, "energy", 680) > 1.0
    assert _eval_prop(res["lights"]["moon_rim"].data, "energy", 84) > 1.0

    # 三阶段灯光功率
    for i, node in enumerate(res["nodes"]["district_powers"]):
        p84, p288, p684 = (_eval_socket(node.outputs[0], f) for f in (84, 288, 684))
        assert abs(p84 - 1.0) < 1e-4, f"District_{i} f84 power={p84}"
        assert p288 <= 0.05, f"District_{i} f288 power={p288}"
        assert p684 >= 1.2, f"District_{i} f684 power={p684}"
        print(f"      District_{i}: f84={p84:.3f}  f288={p288:.3f}  f684={p684:.3f}")
    sc = res["nodes"]["sky_clear_fac"]
    assert _eval_socket(sc.outputs[0], 84) < 1e-4 and _eval_socket(sc.outputs[0], 684) > 0.999

    # 雨丝：始终在窗外 Y ≥ 4.5 m，f684 隐藏
    for f in (1, 120, 300, 540, 581):
        scene.frame_set(f)
        for ob in res["rain_objs"]:
            ys = [(ob.matrix_world @ Vector(c)).y for c in ob.bound_box]
            assert min(ys) >= 4.5, f"{ob.name} f{f} 雨丝进入室内: minY={min(ys):.3f}"
            assert max(ys) <= RAIN_Y_MAX + 1e-3, f"{ob.name} 超出 Y 上限"
    scene.frame_set(684)
    for ob in res["rain_objs"]:
        assert ob.hide_render and ob.hide_viewport, f"{ob.name} f684 未隐藏"
    scene.frame_set(84)
    for ob in res["rain_objs"]:
        assert not ob.hide_render, f"{ob.name} f84 不应隐藏"
    print("[3/6] 校验 OK：零 Driver / 零 FONT / 零 NaN / 灯光三阶段 / 雨丝窗外且 f684 隐藏")

    if not render:
        return res

    # --- 渲染 3 宫格（纯 CPU Cycles 16spp） ---------------------------------
    _qa_stage(scene)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 16
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"
    os.makedirs(FS.OUT_DIR, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="clock_city_qa_")
    panels = []
    for f in (84, 288, 684):
        scene.frame_set(f)
        p = os.path.join(tmp, f"city_f{f:04d}.png")
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        assert os.path.isfile(p) and os.path.getsize(p) > 50_000, f"f{f} 渲染失败"
        panels.append(p)
        print(f"[4/6] rendered f{f} -> {p}")
    sheet = os.path.join(FS.OUT_DIR, "city_qa_sheet.png")
    _stack_pngs(panels, sheet)
    assert os.path.isfile(sheet) and os.path.getsize(sheet) > 100_000
    print(f"[5/6] QA sheet -> {sheet}  (上 f84 雨夜暖灯 / 中 f288 全城断电 / 下 f684 云散星晴重燃)")
    print(f"[6/6] SELFTEST PASS  panels={tmp}")
    return res


if __name__ == "__main__":
    selftest(render="--no-render" not in sys.argv)
