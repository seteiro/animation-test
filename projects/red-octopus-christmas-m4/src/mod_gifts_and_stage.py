# ============================================================================
#  mod_gifts_and_stage.py — 《麦芽糖的圣诞礼物工坊》高定道具 / 打包舞台 / 互动圣诞树 / 3D 祝福字
#  契约: src/film_spec.py (严禁修改)
#  运行: /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P src/mod_gifts_and_stage.py
#  硬件红线: 所有自测渲染强制 CYCLES + CPU (compute_device_type = 'NONE')
# ============================================================================
import bpy
import bmesh
import json
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from math import cos, sin, pi, radians, hypot
from mathutils import Vector, Matrix

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import film_spec as FS  # noqa: E402

COLLECTION_NAME = "Hero_Gifts_And_Stage"
TITLE_GROUP_POS = (FS.TITLE_MAIN_POS[0], FS.TITLE_MAIN_POS[1], 1.680)

_SCENE = None          # 构建期间缓存的场景 (供字体网格求值用)
_PIL_OK = None         # 系统 python3 + PIL 是否可用
_MASK_CACHE = {}       # 文字蒙版缓存
_FONT_CACHE = {}       # 字体网格缓存
_TEXTURE_IMAGES = {}   # 名称 -> bpy image (全部 pack)

_SYS_PY = "/usr/bin/python3"
_FS = "/System/Library/Fonts/Supplemental"
_FONT = {
    "serif_bold": (os.path.join(_FS, "Didot.ttc"), 2),
    "serif": (os.path.join(_FS, "Baskerville.ttc"), 0),
    "sans": ("/System/Library/Fonts/HelveticaNeue.ttc", 0),
    "sans_bold": (os.path.join(_FS, "Futura.ttc"), 2),
    "sans_med": (os.path.join(_FS, "Futura.ttc"), 0),
    "script": (os.path.join(_FS, "SnellRoundhand.ttc"), 0),
}
# Blender 字体对象用的路径 (自动探测 + 优雅兜底)
_TITLE_FONTS = [
    os.path.join(_FS, "SnellRoundhand.ttc"),
    os.path.join(_FS, "Zapfino.ttf"),
    os.path.join(_FS, "Georgia.ttf"),
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
]
_SUB_FONTS = [
    os.path.join(_FS, "Futura.ttc"),
    "/System/Library/Fonts/HelveticaNeue.ttc",
    os.path.join(_FS, "Arial.ttf"),
    os.path.join(_FS, "Georgia.ttf"),
]


# ============================================================================
#  0. 基础工具
# ============================================================================
def _clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def _pick_font(paths):
    for p in paths:
        if os.path.exists(p):
            try:
                return bpy.data.fonts.load(p, check_existing=True)
            except Exception:
                continue
    return None


def _pil_available():
    global _PIL_OK
    if _PIL_OK is not None:
        return _PIL_OK
    if os.environ.get("MAIYATANG_NO_PIL") == "1":
        _PIL_OK = False
        return _PIL_OK
    try:
        r = subprocess.run([_SYS_PY, "-c", "import PIL; print(PIL.__version__)"],
                           capture_output=True, timeout=30)
        _PIL_OK = (r.returncode == 0)
    except Exception:
        _PIL_OK = False
    return _PIL_OK


