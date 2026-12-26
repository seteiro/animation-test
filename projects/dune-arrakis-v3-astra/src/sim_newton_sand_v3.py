"""Sand V3. Standalone Python 3.11 process. Never import Newton into Blender."""
from pathlib import Path
from time import perf_counter
import argparse
import hashlib
import json
import math
import sys
from functools import lru_cache

if __package__:
    from . import dune_terrain_fx_v3 as fx
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import dune_terrain_fx_v3 as fx
import zlib
import numpy as np

ROOT = Path.cwd()
FPS = 24
SEED = 204905
WINDOWS = dict(macro_bounce=[(1, 50), (479, 578)], tread_rooster=[(47, 110)],
               deck_flood_mpm=[(575, 746)], tooth_bite_mpm=[(743, 1010)],
               maw_waterfalls=[(743, 1010)], aftermath_sand=[(1007, 1152)])


def smooth(x):
    u = np.clip(x, 0., 1.)
    return u*u*(3-2*u)


def macro(rng, lo, hi):
    n, active = 54000, 6400
    r = rng.uniform(.00009, .000325, n)
    x = rng.uniform(-.099, .099, n)
    y = rng.uniform(-.079, .079, n)
    def bed(x, y):
        return .004*np.cos(51*y+.28*np.sin(85*x))-.0012*np.exp(-((x+.002*np.sin(180*y))/.002)**2)
    p = np.column_stack([x, y, bed(x, y)+r])
    v = np.zeros_like(p)
    a = slice(0, active)
    x, y = p[a, :2].T
    dt = 1/1920
    w = math.tau*42
    phase = 44*x+13*y
    delay = (x+.099)/2.3
    gains = rng.uniform(.54, 1.22, active)
    pulses = [(26, .00044)] if lo == 1 else [(481, .00062), (517, .00097), (541, .00138)]
    z, vz, floor, speed, vx = np.zeros((5, active))
    for f in range(lo, hi+1):
        for i in range(80):
            t = (f-1+i/80)/FPS
            # Damped oscillator forced by a traveling packet. Resonant gain 1/(2*zeta).
            amp = sum(A*np.exp(-((t-F/FPS-delay)/.092)**2) for F, A in pulses)
            if lo > 1:
                amp += .00041*smooth((t*FPS-542)/5)*smooth((569-t*FPS)/3)
            force = .38*w*w*amp*gains*np.sin(w*t-phase)
            accel = force-.38*w*speed-w*w*floor
            speed += accel*dt
            floor += speed*dt
            vz -= 9.81*dt
            z += vz*dt
            hit = z <= floor
            impulse = 1.15*np.maximum(speed-vz, 0)*hit
            vz += impulse
            z = np.maximum(z, floor)
            vx += .055*impulse*np.sin(phase)
            vx -= np.clip(vx, -.52*impulse, .52*impulse)
            x[:] = np.clip(x+vx*dt, -.0999, .0999)
        p[a, 2] = bed(x, y)+r[a]+z
        v[a, 0], v[a, 2] = vx, vz
        yield f, p, v, r, {"lifted": int(np.sum(z-floor > .00015)), "lift_mm": float(1000*max(z-floor))}


def tread(rng, lo, hi):
    n = 32000
    life = rng.uniform(.20, .59, n)
    phase = rng.random(n)
    clod = rng.random(n) < .12
    rad = np.where(clod, rng.uniform(.008, .023, n), rng.uniform(.001, .006, n))
    vz = life*4.905
    speed = rng.uniform(np.maximum(2.1, vz+.2), 5)
    yaw = rng.uniform(-.43, .94, n)
    h = np.sqrt(speed**2-vz**2)
    launch = np.column_stack([-h*np.cos(yaw), h*np.sin(yaw), vz])
    shoe = rng.uniform(-1.4, 1.4, n)
    for f in range(lo, hi+1):
        t = (f-1)/FPS
        age = ((t/life+phase) % 1)*life
        birth = t-age
        sx, sy = -102+3*birth+7.7, 9.35+shoe
        origin = np.column_stack([sx, sy, fx.terrain_height(sx,sy,birth)+rad+.045])
        p = origin+launch*age[:, None]
        p[:, 2] -= 4.905*age**2
        v = launch.copy()
        v[:, 2] -= 9.81*age
        weight = smooth(age/.032)*smooth((life-age)/.04)*(.77+.23*np.cos(math.tau*birth*5))
        yield f, p, v, rad*weight, {}


