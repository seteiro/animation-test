"""Build packed fleet asset library on win-5070ti only. Stage both scripts in kitbash/.
Blender 4.3.2 -b --factory-startup --python-exit-code 1 -P kitbash/build_fleet_library.py
Use -- --preview for a quick check without saving the library.
"""
import bpy, bmesh, json, sys, struct, random
import numpy as np
from mathutils import Vector as V, Matrix
from math import pi, sin, cos, tau
from pathlib import Path
from functools import lru_cache

ROOT = Path('E:/doomsday_work/film_48s_v2')
assert sys.platform == 'win32' and ROOT.exists()
ASSETS = ROOT.parent/'assets'
sys.path.insert(0,str(Path(__file__).parent))
from spaceship_gen_b43 import generate_spaceship
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.context.preferences.filepaths.save_version=0
rng = random.Random(1947)
pick, u = rng.choice, rng.uniform
signs = (-1,1)
X,Y,Z = V((1,0,0)),V((0,1,0)),V((0,0,1))
mats = []
def metal(name,color,tex=None,metallic=.66,glow=0):
    m=bpy.data.materials.new(name)
    mats.append(m)
    m.diffuse_color=(*color,1)
    m.use_nodes=True
    add=m.node_tree.nodes.new
    link=m.node_tree.links.new
    p=m.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value=(*color,1)
    p.inputs['Metallic'].default_value=metallic
    if glow:
        p.inputs['Emission Color'].default_value=(*color,1)
        p.inputs['Emission Strength'].default_value=glow
    if tex:
        def image(channel,y):
            t=add('ShaderNodeTexImage')
            t.location=(-1000,y)
            t.image=bpy.data.images.load(str(ASSETS/'textures'/f'{tex}_{channel}_2k.jpg'),check_existing=True)
            if channel!='diff':
                t.image.colorspace_settings.name='Non-Color'
            return t.outputs[0]
        def ramp(source,lo,hi,y):
            r=add('ShaderNodeValToRGB')
            r.location=(-550,y)
            for elt,c,v in zip(r.color_ramp.elements,(lo,hi),(.06,.7)):
                elt.color=(*c,1)
                elt.position=v
            link(source,r.inputs[0])
            return r.outputs[0]
        link(ramp(image('diff',500),[v*.53 for v in color],[v*1.65 for v in color],460),p.inputs['Base Color'])
        link(ramp(image('rough',100),(.29,)*3,(.68,)*3,80),p.inputs['Roughness'])
        n=add('ShaderNodeNormalMap')
        n.inputs['Strength'].default_value=.59
        n.location=(-500,-280)
        link(image('nor',-330),n.inputs['Color'])
        link(n.outputs[0],p.inputs['Normal'])
    return len(mats)-1

C=metal('Carbon armor',(.136,.147,.156),'metal_plate_02',.54)
G=metal('Titanium',(.29,.288,.265),'metal_plate_02')
N=metal('Slate',(.131,.172,.207),'blue_metal_plate')
S=metal('Mottled steel',(.41,.405,.37),'rusty_metal_02',.54)
D=metal('Recess',(.054,.058,.061),'metal_grate_rusty')
R=metal('Oxidized alloy',(.22,.157,.118),'rusty_metal_02')
K=metal('Heat shielding',(.027,.032,.036),'blue_metal_plate',.46)
A=metal('Service stripe',(.51,.23,.068),'metal_plate_02')
L=metal('Position lamp',(.65,.83,1),None,.15,4)
W=metal('Caution lamp',(1,.44,.12),None,.1,5)
F=metal('Hot fracture',(1,.105,.012),None,.1,6)

@lru_cache(None)
def glb(file):
    path=(ASSETS if file=='Gateway_Core' else ROOT)/'kitbash'/(file+'.glb')
    data=path.read_bytes()
    magic,v,size,n,t=struct.unpack_from('<4s4I',data)
    assert magic==b'glTF' and v==2 and size==len(data)
    from io_scene_gltf2.io.com.gltf2_io import gltf_from_dict
    from types import SimpleNamespace
    import logging
    doc=gltf_from_dict(json.loads(data[20:20+n]))
    return SimpleNamespace(data=doc, buffers={0:memoryview(data)[28+n:]},
                           decode_accessor_cache={},log=logging.getLogger('NASA'))

@lru_cache(None)
def extract(file,index):
    # Read mesh-space primitives without pulling in unused images and animation.
    from io_scene_gltf2.blender.imp.draco_compression_extension import decode_primitive
    from io_scene_gltf2.io.imp.gltf2_io_binary import BinaryData
    doc=glb(file)
    v,f=[],[]
    for prim in doc.data.meshes[index].primitives:
        assert prim.mode in (None,4)
        if 'KHR_draco_mesh_compression' in (prim.extensions or {}):
            decode_primitive(doc,prim)
        pos=BinaryData.decode_accessor(doc,prim.attributes['POSITION'])
        ids=BinaryData.decode_accessor(doc,prim.indices).astype('i4').reshape(-1,3)
        f.extend((ids+len(v)).tolist())
        v.extend(pos.tolist())
    p=np.array(v)
    return (p-(p.max(0)+p.min(0))*.5)/(p.max(0)-p.min(0)),f

