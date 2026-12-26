"""Black Meridian | Acts 5, 6A and 6B. Blender 4.3, no operators or handlers.

Run this file with system Python for the deterministic shot-plan checks.
All animation (including volume retiming) is serialized into the blend.
"""
from __future__ import annotations

from math import cos, sin, dist, exp, pi, tau
from random import Random
from typing import Any, Iterable, Mapping, NamedTuple, Sequence

try:
    import bpy
    import bmesh
    from mathutils import Euler, Vector as V
except ModuleNotFoundError as error:
    if error.name != "bpy":
        raise
    bpy = None

XYZ = tuple[float, float, float]
Collections = Mapping[str, "bpy.types.Collection"]
Materials = Mapping[str, "bpy.types.Material"]
VDB_PATH = "//vdb_cache/data/fluid_data_0001.vdb"
CARRIER = "CLASS_02_TRUSS_CARRIER"
BRIDGE = "CLASS_01_DREADNOUGHT"
TANKER = "CLASS_04_SPHERE_TANKER"
WRECKS = ("CLASS_WRECK_HALF_A", "CLASS_WRECK_HALF_B")
ACT5, CLOSE, WIDE = (769, 960), (961, 1032), (1033, 1152)
POCKET = (5000., 0., 0.)
PLATES = 264
SPARKS = 224
HALVES = 12


class Pose(NamedTuple):
    frame: int
    eye: XYZ
    aim: XYZ
    roll: float


def _close_moves() -> list[Pose]:
    moves = []
    for f in range(961, 1033):
        t = (f - 961) / 71
        # Damped recoil. Keep a second, much slower operator sway underneath.
        j = sum(exp(-(f-k)/4.3) * cos(2.22*(f-k)) * a
                for k, a in ((972, 1.), (994, -1.18)) if f >= k)
        eye = (-.57 + 1.1*t + .047*sin(.43*f) + .16*j,
               -24.8 + 3*t - .22*j, .83 - .72*t + .042*cos(.35*f) - .14*j)
        aim = (.18 + .53*t + .074*sin(.63*f) - .44*j, 0.,
               .08 + .12*sin(.17*f) + .46*j)
        moves.append(Pose(f, eye, aim, -.065 + .045*t + .006*sin(.41*f) + .034*j))
    return moves


def _wide_moves() -> list[Pose]:
    # A drifting horizon, with the breach consistently left of centre.
    return [Pose(1033, (9., -191., 18.), (19., 1., 2.), .029),
            Pose(1057, (13., -208., 21.), (21., 2., 2.4), .022),
            Pose(1081, (17., -224., 24.), (23., 3., 2.9), .014),
            Pose(1105, (20., -239., 27.), (25., 4., 3.5), .006),
            Pose(1129, (22., -250., 29.), (26., 5., 4.), -.001),
            Pose(1152, (23., -256., 30.), (26.5, 6., 4.35), -.005)]


class Lobe(NamedTuple):
    kind: str
    start: int
    offset: XYZ
    scale: float
    kelvin: int


# Start can precede a cut to let the photographed plume enter already developed.
def _close_lobes() -> list[Lobe]:
    return [
        Lobe("soot", 936, (-5., 6., 1.), 1.86, 0),
        Lobe("soot", 945, (4., 5., 2.), 2.1, 0),
        Lobe("fire", 957, (-7., -4., .24), .67, 2750),
        Lobe("fire", 961, (-2.7, -2., -.55), .91, 3150),
        Lobe("fire", 965, (-.7, -.9, .8), .7, 2480),
        Lobe("core", 968, (5.2, -4., -.23), 1.32, 8850),
        Lobe("fire", 968, (5.6, -2.9, -.8), 1.89, 3350),
        Lobe("fire", 971, (3.6, -3.3, .97), 1.23, 2750),
        Lobe("soot", 972, (6.4, .1, .6), 2.46, 0),
        Lobe("fire", 978, (7., -3.7, 2.), 1.42, 3050),
        Lobe("fire", 985, (4., -4.7, -2.2), 1.18, 2600),
        Lobe("core", 992, (4.3, -5.6, -.3), 1.03, 7100),
        Lobe("fire", 994, (6., -5.1, -.5), 1.43, 3750),
        Lobe("fire", 1003, (-1.1, -3.5, -.2), .61, 3100),
    ]


def _wide_lobes() -> list[Lobe]:
    lobes = [Lobe("core", 1021, (0., -9., 0.), 5.3, 8600),
             Lobe("core", 1035, (-6., -11., 3.), 3.6, 6750),
             Lobe("core", 1050, (5., -13., -2.), 4., 9000),
             Lobe("core", 1076, (1., -15., 3.), 3.2, 7400)]
    # Interleave the near and far sides to avoid a symmetric ring.
    for i, start in enumerate((1014, 1017, 1020, 1026, 1030, 1039, 1046, 1059, 1071)):
        a = 2.4*i + .42
        lobes.append(Lobe("fire", start, (13*cos(a), -4.5 + 6*sin(3*a), 11*sin(a)),
                          (6.3, 5.6, 7.1, 4.9)[i % 4], 2450 + 165*i))
    for i, (x, y, z) in enumerate(((-9, 9, 9), (10, 7, 1), (-12, 4, -7),
                                   (1, 8, -13), (3, 3, 13))):
        lobes.append(Lobe("soot", 1001 + i*12, (x, y, z), 8.4 - i*.42, 0))
    return lobes


def _cache(age: int) -> int:
    # Source is the existing 10 m domain. Retain a margin at both ends for
    # integer RNA rounding, even for samples just outside the shutter.
    return min(38, round(8 + min(age, 12)*.62 + max(0, age-12)*.18))


