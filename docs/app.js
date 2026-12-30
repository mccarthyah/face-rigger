// Face Rigger — photo-reconstructed head viewer + live camera capture build.
// Viewer mesh: assets/reconstructed/face.obj (tools/reconstruct_from_photos.py).
// Live mode: MediaPipe FaceMesh captures -> same fusion math in JS -> new mesh.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';

const $ = id => document.getElementById(id);
const status = (msg, err) => { const el = $('status'); el.textContent = msg; el.classList.toggle('err', !!err); };

/* ---------------- parameters / sliders ---------------- */
const PARAMS = [
  { group: 'Head shape' },
  { id: 'width',  label: 'Width',  min: 0.85, max: 1.15, def: 1.0,  fmt: v => v.toFixed(2) },
  { id: 'height', label: 'Height', min: 0.88, max: 1.12, def: 1.0,  fmt: v => v.toFixed(2) },
  { id: 'depth',  label: 'Depth',  min: 0.85, max: 1.20, def: 1.0,  fmt: v => v.toFixed(2) },
  { group: 'Features (morphs)' },
  { id: 'jaw',   label: 'Jaw drop',    min: 0, max: 1, def: 0, fmt: v => Math.round(v * 100) + '%' },
  { id: 'smile', label: 'Smile',       min: 0, max: 1, def: 0, fmt: v => Math.round(v * 100) + '%' },
  { id: 'brow',  label: 'Brow raise',  min: 0, max: 1, def: 0, fmt: v => Math.round(v * 100) + '%' },
  { id: 'relief', label: 'Depth relief', min: 0.6, max: 1.7, def: 1.0, fmt: v => v.toFixed(2) + '×' },
  { group: 'Pose & scene' },
  { id: 'turn',  label: 'Turn',  min: -70, max: 70, def: 0, fmt: v => Math.round(v) + '°' },
  { id: 'nod',   label: 'Nod',   min: -35, max: 35, def: 0, fmt: v => Math.round(v) + '°' },
  { id: 'light', label: 'Light', min: 0.3, max: 1.8, def: 1.0, fmt: v => v.toFixed(2) },
  { id: 'wind',  label: 'Wind (Mira hair)', min: 0, max: 1, def: 0.35, fmt: v => Math.round(v * 100) + '%' },
];
const P = {};
for (const p of PARAMS) if (p.id) P[p.id] = p.def;

const PRESETS = {
  0: {}, // reference = defaults (handled below)
  1: { width: 0.93, height: 1.04, jaw: 0, smile: 0.1, brow: 0.1 },
  2: { width: 1.08, height: 0.98, jaw: 0.35, smile: 0.05, brow: 0 },
  3: { smile: 0.85, jaw: 0.3, brow: 0.15 },
  4: { brow: 0.9, smile: 0.08, jaw: 0.45 },
  5: { turn: 38, nod: 4 },
};
const DEFAULTS = { ...P };

function buildSliders() {
  const host = $('sliders');
  host.innerHTML = '';
  for (const p of PARAMS) {
    if (p.group) {
      const h = document.createElement('div');
      h.className = 'sgroup'; h.textContent = p.group;
      host.appendChild(h);
      continue;
    }
    const row = document.createElement('div');
    row.className = 'srow';
    row.innerHTML = `<label for="s-${p.id}">${p.label}</label>
      <input type="range" id="s-${p.id}" min="${p.min}" max="${p.max}" step="0.01" value="${P[p.id]}">
      <output id="o-${p.id}">${p.fmt(P[p.id])}</output>`;
    host.appendChild(row);
    const input = row.querySelector('input');
    input.addEventListener('input', () => {
      P[p.id] = parseFloat(input.value);
      $(`o-${p.id}`).textContent = p.fmt(P[p.id]);
      applyParams();
    });
  }
}
function syncSliders() {
  for (const p of PARAMS) {
    if (!p.id) continue;
    const el = $(`s-${p.id}`); if (!el) continue;
    el.value = P[p.id];
    $(`o-${p.id}`).textContent = p.fmt(P[p.id]);
  }
}

/* ---------------- three.js scene ---------------- */
const container = $('gl');
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
container.appendChild(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(38, 1, 0.05, 100);
camera.position.set(0.85, 0.35, 3.3);
const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(0, -0.02, 0);
controls.enableDamping = true;
controls.minDistance = 1.2; controls.maxDistance = 8;

scene.add(new THREE.HemisphereLight(0xffffff, 0x4a4238, 0.75));
const keyLight = new THREE.DirectionalLight(0xfff2e0, 1.35);
keyLight.position.set(2.2, 2.6, 3.2);
scene.add(keyLight);
const fillLight = new THREE.DirectionalLight(0xcfe0ff, 0.35);
fillLight.position.set(-2.5, 0.6, 2.0);
scene.add(fillLight);

const fitGroup = new THREE.Group();    // normalization scale/offset
const shapeGroup = new THREE.Group();  // user width/height/depth + pose
fitGroup.add(shapeGroup);
scene.add(fitGroup);
let headGroup = null;                  // meshes (replaced by live builds)
let faceMesh = null;                   // mesh receiving morphs
let faceBase = null;                   // Float32Array copy of base positions
let faceBox = null;                    // {minX..} for morph zones
let faceNormalGroups = null;           // vertex groups sharing a base position (smooth normals)

const texLoader = new THREE.TextureLoader();
function srgbTex(url) {
  const t = texLoader.load(url);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}
function sampleHairTint() {
  // average hair colour from the back/top orbit frames (central region,
  // skipping bright background and strongly saturated skin pixels)
  if (!orbitCaps.size) return null;
  const tc = document.createElement('canvas'); tc.width = tc.height = 96;
  const tg = tc.getContext('2d', { willReadFrequently: true });
  let r = 0, g = 0, b = 0, n = 0;
  for (const fr of orbitCaps.values()) {
    tg.clearRect(0, 0, 96, 96);
    tg.drawImage(fr.canvas, fr.W * 0.25, fr.H * 0.15, fr.W * 0.5, fr.H * 0.5, 0, 0, 96, 96);
    const d = tg.getImageData(0, 0, 96, 96).data;
    for (let i = 0; i < d.length; i += 16) {
      const R = d[i], G = d[i + 1], B = d[i + 2];
      const lum = 0.299 * R + 0.587 * G + 0.114 * B;
      if (lum > 205 || Math.max(R, G, B) - Math.min(R, G, B) > 90) continue;
      r += R; g += G; b += B; n++;
    }
  }
  return n > 40 ? [r / n, g / n, b / n] : null;
}
function hairCanvasTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 256;
  const g = c.getContext('2d');
  const img = g.createImageData(256, 256);
  const rng = (() => { let s = 4101; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();
  const tint = sampleHairTint();
  const dk = tint ? tint.map(v => Math.max(18, v * 0.45)) : [84, 64, 48];
  const lt = tint ? tint.map(v => Math.min(238, v * 1.65)) : [214, 214, 208];
  const streak = Array.from({ length: 256 }, () => rng());
  for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) {
    const t = Math.min(1, Math.max(0, streak[y] * 0.45 + rng() * 0.65 - 0.15));
    const i = (y * 256 + x) * 4;
    img.data[i] = dk[0] + (lt[0] - dk[0]) * t;
    img.data[i + 1] = dk[1] + (lt[1] - dk[1]) * t;
    img.data[i + 2] = dk[2] + (lt[2] - dk[2]) * t;
    img.data[i + 3] = 255;
  }
  g.putImageData(img, 0, 0);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  return t;
}
/* shared uniforms for wind (Mira hair) and touch deformation (skin/hair):
   patched materials all reference these same objects, so one update hits every program */
const windUniforms = {
  uTime: { value: 0 },
  uWindAmp: { value: 0 },
  uTouchPos: { value: new THREE.Vector3() },
  uTouchDir: { value: new THREE.Vector3() },
  uTouchAmp: { value: 0 },
  uTouchRad: { value: 0.5 },
};
function patchTouch(mat) {
  // soft-body poke: vertices near uTouchPos are pulled along uTouchDir (gaussian falloff)
  mat.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, windUniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>
        uniform vec3 uTouchPos; uniform vec3 uTouchDir;
        uniform float uTouchAmp; uniform float uTouchRad;`)
      .replace('#include <begin_vertex>', `#include <begin_vertex>
        float td = distance(transformed, uTouchPos);
        transformed += uTouchDir * (exp(-td*td/(uTouchRad*uTouchRad)) * uTouchAmp);`);
  };
  mat.customProgramCacheKey = () => 'touchskin';
  return mat;
}
function patchWindHair(mat) {
  // wind sway + flutter weighted by aWind.x (0 at root, 1 at tip), plus the touch pull
  mat.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, windUniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>
        attribute vec2 aWind;
        uniform float uTime; uniform float uWindAmp;
        uniform vec3 uTouchPos; uniform vec3 uTouchDir;
        uniform float uTouchAmp; uniform float uTouchRad;`)
      .replace('#include <begin_vertex>', `#include <begin_vertex>
        float bendF = pow(aWind.x, 1.6);
        float ph = aWind.y * 6.28318;
        float sway = sin(uTime*1.9 + ph + transformed.x*1.3 + transformed.y*0.8);
        float flutter = sin(uTime*7.1 + ph*3.7 + aWind.x*11.0);
        transformed += vec3(0.9, 0.28, 0.5) * (sway*0.75 + flutter*0.35) * bendF * uWindAmp;
        float td = distance(transformed, uTouchPos);
        transformed += uTouchDir * (exp(-td*td/(uTouchRad*uTouchRad)) * uTouchAmp) * (0.25 + 0.75*bendF);`);
  };
  mat.customProgramCacheKey = () => 'windhair';
  return mat;
}
const skinMat = patchTouch(new THREE.MeshStandardMaterial({ color: 0xd9a988, roughness: 0.72 }));
/* selectable built-in models: photo reconstruction vs generated+polished vs Mira */
const MODELS = {
  canonical: { dir: 'assets/reconstructed', skin: 0xd9a988, fallback: ['face', 'hair', 'skin', 'skin', 'eye'] },
  polished:  { dir: 'assets/polished', skin: 0xa2746c, fallback: ['face', 'hair', 'skin', 'eye', 'socket'] },
  mira:      { dir: 'assets/mira', skin: 0xd9a988, mira: true, extras: ['hair.obj'],
               fallback: ['face', 'lips', 'cavity', 'eye_l', 'eye_r', 'teeth', 'tongue', 'brow', 'lash', 'hoop', 'skin', 'hair2'] },
};
let currentModel = 'canonical';
let fileMats = null;
function buildFileMats(dir, skinColor) {
  const m = {
    face: new THREE.MeshStandardMaterial({ map: srgbTex(dir + '/texture.jpg'), roughness: 0.68 }),
    hair: new THREE.MeshStandardMaterial({ map: srgbTex(dir + '/hair_texture.png'), roughness: 0.92 }),
    eye: new THREE.MeshStandardMaterial({ map: srgbTex(dir + '/eyeball_texture.png'), roughness: 0.5 }),
    skin: new THREE.MeshStandardMaterial({ color: skinColor, roughness: 0.72 }),
    socket: new THREE.MeshStandardMaterial({ color: 0x2a1d16, roughness: 0.95 }),
  };
  patchTouch(m.face); patchTouch(m.skin);
  return m;
}
function buildMiraMats(dir) {
  // Mira (tools/export_mira.py): baked skin/lips textures share one tangent
  // normal map; eyes are per-eye textures rasterised from vertex colours;
  // flat colours are the blend's Principled bases converted to sRGB hex.
  const normalTex = texLoader.load(dir + '/mira_skin_normal.png');
  const m = {
    face: new THREE.MeshStandardMaterial({ map: srgbTex(dir + '/mira_skin_base.png'), normalMap: normalTex, roughness: 0.62 }),
    lips: new THREE.MeshStandardMaterial({ map: srgbTex(dir + '/mira_lips_base.png'), normalMap: normalTex, roughness: 0.5 }),
    cavity: new THREE.MeshStandardMaterial({ color: 0x450019, roughness: 0.62 }),
    eye_l: new THREE.MeshStandardMaterial({ map: srgbTex(dir + '/mira_eye_l.png'), roughness: 0.22 }),
    eye_r: new THREE.MeshStandardMaterial({ map: srgbTex(dir + '/mira_eye_r.png'), roughness: 0.22 }),
    teeth: new THREE.MeshStandardMaterial({ color: 0xcec0ad, roughness: 0.34 }),
    tongue: new THREE.MeshStandardMaterial({ color: 0xa04545, roughness: 0.42 }),
    brow: new THREE.MeshStandardMaterial({ color: 0x3d2318, roughness: 0.56 }),
    lash: new THREE.MeshStandardMaterial({ color: 0x301b12, roughness: 0.53 }),
    hoop: new THREE.MeshStandardMaterial({ color: 0xefb56a, metalness: 1.0, roughness: 0.22 }),
    hair: new THREE.MeshStandardMaterial({ color: 0x57341d, roughness: 0.85 }),
    hair1: new THREE.MeshStandardMaterial({ color: 0x3a2211, roughness: 0.9 }),
    hair2: new THREE.MeshStandardMaterial({ color: 0x57341d, roughness: 0.85 }),
    hair3: new THREE.MeshStandardMaterial({ color: 0x7a4e2a, roughness: 0.85 }),
    skin: new THREE.MeshStandardMaterial({ color: 0xd9a988, roughness: 0.65 }),
  };
  patchTouch(m.face); patchTouch(m.lips); patchTouch(m.brow); patchTouch(m.lash); patchTouch(m.skin);
  patchWindHair(m.hair); patchWindHair(m.hair1); patchWindHair(m.hair2); patchWindHair(m.hair3);
  return m;
}
function disposeFileMats() {
  if (!fileMats) return;
  for (const m of Object.values(fileMats)) { if (m.map) m.map.dispose(); m.dispose(); }
  fileMats = null;
}

