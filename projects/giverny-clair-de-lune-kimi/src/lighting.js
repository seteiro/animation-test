import * as THREE from 'three';

/**
 * GIVERNY — Module 2 (Deep-Craft E1):
 * 4-Mood Physical Atmosphere (Morning · Noon · Golden · Clair de Lune), Multi-Layer Sculpted Clouds,
 * HG Silver-Lining Forward Scattering, Full Moon + Lunar Maria, Twinkling Stars, PMREM IBL & Moonbeams.
 * Pure ES module, Three.js r170, zero external assets.
 */

// t = 0.00..0.22 Morning | 0.35..0.52 Noon | 0.65..0.76 Golden | 0.85..1.00 Clair de Lune
const STOPS = [0.0, 0.14, 0.22, 0.35, 0.44, 0.52, 0.65, 0.71, 0.76, 0.85, 1.0];

const KEYS = [
  { // 0.00 — Soft Golden-Mist Morning
    azimuth: -1.14, elevation: 0.36, sunColor: '#ffc37a', sunIntensity: 3.20,
    skyTop: '#5889c6', skyMid: '#8fb4dc', skyHorizon: '#f2d4b3', fogColor: '#e8cfb6',
    hemiSky: '#a5c8f4', hemiGround: '#4d5a35', hemiIntensity: 0.70, fogDensity: 0.0225,
    mieStrength: 0.125, beamIntensity: 0.145, envIntensity: 0.76,
    cloudCover: 0.54, cloudLit: '#fff0d3', cloudBelly: '#9ba8bf', cirrusColor: '#ffe3c6', cirrusStrength: 0.26, silverBoost: 0.85,
  },
  { // 0.14 — Morning Hero (3/4 front-left raking sun, dappled bridge shadows)
    azimuth: -1.10, elevation: 0.42, sunColor: '#ffcc88', sunIntensity: 3.35,
    skyTop: '#4a82c8', skyMid: '#84addb', skyHorizon: '#efd4b6', fogColor: '#e6d0ba',
    hemiSky: '#9ec5f2', hemiGround: '#4c5934', hemiIntensity: 0.68, fogDensity: 0.0205,
    mieStrength: 0.09, beamIntensity: 0.12, envIntensity: 0.74,
    cloudCover: 0.56, cloudLit: '#fff2d8', cloudBelly: '#98a5bc', cirrusColor: '#ffe8d2', cirrusStrength: 0.24, silverBoost: 0.90,
  },
  { // 0.22 — Late Morning
    azimuth: -1.04, elevation: 0.54, sunColor: '#ffdc9f', sunIntensity: 3.38,
    skyTop: '#3c7cc8', skyMid: '#77a5d8', skyHorizon: '#dce8ef', fogColor: '#d5e3ed',
    hemiSky: '#9bc4f2', hemiGround: '#475e32', hemiIntensity: 0.67, fogDensity: 0.0175,
    mieStrength: 0.075, beamIntensity: 0.065, envIntensity: 0.72,
    cloudCover: 0.50, cloudLit: '#fff8ea', cloudBelly: '#8098bd', cirrusColor: '#f2f7ff', cirrusStrength: 0.20, silverBoost: 0.85,
  },
  { // 0.35 — Crisp Early Noon
    azimuth: -0.90, elevation: 0.88, sunColor: '#ffefd2', sunIntensity: 3.42,
    skyTop: '#2a70c8', skyMid: '#609bd9', skyHorizon: '#c8e2f2', fogColor: '#c5deed',
    hemiSky: '#8fc0f6', hemiGround: '#405d33', hemiIntensity: 0.66, fogDensity: 0.0115,
    mieStrength: 0.055, beamIntensity: 0.022, envIntensity: 0.72,
    cloudCover: 0.45, cloudLit: '#ffffff', cloudBelly: '#7999c6', cirrusColor: '#eef6ff', cirrusStrength: 0.16, silverBoost: 0.80,
  },
  { // 0.44 — Crisp Sunlit Giverny Summer Noon (azure sky, luminous cumulus)
    azimuth: -0.84, elevation: 1.02, sunColor: '#fff3dc', sunIntensity: 3.45,
    skyTop: '#2470cc', skyMid: '#5598dc', skyHorizon: '#c6e2f4', fogColor: '#bed9eb',
    hemiSky: '#8bbdff', hemiGround: '#3f5e32', hemiIntensity: 0.68, fogDensity: 0.010,
    mieStrength: 0.048, beamIntensity: 0.015, envIntensity: 0.74,
    cloudCover: 0.48, cloudLit: '#ffffff', cloudBelly: '#7696c6', cirrusColor: '#f2f8ff', cirrusStrength: 0.14, silverBoost: 0.80,
  },
  { // 0.52 — Noon Tail
    azimuth: -0.72, elevation: 0.92, sunColor: '#ffecc8', sunIntensity: 3.40,
    skyTop: '#2d70c6', skyMid: '#639fd8', skyHorizon: '#cee3ef', fogColor: '#c8ddea',
    hemiSky: '#92bff2', hemiGround: '#415d33', hemiIntensity: 0.67, fogDensity: 0.0115,
    mieStrength: 0.06, beamIntensity: 0.025, envIntensity: 0.73,
    cloudCover: 0.47, cloudLit: '#fffaf0', cloudBelly: '#7a97c0', cirrusColor: '#f6f3ee', cirrusStrength: 0.17, silverBoost: 0.85,
  },
  { // 0.65 — Entering Golden Hour
    azimuth: 0.98, elevation: 0.36, sunColor: '#ffb25c', sunIntensity: 3.30,
    skyTop: '#3a6aa8', skyMid: '#8ba4c8', skyHorizon: '#f8c48c', fogColor: '#ebc399',
    hemiSky: '#a7c0e8', hemiGround: '#524f30', hemiIntensity: 0.67, fogDensity: 0.018,
    mieStrength: 0.11, beamIntensity: 0.12, envIntensity: 0.76,
    cloudCover: 0.51, cloudLit: '#ffd494', cloudBelly: '#7b7396', cirrusColor: '#ffc2a0', cirrusStrength: 0.30, silverBoost: 1.05,
  },
  { // 0.71 — Amber-Coral Golden Hour Peak (low side-right sun, golden sunbeams)
    azimuth: 1.36, elevation: 0.24, sunColor: '#ff9642', sunIntensity: 3.12,
    skyTop: '#385f96', skyMid: '#7d8fb8', skyHorizon: '#f7a86c', fogColor: '#e59f7c',
    hemiSky: '#9eaad4', hemiGround: '#57462c', hemiIntensity: 0.66, fogDensity: 0.0215,
    mieStrength: 0.155, beamIntensity: 0.175, envIntensity: 0.78,
    cloudCover: 0.54, cloudLit: '#ffc47e', cloudBelly: '#6c5b80', cirrusColor: '#ffae8e', cirrusStrength: 0.42, silverBoost: 1.25,
  },
  { // 0.76 — Golden End (uMoonFactor = 0, dusk transition begins immediately after)
    azimuth: 1.46, elevation: 0.19, sunColor: '#ff8748', sunIntensity: 2.85,
    skyTop: '#2c4675', skyMid: '#636f99', skyHorizon: '#d9886c', fogColor: '#b97f74',
    hemiSky: '#8594c4', hemiGround: '#4a4030', hemiIntensity: 0.62, fogDensity: 0.022,
    mieStrength: 0.15, beamIntensity: 0.13, envIntensity: 0.78,
    cloudCover: 0.49, cloudLit: '#f5a577', cloudBelly: '#594d72', cirrusColor: '#e8988a', cirrusStrength: 0.36, silverBoost: 1.15,
  },
  { // 0.85 — Clair de Lune (deep Prussian-indigo sky, #bdd6ff moonlight at intensity 1.95)
    azimuth: 1.46, elevation: 0.19, sunColor: '#bdd6ff', sunIntensity: 1.95,
    skyTop: '#091226', skyMid: '#1d3152', skyHorizon: '#354b6b', fogColor: '#354b6b',
    hemiSky: '#92b6f4', hemiGround: '#354b66', hemiIntensity: 1.12, fogDensity: 0.0165,
    mieStrength: 0.0, beamIntensity: 0.16, envIntensity: 1.25,
    cloudCover: 0.40, cloudLit: '#6d8dc0', cloudBelly: '#17243d', cirrusColor: '#6f94cf', cirrusStrength: 0.18, silverBoost: 0.55,
  },
  { // 1.00 — Deep Clair de Lune
    azimuth: 1.46, elevation: 0.19, sunColor: '#bdd6ff', sunIntensity: 1.95,
    skyTop: '#091226', skyMid: '#1d3152', skyHorizon: '#354b6b', fogColor: '#354b6b',
    hemiSky: '#92b6f4', hemiGround: '#354b66', hemiIntensity: 1.12, fogDensity: 0.0165,
    mieStrength: 0.0, beamIntensity: 0.16, envIntensity: 1.25,
    cloudCover: 0.40, cloudLit: '#6d8dc0', cloudBelly: '#17243d', cirrusColor: '#6f94cf', cirrusStrength: 0.18, silverBoost: 0.55,
  },
];

