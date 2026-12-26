"""Black Meridian. Build with Blender 4.3.2 on the E: render volume.
The insert unit uses a macro scale to resolve the pierce and mirror reflections.
The review and egress use a shared wide unit in an eight-class escort screen.
"""
import bpy as b, math, sys, os, random, numpy as np
from mathutils import Vector as V, Matrix as M, Euler
from math import pi,sin,cos,tau,radians as rad
root='E:/doomsday_work/'
assert os.name=='nt' and os.getcwd().lower().startswith('e:')
sys.path.insert(0,root)
import mod_droplet as mercury
b.ops.wm.read_factory_settings(use_empty=True)
b.context.preferences.filepaths.save_version=0
S=b.context.scene
D=b.data
R=random.Random(713)
u=R.uniform
pick=R.choice
X,Y,Z=V((1,0,0)),V((0,1,0)),V((0,0,1))
S.render.engine='CYCLES'
S.render.resolution_x=1920
S.render.resolution_y=804
S.render.resolution_percentage=100
S.render.fps=24
S.frame_start=1
S.frame_end=1152
work=root+'film_48s_v2/'
sys.dont_write_bytecode=True
sys.path.insert(0,work)
import climax_v2_fx as fx
import json
S.render.filepath='//frames/'
S.render.image_settings.color_depth='8'
S.render.use_motion_blur=True
S.render.use_persistent_data=True
S.render.image_settings.file_format='PNG'
S.render.image_settings.color_mode='RGB'
S.render.image_settings.compression=12
S.view_settings.view_transform='AgX'
S.view_settings.look='AgX - Punchy'
C=S.cycles
C.device='GPU'
C.samples=96
C.use_adaptive_sampling=False
C.max_bounces=4
C.diffuse_bounces=1
C.glossy_bounces=3
C.volume_bounces=0
C.volume_step_rate=3.85
C.use_denoising=True
C.denoiser='OPENIMAGEDENOISE'
C.use_animated_seed=True
C.sample_clamp_indirect=12
def obj(name,data,loc=(0,0,0),col=None):
    o=D.objects.new(name,data)
    (col or S.collection).objects.link(o)
    o.location=loc
    return o
def key(o,p,frames):
    for f,x in frames:
        setattr(o,p,x)
        o.keyframe_insert(p,frame=f)
def size(o,pts):
    key(o,'scale',[(f,(v,)*3) for f,v in pts])
def visible(o,a,z=769):
    key(o,'hide_render',[(a-1,True),(a,False),(z,True)])
def node(t,k,**attrs):
    n=t.nodes.new(k)
    for p,x in attrs.items():setattr(n,p,x)
    return n
def wire(t,n,i,x):
    if isinstance(x,b.types.NodeSocket): t.links.new(x,n.inputs[i])
    else:n.inputs[i].default_value=x
def sh(t,k,*args,out=0,**attrs):
    n=node(t,'ShaderNode'+k,**attrs)
    for i,x in enumerate(args):
        if x is not None:wire(t,n,i,x)
    return n.outputs[out]
def calc(t,op,a,c):return sh(t,'Math',a,c,operation=op)
def mix(t,op,a,c,f=1.):return sh(t,'MixRGB',f,a,c,blend_type=op)
def ramp(t,v,p,q):
    n=sh(t,'ValToRGB',v)
    for e,(x,c) in zip(n.node.color_ramp.elements,[p,q]):
        e.position=x
        e.color=(*c,1)
    return n
def mat(name,col=(.14,.17,.2),metal=.64,rough=.42):
    m=D.materials.new(name)
    m.use_nodes=True
    t=m.node_tree
    p=t.nodes.get('Principled BSDF') or node(t,'ShaderNodeBsdfPrincipled')
    for i,x in [('Base Color',(*col,1)),('Metallic',metal),('Roughness',rough)]:wire(t,p,i,x)
    return m,t,p
def emit(name,c,w):
    m,t,p=mat(name)
    out=t.nodes.get('Material Output')
    wire(t,out,0,sh(t,'Emission',(*c,1),w))
    m.cycles.emission_sampling='NONE'
    return m
def mesh(name,v,f,ms,idx=None):
    m=D.meshes.new(name)
    m.from_pydata(v,[],f)
    for a in ms:m.materials.append(a)
    if idx is not None:m.polygons.foreach_set('material_index',idx)
    m.update()
    return m
def lamp(name,loc,w,c,r,kind='POINT'):
    l=D.lights.new(name,kind)
    l.color=c
    l.energy=w
    o=obj(name,l,loc)
    if kind=='SUN':
        l.angle=rad(r)
        o.rotation_euler=V(loc).to_track_quat('Z','Y').to_euler()
    else:l.shadow_soft_size=r
    return o
light=V((.85,.26,.63)).normalized()
lamp('Sol / collimated',light,8.3,(.88,.943,1),.5,'SUN')
bounce=lamp('Jovian albedo',(-.38,-1,.2),1.65,(1,.87,.76),68,'SUN')
bounce.visible_glossy=False
S.world=D.worlds.new('Aquila')
S.world.use_nodes=True
t=S.world.node_tree
v=sh(t,'TexCoord',out='Generated')
st=sh(t,'TexVoronoi',v)
st.node.inputs['Scale'].default_value=137
dust=sh(t,'TexNoise',v)
dust.node.inputs['Scale'].default_value=8
dust.node.inputs['Detail'].default_value=10
gal=ramp(t,dust,(.39,(.002,.003,.005)),(.68,(.031,.045,.063)))
stars=ramp(t,st,(.008,(4,4.2,5)),(.052,(0,0,0)))
sun=sh(t,'VectorMath',v,tuple(-light),operation='DOT_PRODUCT',out='Value')
glint=ramp(t,sun,(.998,(0,0,0)),(1,(25,28,31)))
sky=mix(t,'ADD',mix(t,'ADD',gal,stars),glint)
elev=sh(t,'SeparateXYZ',v,out='Z')
horizon=calc(t,'ABSOLUTE',calc(t,'ADD',elev,.12),0)
env=ramp(t,horizon,(0,(.5,.62,.78)),(.41,(.002,.004,.009)))
reflect=sh(t,'TexEnvironment',v,image=D.images.load(root+'assets/textures/jupiter_nasa_map.jpg',check_existing=True))
skyenv=mix(t,'MULTIPLY',env,reflect,.78)
skyenv=mix(t,'ADD',skyenv,ramp(t,elev,(0,(0,0,0)),(.78,(.083,.125,.19))))
sky=mix(t,'ADD',sky,skyenv,sh(t,'LightPath',out='Is Glossy Ray'))
wire(t,t.nodes.get('Background'),0,sky)
S.world.cycles.sampling_method='NONE'
def tex(t,name,coord,box=False,color=True):
    im=D.images.load(root+'assets/textures/'+name+'.jpg',check_existing=True)
    if not color:im.colorspace_settings.name='Non-Color'
    return sh(t,'TexImage',coord,image=im,projection='BOX' if box else 'FLAT',projection_blend=.22)