def _offsets(lobe: Lobe, shot: tuple[int, int]) -> list[tuple[int, int]]:
    first, end = max(lobe.start, shot[0]), shot[1]
    # Start the sequence at scene frame 1. Offset cancels the scene clock
    # outside the visible span, including evaluation of hidden datablocks.
    frames = sorted({1, first, end, 1152, *range(first, end, 4)})
    return [(f, _cache(min(end, max(first, f)) - lobe.start) - f) for f in frames]


def _wake_sections(a: int, z: int) -> Iterable[tuple[int, int, int]]:
    for start in range(max(769, a), min(z, 960), 3):
        stop = min(start + 3, z, 960)
        yield start, stop, min(stop + 48, 960)


def _keys(owner: Any, prop: str, values: Iterable[tuple[float, Any]],
          mode: str = "LINEAR") -> None:
    """Key a single RNA path, preserving earlier interpolation on shared IDs."""
    frames = set()
    for frame, value in values:
        setattr(owner, prop, value)
        owner.keyframe_insert(data_path=prop, frame=frame)
        frames.add(round(frame, 3))
    if not frames:
        return
    data = owner.id_data
    path = prop if data == owner else owner.path_from_id(prop)
    for curve in data.animation_data.action.fcurves:
        if curve.data_path == path:
            for k in curve.keyframe_points:
                if round(k.co.x, 3) in frames:
                    k.interpolation = mode


def _show(obj: bpy.types.Object, first: int, last: int) -> None:
    if first > last:
        raise ValueError((obj.name, first, last))
    # Visibility is sampled at integer frames. Guards keep both shutter edges.
    keys = [(first - .6, True), (first - .35, False)]
    if last < 1152:
        keys.append((last + .5, True))
    _keys(obj, "hide_render", keys, "CONSTANT")


def _collection(scene: bpy.types.Scene, name: str) -> bpy.types.Collection:
    group = bpy.data.collections.new(name)
    scene.collection.children.link(group)
    return group


def _obj(group, label, data, span, pos=(0, 0, 0)):
    o = bpy.data.objects.new(label, data)
    group.objects.link(o)
    o.location = pos
    _show(o, *span)
    return o


def _instance(group, label, source, span):
    o = _obj(group, label, None, span)
    o.instance_type = 'COLLECTION'
    o.instance_collection = source
    return o


def _node(tree, kind, *args, **props):
    n = tree.nodes.new(kind)
    for key, value in props.items():
        setattr(n, key, value)
    for i, value in enumerate(args):
        if isinstance(value, bpy.types.NodeSocket):
            tree.links.new(value, n.inputs[i])
        elif value is not None:
            n.inputs[i].default_value = value
    return n


def _material(label):
    m = bpy.data.materials.new(label)
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    return m, tree, _node(tree, "ShaderNodeOutputMaterial")


def _glow(label, rgb, strength, additive=False):
    m, tree, out = _material(label)
    emission = _node(tree, "ShaderNodeEmission", (*rgb, 1), strength)
    shader = emission
    if additive:
        shader = _node(tree, "ShaderNodeAddShader", emission.outputs[0],
                       _node(tree, "ShaderNodeBsdfTransparent").outputs[0])
    tree.links.new(shader.outputs[0], out.inputs['Surface'])
    m.cycles.emission_sampling = 'NONE'
    return m, emission.inputs[1]


def _curve(group, label, span, mat, points, radius, widths):
    d = bpy.data.curves.new(label, 'CURVE')
    d.dimensions = '3D'
    d.bevel_depth = radius
    d.bevel_resolution = 0
    spline = d.splines.new('POLY')
    spline.points.add(len(points)-1)
    for p, co, w in zip(spline.points, points, widths):
        p.co = (*co, 1.)
        p.radius = w
    d.materials.append(mat)
    o = _obj(group, label, d, span)
    o.visible_shadow = False
    return o


def _mist_mesh():
    """Shared, noise-eroded vapor. Object alpha stores each parcel's age gain."""
    mesh = bpy.data.meshes.new("Oxygen mist bounds")
    mesh.from_pydata([(x, y, z) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)],
                     [], [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4),
                          (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)])
    mesh.update()
    material, tree, out = _material("Flash-frozen oxygen | turbulent mist")
    mesh.materials.append(material)
    p = _node(tree, "ShaderNodeVolumePrincipled")
    tree.links.new(p.outputs[0], out.inputs["Volume"])
    p.inputs["Density Attribute"].default_value = ""
    p.inputs["Color"].default_value = (.31, .52, .75, 1.)
    p.inputs["Emission Color"].default_value = (.43, .67, 1., 1.)
    co = _node(tree, "ShaderNodeTexCoord").outputs["Generated"]
    radius = _node(tree, "ShaderNodeVectorMath", co, (.5,)*3,
                   operation="DISTANCE").outputs["Value"]
    noise = _node(tree, "ShaderNodeTexNoise", co)
    noise.inputs["Scale"].default_value = 6.
    noise.inputs["Detail"].default_value = 5.
    gain = _node(tree, "ShaderNodeObjectInfo").outputs["Alpha"]
    def op(name, a, b):
        return _node(tree, "ShaderNodeMath", a, b, operation=name).outputs[0]
    field = op("SUBTRACT", noise.outputs["Fac"], op("MULTIPLY", radius, 1.98))
    field = op("MULTIPLY", op("MAXIMUM", field, 0.), gain)
    tree.links.new(op("MULTIPLY", field, 1.5), p.inputs["Density"])
    tree.links.new(op("MULTIPLY", field, 4.2), p.inputs["Emission Strength"])
    return mesh


