"""DF205 V3. Blender 4.3.2 -b --factory-startup -P src/build_df205_v3_kit.py
Optional after -- : --verify-only, --no-showcase, --showcase-only.
GLB pivots in metres, +X forward. One compact studio frame for all four props.
"""
import json
import sys
import os
import random
from math import sin, cos, pi, tau, atan2, sqrt, radians
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector, Euler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_s02_cinema_kit import OrganicBuilder, audit_glb, GLB_DIR, MANIFEST_PATH, contract

D, T, C, G, L, A = contract.V3_SPECS[0]["slots"]
P, F = "MI_WetDeckPaving", "MI_Foliage_Leaf"
BOARD = GLB_DIR.parent / "v3_vehicles_overlook_showcase.png"


def tube(b, path, radius, mat, sides=10):
    b.sweep_tube(list(map(Vector, path)), radius, mat, n_sides=sides)


def lathe(b, profile, mat, x=0, y=0, n=64):
    # Closed radial section, including the inside wall of annular parts.
    b.loft([[Vector((x+r*cos(a*tau/n), y+r*sin(a*tau/n), z))
             for a in range(n)] for r,z in profile], mat, cyclic_v=True, caps=False)


def band(b, x, y, z, r, w, h, mat, n=64):
    lathe(b, [(r-w,z-h/2),(r,z-h/2),(r,z+h/2),(r-w,z+h/2)],mat,x,y,n)


def shell(b, rows, mat, power=.57):
    """Superelliptic stations (X, half beam, keel Z, crown Z[, Y])."""
    def signed(a):
        return np.sign(a)*abs(a)**power if abs(a)>1e-7 else 0.
    rings=[]
    for x,w,low,high,*offset in rows:
        yc=offset[0] if offset else 0
        rings.append([Vector((x,yc+w*signed(cos(i*tau/32)),
                        (high+low+(high-low)*signed(sin(i*tau/32)))/2)) for i in range(32)])
    b.loft(rings,mat)


