"""V3 isolated stage layouts. Distances in metres, local time at 24 fps."""
import json
import math
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_s02_cinema_ue58 as b

u = b.u
original_layout = b.build_s02_layout
original_light = b.setup_atmosphere_and_lighting
original_camera = b.camera_keys
original_lanes = b.LANES
SHOT = "S02"


def skyway(seed):
    items, counts = original_layout(seed)
    for rec in items:
        if rec["layer"] == "traffic":
            rec["pos_m"][0] += 20
            if rec["label"] == "Transit_05":
                rec["pos_m"][1] += 6.
            rec["scale"] = [.75]*3
    return items, counts


def configure(shot):
    global SHOT
    SHOT = shot
    b.MAP_PATH = "/Game/Maps/DarkForest205_V3Cinema_" + shot
    b.SEQ_PATH = "/Game/Cinematics/SEQ_V3Cinema_" + shot
    b.SHOT_LENGTH = 120 if shot in ("S02", "S03") else 144
    b.ACTOR_TAG = "V3CINEMA_" + shot
    b.LANES = original_lanes
    b.build_s02_layout = skyway
    b.camera_keys = original_camera
    b.setup_atmosphere_and_lighting = original_light
    if shot != "S02":
        configure_stage(shot)


def main():
    if b.IN_UNREAL:
        job = json.loads(Path(os.environ["S02_JOB"]).read_text(encoding="utf-8-sig"))
        configure(job["v3_shot"])
        assert (job["map"],job["sequence"],job["shot_frames"]) == (b.MAP_PATH,b.SEQ_PATH,b.SHOT_LENGTH)
        b.main()
    else:
        for shot in sys.argv[1:] or ("S02","S03","S04","S05"):
            configure(shot)
            items,counts = b.build_s02_layout(seed=2205)
            keys = list(b.camera_keys())
            assert len(keys) == b.SHOT_LENGTH and len(set(i["label"] for i in items)) == len(items)
            assert all(a[1]!=c[1] for a,c in zip(keys,keys[1:]))
            assert len([i for i in items if i["layer"]=="traffic"])==len(b.LANES)
            print(shot,len(items),counts,keys[60])



TREE="SM_HeroFoliageTree"
TRUNK="SM_HeroFlutedTrunkA"
SLIM="SM_HeroFlutedTrunkB"
DOME="SM_HeroBiodomeCalyxA"
ARM="SM_HeroFlaredBranchJunction"
HUB="SM_HeroMegatrunkHubOverlook"
BRIDGE="SM_HeroSkybridgeCurvedOverlook"
FACADE="SM_HeroGlassMegatowerLeft"


class Stage:
    def __init__(self, seed):
        self.items = []
        self.rng = random.Random(seed)
        self.lanes = []

    def add(self, mesh, pos, scale=1., yaw=0., rot=None, label=None):
        if isinstance(scale,(float,int)):
            scale = (scale,)*3
        self.items.append(dict(mesh=mesh,label=label or f"{SHOT}_{mesh}_{len(self.items)}",
                               pos_m=pos,rot_deg=rot or (0.,yaw,0.),scale=scale,
                               layer="traffic" if label else "city"))

    def column(self,x,y,w,top=970,bottom=-480,slim=False):
        yaw=self.rng.uniform(0,360)
        count=math.ceil((top-bottom)/246.)
        dz=(top-bottom)/count
        for i in range(count):
            self.add(SLIM if slim else TRUNK,(x,y,bottom+i*dz),(w,w,dz/119.8),yaw)

    def traffic(self,mesh,mid,travel,scale=1):
        origin=tuple(p-d*60/(b.SHOT_LENGTH-1) for p,d in zip(mid,travel))
        self.add(mesh,origin,scale,rot=b.heading(travel),label=f"Transit_{len(self.lanes):02d}")
        self.lanes.append((mesh,origin,travel))

    def garden(self,x,y,deck,scale,yaw,trees,canopy=1.):
        self.add(HUB,(x,y,deck-54*scale),scale,yaw)
        for i in range(trees):
            z,rad=((0,21),(-31,19), (33,18))[i%3]
            a=i*2.4+self.rng.uniform(-.13,.13)
            r=(rad+self.rng.uniform(-1.6,1.2))*scale
            h=self.rng.uniform(.66,1.34)*scale*canopy
            self.add(TREE,(x+r*math.cos(a),y+r*math.sin(a),deck+z*scale),
                     (h,h*.96,h*self.rng.uniform(.82,1.27)),self.rng.uniform(0,360))

    def span(self,a,c,z,w):
        dx,dy=c[0]-a[0],c[1]-a[1]
        self.add(BRIDGE,(*a,z),(math.hypot(dx,dy)/116.,w,w), math.degrees(math.atan2(dy,dx)))

    def finish(self):
        counts={}
        for item in self.items:
            counts[item["mesh"]]=counts.get(item["mesh"],0)+1
        b.LANES=self.lanes
        return self.items,counts