b.ops.mesh.primitive_uv_sphere_add(segments=256,ring_count=144,radius=145,location=(171,690,32))
j=b.context.object
j.name='Jupiter | perijove'
j.rotation_euler=(.05,-.19,1.25)
b.ops.object.shade_smooth()
jm,t,p=mat('Storm belts',metal=0,rough=.9)
j.data.materials.append(jm)
j.visible_shadow=False
a=tex(t,'jupiter_nasa_map',sh(t,'TexCoord',out='UV'))
n=sh(t,'TexNoise',sh(t,'TexCoord',out='Generated'))
n.node.inputs['Scale'].default_value=385
n.node.inputs['Detail'].default_value=5
a=mix(t,'MULTIPLY',a,n,.74)
a=mix(t,'MIX',a,sh(t,'RGBToBW',a),.4)
wire(t,p,0,a)
edge=sh(t,'LayerWeight',.25,out='Facing')
rim=ramp(t,edge,(.48,(0,0,0)),(1,(.29,.46,.65)))
wire(t,p,'Emission Color',mix(t,'ADD',rim,a,.056))
wire(t,p,'Emission Strength',1.)
def armor(name,hue):
    m,t,p=mat('Ablative / '+name)
    co=sh(t,'TexCoord',out='Object')
    v=sh(t,'VectorMath',co,(.52,.52,.52),operation='MULTIPLY')
    def plate(tag):return tex(t,name+'_'+tag+'_2k',v,True,tag=='diff')
    pat=sh(t,'TexNoise',co)
    pat.node.inputs['Detail'].default_value=8
    pat.node.inputs['Scale'].default_value=2.
    grime=ramp(t,pat,(.39,(.1,.08,.07)),(.63,(1,1,1)))
    a=mix(t,'MULTIPLY',plate('diff'),(*hue,1))
    rust=tex(t,'rusty_metal_02_diff_2k',v,True)
    a=mix(t,'MIX',a,rust,calc(t,'MULTIPLY',calc(t,'POWER',pat,5),.74))
    ao=sh(t,'AmbientOcclusion',None,.19,out='AO',samples=2,only_local=True)
    base=mix(t,'MULTIPLY',mix(t,'MULTIPLY',a,grime,.61),ao,.79)
    lum=sh(t,'RGBToBW',base)
    wire(t,p,0,mix(t,'MULTIPLY',mix(t,'MIX',base,lum,.77),(1.28,1.35,1.46,1)))
    wire(t,p,'Roughness',calc(t,'MULTIPLY',plate('rough'),.82))
    wire(t,p,'Normal',sh(t,'Bump',.38,.018,plate('nor')))
    return m
steel=armor('metal_plate_02',(.95,1,1.03))
navy=armor('blue_metal_plate',(.89,.84,.78))
grate=armor('metal_grate_rusty',(.37,.39,.41))
char=armor('rusty_metal_02',(.23,.24,.25))
gold=mat('MLI',(.75,.39,.075),.88,.25)[0]
graphite=mat('Anodised',(.044,.051,.066),.79,.33)[0]
pipe=mat('Tungsten',(.26,.25,.23),.78,.31)[0]
lampwhite=emit('Deck',(.87,.94,1),4)
amber=emit('Warning',(1,.28,.035),5)

# Recover the authored Gateway local geometry and UVs before discarding import transforms.
b.ops.import_scene.gltf(filepath=root+'assets/kitbash/Gateway_Core.glb')
imported=list(b.context.selected_objects)
kits={}
for k in ['I-Hab','ERMXL_LoRes','I-Hab Radiator','NDS port active','Big Arm_4','Maxar_PPE.001','Maxar_PPE Array','NG_HALO.001']:
    g=D.objects[k]
    m=g.data.copy()
    scale=g.matrix_world.to_scale()
    m.transform(M.Translation(-sum((V(p) for p in g.bound_box),V())/8))
    m.transform(M.Diagonal((*scale,1)))
    print(k,tuple(scale),flush=True)
    kits[k]=m
    for h in m.materials:
        if h and h.use_nodes:
            p=next((n for n in h.node_tree.nodes if n.type=='BSDF_PRINCIPLED'),None)
            if p and not p.inputs['Base Color'].is_linked:p.inputs[0].default_value=(.15,.16,.17,1)
for g in imported:b.data.objects.remove(g,do_unlink=True)
materials=[steel,navy,grate,char,graphite,pipe,lampwhite,amber,gold]
class Batch:
    def __init__(self):self.v=[];self.f=[];self.i=[]
    def shell(self,a,c,material):
        n=len(a)
        j=len(self.v)
        self.v.extend(a+c)
        self.f.extend([list(range(j+n-1,j-1,-1)),list(range(j+n,j+2*n))])
        for k in range(n):
            q=j+(k+1)%n
            self.f.append([j+k,q,q+n,j+k+n])
        self.i.extend([materials.index(material)]*(n+2))
    def box(self,mid,x,y,z,ma):
        ring=[mid+s*y*.5+r*z*.5 for s,r in [(-1,-1),(1,-1),(1,1),(-1,1)]]
        self.shell([p-x*.5 for p in ring],[p+x*.5 for p in ring],ma)
    def cyl(self,base,L,r,ma,n=10):
        ring=[base+r*(Y*cos(k*tau/n)+Z*sin(k*tau/n)) for k in range(n)]
        self.shell(ring,[p+X*L for p in ring],ma)
    def finish(self,name,col,bev=0):
        o=obj(name,mesh(name,self.v,self.f,materials,self.i),col=col)
        if bev:
            md=o.modifiers.new('Machined edges','BEVEL')
            md.width=bev
            md.segments=2
            md.harden_normals=True
            md.use_clamp_overlap=False
        return o