def spinner(b):
    # Split rear frame. No solid crosses the rotor apertures.
    shell(b,[(-2.9,.53,-.30,-.09),(-2.73,.79,-.40,.045),(-2.46,.84,-.42,.11),
             (-2.29,.72,-.29,.08)],D)
    shell(b,[(-2.44,.123,-.36,.09),(-1.9,.108,-.44,.06),(-1.33,.125,-.42,.13)],T)
    shell(b,[(-1.51,.65,-.32,.10),(-1.28,.80,-.49,.18),(-.45,.854,-.53,.12),
             (.9,.815,-.51,.105),(1.86,.738,-.41,.126),(2.58,.63,-.26,.045),
             (2.90,.39,-.10,-.018)], D)
    # Rising sill and laid-back canopy. An inner coaming keeps glass dark.
    shell(b,[(-1.39,.54,-.04,.18),(-1.1,.65,.0,.39),(-.54,.688,.04,.59),
             (.68,.65,.05,.55),(1.87,.52,.03,.13)],D)
    shell(b,[(-1.37,.57,.10,.235),(-1.08,.657,.10,.50),(-.52,.70,.08,.738),
             (.16,.687,.07,.79),(.71,.66,.07,.692),(1.52,.596,.06,.336),
             (1.98,.53,.05,.13)],G,.78)
    shell(b,[(-1.2,.283,.32,.464),(-.6,.435,.62,.739),(.12,.418,.735,.804),
             (.52,.335,.68,.757)],D)
    for s in (-1,1):
        y=s*.505
        x=-1.91
        lathe(b,[(.298,-.29),(.342,-.38),(.39,-.32),(.397,.041),(.37,.108),
                 (.323,.104),(.293,.038)],D,x,y)
        band(b,x,y,.100,.37,.044,.028,T)
        band(b,x,y,.031,.302,.010,.017,A)
        # Alternating swept blades, central gerotor and protective stays.
        for k in range(15):
            a=tau*k/15
            def point(r,da,z):
                return Vector((x+r*cos(a+da),y+r*sin(a+da),z))
            b.loft([[point(r,da+d,z) for d,z in ((-.12,-.156),(.08,-.14),(.09,-.109),(-.1,-.124))]
                    for r,da in ((.061,0),(.168,.11),(.292,.32))], T if k%3==0 else D)
        band(b,x,y,-.129,.085,.08,.195,T,32)
        band(b,x,y,-.024,.053,.05,.032,D,32)
        for k in range(3):
            a=k*tau/3
            tube(b,[(x,y,-.04),(x+.32*cos(a),y+.32*sin(a),-.013)],.011,D,8)
        for lo,hi in [(-2.56,-1.47),(-1.459,-.49),(-.48,.888),(.90,1.87),(1.88,2.65)]:
            def edge(t):
                return .835 - .078*max(t-.5,0)**1.39
            shell(b,[(t,.072,-.265+.035*(t+.3)**2,.133-.024*t,s*edge(t))
                     for t in (lo,(lo+hi)/2,hi)],T if lo<-.5 or lo>1.8 else D)
        tube(b,[(-2.6,.759*s,.068),(-1.44,.824*s,.198),(-.52,.677*s,.527),
                (.33,.65*s,.516),(1.79,.63*s,.153),(2.73,.51*s,.002)],.028,T)
        tube(b,[(-.33,.698*s,.11),(-.45,.614*s,.53),(-.47,.36*s,.741)],.023,D)
        for k in range(8):
            b.box((-1.23+.076*k,.866*s,-.026),(.034,.026,.123),D,(0,-.24,0))
        b.box((-2.41,s*.835,.064),(.24,.038,.044),L)
        b.box((2.53,.615*s,.028),(.266,.046,.038),A,(0,.075,-.12*s))
        tube(b,[(-1.235,s*.55,-.476),(-.9,s*.588,-.53),(1.23,s*.52,-.482),
                (2.2,s*.36,-.316)],.029,C)
        # Twin swept stabilisers over the exhaust.
        shell(b,[(-2.68,.022,.008,.412,s*.731),(-2.47,.047,.022,.349,s*.74),
                 (-2.17,.037,.062,.083,s*.786)],D)
    b.box((-2.899,0,-.203),(.029,1.00,.072),A)
    b.box((-2.915,0,-.20),(.012,.128,.081),D)
    b.box((2.89,0,-.057),(.02,.63,.023),L)


