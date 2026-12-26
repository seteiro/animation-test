"""Greater Khingan, 1971. All distances here are in metres, +Y is north."""

from array import array
from bisect import bisect_right
from functools import lru_cache
from math import cos, exp, pi, radians, sin, sqrt, tau
from random import Random

import bpy
from mathutils import noise

from world_spec import (
    ANTENNA_AZIMUTH_DEG, ANTENNA_ELEV_END_DEG, FRAME_START, FRAME_END,
    PLATEAU_X, PLATEAU_Y, ensure_collection, make_material, set_bsdf,
)


def _mesh(name, verts, faces, materials, slots=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    for material in materials:
        data.materials.append(material)
    if slots is not None:
        data.polygons.foreach_set("material_index", array("i", slots))
    data.polygons.foreach_set("use_smooth", [True] * len(faces))
    data.update()
    return data


def _object(collection, name, mesh, xyz=(0, 0, 0)):
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.location = xyz
    return obj


def _smooth(lo, hi, value):
    t = max(0.0, min(1.0, (value - lo) / (hi - lo)))
    return t * t * (3.0 - 2.0 * t)


def _fbm(x, y, seed):
    return noise.fractal((x, y, seed), .82, 2.07, 5, noise_basis='PERLIN_NEW')


def _ridge(x, y, seed):
    return noise.ridged_multi_fractal(
        (x, y, seed), .95, 2.14, 5, 1.0, 2.1, noise_basis='PERLIN_NEW')


def _axis(start, *segments):
    # Quantise to Blender mesh precision before interpolating ground contacts.
    values = array("f", [start])
    for end, count in segments:
        values.extend(start + (end - start) * i / count for i in range(1, count + 1))
        start = end
    return values


# Concentrate cuts at the lip and road shoulders. Every edge of the cleared
# rectangle is a grid line, so no sloped face can cross into the compound.
_X = _axis(-140, (-48, 30), (-28, 14), (-26, 4), (3, 15),
           (5, 5), (11, 8), (13, 5), (26, 7), (28, 4), (48, 14), (140, 30))
_Y = _axis(-110, (-45, 26), (-20, 25), (-18, 4), (-16.5, 1),
           (18, 18), (20, 4), (42, 20), (130, 42))


def _road_x(y):
    # Tangent at the gate, then a switchback below the approach.
    return 8.0 - 35.0 * _smooth(0, 38, -45 - y) + 12.0 * _smooth(0, 26, -83 - y)


def _surface(x, y):
    dx = max(0, abs(x) - PLATEAU_X[1])
    dy = max(0, abs(y) - PLATEAU_Y[1])
    d = sqrt(dx * dx + dy * dy)
    if d == 0:
        return 0.0
    drift = _fbm(x / 7, y / 6, 1.13)
    lip = .23 * (1 + .59 * drift) * _smooth(0, 1, d) * (1 - _smooth(1, 3.6, d))
    # Exposed buttresses break up the cornice. Further down, broad wooded
    # spurs alternate with steep fluted channels.
    cut = _fbm(x / 24, y / 26, 3.81)
    spur = _ridge(x / 26 + .17 * cut, y / 35, .72)
    cliff = _smooth(.9, 9 + 3.8 * cut, d)
    fall = (.52 * d + 10.0 * _smooth(3, 24, d) + .13 * min(d, 40))
    height = lip - cliff * fall * max(.30, 1 - .48 * cut - .31 * (spur - 1))
    height += _smooth(2, 16, d) * 1.75 * drift
    if y >= -18:
        return height
    u = abs(x - _road_x(y))
    approach = (-18 - y) / 27.0
    grade = -12 * (1.25 * approach ** 2 - .25 * approach ** 3)
    if y < -45:
        grade = -12 + .67 * (y + 45)
    bank = _smooth(3, 3.75, u) * (1 - _smooth(3.75, 5.8, u))
    grade += (.34 + .16 * drift) * bank * _smooth(0, 2, dy)
    shoulder = _smooth(3.8, 8.2 + .7 * drift, u)
    return grade + (height - grade) * shoulder


@lru_cache(maxsize=1)
def _heights():
    return array("f", (_surface(x, y) for y in _Y for x in _X))


def terrain_height(x, y):
    """Exact piecewise-linear Z on the tessellated summit, including the road."""
    if not (_X[0] <= x <= _X[-1] and _Y[0] <= y <= _Y[-1]):
        raise ValueError("Point outside RedCoast_SummitMesh")
    w = len(_X)
    i, j = min(bisect_right(_X, x) - 1, w - 2), min(bisect_right(_Y, y) - 1, len(_Y) - 2)
    u = (x - _X[i]) / (_X[i + 1] - _X[i])
    v = (y - _Y[j]) / (_Y[j + 1] - _Y[j])
    a, z = i + w * j, _heights()
    if u + v <= 1:
        return z[a] * (1 - u - v) + z[a + 1] * u + z[a + w] * v
    return z[a + w + 1] * (u + v - 1) + z[a + w] * (1 - u) + z[a + 1] * (1 - v)


def _summit(parent):
    w, z = len(_X), _heights()
    points = [(x, y, z[j*w+i]) for j, y in enumerate(_Y) for i, x in enumerate(_X)]
    faces = []
    for j in range(len(_Y) - 1):
        for i in range(w - 1):
            a = i + w * j
            faces.extend(((a, a+1, a+w), (a+1, a+w+1, a+w)))
    data = _mesh("RedCoast_SummitMesh", points, faces, [_ground_material()])
    lane = data.attributes.new("RoadOffset", 'FLOAT', 'POINT')
    lane.data.foreach_set("value", array("f", (x - _road_x(y) for x, y, _ in points)))
    return _object(parent, "RedCoast_SummitMesh", data)


def _mountains(parent):
    # Three complete massifs. The front skirts run below the valley floor,
    # preventing cracks in the horizon even in elevated tracking shots.
    xs = _axis(-550, (-220, 38), (-90, 48), (90, 112), (220, 48), (550, 38))
    verts, faces, slots, mats = [], [], [], []
    rows = 40
    for k, (front, back, low, high) in enumerate((
            (110, 227, 18, 42), (222, 370, 22, 68), (360, 540, 26, 94))):
        mats.append(_ground_material(k + 1))
        seed = 7.23 + k * 3.79
        base = len(verts)
        for j in range(rows + 1):
            t = j / rows
            y = front + (back - front) * t
            for i, x in enumerate(xs):
                # Lower the entire central skyline, not just one cross section.
                saddle = _smooth(38, 92 + 45 * k, abs(x))
                crest = .60 + .14 * _fbm(x / 85, 3.1, seed)
                ridge = _ridge(x / (44 + 14 * k) + .75 * t, 1.45 * t, seed)
                crag = _fbm(x / 28, y / 44, seed)
                relief = min(1, max(.10, .06 + .44 * ridge + .14 * crag))
                peak = low + (high - low) * relief * (.06 + .94 * saddle)
                z = peak - abs(t - crest) * (high + 72 + crag * 12)
                z -= (1 - _smooth(0, .28, min(t, 1 - t))) * 105
                verts.append((x, y, z))
                if i and j:
                    a = base + (j - 1) * len(xs) + i - 1
                    faces.append((a, a + 1, a + 1 + len(xs), a + len(xs)))
                    slots.append(k)
    data = _mesh("RedCoast_FarRidges", verts, faces, mats, slots)
    return _object(parent, "RedCoast_FarRidges", data)


class _Graph:
    """Small socket helpers shared by the snow, mist and sky shaders."""

    def __init__(self, owner):
        owner.use_nodes = True
        self.tree = owner.node_tree
        self.tree.nodes.clear()

    def node(self, kind, x, y, label=""):
        n = self.tree.nodes.new("ShaderNode" + kind)
        n.location = (x, y)
        if label:
            n.label = label
        return n

    def feed(self, n, key, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, n.inputs[key])
        else:
            n.inputs[key].default_value = value

    def math(self, op, a, b, x, y):
        n = self.node("Math", x, y)
        n.operation = op
        self.feed(n, 0, a)
        self.feed(n, 1, b)
        return n.outputs[0]

    def remap(self, value, lo, hi, a, b, x, y, label=""):
        n = self.node("MapRange", x, y, label)
        n.clamp = True
        for i, v in enumerate((value, lo, hi, a, b)):
            self.feed(n, i, v)
        return n.outputs[0]

    def color(self, factor, a, b, x, y, op='MIX', label=""):
        n = self.node("MixRGB", x, y, label)
        n.blend_type = op
        for i, v in enumerate((factor, a, b)):
            self.feed(n, i, v)
        return n.outputs[0]

    def noise(self, vec, scale, detail, x, y, label=""):
        n = self.node("TexNoise", x, y, label)
        for socket, val in (("Vector", vec), ("Scale", scale), ("Detail", detail), ("Roughness", .64)):
            self.feed(n, socket, val)
        return n.outputs["Fac"]


def _ground_material(layer=0):
    mat = bpy.data.materials.new("RC • Wind crust & granite" if not layer else f"RC • Massif {layer}")
    g = _Graph(mat)
    geom = g.node("NewGeometry", -1900, 700)
    pos = geom.outputs["Position"]
    normal = g.node("SeparateXYZ", -1630, 1000)
    g.feed(normal, 0, geom.outputs["Normal"])
    strata = g.node("VectorMath", -1640, 640)
    strata.operation = 'MULTIPLY'
    g.feed(strata, 0, pos)
    g.feed(strata, 1, (.65, .71, 1.78))
    vein = g.noise(strata.outputs[0], .49 if not layer else .17, 5, -1430, 645, "Granite fissures")
    bias = g.remap(vein, .26, .74, -.23, .21, -1200, 740)
    slope = g.math('ADD', normal.outputs['Z'], bias, -950, 930)
    snow = g.remap(slope, .57, .77, 0, 1, -730, 930, "Snow held by ledges")
    rock = g.color(vein, (.016, .022, .035, 1), (.15, .185, .22, 1), -860, 545)
    frost = g.color(vein, (.51, .628, .754, 1), (.93, .968, 1, 1), -860, 290)
    base = g.color(snow, rock, frost, -430, 715)
    bsdf = g.node("BsdfPrincipled", 735, 690)
    set_bsdf(bsdf, "Specular IOR Level", .38)
    if layer:
        haze = (.0, .22, .51, .74)[layer]
        base = g.color(haze, base, (.041, .080, .138, 1), 10, 710, label="Distance extinction")
        set_bsdf(bsdf, "Roughness", .79)
        set_bsdf(bsdf, "Emission Color", (.010, .029, .062, 1))
        set_bsdf(bsdf, "Emission Strength", haze * .52)
        bump_field = vein
    else:
        coord = g.node("SeparateXYZ", -1640, -140)
        g.feed(coord, 0, pos)
        shoulder = g.node("Attribute", -1640, -375)
        shoulder.attribute_name = "RoadOffset"
        lateral = g.math('ABSOLUTE', shoulder.outputs["Fac"], 0, -1400, -410)
        width = g.remap(lateral, 2.64, 3.14, 1, 0, -1190, -260, "Ploughed verge")
        gate = g.remap(coord.outputs["Y"], -16.9, -16.5, 1, 0, -1190, 35, "Gate")
        lane = g.math('MULTIPLY', width, gate, -940, -60)
        axle = g.math('SUBTRACT', lateral, 1.03, -1180, -555)
        tread = g.math('ABSOLUTE', axle, 0, -960, -550)
        track = g.remap(tread, .11, .235, 1, 0, -735, -525, "Tyre grooves")
        track = g.math('MULTIPLY', track, lane, -510, -365)
        base = g.color(lane, base, (.35, .436, .528, 1), -210, 695)
        base = g.color(track, base, (.169, .24, .331, 1), 0, 695, label="Pressed ice")
        grain = g.noise(pos, 61, 2, -720, -875, "Ice crystals")
        dry = g.remap(grain, .26, .76, .32, .78, -150, -290)
        gloss = g.remap(track, 0, 1, dry, .185, 95, -110)
        sss = g.math('MULTIPLY', snow, .045, 240, 385)
        g.feed(bsdf, "Roughness", gloss)
        g.feed(bsdf, "Subsurface Weight", sss)
        set_bsdf(bsdf, "Subsurface Scale", .028)
        set_bsdf(bsdf, "Coat Weight", .055)
        relief = g.math('MULTIPLY', grain, .33, -450, -860)
        relief = g.math('ADD', vein, relief, -210, -700)
        bump_field = g.math('SUBTRACT', relief, track, 45, -680)
    bump = g.node("Bump", 380, -360)
    g.feed(bump, "Strength", .24 if layer else .16)
    g.feed(bump, "Distance", .21 if layer else .031)
    g.feed(bump, "Height", bump_field)
    g.feed(bsdf, "Normal", bump.outputs[0])
    g.feed(bsdf, "Base Color", base)
    g.feed(g.node("OutputMaterial", 1060, 710), "Surface", bsdf.outputs[0])
    return mat


def _pine(index, materials):
    """A tapered leader and whorls of individually sagging, snow-laden sprays."""
    rng = Random(1971 + index)
    verts, faces, slots = [], [], []

    def point(x, y, z):
        verts.append((x, y, z))
        return len(verts) - 1

    def face(indices, material):
        faces.append(indices)
        slots.append(material)

    def stem(sections, material, count):
        last = None
        for z, radius in sections:
            ring = [point(radius * cos(tau*i/count), radius * sin(tau*i/count), z)
                    for i in range(count)]
            if last is None:
                face(tuple(reversed(ring)), material)
            else:
                for i in range(count):
                    face((last[i-1], last[i], ring[i], ring[i-1]), material)
            last = ring
        face(tuple(last), material)

    stem(((0, .022), (.08, .016), (.29, .011), (.75, .006), (.981, .001)), 0, 9)
    tiers, spread, skirt = ((5, .181, .31), (6, .149, .273), (7, .164, .233))[index]
    for row in range(tiers):
        level = row / (tiers - 1)
        h = skirt + (.932 - skirt) * level
        radius = spread * (1 - .763 * level ** 1.35)
        n = rng.randrange(9, 13) - int(3 * level)
        offset = 2.39 * row + rng.random()
        # The short inner needles close gaps between longer boughs.
        stem(((h - radius*.37, .005), (h - radius*.30, radius*.67),
              (h + radius*.49, radius*.22), (h + radius*.60, .002)), 1, n)
        for branch in range(n):
            a = offset + tau * (branch + rng.uniform(-.15, .15)) / n
            c, s = cos(a), sin(a)
            length = radius * rng.uniform(.81, 1.13)
            base_z = h + rng.uniform(-.091, .091) * radius
            drop = rng.uniform(.42, .80) * length
            bend = rng.uniform(-.13, .13)
            width = length * pi / n * 1.12

            def local(t, side, up):
                along = t * length
                across = side * width + t*t*bend*length
                z = base_z - drop * (.64*t + .36*t*t) + up * length
                return point(c*along - s*across, s*along + c*across, z)

            # Rounded cap, overhanging lip, dark needle fringe and underside
            # share the same vertices, without coplanar snow overlays.
            last = None
            for t, w in ((.01, .31), (.41, .96), (.71, .81), (.92, .42)):
                ring = [local(t, w*side, w*up) for side, up in (
                    (1, -.04), (.91, .117), (.31, .223), (-.48, .20),
                    (-.93, .105), (-1, -.065), (-.37, -.175), (.49, -.15))]
                if last is None:
                    face(tuple(reversed(ring)), 1)
                else:
                    for m in range(8):
                        k = (m + 1) % 8
                        face((last[m], last[k], ring[k], ring[m]), 2 if m < 5 else 1)
                last = ring
            tip = local(1.02, 0, -.055)
            for m in range(8):
                face((last[m], last[(m+1) % 8], tip), 2 if m < 4 else 1)
            # Drooping secondary twigs give each silhouette a broken edge.
            for side in (-1, 1):
                for t in (.38, .62, .79):
                    p = local(t - .12, side*.37, -.01)
                    q = local(t + .17, side*.42, -.047)
                    r = local(t + .17, side*rng.uniform(1.04, 1.46), rng.uniform(-.32, -.17))
                    v = local(t + .03, side*.78, .092)
                    face((p, q, r), 1)
                    face((v, r, q), 1)
                    face((p, r, v), 2 if t < .7 else 1)
                    face((p, v, q), 1)
    # Natural slender snow-dusted needle crown tip (replaces artificial diamond finial)
    stem(((.90, .028), (.945, .016), (.982, .006), (1.0, .001)), 1, 7)
    return _mesh(f"RC • Snow pine {tiers} tiers", verts, faces, materials, slots)


def _forest(parent):
    col = ensure_collection("RedCoast_Forest", parent)
    materials = (
        make_material("RC • Red pine bark", (.086, .035, .017, 1), roughness=.88),
        make_material("RC • Winter needles", (.009, .046, .033, 1), roughness=.76),
        make_material("RC • Rime on boughs", (.72, .825, .932, 1), roughness=.59),
    )
    prototypes = [_pine(i, materials) for i in range(3)]
    rng = Random(71109)
    planted = []
    # Favour the two flanks and the lip, with irregular groups lower down.
    # Allow room for the crown as well as the trunk in all exclusion zones.
    for goal, near, far in ((133, 3.4, 18), (261, 18, 41), (324, 41, 76)):
        for _ in range(10000):
            x = rng.uniform(-26 - far, 26 + far)
            y = rng.uniform(-18 - far, 18 + far)
            d = max(abs(x)-26, abs(y)-18)
            if not near <= d < far:
                continue
            if -21 < x < 31 and -39 < y < -13:
                continue
            if y < -18 and abs(x - _road_x(y)) < 7.6:
                continue
            if y > 18 and abs(x) < 15 and d < 10:
                continue
            if rng.random() > .69 + .58 * _fbm(x / 13, y / 14, .19):
                continue
            height = rng.uniform(5.0, 13.0)
            if any((x-xx)**2 + (y-yy)**2 < (.177 * (height+hh))**2
                   for xx, yy, hh in planted):
                continue
            z = terrain_height(x, y)
            if max(abs(terrain_height(x+u, y+v) - z)
                   for u, v in ((.6, 0), (-.6, 0), (0, .6), (0, -.6))) > .92:
                continue
            obj = _object(col, f"RedCoast_Pine_{len(planted):03}", rng.choice(prototypes),
                          (x, y, z - .35))
            obj.scale = (height,) * 3
            obj.rotation_euler.z = rng.random() * tau
            planted.append((x, y, height))
            if len(planted) == goal:
                break
    if len(planted) != 324:
        raise RuntimeError(f"Only {len(planted)} safe tree locations found")
    return col


def _linear(hex_color):
    def decode(v):
        x = v / 255
        return x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4
    return tuple(decode(v) for v in bytes.fromhex(hex_color)) + (1,)


def _sky():
    world = bpy.data.worlds.new("RedCoast_World")
    bpy.context.scene.world = world
    g = _Graph(world)
    # World generated coordinates are unit directions. Working on the sphere
    # keeps both the stars and galactic dust free of projection seams.
    direction = g.node("TexCoord", -2240, 860).outputs["Generated"]
    split = g.node("SeparateXYZ", -1980, 1500)
    g.feed(split, 0, direction)
    z = split.outputs["Z"]
    horizon = g.remap(z, .01, .72, 0, 1, -1700, 1500)
    gradient = g.color(horizon, _linear("0c1e34"), _linear("020612"), -1370, 1540,
                       label="Polar twilight")
    vapor = g.noise(direction, 5.7, 3, -1750, 1190, "Sub-arctic airglow")
    tint = g.color(vapor, (.003, .001, .012, 1), (.001, .017, .014, 1), -1380, 1240)
    glow = g.remap(z, .14, .59, .41, 0, -1400, 950)
    sky = g.color(glow, gradient, tint, -1090, 1470, 'ADD')

    # Great circle through the locked boresight. Its tangent slopes upward
    # to the right, so the dust lanes reach down toward the western peaks.
    az, el, tilt = map(radians, (ANTENNA_AZIMUTH_DEG, ANTENNA_ELEV_END_DEG, 47))
    pole = (-cos(tilt)*sin(el)*sin(az) - sin(tilt)*cos(az),
            -cos(tilt)*sin(el)*cos(az) + sin(tilt)*sin(az),
            cos(tilt)*cos(el))
    band = g.node("VectorMath", -1960, 730, "Galactic latitude • 56° boresight")
    band.operation = 'DOT_PRODUCT'
    g.feed(band, 0, direction)
    g.feed(band, 1, pole)
    clouds = g.noise(direction, 8, 7, -1960, 420, "Galactic cirrus")
    dust = g.noise(direction, 34, 5, -1960, 20, "Dark nebulae")
    warp = g.remap(clouds, .22, .78, -.082, .082, -1690, 465)
    lat = g.math('ADD', band.outputs["Value"], warp, -1450, 694)
    dist = g.math('ABSOLUTE', lat, 0, -1240, 720)
    halo = g.remap(dist, .015, .335, 1, 0, -988, 942, "Outer disk")
    core = g.remap(dist, .006, .135, 1, 0, -985, 640, "Milky Way Band")
    cleft = g.remap(dist, .004, .043, .14, 1, -985, 345, "Dust rift")
    granules = g.remap(dust, .32, .69, .01, 1.20, -1380, -9)
    gas = g.remap(clouds, .28, .74, .02, 1, -1130, -120)
    detail = g.math('MULTIPLY', granules, gas, -820, -55)
    mottling = g.math('MULTIPLY', cleft, detail, -583, 150)
    bright = g.math('MULTIPLY', core, mottling, -370, 470)
    mist = g.math('MULTIPLY', halo, gas, -560, 866)
    sky = g.color(mist, sky, (.025, .039, .102, 1), -244, 1420, 'ADD')
    sky = g.color(bright, sky, (.15, .173, .237, 1), -8, 1400, 'ADD', "Luminous stellar clouds")

    stars = (0, 0, 0, 1)
    for i, (name, scale, radius, energy) in enumerate((
            ("Bright stars", 31, .065, 5.8), ("Middle stars", 76, .08, 1.38),
            ("Faint stars", 152, .092, .39))):
        y = -510 - 530*i
        v = g.node("TexVoronoi", -1800, y, name)
        v.feature = 'F1'
        v.voronoi_dimensions = '3D'
        g.feed(v, "Vector", direction)
        g.feed(v, "Scale", scale)
        strength = g.remap(v.outputs["Distance"], 0, radius, 1, 0, -1500, y)
        falloff = g.math('POWER', strength, 1.85, -1240, y)
        colour = g.color(v.outputs["Color"], (.43, .662, 1, 1), (1, .89, .724, 1),
                         -1270, y - 208)
        flux = g.node("VectorMath", -995, y - 135)
        flux.operation = 'SCALE'
        g.feed(flux, "Vector", colour)
        g.feed(flux, "Scale", energy)
        stars = g.color(falloff, stars, flux.outputs[0], -712 + i*220, y, 'ADD', name)

    # Keep subpixel stars out of diffuse and volume sampling.
    path = g.node("LightPath", 120, -55)
    visible = g.math('MAXIMUM', path.outputs["Is Camera Ray"], path.outputs["Is Glossy Ray"], 369, 83)
    field = g.color(visible, sky, stars, 633, 1070, 'ADD')
    bg = g.node("Background", 870, 1090)
    g.feed(bg, "Color", field)
    g.feed(bg, "Strength", 1.0)
    g.feed(g.node("OutputWorld", 1120, 1090), "Surface", bg.outputs[0])
    return world


def _atmosphere(parent):
    mat = bpy.data.materials.new("RC • Ground ice fog")
    g = _Graph(mat)
    pos = g.node("NewGeometry", -985, 0).outputs["Position"]
    xyz = g.node("SeparateXYZ", -760, 0)
    g.feed(xyz, 0, pos)
    fade = g.node("MapRange", -516, 0, "Cold air pool • clear above 55 m")
    fade.interpolation_type = 'SMOOTHSTEP'
    fade.clamp = True
    for key, value in (("Value", xyz.outputs["Z"]), ("From Min", -12.), ("From Max", 58.),
                       ("To Min", .0025), ("To Max", 0.)):
        g.feed(fade, key, value)
    vol = g.node("VolumePrincipled", -196, 0)
    g.feed(vol, "Color", (.59, .734, .892, 1))
    g.feed(vol, "Anisotropy", .58)
    g.feed(vol, "Density", fade.outputs[0])
    # The medium is analytic and does not use a VDB density field.
    g.feed(vol, "Density Attribute", "")
    g.feed(g.node("OutputMaterial", 146, 0), "Volume", vol.outputs["Volume"])
    verts = [(x, y, z) for z in (-12, 75) for y in (-55, 95) for x in (-65, 65)]
    faces = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4),
             (1, 3, 7, 5), (3, 2, 6, 7), (2, 0, 4, 6)]
    data = _mesh("RC • Bounded mist", verts, faces, [mat])
    data.polygons.foreach_set("use_smooth", [False] * 6)
    obj = _object(parent, "RedCoast_Atmosphere", data)
    obj.display_type = 'WIRE'
    return obj