def vessel(full):
    col=D.collections.new('CNS arsenal' if full else 'Escort')
    shell=Batch()
    detail=Batch()
    def kit(k,p,scale,rot=(0,0,0)):
        o=obj(k,kits[k],p,col)
        o.scale=(scale,)*3
        o.rotation_euler=rot
    section=[(1,.42),(.65,.83),(-.65,.83),(-1,.42),(-1,-.42),(-.65,-.83),(.65,-.83),(1,-.42)]
    sections=[(0,1.25,1.42,1.97),(1.28,3.9,1.97,2.12),(4,7,2.1,2.19),(7.13,9.7,2.2,2.3),(9.9,11,2.06,1.8),(11.2,14.4,1.72,1.8),(14.56,17,2.05,2.52),(17.1,21.6,2.52,2.46),(21.8,24.6,2.28,2.34),(24.69,27,2.36,2.12)]
    def ring(x,r):return [V((x,y*r,z*r)) for y,z in section]
    for idx,(a,c,r,q) in enumerate(sections):
        shell.shell(ring(a-.09,r*.91),ring(c+.1,q*.91),graphite)
        shell.shell(ring(a,r*.95),ring(c,q*.95),pick([grate,char,navy]))
        for side in range(8):
            j=(side+1)%8
            def edge(x,k):
                return V((x,*(section[k][i]*(r+(q-r)*(x-a)/(c-a)) for i in range(2))))
            A,B=edge(a,side),edge(a,j)
            y=(B-A).normalized()
            x=(edge(c,side)-A).normalized()
            y=-y
            z=x.cross(y).normalized()
            def pt(f,g):
                xx=a+(c-a)*f
                return edge(xx,side).lerp(edge(xx,j),g)
            count=pick([2,3,3,4]) if full else 2
            for l in range(count):
                h=(l+.5)/count
                if l==0 and side in (3,7,1) and idx in (2,4,7,8):continue
                w=(B-A).length/count
                L=(c-a)*u(.9,.996)
                p=pt(.5,h)
                m=pick([steel,steel,navy,navy,steel,char])
                shell.box(p,x*L,y*w*.96,z*u(.11,.21),m)
                if full or R.random()<.36:
                    for k in range(R.randint(2,7)):
                        base=pt(u(.12,.88),h+u(-.35,.35)/count)+z*.106
                        detail.box(base,x*L*u(.04,.29),y*w*u(.14,.56),z*u(.018,.063),pick([m,m,m,graphite,grate,pipe]))
                if side in [1,3,7,5] and R.random()<.38:
                    for k in range(R.randint(2,6)):
                        if R.random()<.78: detail.box(p+x*(k*.052-.1)+z*.126,x*.024,y*.007,z*.007,pick([lampwhite,lampwhite,amber]))
            for l in range(2 if full else 1):
                f=u(.02,.98)
                shell.box(pt(f,.5)+z*.09,x*u(.014,.051),y*(B-A).length*.96,z*.065,pick([graphite,pipe,navy]))
            if idx in (2,4,6,8) or side in (1,3,7):
                W=u(.07,.21)
                for l in range(4):
                    detail.box(pt(.5,.018)+z*(.12+.019*l)+y*(.031*l),x*(c-a+.06),y*W*.19,z*.038,pick([graphite,pipe]))
    for s in (-1,1):
        for i in range(5):
            detail.cyl(V((7,s*(1.95+i*.085),.33)),10,.052,pipe)
            detail.cyl(V((9.6,s*(1.95+i*.085),.33)),1.4,.074,graphite)
        for a in (1.4,8.2,16,22.3):
            kit('I-Hab',V((a,s*1.86,-.47)),.19)
            kit('Big Arm_4',V((a,s*1.97,.65)),.57,(0,pi/2,0))
            kit('NDS port active',V((a,s*2.22,-.22)),.32,(0,0,s*pi/2))
        kit('I-Hab Radiator',(12.7,s*2.02,-.59),.28,(0,pi/2,0))
        kit('Maxar_PPE Array',(20,s*2.51,.12),.119,(0,pi/2,pi/2))
        kit('Maxar_PPE.001',(6.5,s*.72,1.76),.235)
        kit('NG_HALO.001',(19,s*.79,2.1),.26,(0,0,pi/2))
        for h in (-.83,.83):
            p=V((23,s*1.34,h))
            for l,L,r,m in [(0,4,.64,navy),(3.55,2.4,.61,char),(5.9,.38,.69,graphite),(6.29,.03,.49,grate)]:
                detail.cyl(p+X*l,L,r,m,24)
            for k in range(12):detail.cyl(p+X*(3.64+.18*k),.055,.63,pipe,24)
        for k in range(6):
            detail.cyl(V((-u(.52,1.26),s*(.89+.054*k),.3)),1.45,.021,pipe)
    for i in range(14):
        h=u(.22,1.47)
        detail.box(V((u(17.3,20.5),u(-.73,.73),2.24+h/2)),X*.022,Y*.021,Z*h,pipe)
    for a in (2.4,10.8,18.45):
        kit('ERMXL_LoRes',(a,0,1.69),.24)
        for k in [-.32,0,.32]:
            detail.cyl(V((a-2.05,k,1.96)),1.73,.077,graphite)
            detail.cyl(V((a-2.05,k,1.96)),.32,.101,char)
    if full:
        g=random.Random(762)
        for a,c,r,q in sections:
            for side in [1,2,3,4,5]:
                j=(side+1)%8
                y=(V((0,*section[j]))-V((0,*section[side]))).normalized()
                y=-y
                z=X.cross(y).normalized()
                def qpt(x,h):
                    base=V((0,*section[side])).lerp(V((0,*section[j])),h)
                    return x*X+base*(r+(q-r)*(x-a)/(c-a))
                for k in range(9):
                    h=g.uniform(.06,.94)
                    t0=g.uniform(.18,.87)
                    p=qpt(a+t0*(c-a),h)+z*.14
                    L=g.uniform(.14,.54)
                    detail.box(p,X*L,y*.16,z*.094,graphite)
                    for l in range(g.randint(4,13)):
                        detail.box(p+X*(l*.043-L*.5)+z*.064,X*.033,y*g.uniform(.07,.21),z*.052,g.choice([navy,pipe,char,steel]))
                for h in (.04,.91):
                    p=qpt(.5*(a+c),h)+z*.162
                    d=qpt(c,h)-qpt(a,h)
                    for l in range(4):
                        detail.box(p+y*l*.049,d*.95,y*.031,z*.062,g.choice([pipe,graphite]))
                    for t0 in [-.43,-.24,0,.24,.43]:
                        detail.box(p+d*t0+y*.07+z*.03,X*.033,y*.23,z*.054,char)
        for k in range(9):
            detail.cyl(V((9.4,-1.78-.077*k,-.83)),5.5,.036,pipe)
            for l in range(8):
                detail.cyl(V((9.55+l*.657,-1.78-.077*k,-.83)),.049,.053,graphite)
        for x in (3.8,8.3,15.7,22.5):
            kit('NG_HALO.001',(x,-2.07,.07),.148,(0,0,pi/2))
    shell.finish('Faceted ceramic armour',col,.017 if full else .012)
    detail.finish('Umbilicals and shutter banks',col)
    if full:
        f=D.curves.new('Fleet registry','FONT')
        f.body='CNS-01'
        f.size=.278
        f.space_character=1.19
        f.materials.append(mat('Bone enamel',(.66,.61,.49),.22)[0])
        o=obj('Hull registry',f,(7.63,-2.616,.1),col)
        o.visible_shadow=False
        o.rotation_euler=(pi/2,0,-.055)
    return col
def inst(name,col,p,yaw,sc,roll=0,tilt=0):
    a=obj(name,None,p)
    a.instance_type='COLLECTION'
    a.instance_collection=col
    a.rotation_euler=(roll,tilt,yaw)
    a.scale=(sc,)*3
    return a
heading=V((1,.4,0))
axis=heading.normalized()
broad=V((-.4,1,0)).normalized()

planet=j
# The plate is kept at infinity relative to the travelling foreground camera.
def cutkeys(o,path,pts):
    # Duplicate the first pose at the leading shutter edge. Subframe sampling
    # cannot smear the last camera transform of the previous unit into a cut.
    key(o,path,[(f-.36,p) for f,p in pts if f in (193,769)]+pts)
    for fc in o.id_data.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation='CONSTANT' if k.co.x in (192,768) else 'BEZIER'
cutkeys(planet,'location',[(1,(16,750,32)),(192,(-394,750,-5)),(193,(171,690,32)),(768,(171,690,32)),(769,(-110,760,102)),(960,(-110,760,102))])
cutkeys(planet,'scale',[(f,(a,)*3) for f,a in [(1,2.05),(192,2.05),(193,1),(768,1),(769,2.12),(960,2.12)]])
flag=vessel(True)
begin=set(S.objects)
hero=inst('NaturalSelection',flag,19.12*heading-9.2*V((cos(1.21),sin(1.21),0)),1.21,1)
escort=vessel(False)
# Positions are authored from the battery ports, looking past the target.
ports=[V((-1.2,16,3.73)),V((11,19,2.59)),V((14,26,-4.15)),V((-.42,13,-2.79)),V((14.2,-.47,1.94))]
for i,q in enumerate(ports[:-1]):
    sc=[.236,.31,.43,.25][i]
    inst('Battery '+str(i),escort,q,2.93 if i in [0,3] else .29,sc,u(-.4,.4),u(-.15,.15))
for i in range(62):
    y=u(34,160)
    x=u(-.6,.72)*y
    z=u(-.19,.21)*y
    if abs(z)<.053*y and abs(x)<.18*y:continue
    inst('Line cruiser',escort,(x,y,z),pick([.32,2.9])+u(-.46,.46),u(.0013,.0048)*y,u(-.7,.7),u(-.23,.23))
for x,y,z,sc,w in [(-1,7,2.5,.47,2.93),(-.1,6,-2.88,.53,3.6),(7,8,-3.3,.62,.35),(9,11,3.64,.42,.2),(-8,-8,3,.65,3.5),(11,-14,-2,.72,2.92),(8,-22,6,.8,3.23),(-12,1,-4,.75,2.24),(11,-4,-4.6,.77,.7)]:
    inst('Vanguard',escort,(x,y,z),w,sc,.27,.056)
drop=mercury._hull(S.collection)
drop.rotation_euler=Y.rotation_difference(axis).to_euler()

ports[4]=hero.location+hero.rotation_euler.to_matrix()@V((-1.05,-1.06,.3))
ports.extend([V((8,11,3.4)),V((7,14,-3.45))])
for q in ports[-2:]:inst('Outrider',escort,q,.35,.21)
for o in set(S.objects)-begin:visible(o,193)
flight=[(193,-2.2),(290,-.71),(408,0),(552,0),(565,.4),(576,1.8),(597,5.68),
        (612,9.25),(620,12),(624,13.53),(628,16.65),(632,20.95),(636,24.85),
        (640,26.2),(651,27.46),(680,28.8),(722,31.6),(749,34.1),(768,41)]
