"""Red Coast, 1971.  Mechanism in metres, reflector in its own +Z optical frame."""

from math import atan2, cos, pi, radians, sin, sqrt, tau
from types import SimpleNamespace

import bpy
from mathutils import Matrix, Vector

import world_spec as ws


R = ws.ANTENNA_DISH_RADIUS
F = 11.2
VERTEX = 3.25                   # trunnion to the reflecting vertex along the boresight
DECK = ws.ANTENNA_PEDESTAL_TOP_Z
H = ws.ANTENNA_PIVOT[2]
ORIGIN = (0, 0, 0)
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
START, END = ws.FRAME_START, ws.FRAME_END
CHARGE, FIRE = ws.BEAM_CHARGE_START, ws.BEAM_FIRE_FRAME


def sag(r):
    return r * r / (4 * F)


def polar(r, a, z):
    return Vector((r * cos(a), r * sin(a), z))


def rz(a):
    return Matrix.Rotation(a, 3, 'Z')


def _object(col, name, data, parent, at=ORIGIN):
    ob = bpy.data.objects.new(name, data)
    col.objects.link(ob)
    ob.parent = parent
    ob.location = at
    if data is None:
        ob.empty_display_size = .42
    return ob


def _repeat(ob, count, start=0):
    """One mesh per repeatable assembly, including its bolts and fittings."""
    for i in range(count):
        item = ob if i == 0 else _object(ob.users_collection[0], ob.name, ob.data, ob.parent)
        item.rotation_euler.z = start + tau * i / count


class Part:
    """Batch fabricated parts by assembly, keeping object and dependency counts low."""

    def __init__(self):
        self.vertices = []
        self.faces = []
        self.slots = {}
        self.materials = []
        self.smooth = []

    def loop(self, points):
        start = len(self.vertices)
        self.vertices.extend(map(tuple, points))
        return list(range(start, len(self.vertices)))

    def face(self, mat, indices, smooth=False):
        self.faces.append(indices)
        self.materials.append(self.slots.setdefault(mat, len(self.slots)))
        self.smooth.append(smooth)

    def stitch(self, mat, a, b, smooth=False, closed=True):
        for i in range(0 if closed else 1, len(a)):
            self.face(mat, (a[i-1], a[i], b[i], b[i-1]), smooth)

    def solid(self, mat, bottom, top, smooth=False):
        a, b = self.loop(bottom), self.loop(top)
        self.face(mat, a[::-1])
        self.stitch(mat, a, b, smooth)
        self.face(mat, b)

    def box(self, mat, center, size, rotation=None):
        x, y, z = (s * .5 for s in size)
        c = Vector(center)
        def corners(h):
            for v in ((-x, -y, h), (x, -y, h), (x, y, h), (-x, y, h)):
                yield c + (rotation @ Vector(v) if rotation is not None else Vector(v))
        self.solid(mat, corners(-z), corners(z))

    def bar(self, mat, a, b, w, d=None, side=None):
        a, b = Vector(a), Vector(b)
        axis = (b-a).normalized()
        if side is None:
            side = X if abs(axis.x) < .92 else Y
        j = axis.cross(side).normalized()
        i = j.cross(axis)
        self.box(mat, (a+b)/2, (w, d or w, (b-a).length),
                 Matrix((i, j, axis)).transposed())

    def tube(self, mat, a, b, r, n=12, end_r=None, caps=True):
        a, b = Vector(a), Vector(b)
        axis = (b-a).normalized()
        i = axis.orthogonal().normalized()
        j = axis.cross(i)
        unit = [i*cos(tau*k/n) + j*sin(tau*k/n) for k in range(n)]
        start = self.loop(a + v*r for v in unit)
        end = self.loop(b + v*(r if end_r is None else end_r) for v in unit)
        self.stitch(mat, start, end, smooth=n > 8)
        if caps:
            self.face(mat, start[::-1])
            self.face(mat, end)

    def cyl(self, mat, radius, low, high, n=64, end_r=None):
        self.tube(mat, Z*low, Z*high, radius, n, end_r)

    def ring(self, mat, r, width, low, high, n=96):
        loops = [self.loop(polar(radius, tau*i/n, h) for i in range(n))
                 for radius, h in ((r, low), (r, high), (r-width, high), (r-width, low))]
        for k in range(4):
            self.stitch(mat, loops[k], loops[(k+1) % 4], k % 2 == 0)

    def torus(self, mat, r, minor, h, n=64, sides=8):
        loops = []
        for k in range(sides):
            a = tau*k/sides
            loops.append(self.loop(polar(r+minor*cos(a), tau*i/n, h+minor*sin(a))
                                   for i in range(n)))
        for k in range(sides):
            self.stitch(mat, loops[k-1], loops[k], True)

    def bolt(self, mat, p, axis, r=.055):
        p = Vector(p)
        self.tube(mat, p - axis*.008, p+axis*(.78*r), r, 6)

    def make(self, col, name, parent, at=ORIGIN):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.vertices, [], self.faces)
        for mat in self.slots:
            mesh.materials.append(mat)
        mesh.polygons.foreach_set("material_index", self.materials)
        mesh.polygons.foreach_set("use_smooth", self.smooth)
        mesh.update()
        return _object(col, name, mesh, parent, at)


def _key(target, prop, values, index=-1):
    for frame, value in values:
        if index < 0:
            setattr(target, prop, value)
        else:
            getattr(target, prop)[index] = value
        target.keyframe_insert(data_path=prop, index=index, frame=frame)


