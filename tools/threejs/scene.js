// Three.js port of tools/blender/scene3d.py. Runs in a headless Chromium page (see render.mjs).
// All geometry is written in Blender's coordinate system (Z up, camera looks along +Y) inside one group that is
// rotated into Three's Y-up world, so the numbers (positions, timings, easing) match the Blender scene exactly.
// Every frame is computed from the time alone, so frames can be rendered in any order.
import * as THREE from "three";
import * as opentype from "opentype";

const FLOOR_Z = -1.15, TARGET_Z = 1.8;
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const smooth = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
const easeOut = (x) => 1 - Math.pow(1 - clamp(x), 3);
const back = (x) => { x = clamp(x); const c = 1.70158; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
const lerp = (a, b, k) => a + (b - a) * k;
const rad = (d) => (d * Math.PI) / 180;
const mixc = (a, b, k) => a.map((v, i) => lerp(v, b[i], k));
const hexRgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
const col = (rgb) => new THREE.Color().setRGB(rgb[0], rgb[1], rgb[2], THREE.SRGBColorSpace);

let FONT = null, world = null, G = {};

function material(rgb, emit = 0, rough = 0.5, metallic = 0) {
  return new THREE.MeshStandardMaterial({
    color: col(rgb), roughness: rough, metalness: metallic,
    emissive: emit ? col(rgb) : 0x000000, emissiveIntensity: Math.min(emit, 1.2) * 0.45,
  });
}
function add(o, parent) { (parent || world).add(o); return o; }
function empty(name, parent, loc = [0, 0, 0]) {
  const o = new THREE.Group(); o.name = name; o.rotation.order = "ZYX"; o.position.set(...loc); return add(o, parent);
}
const GEO = {};
function geo(kind, kw) {
  const key = kind + JSON.stringify(kw);
  if (GEO[key]) return GEO[key];
  let g;
  if (kind === "sphere") g = new THREE.SphereGeometry(1, kw.seg || 32, kw.rings || 16).rotateX(Math.PI / 2);
  else if (kind === "cube") g = new THREE.BoxGeometry(2, 2, 2);
  else if (kind === "cylinder") g = new THREE.CylinderGeometry(1, 1, 2, kw.seg || 40).rotateX(Math.PI / 2);
  else if (kind === "cone") g = new THREE.ConeGeometry(1, 2, kw.seg || 40).rotateX(Math.PI / 2);
  else g = new THREE.TorusGeometry(1, kw.minor || 0.07, 12, 64);
  return (GEO[key] = g);
}
function prim(kind, mat, loc = [0, 0, 0], scale = [1, 1, 1], rot = [0, 0, 0], parent = null, kw = {}) {
  const m = new THREE.Mesh(geo(kind, kw), mat);
  m.rotation.order = "ZYX"; m.position.set(...loc); m.scale.set(...scale); m.rotation.set(...rot);
  m.castShadow = !!kw.shadow; m.name = kw.name || kind;
  return add(m, parent);
}
// extrude a 2D outline (x, z points as seen from the camera) into a slab, bevelled like the Blender prisms
function prism(pts, depth, mat, parent, loc = [0, 0, 0], scale = 1, rot = [0, 0, 0], bevel = 0.04) {
  const sh = new THREE.Shape(pts.map(([x, z]) => new THREE.Vector2(x * scale, z * scale)));
  const g = new THREE.ExtrudeGeometry(sh, { depth: Math.max(0.01, depth - 2 * bevel), bevelEnabled: bevel > 0, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 2, curveSegments: 6 });
  g.translate(0, 0, -(depth - 2 * bevel) / 2).rotateX(Math.PI / 2);
  const m = new THREE.Mesh(g, mat);
  m.rotation.order = "ZYX"; m.position.set(...loc); m.rotation.set(...rot); m.name = "prism";
  return add(m, parent);
}
function roundedRect(w, h, r, seg = 8) {
  const pts = [];
  for (const [cx, cz, a0] of [[w / 2 - r, h / 2 - r, 0], [-w / 2 + r, h / 2 - r, 90], [-w / 2 + r, -h / 2 + r, 180], [w / 2 - r, -h / 2 + r, 270]])
    for (let k = 0; k <= seg; k++) { const a = rad(a0 + (90 * k) / seg); pts.push([cx + r * Math.cos(a), cz + r * Math.sin(a)]); }
  return pts;
}

// ---- extruded text (opentype outlines -> shapes), facing the camera (-Y), centred on its anchor
const TEXT_CACHE = new Map();
function textGeometry(body, size, extrude) {
  const key = `${body}|${size}|${extrude}`;
  if (TEXT_CACHE.has(key)) return TEXT_CACHE.get(key);
  const lines = body.split("\n"), parts = [];
  lines.forEach((line, li) => {
    const path = FONT.getPath(line, 0, 0, size); // y points down
    const sp = new THREE.ShapePath(); let cx = 0, cy = 0;
    for (const c of path.commands) {
      if (c.type === "M") { sp.moveTo(c.x, -c.y); cx = c.x; cy = -c.y; }
      else if (c.type === "L") sp.lineTo(c.x, -c.y);
      else if (c.type === "Q") sp.quadraticCurveTo(c.x1, -c.y1, c.x, -c.y);
      else if (c.type === "C") sp.bezierCurveTo(c.x1, -c.y1, c.x2, -c.y2, c.x, -c.y);
      else if (c.type === "Z") { /* toShapes closes subpaths */ }
    }
    const shapes = sp.toShapes();
    const g = new THREE.ExtrudeGeometry(shapes, { depth: extrude, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.012, bevelSegments: 1, curveSegments: 6 });
    g.computeBoundingBox();
    const bb = g.boundingBox;
    g.translate(-(bb.min.x + bb.max.x) / 2, 0, -extrude / 2); // centre horizontally (baseline kept)
    g.translate(0, -(li - (lines.length - 1) / 2) * size * 1.05 - size * 0.36, 0);
    parts.push(g);
  });
  const merged = mergeGeos(parts);
  TEXT_CACHE.set(key, merged);
  return merged;
}
function mergeGeos(gs) {
  if (gs.length === 1) return gs[0];
  let n = 0, idx = 0; const pos = [], nor = [], ind = [];
  for (const g of gs) {
    const gi = g.index ? g : g.toNonIndexed();
    pos.push(...gi.attributes.position.array); nor.push(...gi.attributes.normal.array);
    if (gi.index) for (const i of gi.index.array) ind.push(i + n); else for (let i = 0; i < gi.attributes.position.count; i++) ind.push(i + n);
    n += gi.attributes.position.count;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3)); g.setIndex(ind);
  return g;
}
function text(body, size, mat, parent, loc = [0, 0, 0], extrude = 0.07) {
  const m = new THREE.Mesh(textGeometry(body, size, extrude).clone(), mat);
  m.rotation.order = "ZYX"; m.position.set(...loc); m.rotation.set(Math.PI / 2, 0, 0); m.name = "text";
  m.userData.text = true; m.userData.size = size; m.userData.extrude = extrude;
  return add(m, parent);
}
function setText(m, body) { m.geometry.dispose(); m.geometry = textGeometry(body, m.userData.size, m.userData.extrude).clone(); }