key(drop,'location',[(f,heading*x) for f,x in flight])
cam=obj('Witness | 50 mm',D.cameras.new('Anamorphic'))
S.camera=cam
cam.data.lens=50
cam.data.clip_end=2000
cam.data.dof.use_dof=True
cam.data.dof.aperture_fstop=3.75
cam.data.dof.aperture_ratio=1.65

moves=[
 (1,(-49,-167,31),(-9,29,1),-.078),
 (96,(14,-133,25),(-1,19,2),-.035),
 (192,(52,-80,10),(10,12,1),.039),
 (193,(-6.1,-10.7,1.75),(-1.4,-.53,.15),-.063),
 (290,(-3.28,-13.28,1.01),(.12,.1,.06),-.105),
 (408,(-2.03,-14.55,.95),(.96,.39,.07),-.089),
 (480,(-1.48,-16.15,.62),(1.26,.5,0),-.062),
 (537,(-.84,-17,.43),(1.3,.55,0),-.041),
 (552,(-.84,-17,.43),(1.3,.55,0),-.041),
 (576,(3,-16.1,.96),(3.74,1.37,0),.007),
 (596,(6,-14,1.23),(7.9,3.1,0),.042),
 (612,(7.6,-10,1.5),(11.5,4.6,0),.065),
 (624,(6.6,-9,1.74),(14.15,5.72,.05),.08),
 (632,(23.9,-7.4,1.67),(20.3,8.1,0),.072),
 (640,(28.6,-6.85,1.32),(23.88,9.4,0),.05),
 (651,(29,-7.1,1.13),(24.35,9.7,0),.026),
 (722,(30,-13.84,-.24),(27.21,10.9,0),-.06),
 (752,(29,-18,-1.2),(30,12.1,0),-.11),
 (768,(32,-23,-1.8),(37,14.8,0),-.128),
 (769,(-12,-135,12),(-5,0,1),-.061),
 (813,(-5,-133,16),(1,0,1),-.022),
 (880,(7,-162,21),(2,0,-1),.041),
 (960,(16,-160,26),(-2,0,1),.074)]
for f,c,aim,roll in moves:
    v=V(aim)-V(c)
    cutkeys(cam,'location',[(f,c)])
    cutkeys(cam,'rotation_euler',[(f,(v.to_track_quat('-Z','Y')@Euler((0,0,roll)).to_quaternion()).to_euler())])
    cutkeys(cam.data.dof,'focus_distance',[(f,v.length)])
for fc in cam.animation_data.action.fcurves:
    if fc.data_path=='rotation_euler':
        m=fc.modifiers.new('NOISE')
        m.use_restricted_range=True
        m.frame_start=624
        m.frame_end=659
        m.blend_out=30
        m.scale=.65
        m.strength=.007
        m.phase=u(1,99)

key(S.render,'motion_blur_shutter',[(1,.5),(607,.5),(618,.22),(730,.22),(764,.50),(960,.50)])
for frame,name in [(1,'Review'),(193,'Mirror'),(409,'Counterfire'),(414,'First pulse'),(537,'Vacuum'),
                   (552,'Ignition'),(577,'Pierce'),(624,'NaturalSelection'),(769,'Crossfire'),(786,'Turn I'),
                   (804,'BlueSpace'),(830,'Turn II'),(852,'UltimateLaw'),(880,'Turn III'),(900,'InfiniteFrontier'),
                   (942,'Gravity'),(961,'Rupture'),(1033,'Cascade'),(1105,'Afterglow')]:
    S.timeline_markers.new(name,frame=frame)
def filament(name,points,ma,r,radii=None):
    d=D.curves.new(name,'CURVE')
    d.dimensions='3D'
    d.bevel_depth=r
    d.bevel_resolution=1
    sp=d.splines.new('POLY')
    sp.points.add(len(points)-1)
    for i,p in enumerate(points):
        sp.points[i].co=(*p,1)
        if radii:sp.points[i].radius=radii[i]
    d.materials.append(ma)
    o=obj(name,d)
    o.visible_shadow=False
    return o
ice=(.24,.71,1)
# A small reflection-only sun disk inside the picket line gives the polish a
# readable solar glint even through the gaps in the occluding cruiser screen.
b.ops.mesh.primitive_ico_sphere_add(subdivisions=3,radius=.061,location=axis*1.28+light*6)
disk=b.context.object
disk.name='Solar reflection | approach'
disk.data.materials.append(emit('Solar disk',(.84,.937,1),165))
disk.visible_camera=False
disk.visible_shadow=False
disk.visible_diffuse=False
visible(disk,193,409)
sun_power=disk.data.materials[0].node_tree.nodes.get('Emission').inputs[1]
key(sun_power,'default_value',[(193,28),(255,98),(290,175),(357,46),(407,0)])

# Salvo transients (24 fps). The final electronic reply decays on 536.
salvos=(414,417,420,423,426,429,432,434,437,440,443,446,449,452,455,458,
        464,467,470,473,476,480,482,485,488,490,492,494,497,500,502,504,
        506,508,510,512,514,516,518,520,522,524,526,528,530,532,533,535)
for i,port in enumerate(ports):
    n=V([(.35,.045,.96),(.847,-.16,.52),(.91,-.15,-.41),(.39,.075,-.92),(1,-.08,.046),(.714,.13,.69),(.59,.19,-.78)][i]).normalized()
    pt=axis*1.28+n*1.12
    inc=(pt-port).normalized()
    refl=inc.reflect(n)
    assert inc.dot(n)<0

    a=414+i*3
    z=537
    ma=emit('Specular pulse',ice,125)
    w=ma.node_tree.nodes.get('Emission').inputs[1]
    pulses=[f for k,f in enumerate(salvos) if k%7==i or f==480]
    def intensity(f):
        age=f-max(at for at in pulses if at<=f)
        if f==480:return 125
        return (246 if f in (414,434,464,497,535) else 185)*math.exp(-age*.29)+2.2
    flashes=[(f,intensity(f)) for f in range(a,537)]
    key(w,'default_value',flashes+[(537,0)])
    o=filament('Ricochet',[port,pt,pt+refl*23],ma,.0072,[1.7,1,1.19])
    visible(o,a,z)
    for p,r in [(pt,.04),(port,.061)]:
        o=filament('Corona',[p-X*.06,p,p+X*.06],ma,r,[0,1,0])
        visible(o,a,z)
        l=lamp('Pulse',p+n*.08,0,ice,.13)

        key(l.data,'energy',[(a-1,0)]+[(f,v*.2) for f,v in flashes]+[(537,0)])
cyan=emit('Plasma',(.12,.59,1),44)
blue=emit('Bow wake',(.017,.22,.53),9)
tail=-2.4*axis
power=lamp('Igniter',(0,-2.53,0),0,(.095,.51,1),.32)
power.parent=drop

key(power.data,'energy',[(551,0),(552,72),(559,179),(572,103),(621,54),(638,100),(724,31),(768,115),(769,0)])
for j in range(13):
    pts=[]
    rs=[]
    for i in range(42):
        f=i/41
        w=(.017 if j<3 else .12)*f**.55
        pts.append(-axis*7*f+Z*u(-w,w)+broad*u(-w,w))
        rs.append((1-f)**1.6*u(.4,1.33))
    o=filament('Cold jet',pts,cyan if j<3 else blue,.039 if j<3 else .012,rs)
    o.parent=drop
    o.location=(0,-2.38,0)
    o.rotation_euler=drop.rotation_euler.to_matrix().inverted().to_euler()

    size(o,[(551,.0001),(552,.17),(559,.59),(576,.45),(612,1.15),(636,.19),(651,.28),(742,.35),(768,1.5)])
    visible(o,552)
