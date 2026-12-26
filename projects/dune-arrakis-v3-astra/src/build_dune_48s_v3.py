"""Build Arrakis V3 in Blender 4.3.2. Append packed assets and bake directed kinematics.
The original 96 Hz Bullet solver runs in a separate world. VDBs and particles stay external.
"""

from math import atan, cos, exp, pi, radians, sin, tau
import bpy, json, random
from mathutils import Matrix as M, Vector as V, Quaternion as Q
from mathutils.bvhtree import BVHTree
import numpy as np
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import dune_terrain_fx_v3 as fx
import flight_and_cameras_v3 as fc
import sim_newton_sand_v3 as sand
from living_sandworm_v3 import animate_living_sandworm_v3
from functools import lru_cache

T = M.Translation


def R(axis, a):
    return M.Rotation(a, 4, axis)


def s(f, a, b):
    u = min(1, max(0, (f - a) / (b - a)))
    return u * u * (3 - 2 * u)


def mix(a, b, u):
    return a.lerp(b, u)


def grid(a, b):
    return [k / 4 for k in range(a * 4, b * 4 + 1)]


def bake(o, frames, poses):
    last = None
    rows = []
    for m in poses:
        q = m.to_quaternion()
        if last and last.dot(q) < 0:
            q.negate()
        rows.append(dict(pos=m.translation, rot_quat=q))
        last = q
    fc._key_pose(o, frames, rows)


def bullet():
    # Link tensors are in the FL belt frame. Launch over the outside edge,
    # hit the underside of the fender. Shards are in the jaw frame.
    sc = bpy.context.scene
    sc.render.fps = 96

    def box(p, d, vel=None, w=0):
        bpy.ops.mesh.primitive_cube_add(size=1, location=p)
        o = bpy.context.object
        for v in o.data.vertices:
            v.co = V([a * b for a, b in zip(v.co, d)])
        o.data.update()
        bpy.ops.rigidbody.object_add()
        r = o.rigid_body
        r.collision_shape = "BOX"
        r.use_margin = True
        r.collision_margin = 0.002
        r.restitution = 0.54
        r.friction = 0.32
        if vel is None:
            r.type = "PASSIVE"
        else:
            for f in [1, 4, 5]:
                o.location = V(p) + V(vel) * ((min(4, f) - 4) / 96)
                o.rotation_euler.y = w * (min(4, f) - 4) / 96
                o.keyframe_insert("location", frame=f)
                o.keyframe_insert("rotation_euler", frame=f)
                r.kinematic = f <= 4
                r.keyframe_insert("kinematic", frame=f)
        return o

    box((0, 0, 2.92), (18.8, 5.25, 0.31))
    box((0, 0, -2.84), (70, 40, 0.4))
    obs = {}
    for i in range(24, 31):
        b = belt(i, 601)
        obs[i] = box(
            b.translation,
            (0.68, 4.79, 0.32),
            (-6 + (i - 27) * 1.2, 6 + 0.55 * (i - 24), 5 + abs(i - 27)),
            3 * (i - 27),
        )
    for i in range(8):
        box((40 + i * 0.74, 2, -2.6 + 0.05 * i), (0.45, 3, 0.52))
        obs[100 + i] = box(
            (40 + i * 0.74, 0, 0), (0.44, 0.78, 0.15), (0.16, 4 + i * 0.45, -5 - i * 0.34), 3 + i
        )
    world = sc.rigidbody_world
    world.substeps_per_frame = 6
    world.solver_iterations = 30
    world.point_cache.frame_end = sc.frame_end = 284
    out = {i: [] for i in obs}
    for f in range(1, 285):
        sc.frame_set(f)
        if f >= 4:
            for i, o in obs.items():
                out[i].append(o.matrix_world.copy())
    print(
        "BULLET",
        [(i, list(out[i][24].translation - out[i][0].translation)) for i in (27, 103)],
        flush=True,
    )
    assert (out[27][64].translation - out[27][0].translation).length > 0.5
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return out


def belt(i, f):
    D, r = 6.65, 2.17
    length = 4 * D + tau * r
    t = (i * length / 50 + 0.125 * (min(f, 601) - 49) - 6.85) % length
    if t < 2 * D:
        p, a = (t - D, 0, r), 0
    elif t < 2 * D + pi * r:
        a = (t - 2 * D) / r
        p = (D + r * sin(a), 0, r * cos(a))
    elif t < 4 * D + pi * r:
        p, a = (3 * D + pi * r - t, 0, -r), pi
    else:
        a = pi + (t - 4 * D - pi * r) / r
        p = (-D + r * sin(a), 0, r * cos(a))
    return T(p) @ R("Y", a)


def native(a):
    return T(a[:3].tolist()) @ Q((a[6], *a[3:6])).to_matrix().to_4x4()