function wrapFit(body, maxW = 7.2, sizes = [1.5, 1.3, 1.1, 0.95, 0.82, 0.7], maxLines = 3) {
  const words = body.split(/\s+/).filter(Boolean); let lines = [];
  for (const size of sizes) {
    const per = Math.max(4, Math.floor(maxW / (0.56 * size))); lines = []; let cur = "";
    for (const w of words) { const t = `${cur} ${w}`.trim(); if (t.length <= per || !cur) cur = t; else { lines.push(cur); cur = w; } }
    if (cur) lines.push(cur);
    if (lines.length <= maxLines && Math.max(...lines.map((x) => x.length)) <= per + 2) return [lines.join("\n"), size];
  }
  return [lines.slice(0, maxLines).join("\n"), sizes[sizes.length - 1]];
}
function countUp(number, k) {
  const m = /\d[\d,]*(?:\.\d+)?/.exec(number || "");
  if (!m || k >= 1) return number;
  const raw = m[0].replace(/,/g, ""), dec = raw.includes(".") ? raw.split(".")[1].length : 0;
  let s = (parseFloat(raw) * easeOut(k)).toFixed(dec);
  if (number.includes(",")) s = Number(s).toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  return number.slice(0, m.index) + s + number.slice(m.index + m[0].length);
}