def reset():
    global verts,faces,slots,smooth
    verts,faces,slots,smooth=[],[],[],[]
def add(v,f,m,soft=False):
    off=len(verts)
    verts.extend(v)
    faces.extend(tuple(off+j for j in face) for face in f)
    slots.extend([m]*len(f) if isinstance(m,int) else m)
    smooth.extend([soft]*len(f))
def nasa(file,index,p,d,m,axes=(0,1,2),rot=None):
    v,f=extract(file,index)
    pts=v[:,axes]*np.array(d)
    if np.linalg.det(np.eye(3)[:,axes])<0:
        pts[:,1]*=-1
    if rot is not None:
        pts=pts@np.array(rot).T
    add((pts+np.array(p)).tolist(),f,m)
GW,ISS='Gateway_Core','ISS_IGOAL'
def rot(a,axis='X'):
    return Matrix.Rotation(a,3,axis)
def loft(rows,m,cap=True,soft=False):
    n=len(rows[0])
    f=[]
    for j in range(len(rows)-1):
        for k in range(n):
            a=j*n+k
            b=j*n+(k+1)%n
            f.append((a,b,b+n,a+n))
    if cap:
        f+=[tuple(reversed(range(n))),tuple(range(n*(len(rows)-1),n*len(rows)))]
    add([v for row in rows for v in row],f,m,soft)
def box(p,d,m,bevel=0,turn=None,taper=1,shift=(0,0)):
    l,w,h=d
    y,z=w*.5,h*.5
    b=min(bevel,y*.86,z*.86)
    profile=[(-y,-z),(y,-z),(y,z),(-y,z)] if not b else [
      (-y+b,-z),(y-b,-z),(y,-z+b),(y,z-b),(y-b,z),(-y+b,z),(-y,z-b),(-y,-z+b)]
    rows=[]
    for i in (0,1):
        q=taper if i else 1
        r=[V(((i-.5)*l,a*q+shift[0]*i,c*q+shift[1]*i)) for a,c in profile]
        rows.append([V(p)+(turn@v if turn is not None else v) for v in r])
    loft(rows,m)
def rod(a,b,r,m,n=6,r2=None,soft=False):
    a,b=V(a),V(b)
    ax=(b-a).normalized()
    side=ax.orthogonal().normalized()
    up=ax.cross(side)
    loop=[side*cos(i*tau/n)+up*sin(i*tau/n) for i in range(n)]
    loft([[a+v*r for v in loop],[b+v*(r if r2 is None else r2) for v in loop]],m,True,soft)
def disc(p,axis,width,r,m,n=16,r2=None):
    rod(V(p)-axis*width*.5,V(p)+axis*width*.5,r,m,n,r2)
def bar(a,b,w,m,h=None):
    delta=V(b)-V(a)
    box((V(a)+V(b))*.5,(delta.length,w,h or w),m,turn=delta.to_track_quat('X','Z').to_matrix())
def circle(x,r,width,m,n=48,steps=6,centre=(0,0)):
    rows=[]
    # Tangent along angular direction. X cross radial = tangent.
    for i in range(n+1):
        radial=V((0,cos(tau*i/n),sin(tau*i/n)))
        rows.append([V((x,*centre))+radial*(r+width*sin(tau*k/steps))+X*width*cos(tau*k/steps) for k in range(steps)])
    loft(rows,m,False,True)
def panel(p,d,m,accent=False):
    x,y,z=p
    l,w,h=d
    box(p,d,m,.05)
    for j in range(2 if l>1 else 1):
        box((x+u(-.32,.32)*l,y+u(-.3,.3)*w,z+h*.5+.012),(u(.08,.29)*l,.11*w,.027),pick((C,G,D,m)))
    if accent:
        box((x+l*.32,y,z+h*.5+.006),(.057,w*.93,.015),pick((S,A)))
def field(x1,x2,y,z,w,count,m):
    step=(x2-x1)/count
    for i in range(count):
        panel((x1+step*(i+.5),y,z),(step-.042,w,u(.08,.17)),pick((m,m,m,G,C)),i==1)
def clutter(x1,x2,y,z,h,n):
    for _ in range(n):
        x=u(x1,x2)
        size=u(.1,.5)
        box((x,y,z+u(-.45,.45)*h),(u(.15,.74),size,u(.05,.24)),pick((C,D,K,G,R)))
def girder(a,b,delta,n,w=.066):
    a,b,d=V(a),V(b),V(delta)
    step=(b-a)/n
    for side in (0,1):
        bar(a+side*d,b+side*d,w*1.5,G)
    for j in range(n):
        p=a+step*j
        bar(p,p+d,w,C)
        bar(p+d*(j%2),p+step+d*((j+1)%2),w,S)
    bar(b,b+d,w,C)
def marker(x,y,z,mat=L):
    box((x,y,z),(.19,.115,.088),K)
    box((x,y,z+.046),(.123,.103,.045),mat)