def _drift_action(i, count, rng):
    # Share the animation as well as the mesh. The objects retain unique
    # positions, rotations and sizes. A phase group reseeds only when tiny.
    action = bpy.data.actions.new(f"RC • Flurry {i:02}")
    period = FRAME_END - FRAME_START
    phase = i * period // count
    wind = rng.uniform(18, 36)
    drop = rng.uniform(30, 35)
    sway = rng.uniform(-1.0, 1.0)

    def curve(path, component, keys):
        fcu = action.fcurves.new(data_path=path, index=component)
        for frame, value in keys:
            p = fcu.keyframe_points.insert(frame, value, options={'FAST'})
            p.interpolation = 'LINEAR'
        fcu.update()
        fcu.modifiers.new('CYCLES')

    def samples(times):
        frames = {FRAME_START, FRAME_END}
        frames.update(FRAME_START + (t - phase) % period for t in times)
        return [(f, (f - FRAME_START + phase) % period) for f in sorted(frames)]

    path = samples([0, period - 1])
    for axis, extent in ((0, wind), (2, drop)):
        curve("delta_location", axis, [(f, extent * (.5 - t / period)) for f, t in path])
    curve("delta_location", 1, [(f, sway * sin(tau * t / period * 2))
                                for f, t in samples(range(0, period, 24))])
    fade = samples((0, 7, period - 8, period - 1))
    sizes = [(f, max(.0001, min(1, t/7, (period-1-t)/7))) for f, t in fade]
    for axis in range(3):
        curve("delta_scale", axis, sizes)
    return action


