"""Replace the last 120 frames on the frozen V2 master. Run with director.cmd.
Stage base_1032.blend in temp/director once from the approved 202200458-byte
V2 file. Run this script from film_48s_v2 with -b --factory-startup -P.
"""
from pathlib import Path
from math import pi, exp, sin, cos, tau
from random import Random
import bpy as b
from mathutils import Vector as V, Euler
import json, sys, hashlib, os

root=Path.cwd()
assert root.as_posix().lower()=='e:/doomsday_work/film_48s_v2'
sys.path.insert(0,str(root))
sys.dont_write_bytecode=True
import climax_v2_fx as fx

base=root/'temp/director/base_1032.blend'
dest=root/'doomsday_48s_v2_packed.blend'
assert base.stat().st_size==202200458
b.ops.wm.open_mainfile(filepath=str(base))
b.context.preferences.filepaths.save_version=0
S=b.context.scene
D=b.data
key=fx._keys
span=(1033,1152)
rng=Random(619825)
u=rng.uniform
old='V2 | 06B Chain reaction'
new='V3 | Event horizon'
classes=sorted(c.name for c in D.collections if c.name.startswith('CLASS_0') and ' | ' not in c.name)
assert len(classes)==8,classes

def curves(owner):
    a=owner.animation_data
    return a.action.fcurves if a and a.action else []

def signature(scene,excluded):
    # Compare the complete original set of objects and every object key
    # through the outgoing shutter. Sample all edited channels at every frame.
    h=hashlib.sha256()
    summaries=[]
    def add(value):
        summaries.append((str(value)[:88],hashlib.sha256(repr(value).encode()).hexdigest()))
        h.update(repr(value).encode())
    for o in sorted(scene.objects,key=lambda ob:ob.name):
        if excluded in [c.name for c in o.users_collection]:
            fc=o.animation_data.action.fcurves.find('hide_render')
            assert fc.evaluate(1032.24)>0.5 and fc.keyframe_points[0].co.x>1032.24
            continue
        add((o.name,o.type,o.data.name if o.data else None))
        for fc in curves(o):
            add((fc.data_path,fc.array_index,[(tuple(k.co),k.interpolation)
                  for k in fc.keyframe_points if k.co.x<=1032.24]))
    for owner in (scene,scene.node_tree,scene.camera,scene.camera.data):
        for fc in curves(owner):
            add((fc.data_path,fc.array_index,[fc.evaluate(i) for i in range(1,1033)],fc.evaluate(1032.24)))
    return h.hexdigest(),summaries

before,pre=signature(S,old)
# Remove only the outgoing 6B stage, preserving the camera and planet guards.
stage=D.collections[old]
for o in list(stage.objects):
    data=o.data if o.type=='VOLUME' else None
    D.objects.remove(o,do_unlink=True)
    if data:D.volumes.remove(data)
D.collections.remove(stage)
assert len(D.volumes)==30
count=0
for o in S.objects:
    if o.name.startswith('Screen | '):
        fc=o.animation_data.action.fcurves.find('hide_render')
        for k in list(fc.keyframe_points)[::-1]:
            if k.co.x>1032.24:
                fc.keyframe_points.remove(k)
                count+=1
        fc.update()
        assert fc.evaluate(1033)==1.
assert count==225,count
group=fx._collection(S,new)
S['v3_volume_count']=60
S['v3_finale']='1033-1152'
# Animated pre-glare exposure, halation and lens streak. Keep all V2 keys to F1032.
for fc in curves(S.node_tree):
    node=S.node_tree.nodes[fc.data_path.split('"')[1]]
    channel=2 if node.type=='EXPOSURE' else (0 if node.location.x<0 else 1)
    for k in list(fc.keyframe_points)[::-1]:
        if k.co.x>1032:fc.keyframe_points.remove(k)
    for row in [(1033,.36,.46,-.31),(1034,.22,.31,-.27),(1047,.26,.43,-.24),(1063,.31,.53,-.08),
                (1075,.29,.41,.085),(1084,.31,.44,.15),(1092,.29,.41,.08),
                (1105,.22,.39,-.11),(1126,.11,.15,-.46),(1148,.038,.024,-.86),(1152,.032,.019,-.93)]:
        k=fc.keyframe_points.insert(row[0],row[channel+1])
        k.interpolation='LINEAR'
    fc.update()