impact=heading*22.12
for j in range(9):
    pts=[]
    rs=[]
    for k in range(85):
        f=k/84
        w=(.032 if j<3 else .189)*sin(pi*f)**.52
        pts.append(V((f,w*(sin(f*(15+j)+j)*.47+u(-.63,.63)),w*(sin(j*36+f*(11+j))*.65+u(-.7,.7)))))
        rs.append((f+.02)*u(.2,1.1))
    o=filament('Ionisation filament',pts,cyan if j<3 else blue,.023 if j<3 else .012,rs)
    o.location=impact
    o.rotation_euler=X.rotation_difference(axis).to_euler()
    key(o,'scale',[(635,(.005,.1,.1))]+[(f,((x-22.12)*heading.length-2.37,1,1)) for f,x in flight if f>=636])
    visible(o,636)
hot=emit('Slag',(1,.34,.061),31)
white=emit('Incandescent tungsten',(1,.78,.49),94)
def rnd():return V([u(-1,1) for i in range(3)]).normalized()
def frag(name,p,vel,l,m,start,foil,end=769):
    r=l*u(.18,.74)
    pts=[V((l*x,r*y,u(-r*.45,r*.45))) for x,y in [(-.56,-.5),(.27,-.37),(.5,-.94),(.46,.44),(-.28,.53),(-.52,.98),(0,0)]]
    fs=[(k,(k+1)%6,6) for k in range(6)]
    if not foil:
        pts+= [v-Z*r*.23 for v in pts]
        fs+=[tuple(i+7 for i in reversed(f)) for f in fs]+[(k,k+7,(k+1)%6+7,(k+1)%6) for k in range(6)]
    o=obj(name,mesh(name,pts,fs,[m]))
    key(o,'location',[(start,p),(end,p+vel*(end-start))])
    ang=rnd()*4
    key(o,'rotation_euler',[(start,ang),(end,ang+rnd()*u(8,39))])
    visible(o,start,end)
    for fc in o.animation_data.action.fcurves:
        if fc.data_path!='hide_render':
            for k in fc.keyframe_points:k.interpolation='LINEAR'
for i in range(810):
    y=u(-10,31)
    p=V((u(-6,29),y,u(-6,6)))
    if abs(p.x)<3 and abs(p.z)<1.2:continue
    foil=i%9==0
    frag('Ablation',p,rnd()*.0026,u(.031,.14) if foil else u(.004,.059),gold if foil else pick([pipe,steel,pipe,lampwhite ]),193,foil)
# Carbonised torn edge around the vented magazine
edgeR=random.Random(600)
for i in range(120):
    ang=edgeR.uniform(0,tau)
    direction=Z*sin(ang)+V((.352,.936,0))*cos(ang)
    pt=impact-axis*.7+direction*edgeR.uniform(.48,1.37)
    v=(direction+V((.91,-.48,0))*edgeR.uniform(.2,1.2)).normalized()
    w=.5*edgeR.uniform(.06,.34)*v.cross(Y)
    L=edgeR.uniform(.17,1.1)
    p=[pt-w,pt+w,pt+v*L+w*.47,pt+v*L*1.31-w*.36]
    scar=obj('Ruptured lining',mesh('Torn steel',p,[(0,1,2),(2,3,0)],[edgeR.choice([char,graphite,graphite,pipe,hot if i%15==0 else char])]))
    visible(scar,631)
for i in range(215):
    v=rnd()
    frag('Spall',impact+v*u(.15,.9),v*u(.013,.131)+axis*u(.003,.042),u(.036,.31) if i%5 else u(.36,.8),pick([graphite,navy,char,gold,pipe]),R.randint(630,656),i%3==0)
for i in range(485):
    v=(rnd()+axis*(u(1,4) if i%3==0 else .32)).normalized()
    t0=R.randint(629,640) if i<148 else R.randint(629,721)
    speed=u(.04,.34)
    p=impact+rnd()*u(.45,1.12)-Y*.78
    o=filament('Ejecta',[-v*speed*u(.53,2.54),V(),v*.012],pick([hot,hot,hot,white]),u(.002,.011),[0,1,0])
    end=t0+R.randint(19,98)
    key(o,'location',[(t0,p),(end,p+v*speed*(end-t0))])
    size(o,[(t0,1),(end,.001)])
    visible(o,t0,min(end,769))
blast=lamp('Magnesium flash',impact+axis*.94-Y*.73,0,(1,.49,.18),.88)

key(blast.data,'energy',[(623,0),(624,1700),(632,6200),(640,3880),(651,680),(681,324),(722,192),(768,37),(769,0)])
entrance=V((14.93,4.73,.24))
flash=lamp('Entry flash',entrance-X*.53+Z*.28,0,(1,.67,.34),.55)
key(flash.data,'energy',[(623,0),(624,5400),(628,1520),(634,170),(647,0)])
for k in range(86):
    d=(rnd()-X).normalized()
    v=entrance+d*u(.02,.46)
    o=filament('Impact corona',[V(),d*.075,d*u(.11,.48)],pick([hot,white,white]),u(.004,.022),[0,1,0])
    key(o,'location',[(624,v),(635,v+d*u(1,3.4))])
    size(o,[(624,1.1),(635,.001)])
    visible(o,624,635)

def vol(name):
    m,t,p=mat(name)
    t.nodes.remove(p)
    v=sh(t,'VolumePrincipled')
    wire(t,t.nodes.get('Material Output'),'Volume',v)
    return m,t,v.node
m,t,p=vol('Venting oxygen')
wire(t,p,'Density Attribute','')
wire(t,p,'Color',(.73,.81,.94,1))
v=sh(t,'TexCoord',out='Generated')
dist=sh(t,'VectorMath',v,(.5,.5,.5),operation='DISTANCE',out='Value')
cloud=sh(t,'TexNoise',v)
cloud.node.inputs['Scale'].default_value=8
cloud.node.inputs['Detail'].default_value=6
dens=calc(t,'MAXIMUM',calc(t,'SUBTRACT',cloud,calc(t,'MULTIPLY',dist,1.34)),0)
wire(t,p,'Density',calc(t,'MULTIPLY',dens,7))
for i in range(3):
    vel=V((u(-.36,1),u(-.82,0),pick([-1,1]))).normalized()
    b.ops.mesh.primitive_cube_add(size=2)
    a=b.context.object
    a.name='Flash-frozen vapour'
    a.rotation_euler=Z.rotation_difference(vel).to_euler()
    a.data.materials.append(m)
    start=628+i*4
    for dt in (0,7,38):
        key(a,'location',[(4*dt+start,impact+vel*(.68+dt*.12))])
        key(a,'scale',[(4*dt+start,(.05+.009*dt,.06+.009*dt,.07+.065*dt))])
    visible(a,start)

# Append source geometry once. Keep credits with the shots and the
# original collection roots out of the render scene.
names = ['CLASS_01_DREADNOUGHT', 'CLASS_02_TRUSS_CARRIER', 'CLASS_03_RING_CRUISER',
         'CLASS_04_SPHERE_TANKER', 'CLASS_05_SENSOR_FRIGATE', 'CLASS_06_HAMMERHEAD_DESTROYER',
         'CLASS_07_CATAMARAN_TENDER', 'CLASS_08_CENTRIFUGE_COMMAND',
         'CLASS_WRECK_HALF_A', 'CLASS_WRECK_HALF_B']
with D.libraries.load(work+'fleet_classes_v2.blend',link=False) as (src, dst):
    assert set(names)<=set(src.collections)
    dst.collections=names.copy()
    dst.texts=['CREDITS']
classes={c.name:c for c in dst.collections}
assert all(classes[n].objects and classes[n] not in list(S.collection.children) for n in names)
for credit in dst.texts:credit.use_fake_user=True