def build_softened_plasma_wake(legs: Sequence[tuple[int, Sequence[float]]],
                               scene: bpy.types.Scene | None = None, *,
                               seed: int = 5781) -> bpy.types.Collection:
    """Follow the linear dart, aging each three-frame segment independently."""
    if len(legs) < 2 or any(x[0] >= y[0] for x, y in zip(legs, legs[1:])):
        raise ValueError("legs must contain increasing integer frame/position pairs")
    group = _collection(scene or bpy.context.scene, "V2 | 05 Ion mist")
    rng = Random(seed)
    u = rng.uniform
    spark, _ = _glow("Cold metal spray", (.47, .71, 1.), 7., True)
    mist = _mist_mesh()
    for (a, x), (z, y) in zip(legs, legs[1:]):
        v = (V(y) - V(x)) / (z-a)
        if v.length < .00001:
            continue
        n = v.orthogonal().normalized()
        b = v.cross(n).normalized()
        for index, (start, stop, last) in enumerate(_wake_sections(a, z)):
            at = V(x) + v*(start-a)
            length = stop - start
            mat, power = _glow("Expanding ion front", (.43, .71, 1.), 19., True)
            _keys(power, "default_value",
                  [(start+dt, w) for dt, w in ((0, 19.), (5, 14.), (12, 6.8),
                                              (21, 1.6), (33, .48), (45, .11), (51, 0.))])
            for strand in range(3):
                phase = u(0, tau)
                pts, widths = [], []
                for j in range(30):
                    t = j/29
                    curl = n*(sin(13*t + phase) + u(-.54, .54))
                    curl += b*(cos(21*t + phase) + u(-.48, .48))
                    pts.append(v*(length*t) + curl*(.044 + .089*strand))
                    widths.append(sin(pi*t)**.55 * u(.15, 1.34) *
                                  (.035 if rng.random() < .2 else 1.))
                o = _curve(group, "Shedding oxygen", (start, last), mat, pts,
                           (.028, .018, .011)[strand], widths)
                o.data.bevel_factor_mapping_end = 'SPLINE'
                _keys(o.data, "bevel_factor_end", [(start, .001), (stop, 1.)])
                drift = n*u(-1.48, 1.48) + b*u(-1.21, 1.21)
                _keys(o, "location", [(start, at), (stop, at), (stop+45, at+drift)])
                _keys(o, "rotation_euler", [(stop, (0.,)*3), (stop+45, tuple(drift*.17))])
            if index % 3 == 0:
                o = _obj(group, "Residual vapor", mist, (stop, last))
                o.rotation_euler = v.to_track_quat('X', 'Z').to_euler()
                p = at + v*(length*.55)
                _keys(o, 'location', [(stop, p), (stop+45, p+drift*1.3)])
                _keys(o, 'scale', [(stop, (1.6, .28, .21)), (stop+45, (3.7, 1.3, .97))])
                _keys(o, 'color', [(stop+age, (1., 1., 1., gain))
                                   for age, gain in [(0, 1.), (12, .65), (27, .14), (45, 0.)]])
            for _ in range(5):
                born = rng.randint(start, stop)
                p = at + v*(born-start)
                drift = n*u(-1.8, 1.8) + b*u(-1.8, 1.8) - v*u(.21, .7)
                end = born + rng.randint(8, 19)
                o = _curve(group, "Ion spall", (born, min(960, end)), spark,
                           [V(), drift*.11, drift*.31], u(.009, .029), [0., 1., 0.])
                _keys(o, "location", [(born, p), (end, p+drift)])
                _keys(o, "scale", [(born, (1.,)*3), (end, (.01,)*3)])
    return group


def _trim(owner, prop, first):
    """Reserve only the incoming shot's range on a legacy camera/planet."""
    data = owner.id_data
    action = data.animation_data and data.animation_data.action
    if not action:
        return
    path = prop if data == owner else owner.path_from_id(prop)
    for fc in action.fcurves:
        if fc.data_path != path:
            continue
        for i in reversed(range(len(fc.keyframe_points))):
            k = fc.keyframe_points[i]
            if k.co.x > first-1:
                fc.keyframe_points.remove(k, fast=True)
            elif k.co.x == first-1:
                k.interpolation = 'CONSTANT'
        fc.update()


def _guarded(owner, path, samples):
    first, value = samples[0]
    _trim(owner, path, first)
    _keys(owner, path, [(first-.36, value), *samples])


def _camera(scene, cam, origin, poses, lens):
    scene.camera = cam
    cam.data.clip_end = max(cam.data.clip_end, 2000)
    scene.render.use_motion_blur = True
    first = poses[0].frame
    if first == 961:
        # Lens/shutter are constant in the 45s camera until this cut.
        for owner, path in ((cam.data, 'lens'), (scene.render, 'motion_blur_shutter')):
            _trim(owner, path, first)
            _keys(owner, path, [(960, getattr(owner, path))], 'CONSTANT')
    positions, rotations, focus = [], [], []
    previous = None
    for frame, eye, aim, roll in poses:
        look = V(aim)-V(eye)
        q = look.to_track_quat('-Z', 'Y') @ Euler((0., 0., roll)).to_quaternion()
        previous = q.to_euler('XYZ', previous) if previous is not None else q.to_euler('XYZ')
        positions.append((frame, origin+V(eye)))
        rotations.append((frame, previous))
        focus.append((frame, look.length))
    for owner, path, values in (
            (cam, "location", positions), (cam, "rotation_euler", rotations),
            (cam.data.dof, "focus_distance", focus),
            (cam.data, "lens", [(first, lens), (poses[-1].frame, lens)]),
            (scene.render, "motion_blur_shutter", [(first, .48), (poses[-1].frame, .48)])):
        _guarded(owner, path, values)


