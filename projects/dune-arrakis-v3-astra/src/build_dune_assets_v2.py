"""Dune V2 library. Blender 4.3.2 -b --factory-startup --python-exit-code 1 -P build_dune_assets_v2.py -- final
Modes: check (build, pack, reopen, validate), final (also render), sheet (reopen and render), verify (reopen and check only).
Run inside E:/dune_work/v2/temp/assets with all profile and cache variables redirected here.
Source geometry and shader routines adapted from the workspace V1 generator. No V1 scene import.
"""

import bpy, sys, os, json, random, numpy as np
from math import *
from mathutils import Vector as V, Matrix as M, Euler
from pathlib import Path

root = Path("E:/dune_work/assets")
work = Path("E:/dune_work/v2/temp/assets")
assert Path.cwd() == work and bpy.app.version[:3] == (4, 3, 2)
for key in (
    "TEMP TMP USERPROFILE LOCALAPPDATA APPDATA OPTIX_CACHE_PATH CUDA_CACHE_PATH BLENDER_USER_RESOURCES".split()
):
    assert Path(os.environ[key]).is_relative_to(work), key
blend = work.parents[1] / "assets/dune_assets_v2.blend"
mode = sys.argv[-1]
bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
S.render.engine = "CYCLES"
S.render.resolution_percentage = 100
S.unit_settings.system = "METRIC"
bpy.context.preferences.filepaths.save_version = 0
bpy.context.preferences.filepaths.temporary_directory = os.environ["TEMP"]
rand = random.Random(3420)
U = rand.uniform


def col(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or S.collection).children.link(c)
    return c


H = col("HERO_HARVESTER_V2")
O = col("HERO_ORNITHOPTER_V2")
W = col("HERO_SHAI_HULUD_V2")
A = col("WORM_HEAD_MAW", W)
B = col("WORM_BODY", W)


def obj(name, data, where, c, parent=None):
    o = bpy.data.objects.new(name, data)
    c.objects.link(o)
    o.parent = parent
    o.location = where
    return o


def rgba(v):
    return (*v, 1)


def node(t, k):
    return t.nodes.new("ShaderNode" + k)


def wire(t, a, b):
    t.links.new(a, b)


def arrange(t):
    depths = {}

    def scan(n, d):
        if n in depths and depths[n] >= d:
            return
        depths[n] = d
        for i in n.inputs:
            for l in i.links:
                scan(l.from_node, d + 1)

    for n in t.nodes:
        if n.type in ("OUTPUT_MATERIAL", "OUTPUT_WORLD"):
            scan(n, 0)
    levels = {}
    for n, d in depths.items():
        n.location = (-d * 290, -levels.get(d, 0))
        levels[d] = levels.get(d, 0) + (620 if n.type == "BSDF_PRINCIPLED" else 380)


images = {}
for f in (root / "textures").glob("*2k.*"):
    i = bpy.data.images.load(str(f))
    if "_nor" in f.stem or "_rough" in f.stem:
        i.colorspace_settings.name = "Non-Color"
    i.use_fake_user = True
    images[f.stem.replace("_gl", "").replace("_2k", "")] = i