def _palette():
    def metal(name, color, metallic=.58, rough=.54):
        return ws.make_material('RC.A / '+name, (*color, 1), metallic, rough)

    def worn(name, light, dark, metallic, scale, bump, snow=False, rmin=None, rmax=None):
        mat = metal(name, light, metallic)
        return ws.add_noise_weathering(
            mat, scale=scale, detail=6.0,
            rough_min=rmin if rmin is not None else (.42 if metallic else .74),
            rough_max=rmax if rmax is not None else (.78 if metallic else .96),
            bump_strength=bump,
            color_a=(*light, 1), color_b=(*dark, 1), snow_top=snow, snow_thresh=.74)

    def lamp(name, rgb, power):
        mat = ws.make_material('RC.A / '+name, (*rgb, 1), .12, .24,
                               emission_color=(*rgb, 1), emission_strength=power)
        mat.cycles.emission_sampling = 'NONE'
        return mat

    # Heavy 1971 weathered bastion concrete with vertical rust/soot streaks
    cement = worn('Board marked concrete', (.31, .29, .25), (.085, .088, .092), 0, 3.2, .52, True, .76, .97)
    nt = cement.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    bc_in = bsdf.inputs['Base Color']
    if bc_in.is_linked:
        prev_out = bc_in.links[0].from_socket
        geom = nt.nodes.new('ShaderNodeNewGeometry')
        mp = nt.nodes.new('ShaderNodeMapping')
        mp.inputs['Scale'].default_value = (2.4, 2.4, 0.26)
        nt.links.new(geom.outputs['Position'], mp.inputs['Vector'])
        ns = nt.nodes.new('ShaderNodeTexNoise')
        ns.inputs['Scale'].default_value = 1.3
        ns.inputs['Detail'].default_value = 5.0
        nt.links.new(mp.outputs['Vector'], ns.inputs['Vector'])
        mr = nt.nodes.new('ShaderNodeMapRange')
        mr.inputs['From Min'].default_value = 0.48
        mr.inputs['From Max'].default_value = 0.78
        mr.inputs['To Min'].default_value = 0.0
        mr.inputs['To Max'].default_value = 0.65
        nt.links.new(ns.outputs['Fac'], mr.inputs['Value'])
        mix_st = nt.nodes.new('ShaderNodeMix')
        mix_st.data_type = 'RGBA'
        mix_st.blend_type = 'MULTIPLY'
        mix_st.inputs['B'].default_value = (0.30, 0.24, 0.20, 1.0)
        nt.links.new(mr.outputs['Result'], mix_st.inputs['Factor'])
        nt.links.new(prev_out, mix_st.inputs['A'])
        nt.links.new(mix_st.outputs['Result'], bc_in)

    p = SimpleNamespace(
        cement=cement,
        frame=worn('Salted olive-grey steel', (.29, .34, .32), (.095, .115, .11), .48, 4.5, .20, True, .48, .84),
        iron=worn('Oxidised iron castings', (.13, .145, .15), (.035, .038, .036), .58, 5.5, .18, True, .50, .86),
        red=worn('Weathered red oxide primer', (.39, .062, .026), (.14, .022, .014), .24, 6.5, .18, True, .62, .92),
        frost=worn('Rime on lip', (.84, .89, .96), (.38, .48, .58), .10, 12, .24, True, .64, .92),
        rail=worn('Chipped ochre enamel', (.56, .26, .045), (.22, .11, .028), .20, 8, .15, True, .56, .88),
        black=metal('Grease and rubber', (.018, .024, .030), .18, .72),
        bright=metal('Aged turned steel', (.48, .51, .52), .74, .38),
        zinc=worn('Weathered galvanised braces', (.28, .33, .36), (.14, .16, .17), .50, 7, .15, True, .46, .80),
        copper=metal('Patina waveguide bronze', (.36, .18, .078), .64, .46),
        ceramic=metal('Aged ivory porcelain', (.64, .60, .48), .06, .34),
        lens=lamp('Quartz flood', (.72, .87, 1), 4),
        sodium=lamp('Service bulbs', (1, .35, .082), 5.5),
        beacon=lamp('Obstruction ruby', (1, .009, .004), 1),
        core=lamp('Hot cathode', (.66, .018, .003), 1),
        rf=lamp('Resonant coils', (.66, .018, .003), 1),
    )
    # Aged, oxidized, frost-kissed 1971 rolled aluminum dish panels (less brand-new mirror sheen)
    p.tiles = [worn('Rolled aluminium %02d' % k, (.64*c, .67*c, .68*c),
                    (.26*c, .29*c, .31*c), .46, 3.2, .068, snow=True, rmin=.38, rmax=.74)
               for k, c in enumerate((0.96, .78, .88, 1.04))]
    return p


def _light(col, parent, name, at, rgb, power, size, target=None, cone=90):
    data = bpy.data.lights.new(name, 'SPOT' if target is not None else 'POINT')
    data.color = rgb
    data.energy = power
    data.shadow_soft_size = size
    ob = _object(col, name, data, parent, at)
    if target is not None:
        ob.rotation_euler = (Vector(target)-Vector(at)).to_track_quat('-Z', 'Y').to_euler()
        data.spot_size = radians(cone)
        data.spot_blend = .68
    return ob