def _snow(parent):
    col = ensure_collection("RedCoast_Snow", parent)
    ice = make_material("RC • Blown ice", (.84, .92, 1, 1), roughness=.28,
                        specular=.65, coat=.22, emission_color=(.66, .80, 1, 1),
                        emission_strength=.095)
    verts = [(0, 0, .09)] + [(cos(tau*i/6), .8*sin(tau*i/6), .05*(-1)**i)
                              for i in range(6)]
    data = _mesh("RC • Ice platelet", verts, [(0, i+1, (i+1) % 6 + 1) for i in range(6)], [ice])
    data.polygons.foreach_set("use_smooth", [False] * 6)
    rng = Random(197112)
    groups = [_drift_action(i, 90, rng) for i in range(90)]
    for i in range(900):
        centre = (rng.uniform(-34, 35), rng.uniform(-34, 21), rng.uniform(13, 16.5))
        flake = _object(col, f"RedCoast_Flake_{i:03}", data, centre)
        flake.rotation_euler = (rng.random()*tau, rng.random()*tau, rng.random()*tau)
        radius = .013 + .040 * rng.random()**2
        flake.scale = (radius,) * 3
        flake.visible_shadow = False
        flake.animation_data_create().action = groups[i % len(groups)]
    return col


def _check_ground(summit, forest):
    """Check actual triangles independently of the procedural height function."""
    worst = 0.0
    for v in summit.data.vertices:
        x, y, z = v.co
        if PLATEAU_X[0] <= x <= PLATEAU_X[1] and PLATEAU_Y[0] <= y <= PLATEAU_Y[1] and z != 0:
            raise RuntimeError(f"Nonzero platform vertex {v.index}")
    for tree in forest.objects:
        x, y, z = tree.location
        hit, contact, _, _ = summit.ray_cast((x, y, 10), (0, 0, -1))
        if not hit or abs(contact.z - z - .35) > .0001:
            raise RuntimeError(f"Unseated tree {tree.name}")
        worst = max(worst, abs(contact.z - z - .35))
    return worst


def build() -> dict:
    """Create the summit, three ranges, forest, polar sky and animated weather."""
    parent = ensure_collection("RedCoast_Terrain")
    summit = _summit(parent)
    mountains = _mountains(parent)
    forest = _forest(parent)
    error = _check_ground(summit, forest)
    world = _sky()
    fog = _atmosphere(parent)
    flakes = _snow(parent)
    return {
        "collection": parent.name, "summit": summit.name,
        "grid": [len(_X), len(_Y)], "plateau_z": 0.0,
        "road_base_z": terrain_height(8, -45),
        "ridges": mountains.name, "ridge_layers": 3,
        "trees": len(forest.objects), "tree_meshes": 3,
        "max_root_depth_error_m": round(error, 7),
        "world": world.name, "atmosphere": fog.name,
        "snowflakes": len(flakes.objects), "snow_frames": [FRAME_START, FRAME_END],
    }