def mat(name, rgb, metal=0.15, rough=0.55, pat=None, scale=1, relief=0.02, light=0, grain=False, teeth=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = rgba(rgb)
    t = m.node_tree
    p = t.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = rgba(rgb)
    p.inputs["Metallic"].default_value = metal
    p.inputs["Roughness"].default_value = rough
    if light:
        p.inputs["Emission Color"].default_value = rgba(rgb)
        p.inputs["Emission Strength"].default_value = light

    def n(k):
        return node(t, k)

    def link(a, b):
        wire(t, a, b)

    def mix(a, b, f, typ="MIX"):
        q = n("MixRGB")
        q.blend_type = typ
        for j, x in enumerate((f, a, b)):
            if isinstance(x, (tuple, list)):
                q.inputs[j].default_value = rgba(x)
            elif isinstance(x, (float, int)):
                q.inputs[j].default_value = x
            else:
                link(x, q.inputs[j])
        return q.outputs[0]

    def ramp(x, stops):
        q = n("ValToRGB")
        r = q.color_ramp
        r.elements.remove(r.elements[1])
        for j, (a, b) in enumerate(stops):
            e = r.elements.new(a) if j else r.elements[0]
            e.position = a
            e.color = rgba(b if isinstance(b, tuple) else (b,) * 3)
        link(x, q.inputs[0])
        return q.outputs[0]

    if pat or grain:
        geo = n("NewGeometry")
        uv = n("TexCoord").outputs["Object"]
        stretch = n("VectorMath")
        stretch.operation = "MULTIPLY"
        stretch.inputs[1].default_value = (scale, scale, scale * (5 if grain else 1))
        link(uv, stretch.inputs[0])
        vec = stretch.outputs[0]

        def noise(s, d):
            q = n("TexNoise")
            q.inputs["Scale"].default_value = s
            q.inputs["Detail"].default_value = d
            q.inputs["Roughness"].default_value = 0.72
            link(vec, q.inputs[0])
            return q.outputs[0]

        base = noise(2.4, 6)
        grit = noise(51, 3)
        mottled = ramp(
            base,
            [
                (0.29, tuple(v * (0.74 if pat and "sand" in pat else 0.16) for v in rgb)),
                (0.54, rgb),
                (0.72, tuple(v * (1.23 if pat and "sand" in pat else 1.9) for v in rgb)),
            ],
        )
        bump = mix(base, grit, 0.24)
        if pat:

            def im(suffix):
                q = n("TexImage")
                q.image = images[pat + "_" + suffix]
                q.projection = "BOX"
                q.projection_blend = 0.18
                link(vec, q.inputs[0])
                return q.outputs[0]

            tex = im("diff")
            mottled = mix(mottled, tex, 0.46 if "sand" in pat else 0.63, "MULTIPLY")
            link(mix((rough,) * 3, im("rough"), 0.38), p.inputs["Roughness"])
            bump = mix(bump, tex, 0.46)
            if "sand" in pat:
                normal = n("NormalMap")
                normal.space = "OBJECT"
                normal.inputs["Strength"].default_value = 0.55
                link(im("nor"), normal.inputs["Color"])
        if grain or metal > 0.1:
            sep = n("SeparateXYZ")
            link(geo.outputs["Normal"], sep.inputs[0])
            dust = ramp(
                mix(sep.outputs[2], base, 0.41, "MULTIPLY"),
                [(0.47, 0), (0.82, (0.001 if name == "Gullet" else 0.142) if grain else 0.074)],
            )
            mottled = mix(mottled, (0.55, 0.365, 0.185), dust)
            wear = ramp(
                mix(geo.outputs["Pointiness"], grit, 0.24),
                [
                    (0.38, 0.002 if name == "Gullet" else 0.035),
                    (0.458, 0),
                    (0.56, 0),
                    (0.639, 0.001 if name == "Gullet" else 0.11),
                ],
            )
            mottled = mix(mottled, (0.5, 0.348, 0.201) if grain else (0.39, 0.33, 0.24), wear)
        link(mottled, p.inputs["Base Color"])
        q = n("Bump")
        q.inputs["Strength"].default_value = 0.58
        q.inputs["Distance"].default_value = relief
        link(bump, q.inputs["Height"])
        if pat and "sand" in pat:
            link(normal.outputs[0], q.inputs["Normal"])
        if pat and "sand" in pat:
            wave = n("TexWave")
            wave.bands_direction = "Y"
            wave.inputs["Scale"].default_value = 31
            wave.inputs["Distortion"].default_value = 17
            wave.inputs["Detail"].default_value = 3
            wave.inputs["Detail Scale"].default_value = 1.2
            link(vec, wave.inputs[0])
            rip = n("Bump")
            rip.inputs["Strength"].default_value = 0.28
            rip.inputs["Distance"].default_value = 0.009
            link(wave.outputs[0], rip.inputs["Height"])
            link(q.outputs[0], rip.inputs["Normal"])
            link(rip.outputs[0], p.inputs["Normal"])
        else:
            link(q.outputs[0], p.inputs["Normal"])
    if teeth:
        k = n("SeparateXYZ")
        link(n("TexCoord").outputs["Generated"], k.inputs[0])
        x = k.outputs[0]
        hue = ramp(
            x,
            [
                (0, (0.042, 0.012, 0.008)),
                (0.21, (0.18, 0.081, 0.032)),
                (0.47, (0.61, 0.39, 0.194)),
                (0.96, rgb),
            ],
        )
        link(hue, p.inputs["Base Color"])
        tra = n("BsdfTranslucent")
        link(hue, tra.inputs[0])
        q = n("MixShader")
        link(ramp(x, [(0.35, 0), (0.86, 0.15)]), q.inputs[0])
        link(p.outputs[0], q.inputs[1])
        link(tra.outputs[0], q.inputs[2])
        link(q.outputs[0], t.nodes.get("Material Output").inputs[0])
    arrange(t)
    return m


och = mat("Oxide • ochre enamel", (0.325, 0.238, 0.151), 0.42, 0.56, "rusty_metal_02", 0.24, 0.065)
pale = mat("Bleached primer", (0.453, 0.35, 0.243), 0.35, 0.55, "rusty_metal_02", 0.31, 0.05)
rib = mat("Zinc • pressed", (0.37, 0.262, 0.17), 0.44, 0.55, "corrugated_iron", 0.27, 0.075)
side = mat("Ceramic cladding", (0.41, 0.277, 0.15), 0.36, 0.61, "container_side", 0.22, 0.07)
gun = mat("Cast steel", (0.117, 0.098, 0.078), 0.62, 0.52, "rusty_metal_02", 0.46, 0.043)
trim = mat("Steel • abraded", (0.32, 0.259, 0.187), 0.72, 0.44, "rusty_metal_02", 0.73, 0.025)
tread = mat("Tread • graphite", (0.084, 0.078, 0.069), 0.54, 0.69, "rusty_metal_02", 0.63, 0.043)
gap = mat("Recess", (0.014, 0.009, 0.007), 0.13, 0.78)
black = mat("Gasket", (0.022, 0.018, 0.016), 0.32, 0.53)
lamp = mat("Running amber", (1, 0.35, 0.065), 0, 0.3, light=4)
cer = mat("Thopter • ceramic", (0.112, 0.127, 0.144), 0.55, 0.385, "rusty_metal_02", 1.4, 0.008)
alu = mat("Thopter • titanium", (0.145, 0.159, 0.162), 0.74, 0.31, "rusty_metal_02", 1.1, 0.009)
carbon = mat("Thopter • carbon laminate", (0.043, 0.05, 0.054), 0.45, 0.39, "corrugated_iron", 1.8, 0.004)
glass = mat("Solar glass", (0.067, 0.108, 0.12), 0.42, 0.103)
gp = glass.node_tree.nodes.get("Principled BSDF")
gp.inputs["Transmission Weight"].default_value = 0.68
gp.inputs["Coat Weight"].default_value = 0.63
shell = mat("Keratin • plate", (0.315, 0.183, 0.095), 0.025, 0.69, None, 0.46, 0.33, grain=True)
bone = mat("Keratin • lip", (0.41, 0.246, 0.119), 0.02, 0.72, None, 0.59, 0.29, grain=True)
hide = mat("Keratin • furrow", (0.091, 0.043, 0.024), 0.03, 0.74, None, 0.52, 0.205, grain=True)
flesh = mat("Gingiva", (0.167, 0.048, 0.028), 0.02, 0.46, None, 0.85, 0.105, grain=True)
deep = mat("Gullet", (0.011, 0.0019, 0.0008), 0, 0.94, None, 0.37, 0.26, grain=True)
ivory = mat("Crystal • baleen", (0.85, 0.691, 0.433), 0.025, 0.365, teeth=True)
ember = mat("Subpharyngeal glow", (0.56, 0.106, 0.009), 0, 1, light=0.009)
X, Y, Z = V((1, 0, 0)), V((0, 1, 0)), V((0, 0, 1))
zero = (0, 0, 0)


def rot(r):
    if isinstance(r, M):
        return r
    return Euler(r).to_matrix()


def circle(a):
    return V((cos(a), sin(a), 0))


class Mesh:
    def __init__(self):
        self.v = []
        self.f = []
        self.m = []
        self.ids = []
        self.smooth = []

    def pt(self, x):
        self.v.append(tuple(x))
        return len(self.v) - 1

    def face(self, v, m, s=False):
        if m not in self.m:
            self.m.append(m)
        self.f.append(tuple(v))
        self.ids.append(self.m.index(m))
        self.smooth.append(s)

    def bridge(self, a, b, m, s=False, loop=True, flip=False):
        for j in range(len(a) if loop else len(a) - 1):
            k = (j + 1) % len(a)
            p = (a[j], a[k], b[k], b[j])
            self.face(p[::-1] if flip else p, m, s)

    def loft(self, rings, m, caps=True, s=False):
        a = None
        for points in rings:
            b = [self.pt(x) for x in points]
            if a is None:
                if caps:
                    self.face(b[::-1], m)
            else:
                self.bridge(a, b, m, s)
            a = b
        if caps:
            self.face(a, m)

    def box(self, pos, d, m, b=0, r=zero, cut=0):
        p = V(pos)
        x, y, z = V(d) / 2
        R = rot(r)
        b = min(b, 0.43 * min(x, y, z))
        c = min(max(b, cut), 0.92 * min(x, y))

        def rect(z, h):
            a = x - h
            w = y - h
            k = max(0.0001, c - h * 0.58)
            xy = (
                [
                    (a - k, w),
                    (-a + k, w),
                    (-a, w - k),
                    (-a, -w + k),
                    (-a + k, -w),
                    (a - k, -w),
                    (a, -w + k),
                    (a, w - k),
                ]
                if c
                else [(a, w), (-a, w), (-a, -w), (a, -w)]
            )
            return [p + R @ V((i, j, z)) for i, j in xy]

        self.loft(
            [rect(-z, b), rect(-z + b, 0), rect(z - b, 0), rect(z, b)] if b else [rect(-z, 0), rect(z, 0)], m
        )

    def rod(self, a, b, r, m, n=10, r2=None):
        a, b = V(a), V(b)
        q = (b - a).to_track_quat("Z", "Y")
        self.loft(
            [
                [p + q @ (circle(tau * i / n) * k) for i in range(n)]
                for p, k in [(a, r), (b, r if r2 is None else r2)]
            ],
            m,
            True,
            n > 10,
        )

    def bar(self, a, b, w, h, m, k=0):
        a, b = V(a), V(b)
        self.box((a + b) / 2, (w, h, (b - a).length), m, k, (b - a).to_track_quat("Z", "Y").to_matrix())

    def raw(self, p, f, m):
        off = len(self.v)
        self.v.extend(p)
        for a in f:
            self.face([int(i) + off for i in a], m)

    def data(self, name):
        d = bpy.data.meshes.new(name)
        d.from_pydata(self.v, [], self.f)
        for m in self.m:
            d.materials.append(m)
        d.polygons.foreach_set("material_index", np.array(self.ids, dtype=np.int32))
        d.polygons.foreach_set("use_smooth", np.array(self.smooth, dtype=bool))
        d.update()
        return d

    def put(self, name, c, p=zero, parent=None):
        return obj(name, self.data(name), p, c, parent)


kit = np.load(root / "kitbash/select.npz")


def gateway(g, i, pos, size, m):
    pts = kit["p" + str(i)][:, [1, 0, 2]]
    pts = ((pts - pts.min(0)) / np.ptp(pts, axis=0) - 0.5) * size + pos
    g.raw(pts, kit["f" + str(i)][:, ::-1], m)


edge = mat("Shear | bare nickel", (0.84, 0.72, 0.56), 0.83, 0.25)
signal = mat("Oxide | rescue vermilion", (0.91, 0.115, 0.021), 0.32, 0.41, "rusty_metal_02", 0.56, 0.03)
tin = mat("Witness pin | chalk steel", (0.96, 0.89, 0.71), 0.46, 0.36, "rusty_metal_02", 1.9, 0.012)
nav = mat("Starboard | signal", (0.07, 0.86, 0.51), 0, 0.28, light=5)
flash = mat("Xenon", (0.72, 0.92, 1), 0, 0.25, light=8)


def piece(g, name, p, parent=None, c=None):
    # Geometry and pivots specified in assembly space. All bind parents translate only.
    origin = V(p)
    g.v = [V(q) - origin for q in g.v]
    return g.put(name, c or H, origin - absolute(parent), parent)


def absolute(o):
    return V(o.location) + absolute(o.parent) if o else V()


def key(o, name, warp):
    o.shape_key_add(name="Basis")
    k = o.shape_key_add(name=name)
    for v in k.data:
        v.co = warp(v.co + absolute(o)) - absolute(o)
    return k


# S02. Arc length increases along the upper run toward +X.
D = 6.65
R = 2.17
N_LINKS = 50
LOOP = 4 * D + tau * R
PITCH = LOOP / N_LINKS


def belt(t):
    u = t % LOOP
    if u < 2 * D:
        return V((u - D, 0, R)), 0
    u -= 2 * D
    if u < pi * R:
        a = u / R
        return V((D + R * sin(a), 0, R * cos(a))), a
    u -= pi * R
    if u < 2 * D:
        return V((D - u, 0, -R)), pi
    a = pi + (u - 2 * D) / R
    return V((-D + R * sin(a), 0, R * cos(a))), a


def shoe(hero=False, close=False):
    g = Mesh()
    g.box(zero, (0.67, 4.83, 0.22), tread, 0.04 if close else 0)
    g.box((0, 0, 0.182), (0.23, 4.89, 0.144), trim, 0.019 if close else 0)
    for s in [-1, 1]:
        g.box((0.16, 1.86 * s, -0.15), (0.52, 0.33, 0.12), gun)
        g.rod((0, s * 2.34, 0), (0, s * 2.52, 0), 0.223, gun, 12 if close else 7)
        if not (hero and s == 1):
            g.rod((0, s * 2.52, 0), (0, s * 2.58, 0), 0.127, trim, 8)
        if close:
            for x in (-0.25, 0.25):
                g.box((x, s * 1.78, 0.135), (0.107, 1.22, 0.061), gun)
            for y in (0.55, 1.47, 2.18):
                g.rod((0.21, y * s, 0.102), (0.21, y * s, 0.143), 0.078, edge, 6)
            g.rod((0.36, s * 1.49, 0), (0.36, s * 2.33, 0), 0.118, gun, 9)
            g.rod((-0.36, s * 1.46, 0), (-0.36, s * 0.2, 0), 0.118, gun, 9)
    return g.data("Crawler | witness shoe" if hero else "Crawler | shoe " + str(close))


def gear():
    basic = shoe()
    detail = shoe(close=True)
    marked = shoe(True, True)
    for row, x in [("F", 14.35), ("R", -18.3)]:
        for side, s in [("L", 1), ("R", -1)]:
            suffix = row + side
            center = V((x, s * 8.33, R + 0.254))
            g = Mesh()
            g.box((0, 0, 0.24), (13.4, 3.52, 2.46), gun, 0.09, cut=1.4)
            g.box((0, 1.87 * s, 0.21), (12.21, 0.48, 1.68), och, 0.082)
            for i in range(3):
                u = (i - 1) * 4.1
                g.rod((u, -s * 1.5, 0.45), (u, -s * 1.5, 1.7), 0.54, trim, 12)
                g.rod((u, -s * 1.5, 1.67), (u, -s * 1.5, 1.96), 0.65, tread, 12)
            for u in [-D, D, -4.12, -2.06, 0, 2.06, 4.12]:
                large = abs(u) > 6
                r = 1.94 if large else 0.995
                z = 0 if large else -0.95
                for a, b, w, m in [
                    (-2, 2.06, 1, tread),
                    (2.06, 2.18, 0.86, trim),
                    (2.18, 2.27, 0.74, gun),
                    (2.27, 2.35, 0.52, och),
                    (2.35, 2.42, 0.29, tread),
                    (2.42, 2.48, 0.19, trim),
                ]:
                    g.rod((u, a * s, z), (u, b * s, z), r * w, m, 24 if large else 14)
                for i in range(10 if large else 6):
                    a = i * tau / (10 if large else 6)
                    q = V((u, 2.35 * s, z)) + rot((0, a, 0)) @ Z * r * 0.394
                    g.rod(q, q + Y * s * 0.066, 0.054 * r, trim, 6)
                    if large:
                        g.box(
                            (u + 1.18 * sin(a), 2.29 * s, z + 1.18 * cos(a)),
                            (0.18, 0.12, 0.36),
                            tread,
                            0,
                            (0, a, 0),
                        )
            for u in [-3, -1, 1, 3]:
                g.bar((u - 0.73, 2.27 * s, 0.06), (u + 0.25, 2.27 * s, 1.32), 0.22, 0.22, trim)
                g.box((u + 0.42, s * 2.23, 1.18), (0.68, 0.34, 0.42), gun, 0.05)
            pivot = center + Z * 1.94
            g.v = [V(v) + center for v in g.v]
            bogie = piece(g, "HARV_BOGIE_" + suffix, pivot)
            bogie["travel_m"] = 0.45
            bogie["pitch_deg"] = 8.0
            bogie["mount_to"] = "HARV_HULL_" + ("BOW" if row == "F" else "STERN")
            bogie["release_frame"] = 865 if suffix == "RL" else -1
            group = obj("HARV_TRACK_SHOES_" + suffix, None, center - pivot, H, bogie)
            group["loop_m"] = LOOP
            group["pitch_m"] = PITCH
            for i in range(N_LINKS):
                pt, ang = belt(i * PITCH)
                hero = suffix == "FL" and i == 27
                data = marked if hero else (detail if suffix == "FL" else basic)
                link = obj(f"HARV_LINK_{suffix}_{i:02d}", data, pt, H, group)
                link.rotation_euler.y = ang
                link["arc_m"] = i * PITCH
                if hero:
                    h = Mesh()
                    for a, b, r, m, n in [
                        (-0.04, 0.025, 0.217, signal, 24),
                        (0.025, 0.082, 0.182, tin, 24),
                        (0.082, 0.128, 0.154, tin, 6),
                        (0.128, 0.134, 0.082, gun, 18),
                        (0.134, 0.139, 0.057, edge, 8),
                    ]:
                        h.rod((0, a, 0), (0, b, 0), r, m, n)
                    h.box((0, 0.14, 0), (0.023, 0.014, 0.131), black)
                    h.put("HARV_PIN_FL_HERO", H, (0, 2.52, 0), link)
            f = Mesh()
            for i in range(18):
                t = i / 17
                u = x - 9.01 + t * 17.85
                z = 5.19 - 0.51 * max(0, 1 - abs(t) * 9) ** 2
                a = (u, center.y, z)
                f.box(a, (1.04, 5.16, 0.146), och if i % 4 else rib, 0.028)
                f.box((u, s * 10.9, z - 0.13), (1.025, 0.2, 0.31), trim if i % 3 else signal)
            guard = piece(f, "HARV_FENDER_" + suffix, center + Z * 2.71, bogie)
            if suffix == "FL":
                key(
                    guard,
                    "Chain_Strike",
                    lambda p: p + Z * (1.54 * max(0, (x - 5 - p.x) / 4) ** 2 * max(0, (p.y - 6) / 5)),
                )


gear()


def drum():
    g = Mesh()
    for y0, y1, rad, m in [
        (-4.51, 4.51, 1.72, gun),
        (-4.63, 4.63, 0.95, trim),
        (-4.77, 4.77, 0.69, gun),
        (-4.82, 4.82, 0.38, och),
    ]:
        g.rod((0, y0, 0), (0, y1, 0), rad, m, 40)
    for j in range(9):
        y = -4.4 + j * 1.1
        g.rod((0, y - 0.08, 0), (0, y + 0.08, 0), 2.17 if j in (0, 8) else 1.93, trim, 36)
    for j in range(8):
        y = -3.85 + j * 1.1
        for i in range(12):
            a = tau * i / 12 + abs(j - 3.5) * 0.14
            R = rot((0, a, 0))

            def tooth(z, x, w, d, h, m, tilt=0, dy=0, b=0):
                g.box(V((0, y + dy, 0)) + R @ V((x, 0, z)), (w, d, h), m, b, R @ rot((0, tilt, 0)))

            tooth(1.92, 0, 0.18, 0.99, 0.58, tread, 0.29)
            tooth(2.19, 0.18, 0.39, 0.99, 0.139, trim, -0.1)
            for sign in (-1, 1):
                tooth(1.905, 0.21, 0.27, 0.057, 0.49, gun, 0.28, sign * 0.459)
            for sign in (-1, 0, 1):
                tooth(2.21, 0.407, 0.196, 0.155, 0.108, pale, 0, sign * 0.289)
    d = g.data("Spice header • helical scoop master")
    ex = max(v.co.x for v in d.vertices)
    for s in [-1, 1]:
        obj("Header_" + ("L" if s > 0 else "R"), d, (30 - ex, s * 4.86, 2.42), H)


drum()


# S09. Load path ends at each rib. A small clear gap separates neutral bulkheads.
def body(code, a, b, z):
    g = Mesh()
    x = (a + b) / 2
    length = b - a
    g.box((x, 0, 4.39), (length, 11, 3.57), gun, 0.1, cut=0.36)
    g.box((x, 0, 5.91), (length, 18.9, 0.99), tread, 0.08, cut=1.36)
    if code != "STERN":
        g.box((x, 0, (6 + z) / 2), (length, 15.46, z - 6), gun, 0.1, cut=0.74)
    for end, d in [(a, 1), (b, -1)]:
        if end == a and code == "STERN":
            continue
        g.box((end + d * 0.09, 0, 8.36), (0.18, 16, 4.26), tread, 0.03)
        for y in range(-8, 9, 2):
            g.box((end, y, 8.38), (0.17, 0.25, 4.29), edge, 0.027)
            if y < 8:
                g.bar((end, y, 6.41), (end, y + 2, 10.39), 0.16, 0.14, trim)
        for h in (6.48, 10.61):
            g.box((end, 0, h), (0.183, 16.31, 0.16), edge, 0.028)
        for s in [-1, 1]:
            g.box((end + d * 0.21, s * 8.82, 8.26), (0.37, 1.85, 4.85), trim, 0.061)
            g.box((end, s * 8.82, 8.26), (0.149, 1.91, 4.91), edge, 0.03)
    for s in [-1, 1]:
        if code != "MID":
            for dx in (-4.1, 0, 4.1):
                u = (14.35 if code == "BOW" else -18.3) + dx
                g.rod((u, s * 6.85, 4.25), (u, s * 6.85, 5.87), 0.4, edge, 12)
    return g


def buckle(p, d):
    # Fold a corrugated wedge into the segment on the compressive side.
    u = (p.x - 5.5) * d
    f = max(0, min(1, (2.4 - u) / 2.36))
    return p + V((d * f * max(0, (p.z - 6) * 0.237), 0.27 * f * sin(p.z * 6.2), 0.18 * f * cos(5.4 * p.y + u)))


def bow():
    g = body("BOW", 5.63, 23.37, 11.41)
    box = g.box
    rod = g.rod
    for s in [-1, 1]:
        # split outriggers and hydraulic header linkage
        for y in [s * 9.84, s * 0.19]:
            g.bar((18.8, y, 9.96), (27.7, y, 2.4), 0.58, 1.22, och, 0.055)
            g.bar((18.8, y, 6.12), (27.7, y, 2.4), 0.44, 0.63, gun, 0.046)
            rod((20, y, 9.62), (24, y, 6.33), 0.265, tread, 14)
            rod((24, y, 6.33), (27.7, y, 2.4), 0.158, trim, 14)
            for x, z in [(18.8, 9.96), (27.7, 2.4)]:
                rod((x, y - 0.35, z), (x, y + 0.35, z), 0.66, trim, 20)
                rod((x, y - 0.41, z), (x, y + 0.41, z), 0.39, gun, 18)
        box((24.16, s * 5, 3.56), (6.25, 8.77, 1.32), rib, 0.06, (0, 0.35, 0))
        box((24.39, s * 5, 5.11), (5.86, 8.91, 0.41), och, 0.05, (0, 0.32, 0))
        for y in range(1, 10):
            box((24.39, s * y, 5.34), (5.84, 0.085, 0.16), trim, 0, (0, 0.32, 0))

        box((14.43, s * 5.25, 9.04), (17.21, 8.91, 5.32), och, 0.105, cut=1.71)
        box((14.43, s * 5.25, 11.75), (16.99, 8.71, 0.36), tread, 0.047, cut=1.67)
        for j in range(5):
            x = 8.32 + 3.11 * j
            for y in [2.69, 6.97]:
                box((x, s * y, 12.04), (3.014, 4.19, 0.34), pale if j == 2 else och, 0.063, cut=0.49)
            box((x, s * 9.74, 9.06), (3.059, 0.39, 4.67), gun, 0.05)
            for z in [7.01, 11.23]:
                box((x, s * 9.99, z), (2.98, 0.29, 0.182), trim)
        for x in [10.34]:
            y = s * 6.04
            for z, r, m in [(12.28, 2.41, tread), (12.39, 2.2, trim), (12.47, 2.04, gap), (12.54, 0.58, gun)]:
                rod((x, y, z - 0.21), (x, y, z), r, m, 40)
            for j in range(17):
                a = tau * j / 17
                box(
                    (x + 1.2 * cos(a), y + 1.2 * sin(a), 12.51),
                    (1.54, 0.288, 0.091),
                    tread,
                    0,
                    (0.36, 0, a + 0.18),
                )
            for j in range(-5, 6):
                box((x + j * 0.33, y, 12.62), (0.06, 2 * sqrt(4 - (j * 0.33) ** 2), 0.056), trim)

        box((23.39, s * 5.31, 9.25), (0.33, 4.48, 3.62), gap, 0.041)
        for i in range(12):
            box((23.65, s * 5.31, 7.73 + 0.269 * i), (0.31, 4.25, 0.12), trim, 0, (0, 0.47, 0))
        for y in [4, 6.9]:
            box((23.67, s * y, 11.2), (0.23, 0.88, 0.22), lamp)
    # bridge and service mast
    box((16.97, -2.93, 12.53), (7.49, 7.54, 1.46), och, 0.08, cut=1.31)
    box((17.31, -2.93, 13.37), (7.11, 7.12, 0.86), black, 0.066, cut=1.19)
    box((17.29, -2.93, 13.84), (7.45, 7.47, 0.32), pale, 0.061, cut=1.13)
    for j in range(-2, 3):
        box((20.89, -2.93 + j, 13.42), (0.13, 0.128, 0.79), trim)
    for j in range(-2, 3):
        box((17.31 + j, -6.49, 13.42), (0.13, 0.126, 0.79), trim)

    o = piece(g, "HARV_HULL_BOW", (5.5, 0, 6.0))
    key(o, "Buckle_Crack", lambda p: buckle(p, 1))
    for s in "LR":
        h = bpy.data.objects["Header_" + s]
        h.parent = o
        h.location -= o.location
    return o


def mid():
    g = body("MID", -10.86, 5.37, 10.81)
    box = g.box
    rod = g.rod
    for s in [-1, 1]:
        # recessed mechanical section
        box((-3, s * 8.05, 8.77), (14.5, 1, 4.36), gap, 0.06)
        gateway(g, 1, (-3, s * 8.72, 8.75), (13.5, 0.45, 3.53), trim)
        gateway(g, 7, (-0.98, s * 9.12, 8.59), (2.52, 0.49, 2.52), gun)
        gateway(g, 6, (-0.19, s * 9.42, 8.54), (0.75, 0.33, 0.77), trim)
        gateway(g, 11, (-5.6, s * 9.2, 8.81), (4.03, 0.51, 1.5), och)
        for i in range(6):
            x = -10 + i * 2.82
            g.bar((x, s * 9.45, 6.75), (x, s * 8.8, 11.31), 0.29, 0.4, trim, 0.03)
            if i < 5:
                g.bar((x, s * 9.38, 6.88), (x + 2.82, s * 8.85, 11.1), 0.19, 0.175, tread)
        # broken catwalk with mid rail and double ladder
        for x, w, y in [(-3, 14.44, 9.65)]:
            box((x, y * s, 6.96), (w, 1.04, 0.16), tread, 0.03)
            y += 0.43
            for z in [7.57, 8.14]:
                rod((x - w / 2, y * s, z), (x + w / 2, y * s, z), 0.048, trim, 7)
            for j in range(ceil(w / 1.35) + 1):
                u = x - w / 2 + w * j / ceil(w / 1.35)
                rod((u, s * y, 7), (u, s * y, 8.14), 0.046, trim, 7)
        for x in [-7, 1.38]:
            for dx in [-0.43, 0.43]:
                rod((x + dx, s * 10, 1.81), (x + dx, s * 10, 7.45), 0.071, trim, 8)
            for j in range(16):
                rod((x - 0.45, s * 10, 1.95 + j * 0.345), (x + 0.45, s * 10, 1.95 + j * 0.345), 0.047, trim, 6)
            box((x, 8.7 * s, 4.21), (1.9, 2.2, 4.3), gun, 0.07)

        box((-2.6, s * 7.57, 4.71), (14.86, 3.52, 1.65), rib, 0.071)
        for i in range(4):
            rod(
                (-10.51, s * 9.38, 9.81 + i * 0.32),
                (5.11, s * 9.38, 9.81 + i * 0.32),
                0.122,
                trim if i % 2 else gun,
            )
    box((-2.6, 0, 10.89), (15.31, 3.88, 0.236), gap)
    for i in range(30):
        box((-10 + i * 0.5, 0, 11.15), (0.39, 3.83, 0.32), trim if i % 4 == 0 else tread)
    o = piece(g, "HARV_HULL_MID", (-2.75, 0, 6))
    key(o, "Buckle_Crack", lambda p: buckle(p, -1))
    for s, side in [(1, "L"), (-1, "R")]:
        g = Mesh()
        g.box((-2.62, 5.12 * s, 11.61), (13.54, 6.13, 3.72), och, 0.16, cut=1.37)
        g.box((-2.62, 5.12 * s, 13.5), (13.48, 6.17, 0.237), gun, 0.04, cut=1.37)
        for i in range(4):
            x = -7.48 + 3.25 * i
            g.box((x, 5.12 * s, 13.64), (3.08, 5.34, 0.138), rib if i == 2 else pale, 0.026, cut=0.74)
            for j in range(6):
                g.box(
                    (x, 5.12 * s + (j - 2.5) * 0.658, 13.74),
                    (2.52, 0.38, 0.123),
                    trim if j == 0 else gun,
                    0,
                    (0.23, 0, 0),
                )
            g.box((x, s * 8.25, 12.27), (0.24, 0.26, 2.32), trim, 0.03)
        piece(g, "HARV_HOPPER_" + side, (-2.62, s * 5.12, 11.7), o)
    return o


def plates(bow):
    for i in range(10):
        g = Mesh()
        s = 1 if i < 5 else -1
        x = 8.32 + (i % 5) * 3.11
        g.box((x, s * 10.04, 9.14), (2.986, 0.35, 3.844), [side, och, pale, rib, och][i % 5], 0.073, cut=0.16)
        for h in [7.64, 10.64]:
            g.box((x, s * 10.25, h), (2.61, 0.119, 0.112), trim)
            for d in [-1, 1]:
                g.rod((x + d * 1.19, s * 10.22, h), (x + d * 1.19, s * 10.396, h), 0.115, gun, 8)
        if i % 5 in (0, 3):
            g.box((x, s * 10.241, 9.19), (2.28, 0.104, 1.55), gun, 0.021)
            for j in range(7):
                g.box((x, s * 10.331, 8.59 + j * 0.2), (2.05, 0.133, 0.119), trim, 0, (0.54, 0, 0))
        else:
            for d in [-1, 1]:
                g.box((x + d * 0.89, s * 10.272, 9.19), (0.11, 0.14, 2.78), gun)
        piece(g, f"HARV_PLATE_{i + 1:02d}", (x, s * 10, 9.14), bow)


def hook(stern):
    # Two separate closed skins. Match the broken edge point for point.
    zigs = [0, 0.43, -0.24, 0.21, 0.11, -0.39, 0.18, -0.31, 0.38, -0.17, 0]
    for d in [-1, 1]:
        g = Mesh()
        last = None
        for i, k in enumerate(zigs):
            z = 6.94 + i * 0.411
            x = -25.36 + k + 0.042 * d
            e = -25.36 + 2.846 * d
            row = [g.pt((u, y, z)) for u, y in [(e, 9.94), (x, 9.94), (x, 10.31), (e, 10.31)]]
            if d > 0:
                row.reverse()
            if last:
                for j in range(4):
                    n = (j + 1) % 4
                    g.face([last[j], last[n], row[n], row[j]], edge if j == 1 else och)
            else:
                g.face(row[::-1], och)
            last = row
        g.face(last, trim)
        x = -25.36 + d * 1.687
        for j in range(2):
            u = x + (j - 0.5) * 1.41
            g.box((u, 10.36, 9.22), (0.224, 0.21, 3.23), gun, 0.028)
            for h in [7.94, 10.49]:
                g.rod((u, 10.44, h), (u, 10.55, h), 0.127, edge, 8)
        g.box((x, 10.624, 7.12), (2.098, 0.74, 0.263), trim, 0.053)
        g.box((x, 10.86, 7.485), (2.098, 0.25, 0.758), signal, 0.048)
        g.box((x, 10.84, 7.874), (2.095, 0.296, 0.079), edge)
        g.box((x, 10.498, 10.27), (2.16, 0.148, 0.36), signal)
        o = piece(g, "HARV_PLATE_RL_HOOK_" + ("A" if d < 0 else "B"), (x, 10.04, 10.83), stern)
        o["hook_seat_local_m"] = [0, 0.538, -3.484]
        o["release_frame"] = 865


def stern():
    g = body("STERN", -30, -11.14, 11)
    g.box((-29.02, 0, 8.61), (1.48, 17.83, 5.63), och, 0.102, cut=0.73)
    g.box((-11.98, 0, 8.66), (1.45, 16.51, 5.43), gun, 0.09)
    for s in [-1, 1]:
        for x, w in [(-25.21, 6.26), (-15.32, 5.26)]:
            g.box((x, 8.64 * s, 8.92), (w, 2.61, 5.06), och, 0.073, cut=0.39)
            g.box((x, 8.67 * s, 11.5), (w, 2.52, 0.16), tread, 0.03)
            for j in [-1, 0, 1]:
                g.box(
                    (x + j * w / 3, s * 8.63, 11.65),
                    (w / 3 - 0.08, 2.37, 0.19),
                    rib if j == 0 else pale,
                    0.033,
                    cut=0.26,
                )
                if x > -19 or s < 0:
                    g.box((x + j * w / 3, s * 9.99, 9.17), (w / 3 - 0.09, 0.36, 3.85), side if j else rib, 0.06)
        g.box((-29.79, s * 4.66, 8.89), (0.05, 6.92, 4.15), gap)
        for y in (0.87, 4.66, 8.42):
            g.box((-29.84, s * y, 8.7), (0.32, 0.46, 5.19), trim, 0.063)
            for z in [6.54, 10.58]:
                g.rod((-29.97, s * y, z), (-30, s * y, z), 0.162, gun, 6)
        for z in [6.62, 11.18]:
            g.box((-29.85, s * 4.66, z), (0.25, 7.17, 0.26), och, 0.032)
        for i in range(12):
            g.box((-29.83, s * 4.66, 7.1 + i * 0.32), (0.28, 6.6, 0.148), gun, 0, (0, 0.47, 0))
        g.box((-29.87, s * 7.49, 10.96), (0.19, 1.04, 0.26), lamp)
        # Discharge runners drop away from the centre. No solid geometry over the outlets.
        g.box((-20.48, s * 3.72, 8.5), (15.6, 7.56, 0.16), gun, 0, (-s * 0.171, 0, 0))
        g.box((-20.48, s * 9.08, 7.43), (3.36, 3.66, 0.18), trim, 0, (-s * 0.23, 0, 0))
        for x in [-22.12, -18.84]:
            g.box((x, s * 9.08, 7.94), (0.18, 3.66, 1.08), och, 0.033, (-s * 0.23, 0, 0))
        for x in [-14.58, -13.1]:
            g.rod((x, s * 8.41, 11.58), (x, s * 8.41, 13.33), 0.42, gun, 14)
            g.rod((x, s * 8.41, 13.29), (x, s * 8.41, 13.56), 0.53, trim, 16)
            g.rod((x, s * 8.41, 13.55), (x, s * 8.41, 13.58), 0.421, gap, 16)
        for i in range(11):
            x = -28.4 + i * 1.54
            g.rod((x, 7.37 * s, 11.26), (x, 7.37 * s, 12.45), 0.046, trim, 7)
        for z in [12, 12.45]:
            g.rod((-28.4, 7.37 * s, z), (-13, 7.37 * s, z), 0.054, trim, 7)
    o = piece(g, "HARV_HULL_STERN", (-11, 0, 6))
    hook(o)
    grate = Mesh()
    for j in range(40):
        x = -28.1 + 0.39 * j
        grate.box((x, 0, 11.28), (0.121, 14.66, 0.26), trim, 0.019)
        for y in [-6.99, 0, 6.99]:
            grate.box((x, y, 11.42), (0.14, 0.16, 0.04), gun)
    for y in [-7.16, 0, 7.16]:
        grate.box((-20.5, y, 11.09), (15.71, 0.29, 0.25), gun, 0.047)
    piece(grate, "HARV_DECK_GRATE_STERN", (-20.5, 0, 11.28), o)
    for s in [-1, 1]:
        for j, x in enumerate([-24.53, -16.61]):
            y = s * 3.63
            f = Mesh()
            for i in range(36):
                a = i * tau / 36
                f.box((x + 3.19 * cos(a), y + 3.19 * sin(a), 10.17), (0.28, 0.58, 0.48), trim, 0, (0, 0, a))
            for i in range(12):
                a = i * tau / 12
                f.box(
                    (x + 1.81 * cos(a), y + 1.81 * sin(a), 10.33),
                    (2.41, 0.52, 0.104),
                    pale,
                    0,
                    (0.37, 0, a + 0.19),
                )
            for z, r, m in [(10.33, 0.83, tread), (10.51, 0.62, signal), (10.61, 0.41, trim)]:
                f.rod((x, y, 9.97), (x, y, z), r, m, 24)
            piece(f, "HARV_FAN_" + ("L" if s > 0 else "R") + str(j), (x, y, 10.33), o)
    return o


def crane(stern, mid):
    root = V((-11.92, 0, 11.23))
    elbow = V((-7.96, 0, 13.52))
    end = V((4.37, 0, 12.43))

    def beam(name, p, q, parent, w):
        g = Mesh()
        for s in (-1, 1):
            d = Y * w * s
            g.bar(p + d, q + d, 0.244, 0.47, signal, 0.036)
            g.bar(p + d - Z * 0.32, q + d - Z * 0.32, 0.21, 0.15, gun)
            for i in range(8):
                a = p.lerp(q, i / 8) + d
                b = p.lerp(q, (i + 1) / 8) - d
                g.bar(a, b, 0.12, 0.14, trim)
        for a in (p, q):
            g.rod(a - Y * (w + 0.245), a + Y * (w + 0.245), 0.374, gun, 18)
            g.rod(a - Y * (w + 0.293), a + Y * (w + 0.293), 0.204, trim, 14)
        return piece(g, name, p, parent)

    base = beam("HARV_CRANE_BASE", root, elbow, stern, 0.81)
    beam("HARV_CRANE_BOOM", elbow, end, base, 0.49)
    for s in [-1, 1]:
        a = V((-12.3, 3.8 * s, 11.48))
        b = elbow + s * Y * 1.05
        g = Mesh()
        m = a.lerp(b, 0.52) + Z * 0.12
        g.rod(a, m, 0.169, gun, 14)
        g.rod(m, b, 0.109, edge, 14)
        g.rod(m - Y * 0.219, m + Y * 0.219, 0.196, signal, 14)
        o = piece(g, "HARV_STRUT_" + ("L" if s > 0 else "R"), a, stern)
        key(
            o,
            "Over_Center",
            lambda p: p - Z * (1.41 * max(0, 1 - abs((p - m).dot((b - a).normalized())) / 2.15)),
        )
    for j, id in enumerate("ABC"):
        for k, (p, parent) in enumerate(
            [((-11.56, 9.15, 7.67 + j * 0.73), stern), ((-8.32, 9.04, 7.13 + j * 0.71), mid)]
        ):
            obj(f"HARV_HOSE_{id}{k}", None, V(p) - parent.location, H, parent)


bow_part = bow()
plates(bow_part)
crane(stern(), mid())


port = mat("Port | signal", (1, 0.034, 0.009), 0, 0.26, light=6)


def thopter():
    body = obj("THOPTER_BODY", bpy.data.meshes.new("socket frame"), zero, O)
    g = Mesh()
    g.box((3.11, 0, 0.13), (0.11, 2.55, 2.12), black, 0.022)
    g.rod((1.4, 0, 1.23), (1.4, 0, 1.4), 0.107, flash, 12)
    box = g.box
    rod = g.rod

    def frame(x, w, z, h):
        return [
            V((x, w * y, z + h * a))
            for y, a in (
                (1, 0.13),
                (0.83, 0.61),
                (0.48, 1),
                (-0.48, 1),
                (-0.83, 0.61),
                (-1, 0.13),
                (-0.79, -0.58),
                (-0.44, -1),
                (0.44, -1),
                (0.79, -0.58),
            )
        ]

    frames = [
        (-8, 0.32, 0.67, 0.196),
        (-6.2, 0.54, 0.52, 0.34),
        (-3.82, 0.68, 0.28, 0.51),
        (-1.7, 1.24, 0.12, 0.92),
        (1.41, 1.63, 0, 1.27),
        (3.19, 1.75, 0, 1.44),
        (4.58, 1.66, -0.06, 1.47),
        (6.3, 1.33, -0.25, 1.07),
        (7.68, 0.79, -0.56, 0.56),
        (8, 0.52, -0.61, 0.33),
    ]
    rings = [frame(*f) for f in frames]
    for i, (a, b) in enumerate(zip(rings, rings[1:])):
        l = [g.pt(p) for p in a]
        r = [g.pt(p) for p in b]
        for j in range(len(a)):
            k = (j + 1) % len(a)
            window = i in (5, 6, 7) and j < 5
            g.face([l[j], l[k], r[k], r[j]], glass if window else (black if j in (6, 7, 8) else cer))
            if window:
                rod(a[j], b[j], 0.055 if j not in [0, 5] else 0.096, alu, 8)
                rod(a[j], a[k], 0.053, cer, 8)
                rod(b[j], b[k], 0.052, cer, 8)
            if j == 5 and window:
                rod(a[j], b[j], 0.095, alu, 8)
        if i == 0:
            g.face(l[::-1], cer)
        if i == len(rings) - 2:
            g.face(r, cer)
    for a in rings[3:5]:
        for j in range(10):
            rod(a[j], a[(j + 1) % 10], 0.067, alu, 7)
    box((5.12, 0, -0.79), (4.45, 1.83, 0.42), black, 0.04, cut=0.56)
    for s in [-1, 1]:
        for x in (4, 5.47):
            box((x, 0.55 * s, -0.36), (0.79, 0.68, 0.23), black, 0.04)
            box((x - 0.33, 0.55 * s, 0.15), (0.19, 0.7, 1.11), gap, 0.045, (0, -0.195, 0))
            box((x - 0.41, 0.55 * s, 0.69), (0.25, 0.46, 0.32), black, 0.03)
        # swept cheek plates, seams and different intake banks
        for j in [5, 6, 7]:
            a, b = rings[j : j + 2]
            k = 9 if s > 0 else 5
            p = [a[k], a[(k + 1) % 10], b[(k + 1) % 10], b[k]]
            mid = sum(p, V()) * 0.25
            g.loft(
                [
                    [mid + (v - mid) * f + V((0, s * w, 0)) for v in p]
                    for w, f in ((0.01, 0.99), (0.104, 0.91), (0.111, 0.88))
                ],
                alu if j != 6 else cer,
            )
        x = 2.61 + 0.328 * s
        y = s * 1.59
        g.loft(
            [
                [p + Y * y for p in frame(x + dx, w, z, h)]
                for dx, w, z, h in [
                    (-3.7, 0.23, -0.04, 0.22),
                    (-1.1, 0.53, -0.06, 0.715),
                    (0.23, 0.51, -0.06, 0.625),
                    (0.55, 0.427, -0.06, 0.55),
                ]
            ],
            cer,
        )
        g.loft(
            [
                [p + Y * y for p in frame(x + dx, w, -0.04, h)]
                for dx, w, h in [(0.53, 0.42, 0.549), (0.59, 0.345, 0.455)]
            ],
            gap,
        )
        for j in range(5 if s > 0 else 3):
            box((x + 0.601, y, -0.349 + j * (0.153 if s > 0 else 0.299)), (0.073, 0.58, 0.047), alu)
        for j in range(6):
            box((x - 0.41 * j, y + s * 0.49, -0.068), (0.204, 0.087, 0.62), black, 0, (0, 0.38, 0))
        rod((-4.6, 0.5 * s, 0.42), (1.69, 1.34 * s, 1.03), 0.137, alu, 12, 0.286)
        rod((-3.15, 0.74 * s, 0.46), (-1.08, 1.07 * s, 0.72), 0.29, cer, 12, 0.42)
        for j in range(8 if s == 1 else 0):
            box((-3.51 - 0.4 * j, 0, 0.823), (0.236, 0.86, 0.132), alu, 0, (0, -0.038, 0))
        # cant fins
        for angle, size in [(0.26, 1.91), (1.086, 1.26)]:
            R = rot((s * angle, 0, 0))
            g.loft(
                [
                    [
                        V((-5.72, s * 0.41, 0.624)) + R @ V((u + dx, w * s, h))
                        for u, h in [(-c, -t), (c, -t), (c * 0.83, t), (-c, t)]
                    ]
                    for dx, w, c, t in [
                        (0, 0, 1.29, 0.133),
                        (-0.71, size * 0.75, 0.87, 0.081),
                        (-1.26, size, 0.521, 0.052),
                    ]
                ],
                alu if angle < 1 else cer,
            )
        # retracting landing gears and optics
        for x, y, z in [(5.72, 0.72, -1.02), (0.08, 1.16, -0.84)]:
            rod((x, y * s, z), (x + 0.399, y * s, z - 0.57), 0.118, alu)

            g.bar((x + 0.39, (y - 0.055) * s, z - 0.55), (x + 0.39, 1.33 * s, -1.86), 0.134, 0.126, alu)
        g.bar((-0.41, 1.33 * s, -1.86), (6.47, 1.33 * s, -1.86), 0.17, 0.158, carbon, 0.026)
        g.bar((6.47, 1.33 * s, -1.86), (6.96, 1.33 * s, -1.56), 0.17, 0.158, alu, 0.026)
        g.rod((-6.94, s * 2.24, 1.14), (-7.16, s * 2.24, 1.14), 0.075, port if s > 0 else nav, 12)
        box((7.34, 0.55 * s, -0.892), (0.79, 0.47, 0.422), cer, 0.049, cut=0.16)
        rod((7.68, 0.55 * s, -0.916), (7.8, 0.55 * s, -0.916), 0.136, glass, 16)
        rod((7.79, 0.55 * s, -0.916), (7.82, 0.55 * s, -0.916), 0.047, lamp, 10)
        for j in range(4):
            label = ("L" if s > 0 else "R") + str(j + 1)
            x = 2.87 - 1.45 * j
            y = 2.89 * s
            z = 1.43 - 0.558 * j
            a = V((x, y, z))
            fixed = Mesh()
            for h in [-0.16, 0.16]:
                fixed.bar((x, 0.67 * s, z * 0.36 + h), a + Z * h - Y * 0.36 * s, 0.5, 0.136, alu, 0.022)
                fixed.rod(a + Z * (h - 0.08) - Y * 0.37 * s, a + Z * (h + 0.08) - Y * 0.37 * s, 0.186, cer, 16)
            fixed.rod(a - Y * 0.52 * s, a, 0.107, trim, 12)
            piece(fixed, "Socket_" + label, a, body, O)
            sweep = obj("Yoke_Sweep_" + label, None, a, O, body)
            sweep["side_sign"] = s
            sweep["hover_deg"] = s * [-18, -6, 6, 18][j]
            sweep["fold_deg"] = 75 * s
            sweep.rotation_euler.z = radians(sweep["hover_deg"])
            stroke = obj("Yoke_Stroke_" + label, None, zero, O, sweep)
            # span along local Y. Animate local X and Y for flap and feather.
            b = Mesh()
            length = [11.91, 13.39, 13.23, 11.74][j]

            def spar(t, u=0, h=0):
                w = (0.167 + 0.37 * min(t * 4, 1) - 0.305 * t**2) * (1 - 0.66 * max(0, (t - 0.91) / 0.09))
                return V((u * w - 0.27 * t**2, length * t * s, 0.083 * sin(t * pi) + h * (1 - 0.75 * t)))

            b.loft(
                [
                    [
                        spar(t, u, h)
                        for u, h in [
                            (-1, -0.038),
                            (0.71, -0.082),
                            (1, -0.024),
                            (1, 0.031),
                            (0.63, 0.103),
                            (-0.62, 0.064),
                            (-1, 0.028),
                        ]
                    ]
                    for t in [0.034, 0.134, 0.252, 0.55, 0.81, 0.95, 1]
                ],
                carbon,
            )
            for i in [-0.85, 0.52, 0.99]:
                for a0, a1 in zip([0, 0.138, 0.254, 0.552, 0.81, 0.953], [0.138, 0.254, 0.552, 0.81, 0.953, 1]):
                    b.rod(
                        spar(a0, i, 0.042),
                        spar(a1, i, 0.042),
                        (0.075 if i > 0.9 else 0.043) * (1 - 0.721 * a0),
                        alu if i > 0.9 else black,
                        7,
                    )
            for i in range(1, 25):
                t = 0.055 + i * 0.0378
                b.bar(spar(t, 0.86, 0.097), spar(t + 0.023, -0.89, 0.069), 0.052, 0.026, alu if i % 4 else trim)
            b.rod(zero, spar(0.173), 0.189, cer, 12, 0.132)
            for t in [0.151, 0.164, 0.868]:
                b.bar(spar(t, 0.91, 0.109), spar(t + 0.023, -0.89, 0.062), 0.085, 0.031, trim)
            for t in [0.021, 0.098, 0.137]:
                b.rod(spar(t), spar(t + 0.009), 0.21, trim, 12)

            wing = b.put("Wing_" + label, O, zero, stroke)
            wing["span_m"] = length
            wing["phase_deg"] = 70 * j
            wing["flutter_hz"] = 8.7
            wing["flap_sign"] = s
            wing.cycles.motion_steps = 3
    body.data = g.data("Armored glasshouse")


thopter()


def tris(d):
    return sum(len(p.vertices) - 2 for p in d.polygons)


# All reusable segment variants have a local origin on the spine.
def ring(j):
    g = Mesh()
    N = 180
    phase = U(0, tau)
    freq = rand.choice([18, 20, 30])
    shift = rand.randrange(10)
    chips = [U(0.01, 0.59) if U(0, 1) < 0.18 else U(0.01, 0.11) for _ in range(N)]
    heights = [U(-0.14, 0.14) for _ in range(freq)]
    rr = [U(-0.32, 0.2) for _ in range(freq)]
    profile = [
        (-1.35, 28.18, hide),
        (-1.22, 28.56, hide),
        (-1.09, 29.25, shell),
        (-0.97, 29.61, shell),
        (-0.78, 29.74, shell),
        (-0.66, 29.55, hide),
        (-0.56, 29.69, shell),
        (-0.23, 29.63, shell),
        (-0.08, 29.43, shell),
        (0.06, 29.54, shell),
        (0.44, 29.44, shell),
        (0.55, 29.21, hide),
        (0.65, 29.28, shell),
        (0.84, 29.24, shell),
        (0.98, 29.12, bone),
        (1.15, 28.73, shell),
        (1.35, 28.18, hide),
    ]
    last = None
    for k, (z, r, m) in enumerate(profile):
        row = []
        for i in range(N):
            a = tau * i / N
            u = (i + shift) * freq / N
            crack = abs(u - round(u)) < 0.025
            b = floor(u) % freq
            h = z + (0.17 * sin(9 * a + phase) + 0.086 * sin(21 * a) + heights[b] + chips[i] * 0.54) * sin(
                pi * (z + 1.35) / 2.7
            )
            radius = (
                r
                + 0.124 * sin(7 * a + phase)
                + 0.09 * sin(17 * a + phase)
                + 0.07 * sin(43 * a)
                + rr[b]
                - 0.76 * chips[i]
                - (0.36 if crack else 0)
                + U(-0.108, 0.108)
            )
            row.append(g.pt(circle(a) * min(30, radius) + Z * h))
        if last:
            g.bridge(last, row, m, True)
        last = row
    return g.data("WORM_RING_%02d" % (j + 1))


variants = [ring(j) for j in range(12)]
for j in range(12):
    o = obj(
        "WORM_RING_%02d" % (j + 1),
        variants[j % 12],
        (0, 0, -7.6 - j * 2.2),
        B,
    )
    o.rotation_euler.z = 0.287 * j
    o["pitch_m"] = 2.2
    o["variant"] = 1 + j % 12
# Reduced distant skirts carry the silhouette to the far end of the liner.
for j in range(12, 34):
    g = Mesh()
    last = None
    for z, r, m in [
        (-1.37, 28.54, hide),
        (-0.89, 29.61, shell),
        (-0.62, 29.34, hide),
        (-0.33, 29.53, shell),
        (0.66, 29.27, shell),
        (0.96, 29.09, bone),
        (1.38, 28.4, hide),
    ]:
        row = [
            g.pt(circle(tau * i / 72) * (r + U(-0.24, 0.24)) + Z * (z + 0.09 * sin(i * 0.82)))
            for i in range(72)
        ]
        if last:
            g.bridge(last, row, m, True)
        last = row
    skirt = g.put(f"Skirt_{j + 1:03d}", B, (0, 0, -7.6 - j * 2.2))
    skirt.rotation_euler.z = 0.287 * j
# hollow liner with folded, ridged pharynx
g = Mesh()


def surface(g, path, N, fun, closed=True):
    last = None
    for j, (z, r, m) in enumerate(path):
        a = [g.pt(fun(tau * i / N, z, r, j, i)) for i in range(N)]
        if last:
            g.bridge(last, a, m, True, closed)
        last = a


path = [(-82, 28.75, hide), (-7, 28.75, hide), (-7, 27.1, hide)]
for j in range(23):
    z = -9 - j * 3.15 + 0.41 * sin(j * 3.74) + 0.27 * cos(j * 0.97)
    r = 26.65 - min(3.13, j * 0.29)
    path.extend(
        [(z, r + 0.29, deep), (z - 0.45, r - 0.48, deep), (z - 1.4, r - 0.57, deep), (z - 2.25, r + 0.26, deep)]
    )
path.extend([(-82, 25, deep), (-82, 28.76, hide)])


def tube(a, z, r, j, i):
    return circle(a) * (
        r + 0.187 * sin(47 * a + sin(z * 0.28)) + 0.159 * sin(22 * a + z * 0.4) + 0.099 * sin(7 * a + z * 0.36)
    ) + Z * (
        z + 1.02 * sin(a * 7 + z * 0.24) + 0.271 * sin(35 * a + 0.41 * z) + 0.87 * cos(3.2 * z * 0.05 + 4 * a)
    )


surface(g, path, 128, tube)
g.put("WORM_HIDE • hollow 82m liner", B)
# Annular light, never cap the axis
g = Mesh()
surface(
    g,
    [(-61, 23.99, deep), (-62, 22.42, deep), (-62.4, 22.9, deep), (-64.7, 23.01, ember), (-65.3, 24, deep)],
    144,
    lambda a, z, r, j, i: circle(a) * (r + 0.121 * sin(11 * a)) + Z * (z + 0.83 * sin(6 * a)),
)
g.put("WORM_THROAT_EMBER", B)


# S13. Faceted hooked crowns with a polycapsule envelope. Hero roots use metric local space.
contact = col("WORM_TEETH_CONTACT_HERO", A)


def contact_tooth(i, length):
    prev = None
    g = Mesh()
    for k in range(17):
        t = k / 16
        r = (0.221 + 0.034 * sin(6 * t)) * (1 - t) ** 0.87 + 0.002
        p = V((length * t, 0.04 * sin(4 * t + i), -0.81 * sin(t * pi) + 0.19 * t))
        row = [g.pt(p + V((0, r * cos(tau * n / 10), 1.11 * r * sin(tau * n / 10)))) for n in range(10)]
        if k:
            g.bridge(prev, row, ivory)
        else:
            g.face(row[::-1], ivory)
        prev = row
    g.face(row, ivory)
    return g.data(f"Contact | {i}")


# 12 masters + individual transforms. Local X inward, Z axial. No scaled mesh copies.
def tooth_profile(j):
    prev = None
    g = Mesh()
    bend = U(-0.095, 0.095)
    tilt = U(-0.29, 0.32)
    for k, t in enumerate([0, 0.11, 0.34, 0.62, 0.865, 1]):
        a = sin(t * pi)
        p = V((t, bend * a, tilt * t - 0.135 * a))
        radius = [0.055, 0.06, 0.041, 0.026, 0.011, 0.00065][k]
        cur = [g.pt(p + V((0, radius * cos(tau * i / 5), radius * 0.84 * sin(tau * i / 5)))) for i in range(5)]
        if k:
            g.bridge(prev, cur, ivory, True)
        else:
            g.face(cur[::-1], ivory)
        prev = cur
    g.face(prev, ivory)
    return g.data("Ivory • %02d" % (j + 1))


profiles = [tooth_profile(j) for j in range(12)]


# Circumferential samples share endpoints where one lip becomes a pleated commissure.
def crest(t, j, a):
    h = max(0, sin(pi * t)) ** 0.62
    return (
        -1.95 + ([13.91, 10.15, 11.47][j] * (1 + 0.24 * (t - 0.5)) * h) + 0.29 * sin(9 * a) + 0.12 * sin(27 * a)
    )


for j, (start, count) in enumerate([(0, 88), (88, 71), (159, 81)]):
    # crown faces +Y, each pivot is at the base of the corresponding sector
    mid = (start + count / 2) * tau / 240 + 0.36
    origin = circle(mid) * 27 - Z * 7.2
    pivot = obj("JAW_LOBE_%d" % j, None, origin, A)
    pivot["hinge_axis"] = list((-sin(mid), cos(mid), 0))
    if j == 0:
        bank = obj("WORM_TEETH_CONTACT_HERO", None, zero, contact, pivot)
    g = Mesh()
    N = count
    # path traverses the outside of the lip then folds into the gingiva and down the throat
    path = [(0, 28.31, hide), (0.07, 29.24, shell)]
    for k in range(7):
        w = 0.08 + 0.109 * k
        path.extend(
            [
                (w, 29.41, shell),
                (w + 0.02, 29.69, shell),
                (w + 0.067, 29.48, shell),
                (w + 0.082, 29.14, shell),
                (w + 0.095, 29.03, hide),
            ]
        )
    path.extend(
        [
            (0.86, 29.35, shell),
            (0.935, 29.22, shell),
            (0.988, 28.81, bone),
            (1, 28.37, bone),
            (1.001, 27.94, bone),
            (1.002, 27.38, shell),
            (1.005, 26.91, shell),
            (1.008, 26.66, hide),
            (1.011, 26.47, flesh),
            (1.013, 26.14, flesh),
        ]
    )
    for q in range(6):
        for dz, r, m in [
            (0, 25.99, flesh),
            (0.26, 25.81, flesh),
            (0.61, 25.83, flesh),
            (0.98, 26.22, hide),
            (1.41, 26.43, deep),
        ]:
            path.append((2 + q * 1.88 + dz, r, m if q < 3 else deep))
    path.extend(
        [
            (14, 26.56, deep),
            (15, 26.37, deep),
            (16, 26.05, deep),
            (17, 26.12, deep),
            (18, 26.91, deep),
            (19, 27.61, deep),
        ]
    )
    chips = [U(0.17, 0.421) if U(0, 1) < 0.22 else U(0.01, 0.136) for _ in range(N + 1)]
    last = None
    for k, (u, r, m) in enumerate(path):
        row = []
        for i in range(N + 1):
            t = i / N
            a = 0.36 + tau * (start + t * count) / 240
            h = crest(t, j, a)
            dist = min(i, N - i)
            fold = max(0, 1 - dist / 13)
            grooved = 0.32 if i % 13 == 0 or (i + 5) % 31 == 0 else 0
            if u <= 1:
                z = -8.76 + (h + 8.76) * u
                rr = r + sin(a * 11) * 0.15 + 0.17 * sin(a * 3 + 1.1) - chips[i] - grooved
            else:
                z = h - (u - 1) * 100 if u < 2 else h - 1.38 - (u - 2) * (1 - 0.37 * max(0, (u - 9) / 10))
                if u >= 14:
                    z -= (u - 14) * (0.21 * h + 1.95)
                rr = r + 0.1 * sin(79 * a + k * 0.27) + 0.071 * cos(137 * a) - chips[i] * 0.21
            rr += U(-0.094, 0.094) + fold * (0.32 * sin(a * 93) - 0.19)
            z += 0.081 * sin(a * 33 + u) + U(-0.117, 0.117) + fold * 0.3 * sin(a * 71)
            row.append(g.pt(circle(a) * min(rr, 30) + Z * z - origin))
        if last:
            for i in range(N):
                mat0 = (hide if u < 1.01 else deep) if min(i, N - i) < 6 else m
                g.face((last[i], last[i + 1], row[i + 1], row[i]), mat0, True)
        last = row
    g.put("Jaw_%d • keratin crown" % (j + 1), A, zero, pivot)
    # Sockets, rooted directly into the folded lip
    sockets = Mesh()
    for q in range(6):
        for i in range(count):
            t = (i + 0.23 + 0.49 * (q % 2) + U(-0.14, 0.14)) / count
            a = 0.36 + tau * (start + t * count) / 240
            h = crest(t, j, a) - 1.774 - q * 1.88 + U(-0.2, 0.2)
            p = circle(a) * 26.01 + h * Z
            length = 4 if i % 17 == 0 and q == 0 else U(max(1.2, 2.96 - 0.42 * q), 4 - 0.094 * q)
            if i == 0 and q == 5:
                length = 1.2
            if j == 0 and q == 0 and 37 <= i < 51:
                length = 3.985 - 0.07 * abs(i - 44) / 7
                o = obj(f"CONTACT_FANG_{i - 36:02d}", contact_tooth(i, length), p - origin, contact, bank)
                o["contact_frame"] = 865
            else:
                o = obj(
                    f"Baleen_{j + 1}_{q + 1}_{i + 1:03d}", profiles[rand.randrange(12)], p - origin, A, pivot
                )
                o.scale = (length, U(3.2, 5.1), U(3.21, 5.8))
            o["row"] = q
            o.rotation_euler.z = pi + a
            if q < 3:
                sockets.rod(
                    p + circle(a) * 0.32 - origin,
                    p - circle(a) * 0.342 - origin,
                    U(0.31, 0.4),
                    flesh,
                    7,
                    U(0.19, 0.287),
                )
    sockets.put("Jaw_%d • sockets" % (j + 1), A, zero, pivot)
    # dark radial folds bridge the valleys, with extra overlap behind the lip
    membrane = Mesh()
    for l in range(13):
        row = []
        for k in range(17):
            a = 0.36 + tau * (start + (k - 8) * 0.32) / 240
            r = 26.38 + 2.35 * l / 12 + 0.3 * sin(k * 2.58)
            z = -2.12 + 0.12 * abs(k - 8) - 0.12 * abs(l - 6) + 0.19 * sin(k * 2.58)
            row.append(membrane.pt(circle(a) * r + Z * z - origin))
        if l:
            membrane.bridge(prev, row, hide, True, False, True)
        prev = row
    membrane.put("Pleated commissure %d" % j, A, zero, pivot)


def coordinates(c):
    bpy.context.view_layer.update()
    for o in c.all_objects:
        if o.type != "MESH":
            continue
        p = np.empty(len(o.data.vertices) * 3, "f")
        o.data.vertices.foreach_get("co", p)
        yield o, p.reshape(-1, 3) @ np.array(o.matrix_world.to_3x3()).T + np.array(o.matrix_world.translation)


def bounds(c):
    pts = np.vstack([p for o, p in coordinates(c)])
    return np.stack([pts.min(0), pts.max(0)])


# Put the static aircraft at the midpoint of its extents, preserving the identity root.
bpy.context.view_layer.update()
body = bpy.data.objects["THOPTER_BODY"]
offset = V((0, 0, -bounds(O)[:, 2].mean()))
body.data.transform(M.Translation(offset))
for o in body.children:
    o.location += offset

names = [c.name for c in (H, O, W, A, B, contact)]
assert mode in ("check", "sheet", "final", "verify")
if mode in ("check", "final"):
    for c in [O, W]:
        s = bpy.data.scenes.new(c.name)
        s.collection.children.link(c)
        S.collection.children.unlink(c)
    S.name = H.name
    for c in (H, O, W):
        c.asset_mark()
        c.asset_data.description = {
            H: "60 m. +X. Four track loops and three breaking hulls.",
            O: "16 m. +X. Local Z sweep, Y stroke plane, X flap and Y feather.",
            W: "60 m. +Z. Three hinged mandibles and fourteen curved contact teeth.",
        }[c]
    bpy.data.orphans_purge(do_recursive=True)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True)