# ---------------------------------------------------------------- PNG 读写
def _write_png(path, arr):
    a = np.clip(arr, 0.0, 1.0)
    if a.ndim == 2:
        a = np.repeat(a[:, :, None], 3, axis=2)
    a8 = (a * 255.0 + 0.5).astype(np.uint8)
    h, w = a8.shape[:2]
    raw = b"".join(b"\x00" + a8[y].tobytes() for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def _read_png(path):
    img = bpy.data.images.load(path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    arr = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(arr)
    arr = arr.reshape(h, w, 4)[::-1, :, :3].copy()
    bpy.data.images.remove(img)
    return arr


import numpy as np  # noqa: E402  (Blender 自带 numpy)


# ============================================================================
#  1. 程序化贴图 (numpy SDF 光栅化 + PIL/字体网格双通道文字)
# ============================================================================
class _Canvas:
    """numpy 画布: SDF 抗锯齿形状 + 烫金蒙版层."""

    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.rgb = np.empty((h, w, 3), np.float32)
        self.rgb[:] = np.array(bg, np.float32) / 255.0
        self.foil = np.zeros((h, w), np.float32)

    # ---- 内部
    def _clip(self, x0, y0, x1, y1):
        x0 = max(0, int(math.floor(x0)))
        y0 = max(0, int(math.floor(y0)))
        x1 = min(self.w, int(math.ceil(x1)))
        y1 = min(self.h, int(math.ceil(y1)))
        if x1 <= x0 or y1 <= y0:
            return None
        return x0, y0, x1, y1

    def _grid(self, box):
        x0, y0, x1, y1 = box
        px = np.arange(x0, x1, dtype=np.float32)[None, :] + 0.5
        py = np.arange(y0, y1, dtype=np.float32)[:, None] + 0.5
        return px, py

    def _blend(self, box, alpha, color, foil=None):
        x0, y0, x1, y1 = box
        a = alpha[:, :, None]
        sub = self.rgb[y0:y1, x0:x1]
        sub[:] = sub * (1.0 - a) + (np.array(color, np.float32) / 255.0) * a
        if foil is not None:
            f = self.foil[y0:y1, x0:x1]
            f[:] = np.maximum(f, alpha * foil)

    @staticmethod
    def _sd_rrect(px, py, cx, cy, hx, hy, rr):
        qx = np.abs(px - cx) - (hx - rr)
        qy = np.abs(py - cy) - (hy - rr)
        return np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2) + np.minimum(np.maximum(qx, qy), 0) - rr

    # ---- 形状
    def rect(self, x0, y0, x1, y1, color, r=0.0, foil=None):
        box = self._clip(x0 - 2, y0 - 2, x1 + 2, y1 + 2)
        if not box:
            return
        px, py = self._grid(box)
        sd = self._sd_rrect(px, py, (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2,
                            min(r, (x1 - x0) / 2, (y1 - y0) / 2))
        self._blend(box, np.clip(0.5 - sd, 0, 1), color, foil)

    def ring(self, x0, y0, x1, y1, color, width, r=0.0, foil=None):
        box = self._clip(x0 - width - 2, y0 - width - 2, x1 + width + 2, y1 + width + 2)
        if not box:
            return
        px, py = self._grid(box)
        sd = self._sd_rrect(px, py, (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2,
                            min(r, (x1 - x0) / 2, (y1 - y0) / 2))
        self._blend(box, np.clip(0.5 - (np.abs(sd) - width / 2), 0, 1), color, foil)

    def ellipse(self, cx, cy, rx, ry, color, foil=None):
        box = self._clip(cx - rx - 2, cy - ry - 2, cx + rx + 2, cy + ry + 2)
        if not box:
            return
        px, py = self._grid(box)
        d = (np.sqrt(((px - cx) / rx) ** 2 + ((py - cy) / ry) ** 2) - 1.0) * min(rx, ry)
        self._blend(box, np.clip(0.5 - d, 0, 1), color, foil)

    def poly(self, pts, color, foil=None):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        box = self._clip(min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2)
        if not box:
            return
        x0, y0, x1, y1 = box
        acc = np.zeros((y1 - y0, x1 - x0), np.float32)
        n = len(pts)
        for ox, oy in ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)):
            px = (np.arange(x0, x1, dtype=np.float32) + ox)[None, :]
            py = (np.arange(y0, y1, dtype=np.float32) + oy)[:, None]
            ins = np.zeros(acc.shape, bool)
            for i in range(n):
                ax, ay = pts[i]
                bx, by = pts[(i + 1) % n]
                if abs(by - ay) < 1e-9:
                    continue
                cond = (ay > py) != (by > py)
                xi = (bx - ax) * (py - ay) / (by - ay) + ax
                ins ^= cond & (px < xi)
            acc += ins
        self._blend(box, acc / 4.0, color, foil)

    def line(self, pts, color, width, foil=None, closed=False):
        P = list(pts) + ([pts[0]] if closed else [])
        for (ax, ay), (bx, by) in zip(P[:-1], P[1:]):
            box = self._clip(min(ax, bx) - width - 2, min(ay, by) - width - 2,
                             max(ax, bx) + width + 2, max(ay, by) + width + 2)
            if not box:
                continue
            px, py = self._grid(box)
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy + 1e-9
            t = np.clip(((px - ax) * dx + (py - ay) * dy) / l2, 0, 1)
            d = np.hypot(px - (ax + t * dx), py - (ay + t * dy))
            self._blend(box, np.clip(0.5 - (d - width / 2), 0, 1), color, foil)

    def text(self, mask, cx, cy, color, anchor="mm", foil=None, max_w=None):
        m = mask
        if max_w and m.shape[1] > max_w:
            s = max_w / m.shape[1]
            m = _resize_mask(m, max(1, int(m.shape[1] * s)), max(1, int(m.shape[0] * s)))
        h, w = m.shape
        x0 = int(round(cx - w / 2)) if anchor[0] == "m" else (int(round(cx)) if anchor[0] == "l" else int(round(cx - w)))
        y0 = int(round(cy - h / 2)) if anchor[1] == "m" else (int(round(cy)) if anchor[1] == "t" else int(round(cy - h)))
        box = self._clip(x0, y0, x0 + w, y0 + h)
        if not box:
            return
        bx0, by0, bx1, by1 = box
        sub = m[by0 - y0:by1 - y0, bx0 - x0:bx1 - x0]
        self._blend(box, sub, color, foil)

    def grad(self, x0, y0, x1, y1, c_top, c_bot, foil=None, horizontal=False):
        box = self._clip(x0, y0, x1, y1)
        if not box:
            return
        px, py = self._grid(box)
        t = (px - x0) / max(1e-6, (x1 - x0)) if horizontal else (py - y0) / max(1e-6, (y1 - y0))
        t = np.clip(t, 0, 1)[:, :, None]
        col = (np.array(c_top, np.float32)[None, None, :] * (1 - t)
               + np.array(c_bot, np.float32)[None, None, :] * t) / 255.0
        self.rgb[box[1]:box[3], box[0]:box[2]] = col
        if foil is not None:
            f = self.foil[box[1]:box[3], box[0]:box[2]]
            f[:] = np.maximum(f, foil)

    def noise(self, amount, seed=0, streak=None):
        rng = np.random.default_rng(seed)
        if streak:
            n = rng.random((self.h, max(1, int(math.ceil(self.w / float(streak))))), dtype=np.float32)
            n = np.repeat(n, streak, axis=1)[:, :self.w]
        else:
            n = rng.random((self.h, self.w), dtype=np.float32)
        n = (n - n.mean()) * amount
        self.rgb += n[:, :, None]

    def save(self, path):
        _write_png(path, self.rgb)


def _resize_mask(m, nw, nh):
    h, w = m.shape
    ys = (np.arange(nh) + 0.5) * h / nh
    xs = (np.arange(nw) + 0.5) * w / nw
    y0 = np.clip(np.floor(ys).astype(int), 0, h - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, w - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    fy = (ys - y0)[:, None]
    fx = (xs - x0)[None, :]
    return (m[y0][:, x0] * (1 - fy) * (1 - fx) + m[y0][:, x1] * (1 - fy) * fx
            + m[y1][:, x0] * fy * (1 - fx) + m[y1][:, x1] * fy * fx).astype(np.float32)


def _box_blur(a, r):
    if r < 1:
        return a
    k = 2 * r + 1
    pad = np.pad(a, ((r, r), (r, r)), mode="edge")
    c = np.cumsum(np.cumsum(pad, axis=0), axis=1)
    c = np.pad(c, ((1, 0), (1, 0)))
    out = (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / float(k * k)
    return out[:a.shape[0], :a.shape[1]]


def _gauss(a, r, n=3):
    for _ in range(n):
        a = _box_blur(a, r)
    return a


# ---------------------------------------------------------------- 文字蒙版
_PIL_TXT_SCRIPT = r'''
import sys, json, struct
from PIL import Image, ImageDraw, ImageFont
spec = json.loads(sys.argv[1])
outdir = sys.argv[2]
for i, it in enumerate(spec):
    font = ImageFont.truetype(it["font"], int(it["size"]), index=int(it.get("index", 0)))
    tr = float(it.get("tracking", 0))
    pad = 6
    if tr:
        widths = [font.getlength(ch) for ch in it["text"]]
        total = sum(widths) + tr * (len(it["text"]) - 1)
        asc, desc = font.getmetrics()
        img = Image.new("L", (int(total + 2 * pad), int(asc + desc + 2 * pad)), 0)
        d = ImageDraw.Draw(img)
        x = pad
        for ch, wd in zip(it["text"], widths):
            d.text((x, pad), ch, font=font, fill=255)
            x += wd + tr
    else:
        l, t, r, b = font.getbbox(it["text"])
        img = Image.new("L", (int(r - l + 2 * pad), int(b - t + 2 * pad)), 0)
        ImageDraw.Draw(img).text((pad - l, pad - t), it["text"], font=font, fill=255)
    bb = img.getbbox()
    if bb:
        img = img.crop(bb)
    with open("%s/t%03d.bin" % (outdir, i), "wb") as f:
        f.write(struct.pack(">II", img.size[0], img.size[1]))
        f.write(img.tobytes())
print("TEXTOK", len(spec))
'''


def _pil_text_mask(text, font_path, index, size, tracking):
    d = tempfile.mkdtemp(prefix="m4txt_")
    try:
        spec = json.dumps([{"text": text, "font": font_path, "index": index,
                            "size": int(size), "tracking": tracking}])
        r = subprocess.run([_SYS_PY, "-c", _PIL_TXT_SCRIPT, spec, d],
                           capture_output=True, timeout=90)
        if r.returncode != 0:
            return None
        with open(os.path.join(d, "t000.bin"), "rb") as f:
            w, h = struct.unpack(">II", f.read(8))
            arr = np.frombuffer(f.read(), np.uint8).reshape(h, w).astype(np.float32) / 255.0
        return arr
    except Exception:
        return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _font_mesh(text, font_path, size=1.0, extrude=0.0, bevel=0.0, res=8, bevel_res=2):
    """用 Blender 字体曲线生成网格 (XY 平面, 原点居中). 返回 (mesh, bbox)."""
    key = (text, font_path, size, extrude, bevel, res, bevel_res)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    font = bpy.data.fonts.load(font_path, check_existing=True)
    cu = bpy.data.curves.new("tmp_font", "FONT")
    cu.body = text
    cu.font = font
    cu.size = size
    cu.extrude = extrude
    cu.bevel_depth = bevel
    cu.bevel_resolution = bevel_res
    cu.resolution_u = res
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    ob = bpy.data.objects.new("tmp_font", cu)
    scn = _SCENE if _SCENE is not None else bpy.context.scene
    scn.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    xs = [v.co.x for v in me.vertices]
    ys = [v.co.y for v in me.vertices]
    zs = [v.co.z for v in me.vertices]
    bb = (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))
    me.transform(Matrix.Translation((-(bb[0] + bb[1]) / 2, -(bb[2] + bb[3]) / 2, -(bb[4] + bb[5]) / 2)))
    _FONT_CACHE[key] = (me, bb)
    return _FONT_CACHE[key]


def _raster_tris(me, scale, ox, oy, W, H, mask):
    me.calc_loop_triangles()
    co = np.array([v.co[:2] for v in me.vertices], np.float32) * scale
    for tri in me.loop_triangles:
        p = co[list(tri.vertices)]
        px = p[:, 0] + ox
        py = oy - p[:, 1]
        x0 = int(max(0, math.floor(px.min())))
        x1 = int(min(W, math.ceil(px.max()) + 1))
        y0 = int(max(0, math.floor(py.min())))
        y1 = int(min(H, math.ceil(py.max()) + 1))
        if x1 <= x0 or y1 <= y0:
            continue
        gx = np.arange(x0, x1, dtype=np.float32)[None, :] + 0.5
        gy = np.arange(y0, y1, dtype=np.float32)[:, None] + 0.5
        ax, ay = px[0], py[0]
        bx, by = px[1], py[1]
        cx, cy = px[2], py[2]
        d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(d) < 1e-9:
            continue
        l1 = ((by - cy) * (gx - cx) + (cx - bx) * (gy - cy)) / d
        l2 = ((cy - ay) * (gx - cx) + (ax - cx) * (gy - cy)) / d
        l3 = 1.0 - l1 - l2
        ins = (l1 >= -1e-4) & (l2 >= -1e-4) & (l3 >= -1e-4)
        sub = mask[y0:y1, x0:x1]
        sub[ins] = 1.0


def _mesh_text_mask(text, font_path, size, tracking):
    """纯 Python 兜底: 字体网格三角形光栅化 (2x 超采样抗锯齿)."""
    ss = 2
    size_s = size * ss
    x_cursor = 0.0
    parts = []
    for ch in text:
        if ch == " ":
            x_cursor += size_s * 0.30 + tracking * ss
            continue
        me, bb = _font_mesh(ch, font_path, 1.0, 0.0, 0.0, 6)
        w = (bb[1] - bb[0]) * size_s
        parts.append((me, bb, x_cursor))
        x_cursor += w + tracking * ss
    total_w = max(1, int(x_cursor))
    asc = int(size_s * 0.95)
    desc = int(size_s * 0.35)
    W, H = total_w + 8, asc + desc + 8
    W += W % 2
    H += H % 2
    mask = np.zeros((H, W), np.float32)
    for me, bb, x in parts:
        _raster_tris(me, size_s, 4 + x + (bb[1] - bb[0]) * size_s / 2, 4 + asc, W, H, mask)
    m = mask.reshape(H // ss, ss, W // ss, ss).mean(axis=(1, 3))
    ys, xs = np.nonzero(m > 0.02)
    if len(ys) == 0:
        return np.zeros((4, 4), np.float32)
    return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def _text_mask(text, font_key, size, tracking=0.0):
    key = (text, font_key, size, tracking)
    if key in _MASK_CACHE:
        return _MASK_CACHE[key]
    path, idx = _FONT[font_key]
    m = None
    if _pil_available():
        m = _pil_text_mask(text, path, idx, size, tracking)
    if m is None:
        m = _mesh_text_mask(text, path, size, tracking)
    _MASK_CACHE[key] = m
    return m


# ---------------------------------------------------------------- 图形元素
def _star4_pts(cx, cy, r, inner=0.34, rot=0.0):
    pts = []
    for i in range(8):
        a = rot + i * pi / 4
        rr = r if i % 2 == 0 else r * inner
        pts.append((cx + rr * cos(a), cy + rr * sin(a)))
    return pts


def _wave_pts(x0, y0, w, h, n=64):
    """MiniMax 波形 (心电折线风格 M 波形)."""
    keys = [(0.00, 0.50), (0.16, 0.50), (0.24, 0.18), (0.33, 0.86), (0.42, 0.30),
            (0.50, 0.66), (0.58, 0.12), (0.66, 0.80), (0.74, 0.46), (0.86, 0.50), (1.00, 0.50)]
    return [(x0 + kx * w, y0 + ky * h) for kx, ky in keys]


def _holly(cv, cx, cy, s, flip=1):
    """圣诞冬青叶 + 浆果."""
    leaf = (26, 108, 54)
    leaf_d = (16, 78, 38)
    for k, (ang, ln) in enumerate(((0.55, 1.0), (-0.35, 0.85))):
        a = ang * flip
        dx, dy = cos(a), sin(a)
        nx, ny = -dy, dx
        base = (cx + dx * s * 0.18, cy + dy * s * 0.18)
        tip = (cx + dx * s * (0.18 + ln), cy + dy * s * (0.18 + ln))
        mid = (cx + dx * s * (0.18 + ln * 0.5), cy + dy * s * (0.18 + ln * 0.5))
        w = s * 0.30
        pts = [base,
               (mid[0] + nx * w, mid[1] + ny * w),
               (mid[0] + nx * w * 0.5 + dx * s * 0.22, mid[1] + ny * w * 0.5 + dy * s * 0.22),
               tip,
               (mid[0] - nx * w * 0.5 + dx * s * 0.22, mid[1] - ny * w * 0.5 + dy * s * 0.22),
               (mid[0] - nx * w, mid[1] - ny * w)]
        cv.poly(pts, leaf)
        cv.line([base, tip], leaf_d, max(2.0, s * 0.035))
    for bx, by in ((0.02, 0.02), (-0.14, 0.10), (0.12, -0.12)):
        cv.ellipse(cx + bx * s * flip, cy + by * s, s * 0.15, s * 0.15, (188, 26, 34))
        cv.ellipse(cx + bx * s * flip - s * 0.04, cy + by * s - s * 0.05, s * 0.05, s * 0.05, (240, 120, 120))


# ---------------------------------------------------------------- 各贴图设计
def _design_greeting_card(w=2000, h=1200):
    cv = _Canvas(w, h, (247, 240, 223))
    cv.noise(0.022, seed=3)
    gold = (206, 158, 72)
    gold_hi = (240, 208, 132)
    # 外层烫金边框 + 内层细边
    cv.ring(44, 44, w - 44, h - 44, gold, 13, r=30, foil=1.0)
    cv.ring(44, 44, w - 44, h - 44, gold_hi, 4, r=30, foil=1.0)
    cv.ring(84, 84, w - 84, h - 84, gold, 4.5, r=16, foil=1.0)
    for cx, cy in ((84, 84), (w - 84, 84), (84, h - 84), (w - 84, h - 84)):
        cv.poly(_star4_pts(cx, cy, 26, 0.36, rot=pi / 4), gold_hi, foil=1.0)
    # 顶部: 冬青 + MiniMax 波形徽标
    cx, cy = w / 2, 212
    _holly(cv, cx - 330, cy + 6, 150, flip=-1)
    _holly(cv, cx + 330, cy + 6, 150, flip=1)
    cv.ellipse(cx, cy, 112, 112, (176, 22, 34))
    cv.ring(cx - 112, cy - 112, cx + 112, cy + 112, gold_hi, 9, r=112, foil=1.0)
    cv.line(_wave_pts(cx - 78, cy - 42, 156, 84), (255, 236, 190), 13, foil=1.0)
    # 主文
    crimson = (124, 18, 34)
    m1 = _text_mask("For MiniMax", "serif_bold", 214)
    cv.text(m1, w / 2, 520, crimson, max_w=w - 300)
    m2 = _text_mask("Subscribers", "serif_bold", 214)
    cv.text(m2, w / 2, 760, crimson, max_w=w - 300)
    # 金色分隔线
    cv.line([(w / 2 - 420, 892), (w / 2 - 34, 892)], gold, 5, foil=1.0)
    cv.line([(w / 2 + 34, 892), (w / 2 + 420, 892)], gold, 5, foil=1.0)
    cv.poly(_star4_pts(w / 2, 892, 24, 0.36), gold_hi, foil=1.0)
    # 底部小字
    m3 = _text_mask("Preparing Christmas Gifts", "serif", 92, tracking=5)
    cv.text(m3, w / 2 - 34, 1004, (122, 70, 24), foil=0.85)
    cv.poly(_star4_pts(w / 2 + m3.shape[1] / 2 + 34, 1004, 26, 0.34), gold_hi, foil=1.0)
    return cv


def _design_reset_front(w=2048, h=1284):
    cv = _Canvas(w, h, (11, 11, 14))
    # 拉丝质感
    cv.noise(0.030, seed=11, streak=48)
    cv.grad(0, 0, w, h, (26, 24, 22), (6, 6, 9))
    cv.noise(0.022, seed=12, streak=96)
    gold = (224, 178, 92)
    gold_hi = (255, 232, 168)
    gold_dk = (150, 108, 44)
    cv.ring(52, 52, w - 52, h - 52, gold, 9, r=44, foil=1.0)
    cv.ring(74, 74, w - 74, h - 74, gold_dk, 3, r=30, foil=1.0)
    # 左上 MiniMax 波形徽标
    cv.line(_wave_pts(170, 150, 300, 150), gold_hi, 15, foil=1.0)
    cv.ring(132, 112, 508, 338, gold_dk, 4, r=26, foil=1.0)
    # 右上 MINIMAX
    m = _text_mask("MINIMAX", "sans_bold", 78, tracking=16)
    cv.text(m, w - 190, 232, gold_hi, anchor="rm", foil=1.0)
    # 中央大字 RESET CARD
    m = _text_mask("RESET CARD", "sans_bold", 268, tracking=10)
    y0 = 560
    hh = m.shape[0]
    x0 = int(round(w / 2 - m.shape[1] / 2))
    cv.text(m, w / 2, y0, (255, 255, 255), max_w=w - 320)
    # 渐变鎏金覆盖
    sub = cv.rgb[y0 - hh // 2:y0 - hh // 2 + hh, x0:x0 + m.shape[1]]
    t = np.linspace(0, 1, sub.shape[0], dtype=np.float32)[:, None, None]
    g = (np.array(gold_hi, np.float32) * (1 - t) + np.array(gold_dk, np.float32) * t) / 255.0
    a = np.clip(m[:sub.shape[0], :sub.shape[1]], 0, 1)[:, :, None]
    sub[:] = sub * (1 - a) + g * a
    cv.foil[y0 - hh // 2:y0 - hh // 2 + hh, x0:x0 + m.shape[1]] = np.maximum(
        cv.foil[y0 - hh // 2:y0 - hh // 2 + hh, x0:x0 + m.shape[1]], a[:, :, 0])
    # 副标
    m2 = _text_mask("MINIMAX  ·  100% QUOTA", "sans_med", 92, tracking=10)
    cv.text(m2, w / 2, 838, gold, foil=1.0)
    cv.line([(w / 2 - 520, 934), (w / 2 + 520, 934)], gold_dk, 3.5, foil=1.0)
    # 金色芯片
    cx0, cy0, cw, ch = 150, 990, 340, 220
    cv.rect(cx0, cy0, cx0 + cw, cy0 + ch, gold, r=30, foil=1.0)
    cv.ring(cx0 + 14, cy0 + 14, cx0 + cw - 14, cy0 + ch - 14, gold_dk, 5, r=20, foil=1.0)
    for i in range(4):
        yy = cy0 + 46 + i * 44
        cv.line([(cx0 + 30, yy), (cx0 + cw - 30, yy)], gold_dk, 5, foil=1.0)
    for xx in (cx0 + cw * 0.33, cx0 + cw * 0.66):
        cv.line([(xx, cy0 + 24), (xx, cy0 + ch - 24)], gold_dk, 5, foil=1.0)
    # 右下 100% 徽记
    cv.ring(w - 400, 968, w - 140, 1228, gold, 7, r=130, foil=1.0)
    m3 = _text_mask("100%", "sans_bold", 96)
    cv.text(m3, w - 270, 1098, gold_hi, foil=1.0)
    return cv


def _design_reset_back(w=2048, h=1284):
    cv = _Canvas(w, h, (10, 10, 13))
    cv.grad(0, 0, w, h, (22, 20, 19), (6, 6, 9))
    cv.noise(0.024, seed=21, streak=64)
    gold = (224, 178, 92)
    gold_hi = (255, 232, 168)
    gold_dk = (150, 108, 44)
    cv.ring(52, 52, w - 52, h - 52, gold, 9, r=44, foil=1.0)
    cv.line(_wave_pts(w / 2 - 480, 360, 960, 400), gold_hi, 34, foil=1.0)
    m = _text_mask("MINIMAX", "sans_bold", 150, tracking=30)
    cv.text(m, w / 2, 880, gold_hi, foil=1.0)
    m2 = _text_mask("RESET CARD  ·  100% QUOTA", "sans_med", 62, tracking=12)
    cv.text(m2, w / 2, 1040, gold, foil=1.0)
    cv.rect(0, h - 92, w, h, gold_dk, foil=1.0)
    return cv


def _design_tag(label, w=640, h=400):
    cv = _Canvas(w, h, (250, 243, 226))
    cv.noise(0.018, seed=5)
    gold = (204, 156, 70)
    gold_hi = (240, 208, 132)
    cv.ring(20, 20, w - 20, h - 20, gold, 10, r=26, foil=1.0)
    cv.ring(42, 42, w - 42, h - 42, gold_hi, 3.5, r=16, foil=1.0)
    cv.ellipse(w / 2, 66, 20, 20, (60, 40, 24))
    cv.ring(w / 2 - 26, 40, w / 2 + 26, 92, gold, 6, r=26, foil=1.0)
    m = _text_mask(label, "serif_bold", 176)
    cv.text(m, w / 2, 236, (126, 18, 34), max_w=w - 104)
    cv.line([(120, 340), (w - 120, 340)], gold, 4, foil=1.0)
    cv.poly(_star4_pts(w / 2, 340, 18, 0.36), gold_hi, foil=1.0)
    return cv


def _build_textures():
    """生成全部贴图 PNG -> 载入 bpy image -> pack(). 返回 {name: image}."""
    d = tempfile.mkdtemp(prefix="m4tex_")
    out = {}
    try:
        jobs = [
            ("greeting_card", _design_greeting_card(), True),
            ("reset_front", _design_reset_front(), True),
            ("reset_back", _design_reset_back(), True),
            ("tag1", _design_tag("Gift #1"), True),
            ("tag2", _design_tag("Gift #2"), True),
            ("tag3", _design_tag("Gift #3"), True),
        ]
        for name, cv, want_foil in jobs:
            p = os.path.join(d, name + ".png")
            cv.save(p)
            img = bpy.data.images.load(p, check_existing=False)
            img.name = "M4_" + name
            img.colorspace_settings.name = "sRGB"
            img.pack()
            out[name] = img
            _TEXTURE_IMAGES[name] = img
            if want_foil:
                pf = os.path.join(d, name + "_foil.png")
                _write_png(pf, cv.foil)
                fi = bpy.data.images.load(pf, check_existing=False)
                fi.name = "M4_" + name + "_foil"
                fi.colorspace_settings.name = "Non-Color"
                fi.pack()
                out[name + "_foil"] = fi
                _TEXTURE_IMAGES[name + "_foil"] = fi
            if name.startswith("reset"):
                pg = os.path.join(d, name + "_glow.png")
                _write_png(pg, np.clip(_gauss(cv.foil, 14, 3) * 1.6, 0, 1))
                gi = bpy.data.images.load(pg, check_existing=False)
                gi.name = "M4_" + name + "_glow"
                gi.colorspace_settings.name = "Non-Color"
                gi.pack()
                out[name + "_glow"] = gi
                _TEXTURE_IMAGES[name + "_glow"] = gi
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return out


# ============================================================================
#  2. 材质
# ============================================================================
def _new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    return m, nt, b


def _simple_mat(name, base, metallic=0.0, rough=0.5, coat=0.0, sheen=0.0, trans=0.0,
                ior=1.45, emis=None, emis_s=0.0, sss=0.0, coat_rough=0.08, spec=0.5):
    m, nt, b = _new_mat(name)
    b.inputs["Base Color"].default_value = (base[0], base[1], base[2], 1.0)
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = rough
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = coat_rough
    b.inputs["Sheen Weight"].default_value = sheen
    b.inputs["Transmission Weight"].default_value = trans
    b.inputs["IOR"].default_value = ior
    b.inputs["Specular IOR Level"].default_value = spec
    if sss:
        b.inputs["Subsurface Weight"].default_value = sss
    if emis is not None:
        b.inputs["Emission Color"].default_value = (emis[0], emis[1], emis[2], 1.0)
        b.inputs["Emission Strength"].default_value = emis_s
    return m, nt, b


def _add_glow(nt, b, color, base, node_name, value, mask_socket=None):
    """可控自发光: Value(node_name) * base [ * mask ] -> Emission Strength."""
    v = nt.nodes.new("ShaderNodeValue")
    v.name = v.label = node_name
    v.outputs[0].default_value = value
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = base
    nt.links.new(v.outputs[0], mul.inputs[0])
    out = mul.outputs[0]
    if mask_socket is not None:
        mul2 = nt.nodes.new("ShaderNodeMath")
        mul2.operation = "MULTIPLY"
        nt.links.new(mul.outputs[0], mul2.inputs[0])
        nt.links.new(mask_socket, mul2.inputs[1])
        out = mul2.outputs[0]
    nt.links.new(out, b.inputs["Emission Strength"])
    b.inputs["Emission Color"].default_value = (color[0], color[1], color[2], 1.0)
    return v


def _add_glow_ranged(nt, b, color, node_name, value, mask_socket=None, glow_range=(0.15, 0.55, 0.28)):
    """可控 + 有界自发光: clamp(lo + Value(node_name) * k, lo, hi) [* mask] -> Emission Strength.

    node_name 仍是一个普通 Value 节点 (set_treasure_glow 照旧给它打关键帧), 但最终
    自发光被钳在 [lo, hi] 内, 既保证暗场不熄灭, 又不会在提亮时过曝糊掉烫金字。
    """
    lo, hi, k = glow_range
    v = nt.nodes.new("ShaderNodeValue")
    v.name = v.label = node_name
    v.outputs[0].default_value = value
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = k
    nt.links.new(v.outputs[0], mul.inputs[0])
    add = nt.nodes.new("ShaderNodeMath")
    add.operation = "ADD"
    add.inputs[1].default_value = lo
    nt.links.new(mul.outputs[0], add.inputs[0])
    cl = nt.nodes.new("ShaderNodeClamp")
    cl.inputs["Min"].default_value = lo
    cl.inputs["Max"].default_value = hi
    nt.links.new(add.outputs[0], cl.inputs["Value"])
    out = cl.outputs[0]
    if mask_socket is not None:
        mul2 = nt.nodes.new("ShaderNodeMath")
        mul2.operation = "MULTIPLY"
        nt.links.new(out, mul2.inputs[0])
        nt.links.new(mask_socket, mul2.inputs[1])
        out = mul2.outputs[0]
    nt.links.new(out, b.inputs["Emission Strength"])
    b.inputs["Emission Color"].default_value = (color[0], color[1], color[2], 1.0)
    return v


def _noise_color(nt, b, c1, c2, scale=18.0, rough=(0.45, 0.7), metallic=None):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = (c1[0], c1[1], c1[2], 1.0)
    mix.inputs["B"].default_value = (c2[0], c2[1], c2[2], 1.0)
    nt.links.new(nz.outputs["Fac"], mix.inputs["Factor"])
    nt.links.new(mix.outputs["Result"], b.inputs["Base Color"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = rough[0]
    mr.inputs["To Max"].default_value = rough[1]
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], b.inputs["Roughness"])
    if metallic is not None:
        b.inputs["Metallic"].default_value = metallic
    return nz


def _tex_mat(name, img, foil=None, glow=None, glow_node=None, glow_base=1.0, glow_color=(1.0, 0.72, 0.32),
             metal_lo=0.0, metal_hi=1.0, rough_lo=0.65, rough_hi=0.22, coat=0.0, base_rough=0.6,
             glow_range=None, glow_sharp=None):
    m, nt, b = _new_mat(name)
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = img
    t.interpolation = "Cubic"
    nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = base_rough
    if foil is not None:
        tf = nt.nodes.new("ShaderNodeTexImage")
        tf.image = foil
        tf.interpolation = "Cubic"
        mm = nt.nodes.new("ShaderNodeMapRange")
        mm.inputs["To Min"].default_value = metal_lo
        mm.inputs["To Max"].default_value = metal_hi
        nt.links.new(tf.outputs["Color"], mm.inputs["Value"])
        nt.links.new(mm.outputs["Result"], b.inputs["Metallic"])
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["To Min"].default_value = rough_lo
        mr.inputs["To Max"].default_value = rough_hi
        nt.links.new(tf.outputs["Color"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], b.inputs["Roughness"])
    if coat:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = 0.05
    v = None
    if glow is not None and glow_node:
        tg = nt.nodes.new("ShaderNodeTexImage")
        tg.image = glow
        tg.interpolation = "Cubic"
        mask = tg.outputs["Color"]
        if glow_sharp is not None and foil is not None:
            # 锐利字形蒙版 (foil) + 柔和光晕 (glow) 取大 -> 远景里烫金字依然轮廓分明
            mul_s = nt.nodes.new("ShaderNodeMath")
            mul_s.operation = "MULTIPLY"
            mul_s.inputs[1].default_value = glow_sharp
            nt.links.new(tf.outputs["Color"], mul_s.inputs[0])
            mx = nt.nodes.new("ShaderNodeMath")
            mx.operation = "MAXIMUM"
            nt.links.new(mul_s.outputs[0], mx.inputs[0])
            nt.links.new(mask, mx.inputs[1])
            mask = mx.outputs[0]
        if glow_range is not None:
            v = _add_glow_ranged(nt, b, glow_color, glow_node, 0.35, mask_socket=mask, glow_range=glow_range)
        else:
            v = _add_glow(nt, b, glow_color, glow_base, glow_node, 0.35, mask_socket=mask)
    return m, nt, b, v


def _build_materials(tex):
    M = {}
    N = {}
    # --- 贺卡
    M["card_paper"], _, _ = _simple_mat("M_CardPaper", (0.90, 0.84, 0.70), rough=0.62, sheen=0.15)
    m, nt, b, _ = _tex_mat("M_GreetingCardFront", tex["greeting_card"], foil=tex["greeting_card_foil"],
                           metal_lo=0.0, metal_hi=1.0, rough_lo=0.60, rough_hi=0.24, coat=0.15)
    M["card_front"] = m
    M["gold_foil"], _, _ = _simple_mat("M_GoldFoil", (0.86, 0.62, 0.26), metallic=1.0, rough=0.26)
    # --- 丝带 / 包装纸
    M["ribbon_gold"], _, _ = _simple_mat("M_RibbonChampagne", (0.90, 0.70, 0.36), metallic=0.85, rough=0.30,
                                         sheen=0.35, coat=0.2)
    M["ribbon_silver"], _, _ = _simple_mat("M_RibbonSilver", (0.86, 0.88, 0.92), metallic=0.95, rough=0.22,
                                           sheen=0.2, coat=0.3)
    M["crimson"], _, _ = _simple_mat("M_CrimsonSilk", (0.36, 0.010, 0.035), rough=0.30, sheen=0.25, coat=0.28)
    M["velvet"], _, _ = _simple_mat("M_VelvetWine", (0.19, 0.010, 0.040), rough=0.92, sheen=0.55, spec=0.2)
    M["raffia"], _, _ = _simple_mat("M_RaffiaGold", (0.80, 0.56, 0.20), metallic=0.55, rough=0.48, sheen=0.3)
    M["emerald"], _, _ = _simple_mat("M_EmeraldVelvet", (0.008, 0.115, 0.062), rough=0.72, sheen=0.45, spec=0.3)
    m, nt, b = _simple_mat("M_StarBlueGlitter", (0.025, 0.055, 0.24), rough=0.38, coat=0.5, sheen=0.3)
    nz = _noise_color(nt, b, (0.010, 0.026, 0.13), (0.030, 0.070, 0.25), scale=260.0, rough=(0.18, 0.62))
    M["starblue"] = m
    # --- 吊牌
    for k in ("tag1", "tag2", "tag3"):
        m, nt, b, _ = _tex_mat("M_" + k.upper(), tex[k], foil=tex[k + "_foil"],
                               metal_lo=0.0, metal_hi=1.0, rough_lo=0.60, rough_hi=0.24, coat=0.1)
        M[k] = m
    # --- RESET CARD
    m, nt, b = _simple_mat("M_ObsidianEdge", (0.85, 0.62, 0.26), metallic=1.0, rough=0.18, coat=0.4)
    # 金属侧边微光: 随 set_treasure_glow 提亮的一丝暖金边光 (0.05..0.22), 远景拉远时勾出卡片轮廓
    N["card_glow_edge"] = _add_glow_ranged(nt, b, (1.0, 0.80, 0.44), "card_glow", 0.35,
                                           glow_range=(0.05, 0.22, 0.10))
    M["obsidian"] = m
    m, nt, b, v = _tex_mat("M_ResetCardFront", tex["reset_front"], foil=tex["reset_front_foil"],
                           glow=tex["reset_front_glow"], glow_node="card_glow", glow_base=1.0,
                           metal_lo=0.72, metal_hi=1.0, rough_lo=0.40, rough_hi=0.16, coat=0.65,
                           glow_range=(0.15, 0.55, 0.28), glow_sharp=0.92)
    M["reset_front"] = m
    N["card_glow"] = v
    m, nt, b, v2 = _tex_mat("M_ResetCardBack", tex["reset_back"], foil=tex["reset_back_foil"],
                            glow=tex["reset_back_glow"], glow_node="card_glow", glow_base=1.0,
                            metal_lo=0.72, metal_hi=1.0, rough_lo=0.40, rough_hi=0.16, coat=0.65,
                            glow_range=(0.15, 0.55, 0.28), glow_sharp=0.92)
    M["reset_back"] = m
    N["card_glow_back"] = v2
    # --- M4 Core
    M["m4_glass"], _, _ = _simple_mat("M_M4Glass", (1.0, 1.0, 1.0), rough=0.05, trans=0.92, ior=1.45, spec=0.6)
    m, nt, b = _simple_mat("M_M4CoreGlow", (1.0, 0.8, 0.4), rough=0.3)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    gr = nt.nodes.new("ShaderNodeTexGradient")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value = (0.0, radians(55), radians(35))
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], gr.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.32
    ramp.color_ramp.elements[0].color = (1.0, 0.62, 0.16, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.30, 0.90, 1.0, 1.0)
    nt.links.new(gr.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Emission Color"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    N["m4_glow"] = _add_glow(nt, b, (1.0, 1.0, 1.0), 2.6, "m4_glow", 1.2)
    # 让 _add_glow 的颜色不覆盖渐变: 重新接回渐变
    nt.links.new(ramp.outputs["Color"], b.inputs["Emission Color"])
    M["m4_core"] = m
    M["m4_ring"], _, _ = _simple_mat("M_M4Ring", (0.90, 0.72, 0.40), metallic=1.0, rough=0.18, coat=0.3)
    m, nt, b = _simple_mat("M_M4Text", (1.0, 0.92, 0.70), metallic=0.3, rough=0.25)
    N["m4_text_glow"] = _add_glow(nt, b, (1.0, 0.86, 0.52), 3.0, "m4_text_glow", 1.2)
    M["m4_text"] = m
    # --- 雪球
    m, nt, b = _simple_mat("M_Walnut", (0.16, 0.08, 0.04), rough=0.42, coat=0.25)
    _noise_color(nt, b, (0.10, 0.045, 0.02), (0.24, 0.13, 0.06), scale=30.0, rough=(0.35, 0.55))
    M["walnut"] = m
    M["snow"], _, _ = _simple_mat("M_Snow", (0.95, 0.97, 1.0), rough=0.75, sss=0.25, sheen=0.4)
    M["glass"], _, _ = _simple_mat("M_CrystalDome", (1.0, 1.0, 1.0), rough=0.02, trans=1.0, ior=1.45)
    M["globe_tree"], _, _ = _simple_mat("M_GlobeTree", (0.03, 0.26, 0.10), rough=0.55, sheen=0.4)
    M["globe_gold"], _, _ = _simple_mat("M_GlobeGold", (0.95, 0.74, 0.30), metallic=1.0, rough=0.22)
    # --- 雪球升级: @Shijie_MiniMax 原徽章同款绿金三金星底座 + 球中球小红章鱼
    # 深森林绿 #2E6F5E 哑光烤漆 (sRGB 46,111,94 -> linear)
    M["globe_green"], _, _ = _simple_mat("M_GlobeForestGreen", (0.0273, 0.1589, 0.1119), rough=0.70,
                                         coat=0.06, coat_rough=0.45, spec=0.25)
    M["globe_champagne"], _, _ = _simple_mat("M_GlobeChampagneGold", (0.93, 0.76, 0.42), metallic=1.0,
                                              rough=0.20, coat=0.25)
    m, nt, b = _simple_mat("M_GlobeStarGold", (1.0, 0.74, 0.26), metallic=1.0, rough=0.18, coat=0.30)
    b.inputs["Emission Color"].default_value = (1.0, 0.66, 0.22, 1.0)
    b.inputs["Emission Strength"].default_value = 0.28
    M["globe_star"] = m
    M["octo_red"], _, _ = _simple_mat("M_GlobeOctoRed", (0.80, 0.060, 0.048), rough=0.38, coat=0.35, sheen=0.2)
    M["octo_eye"], _, _ = _simple_mat("M_GlobeOctoEye", (0.045, 0.022, 0.016), rough=0.12, coat=0.8)
    M["octo_white"], _, _ = _simple_mat("M_GlobeOctoWhite", (0.96, 0.96, 0.94), rough=0.45, sheen=0.3)
    M["octo_blush"], _, _ = _simple_mat("M_GlobeOctoBlush", (1.0, 0.42, 0.42), rough=0.5, sheen=0.3)
    m, nt, b = _simple_mat("M_GlobeIceDust", (0.62, 0.88, 1.0), metallic=0.2, rough=0.15)
    b.inputs["Emission Color"].default_value = (0.55, 0.85, 1.0, 1.0)
    b.inputs["Emission Strength"].default_value = 0.35
    M["globe_ice"] = m
    # --- 圣诞树
    m, nt, b = _simple_mat("M_TreeGreen", (0.012, 0.10, 0.04), rough=0.80, sheen=0.25, spec=0.22)
    _noise_color(nt, b, (0.006, 0.065, 0.026), (0.026, 0.165, 0.062), scale=42.0, rough=(0.70, 0.92))
    M["tree_green"] = m
    M["pot_red"], _, _ = _simple_mat("M_PotRed", (0.48, 0.025, 0.04), rough=0.32, coat=0.45)
    M["pot_gold"], _, _ = _simple_mat("M_PotGold", (0.88, 0.66, 0.28), metallic=1.0, rough=0.22, coat=0.2)
    M["soil"], _, _ = _simple_mat("M_Soil", (0.06, 0.035, 0.02), rough=0.9)
    M["trunk"], _, _ = _simple_mat("M_Trunk", (0.13, 0.07, 0.035), rough=0.7)
    M["orn_red"], _, _ = _simple_mat("M_OrnamentRed", (0.78, 0.03, 0.06), metallic=1.0, rough=0.16, coat=0.6)
    M["orn_gold"], _, _ = _simple_mat("M_OrnamentGold", (0.95, 0.70, 0.26), metallic=1.0, rough=0.16, coat=0.6)
    M["orn_emerald"], _, _ = _simple_mat("M_OrnamentEmerald", (0.02, 0.42, 0.22), metallic=1.0, rough=0.16, coat=0.6)
    N["tree_power"] = []
    for key, col in (("bulb_warm", (1.0, 0.52, 0.10)), ("bulb_red", (1.0, 0.03, 0.05)),
                     ("bulb_green", (0.03, 1.0, 0.16))):
        m, nt, b = _simple_mat("M_" + key, (col[0] * 0.4, col[1] * 0.4, col[2] * 0.4), rough=0.2, coat=0.6)
        v = _add_glow(nt, b, col, 1.8, "tree_power", 0.15)
        N["tree_power"].append(v)
        M[key] = m
    m, nt, b = _simple_mat("M_TreeStarGold", (0.92, 0.66, 0.22), metallic=1.0, rough=0.26, coat=0.4)
    N["star_glow"] = _add_glow(nt, b, (1.0, 0.55, 0.12), 0.9, "star_glow", 0.4)
    M["star_gold"] = m
    m, nt, b = _simple_mat("M_Stardust", (1.0, 0.75, 0.30), metallic=0.6, rough=0.3)
    N["stardust_progress"] = _add_glow(nt, b, (1.0, 0.70, 0.26), 4.0, "stardust_progress", 0.0)
    M["stardust"] = m
    # --- 3D 祝福字
    m, nt, b = _simple_mat("M_TitleGold", (0.96, 0.72, 0.30), metallic=1.0, rough=0.16, coat=0.5)
    N["title_main_glow"] = _add_glow(nt, b, (1.0, 0.72, 0.30), 2.2, "title_glow", 0.0)
    M["title_gold"] = m
    m, nt, b = _simple_mat("M_TitleSub", (1.0, 0.95, 0.85), metallic=0.2, rough=0.3)
    N["title_sub_glow"] = _add_glow(nt, b, (1.0, 0.90, 0.70), 1.8, "title_glow", 0.0)
    M["title_sub"] = m
    m, nt, b = _simple_mat("M_TitleStar", (0.98, 0.78, 0.34), metallic=1.0, rough=0.2, coat=0.4)
    N["title_star_glow"] = _add_glow(nt, b, (1.0, 0.74, 0.30), 3.0, "title_glow", 0.0)
    M["title_star"] = m
    m, nt, b = _simple_mat("M_TitleStardust", (1.0, 0.78, 0.34), metallic=0.6, rough=0.3)
    N["title_dust_glow"] = _add_glow(nt, b, (1.0, 0.74, 0.30), 4.0, "title_glow", 0.0)
    M["title_dust"] = m
    return M, N


# ============================================================================
#  3. 网格构建器
# ============================================================================
class MB:
    def __init__(self):
        self.bm = bmesh.new()
        self.uvl = self.bm.loops.layers.uv.new("UVMap")
        self.mats = []

    def mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def _tag(self, verts, mat, smooth=False):
        idx = self.mi(mat)
        fs = set()
        for v in verts:
            for f in v.link_faces:
                fs.add(f)
        for f in fs:
            f.material_index = idx
            f.smooth = smooth
        return list(fs)

    # ---- 基本体
    def box(self, x0, x1, y0, y1, z0, z1, mat, M=None, smooth=False):
        c = Vector(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
        mt = Matrix.Translation(c) @ Matrix.Diagonal((x1 - x0, y1 - y0, z1 - z0, 1.0))
        if M is not None:
            mt = M @ mt
        r = bmesh.ops.create_cube(self.bm, size=1.0, matrix=mt)
        return self._tag(r["verts"], mat, smooth)

    def cyl(self, r1, r2, z0, z1, segs, mat, center=(0.0, 0.0), M=None, smooth=True, caps=True):
        mt = Matrix.Translation((center[0], center[1], (z0 + z1) / 2))
        if M is not None:
            mt = M @ mt
        r = bmesh.ops.create_cone(self.bm, cap_ends=caps, cap_tris=False, segments=segs,
                                  radius1=r1, radius2=r2, depth=(z1 - z0), matrix=mt)
        fs = self._tag(r["verts"], mat, smooth)
        if smooth:
            for f in fs:
                f.normal_update()
                if abs(f.normal.z) > 0.92:
                    f.smooth = False
        return fs

    def sphere(self, r, center, mat, segs=16, rings=10, M=None, smooth=True, scale=(1, 1, 1)):
        mt = Matrix.Translation(center) @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0))
        if M is not None:
            mt = M @ mt
        ret = bmesh.ops.create_uvsphere(self.bm, u_segments=segs, v_segments=rings, radius=r, matrix=mt)
        return self._tag(ret["verts"], mat, smooth)

    def ico(self, r, center, mat, subdiv=1, M=None, smooth=False, scale=(1, 1, 1)):
        mt = Matrix.Translation(center) @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0))
        if M is not None:
            mt = M @ mt
        ret = bmesh.ops.create_icosphere(self.bm, subdivisions=subdiv, radius=r, matrix=mt)
        return self._tag(ret["verts"], mat, smooth)

    def torus(self, R, r, center, mat, seg=32, rseg=10, M=None, smooth=True):
        mt = Matrix.Translation(center)
        if M is not None:
            mt = M @ mt
        rows = []
        for i in range(seg):
            a = 2 * pi * i / seg
            row = []
            for j in range(rseg):
                b = 2 * pi * j / rseg
                row.append(self.bm.verts.new(mt @ Vector(((R + r * cos(b)) * cos(a), (R + r * cos(b)) * sin(a), r * sin(b)))))
            rows.append(row)
        idx = self.mi(mat)
        fs = []
        for i in range(seg):
            for j in range(rseg):
                f = self.bm.faces.new((rows[i][j], rows[(i + 1) % seg][j],
                                       rows[(i + 1) % seg][(j + 1) % rseg], rows[i][(j + 1) % rseg]))
                f.material_index = idx
                f.smooth = smooth
                fs.append(f)
        bmesh.ops.recalc_face_normals(self.bm, faces=fs)
        return fs

    def quad(self, pts, mat, uvs=None, smooth=False):
        vs = [self.bm.verts.new(Vector(p)) for p in pts]
        f = self.bm.faces.new(vs)
        f.material_index = self.mi(mat)
        f.smooth = smooth
        if uvs:
            for l, uv in zip(f.loops, uvs):
                l[self.uvl].uv = uv
        return f

    def ribbon(self, pts, width, mat, smooth=True, width_dir=None):
        n = len(pts)
        rows = []
        for i, p in enumerate(pts):
            p = Vector(p)
            t = (Vector(pts[min(i + 1, n - 1)]) - Vector(pts[max(i - 1, 0)]))
            if t.length < 1e-9:
                t = Vector((1, 0, 0))
            t.normalize()
            if width_dir is None:
                w = t.cross(Vector((0, 0, 1)))
                if w.length < 1e-6:
                    w = Vector((1, 0, 0))
                w.normalize()
            else:
                w = Vector(width_dir)
            wv = width[i] if isinstance(width, (list, tuple)) else width
            rows.append((p - w * wv / 2, p + w * wv / 2))
        fs = []
        for i in range(n - 1):
            a, b = rows[i]
            c, d = rows[i + 1]
            fs.append(self.quad([a, b, d, c], mat, smooth=smooth))
        return fs

    def add_mesh(self, me, M, mat, smooth=False):
        vmap = {}
        for v in me.vertices:
            vmap[v.index] = self.bm.verts.new(M @ v.co)
        idx = self.mi(mat)
        fs = []
        for p in me.polygons:
            try:
                f = self.bm.faces.new([vmap[i] for i in p.vertices])
            except ValueError:
                continue
            f.material_index = idx
            f.smooth = smooth
            fs.append(f)
        return fs

    def merge(self, other, M=None, zfit=None):
        if zfit:
            zs = [v.co.z for v in other.bm.verts]
            z0, z1 = min(zs), max(zs)
            s = (zfit[1] - zfit[0]) / (z1 - z0) if z1 > z0 else 1.0
        other.bm.verts.ensure_lookup_table()
        other.bm.verts.index_update()
        vmap = {}
        for v in other.bm.verts:
            co = v.co.copy()
            if zfit:
                co.z = zfit[0] + (co.z - z0) * s
            vmap[v.index] = self.bm.verts.new(M @ co if M is not None else co)
        for f in other.bm.faces:
            try:
                nf = self.bm.faces.new([vmap[v.index] for v in f.verts])
            except ValueError:
                continue
            nf.material_index = self.mi(other.mats[f.material_index])
            nf.smooth = f.smooth

    def hollow_box(self, ox0, ox1, oy0, oy1, z0, z1, wall, floor, mat_out, mat_in, open_at="top", recess=None):
        ix0, ix1 = ox0 + wall, ox1 - wall
        iy0, iy1 = oy0 + wall, oy1 - wall
        if open_at == "top":
            iz0 = (z1 - recess) if recess is not None else (z0 + floor)
            iz1 = z1
        else:
            iz0, iz1 = z0, z1 - floor
        bm = self.bm

        def V(x, y, z):
            return bm.verts.new((x, y, z))

        o = [V(ox0, oy0, z0), V(ox1, oy0, z0), V(ox1, oy1, z0), V(ox0, oy1, z0),
             V(ox0, oy0, z1), V(ox1, oy0, z1), V(ox1, oy1, z1), V(ox0, oy1, z1)]
        i = [V(ix0, iy0, iz0), V(ix1, iy0, iz0), V(ix1, iy1, iz0), V(ix0, iy1, iz0),
             V(ix0, iy0, iz1), V(ix1, iy0, iz1), V(ix1, iy1, iz1), V(ix0, iy1, iz1)]
        fo, fi = [], []
        if open_at == "top":
            fo.append(bm.faces.new((o[0], o[3], o[2], o[1])))
            for a, b in ((0, 1), (1, 2), (2, 3), (3, 0)):
                fo.append(bm.faces.new((o[a], o[b], o[b + 4], o[a + 4])))
                fo.append(bm.faces.new((o[a + 4], o[b + 4], i[b + 4], i[a + 4])))
                fi.append(bm.faces.new((i[a], i[b], i[b + 4], i[a + 4])))
            fi.append(bm.faces.new((i[0], i[1], i[2], i[3])))
        else:
            fo.append(bm.faces.new((o[4], o[5], o[6], o[7])))
            for a, b in ((0, 1), (1, 2), (2, 3), (3, 0)):
                fo.append(bm.faces.new((o[a], o[b], o[b + 4], o[a + 4])))
                fo.append(bm.faces.new((o[a], o[b], i[b], i[a])))
                fi.append(bm.faces.new((i[a], i[b], i[b + 4], i[a + 4])))
            fi.append(bm.faces.new((i[4], i[5], i[6], i[7])))
        io = self.mi(mat_out)
        ii = self.mi(mat_in)
        for f in fo:
            f.material_index = io
        for f in fi:
            f.material_index = ii
        bmesh.ops.recalc_face_normals(self.bm, faces=fo + fi)
        return o, i, fo + fi

    def finish(self, name, coll, loc=(0, 0, 0), rot=(0, 0, 0), parent=None, sharp=35.0):
        me = bpy.data.meshes.new(name)
        self.bm.normal_update()
        self.bm.to_mesh(me)
        self.bm.free()
        for m in self.mats:
            me.materials.append(m)
        try:
            me.set_sharp_from_angle(angle=radians(sharp))
        except Exception:
            pass
        ob = bpy.data.objects.new(name, me)
        ob.location = loc
        ob.rotation_euler = rot
        coll.objects.link(ob)
        if parent is not None:
            ob.parent = parent
        return ob


def _rrect(hx, hy, r, n=5):
    pts = []
    for cx, cy, a0 in ((hx - r, hy - r, 0.0), (-(hx - r), hy - r, 0.5 * pi),
                       (-(hx - r), -(hy - r), pi), (hx - r, -(hy - r), 1.5 * pi)):
        for i in range(n + 1):
            a = a0 + (0.5 * pi) * i / n
            pts.append((cx + r * cos(a), cy + r * sin(a)))
    return pts


def _add_card(mb, hx, hy, th, r, cham, M, mat_face, mat_back, mat_edge, n=5):
    """圆角倒角薄卡 (局部 XY 平面, +Z 为正面). 返回 faces."""
    bm = mb.bm

    def ring(inset, z):
        pts = _rrect(hx - inset, hy - inset, max(r - inset, 0.0004), n)
        vs = [bm.verts.new(M @ Vector((x, y, z))) for x, y in pts]
        return vs, pts

    ot, otp = ring(0.0, th - cham)
    it, itp = ring(cham, th)
    ob_, obp = ring(0.0, -(th - cham))
    ib, ibp = ring(cham, -th)
    N = len(ot)
    fs = []
    f = bm.faces.new(it)
    f.material_index = mb.mi(mat_face)
    fs.append(f)
    f_back = bm.faces.new(list(reversed(ib)))
    f_back.material_index = mb.mi(mat_back)
    fs.append(f_back)
    ie = mb.mi(mat_edge)
    for i in range(N):
        j = (i + 1) % N
        for vs in ((ob_[i], ob_[j], ot[j], ot[i]), (ot[i], ot[j], it[j], it[i]), (ob_[j], ob_[i], ib[i], ib[j])):
            ff = bm.faces.new(vs)
            ff.material_index = ie
            fs.append(ff)
    bmesh.ops.recalc_face_normals(bm, faces=fs)
    # 用顶点映射做 UV (局部坐标; 背面镜像 u 以保证文字正读)
    vmap = {}
    for vs, pts in ((it, itp), (ib, ibp), (ot, otp), (ob_, obp)):
        for v, p in zip(vs, pts):
            vmap[v] = p
    for ff in fs:
        is_back = ff is f_back
        for l in ff.loops:
            x, y = vmap.get(l.vert, (0.0, 0.0))
            u = (x + hx) / (2 * hx)
            v = (y + hy) / (2 * hy)
            if is_back:
                u = 1.0 - u
            l[mb.uvl].uv = (u, v)
    return fs


def _make_bow(mat_ribbon, mat_knot, a=0.05, b=0.020, w0=0.026, tilt=28.0, loops=2,
              tail_len=0.055, seed=1):
    rng = random.Random(seed)
    mb = MB()

    def loop(M, aa, bb, ww, segs=26):
        top, bot = [], []
        for i in range(segs + 1):
            u = 2 * pi * i / segs
            x = aa * (1 - cos(u)) / 2
            y = bb * sin(u)
            w = ww * (0.42 + 0.58 * sin(u / 2))
            top.append(mb.bm.verts.new(M @ Vector((x, y, w / 2))))
            bot.append(mb.bm.verts.new(M @ Vector((x, y, -w / 2))))
        idx = mb.mi(mat_ribbon)
        for i in range(segs):
            f = mb.bm.faces.new((top[i], top[i + 1], bot[i + 1], bot[i]))
            f.material_index = idx
            f.smooth = True

    for li in range(loops):
        sc = 1.0 - 0.24 * li
        tl = radians(tilt + 10 * li)
        for sgn in (1, -1):
            M = Matrix.Rotation(-tl * sgn, 4, "Y") @ Matrix.Rotation(radians(rng.uniform(-7, 7)), 4, "Z")
            loop(M, a * sc * sgn, b * sc * sgn, w0 * (1.0 - 0.14 * li))
    mb.sphere(0.012, Vector((0, 0, 0.004)), mat_knot, segs=14, rings=8, scale=(1.0, 1.3, 0.95))
    # 垂尾 (V 形剪口)
    for sgn in (1, -1):
        d = Vector((sgn * 0.90, sgn * 0.42, 0.0)).normalized()
        side = Vector((-d.y, d.x, 0.0))
        n = 6
        rows = []
        for i in range(n + 1):
            s = i / n
            c = d * (0.008 + tail_len * s) + Vector((0, 0, 0.0012))
            w = 0.022 * (0.55 + 0.45 * s)
            if i == n:
                rows.append((c - side * w / 2, c - d * 0.016, c + side * w / 2))
            else:
                rows.append((c - side * w / 2, c, c + side * w / 2))
        idx = mb.mi(mat_ribbon)
        for i in range(n):
            a0, a1, a2 = rows[i]
            b0, b1, b2 = rows[i + 1]
            for vs in ((a0, a1, b1, b0), (a1, a2, b2, b1)):
                f = mb.bm.faces.new([mb.bm.verts.new(v) for v in vs])
                f.material_index = idx
                f.smooth = True
    return mb


def _add_text_mesh(mb, text, font_key_or_path, mat, width=None, M=None, extrude=0.0, bevel=0.0, res=8):
    path = _FONT[font_key_or_path][0] if font_key_or_path in _FONT else font_key_or_path
    me, bb = _font_mesh(text, path, 1.0, extrude, bevel, res)
    w = bb[1] - bb[0]
    h = bb[3] - bb[2]
    s = (width / w) if width else 1.0
    mt = Matrix.Diagonal((s, s, s, 1.0))
    if M is not None:
        mt = M @ mt
    mb.add_mesh(me, mt, mat)
    return s, w * s, h * s


# ============================================================================
#  4. 道具构建
# ============================================================================
def _build_greeting_card(coll, M):
    mb = MB()
    W, D, H = FS.GREETING_CARD["size"]
    # 卡纸面板 (正面朝 -Y)
    Mc = Matrix.Translation((0, -D / 2 + 0.002, H / 2)) @ Matrix.Rotation(radians(90), 4, "X")
    _add_card(mb, W / 2, H / 2, 0.002, 0.004, 0.0004, Mc, M["card_front"], M["card_paper"], M["gold_foil"])
    # 背部支撑脚 + 底部小底座
    x = 0.036
    top = Vector((0, -D / 2 + 0.004, 0.088))
    bot = Vector((0, D / 2 - 0.002, 0.0))
    th = 0.0018
    leg = [Vector((-x, top.y, top.z)), Vector((x, top.y, top.z)),
           Vector((x, bot.y, bot.z)), Vector((-x, bot.y, bot.z)),
           Vector((-x, top.y + th, top.z)), Vector((x, top.y + th, top.z)),
           Vector((x, bot.y, bot.z + th)), Vector((-x, bot.y, bot.z + th))]
    fs = []
    for idx in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        fs.append(mb.bm.faces.new([mb.bm.verts.new(leg[i]) for i in idx]))
    bmesh.ops.recalc_face_normals(mb.bm, faces=fs)
    for f in fs:
        f.material_index = mb.mi(M["card_paper"])
    mb.box(-0.088, 0.088, -D / 2 + 0.004, D / 2, 0.0, 0.003, M["card_paper"])
    ob = mb.finish(FS.GREETING_CARD["name"], coll, loc=FS.GREETING_CARD["pos"],
                   rot=(0, 0, radians(FS.GREETING_CARD["yaw_deg"])))
    return ob


def _ribbon_bands(mb, S, H, w, mat, top=True, z0=0.0, thick=0.0004):
    """十字缎带: 四个侧面竖带 (+ 可选顶面十字)."""
    hw = w / 2
    mb.box(-hw, hw, -S - thick, -S, z0, H, mat)
    mb.box(-hw, hw, S, S + thick, z0, H, mat)
    mb.box(-S - thick, -S, -hw, hw, z0, H, mat)
    mb.box(S, S + thick, -hw, hw, z0, H, mat)
    if top:
        mb.box(-S - thick, S + thick, -hw, hw, H, H + thick, mat)
        mb.box(-hw, hw, -S - thick, S + thick, H, H + thick + 0.0001, mat)


def _add_tag(mb, M, mat_tag, mat_gold, cx, cz, y_face, tilt_deg=7.0, w=0.076, h=0.047):
    Mt = (Matrix.Translation((cx, y_face, cz)) @ Matrix.Rotation(radians(tilt_deg), 4, "Y")
          @ Matrix.Rotation(radians(90), 4, "X"))
    _add_card(mb, w / 2, h / 2, 0.0004, 0.003, 0.0002, Mt, mat_tag, mat_tag, mat_gold, n=4)
    # 挂环
    Mr = Matrix.Translation((cx, y_face - 0.0002, cz + h / 2 - 0.004)) @ Matrix.Rotation(radians(90), 4, "X")
    mb.torus(0.0032, 0.0007, (0, 0, 0), mat_gold, seg=14, rseg=6, M=Mr)


def _build_gift1(coll, M):
    pos = FS.GIFT_1["pos"]
    S = 0.1096          # 外壳半宽
    T = 0.008           # 壁厚
    H = 0.125
    # ---------------- 盒身 (中空)
    mb = MB()
    mb.hollow_box(-S, S, -S, S, 0.0, H, T, 0.008, M["crimson"], M["velvet"], open_at="top")
    # 丝绒内衬垫 (略鼓)
    mb.box(-S + T + 0.0006, S - T - 0.0006, -S + T + 0.0006, S - T - 0.0006, 0.008, 0.016, M["velvet"])
    # 碎金拉菲草
    rng = random.Random(11)
    for _ in range(120):
        c = Vector((rng.uniform(-0.088, 0.088), rng.uniform(-0.088, 0.088), rng.uniform(0.020, 0.078)))
        a0 = rng.uniform(0, 2 * pi)
        ln = rng.uniform(0.050, 0.11)
        pts = []
        for j in range(7):
            s = j / 6
            ang = a0 + s * 1.3 + rng.uniform(-0.3, 0.3)
            p = c + Vector((cos(ang) * ln * s, sin(ang) * ln * s, 0.016 * sin(s * pi * 1.6) + rng.uniform(-0.004, 0.004)))
            p.x = _clamp(p.x, -0.097, 0.097)
            p.y = _clamp(p.y, -0.097, 0.097)
            p.z = _clamp(p.z, 0.017, 0.095)
            pts.append(p)
        mb.ribbon(pts, 0.0026, M["raffia"])
    # 十字香槟金缎带 (仅侧面, 顶面留给盒盖)
    _ribbon_bands(mb, S, H, 0.030, M["ribbon_gold"], top=False)
    # 正面吊牌 Gift #1
    _add_tag(mb, M, M["tag1"], M["gold_foil"], 0.0, 0.052, -S - 0.0004, tilt_deg=6.0)
    base = mb.finish(FS.GIFT_1["base_name"], coll, loc=pos)

    # ---------------- 盒盖 (独立物体, 原点 = 盒盖中心底部)
    S2 = 0.1156
    W2 = 0.0052
    z0, z1 = -0.010, 0.0245
    mb2 = MB()
    mb2.hollow_box(-S2, S2, -S2, S2, z0, z1, W2, 0.006, M["crimson"], M["crimson"], open_at="bottom")
    _ribbon_bands(mb2, S2, z1, 0.030, M["ribbon_gold"], top=True, z0=z0)
    lid = mb2.finish(FS.GIFT_1["lid_name"], coll, loc=(pos[0], pos[1], FS.GIFT_1["lid_closed_z"]))

    # ---------------- 盒盖蝴蝶结 (子物体, 可压扁)
    bow_mb = _make_bow(M["ribbon_gold"], M["ribbon_gold"], a=0.062, b=0.026, w0=0.032, tilt=27.0,
                       loops=2, tail_len=0.066, seed=3)
    bow = bow_mb.finish("Prop_Gift1_Bow", coll, loc=(0, 0, 0.0250), parent=lid)
    return base, lid, bow


def _build_reset_card(coll, M):
    sx, sy, sz = FS.RESET_CARD["size"]
    mb = MB()
    _add_card(mb, sx / 2, sy / 2, sz / 2, 0.006, 0.0009, Matrix.Identity(4),
              M["reset_front"], M["reset_back"], M["obsidian"], n=6)
    ob = mb.finish(FS.RESET_CARD["name"], coll, loc=FS.RESET_CARD["start_pos"])
    return ob


def _build_m4_core(coll, M):
    R = 0.0410
    mb = MB()
    # 外层切面玻璃壳 (双层: 外表面 + 内翻转面 -> 真正的"壳")
    fs = mb.ico(R, (0, 0, 0), M["m4_glass"], subdiv=1, smooth=False)
    fs2 = mb.ico(R * 0.86, (0, 0, 0), M["m4_glass"], subdiv=1, smooth=False)
    bmesh.ops.reverse_faces(mb.bm, faces=fs2)
    # 内层双色发光核心
    mb.ico(R * 0.52, (0, 0, 0), M["m4_core"], subdiv=2, smooth=True)
    # 精密香槟金赤道环 (前低后高倾斜)
    Mr = Matrix.Rotation(radians(-20), 4, "X")
    mb.torus(R - 0.0005, 0.0016, (0, 0, 0), M["m4_ring"], seg=48, rseg=10, M=Mr)
    mb.torus(R - 0.0008, 0.0010, (0, 0, 0), M["m4_ring"], seg=48, rseg=8,
             M=Matrix.Rotation(radians(24), 4, "Y") @ Matrix.Rotation(radians(8), 4, "X"))
    # 正面 M4 立体徽章
    zc = 0.007
    yf = -(math.sqrt(max(1e-9, R * R - zc * zc)) + 0.0006)
    Mm = Matrix.Translation((0, yf, zc)) @ Matrix.Rotation(radians(90), 4, "X")
    mb.cyl(0.0165, 0.0165, -0.008, 0.0, 28, M["m4_ring"], M=Mm, smooth=True)
    mb.torus(0.0165, 0.0012, (0, 0, 0), M["m4_ring"], seg=28, rseg=8, M=Mm)
    Mt = Matrix.Translation((0, yf - 0.0004, zc)) @ Matrix.Rotation(radians(90), 4, "X")
    _add_text_mesh(mb, "M4", "sans_bold", M["m4_text"], width=0.0235, M=Mt, extrude=0.07, bevel=0.010, res=6)
    ob = mb.finish(FS.M4_CORE["name"], coll, loc=FS.M4_CORE["start_pos"])
    return ob


def _star4_3d(mb, center, normal, up, r_out, r_in, depth, mat, sink=0.0003):
    """立体四角星 (8 刻面金字塔 + 封底), 贴在一个朝向 normal 的表面上 (或悬浮)."""
    n = Vector(normal).normalized()
    u = Vector(up)
    u = (u - n * u.dot(n)).normalized()
    t = n.cross(u)
    c = Vector(center) - n * sink
    idx = mb.mi(mat)
    rim = []
    for i in range(8):
        a = i * pi / 4
        rr = r_out if i % 2 == 0 else r_in
        rim.append(mb.bm.verts.new(c + u * (rr * cos(a)) + t * (rr * sin(a))))
    apex = mb.bm.verts.new(c + n * (depth + sink))
    fs = []
    for i in range(8):
        f = mb.bm.faces.new((rim[i], rim[(i + 1) % 8], apex))
        f.material_index = idx
        f.smooth = False
        f.normal_update()
        if f.normal.dot(n) < 0.0:
            f.normal_flip()
        fs.append(f)
    fb = mb.bm.faces.new(rim)
    fb.material_index = idx
    fb.smooth = False
    fb.normal_update()
    if fb.normal.dot(n) > 0.0:
        fb.normal_flip()
    fs.append(fb)
    return fs


def _build_snow_globe(coll, M):
    """迷你雪花球 —— @Shijie_MiniMax 2026 圣诞小章鱼徽章同款彩蛋 ("球中球").

    冻结契约 (与 acting_act1.py / acting_act2.py 零误差):
      名称 Prop_MiniSnowGlobe / 外径 0.074 / 原点 = 球心 / 局部底面 z = -0.037 (贴 BENCH_Z).
    """
    R = 0.037
    mb = MB()

    # ---------------- 底座: 深森林绿哑光烤漆圆台 + 上下两条香槟金描边环
    ZB, ZT = -0.0370, -0.0215          # 底座底 / 顶 (顶面藏进球罩下缘)
    RB, RT = 0.0345, 0.0258            # 圆台底 / 顶半径 (均 < 球罩赤道 0.037)
    H = ZT - ZB
    DR = RB - RT
    mb.cyl(RB, RT, ZB, ZT, 48, M["globe_green"], smooth=True)
    # 下描边环: 底沿, 最低点严格 = ZB (= -0.037), 外沿 0.0361 < 0.037
    mb.torus(RB + 0.0003, 0.0013, (0, 0, ZB + 0.0013), M["globe_champagne"], seg=48, rseg=10)
    # 上描边环: 托住水晶球罩下缘 (内沿嵌入圆台, 外沿露出球罩之外)
    mb.torus(0.0278, 0.0015, (0, 0, ZT - 0.0015), M["globe_champagne"], seg=48, rseg=10)

    # ---------------- 正面 3 颗立体暖金四角星 (中间大 / 两侧小) + 两侧两颗金小圆点
    zc = (ZB + ZT) / 2
    rc = RB - DR * ((zc - ZB) / H)
    for da, ro, ri, dp in ((0.0, 0.0046, 0.0017, 0.0013),
                           (-0.36, 0.0032, 0.0012, 0.0010),
                           (0.36, 0.0032, 0.0012, 0.0010)):
        a = -pi / 2 + da                       # -90° = 正面 (-Y, 朝镜头)
        ca, sa = cos(a), sin(a)
        nrm = Vector((H * ca, H * sa, DR)).normalized()        # 圆台斜面外法线
        up = Vector((-DR * ca, -DR * sa, H)).normalized()      # 沿母线向上
        _star4_3d(mb, (rc * ca, rc * sa, zc), nrm, up, ro, ri, dp, M["globe_star"])
    for da in (-0.80, 0.80):
        a = -pi / 2 + da
        ca, sa = cos(a), sin(a)
        nrm = Vector((H * ca, H * sa, DR)).normalized()
        p = Vector((rc * ca, rc * sa, zc)) + nrm * 0.0002
        mb.sphere(0.0011, p, M["globe_star"], segs=12, rings=8)

    # ---------------- 水晶球罩 (截底, 双层薄壳)
    for rr, flip in ((R, False), (R - 0.0022, True)):
        ret = bmesh.ops.create_uvsphere(mb.bm, u_segments=28, v_segments=18, radius=rr)
        vs = ret["verts"]
        kill = [v for v in vs if v.co.z < -0.0245]
        fs = mb._tag(vs, M["glass"], smooth=True)
        if flip:
            bmesh.ops.reverse_faces(mb.bm, faces=fs)
        bmesh.ops.delete(mb.bm, geom=kill, context="VERTS")

    # ---------------- 雪白积雪底 (半径 0.0262 > 底座顶面 0.0258 且最大半径 0.0339 < 内壳 0.0348, 零穿模)
    mb.sphere(0.0262, (0, 0, ZT), M["snow"], segs=24, rings=12, scale=(1.0, 1.0, 0.22))

    # ---------------- 球中球: 迷你小红章鱼 (戴圣诞帽) —— 致敬原徽章
    OC = Vector((-0.0010, -0.0040, -0.0050))
    OA, OB, OCZ = 0.0143, 0.0114, 0.0120
    mb.sphere(0.0130, OC, M["octo_red"], segs=24, rings=16, scale=(1.10, 0.88, 0.92))
    # 波浪触手裙边 (底部埋进积雪)
    for k in range(5):
        a = -pi / 2 + (k - 2) * 0.62
        c = Vector((OC.x + 0.0105 * cos(a), OC.y + 0.0085 * sin(a), -0.0130))
        mb.sphere(0.0052, c, M["octo_red"], segs=14, rings=10)
    # 大眼睛 (深棕瞳 + 白色高光) + 粉色腮红
    for sx in (-1, 1):
        ex = OC.x + sx * 0.0058
        ez = OC.z + 0.0015
        tt = 1.0 - (0.0058 / OA) ** 2 - (0.0015 / OCZ) ** 2
        ey = OC.y - OB * math.sqrt(max(0.0, tt))
        mb.sphere(0.0030, (ex, ey + 0.0012, ez), M["octo_eye"], segs=14, rings=10, scale=(1.0, 0.55, 1.0))
        mb.sphere(0.0010, (ex - 0.0010, ey - 0.0003, ez + 0.0011), M["octo_white"], segs=10, rings=8)
        bx = OC.x + sx * 0.0108
        bz = OC.z - 0.0020
        tb = 1.0 - (0.0108 / OA) ** 2 - (0.0020 / OCZ) ** 2
        by = OC.y - OB * math.sqrt(max(0.0, tb))
        mb.sphere(0.0018, (bx, by + 0.0004, bz), M["octo_blush"], segs=12, rings=8, scale=(1.0, 0.35, 0.75))
    # 圣诞帽 (帽尖歪向 +X, 白帽檐 + 白帽球)
    HB = Vector((0.0008, -0.0035, 0.0060))
    MH = Matrix.Translation(HB) @ Matrix.Rotation(radians(22), 4, "Y")
    mb.cyl(0.0078, 0.0010, 0.0, 0.0125, 20, M["octo_red"], M=MH, smooth=True)
    mb.torus(0.0080, 0.0018, (0, 0, 0.0), M["octo_white"], seg=24, rseg=8, M=MH)
    mb.sphere(0.0026, MH @ Vector((0, 0, 0.0125)), M["octo_white"], segs=12, rings=10)

    # ---------------- 迷你圣诞小树 (右后侧, 呼应徽章的圣诞氛围)
    TX, TY = 0.0195, 0.0060
    mb.cyl(0.0011, 0.0011, -0.0195, -0.0170, 10, M["trunk"], center=(TX, TY), smooth=True)
    for (r, h, z) in ((0.0050, 0.0085, -0.0185), (0.0040, 0.0075, -0.0125), (0.0028, 0.0065, -0.0075)):
        mb.cyl(r, 0.0004, z, z + h, 14, M["globe_tree"], center=(TX, TY), smooth=True)
        mb.cyl(r * 0.80, 0.0003, z + h * 0.45, z + h * 1.02, 14, M["snow"], center=(TX, TY), smooth=True)
    mb.ico(0.0011, (TX, TY, 0.0002), M["globe_star"], subdiv=1, smooth=False)

    # ---------------- 悬浮冰蓝 / 金色微雪粒 (避开章鱼与小树, 全部在球罩内)
    rng = random.Random(9)
    tree_c = Vector((TX, TY, -0.0080))
    n = 0
    guard = 0
    while n < 20 and guard < 600:
        guard += 1
        a = rng.uniform(0, 2 * pi)
        rr = rng.uniform(0.006, 0.027)
        z = rng.uniform(-0.010, 0.027)
        p = Vector((rr * cos(a), rr * sin(a), z))
        if p.length > 0.0295 or p.z < -0.0140:
            continue
        if (p - OC).length < 0.0185 or (p - tree_c).length < 0.0105:
            continue
        mat = M["globe_ice"] if n % 2 == 0 else M["globe_gold"]
        mb.ico(rng.uniform(0.0008, 0.0015), p, mat, subdiv=1, smooth=False, scale=(1.0, 1.0, 0.6))
        n += 1
    # 球内悬浮立体金四角星 (呼应原徽章章鱼两侧 / 帽尖旁的星星)
    for (x, y, z, ro) in ((-0.0200, -0.0060, 0.0060, 0.0030),
                          (0.0215, -0.0040, 0.0105, 0.0026),
                          (0.0040, -0.0065, 0.0285, 0.0022)):
        _star4_3d(mb, (x, y, z), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0), ro, ro * 0.36, 0.0010,
                  M["globe_star"], sink=0.0)

    ob = mb.finish(FS.MINI_GLOBE["name"], coll, loc=FS.MINI_GLOBE["start_pos"])
    return ob


def _build_gift2(coll, M):
    sx, sy, sz = FS.GIFT_2["size"]
    S = sx / 2 - 0.0004
    H = sz
    body_top = H - 0.0004
    rec = 0.0060                      # 顶部凹槽深度
    rec_h = 0.056                     # 凹槽半宽
    seam = H * 0.68
    mb = MB()
    # 下盒身
    mb.box(-S, S, -S, S, 0.0, seam, M["emerald"])
    # 内芯 (缝)
    mb.box(-S + 0.0012, S - 0.0012, -S + 0.0012, S - 0.0012, seam - 0.002, seam + 0.004, M["emerald"])
    # 上盖 (带顶部凹槽)
    mb.hollow_box(-S, S, -S, S, seam + 0.0006, body_top, S - rec_h, 0.0, M["emerald"], M["emerald"],
                  open_at="top", recess=rec)
    # 十字缎带
    hw = 0.014
    th = 0.0004
    for (x0, x1, y0, y1) in ((-hw, hw, -S - th, -S), (-hw, hw, S, S + th),
                             (-S - th, -S, -hw, hw), (S, S + th, -hw, hw)):
        mb.box(x0, x1, y0, y1, 0.0, body_top + th, M["ribbon_gold"])
    # 顶面十字 (凹槽外沿 + 凹槽内)
    mb.box(-S - th, -rec_h, -hw, hw, body_top, body_top + th, M["ribbon_gold"])
    mb.box(rec_h, S + th, -hw, hw, body_top, body_top + th, M["ribbon_gold"])
    mb.box(-hw, hw, -S - th, -rec_h, body_top, body_top + th, M["ribbon_gold"])
    mb.box(-hw, hw, rec_h, S + th, body_top, body_top + th, M["ribbon_gold"])
    mb.box(-rec_h, rec_h, -hw, hw, body_top - rec, body_top - rec + th, M["ribbon_gold"])
    mb.box(-hw, hw, -rec_h, rec_h, body_top - rec, body_top - rec + th + 0.0001, M["ribbon_gold"])
    # 扁平蝴蝶结 (塞进凹槽, 顶面严格 = H)
    bow = _make_bow(M["ribbon_gold"], M["ribbon_gold"], a=0.046, b=0.018, w0=0.014, tilt=8.0,
                    loops=2, tail_len=0.030, seed=8)
    mb.merge(bow, Matrix.Translation((0, 0, 0)), zfit=(body_top - rec + th, H))
    # 吊牌
    _add_tag(mb, M, M["tag2"], M["gold_foil"], 0.0, 0.058, -S - th, tilt_deg=-6.0, w=0.070, h=0.043)
    ob = mb.finish(FS.GIFT_2["name"], coll, loc=FS.GIFT_2["start_pos"])
    return ob


def _build_gift3(coll, M):
    sx, sy, sz = FS.GIFT_3["size"]
    S = sx / 2 - 0.0004
    H = sz
    body_top = H - 0.0005
    seam = H * 0.66
    mb = MB()
    mb.box(-S, S, -S, S, 0.0, seam, M["starblue"])
    mb.box(-S + 0.0012, S - 0.0012, -S + 0.0012, S - 0.0012, seam - 0.002, seam + 0.004, M["starblue"])
    mb.box(-S, S, -S, S, seam + 0.0006, body_top, M["starblue"])
    hw = 0.012
    th = 0.0004
    for (x0, x1, y0, y1) in ((-hw, hw, -S - th, -S), (-hw, hw, S, S + th),
                             (-S - th, -S, -hw, hw), (S, S + th, -hw, hw)):
        mb.box(x0, x1, y0, y1, 0.0, body_top + th, M["ribbon_silver"])
    mb.box(-S - th, S + th, -hw, hw, body_top, body_top + th, M["ribbon_silver"])
    mb.box(-hw, hw, -S - th, S + th, body_top, body_top + th + 0.0001, M["ribbon_gold"])
    _add_tag(mb, M, M["tag3"], M["gold_foil"], 0.0, 0.052, -S - th, tilt_deg=6.0, w=0.064, h=0.040)
    ob = mb.finish(FS.GIFT_3["name"], coll, loc=FS.GIFT_3["start_pos"])
    # 独立蝴蝶结 (麦芽糖站上去时可压扁)
    bow_mb = _make_bow(M["ribbon_gold"], M["ribbon_silver"], a=0.048, b=0.019, w0=0.024, tilt=22.0,
                       loops=2, tail_len=0.052, seed=21)
    bow = bow_mb.finish("Prop_Gift3_Bow", coll, loc=(0, 0, H + 0.0004), parent=ob)
    bow["bow_scale_z"] = 1.0
    return ob, bow


# ---------------------------------------------------------------- 圣诞树
def _add_bough(mb, origin, d, side, L, wmax, droop, mat, rng, nseg=6, lift=0.0, roll=0.0):
    rows = []
    cs, sn = cos(roll), sin(roll)
    up = Vector((0, 0, 1))
    side2 = (side * cs + up * sn).normalized()
    for i in range(nseg + 1):
        s = i / nseg
        c = origin + d * (L * s) + Vector((0, 0, -droop * s ** 1.5 + lift))
        w = wmax * (math.sin(math.pi * min(1.0, s * 0.92 + 0.08)) ** 0.75)
        if i == 0:
            w = wmax * 0.22
        if i == nseg:
            w = wmax * 0.10
        j1 = rng.uniform(-0.004, 0.004)
        j2 = rng.uniform(-0.004, 0.004)
        rows.append((c - side2 * w + Vector((0, 0, -0.003 + j1)), c + Vector((0, 0, 0.006 + rng.uniform(-0.002, 0.002))),
                     c + side2 * w + Vector((0, 0, -0.003 + j2))))
    for i in range(nseg):
        a0, a1, a2 = rows[i]
        b0, b1, b2 = rows[i + 1]
        mb.quad([a0, a1, b1, b0], mat, smooth=True)
        mb.quad([a1, a2, b2, b1], mat, smooth=True)


def _add_snow_strip(mb, origin, d, side, L, wmax, droop, mat, s0=0.24, s1=0.93, nseg=5, k=0.62):
    rows = []
    for i in range(nseg + 1):
        s = s0 + (s1 - s0) * i / nseg
        c = origin + d * (L * s) + Vector((0, 0, -droop * s ** 1.5 + 0.0032))
        w = wmax * (math.sin(math.pi * min(1.0, s * 0.92 + 0.08)) ** 0.75) * k
        if i == nseg:
            w *= 0.40
        rows.append((c - side * w, c + side * w))
    for i in range(nseg):
        a, b = rows[i]
        c, e = rows[i + 1]
        mb.quad([a, b, e, c], mat, smooth=True)


def _build_tree(coll, M):
    pos = FS.DESK_TREE["pos"]
    root = bpy.data.objects.new("Tree_Root", None)
    root.empty_display_size = 0.08
    root.location = pos
    coll.objects.link(root)

    # ---- 红金木桶树盆
    mb = MB()
    mb.cyl(0.094, 0.118, 0.0, 0.086, 32, M["pot_red"], smooth=True)
    mb.cyl(0.108, 0.108, 0.084, 0.0865, 32, M["soil"], smooth=True)
    mb.torus(0.118, 0.0030, (0, 0, 0.086), M["pot_gold"], seg=36, rseg=8)
    mb.torus(0.1005, 0.0024, (0, 0, 0.024), M["pot_gold"], seg=36, rseg=8)
    mb.torus(0.1115, 0.0024, (0, 0, 0.058), M["pot_gold"], seg=36, rseg=8)
    mb.cyl(0.014, 0.011, 0.080, 0.130, 14, M["trunk"], smooth=True)
    mb.finish("Prop_DeskTree_Pot", coll, loc=(0, 0, 0), parent=root)

    # ---- 层层下垂的云杉枝叶
    rng = random.Random(20241225)
    mf = MB()
    boughs = []
    tiers = 11
    for k in range(tiers):
        t = k / (tiers - 1)
        z0 = 0.115 + t * 0.395
        R = 0.018 + 0.177 * (1.0 - t) ** 0.92
        nb = int(round(15 - 7 * t))
        off = rng.uniform(0, 2 * pi)
        for i in range(nb):
            a = off + 2 * pi * i / nb + rng.uniform(-0.10, 0.10)
            d = Vector((cos(a), sin(a), 0.0))
            side = Vector((-sin(a), cos(a), 0.0))
            L = (R - 0.010) * rng.uniform(0.90, 1.0)
            droop = (0.016 + 0.050 * (1 - t)) * rng.uniform(0.85, 1.15)
            wmax = 0.038 - 0.022 * t
            org = Vector((d.x * 0.010, d.y * 0.010, z0))
            _add_bough(mf, org, d, side, L, wmax, droop, M["tree_green"], rng, nseg=6,
                       roll=rng.uniform(-0.22, 0.22))
            boughs.append((org, d, side, L, wmax, droop, k))
            # 针叶簇 (打破扁平轮廓)
            for s2 in (0.30, 0.55, 0.80):
                tp = org + d * (L * s2) + Vector((0, 0, -droop * s2 ** 1.5 + 0.004))
                mt = Matrix.Translation(tp) @ Matrix.Rotation(rng.uniform(0, 6.28), 4, "Z")
                mf.cyl(0.0075 * (1.0 - 0.4 * t), 0.0008, 0.0, 0.016, 5, M["tree_green"], M=mt, smooth=False)
            for j, s in enumerate((0.24, 0.40, 0.56, 0.70, 0.84)):
                sgn = 1 if j % 2 == 0 else -1
                base = org + d * (L * s) + Vector((0, 0, -droop * s ** 1.5))
                ang = a + sgn * radians(42)
                d2 = Vector((cos(ang), sin(ang), 0.0))
                s2 = Vector((-sin(ang), cos(ang), 0.0))
                L2 = L * (0.48 - 0.05 * j)
                _add_bough(mf, base, d2, s2, L2, wmax * 0.62, droop * 0.32, M["tree_green"], rng, nseg=4,
                           roll=rng.uniform(-0.25, 0.25))
    # 树顶
    mf.cyl(0.020, 0.002, 0.500, 0.560, 10, M["tree_green"], smooth=True)
    mf.cyl(0.012, 0.001, 0.532, 0.560, 10, M["snow"], smooth=True)
    # 覆雪
    for (org, d, side, L, wmax, droop, k) in boughs:
        if k <= 8 and rng.random() < 0.85:
            _add_snow_strip(mf, org, d, side, L, wmax, droop, M["snow"])
        tip = org + d * (L * 0.93) + Vector((0, 0, -droop * 0.93 ** 1.5 + 0.003))
        if k <= 6 and rng.random() < 0.7:
            mf.ico(0.0055, tip, M["snow"], subdiv=1, smooth=True, scale=(1.0, 1.0, 0.55))
    # 归一化到 base_r = 0.195
    rmax = max(hypot(v.co.x, v.co.y) for v in mf.bm.verts)
    sc = FS.DESK_TREE["base_r"] / rmax
    for v in mf.bm.verts:
        v.co.x *= sc
        v.co.y *= sc
    zmax = max(v.co.z for v in mf.bm.verts)
    for v in mf.bm.verts:
        v.co.z *= FS.DESK_TREE["height"] / zmax
    foliage = mf.finish("Prop_DeskTree_Foliage", coll, loc=(0, 0, 0), parent=root)

    # ---- 24 颗彩球
    mo = MB()
    orn_mats = [M["orn_red"], M["orn_gold"], M["orn_emerald"]]
    cand = [b for b in boughs if b[6] <= 8]
    rng2 = random.Random(77)
    picks = rng2.sample(cand, 24)
    for i, (org, d, side, L, wmax, droop, k) in enumerate(picks):
        s = rng2.uniform(0.62, 0.86)
        p = org + d * (L * s) + Vector((0, 0, -droop * s ** 1.5 - 0.011))
        p.x *= sc
        p.y *= sc
        p.z *= FS.DESK_TREE["height"] / zmax
        mo.sphere(0.0105, p, orn_mats[i % 3], segs=16, rings=10)
    mo.finish("Prop_DeskTree_Ornaments", coll, loc=(0, 0, 0), parent=root)

    # ---- 36 颗三色灯珠
    mbulb = MB()
    bulb_mats = [M["bulb_warm"], M["bulb_red"], M["bulb_green"]]
    cand2 = [b for b in boughs if b[6] <= 9]
    picks2 = rng2.sample(cand2, 36)
    for i, (org, d, side, L, wmax, droop, k) in enumerate(picks2):
        s = rng2.uniform(0.72, 1.0)
        p = org + d * (L * s) + Vector((0, 0, -droop * s ** 1.5 + 0.009))
        p.x *= sc
        p.y *= sc
        p.z *= FS.DESK_TREE["height"] / zmax
        mbulb.sphere(0.0068, p, bulb_mats[rng2.randint(0, 2)], segs=10, rings=6)
    mbulb.finish("Prop_DeskTree_Bulbs", coll, loc=(0, 0, 0), parent=root)

    # ---- 树顶鎏金星尘 (120 颗)
    ms = MB()
    rng3 = random.Random(99)
    for i in range(120):
        a = rng3.uniform(0, 2 * pi)
        rr = 0.03 + 0.24 * rng3.random() ** 0.8
        z = -0.30 + 0.62 * rng3.random()
        r = rng3.uniform(0.0010, 0.0024) / 2
        ms.ico(r, (rr * cos(a), rr * sin(a), z), M["stardust"], subdiv=1, smooth=False)
    stardust = ms.finish("Prop_TreeStardust", coll, loc=(0, 0, FS.DESK_TREE["height"]), parent=root)
    stardust.scale = (0.001, 0.001, 0.001)
    stardust["stardust_progress"] = 0.0
    return root, foliage, stardust


def _star_mesh(Rh, Rv, Rd, Rval, thick, mat, levels=2):
    mb = MB()
    ring = []
    for i in range(16):
        ang = 2 * pi * i / 16
        if i % 2 == 0:
            r = [Rh, Rd, Rv, Rd, Rh, Rd, Rv, Rd][i // 2]
        else:
            r = Rval
        ring.append(mb.bm.verts.new((r * cos(ang), 0.0, r * sin(ang))))
    front = mb.bm.verts.new((0, -thick, 0))
    back = mb.bm.verts.new((0, thick, 0))
    fs = []
    for i in range(16):
        a, b = ring[i], ring[(i + 1) % 16]
        fs.append(mb.bm.faces.new((front, a, b)))
        fs.append(mb.bm.faces.new((back, b, a)))
    bmesh.ops.recalc_face_normals(mb.bm, faces=fs)
    for f in fs:
        f.material_index = 0
        f.smooth = True
    me = bpy.data.meshes.new("tmp_star")
    mb.bm.to_mesh(me)
    mb.bm.free()
    ob = bpy.data.objects.new("tmp_star", me)
    scn = _SCENE if _SCENE is not None else bpy.context.scene
    scn.collection.objects.link(ob)
    mod = ob.modifiers.new("ss", "SUBSURF")
    mod.levels = levels
    mod.render_levels = levels
    dg = bpy.context.evaluated_depsgraph_get()
    new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    bpy.data.objects.remove(ob)
    bpy.data.meshes.remove(me)
    xs = [v.co.x for v in new.vertices]
    ys = [v.co.y for v in new.vertices]
    zs = [v.co.z for v in new.vertices]
    sx = (2 * Rh) / (max(xs) - min(xs))
    sz = (2 * Rv) / (max(zs) - min(zs))
    sy = (2 * thick) / (max(ys) - min(ys))
    new.transform(Matrix.Diagonal((sx, sy, sz, 1.0)))
    for p in new.polygons:
        p.use_smooth = True
    new.materials.append(mat)
    return new


def _build_tree_star(coll, M):
    me = _star_mesh(0.036, 0.032, 0.0300, 0.0165, 0.011, M["star_gold"])
    star = bpy.data.objects.new(FS.DESK_TREE["star_name"], me)
    star.location = FS.DESK_TREE["star_start_pos"]
    coll.objects.link(star)
    ld = bpy.data.lights.new("Light_TreeStar", "POINT")
    ld.energy = 0.4 * 8.0
    ld.color = (1.0, 0.78, 0.42)
    ld.shadow_soft_size = 0.02
    light = bpy.data.objects.new("Light_TreeStar", ld)
    coll.objects.link(light)
    light.parent = star
    light.location = (0, 0, 0.05)
    star.visible_shadow = False
    return star, light


# ---------------------------------------------------------------- 3D 祝福字
def _title_obj(name, text, fonts, width, extrude, bevel, mat, coll, loc, res=8):
    font = _pick_font(fonts)
    path = font.filepath if font is not None else _FONT["serif"][0]
    me, bb = _font_mesh(text, path, 1.0, extrude, bevel, res)
    s = width / (bb[1] - bb[0])
    me2 = me.copy()
    me2.transform(Matrix.Rotation(radians(90), 4, "X") @ Matrix.Diagonal((s, s, s, 1.0)))
    me2.materials.append(mat)
    for p in me2.polygons:
        p.use_smooth = True
    try:
        me2.set_sharp_from_angle(angle=radians(40))
    except Exception:
        pass
    ob = bpy.data.objects.new(name, me2)
    ob.location = loc
    coll.objects.link(ob)
    return ob


def _build_title(coll, M):
    grp = bpy.data.objects.new("Title_Group", None)
    grp.empty_display_size = 0.15
    grp.location = TITLE_GROUP_POS
    coll.objects.link(grp)
    gp = Vector(TITLE_GROUP_POS)
    main = _title_obj("Title_Main", "Merry Christmas", _TITLE_FONTS, 1.06, 0.012, 0.0035,
                      M["title_gold"], coll, tuple(Vector(FS.TITLE_MAIN_POS) - gp), res=8)
    sub = _title_obj("Title_Sub", "Stay Tuned · MiniMax", _SUB_FONTS, 0.62, 0.005, 0.0012,
                     M["title_sub"], coll, tuple(Vector(FS.TITLE_SUB_POS) - gp), res=6)
    main.parent = grp
    sub.parent = grp
    # 8 颗小金星
    ms = MB()
    rng = random.Random(4242)
    spots = [(-0.62, 0.10), (-0.50, -0.10), (0.60, 0.11), (0.52, -0.09),
             (-0.30, 0.15), (0.32, 0.16), (-0.36, -0.16), (0.38, -0.15)]
    for (x, z) in spots:
        r = rng.uniform(0.022, 0.034)
        me = _star_mesh(r, r, r * 0.66, r * 0.38, r * 0.30, M["title_star"], levels=1)
        ms.add_mesh(me, Matrix.Translation((x, rng.uniform(-0.05, 0.05), z)), M["title_star"], smooth=True)
    stars = ms.finish("Title_Stars", coll, loc=(0, 0, 0), parent=grp)
    # 80 颗暖金星尘
    md = MB()
    for i in range(80):
        x = rng.uniform(-0.72, 0.72)
        z = rng.uniform(-0.24, 0.26)
        y = rng.uniform(-0.10, 0.10)
        r = rng.uniform(0.0012, 0.0026) / 2
        md.ico(r, (x, y, z), M["title_dust"], subdiv=1, smooth=False)
    dust = md.finish("Title_Stardust", coll, loc=(0, 0, 0), parent=grp)
    return grp, main, sub, stars, dust


# ============================================================================
#  5. 公开 API
# ============================================================================
def build_gifts_and_stage(scene):
    global _SCENE
    _SCENE = scene
    coll = bpy.data.collections.new(COLLECTION_NAME)
    scene.collection.children.link(coll)
    tex = _build_textures()
    M, N = _build_materials(tex)

    card = _build_greeting_card(coll, M)
    g1_base, g1_lid, g1_bow = _build_gift1(coll, M)
    rcard = _build_reset_card(coll, M)
    m4 = _build_m4_core(coll, M)
    globe = _build_snow_globe(coll, M)
    g2 = _build_gift2(coll, M)
    g3, g3_bow = _build_gift3(coll, M)
    tree_root, foliage, stardust = _build_tree(coll, M)
    star, star_light = _build_tree_star(coll, M)
    tgrp, tmain, tsub, tstars, tdust = _build_title(coll, M)

    nodes = {
        "tree_power": N["tree_power"],
        "star_glow": N["star_glow"],
        "stardust_progress": N["stardust_progress"],
        "title_glow": [N["title_main_glow"], N["title_sub_glow"], N["title_star_glow"], N["title_dust_glow"]],
        "card_glow": [N["card_glow"], N["card_glow_back"], N["card_glow_edge"]],
        "m4_glow": [N["m4_glow"], N["m4_text_glow"]],
    }
    assets = {
        "collection": coll,
        "greeting_card": card,
        "gift1_base": g1_base,
        "gift1_lid": g1_lid,
        "gift1_bow": g1_bow,
        "reset_card": rcard,
        "m4_core": m4,
        "mini_globe": globe,
        "gift2": g2,
        "gift3": g3,
        "gift3_bow": g3_bow,
        "tree_root": tree_root,
        "tree_foliage": foliage,
        "tree_star": star,
        "star_light": star_light,
        "tree_stardust": stardust,
        "title_group": tgrp,
        "title_main": tmain,
        "title_sub": tsub,
        "title_stars": tstars,
        "title_stardust": tdust,
        "title_objects": [tgrp, tmain, tsub, tstars, tdust],
        "materials": M,
        "textures": tex,
        "nodes": nodes,
    }
    # 默认状态: 标题隐藏
    set_title_reveal(assets, 1, 0.0)
    return assets


def _key_value(node, value, frame):
    sock = node.outputs[0]
    sock.default_value = value
    sock.keyframe_insert("default_value", frame=frame)


def set_tree_lighting(assets, frame, power=0.15, star_glow=0.4):
    """驱动树上三色灯珠 / Light_TreeStar / Prop_TreeStar 自发光 (直接打关键帧)."""
    n = assets["nodes"]
    for v in n["tree_power"]:
        _key_value(v, float(power), frame)
    _key_value(n["star_glow"], float(star_glow), frame)
    ld = assets["star_light"].data
    ld.energy = float(star_glow) * 8.0
    ld.keyframe_insert("energy", frame=frame)
    assets["tree_root"]["tree_power"] = float(power)


def set_stardust(assets, frame, progress=0.0):
    p = _clamp(float(progress))
    sd = assets["tree_stardust"]
    s = max(0.001, p)
    sd.scale = (s, s, s)
    sd.keyframe_insert("scale", frame=frame)
    sd["stardust_progress"] = p
    _key_value(assets["nodes"]["stardust_progress"], p, frame)


def set_title_reveal(assets, frame, progress=0.0, alpha=None):
    """Title_Group 渐现: 位置微升 + 缩放 + 自发光; progress=0 完全隐藏."""
    p = _clamp(float(alpha if alpha is not None else progress))
    grp = assets["title_group"]
    base = Vector(TITLE_GROUP_POS)
    grp.location = base + Vector((0, 0, -0.07 * (1.0 - p)))
    s = 0.86 + 0.14 * p
    grp.scale = (s, s, s)
    grp.keyframe_insert("location", frame=frame)
    grp.keyframe_insert("scale", frame=frame)
    hide = p <= 1e-4
    for ob in assets["title_objects"]:
        ob.hide_render = hide
        ob.hide_viewport = hide
        ob.keyframe_insert("hide_render", frame=frame)
        ob.keyframe_insert("hide_viewport", frame=frame)
    for v in assets["nodes"]["title_glow"]:
        _key_value(v, p, frame)
    grp["title_alpha"] = p


def set_treasure_glow(assets, frame, card_glow=0.35, m4_glow=1.2):
    n = assets["nodes"]
    for v in n["card_glow"]:
        _key_value(v, float(card_glow), frame)
    for v in n["m4_glow"]:
        _key_value(v, float(m4_glow), frame)


def set_gift3_bow_squash(assets, frame, squash=1.0):
    """麦芽糖站上 Gift #3 时压扁蝴蝶结 (squash=0.02 几乎贴平, 不穿鞋)."""
    bow = assets["gift3_bow"]
    s = max(0.001, float(squash))
    bow.scale = (1.0 + 0.25 * (1.0 - s), 1.0 + 0.25 * (1.0 - s), s)
    bow.keyframe_insert("scale", frame=frame)
    bow["bow_scale_z"] = s


# ============================================================================
#  6. 纯 CPU 自测
# ============================================================================
def _world_bbox(ob):
    pts = [ob.matrix_world @ v.co for v in ob.data.vertices]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def _self_test(scene, assets):
    bpy.context.view_layer.update()
    results = []

    def check(name, cond, info=""):
        results.append((name, bool(cond), info))
        print(("  [PASS] " if cond else "  [FAIL] ") + name + (("  -> " + str(info)) if info else ""))

    BZ = FS.BENCH_Z
    need = ["Prop_GreetingCard", "Prop_Gift1_Base", "Prop_Gift1_Lid", "Prop_ResetCard", "Prop_M4Core",
            "Prop_MiniSnowGlobe", "Prop_Gift2_Emerald", "Prop_Gift3_StarBlue", "Prop_Gift3_Bow",
            "Prop_TreeStar", "Light_TreeStar", "Tree_Root", "Title_Group", "Title_Main", "Title_Sub",
            "Prop_TreeStardust"]
    names = set(bpy.data.objects.keys())
    check("对象名称齐全", all(n in names for n in need), [n for n in need if n not in names])

    # --- 底面贴合 BENCH_Z
    for key, tol in (("greeting_card", 1e-4), ("gift1_base", 1e-4), ("gift2", 1e-4), ("gift3", 1e-4)):
        bb = _world_bbox(assets[key])
        check("%s 底面贴合 BENCH_Z" % assets[key].name, abs(bb[4] - BZ) < tol, "min_z=%.6f" % bb[4])
    for key in ("reset_card", "m4_core", "mini_globe"):
        bb = _world_bbox(assets[key])
        check("%s 落在桌面" % assets[key].name, abs(bb[4] - BZ) < 1e-4, "min_z=%.6f" % bb[4])
    bb = _world_bbox(assets["tree_foliage"])
    pot = bpy.data.objects["Prop_DeskTree_Pot"]
    check("圣诞树盆底面贴合 BENCH_Z", abs(_world_bbox(pot)[4] - BZ) < 1e-4)
    check("圣诞树高度 0.560", abs(bb[5] - (BZ + FS.DESK_TREE["height"])) < 2e-3, "top=%.5f" % bb[5])
    rmax = max(hypot(v.co.x, v.co.y) for v in assets["tree_foliage"].data.vertices)
    check("圣诞树底半径 0.195", abs(rmax - FS.DESK_TREE["base_r"]) < 1e-3, "r=%.5f" % rmax)
    bb = _world_bbox(assets["tree_star"])
    check("顶星落在桌面", abs(bb[4] - BZ) < 1e-4, "min_z=%.6f" % bb[4])
    check("顶星直径约 0.072", abs((bb[1] - bb[0]) - 0.072) < 2e-3, "w=%.5f" % (bb[1] - bb[0]))

    # --- 尺寸
    bb = assets["greeting_card"]
    dims = bb.dimensions
    check("贺卡尺寸 0.20x0.014x0.12",
          abs(dims.x - 0.20) < 1e-3 and abs(dims.y - 0.014) < 1e-3 and abs(dims.z - 0.12) < 1e-3,
          "%.4f x %.4f x %.4f" % (dims.x, dims.y, dims.z))
    bb = _world_bbox(assets["gift1_base"])
    check("Gift#1 盒身 0.22x0.22x0.125",
          abs(bb[1] - bb[0] - 0.22) < 1.5e-3 and abs(bb[3] - bb[2] - 0.22) < 1.5e-3 and abs(bb[5] - bb[4] - 0.125) < 1e-4,
          "%.4f x %.4f x %.4f" % (bb[1] - bb[0], bb[3] - bb[2], bb[5] - bb[4]))
    bb = _world_bbox(assets["gift1_lid"])
    check("Gift#1 盒盖 0.232x0.232x0.035",
          abs(bb[1] - bb[0] - 0.232) < 1.5e-3 and abs(bb[3] - bb[2] - 0.232) < 1.5e-3
          and abs(bb[5] - bb[4] - 0.035) < 1e-3,
          "%.4f x %.4f x %.4f" % (bb[1] - bb[0], bb[3] - bb[2], bb[5] - bb[4]))
    check("盒盖原点 = lid_closed_z", abs(assets["gift1_lid"].location.z - FS.GIFT_1["lid_closed_z"]) < 1e-6)
    check("盒盖与盒身分离", assets["gift1_lid"] is not assets["gift1_base"])
    b2 = _world_bbox(assets["gift2"])
    check("Gift#2 高度严格 0.140", abs(b2[5] - b2[4] - 0.140) < 1e-4, "%.6f" % (b2[5] - b2[4]))
    check("Gift#2 宽深 0.19", abs(b2[1] - b2[0] - 0.19) < 1.5e-3 and abs(b2[3] - b2[2] - 0.19) < 1.5e-3)
    b3 = _world_bbox(assets["gift3"])
    check("Gift#3 高度严格 0.130", abs(b3[5] - b3[4] - 0.130) < 1e-4, "%.6f" % (b3[5] - b3[4]))
    check("Gift#3 宽深 0.16", abs(b3[1] - b3[0] - 0.16) < 1.5e-3 and abs(b3[3] - b3[2] - 0.16) < 1.5e-3)
    check("叠加后顶面精确 1.090", abs((BZ + 0.140 + 0.130) - 1.090) < 1e-6)
    bb = _world_bbox(assets["reset_card"])
    check("RESET CARD 尺寸 0.115x0.072x0.006",
          abs(bb[1] - bb[0] - 0.115) < 1e-3 and abs(bb[3] - bb[2] - 0.072) < 1e-3 and abs(bb[5] - bb[4] - 0.006) < 1e-4,
          "%.4f x %.4f x %.4f" % (bb[1] - bb[0], bb[3] - bb[2], bb[5] - bb[4]))
    bb = _world_bbox(assets["m4_core"])
    check("M4 Core 直径约 0.082", abs(max(bb[1] - bb[0], bb[3] - bb[2], bb[5] - bb[4]) - 0.082) < 4e-3,
          "%.4f" % max(bb[1] - bb[0], bb[3] - bb[2], bb[5] - bb[4]))
    bb = _world_bbox(assets["mini_globe"])
    check("雪球直径 0.074", abs(bb[1] - bb[0] - 0.074) < 1e-3 and abs(bb[5] - bb[4] - 0.074) < 1e-3,
          "%.4f x %.4f" % (bb[1] - bb[0], bb[5] - bb[4]))

    # --- 盒身中空可容三件宝物
    cx, cy = FS.GIFT_1["pos"][0], FS.GIFT_1["pos"][1]
    cav = (cx - 0.1014, cx + 0.1014, cy - 0.1014, cy + 0.1014, BZ + 0.008, BZ + 0.125)
    ok = True
    info = []
    for key, spec in (("reset_card", FS.RESET_CARD), ("m4_core", FS.M4_CORE), ("mini_globe", FS.MINI_GLOBE)):
        ob = assets[key]
        old = ob.location.copy()
        ob.location = spec["inside_pos"]
        bpy.context.view_layer.update()
        bb = _world_bbox(ob)
        ob.location = old
        inside = (bb[0] > cav[0] and bb[1] < cav[1] and bb[2] > cav[2] and bb[3] < cav[3] and bb[4] > cav[4])
        ok = ok and inside
        info.append("%s:%s" % (ob.name, "OK" if inside else "OUT"))
    bpy.context.view_layer.update()
    check("Gift#1 盒身中空可容三件宝物", ok, info)

    # --- 贴图 pack + 几何无 NaN
    packed = all(img.packed_file is not None for img in _TEXTURE_IMAGES.values())
    check("全部文字/纹样贴图已 pack()", packed and len(_TEXTURE_IMAGES) >= 9,
          "%d 张" % len(_TEXTURE_IMAGES))
    nan = 0
    nvert = 0
    for ob in assets["collection"].objects:
        if ob.type != "MESH":
            continue
        for v in ob.data.vertices:
            nvert += 1
            if not (math.isfinite(v.co.x) and math.isfinite(v.co.y) and math.isfinite(v.co.z)):
                nan += 1
    check("全部网格无 NaN 顶点", nan == 0, "%d 顶点" % nvert)

    # --- 关键帧打点
    try:
        set_tree_lighting(assets, 1, power=0.15, star_glow=0.4)
        set_tree_lighting(assets, 572, power=2.2, star_glow=2.2)
        set_title_reveal(assets, 1, 0.0)
        set_title_reveal(assets, 655, 1.0)
        set_treasure_glow(assets, 1, card_glow=0.35, m4_glow=1.2)
        set_treasure_glow(assets, 602, card_glow=1.6, m4_glow=2.4)
        set_stardust(assets, 572, 1.0)
        set_gift3_bow_squash(assets, 518, 0.02)
        set_gift3_bow_squash(assets, 1, 1.0)
        check("set_tree_lighting / set_title_reveal / set_treasure_glow 关键帧无报错", True)
    except Exception as e:
        check("关键帧打点", False, repr(e))

    bad = [r for r in results if not r[1]]
    print("=" * 68)
    print("SELF-TEST: %d/%d PASS" % (len(results) - len(bad), len(results)))
    print("=" * 68)
    if bad:
        raise AssertionError("自测未通过: %s" % [b[0] for b in bad])
    return True


# ---------------------------------------------------------------- 预览舞台
def _preview_stage(scene):
    coll = bpy.data.collections.new("Preview_Stage")
    scene.collection.children.link(coll)
    mb = MB()
    mb.box(-2.4, 2.2, -1.6, 1.30, FS.BENCH_Z - 0.08, FS.BENCH_Z,
           _simple_mat("M_PreviewBench", (0.115, 0.058, 0.028), rough=0.32, coat=0.35)[0])
    mb.box(-5.0, 5.0, 2.30, 2.40, 0.0, 4.5,
           _simple_mat("M_PreviewWall", (0.045, 0.034, 0.030), rough=0.9)[0])
    mb.finish("Preview_Bench", coll)

    def area(name, loc, target, size, energy, color):
        ld = bpy.data.lights.new(name, "AREA")
        ld.size = size
        ld.energy = energy
        ld.color = color
        ob = bpy.data.objects.new(name, ld)
        ob.location = loc
        d = Vector(target) - Vector(loc)
        ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        coll.objects.link(ob)
        return ob

    area("Preview_Key", (-1.4, -2.0, 2.5), (0.0, 0.45, 0.95), 1.6, 105.0, (1.0, 0.92, 0.82))
    area("Preview_Fill", (2.0, -1.6, 1.7), (0.2, 0.5, 1.0), 2.2, 26.0, (0.78, 0.86, 1.0))
    area("Preview_Rim", (0.4, 2.0, 2.7), (0.2, 0.6, 1.2), 1.4, 60.0, (1.0, 0.84, 0.62))
    area("Preview_Title", (0.1, -0.4, 2.5), (0.1, 1.48, 1.68), 1.0, 55.0, (1.0, 0.90, 0.75))
    w = bpy.data.worlds.new("Preview_World")
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.020, 0.015, 0.013, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    scene.world = w
    return coll


def _look_cam(scene, coll, name, loc, target, lens):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.sensor_width = 36.0
    cd.clip_start = 0.01
    cd.clip_end = 60.0
    ob = bpy.data.objects.new(name, cd)
    ob.location = loc
    d = Vector(target) - Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    coll.objects.link(ob)
    return ob


def _render_check(scene, assets):
    out_dir = os.path.join(FS.PROJECT_ROOT, "output")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "props_check.png")

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    try:
        bpy.context.preferences.addons["cycles"].preferences.compute_device_type = "NONE"
    except Exception:
        pass
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.transmission_bounces = 8
    scene.cycles.glossy_bounces = 4
    scene.render.resolution_x = 320
    scene.render.resolution_y = 270
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Punchy"
    except Exception:
        scene.view_settings.look = "None"

    coll = _preview_stage(scene)
    BZ = FS.BENCH_Z
    PW, PH = 320, 270
    panels = []

    def snap(tag, frame, cam, label):
        scene.frame_set(frame)
        scene.camera = cam
        tmp = os.path.join(tempfile.gettempdir(), "m4panel_%s.png" % tag)
        scene.render.filepath = tmp
        bpy.ops.render.render(write_still=True)
        panels.append((_read_png(tmp), label))
        os.remove(tmp)

    # ---- 面板 6 (先拍): 电影真实初始布局全景
    set_tree_lighting(assets, 30, power=2.2, star_glow=2.0)
    set_stardust(assets, 30, 1.0)
    set_title_reveal(assets, 30, 1.0)
    set_treasure_glow(assets, 30, card_glow=0.8, m4_glow=1.8)
    cam6 = _look_cam(scene, coll, "Cam_Wide", (-0.05, -2.35, BZ + 0.62), (0.02, 0.55, BZ + 0.26), 34.0)
    snap("wide", 30, cam6, "6 Wide (spec layout)")

    # ---- 面板 1: 贺卡特写
    set_title_reveal(assets, 10, 0.0)
    set_tree_lighting(assets, 10, power=0.15, star_glow=0.4)
    set_stardust(assets, 10, 0.0)
    set_treasure_glow(assets, 10, card_glow=0.35, m4_glow=1.2)
    cam1 = _look_cam(scene, coll, "Cam_Card", (-0.51, -0.42, BZ + 0.080), (-0.56, 0.16, BZ + 0.060), 72.0)
    snap("card", 10, cam1, "1 Greeting Card")

    # ---- 面板 2: 开盖 Gift #1 + 三件宝物 (预览摆位, 仅为验收)
    lid = assets["gift1_lid"]
    lid.location = (0.31, 0.66, BZ + 0.010)
    lid.rotation_euler = (0, 0, radians(24))
    rc = assets["reset_card"]
    rc.rotation_euler = (radians(64), 0, radians(-6))
    rc.location = (-0.105, 0.185, BZ + 0.036)
    assets["m4_core"].location = (0.030, 0.185, BZ + 0.041)
    assets["mini_globe"].location = (0.140, 0.190, BZ + 0.037)
    cam2 = _look_cam(scene, coll, "Cam_Gift1", (-0.02, -0.34, BZ + 0.25), (0.03, 0.30, BZ + 0.045), 40.0)
    snap("gift1", 10, cam2, "2 Gift #1 + 3 Treasures")

    # ---- 面板 3: Gift #2 + Gift #3 叠放
    assets["gift2"].location = FS.GIFT_2["target_pos"]
    assets["gift3"].location = FS.GIFT_3["target_pos"]
    cam3 = _look_cam(scene, coll, "Cam_Stack", (0.19, -0.30, BZ + 0.30), (0.28, 0.48, BZ + 0.135), 70.0)
    snap("stack", 10, cam3, "3 Gift #2 + Gift #3")

    # ---- 面板 4: 亮灯圣诞树 + 顶星 + 星尘
    assets["tree_star"].location = FS.DESK_TREE["star_mount_pos"]
    set_tree_lighting(assets, 20, power=2.2, star_glow=2.2)
    set_stardust(assets, 20, 1.0)
    cam4 = _look_cam(scene, coll, "Cam_Tree", (0.52, -0.52, BZ + 0.46), (0.58, 0.50, BZ + 0.31), 44.0)
    snap("tree", 20, cam4, "4 Tree + Star + Stardust")

    # ---- 面板 5: 3D 祝福字
    set_title_reveal(assets, 20, 1.0)
    cam5 = _look_cam(scene, coll, "Cam_Title", (0.10, -0.55, 1.68), (0.10, 1.48, 1.68), 52.0)
    snap("title", 20, cam5, "5 Merry Christmas / Stay Tuned")

    # ---- 面板 7/8/9: 细节特写 (Shot 6 提亮状态 card_glow=1.4 / m4_glow=2.2)
    set_title_reveal(assets, 40, 0.0)
    set_tree_lighting(assets, 40, power=2.2, star_glow=2.2)
    set_stardust(assets, 40, 1.0)
    set_treasure_glow(assets, 40, card_glow=1.4, m4_glow=2.2)
    cam7 = _look_cam(scene, coll, "Cam_Globe", (0.140, -0.110, BZ + 0.095), (0.140, 0.190, BZ + 0.030), 85.0)
    snap("globe", 40, cam7, "7 Snow Globe (badge)")
    cam8 = _look_cam(scene, coll, "Cam_Reset", (-0.100, -0.020, BZ + 0.100), (-0.105, 0.185, BZ + 0.036), 62.0)
    snap("reset", 40, cam8, "8 RESET CARD")
    cam9 = _look_cam(scene, coll, "Cam_M4", (0.030, -0.010, BZ + 0.100), (0.030, 0.185, BZ + 0.041), 72.0)
    snap("m4", 40, cam9, "9 M4 Core")

    # ---- 合成 960x810 (3x3 宫格)
    W, H = 960, 810
    cv = _Canvas(W, H, (12, 10, 10))
    for i, (img, label) in enumerate(panels):
        x0 = (i % 3) * PW
        y0 = (i // 3) * PH
        cv.rgb[y0:y0 + PH, x0:x0 + PW] = img
    for i in (1, 2):
        cv.rgb[:, i * PW - 1:i * PW + 1] = (0.04, 0.03, 0.03)
    for j in (1, 2):
        cv.rgb[j * PH - 1:j * PH + 1, :] = (0.04, 0.03, 0.03)
    for i, (img, label) in enumerate(panels):
        x0 = (i % 3) * PW
        y0 = (i // 3) * PH
        cv.rect(x0 + 4, y0 + PH - 26, x0 + 12 + len(label) * 6.4, y0 + PH - 4, (16, 12, 10), r=4)
        try:
            m = _text_mask(label, "sans", 11)
            cv.text(m, x0 + 8, y0 + PH - 15, (236, 222, 196), anchor="lm")
        except Exception:
            pass
    cv.save(out_path)
    print("RENDERED ->", out_path)
    return out_path


if __name__ == "__main__":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    assets = build_gifts_and_stage(scene)
    _self_test(scene, assets)
    _render_check(scene, assets)
    print("ALL DONE")