def shuttle(b):
    shell(b,[(-11,1.18,-.886,-.31),(-10.5,1.655,-1.12,-.1),
             (-8.8,1.804,-1.36,-.011),(6.8,1.8,-1.367,-.01),
             (9.15,1.62,-1.072,-.101),(10.69,1.01,-.592,-.068),
             (11,.643,-.344,-.145)],D,.45)
    # Glazed observation saloon, separate floor, ceiling and backlit service core.
    b.box((-1,0,-.014),(15.99,3.58,.235),P if P in b.slot_names else D)
    b.box((-1,0,1.35),(16.2,3.34,.09),L)
    shell(b,[(-10.54,1.06,1.08,1.24),(-8.5,1.736,1.27,1.61),
             (6.92,1.747,1.28,1.61),(8.89,1.32,.849,1.167)],T)
    shell(b,[(-10.91,1.18,-.40,.51),(-10.29,1.57,-.56,1.199),
             (-9.45,1.69,-.293,1.431),(-8.96,1.78,-.21,1.366)],D)
    shell(b,[(6.88,1.76,-.24,1.10),(7.49,1.645,-.209,1.202),
             (9.791,1.19,-.17,.299),(10.642,.901,-.17,.023)],D)
    shell(b,[(6.87,1.824,-.16,1.33),(7.632,1.691,-.16,1.417),
             (8.56,1.539,-.16,1.277),(9.83,1.28,-.15,.471),
             (10.79,.88,-.134,.027)],G,.59)
    for s in (-1,1):
        tube(b,[(7.296,0,1.422),(8.51,.123*s,1.297),(9.98,.217*s,.434),
                (10.755,.25*s,-.012)],.047,D)
        b.box((-1,1.793*s,.635),(15.98,.029,1.30),G)
        for i in range(13):
            x=-8.973+i*1.32
            b.box((x,1.79*s,.682),(.112,.18,1.397),D,(0,-.105,0))
            if i<12:
                # Aisle-side partition, seat backs, overhead racks and sill.
                b.box((x+.648,.242*s,.724),(1.222,.051,1.18),L)
                b.box((x+.286,1.2*s,.407),(.105,.689,.688),D,(0,-.13,0))
                b.box((x+.447,1.2*s,.298),(.443,.671,.104),T)
                b.box((x+.636,1.413*s,1.211),(1.25,.51,.082),T)
                b.box((x+.636,1.803*s,-.38),(1.30,.119,.615),T if i in (0,1,10,11) else D)
                if i in (2,9):
                    b.box((x+.65,1.85*s,.175),(.107,.115,2.03),T)
                    b.box((x+.65,1.917*s,1.224),(.94,.03,.064),A)
        for z in (.028,1.30):
            b.box((-1,1.823*s,z),(16.163,.106,.062),C)
        # Undercarriage longerons with trussed anti-roll hangers.
        tube(b,[(-10.4,.82*s,-.882),(-8.22,1.071*s,-1.683),
                (6.914,1.075*s,-1.683),(9.55,.813*s,-.85)],.115,T)
        for k in range(16):
            b.box((-8+k,1.058*s,-1.413),(.144,.152,.589),D,(0,.375*(-1)**k,0))
        tube(b,[(-10.83,1.24*s,-.47),(-8.61,1.824*s,-.782),(6.88,1.818*s,-.79),
                (9.27,1.604*s,-.565),(10.783,.91*s,-.324)],.066,T)
        tube(b,[(7.075,1.80*s,0),(8.54,1.58*s,-.035),(10.604,.951*s,-.12)],.058,A)
        for i in range(8):
            b.box((-10.26+.125*i,(1.615+i*.019)*s,.383),(.061,.075,.682),T,(0,-.38,0))
        for x in (-7.4,-3.,2.2,5.1):
            b.box((x,s*.74,1.617),(1.968,.625,.109),D)
            for i in range(9):
                b.box((x-.775+.19*i,s*.74,1.679),(.051,.517,.039),T)
    b.box((-10.991,0,-.455),(.065,2.295,.126),L)
    b.box((-10.997,0,-.73),(.062,2.03,.072),A)