bpy.ops.wm.open_mainfile(filepath=str(blend))
S = bpy.context.scene
H, O, W, A, B, contact = [bpy.data.collections[n] for n in names]
for c in (O, W):
    S.collection.children.link(c)
bpy.context.view_layer.update()
objects = bpy.data.objects
files = [i for i in bpy.data.images if i.source == "FILE"]
assert not bpy.data.libraries and len(files) == 16 and all(i.packed_file and i.size[0] > 0 for i in files)
images = {i.name.split(".")[0].replace("_gl", "").replace("_2k", ""): i for i in files}


def plain(v):
    if hasattr(v, "to_dict"):
        return v.to_dict()
    if hasattr(v, "to_list"):
        return v.to_list()
    return v


def boxinfo(p):
    return np.stack([p.min(0), p.max(0)])


def describe(c, limit):
    points = dict(coordinates(c))
    bbox = boxinfo(np.vstack(list(points.values())))
    count = sum(tris(o.data) for o in points)
    print("QA", c.name, bbox.tolist(), count, flush=True)
    assert count <= limit
    rows = {}
    for o in c.all_objects:
        p = o.matrix_world.translation
        b = boxinfo(points[o]) if o in points else np.array([p, p])
        info = dict(
            parent=o.parent.name if o.parent else None,
            collection=o.users_collection[0].name,
            pivot_m=list(p),
            local_pivot_m=list(o.location),
            dimensions_m=list(b[1] - b[0]),
            bbox_m=b.tolist(),
            matrix_world=np.array(o.matrix_world).tolist(),
            type=o.type,
            metadata={k: plain(v) for k, v in o.items() if k not in ("_RNA_UI", "cycles")},
        )
        if o in points:
            info.update(
                triangles=tris(o.data),
                mesh=o.data.name,
                shape_keys=list(o.data.shape_keys.key_blocks.keys()) if o.data.shape_keys else [],
            )
        rows[o.name] = info
    return dict(
        bounds_m=bbox.tolist(),
        dimensions_m=list(bbox[1] - bbox[0]),
        triangles=count,
        unique_triangles=sum(tris(d) for d in set(o.data for o in points)),
        objects=rows,
    )