// ---- icons: ~2 units across, centred on `parent`; returns an animation function f(t)
function buildIcon(name, P, parent) {
  const ma = material(P.accent, 0.25, 0.35), mb = material(P.secondary, 0.25, 0.35), mt = material(P.text, 0.1, 0.4), dark = material([0.06, 0.06, 0.1], 0, 0.5);
  let anim = () => {};
  if (name === "planet") {
    prim("sphere", ma, [0, 0, 0], [0.85, 0.85, 0.85], [0, 0, 0], parent);
    prim("sphere", mb, [-0.3, -0.75, 0.35], [0.2, 0.1, 0.16], [0, 0, 0], parent);
    prim("torus", mb, [0, 0, 0], [1.45, 1.45, 0.55], [rad(16), rad(-18), 0], parent, { minor: 0.09 });
    const moon = prim("sphere", mt, [0, 0, 0], [0.2, 0.2, 0.2], [0, 0, 0], parent);
    anim = (t) => moon.position.set(1.5 * Math.cos(t * 1.6), 0.9 * Math.sin(t * 1.6), 0.35 * Math.sin(t * 1.6));
  } else if (name === "star") {
    prism(Array.from({ length: 10 }, (_, i) => { const r = i % 2 === 0 ? 1 : 0.45, a = rad(90 + i * 36); return [r * Math.cos(a), r * Math.sin(a)]; }), 0.4, ma, parent, [0, 0, 0], 1.1);
  } else if (name === "atom") {
    prim("sphere", ma, [0, 0, 0], [0.32, 0.32, 0.32], [0, 0, 0], parent);
    for (const th of [0, 60, 120]) prim("torus", mb, [0, 0, 0], [1.4, 0.55, 1.4], [rad(90), rad(th), 0], parent, { minor: 0.04 });
    const es = [0, 1, 2].map(() => prim("sphere", mt, [0, 0, 0], [0.1, 0.1, 0.1], [0, 0, 0], parent));
    anim = (t) => es.forEach((e, k) => {
      const a = t * 2.2 + k * 2.1, th = rad(k * 60), x = 1.4 * Math.cos(a), z = 0.55 * Math.sin(a);
      e.position.set(x * Math.cos(th) - z * Math.sin(th), 0, x * Math.sin(th) + z * Math.cos(th));
    });
  } else if (name === "drop") {
    prim("sphere", mb, [0, 0, -0.3], [0.62, 0.62, 0.62], [0, 0, 0], parent);
    prim("cone", mb, [0, 0, 0.42], [0.575, 0.575, 0.62], [0, 0, 0], parent);
    prim("sphere", mt, [-0.25, -0.5, -0.2], [0.1, 0.06, 0.18], [0, 0, 0], parent);
  } else if (name === "leaf") {
    const pts = [], n = 24;
    for (let i = 0; i <= n; i++) pts.push([-1 + (2 * i) / n, 0.5 * Math.sin((Math.PI * i) / n)]);
    for (let i = n - 1; i > 0; i--) pts.push([-1 + (2 * i) / n, -0.5 * Math.sin((Math.PI * i) / n)]);
    const c = Math.cos(rad(40)), s = Math.sin(rad(40));
    prism(pts.map(([x, z]) => [x * c - z * s, x * s + z * c]), 0.3, ma, parent, [0, 0, 0], 1.15);
    prim("cube", mt, [-0.6, -0.17, -0.7], [0.05, 0.04, 0.4], [0, rad(40), 0], parent);
  } else if (name === "bolt") {
    prism([[0.25, 1.1], [-0.65, -0.05], [-0.08, -0.05], [-0.35, -1.1], [0.65, 0.2], [0.08, 0.2]], 0.4, ma, parent);
  } else if (name === "clock") {
    prim("cylinder", mt, [0, 0, 0], [1, 1, 0.14], [rad(90), 0, 0], parent);
    prim("torus", ma, [0, -0.1, 0], [1, 1, 1], [rad(90), 0, 0], parent, { minor: 0.1 });
    const hm = empty("hm", parent, [0, -0.2, 0]), hh = empty("hh", parent, [0, -0.2, 0]);
    prim("cube", dark, [0, 0, 0.36], [0.05, 0.03, 0.36], [0, 0, 0], hm);
    prim("cube", dark, [0, 0, 0.24], [0.06, 0.03, 0.24], [0, 0, 0], hh);
    prim("sphere", ma, [0, -0.2, 0], [0.09, 0.05, 0.09], [0, 0, 0], parent);
    anim = (t) => { hm.rotation.set(0, -t * 2.1, 0); hh.rotation.set(0, -t * 0.18, 0); };
  } else if (name === "heart") {
    const pts = Array.from({ length: 64 }, (_, i) => { const a = (2 * Math.PI * i) / 64; return [(16 * Math.sin(a) ** 3) / 17, (13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a)) / 17]; });
    prism(pts, 0.6, mb, parent, [0, 0, 0], 1.15, [0, 0, 0], 0.06);
    anim = (t) => parent.scale.setScalar(1 + 0.08 * Math.max(0, Math.sin(t * 6)) ** 2);
  } else if (name === "eye") {
    prim("sphere", mt, [0, 0, 0], [1.25, 0.55, 0.8], [0, 0, 0], parent);
    const iris = prim("sphere", ma, [0, -0.42, 0], [0.5, 0.2, 0.5], [0, 0, 0], parent);
    const pup = prim("sphere", dark, [0, -0.58, 0], [0.24, 0.1, 0.24], [0, 0, 0], parent);
    anim = (t) => { const dx = 0.28 * Math.sin(t * 1.3); iris.position.x = dx; pup.position.x = dx * 1.1; };
  } else if (name === "mountain") {
    prim("cone", mb, [-0.5, 0, -0.2], [0.95, 0.95, 0.9], [0, 0, 0], parent, { seg: 5 });
    prim("cone", ma, [0.55, 0.1, -0.45], [0.7, 0.7, 0.65], [0, 0, 0], parent, { seg: 5 });
    prim("cone", mt, [-0.5, 0, 0.46], [0.34, 0.34, 0.24], [0, 0, 0], parent, { seg: 5 });
  } else if (name === "wave") {
    const bars = Array.from({ length: 5 }, (_, i) => prim("cube", i % 2 ? ma : mb, [-1.2 + 0.6 * i, 0, 0], [0.22, 0.22, 0.5], [0, 0, 0], parent));
    anim = (t) => bars.forEach((b, i) => { const h = 0.3 + 0.8 * Math.abs(Math.sin(t * 3.2 + i * 0.95)); b.scale.z = h; b.position.z = h - 0.9; });
  } else { // question
    prim("sphere", ma, [0, 0, 0], [1, 0.55, 1], [0, 0, 0], parent);
    text("?", 2.2, dark, parent, [0, -0.58, -0.05], 0.12);
  }
  return anim;
}