def pose(x, y, z, pitch=0., roll=0.):
    a, b = math.radians(pitch)/2, math.radians(roll)/2
    return np.array([x, y, z, math.cos(a)*math.sin(b), math.sin(a)*math.cos(b),
                     -math.sin(a)*math.sin(b), math.cos(a)*math.cos(b)])


def rotation(q):
    x, y, z, w = q[-4:]
    m = np.array([[0., -z, y], [z, 0., -x], [-y, x, 0.]])
    return np.eye(3)+2*w*m+2*m@m


def poses(f, bite):
    s = lambda start, length: float(smooth((f-start)/length))
    if not bite:
        tilt, drop = s(640, 75), s(625, 95)
        # Shelf and spill gate are independent of the listing hull.
        return dict(deck=pose(-42+1.0*drop, 0, 9-5*drop, 44*tilt, -7*s(620, 54)),
                    bank=pose(-43, 4.65-1.6*s(612, 24), 11.65-.62*s(619, 32), 0, 52*s(607, 24)),
                    gate=pose(-43, 3.08, 12.85-5*s(607, 11)),
                    bow=pose(-36.3, 0, 11.1-1.6*s(621, 35), -49*s(616, 26)),
                    lip=pose(-37.32, 0, 12.3-4*s(611, 12)))
    close, snap, tumble = s(850, 17), s(864, 6), s(865, 48)
    group = dict(stern=pose(-13, 14, 43-1.6*s(845, 20)-26*s(865, 60), 74+16*tumble),
                plate=pose(-12, 16, 44-.65*s(850, 15)+.62*snap-7*tumble, 11*snap, 67*snap),
                bogie=pose(-15+tumble, 16, 44-.65*s(850, 15)-24*tumble, 250*tumble, 31*tumble),
                teeth=pose(-13, 20.3-2.25*close, 43+1.4*close, 0, -16*close))


    # World-space lip ascends, then falls away from the ejected sand.
    for q in group.values():
        q[:3] += (-5, 22*s(793, 146), -44+69*s(743, 164)-91*s(920, 90))
    return group


def sample_rigs(path):
    if path is None:
        return poses
    data = json.loads(path.read_text())["frames"]
    keys = sorted(map(int, data))
    def evaluate(f, bite):
        result = poses(f, bite)
        i = np.searchsorted(keys, f, side="right")
        l, h = keys[max(0, i-1)], keys[min(i, len(keys)-1)]
        for name in result.keys() & data[str(l)].keys():
            a = np.array(data[str(l)][name], dtype=float)
            b = np.array(data[str(h)][name], dtype=float)
            if a[3:] @ b[3:] < 0:
                b[3:] *= -1
            q = a+(b-a)*((f-l)/(h-l) if h != l else 0)
            q[3:] /= np.linalg.norm(q[3:])
            if q.shape != (7,) or not np.isfinite(q).all():
                raise ValueError((f, name))
            result[name] = q
        return result
    return evaluate


