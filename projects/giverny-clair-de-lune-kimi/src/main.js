import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';
import { createPbrTextureSet } from './textures.js';
import { createLightingSystem } from './lighting.js';
import { createWaterSystem } from './water.js';
import { createBridgeAndBanks } from './bridge.js';
import { createFloraSystem } from './flora.js';
import { createAudioEngine } from './audio.js';

const DEFAULT_POSITION = new THREE.Vector3(0.45, 2.25, 9.6);
const DEFAULT_TARGET = new THREE.Vector3(0.0, 1.25, -3.6);
const DEFAULT_FOV = 40;
const INITIAL_TIME_OF_DAY = 0.22;
const MIN_CAMERA_Y = 0.36;
const TIME_STOPS = [
  { name: 'Morning', value: 0.12 },
  { name: 'Noon', value: 0.42 },
  { name: 'Golden', value: 0.7 },
  { name: 'Moon', value: 0.96 },
];

function toVector3(value, fallback) {
  if (Array.isArray(value) && value.length >= 3) {
    const x = Number(value[0]);
    const y = Number(value[1]);
    const z = Number(value[2]);
    if (Number.isFinite(x) && Number.isFinite(y) && Number.isFinite(z)) return new THREE.Vector3(x, y, z);
  } else if (value && typeof value === 'object') {
    const x = Number(value.x);
    const y = Number(value.y);
    const z = Number(value.z);
    if (Number.isFinite(x) && Number.isFinite(y) && Number.isFinite(z)) return new THREE.Vector3(x, y, z);
  }
  return fallback.clone();
}

function ensureInScene(scene, object) {
  if (object && object.isObject3D && object.parent !== scene) {
    scene.add(object);
  }
}