// ---- the mascot
class Dot {
  constructor(P, starts, ends) {
    this.starts = starts; this.ends = ends;
    const body = material(P.mascot, 0.08, 0.35), white = material([1, 1, 1], 0.7, 0.3), dark = material([0.07, 0.07, 0.1], 0, 0.5);
    const pink = material([1, 0.55, 0.65], 0.2, 0.5), mouthm = material([0.35, 0.08, 0.14], 0, 0.5);
    this.root = empty("dot"); // only the mascot casts a (soft) shadow
     this.hop = empty("dot_hop", this.root); this.body = empty("dot_body", this.hop);
    const b = this.body;
    prim("sphere", body, [0, 0, 0], [1, 1, 1], [0, 0, 0], b, { name: "dot_shell" });
    prim("sphere", material(mixc(P.mascot, [1, 1, 1], 0.45), 0.3, 0.3), [-0.4, -0.78, 0.55], [0.2, 0.08, 0.12], [0, rad(-30), 0], b);
    this.eyes = [[-0.36, "L"], [0.36, "R"]].map(([x, n]) => prim("sphere", white, [x, -0.88, 0.22], [0.21, 0.12, 0.27], [0, 0, 0], b, { name: `dot_eye_${n}` }));
    this.pupils = [[-0.36, "L"], [0.36, "R"]].map(([x, n]) => prim("sphere", dark, [x, -0.97, 0.22], [0.1, 0.06, 0.14], [0, 0, 0], b, { name: `dot_pupil_${n}` }));
    for (const x of [-0.33, 0.39]) prim("sphere", white, [x, -1.02, 0.3], [0.035, 0.03, 0.035], [0, 0, 0], b);
    for (const x of [-0.62, 0.62]) prim("sphere", pink, [x, -0.74, -0.12], [0.14, 0.05, 0.09], [0, 0, 0], b);
    this.mouth = prim("sphere", mouthm, [0, -0.94, -0.3], [0.2, 0.06, 0.04], [0, 0, 0], b, { name: "dot_mouth" });
    this.arms = [-1, 1].map((s) => {
      const piv = empty(s < 0 ? "dot_arm_L" : "dot_arm_R", b, [s * 0.95, 0, 0.05]);
      prim("sphere", body, [s * 0.1, 0, -0.34], [0.16, 0.16, 0.4], [0, 0, 0], piv); return piv;
    });
    prim("cylinder", dark, [0, 0, 1.12], [0.035, 0.035, 0.16], [0, 0, 0], b);
    this.ant = empty("dot_antenna", b, [0, 0, 1.28]);
    this.root.traverse((o) => { if (o.isMesh) o.castShadow = true; });
    prim("sphere", material(P.accent, 2.5, 0.3), [0, 0, 0.12], [0.13, 0.13, 0.13], [0, 0, 0], this.ant);
    this.root.traverse((o) => { if (o.isMesh) o.castShadow = true; });
  }
  speaking(t) {
    let lo = 0, hi = this.starts.length; while (lo < hi) { const m = (lo + hi) >> 1; if (this.starts[m] <= t) lo = m + 1; else hi = m; }
    const i = lo - 1; return i >= 0 && t < this.ends[i] + 0.05;
  }
  update(t, x, z, scale, wave) {
    const r = this.root;
    r.position.set(x, 0, z); r.scale.setScalar(scale); r.rotation.set(0, 0, 0.18 * Math.sin(t * 1.3));
    const p = (t / 0.72) % 1, air = 4 * p * (1 - p), near = Math.min(p, 1 - p), sq = Math.exp(-((near / 0.07) ** 2));
    const sz = 1 - 0.2 * sq + 0.1 * air, sxy = 1 / Math.sqrt(sz);
    this.hop.position.z = 0.6 * air; this.body.scale.set(sxy, sxy, sz); this.body.position.z = sz - 1;
    this.body.rotation.set(0, 0.06 * Math.sin(t * 2), 0);
    const blink = t % 3.1 < 0.12 ? 0.1 : 1;
    this.eyes.forEach((e) => (e.scale.z = 0.27 * blink));
    this.pupils.forEach((pu, k) => { pu.position.x = [-0.36, 0.36][k] + 0.04 * Math.sin(t * 0.8); pu.scale.z = 0.14 * blink; });
    const open = this.speaking(t) ? 0.5 + 0.5 * Math.abs(Math.sin(t * 22)) : 0;
    this.mouth.scale.set(0.2 - 0.04 * open, 0.06, 0.035 + 0.17 * open);
    const ang = 0.25 + 0.2 * air, wv = wave ? 1 + 0.55 * Math.sin(t * 11) : 0;
    this.arms[0].rotation.set(0, ang, 0); this.arms[1].rotation.set(0, -(ang + wv), 0);
    this.ant.rotation.set(0.25 * Math.sin(t * 5), 0.25 * Math.cos(t * 4), 0);
  }
}