def garden_stage(seed):
    s=Stage(seed)
    for x,y,w in [(89,-44,1.03),(117,-57,.91),(191,-18,.87),(141,71,1.04),
                  (76,46,.98),(197,-34,1.21),(252,61,1.45),(310,-58,1.55),
                  (391,97,1.18),(469,39,1.32),(567,-78,1.57),(685,123,1.61)]:
        s.column(x,y,w)
    s.add(DOME,(109,-31,238),1.12,23)
    s.add(ARM,(117,-57,219),1.12,65)
    s.add(ARM,(89,-44,256),.98,70)
    s.add(DOME,(164,-4,249),.91,148)
    s.add(ARM,(191,-18,229),.84,-125)
    s.add(ARM,(141,71,243),1.03,-88)
    s.add(DOME,(188,-6,195),.85,92)
    s.add(ARM,(191,-18,181),.91,14)
    for x,y,z,yaw in [(89,-44,204,23),(76,46,197,10),(191,-18,166,45),(141,71,186,-78)]:
        s.add(ARM,(x,y,z),.93,yaw)
        for i in range(21):
            a=math.radians(yaw+s.rng.uniform(-1.6,1.6))
            r=s.rng.uniform(11,38)
            # Seat the roots in the elliptical crown of the tapered airfoil.
            t=(r/.93-8.65)/(58-8.65)
            top=.93*(1.1*(1-(1-t)**4)+5.1*(1-t)**10+.81-.32*t)
            s.add(TREE,(x+r*math.cos(a),y+r*math.sin(a),z+top-.42),s.rng.uniform(.91,1.82),i*33.)
    for y,z,yaw in [(-41,207,14),(41,204,-13)]:
        s.add("SM_HeroGardenCantileverLeft",(50,y,z),(.89,1.5,1.),yaw)
        for i in range(19):
            d=2.9*i
            a=math.radians(yaw)
            s.add(TREE,(50+d*math.cos(a),y+d*math.sin(a)+s.rng.uniform(-3,3),z+.05),
                  s.rng.uniform(1.08,2.05),i*72.4)
    s.traffic(b.SHUTTLE,(63,6,215.8),(-13.125,-22.05,.34125))
    return s.finish()


# Camera anchor at the proof time. Cubic velocity with nonzero end tangents.
RIGS={
    "S03":(31.,(0,0,220),(-2.35,0,0),(9.,6.,1.6),(-.9,-5.,0)),
    "S04":(17.,(0,0,700),(-48.,0,0),(33.,21.,-14.),(-4.,-3.5,1.4)),
    "S05":(16.,(0,0,0),(77.,0,0),(7.,-12.,6.),(4.,3.,-2.5))
}


def glide():
    lens,pos,rot,move,turn=RIGS[SHOT]
    def curve(frame):
        t=frame/(b.SHOT_LENGTH-1)
        return t*(.62+.38*t*(3-2*t))
    for i in range(b.SHOT_LENGTH):
        t=curve(i)-curve(60)
        yield i,tuple(a+t*d for a,d in zip(pos,move)),tuple(a+t*d for a,d in zip(rot,turn))


