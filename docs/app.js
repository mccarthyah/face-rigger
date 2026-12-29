'use strict';
/* Face Rigger — browser mirror preview.
   Mirrors scripts/main.gd (Godot 4.8): same parameter ids, defaults,
   presets and animation logic, rendered on a 2D canvas so the sliders
   can be tuned instantly in any browser. The Godot project is the
   canonical version; export it with tools/export_web.sh. */

const GROUP_ORDER = ["Head shape", "Features", "Hair & beard", "Skin", "Expression & pose", "Scene"];
const DEFS = [
  ["head_width", "Head width", 0.80, 1.20, 0.01, "Head shape"],
  ["head_height", "Head height", 0.85, 1.22, 0.01, "Head shape"],
  ["head_depth", "Head depth", 0.82, 1.18, 0.01, "Head shape"],
  ["jaw_taper", "Jaw taper", 0, 1, 0.01, "Head shape"],
  ["cheek_fullness", "Cheek fullness", 0, 1, 0.01, "Head shape"],
  ["forehead_height", "Forehead height", 0, 1, 0.01, "Head shape"],
  ["chin_protrusion", "Chin protrusion", 0, 1, 0.01, "Head shape"],
  ["neck_thickness", "Neck thickness", 0.6, 1.4, 0.01, "Head shape"],
  ["eye_size", "Eye size", 0.30, 1.30, 0.01, "Features"],
  ["eye_spacing", "Eye spacing", 0.30, 0.70, 0.01, "Features"],
  ["eye_opening", "Eyelid openness", 0, 1, 0.01, "Features"],
  ["brow_thickness", "Brow thickness", 0.10, 1.50, 0.01, "Features"],
  ["brow_height", "Brow height", 0, 1, 0.01, "Features"],
  ["glasses_height", "Glasses on head ↑", 0, 1, 0.01, "Features"],
  ["nose_size", "Nose size", 0.30, 1.40, 0.01, "Features"],
  ["nose_length", "Nose length", 0, 1, 0.01, "Features"],
  ["nose_width", "Nose width", 0, 1, 0.01, "Features"],
  ["ear_size", "Ear size", 0, 1.20, 0.01, "Features"],
  ["lip_fullness", "Lip fullness", 0, 1, 0.01, "Features"],
  ["beard_coverage", "Beard coverage", 0, 1, 0.01, "Hair & beard"],
  ["beard_grey", "Beard greyness", 0, 1, 0.01, "Hair & beard"],
  ["moustache_size", "Moustache size", 0, 1, 0.01, "Hair & beard"],
  ["hair_grey", "Hair greyness", 0, 1, 0.01, "Hair & beard"],
  ["hairline_recede", "Hairline recede", 0, 1, 0.01, "Hair & beard"],
  ["hair_thickness", "Hair thickness", 0, 1, 0.01, "Hair & beard"],
  ["skin_tone", "Skin tone", 0, 1, 0.01, "Skin"],
  ["skin_ruddiness", "Skin ruddiness", 0, 1, 0.01, "Skin"],
  ["smile", "Smile", 0, 1, 0.01, "Expression & pose"],
  ["mouth_open", "Mouth open", 0, 1, 0.01, "Expression & pose"],
  ["brow_raise", "Brow raise", 0, 1, 0.01, "Expression & pose"],
  ["brow_furrow", "Brow furrow", 0, 1, 0.01, "Expression & pose"],
  ["head_yaw", "Head yaw °", -60, 60, 0.5, "Expression & pose"],
  ["head_pitch", "Head pitch °", -35, 35, 0.5, "Expression & pose"],
  ["head_roll", "Head roll °", -25, 25, 0.5, "Expression & pose"],
  ["light_angle", "Key light angle °", -90, 90, 1, "Scene"],
  ["camera_distance", "Camera distance", 3.0, 7.0, 0.05, "Scene"],
];
const DEFAULTS = {
  head_width: 1.03, head_height: 1.00, head_depth: 0.98,
  jaw_taper: 0.45, cheek_fullness: 0.72, forehead_height: 0.58,
  chin_protrusion: 0.42, neck_thickness: 1.00,
  eye_size: 0.78, eye_spacing: 0.50, eye_opening: 0.85,
  brow_thickness: 0.85, brow_height: 0.45, glasses_height: 0.55,
  nose_size: 0.78, nose_length: 0.62, nose_width: 0.55,
  ear_size: 0.55, lip_fullness: 0.48,
  beard_coverage: 0.82, beard_grey: 0.88, moustache_size: 0.68,
  hair_grey: 0.42, hairline_recede: 0.38, hair_thickness: 0.72,
  skin_tone: 0.42, skin_ruddiness: 0.62,
  smile: 0.38, mouth_open: 0.06, brow_raise: 0.18, brow_furrow: 0.12,
  head_yaw: -6, head_pitch: 3, head_roll: 0,
  light_angle: 35, camera_distance: 4.3,
};
const CAP_STYLES = [
  { name: "Batman black/yellow", base: "#17171c", band: "#0d0d10", mode: "bats" },
  { name: "Batman comic", base: "#c8bfa5", band: "#141418", mode: "comic" },
  { name: "Spider-Man", base: "#166d8a", band: "#24507e", mode: "spider" },
  { name: "Pirate", base: "#9dbccd", band: "#8aa9bd", mode: "pirate" },
  { name: "Ghibli", base: "#93b6d9", band: "#7fa3c4", mode: "ghibli" },
];