for (const k of KEYS) {
  k.sunColorC = new THREE.Color(k.sunColor);
  k.skyTopC = new THREE.Color(k.skyTop);
  k.skyMidC = new THREE.Color(k.skyMid);
  k.skyHorizonC = new THREE.Color(k.skyHorizon);
  k.fogColorC = new THREE.Color(k.fogColor);
  k.hemiSkyC = new THREE.Color(k.hemiSky);
  k.hemiGroundC = new THREE.Color(k.hemiGround);
  k.cloudLitC = new THREE.Color(k.cloudLit);
  k.cloudBellyC = new THREE.Color(k.cloudBelly);
  k.cirrusColorC = new THREE.Color(k.cirrusColor);
}

function smooth01(x) {
  const t = Math.max(0, Math.min(1, x));
  return t * t * (3 - 2 * t);
}

function findSegment(t) {
  if (t <= STOPS[0]) return { i: 0, f: 0 };
  const last = STOPS.length - 1;
  if (t >= STOPS[last]) return { i: last - 1, f: 1 };
  for (let i = 0; i < last; i++) {
    if (t <= STOPS[i + 1]) {
      const f = (t - STOPS[i]) / (STOPS[i + 1] - STOPS[i]);
      return { i, f: smooth01(f) };
    }
  }
  return { i: last - 1, f: 1 };
}