info = {c.name: describe(c, n) for c, n in [(H, 140000), (O, 30000), (W, 260000)]}
assert np.allclose(info[H.name]["bounds_m"], [[-30, -11, 0], [30, 11, 14]], atol=1e-5)
assert np.allclose(np.mean(info[O.name]["bounds_m"], axis=0), 0, atol=0.001)
assert abs(info[O.name]["dimensions_m"][0] - 16) < 1e-4
assert len(objects) == sum(len(c.all_objects) for c in (H, O, W))


def chain(*labels):
    for a, b in zip(labels, labels[1:]):
        assert objects[a].parent == objects[b], (a, b)


def rig_checks():
    for part in ("FL", "FR", "RL", "RR"):
        group = "HARV_TRACK_SHOES_" + part
        mount = "HARV_BOGIE_" + part
        chain(group, mount)
        chain("HARV_FENDER_" + part, mount)
        assert len(objects[group].children) == N_LINKS
        for i in range(N_LINKS):
            name = f"HARV_LINK_{part}_{i:02d}"
            chain(name, group)
            p, a = belt(i * PITCH)
            assert (objects[name].location - p).length < 1.0e-4 and abs(
                objects[name].rotation_euler.y - a
            ) < 1.0e-5
        assert abs(objects[mount].location.z - 4.364) < 1e-5
    chain("HARV_PIN_FL_HERO", "HARV_LINK_FL_27")
    chain("HARV_CRANE_BOOM", "HARV_CRANE_BASE", "HARV_HULL_STERN")
    chain("HARV_DECK_GRATE_STERN", "HARV_HULL_STERN")
    for side in "LR":
        chain("HARV_STRUT_" + side, "HARV_HULL_STERN")
        chain("HARV_HOPPER_" + side, "HARV_HULL_MID")
    for label in "ABC":
        for k, part in enumerate(["STERN", "MID"]):
            chain("HARV_HOSE_" + label + str(k), "HARV_HULL_" + part)
    for i in range(10):
        chain(f"HARV_PLATE_{i + 1:02d}", "HARV_HULL_BOW")
    for label in "AB":
        chain("HARV_PLATE_RL_HOOK_" + label, "HARV_HULL_STERN")
    for part in ("BOW", "MID"):
        d = objects["HARV_HULL_" + part].data
        assert len(d.shape_keys.key_blocks["Buckle_Crack"].data) == len(d.vertices)
    for i in range(12):
        assert abs(objects[f"WORM_RING_{i + 1:02d}"].location.z + 7.6 + 2.2 * i) < 1e-5
    for j in range(3):
        assert len(objects[f"JAW_LOBE_{j}"]["hinge_axis"]) == 3
    assert sum("row" in o for o in A.all_objects) == 1440
    assert len(contact.objects) == 15
    chain("WORM_TEETH_CONTACT_HERO", "JAW_LOBE_0")


