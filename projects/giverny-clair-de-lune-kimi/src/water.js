import * as THREE from 'three';

/**
 * GIVERNY — Module 3: Planar Reflection RenderTarget + Physical Optics Pond Water
 *
 * - Water surface plane at Y = 0.0 (84 × 84 m)
 * - Real mirrored virtual camera with Lengyel / Three.Reflector oblique near-plane clipping
 * - Linear HalfFloat reflection RT sampled without double-gamma and tone-mapped identically to main pass
 * - Three counter-drifting normal-map octaves, Schlick Fresnel (F0 = 0.055, high mirror clarity),
 *   Beer-Lambert depth absorption, refraction-sampled mossy stone/silt bed, whisper-soft shallow
 *   Voronoi caustics (depth < 0.75 m) and GGX micro-facet sun glints
 * - Submerged organic C2-smooth pond basin bowl (~Y = -1.64 deep center) matched to the natural
 *   sinusoidal shorelines and strictly nested beneath the bank heightfields (zero seams/edges)
 */

const WATER_Y = 0.0;
const POND_FLOOR_DEEP_Y = -1.64;

// Shared JS mirror of the GLSL pond basin profile (so optical depth == geometric depth).
function smoothstepJS(edge0, edge1, x) {
  const t = Math.min(1, Math.max(0, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

function quinticPondJS(edge0, edge1, x) {
  const t = Math.min(1, Math.max(0, (x - edge0) / (edge1 - edge0)));
  return t * t * t * (t * (t * 6 - 15) + 10);
}

function sminPondJS(a, b, k) {
  const h = Math.min(1, Math.max(0, 0.5 + (0.5 * (b - a)) / k));
  return b + (a - b) * h - k * h * (1 - h);
}

// Organic sinusoidal shorelines shared with the garden bank heightfield (no rectangular box bands).
function pondLeftShoreXJS(z) {
  return -6.28 + 0.32 * Math.sin(z * 0.37 + 0.6) + 0.17 * Math.sin(z * 0.91 + 1.7);
}
function pondRightShoreXJS(z) {
  return 6.28 + 0.31 * Math.sin(z * 0.41 + 2.1) + 0.18 * Math.sin(z * 0.87 + 0.4);
}
function pondFarShoreZJS(x) {
  return -8.78 + 0.46 * Math.sin(x * 0.28 + 0.4) + 0.24 * Math.sin(x * 0.73 + 2.2);
}

function pondInlandDistanceJS(x, z) {
  const k = 0.6;
  const s = sminPondJS(
    sminPondJS(x - pondLeftShoreXJS(z), pondRightShoreXJS(z) - x, k),
    z - pondFarShoreZJS(x),
    k
  );
  return s + 0.25 * k;
}

function pondDepthMetersJS(x, z) {
  const dIn = pondInlandDistanceJS(x, z);
  const bowl = quinticPondJS(-0.35, 2.5, dIn);
  const deep = quinticPondJS(2.0, 5.5, dIn);
  const undulation =
    Math.sin(x * 0.53 + z * 0.31) *
    Math.sin(z * 0.47 - x * 0.23 + 1.1) *
    0.025 *
    smoothstepJS(0.6, 2.8, dIn);
  return 0.33 + 1.28 * bowl + 0.03 * deep - undulation;
}

function pondFloorYJS(x, z) {
  return -pondDepthMetersJS(x, z);
}

const BASIN_GLSL = /* glsl */ `
float smoothstepPond(float e0, float e1, float x) {
  float t = clamp((x - e0) / (e1 - e0), 0.0, 1.0);
  return t * t * (3.0 - 2.0 * t);
}

float quinticPond(float e0, float e1, float x) {
  float t = clamp((x - e0) / (e1 - e0), 0.0, 1.0);
  return t * t * t * (t * (t * 6.0 - 15.0) + 10.0);
}

float sminPond(float a, float b, float k) {
  float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
  return mix(b, a, h) - k * h * (1.0 - h);
}

float pondLeftShoreX(float z) {
  return -6.28 + 0.32 * sin(z * 0.37 + 0.6) + 0.17 * sin(z * 0.91 + 1.7);
}
float pondRightShoreX(float z) {
  return 6.28 + 0.31 * sin(z * 0.41 + 2.1) + 0.18 * sin(z * 0.87 + 0.4);
}
float pondFarShoreZ(float x) {
  return -8.78 + 0.46 * sin(x * 0.28 + 0.4) + 0.24 * sin(x * 0.73 + 2.2);
}

float pondInlandDistance(vec2 xz) {
  float k = 0.6;
  float s = sminPond(sminPond(xz.x - pondLeftShoreX(xz.y), pondRightShoreX(xz.y) - xz.x, k), xz.y - pondFarShoreZ(xz.x), k);
  return s + 0.25 * k;
}

float pondDepthMeters(vec2 xz) {
  float dIn = pondInlandDistance(xz);
  float bowl = quinticPond(-0.35, 2.5, dIn);
  float deep = quinticPond(2.0, 5.5, dIn);
  float undulation = sin(xz.x * 0.53 + xz.y * 0.31) * sin(xz.y * 0.47 - xz.x * 0.23 + 1.1) * 0.025 * smoothstepPond(0.6, 2.8, dIn);
  return 0.33 + 1.28 * bowl + 0.03 * deep - undulation;
}

float pondFloorY(vec2 xz) {
  return -pondDepthMeters(xz);
}
`;

const CAUSTICS_GLSL = /* glsl */ `
vec2 causticHash2(vec2 p) {
  p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
  return fract(sin(p) * 43758.5453123);
}

// Voronoi cell-boundary network (F2 - F1 ridges) -> crisp interconnecting caustic filaments.
float voronoiCausticLayer(vec2 uv, float t) {
  vec2 n = floor(uv);
  vec2 f = fract(uv);
  float f1 = 8.0;
  float f2 = 8.0;
  for (int j = -1; j <= 1; j++) {
    for (int i = -1; i <= 1; i++) {
      vec2 g = vec2(float(i), float(j));
      vec2 o = causticHash2(n + g);
      o = 0.5 + 0.42 * sin(t * 0.85 + 6.2831853 * o);
      vec2 r = g + o - f;
      float d = dot(r, r);
      if (d < f1) {
        f2 = f1;
        f1 = d;
      } else if (d < f2) {
        f2 = d;
      }
    }
  }
  float edge = sqrt(f2) - sqrt(f1);
  return pow(clamp(1.0 - edge * 2.55, 0.0, 1.0), 5.0);
}

float dualVoronoiCaustics(vec2 p, float t) {
  mat2 rot = mat2(0.86, -0.5, 0.5, 0.86);
  float c1 = voronoiCausticLayer(p * 1.55 + vec2(t * 0.045, -t * 0.03), t * 0.62);
  float c2 = voronoiCausticLayer((rot * p) * 2.15 - vec2(t * 0.035, t * 0.05), -t * 0.48 + 11.7);
  return c1 * 0.72 + c2 * 0.58;
}

float pondValueNoise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  float a = causticHash2(i).x;
  float b = causticHash2(i + vec2(1.0, 0.0)).x;
  float c = causticHash2(i + vec2(0.0, 1.0)).x;
  float d = causticHash2(i + vec2(1.0, 1.0)).x;
  return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}
`;

const WATER_VERTEX_SHADER = /* glsl */ `
uniform mat4 uTextureMatrix;

varying vec3 vWorldPos;
varying vec4 vReflCoord;

#include <fog_pars_vertex>

void main() {
  vec4 worldPos = modelMatrix * vec4(position, 1.0);
  vWorldPos = worldPos.xyz;
  vReflCoord = uTextureMatrix * worldPos;

  vec4 mvPosition = viewMatrix * worldPos;
  gl_Position = projectionMatrix * mvPosition;

  #include <fog_vertex>
}
`;

const WATER_FRAGMENT_SHADER = /* glsl */ `
uniform sampler2D tReflection;
uniform sampler2D uWaveNormal;
uniform sampler2D uWaveDetail;
uniform sampler2D uBedMap;
uniform sampler2D uSoilMap;

uniform float uTime;
uniform float uNormalStrength;
uniform vec3 uCameraPos;
uniform vec3 uSunDir;
uniform vec3 uSunColor;
uniform vec3 uFogColor;
uniform float uFogDensity;
uniform float uMoonFactor;
uniform vec3 uMoonDir;

varying vec3 vWorldPos;
varying vec4 vReflCoord;

#include <fog_pars_fragment>

${BASIN_GLSL}
${CAUSTICS_GLSL}

// Energy-conserving GGX micro-facet sun highlight for dielectric water (F0 = 0.055).
vec3 ggxSunSpecular(vec3 N, vec3 V, vec3 L, float roughness) {
  float NdotL = max(dot(N, L), 0.0);
  if (NdotL <= 0.0) return vec3(0.0);

  vec3 H = normalize(L + V);
  float NdotH = max(dot(N, H), 0.0);
  float NdotV = max(dot(N, V), 1e-4);
  float VdotH = max(dot(V, H), 0.0);

  float alpha = roughness * roughness;
  float a2 = alpha * alpha;
  float denom = NdotH * NdotH * (a2 - 1.0) + 1.0;
  float D = a2 / (3.14159265359 * denom * denom);

  float k = (roughness + 1.0);
  k = (k * k) * 0.125;
  float Gv = NdotV / (NdotV * (1.0 - k) + k);
  float Gl = NdotL / (NdotL * (1.0 - k) + k);

  float F = 0.055 + 0.945 * pow(1.0 - VdotH, 5.0);
  // BRDF * irradiance: (D * G * F / (4 * NdotV * NdotL)) * NdotL, softly capped to tame fireflies.
  float spec = (D * Gv * Gl * F) / max(4.0 * NdotV, 1e-4);
  return uSunColor * NdotL * min(spec, 16.0);
}

// Silver-blue moonlight GGX lobe with explicit dielectric Fresnel (F0 = 0.04).
// Strictly monotonic BRDF (no hard low firefly plateau, which would flatten liquid micro-texture);
// highlight compression is performed once on the combined dual-lobe envelope below.
vec3 ggxMoonLobe(vec3 N, vec3 V, vec3 L, float roughness, vec3 radiance) {
  float NdotL = max(dot(N, L), 0.0);
  if (NdotL <= 0.0) return vec3(0.0);

  vec3 H = normalize(L + V);
  float NdotH = max(dot(N, H), 0.0);
  float NdotV = max(dot(N, V), 1e-4);
  float VdotH = max(dot(V, H), 0.0);

  float alpha = max(roughness * roughness, 1e-4);
  float a2 = alpha * alpha;
  float denom = NdotH * NdotH * (a2 - 1.0) + 1.0;
  float D = a2 / (3.14159265359 * max(denom * denom, 1e-7));

  float k = (roughness + 1.0);
  k = (k * k) * 0.125;
  float Gv = NdotV / (NdotV * (1.0 - k) + k);
  float Gl = NdotL / (NdotL * (1.0 - k) + k);

  float F = 0.04 + 0.96 * pow(clamp(1.0 - VdotH, 0.0, 1.0), 5.0);
  float spec = (D * Gv * Gl * F) / max(4.0 * NdotV, 1e-4);
  // Generous numerical safety bound only (above physical lobe support) to guarantee finite HDR.
  return radiance * NdotL * min(spec, 2048.0);
}

// C1-continuous soft-knee HDR shoulder: linear response below the knee, then a smooth
// rational shoulder that never reaches a flat plateau, preserving micro-facet contrast.
float softKneeMoonlight(float x, float knee, float shoulder) {
  float v = max(x, 0.0);
  float excess = max(v - knee, 0.0);
  return min(v, knee) + excess / (1.0 + excess / max(shoulder, 1e-3));
}

void main() {
  vec3 toCam = uCameraPos - vWorldPos;
  float camDist = length(toCam);
  vec3 V = toCam / max(camDist, 1e-4);

  vec2 p = vWorldPos.xz;
  float moonAmt = smoothstep(0.2, 0.68, uMoonFactor);

  // --- Natural Cat's-Paw Breeze Patches: slowly drifting world-space anisotropic FBM in [0.18, 1.0] ---
  // Wind-aligned stretched domain + domain warp forms sinuous breeze veins interlaced with glassy mirror pools.
  vec2 windDir = normalize(vec2(0.82, 0.57));
  vec2 windPerp = vec2(-windDir.y, windDir.x);
  vec2 bp = vec2(dot(p, windDir) * 0.44, dot(p, windPerp) * 1.08);
  vec2 bDrift = vec2(uTime * 0.006, uTime * 0.0035);
  float bw = pondValueNoise(bp * 0.38 + bDrift * 0.3 + vec2(6.1, 2.8));
  float bw2 = pondValueNoise(bp * 0.38 + bDrift * 0.3 + vec2(19.4, 11.6));
  vec2 warp = vec2(bw - 0.5, bw2 - 0.5) * 1.35;
  float b1 = pondValueNoise(bp * 0.44 + warp + bDrift * 0.45 + vec2(3.7, 1.2));
  float b2 = pondValueNoise((bp + warp * 0.6) * 0.88 + bDrift * 0.82 + vec2(8.3, 5.1));
  float b3 = pondValueNoise(bp * 1.65 + bDrift * 1.35 + vec2(1.9, 7.4));
  float breezeFbm = b1 * 0.58 + b2 * 0.29 + b3 * 0.13;
  float breezePatch = smoothstep(0.28, 0.72, breezeFbm);
  float breezeMask = mix(0.18, 1.0, breezePatch); // guaranteed within [0.18, 1.0]
  float breezeNorm = clamp((breezeMask - 0.18) / 0.82, 0.0, 1.0);

  // --- Far-Cove sheltered canopy calm (strictly ramps in over Z < -7.8, fully shaded by Z ~ -8.95) ---
  float farCove = 1.0 - smoothstep(-8.95, -7.8, p.y);

  // --- Multi-octave counter-drifting wave & capillary normals modulated by Cat's-Paw mask ---
  mat2 rotA = mat2(0.9408, -0.3387, 0.3387, 0.9408);
  mat2 rotB = mat2(0.7986, 0.6018, -0.6018, 0.7986);
  mat2 rotC = mat2(0.6432, -0.7657, 0.7657, 0.6432);

  vec2 uv1 = p * 0.145 + vec2(uTime * 0.0042, uTime * 0.0026);
  vec2 uv2 = (rotA * p) * 0.235 + vec2(-uTime * 0.0035, uTime * 0.0048);
  // Cat's-paw wavelet band (0.15–0.7 m wavelength ripples that visibly draw breeze veins on the pond).
  vec2 uvW1 = (rotC * p) * 0.34 + vec2(uTime * 0.008, uTime * 0.0045);
  vec2 uvW2 = (rotB * p) * 0.49 + vec2(-uTime * 0.010, uTime * 0.0065);
  vec2 s1 = texture2D(uWaveNormal, uv1).xy * 2.0 - 1.0;
  vec2 s2 = texture2D(uWaveNormal, uv2).xy * 2.0 - 1.0;
  vec2 sW1 = texture2D(uWaveNormal, uvW1).xy * 2.0 - 1.0;
  vec2 sW2 = texture2D(uWaveNormal, uvW2).xy * 2.0 - 1.0;

  // Domain-warp fine capillary UVs by broad swell so texture lattice never forms moire grids.
  vec2 capWarp = s1 * 0.19 + sW1 * 0.11;
  vec2 uv3 = (rotB * p + capWarp) * 1.05 + vec2(uTime * 0.010, -uTime * 0.0075);
  vec2 uv4 = (rotC * p - capWarp * 1.37) * 2.15 + vec2(-uTime * 0.014, uTime * 0.011);
  vec2 s3 = texture2D(uWaveDetail, uv3).xy * 2.0 - 1.0;
  vec2 s4 = texture2D(uWaveDetail, uv4).xy * 2.0 - 1.0;

  // Soften micro-ripple slopes with distance (mipmapped antialiasing supplement).
  float detailFade = clamp(6.0 / (1.0 + camDist * 0.25), 0.32, 1.0);
  // Glassy mirror pools (breezeMask ~ 0.2) keep only a whisper of broad swell; veins carry cat's-paw wavelets.
  float swellGain = mix(0.045, 1.0, pow(breezeNorm, 1.5));
  vec2 swellSlope = (s1 * 0.40 + s2 * 0.30) * uNormalStrength * swellGain;
  vec2 veinSlope = (sW1 * 0.62 + sW2 * 0.44) * uNormalStrength * breezeNorm * 1.02;
  vec2 capSlope = (s3 * 0.13 + s4 * 0.06) * uNormalStrength * detailFade * breezeNorm * (0.85 + 0.55 * breezeMask);
  capSlope *= mix(1.0, 1.7, moonAmt);

  // Separate smooth macro/meso slope (clean liquid reflection distortion) from micro-capillary slope (BRDF glints).
  vec2 slopeRefl = (swellSlope + veinSlope) * mix(1.0, 0.20, farCove);
  float reflLen = length(slopeRefl);
  float maxReflSlope = mix(0.008, 0.082, breezeNorm);
  slopeRefl *= (maxReflSlope / max(reflLen, 1e-5)) * (reflLen / (reflLen + maxReflSlope * 0.8));
  vec3 Nrefl = normalize(vec3(slopeRefl.x, 1.0, slopeRefl.y));

  vec2 slope = slopeRefl + capSlope * mix(1.0, 0.20, farCove);
  // Smoothly bounded slope envelope (glassy pools ~0.6 deg, breeze veins ~8 deg, moonlit veins up to ~15 deg).
  float slopeLen = length(slope);
  float maxSlope = mix(0.008, 0.095, breezeNorm) * mix(1.0, 1.45, moonAmt * breezeNorm);
  slope *= (maxSlope / max(slopeLen, 1e-5)) * (slopeLen / (slopeLen + maxSlope * 0.85));
  vec3 N = normalize(vec3(slope.x, 1.0, slope.y));

  // --- Projective planar reflection UVs: razor-sharp in mirror pools, liquid ripple fracture in breeze veins ---
  vec2 reflUv = vReflCoord.xy / max(vReflCoord.w, 1e-4);
  float distortFade = clamp(2.6 / (1.0 + camDist * 0.26), 0.2, 1.0);
  float reflDistortScale = mix(0.004, 0.058, breezeNorm);
  vec2 reflPerturb = Nrefl.xz * reflDistortScale * distortFade;
  reflUv = clamp(reflUv + reflPerturb, vec2(0.0015), vec2(0.9985));
  vec3 reflectionColor = texture2D(tReflection, reflUv).rgb;

  // Far-cove canopy shadow & softer distance reflection attenuation (eliminates harsh bright blue far strip).
  reflectionColor = mix(reflectionColor, reflectionColor * vec3(0.25, 0.35, 0.33), farCove * 0.86);
  reflectionColor = mix(reflectionColor, reflectionColor * vec3(0.86, 0.94, 1.08), moonAmt * 0.5);

  // --- Calm dark-bed garden pond Fresnel: Schlick F0 = 0.055 with 0.55..0.96 grazing mirror clarity ---
  float NdotV = clamp(dot(N, V), 0.0, 1.0);
  float oneMinusNdotV = 1.0 - NdotV;
  float F = 0.055 + (0.96 - 0.055) * pow(oneMinusNdotV, 3.2);
  float grazingRange = mix(0.55, 0.96, pow(oneMinusNdotV, 3.0));
  float obliqueBlend = smoothstep(0.35, 0.85, oneMinusNdotV) * 0.55;
  F = clamp(mix(F, max(F, grazingRange), obliqueBlend), 0.055, 0.96);
  F *= mix(1.0, 0.50, farCove); // sheltered far cove reads as dark recessed water, not bright sky mirror

  // --- Refracted underwater optics: Beer-Lambert absorption + mossy stone/silt bed + Voronoi caustics ---
  vec3 refrDir = refract(-V, N, 0.749); // air -> water (1 / 1.333)
  if (dot(refrDir, refrDir) < 0.0001) refrDir = vec3(-V.x * 0.7, -1.0, -V.z * 0.7);
  float floorY = pondFloorY(p);
  float depth = clamp(WATER_Y_CONST - floorY, 0.03, 1.65);
  float pathLength = depth / max(abs(refrDir.y), 0.2);

  // Tannin/emerald absorption by day -> velvety Prussian-emerald indigo absorption during Clair de Lune.
  vec3 absorbSigma = mix(vec3(0.62, 0.24, 0.20) * 1.45, vec3(1.18, 0.44, 0.25), moonAmt);
  vec3 absorption = exp(-pathLength * absorbSigma);
  vec2 bedFloorPos = p + refrDir.xz * pathLength * 0.42;
  vec2 bedUv = bedFloorPos * 0.44;
  vec3 stoneCol = texture2D(uBedMap, bedUv).rgb;
  vec3 siltCol = texture2D(uSoilMap, bedUv * 0.67 + vec2(0.27, 0.51)).rgb;
  float patchMix = pondValueNoise(bedFloorPos * 0.32);
  vec3 bedAlbedo = mix(stoneCol, siltCol, 0.25 + 0.55 * patchMix) * vec3(0.42, 0.50, 0.38);

  // Caustics projected along sun direction onto the pond bed: ~79% dimmer, only whispering in shallow water (< 0.75 m).
  vec2 sunShift = (uSunDir.xz / max(uSunDir.y, 0.22)) * depth * 0.55;
  vec2 causticP = p + refrDir.xz * pathLength * 0.35 - sunShift;
  float caustics = dualVoronoiCaustics(causticP, uTime);
  float causticShallow = 1.0 - smoothstep(0.28, 0.75, depth);
  float sunElevation = clamp(uSunDir.y * 1.8, 0.12, 1.0);
  float sunLum = dot(uSunColor, vec3(0.2126, 0.7152, 0.0722));
  float ambientLevel = clamp(0.22 + sunLum * 0.28, 0.18, 0.85);

  vec3 bedIllum = vec3(0.30, 0.42, 0.38) * ambientLevel + uSunColor * (0.20 * sunElevation + caustics * 0.24 * sunElevation * causticShallow);
  bedIllum *= mix(1.0, 0.34, moonAmt) * mix(1.0, 0.45, farCove);
  vec3 bedRadiance = bedAlbedo * bedIllum;

  // Deep Giverny emerald-tannin body color -> Prussian-emerald indigo velvet under moonlight.
  float shallowBody = (1.0 - smoothstep(0.2, 0.95, depth)) * 0.5;
  vec3 dayScatter = mix(vec3(0.016, 0.062, 0.052), vec3(0.038, 0.072, 0.042), shallowBody);
  vec3 moonScatter = mix(vec3(0.005, 0.024, 0.042), vec3(0.008, 0.031, 0.038), shallowBody);
  vec3 deepScatter = mix(dayScatter, moonScatter, moonAmt);
  vec3 sunNeutral = mix(uSunColor, vec3(sunLum), 0.55);
  vec3 inScatter = deepScatter * (ambientLevel * 1.2 + sunNeutral * 0.14 * sunElevation) * mix(1.0, 0.85, moonAmt);
  vec3 underwaterColor = bedRadiance * absorption + inScatter * (1.0 - absorption);
  underwaterColor = mix(underwaterColor, vec3(0.006, 0.017, 0.016), farCove * 0.62);

  // --- Shoreline Wet Meniscus & Contact Absorption (C2 quintic falloffs, zero hard outlines) ---
  // Waterline lock: inner falloffs stay anchored at the true shore/abutment contact while only
  // the outer penumbra widths & strengths meander with rock-cluster and cobble-pocket noise.
  float dIn = pondInlandDistance(p);
  float shoreClump = pondValueNoise(p * 1.15 + vec2(8.4, 0.6));
  float shoreNoise = pondValueNoise(p * 2.6 + vec2(4.2, 9.1));
  float shoreCobble = pondValueNoise(p * 5.3 + vec2(1.7, 3.4));
  float shoreWidth = mix(0.52, 0.92, shoreNoise) * mix(0.86, 1.14, shoreClump) * mix(0.92, 1.08, shoreCobble);
  float shoreCore = 1.0 - quinticPond(0.01, 0.19, dIn);
  float shoreBand = 1.0 - quinticPond(0.05, shoreWidth, dIn);
  shoreBand *= mix(0.78, 1.0, shoreCobble * 0.5 + shoreClump * 0.5);

  // Signed 2D rounded-box distance to bridge stone abutments: |X| in [5.55, 7.34], Z in [-5.78, -2.54].
  // Rounded corners + C2 outer penumbra eliminate any rectangular halo on open water.
  float abCornerR = 0.11;
  vec2 abQ = abs(vec2(abs(p.x) - 6.445, p.y + 4.16)) - (vec2(0.895, 1.62) - abCornerR);
  float abRawDist = length(max(abQ, 0.0)) + min(max(abQ.x, abQ.y), 0.0) - abCornerR;
  float abNoise = pondValueNoise(p * 3.4 + vec2(12.3, 5.7));
  // Noise offset vanishes smoothly at the stone contact line so the wet edge never detaches.
  float abDist = max(abRawDist, 0.0) + (abNoise - 0.5) * 0.07 * smoothstep(0.0, 0.09, max(abRawDist, 0.0));
  float abCore = 1.0 - quinticPond(0.0, 0.16, abDist);
  float abBand = 1.0 - quinticPond(0.04, mix(0.52, 0.82, abNoise), abDist);

  // Screen-combine overlapping shore & pier menisci without double-darkening seams.
  float meniscusContact = 1.0 - (1.0 - shoreCore) * (1.0 - abCore);
  float meniscusHalo = 1.0 - (1.0 - shoreBand) * (1.0 - abBand);
  // In the already-canopy-shaded far cove, temper contact absorption so the far bank melts softly.
  meniscusContact *= mix(1.0, 0.78, farCove);
  meniscusHalo *= mix(1.0, 0.72, farCove);

  // Natural shadow absorption from adjacent wet moss/stone: smooth sky-occlusion on reflection,
  // gentler attenuation of body scatter, and slight Fresnel wet-film damping at immediate contact.
  underwaterColor *= mix(1.0, 0.62, meniscusContact) * mix(1.0, 0.86, meniscusHalo);
  reflectionColor *= mix(1.0, 0.50, meniscusContact) * mix(1.0, 0.82, meniscusHalo);
  F *= mix(1.0, 0.82, meniscusContact) * mix(1.0, 0.94, meniscusHalo);

  // --- Blend reflection (F) with pond transmission (1 - F) + physical meniscus AO + GGX glints ---
  vec3 color = mix(underwaterColor, reflectionColor, F);

  vec3 L = normalize(uSunDir);
  float sunVis = (1.0 - moonAmt) * mix(0.25, 1.35, breezeNorm) * mix(1.0, 0.15, farCove) * mix(1.0, 0.65, meniscusContact);
  color += ggxSunSpecular(N, V, L, 0.075) * 1.25 * sunVis;
  // Soft broader solar lobe (richer in breeze veins for sparkling capillary glints, calm in mirror pools).
  color += ggxSunSpecular(N, V, L, 0.24) * 0.12 * sunVis * mix(0.25, 1.5, breezeNorm);

  // --- Clair de Lune dual-lobe silver moonlight ribbon with silky optical soft-knee rolloff ---
  vec3 Lmoon = length(uMoonDir) > 1e-4 ? normalize(uMoonDir) : normalize(vec3(0.24, 0.44, -0.866));
  vec3 moonCore = ggxMoonLobe(N, V, Lmoon, 0.19, vec3(3.9));
  vec3 moonSheen = ggxMoonLobe(N, V, Lmoon, 0.44, vec3(1.05));
  float moonVeinGain = mix(0.48, 1.32, breezeNorm) * mix(1.0, 0.10, farCove) * mix(1.0, 0.58, meniscusContact) * mix(1.0, 0.86, meniscusHalo);
  vec3 moonRaw = (moonCore + moonSheen) * moonAmt * moonVeinGain;
  float moonRawLum = max(dot(moonRaw, vec3(0.2126, 0.7152, 0.0722)), 0.0);

  // Soft-knee HDR shoulder keeps every micro-facet perturbation monotonically visible in the core.
  float moonKnee = 0.30;
  float moonRolledLum = softKneeMoonlight(moonRawLum, moonKnee, 1.65);
  // Silver-periwinkle periphery (#b9d4ff in linear) blooming gently into a pearl core (#eef5ff in linear).
  vec3 moonPeriwinkle = vec3(0.48515, 0.65837, 1.0);
  vec3 moonPearl = vec3(0.85499, 0.91310, 1.0);
  float moonTintBlend = smoothstep(0.10, 1.15, moonRawLum);
  vec3 moonTint = mix(moonPeriwinkle, moonPearl, moonTintBlend);
  color += moonTint * moonRolledLum;

  gl_FragColor = vec4(max(color, vec3(0.0)), 1.0);

  #include <tonemapping_fragment>
  #include <colorspace_fragment>
  #include <fog_fragment>
}
`.replace('WATER_Y_CONST', WATER_Y.toFixed(2));

export function createWaterSystem(renderer, scene, camera, textures = {}, lighting = null) {
  const group = new THREE.Group();
  group.name = 'GivernyWaterSystem';

  const skyU = lighting && lighting.skyUniforms ? lighting.skyUniforms : {};

  // ---------------------------------------------------------------------------
  // 1. Planar Reflection RenderTarget (linear HDR HalfFloat with UnsignedByte fallback)
  // ---------------------------------------------------------------------------
  const hasHalfFloatRT =
    renderer.capabilities.isWebGL2 &&
    (renderer.extensions.has('EXT_color_buffer_float') ||
      renderer.extensions.has('EXT_color_buffer_half_float'));

  const reflectionRT = new THREE.WebGLRenderTarget(1280, 1280, {
    minFilter: THREE.LinearFilter,
    magFilter: THREE.LinearFilter,
    type: hasHalfFloatRT ? THREE.HalfFloatType : THREE.UnsignedByteType,
  });
  reflectionRT.texture.name = 'GivernyPlanarReflection';
  reflectionRT.texture.generateMipmaps = false;
  reflectionRT.texture.wrapS = THREE.ClampToEdgeWrapping;
  reflectionRT.texture.wrapT = THREE.ClampToEdgeWrapping;
  reflectionRT.depthBuffer = true;
  reflectionRT.stencilBuffer = false;

  // ---------------------------------------------------------------------------
  // 2. Submerged Organic Pond Basin Mesh (C2-smooth bowl ~Y = -1.64 deep center, nested beneath banks)
  // ---------------------------------------------------------------------------
  const basinGeo = new THREE.PlaneGeometry(34, 38, 170, 190);
  basinGeo.rotateX(-Math.PI / 2);
  const bPos = basinGeo.attributes.position;
  const bUv = basinGeo.attributes.uv;
  for (let i = 0; i < bPos.count; i++) {
    const x = bPos.getX(i);
    const z = bPos.getZ(i) + 0.6;
    bPos.setY(i, pondFloorYJS(x, z));
    bPos.setZ(i, z);
    bUv.setXY(i, x * 0.42, z * 0.42);
  }
  basinGeo.computeVertexNormals();

  const basinUniforms = {
    uBasinTime: { value: 0 },
    uBasinSunDir: skyU.uSunDir || { value: new THREE.Vector3(0.45, 0.62, -0.64).normalize() },
  };

  const basinMat = new THREE.MeshStandardMaterial({
    map: (textures.mossyStone && textures.mossyStone.map) || null,
    color: new THREE.Color(0x7b8262),
    roughness: 0.92,
    metalness: 0.0,
  });

  basinMat.onBeforeCompile = (shader) => {
    shader.uniforms.uBasinTime = basinUniforms.uBasinTime;
    shader.uniforms.uBasinSunDir = basinUniforms.uBasinSunDir;

    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vBasinWorldPos;')
      .replace(
        '#include <project_vertex>',
        '#include <project_vertex>\nvBasinWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;'
      );

    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
uniform float uBasinTime;
uniform vec3 uBasinSunDir;
varying vec3 vBasinWorldPos;
${CAUSTICS_GLSL}`
      )
      .replace(
        '#include <emissivemap_fragment>',
        `#include <emissivemap_fragment>
{
  float depthB = clamp(-vBasinWorldPos.y, 0.02, 1.8);
  vec2 sunProj = (uBasinSunDir.xz / max(uBasinSunDir.y, 0.22)) * depthB * 0.45;
  vec2 cp = vBasinWorldPos.xz - sunProj;
  float ca = dualVoronoiCaustics(cp, uBasinTime);
  float sunElev = clamp(uBasinSunDir.y * 1.8, 0.1, 1.0);
  float depthDark = mix(0.72, 0.24, smoothstep(0.1, 1.5, depthB));
  diffuseColor.rgb *= depthDark;
  // Submerged basin caustics also whisper softly in shallow water only (~80% dimmer, warm-silt tint).
  float shallowB = 1.0 - smoothstep(0.28, 0.75, depthB);
  totalEmissiveRadiance += vec3(0.065, 0.078, 0.048) * ca * sunElev * shallowB * depthDark;
}`
      );
  };

  const basinMesh = new THREE.Mesh(basinGeo, basinMat);
  basinMesh.name = 'SubmergedPondFloor';
  basinMesh.position.set(0, 0, 0);
  basinMesh.receiveShadow = true;
  basinMesh.renderOrder = -1;
  group.add(basinMesh);

  // ---------------------------------------------------------------------------
  // 3. Hero Physical Water Surface (Y = 0.0, 84 × 84 m)
  // ---------------------------------------------------------------------------
  const waterGeo = new THREE.PlaneGeometry(84, 84, 64, 64);
  waterGeo.rotateX(-Math.PI / 2);

  const fallbackSunDir = new THREE.Vector3(0.45, 0.62, -0.64).normalize();
  const waterUniforms = {
    ...THREE.UniformsUtils.clone(THREE.UniformsLib.fog),
    tReflection: { value: reflectionRT.texture },
    uWaveNormal: { value: textures.waterNormal || null },
    uWaveDetail: { value: textures.waterNormalDetail || textures.waterNormal || null },
    uBedMap: {
      value:
        (textures.mossyStone && textures.mossyStone.map) ||
        (textures.bankSoilMoss && textures.bankSoilMoss.map) ||
        null,
    },
    uSoilMap: {
      value:
        (textures.bankSoilMoss && textures.bankSoilMoss.map) ||
        (textures.mossyStone && textures.mossyStone.map) ||
        null,
    },
    uTime: { value: 0 },
    uNormalStrength: { value: 0.92 },
    uTextureMatrix: { value: new THREE.Matrix4() },
    uCameraPos: { value: new THREE.Vector3().copy(camera.position) },
    uSunDir: skyU.uSunDir || { value: fallbackSunDir },
    uSunColor: skyU.uSunColor || { value: new THREE.Color(1.0, 0.94, 0.84) },
    uFogColor:
      skyU.uFogColor ||
      { value: scene.fog ? scene.fog.color.clone() : new THREE.Color(0.74, 0.82, 0.86) },
    uFogDensity: {
      value: scene.fog && scene.fog.isFogExp2 ? scene.fog.density : 0.016,
    },
    uMoonFactor: {
      value:
        skyU.uMoonFactor && typeof skyU.uMoonFactor.value === 'number'
          ? skyU.uMoonFactor.value
          : 0.0,
    },
    uMoonDir: {
      value:
        skyU.uMoonDir && skyU.uMoonDir.value
          ? skyU.uMoonDir.value.clone()
          : new THREE.Vector3(0.24, 0.44, -0.866).normalize(),
    },
  };

  function syncLightingUniforms() {
    const su = lighting && lighting.skyUniforms ? lighting.skyUniforms : null;
    const defaultMoonDir = [0.24, 0.44, -0.866];
    if (su) {
      if (su.uSunDir) {
        waterUniforms.uSunDir = su.uSunDir;
        basinUniforms.uBasinSunDir.value = su.uSunDir.value;
      }
      if (su.uSunColor) waterUniforms.uSunColor = su.uSunColor;
      if (su.uFogColor) waterUniforms.uFogColor = su.uFogColor;

      const mf = su.uMoonFactor && Number(su.uMoonFactor.value);
      waterUniforms.uMoonFactor.value = Number.isFinite(mf) ? mf : 0.0;

      const mv = su.uMoonDir && su.uMoonDir.value;
      if (mv && typeof mv.lengthSq === 'function' && mv.lengthSq() > 1e-6) {
        waterUniforms.uMoonDir.value.copy(mv);
      } else if (
        waterUniforms.uMoonFactor.value > 0.001 &&
        su.uSunDir &&
        su.uSunDir.value &&
        su.uSunDir.value.lengthSq() > 1e-6
      ) {
        // Fallback if lighting controller moves sun direction onto the moon during Clair de Lune.
        waterUniforms.uMoonDir.value.copy(su.uSunDir.value);
      } else {
        waterUniforms.uMoonDir.value.set(defaultMoonDir[0], defaultMoonDir[1], defaultMoonDir[2]).normalize();
      }
    } else {
      waterUniforms.uMoonFactor.value = 0.0;
      waterUniforms.uMoonDir.value.set(defaultMoonDir[0], defaultMoonDir[1], defaultMoonDir[2]).normalize();
    }
    waterMat.uniformsNeedUpdate = true;
  }

  const waterMat = new THREE.ShaderMaterial({
    name: 'GivernyPhysicalWaterMaterial',
    uniforms: waterUniforms,
    vertexShader: WATER_VERTEX_SHADER,
    fragmentShader: WATER_FRAGMENT_SHADER,
    fog: true,
    transparent: false,
    depthWrite: true,
    depthTest: true,
  });

  const waterMesh = new THREE.Mesh(waterGeo, waterMat);
  waterMesh.name = 'GivernyWaterSurface';
  waterMesh.position.set(0, WATER_Y, 0);
  waterMesh.renderOrder = 0;
  group.add(waterMesh);

  // ---------------------------------------------------------------------------
  // 4. Virtual Mirrored Reflection Camera + Lengyel Oblique Clipping
  // ---------------------------------------------------------------------------
  const virtualCamera = new THREE.PerspectiveCamera();
  virtualCamera.name = 'GivernyReflectionCamera';

  const reflectorPlane = new THREE.Plane();
  const normal = new THREE.Vector3(0, 1, 0);
  const clipBias = 0.002;

  const reflectorWorldPosition = new THREE.Vector3(0, WATER_Y, 0);
  const cameraWorldPosition = new THREE.Vector3();
  const rotationMatrix = new THREE.Matrix4();
  const lookAtPosition = new THREE.Vector3(0, 0, -1);
  const clipPlane = new THREE.Vector4();
  const q = new THREE.Vector4();
  const view = new THREE.Vector3();
  const target = new THREE.Vector3();
  const textureMatrix = new THREE.Matrix4();
  const clipPlaneOffsetVec = new THREE.Vector3(0, 0.01, 0);

  let shadowPrimed = false;

  function renderReflection(rendererArg, sceneArg, mainCamera) {
    const r = rendererArg || renderer;
    const s = sceneArg || scene;
    const cam = mainCamera || camera;
    if (!cam) return;

    // Keep live uniforms in sync (handles re-assignment of shared uniform objects & absent moon uniforms).
    syncLightingUniforms();
    waterUniforms.uCameraPos.value.setFromMatrixPosition(cam.matrixWorld);
    waterMat.uniformsNeedUpdate = true;

    const waterWasVisible = waterMesh.visible;
    const sunbeams = lighting ? lighting.sunbeamGroup : null;
    const sunbeamsWasVisible = sunbeams ? sunbeams.visible : true;

    // Hide water itself & additive sunbeams so they never double-reflect.
    waterMesh.visible = false;
    if (sunbeams) sunbeams.visible = false;

    cam.updateMatrixWorld();
    cameraWorldPosition.setFromMatrixPosition(cam.matrixWorld);
    rotationMatrix.extractRotation(cam.matrixWorld);

    lookAtPosition.set(0, 0, -1).applyMatrix4(rotationMatrix).add(cameraWorldPosition);

    // Mirror camera position across Y = 0 plane.
    view.subVectors(reflectorWorldPosition, cameraWorldPosition);
    view.reflect(normal).negate();
    view.add(reflectorWorldPosition);

    // Mirror look-at point across Y = 0 plane.
    target.subVectors(reflectorWorldPosition, lookAtPosition);
    target.reflect(normal).negate();
    target.add(reflectorWorldPosition);

    virtualCamera.position.copy(view);
    virtualCamera.up.set(0, 1, 0).applyMatrix4(rotationMatrix).reflect(normal);
    virtualCamera.lookAt(target);
    virtualCamera.near = cam.near;
    virtualCamera.far = cam.far;
    virtualCamera.updateMatrixWorld(true);
    virtualCamera.projectionMatrix.copy(cam.projectionMatrix);
    virtualCamera.projectionMatrixInverse.copy(cam.projectionMatrixInverse);

    // Projective texture matrix MUST use standard (non-oblique) projection matrix.
    textureMatrix.set(
      0.5, 0.0, 0.0, 0.5,
      0.0, 0.5, 0.0, 0.5,
      0.0, 0.0, 0.5, 0.5,
      0.0, 0.0, 0.0, 1.0
    );
    textureMatrix.multiply(virtualCamera.projectionMatrix);
    textureMatrix.multiply(virtualCamera.matrixWorldInverse);
    textureMatrix.multiply(waterMesh.matrixWorld);
    waterUniforms.uTextureMatrix.value.copy(textureMatrix);

    // Oblique near-plane clipping (Lengyel / Three.Reflector) at Y = 0.01 pointing +Y.
    reflectorPlane.setFromNormalAndCoplanarPoint(normal, clipPlaneOffsetVec);
    reflectorPlane.applyMatrix4(virtualCamera.matrixWorldInverse);
    clipPlane.set(
      reflectorPlane.normal.x,
      reflectorPlane.normal.y,
      reflectorPlane.normal.z,
      reflectorPlane.constant
    );

    const pm = virtualCamera.projectionMatrix.elements;
    q.x = (Math.sign(clipPlane.x) + pm[8]) / pm[0];
    q.y = (Math.sign(clipPlane.y) + pm[9]) / pm[5];
    q.z = -1.0;
    q.w = (1.0 + pm[10]) / pm[14];

    clipPlane.multiplyScalar(2.0 / clipPlane.dot(q));

    pm[2] = clipPlane.x;
    pm[6] = clipPlane.y;
    pm[10] = clipPlane.z + 1.0 - clipBias;
    pm[14] = clipPlane.w;

    const prevRenderTarget = r.getRenderTarget();
    const prevXrEnabled = r.xr.enabled;
    const prevShadowAutoUpdate = r.shadowMap.autoUpdate;

    try {
      r.xr.enabled = false;
      // Reuse main-pass shadow maps on subsequent frames; prime them on the first frame.
      r.shadowMap.autoUpdate = shadowPrimed ? false : prevShadowAutoUpdate;

      r.setRenderTarget(reflectionRT);
      r.state.buffers.depth.setMask(true);
      r.clear();
      r.render(s, virtualCamera);
      shadowPrimed = true;
    } finally {
      r.setRenderTarget(prevRenderTarget || null);
      r.xr.enabled = prevXrEnabled;
      r.shadowMap.autoUpdate = prevShadowAutoUpdate;
      waterMesh.visible = waterWasVisible;
      if (sunbeams) sunbeams.visible = sunbeamsWasVisible;
    }
  }

  function getWaveHeight(x, z, time) {
    const t = time || 0;
    // Three non-aligned traveling swells, total peak-to-trough envelope bounded within ±0.01 m.
    return (
      Math.sin(x * 1.71 + z * 0.93 - t * 0.35) * 0.0044 +
      Math.sin(x * -0.83 + z * 2.13 - t * 0.27) * 0.0034 +
      Math.sin(x * 3.07 - z * 2.41 + t * 0.49) * 0.0018
    );
  }

  function update(time, dt) {
    const t = typeof time === 'number' ? time : 0;
    syncLightingUniforms();
    waterUniforms.uTime.value = t;
    basinUniforms.uBasinTime.value = t;
    if (camera) waterUniforms.uCameraPos.value.copy(camera.position);
    if (scene.fog && scene.fog.isFogExp2) {
      waterUniforms.uFogDensity.value = scene.fog.density;
      waterUniforms.uFogColor.value.copy(scene.fog.color);
    }
  }

  // Keep references available for disposal / inspection.
  group.userData.dispose = () => {
    reflectionRT.dispose();
    waterGeo.dispose();
    waterMat.dispose();
    basinGeo.dispose();
    basinMat.dispose();
  };

  return {
    group,
    waterMesh,
    basinMesh,
    reflectionRT,
    reflectionCamera: virtualCamera,
    renderReflection,
    getWaveHeight,
    update,
  };
}