def pose(m):
    w, x, y, z = m.to_quaternion()
    return [*m.translation, x, y, z, w]


def mouth(f):
    return T((0, 22 * s(f, 793, 939), -22 + 91 * s(f, 743, 907) - 112 * s(f, 920, 1004)))


def bend(f):
    return radians(19 * s(f, 642, 693))


def deck(f):
    return native(sand.poses(f, False)["deck"])


# Grate bar 4 at -26.54. Top of the steel at 11.41.
GRATE = V((-21.99, 0, 11.41))


@lru_cache(None)
def body(f):
    if f < 625:
        x = -102 + 0.125 * (min(f, 601) - 1)
        a = T((x, 0, float(fx.terrain_height(x, 0, fx.seconds(f))) - 0.08)) @ R(
            "X", -0.028 * s(f, 580, 610)
        )
        return mix(a, deck(f) @ T(-GRATE), s(f, 603, 625))
    a = deck(f) @ T(-GRATE)
    if f < 702:
        return a
    # Rear quarter moves off axis. Approach the lip from inside the bore.
    u = s(f, 865, 941)
    p = V((0.08, 7.7 - 7 * s(f, 865, 887), 10.95 - 1.25 * s(f, 841, 865) - 51 * u))
    b = mouth(f) @ T(p) @ R("Y", radians(78 + 6 * u)) @ T((27.047, 0, -7.6))
    return mix(a, b, s(f, 702, 766))


def jaw(f, i):
    h = rest["JAW_LOBE_" + str(i)].translation
    a = (0.136 * s(f, 849, 868) if i == 0 else 0) + (0.88 if i == 0 else 1.02) * s(
        f, 933 + 2 * i, 973 + 2 * i
    )
    return T(h) @ R(V((h.y, -h.x, 0)).normalized(), a) @ T(-h)


@lru_cache(None)
def bogie(k, f):
    p = rest["HARV_BOGIE_" + k].translation
    b = body(f)
    if k[0] == "F":
        b = b @ T((5.5, 0, 6)) @ R("Y", bend(f)) @ T((-5.5, 0, -6))
    z = ang = 0
    if f <= 625:
        c = b @ V((p.x, p.y, 0))
        h = fx.terrain_height(np.array([c.x - 6, c.x, c.x + 6]), c.y, fx.seconds(f))
        z = max(-0.45, min(0.45, float(h.mean() - c.z) + 0.04 * sin(f * 0.4 + p.x)))
        ang = max(-0.1396, min(0.1396, atan((h[0] - h[2]) / 12)))
        if k == "FL":
            t = s(f, 578, 587)
            z = z * (1 - t) - 0.45 * t
            ang = ang * (1 - t) + 0.09 * t
    if k == "RL" and f > 865:
        t = (f - 865) / 24
        return (
            T((-3 * sin(t), -7 * s(f, 865, 896), -12 * t - 4.905 * t * t))
            @ mouth(f)
            @ mouth(865).inverted()
            @ bogie(k, 865)
            @ R("X", 2.45 * t)
            @ R("Y", 2.7 * t)
        )
    return b @ T(p + V((0, 0, z))) @ R("Y", ang)


def shoe(i, f):
    g = bogie("FL", f) @ T((0, 0, -1.94))
    if f <= 601:
        return g @ belt(i, f)
    k = min(280, int(round((f - 601) * 4)))
    return g @ sim[i][k] @ sim[i][0].inverted() @ belt(i, 601)


def hook(n, f, angle=None):
    a = angles[n] if angle is None else angle
    if f <= 865:
        return body(f) @ rest[n] @ R("X", a * s(f, 814, 860))
    t = (f - 865) / 24
    side = 1 if n.endswith("A") else -1
    travel = V((side * 0.76 * t, -3 * s(f, 871, 896), 0.62 * s(f, 865, 870) - 8 * max(t - 0.32, 0) ** 2))
    return (
        mouth(f)
        @ T(travel)
        @ mouth(865).inverted()
        @ hook(n, 865, a)
        @ R("X", 0.84 * s(f, 865, 872) + side * t * t * 1.2)
        @ R("Y", side * 0.87 * t)
    )


def tree(items):
    vs = []
    ps = []
    for n, m in items:
        data = objs[n].data
        base = len(vs)
        vs.extend(m @ v.co for v in data.vertices)
        ps.extend(tuple(base + i for i in p.vertices) for p in data.polygons)
    return BVHTree.FromPolygons(vs, ps)