function fitHeight(obj, fitObj) {
  const box = new THREE.Box3().setFromObject(fitObj || obj);
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  const s = 2.05 / Math.max(size.y, 1e-6);
  fitGroup.scale.setScalar(s);
  fitGroup.position.set(-center.x * s, -center.y * s, -center.z * s);
}

function registerFaceMesh(mesh) {
  faceMesh = mesh;
  const pos = mesh.geometry.getAttribute('position');
  faceBase = new Float32Array(pos.array);
  let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9, maxZ = -1e9, minZ = 1e9;
  for (let i = 0; i < faceBase.length; i += 3) {
    minX = Math.min(minX, faceBase[i]); maxX = Math.max(maxX, faceBase[i]);
    minY = Math.min(minY, faceBase[i + 1]); maxY = Math.max(maxY, faceBase[i + 1]);
    maxZ = Math.max(maxZ, faceBase[i + 2]); minZ = Math.min(minZ, faceBase[i + 2]);
  }
  const H0 = maxY - minY;
  const eyeBand = [];
  for (let i = 0; i < faceBase.length; i += 3) {
    const fy = (faceBase[i + 1] - minY) / H0;
    if (fy > 0.50 && fy < 0.64) eyeBand.push(faceBase[i + 2]);
  }
  eyeBand.sort((a, b) => a - b);
  const zAnchor = eyeBand.length ? eyeBand[Math.floor(eyeBand.length / 2)] : (maxZ + minZ) / 2;
  faceBox = { minX, maxX, minY, maxY, maxZ, minZ, W: maxX - minX, H: H0, cx: (minX + maxX) / 2, zAnchor };
  // group duplicated vertices that share a base position, so applyMorphs can
  // average their (flat) face normals into smooth vertex normals
  {
    const posMap = new Map(), groups = [];
    for (let v = 0; v < faceBase.length / 3; v++) {
      const key = faceBase[v * 3].toFixed(3) + ',' + faceBase[v * 3 + 1].toFixed(3) + ',' + faceBase[v * 3 + 2].toFixed(3);
      let g = posMap.get(key);
      if (g === undefined) { g = groups.length; posMap.set(key, g); groups.push([]); }
      groups[g].push(v);
    }
    faceNormalGroups = groups.filter(g => g.length > 1);
  }
  applyMorphs();
}

function applyMorphs() {
  if (!faceMesh || !faceBase || !faceBox) return;
  const { minY, maxY, maxZ, W, H, cx, zAnchor } = faceBox;
  const pos = faceMesh.geometry.getAttribute('position');
  const a = pos.array;
  const jawTop = minY + 0.34 * H;
  const mouthY = minY + 0.20 * H;
  const cornerDX = 0.17 * W, browY = minY + 0.66 * H;
  const clamp01 = v => Math.min(1, Math.max(0, v));
  const smooth = t => { t = clamp01(t); return t * t * (3 - 2 * t); };
  for (let i = 0; i < faceBase.length; i += 3) {
    const x = faceBase[i], y = faceBase[i + 1], z = faceBase[i + 2];
    let dx = 0, dy = 0, dz = 0;
    // jaw: lower face moves down + slightly forward
    if (P.jaw > 0) {
      const w = smooth((jawTop - y) / Math.max(jawTop - minY, 1e-6));
      dy -= P.jaw * 0.045 * H * w;
      dz += P.jaw * 0.018 * H * w;
    }
    // smile: gaussian around mouth corners
    if (P.smile > 0 && z > maxZ - 0.30 * W) {
      const sgn = x >= cx ? 1 : -1;
      const cnx = cx + sgn * cornerDX;
      const d2 = ((x - cnx) / (0.16 * W)) ** 2 + ((y - mouthY) / (0.10 * H)) ** 2;
      const w = Math.exp(-d2);
      dx += sgn * P.smile * 0.045 * W * w;
      dy += P.smile * 0.020 * H * w;
      dz += P.smile * 0.008 * W * w;
    }
    // brow raise: band near brow line, front only
    if (P.brow > 0) {
      const wy = Math.exp(-(((y - browY) / (0.10 * H)) ** 2));
      const wx = clamp01(1 - Math.abs(x - cx) / (0.34 * W));
      const wz = clamp01((z - (maxZ - 0.35 * W)) / (0.35 * W));
      dy += P.brow * 0.035 * H * wy * wx * wz;
    }
    a[i] = x + dx; a[i + 1] = y + dy; a[i + 2] = zAnchor + (z - zAnchor) * P.relief + dz;
  }
  pos.needsUpdate = true;
  faceMesh.geometry.computeVertexNormals();
  // smooth normals: average face normals across duplicated vertices that
  // share a base position (keeps the densified surface from looking faceted)
  const nAttr = faceMesh.geometry.getAttribute('normal');
  if (nAttr && faceNormalGroups) {
    const na = nAttr.array;
    for (const g of faceNormalGroups) {
      let x = 0, y = 0, z = 0;
      for (const v of g) { x += na[v * 3]; y += na[v * 3 + 1]; z += na[v * 3 + 2]; }
      const l = Math.hypot(x, y, z) || 1;
      x /= l; y /= l; z /= l;
      for (const v of g) { na[v * 3] = x; na[v * 3 + 1] = y; na[v * 3 + 2] = z; }
    }
    nAttr.needsUpdate = true;
  }
}

let spinAngle = 0;
function applyParams() {
  shapeGroup.scale.set(P.width, P.height, P.depth);
  shapeGroup.rotation.x = THREE.MathUtils.degToRad(P.nod);
  shapeGroup.rotation.y = THREE.MathUtils.degToRad(P.turn) + spinAngle;
  keyLight.intensity = 1.35 * P.light;
  windUniforms.uWindAmp.value = (P.wind || 0) * 0.45;
  applyMorphs();
}

/* load a built-in model (photo reconstruction / generated+polished / Mira) */
function loadModel(key) {
  const M = MODELS[key];
  if (!M) return;
  currentModel = key;
  const mats = M.mira ? buildMiraMats(M.dir) : buildFileMats(M.dir, M.skin);
  $('loading').style.display = '';
  $('loading').textContent = 'Loading ' + M.dir + '/face.obj …';
  new OBJLoader().load(M.dir + '/face.obj', async obj => {
    if (M.extras) { // extra OBJ files merged into the same group (Mira hair)
      for (const ex of M.extras) {
        try { obj.add(await new OBJLoader().loadAsync(M.dir + '/' + ex)); }
        catch (e) { console.warn('extra model file failed:', ex, e); }
      }
    }
    // material by group name: longest key that equals or prefixes the name
    // (Mira: eye_l, teeth_u, brow_r, hair1…; canonical/polished: face, eye…)
    const matKeys = Object.keys(mats).sort((a, b) => b.length - a.length);
    let largest = null, largestN = -1, faceFound = false;
    obj.traverse(o => {
      if (!o.isMesh) return;
      const name = (o.name || '').toLowerCase();
      const mk = matKeys.find(k => name === k || name.startsWith(k));
      o.material = mk ? mats[mk] : mats.skin;
      if (M.mira && name.startsWith('hair')) {
        // exporter writes (along-strand, phase) into uv; expose it as aWind for the wind shader
        const uvA = o.geometry.getAttribute('uv');
        if (uvA && !o.geometry.getAttribute('aWind')) {
          o.geometry.setAttribute('aWind', new THREE.BufferAttribute(new Float32Array(uvA.array), 2));
        }
      }
      if (name === 'face') faceFound = true;
      const n = o.geometry.getAttribute('position').count;
      if (largest === null || n > largestN) { largest = o; largestN = n; }
      if (name === 'face') largest = o;
    });
    if (!faceFound && largest) { // single mesh with material groups
      largest.material = M.fallback.map(s => mats[s]);
    }
    if (headGroup) {
      shapeGroup.remove(headGroup);
      headGroup.traverse(o => { if (o.geometry) o.geometry.dispose(); });
    }
    disposeFileMats();
    fileMats = mats;
    headGroup = obj;
    shapeGroup.add(obj);
    // Mira: frame on the head/neck mesh so the face fills the view (the long
    // hair hangs below the initial frame; zoom out to see all of it)
    fitHeight(obj, M.mira ? largest : obj);
    updateHeadSphere(largest);
    if (largest) registerFaceMesh(largest);
    $('loading').style.display = 'none';
    applyParams();
    status(key === 'mira'
      ? 'Mira — Blender Studio base mesh (CC0), baked skin/eyes, thinned strand hair. Drag to orbit.'
      : key === 'polished'
        ? 'Generated + Blender-polished head — complete cranium/ears/neck, photo texture. Drag to orbit.'
        : 'Reconstructed head loaded — drag to orbit. Use the camera panel to rebuild from your own angles.');
  }, undefined, err => {
    console.error(err);
    $('loading').textContent = 'Could not load ' + M.dir + '/face.obj — serve over HTTP (e.g. python3 tools/serve_web.py).';
    status('OBJ load failed. Serve the folder over HTTP.', true);
  });
}
loadModel('canonical');
$('modelSel').addEventListener('change', e => loadModel(e.target.value));

/* touch deform: pointer ray vs a proxy sphere around the face (cheap — no
   mesh raycast); dragging pulls skin/hair vertices near the grab point via
   the shared shader uniforms, releasing springs back (amp decays in the loop) */