def colliders(builder, now, bite, wp, newton):
    def tr(q):
        return wp.transform(wp.vec3(*q[:3]), wp.quat(*q[3:]))
    bodies = {k: builder.add_body(xform=tr(q), is_kinematic=True, label=k)
              for k, q in now.items()}
    def box(k, xyz, half, pitch=0, roll=0, mu=.4):
        builder.add_shape_box(body=bodies[k] if k else -1,
                              xform=tr(pose(*xyz, pitch, roll)),
                              hx=half[0], hy=half[1], hz=half[2],
                              cfg=newton.ModelBuilder.ShapeConfig(mu=mu, density=0.))
    if bite:
        box("stern", (0, 0, 0), (4., .45, 3.4))
        box("plate", (0, 0, -.22), (1.55, 1.55, .22))
        box("bogie", (0, 0, -.42), (1.45, 1.55, .42))
        box("teeth", (0, .35, .3), (4.1, .55, 1.55))
        for i in range(7):
            box("teeth", (i-3., -.88, -.25+.12*(i%3)), (.19, 1.12, .22), roll=-9)
        # Tangent plane on inner 22 m lip and deep outflow receiver.
        box("teeth", (0, 6., -21.), (12, .48, 21.5), roll=16)
        box(None, (-18, 25, -45.), (90, 90, .6))
    else:
        box("deck", (1.55, 0, -.2), (2.85, 3., .2))
        box("deck", (-3, 0, -2.), (1.7, 3.3, .15), roll=14, mu=.16)
        for i in range(9):
            box("deck", (-4.55+.39*i, 0, -.1), (.061, 3, .10))
        for x in (-4.75, -1.28):
            box("deck", (x, 0, -1.1), (.1, 3., 1.1))
        for x in (-3.85, -2.14):
            box("deck", (x, 1., -.94), (.52, .8, .08))  # fan covers
        box("deck", (0, -3., .15), (4.7, .1, .22))
        box("deck", (0, 3., .04), (4.7, .1, .11))
        box("bank", (0, 0, -.23), (4.35, 1.55, .23), mu=.23)
        box("bank", (0, 1.43, 1.0), (4.35, .12, 1.2))
        for side in (-1, 1):
            box("bank", (side*4.10, 0, 1.), (.1, 1.55, 1.2))
        box("gate", (0, 0, 0), (4.4, .10, 1.4))
        box("bow", (0, 0, -.25), (1.1, 2.95, .25), mu=.2)
        box("lip", (0, 0, 0), (.09, 3, 1.4))
        box(None, (-42, 0, -6), (95., 95., .5))


def simulate(rng, lo, hi, bite, rigid, steps):
    import warp as wp
    import newton
    from newton.solvers import SolverImplicitMPM
    wp.init()
    wp.set_device("cuda:0")
    wp.config.quiet = True
    print(wp.get_device(), newton.__version__, wp.__version__, wp.config.kernel_cache_dir)
    rig = sample_rigs(rigid)
    now = rig(lo, bite)
    builder = newton.ModelBuilder()
    SolverImplicitMPM.register_custom_attributes(builder)
    colliders(builder, now, bite, wp, newton)
    spacing = .045 if bite else .06
    def block(name, shape, corner):
        indices = np.indices(shape).reshape(3, -1).T
        xyz = (indices+rng.uniform(.3, .7, indices.shape))*spacing+corner
        return xyz@rotation(now[name]).T+now[name][:3]
    if bite:
        p = np.vstack([block(k, (60, 62, 23), (-1.35, -1.38, .015)) for k in ("plate", "bogie")])
    else:
        p = np.vstack([block("bank", (130, 40, 24), (-4., -1.28, .021)),
                       block("bow", (25, 80, 24), (-.82, -2.4, .021))])
    n = len(p)
    radius = spacing*rng.uniform(.40, .63, n)
    builder.add_particles(p.astype("f"), np.zeros_like(p, dtype="f"),
                          [1570*spacing**3]*n, radius=[spacing*.5]*n)
    model = builder.finalize(device="cuda:0")
    model.mpm.friction.fill_(.61)
    model.mpm.tensile_yield_ratio.fill_(0.)
    model.mpm.yield_stress.fill_(0.)
    config = SolverImplicitMPM.Config(voxel_size=2.5*spacing, max_iterations=32,
                                      tolerance=.0005, collider_velocity_mode="backward")
    state = model.state()
    solver = SolverImplicitMPM(model, config=config)
    start = perf_counter()
    for f in range(lo, hi+1):
        for i in range(steps if f > lo else 0):
            now = rig(f-1+(i+1)/steps, bite)
            state.body_q.assign(np.asarray(list(now.values()), dtype="f"))
            solver.step(state, state, None, None, 1/(FPS*steps))
            solver.project_outside(state, state, 1/(FPS*steps))
        p, v = state.particle_q.numpy(), state.particle_qd.numpy()
        if bite:
            extra = dict(above_40m=int(np.sum(p[:, 2] > 40)), peak_mps=float(np.linalg.norm(v, axis=1).max()))
            r = radius*smooth((p[:, 2]+20)/4)
            yield f, p, v, r, extra
        else:
            q = (p-now["deck"][:3])@rotation(now["deck"])
            x, y, z = q.T
            slots = (x < -1.38) & (x > -4.62) & (np.abs(y) < 3.)
            extra = dict(trough=int(np.sum(slots & (z < -.18) & (z > -2.4))),
                         over_fans=int(np.sum(slots & (z > -.88) & (z < -.42) & (np.abs(y-1.) < .8) & (np.minimum(abs(x+3.85), abs(x+2.14)) < .52))),
                         chute=int(np.sum((y < -3) & (x < -1.4) & (x > -4.7) & (z > -3.5) & (z < -.5))))
            yield f, p, v, radius*smooth((p[:, 2]+5)/2), extra
        if (f-lo)%24 == 0:
            print(f, extra, round(perf_counter()-start, 3), flush=True)