// ---- storyboard scenes
function buildScene(i, spec, P, dynOut) {
  const root = empty(`scene${i}`, null, [0, 0, TARGET_Z]);
  const tpl = spec.template || "icon", emph = (spec.emphasis || "").trim();
  const ma = material(P.accent, 0.5, 0.4), mt = material(P.text, 0.6, 0.4), dark = material([0.08, 0.08, 0.12], 0.1, 0.5);
  const icon = (loc, scale) => {
    const holder = empty("icon", root, loc); holder.scale.setScalar(scale);
    const inner = empty("icon_spin", holder), fn = buildIcon(spec.icon || "star", P, inner), phase = i * 1.7;
    dynOut.push((t) => { inner.rotation.set(0, 0, 0.35 * Math.sin(t * 0.9 + phase)); holder.position.z = loc[2] + 0.12 * Math.sin(t * 2.1 + phase); fn(t); });
  };
  if (tpl === "big_number" && spec.number) {
    icon([0, 0, 5.2], 0.75);
    const num = text(spec.number, Math.min(2.7, 6.8 / (0.66 * Math.max(4, spec.number.length))), ma, root, [0, 0, 2.5], 0.14);
    let shown = null;
    dynOut.push((t, local) => { const s = countUp(spec.number, local / 0.9); if (s !== shown) { shown = s; setText(num, s); } });
    if (emph) { const [b, s] = wrapFit(emph, 7.2, [1.1, 0.95, 0.82, 0.7], 2); text(b, s, mt, root, [0, 0, -0.3]); }
  } else if (tpl === "mascot") {
    const bub = material([0.97, 0.97, 1], 0.5, 0.5);
    prism(roundedRect(6.6, 3.4, 0.9), 0.25, bub, root, [0.2, 0.3, 2.3]);
    prism([[-0.5, 0.2], [0.5, 0.2], [-0.2, -0.9]], 0.25, bub, root, [-1.7, 0.3, 0.45]);
    if (emph) { const [b, s] = wrapFit(emph, 5.6, [1.2, 1, 0.85, 0.7], 3); text(b, s, dark, root, [0.2, -0.2, 2.3], 0.05); }
    icon([2.6, 0, -1.6], 0.5);
  } else if (tpl === "title") {
    icon([0, 0, 4], 1);
    if (emph) { const [b, s] = wrapFit(emph.toUpperCase()); text(b, s, mt, root, [0, 0, 0.8], 0.12); }
  } else {
    icon([0, 0, 3.1], 1.6);
    if (emph) { const [b, s] = wrapFit(emph, 7.2, [1.2, 1, 0.9, 0.8, 0.7], 2); text(b, s, ma, root, [0, 0, -0.2]); }
  }
  return root;
}