const headSphere = new THREE.Sphere(new THREE.Vector3(), 1);
function updateHeadSphere(mesh) {
  if (!mesh) return;
  fitGroup.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(mesh);
  headSphere.center.copy(box.getCenter(new THREE.Vector3()));
  const s = box.getSize(new THREE.Vector3());
  headSphere.radius = Math.max(s.x, s.y) * 0.42;
}
let touchMode = false, deforming = false;
const grabLocal = new THREE.Vector3();
const deformRay = new THREE.Raycaster();
const deformNdc = new THREE.Vector2();
function deformRayLocal(ev) {
  const r = renderer.domElement.getBoundingClientRect();
  deformNdc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  deformRay.setFromCamera(deformNdc, camera);
  if (!faceMesh) return null;
  const hit = deformRay.ray.intersectSphere(headSphere, new THREE.Vector3());
  if (hit) return faceMesh.worldToLocal(hit.clone());
  // missed the proxy: project onto it so an outward drag keeps pulling
  const p = deformRay.ray.closestPointToPoint(headSphere.center, new THREE.Vector3());
  p.sub(headSphere.center).normalize().multiplyScalar(headSphere.radius).add(headSphere.center);
  return faceMesh.worldToLocal(p);
}
renderer.domElement.addEventListener('pointerdown', ev => {
  if (!touchMode || ev.button === 2 || !faceMesh) return;
  const r = renderer.domElement.getBoundingClientRect();
  deformNdc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  deformRay.setFromCamera(deformNdc, camera);
  if (!deformRay.ray.intersectSphere(headSphere, new THREE.Vector3())) return; // empty space: orbit instead
  const loc = deformRayLocal(ev);
  if (!loc) return;
  deforming = true;
  controls.enabled = false;
  grabLocal.copy(loc);
  windUniforms.uTouchPos.value.copy(loc);
  windUniforms.uTouchDir.value.set(0, 0, 0);
  try { renderer.domElement.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
});
renderer.domElement.addEventListener('pointermove', ev => {
  if (!deforming) return;
  const loc = deformRayLocal(ev);
  if (!loc) return;
  const dir = loc.sub(grabLocal);
  if (dir.length() > 0.6) dir.setLength(0.6);
  windUniforms.uTouchDir.value.copy(dir);
});
function endDeform() {
  if (!deforming) return;
  deforming = false;
  controls.enabled = true; // amp springs back to 0 in the render loop
}
renderer.domElement.addEventListener('pointerup', endDeform);
renderer.domElement.addEventListener('pointercancel', endDeform);
$('tgl-touch').addEventListener('change', e => {
  touchMode = e.target.checked;
  if (!touchMode) endDeform();
  status(touchMode
    ? 'Touch deform on — drag on the face or hair to pull it; let go and it springs back. Drag empty space to orbit.'
    : 'Touch deform off — drag to orbit.');
});

/* ---------------- presets / storage / toggles ---------------- */
$('applyPreset').addEventListener('click', () => {
  Object.assign(P, DEFAULTS);
  const pr = PRESETS[$('preset').value];
  if (pr) Object.assign(P, pr);
  syncSliders(); applyParams();
  status('Preset applied.');
});
$('reset').addEventListener('click', () => { Object.assign(P, DEFAULTS); syncSliders(); applyParams(); status('Reset to reference likeness.'); });
$('save').addEventListener('click', () => { localStorage.setItem('face-rigger-web-v2', JSON.stringify(P)); status('Sliders saved in this browser.'); });
$('load').addEventListener('click', () => {
  try {
    const s = JSON.parse(localStorage.getItem('face-rigger-web-v2') || 'null');
    if (!s) { status('No saved sliders found.', true); return; }
    Object.assign(P, s); syncSliders(); applyParams(); status('Saved sliders loaded.');
  } catch (e) { status('Saved data unreadable.', true); }
});
$('tgl-wire').addEventListener('change', e => {
  const v = e.target.checked;
  if (headGroup) headGroup.traverse(o => { if (o.isMesh && o.material && 'wireframe' in o.material) o.material.wireframe = v; });
});
$('tgl-spin').addEventListener('change', () => {});

/* ---------------- resize + render loop ---------------- */
function resize() {
  const w = container.clientWidth || 2, h = container.clientHeight || 2;
  renderer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(container);
resize();
const clock = new THREE.Clock();
(function loop() {
  requestAnimationFrame(loop);
  const dt = clock.getDelta();
  windUniforms.uTime.value = performance.now() * 0.001;
  {
    const target = deforming ? 1 : 0;
    const rate = deforming ? 10 : 3.5;
    windUniforms.uTouchAmp.value += (target - windUniforms.uTouchAmp.value) * (1 - Math.exp(-dt * rate));
  }
  if ($('tgl-spin').checked) {
    spinAngle += dt * 0.45;
    shapeGroup.rotation.y = THREE.MathUtils.degToRad(P.turn) + spinAngle;
  }
  controls.update();
  renderer.render(scene, camera);
})();

buildSliders();
applyParams();

/* ================================================================
   Live camera capture + JS fusion build
   ================================================================ */
const video = $('cam');
let camStream = null, faceMeshSolver = null, solverBusy = false;
let latestLM = null, latestYaw = null, latestPitch = null, latestSlot = null;
const SLOT_LABEL = { front: 'Front', right45: 'Right 45°', left45: 'Left 45°', rightProfile: 'Right profile', leftProfile: 'Left profile', faceUp: 'Face up', faceDown: 'Face down', crown: 'Crown (top)', backRight: 'Back right 135°', back: 'Back of head', backLeft: 'Back left 135°' };
const captures = new Map(); // slot -> {canvas, pts:Float32Array, W, H, yaw, pitch}
// dense sweep frames: every few degrees of head movement while recording or
// auto-capturing; fused into the geometry at build time (texture still comes
// from the <=7 slot captures)
const denseFrames = [];
const DENSE_CAP = 160;
let lastDenseAt = 0, lastDenseYaw = null, lastDensePitch = null, denseFullWarned = false;
// full-orbit extras: back-of-head frames have no face to track, so they are
// grabbed on a timer once the head turns past profile (used for hair colour)
const orbitCaps = new Map(); // slot -> {canvas, W, H, sharpness}
let fullOrbit = false;
let lastTrackedAt = 0, lastTrackedYaw = null, prevTrackedYaw = null, lastOrbitAt = 0;
let stillResolver = null, importBusy = false;
function orbitSeqSlots() {
  const dir = (lastTrackedYaw !== null && prevTrackedYaw !== null) ? Math.sign(lastTrackedYaw - prevTrackedYaw) : 0;
  return dir > 0 ? ['backLeft', 'back', 'backRight'] : ['backRight', 'back', 'backLeft'];
}
function nextOrbitSlot() { return orbitSeqSlots().find(s => !orbitCaps.has(s)) || null; }
function grabOrbitFrame() {
  if (!video.videoWidth) return null;
  const W = video.videoWidth, H = video.videoHeight;
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  c.getContext('2d').drawImage(video, 0, 0, W, H);
  const fr = { canvas: c, W, H, sharpness: frameSharpness(c) };
  const slot = nextOrbitSlot() || 'back'; // all three filled: refresh 'back' if sharper
  const prev = orbitCaps.get(slot);
  if (prev && fr.sharpness <= (prev.sharpness || 0)) return null;
  orbitCaps.set(slot, fr);
  lastOrbitAt = performance.now();
  refreshSlotChips();
  return slot;
}
function maybeOrbitTimed(now) {
  if (!fullOrbit || !camStream || importBusy || latestLM) return;
  if (lastTrackedYaw === null || Math.abs(lastTrackedYaw) < 0.55) return; // must have turned past profile
  if (now - lastTrackedAt < 900 || now - lastTrackedAt > 6000) return;
  if (now - lastOrbitAt < 1100) return;
  const slot = grabOrbitFrame();
  if (slot) status(`Full orbit: captured ${SLOT_LABEL[slot]} (timed — keep turning slowly).`);
}

function slotForRatio(r, p) {
  // user-perspective labels: raw ratio < 0 means the user turned to THEIR right
  // pitch slots only near front yaw; p = face-normal tilt (front baseline ~+0.25,
  // ~25° face-up ≈ -0.18, ~25° face-down ≈ +0.68 — measured on real landmarks)
  if (p !== null && p !== undefined && Math.abs(r) < 0.22) {
    if (p < 0.02) return 'faceUp';
    if (p > 0.82) return 'crown';      // extreme face-down: camera sees the top of the head
    if (p > 0.50) return 'faceDown';
  }
  const a = Math.abs(r);
  if (a < 0.13) return 'front';
  if (a < 0.60) return r < 0 ? 'right45' : 'left45';
  return r < 0 ? 'rightProfile' : 'leftProfile';
}
// per-slot pose windows: yaw/pitch centres + tolerances (pitch centre = front baseline 0.25)
const SLOT_POSE = {
  front:         { yaw: 0,     yawTol: 0.10, pitch: 0.25,  pitchTol: 0.20 },
  right45:       { yaw: -0.35, yawTol: 0.16, pitch: 0.25,  pitchTol: 9 },
  left45:        { yaw: 0.35,  yawTol: 0.16, pitch: 0.25,  pitchTol: 9 },
  rightProfile:  { yaw: -0.85, yawTol: 0.24, pitch: 0.25,  pitchTol: 9 },
  leftProfile:   { yaw: 0.85,  yawTol: 0.24, pitch: 0.25,  pitchTol: 9 },
  faceUp:        { yaw: 0,     yawTol: 0.20, pitch: -0.18, pitchTol: 0.22 },
  faceDown:      { yaw: 0,     yawTol: 0.20, pitch: 0.68,  pitchTol: 0.22 },
  crown:         { yaw: 0,     yawTol: 0.28, pitch: 0.95,  pitchTol: 0.18 },
};
const TOTAL_SLOTS = Object.keys(SLOT_POSE).length;
function slotCloseness(slot, yaw, pitch) { // <= 1 means inside the slot's pose window
  const p = SLOT_POSE[slot];
  if (!p) return 9;
  const dy = Math.abs(yaw - p.yaw) / p.yawTol;
  const dp = (pitch === null || pitch === undefined) ? 0 : Math.abs(pitch - p.pitch) / p.pitchTol;
  return Math.max(dy, dp);
}
let autoCap = false, recording = false, recStart = 0, dwellSlot = null, dwellStart = 0;
const lastAutoAt = {};
function yawRatio(lm) {
  const eL = lm[468] || lm[33], eR = lm[473] || lm[263], nose = lm[1];
  const midX = (eL.x + eR.x) / 2;
  const d = Math.hypot(eR.x - eL.x, eR.y - eL.y) || 1e-6;
  return (nose.x - midX) / d;
}
function pitchRatio(lm, aspect) {
  // y-component of the face-plane normal (eye axis x forehead->chin axis):
  // front ≈ +0.25 (anatomical forehead slope), face-down grows toward +0.7,
  // face-up drops through 0 toward -0.2. Coordinates: x right, y down, z away.
  const a = aspect || 4 / 3;
  const P = i => [lm[i].x, lm[i].y * a, lm[i].z];
  const eL = P(33), eR = P(263), fore = P(10), chin = P(152);
  const h = [eR[0] - eL[0], eR[1] - eL[1], eR[2] - eL[2]];
  const v = [chin[0] - fore[0], chin[1] - fore[1], chin[2] - fore[2]];
  let n = [h[1] * v[2] - h[2] * v[1], h[2] * v[0] - h[0] * v[2], h[0] * v[1] - h[1] * v[0]];
  const len = Math.hypot(n[0], n[1], n[2]);
  if (!len) return 0.25;
  n = n.map(x => x / len);
  if (n[2] > 0) n = n.map(x => -x); // want the normal pointing toward the camera (-z)
  return n[1];
}
function refreshSlotChips() {
  document.querySelectorAll('.slot').forEach(el => {
    const s = el.dataset.slot;
    el.classList.toggle('done', captures.has(s) || orbitCaps.has(s));
    el.classList.toggle('next', !captures.has(s) && s === latestSlot);
  });
  document.querySelectorAll('.gz').forEach(el => {
    const s = el.dataset.slot;
    el.classList.toggle('done', captures.has(s));
    el.classList.toggle('next', !captures.has(s) && s === latestSlot);
  });
  $('buildHead').disabled = captures.size === 0 && denseFrames.length === 0;
  $('clearCaps').disabled = captures.size === 0 && denseFrames.length === 0;
  updateGuide();
}
function updateGuide() {
  const g = $('guide'); if (!g) return;
  const has = s => captures.has(s), hasO = s => orbitCaps.has(s);
  let txt;
  if (!camStream && !captures.size && !orbitCaps.size) txt = 'Start the camera (or import orbit photos), then turn slowly — every angle captures itself.';
  else if (!has('front')) txt = 'Look straight at the camera…';
  else if (!has('rightProfile')) txt = 'Now turn slowly to your RIGHT — hold the 45° and the full profile.';
  else if (fullOrbit && !(hasO('backRight') && hasO('back'))) txt = 'Keep turning RIGHT past profile — back-of-head shots capture themselves (timed)…';
  else if (!has('leftProfile')) txt = 'Now turn slowly to your LEFT — hold the 45° and the full profile.' + (fullOrbit && !hasO('backLeft') ? ' Keep going past profile for the back-left shot.' : '');
  else if (!has('right45') || !has('left45')) txt = 'Almost there — drift back through the 45° angles.';
  else if (!has('faceUp')) txt = 'Now tilt your face UP — chin raised, looking toward the ceiling…';
  else if (!has('faceDown')) txt = 'Now tilt your face DOWN — chin tucked, looking at the floor…';
  else if (fullOrbit && !has('crown')) txt = 'Last one: tilt fully DOWN until the camera sees the top of your head (crown)…';
  else txt = `All ${TOTAL_SLOTS} angles${fullOrbit ? ' + back-of-head shots' : ''} captured ✓ — hit “Build head”.`;
  g.textContent = txt;
}
function updateGauge() {
  const m = $('gmarker'); if (!m) return;
  const pm = $('pmarker');
  if (!latestLM || latestYaw === null || latestYaw === undefined) {
    m.style.display = 'none';
    if (pm) pm.style.display = 'none';
    return;
  }
  m.style.display = 'block';
  const r = Math.max(-1.1, Math.min(1.1, latestYaw));
  m.style.left = ((1.1 - r) / 2.2 * 100) + '%';
  if (pm) {
    if (latestPitch === null || latestPitch === undefined) { pm.style.display = 'none'; return; }
    pm.style.display = 'block';
    const p = Math.max(-0.6, Math.min(0.95, latestPitch));
    pm.style.left = ((p + 0.6) / 1.55 * 100) + '%';
  }
}
function frameSharpness(canvas) {
  const w = 96, h = 72;
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(canvas, 0, 0, w, h);
  const d = g.getImageData(0, 0, w, h).data;
  let sum = 0;
  for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {
    const i = (y * w + x) * 4;
    sum += Math.abs(d[i + 4] - d[i]) + Math.abs(d[i + w * 4] - d[i]);
  }
  return sum / (w * h);
}
function capFromLM(canvas, lm, W, H, yaw, pitch, slot) {
  const pts = new Float32Array(478 * 3);
  for (let i = 0; i < 478 && i < lm.length; i++) {
    pts[i * 3] = lm[i].x * W;
    pts[i * 3 + 1] = lm[i].y * H;
    pts[i * 3 + 2] = lm[i].z * W;
  }
  return { canvas, pts, W, H, yaw, pitch, slot, sharpness: frameSharpness(canvas) };
}
function snapshotCapture(slot, dense = false) {
  if (!latestLM || !video.videoWidth) return null;
  const W = video.videoWidth, H = video.videoHeight;
  const c = document.createElement('canvas');
  if (dense) { c.width = 640; c.height = Math.round(640 * H / W); }
  else { c.width = W; c.height = H; }
  c.getContext('2d').drawImage(video, 0, 0, c.width, c.height);
  return capFromLM(c, latestLM, W, H, latestYaw, latestPitch, slot);
}
function stopSweep() {
  recording = false;
  $('sweepBtn').textContent = 'Record head sweep';
  const have = [...captures.keys()].map(s => SLOT_LABEL[s]).join(', ') || 'none';
  status(`Sweep stopped — ${denseFrames.length} dense frames stored; angles: ${have}. Build fuses every frame.`);
  updateGuide();
}
function collectDenseFrame(now) {
  if (lastDenseAt && now - lastDenseAt < 180) return;
  if (lastDenseYaw !== null && Math.abs(latestYaw - lastDenseYaw) < 0.03 &&
      Math.abs((latestPitch ?? 0.25) - (lastDensePitch ?? 0.25)) < 0.03) return;
  if (denseFrames.length >= DENSE_CAP) {
    if (!denseFullWarned) { denseFullWarned = true; status(`Dense frame store full (${DENSE_CAP}) — further movement is not stored.`); }
    return;
  }
  const cap = snapshotCapture('sweep', true);
  if (!cap) return;
  denseFrames.push(cap);
  lastDenseAt = now; lastDenseYaw = latestYaw; lastDensePitch = latestPitch;
  refreshSlotChips();
}
function maybeAutoCapture(now) {
  if (recording && now - recStart > 15000) stopSweep();
  if (!latestLM || !latestSlot) return;
  if (!autoCap && !recording) return;
  const slot = latestSlot;
  const closeness = slotCloseness(slot, latestYaw, latestPitch);
  if (closeness > 1) { dwellSlot = null; return; }
  if (dwellSlot !== slot) { dwellSlot = slot; dwellStart = now; return; }
  if (now - dwellStart < 300) return;
  if (lastAutoAt[slot] && now - lastAutoAt[slot] < 1200) return;
  const prev = captures.get(slot);
  if (prev && !recording) {
    const prevClose = slotCloseness(slot, prev.yaw, prev.pitch);
    if (closeness > prevClose - 0.18) return; // already have a well-centred capture
  }
  const cap = snapshotCapture(slot);
  if (!cap) return;
  if (prev) {
    const prevClose = slotCloseness(slot, prev.yaw, prev.pitch);
    const betterCenter = closeness < prevClose - 0.13;
    const sharper = recording && closeness < prevClose + 0.25 && cap.sharpness > (prev.sharpness || 0) * 1.2;
    if (!betterCenter && !sharper) return;
  }
  const isNew = !prev;
  captures.set(slot, cap);
  lastAutoAt[slot] = now;
  refreshSlotChips();
  if (isNew) status(`Auto-captured ${SLOT_LABEL[slot]} (${captures.size}/${TOTAL_SLOTS} angles).`);
}
function handleFaceResults(res) {
  solverBusy = false;
  if (stillResolver) { // an imported still photo is waiting on this result
    const r = stillResolver; stillResolver = null;
    const l = res.multiFaceLandmarks;
    r(l && l[0] ? l[0] : null);
    return;
  }
  const list = res.multiFaceLandmarks;
  if (list && list[0]) {
    latestLM = list[0];
    latestYaw = yawRatio(latestLM);
    latestPitch = pitchRatio(latestLM, video.videoHeight && video.videoWidth ? video.videoHeight / video.videoWidth : 4 / 3);
    latestSlot = slotForRatio(latestYaw, latestPitch);
    prevTrackedYaw = lastTrackedYaw; lastTrackedYaw = latestYaw; lastTrackedAt = performance.now();
    $('yawReadout').textContent = `Yaw ${latestYaw >= 0 ? '+' : ''}${latestYaw.toFixed(2)} · Tilt ${latestPitch >= 0 ? '+' : ''}${latestPitch.toFixed(2)} → ${SLOT_LABEL[latestSlot]}`;
    $('capture').disabled = false;
  } else {
    latestLM = null; latestSlot = null; latestPitch = null;
    if (fullOrbit && lastTrackedYaw !== null && Math.abs(lastTrackedYaw) >= 0.55) {
      $('yawReadout').textContent = 'Past profile — keep turning, back-of-head shots grab themselves…';
    } else {
      $('yawReadout').textContent = 'No face in frame — look at the camera.';
      $('capture').disabled = true;
    }
    maybeOrbitTimed(performance.now());
  }
  updateGauge();
  maybeAutoCapture(performance.now());
  if ((recording || autoCap) && latestLM) collectDenseFrame(performance.now());
  refreshSlotChips();
}
function ensureSolver() {
  if (faceMeshSolver) return faceMeshSolver;
  if (typeof FaceMesh === 'undefined') throw new Error('MediaPipe FaceMesh failed to load (network needed for CDN).');
  faceMeshSolver = new FaceMesh({ locateFile: f => `https://cdn.jsdelivr.net/npm/@mediapipe/face_mesh/${f}` });
  faceMeshSolver.setOptions({ maxNumFaces: 1, refineLandmarks: true, minDetectionConfidence: 0.5 });
  faceMeshSolver.onResults(handleFaceResults);
  return faceMeshSolver;
}
$('camStart').addEventListener('click', async () => {
  if (camStream) { // stop
    camStream.getTracks().forEach(t => t.stop());
    camStream = null;
    $('camStart').textContent = 'Start camera';
    $('capture').disabled = true;
    $('yawReadout').textContent = 'Camera off.';
    latestSlot = null; latestPitch = null;
    if (recording) { recording = false; $('sweepBtn').textContent = 'Record head sweep'; }
    updateGauge();
    refreshSlotChips();
    return;
  }
  try {
    if (typeof FaceMesh === 'undefined') throw new Error('MediaPipe FaceMesh failed to load (network needed for CDN).');
    camStream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 960 }, facingMode: 'user' }, audio: false });
    video.srcObject = camStream;
    await video.play();
    ensureSolver();
    $('camStart').textContent = 'Stop camera';
    status('Camera live. Turn your head slowly; capture each angle when the readout matches.');
    (function pump() {
      if (!camStream) return;
      if (video.readyState >= 2 && !solverBusy && !importBusy) {
        solverBusy = true;
        faceMeshSolver.send({ image: video }).catch(() => { solverBusy = false; });
      }
      requestAnimationFrame(pump);
    })();
  } catch (e) {
    console.error(e);
    status('Camera error: ' + e.message, true);
  }
});
$('capture').addEventListener('click', () => {
  if (!latestLM || !latestSlot) return;
  const cap = snapshotCapture(latestSlot);
  if (!cap) return;
  captures.set(latestSlot, cap);
  refreshSlotChips();
  const have = [...captures.keys()].map(s => SLOT_LABEL[s]).join(', ');
  status(`Captured ${SLOT_LABEL[latestSlot]}. Angles so far: ${have}. ${captures.size >= 3 ? 'You can build now — profiles add accuracy.' : 'Capture at least front + both 45° views. (Tip: enable Auto-capture and just turn.)'}`);
});
$('tgl-auto').addEventListener('change', e => {
  autoCap = e.target.checked;
  if (autoCap && !camStream) status('Auto-capture on — start the camera and turn slowly; angles grab themselves.');
  else if (autoCap) status('Auto-capture on — just turn your head slowly through each angle.');
});
$('sweepBtn').addEventListener('click', () => {
  if (!camStream) { status('Start the camera first, then record a sweep.', true); return; }
  if (recording) { stopSweep(); return; }
  recording = true; recStart = performance.now();
  $('sweepBtn').textContent = 'Stop sweep';
  status('Sweep recording — turn slowly RIGHT (pause at the profile), back through front, slowly LEFT, then back to centre and tilt face-up, then face-down. Auto-stops after 15 s.');
});
window.addEventListener('keydown', e => {
  if (e.code === 'Space' && camStream && latestLM && latestSlot && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) {
    e.preventDefault();
    const cap = snapshotCapture(latestSlot);
    if (cap) { captures.set(latestSlot, cap); refreshSlotChips(); status(`Captured ${SLOT_LABEL[latestSlot]} (spacebar).`); }
  }
});
$('clearCaps').addEventListener('click', () => {
  captures.clear(); orbitCaps.clear();
  lastOrbitAt = 0; lastTrackedYaw = null; prevTrackedYaw = null;
  denseFrames.length = 0; lastDenseAt = 0; lastDenseYaw = null; lastDensePitch = null; denseFullWarned = false;
  refreshSlotChips(); status('Captures and sweep frames cleared.');
});

