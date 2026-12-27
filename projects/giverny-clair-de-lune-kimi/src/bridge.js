import * as THREE from 'three';

/**
 * GIVERNY — Module 4: Architectural-Grade PBR Japanese Footbridge, Iron Hardware,
 * Wisteria Arbor & Wet Mossy Banks
 *
 * Frozen coordinates (SPEC §1 / Module 4):
 *   Water surface Y = 0.0, pond floor Y = -1.45
 *   Bridge centered at Z = -4.2, spanning X ∈ [-6.8, 6.8]
 *   Deck walking surface Y: 0.28 at cut-stone abutments -> 1.88 at X = 0
 *   Handrail crest ~2.85 at center, overhead wisteria trellis crest ~4.15 at center
 */

const CENTER_Z = -4.2;
const HALF_SPAN = 6.8;
const DECK_END_Y = 0.28;
const DECK_RISE = 1.6;
const POST_X = Array.from({ length: 8 }, (_, i) => -6.45 + i * (12.9 / 7));
const RAIL_Z_OFF = 1.12;
const PLANK_THICK = 0.055;
const PLANK_GAP = 0.015;

// ---------------------------------------------------------------------------
// Deterministic math & noise helpers
// ---------------------------------------------------------------------------
function mulberry32(seed) {
  let a = seed >>> 0;
  return function rand() {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function clamp(v, a, b) {
  return v < a ? a : v > b ? b : v;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function smoothstep(a, b, x) {
  const t = clamp((x - a) / (b - a), 0, 1);
  return t * t * (3 - 2 * t);
}

function hash2(ix, iz) {
  let h = (ix * 374761393 + iz * 668265263) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

function valueNoise2(x, z) {
  const ix = Math.floor(x), iz = Math.floor(z);
  const fx = x - ix, fz = z - iz;
  const ux = fx * fx * (3 - 2 * fx);
  const uz = fz * fz * (3 - 2 * fz);
  const a = hash2(ix, iz), b = hash2(ix + 1, iz);
  const c = hash2(ix, iz + 1), d = hash2(ix + 1, iz + 1);
  return lerp(lerp(a, b, ux), lerp(c, d, ux), uz) * 2 - 1;
}

function fbm2(x, z, octaves = 3) {
  let sum = 0, amp = 0.5, freq = 1, norm = 0;
  for (let i = 0; i < octaves; i++) {
    sum += valueNoise2(x * freq, z * freq) * amp;
    norm += amp;
    amp *= 0.5;
    freq *= 2.03;
  }
  return sum / norm;
}

function noise3(x, y, z) {
  return (
    Math.sin(x * 2.13 + y * 1.31) * 0.34 +
    Math.sin(y * 3.17 - z * 2.41 + 1.7) * 0.28 +
    Math.sin(z * 4.31 + x * 3.73 - 0.6) * 0.22 +
    Math.sin((x + y - z) * 6.17) * 0.16
  );
}

function deckTopY(x) {
  const u = clamp(x / HALF_SPAN, -1.15, 1.15);
  return DECK_END_Y + DECK_RISE * (1 - u * u);
}

function deckSlope(x) {
  return (-2 * DECK_RISE * x) / (HALF_SPAN * HALF_SPAN);
}

// Overhead barrel-vaulted trellis longitudinal arch; crest ~4.15 at X = 0.
function pergolaBaseY(x) {
  const u = x / HALF_SPAN;
  return deckTopY(x) + 2.23 + 0.04 * (1 - u * u);
}

function pergolaCrossY(x, zOff) {
  const t = clamp(zOff / 1.68, -1.3, 1.3);
  return pergolaBaseY(x) + 0.14 * (1 - t * t);
}

// ---------------------------------------------------------------------------
// Geometry batching (few draw calls) & bevelled swept timber builder
// ---------------------------------------------------------------------------
const _tmpV = new THREE.Vector3();
const _tmpN = new THREE.Vector3();
const _tmpA = new THREE.Vector3();
const _tmpB = new THREE.Vector3();
const _tmpC = new THREE.Vector3();

class GeometryBatch {
  constructor() {
    this.items = [];
  }

  add(geometry, matrix = null, tint = null) {
    this.items.push({ geometry, matrix, tint });
    return geometry;
  }

  build(material, name, withColor = true, castShadow = true, receiveShadow = true) {
    let vertexTotal = 0;
    let indexTotal = 0;
    for (const it of this.items) {
      const pos = it.geometry.attributes.position;
      if (!pos) continue;
      vertexTotal += pos.count;
      indexTotal += it.geometry.index ? it.geometry.index.count : pos.count;
    }
    const positions = new Float32Array(vertexTotal * 3);
    const normals = new Float32Array(vertexTotal * 3);
    const uvs = new Float32Array(vertexTotal * 2);
    const colors = withColor ? new Float32Array(vertexTotal * 3) : null;
    const indices = vertexTotal > 65535 ? new Uint32Array(indexTotal) : new Uint16Array(indexTotal);

    let vOffset = 0;
    let iOffset = 0;
    for (const it of this.items) {
      const g = it.geometry;
      const pos = g.attributes.position;
      if (!pos) continue;
      if (!g.attributes.normal) g.computeVertexNormals();
      const nor = g.attributes.normal;
      const uv = g.attributes.uv;
      const col = g.attributes.color;
      const m = it.matrix;
      const nm = m ? new THREE.Matrix3().getNormalMatrix(m) : null;
      const tint = it.tint;
      const count = pos.count;

      for (let i = 0; i < count; i++) {
        const j3 = (vOffset + i) * 3;
        if (m) {
          _tmpV.set(pos.getX(i), pos.getY(i), pos.getZ(i)).applyMatrix4(m);
          positions[j3] = _tmpV.x;
          positions[j3 + 1] = _tmpV.y;
          positions[j3 + 2] = _tmpV.z;
          _tmpN.set(nor.getX(i), nor.getY(i), nor.getZ(i)).applyMatrix3(nm).normalize();
          normals[j3] = _tmpN.x;
          normals[j3 + 1] = _tmpN.y;
          normals[j3 + 2] = _tmpN.z;
        } else {
          positions[j3] = pos.getX(i);
          positions[j3 + 1] = pos.getY(i);
          positions[j3 + 2] = pos.getZ(i);
          normals[j3] = nor.getX(i);
          normals[j3 + 1] = nor.getY(i);
          normals[j3 + 2] = nor.getZ(i);
        }
        const j2 = (vOffset + i) * 2;
        if (uv) {
          uvs[j2] = uv.getX(i);
          uvs[j2 + 1] = uv.getY(i);
        }
        if (colors) {
          let r = col ? col.getX(i) : 1;
          let gg = col ? col.getY(i) : 1;
          let b = col ? col.getZ(i) : 1;
          if (tint) {
            r *= tint[0];
            gg *= tint[1];
            b *= tint[2];
          }
          colors[j3] = r;
          colors[j3 + 1] = gg;
          colors[j3 + 2] = b;
        }
      }

      if (g.index) {
        const idx = g.index;
        for (let k = 0; k < idx.count; k++) indices[iOffset + k] = idx.getX(k) + vOffset;
        iOffset += idx.count;
      } else {
        for (let k = 0; k < count; k++) indices[iOffset + k] = vOffset + k;
        iOffset += count;
      }
      vOffset += count;
    }

    const merged = new THREE.BufferGeometry();
    merged.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    merged.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
    merged.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    if (colors) merged.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    merged.setIndex(new THREE.BufferAttribute(indices, 1));
    merged.computeBoundingBox();
    merged.computeBoundingSphere();

    const mesh = new THREE.Mesh(merged, material);
    mesh.name = name;
    mesh.castShadow = castShadow;
    mesh.receiveShadow = receiveShadow;
    this.items.length = 0;
    return mesh;
  }
}

// Rounded/chamfered rectangle profile in cross-section (s, t) coordinates (CCW)
function makeProfile(hw, hh, radius, nArc) {
  const r = Math.min(radius, hw * 0.42, hh * 0.42);
  const corners = [
    [hw - r, hh - r, 0],
    [-hw + r, hh - r, Math.PI * 0.5],
    [-hw + r, -hh + r, Math.PI],
    [hw - r, -hh + r, Math.PI * 1.5],
  ];
  const pts = [];
  for (const [cx, cy, a0] of corners) {
    for (let j = 0; j <= nArc; j++) {
      const a = a0 + (j / nArc) * Math.PI * 0.5;
      pts.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]);
    }
  }
  return pts;
}

/**
 * Sweep a bevelled timber cross-section along explicit frames.
 * Frame: { c: Vector3, s: Vector3 side unit, u: Vector3 up unit, sw?, sh? }.
 * Strip vertices are split at profile edges -> crisp bevel highlights, smooth arch length.
 */
function buildSweptGeometry(frames, w, h, bevel, opts = {}) {
  const nArc = opts.nArc ?? 2;
  const profile = makeProfile(w * 0.5, h * 0.5, bevel, nArc);
  const P = profile.length;
  const F = frames.length;
  const uvScaleV = opts.uvScaleV ?? 0.85;
  const vOffsetSeed = opts.vOffset ?? 0;
  const deckUV = opts.deckUV || null;
  const masonryUV = Boolean(opts.masonryUV);
  const colorFn = opts.colorFn || null;

  const posArr = [];
  const uvArr = [];
  const colArr = [];
  const idxArr = [];

  const centers = frames.map((f) => f.c.clone());
  const sAxes = frames.map((f) => f.s.clone().normalize());
  const uAxes = frames.map((f) => f.u.clone().normalize());
  const swArr = frames.map((f) => f.sw ?? 1);
  const shArr = frames.map((f) => f.sh ?? 1);
  const dist = [0];
  for (let i = 1; i < F; i++) dist.push(dist[i - 1] + centers[i].distanceTo(centers[i - 1]));
  const distTotal = Math.max(dist[F - 1], 1e-5);

  const rings = [];
  for (let i = 0; i < F; i++) {
    const ring = [];
    for (let k = 0; k < P; k++) {
      const ps = profile[k][0] * swArr[i];
      const pt = profile[k][1] * shArr[i];
      ring.push(
        new THREE.Vector3()
          .copy(centers[i])
          .addScaledVector(sAxes[i], ps)
          .addScaledVector(uAxes[i], pt)
      );
    }
    rings.push(ring);
  }

  const pushVertex = (v, u, vv, c) => {
    const idx = posArr.length / 3;
    posArr.push(v.x, v.y, v.z);
    uvArr.push(u, vv);
    colArr.push(c[0], c[1], c[2]);
    return idx;
  };

  for (let k = 0; k < P; k++) {
    const k1 = (k + 1) % P;
    const pA = profile[k], pB = profile[k1];
    const ds = pB[0] - pA[0], dt = pB[1] - pA[1];
    const dl = Math.hypot(ds, dt) || 1e-6;
    const enS = dt / dl, enT = -ds / dl; // CCW profile outward normal
    const broad = Math.abs(enT) >= Math.abs(enS);
    const uOf = (s, t) => (broad ? s / w + 0.5 : t / h + 0.5);

    const outWorld = centers.map((_, i) =>
      new THREE.Vector3().addScaledVector(sAxes[i], enS).addScaledVector(uAxes[i], enT).normalize()
    );

    const base = posArr.length / 3;
    for (let i = 0; i < F; i++) {
      for (let end = 0; end < 2; end++) {
        const p = end === 0 ? pA : pB;
        const v = rings[i][end === 0 ? k : k1];
        let u, vv;
        if (deckUV) {
          const py = broad
            ? 0.022 + clamp(p[0] / w + 0.5, 0, 1) * 0.956
            : enS < 0 ? 0.055 : 0.945;
          u = deckUV.uStart + (dist[i] / distTotal) * deckUV.uSpan;
          vv = (deckUV.row + py) / 8;
        } else if (masonryUV) {
          const ow = outWorld[i];
          if (Math.abs(ow.y) > 0.7) {
            u = v.x * 0.52;
            vv = v.z * 0.52;
          } else if (Math.abs(ow.z) >= Math.abs(ow.x)) {
            u = v.x / 0.96;
            vv = v.y / 0.96;
          } else {
            u = v.z / 0.96;
            vv = v.y / 0.96;
          }
        } else {
          u = uOf(p[0], p[1]);
          vv = dist[i] * uvScaleV + vOffsetSeed;
        }
        const c = colorFn ? colorFn(v, p[0], p[1], dist[i]) : [1, 1, 1];
        pushVertex(v, u, vv, c);
      }
    }

    const outMid = new THREE.Vector3();
    for (let i = 0; i < F - 1; i++) {
      const a = base + i * 2;
      const b = a + 1;
      const c = base + (i + 1) * 2 + 1;
      const d = base + (i + 1) * 2;
      outMid.addVectors(rings[i][k], rings[i][k1]).multiplyScalar(0.5).sub(centers[i]);
      _tmpA.set(posArr[a * 3], posArr[a * 3 + 1], posArr[a * 3 + 2]);
      _tmpB.set(posArr[b * 3], posArr[b * 3 + 1], posArr[b * 3 + 2]);
      _tmpC.set(posArr[c * 3], posArr[c * 3 + 1], posArr[c * 3 + 2]);
      _tmpN.subVectors(_tmpB, _tmpA).cross(_tmpC.sub(_tmpA));
      if (_tmpN.dot(outMid) >= 0) idxArr.push(a, b, c, a, c, d);
      else idxArr.push(a, c, b, a, d, c);
    }
  }

  // End caps (cut end-grain slightly darker)
  const capEnds = [
    { ring: 0, out: new THREE.Vector3().subVectors(centers[0], centers[1]).normalize() },
    { ring: F - 1, out: new THREE.Vector3().subVectors(centers[F - 1], centers[F - 2]).normalize() },
  ];
  for (const cap of capEnds) {
    const i = cap.ring;
    const c0 = colorFn ? colorFn(centers[i], 0, 0, dist[i]) : [1, 1, 1];
    const centerIdx = pushVertex(centers[i], 0.5, 0.5, [c0[0] * 0.8, c0[1] * 0.8, c0[2] * 0.8]);
    const ringStart = posArr.length / 3;
    for (let k = 0; k < P; k++) {
      const p = profile[k];
      let u, vv;
      if (deckUV) {
        u = deckUV.uStart + (i === 0 ? 0 : deckUV.uSpan);
        vv = (deckUV.row + 0.5) / 8;
      } else if (masonryUV) {
        u = (rings[i][k].x + rings[i][k].z) * 0.52;
        vv = (rings[i][k].z - rings[i][k].x) * 0.52;
      } else {
        u = p[0] / w + 0.5;
        vv = p[1] / h + 0.5;
      }
      pushVertex(rings[i][k], u, vv, [c0[0] * 0.82, c0[1] * 0.82, c0[2] * 0.82]);
    }
    for (let k = 0; k < P; k++) {
      const a = ringStart + k;
      const b = ringStart + ((k + 1) % P);
      _tmpA.set(posArr[a * 3], posArr[a * 3 + 1], posArr[a * 3 + 2]);
      _tmpB.set(posArr[b * 3], posArr[b * 3 + 1], posArr[b * 3 + 2]);
      _tmpC.set(posArr[centerIdx * 3], posArr[centerIdx * 3 + 1], posArr[centerIdx * 3 + 2]);
      _tmpN.subVectors(_tmpA, _tmpC).cross(_tmpB.sub(_tmpC));
      if (_tmpN.dot(cap.out) >= 0) idxArr.push(centerIdx, a, b);
      else idxArr.push(centerIdx, b, a);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(posArr, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvArr, 2));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colArr, 3));
  geo.setIndex(idxArr);
  geo.computeVertexNormals();
  return geo;
}

function straightFrames(p0, p1, sideHint, steps = 1) {
  const tangent = new THREE.Vector3().subVectors(p1, p0).normalize();
  const side = sideHint.clone().addScaledVector(tangent, -sideHint.dot(tangent));
  if (side.lengthSq() < 1e-8) side.set(1, 0, 0).addScaledVector(tangent, -tangent.x);
  side.normalize();
  const up = new THREE.Vector3().crossVectors(side, tangent).normalize();
  const frames = [];
  for (let i = 0; i <= steps; i++) {
    frames.push({
      c: new THREE.Vector3().lerpVectors(p0, p1, i / steps),
      s: side.clone(),
      u: up.clone(),
    });
  }
  return frames;
}

function archFrames(x0, x1, yFn, z, steps) {
  const frames = [];
  for (let i = 0; i <= steps; i++) {
    const x = lerp(x0, x1, i / steps);
    const slope = (yFn(x + 0.01) - yFn(x - 0.01)) * 50;
    const tangent = new THREE.Vector3(1, slope, 0).normalize();
    const side = new THREE.Vector3(0, 0, 1);
    const up = new THREE.Vector3().crossVectors(side, tangent).normalize();
    frames.push({ c: new THREE.Vector3(x, yFn(x), z), s: side, u: up });
  }
  return frames;
}

function addStraightTimber(batch, p0, p1, w, h, bevel, sideHint, opts = {}) {
  const steps = opts.steps ?? 1;
  const geo = buildSweptGeometry(straightFrames(p0, p1, sideHint, steps), w, h, bevel, opts);
  batch.add(geo, null, opts.tint || null);
  return geo;
}

// Arc-length parameterization of the arch curve along X
function archArcSampler(x0, x1, yFn) {
  const N = 1200;
  const xs = new Float64Array(N + 1);
  const ss = new Float64Array(N + 1);
  xs[0] = x0;
  ss[0] = 0;
  for (let i = 1; i <= N; i++) {
    const x = lerp(x0, x1, i / N);
    xs[i] = x;
    ss[i] = ss[i - 1] + Math.hypot(x - xs[i - 1], yFn(x) - yFn(xs[i - 1]));
  }
  const total = ss[N];
  return {
    total,
    xAtArc(s) {
      const target = clamp(s, 0, total);
      let lo = 0, hi = N;
      while (hi - lo > 1) {
        const mid = (lo + hi) >> 1;
        if (ss[mid] <= target) lo = mid;
        else hi = mid;
      }
      const t = (target - ss[lo]) / Math.max(ss[hi] - ss[lo], 1e-9);
      return lerp(xs[lo], xs[hi], t);
    },
  };
}

// ---------------------------------------------------------------------------
// Wrought-iron plates/bolts & masonry wetness shader
// ---------------------------------------------------------------------------
function addHexBolt(batch, templateHex, templateWasher, position, normalDir, scale = 1, rustTone = 1) {
  const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), normalDir.clone().normalize());
  const m = new THREE.Matrix4().compose(position, q, new THREE.Vector3(scale, scale, scale));
  // Rubbed hex bolt heads catch brighter sky/metal highlights against darker forged plates
  const tint = [2.05 * rustTone, 2.0 * rustTone, 1.9 * rustTone];
  batch.add(templateHex, m, tint);
  batch.add(templateWasher, m, [0.75, 0.74, 0.7]);
}

function addBoltedPlate(ironBatch, hexGeo, washerGeo, center, normalDir, width, height, cols, rows, rand) {
  const n = normalDir.clone().normalize();
  const upRef = Math.abs(n.y) < 0.85 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);
  const side = new THREE.Vector3().crossVectors(upRef, n).normalize();
  const up = new THREE.Vector3().crossVectors(n, side).normalize();
  const plateThick = 0.012;
  const p0 = center.clone().addScaledVector(n, -plateThick * 0.5);
  const p1 = center.clone().addScaledVector(n, plateThick * 0.5);
  const plateGeo = buildSweptGeometry(
    [
      { c: p0, s: side, u: up },
      { c: p1, s: side, u: up },
    ],
    width,
    height,
    0.003,
    { nArc: 1, colorFn: () => [0.78, 0.79, 0.76] }
  );
  ironBatch.add(plateGeo);

  const spanW = Math.max(0, width - 0.032);
  const spanH = Math.max(0, height - 0.034);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const ox = cols === 1 ? 0 : (c / (cols - 1) - 0.5) * spanW;
      const oy = rows === 1 ? 0 : (r / (rows - 1) - 0.5) * spanH;
      const p = center
        .clone()
        .addScaledVector(side, ox)
        .addScaledVector(up, oy)
        .addScaledVector(n, plateThick * 0.5 + 0.0045);
      addHexBolt(ironBatch, hexGeo, washerGeo, p, n, 0.92 + rand() * 0.16, 0.92 + rand() * 0.18);
    }
  }
}

function applyWetnessShader(material, opts = {}) {
  const wetStart = opts.wetStart ?? 0.02;
  const wetEnd = opts.wetEnd ?? 0.25;
  const darken = opts.darken ?? 0.56;
  const wetRough = opts.wetRough ?? 0.22;
  material.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vWetWorldPos;')
      .replace(
        '#include <worldpos_vertex>',
        '#include <worldpos_vertex>\nvWetWorldPos = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;'
      );
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vWetWorldPos;')
      .replace(
        '#include <color_fragment>',
        `#include <color_fragment>
        float wetWave = sin( vWetWorldPos.x * 2.7 + vWetWorldPos.z * 3.1 ) * 0.018 + sin( vWetWorldPos.x * 7.3 - vWetWorldPos.z * 5.9 ) * 0.008;
        float givernyWetMask = 1.0 - smoothstep( ${wetStart.toFixed(4)}, ${wetEnd.toFixed(4)} + wetWave, vWetWorldPos.y );
        diffuseColor.rgb *= mix( 1.0, ${darken.toFixed(4)}, givernyWetMask );`
      )
      .replace(
        '#include <roughnessmap_fragment>',
        `#include <roughnessmap_fragment>
        roughnessFactor = mix( roughnessFactor, ${wetRough.toFixed(4)}, givernyWetMask * 0.9 );`
      );
  };
  material.customProgramCacheKey = () => `giverny-wet-${wetStart}-${wetEnd}-${darken}-${wetRough}`;
  return material;
}

// ---------------------------------------------------------------------------
// Gnarled vine tube builder (parallel-transport frames, bark flutes, V along bark)
// ---------------------------------------------------------------------------
function buildGnarledTubeGeometry(curve, tubularSegments, radialSegments, radiusFn, opts = {}) {
  const fluteAmp = opts.fluteAmp ?? 0.14;
  const uRepeat = opts.uRepeat ?? 1;
  const vScale = opts.vScale ?? 1.5;
  const pts = [];
  const tangents = [];
  for (let i = 0; i <= tubularSegments; i++) pts.push(curve.getPointAt(i / tubularSegments));
  for (let i = 0; i <= tubularSegments; i++) {
    const a = pts[Math.max(0, i - 1)], b = pts[Math.min(tubularSegments, i + 1)];
    tangents.push(new THREE.Vector3().subVectors(b, a).normalize());
  }

  const normals = [], binormals = [];
  const t0 = tangents[0];
  const ref = Math.abs(t0.y) < 0.9 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);
  const n0 = new THREE.Vector3().crossVectors(t0, ref).normalize();
  normals.push(n0);
  binormals.push(new THREE.Vector3().crossVectors(t0, n0).normalize());
  for (let i = 1; i <= tubularSegments; i++) {
    const T = tangents[i];
    const N = normals[i - 1].clone().addScaledVector(T, -normals[i - 1].dot(T)).normalize();
    normals.push(N);
    binormals.push(new THREE.Vector3().crossVectors(T, N).normalize());
  }

  const posArr = [];
  const uvArr = [];
  const idxArr = [];
  let arcLen = 0;

  for (let i = 0; i <= tubularSegments; i++) {
    const t = i / tubularSegments;
    const p = pts[i];
    if (i > 0) arcLen += p.distanceTo(pts[i - 1]);
    const N = normals[i], B = binormals[i];
    const rBase = radiusFn(t);
    const twist = t * (opts.twist ?? 16);
    for (let j = 0; j <= radialSegments; j++) {
      const phi = (j / radialSegments) * Math.PI * 2;
      const flute =
        1 +
        fluteAmp * Math.sin(phi * 5 + twist) +
        fluteAmp * 0.55 * Math.sin(phi * 3 - twist * 1.4 + 1.2);
      const r = Math.max(0.0012, rBase * flute);
      const cx = Math.cos(phi), sy = Math.sin(phi);
      posArr.push(
        p.x + (N.x * cx + B.x * sy) * r,
        p.y + (N.y * cx + B.y * sy) * r,
        p.z + (N.z * cx + B.z * sy) * r
      );
      // U around circumference (willowBark ridges run along U variation), V along length
      uvArr.push((j / radialSegments) * uRepeat, arcLen * vScale);
    }
  }

  const ringStride = radialSegments + 1;
  for (let i = 0; i < tubularSegments; i++) {
    for (let j = 0; j < radialSegments; j++) {
      const a = i * ringStride + j;
      const b = a + ringStride;
      const c = b + 1;
      const d = a + 1;
      idxArr.push(a, d, b, b, d, c);
    }
  }

  // Base cap so thick cut vine ends are never hollow
  const centerIdx = posArr.length / 3;
  const p0 = pts[0];
  posArr.push(p0.x, p0.y, p0.z);
  uvArr.push(0.5, 0);
  for (let j = 0; j <= radialSegments; j++) {
    const src = j * 3;
    posArr.push(posArr[src], posArr[src + 1], posArr[src + 2]);
    uvArr.push(j / radialSegments, 0.02);
  }
  const baseOut = tangents[0].clone().negate();
  for (let j = 0; j < radialSegments; j++) {
    const a = centerIdx + 1 + j;
    const b = a + 1;
    _tmpA.set(posArr[a * 3], posArr[a * 3 + 1], posArr[a * 3 + 2]);
    _tmpB.set(posArr[b * 3], posArr[b * 3 + 1], posArr[b * 3 + 2]);
    _tmpC.set(p0.x, p0.y, p0.z);
    _tmpN.subVectors(_tmpA, _tmpC).cross(_tmpB.sub(_tmpC));
    if (_tmpN.dot(baseOut) >= 0) idxArr.push(centerIdx, a, b);
    else idxArr.push(centerIdx, b, a);
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(posArr, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvArr, 2));
  geo.setIndex(idxArr);
  geo.computeVertexNormals();
  return geo;
}