def _foundation(col, root, p):
    # Open stair well cut into every drum, including the footing. No buried treads.
    m = Part()
    half, end = 1.22, -4.78
    for r, lo, hi, mat in (
        (ws.ANTENNA_PEDESTAL_RADIUS, -.30, .52, p.cement), (8.15, .52, .93, p.cement),
        (7.45, .93, 1.12, p.iron), (7.22, 1.12, 3.21, p.cement),
        (7.38, 3.21, 3.32, p.iron), (7.52, 3.32, DECK, p.cement)):
        angle = atan2(half, sqrt(r*r-half*half))
        def plan(z):
            for i in range(121):
                yield polar(r, -pi/2+angle+(tau-2*angle)*i/120, z)
            yield (-half, end, z)
            yield (half, end, z)
        m.solid(mat, plan(lo), plan(hi))

    for i in range(24):
        a = tau*i/24-pi/2
        if i in (0, 19):  # leave the recessed stair and waveguide entry clear
            continue
        m.box(p.cement, polar(7.46, a, 2.125), (.76, .51, 2.39), rz(a))
        m.box(p.iron, polar(7.815, a, 2.74), (.084, .55, .12), rz(a))
        m.box(p.cement, polar(7.69, a, .72), (.86, .74, .40), rz(a))
        for h in (1.42, 2.52):
            m.bolt(p.iron, polar(7.84, a, h), polar(1, a, 0), .065)

    # Two courses of steel handrail and a continuous kickboard.
    rail_r = 7.17
    gap = atan2(half, sqrt(rail_r**2-half**2))
    arc = [polar(rail_r, -pi/2+gap+(tau-2*gap)*k/48, DECK) for k in range(49)]
    for i, foot in enumerate(arc):
        m.tube(p.iron, foot, foot+Z*1.04, .039, 8)
        m.box(p.iron, foot+Z*.035, (.14, .14, .07))
        if i:
            for h, r, mat in ((.10, .061, p.iron), (.56, .026, p.zinc), (1.04, .038, p.rail)):
                m.tube(mat, arc[i-1]+Z*h, foot+Z*h, r, 8)
    m.make(col, 'RC.A / Bastion and parapet', root)

    stairs = Part()
    start, run, rise = -9.2, .207, .18
    for i in range(20):
        y, h = start + (i+.5)*run, (i+1)*rise
        stairs.box(p.iron, (0, y, h-.039), (2.03, run, .078))
        stairs.box(p.rail if i % 5 == 0 else p.zinc, (0, y-run*.43, h-.01),
                   (2.04, .033, .043))
        for dy in (-.032, .03, .09):
            stairs.box(p.zinc, (0, y+dy, h+.004), (2, .012, .011))
    finish = start+20*run
    stairs.box(p.iron, (0, (finish+end)/2, DECK-.07), (2.44, end-finish, .14))
    stairs.box(p.iron, (0, start+.05, .04), (2.28, .24, .08))
    for s in (-1, 1):
        a, b = Vector((s*1.03, start, 0)), Vector((s*1.03, finish, DECK))
        stairs.bar(p.frame, a+Z*.093, b+Z*.093, .14, .217)
        for k in range(6):
            foot = a.lerp(b, k/5)
            stairs.tube(p.iron, foot, foot+Z*1.08, .044)
        for h in (.56, 1.05):
            stairs.tube(p.rail, a+Z*h, b+Z*h, .042)
    stairs.make(col, 'RC.A / Serrated south stair', root)

    port = Vector(ws.WAVEGUIDE_ANTENNA_PORT)
    inward = (port-Vector(ws.WAVEGUIDE_BUNKER_PORT)).normalized()
    side = Z.cross(inward)
    flange = Part()
    flange.bar(p.iron, inward*.135, inward*1.1, .96, .95, side)
    flange.tube(p.copper, inward*.04, inward*.14, .43, 32)
    flange.tube(p.zinc, ORIGIN, inward*.042, .51, 32)
    for i in range(12):
        a = tau*i/12
        flange.bolt(p.bright, .446*(side*cos(a)+Z*sin(a)), -inward, .045)
    flange.make(col, 'RedCoast_WaveguideFlange', None, port)


def _principal(mat):
    return next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')


def _beacons(col, rig, dish, p):
    flash = [(f+i, strength) for f in range(1, END, 36)
             for i, strength in ((0, 1), (7, 1), (10, 19), (14, 28), (19, 2), (25, 1))]
    flash.append((END, 1))
    _key(_principal(p.beacon).inputs['Emission Strength'], 'default_value', flash)
    housing = Part()
    housing.cyl(p.iron, .148, -.04, .064, 16)
    housing.cyl(p.beacon, .116, .065, .33, 20, .098)
    housing.cyl(p.iron, .126, .327, .36, 16)
    for i in range(4):
        offset = polar(.117, tau*i/4, 0)
        housing.tube(p.iron, offset, offset+Z*.34, .011, 6)
    for k, (parent, at) in enumerate(((rig, (-4.0, 0, H+1.53)), (rig, (4.0, 0, H+1.53)),
                                      (dish, (0, -15.42, sag(R))))):
        head = housing.make(col, 'RC.A / Beacon cage', parent, at)
        if k == 2:
            head.rotation_euler.x = radians(90)
        light = _light(col, head, 'RC.A / Aviation pulse', (0, 0, .49),
                       (1, .008, .003), 0, .16)
        _key(light.data, 'energy', [(f, val * 2.65) for f, val in flash])