def hub(b):
    rng=random.Random(205)
    # Fluted stone-metal spandrels sit in front of luminous multi-storey belts.
    def radius(z):
        return 11.95 + 1.85*cos(z*pi/55)**4
    def polar(a,r,z):
        return Vector((r*cos(a),r*sin(a),z))
    shell_z=[0,3,10,16,21,26,31,40,46,54,62,68,77,84,89,98,106,110]
    b.loft([[polar(i*tau/96,radius(z)-.72,z) for i in range(96)] for z in shell_z],D)
    for j in range(32):
        a=j*tau/32
        b.loft([[polar(a+.026*sin(z*.08)+da,radius(z)+r,z)
                 for da,r in ((-.076,-.94),(-.033,.17),(.029,.42),(.072,-.94))]
                for z in shell_z], T if j%4 else D)
        tube(b, [polar(a+.026*sin(z*.08)+.027,radius(z)+.428,z)
                 for z in shell_z],.068,C,8)
    for i,(z,rad) in enumerate([(23,21.9),(54,24.5),(87,20.4)]):
        # Undercut balconies, triple stepped soffits, glazed atrium and planter kerbs.
        lathe(b,[(11,z-6),(13,z-6),(15,z-3.1),(rad-2,z-1.3),
                 (rad,z-.46),(rad,z),(11,z)],T,n=96)
        band(b,0,0,z-.48,rad+.024,.121,.226,D,96)
        band(b,0,0,z-.292,rad+.041,.079,.078,L,96)
        band(b,0,0,z+.04,rad-.175,rad-14,.105,P,96)
        band(b,0,0,z+2.141,14.36,.175,4.12,L,96)
        band(b,0,0,z+2.137,15.30,.074,4.18,G,96)
        band(b,0,0,z+4.28,15.84,3.46,.27,T,96)
        band(b,0,0,z+.882,rad-.135,.062,1.651,G,96)
        band(b,0,0,z+1.71,rad-.096,.143,.10,C,96)
        for j in range(48):
            a=j*tau/48
            b.box(polar(a,15.3,z+2.159),(.42,.305,4.158),D,(0,0,a))
            b.box(polar(a,rad-.154,z+.87),(.146,.107,1.669),T,(0,0,a))
            tube(b,[polar(a,12.5,z-6.97),polar(a+.063,15.33,z-3.16),
                    polar(a+.133,rad-1.147,z-1.12)], [.29,.23,.09],D,8)
            if j%8 in (0,1):
                continue
            # Grouped tapered crowns in staggered perimeter gardens.
            for k in range(3):
                q=a+k*.046+rng.uniform(-.017,.017)
                root=polar(q,rad-rng.uniform(1.68,3.14),z+.044)
                h=rng.uniform(1.28,3.95)
                tube(b,[root,root+Vector((.09,.04,h*.71))],.103,D,6)
                b.loft([[root+polar(l*tau/8+.3*m, r*h*rng.uniform(.78,1.12),v*h)
                         for l in range(8)] for m,(r,v) in enumerate(
                             ((.17,.28),(.39,.49),(.32,.767),(.099,1)))],F)
        band(b,0,0,z+.26,rad-1.05,.228,.414,D,96)
    # Six tapered petal concourses with asymmetrical pitch and open rib fans below.
    for j,(z,length) in enumerate([(20,43),(29,36),(52,55),(60,46),(82,47),(93,40)]):
        a=.25+j*2.39996
        u=Vector((cos(a),sin(a),0))
        v=Vector((-sin(a),cos(a),0))
        def pt(t,w,d):
            width=7.96*(1-.709*t**1.63)
            height=z+8.22*(1-(1-t)**4)+1.8*t
            depth=.88+11.3*(1-t)**3.63
            return u*(10+length*t)+v*(w*width+6.1*t*t)+Vector((0,0,height+d*depth))
        ts=[i/24 for i in range(25)]
        b.loft([[pt(t,w,d) for w,d in ((-1,0),(-.904,-.46),(-.34,-.913),
               (0,-1),(.34,-.913),(.904,-.46),(1,0))] for t in ts],T)
        b.loft([[pt(t,w,0)+Vector((0,0,h)) for w,h in
               ((-.937,.01),(.937,.01),(.937,.16),(-.937,.16))] for t in ts],P)
        for s in (-1,1):
            tube(b,[pt(t,s,-.016) for t in ts],.091,L)
            tube(b,[pt(t,s*.31,-.93) for t in ts], [.37-.275*t for t in ts],D)
            tube(b,[pt(t,s*.90,0)+Vector((0,0,1.24)) for t in ts],.082,C)
            for k in range(1,17):
                t=k/17
                tube(b,[pt(t-.058,0,-1.041),pt(t-.022,.385*s,-.924),
                        pt(t+.012,.876*s,-.486),pt(t+.03,.986*s,-.10)],.116,D,8)
                tube(b,[pt(t,s*.90,0),pt(t,s*.90,0)+Vector((0,0,1.24))],.067,T,8)
    for r,h,mat in [(14.24,109.39,T),(11.71,109.60,L),(9.76,109.75,D)]:
        band(b,0,0,h,r,1.944,.541,mat,96)


