"""Generate delicate curling buoyant cigarette smoke OpenVDB sequence (Blender built-in pyopenvdb + numpy).

Runs inside Blender --background --python make_smoke_vdb.py.
Outputs 72 smooth frames (0.04s/step, cyclic-friendly wispy laminar-to-turbulent plume)
into day4-voight-kampff/cache/smoke_vdb/smoke_0001.vdb .. smoke_0072.vdb.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

try:
    import openvdb as vdb
except ImportError:
    import pyopenvdb as vdb  # type: ignore

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = PROJECT_ROOT / "cache" / "smoke_vdb"


def build_smoke_sequence(num_frames: int = 72) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Domain: 0.44 x 0.44 x 0.88 m, voxel size = 0.006875 m (64 x 64 x 128)
    nx, ny, nz = 64, 64, 128
    voxel = 0.006875
    half_x = (nx * voxel) * 0.5
    half_y = (ny * voxel) * 0.5

    xs = (np.arange(nx, dtype=np.float32) + 0.5) * voxel - half_x
    ys = (np.arange(ny, dtype=np.float32) + 0.5) * voxel - half_y
    zs = (np.arange(nz, dtype=np.float32) + 0.5) * voxel
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")

    z_norm = np.clip(Z / (nz * voxel), 0.0, 1.0)
    # Height envelope: smooth fade-in from ember tip, graceful wispy taper into lamp beam
    height_env = np.clip(Z / 0.025, 0.0, 1.0) * (1.0 - z_norm) ** 0.72

    for fi in range(num_frames):
        # Seamless phase over [0, 2*pi)
        ang = (fi / float(num_frames)) * 2.0 * math.pi
        # Upward convection drift (wavelength matched to height for seamless loop)
        k1 = 2.0 * math.pi * 2.0
        k2 = 2.0 * math.pi * 5.0
        k3 = 2.0 * math.pi * 9.0

        # Laminar thin ribbon at bottom (Z < 0.14 m) transitioning into gentle helical curl
        turb = np.clip((Z - 0.08) / 0.42, 0.0, 1.0) ** 1.25
        cx = (
            0.012 * np.sin(k1 * z_norm - ang) * (0.25 + 1.8 * turb)
            + 0.026 * np.sin(k2 * z_norm - 2.0 * ang + 0.9) * turb
            + 0.014 * np.cos(k3 * z_norm - 3.0 * ang + 2.1) * (turb ** 1.3)
            + 0.032 * (z_norm ** 1.5)  # slight draft toward window/lamp
        )
        cy = (
            0.010 * np.cos(k1 * z_norm - ang + 0.5) * (0.25 + 1.8 * turb)
            + 0.024 * np.cos(k2 * z_norm - 2.0 * ang + 1.7) * turb
            + 0.013 * np.sin(k3 * z_norm - 3.0 * ang + 0.4) * (turb ** 1.3)
            + 0.020 * (z_norm ** 1.4)
        )

        # Dual intertwined wispy filaments (classic real cigarette smoke look)
        dx1 = X - cx
        dy1 = Y - cy
        r1 = np.sqrt(dx1 * dx1 + dy1 * dy1)

        # Secondary ribbon peeling off above 0.16 m
        sep = 0.024 * turb
        cx2 = cx + sep * np.cos(k2 * z_norm - ang + 1.1)
        cy2 = cy + sep * np.sin(k2 * z_norm - ang + 1.1)
        r2 = np.sqrt((X - cx2) ** 2 + (Y - cy2) ** 2)

        # Radius expands from 4.5 mm laminar thread to ~4.8 cm airy veil
        sig1 = 0.0048 + 0.044 * (z_norm ** 1.15)
        sig2 = 0.0065 + 0.056 * (z_norm ** 1.10)

        # Ribbon curl modulation so smoke has silky translucent folds rather than a solid tube
        fold = 0.62 + 0.38 * np.sin(18.0 * X + 14.0 * Y + k2 * z_norm - 2.0 * ang)
        fold2 = 0.58 + 0.42 * np.cos(-15.0 * X + 19.0 * Y + k3 * z_norm - 3.0 * ang)

        d1 = np.exp(-0.5 * (r1 / sig1) ** 2) * fold
        d2 = 0.65 * np.exp(-0.5 * (r2 / sig2) ** 2) * fold2 * np.clip((Z - 0.05) / 0.15, 0.0, 1.0)

        density = (d1 + d2) * height_env * 2.4
        density[density < 0.012] = 0.0
        density = np.ascontiguousarray(density.astype(np.float32))

        grid = vdb.FloatGrid()
        grid.name = "density"
        grid.copyFromArray(density)
        t = vdb.createLinearTransform(voxelSize=voxel)
        (t.translate if hasattr(t, "translate") else t.postTranslate)((-half_x, -half_y, 0.0))
        grid.transform = t

        out_path = OUT_DIR / f"smoke_{fi + 1:04d}.vdb"
        vdb.write(str(out_path), grids=[grid])

    print(f"SMOKE_VDB_OK: {num_frames} frames in {OUT_DIR}")


if __name__ == "__main__":
    n = int(sys.argv[sys.argv.index("--frames") + 1]) if "--frames" in sys.argv else 72
    build_smoke_sequence(n)