def grate_test():
    # Cast across every slot on both sides, then along both complete exit runs.
    dg = bpy.context.evaluated_depsgraph_get()

    def trace(p, d, length):
        return S.ray_cast(dg, V(p), V(d).normalized(), distance=length)

    for s in (-1, 1):
        for i in range(39):
            x = -28.1 + 0.39 * i
            assert trace((x, s * 1.38, 11.81), -Z, 1)[0]
            assert not trace((x + 0.195, s * 1.38, 11.81), -Z, 1.04)[0]
        for x in (-21.275, -20.495, -19.715):
            x = -28.1 + 0.39 * round((x + 28.1 - 0.195) / 0.39) + 0.195
            hit, p, _, _, o, _ = trace((x, s * 1.58, 11.85), -Z, 4)
            assert hit and o.name == "HARV_HULL_STERN" and p.z < 9.3, (x, p, o)
            hit, p, _, _, o, _ = trace((x, s * 1.58, 9.46), (0, s, -0.169), 10.25)
            assert not hit, (x, p, o)
    return dict(
        status="PASS",
        slots=39,
        bar_centers_x_m=[-28.1 + 0.39 * i for i in range(40)],
        width_m=0.121,
        gap_m=0.269,
        y_range_m=[-7.33, 7.33],
        z_range_m=[11.15, 11.41],
        exits_m=[[-20.48, s * 10.86, 7.1] for s in (-1, 1)],
        exit_clear_width_m=3.10,
    )


