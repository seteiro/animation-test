"""Local +X is inward on all V2 tooth masters. Dimensions and displacements are metres."""

from math import cos, sin, radians, pi
import bpy
from mathutils import Vector, Quaternion
from dune_terrain_fx_v3 import Nodes, _geometry
from flight_and_cameras_v3 import _key_series


def _graph(start, end):
    group = bpy.data.node_groups.new("GN_Living_Teeth_Peristalsis", "GeometryNodeTree")
    group.is_modifier = True
    interface = group.interface
    interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ids = {}
    for name in ("Socket", "Scale", "Azimuth", "Length", "Contact"):
        kind = "Vector" if name in ("Socket", "Scale") else "Float"
        ids[name] = interface.new_socket(
            name=name, in_out="INPUT", socket_type="NodeSocket" + kind
        ).identifier
    g = Nodes(group)
    inp = g.node("NodeGroupInput").outputs
    mul, add, sub, op = g.mul, g.add, g.sub, g.op

    def split(vec):
        return g.put(g.node("ShaderNodeSeparateXYZ"), 0, vec).outputs[:3]

    def wave(a, b):
        return op("SINE", add(a, b))

    def pulse(a, b, c, d):
        return sub(g.ramp(f, a, b), g.ramp(f, c, d))

    # Rest-space cylindrical coordinates in a rotating socket basis. This avoids
    # feedback from the carrier jaw or world translation of the whole animal.
    x, y, z = split(g.node("GeometryNodeInputPosition").outputs[0])
    sx, sy, sz = split(inp["Scale"])
    root_x, root_y, root_z = split(inp["Socket"])
    rx, ry = sub(root_x, mul(x, sx)), sub(root_y, mul(y, sy))
    radius = op("SQRT", add(mul(rx, rx), mul(ry, ry)))
    theta = add(inp["Azimuth"], op("ARCTAN2", ry, rx))
    height = add(root_z, mul(z, sz))
    # Socket rings are exactly planar at x=0. The authored length compensates
    # for different row lengths, including the metric hero meshes.
    tip = g.ramp(op("DIVIDE", mul(x, sx), inp["Length"]), 0, 1)
    f = g.node("GeometryNodeInputSceneTime").outputs["Frame"]
    t = mul(sub(f, 745), 1 / 24)
    ripple = add(wave(mul(3, theta), mul(-2.2, t)), wave(mul(7, theta), mul(3.8, t)))
    swallow = mul(wave(mul(0.55, height), mul(4.5, t)), add(0.38, mul(0.62, pulse(743, 755, 925, 945))))
    clamp = add(pulse(858, 865, 868, 877), mul(1.38, pulse(925, 946, 955, 974)))
    # Protect the narrow-phase interval including shutter samples. All other
    # teeth continue through the clamp, and hero teeth rejoin after release.
    guard = sub(1, mul(inp["Contact"], pulse(831, 848, 868, 880)))
    flex = mul(
        tip,
        guard,
        pulse(start - 2, start + 2, end - 2, end + 2),
        op("MINIMUM", 1.0, mul(0.30, inp["Length"])),
    )
    curl = add(add(mul(0.165, ripple), mul(0.22, swallow)), mul(0.72, clamp))
    sway = add(mul(0.19, ripple), mul(0.065, wave(mul(15, theta), mul(-8.8, t))))
    down = add(mul(-0.47, swallow), add(mul(-0.53, clamp), mul(0.14, ripple)))
    # Resolve radial and circumferential displacements into object space.
    c, s = op("DIVIDE", rx, radius), op("DIVIDE", ry, radius)
    offset = g.vec(
        op("DIVIDE", sub(mul(c, curl), mul(s, sway)), sx),
        op("DIVIDE", add(mul(s, curl), mul(c, sway)), sy),
        op("DIVIDE", down, sz),
    )
    move = g.node("GeometryNodeSetPosition")
    g.put(move, "Geometry", inp["Geometry"])
    g.put(move, "Offset", g.scale(offset, flex))
    g.put(g.node("NodeGroupOutput"), "Geometry", move.outputs[0])
    return group, ids