def motor(x,y,z,r,m=G):
    # Bell rim points aft, mount is two radii forward.
    p=V((x,y,z))
    for a,b,w,k in [(.94,1.65,.75,D),(1.46,1.02,.84,m),(.53,.25,r*0+.68,K),(.13,.16,.94,C),(.03,.079,.99,G)]:
        disc(p+X*a*r,X,b*r,w*r,k,16)
    for i in range(5):
        disc(p+X*(.8+.22*i)*r,X,.084*r,.896*r,pick((C,m,G)),16)
    for i in range(10):
        q=p+rot(tau*i/10)@Y*.86*r
        rod(q+X*.72*r,q+X*1.94*r,.066*r,pick((R,G,C)),5)
    for i in range(3):
        disc(p+X*(.012-i*.012)*r,X,.021*r,r*(.86-i*.14),(D,R,K)[i],16)
    disc(p-X*.029*r,X,.018*r,r*.38,D)
def mast(p,height):
    p=V(p)
    for j in range(4):
        q=p+Z*j*height*.25
        rod(q,q+Z*height*.25,.028*(4-j),pick((S,G,C)))
        if j in (1,3):
            rod(q-Y*.4,q+Y*.4,.043,G)
            box(q,(.19,.19,.18),D)
    marker(*(p+Z*height),W)
def bridge(x,y,z,w,m):
    for j,(a,b) in enumerate(((1,.42),(.69,.48),(.88,.23),(.81,.26))):
        box((x-.14*j,y,z+b/2),(w*a*1.2,w*a,b),m if j!=2 else K,.12,taper=.84)
        if j==2:
            for k in range(-3,4):
                box((x-.14*j+w*a*.6,y+k*w*.083,z+b*.5),(.04,.089,.053),L if k%2 else G)
        z+=b*.78
    mast((x-.75,y-.22*w,z),1.23)
    mast((x-.75,y+.22*w,z),.74)
    box((x-.34,y,z),(.7,.63,.17),G,.05)
    for s in signs:
        for k in range(5):
            box((x-.66+w*(k-2)*.129,y+.315*w*s,z-.032),(.084*w,.131*w,.094),G if k%3==0 else C,.017)
            box((x-.24+w*(k-2)*.124,y+.419*w*s,z-.27),(.068*w,.031,.054),L if k==1 else G)
        rod((x-.53*w,y+s*.36*w,z+.064),(x+.18*w,y+s*.36*w,z+.064),.022,S)
def generated(x,y,z,stations,m,turrets=(),asym=.12):
    v,f,ids=generate_spaceship(rng.randrange(100000),stations,m,G,K,turrets,asym)
    add([V(a)+V((x,y,z)) for a in v],f,ids)

def dreadnought():
    generated(0,0,0,[(-10,5,2.9,0,0),(-8,6.8,3.6,0,0),(-6,6.8,3.6,0,4),(-3,6.5,3.3,0,0),(-1,5,2.8,0,0),(2,4.4,2.2,0,0),(4,3,1.9,0,3)],C,(2,3,4))
    bridge(-6.9,0,1.75,2.7,C)
    for s in signs:
        y=s*2.43
        generated(0,y,-.08,[(-8,2.64,3.16,0,0),(-5,3.05,3.56,0,0),(-3,3.05,3.56,0,3),(1,2.97,2.61,0,0),(4,2.97,2.61,0,4),(8,2.58,2.16,0,0),(11.8,2.32,1.45,-.16,0)],C,(3,5),.06)
        for z in (-.82,.82):
            motor(-11.43,s*1.57,z,.87,C)
        motor(-11.9,s*3.04,0,.77)
        for j in range(3):
            nasa(GW,5,(-8.3+j*1.53,y,0),(.43,3.72,3.86),G)
        for a,b,w,h1,h2 in [(-9,-5,3.3,1.71,1.96),(-4.9,1.5,3.1,1.94,1.32),(1.6,6,2.96,1.31,1.2),(6.13,11.66,2.68,1.18,.57)]:
            for j in range(4):
                l=(b-a)/4
                x=a+(j+.5)*l
                h=h1+(h2-h1)*(j+.5)/4
                for k in signs:
                    box((x,y,k*(h-.38)-.07),(l-.05,w,.92),pick((C,C,C,N)),.31,shift=(0,k*(h2-h1)/4))
                panel((x,y+.55*s,h-.035),(l*.87,.59,.12),C,j==0)
            clutter(a,b,y+s*(w*.5-.047),-.06,.86,30)
            for z in (-.3,.2):
                rod((a,y+s*w*.51,z),(b,y+s*w*.51,z),.051,G)
        for z in (-.42,.23):
            box((11.63,y,z),(1.96,1.67,.42),C,.14,taper=.88)
            box((12.61,y,z),(.035,1.25,.19),K)
        marker(12.2,y+s*.59,.45,W)
        for x in (-8.12,-7.86,-5.91,-5.65,-4.41,-2.73,-2.49,-.44,.12,2.44,2.73,4.18,6.6,7.33):
            for k in signs:
                box((x,y+s*1.51,k*.62),(.133,.21,.53),C,.051)
            box((x,y+s*1.59,0),(.088,.082,.88),G)
        for x,z in ((-8,1.88),(-5.6,1.94),(-2.1,1.72),(.35,1.52),(3.81,1.32),(6.52,1.21)):
            for j in range(5):
                box((x+j*.167,y-s*.57,z),(.105,.61,.081),K)
            box((x-.15,y-s*.55,z),(.085,.78,.08),G)
    for j in range(8):
        box((-8+j*.37,0,-1.71),(.14,4.9,.29),G,.09)