const ATMOS_GLSL = /* glsl */ `
uniform vec3 uSunDir;
uniform vec3 uMoonDir;
uniform float uMoonFactor;
uniform vec3 uSunColor;
uniform vec3 uSkyTop;
uniform vec3 uSkyMid;
uniform vec3 uSkyHorizon;
uniform vec3 uFogColor;
uniform float uMieStrength;
uniform float uTimeOfDay;

float hgPhase(float mu, float g) {
  float g2 = g * g;
  return (1.0 - g2) / (12.5663706 * pow(max(1.0 + g2 - 2.0 * g * mu, 1e-4), 1.5));
}

vec3 atmosphereBase(vec3 dir, float withDisc) {
  float y = dir.y;
  float mu = dot(dir, uSunDir);
  float zen = clamp(y, 0.0, 1.0);
  float dayFactor = 1.0 - uMoonFactor;

  // Horizon -> mid -> zenith three-band optical-depth gradient
  float lowCurve = 1.0 - exp(-max(y, 0.0) * 7.5);
  float highCurve = 1.0 - exp(-max(y - 0.08, 0.0) * 3.6);
  vec3 sky = mix(uSkyHorizon, uSkyMid, clamp(lowCurve, 0.0, 1.0));
  sky = mix(sky, uSkyTop, clamp(highCurve, 0.0, 1.0));

  // Daylight Rayleigh + Mie scattering (fades cleanly into moonlit night)
  float rayleighPhase = 0.75 + 0.25 * (1.0 + mu * mu);
  sky *= mix(1.0, rayleighPhase, 0.32 * dayFactor);
  float mie1 = hgPhase(mu, 0.76) * 12.5663706;
  float mieWide = hgPhase(mu, 0.52) * 12.5663706;
  float horizonGlow = exp(-max(y, 0.0) * 4.5);
  sky += uSunColor * (mie1 * 0.022 + mieWide * 0.055) * (0.75 + horizonGlow * 0.85) * (uMieStrength / 0.08) * dayFactor;
  sky += uFogColor * mieWide * 0.028 * horizonGlow * dayFactor;

  // Solar aureole & crisp soft-limbed solar disc (zero by Clair de Lune)
  float aureole = pow(max(mu, 0.0), 180.0) * 0.55 + pow(max(mu, 0.0), 24.0) * 0.14;
  sky += uSunColor * aureole * (0.85 + 0.3 * (1.0 - zen)) * dayFactor;
  if (withDisc > 0.5 && uMoonFactor < 0.99) {
    float disc = smoothstep(0.999905, 0.999948, mu) * dayFactor;
    float limb = mix(0.78, 1.0, smoothstep(0.999905, 0.99997, mu));
    sky += uSunColor * disc * limb * 16.0 * dayFactor;
  }

  // Broad cool moonlit atmospheric scatter lobe around visible full moon
  float muM = max(dot(dir, uMoonDir), 0.0);
  sky += vec3(0.24, 0.38, 0.68) * (pow(muM, 18.0) * 0.030 + pow(muM, 90.0) * 0.085) * uMoonFactor;

  // Seamless aerial-perspective horizon blend matching scene FogExp2 exact color
  float fogBand = exp(-max(y, 0.0) * 26.0) * 0.85;
  sky = mix(sky, uFogColor, clamp(fogBand, 0.0, 1.0));

  float below = smoothstep(0.015, -0.10, y);
  vec3 belowCol = mix(uFogColor, uSkyMid * 0.45 + uFogColor * 0.35, smoothstep(0.0, -0.22, y));
  return mix(sky, belowCol, below);
}
`;

const SKY_VERT = /* glsl */ `
varying vec3 vWorldPos;
void main() {
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vWorldPos = wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`;