def bridge(b):
    # Arc length 120 m. End sockets are at z=0. Transverse girder webs
    # vary with span while the glass stays normal to the local deck tangent.
    radius=134.
    half=60./radius
    def at(t,y,z):
        a=(2*t-1)*half
        return Vector(((radius-y)*sin(a)+radius*sin(half),
                       radius*cos(half)-(radius-y)*cos(a),z+2.3*sin(pi*t)**2))
    def sweep(ts,fn,mat):
        b.loft([[at(t,y,z) for y,z in fn(t)] for t in ts],mat)
    ts=[i/96 for i in range(97)]
    def keel(t):
        return 1.62+4.88*cos(pi*t)**8
    sweep(ts,lambda t:[(-4.26,-.24),(-3.84,-.72),(-1.41,-.84*keel(t)),(-.54,-keel(t)),
                        (.54,-keel(t)),(1.41,-.84*keel(t)),(3.84,-.72),(4.26,-.24)],T)
    for s in (-1,1):
        for y,z,r,mat in [(4.17,-.385,.084,L),(4.166,-.194,.115,D),
                          (3.918,1.38,.071,C),(3.918,.739,.032,C),
                          (3.936,.113,.097,T),(2.364,.031,.047,L)]:
            tube(b,[at(t,y*s,z) for t in ts],r,mat)
        tube(b,[at(t,s*.49,-keel(t)) for t in ts],.138,D)
        for i in range(40):
            a=(i+.012)/40
            e=(i+.988)/40
            sweep([a,(a+e)/2,e],lambda t:[(s*y,h) for y,h in
                     ((3.904,.119),(3.952,.119),(3.952,1.338),(3.904,1.338))],G)
            tube(b,[at(i/40,s*4.11,-.418),at(i/40,s*3.918,1.383)],.073,D)
            for h in (.304,1.118):
                b.box(at(i/40,s*3.915,h),(.241,.193,.123),C,(0,0,(i/20-1)*half))
            t=(i+.50)/40
            tube(b,[at(t-.01,0,-keel(t)-.067),at(t,s*1.403,-.84*keel(t)-.043),
                    at(t+.006,s*3.87,-.692),at(t+.011,s*4.22,-.31)],.108,D)
    for i in range(40):
        sweep([(i+.002)/40,(i+.5)/40,(i+.998)/40],lambda t:[
            (-4.135,-.267),(4.135,-.267),(4.135,0),(-4.135,0)],P)
    for y in (-1.7,-1.2,1.2,1.7):
        tube(b,[at(t,y,.021) for t in ts],.057,C)


def atlas(obj):
    """Split at signed dominant-axis changes. Pack disjoint chart boxes
    with a shared physical scale, preserving contiguous curved surfaces."""
    mesh=obj.data
    bm=bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=.00001)
    bmesh.ops.triangulate(bm,faces=list(bm.faces))
    bmesh.ops.dissolve_degenerate(bm,edges=list(bm.edges),dist=.000001)
    bmesh.ops.triangulate(bm,faces=list(bm.faces))
    bm.normal_update()
    layer=bm.loops.layers.uv.active
    axes={}
    for f in bm.faces:
        n=f.normal
        i=max(range(3),key=lambda i:abs(n[i]))
        axes[f]=(i,1 if n[i]>0 else -1)
    charts=[]
    bm.faces.index_update()
    for f in bm.faces:
        if f not in axes:
            continue
        key=axes.pop(f)
        i,sign=key
        stack=[f]
        island=[]
        while stack:
            face=stack.pop()
            for loop in face.loops:
                v=loop.vert.co
                island.append((loop,sign*v[(i+1)%3],v[(i+2)%3]))
            for edge in face.edges:
                for other in edge.link_faces:
                    if axes.get(other)==key:
                        axes.pop(other)
                        stack.append(other)
        u0=min(p[1] for p in island)
        v0=min(p[2] for p in island)
        w=max(p[1] for p in island)-u0
        h=max(p[2] for p in island)-v0
        charts.append((w,h,u0,v0,island))
    pad=max(obj.dimensions)*.00091
    span=max(max(max(r[:2]) for r in charts)+2*pad,
             sqrt(sum((w+pad)*(h+pad) for w,h,*_ in charts))*1.13)
    x=y=pad
    row=0.
    for w,h,u0,v0,island in sorted(charts,key=lambda r:-r[1]):
        if x+w+pad>span:
            y+=row+pad
            x,row=pad,0.
        for loop,u,v in island:
            loop[layer].uv=(u-u0+x,v-v0+y)
        x+=w+pad
        row=max(row,h)
    size=max(span,y+row+pad)
    for f in bm.faces:
        for loop in f.loops:
            loop[layer].uv/=size
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return len(charts)


