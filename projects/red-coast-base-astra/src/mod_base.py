"""Red Coast, 1971. Site buildings, transport and utilities in metres."""
from math import ceil, cos, cosh, pi, radians, sin, sqrt

import bpy
from mathutils import Matrix, Vector
import world_spec as W


Z = Vector((0, 0, 1))
X = Vector((1, 0, 0))
Y = Vector((0, 1, 0))
TAU = 2 * pi


def _object(name, data=None, loc=(0, 0, 0), parent=None):
    obj = bpy.data.objects.new(name, data)
    _collection.objects.link(obj)
    obj.parent = parent
    obj.location = loc
    if data is None:
        obj.empty_display_size = .2
    return obj


def _basis(start, end):
    axis = (Vector(end) - Vector(start)).normalized()
    side = (Z.cross(axis) if abs(axis.z) < .9999 else Y.cross(axis)).normalized()
    return side, axis.cross(side)


class _Mesh:
    """Batch static components by assembly so even the fence needs few objects."""

    def __init__(self):
        self.verts, self.faces, self.ids = [], [], []
        self.mats = {}

    def face(self, mat, indices):
        self.faces.append(tuple(indices))
        self.ids.append(self.mats.setdefault(mat, len(self.mats)))

    def loft(self, mat, sections, caps=True, closed=False):
        # Each section winds counterclockwise looking back along the path.
        first = len(self.verts)
        n = len(sections[0])
        for section in sections:
            self.verts.extend(section)
        end = len(self.verts) - n
        if caps:
            self.face(mat, reversed(range(first, first + n)))
            self.face(mat, range(end, end + n))
        for a in range(first, end + int(closed), n):
            b = first if a == end else a + n
            for i in range(n):
                j = (i + 1) % n
                self.face(mat, (a+i, a+j, b+j, b+i))

    def rect(self, mat, start, end, u, v, top=None):
        def section(center, a, b):
            c = Vector(center)
            a, b = Vector(a)*.5, Vector(b)*.5
            return [c-a-b, c+a-b, c+a+b, c-a+b]
        self.loft(mat, [section(start, u, v), section(end, *(top or (u, v)))])

    def box(self, mat, c, dimensions):
        w, d, h = dimensions
        v = Vector(c)
        self.rect(mat, v-Z*h*.5, v+Z*h*.5, X*w, Y*d)

    def span(self, mat, x0, x1, y0, y1, z0, z1):
        assert x1 > x0 and y1 > y0 and z1 > z0
        self.rect(mat, ((x0+x1)/2, (y0+y1)/2, z0),
                  ((x0+x1)/2, (y0+y1)/2, z1), X*(x1-x0), Y*(y1-y0))

    def bar(self, mat, a, b, w, d=None):
        u, v = _basis(a, b)
        self.rect(mat, a, b, u*w, v*(d or w))

    def rod(self, mat, a, b, r, n=12, r2=None):
        a, b = Vector(a), Vector(b)
        u, v = _basis(a, b)
        ring = [u*cos(TAU*i/n) + v*sin(TAU*i/n) for i in range(n)]
        self.loft(mat, [[a+t*r for t in ring], [b+t*(r2 or r) for t in ring]])

    def pipe(self, mat, points, radius, n=8):
        for a, b in zip(points, points[1:]):
            self.rod(mat, a, b, radius, n)

    def tube(self, mat, a, b, outside, inside, n=24):
        a, b = Vector(a), Vector(b)
        u, v = _basis(a, b)
        ring = [u*cos(TAU*i/n) + v*sin(TAU*i/n) for i in range(n)]
        self.loft(mat, [[p+t*r for t in ring] for p, r in
                        ((a, outside), (b, outside), (b, inside), (a, inside))],
                  caps=False, closed=True)

    def finish(self, name, parent=None, bevel=0, local=False):
        data = bpy.data.meshes.new(name)
        # Building coordinates are absolute. Vehicle and moving lamp use local axes.
        origin = parent.location if parent and not local else Vector()
        data.from_pydata([Vector(p) - origin for p in self.verts], [], self.faces)
        for mat in self.mats:
            data.materials.append(_m[mat])
        data.polygons.foreach_set("material_index", self.ids)
        data.update()
        obj = _object(name, data, parent=parent)
        if bevel:
            mod = obj.modifiers.new("Worn edges", 'BEVEL')
            mod.width, mod.segments, mod.limit_method = bevel, 3, 'ANGLE'
            mod.harden_normals = True
        return obj


def _kelvin(k):
    # Planckian locus, CIE 1931 xy -> linear sRGB, normalized for lamp power.
    x = (-.2661239e9/k**3 - .234358e6/k**2 + .8776956e3/k + .179910
         if k < 4000 else -3.0258469e9/k**3 + 2.1070379e6/k**2 + .2226347e3/k + .24039)
    y = (-.9549476*x**3 - 1.37418593*x*x + 2.09137015*x - .16748867
         if k < 4000 else 3.081758*x**3 - 5.8733867*x*x + 3.75112997*x - .37001483)
    a, b = x/y, (1-x-y)/y
    rgb = (3.2406*a-1.5372-.4986*b, -.9689*a+1.8758+.0415*b, .0557*a-.204+1.057*b)
    return tuple(max(c, 0)/max(rgb) for c in rgb)


