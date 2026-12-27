import * as THREE from 'three';

/**
 * GIVERNY — High-Res Procedural PBR Texture Suite (Module 1)
 * Pure native ES module, zero external assets. Generates & caches 10 procedural PBR assets.
 */

let cachedSet = null;

// ---------------------------------------------------------------------------
// Deterministic PRNG & fast periodic math helpers
// ---------------------------------------------------------------------------
function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
const lerp = (a, b, t) => a + (b - a) * t;
function smoothstep(e0, e1, x) {
  const t = clamp((x - e0) / (e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
}
// Monomorphic, division-free smoothstep on pre-normalized t (V8-inlines cleanly in hot pixel loops)
function sstep01(t) {
  t = t < 0 ? 0 : t > 1 ? 1 : t;
  return t * t * (3 - 2 * t);
}
// Pure-arithmetic atan2 (polynomial minimax on [0,1], max error ~1.1e-5 rad; avoids slow libm atan2 calls)
function fastAtan2(y, x) {
  const ax = x < 0 ? -x : x, ay = y < 0 ? -y : y;
  const mx = ax > ay ? ax : ay;
  if (mx === 0) return 0;
  const mn = ax < ay ? ax : ay;
  const z = mn / mx, z2 = z * z;
  let a = z * (0.9998660 + z2 * (-0.3302995 + z2 * (0.1801410 + z2 * (-0.0851330 + z2 * 0.0208351))));
  if (ay > ax) a = Math.PI * 0.5 - a;
  if (x < 0) a = Math.PI - a;
  return y < 0 ? -a : a;
}
// Exact 2x periodic bilinear upsample (512x512 -> 1024x1024) in two separable Float32 passes (~3ms)
function upsampleHeight2x(src, S) {
  const W = S * 2;
  const tmp = new Float32Array(S * W);
  const out = new Float32Array(W * W);
  for (let y = 0; y < S; y++) {
    const so = y * S, to = y * W;
    for (let x = 0; x < S; x++) {
      const l = src[so + (x === 0 ? S - 1 : x - 1)];
      const c = src[so + x];
      const r = src[so + (x + 1 === S ? 0 : x + 1)];
      tmp[to + 2 * x] = l * 0.25 + c * 0.75;
      tmp[to + 2 * x + 1] = c * 0.75 + r * 0.25;
    }
  }
  for (let y = 0; y < S; y++) {
    const r0o = (y === 0 ? S - 1 : y - 1) * W;
    const r1o = y * W;
    const r2o = (y + 1 === S ? 0 : y + 1) * W;
    const o0 = 2 * y * W, o1 = o0 + W;
    for (let x = 0; x < W; x++) {
      out[o0 + x] = tmp[r0o + x] * 0.25 + tmp[r1o + x] * 0.75;
      out[o1 + x] = tmp[r1o + x] * 0.75 + tmp[r2o + x] * 0.25;
    }
  }
  return out;
}
function wrapAngle(a) {
  a = (a + Math.PI) % (2 * Math.PI);
  if (a < 0) a += 2 * Math.PI;
  return a - Math.PI;
}

// Precomputed trig & power tables (avoid slow transcendental calls in hot pixel loops)
const SIN_LUT_SIZE = 8192;
const SIN_LUT = new Float32Array(SIN_LUT_SIZE);
for (let i = 0; i < SIN_LUT_SIZE; i++) SIN_LUT[i] = Math.sin((i / SIN_LUT_SIZE) * Math.PI * 2);
const SIN_STEP = SIN_LUT_SIZE / (Math.PI * 2);
function sinFast(a) {
  return SIN_LUT[((a * SIN_STEP + 0.5) | 0) & (SIN_LUT_SIZE - 1)];
}
function makePowLUT(exp, n = 2048) {
  const t = new Float32Array(n + 1);
  for (let i = 0; i <= n; i++) t[i] = Math.pow(i / n, exp);
  return (u) => {
    if (u <= 0) return 0;
    if (u >= 1) return 1;
    const f = u * n;
    const i = f | 0;
    return t[i] + (t[i + 1] - t[i]) * (f - i);
  };
}

// Periodic lattice value noise (quintic C2 fade -> smooth Sobel normals, zero tile seams)
function makeLattice(px, py, rand) {
  const arr = new Float32Array(px * py);
  for (let i = 0; i < arr.length; i++) arr[i] = rand() * 2 - 1;
  return arr;
}

/**
 * Precomputes a tileable fBm field over UV [0,1)^2.
 * All octave frequencies are integer multiples of integer base periods -> exact periodicity.
 */
function makeFbmField(w, h, basePx, basePy, octaves, seed, gain = 0.5, mode = 'fbm') {
  const rand = mulberry32(seed);
  const out = new Float32Array(w * h);
  let px = Math.max(1, Math.round(basePx));
  let py = Math.max(1, Math.round(basePy));
  let amp = 1, ampSum = 0;

  // Precompute per-column lattice indices & weights once per octave (no floor/mod in 2D loops)
  for (let o = 0; o < octaves; o++) {
    const lat = makeLattice(px, py, rand);
    const x0 = new Int32Array(w), x1 = new Int32Array(w), ux = new Float32Array(w);
    for (let x = 0; x < w; x++) {
      const fx = (x / w) * px;
      const i0 = Math.floor(fx);
      const t = fx - i0;
      x0[x] = i0 % px;
      x1[x] = (x0[x] + 1) % px;
      ux[x] = t * t * (3 - 2 * t);
    }
    for (let y = 0; y < h; y++) {
      const fy = (y / h) * py;
      const j0 = Math.floor(fy);
      const v = fy - j0;
      const vy = v * v * (3 - 2 * v);
      const r0 = (j0 % py) * px;
      const r1 = ((j0 + 1) % py) * px;
      const row = y * w;
      for (let x = 0; x < w; x++) {
        const a = lat[r0 + x0[x]], b = lat[r0 + x1[x]];
        const c = lat[r1 + x0[x]], d = lat[r1 + x1[x]];
        const top = a + (b - a) * ux[x];
        let val = top + ((c + (d - c) * ux[x]) - top) * vy;
        if (mode === 'ridged') val = 1 - Math.abs(val);
        out[row + x] += val * amp;
      }
    }
    ampSum += amp;
    amp *= gain;
    px *= 2;
    py *= 2;
  }
  const invNorm = 1 / ampSum;
  for (let i = 0; i < out.length; i++) out[i] *= invNorm;
  return out;
}

/**
 * Ultra-fast separable periodic row sampler for fixed output raster W x H.
 * Bilinear interpolation is separable: horizontal pass is precomputed once for all
 * fh source rows into an fh x W table; each output scanline then only blends two
 * contiguous rows in memory (zero index lookups in the inner blend loop!).
 */
const hTableCache = new WeakMap();

function makeRowSampler(field, fw, fh, W, H, mirror = false) {
  // Share horizontally interpolated tables across all samplers referencing the same bank field
  let bySize = hTableCache.get(field);
  if (!bySize) { bySize = new Map(); hTableCache.set(field, bySize); }
  const key = `${fw}:${W}`;
  let hTable = bySize.get(key);
  if (!hTable) {
    hTable = new Float32Array(fh * W);
    const x0 = new Int32Array(W), x1 = new Int32Array(W), tx = new Float32Array(W);
    for (let x = 0; x < W; x++) {
      const fx = ((x + 0.5) / W) * fw - 0.5;
      const i0 = Math.floor(fx);
      const wx0 = ((i0 % fw) + fw) % fw;
      x0[x] = wx0;
      x1[x] = wx0 + 1 === fw ? 0 : wx0 + 1;
      tx[x] = fx - i0;
    }
    for (let y = 0; y < fh; y++) {
      const src = y * fw, dst = y * W;
      for (let x = 0; x < W; x++) {
        const a = field[src + x0[x]];
        hTable[dst + x] = a + (field[src + x1[x]] - a) * tx[x];
      }
    }
    bySize.set(key, hTable);
  }

  const rowCache = new Float32Array(W);
  const WMASK = W - 1;
  const isPow2 = (W & WMASK) === 0;

  return {
    prepRow(y, uShift = 0, vShift = 0) {
      let v = (y + 0.5) / H + vShift;
      v -= Math.floor(v);
      const fy = v * fh - 0.5;
      const j0 = Math.floor(fy);
      const ty = fy - j0;
      const wy0 = ((j0 % fh) + fh) % fh;
      const wy1 = wy0 + 1 === fh ? 0 : wy0 + 1;
      const r0 = wy0 * W, r1 = wy1 * W;
      if (uShift === 0 && !mirror) {
        for (let x = 0; x < W; x++) {
          const a = hTable[r0 + x], b = hTable[r1 + x];
          rowCache[x] = a + (b - a) * ty;
        }
      } else if (isPow2) {
        const dx = Math.round(uShift * W) & WMASK;
        if (!mirror) {
          for (let x = 0; x < W; x++) {
            const xx = (x + dx) & WMASK;
            const a = hTable[r0 + xx], b = hTable[r1 + xx];
            rowCache[x] = a + (b - a) * ty;
          }
        } else {
          for (let x = 0; x < W; x++) {
            const xx = (W - 1 - x + dx) & WMASK;
            const a = hTable[r0 + xx], b = hTable[r1 + xx];
            rowCache[x] = a + (b - a) * ty;
          }
        }
      } else {
        const dx = Math.round(uShift * W) % W;
        for (let x = 0; x < W; x++) {
          let xx = mirror ? (W - 1 - x + dx) : (x + dx);
          xx = ((xx % W) + W) % W;
          const a = hTable[r0 + xx], b = hTable[r1 + xx];
          rowCache[x] = a + (b - a) * ty;
        }
      }
    },
    row: rowCache,
  };
}

// Fast anisotropic streak noise (hair-thin fibers along Y or X, periodic, unit-ish normalized)
function makeAnisoStreakField(w, h, alongY, passes, seed) {
  const rand = mulberry32(seed);
  let src = new Float32Array(w * h);
  let dst = new Float32Array(w * h);
  for (let i = 0; i < src.length; i++) src[i] = rand() * 2 - 1;
  for (let p = 0; p < passes; p++) {
    if (alongY) {
      for (let y = 0; y < h; y++) {
        const r2 = y * w;
        const r0 = ((y - 2 + h) % h) * w, r1 = ((y - 1 + h) % h) * w;
        const r3 = ((y + 1) % h) * w, r4 = ((y + 2) % h) * w;
        for (let x = 0; x < w; x++) dst[r2 + x] = (src[r0 + x] + src[r1 + x] + src[r2 + x] + src[r3 + x] + src[r4 + x]) * 0.2;
      }
    } else {
      for (let y = 0; y < h; y++) {
        const row = y * w;
        for (let x = 0; x < w; x++) {
          const xm2 = (x - 2 + w) % w, xm1 = (x - 1 + w) % w, xp1 = (x + 1) % w, xp2 = (x + 2) % w;
          dst[row + x] = (src[row + xm2] + src[row + xm1] + src[row + x] + src[row + xp1] + src[row + xp2]) * 0.2;
        }
      }
    }
    const tmp = src; src = dst; dst = tmp;
  }
  let sq = 0;
  for (let i = 0; i < src.length; i++) sq += src[i] * src[i];
  const norm = 0.48 / (Math.sqrt(sq / src.length) || 1);
  for (let i = 0; i < src.length; i++) src[i] = clamp(src[i] * norm, -1, 1);
  return src;
}

// Shared 512x512 1px white micro-grain for crisp non-blurry micro-tooth / pores at native raster
let microGrainBuf = null;
function getMicroGrain() {
  if (!microGrainBuf) {
    const rand = mulberry32(424242);
    microGrainBuf = new Float32Array(512 * 512);
    for (let i = 0; i < microGrainBuf.length; i++) microGrainBuf[i] = rand() * 2 - 1;
  }
  return microGrainBuf;
}

// Lazy shared periodic noise bank: computed once, reused with periodic shifts & mirrors across textures
let noiseBank = null;
function getNoiseBank() {
  if (!noiseBank) {
    noiseBank = {
      A: makeFbmField(256, 256, 6, 6, 3, 9001, 0.55),        // broad organic patches (period 6)
      B: makeFbmField(256, 256, 14, 14, 3, 9002, 0.52),      // medium mottle / chip / wear (period 14)
      C: makeFbmField(256, 256, 40, 40, 2, 9003, 0.5),       // fine pits / grit / velvet (period 40)
      grainV: makeFbmField(512, 128, 48, 3, 3, 9004, 0.5),   // vertical longitudinal fibers
      grainU: makeFbmField(128, 256, 4, 28, 3, 9005, 0.5),   // horizontal deck grain fibers
    };
  }
  return noiseBank;
}

// ---------------------------------------------------------------------------
// Canvas & texture builders
// ---------------------------------------------------------------------------
function drawUpscaleWrapped(ctx, srcCanvas, size) {
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'medium';
  for (let oy = -1; oy <= 1; oy++) {
    for (let ox = -1; ox <= 1; ox++) {
      ctx.drawImage(srcCanvas, ox * size, oy * size, size, size);
    }
  }
}

function createCanvas(w, h) {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  return { canvas, ctx };
}

function makeTexture(canvas, srgb, repeat) {
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  tex.wrapS = repeat ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping;
  tex.wrapT = repeat ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping;
  tex.anisotropy = 8;
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.generateMipmaps = true;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Physically calibrated Sobel tangent-space normal map.
 * Normalizes Sobel gradients to a target RMS slope (so normals never blow out into
 * saturated R/G extremes) and applies a soft ceiling on steep crevice walls.
 * With CanvasTexture flipY=true, OpenGL convention is nx = -dH/dx, ny = +dH/dy.
 */
function buildNormalCanvas(height, w, h, targetSlope, repeat, maxTilt = 0.8) {
  const { canvas, ctx } = createCanvas(w, h);
  const img = ctx.createImageData(w, h);
  const d = img.data;
  const wLast = w - 1, hLast = h - 1;
  const wrapY = (y) => repeat ? ((y % h) + h) % h : (y < 0 ? 0 : y > hLast ? hLast : y);

  // Estimate RMS gradient via central differences on subsample
  let sq = 0, cnt = 0;
  for (let y = 0; y < h; y += 4) {
    const rU = wrapY(y - 1) * w, rD = wrapY(y + 1) * w;
    for (let x = 2; x < w - 2; x += 4) {
      const dx = height[y * w + x + 1] - height[y * w + x - 1];
      const dy = height[rD + x] - height[rU + x];
      sq += dx * dx + dy * dy; cnt++;
    }
  }
  // Central diff is half of 3x3 Sobel magnitude: normalize directly to tangent slope target
  const rms = Math.sqrt(sq / (cnt || 1)) || 1e-6;
  const strength = (targetSlope * 1.25) / rms;
  const maxTiltSq = maxTilt * maxTilt;
  const hArr = height, out = d;

  const xEdges = [0, wLast];
  for (let y = 0; y < h; y++) {
    const rU = wrapY(y - 1) * w, r1 = y * w, rD = wrapY(y + 1) * w;
    // Left/right wrap-safe single pixels
    for (let e = 0; e < 2; e++) {
      const x = xEdges[e];
      const xm = repeat ? (x - 1 + w) % w : (x > 0 ? x - 1 : 0);
      const xp = repeat ? (x + 1) % w : (x < wLast ? x + 1 : wLast);
      let nx = -(hArr[r1 + xp] - hArr[r1 + xm]) * strength;
      let ny = (hArr[rD + x] - hArr[rU + x]) * strength;
      nx = nx < -maxTilt ? -maxTilt : nx > maxTilt ? maxTilt : nx;
      ny = ny < -maxTilt ? -maxTilt : ny > maxTilt ? maxTilt : ny;
      const inv = 1 / Math.sqrt(nx * nx + ny * ny + 1);
      const j = (r1 + x) * 4;
      out[j] = (nx * inv * 0.5 + 0.5) * 255;
      out[j + 1] = (ny * inv * 0.5 + 0.5) * 255;
      out[j + 2] = (inv * 0.5 + 0.5) * 255;
      out[j + 3] = 255;
    }
    for (let x = 1; x < wLast; x++) {
      let nx = -(hArr[r1 + x + 1] - hArr[r1 + x - 1]) * strength;
      let ny = (hArr[rD + x] - hArr[rU + x]) * strength;
      nx = nx < -maxTilt ? -maxTilt : nx > maxTilt ? maxTilt : nx;
      ny = ny < -maxTilt ? -maxTilt : ny > maxTilt ? maxTilt : ny;
      const inv = 1 / Math.sqrt(nx * nx + ny * ny + 1);
      const j = (r1 + x) * 4;
      out[j] = (nx * inv * 0.5 + 0.5) * 255;
      out[j + 1] = (ny * inv * 0.5 + 0.5) * 255;
      out[j + 2] = (inv * 0.5 + 0.5) * 255;
      out[j + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}
function buildNormalTexture(height, w, h, targetSlope, repeat, maxTilt = 0.8) {
  return makeTexture(buildNormalCanvas(height, w, h, targetSlope, repeat, maxTilt), false, repeat);
}

// ---------------------------------------------------------------------------
// 1. paintedTimber (1024x1024) — Aged Giverny sage-green painted wood
// ---------------------------------------------------------------------------
function buildPaintedTimber() {
  const W = 512, H = 512, N = W * H; // 512 base synthesis
  const OW = 1024, OH = 1024; // Native 1024 Skia vector micro-detail & height merge
  const rand = mulberry32(1001);
  const fiberField = makeFbmField(512, 128, 56, 3, 2, 101, 0.5);
  const grainBroad = makeFbmField(256, 128, 12, 2, 2, 102, 0.5);
  const wearField = makeFbmField(128, 128, 5, 5, 3, 103, 0.55);
  const chipField = makeFbmField(256, 128, 34, 7, 3, 104, 0.55); // elongated along wood grain (no round blobs)
  const streakField = makeAnisoStreakField(512, 256, true, 2, 105);
  const micro = getMicroGrain();

  const sFiber = makeRowSampler(fiberField, 512, 128, W, H);
  const sGrainB = makeRowSampler(grainBroad, 256, 128, W, H);
  const sWear = makeRowSampler(wearField, 128, 128, W, H);
  const sChip = makeRowSampler(chipField, 256, 128, W, H);
  const sStreak = makeRowSampler(streakField, 512, 256, W, H);

  const sinStep1 = new Int32Array(W), sinStep2 = new Int32Array(W);
  for (let x = 0; x < W; x++) { sinStep1[x] = x * 4960; sinStep2[x] = x * 11728; }

  // Pre-splat 6 subtle elongated knots into a periodic field once
  const KF = 256;
  const knotField = new Float32Array(KF * KF);
  for (let k = 0; k < 6; k++) {
    const r = 0.007 + rand() * 0.008;
    const cx = (0.08 + rand() * 0.84) * KF, cy = rand() * KF;
    const sx = r * KF, sy = r * 3.2 * KF;
    const rx = Math.ceil(sx * 4), ry = Math.ceil(sy * 4);
    for (let dy = -ry; dy <= ry; dy++) {
      const yy = ((Math.round(cy) + dy) % KF + KF) % KF;
      for (let dx = -rx; dx <= rx; dx++) {
        const xx = ((Math.round(cx) + dx) % KF + KF) % KF;
        const d2 = ((xx - cx) * (xx - cx)) / (sx * sx) + ((yy - cy) * (yy - cy)) / (sy * sy);
        const val = Math.exp(-d2 * 1.2);
        const idx = yy * KF + xx;
        if (val > knotField[idx]) knotField[idx] = val;
      }
    }
  }
  const sKnot = makeRowSampler(knotField, KF, KF, W, H);

  // Pre-rasterize grain-aligned hairline paint craquelure (R depth + G lip) at native 1024 for height,
  // and re-stroke the exact same vectors onto the 1024 albedo for razor-crisp 1:1 color craquelure.
  const crkC = createCanvas(OW, OH), crkCtx = crkC.ctx;
  crkCtx.fillStyle = '#000000';
  crkCtx.fillRect(0, 0, OW, OH);
  crkCtx.globalCompositeOperation = 'lighter';
  crkCtx.lineCap = 'round';
  crkCtx.lineJoin = 'round';

  function traceWrapped(ctx, pts, n, minX, maxX, minY, maxY) {
    const xo = minX < 4 ? OW : maxX > OW - 4 ? -OW : 0;
    const yo = minY < 4 ? OH : maxY > OH - 4 ? -OH : 0;
    ctx.moveTo(pts[0], pts[1]);
    for (let i = 2; i < n; i += 2) ctx.lineTo(pts[i], pts[i + 1]);
    if (xo !== 0) { ctx.moveTo(pts[0] + xo, pts[1]); for (let i = 2; i < n; i += 2) ctx.lineTo(pts[i] + xo, pts[i + 1]); }
    if (yo !== 0) { ctx.moveTo(pts[0], pts[1] + yo); for (let i = 2; i < n; i += 2) ctx.lineTo(pts[i], pts[i + 1] + yo); }
    if (xo !== 0 && yo !== 0) { ctx.moveTo(pts[0] + xo, pts[1] + yo); for (let i = 2; i < n; i += 2) ctx.lineTo(pts[i] + xo, pts[i + 1] + yo); }
  }

  const buckets = [[], [], [], []];
  const crackWidths = [0.62, 0.82, 1.04, 1.28];
  const crackVals = [120, 158, 192, 224];
  const ptsBuf = new Float32Array(64);
  for (let b = 0; b < 4; b++) {
    crkCtx.beginPath();
    crkCtx.lineWidth = crackWidths[b];
    crkCtx.strokeStyle = `rgb(${crackVals[b]},0,0)`;
    const count = 46 + b * 8;
    for (let c = 0; c < count; c++) {
      let px = rand() * OW, py = rand() * OH, minX = px, maxX = px, minY = py, maxY = py;
      const segs = 6 + ((rand() * 9) | 0);
      const drift = (rand() - 0.5) * 1.4;
      let wob = (rand() - 0.5) * 2, n = 2;
      ptsBuf[0] = px; ptsBuf[1] = py;
      for (let s = 0; s < segs; s++) {
        wob = wob * 0.6 + (rand() - 0.5) * 1.4;
        px += drift + wob;
        py += 9 + rand() * 13;
        if (px < minX) minX = px; if (px > maxX) maxX = px;
        if (py < minY) minY = py; if (py > maxY) maxY = py;
        ptsBuf[n++] = px; ptsBuf[n++] = py;
      }
      traceWrapped(crkCtx, ptsBuf, n, minX, maxX, minY, maxY);
      buckets[b].push(Float32Array.from(ptsBuf.subarray(0, n)), minX, maxX, minY, maxY);
    }
    crkCtx.stroke();
  }
  const crkD = crkCtx.getImageData(0, 0, OW, OH).data;

  const albedo = createCanvas(W, H);
  const aImg = albedo.ctx.createImageData(W, H);
  const ad = aImg.data;
  const roughC = createCanvas(W, H);
  const rImg = roughC.ctx.createImageData(W, H);
  const rd = rImg.data;
  const height = new Float32Array(N);

  const LUT = SIN_LUT;
  for (let y = 0; y < H; y++) {
    sFiber.prepRow(y, 0, 0); sGrainB.prepRow(y, 0.31, 0.17); sWear.prepRow(y, 0.62, 0.41);
    sChip.prepRow(y, 0.19, 0.57); sStreak.prepRow(y, 0.0, 0.0); sKnot.prepRow(y);
    const fRow = sFiber.row, gRow = sGrainB.row, wRow = sWear.row, cRow = sChip.row;
    const stRow = sStreak.row, kRow = sKnot.row;
    const mgRow = (y & 511) << 9;
    const rowOff = y * W;

    for (let x = 0; x < W; x++) {
      const i = rowOff + x, j = i * 4;
      const knotDark = kRow[x];

      // Longitudinal wood fibers: wavy fBm bundles + hairline streaks + fine LUT striations
      const gf = fRow[x], gb = gRow[x];
      const st = stRow[x] * 0.68 + stRow[(x + 97) & 511] * 0.32;
      const mg = micro[mgRow | x];
      let grain = gf * 0.62 + gb * 0.55; grain = grain < -1 ? -1 : grain > 1 ? 1 : grain;
      const fibSin1 = LUT[(sinStep1[x] + ((grain * 3390) | 0)) & 8191];
      const fibSin2 = LUT[(sinStep2[x] + ((grain * 5340) | 0)) & 8191];
      const fiberFine = fibSin1 * 0.42 + fibSin2 * 0.24 + st * 0.62;

      const wear = wRow[x], chipRaw = cRow[x];

      // Plank arris/chamfer zone (u=0 and u=1 are the face edges on every swept timber face)
      const x01 = x < 256 ? x + 0.5 : 511.5 - x; // edge distance in px [0.5..256] at 512 base
      const edgeZone = 1 - sstep01((x01 - 3.0) * 0.0328);
      let et = (wRow[(x + 97) & 511] - 0.02) * 3.4;
      et = et < 0 ? 0 : et > 1 ? 1 : et * et * (3 - 2 * et);
      const edgeWear = edgeZone * et;

      // Fiber-aligned flaking paint concentrated on worn arrises & weathered chips (crisp flake boundary)
      const chipScore = chipRaw * 0.66 + gf * 0.26 + wear * 0.32 + knotDark * 0.55 + edgeWear * 0.30 - 0.405;
      let paintMask = (chipScore + 0.004) * -95.0 + 1;
      paintMask = paintMask < 0 ? 0 : paintMask > 1 ? 1 : paintMask * paintMask * (3 - 2 * paintMask);

      // Subtle moss only in tiny protected damp pockets
      let mt = (wRow[(x + 193) & 511] - cRow[(x + 79) & 511] * 0.5 - 0.22) * 4.0;
      mt = mt < 0 ? 0 : mt > 1 ? 1 : mt * mt * (3 - 2 * mt);
      const moss = mt * (1 - paintMask * 0.6);

      // Giverny sage-green paint (#4d6b56..#638068) with chalky UV fade & fine grain telegraphing
      let tone = 0.5 + grain * 0.62 + fiberFine * 0.22 + wear * 0.18; tone = tone < 0 ? 0 : tone > 1 ? 1 : tone;
      let pr = 76 + 23 * tone + fiberFine * 4.6;
      let pg = 105 + 22 * tone + fiberFine * 5.6;
      let pb = 84 + 19 * tone + fiberFine * 4.6;
      let ct = (wear - 0.08) * 2.2; ct = ct < 0 ? 0 : ct > 1 ? 1 : ct * ct * (3 - 2 * ct);
      const chalk = ct * 0.22;
      pr += (122 - pr) * chalk; pg += (142 - pg) * chalk; pb += (120 - pb) * chalk;

      // Warm weathered grey-amber cedar beneath (darker burnished cedar along rubbed edges, strong grain inside)
      let oakTone = 0.5 + fiberFine * 0.56 + grain * 0.36 + st * 0.24; oakTone = oakTone < 0 ? 0 : oakTone > 1 ? 1 : oakTone;
      const cedarLift = (1 - edgeWear * 0.55) * 12;
      let or = 100 + 44 * oakTone + cedarLift;
      let og = 73 + 35 * oakTone + cedarLift * 0.8;
      let ob = 47 + 24 * oakTone + cedarLift * 0.55;
      if (knotDark > 0.2) {
        const kd = knotDark * 0.55;
        or += (74 - or) * kd; og += (52 - og) * kd; ob += (33 - ob) * kd;
      }

      const thinWear = edgeWear * 0.42;
      pr += (or - pr) * thinWear; pg += (og - pg) * thinWear; pb += (ob - pb) * thinWear;

      const invP = 1 - paintMask;
      let r = or * invP + pr * paintMask;
      let g = og * invP + pg * paintMask;
      let b = ob * invP + pb * paintMask;

      // Crisp lifted-paint rim highlight right at flake boundary
      const lipD = chipScore * 210;
      const lip = lipD > -1.6 && lipD < 1.6 ? (1 - (lipD * lipD) * 0.390625) * 11 : 0;
      r += lip * 1.05; g += lip * 1.08; b += lip;

      const mAmt = moss * 0.32;
      r += (54 - r) * mAmt; g += (78 - g) * mAmt; b += (38 - b) * mAmt;
      r += mg * 1.4; g += mg * 1.5; b += mg * 1.3;

      ad[j] = r; ad[j + 1] = g; ad[j + 2] = b; ad[j + 3] = 255;

      const bt = sstep01((chipScore + 0.0035) * 110);
      const grainRelief = grain * 0.0075 + fiberFine * 0.0058 + gb * 0.006;
      height[i] = 0.34 + bt * 0.058 + grainRelief * (0.55 + 0.45 * invP) + moss * 0.012 - knotDark * 0.007;

      let rg = 0.52 + 0.23 * paintMask + wear * 0.035 + grain * 0.018 + st * 0.022 - edgeWear * 0.09 - invP * 0.08;
      if (wear > 0.16 && paintMask > 0.5) {
        let wt = (wear - 0.16) * 1.9; wt = wt < 0 ? 0 : wt > 1 ? 1 : wt;
        rg += (0.86 - rg) * wt * paintMask;
      }
      rg += (0.88 - rg) * moss;
      if (rg < 0.42) rg = 0.42; else if (rg > 0.86) rg = 0.86;
      const rv = rg * 255;
      rd[j] = rv; rd[j + 1] = rv; rd[j + 2] = rv; rd[j + 3] = 255;
    }
  }
  albedo.ctx.putImageData(aImg, 0, 0);
  roughC.ctx.putImageData(rImg, 0, 0);

  // Native 1024 canvases: single high-quality upscale of base synthesis + native vector micro-craft
  const mapC = createCanvas(OW, OH), rghBig = createCanvas(OW, OH);
  const mctx = mapC.ctx;
  mctx.imageSmoothingEnabled = true; mctx.imageSmoothingQuality = 'high';
  mctx.drawImage(albedo.canvas, 0, 0, OW, OH);
  rghBig.ctx.imageSmoothingEnabled = true; rghBig.ctx.imageSmoothingQuality = 'high';
  rghBig.ctx.drawImage(roughC.canvas, 0, 0, OW, OH);

  mctx.lineCap = 'round'; mctx.lineJoin = 'round';
  // 1) Hair-thin native 1024 longitudinal wood fiber striations (dark lines & pale lifted fibers)
  for (let pass = 0; pass < 2; pass++) {
    mctx.beginPath();
    mctx.lineWidth = pass === 0 ? 0.8 : 1.05;
    mctx.strokeStyle = pass === 0 ? 'rgba(50,72,54,0.20)' : 'rgba(134,154,126,0.15)';
    const nFib = pass === 0 ? 520 : 420;
    for (let f = 0; f < nFib; f++) {
      const fx0 = 12 + rand() * (OW - 24), fy0 = rand() * OH, len = 60 + rand() * 260;
      const drift = (rand() - 0.5) * 3.0;
      for (const oy of [0, -OH]) {
        mctx.moveTo(fx0, fy0 + oy);
        let px = fx0, py = fy0;
        for (let s = 1; s <= 5; s++) {
          px = fx0 + drift * (s / 5) + Math.sin(s * 1.7 + f) * 0.9;
          py = fy0 + (len * s) / 5;
          mctx.lineTo(px, py + oy);
        }
      }
    }
    mctx.stroke();
  }

  // 2) Native 1024 hairline paint craquelure + curled flake lips + tiny cross-checks on albedo
  for (let b = 0; b < 4; b++) {
    const arr = buckets[b];
    mctx.beginPath();
    mctx.lineWidth = crackWidths[b];
    mctx.strokeStyle = `rgba(44,57,40,${0.24 + b * 0.05})`;
    for (let k = 0; k < arr.length; k += 5) {
      traceWrapped(mctx, arr[k], arr[k].length, arr[k + 1], arr[k + 2], arr[k + 3], arr[k + 4]);
    }
    mctx.stroke();
  }
  mctx.beginPath();
  mctx.lineWidth = 0.7;
  mctx.strokeStyle = 'rgba(166,184,150,0.24)';
  for (let b = 1; b < 4; b++) {
    const arr = buckets[b];
    for (let k = 0; k < arr.length; k += 15) { // sparse subset (1 in 3 cracks gets a visible lip)
      const p = arr[k], n = p.length;
      if (n >= 12) {
        const half = (n >> 2) & ~1, s0 = half, s1 = Math.min(n, half + 8);
        mctx.moveTo(p[s0] + 1.25, p[s0 + 1]);
        for (let i = s0 + 2; i < s1; i += 2) mctx.lineTo(p[i] + 1.25, p[i + 1]);
        if (p[s0] + 1.25 < 4) { mctx.moveTo(p[s0] + OW + 1.25, p[s0 + 1]); for (let i = s0 + 2; i < s1; i += 2) mctx.lineTo(p[i] + OW + 1.25, p[i + 1]); }
      }
    }
  }
  mctx.stroke();
  // Tiny cross-check ticks on albedo (delicate horizontal paint checking perpendicular to grain)
  mctx.beginPath();
  mctx.lineWidth = 0.6;
  mctx.strokeStyle = 'rgba(52,66,46,0.2)';
  for (let c = 0; c < 190; c++) {
    const cx0 = 10 + rand() * (OW - 20), cy0 = rand() * OH, l = 3 + rand() * 9;
    mctx.moveTo(cx0, cy0); mctx.lineTo(cx0 + l, cy0 + (rand() - 0.5) * 2);
  }
  mctx.stroke();
  // Crisp warm-cedar edge-wear ticks along u=0 and u=1 plank arrises (native resolution)
  mctx.beginPath();
  mctx.lineWidth = 1.0;
  mctx.strokeStyle = 'rgba(132,92,58,0.36)';
  for (let c = 0; c < 260; c++) {
    const left = (c & 1) === 0;
    const cx0 = left ? rand() * 42 : OW - 42 + rand() * 42;
    const cy0 = rand() * OH, w = 2 + rand() * 9, h = 1 + rand() * 3;
    mctx.moveTo(cx0, cy0); mctx.lineTo(cx0 + w, cy0 + h);
  }
  mctx.stroke();

  // Native 1024 height = exact 2x bilinear macro height + native hairline crack grooves + fine fiber relief
  const h1024 = upsampleHeight2x(height, W);
  const warpRow = new Int32Array(OH);
  for (let y = 0; y < OH; y++) warpRow[y] = ((Math.sin(y * 0.013) * 1200 + Math.sin(y * 0.041) * 500) | 0);
  for (let y = 0; y < OH; y++) {
    const row = y * OW, rowB = row * 4, wy = warpRow[y];
    for (let x = 0; x < OW; x++) {
      const i = row + x, j = rowB + x * 4;
      const fib = LUT[(x * 2480 + wy) & 8191] * 0.0028 + LUT[(x * 5864 + wy) & 8191] * 0.0014;
      h1024[i] += fib - crkD[j] * 0.0000714286 + crkD[j + 1] * 0.0000333333;
    }
  }
  const nrmC = buildNormalCanvas(h1024, OW, OH, 0.23, true, 0.62);
  return { map: makeTexture(mapC.canvas, true, true), normalMap: makeTexture(nrmC, false, true), roughnessMap: makeTexture(rghBig.canvas, false, true) };
}

// ---------------------------------------------------------------------------
// 2. deckWood (1024x1024) — Weathered cedar/oak deck planks
// ---------------------------------------------------------------------------
function buildDeckWood() {
  const W = 512, H = 512, N = W * H; // 512 base synthesis
  const OW = 1024, OH = 1024; // Native 1024 vector micro-grain & normal detail
  const WMASK = W - 1;
  const PLANKS = 8;
  const rand = mulberry32(2002);
  const grainField = makeFbmField(512, 128, 5, 14, 3, 201, 0.5);
  const crackField = makeFbmField(512, 128, 9, 34, 3, 203, 0.5);
  const patinaField = makeFbmField(128, 128, 4, 4, 3, 204, 0.55);
  const streakField = makeAnisoStreakField(512, 256, false, 2, 205);
  const micro = getMicroGrain();

  const plankTint = [];
  for (let j = 0; j < PLANKS; j++) {
    plankTint.push({
      l: (rand() - 0.5) * 20,
      warm: (rand() - 0.5) * 12,
      grey: rand(), // per-board UV silvering variation
      off: rand() * 10,
      ringP: 142 + ((rand() * 46) | 0),
    });
  }
  const sGrain = makeRowSampler(grainField, 512, 128, W, H);
  const sCrack = makeRowSampler(crackField, 512, 128, W, H);
  const sPatina = makeRowSampler(patinaField, 128, 128, W, H);
  const sStreak = makeRowSampler(streakField, 512, 256, W, H);
  const sawStepX = new Int32Array(W);
  for (let x = 0; x < W; x++) sawStepX[x] = x * 1376; // 86 integer cycles across 512px
  const LUT = SIN_LUT;
  const buttDistTabs = [];
  for (let j = 0; j < PLANKS; j++) {
    const rp = (j * 0.6180339) % 1;
    const tab = new Float32Array(W);
    for (let x = 0; x < W; x++) {
      const bp = (((x + 0.5) / W * 2 + rp) % 1 + 1) % 1;
      tab[x] = bp < 0.5 ? bp : 1 - bp;
    }
    buttDistTabs.push(tab);
  }

  const albedo = createCanvas(W, H);
  const aImg = albedo.ctx.createImageData(W, H);
  const ad = aImg.data;
  const roughC = createCanvas(W, H);
  const rImg = roughC.ctx.createImageData(W, H);
  const rd = rImg.data;
  const height = new Float32Array(N);

  for (let y = 0; y < H; y++) {
    const v = (y + 0.5) / H;
    const pv = v * PLANKS;
    const rowIdx = Math.floor(pv) % PLANKS;
    const py = pv - Math.floor(pv);
    const pt = plankTint[rowIdx];

    const uShiftG = pt.off * 0.13;
    const vShiftG = py * 0.75 + rowIdx * 0.31 - v;
    const vShiftC = py * 0.45 + rowIdx * 0.23 - v;
    const uShiftC = pt.off * 0.07;
    sGrain.prepRow(y, uShiftG, vShiftG);
    sCrack.prepRow(y, uShiftC, vShiftC);
    sPatina.prepRow(y, 0.43, 0.26);
    sStreak.prepRow(y, pt.off * 0.29, py * 0.62 + rowIdx * 0.17 - v);

    const gRow = sGrain.row, cRow = sCrack.row, pRow = sPatina.row, stRow = sStreak.row;
    const mgRow = (y & 511) << 9;

    const centerProfile = Math.exp(-((py - 0.5) * (py - 0.5)) * 13.7174);
    const greyK = 0.25 + 0.5 * pt.grey;
    const baseR = 126 - 8 * greyK + pt.l + pt.warm * 0.8;
    const baseG = 100 + 2 * greyK + pt.l * 0.86 + pt.warm * 0.3;
    const baseB = 72 + 14 * greyK + pt.l * 0.72;
    const buttTab = buttDistTabs[rowIdx];
    const fineBaseIdx = (py * pt.ringP * 8192 + rowIdx * 1394) | 0;
    const sawBasePhase = (py * 3440.64 + rowIdx * 5734.4) | 0;
    const greySilverK = 0.35 + 0.55 * pt.grey;

    for (let x = 0; x < W; x++) {
      const i = y * W + x, j = i * 4;

      const gf = gRow[x];
      const warpPx = (gf * 13) | 0;
      const st = stRow[(x + warpPx) & WMASK] * 0.7 + stRow[(x - (warpPx >> 1) + 313) & WMASK] * 0.3;
      const ff = LUT[(fineBaseIdx + ((gf * 8345) | 0)) & 8191] * 0.74 + LUT[((fineBaseIdx * 2 + ((gf * 3911) | 0)) & 8191)] * 0.26;
      let grain = gf * 0.52 + ff * 0.30 + st * 0.56;
      grain = grain < -1 ? -1 : grain > 1 ? 1 : grain;

      let pyw = py + gf * 0.005; pyw = pyw < 0 ? 0 : pyw > 1 ? 1 : pyw;
      const pyEdgePx = pyw < 0.5 ? pyw : 1 - pyw; // 0..0.5 within plank band
      const edgeDist = pyEdgePx;

      // Butt-joint end grain (precomputed exact table)
      const buttDist = buttTab[x];
      const buttSeam = 1 - sstep01((buttDist - 0.0008) * 714.2857);
      const endZone = 1 - sstep01((buttDist - 0.004) * 35.7143);

      // Crisp narrow physical joint + soft chamfer AO
      const seamCore = 1 - sstep01((edgeDist - 0.0016) * 384.615);
      const seamAO = 1 - sstep01((edgeDist - 0.003) * 40.0);
      const bevel = sstep01((edgeDist - 0.006) * 12.6582);

      const cr = cRow[x];
      const crackThreshold = 0.74 - 0.18 * Math.min(1, (1 - bevel) * 1.6 + buttSeam);
      const crAbs = Math.abs(cr) * 0.85 + Math.abs(gf) * 0.28;
      let stT = (crAbs - crackThreshold) * 21.0;
      const split = stT < 0 ? 0 : stT > 1 ? 1 : stT * stT * (3 - 2 * stT);

      const mg = micro[mgRow | x];
      const pore = mg < -0.78 ? (-0.78 - mg) * 2.4 : 0;
      const pitField = st > 0.55 ? (st - 0.55) * 0.8 : 0;

      const centerWear = centerProfile * sstep01((pRow[x] + 0.35) * 1.33333);
      const dampNoise = pRow[(x + 433) & WMASK] * 0.5 + 0.5 + st * 0.08;
      let dampEdge = (1 - sstep01((edgeDist - 0.025) * 6.89655)) * (0.4 + 0.6 * dampNoise) + sstep01((dampNoise - 0.64) * 4.16667) * 0.3;
      dampEdge = dampEdge < 0 ? 0 : dampEdge > 1 ? 1 : dampEdge;

      const sawAmp = sstep01((pRow[(x + 211) & WMASK] + gf * 0.2 + 0.1) * 2.08333);
      const saw = LUT[(sawStepX[x] + sawBasePhase + ((gf * 587) | 0)) & 8191] * sawAmp;

      let r = baseR + grain * 21 + ff * 4.5 + st * 6 + mg * 2.2 + saw * 1.8;
      let g = baseG + grain * 17 + ff * 3.8 + st * 5 + mg * 2.0 + saw * 1.6;
      let b = baseB + grain * 13 + ff * 3.0 + st * 4 + mg * 1.8 + saw * 1.4;

      const silver = sstep01(((0.5 + st * 0.55 + gf * 0.4) * greySilverK) * 2.0) * (1 - dampEdge * 0.7) * 0.38;
      r += (160 - r) * silver; g += (154 - g) * silver; b += (142 - b) * silver;
      let lateA = -ff * 0.6 - ff * st * 0.3; lateA = lateA < 0 ? 0 : lateA > 0.35 ? 0.35 : lateA;
      r += (88 - r) * lateA; g += (63 - g) * lateA; b += (42 - b) * lateA;

      let a = centerWear * 0.42;
      r += (148 + grain * 16 - r) * a;
      g += (115 + grain * 12 - g) * a;
      b += (80 + grain * 9 - b) * a;

      a = dampEdge * 0.52;
      r += (72 + grain * 13 - r) * a;
      g += (57 + grain * 10 - g) * a;
      b += (41 + grain * 8 - b) * a;

      if (endZone > 0.001) {
        a = endZone * (0.42 + 0.22 * dampNoise);
        r += (62 + st * 10 - r) * a; g += (48 + st * 8 - g) * a; b += (35 + st * 6 - b) * a;
      }

      a = split * 0.82;
      r += (36 - r) * a; g += (27 - g) * a; b += (19 - b) * a;
      if (pore > 0) {
        a = pore * 0.5;
        r += (48 - r) * a; g += (38 - g) * a; b += (28 - b) * a;
      }

      const chamferA = seamAO * 0.42;
      r += (46 - r) * chamferA; g += (36 - g) * chamferA; b += (26 - b) * chamferA;
      const gap = seamCore > buttSeam ? seamCore : buttSeam;
      r += (24 - r) * gap; g += (19 - g) * gap; b += (14 - b) * gap;

      ad[j] = r; ad[j + 1] = g; ad[j + 2] = b; ad[j + 3] = 255;
      height[i] = 0.25 + bevel * 0.42 - gap * 0.18 - seamAO * 0.05
        + grain * 0.012 + st * 0.0085 + ff * 0.0032 + saw * 0.0022
        - split * 0.052 - buttSeam * 0.1 - pore * 0.022 - pitField * 0.012;

      let rg = 0.74 + grain * 0.035 + st * 0.05 + silver * 0.08 + pore * 0.14 + pitField * 0.1 + saw * 0.016;
      rg += (0.58 - rg) * (centerWear * 0.72);
      rg += (0.85 - rg) * (dampEdge * 0.55);
      rg += split * 0.1;
      const rc = (rg < 0.5 ? 0.5 : rg > 0.96 ? 0.96 : rg) * 255;
      rd[j] = rc; rd[j + 1] = rc; rd[j + 2] = rc; rd[j + 3] = 255;
    }
  }
  albedo.ctx.putImageData(aImg, 0, 0);
  roughC.ctx.putImageData(rImg, 0, 0);

  // Native 1024 canvases: single clean upscale + native Skia micro-grain & cross-saw vector overlays
  const mapC = createCanvas(OW, OH), rghBig = createCanvas(OW, OH);
  const mctx = mapC.ctx;
  mctx.imageSmoothingEnabled = true; mctx.imageSmoothingQuality = 'high';
  mctx.drawImage(albedo.canvas, 0, 0, OW, OH);
  rghBig.ctx.imageSmoothingEnabled = true; rghBig.ctx.imageSmoothingQuality = 'high';
  rghBig.ctx.drawImage(roughC.canvas, 0, 0, OW, OH);

  // Plank band height at 1024 is 128px; all fibers stay inside their band (zero cross-plank bleed, exact wrap)
  const BAND = OW / PLANKS;
  mctx.lineCap = 'round';
  mctx.beginPath();
  mctx.lineWidth = 0.85;
  mctx.strokeStyle = 'rgba(180,170,150,0.24)';
  for (let r = 0; r < PLANKS; r++) {
    const yMin = r * BAND + 7, yMax = r * BAND + BAND - 7;
    for (let f = 0; f < 95; f++) {
      const x0 = rand() * OW, y0 = yMin + rand() * (yMax - yMin), len = 55 + rand() * 300;
      const slope = (rand() - 0.5) * 3.2;
      for (const ox of [0, -OW]) {
        mctx.moveTo(x0 + ox, y0);
        mctx.lineTo(x0 + len * 0.5 + ox, y0 + slope * 0.5);
        mctx.lineTo(x0 + len + ox, y0 + slope);
      }
    }
  }
  mctx.stroke();
  mctx.beginPath();
  mctx.lineWidth = 0.95;
  mctx.strokeStyle = 'rgba(80,56,36,0.22)';
  for (let r = 0; r < PLANKS; r++) {
    const yMin = r * BAND + 7, yMax = r * BAND + BAND - 7;
    for (let f = 0; f < 70; f++) {
      const x0 = rand() * OW, y0 = yMin + rand() * (yMax - yMin), len = 40 + rand() * 240;
      const slope = (rand() - 0.5) * 3.0;
      for (const ox of [0, -OW]) {
        mctx.moveTo(x0 + ox, y0);
        mctx.lineTo(x0 + len * 0.5 + ox, y0 + slope * 0.5);
        mctx.lineTo(x0 + len + ox, y0 + slope);
      }
    }
  }
  mctx.stroke();
  mctx.beginPath();
  mctx.lineWidth = 0.8;
  mctx.strokeStyle = 'rgba(204,192,168,0.15)';
  for (let r = 0; r < PLANKS; r++) {
    const yBase = r * BAND;
    for (let s = 0; s < 85; s++) {
      const x0 = rand() * OW, y0 = yBase + 10 + rand() * (BAND - 44), dy = 10 + rand() * 18, dx = 1.5 + rand() * 2.5;
      for (const ox of [0, -OW]) {
        mctx.moveTo(x0 + ox, y0);
        mctx.quadraticCurveTo(x0 + dx * 1.2 + ox, y0 + dy * 0.5, x0 + dx * 0.6 + ox, y0 + dy);
      }
    }
  }
  mctx.stroke();

  // Native 1024 height merge: exact 2x base height + crisp native fine grain & cross-saw chatter
  const h1024 = upsampleHeight2x(height, W);
  const bandPhase = new Int32Array(OH), sawPhase = new Int32Array(OH);
  for (let y = 0; y < OH; y++) {
    const pyB = (y % BAND) / BAND, rIdx = (y / BAND) | 0;
    bandPhase[y] = (pyB * 176 * 8192 + rIdx * 997) | 0;
    sawPhase[y] = (pyB * 0.42 * 8192 + rIdx * 5734) | 0;
  }
  for (let y = 0; y < OH; y++) {
    const row = y * OW, bp = bandPhase[y], sp = sawPhase[y];
    for (let x = 0; x < OW; x++) {
      const i = row + x;
      const fg = LUT[(bp + x * 3) & 8191] * 0.0038;
      const sw = LUT[(x * 688 + sp) & 8191] * 0.0026;
      h1024[i] += fg + sw;
    }
  }
  const nrmC = buildNormalCanvas(h1024, OW, OH, 0.27, true, 0.72);
  return { map: makeTexture(mapC.canvas, true, true), normalMap: makeTexture(nrmC, false, true), roughnessMap: makeTexture(rghBig.canvas, false, true) };
}

// ---------------------------------------------------------------------------
// 3. mossyStone (512x512) — Hand-dressed limestone blocks with crevice moss
// ---------------------------------------------------------------------------
function buildMossyStone() {
  const W = 512, H = 512, N = W * H; // Native 512x512 (zero upscale blur)
  const ROWS = 4, COLS = 2;
  const BW = W / COLS, BH = H / ROWS;
  const bank = getNoiseBank();
  const poreField = makeFbmField(256, 256, 72, 72, 3, 305, 0.52); // fine sedimentary porosity
  const sMottle = makeRowSampler(bank.B, 256, 256, W, H);
  const sPit = makeRowSampler(bank.C, 256, 256, W, H, true);
  const sPore = makeRowSampler(poreField, 256, 256, W, H, true);
  const sMoss = makeRowSampler(bank.A, 256, 256, W, H);
  const sVelvet = makeRowSampler(bank.C, 256, 256, W, H, true);

  const rand = mulberry32(3003);
  const blockL = new Float32Array(ROWS * COLS), blockW = new Float32Array(ROWS * COLS);
  // Integer tooling vectors per block -> exact 512-periodic tooth-chisel striations
  const chiselVec = [[46, 34], [-38, 52], [54, -22], [-48, -30], [34, 48], [-56, 18], [40, -44], [-30, -56]];
  const chiselKx = new Int32Array(ROWS * COLS), chiselKy = new Int32Array(ROWS * COLS);
  for (let i = 0; i < ROWS * COLS; i++) {
    blockL[i] = (rand() - 0.5) * 20;
    blockW[i] = (rand() - 0.5) * 0.9;
    chiselKx[i] = chiselVec[i % 8][0];
    chiselKy[i] = chiselVec[i % 8][1];
  }

  const alb = createCanvas(W, H), aImg = alb.ctx.createImageData(W, H), ad = aImg.data;
  const rghC = createCanvas(W, H), rImg = rghC.ctx.createImageData(W, H), rd = rImg.data;
  const height = new Float32Array(N);
  const micro = getMicroGrain();
  const mortarHalf = 1.45; // crisp narrow joint in native pixels (~5.5mm lime joint in world UV)
  const duTabEven = new Float32Array(W), duTabOdd = new Float32Array(W);
  const colEven = new Uint8Array(W), colOdd = new Uint8Array(W);
  for (let x = 0; x < W; x++) {
    for (let s = 0; s < 2; s++) {
      const uu = ((x + 0.5) / W + s * 0.25) % 1;
      const cu = uu * COLS, col = cu | 0, fu = cu - col;
      if (s === 0) { colEven[x] = col; duTabEven[x] = (fu < 0.5 ? fu : 1 - fu) * BW; }
      else { colOdd[x] = col; duTabOdd[x] = (fu < 0.5 ? fu : 1 - fu) * BW; }
    }
  }

  for (let y = 0; y < H; y++) {
    const v = (y + 0.5) / H;
    const rv = v * ROWS;
    const row = Math.floor(rv) % ROWS;
    const fv = rv - Math.floor(rv), dvBase = (fv < 0.5 ? fv : 1 - fv) * BH;
    const oddRow = (row & 1) !== 0;
    const duTab = oddRow ? duTabOdd : duTabEven, colTab = oddRow ? colOdd : colEven;
    sMottle.prepRow(y, 0.14, 0.31); sPit.prepRow(y, 0.47, 0.12); sPore.prepRow(y, 0.23, 0.67);
    sMoss.prepRow(y, 0.58, 0.22); sVelvet.prepRow(y, 0.29, 0.91);

    const mRow = sMottle.row, pRow = sPit.row, poRow = sPore.row, msRow = sMoss.row, vRow = sVelvet.row;
    const mgRow = (y & 511) << 9;
    const bedBase = v * 34 * 6.2831853;

    for (let x = 0; x < W; x++) {
      const i = y * W + x, jj = i * 4;
      const mg = micro[mgRow | x];
      const mottle = mRow[x], fine = pRow[(x + 61) & 511];

      // Uniform isotropic pixel-space joint distances (precomputed base tables)
      const warpPx = mottle * 2.2 + fine * 0.9;
      let duPx = duTab[x] + warpPx;
      let dvPx = dvBase + warpPx * 0.7;
      if (duPx < 0) duPx = 0; if (dvPx < 0) dvPx = 0;
      const seamDpx = duPx < dvPx ? duPx : dvPx;

      // Crisp chiseled mortar recess + hand-dressed bevel arris
      const stoneMask = sstep01((seamDpx - (mortarHalf - 0.55)) * 0.7142857);
      const bevelDome = sstep01((seamDpx - (mortarHalf + 0.3)) * 0.1388889);
      const imS = 1 - stoneMask;

      // Porous sedimentary limestone pitting (fine 1-4px pores, soft tonal dips — never polka dots)
      const poreN = poRow[x] + mg * 0.16;
      const pore = sstep01((poreN - 0.1) * 3.125);
      const pinhole = mg < -0.88 ? (-0.88 - mg) * 6.0 : 0;

      // Subtle tooth-chisel tooling facets (per block direction)
      const bi = row * COLS + colTab[x];
      const chisel = sinFast((x * chiselKx[bi] + y * chiselKy[bi]) * (6.2831853 / W) + fine * 1.5);

      // Warm-cream to cool-grey limestone variation (cohesive photographic stone tones)
      let tempT = 0.5 + blockW[bi] + mottle * 1.15;
      tempT = tempT < 0 ? 0 : tempT > 1 ? 1 : tempT;
      const bl = blockL[bi];
      let r = 184 + 22 * tempT + bl + mottle * 12 + fine * 8.5 + mg * 4.6;
      let g = 183 + 14 * tempT + bl + mottle * 11 + fine * 8.0 + mg * 4.4;
      let b = 175 - 1 * tempT + bl * 0.9 + mottle * 9 + fine * 7.0 + mg * 3.8;

      // Faint sedimentary bedding laminae + soft weathered grey patina near arrises
      const bed = sinFast(bedBase + mottle * 9.0) * 1.8;
      r += bed; g += bed; b += bed * 0.9;
      const patina = (1 - bevelDome) * 0.12 * (0.5 + mottle);
      r += (136 - r) * patina; g += (131 - g) * patina; b += (118 - b) * patina;

      // Tooth-chisel micro-facets & soft pore interiors
      const chA = (chisel - 0.0) * 1.9 * bevelDome;
      r += chA; g += chA; b += chA;
      const poreA = pore * 0.26 + pinhole * 0.38;
      r += (116 - r) * poreA; g += (111 - g) * poreA; b += (100 - b) * poreA;

      // Crisp chiseled arris catch-light along outer chamfer lip
      const lipT = (seamDpx - (mortarHalf + 6.4));
      const arrisLip = lipT > -2.2 && lipT < 2.2 ? (1 - Math.abs(lipT) / 2.2) * 4.5 : 0;
      r += arrisLip; g += arrisLip; b += arrisLip * 0.92;

      // Granular lime mortar inside crisp recessed joints
      const mr = 110 + fine * 17 + mg * 11, mgG = 105 + fine * 15 + mg * 10, mb = 93 + fine * 13 + mg * 9;
      r = mr * imS + r * stoneMask;
      g = mgG * imS + g * stoneMask;
      b = mb * imS + b * stoneMask;

      // Velvety moss clinging specifically inside mortar crevices & damp pore pockets
      const mossHab = msRow[x];
      const habGate = sstep01((mossHab + mottle * 0.26 - 0.06) * 4.0);
      const mossReach = 4.2 + (mossHab + 0.5) * 7.0; // tight velvety fringe hugging mortar crevices
      const jointProx = (1 - sstep01((seamDpx - 1.5) / (mossReach - 1.5))) * 0.78 + (1 - sstep01((seamDpx - 1.2) * 0.35)) * 0.42;
      const poreCrevMoss = pore * pore * (1 - sstep01((seamDpx - 6) * 0.0714286)) * habGate * 0.55;
      const mv = vRow[x];
      const rawMoss = jointProx * habGate * 1.18 + poreCrevMoss;
      let moss = (rawMoss + mv * 0.22 + mg * 0.12 - 0.3) * 3.8;
      moss = moss < 0 ? 0 : moss > 1 ? 1 : moss * moss * (3 - 2 * moss);
      const mvPos = sstep01(0.5 + mv * 0.68 + mg * 0.32);
      // Deep damp olive-forest velvet (never neon grass green)
      const mossR = 27 + 44 * mvPos + mottle * 4;
      const mossG = 42 + 52 * mvPos + mottle * 5;
      const mossB = 16 + 21 * mvPos;
      const mossA = moss * (0.9 + 0.08 * mvPos);
      r += (mossR - r) * mossA; g += (mossG - g) * mossA; b += (mossB - b) * mossA;

      ad[jj] = r; ad[jj + 1] = g; ad[jj + 2] = b; ad[jj + 3] = 255;

      const stoneH = 0.42 + bevelDome * 0.15 + mottle * 0.022 + fine * 0.016 + mg * 0.0065 + chisel * 0.0025 - pore * 0.042 - pinhole * 0.018;
      height[i] = (0.22 + fine * 0.025 + mg * 0.008) * imS + stoneH * stoneMask + moss * (0.018 + mvPos * 0.028);

      const stoneR = 0.81 - mottle * 0.03 + pore * 0.07;
      const smR = 0.95 + (stoneR - 0.95) * stoneMask;
      let rc = smR * (1 - moss) + 0.96 * moss;
      rc = rc < 0.72 ? 0.72 : rc > 1 ? 1 : rc;
      const rcb = rc * 255;
      rd[jj] = rcb; rd[jj + 1] = rcb; rd[jj + 2] = rcb; rd[jj + 3] = 255;
    }
  }

  alb.ctx.putImageData(aImg, 0, 0);
  rghC.ctx.putImageData(rImg, 0, 0);
  const nrmC = buildNormalCanvas(height, W, H, 0.33, true, 0.72);
  return { map: makeTexture(alb.canvas, true, true), normalMap: makeTexture(nrmC, false, true), roughnessMap: makeTexture(rghC.canvas, false, true) };
}

// ---------------------------------------------------------------------------
// 4. willowBark (512x512) — Deeply furrowed weeping willow bark + lichen
// ---------------------------------------------------------------------------
function buildWillowBark() {
  const W = 256, H = 256, N = W * H;
  const bank = getNoiseBank();
  const sWarp = makeRowSampler(bank.A, 256, 256, W, H);
  const sCrag = makeRowSampler(bank.B, 256, 256, W, H, true);
  const sScale = makeRowSampler(bank.C, 256, 256, W, H);
  const sLichen = makeRowSampler(bank.A, 256, 256, W, H, true);

  const pow42 = makePowLUT(0.42), pow40 = makePowLUT(0.4);
  const alb = createCanvas(W, H), aImg = alb.ctx.createImageData(W, H), ad = aImg.data;
  const rghC = createCanvas(W, H), rImg = rghC.ctx.createImageData(W, H), rd = rImg.data;
  const height = new Float32Array(N);

  for (let y = 0; y < H; y++) {
    sWarp.prepRow(y, 0.33, 0.71); sCrag.prepRow(y, 0.61, 0.18); sScale.prepRow(y, 0.15, 0.52);
    sLichen.prepRow(y, 0.79, 0.36);

    for (let x = 0; x < W; x++) {
      const u = (x + 0.5) / W;
      const i = y * W + x;

      const warp = sWarp.row[x] * 0.26;
      const crag = sCrag.row[x];

      // Primary deep vertical fissures: 14 ridges (integer -> periodic U), gently meandering with craggy edges
      const ridgeCoord = u * 14 + warp + crag * 0.18;
      const f1 = Math.abs(ridgeCoord - Math.floor(ridgeCoord) - 0.5) * 2; // 0 fissure .. 1 crest
      const furrow = pow42(f1); // steep narrow fissures, broad craggy plates

      // Secondary longitudinal fissures within plates
      const r2 = u * 42 + warp * 2.4 + crag * 0.55;
      const f2 = Math.abs(r2 - Math.floor(r2) - 0.5) * 2;
      const subFurrow = pow40(f2);

      // Scaly cross-cracks & rough bark texture
      const scaleN = sScale.row[x];
      const crossCrack = smoothstep(0.34, 0.62, scaleN) * 0.5;

      const plateH = furrow * 0.74 + subFurrow * 0.14 + crag * 0.06 + scaleN * 0.05 - crossCrack * 0.08;
      const hNorm = clamp(plateH, 0, 1);

      let tv = furrow * 2.7778;
      tv = tv < 0 ? 0 : tv > 1 ? 1 : tv * tv * (3 - 2 * tv);
      const valley = tv;
      const vInv = 1 - tv;
      let r = 25 * vInv + 105 * valley + crag * 14 + scaleN * 18;
      let g = 21 * vInv + 93 * valley + crag * 12 + scaleN * 16;
      let b = 16 * vInv + 76 * valley + crag * 10 + scaleN * 14;

      let tc = (furrow - 0.72) * 3.5714;
      tc = tc < 0 ? 0 : tc > 1 ? 1 : tc * tc * (3 - 2 * tc);
      const crest = tc * 0.32;
      r += (134 - r) * crest; g += (123 - g) * crest; b += (105 - b) * crest;

      const ln = sLichen.row[x] * 0.65 + scaleN * 0.35 + furrow * 0.12;
      let tl = (ln - 0.32) * 12.5;
      tl = tl < 0 ? 0 : tl > 1 ? 1 : tl * tl * (3 - 2 * tl);
      const lichen = tl;
      const lTone = clamp(0.5 + scaleN * 0.4 + crag * 0.2, 0, 1);
      const lA = lichen * 0.82;
      r += (148 + 30 * lTone - r) * lA;
      g += (158 + 28 * lTone - g) * lA;
      b += (136 + 24 * lTone - b) * lA;

      let tms = (sCrag.row[(x + 173) & (W - 1)] * 0.6 + crag * 0.4 + (1 - furrow) * 0.3 - 0.22) * 3.846;
      tms = tms < 0 ? 0 : tms > 1 ? 1 : tms * tms * (3 - 2 * tms);
      const moss = tms * (1 - lichen * 0.75);
      const mA = moss * 0.75;
      r += (60 - r) * mA; g += (88 - g) * mA; b += (34 - b) * mA;

      const jj = i * 4; ad[jj] = r; ad[jj + 1] = g; ad[jj + 2] = b; ad[jj + 3] = 255;
      height[i] = 0.04 + hNorm * 0.64 + lichen * 0.014;
      const rc = clamp(0.88 - 0.1 * valley + lichen * 0.12 + moss * 0.1, 0.74, 1.0) * 255; rd[jj] = rc; rd[jj + 1] = rc; rd[jj + 2] = rc; rd[jj + 3] = 255;
    }
  }

  alb.ctx.putImageData(aImg, 0, 0);
  rghC.ctx.putImageData(rImg, 0, 0);
  const nrmSmall = buildNormalCanvas(height, W, H, 0.4, true, 0.85);
  const mapC = createCanvas(512, 512), nrmC = createCanvas(512, 512), rghBig = createCanvas(512, 512);
  drawUpscaleWrapped(mapC.ctx, alb.canvas, 512);
  drawUpscaleWrapped(nrmC.ctx, nrmSmall, 512);
  drawUpscaleWrapped(rghBig.ctx, rghC.canvas, 512);
  return { map: makeTexture(mapC.canvas, true, true), normalMap: makeTexture(nrmC.canvas, false, true), roughnessMap: makeTexture(rghBig.canvas, false, true) };
}

// ---------------------------------------------------------------------------
// 5 & 6. Water normals — 100% periodic trigonometric wave spectra + Sobel
// ---------------------------------------------------------------------------
function buildWaterNormal(isDetail) {
  const W = 512, H = 512, LUT_N = SIN_LUT_SIZE; // 8192 = 512 * 16
  const rand = mulberry32(isDetail ? 6006 : 5005);
  const height = new Float32Array(W * H);

  const count = isDetail ? 32 : 24;
  const kxArr = new Int32Array(count), kyArr = new Int32Array(count);
  const phArr = new Int32Array(count), ampArr = new Float32Array(count);
  for (let i = 0; i < count; i++) {
    const angle = rand() * Math.PI * 2;
    const mag = isDetail
      ? Math.round(24 + Math.pow(rand(), 0.9) * 50)
      : Math.round(3 + Math.pow(rand(), 1.2) * 21);
    let kx = Math.round(Math.cos(angle) * mag);
    let ky = Math.round(Math.sin(angle) * mag);
    if (kx === 0 && ky === 0) kx = 3;
    const k = Math.sqrt(kx * kx + ky * ky);
    kxArr[i] = kx * 16; // exact LUT step per texel horizontally
    kyArr[i] = ky * 16; // exact LUT step per texel vertically
    phArr[i] = Math.floor(rand() * LUT_N);
    ampArr[i] = isDetail
      ? Math.pow(k / 24, -1.18) * (0.7 + rand() * 0.6)
      : Math.pow(k / 3, -1.38) * (0.75 + rand() * 0.5);
  }

  // Wave-major accumulation: tight inner loop reads only SIN_LUT[idx] and height[row+x]
  for (let c = 0; c < count; c++) {
    const amp = ampArr[c];
    const stepX = kxArr[c];
    const stepY = kyArr[c];
    const ph0 = phArr[c];
    const lut = SIN_LUT;
    const h = height;
    for (let y = 0; y < H; y++) {
      const row = y * W;
      let idx = (ph0 + y * stepY) & (LUT_N - 1);
      for (let x = 0; x < W; x++) {
        h[row + x] += lut[idx] * amp;
        idx = (idx + stepX) & (LUT_N - 1);
      }
    }
  }
  if (isDetail) {
    for (let y = 0; y < H; y++) {
      const v = y / H, row = y * W;
      for (let x = 0; x < W; x++) {
        const u = x / W;
        height[row + x] += SIN_LUT[(((2 * Math.PI * (17 * u + 13 * v)) * SIN_STEP) | 0) & 8191] *
                           SIN_LUT[(((2 * Math.PI * (23 * u - 19 * v) + Math.PI * 0.5) * SIN_STEP) | 0) & 8191] * 0.4;
      }
    }
  }

  return buildNormalTexture(height, W, H, isDetail ? 0.25 : 0.145, true, 1.2);
}

// ---------------------------------------------------------------------------
// 7. lilyPad (512x512) — Botanical veined Nymphaea pad with V-notch
// ---------------------------------------------------------------------------
function buildLilyPad() {
  const W = 512, H = 512, N = W * H;
  const bank = getNoiseBank();
  const sMottle = makeRowSampler(bank.A, 256, 256, W, H);
  const sMicro = makeRowSampler(bank.C, 256, 256, W, H, true);
  const sSpot = makeRowSampler(bank.B, 256, 256, W, H);
  const rand = mulberry32(7077);

  const cx = W * 0.5, cy = H * 0.5;
  const notchAng = -Math.PI * 0.5 - 0.1;
  const cosA = Math.cos(notchAng), sinA = Math.sin(notchAng);
  const halfNotch = 0.235;
  const tanHalf = Math.tan(halfNotch);
  const sinusR = 12;
  const originOffset = sinusR * 0.55;
  const oxOrigin = cosA * originOffset, oyOrigin = sinA * originOffset;

  // Botanical vein hierarchy rasterized into RGB channels via a handful of BATCHED Skia strokes:
  //   R = primary palmate ribs (+ soft shoulder + marginal loop), G = pinnate/basal lateral veins,
  //   B = fine dichotomous bifurcating tertiary veinlets & cross-anastomoses.
  const vC = createCanvas(W, H), vctx = vC.ctx;
  vctx.fillStyle = '#000000';
  vctx.fillRect(0, 0, W, H);
  vctx.globalCompositeOperation = 'lighter';
  vctx.lineCap = 'round';
  vctx.lineJoin = 'round';

  const ox0 = cx + oxOrigin, oy0 = cy + oyOrigin;
  const primAngles = [], primBends = [], isNotchEdge = [];
  const NP = 23;
  for (let k = 0; k < NP; k++) {
    const a = -Math.PI + ((k + 0.5) / NP) * Math.PI * 2 + 0.05 + (rand() - 0.5) * 0.055;
    if (Math.abs(wrapAngle(a - notchAng)) < halfNotch + 0.065) continue;
    primAngles.push(a);
    primBends.push((rand() - 0.5) * 0.042);
    isNotchEdge.push(false);
  }
  for (const side of [-1, 1]) {
    primAngles.push(notchAng + side * (halfNotch + 0.022));
    primBends.push(side * 0.018);
    isNotchEdge.push(true);
  }

  // Pass 1: soft primary rib shoulder (rounded cross-section for Sobel normals)
  vctx.beginPath();
  vctx.lineWidth = 5.6;
  vctx.strokeStyle = 'rgb(46,0,0)';
  for (let k = 0; k < primAngles.length; k++) {
    const pa = primAngles[k], bend = primBends[k];
    for (let s = 0; s < 9; s++) {
      const rA = 3 + (s / 9) * 236, rB = 3 + ((s + 1) / 9) * 236;
      const aA = pa + bend * (rA / 234) * (rA / 234), aB = pa + bend * (rB / 234) * (rB / 234);
      vctx.moveTo(ox0 + Math.cos(aA) * rA, oy0 + Math.sin(aA) * rA);
      vctx.lineTo(ox0 + Math.cos(aB) * rB, oy0 + Math.sin(aB) * rB);
    }
  }
  vctx.stroke();

  // Pass 2-4: tapered crisp primary ribs (proximal / mid / distal width tiers)
  const primWidths = [3.1, 2.25, 1.35], primCols = ['rgb(215,0,0)', 'rgb(195,0,0)', 'rgb(165,0,0)'];
  for (let tier = 0; tier < 3; tier++) {
    const s0 = tier * 3, s1 = s0 + 3;
    vctx.beginPath();
    vctx.lineWidth = primWidths[tier];
    vctx.strokeStyle = primCols[tier];
    for (let k = 0; k < primAngles.length; k++) {
      const pa = primAngles[k], bend = primBends[k];
      for (let s = s0; s < s1; s++) {
        const rA = 3 + (s / 9) * 236, rB = 3 + ((s + 1) / 9) * 236;
        const aA = pa + bend * (rA / 234) * (rA / 234), aB = pa + bend * (rB / 234) * (rB / 234);
        vctx.moveTo(ox0 + Math.cos(aA) * rA, oy0 + Math.sin(aA) * rA);
        vctx.lineTo(ox0 + Math.cos(aB) * rB, oy0 + Math.sin(aB) * rB);
      }
    }
    vctx.stroke();
  }

  // Marginal connecting loop vein (delicate anastomosing ring inside margin)
  vctx.beginPath();
  vctx.lineWidth = 1.1;
  vctx.strokeStyle = 'rgb(72,0,0)';
  let prevX = 0, prevY = 0;
  for (let s = 0; s <= 120; s++) {
    const a = (s / 120) * Math.PI * 2;
    const rM = 225 + 2.2 * Math.sin(a * 7 + 1.3);
    const px = cx + Math.cos(a) * rM, py = cy + Math.sin(a) * rM;
    const lx = px - cx, ly = py - cy;
    const llx = lx * cosA + ly * sinA, lly = -lx * sinA + ly * cosA;
    if (Math.abs(lly) < (llx + 6) * tanHalf) { prevX = px; prevY = py; continue; }
    if (s > 0) { vctx.moveTo(prevX, prevY); vctx.lineTo(px, py); }
    prevX = px; prevY = py;
  }
  vctx.stroke();

  // Pass 5: pinnate lateral secondary veins (alternating arching branches + bold sinus basal ribs)
  vctx.beginPath();
  vctx.lineWidth = 1.55;
  vctx.strokeStyle = 'rgb(0,132,0)';
  for (let k = 0; k < primAngles.length; k++) {
    const pa = primAngles[k], bend = primBends[k];
    for (let j = 0; j < 6; j++) {
      const side = (j + k) % 2 === 0 ? -1 : 1;
      const rB = 44 + j * 31 + ((k * 11 + j * 7) % 9) - 4;
      if (rB > 206) continue;
      const baseA = pa + bend * (rB / 234) * (rB / 234);
      const a1 = baseA + side * 0.115, a2 = baseA + side * 0.172;
      const sx = ox0 + Math.cos(baseA) * rB, sy = oy0 + Math.sin(baseA) * rB;
      const mx = ox0 + Math.cos(a1) * (rB + 34), my = oy0 + Math.sin(a1) * (rB + 34);
      const ex = ox0 + Math.cos(a2) * (rB + 66), ey = oy0 + Math.sin(a2) * (rB + 66);
      vctx.moveTo(sx, sy);
      vctx.quadraticCurveTo(mx, my, ex, ey);
    }
  }
  vctx.stroke();

  // Bold arching basal ribs off the V-notch sinus margins (signature Nymphaea venation)
  vctx.beginPath();
  vctx.lineWidth = 2.15;
  vctx.strokeStyle = 'rgb(0,160,0)';
  for (let k = 0; k < primAngles.length; k++) {
    if (!isNotchEdge[k]) continue;
    const side = primAngles[k] < notchAng ? -1 : 1; // point into lobe, away from cleft
    const pa = primAngles[k];
    for (let j = 0; j < 5; j++) {
      const rB = 22 + j * 29;
      const a1 = pa + side * 0.19, a2 = pa + side * 0.34;
      vctx.moveTo(ox0 + Math.cos(pa) * rB, oy0 + Math.sin(pa) * rB);
      vctx.quadraticCurveTo(
        ox0 + Math.cos(a1) * (rB + 30), oy0 + Math.sin(a1) * (rB + 30),
        ox0 + Math.cos(a2) * (rB + 58), oy0 + Math.sin(a2) * (rB + 58)
      );
    }
  }
  vctx.stroke();

  // Pass 6: fine bifurcating (Y-forking) tertiary veinlets between laterals — one single batched path
  vctx.beginPath();
  vctx.lineWidth = 0.88;
  vctx.strokeStyle = 'rgb(0,0,168)';
  for (let k = 0; k < primAngles.length; k++) {
    const pa = primAngles[k], bend = primBends[k];
    for (let q = 0; q < 9; q++) {
      for (const side of [-1, 1]) {
        const r0 = 26 + q * 22 + (rand() - 0.5) * 8;
        if (r0 > 216) continue;
        const off0 = side * (0.042 + rand() * 0.036);
        const aS = pa + bend * (r0 / 234) * (r0 / 234) + off0;
        const aM = aS + side * 0.016, aL = aS + side * 0.036, aR = aS - side * 0.012;
        const sx = ox0 + Math.cos(aS) * r0, sy = oy0 + Math.sin(aS) * r0;
        const jx = ox0 + Math.cos(aM) * (r0 + 10), jy = oy0 + Math.sin(aM) * (r0 + 10);
        // Y stem -> junction -> two gently curved diverging daughter veinlets
        vctx.moveTo(sx, sy);
        vctx.quadraticCurveTo((sx + jx) * 0.5 + 0.6, (sy + jy) * 0.5, jx, jy);
        vctx.moveTo(jx, jy);
        vctx.quadraticCurveTo(
          ox0 + Math.cos((aM + aL) * 0.5 - 0.004) * (r0 + 17), oy0 + Math.sin((aM + aL) * 0.5 - 0.004) * (r0 + 17),
          ox0 + Math.cos(aL) * (r0 + 22), oy0 + Math.sin(aL) * (r0 + 22)
        );
        vctx.moveTo(jx, jy);
        vctx.quadraticCurveTo(
          ox0 + Math.cos((aM + aR) * 0.5 + 0.004) * (r0 + 16), oy0 + Math.sin((aM + aR) * 0.5 + 0.004) * (r0 + 16),
          ox0 + Math.cos(aR) * (r0 + 20), oy0 + Math.sin(aR) * (r0 + 20)
        );
      }
    }
  }
  vctx.stroke();

  // Delicate cross-anastomosing veinlet bridges forming fine polygonal areoles
  vctx.beginPath();
  vctx.lineWidth = 0.62;
  vctx.strokeStyle = 'rgb(0,0,64)';
  for (let c = 0; c < 120; c++) {
    const a = rand() * Math.PI * 2, r0 = 38 + rand() * 180;
    const dx0 = ox0 + Math.cos(a) * r0, dy0 = oy0 + Math.sin(a) * r0;
    if (Math.hypot(dx0 - cx, dy0 - cy) > 226) continue;
    const tx = -Math.sin(a), ty = Math.cos(a), span = 5 + rand() * 8;
    vctx.moveTo(dx0, dy0);
    vctx.quadraticCurveTo(dx0 + Math.cos(a) * 2.5, dy0 + Math.sin(a) * 2.5, dx0 + tx * span, dy0 + ty * span);
  }
  vctx.stroke();

  const vd = vctx.getImageData(0, 0, W, H).data;

  const albC = createCanvas(W, H), albImg = albC.ctx.createImageData(W, H), ad = albImg.data;
  const rghC = createCanvas(W, H), rghImg = rghC.ctx.createImageData(W, H), rgd = rghImg.data;
  const alpC = createCanvas(W, H), alpImg = alpC.ctx.createImageData(W, H), apd = alpImg.data;
  const height = new Float32Array(N);

  const LUT = SIN_LUT, LSCALE = SIN_STEP;
  for (let y = 0; y < H; y++) {
    sMottle.prepRow(y, 0.23, 0.62); sMicro.prepRow(y, 0.68, 0.31); sSpot.prepRow(y, 0.51, 0.89);
    const mRow = sMottle.row, miRow = sMicro.row, spRow = sSpot.row;
    const dy = y + 0.5 - cy;
    for (let x = 0; x < W; x++) {
      const i = y * W + x, jj = i * 4;
      const dx = x + 0.5 - cx;
      const r = Math.sqrt(dx * dx + dy * dy);
      const ox = dx - oxOrigin, oy = dy - oyOrigin;
      const glowR2 = ox * ox + oy * oy;
      const micro = miRow[x];
      const ang = fastAtan2(dy, dx);
      const angL = ang * LSCALE;
      // Macro lobes everywhere; fine margin micro-ripple only near the leaf edge (r > 206)
      let Rfac = 1 + 0.016 * LUT[((3 * angL + 912.66) | 0) & 8191] + 0.011 * LUT[((7 * angL + 3390.37) | 0) & 8191] + 0.006 * LUT[((13 * angL) | 0) & 8191];
      if (r > 206) {
        Rfac += LUT[((23 * angL + 1432.65) | 0) & 8191] * 0.0032 + LUT[((37 * angL + 3130.34) | 0) & 8191] * 0.0023 + LUT[((53 * angL + 521.52) | 0) & 8191] * 0.0016 + micro * 0.0028;
      }
      const R = 234 * Rfac;

      // V-notch SDF (lx along notch axis, ly perpendicular)
      const lx = dx * cosA + dy * sinA;
      const ly = -dx * sinA + dy * cosA;
      const endDist = lx + sinusR * 0.5;
      const notchHalfWidth = (endDist > 0 ? endDist : 0) * tanHalf;
      const perpDist = Math.abs(ly) - notchHalfWidth;
      const notchSDF = (perpDist > -endDist ? perpDist : -endDist) + micro * 0.42;
      const outerSDF = (R - r) + micro * 0.55;
      const sdf = outerSDF < notchSDF ? outerSDF : notchSDF;

      let ta = (sdf + 0.8) * 0.625; ta = ta < 0 ? 0 : ta > 1 ? 1 : ta * ta * (3 - 2 * ta);
      const aMask = ta;
      const aByte = aMask * 255;
      apd[jj] = aByte; apd[jj + 1] = aByte; apd[jj + 2] = aByte; apd[jj + 3] = 255;
      if (aMask <= 0) {
        ad[jj] = 38; ad[jj + 1] = 72; ad[jj + 2] = 30; ad[jj + 3] = 0; // non-zero RGB under alpha=0 avoids dark mip bleed
        height[i] = 0.18;
        rgd[jj] = rgd[jj + 1] = rgd[jj + 2] = 64; rgd[jj + 3] = 255;
        continue;
      }

      const rn = r / R;
      const mottle = mRow[x];
      const tint = mRow[(x + 313) & (W - 1)] * 0.7;

      // Vein hierarchy intensities (0..1)
      const pRaw = vd[jj] * (1 / 170), sRaw = vd[jj + 1] * (1 / 132), tRaw = vd[jj + 2] * (1 / 168);
      const pm = pRaw > 1 ? 1 : pRaw;
      const sm = sRaw > 1 ? 1 : sRaw;
      const tm = tRaw > 1 ? 1 : tRaw;

      // Deep waxy chlorophyll lamina
      let mottlePos = 0.5 + mottle * 0.7 + tint * 0.25;
      mottlePos = mottlePos < 0 ? 0 : mottlePos > 1 ? 1 : mottlePos;
      let rCol = 44 + 37 * mottlePos + micro * 4.2;
      let gCol = 85 + 41 * mottlePos + micro * 5.2;
      let bCol = 32 + 20 * mottlePos + micro * 2.8;

      // Subtle warm olive flush in outer lamina
      let tov = (rn - 0.56) * 2.2; tov = tov < 0 ? 0 : tov > 1 ? 1 : tov * tov * (3 - 2 * tov);
      const oliveA = tov * 0.2;
      rCol += (102 - rCol) * oliveA; gCol += (126 - gCol) * oliveA; bCol += (56 - bCol) * oliveA;

      const sp = spRow[x];
      let tb = (sp + tint * 0.2 - 0.28) * 2.703; tb = tb < 0 ? 0 : tb > 1 ? 1 : tb * tb * (3 - 2 * tb);
      const bronzeA = tb * 0.2;
      rCol += (118 - rCol) * bronzeA; gCol += (112 - gCol) * bronzeA; bCol += (50 - bCol) * bronzeA;

      // Young yellow-green glow near petiole sinus
      const rP = glowR2 < 2704 ? Math.sqrt(glowR2) : 52;
      const glow = rP < 52 ? (1 - rP / 52) * 0.28 : 0;
      rCol += (124 - rCol) * glow; gCol += (158 - gCol) * glow; bCol += (66 - bCol) * glow;

      // Three-order botanical vein tint (celery-olive primaries, softer secondaries, delicate pale tertiaries)
      const pA = pm * 0.6;
      rCol += (140 - rCol) * pA; gCol += (172 - gCol) * pA; bCol += (92 - bCol) * pA;
      const sA2 = sm * 0.43 * (1 - pm * 0.6);
      rCol += (126 - rCol) * sA2; gCol += (158 - gCol) * sA2; bCol += (86 - bCol) * sA2;
      const tA = tm * 0.18;
      rCol += (122 - rCol) * tA; gCol += (154 - gCol) * tA; bCol += (88 - bCol) * tA;

      // Rich two-stage russet-burgundy margin blush (deep wine outer band -> warm russet inner blush)
      const rimNoise = mottle * 0.5 + micro * 0.3;
      const rimD = outerSDF < notchSDF * 1.18 ? outerSDF : notchSDF * 1.18;
      const rimW = 15.0 + rimNoise * 7.0 + (rn > 0.86 ? pm * 3.0 : 0);
      let trm = (rimW - rimD) / rimW; trm = trm < 0 ? 0 : trm > 1 ? 1 : trm * trm * (3 - 2 * trm);
      let twb = (rimW * 0.62 - rimD) / (rimW * 0.62); twb = twb < 0 ? 0 : twb > 1 ? 1 : twb;
      const russetA = trm * 0.66;
      rCol += (134 - rCol) * russetA; gCol += (66 - gCol) * russetA; bCol += (48 - bCol) * russetA;
      const wineA = twb * (0.52 + 0.22 * (mottle + 0.5));
      rCol += (104 - rCol) * wineA; gCol += (35 - gCol) * wineA; bCol += (45 - bCol) * wineA;
      const rimMask = trm > twb ? trm : twb;

      // Sparse delicate natural senescence flecks
      let tsk = (sp - 0.66) * 7.14; tsk = tsk < 0 ? 0 : tsk > 1 ? 1 : tsk * tsk * (3 - 2 * tsk);
      const skA = tsk * 0.3;
      rCol += (92 - rCol) * skA; gCol += (64 - gCol) * skA; bCol += (32 - bCol) * skA;

      ad[jj] = rCol; ad[jj + 1] = gCol; ad[jj + 2] = bCol; ad[jj + 3] = aByte;

      // Cupping + fan-like radial pleats between primary ribs toward margin + 3-tier vein relief + cuticle micro-dimples
      let tmu = (rn - 0.88) * 8.33; tmu = tmu < 0 ? 0 : tmu > 1 ? 1 : tmu * tmu * (3 - 2 * tmu);
      const pleat = LUT[((23 * angL + 782.28) | 0) & 8191] * 0.015 * sstep01((rn - 0.42) * 1.72414);
      const cup = 0.36 + 0.05 * rn * rn + 0.035 * tmu + pleat - trm * 0.012;
      const veinH = pm * 0.03 + sm * 0.014 + tm * 0.0055;
      let teb = (sdf + 0.8) * 0.1575; teb = teb < 0 ? 0 : teb > 1 ? 1 : teb * teb * (3 - 2 * teb);
      height[i] = 0.18 + (cup + veinH + micro * 0.0018 - 0.18) * teb;

      // Tiny waxy sheen variation: glossy cuticle vs satin epicuticular wax bloom, satin veins, matte blush rim
      const wax = sstep01((tint + mottle * 0.3 + 0.14) * 2.27273);
      let rg = 0.19 + 0.12 * wax + mottle * 0.016 + micro * 0.016;
      rg += (0.43 - rg) * Math.min(1, pm * 0.72 + sm * 0.38 + tm * 0.16);
      rg += (0.5 - rg) * (rimMask * 0.68);
      rg = rg < 0.18 ? 0.18 : rg > 0.54 ? 0.54 : rg;
      const rv = rg * 255;
      rgd[jj] = rv; rgd[jj + 1] = rv; rgd[jj + 2] = rv; rgd[jj + 3] = 255;
    }
  }
  albC.ctx.putImageData(albImg, 0, 0);
  rghC.ctx.putImageData(rghImg, 0, 0);
  alpC.ctx.putImageData(alpImg, 0, 0);
  return {
    map: makeTexture(albC.canvas, true, false),
    normalMap: buildNormalTexture(height, W, H, 0.155, false, 0.5),
    roughnessMap: makeTexture(rghC.canvas, false, false),
    alphaMap: makeTexture(alpC.canvas, false, false),
  };
}

// ---------------------------------------------------------------------------
// 8. willowFrond (256x512) — Lush hanging willow spray with lanceolate leaves
//    Two-pass vector rendering (color pass + solid white alpha pass): zero getImageData!
// ---------------------------------------------------------------------------
function buildWillowFrond() {
  const W = 256, H = 512;
  const rand = mulberry32(8008);

  // Precompute branch & leaf geometry once
  const stemPts = [];
  for (let i = 0; i <= 60; i++) {
    const t = i / 60;
    stemPts.push({ x: 124 + 10 * Math.sin(t * 3.1) + 4 * t, y: 5 + t * 499, w: 1.6 * (1 - t * 0.62) + 0.2 });
  }
  const branchDefs = [
    { t: 0.04, side: -1, len: 74, up: -0.35 }, { t: 0.07, side: 1, len: 78, up: -0.3 },
    { t: 0.16, side: -1, len: 86, up: -0.2 }, { t: 0.2, side: 1, len: 90, up: -0.15 },
    { t: 0.31, side: -1, len: 80, up: 0.05 }, { t: 0.36, side: 1, len: 78, up: 0.1 },
    { t: 0.47, side: -1, len: 68, up: 0.2 }, { t: 0.53, side: 1, len: 66, up: 0.22 },
    { t: 0.65, side: -1, len: 50, up: 0.3 }, { t: 0.71, side: 1, len: 48, up: 0.32 },
  ];
  const branches = [];
  for (const bd of branchDefs) {
    const base = stemPts[Math.round(bd.t * 60)];
    const pts = [];
    for (let k = 0; k <= 16; k++) {
      const kt = k / 16;
      pts.push({
        x: base.x + bd.side * bd.len * Math.sin(kt * 1.18),
        y: base.y + bd.len * (bd.up * kt + (1 - bd.up * 0.4) * kt * kt * 1.25),
        w: 0.95 * (1 - kt * 0.68) + 0.15,
      });
    }
    branches.push({ pts, side: bd.side });
  }

  const leaves = [];
  for (const br of branches) {
    const b = br.pts;
    for (let i = 1; i < b.length; i++) {
      const p = b[i], kt = i / b.length;
      for (let sub = 0; sub < 2; sub++) {
        const side = (i + sub) % 2 === 0 ? -1 : 1;
        const angle = br.side * 0.48 + side * (0.55 + rand() * 0.5) + (rand() - 0.5) * 0.2;
        const len = (32 + rand() * 26) * (1 - kt * 0.32) * (sub === 0 ? 1 : 0.84);
        leaves.push({ x: p.x, y: p.y + sub * 2, angle, len, wid: 3.3 + rand() * 1.6, tone: Math.round((rand() - 0.42) * 26), z: rand(), under: rand() < 0.2 });
      }
    }
  }
  for (let i = 2; i < stemPts.length - 1; i++) {
    const p = stemPts[i], t = i / stemPts.length;
    for (let sub = 0; sub < 2; sub++) {
      const side = (i + sub) % 2 === 0 ? -1 : 1;
      const angle = side * (0.42 + rand() * 0.55) + (rand() - 0.5) * 0.16;
      const len = (38 + rand() * 28) * (1 - Math.pow(t, 2.4) * 0.42) * (sub === 0 ? 1 : 0.86);
      leaves.push({ x: p.x, y: p.y + sub * 2.5, angle, len, wid: 3.6 + rand() * 1.7, tone: Math.round((rand() - 0.4) * 26), z: rand(), under: rand() < 0.18 });
    }
  }
  const validLeaves = [];
  for (const lf of leaves) {
    const reach = lf.len * (Math.abs(Math.sin(lf.angle)) + 0.18) + lf.wid;
    if (lf.x - reach < 6 || lf.x + reach > W - 6 || lf.y + lf.len > H - 6) continue;
    validLeaves.push(lf);
  }
  validLeaves.sort((a, b) => a.z - b.z);

  function stemPath(ctx, pts) {
    ctx.beginPath();
    for (let i = 0; i < pts.length; i++) { const p = pts[i]; if (i === 0) ctx.moveTo(p.x - p.w, p.y); else ctx.lineTo(p.x - p.w, p.y); }
    for (let i = pts.length - 1; i >= 0; i--) { const p = pts[i]; ctx.lineTo(p.x + p.w, p.y); }
    ctx.closePath();
  }

  function leafPath(ctx, lf, expand = 0) {
    const { x: bx, y: by, angle, len, wid } = lf;
    const w = wid + expand;
    const ax = Math.sin(angle), ay = Math.cos(angle), px = -ay, py = ax;
    const bend = (angle > 0 ? 1 : -1) * len * 0.15;
    const tipX = bx + ax * len + px * bend;
    const tipY = by + ay * len + py * bend + len * 0.07;
    ctx.beginPath();
    ctx.moveTo(bx, by);
    ctx.bezierCurveTo(bx + ax * len * 0.3 + px * (w * 0.95), by + ay * len * 0.3 + py * (w * 0.95), bx + ax * len * 0.72 + px * (w * 0.6) + px * bend * 0.4, by + ay * len * 0.72 + py * (w * 0.6) + py * bend * 0.4, tipX, tipY);
    ctx.bezierCurveTo(bx + ax * len * 0.7 - px * (w * 0.55) + px * bend * 0.4, by + ay * len * 0.7 - py * (w * 0.55) + py * bend * 0.4, bx + ax * len * 0.26 - px * (w * 0.85), by + ay * len * 0.26 - py * (w * 0.85), bx, by);
    ctx.closePath();
    return { ax, ay, px, py, bend, tipX, tipY };
  }

  function render(ctx, isAlpha) {
    if (isAlpha) { ctx.fillStyle = '#000000'; ctx.fillRect(0, 0, W, H); }
    ctx.fillStyle = isAlpha ? '#ffffff' : '#584c31';
    for (const b of branches) { stemPath(ctx, b.pts); ctx.fill(); }
    stemPath(ctx, stemPts); ctx.fill();

    if (!isAlpha) {
      // Green undercoat (prevents black mip fringes on alphaTest cards without any pixel readback)
      ctx.fillStyle = '#4f7732';
      for (const lf of validLeaves) { leafPath(ctx, lf, 0.9); ctx.fill(); }
    }

    for (const lf of validLeaves) {
      const { ax, ay, px, py, bend, tipX, tipY } = leafPath(ctx, lf, 0);
      if (isAlpha) { ctx.fillStyle = '#ffffff'; ctx.fill(); continue; }
      const t = lf.tone;
      const grad = ctx.createLinearGradient(lf.x, lf.y, tipX, tipY);
      if (lf.under) {
        grad.addColorStop(0, `rgb(${102 + t},${124 + t},${80 + t})`);
        grad.addColorStop(1, `rgb(${144 + t},${162 + t},${112 + t})`);
      } else {
        grad.addColorStop(0, `rgb(${50 + t},${82 + t},${32 + t})`);
        grad.addColorStop(0.45, `rgb(${76 + t},${115 + t},${45 + t})`);
        grad.addColorStop(1, `rgb(${100 + t},${137 + t},${54 + t})`);
      }
      ctx.fillStyle = grad;
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(lf.x + ax * 2, lf.y + ay * 2);
      ctx.quadraticCurveTo(lf.x + ax * lf.len * 0.5 + px * bend * 0.22, lf.y + ay * lf.len * 0.5 + py * bend * 0.22, tipX - ax * 2, tipY - ay * 2);
      ctx.strokeStyle = lf.under ? 'rgba(214,228,182,0.36)' : 'rgba(188,212,128,0.45)';
      ctx.lineWidth = 0.8;
      ctx.stroke();
    }
  }

  const cCanvas = createCanvas(W, H), aCanvas = createCanvas(W, H);
  render(cCanvas.ctx, false);
  render(aCanvas.ctx, true);
  return { map: makeTexture(cCanvas.canvas, true, false), alphaMap: makeTexture(aCanvas.canvas, false, false) };
}

// ---------------------------------------------------------------------------
// 9. wisteriaCluster (256x512) — Dense layered violet/lavender raceme with buds
//    Two-pass vector rendering (color pass + solid white alpha pass): zero getImageData!
// ---------------------------------------------------------------------------
function buildWisteriaCluster() {
  const W = 256, H = 512;
  const rand = mulberry32(9009);
  const rachisX = (t) => 128 + Math.sin(t * 4.8) * 4.0;
  const halfWidthEnv = (t) => {
    if (t < 0.13) return lerp(62, 106, t / 0.13);
    const k = clamp((t - 0.13) / 0.87, 0, 1);
    return Math.max(4, 106 * Math.pow(1 - k, 1.25));
  };

  const florets = [];
  for (let i = 0; i < 360; i++) {
    const t = Math.pow(rand(), 1.28);
    const y = 22 + t * 464;
    const hw = halfWidthEnv(t);
    const uSpread = (rand() + rand() - 1) * 1.05;
    const x = rachisX(t) + uSpread * hw * 0.86 + (rand() - 0.5) * 6;
    if (x < 26 || x > W - 26) continue;
    const z = rand();
    const isBud = t > 0.8 || rand() < 0.1;
    const size = lerp(20.5, 5.6, Math.pow(t, 1.25)) * (0.86 + rand() * 0.3);
    const spreadAngle = (x - rachisX(t)) / Math.max(20, hw);
    florets.push({ x, y, z, size, isBud, rot: (rand() - 0.5) * 0.55 + spreadAngle * 0.45 });
  }
  florets.sort((a, b) => a.z - b.z);

  function bannerPath(ctx, s) {
    ctx.beginPath();
    ctx.moveTo(0, s * 0.18);
    ctx.bezierCurveTo(s * 0.98, s * 0.08, s * 1.0, -s * 0.7, 0, -s * 0.8);
    ctx.bezierCurveTo(-s * 1.0, -s * 0.7, -s * 0.98, s * 0.08, 0, s * 0.18);
    ctx.closePath();
  }
  function wingsPath(ctx, s) {
    for (let side = -1; side <= 1; side += 2) {
      ctx.moveTo(0, -s * 0.18);
      ctx.bezierCurveTo(side * s * 0.8, -s * 0.38, side * s * 1.06, s * 0.24, side * s * 0.64, s * 0.64);
      ctx.bezierCurveTo(side * s * 0.34, s * 0.8, side * s * 0.05, s * 0.42, 0, -s * 0.18);
    }
    ctx.closePath();
  }

  function render(ctx, isAlpha) {
    if (isAlpha) { ctx.fillStyle = '#000000'; ctx.fillRect(0, 0, W, H); }
    ctx.beginPath();
    ctx.moveTo(rachisX(0), 4);
    ctx.quadraticCurveTo(rachisX(0.35), 180, rachisX(0.88), 442);
    ctx.strokeStyle = isAlpha ? '#ffffff' : '#4d4d2c';
    ctx.lineWidth = 2.4;
    ctx.stroke();

    ctx.fillStyle = isAlpha ? '#ffffff' : '#8d70c4';
    for (const f of florets) {
      ctx.save(); ctx.translate(f.x, f.y); ctx.rotate(f.rot);
      const s = f.size;
      const shrink = isAlpha ? 0.86 : 1.0;
      if (f.isBud) {
        ctx.beginPath(); ctx.ellipse(0, s * 0.16, s * 0.5 * shrink, s * 0.66 * shrink, 0, 0, Math.PI * 2); ctx.fill();
      } else {
        ctx.beginPath(); ctx.ellipse(0, -s * 0.05, s * 0.88 * shrink, s * 0.72 * shrink, 0, 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();
    }

    for (const f of florets) {
      const { x, y, size: s, rot, z, isBud } = f;
      const light = clamp(z * z * 0.65 + z * 0.25 + (1 - y / H) * 0.14, 0, 1);
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(rot);

      if (isBud) {
        ctx.beginPath();
        ctx.moveTo(0, -s * 0.5);
        ctx.bezierCurveTo(s * 0.58, -s * 0.3, s * 0.56, s * 0.45, 0, s * 0.88);
        ctx.bezierCurveTo(-s * 0.56, s * 0.45, -s * 0.58, -s * 0.3, 0, -s * 0.5);
        if (isAlpha) { ctx.fillStyle = '#ffffff'; ctx.fill(); ctx.restore(); continue; }
        const bg = ctx.createRadialGradient(-s * 0.16, s * 0.05, s * 0.05, 0, s * 0.15, s * 0.95);
        const c1 = Math.round(lerp(104, 168, light)), c2 = Math.round(lerp(76, 128, light));
        bg.addColorStop(0, `rgb(${Math.min(255, c1 + 20)},${c2 + 12},${Math.round(lerp(178, 234, light))})`);
        bg.addColorStop(1, `rgb(${c2},${Math.round(c2 * 0.68)},${Math.min(255, c1 + 32)})`);
        ctx.fillStyle = bg; ctx.fill();
        ctx.beginPath();
        ctx.moveTo(-s * 0.32, -s * 0.32); ctx.lineTo(0, -s * 0.6); ctx.lineTo(s * 0.32, -s * 0.32); ctx.closePath();
        ctx.fillStyle = '#566338'; ctx.fill();
        ctx.restore();
        continue;
      }

      // Wings (dark outer edge + bright upper gradient = natural self-shadowing without extra shadow path)
      ctx.beginPath();
      wingsPath(ctx, s);
      if (isAlpha) {
        ctx.fillStyle = '#ffffff'; ctx.fill();
      } else {
        ctx.fillStyle = `rgb(${Math.round(lerp(102, 186, light))},${Math.round(lerp(72, 152, light))},${Math.round(lerp(166, 234, light))})`;
        ctx.fill();
      }

      // Banner petal
      bannerPath(ctx, s);
      if (isAlpha) {
        ctx.fillStyle = '#ffffff'; ctx.fill();
      } else {
        const bannerGrad = ctx.createRadialGradient(-s * 0.1, -s * 0.48, s * 0.06, 0, -s * 0.16, s * 0.95);
        const br = Math.round(lerp(140, 230, light)), bg2 = Math.round(lerp(110, 208, light)), bb = Math.round(lerp(198, 248, light));
        bannerGrad.addColorStop(0, `rgb(${br},${bg2},${bb})`);
        bannerGrad.addColorStop(1, `rgb(${Math.round(lerp(94, 158, light))},${Math.round(lerp(68, 124, light))},${Math.round(lerp(158, 220, light))})`);
        ctx.fillStyle = bannerGrad;
        ctx.fill();
        // Nectar guide blotch (only on medium/large florets)
        if (s > 8) {
          ctx.beginPath();
          ctx.ellipse(0, -s * 0.04, s * 0.17, s * 0.12, 0, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(245,235,200,${0.45 + light * 0.35})`;
          ctx.fill();
        }
      }
      ctx.restore();
    }
  }

  const cCanvas = createCanvas(W, H), aCanvas = createCanvas(W, H);
  render(cCanvas.ctx, false);
  render(aCanvas.ctx, true);
  return { map: makeTexture(cCanvas.canvas, true, false), alphaMap: makeTexture(aCanvas.canvas, false, false) };
}

// ---------------------------------------------------------------------------
// 10. bankSoilMoss (512x512) — Mossy garden earth, clover & grass micro-detail
// ---------------------------------------------------------------------------
function buildBankSoilMoss() {
  const W = 256, H = 256, N = W * H;
  const FW = 512;
  const rand = mulberry32(1010);
  const bank = getNoiseBank();
  const soilField = makeFbmField(256, 256, 10, 10, 3, 1001, 0.5, 'ridged');
  const sSoil = makeRowSampler(soilField, 256, 256, W, H);
  const sMossM = makeRowSampler(bank.A, 256, 256, W, H, true);
  const sVelvet = makeRowSampler(bank.C, 256, 256, W, H);
  const sGrit = makeRowSampler(bank.C, 256, 256, W, H, true);

  const alb = createCanvas(W, H), aImg = alb.ctx.createImageData(W, H), ad = aImg.data;
  const rghC = createCanvas(W, H), rImg = rghC.ctx.createImageData(W, H), rd = rImg.data;
  const height = new Float32Array(N);
  const rRow = sSoil.row, mmRow = sMossM.row, vRow = sVelvet.row, gRow = sGrit.row;

  for (let y = 0; y < H; y++) {
    sSoil.prepRow(y, 0.11, 0.2); sMossM.prepRow(y, 0.84, 0.09);
    sVelvet.prepRow(y, 0.19, 0.55); sGrit.prepRow(y, 0.77, 0.41);
    for (let x = 0; x < W; x++) {
      const i = y * W + x, jj = i * 4;
      const soilN = rRow[x];
      const mot = mmRow[(x + 137) & (W - 1)];
      const grit = gRow[x];
      const mv = vRow[x];
      const mvPos = mv * 0.5 + 0.5;

      const mossScore = mmRow[x] + mot * 0.25 - 0.04;
      let tm = (mossScore + 0.02) * 6.25; tm = tm < 0 ? 0 : tm > 1 ? 1 : tm * tm * (3 - 2 * tm);
      const moss = tm;

      const sR = 50 + 42 * soilN + mot * 12 + grit * 10 + (grit > 0.6 ? 26 : 0);
      const sG = 39 + 31 * soilN + mot * 9 + grit * 9 + (grit > 0.6 ? 24 : 0);
      const sB = 27 + 23 * soilN + mot * 6 + grit * 7 + (grit > 0.6 ? 20 : 0);
      const mR = 40 + 44 * mvPos + mot * 8;
      const mG = 62 + 48 * mvPos + mot * 9;
      const mB = 24 + 20 * mvPos + mot * 4;

      const im = 1 - moss;
      ad[jj] = sR * im + mR * moss;
      ad[jj + 1] = sG * im + mG * moss;
      ad[jj + 2] = sB * im + mB * moss;
      ad[jj + 3] = 255;

      height[i] = (0.18 + soilN * 0.18 + grit * 0.03) * im + (0.4 + mvPos * 0.08) * moss;
      const rv = ((0.86 - (1 - soilN) * 0.1) * im + (0.94 + mv * 0.03) * moss) * 255;
      rd[jj] = rv; rd[jj + 1] = rv; rd[jj + 2] = rv; rd[jj + 3] = 255;
    }
  }
  alb.ctx.putImageData(aImg, 0, 0);
  rghC.ctx.putImageData(rImg, 0, 0);
  const nrmSmall = buildNormalCanvas(height, W, H, 0.24, true, 0.65);
  const mapC = createCanvas(FW, FW), nrmC = createCanvas(FW, FW), rghBig = createCanvas(FW, FW);
  drawUpscaleWrapped(mapC.ctx, alb.canvas, FW);
  drawUpscaleWrapped(nrmC.ctx, nrmSmall, FW);
  drawUpscaleWrapped(rghBig.ctx, rghC.canvas, FW);
  const ctx = mapC.ctx;

  function drawOne(x, y, fn) { ctx.save(); ctx.translate(x, y); fn(); ctx.restore(); }
  function drawWrapped(x, y, fn) {
    drawOne(x, y, fn);
    const l = x < 30, r = x > FW - 30, t = y < 30, b = y > FW - 30;
    if (l) drawOne(x + FW, y, fn);
    if (r) drawOne(x - FW, y, fn);
    if (t) drawOne(x, y + FW, fn);
    if (b) drawOne(x, y - FW, fn);
    if (l && t) drawOne(x + FW, y + FW, fn);
    if (l && b) drawOne(x + FW, y - FW, fn);
    if (r && t) drawOne(x - FW, y + FW, fn);
    if (r && b) drawOne(x - FW, y - FW, fn);
  }

  for (let g = 0; g < 380; g++) {
    const x = rand() * FW, y = rand() * FW;
    const len = 9 + rand() * 18;
    const lean = (rand() - 0.5) * 10;
    const wid = 0.9 + rand() * 1.1;
    const tone = rand();
    const rC = Math.round(lerp(58, 116, tone)), gC = Math.round(lerp(96, 158, tone)), bC = Math.round(lerp(30, 62, tone));
    drawWrapped(x, y, () => {
      ctx.beginPath();
      ctx.moveTo(-wid, 0);
      ctx.quadraticCurveTo(lean * 0.3 - wid * 0.4, -len * 0.55, lean, -len);
      ctx.quadraticCurveTo(lean * 0.3 + wid * 0.4, -len * 0.55, wid, 0);
      ctx.closePath();
      ctx.fillStyle = `rgb(${rC},${gC},${bC})`;
      ctx.fill();
    });
  }

  for (let c = 0; c < 120; c++) {
    const x = rand() * FW, y = rand() * FW;
    const sz = 3.2 + rand() * 2.8;
    const rot0 = rand() * Math.PI * 2;
    const tone = rand();
    const rC = Math.round(lerp(64, 94, tone)), gC = Math.round(lerp(106, 142, tone)), bC = Math.round(lerp(38, 56, tone));
    drawWrapped(x, y, () => {
      for (let k = 0; k < 3; k++) {
        const a = rot0 + (k * Math.PI * 2) / 3;
        ctx.save();
        ctx.rotate(a);
        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.bezierCurveTo(sz * 0.95, sz * 0.3, sz * 1.05, -sz * 1.15, 0, -sz * 0.85);
        ctx.bezierCurveTo(-sz * 1.05, -sz * 1.15, -sz * 0.95, sz * 0.3, 0, 0);
        ctx.closePath();
        ctx.fillStyle = `rgb(${rC},${gC},${bC})`;
        ctx.fill();
        ctx.beginPath();
        ctx.moveTo(-sz * 0.42, -sz * 0.36);
        ctx.lineTo(0, -sz * 0.58);
        ctx.lineTo(sz * 0.42, -sz * 0.36);
        ctx.strokeStyle = 'rgba(186,214,138,0.5)';
        ctx.lineWidth = 0.65;
        ctx.stroke();
        ctx.restore();
      }
    });
  }

  return {
    map: makeTexture(mapC.canvas, true, true),
    normalMap: makeTexture(nrmC.canvas, false, true),
    roughnessMap: makeTexture(rghBig.canvas, false, true),
  };
}

/**
 * Generates and caches all 10 procedural PBR texture assets.
 * Albedo maps use SRGBColorSpace; normal/roughness/alpha maps use linear NoColorSpace.
 * Tileable textures use RepeatWrapping; botanical cards use ClampToEdgeWrapping.
 */
export function createPbrTextureSet() {
  if (cachedSet) return cachedSet;

  cachedSet = {
    paintedTimber: buildPaintedTimber(),
    deckWood: buildDeckWood(),
    mossyStone: buildMossyStone(),
    willowBark: buildWillowBark(),
    waterNormal: buildWaterNormal(false),
    waterNormalDetail: buildWaterNormal(true),
    lilyPad: buildLilyPad(),
    willowFrond: buildWillowFrond(),
    wisteriaCluster: buildWisteriaCluster(),
    bankSoilMoss: buildBankSoilMoss(),
  };

  return cachedSet;
}