const SKY_FRAG = /* glsl */ `
${ATMOS_GLSL}
uniform float uTime;
uniform vec3 uCloudLit;
uniform vec3 uCloudBelly;
uniform vec3 uCirrusColor;
uniform float uCloudCover;
uniform float uCirrusStrength;
uniform float uSilverBoost;
varying vec3 vWorldPos;

float hash21(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}

vec3 hash33(vec3 p3) {
  p3 = fract(p3 * vec3(0.1031, 0.1030, 0.0973));
  p3 += dot(p3, p3.yxz + 33.33);
  return fract((p3.xxy + p3.yxx) * p3.zyx);
}

// C2-continuous quintic value noise (no grid creases on sculpted cloud edges)
float noise2(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(mix(hash21(i), hash21(i + vec2(1.0, 0.0)), u.x),
             mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x), u.y);
}

const mat2 CROT = mat2(0.80, -0.60, 0.60, 0.80);

float fbm4(vec2 p) {
  float f = 0.0;
  float amp = 0.5;
  for (int i = 0; i < 4; i++) {
    f += amp * noise2(p);
    p = CROT * p * 2.07 + vec2(13.1, 7.7);
    amp *= 0.5;
  }
  return f / 0.9375;
}

// Coherent cumulus bank + rounded cauliflower lobes; gentle warp avoids marbled swirl contours
float cumulusDensity(vec2 p, float coverLevel) {
  float macro = noise2(p * 0.85 + vec2(3.1, 7.4)) * 0.60 + noise2(p * 1.70 + vec2(9.2, 1.7)) * 0.40;
  vec2 w = vec2(noise2(p * 1.8 + vec2(0.0, 4.2)), noise2(p * 1.8 + vec2(6.3, 1.1))) - 0.5;
  float billow = fbm4(p * 2.1 + w * 0.34);
  float puff = noise2(p * 8.0) * 0.62 + noise2(p * 16.0) * 0.38;
  float field = macro * 0.34 + billow * 0.66 + (puff - 0.5) * 0.06;
  return smoothstep(coverLevel, coverLevel + 0.10, field);
}

// High-altitude fibrous mare's-tail cirrus streaks
float cirrusField(vec2 p) {
  float c = cos(0.52);
  float s = sin(0.52);
  vec2 r = mat2(c, -s, s, c) * p;
  vec2 q = vec2(r.x * 0.62, r.y * 3.6);
  float warp = noise2(q * 0.55) * 0.9 + noise2(q * 1.1 + 7.3) * 0.35;
  float bands = noise2(vec2(q.x * 0.9 + warp, q.y * 1.6)) * 0.55
              + noise2(vec2(q.x * 2.1 - warp, q.y * 3.4 + 4.1)) * 0.30
              + noise2(vec2(q.x * 4.6 + warp * 2.0, q.y * 7.5)) * 0.15;
  float fibers = noise2(vec2(q.x * 3.4 + warp * 2.2, q.y * 34.0)) * 0.65
               + noise2(vec2(q.x * 6.2, q.y * 62.0)) * 0.35;
  return smoothstep(0.44, 0.79, bands) * (0.28 + 0.95 * fibers);
}

// Multi-magnitude starfield with center-confined points (never clipped at cell borders)
float starLayer(vec3 dir, float scale, float keepProb, float sizeScale, float time) {
  vec3 p = dir * scale;
  vec3 id = floor(p);
  vec3 f = fract(p) - 0.5;
  vec3 h = hash33(id);
  if (h.x > keepProb) return 0.0;
  vec2 starOff = (h.yz - 0.5) * 0.36;
  float d = length(f.xy - starOff) + abs(f.z) * 0.22;
  float radius = mix(0.048, 0.13, pow(h.z, 3.0)) * sizeScale;
  float core = smoothstep(radius, radius * 0.18, d);
  float mag = pow(h.z, 2.4) * 1.6 + 0.08;
  float twinkle = 0.78 + 0.22 * sin(time * (0.35 + h.y * 0.55) + h.z * 61.7);
  return core * mag * twinkle;
}

void main() {
  vec3 dir = normalize(vWorldPos - cameraPosition);
  vec3 color = atmosphereBase(dir, 1.0);

  float night = uMoonFactor;
  float muSun = dot(dir, uSunDir);
  float muMoon = dot(dir, uMoonDir);

  // Subtle twinkling multi-magnitude stars (strictly zero by day)
  if (night > 0.001 && dir.y > 0.04) {
    float starMask = smoothstep(0.07, 0.32, dir.y) * night;
    float s1 = starLayer(dir, 230.0, 0.24, 1.0, uTime);
    float s2 = starLayer(dir + vec3(17.3, 5.1, -9.2), 390.0, 0.30, 0.85, uTime * 1.23 + 4.0);
    color += vec3(0.78, 0.88, 1.0) * (s1 + s2 * 0.55) * starMask * 1.55;
  }

  // Luminous full moon: atmospheric halo, crisp limb-darkened disc, procedural lunar maria
  float moonDiscMask = 0.0;
  vec3 moonDiscCol = vec3(0.0);
  if (night > 0.001 && muMoon > 0.5) {
    vec3 mRight = normalize(cross(vec3(0.0, 1.0, 0.0), uMoonDir));
    vec3 mUp = normalize(cross(uMoonDir, mRight));
    float forward = max(dot(dir, uMoonDir), 0.1);
    vec2 mp = vec2(dot(dir, mRight), dot(dir, mUp)) / forward;
    float mp2 = dot(mp, mp);

    float haloTight = exp(-mp2 / 0.00055) * 0.55;
    float haloMid = exp(-mp2 / 0.0065) * 0.16;
    float haloWide = pow(max(muMoon, 0.0), 20.0) * 0.045;
    vec3 haloCol = mix(vec3(0.36, 0.52, 0.86), vec3(0.68, 0.82, 1.0), exp(-mp2 / 0.001));
    color += haloCol * (haloTight + haloMid + haloWide) * night;

    float R = 0.0178;
    float r = length(mp);
    moonDiscMask = smoothstep(R, R - 0.0009, r);
    if (moonDiscMask > 0.001) {
      vec2 q = mp / R;
      float nz = sqrt(max(1.0 - dot(q, q), 0.0));
      vec2 mq = mat2(0.92, -0.39, 0.39, 0.92) * q;
      vec2 mw = vec2(noise2(mq * 2.3 + 1.7), noise2(mq * 2.3 + 8.4)) - 0.5;
      float mariaField = noise2((mq + mw * 0.7) * 2.4) * 0.58
                       + noise2((mq - mw * 0.5) * 5.2 + 3.1) * 0.29
                       + noise2(mq * 11.5) * 0.13;
      float maria = smoothstep(0.46, 0.63, mariaField);
      float grain = 0.90 + 0.20 * noise2(mq * 26.0) + 0.08 * noise2(mq * 55.0);
      float surfaceAlbedo = mix(1.0, 0.52, maria) * grain;
      float limb = mix(0.76, 1.0, pow(nz, 0.38));
      moonDiscCol = vec3(1.55, 1.74, 2.02) * surfaceAlbedo * limb;
      color = mix(color, moonDiscCol, moonDiscMask * smoothstep(0.02, 0.42, night));
    }
  }

  // Lower Layer: sculpted billowing cumulus with directional self-shadowing & HG silver linings
  if (dir.y > 0.005) {
    float horizonMask = smoothstep(0.025, 0.14, dir.y);
    vec2 cuv = dir.xz / (dir.y + 0.28);
    vec2 wind = vec2(uTime * 0.0042, uTime * 0.0015);
    vec2 cp = cuv * 0.95 + wind + vec2(2.6, 5.1);
    float coverLevel = mix(0.60, 0.50, uCloudCover);

    float d0 = cumulusDensity(cp, coverLevel);

    if (d0 > 0.002 && horizonMask > 0.001) {
      // March toward active light (uSunDir = Sun by day, visible Moon direction by night)
      vec2 lightStep = uSunDir.xz / max(uSunDir.y, 0.24) * 0.42;
      float stepLen = length(lightStep);
      if (stepLen > 1.1) lightStep *= 1.1 / stepLen;

      float d1 = cumulusDensity(cp + lightStep * 0.5, coverLevel);
      float d2 = cumulusDensity(cp + lightStep * 1.15, coverLevel);

      // Thicker cloud-bank cores cast deeper internal shadows than thin outer billows
      float coreThick = mix(0.45, 1.0, d0);
      float opticalDepth = (d1 * 2.2 + d2 * 1.6 + d0 * 0.45) * coreThick;
      float trans = exp(-opticalDepth * 1.35);
      float gradLit = clamp((d0 - d1) * 3.0 + 0.46, 0.0, 1.0);
      float powder = 1.0 - exp(-d0 * 3.5);
      float litAmt = clamp((trans * 0.74 + gradLit * 0.34 * trans) * mix(0.78, 1.08, powder), 0.0, 1.0);

      vec3 ambientBelly = uCloudBelly * (0.88 + 0.22 * gradLit);
      vec3 cloudCol = mix(ambientBelly, uCloudLit, pow(litAmt, 0.78));

      // Henyey-Greenstein forward-scattering silver linings on optically thin cloud rims (bounded so no blowout)
      float muL = mix(muSun, muMoon, night);
      float phaseForward = min(hgPhase(muL, 0.66) * 12.5663706, 14.0);
      float phaseWide = hgPhase(muL, 0.45) * 12.5663706;
      float edgeThin = (1.0 - d0 * 0.72) * (0.35 + 0.65 * gradLit);
      float silver = (phaseForward * 0.032 + phaseWide * 0.018) * edgeThin
                   + pow(max(muL, 0.0), 40.0) * (1.0 - d0 * 0.6) * 0.30;
      cloudCol += mix(uSunColor, vec3(0.76, 0.87, 1.0), night) * silver * uSilverBoost;

      float hazeMix = exp(-max(dir.y, 0.0) * 10.0) * 0.62;
      cloudCol = mix(cloudCol, uFogColor, clamp(hazeMix, 0.0, 0.72));

      float cloudAlpha = smoothstep(0.02, 0.44, d0) * horizonMask * mix(0.88, 0.97, smoothstep(0.2, 0.8, d0));
      color = mix(color, cloudCol, clamp(cloudAlpha, 0.0, 0.96));
      // Faint veiling attenuation so the full moon still glows luminously through thin cloud
      color += moonDiscCol * moonDiscMask * clamp(cloudAlpha, 0.0, 0.96) * 0.55 * smoothstep(0.02, 0.42, night);
    }

    // Upper Layer: delicate fibrous high-altitude cirrus streaks
    vec2 cirUV = dir.xz / (dir.y + 0.26) * 1.35 + wind * 1.65;
    float cir = cirrusField(cirUV) * smoothstep(0.07, 0.30, dir.y) * uCirrusStrength;
    if (cir > 0.001) {
      float cirGlow = pow(max(muSun, 0.0), 6.0) * (1.0 - night) + pow(max(muMoon, 0.0), 10.0) * night * 0.6;
      vec3 cirCol = uCirrusColor * (0.95 + 0.45 * cirGlow);
      cirCol = mix(cirCol, uFogColor, exp(-max(dir.y, 0.0) * 9.0) * 0.25);
      color = mix(color, cirCol, clamp(cir * 0.34, 0.0, 0.42));
    }
  }

  gl_FragColor = vec4(max(color, vec3(0.0)), 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

// Lightweight PMREM environment dome shader: sky scatter + moonlit boost + lush garden/pond bounce
const ENV_FRAG = /* glsl */ `
${ATMOS_GLSL}
uniform float uTime;
varying vec3 vWorldPos;