def contact_fit():
    # Two ranks. Lower four tines to meet the downstream flap.
    for i in range(1, 6):
        n = "CONTACT_FANG_%02d" % i
        m = T((-2.3, 0, -2.65)) @ rest[n]
        objs[n].matrix_world = m
        rest[n] = m

    def teeth(f):
        m = mouth(f) @ jaw(f, 0)
        return tree((n, m @ v) for n, v in rest.items() if n.startswith("CONTACT_FANG"))

    t = teeth(865)
    for n in hooks:
        lo, hi = 0, 0
        while hi < 1.25 and not t.overlap(tree([(n, hook(n, 865, hi))])):
            lo, hi = hi, hi + 0.015
        assert hi < 1.25, (n, "NO HIT")
        for _ in range(16):
            mid = (lo + hi) * 0.5
            if t.overlap(tree([(n, hook(n, 865, mid))])):
                hi = mid
            else:
                lo = mid
        angles[n] = hi
    hits = {
        f: [n for n in hooks if t.overlap(tree([(n, hook(n, f))]))]
        for f in grid(851, 865)
        for t in [teeth(f)]
    }
    print("HOOK", angles, {f: h for f, h in hits.items() if h}, flush=True)
    assert not any(hits[f] for f in hits if f < 865) and len(hits[865]) == 2


def proxies(f):
    a = sand.poses(f + 10, False)
    a["deck"] = pose(body(f) @ T(GRATE))
    # Supply banks fill the receiver on the sloping grate.
    d = {n: list(q) for n, q in a.items()}
    # Horizontal bearing patches at the top of the bent armor and RL rail.
    # The collision boxes represent the local sand pocket, not entire parts.
    ref = mouth(f)
    lip = mouth(865).inverted() @ hook(hooks[0], 865) @ V((0, 0.538, -3.484))
    off = V((0, 0, 1.25 * (1 - s(f, 841, 865))))
    p = lip + V((1.45, -1.27, 0.04)) + off
    b = p - V((3, 0, 0))
    t = s(f, 865, 873)
    if f > 865:
        delta = ref.inverted() @ hook(hooks[0], f) @ V((0, 0.538, -3.484)) - lip
        p += delta
        b += (ref.inverted() @ bogie("RL", f)).translation - (
            mouth(865).inverted() @ bogie("RL", 865)
        ).translation
    d.update(
        plate=pose(ref @ T(p) @ R("X", t * 1.23)),
        bogie=pose(ref @ T(b) @ R("Y", (max(f - 865, 0) / 24) * 2.7)),
        stern=pose(body(f) @ T((-27, 9.05, 7.6))),
        teeth=pose(ref @ jaw(f, 0) @ T((0, 24.02, 10.61))),
    )
    return d


def setup(args):
    global sim, objs, rest, hooks, angles
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sim = bullet()
    names = ["HERO_HARVESTER_V2", "HERO_SHAI_HULUD_V2", "HERO_ORNITHOPTER_V2"]
    with bpy.data.libraries.load(str(args.assets_blend), link=False) as (
        src,
        dst,
    ):
        dst.collections = names[:]
        dst.images = [n for n in src.images if ".hdr" in n]
    sc = bpy.context.scene
    for c in dst.collections:
        sc.collection.children.link(c)
    bpy.context.view_layer.update()
    objs = {o.name: o for o in sc.objects}
    rest = {n: o.matrix_world.copy() for n, o in objs.items()}
    hooks = ["HARV_PLATE_RL_HOOK_" + i for i in "AB"]
    angles = {}
    contact_fit()
    # Cache is the exchange format for MPM, not a substitute for 96 Hz Bullet.
    # Never silently replace a supplied bake used by an existing particle solve.
    cache = args.rigid_cache
    data = dict(frames={str(f): proxies(f) for f in range(575, 1011)}, hinges=angles)
    if cache.exists():
        supplied = json.loads(cache.read_text())
        for f, row in data["frames"].items():
            for name, transform in row.items():
                if not np.allclose(transform, supplied["frames"][f][name], atol=1e-4, rtol=0):
                    raise ValueError(f"Stale rigid cache F{f} {name}. Select a new --rigid-cache path.")
    else:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp.json")
        tmp.write_text(json.dumps(data, allow_nan=False))
        tmp.replace(cache)
    sc["rigid_sha256"] = hashlib.sha256(cache.read_bytes()).hexdigest()
    print("RIG READY", cache, flush=True)
    return sc


def key(o, name, a, b, v=1):
    k = o.data.shape_keys.key_blocks[name]
    for f, r in [(a, 0), (b, v)]:
        k.value = r
        k.keyframe_insert("value", frame=f)