BUILDERS=[(spinner,.005),(shuttle,.014),(hub,.037),(bridge,.011)]


def build(spec,fn,bevel):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    b=OrganicBuilder(spec["slots"])
    fn(b)
    obj=b.finish(spec["ue_mesh"],bevel_width=bevel,bevel_segments=2,bevel_angle=.69)
    bpy.context.view_layer.update()
    charts=atlas(obj)
    for m in obj.data.materials:
        bs=m.node_tree.nodes.get("Principled BSDF")
        if m.name==A:
            bs.inputs["Base Color"].default_value=(.015,.28,.46,1)
            bs.inputs["Emission Color"].default_value=(.073,.61,1,1)
            bs.inputs["Emission Strength"].default_value=4.1
        if m.name==G:
            bs.inputs["Base Color"].default_value=(.018,.079,.128,1)
            bs.inputs["Alpha"].default_value=.47 if fn==spinner else .28
    dst=GLB_DIR/spec["name"]
    tmp=dst.with_suffix(".tmp.glb")
    bpy.ops.export_scene.gltf(filepath=str(tmp),export_format="GLB",export_yup=True,
        export_apply=True,export_normals=True,export_texcoords=True,export_materials="EXPORT")
    audit_glb(tmp,spec["slots"])
    tmp.replace(dst)
    return charts


def export_kit(verify):
    manifest=json.loads(MANIFEST_PATH.read_text())
    for spec,(fn,bevel) in zip(contract.V3_SPECS,BUILDERS):
        path=GLB_DIR/spec["name"]
        charts=manifest["assets"][path.name]["uv_charts"] if verify else build(spec,fn,bevel)
        result=audit_glb(path,spec["slots"])
        result.update(ue_mesh=spec["ue_mesh"],uv_charts=charts,nanite_opaque=True)
        if verify:
            assert manifest["assets"][path.name]["sha256"]==result["sha256"]
        manifest["assets"][path.name]=result
        print("V3_OK",path.name,result["triangles"],result["dimensions_m"],charts,flush=True)
    manifest["asset_count"]=len(manifest["assets"])
    if not verify:
        tmp=MANIFEST_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(manifest,indent=2,ensure_ascii=False))
        tmp.replace(MANIFEST_PATH)


if __name__=="__main__" and "--showcase-only" not in sys.argv:
    export_kit("--verify-only" in sys.argv)