void main() {
  vec3 dir = normalize(vWorldPos - cameraPosition);
  vec3 color = atmosphereBase(dir, 0.0);

  // Moonlit IBL radiance lift: keeps physical PBR diffuse/specular legible under a deep indigo sky
  color *= mix(1.0, 7.5, uMoonFactor);
  color += vec3(0.72, 0.86, 1.0) * pow(max(dot(dir, uMoonDir), 0.0), 420.0) * uMoonFactor * 2.2;

  float below = smoothstep(0.06, -0.12, dir.y);
  vec3 mossBounce = mix(vec3(0.060, 0.102, 0.036), vec3(0.032, 0.055, 0.095), uMoonFactor);
  vec3 deepPond = mix(vec3(0.026, 0.052, 0.044), vec3(0.018, 0.034, 0.072), uMoonFactor);
  float downMix = smoothstep(-0.05, -0.75, dir.y);
  vec3 groundBounce = mix(mossBounce, deepPond, downMix);

  vec2 sxz = normalize(uSunDir.xz + vec2(1e-5));
  vec2 dxz = normalize(dir.xz + vec2(1e-5));
  float sideGlow = pow(max(dot(sxz, dxz), 0.0), 2.2);
  groundBounce += uSunColor * sideGlow * mix(0.095, 0.045, uMoonFactor) * (1.0 - downMix * 0.55);

  color = mix(color, groundBounce, below);

  gl_FragColor = vec4(max(color, vec3(0.0)), 1.0);
}
`;

const BEAM_VERT = /* glsl */ `
varying vec2 vUv;
varying vec3 vWorldPos;
varying vec3 vWorldNormal;