$('tgl-orbit').addEventListener('change', e => {
  fullOrbit = e.target.checked;
  refreshSlotChips();
  status(fullOrbit
    ? 'Full orbit on — turn ALL the way around: back-of-head shots grab themselves (timed) once you pass profile, and a crown angle waits at full face-down.'
    : 'Full orbit off — front-hemisphere capture only.');
});
$('orbitBtn').addEventListener('click', () => {
  if (!camStream) { status('Start the camera first for live orbit shots — or import photos.', true); return; }
  const slot = grabOrbitFrame();
  status(slot ? `Captured ${SLOT_LABEL[slot]} (orbit shot — feeds hair/back coverage at build).` : 'That orbit shot was not sharper than the stored one.');
});
async function solveStill(canvas) {
  const solver = ensureSolver();
  for (let i = 0; i < 60 && solverBusy; i++) await new Promise(r => setTimeout(r, 20)); // let any live solve finish
  return new Promise(resolve => {
    let done = false;
    const to = setTimeout(() => { if (!done) { done = true; stillResolver = null; resolve(null); } }, 10000);
    stillResolver = lm => { if (!done) { done = true; clearTimeout(to); resolve(lm); } };
    solverBusy = true;
    solver.send({ image: canvas }).catch(() => { if (!done) { done = true; clearTimeout(to); stillResolver = null; solverBusy = false; resolve(null); } });
  });
}
async function loadPhotoCanvas(file) {
  let bmp = null;
  try { bmp = await createImageBitmap(file, { imageOrientation: 'from-image' }); }
  catch (e) { bmp = await createImageBitmap(file).catch(() => null); }
  if (!bmp) return null;
  const sc = Math.min(1, 1280 / Math.max(bmp.width, bmp.height));
  const W = Math.max(2, Math.round(bmp.width * sc)), H = Math.max(2, Math.round(bmp.height * sc));
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  c.getContext('2d').drawImage(bmp, 0, 0, W, H);
  if (bmp.close) bmp.close();
  return c;
}
async function importPhotos(files) {
  if (importBusy) return;
  const list = [...files].filter(f => f.type.startsWith('image/'));
  if (!list.length) { status('No image files in that selection.', true); return; }
  importBusy = true;
  status(`Importing ${list.length} photo(s) — face-tracking each one…`);
  let tracked = 0, failed = 0;
  const untracked = [];
  try {
    ensureSolver();
    for (const f of list) {
      const cv = await loadPhotoCanvas(f);
      if (!cv) { failed++; continue; }
      const lm = await solveStill(cv);
      if (lm) {
        const W = cv.width, H = cv.height;
        const yaw = yawRatio(lm), pitch = pitchRatio(lm, H / W);
        const slot = slotForRatio(yaw, pitch);
        const cap = capFromLM(cv, lm, W, H, yaw, pitch, slot);
        const prev = captures.get(slot);
        const close = slotCloseness(slot, yaw, pitch);
        const better = !prev
          || close < slotCloseness(slot, prev.yaw, prev.pitch) - 0.05
          || (close < 1.2 && cap.sharpness > (prev.sharpness || 0) * 1.15);
        if (better) captures.set(slot, cap);
        if (denseFrames.length < DENSE_CAP) denseFrames.push({ ...cap, slot: 'sweep' });
        tracked++;
      } else untracked.push(cv);
      if (list.length > 4) status(`Importing… ${tracked + untracked.length}/${list.length} photos processed.`);
    }
  } catch (e) {
    status('Import failed: ' + e.message, true);
  } finally { importBusy = false; }
  const seq = ['backRight', 'back', 'backLeft'];
  untracked.forEach((cv, i) => {
    const slot = seq[Math.min(i, 2)];
    const fr = { canvas: cv, W: cv.width, H: cv.height, sharpness: frameSharpness(cv) };
    const prev = orbitCaps.get(slot);
    if (!prev || fr.sharpness > (prev.sharpness || 0)) orbitCaps.set(slot, fr);
  });
  refreshSlotChips();
  status(`Import done: ${tracked} photo(s) with faces fused into the build, ${untracked.length} back/top frame(s) for hair coverage, ${failed} unreadable. Hit “Build head”.`);
}
$('importBtn').addEventListener('click', () => $('photoFiles').click());
$('photoFiles').addEventListener('change', e => {
  importPhotos(e.target.files);
  e.target.value = '';
});
document.addEventListener('dragover', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
document.addEventListener('drop', e => {
  if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) { e.preventDefault(); importPhotos(e.dataTransfer.files); }
});