def carrier():
    generated(0,0,0,[(-10,3.6,2.2,0,0),(-7,4.3,2.6,0,0),(-4,4.3,2.6,0,4),(1,3,1.65,0,0),(6,3,1.65,0,5),(9,2.3,1.3,0,0)],G)
    nasa(GW,16,(8.6,0,0),(4.45,2.62,2.64),G)
    nasa(GW,3,(10.85,0,0),(.7,2.2,2.16),C)
    bridge(-4.3,-.28,1.26,2.6,G)
    for s in signs:
        y=s*3.36
        motor(-11.4,s*1.06,0,1)
        motor(-10.9,y,0,.8)
        for x in (-7,-1,5,8):
            girder((x,0,-.51),(x,y,-.51),(0,0,1),4,.09)
        nasa(ISS,476,(.75,y,0),(19.9,1.86,1.62),G,(0,2,1))
        box((.51,y,0),(20.2,1.21,1.11),D,.21)
        for k in signs:
            box((.55,y,k*.76),(20.9,2.34,.29),C,.12)
            girder((-9.5,y+1.05*k,-.66),(10.83,y+1.05*k,-.66),(0,0,1.32),20)
        field(-9.8,10.91,y,.96,2.26,14,G)
        for j in range(3):
            x=-7.8+j*4.41
            angle=-s*.33
            q=V((x,y+s*3.69,.15))
            turn=rot(angle,'Z')
            nasa(ISS,470,q,(3.33,6.82,.42),N,(0,1,2),turn)
            for k in signs:
                end=q+turn@V((1.64*k,s*3.4,0))
                rod(q+turn@V((1.64*k,-s*3.4,0)),end,.073,G)
                marker(*end,W)
            for k in range(8):
                box(q+turn@V((0,(k-3.5)*.81,.21)),(3.19,.745,.092),pick((N,D,K,D)),turn=turn)
        marker(10.77,y,.99)

def ring(x,r,width,heavy):
    for dx in (-.45,.45):
        circle(x+dx*width,r,width*.28,G,56)
        circle(x+dx*width,r-.33*width,width*.124,R,56)
    circle(x,r,width*.46,D,64,8)
    count=40 if heavy else 32
    for i in range(count):
        t=i*tau/count
        p=V((x,r*cos(t),r*sin(t)))
        q=rot(t)
        box(p,(width*1.49,width,tau*r/count*.91),pick((G,G,C,S) if heavy else (N,N,G,C)),.12,turn=q)
        box(p+q@Y*.5*width,(width*.99,.14,tau*r/count*.71),pick((D,N,C)),turn=q)
        if i%4==0:
            box(p+X*width*.75,(.077,width*.74,.13),A,turn=q)
            box(p+X*(width*.75+.042),(.04,width*.27,.074),W,turn=q)
        if i%(5 if heavy else 8)==0:
            girder((x-.39,0,0),p-X*.39,(.78,0,0),5,.069)
            bar((x,0,0),p,.26,C,.26)
            box(p-q@Y*.63*width,(width*1.15,width*.52,.69),G,.12,turn=q)

def cruiser():
    ring(-8.14,4.99,.58,False)
    generated(0,0,0,[(-9.5,2.7,2.1,0,0),(-7,2.7,2.1,0,4),(-4,3.1,2.59,0,0),(-1,3.1,2.59,0,2),(4,2,1.78,0,0),(10,1.34,1.1,0,0),(12.2,.6,.57,0,0)],N,(3,))
    motor(-11,0,0,1.28,N)
    bridge(-3.2,0,1.2,1.74,N)
    for s in signs:
        # Swept plate banks converge at the prow.
        for i in range(6):
            y=s*(1.23+i*.91)
            a=-6+.43*i
            b=11.32-i*2.61
            h=1.91-i*.241
            box(((a+b)/2,y,0),(b-a,1.38,h),N,.22,taper=.52)
            for j in range(5):
                l=(b-a)/5
                x=a+(j+.5)*l
                z=h*.5*(1-.48*(j+.5)/5)
                for k in signs:
                    box((x,y,z*k),(l-.038,1.05,.155),pick((N,N,N,C)),.041,shift=(0,-.047*h*k))
                panel((x,y,z+.106),(l*.8,.641,.085),pick((N,N,C)),j==1)
                clutter(x-l*.41,x+l*.41,y+s*.62,0,.45*h,8)
            rod((a,y+s*.6,0),(b+.33,y+s*.6,0),.084,G)
            marker(b,y,.29*h)
        for i in range(4):
            box((6.99+i*.86,s*.62,.46),(.7,.43,.51),N,.1)
        for i in range(8):
            box((-5+i*.315,2.43*s,1.0),(.175,1.25,.13),D)