def _planet(scene):
    planet = scene.objects.get("Jupiter | perijove")
    if planet is None or planet.type != 'MESH':
        raise ValueError("Build the 45s 'Jupiter | perijove' sphere before Act 6")
    return planet


def _close_planet(group, planet, origin):
    # Private copy of the packed, UV-mapped 145 m plate. Keep the dark limb.
    mesh = planet.data.copy()
    o = _obj(group, "Perijove | through ash", mesh, CLOSE, origin+V((66., 765., 106.)))
    o.rotation_euler = (.05, -.19, 1.25)
    o.scale = (1.69,)*3
    o.visible_shadow = False
    if mesh.materials and mesh.materials[0] and mesh.materials[0].use_nodes:
        mat = mesh.materials[0].copy()
        mesh.materials[0] = mat
        tree = mat.node_tree
        surface = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL').inputs['Surface']
        if surface.is_linked:
            shader = surface.links[0].from_socket
            dark = _node(tree, "ShaderNodeBsdfDiffuse", (.001, .001, .001, 1))
            dim = _node(tree, "ShaderNodeMixShader", .56, shader, dark.outputs[0])
            tree.links.new(dim.outputs[0], surface)


def _wide_planet(planet, center, poses):
    for path in ("location", "scale"):
        _trim(planet, path, 961)
    positions, sizes = [], []
    for frame, eye, aim, _ in poses:
        t = (frame-1033)/119
        forward = (V(aim)-V(eye)).normalized()
        positions.append((frame, center + V(eye) + forward*975 + V((8.-18*t, 0., 14.))))
        sizes.append((frame, (1.96-.14*t,)*3))
    _guarded(planet, 'location', positions)
    _guarded(planet, 'scale', sizes)


def _cool(frame):
    t = max(0., min(1., (frame-1105)/47))
    return t*t*(3-2*t)


def _plume_material(lobe, times):
    m, tree, out = _material("Flashover | " + lobe.kind)
    p = _node(tree, 'ShaderNodeVolumePrincipled')
    tree.links.new(p.outputs[0], out.inputs['Volume'])
    p.inputs['Density Attribute'].default_value = 'density'
    p.inputs['Color'].default_value = (.042, .032, .026, 1.)

    def math_node(op, a, b):
        return _node(tree, 'ShaderNodeMath', a, b, operation=op).outputs[0]

    def distance(point):
        return _node(tree, "ShaderNodeVectorMath", xyz, point,
                     operation='DISTANCE').outputs['Value']

    def attr(name):
        return _node(tree, 'ShaderNodeAttribute', attribute_name=name).outputs['Fac']

    xyz = _node(tree, 'ShaderNodeTexCoord').outputs['Object']
    noise = _node(tree, 'ShaderNodeTexNoise', xyz)
    noise.inputs['Scale'].default_value = 2.75
    noise.inputs['Detail'].default_value = 5.
    turbulence = noise.outputs['Fac']
    # The cache domain runs from 0 to 10. Taper both emission and extinction
    # before the six faces of the box, even on the oldest SMOKE frames.
    radius = math_node('ADD', 4., math_node('MULTIPLY', turbulence, .92))
    edge = math_node('SUBTRACT', radius, distance((5., 5., 5.)))
    fade = math_node('MINIMUM', 1., math_node('MAXIMUM', 0., edge))
    kind = lobe.kind
    # Normalize extinction by the world-space path length. Stacked foreground
    # core volumes must not cover the ignition in opaque soot.
    density = {'soot': 8.3, 'fire': 3.9, 'core': 1.38}[kind] / lobe.scale
    opacity = math_node('MULTIPLY', fade, density)
    tree.links.new(opacity, p.inputs['Density'])
    if kind == 'soot':
        return m

    shock = math_node('SUBTRACT', math_node('MULTIPLY', turbulence, 2.9),
                      distance((5.65, 3.21, 5.22)))
    shock = math_node('POWER', math_node('MAXIMUM', 0., shock), 2.)
    carbon = math_node('MULTIPLY', shock, attr('density'))
    fire = math_node('POWER', math_node('MAXIMUM', 0., attr('flame')), 3.2)
    energy = math_node('ADD', math_node('MULTIPLY', carbon, 2.9), fire)
    energy = math_node('MULTIPLY', math_node('MULTIPLY', energy, fade), 1.)
    tree.links.new(energy, p.inputs['Emission Strength'])
    heat_grid = math_node('MAXIMUM', 0., math_node('MINIMUM', 1., attr('temperature')))
    temp = math_node('MULTIPLY', heat_grid, 1.)
    temperature = math_node('ADD', temp, 1.)
    blackbody = _node(tree, 'ShaderNodeBlackbody', temperature)
    tree.links.new(blackbody.outputs[0], p.inputs['Emission Color'])
    powers, base, variation = [], [], []
    for f in times:
        age = f-lobe.start
        cool = _cool(f)
        peak = (245 if kind == 'core' else 76) / lobe.scale
        floor = max(lobe.kelvin*.84, 6500 if kind == 'core' else 2400)
        powers.append((f, peak*(.62 + 1.12*exp(-age/18))*(1-.986*cool)))
        base.append((f, floor*(1-cool) + 1060*cool))
        variation.append((f, (lobe.kelvin-floor)*(1-cool) + 180*cool))
    _keys(energy.node.inputs[1], "default_value", powers)
    _keys(temperature.node.inputs[1], "default_value", base)
    _keys(temp.node.inputs[1], "default_value", variation)
    return m