def fold_test():
    from itertools import combinations

    body = objects["THOPTER_BODY"]
    yokes = [o for o in O.objects if o.name.startswith("Yoke_Sweep_")]
    assert len(yokes) == 8
    result = {}
    for angle in (68, 75, 80):
        for y in yokes:
            y.rotation_euler.z = radians(y["side_sign"] * angle)
        boxes = {}
        tips = {}
        for o, p in coordinates(O):
            if o == body or o.name.startswith("Wing_"):
                boxes[o.name] = boxinfo(p)
            if o == body or not o.name.startswith("Wing_"):
                continue
            label = o.name[5:]
            chain(o.name, "Yoke_Stroke_" + label, "Yoke_Sweep_" + label, "THOPTER_BODY")
            assert o.location.length + o.parent.location.length < 1e-6
            assert (
                o.matrix_world.translation - objects["Socket_" + label].matrix_world.translation
            ).length < 1e-5
            tip = o.matrix_world @ V((-0.27, o["flap_sign"] * o["span_m"], 0))
            delta = tip - o.matrix_world.translation
            assert delta.x < -0.91 * o["span_m"]
            tips[label] = list(tip)
        gaps = {}
        for a, b in combinations(boxes, 2):
            x, y = boxes[a], boxes[b]
            gap = max(np.maximum(x[0] - y[1], y[0] - x[1]))
            assert gap > 0, (a, b, gap)
            gaps[a + "/" + b] = gap
        result[angle] = dict(min_separation_m=min(gaps.values()), pairs=len(gaps), tips_m=tips)
    for y in yokes:
        y.rotation_euler.z = radians(y["hover_deg"])
    bpy.context.view_layer.update()
    return result