def tanker():
    for i in range(4):
        x=(i-1.5)*3.81
        rows=[]
        for j in range(21):
            a=-pi*.5+pi*j/20
            rows.append([(x+1.835*sin(a),1.835*cos(a)*cos(tau*k/32),1.835*cos(a)*sin(tau*k/32)) for k in range(32)])
        loft(rows,S,False,True)
        for j in (-1,0,1):
            circle(x+j*.97,1.835 if not j else 1.558,.045 if j else .062,G if j else C,32,5)
        for s in signs:
            disc((x,0,s*1.82),Z,.135,.32,C)
            disc((x,0,s*1.92),Z,.102,.23,R)
    for s in signs:
        for z in (-1.38,1.38):
            bar((-8,s*1.63,z),(8,s*1.63,z),.173,G)
            rod((-8,s*1.42,z),(8,s*1.42,z),.116,R,8)
        girder((-7.72,s*2.01,-.28),(7.72,s*2.01,-.28),(0,0,.56),20,.046)
        girder((-7.72,-.46,s*2.08),(7.72,-.46,s*2.08),(0,.92,0),15,.068)
        for i in range(4):
            x=(i-2)*3.81
            bar((x,1.63*s,-1.38),(x+3.81,1.63*s,1.38),.098,G)
        for z in (-1,1):
            motor(-11.96,s*1.23,z*1.09,1.06)
        panel((8.93,s*.97,1.53),(2.45,.71,.24),G)
        clutter(8,11.2,s*1.4,0,1.67,36)
        for j in range(2):
            rod((8,s*1.56,-.64+j*.56),(11.02,s*1.56,-.64+j*.56),.131,C,10)
    for i in range(5):
        x=(i-2)*3.81
        for k in range(8):
            p=rot((k+.5)*pi/4)@Y*2.19
            bar(X*x+p,X*x+rot(pi/4)@p,.14,G)
            box(X*x+p,(.28,.19,.21),C)
    for x in (-8.41,8.41):
        box((x,0,0),(1.38,4.2,4.22),C,.97)
        for j in range(3):
            box((x-.55+.5*j,0,0),(.24,4.38,4.38),G,1)
    generated(0,0,0,[(8,3.39,3,0,0),(9.3,3.39,3,0,3),(10.45,2.76,2.33,.17,0),(11.92,2.51,2.18,.17,0)],G)
    nasa(GW,3,(12.06,0,.14),(.45,1.92,1.91),C)
    nasa(GW,16,(-9.22,0,0),(2.35,3.15,3.15),G)
    bridge(10.3,0,1.18,1.49,C)

def frigate():
    generated(0,0,0,[(-7.81,3.1,2.44,0,0),(-6,3.1,2.44,0,3),(-3,4.51,3.4,.15,0),(-1,4.51,3.4,.15,3),(1,4.22,3.11,.1,0),(3,2.53,2,0,0),(5,2.53,2,0,4),(8,1.46,1,0,0)],N,(4,),.32)
    for s in signs:
        motor(-9.2,s*.89,0,.93,N)
        clutter(-5.7,1,s*2.18,0,1.89,42)
        field(-7,-4,s*.72,1.43,1.22,4,N)
        rod((6,.44*s,.23),(9.9,.44*s,.23),.074,G)
        rod((8.2,.44*s,.23),(10.6,.44*s,.23),.037,S)
    nasa('Juno',4,(-3.15,-2.04,-.1),(2.4,2.32,2.61),C)
    bridge(-4.52,.12,1.6,1.97,N)
    mast((-4.36,-.5,2.59),3.46)
    mast((-2.5,0,-5.6),4.18)
    girder((-2.41,-.46,-4.81),(-2.41,-.46,-1.11),(0,.92,0),6)
    girder((-1.61,-1,1),(-1.61,-1,3.19),(1.51,0,0),3)
    centre=V((-.83,-1,3.29))
    axis=V((.83,-.14,.57)).normalized()
    turn=axis.to_track_quat('Z','Y').to_matrix()
    nasa('DSN_70m',1,centre,(5.81,5.81,1.05),S,(0,2,1),turn)
    for i in (2,3):
        nasa('DSN_70m',i,centre-axis*(.379 if i==2 else .37),(3.036,3.036,.294),G,(0,2,1),turn)
    nasa('DSN_70m',4,centre+axis*.85,(1.26,2.41,2.395),G,(0,2,1),turn)
    nasa('DSN_70m',0,centre+axis*.38,(.47,.47,1.33),C,(0,2,1),turn)
    for i in range(18):
        q=turn@(rot(i*tau/18,'Z')@X)
        rod(centre-axis*.65,centre+axis*.47+q*2.85,.055,C)
    for s in signs:
        girder((.34,1.23*s,-.54),(.34,s*4.81,-.54),(0,0,.94),6)
        end=V((.34,4.8*s,.37))
        nasa('Juno',2,end,(2.17,2.17,.51),G,rot=turn)
        rod(end,end+axis*.85,.057,C)
        mast((.28,3.5*s,.3),1.17 if s<0 else 2.6)
    for j in range(4):
        box((4.27+j*.4,-1.15,0),(.17,.72,1.59),G,.061)
    for s in signs:
        for j in range(6):
            x=1.41+.51*j
            box((x,s*1.26,.21),(.428,.53,1.64),C if j%2 else N,.13)
            rod((x,s*1.53,-.37),(x,s*1.53,.76),.054,G)
        for j in range(9):
            rod((-4.73,s*1.98,-.68+j*.14),(-1.08,s*1.98,-.68+j*.14),.044,G)
    nasa(GW,5,(7.68,0,0),(.73,1.68,1.6),G)
    marker(9.91,-.44,.27)