// ---- world: gradient backdrop, floor, lights, particles
function buildWorld(P) {
  const top = mixc(P.bg_top, [1, 1, 1], 0.15);
  G.scene.background = col(top);
  const cv = document.createElement("canvas"); cv.width = 4; cv.height = 256;
  const c2 = cv.getContext("2d"), gr = c2.createLinearGradient(0, 256, 0, 0);
  const css = (c) => `rgb(${c.map((v) => Math.round(v * 255)).join(",")})`;
  gr.addColorStop(0.3, css(P.bg_bottom)); gr.addColorStop(0.75, css(P.bg_top)); c2.fillStyle = gr; c2.fillRect(0, 0, 4, 256);
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace;
  const back_ = new THREE.Mesh(new THREE.PlaneGeometry(160, 80), new THREE.MeshBasicMaterial({ map: tex, toneMapped: false }));
  back_.rotation.x = Math.PI / 2; back_.position.set(0, 34, 10); add(back_);
  const fl = new THREE.Mesh(new THREE.PlaneGeometry(200, 120), material(mixc(P.bg_bottom, P.secondary, 0.18), 0, 0.7));
  fl.position.set(0, 20, FLOOR_Z); fl.receiveShadow = true; add(fl);
  G.scene.add(new THREE.HemisphereLight(col(top), col(mixc(P.bg_bottom, P.secondary, 0.18)), 1.9));
  const key = new THREE.DirectionalLight(0xffffff, 1.9);
  key.position.set(3, 8, 9); key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -0.0004; key.shadow.radius = 4;
  Object.assign(key.shadow.camera, { left: -14, right: 14, top: 14, bottom: -14, near: 1, far: 40 }); G.scene.add(key);
  const rim = new THREE.DirectionalLight(col(P.secondary), 1.4); rim.position.set(-6, -6, 6); G.scene.add(rim);
}
function buildParticles(P, n = 22) {
  let seed = 7; const rnd = (a, b) => { seed = (seed * 16807) % 2147483647; return a + ((seed / 2147483647) * (b - a)); };
  const mats = [P.accent, P.secondary, [1, 1, 1]].map((c) => new THREE.MeshBasicMaterial({ color: col(c) }));
  return Array.from({ length: n }, (_, k) => {
    const o = prim("sphere", mats[k % 3], [0, 0, 0], [1, 1, 1], [0, 0, 0], null, { seg: 8, rings: 6 }); o.castShadow = false;
    const s = rnd(0.05, 0.15); o.scale.setScalar(s);
    return [o, rnd(-6, 6), rnd(3, 14), rnd(0.25, 0.8), rnd(0, 11)];
  });
}

// ---- public API (called from render.mjs through page.evaluate)
const W2T = (x, y, z) => new THREE.Vector3(x, z, -y); // Blender -> Three world coordinates

export async function setup(job, fontUrl) {
  const [W, H] = [job.width || 1080, job.height || 1920];
  const buf = await (await fetch(fontUrl)).arrayBuffer();
  FONT = opentype.parse(buf);
  const canvas = document.getElementById("c"); canvas.width = W; canvas.height = H;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(1); renderer.setSize(W, H, false);
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const scene = new THREE.Scene();
  world = new THREE.Group(); world.rotation.x = -Math.PI / 2; scene.add(world);
  const vfov = 2 * Math.atan(Math.tan(Math.atan(18 / 50)) / (W / H)) * (180 / Math.PI);
  const cam = new THREE.PerspectiveCamera(vfov, W / H, 0.1, 300);
  Object.assign(G, { renderer, scene, cam, W, H, fps: job.fps || 30, job });

  const P = Object.fromEntries(Object.entries(job.palette).map(([k, v]) => [k, hexRgb(v)]));
  buildWorld(P);
  const words = job.words || [];
  G.dot = new Dot(P, words.map((w) => w.start), words.map((w) => w.end));
  G.particles = buildParticles(P);
  G.scenes = job.scenes;
  G.built = job.scenes.map((s, i) => { const dyn = []; const root = buildScene(i, s, P, dyn); return { root, dyn, fit: 1 }; });
  G.cur = null; G.freeze = null;
  return { vfov };
}

