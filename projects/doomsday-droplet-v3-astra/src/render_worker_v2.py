"""Blender 4.3.2 -b doomsday_48s_v2_packed.blend -P render_worker_v2.py -- --start 1 --end 1152 --step 2 --resume
Output is graded RGB PNG, ready to encode. No extra pip packages or FFmpeg required.
"""
import argparse, os, sys, time, struct, zlib
from pathlib import Path
import bpy
import numpy as np

p=argparse.ArgumentParser()
p.add_argument('--start',type=int,default=1)
p.add_argument('--end',type=int,default=1152)
p.add_argument('--step',type=int,default=1)
p.add_argument('--frames',help='Optional explicit comma-separated frames')
p.add_argument('--samples',type=int,default=96)
p.add_argument('--res',default='1920x804',help='WIDTHxHEIGHT or width or percent (1-100)')
p.add_argument('--vdb-dir',type=Path)
p.add_argument('--out-dir',type=Path,default=Path('frames'))
p.add_argument('--resume',action='store_true')
p.add_argument('--skip-vdb-check',action='store_true',help='Allow pre-impact frames (<=621) without VDB cache')
p.add_argument('--device',choices=['OPTIX','CUDA','AUTO'],default='AUTO')
args=p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
if not 1<=args.start<=args.end<=1152 or min(args.step,args.samples)<1:p.error('Invalid range, step or sample count')
frames=list(map(int,args.frames.split(','))) if args.frames else range(args.start,args.end+1,args.step)
if not all(1<=f<=1152 for f in frames):p.error('Frame outside [1,1152]')
if sys.platform=='darwin':raise RuntimeError('An NVIDIA render node is required')
if not bpy.data.filepath:
    bpy.ops.wm.open_mainfile(filepath=str(Path(__file__).resolve().with_name('doomsday_48s_v2_packed.blend')))
s=bpy.context.scene
assert (s.frame_start,s.frame_end,s.render.fps,s.render.fps_base)==(1,1152,24,1.)
assert s.render.engine=='CYCLES' and s.view_settings.view_transform=='AgX'
assert s.cycles.use_denoising and s.cycles.denoiser=='OPENIMAGEDENOISE'
expected=60 if s.get('v3_finale')=='1033-1152' else 48
assert len(bpy.data.volumes)==expected and not bpy.data.libraries
images=[i for i in bpy.data.images if i.source=='FILE']
assert all(i.packed_file for i in images)
folder=Path(bpy.data.filepath).parent
if args.skip_vdb_check:
    if max(frames)>621:p.error('--skip-vdb-check is only valid for pre-impact frames <= 621')
    src='SKIPPED_PRE_IMPACT'
else:
    for v in bpy.data.volumes:
        path=v.filepath.replace(chr(92),'/')
        assert path.startswith('//vdb_cache/'),path
        if args.vdb_dir:
            directory=args.vdb_dir.resolve()
            if (directory/'data').is_dir():directory/='data'
            v.filepath=str(directory/Path(path).name)
        else:
            v.filepath=path
        src=Path(bpy.path.abspath(v.filepath))
        for n in range(1, 41):
            q=src.with_name(f'fluid_data_{n:04d}.vdb')
            if not q.is_file() or q.stat().st_size<1000:raise FileNotFoundError(q)
print('ASSETS',len(images),'packed images',len(bpy.data.volumes),'relative VDB sequences',src,flush=True)
pref=bpy.context.preferences.addons['cycles'].preferences
for backend in (['OPTIX','CUDA'] if args.device=='AUTO' else [args.device]):
    try:
        pref.compute_device_type=backend
        pref.refresh_devices()
    except (TypeError,RuntimeError):continue
    for d in pref.devices:d.use=d.type==backend
    if any(d.use for d in pref.devices):break
else:raise RuntimeError('No supported NVIDIA device')
print('GPU',[(d.type,d.name) for d in pref.devices if d.use],flush=True)
s.cycles.device='GPU'
s.cycles.samples=args.samples
if 'x' in args.res.lower():
    W,H=map(int,args.res.lower().split('x'))
else:
    width=int(args.res.rstrip('%'))
    W=round(width*19.2) if width<=100 else width
    H=round(W*804/1920)