def stroke_test():
    # Sample a braking stroke, cruise, hover and a rear-first staggered sweep.
    from mathutils.bvhtree import BVHTree

    wings = [o for o in O.objects if o.name.startswith("Wing_")]

    def bvh(o):
        m = o.matrix_world
        return BVHTree.FromPolygons(
            [m @ v.co for v in o.data.vertices], [p.vertices[:] for p in o.data.polygons]
        )

    fixed = {o.name: bvh(o) for o in O.objects if o.type == "MESH" and o not in wings}
    cases = 0
    for tilt in [-18, 0, 12, None]:
        for step in range(32):
            t = step / 32
            for o in wings:
                s = o["flap_sign"]
                stroke = o.parent
                y = stroke.parent
                if tilt is None:
                    q = min(1, max(0, (t * 13 - (4 - int(o.name[-1]))) / 9))
                    y.rotation_euler.z = radians(
                        y["hover_deg"] + (75 * s - y["hover_deg"]) * q * q * (3 - 2 * q)
                    )
                    stroke.rotation_euler.y = 0
                    o.rotation_euler = (0, 0, 0)
                else:
                    u = t * tau + radians(o["phase_deg"])
                    stroke.rotation_euler.y = radians(tilt)
                    flap = 19 * sin(u) + sin(2.4 * u)
                    twist = 10 * sin(u - 0.34) + s * 5 + 3 * sin(2.4 * u)
                    o.rotation_euler = (s * radians(flap), radians(twist), 0)
            bpy.context.view_layer.update()
            previous = fixed.copy()
            for o in wings:
                mesh = bvh(o)
                for name, other in previous.items():
                    if name != "Socket_" + o.name[-2:]:
                        assert not mesh.overlap(other), (tilt, step, o.name, name)
                previous[o.name] = mesh
            cases += 1
    for o in wings:
        y = o.parent.parent
        y.rotation_euler.z = radians(y["hover_deg"])
    bpy.context.view_layer.update()
    return dict(
        sampled_poses=cases,
        status="PASS",
        scenario="32 phases per tilt (-18, 0, 12 deg), +/-19 deg main, +/-1 deg harmonic and differential feather. 32 rear-first fold poses with flap and tilt neutral. BVH surface overlaps against other wings, fuselage and other sockets.",
    )


def bore_test():
    # Include triangulation diagonals. Each face lies in a half-plane avoiding the axis.
    minimum = 100.0
    outer = 0.0
    cache = {}
    for o, p in coordinates(W):
        if o.data not in cache:
            o.data.calc_loop_triangles()
            t = np.empty(len(o.data.loop_triangles) * 3, "i")
            o.data.loop_triangles.foreach_get("vertices", t)
            cache[o.data] = t.reshape(-1, 3)
        q = p[cache[o.data], :2]
        a = q.reshape(-1, 2)
        b = np.roll(q, 1, axis=1).reshape(-1, 2)
        assert np.sum(a * b, axis=1).min() > 0
        v = b - a
        u = np.clip(-np.sum(a * v, 1) / (np.sum(v * v, 1) + 1.0e-20), 0, 1)
        minimum = min(minimum, np.linalg.norm(a + u[:, None] * v, axis=1).min())
        outer = max(outer, np.linalg.norm(a, axis=1).max())
    assert minimum >= 22 and abs(outer - 30) < 0.001
    return minimum * 2, outer * 2