for prop,val in [('volume_step_rate',13.),('volume_max_steps',10)]:
    fc=S.animation_data.action.fcurves.find('cycles.'+prop)
    fc.keyframe_points.insert(1033,val).interpolation='CONSTANT'
    fc.update()

# Coordinates at the peak camera plane. Parallax is driven by physical depth.
center=V((11.,27.,3.))
def point(x,depth,z):
    k=1+depth/227.
    return center+V((x*k+.026*depth,depth,z*k-.094*depth))
def sat(x):return max(0.,min(1.,x))
def cool(f):
    x=sat((f-1104)/43)
    return x*x*(3-2*x)
def glow(label,color,power,tail):
    m,socket=fx._glow(label,color,power)
    key(socket,'default_value',[(1033,power),(1055,power*1.34),(1090,power),
                                 (1106,power*.69),(1132,power*.14),(1152,tail)])
    return m
hot=glow('Arc cut',(1.,.176,.016),31.,.9)
amber=glow('Cinders',(1.,.068,.004),14.,1.6)
white=glow('Ejected plasma',(1.,.52,.17),48.,.48)
steel=fx._metals({'hot':hot})[0]

# 9 white-hot cores, 13 rolling orange bridges and 8 dark caps.
# Columns are projected x,z, depth, ignition frame, width, height, temperature.
cores=[(-61,-3,-14,1031,4.7,3.9,7650),(-47,8,-23,1041,4.,4.5,8900),
       (-32,-7,-19,1018,5.,5.,8200),(-17,4,-23,1037,5.7,5.,9400),
       (-2,0,-17,1048,5.8,4.9,8600),(14,-8,-23,1054,4.4,4.,8000),
       (29,6,-21,1028,5.3,5.1,9250),(45,-2,-18,1044,4.9,4.5,8400),
       (61,4,-23,1035,4.2,3.6,7600)]
fires=[(-64,2,14,1020,6.2,6.8,2620),(-53,-7,46,1039,7.6,6.,2910),
       (-43,4,9,1014,8.,7.5,2750),(-32,11,46,1030,7.5,7.1,2450),
       (-25,-3,15,1021,8.7,9.,3390),(-13,-12,48,1051,7.,6.8,2490),
       (-6,7,9,1034,9.2,8.,2930),(8,-2,43,1045,9.6,9.1,3550),
       (19,10,12,1056,7.8,6.6,2620),(26,-6,44,1024,8.2,8.,2830),
       (39,2,11,1036,8.6,8.,3270),(52,9,44,1051,7.8,7.,2510),
       (60,-4,12,1027,7.2,7.4,2760)]
caps=[(-62,12,-37,1010,5.6,5.2,0),(-44,-16,-44,1021,6.9,5.1,0),
      (-28,19,-41,1003,7.,5.2,0),(-12,-21,-46,1031,7.,5.2,0),
      (5,18,-39,1024,6.9,5.4,0),(23,-18,-40,1012,7.4,5.2,0),
      (43,20,-45,1030,6.7,4.9,0),(64,-11,-43,1017,5.8,5.1,0)]