@lru_cache(maxsize=1)
def cuda_available():
    try:
        import newton
        import warp as wp
        from newton.solvers import SolverImplicitMPM
        wp.init()
        return wp.is_cuda_available() and hasattr(newton,"ModelBuilder")
    except (ImportError, RuntimeError, OSError):
        return False


def _ballistics(n,backend):
    """Ballistic free flight after release. Gravity acts in world space.
    Newton's MPM grid stays confined to the dense contact domains.
    """
    if backend=="numpy":
        def run(p,v,t):
            p = p+v*t[:,None]
            p[:,2] -= 4.905*t*t
            v[:,2] -= 9.81*t
            return p,v
        return run
    global wp  # Warp resolves kernel symbols against module globals.
    import newton
    import warp as wp
    wp.set_device("cuda:0")
    b = newton.ModelBuilder()
    zero = np.zeros((n,3),"f")
    b.add_particles(zero,zero,[.01]*n,radius=[.012]*n)
    model = b.finalize(device="cuda:0")
    state = model.state()
    ages = wp.zeros(n,dtype=wp.float32,device=model.device)

    @wp.kernel
    def advance(p: wp.array(dtype=wp.vec3), v: wp.array(dtype=wp.vec3),
                t: wp.array(dtype=wp.float32)):
        i = wp.tid()
        gravity = wp.vec3(0.,0.,-9.81)
        p[i] = p[i]+(v[i]+gravity*(.5*t[i]))*t[i]
        v[i] = v[i]+gravity*t[i]

    def run(p,v,t):
        state.particle_q.assign(np.ascontiguousarray(p,dtype="f"))
        state.particle_qd.assign(np.ascontiguousarray(v,dtype="f"))
        ages.assign(t.astype("f"))
        wp.launch(advance,dim=n,inputs=[state.particle_q,state.particle_qd,ages],device=model.device)
        return state.particle_q.numpy(),state.particle_qd.numpy()
    return run


def maw_waterfalls(rng,lo,hi,backend="numpy",count=225000):
    # Stratified angular support, modulated by correlated feeder channels.
    n = count
    advance = _ballistics(n,backend)
    kind = rng.choice([0,1,2],p=[.25,.48,.27],size=n)
    a = rng.uniform(0,math.tau,n)
    a += .024*np.sin(21*a+kind)+.013*np.cos(29*a-2*kind)
    radial = np.stack((np.cos(a),np.sin(a),np.zeros(n)),axis=-1)
    size = rng.uniform(.009,.032,n)*(.79+.21*np.sin(9*a+kind))
    age0 = rng.random(n)
    life = rng.uniform(.83,1.08,n)*np.choose(kind,[1.55,2.82,2.97])
    slip = np.choose(kind,[-2.4,-1.91,.83])+rng.normal(0,.42,n)
    launch = radial*slip[:,None]
    launch[:,1] += rng.uniform(.02,1.06,n)
    launch[:,2] = -rng.uniform(2.2,5.8,n)
    offset = radial*rng.normal(0,.275,(n,1))
    # Source lookup sampled once per frame and interpolated at individual birth times.
    # Independent of render order, including shutter handles.
    na = 768
    kk,aa = np.meshgrid(np.arange(3),np.arange(na+1)*math.tau/na,indexing="ij")
    start = lo-81
    table = np.stack([fx.fall_source(aa,i,kk) for i in range(start,hi+2)]).astype("f")
    angular = (a%math.tau)*na/math.tau
    col = angular.astype(int)
    frac = (angular-col)[:,None]
    def source(i):
        return (1-frac)*table[i,kind,col]+frac*table[i,kind,col+1]
    for f in range(lo,hi+1):
        u = (age0+f/(FPS*life))%1
        age = u*life
        birth = f-age*FPS
        frame = birth.astype(int)
        w = (birth-frame)[:,None]
        p0 = source(frame-start)*(1-w)+source(frame-start+1)*w+offset
        p,v = advance(p0,launch.copy(),age)
        # Suppress detached sources as the lip outruns free-fall on withdrawal.
        cy,cz = fx.axis(f)
        rising = smooth((birth-735)/9)
        crown = smooth((cz+15.-p[:,2])/3)
        envelope = np.where(kind==0,smooth((1011-f)/24),rising*crown*smooth((1002-f)/18))
        r = size*smooth(u/.04)*smooth((1-u)/.13)*envelope
        yield f,p,v,r,dict(active=int(np.count_nonzero(r)),mean_vz=float(v[:,2].mean()))