// ---------------------------------------------------------------------------
// True-3D Sculpted Botanical Geometry: Wisteria Racemes & Compound Pinnate Sprigs
//   - 100% real sculpted 3D petal / bud / leaflet surfaces (InstancedMesh, no alphaTest)
//   - sRGB hex palette converted to linear THREE.Color vertex colors
//   - Soft outward-blended botanical normals (60% raceme-outward + 40% petal curvature)
// ---------------------------------------------------------------------------
const RACEME_VARIANT_SPECS = {
  shortFull: { length: 0.45, floretCount: 38, bendX: 0.015, bendZ: 0.012, sizeTop: 1.14, sizeTip: 0.64, seed: 41071 },
  mediumGraceful: { length: 0.65, floretCount: 42, bendX: -0.02, bendZ: 0.018, sizeTop: 1.1, sizeTip: 0.6, seed: 52331 },
  longTapering: { length: 0.86, floretCount: 46, bendX: 0.03, bendZ: -0.022, sizeTop: 1.06, sizeTip: 0.55, seed: 69113 },
};

const LEAF_SPRIG_LENGTH = 0.28;
const GOLDEN_ANGLE_RAD = Math.PI * (3 - Math.sqrt(5)); // 137.50776 deg botanical divergence

// Linear palette swatches (THREE.Color converts hex sRGB -> linear-sRGB working space)
const BOT_PAL = {
  calyx: new THREE.Color('#4e3d7a'),
  core: new THREE.Color('#5f4b8c'),
  deepLav: new THREE.Color('#9680c9'),
  lilac: new THREE.Color('#b49be0'),
  blush: new THREE.Color('#d3c2ee'),
  pale: new THREE.Color('#e2d4f4'),
  pearl: new THREE.Color('#efe7f5'),
  pinkWhisper: new THREE.Color('#edd7ea'),
  budCream: new THREE.Color('#d9d4bc'),
  eye: new THREE.Color('#f5ecda'),
  stem: new THREE.Color('#5d7352'),
  stemLight: new THREE.Color('#6e835e'),
  leafBase: new THREE.Color('#436930'),
  leafMid: new THREE.Color('#5f8b3b'),
  leafTip: new THREE.Color('#99b855'),
  leafYoung: new THREE.Color('#adc668'),
  leafVein: new THREE.Color('#8fae5b'),
  rachis: new THREE.Color('#536b35'),
};

class BotanicalBuilder {
  constructor() {
    this.pos = [];
    this.col = [];
    this.out = [];
    this.wrap = [];
    this.trans = [];
    this.idx = [];
  }

  vert(p, outDir, c, transWeight, wrapWeight) {
    const i = this.pos.length / 3;
    this.pos.push(p.x, p.y, p.z);
    this.col.push(c.r, c.g, c.b);
    this.out.push(outDir.x, outDir.y, outDir.z);
    this.wrap.push(wrapWeight);
    this.trans.push(transWeight);
    return i;
  }

  tri(a, b, c) {
    this.idx.push(a, b, c);
  }

  // Smooth parametric surface grid: u in [-1, 1], v in [0, 1]. Shared vertices -> smooth normals.
  addSurface(nu, nv, pointFn, colorFn, outFn, wrapWeight, transFn) {
    const start = this.pos.length / 3;
    const stride = nu + 1;
    for (let j = 0; j <= nv; j++) {
      const v = j / nv;
      for (let i = 0; i <= nu; i++) {
        const u = (i / nu) * 2 - 1;
        const p = pointFn(u, v);
        const c = colorFn(u, v);
        const o = outFn(u, v, p);
        const tr = transFn ? transFn(u, v) : 1.0;
        this.vert(p, o, c, tr, wrapWeight);
      }
    }
    for (let j = 0; j < nv; j++) {
      for (let i = 0; i < nu; i++) {
        const a = start + j * stride + i;
        const b = a + 1;
        const d = a + stride;
        const e = d + 1;
        this.tri(a, d, e);
        this.tri(a, e, b);
      }
    }
  }

  // Swept smooth tube (rachis, pedicels, calyx cups, closed teardrop buds) with radial frames.
  addTube(centers, radii, radialSegs, colorFn, transWeight, wrapWeight, capEnd = true, fluteAmp = 0, outwardRef = null) {
    const ringCount = centers.length;
    const start = this.pos.length / 3;
    const cTmp = new THREE.Color();
    const p = new THREE.Vector3();
    const outD = new THREE.Vector3();

    for (let i = 0; i < ringCount; i++) {
      const t = i / (ringCount - 1);
      const prev = centers[Math.max(0, i - 1)];
      const next = centers[Math.min(ringCount - 1, i + 1)];
      const T = new THREE.Vector3().subVectors(next, prev).normalize();
      const ref = Math.abs(T.y) < 0.88 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);
      const B1 = new THREE.Vector3().crossVectors(T, ref).normalize();
      const B2 = new THREE.Vector3().crossVectors(T, B1).normalize();
      colorFn(t, cTmp);

      for (let j = 0; j < radialSegs; j++) {
        const phi = (j / radialSegs) * Math.PI * 2;
        const cs = Math.cos(phi), sn = Math.sin(phi);
        const flute = 1 + fluteAmp * Math.cos(5 * phi + t * 1.2);
        const r = radii[i] * flute;
        const dir = new THREE.Vector3().addScaledVector(B1, cs).addScaledVector(B2, sn).normalize();
        p.copy(centers[i]).addScaledVector(dir, r);
        outD.copy(dir);
        if (outwardRef) outD.lerp(outwardRef, 0.35).normalize();
        this.vert(p, outD, cTmp, transWeight, wrapWeight);
      }
    }

    for (let i = 0; i < ringCount - 1; i++) {
      for (let j = 0; j < radialSegs; j++) {
        const j1 = (j + 1) % radialSegs;
        const a = start + i * radialSegs + j;
        const b = start + i * radialSegs + j1;
        const c = start + (i + 1) * radialSegs + j;
        const d = start + (i + 1) * radialSegs + j1;
        this.tri(a, c, b);
        this.tri(b, c, d);
      }
    }

    if (capEnd) {
      const last = centers[ringCount - 1];
      colorFn(1, cTmp);
      const centerIdx = this.vert(last, new THREE.Vector3(0, -1, 0), cTmp, transWeight * 0.5, 0.2);
      const baseRing = start + (ringCount - 1) * radialSegs;
      for (let j = 0; j < radialSegs; j++) {
        this.tri(baseRing + j, centerIdx, baseRing + ((j + 1) % radialSegs));
      }
    }
  }

  finish(name, refLength) {
    const vCount = this.pos.length / 3;
    const positions = new Float32Array(this.pos);
    const normals = new Float32Array(vCount * 3);
    const idxArr = vCount > 65535 ? new Uint32Array(this.idx) : new Uint16Array(this.idx);

    // Orient every triangle consistently with its botanical outward normal reference so
    // geometric normals and DoubleSide face normals never disagree.
    const pa = new THREE.Vector3(), pb = new THREE.Vector3(), pc = new THREE.Vector3();
    const e1 = new THREE.Vector3(), e2 = new THREE.Vector3(), fn = new THREE.Vector3();
    const avgOut = new THREE.Vector3();

    for (let t = 0; t < idxArr.length; t += 3) {
      const ia = idxArr[t], ib = idxArr[t + 1], ic = idxArr[t + 2];
      pa.fromArray(positions, ia * 3);
      pb.fromArray(positions, ib * 3);
      pc.fromArray(positions, ic * 3);
      e1.subVectors(pb, pa);
      e2.subVectors(pc, pa);
      fn.crossVectors(e1, e2);
      avgOut.set(
        this.out[ia * 3] + this.out[ib * 3] + this.out[ic * 3],
        this.out[ia * 3 + 1] + this.out[ib * 3 + 1] + this.out[ic * 3 + 1],
        this.out[ia * 3 + 2] + this.out[ib * 3 + 2] + this.out[ic * 3 + 2]
      );
      if (fn.dot(avgOut) < 0) {
        idxArr[t + 1] = ic;
        idxArr[t + 2] = ib;
      }
      // Accumulate area-weighted smooth local surface normal (using oriented winding)
      pa.fromArray(positions, idxArr[t] * 3);
      pb.fromArray(positions, idxArr[t + 1] * 3);
      pc.fromArray(positions, idxArr[t + 2] * 3);
      e1.subVectors(pb, pa);
      e2.subVectors(pc, pa);
      fn.crossVectors(e1, e2);
      for (const vi of [idxArr[t], idxArr[t + 1], idxArr[t + 2]]) {
        normals[vi * 3] += fn.x;
        normals[vi * 3 + 1] += fn.y;
        normals[vi * 3 + 2] += fn.z;
      }
    }

    // Blend local petal curvature with raceme-outward normal -> soft light-wrapping petals
    for (let i = 0; i < vCount; i++) {
      let nx = normals[i * 3], ny = normals[i * 3 + 1], nz = normals[i * 3 + 2];
      const nl = Math.hypot(nx, ny, nz) || 1;
      nx /= nl; ny /= nl; nz /= nl;
      const w = this.wrap[i];
      let ox = this.out[i * 3], oy = this.out[i * 3 + 1], oz = this.out[i * 3 + 2];
      const ol = Math.hypot(ox, oy, oz) || 1;
      ox /= ol; oy /= ol; oz /= ol;
      let bx = nx * (1 - w) + ox * w;
      let by = ny * (1 - w) + oy * w;
      let bz = nz * (1 - w) + oz * w;
      const bl = Math.hypot(bx, by, bz) || 1;
      normals[i * 3] = bx / bl;
      normals[i * 3 + 1] = by / bl;
      normals[i * 3 + 2] = bz / bl;
    }

    const geo = new THREE.BufferGeometry();
    geo.name = name;
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
    geo.setAttribute('color', new THREE.Float32BufferAttribute(this.col, 3));
    geo.setAttribute('aTrans', new THREE.Float32BufferAttribute(this.trans, 1));
    geo.setIndex(new THREE.BufferAttribute(idxArr, 1));
    geo.computeBoundingBox();
    geo.computeBoundingSphere();
    geo.userData.refLength = refLength;
    return geo;
  }
}

// Raceme centerline: gently curved drooping axis from (0,0,0) down to y = -length
function makeRacemeCenterline(spec, rand) {
  const l = spec.length;
  const bendX = spec.bendX * lerp(0.75, 1.3, rand());
  const bendZ = spec.bendZ * lerp(0.75, 1.3, rand());
  return (t) => new THREE.Vector3(
    bendX * Math.sin(t * Math.PI * 0.92) + bendX * 0.35 * t * t,
    -l * t,
    bendZ * Math.sin(t * Math.PI * 0.85) * t + bendZ * 0.4 * t * t
  );
}

function racemeOutwardAt(p, centerlineFn) {
  const tApprox = clamp(-p.y / 0.9, 0, 1);
  // Evaluate exact centerline height match by sampling once near y
  let t = tApprox;
  for (let k = 0; k < 2; k++) {
    const c = centerlineFn(t);
    t = clamp(t + (-p.y - -c.y) / 0.9 * 0.5, 0, 1);
  }
  const c = centerlineFn(t);
  const dx = p.x - c.x, dz = p.z - c.z;
  const len = Math.hypot(dx, dz) || 1;
  return new THREE.Vector3(dx / len, 0.22, dz / len).normalize();
}

function buildFloret(b, opts) {
  const { base, R, F, U, S, t, size, openness, floretVar, centerlineFn } = opts;
  const outW = () => (u, v, p) => racemeOutwardAt(p, centerlineFn);
  const _c = new THREE.Color();

  // Closed / near-closed teardrop flower bud
  if (openness < 0.27) {
    const budT = clamp((0.27 - openness) / 0.27, 0, 1);
    const budScale = lerp(1.12, 0.84, budT) * clamp(size, 0.58, 1.2);
    const budLen = 0.019 * budScale;
    const budR = 0.0058 * budScale;
    const axis = new THREE.Vector3().copy(F).multiplyScalar(0.86).addScaledVector(U, -0.28).normalize();
    // Slightly curved teardrop axis curving gently inward/downward along raceme tip
    const curveDir = new THREE.Vector3().copy(U).multiplyScalar(-0.22);
    const centers = [], radii = [];
    const RINGS = 7;
    for (let k = 0; k < RINGS; k++) {
      const v = k / (RINGS - 1);
      const c = base.clone().addScaledVector(axis, budLen * v).addScaledVector(curveDir, budLen * v * v * 0.35);
      centers.push(c);
      const env = Math.pow(Math.sin(Math.PI * (0.09 + 0.9 * v)), 0.88) * (1 - 0.24 * v);
      radii.push(Math.max(0.00022, budR * env));
    }
    const paleness = clamp(smoothstep(0.45, 0.96, t) * 0.75 + floretVar * 0.25, 0, 1);
    b.addTube(
      centers,
      radii,
      7,
      (v, col) => {
        // Deep lavender calyx neck -> plump lilac-lavender bud body -> pearl/pink tip blush
        col.copy(BOT_PAL.core).lerp(BOT_PAL.budCream, 0.18 + paleness * 0.35);
        col.lerp(_c.copy(BOT_PAL.lilac).lerp(BOT_PAL.blush, 0.35 + paleness * 0.4), smoothstep(0.05, 0.34, v));
        col.lerp(BOT_PAL.blush, smoothstep(0.35, 0.78, v) * (0.25 + 0.35 * paleness));
        const tipTarget = floretVar < 0.42 ? BOT_PAL.pearl : floretVar < 0.78 ? BOT_PAL.pinkWhisper : BOT_PAL.budCream;
        col.lerp(tipTarget, smoothstep(0.74, 1.0, v) * (0.38 + 0.42 * paleness));
        col.multiplyScalar(0.95 + floretVar * 0.1);
      },
      0.78,
      0.55,
      true,
      0.06,
      R
    );
    return;
  }

  const openT = smoothstep(0.27, 1.0, openness); // 0 half-open -> 1 full open
  const paleness = smoothstep(0.3, 0.95, t) * 0.45;

  // Deep velvety 5-lobed calyx cup at floret base
  const calyxCenters = [
    base.clone().addScaledVector(F, -0.0008 * size),
    base.clone().addScaledVector(F, 0.0026 * size),
    base.clone().addScaledVector(F, 0.0056 * size),
  ];
  b.addTube(
    calyxCenters,
    [0.0028 * size, 0.0041 * size, 0.0052 * size],
    6,
    (ct, col) => {
      col.copy(BOT_PAL.calyx).lerp(BOT_PAL.core, smoothstep(0.1, 1.0, ct));
      col.multiplyScalar(0.92 + floretVar * 0.14);
    },
    0.15,
    0.5,
    false,
    0.08,
    R
  );

  // Central keel (lower fused boat petal) - fills inner flower with sculptural lilac depth
  const keelDir = new THREE.Vector3().copy(F).addScaledVector(U, -0.32).normalize();
  const keelLen = 0.0195 * size * lerp(0.8, 1.0, openT);
  const keelHalfW = 0.0058 * size * lerp(0.65, 1.0, openT);
  b.addSurface(
    2, 4,
    (u, v) => {
      const wEnv = Math.max(0.05, Math.pow(Math.sin(Math.PI * (0.08 + 0.88 * v)), 0.8));
      const pos = base.clone().addScaledVector(F, 0.0025 * size).addScaledVector(keelDir, keelLen * v);
      pos.addScaledVector(S, u * keelHalfW * wEnv);
      // V-boat fold: edges rise toward banner (U), center keel keel-prow dips (-U)
      pos.addScaledVector(U, Math.abs(u) * 0.0018 * size * wEnv - 0.0014 * size * (1 - u * u) * Math.sin(Math.PI * v));
      return pos;
    },
    (u, v) => {
      _c.copy(BOT_PAL.core).lerp(BOT_PAL.deepLav, smoothstep(0.05, 0.45, v)).lerp(BOT_PAL.lilac, smoothstep(0.45, 1.0, v) * 0.85);
      return _c.clone();
    },
    outW(),
    0.6,
    (u, v) => 0.45 + 0.35 * v
  );

  // Twin drooping wing petals - pastel blush-lilac outer wings with soft lilac bases
  for (const side of [-1, 1]) {
    const wingLen = 0.027 * size * lerp(0.92, 1.0, openT);
    const wingHalfW = 0.0064 * size * lerp(0.76, 1.0, openT);
    const spread = lerp(0.1, 0.3, openT);
    const WT = new THREE.Vector3()
      .copy(F)
      .addScaledVector(S, side * spread)
      .addScaledVector(U, -lerp(0.18, 0.04, openT))
      .normalize();
    const wingRoot = base.clone().addScaledVector(F, 0.0032 * size).addScaledVector(S, side * 0.0016 * size);
    const wN = new THREE.Vector3().copy(U).multiplyScalar(0.72).addScaledVector(R, 0.55).normalize();

    b.addSurface(
      4, 5,
      (u, v) => {
        const wEnv = Math.max(0.06, Math.pow(Math.sin(Math.PI * Math.pow(v, 0.78)), 0.82));
        const hw = wingHalfW * wEnv;
        const pos = wingRoot.clone().addScaledVector(WT, wingLen * v).addScaledVector(S, u * hw);
        // Boat-shaped cup along WN + graceful downward droop of tip
        const boat = 0.0026 * size * u * u * Math.sin(Math.PI * v) * (0.4 + 0.6 * openT);
        pos.addScaledVector(wN, boat - 0.0032 * size * v * v);
        return pos;
      },
      (u, v) => {
        _c.copy(BOT_PAL.deepLav).lerp(BOT_PAL.lilac, smoothstep(0.0, 0.3, v));
        _c.lerp(BOT_PAL.blush, smoothstep(0.38, 0.85, v) * 0.85);
        _c.lerp(BOT_PAL.pale, smoothstep(0.78, 1.0, v) * 0.34 + smoothstep(0.75, 1.0, Math.abs(u)) * 0.14);
        _c.lerp(BOT_PAL.blush, paleness * 0.45);
        _c.multiplyScalar(0.95 + floretVar * 0.1);
        return _c.clone();
      },
      outW(),
      0.6,
      (u, v) => 0.6 + 0.32 * v
    );
  }

  // Showy cupped banner (standard) petal - broad rounded 3D fan, tilted gently outward & upward
  const bannerLen = 0.029 * size * lerp(0.92, 1.0, openT);
  const bannerHalfW = 0.0145 * size * lerp(0.68, 1.0, openT);
  const bTilt = lerp(0.34, 0.22, openT); // angle from F toward U: steeply hanging imbricated banners
  const BT = new THREE.Vector3().copy(F).multiplyScalar(Math.cos(bTilt)).addScaledVector(U, Math.sin(bTilt)).normalize();
  const BN = new THREE.Vector3().copy(U).multiplyScalar(Math.cos(bTilt)).addScaledVector(F, -Math.sin(bTilt)).normalize();
  const bannerRoot = base.clone().addScaledVector(F, 0.0032 * size).addScaledVector(U, 0.0012 * size);

  b.addSurface(
    6, 5,
    (u, v) => {
      // Narrow claw -> full broad rounded lobe -> softly rounded apex
      const sEnv = Math.pow(Math.sin(Math.PI * (0.06 + 0.88 * v)), 0.58) * lerp(0.24, 1.0, smoothstep(0.0, 0.38, v));
      const wEnv = Math.max(0.035, sEnv);
      const hw = bannerHalfW * wEnv;
      const pos = bannerRoot.clone().addScaledVector(BT, bannerLen * v).addScaledVector(S, u * hw);
      // Cupped banner: margins curl up toward +BN, gentle outward reflex arc along midrib
      const cup = bannerLen * lerp(0.36, 0.2, openT) * (u * u) * Math.sin(Math.PI * (0.12 + 0.8 * v));
      const reflex = bannerLen * (0.09 * Math.sin(Math.PI * v) - 0.13 * v * v);
      pos.addScaledVector(BN, cup + reflex);
      return pos;
    },
    (u, v) => {
      // Deep velvety throat -> luminous lavender body -> pastel blush-lilac rim
      _c.copy(BOT_PAL.core).lerp(BOT_PAL.deepLav, smoothstep(0.04, 0.26, v));
      _c.lerp(BOT_PAL.lilac, smoothstep(0.22, 0.62, v) * 0.9);
      const margin = Math.max(smoothstep(0.62, 0.99, v) * 0.8, smoothstep(0.7, 1.0, Math.abs(u)) * 0.65);
      _c.lerp(BOT_PAL.blush, margin);
      _c.lerp(BOT_PAL.pale, smoothstep(0.86, 1.0, v) * 0.32 + paleness * 0.22);
      // Lush lavender-lilac body richness in upper raceme, fading paler toward lower tip
      const coreRich = (1 - smoothstep(0.1, 0.68, t)) * (1 - margin * 0.65) * smoothstep(0.15, 0.4, v);
      _c.lerp(BOT_PAL.deepLav, coreRich * 0.34);
      // Signature wisteria creamy-ivory nectar eye spot near banner claw
      const eyeMask = (1 - smoothstep(0.2, 0.48, Math.abs(u))) * smoothstep(0.05, 0.11, v) * (1 - smoothstep(0.2, 0.34, v));
      _c.lerp(BOT_PAL.eye, eyeMask * 0.85 * openT);
      _c.multiplyScalar(0.94 + floretVar * 0.12);
      return _c.clone();
    },
    outW(),
    0.6,
    (u, v) => 0.55 + 0.38 * v
  );
}