def _finish(mat):
    if not mat or not mat.use_nodes or mat.get("living_v3"):
        return
    tree = mat.node_tree
    p = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not p:
        return
    g = Nodes(tree)
    g.index = 6 * (2 + int(max(n.location.x for n in tree.nodes) / 230))

    def source(key):
        socket = p.inputs[key]
        return socket.links[0].from_socket if socket.is_linked else tuple(socket.default_value)

    if mat.name.startswith(("Keratin", "Gingiva")):
        xyz = g.node("ShaderNodeTexCoord").outputs["Object"]
        normal = g.node("ShaderNodeNewGeometry").outputs["Normal"]
        up = g.put(g.node("ShaderNodeSeparateXYZ"), 0, normal).outputs["Z"]
        cracks = g.node("ShaderNodeTexVoronoi", feature="DISTANCE_TO_EDGE")
        g.put(cracks, "Scale", 0.82)
        warp = g.node("ShaderNodeVectorMath", operation="ADD")
        g.put(warp, 0, xyz)
        g.put(warp, 1, g.scale(g.put(g.node("ShaderNodeTexNoise"), 0, xyz).outputs["Color"], 0.21))
        g.put(cracks, "Vector", warp.outputs[0])
        plate = g.ramp(cracks.outputs["Distance"], 0.009, 0.067)
        grains = g.ramp(g.noise(xyz, 18, 4), 0.24, 0.72)
        # The authored furrow material already delineates grooved plate seams.
        recess = g.sub(1, g.mul(0.24 if "furrow" in mat.name else 0.89, plate))
        mask = g.mul(g.ramp(up, -0.15, 0.62), recess, g.add(0.52, g.mul(0.48, grains)))
        color = g.mix(plate, g.mix(0.71, source("Base Color"), (0, 0, 0, 1)), source("Base Color"))
        g.put(p, "Base Color", g.mix(mask, color, (0.56, 0.333, 0.128, 1)))
        b = g.node("ShaderNodeBump")
        g.put(b, "Strength", 0.67)
        g.put(b, "Distance", 0.105)
        g.put(b, "Height", g.add(plate, g.mul(0.085, grains)))
        if p.inputs["Normal"].is_linked:
            g.put(b, "Normal", source("Normal"))
        g.put(p, "Normal", b.outputs[0])
    elif mat.name.startswith("Crystal"):
        uv = g.node("ShaderNodeTexCoord").outputs["Generated"]
        x = g.put(g.node("ShaderNodeSeparateXYZ"), 0, uv).outputs["X"]
        tip = g.ramp(x, 0.34, 0.95)
        # Keep the original ivory gradient and add a warm diffuse transmission lobe.
        mix = next(n for n in tree.nodes if n.type == "MIX_SHADER")
        trans = next(n for n in tree.nodes if n.type == "BSDF_TRANSLUCENT")
        g.put(trans, 0, (1.0, 0.644, 0.293, 1))
        g.put(mix, 0, g.mul(0.38, tip))
        g.put(p, "Roughness", 0.43)
    elif mat.name.startswith(("Gullet", "Subpharyngeal")):
        g.put(p, "Base Color", g.mix(0.61, source("Base Color"), (0, 0, 0, 1)))
        g.put(p, "Roughness", 0.98)
        g.put(p, "Specular IOR Level", 0.08)
        if "Subpharyngeal" in mat.name:
            g.put(p, "Emission Strength", 0.004)
    mat["living_v3"] = True


def _pulse(f, a, b):
    u = min(1.0, max(0.0, (f - a) / (b - a)))
    return u * u * (3 - 2 * u)


def _tuck_crown(crown, axis):
    """Keep the back of the hinged jaw inside the bore when it folds outward below the lip."""
    g, src, dst, frame, _ = _geometry(crown)
    info = g.node("GeometryNodeObjectInfo", transform_space="RELATIVE")
    g.put(info, "Object", axis)
    up = g.node("ShaderNodeVectorRotate", rotation_type="EULER_XYZ")
    g.put(up, "Vector", (0, 0, 1))
    g.put(up, "Rotation", info.outputs["Rotation"])
    normal = up.outputs[0]

    def difference(a, b):
        v = g.node("ShaderNodeVectorMath", operation="SUBTRACT")
        g.put(v, 0, a)
        return g.put(v, 1, b).outputs[0]

    relative = difference(g.node("GeometryNodeInputPosition").outputs[0], info.outputs["Location"])
    dot = g.node("ShaderNodeVectorMath", operation="DOT_PRODUCT")
    g.put(dot, 0, normal)
    height = g.put(dot, 1, relative).outputs["Value"]
    radial = difference(relative, g.scale(normal, height))
    length = g.node("ShaderNodeVectorMath", operation="LENGTH")
    radius = g.put(length, 0, radial).outputs["Value"]
    excess = g.op("MAXIMUM", 0, g.sub(radius, 26.85))
    inward = g.mul(g.ramp(frame, 904.5, 905), g.sub(1, g.ramp(height, -11, -8.5)),
                   g.op("DIVIDE", excess, radius), -1)
    move = g.node("GeometryNodeSetPosition")
    g.put(move, "Geometry", src)
    g.put(move, "Offset", g.scale(radial, inward))
    g.put(dst, 0, move.outputs[0])