def build_vehicle(sc):
    frames = grid(-1, 1009)
    chassis = [body(f) for f in frames]
    for k in ["STERN", "MID", "BOW"]:
        n = "HARV_HULL_" + k
        bendx = lambda f: (
            T((5.5, 0, 6)) @ R("Y", bend(f)) @ T((-5.5, 0, -6)) if k == "BOW" else M.Identity(4)
        )
        bake(objs[n], frames, (m @ bendx(f) @ rest[n] for m, f in zip(chassis, frames)))
        if objs[n].data.shape_keys:
            key(objs[n], "Buckle_Crack", 642, 693, 0.76)
    for k in ("FL", "FR", "RL", "RR"):
        bake(objs["HARV_BOGIE_" + k], frames, (bogie(k, f) for f in frames))
    F = grid(-1, 673)
    for i in range(50):
        o = objs["HARV_LINK_FL_%02d" % i]
        if 24 <= i <= 30:
            o.parent = None
            bake(o, F, (shoe(i, f) for f in F))
            fx._show(o, -1, 666)
        else:
            bake(o, F, (belt(i, f) for f in F))
    pin = objs["HARV_PIN_FL_HERO"]
    fx._keys(pin, "location", [(601, (0, 2.52, 0)), (605, (0, 3.58, 0)), (621, (-2.4, 6.7, -3.4))])
    key(objs["HARV_FENDER_FL"], "Chain_Strike", 601, 608)
    for k in "LR":
        key(objs["HARV_STRUT_" + k], "Over_Center", 641, 666)
    fx._keys(
        objs["HARV_CRANE_BOOM"],
        "rotation_euler",
        [(639, (0, 0, 0)), (670, (0.3, 0.49, 0.34)), (697, (0.38, 0.32, 0.47))],
    )
    for n in hooks:
        o = objs[n]
        o.parent = None
        bake(o, frames, (hook(n, f) for f in frames))
    for j, k in enumerate("ABC"):
        c = bpy.data.curves.new("Intake " + k, "CURVE")
        c.dimensions = "3D"
        c.bevel_depth = 0.217
        c.bevel_resolution = 3
        sp = c.splines.new("POLY")
        sp.points.add(24)
        o = fx._object(sc, c.name, c)
        o.parent = objs["HARV_HULL_STERN"]
        c.materials.append(objs["HARV_LINK_FL_03"].data.materials[0])
        a, b = [
            rest["HARV_HOSE_" + k + i].translation - rest["HARV_HULL_STERN"].translation for i in "01"
        ]
        for i, p in enumerate(sp.points):
            u = i / 24
            for f in range(622, 733, 2):
                t = max(0, f - 650 - j * 3) / 24
                co = a.lerp(b, u) + V(
                    (
                        -0.6 * u * u * s(t, 0, 1),
                        0.5 * sin(pi * u) + u * exp(-t) * sin(12 * t - 2 * u) * s(t, 0, 0.24) * 2,
                        -0.35 * sin(pi * u) - u * u * (2 + 0.77 * sin(t * 8)) * s(t, 0, 0.7),
                    )
                )
                p.co = (*co, 1)
                p.keyframe_insert("co", frame=f)
    root = fx._object(sc, "Shai-Hulud • axis", None)
    F = grid(739, 1011)
    bake(root, F, (mouth(f) for f in F))
    for o in bpy.data.collections["HERO_SHAI_HULUD_V2"].all_objects:
        if o.parent:
            continue
        o.parent = root
        if o.name.startswith("JAW_LOBE_"):
            bake(o, F, (jaw(f, int(o.name[-1])) @ rest[o.name] for f in F))
    # Bent rear crossmember hooks over the lip while the chassis goes under.
    mat = objs[hooks[0]].data.materials[0]
    for j in range(5):
        bpy.ops.mesh.primitive_cube_add(size=1)
        o = bpy.context.object
        o.name = "Aft spar %d" % j
        for v in o.data.vertices:
            v.co = V([x * y for x, y in zip(v.co, (1.4, 10, 0.75) if j < 2 else (5, 0.58, 0.85))])
        o.data.materials.append(mat)

        def tail(f):
            a = body(min(f, 865)) @ T((-27, 4.8, 8))
            # Let the crossmember tip into the cleft after the hook close-up.
            tip = .85 * s(f, 904.25, 904.75) + .15 * s(f, 905, 913)
            b = (
                mouth(f)
                @ T((-0.6 + 4 * tip, 14 - 7 * s(f, 910, 923),
                     15 + 2.8 * s(f, 870, 901) - 48 * s(f, 911, 940) - 2.4 * tip))
                @ R("X", radians(31) * tip)
                @ R("Y", 1.3)
                @ R("X", 0.45 + 2 * s(f, 910, 940))
            )
            return mix(a, b, s(f, 865, 886)) @ T(((j * 4 - 2, 0, 0) if j < 2 else (0, (j - 3) * 4.45, 0)))

        bake(o, frames, (tail(f) for f in frames))
    for i in range(8):
        bpy.ops.mesh.primitive_cube_add(size=1)
        o = bpy.context.object
        o.name = "Jaw spall %02d" % i
        o.data.materials.append(mat)
        o.scale = (0.44, 0.78, 0.15)
        fx._show(o, 865, 923)
        F = grid(865, 925)
        bake(o, F, (mouth(f) @ T((-42.9, 18.6, 9.7)) @ sim[100 + i][int((f - 865) * 4)] for f in F))
    # A short shower, separate from the granular solve.
    rng = random.Random(865)
    glow = bpy.data.materials.new("Hot shear")
    glow.use_nodes = True
    p = glow.node_tree.nodes.get("Principled BSDF")
    p.inputs["Emission Color"].default_value = (1, 0.134, 0.016, 1)
    p.inputs["Emission Strength"].default_value = 19
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1)
    seed = bpy.context.object
    seed.data.materials.append(glow)
    for i in range(76):
        o = seed if not i else fx._object(sc, "shear", seed.data)
        f0 = 865 + rng.randrange(4)
        f1 = f0 + rng.randrange(4, 13)
        v = V((rng.uniform(-13, 12), rng.uniform(-7, 3), rng.uniform(-4, 10)))
        origin = V((rng.uniform(-1.5, 1.6), 19.2, rng.uniform(9.1, 10.4)))
        o.scale = (0.014, 0.014, 0.058)
        o.rotation_euler = v.to_track_quat("Z", "Y").to_euler()
        fx._show(o, f0, f1)
        fx._keys(
            o,
            "location",
            [
                (f, mouth(f) @ (origin + t * v + V((0, 0, -4.905 * t * t))))
                for f in range(f0 - 1, f1 + 2)
                for t in [(f - f0) / 24]
            ],
        )
    for i in range(30):
        o = fx._object(sc, "Pin ejecta", seed.data)
        v = V((rng.uniform(-9, 7), rng.uniform(1, 6), rng.uniform(-6, 6)))
        p = shoe(27, 601) @ V((0, 2.68, 0))
        o.scale = (0.008, 0.008, 0.037)
        o.rotation_euler = v.to_track_quat("Z", "Y").to_euler()
        fx._show(o, 601, 601 + rng.randint(2, 8))
        fx._keys(
            o,
            "location",
            [
                (f, p + v * t + V((0, 0, -4.905 * t * t)))
                for f in range(600, 612)
                for t in [(f - 600.8) / 24]
            ],
        )
    # Sun occluder on the independent macro set uses the hero pin mesh.
    shadow = fx._object(sc, "FL27 • macro shadow", pin.data)
    shadow.visible_camera = False
    shadow.scale = (0.27,) * 3
    for f, x in [(1, -0.21), (48, -0.025), (481, -0.17), (541, -0.024), (576, 0.068)]:
        shadow.location = V((x, 0, 0.005)) + V((-0.454, 0.891, 0.213)) * 0.42
        shadow.keyframe_insert("location", frame=f)
    fx._keys(shadow, "hide_render", [(1, False), (49, True), (481, False), (577, True)], "CONSTANT")