function makeSculptedRacemeGeometry(variantKey) {
  const spec = RACEME_VARIANT_SPECS[variantKey];
  const rand = mulberry32(spec.seed);
  const rr = (a, b) => lerp(a, b, rand());
  const b = new BotanicalBuilder();
  const centerlineFn = makeRacemeCenterline(spec, rand);

  // Central drooping peduncle rachis (slender olive-sage stem) + short top peduncle stub into twig
  const STEM_SEGS = 20, STEM_RADIAL = 6;
  const stemCenters = [], stemRadii = [];
  for (let i = 0; i <= STEM_SEGS; i++) {
    const t = i / STEM_SEGS;
    stemCenters.push(centerlineFn(t));
    stemRadii.push(lerp(0.0023, 0.00065, Math.pow(t, 0.85)));
  }
  // Prepend short attachment stub above y=0 so raceme seats snugly under twig/purlin
  stemCenters.unshift(new THREE.Vector3(0, 0.016, 0));
  stemRadii.unshift(0.0025);
  b.addTube(
    stemCenters,
    stemRadii,
    STEM_RADIAL,
    (st, col) => {
      col.copy(BOT_PAL.stem).lerp(BOT_PAL.stemLight, smoothstep(0.5, 1.0, st) * 0.45);
    },
    0.08,
    0.2,
    true
  );

  // Golden-angle (137.5 deg) phyllotaxis spiral of individually sculpted florets
  const N = spec.floretCount;
  const phase0 = rand() * Math.PI * 2;
  for (let i = 0; i < N; i++) {
    const t = 0.018 + 0.968 * (i / (N - 1)) + rr(-0.004, 0.004);
    const tc = clamp(t, 0.01, 0.99);
    const theta = phase0 + i * GOLDEN_ANGLE_RAD + rr(-0.07, 0.07);
    const R = new THREE.Vector3(Math.cos(theta), 0, Math.sin(theta));
    const stemPt = centerlineFn(tc);

    // Pedicel: slender curved flower stalk reaching out from rachis to floret receptacle
    const openness = 1.0 - 0.88 * smoothstep(0.42, 0.88, tc);
    const isBud = openness < 0.27;
    const pLen = isBud ? lerp(0.0075, 0.0045, smoothstep(0.72, 1.0, tc)) : lerp(0.0135, 0.008, tc);
    const upLift = isBud ? lerp(0.0, -0.15, tc) : lerp(0.2, 0.06, tc);
    const pDir = new THREE.Vector3().copy(R).add(new THREE.Vector3(0, upLift, 0)).normalize();
    const base = stemPt.clone().addScaledVector(pDir, pLen);
    const pMid = stemPt.clone().lerp(base, 0.5).add(new THREE.Vector3(0, 0.0025, 0));

    b.addTube(
      [stemPt.clone(), pMid, base.clone()],
      [0.00105, 0.00088, 0.00078],
      4,
      (pt, col) => {
        col.copy(BOT_PAL.stem).lerp(BOT_PAL.core, pt * 0.22);
      },
      0.06,
      0.25,
      false
    );

    // Flower frame: F = nodding flower axis (outward & downward), U = banner-up, S = lateral
    const size = lerp(spec.sizeTop, spec.sizeTip, Math.pow(tc, 1.55)) * rr(0.93, 1.07);
    const nodAngle = isBud
      ? lerp(1.18, 1.42, smoothstep(0.6, 1.0, tc)) // buds hang steeper along spire
      : lerp(1.12, 1.38, Math.pow(tc, 0.8)); // strongly pendulous blossoms overlapping like shingles
    const F = new THREE.Vector3()
      .copy(R)
      .multiplyScalar(Math.cos(nodAngle))
      .add(new THREE.Vector3(0, -Math.sin(nodAngle), 0))
      .normalize();
    const U0 = new THREE.Vector3(0, 1, 0).addScaledVector(F, -F.y).normalize(); // projection of +Y perp to F
    // Blend U slightly toward outward radial so banner opens obliquely out/up toward viewer
    const U = U0.clone().lerp(R, 0.24).normalize();
    U.addScaledVector(F, -U.dot(F)).normalize();
    const S = new THREE.Vector3().crossVectors(U, F).normalize();

    buildFloret(b, {
      base,
      R,
      F,
      U,
      S,
      t: tc,
      size,
      openness,
      floretVar: rand(),
      centerlineFn,
    });
  }

  const geo = b.finish(`WisteriaRaceme3D_${variantKey}`, spec.length);
  return { geometry: geo, nativeLength: spec.length };
}

// ---------------------------------------------------------------------------
// True 3D Sculpted Odd-Pinnate Compound Wisteria Leaf Sprig
//   Local space: pivot at rachis base (0,0,0), rachis arcs along -Y bowing toward -Z
//   (local -Z = frond upper face; Rx(pitch) maps local -Z to world +Y skyward for pitch in (0, PI)).
// ---------------------------------------------------------------------------
function makeCompoundSprigGeometry(pairCount, seed) {
  const rand = mulberry32(seed);
  const rr = (a, b) => lerp(a, b, rand());
  const b = new BotanicalBuilder();
  const L = LEAF_SPRIG_LENGTH;

  const rachisPoint = (s) => new THREE.Vector3(
    0.006 * Math.sin(s * 4.2) * s,
    -L * s,
    -0.036 * Math.sin(s * Math.PI * 0.86) + 0.016 * s * s
  );

  // Central slender curved rachis
  const rCenters = [], rRadii = [];
  for (let i = 0; i <= 14; i++) {
    const s = i / 14;
    rCenters.push(rachisPoint(s));
    rRadii.push(lerp(0.0024, 0.0008, s));
  }
  b.addTube(
    rCenters,
    rRadii,
    5,
    (s, col) => col.copy(BOT_PAL.rachis).lerp(BOT_PAL.leafMid, s * 0.5),
    0.08,
    0.2,
    true
  );

  // Pairs of opposite/alternate leaflets + terminal leaflet
  const pairS = pairCount === 4 ? [0.15, 0.33, 0.51, 0.69] : [0.18, 0.41, 0.63];
  const lenFactor = pairCount === 4 ? [0.82, 1.05, 1.08, 0.94] : [0.9, 1.06, 0.98];

  const addLeaflet = (sAttach, sideSign, len, young, spreadAng, leafSeedVar) => {
    const root = rachisPoint(sAttach);
    const T = new THREE.Vector3().subVectors(rachisPoint(Math.min(1, sAttach + 0.02)), rachisPoint(Math.max(0, sAttach - 0.02))).normalize();
    const xRef = new THREE.Vector3(1, 0, 0);
    xRef.addScaledVector(T, -xRef.dot(T)).normalize();
    const faceN = new THREE.Vector3().crossVectors(xRef, T).normalize(); // local -Z frond upper face normal

    const Lx = new THREE.Vector3()
      .copy(T).multiplyScalar(Math.cos(spreadAng))
      .addScaledVector(xRef, sideSign * Math.sin(spreadAng))
      .addScaledVector(faceN, 0.2) // leaflets reach upward toward light off the frond plane
      .normalize();
    const Wx = new THREE.Vector3().crossVectors(faceN, Lx).normalize();
    const Nx = new THREE.Vector3().crossVectors(Lx, Wx).normalize(); // local surface normal (~+faceN)

    // Tiny petiolule connecting leaflet claw seamlessly to rachis
    const leafBase = root.clone().addScaledVector(Lx, 0.0055);
    b.addTube(
      [root.clone(), leafBase.clone()],
      [0.0011, 0.00085],
      4,
      (pt, col) => col.copy(BOT_PAL.rachis),
      0.05,
      0.3,
      false
    );

    const halfWMax = len * 0.212;
    b.addSurface(
      4, 7,
      (u, v) => {
        // Elliptic-lanceolate pointed wisteria leaflet: widest at 41% length, acuminate tip
        const wEnv = Math.max(0.025, Math.pow(Math.sin(Math.PI * Math.pow(v, 0.76)), 1.05) * lerp(0.45, 1.0, smoothstep(0, 0.2, v)));
        const hw = halfWMax * wEnv;
        const pos = leafBase.clone().addScaledVector(Lx, len * v).addScaledVector(Wx, u * hw);
        // Graceful longitudinal arch + gentle center-fold V crease + delicate margin undulation
        const arch = len * (0.16 * Math.sin(Math.PI * v * 0.92) - 0.14 * v * v);
        const crease = Math.abs(u) * hw * 0.16 * wEnv;
        const wave = Math.sin(v * 13 + leafSeedVar * 9) * 0.00045 * Math.abs(u) * wEnv;
        pos.addScaledVector(Nx, arch + crease + wave);
        return pos;
      },
      (u, v) => {
        // Olive-emerald base -> fresh green mid -> sunlit chartreuse tip
        _leafCol.copy(BOT_PAL.leafBase).lerp(BOT_PAL.leafMid, smoothstep(0.0, 0.42, v));
        _leafCol.lerp(BOT_PAL.leafTip, smoothstep(0.32, 1.0, v) * (0.45 + 0.48 * young));
        _leafCol.lerp(BOT_PAL.leafYoung, smoothstep(0.6, 1.0, v) * young * 0.45);
        // Subtle lighter midrib + slightly shaded margin for sculpted definition
        const vein = (1 - smoothstep(0.05, 0.2, Math.abs(u))) * (1 - smoothstep(0.85, 1.0, v));
        _leafCol.lerp(BOT_PAL.leafVein, vein * 0.36);
        _leafCol.multiplyScalar((0.94 + leafSeedVar * 0.12) * (1 - 0.1 * smoothstep(0.8, 1.0, Math.abs(u))));
        return _leafCol.clone();
      },
      (u, v, p) => {
        // Soft wrapped frond normal: outward/up from frond mid-plane
        return faceN.clone().multiplyScalar(0.85).addScaledVector(Lx, 0.22).addScaledVector(Wx, u * 0.28).normalize();
      },
      0.48,
      (u, v) => 0.55 + 0.35 * v
    );
  };

  for (let k = 0; k < pairCount; k++) {
    const lenBase = 0.112 * lenFactor[k] * rr(0.92, 1.08);
    const spreadAng = lerp(0.88, 0.68, k / Math.max(1, pairCount - 1)) + rr(-0.05, 0.05);
    const young = clamp(0.15 + (k / pairCount) * 0.4 + rand() * 0.25, 0, 1);
    for (const side of [-1, 1]) {
      addLeaflet(pairS[k] + (side > 0 ? 0.012 : -0.012), side, lenBase * rr(0.93, 1.07), young, spreadAng, rand());
    }
  }
  // Terminal odd-pinnate leaflet at rachis apex
  addLeaflet(0.94, 1, 0.11 * rr(0.92, 1.08), 0.72, 0.06, rand());

  return { geometry: b.finish(`WisteriaCompoundSprig3D_${pairCount * 2 + 1}Leaflets`, L), nativeLength: L };
}
const _leafCol = new THREE.Color();