def _volumes(group, origin, path, span, lobes, rng):
    for i, lobe in enumerate(lobes):
        start, end = max(span[0], lobe.start), span[1]
        label = f"{span[0]} | {lobe.kind} {i:02d}"
        v = bpy.data.volumes.new(label)
        v.filepath = str(path).replace(chr(92), '/')
        v.is_sequence = True
        v.frame_start = 1
        v.frame_duration = 1152
        v.velocity_scale = 0
        offsets = _offsets(lobe, span)
        _keys(v, 'frame_offset', offsets)
        times = [f for f, _ in offsets if start <= f <= end]
        v.materials.append(_plume_material(lobe, times))
        o = _obj(group, label, v, (start, end))
        o.rotation_euler = (rng.uniform(-.66, .72), rng.uniform(-1., 1.), rng.uniform(-pi, pi))
        rot = o.rotation_euler.to_matrix()
        drift = V((rng.uniform(-.012, .012), .003, .024 if lobe.kind == 'soot' else .004))
        positions, scales = [], []
        for f in times:
            age = f - lobe.start
            scale = lobe.scale*(.18 + .8*(1-exp(-age/11)) + age*.0024)
            pivot = V((5.65, 3.21, 5.22)).lerp(V((5., 5., 5.)), min(.78, age*.009))
            at = origin + V(lobe.offset) + drift*(age*lobe.scale)
            positions.append((f, at - rot @ pivot * scale))
            scales.append((f, (scale,)*3))
        _keys(o, "location", positions)
        _keys(o, "scale", scales)


def _light(group, name, point, span, radius, curve, aim=None):
    light = bpy.data.lights.new(name, 'POINT' if aim is None else 'AREA')
    light.color = (1., .254, .046)
    o = _obj(group, name, light, span, point)
    if aim is None:
        light.shadow_soft_size = radius
    else:
        light.shape = 'DISK'
        light.size = radius
        o.rotation_euler = (aim-point).to_track_quat('-Z', 'Y').to_euler()
    _keys(light, "energy", curve)
    _keys(light, "color", [(f, (1., .254-.199*_cool(f), .046-.04*_cool(f))) for f, _ in curve])
    return o


def _metals(materials: Materials, wide=False):
    steel = materials.get("steel")
    if steel is None:
        steel, tree, out = _material("Heat-blued tungsten")
        p = _node(tree, 'ShaderNodeBsdfPrincipled')
        p.inputs['Base Color'].default_value = (.133, .12, .111, 1.)
        p.inputs['Metallic'].default_value = .73
        p.inputs['Roughness'].default_value = .37
        tree.links.new(p.outputs[0], out.inputs['Surface'])
    hot = materials.get("hot")
    if hot is None or wide:
        hot, power = _glow("Molten weld", (1., .151, .019), 23.)
        if wide:
            _keys(power, 'default_value', [(1033, 29.), (1105, 21.), (1130, 5.), (1152, .34)])
    return steel, hot


def _section(source, sign, label, cut):
    """Cut private static meshes in fleet coordinates, preserving UV layers."""
    part = bpy.data.collections.new(label)
    for src in source.all_objects:
        if src.type != 'MESH' or src.hide_render:
            continue
        bm = bmesh.new()
        try:
            bm.from_mesh(src.data)
            # Appended, unlinked libraries may have stale matrix_world caches.
            transform = src.matrix_basis.copy()
            item = src
            while item.parent:
                transform = item.parent.matrix_basis @ item.matrix_parent_inverse @ transform
                item = item.parent
            bm.transform(transform)
            # Local origin is the hinge, at the bridge or manifold.
            bmesh.ops.translate(bm, verts=list(bm.verts), vec=(-cut, 0., 0.))
            bm.normal_update()
            bmesh.ops.bisect_plane(
                bm, geom=list(bm.verts)+list(bm.edges)+list(bm.faces),
                plane_co=(0., 0., 0.), plane_no=(1., -.19, .16),
                dist=.0001, clear_inner=sign > 0, clear_outer=sign < 0)
            if not bm.faces:
                continue
            mesh = bpy.data.meshes.new(label)
            bm.to_mesh(mesh)
            for slot in src.material_slots:
                mesh.materials.append(slot.material)
            mesh.update()
            part.objects.link(bpy.data.objects.new(src.name + " | torn", mesh))
        finally:
            bm.free()
    if not part.objects:
        raise ValueError("Empty half: expected centered fleet meshes in " + source.name)
    return part