def stage_light(sub,mats):
    original_light(sub,mats)
    actors={a.get_actor_label():a for a in sub.get_all_level_actors()}
    sun=actors["S02_Sun"].get_component_by_class(u.DirectionalLightComponent)
    b._edit(sun,intensity=26.,temperature=5050.)
    if SHOT=="S03":
        # Keep the cabin warm even in direct sunlight. The centre partition
        # is a luminous diffuser, isolated from the daylit metal panels.
        lamp=b._ensure_asset(f"{b.MAT_FOLDER}/M_V3_Amber",u.Material,u.MaterialFactoryNew())
        mel=u.MaterialEditingLibrary
        b.reset_graph(lamp)
        b._edit(lamp,shading_model=u.MaterialShadingModel.MSM_UNLIT)
        b._try_edit(lamp,used_with_nanite=True)
        rgb=b._edit(mel.create_material_expression(lamp,u.MaterialExpressionConstant3Vector),
                    constant=u.LinearColor(2.65,.89,.21,1.))
        mel.connect_material_property(rgb,"",u.MaterialProperty.MP_EMISSIVE_COLOR)
        mel.recompile_material(lamp)
        sc=actors["Transit_00"].get_component_by_class(u.StaticMeshComponent)
        sc.set_material(sc.get_material_index(u.Name("MI_WarmInterior_Emissive")),b._save(lamp))
        b._edit(actors["S02_SilverBounce"].get_component_by_class(u.DirectionalLightComponent),
                intensity=2.8,temperature=6000.)
        return
    sky_stage(sub,actors,sun)


def configure_stage(shot):
    b.build_s02_layout={"S03":garden_stage,"S04":overlook,"S05":zenith}[shot]
    b.camera_keys=glide
    b.CAM_LENS_MM=RIGS[shot][0]
    _,b.CAM_LOC_M,b.CAM_ROT_DEG=next(glide())
    b.setup_atmosphere_and_lighting=stage_light
    b.SUN_PITCH,b.SUN_YAW={"S03":(-27.,-154.),"S04":(-52.,-136.),"S05":(-68.,155.)}[shot]
    if shot in ("S04","S05"):
        b.MAT_FOLDER="/Game/V3Cinema/"+shot
        b.OVERRIDE_SLOTS=True
        b.MATERIAL_SPECS["MI_WarmInterior_Emissive"]["scalars"].update(EmissiveMin=2.4,EmissiveMax=4.6)
        b.MATERIAL_SPECS["MI_WarmInterior_Emissive"]["vectors"]["EmissiveColor"]=(1.,.47,.16,1.)
        b.AERIAL_OVERRIDE=depth_light



def overlook(seed):
    s=Stage(seed)
    rng=s.rng
    # Hero silhouettes with individual garden levels, then a district of
    # smaller branching towers around the open light well.
    sites=[(108,-123,1.43,509,16),(159,115,1.6,482,175),
           (193,-57,1.13,469,90),(303,-134,1.42,433,14),
           (341,9,1.21,410,99),(400,228,1.48,449,196),
           (520,-55,1.48,303,165),(500,-307,1.8,368,30),
           (608,342,1.31,326,-171),(88,124,1.12,652,47)]
    for i,(x,y,w,deck,yaw) in enumerate(sites):
        s.column(x,y,w)
        s.garden(x,y,deck,w,yaw,76 if i<5 else 27,1.58)
        a=math.radians(yaw)
        s.add(ARM,(x,y,deck+3),w,yaw)
        s.add(DOME,(x+math.cos(a)*31*w,y+math.sin(a)*31*w,deck+19*w),
              w*.92,yaw+54)
        s.add(ARM,(x,y,deck-145),w*.94,178+yaw)
        if i%2==0:
            s.add(DOME,(x-24*w*math.cos(a),y-24*w*math.sin(a),deck-131),w*.85,yaw)
    for a,c,z,w in [(0,2,464,1.14),(2,1,437,1.18),(3,4,402,.95),(4,5,410,1.12),
                    (4,2,376,.94),(3,0,392,.97),(6,4,303,.93),(6,7,338,1.26),
                    (3,7,333,1.17),(8,5,354,1.2),(6,8,234,1.31),(1,5,292,1.42)]:
        s.span(sites[a][:2],sites[c][:2],z,w)
    # Secondary skyline: visual detail increases down into the illuminated basin.
    for row in range(7):
        last=None
        for col in range(-5,6):
            x=240+row*147+rng.uniform(-40,40)
            y=col*157+rng.uniform(-37,37)
            if abs(y)>1.9*x or (x<648 and abs(y)<375):
                continue
            z=rng.uniform(-95,225)
            w=rng.uniform(.82,2.14)
            s.column(x,y,w,top=980 if abs(y)>240 or x>815 else z+35,slim=col%3==0)
            s.add(ARM,(x,y,z),w,rng.uniform(-180,180))
            if col%2:
                s.add(HUB,(x,y,z-54),1.,rng.uniform(-180,180))
            if last:
                s.span(last,(x,y),z,1.)
            last=(x,y)
    for i in range(80):
        x,y=rng.uniform(260,1550),rng.uniform(-1060,1060)
        s.add(FACADE,(x,y,rng.uniform(-383,-144)),(rng.uniform(.44,1.1),rng.uniform(.5,1.04),1.4),rng.uniform(0,360))
    s.traffic(b.SHUTTLE,(43,69,632),(-42,-37,3.2))
    for i in range(6):
        s.traffic(b.SHUTTLE if i%2==0 else b.SPINNER,
                  (83+i*39,-78+i*18,561+i*4),(69,32,3.5))
    for i in range(7):
        s.traffic(b.SHUTTLE if i%3==0 else b.SPINNER,
                  (94+i*38,82-i*29,574-8*i),(-63,48,-1.3))
    for i in range(8):
        if i in (1,6):
            continue
        s.traffic(b.SHUTTLE if i%3!=1 else b.SPINNER,(237+i*13,-168+i*47,364+i*3),(19,69,2.1))
    return s.finish()


