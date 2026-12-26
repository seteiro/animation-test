"""V3 wind, scan relief, sand, breach and Cycles integration. Blender 4.3.2."""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil, cos, pi, radians, sin, tau
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import json
import zlib
from functools import reduce

if TYPE_CHECKING:
    import bpy
FPS = 24
TERRAIN_ID = 32701
HORIZON = "DuneHorizon"
def seconds(frame: float) -> float:
    return (frame-1)/FPS


def smooth(lo, hi, x):
    a = np.clip((x-lo)/(hi-lo), 0., 1.)
    return a*a*(3-2*a)


def _object(scene, name, data):
    import bpy
    o = bpy.data.objects.new(name, data)
    scene.collection.objects.link(o)
    return o


def _mesh(scene, name, points, faces=None, mat=None):
    import bpy
    mesh = bpy.data.meshes.new(name)
    pts = np.ascontiguousarray(points, dtype="f").reshape(-1, 3)
    mesh.vertices.add(len(pts))
    mesh.vertices.foreach_set("co", pts.ravel())
    if faces is not None:
        n, k = faces.shape
        mesh.loops.add(n*k)
        mesh.loops.foreach_set("vertex_index", np.ascontiguousarray(faces, dtype="i").ravel())
        mesh.polygons.add(n)
        mesh.polygons.foreach_set("loop_start", np.arange(n, dtype="i")*k)
        mesh.polygons.foreach_set("use_smooth", np.ones(n, dtype=bool))
    mesh.update()
    if mat:
        mesh.materials.append(mat)
    return _object(scene, name, mesh)


def _grid(count, rows, cols, wrap=False):
    # First dimension (rows) goes outward, second (cols) counter-clockwise.
    idx = np.arange(count*rows*cols, dtype="i").reshape(count, rows, cols)
    p, q = idx[:, :-1], idx[:, 1:]
    faces = np.stack((p, q, np.roll(q, -1, 2), np.roll(p, -1, 2)), -1)
    return (faces if wrap else faces[:, :, :-1]).reshape(-1, 4)


def _attr(obj, name, values):
    v = np.ascontiguousarray(values, dtype="f")
    vector = v.ndim == 2 and v.shape[-1] == 3
    a = obj.data.attributes.new(name, "FLOAT_VECTOR" if vector else "FLOAT", "POINT")
    a.data.foreach_set("vector" if vector else "value", v.ravel())


def _keys(obj, key, pairs, mode="LINEAR"):
    for frame, value in pairs:
        setattr(obj, key, value)
        obj.keyframe_insert(key, frame=frame)
    owner = obj.id_data
    path = obj.path_from_id(key)
    for fc in owner.animation_data.action.fcurves:
        if fc.data_path == path:
            for k in fc.keyframe_points:
                k.interpolation = mode


def _show(obj, lo, hi):
    _keys(obj, "hide_render", [(lo-1, True), (lo, False), (hi, False), (hi+1, True)], "CONSTANT")