def showcase():
    """Single orthographic studio exposure. All four subjects are GLB reimports."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.render.engine="CYCLES"
    scene.cycles.samples=8
    scene.cycles.max_bounces=5
    scene.cycles.use_denoising=True
    scene.render.compositor_device="CPU"
    scene.render.resolution_x,scene.render.resolution_y=2120,1510
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG"
    scene.view_settings.view_transform="AgX"
    scene.view_settings.look="AgX - Medium High Contrast"
    scene.world=bpy.data.worlds.new("Studio")
    scene.world.color=(.31,.39,.52)
    bpy.ops.object.camera_add(location=(0,0,25))
    cam=scene.camera=bpy.context.object
    cam.data.type="ORTHO"
    cam.data.ortho_scale=21.2

    def ink(name,rgb):
        m=bpy.data.materials.new(name)
        m.use_nodes=True
        nt=m.node_tree
        e=nt.nodes.new("ShaderNodeEmission")
        e.inputs[0].default_value=(*rgb,1)
        nt.links.new(e.outputs[0],nt.nodes.get("Material Output").inputs[0])
        return m
    plate=ink("Blue slate",(.041,.065,.094))
    border=ink("Border",(.008,.016,.023))
    paper=ink("Paper",(1.86,2.05,2.26))
    cool=ink("Line",(.19,1.12,1.56))
    def rect(x,y,w,h,z,m):
        bpy.ops.mesh.primitive_plane_add(location=(x,y,z))
        obj=bpy.context.object
        obj.scale=(w/2,h/2,1)
        obj.data.materials.append(m)
    def label(x,y,title,size,m,right=False):
        bpy.ops.object.text_add(location=(x,y,10))
        text=bpy.context.object.data
        text.body=title
        text.align_x="RIGHT" if right else "LEFT"
        text.size=size
        text.space_character=1.08
        text.materials.append(m)
    rect(0,0,22,16,-11,border)
    label(-10.04,6.79,"DF205   /   CITY TRANSIT",.435,paper)
    label(10.04,6.81,"V3     +     ASSET STUDIES     01  –  04",.225,cool,True)
    angles=[(-54,0,-33),(-72,0,28),(-58,0,41),(-126,0,-31)]
    names=[("VTOL SPINNER","5.8 M"),("SKY SHUTTLE","22 M"),
           ("MEGATRUNK HUB","110 M"),("CURVED SKYBRIDGE","120 M")]
    for i,spec in enumerate(contract.V3_SPECS):
        x=-5.15+10.3*(i%2)
        y=3.065-6.855*(i//2)
        rect(x,y,10.12,6.68,-10,plate)
        rect(x-4.433,y-2.53,.68,.038,9,cool)
        label(x-4.78,y-2.996,f"0{i+1}    /    {names[i][0]}",.307,paper)
        label(x+4.78,y-2.99,names[i][1],.226,cool,True)
        bpy.ops.import_scene.gltf(filepath=str(GLB_DIR/spec["name"]))
        o=next(o for o in bpy.context.selected_objects if o.type=="MESH")
        rotation=Euler(tuple(map(radians,angles[i]))).to_matrix()
        coords=np.empty(3*len(o.data.vertices),dtype=np.float32)
        o.data.vertices.foreach_get("co",coords)
        points=coords.reshape((-1,3))@np.asarray(rotation).T
        extent=np.ptp(points,axis=0)
        scale=min(9.15/extent[0],5.34/extent[1])
        ctr=(points.max(axis=0)+points.min(axis=0))*.5
        o.matrix_world=Matrix.Translation(Vector((x,y+.36,0))-Vector(ctr)*scale) @ rotation.to_4x4() @ Matrix.Scale(scale,4)
    for pos,power,size,color in [
        ((-6,9,10),2900,8,(.88,.95,1)),((9,3,6),1700,6,(1,.81,.61)),
        ((1,-9,3),1200,5,(.57,.78,1)),((-7,7,-5),2600,6,(.74,.91,1))]:
        bpy.ops.object.light_add(type="AREA",location=pos)
        lamp=bpy.context.object
        lamp.rotation_euler=(-Vector(pos)).to_track_quat("-Z","Y").to_euler()
        lamp.data.energy=power
        lamp.data.size=size
        lamp.data.color=color
    tmp=BOARD.with_name(f".tmp_showcase_{os.getpid()}.png")
    scene.render.filepath=str(tmp)
    bpy.ops.render.render(write_still=True)
    assert tmp.stat().st_size>51200 and tmp.read_bytes()[:8]==bytes.fromhex("89504e470d0a1a0a")
    tmp.replace(BOARD)


if __name__=="__main__" and not {"--verify-only","--no-showcase"}.intersection(sys.argv):
    showcase()