/* ----- small numeric helpers ----- */
const percentile = (arr, q) => {
  const s = Float32Array.from(arr).sort();
  return s[Math.min(s.length - 1, Math.max(0, Math.floor((q / 100) * s.length)))];
};
function solve3(A, b) { // A: 3x3 (array of 9, row-major), b: 3
  let m = A.slice(), x = b.slice();
  for (let c = 0; c < 3; c++) {
    let piv = c;
    for (let r = c + 1; r < 3; r++) if (Math.abs(m[r * 3 + c]) > Math.abs(m[piv * 3 + c])) piv = r;
    if (Math.abs(m[piv * 3 + c]) < 1e-12) return null;
    if (piv !== c) {
      for (let k = 0; k < 3; k++) { const t = m[c * 3 + k]; m[c * 3 + k] = m[piv * 3 + k]; m[piv * 3 + k] = t; }
      const t = x[c]; x[c] = x[piv]; x[piv] = t;
    }
    for (let r = c + 1; r < 3; r++) {
      const f = m[r * 3 + c] / m[c * 3 + c];
      for (let k = c; k < 3; k++) m[r * 3 + k] -= f * m[c * 3 + k];
      x[r] -= f * x[c];
    }
  }
  const out = [0, 0, 0];
  for (let r = 2; r >= 0; r--) {
    let s = x[r];
    for (let k = r + 1; k < 3; k++) s -= m[r * 3 + k] * out[k];
    out[r] = s / m[r * 3 + r];
  }
  return out;
}
function affine2D(src, dst, mask) { // src,dst: Float32Array 478*3 (use xy); returns {M:[a,b,c,d], t:[tx,ty]}
  // normal equations for [x y 1] -> two outputs
  let AtA = new Array(9).fill(0), AtBx = [0, 0, 0], AtBy = [0, 0, 0];
  for (let i = 0; i < 478; i++) {
    if (mask && !mask[i]) continue;
    const x = src[i * 3], y = src[i * 3 + 1], one = 1;
    const row = [x, y, one];
    for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) AtA[r * 3 + c] += row[r] * row[c];
    AtBx[0] += x * dst[i * 3]; AtBx[1] += y * dst[i * 3]; AtBx[2] += dst[i * 3];
    AtBy[0] += x * dst[i * 3 + 1]; AtBy[1] += y * dst[i * 3 + 1]; AtBy[2] += dst[i * 3 + 1];
  }
  const sx = solve3(AtA, AtBx), sy = solve3(AtA, AtBy);
  if (!sx || !sy) return null;
  return { ax: sx[0], bx: sx[1], tx: sx[2], ay: sy[0], by: sy[1], ty: sy[2] };
}
function linFit(xs, ys, mask) { // y ~ a x + b
  let n = 0, sx = 0, sy = 0, sxx = 0, sxy = 0;
  for (let i = 0; i < xs.length; i++) {
    if (mask && !mask[i]) continue;
    n++; sx += xs[i]; sy += ys[i]; sxx += xs[i] * xs[i]; sxy += xs[i] * ys[i];
  }
  const den = n * sxx - sx * sx;
  if (Math.abs(den) < 1e-12 || n < 3) return [1, 0];
  const a = (n * sxy - sx * sy) / den;
  return [a, (sy - a * sx) / n];
}

/* ----- completion geometry (fused space: x right, y DOWN, z away from camera) ----- */
function ellipsoidGeo(cx, cy, cz, rx, ry, rz, seg = 24, rings = 16) {
  const verts = [], uvs = [], idx = [];
  for (let r = 0; r <= rings; r++) {
    const phi = -Math.PI / 2 + Math.PI * (r / rings); // -90..90 (y axis/down-space)
    for (let s = 0; s <= seg; s++) {
      const th = (s / seg) * Math.PI * 2;
      verts.push(cx + rx * Math.cos(phi) * Math.cos(th), cy + ry * Math.sin(phi), cz + rz * Math.cos(phi) * Math.sin(th));
      uvs.push(s / seg, r / rings);
    }
  }
  const W = seg + 1;
  for (let r = 0; r < rings; r++) for (let s = 0; s < seg; s++) {
    const a = r * W + s, b = a + 1, c = a + W, d = c + 1;
    idx.push(a, c, b, b, c, d);
  }
  return { verts, uvs, idx };
}
function cylinderGeo(cx, cz, r, yTop, yBot, seg = 20) { // fused space, y down: yTop < yBot
  const verts = [], uvs = [], idx = [];
  for (let s = 0; s <= seg; s++) {
    const th = (s / seg) * Math.PI * 2;
    verts.push(cx + r * Math.cos(th), yTop, cz + r * Math.sin(th)); uvs.push(s / seg, 0);
    verts.push(cx + r * Math.cos(th), yBot, cz + r * Math.sin(th)); uvs.push(s / seg, 1);
  }
  for (let s = 0; s < seg; s++) {
    const a = s * 2, b = a + 1, c = a + 2, d = a + 3;
    idx.push(a, b, c, b, d, c);
  }
  return { verts, uvs, idx };
}
function meshFromFused(geo, mat) {
  const pos = new Float32Array(geo.verts.length);
  for (let i = 0; i < geo.verts.length; i += 3) {
    pos[i] = geo.verts[i]; pos[i + 1] = -geo.verts[i + 1]; pos[i + 2] = -geo.verts[i + 2];
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  if (geo.uvs) g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(geo.uvs), 2));
  if (geo.idx) g.setIndex(geo.idx);
  g.computeVertexNormals();
  return new THREE.Mesh(g, mat);
}

/* ----- eye sockets: carve a bowl into the periocular surface and seat a
   real eyeball sphere in it (fused space: x right, y down, z away) ----- */