def _fracture(group, source, pivot, rotation, scale, hit, hot, rng, *, cut=0., tank=False):
    for sign in (-1, 1):
        half = _section(source, sign, f"{source.name} | {sign:+d}", cut)
        o = _instance(group, "Structural failure", half, CLOSE)
        o.scale = (scale,)*3
        delta = V((.16, -.09, .11) if tank else (.26, -.41, .18)) * sign
        pull = Euler(rotation).to_matrix() @ V((1.34, -.47, .57))*sign
        if tank:
            pull *= .54
        times = [(hit, 0.), (hit+5, .28), (hit+17, .61), (1032, 1.)]
        _keys(o, 'location', [(f, pivot + pull*x) for f, x in times])
        _keys(o, 'rotation_euler', [(f, V(rotation) + delta*x) for f, x in times])
        # Short, fine streaks of cooling metal shed from the moving cut.
        # Keep the fracture RNG cadence independent of the spark animation.
        for i in range(18):
            y, z = rng.uniform(-1.54, 1.54), rng.uniform(-1.18, 1.18)
            p = V((.19*y-.16*z, y, z))
            born = hit+rng.randint(0, 9)
            drift = V((-rng.uniform(.25, .88)*sign, -.27+.26*y, rng.uniform(-.32, .32)))
            radius = rng.uniform(.004, .013)
            extent = .085 if i % 3 == 0 else .23
            path = [extent*(drift*t + V((0., .08*t*t, .04*z*t*t)))
                    for t in (0., .25, .5, .75, 1.)]
            spark = _curve(group, "Molten spatter", (born, 1032), hot, path,
                           radius, [.22, .55, .87, 1., .44])
            spark.parent = o
            scales, points = [], []
            for f in range(born, 1033, 4):
                strength = rng.uniform(.36, 1.4)
                # The gap between pulses hides the return to the tear face.
                for age, amount in ((0, .001), (1, strength), (3, .001)):
                    scales.append((f+age, (amount,)*3))
                    points.append((f+age, p + drift*(.15*age*strength)))
            _keys(spark, 'location', points)
            _keys(spark, 'scale', scales)