def _azimuth(col, rig, p):
    m = Part()
    for mat, r, lo, hi in ((p.iron, 4.64, DECK, 3.78), (p.bright, 4.47, 3.78, 3.88),
                           (p.iron, 4.4, 3.88, 4.17), (p.red, 4.48, 4.17, 4.27),
                           (p.frame, 4.67, 4.27, 4.54)):
        m.cyl(mat, r, lo, hi, 128)
    m.ring(p.iron, 4.56, .19, 4.54, 4.61, 128)
    for i in range(144):
        a = tau*i/144
        m.box(p.zinc, polar(4.487, a, 4.015), (.19, .109, .24), rz(a))
        if i % 2 == 0:
            m.bolt(p.bright, polar(4.47, a, 4.61), Z, .067)
    m.make(col, 'RC.A / 144 tooth azimuth race', rig)

    yoke = Part()
    for s in (-1, 1):
        x = s*3.32
        top = Vector((x, 0, H))
        for sign in (-1, 1):
            foot = Vector((x, sign*2.34, 4.54))
            yoke.box(p.iron, foot+Z*.18, (1.22, 1.31, .36))
            yoke.box(p.red, foot+Z*.40, (1.11, 1.12, .13))
            yoke.bar(p.frame, foot, top, .84, .84, X)
            for u in (-1, 1):
                d = X*(.407*u)
                yoke.bar(p.iron, foot+d, top+d, .081, .98, X)
                for i in range(1, 17):
                    t = i/18
                    for dy in (-.32, .32):
                        yoke.bolt(p.zinc, foot.lerp(top, t)+X*(u*.447)+Y*dy, X*u, .043)
            for t in (.17, .59, .88):
                c = foot.lerp(top, t)
                yoke.box(p.red if t == .59 else p.zinc, c, (1.01, 1.047, .19))
            for u in (-1, 1):
                for v in (-1, 1):
                    yoke.bolt(p.bright, foot + Vector((u*.51, v*.50, .47)), Z, .075)
        for i in range(3):
            z = 4.89+i*1.83
            w = (H-z)*2.34/(H-4.54)
            w2 = (H-z-1.83)*2.34/(H-4.54)
            yoke.box(p.iron, (x, 0, z), (.57, 2*w, .27))
            for sign in (-1, 1):
                dx = sign*.135
                yoke.bar(p.zinc, (x+dx, -w*sign, z), (x+dx, w2*sign, z+1.83), .21, .19)
        # Flanged, concentric bearing housings. The outer face carries a bolt circle.
        for mat, r, inner, outer in ((p.iron, 1.19, 2.88, 3.83), (p.red, 1.065, 3.83, 4.02),
                                     (p.iron, .9, 4.02, 4.16), (p.bright, .64, 4.16, 4.24),
                                     (p.iron, .47, 4.24, 4.36), (p.red, .31, 4.36, 4.42)):
            yoke.tube(mat, (s*inner, 0, H), (s*outer, 0, H), r, 48)
        for i in range(20):
            a = tau*i/20
            yoke.bolt(p.bright, (s*4.02, .975*cos(a), H+.975*sin(a)), s*X, .071)
        yoke.box(p.iron, (4*s, 0, H+1.18), (.16, .16, .74))
        # Side catwalks, inspection ladder and shielded amber work lamps.
        yoke.box(p.iron, (s*4.01, 0, 9.98), (1.52, 3.48, .16))
        for j in range(24):
            yoke.box(p.zinc, (s*4.23, j*.14-1.61, 10.078), (1.02, .04, .038))
        for sign in (-1, 1):
            yoke.bar(p.zinc, (x, sign*1.25, 8.38), (s*4.65, sign*1.5, 9.93), .15)
            yoke.box(p.iron, (s*4.22, sign*1.7, 10.56), (.065, .065, 1.15))
            yoke.tube(p.rail, (s*4.74, sign*1.7, 11.13), (s*3.72, sign*1.7, 11.13), .04)
        for j in range(5):
            yoke.tube(p.zinc, (s*4.74, j*.85-1.7, 10), (s*4.74, j*.85-1.7, 11.15), .039, 8)
        for z in (10.61, 11.13):
            yoke.tube(p.rail, (s*4.74, -1.7, z), (s*4.74, 1.7, z), .037)
        for dy in (-.28, .28):
            yoke.tube(p.rail, (s*4.0, dy-2.07, 4.54), (s*4.0, dy-2.07, 11.12), .04)
        for j in range(18):
            z = 4.79+.3*j
            yoke.tube(p.zinc, (s*4, -2.35, z), (s*4, -1.79, z), .033, 8)
        yoke.box(p.iron, (s*4.22, -1.42, 9.84), (.51, .33, .15))
        yoke.box(p.sodium, (s*4.22, -1.42, 9.745), (.36, .22, .055))
        _light(col, rig, 'RC.A / Catwalk worklight', (s*4.22, -1.42, 9.56),
               (1, .36, .105), 98, .21)
        _light(col, rig, 'RC.A / Backframe wash', (s*2.86, -1.7, 10.45),
               (.50, .67, 1), 750, .49, (s*6.9, -1, 20), 83)
    yoke.make(col, 'RC.A / Riveted box girder A frames', rig)


