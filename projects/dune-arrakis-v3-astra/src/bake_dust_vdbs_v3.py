"""Run in an isolated Blender 4.3.2 background process. Outputs half density VDBs."""
from __future__ import annotations

import argparse
import json
import gzip
import struct
from pathlib import Path
import sys
import tempfile
from time import perf_counter

CACHES = {"dust_collar_v3": (112., 112, 268), "jet_dust_v3": (32., 120, 96), "throat_blowback_v3": (22., 144, 56),
          "impact_wall_v3": (36., 112, 72)}
ROOT = Path.cwd()


def grid_origin(config: Path, foot: tuple[float, ...], width: float = 32.) -> tuple[float, tuple[float, ...]]:
    """Recover world-space voxel centres from Blender 4.3.2's gzipped config.

    See MANTA::writeConfiguration in intern/mantaflow/intern/MANTA_main.cpp.
    VDB grid indices start at zero even when res_min changes between bakes.
    This writer assumes an unrotated, unit-scale domain.
    """
    with gzip.open(config, "rb") as stream:
        payload = stream.read()
    p0 = struct.unpack_from("<3f", payload, 24)
    p1 = struct.unpack_from("<3f", payload, 36)
    base, minimum = struct.unpack_from("<3i", payload, 148), struct.unpack_from("<3i", payload, 160)
    if len(set(base)) != 1 or base[0] <= 0 or any(abs(b-a-width) > .001 for a, b in zip(p0, p1)):
        raise ValueError(f"Expected a fixed {width}m cubic domain in {config}")
    dx = (p1[0]-p0[0])/base[0]
    origin = tuple(a+(offset+.5)*dx-b for a, offset, b in zip(p0, minimum, foot))
    return dx, origin


def export_density(vdb, source: Path, dest: Path, config: Path, foot: tuple[float, ...], width: float = 32.) -> dict:
    grid = vdb.read(str(source), "density")
    grid.saveFloatAsHalf = True
    grid.gridClass = vdb.GridClass.FOG_VOLUME
    dx, origin = grid_origin(config, foot, width)
    transform = vdb.createLinearTransform(dx)
    (transform.translate if hasattr(transform, "translate") else transform.postTranslate)(origin)
    grid.transform = transform
    temp = dest.with_suffix(".part.vdb")
    vdb.write(str(temp), grids=[grid])  # OpenVDB's default lossless compression
    check = vdb.readAllGridMetadata(str(temp))
    if len(check) != 1 or check[0].name != "density" or not check[0].saveFloatAsHalf:
        raise RuntimeError(f"Bad grid export: {temp}")
    readback = vdb.read(str(temp), "density")
    count = readback.activeVoxelCount()
    if not count or not (0 < readback.evalMinMax()[1] < 100):
        raise RuntimeError(f"Empty or invalid density {temp}")
    bounds = [readback.transform.indexToWorld(p) for p in readback.evalActiveVoxelBoundingBox()]
    temp.replace(dest)
    return dict(active=count, bounds=bounds, bytes=dest.stat().st_size)