// Cupped wisteria banner petal lying flat in XZ (unit length along Z, all vertices y >= 0)
function makeFallenPetalGeometry() {
  const segL = 8, segW = 6;
  const pos = [], col = [], idx = [];
  for (let iz = 0; iz <= segL; iz++) {
    const v = iz / segL;
    const wEnv = Math.pow(Math.sin(Math.PI * (0.05 + 0.9 * v)), 0.78) * lerp(0.56, 1.0, smoothstep(0.0, 0.62, v));
    const halfW = Math.max(0.015, wEnv * 0.38);
    for (let ix = 0; ix <= segW; ix++) {
      const u = ix / segW;
      const s = u * 2 - 1;
      const x = s * halfW;
      const z = v - 0.48;
      const cup = 0.11 * s * s * Math.sin(Math.PI * v) + 0.075 * v * v + 0.025 * Math.sin(Math.PI * v);
      pos.push(x, cup, z);
      // Pale cream-lilac throat near claw, soft lilac body, slightly deeper violet lobe rim
      const throat = 1 - smoothstep(0.02, 0.24, v);
      const rim = smoothstep(0.45, 1.0, Math.abs(s)) * 0.08;
      col.push(
        lerp(1.04 - rim, 1.24, throat),
        lerp(1.0 - rim * 1.4, 1.2, throat),
        lerp(1.02 - rim * 0.3, 0.96, throat)
      );
    }
  }
  const stride = segW + 1;
  for (let iz = 0; iz < segL; iz++) {
    for (let ix = 0; ix < segW; ix++) {
      const a = iz * stride + ix, b = a + 1, c = a + stride, d = c + 1;
      idx.push(a, c, b, b, c, d);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  const p = geo.attributes.position;
  let minY = Infinity;
  for (let i = 0; i < p.count; i++) minY = Math.min(minY, p.getY(i));
  for (let i = 0; i < p.count; i++) p.setY(i, p.getY(i) - minY);
  return geo;
}

// Slender lanceolate willow leaf lying flat in XZ (unit length along Z, all vertices y >= 0)
function makeFallenWillowLeafGeometry() {
  const segL = 10, segW = 4;
  const pos = [], col = [], idx = [];
  for (let iz = 0; iz <= segL; iz++) {
    const v = iz / segL;
    const wEnv = Math.pow(Math.sin(Math.PI * (0.035 + 0.965 * v)), 1.18);
    const halfW = Math.max(0.0015, wEnv * 0.104);
    for (let ix = 0; ix <= segW; ix++) {
      const u = ix / segW;
      const s = u * 2 - 1;
      const x = s * halfW;
      const z = v - 0.48;
      // Gentle V-fold along midrib + slight dry tip curl
      const y = Math.abs(s) * 0.032 * wEnv + 0.05 * Math.pow(v - 0.3, 2) + 0.015;
      pos.push(x, y, z);
      const edge = Math.abs(s);
      col.push(lerp(1.06, 0.92, edge), lerp(1.05, 0.86, edge), lerp(0.9, 0.76, edge));
    }
  }
  const stride = segW + 1;
  for (let iz = 0; iz < segL; iz++) {
    for (let ix = 0; ix < segW; ix++) {
      const a = iz * stride + ix, b = a + 1, c = a + stride, d = c + 1;
      idx.push(a, c, b, b, c, d);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  const p = geo.attributes.position;
  let minY = Infinity;
  for (let i = 0; i < p.count; i++) minY = Math.min(minY, p.getY(i));
  for (let i = 0; i < p.count; i++) p.setY(i, p.getY(i) - minY);
  return geo;
}

// ---------------------------------------------------------------------------
// Botanical Material Shaders: Calm Wind Sway (matched depth) + Backlit Subsurface Glow
//   - Zero alphaTest / alphaMap: razor-sharp anti-aliased 3D petal silhouettes
//   - Gentle subsurface translucency driven by skyUniforms uSunDir/uSunColor/uMoonFactor/uMoonDir
// ---------------------------------------------------------------------------
function applyBotanicalShaders(material, opts) {
  const windTimeUniform = opts.windTimeUniform;
  const refLength = opts.refLength;
  const skyU = (opts.lighting && opts.lighting.skyUniforms) || {};
  const fallbackDir = new THREE.Vector3(-0.6, 0.5, 0.5).normalize();
  const fallbackMoonDir = new THREE.Vector3(0.09, 0.2, -0.97).normalize();

  const sharedUniforms = {
    uWindTime: windTimeUniform,
    uRefLength: { value: refLength },
    uSunDir: skyU.uSunDir || { value: fallbackDir },
    uSunColor: skyU.uSunColor || { value: new THREE.Color('#ffd094') },
    uMoonFactor: skyU.uMoonFactor || { value: 0 },
    uMoonDir: skyU.uMoonDir || { value: fallbackMoonDir },
  };

  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, sharedUniforms);
    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform float uWindTime;
        uniform float uRefLength;`
      )
      .replace(
        '#include <begin_vertex>',
        `vec3 transformed = vec3( position );
        #ifdef USE_INSTANCING
          vec2 windAnchor = vec2( instanceMatrix[3][0], instanceMatrix[3][2] );
          float windHeight = instanceMatrix[3][1];
        #else
          vec2 windAnchor = vec2( 0.0 );
          float windHeight = 0.0;
        #endif
        float hangT = clamp( -position.y / uRefLength, 0.0, 1.0 );
        float windPhase = windAnchor.x * 1.91 + windAnchor.y * 2.73 + windHeight * 0.37;
        float gust = 0.72 + 0.28 * sin( uWindTime * 0.22 + windAnchor.x * 0.24 );
        float swayX = sin( uWindTime * 0.26 + windPhase ) * 0.009 * gust;
        float swayZ = cos( uWindTime * 0.22 + windPhase * 0.83 + 0.7 ) * 0.007 * gust;
        float bend = hangT * hangT;
        transformed.x += swayX * bend;
        transformed.z += swayZ * bend;`
      );

    if (!opts.isDepth) {
      shader.vertexShader = shader.vertexShader
        .replace(
          '#include <common>',
          `#include <common>
          attribute float aTrans;
          varying float vBotTrans;
          varying vec3 vBotWorldPos;
          varying vec3 vBotWorldNormal;`
        )
        .replace(
          '#include <project_vertex>',
          `#include <project_vertex>
          vBotTrans = aTrans;
          vec4 botWP = vec4( transformed, 1.0 );
          vec3 botWN = objectNormal;
          #ifdef USE_INSTANCING
            botWP = instanceMatrix * botWP;
            botWN = mat3( instanceMatrix ) * botWN;
          #endif
          botWP = modelMatrix * botWP;
          vBotWorldPos = botWP.xyz;
          vBotWorldNormal = normalize( mat3( modelMatrix ) * botWN );`
        );

      shader.uniforms.uTransStrength = { value: opts.transStrength ?? 0.24 };
      shader.fragmentShader = shader.fragmentShader
        .replace(
          '#include <common>',
          `#include <common>
          uniform vec3 uSunDir;
          uniform vec3 uSunColor;
          uniform float uMoonFactor;
          uniform vec3 uMoonDir;
          uniform float uTransStrength;
          varying float vBotTrans;
          varying vec3 vBotWorldPos;
          varying vec3 vBotWorldNormal;`
        )
        .replace(
          '#include <emissivemap_fragment>',
          `#include <emissivemap_fragment>
          {
            vec3 botL = normalize( mix( uSunDir, uMoonDir, uMoonFactor ) );
            vec3 botV = normalize( cameraPosition - vBotWorldPos );
            vec3 botN = normalize( vBotWorldNormal );
            float muBack = clamp( dot( botV, -botL ), 0.0, 1.0 );
            float forwardScatter = pow( muBack, 2.6 );
            float sideRim = pow( 1.0 - abs( dot( botN, botL ) ), 2.0 );
            float wrapLit = clamp( ( dot( botN, botL ) + 0.55 ) / 1.55, 0.0, 1.0 );
            float transThrough = max( 0.0, dot( botN, botL ) ) * 0.28;
            float sss = forwardScatter * 0.52 + sideRim * wrapLit * 0.3 + transThrough;

            vec3 sunChroma = normalize( uSunColor + vec3( 1e-4 ) ) * 1.732;
            vec3 dayTint = ${opts.isLeaf
              ? 'mix( diffuseColor.rgb * 1.45, vec3( 0.46, 0.68, 0.2 ), 0.35 )'
              : 'mix( diffuseColor.rgb * 1.4, vec3( 0.82, 0.56, 0.96 ), 0.34 )'};
            dayTint *= mix( vec3( 1.0 ), sunChroma, 0.4 );
            vec3 moonTint = ${opts.isLeaf
              ? 'mix( diffuseColor.rgb * 1.4, vec3( 0.5, 0.66, 0.72 ), 0.45 )'
              : 'mix( diffuseColor.rgb * 1.12, vec3( 0.5, 0.54, 0.92 ), 0.3 )'};
            vec3 transTint = mix( dayTint, moonTint, uMoonFactor );
            float nightScale = mix( 1.0, 0.78, uMoonFactor );
            totalEmissiveRadiance += transTint * ( sss * vBotTrans * uTransStrength * nightScale );
          }`
        );
    }
  };
  material.customProgramCacheKey = () => opts.cacheKey;
}

function makeBotanicalInstancedMesh(geometry, opts, count) {
  const material = new THREE.MeshStandardMaterial({
    name: `${opts.cacheKey}_Standard`,
    vertexColors: true,
    roughness: opts.roughness ?? 0.62,
    metalness: 0.0,
    side: THREE.DoubleSide,
    envMapIntensity: opts.envMapIntensity ?? 0.55,
  });
  applyBotanicalShaders(material, {
    ...opts,
    refLength: geometry.userData.refLength || opts.refLength,
    isDepth: false,
  });

  const customDepthMaterial = new THREE.MeshDepthMaterial({
    depthPacking: THREE.RGBADepthPacking,
    side: THREE.DoubleSide,
  });
  applyBotanicalShaders(customDepthMaterial, {
    windTimeUniform: opts.windTimeUniform,
    lighting: opts.lighting,
    refLength: geometry.userData.refLength || opts.refLength,
    cacheKey: `${opts.cacheKey}-winddepth`,
    isDepth: true,
  });

  const mesh = new THREE.InstancedMesh(geometry, material, count);
  mesh.name = opts.name || opts.cacheKey;
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  mesh.customDepthMaterial = customDepthMaterial;
  mesh.frustumCulled = false;
  return mesh;
}

// ---------------------------------------------------------------------------
// Organic mossy limestone boulder template (eroded icosahedron, strata UV)
// ---------------------------------------------------------------------------
function createBoulderTemplate(seed, detail = 2, cobble = false) {
  const rand = mulberry32(seed);
  const geo = new THREE.IcosahedronGeometry(1, detail);
  const pos = geo.attributes.position;
  const origKeys = new Array(pos.count);
  for (let i = 0; i < pos.count; i++) {
    origKeys[i] = `${pos.getX(i).toFixed(4)},${pos.getY(i).toFixed(4)},${pos.getZ(i).toFixed(4)}`;
  }
  const phaseA = rand() * 10, phaseB = rand() * 10;
  const squash = 0.94 + rand() * 0.14;
  for (let i = 0; i < pos.count; i++) {
    let x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
    const n =
      Math.sin(x * 2.7 + phaseA) * Math.cos(z * 2.3 + phaseB) * 0.16 +
      Math.sin(y * 4.1 - x * 3.2 + phaseB) * 0.09 +
      noise3(x * 1.9 + phaseA, y * 1.9, z * 1.9) * 0.12;
    const r = 1 + n;
    x *= r * squash;
    y *= r;
    z *= r * 0.92;
    if (y < -0.45) y = -0.45 + (y + 0.45) * 0.38;
    if (y > 0.62) y = 0.62 + (y - 0.62) * 0.55;
    pos.setXYZ(i, x, y, z);
  }
  geo.computeVertexNormals();
  const nor = geo.attributes.normal;
  const flatNor = new Float32Array(nor.array);

  // Weld normals by original sphere position (IcosahedronGeometry is non-indexed) -> smooth weathered stone
  const accum = new Map();
  for (let i = 0; i < pos.count; i++) {
    const key = origKeys[i];
    let a = accum.get(key);
    if (!a) {
      a = [0, 0, 0];
      accum.set(key, a);
    }
    a[0] += nor.getX(i);
    a[1] += nor.getY(i);
    a[2] += nor.getZ(i);
  }
  for (const a of accum.values()) {
    const len = Math.hypot(a[0], a[1], a[2]) || 1;
    a[0] /= len; a[1] /= len; a[2] /= len;
  }
  for (let i = 0; i < pos.count; i++) {
    const a = accum.get(origKeys[i]);
    nor.setXYZ(i, a[0], a[1], a[2]);
  }

  const uv = geo.attributes.uv;
  const col = new Float32Array(pos.count * 3);
  const rot = 0.48;
  const ca = Math.cos(rot), sa = Math.sin(rot);
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
    const nx = Math.abs(flatNor[i * 3]), ny = Math.abs(flatNor[i * 3 + 1]), nz = Math.abs(flatNor[i * 3 + 2]);
    let u, v;
    if (ny >= nx && ny >= nz) {
      u = (x * ca + z * sa) * 0.34;
      v = (z * ca - x * sa) * 0.34;
    } else if (nz >= nx) {
      u = (x * ca + y * sa) * 0.34;
      v = (y * ca - x * sa) * 0.30;
    } else {
      u = (z * ca + y * sa) * 0.34;
      v = (y * ca - z * sa) * 0.30;
    }
    uv.setXY(i, u, v);
    const ao = lerp(0.64, 1.03, smoothstep(-0.55, 0.65, y)) * (cobble ? 0.95 : 1.0);
    const warm = 0.97 + Math.sin(x * 3 + z * 2) * 0.03;
    col[i * 3] = ao * warm;
    col[i * 3 + 1] = ao;
    col[i * 3 + 2] = ao * 0.97;
  }
  geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
  return geo;
}

// ---------------------------------------------------------------------------
// Seamless garden bank heightfield shared by left, right and far shore patches
// ---------------------------------------------------------------------------
const BANK_PROFILE = [
  [-2.3, -1.48],
  [-1.1, -0.86],
  [0.0, -0.06],
  [0.45, 0.12],
  [1.5, 0.165],
  [2.6, 0.18],
  [4.5, 0.31],
  [8.0, 0.64],
  [14.0, 0.95],
];

function sampleBankProfile(d) {
  if (d <= BANK_PROFILE[0][0]) return BANK_PROFILE[0][1];
  for (let i = 0; i < BANK_PROFILE.length - 1; i++) {
    const [d0, y0] = BANK_PROFILE[i];
    const [d1, y1] = BANK_PROFILE[i + 1];
    if (d <= d1) return lerp(y0, y1, smoothstep(d0, d1, d));
  }
  return BANK_PROFILE[BANK_PROFILE.length - 1][1];
}

function leftShoreX(z) {
  return -6.28 + 0.32 * Math.sin(z * 0.37 + 0.6) + 0.17 * Math.sin(z * 0.91 + 1.7);
}

function rightShoreX(z) {
  return 6.28 + 0.31 * Math.sin(z * 0.41 + 2.1) + 0.18 * Math.sin(z * 0.87 + 0.4);
}

function farShoreZ(x) {
  return -8.78 + 0.46 * Math.sin(x * 0.28 + 0.4) + 0.24 * Math.sin(x * 0.73 + 2.2);
}

// Exact base coordinates from flora.js so every willow trunk is rooted in soil
const WILLOW_SEAT_TARGETS = [
  [-8.65, 1.55, 0.08, 1.45],
  [8.8, 1.15, 0.08, 1.45],
  [-7.9, -10.8, 0.30, 1.35],
  [8.05, -11.05, 0.30, 1.35],
  [-4.4, -14.1, 0.50, 1.6],
];

function gardenHeight(x, z) {
  const dLeft = leftShoreX(z) - x;
  const dRight = x - rightShoreX(z);
  const dFar = farShoreZ(x) - z;
  const dEff = Math.max(dLeft, dRight, dFar);
  let h = sampleBankProfile(dEff);

  const undul = fbm2(x * 0.36 + 11.3, z * 0.36 - 4.7, 3) * 0.14 + valueNoise2(x * 1.35, z * 1.35) * 0.028;
  h += undul * smoothstep(0.25, 1.8, dEff);

  // Gentle mossy garden path leading onto bridge landings on both banks
  const pathZ = Math.exp(-Math.pow((z - CENTER_Z) / 1.05, 2));
  const pathX = smoothstep(9.6, 7.3, Math.abs(x)) * smoothstep(6.2, 6.85, Math.abs(x));
  const pathMask = pathZ * pathX;
  const pathH = 0.235 + Math.max(0, Math.abs(x) - 6.85) * 0.028;
  h = lerp(h, pathH, pathMask * 0.9);

  for (const [tx, tz, targetH, radius] of WILLOW_SEAT_TARGETS) {
    const d2 = (x - tx) * (x - tx) + (z - tz) * (z - tz);
    const w = Math.exp(-d2 / (radius * radius)) * 0.88;
    h = lerp(h, targetH, w);
  }
  return h;
}

function buildBankGeometry(x0, x1, z0, z1, segX, segZ) {
  const nx = segX + 1, nz = segZ + 1;
  const pos = new Float32Array(nx * nz * 3);
  const uv = new Float32Array(nx * nz * 2);
  const col = new Float32Array(nx * nz * 3);
  const idx = new Uint32Array(segX * segZ * 6);

  for (let iz = 0; iz < nz; iz++) {
    const z = lerp(z0, z1, iz / segZ);
    for (let ix = 0; ix < nx; ix++) {
      const x = lerp(x0, x1, ix / segX);
      const i = iz * nx + ix;
      const y = gardenHeight(x, z);
      pos[i * 3] = x;
      pos[i * 3 + 1] = y;
      pos[i * 3 + 2] = z;
      uv[i * 2] = x * 0.46;
      uv[i * 2 + 1] = z * 0.46;

      const tone = 0.94 + valueNoise2(x * 0.8 + 3.1, z * 0.8) * 0.08;
      const damp = lerp(0.8, 1.0, smoothstep(0.02, 0.3, y));
      const pathZ = Math.exp(-Math.pow((z - CENTER_Z) / 0.95, 2));
      const pathX = smoothstep(9.5, 7.2, Math.abs(x)) * smoothstep(6.4, 6.9, Math.abs(x));
      const wear = pathZ * pathX * 0.45;
      col[i * 3] = tone * damp * (1 + wear * 0.14);
      col[i * 3 + 1] = tone * damp * (1 - wear * 0.04);
      col[i * 3 + 2] = tone * damp * (1 - wear * 0.08);
    }
  }

  let k = 0;
  for (let iz = 0; iz < segZ; iz++) {
    for (let ix = 0; ix < segX; ix++) {
      const a = iz * nx + ix;
      const b = a + 1;
      const c = a + nx;
      const d = c + 1;
      idx[k++] = a; idx[k++] = c; idx[k++] = b;
      idx[k++] = b; idx[k++] = c; idx[k++] = d;
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
  geo.setIndex(new THREE.BufferAttribute(idx, 1));
  geo.computeVertexNormals();
  return geo;
}

// ---------------------------------------------------------------------------
// Cut-limestone masonry helpers (0.24m x 0.48m courses aligned with texture grid)
// ---------------------------------------------------------------------------
function gridIntervals(minC, maxC, moduleSize, stagger) {
  const cuts = [minC];
  const kStart = Math.ceil((minC - stagger) / moduleSize - 1e-6);
  for (let k = kStart; k < kStart + 200; k++) {
    const v = k * moduleSize + stagger;
    if (v >= maxC - 1e-4) break;
    if (v > minC + 1e-4) cuts.push(v);
  }
  cuts.push(maxC);
  return cuts;
}

function makeStoneBlockGeometry(x0, x1, y0, y1, z0, z1, bevel = 0.012) {
  const cx = (x0 + x1) * 0.5, cy = (y0 + y1) * 0.5, cz = (z0 + z1) * 0.5;
  const wx = Math.max(0.01, x1 - x0), wy = Math.max(0.01, y1 - y0), wz = Math.max(0.01, z1 - z0);
  const frames = [
    { c: new THREE.Vector3(cx, y0, cz), s: new THREE.Vector3(1, 0, 0), u: new THREE.Vector3(0, 0, 1) },
    { c: new THREE.Vector3(cx, y1, cz), s: new THREE.Vector3(1, 0, 0), u: new THREE.Vector3(0, 0, 1) },
  ];
  return buildSweptGeometry(frames, wx, wz, Math.min(bevel, wx * 0.2, wz * 0.2, wy * 0.25), {
    nArc: 1,
    masonryUV: true,
  });
}

function addStoneAABB(dryBatch, wetBatch, x0, x1, y0, y1, z0, z1, rand, opts = {}) {
  const gap = opts.gap ?? 0.0075;
  const bevel = opts.bevel ?? 0.013;
  const cuts = [y0];
  for (const b of [-0.05, 0.28]) {
    if (b > y0 + 0.012 && b < y1 - 0.012) cuts.push(b);
  }
  cuts.push(y1);

  const tone = 0.92 + rand() * 0.14;
  const warm = (rand() - 0.5) * 0.05;
  const baseTint = [tone * (1 + warm), tone, tone * (1 - warm * 0.8)];

  for (let i = 0; i < cuts.length - 1; i++) {
    let ya = cuts[i], yb = cuts[i + 1];
    const isWetCutA = Math.abs(ya + 0.05) < 1e-5 || Math.abs(ya - 0.28) < 1e-5;
    const isWetCutB = Math.abs(yb + 0.05) < 1e-5 || Math.abs(yb - 0.28) < 1e-5;
    ya += Math.abs(ya - y0) < 1e-5 ? gap : isWetCutA ? 0.0004 : gap;
    yb -= Math.abs(yb - y1) < 1e-5 ? gap : isWetCutB ? 0.0004 : gap;
    if (yb - ya < 0.006) continue;

    const geo = makeStoneBlockGeometry(
      x0 + gap,
      x1 - gap,
      ya,
      yb,
      z0 + gap,
      z1 - gap,
      bevel
    );
    const midY = (ya + yb) * 0.5;
    if (midY > 0.28) {
      dryBatch.add(geo, null, baseTint);
    } else {
      const subMul = midY < -0.05 ? 0.68 : 1.0;
      wetBatch.add(geo, null, [baseTint[0] * subMul, baseTint[1] * subMul, baseTint[2] * subMul]);
    }
  }
}

function addStoneWallCourses(dryBatch, wetBatch, mortarBatch, x0, x1, z0, z1, y0, y1, rowH, wallT, rowOffset, rand) {
  const rows = Math.max(1, Math.round((y1 - y0) / rowH));
  const actualH = (y1 - y0) / rows;
  for (let r = 0; r < rows; r++) {
    const ya = y0 + r * actualH, yb = ya + actualH;
    const stagger = ((r + rowOffset) % 2) ? 0.24 : 0.0;

    // Front and back full-width walls
    const xCuts = gridIntervals(x0, x1, 0.48, stagger);
    for (let c = 0; c < xCuts.length - 1; c++) {
      if (xCuts[c + 1] - xCuts[c] < 0.06) continue;
      addStoneAABB(dryBatch, wetBatch, xCuts[c], xCuts[c + 1], ya, yb, z0, z0 + wallT, rand);
      addStoneAABB(dryBatch, wetBatch, xCuts[c], xCuts[c + 1], ya, yb, z1 - wallT, z1, rand);
    }

    // Inner-Z side walls between front/back corners
    const zCuts = gridIntervals(z0 + wallT, z1 - wallT, 0.48, stagger);
    for (let c = 0; c < zCuts.length - 1; c++) {
      if (zCuts[c + 1] - zCuts[c] < 0.06) continue;
      addStoneAABB(dryBatch, wetBatch, x0, x0 + wallT, ya, yb, zCuts[c], zCuts[c + 1], rand);
      addStoneAABB(dryBatch, wetBatch, x1 - wallT, x1, ya, yb, zCuts[c], zCuts[c + 1], rand);
    }
  }

  // Recessed dark lime-mortar core (prevents light leaks through real 15mm joints)
  const coreGeo = makeStoneBlockGeometry(x0 + 0.028, x1 - 0.028, y0 + 0.006, y1 - 0.008, z0 + 0.028, z1 - 0.028, 0.002);
  mortarBatch.add(coreGeo, null, [1, 1, 1]);
}

// ---------------------------------------------------------------------------
// Main contract entry
// ---------------------------------------------------------------------------
export function createBridgeAndBanks(textures, lighting) {
  const group = new THREE.Group();
  group.name = 'BridgeAndBanks';

  const rand = mulberry32(20270412);
  const rr = (a, b) => lerp(a, b, rand());
  const windTimeUniform = { value: 0 };

  // ---- Full PBR materials (every structural timber & stone uses StandardMaterial) ----
  const paintedTimberMat = new THREE.MeshStandardMaterial({
    name: 'AgedGivernySagePaintedTimber',
    map: textures.paintedTimber.map,
    normalMap: textures.paintedTimber.normalMap,
    roughnessMap: textures.paintedTimber.roughnessMap,
    normalScale: new THREE.Vector2(0.85, 0.85),
    roughness: 1.0,
    metalness: 0.0,
    vertexColors: true,
  });
  paintedTimberMat.color.setRGB(1.2, 1.24, 1.16);

  const deckWoodMat = new THREE.MeshStandardMaterial({
    name: 'WeatheredDeckWoodPBR',
    map: textures.deckWood.map,
    normalMap: textures.deckWood.normalMap,
    roughnessMap: textures.deckWood.roughnessMap,
    normalScale: new THREE.Vector2(1.05, 1.05),
    roughness: 1.0,
    metalness: 0.0,
    vertexColors: true,
  });
  deckWoodMat.color.setRGB(1.12, 1.1, 1.06);

  const ironMat = new THREE.MeshStandardMaterial({
    name: 'DarkWeatheredWroughtIron',
    color: new THREE.Color().setRGB(0.21, 0.21, 0.195),
    metalness: 0.85,
    roughness: 0.42,
    envMapIntensity: 1.7,
    vertexColors: true,
  });

  const dryStoneMat = new THREE.MeshStandardMaterial({
    name: 'MossyCutLimestoneDry',
    map: textures.mossyStone.map,
    normalMap: textures.mossyStone.normalMap,
    roughnessMap: textures.mossyStone.roughnessMap,
    normalScale: new THREE.Vector2(1.1, 1.1),
    roughness: 1.0,
    metalness: 0.0,
    vertexColors: true,
  });

  const wetStoneMat = new THREE.MeshStandardMaterial({
    name: 'DarkGlossyWaterlineStone_Y_-0.05_0.28',
    map: textures.mossyStone.map,
    normalMap: textures.mossyStone.normalMap,
    roughnessMap: textures.mossyStone.roughnessMap,
    normalScale: new THREE.Vector2(0.75, 0.75),
    color: new THREE.Color().setRGB(0.34, 0.37, 0.32),
    roughness: 0.22,
    metalness: 0.0,
    vertexColors: true,
  });

  const mortarMat = new THREE.MeshStandardMaterial({
    name: 'RecessedLimeMortar',
    map: textures.mossyStone.map,
    normalMap: textures.mossyStone.normalMap,
    roughnessMap: textures.mossyStone.roughnessMap,
    color: new THREE.Color().setRGB(0.36, 0.35, 0.31),
    roughness: 0.98,
    metalness: 0.0,
    vertexColors: true,
  });

  const vineBarkMat = new THREE.MeshStandardMaterial({
    name: 'GnarledWisteriaVineBark',
    map: textures.willowBark.map,
    normalMap: textures.willowBark.normalMap,
    roughnessMap: textures.willowBark.roughnessMap,
    normalScale: new THREE.Vector2(1.35, 1.35),
    roughness: 1.0,
    metalness: 0.0,
  });
  vineBarkMat.color.setRGB(0.66, 0.52, 0.4);

  const rockMat = applyWetnessShader(
    new THREE.MeshStandardMaterial({
      name: 'WetMossyLimestoneBoulders',
      map: textures.mossyStone.map,
      normalMap: textures.mossyStone.normalMap,
      roughnessMap: textures.mossyStone.roughnessMap,
      normalScale: new THREE.Vector2(1.15, 1.15),
      roughness: 1.0,
      metalness: 0.0,
      vertexColors: true,
    }),
    { wetStart: 0.04, wetEnd: 0.27, darken: 0.54, wetRough: 0.2 }
  );

  const bankMat = applyWetnessShader(
    new THREE.MeshStandardMaterial({
      name: 'MossyGardenBankSoil',
      map: textures.bankSoilMoss.map,
      normalMap: textures.bankSoilMoss.normalMap,
      roughnessMap: textures.bankSoilMoss.roughnessMap,
      normalScale: new THREE.Vector2(0.95, 0.95),
      roughness: 1.0,
      metalness: 0.0,
      vertexColors: true,
    }),
    { wetStart: 0.04, wetEnd: 0.24, darken: 0.58, wetRough: 0.24 }
  );

  const mossMat = new THREE.MeshStandardMaterial({
    name: 'VelvetMossCushions',
    map: textures.bankSoilMoss.map,
    normalMap: textures.bankSoilMoss.normalMap,
    roughnessMap: textures.bankSoilMoss.roughnessMap,
    roughness: 1.0,
    metalness: 0.0,
    vertexColors: true,
  });

  // Geometry batches (merged into a handful of draw calls)
  const timberBatch = new GeometryBatch();
  const deckBatch = new GeometryBatch();
  const ironBatch = new GeometryBatch();
  const dryStoneBatch = new GeometryBatch();
  const wetStoneBatch = new GeometryBatch();
  const mortarBatch = new GeometryBatch();
  const vineBatch = new GeometryBatch();
  const rockBatch = new GeometryBatch();
  const mossBatch = new GeometryBatch();

  // Hex bolt & washer templates (axis along local Y)
  const hexGeo = new THREE.CylinderGeometry(0.0082, 0.0088, 0.011, 6, 1);
  hexGeo.translate(0, 0.002, 0);
  const washerGeo = new THREE.CylinderGeometry(0.0122, 0.0122, 0.003, 10, 1);
  washerGeo.translate(0, -0.004, 0);

  // -------------------------------------------------------------------------
  // 1. Mossy Cut-Limestone Abutment Piers (Y = -0.84 .. +0.55, wet band -0.05..0.28)
  // -------------------------------------------------------------------------
  for (const sideSign of [-1, 1]) {
    // Inner stone face at |X|=5.78 rises straight out of pond water (unobstructed by reeds);
    // bridge arch stringers spring directly off stepped cut-stone corbel seats.
    const xMin = sideSign < 0 ? -7.34 : 5.55;
    const xMax = sideSign < 0 ? -5.55 : 7.34;
    const zMin = CENTER_Z - 1.58;
    const zMax = CENTER_Z + 1.66;

    // Wider submerged foundation plinth (Y = -0.84 .. -0.72)
    const fxCuts = gridIntervals(xMin - 0.09, xMax + 0.09, 0.48, 0);
    for (let i = 0; i < fxCuts.length - 1; i++) {
      addStoneAABB(dryStoneBatch, wetStoneBatch, fxCuts[i], fxCuts[i + 1], -0.84, -0.72, zMin - 0.08, zMax + 0.08, rand, {
        gap: 0.008,
      });
    }

    // Main coursed ashlar mass up to Y = 0.0 (mortar grid aligned at -0.72,-0.48,-0.24,0)
    addStoneWallCourses(dryStoneBatch, wetStoneBatch, mortarBatch, xMin, xMax, zMin, zMax, -0.72, 0.0, 0.24, 0.42, 0, rand);

    // Central arch-springing stepped corbel seats following stringer underside curve
    const corbelCols = [
      [5.55, 5.72, 0.302], // inner face rises past full 0.28 wet band to stringer seat
      [5.72, 5.92, 0.236],
      [5.92, 6.14, 0.154],
      [6.14, 6.38, 0.062],
    ];
    const cz0 = CENTER_Z - 1.2, cz1 = CENTER_Z + 1.2;
    for (const [ca, cb, topY] of corbelCols) {
      const xa = sideSign < 0 ? -cb : ca;
      const xb = sideSign < 0 ? -ca : cb;
      const zCuts = gridIntervals(cz0, cz1, 0.48, ca);
      for (let zc = 0; zc < zCuts.length - 1; zc++) {
        addStoneAABB(dryStoneBatch, wetStoneBatch, xa, xb, 0.0, topY, zCuts[zc], zCuts[zc + 1], rand, { gap: 0.007 });
      }
      const cGeo = makeStoneBlockGeometry(xa + 0.028, xb - 0.028, 0.006, topY - 0.008, cz0 + 0.028, cz1 - 0.028, 0.002);
      mortarBatch.add(cGeo, null, [1, 1, 1]);
    }

    // Outer landing bearing blocks (top Y = 0.224 just under end planks) + timber sills
    const la = sideSign < 0 ? -7.34 : 6.72;
    const lb = sideSign < 0 ? -6.72 : 7.34;
    const lzCuts = gridIntervals(cz0, cz1, 0.48, 0.24);
    for (let zc = 0; zc < lzCuts.length - 1; zc++) {
      addStoneAABB(dryStoneBatch, wetStoneBatch, la, lb, 0.0, 0.224, lzCuts[zc], lzCuts[zc + 1], rand, { gap: 0.007 });
    }
    for (const zOff of [-0.98, -0.34, 0.34, 0.98]) {
      const sx = sideSign * 6.78;
      const p0 = new THREE.Vector3(sx - 0.075, 0.208, CENTER_Z + zOff - 0.13);
      const p1 = new THREE.Vector3(sx - 0.075, 0.208, CENTER_Z + zOff + 0.13);
      addStraightTimber(timberBatch, p0, p1, 0.15, 0.04, 0.006, new THREE.Vector3(1, 0, 0), {
        colorFn: () => [0.78, 0.8, 0.76],
      });
    }

    // Flanking wing-wall cheek courses rising through full wet band (0..0.28) into dry mossy stone (+0.55)
    const strips = [
      [zMin, CENTER_Z - 1.2],
      [CENTER_Z + 1.2, zMax],
    ];
    for (const [sz0, sz1] of strips) {
      // Course 1: Y = 0.0 .. 0.24; Course 2: Y = 0.24 .. 0.48 (sliced at 0.28 for exact wet band)
      addStoneWallCourses(dryStoneBatch, wetStoneBatch, mortarBatch, xMin, xMax, sz0, sz1, 0.0, 0.48, 0.24, sz1 - sz0, 1, rand);

      // Chamfered coping capstones at exact top Y = +0.55 with 2.5cm drip overhang
      const capCuts = [xMin - 0.02];
      if (xMax - xMin > 0.8) {
        capCuts.push((xMin + xMax) * 0.5 - 0.22, (xMin + xMax) * 0.5 + 0.22);
      }
      capCuts.push(xMax + 0.02);
      for (let cc = 0; cc < capCuts.length - 1; cc++) {
        addStoneAABB(dryStoneBatch, wetStoneBatch, capCuts[cc], capCuts[cc + 1], 0.48, 0.55, sz0 - 0.028, sz1 + 0.028, rand, {
          bevel: 0.018,
          gap: 0.005,
        });
      }
    }

    // Heavy wrought-iron anchor plates tying stringer ends into inner stone faces
    const innerFaceX = sideSign * 5.551;
    for (const zOff of [-0.98, 0.98]) {
      addBoltedPlate(
        ironBatch,
        hexGeo,
        washerGeo,
        new THREE.Vector3(innerFaceX, 0.095, CENTER_Z + zOff),
        new THREE.Vector3(-sideSign, 0, 0),
        0.12,
        0.14,
        2,
        2,
        rand
      );
    }

    // Stepping stone garden path slabs leading away from bridge abutments on the banks
    for (let s = 0; s < 4; s++) {
      const cx = sideSign * (8.05 + s * 0.58) + rr(-0.06, 0.06);
      const cz = CENTER_Z + rr(-0.22, 0.22);
      const gy = gardenHeight(cx, cz);
      addStoneAABB(dryStoneBatch, wetStoneBatch, cx - 0.25, cx + 0.25, gy - 0.14, gy + 0.022, cz - 0.34, cz + 0.34, rand, {
        bevel: 0.022,
        gap: 0.004,
      });
    }
  }

  // -------------------------------------------------------------------------
  // 2. Curved Laminated Main Stringers (3 laminated layers each, 4 stringers)
  // -------------------------------------------------------------------------
  const STRINGER_Z_OFFS = [-0.98, -0.34, 0.34, 0.98];
  const lamH = 0.107, lamPitch = 0.1115;
  for (const zOff of STRINGER_Z_OFFS) {
    for (let k = -1; k <= 1; k++) {
      const yOff = -0.35 + k * lamPitch;
      const yFn = (x) => deckTopY(x) + yOff;
      const frames = archFrames(-6.92, 6.92, yFn, CENTER_Z + zOff, 84);
      const geo = buildSweptGeometry(frames, 0.205, lamH, 0.009, {
        nArc: 2,
        uvScaleV: 0.62,
        vOffset: k * 0.37 + zOff,
        colorFn: (v, s, t) => {
          // Lamination seam AO + underside damp/moss darkening + post bearing shadows
          let postD = 99;
          for (const px of POST_X) postD = Math.min(postD, Math.abs(v.x - px));
          const jointAO = 1 - 0.16 * Math.exp(-Math.pow(postD / 0.12, 2));
          const seamAO = lerp(0.84, 1.0, smoothstep(-lamH * 0.5, -lamH * 0.15, t));
          const damp = lerp(0.8, 1.0, smoothstep(-0.1, 0.7, v.y));
          return [jointAO * seamAO * damp * 0.96, jointAO * seamAO * damp * 1.02, jointAO * seamAO * damp * 0.95];
        },
      });
      timberBatch.add(geo);
    }
  }

  // -------------------------------------------------------------------------
  // 3. Transverse Underside Joists (29 arc-spaced timbers) & 40 Deck Planks
  // -------------------------------------------------------------------------
  const archSampler = archArcSampler(-6.8, 6.8, deckTopY);

  // Helper building a cross-bridge member perpendicular to arch tangent
  function addArchCrossMember(batch, x, yOffsetBelowDeck, widthAlongArch, heightRadial, zHalf, bevel, opts) {
    const slope = deckSlope(x);
    const T = new THREE.Vector3(1, slope, 0).normalize();
    const N = new THREE.Vector3(-slope, 1, 0).normalize();
    const cx = x, cy = deckTopY(x);
    const cOff = N.clone().multiplyScalar(yOffsetBelowDeck);
    const zJitter = opts.zJitter || 0;
    const halfLen = zHalf + (opts.lenJitter || 0);
    const cA = new THREE.Vector3(cx + cOff.x, cy + cOff.y, CENTER_Z + zJitter - halfLen);
    const cB = new THREE.Vector3(cx + cOff.x, cy + cOff.y, CENTER_Z + zJitter + halfLen);
    const frames = [
      { c: cA, s: T, u: N },
      { c: cB, s: T, u: N },
    ];
    const geo = buildSweptGeometry(frames, widthAlongArch, heightRadial, bevel, opts);
    batch.add(geo, null, opts.tint || null);
    return { cx, cy, T, N };
  }

  const joistXs = [];
  for (let j = 0; j < 29; j++) {
    const x = archSampler.xAtArc(((j + 0.5) / 29) * archSampler.total);
    joistXs.push(x);
    addArchCrossMember(timberBatch, x, -0.12, 0.088, 0.13, 1.14, 0.009, {
      nArc: 2,
      uvScaleV: 0.9,
      vOffset: j * 0.713,
      tint: [0.93 + (j % 3) * 0.03, 0.94, 0.9],
      colorFn: (v, s, t) => {
        const endAO = 1 - 0.14 * Math.exp(-Math.pow((Math.abs(v.z - CENTER_Z) - 0.98) / 0.14, 2));
        const bot = lerp(0.86, 1.0, smoothstep(-0.065, 0.02, t));
        return [endAO * bot, endAO * bot, endAO * bot * 0.97];
      },
    });
  }

  const nailTemplate = new THREE.LatheGeometry(
    [
      new THREE.Vector2(0.0, 0.0027),
      new THREE.Vector2(0.0042, 0.0024),
      new THREE.Vector2(0.0072, 0.0016),
      new THREE.Vector2(0.0087, 0.0005),
      new THREE.Vector2(0.0115, -0.0005),
    ],
    10
  );

  const totalArc = archSampler.total;
  const plankPitch = totalArc / 40;
  const plankWidth = plankPitch - PLANK_GAP; // exact 0.015m perpendicular board gap
  const plankRecords = [];

  for (let i = 0; i < 40; i++) {
    const sMid = (i + 0.5) * plankPitch;
    const xC = archSampler.xAtArc(sMid);
    const row = i % 8;
    // Avoid texture butt-seam lines inside each board: sample cleanly inside half-tile span
    const uSpan = 0.44;
    const seamB = ((-row * 0.6180339 * 0.5) % 0.5 + 0.5) % 0.5;
    const uStart = seamB + 0.25 - uSpan * 0.5 + rr(-0.012, 0.012);
    const warm = rr(0.9, 1.08);

    const topJitter = rr(-0.0012, 0.0012);
    const rec = addArchCrossMember(deckBatch, xC, -PLANK_THICK * 0.5 + topJitter, plankWidth, PLANK_THICK, 1.2, 0.0075, {
      nArc: 3,
      lenJitter: rr(-0.006, 0.006),
      zJitter: rr(-0.003, 0.003),
      deckUV: { row, uStart, uSpan },
      tint: [warm * 1.02, warm, warm * 0.95],
      colorFn: (v, s, t) => {
        // Subtle chamfer/edge contact shading; keep top foot-worn patina bright
        const edgeAO = t < -0.012 ? 0.9 : 1.0;
        const sideAO = Math.abs(s) > plankWidth * 0.44 ? 0.95 : 1.0;
        return [edgeAO * sideAO, edgeAO * sideAO, edgeAO * sideAO];
      },
    });
    // Micro yaw jitter for hand-laid authenticity (tiny, preserves >=0.014m gaps)
    plankRecords.push({ x: xC, ...rec, zC: CENTER_Z, topJitter });

    // Recessed dark iron nail heads along every stringer line (2 per stringer per plank)
    for (const zOff of STRINGER_Z_OFFS) {
      for (const ds of [-0.036, 0.036]) {
        const px = xC + rec.T.x * ds;
        const py = deckTopY(xC) + rec.T.y * ds - 0.0004;
        const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), rec.N);
        const m = new THREE.Matrix4().compose(
          new THREE.Vector3(px, py, CENTER_Z + zOff),
          q,
          new THREE.Vector3(1, 1, 1)
        );
        ironBatch.add(nailTemplate, m, [0.72, 0.72, 0.7]);
      }
    }
  }

  // -------------------------------------------------------------------------
  // 4. 8 Pairs of Chamfered Square Posts + Layered Japanese Stepped Caps
  // -------------------------------------------------------------------------
  const postRecords = [];
  for (let pi = 0; pi < POST_X.length; pi++) {
    const px = POST_X[pi];
    const dy = deckTopY(px);
    for (const sideSign of [-1, 1]) {
      const pz = CENTER_Z + sideSign * RAIL_Z_OFF;
      const yBottom = dy - 0.53;
      const yTop = dy + 1.075;
      const frames = straightFrames(
        new THREE.Vector3(px, yBottom, pz),
        new THREE.Vector3(px, yTop, pz),
        new THREE.Vector3(0, 0, 1),
        6
      );
      const postGeo = buildSweptGeometry(frames, 0.15, 0.15, 0.012, {
        nArc: 3,
        uvScaleV: 0.78,
        vOffset: pi * 0.91 + sideSign * 0.23,
        colorFn: (v, s, t, d) => {
          // Baked contact AO: post base in damp shadow, deck intersection & rail mortises
          const baseAO = lerp(0.68, 1.0, smoothstep(yBottom, yBottom + 0.32, v.y));
          const deckAO = 1 - 0.22 * Math.exp(-Math.pow((v.y - dy) / 0.11, 2));
          let railAO = 0;
          for (const ro of [0.92, 0.56, 0.16]) {
            railAO = Math.max(railAO, 0.2 * Math.exp(-Math.pow((v.y - (dy + ro)) / 0.08, 2)));
          }
          const capAO = lerp(0.86, 1.0, smoothstep(0.0, 0.12, yTop - v.y));
          const mul = baseAO * deckAO * (1 - railAO) * capAO;
          return [mul, mul * 1.01, mul * 0.97];
        },
      });
      timberBatch.add(postGeo);

      // Japanese layered stepped caps: 3 square collar tiers + hipped pyramid cap + finial button
      const addCapBlock = (w, h, cy, bev) => {
        const f = straightFrames(
          new THREE.Vector3(px, cy - h * 0.5, pz),
          new THREE.Vector3(px, cy + h * 0.5, pz),
          new THREE.Vector3(0, 0, 1),
          1
        );
        timberBatch.add(
          buildSweptGeometry(f, w, w, bev, {
            nArc: 2,
            uvScaleV: 1.2,
            vOffset: w * 7,
            colorFn: () => [0.97, 0.99, 0.96],
          })
        );
      };
      addCapBlock(0.252, 0.042, yTop + 0.016, 0.008);
      addCapBlock(0.21, 0.036, yTop + 0.055, 0.007);

      // Tapered hipped cap (0.20 -> 0.08 over 0.072m)
      const hipBaseY = yTop + 0.073;
      const hipTopY = hipBaseY + 0.072;
      const ratio = 0.08 / 0.2;
      const hipFrames = [
        { c: new THREE.Vector3(px, hipBaseY, pz), s: new THREE.Vector3(1, 0, 0), u: new THREE.Vector3(0, 0, 1), sw: 1, sh: 1 },
        { c: new THREE.Vector3(px, hipTopY, pz), s: new THREE.Vector3(1, 0, 0), u: new THREE.Vector3(0, 0, 1), sw: ratio, sh: ratio },
      ];
      timberBatch.add(
        buildSweptGeometry(hipFrames, 0.2, 0.2, 0.008, {
          nArc: 1,
          uvScaleV: 2.0,
          colorFn: (v, s, t) => (t < 0 ? [0.88, 0.9, 0.86] : [1, 1, 1]),
        })
      );
      addCapBlock(0.068, 0.024, hipTopY + 0.011, 0.006);

      postRecords.push({ x: px, z: pz, sideSign, dy, yTop });

      // ---- Wrought-iron bolt plates & hex bolts at structural joints ----
      const outerFaceZ = pz + sideSign * 0.078;
      const innerFaceZ = pz - sideSign * 0.078;
      const nOut = new THREE.Vector3(0, 0, sideSign);
      const nIn = new THREE.Vector3(0, 0, -sideSign);

      // Main stringer-to-post slender forged strap
      addBoltedPlate(ironBatch, hexGeo, washerGeo, new THREE.Vector3(px, dy - 0.33, outerFaceZ), nOut, 0.072, 0.3, 2, 3, rand);
      addBoltedPlate(ironBatch, hexGeo, washerGeo, new THREE.Vector3(px, dy - 0.33, innerFaceZ), nIn, 0.068, 0.28, 2, 2, rand);

      // Delicate rail tenon straps with visible hex bolt pairs
      addBoltedPlate(ironBatch, hexGeo, washerGeo, new THREE.Vector3(px, dy + 0.92, outerFaceZ), nOut, 0.105, 0.068, 2, 1, rand);
      addBoltedPlate(ironBatch, hexGeo, washerGeo, new THREE.Vector3(px, dy + 0.56, outerFaceZ), nOut, 0.095, 0.06, 2, 1, rand);
      addBoltedPlate(ironBatch, hexGeo, washerGeo, new THREE.Vector3(px, dy + 0.16, outerFaceZ), nOut, 0.085, 0.054, 2, 1, rand);
      addBoltedPlate(ironBatch, hexGeo, washerGeo, new THREE.Vector3(px, dy + 0.92, innerFaceZ), nIn, 0.095, 0.064, 2, 1, rand);
    }
  }

  // -------------------------------------------------------------------------
  // 5. Mortised Curved Rails (top, middle, bottom), Balusters & Diagonal Braces
  // -------------------------------------------------------------------------
  const RAIL_SPECS = [
    { off: 0.92, w: 0.135, h: 0.105, bevel: 0.015 },
    { off: 0.56, w: 0.09, h: 0.082, bevel: 0.01 },
    { off: 0.16, w: 0.092, h: 0.085, bevel: 0.01 },
  ];

  const balusterRecords = [];
  for (const sideSign of [-1, 1]) {
    const rz = CENTER_Z + sideSign * RAIL_Z_OFF;
    RAIL_SPECS.forEach((spec, ri) => {
      const yFn = (x) => deckTopY(x) + spec.off;
      const frames = archFrames(-6.54, 6.54, yFn, rz, 72);
      const geo = buildSweptGeometry(frames, spec.w, spec.h, spec.bevel, {
        nArc: 3,
        uvScaleV: 0.68,
        vOffset: ri * 0.41 + sideSign * 0.19,
        colorFn: (v, s, t) => {
          let postD = 99;
          for (const px of POST_X) postD = Math.min(postD, Math.abs(v.x - px));
          const mortiseAO = 1 - 0.22 * Math.exp(-Math.pow(postD / 0.11, 2));
          const underAO = lerp(0.84, 1.0, smoothstep(-spec.h * 0.5, spec.h * 0.2, t));
          return [mortiseAO * underAO, mortiseAO * underAO, mortiseAO * underAO * 0.98];
        },
      });
      timberBatch.add(geo);
    });

    // Two tiers of vertical balusters between bottom-middle and middle-top rails
    const balusterTiers = [
      { y0: 0.195, y1: 0.527, w: 0.036, h: 0.042 },
      { y0: 0.593, y1: 0.875, w: 0.036, h: 0.042 },
    ];
    for (let tier = 0; tier < balusterTiers.length; tier++) {
      const bt = balusterTiers[tier];
      const spacing = 0.218;
      for (let x = -6.32; x <= 6.32; x += spacing) {
        // Leave crisp mortise clearance around posts
        let nearPost = false;
        for (const px of POST_X) {
          if (Math.abs(x - px) < 0.118) nearPost = true;
        }
        if (nearPost) continue;
        const bx = x + rr(-0.005, 0.005);
        const dy = deckTopY(bx);
        const p0 = new THREE.Vector3(bx, dy + bt.y0, rz);
        const p1 = new THREE.Vector3(bx, dy + bt.y1, rz);
        const hLen = bt.y1 - bt.y0;
        addStraightTimber(timberBatch, p0, p1, bt.w, bt.h, 0.0045, new THREE.Vector3(0, 0, 1), {
          steps: 1,
          nArc: 1,
          uvScaleV: 1.6,
          vOffset: bx * 1.37 + tier * 0.6,
          tint: [rr(0.93, 1.04), rr(0.94, 1.03), rr(0.92, 1.02)],
          colorFn: (v, s, t, d) => {
            const endD = Math.min(d, hLen - d);
            const mortise = lerp(0.7, 1.0, smoothstep(0.0, 0.042, endD));
            return [mortise, mortise, mortise * 0.98];
          },
        });
        balusterRecords.push({ x: bx, z: rz, dy, y0: bt.y0, y1: bt.y1, sideSign });
      }
    }

    // Diagonal knee braces along inner faces of posts (offset inward from baluster plane)
    const braceZ = CENTER_Z + sideSign * (RAIL_Z_OFF - 0.108);
    for (const px of POST_X) {
      for (const dir of [-1, 1]) {
        const xEnd = px + dir * 0.43;
        if (Math.abs(xEnd) > 6.38) continue;
        const p0 = new THREE.Vector3(px + dir * 0.076, deckTopY(px) + 0.45, braceZ);
        const p1 = new THREE.Vector3(xEnd, deckTopY(xEnd) + 0.87, braceZ);
        addStraightTimber(timberBatch, p0, p1, 0.056, 0.066, 0.007, new THREE.Vector3(0, 0, 1), {
          steps: 1,
          uvScaleV: 1.3,
          colorFn: (v, s, t, d) => {
            const endAO = 0.88 + 0.12 * smoothstep(0, 0.05, Math.min(d, Math.hypot(p1.x - p0.x, p1.y - p0.y) - d));
            return [endAO, endAO, endAO];
          },
        });

        // Under-deck longitudinal knee braces (visible in water reflections & close-ups)
        const bp0 = new THREE.Vector3(px + dir * 0.08, dyBasePost(px) + 0.02, CENTER_Z + sideSign * 0.98);
        const bp1 = new THREE.Vector3(px + dir * 0.48, deckTopY(px + dir * 0.48) - 0.14, CENTER_Z + sideSign * 0.98);
        addStraightTimber(timberBatch, bp0, bp1, 0.062, 0.07, 0.007, new THREE.Vector3(0, 0, 1), {
          steps: 1,
          uvScaleV: 1.3,
          colorFn: () => [0.84, 0.86, 0.82],
        });
      }
    }
  }

  function dyBasePost(px) {
    return deckTopY(px) - 0.48;
  }

  // -------------------------------------------------------------------------
  // 6. Curved Overhead Barrel-Vaulted Wisteria Pergola & Japanese Carpentry
  // -------------------------------------------------------------------------
  const ARBOR_X = [-6.2, -3.72, -1.24, 1.24, 3.72, 6.2];
  const ARBOR_Z_OFF = 1.26;
  const PURLIN_Z_OFFS = [-1.24, -0.41, 0.41, 1.24];
  const rafterY = (x, zOff) => pergolaCrossY(x, zOff) + 0.042;

  // Transverse tie beams under each stanchion pair + chamfered arbor stanchions
  for (const ax of ARBOR_X) {
    const dy = deckTopY(ax);
    addArchCrossMember(timberBatch, ax, -0.27, 0.13, 0.14, 1.34, 0.01, {
      nArc: 2,
      uvScaleV: 0.9,
      colorFn: (v, s, t) => (t < -0.03 ? [0.82, 0.85, 0.8] : [0.96, 0.98, 0.95]),
    });

    for (const sideSign of [-1, 1]) {
      const sz = CENTER_Z + sideSign * ARBOR_Z_OFF;
      const yBot = dy - 0.34;
      const purlinTopY = pergolaCrossY(ax, sideSign * ARBOR_Z_OFF);
      const yTop = purlinTopY - 0.13;
      const frames = straightFrames(
        new THREE.Vector3(ax, yBot, sz),
        new THREE.Vector3(ax, yTop, sz),
        new THREE.Vector3(0, 0, 1),
        5
      );
      timberBatch.add(
        buildSweptGeometry(frames, 0.116, 0.116, 0.01, {
          nArc: 2,
          uvScaleV: 0.8,
          vOffset: ax * 0.53,
          colorFn: (v) => {
            const topAO = 1 - 0.2 * Math.exp(-Math.pow((v.y - yTop) / 0.1, 2));
            const botAO = lerp(0.78, 1.0, smoothstep(yBot, yBot + 0.28, v.y));
            const railPassAO = 1 - 0.12 * Math.exp(-Math.pow((v.y - (dy + 0.92)) / 0.09, 2));
            const m = topAO * botAO * railPassAO;
            return [m, m * 1.01, m * 0.98];
          },
        })
      );

      // Top arbor iron strap plate & bolts
      addBoltedPlate(
        ironBatch,
        hexGeo,
        washerGeo,
        new THREE.Vector3(ax, yTop - 0.09, sz + sideSign * 0.062),
        new THREE.Vector3(0, 0, sideSign),
        0.11,
        0.17,
        2,
        2,
        rand
      );

      // Pergola diagonal knee braces along X and inward along Z
      for (const dir of [-1, 1]) {
        const p0 = new THREE.Vector3(ax + dir * 0.06, yTop - 0.56, sz);
        const xEnd = clamp(ax + dir * 0.5, -6.4, 6.4);
        const p1 = new THREE.Vector3(xEnd, pergolaCrossY(xEnd, sideSign * ARBOR_Z_OFF) - 0.13, sz);
        addStraightTimber(timberBatch, p0, p1, 0.056, 0.066, 0.006, new THREE.Vector3(0, 0, 1), {
          uvScaleV: 1.4,
          colorFn: () => [0.92, 0.94, 0.9],
        });
      }
      const kp0 = new THREE.Vector3(ax, yTop - 0.5, sz - sideSign * 0.06);
      const zInOff = sideSign * (ARBOR_Z_OFF - 0.52);
      const kp1 = new THREE.Vector3(ax, pergolaCrossY(ax, zInOff) - 0.13, CENTER_Z + zInOff);
      addStraightTimber(timberBatch, kp0, kp1, 0.054, 0.064, 0.006, new THREE.Vector3(1, 0, 0), {
        uvScaleV: 1.4,
        colorFn: () => [0.92, 0.94, 0.9],
      });
    }
  }

  // 4 curved longitudinal purlins
  for (let pi = 0; pi < PURLIN_Z_OFFS.length; pi++) {
    const zOff = PURLIN_Z_OFFS[pi];
    const yFn = (x) => pergolaCrossY(x, zOff) - 0.065;
    const frames = archFrames(-6.44, 6.44, yFn, CENTER_Z + zOff, 72);
    timberBatch.add(
      buildSweptGeometry(frames, 0.1, 0.13, 0.01, {
        nArc: 2,
        uvScaleV: 0.7,
        vOffset: pi * 0.83,
        colorFn: (v, s, t) => (t < 0 ? [0.87, 0.9, 0.85] : [1, 1, 1]),
      })
    );
  }

  // 33 curved cross rafters forming a barrel-vaulted wooden trellis across the span
  function rafterFrames(x, z0, z1, steps) {
    const frames = [];
    for (let i = 0; i <= steps; i++) {
      const zWorld = lerp(z0, z1, i / steps);
      const zOff = zWorld - CENTER_Z;
      const eps = 0.01;
      const dz = (pergolaCrossY(x, zOff + eps) - pergolaCrossY(x, zOff - eps)) / (2 * eps);
      const tangent = new THREE.Vector3(0, dz, 1).normalize();
      const side = new THREE.Vector3(1, 0, 0);
      const up = new THREE.Vector3().crossVectors(tangent, side).normalize();
      frames.push({ c: new THREE.Vector3(x, rafterY(x, zOff), zWorld), s: side, u: up });
    }
    return frames;
  }

  for (let r = 0; r < 33; r++) {
    const x = lerp(-6.38, 6.38, r / 32);
    const geo = buildSweptGeometry(rafterFrames(x, CENTER_Z - 1.68, CENTER_Z + 1.68, 16), 0.056, 0.084, 0.007, {
      nArc: 2,
      uvScaleV: 1.0,
      vOffset: r * 0.47,
      colorFn: (v, s, t) => (t < 0 ? [0.85, 0.88, 0.83] : [1, 1, 1]),
    });
    timberBatch.add(geo);
  }

  // Slender diagonal lath battens over the rafters for vines to weave through
  for (let d = 0; d < 14; d++) {
    const xStart = lerp(-6.2, 5.2, d / 13) + rr(-0.1, 0.1);
    const pts = [];
    for (let s = 0; s <= 8; s++) {
      const t = s / 8;
      const x = xStart + t * 1.15;
      const zOff = lerp(-1.5, 1.5, d % 2 === 0 ? t : 1 - t) * (d % 3 === 0 ? 1 : 0.75);
      pts.push(new THREE.Vector3(x, rafterY(x, zOff) + 0.052, CENTER_Z + zOff));
    }
    for (let s = 0; s < pts.length - 1; s++) {
      addStraightTimber(timberBatch, pts[s], pts[s + 1], 0.024, 0.028, 0.003, new THREE.Vector3(0, 1, 0), {
        nArc: 1,
        uvScaleV: 1.8,
        colorFn: () => [0.88, 0.9, 0.86],
      });
    }
  }

  // -------------------------------------------------------------------------
  // 7. Gnarled Multi-Strand Twisted Wisteria Vine Trunks & Weaving Lianas
  // -------------------------------------------------------------------------
  const flowerAnchors = [];
  const leafAnchors = [];

  function addVineCurve(points, segments, radialSegs, rStart, rEnd, opts = {}) {
    const curve = new THREE.CatmullRomCurve3(points, false, 'centripetal', 0.5);
    const rPow = opts.rPow ?? 0.85;
    const phase = opts.phase || 0;
    const radiusFn = (t) => lerp(rStart, rEnd, Math.pow(t, rPow)) * (1 + 0.1 * Math.sin(t * 23 + phase));
    const uRepeat = clamp(Math.round(((Math.PI * 2 * rStart) / 0.32) * 2) / 2, 0.35, 1.2);
    const geo = buildGnarledTubeGeometry(curve, segments, radialSegs, radiusFn, {
      fluteAmp: opts.fluteAmp ?? 0.16,
      uRepeat,
      vScale: 1.65,
      twist: opts.twist ?? 14,
    });
    vineBatch.add(geo);
    return { curve, radiusFn };
  }

  // Vine-wrapped stanchions (4 outer corners + mid columns) & corner handrail posts
  const wrapTargets = [
    { x: -6.2, zOff: ARBOR_Z_OFF, rPost: 0.058, pergola: true },
    { x: 6.2, zOff: ARBOR_Z_OFF, rPost: 0.058, pergola: true },
    { x: -6.2, zOff: -ARBOR_Z_OFF, rPost: 0.058, pergola: true },
    { x: 6.2, zOff: -ARBOR_Z_OFF, rPost: 0.058, pergola: true },
    { x: -3.72, zOff: ARBOR_Z_OFF, rPost: 0.058, pergola: true },
    { x: 3.72, zOff: -ARBOR_Z_OFF, rPost: 0.058, pergola: true },
    { x: -6.45, zOff: RAIL_Z_OFF, rPost: 0.075, pergola: false },
    { x: 6.45, zOff: -RAIL_Z_OFF, rPost: 0.075, pergola: false },
  ];

  wrapTargets.forEach((wt, wi) => {
    const pz = CENTER_Z + wt.zOff;
    const yBase = wt.pergola ? deckTopY(wt.x) - 0.36 : deckTopY(wt.x) - 0.1;
    const yTop = wt.pergola
      ? pergolaCrossY(wt.x, wt.zOff) + 0.12
      : pergolaCrossY(wt.x, wt.zOff) - 0.06;
    const height = yTop - yBase;

    for (let strand = 0; strand < 3; strand++) {
      const phase = (strand / 3) * Math.PI * 2 + wi * 0.73;
      const turns = rr(2.8, 4.1) * (strand % 2 === 0 ? 1 : -1);
      const pts = [];
      const N_CTRL = 26;
      for (let i = 0; i <= N_CTRL; i++) {
        const t = i / N_CTRL;
        const rLocal = lerp(0.036, 0.015, t);
        const helixR = wt.rPost + rLocal * 0.68 + 0.006 * Math.sin(t * 29 + strand);
        const a = phase + t * turns * Math.PI * 2 + Math.sin(t * 9 + strand) * 0.18;
        const flare = t < 0.12 ? (1 - t / 0.12) * 0.075 : 0;
        const y = yBase + t * height + Math.sin(t * 17 + phase) * 0.015;
        pts.push(
          new THREE.Vector3(
            wt.x + Math.cos(a) * (helixR + flare),
            y,
            pz + Math.sin(a) * (helixR + flare)
          )
        );
      }
      addVineCurve(pts, 96, 9, rr(0.034, 0.044), 0.011, { twist: 20, phase });
    }

    // Compact gnarled buttress collars hugging the post/tie-beam junction (never splaying into air)
    for (let root = 0; root < 2; root++) {
      const a = wi * 0.9 + root * Math.PI;
      const pts = [
        new THREE.Vector3(wt.x + Math.cos(a) * 0.15, yBase + 0.03, pz + Math.sin(a) * 0.15),
        new THREE.Vector3(wt.x + Math.cos(a) * 0.12, yBase + 0.1, pz + Math.sin(a) * 0.12),
        new THREE.Vector3(wt.x + Math.cos(a + 0.8) * 0.085, yBase + 0.24, pz + Math.sin(a + 0.8) * 0.085),
        new THREE.Vector3(wt.x + Math.cos(a + 1.6) * 0.082, yBase + 0.46, pz + Math.sin(a + 1.6) * 0.082),
      ];
      addVineCurve(pts, 24, 8, 0.026, 0.013, { twist: 6 });
    }
  });

  // 12 long meandering liana stems weaving over & under the arched timber trellis
  for (let li = 0; li < 12; li++) {
    const baseZ = lerp(-1.36, 1.36, li / 11) + rr(-0.08, 0.08);
    const phase = li * 1.93 + rr(0, 1);
    const pts = [];
    const N = 56;
    for (let i = 0; i <= N; i++) {
      const t = i / N;
      const x = lerp(-6.38, 6.38, t);
      const zOff = clamp(baseZ + Math.sin(x * 0.78 + phase) * 0.24 + Math.sin(x * 1.93 - phase) * 0.1, -1.62, 1.62);
      const y = pergolaCrossY(x, zOff) + 0.055 + Math.sin(x * 1.42 + phase) * 0.115 + Math.sin(x * 3.7 + phase) * 0.018;
      pts.push(new THREE.Vector3(x, y, CENTER_Z + zOff));
    }
    addVineCurve(pts, 150, 8, rr(0.03, 0.042), rr(0.018, 0.028), { twist: 18, phase });
  }

  // 18 fine secondary twining dark-wood vine tendrils (real TubeGeometry, radius 0.008..0.018m)
  // Coiling snugly around sage-green handrails, vertical balusters and pergola crossbars,
  // finishing in delicate free corkscrew curls that lift clear of the timber.
  const tendrilBatch = new GeometryBatch();
  const tendrilLeafAnchors = []; // leaf sprout anchors along secondary tendrils (populates ~64 leaf instances)
  const tendrilRand = mulberry32(5190731);
  const trr = (a, b) => lerp(a, b, tendrilRand());
  const TUBE_R_MIN = 0.008, TUBE_R_MAX = 0.018;

  function addTaperedTendrilTube(points, rStart, rEnd, tubularSegs = 128, radialSegs = 7) {
    const curve = new THREE.CatmullRomCurve3(points, false, 'centripetal', 0.5);
    curve.arcLengthDivisions = 400;
    const totalLen = curve.getLength();
    const baseR = clamp(rStart, TUBE_R_MIN, TUBE_R_MAX);
    const geo = new THREE.TubeGeometry(curve, tubularSegs, baseR, radialSegs, false);
    const pos = geo.attributes.position;
    const uv = geo.attributes.uv;
    const ringStride = radialSegs + 1;
    const c = new THREE.Vector3();
    for (let i = 0; i <= tubularSegs; i++) {
      const t = i / tubularSegs;
      curve.getPointAt(t, c);
      const rTarget = clamp(
        lerp(baseR, rEnd, Math.pow(t, 0.78)) * (1 + 0.05 * Math.sin(t * 31.0 + rStart * 120)),
        TUBE_R_MIN,
        TUBE_R_MAX
      );
      const k = rTarget / baseR;
      for (let j = 0; j <= radialSegs; j++) {
        const vi = i * ringStride + j;
        const vx = pos.getX(vi), vy = pos.getY(vi), vz = pos.getZ(vi);
        const phi = (j / radialSegs) * Math.PI * 2;
        const lump = 1 + 0.14 * Math.sin(phi * 3 + t * 37) + 0.08 * Math.sin(phi * 5 - t * 59 + baseR * 900);
        const kk = k * lump;
        pos.setXYZ(vi, c.x + (vx - c.x) * kk, c.y + (vy - c.y) * kk, c.z + (vz - c.z) * kk);
        uv.setXY(vi, (j / radialSegs) * 0.32, t * totalLen * 2.4);
      }
    }
    pos.needsUpdate = true;
    uv.needsUpdate = true;
    geo.computeVertexNormals();
    tendrilBatch.add(geo);
    // Rounded organic bud caps over TubeGeometry open ends (no hollow cut-pipe mouths in macro close-ups)
    const capTemplate = new THREE.IcosahedronGeometry(1, 1);
    const pStart = curve.getPointAt(0), pEnd = curve.getPointAt(1);
    const sM = new THREE.Matrix4().compose(pStart, new THREE.Quaternion(), new THREE.Vector3(rStart, rStart * 0.95, rStart));
    const eM = new THREE.Matrix4().compose(pEnd, new THREE.Quaternion(), new THREE.Vector3(rEnd * 1.05, rEnd * 1.05, rEnd * 1.05));
    tendrilBatch.add(capTemplate, sM);
    tendrilBatch.add(capTemplate, eM);
  }

  // Concentrated organic helix wraps (pitch comparable to rail width) peeling tangentially into a tight crozier
  function buildTwiningTendrilPoints(opts) {
    const { count = 108, turns = 4.2, phase = 0, dir = 1, seedPhase = trr(0, 6.28) } = opts;
    const coilT = 0.86;
    const curlTurns = opts.curlTurns ?? 1.15;
    const spanLen = opts.axisPoint(1).distanceTo(opts.axisPoint(0));
    const pts = [];
    for (let i = 0; i <= count; i++) {
      const t = i / count;
      const u = clamp((t - coilT) / (1 - coilT), 0, 1);
      // Axis advance continues smoothly (slightly slower in tail so tip never runs long along the timber)
      const s = t <= coilT ? t / coilT : 1 + (opts.tailAxis ?? 0.28) * u;
      const sc = clamp(s, 0, 1);
      const a = t <= coilT
        ? phase + dir * (t / coilT) * turns * Math.PI * 2
        : phase + dir * turns * Math.PI * 2 + dir * u * curlTurns * Math.PI * 2;
      const env = lerp(1, 0.32, smoothstep(0, 0.5, u)) * (1 + 0.07 * Math.sin(t * 21.0 + seedPhase) * (1 - u));
      // Peel the curl center away from the timber along its terminal radial direction + optional lift/drop
      const peelAmt = (opts.peelDist ?? 0.055) * smoothstep(0, 0.7, u);
      const center = opts.axisPoint(sc);
      const fr = opts.axisFrame(sc);
      center
        .addScaledVector(fr.axisDir, spanLen * (s - sc))
        .addScaledVector(fr.v1, Math.cos(aEndAngle(phase, turns, dir)) * peelAmt + (opts.peel1 ?? 0) * smoothstep(0, 1, u))
        .addScaledVector(fr.v2, Math.sin(aEndAngle(phase, turns, dir)) * peelAmt + (opts.peel2 ?? 0) * smoothstep(0, 1, u) - (opts.drop ?? 0) * u * u);
      center.addScaledVector(fr.v1, Math.cos(a) * opts.r1(sc) * env);
      center.addScaledVector(fr.v2, Math.sin(a) * opts.r2(sc) * env);
      pts.push(center);
    }
    return pts;
  }

  // Long free botanical corkscrew whip extending into open air with tightening pigtail spiral
  function appendFreeCorkscrewWhip(pts, startPos, tangentDir, sideOutSign, turnsWhip = 2.4, lenWhip = 0.3) {
    const T = tangentDir.clone().normalize();
    const refUp = new THREE.Vector3(0, 1, 0);
    const N1 = new THREE.Vector3().crossVectors(T, refUp);
    if (N1.lengthSq() < 1e-4) N1.set(1, 0, 0);
    N1.normalize();
    const N2 = new THREE.Vector3().crossVectors(T, N1).normalize();
    const baseAngle = Math.atan2(0, 1);
    const steps = 40;
    const p0 = startPos.clone();
    for (let i = 1; i <= steps; i++) {
      const u = i / steps;
      // Advance forward along T initially then drift gently downward/outward into a hanging pigtail
      const axial = lenWhip * (1 - Math.pow(1 - u, 1.45)) * 0.85;
      const drop = lenWhip * 0.42 * u * u;
      const c = p0.clone().addScaledVector(T, axial).addScaledVector(refUp, -drop);
      // Tightening helix radius growing from stem radius into ~2.8cm curl then shrinking to fine tip
      const rEnv = 0.028 * smoothstep(0, 0.28, u) * (1 - 0.58 * smoothstep(0.3, 1.0, u));
      const a = baseAngle + u * turnsWhip * Math.PI * 2 * (sideOutSign >= 0 ? 1 : -1);
      c.addScaledVector(N1, Math.cos(a) * rEnv).addScaledVector(N2, Math.sin(a) * rEnv);
      pts.push(c);
    }
  }

  function aEndAngle(phase, turns, dir) {
    return phase + dir * turns * Math.PI * 2;
  }

  const RAIL_BY_OFF = { top: RAIL_SPECS[0], mid: RAIL_SPECS[1], low: RAIL_SPECS[2] };
  const railTendrilSpecs = [
    { side: 1, midX: -3.685, off: 'top', turns: 2.7, half: 0.44 },
    { side: 1, midX: 0.0, off: 'top', turns: 3.1, half: 0.46 },
    { side: 1, midX: 1.842, off: 'top', turns: 2.5, half: 0.42 },
    { side: -1, midX: -1.842, off: 'mid', turns: 2.8, half: 0.44 },
    { side: -1, midX: 1.842, off: 'top', turns: 3.0, half: 0.45 },
    { side: -1, midX: 3.685, off: 'mid', turns: 2.5, half: 0.42 },
  ];
  railTendrilSpecs.forEach((sp, idx) => {
    const spec = RAIL_BY_OFF[sp.off];
    const rz = CENTER_Z + sp.side * RAIL_Z_OFF;
    const xA = sp.midX - sp.half + trr(-0.04, 0.04), xB = sp.midX + sp.half + trr(-0.04, 0.04);
    const rStart = trr(0.0145, 0.0175), rEnd = trr(0.0082, 0.0095);
    const rMid = (rStart + rEnd) * 0.5;
    const rZ = spec.w * 0.5 + rMid * 1.2 + 0.008;
    const rN = spec.h * 0.5 + rMid * 1.2 + 0.008;
    const axisPoint = (s) => {
      const x = lerp(xA, xB, s);
      return new THREE.Vector3(x, deckTopY(x) + spec.off, rz);
    };
    const axisFrame = (s) => {
      const x = lerp(xA, xB, s);
      const slope = deckSlope(x);
      const axisDir = new THREE.Vector3(1, slope, 0).normalize();
      const v2 = new THREE.Vector3(-slope, 1, 0).normalize(); // N (normal to rail arch)
      const v1 = new THREE.Vector3(0, 0, 1); // Z side
      return { axisDir, v1, v2 };
    };
    const coilPts = buildTwiningTendrilPoints({
      axisPoint, axisFrame,
      r1: (s) => rZ * (1 + 0.08 * Math.sin(s * 11)), r2: (s) => rN * (1 + 0.1 * Math.cos(s * 9)),
      turns: sp.turns, phase: trr(0, Math.PI * 2), dir: sp.side * (idx % 2 === 0 ? 1 : -1),
      peel1: sp.side * trr(0.02, 0.04), peel2: trr(0.03, 0.06), drop: 0.0,
      tailAxis: 0.09, peelDist: 0.04,
    });
    // Append a long free corkscrew tendril whip into open space above/outside the handrail
    const tailEnd = coilPts[coilPts.length - 1].clone();
    const prevP = coilPts[coilPts.length - 5].clone();
    const tDir = new THREE.Vector3().subVectors(tailEnd, prevP).normalize();
    // Bias whip upward/outward away from the rail body before corkscrewing
    const openDir = tDir.clone().add(new THREE.Vector3(0, 0.55, sp.side * 0.35)).normalize();
    appendFreeCorkscrewWhip(coilPts, tailEnd, openDir, sp.side, trr(2.1, 2.8), trr(0.24, 0.34));
    // Leaf sprout anchors along outer coil & whip
    for (let k = 4; k < coilPts.length - 2; k += 9) {
      tendrilLeafAnchors.push(coilPts[k].clone());
    }
    addTaperedTendrilTube(coilPts, rStart, rEnd, 200, 8);
  });

  // 6 slender tendrils wandering between pairs of adjacent balusters: loose partial wraps,
  // diagonal runner bridges across open bays, finishing in airy free corkscrew hooks (never springs)
  const balBySide = {
    '1': balusterRecords.filter((b) => b.sideSign === 1).sort((a, b) => a.x - b.x),
    '-1': balusterRecords.filter((b) => b.sideSign === -1).sort((a, b) => a.x - b.x),
  };
  const pairRequests = [
    { sideSign: 1, tx: -4.35, upper: false },
    { sideSign: 1, tx: -1.52, upper: true },
    { sideSign: 1, tx: 0.38, upper: false },
    { sideSign: -1, tx: -2.25, upper: false },
    { sideSign: -1, tx: 1.52, upper: true },
    { sideSign: -1, tx: 3.95, upper: false },
  ];
  pairRequests.forEach((req, idx) => {
    const list = balBySide[String(req.sideSign)];
    let bestI = 0, bestScore = Infinity;
    for (let i = 0; i < list.length - 1; i++) {
      const gapX = list[i + 1].x - list[i].x;
      if (gapX > 0.26 || gapX < 0.17) continue; // must be true adjacent balusters, never across a post
      const score = Math.abs(list[i].x - req.tx) + (req.upper && list[i].y0 < 0.4 ? 0.4 : 0);
      if (score < bestScore) { bestScore = score; bestI = i; }
    }
    const b1 = list[bestI], b2 = list[bestI + 1];
    if (!b1 || !b2) return;
    const dy = b1.dy;
    const rz = b1.z;
    const bayLo = req.upper ? 0.635 : 0.238;
    const bayHi = req.upper ? 0.805 : 0.472;
    const rStart = trr(0.0125, 0.0158), rEnd = trr(0.008, 0.0092);
    const rC = rStart + 0.032;
    const dir = idx % 2 === 0 ? 1 : -1;
    const phase0 = trr(0, Math.PI * 2);

    const pts = [];
    // Phase 1: 1.4 loose turns around first baluster while climbing within safe bay
    const t1 = 1.4, turns1 = phase0 + dir * t1 * Math.PI * 2;
    const yA = lerp(bayLo, bayHi, 0.18), yB = lerp(bayLo, bayHi, 0.62);
    const steps1 = 26;
    for (let i = 0; i <= steps1; i++) {
      const s = i / steps1;
      const a = phase0 + (turns1 - phase0) * s;
      const rrLocal = rC * (1 + 0.09 * Math.sin(s * 9 + phase0));
      pts.push(new THREE.Vector3(
        b1.x + Math.cos(a) * rrLocal,
        lerp(yA, yB, s),
        rz + Math.sin(a) * rrLocal * 1.05
      ));
    }
    // Phase 2: meandering diagonal runner bridge to second baluster (bows gently outward, clear of both)
    const a2Start = phase0 + dir * trr(0.2, 0.5) * Math.PI * 2;
    const p2Start = new THREE.Vector3(
      b2.x + Math.cos(a2Start) * rC, lerp(bayLo, bayHi, 0.56), rz + Math.sin(a2Start) * rC * 1.05
    );
    const p1End = pts[pts.length - 1].clone();
    for (let i = 1; i <= 12; i++) {
      const u = i / 12;
      const p = new THREE.Vector3().lerpVectors(p1End, p2Start, u);
      p.z += req.sideSign * Math.sin(u * Math.PI) * 0.018;
      p.y += Math.sin(u * Math.PI * 2) * 0.008;
      pts.push(p);
    }
    // Phase 3: 1.15 turns around second baluster
    const steps3 = 22;
    for (let i = 1; i <= steps3; i++) {
      const s = i / steps3;
      const a = a2Start + dir * s * 1.15 * Math.PI * 2;
      const yEnd = Math.min(bayHi - 0.03, lerp(bayLo, bayHi, 0.56) + 0.065);
      const y = lerp(p2Start.y, yEnd, s);
      const rrLocal = rC * (1 + 0.07 * Math.sin(s * 7));
      pts.push(new THREE.Vector3(b2.x + Math.cos(a) * rrLocal, y, rz + Math.sin(a) * rrLocal * 1.05));
    }
    // Phase 4: free corkscrew crozier unfurling into open bay air (exact position continuity at u=0)
    const endP = pts[pts.length - 1].clone();
    const endA = a2Start + dir * 1.15 * Math.PI * 2;
    const drift = new THREE.Vector3(Math.cos(endA) * 0.018, 0.016, req.sideSign * 0.042);
    const vU = new THREE.Vector3(Math.cos(endA), 0, Math.sin(endA));
    const vV = new THREE.Vector3(0, 1, 0);
    const RPeak = 0.038;
    const steps4 = 30;
    for (let i = 1; i <= steps4; i++) {
      const u = i / steps4;
      const c = endP.clone().addScaledVector(drift, smoothstep(0, 1, u));
      const rad = RPeak * Math.sin(Math.PI * 0.92 * u) * (1 - 0.25 * u);
      const a = endA + dir * u * 1.45 * Math.PI * 2;
      c.addScaledVector(vU, Math.cos(a) * rad).addScaledVector(vV, Math.sin(a) * rad);
      pts.push(c);
    }
    for (let k = 5; k < pts.length - 3; k += 11) {
      tendrilLeafAnchors.push(pts[k].clone());
    }
    addTaperedTendrilTube(pts, rStart, rEnd, 190, 7);
  });

  // 6 tendrils coiling around pergola crossbars (transverse rafters & arbor tie beams)
  // Z ranges stay strictly inside inter-purlin bays (purlins occupy |zOff| in 1.19..1.29 and 0.36..0.46)
  const crossbarTargets = [
    { x: -5.02, z0: 1.12, z1: 0.52 },
    { x: -2.55, z0: -0.52, z1: -1.12 },
    { x: -0.65, z0: -0.28, z1: 0.28 },
    { x: 2.52, z0: 0.52, z1: 1.12 },
    { x: 3.95, z0: -1.12, z1: -0.52 },
    { x: 5.42, z0: 0.52, z1: 1.12 },
  ];
  crossbarTargets.forEach((cb, idx) => {
    // Snap to nearest true rafter X so the coil hugs an actual crossbar (never between beams)
    let xR = cb.x, bestD = Infinity;
    for (let r = 0; r < 33; r++) {
      const rx = lerp(-6.38, 6.38, r / 32);
      const d = Math.abs(rx - cb.x);
      if (d < bestD) { bestD = d; xR = rx; }
    }
    const rStart = trr(0.0135, 0.0175), rEnd = trr(0.0082, 0.0096);
    const rX = 0.028 + rStart * 1.15 + 0.004;
    const rY = 0.042 + rStart * 1.15 + 0.005;
    const axisPoint = (s) => {
      const zOff = lerp(cb.z0, cb.z1, s);
      return new THREE.Vector3(xR, rafterY(xR, zOff) - 0.004, CENTER_Z + zOff);
    };
    const axisFrame = () => ({
      axisDir: new THREE.Vector3(0, 0, cb.z1 > cb.z0 ? 1 : -1),
      v1: new THREE.Vector3(1, 0, 0),
      v2: new THREE.Vector3(0, 1, 0),
    });
    const pts = buildTwiningTendrilPoints({
      axisPoint, axisFrame,
      r1: () => rX, r2: () => rY,
      turns: trr(2.4, 3.2), phase: idx * 1.37 + 0.8, dir: idx % 2 === 0 ? 1 : -1,
      peel1: trr(-0.015, 0.015), peel2: -trr(0.01, 0.03),
      drop: trr(0.02, 0.05), tailAxis: 0.09, peelDist: trr(0.05, 0.065),
    });
    for (let k = 8; k < pts.length - 4; k += 14) {
      tendrilLeafAnchors.push(pts[k].clone());
    }
    addTaperedTendrilTube(pts, rStart, rEnd, 136, 7);
  });

  const tendrilBarkMat = vineBarkMat.clone();
  tendrilBarkMat.name = 'DarkFineTwiningWisteriaTendrilBark';
  tendrilBarkMat.color.setRGB(0.95, 0.8, 0.62);
  tendrilBarkMat.roughness = 0.84;
  tendrilBarkMat.normalScale.set(0.7, 0.7);
  const tendrilMesh = tendrilBatch.build(tendrilBarkMat, 'FineTwiningSecondaryVineTendrils_TubeGeometry', false, true, true);
  group.add(tendrilMesh);

  // 56 gnarled lateral twigs spreading across canopy and overhanging eaves (raceme anchors)
  for (let b = 0; b < 56; b++) {
    const side = b % 2 === 0 ? -1 : 1;
    const x0 = lerp(-6.1, 6.1, (b * 0.6180339) % 1) + rr(-0.18, 0.18);
    let zStartOff, zEndOff;
    if (b % 3 === 0) {
      zStartOff = side * rr(0.1, 0.55);
      zEndOff = side * rr(1.15, 1.74);
    } else if (b % 3 === 1) {
      zStartOff = side * rr(1.05, 1.32);
      zEndOff = side * rr(0.0, 0.85);
    } else {
      zStartOff = side * rr(0.85, 1.25);
      zEndOff = side * rr(1.35, 1.74);
    }
    const dx = rr(-0.58, 0.58);
    const dipA = rr(0.04, 0.11), dipB = rr(0.02, 0.08);
    const pts = [];
    const N = 8;
    for (let i = 0; i <= N; i++) {
      const t = i / N;
      const x = x0 + dx * t + Math.sin(t * 5 + b) * 0.05;
      const zOff = clamp(lerp(zStartOff, zEndOff, t) + Math.sin(t * Math.PI * 2 + b) * 0.06, -1.75, 1.75);
      const archDip = -Math.sin(t * Math.PI) * dipA - t * dipB;
      const y = pergolaCrossY(x, zOff) + 0.035 + archDip;
      pts.push(new THREE.Vector3(x, y, CENTER_Z + zOff));
    }
    const { curve } = addVineCurve(pts, 32, 6, rr(0.017, 0.026), 0.0045, { twist: 7, fluteAmp: 0.12 });

    const samples = 24;
    for (let s = 0; s <= samples; s++) {
      const t = 0.08 + (s / samples) * 0.88;
      const p = curve.getPointAt(t);
      const r = lerp(0.022, 0.006, t);
      flowerAnchors.push(new THREE.Vector3(p.x, p.y - r * 0.72, p.z));
      if (s % 2 === 0) leafAnchors.push(new THREE.Vector3(p.x, p.y - r * 0.15, p.z));
    }
  }

  // Purlin underside anchor points so timber trellis beams also carry racemes
  for (const zOff of PURLIN_Z_OFFS) {
    for (let i = 0; i < 90; i++) {
      const x = lerp(-6.25, 6.25, i / 89) + rr(-0.04, 0.04);
      flowerAnchors.push(new THREE.Vector3(x, pergolaCrossY(x, zOff) - 0.132, CENTER_Z + zOff));
    }
  }

  // -------------------------------------------------------------------------
  // 8. True-3D Sculpted Wisteria Racemes (3 Variants, ~360) & Compound Leaf Sprigs (~600)
  //    100% sculpted geometry with sRGB->linear vertex colors, soft outward normals,
  //    backlit subsurface translucency, and matched wind-swaying shadow depth materials.
  // -------------------------------------------------------------------------
  const RACEME_TOTAL = 368;
  const VARIANT_KEYS = ['shortFull', 'mediumGraceful', 'longTapering'];
  const racemeVariants = VARIANT_KEYS.map((k) => makeSculptedRacemeGeometry(k));
  const racemeNativeLengths = racemeVariants.map((v) => v.nativeLength);

  const dummy = new THREE.Object3D();
  const qYaw = new THREE.Quaternion();
  const qTilt = new THREE.Quaternion();
  const qRoll = new THREE.Quaternion();
  const axisY = new THREE.Vector3(0, 1, 0);
  const axisX = new THREE.Vector3(1, 0, 0);
  const tmpColor = new THREE.Color();

  // Organic multi-tier canopy plan (dedicated RNG keeps downstream moss/bank randomness stable):
  //  - lush heavy bouquets cascading near pergola posts and arch shoulders
  //  - delicate asymmetrical long spires dipping lower at irregular intervals
  //  - lighter breathing sky windows near the arch crest where daylight/moonlight peeks through
  const canopyRand = mulberry32(882419);
  const crr = (a, b) => lerp(a, b, canopyRand());

  const CREST_SKY_GAPS = [
    { x: -0.42, zOff: 1.18, rx: 0.42, rz: 0.46 },
    { x: -0.62, zOff: -1.15, rx: 0.5, rz: 0.52 },
    { x: 0.62, zOff: 1.22, rx: 0.4, rz: 0.45 },
    { x: 0.48, zOff: -1.12, rx: 0.46, rz: 0.5 },
    { x: -1.28, zOff: 0.58, rx: 0.36, rz: 0.46 },
    { x: 1.34, zOff: -0.52, rx: 0.36, rz: 0.46 },
    { x: -0.5, zOff: 0.12, rx: 0.34, rz: 0.36 },
    { x: 0.55, zOff: 0.05, rx: 0.32, rz: 0.34 },
  ];

  function crestSkyGapField(x, zOff) {
    let best = Infinity;
    for (const g of CREST_SKY_GAPS) {
      const d = Math.hypot((x - g.x) / g.rx, (zOff - g.zOff) / g.rz);
      if (d < best) best = d;
    }
    return best; // < 1 means inside a breathing sky window
  }

  function pickCanopyAnchor(tx, tzOff, spreadX, spreadZOff, tries = 40) {
    let best = null, bestScore = Infinity;
    for (let t = 0; t < tries; t++) {
      const cand = flowerAnchors[Math.floor(canopyRand() * flowerAnchors.length)];
      const czOff = cand.z - CENTER_Z;
      const d = Math.hypot((cand.x - tx) / Math.max(0.05, spreadX), (czOff - tzOff) / Math.max(0.05, spreadZOff));
      const gapF = crestSkyGapField(cand.x, czOff);
      const gapPenalty = gapF < 1.05 ? (1.05 - gapF) * 14.0 : 0;
      const score = d + gapPenalty + canopyRand() * 0.32;
      if (score < bestScore) {
        bestScore = score;
        best = cand;
      }
    }
    return best;
  }

  const racemeSpecs = [];

  const BOUQUET_SPECS = [
    { x: -6.05, zOff: 1.42, n: 15, sp: 0.3 }, { x: -6.15, zOff: -1.38, n: 13, sp: 0.3 },
    { x: -4.96, zOff: 1.32, n: 16, sp: 0.34 }, { x: -5.05, zOff: -1.28, n: 14, sp: 0.33 },
    { x: -3.72, zOff: 1.46, n: 17, sp: 0.34 }, { x: -3.78, zOff: -1.44, n: 15, sp: 0.34 },
    { x: -2.48, zOff: 1.26, n: 14, sp: 0.32 }, { x: -2.42, zOff: -1.24, n: 13, sp: 0.32 },
    { x: -1.62, zOff: 1.42, n: 10, sp: 0.25 }, { x: -1.66, zOff: -1.4, n: 10, sp: 0.25 },
    { x: 1.66, zOff: 1.4, n: 10, sp: 0.25 }, { x: 1.62, zOff: -1.42, n: 10, sp: 0.25 },
    { x: 2.48, zOff: 1.3, n: 14, sp: 0.32 }, { x: 2.44, zOff: -1.28, n: 13, sp: 0.32 },
    { x: 3.72, zOff: 1.44, n: 17, sp: 0.34 }, { x: 3.76, zOff: -1.46, n: 15, sp: 0.34 },
    { x: 4.96, zOff: 1.34, n: 16, sp: 0.34 }, { x: 5.02, zOff: -1.3, n: 14, sp: 0.33 },
    { x: 6.08, zOff: 1.4, n: 14, sp: 0.3 }, { x: 6.12, zOff: -1.42, n: 13, sp: 0.3 },
  ];

  function pushRacemeSpec(anchor, variantIdx, sx, sy, pyDrop = 0) {
    const px = anchor.x + crr(-0.016, 0.016);
    const py = anchor.y - pyDrop;
    const pz = anchor.z + crr(-0.016, 0.016);
    const zOffAbs = Math.abs(pz - CENTER_Z);
    const minBottomY = deckTopY(px) + (zOffAbs > 1.34 ? 1.02 : 1.08);
    const maxLen = Math.max(0.24, py - minBottomY);
    const nativeLen = racemeNativeLengths[variantIdx];
    let clampedSy = sy;
    if (nativeLen * clampedSy > maxLen) clampedSy = maxLen / nativeLen;
    clampedSy = Math.max(0.42, clampedSy);
    racemeSpecs.push({ px, py, pz, variant: variantIdx, sx, sy: clampedSy });
  }

  // 1) Dense cascading bouquets at posts and arch shoulders (heavy, multi-length bunches)
  for (const b of BOUQUET_SPECS) {
    for (let j = 0; j < b.n; j++) {
      const pushEave = canopyRand() < 0.45 ? Math.sign(b.zOff) * crr(0.06, 0.22) : 0;
      const tx = b.x + crr(-b.sp, b.sp);
      const tzOff = clamp(b.zOff + crr(-b.sp * 0.75, b.sp * 0.75) + pushEave, -1.68, 1.68);
      const anchor = pickCanopyAnchor(tx, tzOff, b.sp * 1.2, b.sp, 36);
      if (!anchor || crestSkyGapField(anchor.x, anchor.z - CENTER_Z) < 0.88) continue;
      const tier = canopyRand();
      let variantIdx, sx, sy;
      if (tier < 0.28) {
        variantIdx = 0; // shortFull plump crown racemes
        sx = crr(1.02, 1.3); sy = crr(0.9, 1.3);
      } else if (tier < 0.78) {
        variantIdx = 1; // mediumGraceful signature racemes
        sx = crr(0.98, 1.24); sy = crr(0.88, 1.28);
      } else {
        variantIdx = 2; // longTapering cascading accents
        sx = crr(0.9, 1.1); sy = crr(0.86, 1.26);
      }
      pushRacemeSpec(anchor, variantIdx, sx, sy, crr(0, 0.05));
    }
  }

  // 2) Delicate asymmetrical long tapering spires dipping lower at irregular intervals
  const WISPY_COUNT = 48;
  let wispAdded = 0;
  for (let i = 0; wispAdded < WISPY_COUNT && i < WISPY_COUNT * 6; i++) {
    const u = (i * 0.61803398875 + 0.137) % 1;
    const tx = lerp(-6.28, 6.28, u) + crr(-0.12, 0.12);
    const sideSign = i % 2 === 0 ? 1 : -1;
    const tzOff = sideSign * (canopyRand() < 0.82 ? crr(1.08, 1.64) : crr(0.35, 1.05));
    const anchor = pickCanopyAnchor(tx, tzOff, 0.24, 0.2, 32);
    if (!anchor) continue;
    const px0 = anchor.x, pzOff0 = anchor.z - CENTER_Z;
    if (crestSkyGapField(px0, pzOff0) < 1.12) continue;
    pushRacemeSpec(anchor, 2, crr(0.82, 0.98), crr(1.02, 1.42), crr(0.0, 0.1));
    wispAdded++;
  }

  // 3) Lighter airy mid-canopy fill (biased toward lush outer eave drapes, sparse at sky gaps)
  for (let guard = 0; racemeSpecs.length < RACEME_TOTAL && guard < 6000; guard++) {
    const tx = crr(-6.28, 6.28);
    const tzOff = canopyRand() < 0.68
      ? (canopyRand() < 0.5 ? -1 : 1) * crr(1.02, 1.6)
      : crr(-1.58, 1.58);
    const anchor = pickCanopyAnchor(tx, tzOff, 0.38, 0.3, 24);
    if (!anchor) continue;
    const ax = anchor.x, azOff = anchor.z - CENTER_Z;
    if (crestSkyGapField(ax, azOff) < 1.08) continue;
    const nearCrest = Math.abs(ax) < 1.65;
    if (nearCrest && canopyRand() < 0.48) continue;
    let variantIdx, sx, sy;
    if (nearCrest) {
      variantIdx = canopyRand() < 0.55 ? 0 : 1;
      sx = crr(0.86, 1.1); sy = crr(0.72, 1.04);
    } else {
      const rPick = canopyRand();
      variantIdx = rPick < 0.34 ? 0 : rPick < 0.82 ? 1 : 2;
      sx = crr(0.88, 1.1); sy = crr(0.82, 1.2);
    }
    pushRacemeSpec(anchor, variantIdx, sx, sy, crr(0, 0.04));
  }

  const racemeBuckets = [[], [], []];
  for (const s of racemeSpecs) racemeBuckets[s.variant].push(s);

  const racemeMeshes = racemeBuckets.map((bucket, vi) => {
    const key = VARIANT_KEYS[vi];
    const mesh = makeBotanicalInstancedMesh(
      racemeVariants[vi].geometry,
      {
        name: `WisteriaRacemes3D_${key}`,
        cacheKey: `giverny-wisteria-raceme-${key}-3d`,
        windTimeUniform,
        lighting,
        roughness: 0.62,
        envMapIntensity: 0.5,
        transStrength: 0.24,
      },
      Math.max(1, bucket.length)
    );
    for (let i = 0; i < bucket.length; i++) {
      const s = bucket[i];
      qYaw.setFromAxisAngle(axisY, crr(0, Math.PI * 2));
      qTilt.setFromEuler(new THREE.Euler(crr(-0.11, 0.11), 0, crr(-0.11, 0.11)));
      dummy.quaternion.multiplyQuaternions(qYaw, qTilt);
      dummy.position.set(s.px, s.py, s.pz);
      dummy.scale.set(s.sx, s.sy, s.sx);
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);

      // Gentle linear tint micro-variation (never blue-boosting neon purple)
      const bright = crr(0.93, 1.07);
      const warm = crr(-0.03, 0.03);
      tmpColor.setRGB(bright * (1 + warm), bright * (1 - warm * 0.3), bright * (1 - warm * 0.4));
      mesh.setColorAt(i, tmpColor);
    }
    mesh.count = bucket.length;
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    group.add(mesh);
    return mesh;
  });

  // ---- True 3D sculpted compound pinnate leaf sprigs (7- and 9-leaflet variants) ----
  const LEAF_COUNT = 640;
  const sprig9 = makeCompoundSprigGeometry(4, 61027);
  const sprig7 = makeCompoundSprigGeometry(3, 72043);
  const LEAF_COUNT_9 = 380;
  const leafMesh9 = makeBotanicalInstancedMesh(
    sprig9.geometry,
    {
      name: 'WisteriaCompoundLeafSprigs3D_9Leaflets',
      cacheKey: 'giverny-wisteria-compound-sprig-9-3d',
      windTimeUniform,
      lighting,
      roughness: 0.58,
      envMapIntensity: 0.6,
      transStrength: 0.27,
    },
    LEAF_COUNT_9
  );
  const leafMesh7 = makeBotanicalInstancedMesh(
    sprig7.geometry,
    {
      name: 'WisteriaCompoundLeafSprigs3D_7Leaflets',
      cacheKey: 'giverny-wisteria-compound-sprig-7-3d',
      windTimeUniform,
      lighting,
      roughness: 0.58,
      envMapIntensity: 0.6,
      transStrength: 0.27,
    },
    LEAF_COUNT - LEAF_COUNT_9
  );
  const leafMeshes = [leafMesh9, leafMesh7];

  // Canopy crown anchors (pergola roof blanket) + twig eave anchors + post-vine sprout anchors
  const leafRand = mulberry32(907123);
  const lrr = (a, b) => lerp(a, b, leafRand());
  const roofAnchors = [];
  for (let i = 0; i < 900 && roofAnchors.length < 460; i++) {
    const x = lrr(-6.25, 6.25);
    const zOff = lrr(-1.48, 1.48);
    if (crestSkyGapField(x, zOff) < 1.12) continue;
    roofAnchors.push(new THREE.Vector3(x, pergolaCrossY(x, zOff) + 0.1, CENTER_Z + zOff));
  }
  const eaveAnchors = leafAnchors.slice();
  for (let i = 0; i < 240; i++) {
    const side = leafRand() < 0.5 ? -1 : 1;
    const x = lrr(-6.3, 6.3);
    const zOff = side * lrr(1.2, 1.62);
    if (crestSkyGapField(x, zOff) < 1.05) continue;
    eaveAnchors.push(new THREE.Vector3(x, pergolaCrossY(x, zOff) + 0.02, CENTER_Z + zOff));
  }
  const trunkSproutAnchors = [];
  for (const wt of wrapTargets) {
    if (!wt.pergola) continue;
    for (let k = 0; k < 7; k++) {
      const a = lrr(0, Math.PI * 2);
      const yy = deckTopY(wt.x) + lrr(1.65, 2.25);
      trunkSproutAnchors.push(new THREE.Vector3(wt.x + Math.cos(a) * 0.06, yy, CENTER_Z + wt.zOff + Math.sin(a) * 0.06));
    }
  }

  const TENDRIL_LEAF_COUNT = Math.min(48, tendrilLeafAnchors.length);
  const TRUNK_LEAF_COUNT = Math.min(42, trunkSproutAnchors.length);
  for (let i = 0; i < LEAF_COUNT; i++) {
    const onTendril = i < TENDRIL_LEAF_COUNT;
    const onTrunk = i >= TENDRIL_LEAF_COUNT && i < TENDRIL_LEAF_COUNT + TRUNK_LEAF_COUNT;
    let onRoof = false;
    let anchor;
    if (onTendril) {
      anchor = tendrilLeafAnchors[Math.min(tendrilLeafAnchors.length - 1, Math.floor((i * tendrilLeafAnchors.length) / TENDRIL_LEAF_COUNT))];
    } else if (onTrunk) {
      anchor = trunkSproutAnchors[i - TENDRIL_LEAF_COUNT];
    } else {
      onRoof = leafRand() < 0.58;
      const pool = onRoof ? roofAnchors : eaveAnchors;
      anchor = pool[Math.floor(leafRand() * pool.length)];
      for (let tries = 0; tries < 20; tries++) {
        const cand = pool[Math.floor(leafRand() * pool.length)];
        if (crestSkyGapField(cand.x, cand.z - CENTER_Z) > 1.06) { anchor = cand; break; }
      }
    }
    const px = anchor.x + lrr(-0.035, 0.035);
    const py = anchor.y + (onTendril ? lrr(-0.01, 0.02) : lrr(-0.005, 0.035));
    const pz = anchor.z + lrr(-0.035, 0.035);
    const zOff = pz - CENTER_Z;

    // Compass yaw: local -Y horizontal projection maps to (sin alpha, cos alpha)
    let alpha;
    if (onTrunk) {
      alpha = lrr(0, Math.PI * 2);
    } else if (onTendril) {
      alpha = lrr(0, Math.PI * 2);
    } else {
      alpha = zOff >= 0
        ? (leafRand() < 0.8 ? lrr(-1.55, 1.55) : lrr(0, Math.PI * 2))
        : (leafRand() < 0.8 ? Math.PI + lrr(-1.55, 1.55) : lrr(0, Math.PI * 2));
    }
    const yaw = alpha + Math.PI;
    // pitch 1.35..1.95 spreads rachis horizontally/slightly rising across canopy roof (frond-up -Z -> +Y)
    const pitch = onTrunk
      ? lrr(1.25, 1.85)
      : onTendril
      ? lrr(1.15, 1.7)
      : onRoof
      ? lrr(1.34, 1.92)
      : lrr(1.08, 1.52);
    qYaw.setFromAxisAngle(axisY, yaw);
    qTilt.setFromAxisAngle(axisX, pitch);
    qRoll.setFromAxisAngle(axisY, lrr(-0.45, 0.45));
    dummy.quaternion.copy(qYaw).multiply(qTilt).multiply(qRoll);

    const sx = onTrunk ? lrr(0.55, 0.78) : onTendril ? lrr(0.5, 0.68) : onRoof ? lrr(1.2, 1.68) : lrr(1.1, 1.5);
    let sy = onTrunk ? lrr(0.8, 1.05) : onTendril ? lrr(0.8, 1.05) : onRoof ? lrr(1.05, 1.42) : lrr(1.0, 1.35);
    const tipOffset = new THREE.Vector3(0, -LEAF_SPRIG_LENGTH, 0).multiplyScalar(sy).applyQuaternion(dummy.quaternion);
    const minTipY = deckTopY(px) + 1.12;
    if (py + tipOffset.y < minTipY) {
      const avail = Math.max(0.08, py - minTipY);
      sy *= clamp(avail / Math.max(0.05, -tipOffset.y), 0.45, 1);
    }
    dummy.position.set(px, py, pz);
    dummy.scale.set(sx, sy, sx);
    dummy.updateMatrix();

    const mesh = i < LEAF_COUNT_9 ? leafMesh9 : leafMesh7;
    const localIdx = i < LEAF_COUNT_9 ? i : i - LEAF_COUNT_9;
    mesh.setMatrixAt(localIdx, dummy.matrix);

    const gVar = lrr(0.88, 1.12);
    tmpColor.setRGB(gVar * lrr(0.94, 1.06), gVar, gVar * lrr(0.88, 1.0));
    mesh.setColorAt(localIdx, tmpColor);
  }
  for (const lm of leafMeshes) {
    lm.instanceMatrix.needsUpdate = true;
    if (lm.instanceColor) lm.instanceColor.needsUpdate = true;
    group.add(lm);
  }

  // -------------------------------------------------------------------------
  // 8b. Lived-In Fallen Wisteria Petals & Slender Willow Leaves on Deck & Rails
  //     (~90 lavender/violet/lilac petals + ~45 olive/dried willow leaves)
  //     InstancedMesh, receiveShadow = true, conforming to exact plank top plane
  //     + 0.004m normal offset (local geometry min y = 0 -> zero Z-fighting).
  // -------------------------------------------------------------------------
  const PETAL_DETRITUS_COUNT = 92;
  const WILLOW_DETRITUS_COUNT = 46;
  const detritusRand = mulberry32(6409137);
  const drr = (a, b) => lerp(a, b, detritusRand());

  function nearestPlankRec(x) {
    let lo = 0, hi = plankRecords.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (plankRecords[mid].x <= x) lo = mid;
      else hi = mid;
    }
    return Math.abs(plankRecords[lo].x - x) <= Math.abs(plankRecords[hi].x - x)
      ? plankRecords[lo]
      : plankRecords[hi];
  }

  // Exact intersection with the bevelled plank's top plane for world (x, z)
  function deckSurfaceAt(x, z) {
    const rec = nearestPlankRec(x);
    const topCx = rec.x + rec.N.x * rec.topJitter;
    const topCy = rec.cy + rec.N.y * rec.topJitter;
    const ds = (x - topCx) / rec.T.x;
    return {
      pos: new THREE.Vector3(x, topCy + rec.T.y * ds, z),
      normal: rec.N.clone(),
    };
  }

  const seamXs = [];
  for (let i = 1; i < 40; i++) seamXs.push(archSampler.xAtArc(i * plankPitch));

  // Softly center-biased span sampling (hero & pr4 close-ups frame the central bays, while ends still get scatter)
  const sampleDeckX = () => {
    const u = detritusRand() < 0.62 ? (detritusRand() + detritusRand() - 1) * 0.5 : drr(-1, 1);
    return clamp(u * 13.0, -6.5, 6.5);
  };

  // Clustered seam centers (wind-drifted groups along certain board gaps, not uniform)
  const favoredSeams = [];
  for (let k = 0; k < 14; k++) favoredSeams.push(seamXs[Math.floor(drr(1, seamXs.length - 1))]);

  const petalGeo = makeFallenPetalGeometry();
  const petalMat = new THREE.MeshStandardMaterial({
    name: 'FallenWisteriaPetalMat',
    vertexColors: true,
    roughness: 0.68,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });
  const fallenPetalMesh = new THREE.InstancedMesh(petalGeo, petalMat, PETAL_DETRITUS_COUNT);
  fallenPetalMesh.name = 'FallenWisteriaPetals_DeckAndRails_Instanced';
  fallenPetalMesh.castShadow = false;
  fallenPetalMesh.receiveShadow = true;
  fallenPetalMesh.frustumCulled = false;

  const petalPalette = ['#b9a0e6', '#a387d8', '#cdbaf2', '#9577ce', '#d9caf6', '#a98fe0', '#c3b0ef', '#b295e4'].map(
    (h) => new THREE.Color(h)
  );
  const detDummy = new THREE.Object3D();
  const qDeckAlign = new THREE.Quaternion();
  const qLocalYaw = new THREE.Quaternion();
  const qLocalTilt = new THREE.Quaternion();
  const tiltEuler = new THREE.Euler();
  const upAxis = new THREE.Vector3(0, 1, 0);

  function writeFlatInstance(mesh, idx, origin, normal, yaw, tiltAmt, sx, sy, sz, color) {
    qDeckAlign.setFromUnitVectors(upAxis, normal);
    qLocalYaw.setFromAxisAngle(upAxis, yaw);
    tiltEuler.set(drr(-tiltAmt, tiltAmt), 0, drr(-tiltAmt, tiltAmt));
    qLocalTilt.setFromEuler(tiltEuler);
    detDummy.quaternion.copy(qDeckAlign).multiply(qLocalYaw).multiply(qLocalTilt);
    detDummy.position.copy(origin);
    detDummy.scale.set(sx, sy, sz);
    detDummy.updateMatrix();
    mesh.setMatrixAt(idx, detDummy.matrix);
    mesh.setColorAt(idx, color);
  }

  let pIdx = 0;
  const setPetal = (origin, normal, yaw, scale) => {
    if (pIdx >= PETAL_DETRITUS_COUNT) return;
    const c = petalPalette[Math.floor(detritusRand() * petalPalette.length)];
    tmpColor.copy(c).multiplyScalar(drr(0.88, 1.12));
    writeFlatInstance(fallenPetalMesh, pIdx++, origin, normal, yaw, 0.045, scale, scale, scale, tmpColor);
  };

  // A) 32 petals trapped along / straddling the 1.5cm plank seams
  for (let i = 0; i < 32; i++) {
    const x0 = sampleDeckX();
    const baseSx = seamXs.reduce((best, sx) => (Math.abs(sx - x0) < Math.abs(best - x0) ? sx : best), seamXs[0]);
    const x = baseSx + drr(-0.026, 0.026);
    const z = CENTER_Z + (detritusRand() < 0.6 ? (detritusRand() < 0.5 ? -1 : 1) * drr(0.62, 1.14) : drr(-1.1, 1.1));
    const s = deckSurfaceAt(x, z);
    setPetal(s.pos.addScaledVector(s.normal, 0.004), s.normal, drr(0, Math.PI * 2), drr(0.03, 0.048));
  }

  // B) 32 petals tucked near post bases (inside rail feet & shaded post corners)
  for (let i = 0; i < 32; i++) {
    const pr = postRecords[Math.floor(detritusRand() * postRecords.length)];
    const clumpX = pr.x + drr(-0.2, 0.2);
    const zRaw = pr.z - pr.sideSign * drr(0.085, 0.3);
    const z = clamp(zRaw, CENTER_Z - 1.15, CENTER_Z + 1.15);
    const s = deckSurfaceAt(clamp(clumpX, -6.6, 6.6), z);
    setPetal(s.pos.addScaledVector(s.normal, 0.004), s.normal, drr(0, Math.PI * 2), drr(0.029, 0.046));
  }

  // C) 22 petals along plank edges & organic leeward drifts across the arch deck
  for (let i = 0; i < 22; i++) {
    const edgeBias = detritusRand() < 0.65;
    const x = sampleDeckX();
    const zOff = edgeBias ? (detritusRand() < 0.5 ? -1 : 1) * drr(0.78, 1.16) : drr(-1.12, 1.12);
    const s = deckSurfaceAt(x, CENTER_Z + zOff);
    setPetal(s.pos.addScaledVector(s.normal, 0.004), s.normal, drr(0, Math.PI * 2), drr(0.03, 0.05));
  }

  // D) 6 petals resting delicately on the top of the sage-green handrail crest
  const topRailSpec = RAIL_SPECS[0];
  const axisZ = new THREE.Vector3(0, 0, 1);
  for (let i = 0; i < 6; i++) {
    const sideSign = i % 2 === 0 ? 1 : -1;
    const x = drr(-5.6, 5.6);
    const slope = deckSlope(x);
    const N = new THREE.Vector3(-slope, 1, 0).normalize();
    const rz = CENTER_Z + sideSign * RAIL_Z_OFF;
    const origin = new THREE.Vector3(x, deckTopY(x) + topRailSpec.off, rz)
      .addScaledVector(N, topRailSpec.h * 0.5 + 0.004)
      .addScaledVector(axisZ, drr(-0.038, 0.038));
    setPetal(origin, N, drr(0, Math.PI * 2), drr(0.032, 0.044));
  }
  fallenPetalMesh.instanceMatrix.needsUpdate = true;
  if (fallenPetalMesh.instanceColor) fallenPetalMesh.instanceColor.needsUpdate = true;
  group.add(fallenPetalMesh);

  // Slender dried / olive willow leaves
  const willowLeafGeo = makeFallenWillowLeafGeometry();
  const willowLeafMat = new THREE.MeshStandardMaterial({
    name: 'FallenDriedWillowLeafMat',
    vertexColors: true,
    roughness: 0.85,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });
  willowLeafMat.color.setRGB(1.06, 1.07, 0.98);
  const fallenWillowMesh = new THREE.InstancedMesh(willowLeafGeo, willowLeafMat, WILLOW_DETRITUS_COUNT);
  fallenWillowMesh.name = 'FallenWillowLeaves_DeckSeams_Instanced';
  fallenWillowMesh.castShadow = false;
  fallenWillowMesh.receiveShadow = true;
  fallenWillowMesh.frustumCulled = false;

  const willowPalette = ['#848946', '#a6924e', '#737d3c', '#b39d5e', '#8c7a43', '#69753a', '#998a4a', '#aa8f52'].map(
    (h) => new THREE.Color(h)
  );
  let lIdx = 0;
  const setWillowLeaf = (origin, normal, yaw, len) => {
    if (lIdx >= WILLOW_DETRITUS_COUNT) return;
    const c = willowPalette[Math.floor(detritusRand() * willowPalette.length)];
    tmpColor.copy(c).multiplyScalar(drr(0.88, 1.1));
    // Leaf local long axis is Z, so yaw 0 aligns length along bridge Z (plank length direction)
    writeFlatInstance(fallenWillowMesh, lIdx++, origin, normal, yaw, 0.028, len, len, len, tmpColor);
  };

  // A) 18 slender leaves lying lengthwise along 1.5cm plank seams (straddling/trapped in gaps)
  for (let i = 0; i < 18; i++) {
    const x0 = sampleDeckX();
    const sxBase = seamXs.reduce((best, sx) => (Math.abs(sx - x0) < Math.abs(best - x0) ? sx : best), seamXs[0]);
    const x = sxBase + drr(-0.016, 0.016);
    const z = CENTER_Z + drr(-1.12, 1.12);
    const s = deckSurfaceAt(x, z);
    // Leaf long axis = local Z rotated by yaw around normal: yaw 0 -> +Z (along plank length)
    setWillowLeaf(s.pos.addScaledVector(s.normal, 0.004), s.normal, drr(-0.55, 0.55) + (detritusRand() < 0.3 ? Math.PI * 0.5 : 0), drr(0.1, 0.15));
  }

  // B) 16 willow leaves near post bases & bottom rail foot shadow line
  for (let i = 0; i < 16; i++) {
    const pr = postRecords[Math.floor(detritusRand() * postRecords.length)];
    const x = clamp(pr.x + drr(-0.24, 0.24), -6.58, 6.58);
    const z = clamp(pr.z - pr.sideSign * drr(0.09, 0.34), CENTER_Z - 1.15, CENTER_Z + 1.15);
    const s = deckSurfaceAt(x, z);
    setWillowLeaf(s.pos.addScaledVector(s.normal, 0.004), s.normal, drr(0, Math.PI * 2), drr(0.095, 0.145));
  }

  // C) 12 leaves scattered in outer-edge wind drifts
  for (let i = 0; i < 12; i++) {
    const x = sampleDeckX();
    const zOff = (detritusRand() < 0.5 ? -1 : 1) * drr(0.85, 1.17);
    const s = deckSurfaceAt(x, CENTER_Z + zOff);
    setWillowLeaf(s.pos.addScaledVector(s.normal, 0.004), s.normal, drr(0, Math.PI * 2), drr(0.1, 0.155));
  }
  fallenWillowMesh.instanceMatrix.needsUpdate = true;
  if (fallenWillowMesh.instanceColor) fallenWillowMesh.instanceColor.needsUpdate = true;
  group.add(fallenWillowMesh);

  // -------------------------------------------------------------------------
  // 9. Organic Mossy Garden Banks & Wet Shoreline Boulders
  // -------------------------------------------------------------------------
  const bankBatch = new GeometryBatch();
  bankBatch.add(buildBankGeometry(-18.0, -5.4, -8.4, 15.6, 100, 120));
  bankBatch.add(buildBankGeometry(5.4, 18.0, -8.4, 15.6, 100, 120));
  bankBatch.add(buildBankGeometry(-18.0, 18.0, -18.0, -8.4, 180, 48));

  const largeRocks = Array.from({ length: 8 }, (_, i) => createBoulderTemplate(7100 + i * 37, 3, false));
  const smallRocks = Array.from({ length: 5 }, (_, i) => createBoulderTemplate(9100 + i * 53, 2, true));

  function placeRock(template, x, y, z, sx, sy, sz) {
    const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(rr(-0.22, 0.22), rr(0, Math.PI * 2), rr(-0.22, 0.22)));
    const m = new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), q, new THREE.Vector3(sx, sy, sz));
    const t = rr(0.88, 1.08);
    rockBatch.add(template, m, [t * 1.02, t, t * 0.96]);
  }

  function placeShoreBoulder(x, z, radius, shoreTilt = 1) {
    const gy = gardenHeight(x, z);
    const rScaleY = rr(0.58, 0.86);
    const topTarget = rr(0.08, 0.42) * shoreTilt;
    let cy = topTarget - radius * rScaleY * 0.25;
    cy = clamp(cy, gy + radius * 0.05, gy + radius * 0.72);
    placeRock(largeRocks[Math.floor(rand() * largeRocks.length)], x, cy, z, radius * rr(0.92, 1.25), radius * rScaleY, radius * rr(0.85, 1.18));

    const cobCount = 1 + Math.floor(rand() * 3);
    for (let c = 0; c < cobCount; c++) {
      const a = rr(0, Math.PI * 2);
      const d = radius * rr(0.85, 1.5);
      const cx = x + Math.cos(a) * d, cz = z + Math.sin(a) * d;
      const cgy = gardenHeight(cx, cz);
      const cr = rr(0.07, 0.18);
      const ccy = Math.max(cgy + cr * 0.2, Math.min(cy - radius * 0.2, cgy + cr * 0.55));
      placeRock(smallRocks[Math.floor(rand() * smallRocks.length)], cx, ccy, cz, cr * rr(1, 1.4), cr * rr(0.6, 0.9), cr * rr(0.9, 1.3));
    }
  }

  // Natural rock groupings along left and right mossy shorelines (X beyond +-6.0)
  for (const side of [-1, 1]) {
    let z = -8.1 + rr(0, 0.4);
    while (z < 12.6) {
      const clusterSize = 1 + Math.floor(rand() * 3);
      for (let k = 0; k < clusterSize; k++) {
        const zz = z + k * rr(0.32, 0.62);
        const shoreX = side < 0 ? leftShoreX(zz) : rightShoreX(zz);
        const inwardOffset = side < 0 ? rr(-0.48, 0.52) : rr(-0.52, 0.48);
        const bxCand = shoreX + inwardOffset;
        // Keep cut-stone abutment wet faces & corbel seats free of blocking boulders
        if (Math.abs(bxCand) > 5.15 && Math.abs(bxCand) < 7.65 && zz > CENTER_Z - 2.0 && zz < CENTER_Z + 2.25) continue;
        const r = k === 0 ? rr(0.28, 0.54) : rr(0.16, 0.34);
        placeShoreBoulder(bxCand, zz, r, zz > -6 && zz < 8 ? 1.0 : 1.1);
      }
      z += rr(0.85, 1.85);
    }
  }

  // Far-shore mossy boulder outcrops (Z < -8.0)
  let fx = -14.2;
  while (fx < 14.2) {
    const groupN = 2 + Math.floor(rand() * 4);
    for (let k = 0; k < groupN; k++) {
      const xx = fx + k * rr(0.38, 0.72) + rr(-0.15, 0.15);
      const zz = farShoreZ(xx) + rr(-0.42, 0.48);
      placeShoreBoulder(xx, zz, k === 0 ? rr(0.36, 0.62) : rr(0.2, 0.4), 1.15);
    }
    fx += rr(1.25, 2.4);
  }

  // Mossy boulders tucked beside (never in front of) bridge stone abutment faces
  for (const side of [-1, 1]) {
    for (const bz of [CENTER_Z - 1.85, CENTER_Z + 1.92]) {
      for (let k = 0; k < 3; k++) {
        placeShoreBoulder(side * rr(4.72, 5.1), bz + rr(-0.18, 0.18), rr(0.18, 0.32), 0.75);
      }
    }
  }

  // Half-buried mossy garden rocks on inner banks (clear of bridge path & willow trunks)
  for (let i = 0; i < 52; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const bx = side * rr(7.45, 11.8);
    const bz = rr(-7.6, 11.5);
    if (Math.abs(bz - CENTER_Z) < 1.35 && Math.abs(bx) < 9.8) continue;
    let nearWillow = false;
    for (const [wx, wz] of WILLOW_SEAT_TARGETS) {
      if (Math.hypot(bx - wx, bz - wz) < 1.05) nearWillow = true;
    }
    if (nearWillow) continue;
    const gy = gardenHeight(bx, bz);
    const r = rr(0.16, 0.42);
    placeRock(largeRocks[Math.floor(rand() * largeRocks.length)], bx, gy + r * rr(0.05, 0.28), bz, r * rr(0.95, 1.3), r * rr(0.55, 0.82), r * rr(0.85, 1.2));
  }

  // Velvet moss cushions hugging dry stone coping ledges & bank edges
  const mossTemplate = new THREE.IcosahedronGeometry(1, 1);
  {
    const p = mossTemplate.attributes.position;
    const mCol = new Float32Array(p.count * 3);
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i), y = p.getY(i), z = p.getZ(i);
      const bump = 1 + 0.16 * Math.sin(x * 5 + z * 4) * Math.cos(y * 6);
      const ny = y * 0.42 * bump;
      p.setXYZ(i, x * bump, ny, z * bump);
      const shade = lerp(0.66, 1.12, clamp((y + 0.7) / 1.4, 0, 1));
      mCol[i * 3] = shade * 0.97;
      mCol[i * 3 + 1] = shade;
      mCol[i * 3 + 2] = shade * 0.94;
    }
    mossTemplate.setAttribute('color', new THREE.BufferAttribute(mCol, 3));
    mossTemplate.computeVertexNormals();
  }

  function addMossPad(x, y, z, rx, rz) {
    const q = new THREE.Quaternion().setFromAxisAngle(axisY, rr(0, Math.PI * 2));
    const m = new THREE.Matrix4().compose(
      new THREE.Vector3(x, y, z),
      q,
      new THREE.Vector3(rx, rx * rr(0.34, 0.56), rz)
    );
    const g = rr(0.95, 1.2);
    mossBatch.add(mossTemplate, m, [g * 0.76, g * 1.28, g * 0.48]);
  }

  // Delicate crevice moss tufts oriented along an arbitrary surface normal (bottom half embedded)
  const mossUpAxis = new THREE.Vector3(0, 1, 0);
  function addMossTuft(x, y, z, normal, rx, rz, hScale, dark = 0, localRand = null) {
    const n = normal.clone().normalize();
    const rnd = localRand || rand;
    const qAlign = new THREE.Quaternion().setFromUnitVectors(mossUpAxis, n);
    const qYaw = new THREE.Quaternion().setFromAxisAngle(mossUpAxis, rnd() * Math.PI * 2);
    const q = qAlign.multiply(qYaw);
    const pos = new THREE.Vector3(x, y, z).addScaledVector(n, -hScale * 0.24);
    const m = new THREE.Matrix4().compose(pos, q, new THREE.Vector3(rx, hScale, rz));
    const g = lerp(0.78, 1.18, rnd()) * (1 - dark);
    mossBatch.add(mossTemplate, m, [g * lerp(0.62, 0.85, rnd()), g * lerp(1.16, 1.42, rnd()), g * lerp(0.4, 0.6, rnd())]);
  }

  for (const side of [-1, 1]) {
    for (let k = 0; k < 44; k++) {
      const mx = side * rr(5.6, 7.28);
      const mzSide = rand() < 0.5 ? CENTER_Z + rr(1.23, 1.54) : CENTER_Z - rr(1.23, 1.53);
      addMossPad(mx, 0.55 - 0.004, mzSide, rr(0.05, 0.13), rr(0.035, 0.085));
    }
  }

  // --- Subtle Moss & Waterline Weathering Polish (delicate clustered crevice specks & edge-seam tufts) ---
  {
    const mossRand = mulberry32(3317009);
    const mrr = (a, b) => lerp(a, b, mossRand());
    const upN = new THREE.Vector3(0, 1, 0);

    // Cluster helper: several tiny overlapping velvet pads merging into one irregular moss patch
    function mossCluster(origin, normal, count, spreadR, sizeRange, hRange, dark = 0) {
      for (let i = 0; i < count; i++) {
        const ang = mrr(0, Math.PI * 2), rad = Math.sqrt(mossRand()) * spreadR;
        const ox = Math.cos(ang) * rad, oz = Math.sin(ang) * rad;
        addMossTuft(
          origin.x + ox, origin.y, origin.z + oz, normal,
          mrr(sizeRange[0], sizeRange[1]), mrr(sizeRange[0] * 0.8, sizeRange[1] * 0.9), mrr(hRange[0], hRange[1]),
          dark, mossRand
        );
      }
    }

    for (const side of [-1, 1]) {
      const xMin = side < 0 ? -7.34 : 5.55;
      const xMax = side < 0 ? -5.55 : 7.34;
      const zMin = CENTER_Z - 1.58;
      const zMax = CENTER_Z + 1.66;
      const innerFaceX = side * 5.55;
      const nIn = new THREE.Vector3(-side, 0, 0); // normal facing inner water channel
      const nOutZ = new THREE.Vector3(0, 0, 1); // front wing face facing hero camera pond

      // 1) Shaded capstone upper ledges (Y = 0.55): clustered crevice moss tucked along joints & inner lips
      for (let k = 0; k < 16; k++) {
        const frontStrip = mossRand() < 0.6;
        const zBand = frontStrip
          ? (mossRand() < 0.6 ? zMax - mrr(0.035, 0.1) : CENTER_Z + 1.2 + mrr(0.03, 0.08))
          : (mossRand() < 0.5 ? zMin + mrr(0.03, 0.09) : CENTER_Z - 1.2 - mrr(0.03, 0.08));
        const jointX = side * (mossRand() < 0.55 ? mrr(6.05, 6.62) : mrr(5.62, 7.2));
        const mx = clamp(jointX, xMin + 0.04, xMax - 0.04);
        mossCluster(new THREE.Vector3(mx, 0.55, zBand), upN, 5, 0.036, [0.014, 0.034], [0.03, 0.052]);
      }

      // 2) Mortar course crevices & chamfered ledges on vertical stone faces (Y = 0.24, Y = 0.48 bevel)
      for (let k = 0; k < 16; k++) {
        const yCrevice = mossRand() < 0.5 ? mrr(0.238, 0.248) : mrr(0.474, 0.484);
        if (mossRand() < 0.6) {
          const zc = mossRand() < 0.5 ? mrr(zMin + 0.05, CENTER_Z - 1.22) : mrr(CENTER_Z + 1.22, zMax - 0.05);
          // On vertical faces cluster offsets run along the face tangent (Z), so apply directly
          for (let j = 0; j < 6; j++) {
            addMossTuft(
              innerFaceX + side * 0.004, yCrevice + mrr(-0.007, 0.007), zc + mrr(-0.038, 0.038), nIn,
              mrr(0.018, 0.034), mrr(0.02, 0.042), mrr(0.018, 0.026), 0, mossRand
            );
          }
        } else {
          const mx = mrr(xMin + 0.06, xMax - 0.06);
          for (let j = 0; j < 6; j++) {
            addMossTuft(
              mx + mrr(-0.038, 0.038), yCrevice + mrr(-0.007, 0.007), zMax + 0.004, nOutZ,
              mrr(0.018, 0.034), mrr(0.02, 0.042), mrr(0.018, 0.026), 0, mossRand
            );
          }
        }
      }

      // 3) Waterline weathering polish: dark damp moss/algae specks hugging the Y = 0.28 wet-band top lip
      for (let k = 0; k < 14; k++) {
        if (mossRand() < 0.55) {
          const zc = mossRand() < 0.5 ? mrr(zMin + 0.04, CENTER_Z - 1.22) : mrr(CENTER_Z + 1.22, zMax - 0.04);
          for (let j = 0; j < 4; j++) {
            addMossTuft(innerFaceX + side * 0.004, 0.278 + mrr(-0.003, 0.003), zc + mrr(-0.03, 0.03), nIn,
              mrr(0.012, 0.022), mrr(0.016, 0.032), mrr(0.02, 0.03), 0.38, mossRand);
          }
        } else {
          const mx = mrr(xMin + 0.04, xMax - 0.04);
          for (let j = 0; j < 4; j++) {
            addMossTuft(mx + mrr(-0.03, 0.03), 0.278 + mrr(-0.003, 0.003), zMax + 0.004, nOutZ,
              mrr(0.012, 0.022), mrr(0.016, 0.03), mrr(0.02, 0.03), 0.32, mossRand);
          }
        }
      }

      // 4) Shaded corbel step ledges right under stringer springing (topY 0.236 / 0.154 / 0.062)
      const corbelSteps = [
        [5.72, 5.92, 0.236], [5.92, 6.14, 0.154], [6.14, 6.38, 0.062],
      ];
      for (const [ca, cb, topY] of corbelSteps) {
        for (let k = 0; k < 5; k++) {
          const mx = side * mrr(ca + 0.03, cb - 0.03);
          const mz = mossRand() < 0.5 ? CENTER_Z - mrr(1.03, 1.16) : CENTER_Z + mrr(1.03, 1.16);
          mossCluster(new THREE.Vector3(mx, topY, mz), upN, 4, 0.024, [0.012, 0.026], [0.026, 0.042]);
        }
      }

      // 5) Bridge deck outer edge seams: organic velvet moss patches (tight micro-clusters) in board-end crevices
      for (let k = 0; k < 38; k++) {
        const mx = mrr(-6.38, 6.38);
        // Broken organic patches (noise-gated) so moss never forms an artificial continuous stripe
        if (fbm2(mx * 1.7 + side * 13.7, side * 4.1, 2) < -0.1) continue;
        const mzOff = side * mrr(1.174, 1.2);
        const s = deckSurfaceAt(mx, CENTER_Z + mzOff);
        // Dense micro-specks merging into a soft continuous velvet moss crust (no discrete clover pads)
        for (let j = 0; j < 8; j++) {
          const sub = deckSurfaceAt(clamp(mx + mrr(-0.018, 0.018), -6.5, 6.5), CENTER_Z + mzOff + mrr(-0.008, 0.008));
          addMossTuft(sub.pos.x, sub.pos.y, sub.pos.z, s.normal, mrr(0.008, 0.016), mrr(0.007, 0.013), mrr(0.015, 0.024), 0.08, mossRand);
        }
      }
      // Moss specks tucked into shaded post-base outer corners on deck
      for (const pr of postRecords) {
        if (Math.sign(pr.sideSign) !== side) continue;
        for (let k = 0; k < 4; k++) {
          const mx = pr.x + mrr(-0.08, 0.08);
          const mzOff = clamp(side * RAIL_Z_OFF + side * mrr(0.05, 0.078), -1.2, 1.2);
          const s = deckSurfaceAt(mx, CENTER_Z + mzOff);
          addMossTuft(s.pos.x, s.pos.y, s.pos.z, s.normal, mrr(0.009, 0.017), mrr(0.008, 0.014), mrr(0.016, 0.024), 0.05, mossRand);
        }
      }
    }
  }

  for (let i = 0; i < 110; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const mz = rr(-8.0, 12.0);
    const shoreX = side < 0 ? leftShoreX(mz) : rightShoreX(mz);
    const mx = shoreX + side * rr(0.55, 2.2);
    const my = gardenHeight(mx, mz);
    if (my < 0.2 || my > 0.9) continue;
    if (Math.abs(mz - CENTER_Z) < 1.2 && Math.abs(mx) < 8.4) continue;
    addMossPad(mx, my - 0.01, mz, rr(0.12, 0.32), rr(0.1, 0.28));
  }

  // -------------------------------------------------------------------------
  // Build merged static meshes (all structural timber & stone cast/receive shadows)
  // -------------------------------------------------------------------------
  group.add(timberBatch.build(paintedTimberMat, 'FootbridgeCurvedTimberPBR', true, true, true));
  group.add(deckBatch.build(deckWoodMat, 'Footbridge_40_Beveled_Deck_Planks', true, true, true));
  group.add(ironBatch.build(ironMat, 'WroughtIronBoltPlates_HexBolts_Nails', true, true, true));
  group.add(dryStoneBatch.build(dryStoneMat, 'MossyCutLimestoneAbutments_Dry', true, true, true));
  group.add(wetStoneBatch.build(wetStoneMat, 'LimestoneAbutmentWetWaterlineBand_-0.05_0.28', true, true, true));
  group.add(mortarBatch.build(mortarMat, 'RecessedMortarCores', true, true, true));
  group.add(vineBatch.build(vineBarkMat, 'GnarledWisteriaVineTrunks_TubeGeometry', false, true, true));
  group.add(bankBatch.build(bankMat, 'OrganicMossyGardenBanks_WetShoreline', true, true, true));
  group.add(rockBatch.build(rockMat, 'WeatheredMossyLimestoneShorelineBoulders', true, true, true));
  group.add(mossBatch.build(mossMat, 'VelvetMossCushions', true, true, true));

  group.userData = {
    deckPlankCount: 40,
    deckGapMeters: PLANK_GAP,
    postPairs: 8,
    racemeCount: racemeMeshes.reduce((sum, m) => sum + m.count, 0),
    leafClusterCount: LEAF_COUNT,
    fallenPetalCount: PETAL_DETRITUS_COUNT,
    fallenWillowLeafCount: WILLOW_DETRITUS_COUNT,
    secondaryTendrilCount: 18,
    wetBandRange: [-0.05, 0.28],
  };

  return {
    group,
    update(time, dt) {
      if (Number.isFinite(time)) {
        windTimeUniform.value = time;
      } else if (Number.isFinite(dt)) {
        windTimeUniform.value += dt;
      }
    },
  };
}