def contacts():
    result = {}
    for o in contact.objects:
        if o.type != "MESH":
            continue
        chain(o.name, "WORM_TEETH_CONTACT_HERO")
        rings = np.array([v.co[:] for v in o.data.vertices]).reshape(17, 10, 3)
        centers = rings.mean(axis=1)
        radius = np.linalg.norm(rings - centers[:, None, :], axis=2).max(axis=1)
        result[o.name] = dict(
            root_m=list(o.matrix_world.translation),
            tip_m=list(o.matrix_world @ V(centers[-1])),
            capsules_local=[
                dict(a_m=centers[j].tolist(), b_m=centers[j + 1].tolist(), radius_m=max(radius[j : j + 2]))
                for j in range(16)
            ],
        )
    return result


rig_checks()
info["grate"] = grate_test()
info["folded_clearance"] = fold_test()
info["bore_m"], info["outer_m"] = bore_test()
info["wing_motion"] = stroke_test()
info.update(
    blender=bpy.app.version_string,
    packed_images=sorted(i.name for i in files),
    libraries=len(bpy.data.libraries),
    file_bytes=blend.stat().st_size,
    space="Metres. Asset rest space. +X forward, +Y left, +Z up. Worm crown +Z. Matrices row-major, column vectors. AABB of own geometry only. Empty dimensions zero.",
    belt=dict(
        half_center_distance_m=D,
        radius_m=R,
        length_m=LOOP,
        pitch_m=PITCH,
        drive="Call belt(link.arc_m + 3 * seconds). Apply position and Y angle in HARV_TRACK_SHOES space. Bottom runs toward -X. Release FL 24 to 30 with world transforms.",
        hero="HARV_LINK_FL_27",
    ),
    fracture="Bow pivot (5.5,0,6). For nose-down bend rotate bow about +Y 12 to 25 degrees and drive both Buckle_Crack keys by angle/25. Apply shot motion to independent bogie roots. Hook seat coordinates are plate local.",
    flight="Sweep Z absolute, +75 degrees left and -75 right. L1/R1 front. Restore hover_deg to open. Reduce flap, stroke tilt and twist to zero before folding. Stroke Y then Wing XYZ (X signed flap, Y feather).",
    contact="JAW_LOBE_0. +Y sector. Transform each local segment by current fang matrix. Conservative broad phase with max end radius. Use triangle surfaces for final narrow phase. Bore measured at rest.",
    tooth_contacts=contacts(),
    teeth=1440,
)
(work / "assets_v2_manifest.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf8")
print("QA PASS", info["folded_clearance"][75], info["bore_m"], flush=True)


def sheet():
    scene = S
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    pref = bpy.context.preferences.addons["cycles"].preferences
    pref.compute_device_type = "OPTIX"
    pref.get_devices()
    for d in pref.devices:
        d.use = d.type == "OPTIX"
        if d.use:
            print("RENDER DEVICE", d.name, d.type, flush=True)
    assert any(d.use and "5070" in d.name for d in pref.devices)
    scene.cycles.samples = 64
    scene.render.use_persistent_data = True
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 2
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.08

    scene.render.image_settings.file_format = "PNG"
    stage = col("Temporary studio")
    camera = obj("Survey", bpy.data.cameras.new("Scope"), zero, stage)
    camera.data.type = "ORTHO"
    camera.data.clip_end = 420
    scene.camera = camera
    sun = obj("12 degree sun", bpy.data.lights.new("Spice", "SUN"), zero, stage)
    sun.data.energy = 5.5
    sun.data.angle = radians(3.5)
    sun.data.color = (1, 0.748, 0.493)
    sun.rotation_euler = V((0.411, 0.912, -tan(radians(12)))).to_track_quat("-Z", "Y").to_euler()
    world = bpy.data.worlds.new("Goegap")
    scene.world = world
    world.use_nodes = True
    t = world.node_tree
    bg = t.nodes.get("Background")
    env = node(t, "TexEnvironment")
    env.image = images["goegap"]
    limit = node(t, "VectorMath")
    limit.operation = "MINIMUM"
    limit.inputs[1].default_value = (2.4, 2.4, 2.4)
    wire(t, env.outputs[0], limit.inputs[0])
    tint = node(t, "MixRGB")
    tint.blend_type = "MULTIPLY"
    tint.inputs[0].default_value = 1
    tint.inputs[2].default_value = (1, 0.873, 0.772, 1)
    wire(t, limit.outputs[0], tint.inputs[1])
    sky = node(t, "MixRGB")
    sky.inputs[2].default_value = (2.65, 1.83, 1.11, 1)
    wire(t, node(t, "LightPath").outputs[0], sky.inputs[0])
    wire(t, tint.outputs[0], sky.inputs[1])
    wire(t, sky.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = 1.11
    sand = mat("Dune • clear", (0.84, 0.551, 0.285), 0, 0.86, "dense_sand", 0.097, 0.053)

    # Horizon wash for the flight comparisons.
    window = node(t, "SeparateXYZ")
    wire(t, node(t, "TexCoord").outputs["Window"], window.inputs[0])
    grad = node(t, "MixRGB")
    grad.inputs[1].default_value = (2.1, 1.47, 0.91, 1)
    grad.inputs[2].default_value = (0.47, 0.58, 0.69, 1)
    wire(t, window.outputs[1], grad.inputs[0])
    wire(t, grad.outputs[0], sky.inputs[2])
    floor = Mesh()
    floor.box((0, 0, -0.205), (330, 330, 0.4), sand)
    plane = floor.put("Sand", stage)
    void = Mesh()
    void.box((0, 0, -88), (220, 220, 0.2), mat("Abyss", (0.0007, 0.0002, 0.0001), 0, 1))
    abyss = void.put("Pit", stage)

    def shoot(name, asset, w, aim, eye, width, key, roll=0):
        for c in (H, O, W):
            c.hide_render = c != asset
        plane.hide_render = asset != H
        abyss.hide_render = asset != W
        camera.location = V(aim) + V(eye).normalized() * 128
        camera.rotation_euler = (
            (-V(eye)).to_track_quat("-Z", "Y").to_matrix() @ rot((0, 0, radians(roll)))
        ).to_euler()
        camera.data.ortho_scale = width
        sun.rotation_euler = (-V(key)).to_track_quat("-Z", "Y").to_euler()
        scene.render.resolution_x = 2 * w
        scene.render.resolution_y = 728
        scene.render.resolution_percentage = 100
        scene.render.filepath = str(work / (name + ".png"))
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    from bpy_extras.object_utils import world_to_camera_view

    shoot("crawler", H, 958, (0, 0, 6.52), (-0.235, 1, 0.345), 68.6, (-0.83, 0.65, 0.85))
    markers = []
    for label, point in [
        ("FL  /  PIN", objects["HARV_PIN_FL_HERO"].matrix_world.translation),
        ("RL  /  HOOK", V((-25, 10.91, 7.7))),
    ]:
        p = world_to_camera_view(scene, camera, V(point))
        markers.append((round(958 * p.x), round(364 * (1 - p.y)), label))
    shoot("pin", H, 476, (19.36, 10.8, 0.86), (-0.33, 1, 0.11), 3.6, (-0.73, 1, 0.41))
    shoot("grate", H, 480, (-23.45, 2.69, 11.08), (-1, 0.35, 4.1), 11.6, (-0.14, 0.1, 1.4))
    shoot("hover", O, 504, (0.1, 0, 0), (0.98, 1.41, 1.21), 34, (0.79, 0.49, 1.21), 6)
    for y in O.objects:
        if y.name.startswith("Yoke_Sweep_"):
            y.rotation_euler.z = radians(y["fold_deg"])
    shoot("dive", O, 452, (-2.91, 0, 0.14), (0.41, 1, 0.63), 26, (0.79, 0.49, 1.21), -16)
    shoot("crown", W, 554, (0, 0, 5.2), (0.1, -0.65, 1), 88, (0.47, -0.6, 1))
    shoot("fang", W, 402, (1.36, 24, 9.15), (0.38, -0.68, 0.69), 10.1, (0.42, -0.65, 1))
    compose(markers)


def compose(markers):
    # Use Windows GDI+ for typography and layout only, without extra Blender packages.
    import subprocess, base64

    script = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Drawing
$b=New-Object Drawing.Bitmap(1920,804)
$g=[Drawing.Graphics]::FromImage($b)
$g.SmoothingMode='AntiAlias'
$g.TextRenderingHint='AntiAliasGridFit'
$g.InterpolationMode='HighQualityBicubic'
$g.PixelOffsetMode='HighQuality'
$g.Clear([Drawing.Color]::FromArgb(22,23,23))
function ink($r,$g,$b){ New-Object Drawing.SolidBrush([Drawing.Color]::FromArgb($r,$g,$b)) }
$w=ink 239 232 213
$a=ink 255 157 66
$s=ink 185 183 171
$d=ink 35 33 29
$f=New-Object Drawing.Font('Segoe UI',16,[Drawing.FontStyle]::Bold,[Drawing.GraphicsUnit]::Pixel)
$m=New-Object Drawing.Font('Consolas',14,[Drawing.FontStyle]::Regular,[Drawing.GraphicsUnit]::Pixel)
function plate($name,$x,$y){
    $im=[Drawing.Image]::FromFile((Join-Path (Get-Location) ($name+'.png')))
    $g.DrawImage($im,[int]$x,[int]$y,[int]($im.Width/2),[int]($im.Height/2))
    $im.Dispose()
}
function title($x,$y,$n,$label){
    $g.FillRectangle($a,$x,($y+10),3,16)
    $g.DrawString($n,$m,$a,($x+15),($y+9))
    $g.DrawString($label,$f,$w,($x+47),($y+6))
}
plate crawler 0 0
plate hover 962 0
plate dive 1468 0
plate pin 0 404
plate grate 478 404
plate crown 962 404
plate fang 1518 404
title 0 364 '01' 'SPICE HARVESTER'
title 962 364 '02' 'ORNITHOPTER'
title 0 768 '03' 'TRACK ASSEMBLY'
title 962 768 '04' 'SHAI-HULUD'
$g.DrawString('60 M    /    3 HULL SECTIONS    /    4 BOGIES',$m,$s,534,373)
$g.DrawString('HOVER   /   8 BLADES',$m,$s,1265,373)
$g.DrawString('DIVE   /   75 DEG SWEEP',$m,$s,1491,373)
$g.DrawString('FL   /   WITNESS PIN',$m,$s,285,777)
$g.DrawString('STERN   /   OPEN GRATE + COOLING FANS',$m,$s,501,777)
$g.DrawString('60 M   /   1,440 TEETH',$m,$s,1309,777)
$g.DrawString('LOBE 0   /   14 CONTACT TEETH',$m,$s,1541,777)
function mark($x,$y,$word){
    $pen=New-Object Drawing.Pen($a,2)
    $g.DrawEllipse($pen,($x-11),($y-11),22,22)
    $g.DrawLine($pen,($x+8),($y+8),($x+30),($y+30))
    $g.FillRectangle($d,($x+29),($y+20),110,23)
    $g.DrawString($word,$m,$a,($x+35),($y+23))
}
MARKS
$enc=[Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object {$_.MimeType -eq 'image/jpeg'}
$par=New-Object Drawing.Imaging.EncoderParameters(1)
$par.Param[0]=New-Object Drawing.Imaging.EncoderParameter([Drawing.Imaging.Encoder]::Quality,[long]97)
$b.Save((Join-Path (Get-Location) '01_dune_v2_assets_sheet.jpg'),$enc,$par)
$g.Dispose()
$b.Dispose()
""".replace("MARKS", "\n".join(f"mark {x} {y} '{word}'" for x, y, word in markers))
    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            base64.b64encode(script.encode("utf-16le")).decode(),
        ],
        check=True,
        cwd=work,
    )
    print("PASS SHEET", markers, flush=True)


if mode in ("final", "sheet"):
    sheet()
