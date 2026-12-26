"""Editorial, camera and thopter animation for Arrakis V3. No scene side effects on import."""

from __future__ import annotations

import itertools
import json
from math import (
    atan,
    atan2,
    cos,
    degrees,
    dist,
    exp,
    floor,
    hypot,
    pi,
    radians,
    sin,
    tan,
    tau,
)
from pathlib import Path
from typing import NamedTuple

try:
    import bpy
except ImportError:
    bpy = None

FPS, G = 24, 9.81
CUTS = (1, 49, 109, 193, 265, 385, 481, 577, 625, 697, 745, 793, 851, 905, 1009, 1153)
LENSES = (100, 28, 40, 85, 32, 200, 120, 50, 24, 55, 70, 24, 135, 36, 40)
FSTOPS = (11, 5.6, 8, 5.6, 3.5, 4, 11, 5.6, 8, 8, 8, 5.6, 5.6, 8, 8)
AIRCRAFT = ("LEAD", "WINGMAN")
FRAMES = tuple(i / 4 for i in range(-4, 1154 * 4 + 1))
DEFAULT_SOURCES = {745: (-33, -7, -13), 817: (0, 34, -1)}
ROOT = Path(__file__).resolve().parent


class Shot(NamedTuple):
    id: str
    lo: int
    hi: int
    mm: int
    fstop: float


SHOTS_V3 = tuple(
    Shot(f"S{i + 1:02}", lo, end - 1, mm, stop)
    for i, (lo, end, mm, stop) in enumerate(zip(CUTS, CUTS[1:], LENSES, FSTOPS))
)
SHOTS = {s.id: s for s in SHOTS_V3}


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _mul(a, k):
    return tuple(x * k for x in a)


def _mix(a, b, k):
    return _add(a, _mul(_sub(b, a), k))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(v):
    return _mul(v, 1 / hypot(*v))


def _same(q, prev):
    return _mul(q, -1) if prev and _dot(q, prev) < 0 else q


def _xyz(x, y, z):
    """Active rotation Rz Ry Rx, quaternion wxyz."""
    a, b, c = cos(x / 2), cos(y / 2), cos(z / 2)
    d, e, f = sin(x / 2), sin(y / 2), sin(z / 2)
    return (a * b * c + d * e * f, d * b * c - a * e * f, a * e * c + d * b * f, a * b * f - d * e * c)


def _rotate(q, p):
    t = _mul(_cross(q[1:], p), 2)
    return _add(p, _add(_mul(t, q[0]), _cross(q[1:], t)))