def state(f):
    d = body(f) @ T(GRATE)
    h = hook(hooks[0], f) @ V((0, 0.538, -3.484))
    return dict(
        pin=tuple(shoe(27, min(f, 604)) @ V((0, 2.52, 0))),
        bogie_fl=tuple(bogie("FL", f).translation),
        bogie_rl=tuple(bogie("RL", f).translation),
        deck_eye=tuple(d @ V((-7.4, -2.4, 4.8))),
        deck_aim=tuple(d @ V((-0.93, 0, 0.06))),
        deck_roll=d.to_euler().x,
        breach=tuple(mouth(f) @ V((0, 0, 13))),
        stern=tuple(body(f) @ V((-27, 5, 10))),
        contact=tuple(h),
        maw=tuple(mouth(f) @ V((0, 23, 10))),
    )


def cameras(sc, flight):
    def query(f):
        return {**flight(f), **state(f)}

    query.terrain = flight.terrain
    query.sources = flight.sources
    cams = fc.build_v3_cameras(sc, query)
    return cams


def polish(sc):
    def cam(id, view, stop=None):
        o = sc.objects["CAM_" + id]
        if stop:
            o.data.dof.aperture_fstop = stop
        shot = fc.SHOTS[id]
        frames = range(shot.lo - 2, shot.hi + 3)
        rows = []
        for f in frames:
            eye, aim, roll = view(f)
            rows.append(
                dict(pos=eye, rot_quat=fc._look(eye, aim, roll), focus_distance=(V(eye) - V(aim)).length)
            )
        fc._key_pose(o, frames, rows)
        if id not in ("S05", "S06"):
            fc._key_series(o.data, "dof.focus_distance", frames, ((r["focus_distance"],) for r in rows))

    def contact_cam(f):
        u = s(f, 870, 888)
        loc = mouth(f) @ V((0, 19.45, 10.1))
        target = loc.lerp(bogie("RL", f).translation, u * 0.97)
        eye = target + V((26 - 28 * u, 5 - 7 * u, 27 + 63 * u))
        return eye, target, -0.05

    cam("S13", contact_cam, 16)

    def light(name, loc, power, hue, size):
        light = bpy.data.lights.new(name, "POINT")
        o = fx._object(sc, name, light)
        light.energy = power
        light.color = hue
        light.shadow_soft_size = size
        o.parent = sc.objects["Shai-Hulud • axis"]
        o.location = loc
        fx._show(o, 741, 991)

    light("Sand bounce", (-6, 16, 15), 3700, (1, 0.71, 0.46), 4)
    light("Shear edge", (5, 15, 16), 2500, (0.65, 0.8, 1), 3)
    light("Under lip", (-8, 9, -1), 6000, (1, 0.42, 0.19), 5)
    light("Crown", (-4, 1, 25), 32000, (1, 0.76, 0.52), 14)

    def pin(f):
        u = (f - 49) / 59
        # Arc fixed to terrain through the planted portion.
        p = shoe(27, f) @ V((0, 2.52, 0))
        return (p.x + 1.14 - 2 * u, 14.42, 1.48), p + V((0.14, 0, 0.15)), 0.035

    cam("S02", pin, 8)
    # The camera follows the descending pin. Keep moving sand legible on that insert.
    fx._keys(sc.render, "motion_blur_shutter", [(48, .5), (49, .12), (109, .5)], "CONSTANT")
    cam(
        "S05",
        lambda f: (
            (-128.8 - 1.3 * (f - 319) / 24, 81, 14.1),
            (-128.8 + 1 * (1 - s(f, 258, 318)), 23, 11.05),
            0,
        ),
    )
    cam("S06", lambda f: ((-335, 511, 114), (-84, 0, 3), 0))

    def deck(f):
        m = body(f) @ T(GRATE)
        a = s(f, 628, 674)
        b = s(f, 667, 683)
        eye = V((-8.85, -5.3, 4.15)).lerp(V((-3.185, -4.44, 2.8)), a)
        eye.z -= 3.28 * b
        return m @ eye, m @ V((-0.53 - 2.43 * a, 0.2, -0.12 - 0.32 * b)), m.to_euler().x * 0.5 - 0.1

    cam("S09", deck)
    for x, y in [(-3.1, -3.5), (-1.85, -2.2)]:
        lamp = bpy.data.lights.new("Fan well", "POINT")
        lamp.color = (1, 0.62, 0.31)
        lamp.energy = 44
        lamp.shadow_soft_size = 0.47
        o = fx._object(sc, "Service lamp", lamp)
        o.parent = sc.objects["HARV_DECK_GRATE_STERN"]
        o.location = (x - 1.49, y, -0.39)
        fx._show(o, 625, 696)
    cam(
        "S10",
        lambda f: (
            (2 - 14 * s(f, 695, 739), 223, 470),
            (-30 + 23 * s(f, 695, 739), -9, -7),
            -0.145,
        ),
    )
    sc.objects["CAM_S11"].data.dof.aperture_fstop = 13
    # Distant erg crests intercept the 12 degree sun over the aftermath foreground.
    # Keep the local Basin relief and contact shadows, including those in the crater.
    fx._keys(sc.objects["Erg"], "visible_shadow", [(1008, True), (1009, False)], "CONSTANT")
    sc.objects["FL27 • macro shadow"].scale = (0.16,) * 3
    sc.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.61
    # The bank and feed shelf are Newton-only collision surfaces.
    # The steel grate already exists on the asset in the exact solver pose.
    # Dark bore behind the cylinder.
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=26, depth=2)
    o = bpy.context.object
    o.name = "Deep bore"
    o.parent = sc.objects["Shai-Hulud • axis"]
    o.location = (0, 0, -74)
    m = bpy.data.materials.new("Abyss")
    m.diffuse_color = (0.003, 0.0004, 0.0001, 1)
    o.data.materials.append(m)