class Nodes:
    """Small socket helpers shared by geometry, material and compositor graphs."""
    def __init__(self, tree):
        self.tree = tree
        self.index = 0
        self.comp = tree.bl_idname == "CompositorNodeTree"

    def node(self, kind, **props):
        n = self.tree.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        n.location = ((self.index//6)*230, -340*(self.index % 6))
        self.index += 1
        return n

    def put(self, n, index, value):
        socket = n.inputs[index]
        if hasattr(value, "is_output"):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value
        return n

    def op(self, operation, a, b=0., clamp=False):
        n = self.node("CompositorNodeMath" if self.comp else "ShaderNodeMath",
                      operation=operation, use_clamp=clamp)
        self.put(n, 0, a)
        self.put(n, 1, b)
        return n.outputs[0]

    def mul(self, *args):
        a = args[0]
        for b in args[1:]:
            a = self.op("MULTIPLY", a, b)
        return a

    def add(self, a, b):
        return self.op("ADD", a, b)

    def sub(self, a, b):
        return self.op("SUBTRACT", a, b)

    def ramp(self, a, lo, hi):
        f = self.op("MULTIPLY", self.sub(a, lo), 1/(hi-lo), clamp=True)
        return self.mul(f, f, self.sub(3, self.mul(2, f)))

    def mix(self, fac, a, b, blend="MIX"):
        n = self.node("CompositorNodeMixRGB" if self.comp else "ShaderNodeMixRGB", blend_type=blend)
        for j, val in enumerate([fac, a, b]):
            self.put(n, j, val)
        return n.outputs[0]

    def vec(self, x=0., y=0., z=0.):
        n = self.node("CompositorNodeCombineXYZ" if self.comp else "ShaderNodeCombineXYZ")
        for i, v in enumerate([x, y, z]):
            self.put(n, i, v)
        return n.outputs[0]

    def scale(self, v, f):
        n = self.node("ShaderNodeVectorMath", operation="SCALE")
        self.put(n, 0, v)
        self.put(n, "Scale", f)
        return n.outputs[0]

    def named(self, name, vector=False):
        n = self.node("GeometryNodeInputNamedAttribute", data_type="FLOAT_VECTOR" if vector else "FLOAT")
        self.put(n, "Name", name)
        return n.outputs["Attribute"]

    def noise(self, vector, scale, detail=2):
        n = self.node("ShaderNodeTexNoise")
        self.put(n, "Vector", vector)
        self.put(n, "Scale", scale)
        self.put(n, "Detail", detail)
        return n.outputs["Fac"]


def _geometry(obj):
    import bpy
    tree = bpy.data.node_groups.new(obj.name, "GeometryNodeTree")
    for direction in ("INPUT", "OUTPUT"):
        tree.interface.new_socket(name="Geometry", in_out=direction, socket_type="NodeSocketGeometry")
    obj.modifiers.new("Motion", "NODES").node_group = tree
    g = Nodes(tree)
    src, dst = g.node("NodeGroupInput"), g.node("NodeGroupOutput")
    frame = g.node("GeometryNodeInputSceneTime").outputs["Frame"]
    return g, src.outputs[0], dst, frame, g.mul(g.sub(frame, 1), 1/FPS)


def _light(scene, hdri, azimuth):
    import bpy
    from mathutils import Vector
    world = scene.world = bpy.data.worlds.new("Goegap • dry fill")
    world.use_nodes = True
    g = Nodes(world.node_tree)
    env = g.node("ShaderNodeTexEnvironment", image=bpy.data.images.load(
        str(Path(hdri).resolve()), check_existing=True))
    if not env.image.packed_file:
        env.image.pack()
    # Clamp extreme solar pixels while retaining the sky's chromatic variation.
    clamp = g.node("ShaderNodeVectorMath", operation="MINIMUM")
    g.put(clamp, 0, env.outputs[0])
    g.put(clamp, 1, (1.6, 1.6, 1.6))
    bg = world.node_tree.nodes["Background"]
    g.put(bg, "Color", clamp.outputs[0])
    g.put(bg, "Strength", .38)
    sun = bpy.data.lights.new("Scorch", "SUN")
    sun.energy, sun.angle, sun.color = 5.6, radians(.53), (1., .792, .525)
    light = _object(scene, "Sun • 12 degrees", sun)
    a, e = radians(azimuth), radians(12)
    light.rotation_euler = Vector((cos(a)*cos(e), sin(a)*cos(e), sin(e))).to_track_quat("Z", "Y").to_euler()
    return light


def configure_dune_compositor_v3(scene: bpy.types.Scene, frame_end: int = 1152) -> None:
    """Replace the active scene's compositor. Linear fog, terrain-only mirage and warm bloom."""
    import bpy
    scene.render.engine = "CYCLES"
    scene.view_settings.view_transform = "AgX"
    layer = scene.view_layers[0]
    layer.use_pass_mist = layer.use_pass_z = True
    layer.pass_alpha_threshold = .62
    layer.use_pass_object_index = False
    if scene.world is None:
        scene.world = bpy.data.worlds.new("Erg sky")
    mist = scene.world.mist_settings
    mist.use_mist = True
    mist.start, mist.depth, mist.falloff = 26, 1420, "LINEAR"
    aov = next((a for a in layer.aovs if a.name == HORIZON), None)
    if aov is None:
        aov = layer.aovs.add()
        aov.name = HORIZON
    aov.type = "VALUE"
    layer.update_render_passes()
    scene.use_nodes = scene.render.use_compositing = True
    scene.node_tree.nodes.clear()
    g = Nodes(scene.node_tree)
    render = g.node("CompositorNodeRLayers", layer=layer.name)
    image = render.outputs["Image"]
    # A transparent ray terminated by roulette can leave a white outlier in
    # Mist. Keep its soft depth transitions, constrained by the opaque Z pass.
    depth = g.op("MULTIPLY",g.sub(render.outputs["Depth"],mist.start),1/mist.depth,clamp=True)
    depth_filter = g.node("CompositorNodeBlur",filter_type="GAUSS",size_x=3,size_y=3)
    depth = g.put(depth_filter,0,depth).outputs[0]
    soft = g.node("CompositorNodeBlur",filter_type="GAUSS",size_x=6,size_y=6)
    measured = g.put(soft,0,render.outputs["Mist"]).outputs[0]
    difference = g.op("MINIMUM",.024,g.op("MAXIMUM",-.024,g.sub(measured,depth)))
    distance = g.add(depth,g.mul(g.ramp(depth,.015,.17),difference))
    # In-scattered warm skylight, linear colour and smooth optical depth.
    transmission = g.op("EXPONENT", g.mul(-1.05, distance))
    washed = g.mix(g.mul(.65,g.sub(1,transmission)), image, (1.00,.723,.437,1.))
    safe = g.mul(render.outputs[HORIZON], g.ramp(distance, .20, .49))
    erode = g.node("CompositorNodeDilateErode", distance=-3)
    safe = g.put(erode, 0, safe).outputs[0]
    def drift(label, size, speed):
        tex = bpy.data.textures.new(label, type="CLOUDS")
        tex.noise_scale = size
        tex.noise_depth = 1
        n = g.node("CompositorNodeTexture", texture=tex)
        _keys(n.inputs["Offset"], "default_value",
              [(1, (0., 0., 0.)), (frame_end, (-1.4*speed, -2.2*speed, .62*speed))])
        return g.sub(g.mul(2, n.outputs["Value"]), 1)
    x, y = drift("Wide refraction", .09, 1.), drift("Fine refraction", .034, .58)
    dx = g.mul(.2, safe, g.add(g.mul(.75, x), g.mul(.25, y)))
    dy = g.mul(.6, safe, g.add(g.mul(.35, x), g.mul(-.65, y)))
    warp = g.node("CompositorNodeDisplace")
    g.put(warp, "Image", washed)
    g.put(warp, "Vector", g.vec(dx, dy))
    g.put(warp, "X Scale", 1.)
    g.put(warp, "Y Scale", 1.)
    # Mix the original outside the eroded mask even if the sampler filters at zero displacement.
    sharp = g.mix(safe, washed, warp.outputs[0])
    luma = g.put(g.node("CompositorNodeRGBToBW"), 0, sharp).outputs[0]
    knee = g.ramp(luma, 2., 3.)
    bright = g.mix(knee, (0., 0., 0., 1.), sharp)
    blur = g.node("CompositorNodeBlur", filter_type="GAUSS", size_x=16, size_y=16)
    softened = g.put(blur, 0, bright).outputs[0]
    warm = g.mix(1., softened, (1., .74, .415, 1.), "MULTIPLY")
    g.put(g.node("CompositorNodeComposite"), 0, g.mix(.023, sharp, warm, "ADD"))


def quartz_material(*, macro=False):
    import bpy
    mat = bpy.data.materials.new("Quartz • iron-stained grains" if macro else "Quartz • sunlit ochre")
    mat.use_nodes = True
    g = Nodes(mat.node_tree)
    shader = mat.node_tree.nodes.get("Principled BSDF")
    variation = g.node("ShaderNodeAttribute", attribute_name="quartz_id").outputs["Fac"]
    if macro:
        g.put(shader, "Base Color", g.mix(variation, (.37, .155, .045, 1), (.85, .53, .225, 1)))
        g.put(shader, "Roughness", g.sub(.79, g.mul(.32, variation)))
    else:
        g.put(shader, "Base Color", g.mix(variation, (.58, .314, .124, 1), (.86, .565, .257, 1)))
        g.put(shader, "Roughness", g.sub(.82, g.mul(.20, variation)))
        g.put(shader, "Sheen Weight", .055)
        g.put(shader, "Sheen Tint", (1., .78, .49, 1.))
    return mat


def _slot_noise(count, seed=0):
    ids = np.arange(count, dtype=np.uint32) ^ np.uint32(seed)
    ids = (ids ^ (ids >> 16))*np.uint32(0x7feb352d)
    ids = (ids ^ (ids >> 15))*np.uint32(0x846ca68b)
    return (ids ^ (ids >> 16))/4294967296.


def setup_mpm_pointcloud_layer(scene, count, name="Newton Sand", material=None):
    """Allocate stable vertex slots once. Mesh to Points preserves the velocity field."""
    obj = _mesh(scene, name, np.zeros((count, 3), "f"))
    _attr(obj, "grain_radius", np.zeros(count, "f"))
    _attr(obj, "velocity", np.zeros((count, 3), "f"))
    _attr(obj, "quartz_id", _slot_noise(count))
    g, source, dst, _, _ = _geometry(obj)
    pts = g.node("GeometryNodeMeshToPoints", mode="VERTICES")
    g.put(pts, "Mesh", source)
    g.put(pts, "Radius", g.named("grain_radius"))
    shade = g.node("GeometryNodeSetMaterial")
    g.put(shade, "Geometry", pts.outputs[0])
    g.put(shade, "Material", material or quartz_material())
    if material is None:
        obj["macro_finish"] = False
    g.put(dst, 0, shade.outputs[0])
    scene.render.use_motion_blur = True
    obj.cycles.use_motion_blur = True
    obj.cycles.use_deform_motion = True
    obj["mpm_slots"] = count
    return obj


def update_mpm_pointcloud_frame(obj, cache_dir, frame, manifest=None):
    """Call after frame_set. No handler mutates the mesh at shutter subframes."""
    import bpy
    cache_dir = Path(cache_dir)
    if manifest is None:
        manifest = json.loads((cache_dir/"manifest.json").read_text())
    n = obj["mpm_slots"]
    if manifest["count"] != n or manifest["version"] != 3 or manifest["fps"] != FPS:
        raise ValueError("Incompatible point cache")
    path = cache_dir/f"{frame:04}.bin"
    data = np.fromfile(path, dtype="<f4")
    if data.size != n*7 or zlib.crc32(data) != manifest["frames"][str(frame)]["crc32"]:
        raise ValueError(f"Point cache size/CRC mismatch {path}")
    if not np.isfinite(data).all() or np.min(data[n*6:]) < 0:
        raise ValueError(f"Invalid point data {path}")
    # Resolve sub-grid aggregate radii for close photography. Retain slot IDs,
    # velocity and the separate large-scale ring curtains.
    domain = manifest.get("domain")
    # The domain is first known here. Leave user-supplied materials alone.
    macro = domain in ("macro_bounce", "tread_rooster")
    if obj.get("macro_finish", macro) != macro:
        tree = obj.modifiers[0].node_group
        shade = next(node for node in tree.nodes if node.bl_idname == "GeometryNodeSetMaterial")
        shade.inputs["Material"].default_value = quartz_material(macro=macro)
        obj["macro_finish"] = macro
    if domain == "tooth_bite_mpm" and manifest.get("mpm_count",0)>0:
        m = manifest["mpm_count"]
        vel = data[3*n:6*n].reshape(-1,3)[:m]
        t = np.clip((frame-743)/164,0,1)
        rising = 91*6*t*(1-t)*24/164
        spread = smooth(2,10,np.abs(vel[:,2]-rising))
        data[6*n:6*n+m] *= .80*(.095+.43*spread)
        # The low NW camera can see unsupported curtain sources after retraction.
        # Attenuate just the ballistic slots as the moving rim drops below them.
        if frame > 923:
            z = data[:3*n].reshape(-1,3)[m:,2]
            crown = 69.-112.*smooth(920,1004,frame)
            data[6*n+m:] *= (1.-smooth(crown-5.,crown+12.,z))*(1.-smooth(931,952,frame))
    elif domain == "tooth_bite_mpm":
        data[6*n:] *= .3
    elif domain == "deck_flood_mpm" and 575 <= frame <= 746:
        size = .46+.08*_slot_noise(n, 0x921bd53)
        data[6*n:] *= size*(.68-.33*smooth(668,682,frame))
    mesh = obj.data
    mesh.vertices.foreach_set("co", data[:3*n])
    mesh.attributes["velocity"].data.foreach_set("vector", data[3*n:6*n])
    mesh.attributes["grain_radius"].data.foreach_set("value", data[6*n:])
    mesh.update()
    bpy.context.view_layer.update()
    return n


# Asymmetric horns, with unclipped slope at the cutback crest.
DUNES = [(-138, 81, 68, 10, .18), (91, -109, 97, 16, -.22),
         (115, 134, 82, 13, .12), (-122, -86, 90, 11, -.19),
         (-245, -60, 87, 19, .16), (260, 15, 105, 24, -.24)]
SLUMP_DELAY = np.array([24, 30, 22, 13, 7, 0, 8, 16, 26, 35, 43, 32])


def rest_height(x, y):
    x, y = np.broadcast_arrays(x, y)
    r = np.hypot(x,y)
    h = .19*np.sin(.051*y+.2*np.sin(.13*x))+.067*np.sin(.128*x-.08*y)
    h *= smooth(1, 15, r)
    # Wind-scalloped heights and a discontinuous crest line on the large horns.
    scallop = .68*np.sin(.087*x+.071*y+.83*np.sin(.16*y))+.32*np.sin(.23*x-.111*y)
    for cx, cy, width, peak, skew in DUNES:
        q = np.clip((x-cx)/width, -1., 1.)
        height = peak*(1-q*q)**1.3
        d = y-cy-.61*width*q*q*(1+skew*q)
        d += 1.5*scallop
        height *= 1+.047*scallop+.015*np.sin(.34*x+.12*y)
        mound = np.maximum(0.,height-np.where(d>0, d*.62487, -d*.163))
        h = h+mound*smooth(-.9,1.35,mound)
    for wavelength, angle, shift in ((820,.28,.17),(367,-.32,.71),(172,.17,.24)):
        u = y*cos(angle)+x*sin(angle)
        v = x*cos(angle)-y*sin(angle)
        phase = (u/wavelength+shift+.114*np.sin(5*v/wavelength)+.03*np.sin(15*v/wavelength))%1
        h = h+wavelength*np.minimum(.15*phase,.62*(1-phase))*smooth(265,540,r)
    return h


def _lip(x, y):
    r = np.hypot(x,y)
    wobble = np.sin(.14*x+.031*y)+.51*np.cos(.27*y-.091*x)
    angle = np.arctan2(y,x)+.067*wobble
    sector = (np.floor(angle*12/tau).astype(int)+7)%12
    edge = 58+2.9*np.sin(3*angle)+1.8*np.cos(5*angle)+1.4*wobble
    return edge-r, angle, SLUMP_DELAY[sector]


def _erosion(x, y):
    d, angle, delay = _lip(x, y)
    # Brief unsupported edge, followed by two scarps and a talus apron.
    scar = (.98+.55*np.sin(6*angle+.3))*smooth(-.26,.26,d-1.4)
    heel = .41*np.exp(-((d-34)/2.4)**2)
    slump = -np.clip(.601*d, 0, 22.)+heel
    # Broad compaction and sloughed berms under 4.83 m crawler shoes.
    rut_y = np.abs(y)-8.33
    lateral = np.abs(rut_y)
    debris = np.sin(4.1*x+.9*y)*np.sin(6.5*y+.8*x)+.46*np.sin(8.2*x+3.1*y)
    compressed = 1-smooth(1.96,2.94,lateral+.04*debris)
    shoulder = np.exp(-((lateral-3.17+.076*debris)/.79)**2)
    profile = -.346*compressed+(.246+.073*debris)*shoulder
    profile += .022*compressed*debris
    burial = smooth(-5,4,d)*(.52+.18*np.sin(5*angle))
    track = profile*(1-burial)+.19*compressed*burial
    weak = np.exp(-((x+17)/6)**2-((y-8.24)/4)**2)
    return dict(delay=delay, scarp=scar, slump=slump, track=profile, worn=track-profile,
                shoe=1+8*(x+81), weak=weak, front=x+2.6*np.sin(y*.14)+.8*np.sin(.62*y+.14*x)+.49*debris,
                churn=.45*np.sin(.79*x+1.3*y)+.36*np.sin(1.7*x-.63*y)+.19*debris,
                gain=4.25*np.exp(-.5*(y/29)**2)*smooth(0,15,-x))


def _slump(e, f, g=None):
    # Same scalar formula for offline suspension sampling and the GN deformation.
    if g is None:
        add, sub, mul = np.add, np.subtract, lambda *a: reduce(np.multiply,a)
        ramp, exp = lambda v,a,b: smooth(a,b,v), np.exp
    else:
        add, sub, mul = g.add, g.sub, g.mul
        ramp, exp = g.ramp, lambda a:g.op("EXPONENT", a)
    clock = sub(f,e["delay"])
    progress = ramp(clock,578,709)
    z = mul(e["slump"],progress)
    for cut in (585, 648, 690):
        scar = sub(ramp(clock,cut,cut+3),ramp(clock,cut+5,cut+10))
        z = sub(z,mul(scar,e["scarp"]))
    z = sub(z,mul(.54,e["weak"],sub(ramp(f,574,584),ramp(f,621,663))))
    rut = mul(ramp(sub(f,e["shoe"]),-2,3),add(e["track"],mul(progress,e["worn"])))
    z = add(z,mul(rut,sub(1,ramp(e["shoe"],575,594))))
    u = sub(e["front"],mul(20/24,sub(f,577)))
    curl = add(1,mul(.38,e["churn"],exp(mul(-.088,u,u))))
    wave = mul(e["gain"],curl,exp(mul(-.027,u,u)),ramp(f,378,390),sub(1,ramp(f,565,578)))
    return add(z,wave)


def terrain_height(x, y, t):
    """World height on supported sand, t in seconds from F1."""
    x, y = np.broadcast_arrays(x, y)
    return rest_height(x, y)+_slump(_erosion(x, y), t*FPS+1)


def terrain_normal(x, y, t):
    p = np.array([terrain_height(x-.1,y,t)-terrain_height(x+.1,y,t),
                  terrain_height(x,y-.1,t)-terrain_height(x,y+.1,t),.2])
    return p/np.linalg.norm(p)


def bore_radius(t):
    f = 1+t*FPS
    return 33*smooth(704,743,f)*(1-smooth(988,1009,f))


def build_macro_crest_v3(scene, tex_dir=None):
    """Continuous substrate under the sparse layer of individually moving quartz grains."""
    def surface(x,y):
        return .004*np.cos(51*y+.28*np.sin(85*x))-.0012*np.exp(-((x+.002*np.sin(180*y))/.002)**2)
    rng = np.random.default_rng(4207)
    # Camera at a grazing angle sees well beyond the simulated rectangle.
    # Continue its density in the out-of-focus margins, leaving all hero slots untouched.
    x, y = rng.uniform([-.155,-.24],[.155,.24],(255000,2)).T
    keep = (np.abs(x)>.099) | (np.abs(y)>.079)
    x, y = x[keep], y[keep]
    radii = rng.uniform(.00009,.000325,len(x))
    halo = setup_mpm_pointcloud_layer(scene,len(x),"Static quartz beyond the macro patch",
                                      quartz_material(macro=True))
    halo.data.vertices.foreach_set("co",np.column_stack([x,y,surface(x,y)+radii]).astype("f").ravel())
    halo.data.attributes["grain_radius"].data.foreach_set("value",radii.astype("f"))
    halo.data.update()
    x,y = np.meshgrid(np.linspace(-.155,.155,621),np.linspace(-.24,.24,961))
    h = surface(x,y)+rng.normal(0,.000036,x.shape)
    # Outward row direction is +Y here, so reverse the radial winding.
    faces = _grid(1,len(y),x.shape[1])[:,::-1]
    return _mesh(scene,"S01 S07 quartz substrate",np.stack((x,y,h),axis=-1),
                 faces,sand_shader(scene,tex_dir,macro=True))


def _flow_keys(obj, frames, positions):
    """Absolute shapes keep the advected texture and point slots coherent at shutter time."""
    times = []
    for frame in frames:
        key = obj.shape_key_add(name=f"F{frame:.2f}",from_mix=False)
        obj.data.shape_keys.use_relative = False
        key.interpolation = "KEY_LINEAR"
        key.data.foreach_set("co",np.ascontiguousarray(positions(frame),"f").ravel())
        times.append((frame,key.frame))
    _keys(obj.data.shape_keys,"eval_time",times)
    obj.cycles.use_motion_blur = obj.cycles.use_deform_motion = True


def _veil_material(name, *, rim=False):
    import bpy
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    g = Nodes(mat.node_tree)
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    g.put(bsdf,"Base Color",(.81,.492,.218,1.))
    g.put(bsdf,"Roughness",.86)
    g.put(bsdf,"Specular IOR Level",.12)
    # A little warm scattered light keeps the back faces luminous in shadow.
    g.put(bsdf,"Emission Color",(.9,.57,.29,1.))
    g.put(bsdf,"Emission Strength",.16)
    uvw = g.node("ShaderNodeAttribute",attribute_name="veil_flow").outputs["Vector"]
    feather = g.node("ShaderNodeAttribute",attribute_name="veil_edge").outputs["Fac"]
    opacity = g.node("ShaderNodeObjectInfo").outputs["Alpha"]
    wisps = g.add(g.mul(.7,g.noise(uvw,1.,3)),g.mul(.3,g.noise(uvw,3.4,2)))
    density = g.mul(g.ramp(wisps,.29,.49),g.add(.10,g.mul(.22,g.ramp(wisps,.38,.69))))
    if rim:
        # Follow the same staggered 690 + delay scarp as the collapsing basin.
        delay = g.node("ShaderNodeAttribute",attribute_name="veil_delay").outputs["Fac"]
        clock = g.node("ShaderNodeValue").outputs[0]
        _keys(clock,"default_value",[(685,685.),(748,748.)])
        local = g.sub(clock,delay)
        density = g.mul(density,g.ramp(local,685,695),g.sub(1,g.ramp(local,707,729)))
    g.put(bsdf,"Alpha",g.mul(density,feather,opacity))
    return mat


def _veil(scene, name, mat, faces, flow, feather, frames, positions, envelope):
    obj = _mesh(scene,name,positions(frames[0]),faces,mat)
    _attr(obj,"veil_flow",flow)
    _attr(obj,"veil_edge",feather)
    # Cycles 4.3 uses ray visibility instead of the legacy material shadow_method.
    obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = False
    _flow_keys(obj,frames,positions)
    _keys(obj,"color",[(f,(1.,1.,1.,alpha)) for f,alpha in envelope])
    _show(obj,int(envelope[0][0]),ceil(envelope[-1][0]))
    return obj


def _rim_avalanche(scene):
    """Trace the actual irregular erosion contour, then spill inward over its lip."""
    rows, cols = 13, 384
    theta = np.arange(cols)*tau/cols
    cx, cy = np.cos(theta), np.sin(theta)
    lo, hi = np.full(cols,49.), np.full(cols,67.)
    for _ in range(13):
        r = (lo+hi)*.5
        inside = _lip(r*cx,r*cy)[0] > 0
        lo, hi = np.where(inside,r,lo), np.where(inside,hi,r)
    lip = .5*(lo+hi)
    delay = _lip(lip*cx,lip*cy)[2]
    across, a = np.broadcast_arrays(np.linspace(-1,1,rows)[:,None],theta)
    edge = (1-across**2)**2
    flow = np.stack((7*np.cos(a),7*np.sin(a),across*2.4+.4*np.sin(9*a)),axis=-1)
    def positions(f):
        u = smooth(685,728,f-delay)
        billow = .5+.3*np.sin(13*a-.23*f)+.2*np.sin(23*a+.12*f)
        radius = lip-4.8*u+(4.1+3.8*u)*across+1.5*(billow-.5)
        x, y = radius*cx, radius*cy
        z = terrain_height(x,y,seconds(f))+.28+edge*(.55+2.8*billow)*np.sin(pi*.86*u)
        return np.stack((x,y,z),axis=-1)
    obj = _veil(scene,"S10 • rim avalanche",_veil_material("Lip • airborne fines",rim=True),
                _grid(1,rows,cols,True),flow.reshape(-1,3),edge.ravel(),
                np.arange(685,749,3),positions,[(685,0.),(696,.84),(733,.84),(748,0.)])
    _attr(obj,"veil_delay",np.tile(delay,rows))


_GUST = .85*FPS


def _wash_positions(hit, birth, sign, u, angle, across, lift, swirl=1.):
    # A decaying angular velocity maintains a strong lateral component as
    # each wing vortex expands. Its centre advects independently in +Y.
    theta = angle+sign*swirl*.53*np.log1p(4.2*u)
    radius = 5.+21.*u+(3.4+3.1*u)*across
    x = hit[0]+radius*np.cos(theta)
    y = hit[1]+radius*np.sin(theta)+4.25*u
    z = terrain_height(x,y,seconds(birth+_GUST*u))+.045+lift*np.sin(pi*u)
    return np.column_stack((x,y,z))


def _wash_veil(scene, mat, hit, birth, sign, phase, strength, name):
    # Three broken arcs with independent billows and fully feathered ends.
    rows, cols = 9, 45
    sector, across, along = np.meshgrid(np.arange(3),np.linspace(-1.,1.,rows),
                                       np.linspace(-1.,1.,cols),indexing="ij")
    sector, across, along = sector.ravel(), across.ravel(), along.ravel()
    angle = phase+sector*tau/3+along*(.94+.12*np.sin(phase+sector))
    billow = .5+.3*np.sin(6*angle+phase)+.2*np.sin(10*angle-.7*phase)
    edge = (1-across**2)**2*(1-along**4)**2
    flow = np.column_stack((3.7*along+.5*across,2.6*across+billow,sector*4+phase))
    lift = .24+(1-across**2)*(.74+1.85*billow)
    width = across+.23*(billow-.5)
    def positions(f):
        return _wash_positions(hit,birth,sign,(f-birth)/_GUST,angle,width,lift)
    peak = min(1.,strength)
    times = np.linspace(birth,birth+_GUST,11)
    visible = np.unique(np.clip(times,265,340))
    envelope = [(f,peak*smooth(265,269,f)*(1-smooth(330,340,f))*
                 smooth(birth,birth+4,f)*(1-smooth(birth+9,birth+_GUST,f))) for f in visible]
    _veil(scene,name,mat,_grid(3,rows,cols),flow,edge,times,positions,envelope)


def build_downwash_fx_v3(scene, telemetry="flight_telemetry_v3.json", *, craft="LEAD", grains=2100):
    """Launch paired, counter-rotating pulses at 24/7 Hz from delayed ground hits."""
    if callable(telemetry):
        sample = telemetry
    else:
        frames = json.loads(Path(telemetry).read_text(encoding="utf-8"))["frames"]
        sample = lambda f:frames[str(f)][craft]
    rng = np.random.default_rng(420)
    result = []
    mat = quartz_material()
    dust = _veil_material("Hover • suspended quartz")
    for f in range(246,341,7):
        data = sample(f)
        h = float(data["agl_height"])
        strength = (1-smooth(8,28,h))*data["rel_lift"]*data["spread_ratio"]**2
        if strength < .03:
            continue
        birth = f+FPS*data.get("delay_s",h/30)
        if birth >= 340 or birth+_GUST <= 265:
            continue
        for side, sign in (("left",1),("right",-1)):
            hit = np.asarray(data[side+"_ground_hit"])
            phase = rng.uniform(-pi,pi)
            angle = phase+rng.integers(3,size=grains)*tau/3+rng.normal(0,.49,grains)
            radius = rng.uniform(.004,.015,grains)
            across = rng.uniform(-.88,.88,grains)
            swirl = rng.uniform(.72,1.28,grains)
            hop = rng.uniform(.12,1.35,grains)
            def xyz(frame):
                return _wash_positions(hit,birth,sign,(frame-birth)/_GUST,angle,across,hop,swirl)
            # Avoid the film builder's legacy 1.67x "Downwash" radius boost.
            obj = setup_mpm_pointcloud_layer(scene,grains,f"S05 • vortex {side} {f}",mat)
            mesh = obj.data
            mesh.attributes["grain_radius"].data.foreach_set("value",radius.astype("f"))
            _flow_keys(obj,np.linspace(birth,birth+_GUST,11),xyz)
            # No velocity field for shape-keyed geometry. Cycles samples deformation.
            mesh.attributes.remove(mesh.attributes["velocity"])
            g = Nodes(obj.modifiers[0].node_group)
            pts = next(node for node in g.tree.nodes if node.bl_idname=="GeometryNodeMeshToPoints")
            frame = g.node("GeometryNodeInputSceneTime").outputs["Frame"]
            fade = g.mul(min(strength,1.),g.ramp(frame,265,269),g.sub(1,g.ramp(frame,330,340)),
                         g.ramp(frame,birth,birth+2),g.sub(1,g.ramp(frame,birth+11,birth+_GUST)))
            g.put(pts,"Radius",g.mul(g.named("grain_radius"),fade))
            _show(obj,max(265,int(birth)),min(340,ceil(birth+_GUST)))
            _wash_veil(scene,dust,hit,birth,sign,phase,strength,f"S05 • sand mist {side} {f}")
            result.append(obj)
    return result


@dataclass(frozen=True)
class Plume:
    name: str
    cache: str
    first: int
    frames: int
    anchor: tuple
    yaw: float
    gain: float


COLLAR = Plume("dust_collar","dust_collar_v3",743,268,(0,0,0),0,.30)
PLUMES = (COLLAR, Plume("jet_left","jet_dust_v3",745,96,(-33,-7,-13),163,.39),
          Plume("throat_blowback","throat_blowback_v3",865,56,(-16,20,55),-26,.27))
IMPACT = Plume("impact_wall","impact_wall_v3",937,72,(13,49,-7),78,.41)


def attach_breach_vdbs_v3(scene, vdb_dir_rel="//vdb_cache", *, events=PLUMES):
    import bpy
    if any(sum(e.first<=f<e.first+e.frames for e in events)>2 for f in range(1,1153)):
        raise ValueError("At most two simultaneous VDB volumes")
    scene.cycles.volume_bounces = 0
    scene.cycles.volume_step_rate = 3.
    scene.cycles.volume_max_steps = 64
    result = []
    for e in events:
        v = bpy.data.volumes.new(e.name)
        rel = Path(e.cache)/"fluid_data_0001.vdb"
        if str(vdb_dir_rel).startswith("//"):
            v.filepath = "//"+(Path(str(vdb_dir_rel)[2:])/rel).as_posix()
        else:
            v.filepath = str(Path(vdb_dir_rel)/rel)
        v.is_sequence = True
        v.sequence_mode = "EXTEND"
        v.frame_start, v.frame_duration, v.frame_offset = e.first,e.frames,0
        v.velocity_scale = 0
        obj = _object(scene,e.name,v)
        obj["dune_cache"] = e.cache
        obj["dune_event"] = e.name
        obj.cycles.use_motion_blur = False
        obj.rotation_euler.z = radians(e.yaw)
        x,y,z = e.anchor
        last = e.first+e.frames-1
        if e.cache == COLLAR.cache:
            _keys(obj,"location",[(f,(x,y+axis(f)[0],z)) for f in range(e.first,last+1,2)])
        elif e.name == "throat_blowback":
            _keys(obj,"location",[(f,(-3.6,18.4+axis(f)[0],6.4+axis(f)[1]))
                                  for f in range(e.first,last+1)])
        else:
            _keys(obj,"location",[(e.first,e.anchor),(last,(x,y+5*(e.frames-1)/FPS,z))])
        _show(obj,e.first,last)
        mat = bpy.data.materials.new(e.name)
        mat.use_nodes = True
        mat.node_tree.nodes.clear()
        g = Nodes(mat.node_tree)
        node = g.node("ShaderNodeVolumePrincipled")
        g.put(node,"Color",(.88,.609,.321,1.))
        g.put(node,"Anisotropy",.42)
        g.put(node,"Density Attribute","density")
        density = [(e.first,.04),(e.first+5,e.gain),(last-22,e.gain*.77),(last,0)]
        if e == COLLAR:
            # The near side of this volume also crosses the S11 throat sightline.
            # Rejoin the original linear decay at the cut, preserving S12–S14.
            def decay(f):
                return e.gain*(1-.23*(f-e.first-5)/(last-22-e.first-5))
            density = [(e.first,.04*.62),(e.first+5,e.gain*.62),
                       (792,.62*decay(792)),(793,decay(793)),*density[2:]]
        _keys(node.inputs["Density"],"default_value",density)
        g.put(g.node("ShaderNodeOutputMaterial"),"Volume",node.outputs[0])
        v.materials.append(mat)
        result.append(obj)
    return result

# The three-fold jaw and translating breach use the rig's world-space clock.
def axis(f):
    return 22*smooth(793,939,f), -22+91*smooth(743,907,f)-112*smooth(920,1004,f)


def jaw_profile(a, f):
    u = ((a-.36) % tau)*(240/tau)
    j = (u>=88).astype(int)+(u>=159).astype(int) if isinstance(u,np.ndarray) else int(u>=88)+int(u>=159)
    t = (u-np.choose(j,[0,88,159]))/np.choose(j,[88,71,81])
    h = np.maximum(0,np.sin(pi*t))**.62
    crest = (-1.95+np.choose(j,[13.91,10.15,11.47])*(.88+.24*t)*h+
             .29*np.sin(9*a)+.12*np.sin(27*a))
    close = .136*(j==0)*smooth(849,868,f)+np.where(j==0,.88,1.02)*smooth(933+2*j,973+2*j,f)
    return 27-(crest+7.2)*np.sin(close), -7.2+(crest+7.2)*np.cos(close)


def fall_source(a, f, kind):
    """0 crater seam, 1 inner crown, 2 outer armour. Broadcast in angle/time."""
    cy, cz = axis(f)
    r, h = jaw_profile(a,f)
    fold = .55*np.sin(17*a+.3*np.sin(5*a))+.24*np.cos(37*a+.06*f)
    seam = 32+1.4*np.sin(5*a)+1.1*np.sin(11*a+.03*f)
    radius = np.where(kind==0,seam,np.where(kind==1,r-.5,30.25))+.47*fold
    x,y = radius*np.cos(a), cy+radius*np.sin(a)
    z = np.where(kind==1,cz+h+.55+fold,cz-6.1+fold)
    rim = kind==0
    if np.any(rim):
        x0, y0 = x[rim], y[rim]
        z[rim] = terrain_height(x0,y0,seconds(np.broadcast_to(f,x.shape)[rim]))+3.6+fold[rim]
    return np.stack((x,y,z),axis=-1)


def _scans(tex_dir):
    import bpy
    root = Path(tex_dir) if tex_dir is not None else Path(__file__).resolve().parents[2]/"assets"/"textures"
    images = {}
    for family in ("dense_sand","aerial_sand"):
        for channel in ("diff","nor_gl","rough"):
            p = (root/f"{family}_{channel}_2k.jpg").resolve(strict=True)
            im = bpy.data.images.load(str(p),check_existing=True)
            im.colorspace_settings.name = "sRGB" if channel=="diff" else "Non-Color"
            if not im.packed_file:
                im.pack()
            images[family,channel] = im
    return images


# Project each capture twice. The geometry and shader share these metric transforms.
PROJECTIONS = (("dense_sand",2.6,.18),("dense_sand",4.37,-.79),
               ("aerial_sand",19.,-.28),("aerial_sand",43.6,.94))


def _scan_displacer(images):
    """Integrate scanned tangent slopes on a periodic grid via least squares.
    There is no supplied height TIFF. Suppress lighting-scale drift at DC.
    """
    fields = {}
    for family, size, angle in PROJECTIONS:
        if family in fields:
            continue
        im = images[family,"nor_gl"]
        w,h = im.size
        rgba = np.empty((h,w,4),np.float32)
        im.pixels.foreach_get(rgba.ravel())
        # 512² is ample for physical vertices. Keep full 2K for shading.
        n = 512
        normal = 2*rgba[:,:,:3].reshape(n,h//n,n,w//n,3).mean((1,3))-1
        u,v = np.meshgrid(tau*np.fft.rfftfreq(n),tau*np.fft.fftfreq(n))
        slope = -normal[:,:,:2]/np.maximum(.34,normal[:,:,2:])
        spectrum = -1j*(u*np.fft.rfft2(slope[:,:,0])+v*np.fft.rfft2(slope[:,:,1]))
        relief = np.fft.irfft2(spectrum/(u*u+v*v+.0009))
        fields[family] = np.clip(relief/max(1e-6,relief.std()),-3.,3.).astype("f")
    def height(x,y):
        z = 0.
        for (family,size,a),amp in zip(PROJECTIONS,(.005,.003,.029,.018)):
            tile = fields[family]
            u = ((x*cos(a)-y*sin(a))*n/size-.5)%n
            v = ((y*cos(a)+x*sin(a))*n/size-.5)%n
            i,j = u.astype(int)%n, v.astype(int)%n
            dx,dy = u-np.floor(u),v-np.floor(v)
            z += amp*((1-dy)*((1-dx)*tile[j,i]+dx*tile[j,(i+1)%n])+
                      dy*((1-dx)*tile[(j+1)%n,i]+dx*tile[(j+1)%n,(i+1)%n]))
        return z
    return height


def sand_shader(scene, tex_dir=None, *, macro=False, images=None):
    import bpy
    images = images or _scans(tex_dir)
    mat = bpy.data.materials.new("Wind polished quartz")
    mat.use_nodes = True
    g = Nodes(mat.node_tree)
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    geo = g.node("ShaderNodeNewGeometry")
    pos = geo.outputs["Position"]
    sep = g.put(g.node("ShaderNodeSeparateXYZ"),0,pos)
    x,y,z = sep.outputs[:3]
    camera = g.node("ShaderNodeCameraData")
    depth = camera.outputs["View Distance"]
    near = g.sub(1,g.ramp(depth,9,78))
    def rotate(v,a):
        rot = g.node("ShaderNodeVectorRotate",rotation_type="Z_AXIS")
        g.put(rot,"Vector",v)
        return g.put(rot,"Angle",a).outputs[0]
    def vector(op,a,b):
        n = g.node("ShaderNodeVectorMath",operation=op)
        g.put(n,0,a)
        return g.put(n,1,b).outputs[0]
    # World XY metric UVs. Undo each rotation on signed tangent normals before blending.
    def sample(family,channel,uv):
        tex = g.node("ShaderNodeTexImage",image=images[family,channel],extension="REPEAT")
        return g.put(tex,"Vector",uv).outputs[0]
    layers = []
    for family,size,a in PROJECTIONS:
        uv = g.scale(rotate(pos,a),1/size)
        n = rotate(vector("SUBTRACT",sample(family,"nor_gl",uv),(.5,.5,.5)),-a)
        layers.append((sample(family,"diff",uv),sample(family,"rough",uv),n))
    def blend(a,b,w):
        return [g.mix(w,l,r) for l,r in zip(a,b)]
    dense = blend(*layers[:2],g.ramp(g.noise(pos,.6,3),.26,.76))
    aerial = blend(*layers[2:],g.ramp(g.noise(pos,.066,3),.24,.74))
    albedo,rough,normal = blend(aerial,dense,g.add(.07,g.mul(.82,near)))
    # Apply mapped slope in the terrain frame without requiring UV tangents on deforming geometry.
    slope = vector("MULTIPLY",normal,(.85,.85,0.))
    if not macro:
        # A tighter projection of the 2K scan for the shoe insert only.
        close = g.sub(1,g.ramp(depth,4.,6.))
        uv = g.scale(rotate(pos,.53),1/1.12)
        pits = rotate(vector("SUBTRACT",sample("dense_sand","nor_gl",uv),(.5,.5,.5)),-.53)
        slope = vector("ADD",slope,g.scale(vector("MULTIPLY",pits,(1.32,1.32,0.)),close))
        micro_rough = g.op("MULTIPLY",g.sub(sample("dense_sand","rough",uv),.44),1.9,clamp=True)
        rough = g.mix(close,rough,micro_rough)
    base = vector("ADD",geo.outputs["Normal"],slope)
    base = g.put(g.node("ShaderNodeVectorMath",operation="NORMALIZE"),0,base).outputs[0]
    lee = g.put(g.node("ShaderNodeSeparateXYZ"),0,geo.outputs["Normal"]).outputs[1]
    track = g.node("ShaderNodeAttribute",attribute_name="track_mask").outputs["Fac"]
    strength = g.mul(g.sub(1,g.ramp(lee,.14,.45)),g.sub(1,g.mul(.96,track)),
                     g.ramp(g.noise(pos,.21,2),.25,.60))
    warp = g.add(g.mul(1.29,g.sub(g.noise(pos,.26,3),.5)),g.mul(.13,g.noise(pos,1.4,2)))
    # Rounded ridges of a stretched, folded random field branch and die away.
    bed = g.vec(g.mul(.145,x),g.add(y,warp),g.mul(.24,z))
    field = g.sub(g.noise(bed,3.65,1.3),.5)
    ripple = g.op("EXPONENT",g.mul(-53,field,field))
    streak = g.noise(g.vec(g.add(x,warp),g.mul(.22,y),z),.33,3)
    relief = g.add(g.mul(.009 if not macro else .00014,near,strength,ripple),
                   g.mul(.019 if not macro else .00003,streak))
    facets = g.node("ShaderNodeTexVoronoi",feature="F1",voronoi_dimensions="3D")
    g.put(facets,"Vector",pos)
    g.put(facets,"Scale",1650 if macro else 520)
    dist = facets.outputs["Distance"]
    facing = g.node("ShaderNodeLayerWeight").outputs["Facing"]
    resolvable = g.sub(1,g.ramp(depth,5.,20.))
    flash = g.mul(g.sub(1,g.ramp(dist,.105,.172)),g.ramp(facing,.29,.72),resolvable)
    bump = g.node("ShaderNodeBump")
    g.put(bump,"Normal",base)
    g.put(bump,"Distance",1.)
    grain = .00022 if macro else g.add(.00022,g.mul(.00017,close))
    g.put(bump,"Height",g.add(relief,g.mul(grain,resolvable,dist)))
    g.put(bsdf,"Normal",bump.outputs["Normal"])
    dust = g.add(.70,g.mul(.15,rough))
    if not macro:
        dust = g.add(dust,g.mul(.21,close,g.sub(rough,.5)))
    spec = g.add(.12,g.mul(.10,facets.outputs["Color"]))
    g.put(bsdf,"Roughness",g.add(dust,g.mul(flash,g.sub(spec,dust))))
    g.put(bsdf,"Specular IOR Level",g.add(.30,g.mul(.69,flash)))
    g.put(bsdf,"Sheen Weight",.074)
    g.put(bsdf,"Sheen Tint",(1.,.72,.39,1.))
    hue = g.mix(streak,(.45,.217,.079,1),(.73,.44,.20,1))
    tint = g.mix(.41,hue,g.scale(albedo,2.18),"MULTIPLY")
    g.put(bsdf,"Base Color",g.scale(tint,g.sub(1.,g.mul(.095,track))))
    g.put(g.node("ShaderNodeOutputAOV",aov_name=HORIZON),"Value",1.)
    return mat


def _deform(obj,x,y):
    e = _erosion(x,y)
    for k,v in e.items():
        _attr(obj,k,v)
    g,src,dst,f,_ = _geometry(obj)
    height = _slump({k:g.named(k) for k in e},f,g)
    exposure = g.mul(g.ramp(f,704,743),g.sub(1,g.ramp(f,988,1009)))
    # Follow the translating axis so the cut never slices through a rising flank.
    pos = g.node("GeometryNodeInputPosition").outputs[0]
    sep = g.put(g.node("ShaderNodeSeparateXYZ"),0,pos)
    px,py = sep.outputs[:2]
    py = g.sub(py,g.mul(22,g.ramp(f,793,939)))
    radius = g.op("SQRT",g.add(g.mul(px,px),g.mul(py,py)))
    a = g.op("ARCTAN2",py,px)
    edge = g.add(33,g.add(g.mul(1.45,g.op("SINE",g.mul(5,a))),
                          g.mul(1.10,g.op("SINE",g.add(g.mul(11,a),g.mul(.03,f))))))
    pull = g.mul(exposure,g.op("MAXIMUM",0,g.sub(edge,radius)))
    delta = g.op("DIVIDE",pull,g.op("MAXIMUM",.00001,radius))
    node = g.node("GeometryNodeSetPosition")
    g.put(node,"Geometry",src)
    g.put(node,"Offset",g.vec(g.mul(px,delta),g.mul(py,delta),g.sub(height,g.mul(3.65,pull))))
    stamp = g.node("GeometryNodeStoreNamedAttribute",data_type="FLOAT",domain="POINT")
    g.put(stamp,"Geometry",node.outputs[0])
    g.put(stamp,"Name","track_mask")
    mask = g.mul(g.ramp(g.sub(f,g.named("shoe")),-2,3),g.sub(1,g.ramp(g.named("shoe"),575,594)),
                 g.sub(1,g.ramp(g.op("ABSOLUTE",g.sub(g.op("ABSOLUTE",sep.outputs[1]),8.33)),2.5,4.)))
    g.put(stamp,"Value",mask)
    g.put(dst,0,stamp.outputs[0])


def build_arrakis_erg_v3(scene, tex_dir=None, hdri_path=None, *, sun_azimuth=117., cols=1536):
    images = _scans(tex_dir)
    displace = _scan_displacer(images)
    mat = sand_shader(scene,images=images)
    result = {}
    if hdri_path:
        result["sun"] = _light(scene,hdri_path,sun_azimuth)
    # Allocate additional angular samples over both hero track shoulders.
    extra = np.linspace(.04,.22,max(8,cols//12))**1.004
    theta = np.unique(np.r_[np.arange(cols)*tau/cols,pi-extra,pi+extra])
    cols = len(theta)
    shells = {"Basin": np.r_[.0001,np.arange(.25,65.,.25),np.linspace(65.,100.,221)[:-1],np.linspace(100,200,151)],
              "Erg": np.r_[np.arange(200.,400.,1.25),np.linspace(400.,3000.,330)]}
    for name,r in shells.items():
        x,y = (r[:,None]*np.cos(theta)).ravel(), (r[:,None]*np.sin(theta)).ravel()
        h = rest_height(x,y)+displace(x,y)*(1-smooth(210,430,np.hypot(x,y)))
        obj = _mesh(scene,name,np.column_stack([x,y,h]),_grid(1,len(r),cols,True),mat)
        obj.pass_index = TERRAIN_ID
        obj["erg_shell"] = True
        result[name] = obj
        if name=="Basin":
            _deform(obj,x,y)
    _rim_avalanche(scene)
    return result

def _budget(scene):
    scene.cycles.volume_bounces = 0
    scene.cycles.volume_step_rate = 3.
    scene.cycles.volume_max_steps = 64
    scene.cycles.transparent_max_bounces = max(16,scene.cycles.transparent_max_bounces)


def configure_device_v3(scene, device):
    """Explicit renderer selection. Never silently route GPU jobs onto CPU."""
    import bpy
    scene.render.engine = "CYCLES"
    device = device.upper()
    _budget(scene)
    if device=="CPU":
        scene.cycles.device = "CPU"
        return ["CPU"]
    if device not in ("CUDA","OPTIX"):
        raise ValueError(device)
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = device
    prefs.refresh_devices()
    names = [d.name for d in prefs.devices if d.type==device]
    if not names:
        raise RuntimeError(f"No {device} renderer available")
    for d in prefs.devices:
        d.use = d.type==device
    scene.cycles.device = "GPU"
    return names


def _windows(obj,*windows):
    _keys(obj,"hide_render",[(f,v) for lo,hi in windows for f,v in
                             ((lo-1,True),(lo,False),(hi,False),(hi+1,True))],"CONSTANT")


def _scattering(name,speed,alpha,*,scale=(.35,.10,.64),fall=False,fog=False,
                stream=False,collar=False,sun_azimuth=117.):
    """Thin camera-facing scattering approximation on contoured geometry."""
    import bpy
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    g = Nodes(mat.node_tree)
    mat.node_tree.nodes.remove(mat.node_tree.nodes["Principled BSDF"])
    mat.cycles.emission_sampling = "NONE"
    geo = g.node("ShaderNodeNewGeometry")
    xyz = g.put(g.node("ShaderNodeSeparateXYZ"),0,geo.outputs["Position"])
    x,y,z = xyz.outputs[:3]
    advect = g.node("ShaderNodeValue",label="Wind travel (m)").outputs[0]
    _keys(advect,"default_value",[(1,0.),(1152,1151*speed/FPS)])
    if fall:
        z = g.add(z,advect)
    else:
        y = g.sub(y,advect)
    uv = g.vec(g.mul(x,scale[0]),g.mul(y,scale[1]),g.mul(z,scale[2]))
    warp = g.node("ShaderNodeVectorMath",operation="ADD")
    g.put(warp,0,uv)
    noise = g.node("ShaderNodeTexNoise")
    g.put(noise,"Vector",uv)
    g.put(noise,"Scale",.67)
    g.put(noise,"Detail",2.)
    g.put(warp,1,g.scale(noise.outputs["Color"],1.8))
    texture = g.noise(warp.outputs[0],1.,3)
    edge = g.node("ShaderNodeAttribute",attribute_name="veil_edge").outputs["Fac"]
    weight = g.node("ShaderNodeObjectInfo").outputs["Alpha"]
    if fog:
        wisps = g.add(.67,g.mul(.48,texture))
    elif fall:
        wisps = g.add(.17,g.mul(.83,g.ramp(texture,.29,.64)))
    else:
        wisps = g.ramp(texture,.30,.68)
    density = g.mul(edge,weight,alpha,wisps)
    a = radians(sun_azimuth)
    dot = g.node("ShaderNodeVectorMath",operation="DOT_PRODUCT")
    g.put(dot,0,geo.outputs["Incoming"])
    g.put(dot,1,(-cos(a)*.978,-sin(a)*.978,-.208))
    scatter = g.ramp(dot.outputs["Value"],-.28,.96)
    warm = g.mix(texture,(.55,.252,.073,1),(.99,.71,.35,1))
    power = g.add(.70 if fall else .49,g.mul(.78,scatter))
    if fog:
        # Far side of the throat gets a luminous amber rim, even deep in shadow.
        side = g.ramp(g.add(g.mul(x,cos(a)),g.mul(xyz.outputs[1],sin(a))),-13.,19.)
        power = g.add(.19,g.mul(.66,side))
        # Grade in the rising mouth's local space. Restore the hook close-up unchanged.
        insert = g.node("ShaderNodeValue",label="S11 throat contrast").outputs[0]
        _keys(insert,"default_value",[(745,1.),(792,1.),(793,0.)],"CONSTANT")
        local = g.node("ShaderNodeTexCoord").outputs["Object"]
        height = g.put(g.node("ShaderNodeSeparateXYZ"),0,local).outputs["Z"]
        amber = g.ramp(height,-32.,2.)
        tint = g.mix(amber,(.117,.048,.016,1.),(.95,.53,.17,1.))
        warm = g.mix(insert,warm,tint)
        density = g.mul(density,g.sub(1,g.mul(.38,insert)))
    if stream:
        # Preserve the earlier wide shots. After the last cut the wind is lit
        # independently of the ground, with a small grazing backscatter lobe.
        after = g.node("ShaderNodeValue",label="S15 sunlit drift").outputs[0]
        _keys(after,"default_value",[(1008,0.),(1009,1.)],"CONSTANT")
        grazing = g.node("ShaderNodeLayerWeight").outputs["Facing"]
        warm = g.mix(after,warm,g.mix(texture,(.90,.54,.22,1.),(1.,.81,.50,1.)))
        power = g.add(power,g.mul(after,g.add(.32,g.mul(.19,grazing))))
        density = g.mul(density,g.sub(1,g.mul(.24,after)))
        density = g.op("MINIMUM",density,g.sub(1,g.mul(.78,after)))
    if collar:
        # Fade tangent intersections as well as the two open grid boundaries.
        normal = g.node("ShaderNodeVectorMath",operation="DOT_PRODUCT")
        g.put(normal,0,geo.outputs["Normal"])
        g.put(normal,1,geo.outputs["Incoming"])
        density = g.mul(density,g.ramp(g.op("ABSOLUTE",normal.outputs["Value"]),.015,.36))
    # Sum transmitted and in-scattered radiance directly. Avoid stochastic
    # transparent vs diffuse sampling on each of the many low-opacity layers.
    opacity = g.op("MINIMUM",density,.975)
    through = g.node("ShaderNodeBsdfTransparent")
    g.put(through,"Color",g.sub(1,opacity))
    scatter_light = g.node("ShaderNodeEmission")
    g.put(scatter_light,"Color",warm)
    g.put(scatter_light,"Strength",g.mul(power,opacity))
    total = g.node("ShaderNodeAddShader")
    g.put(total,0,through.outputs[0])
    g.put(total,1,scatter_light.outputs[0])
    g.put(mat.node_tree.nodes["Material Output"],"Surface",total.outputs[0])
    return mat


def _sheet(scene,name,mat,faces,edge,positions,frames=None,envelope=None):
    obj = _mesh(scene,name,positions if frames is None else positions(frames[0]),faces,mat)
    _attr(obj,"veil_edge",edge.ravel())
    obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = False
    if frames is not None:
        _flow_keys(obj,frames,positions)
    if envelope:
        _keys(obj,"color",[(f,(1.,1.,1.,a)) for f,a in envelope])
        _show(obj,envelope[0][0],envelope[-1][0])
    return obj


def _saltation(scene,light):
    layers = []
    # Slightly offset grids avoid coherent edges. Follow the same live terrain graph.
    for k,(speed,base,reach,alpha) in enumerate(((9.7,.11,152,.19),(12.4,.39,365,.135),(14.8,.97,540,.12))):
        cols = (352,448,384)[k]
        r = np.linspace(.001,reach,(174,211,200)[k])[:,None]
        angle = tau*(np.arange(cols)+.42*k)/cols
        x,y = (r*np.cos(angle)).ravel(),(r*np.sin(angle)).ravel()
        h = rest_height(x,y)
        slope = abs(rest_height(x,y+1.6)-rest_height(x,y-1.6))
        crest = smooth(.2,1.6,slope)
        streak = .5+.27*np.sin(.36*x+.04*y)+.23*np.cos(.179*x+.11*y+.45*k)
        lift = base*(.58+1.2*streak)+.43*k*crest*streak
        fade = (1-smooth(.76*reach,reach,np.hypot(x,y)))*(.46+.45*streak+.56*crest)
        mat = _scattering(f"Saltation {k+1}",speed,alpha,scale=(.53/(k+1),.088/(k+1),.49),
                          stream=True,**light)
        obj = _sheet(scene,f"Sand stream {k+1}",mat,_grid(1,len(r),cols,True),fade,
                     np.column_stack((x,y,h+np.clip(lift,.05,2.2))))
        _deform(obj,x,y)
        _windows(obj,(49,480),(577,1152))
        layers.append(obj)
    return layers


def _vehicle_plumes(scene,light):
    # Rolling wakes trail each bogie. A shorter envelope keeps the near shoe visible.
    rows,cols = 10,32
    j,b,t = np.meshgrid(np.arange(8),np.linspace(-1,1,rows),np.linspace(0,1,cols),indexing="ij")
    rear = j%2==0
    side = np.where(j%4<2,1,-1)
    near = j>=4
    edge = (1-b*b)**1.6*smooth(0,.16,t)*(1-smooth(.42,1,t))
    mat = _scattering("Suspended flour",9.2,.57,scale=(.41,.29,.43),**light)
    def positions(f):
        drift = t*np.where(near,3.,15.)
        sx = -102+.125*(f-1)+np.where(rear,-18.3,14.35)
        x = sx+np.where(near,6.-14*t,-5.6-14*t)-b*drift*.24
        y = side*(8.33+np.where(near,2.23,0.))+drift+b*(1.7+drift*.37)
        height = np.where(near,.46,2.65)*np.sin(pi*t)*(.78+.22*np.sin(.3*x+.65*y-.17*f))
        z = terrain_height(x,y,seconds(f))+.09+(1-b*b)*height
        return np.stack((x,y,z),axis=-1)
    obj = _sheet(scene,"Powder behind four bogies",mat,_grid(8,rows,cols),edge,positions,
                 np.r_[np.arange(47,482,6),482],[(47,.6),(51,.98),(480,1.),(482,0.)])
    return obj


def _spray(scene,wave):
    """Ballistic point fields on subframe GN time. No baked shape-key ID jumps."""
    rng = np.random.default_rng(854 if wave else 953)
    n = 35500 if wave else 19300
    o = setup_mpm_pointcloud_layer(scene,n,"Scarp ejecta" if wave else "Loose sand and motes")
    o.data.attributes.remove(o.data.attributes["velocity"])
    o.visible_shadow = False
    if wave:
        sy = rng.normal(0.,21.,n)
        sx = rng.normal(0.,2.7,n)-2.6*np.sin(.14*sy)
        speed = rng.uniform(5.,13.,n)
        lifetime = rng.uniform(.44,1.15,n)
        height = 2.7*np.exp(-.5*(sy/29)**2)
        rad = rng.uniform(.011,.063,n)
    else:
        sy = rng.choice([-1.,1.],n)*(8.33+rng.choice([-2.43,2.43],n)+rng.normal(0,.28,n))
        sx = rng.choice([-18.3,14.35],n)+rng.uniform(-7,7,n)
        speed = rng.uniform(.35,2.4,n)
        lifetime = rng.uniform(.21,.68,n)
        height = rng.uniform(.04,.23,n)
        rad = rng.uniform(.0008,.006,n)
    for name,data in dict(sx=sx,sy=sy,bed=height,vz=speed,life=lifetime,seed=rng.random(n),
                          drift=rng.uniform(.25,6,n),radius_m=rad).items():
        _attr(o,name,data)
    g = Nodes(o.modifiers[0].node_group)
    pts = next(node for node in g.tree.nodes if node.bl_idname=="GeometryNodeMeshToPoints")
    f = g.node("GeometryNodeInputSceneTime").outputs["Frame"]
    t = g.mul(g.sub(f,1),1/FPS)
    life = g.named("life")
    u = g.op("FRACT",g.add(g.op("DIVIDE",t,life),g.named("seed")))
    age = g.mul(u,life)
    x = g.add(g.named("sx"),g.add(g.mul(20 if wave else 3,t),-480 if wave else -102))
    x = g.sub(x,g.mul(11 if wave else 4,age))
    y = g.add(g.named("sy"),g.mul(age,g.named("drift")))
    z = g.add(g.named("bed"),g.mul(age,g.sub(g.named("vz"),g.mul(4.905,age))))
    g.put(pts,"Position",g.vec(x,y,z))
    g.put(pts,"Radius",g.mul(g.named("radius_m"),g.ramp(u,0,.13),g.sub(1,g.ramp(u,.68,1))))
    _show(o,385 if wave else 49,480)
    return o


def _wave_plume(scene,light):
    rows,cols = 18,103
    k,b,y = np.meshgrid(np.arange(3),np.linspace(-1,1,rows),np.linspace(-64,64,cols),indexing="ij")
    edge = (1-b*b)**2*(1-smooth(28,64,abs(y)))
    def positions(f):
        x = (f-577)*20/24-2.6*np.sin(.14*y)-.8*np.sin(.62*y)+b*(6+3*k)-k*4
        dy = y+2.1*k+.74*np.sin(.32*x+.48*y)
        roll = .5+.32*np.sin(1.08*y-.22*f+k)+.18*np.sin(.56*x+.46*y)
        h = terrain_height(x,dy,seconds(f))+.35+edge*(.8+k+3.1*roll)
        return np.stack((x,dy,h),axis=-1)
    mat = _scattering("Turbulent wormsign",13,.69,scale=(.21,.19,.27),**light)
    return _sheet(scene,"Rolling wave front",mat,_grid(3,rows,cols),edge,positions,
                  np.arange(378,483,2),[(378,0),(385,.74),(397,1),(480,1),(482,0)])

def _collar(scene,mat,light):
    rows,cols = 41,480
    u,a = np.broadcast_arrays(np.linspace(0.,1.,rows)[:,None],tau*np.arange(cols)/cols)
    times = np.r_[np.arange(730,1006,4),1008]
    def mound(f):
        cy,cz = axis(f)
        active = smooth(730,744,f)*(1-smooth(976,1008,f))
        fold = np.sin(5*a)+.60*np.sin(11*a+.03*f)
        roll = .66*np.sin(9*a+.38*np.sin(5*a)-.09*f)+.34*np.cos(16*a+.14*f-4*u)
        r = 25.1+24*u+1.44*fold+1.09*roll*np.sin(pi*u)
        # Keep the opaque base behind the teeth. Its inner edge otherwise
        # crosses the far wall of the gullet on the downward view.
        r += (1-smooth(0,.32,u))*(3.15-1.44*fold)
        x,y = r*np.cos(a),cy+r*np.sin(a)
        sand = terrain_height(x,y,seconds(f))
        edge = 1-smooth(.33,.96,u)
        overhang = smooth(0,.27,u)
        # Thickest over the cut. Both ends tuck under opaque surfaces.
        lift = (-8.5*(1-overhang)+overhang*(4.6+1.23*fold+1.12*roll))*edge
        z = sand-1.55+active*lift-14*(1-active)
        return np.stack((x,y,z),axis=-1)
    skirt = _mesh(scene,"Collapsing sand mantle",mound(730),_grid(1,rows,cols,True),mat)
    skirt.visible_shadow = False
    _flow_keys(skirt,times,mound)
    _show(skirt,730,1008)
    objects = [skirt]
    for k in range(2):
        def billows(f):
            x,y,z = mound(f).transpose(2,0,1)
            curl = np.sin(8*a-.122*f+2*k+3*u)+.37*np.cos(15*a+.13*f-4*u)
            distance = (k-.5)*4+1.34*curl
            z += (4+5*k+1.53*curl)*np.sin(pi*u)+2.1
            return np.stack((x+distance*np.cos(a),y+distance*np.sin(a)+2*k,z),axis=-1)
        dust = _scattering(f"Boiling edge {k}",11+k*3,.76,scale=(.124,.107,.17),collar=True,**light)
        objects.append(_sheet(scene,f"Breach dust {k}",dust,_grid(1,rows,cols,True),
                              smooth(0,.31,u)*(1-smooth(.52,1,u)),billows,times,
                              [(730,0),(744,1),(988,1),(1008,0)]))
    return objects


def _throat(scene,light):
    # Irregular nested ellipsoids, each fading the far teeth twice per crossing.
    rows,cols = 24,97
    k,p,a = np.meshgrid(np.arange(4),np.linspace(-1.565,1.565,rows),
                         tau*np.arange(cols)/cols,indexing="ij")
    r = (23.6-1.1*k)*np.cos(p)*(1+.031*np.sin(7*a+2*p))
    x,y = r*np.cos(a),r*np.sin(a)
    z = 14*np.sin(p)-8.5-11*k+.6*np.cos(5*a)
    mat = _scattering("Amber suspended quartz",3.1,.31,scale=(.073,.054,.081),fog=True,**light)
    obj = _sheet(scene,"Throat light",mat,_grid(4,rows,cols,True),
                 (.67+.11*k)*(1-smooth(19,24,r)*.83),np.stack((x,y,z),axis=-1),
                 envelope=[(740,0),(745,1),(979,1),(1004,0)])
    _keys(obj,"location",[(f,(0,*axis(f))) for f in range(740,1006,2)])
    return obj


def _waterfalls(scene,light):
    rows,cols = 31,360
    k,u,a = np.meshgrid(np.arange(3),np.linspace(0,1,rows),tau*np.arange(cols)/cols,indexing="ij")
    weights = .57+.24*np.sin(9*a+3*k)+.21*np.sin(21*a+k+.31*np.cos(5*a))+.18*np.cos(45*a)
    edge = (.26+.74*smooth(.06,.99,weights))*(1-smooth(.64,1,u))
    # Feather the outer curtain at its source and spread the opacity falloff.
    edge = np.where(k==2,(.26+.74*smooth(.06,.99,weights))*smooth(0,.065,u)*
                    (1-smooth(.44,1,u)),edge)
    times = np.r_[np.arange(742,1010,4),1010]
    def positions(f):
        source = fall_source(a,f,k)
        x,y,z = source.transpose(3,0,1,2)
        # Uneven fingers stream downhill. Crown flows around the lip, then inwards.
        ripple = np.sin(38*a-.21*f+6*u)+.61*np.cos(53*a+8*u+.13*f)
        drop = np.choose(k,[17.,48.,54.])*(.47*u+u*u*.53)*(.88+.22*weights)
        shift = np.choose(k,[-4.,-6.,2.6])*np.sqrt(u)+.37*ripple*u
        shift += np.where(k==1,1.42*(1-smooth(0,.092,u)),0.)
        # Clear the expanded ring crests on the low-angle shot.
        shift += (k==2)*smooth(902,907,f)*smooth(0,.16,u)*.94
        return np.stack((x+shift*np.cos(a),y+shift*np.sin(a)+.96*u*u,
                         z-drop+.45*ripple*u),axis=-1)
    mat = _scattering("Glowing cataracts",14.6,.94,scale=(1.41,1.33,.095),fall=True,**light)
    return _sheet(scene,"360 degree sandfalls",mat,_grid(3,rows,cols,True),edge,positions,
                  times,[(742,.46),(748,1),(969,1),(994,.4),(1010,0)])


# North-facing sectors seen from the locked aftermath camera.
SLIDES = ((-2.60,1025,1073),(-1.72,1056,1111),(-.79,1092,1145))


def lip_radius(a):
    x,y = np.cos(a),np.sin(a)
    lo,hi = 48.,68.
    for _ in range(13):
        r = (lo+hi)*.5
        inside = _lip(r*x,r*y)[0]>0
        lo,hi = np.where(inside,r,lo),np.where(inside,hi,r)
    return (lo+hi)*.5


def trickle(a,u,w,lip):
    angle = a+.014*np.sin(9*u+a)+w*(.012+.039*u)
    r = lip-27*u
    x,y = r*np.cos(angle),r*np.sin(angle)
    return np.stack((x,y,terrain_height(x,y,seconds(1100))+.14+.23*(1-w*w)),axis=-1)


def _trickles(scene,light):
    result = []
    u,w = np.meshgrid(np.linspace(0,1,35),np.linspace(-1.,1.,11),indexing="ij")
    mat = _scattering("Settling wall",6.1,.78,scale=(.98,.88,.13),fall=True,**light)
    for i,(a,lo,hi) in enumerate(SLIDES):
        lip = lip_radius(a)
        def xyz(f):
            return trickle(a,u*(.08+.92*smooth(lo,hi-7,f)),w,lip)
        result.append(_sheet(scene,f"Slump {i+1}",mat,_grid(1,35,11),
                             (1-w*w)*(1-smooth(.73,1,u))*smooth(0,.11,u),
                             xyz,np.linspace(lo,hi,11),[(lo,0),(lo+5,1),(hi-9,.85),(hi,0)]))
    return result


def build_windblown_sand_veil_v3(scene, *, sun_azimuth=117., breach=True):
    """Call once after the erg. No Python callbacks or external volume dependency."""
    _budget(scene)
    light = dict(sun_azimuth=sun_azimuth)
    objects = _saltation(scene,light)
    objects += [_vehicle_plumes(scene,light),_spray(scene,False),_wave_plume(scene,light),_spray(scene,True)]
    objects += _trickles(scene,light)
    objects.append(_shoe_clods(scene))
    if breach:
        objects += build_worm_dust_collar_v3(scene,sun_azimuth=sun_azimuth)
    return objects


def build_worm_dust_collar_v3(scene, *, sun_azimuth=117.):
    """The film builder may also call this hook explicitly after the wind system."""
    existing = [o for o in scene.objects if o.get("breach_sand_v3")]
    if existing:
        return existing
    light = dict(sun_azimuth=sun_azimuth)
    objects = _collar(scene,scene.objects["Basin"].data.materials[0],light)
    objects += [_throat(scene,light),_waterfalls(scene,light)]
    for obj in objects:
        obj["breach_sand_v3"] = True
    return objects

def _shoe_clods(scene):
    """Cluster coarse, broken aggregates on the evaluated berm, including scan relief."""
    rng = np.random.default_rng(712)
    n = 3100
    x = rng.uniform(-105,-22,n)
    y = rng.choice([-1,1],n)*(8.33+rng.choice([-1,1],n)*rng.normal(2.99,.32,n))
    # Keep a denser shoulder immediately under the close camera.
    x[:1150] = rng.uniform(-85,-68,1150)
    y[:1150] = rng.normal(11.34,.35,1150)
    x = np.repeat(x,5)+rng.normal(0,.047,n*5)
    y = np.repeat(y,5)+rng.normal(0,.035,n*5)
    size = np.repeat(rng.uniform(.01,.041,n),5)*rng.uniform(.34,1.,n*5)
    # FL27 descends ahead of the compacted rut. Add a narrow loose shoulder
    # at its leading edge before the broad berm behind it has formed.
    count = 1350
    px = np.repeat(rng.uniform(-75.5,-67.5,count),7)+rng.normal(0,.029,count*7)
    py = np.repeat(rng.normal(11.04,.24,count),7)+rng.normal(0,.021,count*7)
    grit = np.repeat(rng.uniform(.004,.015,count),7)*rng.uniform(.26,1.,count*7)
    arrival = np.r_[1+8*(x+81),1+8*(px+78.65)+rng.normal(0,2.5,len(px))]
    x,y,size = np.r_[x,px],np.r_[y,py],np.r_[size,grit]
    obj = setup_mpm_pointcloud_layer(scene,len(x),"Broken berm clumps")
    obj.data.attributes.remove(obj.data.attributes["velocity"])
    _attr(obj,"drop_from",np.column_stack([x,y,np.full_like(x,18.)]))
    _attr(obj,"arrival",arrival)
    _attr(obj,"loose",np.r_[np.zeros(n*5),np.ones(count*7)])
    _attr(obj,"clod_size",size)
    g = Nodes(obj.modifiers[0].node_group)
    pts = next(node for node in g.tree.nodes if node.bl_idname=="GeometryNodeMeshToPoints")
    info = g.node("GeometryNodeObjectInfo",transform_space="RELATIVE")
    g.put(info,"Object",scene.objects["Basin"])
    ray = g.node("GeometryNodeRaycast",data_type="FLOAT")
    g.put(ray,"Target Geometry",info.outputs["Geometry"])
    g.put(ray,"Source Position",g.named("drop_from",True))
    g.put(ray,"Ray Direction",(0.,0.,-1.))
    g.put(ray,"Ray Length",60.)
    g.put(pts,"Position",ray.outputs["Hit Position"])
    frame = g.node("GeometryNodeInputSceneTime").outputs["Frame"]
    visible = g.ramp(g.sub(frame,g.named("arrival")),-2.,4.)
    visible = g.mul(visible,g.sub(1,g.mul(g.named("loose"),g.ramp(frame,109,115))))
    g.put(pts,"Radius",g.mul(g.named("clod_size"),visible,ray.outputs["Is Hit"]))
    _windows(obj,(49,480),(577,624),(1009,1152))
    return obj