def _elevation(col, rig, pivot, p):
    m = Part()
    m.tube(p.iron, X*-3.35, X*3.35, .73, 48)
    for s in (-1, 1):
        m.tube(p.bright, s*X*2.26, s*X*2.98, .85, 48)
        # Twin counterweight cassettes on an extension of the hub.
        for side in (-1, 1):
            m.bar(p.iron, (s*2.02, 0, 0), (s*1.74, side*1.43-.44, -4.4), .44, .53)
            m.bar(p.frame, (s*1.83, 0, .14), (s*1.56, side*1.54, VERTEX-1.04), .43)
        m.box(p.red, (s*1.64, -.46, -3.93), (1.87, 3.5, .21))
        for i in range(7):
            m.box(p.iron if i != 5 else p.red, (s*1.64, -.46, -4.15-i*.216),
                  (1.86, 3.37, .195))
        for dy in (-1.74, .82):
            m.box(p.zinc, (s*1.64, dy, -4.67), (1.934, .17, 1.74))
        m.tube(p.iron, (s*2.23, -.43, -3.83), (s*2.91, -.43, -3.83), .29, 20)
    m.cyl(p.iron, 1.41, 0, VERTEX-1.19)
    m.cyl(p.red, 1.65, VERTEX-1.38, VERTEX-1.17)
    m.cyl(p.frame, 2.36, VERTEX-1.17, VERTEX-.87)
    m.cyl(p.iron, 1.72, VERTEX-.87, VERTEX-.12, 64, 1.85)
    m.make(col, 'RC.A / Trunnion spider and balance slabs', pivot)

    # With +X as the axle, the downward vertical sweeps through 56 to 34 degrees
    # in these local coordinates. A fixed pinion meshes throughout the entire slew.
    gear = Part()
    def sector_point(a, r, x=0):
        return Vector((x, r*sin(a), -r*cos(a)))
    angles = [radians(-4+2*i) for i in range(50)]
    for a, b in zip(angles, angles[1:]):
        for rad, w, d, mat in ((3.49, .83, .34, p.iron), (3.28, .97, .13, p.red)):
            gear.bar(mat, sector_point(a, rad), sector_point(b, rad), w, d, X)
        gear.bar(p.bright, sector_point(a, 3.64), sector_point(a, 3.79), .77, .068, X)
    for i in range(8):
        a = radians(-4+14*i)
        gear.bar(p.iron, ORIGIN, sector_point(a, 3.41), .57, .19)
        for side in (-1, 1):
            gear.bolt(p.bright, sector_point(a, 3.48, side*.415), X*side, .08)
    gear.make(col, 'RC.A / Elevation bull gear', pivot)
    transmission = Part()
    transmission.box(p.iron, (0, 0, 5.94), (1.38, 1.54, 2.8))
    transmission.box(p.red, (0, 0, 7.27), (1.84, 1.66, .27))
    transmission.tube(p.iron, (-1.3, 0, 7.94), (1.3, 0, 7.94), .54, 32)
    for s in (-1, 1):
        transmission.box(p.iron, (s*.84, 0, 7.71), (.38, 1.16, .91))
        transmission.tube(p.red, X*s*1.19+Z*7.94, X*s*1.51+Z*7.94, .45, 24)
    transmission.make(col, 'RC.A / Elevation drive', rig)

    for s in (-1, 1):
        foot = _object(col, 'RC.A / Clevis', None, rig, (s*2.11, .32, 4.98))
        end = _object(col, 'RC.A / Piston pin', None, pivot, (s*2.66, -.43, -3.83))
        socket = Part()
        socket.box(p.iron, (0, 0, -.23), (.69, .81, .44))
        socket.tube(p.zinc, -.46*X, .46*X, .28, 20)
        socket.make(col, 'RC.A / Jack socket', foot)
        for anchor, target, is_rod in ((foot, end, False), (end, foot, True)):
            jack = Part()
            if is_rod:
                jack.cyl(p.bright, .152, 0, 3.54, 24)
                jack.cyl(p.iron, .205, 0, .44, 24)
            else:
                jack.cyl(p.red, .244, 0, 3.34, 24)
                for h in (.29, .55, 2.87, 3.28):
                    jack.cyl(p.iron, .282, h, h+.128, 24)
                jack.tube(p.copper, (.25, 0, .47), (.25, 0, 3.03), .038)
            ob = jack.make(col, 'RC.A / Hydraulic '+('ram' if is_rod else 'barrel'), anchor)
            track = ob.constraints.new('DAMPED_TRACK')
            track.target = target
            track.track_axis = 'TRACK_Z'