def thermal(kind,kelvin,start,times,depth):
    # Primary-ray transfer through real VDB density. No lighting loops in
    # the volume stack. The keyed lamps below supply the spill on metal.
    m,t,out=fx._material('V3 | '+kind)
    def n(name,*args,**kw):return fx._node(t,'ShaderNode'+name,*args,**kw)
    def op(code,a,b):return n('Math',a,b,operation=code).outputs[0]
    def mul(a,b):return op('MULTIPLY',a,b)
    def sub(a,b):return op('SUBTRACT',a,b)
    def dist(p):return n('VectorMath',xyz,p,operation='DISTANCE').outputs['Value']
    def attr(name):return n('Attribute',attribute_name=name).outputs['Fac']
    xyz=n('TexCoord').outputs['Object']
    soot=kind=='soot'
    core=kind=='core'
    noise=n('TexNoise',xyz)
    noise.inputs['Scale'].default_value=1.18 if soot else 3.2
    noise.inputs['Detail'].default_value=3. if soot else 1.35
    turb=noise.outputs[0]
    taper=op('MINIMUM',1.,op('MAXIMUM',0.,sub(op('ADD',3.75,turb),dist((5.,5.,5.)))))
    gas=mul(attr('density'),taper)
    if soot:
        billows=op('MAXIMUM',.015,sub(mul(turb,6.8),2.97))
        gas=mul(op('ADD',gas,mul(taper,.017)),mul(billows,billows))
    extinction=mul(gas,1.)
    key(extinction.node.inputs[1],'default_value',
        [(f,((15.+11.*cool(f)) if soot else (.41 if core else 1.45)+1.95*cool(f))/depth)
         for f in times])
    absorb=n('VolumeAbsorption',(.003,.002,.001,1.),extinction)
    shader=absorb.outputs[0]
    if soot:
        # Low warm scatter in the billow ridges keeps detail in shadow.
        rim=mul(extinction,op('MAXIMUM',.002,sub(.066,mul(.091,turb))))
        scatter=n('Emission',(.83,.67,.58,1.),rim)
        shader=n('AddShader',shader,scatter.outputs[0]).outputs[0]
    else:
        # Broaden the radiant center of each cache across adjoining lobes.
        radius=op('ADD',.35 if core else .78,mul(turb,2.97))
        front=op('MAXIMUM',0.,sub(radius,dist((5.5,3.62,5.15))))
        source=mul(mul(gas,mul(front,front)),op('MAXIMUM',.01,sub(mul(turb,8.5),3.44)))
        energy=mul(op('ADD',source,mul(attr('flame'),taper)),1.)
        black=n('Blackbody',float(kelvin))
        power=[];heat=[]
        for f in times:
            age=f-start
            pulse=.68+1.28*exp(-age/10.)+.09*sin(age*.42)
            fade=cool(f)
            cascade=sat((f-1033)/43.)**1.4
            energy_scale=((8.+6.*cascade) if core else (5.8+18.*cascade))*pulse/depth
            power.append((f,energy_scale*(1-fade)+(1.47 if core else .63)*fade/depth))
            heat.append((f,kelvin*(1-fade)+(1380 if core else 1135)*fade))
        key(black.inputs[0],'default_value',heat)
        key(energy.node.inputs[1],'default_value',power)
        # Selective attenuation by hot dust around the emission sources.
        tint=(1.,.73,.45,1.) if core else (1.,.39,.10,1.)
        filtered=n('MixRGB',1.,black.outputs[0],tint,blend_type='MULTIPLY')
        light=n('Emission',filtered.outputs[0],energy)
        shader=n('AddShader',shader,light.outputs[0]).outputs[0]
    t.links.new(shader,out.inputs['Volume'])
    m.cycles.emission_sampling='NONE'
    return m

for kind,plans in [('core',cores),('fire',fires),('soot',caps)]:
    for i,(x,z,y,start,w,h,temp) in enumerate(plans):
        name=f'V3 {kind} {i:02d}'
        v=D.volumes.new(name)
        v.filepath=fx.VDB_PATH
        v.is_sequence=True
        v.frame_start=1
        v.frame_duration=1152
        v.velocity_scale=0
        first=max(start,1033)
        times=sorted(set([*range(first,1153,4),1152,1104,1147]))
        offsets=[(1,fx._cache(first-start)-1)]+[(f,fx._cache(f-start)-f) for f in times]
        key(v,'frame_offset',offsets)
        o=fx._obj(group,name,v,(first,1152))
        o.visible_shadow=o.visible_diffuse=o.visible_glossy=False
        o.visible_transmission=o.visible_volume_scatter=False
        o.cycles.use_motion_blur=False
        angle=u(-1.5,1.5)
        o.rotation_euler=(0.,angle,0.)
        rot=o.rotation_euler.to_matrix()
        depth=(1.32 if kind=='core' else 2.1 if kind=='fire' else 1.8)
        v.materials.append(thermal(kind,temp,start,times,depth))
        locs=[];scales=[]
        drift=u(-.046,.046)
        for f in times:
            age=f-start
            growth=.16+.85*(1-exp(-age/10.))
            k=1+y/227.
            # Advance an ignition wave over the deck. Individual flashes
            # precede the expanding bridge of flame, which closes by F1065.
            delay=3.5*sin(x*.109+i*.21)
            stage=sat((f-1036-delay)/26.)
            expansion=.56+.44*stage*stage*(3.-2.*stage)
            size=growth*k*(expansion if kind!='soot' else .54+.46*expansion)
            # Soot spreads through gaps while the core contracts to embers.
            fade=cool(f)
            ash=kind=='soot'
            radial=((.85+.55*fade) if ash else 1-.13*fade)
            scale=V((w*size*radial,depth*growth,h*size*radial))
            pivot=V((5.5,3.62,5.15)) if not ash else V((5.,4.7,5.))
            at=point(x+drift*(f-1082),y,z*(1.14-.42*fade if ash else 1.)+.022*(f-1082))
            locs.append((f,at-rot@(scale*pivot)))
            scales.append((f,scale))
        key(o,'location',locs)
        key(o,'scale',scales)