function createCinemaPostPass(renderer) {
  const pr = renderer.getPixelRatio();
  const w = Math.max(1, Math.floor(window.innerWidth * pr));
  const h = Math.max(1, Math.floor(window.innerHeight * pr));
  const target = new THREE.WebGLRenderTarget(w, h, {
    type: THREE.HalfFloatType,
    minFilter: THREE.LinearFilter,
    magFilter: THREE.LinearFilter,
    depthBuffer: true,
    stencilBuffer: false,
    samples: renderer.capabilities.isWebGL2 ? 4 : 0,
  });
  target.texture.name = 'Giverny.HDRScene';

  const material = new THREE.ShaderMaterial({
    name: 'Giverny.CinemaOpticalPass',
    toneMapped: true,
    depthTest: false,
    depthWrite: false,
    uniforms: {
      tScene: { value: target.texture },
      uTexel: { value: new THREE.Vector2(1 / w, 1 / h) },
      uTime: { value: 0 },
      uHaloStrength: { value: 0.085 },
      uHaloTint: { value: new THREE.Color(1.0, 0.84, 0.68) },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = vec4(position.xy, 0.0, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform sampler2D tScene;
      uniform vec2 uTexel;
      uniform float uTime;
      uniform float uHaloStrength;
      uniform vec3 uHaloTint;
      varying vec2 vUv;

      vec3 brightTap(vec2 uv) {
        vec3 c = texture2D(tScene, clamp(uv, vec2(0.001), vec2(0.999))).rgb;
        float lum = dot(c, vec3(0.2126, 0.7152, 0.0722));
        // Crisp highlight-only gate (~0.88 linear luminance): midtones and shadows never blur.
        float gate = smoothstep(0.88, 1.34, lum);
        return c * gate;
      }

      float hash12(vec2 p) {
        vec3 p3 = fract(vec3(p.xyx) * 0.1031);
        p3 += dot(p3, p3.yzx + 33.33);
        return fract((p3.x + p3.y) * p3.z);
      }

      void main() {
        vec3 color = texture2D(tScene, vUv).rgb;

        // 13-tap soft optical halation halo (adds ONLY bright-pass energy; base image stays razor sharp).
        vec3 halo = brightTap(vUv) * 0.2;
        vec2 d1 = uTexel * 2.6;
        halo += (brightTap(vUv + vec2(d1.x, 0.0)) + brightTap(vUv - vec2(d1.x, 0.0)) +
                 brightTap(vUv + vec2(0.0, d1.y)) + brightTap(vUv - vec2(0.0, d1.y))) * 0.105;
        vec2 d2 = uTexel * 4.8;
        halo += (brightTap(vUv + d2) + brightTap(vUv - d2) +
                 brightTap(vUv + vec2(d2.x, -d2.y)) + brightTap(vUv + vec2(-d2.x, d2.y))) * 0.058;
        vec2 d3 = uTexel * 8.5;
        halo += (brightTap(vUv + vec2(d3.x, 0.0)) + brightTap(vUv - vec2(d3.x, 0.0)) +
                 brightTap(vUv + vec2(0.0, d3.y)) + brightTap(vUv - vec2(0.0, d3.y))) * 0.0275;
        color += halo * uHaloTint * uHaloStrength;

        // Whisper-subtle optical lens vignette (~12% at corners).
        vec2 q = vUv - 0.5;
        float vignette = 1.0 - 0.12 * smoothstep(0.06, 0.5, dot(q, q));
        color *= vignette;

        gl_FragColor = vec4(max(color, vec3(0.0)), 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>

        // Ultra-subtle stationary anti-banding dither (zero temporal flicker).
        float dither = hash12(gl_FragCoord.xy) - 0.5;
        gl_FragColor.rgb = clamp(gl_FragColor.rgb + dither * 0.004, 0.0, 1.0);
      }
    `,
  });

  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material);
  quad.frustumCulled = false;
  const postScene = new THREE.Scene();
  postScene.add(quad);
  const postCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

  const warmTint = new THREE.Color();
  const amberTint = new THREE.Color(1.0, 0.7, 0.38);
  const neutralTint = new THREE.Color(1.0, 0.88, 0.74);
  const moonTint = new THREE.Color(0.5, 0.72, 1.0);

  function updateMood(t) {
    const goldenWeight = Math.exp(-Math.pow((t - 0.7) / 0.16, 2));
    warmTint.copy(neutralTint).lerp(amberTint, goldenWeight);
    const moonMix = THREE.MathUtils.smoothstep(t, 0.72, 0.88);
    material.uniforms.uHaloTint.value.copy(warmTint).lerp(moonTint, moonMix);
    material.uniforms.uHaloStrength.value = 0.08 + moonMix * 0.005;
  }

  function setSize(width, height) {
    const ratio = renderer.getPixelRatio();
    const pw = Math.max(1, Math.floor(width * ratio));
    const ph = Math.max(1, Math.floor(height * ratio));
    target.samples = renderer.capabilities.isWebGL2 ? 4 : 0;
    target.setSize(pw, ph);
    material.uniforms.uTexel.value.set(1 / pw, 1 / ph);
  }

  function render(scene, camera, time) {
    material.uniforms.uTime.value = time;
    renderer.setRenderTarget(target);
    renderer.clear();
    renderer.render(scene, camera);
    renderer.setRenderTarget(null);
    renderer.render(postScene, postCamera);
  }

  updateMood(INITIAL_TIME_OF_DAY);
  return { render, setSize, updateMood, target };
}

function bootstrap() {
  const container = document.getElementById('canvas-root') || document.body;

  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    powerPreference: 'high-performance',
    preserveDrawingBuffer: true,
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(DEFAULT_FOV, window.innerWidth / window.innerHeight, 0.08, 400);
  camera.position.copy(DEFAULT_POSITION);

  // Frozen module pipeline: textures -> lighting -> water -> bridge -> flora
  const textures = createPbrTextureSet();
  const lighting = createLightingSystem(renderer, scene);
  ensureInScene(scene, lighting.sunLight);
  if (lighting.sunLight && lighting.sunLight.target) ensureInScene(scene, lighting.sunLight.target);
  ensureInScene(scene, lighting.hemiLight);
  ensureInScene(scene, lighting.skyMesh);
  ensureInScene(scene, lighting.sunbeamGroup);

  const waterSystem = createWaterSystem(renderer, scene, camera, textures, lighting);
  ensureInScene(scene, waterSystem.group);

  const bridge = createBridgeAndBanks(textures, lighting);
  ensureInScene(scene, bridge.group);

  const flora = createFloraSystem(textures, waterSystem, lighting);
  ensureInScene(scene, flora.group);

  lighting.setTimeOfDay(INITIAL_TIME_OF_DAY);
  let timeOfDay = INITIAL_TIME_OF_DAY;

  const postPass = createCinemaPostPass(renderer);

  const audio = createAudioEngine();
  audio.setTimeOfDay(INITIAL_TIME_OF_DAY);

  // Damped OrbitControls with immediate handoff from cinema drift
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(DEFAULT_TARGET);
  controls.enableDamping = true;
  controls.dampingFactor = 0.055;
  controls.rotateSpeed = 0.55;
  controls.zoomSpeed = 0.75;
  controls.panSpeed = 0.6;
  controls.minDistance = 1.6;
  controls.maxDistance = 28;
  controls.maxPolarAngle = Math.PI * 0.492;
  controls.update();

  const slider = document.getElementById('sun-slider');
  const hudToggle = document.getElementById('hud-toggle');
  const audioToggle = document.getElementById('audio-toggle');
  const timeLabels = Array.from(document.querySelectorAll('.time-label'));
  if (slider) slider.value = String(INITIAL_TIME_OF_DAY);

  let simTime = 0;
  let autoDrift = true;
  let manualClock = false;
  const driftAnchorPos = DEFAULT_POSITION.clone();
  const driftAnchorTarget = DEFAULT_TARGET.clone();

  const onUserInteract = () => {
    autoDrift = false;
    manualClock = false;
  };
  controls.addEventListener('start', onUserInteract);
  renderer.domElement.addEventListener('pointerdown', onUserInteract, { passive: true });
  renderer.domElement.addEventListener('wheel', onUserInteract, { passive: true });

  function enforceCameraBounds() {
    controls.target.y = THREE.MathUtils.clamp(controls.target.y, 0.2, 5.5);
    if (camera.position.y < MIN_CAMERA_Y) {
      camera.position.y = MIN_CAMERA_Y;
    }
  }

  function syncAudioUi() {
    if (!audioToggle) return;
    const on = audio.isEnabled();
    audioToggle.classList.toggle('is-playing', on);
    audioToggle.classList.toggle('night-audio', on && timeOfDay > 0.78);
    audioToggle.setAttribute('aria-pressed', String(on));
    audioToggle.title = on ? 'Mute Clair de Lune (M)' : 'Play Clair de Lune (M)';
  }

  function updateTimeLabelState() {
    let nearest = TIME_STOPS[0];
    let best = Infinity;
    for (const stop of TIME_STOPS) {
      const d = Math.abs(timeOfDay - stop.value);
      if (d < best) { best = d; nearest = stop; }
    }
    timeLabels.forEach((btn) => {
      const active = Number(btn.dataset.time) === nearest.value;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', String(active));
    });
  }

  function applyTimeOfDay(t) {
    const value = THREE.MathUtils.clamp(Number.isFinite(Number(t)) ? Number(t) : INITIAL_TIME_OF_DAY, 0, 1);
    timeOfDay = value;
    lighting.setTimeOfDay(value);
    audio.setTimeOfDay(value);
    postPass.updateMood(value);
    if (slider && Number(slider.value) !== value) slider.value = String(value);
    updateTimeLabelState();
    syncAudioUi();
    return timeOfDay;
  }

  function renderFrame(time, dt) {
    lighting.update(time, dt);
    bridge.update(time, dt);
    flora.update(time, dt);
    waterSystem.update(time, dt);
    waterSystem.renderReflection(renderer, scene, camera);
    postPass.render(scene, camera, time);
  }

  // Ultra-minimal UI wiring (time slider + 4 mood labels + audio ♪ + H toggle)
  function setHudVisible(visible) {
    const show = Boolean(visible);
    document.body.classList.toggle('ui-hidden', !show);
    return show;
  }

  if (slider) {
    slider.addEventListener('input', () => {
      applyTimeOfDay(parseFloat(slider.value));
    });
  }
  timeLabels.forEach((btn) => {
    btn.addEventListener('click', () => {
      applyTimeOfDay(parseFloat(btn.dataset.time));
    });
  });
  if (audioToggle) {
    audioToggle.addEventListener('click', () => {
      audio.toggle();
      syncAudioUi();
    });
  }
  if (hudToggle) {
    hudToggle.addEventListener('click', () => setHudVisible(false));
  }
  window.addEventListener('keydown', (event) => {
    if (event.metaKey || event.ctrlKey || event.altKey || event.repeat) return;
    const key = event.key;
    if (key !== 'h' && key !== 'H' && key !== 'm' && key !== 'M') return;
    const tag = event.target && event.target.tagName;
    if (tag === 'TEXTAREA' || (tag === 'INPUT' && event.target.type === 'text')) return;
    if (key === 'h' || key === 'H') {
      setHudVisible(document.body.classList.contains('ui-hidden'));
    } else {
      audio.toggle();
      syncAudioUi();
    }
  });

  window.addEventListener('resize', () => {
    const w = window.innerWidth;
    const h = window.innerHeight;
    camera.aspect = w / Math.max(1, h);
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
    postPass.setSize(w, h);
  });

  updateTimeLabelState();
  syncAudioUi();

  let lastNow = performance.now();
  function animate(now) {
    requestAnimationFrame(animate);
    const rawDt = Math.max(0, (now - lastNow) * 0.001);
    lastNow = now;
    const dt = Math.min(rawDt, 0.05);

    if (!manualClock) {
      simTime += dt;
      if (autoDrift) {
        const t = simTime;
        camera.position.set(
          driftAnchorPos.x + Math.sin(t * 0.07) * 0.14,
          driftAnchorPos.y + Math.sin(t * 0.09) * 0.03,
          driftAnchorPos.z + (Math.cos(t * 0.06) - 1) * 0.09
        );
        controls.target.set(
          driftAnchorTarget.x + Math.sin(t * 0.06) * 0.08,
          driftAnchorTarget.y + Math.sin(t * 0.07) * 0.018,
          driftAnchorTarget.z
        );
      }
    }

    controls.update();
    enforceCameraBounds();
    renderFrame(simTime, manualClock ? 0 : dt);
  }

  window.__GIVERNY__ = {
    setTimeOfDay(t) {
      const value = applyTimeOfDay(t);
      renderFrame(simTime, 0);
      return value;
    },
    setCamera(pos, target, fov) {
      autoDrift = false;
      const p = toVector3(pos, DEFAULT_POSITION);
      const tg = toVector3(target, DEFAULT_TARGET);
      camera.position.copy(p);
      controls.target.copy(tg);
      if (Number.isFinite(Number(fov)) && Number(fov) > 1) {
        camera.fov = Number(fov);
      }
      camera.updateProjectionMatrix();
      controls.update();
      enforceCameraBounds();
      renderFrame(simTime, 0);
      return window.__GIVERNY__.getState();
    },
    setHudVisible(visible) {
      return setHudVisible(visible);
    },
    setAudioEnabled(value) {
      audio.setEnabled(Boolean(value));
      syncAudioUi();
      return audio.isEnabled();
    },
    stepTime(sec) {
      manualClock = true;
      const delta = Number(sec);
      simTime += Number.isFinite(delta) ? delta : 0;
      renderFrame(simTime, Number.isFinite(delta) ? Math.max(0, delta) : 0);
      return simTime;
    },
    getState() {
      return {
        time: simTime,
        timeOfDay,
        hudVisible: !document.body.classList.contains('ui-hidden'),
        audioEnabled: audio.isEnabled(),
        autoDrift,
        samples: postPass.target.samples,
        isWebGL2: renderer.capabilities.isWebGL2,
        camera: {
          position: camera.position.toArray(),
          target: controls.target.toArray(),
          fov: camera.fov,
        },
      };
    },
  };

  requestAnimationFrame(animate);
}

bootstrap();