def _reflector(col, dish, p):
    """Cut true paraboloid patches, with turned-down edges over a dark seam bed."""
    pitch = tau/24
    layout = (1.04, 2.55, 4.14, 5.82, 7.58, 9.27, 10.86, 12.47, R)
    splits = (1, 1, 2, 2, 3, 3, 4, 4)
    tile = Part()
    for i, count in enumerate(splits):
        r0, r1 = layout[i]+.017, layout[i+1]-.017
        for j in range(count):
            mat = p.tiles[(3*i+j*j+2*j+i*j) % 4]
            da = (.029 if j == 0 else .015) / r0
            db = (.029 if j == count-1 else .015) / r0
            low, high = pitch*j/count+da, pitch*(j+1)/count-db
            n = max(3, 8//count)
            rows = []
            for k in range(6):
                r = r0+(r1-r0)*k/5
                row = tile.loop(polar(r, low+(high-low)*u/n, sag(r)) for u in range(n+1))
                if rows:
                    tile.stitch(mat, row, rows[-1], True, False)
                rows.append(row)
            boundary = (rows[0][:0:-1] + [row[0] for row in rows[:-1]] +
                        rows[-1][:-1] + [row[-1] for row in rows[:0:-1]])
            underside = tile.loop(Vector(tile.vertices[v])-Z*.054 for v in boundary)
            tile.stitch(p.zinc, underside, boundary)
    panel = tile.make(col, 'RC.A / 20 spun aluminium panels', dish)
    _repeat(panel, 24)
    # Vary the alloys per sector without copying vertex buffers.
    for k, ob in enumerate(o for o in col.objects if o.data == panel.data):
        for slot in ob.material_slots:
            if slot.material in p.tiles:
                alt = p.tiles[(p.tiles.index(slot.material)+k*3+k//5) % 4]
                slot.link = 'OBJECT'
                slot.material = alt

    skin = Part()
    prev = None
    for k in range(41):
        r = 1.0+(R-1.0)*k/40
        row = skin.loop(polar(r, pitch*j/12, sag(r)-.078) for j in range(13))
        if prev:
            skin.stitch(p.iron, row, prev, True, False)
        prev = row
    _repeat(skin.make(col, 'RC.A / Reflector backing', dish), 24)

    lip = Part()
    h = sag(R)
    lip.ring(p.frame, R+.064, .083, h-.56, h+.044, 192)
    lip.ring(p.iron, R+.131, .213, h-.45, h-.35, 192)
    lip.ring(p.zinc, R+.11, .163, h-.015, h+.076, 192)
    # Scalloped frost follows the tilted perimeter rather than covering the aperture.
    outer, inner = [], []
    for i in range(384):
        a = tau*i/384
        w = .112 + .041*sin(17*a)+.034*cos(37*a)+.044*cos(57*a)+.105*(1+sin(a))
        inner.append(polar(R-w, a, sag(R-w)+.025))
        outer.append(polar(R+.104, a, h+.095+.012*sin(67*a)))
    lip.stitch(p.frost, lip.loop(outer), lip.loop(inner), True)
    lip.cyl(p.iron, 1.09, -.16, .04)
    lip.cyl(p.zinc, .95, .04, .15)
    lip.cyl(p.copper, .71, .15, .21)
    lip.cyl(p.black, .57, .21, .27)
    lip.torus(p.rf, .51, .045, .275)
    for i in range(16):
        lip.bolt(p.bright, polar(.833, tau*i/16, .15), Z, .047)
    lip.make(col, 'RC.A / Rolled rim and focal return', dish)
    return sum(splits)*24


def _backframe(col, dish, p):
    m = Part()
    pitch = tau/24
    stations = ((2.06, 1.14), (4.95, 1.61), (8.18, 1.49), (11.23, 1.08), (14, .53))
    upper = [Vector((r, 0, sag(r)-.185)) for r, d in stations]
    lower = [Vector((r, 0, sag(r)-d)) for r, d in stations]
    for k, (u, v) in enumerate(zip(upper, lower)):
        m.bar(p.iron, v, u, .162, .15, Y)
        m.box(p.red if k % 2 == 1 else p.iron, v, (.355, .32, .225))
        m.bolt(p.bright, v-.113*Z, -Z, .079)
        if not k:
            continue
        # Warren web between the two radial chords, with circumferential X bracing.
        a, b = upper[k-1], lower[k-1]
        m.bar(p.zinc, a, u, .182, .161, Y)
        m.bar(p.frame, b, v, .222 if k < 4 else .175, .174, Y)
        for i in range(4):
            left, right = (a.lerp(u, i/4), b.lerp(v, (i+1)/4)) if i % 2 == 0 else (
                b.lerp(v, i/4), a.lerp(u, (i+1)/4))
            m.tube(p.zinc, left, right, .061, 8)
        m.tube(p.zinc, b, rz(pitch) @ v, .057, 8)
        m.tube(p.zinc, v, rz(pitch) @ b, .057, 8)
        for j in range(3):
            start = rz(pitch*j/3) @ v
            stop = rz(pitch*(j+1)/3) @ v
            m.bar(p.frame, start, stop, .176, .152, Z)
        m.tube(p.iron, u, rz(pitch) @ v, .067, 8)
        m.tube(p.zinc, v, rz(pitch) @ u, .055, 8)
        m.tube(p.iron, u, rz(pitch) @ u, .078, 8)
    for j in range(3):
        a = pitch*j/3
        m.bolt(p.bright, polar(R+.133, a, sag(R)-.399), polar(1, a, 0))
    _repeat(m.make(col, 'RC.A / Deep lattice rib and ring bay', dish), 24)

    # Insulated cable runs over the rear chords. Red clamps keep them off the web.
    harness = Part()
    for k, b in enumerate(lower):
        harness.box(p.red, b-Z*.176, (.13, .41, .211))
        if k:
            for dy in (-.108, .108):
                offset = Vector((0, dy, -.212))
                harness.tube(p.black if dy < 0 else p.copper, lower[k-1]+offset, b+offset, .056, 8)
    _repeat(harness.make(col, 'RC.A / Waveguide runs', dish), 4)


def _rim_equipment(col, dish, p):
    lamp = Part()
    h = sag(R)
    pos = Vector((13.85, 0, h+1.04))
    direction = (Z*.38-pos).normalized()
    lamp.bar(p.iron, (14.05, 0, h-.31), (14.05, 0, h+1.12), .113)
    lamp.bar(p.zinc, (13.59, 0, sag(13.59)), (14.05, 0, h+.86), .071)
    lamp.tube(p.iron, pos-direction*.27, pos+direction*.10, .158, 20, .279)
    lamp.tube(p.lens, pos+direction*.10, pos+direction*.128, .232, 20)
    _repeat(lamp.make(col, 'RC.A / Aperture flood housing', dish), 4, pi/4)
    for i in range(4):
        _light(col, dish, 'RC.A / Grazing aperture flood',
               rz(pi/4+i*pi/2) @ (pos+direction*.42), (.68, .81, 1), 980, .34, (0, 0, .17), 87)

    tips = Part()
    for i in range(8):
        a = tau*i/8
        start = polar(R, a, h)
        tip = polar(15.42 if i == 6 else 14.73, a, h)
        tips.tube(p.iron, start, tip, .084, 12, .044)
        if i != 6:
            tips.tube(p.bright, tip, tip+Z*.94, .046, 10, .009)
        tips.tube(p.red, start, start+polar(.24, a, 0), .092)
    tips.make(col, 'RC.A / Lightning arrestors', dish)


def _feed(col, dish, p):
    leg = Part()
    a = Vector((8.2, 0, sag(8.2)))
    b = Vector((.565, 0, F-.09))
    normal = Y.cross((b-a).normalized())
    leg.tube(p.iron, a-Z*.132, a+Z*.22, .48, 24)
    leg.tube(p.red, a+Z*.21, a+Z*.27, .414, 24)
    for j in range(8):
        leg.bolt(p.bright, a+polar(.325, tau*j/8, .27), Z, .05)
    a += Z*.24
    for sign in (-1, 1):
        start, stop = a+Y*sign*.284, b+Y*sign*.14
        leg.tube(p.frame, start, stop, .103, 12, .076)
        for k in range(8):
            i, j = k/8, (k+1)/8
            apex = (a+normal*.40).lerp(b+normal*.18, i if k % 2 else j)
            leg.tube(p.zinc, start.lerp(stop, j if k % 2 else i), apex, .038, 8)
    leg.tube(p.iron, a+normal*.40, b+normal*.18, .091)
    leg.tube(p.copper, a+normal*.23, b+normal*.08, .055)
    for k in range(9):
        c = a.lerp(b, k/8)
        d = Y*(.284-.144*k/8)
        leg.tube(p.zinc, c-d, c+d, .046, 8)
        if k:
            sign = 1 if k % 2 else -1
            leg.tube(p.zinc, c+d*sign, a.lerp(b, (k-1)/8)-(d+.018*Y)*sign, .042, 8)
    _repeat(leg.make(col, 'RC.A / Triangular feed boom', dish), 4, pi/4)

    horn = Part()
    horn.cyl(p.copper, .84, -1.48, -.75, 48, .39)
    horn.cyl(p.black, .749, -1.501, -1.48)
    horn.ring(p.zinc, .91, .142, -1.52, -1.39)
    horn.cyl(p.iron, .46, -.77, .63)
    horn.cyl(p.iron, .733, -.23, .12)
    horn.cyl(p.red, .768, -.13, .014)
    horn.cyl(p.copper, .443, .56, .86)
    horn.cyl(p.iron, .356, .83, 1.02, 48, .26)
    for k in range(6):
        z = -.755+.082*k
        horn.cyl(p.zinc, .591, z, z+.038)
    for k in range(3):
        horn.torus(p.ceramic, .479, .064, .181+.146*k, 48)
    for i in range(16):
        a = tau*i/16
        horn.bolt(p.bright, polar(.67, a, .12), Z, .044)
        horn.box(p.iron, polar(.51, a, .646), (.188, .049, .264), rz(a))
    horn.make(col, 'RC.A / Corrugated microwave horn', dish, Z*F)

    rings = Part()
    for r, height in ((.52, -1.523), (.86, -1.54), (.728, .115), (.444, .814)):
        rings.torus(p.rf, r, .041, height, 56)
    rings.make(col, 'RC.A / Resonant feed rings', dish, Z*F)
    core = Part()
    core.cyl(p.core, .354, -1.564, -1.5, 32)
    core.cyl(p.core, .237, 1.005, 1.245, 32, .154)
    core.torus(p.core, .504, .064, .391, 48)
    core.make(col, 'RedCoast_EmitterCore', dish, Z*F)


def _plasma(name, color, envelope, edge_power, axial_fade=True):
    """Add radiance to a transparent ray. Soft chords and axial falloff have no opaque caps."""
    mat = bpy.data.materials.new('RC.A / '+name)
    mat.use_nodes = True
    mat.cycles.emission_sampling = 'NONE'
    graph = mat.node_tree
    graph.nodes.clear()

    def node(kind, x, y):
        n = graph.nodes.new('ShaderNode'+kind)
        n.location = (x, y)
        return n

    link = graph.links.new
    layer = node('LayerWeight', -960, 380)
    layer.inputs['Blend'].default_value = .5
    facing = node('Math', -760, 380)
    facing.operation = 'SUBTRACT'
    facing.inputs[0].default_value = 1
    link(layer.outputs['Facing'], facing.inputs[1])
    soft = node('Math', -580, 380)
    soft.operation = 'POWER'
    soft.inputs[1].default_value = edge_power
    link(facing.outputs[0], soft.inputs[0])
    profile = soft.outputs[0]
    if axial_fade:
        tex = node('TexCoord', -960, 80)
        split = node('SeparateXYZ', -760, 80)
        link(tex.outputs['Generated'], split.inputs[0])
        ramp = node('ValToRGB', -540, 72)
        ramp.color_ramp.interpolation = 'EASE'
        ramp.color_ramp.elements[0].color = (0, 0, 0, 1)
        ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
        for position, strength in ((.003, 1), (.42, .87), (.81, .25)):
            ramp.color_ramp.elements.new(position).color = (strength, strength, strength, 1)
        link(split.outputs['Z'], ramp.inputs[0])
        fade = node('Math', -250, 390)
        fade.operation = 'MULTIPLY'
        link(profile, fade.inputs[0])
        link(ramp.outputs[0], fade.inputs[1])
        profile = fade.outputs[0]
    power = node('Math', -42, 375)
    power.operation = 'MULTIPLY'
    link(profile, power.inputs[0])
    _key(power.inputs[1], 'default_value', envelope)
    emission = node('Emission', 162, 310)
    emission.inputs['Color'].default_value = (*color, 1)
    link(power.outputs[0], emission.inputs['Strength'])
    clear = node('BsdfTransparent', 160, 90)
    add = node('AddShader', 390, 270)
    link(clear.outputs[0], add.inputs[0])
    link(emission.outputs[0], add.inputs[1])
    link(add.outputs[0], node('OutputMaterial', 600, 270).inputs['Surface'])
    return mat


def _radiance(ob):
    # Avoid stochastic mesh-light noise in mist. Local luminaires supply the bounce.
    ob.visible_diffuse = False
    ob.visible_shadow = False
    ob.visible_volume_scatter = False


def _transmission(col, dish, p):
    colors = [(START, (.61, .009, .002, 1)), (CHARGE, (.61, .009, .002, 1)),
              (155, (1, .175, .012, 1)), (FIRE, (1, .72, .355, 1)),
              (180, (1, .57, .191, 1)), (END, (1, .61, .21, 1))]
    for mat in (p.core, p.rf):
        shader = _principal(mat)
        _key(shader.inputs['Emission Color'], 'default_value', colors)
        levels = [(START, 1), (CHARGE, 1)]
        if mat == p.rf:
            levels += [(143, 6), (146, 3), (153, 18), (156, 9), (163, 35), (166, 19)]
        else:
            levels += [(152, 8), (163, 30)]
        _key(shader.inputs['Emission Strength'], 'default_value',
             levels + [(FIRE, 55), (180, 39), (END, 46)])

    feedback = _plasma('Resonance column', (1, .262, .034),
                       [(START, 0), (CHARGE, 0), (151, .49), (158, .26),
                        (166, 2.5), (FIRE, 5), (180, 1.8), (END, 2.1)], 5)
    m = Part()
    m.tube(feedback, Z*.27, Z*(F-1.54), .177, 32, .36, caps=False)
    _radiance(m.make(col, 'RC.A / Pump glow', dish))

    group = _object(col, 'RedCoast_BeamGroup', None, dish, Z*(F+1.16))
    small, full = (.0001,)*3, (1,)*3
    _key(group, 'scale', [(START, small), (CHARGE, small), (FIRE-1, small),
                          (FIRE, full), (END, full)])
    for name, color, radius, strength, softness in (
        ('White gold beam', (1, .833, .48), .144, 36, 1.3),
        ('Amber corona', (1, .253, .026), .53, 3.4, 3.8),
        ('Ionisation fringe', (.30, .76, 1), 1.06, .235, 5.2)):
        mat = _plasma(name, color,
                      [(START, 0), (FIRE-1, 0), (FIRE, strength*1.65),
                       (177, strength), (END, strength)], softness)
        beam = Part()
        beam.tube(mat, ORIGIN, Z*260, radius, 48, caps=False)
        _radiance(beam.make(col, 'RC.A / '+name, group))

    for i, t in enumerate((FIRE, 196, 223, 251)):
        wave = _plasma('Pulse %d' % (i+1), (1, .52, .18),
                       [(t-1, 0), (t+1, 6.4), (t+9, 2.7), (t+26, .84),
                        (t+37, .27 if i == 3 else 0)], 1.7, False)
        m = Part()
        m.torus(wave, 1, .025, 0, 96)
        ob = m.make(col, 'RC.A / Travelling front %d' % (i+1), group)
        _radiance(ob)
        _key(ob, 'location', [(t, .08), (t+37, 146)], 2)
        _key(ob, 'scale', [(t-1, small), (t, (.43, .43, 1.6)),
                           (t+8, (2.1, 2.1, 3)), (t+37, (5.6, 5.6, 4.7))])
        for curve in ob.animation_data.action.fcurves:
            if curve.data_path == 'location':
                for point in curve.keyframe_points:
                    point.interpolation = 'LINEAR'

    # Separate physical sources keep the beam readable even at low Cycles sample counts.
    for name, pos, target, radius, watts, warmup in (
        ('Feed spill', Z*(F-1.99), None, .62, 2150, 106),
        ('Reflector flash', Z*(F-1.94), ORIGIN, .81, 9850, 260),
        ('Forward arc', Z*(F+1.64), None, .43, 2450, 0),
        ('Apron bounce', (0, R-.84, sag(R)-2.02), None, 1.22, 920, 0)):
        ob = _light(col, dish, 'RC.A / '+name, pos, (1, .46, .153), 0, radius, target, 145)
        _key(ob.data, 'energy', [(START, 0), (CHARGE, 0), (FIRE-1, warmup),
                                (FIRE, watts*1.52), (180, watts), (END, watts*1.04)])


def _slew(pivot):
    lo = radians(ws.ANTENNA_ELEV_START_DEG-90)
    hi = radians(ws.ANTENNA_ELEV_END_DEG-90)
    lock = ws.ANTENNA_SLEW_END_FRAME
    _key(pivot, 'rotation_euler', [(START, lo), (lock, hi), (END, hi)], 0)
    # Horizontal Bezier tangents and equally spaced handles give exact smoothstep.
    curve = pivot.animation_data.action.fcurves[0]
    for pt in curve.keyframe_points:
        f, v = pt.co
        pt.interpolation = 'BEZIER'
        pt.handle_left_type = pt.handle_right_type = 'FREE'
        pt.handle_left = (f-(lock-START)/3, v)
        pt.handle_right = (f+(lock-START)/3, v)
    curve.update()


def build() -> dict:
    """Create the antenna, complete mechanical animation and keyed RF lighting."""
    scene = bpy.context.scene
    col = ws.ensure_collection('RedCoast_Antenna')
    scene.frame_start, scene.frame_end = START, END
    scene.render.fps = ws.FPS
    p = _palette()
    site = _object(col, 'RedCoast_Pedestal', None, None, ws.ANTENNA_CENTER)
    rig = _object(col, 'RedCoast_AzimuthRig', None, site)
    # Navigation azimuth increases clockwise from north, Blender +Z is CCW.
    rig.rotation_euler.z = -radians(ws.ANTENNA_AZIMUTH_DEG)
    pivot = _object(col, 'RedCoast_DishPivot', None, rig, Z*H)
    dish = _object(col, 'RedCoast_ReflectorVertex', None, pivot, Z*VERTEX)
    _foundation(col, site, p)
    _azimuth(col, rig, p)
    _elevation(col, rig, pivot, p)
    panel_count = _reflector(col, dish, p)
    _backframe(col, dish, p)
    _rim_equipment(col, dish, p)
    _feed(col, dish, p)
    _beacons(col, rig, dish, p)
    _transmission(col, dish, p)
    _slew(pivot)
    scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)

    meshes = [o.data for o in col.objects if o.type == 'MESH']
    return {
        'collection': col.name,
        'objects': len(col.objects),
        'meshes': len(set(meshes)),
        'materials': len({m for mesh in meshes for m in mesh.materials}),
        'lights': sum(o.type == 'LIGHT' for o in col.objects),
        'polygons': sum(len(mesh.polygons) for mesh in meshes),
        'unique_polygons': sum(len(mesh.polygons) for mesh in set(meshes)),
        'panels': panel_count,
        'pivot': tuple(ws.ANTENNA_PIVOT),
        'focal_length_m': F,
        'rim_depth_m': sag(R),
        'slew': [START, ws.ANTENNA_SLEW_END_FRAME],
        'charge': [CHARGE, FIRE],
        'beam': [FIRE, END],
    }