let params = { ...DEFAULTS };
let toggles = { idle: true, talk: false, follow: false, cap: false, glasses: true, reference: false };
let capStyle = 0;
let camYawOff = 0, camPitchOff = 0, dragging = false, lastPX = 0, lastPY = 0;
let look = { x: 0, y: 0, sx: 0, sy: 0 };
let blink = { timer: 2.6, t: 1, on: false, amt: 0 };
let simTime = 0;

// ---------------------------------------------------------------- helpers
const $ = (id) => document.getElementById(id);
const p = (id) => params[id] ?? 0;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const lerp = (a, b, t) => a + (b - a) * t;
const d2r = (d) => (d * Math.PI) / 180;
const smoothstep = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const hw = () => p("head_width") * 0.92;
const hh = () => p("head_height") * 1.05;
function mulberry(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function lerpC(c1, c2, t) { return [lerp(c1[0], c2[0], t), lerp(c1[1], c2[1], t), lerp(c1[2], c2[2], t)]; }
function css(c, a = 1) { return `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`; }
function shade(c, f) { return [clamp(c[0] * f, 0, 255), clamp(c[1] * f, 0, 255), clamp(c[2] * f, 0, 255)]; }
function skinRGB() {
  let c = lerpC([253, 209, 176], [189, 133, 97], p("skin_tone"));
  c = lerpC(c, [237, 143, 117], p("skin_ruddiness") * 0.16);
  return c;
}
function fmt(v, step) { return step >= 1 ? String(Math.round(v)) : v.toFixed(2); }
function pointInPoly(pt, poly) {
  const [x, y] = pt;
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

// ---------------------------------------------------------------- UI
const sliderEls = {};
function buildSliders() {
  const host = $("sliders");
  host.innerHTML = "";
  for (const group of GROUP_ORDER) {
    const h = document.createElement("div");
    h.className = "group";
    h.textContent = group;
    host.appendChild(h);
    for (const [id, label, min, max, step] of DEFS.filter((d) => d[5] === group)) {
      const row = document.createElement("div");
      row.className = "slider-row";
      const lab = document.createElement("label");
      lab.textContent = label;
      lab.htmlFor = "s-" + id;
      const input = document.createElement("input");
      input.type = "range";
      input.id = "s-" + id;
      input.min = min; input.max = max; input.step = step; input.value = p(id);
      const out = document.createElement("output");
      out.textContent = fmt(p(id), step);
      input.addEventListener("input", () => {
        params[id] = parseFloat(input.value);
        out.textContent = fmt(params[id], step);
      });
      row.append(lab, input, out);
      host.appendChild(row);
      sliderEls[id] = { input, out, step };
    }
  }
}
function syncUI() {
  for (const [id, s] of Object.entries(sliderEls)) {
    s.input.value = p(id);
    s.out.textContent = fmt(p(id), s.step);
  }
  for (const [id, el] of Object.entries(toggleEls)) el.checked = !!toggles[id];
  $("capStyle").value = String(capStyle);
  $("refWrap").hidden = !toggles.reference;
}
function setParam(id, v) {
  params[id] = clamp(v, sliderEls[id] ? parseFloat(sliderEls[id].input.min) : v, sliderEls[id] ? parseFloat(sliderEls[id].input.max) : v);
  const s = sliderEls[id];
  if (s) { s.input.value = params[id]; s.out.textContent = fmt(params[id], s.step); }
}
function setStatus(msg) { $("status").textContent = msg; }

const toggleEls = {};
function bindUI() {
  buildSliders();
  for (const id of Object.keys(toggles)) {
    const el = $("tgl-" + id);
    toggleEls[id] = el;
    el.addEventListener("change", () => {
      toggles[id] = el.checked;
      if (id === "reference") $("refWrap").hidden = !el.checked;
    });
  }
  $("capStyle").addEventListener("change", (e) => { capStyle = parseInt(e.target.value, 10); });
  $("applyPreset").addEventListener("click", applyPreset);
  $("reset").addEventListener("click", resetLikeness);
  $("save").addEventListener("click", savePreset);
  $("load").addEventListener("click", loadPreset);
}

function applyOverrides(o) { for (const [k, v] of Object.entries(o)) params[k] = v; syncUI(); }
function applyPreset() {
  const idx = parseInt($("preset").value, 10);
  if (idx === 0) { resetLikeness(); setStatus("Reference likeness applied (from your portraits)."); }
  else if (idx === 1) { applyOverrides({ beard_coverage: 0, moustache_size: 0, hair_grey: 0.15, beard_grey: 0.30, forehead_height: 0.40, cheek_fullness: 0.50, skin_ruddiness: 0.28, jaw_taper: 0.38, hairline_recede: 0.18, smile: 0.30, brow_thickness: 0.65 }); setStatus("Clean-shaven younger look applied."); }
  else if (idx === 2) { applyOverrides({ beard_coverage: 1, beard_grey: 1, moustache_size: 1, hair_grey: 0.72, cheek_fullness: 0.78, skin_ruddiness: 0.62 }); setStatus("Full grey beard applied."); }
  else if (idx === 3) { toggles.cap = true; toggles.glasses = true; capStyle = 0; syncUI(); setStatus("Batman black/yellow cap + glasses up (as in your photos)."); }
  else if (idx === 4) { toggles.cap = true; toggles.glasses = true; capStyle = 2; syncUI(); setStatus("Spider-Man cap applied."); }
  else if (idx === 5) { toggles.talk = true; toggles.idle = true; applyOverrides({ mouth_open: 0.22, smile: 0.22 }); setStatus("Talking head on — watch the jaw, lips and beard move."); }
}
function resetLikeness() {
  params = { ...DEFAULTS };
  toggles = { idle: true, talk: false, follow: false, cap: false, glasses: true, reference: false };
  capStyle = 0;
  syncUI();
  setStatus("Reset to reference likeness.");
}
function savePreset() {
  try {
    localStorage.setItem("face-rig-preset-v1", JSON.stringify({ params, toggles, capStyle }));
    setStatus("Saved slider preset in this browser.");
  } catch (e) { setStatus("Save unavailable in this browser context."); }
}
function loadPreset() {
  try {
    const raw = localStorage.getItem("face-rig-preset-v1");
    if (!raw) { setStatus("No saved preset yet — move some sliders, then Save."); return; }
    const d = JSON.parse(raw);
    if (d.params) for (const k of Object.keys(DEFAULTS)) if (k in d.params) params[k] = d.params[k];
    if (d.toggles) Object.assign(toggles, d.toggles);
    if (typeof d.capStyle === "number") capStyle = d.capStyle;
    syncUI();
    setStatus("Loaded saved slider preset.");
  } catch (e) { setStatus("Could not load the saved preset."); }
}

// ---------------------------------------------------------------- canvas
const cv = $("view");
const ctx = cv.getContext("2d");
const CX = 360, CY = 330;
let K = 168;

function deform(ux, uy) {
  let gx = ux * hw();
  let gy = uy * hh();
  const jawT = smoothstep(0.05, 0.85, -uy);
  gx *= 1 - p("jaw_taper") * 0.30 * jawT;
  const chinT = smoothstep(0.55, 1.0, -uy);
  gx *= 1 - chinT * 0.18;
  const cheekBand = Math.exp(-Math.pow((uy + 0.22) / 0.30, 2));
  gx += Math.sign(ux || 1) * cheekBand * p("cheek_fullness") * 0.10 * Math.abs(ux);
  const foreT = smoothstep(0.25, 0.95, uy);
  gy += foreT * p("forehead_height") * 0.10;
  const neckT = smoothstep(0.88, 1.0, -uy);
  gx *= 1 - neckT * 0.45;
  gy += neckT * 0.06;
  return [gx, gy];
}
const X = (gx) => CX + gx * K;
const Y = (gy) => CY - gy * K;

function headOutline() {
  // perimeter points in godot units, starting at the top, right side down
  const pts = [];
  const N = 44;
  for (let i = 0; i <= N; i++) {
    const t = (i / N) * Math.PI;
    pts.push(deform(Math.sin(t), Math.cos(t)));
  }
  for (let i = 1; i < N; i++) {
    const t = (i / N) * Math.PI;
    pts.push(deform(-Math.sin(t), Math.cos(t)));
  }
  return pts;
}
function pathFromGodot(pts) {
  ctx.beginPath();
  pts.forEach(([gx, gy], i) => { const x = X(gx), y = Y(gy); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
  ctx.closePath();
}
function topOfHead(gx) {
  const ux = clamp(gx / hw(), -0.99, 0.99);
  const uy = Math.sqrt(Math.max(0, 1 - ux * ux));
  return deform(ux, uy)[1];
}

function drawStrands(poly, count, sampler, seed) {
  const rng = mulberry(seed);
  ctx.lineCap = "round";
  for (let i = 0; i < count; i++) {
    const [gx, gy] = sampler(rng);
    const x = X(gx), y = Y(gy);
    if (!pointInPoly([x, y], poly)) continue;
    const s = sampler.draw(rng, gx, gy);
    if (!s) continue;
    ctx.strokeStyle = s.color;
    ctx.lineWidth = s.width;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + s.dx, y + s.dy);
    ctx.stroke();
  }
}

function drawHairOrCap(outlineGodot) {
  const recede = p("hairline_recede");
  const frontY = 0.60 - recede * 0.25;
  const isCap = toggles.cap;
  // build the hair/cap region polygon (godot units)
  const polyG = [];
  const steps = 24;
  for (let i = 0; i <= steps; i++) {
    const gx = -hw() * 0.98 + (i / steps) * hw() * 1.96;
    let gy = topOfHead(gx);
    if (isCap) gy += 0.07;
    polyG.push([gx * (isCap ? 1.05 : 1.01), gy]);
  }
  for (let i = steps; i >= 0; i--) {
    const gx = -hw() * 0.98 + (i / steps) * hw() * 1.96;
    const u = clamp(gx / hw(), -1, 1);
    let gy = isCap ? 0.50 - 0.06 * u * u : frontY - 0.30 * u * u;
    if (isCap) gy += 0.02;
    polyG.push([gx * (isCap ? 1.05 : 1.01), gy]);
  }
  const poly = polyG.map(([gx, gy]) => [X(gx), Y(gy)]);
  pathFromGodot(polyG);

  if (!isCap) {
    ctx.fillStyle = css(lerpC([86, 66, 50], [150, 150, 146], p("hair_grey")));
    ctx.fill();
    const dark = [74, 56, 42], light = [222, 222, 216];
    const thick = 0.6 + p("hair_thickness") * 0.9;
    const sampler = Object.assign((rng) => [-1.05 + rng() * 2.1, 0.15 + rng() * 1.05], {
      draw: (rng, gx, gy) => {
        const len = (9 + rng() * 10) * thick;
        const t = clamp(rng() * 0.75 + (p("hair_grey") - 0.4) * 0.55 + rng() * 0.2, 0, 1);
        return { dx: gx * len * 0.42 + (rng() - 0.5) * 3, dy: -len, width: 2.0, color: css(lerpC(dark, light, t), 0.9) };
      },
    });
    drawStrands(poly, 850, sampler, 4101);
    // sideburns
    ctx.strokeStyle = css(lerpC([80, 62, 47], [205, 205, 200], p("hair_grey") * 0.8 + 0.1));
    ctx.lineWidth = 7 * thick;
    for (const s of [-1, 1]) {
      ctx.beginPath();
      ctx.moveTo(X(s * hw() * 0.88), Y(0.30 * hh()));
      ctx.lineTo(X(s * hw() * 0.90), Y(0.10 * hh()));
      ctx.stroke();
    }
    return;
  }

  // surgical cap
  const style = CAP_STYLES[capStyle];
  ctx.fillStyle = style.base;
  ctx.fill();
  ctx.save();
  pathFromGodot(polyG);
  ctx.clip();
  const rng = mulberry(77000 + capStyle * 131);
  if (style.mode === "comic") {
    const pal = ["#d8cdae", "#334da8", "#c2342b", "#f2c53d", "#26262c", "#e6e2d8"];
    for (let i = 0; i < 90; i++) {
      ctx.fillStyle = pal[(rng() * pal.length) | 0];
      ctx.fillRect(rng() * 720, CY - 260 + rng() * 300, 14 + rng() * 30, 10 + rng() * 22);
    }
  } else if (style.mode === "bats") {
    for (let i = 0; i < 46; i++) {
      ctx.fillStyle = rng() < 0.55 ? "#f7c948" : "#d8d8d2";
      ctx.beginPath();
      ctx.ellipse(rng() * 720, CY - 250 + rng() * 280, 5 + rng() * 8, 3 + rng() * 4, rng() * 3, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (style.mode === "spider") {
    for (let i = 0; i < 60; i++) {
      ctx.fillStyle = rng() < 0.6 ? "#c22424" : "#f2c53d";
      ctx.globalAlpha = 0.75;
      ctx.beginPath();
      ctx.ellipse(rng() * 720, CY - 250 + rng() * 280, 4 + rng() * 9, 3 + rng() * 6, rng() * 3, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  } else {
    for (let i = 0; i < 70; i++) {
      ctx.fillStyle = style.mode === "pirate" ? "#2a3d5c" : "#2e3440";
      ctx.beginPath();
      ctx.arc(rng() * 720, CY - 250 + rng() * 280, 2.5 + rng() * 4, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.restore();
  // cap band along the bottom edge
  ctx.beginPath();
  const bandY = (u) => 0.50 - 0.06 * u * u + 0.02;
  for (let i = 0; i <= steps; i++) {
    const gx = -hw() * 1.03 + (i / steps) * hw() * 2.06;
    const u = clamp(gx / hw(), -1, 1);
    const x = X(gx), y = Y(bandY(u));
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  }
  ctx.strokeStyle = style.band;
  ctx.lineWidth = 26;
  ctx.lineCap = "round";
  ctx.stroke();
}

function drawBeard(outlineGodot, mouthY) {
  const cov = p("beard_coverage");
  if (cov <= 0.02) return null;
  const thresh = (-0.24 - cov * 0.16) * hh();
  const outer = outlineGodot.filter(([, gy]) => gy < thresh);
  if (outer.length < 3) return null;
  const covS = 0.55 + cov * 0.45;
  const inner = [
    [-0.34 * covS, mouthY - 0.13 * hh()],
    [-0.17 * covS, mouthY - 0.16 * hh() - cov * 0.02],
    [0, mouthY - 0.17 * hh() - cov * 0.04],
    [0.17 * covS, mouthY - 0.16 * hh() - cov * 0.02],
    [0.34 * covS, mouthY - 0.13 * hh()],
  ];
  const polyG = [...outer, ...inner];
  const poly = polyG.map(([gx, gy]) => [X(gx), Y(gy)]);
  pathFromGodot(polyG);
  ctx.fillStyle = css(lerpC([96, 78, 62], [168, 168, 162], p("beard_grey") * 0.75));
  ctx.fill();
  const dark = [82, 66, 52], light = [232, 232, 226];
  const sampler = Object.assign((rng) => [-0.95 + rng() * 1.9, -1.05 + rng() * 0.75], {
    draw: (rng) => {
      const len = 6 + rng() * 9;
      const t = clamp(rng() * 0.7 + (p("beard_grey") - 0.35) * 0.6 + rng() * 0.25, 0, 1);
      return { dx: (rng() - 0.5) * 3, dy: len, width: 2.0, color: css(lerpC(dark, light, t), 0.92) };
    },
  });
  ctx.save();
  pathFromGodot(polyG);
  ctx.clip();
  drawStrands(poly, 800, sampler, 9202);
  ctx.restore();
  return polyG;
}

function drawGlasses() {
  const ex = p("eye_spacing") * 0.62 * hw();
  const gy = 0.52 * hh() + p("glasses_height") * 0.34;
  const cxL = X(-ex), cxR = X(ex), cy = Y(gy);
  const rx = 0.150 * K, ry = 0.132 * K;
  ctx.strokeStyle = "#141416";
  ctx.fillStyle = "rgba(255,255,255,0.07)";
  ctx.lineWidth = 5;
  for (const [ccx, tilt] of [[cxL, 0.10], [cxR, -0.10]]) {
    ctx.beginPath();
    ctx.ellipse(ccx, cy, rx, ry, tilt, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }
  ctx.beginPath();
  ctx.moveTo(cxL + rx * 0.85, cy - ry * 0.35);
  ctx.lineTo(cxR - rx * 0.85, cy - ry * 0.35);
  ctx.stroke();
  // temples sweeping up-back over the hair/cap
  for (const s of [-1, 1]) {
    ctx.beginPath();
    ctx.moveTo(X(s * ex) + s * rx * 0.95, cy - ry * 0.4);
    ctx.lineTo(X(s * ex) + s * rx * 1.25, cy - ry * 1.5);
    ctx.stroke();
  }
}

function frame(dt) {
  simTime += dt;
  const t = simTime;
  K = 168 * (4.3 / Math.max(p("camera_distance"), 0.1));

  // blink
  blink.timer -= dt;
  if (blink.timer <= 0 && !blink.on) { blink.on = true; blink.t = 0; blink.timer = 2.2 + Math.random() * 2.8; }
  if (blink.on) {
    blink.t += dt / 0.22;
    if (blink.t >= 1) { blink.on = false; blink.amt = 0; }
    else blink.amt = Math.sin(blink.t * Math.PI);
  }
  look.sx = lerp(look.sx, look.x, clamp(dt * 7, 0, 1));
  look.sy = lerp(look.sy, look.y, clamp(dt * 7, 0, 1));

  let effMouth = p("mouth_open");
  let effSmile = p("smile");
  if (toggles.talk) {
    const wave = 0.42 + 0.30 * Math.sin(t * 10.5) + 0.22 * Math.sin(t * 23.7 + 1.3) + 0.12 * Math.sin(t * 4.1);
    effMouth = clamp(wave, 0.02, 1);
    effSmile = clamp(p("smile") * 0.6, 0, 1);
  }

  // ---- background
  const bg = ctx.createLinearGradient(0, 0, 0, 720);
  bg.addColorStop(0, "#182130");
  bg.addColorStop(1, "#0c1017");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 720, 720);

  const skin = skinRGB();
  const bob = toggles.idle ? Math.sin(t * 1.35) * 3 : 0;

  // floor shadow
  ctx.fillStyle = "rgba(0,0,0,0.35)";
  ctx.beginPath();
  ctx.ellipse(CX, 700, 210, 26, 0, 0, Math.PI * 2);
  ctx.fill();

  // neck (behind torso + head)
  ctx.fillStyle = css(shade(skin, 0.88));
  ctx.beginPath();
  ctx.roundRect(CX - 44 * p("neck_thickness"), CY + 130, 88 * p("neck_thickness"), 150, 26);
  ctx.fill();

  // torso: sage-teal scrubs + white undershirt + silver chain (from the photos)
  const torsoY = 600 + bob * 0.4;
  ctx.fillStyle = "#628787";
  ctx.beginPath();
  ctx.moveTo(CX - 245, 720);
  ctx.lineTo(CX - 218, torsoY + 18);
  ctx.quadraticCurveTo(CX - 150, torsoY - 34, CX - 58, torsoY - 22);
  ctx.lineTo(CX + 58, torsoY - 22);
  ctx.quadraticCurveTo(CX + 150, torsoY - 34, CX + 218, torsoY + 18);
  ctx.lineTo(CX + 245, 720);
  ctx.closePath();
  ctx.fill();
  ctx.fillStyle = "#e9eae6";
  ctx.beginPath();
  ctx.moveTo(CX - 36, torsoY - 20);
  ctx.lineTo(CX + 36, torsoY - 20);
  ctx.lineTo(CX, torsoY + 58);
  ctx.closePath();
  ctx.fill();
  ctx.strokeStyle = "rgba(210,212,215,0.95)";
  ctx.lineWidth = 3;
  ctx.setLineDash([6, 3]);
  ctx.beginPath();
  ctx.arc(CX, torsoY - 30, 52, 0.35, Math.PI - 0.35);
  ctx.stroke();
  ctx.setLineDash([]);

  // ---- head (transform: roll + yaw squash + pitch squash + bob)
  let yaw = d2r(p("head_yaw")) + camYawOff;
  let pitch = d2r(p("head_pitch")) + camPitchOff;
  let roll = d2r(p("head_roll"));
  if (toggles.idle) {
    yaw += Math.sin(t * 0.45) * 0.045 + Math.sin(t * 0.23 + 1.7) * 0.03;
    pitch += Math.sin(t * 0.8 + 0.6) * 0.022;
    roll += Math.sin(t * 0.55 + 2.1) * 0.018;
  }
  if (toggles.follow) { yaw += look.sx * 0.16; pitch -= look.sy * 0.10; }
  if (toggles.talk) pitch += Math.sin(t * 10.5) * 0.012;
  const squashX = clamp(Math.cos(yaw), 0.42, 1);
  const squashY = 1 - Math.abs(Math.sin(pitch)) * 0.16;

  ctx.save();
  ctx.translate(CX, CY + bob);
  ctx.rotate(roll);
  ctx.scale(squashX, squashY);
  ctx.translate(-CX, -CY);

  const outline = headOutline();
  const ex = p("eye_spacing") * 0.62 * hw();
  const eyeY = 0.10 * hh();

  // ears peek out from behind the head outline
  const earS = 0.55 + p("ear_size") * 0.75;
  ctx.fillStyle = css(shade(skin, 0.92));
  for (const s of [-1, 1]) {
    ctx.beginPath();
    ctx.ellipse(X(s * hw() * 0.985), Y(eyeY - 0.10 * hh()), 0.075 * earS * K, 0.155 * earS * K, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  // head skin with light from the light-angle slider
  const la = d2r(p("light_angle"));
  const lg = ctx.createLinearGradient(CX + Math.sin(la) * 170, CY - 150, CX - Math.sin(la) * 150, CY + 190);
  lg.addColorStop(0, css(shade(skin, 1.07)));
  lg.addColorStop(0.55, css(skin));
  lg.addColorStop(1, css(shade(skin, 0.86)));
  pathFromGodot(outline);
  ctx.fillStyle = lg;
  ctx.fill();

  // ruddy cheeks
  if (p("skin_ruddiness") > 0.02) {
    ctx.save();
    pathFromGodot(outline);
    ctx.clip();
    for (const s of [-1, 1]) {
      const bx = X(s * hw() * 0.50), by = Y(-0.20 * hh());
      const br = 52 * (0.6 + p("cheek_fullness") * 0.55);
      const rg = ctx.createRadialGradient(bx, by, 4, bx, by, br);
      rg.addColorStop(0, `rgba(224,110,92,${(p("skin_ruddiness") * 0.34).toFixed(3)})`);
      rg.addColorStop(1, "rgba(224,110,92,0)");
      ctx.fillStyle = rg;
      ctx.beginPath();
      ctx.arc(bx, by, br, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  const mouthY = -0.45 * hh();
  drawHairOrCap(outline);
  drawBeard(outline, mouthY);

  // brows
  const browY = eyeY + 0.135 * hh() + p("brow_height") * 0.075 + p("brow_raise") * 0.05 + blink.amt * 0.012;
  const browLen = 0.235 * (0.80 + p("brow_thickness") * 0.30);
  const browColor = css(lerpC([102, 84, 66], [176, 174, 168], p("hair_grey") * 0.55));
  ctx.strokeStyle = browColor;
  ctx.lineCap = "round";
  ctx.lineWidth = (0.030 + p("brow_thickness") * 0.040) * K;
  for (const s of [-1, 1]) {
    const slope = p("brow_furrow") * 0.34 - p("brow_raise") * 0.10;
    const dir = [s, slope];
    const dl = Math.hypot(dir[0], dir[1]);
    dir[0] /= dl; dir[1] /= dl;
    const cgx = s * ex + dir[0] * browLen * 0.22;
    const cgy = browY;
    const x1 = X(cgx - dir[0] * browLen * 0.5), y1 = Y(cgy - dir[1] * browLen * 0.5);
    const x2 = X(cgx + dir[0] * browLen * 0.5), y2 = Y(cgy + dir[1] * browLen * 0.5);
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.quadraticCurveTo((x1 + x2) / 2, (y1 + y2) / 2 - 4, x2, y2);
    ctx.stroke();
  }

  // eyes
  const openF = clamp(p("eye_opening") * (1 - blink.amt) * (1 - effSmile * 0.16), 0.04, 1.15);
  for (const s of [-1, 1]) {
    const ecx = X(s * ex), ecy = Y(eyeY);
    const ew = 0.1025 * p("eye_size") * K;
    const eh = ew * 0.82 * openF;
    ctx.fillStyle = "#f5f3ee";
    ctx.beginPath();
    ctx.ellipse(ecx, ecy, ew, Math.max(eh, 1.5), 0, 0, Math.PI * 2);
    ctx.fill();
    if (eh > 3) {
      const ix = ecx + look.sx * ew * 0.30, iy = ecy - look.sy * eh * 0.30;
      const ir = ew * 0.47;
      ctx.fillStyle = "#4d6b63";
      ctx.beginPath(); ctx.arc(ix, iy, ir, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#17181a";
      ctx.beginPath(); ctx.arc(ix, iy, ir * 0.45, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "rgba(255,255,255,0.9)";
      ctx.beginPath(); ctx.arc(ix + ir * 0.35, iy - ir * 0.35, ir * 0.16, 0, Math.PI * 2); ctx.fill();
    }
    // upper lid crease + smile crinkles
    ctx.strokeStyle = "rgba(140,96,74,0.55)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.ellipse(ecx, ecy, ew * 1.02, Math.max(eh * 1.15, 2), 0, Math.PI * 1.15, Math.PI * 1.85);
    ctx.stroke();
    if (effSmile > 0.35 && blink.amt < 0.4) {
      ctx.strokeStyle = "rgba(150,104,80,0.5)";
      for (const dy of [-4, 1]) {
        ctx.beginPath();
        ctx.moveTo(ecx + s * ew * 1.05, ecy + dy);
        ctx.lineTo(ecx + s * ew * 1.35, ecy + dy - 2);
        ctx.stroke();
      }
    }
  }

  // nose (head_depth bulges the nose mass toward camera in this 2D mirror)
  const depthF = 0.78 + p("head_depth") * 0.28;
  const noseS = p("nose_size") * depthF, noseLen = p("nose_length");
  const noseW = 0.65 + p("nose_width") * 0.7;
  const tipY = -0.26 * hh() - noseLen * 0.07;
  const tip = [X(0), Y(tipY)];
  ctx.lineCap = "round";
  ctx.strokeStyle = css(shade(skin, 1.10), 0.65);
  ctx.lineWidth = 0.105 * noseS * K * 0.9;
  ctx.beginPath();
  ctx.moveTo(X(0), Y(0.30 * hh()));
  ctx.lineTo(tip[0], tip[1] - 4);
  ctx.stroke();
  ctx.strokeStyle = "rgba(150,96,70,0.35)";
  ctx.lineWidth = 0.07 * noseS * K;
  ctx.beginPath();
  ctx.moveTo(X(0.10 * noseS), Y(0.26 * hh()));
  ctx.lineTo(X(0.11 * noseS), tip[1] + 2);
  ctx.stroke();
  // tip + base mass
  ctx.fillStyle = css(shade(skin, 1.04));
  ctx.beginPath();
  ctx.ellipse(tip[0], tip[1], 0.128 * noseS * K, 0.108 * noseS * K, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.ellipse(tip[0], tip[1] + 0.05 * noseS * K, 0.185 * noseW * noseS * K, 0.085 * noseS * K, 0, 0, Math.PI * 2);
  ctx.fill();
  // nostrils
  ctx.fillStyle = "#3a241c";
  for (const s of [-1, 1]) {
    ctx.beginPath();
    ctx.ellipse(X(s * 0.068 * noseW * noseS), Y(tipY - 0.078), 0.034 * noseS * K, 0.022 * noseS * K, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  // mouth
  const cornerX = 0.195 * hw() * (0.88 + effSmile * 0.22);
  const mcx = CX, mcy = Y(mouthY);
  const cornerL = [X(-cornerX), Y(mouthY + effSmile * 0.04)];
  const cornerR = [X(cornerX), Y(mouthY + effSmile * 0.04)];
  const lipColor = "#a55f4d";
  if (effMouth < 0.08) {
    ctx.strokeStyle = lipColor;
    ctx.lineWidth = 3.5 + p("lip_fullness") * 6;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(cornerL[0], cornerL[1]);
    ctx.quadraticCurveTo(mcx, Y(mouthY - 0.020 - effSmile * 0.055), cornerR[0], cornerR[1]);
    ctx.stroke();
    // gentle lower-lip highlight
    ctx.strokeStyle = "rgba(190,120,100,0.55)";
    ctx.lineWidth = 2 + p("lip_fullness") * 3;
    ctx.beginPath();
    ctx.moveTo(X(-cornerX * 0.6), Y(mouthY - 0.045 - effMouth * 0.03));
    ctx.quadraticCurveTo(mcx, Y(mouthY - 0.070), X(cornerX * 0.6), Y(mouthY - 0.045 - effMouth * 0.03));
    ctx.stroke();
  } else {
    const rx = cornerX * K * 0.88, ry = (0.018 + effMouth * 0.105) * K;
    ctx.save();
    ctx.beginPath();
    ctx.ellipse(mcx, mcy, rx, ry, 0, 0, Math.PI * 2);
    ctx.fillStyle = "#4d1c18";
    ctx.fill();
    ctx.clip();
    ctx.fillStyle = "#f7f2e8";
    ctx.fillRect(mcx - rx, mcy - ry, rx * 2, ry * 0.85);
    ctx.fillStyle = "#c96a66";
    ctx.beginPath();
    ctx.ellipse(mcx, mcy + ry * 0.85, rx * 0.62, ry * 0.5, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
    ctx.strokeStyle = lipColor;
    ctx.lineWidth = 2.5 + p("lip_fullness") * 5;
    ctx.beginPath();
    ctx.ellipse(mcx, mcy, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  if (effSmile > 0.3) {
    ctx.fillStyle = "rgba(150,96,74,0.5)";
    for (const cpt of [cornerL, cornerR]) {
      ctx.beginPath();
      ctx.arc(cpt[0], cpt[1], 2.6, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // moustache (drooping ends, greyer than the hair — as in the photos)
  const mo = p("moustache_size");
  if (mo > 0.02 && (p("beard_coverage") > 0.02 || mo > 0.35)) {
    const base = lerpC([92, 74, 58], [216, 216, 210], p("beard_grey"));
    ctx.lineCap = "round";
    for (const s of [-1, 1]) {
      const sx0 = X(s * 0.028), sy0 = Y(mouthY + 0.052);
      const ex2 = X(s * cornerX * 0.95), ey2 = Y(mouthY - 0.040 - mo * 0.025);
      const cxp = X(s * cornerX * 0.45), cyp = Y(mouthY + 0.030);
      ctx.strokeStyle = css(base);
      ctx.lineWidth = 3 + mo * 9;
      ctx.beginPath();
      ctx.moveTo(sx0, sy0);
      ctx.quadraticCurveTo(cxp, cyp, ex2, ey2);
      ctx.stroke();
      ctx.strokeStyle = css(lerpC(base, [240, 240, 236], 0.45), 0.75);
      ctx.lineWidth = 1.4 + mo * 2.5;
      ctx.beginPath();
      ctx.moveTo(sx0, sy0 - 2);
      ctx.quadraticCurveTo(cxp, cyp - 2, ex2, ey2 - 1);
      ctx.stroke();
    }
  }

  if (toggles.glasses) drawGlasses();
  ctx.restore();
}

// ---------------------------------------------------------------- input
cv.addEventListener("pointerdown", (e) => {
  dragging = true;
  lastPX = e.clientX; lastPY = e.clientY;
  cv.setPointerCapture(e.pointerId);
});
cv.addEventListener("pointermove", (e) => {
  const r = cv.getBoundingClientRect();
  look.x = clamp(((e.clientX - r.left) / r.width) * 2 - 1, -1, 1);
  look.y = clamp(1 - ((e.clientY - r.top) / r.height) * 2, -1, 1);
  if (!dragging) return;
  const dx = e.clientX - lastPX, dy = e.clientY - lastPY;
  lastPX = e.clientX; lastPY = e.clientY;
  if (!toggles.follow) {
    camYawOff = clamp(camYawOff - dx * 0.005, -1.2, 1.2);
    camPitchOff = clamp(camPitchOff + dy * 0.004, -0.6, 0.6);
  }
});
const endDrag = () => { dragging = false; };
cv.addEventListener("pointerup", endDrag);
cv.addEventListener("pointercancel", endDrag);
cv.addEventListener("wheel", (e) => {
  e.preventDefault();
  setParam("camera_distance", clamp(p("camera_distance") + Math.sign(e.deltaY) * 0.25, 3, 7));
}, { passive: false });

// ---------------------------------------------------------------- main loop
bindUI();
syncUI();
let lastTs = performance.now();
function loop(ts) {
  const dt = clamp((ts - lastTs) / 1000, 0, 0.05);
  lastTs = ts;
  frame(dt);
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