def aftermath_sand(rng,lo,hi):
    # Low saltation hops are advected at 9-15 m/s, superposed on three wall releases.
    n,m = 24000,5200
    a = rng.uniform(0,math.tau,n)
    lip = fx.lip_radius(a)+rng.normal(1.85,2.45,n)
    sx,sy = lip*np.cos(a),lip*np.sin(a)
    life = rng.uniform(.32,.97,n)
    wind = rng.uniform(9,15,n)
    phase = rng.random(n)
    radius = rng.uniform(.008,.036,n)
    w = rng.uniform(-1,1,m)
    lag = rng.uniform(.0,.57,m)
    grain = rng.uniform(.016,.053,m)*(1-.58*w**2)
    origins = [fx.lip_radius(a) for a,_,_ in fx.SLIDES]
    for f in range(lo,hi+1):
        u = (f/(FPS*life)+phase)%1
        x,y = sx,sy+(u-.5)*life*wind
        z = fx.terrain_height(x,y,fx.seconds(f))+.063+4.905*life**2*u*(1-u)
        vz = 4.905*life*(1-2*u)
        slope = (fx.terrain_height(x,y+.09,fx.seconds(f))-fx.terrain_height(x,y-.09,fx.seconds(f)))/.18
        points = [np.stack([x,y,z],axis=-1)]
        velocity = [np.stack([np.zeros(n),wind,vz+slope*wind],axis=-1)]
        radii = [radius*smooth(u/.09)*smooth((1-u)/.13)]
        info = {}
        for j,((a,start,stop),origin) in enumerate(zip(fx.SLIDES,origins)):
            age = ((f-start)/(stop-start)-lag)/.69
            def position(q):
                return fx.trickle(a,np.clip(q,0,1)**1.48,w,origin)
            points.append(position(age))
            velocity.append((position(age+.001)-position(age-.001))*FPS/(.002*.69*(stop-start)))
            r = grain*smooth(age/.1)*smooth((1-age)/.15)*smooth((stop-f)/5)
            radii.append(r)
            info[f"slide_{j+1}"] = int(np.count_nonzero(r))
        yield f,np.vstack(points),np.vstack(velocity),np.concatenate(radii),info