def bake(root: Path, name: str, domain_size: float, cells: int, frames: int) -> None:
    import bpy
    try:
        import pyopenvdb as vdb
    except ImportError:
        import openvdb as vdb

    if name == "dust_collar_v3":
        return bake_collar(vdb, root/name, domain_size, cells, frames)
    start = perf_counter()
    jet = name == "jet_dust_v3"
    throat = name == "throat_blowback_v3"
    foot = (-.21*domain_size if jet else 0., 0., -.36*domain_size)
    out = root / name
    out.mkdir(parents=True, exist_ok=True)
    (out/"manifest.json").unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=name + "_sim_") as temp:
        work = Path(temp)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if sys.platform == "darwin":
            # macOS 4.3.2 can format Mantaflow's internal grid identifiers
            # with thousands separators. Use an ungrouped locale for this
            # factory-startup child only. Never save user preferences.
            bpy.context.preferences.view.language = "zh_HANS"
        scene = bpy.context.scene
        scene.frame_end = frames
        scene.render.fps = 24
        scene.use_gravity = False
        # Irregular overlapping inflows give the edge separate rolling lobes.
        for i, (dx, dy, dz, radius) in enumerate((
            (0, 0, 2.4, 2.6), (.5, -2.1, 1.7, 1.8),
            (-.6, 2, 2.2, 2.1), (-1.3, .4, 3.7, 1.5)
        )):
            if throat:
                dx, dy, dz, radius = (.54*v for v in (dx, dy, dz, radius))
            center = (foot[0]+dx, dy, foot[2]+dz)
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=radius, location=center)
            flow = bpy.context.object.modifiers.new("Fines", "FLUID")
            flow.fluid_type = "FLOW"
            settings = flow.flow_settings
            settings.flow_type = "SMOKE"
            settings.flow_behavior = "INFLOW"
            settings.density = .95 - .08*i
            settings.temperature = 0
            settings.surface_distance = 1
            settings.use_initial_velocity = True
            settings.velocity_coord = ((4.8 if jet else 1.5)+dx, dy, (1.9 if jet else 3.65)+.38*i)
            if throat:
                settings.velocity_coord = (dx, 1+dy, 21-2.8*i)
            settings.velocity_normal = .95 if jet else 1.7
            settings.use_inflow = True
            settings.keyframe_insert("use_inflow", frame=1)
            settings.use_inflow = False
            settings.keyframe_insert("use_inflow", frame=(10 if jet else 8)-i)
        bpy.ops.mesh.primitive_cube_add(size=domain_size)
        obj = bpy.context.object
        mod = obj.modifiers.new("Gas", "FLUID")
        mod.show_viewport = False
        mod.fluid_type = "DOMAIN"
        d = mod.domain_settings
        d.domain_type = "GAS"
        d.cache_type = "MODULAR"
        d.cache_resumable = False
        d.cache_directory = str(work)
        d.cache_frame_start, d.cache_frame_end = 1, frames
        d.cache_data_format = "OPENVDB"
        d.openvdb_cache_compress_type = "BLOSC"
        d.openvdb_data_depth = "16"
        d.resolution_max = cells
        d.use_noise = False
        d.use_adaptive_domain = True
        d.additional_res = 0
        d.adapt_margin = 6
        d.adapt_threshold = .002
        d.alpha = d.beta = 0
        d.vorticity = .035 if jet else .047
        d.timesteps_max = 8
        d.time_scale = 1.0 if throat else .85
        for side in ("front", "back", "left", "right", "top", "bottom"):
            setattr(d, "use_collision_border_" + side, False)
        mod.show_viewport = True
        scene.frame_set(1)
        bpy.ops.wm.save_as_mainfile(filepath=str(work / "dust.blend"))
        if "FINISHED" not in bpy.ops.fluid.bake_data():
            raise RuntimeError(f"Mantaflow failed for {name}")
        counts = []
        for i in range(1, frames+1):
            file = f"fluid_data_{i:04d}.vdb"
            config = work / "config" / f"config_{i:04d}.uni"
            counts.append(export_density(vdb, work / "data" / file, out / file, config, foot, domain_size))
        summary = dict(version=3, name=name, frames=frames, width=domain_size,
                       cells=cells, seconds=round(perf_counter()-start, 3),
                       peak=max(c["active"] for c in counts), minimum=min(c["active"] for c in counts),
                       bytes=sum(c["bytes"] for c in counts), density_half=True)
        print(summary, flush=True)
        tmp = out/"manifest.tmp"
        tmp.write_text(json.dumps(dict(summary, grids=counts), indent=2))
        tmp.replace(out/"manifest.json")
        bpy.ops.wm.read_factory_settings(use_empty=True)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=ROOT/"vdb_cache")
    parser.add_argument("--cache", choices=CACHES)
    parser.add_argument("--width", type=float)
    parser.add_argument("--cells", type=int)
    parser.add_argument("--frames", type=int)
    args = parser.parse_args(argv)
    root = args.out_dir.resolve()
    for name in ([args.cache] if args.cache else CACHES):
        width, cells, frames = CACHES[name]
        bake(root, name, args.width or width, args.cells or cells, args.frames or frames)