def retouch(sc):
    # Keep passing aircraft out of the tripod plates and telephoto pressure front.
    for o in sc.objects:
        if o.name.startswith(("WINGMAN ", "LEAD ")):
            fx._keys(
                o,
                "hide_render",
                [
                    (1, True),
                    (109, True),
                    (192, True),
                    (193, False),
                    (384, False),
                    (385, True),
                    (696, True),
                    (697, False),
                    (1008, False),
                    (1009, True),
                ],
                "CONSTANT",
            )
    # Pull back with the rebounding links. Follow the actual rig after release.
    cam = sc.objects["CAM_S08"]
    frames = range(575, 627)
    poses = []
    for f in frames:
        sc.frame_set(f)
        u = s(f, 601, 612)
        p = sc.objects["HARV_PIN_FL_HERO"].matrix_world.translation
        bogie = sc.objects["HARV_BOGIE_FL"].matrix_world.translation
        target = p.lerp(bogie + V((-5.5, 3.2, 0.22)), u)
        eye = bogie + V((4 - 3 * u, 12 + 6 * u, 1 + 2 * u))
        poses.append(
            dict(
                pos=eye, rot_quat=fc._look(eye, target, -0.075 * u), focus_distance=(eye - target).length
            )
        )
    fc._key_pose(cam, frames, poses)
    fc._key_series(cam.data, "dof.focus_distance", frames, ((r["focus_distance"],) for r in poses))
    # Raking fill to separate the folded hull from the shadow in the wide.
    l = bpy.data.lights.new("Slump bounce", "POINT")
    l.color = (1, 0.74, 0.52)
    l.shadow_soft_size = 14
    o = fx._object(sc, "Slump bounce", l)
    o.location = (-28, 16, 21)
    fx._show(o, 697, 744)
    l.energy = 24500
    sc.frame_set(1)