def _proxy(rng,lo,hi,bite,rigid):
    """No-Newton preview for deck and contact. Follow supplied proxy transforms."""
    rig = sample_rigs(rigid)
    n = 171120 if bite else 172800
    groups = ("plate","bogie") if bite else ("bank","bow")
    seed = rng.random((n//2,3))
    phase = rng.random(n//2)
    size = rng.uniform(.012,.029,n)
    for f in range(lo,hi+1):
        parts,vel,rad = [],[],[]
        now,prev = rig(f,bite),rig(f-1,bite)
        for j,key in enumerate(groups):
            half = (1.35,1.40,.37) if bite else ((.83,2.35,.48) if j else (3.97,1.26,.52))
            local = (seed*2-[1,1,0])*half
            age = np.maximum(0,(f-(853 if bite else 613)-phase*(31 if bite else 68)-j*4)/FPS)
            speed = np.array([-.52,-1.66,2.8] if bite else [1.8,-3.,1.])
            def world(q):
                return np.einsum("ij,kj->ik",local,rotation(q))+q[:3]
            base = world(now[key])
            p = base+age[:,None]*speed
            p[:,2] -= 4.905*age*age
            v = (base-world(prev[key]))*FPS+speed*(age>0)[:,None]
            v[:,2] -= age*9.81
            parts.append(p)
            vel.append(v)
            rad.append(size[j*n//2:(j+1)*n//2]*smooth((2.4-age)/.43))
        yield f,np.vstack(parts),np.vstack(vel),np.concatenate(rad),{}


def bake(args,name):
    root = Path(args.out_dir)/name
    root.mkdir(exist_ok=True,parents=True)
    manifest = root/"manifest.json"
    start = perf_counter()
    backend = args.backend
    contact = name.endswith("_mpm")
    if not contact and name!="maw_waterfalls":
        backend = "numpy"
    if backend=="auto":
        backend = "newton" if cuda_available() else "numpy"
    if backend=="newton" and not cuda_available():
        raise RuntimeError("Newton CUDA unavailable. Use --backend auto or numpy")
    metadata = dict(version=3,domain=name,fps=FPS,seed=SEED,windows=WINDOWS[name],backend=backend,
                    source=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    terrain_source=hashlib.sha256(Path(fx.__file__).read_bytes()).hexdigest(),
                    rigid=hashlib.sha256(args.rigid_cache.read_bytes()).hexdigest() if args.rigid_cache else None,
                    layout="little-endian f32 P[N,3] v[N,3] radius[N]",frames={})
    manifest.unlink(missing_ok=True)
    for lo,hi in WINDOWS[name]:
        rng = np.random.default_rng(SEED+lo)
        if contact:
            bite = name.startswith("tooth")
            if backend=="newton":
                metadata.update(solver="Newton SolverImplicitMPM",substeps=args.substeps,
                                mpm_count=171120 if bite else 172800)
                stream = simulate(rng,lo,hi,bite,args.rigid_cache,args.substeps)
            else:
                metadata.update(solver="NumPy rigid proxy preview",substeps=1,mpm_count=0)
                stream = _proxy(rng,lo,hi,bite,args.rigid_cache)
        elif name=="maw_waterfalls":
            metadata["solver"] = "Newton state + Warp ballistic" if backend=="newton" else "NumPy ballistic"
            stream = maw_waterfalls(rng,lo,hi,backend,args.waterfall_count)
        else:
            stream = dict(macro_bounce=macro,tread_rooster=tread,aftermath_sand=aftermath_sand)[name](rng,lo,hi)
        for f,p,v,r,info in stream:
            n = len(p)
            data = np.concatenate([p.ravel(),v.ravel(),r]).astype("<f4",copy=False)
            if n!=metadata.setdefault("count",n) or len(data)!=n*7 or not np.isfinite(data).all() or np.min(r)<0:
                raise ValueError((name,f,"invalid particles"))
            tmp = root/f"{f:04}.tmp"
            data.tofile(tmp)
            tmp.replace(tmp.with_suffix(".bin"))
            metadata["frames"][f] = dict(crc32=zlib.crc32(data),**info)
    metadata.update(seconds=round(perf_counter()-start,3),bytes=len(metadata["frames"])*n*28)
    tmp = manifest.with_suffix(".tmp")
    tmp.write_text(json.dumps(metadata,indent=2))
    tmp.replace(manifest)
    print({k:v for k,v in metadata.items() if k!="frames"},flush=True)
    return metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain",choices=WINDOWS)
    parser.add_argument("--rigid-cache",type=Path)
    parser.add_argument("--out-dir",default=ROOT/"sand_cache",type=Path)
    parser.add_argument("--substeps",type=int,default=4)
    parser.add_argument("--backend",choices=["auto","numpy","newton"],default="auto")
    parser.add_argument("--device",type=str.upper,choices=["CPU","CUDA","OPTIX"])
    parser.add_argument("--waterfall-count",type=int,default=225000)
    args = parser.parse_args(argv)
    if args.substeps<1 or not 180000<=args.waterfall_count<=260000:
        parser.error("Require positive substeps and 180000–260000 waterfall slots")
    if args.device=="CPU":
        if args.backend=="newton":
            parser.error("Newton requires CUDA")
        args.backend = "numpy"
    for name in ([args.domain] if args.domain else WINDOWS):
        bake(args,name)


if __name__=="__main__":
    main()