# Pack all referenced NASA and PBR images before attaching external VDB sequences.
b.ops.file.pack_all()
def plume(label,center,start,scale,rotation,macro=False):
    m,t,p=vol('Flashover | density x soot / flame x Planck')
    wire(t,p,'Color',(.065,.058,.052,1))
    wire(t,p,'Density',12.5)
    wire(t,p,'Density Attribute','density')
    fire=sh(t,'Attribute',attribute_name='flame',out='Fac')
    heat=sh(t,'Attribute',attribute_name='temperature',out='Fac')
    temp=calc(t,'ADD',970,calc(t,'MULTIPLY',heat,1580))
    wire(t,p,'Emission Color',sh(t,'Blackbody',temp))
    firepow=calc(t,'MULTIPLY',calc(t,'POWER',fire,3.4),64)
    # Light escaping through the forward shock is confined to the simulated soot.
    local=sh(t,'TexCoord',out='Object')
    shock=sh(t,'VectorMath',local,(5.65,3.21,5.22),operation='DISTANCE',out='Value')
    shred=sh(t,'TexNoise',local)
    shred.node.inputs['Scale'].default_value=2.65
    shred.node.inputs['Detail'].default_value=5
    shock=calc(t,'MAXIMUM',0,calc(t,'SUBTRACT',calc(t,'MULTIPLY',shred,2.55),shock))
    carbon=sh(t,'Attribute',attribute_name='density',out='Fac')
    core=calc(t,'MULTIPLY',calc(t,'POWER',shock,2.),carbon)
    if not macro:
        # Keep dissipating plumes inside the simulation bounds, with an irregular edge.
        d=sh(t,'VectorMath',local,(5.,5.,5.),operation='DISTANCE',out='Value')
        edge=calc(t,'SUBTRACT',calc(t,'ADD',4.04,calc(t,'MULTIPLY',shred,1.08)),d)
        fade=calc(t,'MINIMUM',1,calc(t,'MAXIMUM',0,calc(t,'MULTIPLY',edge,.76)))
        wire(t,p,'Density',calc(t,'MULTIPLY',fade,5.2))
        core=calc(t,'MULTIPLY',core,fade)
        firepow=calc(t,'MULTIPLY',calc(t,'MULTIPLY',firepow.node.inputs[0].links[0].from_socket,fade),64)
    core=calc(t,'MULTIPLY',core,440)
    wire(t,p,'Emission Strength',calc(t,'ADD',core,firepow))
    wire(t,p,'Emission Color',sh(t,'Blackbody',calc(t,'ADD',temp,calc(t,'MULTIPLY',shock,1250))))
    v=D.volumes.new(label)
    v.filepath='//vdb_cache/data/fluid_data_0001.vdb'
    v.is_sequence=True
    v.frame_duration=1152
    v.frame_start=1
    v.materials.append(m)
    v.velocity_scale=0
    smoke=obj(label,v)
    smoke.rotation_euler=rotation
    rot=smoke.rotation_euler.to_matrix()
    if macro:
        times=[(0,7,.045,540,149),(5,8,.11,575,149),(10,10,.28,590,162),(16,12,.46,575,158),
               (38,14,.53,250,102),(98,20,.62,84,73),(144,25,.72,21,55)]
    else:
        times=[(0,8,.22,800,220),(3,11,.62,790,168),(11,15,.99,385,124),(32,20,1.28,126,110),
               (72,24,1.42,139,158),(155,30,1.52,123,127),(295,36,1.65,94,104),(457,40,1.89,86,97)]
    # Rebase cache timing to scene frame 1, clamping before ignition and
    # after the last sample, including every hidden frame.
    key(v,'frame_offset',[(1,times[0][1]-1)])
    if start+times[-1][0]<1152:
        key(v,'frame_offset',[(1152,times[-1][1]-1152)])
    for dt,cache,x,w,h in times:
        f=dt+start
        key(v,'frame_offset',[(f,cache-f)])
        size(smoke,[(f,x*scale)])
        pos=center-rot@V((5,5,5))*x*scale
        if macro:pos+=axis*((dt-16)*.006-max(0,9-dt)*.65)
        else:pos+=rot@Z*(dt*.009)
        key(smoke,'location',[(f,pos)])
        key(core.node.inputs[1],'default_value',[(f,w)])
        key(firepow.node.inputs[1],'default_value',[(f,h)])
    for fc in v.animation_data.action.fcurves:
        for k in fc.keyframe_points:k.interpolation='LINEAR'
    visible(smoke,start if macro else max(769,start),769 if macro else 961)
plume('CNS-01 | macro',impact,624,1,(0,0,0),True)

# Wide unit. Register the leading battery of each flagship to the parametric track.
fleet_center=V((-12,24,0))
def wide(o, survives=False):
    keys=[(1,False),(192.5,True),(768.5,False),(960.5,True)]
    if survives:keys.append((1032.5,False))
    key(o,'hide_render',keys)
    for point in o.animation_data.action.fcurves.find('hide_render').keyframe_points:
        point.interpolation='CONSTANT'
    return o
def linear(o,field):
    for fc in o.animation_data.action.fcurves:
        if fc.data_path==field:
            for k in fc.keyframe_points:k.interpolation='LINEAR'
legs=[(769,V((-42,0,1))),(786,V((38,2,16))),(830,V((-40,0,-13))),
      (880,V((43,-8,-14))),(942,V((-28,-14,16))),(1002,V((-28,-14,16))+V((-71,-6,30))*60/62)]
def track(frame):
    for (a,x),(z,y) in zip(legs,legs[1:]):
        if a<=frame<=z:return x.lerp(y,(frame-a)/(z-a))
bodies=['NaturalSelection','BlueSpace','UltimateLaw','InfiniteFrontier','Gravity']
times=[624,804,852,900,942]
targets=[track(max(f,769)) for f in times]
command=[0,1,7,2,0]
for i,(q,name,hit) in enumerate(zip(targets,bodies,times)):
    yaw=[.72,.85,.79,.74,.80][i]
    offset=V((cos(yaw),sin(yaw),0))*11
    center=q-offset
    o=wide(inst(f'CNS-{i+1:02d} | '+name,classes[names[command[i]]],center,yaw,1,(-1)**i*.095))
    key(o,'location',[(hit,center),(1080,center+rnd()*(1080-hit)*.008)])
    key(o,'rotation_euler',[(hit,o.rotation_euler.copy()),(1080,(u(-.56,.71),u(-.58,.65),yaw+u(-.33,.33)))])
    # Prompt incandescent fragments break the silhouette at first contact.
    for k in range(22):
        direction=rnd()
        origin=q-Y*3.7+direction*.7
        m=white if k%4==0 else hot
        fleck=filament('Magnesium spray',[V(),direction*.32,direction*u(.62,2.3)],m,u(.025,.079),[0,1,0])
        key(fleck,'location',[(hit,origin),(hit+16,origin+direction*u(4,12))])
        size(fleck,[(hit,1.0),(hit+16,.002)])
        visible(fleck,hit,hit+16)
    plume(name+' | magazine',q-Y*1.8,hit,1.09,(u(-.5,.3),u(-.54,.55),u(-.8,.28)))
    l=lamp(name+' | breach',q-Y*3.35,0,(1,.32,.064),1.8)
    visible(l,max(hit,769),961)
    key(l.data,'energy',[(hit,149000),(hit+5,22700),(hit+14,6430),(hit+45,2350),(hit+170,1120),(hit+390,560)])
    # Persistent thermal vents along fractured ribs, independent of the primary flash.
    rg=random.Random(457+i)
    for h in range(36):
        d=rg.uniform(-1,1)
        pos=q+offset*d-V((0,2.1,0))+Z*rg.uniform(-1.1,1.7)
        vent=filament('Spitting embers',[V(),Z*.13,Z*rg.uniform(.22,.72)],hot,rg.uniform(.035,.123),[.1,1,0])
        vent.location=pos
        start=max(769,hit+rg.randint(3,92))
        if start>=961:
            vent.hide_render=True
            continue
        visible(vent,start,961)
        size(vent,[(f,rg.uniform(.18,1.38)) for f in range(start,1100,rg.randint(6,14))])
    for k in range(115):
        vel=rnd()*u(.046,.38)
        frag('Shrapnel',q-Y*2+rnd(),vel,u(.14,.68),pick([graphite,gold,pipe,char,pipe,char,hot,graphite]),max(769,hit)+R.randint(0,12),k%3==0,min(961,max(769,hit)+R.randint(58,262)))