void main() {
  vUv = uv;
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vWorldPos = wp.xyz;
  vWorldNormal = normalize(mat3(modelMatrix) * normal);
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`;

const BEAM_FRAG = /* glsl */ `
uniform float uTime;
uniform vec3 uSunColor;
uniform float uIntensity;
uniform float uSeed;
varying vec2 vUv;
varying vec3 vWorldPos;
varying vec3 vWorldNormal;

void main() {
  vec3 V = normalize(cameraPosition - vWorldPos);
  vec3 N = normalize(vWorldNormal);

  // Grazing-angle falloff eliminates cylindrical silhouettes from every camera angle
  float facing = pow(abs(dot(N, V)), 2.6);

  // Fade along shaft axis (uv.y = 1 at canopy top, 0 at lower end)
  float axial = smoothstep(0.02, 0.36, vUv.y) * smoothstep(1.0, 0.58, vUv.y);

  // Dissolve softly above water surface & deck so no hard intersection rings appear
  float heightFade = smoothstep(0.18, 2.4, vWorldPos.y);

  // Delicate leaf-gap striations inside the shaft, slowly shimmering in canopy breeze
  float x = vUv.x * 6.2831853;
  float streaks = 0.55
    + 0.25 * sin(x * 6.0 + uSeed + uTime * 0.05)
    + 0.12 * sin(x * 13.0 - uSeed * 1.7 - uTime * 0.08)
    + 0.08 * sin(x * 23.0 + uTime * 0.11);
  streaks = clamp(streaks, 0.12, 1.0);

  float alpha = uIntensity * facing * axial * heightFade * streaks;
  vec3 shaftTint = uSunColor / max(uSunColor.r, max(uSunColor.g, uSunColor.b));
  gl_FragColor = vec4(shaftTint, alpha);
}
`;

export function createLightingSystem(renderer, scene) {
  // 1. Primary Directional Sun / Moon with 2048 shadow map & tight bridge frustum
  const sunLight = new THREE.DirectionalLight(0xfff1dc, 3.0);
  sunLight.castShadow = true;
  sunLight.shadow.mapSize.set(2048, 2048);
  sunLight.shadow.camera.left = -12;
  sunLight.shadow.camera.right = 12;
  sunLight.shadow.camera.top = 10;
  sunLight.shadow.camera.bottom = -8;
  sunLight.shadow.camera.near = 1;
  sunLight.shadow.camera.far = 42;
  sunLight.shadow.camera.updateProjectionMatrix();
  sunLight.shadow.bias = -0.00035;
  sunLight.shadow.normalBias = 0.025;
  sunLight.shadow.radius = 2.6;

  const sunTargetPos = new THREE.Vector3(0, 1.05, -3.4);
  sunLight.target.position.copy(sunTargetPos);
  scene.add(sunLight.target);
  scene.add(sunLight);

  // 2. Hemisphere fill: sky zenith tint vs garden bounce (cool indigo-slate during Clair de Lune)
  const hemiLight = new THREE.HemisphereLight(0xb8cce4, 0x4a5735, 0.58);
  hemiLight.position.set(0, 20, 0);
  scene.add(hemiLight);

  // Visible full moon direction: slightly upper-right of bridge crest in default 35mm hero view,
  // reflecting straight down into the open mirror pond channel beneath the arch.
  const moonAz = THREE.MathUtils.degToRad(5.5);
  const moonEl = THREE.MathUtils.degToRad(11.8);
  const initialMoonDir = new THREE.Vector3(
    Math.sin(moonAz) * Math.cos(moonEl),
    Math.sin(moonEl),
    -Math.cos(moonAz) * Math.cos(moonEl)
  ).normalize();

  // Physical moonlight raking direction: 3/4 side-back-right, elevated ~26 degrees
  const mlAz = THREE.MathUtils.degToRad(22.0);
  const mlEl = THREE.MathUtils.degToRad(26.0);
  const MOON_LIGHT_DIR = new THREE.Vector3(
    Math.sin(mlAz) * Math.cos(mlEl),
    Math.sin(mlEl),
    -Math.cos(mlAz) * Math.cos(mlEl)
  ).normalize();

  // 3. Shared physical lighting uniforms (shared live with water.js, flora.js & sky dome)
  const skyUniforms = {
    uSunDir: { value: new THREE.Vector3(-0.74, 0.48, 0.46).normalize() },
    uSunColor: { value: new THREE.Color(0xffd094) },
    uSkyTop: { value: new THREE.Color(0x6f93c0) },
    uSkyHorizon: { value: new THREE.Color(0xf0d4b6) },
    uFogColor: { value: new THREE.Color(0xe9d0b7) },
    uTime: { value: 0 },
    uTimeOfDay: { value: 0.18 },
    uMoonFactor: { value: 0.0 },
    uMoonDir: { value: initialMoonDir.clone() },
  };

  const extraUniforms = {
    uSkyMid: { value: new THREE.Color(0x84addb) },
    uMieStrength: { value: 0.09 },
    uCloudLit: { value: new THREE.Color(0xfff2d8) },
    uCloudBelly: { value: new THREE.Color(0x8594b0) },
    uCirrusColor: { value: new THREE.Color(0xffe8d2) },
    uCloudCover: { value: 0.53 },
    uCirrusStrength: { value: 0.24 },
    uSilverBoost: { value: 0.9 },
  };

  const baseAtmosUniforms = {
    uSunDir: skyUniforms.uSunDir,
    uMoonDir: skyUniforms.uMoonDir,
    uMoonFactor: skyUniforms.uMoonFactor,
    uSunColor: skyUniforms.uSunColor,
    uSkyTop: skyUniforms.uSkyTop,
    uSkyMid: extraUniforms.uSkyMid,
    uSkyHorizon: skyUniforms.uSkyHorizon,
    uFogColor: skyUniforms.uFogColor,
    uMieStrength: extraUniforms.uMieStrength,
    uTimeOfDay: skyUniforms.uTimeOfDay,
    uTime: skyUniforms.uTime,
  };

  // 4. Exponential Aerial Fog (exact horizon scattering color)
  const fog = new THREE.FogExp2(skyUniforms.uFogColor.value.getHex(), 0.02);
  fog.color.copy(skyUniforms.uFogColor.value);
  scene.fog = fog;

  // 5. Cinema-Grade Multi-Layer Sky Dome (BackSide, depthWrite false)
  const skyGeo = new THREE.SphereGeometry(180, 48, 28);
  const skyMat = new THREE.ShaderMaterial({
    uniforms: {
      ...baseAtmosUniforms,
      uCloudLit: extraUniforms.uCloudLit,
      uCloudBelly: extraUniforms.uCloudBelly,
      uCirrusColor: extraUniforms.uCirrusColor,
      uCloudCover: extraUniforms.uCloudCover,
      uCirrusStrength: extraUniforms.uCirrusStrength,
      uSilverBoost: extraUniforms.uSilverBoost,
    },
    vertexShader: SKY_VERT,
    fragmentShader: SKY_FRAG,
    side: THREE.BackSide,
    depthWrite: false,
    depthTest: true,
    fog: false,
  });
  const skyMesh = new THREE.Mesh(skyGeo, skyMat);
  skyMesh.frustumCulled = false;
  skyMesh.renderOrder = -1000;
  skyMesh.onBeforeRender = function (_renderer, _scene, camera) {
    skyMesh.position.copy(camera.position);
    skyMesh.updateMatrixWorld(true);
  };
  scene.add(skyMesh);

  // 6. PMREMGenerator IBL from dedicated lightweight virtual sky + garden bounce scene
  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileCubemapShader();

  const envScene = new THREE.Scene();
  const envSkyMat = new THREE.ShaderMaterial({
    uniforms: { ...baseAtmosUniforms },
    vertexShader: SKY_VERT,
    fragmentShader: ENV_FRAG,
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
  });
  const envDomeGeo = new THREE.SphereGeometry(50, 32, 20);
  const envDome = new THREE.Mesh(envDomeGeo, envSkyMat);
  envScene.add(envDome);

  let envRT = null;
  let lastEnvBucket = -1;
  const ENV_BUCKETS = 48;

  function rebakeEnvironment(t) {
    const bucket = Math.round(t * ENV_BUCKETS);
    if (bucket === lastEnvBucket && envRT !== null) return;
    lastEnvBucket = bucket;

    const prevRT = envRT;
    const nextRT = pmrem.fromScene(envScene, 0.012, 0.1, 100);
    envRT = nextRT;
    scene.environment = nextRT.texture;
    if (prevRT) {
      prevRT.dispose(); // zero GPU memory leak across re-bakes
    }
  }

  // 7. Five Ultra-Subtle Volumetric Light Shafts (warm sunbeams -> silver-blue moonbeams)
  const sunbeamGroup = new THREE.Group();
  sunbeamGroup.name = 'SunbeamGroup';

  const beamColorUniform = { value: new THREE.Color(0xffd79e) };
  const beamIntensityUniform = { value: 0.045 };

  const beamTargets = [
    new THREE.Vector3(-3.2, 1.3, -3.0),
    new THREE.Vector3(-0.9, 1.7, -4.3),
    new THREE.Vector3(2.4, 1.2, -3.6),
    new THREE.Vector3(-4.6, 0.7, -0.8),
    new THREE.Vector3(3.6, 0.65, -1.2),
  ];
  const beamDims = [
    { topR: 0.34, botR: 1.75, len: 28 },
    { topR: 0.24, botR: 1.35, len: 27 },
    { topR: 0.32, botR: 1.65, len: 28 },
    { topR: 0.38, botR: 1.95, len: 30 },
    { topR: 0.30, botR: 1.55, len: 29 },
  ];

  const beams = [];
  for (let i = 0; i < 5; i++) {
    const { topR, botR, len } = beamDims[i];
    const geo = new THREE.CylinderGeometry(topR, botR, len, 24, 1, true);
    const mat = new THREE.ShaderMaterial({
      uniforms: {
        uTime: skyUniforms.uTime,
        uSunColor: beamColorUniform,
        uIntensity: beamIntensityUniform,
        uSeed: { value: i * 11.37 + 2.4 },
      },
      vertexShader: BEAM_VERT,
      fragmentShader: BEAM_FRAG,
      transparent: true,
      depthWrite: false,
      depthTest: true,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide,
      fog: false,
      toneMapped: true,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.renderOrder = 5;
    mesh.frustumCulled = false;
    sunbeamGroup.add(mesh);
    beams.push(mesh);
  }
  scene.add(sunbeamGroup);

  const UP_AXIS = new THREE.Vector3(0, 1, 0);
  const activeLightDir = new THREE.Vector3();
  const beamAxisDir = new THREE.Vector3();
  const moonBeamDir = new THREE.Vector3(0.72, 0.55, -0.42).normalize();
  const daySunDir = new THREE.Vector3();
  const tmpColor = new THREE.Color();
  const moonBeamTint = new THREE.Color('#a8ccff');
  const warmBeamTint = new THREE.Color('#ffe4b8');
  let beamBaseIntensity = 0.12;

  function applyBeamStyle(moonFactor) {
    tmpColor.copy(skyUniforms.uSunColor.value).lerp(warmBeamTint, 0.22 * (1.0 - moonFactor));
    tmpColor.lerp(moonBeamTint, moonFactor * 0.65);
    beamColorUniform.value.copy(tmpColor);

    const elevFactor = smooth01((activeLightDir.y - 0.06) / 0.16);
    beamIntensityUniform.value = beamBaseIntensity * elevFactor;
    sunbeamGroup.visible = beamIntensityUniform.value > 0.0005;
  }

  // 8. Time-of-Day controller & per-frame update
  function setTimeOfDay(t) {
    const tc = Number.isFinite(t) ? Math.max(0, Math.min(1, t)) : 0;
    const { i, f } = findSegment(tc);
    const a = KEYS[i];
    const b = KEYS[i + 1];

    // Moon factor: strictly 0 across Morning/Noon/Golden (0..0.76), smoothly 1 across Clair de Lune (0.85..1.0)
    const moonFactor = smooth01((tc - 0.76) / (0.85 - 0.76));
    skyUniforms.uMoonFactor.value = moonFactor;
    skyUniforms.uTimeOfDay.value = tc;

    // Daytime solar arc angles — azimuth measured from +Z toward +X (front-left negative, side-right positive)
    const az = a.azimuth + (b.azimuth - a.azimuth) * f;
    const el = a.elevation + (b.elevation - a.elevation) * f;
    const ce = Math.cos(el);
    daySunDir.set(ce * Math.sin(az), Math.sin(el), ce * Math.cos(az)).normalize();

    // Sky/water shared direction follows visible sun by day and visible full moon by Clair de Lune
    skyUniforms.uSunDir.value.copy(daySunDir).lerp(skyUniforms.uMoonDir.value, moonFactor).normalize();

    // Physical directional light rakes from ~26 deg side-back-right at night (aligned moonlight shadows)
    activeLightDir.copy(daySunDir).lerp(MOON_LIGHT_DIR, moonFactor).normalize();
    sunLight.position.copy(sunTargetPos).addScaledVector(activeLightDir, 24);
    sunLight.target.position.copy(sunTargetPos);
    sunLight.target.updateMatrixWorld();
    sunLight.color.copy(a.sunColorC).lerp(b.sunColorC, f);
    sunLight.intensity = a.sunIntensity + (b.sunIntensity - a.sunIntensity) * f;
    sunLight.shadow.radius = 2.6 + (1.35 - 2.6) * moonFactor;

    // Sky & fog uniforms (shared with sky dome, water & PMREM)
    skyUniforms.uSunColor.value.copy(a.sunColorC).lerp(b.sunColorC, f);
    skyUniforms.uSkyTop.value.copy(a.skyTopC).lerp(b.skyTopC, f);
    skyUniforms.uSkyHorizon.value.copy(a.skyHorizonC).lerp(b.skyHorizonC, f);
    skyUniforms.uFogColor.value.copy(a.fogColorC).lerp(b.fogColorC, f);
    extraUniforms.uSkyMid.value.copy(a.skyMidC).lerp(b.skyMidC, f);
    extraUniforms.uMieStrength.value = a.mieStrength + (b.mieStrength - a.mieStrength) * f;

    // Cloud palette & coverage art direction per iconic mood
    extraUniforms.uCloudLit.value.copy(a.cloudLitC).lerp(b.cloudLitC, f);
    extraUniforms.uCloudBelly.value.copy(a.cloudBellyC).lerp(b.cloudBellyC, f);
    extraUniforms.uCirrusColor.value.copy(a.cirrusColorC).lerp(b.cirrusColorC, f);
    extraUniforms.uCloudCover.value = a.cloudCover + (b.cloudCover - a.cloudCover) * f;
    extraUniforms.uCirrusStrength.value = a.cirrusStrength + (b.cirrusStrength - a.cirrusStrength) * f;
    extraUniforms.uSilverBoost.value = a.silverBoost + (b.silverBoost - a.silverBoost) * f;

    fog.color.copy(skyUniforms.uFogColor.value);
    fog.density = a.fogDensity + (b.fogDensity - a.fogDensity) * f;

    hemiLight.color.copy(a.hemiSkyC).lerp(b.hemiSkyC, f);
    hemiLight.groundColor.copy(a.hemiGroundC).lerp(b.hemiGroundC, f);
    hemiLight.intensity = a.hemiIntensity + (b.hemiIntensity - a.hemiIntensity) * f;

    scene.environmentIntensity = a.envIntensity + (b.envIntensity - a.envIntensity) * f;
    beamBaseIntensity = a.beamIntensity + (b.beamIntensity - a.beamIntensity) * f;

    // Angle shafts so moonbeams slant visibly through the weeping willow curtains (less view-foreshortened)
    beamAxisDir.copy(activeLightDir).lerp(moonBeamDir, moonFactor).normalize();
    const alongOffset = 5.2 - 2.2 * moonFactor;
    for (let k = 0; k < beams.length; k++) {
      const beam = beams[k];
      beam.quaternion.setFromUnitVectors(UP_AXIS, beamAxisDir);
      beam.position.copy(beamTargets[k]).addScaledVector(beamAxisDir, alongOffset);
    }
    applyBeamStyle(moonFactor);

    rebakeEnvironment(tc);
  }

  function update(time, _dt) {
    const t = Number.isFinite(time) ? time : 0;
    skyUniforms.uTime.value = t;
    const shimmer = 1.0 + 0.07 * Math.sin(t * 0.31) + 0.04 * Math.sin(t * 0.73 + 1.4);
    const moonFactor = skyUniforms.uMoonFactor.value;
    applyBeamStyle(moonFactor);
    beamIntensityUniform.value *= shimmer;
  }

  // Initial state: soft golden-mist morning (t = 0.18, matching hero lighting mood)
  setTimeOfDay(0.18);

  return {
    sunLight,
    hemiLight,
    skyMesh,
    sunbeamGroup,
    fog,
    skyUniforms,
    setTimeOfDay,
    update,
  };
}