if min(W,H)<64:raise ValueError('Minimum side is 64px')
s.render.resolution_x=W
s.render.resolution_y=H
s.render.resolution_percentage=100
s.render.image_settings.file_format='PNG'
s.render.image_settings.color_depth='8'
s.render.image_settings.color_mode='RGB'
out=args.out_dir.resolve()
if sys.platform=='win32' and not out.is_relative_to(Path('E:/doomsday_work/film_48s_v2').resolve()):
    p.error('Output must stay in the V2 working directory')
out.mkdir(parents=True,exist_ok=True)

# Apply the approved 35 mm print treatment after the AgX display transform.
rng=np.random.default_rng(1917)
yy,xx=np.ogrid[-1:1:H*1j,-1:1:W*1j]
falloff=(1-.14*(xx**2+.72*yy**2)**1.65).astype('f')
dirt=np.zeros((H,W),np.float32)
for i in range(2850):
    r=int(2+24*rng.random()**6)
    x,y=rng.integers(r,W-r),rng.integers(r,H-r)
    j,k=np.ogrid[-r:r,-r:r]
    d=(j**2+k**2)/r**2
    dirt[y-r:y+r,x-r:x+r]+=(np.exp(-5*d)+.28*np.exp(-28*(d-.44)**2))*rng.uniform(.15,1.12)
def blur(a,r):
    for k in (0,1):
        v=np.cumsum(np.pad(a,((r+1,r),(0,0)),mode='edge'),axis=0)
        a=((v[2*r+1:]-v[:-2*r-1])/(2*r+1)).T
    return a
def develop(raw,f):
    im=np.frombuffer(raw,dtype='uint8').reshape(H,W,3).astype('f')
    l=im.mean(axis=2)
    glare=np.pad(np.clip((l-193)/55,0,1),((0,-H%12),(0,-W%12))).reshape((H+11)//12,12,(W+11)//12,12).mean(axis=(1,3))
    glow=blur(blur(glare,9),8).repeat(12,axis=0).repeat(12,axis=1)[:H,:W]
    g=np.random.default_rng(359+f)
    grain=g.standard_normal((H,W),dtype='f')
    grain+=.57*g.standard_normal(((H+1)//2,(W+1)//2),dtype='f').repeat(2,0).repeat(2,1)[:H,:W]
    grain*=2.7+1.55*np.sin(l*.0123)
    im*=falloff[:,:,None]
    im+=((np.sqrt(np.maximum(0,glow))*dirt*61)+grain)[:,:,None]
    im+=np.array([.2,1.7,2.9],np.float32)
    return np.clip(im+.5,0,255).astype('uint8').tobytes()

def chunk(code,content):
    return struct.pack('>I',len(content))+code+content+struct.pack('>I',zlib.crc32(code+content))
header=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',W,H,8,2,0,0,0))
tail=chunk(b'IEND',b'')
def complete(path):
    if not path.is_file() or path.stat().st_size<65:return False
    with path.open('rb') as stream:
        if stream.read(len(header))!=header:return False
        stream.seek(-len(tail),2)
        return stream.read()==tail
def finish(tmp,f):
    img=bpy.data.images.load(str(tmp),check_existing=False)
    try:
        img.colorspace_settings.name='Non-Color'
        rgba=np.empty(H*W*4,dtype='f')
        img.pixels.foreach_get(rgba)
        raw=(rgba.reshape(H,W,4)[::-1,:,:3]*255+.5).astype('uint8').tobytes()
    finally:bpy.data.images.remove(img)
    rgb=np.frombuffer(develop(raw,f),dtype='uint8').reshape(H,W*3)
    rows=np.pad(rgb,((0,0),(1,0))).tobytes()
    tmp.write_bytes(header+chunk(b'IDAT',zlib.compress(rows,2))+tail)
print('SETTINGS',W,H,args.samples,'SPP',flush=True)
for f in frames:
    if any((d/'gaming.pause').exists() for d in (folder,folder.parent)):raise RuntimeError('Workstation released for gaming')
    path=out/f'{f:04d}.png'
    if args.resume and complete(path):continue
    tmp=out/f'.{f:04d}.{os.getpid()}.png'
    t=time.perf_counter()
    s.frame_set(f)
    s.render.filepath=str(tmp)
    bpy.ops.render.render(write_still=True)
    finish(tmp,f)
    tmp.replace(path)
    print('DONE',f,args.samples,round(time.perf_counter()-t,3),flush=True)