# A foreground picket around the flight corridor, then staggered
# squadrons on both flanks. Descend farther ranks into the line of sight.
fleet=[]
positions=[]
counts={n:0 for n in names[:8]}
def escort_ship(k,p,scale,yaw,roll,tilt):
    p=V(p)
    delta=p-fleet_center
    # Clear the blast radius and the foreground projection of the debris fan.
    survives=(delta.length>48+10*scale and
              (delta.y>12 or abs(delta.x+.07*delta.y)>33+10*scale))
    name=names[k-1]
    o=wide(inst('Screen | '+name[9:],classes[name],p,yaw,scale,roll,tilt),survives)
    positions.append((p,scale))
    counts[name]+=1
    fleet.append((o,p,scale))

for k,x,y,z,sc,yaw,roll,tilt in [
    (1,-12,-47,15,.78,-.50,-.28,.11), (4,23,-46,9,.73,-.47,-.19,.14),
    (3,-10,-45,4.3,.61,-.53,-.30,.08), (2,14,-42,18,.71,-.49,-.48,.09),
    (5,-2,-34,19,.41,-.64,.12,-.07), (7,33,-26,-1.7,.55,-.60,-.26,.07),
    (8,-29,-30,-2,.55,-.57,.19,.05),(6,33,-35,18,.46,-.59,-.2,.08),
    (3,-56,-62,6,.75,-.73,-.18,.11),(2,-49,-24,21,.68,-.47,-.39,.07),
    (4,50,-55,-6,.71,-.57,-.3,.12),(1,63,-66,-9,.78,-.76,-.19,.1),
    (8,54,-28,14,.67,-.83,.2,.09),(6,41,-54,2,.48,-.69,.1,-.06),
    (5,-49,-44,-14,.53,-.91,.2,.12),(7,82,-9,18,.69,-.69,-.11,.08)]:
    escort_ship(k,(x,y,z),sc,yaw,roll,tilt)