def _seal_liner(objects, frames, start):
    """Carry the continuous outer wall under the pulsing armour, leaving the bore fixed."""
    import bmesh

    liner = objects.get("WORM_HIDE • hollow 82m liner")
    if liner is None:
        return
    for crown in objects.values():
        if crown.name.startswith("Jaw_") and "keratin crown" in crown.name and liner.parent:
            _tuck_crown(crown, liner.parent)
    bm = bmesh.new()
    bm.from_mesh(liner.data)
    # Only the 75 m outside wall spans the full depth of the V2 liner.
    long_edges = [e for e in bm.edges if e.calc_length() > 60]
    bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=60, use_grid_fill=True)
    bm.to_mesh(liner.data)
    bm.free()
    basis = liner.shape_key_add(name="Basis")
    # sin(t - phase) as two signed shape keys. This keeps a continuous
    # backing at every shutter sample without baking a full mesh per frame.
    for index, wave in enumerate((sin, cos)):
        key = liner.shape_key_add(name=("Axial sine", "Axial cosine")[index], from_mix=False)
        key.slider_min = -1
        for v, dst in zip(basis.data, key.data):
            x, y, z = v.co
            if x*x + y*y < 28**2 or z < -36:
                continue
            row = min(11, max(0, (-z - 7.6) / 2.2))
            weight = _pulse(z, -36, -32) * (1 - _pulse(z, -12, -7))
            gain = .045 * weight * (cos(.56 * row) if index == 0 else -sin(.56 * row))
            dst.co = (x * (1 + gain), y * (1 + gain), z)
        _key_series(liner.data.shape_keys, key.path_from_id("value"), frames,
                    ((wave(2.69 * (f - start) / 24) * _pulse(f, 904, 905),) for f in frames))


def animate_living_sandworm_v3(scene, worm_objects, *, frame_start=743, frame_end=1010):
    """Layer breathing over the already baked lobe quaternions and preserve their hinges."""
    objects = {
        o.name: o for o in (worm_objects.values() if hasattr(worm_objects, "values") else worm_objects)
    }
    group, ids = _graph(frame_start, frame_end)
    lengths = {}
    count = 0
    for name, o in objects.items():
        if o.type != "MESH":
            continue
        for mat in o.data.materials:
            _finish(mat)
        if not name.startswith(("Baleen_", "CONTACT_FANG_")):
            continue
        contact = name.startswith("CONTACT_FANG_")
        jaw = o.parent.parent if contact else o.parent
        # Bank is an identity empty, and the lobe's translation is the fixed hinge.
        p = o.location + jaw.location
        a = o.rotation_euler.z - pi
        if o.data not in lengths:
            lengths[o.data] = max(v.co.x for v in o.data.vertices)
        mod = o.modifiers.new(group.name, "NODES")
        mod.node_group = group
        mod[ids["Socket"]] = [p.x * cos(a) + p.y * sin(a), p.y * cos(a) - p.x * sin(a), p.z]
        mod[ids["Scale"]] = list(o.scale)
        mod[ids["Length"]] = float(lengths[o.data] * o.scale.x)
        mod[ids["Azimuth"]] = float(a)
        mod[ids["Contact"]] = float(contact)
        count += 1
    frames = range(frame_start - 2, frame_end + 3)
    for i in range(3):
        o = objects[f"JAW_LOBE_{i}"]
        axis = Vector(o["hinge_axis"])
        o.rotation_mode = "QUATERNION"
        rows = []
        for f in frames:
            t = (f - frame_start) / 24
            angle = (
                0.061 * sin(2.55 * t + 2.1 * i)
                + 0.028 * sin(5.2 * t + 0.73 * i)
                + 0.022 * cos(1.18 * t - i)
            )
            angle -= 0.089 * (_pulse(f, 857 + i, 865 + i) - _pulse(f, 871 + i, 888 + i))
            angle -= 0.14 * (_pulse(f, 925 + i * 2, 945 + i * 2) - _pulse(f, 949 + i * 2, 974 + i * 2))
            if i == 0:
                angle *= 1 - _pulse(f, 825, 846) + _pulse(f, 873, 889)
            rows.append(tuple(Quaternion(axis, angle)))
        _key_series(o, "delta_rotation_quaternion", frames, rows)
    _seal_liner(objects, frames, frame_start)
    for j in range(12):
        o = objects[f"WORM_RING_{j + 1:02}"]
        # Tuck the open boundary loops into the liner and extend the overlap.
        # Keep all sculpted ridges and their original 4.5% travelling pulse.
        o.shape_key_add(name="Basis")
        skirt = o.shape_key_add(name="Inturned skirt", from_mix=False)
        for v in skirt.data:
            if abs(abs(v.co.z) - 1.35) < .001:
                v.co.xy = v.co.xy.normalized() * 27.65
                v.co.z *= 1.12
        _key_series(o.data.shape_keys, skirt.path_from_id("value"), [904.25, 904.75], [(0.,), (1.,)])
        phase = [2.69 * (f - frame_start) / 24 - 0.56 * j for f in frames]
        _key_series(
            o,
            "delta_scale",
            frames,
            ((1 + 0.045 * sin(p), 1 + 0.045 * sin(p), 1 - 0.055 * sin(p)) for p in phase),
        )
        _key_series(
            o,
            "delta_rotation_euler",
            frames,
            ((0.0, 0.0, radians(1.8) * cos(p) * (-1) ** j) for p in phase),
        )
        _key_series(o, "delta_location", frames, ((0.0, 0.0, 0.47 * cos(p)) for p in phase))
    scene["living_teeth"] = count
    return count