const EYE_DEFS = [
  { inner: 133, outer: 33, iris: 468, irisRing: [469, 470, 471, 472], lids: [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7] },
  { inner: 362, outer: 263, iris: 473, irisRing: [474, 475, 476, 477], lids: [362, 398, 384, 385, 386, 387, 388, 466, 263, 249, 390, 373, 374, 380, 381, 382] },
];
function carveEyeSockets(fused) {
  const P = i => [fused[i * 3], fused[i * 3 + 1], fused[i * 3 + 2]];
  const specs = [];
  for (const eye of EYE_DEFS) {
    const CI = P(eye.inner), CO = P(eye.outer), IC = P(eye.iris);
    const E = Math.hypot(CO[0] - CI[0], CO[1] - CI[1]) || 1e-6;
    const ex2 = [(CO[0] - CI[0]) / E, (CO[1] - CI[1]) / E];
    const ey2 = [-ex2[1], ex2[0]];
    const O = [(CI[0] + CO[0]) / 2, (CI[1] + CO[1]) / 2];
    const R = 0.35 * E; // eyeball radius ~0.35x eye width, seated deep so lids cover the dome
    let lidZ = 0; for (const li of eye.lids) lidZ += fused[li * 3 + 2]; lidZ /= eye.lids.length;
    const center = [IC[0], IC[1], lidZ - 0.03 * E + R]; // front pole ~flush with lid plane (was 0.10E proud: bulging marble)
    let irisR = 0;
    for (const ri of eye.irisRing) { const rp = P(ri); irisR += Math.hypot(rp[0] - IC[0], rp[1] - IC[1]); }
    irisR /= eye.irisRing.length;
    const irisFrac = Math.min(0.30, Math.max(0.16, irisR / (2 * R)));
    const DMAX = 0.10 * E;
    const OA = 0.47 * E, OB = 0.13 * E;       // lid-opening ellipse (hole cut uses this too)
    const Oc = [O[0], O[1] + 0.06 * E];        // opening shifted toward cheek (+y down): upper lid overlaps iris top
    const SA = 0.70 * E, SB = 0.42 * E;       // socket-hollow ellipse
    for (let i = 0; i < 478; i++) {
      const dx = fused[i * 3] - O[0], dy = fused[i * 3 + 1] - O[1];
      const u = dx * ex2[0] + dy * ex2[1], v = dx * ey2[0] + dy * ey2[1];
      const rhoS2 = (u / SA) ** 2 + (v / SB) ** 2;
      if (rhoS2 < 1) fused[i * 3 + 2] += DMAX * Math.sin(Math.PI * Math.sqrt(rhoS2));
      const rx = fused[i * 3] - center[0], ry = fused[i * 3 + 1] - center[1];
      const r2 = rx * rx + ry * ry;
      if (r2 < (0.98 * R) ** 2) {
        const sz = center[2] - Math.sqrt(Math.max(R * R - r2, 0));
        const dxo = fused[i * 3] - Oc[0], dyo = fused[i * 3 + 1] - Oc[1];
        const uo = dxo * ex2[0] + dyo * ex2[1], vo = dxo * ey2[0] + dyo * ey2[1];
        const rhoO2 = (uo / OA) ** 2 + (vo / OB) ** 2;
        if (rhoO2 < 0.92 * 0.92) fused[i * 3 + 2] = Math.max(fused[i * 3 + 2], sz + 0.08 * R); // inside opening: behind globe
        else fused[i * 3 + 2] = Math.min(fused[i * 3 + 2], sz - 0.02 * E); // lid skin: in front of globe
      }
    }
    // orthonormal eye frame: ex across the eye, ey up, front toward camera (-z)
    let ex3 = [CO[0] - CI[0], CO[1] - CI[1], CO[2] - CI[2]];
    const el = Math.hypot(ex3[0], ex3[1], ex3[2]) || 1;
    ex3 = ex3.map(x => x / el);
    const front = [0, 0, -1];
    let ey3 = [front[1] * ex3[2] - front[2] * ex3[1], front[2] * ex3[0] - front[0] * ex3[2], front[0] * ex3[1] - front[1] * ex3[0]];
    const yl = Math.hypot(ey3[0], ey3[1], ey3[2]) || 1;
    ey3 = ey3.map(x => x / yl);
    ex3 = [ey3[1] * front[2] - ey3[2] * front[1], ey3[2] * front[0] - ey3[0] * front[2], ey3[0] * front[1] - ey3[1] * front[0]];
    specs.push({ center, R, ex: ex3, ey: ey3, front, irisFrac });
  }
  return specs;
}
function cutEyeOpenings(fused, tris) {
  // drop triangles whose centroid lies inside a lid-opening ellipse: the
  // eyeball sphere shows through; annulus triangles near the lash line
  // survive as the lid flap overlapping the globe
  const P = i => [fused[i * 3], fused[i * 3 + 1]];
  const openings = EYE_DEFS.map(eye => {
    const CI = P(eye.inner), CO = P(eye.outer);
    const E = Math.hypot(CO[0] - CI[0], CO[1] - CI[1]) || 1e-6;
    const ex2 = [(CO[0] - CI[0]) / E, (CO[1] - CI[1]) / E];
    return { O: [(CI[0] + CO[0]) / 2, (CI[1] + CO[1]) / 2 + 0.06 * E], ex2, ey2: [-ex2[1], ex2[0]], OA: 0.47 * E, OB: 0.13 * E };
  });
  return tris.filter(t => {
    const c = [0, 1, 2].reduce((acc, k) => { const p = P(t[k]); return [acc[0] + p[0] / 3, acc[1] + p[1] / 3]; }, [0, 0]);
    for (const o of openings) {
      const dx = c[0] - o.O[0], dy = c[1] - o.O[1];
      const u = dx * o.ex2[0] + dy * o.ex2[1], v = dx * o.ey2[0] + dy * o.ey2[1];
      if ((u / o.OA) ** 2 + (v / o.OB) ** 2 < 0.90 * 0.90) return false; // <0.95: coarse base tris dilate the hole
    }
    return true;
  });
}
function eyeballGeo(spec) {
  // sphere cap around the front (-z) pole, rings phi 0..106deg; planar UVs
  // from the front so the painted iris disc lands correctly
  const { center, R, ex, ey, front } = spec;
  const rings = 14, segs = 22, phiMax = 1.85;
  const verts = [], uvs = [], idx = [];
  for (let r = 0; r <= rings; r++) {
    const phi = phiMax * r / rings;
    for (let s = 0; s <= segs; s++) {
      const th = s / segs * Math.PI * 2;
      const d = [Math.sin(phi) * Math.cos(th), Math.sin(phi) * Math.sin(th), Math.cos(phi)];
      verts.push(
        center[0] + R * (d[0] * ex[0] + d[1] * ey[0] + d[2] * front[0]),
        center[1] + R * (d[0] * ex[1] + d[1] * ey[1] + d[2] * front[1]),
        center[2] + R * (d[0] * ex[2] + d[1] * ey[2] + d[2] * front[2]));
      uvs.push(0.5 + d[0] * R / (2 * R), 0.5 + d[1] * R / (2 * R));
    }
  }
  const Wd = segs + 1;
  for (let r = 0; r < rings; r++) for (let s = 0; s < segs; s++) {
    const a = r * Wd + s, b = a + 1, c = a + Wd, d = c + 1;
    idx.push(a, c, b, b, c, d);
  }
  return { verts, uvs, idx };
}
function eyeballMesh(spec) {
  // like meshFromFused but with analytic radial normals (the pole vertex
  // would otherwise get a zero normal from computeVertexNormals)
  const g = eyeballGeo(spec);
  const pos = new Float32Array(g.verts.length), nor = new Float32Array(g.verts.length);
  for (let i = 0; i < g.verts.length; i += 3) {
    pos[i] = g.verts[i]; pos[i + 1] = -g.verts[i + 1]; pos[i + 2] = -g.verts[i + 2];
    nor[i] = (g.verts[i] - spec.center[0]) / spec.R;
    nor[i + 1] = -(g.verts[i + 1] - spec.center[1]) / spec.R;
    nor[i + 2] = -(g.verts[i + 2] - spec.center[2]) / spec.R;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(g.uvs), 2));
  geo.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
  geo.setIndex(g.idx);
  return new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ map: eyeballCanvasTexture(spec.irisFrac), roughness: 0.5 }));
}
function eyeballCanvasTexture(irisFrac) {
  const S = 256, c = document.createElement('canvas'); c.width = c.height = S;
  const g = c.getContext('2d');
  const grad = g.createRadialGradient(S / 2, S / 2, S * 0.1, S / 2, S / 2, S * 0.55);
  grad.addColorStop(0, '#ece1ca'); grad.addColorStop(0.8, '#e2d5b8'); grad.addColorStop(1, '#c9b995');
  g.fillStyle = grad; g.fillRect(0, 0, S, S);
  let seed = 12345;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  g.strokeStyle = 'rgba(180,90,80,0.18)'; g.lineWidth = 1;
  for (let i = 0; i < 26; i++) {
    const ang = rnd() * Math.PI * 2, r0 = S * (0.36 + rnd() * 0.10), len = S * (0.05 + rnd() * 0.08);
    const x = S / 2 + Math.cos(ang) * r0, y = S / 2 + Math.sin(ang) * r0;
    g.beginPath(); g.moveTo(x, y);
    g.lineTo(x + Math.cos(ang + (rnd() - 0.5)) * len, y + Math.sin(ang + (rnd() - 0.5)) * len); g.stroke();
  }
  // inner-corner pink tint (texture -x is the inner side for both eyes)
  const pg = g.createRadialGradient(S * 0.10, S / 2, 2, S * 0.10, S / 2, S * 0.16);
  pg.addColorStop(0, 'rgba(196,130,110,0.35)'); pg.addColorStop(1, 'rgba(196,130,110,0)');
  g.fillStyle = pg; g.fillRect(0, S * 0.3, S * 0.3, S * 0.4);
  const ir = irisFrac * S * 0.92;
  const ig = g.createRadialGradient(S / 2, S / 2, ir * 0.15, S / 2, S / 2, ir);
  ig.addColorStop(0, '#8f6636'); ig.addColorStop(0.55, '#6b471f'); ig.addColorStop(0.9, '#463014'); ig.addColorStop(1, '#33230f');
  g.fillStyle = ig;
  g.beginPath(); g.arc(S / 2, S / 2, ir, 0, Math.PI * 2); g.fill();
  for (let i = 0; i < 220; i++) {
    const ang = rnd() * Math.PI * 2, r1 = ir * (0.32 + rnd() * 0.1), r2v = ir * (0.75 + rnd() * 0.22);
    g.strokeStyle = rnd() > 0.5 ? 'rgba(196,158,102,0.28)' : 'rgba(40,26,12,0.30)';
    g.lineWidth = 1;
    g.beginPath();
    g.moveTo(S / 2 + Math.cos(ang) * r1, S / 2 + Math.sin(ang) * r1);
    g.lineTo(S / 2 + Math.cos(ang + (rnd() - 0.5) * 0.06) * r2v, S / 2 + Math.sin(ang + (rnd() - 0.5) * 0.06) * r2v);
    g.stroke();
  }
  g.strokeStyle = 'rgba(26,17,8,0.8)'; g.lineWidth = Math.max(2, ir * 0.045);
  g.beginPath(); g.arc(S / 2, S / 2, ir - g.lineWidth / 2, 0, Math.PI * 2); g.stroke();
  g.fillStyle = 'rgba(30,20,10,0.6)'; // soft pupil fringe
  g.beginPath(); g.arc(S / 2, S / 2, ir * 0.30, 0, Math.PI * 2); g.fill();
  g.fillStyle = '#0a0806';
  g.beginPath(); g.arc(S / 2, S / 2, ir * 0.26, 0, Math.PI * 2); g.fill();
  // no painted highlight: material specular provides it
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  return t;
}

/* ----- mesh densification: midpoint subdivision with sparse barycentric
   weights over the 478 landmarks (for UVs), interior smoothing, smooth normals ----- */
function densifyMesh(pos478, trisIn, levels) {
  let verts = [];
  for (let i = 0; i < 478; i++) verts.push({ p: [pos478[i * 3], pos478[i * 3 + 1], pos478[i * 3 + 2]], w: [[i, 1]] });
  let faces = trisIn.map((t, ti) => ({ idx: t.slice(), parent: ti }));
  // original edges shared by two triangles (interior edges get Loop-style
  // smoothing across the edge; boundary edges stay on the straight segment)
  const edgeCount = new Map();
  for (const t of trisIn) {
    for (const [a, b] of [[t[0], t[1]], [t[1], t[2]], [t[2], t[0]]]) {
      const k = a < b ? a + '_' + b : b + '_' + a;
      edgeCount.set(k, (edgeCount.get(k) || 0) + 1);
    }
  }
  const interiorEdges = new Set([...edgeCount.entries()].filter(([, c]) => c >= 2).map(([k]) => k));
  const wAdd = (wa, wb) => {
    const m = new Map();
    for (const [i, w] of wa) m.set(i, (m.get(i) || 0) + w * 0.5);
    for (const [i, w] of wb) m.set(i, (m.get(i) || 0) + w * 0.5);
    return [...m.entries()].filter(([, w]) => Math.abs(w) > 1e-9);
  };
  for (let lev = 0; lev < levels; lev++) {
    const edgeMap = new Map();
    const mid = (a, b) => {
      const k = a < b ? a + '_' + b : b + '_' + a;
      let m = edgeMap.get(k);
      if (m === undefined) {
        m = verts.length;
        edgeMap.set(k, m);
        verts.push({
          p: [(verts[a].p[0] + verts[b].p[0]) / 2, (verts[a].p[1] + verts[b].p[1]) / 2, (verts[a].p[2] + verts[b].p[2]) / 2],
          w: wAdd(verts[a].w, verts[b].w),
        });
      }
      return m;
    };
    const newFaces = [];
    for (const f of faces) {
      const [a, b, c] = f.idx;
      const ab = mid(a, b), bc = mid(b, c), ca = mid(c, a);
      newFaces.push(
        { idx: [a, ab, ca], parent: f.parent },
        { idx: [ab, b, bc], parent: f.parent },
        { idx: [ca, bc, c], parent: f.parent },
        { idx: [ab, bc, ca], parent: f.parent });
    }
    faces = newFaces;
    // smooth new vertices toward their neighbour mean (at level 1 this is
    // exactly the Loop subdivision rule for edge vertices): interior-edge
    // vertices (support 2 on a shared original edge) and interior vertices
    // (support >= 3) move; the 478 landmarks and boundary-edge vertices stay
    // put, so landmark positions and the silhouette are preserved exactly
    const adj = Array.from({ length: verts.length }, () => new Set());
    for (const f of faces) {
      const [a, b, c] = f.idx;
      adj[a].add(b); adj[a].add(c); adj[b].add(a); adj[b].add(c); adj[c].add(a); adj[c].add(b);
    }
    const smoothable = verts.map(v => {
      if (v.w.length >= 3) return true;
      if (v.w.length === 2) {
        const i = v.w[0][0], j = v.w[1][0];
        return interiorEdges.has(i < j ? i + '_' + j : j + '_' + i);
      }
      return false;
    });
    for (let it = 0; it < 2; it++) {
      const src = verts.map(v => v.p.slice());
      verts.forEach((v, i) => {
        if (!smoothable[i] || !adj[i].size) return;
        let mx = 0, my = 0, mz = 0;
        for (const j of adj[i]) { mx += src[j][0]; my += src[j][1]; mz += src[j][2]; }
        const n = adj[i].size;
        v.p = [src[i][0] + 0.5 * (mx / n - src[i][0]), src[i][1] + 0.5 * (my / n - src[i][1]), src[i][2] + 0.5 * (mz / n - src[i][2])];
      });
    }
  }
  const pos = new Float32Array(verts.length * 3), nor = new Float32Array(verts.length * 3);
  verts.forEach((v, i) => { pos[i * 3] = v.p[0]; pos[i * 3 + 1] = v.p[1]; pos[i * 3 + 2] = v.p[2]; });
  for (const f of faces) {
    const pa = verts[f.idx[0]].p, pb = verts[f.idx[1]].p, pc = verts[f.idx[2]].p;
    const u = [pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]], w = [pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]];
    const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
    for (const k of f.idx) { nor[k * 3] += n[0]; nor[k * 3 + 1] += n[1]; nor[k * 3 + 2] += n[2]; }
  }
  for (let i = 0; i < nor.length; i += 3) {
    const l = Math.hypot(nor[i], nor[i + 1], nor[i + 2]) || 1;
    nor[i] /= l; nor[i + 1] /= l; nor[i + 2] /= l;
  }
  return { pos, nor, faces, weights: verts.map(v => v.w) };
}