def depth_light(expr,const,ramp,pos):
    z=expr("DotProduct",pos,const((0.,0.,.01)))
    if SHOT=="S05":
        haze=ramp(z,85.,1300.)
        return expr("Multiply",const((.009,.041,.055)),expr("Multiply",haze,haze))
    # Height-dependent scattering on the shaft walls under the clouds.
    deep=ramp(z,500.,-185.)
    x=expr("DotProduct",pos,const((.01,0.,0.)))
    far=ramp(x,310.,1140.)
    y=expr("DotProduct",pos,const((-.002,.01,-.005)))
    shaft=ramp(expr("Abs",expr("Add",y,const(212.))),115.,0.)
    mist=expr("Multiply",const((.014,.039,.065)),deep)
    rays=expr("Multiply",expr("Multiply",shaft,shaft),const((.064,.069,.061)))
    return expr("Add",mist,expr("Add",rays,expr("Multiply",const((.042,.065,.08)),far)))



def backdrop(sub,name,pos,size,kind):
    """World-anchored procedural cloud banks and artificial sky projection."""
    mel=u.MaterialEditingLibrary
    mat=b._ensure_asset(f"{b.MAT_FOLDER}/M_{name}",u.Material,u.MaterialFactoryNew())
    b.reset_graph(mat)
    b._edit(mat,two_sided=True,shading_model=u.MaterialShadingModel.MSM_UNLIT,
            blend_mode=u.BlendMode.BLEND_TRANSLUCENT if kind=="bank" else u.BlendMode.BLEND_OPAQUE)
    def node(k,*sources,**props):
        n=b._edit(mel.create_material_expression(mat,getattr(u,"MaterialExpression"+k)),**props)
        pins=mel.get_material_expression_input_names(n)
        for pin,src in zip(pins,sources):
            b.require(mel.connect_material_expressions(src,"",n,pin),k)
        return n
    def val(v):
        if isinstance(v,tuple):
            return node("Constant3Vector",constant=u.LinearColor(*v,1.))
        if isinstance(v,(int,float)):
            return node("Constant",r=float(v))
        return v
    def mul(x,y): return node("Multiply",val(x),val(y))
    def add(x,y): return node("Add",val(x),val(y))
    def mix(x,y,t): return node("LinearInterpolate",val(x),val(y),t)
    def ramp(x,a,c): return node("Saturate",mul(add(x,-a),1./(c-a)))
    def sq(x): return mul(x,x)
    def out(p,x):
        b.require(mel.connect_material_property(x,"",getattr(u.MaterialProperty,"MP_"+p)),p)
    wp=mul(node("WorldPosition"),.01)
    def fnoise(scale,offset):
        return node("Noise",add(mul(wp,scale),offset),scale=1.,levels=7,
                    turbulence=False,output_min=0.,output_max=1.)
    def cumulus(scale,d):
        return add(mul(fnoise(scale,(.11+d,.9-d,1.1)),.69),
                   mul(fnoise(scale*3.7,(.37+3*d,2.-3*d,.6)),.31))
    def radial(center,width):
        p=mul(add(wp,tuple(-v for v in center)),tuple(1./r for r in width))
        return node("SquareRoot",node("DotProduct",p,p))
    if kind=="basin":
        out("EMISSIVE_COLOR",val((.0014,.005,.011)))
    elif kind=="bank":
        n=cumulus(.0048,0.)
        rim=ramp(node("Subtract",n,cumulus(.0048,.063)),-.065,.13)
        density=val(0.)
        for x,y,rx,ry in [(182,-304,189,135),(128,163,76,91),(475,276,180,126),
                           (450,-370,160,160),(630,60,184,208),(721,-490,300,304)]:
            density=node("Max",density,ramp(radial((x,y,pos[2]),(rx,ry,1)),1.25,.06))
        optical=ramp(add(n,mul(density,.58)),.739,1.05)
        optical=mul(optical,density)
        # Narrow diagonal crepuscular bands across the mist beneath the aft cloud bank.
        across=node("DotProduct",wp,val((-.56,1.,0.)))
        rays=val(0.)
        for centre,width,power in [(-109.,61.,.32),(-74.,8.,.115),(-159.,10.,.07)]:
            ray=ramp(node("Abs",add(across,-centre)),width,0.)
            rays=add(rays,mul(sq(ray),power))
        rays=mul(rays,ramp(radial((405.,127.,pos[2]),(347.,320.,1)),1.,.1))
        out("OPACITY",node("Saturate",add(optical,rays)))
        out("EMISSIVE_COLOR",mix((.27,.32,.369),(3.83,3.31,2.63),sq(rim)))
    elif kind=="sky":
        n=cumulus(.00113,0.)
        rim=ramp(node("Subtract",n,cumulus(.00113,.037)),-.02,.14)
        r=radial((50.,15.,pos[2]),(2110.,2110.,1))
        bank=ramp(add(n,mul(ramp(r,.3,.62),.116)),.52,.74)
        blues=mix((.024,.136,.237),(.001,.011,.024),ramp(r,.18,1.32))
        vapor=mix((.016,.058,.076),(.85,1.32,1.51),sq(rim))
        sky=mix(blues,vapor,bank)
        glow=mul((1.,.394,.098),add(mul(sq(ramp(r,.24,0.)),1.69),
                                    add(mul(sq(ramp(r,.086,0.)),9.),mul(ramp(r,.014,.011),85.))))
        y=node("DotProduct",wp,val((0.,1.,0.)))
        beam=mul(sq(ramp(node("Abs",add(y,-15.)),555.,0.)),ramp(r,.86,.025))
        out("EMISSIVE_COLOR",add(add(sky,glow),mul((.35,.79,.89),beam)))
    mel.layout_material_expressions(mat)
    mel.recompile_material(mat)
    b._save(mat)
    card=b._spawn(sub,u.StaticMeshActor,name,pos)
    card.set_actor_scale3d(u.Vector(size,size,1))
    c=card.get_component_by_class(u.StaticMeshComponent)
    c.set_static_mesh(u.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Plane"))
    c.set_material(0,mat)
    c.set_cast_shadow(False)


def sky_stage(sub,actors,sun):
    remove=[v for k,v in actors.items() if k.startswith(("CanopyLouver","Spire","LowCore"))
            or k in ("S02_DistantSkyline","S02_DeckBounce")]
    sub.destroy_actors(remove)
    fill=actors["S02_SilverBounce"].get_component_by_class(u.DirectionalLightComponent)
    # Hub placeholder shrubs occupy only the dedicated foliage slot. Replace
    # their silhouettes with real individually placed scanned broadleaf trees.
    mel=u.MaterialEditingLibrary
    shrub=b._ensure_asset(f"{b.MAT_FOLDER}/M_HubNursery",u.Material,u.MaterialFactoryNew())
    b.reset_graph(shrub)
    b._edit(shrub,blend_mode=u.BlendMode.BLEND_MASKED)
    b._try_edit(shrub,used_with_nanite=True)
    zero=b._edit(mel.create_material_expression(shrub,u.MaterialExpressionConstant),r=0.)
    mel.connect_material_property(zero,"",u.MaterialProperty.MP_OPACITY_MASK)
    mel.recompile_material(shrub)
    b._save(shrub)
    for key,actor in actors.items():
        if SHOT=="S04" and key.startswith("Transit_") and not key.endswith("_Glass"):
            sc=actor.get_component_by_class(u.StaticMeshComponent)
            sc.set_material(sc.get_material_index(u.Name("MI_WarmInterior_Emissive")),
                            u.EditorAssetLibrary.load_asset(b.MAT_FOLDER+"/MI_WarmInterior_Emissive"))
        if SHOT=="S05" and DOME in key and not key.endswith("_Glass"):
            mesh=actor.get_component_by_class(u.StaticMeshComponent)
            mesh.set_material(mesh.get_material_index(u.Name("MI_WarmInterior_Emissive")),
                              u.EditorAssetLibrary.load_asset(b.MAT_FOLDER+"/MI_CurtainWall_Tower"))
        if HUB in key and not key.endswith("_Glass"):
            mesh=actor.get_component_by_class(u.StaticMeshComponent)
            mesh.set_material(mesh.get_material_index(u.Name("MI_Foliage_Leaf")),shrub)
    if SHOT=="S04":
        b._edit(sun,intensity=17.,temperature=4480.)
        b._edit(fill,intensity=.45)
        sub.destroy_actor(actors["S02_DeepCanyonFloor"])
        backdrop(sub,"Undercity",(0.,0.,-464.),18500,"basin")
        backdrop(sub,"CloudBank",(320.,0.,331.),3100,"bank")
    else:
        b._edit(sun,intensity=11.,temperature=5600.)
        b._edit(fill,intensity=.61)
        backdrop(sub,"Firmament",(0.,0.,2170.),10500,"sky")



def zenith(seed):
    s=Stage(seed)
    # Stagger angular sectors and deck elevations around an unobstructed solar axis.
    for x,y,w,z,yaw in [(-48,-119,1.55,142,44),(-65,147,1.61,184,125),
                        (96,-179,1.52,238,-10),(160,172,1.66,291,-59),
                        (189,-98,1.17,304,174),(211,97,1.24,382,193),
                        (230,10,.63,514,60),(-135,97,.94,392,-60)]:
        s.column(x,y,w,2173,-170)
        s.add(HUB,(x,y,2055),w*1.36,yaw+90)
        s.garden(x,y,z,w,yaw,21,1.43)
        s.add(ARM,(x,y,z+4),w,yaw)
        a=math.radians(yaw)
        s.add(DOME,(x+34*w*math.cos(a),y+34*w*math.sin(a),z+16*w),w,yaw)
        s.add(FACADE,(x,y,z+353),(w*.59,w*.59,1.4),yaw+108)
    for j in range(33):
        a=math.tau*j/33
        r=s.rng.uniform(305,638)
        x,y=r*math.cos(a),r*math.sin(a)
        w=s.rng.uniform(.89,1.92)
        z=s.rng.uniform(423,918)
        s.column(x,y,w,2173,-100,j%3==0)
        s.add(ARM,(x,y,2158),w*1.9,j*77.13)
        if j%4==0:
            s.add(HUB,(x,y,z),w,s.rng.uniform(-180,180))
        s.add(ARM,(x,y,z+210),w,180+math.degrees(a))
        if j%2:
            s.add(FACADE,(x,y,z-139),(w*.63,w*.63,1.2),34*j)
            s.add(DOME,(x-27*w*math.cos(a),y-27*w*math.sin(a),z+222),w,a*57)
    for sign in (-1,1):
        for i in range(10):
            s.add(TREE,(i*2.-7,sign*31,19.+s.rng.uniform(-3,3)),1.43,
                  rot=(0.,0.,-sign*45.))
    for j in range(6):
        s.traffic(b.SHUTTLE if j%2==0 else b.SPINNER,
                  (88+47*j,-120+52*j,285+36*j-(28 if j==1 else 0)),(-42.,71.,8.))
    return s.finish()


if __name__ == "__main__":
    main()