# Warm spill from each detonation travels across the ranks. The flash lamps
# only illuminate solid fragments. They never increase the VDB step count.
for i,(x,z,y,start,w,h,temp) in enumerate(cores):
    f0=max(start,1033)
    p=point(x,-28 if i%2 else -8,z)
    fx._light(group,'V3 blast',p,(f0,1152),7.5,
              [(f,energy) for f,energy in [(f0,580000),(f0+3,920000),(f0+12,340000),
                                            (1083,610000),(1104,321000),(1126,32000),(1152,430)]])
for x in (-69.,-20.,23.,69.):
    fx._light(group,'V3 bounce',point(x,-52,-15),span,19.,
              [(1033,192000),(1045,451000),(1086,521000),(1107,196000),(1147,1500)],
              point(x*.8,-20,5))

# Origin of a bisected mesh is its broken face. Preserve the source on
# reusable V2 datablocks. Cache each cut separately for instancing.
cuts={}
for c in range(8):
    for sign in (-1,1):
        cuts[c,sign]=fx._section(D.collections[classes[c]],sign,
                               f'V3 torn {c+1} / {sign}',0.)
# Projected hinge positions, depth, class index, break sign, pitch & size.
heroes=[(-71,-17,-67,0,-1,-.35,1.03),(-45,-10,-82,0,-1,.38,1.29),
        (-39,5,-59,5,-1,.16,1.06),(-16,10,-65,6,-1,.49,1.22),
        (-5,-1,-81,3,-1,-.32,.77),(6,-9,-78,0,1,.43,1.23),
        (26,3,-64,1,1,-.63,1.24),(39,-16,-67,2,-1,.72,.82),
        (52,1,-57,7,1,-.16,.87),(68,14,-69,5,1,-.65,.87)]
wrecks=[]
for i in range(50):
    if i<len(heroes):
        x,z,y,c,sign,pitch,size=heroes[i]
    else:
        for j in range(80):
            x=u(-85,85)
            z=u(-32,32)
            if all((x-a)**2+(z-bb)**2>110 for a,bb,*_ in wrecks):break
        y=u(-58,-28) if i<36 else u(-13,49)
        size=u(.4,.88)
        sign=rng.choice((-1,1))
        c=i%8
        pitch=u(-2.9,2.9)
    if i>=36:
        source=D.collections[fx.WRECKS[i%2]]
        # Library half A points along +X, B along -X.
        sign=1 if i%2==0 else -1
        seam=-sign*5.4
    else:
        source=cuts[c,sign]
        seam=0.
    o=fx._instance(group,'Blast wreck',source,span)
    size*=.74 if i<len(heroes) else .64
    o.scale=(size,)*3
    pos=point(x,y,z)
    hit=rng.randint(1033,1054)
    velocity=V((x*.0016+u(-.11,.11),u(-.24,-.026),z*.0029+u(-.098,.098)))
    rotation=V((u(-1.9,1.9),pitch,u(-.58,.58)))
    if i==5:rotation=V((.71,.45,.81))
    spin=V([u(-.028,.028) for _ in range(3)])
    def flight(f):
        # Smooth acceleration during the first pressure impulse, then coast.
        t=max(f-hit,0)
        return t-10*(1-exp(-t/10))+.11*(f-hit)
    def at(f):return pos+velocity*(flight(f)-flight(1082))
    times=[1033,1041,1049,1057,1065,1082,1152]
    key(o,'location',[(f,at(f)) for f in times])
    key(o,'rotation_euler',[(f,rotation+spin*(flight(f)-flight(1082))) for f in times])
    wrecks.append((x,z,pos,velocity,hit))
    # Ragged, glowing open spars with heat fading into the graveyard.
    for j in range(12):
        yy,zz=u(-1.58,1.58),u(-1.08,1.08)
        p=V((seam+.19*yy-.16*zz,yy,zz))
        q=p+V((-sign*u(.15,1.68),u(-.41,.41),u(-.44,.44)))
        mat=rng.choice([steel,steel,hot,amber,amber])
        rib=fx._curve(group,'Reactor rib',span,mat,[p.lerp(q,-.42),p,q],u(.028,.132),[1.,.87,.32])
        rib.parent=o
        if j%4==0:
            melt=fx._curve(group,'Breach vents',span,white if j==4 else hot,
                           [p,q.lerp(p,.7),q],u(.04,.096),[.6,1.,.036])
            melt.parent=o
    lamp=fx._light(group,'Rupture',V((seam-sign*.9,-.7,.15)),span,1.,
                   [(1033,1100),(hit+1,8500),(hit+6,2200),(1082,740),(1105,480),(1148,9),(1152,3)])
    lamp.parent=o