def _matrix(p, q):
    axes = [_rotate(q, v) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    return (*zip(*axes, p), (0.0, 0.0, 0.0, 1.0))


def _sat(x):
    return max(0.0, min(1.0, x))


def _smooth(a, b, f):
    u = _sat((f - a) / (b - a))
    return u * u * (3 - 2 * u)


def _ease(a, b, f):
    u = _sat((f - a) / (b - a))
    return u**3 * (10 + u * (-15 + 6 * u))


def _ramp(a, b, f, edge=0.2):
    """Integrated trapezoid with smooth shoulders. Unit step, finite jerk."""
    u = _sat((f - a) / (b - a))
    w = min(u, 1 - u)
    v = w - edge / 2 if w >= edge else w**3 / edge**2 * (1 - 0.5 * w / edge)
    v /= 1 - edge
    return v if u <= 0.5 else 1 - v


def _profile(f, start, changes):
    v = start
    for a, b, target, *shoulder in changes:
        if f < b:
            return v + (target - v) * _ramp(a, b, f, *shoulder)
        v = target
    return v


def _integrate(speed, anchor, value):
    out = [0.0]
    for a, b in zip(speed, itertools.islice(speed, 1, None)):
        out.append(out[-1] + (a + b) / (2 * FPS * 4))
    offset = value - out[4 * (anchor + 1)]
    return [x + offset for x in out]


def _derivative(seq):
    return [
        (seq[min(i + 1, len(seq) - 1)] - seq[max(0, i - 1)]) * (48 if 0 < i < len(seq) - 1 else 96)
        for i in range(len(seq))
    ]


def _spread(f, j):
    return 1 - _ease(196 - j, 205 - j, f) + _ease(235 + j, 244 + j, f)


def _controls(f, lead):
    if lead:
        speed = _profile(
            f,
            32,
            (
                (193, 241, 38),
                (247, 307, 2),
                (314, 348, 0.35),
                (380, 487, 19),
                (696, 789, 36),
                (828, 896, 77, 0.1),
                (896, 1064, 33, 0.1),
            ),
        )
        vz = _profile(
            f,
            0,
            (
                (145, 193, -7),
                (193, 241, -24, 0.09),
                (241, 277, 0),
                (378, 448, 7.78),
                (479, 554, 0),
                (600, 668, -3),
                (696, 766, 0),
                (841, 906, 31.3, 0.1),
                (906, 1024, 0, 0.1),
            ),
        )
        # One U-turn brings the lead back to the rim. The integral is 192 degrees.
        yaw_rate = (
            radians(192) * 24 / (0.8 * 246) * (_ramp(493, 542.2, f, 0.5) - _ramp(689.8, 739, f, 0.5))
        )
    else:
        # Start the outboard arc well before the chase. The wingman still
        # crosses the high right corner at F825, already turning north.
        speed = _profile(f, 36, ((359, 453, 12.35), (793, 886, 72, 0.13), (887, 1014, 40, 0.1)))
        vz = _profile(
            f,
            0,
            (
                (52, 123, -8.4),
                (236, 281, 0),
                (396, 496, 4),
                (544, 641, 0),
                (787, 880, 29, 0.17),
                (926, 1058, 0, 0.1),
            ),
        )
        yaw_rate = radians(-12.9) * (_smooth(459, 484, f) - _smooth(513, 538, f))
        yaw_rate += radians(47.9) * (_smooth(746, 764, f) - _smooth(806, 824, f))
    return speed, vz, yaw_rate


def _air_path(lead, anchor, z_ground, shock=None):
    speed, vz, rate = map(list, zip(*(_controls(f, lead) for f in FRAMES)))
    z = _integrate(vz, 319, z_ground + (11 if lead else 29))
    if shock is not None:
        # Displaced air briefly unloads the craft. Recover on a longer stroke.
        for i, f in enumerate(FRAMES):
            z[i] -= 0.25 * (_ease(shock, shock + 12, f) - _ease(shock + 12, shock + 28, f))
    vz = _derivative(z)
    az = _derivative(vz)
    if shock is not None:
        for i, f in enumerate(FRAMES):
            t = f - shock
            # Keep both escape paths continuous across the insert, with
            # coordinated turns under load instead of moving rigs at the cut.
            bank = 50 * (_ease(1, 10, t) - 2 * _smooth(842, 851, f) + _smooth(885, 896, f))
            bank += 44 * (_smooth(893, 903, f) - _smooth(975, 995, f))
            rate[i] -= tan(radians(bank)) * (G + az[i]) / speed[i]
    elif not lead:
        for i, f in enumerate(FRAMES):
            bank = 38 * (_smooth(825, 840, f) - _smooth(932, 950, f))
            rate[i] -= tan(radians(bank)) * (G + az[i]) / speed[i]
    yaw = _integrate(rate, 319, pi if lead else 0.0)
    vx = [cos(a) * s for a, s in zip(yaw, speed)]
    vy = [sin(a) * s for a, s in zip(yaw, speed)]
    at = 817 if lead else 319
    x = _integrate(vx, at, anchor[0])
    y = _integrate(vy, at, anchor[1])
    return list(zip(zip(x, y, z), zip(vx, vy, vz), speed, yaw, rate, _derivative(speed), az))


def _event_arrival(path, event, source):
    f = event
    for _ in range(6):
        k = min((f + 1) * 4, len(path) - 1)
        i = min(floor(k), len(path) - 2)
        receiver = _mix(path[i][0], path[i + 1][0], k - i)
        f = event + FPS * dist(receiver, source) / 340
    return f


def _flat(x, y, seconds):
    return 0.0


def _hit(terrain, p, thrust, t):
    # Use horizontal displacement per metre of drop. Lift is effectively zero
    # during the folded coast, where a thrust vector is poorly conditioned.
    direction = _mul(thrust, -1 / max(0.001, thrust[2]))
    low, high = 0.0, max(1.0, p[2] - terrain(p[0], p[1], t) + 1.0)
    for _ in range(12):
        x, y, z = _add(p, _mul(direction, high))
        if z <= terrain(x, y, t):
            break
        high *= 2
    else:
        raise ValueError("downwash ray did not meet terrain")
    for _ in range(22):
        d = (low + high) / 2
        x, y, z = _add(p, _mul(direction, d))
        if z > terrain(x, y, t):
            low = d
        else:
            high = d
    return x, y, float(terrain(x, y, t))


def _states(path, name, terrain, shock):
    lead = name == "LEAD"
    states, prev = {}, None
    for f, (p, vel, speed, yaw, rate, af, az) in zip(FRAMES, path):
        lateral = speed * rate
        kick = 0.0
        if lead:
            t = f - shock
            kick = 4 * (_ease(0, 2, t) - _ease(2, 6, t))
        roll = -atan2(lateral, G + az) + radians(kick)
        spread = sum(_spread(f, j) for j in range(4)) / 4 if lead else 1.0
        flare = _ease(238, 269, f) - _ease(284, 308, f) if lead else 0.0
        # Let axial thrust take the initial acceleration through the bank,
        # keeping the nose on the flight path as the pilot reverses roll.
        boost = _smooth(825, 836, f) - _smooth(859, 888, f) if lead else 0.0
        pitch = atan2(vel[2], max(6, speed)) - 0.35 * (1 - boost) * atan2(af, G)
        pitch = min(radians(20), max(radians(-42), pitch + radians(5) * flare))
        q = _same(_xyz(roll, -pitch, yaw), prev)
        prev = q
        # Specific force includes aerodynamic drag. Only the vectored part
        # drives sand, with a 25 degree fore/aft deflection limit.
        load = hypot(G + az, lateral, af) / G
        axial = max(-0.466 * (G + az), min(0.466 * (G + az), af))
        thrust = _unit(
            (axial * cos(yaw) - lateral * sin(yaw), axial * sin(yaw) + lateral * cos(yaw), G + az)
        )
        h = float(p[2] - terrain(*p[:2], (f - 1) / 24))
        lift = hypot(G + az, lateral, axial) / G
        weight = (1 - _smooth(8, 28, h)) * lift * spread**2
        states[f] = {
            "frame": f,
            "aircraft": name,
            "pos": p,
            "vel": vel,
            "rot_quat": q,
            "speed": speed,
            "pitch": pitch,
            "roll": roll,
            "yaw": yaw,
            "a_lat": lateral,
            "a_z": az,
            "g_load": load,
            "thrust_dir": thrust,
            "rel_lift": lift,
            "spread_ratio": spread,
            "agl_height": h,
            "downwash_weight": weight,
            "shock_frame": shock,
            "flare": flare,
            "kick_deg": kick,
        }
    for row, dr in zip(states.values(), _derivative([r["roll"] for r in states.values()])):
        row["roll_rate"] = dr
    return states


class Flight(dict):
    """flight[name][absolute quarter frame]. Extra context for telemetry and cameras."""

    def __call__(self, f):
        return {name: self[name][f] for name in AIRCRAFT}


def solve_ornithopter_flight_v3(terrain_height_fn=None, worm_event_fn=None):
    """96 Hz in metres. terrain(x,y,seconds), event(emission_frame) -> world xyz."""
    data = Flight()
    data.terrain = terrain_height_fn or _flat
    data.sources = {}
    for frame, fallback in DEFAULT_SOURCES.items():
        xyz = worm_event_fn(frame) if worm_event_fn is not None else None
        data.sources[frame] = tuple(map(float, fallback if xyz is None else xyz))
    anchor = (-70.0, -42.0)
    path = _air_path(True, anchor, 0.0)
    x, y, _ = path[4 * 320][0]
    ground = float(data.terrain(x, y, 13.25))
    path = _air_path(True, anchor, ground)
    shock = _event_arrival(path, 817, data.sources[817])
    path = _air_path(True, anchor, ground, shock)
    data["LEAD"] = _states(path, "LEAD", data.terrain, shock)
    wing = _air_path(False, (x + 13.0, y - 58.0), ground)
    data["WINGMAN"] = _states(wing, "WINGMAN", data.terrain, _event_arrival(wing, 745, data.sources[745]))
    return data


# Dimensions in the bind pose, local Y span. Used by offline safety checks.
BLADES = tuple(side + str(i + 1) for side in "LR" for i in range(4))
FAN = (-18.0, -6.0, 6.0, 18.0)
SPAN = (11.91, 13.39, 13.23, 11.74)


def _socket(key):
    j = int(key[1]) - 1
    return 2.87 - 1.45 * j, 2.89 * (1 if key[0] == "L" else -1), 1.51797843 - 0.558 * j


def _phase(f, lead):
    # Integral of 20.15 - 1.55 cos(2 pi t / 7) Hz, independent of bake density.
    t = (f - 1) / 24 - (8 if lead else 13)
    return tau * 8.7 * t, tau * 20.15 * t - 1.55 * 7 * sin(tau * t / 7)


def wing_angles(states, f, key, fan=FAN):
    """Local sweep Z, stroke Y, flap X, feather Y in radians for one blade."""
    k = floor(f * 4) / 4
    a, b = states[k], states.get(k + 0.25, states[k])
    u = (f - k) * 4
    lead = a["aircraft"] == "LEAD"
    j, side = int(key[1]) - 1, 1 if key[0] == "L" else -1
    spread = _spread(f, j) if lead else 1.0
    flare = a["flare"] * (1 - u) + b["flare"] * u
    dr = a["roll_rate"] * (1 - u) + b["roll_rate"] * u
    cruise = _ease(3, 24, a["speed"] * (1 - u) + b["speed"] * u)
    sweep = side * (75 + (fan[j] - 75) * spread)
    stroke = _ease(0.7, 1, spread) * (12 * cruise * (1 - flare) - 18 * flare)
    phase, flutter = _phase(f, lead)
    phase += radians(70 * j) * _ease(0.15, 0.8, spread)
    flutter += radians(70 * j)
    # Feather before retracting, postpone the large stroke until the fan opens.
    power = _ease(0.45, 1, spread)
    amp = 1.5 + power * (9 + 7.5 * flare)
    flex = 0.8 * power * sin(flutter)
    shock = f - a["shock_frame"]
    if lead and side == -1 and 0 < shock < 5:
        flex += 3.8 * sin(pi * shock / 5) ** 2 * sin(tau * shock / 5)
    flap = side * (amp * sin(phase) + flex)
    twist = power * (3 * sin(flutter - radians(20)) + 5 * side * max(-1, min(1, dr / 2)))
    return tuple(map(radians, (sweep, stroke, flap, twist)))


def _telemetry(data, name, f):
    a = data[name][f]
    t = (f - 1) / 24
    row = dict(a)
    for side, prefix in (("L", "left"), ("R", "right")):
        local = _mul(tuple(map(sum, zip(*(_socket(side + str(i)) for i in range(1, 5))))), 0.25)
        root = _add(a["pos"], _rotate(a["rot_quat"], local))
        hit = _hit(data.terrain, root, a["thrust_dir"], t)
        row[prefix + "_root"] = root
        row[prefix + "_ground_hit"] = hit
    row["delay_s"] = max(0.0, a["agl_height"] / 30)
    row["stroke_phase"] = _phase(f, name == "LEAD")[0] % tau
    return row


def export_flight_telemetry(flight_data, out_json):
    """JSON keyed by frame then craft. Hit points refer to emission time."""
    path = Path(out_json)
    payload = {
        "version": 3,
        "fps": FPS,
        "sources": flight_data.sources,
        "terrain": getattr(flight_data.terrain, "__name__", "custom"),
        "frames": {
            str(f): {name: _telemetry(flight_data, name, f) for name in AIRCRAFT} for f in range(1, 1153)
        },
    }
    raw = json.dumps(payload, allow_nan=False, separators=(",", ":"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")
    return path


def _key_series(obj, path, frames, values):
    """Bulk key insertion on dedicated 4.3 actions. Retain unrelated visibility keys."""
    if obj.animation_data is None:
        obj.animation_data_create()
    anim = obj.animation_data
    if anim.action is None:
        anim.action = bpy.data.actions.new(obj.name + " | V3")
    elif anim.action.users > 1:
        anim.action = anim.action.copy()
    curves = anim.action.fcurves
    for i, series in enumerate(zip(*values)):
        existing = curves.find(path, index=i)
        if existing is not None:
            curves.remove(existing)
        fc = curves.new(data_path=path, index=i)
        pts = fc.keyframe_points
        pts.add(len(frames))
        pts.foreach_set("co", [v for pair in zip(frames, series) for v in pair])
        for pt in pts:
            pt.interpolation = "LINEAR"
        fc.update()
    if hasattr(anim, "action_slot") and anim.action_slot is None and getattr(anim.action, "slots", None):
        anim.action_slot = anim.action.slots[0]


def _key_pose(obj, frames, rows):
    obj.rotation_mode = "QUATERNION"
    _key_series(obj, "location", frames, (r["pos"] for r in rows))
    _key_series(obj, "rotation_quaternion", frames, (r["rot_quat"] for r in rows))


def apply_ornithopter_animation_v3(root_obj, yoke_map, flight_data):
    """Bake one independent body. Pass flight['LEAD'] or flight['WINGMAN']."""
    if bpy is None:
        raise RuntimeError("Animation requires Blender 4.3")
    if isinstance(flight_data, Flight):
        name = root_obj.get("aircraft", root_obj.name.upper())
        if name == "THOPTER_BODY":
            name = "LEAD"
        flight_data = flight_data[name]
    _key_pose(root_obj, FRAMES, [flight_data[f] for f in FRAMES])
    # Dense across the film including handles, so even long lens flybys cannot alias.
    frames = tuple(i / 16 for i in range(-16, 1154 * 16 + 1))
    for key in BLADES:
        if key in yoke_map:
            pivot, stroke, blade = yoke_map[key]
        else:
            pivot, stroke, blade = [yoke_map[p + key] for p in ("Yoke_Sweep_", "Yoke_Stroke_", "Wing_")]
        angles = [wing_angles(flight_data, f, key) for f in frames]
        for obj in (pivot, stroke, blade):
            obj.rotation_mode = "XYZ"
        _key_series(pivot, "rotation_euler", frames, ((0, 0, s) for s, _, _, _ in angles))
        _key_series(stroke, "rotation_euler", frames, ((0, t, 0) for _, t, _, _ in angles))
        _key_series(blade, "rotation_euler", frames, ((x, y, 0) for _, _, x, y in angles))
        blade.cycles.motion_steps = 3
        blade.cycles.use_motion_blur = True
    return root_obj


def _look(eye, aim, bank):
    """-Z lens, +Y up. Bank around the optical axis, before yaw and tilt."""
    x, y, z = _sub(aim, eye)
    a, b, c, d = _xyz(pi / 2 + atan2(z, hypot(x, y)), 0, pi + atan2(x, -y))
    co, si = cos(bank / 2), -sin(bank / 2)
    return (a * co - d * si, b * co + c * si, c * co - b * si, d * co + a * si)


def _impact(f):
    return 0.0 if f < 0 else exp(-f / 5) * sin(1.42 * f)


def _chase_stern(f):
    # rig.body(f) @ (-27, 5, 10) over the chase and its two-frame handles.
    offset = _rotate(_xyz(0, radians(78), 0), (0.047, 5, 2.4))
    base = _add(_breach_axis(f), (0.08, 7.7, 10.95 - 1.25 * _smooth(841, 865, f)))
    return _add(base, offset)


def _chase(f, query):
    # Five tap FIR, group delay two frames. Offset expressed in heading space.
    eye = (0.0, 0.0, 0.0)
    roll = 0.0
    for i, w in enumerate((1, 4, 6, 4, 1)):
        body = query(f - i)["LEAD"]
        off = _rotate(_xyz(0, 0, body["yaw"]), (-10, -5, 2.5))
        eye = _add(eye, _mul(_add(body["pos"], off), w / 16))
        # The camera keeps its bank as the pilot begins the counterturn.
        roll += w / 16 * (body["roll"] if f - i <= 842 else query(842)["LEAD"]["roll"])
    state = query(f)
    a = state["LEAD"]
    jolt = _impact(f - a["shock_frame"] - 1)
    bank = 0.65 * roll + radians(0.8 * jolt)
    reveal = _smooth(831, 842, f) - 0.32 * _smooth(842, 852, f)
    eye = _add(eye, _mul((0, 0.8, -1.6), reveal))
    target = _add(a["pos"], _rotate(a["rot_quat"], (2.2, -1.1, 1.1)))
    stern = state.get("stern", _chase_stern(f))
    sight = _mix(_unit(_sub(target, eye)), _unit(_sub(stern, eye)), 0.12 + 0.34 * _ease(821, 851, f))
    aim = _add(eye, _add(_mul(sight, 15), (0, 0, 0.2 * jolt)))
    aim = _add(aim, _rotate(_look(eye, aim, bank), _mul((0.25, 2.05, 0), reveal)))
    return eye, aim, bank, target


def _breach_axis(f):
    # Same translation as build_dune_48s_v3.mouth, available offline.
    return (0, 22 * _smooth(793, 939, f), -22 + 91 * _smooth(743, 907, f) - 112 * _smooth(920, 1004, f))


def _breach_view(f, terrain, state):
    # Locked head on the NW ridge, looking through the notch between
    # lobes 0 and 1. Keep the nodal point fixed through both handles.
    az = radians(159)
    xy = (200 * cos(az), _breach_axis(914)[1] + 200 * sin(az))
    eye = (*xy, float(terrain(*xy, (914 - 1) / FPS)) + 3.0)
    lift = _smooth(905, 960, f)
    fall = _smooth(960, 1008, f)
    bearing = az - pi + 0.12 + 0.13 * lift
    pitch = 0.222 + 0.029 * lift - 0.05 * fall
    aim = _add(eye, _mul((cos(bearing), sin(bearing), tan(pitch)), 200))
    maw = state.get("maw", _add(_breach_axis(f), (0, 23, 10)))
    focus = _mix(maw, (13, 49, 15), fall)
    return eye, aim, focus


def _camera_sample(shot, f, query):
    n = shot.id
    u = (f - shot.lo) / (shot.hi - shot.lo)
    state = query(f)
    terrain = getattr(query, "terrain", _flat)
    sources = getattr(query, "sources", DEFAULT_SOURCES)
    bank, focus, distance = 0.0, None, None
    if n in ("S01", "S07"):
        # Local macro domain centred on the crest of Newton's 20 x 16 cm bed.
        aim = state.get("macro", (0.0, 0.0, 0.004))
        radius = 1 / 3 if n == "S01" else 0.5
        eye = _add(aim, (0, radius * cos(0.22), radius * sin(0.22)))
        distance = radius if n == "S01" else radius - 0.011 + 0.022 * _ease(491, 565, f)
    elif n == "S02":
        x = -102 + (f - 1) * 0.125
        # FL27 contacts the ground at F49 and stays planted as the belt circulates.
        pin = state.get("pin", (-96 + 19.39062, 10.85, 0.254))
        rail = (-75.3 - 2.7 * u, 15.3)
        eye = (*rail, 0.35 + float(terrain(*rail, (f - 1) / 24)))
        aim = _mix((x + 18 - 6 * u, 10.8, 0.82), pin, 0.52)
        focus = pin
    elif n in ("S03", "S15"):
        # V2's final S03 grade used a higher crane than the planning camera.
        lift = _smooth(109, 188, f) if n == "S03" else 1.0
        eye = (-40.0, 230.0, 33.0 + 19 * lift)
        aim = (-52 + 12 * lift, 0.0, 5.0)
        if n == "S15" and f != shot.lo:
            t = (f - shot.lo) / FPS
            gust = sin(pi * u) * (0.58 + 0.42 * sin(3.8 * t))
            eye = _add(eye, _mul(_unit(_sub(aim, eye)), 4.2 * u))
            pitch = atan2(-47, 230) - radians(0.6 * u + 0.009 * gust * sin(13.7 * t))
            aim = _add(eye, (0.044 * gust * sin(9.2 * t), -230, 230 * tan(pitch)))
            bank = radians(0.012 * gust * sin(11.3 * t))
            distance = hypot(230, 47) - 4.2 * u
    elif n == "S04":
        focus = state["LEAD"]["pos"]
        eye = (-45, 226, 31)
        aim = _mix((-54.0, 40.0, 34.0), focus, 0.67)
    elif n == "S05":
        # A short rail moves independently. At F319 the wingman crosses optical centre.
        x, y, _ = query(319)["WINGMAN"]["pos"]
        rail = (x - 1.3 * (f - 319) / 24, y + 107.0)
        eye = (*rail, 1.2 + float(terrain(*rail, (f - 1) / 24)))
        lead, wing = state["LEAD"], state["WINGMAN"]
        pan = _ease(258, 318, f)
        aim = (x + 16 * (1 - pan), y + 58.0, lead["pos"][2] - 4.6 + 1.8 * pan)
        ring = _add(lead["pos"], (1, 7, -lead["agl_height"]))
        focus = _mix(
            _mix(lead["pos"], ring, _ease(265, 287, f)),
            wing["pos"],
            _ease(289, 318, f) - _ease(342, 372, f),
        )
    elif n == "S06":
        eye, aim = (-335, 511, 114), (-93, 0, 4)
        wheel = state.get("bogie_rl", (-120.3 + (f - 1) * 0.125, 8.33, 4.364))
        crest = (-129.0, 82.0, float(terrain(-129, 82, (f - 1) / 24)) + 0.15)
        focus = _mix(crest, wheel, _ease(407, 455, f))
    elif n == "S08":
        bogie = state.get("bogie_fl", (-15.65 + u, 8.33, 4.364 - 1.3 * _ease(578, 612, f)))
        eye = _add(bogie, (5 - 3 * u, 11, -2 + 0.5 * u))
        aim = state.get("pin", _add(bogie, (5.04 - 5.875 * u, 2.52, -3.4 + 1.6 * _ease(597, 609, f))))
    elif n == "S09":
        # Deck points can come straight from a rigid cache in world coordinates.
        roll = state.get("deck_roll", radians(-11 * _smooth(617, 671, f)))
        pitch = radians(44 * _smooth(608, 707, f))
        q = _xyz(roll, pitch, 0)
        drop = _smooth(610, 716, f)
        origin = (-42 + 1.6 * drop, 0, 9 - 5 * drop)
        eye = state.get("deck_eye", _add(origin, _rotate(q, (-8, 1.5, 3.6))))
        aim = state.get("deck_aim", _add(origin, _rotate(q, (-0.8, 0, 0.4))))
        bank = roll * 0.5
    elif n == "S10":
        k = _ease(695, 739, f)
        eye, aim = (2 - 14 * k, 273, 657 - 28 * k), (-36 + 27 * k, -33, -3)
    elif n == "S11":
        # Skim the near commissure toward the high +Y crown, keeping both tooth banks visible.
        eye = (31 - 18 * u, -132 + 10 * u, 62 + 3 * u)
        impact = _impact(f - 745 - 24 * dist(eye, sources[745]) / 340)
        aim = _add(_breach_axis(f), (-4, 0, 10 + 1.9 * impact))
        bank = radians(-3.2 + 0.42 * impact)
    elif n == "S12":
        eye, aim, bank, focus = _chase(f, query)
    elif n == "S13":
        fall = _smooth(865, 913, f)
        contact = state.get(
            "contact",
            (-12, 16, 44 - 0.65 * _smooth(850, 865, f) + 0.62 * _smooth(864, 870, f) - 7 * fall),
        )
        wheel = state.get("bogie_rl", (-15 + fall, 16, 44 - 0.65 * _smooth(850, 865, f) - 24 * fall))
        aim = _mix(contact, wheel, 0.35 + 0.53 * _ease(862, 895, f))
        eye = _add(_mix(contact, wheel, 0.42 * fall), (42 + 5 * u, 29, 11 - 7 * u))
        focus = _mix(contact, wheel, _ease(864, 878, f))
    elif n == "S14":
        eye, aim, focus = _breach_view(f, terrain, state)
    else:
        raise ValueError(n)
    if distance is None:
        distance = _dot(_sub(focus if focus is not None else aim, eye), _unit(_sub(aim, eye)))
    if distance <= 0:
        raise ValueError(f"{n} F{f} invalid focus plane")
    return {
        "pos": tuple(eye),
        "rot_quat": _look(eye, aim, bank),
        "focus_distance": distance,
        "bank": bank,
    }


def _samples(shot, query):
    prev = None
    for f in range(shot.lo - 2, shot.hi + 3):
        row = _camera_sample(shot, f, query)
        prev = row["rot_quat"] = _same(row["rot_quat"], prev)
        yield f, row


def export_camera_matrices(state_query):
    """Frame -> camera world transform and FOV (radians), in editorial order."""
    result = {}
    for s in SHOTS_V3:
        for f, row in _samples(s, state_query):
            if s.lo <= f <= s.hi:
                result[f] = dict(
                    **row,
                    shot_id=s.id,
                    lens_mm=s.mm,
                    fstop=s.fstop,
                    matrix_world=_matrix(row["pos"], row["rot_quat"]),
                    fov_x=2 * atan(18 / s.mm),
                    fov_y=2 * atan(18 * 804 / (1920 * s.mm)),
                )
    return result


def build_v3_cameras(scene, state_query, *, active_shot=None):
    """Fresh scene or isolated render copy. Return dict keyed by S01...S15."""
    if bpy is None:
        raise RuntimeError("Camera creation requires Blender 4.3")
    selected = SHOTS[active_shot] if active_shot is not None else None
    render = scene.render
    render.fps, render.fps_base = FPS, 1.0
    render.resolution_x, render.resolution_y, render.resolution_percentage = 1920, 804, 100
    render.pixel_aspect_x = render.pixel_aspect_y = 1.0
    render.use_motion_blur = True
    render.motion_blur_shutter = 0.5
    render.motion_blur_position = "CENTER"
    scene.frame_start, scene.frame_end = (selected.lo, selected.hi) if selected else (1, 1152)
    markers = scene.timeline_markers
    for m in list(markers):
        if m.camera is not None:
            markers.remove(m)
    cameras = {}
    for s in (selected,) if selected else SHOTS_V3:
        name = "CAM_" + s.id
        cam = scene.objects.get(name)
        if cam is None:
            data = bpy.data.cameras.new(name)
            cam = bpy.data.objects.new(name, data)
            scene.collection.objects.link(cam)
            cam["arrakis_camera_v3"] = True
        elif not cam.get("arrakis_camera_v3"):
            raise ValueError(f"Unrelated object already named {name}")
        else:
            data = cam.data
        cameras[s.id] = cam
        data.lens, data.sensor_fit, data.sensor_width = s.mm, "HORIZONTAL", 36
        data.clip_start, data.clip_end = (0.001 if s.id in ("S01", "S07") else 0.04), 7200
        data.dof.use_dof = True
        data.dof.aperture_fstop, data.dof.aperture_blades = s.fstop, 9
        frames, rows = zip(*_samples(s, state_query))
        _key_pose(cam, frames, rows)
        _key_series(data, "dof.focus_distance", frames, ((r["focus_distance"],) for r in rows))
        markers.new(s.id, frame=s.lo).camera = cam
    scene.camera = cameras[active_shot or "S01"]
    return cameras


def _project(cam, p):
    q = cam["rot_quat"]
    x, y, z = _rotate((q[0], -q[1], -q[2], -q[3]), _sub(p, cam["pos"]))
    assert z < 0
    width = -z * 36 / cam["lens_mm"]
    return 0.5 + x / width, 0.5 - y / width * 1920 / 804


def _airframe_at(states, f):
    k = floor(f * 4) / 4
    a, b = states[k], states.get(k + 0.25, states[k])
    u = (f - k) * 4
    return _mix(a["pos"], b["pos"], u), _unit(_mix(a["rot_quat"], b["rot_quat"], u))


def _spar(states, f, key, p, q):
    z, tilt, x, y = wing_angles(states, f, key)
    offset = (-0.27, SPAN[int(key[1]) - 1] * (1 if key[0] == "L" else -1), 0.0)
    tip = _rotate(_xyz(0, tilt, z), _rotate(_xyz(x, y, 0), offset))
    root = _add(p, _rotate(q, _socket(key)))
    return root, _add(root, _rotate(q, tip))


def _rim_edge(cam, f):
    # Circumscribe the full body and open jaws, including the grooved
    # exoskeleton. Continue the envelope down to the sand during re-entry.
    _, y, z = _breach_axis(f)
    radius = 32 / cos(pi / 64)
    return min(
        _project(cam, (radius * cos(a), y + radius * sin(a), h))[0]
        for a in (tau * i / 64 for i in range(64))
        for h in (0, max(0, z + 16))
    )


def _crown_at_apex():
    # Nominal keratin crest from build_dune_assets_v2. Ignore sub-metre
    # chips and grooves. Only the +Y jaw has hinged at F914.
    for j, (start, n, height) in enumerate(((0, 88, 13.91), (88, 71, 10.15), (159, 81, 11.47))):
        mid = 0.36 + tau * (start + n / 2) / 240
        radial = (cos(mid), sin(mid), 0)
        for i in range(n + 1):
            t = i / n
            a = 0.36 + tau * (start + i) / 240
            z = -1.95 + height * (1 + 0.24 * (t - 0.5)) * sin(pi * t) ** 0.62
            z += 0.29 * sin(9 * a) + 0.12 * sin(27 * a)
            p = (28.37 * cos(a), 28.37 * sin(a), z)
            if j == 0:
                u, v = _dot(p, radial) - 27, z + 7.2
                p = _add(p, _mul(radial, u * (cos(0.136) - 1) - v * sin(0.136)))
                p = (*p[:2], z + u * sin(0.136) + v * (cos(0.136) - 1))
            yield _add(_breach_axis(914), p)


def _verify_breach(data, cams):
    cam = cams[914]
    eye = cam["pos"]
    axis = _breach_axis(914)
    t = (914 - 1) / FPS
    height = eye[2] - float(data.terrain(*eye[:2], t))
    assert 2.5 <= height <= 4.5 and 165 <= dist(eye[:2], axis[:2]) <= 200.001
    assert 36 <= cam["lens_mm"] <= 40
    pitches = {}
    for f, sample in _samples(SHOTS["S14"], data):
        x, y, z = _rotate(sample["rot_quat"], (0, 0, -1))
        pitches[f] = degrees(atan2(z, hypot(x, y)))
        assert sample["pos"] == eye and pitches[f] > 0
    assert all(pitches[f] < pitches[f + 1] for f in range(914, 960))
    assert all(pitches[f] > pitches[f + 1] for f in range(960, 1008))

    # Frame height is measured from the occluding foreground crest, not
    # from the buried root of the column. Sample the axis sightline at 25 cm.
    top = min(_project(cam, p)[1] for p in _crown_at_apex())
    ridge = 1.0
    for i in range(8, 681):
        xy = _mix(eye[:2], axis[:2], i / 800)
        ridge = min(ridge, _project(cam, (*xy, float(data.terrain(*xy, t))))[1])
    assert 0 < top < 0.2
    if data.terrain is not _flat:
        assert 0.80 <= ridge <= 0.85 and 0.68 <= ridge - top <= 0.78, (top, ridge)
    return dict(
        s14_eye=eye,
        s14_agl_m=height,
        s14_pitch_deg=pitches[914],
        s14_apex_pitch_deg=pitches[960],
        s14_worm_pct=100 * (ridge - top),
        s14_foreground_pct=100 * (1 - ridge),
    )


def _clearances(data, cams):
    # Conservative clearance about the full 3-D spar centreline. Includes
    # camber, chord, sweep curvature and the swept socket collar.
    wingtip, chase, separation, lip_gap = 1e6, 1e6, 1e6, 1e6
    radius = 0.72
    edges = {f: _rim_edge(cams[f], f) for f in range(905, 1009)}
    for i in range(-16, 1154 * 16 + 1):
        f = i / 16
        if 793 <= f < 850:
            k = floor(f)
            eye = _mix(cams[k]["pos"], cams[k + 1]["pos"], f - k)
        elif 791 <= f <= 852:
            k = floor(f)
            eye = _mix(_chase(k, data)[0], _chase(k + 1, data)[0], f - k)
        bounds = []
        for name in AIRCRAFT:
            states = data[name]
            p, q = _airframe_at(states, f)
            points = []
            for key in BLADES:
                a, b = _spar(states, f, key, p, q)
                h = b[2] - data.terrain(b[0], b[1], (f - 1) / 24)
                wingtip = min(wingtip, h - radius)
                if 791 <= f <= 852:
                    ab = _sub(b, a)
                    u = _sat(_dot(_sub(eye, a), ab) / _dot(ab, ab))
                    chase = min(chase, dist(eye, _mix(a, b, u)) - radius)
                if 905 <= f <= 1008:
                    points.append(b)
            if points:
                cam = cams[floor(f)]
                for end in (-8, 8):
                    points.append(_add(p, _rotate(q, (end, 0, 0))))
                xs, ys = zip(*(_project(cam, b) for b in points))
                assert min(xs) > 0 and max(xs) < 0.5 and min(ys) > 0 and max(ys) < 1
                if 914 <= f <= 960:
                    assert _project(cam, p)[1] < 0.5
                bounds.append((min(xs), max(xs)))
        if bounds:
            edge = edges[floor(f)]
            separation = min(separation, (bounds[0][0] - bounds[1][1]) * 1920)
            lip_gap = min(lip_gap, (edge - bounds[0][1]) * 1920)
    return {"wingtip_m": wingtip, "chase_m": chase, "aircraft_px": separation, "maw_px": lip_gap}


def _verify_editorial(data, cams):
    assert list(cams) == list(range(1, 1153))
    # Original edit points in 48 kHz PCM samples. Compare exact sample indices,
    # avoiding the rounded centisecond cue labels used on the V2 slate.
    cuts = (
        0,
        96000,
        216000,
        384000,
        528000,
        768000,
        960000,
        1152000,
        1248000,
        1392000,
        1488000,
        1584000,
        1700000,
        1808000,
        2016000,
    )
    cues = list(zip((shot.lo for shot in SHOTS_V3), cuts))
    cues += [
        (26, 50000),
        (289, 576000),
        (319, 636000),
        (517, 1032000),
        (541, 1080000),
        (571, 1140000),
        (601, 1200000),
        (649, 1296000),
        (757, 1512000),
        (817, 1632000),
        (865, 1728000),
    ]
    error = max(abs((f - 1) / FPS - sample / 48000) for f, sample in cues)
    assert len(SHOTS_V3) == len(cuts) and error == 0
    for shot in SHOTS_V3:
        rows = dict(_samples(shot, data))
        assert tuple(rows) == tuple(range(shot.lo - 2, shot.hi + 3))
        for f in range(shot.lo - 2, shot.hi + 2):
            q, r = rows[f]["rot_quat"], rows[f + 1]["rot_quat"]
            assert _dot(q, r) > 0.99 and abs(hypot(*q) - 1) < 1e-10
        for f in range(shot.lo, shot.hi + 1):
            assert cams[f]["shot_id"] == shot.id and cams[f]["lens_mm"] == shot.mm
        # Reproduce LINEAR key interpolation at the four shutter edges of this shot.
        for f in (shot.lo, shot.hi):
            for adjacent in (f - 1, f + 1):
                q = _unit(_mix(rows[f]["rot_quat"], rows[adjacent]["rot_quat"], 0.25))
                assert _dot(q, rows[f]["rot_quat"]) > 0.999
                assert dist(rows[f]["pos"], rows[adjacent]["pos"]) < 5
    assert cams[192]["matrix_world"] == cams[1009]["matrix_world"]
    assert cams[192]["lens_mm"] == cams[1009]["lens_mm"] == 40
    assert abs(dist(cams[1009]["pos"], cams[1152]["pos"]) - 4.2) < 1e-8

    def elevation(f):
        x, y, z = _rotate(cams[f]["rot_quat"], (0.0, 0.0, -1.0))
        return degrees(atan2(z, hypot(x, y)))

    assert abs(elevation(1009) - elevation(1152) - 0.6) < 1e-8
    for f in range(1010, 1153):
        assert 0.029 < dist(cams[f - 1]["pos"], cams[f]["pos"]) < 0.030
    assert abs(_project(cams[319], data["WINGMAN"][319]["pos"])[0] - 0.5) < 1e-7
    for f in range(697, 745):
        for name in AIRCRAFT:
            x, y = _project(cams[f], data[name][f]["pos"])
            assert 0 < x < 1 and 0 < y < 1
    assert cams[1]["fstop"] == cams[481]["fstop"] == 11
    assert cams[318]["focus_distance"] - cams[289]["focus_distance"] > 45
    assert cams[455]["focus_distance"] - cams[385]["focus_distance"] > 45
    assert cams[193]["pos"] == cams[264]["pos"]
    assert _project(cams[193], data["LEAD"][193]["pos"])[0] < 0.4
    assert _project(cams[264], data["LEAD"][264]["pos"])[0] > 0.6
    return error * 1000


def verify_flight_v3(data):
    """Run offline invariants with resolved assets or default layout."""
    cams = export_camera_matrices(data)
    error = _verify_editorial(data, cams)
    breach = _verify_breach(data, cams)
    lead = data["LEAD"]
    all_rows = [r for states in data.values() for r in states.values()]
    for states in data.values():
        assert tuple(states) == FRAMES
        for f in FRAMES[1:]:
            a, b = states[f - 0.25], states[f]
            assert _dot(a["rot_quat"], b["rot_quat"]) > 0.99
            assert abs(b["roll"] - radians(b["kick_deg"]) + atan2(b["a_lat"], G + b["a_z"])) < 1e-9
            assert dist(_mul(_sub(b["pos"], a["pos"]), 96), _mix(a["vel"], b["vel"], 0.5)) < 0.01
    for key in BLADES:
        side = 1 if key.startswith("L") else -1
        assert abs(degrees(wing_angles(lead, 205, key)[0]) - 75 * side) < 1e-6
        assert abs(degrees(wing_angles(lead, 247, key)[0]) - FAN[int(key[1]) - 1] * side) < 1e-6
        root, tip = _spar(lead, 219, key, (0, 0, 0), (1, 0, 0, 0))
        assert tip[0] - root[0] < -0.91 * SPAN[int(key[1]) - 1]
    peak_g = max(r["g_load"] for r in all_rows)
    roll = max(abs(degrees(r["roll"])) for r in all_rows)
    assert 1.5 < peak_g < 4 and 49.9 <= roll <= 55
    assert min(r["a_z"] for r in all_rows) > -G
    assert lead[193]["speed"] == 32 and lead[241]["speed"] == 38
    assert abs(lead[241]["vel"][2] + 24) < 0.01 and lead[307]["speed"] <= 2.5
    assert all(lead[f]["spread_ratio"] == 0 for f in range(205, 235))
    assert lead[247]["spread_ratio"] == 1
    assert abs(lead[319]["agl_height"] - 11) < 0.01
    weight = min(lead[f]["downwash_weight"] for f in FRAMES if 265 <= f <= 330)
    assert weight > 0.7
    for f in range(265, 385):
        p, q = lead[f]["pos"], data["WINGMAN"][f]["pos"]
        assert p[1] - q[1] >= 45 and q[2] - p[2] > 16
    hover_pitch = max(degrees(lead[f]["pitch"]) for f in range(247, 308))
    assert 19.9 <= hover_pitch <= 21
    arrival = lead[817]["shock_frame"]
    assert abs(arrival - 824) <= 1
    receiver, _ = _airframe_at(lead, arrival)
    assert abs(dist(receiver, data.sources[817]) / 340 * FPS + 817 - arrival) < 0.001
    sag = lead[817]["pos"][2] - min(lead[f]["pos"][2] for f in FRAMES if 824 <= f <= 840)
    assert abs(sag - 0.25) < 1e-4
    skim = [lead[f]["agl_height"] for f in FRAMES if 793 <= f <= 850]
    assert 32 <= min(skim) <= max(skim) <= 45, (min(skim), max(skim))
    assert 3.9 < max(r["kick_deg"] for r in lead.values()) <= 4
    assert 32 < max(degrees(cams[f]["bank"]) for f in range(793, 851)) < 33
    assert 30 < degrees(cams[842]["bank"]) < 34 and abs(degrees(lead[842]["roll"]) - 50) < 0.01
    for f in (825, 842):
        x, y = _project(cams[f], data["WINGMAN"][f]["pos"])
        assert 0.6 < x < 0.98 and 0.05 < y < 0.3
    for f in range(793, 851):
        row = lead[f]
        for local in ((5, 0, 1), _socket("R2")):
            x, y = _project(cams[f], _add(row["pos"], _rotate(row["rot_quat"], local)))
            assert 0.02 < x < 0.98 and 0.02 < y < 0.98
    for f in range(837, 851):
        x, y = _project(cams[f], _chase_stern(f))
        assert 0 < x < 1 and 0 < y < 1
    gaps = _clearances(data, cams)
    assert gaps["wingtip_m"] >= 2 and gaps["chase_m"] >= 6, gaps
    assert gaps["aircraft_px"] > 0 and gaps["maw_px"] > 0, gaps
    return dict(
        **gaps,
        **breach,
        peak_g=peak_g,
        max_bank_deg=roll,
        dive_m_s=lead[241]["speed"],
        hover_m_s=lead[307]["speed"],
        hover_agl=lead[319]["agl_height"],
        flare_deg=hover_pitch,
        min_weight=weight,
        shock=lead[817]["shock_frame"],
        camera_bank_deg=max(degrees(c["bank"]) for c in cams.values()),
        cue_error_ms=error,
        shots=len(SHOTS),
        cuts=len(SHOTS) - 1,
        s15_push_m=dist(cams[1009]["pos"], cams[1152]["pos"]),
        frames=len(cams),
        sag_m=sag,
        skim_min_m=min(skim),
        skim_max_m=max(skim),
        dive_vz=lead[241]["vel"][2],
        dive_pitch_deg=degrees(lead[241]["pitch"]),
        entry_agl=lead[193]["agl_height"],
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Validate the V3 edit and bake downwash telemetry")
    parser.add_argument(
        "--v3-terrain", action="store_true", help="sample the production erg via dune_terrain_fx_v3"
    )
    parser.add_argument("--output", type=Path, default=ROOT / "output_v3/flight_telemetry_v3.json")
    args = parser.parse_args()
    if args.v3_terrain:
        from dune_terrain_fx_v3 import terrain_height
    else:
        terrain_height = None
    flight = solve_ornithopter_flight_v3(terrain_height)
    metrics = verify_flight_v3(flight)
    output = export_flight_telemetry(flight, args.output)
    records = json.loads(output.read_text(encoding="utf-8"))["frames"]
    assert len(records) == 1152
    for frame, pair in records.items():
        assert set(pair) == set(AIRCRAFT)
        for name, row in pair.items():
            assert row["frame"] == int(frame)
            assert row["pos"] == list(flight[name][int(frame)]["pos"])
            assert abs(hypot(*row["rot_quat"]) - 1) < 1e-9
            for key in ("left_ground_hit", "right_ground_hit"):
                x, y, z = row[key]
                assert abs(z - flight.terrain(x, y, (int(frame) - 1) / 24)) < 1e-5
    print(json.dumps(metrics, indent=2))
    print("Verified", len(records) * 2, "airframe records in", output)