def impact(sc):
    # Drift from the collapsing rim toward the NW ridge, broadside to the camera.
    wall = sc.objects["impact_wall"]
    wall.rotation_euler.z = np.deg2rad(159)
    frames = range(937, 1009)
    fx._keys(
        wall,
        "location",
        [(f, (-33 - 88 * t, 39 + 45 * t, -3 - 9 * t)) for f in frames for t in [(f - 937) / 71]],
    )
    fx._keys(wall, "scale", [(937, (2.7, 5.0, 2.8)), (980, (4.8, 12.4, 4.5)), (1008, (4.3, 11.6, 4.0))])
    material = wall.data.materials[0]
    node = next(n for n in material.node_tree.nodes if n.type == "PRINCIPLED_VOLUME")
    # Shape the advection with object-space variations rather than changing
    # the baked grid. The density attribute still determines the volume edge.
    g = fx.Nodes(material.node_tree)
    local = g.node("ShaderNodeTexCoord").outputs["Object"]
    clouds = g.ramp(g.noise(local, 0.72, 4), 0.36, 0.66)
    gain = g.node("ShaderNodeValue").outputs[0]
    g.put(node, "Density", g.mul(gain, g.add(0.18, g.mul(2.2, clouds))))
    fx._keys(
        gain,
        "default_value",
        [(937, 0.025), (942, 0.74), (968, 1.52), (986, 2.8), (1008, 2.4)],
    )


def stern_and_sky(sc):
    steel = bpy.data.materials.new("Stern • torn steel")
    steel.use_nodes = True
    bsdf = steel.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.086, 0.044, 0.028, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.76
    bsdf.inputs["Roughness"].default_value = 0.54
    for j in range(5):
        sc.objects["Aft spar %d" % j].data.materials[0] = steel

    # The camera sees a high, dusty sky. Keep the original HDRI on lighting rays.
    tree = sc.world.node_tree
    bg = tree.nodes["Background"]
    original = bg.inputs["Color"].links[0].from_socket
    g = fx.Nodes(tree)
    cam = g.node("ShaderNodeLightPath").outputs["Is Camera Ray"]
    c = g.node("ShaderNodeValue").outputs[0]
    fx._keys(c, "default_value", [(904, 0.0), (905, 0.73), (1008, 0.73), (1009, 0.0)], "CONSTANT")
    split = g.node("ShaderNodeSeparateXYZ")
    g.put(split, 0, g.node("ShaderNodeTexCoord").outputs["Generated"])
    sky = g.mix(g.ramp(split.outputs["Z"], 0.0, 0.55), (1.57, 1.12, 0.69, 1.0), (0.38, 0.59, 0.94, 1.0))
    g.put(bg, "Color", g.mix(g.mul(c, cam), original, sky))