meshes=[fx._plate('Spall fragment',steel,amber),fx._plate('Severed girder',steel,hot,True)]
for i in range(864):
    x,z,pos,vel,hit=wrecks[i%50]
    born=1033 if i<210 else rng.randint(1033,1119)
    age0=rng.randint(1,28) if born==1033 else 0
    birth=pos+vel*(born-1082)+V((u(-2,2),u(-1,1),u(-1.7,1.7)))
    if i>=336 and i%2:birth.y-=36.
    angle=u(0,tau)
    speed=u(.17,.86)
    v=V((cos(angle)*speed,u(-.63,.13),sin(angle)*speed*.8))+vel
    if i<336:
        beam=i%3==0
        o=fx._obj(group,'Snapped girder' if beam else 'Ejected plate',meshes[int(beam)],(born,1152))
        radius=u(.20,.83)
        o.scale=(radius*u(1.7,4.6) if beam else radius,radius,radius)
        rot=V([u(-pi,pi) for _ in range(3)])
        turn=V([u(-.25,.25) for _ in range(3)])
        key(o,'rotation_euler',[(born,rot),(1152,rot+turn*(1152-born))])
    else:
        age=rng.randint(23,63)
        o=fx._curve(group,'Searing ejecta',(born,min(1152,born+age)),
                    rng.choice([hot,amber,white]),[V(),-v*.21,-v*u(.4,2.4)],
                    u(.046,.128),[.6,1.,.021])
        key(o,'scale',[(born,(1.,)*3),(born+age,(.035,)*3)])
    key(o,'location',[(born,birth+v*age0),(1152,birth+v*(1152-born+age0))])

assert all(i.packed_file for i in D.images if i.source=='FILE')
S.frame_set(96)
# V2 is already packed. Keep the external sequences relative to the destination.
candidate=root/'v3_candidate.blend'
b.ops.wm.save_as_mainfile(filepath=str(candidate),relative_remap=False)
b.ops.wm.open_mainfile(filepath=str(candidate))
S=b.context.scene
D=b.data
after,post=signature(S,new)
if before!=after:print("DIFFERENCE",len(pre),len(post),[(a,c) for a,c in zip(pre,post) if a!=c][:3],flush=True)
assert before==after,(before,after)
assert not D.libraries and len(D.volumes)==60
assert all(i.packed_file for i in D.images if i.source=='FILE')
indices=[]
for v in D.volumes:
    assert v.filepath.replace(chr(92),'/')==fx.VDB_PATH
    assert v.frame_start==1
    fc=v.animation_data.action.fcurves.find('frame_offset')
    indices.extend(f+round(fc.evaluate(f)) for f in range(1033,1153))
assert 1<=min(indices)<=max(indices)<=40
views={}
for f in (1032,1033,1048,1082,1148,1152):
    S.frame_set(f)
    visible=[o for o in S.objects if not o.hide_render]
    assert not any(o.name.startswith(('Screen | ','CNS-0')) for o in visible)
    views[f]=dict(wrecks=sum(o.name.startswith('Blast wreck') for o in visible),
                  volumes=sum(o.type=='VOLUME' for o in visible))
    assert views[f]['wrecks']==(0 if f==1032 else 50)
cam=S.camera
for f in (1032,1033):
    S.frame_set(f)
    loc=cam.location.copy()
    lens=cam.data.lens
    for sub in (f-.24,f+.24):
        S.frame_set(int(sub),subframe=sub-int(sub))
        assert (cam.location-loc).length<.3 and cam.data.lens==lens
audit=dict(bytes=candidate.stat().st_size,packed_images=sum(bool(i.packed_file) for i in D.images),
           libraries=len(D.libraries),volumes=len(D.volumes),cache_samples=len(indices),
           cache_indices=[min(indices),max(indices)],prior_animation_sha256=after,views=views,
           prior_escorts_removed=count,cores=len(cores),fire=len(fires),soot=len(caps),
           debris=864,plates=224,girders=112,sparks=528)
print('V3_AUDIT',json.dumps(audit),flush=True)