def destroyer():
    generated(0,0,0,[(-9,4.4,3.14,0,0),(-7,4.4,3.14,0,3),(-5,2.39,2,0,0),(-1,2.39,2,0,6),(2,1.97,1.75,0,0),(5,1.97,1.75,0,4),(7,3.41,2.42,0,0),(9.52,3.56,2.71,0,0)],C,(3,6))
    bridge(-6.62,0,1.48,2.29,C)
    for s in signs:
        for k in signs:
            motor(-11.6,s*1.48,k*1.17,1.14,C)
            box((-8.25,s*1.58,k*1.16),(3.14,2.29,2.33),C,.54,taper=.74)
            rod((-7.45,s*1.17,k*.72),(6.42,s*1.17,k*.72),.151,G,8)
        girder((-6,s*1.24,-.56),(6,s*1.24,-.56),(0,0,1.12),14)
        clutter(-5.8,5,s*1.25,0,1,68)
        field(-5,5,s*.49,1,.83,11,C)
        for j in range(4):
            y=(1.29+j*1.44)*s
            box((7.33,y,0),(4.06,1.94,2.56),D,.45)
            for k in signs:
                box((7.03,y,k*.96),(4.06,1.41,1.31),pick((C,C,G)),.35,taper=.86)
            panel((7.02,y,1.64),(3.51,1.3,.13),C,True)
            clutter(5.1,9,y+.83*s,0,.88,23)
            for i in range(5):
                box((5.94+.26*i,y,1.76),(.14,.73,.088),D)
            for k in signs:
                box((10.33,y,k*.36),(3.37,.57,.33),G,.093,taper=.76)
                box((10.47,y,k*.32),(3.39,.29,.18),K)
            marker(9,y,1.52,W)
        nasa(GW,5,(5.31,s*4.53,0),(.36,2.67,2.69),G)
        box((8.18,s*6.37,0),(5.1,.93,2.52),C,.28,taper=.74)
        for k in range(3):
            rod((6.13,6.81*s,.4*k-.4),(10.34,6.81*s,.4*k-.4),.087,G)
        marker(9.8,6.37*s,1.02)
        for j in range(6):
            x=-9.55+.47*j
            box((x,s*1.54,2.19),(.38,1.78,.23),C if j%3 else G,.082)
            box((x,s*2.69,1.11),(.394,.18,1.55),C if j%3 else G,.074)
            box((x,s*2.793,1.13),(.29,.068,.94),D)
            box((x,s*2.69,-1.11),(.39,.18,1.54),C,.063)
        for j in range(4):
            rod((-9.86,s*2.69,-.42+.21*j),(-6,s*2.69,-.42+.21*j),.07,G)
        for j in range(12):
            box((6.41+.29*j,6.84*s,0),(.175,.12,1.44),D if j%2 else C)
            box((6.41+.29*j,6.91*s,.45),(.149,.099,.28),G)

def tender():
    for s in signs:
        y=3.94*s
        generated(0,y,-.5,[(-9.66,2.94,2.68,0,0),(-7,3.31,2.81,0,0),(-4,3.31,2.81,0,4),(0,2.83,2.33,0,0),(4,2.83,2.33,0,6),(8,2.55,2.31,0,0),(11,2.55,2.31,0,4)],G)
        motor(-11.71,y,-.51,1.39)
        nasa(GW,3,(11.18,y,-.52),(.77,2.55,2.47),C)
        field(-9.28,11,y,.86,2.31,15,G)
        clutter(-9.76,10.44,y+1.38*s,-.46,1.65,93)
        for i in range(3):
            y1=y+s*(1.39+i*.11)
            z=-1.16+i*.44
            rod((-9.62,y1,z),(10.21,y1,z),.141,(R,G,C)[i],8)
            for j in range(8):
                disc((-8.9+2.54*j,y1,z),X,.15,.18,G,8)
        for j in range(4):
            x=-6.5+j*4.51
            bar((x,y,1),(x,y-s*.48,3.38),.36,C)
            bar((x+1.23,y,.89),(x,y-s*.48,3.38),.159,G)
            box((x,y,1.16),(1.23,1.48,.46),A,.11)
            rod((x,y,1.13),(x,y*.81,3.63),.105,R)
            marker(x,y,1.43,W)
        girder((-6.53,y-s*.48,2.8),(7.06,y-s*.48,2.8),(0,0,1.12),14,.087)
        marker(10.96,y,1.03)
    for j in range(4):
        x=-6.5+j*4.51
        for k in signs:
            girder((x+k*.54,-3.54,2.84),(x+k*.54,3.54,2.84),(0,0,1.14),8,.082)
        girder((x-.54,-3.54,3.98),(x-.54,3.54,3.98),(1.08,0,0),8,.069)
        y=u(-2,2)
        box((x,y,2.71),(1.21,.94,.53),C,.17)
        for k in signs:
            rod((x+k*.21,y,2.61),(x+k*.21,y,.61),.043,G)
        box((x,y,.58),(.75,.32,.39),A,.09)
    bridge(-8,-4,1,1.64,G)