def build(args):
    sc = setup(args)
    if args.rigid_only:
        return
    build_vehicle(sc)
    print("Vehicle complete", flush=True)
    flight = fc.solve_ornithopter_flight_v3(fx.terrain_height)
    lead = {o.name: o for o in bpy.data.collections["HERO_ORNITHOPTER_V2"].all_objects}
    wing = {n: o.copy() for n, o in lead.items()}
    for n, o in wing.items():
        sc.collection.objects.link(o)
        if o.parent:
            o.parent = wing[o.parent.name]
    for k, m in [("LEAD", lead), ("WINGMAN", wing)]:
        m["THOPTER_BODY"]["aircraft"] = k
        fc.apply_ornithopter_animation_v3(m["THOPTER_BODY"], m, flight[k])
        for n, o in m.items():
            o.name = k + " " + n
            fx._show(o, 109, 1008)
    cameras(sc, flight)
    print("Flight ready", flush=True)
    telemetry = fc.export_flight_telemetry(flight, args.work_dir / "flight_telemetry_v3.json")
    sky = args.tex_dir / "goegap_2k.hdr"
    if not sky.is_file():
        hdr = next(im for im in bpy.data.images if "goegap" in im.name and im.packed_file)
        sky = args.work_dir / "goegap.hdr"
        sky.write_bytes(hdr.packed_file.data)
    fx.build_arrakis_erg_v3(sc, tex_dir=args.tex_dir, hdri_path=sky, cols=args.cols)
    fx.build_downwash_fx_v3(sc, telemetry)
    fx.build_windblown_sand_veil_v3(sc, breach=False)
    fx.build_worm_dust_collar_v3(sc)
    if not args.no_vdb:
        fx.attach_breach_vdbs_v3(sc, str(args.vdb_dir), events=(*fx.PLUMES, fx.IMPACT))
        impact(sc)
    stern_and_sky(sc)
    fx.configure_dune_compositor_v3(sc)
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = -0.10
    sc.cycles.samples = 96
    sc.cycles.use_adaptive_sampling = False
    sc.cycles.max_bounces = 4
    sc.cycles.diffuse_bounces = 2
    sc.cycles.glossy_bounces = 2
    sc.cycles.use_denoising = True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.cycles.device = "GPU"
    sc.render.filepath = "//frames/"
    polish(sc)
    retouch(sc)
    sc.frame_set(1)
    count = animate_living_sandworm_v3(sc, bpy.data.collections["HERO_SHAI_HULUD_V2"].all_objects)
    if count != 1440:
        raise RuntimeError(f"Expected 1440 teeth, found {count}")
    verify(sc)
    sc.frame_set(1)
    bpy.context.preferences.filepaths.save_version = 0
    # VDB sequences remain external and are rebound by the per-shot worker.
    for image in bpy.data.images:
        if image.source == "FILE" and not image.packed_file:
            image.pack()
    args.out_blend.parent.mkdir(parents=True, exist_ok=True)
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(args.out_blend), compress=True):
        raise RuntimeError("Save failed")


def verify(sc):
    markers = {m.frame: m.camera.name for m in sc.timeline_markers if m.camera}
    assert markers == {s.lo: "CAM_" + s.id for s in fc.SHOTS.values()}
    for lib in list(bpy.data.libraries):
        if not lib.users_id:
            bpy.data.libraries.remove(lib)
    print("Baked world", sc.rigidbody_world, "libraries", list(bpy.data.libraries), flush=True)
    assert not sc.rigidbody_world and not bpy.data.libraries
    sc.frame_set(192)
    match = sc.objects["CAM_S03"].matrix_world.copy()
    sc.frame_set(1009)
    assert sc.objects["CAM_S15"].matrix_world == match
    sc.frame_set(1152)
    push = (sc.objects["CAM_S15"].matrix_world.translation - match.translation).length
    assert abs(push - 4.2) < 1e-4
    teeth = [o for o in sc.objects if o.name.startswith("CONTACT_FANG_")]
    plates = [sc.objects["HARV_PLATE_RL_HOOK_" + x] for x in "AB"]
    assert len(teeth) == 14 and sc["living_teeth"] == 1440
    hits = {}
    for f in grid(851, 865):
        sc.frame_set(int(f), subframe=f % 1)
        deps = bpy.context.evaluated_depsgraph_get()

        def surface(o):
            e = o.evaluated_get(deps)
            return BVHTree.FromPolygons(
                [e.matrix_world @ v.co for v in e.data.vertices],
                [tuple(p.vertices) for p in e.data.polygons],
            )

        jaws = [surface(o) for o in teeth]
        for plate in plates:
            steel = surface(plate)
            if any(t.overlap(steel) for t in jaws):
                hits.setdefault(f, []).append(plate.name)
    print("V3 replay", len(markers), "cameras, S15", push, "m, contact", hits, flush=True)
    assert list(hits) == [865.0] and len(hits[865.0]) == 2, hits


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work-dir", type=Path, default=Path.cwd())
    for opt in ("assets-blend", "tex-dir", "rigid-cache", "out-blend", "vdb-dir"):
        p.add_argument("--" + opt, type=Path)
    p.add_argument("--cols", type=int, default=1536)
    p.add_argument("--rigid-only", action="store_true")
    p.add_argument("--no-vdb", action="store_true")
    p.add_argument("--verify", action="store_true")
    a = p.parse_args(argv)
    if a.verify:
        verify(bpy.context.scene)
        return
    a.work_dir = a.work_dir.resolve()
    a.work_dir.mkdir(parents=True, exist_ok=True)
    for key, default in dict(
        assets_blend="assets/dune_assets_v2.blend",
        tex_dir="assets/textures",
        rigid_cache="rigid_cache_v3.json",
        out_blend="dune_arrakis_48s_v3.blend",
        vdb_dir="vdb_cache",
    ).items():
        setattr(a, key, (a.work_dir / (getattr(a, key) or default)).resolve())
    if a.out_blend == a.assets_blend:
        p.error("Output must differ from the input library")
    a.assets_blend.resolve(strict=True)
    build(a)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