def _light(name, kind, loc, watts, k, radius, target=None, angle=60, parent=None):
    data = bpy.data.lights.new("RCB " + name, kind)
    data.energy = watts
    data.color = _kelvin(k) if isinstance(k, int) else k
    if isinstance(k, int):
        data["kelvin"] = k
    if kind == 'AREA':
        data.shape, data.size = 'DISK', radius
    else:
        data.shadow_soft_size = radius
    if kind == 'SPOT':
        data.spot_size, data.spot_blend = radians(angle), .55
    obj = _object("RCB " + name, data, loc, parent)
    if target is not None:
        obj.rotation_euler = (Vector(target)-Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    return obj


def _bunker_plaster_1971(mat):
    """1971 Greater Khingan aged bunker wall: spalling lime plaster exposing old red brick,
    faded army-green lower dado skirt (Z < 1.45m), vertical rain/soot streaks, and top snow."""
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')

    geom = nt.nodes.new('ShaderNodeNewGeometry')
    sep_pos = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(geom.outputs['Position'], sep_pos.inputs['Vector'])

    # 1. Macro weathering noise (plaster blotches) + micro grain
    n_macro = nt.nodes.new('ShaderNodeTexNoise')
    n_macro.inputs['Scale'].default_value = 0.65
    n_macro.inputs['Detail'].default_value = 6.0
    n_macro.inputs['Roughness'].default_value = 0.68
    nt.links.new(geom.outputs['Position'], n_macro.inputs['Vector'])

    n_micro = nt.nodes.new('ShaderNodeTexNoise')
    n_micro.inputs['Scale'].default_value = 5.5
    n_micro.inputs['Detail'].default_value = 8.0
    n_micro.inputs['Roughness'].default_value = 0.72
    nt.links.new(geom.outputs['Position'], n_micro.inputs['Vector'])

    # Base aged lime plaster color (dirty warm grey-ochre, weathered and uneven)
    mix_plaster = nt.nodes.new('ShaderNodeMix')
    mix_plaster.data_type = 'RGBA'
    mix_plaster.inputs['A'].default_value = (0.34, 0.31, 0.26, 1.0)
    mix_plaster.inputs['B'].default_value = (0.14, 0.135, 0.12, 1.0)
    nt.links.new(n_macro.outputs['Fac'], mix_plaster.inputs['Factor'])

    # 2. Underlying old red brick (world-projected X+Y vs Z) exposed where plaster spalls
    comb_brick = nt.nodes.new('ShaderNodeCombineXYZ')
    add_xy = nt.nodes.new('ShaderNodeMath')
    add_xy.operation = 'ADD'
    nt.links.new(sep_pos.outputs['X'], add_xy.inputs[0])
    nt.links.new(sep_pos.outputs['Y'], add_xy.inputs[1])
    nt.links.new(add_xy.outputs['Value'], comb_brick.inputs['X'])
    nt.links.new(sep_pos.outputs['Z'], comb_brick.inputs['Y'])

    brick = nt.nodes.new('ShaderNodeTexBrick')
    brick.offset = 0.5
    brick.inputs['Color1'].default_value = (0.21, 0.058, 0.036, 1.0)
    brick.inputs['Color2'].default_value = (0.125, 0.038, 0.025, 1.0)
    brick.inputs['Mortar'].default_value = (0.19, 0.175, 0.15, 1.0)
    brick.inputs['Scale'].default_value = 3.2
    brick.inputs['Mortar Size'].default_value = 0.024
    brick.inputs['Mortar Smooth'].default_value = 0.25
    brick.inputs['Brick Width'].default_value = 0.50
    brick.inputs['Row Height'].default_value = 0.20
    nt.links.new(comb_brick.outputs['Vector'], brick.inputs['Vector'])

    # Spall mask: where macro noise > 0.61 plaster has peeled away exposing red brick
    spall_mask = nt.nodes.new('ShaderNodeMapRange')
    spall_mask.inputs['From Min'].default_value = 0.58
    spall_mask.inputs['From Max'].default_value = 0.67
    spall_mask.inputs['To Min'].default_value = 0.0
    spall_mask.inputs['To Max'].default_value = 0.92
    nt.links.new(n_macro.outputs['Fac'], spall_mask.inputs['Value'])

    mix_spall = nt.nodes.new('ShaderNodeMix')
    mix_spall.data_type = 'RGBA'
    nt.links.new(spall_mask.outputs['Result'], mix_spall.inputs['Factor'])
    nt.links.new(mix_plaster.outputs['Result'], mix_spall.inputs['A'])
    nt.links.new(brick.outputs['Color'], mix_spall.inputs['B'])

    # 3. Classic 1969-1971 faded army-green dado wall skirt (Z < 1.45m, chipped edge)
    z_jitter = nt.nodes.new('ShaderNodeMath')
    z_jitter.operation = 'ADD'
    mul_j = nt.nodes.new('ShaderNodeMath')
    mul_j.operation = 'MULTIPLY'
    mul_j.inputs[1].default_value = 0.22
    nt.links.new(n_micro.outputs['Fac'], mul_j.inputs[0])
    nt.links.new(sep_pos.outputs['Z'], z_jitter.inputs[0])
    nt.links.new(mul_j.outputs['Value'], z_jitter.inputs[1])

    dado_mask = nt.nodes.new('ShaderNodeMapRange')
    dado_mask.inputs['From Min'].default_value = 1.42
    dado_mask.inputs['From Max'].default_value = 1.62
    dado_mask.inputs['To Min'].default_value = 0.86
    dado_mask.inputs['To Max'].default_value = 0.0
    nt.links.new(z_jitter.outputs['Value'], dado_mask.inputs['Value'])

    dado_col = nt.nodes.new('ShaderNodeMix')
    dado_col.data_type = 'RGBA'
    dado_col.inputs['A'].default_value = (0.068, 0.118, 0.072, 1.0)
    dado_col.inputs['B'].default_value = (0.036, 0.058, 0.040, 1.0)
    nt.links.new(n_micro.outputs['Fac'], dado_col.inputs['Factor'])

    mix_dado = nt.nodes.new('ShaderNodeMix')
    mix_dado.data_type = 'RGBA'
    nt.links.new(dado_mask.outputs['Result'], mix_dado.inputs['Factor'])
    nt.links.new(mix_spall.outputs['Result'], mix_dado.inputs['A'])
    nt.links.new(dado_col.outputs['Result'], mix_dado.inputs['B'])

    # 4. Vertical rain, rust & soot runoff streaks + ground splash darkening
    mp_streak = nt.nodes.new('ShaderNodeMapping')
    mp_streak.inputs['Scale'].default_value = (2.6, 2.6, 0.24)
    nt.links.new(geom.outputs['Position'], mp_streak.inputs['Vector'])
    n_streak = nt.nodes.new('ShaderNodeTexNoise')
    n_streak.inputs['Scale'].default_value = 1.2
    n_streak.inputs['Detail'].default_value = 5.0
    nt.links.new(mp_streak.outputs['Vector'], n_streak.inputs['Vector'])

    streak_fac = nt.nodes.new('ShaderNodeMapRange')
    streak_fac.inputs['From Min'].default_value = 0.48
    streak_fac.inputs['From Max'].default_value = 0.78
    streak_fac.inputs['To Min'].default_value = 0.0
    streak_fac.inputs['To Max'].default_value = 0.65
    nt.links.new(n_streak.outputs['Fac'], streak_fac.inputs['Value'])

    mix_streak = nt.nodes.new('ShaderNodeMix')
    mix_streak.data_type = 'RGBA'
    mix_streak.blend_type = 'MULTIPLY'
    mix_streak.inputs['B'].default_value = (0.28, 0.24, 0.21, 1.0)
    nt.links.new(streak_fac.outputs['Result'], mix_streak.inputs['Factor'])
    nt.links.new(mix_dado.outputs['Result'], mix_streak.inputs['A'])

    # Ground snow-splash / damp grime near Z=0..0.48m
    splash = nt.nodes.new('ShaderNodeMapRange')
    splash.inputs['From Min'].default_value = 0.05
    splash.inputs['From Max'].default_value = 0.55
    splash.inputs['To Min'].default_value = 0.62
    splash.inputs['To Max'].default_value = 0.0
    nt.links.new(sep_pos.outputs['Z'], splash.inputs['Value'])

    mix_splash = nt.nodes.new('ShaderNodeMix')
    mix_splash.data_type = 'RGBA'
    mix_splash.blend_type = 'MULTIPLY'
    mix_splash.inputs['B'].default_value = (0.32, 0.30, 0.28, 1.0)
    nt.links.new(splash.outputs['Result'], mix_splash.inputs['Factor'])
    nt.links.new(mix_streak.outputs['Result'], mix_splash.inputs['A'])

    # 5. Top-face snow accumulation
    sep_n = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(geom.outputs['Normal'], sep_n.inputs['Vector'])
    snow_ramp = nt.nodes.new('ShaderNodeMapRange')
    snow_ramp.inputs['From Min'].default_value = 0.70
    snow_ramp.inputs['From Max'].default_value = 0.88
    snow_ramp.inputs['To Min'].default_value = 0.0
    snow_ramp.inputs['To Max'].default_value = 0.88
    nt.links.new(sep_n.outputs['Z'], snow_ramp.inputs['Value'])

    mix_snow = nt.nodes.new('ShaderNodeMix')
    mix_snow.data_type = 'RGBA'
    mix_snow.inputs['B'].default_value = (0.85, 0.89, 0.95, 1.0)
    nt.links.new(snow_ramp.outputs['Result'], mix_snow.inputs['Factor'])
    nt.links.new(mix_splash.outputs['Result'], mix_snow.inputs['A'])
    nt.links.new(mix_snow.outputs['Result'], bsdf.inputs['Base Color'])

    # Heavy matte roughness (0.80 - 0.97)
    mr_rough = nt.nodes.new('ShaderNodeMapRange')
    mr_rough.inputs['From Min'].default_value = 0.25
    mr_rough.inputs['From Max'].default_value = 0.75
    mr_rough.inputs['To Min'].default_value = 0.78
    mr_rough.inputs['To Max'].default_value = 0.97
    nt.links.new(n_micro.outputs['Fac'], mr_rough.inputs['Value'])
    nt.links.new(mr_rough.outputs['Result'], bsdf.inputs['Roughness'])

    # Combined bump: plaster relief + exposed brick mortar depth
    mul_b = nt.nodes.new('ShaderNodeMath')
    mul_b.operation = 'MULTIPLY'
    nt.links.new(brick.outputs['Fac'], mul_b.inputs[0])
    nt.links.new(spall_mask.outputs['Result'], mul_b.inputs[1])
    add_b = nt.nodes.new('ShaderNodeMath')
    add_b.operation = 'ADD'
    nt.links.new(n_micro.outputs['Fac'], add_b.inputs[0])
    nt.links.new(mul_b.outputs['Value'], add_b.inputs[1])

    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.38
    bump.inputs['Distance'].default_value = 0.05
    nt.links.new(add_b.outputs['Value'], bump.inputs['Height'])
    nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    return mat


def _materials():
    def mat(key, color, metal=0, rough=.65, glow=0):
        rgba = (*color, 1.)
        _m[key] = W.make_material("RCB / "+key, rgba, metal, rough,
                                  emission_color=rgba, emission_strength=glow)
        return _m[key]

    def weather(key, a, b, scale, metal=0, snow=False, rmin=0.62, rmax=0.94, bump=0.22):
        W.add_noise_weathering(mat(key, a, metal), scale=scale, detail=6,
                               rough_min=rmin, rough_max=rmax, bump_strength=bump,
                               color_a=(*a, 1.), color_b=(*b, 1.), snow_top=snow)

    # Heavily aged 1971 plaster-over-brick bunker walls with green dado skirt
    _bunker_plaster_1971(mat('cast', (.26, .24, .21), 0, .88))
    weather('edge', (.19, .18, .165), (.085, .085, .082), 3.6, snow=True, rmin=.74, rmax=.96, bump=.34)
    weather('steel', (.045, .058, .062), (.16, .135, .11), 5.5, .58, snow=True, rmin=.48, rmax=.86, bump=.18)
    weather('zinc', (.14, .16, .175), (.34, .37, .38), 9, .62, rmin=.45, rmax=.82, bump=.14)
    weather('khaki', (.052, .062, .028), (.145, .17, .072), 4.5, .22, rmin=.62, rmax=.90, bump=.16)
    weather('canvas', (.055, .060, .038), (.20, .185, .102), 11, rmin=.78, rmax=.96, bump=.26)
    weather('wood', (.11, .055, .025), (.36, .21, .09), 8.5, rmin=.74, rmax=.95, bump=.28)
    weather('snow', (.61, .72, .84), (.93, .968, 1), 6, rmin=.68, rmax=.88, bump=.15)
    weather('brick', (.22, .065, .038), (.095, .032, .020), 10, snow=True, rmin=.76, rmax=.96, bump=.32)
    # 1970s faded army-green painted timber/iron window frames & industrial lampshades
    weather('muntin', (.075, .145, .092), (.038, .065, .048), 9.0, .18, snow=True, rmin=.65, rmax=.92, bump=.20)
    weather('enamel', (.055, .115, .052), (.028, .052, .028), 7.5, .36, rmin=.38, rmax=.74, bump=.10)
    # Weathered chalky red-oxide paint (star, gate stripes, slogans - matte, chipped)
    weather('oxide', (.36, .036, .024), (.16, .022, .016), 8.0, .14, snow=True, rmin=.64, rmax=.92, bump=.18)
    # Dirty aged off-white limewash band (parapet slogan backing & gate stripes)
    weather('cream', (.54, .50, .42), (.26, .24, .20), 5.5, 0, snow=True, rmin=.78, rmax=.96, bump=.28)
    # Burlap sandbags
    weather('sandbag', (.26, .22, .15), (.13, .11, .075), 14.0, 0, snow=True, rmin=.84, rmax=.98, bump=.34)
    mat('rubber', (.017, .019, .021), 0, .86)
    mat('soot', (.022, .026, .030), .32, .72)
    mat('wire', (.11, .115, .12), .50, .62)
    mat('insulator', (.065, .17, .15), .12, .24)
    mat('ruby', (1, .008, .003), glow=1.4)
    mat('amber', (1, .29, .032), glow=4.5)
    mat('scope', (.1, .93, .4), glow=2.5)
    mat('bulb', _kelvin(2350), glow=14)
    mat('sodium', _kelvin(2550), glow=19)
    mat('arc', _kelvin(5300), glow=30)
    mat('dial', (.85, .58, .28), glow=.55)
    mat('backlit', (.92, .34, .065), glow=1.55)
    mat('drape', (.22, .092, .038), glow=.48)
    mat('beacon', (1, .012, .005), glow=1)
    # Translucent frosted icicles
    ice = mat('icicle', (.76, .88, .98), 0, .18)
    bsdf_ice = next(n for n in ice.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    W.set_bsdf(bsdf_ice, 'Transmission Weight', 0.68)
    W.set_bsdf(bsdf_ice, 'IOR', 1.31)
    W.set_bsdf(bsdf_ice, 'Coat Weight', 0.45)
    for key, amount, glow in (('glass', .16, .55), ('frost', .42, 1.35), ('windscreen', .26, 0)):
        pane = mat(key, (.082, .112, .13), .22, .32)
        nt = pane.node_tree
        bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
        W.set_bsdf(bsdf, 'Emission Color', (1., .34, .065, 1.))
        W.set_bsdf(bsdf, 'Emission Strength', glow)
        through = nt.nodes.new('ShaderNodeBsdfTransparent')
        through.inputs[0].default_value = (.92, .95, .98, 1.)
        coord = nt.nodes.new('ShaderNodeTexCoord')
        noise = nt.nodes.new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value = 13
        noise.inputs['Detail'].default_value = 4
        factor = nt.nodes.new('ShaderNodeMapRange')
        factor.inputs['From Min'].default_value = .29
        factor.inputs['From Max'].default_value = .72
        factor.inputs['To Min'].default_value = .35*amount
        factor.inputs['To Max'].default_value = 1.65*amount
        mix = nt.nodes.new('ShaderNodeMixShader')
        output = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
        nt.links.new(coord.outputs['Object'], noise.inputs['Vector'])
        nt.links.new(noise.outputs['Fac'], factor.inputs[0])
        nt.links.new(factor.outputs[0], mix.inputs[0])
        nt.links.new(through.outputs[0], mix.inputs[1])
        nt.links.new(bsdf.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], output.inputs['Surface'])


def _steam(p, parent):
    # A soft, tapered volume, thin enough to see the stacks against the dark sky.
    mat = W.make_material("RCB / Stack vapour")
    _m['steam'] = mat
    nt = mat.node_tree
    nt.nodes.clear()
    def node(kind):
        return nt.nodes.new('ShaderNode'+kind)
    def op(kind, a, b=0.):
        n = node('Math')
        n.operation = kind
        for socket, fn in zip(n.inputs, (a, b)):
            if isinstance(fn, (float, int)):
                socket.default_value = fn
            else:
                nt.links.new(fn, socket)
        return n.outputs[0]
    coord = node('TexCoord').outputs['Generated']
    uvw = node('SeparateXYZ')
    nt.links.new(coord, uvw.inputs[0])
    x, y, z = uvw.outputs
    dx = op('SUBTRACT', x, op('ADD', .27, op('MULTIPLY', z, .45)))
    dy = op('SUBTRACT', y, .5)
    dist = op('SQRT', op('ADD', op('MULTIPLY', dx, dx), op('MULTIPLY', dy, dy)))
    radius = op('ADD', .106, op('MULTIPLY', z, .21))
    falloff = op('MAXIMUM', 0., op('SUBTRACT', radius, dist))
    noise = node('TexNoise')
    noise.inputs['Scale'].default_value = 5.4
    nt.links.new(coord, noise.inputs[0])
    volume = node('VolumePrincipled')
    volume.inputs['Color'].default_value = (.95, .8, .68, 1)
    nt.links.new(op('MULTIPLY', op('MULTIPLY', falloff, op('SUBTRACT', 1., z)),
                    op('MULTIPLY', noise.outputs[0], 7.)), volume.inputs['Density'])
    nt.links.new(volume.outputs[0], node('OutputMaterial').inputs['Volume'])
    mesh = _Mesh()
    mesh.box('steam', Vector(p)+Vector((.46, 0, 1.1)), (2, 1.65, 2.2))
    mesh.finish("RCB Fine exhaust", parent).display_type = 'WIRE'


def _glazing(m, axis, plane, start, end, low, high, count, pane='glass'):
    """1970s faded army-green painted timber/steel multi-pane industrial window."""
    def part(key, depth, t, width, z, height, d):
        center = (plane+depth, t, z) if axis == 0 else (t, plane+depth, z)
        m.box(key, center, (d, width, height) if axis == 0 else (width, d, height))
    mid, h = (low+high)*.5, high-low
    center, w = (start+end)*.5, end-start
    part(pane, 0, center, w, mid, h, .009)
    # Classic 1970s dense multi-pane horizontal bars (top, transom, mid-rail, bottom)
    for z, th in ((low+.045, .09), (low+h*.34, .038), (low+h*.68, .042), (high-.045, .09)):
        part('muntin', 0, center, w, z, th, .125)
    for i in range(count+1):
        part('muntin', 0, start+.04+(w-.08)*i/count, .072, mid, h, .135)


def _lamp(m, x, y, z, normal, w=68):
    """Vintage 1970s Chinese green-enamel industrial bowl shade over caged warm bulb."""
    normal = Vector(normal)
    p = Vector((x, y, z))
    center = p+normal*.24
    # Goose-neck iron bracket
    m.rod('soot', p, center+Z*.14, .032, 8)
    m.rod('soot', center+Z*.14, center+Z*.09, .048, 10)
    # Classic flared dark-green enamel dome reflector shade
    m.rod('enamel', center+Z*.06, center+Z*.17, .24, 18, .055)
    m.tube('enamel', center+Z*.035, center+Z*.065, .248, .225, 18)
    # Warm incandescent bulb + wire guard cage
    m.rod('bulb', center-Z*.11, center+Z*.05, .058, 12)
    for h in (-.105, -.025, .045):
        m.tube('soot', center+Z*h, center+Z*(h+.012), .088, .078, 12)
    for i in range(5):
        off = (X*cos(TAU*i/5) + Y*sin(TAU*i/5))*.082
        m.rod('wire', center+off-Z*.105, center+off+Z*.05, .007, 5)
    _light('Explosion proof lantern', 'POINT', center+normal*.14-Z*.09, w, 2350, .13)


def _star(m, center, normal, radius):
    normal, center = Vector(normal), Vector(center)
    side = Z.cross(normal)
    around = [center + (side*sin(i*pi/5)+Z*cos(i*pi/5)) * (radius if i%2 == 0 else radius*.405)
              for i in range(10)]
    a = len(m.verts)
    m.verts.extend(around + [p+normal*.035 for p in around] + [center+normal*.185])
    m.face('oxide', range(a, a+10))
    for i in range(10):
        u, v = a+i, a+(i+1)%10
        m.face('oxide', (v, u, u+10, v+10))
        m.face('oxide', (a+20, v+10, u+10))


def _instruments(m, axis, plane, offset, level, index):
    def part(mat, depth, t, z, d, w, h):
        pos = (plane+depth, offset+t, level+z) if axis == 0 else (offset+t, plane+depth, level+z)
        m.box(mat, pos, (d, w, h) if axis == 0 else (w, d, h))
    part('soot', 0, 0, .834, .68, .984, 1.668)
    part('steel', .355, 0, 1.3, .04, .89, .625)
    part('khaki', .4, 0, .884, .23, .95, .138)
    part('rubber', .387, -.195, 1.371, .042, .412, .331)
    part('scope' if index%3 else 'dial', .41, -.195, 1.371, .012, .286, .19)
    for j in range(4):
        part('dial', .38, .221, 1.48-j*.092, .021, .27, .031)
        for k in range(2):
            part('amber' if (index+j+k)%3 else 'scope', .392, -.3+j*.187, 1.047+k*.061,
                 .032, .046, .032)


def _operations(m):
    for level in (.11, 3.29):
        low, high = level+.81, level+2.57
        _glazing(m, 0, -10.725, -9.24, -2.31, low, high, 8)
        _glazing(m, 1, -1.98, -20.7, -11.09, low, high, 11)
        for z in (low, high):
            m.box('edge', (-10.6, -5.775, z), (.85, 6.93, .115))
            m.box('edge', (-15.895, -1.87, z), (9.61, .70, .115))
        m.span('drape', -14.58, -14.4, -9.24, -5.8, level, level+2.68)
        m.span('drape', -20.7, -14.4, -5.89, -5.8, level, level+2.68)
        for i in range(5):
            _instruments(m, 0, -12.64, -8.58+1.13*i, level, i)
        for i in range(5):
            _instruments(m, 1, -4.25, -19.9+1.18*i, level, i+1)
        for x, y in ((-11.81, -7.84), (-11.81, -4.91), (-14.01, -2.98),
                     (-16.63, -2.98), (-19.22, -2.98)):
            p = Vector((x, y, level+2.17))
            m.rod('wire', p, p+Z*.52, .014, 6)
            m.tube('enamel', p-Z*.03, p+Z*.05, .224, .209, 16)
            m.rod('enamel', p+Z*.05, p+Z*.15, .224, 16, .083)
            m.rod('bulb', p-Z*.107, p, .086)
            _light('Control room pendant', 'POINT', p-Z*.209, 58, 2600, .15)
        # Diffuse practical spill, outside the reveals to avoid noise through the glazing.
        for p, q in (((-10.04, -5.8, level+1.26), (-7.6, -5.8, 0)),
                     ((-15.82, -1.43, level+1.26), (-15.82, 1., 0))):
            light = _light('Window spill', 'AREA', p, 90, 2600, 5.5, q)
            light.data.shape, light.data.size_y = 'RECTANGLE', .76


def _bunker():
    root = _object('RedCoast_Bunker', loc=W.BUNKER_CENTER)
    m, fittings = _Mesh(), _Mesh()
    s = m.span
    s('edge', -23.8, -10.39, -13.19, -1.65, -.25, .11)
    # Cast in lifts with a recessed shadow line between adjacent shuttering boards.
    def wall(x0, x1, y0, y1, a, b):
        count = ceil((b-a)/.59)
        s('cast', x0+.035, x1-.035, y0+.035, y1-.035, a, b)
        for i in range(count):
            s('cast', x0, x1, y0, y1, a+(b-a)*i/count, a+(b-a)*(i+1)/count-.021)
    wall(-23.65, -11.09, -13.05, -9.24, .11, 6.38)
    wall(-11.09, -10.48, -13.05, -12.1, .11, 6.38)
    wall(-11.09, -10.48, -10.1, -9.24, .11, 6.38)
    wall(-11.09, -10.48, -12.1, -10.1, 2.57, 6.38)
    wall(-23.65, -20.7, -9.24, -1.7, .11, 6.38)
    wall(-11.09, -10.48, -2.31, -1.7, .11, 6.38)
    # Actual split storeys, with uninterrupted sight lines to the consoles.
    for a, b in ((.11, .92), (2.68, 4.10), (5.86, 6.38)):
        wall(-11.09, -10.48, -9.24, -2.31, a, b)
        wall(-20.7, -11.09, -2.31, -1.7, a, b)
    for a, b in ((2.79, 3.29), (5.97, 6.38)):
        s('edge', -20.7, -11.09, -9.24, -2.31, a, b)
    for y in (-12.71, -9.57, -5.76, -2.02):
        m.rect('brick', (-10.02, y, -.25), (-10.396, y, 6.38),
               X*.994, Y*.57, (X*.236, Y*.474))
    for x in (-23.16, -19.7, -16.19, -12.6):
        m.rect('brick', (x, -13.24, -.25), (x, -13.087, 6.38),
               X*.68, Y*.52, (X*.52, Y*.17))
    s('edge', -24, -9.5, -13.5, -1.5, 6.38, 6.8)
    s('snow', -23.72, -9.78, -13.22, -1.78, 6.8, 6.943)
    # 1970s weathered red-brick parapet walls around the roof perimeter
    for y in (-13.34, -1.66):
        m.box('brick', (-16.75, y, 7.12), (14.5, .36, .66))
        m.box('edge', (-16.75, y, 7.49), (14.62, .42, .09))
        m.box('snow', (-16.75, y, 7.59), (14.60, .40, .12))
    for x in (-23.84, -9.66):
        m.box('brick', (x, -7.5, 7.12), (.36, 11.37, .66))
        m.box('edge', (x, -7.5, 7.49), (.42, 11.46, .09))
        m.box('snow', (x, -7.5, 7.59), (.40, 11.44, .12))
    # Stepped 1970s Soviet/Chinese industrial red-brick roof pediment on South facade
    m.box('brick', (-16.75, -13.34, 7.82), (6.4, .40, .74))
    m.box('edge', (-16.75, -13.34, 8.23), (6.58, .48, .10))
    m.box('snow', (-16.75, -13.34, 8.34), (6.55, .45, .12))
    # Subtle weathered limewash slogan band embedded flush across the South brick parapet
    m.box('cream', (-16.75, -13.53, 7.12), (13.6, .035, .68))
    m.finish('RCB Board formed casemate', root, .013)
    _operations(fittings)
    m = fittings
    s = m.span
    # Recessed double blast doors with dogging wheels, gussets and lintel.
    s('edge', -10.48, -9.51, -12.095, -10.105, -.25, .11)
    for y in (-11.59, -10.61):
        m.box('khaki', (-10.95, y, 1.34), (.28, .97, 2.46))
        for z in (.43, 1.14, 2.08):
            m.box('steel', (-10.785, y, z), (.05, .9, .093))
            m.box('zinc', (-10.75, y+(.42 if y > -11 else -.42), z), (.09, .067, .192))
        m.rod('steel', (-10.82, y, 1.29), (-10.56, y, 1.29), .055)
        m.tube('oxide', (-10.6, y, 1.29), (-10.56, y, 1.29), .215, .191)
        for i in range(3):
            m.rod('oxide', (-10.58, y, 1.29),
                  (-10.58, y+.2*cos(i*TAU/3), 1.29+.2*sin(i*TAU/3)), .014)
    s('edge', -10.48, -9.51, -12.39, -9.85, 2.88, 3.115)
    s('snow', -10.48, -9.51, -12.39, -9.85, 3.115, 3.19)
    for y in (-12.24, -9.96):
        m.bar('steel', (-10.48, y, 2.12), (-9.69, y, 2.88), .095)
        _lamp(m, -10.475, y, 1.96, X, 82)
    _star(m, (-10.475, -11.10, 4.72), X, .903)
    # Southern plant wall with deep rain louvres and paired district heating pipes.
    for x in (-21.45, -17.95, -14.4):
        m.box('soot', (x, -13.076, 4.74), (2.14, .052, 1.26))
        for j in range(9):
            m.bar('steel', (x-1.07, -13.165, 4.18+j*.14),
                  (x+1.07, -13.165, 4.18+j*.14), .16, .05)
        _lamp(m, x, -13.05, 3.68, -Y, 45)
        for h in (1.02, 1.37):
            m.rod('steel', (x-1.49, -13.236, h), (x+1.49, -13.236, h), .125)
            for u in (-.76, .76):
                m.box('wire', (x+u, -13.159, h), (.08, .219, .315))
                m.rod('zinc', (x+u-.049, -13.236, h), (x+u+.049, -13.236, h), .147)
    m.finish('RCB Control gallery and blast doors', root)
    plant = _Mesh()
    plant.box('brick', (-18.8, -8.54, 7.625), (5.02, 3.74, 1.65))
    plant.box('edge', (-18.8, -8.54, 8.524), (5.37, 4.08, .148))
    plant.box('snow', (-18.8, -8.54, 8.676), (5.38, 4.09, .156))
    for x in (-20., -17.6):
        p = Vector((x, -10.41, 7.71))
        plant.rod('soot', p, p-Y*.122, .621, 24)
        plant.tube('zinc', p-Y*.121, p-Y*.32, .63, .545, 32)
        plant.rod('steel', p-Y*.12, p-Y*.29, .164)
        for i in range(9):
            u = Vector((cos(i*TAU/9), 0, sin(i*TAU/9)))
            v = Y.cross(u)
            plant.bar('zinc', p-Y*.191+u*.143, p-Y*.191+u*.474+v*.209, .111, .062)
        for i in range(-3, 4):
            dx = sqrt(.59**2 - (.151*i)**2)
            plant.rod('wire', p-Y*.307+Z*.151*i-X*dx, p-Y*.307+Z*.151*i+X*dx, .014, 6)
    for y in (-7.28, -8.84):
        plant.box('zinc', (-15.54, y, 7.38), (1.5, .764, .73))
        p = Vector((-14.79, y, 6.8))
        plant.tube('steel', p, p+Z*2.15, .276, .24)
        for h in (.26, .98, 1.75, 2.11):
            plant.tube('zinc', p+Z*h, p+Z*(h+.079), .314, .271)
    plant.finish('RCB Forced draft plant and stacks', root, .014)
    _steam((-14.79, -8.84, 8.98), root)


def _waveguide():
    a, b = map(Vector, (W.WAVEGUIDE_BUNKER_PORT, W.WAVEGUIDE_ANTENNA_PORT))
    m = _Mesh()
    # The throat is cast into the NE corner, clear of the last window.
    m.span('edge', -10.48, -9.5, -2.1, -1.5, 1.81, 2.59)
    m.bar('zinc', a, b, .496, .373)
    side, up = _basis(a, b)
    for h in (-.263, .273):
        m.bar('steel', a+Z*h, b+Z*h, .47, .065)
    for i in (-1, 0, 1):
        off = side*i*.125 - Z*.213
        m.rod('rubber', a+off, b+off, .039, 8)
    for i in range(11):
        p = a.lerp(b, (i+.18)/10.36)
        d = (b-a).normalized() * (.063 if i in (0, 10) else .027)
        m.bar('steel' if i%2 == 0 else 'cream', p-d, p+d, .534, .414)
    for t in (.215, .59):
        p = a.lerp(b, t)
        for sign in (-1, 1):
            f = p + sign*side*.414 - Z*2.2
            m.box('cast', f-Z*.04, (.32, .32, .42))
            m.bar('steel', f+Z*.17, f+Z*1.78, .113)
            m.bar('wire', f+Z*.22, f+Z*1.755-sign*side*.828, .052)
        m.bar('steel', p-side*.53-Z*.355, p+side*.53-Z*.355, .165, .132)
    obj = m.finish('RedCoast_Waveguide')
    obj['start'], obj['end'] = list(a), list(b)


def _searchlight(m, loc):
    c = Vector(loc)
    m.rod('steel', c-Z*1.31, c-Z*.44, .095)
    m.rod('steel', c-Z*.44, c-Z*.38, .265)
    m.box('soot', c-Z*.33, (.89, .09, .1))
    for sign in (-1, 1):
        m.box('steel', c+X*sign*.405-Z*.159, (.081, .09, .36))
        m.rod('zinc', c+X*sign*.313, c+X*sign*.478, .079)
    # The drum's local -Z axis is shared with the light.
    rotor = _object('RedCoast_Searchlight', loc=c)
    drum = _Mesh()
    drum.rod('khaki', Z*-.298, Z*.249, .344, 32)
    drum.rod('steel', Z*.249, Z*.398, .344, 32, .167)
    drum.rod('arc', Z*-.31, Z*-.298, .292, 32)
    for h in (-.35, -.238, .181):
        drum.tube('steel', Z*h, Z*(h+.067), .366, .295, 32)
    drum.finish('RCB Carbon arc housing', rotor, local=True)
    beam = _light('Scanning beam', 'SPOT', (0, 0, -.378), 8800, 5300, .185,
                  angle=9, parent=rotor)
    beam.data.spot_blend = .32
    for frame, yaw, pitch in ((1, -108, 29), (73, -68, 17), (145, -30, 11),
                              (217, -68, 17), (288, -108, 29)):
        rotor.rotation_euler = (radians(90+pitch), 0, radians(yaw))
        rotor.keyframe_insert(data_path='rotation_euler', frame=frame)


def _beacon(m, c):
    m.rod('steel', c-Z*2.20, c-Z*.16, .057, 12, .033)
    m.rod('wire', c-Z*.206, c-Z*.1, .127)
    m.rod('beacon', c-Z*.1, c+Z*.1, .096, 16)
    m.rod('steel', c+Z*.1, c+Z*.13, .104)
    light = _light('Tower obstruction light', 'POINT', c, 38, (1, .008, .004), .18)
    # Let the red point illuminate the mast through its own lens.
    light.data.use_shadow = False
    bsdf = next(n for n in _m['beacon'].node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    emission = bsdf.inputs['Emission Strength']
    # The antenna's first maximum is frame 15. Interleave peaks by half a cycle.
    for peak in range(-3, 307, 36):
        for delta, power in ((-18, 0), (-6, 0), (-2, .84), (0, 1), (2, .86), (7, 0), (17, 0)):
            frame = peak + delta
            if frame < W.FRAME_START or frame > W.FRAME_END:
                continue
            light.data.energy = 54*power
            light.data.keyframe_insert(data_path='energy', frame=frame)
            emission.default_value = .43 + 32*power
            emission.keyframe_insert(data_path='default_value', frame=frame)


def _tower():
    c = Vector(W.TOWER_CENTER)
    root = _object("RedCoast_Tower", loc=c)
    def leg(i, h):
        r = 1.968 - .040*h
        return c + Vector((((1,1,-1,-1)[i])*r, ((1,-1,-1,1)[i])*r, h))
    m, stairs = _Mesh(), _Mesh()
    levels = [.205 + i*13.695/6 for i in range(7)]
    for i in range(4):
        j = (i+1)%4
        a, b = leg(i, levels[0]), leg(i, 13.9)
        m.box('edge', a-Z*.2275, (.464, .464, .455))
        m.box('steel', a+Z*.031, (.376, .376, .062))
        sx = 1 if a.x > c.x else -1
        sy = 1 if a.y > c.y else -1
        # Hot-rolled angle section on each corner.
        m.rect('steel', a+X*.083*sx, b+X*.083*sx, X*.044, Y*.21)
        m.rect('steel', a+Y*.083*sy, b+Y*.083*sy, X*.21, Y*.044)
        for h in levels:
            m.bar('steel', leg(i, h), leg(j, h), .143, .136)
            m.box('steel', leg(i, h), (.243, .243, .255))
        for low, high in zip(levels, levels[1:]):
            m.bar('steel', leg(i, low), leg(j, high), .089, .081)
            m.bar('steel', leg(j, low), leg(i, high), .089, .081)
            m.box('zinc', leg(i, low).lerp(leg(j, high), .5), (.143, .143, .176))
    # Switchback stair, open stairwell and a matching landing at each reversal.
    for i in range(6):
        sign = 1 if i%2 == 0 else -1
        lo, hi = i*14.2/6, (i+1)*14.2/6
        a = c+Vector((-.806*sign, -.414*sign, lo))
        b = c+Vector((.806*sign, -.414*sign, hi))
        if i < 5:
            stairs.box('steel', c+Vector((1.061*sign, 0, hi-.063)), (.572, 1.658, .126))
        for d in (-.38, .38):
            off = Y*d
            stairs.bar('steel', a+off, b+off, .067, .072)
            stairs.rod('zinc', a+off+Z*.812, b+off+Z*.812, .025)
            for f in (0, .5, 1):
                p = a.lerp(b, f)+off
                stairs.rod('wire', p, p+Z*.812, .021)
        for j in range(11):
            stairs.box('steel', a.lerp(b, (j+1)/11)-Z*.027, (.182, .775, .054))
    stairs.finish("RCB Switchback stair", root)
    x, y = c.x, c.y
    # Deck in four pieces around the stair hatch.
    for x0, x1, y0, y1 in ((-2.32, -1.0, -2.32, 2.32), (-1.0, .5, -2.32, -.04),
                           (-1.0, .5, .86, 2.32), (.5, 2.32, -2.32, 2.32)):
        m.span('steel', x+x0, x+x1, y+y0, y+y1, 13.9, 14.2)
    for i in range(4):
        a, b = leg(i, 0)-c, leg((i+1)%4, 0)-c
        a, b = [c+q*(2.24/1.968)+Z*14.2 for q in (a, b)]
        for h in (.145, .62, 1.05):
            m.rod('steel', a+Z*h, b+Z*h, .034, 8)
        for j in range(5):
            p = a.lerp(b, j/5)
            m.rod('steel', p, p+Z*1.06, .032, 8)
    for sign in (-1, 1):
        m.box('khaki', c+X*sign*1.4+Z*14.532, (.125, 2.925, .664))
        m.box('khaki', c+Y*sign*1.4+Z*14.532, (2.675, .125, .664))
    for axis in (0, 1):
        for sign in (-1, 1):
            pos, mid = c[axis]+sign*1.404, c[1-axis]
            _glazing(m, axis, pos, mid-1.376, mid+1.376, 14.864, 16.396, 4, 'frost')
            m.box('steel', c+X*sign*1.398+Y*(1.398 if axis else -1.398)+Z*15.63,
                  (.142, .142, 1.532))
    m.box('steel', c+Z*16.518, (3.314, 3.314, .244))
    m.box('snow', c+Z*16.72, (3.345, 3.345, .16))
    m.box('wood', c+Vector((0, -.87, 15.014)), (2.34, .52, .3))
    for side in (-1, 1):
        m.box('wood', c+Vector((side, -.87, 14.532)), (.09, .5, .664))
    m.box('soot', c+Vector((.469, -.79, 15.335)), (.68, .33, .343))
    m.box('dial', c+Vector((.469, -.958, 15.335)), (.43, .01, .164))
    m.rod('wire', c+Z*16.10, c+Z*16.4, .013)
    m.rod('bulb', c+Z*15.9, c+Z*16.10, .129)
    _light('Lookout lantern', 'POINT', c+Z*15.692, 175, 2600, .22)
    _searchlight(m, c+Vector((-2.24, -2.24, 15.51)))
    _beacon(m, c+Z*19)
    m.finish('RCB Lattice tower and lookout', root)


def _fence():
    m, fabric = _Mesh(), _Mesh()
    # Open diamond mesh built as two continuous layers of fine wire.
    points = ((4.5, -16.5), (-24.5, -16.5), (-24.5, 16.5),
              (24.5, 16.5), (24.5, -16.5), (11.5, -16.5))
    for j, (start, end) in enumerate(zip(points, points[1:])):
        a, b = Vector((*start, 0)), Vector((*end, 0))
        tangent = (b-a).normalized()
        normal = Z.cross(tangent)
        length = (b-a).length
        n = ceil(length/3.19)
        for i in range(int(j > 0), n+1):
            p = a.lerp(b, i/n)
            if i in (0, n) and p.y == -16.5 and abs(p.x)<12:
                p.x += .104 if p.x > 10 else -.104
            m.rect('cast', p-Z*.25, p+Z*1.94, X*.196, Y*.196, (X*.133, Y*.133))
            m.box('snow', p+Z*1.96, (.144, .144, .04))
            m.bar('wire', p+Z*1.93, p+Z*2.30+normal*.237, .043)
        for z in (.111, .94, 1.874, 2.084, 2.278):
            off = normal*max(0, z-1.93)*.641 + Z*z
            m.rod('wire', a+off, b+off, .015 if z<2 else .011, 6)
        # Clip the two sets of diagonal strands analytically at the corners.
        nwire = ceil(length/.283)
        pitch, h = length/nwire, 1.763
        for sign in (1, -1):
            for i in range(-ceil(h/pitch), nwire):
                start = i*pitch
                d0, d1 = max(0, -start), min(h, length-start)
                if d1-d0 < .001:
                    continue
                def point(d):
                    return (a + tangent*(start+d) + normal*.007*sign +
                            Z*(.111 + (d if sign==1 else h-d)))
                fabric.rod('wire', point(d0), point(d1), .0063, 4)
    m.finish('RedCoast_Perimeter')
    fabric.finish('RCB Double wire mesh')
    # Barrier is parked upright on the east pier, entirely outside the 7 m road.
    m = _Mesh()
    m.span('cast', 11.62, 12.17, -16.43, -15.88, -.25, .225)
    m.span('khaki', 11.68, 12.11, -16.39, -15.96, .225, 1.178)
    p = Vector((11.867, -16.452, 1.019))
    m.rod('steel', p-Y*.092, p+Y*.135, .143)
    d = Vector((-.039, 0, .99924))
    for i in range(-1, 14):
        m.bar('oxide' if i%2 else 'cream', p+d*(i*.452), p+d*((i+1)*.452), .109, .146)
    m.box('steel', p-d*.562, (.258, .225, .258))
    m.box('ruby', p+d*6.355, (.127, .121, .069))
    m.finish('RCB Raised gate', bevel=.011)


def _outpost():
    c = Vector(W.GUARDHOUSE_CENTER)
    root = _object('RedCoast_Guardhouse', loc=c)
    m, roof = _Mesh(), _Mesh()
    x, y = c.x, c.y
    m.box('edge', c-Z*.057, (2.53, 1.866, .386))
    # Mortar bed, stretcher bond and a deeply recessed guard-room light.
    for row in range(16):
        z = .136 + row*.153
        for side in (-1, 1):
            if side == -1 and row < 14:
                spans = [(-1.2, -.025), (.903, 1.20)] if row<6 else [(-1.2, 1.2)]
                if row>=6:
                    spans = [(-1.2, -1.091), (-.146, -.025), (.903, 1.20)]
            else:
                spans = [(-1.20, 1.20)]
            for lo, hi in spans:
                if hi-lo <= .01:
                    continue
                mid = y+side*.785
                m.span('cast', x+lo, x+hi, mid-.062, mid+.062, z, z+.153)
                edge = lo
                while edge < hi-.015:
                    nxt = min(hi, edge+(.231 if row%2 and edge==lo else .474))
                    m.span('brick', x+edge, x+nxt-.01, mid-.077, mid+.077, z, z+.141)
                    edge = nxt
            if side==1 or row<6 or row>=14:
                m.box('brick', c+X*side*1.119+Z*(z+.072), (.162, 1.416, .144))
            else:
                for v in (-.609, .609):
                    m.box('brick', c+Vector((-1.119, v, z+.072)), (.162, .198, .144))
    _glazing(m, 1, y-.806, x-1.091, x-.146, 1.054, 2.278, 2, 'frost')
    _glazing(m, 0, x-1.12, y-.51, y+.51, 1.054, 2.278, 2, 'frost')
    m.box('khaki', c+Vector((.439, -.767, 1.207)), (.928, .116, 2.142))
    m.box('backlit', c+Vector((.439, -.833, 1.729)), (.51, .016, .566))
    m.box('steel', c+Vector((.439, -.85, 1.729)), (.56, .027, .042))
    m.box('zinc', c+Vector((.128, -.874, 1.083)), (.155, .106, .043))
    m.box('edge', c+Vector((.439, -.953, .068)), (1.136, .248, .136))
    m.box('drape', c+Vector((0, .68, 1.365)), (2.13, .043, 2.44))
    m.box('bulb', c+Z*2.459, (.192, .127, .235))
    _light('Sentry duty', 'POINT', c+Z*2.03, 84, 2600, .138)
    _lamp(m, x+.431, y-.864, 2.425, -Y, 48)
    for side in (-1, 1):
        # Ridge runs east-west. Broad eaves sit just inside the fence.
        for key, h, thickness in (('steel', 0, .126), ('snow', .126, .188)):
            low = c+Z*(3.063+h)
            high = low+Z*thickness
            u = X*2.854
            v = Y*(side*.975)-Z*.49
            a, b = low+v*.5, high+v*.5
            roof.rect(key, a, b, u*side, v)
    for side in (-1, 1):
        p = c+X*side*1.2+Z*2.584
        m.loft('wood', [[p-X*side*d-Y*.864, p-X*side*d+Y*.864, p-X*side*d+Z*.479]
                        for d in ((.14, 0) if side==1 else (0, .14))])
    m.finish('RCB Brick sentry post', root)
    roof.finish('RCB Snowbound pitched roof', root, .033)


def _wheel(truck):
    """One tyre, tread, steel rim and split hub, replicated on all three axles."""
    m = _Mesh()
    for x, w, r in ((-.149, .298, .504), (-.168, .336, .473), (-.179, .358, .415)):
        m.tube('rubber', X*x, X*(x+w), r, .293, 32)
    m.rod('enamel', X*-.161, X*.18, .293, 24)
    m.tube('steel', X*.155, X*.197, .306, .272)
    m.rod('khaki', X*.18, X*.222, .148, 16, .127)
    for i in range(8):
        d = Z*cos(i*TAU/8)+Y*sin(i*TAU/8)
        m.rod('zinc', d*.178+X*.18, d*.178+X*.208, .019, 6)
    for i in range(32):
        out = -Z*cos(i*TAU/32)+Y*sin(i*TAU/32)
        along = out.cross(X)
        for side in (-1, 1):
            off = X*.078*side
            m.rect('rubber', off+out*.496, off+out*.532,
                   X*.153 + along*(side*.048), along*.043)
    wheel = m.finish('RCB Tyre 01', truck, local=True)
    for i in range(6):
        side = 1 if i%2==0 else -1
        obj = wheel if not i else _object('RCB Tyre %02d'%(i+1), wheel.data, parent=truck)
        obj.location = (1.006*side, (-2.37, 1.068, 2.31)[i//2], .532)
        obj.rotation_euler.z = pi if side < 0 else 0.


def _tilt(truck):
    """A sewn tarpaulin tensioned on five bows. Slight sag between the ribs."""
    m = _Mesh()
    sections, cap = [], []
    def hoop(y, sag):
        points = [(-1.155, 1.65), (1.155, 1.65), (1.134, 2.432)]
        for j in range(13):
            a = j*pi/12
            points.append((1.134*cos(a), 2.432+(.661-sag)*sin(a)))
        return [Vector((x, y, z)) for x, z in points[:2]+points[3:]]
    for j in range(17):
        y = 3.275-j*3.562/16
        pts = hoop(y, .043*sin(j*pi/4)**2)
        sections.append(pts)
        arc = pts[4:-2]
        cap.append([v+Z*.008 for v in arc]+[v+Z*.073 for v in reversed(arc)])
        if j%4 == 0:
            m.pipe('enamel', pts[1:]+[pts[0]], .023, 7)
            for sign in (-1, 1):
                m.rod('cream', (sign*1.154, y, 1.72), (sign*1.122, y, 1.406), .012, 6)
    m.loft('canvas', sections)
    m.loft('snow', cap)
    for sign in (-1, 1):
        m.box('wood', (sign*1.1, 1.494, 1.473), (.074, 3.562, .492))
        for h in (1.324, 1.49, 1.646):
            m.box('enamel', (sign*1.148, 1.494, h), (.045, 3.562, .151))
        for j in range(5):
            m.box('steel', (sign*1.178, 3.275-.89*j, 1.449), (.043, .064, .476))
    m.box('khaki', (0, 3.276, 1.427), (2.29, .073, .447))
    m.box('steel', (0, 1.494, 1.15), (2.332, 3.63, .154))
    m.box('canvas', (0, 3.299, 2.156), (1.657, .043, .991))
    m.box('soot', (0, 3.324, 2.156), (.601, .015, .37))
    m.finish('RCB Canvas tilt and tailgate', truck, local=True)


def _truck():
    truck = _object('RedCoast_Truck', loc=W.TRUCK_CENTER)
    truck.rotation_euler.z = radians(W.TRUCK_YAW_DEG)
    _wheel(truck)
    _tilt(truck)
    frame, coach, trim = _Mesh(), _Mesh(), _Mesh()
    for y in (-2.37, 1.068, 2.31):
        frame.rod('soot', (-1.01, y, .532), (1.01, y, .532), .101)
        frame.rod('steel', (-.189, y, .532), (.189, y, .532), .212)
        for s in (-1, 1):
            for n in range(3):
                frame.box('steel', (s*.58, y, .628+n*.043), (.102, .698+n*.188, .048))
    frame.box('soot', (0, 0, .888), (1.41, 6.411, .286))
    frame.box('steel', (0, -3.325, .661), (2.497, .249, .23))
    frame.box('steel', (0, 3.182, .72), (2.29, .184, .207))
    coach.box('enamel', (0, -2.462, 1.36), (1.27, 1.654, .96))
    coach.box('enamel', (0, -1.086, 1.331), (1.976, 1.42, .779))
    coach.box('enamel', (0, -1.057, 2.395), (2.03, 1.455, .176))
    # Distinct rounded cowl with split windscreen, wipers and mirrors.
    trim.box('snow', (0, -1.056, 2.502), (1.878, 1.339, .048))
    trim.box('snow', (0, -2.491, 1.854), (1.104, 1.409, .04))
    trim.box('steel', (0, -1.734, 2.012), (.049, .051, .627))
    trim.box('enamel', (0, -.444, 2.015), (1.823, .103, .623))
    trim.box('windscreen', (0, -1.713, 2.012), (1.849, .012, .607))
    trim.box('rubber', (0, -.741, 1.891), (1.706, .216, .371))
    trim.box('soot', (0, -1.564, 1.785), (1.823, .309, .167))
    trim.rod('wire', (-.44, -1.46, 1.799), (-.44, -1.221, 1.947), .023)
    trim.tube('rubber', (-.44, -1.234, 1.94), (-.44, -1.221, 1.947), .192, .172)
    trim.box('soot', (0, -3.292, 1.308), (1.099, .061, .809))
    for i in range(-8, 9):
        trim.box('khaki', (i*.064, -3.338, 1.308), (.028, .049, .805))
    for h in (.912, 1.708):
        trim.box('steel', (0, -3.349, h), (1.135, .067, .046))
    _star(trim, (0, -3.39, 1.463), -Y, .134)
    for s in (-1, 1):
        for y in (-1.694, -.501):
            trim.box('enamel', (s*.909, y, 2.019), (.102, .132, .631))
        trim.box('windscreen', (s*.91, -1.1, 2.023), (.013, 1.124, .621))
        trim.box('steel', (s*.92, -1.417, 2.018), (.036, .043, .638))
        trim.rod('soot', (s*.154, -1.753, 1.758), (s*.612, -1.753, 2.055), .014, 6)
        trim.box('zinc', (s*.992, -.728, 1.571), (.035, .186, .037))
        trim.rod('wire', (s*.928, -1.681, 1.848), (s*1.244, -1.66, 2.111), .023)
        trim.box('steel', (s*1.244, -1.66, 2.111), (.128, .065, .193))
        trim.box('khaki', (s*.985, -1.029, .792), (.51, 1.088, .109))
        for j in range(9):
            trim.box('soot', (s*.636, -2.661+j*.083, 1.567), (.027, .038, .256))
        # Curved pressed steel fenders follow the front wheel arch.
        sections = []
        for j in range(19):
            a = pi*j/18
            center = Vector((s*.928, -2.37-.83*cos(a), .695+.59*sin(a)))
            v = Vector((0, -cos(a), sin(a)))*.046
            sections.append([center-X*.307-v, center-X*.307+v,
                             center+X*.307+v, center+X*.307-v])
        trim.loft('khaki', sections)
        trim.box('soot', (s*1.01, 2.934, .725), (.396, .074, .729))
        trim.box('ruby', (s*1.024, 3.312, 1.159), (.157, .049, .081))
        trim.rod('steel', (s*.957, -2.831, 1.19), (s*.957, -2.831, 1.456), .046)
        trim.rod('enamel', (s*.957, -2.745, 1.44), (s*.957, -3.064, 1.44), .173, 24)
        trim.rod('bulb', (s*.957, -3.065, 1.44), (s*.957, -3.118, 1.44), .138, 24)
        trim.tube('zinc', (s*.957, -3.062, 1.44), (s*.957, -3.131, 1.44), .171, .141)
        _light('Truck dipped beam', 'SPOT', (s*.957, -3.165, 1.44), 246, 2750, .091,
               (s*1.178, -8.7, 0), 32, truck)
    frame.finish('RCB Ladder chassis', truck, .024, local=True)
    coach.finish('RCB Rounded bonnet and cab', truck, .146, local=True)
    trim.finish('RCB Headlamps and fittings', truck, .006, local=True)


def _stores():
    barrels, crates, reel = _Mesh(), _Mesh(), _Mesh()
    for x, y in ((-8.946, -12.915), (-8.294, -12.915), (-8.946, -12.25)):
        p = Vector((x, y, 0))
        barrels.rod('khaki', p, p+Z*.884, .292, 24)
        for h in (.012, .255, .618, .855):
            barrels.rod('enamel', p+Z*h, p+Z*(h+.032), .307, 24)
        barrels.rod('snow', p+Z*.887, p+Z*.91, .297, 24)
        barrels.rod('steel', p+X*.17+Z*.91, p+X*.17+Z*.936, .052)
    for x, y, z in ((-8.942, -8.771, 0), (-7.973, -8.771, 0), (-8.942, -8.771, .68),
                    (-8.942, -7.516, 0)):
        p = Vector((x, y, z))
        crates.box('wood', p+Z*.34, (.848, 1.14, .68))
        for sign in (-1, 1):
            crates.box('steel', p+Y*.41*sign+Z*.34, (.88, .046, .68))
            for h in (.057, .623):
                crates.box('wood', p+Y*.596*sign+Z*h, (.876, .052, .114))
                crates.box('wood', p+X*.451*sign+Z*h, (.054, 1.19, .114))
            q = p+Y*.598*sign
            crates.bar('wood', q-X*.373+Z*.109, q+X*.373+Z*.569, .051, .106)
            crates.box('wire', p+X*.432*sign+Z*.342, (.046, .241, .055))
    c = Vector((-7.235, -12.464, .596))
    for side in (-1, 1):
        q = c+X*.389*side
        reel.tube('wood', q, q+X*.084*side, .596, .103, 32)
        reel.tube('steel', q+X*.084*side, q+X*.101*side, .202, .103)
        for i in range(6):
            p = q+Vector((0, .331*cos(i*TAU/6), .331*sin(i*TAU/6)))
            reel.rod('wire', p+X*.084*side, p+X*.111*side, .03, 6)
    reel.tube('rubber', c-X*.389, c+X*.389, .412, .104)
    for j in range(12):
        p = c+X*(j*.064-.385)
        reel.tube('soot', p, p+X*.057, .441, .412)
    barrels.finish('RCB Oil drums')
    crates.finish('RCB Field equipment cases', bevel=.007)
    reel.finish('RCB Cable drum')


def _floods():
    aims = ((-6.5, 6, 1.8), (6.8, 5.7, .82), (10, -1, 0), (-4.4, -9.5, 0))
    for i, (position, aim) in enumerate(zip(W.FLOODLIGHT_POSITIONS, aims), 1):
        p, q = Vector(position), Vector(aim)
        m = _Mesh()
        m.box('cast', p-Z*.01, (.636, .636, .48))
        m.rod('steel', p+Z*.23, p+Z*.7, .196)
        m.rod('zinc', p+Z*.7, p+Z*9.566, .124, 12, .069)
        for h in (.26, .631, 3.32, 6.381, 9.44):
            m.rod('steel', p+Z*h, p+Z*(h+.084), .21 if h<.65 else .134)
        m.box('khaki', p+X*.138+Z*1.261, (.194, .309, .472))
        d = Vector((q.x-p.x, q.y-p.y, 0)).normalized()
        c = p+Z*9.614 + d*.687
        m.rod('steel', c-d*.791, c, .089)
        m.rod('steel', p+Z*8.814, c-d*.197, .051)
        axis = (q-c).normalized()
        m.rod('enamel', c-axis*.261, c+axis*.189, .163, 24, .398)
        m.tube('zinc', c+axis*.189, c+axis*.291, .412, .343)
        m.rod('sodium', c+axis*.19, c+axis*.218, .338, 24)
        for sign in (-1, 1):
            off = Z.cross(d)*sign*.133+axis*.28
            v = Z.cross(d).cross(axis)*.348
            m.rod('wire', c+off-v, c+off+v, .018, 6)
        m.finish('RedCoast_FloodMast_%02d'%i)
        _light('Sodium %02d'%i, 'SPOT', c+axis*.321, 1980 if i < 4 else 1450,
               2700, .257, q, 53)


def _pylon():
    c = Vector((-33, -12, -3.5))
    root = _object('RedCoast_TransmissionTower', loc=c)
    m = _Mesh()
    try:
        from mod_terrain import terrain_height
    except ImportError:
        # Standalone module with only the contract available.
        def terrain_height(x, y):
            return c.z
    levels = ((2.93, 1.22), (6.07, 1.014), (9.31, .781),
              (12.12, .56), (14.5, .408), (16.93, .195))
    corners = (X+Y, X-Y, -X-Y, -X+Y)
    for i, delta in enumerate(corners):
        other = corners[(i+1)%4]
        foot = c + delta*1.30
        ground = [terrain_height(foot.x+a, foot.y+b) for a in (-.243, .243) for b in (-.243, .243)]
        lo, hi = min(ground)-.25, max(ground)+.203
        m.box('cast', (foot.x, foot.y, (lo+hi)*.5), (.486, .486, hi-lo))
        toe = Vector((foot.x, foot.y, hi))
        m.bar('steel', toe, c+Z*levels[0][0]+delta*levels[0][1], .186)
        for j, (h, r) in enumerate(levels):
            a = c+Z*h+delta*r
            b = c+Z*h+other*r
            m.bar('steel', a, b, .095)
            if j == 0:
                continue
            prev_h, prev_r = levels[j-1]
            d = c+Z*prev_h+delta*prev_r
            e = c+Z*prev_h+other*prev_r
            m.bar('steel', a, d, .128)
            m.bar('steel', a, e, .069)
            m.bar('steel', b, d, .069)
    for h, half in ((12.12, 3.14), (14.5, 2.563)):
        p = c+Z*h
        m.bar('steel', p-Y*half, p+Y*half, .185, .195)
        for sign in (-1, 1):
            m.bar('steel', p+Y*half*sign, p+Y*.454*sign+Z*1.177, .094)
    for i, (h, y) in enumerate(((12.12, -2.964), (14.5, 2.367), (12.12, 2.964))):
        p = c+Z*(h-.966)+Y*y
        m.rod('wire', p, p+Z*.965, .04)
        end = Vector((-23.98, -12.461+1.885*i, 5.571))
        m.rod('steel', end, end+X*.362, .084)
        for j in range(6):
            a = p+Z*(.135+j*.127)
            m.rod('insulator', a, a+Z*.063, .139, 14, .071)
            b = end+X*(.044+j*.05)
            m.rod('insulator', b, b+X*.031, .125, 14, .081)
        # Catenary offset from the endpoint chord, preserving both insulator contacts.
        span = Vector((end.x-p.x, end.y-p.y, 0)).length
        length = 11.4
        cable = []
        for j in range(25):
            t = j/24
            sag = length*(cosh(span*(t-.5)/length)-cosh(span*.5/length))
            cable.append(p.lerp(end, t)+Z*sag)
        m.pipe('wire', cable, .031, 7)
    m.finish('RCB Lattice pylon and catenaries', root)


def _era_1971_details():
    """Authentic 1969-1971 Cultural Revolution / Greater Khingan top-secret defense base details:
    - ZERO literal '红岸基地' sign (top-secret lore!).
    - Flat weathered matte chipped red-paint parapet slogan '自力更生 艰苦奋斗' (non-glowing,
      100% X-safe classic Chinese engineering spirit) + small weathered '4379 试验站' plaque.
    - Stepped red-brick pediment emblem, rooftop shortwave Yagi comms mast & mechanical anemometer.
    - Hanging eaves icicles, 1970s wooden notice/blackboard kiosk, sandbag sentry revetment,
      high-mounted aluminum loudspeakers, guyed red-brick boiler chimney + coal smoke, birch firewood."""
    root = _object('RedCoast_Era1971')

    # Era-specific heavily weathered matte materials (ZERO neon/glow on paint!)
    paint_red = W.make_material(
        'RC1971_PaintRed', base_color=(0.38, 0.032, 0.022, 1.0),
        metallic=0.0, roughness=0.88, specular=0.18)
    W.add_noise_weathering(
        paint_red, scale=9.5, detail=7.0, rough_min=0.76, rough_max=0.97,
        bump_strength=0.16, color_a=(0.42, 0.038, 0.026, 1.0),
        color_b=(0.24, 0.19, 0.16, 1.0), snow_top=False)
    _m['paint_red'] = paint_red

    red_brick = W.make_material(
        'RC1971_RedBrick', base_color=(0.21, 0.068, 0.045, 1.0),
        metallic=0.0, roughness=0.88, specular=0.22)
    W.add_noise_weathering(
        red_brick, scale=14.0, detail=8.0, rough_min=0.76, rough_max=0.96,
        bump_strength=0.28, color_a=(0.24, 0.078, 0.052, 1.0),
        color_b=(0.10, 0.038, 0.028, 1.0), snow_top=True, snow_thresh=0.72)
    _m['red_brick'] = red_brick

    band_white = W.make_material(
        'RC1971_BandWhite', base_color=(0.56, 0.53, 0.47, 1.0),
        metallic=0.0, roughness=0.86)
    W.add_noise_weathering(
        band_white, scale=7.0, detail=6.0, rough_min=0.76, rough_max=0.96,
        bump_strength=0.22, color_a=(0.62, 0.58, 0.52, 1.0),
        color_b=(0.24, 0.22, 0.20, 1.0), snow_top=False)
    _m['band_white'] = band_white

    horn_grey = W.make_material(
        'RC1971_HornMetal', base_color=(0.40, 0.43, 0.41, 1.0),
        metallic=0.45, roughness=0.58)
    W.add_noise_weathering(
        horn_grey, scale=10.0, detail=6.0, rough_min=0.46, rough_max=0.82,
        bump_strength=0.14, color_a=(0.46, 0.48, 0.46, 1.0),
        color_b=(0.20, 0.21, 0.20, 1.0), snow_top=True, snow_thresh=0.72)
    _m['horn_grey'] = horn_grey

    birch_bark = W.make_material(
        'RC1971_BirchBark', base_color=(0.66, 0.63, 0.56, 1.0),
        metallic=0.0, roughness=0.86)
    W.add_noise_weathering(
        birch_bark, scale=16.0, detail=7.0, rough_min=0.74, rough_max=0.96,
        bump_strength=0.22, color_a=(0.72, 0.69, 0.62, 1.0),
        color_b=(0.18, 0.16, 0.14, 1.0), snow_top=True, snow_thresh=0.74)
    _m['birch_bark'] = birch_bark

    hazard_yellow = W.make_material(
        'RC1971_HazardYellow', base_color=(0.64, 0.44, 0.04, 1.0),
        metallic=0.12, roughness=0.68)
    W.add_noise_weathering(
        hazard_yellow, scale=12.0, detail=6.0, rough_min=0.55, rough_max=0.90,
        bump_strength=0.14, color_a=(0.68, 0.46, 0.05, 1.0),
        color_b=(0.28, 0.16, 0.04, 1.0), snow_top=False)
    _m['hazard_yellow'] = hazard_yellow

    slate_board = W.make_material(
        'RC1971_SlateBoard', base_color=(0.045, 0.068, 0.055, 1.0),
        metallic=0.0, roughness=0.88)
    _m['slate_board'] = slate_board

    m = _Mesh()

    # 1. Flat Weathered Matte Red-Paint Parapet Slogan: 「自 力 更 生   艰 苦 奋 斗」
    # Painted directly onto the weathered limewash brick parapet (Y=-13.55, Z=6.88..7.36)
    # ZERO neon/glow — softly grazed by 3 small rusty vintage gooseneck lamps.
    font_path = '/System/Library/Fonts/STHeiti Medium.ttc'
    bfont = None
    try:
        bfont = bpy.data.fonts.load(font_path, check_existing=True)
    except Exception:
        bfont = None

    slogan_chars = [
        ('自', -22.25), ('力', -20.85), ('更', -19.45), ('生', -18.05),
        ('艰', -15.45), ('苦', -14.05), ('奋', -12.65), ('斗', -11.25),
    ]
    for idx, (ch, cx) in enumerate(slogan_chars):
        cu = bpy.data.curves.new(name=f'RedCoast_SloganChar_{idx:02d}', type='FONT')
        cu.body = ch
        cu.size = 0.56
        cu.extrude = 0.008   # paper-thin hand-brushed wall paint relief
        cu.bevel_depth = 0.002
        cu.bevel_resolution = 1
        cu.align_x = 'CENTER'
        cu.align_y = 'CENTER'
        if bfont is not None:
            cu.font = bfont
        cu.materials.append(paint_red)
        obj = _object(f'RedCoast_Slogan_{ch}', cu, loc=(cx, -13.553, 7.11), parent=root)
        obj.rotation_euler = (radians(90.0), 0.0, 0.0)

    # Small weathered relief 5-pointed cast-iron star on the central red-brick pediment (non-glowing)
    _star(m, (-16.75, -13.55, 7.86), -Y, 0.30)

    # 4 evenly spaced vintage green-enamel gooseneck lamps grazing all 4 pairs of 「自力 更生 艰苦 奋斗」
    for lx in (-21.55, -18.75, -14.75, -11.95):
        p_wall = Vector((lx, -13.52, 7.50))
        p_head = Vector((lx, -14.48, 7.64))
        m.pipe('soot', [p_wall, p_wall - Y*0.48 + Z*0.20, p_head], 0.020, 8)
        m.rod('enamel', p_head - Z*0.04, p_head + Z*0.07, 0.16, 14, 0.045)
        m.rod('bulb', p_head - Z*0.09, p_head - Z*0.02, 0.04, 10)
        lamp_obj = _light(f'ParapetLamp_{lx:.1f}', 'SPOT', p_head - Z*0.12,
                          155.0, 2350, 0.28, (lx, -13.52, 7.06), 118)
        lamp_obj.data.spot_blend = 0.85
    # Subtle soft graze on the central red-brick pediment & weathered star (non-neon)
    ped_lamp = _light('PedimentGraze', 'SPOT', (-16.75, -15.1, 7.35),
                      75.0, 2400, 0.32, (-16.75, -13.52, 7.88), 72)
    ped_lamp.data.spot_blend = 0.90

    # Small weathered enamel station unit code plate next to East blast door: 「4379 试验站」
    m.box('steel', (-10.46, -12.34, 1.92), (0.03, 0.78, 0.34))
    m.box('cream', (-10.44, -12.34, 1.92), (0.02, 0.72, 0.28))
    cu_code = bpy.data.curves.new(name='RedCoast_UnitCode', type='FONT')
    cu_code.body = '4379 试验站'
    cu_code.size = 0.13
    cu_code.extrude = 0.003
    cu_code.align_x = 'CENTER'
    cu_code.align_y = 'CENTER'
    if bfont is not None:
        cu_code.font = bfont
    cu_code.materials.append(paint_red)
    obj_code = _object('RedCoast_UnitCodePlaque', cu_code, loc=(-10.425, -12.34, 1.92), parent=root)
    obj_code.rotation_euler = (radians(90.0), 0.0, radians(90.0))

    # 2. Rooftop Shortwave Comms Mast (Yagi + Dipole) & Mechanical Weather Anemometer
    # (Authentic 1971 top-secret "Radar Peak Meteorological Station" cover silhouette!)
    mast_p = Vector((-11.6, -10.8, 6.80))
    m.box('edge', mast_p + Z*0.12, (0.72, 0.72, 0.28))
    m.rod('steel', mast_p + Z*0.20, mast_p + Z*6.20, 0.085, 10, 0.042)
    # Crossbars & 4-element shortwave Yagi array at Z=11.6..12.8
    for hz, span_w in ((9.4, 2.2), (11.2, 2.8), (12.4, 2.4)):
        z_abs = mast_p.z + (hz - 6.80)
        m.bar('steel', mast_p + Vector((-span_w*0.5, 0, hz-6.80)),
              mast_p + Vector((span_w*0.5, 0, hz-6.80)), 0.038, 0.038)
        for ex in (-span_w*0.46, 0.0, span_w*0.46):
            m.rod('zinc', mast_p + Vector((ex, -0.75, hz-6.80)),
                  mast_p + Vector((ex, 0.75, hz-6.80)), 0.016, 6)
    # 3 steel guy wires anchoring shortwave mast to roof slab
    for gx, gy in ((-13.8, -12.4), (-10.0, -12.6), (-11.6, -8.2)):
        m.rod('wire', mast_p + Z*4.8, (gx, gy, 6.82), 0.011, 5)

    # Mechanical cup anemometer & wind vane on SW roof corner
    wx_p = Vector((-22.0, -11.4, 6.80))
    m.rod('steel', wx_p, wx_p + Z*3.2, 0.048, 8, 0.032)
    m.bar('steel', wx_p + Vector((-0.45, 0, 2.55)), wx_p + Vector((0.45, 0, 2.55)), 0.025, 0.025)
    # 3 anemometer arms + wind cups
    for k in range(3):
        a = k * TAU / 3.0
        arm_end = wx_p + Vector((0.26*cos(a), 0.26*sin(a), 3.18))
        m.rod('zinc', wx_p + Z*3.18, arm_end, 0.010, 5)
        m.rod('zinc', arm_end - X*0.02, arm_end + X*0.05, 0.052, 8, 0.02)
    # Arrow wind vane
    m.rod('zinc', wx_p + Vector((-0.45, -0.35, 2.75)), wx_p + Vector((-0.45, 0.35, 2.75)), 0.014, 6)
    m.box('oxide', wx_p + Vector((-0.45, 0.30, 2.75)), (0.018, 0.22, 0.16))

    # 3. Hanging Translucent Icicles (檐下冰柱) along Bunker Eaves, Canopy & Guardhouse
    # Bunker south eaves (Y=-13.50, Z=6.38)
    for i in range(28):
        ix = -23.7 + i * 0.51 + 0.14 * sin(i * 2.3)
        ilen = 0.26 + 0.38 * abs(sin(i * 1.73 + 0.4))
        irad = 0.024 + 0.018 * abs(cos(i * 1.1))
        m.rod('icicle', (ix, -13.48, 6.40), (ix, -13.48, 6.40 - ilen), irad, 6, 0.003)
    # Bunker east blast-door canopy eaves (X=-9.52, Y=-12.35..-9.88, Z=2.88)
    for i in range(9):
        iy = -12.30 + i * 0.29
        ilen = 0.22 + 0.28 * abs(sin(i * 2.1))
        m.rod('icicle', (-9.52, iy, 2.89), (-9.52, iy, 2.89 - ilen), 0.022, 6, 0.003)
    # Guardhouse south & west eaves
    gc = Vector(W.GUARDHOUSE_CENTER)
    for i in range(9):
        ix = gc.x - 1.32 + i * 0.33
        ilen = 0.18 + 0.26 * abs(sin(i * 1.9 + 0.7))
        m.rod('icicle', (ix, gc.y - 0.96, 2.58), (ix, gc.y - 0.96, 2.58 - ilen), 0.020, 6, 0.003)
    # Waveguide bridge underside icicles
    wa, wb = map(Vector, (W.WAVEGUIDE_BUNKER_PORT, W.WAVEGUIDE_ANTENNA_PORT))
    for i in range(8):
        p_ic = wa.lerp(wb, (i + 0.5) / 8.0) - Z*0.26
        ilen = 0.20 + 0.30 * abs(cos(i * 1.6))
        m.rod('icicle', p_ic, p_ic - Z*ilen, 0.020, 6, 0.003)

    # 4. 1970s Wooden Site Notice / Blackboard Kiosk (木质黑板报宣传栏)
    # Placed in the courtyard clear of the road and bunker door (X=-8.2, Y=-14.6, Z=0)
    kb = Vector((-7.6, -14.8, 0.0))
    for sx in (-1.05, 1.05):
        m.box('wood', kb + Vector((sx, 0, 1.15)), (0.12, 0.12, 2.50))
        m.box('edge', kb + Vector((sx, 0, 0.12)), (0.24, 0.24, 0.34))
    # Backing frame + faded red wood border + dark chalkboard slate + pinned paper sheets
    m.box('oxide', kb + Z*1.48, (2.22, 0.10, 1.24))
    m.box('slate_board', kb + Vector((0, -0.055, 1.48)), (2.02, 0.02, 1.06))
    for px, py_z, pw, ph in ((-0.58, 1.56, 0.42, 0.52), (0.02, 1.52, 0.48, 0.56), (0.62, 1.58, 0.38, 0.46)):
        m.box('cream', kb + Vector((px, -0.072, py_z)), (pw, 0.008, ph))
    # Little pitched wooden snow-capped awning over the notice board
    for sy in (-1, 1):
        a = kb + Vector((0, sy*0.26, 2.20))
        b = kb + Vector((0, sy*0.26, 2.28))
        u = X*2.55
        v = Y*(sy*0.48) - Z*0.16
        m.rect('wood', a, b, u*sy, v)
        m.rect('snow', a + Z*0.08, b + Z*0.14, u*sy, v)
    # Small warm bulb tucked beneath the kiosk eave
    m.rod('bulb', kb + Vector((0, -0.18, 2.12)), kb + Vector((0, -0.18, 2.02)), 0.042, 10)
    _light('NoticeBoardLamp', 'POINT', kb + Vector((0, -0.22, 1.96)), 32.0, 2300, 0.10)

    # 5. Frozen Sandbag Revetment (冻雪沙袋掩体) along Guardhouse north flank (clear of gate & road)
    for row in range(4):
        n_bags = 5 - (row % 2)
        for bi in range(n_bags):
            bx = 13.75 + (bi - (n_bags - 1)*0.5) * 0.44 + (row % 2)*0.08
            by = -14.12 + 0.08 * sin(bi * 0.9)
            bz = 0.10 + row * 0.19
            m.box('sandbag', (bx, by, bz), (0.42, 0.28, 0.18))
    m.box('snow', (13.75, -14.10, 0.88), (1.75, 0.26, 0.07))

    # 6. High-mounted 1970s Loudspeaker Poles (高音大喇叭广播杆) + sagging frosted wires
    pole_specs = [
        (Vector((-8.5, -13.3, 0.0)), 8.2, (radians(-25), radians(42))),
        (Vector((12.0, -15.3, 0.0)), 7.6, (radians(-55), radians(15))),
    ]
    for idx, (base_p, h, yaws) in enumerate(pole_specs, 1):
        m.rod('steel', base_p - Z*0.3, base_p + Z*0.9, 0.16, 12, 0.145)
        m.rod('wood', base_p + Z*0.9, base_p + Z*h, 0.135, 12, 0.095)
        arm_z = base_p + Z*(h - 0.65)
        m.bar('steel', arm_z - X*0.85, arm_z + X*0.85, 0.08, 0.08)
        for ix in (-0.68, -0.34, 0.34, 0.68):
            ip = arm_z + X*ix
            m.rod('insulator', ip + Z*0.04, ip + Z*0.24, 0.055, 10, 0.042)
        for s_idx, yaw in enumerate(yaws):
            hz = base_p + Z*(h - 0.18 - s_idx*0.28)
            fwd = Vector((sin(yaw), -cos(yaw), -0.18)).normalized()
            m.rod('steel', hz, hz + fwd*0.26, 0.032, 8)
            m.rod('horn_grey', hz + fwd*0.18, hz + fwd*0.36, 0.085, 14, 0.075)
            m.rod('horn_grey', hz + fwd*0.36, hz + fwd*0.82, 0.072, 18, 0.28)
            m.tube('horn_grey', hz + fwd*0.76, hz + fwd*0.86, 0.285, 0.255, 18)
            m.rod('steel', hz + fwd*0.42, hz + fwd*0.66, 0.048, 10, 0.015)

    p_a = Vector((-9.6, -12.6, 7.15))
    p_b = Vector((-8.5, -13.3, 7.65))
    pts = [p_a.lerp(p_b, t/12.0) - Z*(0.28 * sin(pi * t / 12.0)) for t in range(13)]
    m.pipe('wire', pts, 0.018, 6)

    # 7. Tall Aged Red-Brick Boiler Chimney behind bunker NW corner + guy wires
    ch_base = Vector((-23.2, -3.2, 0.0))
    m.box('red_brick', ch_base + Z*1.3, (2.5, 2.5, 3.0))
    m.box('edge', ch_base + Z*2.85, (2.68, 2.68, 0.24))
    segs = [
        (2.9, 10.6, 1.05, 0.72, 'red_brick'),
        (10.6, 11.7, 0.72, 0.67, 'band_white'),
        (11.7, 12.9, 0.67, 0.62, 'paint_red'),
        (12.9, 13.9, 0.62, 0.58, 'band_white'),
        (13.9, 15.2, 0.58, 0.53, 'soot'),
    ]
    for z0, z1, r0, r1, mat_k in segs:
        m.rod(mat_k, ch_base + Z*z0, ch_base + Z*z1, r0, 20, r1)
    for hz, hr in ((5.5, 0.96), (8.2, 0.84), (10.6, 0.74), (13.9, 0.60), (15.15, 0.56)):
        m.rod('steel', ch_base + Z*hz, ch_base + Z*(hz+0.09), hr, 20)
    m.tube('soot', ch_base + Z*15.2, ch_base + Z*15.55, 0.57, 0.44, 20)
    for rz in range(32, 148, 4):
        zf = rz * 0.1
        t = (zf - 2.9) / (15.2 - 2.9)
        rr = 1.05 + (0.53 - 1.05) * t + 0.06
        m.bar('steel', ch_base + Vector((rr, -0.22, zf)), ch_base + Vector((rr, 0.22, zf)), 0.025, 0.025)
    # 3 rusty steel tension guy wires anchoring the chimney to roof & north plateau
    for anchor in (Vector((-18.5, -2.5, 6.82)), Vector((-23.6, -9.0, 6.82)), Vector((-24.2, 2.6, 0.0))):
        m.rod('wire', ch_base + Z*11.7, anchor, 0.016, 5)

    # 8. Stacked birch firewood piles (authentic Northeast winter base life)
    for stack_c, yaw in ((Vector((-10.8, -13.9, 0.0)), 0.0), (Vector((14.9, -14.7, 0.0)), radians(90))):
        ca, sa = cos(yaw), sin(yaw)
        for row in range(4):
            cols = 5 - row // 2
            for col in range(cols):
                lx = (col - (cols - 1) * 0.5) * 0.24
                lz = 0.11 + row * 0.19
                p0 = stack_c + Vector((ca*lx - sa*(-0.45), sa*lx + ca*(-0.45), lz))
                p1 = stack_c + Vector((ca*lx - sa*(0.45), sa*lx + ca*(0.45), lz))
                m.rod('birch_bark', p0, p1, 0.105, 8)

    # 9. Weathered Microwave / High-Voltage Warning Sign on south perimeter fence
    wp = Vector((-4.2, -16.42, 1.55))
    m.box('steel', wp + Y*0.03, (0.92, 0.04, 0.68))
    m.box('hazard_yellow', wp - Y*0.005, (0.84, 0.02, 0.60))
    m.box('steel', wp - Y*0.018 + Z*0.24, (0.76, 0.012, 0.05))
    m.box('steel', wp - Y*0.018 - Z*0.24, (0.76, 0.012, 0.05))
    m.rod('steel', wp - Y*0.022, wp - Y*0.032, 0.055, 12)
    for k in range(3):
        ang = radians(90 + k * 120)
        c_off = Vector((cos(ang)*0.13, -0.025, sin(ang)*0.13))
        m.box('steel', wp + c_off, (0.11, 0.014, 0.11))

    m.finish('RedCoast_Era1971_Hardware', root)

    # 10. Rising cold-night coal-smoke / boiler steam plume (drifting -X in winter wind)
    steam_mat = bpy.data.materials.new('RC1971_BoilerSteam')
    steam_mat.use_nodes = True
    nt = steam_mat.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new('ShaderNodeTexCoord')
    grad = nt.nodes.new('ShaderNodeTexGradient')
    grad.gradient_type = 'SPHERICAL'
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Location'].default_value = (-1.0, -1.0, -1.0)
    mp.inputs['Scale'].default_value = (2.0, 2.0, 2.0)
    ns = nt.nodes.new('ShaderNodeTexNoise')
    ns.inputs['Scale'].default_value = 3.2
    ns.inputs['Detail'].default_value = 5.0
    mul = nt.nodes.new('ShaderNodeMath')
    mul.operation = 'MULTIPLY'
    scale_d = nt.nodes.new('ShaderNodeMath')
    scale_d.operation = 'MULTIPLY'
    scale_d.inputs[1].default_value = 0.145
    vol = nt.nodes.new('ShaderNodeVolumePrincipled')
    vol.inputs['Color'].default_value = (0.72, 0.76, 0.82, 1.0)
    vol.inputs['Anisotropy'].default_value = 0.35
    vol.inputs['Density Attribute'].default_value = ''
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(tc.outputs['Generated'], mp.inputs['Vector'])
    nt.links.new(mp.outputs['Vector'], grad.inputs['Vector'])
    nt.links.new(tc.outputs['Object'], ns.inputs['Vector'])
    nt.links.new(grad.outputs['Fac'], mul.inputs[0])
    nt.links.new(ns.outputs['Fac'], mul.inputs[1])
    nt.links.new(mul.outputs['Value'], scale_d.inputs[0])
    nt.links.new(scale_d.outputs['Value'], vol.inputs['Density'])
    nt.links.new(vol.outputs['Volume'], out.inputs['Volume'])

    for i in range(5):
        t = i / 4.0
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.90 + 1.55*t)
        puff = bpy.context.active_object
        puff.name = f'RedCoast_BoilerSteam_{i:02d}'
        W.link_obj(puff, _collection)
        puff.parent = root
        puff.data.materials.append(steam_mat)
        puff.visible_shadow = False
        base_pos = ch_base + Vector((-0.6 - 4.5*t, 0.2 + 0.5*t, 16.0 + 6.2*t))
        puff.location = base_pos
        puff.scale = (1.40 + 0.5*t, 1.05 + 0.3*t, 0.88 + 0.25*t)
        for fr in (W.FRAME_START, (W.FRAME_START + W.FRAME_END)//2, W.FRAME_END):
            phase = 2.0 * pi * (fr - W.FRAME_START) / (W.FRAME_END - W.FRAME_START) + i * 1.1
            puff.location = base_pos + Vector((-0.45*sin(phase), 0.2*cos(phase), 0.35*sin(phase*0.5)))
            puff.keyframe_insert(data_path='location', frame=fr)


def build() -> dict:
    """Build the Red Coast ground complex in its own collection."""
    global _collection, _m
    _collection = W.ensure_collection('RedCoast_Base')
    _m = {}
    _materials()
    _bunker()
    _waveguide()
    _tower()
    _fence()
    _outpost()
    _truck()
    _stores()
    _floods()
    _pylon()
    _era_1971_details()
    bpy.context.view_layer.update()
    return dict(collection=_collection.name, objects=len(_collection.objects),
                lights=sum(o.type == 'LIGHT' for o in _collection.objects),
                bunker=W.BUNKER_CENTER, tower=W.TOWER_CENTER, truck=W.TRUCK_CENTER,
                waveguide=(W.WAVEGUIDE_BUNKER_PORT, W.WAVEGUIDE_ANTENNA_PORT),
                masts=W.FLOODLIGHT_POSITIONS, gate=(4.5, 11.5), beacon_period=36)