def command():
    ring(.54,5.4,1.55,True)
    generated(0,0,0,[(-10.11,3.81,3.21,0,0),(-7.2,3.81,3.21,0,4),(-5,2.47,2,0,0),(4,2.47,2,0,9),(7,3.34,2.78,0,0),(9,3.34,2.78,0,4),(11.39,2.79,2.14,0,0)],G,(1,))
    for s in signs:
        motor(-12.34,s*1.01,0,1.08)
        girder((-7,s*1.28,-.77),(6,s*1.28,-.77),(0,0,1.54),14,.094)
        clutter(5.49,11.13,s*1.65,0,1.66,58)
        for j in range(3):
            box((-8.87+j*.76,s*1.92,0),(.59,1.15,2.69),C,.24)
            box((7.13+j*.76,s*1.63,-.13),(.61,.91,2.21),N,.17)
        field(-10,-6.61,s*.77,1.55,1.47,5,G)
        marker(10.97,s*1.17,1.06)
    nasa(GW,16,(10.32,0,0),(3.89,3.21,3.04),G)
    nasa(GW,5,(12.23,0,0),(.51,2.2,2.21),C)
    box((7,0,1.83),(3.19,2.53,1.86),N,.41,taper=.76)
    bridge(7,0,2.52,3.11,G)
    mast((6.47,0,3.65),2.03)

def wreck(original,sign):
    mesh=original.objects[0].data
    bm=bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),
       plane_co=(0,0,0),plane_no=(1,-.13,.17),clear_inner=sign>0,clear_outer=sign<0)
    bm.verts.index_update()
    add([v.co.copy() for v in bm.verts],[[v.index for v in f.verts] for f in bm.faces],[f.material_index for f in bm.faces])
    bm.free()
    for j in range(90):
        y,z=u(-3.67,3.67),u(-1.26,1.26)
        p=V((.13*y-.17*z,y,z))
        q=p+V((-sign*u(.24,1.51),u(-.58,.58),u(-.45,.45)))
        a=p+X*sign*.84
        bar(a,p,u(.07,.21),pick((C,G,K,D)))
        bar(p,q,u(.059,.148),pick((C,R,D,K)))
        if j%3==0:
            bar(q,q.lerp(p,.34),.119,F)
        if j%4==0:
            bar(p,q,.029,R,.37)
    for j in range(38):
        p=V((0,u(-3.36,3.36),u(-1,1)))
        box(p+X*sign*.29,(u(.5,1.53),u(.32,.86),u(.17,.66)),pick((D,K,R)),.08,rot(u(-1,1)))

def finish(name):
    v=np.array(verts)
    v-=(v.max(0)+v.min(0))/2
    me=bpy.data.meshes.new(name)
    me.from_pydata(v.tolist(),[],faces)
    for m in mats:
        me.materials.append(m)
    me.polygons.foreach_set('material_index',np.array(slots,dtype='i4'))
    me.polygons.foreach_set('use_smooth',np.array(smooth,dtype=bool))
    me.validate()
    me.update()
    uv=me.uv_layers.new(name='Hull UV')
    # Project at constant physical scale. Dominant axis selects projection per face.
    normal=np.empty(3*len(me.polygons),'f')
    me.polygons.foreach_get('normal',normal)
    axes=np.abs(normal.reshape(-1,3)).argmax(1)
    idx=np.empty(len(me.loops),'i4')
    me.loops.foreach_get('vertex_index',idx)
    ax=np.repeat(axes,[p.loop_total for p in me.polygons])
    coords=np.column_stack([v[idx,(ax+1)%3],v[idx,(ax+2)%3]])/3.18
    uv.data.foreach_set('uv',coords.astype('f').ravel())
    obj=bpy.data.objects.new(name[6:],me)
    c=bpy.data.collections.new(name)
    c.objects.link(obj)
    c.use_fake_user=True
    c['forward']='+X'
    c['triangles']=len(me.loop_triangles)
    c['credit']='Michael Davies, SpaceshipGenerator (modified), CC BY 3.0 | NASA 3D Resources | Poly Haven CC0'
    print('META',name, v.min(0).round(5),v.max(0).round(5),len(me.loop_triangles),flush=True)
    return c

ships=[]
for i,(name,build) in enumerate(zip(['DREADNOUGHT','TRUSS_CARRIER','RING_CRUISER','SPHERE_TANKER','SENSOR_FRIGATE','HAMMERHEAD_DESTROYER','CATAMARAN_TENDER','CENTRIFUGE_COMMAND'],
    [dreadnought,carrier,cruiser,tanker,frigate,destroyer,tender,command]),1):
    reset()
    build()
    ships.append(finish(f'CLASS_{i:02}_{name}'))
