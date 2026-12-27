import * as THREE from 'three';

const PAD_COUNT = 165;
const LILY_COUNT = 38;
const WILLOW_TWIG_TARGET_PER_TREE = [350, 350, 250, 250, 150]; // 1,350 sculpted true-3D hanging willow twigs

function mulberry32(seed) {
  let a = seed >>> 0;
  return function random() {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function mergeGeometries(geometries, useColor = false) {
  const positions = [];
  const normals = [];
  const uvs = [];
  const colors = [];
  const indices = [];
  let vertexOffset = 0;

  for (const g of geometries) {
    const pos = g.getAttribute('position');
    const norm = g.getAttribute('normal');
    const uv = g.getAttribute('uv');
    const col = useColor ? g.getAttribute('color') : null;
    const index = g.getIndex();
    const count = pos.count;

    for (let i = 0; i < count; i++) {
      positions.push(pos.getX(i), pos.getY(i), pos.getZ(i));
      if (norm) normals.push(norm.getX(i), norm.getY(i), norm.getZ(i));
      else normals.push(0, 1, 0);
      if (uv) uvs.push(uv.getX(i), uv.getY(i));
      else uvs.push(0, 0);
      if (useColor) {
        if (col) colors.push(col.getX(i), col.getY(i), col.getZ(i));
        else colors.push(1, 1, 1);
      }
    }

    if (index) {
      for (let i = 0; i < index.count; i++) indices.push(index.getX(i) + vertexOffset);
    } else {
      for (let i = 0; i < count; i++) indices.push(i + vertexOffset);
    }
    vertexOffset += count;
  }

  const out = new THREE.BufferGeometry();
  out.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  out.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  out.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  if (useColor) out.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  out.setIndex(indices);
  out.computeBoundingSphere();
  return out;
}

function createTaperedTube(points, rStart, rEnd, tubularSegments, radialSegments, uvRepeatU = 2, gnarl = 0.06) {
  const curve = new THREE.CatmullRomCurve3(points, false, 'centripetal');
  const frames = curve.computeFrenetFrames(tubularSegments, false);
  const length = curve.getLength();
  const positions = [];
  const normals = [];
  const uvs = [];
  const indices = [];

  for (let i = 0; i <= tubularSegments; i++) {
    const t = i / tubularSegments;
    const center = curve.getPointAt(t);
    const N = frames.normals[i];
    const B = frames.binormals[i];
    const tipTaper = t > 0.96 ? 1 - (t - 0.96) / 0.04 * 0.85 : 1;
    const radius = (rEnd + (rStart - rEnd) * Math.pow(1 - t, 1.2)) * tipTaper;
    const vCoord = (t * length) / 1.4;

    for (let j = 0; j <= radialSegments; j++) {
      const a = (j / radialSegments) * Math.PI * 2;
      const sin = Math.sin(a);
      const cos = Math.cos(a);
      const bump = 1 + gnarl * Math.sin(a * 3 + t * 19.0) * Math.cos(t * 11.0 - a * 2.0);
      const nx = cos * N.x + sin * B.x;
      const ny = cos * N.y + sin * B.y;
      const nz = cos * N.z + sin * B.z;
      positions.push(center.x + radius * bump * nx, center.y + radius * bump * ny, center.z + radius * bump * nz);
      normals.push(nx, ny, nz);
      uvs.push((j / radialSegments) * uvRepeatU, vCoord);
    }
  }

  const row = radialSegments + 1;
  for (let i = 0; i < tubularSegments; i++) {
    for (let j = 0; j < radialSegments; j++) {
      const a = i * row + j;
      const b = (i + 1) * row + j;
      const c = (i + 1) * row + j + 1;
      const d = i * row + j + 1;
      indices.push(a, b, d, b, c, d);
    }
  }

  const geo = new THREE.BufferGeometry();
  // Close the tip with a small fan cap so open tube ends never catch bright light.
  const tipCenter = curve.getPointAt(1);
  const capCenterIdx = positions.length / 3;
  positions.push(tipCenter.x, tipCenter.y, tipCenter.z);
  const endTan = frames.tangents[tubularSegments];
  normals.push(endTan.x, endTan.y, endTan.z);
  uvs.push(0.5, (length + 0.02) / 1.4);
  const lastRing = tubularSegments * row;
  for (let j = 0; j < radialSegments; j++) {
    indices.push(capCenterIdx, lastRing + j, lastRing + j + 1);
  }

  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  return { geo, curve };
}

function setColorOnGeometry(geo, colorFn) {
  const pos = geo.getAttribute('position');
  const colors = new Float32Array(pos.count * 3);
  const c = new THREE.Color();
  for (let i = 0; i < pos.count; i++) {
    colorFn(pos.getX(i), pos.getY(i), pos.getZ(i), c, i);
    colors[i * 3] = c.r;
    colors[i * 3 + 1] = c.g;
    colors[i * 3 + 2] = c.b;
  }
  geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  return geo;
}

// Unit curved petal: base at origin, tip at z = 1, cupped cross section & gentle longitudinal arch.
function createPetalGeometry(archHeight = 0.15, tipDroop = 0.05, cupDepth = 0.085, widthScale = 0.24, uSegs = 7, vSegs = 4) {
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let i = 0; i <= uSegs; i++) {
    const u = i / uSegs;
    const halfW = widthScale * Math.sin(Math.PI * Math.pow(u, 0.78)) * (1.0 - 0.14 * u);
    const centerY = archHeight * Math.sin(Math.PI * Math.pow(u, 0.88)) - tipDroop * u * u;
    for (let j = 0; j <= vSegs; j++) {
      const v = (j / vSegs) * 2 - 1;
      const x = v * halfW;
      const y = centerY + cupDepth * v * v * Math.sin(Math.PI * u);
      positions.push(x, y, u);
      uvs.push((v + 1) * 0.5, u);
    }
  }

  const row = vSegs + 1;
  for (let i = 0; i < uSegs; i++) {
    for (let j = 0; j < vSegs; j++) {
      const a = i * row + j;
      const b = (i + 1) * row + j;
      const c = (i + 1) * row + j + 1;
      const d = i * row + j + 1;
      indices.push(a, b, d, b, c, d);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

// ---------------------------------------------------------------------------
// True-3D botanical geometry builders (zero alphaTest / zero alphaMap cards)
// ---------------------------------------------------------------------------
function createGeometryAccumulator() {
  return { positions: [], normals: [], uvs: [], colors: [], indices: [] };
}

function appendGeometryToAccumulator(acc, geo) {
  const pos = geo.getAttribute('position');
  const norm = geo.getAttribute('normal');
  const uv = geo.getAttribute('uv');
  const col = geo.getAttribute('color');
  const index = geo.getIndex();
  const base = acc.positions.length / 3;
  for (let i = 0; i < pos.count; i++) {
    acc.positions.push(pos.getX(i), pos.getY(i), pos.getZ(i));
    acc.normals.push(norm ? norm.getX(i) : 0, norm ? norm.getY(i) : 1, norm ? norm.getZ(i) : 0);
    acc.uvs.push(uv ? uv.getX(i) : 0, uv ? uv.getY(i) : 0);
    if (col) acc.colors.push(col.getX(i), col.getY(i), col.getZ(i));
    else acc.colors.push(1, 1, 1);
  }
  if (index) {
    for (let i = 0; i < index.count; i++) acc.indices.push(index.getX(i) + base);
  } else {
    for (let i = 0; i < pos.count; i++) acc.indices.push(base + i);
  }
}

function finalizeAccumulatedGeometry(acc) {
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(acc.positions, 3));
  geo.setAttribute('normal', new THREE.Float32BufferAttribute(acc.normals, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(acc.uvs, 2));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(acc.colors, 3));
  geo.setIndex(acc.indices);
  geo.computeBoundingSphere();
  return geo;
}

// Adds a smooth parametric (u along length, vn in [-1, 1] across width) 3D sheet with
// soft wrapped normals blended toward hintFn so petals/leaves never shade like hard facets.
function addParametricGrid(acc, uSegs, vSegs, pointFn, hintFn, colorFn, blendHint = 0.28) {
  const rows = uSegs + 1;
  const cols = vSegs + 1;
  const pts = [];
  const hints = [];
  const uvsLocal = [];
  for (let r = 0; r < rows; r++) {
    const u = r / uSegs;
    for (let c = 0; c < cols; c++) {
      const vn = (c / vSegs) * 2 - 1;
      pts.push(pointFn(u, vn));
      hints.push(hintFn(u, vn).normalize());
      uvsLocal.push((vn + 1) * 0.5, u);
    }
  }

  const base = acc.positions.length / 3;
  const tmpA = new THREE.Vector3();
  const tmpB = new THREE.Vector3();
  const n = new THREE.Vector3();
  const col = new THREE.Color();
  for (let r = 0; r < rows; r++) {
    const r0 = Math.max(0, r - 1);
    const r1 = Math.min(rows - 1, r + 1);
    for (let c = 0; c < cols; c++) {
      const c0 = Math.max(0, c - 1);
      const c1 = Math.min(cols - 1, c + 1);
      tmpA.subVectors(pts[r1 * cols + c], pts[r0 * cols + c]);
      tmpB.subVectors(pts[r * cols + c1], pts[r * cols + c0]);
      n.crossVectors(tmpA, tmpB);
      const h = hints[r * cols + c];
      if (n.dot(h) < 0) n.negate();
      if (n.lengthSq() < 1e-10) n.copy(h);
      n.normalize().lerp(h, blendHint).normalize();
      const p = pts[r * cols + c];
      acc.positions.push(p.x, p.y, p.z);
      acc.normals.push(n.x, n.y, n.z);
      acc.uvs.push(uvsLocal[(r * cols + c) * 2], uvsLocal[(r * cols + c) * 2 + 1]);
      colorFn(r / uSegs, (c / vSegs) * 2 - 1, col);
      acc.colors.push(col.r, col.g, col.b);
    }
  }

  for (let r = 0; r < uSegs; r++) {
    for (let c = 0; c < vSegs; c++) {
      const a = r * cols + c;
      const b = a + 1;
      const c1 = a + cols;
      const d = c1 + 1;
      tmpA.subVectors(pts[b], pts[a]);
      tmpB.subVectors(pts[c1], pts[a]);
      const orient = tmpA.cross(tmpB).dot(hints[a]);
      if (orient >= 0) {
        acc.indices.push(base + a, base + b, base + d, base + a, base + d, base + c1);
      } else {
        acc.indices.push(base + a, base + c1, base + d, base + a, base + d, base + b);
      }
    }
  }
}

function addOrientedTriangle(acc, p0, p1, p2, hint, col0, col1, col2) {
  const e1 = new THREE.Vector3().subVectors(p1, p0);
  const e2 = new THREE.Vector3().subVectors(p2, p0);
  const n = new THREE.Vector3().crossVectors(e1, e2).normalize();
  const flip = n.dot(hint) < 0;
  if (flip) n.negate();
  const base = acc.positions.length / 3;
  const verts = flip ? [p0, p2, p1] : [p0, p1, p2];
  const cols = flip ? [col0, col2, col1] : [col0, col1, col2];
  for (let i = 0; i < 3; i++) {
    acc.positions.push(verts[i].x, verts[i].y, verts[i].z);
    acc.normals.push(n.x, n.y, n.z);
    acc.uvs.push(i === 0 ? 0.5 : i === 1 ? 0 : 1, i === 0 ? 0 : i === 1 ? 0.45 : 1);
    acc.colors.push(cols[i].r, cols[i].g, cols[i].b);
  }
  acc.indices.push(base, base + 1, base + 2);
}

// Two distinct true-3D hanging willow twig geometries (local origin at attachment, hanging to y ~ -1).
function createSculptedWillowTwigGeometry(variantIndex) {
  const rand = mulberry32(variantIndex === 0 ? 731901 : 918273);
  const rr = (a, b) => a + rand() * (b - a);
  const acc = createGeometryAccumulator();
  const curveSign = variantIndex === 0 ? 1 : -1;

  // Slender curving pale-olive stem with gentle natural S-curve (local y = 0 at attachment to -1 at tip).
  const stemControl = [
    new THREE.Vector3(0, 0, 0),
    new THREE.Vector3(0.022 * curveSign, -0.3, 0.016),
    new THREE.Vector3(-0.026 * curveSign, -0.64, -0.018),
    new THREE.Vector3(0.032 * curveSign, -1.0, 0.008),
  ];
  const stemCurve = new THREE.CatmullRomCurve3(stemControl, false, 'centripetal');
  const stemSamples = [];
  for (let i = 0; i <= 8; i++) stemSamples.push(stemCurve.getPointAt(i / 8));
  const stemGeo = createTaperedTube(stemSamples, 0.0034, 0.0009, 16, 5, 1.2, 0.022).geo;
  const stemBaseC = new THREE.Color('#788f4e');
  const stemTipC = new THREE.Color('#b0c472');
  setColorOnGeometry(stemGeo, (x, y, z, c) => {
    c.copy(stemBaseC).lerp(stemTipC, THREE.MathUtils.clamp(-y, 0, 1));
  });
  appendGeometryToAccumulator(acc, stemGeo);

  const leafCount = variantIndex === 0 ? 27 : 30; // within 22-30 alternating leaves per twig
  const deepSage = new THREE.Color('#2d5b33');
  const midSage = new THREE.Color('#568c3c');
  const midWarm = new THREE.Color('#7aad45');
  const sunTip = new THREE.Color('#c4de68');
  const midribC = new THREE.Color('#d2e889');
  const upVec = new THREE.Vector3(0, 1, 0);

  for (let i = 0; i < leafCount; i++) {
    const frac = i / (leafCount - 1);
    const t = 0.055 + frac * 0.915 + rr(-0.004, 0.004);
    const tc = THREE.MathUtils.clamp(t, 0.04, 0.985);
    const origin = stemCurve.getPointAt(tc);
    const stemT = stemCurve.getTangentAt(tc).normalize();

    // Alternating left/right distichous phyllotaxis along a gently twisting stem.
    const az = (i % 2 === 0 ? 0 : Math.PI) + i * 0.52 + variantIndex * 1.15 + rr(-0.22, 0.22);
    const hOut = new THREE.Vector3(Math.cos(az), 0, Math.sin(az));
    hOut.addScaledVector(stemT, -hOut.dot(stemT)).normalize();

    // Fountain-like outward arch (35-58 deg from stem) with softly drooping leaf tips.
    const spread = THREE.MathUtils.clamp(rr(0.62, 1.0) + (1 - t) * 0.08, 0.5, 1.15);
    const dir0 = stemT.clone().multiplyScalar(Math.cos(spread)).addScaledVector(hOut, Math.sin(spread)).normalize();
    let widthAxis = new THREE.Vector3().crossVectors(dir0, upVec);
    if (widthAxis.lengthSq() < 1e-6) widthAxis.set(1, 0, 0);
    widthAxis.normalize();
    const roll = rr(-0.34, 0.34);
    const normalAxis = new THREE.Vector3().crossVectors(widthAxis, dir0).normalize();
    if (normalAxis.y < 0) normalAxis.negate();
    const rolledSide = widthAxis.clone().multiplyScalar(Math.cos(roll)).addScaledVector(normalAxis, Math.sin(roll)).normalize();
    const rolledNormal = normalAxis.clone().multiplyScalar(Math.cos(roll)).addScaledVector(widthAxis, -Math.sin(roll)).normalize();

    const len = rr(0.088, 0.112) * (0.86 + 0.14 * Math.sin(Math.PI * frac));
    const halfW = rr(0.0098, 0.0122);
    const droopBend = rr(0.34, 0.62);
    const fold = rr(0.2, 0.34);

    const cBase = deepSage.clone().lerp(midSage, rr(0, 0.4));
    const cMid = midSage.clone().lerp(midWarm, rr(0.1, 0.85));
    const cTip = sunTip.clone().multiplyScalar(rr(0.92, 1.06));
    const basePt = origin.clone().addScaledVector(dir0, 0.002);

    addParametricGrid(
      acc,
      5,
      2,
      (u, vn) => {
        const wProf = Math.pow(Math.max(0, Math.sin(Math.PI * Math.pow(u, 0.62))), 0.85) * (1 - 0.1 * u);
        const p = basePt.clone().addScaledVector(dir0, len * u);
        p.y -= len * droopBend * u * u;
        p.addScaledVector(rolledSide, vn * halfW * wProf);
        p.addScaledVector(rolledNormal, fold * Math.abs(vn) * halfW * wProf);
        return p;
      },
      () => rolledNormal,
      (u, vn, c) => {
        if (u < 0.38) c.copy(cBase).lerp(cMid, u / 0.38);
        else c.copy(cMid).lerp(cTip, (u - 0.38) / 0.62);
        const midrib = Math.max(0, 1 - Math.abs(vn) * 5.0) * (1 - 0.45 * u);
        c.lerp(midribC, midrib * 0.26);
      },
      0.38
    );
  }

  return finalizeAccumulatedGeometry(acc);
}

// Sculpted single tiny 3D beard filament (open-base triangular bristle rooted inside petal surface).
function addBeardFilament(acc, basePos, dir, normalSide, length, radius, cBase, cTip) {
  const d = dir.clone().normalize();
  const s = normalSide.clone().normalize();
  const side2 = new THREE.Vector3().crossVectors(d, s).normalize();
  const p0 = basePos.clone().addScaledVector(s, radius);
  const p1 = basePos.clone().addScaledVector(s, -radius * 0.5).addScaledVector(side2, radius * 0.86);
  const p2 = basePos.clone().addScaledVector(s, -radius * 0.5).addScaledVector(side2, -radius * 0.86);
  const tip = basePos.clone().addScaledVector(d, length);
  addOrientedTriangle(acc, p0, p1, tip, d.clone().addScaledVector(s, 0.8), cBase, cBase, cTip);
  addOrientedTriangle(acc, p1, p2, tip, d, cBase, cBase, cTip);
  addOrientedTriangle(acc, p2, p0, tip, d.clone().sub(s), cBase, cBase, cTip);
}

// Smooth Bezier point & derivative in local (z, y) petal plane.
function bezierZY(p0, p1, p2, p3, u) {
  const v = 1 - u;
  const z = v * v * v * p0[0] + 3 * v * v * u * p1[0] + 3 * v * u * u * p2[0] + u * u * u * p3[0];
  const y = v * v * v * p0[1] + 3 * v * v * u * p1[1] + 3 * v * u * u * p2[1] + u * u * u * p3[1];
  const dz = 3 * v * v * (p1[0] - p0[0]) + 6 * v * u * (p2[0] - p1[0]) + 3 * u * u * (p3[0] - p2[0]);
  const dy = 3 * v * v * (p1[1] - p0[1]) + 6 * v * u * (p2[1] - p1[1]) + 3 * u * u * (p3[1] - p2[1]);
  return { z, y, dz, dy };
}

// Refined multi-petal Iris germanica / Iris pseudacorus blossom:
// 3 arching outer falls + 3 ruffled upright standards + 3 petaloid style branches +
// golden 3D beard bristles, veined/lavender-rimmed vertex colours, ovary & spathe bracts.
function createIrisBloomGeometry(palette) {
  const rand = mulberry32(palette.seed || 5150);
  const rr = (a, b) => a + rand() * (b - a);
  const acc = createGeometryAccumulator();

  const cStandard = new THREE.Color(palette.standard);
  const cStandardTip = new THREE.Color(palette.standardTip);
  const cFall = new THREE.Color(palette.fall);
  const cFallDeep = new THREE.Color(palette.fallDeep);
  const cRim = new THREE.Color(palette.rim);
  const cThroat = new THREE.Color(palette.throat);
  const cBeard = new THREE.Color(palette.beard);
  const cBeardTip = new THREE.Color(palette.beardTip);
  const cVein = new THREE.Color(palette.vein);
  const cStyle = new THREE.Color(palette.style);
  const cSepal = new THREE.Color('#466b36');

  const smooth = (a, b, x) => {
    const t = THREE.MathUtils.clamp((x - a) / (b - a), 0, 1);
    return t * t * (3 - 2 * t);
  };

  // Smooth obovate/spatulate iris paddle width profile (narrow claw, broad rounded blade, zero sharp corners).
  const paddleProfile = (u) => {
    // Narrow claw -> broad obovate blade -> smooth semi-elliptical rounded tip (no pointy corners or flat chord).
    const haft = 0.2 + 0.8 * smooth(0.0, 0.3, u);
    const tipT = Math.max(0, (u - 0.44) / 0.56);
    const roundedLip = Math.cos(tipT * Math.PI * 0.425); // smooth convex cosine cap -> broad rounded spoon lip (never a spear point)
    return haft * roundedLip;
  };

  // Arc-length centreline from inclination angle theta(u) measured from +Y toward +Z.
  // Guarantees exact perpendicular normal N = (0, sinT, -cosT) and smooth controllable curvature.
  const sweepCentreline = (thetaFn, len, u) => {
    // Uniform arc-length integration over [0, u] so petal rows space evenly along the curve.
    const n = Math.max(4, Math.ceil(u * 36));
    const h = u / n;
    let y = 0, z = 0;
    for (let k = 0; k < n; k++) {
      const th = thetaFn((k + 0.5) * h);
      y += Math.cos(th) * h * len;
      z += Math.sin(th) * h * len;
    }
    const th = thetaFn(Math.max(1e-4, u));
    const ty = Math.cos(th), tz = Math.sin(th);
    // For arching falls (theta >= ~80 deg), outer/skyward normal is (0, sinT, -cosT).
    return { y, z, ty, tz, ny: tz, nz: -ty, th };
  };

  const fallLen = 0.088;
  const stdLen = 0.064;
  const m = new THREE.Matrix4();

  const transformLocalPetal = (localAcc, az) => {
    m.makeRotationY(az);
    for (let i = 0; i < localAcc.positions.length; i += 3) {
      const v = new THREE.Vector3(localAcc.positions[i], localAcc.positions[i + 1], localAcc.positions[i + 2]).applyMatrix4(m);
      const n = new THREE.Vector3(localAcc.normals[i], localAcc.normals[i + 1], localAcc.normals[i + 2]).transformDirection(m);
      localAcc.positions[i] = v.x; localAcc.positions[i + 1] = v.y; localAcc.positions[i + 2] = v.z;
      localAcc.normals[i] = n.x; localAcc.normals[i + 1] = n.y; localAcc.normals[i + 2] = n.z;
    }
    appendGeometryToAccumulator(acc, finalizeAccumulatedGeometry(localAcc));
  };

  // --- 3 gracefully arching outer falls (broad obovate landing platforms cascading out & softly down) ---
  for (let k = 0; k < 3; k++) {
    const az = (k / 3) * Math.PI * 2;
    const maxW = 0.36 * rr(0.96, 1.05);
    const camber = 0.045;
    const ruffle = 0.010;
    const phase = rr(0, Math.PI * 2);
    const localAcc = createGeometryAccumulator();
    // theta rises from 0.68 rad (39 deg out from vertical) to 1.98 rad (113 deg -> gently drooping past horizontal)
    const thetaFn = (u) => 0.6 + 1.52 * Math.pow(u, 0.92);

    addParametricGrid(
      localAcc,
      14,
      8,
      (u, vn) => {
        const sw = sweepCentreline(thetaFn, fallLen, u);
        const marginWave = 1 + 0.03 * Math.sin(u * 20 + phase) * Math.pow(Math.abs(vn), 1.4);
        const cornerR = 1 - 0.2 * smooth(0.5, 1.0, u) * vn * vn;
        const hw = maxW * paddleProfile(u) * cornerR * marginWave * fallLen;
        const beardMask = Math.max(0, 1 - Math.abs(vn) / 0.24) * smooth(0.08, 0.15, u) * (1 - smooth(0.44, 0.54, u));
        const lift = camber * vn * vn * fallLen * Math.sin(Math.PI * Math.min(1, u * 0.96)) +
          ruffle * fallLen * Math.sin(u * 17 + phase + vn * 1.5) * Math.pow(Math.abs(vn), 1.8) * smooth(0.2, 0.5, u) +
          0.014 * fallLen * beardMask + 0.018 * fallLen * Math.pow(u, 4);
        return new THREE.Vector3(vn * hw, sw.y + sw.ny * lift, sw.z + sw.nz * lift);
      },
      (u) => {
        const sw = sweepCentreline(thetaFn, fallLen, u);
        return new THREE.Vector3(0, sw.ny, sw.nz);
      },
      (u, vn, c) => {
        c.copy(cFallDeep).lerp(cFall, smooth(0.06, 0.36, u));
        const vein = Math.pow(0.5 + 0.5 * Math.cos(vn * 22 / (0.35 + u) + u * 3.0), 8.0) *
          smooth(0.14, 0.3, u) * (1 - smooth(0.52, 0.88, u));
        c.lerp(cVein, vein * 0.26);
        const edge = smooth(0.78, 1.0, Math.abs(vn));
        c.lerp(cRim, edge * 0.28);
        const beardBand = Math.max(0, 1 - Math.abs(vn) / 0.23) * smooth(0.08, 0.14, u) * (1 - smooth(0.42, 0.52, u));
        c.lerp(cBeard, beardBand * 0.88);
      },
      0.22
    );

    // Raised velvety golden beard cushion: dense short bristles (never long spiky hairs)
    for (let b = 0; b < 60; b++) {
      const colIdx = b % 12;
      const laneIdx = Math.floor(b / 12) - 2;
      const u = 0.13 + (colIdx / 11) * 0.33 + rr(-0.006, 0.006);
      const vn = laneIdx * 0.04 + rr(-0.008, 0.008);
      const sw = sweepCentreline(thetaFn, fallLen, u);
      const hw = maxW * paddleProfile(u) * fallLen;
      const lift = camber * vn * vn * fallLen * Math.sin(Math.PI * Math.min(1, u * 0.96)) + 0.014 * fallLen;
      const pos = new THREE.Vector3(vn * hw, sw.y + sw.ny * lift, sw.z + sw.nz * lift);
      const dir = new THREE.Vector3(0, sw.ny, sw.nz).multiplyScalar(0.85).add(new THREE.Vector3(0, sw.ty, sw.tz).multiplyScalar(0.5)).normalize();
      addBeardFilament(localAcc, pos, dir, new THREE.Vector3(1, 0, 0), fallLen * rr(0.028, 0.04), fallLen * 0.0062, cBeard, cBeardTip);
    }

    transformLocalPetal(localAcc, az);
  }

  // --- 3 upright ruffled inner standards: slender claw then open flaring rounded fan (never closing into a cup) ---
  for (let k = 0; k < 3; k++) {
    const az = (k / 3) * Math.PI * 2 + Math.PI / 3;
    const maxW = 0.44 * rr(0.96, 1.05);
    const cupInward = -0.045;
    const ruffle = 0.016;
    const phase = rr(0, Math.PI * 2);
    const localAcc = createGeometryAccumulator();
    // theta from 0.20 rad (11 deg) to 0.64 rad (37 deg outward lean): upright flaring fan
    const thetaFn = (u) => 0.18 + 0.3 * Math.pow(u, 1.2);

    addParametricGrid(
      localAcc,
      12,
      8,
      (u, vn) => {
        const sw = sweepCentreline(thetaFn, stdLen, u);
        // For standards, outer (camera-facing) normal perpendicular to tangent is (0, -sinT, cosT) -> nz = +cosT
        const onY = -sw.tz, onZ = sw.ty;
        const marginWave = 1 + 0.05 * Math.sin(u * 19 + phase) * Math.pow(Math.abs(vn), 1.3);
        const cornerR = 1 - 0.22 * smooth(0.5, 1.0, u) * vn * vn;
        const hw = maxW * paddleProfile(u) * cornerR * marginWave * stdLen;
        const lift = cupInward * vn * vn * stdLen * Math.sin(Math.PI * Math.min(1, u)) +
          ruffle * stdLen * Math.sin(u * 19 + phase + vn * 2.1) * Math.pow(Math.abs(vn), 1.7) * smooth(0.16, 0.45, u) +
          0.022 * stdLen * Math.pow(u, 4);
        return new THREE.Vector3(vn * hw, sw.y + onY * lift, sw.z + onZ * lift);
      },
      (u) => {
        const sw = sweepCentreline(thetaFn, stdLen, u);
        return new THREE.Vector3(0, -sw.tz * 0.35 + 0.42, sw.ty).normalize();
      },
      (u, vn, c) => {
        c.copy(cStandard).lerp(cStandardTip, smooth(0.32, 1.0, u) * 0.58);
        const innerWarm = (1 - smooth(0.0, 0.3, u)) * Math.max(0, 1 - Math.abs(vn));
        c.lerp(cThroat, innerWarm * 0.42);
        const edge = smooth(0.7, 1.0, Math.abs(vn));
        c.lerp(cStandardTip, edge * 0.32);
      },
      0.24
    );

    transformLocalPetal(localAcc, az);
  }

  // --- 3 petaloid style branches arching over the fall hafts + delicate crests ---
  for (let k = 0; k < 3; k++) {
    const az = (k / 3) * Math.PI * 2;
    const g = new THREE.BufferGeometry();
    const sAcc = createGeometryAccumulator();
    addParametricGrid(
      sAcc,
      6,
      2,
      (u, vn) => {
        const bz = bezierZY([0, 0], [0.24, 0.24], [0.58, 0.23], [0.86, 0.04], u);
        const hw = 0.19 * Math.pow(Math.sin(Math.PI * (0.12 + 0.86 * u)), 0.45) * (1 + 0.1 * vn * u);
        const tanLen = Math.hypot(bz.dy, bz.dz) || 1;
        const ny = bz.dz / tanLen, nz = -bz.dy / tanLen;
        const lift = 0.08 * vn * vn * Math.sin(Math.PI * u);
        return new THREE.Vector3(vn * hw, 0.004 + bz.y + ny * lift, bz.z + nz * lift).multiplyScalar(0.058);
      },
      (u) => {
        const bz = bezierZY([0, 0], [0.24, 0.24], [0.58, 0.23], [0.86, 0.04], u);
        return new THREE.Vector3(0, bz.dz, -bz.dy);
      },
      (u, vn, c) => {
        c.copy(cStyle).lerp(cThroat, (1 - smooth(0, 0.35, u)) * 0.35);
        c.lerp(cStandardTip, smooth(0.65, 1, u) * 0.3);
      },
      0.3
    );
    g.setAttribute('position', new THREE.Float32BufferAttribute(sAcc.positions, 3));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(sAcc.normals, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(sAcc.colors, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(sAcc.uvs, 2));
    g.setIndex(sAcc.indices);
    g.rotateY(az);
    appendGeometryToAccumulator(acc, g);
  }

  // --- Perianth tube, green ovary & protective spathe bracts ---
  const ovary = new THREE.CylinderGeometry(0.0055, 0.0038, 0.013, 8, 1);
  ovary.translate(0, -0.004, 0);
  setColorOnGeometry(ovary, (x, y, z, c) => c.copy(cSepal).lerp(cStandard, 0.22));
  appendGeometryToAccumulator(acc, ovary);

  for (let k = 0; k < 2; k++) {
    const bract = new THREE.ConeGeometry(0.0045, 0.024, 5);
    bract.translate(0, -0.006, 0.004);
    bract.rotateX(-0.28);
    bract.rotateY(k * Math.PI + 0.4);
    setColorOnGeometry(bract, (x, y, z, c) => c.copy(cSepal));
    appendGeometryToAccumulator(acc, bract);
  }

  return finalizeAccumulatedGeometry(acc);
}

function createContactShadowTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 64;
  const ctx = canvas.getContext('2d');
  const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
  // Soft meniscus band hugging the pad rim (rim sits at r ~= 0.935 of disc) and feathering to zero.
  g.addColorStop(0.0, 'rgba(255,255,255,0.16)');
  g.addColorStop(0.55, 'rgba(255,255,255,0.2)');
  g.addColorStop(0.82, 'rgba(255,255,255,0.32)');
  g.addColorStop(0.92, 'rgba(255,255,255,0.28)');
  g.addColorStop(0.97, 'rgba(255,255,255,0.09)');
  g.addColorStop(1.0, 'rgba(255,255,255,0.0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 64, 64);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.NoColorSpace;
  tex.needsUpdate = true;
  return tex;
}

// True-3D feathery botanical crown lobe: 7 radiating branchlets of folded ovate leaves,
// vertex-coloured cool sage-green interior to warm sunlit chartreuse tips, soft volumetric normals.
function createFeatheryCanopyLobeGeometry(seed) {
  const rand = mulberry32(seed);
  const rr = (a, b) => a + rand() * (b - a);
  const acc = createGeometryAccumulator();
  const cCoolBase = new THREE.Color('#1f4d2c');   // cool deep emerald-sage interior
  const cMidGreen = new THREE.Color('#4d8a39');    // lush foliage green
  const cWarmTip = new THREE.Color('#a9d158');     // warm sunlit chartreuse leaflet tips
  const cRib = new THREE.Color('#7aa848');
  const tmpColor = new THREE.Color();
  const up = new THREE.Vector3(0, 1, 0);
  const frondCount = 10;

  // 10 compound feathery fronds radiating from a compact core: each frond has 9 overlapping ovate leaflets.
  for (let b = 0; b < frondCount; b++) {
    const yy = 0.78 - (b / (frondCount - 1)) * 1.56;
    const rrXZ = Math.sqrt(Math.max(0.06, 1 - yy * yy));
    const az = b * 2.39996 + rr(-0.16, 0.16);
    const frondDir = new THREE.Vector3(Math.cos(az) * rrXZ, yy * 0.72, Math.sin(az) * rrXZ).normalize();
    const frondLen = rr(0.58, 0.78);
    let lat = new THREE.Vector3().crossVectors(frondDir, up);
    if (lat.lengthSq() < 1e-5) lat.set(1, 0, 0);
    lat.normalize();
    // Frond normal points generally skyward/outward for botanical sunlit shading.
    const frondNormal = new THREE.Vector3().crossVectors(lat, frondDir).normalize();
    if (frondNormal.y < 0) frondNormal.negate();

    for (let j = 0; j < 9; j++) {
      const isTerminal = j === 8;
      const s = isTerminal ? 1.0 : 0.16 + (j / 8) * 0.8;
      const side = j % 2 === 0 ? 1 : -1;
      const origin = frondDir.clone().multiplyScalar(frondLen * s);
      const spreadDir = isTerminal
        ? frondDir.clone()
        : frondDir.clone().multiplyScalar(0.68).addScaledVector(lat, side * 0.74).addScaledVector(frondNormal, rr(-0.06, 0.12)).normalize();
      // Overlapping broad ovate leaflets create high leaf-area coverage (no see-through lace crowns).
      const leafLen = rr(0.31, 0.39) * (isTerminal ? 1.05 : 1 - 0.12 * s);
      const hw = leafLen * rr(0.31, 0.37);
      const radialOut = origin.clone().normalize();
      const nRef = frondNormal.clone().multiplyScalar(0.72).addScaledVector(radialOut, 0.28).addScaledVector(up, 0.18);
      nRef.addScaledVector(spreadDir, -nRef.dot(spreadDir));
      if (nRef.lengthSq() < 1e-5) nRef.set(0, 1, 0);
      nRef.normalize();
      const bladeB = new THREE.Vector3().crossVectors(nRef, spreadDir).normalize();

      const tipDrop = frondNormal.clone().multiplyScalar(-leafLen * 0.06);
      const p0 = origin.clone();
      const p1 = origin.clone().addScaledVector(spreadDir, leafLen * 0.38).addScaledVector(bladeB, -hw).addScaledVector(nRef, hw * 0.16);
      const p2 = origin.clone().addScaledVector(spreadDir, leafLen * 0.42).addScaledVector(nRef, hw * 0.08);
      const p3 = origin.clone().addScaledVector(spreadDir, leafLen * 0.38).addScaledVector(bladeB, hw).addScaledVector(nRef, hw * 0.16);
      const p4 = origin.clone().addScaledVector(spreadDir, leafLen).add(tipDrop);
      const verts = [p0, p1, p2, p3, p4];
      const us = [0, 0.38, 0.42, 0.38, 1];
      const vns = [0, -1, 0, 1, 0];
      const base = acc.positions.length / 3;

      for (let v = 0; v < 5; v++) {
        const p = verts[v];
        const outN = frondNormal.clone().lerp(p.clone().normalize(), 0.32).normalize();
        acc.positions.push(p.x, p.y, p.z);
        acc.normals.push(outN.x, outN.y, outN.z);
        acc.uvs.push((vns[v] + 1) * 0.5, us[v]);
        // Cooler interior/lower leaflets, warmer golden-chartreuse outer & upper leaflet tips.
        const hLocal = THREE.MathUtils.clamp((p.y + 0.72) / 1.44, 0, 1);
        const radLocal = THREE.MathUtils.clamp(p.length() / 0.95, 0, 1);
        const shade = THREE.MathUtils.clamp(hLocal * 0.48 + radLocal * 0.3 + us[v] * 0.26 - 0.08, 0, 1);
        if (shade < 0.45) tmpColor.copy(cCoolBase).lerp(cMidGreen, shade / 0.45);
        else tmpColor.copy(cMidGreen).lerp(cWarmTip, (shade - 0.45) / 0.55);
        if (v === 2) tmpColor.lerp(cRib, 0.22);
        acc.colors.push(tmpColor.r, tmpColor.g, tmpColor.b);
      }

      const e1 = new THREE.Vector3().subVectors(p1, p0);
      const e2 = new THREE.Vector3().subVectors(p2, p0);
      const orient = e1.cross(e2).dot(nRef) >= 0;
      const tris = orient
        ? [[0, 1, 2], [1, 4, 2], [4, 3, 2], [3, 0, 2]]
        : [[0, 2, 1], [1, 2, 4], [4, 2, 3], [3, 2, 0]];
      for (const t of tris) acc.indices.push(base + t[0], base + t[1], base + t[2]);
    }
  }

  return finalizeAccumulatedGeometry(acc);
}

// Exact mirror of bridge.js bank heightfield so meadow roots sit in soil, never float or sink.
const FLORA_BANK_PROFILE = [
  [-2.3, -1.48], [-1.1, -0.86], [0.0, -0.06], [0.45, 0.12], [1.5, 0.165],
  [2.6, 0.18], [4.5, 0.31], [8.0, 0.64], [14.0, 0.95],
];
const FLORA_WILLOW_SEATS = [
  [-8.65, 1.55, 0.08, 1.45], [8.8, 1.15, 0.08, 1.45], [-7.9, -10.8, 0.30, 1.35],
  [8.05, -11.05, 0.30, 1.35], [-4.4, -14.1, 0.50, 1.6],
];

function floraHash2(ix, iz) {
  let h = (ix * 374761393 + iz * 668265263) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

function floraNoise2(x, z) {
  const ix = Math.floor(x), iz = Math.floor(z);
  const fx = x - ix, fz = z - iz;
  const ux = fx * fx * (3 - 2 * fx), uz = fz * fz * (3 - 2 * fz);
  const a = floraHash2(ix, iz), b = floraHash2(ix + 1, iz);
  const c = floraHash2(ix, iz + 1), d = floraHash2(ix + 1, iz + 1);
  return (a + (b - a) * ux + (c - a) * uz + (a - b - c + d) * ux * uz) * 2 - 1;
}

function sampleFloraBankHeight(x, z) {
  const clampN = (v, a, b) => Math.max(a, Math.min(b, v));
  const smooth = (a, b, v) => {
    const t = clampN((v - a) / (b - a), 0, 1);
    return t * t * (3 - 2 * t);
  };
  const lerpN = (a, b, t) => a + (b - a) * t;
  const leftShore = -6.28 + 0.32 * Math.sin(z * 0.37 + 0.6) + 0.17 * Math.sin(z * 0.91 + 1.7);
  const rightShore = 6.28 + 0.31 * Math.sin(z * 0.41 + 2.1) + 0.18 * Math.sin(z * 0.87 + 0.4);
  const farShore = -8.78 + 0.46 * Math.sin(x * 0.28 + 0.4) + 0.24 * Math.sin(x * 0.73 + 2.2);
  const dEff = Math.max(leftShore - x, x - rightShore, farShore - z);
  let h = FLORA_BANK_PROFILE[0][1];
  if (dEff > FLORA_BANK_PROFILE[0][0]) {
    h = FLORA_BANK_PROFILE[FLORA_BANK_PROFILE.length - 1][1];
    for (let i = 0; i < FLORA_BANK_PROFILE.length - 1; i++) {
      const [d0, y0] = FLORA_BANK_PROFILE[i];
      const [d1, y1] = FLORA_BANK_PROFILE[i + 1];
      if (dEff <= d1) {
        h = lerpN(y0, y1, smooth(d0, d1, dEff));
        break;
      }
    }
  }
  let undul = 0, amp = 0.5, freq = 1, norm = 0;
  for (let o = 0; o < 3; o++) {
    undul += floraNoise2((x * 0.36 + 11.3) * freq, (z * 0.36 - 4.7) * freq) * amp;
    norm += amp; amp *= 0.5; freq *= 2.03;
  }
  undul = (undul / norm) * 0.14 + floraNoise2(x * 1.35, z * 1.35) * 0.028;
  h += undul * smooth(0.25, 1.8, dEff);

  const pathZ = Math.exp(-Math.pow((z + 4.2) / 1.05, 2));
  const pathX = smooth(9.6, 7.3, Math.abs(x)) * smooth(6.2, 6.85, Math.abs(x));
  const pathMask = pathZ * pathX;
  const pathH = 0.235 + Math.max(0, Math.abs(x) - 6.85) * 0.028;
  h = lerpN(h, pathH, pathMask * 0.9);

  for (const [tx, tz, targetH, radius] of FLORA_WILLOW_SEATS) {
    const d2 = (x - tx) * (x - tx) + (z - tz) * (z - tz);
    const w = Math.exp(-d2 / (radius * radius)) * 0.88;
    h = lerpN(h, targetH, w);
  }
  return h;
}

// Multi-segment (5 vertical segments) curved, arching, finely pointed blade with mossy root AO.
function createCurvedGrassBladeGeometry(halfWidth = 0.025, arch = 0.36) {
  const segments = 5;
  const positions = [];
  const uvs = [];
  const colors = [];
  const indices = [];
  const rootC = new THREE.Color(0.24, 0.3, 0.17);
  const midC = new THREE.Color(0.74, 0.86, 0.5);
  const tipC = new THREE.Color(1.16, 1.2, 0.86);
  const c = new THREE.Color();

  for (let i = 0; i < segments; i++) {
    const t = i / segments;
    const w = halfWidth * Math.pow(1 - t, 0.86);
    const y = t * (1 - 0.04 * t * t);
    const z = arch * Math.pow(t, 1.85);
    const sideSweep = 0.035 * t * t;
    if (t < 0.5) c.copy(rootC).lerp(midC, t * 2);
    else c.copy(midC).lerp(tipC, (t - 0.5) * 2);
    positions.push(-w + sideSweep, y, z, w + sideSweep, y, z);
    uvs.push(0, t, 1, t);
    colors.push(c.r, c.g, c.b, c.r, c.g, c.b);
  }
  positions.push(0.035, 1 - 0.04, arch);
  uvs.push(0.5, 1);
  colors.push(tipC.r, tipC.g, tipC.b);

  for (let i = 0; i < segments - 1; i++) {
    const a = i * 2;
    indices.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
  }
  const last = (segments - 1) * 2;
  const tipIdx = segments * 2;
  indices.push(last, tipIdx, last + 1);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  geo.computeBoundingSphere();
  return geo;
}

// Sculpted woodland fern frond: cubic-arched rachis + 30 paired lanceolate pinnae + terminal leaflet.
function createWoodlandFernGeometry() {
  const positions = [];
  const uvs = [];
  const colors = [];
  const indices = [];
  const p0 = new THREE.Vector3(0, 0, 0);
  const p1 = new THREE.Vector3(0, 0.82, 0.22);
  const p2 = new THREE.Vector3(0, 1.04, 0.82);
  const p3 = new THREE.Vector3(0, 0.38, 1.16);

  const pointAt = (s) => {
    const u = 1 - s;
    return new THREE.Vector3()
      .addScaledVector(p0, u * u * u)
      .addScaledVector(p1, 3 * u * u * s)
      .addScaledVector(p2, 3 * u * s * s)
      .addScaledVector(p3, s * s * s);
  };
  const tangentAt = (s) => {
    const u = 1 - s;
    return new THREE.Vector3()
      .addScaledVector(p1.clone().sub(p0), 3 * u * u)
      .addScaledVector(p2.clone().sub(p1), 6 * u * s)
      .addScaledVector(p3.clone().sub(p2), 3 * s * s)
      .normalize();
  };

  const rachisSegs = 12;
  for (let i = 0; i <= rachisSegs; i++) {
    const s = i / rachisSegs;
    const c = pointAt(s);
    const hw = 0.0052 * (1 - 0.82 * s);
    const shade = 0.58 + 0.38 * s;
    positions.push(c.x - hw, c.y, c.z, c.x + hw, c.y, c.z);
    uvs.push(0, s, 1, s);
    colors.push(0.56 * shade, 0.72 * shade, 0.3 * shade, 0.56 * shade, 0.72 * shade, 0.3 * shade);
  }
  for (let i = 0; i < rachisSegs; i++) {
    const a = i * 2;
    indices.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
  }

  const addPinna = (origin, dir, normal, length, width, tipBoost = 1) => {
    const widthDir = new THREE.Vector3().crossVectors(dir, normal).normalize();
    const base = positions.length / 3;
    const pts = [
      origin.clone(),
      origin.clone().addScaledVector(dir, length * 0.28).addScaledVector(widthDir, width * 0.95),
      origin.clone().addScaledVector(dir, length * 0.63).addScaledVector(widthDir, width * 0.58),
      origin.clone().addScaledVector(dir, length).add(new THREE.Vector3(0, -length * 0.06, 0)),
      origin.clone().addScaledVector(dir, length * 0.63).addScaledVector(widthDir, -width * 0.58),
      origin.clone().addScaledVector(dir, length * 0.28).addScaledVector(widthDir, -width * 0.95),
      origin.clone().addScaledVector(dir, length * 0.48).addScaledVector(normal, -length * 0.016),
    ];
    const baseCol = new THREE.Color(0.54, 0.66, 0.42);
    const tipCol = new THREE.Color(1.12 * tipBoost, 1.16 * tipBoost, 0.84 * tipBoost);
    const tmpC = new THREE.Color();
    for (let k = 0; k < 7; k++) {
      const p = pts[k];
      positions.push(p.x, p.y, p.z);
      const u = k === 0 ? 0 : k === 3 ? 1 : k === 6 ? 0.5 : k === 1 || k === 5 ? 0.28 : 0.63;
      uvs.push(k === 6 ? 0.5 : k === 1 || k === 2 ? 0 : 1, u);
      tmpC.copy(baseCol).lerp(tipCol, u);
      colors.push(tmpC.r, tmpC.g, tmpC.b);
    }
    indices.push(
      base, base + 1, base + 6,
      base + 1, base + 2, base + 6,
      base + 2, base + 3, base + 6,
      base + 3, base + 4, base + 6,
      base + 4, base + 5, base + 6,
      base + 5, base, base + 6
    );
  };

  for (let j = 0; j < 15; j++) {
    const s = 0.1 + (j / 14) * 0.82;
    const center = pointAt(s);
    const T = tangentAt(s);
    const N = new THREE.Vector3(0, -T.z, T.y).normalize();
    const envelope = Math.sin(Math.PI * Math.pow(Math.min(0.999, (s - 0.03) / 1.02), 0.82));
    const pinnaLen = (0.032 + 0.232 * Math.max(0, envelope)) * (1 - 0.12 * s);
    for (const sign of [-1, 1]) {
      const dir = new THREE.Vector3(sign * 0.88, T.y * 0.3 - 0.09, 0.32 + T.z * 0.14).normalize();
      addPinna(center, dir, N, pinnaLen, pinnaLen * 0.21, 0.96 + s * 0.08);
    }
  }
  const endT = tangentAt(0.96);
  addPinna(pointAt(0.93), endT, new THREE.Vector3(0, -endT.z, endT.y).normalize(), 0.135, 0.028, 1.08);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  geo.computeBoundingSphere();
  return geo;
}

// Shared botanical subsurface/translucency + calm GPU wind (also synced to customDepthMaterial).
// botanical = { lighting, transColor, transStrength, undersideColor, undersideMix, wrapStrength }
function addWindSway(material, windUniform, mode, cacheKey, botanical = null) {
  material.onBeforeCompile = (shader) => {
    if (mode !== 'still') {
      shader.uniforms.uWindTime = windUniform;
      shader.vertexShader = `uniform float uWindTime;\n` + shader.vertexShader;
      const windPrelude = `
        vec3 windAnchor = position;
        #ifdef USE_INSTANCING
          windAnchor = vec3(instanceMatrix[3].x, instanceMatrix[3].y, instanceMatrix[3].z);
        #endif
        float nearMask = smoothstep(-5.2, 0.5, windAnchor.z);
      `;
      let displacement = '';
      if (mode === 'frond') {
        // Serene willow whisper: 0.26 / 0.22 rad/s, <=0.014m sway, rock-solid behind Z = -5.2.
        displacement = windPrelude + `
          float hang = clamp(-position.y, 0.0, 1.2);
          float phase = windAnchor.x * 0.61 + windAnchor.z * 0.47 + windAnchor.y * 0.19;
          float gust = 0.72 + 0.28 * sin(uWindTime * 0.22 + windAnchor.x * 0.08);
          float sx = (sin(uWindTime * 0.26 + phase) * 0.014) * gust * nearMask;
          float sz = (cos(uWindTime * 0.26 + phase * 1.27) * 0.010) * gust * nearMask;
          transformed.x += sx * hang * hang;
          transformed.z += sz * hang * hang;
        `;
      } else if (mode === 'reed') {
        displacement = windPrelude + `
          float h = clamp(position.y, 0.0, 1.0);
          float bend = h * h;
          float phase = windAnchor.x * 1.31 + windAnchor.z * 0.93;
          transformed.x += sin(uWindTime * 0.28 + phase) * 0.008 * bend * nearMask;
          transformed.z += cos(uWindTime * 0.24 + phase * 1.2) * 0.005 * bend * nearMask;
        `;
      } else if (mode === 'grass') {
        displacement = windPrelude + `
          float h = clamp(position.y, 0.0, 1.0);
          float bend = pow(h, 1.65);
          transformed.z += sin(uWindTime * 0.26 - windAnchor.x * 0.42 + windAnchor.z * 0.58) * 0.008 * bend * nearMask;
          transformed.x += sin(uWindTime * 0.26 + windAnchor.x * 0.73 + windAnchor.z * 0.51) * 0.007 * bend * nearMask;
        `;
      } else if (mode === 'fern') {
        displacement = windPrelude + `
          float reach = clamp(position.z / 1.15, 0.0, 1.2);
          float bend = reach * reach;
          float phase = windAnchor.x * 0.83 + windAnchor.z * 0.67;
          transformed.x += sin(uWindTime * 0.25 + phase) * 0.008 * bend * nearMask;
          transformed.z += cos(uWindTime * 0.22 + phase * 1.3) * 0.006 * bend * nearMask;
        `;
      } else {
        displacement = windPrelude + `
          transformed.x += sin(uWindTime * 0.25 + position.x * 0.6 + position.y * 0.8) * 0.002 * nearMask;
          transformed.z += cos(uWindTime * 0.22 + position.z * 0.7) * 0.002 * nearMask;
        `;
      }
      shader.vertexShader = shader.vertexShader.replace(
        '#include <begin_vertex>',
        `#include <begin_vertex>\n${displacement}`
      );
    }

    if (botanical) {
      const skyU = botanical.lighting && botanical.lighting.skyUniforms;
      shader.uniforms.uBotSunDir = (skyU && skyU.uSunDir) || { value: new THREE.Vector3(-0.65, 0.5, 0.4).normalize() };
      shader.uniforms.uBotSunColor = (skyU && skyU.uSunColor) || { value: new THREE.Color(0xffdca8) };
      shader.uniforms.uBotMoonFactor = (skyU && skyU.uMoonFactor) || { value: 0 };
      shader.uniforms.uBotTransColor = { value: new THREE.Color(botanical.transColor || '#9cc84b') };
      shader.uniforms.uBotTransStrength = { value: botanical.transStrength !== undefined ? botanical.transStrength : 0.32 };
      shader.uniforms.uBotUndersideColor = { value: new THREE.Color(botanical.undersideColor || '#a7bf90') };
      shader.uniforms.uBotUndersideMix = { value: botanical.undersideMix !== undefined ? botanical.undersideMix : 0.0 };
      shader.uniforms.uBotWrapStrength = { value: botanical.wrapStrength !== undefined ? botanical.wrapStrength : 0.06 };

      shader.vertexShader = 'varying vec3 vBotWorldPos;\nvarying vec3 vBotWorldNormal;\n' + shader.vertexShader.replace(
        '#include <project_vertex>',
        `#include <project_vertex>
        vec4 botWP = vec4(transformed, 1.0);
        vec3 botObjN = objectNormal;
        #ifdef USE_INSTANCING
          mat3 botIM = mat3(instanceMatrix);
          botWP = instanceMatrix * botWP;
          botObjN /= vec3(max(1e-6, dot(botIM[0], botIM[0])), max(1e-6, dot(botIM[1], botIM[1])), max(1e-6, dot(botIM[2], botIM[2])));
          botObjN = botIM * botObjN;
        #endif
        vBotWorldPos = (modelMatrix * botWP).xyz;
        vBotWorldNormal = normalize(mat3(modelMatrix) * botObjN);`
      );

      shader.fragmentShader = `
        uniform vec3 uBotSunDir;
        uniform vec3 uBotSunColor;
        uniform float uBotMoonFactor;
        uniform vec3 uBotTransColor;
        uniform float uBotTransStrength;
        uniform vec3 uBotUndersideColor;
        uniform float uBotUndersideMix;
        uniform float uBotWrapStrength;
        varying vec3 vBotWorldPos;
        varying vec3 vBotWorldNormal;
      ` + shader.fragmentShader
        .replace(
          '#include <color_fragment>',
          `#include <color_fragment>
          if (!gl_FrontFacing && uBotUndersideMix > 0.0) {
            diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * 1.12 + uBotUndersideColor * 0.35, uBotUndersideMix);
          }`
        )
        .replace(
          '#include <aomap_fragment>',
          `{
            vec3 botN = normalize(vBotWorldNormal);
            if (!gl_FrontFacing) botN = -botN;
            vec3 botV = normalize(cameraPosition - vBotWorldPos);
            vec3 botMoonLightDir = vec3(0.337, 0.438, -0.833);
            vec3 botL = normalize(mix(uBotSunDir, botMoonLightDir, uBotMoonFactor * 0.85));
            float botNdotL = dot(botN, botL);
            float botBackLit = max(0.0, -botNdotL);
            float botViewAlign = pow(max(0.0, dot(botV, -botL)), 2.5);
            float directLum = dot(reflectedLight.directDiffuse, vec3(0.333333));
            float albedoLum = max(0.025, dot(diffuseColor.rgb, vec3(0.333333)));
            float botVis = clamp(directLum / (albedoLum * 0.9), 0.0, 1.0);
            float trans = uBotTransStrength * (0.2 + 0.8 * max(botBackLit, botViewAlign * 0.85)) * (0.3 + 0.7 * botVis);
            vec3 baseTrans = mix(uBotTransColor, vec3(0.58, 0.7, 0.8), uBotMoonFactor);
            vec3 lightTint = mix(uBotSunColor, vec3(0.78, 0.88, 1.0), uBotMoonFactor);
            vec3 transTint = mix(diffuseColor.rgb * 1.4, baseTrans, 0.45) * lightTint;
            reflectedLight.directDiffuse += transTint * trans;
            float wrapTerm = max(0.0, (botNdotL + 0.45) / 1.45);
            reflectedLight.indirectDiffuse += diffuseColor.rgb * lightTint * (wrapTerm * uBotWrapStrength + uBotWrapStrength * 0.5);
          }
          #include <aomap_fragment>`
        );
    }
  };
  material.customProgramCacheKey = () => cacheKey;
}

function createStamenCrownGeometry() {
  const parts = [];
  const filament = new THREE.Color('#f8de7c');
  const anther = new THREE.Color('#f4ae1c');
  const heart = new THREE.Color('#e4bf3c');
  const sepal = new THREE.Color('#3f6130');

  // Green receptacle / calyx cup beneath the corolla
  const cup = new THREE.CylinderGeometry(0.022, 0.014, 0.016, 12);
  cup.translate(0, -0.006, 0);
  setColorOnGeometry(cup, (x, y, z, c) => c.copy(sepal));
  parts.push(cup);

  const center = new THREE.SphereGeometry(0.019, 12, 8);
  center.scale(1, 0.65, 1);
  center.translate(0, 0.012, 0);
  setColorOnGeometry(center, (x, y, z, c) => c.copy(heart));
  parts.push(center);

  for (let i = 0; i < 22; i++) {
    const a = (i / 22) * Math.PI * 2;
    const ring = i % 2 === 0 ? 0.023 : 0.033;
    const h = ring < 0.03 ? 0.046 : 0.037;
    const st = new THREE.CylinderGeometry(0.0016, 0.0022, h, 5);
    st.rotateZ(0.16);
    st.translate(Math.cos(a) * ring, 0.012 + h * 0.5, Math.sin(a) * ring);
    setColorOnGeometry(st, (x, y, z, c) => c.copy(filament));
    parts.push(st);

    const tip = new THREE.SphereGeometry(0.0042, 5, 4);
    tip.scale(1, 1.5, 1);
    tip.translate(Math.cos(a) * (ring + 0.003), 0.014 + h, Math.sin(a) * (ring + 0.003));
    setColorOnGeometry(tip, (x, y, z, c) => c.copy(anther));
    parts.push(tip);
  }

  return mergeGeometries(parts, true);
}

export function createFloraSystem(textures, waterSystem, lighting) {
  const group = new THREE.Group();
  group.name = 'GivernyFlora';

  const rand = mulberry32(20240519);
  const rr = (min, max) => min + rand() * (max - min);
  const windUniform = { value: 0 };
  const tmpMatrix = new THREE.Matrix4();
  const tmpMatrixB = new THREE.Matrix4();
  const tmpPos = new THREE.Vector3();
  const tmpScale = new THREE.Vector3();
  const tmpQuat = new THREE.Quaternion();
  const tmpEuler = new THREE.Euler();
  const tmpColor = new THREE.Color();

  const waveAt = (x, z, t) => {
    if (waterSystem && typeof waterSystem.getWaveHeight === 'function') {
      const h = waterSystem.getWaveHeight(x, z, t);
      return Number.isFinite(h) ? h : 0;
    }
    return 0;
  };

  // ---------------------------------------------------------------------------
  // 1. 165 Veined Waxy Floating Lily Pads + soft meniscus contact-shadow discs
  // ---------------------------------------------------------------------------
  const padGeometry = (() => {
    const rings = 4;
    const segs = 48;
    const positions = [0, 0, 0];
    const uvs = [0.5, 0.5];
    const colors = [1, 1, 1];
    const indices = [];
    for (let r = 1; r <= rings; r++) {
      const rn = r / rings;
      const rimT = Math.max(0, (rn - 0.8) / 0.2);
      const lift = 0.005 * rn * rn + 0.022 * rimT * rimT;
      const rimShade = 1 - 0.2 * rimT;
      for (let s = 0; s < segs; s++) {
        const a = (s / segs) * Math.PI * 2;
        const x = Math.cos(a) * rn;
        const y = Math.sin(a) * rn;
        positions.push(x, y, lift + 0.003 * rn * rn * Math.sin(a * 3 + 0.7));
        uvs.push(0.5 + x * 0.5, 0.5 + y * 0.5);
        colors.push(rimShade * 1.03, rimShade, rimShade * (1 - 0.14 * rimT));
      }
    }
    // Center fan (CCW in XY so normal +Z, which rotates to +Y)
    for (let s = 0; s < segs; s++) {
      const next = (s + 1) % segs;
      indices.push(0, 1 + s, 1 + next);
    }
    for (let r = 1; r < rings; r++) {
      const baseA = 1 + (r - 1) * segs;
      const baseB = 1 + r * segs;
      for (let s = 0; s < segs; s++) {
        const next = (s + 1) % segs;
        indices.push(baseA + s, baseB + s, baseA + next);
        indices.push(baseA + next, baseB + s, baseB + next);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    g.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    g.setIndex(indices);
    g.computeVertexNormals();
    g.rotateX(-Math.PI / 2);
    return g;
  })();

  const padMaterial = new THREE.MeshStandardMaterial({
    map: textures.lilyPad.map,
    normalMap: textures.lilyPad.normalMap,
    normalScale: new THREE.Vector2(0.8, 0.8),
    roughnessMap: textures.lilyPad.roughnessMap,
    roughness: 0.92,
    metalness: 0.0,
    alphaMap: textures.lilyPad.alphaMap,
    alphaTest: 0.45,
    vertexColors: true,
    side: THREE.DoubleSide,
  });

  const padMesh = new THREE.InstancedMesh(padGeometry, padMaterial, PAD_COUNT);
  padMesh.name = 'LilyPads_165';
  padMesh.receiveShadow = true;
  padMesh.castShadow = false;
  padMesh.frustumCulled = false;

  const shadowGeometry = new THREE.CircleGeometry(1, 32);
  shadowGeometry.rotateX(-Math.PI / 2);
  const shadowMaterial = new THREE.MeshBasicMaterial({
    color: 0x163a28,
    map: createContactShadowTexture(),
    transparent: true,
    opacity: 0.58,
    depthWrite: false,
  });
  const contactShadows = new THREE.InstancedMesh(shadowGeometry, shadowMaterial, PAD_COUNT);
  contactShadows.name = 'LilyPadContactShadows';
  contactShadows.frustumCulled = false;
  contactShadows.renderOrder = 2;

  // Artfully placed S-curve clusters framing a wide open mirror channel beneath the bridge.
  const clusterSpecs = [
    [-4.9, 7.9, 1.0, 0.9, 10],
    [-3.55, 6.4, 0.78, 0.85, 10],
    [-5.3, 4.7, 0.95, 1.05, 11],
    [-3.3, 3.1, 0.68, 0.85, 9],
    [-4.75, 1.2, 1.0, 1.0, 11],
    [-3.25, -0.8, 0.65, 0.85, 9],
    [-5.1, -2.0, 0.95, 0.75, 9],
    [4.85, 8.05, 1.0, 0.9, 10],
    [3.55, 6.7, 0.75, 0.85, 9],
    [5.2, 5.0, 0.95, 1.05, 11],
    [3.3, 3.4, 0.68, 0.85, 9],
    [4.8, 1.7, 1.0, 1.05, 11],
    [3.35, -0.3, 0.62, 0.85, 8],
    [5.2, -2.0, 0.9, 0.75, 9],
    [-5.4, -6.4, 0.85, 0.65, 7],
    [-3.9, -7.5, 1.0, 0.55, 7],
    [5.3, -6.3, 0.85, 0.65, 7],
    [3.9, -7.5, 1.0, 0.55, 7],
  ];

  const pads = [];
  const padPalette = [
    new THREE.Color(0.88, 1.0, 0.84), // deep emerald
    new THREE.Color(0.98, 1.02, 0.78), // olive
    new THREE.Color(1.05, 1.0, 0.82), // warm green
    new THREE.Color(0.92, 0.97, 0.9), // cool waxy green
    new THREE.Color(0.8, 0.94, 0.78), // shaded dark jade
  ];
  const agedPadPalette = [
    new THREE.Color(1.22, 0.88, 0.58), // russet-rimmed old bronze leaf
    new THREE.Color(1.16, 0.96, 0.64), // yellowing olive-bronze
    new THREE.Color(1.28, 0.8, 0.52), // warm russet age spot
  ];
  const makePadRecord = (x, z, r) => {
    const aged = rand() < 0.24;
    const curl = aged ? rr(1.55, 2.6) : rr(0.75, 1.25);
    return {
      x,
      z,
      r,
      curl,
      rot: rand() * Math.PI * 2,
      phase: rand() * Math.PI * 2,
      tiltX: rr(-0.025, 0.025) * (aged ? 2.0 : 1.0),
      tiltZ: rr(-0.025, 0.025) * (aged ? 2.0 : 1.0),
      color: aged
        ? agedPadPalette[Math.floor(rand() * agedPadPalette.length)]
        : padPalette[Math.floor(rand() * padPalette.length)],
    };
  };

  const isValidPadSpot = (x, z, r, ignoreSpacing = false) => {
    if (x < -6.1 || x > 6.1 || z < -8.3 || z > 9.25) return false;
    // Wide clear mirror corridor beneath the footbridge arch
    if (z > -6.3) {
      const channelCenter = 0.18 + 0.18 * Math.sin(z * 0.28);
      const halfClear = 2.42 + 0.22 * Math.cos(z * 0.35);
      if (Math.abs(x - channelCenter) < halfClear + r * 0.75) return false;
    }
    // Keep clear of stone abutments
    if (Math.hypot(x - 6.35, z + 4.2) < 1.35 + r) return false;
    if (Math.hypot(x + 6.35, z + 4.2) < 1.35 + r) return false;
    if (!ignoreSpacing) {
      for (const p of pads) {
        const dx = p.x - x;
        const dz = p.z - z;
        const minD = 0.8 * (p.r + r);
        if (dx * dx + dz * dz < minD * minD) return false;
      }
    }
    return true;
  };

  for (const [cx, cz, sx, sz, count] of clusterSpecs) {
    let placed = 0;
    for (let attempt = 0; attempt < 160 && placed < count; attempt++) {
      const angle = rand() * Math.PI * 2;
      const rad = Math.pow(rand(), 0.65);
      const x = cx + Math.cos(angle) * sx * rad;
      const z = cz + Math.sin(angle) * sz * rad;
      const r = rand() < 0.2 ? rr(0.16, 0.22) : rr(0.23, 0.39);
      if (!isValidPadSpot(x, z, r)) continue;
      pads.push(makePadRecord(x, z, r));
      placed++;
    }
  }

  // Top up deterministically along the S-curves to exactly 165 pads.
  for (let attempt = 0; pads.length < PAD_COUNT && attempt < 8000; attempt++) {
    const z = rr(-8.2, 9.0);
    const side = rand() < 0.5 ? -1 : 1;
    const x = side * rr(2.85, 5.9) + 0.35 * Math.sin(z * 0.75 + side);
    const r = rr(0.18, 0.37);
    if (!isValidPadSpot(x, z, r)) continue;
    pads.push(makePadRecord(x, z, r));
  }

  for (let i = 0; i < PAD_COUNT; i++) {
    const p = pads[i % pads.length];
    tmpPos.set(p.x, 0.005, p.z); // 5mm above flat Y=0 mirror: never submerged by bobbing waves
    tmpQuat.identity();
    tmpScale.set(p.r * 1.07, 1, p.r * 1.07);
    tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
    contactShadows.setMatrixAt(i, tmpMatrix);
  }
  contactShadows.instanceMatrix.needsUpdate = true;
  group.add(contactShadows);
  group.add(padMesh);

  // ---------------------------------------------------------------------------
  // 2. 38 Botanical Multi-Layer Nymphaea Water Lilies
  // ---------------------------------------------------------------------------
  const PETALS_PER_FLOWER = 28;
  const petalGeometry = createPetalGeometry(0.14, 0.04, 0.08, 0.28, 8, 4);
  const petalMaterial = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    roughness: 0.4,
    metalness: 0.0,
    side: THREE.DoubleSide,
    emissive: new THREE.Color(0x000000),
    emissiveIntensity: 1.0,
  });
  const petalGlowColorUniform = { value: new THREE.Color(0xffc98e) };
  const petalGlowStrengthUniform = { value: 0.1 };
  petalMaterial.onBeforeCompile = (shader) => {
    shader.uniforms.uPetalGlowColor = petalGlowColorUniform;
    shader.uniforms.uPetalGlowStrength = petalGlowStrengthUniform;
    shader.vertexShader = 'varying float vPetalInnerGlow;\n' + shader.vertexShader.replace(
      '#include <begin_vertex>',
      '#include <begin_vertex>\n vPetalInnerGlow = (1.0 - smoothstep(0.06, 0.78, position.z)) * (0.75 + 0.25 * (1.0 - min(1.0, abs(position.x) * 3.0)));'
    );
    shader.fragmentShader = 'uniform vec3 uPetalGlowColor;\nuniform float uPetalGlowStrength;\nvarying float vPetalInnerGlow;\n' + shader.fragmentShader.replace(
      '#include <emissivemap_fragment>',
      '#include <emissivemap_fragment>\n totalEmissiveRadiance += uPetalGlowColor * (vPetalInnerGlow * uPetalGlowStrength);'
    );
  };
  petalMaterial.customProgramCacheKey = () => 'giverny-nymphaea-inner-glow-v1';
  const petalMesh = new THREE.InstancedMesh(petalGeometry, petalMaterial, LILY_COUNT * PETALS_PER_FLOWER);
  petalMesh.name = 'NymphaeaPetals';
  petalMesh.castShadow = true;
  petalMesh.receiveShadow = true;
  petalMesh.frustumCulled = false;

  const stamenGeometry = createStamenCrownGeometry();
  const stamenMaterial = new THREE.MeshStandardMaterial({
    vertexColors: true,
    roughness: 0.56,
    metalness: 0.0,
  });
  const stamenMesh = new THREE.InstancedMesh(stamenGeometry, stamenMaterial, LILY_COUNT);
  stamenMesh.name = 'NymphaeaStamenCrowns';
  stamenMesh.castShadow = true;
  stamenMesh.receiveShadow = true;
  stamenMesh.frustumCulled = false;

  const lifecycleRings = {
    // 18 full lush 4-ring blooms (28 petals each)
    full: [
      { count: 8, len: 0.19, elev: 0.19, y: 0.008, radial: 0.012, width: 1.1 },
      { count: 8, len: 0.176, elev: 0.44, y: 0.014, radial: 0.009, width: 1.03 },
      { count: 7, len: 0.154, elev: 0.78, y: 0.02, radial: 0.006, width: 0.96 },
      { count: 5, len: 0.12, elev: 1.08, y: 0.024, radial: 0.004, width: 0.88 },
    ],
    // 10 half-open blossoms (18 petals, cupped bowl)
    half: [
      { count: 7, len: 0.182, elev: 0.52, y: 0.01, radial: 0.014, width: 1.06 },
      { count: 6, len: 0.166, elev: 0.87, y: 0.016, radial: 0.01, width: 0.98 },
      { count: 5, len: 0.136, elev: 1.17, y: 0.02, radial: 0.006, width: 0.9 },
    ],
    // 14 pointed closed/opening lily buds (14 tight tepals, tips curling gently inward)
    bud: [
      { count: 5, len: 0.178, elev: 1.42, y: 0.006, radial: 0.015, width: 0.6 },
      { count: 5, len: 0.17, elev: 1.53, y: 0.012, radial: 0.011, width: 0.56 },
      { count: 4, len: 0.15, elev: 1.63, y: 0.018, radial: 0.006, width: 0.5 },
    ],
  };

  const flowers = [];
  const chosenPadIndices = new Set();
  // Authentic lifecycle mix (~14 / ~10 / ~18): 13 buds, 10 half-open, 15 full = 38 total.
  const stages = [
    ...Array.from({ length: 13 }, () => 'bud'),
    ...Array.from({ length: 10 }, () => 'half'),
    ...Array.from({ length: 15 }, () => 'full'),
  ]; // 13 + 10 + 15 = 38 total
  const palettes = ['cream', 'blush', 'roseIvory', 'blush', 'roseIvory', 'cream'];
  const flowerStyles = Array.from({ length: LILY_COUNT }, (_, i) => ({
    stage: stages[i],
    style: palettes[Math.floor(rand() * palettes.length)],
  }));
  for (let i = flowerStyles.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    const tmp = flowerStyles[i];
    flowerStyles[i] = flowerStyles[j];
    flowerStyles[j] = tmp;
  }
  const zeroMatrix = new THREE.Matrix4().makeScale(0, 0, 0);

  for (let f = 0; f < LILY_COUNT; f++) {
    // Pick well-distributed large host pads (greedy farthest-point among random candidates).
    let bestIdx = -1;
    let bestScore = -1;
    for (let cand = 0; cand < 70; cand++) {
      const idx = Math.floor(rand() * pads.length);
      if (chosenPadIndices.has(idx)) continue;
      const p = pads[idx];
      if (p.r < 0.26) continue;
      let minDist = 99;
      for (const fl of flowers) minDist = Math.min(minDist, Math.hypot(fl.x - p.x, fl.z - p.z));
      const score = minDist + rand() * 1.4;
      if (score > bestScore) {
        bestScore = score;
        bestIdx = idx;
      }
    }
    if (bestIdx < 0) bestIdx = f % pads.length;
    chosenPadIndices.add(bestIdx);
    const host = pads[bestIdx];
    const stage = flowerStyles[f].stage;
    const style = flowerStyles[f].style;
    const flowerScale = stage === 'full' ? rr(0.96, 1.24) : stage === 'half' ? rr(0.88, 1.12) : rr(0.8, 1.02);
    const angle = rand() * Math.PI * 2;
    const offset = host.r * rr(0.0, 0.22);
    const fx = host.x + Math.cos(angle) * offset;
    const fz = host.z + Math.sin(angle) * offset;

    const flowerRings = lifecycleRings[stage];
    const localMatrices = Array.from({ length: PETALS_PER_FLOWER }, () => zeroMatrix.clone());
    let kSlot = 0;
    for (let rIdx = 0; rIdx < flowerRings.length; rIdx++) {
      const ring = flowerRings[rIdx];
      for (let j = 0; j < ring.count && kSlot < PETALS_PER_FLOWER; j++) {
        const az = (j / ring.count) * Math.PI * 2 + rIdx * 0.43 + rr(-0.06, 0.06);
        const elev = ring.elev + rr(-0.045, 0.045);
        tmpEuler.set(-elev, az, rr(-0.035, 0.035), 'YXZ');
        tmpQuat.setFromEuler(tmpEuler);
        tmpPos.set(Math.sin(az) * ring.radial, ring.y, Math.cos(az) * ring.radial);
        tmpScale.set(ring.len * ring.width * flowerScale, ring.len * flowerScale, ring.len * flowerScale);
        localMatrices[kSlot] = new THREE.Matrix4().compose(tmpPos, tmpQuat, tmpScale);

        const c = new THREE.Color();
        if (stage === 'bud' && rIdx === 0) {
          // Green-blushed protective outer bud tepals
          if (style === 'cream') c.setRGB(0.78, 0.9, 0.7);
          else c.setRGB(0.9, 0.66, 0.74);
        } else if (style === 'roseIvory') {
          if (rIdx === 0) c.setRGB(1.0, 0.76, 0.82);
          else if (rIdx === 1) c.setRGB(1.0, 0.66, 0.76);
          else c.setRGB(1.0, 0.58, 0.72);
        } else if (style === 'blush') {
          if (rIdx === 0) c.setRGB(1.0, 0.56, 0.68);
          else if (rIdx === 1) c.setRGB(1.0, 0.47, 0.62);
          else c.setRGB(1.0, 0.4, 0.56);
        } else {
          if (rIdx === 0) c.setRGB(1.0, 0.985, 0.95);
          else if (rIdx === 1) c.setRGB(1.0, 0.975, 0.92);
          else c.setRGB(1.0, 0.96, 0.86);
        }
        petalMesh.setColorAt(f * PETALS_PER_FLOWER + kSlot, c);
        kSlot++;
      }
    }

    flowers.push({
      padIndex: bestIdx,
      offsetX: fx - host.x,
      offsetZ: fz - host.z,
      x: fx,
      z: fz,
      stage,
      phase: rand() * Math.PI * 2,
      yaw: rand() * Math.PI * 2,
      scale: flowerScale,
      stamenScale: stage === 'bud' ? 0.0001 : stage === 'half' ? 0.56 : 1.0,
      localMatrices,
    });
  }
  if (petalMesh.instanceColor) petalMesh.instanceColor.needsUpdate = true;
  group.add(petalMesh);
  group.add(stamenMesh);

  // ---------------------------------------------------------------------------
  // 3. 5 Sculpted Multi-Order Weeping Willows + 1,250 True-3D Sculpted Drooping Twigs
  // ---------------------------------------------------------------------------
  const barkMaterial = new THREE.MeshStandardMaterial({
    color: new THREE.Color(0x594c40),
    map: textures.willowBark.map,
    normalMap: textures.willowBark.normalMap,
    normalScale: new THREE.Vector2(1.05, 1.05),
    roughnessMap: textures.willowBark.roughnessMap,
    roughness: 1.0,
    metalness: 0.0,
  });

  // 2 distinct true-3D twig geometries (25 & 29 individually sculpted lanceolate leaves).
  // ZERO alphaTest / ZERO alphaMap — clean anti-aliased 3D leaf silhouettes & real shadows.
  const willowTwigGeometries = [
    createSculptedWillowTwigGeometry(0),
    createSculptedWillowTwigGeometry(1),
  ];
  const willowTwigMaterial = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    vertexColors: true,
    side: THREE.DoubleSide,
    roughness: 0.56,
    metalness: 0.0,
    alphaTest: 0,
    emissive: new THREE.Color(0x1c2a0e),
    emissiveIntensity: 0.08,
  });
  addWindSway(willowTwigMaterial, windUniform, 'frond', 'giverny-willow-twig-3d-v1', {
    lighting,
    transColor: '#b7dc62',
    transStrength: 0.36,
    undersideColor: '#bdd1b6',
    undersideMix: 0.5,
    wrapStrength: 0.075,
  });

  const willowTwigDepthMaterial = new THREE.MeshDepthMaterial({
    depthPacking: THREE.RGBADepthPacking,
    side: THREE.DoubleSide,
  });
  addWindSway(willowTwigDepthMaterial, windUniform, 'frond', 'giverny-willow-twig-3d-depth-v1');

  const treeConfigs = [
    // Near-left bank: canopy frames upper-left corner cleanly, clear of bridge center.
    { base: [-8.65, 0.12, 1.55], top: [-7.65, 5.45, 0.45], trunkR: 0.5, spread: 3.9, minBottom: 3.0, side: -1 },
    // Near-right bank: frames upper-right corner.
    { base: [8.8, 0.12, 1.15], top: [7.75, 5.55, -0.05], trunkR: 0.52, spread: 3.9, minBottom: 3.0, side: 1 },
    // Far-left bank willow: airy arching sprays framing left bridge wing (clear of center arch).
    { base: [-8.3, 0.35, -11.2], top: [-7.75, 6.05, -10.8], trunkR: 0.44, spread: 4.3, minBottom: 3.15, side: -1 },
    // Far-right bank willow.
    { base: [8.4, 0.35, -11.4], top: [7.8, 6.15, -11.0], trunkR: 0.45, spread: 4.3, minBottom: 3.15, side: 1 },
    // Far outer-left background willow accent (adds depth without crowding bridge center).
    { base: [-12.4, 0.55, -12.8], top: [-11.7, 6.3, -12.4], trunkR: 0.41, spread: 4.0, minBottom: 2.8, side: -1 },
  ];

  const willowPlacementRand = mulberry32(340917);
  const wr = (a, b) => a + willowPlacementRand() * (b - a);
  const willowTwigBuckets = [[], []];

  treeConfigs.forEach((cfg, treeIndex) => {
    const treeGroup = new THREE.Group();
    treeGroup.name = `WeepingWillow_${treeIndex + 1}`;
    const woodParts = [];
    const candidates = [];
    const tipAnchors = [];
    const primCurves = [];
    const secCurves = [];
    const twigCurves = [];
    const base = new THREE.Vector3(...cfg.base);
    const top = new THREE.Vector3(...cfg.top);

    // Gnarled multi-knuckle trunk curving gracefully toward the water.
    const trunkPts = [];
    const bendDir = new THREE.Vector3(top.x - base.x, 0, top.z - base.z);
    for (let i = 0; i <= 6; i++) {
      const t = i / 6;
      const p = new THREE.Vector3().lerpVectors(base, top, t);
      const arch = Math.sin(t * Math.PI) * 0.38;
      p.x += bendDir.x * arch * 0.6 + Math.sin(t * 7.1 + treeIndex) * 0.14;
      p.z += bendDir.z * arch * 0.6 + Math.cos(t * 5.7 + treeIndex * 2) * 0.14;
      trunkPts.push(p);
    }
    const trunk = createTaperedTube(trunkPts, cfg.trunkR, 0.1, 20, 10, 3, 0.09);
    woodParts.push(trunk.geo);
    const trunkCurve = trunk.curve;

    // Buttress root flares anchoring trunk to the mossy bank.
    for (let r = 0; r < 5; r++) {
      const a = (r / 5) * Math.PI * 2 + treeIndex * 0.6;
      const rStart = base.clone().add(new THREE.Vector3(Math.cos(a) * 0.25, 0.32, Math.sin(a) * 0.25));
      const rEnd = base.clone().add(new THREE.Vector3(Math.cos(a) * rr(1.05, 1.45), -0.28, Math.sin(a) * rr(1.05, 1.45)));
      const rMid = rStart.clone().lerp(rEnd, 0.5).add(new THREE.Vector3(0, 0.08, 0));
      woodParts.push(createTaperedTube([rStart, rMid, rEnd], 0.15, 0.04, 6, 6, 1.5, 0.08).geo);
    }

    // Leafy shoots along the upper trunk leader itself so no bare pole tip protrudes.
    for (let t = 0; t < 10; t++) {
      const tp = trunkCurve.getPointAt(0.42 + (t / 10) * 0.56);
      candidates.push({ pos: tp, w: 1.0, h: rr(2.2, 3.1) });
    }

    // Primary limbs radiating from upper trunk.
    const primaryCount = 8;
    for (let b = 0; b < primaryCount; b++) {
      const tAttach = 0.32 + (b / primaryCount) * 0.55 + rr(-0.04, 0.04);
      const start = trunkCurve.getPointAt(Math.min(0.96, tAttach));
      // Organic golden-angle fan on the bank side (irregular limbs, never spoke-like, never center).
      const baseAngle = cfg.side < 0 ? Math.PI : 0;
      const az = baseAngle + Math.sin(b * 2.39996 + treeIndex * 1.7) * 1.32 + rr(-0.18, 0.18);
      const outward = new THREE.Vector3(Math.cos(az), 0, Math.sin(az));
      const reach = cfg.spread * rr(0.68, 1.08);
      const rise = rr(0.75, 1.85);

      const p1 = start.clone().addScaledVector(outward, reach * 0.3).add(new THREE.Vector3(0, rise * 0.78, 0));
      const p2 = start.clone().addScaledVector(outward, reach * 0.68).add(new THREE.Vector3(0, rise * 1.05, 0));
      const p3 = start.clone().addScaledVector(outward, reach).add(new THREE.Vector3(0, rise * 0.62, 0));

      const prim = createTaperedTube([start, p1, p2, p3], cfg.trunkR * 0.21, 0.024, 11, 7, 2.5, 0.07);
      woodParts.push(prim.geo);
      primCurves.push(prim.curve);
      tipAnchors.push({ pos: p3.clone(), h: rr(2.2, 3.1) });

      const secCount = 5;
      for (let sIdx = 0; sIdx < secCount; sIdx++) {
        const tS = 0.32 + (sIdx / secCount) * 0.66;
        const sStart = prim.curve.getPointAt(Math.min(0.98, tS));
        const sAz = az + rr(-0.85, 0.85);
        const sDir = new THREE.Vector3(Math.cos(sAz), 0, Math.sin(sAz));
        const sLen = rr(1.15, 2.3);
        const sRise = rr(0.35, 0.95);
        const sp1 = sStart.clone().addScaledVector(sDir, sLen * 0.45).add(new THREE.Vector3(0, sRise, 0));
        const sp2 = sStart.clone().addScaledVector(sDir, sLen).add(new THREE.Vector3(0, sRise * 0.45, 0));

        const sec = createTaperedTube([sStart, sp1, sp2], 0.048, 0.014, 7, 5, 1.5, 0.05);
        woodParts.push(sec.geo);
        secCurves.push(sec.curve);
        tipAnchors.push({ pos: sp2.clone(), h: rr(1.8, 2.7) });

        // Secondary branch curtain anchors (along full secondary branch from collar outward)
        for (let aIdx = 0; aIdx < 11; aIdx++) {
          const ap = sec.curve.getPointAt(0.08 + aIdx * 0.088);
          candidates.push({ pos: ap, w: rr(0.78, 1.2), h: rr(1.9, 3.1) });
        }

        // Fine drooping tertiary twigs
        for (let w = 0; w < 3; w++) {
          const wStart = sec.curve.getPointAt(0.38 + w * 0.28);
          const wDir = new THREE.Vector3(Math.cos(sAz + rr(-0.7, 0.7)), 0, Math.sin(sAz + rr(-0.7, 0.7)));
          const wOut = rr(0.14, 0.42);
          const wDrop = rr(0.55, 1.05);
          const wp1 = wStart.clone().addScaledVector(wDir, wOut * 0.6).add(new THREE.Vector3(0, 0.08, 0));
          const wp2 = wStart.clone().addScaledVector(wDir, wOut).add(new THREE.Vector3(0, -wDrop * 0.55, 0));
          const wp3 = wStart.clone().addScaledVector(wDir, wOut * 1.05).add(new THREE.Vector3(0, -wDrop, 0));
          const twig = createTaperedTube([wStart, wp1, wp2, wp3], 0.01, 0.0028, 4, 4, 1.0, 0.03);
          woodParts.push(twig.geo);
          twigCurves.push(twig.curve);

          for (let t = 0; t < 4; t++) {
            const tp = twig.curve.getPointAt(0.12 + t * 0.27);
            candidates.push({ pos: tp, w: rr(0.62, 1.05), h: rr(1.65, 2.95) });
          }
        }
      }

      for (let aIdx = 0; aIdx < 18; aIdx++) {
        const ap = prim.curve.getPointAt(0.16 + aIdx * 0.049);
        candidates.push({ pos: ap, w: rr(0.85, 1.25), h: rr(2.1, 3.3) });
      }
    }

    const mergedWood = mergeGeometries(woodParts, false);
    const woodMesh = new THREE.Mesh(mergedWood, barkMaterial);
    woodMesh.castShadow = true;
    woodMesh.receiveShadow = true;
    treeGroup.add(woodMesh);
    group.add(treeGroup);

    // Strict stratified per-curve quota placement: every primary bough & secondary branch receives an even,
    // non-clumping distribution of hanging twigs so woody limbs are enveloped in continuous foliage curtains.
    const target = WILLOW_TWIG_TARGET_PER_TREE[treeIndex];
    const slots = [];
    // Build typed stratified slots
    const addStratified = (pool, total, uMin, uMax, kind) => {
      const n = pool.length;
      if (!n) return;
      for (let c = 0; c < n; c++) {
        const q = Math.floor(total / n) + (c < (total % n) ? 1 : 0);
        for (let j = 0; j < q; j++) {
          const u = uMin + (uMax - uMin) * ((j + 0.5 + wr(-0.18, 0.18)) / q);
          slots.push({ kind, curve: pool[c], u: Math.min(0.99, Math.max(0.03, u)) });
        }
      }
    };
    addStratified(primCurves, Math.round(target * 0.32), 0.14, 1.0, 'prim');
    addStratified(secCurves, Math.round(target * 0.5), 0.08, 1.0, 'sec');
    addStratified(twigCurves, target - slots.length, 0.18, 1.0, 'twig');
    // Deterministic shuffle of slots so the two twig variants interleave throughout every curtain.
    for (let i = slots.length - 1; i > 0; i--) {
      const j = Math.floor(willowPlacementRand() * (i + 1));
      const t = slots[i]; slots[i] = slots[j]; slots[j] = t;
    }

    for (let i = 0; i < Math.min(target, slots.length); i++) {
      const slot = slots[i];
      const sPos = slot.curve.getPointAt(slot.u);
      const isPrim = slot.kind === 'prim';
      const jAmt = isPrim ? 0.15 : 0.12;
      let px = sPos.x + wr(-jAmt, jAmt);
      const py = sPos.y + wr(0.05, 0.2);
      const pz = sPos.z + wr(-jAmt, jAmt);
      let h = (isPrim ? 2.5 : slot.kind === 'sec' ? 2.15 : 1.85) * wr(0.86, 1.14);

      const floor = cfg.minBottom - 0.2 + wr(0, 0.55);
      const nearBridgeSpan = pz > -8.5 && pz < 4.0 && Math.abs(px) < 4.55;
      if (nearBridgeSpan) {
        if (py - h < 4.75) px = (px < 0 ? -1 : 1) * wr(4.65, 5.5);
        else if (py - h < 4.75) h = py - 4.75;
      }
      if (py - h < floor) h = Math.max(0.6, py - floor);

      const spreadScale = wr(1.5, 2.05);
      const bucketIdx = i % 2;
      const crownTilt = isPrim ? wr(0.18, 0.42) : wr(0.06, 0.24);
      const tiltAz = wr(0, Math.PI * 2);
      willowTwigBuckets[bucketIdx].push({
        x: px,
        y: py,
        z: pz,
        spread: spreadScale,
        h,
        treeIndex,
        yaw: wr(0, Math.PI * 2),
        tiltX: Math.sin(tiltAz) * crownTilt,
        tiltZ: Math.cos(tiltAz) * crownTilt,
      });
    }
  });

  willowTwigBuckets.forEach((bucket, variantIdx) => {
    const mesh = new THREE.InstancedMesh(willowTwigGeometries[variantIdx], willowTwigMaterial, bucket.length);
    mesh.name = `WeepingWillowTwigs3D_${variantIdx === 0 ? 'A' : 'B'}_${bucket.length}`;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.customDepthMaterial = willowTwigDepthMaterial;
    mesh.frustumCulled = false;

    bucket.forEach((f, i) => {
      tmpPos.set(f.x, f.y, f.z);
      tmpEuler.set(f.tiltX, f.yaw, f.tiltZ, 'YXZ');
      tmpQuat.setFromEuler(tmpEuler);
      tmpScale.set(f.spread, f.h, f.spread);
      tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
      mesh.setMatrixAt(i, tmpMatrix);
      // Near-neutral botanical instance modulation so vertex-colour sage->sunlit-tip gradient leads.
      const heightLight = THREE.MathUtils.clamp((f.y - 2.8) / 4.2, 0, 1);
      const warm = wr(0.0, 1.0) * (0.65 + 0.35 * heightLight);
      tmpColor.setRGB(
        0.88 + warm * 0.24,
        0.93 + warm * 0.17,
        0.8 + (1 - warm) * 0.14
      );
      if (f.treeIndex >= 2) tmpColor.lerp(new THREE.Color(1.02, 1.06, 0.96), 0.16);
      mesh.setColorAt(i, tmpColor);
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    group.add(mesh);
  });

  // ---------------------------------------------------------------------------
  // 4. Shoreline Reeds & Botanical Irises (Violet with gold signals + Yellow Flag)
  // ---------------------------------------------------------------------------
  const reedGeometry = (() => {
    const segs = 6;
    const positions = [];
    const uvs = [];
    const indices = [];
    for (let i = 0; i <= segs; i++) {
      const t = i / segs;
      const halfW = 0.022 * (1 - Math.pow(t, 1.4)) + 0.001;
      const bendZ = 0.2 * t * t;
      positions.push(-halfW, t, bendZ, halfW, t, bendZ);
      uvs.push(0, t, 1, t);
    }
    for (let i = 0; i < segs; i++) {
      const a = i * 2;
      indices.push(a, a + 1, a + 2, a + 1, a + 3, a + 2);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    g.setIndex(indices);
    g.computeVertexNormals();
    return g;
  })();

  const reedMaterial = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    roughness: 0.66,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });
  addWindSway(reedMaterial, windUniform, 'reed', 'giverny-reed-wind-v1');

  const clumps = [];
  // Patchy natural sedge/reed beds with open mossy shoreline windows between them
  const sidePatches = [
    [-6.65, 7.6, 0.35, 0.7], [-6.55, 5.4, 0.4, 0.85], [-6.75, 2.3, 0.35, 0.65],
    [-6.5, -0.6, 0.38, 0.8], [-6.7, -3.0, 0.35, 0.6], [-6.6, -6.8, 0.42, 0.85],
    [6.7, 8.1, 0.38, 0.75], [6.55, 6.1, 0.35, 0.7], [6.7, 3.6, 0.4, 0.8],
    [6.6, 0.4, 0.38, 0.7], [6.75, -2.1, 0.35, 0.65], [6.6, -6.6, 0.4, 0.85],
  ];
  for (const [cx, cz, sx, sz] of sidePatches) {
    for (let k = 0; k < 4; k++) {
      clumps.push({ x: cx + rr(-sx, sx), z: cz + rr(-sz, sz), kind: 'side' });
    }
  }
  // Far-shore clumps: dense at outer corners, low & airy behind the central arch mirror
  for (let i = 0; i < 30; i++) {
    const x = -7.6 + (i / 29) * 15.2 + rr(-0.15, 0.15);
    if (Math.abs(x) < 3.1 && rand() < 0.78) continue;
    clumps.push({ x, z: rr(-9.2, -8.15), kind: 'far', central: Math.abs(x) < 3.8 });
  }

  // Enriched Giverny iris & water-sedge beds along bridge approaches and far cove banks.
  const bridgeBedOffsets = [
    [5.72, -6.28], [6.45, -6.62], [7.62, -6.18], [8.55, -5.72],
    [5.72, -2.12], [6.4, -1.72], [7.62, -2.08], [8.65, -2.55],
    [8.2, -5.35], [9.2, -5.25], [8.2, -3.05], [9.2, -3.15],
  ];
  for (const side of [-1, 1]) {
    bridgeBedOffsets.forEach(([ox, oz], idx) => {
      clumps.push({
        x: side * ox + rr(-0.12, 0.12),
        z: oz + rr(-0.12, 0.12),
        kind: 'iris-bed',
        lush: true,
        goldBias: idx % 3 === 1 ? 0.68 : 0.24,
      });
    });
  }
  for (let i = 0; i < 26; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const outer = i < 18;
    const x = outer ? side * rr(3.8, 12.6) : (i - 21) * 2.7 + rr(-0.3, 0.3);
    const z = outer ? rr(-11.2, -8.35) : rr(-9.5, -8.55);
    clumps.push({
      x,
      z,
      kind: 'far',
      lush: Math.abs(x) > 2.7,
      central: Math.abs(x) < 3.4,
      goldBias: i % 4 === 0 ? 0.75 : 0.34,
    });
  }

  const isAbutmentFootprint = (x, z) =>
    Math.abs(x) > 5.44 && Math.abs(x) < 7.44 && z > -5.92 && z < -2.4;
  const isBridgePathCenter = (x, z) => Math.abs(z + 4.2) < 0.56 && Math.abs(x) < 10.5;
  for (let i = clumps.length - 1; i >= 0; i--) {
    if (isAbutmentFootprint(clumps[i].x, clumps[i].z)) clumps.splice(i, 1);
  }

  const blades = [];
  for (const cl of clumps) {
    const count = Math.floor(rr(14, 24));
    const patchHeight = cl.central ? rr(0.45, 0.8) : rr(0.7, 1.45);
    for (let b = 0; b < count; b++) {
      const a = rand() * Math.PI * 2;
      const r = Math.pow(rand(), 0.65) * 0.42;
      const x = cl.x + Math.cos(a) * r;
      const z = cl.z + Math.sin(a) * r;
      if (isAbutmentFootprint(x, z)) continue;
      blades.push({
        x,
        z,
        y: Math.max(sampleFloraBankHeight(x, z) - 0.03, -0.05),
        h: patchHeight * rr(0.45, 1.25),
        yaw: Math.PI * 0.5 - a + rr(-0.4, 0.4),
        tiltX: rr(0.05, 0.38),
        tiltZ: rr(-0.25, 0.25),
        color: new THREE.Color().setHSL(rr(0.19, 0.25), rr(0.34, 0.54), rr(0.21, 0.35)),
      });
    }
  }

  const reedMesh = new THREE.InstancedMesh(reedGeometry, reedMaterial, blades.length);
  reedMesh.name = 'ShorelineReeds';
  reedMesh.receiveShadow = true;
  reedMesh.castShadow = false;
  reedMesh.frustumCulled = false;
  for (let i = 0; i < blades.length; i++) {
    const b = blades[i];
    tmpPos.set(b.x, b.y, b.z);
    tmpEuler.set(b.tiltX, b.yaw, b.tiltZ, 'YXZ');
    tmpQuat.setFromEuler(tmpEuler);
    tmpScale.set(rr(0.85, 1.5), b.h, 1);
    tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
    reedMesh.setMatrixAt(i, tmpMatrix);
    reedMesh.setColorAt(i, b.color);
  }
  reedMesh.instanceMatrix.needsUpdate = true;
  if (reedMesh.instanceColor) reedMesh.instanceColor.needsUpdate = true;
  group.add(reedMesh);

  // Refined sculpted Giverny irises: Iris germanica (royal violet / lavender) & Iris pseudacorus (butter-gold flag).
  const purpleIrisGeo = createIrisBloomGeometry({
    seed: 6101,
    standard: '#7546c4',
    standardTip: '#b496e6',
    fall: '#5b28ad',
    fallDeep: '#421782',
    rim: '#c6abef',
    throat: '#f6d45c',
    beard: '#ffbd18',
    beardTip: '#ffe78a',
    vein: '#34106b',
    style: '#cdb4f2',
  });
  const goldIrisGeo = createIrisBloomGeometry({
    seed: 6203,
    standard: '#f5c51c',
    standardTip: '#ffe566',
    fall: '#f0ba14',
    fallDeep: '#d6930b',
    rim: '#ffe982',
    throat: '#f8cf3a',
    beard: '#d97708',
    beardTip: '#f6b329',
    vein: '#9c5a08',
    style: '#ffe066',
  });
  const irisMaterial = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    vertexColors: true,
    roughness: 0.6,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });
  addWindSway(irisMaterial, windUniform, 'still', 'giverny-iris-petals-sss-v1', {
    lighting,
    transColor: '#fff2da',
    transStrength: 0.32,
    undersideMix: 0.22,
    undersideColor: '#efe6ff',
    wrapStrength: 0.12,
  });

  const irisList = [];
  for (const cl of clumps) {
    const bloomChance = cl.central ? 0.35 : cl.lush ? 0.92 : 0.66;
    if (rand() < bloomChance) {
      const isGold = rand() < (cl.goldBias !== undefined ? cl.goldBias : 0.36);
      const n = cl.lush ? (rand() < 0.5 ? 2 : 3) : (rand() < 0.5 ? 2 : 1);
      for (let k = 0; k < n; k++) {
        const bx = cl.x + rr(-0.25, 0.25);
        const bz = cl.z + rr(-0.25, 0.25);
        if (isAbutmentFootprint(bx, bz)) continue;
        const by = Math.max(sampleFloraBankHeight(bx, bz) - 0.025, 0.01);
        const h = cl.central ? rr(0.58, 0.88) : cl.lush ? rr(0.64, 1.22) : rr(0.58, 1.14);
        const tiltX = rr(-0.14, 0.14);
        const tiltZ = rr(-0.14, 0.14);
        irisList.push({ bx, by, bz, h, tiltX, tiltZ, yaw: rand() * Math.PI * 2, scale: rr(1.08, 1.45), isGold });
      }
    }
  }

  const purpleIrises = irisList.filter((i) => !i.isGold);
  const goldIrises = irisList.filter((i) => i.isGold);
  const purpleIrisMesh = new THREE.InstancedMesh(purpleIrisGeo, irisMaterial, purpleIrises.length);
  const goldIrisMesh = new THREE.InstancedMesh(goldIrisGeo, irisMaterial, goldIrises.length);
  for (const m of [purpleIrisMesh, goldIrisMesh]) {
    m.castShadow = true;
    m.receiveShadow = true;
    m.frustumCulled = false;
  }

  // Stems for all iris blooms
  const stemGeometry = new THREE.CylinderGeometry(0.006, 0.011, 1, 5, 4);
  stemGeometry.translate(0, 0.5, 0);
  const stemMaterial = new THREE.MeshStandardMaterial({ color: 0x3c6630, roughness: 0.65 });
  const irisStemMesh = new THREE.InstancedMesh(stemGeometry, stemMaterial, irisList.length);
  irisStemMesh.castShadow = true;
  irisStemMesh.receiveShadow = true;
  irisStemMesh.frustumCulled = false;

  const fillIrisMesh = (mesh, list, startIndex) => {
    list.forEach((it, idx) => {
      tmpEuler.set(it.tiltX, 0, it.tiltZ, 'XYZ');
      tmpQuat.setFromEuler(tmpEuler);
      const topOffset = new THREE.Vector3(0, it.h, 0).applyQuaternion(tmpQuat);
      tmpPos.set(it.bx, it.by, it.bz);
      tmpScale.set(1, it.h, 1);
      tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
      irisStemMesh.setMatrixAt(startIndex + idx, tmpMatrix);

      tmpPos.add(topOffset);
      tmpEuler.set(it.tiltX + rr(-0.08, 0.08), it.yaw, it.tiltZ, 'YXZ');
      tmpQuat.setFromEuler(tmpEuler);
      tmpScale.set(it.scale, it.scale, it.scale);
      tmpMatrixB.compose(tmpPos, tmpQuat, tmpScale);
      mesh.setMatrixAt(idx, tmpMatrixB);
      const bTint = rr(0.93, 1.08);
      mesh.setColorAt(idx, tmpColor.setRGB(bTint, bTint, rr(0.96, 1.05)));
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  };
  fillIrisMesh(purpleIrisMesh, purpleIrises, 0);
  fillIrisMesh(goldIrisMesh, goldIrises, purpleIrises.length);
  irisStemMesh.instanceMatrix.needsUpdate = true;
  group.add(irisStemMesh);
  group.add(purpleIrisMesh);
  group.add(goldIrisMesh);

  // ---------------------------------------------------------------------------
  // 4b. 8,150 Curved Tapering Meadow & Shoreline Grass Blades + Lush Arching Sedges
  // ---------------------------------------------------------------------------
  const isNearWillowTrunk = (x, z, radius = 0.62) => {
    for (const [tx, tz] of FLORA_WILLOW_SEATS) {
      if (Math.hypot(x - tx, z - tz) < radius) return true;
    }
    return false;
  };

  const meadowSpecs = [];
  const addMeadowZone = (targetCount, sampler, minGround = -0.025) => {
    const startCount = meadowSpecs.length;
    let attempts = 0;
    while (meadowSpecs.length - startCount < targetCount && attempts < targetCount * 55) {
      attempts++;
      const s = sampler();
      if (s.x < -12.15 || s.x > 12.15) continue;
      if (isAbutmentFootprint(s.x, s.z) || isBridgePathCenter(s.x, s.z) || isNearWillowTrunk(s.x, s.z)) continue;
      const ground = sampleFloraBankHeight(s.x, s.z);
      if (ground < minGround) continue;
      meadowSpecs.push({ ...s, y: Math.max(ground - 0.02, -0.06) });
    }
    // Deterministic lush outer-bank fallback guarantees exact requested count.
    while (meadowSpecs.length - startCount < targetCount) {
      const side = meadowSpecs.length % 2 === 0 ? -1 : 1;
      const x = side * rr(7.6, 11.8);
      const z = rr(-12.5, 11.0);
      meadowSpecs.push({
        x, z,
        y: Math.max(sampleFloraBankHeight(x, z) - 0.02, 0),
        h: rr(0.3, 0.72), yaw: rand() * Math.PI * 2,
        tiltX: rr(-0.14, 0.14), tiltZ: rr(-0.12, 0.12), archScale: rr(0.8, 1.25),
        widthScale: rr(0.7, 1.2), hue: rr(0.2, 0.26),
      });
    }
  };

  const sideSampler = (side, foregroundOnly = false) => () => {
    const z = foregroundOnly ? rr(4.5, 9.5) : rr(-8.3, 11.4);
    const shore = side < 0
      ? -6.28 + 0.32 * Math.sin(z * 0.37 + 0.6) + 0.17 * Math.sin(z * 0.91 + 1.7)
      : 6.28 + 0.31 * Math.sin(z * 0.41 + 2.1) + 0.18 * Math.sin(z * 0.87 + 0.4);
    const inward = foregroundOnly ? rr(0.12, 4.5) : 0.08 + Math.pow(rand(), 1.22) * 5.4;
    const x = foregroundOnly
      ? (side < 0 ? rr(-10.8, -5.8) : rr(5.8, 10.8))
      : THREE.MathUtils.clamp(shore + side * inward, side < 0 ? -12 : 5.8, side < 0 ? -5.8 : 12);
    const clumpNoise = 0.5 + 0.5 * Math.sin(x * 1.62 + Math.sin(z * 0.72) * 1.4) * Math.sin(z * 1.48 - x * 0.42);
    const hBase = rr(0.24, foregroundOnly ? 0.86 : 0.76) * (rand() < 0.16 ? 1.3 : 1);
    return {
      x, z,
      h: hBase * (0.78 + 0.35 * clumpNoise),
      yaw: rand() * Math.PI * 2,
      tiltX: rr(-0.14, 0.22), tiltZ: rr(-0.13, 0.13),
      archScale: rr(0.75, 1.3), widthScale: rr(0.65, 1.28),
      hue: rr(0.185, 0.265), _accept: clumpNoise > 0.12 || rand() < 0.5,
    };
  };

  addMeadowZone(1850, sideSampler(-1, false));
  addMeadowZone(1850, sideSampler(1, false));
  addMeadowZone(650, sideSampler(-1, true));
  addMeadowZone(650, sideSampler(1, true));
  // Tucked organically around far mossy shoreline stones (central mirror stays wide open).
  addMeadowZone(750, () => {
    const x = rr(-11.8, 11.8);
    const z = rr(-8.6, -7.2);
    const central = Math.abs(x) < 3.8;
    return {
      x, z,
      h: central ? rr(0.2, 0.46) : rr(0.26, 0.76),
      yaw: rand() * Math.PI * 2, tiltX: rr(-0.1, 0.24), tiltZ: rr(-0.12, 0.12),
      archScale: rr(0.8, 1.35), widthScale: rr(0.7, 1.25), hue: rr(0.19, 0.25),
      _centralFar: Math.abs(x) < 3.2 && z > -8.32,
    };
  }, -0.1);
  // Continuous lush meadow carpet across the far cove behind the mossy stones (denser toward centre).
  addMeadowZone(2400, () => {
    const x = (rand() + rand() - 1) * 11.8;
    const z = rr(-13.2, -8.55);
    const inner = Math.abs(x) < 3.4;
    return {
      x, z,
      h: inner ? rr(0.24, 0.5) : rr(0.3, 0.84),
      yaw: rand() * Math.PI * 2, tiltX: rr(-0.12, 0.2), tiltZ: rr(-0.12, 0.12),
      archScale: rr(0.75, 1.25), widthScale: rr(0.85, 1.4), hue: rr(0.19, 0.26),
    };
  });

  // Filter any explicitly flagged central-water spots, then top up on the outer far bank if needed.
  for (let i = meadowSpecs.length - 1; i >= 0; i--) {
    if (meadowSpecs[i]._centralFar || meadowSpecs[i]._accept === false) meadowSpecs.splice(i, 1);
  }
  const MEADOW_TARGET = 8150;
  while (meadowSpecs.length < MEADOW_TARGET) {
    const side = rand() < 0.5 ? -1 : 1;
    const x = side * rr(6.8, 11.8);
    const z = rr(-8.0, 10.8);
    if (isAbutmentFootprint(x, z) || isBridgePathCenter(x, z)) continue;
    const ground = sampleFloraBankHeight(x, z);
    if (ground < -0.01) continue;
    meadowSpecs.push({
      x, z, y: ground - 0.02, h: rr(0.26, 0.74), yaw: rand() * Math.PI * 2,
      tiltX: rr(-0.12, 0.2), tiltZ: rr(-0.12, 0.12), archScale: rr(0.8, 1.25),
      widthScale: rr(0.7, 1.25), hue: rr(0.19, 0.26),
    });
  }
  meadowSpecs.length = MEADOW_TARGET;

  const grassGeometry = createCurvedGrassBladeGeometry(0.025, 0.37);
  const grassMaterial = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    vertexColors: true,
    roughness: 0.72,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });
  addWindSway(grassMaterial, windUniform, 'grass', 'giverny-meadow-grass-wind-v1');
  const meadowGrassMesh = new THREE.InstancedMesh(grassGeometry, grassMaterial, meadowSpecs.length);
  meadowGrassMesh.name = `MeadowCurvedGrass_${meadowSpecs.length}`;
  meadowGrassMesh.receiveShadow = true;
  meadowGrassMesh.castShadow = false;
  meadowGrassMesh.frustumCulled = false;
  meadowSpecs.forEach((b, i) => {
    tmpPos.set(b.x, b.y, b.z);
    tmpEuler.set(b.tiltX, b.yaw, b.tiltZ, 'YXZ');
    tmpQuat.setFromEuler(tmpEuler);
    tmpScale.set(b.widthScale, b.h, b.h * b.archScale);
    tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
    meadowGrassMesh.setMatrixAt(i, tmpMatrix);
    tmpColor.setHSL(b.hue, rr(0.38, 0.58), rr(0.23, 0.36));
    meadowGrassMesh.setColorAt(i, tmpColor);
  });
  meadowGrassMesh.instanceMatrix.needsUpdate = true;
  if (meadowGrassMesh.instanceColor) meadowGrassMesh.instanceColor.needsUpdate = true;
  group.add(meadowGrassMesh);

  // Fountain-arching water sedges + upright iris sword leaves around every bed.
  const sedgeSpecs = [];
  for (const cl of clumps) {
    const n = cl.lush ? Math.floor(rr(26, 38)) : Math.floor(rr(18, 28));
    for (let k = 0; k < n; k++) {
      const a = rand() * Math.PI * 2;
      const r = Math.pow(rand(), 0.7) * 0.46;
      const x = cl.x + Math.cos(a) * r;
      const z = cl.z + Math.sin(a) * r;
      if (isAbutmentFootprint(x, z)) continue;
      const ground = sampleFloraBankHeight(x, z);
      if (ground < -0.14) continue;
      sedgeSpecs.push({
        x, z, y: Math.max(ground - 0.03, -0.06),
        h: (cl.central ? rr(0.45, 0.8) : rr(0.58, 1.28)) * (cl.lush ? 1.04 : 0.94),
        yaw: Math.atan2(Math.cos(a), Math.sin(a)) + rr(-0.35, 0.35),
        tiltX: rr(0.04, 0.3), tiltZ: rr(-0.1, 0.1),
        archScale: cl.lush ? rr(0.62, 0.98) : rr(1.05, 1.45),
        widthScale: cl.lush ? rr(1.0, 1.6) : rr(0.85, 1.35),
      });
    }
  }
  // Preserve the exact 2,601 sword-like iris/sedge leaves (deterministic even stride, no overlapping duplicates).
  const fitBotanicalListToCount = (list, target, makeExtra) => {
    if (list.length === target) return list;
    const src = list.slice();
    const out = [];
    if (src.length > target) {
      const stride = src.length / target;
      for (let i = 0; i < target; i++) out.push(src[Math.floor(i * stride)]);
    } else {
      for (const item of src) out.push(item);
      while (out.length < target && src.length > 0) out.push(makeExtra(src[out.length % src.length], out.length));
    }
    list.length = 0;
    for (const item of out) list.push(item);
    return list;
  };
  fitBotanicalListToCount(sedgeSpecs, 2601, (base) => ({
    ...base,
    x: base.x + rr(-0.08, 0.08),
    z: base.z + rr(-0.08, 0.08),
    yaw: base.yaw + rr(-0.35, 0.35),
    h: base.h * rr(0.88, 1.08),
  }));

  const sedgeGeometry = createCurvedGrassBladeGeometry(0.031, 0.42);
  const sedgeMaterial = new THREE.MeshStandardMaterial({
    color: 0xffffff, vertexColors: true, roughness: 0.62, metalness: 0.0, side: THREE.DoubleSide,
  });
  addWindSway(sedgeMaterial, windUniform, 'grass', 'giverny-sedge-grass-wind-v1');
  const sedgeMesh = new THREE.InstancedMesh(sedgeGeometry, sedgeMaterial, sedgeSpecs.length);
  sedgeMesh.name = 'ArchingWaterSedgesAndIrisSwordLeaves';
  sedgeMesh.receiveShadow = true;
  sedgeMesh.castShadow = false;
  sedgeMesh.frustumCulled = false;
  sedgeSpecs.forEach((b, i) => {
    tmpPos.set(b.x, b.y, b.z);
    tmpEuler.set(b.tiltX, b.yaw, b.tiltZ, 'YXZ');
    tmpQuat.setFromEuler(tmpEuler);
    tmpScale.set(b.widthScale, b.h, b.h * b.archScale);
    tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
    sedgeMesh.setMatrixAt(i, tmpMatrix);
    tmpColor.setHSL(rr(0.2, 0.255), rr(0.36, 0.54), rr(0.22, 0.35));
    sedgeMesh.setColorAt(i, tmpColor);
  });
  sedgeMesh.instanceMatrix.needsUpdate = true;
  if (sedgeMesh.instanceColor) sedgeMesh.instanceColor.needsUpdate = true;
  group.add(sedgeMesh);

  // ---------------------------------------------------------------------------
  // 4c. Woodland Fern Rosettes in Shady Pockets + Far-Cove Framing
  // ---------------------------------------------------------------------------
  const fernPockets = [];
  const tryAddFernPocket = (x, z, scaleBias = 1) => {
    if (Math.abs(x) > 13.2 || isAbutmentFootprint(x, z) || isBridgePathCenter(x, z) || isNearWillowTrunk(x, z, 0.52)) return;
    const ground = sampleFloraBankHeight(x, z);
    if (ground < -0.08) return;
    fernPockets.push({ x, z, y: Math.max(ground - 0.02, -0.02), scaleBias });
  };
  // Around willow roots
  for (const [tx, tz] of FLORA_WILLOW_SEATS) {
    for (let k = 0; k < 11; k++) {
      const a = (k / 11) * Math.PI * 2 + rr(-0.25, 0.25);
      const rad = rr(0.85, 2.2);
      tryAddFernPocket(tx + Math.cos(a) * rad, tz + Math.sin(a) * rad, rr(0.85, 1.15));
    }
  }
  // Bridge stone abutment shady pockets (never on masonry)
  const abutmentPockets = [[5.95, -6.08], [7.58, -6.05], [8.25, -5.72], [5.92, -2.18], [7.58, -2.18], [8.3, -2.68]];
  for (const side of [-1, 1]) {
    for (const [px, pz] of abutmentPockets) {
      tryAddFernPocket(side * px + rr(-0.2, 0.2), pz + rr(-0.2, 0.2), rr(0.78, 1.05));
    }
  }
  // Shoreline boulder pockets
  for (let i = 0; i < 30; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const z = rr(-7.8, 9.2);
    const shore = side < 0
      ? -6.28 + 0.32 * Math.sin(z * 0.37 + 0.6)
      : 6.28 + 0.31 * Math.sin(z * 0.41 + 2.1);
    tryAddFernPocket(shore + side * rr(0.45, 1.75), z, rr(0.78, 1.12));
  }
  // Lush far-cove framing flanking (never closing) the open sky clearing.
  for (let i = 0; i < 30; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const x = i < 22 ? side * rr(4.4, 12.8) : side * rr(2.8, 4.4);
    const z = rr(-13.2, -9.4);
    tryAddFernPocket(x, z, i >= 22 ? rr(0.62, 0.85) : rr(0.9, 1.25));
  }

  const woodlandFernGeo = createWoodlandFernGeometry();
  const woodlandFernMat = new THREE.MeshStandardMaterial({
    color: 0xffffff, vertexColors: true, roughness: 0.68, metalness: 0.0, side: THREE.DoubleSide,
  });
  addWindSway(woodlandFernMat, windUniform, 'fern', 'giverny-woodland-fern-wind-v1');
  const fernSpecs = [];
  fernPockets.forEach((p, pIdx) => {
    const n = pIdx % 4 === 0 ? 8 : 6;
    const phase = rand() * Math.PI * 2;
    for (let k = 0; k < n; k++) {
      const a = phase + (k / n) * Math.PI * 2 + rr(-0.16, 0.16);
      const bx = p.x + Math.cos(a) * rr(0.02, 0.16);
      const bz = p.z + Math.sin(a) * rr(0.02, 0.16);
      const s = rr(0.48, 0.92) * p.scaleBias;
      fernSpecs.push({
        x: bx, y: sampleFloraBankHeight(bx, bz) - 0.015, z: bz,
        yaw: Math.atan2(Math.cos(a), Math.sin(a)),
        tiltX: rr(-0.2, 0.22) - (k === 0 ? 0.14 : 0), tiltZ: rr(-0.12, 0.12),
        sx: s * rr(0.9, 1.08), sy: s * rr(0.88, 1.12), sz: s,
        hue: rr(0.225, 0.29), light: rr(0.27, 0.39),
      });
    }
  });
  fitBotanicalListToCount(fernSpecs, 780, (base) => ({
    ...base,
    x: base.x + rr(-0.06, 0.06),
    z: base.z + rr(-0.06, 0.06),
    yaw: base.yaw + rr(-0.4, 0.4),
  }));
  const fernMesh = new THREE.InstancedMesh(woodlandFernGeo, woodlandFernMat, fernSpecs.length);
  fernMesh.name = `WoodlandFernFronds_${fernSpecs.length}`;
  fernMesh.receiveShadow = true;
  fernMesh.castShadow = true;
  fernMesh.frustumCulled = false;
  fernSpecs.forEach((f, i) => {
    tmpPos.set(f.x, f.y, f.z);
    tmpEuler.set(f.tiltX, f.yaw, f.tiltZ, 'YXZ');
    tmpQuat.setFromEuler(tmpEuler);
    tmpScale.set(f.sx, f.sy, f.sz);
    tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
    fernMesh.setMatrixAt(i, tmpMatrix);
    tmpColor.setHSL(f.hue, rr(0.4, 0.58), f.light);
    fernMesh.setColorAt(i, tmpColor);
  });
  fernMesh.instanceMatrix.needsUpdate = true;
  if (fernMesh.instanceColor) fernMesh.instanceColor.needsUpdate = true;
  group.add(fernMesh);

  // ---------------------------------------------------------------------------
  // 4d. Ultra-Restrained Wisteria Petal Fall (14 airborne, max 2-3 aloft at once) + 24 Floating
  // ---------------------------------------------------------------------------
  const fallenPetalGeo = createPetalGeometry(0.16, 0.05, 0.08, 0.35, 6, 3);
  const fallenPetalMat = new THREE.MeshStandardMaterial({
    color: 0xffffff, roughness: 0.56, metalness: 0.0, side: THREE.DoubleSide,
    emissive: new THREE.Color(0x4b356b), emissiveIntensity: 0.14,
  });
  const AIR_PETAL_COUNT = 14;
  const FLOAT_PETAL_COUNT = 24;
  const airbornePetalMesh = new THREE.InstancedMesh(fallenPetalGeo, fallenPetalMat, AIR_PETAL_COUNT);
  airbornePetalMesh.name = 'FallenWisteriaAirborne_14';
  airbornePetalMesh.castShadow = false;
  airbornePetalMesh.receiveShadow = true;
  airbornePetalMesh.frustumCulled = false;
  const floatingPetalMesh = new THREE.InstancedMesh(fallenPetalGeo, fallenPetalMat, FLOAT_PETAL_COUNT);
  floatingPetalMesh.name = 'FallenWisteriaFloating_24';
  floatingPetalMesh.castShadow = false;
  floatingPetalMesh.receiveShadow = true;
  floatingPetalMesh.frustumCulled = false;
  const lilacPalette = [new THREE.Color(0xb497e7), new THREE.Color(0xc5a8ee), new THREE.Color(0x9c7bd1), new THREE.Color(0xd2bdf2)];

  const airPetals = [];
  const airPeriod = 30.0; // uniform spacing -> always 2-3 (never more than 4) petals mid-air
  const airSpacing = airPeriod / AIR_PETAL_COUNT;
  for (let i = 0; i < AIR_PETAL_COUNT; i++) {
    airPetals.push({
      offset: i * airSpacing,
      duration: rr(4.7, 6.15),
      x0: rr(-4.1, 4.1), y0: rr(2.95, 3.85), z0: rr(-2.98, -1.95),
      phase: rand() * Math.PI * 2,
      size: rr(0.032, 0.05),
      spin: rr(0.75, 1.25),
    });
    airbornePetalMesh.setColorAt(i, lilacPalette[i % lilacPalette.length]);
  }
  if (airbornePetalMesh.instanceColor) airbornePetalMesh.instanceColor.needsUpdate = true;

  const floatPetals = [];
  for (let i = 0; i < FLOAT_PETAL_COUNT; i++) {
    const front = i < 18;
    floatPetals.push({
      x0: rr(-3.65, 3.65),
      z0: front ? rr(-2.95, -0.55) : rr(-6.85, -5.55),
      phase: rand() * Math.PI * 2,
      yaw: rand() * Math.PI * 2,
      size: rr(0.026, 0.04),
    });
    floatingPetalMesh.setColorAt(i, lilacPalette[(i + 2) % lilacPalette.length]);
  }
  if (floatingPetalMesh.instanceColor) floatingPetalMesh.instanceColor.needsUpdate = true;
  group.add(airbornePetalMesh);
  group.add(floatingPetalMesh);

  // ---------------------------------------------------------------------------
  // 4e. Clair de Lune Fireflies (~75 warm amber bokeh motes, strictly moonlit)
  // ---------------------------------------------------------------------------
  const FIREFLY_COUNT = 75;
  const fireflyPos = new Float32Array(FIREFLY_COUNT * 3);
  const fireflyPhase = new Float32Array(FIREFLY_COUNT);
  const fireflySize = new Float32Array(FIREFLY_COUNT);
  for (let i = 0; i < FIREFLY_COUNT; i++) {
    let x, y, z;
    if (i < 42) {
      const side = i % 2 === 0 ? -1 : 1;
      x = side * rr(4.85, 7.4);
      z = rr(-7.6, 1.2);
      y = Math.max(sampleFloraBankHeight(x, z), 0.05) + rr(0.32, 1.3);
    } else {
      const side = i % 2 === 0 ? -1 : 1;
      x = side * rr(2.85, 5.2);
      z = rr(-6.6, 4.4);
      y = rr(0.22, 1.05);
    }
    fireflyPos[i * 3] = x;
    fireflyPos[i * 3 + 1] = y;
    fireflyPos[i * 3 + 2] = z;
    fireflyPhase[i] = rand() * Math.PI * 2 + i * 1.7;
    fireflySize[i] = rr(2.3, 4.4);
  }
  const fireflyGeo = new THREE.BufferGeometry();
  fireflyGeo.setAttribute('position', new THREE.BufferAttribute(fireflyPos, 3));
  fireflyGeo.setAttribute('aPhase', new THREE.BufferAttribute(fireflyPhase, 1));
  fireflyGeo.setAttribute('aSize', new THREE.BufferAttribute(fireflySize, 1));
  const moonFactorUniform = { value: 0 };
  const fireflyMat = new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uMoonFactor: moonFactorUniform,
      uOpacity: { value: 0 },
      uSizeScale: {
        value: (typeof window !== 'undefined' ? Math.min(window.devicePixelRatio || 1, 2) : 1) * 20.0,
      },
    },
    vertexShader: `
      attribute float aPhase;
      attribute float aSize;
      uniform float uTime;
      uniform float uMoonFactor;
      uniform float uSizeScale;
      varying float vPulse;
      void main() {
        vec3 p = position;
        p.x += sin(uTime * 0.14 + aPhase) * 0.26 + sin(uTime * 0.08 + aPhase * 2.1) * 0.14;
        p.y += sin(uTime * 0.22 + aPhase * 1.7) * 0.13;
        p.z += cos(uTime * 0.12 + aPhase * 0.8) * 0.24;
        vec4 mvPosition = modelViewMatrix * vec4(p, 1.0);
        gl_Position = projectionMatrix * mvPosition;
        float wave = 0.5 + 0.5 * sin(uTime * (0.52 + fract(aPhase) * 0.28) + aPhase * 3.0);
        vPulse = (0.2 + 0.8 * pow(wave, 2.4)) * smoothstep(0.25, 0.8, uMoonFactor);
        gl_PointSize = clamp(aSize * uSizeScale / max(1.0, -mvPosition.z), 1.5, 18.0);
      }
    `,
    fragmentShader: `
      uniform float uOpacity;
      varying float vPulse;
      void main() {
        vec2 c = gl_PointCoord * 2.0 - 1.0;
        float r2 = dot(c, c);
        if (r2 > 1.0) discard;
        float core = exp(-r2 * 7.0);
        float halo = exp(-r2 * 2.6) * 0.34;
        float alpha = (core + halo * 1.35) * vPulse * uOpacity;
        if (alpha < 0.002) discard;
        vec3 amber = mix(vec3(1.0, 0.45, 0.06), vec3(1.0, 0.88, 0.46), core);
        gl_FragColor = vec4(amber * 2.5, alpha);
      }
    `,
    transparent: true,
    opacity: 0,
    depthWrite: false,
    depthTest: true,
    blending: THREE.AdditiveBlending,
    toneMapped: false,
  });
  const fireflyPoints = new THREE.Points(fireflyGeo, fireflyMat);
  fireflyPoints.name = 'ClairDeLuneFireflies_75';
  fireflyPoints.frustumCulled = false;
  fireflyPoints.renderOrder = 8;
  fireflyPoints.visible = false;
  group.add(fireflyPoints);

  const getMoonFactor = () => {
    const skyU = lighting && lighting.skyUniforms;
    if (skyU && skyU.uMoonFactor && Number.isFinite(skyU.uMoonFactor.value)) {
      return THREE.MathUtils.clamp(skyU.uMoonFactor.value, 0, 1);
    }
    if (lighting && Number.isFinite(lighting.uMoonFactor)) {
      return THREE.MathUtils.clamp(lighting.uMoonFactor, 0, 1);
    }
    const tod = skyU && skyU.uTimeOfDay && Number.isFinite(skyU.uTimeOfDay.value) ? skyU.uTimeOfDay.value : 0;
    const t = THREE.MathUtils.clamp((tod - 0.76) / 0.15, 0, 1);
    return t * t * (3 - 2 * t);
  };
  const petalGlowWarm = new THREE.Color(0xffc98e);
  const petalGlowMoon = new THREE.Color(0xa8c2ff);

  // ---------------------------------------------------------------------------
  // 5. Distant Soft Garden Canopy (melting into physical aerial fog)
  // ---------------------------------------------------------------------------
  const canopySpots = [];
  // Layered amphitheater pushed deeper (Z = -14..-26) with a generous sunlit garden clearing
  // carved directly behind the central bridge arch (|X| < 4.5 stays open to sky & mist).

  // 1) Flanking hedgerow shoulders: soft sunlit shrubs on left/right, never a continuous wall across center.
  for (let i = 0; i < 68; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const absX = 6.2 + (Math.floor(i / 2) / 33) * 18.5 + rr(-0.28, 0.28);
    const x = side * absX;
    const z = rr(-18.5, -13.5);
    const inner = THREE.MathUtils.clamp((absX - 6.2) / 3.8, 0, 1);
    canopySpots.push({
      x,
      y: rr(1.2, 1.65) + inner * rr(0.2, 0.75),
      z,
      rx: rr(1.35, 2.05),
      ry: rr(1.05, 1.45) + inner * 0.35,
      rz: rr(1.3, 1.85),
      cardCount: Math.floor(rr(18, 24)),
      sunBias: rr(0.58, 0.85),
    });
  }

  // 1b) Low understory shrubs beyond the side banks so bare water horizon never peeks out at frame edges.
  for (let i = 0; i < 48; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const absX = 6.4 + (Math.floor(i / 2) / 23) * 18.0 + rr(-0.3, 0.3);
    canopySpots.push({
      x: side * absX,
      y: rr(1.05, 1.85),
      z: rr(-25.0, -13.0),
      rx: rr(1.45, 2.2),
      ry: rr(1.2, 1.65),
      rz: rr(1.3, 1.9),
      cardCount: Math.floor(rr(18, 24)),
      sunBias: rr(0.55, 0.82),
    });
  }

  // 2) Layered mid/far tree crowns on the flanks (Z = -14.5..-26) framing the glade.
  for (let i = 0; i < 88; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const absX = rr(6.8, 27.5);
    const x = side * absX;
    const z = rr(-26.0, -14.5);
    const inner = THREE.MathUtils.clamp((absX - 6.8) / 4.5, 0, 1);
    const r = rr(1.7, 2.8);
    const y = rr(3.3, 4.7) + inner * rr(1.3, 3.1) + Math.sin(x * 0.22) * 0.55;
    canopySpots.push({
      x,
      y,
      z,
      rx: r * rr(1.0, 1.28),
      ry: r * rr(0.88, 1.12),
      rz: r,
      cardCount: Math.floor(rr(20, 27)),
      sunBias: rr(0.45, 0.78),
    });
  }

  // 3) Organic, asymmetric sun-dappled meadow-shrub groups flanking a meandering sky-and-mist channel
  //    (x roughly -0.9..+1.8 kept open all the way to the water/horizon so luminous light pours through).
  for (let i = 0; i < 18; i++) {
    const leftGroup = i < 9;
    const u = (i % 9) / 8;
    const x = leftGroup ? (-4.7 + u * 3.6 + rr(-0.28, 0.28)) : (2.0 + u * 2.8 + rr(-0.28, 0.28));
    const z = rr(-28.5, -21.0);
    const r = rr(0.6, 1.1);
    // Irregular heights avoid any flat-topped hedge line; deeper sets sit slightly higher for perspective.
    const depthLift = THREE.MathUtils.clamp((-z - 21.0) / 7.5, 0, 1) * rr(0.15, 0.55);
    canopySpots.push({
      x,
      y: rr(0.28, 1.02) + depthLift,
      z,
      rx: r * rr(1.05, 1.4),
      ry: r * rr(0.62, 0.95),
      rz: r,
      cardCount: Math.floor(rr(11, 17)),
      sunBias: rr(0.5, 0.88),
      airy: true,
    });
  }

  // 4) High airy sunlit crowns arching above the clearing shoulders (leaving bright sky directly over bridge crest).
  for (let i = 0; i < 24; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const x = side * rr(8.0, 15.5);
    const z = rr(-26.5, -19.0);
    const r = rr(1.4, 2.2);
    canopySpots.push({
      x,
      y: rr(7.2, 10.2),
      z,
      rx: r * 1.2,
      ry: r * 0.9,
      rz: r,
      cardCount: Math.floor(rr(14, 20)),
      sunBias: rr(0.7, 0.95),
      high: true,
    });
  }

  // 5) Side garden groves beyond the immediate banks.
  for (let i = 0; i < 34; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const x = side * rr(17.0, 28.0);
    const z = rr(-17, 5);
    const r = rr(1.6, 2.7);
    canopySpots.push({
      x,
      y: rr(2.4, 5.6),
      z,
      rx: r * 1.2,
      ry: r,
      rz: r,
      cardCount: Math.floor(rr(20, 26)),
      sunBias: rr(0.4, 0.7),
    });
  }

  // Far-cove low shaded willow understorey: bridges mossy stones -> cove shrubs -> tree amphitheatre,
  // while keeping |X| < 4.7 open for the luminous central sky-and-mist clearing.
  for (let i = 0; i < 34; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const absX = 4.9 + (Math.floor(i / 2) / 16) * 8.4 + rr(-0.22, 0.22);
    const x = side * absX;
    const z = rr(-13.5, -9.5);
    const ground = sampleFloraBankHeight(x, z);
    canopySpots.push({
      x,
      y: Math.max(ground, 0.12) + rr(0.48, 0.92),
      z,
      rx: rr(0.95, 1.5),
      ry: rr(0.52, 0.88),
      rz: rr(0.85, 1.3),
      cardCount: Math.floor(rr(14, 20)),
      sunBias: rr(0.34, 0.62),
      airy: true,
    });
  }

  // Layered feathery multi-lobe botanical tree crowns (true 3D folded leaves, zero flat cards / alphaTest).
  const canopyLobeGeometries = [
    createFeatheryCanopyLobeGeometry(4101),
    createFeatheryCanopyLobeGeometry(4202),
    createFeatheryCanopyLobeGeometry(4303),
  ];
  const canopyLobeMaterial = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    vertexColors: true,
    side: THREE.DoubleSide,
    roughness: 0.78,
    metalness: 0.0,
    alphaTest: 0,
    emissive: new THREE.Color(0x263a17),
    emissiveIntensity: 0.1,
  });
  addWindSway(canopyLobeMaterial, windUniform, 'still', 'giverny-canopy-lobes-3d-v1', {
    lighting,
    transColor: '#8cba46',
    transStrength: 0.12,
    undersideColor: '#6d9482',
    undersideMix: 0.22,
    wrapStrength: 0.08,
  });

  const canopyLobeBuckets = [[], [], []];
  for (const c of canopySpots) {
    const lobeCount = c.airy ? (c.high ? 11 : 9) : (c.cardCount >= 20 ? 14 : 12);
    for (let k = 0; k < lobeCount; k++) {
      // Asymmetric multi-lobe crown architecture: one crown leader, sunlit upper lobes, wider cool lower lobes.
      let x, y, z, lobeScale;
      if (k === 0) {
        x = c.x + rr(-0.16, 0.16) * c.rx;
        y = c.y + rr(0.24, 0.48) * c.ry;
        z = c.z + rr(-0.16, 0.16) * c.rz;
        lobeScale = Math.min(c.rx, c.ry) * rr(0.56, 0.7);
      } else if (k < Math.ceil(lobeCount * 0.48)) {
        const a = k * 2.39996 + rr(-0.3, 0.3);
        const radFrac = rr(0.22, 0.58);
        const elev = rr(0.32, 0.98);
        x = c.x + Math.cos(a) * Math.cos(elev) * c.rx * radFrac;
        y = c.y + Math.sin(elev) * c.ry * rr(0.45, 0.85);
        z = c.z + Math.sin(a) * Math.cos(elev) * c.rz * radFrac;
        lobeScale = Math.min(c.rx, c.ry) * rr(0.52, 0.66);
      } else {
        const a = k * 2.39996 + Math.PI * 0.4 + rr(-0.35, 0.35);
        const radFrac = rr(0.42, 0.78);
        const elev = rr(-0.42, 0.18);
        x = c.x + Math.cos(a) * Math.cos(elev) * c.rx * radFrac;
        y = c.y + Math.sin(elev) * c.ry * rr(0.55, 0.95);
        z = c.z + Math.sin(a) * Math.cos(elev) * c.rz * radFrac;
        lobeScale = Math.min(c.rx, c.ry) * rr(0.54, 0.72);
      }
      lobeScale = THREE.MathUtils.clamp(lobeScale, 0.62, 1.7);

      // Preserve the luminous glade corridor behind the bridge arch (no stray blobs into sky window).
      const edgeHalfWidth = 7.2 - Math.max(0, y - 4.5) * 0.6 + 0.45 * Math.sin(y * 1.6 + z * 0.55);
      const absX = Math.abs(x);
      let sizeScale = 1.0;
      if (!c.airy && y < 8.2 && absX < edgeHalfWidth) {
        if (absX < edgeHalfWidth - 0.7) continue;
        sizeScale = 0.5 + 0.5 * THREE.MathUtils.clamp((absX - (edgeHalfWidth - 0.7)) / 0.7, 0, 1);
      }
      if (c.high && absX < 5.8) continue;

      const hNorm = THREE.MathUtils.clamp((y - (c.y - c.ry)) / Math.max(0.4, c.ry * 1.95), 0, 1);
      const bucketIdx = Math.floor(rand() * 3) % 3;
      canopyLobeBuckets[bucketIdx].push({
        x,
        y,
        z,
        sx: lobeScale * sizeScale * rr(1.02, 1.26),
        sy: lobeScale * sizeScale * rr(0.82, 1.04),
        sz: lobeScale * sizeScale * rr(0.98, 1.22),
        yaw: rand() * Math.PI * 2,
        tiltX: rr(-0.2, 0.2),
        tiltZ: rr(-0.2, 0.2),
        sun: THREE.MathUtils.clamp(c.sunBias * 0.38 + hNorm * 0.72 + rr(-0.1, 0.1), 0, 1),
      });
    }
  }

  const canopyShadeTint = new THREE.Color(0.48, 0.68, 0.82); // deep cool blue-green shaded undersides
  const canopySunTint = new THREE.Color(1.18, 1.12, 0.66);   // warm sunlit chartreuse upper tips
  const canopyTintA = new THREE.Color();
  canopyLobeBuckets.forEach((bucket, bIdx) => {
    const mesh = new THREE.InstancedMesh(canopyLobeGeometries[bIdx], canopyLobeMaterial, bucket.length);
    mesh.name = `FarShoreFeatheryTreeCrowns_${bIdx}`;
    mesh.receiveShadow = true;
    mesh.castShadow = false;
    mesh.frustumCulled = false;
    bucket.forEach((lobe, i) => {
      tmpPos.set(lobe.x, lobe.y, lobe.z);
      tmpEuler.set(lobe.tiltX, lobe.yaw, lobe.tiltZ, 'YXZ');
      tmpQuat.setFromEuler(tmpEuler);
      tmpScale.set(lobe.sx, lobe.sy, lobe.sz);
      tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
      mesh.setMatrixAt(i, tmpMatrix);
      canopyTintA.copy(canopyShadeTint).lerp(canopySunTint, lobe.sun).multiplyScalar(rr(0.94, 1.06));
      mesh.setColorAt(i, canopyTintA);
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    group.add(mesh);
  });

  // ---------------------------------------------------------------------------
  // Per-frame deterministic update: gentle water breathing & GPU wind
  // ---------------------------------------------------------------------------
  const stamenOffsetPos = new THREE.Vector3();
  const stamenScale = new THREE.Vector3();
  const stamenMatrix = new THREE.Matrix4();
  const identityQuat = new THREE.Quaternion();

  function update(time, dt) {
    const t = Number.isFinite(time) ? time : 0;
    windUniform.value = t;

    for (let i = 0; i < PAD_COUNT; i++) {
      const p = pads[i];
      const w = waveAt(p.x, p.z, t);
      const y = 0.0165 + w * 0.62; // always safely above the Y=0.004 contact meniscus
      const bobPitch = Math.sin(t * 0.58 + p.phase) * 0.014;
      const bobRoll = Math.cos(t * 0.51 + p.phase * 1.3) * 0.014;
      tmpPos.set(p.x, y, p.z);
      tmpEuler.set(p.tiltX + bobPitch, p.rot, p.tiltZ + bobRoll, 'YXZ');
      tmpQuat.setFromEuler(tmpEuler);
      tmpScale.set(p.r, p.curl || 1, p.r);
      tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
      padMesh.setMatrixAt(i, tmpMatrix);
    }
    padMesh.instanceMatrix.needsUpdate = true;

    for (let f = 0; f < LILY_COUNT; f++) {
      const fl = flowers[f];
      const host = pads[fl.padIndex];
      const fx = host.x + fl.offsetX;
      const fz = host.z + fl.offsetZ;
      const w = waveAt(fx, fz, t);
      const padY = 0.0165 + waveAt(host.x, host.z, t) * 0.62;
      tmpPos.set(fx, padY + 0.009 + w * 0.25, fz);
      tmpEuler.set(Math.sin(t * 0.52 + fl.phase) * 0.022, fl.yaw, Math.cos(t * 0.47 + fl.phase) * 0.022, 'YXZ');
      tmpQuat.setFromEuler(tmpEuler);
      tmpScale.set(1, 1, 1);
      tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);

      const baseIndex = f * PETALS_PER_FLOWER;
      for (let k = 0; k < PETALS_PER_FLOWER; k++) {
        tmpMatrixB.multiplyMatrices(tmpMatrix, fl.localMatrices[k]);
        petalMesh.setMatrixAt(baseIndex + k, tmpMatrixB);
      }

      stamenOffsetPos.set(0, 0.011, 0);
      const stamenMul = (fl.stamenScale === undefined ? 1 : fl.stamenScale) * fl.scale * 1.48;
      stamenScale.set(stamenMul, stamenMul, stamenMul);
      tmpMatrixB.compose(stamenOffsetPos, identityQuat, stamenScale);
      stamenMatrix.multiplyMatrices(tmpMatrix, tmpMatrixB);
      stamenMesh.setMatrixAt(f, stamenMatrix);
    }
    petalMesh.instanceMatrix.needsUpdate = true;
    stamenMesh.instanceMatrix.needsUpdate = true;

    // Moonlight state shared by inner-petal sheen and *Clair de Lune* fireflies.
    const moonNow = getMoonFactor();
    moonFactorUniform.value = moonNow;
    const skyU = lighting && lighting.skyUniforms;
    const sunY = skyU && skyU.uSunDir ? skyU.uSunDir.value.y : 0.5;
    const sunGlowFactor = THREE.MathUtils.clamp(sunY * 2.2 + 0.35, 0.35, 1.0);
    petalGlowColorUniform.value.copy(petalGlowWarm).lerp(petalGlowMoon, moonNow);
    petalGlowStrengthUniform.value = THREE.MathUtils.lerp(0.095 * sunGlowFactor, 0.045, moonNow);

    const flyOpacity = moonNow <= 0.25 ? 0 : THREE.MathUtils.smoothstep(moonNow, 0.25, 0.78) * 0.85;
    fireflyMat.uniforms.uTime.value = t;
    fireflyMat.uniforms.uOpacity.value = flyOpacity;
    fireflyMat.opacity = flyOpacity;
    fireflyPoints.visible = flyOpacity > 0.0005;

    // Deterministic sparse spiral fall: exact staggered period keeps 2–3 petals aloft.
    for (let i = 0; i < AIR_PETAL_COUNT; i++) {
      const p = airPetals[i];
      const cycle = ((t + p.offset) % airPeriod + airPeriod) % airPeriod;
      if (cycle < p.duration) {
        const u = cycle / p.duration;
        const fade = THREE.MathUtils.smoothstep(u, 0, 0.04) * (1 - THREE.MathUtils.smoothstep(u, 0.86, 1));
        const ang = p.phase + u * 7.5;
        const rSpiral = 0.06 + 0.3 * Math.sin(u * Math.PI);
        const px = p.x0 + Math.cos(ang) * rSpiral + u * 0.55;
        const py = THREE.MathUtils.lerp(p.y0, 0.014, u);
        const pz = p.z0 + Math.sin(ang) * rSpiral + u * 0.3;
        tmpPos.set(px, py, pz);
        tmpEuler.set(u * 6 * p.spin + p.phase, p.phase + t * 0.35, Math.sin(u * 9 + p.phase) * 0.85, 'YXZ');
        tmpQuat.setFromEuler(tmpEuler);
        const s = p.size * Math.max(0, fade);
        tmpScale.set(s, s, s * 1.2);
      } else {
        tmpPos.set(0, -5, 0);
        tmpQuat.identity();
        tmpScale.set(0, 0, 0);
      }
      tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
      airbornePetalMesh.setMatrixAt(i, tmpMatrix);
    }
    airbornePetalMesh.instanceMatrix.needsUpdate = true;

    for (let i = 0; i < FLOAT_PETAL_COUNT; i++) {
      const p = floatPetals[i];
      const x = p.x0 + Math.sin(t * 0.045 + p.phase) * 0.3 + Math.sin(t * 0.013 + p.phase * 1.7) * 0.18;
      const z = p.z0 + Math.cos(t * 0.038 + p.phase) * 0.24;
      const y = 0.012 + waveAt(x, z, t) * 0.45;
      tmpPos.set(x, y, z);
      tmpEuler.set(Math.sin(t * 0.3 + p.phase) * 0.06, p.yaw + Math.sin(t * 0.06 + p.phase) * 0.28, Math.cos(t * 0.27 + p.phase) * 0.06, 'YXZ');
      tmpQuat.setFromEuler(tmpEuler);
      tmpScale.set(p.size, p.size, p.size * 1.2);
      tmpMatrix.compose(tmpPos, tmpQuat, tmpScale);
      floatingPetalMesh.setMatrixAt(i, tmpMatrix);
    }
    floatingPetalMesh.instanceMatrix.needsUpdate = true;
  }

  // Initialize transforms once at t = 0 so static inspection sees populated matrices.
  update(0, 0);

  return { group, update };
}