def collar_density(i, width, cells):
    """Emitter-centred shell. Evolve billows continuously in cylindrical space."""
    import numpy as np
    dx = width/cells
    n = int(np.ceil(25/dx))
    origin = (.5*dx-width/2,.5*dx-width/2,-32.+.5*dx)
    x = origin[0]+dx*np.arange(cells,dtype="f")[:,None,None]
    y = origin[1]+dx*np.arange(cells,dtype="f")[None,:,None]
    z = origin[2]+dx*np.arange(2*n,dtype="f")[None,None,:]
    t = (i-1)/24
    f = i+742
    u = np.clip((f-793)/146,0.,1.)
    cy = 22*u*u*(3-2*u)
    # Ground varies from -20 at the south base to near zero on the north rim.
    downstream = y-.23*(z+17)
    a = np.arctan2(downstream,x)
    r = np.hypot(x,downstream)
    base = -np.clip(.6*(58-np.hypot(x,y+cy)),0,22)
    h = z-base
    fold = 1.47*np.sin(5*a)+1.12*np.sin(11*a+.03*f)
    roll = np.sin(12*a-1.72*t+.27*h)+.64*np.sin(19*a+1.12*t-.45*h)
    shoulder = 33+fold+.24*h+2.14*roll
    pulse = .56+.26*np.sin(8*a+1.9*t)+.18*np.sin(23*a-2.2*t)
    noise = (np.sin(.59*x+.24*downstream-.79*t)*np.cos(.47*y+.51*h-2.1*t)+
             .46*np.cos(1.14*x-.87*y+.62*h-2.83*t))
    rho = np.exp(-((r-shoulder)/(5.3+1.6*pulse))**2-((h-4-3*pulse-1.7*roll)/(6+4*pulse))**2)
    rho *= np.clip(.66+.51*pulse+.31*noise,0.,1.65)
    # Roll off before all domain faces, including the ends of the cropped Z slab.
    for coord,extent in ((x,width/2),(y,width/2),(z+32-n*dx,n*dx)):
        rho *= np.clip((extent-abs(coord)-.5*dx)/4.,0,1)
    rho[rho<.005] = 0
    return np.ascontiguousarray(rho,dtype="f"), origin


def bake_collar(vdb, out, width, cells, frames):
    if width<88 or cells<16 or frames<1:
        raise ValueError("Collar needs at least 88 m, 16 cells and 1 frame")
    start = perf_counter()
    out.mkdir(parents=True,exist_ok=True)
    manifest = out/"manifest.json"
    manifest.unlink(missing_ok=True)
    stats = []
    for i in range(1,frames+1):
        field,origin = collar_density(i,width,cells)
        grid = vdb.FloatGrid()
        grid.name = "density"
        grid.copyFromArray(field)
        grid.saveFloatAsHalf = True
        grid.gridClass = vdb.GridClass.FOG_VOLUME
        transform = vdb.createLinearTransform(width/cells)
        (transform.translate if hasattr(transform, "translate") else transform.postTranslate)(origin)
        grid.transform = transform
        dest = out/f"fluid_data_{i:04d}.vdb"
        temp = dest.with_suffix(".part.vdb")
        vdb.write(str(temp),grids=[grid])
        check = vdb.read(str(temp),"density")
        count = check.activeVoxelCount()
        if not count or not check.saveFloatAsHalf or not 0<check.evalMinMax()[1]<2:
            raise RuntimeError(f"Invalid density {temp}")
        bounds = [check.transform.indexToWorld(p) for p in check.evalActiveVoxelBoundingBox()]
        temp.replace(dest)
        stats.append(dict(active=count,bounds=bounds,bytes=dest.stat().st_size))
    summary = dict(version=3,name=out.name,frames=frames,width=width,cells=cells,
                   peak=max(c["active"] for c in stats),minimum=min(c["active"] for c in stats),
                   bytes=sum(c["bytes"] for c in stats),density_half=True,seconds=round(perf_counter()-start,3))
    tmp = manifest.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(summary,grids=stats),indent=2))
    tmp.replace(manifest)
    print(summary,flush=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
