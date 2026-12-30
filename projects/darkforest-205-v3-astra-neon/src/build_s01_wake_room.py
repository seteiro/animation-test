"""Build S01 in Blender 4.3.2 -b --python-exit-code 1 -P src/build_s01_wake_room.py -- --verify
Pass a blend as input and --verify to audit it without rebuilding. --render-mode exr bypasses film print.
"""
import sys, math, subprocess, os, random, argparse, shutil, json
from pathlib import Path
from math import cos, sin, pi, tau, radians

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output'
ASSETS=ROOT/'assets/s01'

def draw_displays():
    from PIL import Image, ImageDraw, ImageFont
    ASSETS.mkdir(parents=True,exist_ok=True)
    for name in ('grain.png','grain_b.png'):
        Image.effect_noise((1920,804),54).save(ASSETS/name)
    for k in range(2):
        im=Image.new('RGBA',(2048,1024))
        d=ImageDraw.Draw(im)
        ice=(181,238,255,249)
        dim=(138,217,255,141)
        white=(242,252,255,255)
        faint=(123,199,246,69)
        def label(x,y,t,size,c=ice,cn=False):
            f='/System/Library/Fonts/'+('STHeiti Light.ttc' if cn else 'Supplemental/Arial.ttf')
            d.text((x,y),t,font=ImageFont.truetype(f,size),fill=c,anchor='lt')
        d.rounded_rectangle((7,7,2040,1016),48,(9,38,62,151 if k else 92),dim,6)
        d.rounded_rectangle((26,26,2021,997),36,None,faint,2)
        for y in [49,966]:
            d.line((68,y,245,y),white,8)
            d.line((1798,y,1977,y),ice,8)
        label(85,94,['N L C    /    07.14.03      +      RECOVERY SUITE','N L C    /    CLINICAL     +     STATUS'][k],43)
        for i in range(13):
            d.rectangle((1550+i*32,97,1566+i*32,128),ice if i<10 else faint)
        label(84,218,['危机纪元 205 年 · 亚洲地下新生活城','07树 · 14枝 · 03叶'][k],104 if not k else 135,white,True)
        label(89,398,['CRISIS ERA 205  ·  NEW LIFE CITY','HIBERNATION COMPLETE  ·  185 YEARS ELAPSED'][k],68,ice)
        d.line((83,517,1967,517),dim,3)
        for i in range(44):
            x=90+i*30
            d.line((x,608,x,873),faint,2)
        for i in range(10):
            d.line((90,610+i*29,1380,610+i*29),faint,2)
        for j in range(3):
            pts=[]
            for x in range(1290):
                u=(x%303)/303
                y=(.14*sin(.023*x)+.08*cos(.037*x)+.38*sin(.007*x+j*.72) if not k else
                    sum(v*math.exp(-((u-t)/r)**2) for v,t,r in [(.16,.16,.046),(-.19,.37,.024),(.83,.424,.017),(-.35,.47,.02),(.21,.68,.07)]))
                pts.append((90+x,744+j*9-133*y))
            d.line(pts,[white,dim,faint][j],5-j)
        for t in range(60):
            a=t*tau/60
            d.line([(1697+r*cos(a),746+r*sin(a)) for r in (149 if t%5 else 136,164)],dim,4)
        d.arc((1572,621,1822,871),-90,209,ice,8)
        label(1619,708,['21°','72'][k],96,white)
        label(93,901,['ENVIRONMENT    /    AIR    +    101.3 kPa','ECG    /    SINUS RHYTHM     +    BPM'][k],36,dim)
        im.save(ASSETS/('panel%d.png'%k))

if __name__=='__main__' and '--draw-displays' in sys.argv:
    draw_displays()
    sys.exit()

import bpy
import numpy as np
sys.path[:0]=[str(ROOT/'src'),str(ROOT.parent/'shared_kit/nvidia')]
from build_ue_arch_kit import Parts, V, Z, ring, loop, radial, bridge, leaf
from fitout import wear
import film_spec as spec
SHOT=spec.SHOT_MAP['S01']
BLEND=OUT/'s01_wake_room.blend'
random.seed(spec.SEED)
rnd=random.uniform

def animate(owner,key,keys):
    for f,v in keys:
        setattr(owner,key,v)
        owner.keyframe_insert(key,frame=f)
    anim=owner.id_data.animation_data
    if hasattr(anim,'action_slot') and not anim.action_slot and anim.action.slots:
        anim.action_slot=anim.action.slots[0]