const pose = (tpl) => (tpl === "mascot" ? [-1.6, FLOOR_Z + 1.05, 1.05] : [-2.9, FLOOR_Z + 0.62, 0.62]);

function update(t) {
  const scenes = G.scenes;
  let i = scenes.length - 1;
  for (let k = 0; k < scenes.length; k++) if (t < scenes[k].end_s) { i = k; break; }
  const s = scenes[i];
  G.built.forEach((b, k) => (b.root.visible = k === i));
  const local = Math.max(0, t - s.start_s), span = Math.max(0.1, s.end_s - s.start_s), left = s.end_s - t;
  const tr = s.transition || "fade", k0 = local / 0.45;
  let sc, dz = 0;
  if (tr === "cut") sc = 1; else if (tr === "pop") sc = back(k0); else if (tr === "slide_up") { sc = 1; dz = -4.5 * (1 - easeOut(k0)); } else sc = 0.7 + 0.3 * easeOut(k0);
  if (i === 0) sc = Math.max(sc, 0.65);
  if (tr !== "cut") sc *= smooth(left / 0.25); else if (left <= 0) sc = 0;
  sc = Math.max(sc, 0.001);
  const b = G.built[i];
  b.root.scale.setScalar(sc * b.fit); b.root.position.set(0, 0, TARGET_Z + dz);
  b.dyn.forEach((f) => f(t, local));

  const sign = i % 2 === 0 ? 1 : -1, kk = smooth(local / span);
  const mode = s.camera || "static"; let tz = TARGET_Z, d = 11.4;
  if (mode === "zoom_in") d = 12.2 - 1.9 * kk; else if (mode === "zoom_out") d = 10.3 + 1.9 * kk; else if (mode === "drift_up") { tz = 1 + 1.5 * kk; d = 11; }
  d *= 1 + 0.07 * (1 - easeOut(local / 0.4));
  if (i === 0) d *= 0.55 + 0.45 * easeOut(local / 1);
  const a = rad(sign * (-8 + 16 * kk));
  G.target = new THREE.Vector3(0.03 * Math.sin(t * 1.7), 0, tz + 0.03 * Math.sin(t * 2.3));
  G.camPos = new THREE.Vector3(d * Math.sin(a), -d * Math.cos(a), tz + 0.9 + 0.35 * Math.sin(a * 3));
  if (!G.freeze) aim(G.camPos, G.target);

  const cur = pose(s.template), prev = i > 0 ? pose(scenes[i - 1].template) : cur, e = back(local / 0.55);
  G.dot.update(t, lerp(prev[0], cur[0], e), lerp(prev[1], cur[1], e), lerp(prev[2], cur[2], e), s.template === "mascot" || t < 2.5);
  for (const [o, x0, y0, v, ph] of G.particles) o.position.set(x0 + 0.4 * Math.sin(t * 0.6 + ph), y0, FLOOR_Z + ((ph + v * t) % 11));
  G.i = i;
}
function aim(pos, target) {
  G.cam.position.copy(W2T(pos.x, pos.y, pos.z)); G.cam.up.set(0, 1, 0); G.cam.lookAt(W2T(target.x, target.y, target.z));
  G.cam.updateMatrixWorld(true);
}

export function frame(t, quality = 0.93) {
  update(t); G.renderer.render(G.scene, G.cam);
  return G.renderer.domElement.toDataURL("image/jpeg", quality).slice(23);
}
export function still(t, mode) { // a preview from another angle: camera | front | three_quarter | side
  update(t); G.freeze = true;
  const tg = G.target.clone(), base = G.camPos.clone(), d = base.clone().sub(tg).length();
  const az = { camera: null, front: 0, three_quarter: rad(40), side: rad(88) }[mode];
  if (az !== null) aim(new THREE.Vector3(tg.x + d * Math.sin(az), tg.y - d * Math.cos(az), tg.z + 0.9), tg); else aim(base, tg);
  G.renderer.render(G.scene, G.cam); G.freeze = null;
  return G.renderer.domElement.toDataURL("image/png").slice(22);
}