/* ----- the build ----- */
$('buildHead').addEventListener('click', () => {
  try { buildHead(); }
  catch (e) { console.error(e); status('Build failed: ' + e.message, true); }
});

function buildHead() {
  if (typeof d3 === 'undefined' || !d3.Delaunay) throw new Error('d3-delaunay failed to load (CDN).');
  // geometry fuses the slot captures PLUS every dense sweep frame (dozens of
  // observations per vertex along the whole turn); the texture atlas still
  // uses only the <=7 slot captures (one cell each)
  const texViews = [...captures.entries()].map(([slot, v]) => ({ slot, ...v }));
  const views = [...texViews, ...denseFrames.map(v => ({ slot: 'sweep', ...v }))];
  if (!views.length) throw new Error('No captures yet — enable Auto-capture or record a sweep and turn your head.');
  const yawViews = views.filter(v => v.slot !== 'faceUp' && v.slot !== 'faceDown' && v.slot !== 'crown');
  let ref = views.find(v => v.slot === 'front')
    || (yawViews.length ? yawViews.reduce((a, b) => Math.abs(b.yaw) < Math.abs(a.yaw) ? b : a) : null)
    || views.reduce((a, b) => Math.abs(b.yaw) < Math.abs(a.yaw) ? b : a);
  const N = 478;
  const refPts = ref.pts;
  const refFaceW = percentile(Array.from({ length: N }, (_, i) => refPts[i * 3]), 98) - percentile(Array.from({ length: N }, (_, i) => refPts[i * 3]), 2);

  // triangulation on reference 2D
  const xy = Array.from({ length: N }, (_, i) => [refPts[i * 3], refPts[i * 3 + 1]]);
  const del = d3.Delaunay.from(xy);
  let tris = [];
  const dt = del.triangles;
  for (let i = 0; i < dt.length; i += 3) tris.push([dt[i], dt[i + 1], dt[i + 2]]);
  const e2 = t => Math.max(
    Math.hypot(refPts[t[0] * 3] - refPts[t[1] * 3], refPts[t[0] * 3 + 1] - refPts[t[1] * 3 + 1]),
    Math.hypot(refPts[t[1] * 3] - refPts[t[2] * 3], refPts[t[1] * 3 + 1] - refPts[t[2] * 3 + 1]),
    Math.hypot(refPts[t[2] * 3] - refPts[t[0] * 3], refPts[t[2] * 3 + 1] - refPts[t[0] * 3 + 1]));
  const edgeThresh = percentile(tris.map(e2), 100) * 1.3;
  tris = tris.filter(t => e2(t) < edgeThresh);
  // orientation: nose triangle normal should point away from centroid (outward)
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const P3 = i => [refPts[i * 3], refPts[i * 3 + 1], refPts[i * 3 + 2]];
  let bestT = null, bestD = 1e18;
  for (const t of tris) {
    const c = [0, 1, 2].reduce((acc, k) => { const p = P3(t[k]); return [acc[0] + p[0] / 3, acc[1] + p[1] / 3, acc[2] + p[2] / 3]; }, [0, 0, 0]);
    const d = Math.hypot(c[0] - refPts[3], c[1] - refPts[4], c[2] - refPts[5]);
    if (d < bestD) { bestD = d; bestT = t; }
  }
  const cen = [0, 0, 0];
  for (let i = 0; i < N; i++) { cen[0] += refPts[i * 3] / N; cen[1] += refPts[i * 3 + 1] / N; cen[2] += refPts[i * 3 + 2] / N; }
  const tn = cross(sub(P3(bestT[1]), P3(bestT[0])), sub(P3(bestT[2]), P3(bestT[0])));
  const out = sub(P3(1), cen);
  if (tn[0] * out[0] + tn[1] * out[1] + tn[2] * out[2] < 0) tris = tris.map(t => [t[0], t[2], t[1]]);
  // orphan repair
  const used = new Set(); tris.forEach(t => t.forEach(v => used.add(v)));
  const allTris = tris.slice();
  for (let v = 0; v < N; v++) {
    if (used.has(v)) continue;
    const cands = allTris.filter(t => t.includes(v));
    if (cands.length) { const b = cands.reduce((x, y) => e2(x) < e2(y) ? x : y); tris.push(b); b.forEach(u => used.add(u)); }
  }
  // reference vertex normals
  const normals = new Float32Array(N * 3);
  for (const t of tris) {
    const n = cross(sub(P3(t[1]), P3(t[0])), sub(P3(t[2]), P3(t[0])));
    for (const k of t) { normals[k * 3] += n[0]; normals[k * 3 + 1] += n[1]; normals[k * 3 + 2] += n[2]; }
  }
  for (let i = 0; i < N * 3; i += 3) {
    const l = Math.hypot(normals[i], normals[i + 1], normals[i + 2]) || 1;
    // face outward = toward camera is -z in this frame; normalize as-is
    normals[i] /= l; normals[i + 1] /= l; normals[i + 2] /= l;
  }

  // fuse views
  const fused = new Float32Array(refPts.map(v => v * 0.6));
  const wsum = new Float32Array(N).fill(0.6);
  const refW = new Float32Array(N).fill(0.6);
  const viewWeights = new Map();
  const zlo = percentile(Array.from({ length: N }, (_, i) => refPts[i * 3 + 2]), 0.5);
  const zhi = percentile(Array.from({ length: N }, (_, i) => refPts[i * 3 + 2]), 99.5);
  for (const view of views) {
    if (view === ref) { viewWeights.set(view, refW); continue; }
    const src = view.pts;
    let mask = new Array(N).fill(true);
    let aligned = new Float32Array(src);
    let residuals = new Float32Array(N);
    for (let iter = 0; iter < 3; iter++) {
      const A = affine2D(src, refPts, mask);
      if (!A) break;
      const za = linFit(Array.from({ length: N }, (_, i) => src[i * 3 + 2]), Array.from({ length: N }, (_, i) => refPts[i * 3 + 2]), mask);
      aligned = new Float32Array(N * 3);
      for (let i = 0; i < N; i++) {
        aligned[i * 3] = A.ax * src[i * 3] + A.bx * src[i * 3 + 1] + A.tx;
        aligned[i * 3 + 1] = A.ay * src[i * 3] + A.by * src[i * 3 + 1] + A.ty;
        let z = za[0] * src[i * 3 + 2] + za[1];
        z = Math.min(zhi + 0.25 * refFaceW, Math.max(zlo - 0.25 * refFaceW, z));
        aligned[i * 3 + 2] = z;
        residuals[i] = Math.hypot(aligned[i * 3] - refPts[i * 3], aligned[i * 3 + 1] - refPts[i * 3 + 1], aligned[i * 3 + 2] - refPts[i * 3 + 2]);
      }
      const thr = percentile(residuals, 78);
      const nm = Array.from(residuals, r => r <= thr);
      if (nm.filter(Boolean).length < 60 || nm.every((v, i) => v === mask[i])) { mask = nm; break; }
      mask = nm;
    }
    const yawR = Math.max(-1.75, Math.min(1.75, view.yaw * 1.75));
    // pitch: face-down capture sees the head from above-front => camera sits at -y
    // relative to the face (y is down in fused space); deviation from the +0.25 baseline
    const pDev = Math.max(-0.65, Math.min(0.65, (((view.pitch ?? 0.25) - 0.25) * 1.2)));
    const toCam0 = [Math.sin(yawR), -pDev, -Math.cos(yawR)];
    const toLen = Math.hypot(toCam0[0], toCam0[1], toCam0[2]) || 1;
    const toCam = toCam0.map(x => x / toLen);
    const sigma = Math.max(percentile(residuals, 70), 1e-6);
    const w = new Float32Array(N);
    for (let i = 0; i < N; i++) {
      const fn = normals[i * 3] * toCam[0] + normals[i * 3 + 1] * toCam[1] + normals[i * 3 + 2] * toCam[2];
      const facing = Math.max(0, Math.min(1, fn));
      let wi = (Math.pow(facing, 1.5) + 0.05) * Math.exp(-(residuals[i] ** 2) / (2 * (2 * sigma) ** 2));
      const dRef = Math.hypot(aligned[i * 3] - refPts[i * 3], aligned[i * 3 + 1] - refPts[i * 3 + 1], aligned[i * 3 + 2] - refPts[i * 3 + 2]);
      if (dRef > 0.28 * refFaceW) wi = 0;
      w[i] = wi;
      fused[i * 3] += aligned[i * 3] * wi;
      fused[i * 3 + 1] += aligned[i * 3 + 1] * wi;
      fused[i * 3 + 2] += aligned[i * 3 + 2] * wi;
      wsum[i] += wi;
    }
    viewWeights.set(view, w);
  }
  for (let i = 0; i < N * 3; i++) fused[i] /= wsum[Math.floor(i / 3)];
  // centre at nose
  const nc = [fused[3], fused[4], fused[5]];
  for (let i = 0; i < N; i++) { fused[i * 3] -= nc[0]; fused[i * 3 + 1] -= nc[1]; fused[i * 3 + 2] -= nc[2]; }
  const fw = percentile(Array.from({ length: N }, (_, i) => fused[i * 3]), 98) - percentile(Array.from({ length: N }, (_, i) => fused[i * 3]), 2);

  // 2 Laplacian smoothing iterations
  const adj = Array.from({ length: N }, () => new Set());
  tris.forEach(t => { adj[t[0]].add(t[1]); adj[t[0]].add(t[2]); adj[t[1]].add(t[0]); adj[t[1]].add(t[2]); adj[t[2]].add(t[0]); adj[t[2]].add(t[1]); });
  for (let it = 0; it < 2; it++) {
    const src = Float32Array.from(fused);
    for (let i = 0; i < N; i++) {
      if (!adj[i].size) continue;
      let mx = 0, my = 0, mz = 0;
      for (const j of adj[i]) { mx += src[j * 3]; my += src[j * 3 + 1]; mz += src[j * 3 + 2]; }
      mx /= adj[i].size; my /= adj[i].size; mz /= adj[i].size;
      fused[i * 3] = src[i * 3] + 0.35 * (mx - src[i * 3]);
      fused[i * 3 + 1] = src[i * 3 + 1] + 0.35 * (my - src[i * 3 + 1]);
      fused[i * 3 + 2] = src[i * 3 + 2] + 0.35 * (mz - src[i * 3 + 2]);
    }
  }
  // boundary-ring xy from reference (silhouette fidelity)
  {
    const refC = new Float32Array(N * 3);
    for (let i = 0; i < N; i++) {
      refC[i * 3] = refPts[i * 3] - refPts[3];
      refC[i * 3 + 1] = refPts[i * 3 + 1] - refPts[4];
      refC[i * 3 + 2] = refPts[i * 3 + 2] - refPts[5];
    }
    const rx = Math.max((percentile(Array.from({ length: N }, (_, i) => fused[i * 3]), 98) - percentile(Array.from({ length: N }, (_, i) => fused[i * 3]), 2)) / 2, 1e-6);
    const ry = Math.max((percentile(Array.from({ length: N }, (_, i) => fused[i * 3 + 1]), 99) - percentile(Array.from({ length: N }, (_, i) => fused[i * 3 + 1]), 1)) / 2, 1e-6);
    for (let i = 0; i < N; i++) {
      const e = Math.hypot(fused[i * 3] / rx, fused[i * 3 + 1] / ry);
      const w = Math.pow(Math.min(1, Math.max(0, (e - 0.55) / 0.45)), 1.5) * 0.9;
      fused[i * 3] = (1 - w) * fused[i * 3] + w * refC[i * 3];
      fused[i * 3 + 1] = (1 - w) * fused[i * 3 + 1] + w * refC[i * 3 + 1];
    }
  }
  // depth shaping (mirrors the offline pipeline): tapered gain around the
  // eye plane + nose push + forehead/brow profile blend
  {
    const eyeZ = [33, 263, 468, 473].reduce((a, i) => a + fused[i * 3 + 2], 0) / 4;
    const eyeY = [33, 263, 468, 473].reduce((a, i) => a + fused[i * 3 + 1], 0) / 4;
    for (let i = 0; i < N; i++) {
      const tp = Math.min(1, Math.max(0, (fused[i * 3 + 1] - (eyeY - 0.38 * fw)) / (0.38 * fw)));
      const g = 1 + 0.28 * (0.25 + 0.75 * tp);
      fused[i * 3 + 2] = eyeZ + (fused[i * 3 + 2] - eyeZ) * g;
    }
    const nx = fused[3], ny = fused[4];
    for (let i = 0; i < N; i++) {
      const d = Math.hypot(fused[i * 3] - nx, fused[i * 3 + 1] - ny);
      fused[i * 3 + 2] -= Math.exp(-((d / (0.14 * fw)) ** 2)) * 0.050 * fw;
    }
    const topm = Array.from({ length: N }, (_, i) => fused[i * 3 + 1] < eyeY + 0.07 * fw);
    const topYs = Array.from({ length: N }, (_, i) => fused[i * 3 + 1]).filter((_, i) => topm[i]);
    if (topYs.length > 20) {
      const NB = 10, yb = Array.from({ length: NB + 1 }, (_, k) => percentile(topYs, k * 100 / NB));
      const meds = new Array(NB).fill(NaN);
      for (let b = 0; b < NB; b++) {
        const sel = [];
        for (let i = 0; i < N; i++) {
          if (topm[i] && Math.abs(fused[i * 3]) < 0.30 * fw && fused[i * 3 + 1] >= yb[b] && fused[i * 3 + 1] <= yb[b + 1]) sel.push(fused[i * 3 + 2]);
        }
        if (sel.length >= 3) meds[b] = percentile(sel, 50);
      }
      const okIdx = meds.map((v, i) => isNaN(v) ? -1 : i).filter(i => i >= 0);
      if (okIdx.length >= 2) {
        for (let b = 0; b < NB; b++) {
          if (isNaN(meds[b])) {
            let lo = null, hi = null;
            for (const k of okIdx) { if (k < b) lo = k; if (k > b && hi === null) hi = k; }
            meds[b] = lo === null ? meds[hi] : hi === null ? meds[lo] : meds[lo] + (meds[hi] - meds[lo]) * (b - lo) / (hi - lo);
          }
        }
        for (let b = NB - 2; b >= 0; b--) meds[b] = Math.max(meds[b], meds[b + 1]);
        const ms = meds.map((v, b) => b > 0 && b < NB - 1 ? 0.25 * meds[b - 1] + 0.5 * v + 0.25 * meds[b + 1] : v);
        for (let i = 0; i < N; i++) {
          if (!topm[i]) continue;
          let band = NB - 1;
          for (let b = 0; b < NB; b++) { if (fused[i * 3 + 1] <= yb[b + 1]) { band = b; break; } }
          const lat = Math.min(1, Math.max(0, 1 - (fused[i * 3] / (0.5 * fw)) ** 2));
          const w = 0.85 * lat;
          fused[i * 3 + 2] = (1 - w) * fused[i * 3 + 2] + w * ms[band];
        }
      }
    }
  }
  // eye sockets: carve the periocular bowl + collect eyeball specs
  const eyeSpecs = carveEyeSockets(fused);
  // front-spike filter
  const noseZ = fused[5];
  tris = tris.filter(t => t.every(k => fused[k * 3 + 2] > noseZ - 0.12 * fw));
  tris = cutEyeOpenings(fused, tris);

  // texture atlas (slot captures only; fall back to the most frontal frame)
  if (!texViews.length) texViews.push(views.reduce((a, b) => (Math.abs(b.yaw) + Math.abs((b.pitch ?? 0.25) - 0.25)) < (Math.abs(a.yaw) + Math.abs((a.pitch ?? 0.25) - 0.25)) ? b : a));
  const n = texViews.length;
  const cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
  const cell = 768, gut = 20, AW = cols * cell, AH = rows * cell;
  const atlas = document.createElement('canvas'); atlas.width = AW; atlas.height = AH;
  const actx = atlas.getContext('2d');
  actx.fillStyle = '#181818'; actx.fillRect(0, 0, AW, AH);
  const choice = new Int32Array(N), bestW = new Float32Array(N).fill(-1);
  texViews.forEach((view, vi) => {
    const w = viewWeights.get(view);
    for (let i = 0; i < N; i++) {
      const sc = w[i] * (view === ref ? 1.35 : 1.0);
      if (sc > bestW[i]) { bestW[i] = sc; choice[i] = vi; }
    }
    const cx0 = (vi % cols) * cell, cy0 = Math.floor(vi / cols) * cell;
    const S = cell + 2 * gut;
    // cover-fit draw
    const iw = view.canvas.width, ih = view.canvas.height;
    const scale = Math.max(S / iw, S / ih);
    const dw = iw * scale, dh = ih * scale;
    view._ox = cx0 - gut + (S - dw) / 2;
    view._oy = cy0 - gut + (S - dh) / 2;
    view._dw = dw; view._dh = dh;
    actx.save();
    actx.beginPath(); actx.rect(cx0, cy0, cell, cell); actx.clip();
    actx.drawImage(view.canvas, view._ox, view._oy, dw, dh);
    actx.restore();
  });
  // densify x16 (2 subdivision levels) and emit per-face duplicated vertices:
  // each subdivided face takes its parent triangle's texture view, corner UVs
  // come from the sparse barycentric weights over the 478 landmarks
  const dens = densifyMesh(fused, tris, 2);
  const posArr = new Float32Array(dens.faces.length * 9);
  const uvArr = new Float32Array(dens.faces.length * 6);
  const norArr = new Float32Array(dens.faces.length * 9);
  const uvOf = (view, k) => {
    const nx = view.pts[k * 3] / view.W, ny = view.pts[k * 3 + 1] / view.H;
    return [(view._ox + nx * view._dw) / AW, 1 - (view._oy + ny * view._dh) / AH];
  };
  dens.faces.forEach((f, fi) => {
    const parent = tris[f.parent];
    const votes = {};
    for (const k of parent) votes[choice[k]] = (votes[choice[k]] || 0) + bestW[k];
    const vi = parseInt(Object.keys(votes).reduce((a, b) => votes[a] >= votes[b] ? a : b));
    const view = texViews[vi];
    f.idx.forEach((sv, ci) => {
      const o = (fi * 3 + ci) * 3;
      posArr[o] = dens.pos[sv * 3]; posArr[o + 1] = -dens.pos[sv * 3 + 1]; posArr[o + 2] = -dens.pos[sv * 3 + 2];
      norArr[o] = dens.nor[sv * 3]; norArr[o + 1] = -dens.nor[sv * 3 + 1]; norArr[o + 2] = -dens.nor[sv * 3 + 2];
      let u = 0, v = 0;
      for (const [li, w] of dens.weights[sv]) { const [uu, vv] = uvOf(view, li); u += w * uu; v += w * vv; }
      const uo = (fi * 3 + ci) * 2;
      uvArr[uo] = u; uvArr[uo + 1] = v;
    });
  });
  const faceGeo = new THREE.BufferGeometry();
  faceGeo.setAttribute('position', new THREE.BufferAttribute(posArr, 3));
  faceGeo.setAttribute('uv', new THREE.BufferAttribute(uvArr, 2));
  faceGeo.setAttribute('normal', new THREE.BufferAttribute(norArr, 3));
  const atlasTex = new THREE.CanvasTexture(atlas);
  atlasTex.colorSpace = THREE.SRGBColorSpace; atlasTex.anisotropy = 4;
  // bumpMap from the same photo atlas: pore/wrinkle micro-detail as surface relief
  const faceMeshNew = new THREE.Mesh(faceGeo, patchTouch(new THREE.MeshStandardMaterial({ map: atlasTex, roughness: 0.68, bumpMap: atlasTex, bumpScale: 0.35 })));

  // completion geometry (same proportions as the offline pipeline)
  const xs = Array.from({ length: N }, (_, i) => fused[i * 3]);
  const ys = Array.from({ length: N }, (_, i) => fused[i * 3 + 1]);
  const zs = Array.from({ length: N }, (_, i) => fused[i * 3 + 2]);
  const topY = percentile(ys, 1), chinY = percentile(ys, 99);
  const xLo = percentile(xs, 1), xHi = percentile(xs, 99), zFront = percentile(zs, 2);
  const faceH = chinY - topY;
  const hairR = [(xHi - xLo) / 2 * 1.04, faceH * 0.54, fw * 0.36];
  const hairC = [(xLo + xHi) / 2, topY - fw * 0.14 + hairR[1], zFront + fw * 0.30 + hairR[2]];
  const hairMesh = meshFromFused(ellipsoidGeo(hairC[0], hairC[1], hairC[2], hairR[0], hairR[1], hairR[2], 24, 16),
    new THREE.MeshStandardMaterial({ map: hairCanvasTexture(), roughness: 0.92 }));
  const group = new THREE.Group();
  group.add(faceMeshNew, hairMesh);
  for (const lm of [234, 454]) {
    const cx = fused[lm * 3], cy = fused[lm * 3 + 1], cz = fused[lm * 3 + 2];
    const sgn = cx >= 0 ? 1 : -1;
    group.add(meshFromFused(ellipsoidGeo(cx + sgn * fw * 0.015, cy, cz, fw * 0.045, fw * 0.095, fw * 0.055, 16, 12), skinMat));
  }
  group.add(meshFromFused(cylinderGeo(fused[152 * 3], fused[152 * 3 + 2] + fw * 0.06, fw * 0.17, chinY - fw * 0.02, chinY + fw * 0.30, 20), skinMat));
  for (const spec of eyeSpecs) group.add(eyeballMesh(spec));

  // swap in
  if (headGroup) {
    shapeGroup.remove(headGroup);
    headGroup.traverse(o => { if (o.geometry) o.geometry.dispose(); });
  }
  headGroup = group;
  shapeGroup.add(group);
  fitHeight(group);
  updateHeadSphere(faceMeshNew);
  registerFaceMesh(faceMeshNew);
  applyParams();
  status(`Built a new head from ${texViews.length} angle(s) (${texViews.map(v => SLOT_LABEL[v.slot]).join(', ')}) + ${denseFrames.length} dense sweep frames, densified to ${dens.faces.length} triangles. Drag to inspect.`);
}
refreshSlotChips();