squad=random.Random(7346)
jitter=squad.uniform
# Squadrons fly a loose echelon with small variations in pitch and bank.
for i in range(28):
    side=(-1)**i
    y0=24+27*(i//4)+jitter(-6,6)
    x0=side*(58+.19*y0+(i%4//2)*74+jitter(-12,12))
    z0=jitter(-45,38)-y0*.077
    heading0=jitter(-.88,-.31)
    for h in range(8):
        k=squad.choice([1,2,3,4,5,5,5,6,6,7,7,8])
        sc=max(.28,min(.78,[.68,.58,.52,.55,.33,.41,.45,.6][k-1]+jitter(-.085,.085)))
        for attempt in range(48):
            p=V((x0+side*(h%4-1.5)*17+jitter(-6,6),
                 y0+9*(h%4)+jitter(-6,6),
                 z0+16*(h//4-.5)+jitter(-5,5)))
            if attempt>=12:p+=V((jitter(-22,22),jitter(-14,14),jitter(-19,19)))
            # Reserve the middle of the frame for the eight leading silhouettes,
            # the flagship breaches, and the path between them.
            if abs(p.x)<.275*(p.y+134) and abs(p.z+.14*p.y)<.139*(p.y+134):continue
            if all((p-q).length>12*(sc+s) for q,s in positions):break
        else:continue
        escort_ship(k,p,sc,heading0+jitter(-.14,.14),jitter(-.39,.33),jitter(-.14,.14))
assert 220<=len(fleet)<=260,counts
# Warm grazing fill for metallic hull details in the wide shots.
rimlight=wide(lamp('Picket rim',(-.69,-.58,.85),5.6,(1.,.91,.76),21,'SUN'),True)
for i in range(580):
    foil=i%7==0
    frag('Particulate',V((u(-80,73),u(-108,23),u(-24,32))),rnd()*.026,u(.043,.29) if foil else u(.019,.095),gold if foil else pick([pipe,pipe,lampwhite]),1,foil,193)
# Timed secondary detonations. Duplicate only the plume data-block, never the cache.
for i,(o,q,sc) in enumerate(R.sample(fleet[16:],36)):
    hit=R.randint(806,951)
    if i<10:
        plume('Secondary | '+str(i),q-Y,hit,1.55*sc,(u(-.61,.3),u(-.68,.73),u(-1.1,-.2)))
    key(o,'rotation_euler',[(hit,o.rotation_euler.copy()),(1080,(u(-.61,.69),u(-.81,.78),u(.49,1.86)))])
    l=lamp('Hull fire',q-Y*1.32+Z*.77,0,(1,.24,.038),.57)
    visible(l,hit,961)
    key(l.data,'energy',[(hit-1,0),(hit,17900*sc),(hit+9,2800*sc),(hit+36,2250*sc),(hit+150,760*sc)])
    for h in range(11):
        frag('Sparks',q+rnd()*.43,rnd()*u(.023,.22),u(.18,.69),pick([gold,hot,hot,white,graphite]),hit,h%2==0,min(961,hit+R.randint(29,139)))

dart=drop.copy()
dart.animation_data_clear()
S.collection.objects.link(dart)
dart.name='Mercury | tracking'
dart.scale=(.48,)*3
visible(dart,769,961)
key(dart,'location',legs)
linear(dart,'location')
glow=lamp('Relativistic wake',(0,-2.84,0),315,(.085,.61,1),.53)
glow.parent=dart
visible(glow,769,961)
for (a,x),(z,y) in zip(legs,legs[1:]):
    direction=(y-x).normalized()
    key(dart,'rotation_euler',[(a,Y.rotation_difference(direction).to_euler())])
for fc in dart.animation_data.action.fcurves:
    if fc.data_path=='rotation_euler':
        for k in fc.keyframe_points:k.interpolation='CONSTANT'

materials={}
S.frame_set(960)
wake=fx.build_softened_plasma_wake(legs,scene=S)
breach=fx.build_act6a_close_detonation(S,cam,classes,fx.VDB_PATH,materials)
inferno=fx.build_act6b_wide_inferno(S,cam,fleet_center,fx.VDB_PATH,classes,materials)
fx.configure_v2_compositor(S,frame_end=1152)

# The FX lights explicitly model spill. Integrate the overlapping plumes on
# primary rays and let the keyed lamps handle indirect and reflected heat.
for group in (breach,inferno):
    for o in group.objects:
        if o.type=='VOLUME':
            o.visible_shadow=False
            o.visible_glossy=False
            o.visible_diffuse=False
            o.visible_transmission=False
            o.visible_volume_scatter=False
            o.cycles.use_motion_blur=False
            for n in o.data.materials[0].node_tree.nodes:
                if n.type=='TEX_NOISE':n.inputs['Detail'].default_value=1.
for field,val in [('volume_step_rate',11.),('volume_max_steps',10)]:
    fx._keys(C,field,[(960,getattr(C,field)),(961,val)],'CONSTANT')

# Separate ignition pockets in depth so one core never hides the entire
# tanker. Scale around the simulated flame, preserving the animated drift.
def retarget(o,prop,delta,origin=None,factor=1.):
    for curve in o.animation_data.action.fcurves:
        if curve.data_path!=prop:continue
        i=curve.array_index
        for pt in curve.keyframe_points:
            anchor=origin[i] if origin else 0.
            pt.co.y=anchor+(pt.co.y-anchor)*factor+delta[i]
        curve.update()

for group in (breach,inferno):
    close=group==breach
    for o in group.objects:
        if o.type!='VOLUME':continue
        i=int(o.name.split()[-1])
        soot='soot' in o.name
        core='core' in o.name
        if close:
            ratio=[.69,.72,.56,.53,.59,.87,.67,.58,.62,.61,.65,.91,.68,.65][i]
            shift=[(-1,4,1),(0,7,0),(.4,.2,.2),(-.5,.5,0),(.3,1.8,1.1),
                   (-1.1,0,0),(-.8,4,0),(-1,-1,0),(.1,6,0),(-.7,0,.5),
                   (-.8,.4,-.6),(-.6,-.8,.2),(-1.,2.,.1),(0,-.4,0)][i]
        else:
            ratio=.67 if soot else .78 if core else .68
            shift=(0,[0,-10,10,-15,0,8,-3,10,-6,10,-9,0,4,20,33,15,19,27][i],0)
        pivot=o.rotation_euler.to_matrix()@V((5.3,4.45,5.1))
        curves=o.animation_data.action.fcurves
        scale=curves.find('scale', index=0)
        for curve in curves:
            if curve.data_path=='location':
                axis_id=curve.array_index
                for pt in curve.keyframe_points:
                    pt.co.y+=shift[axis_id]+pivot[axis_id]*(1-ratio)*scale.evaluate(pt.co.x)
                curve.update()
        retarget(o,'scale',(0,0,0),factor=ratio)
        if soot:
            pv=next(n for n in o.data.materials[0].node_tree.nodes if n.type=='PRINCIPLED_VOLUME')
            pv.inputs['Color'].default_value=(.004,.003,.002,1.)
            if not close:
                # Bring uneven curls across the perimeter, leaving the center
                # clear. Return to the original embers and smoke as they cool.
                curl=V([(2,-32,-6),(7,-41,-5),(-3,-29,-6),
                        (4,-33,-11),(1,-40,0)][i-13])
                for curve in curves:
                    if curve.data_path!='location':continue
                    for pt in curve.keyframe_points:
                        delta=curl+pivot*(.38*scale.evaluate(pt.co.x))
                        pt.co.y+=delta[curve.array_index]*(1-fx._cool(pt.co.x))
                    curve.update()
                for curve in curves:
                    if curve.data_path=='scale':
                        for pt in curve.keyframe_points:pt.co.y*=.62+.38*fx._cool(pt.co.x)
                        curve.update()
                albedo=pv.inputs['Color']
                fx._keys(albedo,'default_value',[(1033,(.00032,.00024,.00019,1.)),
                                                  (1105,(.00032,.00024,.00019,1.)),
                                                  (1152,(.004,.003,.002,1.))])
                extinction=pv.inputs['Density'].links[0].from_node.inputs[1]
                base=extinction.default_value
                fx._keys(extinction,'default_value',
                         [(f,base*factor) for f,factor in
                          [(1033,2.6),(1061,4.5),(1085,5.),(1105,3.),(1132,1.5),(1152,1.)]])
                # Break up the smoke into curls by varying the extinction
                # with the same 3D noise that tapers the cached volume edges.
                tree=pv.id_data
                noise=next(n for n in tree.nodes if n.type=='TEX_NOISE')
                for name,value,end in [('Scale',.79,2.75),('Detail',3.,1.)]:
                    fx._keys(noise.inputs[name],'default_value',[(1033,value),(1105,value),(1152,end)])
                curls=calc(tree,'SUBTRACT',calc(tree,'MULTIPLY',noise.outputs['Fac'],7.),3.05)
                curls=calc(tree,'MAXIMUM',0.,curls)
                strength=calc(tree,'ADD',curls,0.)
                fx._keys(strength.node.inputs[1],'default_value',[(1033,0.),(1105,0.),(1152,1.)])
                factor=calc(tree,'MINIMUM',1.,strength)
                density=pv.inputs['Density'].links[0].from_socket
                wire(tree,pv,'Density',calc(tree,'MULTIPLY',density,factor))
        else:
            # Keep hot centers amber, with texture in the brightest region.
            tree=o.data.materials[0].node_tree
            pv=next(n for n in tree.nodes if n.type=='PRINCIPLED_VOLUME')
            power=pv.inputs['Emission Strength'].links[0].from_node.inputs[1]
            kelvin=pv.inputs['Emission Color'].links[0].from_node.inputs[0].links[0].from_node.inputs[1]
            for c in tree.animation_data.action.fcurves:
                if c.data_path==power.path_from_id('default_value'):
                    for k in c.keyframe_points:k.co.y*=((.53 if close else .69) if core else (1.07 if close else .90))
                if core and c.data_path==kelvin.path_from_id('default_value'):
                    for k in c.keyframe_points:k.co.y=min(3450,k.co.y)
                c.update()

for o in breach.objects:
    if not o.instance_collection:continue
    source=o.instance_collection.name
    if 'TRUSS' in source:
        retarget(o,'rotation_euler',(-.49,.24,-.57))
        retarget(o,'location',(.65,.5,.2))
    if 'DREAD' in source:
        retarget(o,'rotation_euler',(-.04,.06,-.46))
        retarget(o,'location',(-.37,.36,.11))
    if 'TANKER' in source:
        retarget(o,'location',(.08,-.55,.1))
        retarget(o,'rotation_euler',(-.38,-.16,-.3))

# Vary ejection speeds and projected sizes to break the uniform debris ring.
half=-1
for o in inferno.objects:
    if o.name.startswith('Expelled half'):
        half+=1
        o.scale*=[.67,.74,.44,.85,.8,.63,.4,.63,.71,.5,.69,.38][half]
    if o.name.startswith(('Expelled half','Wake | incandescent')):
        retarget(o,'location',(0,0,0),fleet_center,
                 [.68,1.35,.72,.54,.94,1.19,.47,.92,1.18,.63,1.35,.75][half])

# Give the impulse a short apex without changing the authored shutter,
# peak pose, or the neighboring integer samples of the camera move.
for fc in cam.animation_data.action.fcurves:
    for frame in (972,994):
        peak=fc.evaluate(frame)
        for sub in (frame-.27,frame+.27):
            pt=fc.keyframe_points.insert(sub,peak*.93+.07*fc.evaluate(sub))
            pt.interpolation='LINEAR'
        fc.update()
for o in breach.objects:
    if o.name.startswith('Perijove | through ash'):
        o.location.x-=165.
    if o.name.startswith('Flashover') and o.type=='LIGHT':
        retarget(o.data,'energy',(0,),factor=.68)
# A narrow, neutral light catches the torn carrier ribs under the orange spill.
relief=lamp('Exposed ribs',(4993,-11,6),1180,(1,.84,.69),3.)
visible(relief,961,1033)

# Validate retiming across the entire cut, not just visible samples.
assert len(D.volumes)==48
indices=[]
for v in D.volumes:
    assert v.filepath==fx.VDB_PATH and v.frame_start==1 and v.frame_duration==1152
    fc=v.animation_data.action.fcurves.find('frame_offset')
    indices.extend(f+round(fc.evaluate(f)) for f in range(1,1153))
assert min(indices)>=1 and max(indices)<=40
views={}
for f in [1,192,193,768,769,960,961,1032,1033,1152]:
    S.frame_set(f)
    n=sum(not o.hide_render for o,_,_ in fleet)
    views[f]=n
    assert (n>0)==(f<=192 or 769<=f<=960 or f>=1033)
    if f>=961:assert dart.hide_render and glow.hide_render
S.frame_set(96)
dest=work+'doomsday_48s_v2_packed.blend'
b.ops.wm.save_as_mainfile(filepath=dest,relative_remap=False)
print('DIRECTOR',json.dumps(dict(bytes=os.path.getsize(dest),fleet=counts,screen_visible=views,
      flagships=dict(zip(bodies,[names[k] for k in command])),class_sources=list(classes),
      vdb_samples=len(indices),cache_range=[min(indices),max(indices)],volumes=len(D.volumes),
      linked_libraries=sum(bool(lib.users) for lib in D.libraries),packed_images=sum(bool(i.packed_file) for i in D.images))),flush=True)