def mat(name,color,rough=.45,metal=0,glow=0,brush=False,texture=False):
    m=bpy.data.materials.new(name)
    m.diffuse_color=(*color,1)
    m.use_nodes=True
    tree=m.node_tree
    n,L=tree.nodes.new,tree.links.new
    bs=tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value=(*color,1)
    bs.inputs['Roughness'].default_value=rough
    bs.inputs['Metallic'].default_value=metal
    if glow:
        bs.inputs['Emission Color'].default_value=(*color,1)
        bs.inputs['Emission Strength'].default_value=glow
    if brush or texture:
        tex=n('ShaderNodeTexCoord')
        mul=n('ShaderNodeVectorMath')
        mul.operation='MULTIPLY'
        mul.inputs[1].default_value=(16,1270,540) if brush else (27,27,35)
        L(tex.outputs['Object'],mul.inputs[0])
        noise=n('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value=1
        noise.inputs['Detail'].default_value=4
        L(mul.outputs[0],noise.inputs['Vector'])
        adjust=n('ShaderNodeMapRange')
        adjust.inputs[3].default_value=rough-.127
        adjust.inputs[4].default_value=rough+.127
        L(noise.outputs[0],adjust.inputs[0])
        L(adjust.outputs[0],bs.inputs['Roughness'])
        bump=n('ShaderNodeBump')
        bump.inputs['Strength'].default_value=.18
        bump.inputs['Distance'].default_value=.000072 if brush else .00049
        L(noise.outputs[0],bump.inputs['Height'])
        L(bump.outputs[0],bs.inputs['Normal'])
        if brush:
            bs.inputs['Anisotropic'].default_value=.47
            tangent=n('ShaderNodeTangent')
            tangent.direction_type='RADIAL'
            tangent.axis='Z'
            L(tangent.outputs[0],bs.inputs['Tangent'])
    return m

def floor_scan(m):
    # Remap the local CC0 scan as a satin clear coat, preserving only fine albedo variation.
    prefix='metal_plate_02'
    cache=ROOT.parent/'day4-voight-kampff/assets/polyhaven/textures'/prefix
    tr=m.node_tree
    n,L=tr.nodes.new,tr.links.new
    bs=tr.nodes.get('Principled BSDF')
    uv=n('ShaderNodeVectorMath')
    uv.operation='SCALE'
    uv.inputs['Scale'].default_value=.37
    L(n('ShaderNodeTexCoord').outputs['Object'],uv.inputs[0])
    def scan(ch):
        name=f'{prefix}_{ch}_2k.jpg'
        dest=ASSETS/name
        if not dest.exists():
            shutil.copyfile(cache/name,dest)
        t=n('ShaderNodeTexImage')
        t.image=bpy.data.images.load(str(dest))
        if ch!='diff':
            t.image.colorspace_settings.name='Non-Color'
        L(uv.outputs[0],t.inputs[0])
        return t.outputs[0]
    mix=n('ShaderNodeMixRGB')
    mix.inputs[0].default_value=.046
    mix.inputs[1].default_value=(.325,.369,.396,1)
    L(scan('diff'),mix.inputs[2])
    L(mix.outputs[0],bs.inputs['Base Color'])
    a=n('ShaderNodeMapRange')
    a.inputs[3].default_value=.2
    a.inputs[4].default_value=.37
    L(scan('rough'),a.inputs[0])
    L(a.outputs[0],bs.inputs['Roughness'])
    normal=n('ShaderNodeNormalMap')
    normal.inputs[0].default_value=.088
    L(scan('nor_gl'),normal.inputs[1])
    bump=n('ShaderNodeBump')
    bump.inputs['Strength'].default_value=.18
    bump.inputs['Distance'].default_value=.00041
    L(scan('disp'),bump.inputs['Height'])
    L(normal.outputs[0],bump.inputs['Normal'])
    L(bump.outputs[0],bs.inputs['Normal'])

def glass(name,tint,factor):
    m=mat(name,tint,.083,.31)
    tr=m.node_tree
    n,L=tr.nodes.new,tr.links.new
    mix=n('ShaderNodeMixShader')
    mix.inputs[0].default_value=factor
    trans=n('ShaderNodeBsdfTransparent')
    trans.inputs[0].default_value=(*tint,1)
    L(trans.outputs[0],mix.inputs[1])
    gloss=n('ShaderNodeBsdfAnisotropic')
    gloss.inputs['Roughness'].default_value=.047
    L(gloss.outputs[0],mix.inputs[2])
    L(mix.outputs[0],tr.nodes.get('Material Output').inputs[0])
    return m

def palette():
    global mats
    mats=[mat('Chalk | pressure skin',(.64,.658,.674),.64,texture=True),
          mat('Graphite gaskets',(.027,.039,.051),.39,.35),
          mat('Ti / grain 04',(.42,.482,.529),.31,.82,brush=True),
          mat('Floor | pearl inlay',(.33,.36,.4),.3,.22),
          mat('Cove | 2300K',(1,.317,.104),.42,.08,3.3),
          mat('Aluminium / smoked',(.113,.139,.16),.28,.85,brush=True),
          mat('Baffle | ceramic frost',(.566,.594,.62),.58,texture=True),
          glass('Laminated low iron',(.94,.978,.997),.052),
          wear.material('leather',name='Oyster | nappa',color=(.45,.48,.49),seed=205),
          mat('Locator | cyan',(.24,.81,1),.33,.14,2.3),
          mat('Satin porcelain',(.68,.698,.706),.59,texture=True)]
    floor_scan(mats[3])
    water=mat('Condensate',(.93,.976,1),.088)
    bs=water.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Transmission Weight'].default_value=1
    bs.inputs['IOR'].default_value=1.333
    mats.append(water)

def wall(x):
    return 6.39-.179*(x+1.28)**2

def span(a,b,n):
    return [a+(b-a)*i/n for i in range(n+1)]

def strip(p,points,lo,hi,a,b,m):
    p.section([[(x,y+d,z) for d,z in [(a,lo),(b,lo),(b,hi),(a,hi)]] for x,y in points],m)

def chamber():
    # Oval reveal in developed wall coordinates, wrapping into a curved window.
    p=Parts()
    def arc(a,b,n=64):
        return [(x,wall(x)) for x in span(a,b,n)]
    for lo,hi,a,b,m in [(-.11,.153,-.008,.14,1),(.089,.108,-.019,.019,4),
                        (.128,.18,-.082,.12,5),(.17,.768,-.079,.164,0),
                        (.748,.818,-.085,.04,5),(2.76,3.4,-.066,.19,6)]:
        strip(p,arc(-5,4.6,172),lo,hi,a,b,m)
    # ellipsoidal port end return with laminate, two gasket seats and metal reveal
    mid=1.68
    def reveal(z):
        return -.11-1.27*math.sqrt(max(0,1-((z-mid)/1.08)**2))
    for z,Z2 in [(.766,1.485),(1.491,2.209),(2.214,2.758)]:
        for x1,x2,m in [(-5,-3.185,6),(-3.18,-1.7,0),(-1.695,None,10)]:
            rows=[]
            for h in span(z,Z2,70):
                right=x2 if x2 else reveal(h)-.061
                # Subdivide wide fixed panels below with curved profiles
                rows.append([(x1,wall(x1)-.07,h),(right,wall(right)-.07,h),
                             (right,wall(right)+.11,h),(x1,wall(x1)+.11,h)])
            if x2:
                strip(p,arc(x1,x2,24),z,Z2,-.07,.11,m)
            else:
                p.section(rows,m)
    strip(p,arc(-5,-1.5),.72,2.83,.113,.19,1)
    p.box((-4.8,1.1,1.6),(.22,6,3.5),0)
    p.box((0,-2,1.5),(12,.2,3.7),6)
    p.finish('01  Pressure hull • 07 / 14',mats,.003,segments=3)
    p=Parts()
    for dx,w,y,d,m in [(-.137,.135,-.097,.212,10),(-.013,.036,-.062,.175,5),
                        (.023,.023,-.025,.095,1),(.047,.018,-.038,.07,2)]:
        pts=[]
        for a in span(-.995,.9998,156):
            t=a*pi/2
            x=-.11-1.27*cos(t)
            z=mid+1.08*sin(t)
            pts.append([(x+u*cos(t),wall(x+u*cos(t))+v,z-u*sin(t))
                        for u,v in [(dx,y),(dx+w,y),(dx+w,y+d),(dx,y+d)]])
        p.section(pts,m)
        for s in [-1,1]:
            zz=mid+s*(1.08-dx-w*.5)
            strip(p,arc(-.13,4.4,100),zz-w*.5,zz+w*.5,y,y+d,m)
    for x in [-.085,1.018,2.13,3.3]:
        for w,d,m in [(.046,.052,7),(.014,.085,5)]:
            p.box((x,wall(x)+.043,1.749),(w,d,2.047),m)
        for u in [-.039,.039]:
            p.box((x+u,wall(x+u),1.749),(.007,.022,2.05),1)
    p.finish('02  Rolled reveal • pressure seals',mats,.003)
    p=Parts()
    strip(p,arc(-1.45,4.2,228),.764,2.76,.053,.062,7)
    p.finish('03  Panoramic laminate',mats,.001)
    p=Parts()
    for i in range(1590):
        x=rnd(-1.24,2.6)
        z=.829+.71*random.random()**3.35
        if x<reveal(z)+.07:
            continue
        r=.001+.006*random.random()**3
        h=r*rnd(1,2.42)
        v=V((x,wall(x)+.052,z))
        p.section([[v+V((r*cos(a)*cos(t),r*.68*sin(a)*cos(t),h*sin(t))) for a in loop(7)]
                   for t in [-1.39,-.72,0,.77,1.39]],11)
    p.finish('04  Capillary edge • dew',mats,0)
    p=Parts()
    p.box((0,2,-.062),(11,10,.072),1)
    for j in range(-5,5):
        for k in range(-2,5):
            p.box((1.31*j+.452,k*1.63+.29,-.015),(1.307,1.627,.03),3)
    p.finish('05  Porcelain deck • 3 mm seam',mats,.0018,uv=True)
    p=Parts()
    strip(p,arc(-5,4.25,148),3.11,3.23,-8,.023,1)
    for i in range(-4,5):
        for j in range(4):
            x=i*1.57
            strip(p,arc(x-.782,x+.782,36),2.882,3.12,-1.81*(j+1),-1.81*j-.008,[10,0,6][(i+j)%3])
            for u in [-.61,.61]:
                p.box((x+u,wall(x+u)-.57-1.81*j,2.882),(.087,.012,.006),5)
    for x1,x2 in zip([-4.99,-3.18,-1.69,-.17,1.27,2.87],[-3.18,-1.69,-.17,1.27,2.87,4.59]):
        p.section([[(x,y-.072-.66*(1-cos(t)),2.27+.61*sin(t)) for t in span(0,pi/2,20)]+
                   [(x,y-.73,3.007),(x,y+.087,3.007),(x,y+.087,2.27)]
                   for x,y in arc(x1+.003,x2-.003,28)],0) if x2<=-1.69 else strip(p,arc(x1+.003,x2-.003),2.756,2.94,-.326,.143,0)
    p.finish('06  Vault returns',mats,.005)

def bezier(segments,n=20):
    out=[]
    for a,b,c,d in segments:
        for t in span(0,1,n)[:-1]:
            out.append(V(a)*(1-t)**3+V(b)*3*(1-t)**2*t+V(c)*3*(1-t)*t*t+V(d)*t**3)
    return out+[V(d)]

def furniture():
    edge=bezier([
        [(-2.81,5.85),(-2.81,5.66),(-2.71,5.372),(-2.33,5.37)],
        [(-2.33,5.37),(-1.19,5.36),(-.32,5.33),(-.265,4.91)],
        [(-.265,4.91),(-.21,4.49),(-.405,3.84),(-.214,3.187)],
        [(-.214,3.187),(.074,2.202),(1.244,.874),(2.124,-.634)]],36)
    rows=[]
    # Skin returns below the front bullnose. Develop the edge reveal with the same normals.
    for i,v in enumerate(edge):
        tangent=(edge[min(i+1,len(edge)-1)]-edge[max(0,i-1)]).normalized()
        normal=V((-tangent.y,tangent.x))
        x=-2.81+(4.87*i/(len(edge)-1)) if i<72 else -.375+(i-72)*4.59/72
        back=V((x,wall(x)-.077))
        rows.append((v,normal,back))
    p=Parts()
    p.section([[(*(v+r*n),z) for r,z in [(0,.761),(.004,.744),(.017,.73),(.046,.721),(.099,.712)]]+
               [(*back,.71),(*back,.821)]+[(*(v+r*n),z) for r,z in [(.074,.821),(.035,.821),(.015,.816),(.004,.806),(0,.792)]]
               for v,n,back in rows],2)
    p.finish('07  Formed Ti • cantilever',mats,.002,segments=3)
    p=Parts()
    for u,w,z,m in [(.115,.008,.8212,1),(.127,.002,.8213,6),(.059,.008,.716,5)]:
        p.section([[(*(v+r*n),h) for r,h in [(u,z-.004),(u+w,z-.004),(u+w,z),(u,z)]] for v,n,b in rows],m)
    for x in [-2.42,-1.25,-.38,.55,1.31,2]:
        p.box((x,wall(x)-.223,.677),(.14,.375,.078),2)
    p.finish('08  Desk • isolation joint',mats,.0007)
    p=Parts()
    # Small contact details, induction pad, recessed touch controls and a capped vacuum flask.
    for x,y,w,d in [(-1.45,5.59,.41,.18),(-.85,5.58,.479,.229),(.542,4.04,.313,.146)]:
        p.box((x,y,.837),(w,d,.032),5,-.046)
        p.box((x,y,.856),(w-.022,d-.022,.009),1,-.046)
        p.box((x,y-d*.5,.841),(.041,.006,.004),9)
    for j in range(7):
        x=-1.56+.036*j
        p.rod((x,5.56,.86),(x,5.56,.864),.011,2,24)
    x,y=-1.971,5.591
    p.section([[(x+u,y+v,z) for u,v,z in ring(r,z,48)] for z,r in
               [(.821,.05),(.827,.059),(.966,.06),(.97,.056)]],5)
    p.rod((x,y,.97),(x,y,.984),.061,2,48)
    p.rod((x,y,.984),(x,y,.99),.055,1,48)
    p.finish('09  Induction controls',mats,.0028)
    # A continuous bent seat and back on twin Z-section sleds.
    curve=bezier([
        [(-.418,1.064),(-.385,1.01),(-.395,.889),(-.345,.817)],
        [(-.345,.817),(-.244,.693),(-.256,.472),(-.079,.462)],
        [(-.079,.462),(.059,.454),(.281,.512),(.33,.457)]],24)
    p=Parts()
    for thickness,offset,m in [(.035,-.046,2),(.013,-.011,1),(.065,.002,8)]:
        path=[]
        for i,v in enumerate(curve):
            tangent=(curve[min(i+1,len(curve)-1)]-curve[max(i-1,0)]).normalized()
            normal=V((-tangent.y,tangent.x))
            w=.314-.066*v.y
            row=[]
            for a in loop(32):
                u=math.copysign(abs(cos(a))**.45,cos(a))
                h=math.copysign(abs(sin(a))**.53,sin(a))
                x,z=v+normal*(offset+thickness*(h+1)/2+.033*u**4)
                row.append((x,w*u,z))
            path.append(row)
        p.section(path,m)
    for s in [-1,1]:
        y=s*.222
        p.beam((-.277,y,.058),(.251,y,.429),.056,.069,2)
        p.beam((-.257,y,.054),(.274,y,.408),.032,.034,5)
        p.box((.011,y,.032),(.706,.069,.052),5)
        p.box((.028,y,.409),(.486,.085,.064),2)
        for x in [-.285,.301]:
            p.box((x,y,.005),(.094,.062,.01),1)
        for x,z in [(-.248,.064),(.217,.404)]:
            p.rod((x,y-.039,z),(x,y+.039,z),.028,1,24)
            p.rod((x,y-.041,z),(x,y+.041,z),.018,2,24)
    p.box((.313,0,.037),(.064,.48,.045),2)
    chair=p.finish('10  Sled lounge • nappa',mats,.006,segments=3)
    chair.location=(-1.49,4.559,0)
    chair.rotation_euler.z=.379
    wear.age([chair],years=1,care='working',seed=205)

def display(k,loc,width,angle,tilt):
    # Alpha determines the optical density. Keep pulse independent of room exposure.
    m=mat(f'Ion glass • {k}',(.2,.6,.8))
    tr=m.node_tree
    n,L=tr.nodes.new,tr.links.new
    img=n('ShaderNodeTexImage')
    img.image=bpy.data.images.load(str(ASSETS/f'panel{k}.png'))
    emission=n('ShaderNodeEmission')
    L(img.outputs[0],emission.inputs[0])
    animate(emission.inputs[1],'default_value',[(1,1.18),(32,1.01),(43,2.12),(67,1.46),(99,1.87),(144,1.49)])
    mix=n('ShaderNodeMixShader')
    density=n('ShaderNodeMath')
    density.operation='MULTIPLY'
    L(img.outputs[1],density.inputs[0])
    animate(density.inputs[1],'default_value',[(1,.89),(36,.84),(44,.999),(81,.944),(112,.989),(144,.936)])
    L(density.outputs[0],mix.inputs[0])
    L(n('ShaderNodeBsdfTransparent').outputs[0],mix.inputs[1])
    L(emission.outputs[0],mix.inputs[2])
    L(mix.outputs[0],tr.nodes.get('Material Output').inputs[0])
    mesh=bpy.data.meshes.new('Optical projection')
    mesh.from_pydata([(width*(u-.5),0,width*.5*(v-.5)) for u,v in [(0,0),(1,0),(1,1),(0,1)]],[],[(0,1,2,3)])
    uv=mesh.uv_layers.new()
    for item,st in zip(uv.data,[(0,0),(1,0),(1,1),(0,1)]):
        item.uv=st
    mesh.materials.append(m)
    ob=bpy.data.objects.new('HUD_205_'+str(k),mesh)
    bpy.context.collection.objects.link(ob)
    ob.location=loc
    ob.rotation_euler=(-tilt,0,angle)
    ob.visible_shadow=False

def exterior():
    # Real foreground walk, supported at its inboard end by a trumpet-shaped pier.
    silver=mat('Dome alloy',(.66,.712,.77),.32,.46)
    blue=mat('Cladding',(.143,.198,.253),.35,.57)
    black=mat('Deep blue glazing',(.043,.084,.111),.19,.57)
    warm=mat('Habitation',(.99,.537,.256),.37,.08,2.17)
    rail=glass('Guard glass',(.78,.89,.953),.17)
    p=Parts()
    bridge(p)
    walk=p.finish('11  Station 07 • free span',[silver,blue,rail,warm,silver],.008)
    walk.location=(6.5,47,3.15)
    walk.rotation_euler.z=-1.192
    walk.scale=(.69,.47,.228)
    p=Parts()
    p.section([ring(r,z) for r,z in [(1.71,-110),(1.56,-5),(1.65,-2),(1.98,.13),(2.42,1.27),
                                      (3.02,2.14),(4.36,3.21),(4.62,3.42),(4.69,3.86)]],0)
    for a in loop(24):
        p.section([[tuple(radial(a+t)*r+Z*z) for t,r in [(-.02,u-.13),(.02,u-.13),(.02,u+.043),(-.02,u+.043)]]
                   for u,z in [(1.59,-22),(1.63,-2),(1.97,.13),(2.48,1.27),(3.11,2.14),(4.49,3.24)]],0)
    for r,z,h,m in [(4.74,3.86,.28,1),(4.91,4.11,.53,0),(4.64,4.64,.38,2),(4.71,5.02,.125,0)]:
        p.section([ring(r,z),ring(r,z+h)],m)
    for j in range(21):
        x,y=rnd(-3.6,1),rnd(-2,3)
        p.box((x,y,5.27),(rnd(.1,.59),.34,rnd(.28,.84)),1)
    p.rod((-1,0,5),(-1,0,7.19),.039,1)
    pier=p.finish('12  Cantilever • trumpet pier',[silver,blue,black],.015)
    pier.location=(6.5,47,-1.51)
    model=Parts()
    leaf(model,True)
    hero=model.finish("15  Lantern • residential",[silver,blue,glass("Bay laminate",(.372,.5,.61),.35),warm,silver],.008)
    copies=0
    p=Parts()
    for y in [72,108,147,188,244,301]:
        for j in range(int(y*.036)+1):
            x=rnd(-.29,.63)*y
            if y<130 and -.04<x/y<.22:
                x=-.153*y
            r=rnd(1.25,3.15)
            low=-120
            high=127 if rnd(0,1)<.26 else rnd(-22,2)
            def place(rad,z):
                return [(x+u,y+v,z) for u,v,z in ring(rad,z,32)]
            p.section([place(r,low),place(r,high)],1)
            for a in loop(12):
                p.rod((x+r*cos(a),y+r*sin(a),low),(x+r*cos(a),y+r*sin(a),high),r*.091,0,7)
            for z in span(-87,high-2,7):
                p.section([place(r*1.47,z-1),place(r*1.27,z+.41)],0)
                angle=rnd(-.7,.7)
                length=rnd(8,37)
                side=random.choice([-1,1])
                direction=radial(angle)*side
                tip=V((x,y,z))+direction*length
                p.box((V((x,y,z))+tip)*.5,(length,2.39,1.035),0,angle)
                p.beam((x,y,z-4),V((x,y,z))+direction*min(8,length),.76,.67,1)
                loc=tip-direction*4
                if -21<z<19 and -.26<loc.x/loc.y<.62:
                    ob=hero if copies==0 else hero.copy()
                    if copies:
                        bpy.context.collection.objects.link(ob)
                    copies+=1
                    ob.location=loc-Z*.51
                    ob.rotation_euler.z=angle
                    ob.scale=(.44,.44,.44)
                    continue
                p.section([[(loc.x+u*1.74,loc.y+v,h+z) for u,v,h in ring(b,h,20)]
                          for b,h in [(.55,-4.54),(2.26,-3),(2.4,-1.72),(1.08,-.49)]],2)
                p.rod(loc-Z*2.12,loc-Z*2.01,2.38,3,18)
    if not copies:
        bpy.data.objects.remove(hero,do_unlink=True)
    for i in range(1250):
        y=rnd(62,303)
        h=rnd(-48,-6)
        x=rnd(-.38,.68)*y
        w=rnd(2,8)
        p.box((x,y,h-32),(w,w*.89,64),random.choice([0,1,2]))
        p.box((x,y,h),(.47*w,w*.41,1.66),1)
        if i%4==0:
            p.rod((x,y,h),(x,y,h+rnd(2,7)),.087,0,6)
    p.finish('13  Suspended districts',[silver,blue,black,warm],0)
    mist=bpy.data.materials.new('Bounded blue haze')
    mist.use_nodes=True
    tr=mist.node_tree
    out=tr.nodes.get('Material Output')
    tr.links.remove(out.inputs[0].links[0])
    fog=tr.nodes.new('ShaderNodeVolumeScatter')
    fog.inputs['Density'].default_value=.0031
    fog.inputs['Color'].default_value=(.647,.803,.942,1)
    fog.inputs['Anisotropy'].default_value=.24
    tr.links.new(fog.outputs[0],out.inputs['Volume'])
    p=Parts()
    p.box((0,175,0),(460,330,252),0)
    p.finish('14  Aerial perspective',[mist],0)

def lighting(sc):
    world=bpy.data.worlds.new('Projected daylight')
    sc.world=world
    world.use_nodes=True
    t=world.node_tree
    n,L=t.nodes.new,t.links.new
    bg=t.nodes.get('Background')
    xyz=n('ShaderNodeSeparateXYZ')
    L(n('ShaderNodeTexCoord').outputs['Normal'],xyz.inputs[0])
    m=n('ShaderNodeMapRange')
    m.inputs[1].default_value=-.295
    m.inputs[2].default_value=.26
    L(xyz.outputs[2],m.inputs[0])
    ramp=n('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color=(.173,.416,.83,1)
    ramp.color_ramp.elements[1].color=(.174,.254,.38,1)
    ramp.color_ramp.elements.new(.543).color=(.86,.94,1,1)
    L(m.outputs[0],ramp.inputs[0])
    L(ramp.outputs[0],bg.inputs[0])
    animate(bg.inputs[1],'default_value',[(1,2.18),(68,2.42),(144,2.29)])
    def lamp(name,kind,loc,target,color,power,size):
        data=bpy.data.lights.new(name,kind)
        data.color=color
        data.energy=power
        if kind=='AREA':
            data.shape='RECTANGLE'
            data.size=size
            data.size_y=size*.42
        else:
            data.angle=size
        ob=bpy.data.objects.new(name,data)
        bpy.context.collection.objects.link(ob)
        ob.location=loc
        ob.rotation_euler=(V(target)-V(loc)).to_track_quat('-Z','Y').to_euler()
        return ob
    sun=lamp('Skydome • diffusion','SUN',(48,35,69),(0,0,0),(1,.936,.846),2.49,.234)
    animate(sun.data,'energy',[(1,2.29),(95,2.64),(144,2.43)])
    lamp('Northlight • aperture','AREA',(3.11,8.98,3.41),(-2,3.4,.57),(.676,.835,1),308,4)
    lamp('Recess bounce','AREA',(-.99,7.39,.12),(-1.02,6.6,.008),(1,.34,.136),6.2,2.64)

def camera(sc):
    cam=bpy.data.cameras.new('S01 • 32 mm')
    cam.sensor_fit='HORIZONTAL'
    cam.lens=SHOT.lens_mm
    cam.sensor_width=spec.SENSOR_WIDTH_MM
    cam.sensor_height=spec.SENSOR_HEIGHT_MM
    cam.dof.use_dof=True
    cam.dof.aperture_fstop=SHOT.fstop
    cam.dof.focus_distance=5.12
    cam.dof.aperture_blades=9
    cam.clip_end=1000
    ob=bpy.data.objects.new('CAM_S01',cam)
    bpy.context.collection.objects.link(ob)
    sc.camera=ob
    animate(ob,'location',[(1,(0,-.55,1.33)),(144,(0,.55,1.33))])
    animate(ob,'rotation_euler',[(1,(pi/2-.038,0,radians(1.25))),(144,(pi/2-.038,0,radians(-1.25)))])
    for fc in ob.animation_data.action.fcurves:
        for pt in fc.keyframe_points:
            pt.interpolation='LINEAR'

def print_nodes(sc):
    sc.use_nodes=True
    t=sc.node_tree
    t.nodes.clear()
    n,L=t.nodes.new,t.links.new
    image=n('CompositorNodeRLayers')
    glow=n('CompositorNodeGlare')
    glow.glare_type='FOG_GLOW'
    glow.quality='HIGH'
    glow.mix=1
    glow.size=7
    glow.threshold=1.52
    L(image.outputs[0],glow.inputs[0])
    tint=n('CompositorNodeMixRGB')
    tint.blend_type='MULTIPLY'
    tint.inputs[0].default_value=1
    tint.inputs[2].default_value=(1,.68,.49,1)
    L(glow.outputs[0],tint.inputs[1])
    add=n('CompositorNodeMixRGB')
    add.blend_type='ADD'
    add.inputs[0].default_value=.176
    L(image.outputs[0],add.inputs[1])
    L(tint.outputs[0],add.inputs[2])
    lens=n('CompositorNodeLensdist')
    lens.use_fit=True
    lens.inputs[2].default_value=.0028
    L(add.outputs[0],lens.inputs[0])
    grain=n('CompositorNodeImage')
    grain.image=bpy.data.images.load(str(ASSETS/'grain.png'))
    grain.image.colorspace_settings.name='Non-Color'
    # Blend independent negatives. Avoid out-of-domain translation at preview scales.
    grain_b=n('CompositorNodeImage')
    grain_b.image=bpy.data.images.load(str(ASSETS/'grain_b.png'))
    grain_b.image.colorspace_settings.name='Non-Color'
    grain_b.location=(810,-788)
    move=n('CompositorNodeMixRGB')
    L(grain.outputs[0],move.inputs[1])
    L(grain_b.outputs[0],move.inputs[2])
    animate(move.inputs[0],'default_value',[(j,.5+.487*sin(2.4*j)) for j in range(1,145)])
    mix=n('CompositorNodeMixRGB')
    mix.blend_type='OVERLAY'
    mix.inputs[0].default_value=.026
    L(lens.outputs[0],mix.inputs[1])
    L(move.outputs[0],mix.inputs[2])
    out=n('CompositorNodeComposite')
    L(mix.outputs[0],out.inputs[0])
    for j,node in enumerate([image,glow,tint,add,lens,mix,out]):
        node.location=(j*294,130)
    grain.location=(810,-428)
    move.location=(1120,-428)

def verify():
    sc=bpy.context.scene
    assert (sc.frame_start,sc.frame_end,sc.render.fps)==(1,144,24)
    assert (sc.render.resolution_x,sc.render.resolution_y,sc.render.resolution_percentage)==(1920,804,100)
    assert sc.render.engine=='CYCLES' and sc.render.compositor_device=='CPU'
    assert sc.camera.name=='CAM_S01' and sc.camera.data.lens==32 and sc.camera.data.dof.aperture_fstop==4
    assert all(sc.objects.get('HUD_205_'+str(k)) for k in (0,1))
    images=[i for i in bpy.data.images if i.source=='FILE' and i.users]
    assert all(i.packed_file and i.packed_file.size and min(i.size)>0 for i in images)
    assert sum(tuple(i.size)==(2048,1024) and i.channels==4 for i in images)>=2
    meshes=[o.data for o in sc.objects if o.type=='MESH']
    assert len(meshes)>=16 and all(len(me.polygons)>0 for me in meshes)
    for mesh in meshes:
        coords=np.empty(len(mesh.vertices)*3,'f')
        mesh.vertices.foreach_get('co',coords)
        assert np.isfinite(coords).all()
    locs=[]
    yaws=[]
    for f in range(1,145):
        sc.frame_set(f)
        assert np.isfinite([list(o.matrix_world) for o in sc.objects]).all()
        locs.append(tuple(sc.camera.location))
        yaws.append(sc.camera.rotation_euler.z)
    from bpy_extras.object_utils import world_to_camera_view
    for f in [1,72,144]:
        sc.frame_set(f)
        for ob in [sc.objects['HUD_205_0'],sc.objects['HUD_205_1']]:
            for vert in ob.data.vertices:
                q=world_to_camera_view(sc,sc.camera,ob.matrix_world@vert.co)
                assert 0<q.x<1 and 0<q.y<1 and q.z>0,(f,ob.name,tuple(q))
    assert np.isclose(np.linalg.norm(np.subtract(locs[-1],locs[0])),1.1)
    assert np.isclose(math.degrees(yaws[0]-yaws[-1]),2.5)
    assert np.all(np.diff(locs,axis=0)[:,1]>0) and np.all(np.diff(yaws)<0)
    sc.frame_set(SHOT.proof_frame)
    report=dict(file=bpy.data.filepath,vertices=sum(len(me.vertices) for me in meshes),
                triangles=sum(len(me.loop_triangles) for me in meshes),meshes=len(meshes),
                packed=[i.name for i in images],camera=sc.camera.name,frames=len(locs),
                dolly_m=round(float(np.linalg.norm(np.subtract(locs[-1],locs[0]))),5),
                yaw_deg=round(math.degrees(yaws[0]-yaws[-1]),5))
    print('S01_VERIFY_PASS',report)
    (OUT/'s01_verify.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--verify',action='store_true')
    parser.add_argument('--render-mode',choices=['png','exr'],default='png')
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    OUT.mkdir(parents=True,exist_ok=True)
    if args.verify and bpy.data.filepath:
        verify()
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version=0
    sc=bpy.context.scene
    sc.name='S01 • 07树 14枝 03叶'
    sc.frame_start,sc.frame_end=SHOT.start_frame,SHOT.end_frame
    r=sc.render
    r.engine='CYCLES'
    r.resolution_x,r.resolution_y,r.resolution_percentage=spec.RES_X,spec.RES_Y,100
    r.fps=spec.FPS
    r.compositor_device='CPU'
    r.image_settings.file_format='OPEN_EXR' if args.render_mode=='exr' else 'PNG'
    r.image_settings.color_depth='16' if args.render_mode=='exr' else '8'
    r.image_settings.color_mode='RGB'
    r.filepath='//s01/frame_'
    sc.view_settings.view_transform='AgX'
    sc.view_settings.look='AgX - Medium High Contrast'
    sc.cycles.samples=128
    sc.cycles.use_denoising=True
    sc.cycles.denoiser='OPENIMAGEDENOISE'
    sc.cycles.adaptive_threshold=.012
    sc.cycles.transparent_max_bounces=14
    sc.cycles.volume_bounces=1
    sc.cycles.max_bounces=7
    sc.cycles.use_animated_seed=False
    sc.cycles.sample_clamp_indirect=6
    if sys.platform=='darwin' or not all((ASSETS/f).exists() for f in ['panel0.png','panel1.png','grain.png','grain_b.png']):
        subprocess.run([os.environ.get('S01_PYTHON','python3'),__file__,'--draw-displays'],check=True)
    palette()
    chamber()
    furniture()
    display(0,(-2.056,5.918,1.448),1.393,.271,.012)
    display(1,(1.322,4.18,1.091),.947,-.315,.163)
    # Widen the interior plan and give the sled clearance at the end of the dolly.
    for ob in list(sc.objects):
        ob.location.x*=1.21
        ob.location.y*=1.21
        if ob.name.startswith('10 '):
            ob.location.y+=.19
        elif ob.name.startswith('HUD'):
            ob.scale=(1.21,1.21,1.04)
        else:
            ob.scale=(1.21,1.21,1)
    exterior()
    lighting(sc)
    camera(sc)
    print_nodes(sc)
    r.use_compositing=args.render_mode!='exr'
    sc.frame_set(SHOT.proof_frame)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND),compress=True,relative_remap=True)
    if args.verify:
        bpy.ops.wm.open_mainfile(filepath=str(BLEND))
        verify()

if __name__=='__main__':
    main()