// ---- screen-space checks (fit and preflight)
const _box = new THREE.Box3();
function rect(objs) {
  let x0 = 9, y0 = 9, x1 = -9, y1 = -9, any = false;
  for (const o of objs) {
    o.updateWorldMatrix(true, false); _box.setFromObject(o, true);
    if (_box.isEmpty()) continue;
    for (let c = 0; c < 8; c++) {
      const v = new THREE.Vector3(c & 1 ? _box.max.x : _box.min.x, c & 2 ? _box.max.y : _box.min.y, c & 4 ? _box.max.z : _box.min.z).project(G.cam);
      x0 = Math.min(x0, (v.x + 1) / 2); x1 = Math.max(x1, (v.x + 1) / 2); y0 = Math.min(y0, (v.y + 1) / 2); y1 = Math.max(y1, (v.y + 1) / 2); any = true;
    }
  }
  return any ? [x0, y0, x1, y1] : null;
}
const meshes = (root) => { const r = []; root.traverse((o) => o.isMesh && r.push(o)); return r; };
const overlap = (a, b) => a && b && a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

export function fitScenes() {
  const dotM = meshes(G.dot.root);
  G.scenes.forEach((sp, i) => {
    const span = sp.end_s - sp.start_s, times = Array.from({ length: 8 }, (_, k) => sp.start_s + 0.6 + (k * Math.max(0, span - 0.9)) / 7);
    for (let n = 0; n < 12; n++) {
      let bad = false;
      for (const t of times) {
        update(t); G.scene.updateMatrixWorld(true);
        const content = meshes(G.built[i].root), r = rect(content);
        if (r && (r[0] < 0.04 || r[2] > 0.96 || r[3] > 0.95)) { bad = true; break; }
        if (sp.template !== "mascot") { const dr = rect(dotM); if (content.some((o) => overlap(dr, rect([o])))) { bad = true; break; } }
      }
      if (!bad) break;
      G.built[i].fit *= 0.93;
    }
  });
}

export function preflight() {
  const issues = [], dotM = meshes(G.dot.root);
  G.scenes.forEach((sp, i) => {
    const span = sp.end_s - sp.start_s, tag = (t) => `scene ${i + 1} (${sp.template}/${sp.icon}) at ${t.toFixed(1)}s`;
    for (const t of [sp.start_s + 0.7, sp.start_s + span / 2, sp.end_s - 0.4]) {
      if (!(sp.start_s + 0.6 <= t && t < sp.end_s - 0.3)) continue;
      update(t); G.scene.updateMatrixWorld(true);
      const content = meshes(G.built[i].root), r = rect(content);
      if (r && (r[0] < 0.02 || r[2] > 0.98 || r[3] > 0.99)) issues.push(`${tag(t)}: content leaves the frame (x ${r[0].toFixed(2)}-${r[2].toFixed(2)}, top ${r[3].toFixed(2)})`);
      if (r && r[1] < 0.24) issues.push(`${tag(t)}: content reaches the caption area (bottom ${r[1].toFixed(2)} < 0.24)`);
      let low = 9;
      for (const o of [...content, ...dotM]) { _box.setFromObject(o, true); low = Math.min(low, _box.min.y); } // Three Y = Blender Z
      if (low < FLOOR_Z - 0.05) issues.push(`${tag(t)}: something sinks ${(FLOOR_Z - low).toFixed(2)} below the floor`);
      if (sp.template !== "mascot") { const dr = rect(dotM); if (content.some((o) => overlap(dr, rect([o])))) issues.push(`${tag(t)}: the mascot overlaps the scene content`); }
    }
    const tg = Math.round((sp.start_s + span / 2) / 0.72) * 0.72;
    if (sp.start_s + 0.6 <= tg && tg < sp.end_s - 0.3) {
      update(tg); G.scene.updateMatrixWorld(true);
      let foot = 9; for (const o of dotM) { _box.setFromObject(o, true); foot = Math.min(foot, _box.min.y); }
      if (Math.abs(foot - FLOOR_Z) > 0.12) issues.push(`scene ${i + 1}: the mascot's feet are ${(foot - FLOOR_Z).toFixed(2)} from the floor at ${tg.toFixed(1)}s`);
    }
  });
  const pick = Math.max(0, G.scenes.findIndex((s) => s.template === "mascot"));
  const ps = G.scenes[pick];
  return { issues, previewTime: ps.start_s + Math.min(1, (ps.end_s - ps.start_s) / 2) };
}