for suffix,side in [('A',1),('B',-1)]:
    reset()
    wreck(ships[0],side)
    finish('CLASS_WRECK_HALF_'+suffix)

credits=bpy.data.texts.new('CREDITS')
credits.use_fake_user=True
credits.write("""Generated geometry adapted from SpaceshipGenerator by Michael Davies, CC BY 3.0
https://github.com/a1studmuffin/SpaceshipGenerator
https://creativecommons.org/licenses/by/3.0/
Changes include custom hull sections, detailing, assembly and wreck cuts.
NASA 3D Resources: ISS IGOAL, DSN 70m, Gateway Core, Juno A (extracted components, adapted).
https://github.com/nasa/NASA-3D-Resources
Textures: Poly Haven (CC0), metal_plate_02, metal_grate_rusty, blue_metal_plate, rusty_metal_02.
""")
preview='--preview' in sys.argv
def link_object(name,data=None):
    o=bpy.data.objects.new(name,data)
    scene.collection.objects.link(o)
    return o
def sun(direction,energy,color,angle):
    lamp=bpy.data.lights.new('Sun','SUN')
    lamp.energy=energy
    lamp.color=color
    lamp.angle=angle
    obj=link_object('Sun',lamp)
    obj.rotation_euler=(-V(direction)).to_track_quat('-Z','Y').to_euler()

scene.world=bpy.data.worlds.new('Vacuum')
scene.world.use_nodes=True
bg=scene.world.node_tree.nodes.get('Background')
bg.inputs[0].default_value=(.12,.15,.21,1)
bg.inputs[1].default_value=.35
nodes=scene.world.node_tree.nodes
mix=nodes.new('ShaderNodeMixRGB')
mix.inputs[1].default_value=(.12,.15,.21,1)
mix.inputs[2].default_value=(.004,.008,.016,1)
scene.world.node_tree.links.new(nodes.new('ShaderNodeLightPath').outputs[0],mix.inputs[0])
scene.world.node_tree.links.new(mix.outputs[0],bg.inputs[0])
sun((-.77,.25,1),9.8,(1,.94,.84),.041)
sun((.31,-1,-.63),1.08,(1,.61,.37),.54)
sun((.73,-.61,.51),3.17,(.67,.81,1),.19)
scene.camera=cam=link_object('Survey',bpy.data.cameras.new('Survey'))
cam.data.type='ORTHO'
cam.data.ortho_scale=96
cam.data.clip_end=300
cam.location=(0,0,108)
white=metal('Lettering',(.59,.68,.76),None,0,1)
gold=metal('Index',(.91,.49,.19),None,0,1)
def caption(x,y,label,mat,size):
    font=bpy.data.curves.new('Name','FONT')
    font.body=label
    font.size=size
    font.space_character=1.18
    font.align_y='CENTER'
    font.materials.append(mats[mat])
    obj=link_object(label,font)
    obj.location=(x,y,38)
    obj.visible_shadow=False

for i,c in enumerate(ships):
    q=V((.66,-1,.59)).to_track_quat('Z','Y').inverted()
    inst=link_object(c.name)
    inst.instance_type='COLLECTION'
    inst.instance_collection=c
    inst.rotation_euler=q.to_euler()
    vv=np.array([tuple(q@v.co) for v in c.objects[0].data.vertices])
    lo,hi=vv.min(0),vv.max(0)
    factor=min(21.48/(hi-lo)[0],14.45/(hi-lo)[1])
    inst.scale=(factor,)*3
    x,y=(i%4-1.5)*24,(.5-i//4)*20.1
    inst.location=V((x,y+1,0))-V((hi+lo)*.5)*factor
    caption(x-10.52,y-8.15,f'{i+1:02}',gold,.91)
    caption(x-8.65,y-8.15,c.name[9:].replace('_',' '),white,.87)

scene.render.engine='CYCLES'
prefs=bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type='OPTIX'
prefs.refresh_devices()
for device in prefs.devices:
    device.use=device.type=='OPTIX'
    print(device.name,device.type,device.use)
assert any(d.use for d in prefs.devices)
scene.cycles.device='GPU'
scene.cycles.samples=8 if preview else 64
scene.cycles.use_adaptive_sampling=False
scene.cycles.use_denoising=True
scene.cycles.denoiser='OPENIMAGEDENOISE'
scene.cycles.max_bounces=4
scene.view_settings.view_transform='AgX'
scene.view_settings.look='AgX - Medium High Contrast'
scene.render.resolution_x=1920
scene.render.resolution_y=804
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='JPEG'
scene.render.image_settings.quality=97
scene.render.filepath=str(ROOT/'kitbash'/'01_fleet_8classes_lineup.jpg')
if not preview:
    bpy.ops.file.pack_all()
    output=ROOT/'fleet_classes_v2.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(output),compress=True)
    print('SAVED',output.stat().st_size,'packed',sum(bool(im.packed_file) for im in bpy.data.images),flush=True)
bpy.ops.render.render(write_still=True)