def _plate(group_name, steel, hot, beam=False):
    """Extrude a torn sheet or an actual I-section with one incandescent end."""
    if beam:
        ring = [(-.09,-.12), (.09,-.12), (.09,-.09), (.014,-.09), (.014,.09),
                (.09,.09), (.09,.12), (-.09,.12), (-.09,.09), (-.014,.09),
                (-.014,-.09), (-.09,-.09)]
    else:
        ring = [(-.35,-.025), (.34,-.03), (.39,.013), (.17,.02), (-.34,.047)]
    n = len(ring)
    verts = [(x + .047*sin(i*14+x), y, z + (.09*y if x>0 else 0.))
             for x in (-.6, .6) for i, (y, z) in enumerate(ring)]
    faces = [(i, (i+1)%n, (i+1)%n+n, i+n) for i in range(n)]
    faces.extend([tuple(reversed(range(n))), tuple(range(n, 2*n))])
    mesh = bpy.data.meshes.new(group_name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(steel)
    mesh.materials.append(hot)
    mesh.polygons[-1].material_index = 1
    mesh.update()
    return mesh


def _debris(group, origin, rng, steel, hot):
    u = rng.uniform
    meshes = [_plate("Hung armour", steel, hot), _plate("Torn girder", steel, hot, True)]
    sites = [((-7., -4., 0.), 961), ((-2., -1., 0.), 962), ((5.4, -4., 0.), 968),
             ((5., -4., -.4), 992)]
    for i in range(PLATES + SPARKS):
        site, hit = sites[i%4]
        spark = i >= PLATES
        born = hit + int(u(0, min(1028-hit, 61)) * rng.random())
        at = origin + V(site) + V((u(-1., 1.), u(-.76, .31), u(-1.4, 1.4)))
        age = rng.randint(15, 36) if spark else rng.randint(26, 55)
        last = min(1032, born + age)
        if i % 7 == 0:
            # Pass an off-axis mark just ahead of the lens, then clear frame.
            target = origin + V((u(-1.35, 1.35), -21., u(-.61, .84)))
            velocity = (target-at) / (age*.8)
        else:
            velocity = V((u(-.34, .34), u(-.47, -.023), u(-.22, .22)))
        if spark:
            velocity *= 1.58
            o = _curve(group, "Arc flash", (born, last), hot,
                       [V(), -velocity*.33, -velocity*1.3], u(.004, .022), [.4, 1., 0.])
            _keys(o, 'scale', [(born, (1.,)*3), (born+age, (.005,)*3)])
        else:
            o = _obj(group, "Ballistic spall", meshes[1 if i%3 == 0 else 0], (born, last))
            size = u(.046, .52) if i%7 else u(.046, .18)
            o.scale = (size*u(1., 2.24), size, size)
            rot = V([u(-pi, pi) for _ in range(3)])
            spin = V([u(-.28, .28) for _ in range(3)])
            _keys(o, 'rotation_euler', [(born, rot), (last, rot+spin*(last-born))])
        _keys(o, 'location', [(born, at), (last, at+velocity*(last-born))])


def build_act6a_close_detonation(scene: bpy.types.Scene, cam: bpy.types.Object,
                                fleet_collections: Collections, vdb_path: str,
                                materials: Materials, frame_start: int = 961,
                                frame_end: int = 1032) -> bpy.types.Collection:
    """Cut to a separate +5 km stage. Call before the wide build."""
    if (frame_start, frame_end) != CLOSE:
        raise ValueError("Locked 24 fps edit requires F961..1032")
    planet = _planet(scene)
    carrier, bridge, tanker = (fleet_collections[k] for k in (CARRIER, BRIDGE, TANKER))
    rng = Random(60192)
    group = _collection(scene, "V2 | 06A Breach")
    origin = V(POCKET)
    _camera(scene, cam, origin, _close_moves(), 35.)
    _close_planet(group, planet, origin)
    steel, hot = _metals(materials)
    _fracture(group, carrier, origin+V((-9.28, -3.5, .17)), (.33, -.17, 1.24),
              .88, 961, hot, rng)
    _fracture(group, bridge, origin+V((-2., .6, -.15)), (-.24, -.09, 1.24),
              .89, 964, hot, rng, cut=-6.85)
    # Turn the +X tank train nearly upright to silhouette two spheres at right.
    _fracture(group, tanker, origin+V((8.32, -3., .11)), (.38, -1.35, 1.25),
              1.04, 968, hot, rng, tank=True)
    _debris(group, origin, rng, steel, hot)
    _volumes(group, origin, vdb_path, CLOSE, _close_lobes(), rng)
    for x, y, z, f in [(-7., -4.6, .1, 961), (-2., -.5, .1, 964)]:
        _light(group, "Magazine", origin+V((x, y, z)), (f, 1032), .8,
               [(f, 12400.), (f+6, 2800.), (f+22, 830.), (1032, 580.)])
    _light(group, "Flashover", origin+V((4.9, -5.6, .18)), (968, 1032), 2.3,
           [(968, 29000.), (972, 54700.), (983, 8200.), (994, 39000.), (1032, 4800.)])
    _light(group, "Reflected heat", origin+V((3., -8., -3.)), (968, 1032), 6.,
           [(968, 470.), (978, 2400.), (994, 3100.), (1032, 550.)], origin)
    return group


def _wrecks(group, center, sources, hot, rng):
    u = rng.uniform
    for i in range(HALVES):
        a = tau*i/HALVES + u(-.17, .17)
        direction = V((cos(a), u(-.81, -.24), sin(a)*.74))
        start = 1033 + max(0, i-7)*4
        o = _instance(group, "Expelled half", sources[i%2], (start, 1152))
        o.scale = (u(.62, 1.19),)*3
        base = center + V((0., -7., 0.)) + direction*u(10., 18.)
        velocity = direction*u(.22, .47)
        finish = base + velocity*(1152-start)
        rot = V((u(-pi, pi), -a, u(-.73, .73)))
        spin = V((u(-2.4, 2.4), u(-1.7, 1.7), u(-2., 2.)))
        _keys(o, 'location', [(start, base), (1152, finish)])
        _keys(o, 'rotation_euler', [(start, rot), (1152, rot+spin)])
        # Ballistic ejecta inherit some ship velocity, then lag behind.
        for j in range(28):
            born = start + 2*j + rng.randint(0, 7)
            life = rng.randint(13, 40)
            p = base + velocity*(born-start) + V([u(-.87, .87) for _ in range(3)])
            loose = V([u(-.047, .047) for _ in range(3)]) + velocity*.21
            ember = _curve(group, "Wake | incandescent steel", (born, born+life), hot,
                           [V(), -velocity*.72, -velocity*u(1.4, 4.4)], u(.028, .099),
                           [.27, 1., 0.])
            _keys(ember, 'location', [(born, p), (born+life, p+loose*life)])
            _keys(ember, 'scale', [(born, (1.,)*3), (born+life, (.005,)*3)])


def build_act6b_wide_inferno(scene: bpy.types.Scene, cam: bpy.types.Object,
                            fleet_center: Sequence[float], vdb_path: str,
                            wreck_collections: Collections, materials: Materials,
                            frame_start: int = 1033, frame_end: int = 1152
                            ) -> bpy.types.Collection:
    """Return to the main fleet and let the blast cool over the last 48 frames."""
    if (frame_start, frame_end) != WIDE:
        raise ValueError("Locked 24 fps edit requires F1033..1152")
    planet = _planet(scene)
    sources = [wreck_collections[k] for k in WRECKS]
    center = V(fleet_center)
    rng = Random(61033)
    group = _collection(scene, "V2 | 06B Chain reaction")
    poses = _wide_moves()
    _camera(scene, cam, center, poses, 46.)
    _wide_planet(planet, center, poses)
    _volumes(group, center, vdb_path, WIDE, _wide_lobes(), rng)
    _, hot = _metals(materials, wide=True)
    _wrecks(group, center, sources, hot, rng)
    for i, (x, y, z) in enumerate(((0, -17, -2), (-17, -3, 1), (14, -3, 2),
                                   (3, 13, -11), (-10, -12, -14), (14, -9, -11))):
        p = center + V((x, y, z))
        aim = None if i < 4 else center + V((x*3, 12., 6.))
        power = (1150000, 470000, 550000, 340000, 220000, 260000)[i]
        curve = [(1033, .79), (1039+i, 1.), (1052+i, .69), (1078, .92),
                 (1096, .67), (1105, .53), (1118, .34), (1134, .07), (1152, .004)]
        _light(group, "Cascade | blast spill", p, WIDE, 6. if aim is None else 16.,
               [(f, energy*power) for f, energy in curve], aim)
    return group


# Frame, broad red halation, horizontal flare, exposure in stops.
PRINT = [(960, .15, .21, 0.), (961, .19, .23, -.21), (968, .32, .41, -.46),
         (972, .42, .56, -.74), (983, .24, .32, -.42), (994, .39, .51, -.62),
         (1032, .29, .37, -.37), (1033, .36, .46, -.31), (1055, .31, .39, -.25),
         (1096, .27, .32, -.19), (1105, .21, .26, -.16), (1128, .10, .09, -.42),
         (1152, .035, .021, -.72)]


def configure_v2_compositor(scene: bpy.types.Scene, frame_end: int = 1152
                            ) -> bpy.types.CompositorNodeTree:
    """Replace the legacy compositor. Film grain/dirt stay in the PNG worker."""
    if frame_end != 1152:
        raise ValueError("Locked edit requires 1152 frames")
    scene.frame_start, scene.frame_end = 1, frame_end
    scene.render.fps, scene.render.fps_base = 24, 1.
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Punchy'
    scene.use_nodes = True
    tree = scene.node_tree
    tree.animation_data_clear()
    tree.nodes.clear()

    def comp(kind, x, y, *args, **kw):
        n = _node(tree, "CompositorNode" + kind, *args, **kw)
        n.location = (x, y)
        return n

    src = comp("RLayers", -1080, 200).outputs[0]
    grade = comp("Exposure", -840, 200, src, 0.)
    pic = grade.outputs[0]
    fog = comp("Glare", -590, 420, pic, glare_type="FOG_GLOW", quality="HIGH",
               threshold=1.8, size=7, mix=-.16)
    bloom = comp("Glare", -590, 10, pic, glare_type="FOG_GLOW", quality="HIGH",
                 threshold=4., size=9, mix=1.)
    tint = comp("MixRGB", -350, 10, 1., bloom.outputs[0], (1., .24, .073, 1.),
                blend_type="MULTIPLY")
    halo = comp("MixRGB", -80, 420, .15, fog.outputs[0], tint.outputs[0], blend_type="ADD")
    ray = comp("Glare", -330, -360, pic, glare_type="STREAKS", quality='HIGH',
               threshold=9., streaks=2, angle_offset=0., iterations=4, fade=.93,
               color_modulation=.07, mix=1.)
    flare = comp("MixRGB", 160, 420, .21, halo.outputs[0], ray.outputs[0], blend_type="ADD")
    lens = comp("Lensdist", 390, 420, flare.outputs[0], 0., .004, use_fit=True)
    comp("Composite", 620, 420, lens.outputs[0])
    for channel, socket in enumerate((halo.inputs[0], flare.inputs[0], grade.inputs[1]), 1):
        _keys(socket, "default_value", [(row[0], row[channel]) for row in PRINT])
    return tree


def self_test() -> None:
    """Check actual plans and shutter guards without a Blender installation."""
    from types import SimpleNamespace
    from unittest.mock import patch
    import sys

    assert [b-a+1 for a, b in (ACT5, CLOSE, WIDE)] == [192, 72, 120]
    assert ACT5[1]+1 == CLOSE[0] and CLOSE[1]+1 == WIDE[0] and WIDE[1] == 48*24
    assert PLATES >= 240 and HALVES >= 10
    cuts = [769, 786, 830, 880, 942, 1002]
    sections = [s for a, b in zip(cuts, cuts[1:]) for s in _wake_sections(a, b)]
    assert sections[0][0] == 769 and sections[-1][-1] == 960
    assert all(769 <= a < z <= end <= min(960, z+48) for a, z, end in sections)
    assert all(x[1] == y[0] for x, y in zip(sections, sections[1:]))
    close, wide = _close_moves(), _wide_moves()
    assert [p.frame for p in close] == list(range(961, 1033))
    assert all(p.eye[1] < -20 and dist(p.eye, p.aim) > 20 for p in close)
    assert max(dist(x.eye, y.eye) for x, y in zip(close, close[1:])) < .8
    assert wide[0].frame == 1033 and wide[-1].frame == 1152
    assert all(x.frame < y.frame and dist(x.eye, x.aim) < dist(y.eye, y.aim)
               for x, y in zip(wide, wide[1:]))
    assert _cool(1105) == 0 and _cool(1152) == 1
    assert all(_cool(f) <= _cool(f+1) for f in range(1105, 1152))
    assert PRINT[0][0] == 960 and PRINT[-1][0] == 1152
    assert len(_wide_lobes()) == 18
    assert all(6500 <= l.kelvin <= 9000 if l.kind == 'core' else
               2400 <= l.kelvin <= 3800 if l.kind == 'fire' else l.kelvin == 0
               for l in _wide_lobes())

    # Capture the production guard calls, including the preceding shutter edge.
    fake = SimpleNamespace(animation_data=None)
    fake.id_data = fake
    with patch.object(sys.modules[__name__], '_keys') as record:
        for moves in (close, wide):
            _guarded(fake, 'location', [(p.frame, p.eye) for p in moves])
            samples = record.call_args.args[2]
            assert samples[0] == (moves[0].frame-.36, moves[0].eye)
            assert all(960 < f <= 1152 for f, _ in samples)
            assert all(x[0] < y[0] for x, y in zip(samples, samples[1:]))
        for a, b in (ACT5, CLOSE, WIDE):
            _show(fake, a, b)
            keys = record.call_args.args[2]
            for f in range(1, 1153):
                for t in (f-.24, f+.24):
                    hidden = [value for k, value in keys if k <= t]
                    assert (not (hidden or [True])[-1]) == (a <= f <= b)

    # Every integer frame, even when the volume is hidden. Also bound the
    # half-shutter samples under either integer rounding convention.
    indices = []
    for span, lobes in ((CLOSE, _close_lobes()), (WIDE, _wide_lobes())):
        for lobe in lobes:
            keys = _offsets(lobe, span)
            assert keys[0][0] == 1 and keys[-1][0] == 1152
            assert max(span[0], lobe.start) <= span[1]
            for (a, x), (b, y) in zip(keys, keys[1:]):
                for f in range(a, b):
                    offset = x + (y-x)*(f-a)/(b-a)
                    assert 2 <= f + offset <= 39
                    indices.append(f + round(offset))
            indices.append(1152 + keys[-1][1])
    assert len(indices) == 1152*(len(_close_lobes())+18)
    assert 1 <= min(indices) <= max(indices) <= 40
    print(f"PASS | {len(sections)} wake sections | {len(close)} close + {len(wide)} wide poses"
          f" | {len(indices)} VDB samples, indices {min(indices)}..{max(indices)}"
          " | 24 fps, 1152 frames | cuts and shutter guards OK")


if __name__ == "__main__":
    self_test()
