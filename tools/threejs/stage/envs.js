// Environments for the Spotlight Stage: the painted world behind the actor, chosen per scene from what the scene is
// about (job scene "env", set by backend/app/media/environments.py; older jobs pick one here from the beats' topic icons).
// Every environment is three painted cards in the existing toy-theatre style: a back cloth, a far ground row and a near
// ground row, with tall set pieces at the edges so a moving camera sees real depth (parallax) between the layers.
// window.STAGE_ENVS(helpers) -> { of(sceneIndex) -> { name, light, back(i) -> draw(ctx), far(i) -> items, near(i) -> items } }
window.STAGE_ENVS = function (h) {
  const { K, ell, rect, round, label, darken, lighten, FW, FH, TAU, nz, SC } = h;
  const X0 = -FW / 2 - 0.4, X1 = FW / 2 + 0.4, L = -FW / 2, R = FW / 2;
  const rgba = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`; };
  // ---- painting helpers (card units, y up, the back cloth spans x L..R, y 0..FH)
  const sky = (c, stops) => { const g = c.createLinearGradient(0, FH, 0, 0); stops.forEach(([k, col]) => g.addColorStop(k, col)); c.fillStyle = g; c.fillRect(L, 0, FW, FH); };
  const glow = (c, x, y, r, col, a) => { const g = c.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, rgba(col, a)); g.addColorStop(1, rgba(col, 0)); c.fillStyle = g; c.beginPath(); c.arc(x, y, r, 0, TAU); c.fill(); };
  const disc = (c, x, y, r, col) => { c.fillStyle = col; c.beginPath(); c.arc(x, y, r, 0, TAU); c.fill(); };
  const stars = (c, r, n, y0, y1, big = 0) => {
    for (let k = 0; k < n; k++) disc(c, r.range(L, R), r.range(y0, y1), r.range(0.012, 0.045), `rgba(255,248,230,${r.range(0.3, 0.95)})`);
    for (let k = 0; k < big; k++) { const x = r.range(L, R), y = r.range(y0 + 1, y1), s = r.range(0.12, 0.22); glow(c, x, y, s * 1.6, '#fff4dc', 0.5); c.strokeStyle = 'rgba(255,248,230,0.8)'; c.lineWidth = 0.018; c.beginPath(); c.moveTo(x - s, y); c.lineTo(x + s, y); c.moveTo(x, y - s); c.lineTo(x, y + s); c.stroke(); }
  };
  const cloud = (c, r, x, y, w, col) => { c.fillStyle = col; for (let m = 0; m < 7; m++) { c.beginPath(); c.ellipse(x + r.range(-w / 2, w / 2), y + r.range(-0.1, 0.12), r.range(w * 0.18, w * 0.36), r.range(0.13, 0.26), 0, 0, TAU); c.fill(); } };
  const birds = (c, r, n, x0, x1, y0, y1, col) => { c.strokeStyle = col; c.lineWidth = 0.03; c.lineCap = 'round'; for (let k = 0; k < n; k++) { const x = r.range(x0, x1), y = r.range(y0, y1), s = r.range(0.1, 0.18); c.beginPath(); c.moveTo(x - s, y + s * 0.4); c.quadraticCurveTo(x - s * 0.4, y + s * 0.5, x, y); c.quadraticCurveTo(x + s * 0.4, y + s * 0.5, x + s, y + s * 0.4); c.stroke(); } };
  const silhouette = (c, fn, col, base = 0) => { c.fillStyle = col; c.beginPath(); c.moveTo(L, base); for (let x = L; x <= R + 0.01; x += 0.05) c.lineTo(x, fn(x)); c.lineTo(R, base); c.closePath(); c.fill(); };
  // ---- card helpers (items for cutout())
  const xs = (n) => Array.from({ length: n + 1 }, (_, k) => X0 + (X1 - X0) * k / n);
  const ground = (fn, fill, ink = 0.011, n = 60) => ({ pts: [[X0, 0], ...xs(n).map((x) => [x, fn(x)]), [X1, 0]], fill, ink });
  const paint = (draw) => ({ draw });
  const pine = (x, y, w, hgt, fill, snow) => {   // a stacked-triangle fir (one outline) + optional snow on the tiers
    const tiers = 4, pts = [[x - 0.05 * w, y], [x + 0.05 * w, y]], tw = (k) => w * (1 - k / (tiers + 0.6)) / 2;
    const right = [], left = [];
    for (let k = 0; k < tiers; k++) { const yb = y + hgt * (0.12 + 0.2 * k), yt = y + hgt * (0.12 + 0.2 * (k + 1)); right.push([x + tw(k), yb], [x + tw(k + 1) * 0.45, yt]); left.unshift([x - tw(k + 1) * 0.45, yt], [x - tw(k), yb]); }
    const out = [{ pts: [pts[1], [x + 0.05 * w, y + hgt * 0.12], ...right, [x, y + hgt], ...left, [x - 0.05 * w, y + hgt * 0.12], pts[0]], fill }];
    if (snow) for (let k = 0; k < tiers; k++) { const yb = y + hgt * (0.12 + 0.2 * k) + hgt * 0.03; out.push({ pts: [[x - tw(k) * 0.8, yb], [x + tw(k) * 0.8, yb], [x + tw(k + 1) * 0.35, yb + hgt * 0.1], [x - tw(k + 1) * 0.35, yb + hgt * 0.1]], fill: '#f4f8ff', cut: false, ink: 0 }); }
    return out;
  };

  const ENV = {};
  // ------------------------------------------------------------------ SPACE: nebula, ringed planet, moon ground, a rocket
  ENV.space = {
    light: '#8f7dff',
    back: (i) => (c) => {
      const r = K.rng(300 + i);
      sky(c, [[0, '#02030c'], [0.55, '#0c0b2c'], [1, '#22124a']]);
      for (let k = 0; k < 5; k++) glow(c, r.range(-2.8, 2.8), r.range(3.5, 10), r.range(1.6, 3.2), r.pick(['#7b3fe4', '#2ec4d6', '#e44f9c', '#4058ff']), r.range(0.14, 0.28));
      stars(c, r, 260, 1.2, FH, 7);
      const px = r.chance(0.5) ? 1.5 : -1.5, py = r.range(7.2, 8.6), pr = r.range(0.75, 1.0), pc = r.pick(['#e0a060', '#d9774f', '#7fb2e5', '#c9a6e8']);
      glow(c, px, py, pr * 1.9, pc, 0.25);
      c.save(); c.beginPath(); c.arc(px, py, pr, 0, TAU); c.clip();
      c.fillStyle = pc; c.fillRect(px - pr, py - pr, 2 * pr, 2 * pr);
      for (let b = -4; b <= 4; b++) { c.fillStyle = b % 2 ? rgba(darken(pc, 0.25), 0.5) : rgba(lighten(pc, 0.25), 0.4); c.fillRect(px - pr, py + b * pr * 0.2, 2 * pr, pr * 0.11); }
      const sh = c.createLinearGradient(px - pr, py + pr, px + pr, py - pr); sh.addColorStop(0, 'rgba(0,0,10,0.75)'); sh.addColorStop(0.55, 'rgba(0,0,10,0)'); c.fillStyle = sh; c.fillRect(px - pr, py - pr, 2 * pr, 2 * pr);
      c.restore();
      c.strokeStyle = rgba(lighten(pc, 0.35), 0.85); c.lineWidth = 0.07; c.beginPath(); c.ellipse(px, py, pr * 1.75, pr * 0.42, 0.3, 0, TAU); c.stroke();
      const mx = -px * 0.9, my = r.range(5.0, 6.2); disc(c, mx, my, 0.36, '#c9cbd6'); [[0.1, 0.08, 0.08], [-0.12, -0.05, 0.06], [0.05, -0.15, 0.05]].forEach(([dx, dy, s]) => disc(c, mx + dx, my + dy, s, '#a7aab8'));
      silhouette(c, (x) => 1.4 + 0.5 * nz.n2(x * 0.5 + i, 3), '#272a44');
    },
    far: (i) => {
      const f = (x) => 1.0 + 0.35 * nz.n2(x * 0.6 + i * 2.3, 11) + 0.15 * Math.sin(x * 1.3 + i);
      return [ground(f, '#4f5573'), paint((c) => { const r = K.rng(320 + i); for (let k = 0; k < 9; k++) { const x = r.range(-3.6, 3.6), y = r.range(0.2, f(x) - 0.25); c.fillStyle = 'rgba(20,22,40,0.45)'; c.beginPath(); c.ellipse(x, y, r.range(0.15, 0.4), r.range(0.05, 0.1), 0, 0, TAU); c.fill(); } })];
    },
    near: (i) => {
      const s = i % 2 ? 1 : -1, x = 3.05 * s, it = [ground((x) => 0.4 + 0.12 * nz.n2(x * 1.4 + i, 17), '#8b90a8')];
      it.push({ pts: [[x - 0.32, 0.5], [x - 0.32, 2.6], [x - 0.2, 3.1], [x, 3.45], [x + 0.2, 3.1], [x + 0.32, 2.6], [x + 0.32, 0.5]], fill: '#e8e6e0' });   // rocket body
      for (const d of [-1, 1]) it.push({ pts: [[x + d * 0.3, 0.5], [x + d * 0.62, 0.15], [x + d * 0.62, 0.55], [x + d * 0.3, 1.25]], fill: '#d8433b' });   // fins
      it.push({ pts: ell(x, 2.15, 0.16, 0.16, 18), fill: '#6fd0ff', cut: false }, { pts: [[x - 0.2, 3.1], [x, 3.45], [x + 0.2, 3.1]], fill: '#d8433b', cut: false });
      for (let k = 0; k < 4; k++) it.push({ pts: round(ell(-s * (1.2 + k * 0.7), 0.42, 0.16 + 0.05 * (k % 2), 0.12, 8), 1), fill: '#6c7088' });
      return it;
    },
  };
  // ------------------------------------------------------------------ OCEAN: sunset over the sea, a sail, a lighthouse
  ENV.ocean = {
    light: '#6fc4ff',
    back: (i) => (c) => {
      const r = K.rng(400 + i), sunX = r.range(-1.2, 1.2), hz = 2.5;
      sky(c, [[0, '#1d2a66'], [0.45, '#7a4f9a'], [0.68, '#ff8a5c'], [0.8, '#ffc97a'], [1, '#ffe2a6']]);
      for (let k = 0; k < 5; k++) cloud(c, r, r.range(-2.8, 2.8), r.range(5, 9.5), r.range(1.2, 2.2), `rgba(255,${(170 + r() * 50) | 0},${(150 + r() * 40) | 0},0.35)`);
      glow(c, sunX, hz + 0.3, 2.6, '#ffd27a', 0.45); disc(c, sunX, hz + 0.45, 0.75, '#fff0b8');
      const g = c.createLinearGradient(0, hz, 0, 0); g.addColorStop(0, '#2c5f9e'); g.addColorStop(1, '#0d2448'); c.fillStyle = g; c.fillRect(L, 0, FW, hz);
      for (let k = 0; k < 60; k++) { const y = r.range(0.4, hz - 0.05), w = r.range(0.1, 0.5) * (1 - 0.6 * (hz - y) / hz); c.fillStyle = `rgba(255,214,140,${r.range(0.25, 0.7)})`; c.fillRect(sunX + r.range(-0.6, 0.6) * (1.2 - y / hz) - w / 2, y, w, 0.035); }
      birds(c, r, 4, -2.5, 2.5, 5.5, 7.5, 'rgba(40,20,40,0.7)');
    },
    far: (i) => {
      const f = (x) => 1.25 + 0.1 * Math.sin(x * 3.1 + i) + 0.06 * Math.sin(x * 7.3);
      const it = [ground(f, '#285b98', 0.008, 90)], bx = (i % 2 ? 1.6 : -1.6), by = f(bx) - 0.05;
      it.push({ pts: [[bx - 0.55, by + 0.2], [bx + 0.6, by + 0.2], [bx + 0.4, by - 0.05], [bx - 0.4, by - 0.05]], fill: '#7a5330' });
      it.push({ pts: [[bx, by + 0.22], [bx, by + 1.5], [bx + 0.5, by + 0.3]], fill: '#f4ecd6' }, { pts: [[bx - 0.06, by + 0.22], [bx - 0.06, by + 1.2], [bx - 0.42, by + 0.3]], fill: '#e8dcc0' });
      return it;
    },
    near: (i) => {
      const f = (x) => 0.55 + 0.16 * Math.abs(Math.sin(x * 2.2 + i * 1.7)) + 0.05 * Math.sin(x * 6.1);
      const s = i % 2 ? -1 : 1, x = 3.0 * s, it = [ground(f, '#163b6c', 0.011, 120)];
      it.push(paint((c) => { c.strokeStyle = 'rgba(240,250,255,0.85)'; c.lineWidth = 0.05; c.lineCap = 'round'; for (let k = 0; k < 7; k++) { const x0 = -3.4 + k * 1.0 + 0.3 * (i % 2); c.beginPath(); for (let u = 0; u <= 1.001; u += 0.1) { const xx = x0 + u * 0.6; c[u ? 'lineTo' : 'moveTo'](xx, f(xx) - 0.05); } c.stroke(); } }));
      it.push({ pts: [[x - 0.4, 0.4], [x - 0.25, 3.7], [x + 0.25, 3.7], [x + 0.4, 0.4]], fill: '#f4ecd6' });   // lighthouse
      it.push({ pts: [[x - 0.32, 1.4], [x - 0.29, 2.0], [x + 0.29, 2.0], [x + 0.32, 1.4]], fill: '#d8433b', cut: false }, { pts: [[x - 0.27, 2.7], [x - 0.26, 3.2], [x + 0.26, 3.2], [x + 0.27, 2.7]], fill: '#d8433b', cut: false });
      it.push({ pts: rect(x - 0.3, 3.7, x + 0.3, 4.15), fill: '#fff1a8' }, { pts: [[x - 0.36, 4.15], [x, 4.55], [x + 0.36, 4.15]], fill: '#2a1c12' });
      return it;
    },
  };
  // ------------------------------------------------------------------ CITY: dusk skyline with lit windows, street lamps
  const skyline = (seed, base, lo, hi, wmin, wmax) => { const r = K.rng(seed), out = [[X0, 0]]; let x = X0; while (x < X1) { const w = r.range(wmin, wmax), hgt = base + r.range(lo, hi); out.push([x, hgt], [x + w, hgt]); x += w; } out.push([X1, out[out.length - 1][1]], [X1, 0]); return out; };
  ENV.city = {
    light: '#ff9a6a',
    back: (i) => (c) => {
      const r = K.rng(500 + i);
      sky(c, [[0, '#0d1030'], [0.45, '#3b2a6b'], [0.78, '#e8705c'], [1, '#ffb76b']]);
      stars(c, r, 60, 6, FH);
      const mx = r.range(-2, 2); glow(c, mx, 8.2, 1.2, '#fff2d0', 0.3); disc(c, mx, 8.2, 0.42, '#fff2d0');
      const sk = skyline(510 + i, 1.4, 0.4, 2.6, 0.35, 0.8);
      c.fillStyle = '#3a2756'; c.beginPath(); sk.forEach(([x, y], k) => c[k ? 'lineTo' : 'moveTo'](x, y)); c.closePath(); c.fill();
      for (let k = 0; k < 160; k++) { const x = r.range(L, R), y = r.range(0.3, 3.6); c.fillStyle = `rgba(255,214,140,${r.range(0.15, 0.5)})`; c.fillRect(x, y, 0.06, 0.08); }
    },
    far: (i) => {
      const sk = skyline(520 + i, 1.2, 0.6, 3.0, 0.5, 1.0);
      return [{ pts: sk, fill: '#1f1a3a', ink: 0.008 }, paint((c) => {
        const r = K.rng(530 + i);
        for (let k = 1; k < sk.length - 2; k += 2) { const [xa, ht] = sk[k], xb = sk[k + 1][0]; for (let y = 0.4; y < ht - 0.25; y += 0.32) for (let x = xa + 0.1; x < xb - 0.12; x += 0.2) if (r.chance(0.45)) { c.fillStyle = r.chance(0.8) ? '#ffd27a' : '#9fe3ff'; c.fillRect(x, y, 0.09, 0.15); } }
      })];
    },
    near: (i) => {
      const it = [{ pts: rect(X0, 0, X1, 0.32), fill: '#2b2b33' }];
      it.push(paint((c) => { c.fillStyle = '#e8e2c8'; for (let x = -3.5; x < 3.6; x += 0.8) c.fillRect(x, 0.15, 0.4, 0.04); }));
      for (const s of [-1, 1]) {
        const x = s * 3.05;
        it.push({ pts: [[x - 0.06, 0.3], [x - 0.06, 3.2], [x - s * 0.5, 3.45], [x - s * 0.5, 3.33], [x + 0.06, 3.12], [x + 0.06, 0.3]], fill: '#22232b' });
        it.push({ pts: [[x - s * 0.62, 3.33], [x - s * 0.38, 3.33], [x - s * 0.44, 3.15], [x - s * 0.56, 3.15]], fill: '#fff1a8' });
        it.push(paint((c) => glow(c, x - s * 0.5, 3.15, 0.7, '#ffd27a', 0.35)));
      }
      return it;
    },
  };
  // ------------------------------------------------------------------ DESERT / WILD WEST / GOLD RUSH: mesas, dunes, cacti
  const cactus = (x, y, hgt, fill) => [{ pts: round([[x - 0.13, y], [x - 0.13, y + hgt], [x + 0.13, y + hgt], [x + 0.13, y]], 1), fill },
    { pts: round([[x - 0.12, y + hgt * 0.4], [x - 0.48, y + hgt * 0.45], [x - 0.48, y + hgt * 0.8], [x - 0.3, y + hgt * 0.8], [x - 0.3, y + hgt * 0.58], [x - 0.12, y + hgt * 0.55]], 1), fill },
    { pts: round([[x + 0.12, y + hgt * 0.52], [x + 0.45, y + hgt * 0.56], [x + 0.45, y + hgt * 0.9], [x + 0.28, y + hgt * 0.9], [x + 0.28, y + hgt * 0.68], [x + 0.12, y + hgt * 0.66]], 1), fill }];
  ENV.desert = {
    light: '#ffb45a',
    back: (i) => (c) => {
      const r = K.rng(600 + i), sx = r.range(-1.6, 1.6);
      sky(c, [[0, '#4a2466'], [0.4, '#d65a4a'], [0.72, '#f7a752'], [1, '#fde0a0']]);
      glow(c, sx, 3.6, 3.0, '#ffe08a', 0.5); disc(c, sx, 3.6, 1.0, '#fff1b8');
      for (let k = 0; k < 3; k++) cloud(c, r, r.range(-2.6, 2.6), r.range(6.5, 9.5), r.range(1.4, 2.4), 'rgba(255,190,150,0.3)');
      birds(c, r, 3, -2.5, 2.5, 5.5, 7.2, 'rgba(60,20,30,0.7)');
      silhouette(c, (x) => { const m = Math.abs(((x + 3.7 + i) % 2.6) - 1.3); return 1.3 + (m < 0.7 ? 0.9 : Math.max(0, 0.9 - (m - 0.7) * 2.5)); }, 'rgba(160,70,70,0.55)');
    },
    far: (i) => {
      const r = K.rng(610 + i), pts = [[X0, 0], [X0, 0.9]]; let x = X0;
      while (x < X1) { const w = r.range(0.9, 1.6), hgt = r.chance(0.6) ? r.range(1.6, 2.6) : 0.9; pts.push([x + 0.25, hgt], [x + w - 0.25, hgt], [x + w, 0.9]); x += w; }
      pts.push([X1, 0.9], [X1, 0]);
      return [{ pts, fill: '#a2462f' }, paint((c) => { c.strokeStyle = 'rgba(70,20,10,0.35)'; c.lineWidth = 0.03; for (let y = 1.1; y < 2.6; y += 0.28) { c.beginPath(); c.moveTo(L, y); c.lineTo(R, y); c.stroke(); } })];
    },
    near: (i) => {
      const s = i % 2 ? 1 : -1, it = [ground((x) => 0.5 + 0.22 * Math.sin(x * 0.9 + i) + 0.08 * Math.sin(x * 2.3), '#e0a35a')];
      it.push(...cactus(3.0 * s, 0.4, 2.6, '#3f7a3a'), ...cactus(-3.15 * s, 0.4, 1.5, '#4c8a40'));
      it.push({ pts: round(ell(-1.6 * s, 0.52, 0.32, 0.2, 10), 1), fill: '#9a6a3a' });
      return it;
    },
  };
  // ------------------------------------------------------------------ FOREST: misty teal dusk, rows of firs, big trees
  ENV.forest = {
    light: '#8be0a0',
    back: (i) => (c) => {
      const r = K.rng(700 + i);
      sky(c, [[0, '#0e2236'], [0.5, '#245a64'], [0.85, '#8fc7a4'], [1, '#d6ecc0']]);
      stars(c, r, 40, 7, FH);
      const mx = r.range(-2, 2); glow(c, mx, 8.4, 1.3, '#f4f8d8', 0.35); disc(c, mx, 8.4, 0.45, '#f4f8d8');
      c.fillStyle = 'rgba(30,80,80,0.6)';
      for (let x = L - 0.2; x < R + 0.3; x += 0.32) { const hgt = 2.2 + 0.8 * nz.n2(x * 0.7 + i, 5); c.beginPath(); c.moveTo(x - 0.24, 1.0); c.lineTo(x, 1.0 + hgt); c.lineTo(x + 0.24, 1.0); c.fill(); }
      c.fillStyle = 'rgba(30,80,80,0.6)'; c.fillRect(L, 0, FW, 1.05);
      const mist = c.createLinearGradient(0, 2.4, 0, 0.8); mist.addColorStop(0, 'rgba(214,236,200,0)'); mist.addColorStop(1, 'rgba(214,236,200,0.35)'); c.fillStyle = mist; c.fillRect(L, 0.8, FW, 1.6);
    },
    far: (i) => {
      const r = K.rng(710 + i), it = [{ pts: rect(X0, 0, X1, 0.95), fill: '#1d4a3a', ink: 0.008 }];
      for (let x = X0 + 0.2; x < X1; x += r.range(0.45, 0.7)) it.push(...pine(x, 0.6, r.range(0.7, 1.0), r.range(2.0, 3.3), r.chance(0.5) ? '#1d4a3a' : '#245640'));
      return it;
    },
    near: (i) => {
      const r = K.rng(720 + i), it = [ground((x) => 0.45 + 0.1 * nz.n2(x * 1.3 + i, 9), '#2f6a3a')];
      for (const s of [-1, 1]) {
        const x = s * (3.05 + 0.1 * r());
        it.push({ pts: [[x - 0.2, 0.3], [x - 0.14, 2.6], [x + 0.14, 2.6], [x + 0.2, 0.3]], fill: '#5a3a22' });
        it.push({ pts: round([[x - 0.95, 2.2], [x - 0.6, 3.5], [x, 4.1], [x + 0.65, 3.5], [x + 0.95, 2.3], [x + 0.3, 1.9], [x - 0.4, 1.9]], 3), fill: '#2a6a3c' });
      }
      for (let k = 0; k < 3; k++) { const bx = r.range(-1.9, 1.9); it.push({ pts: round([[bx - 0.4, 0.4], [bx - 0.3, 0.8], [bx, 0.95], [bx + 0.32, 0.78], [bx + 0.42, 0.4]], 2), fill: '#3b7d44' }); }
      return it;
    },
  };
  // ------------------------------------------------------------------ LAB: tiled wall, blackboard, shelves, bench of glassware
  const flask = (x, y, s, liquid) => [{ pts: [[x - 0.08 * s, y + 0.75 * s], [x - 0.08 * s, y + 0.45 * s], [x - 0.36 * s, y], [x + 0.36 * s, y], [x + 0.08 * s, y + 0.45 * s], [x + 0.08 * s, y + 0.75 * s]], fill: '#cfe8f0' },
    { pts: [[x - 0.25 * s, y + 0.15 * s], [x - 0.33 * s, y + 0.02 * s], [x + 0.33 * s, y + 0.02 * s], [x + 0.25 * s, y + 0.15 * s]].concat([[x + 0.2 * s, y + 0.22 * s], [x - 0.2 * s, y + 0.22 * s]]), fill: liquid, cut: false, ink: 0 }];
  ENV.lab = {
    light: '#9fe8ff',
    back: (i) => (c) => {
      const r = K.rng(800 + i);
      sky(c, [[0, '#1a2433'], [0.6, '#2b3b50'], [1, '#3a4d63']]);
      c.strokeStyle = 'rgba(255,255,255,0.06)'; c.lineWidth = 0.02;
      for (let x = L; x < R; x += 0.5) { c.beginPath(); c.moveTo(x, 0); c.lineTo(x, FH); c.stroke(); }
      for (let y = 0; y < FH; y += 0.5) { c.beginPath(); c.moveTo(L, y); c.lineTo(R, y); c.stroke(); }
      const bx = i % 2 ? -0.6 : -2.9;
      c.fillStyle = '#5a3a22'; c.fillRect(bx - 0.08, 3.9, 3.66, 3.52); c.fillStyle = '#1f3a2c'; c.fillRect(bx, 3.98, 3.5, 3.36);
      const chalk = 'rgba(240,240,230,0.82)';
      label(c, r.pick(['E = mc²', 'H₂O', 'F = ma', 'DNA', 'C₆H₁₂O₆']), bx + 1.75, 6.7, 0.55, '500 100px "Oswald"', chalk);
      c.strokeStyle = chalk; c.lineWidth = 0.025;
      for (let k = 0; k < 3; k++) { c.beginPath(); const y = 5.9 - k * 0.45; c.moveTo(bx + 0.3, y); for (let u = 0; u < 1; u += 0.05) c.lineTo(bx + 0.3 + u * r.range(2.0, 2.9), y + 0.06 * Math.sin(u * 40 + k)); c.stroke(); }
      c.beginPath(); c.arc(bx + 2.8, 4.7, 0.35, 0, TAU); c.stroke(); c.beginPath(); c.ellipse(bx + 2.8, 4.7, 0.6, 0.18, 0.4, 0, TAU); c.stroke();
      const sx = i % 2 ? -3.4 : 1.4;
      for (const sy of [5.0, 6.6, 8.2]) {
        c.fillStyle = '#6b4a2e'; c.fillRect(sx, sy, 2.0, 0.08);
        for (let k = 0; k < 5; k++) { const x = sx + 0.2 + k * 0.38, hgt = r.range(0.35, 0.7), col = r.pick(['#5dff9a', '#ff6a9a', '#ffd24a', '#6fd0ff', '#c9a0ff']); c.fillStyle = 'rgba(210,235,245,0.55)'; c.fillRect(x - 0.1, sy + 0.08, 0.2, hgt); c.fillStyle = rgba(col, 0.8); c.fillRect(x - 0.1, sy + 0.08, 0.2, hgt * 0.55); }
      }
    },
    far: (i) => {
      const it = [{ pts: rect(X0, 1.3, X1, 1.48), fill: '#4a5262' }, { pts: rect(X0 + 0.3, 0, X1 - 0.3, 1.3), fill: '#2f3644' }];
      it.push(paint((c) => { c.strokeStyle = 'rgba(0,0,0,0.35)'; c.lineWidth = 0.025; for (let x = -3.2; x < 3.5; x += 1.1) c.strokeRect(x, 0.15, 1.0, 1.05); }));
      const r = K.rng(810 + i);
      for (let x = -3.2; x < 3.4; x += r.range(0.55, 0.9)) it.push(...flask(x, 1.48, r.range(0.55, 0.85), r.pick(['#5dff9a', '#ff6a9a', '#ffd24a', '#6fd0ff'])));
      return it;
    },
    near: (i) => {
      const s = i % 2 ? 1 : -1, it = [{ pts: rect(X0, 0, X1, 0.3), fill: '#c9ced8' }];
      it.push(...flask(3.0 * s, 0.3, 2.4, '#5dff9a'));
      it.push(paint((c) => { const r = K.rng(830 + i); for (let k = 0; k < 8; k++) { c.strokeStyle = 'rgba(255,255,255,0.7)'; c.lineWidth = 0.02; c.beginPath(); c.arc(3.0 * s + r.range(-0.4, 0.4), r.range(0.45, 1.0), r.range(0.03, 0.07), 0, TAU); c.stroke(); } }));
      it.push({ pts: rect(-3.2 * s - 0.3, 0.3, -3.2 * s + 0.3, 1.2), fill: '#5c6676' }, { pts: round(rect(-3.2 * s - 0.45, 1.2, -3.2 * s + 0.45, 1.36), 1), fill: '#3a4250' });
      return it;
    },
  };
  // ------------------------------------------------------------------ ANCIENT: golden sky, pyramids, temple columns
  const column = (x, y, hgt, broken) => {
    const it = [{ pts: rect(x - 0.36, y, x + 0.36, y + 0.18), fill: '#e2cfa4' }];
    const top = broken ? [[x - 0.26, y + hgt * 0.6], [x - 0.05, y + hgt * 0.68], [x + 0.08, y + hgt * 0.58], [x + 0.26, y + hgt * 0.64]] : [[x - 0.26, y + hgt], [x + 0.26, y + hgt]];
    it.push({ pts: [[x - 0.26, y + 0.18], [x + 0.26, y + 0.18], ...top.slice().reverse()], fill: '#eadcb8' });
    if (!broken) it.push({ pts: rect(x - 0.4, y + hgt, x + 0.4, y + hgt + 0.2), fill: '#e2cfa4' });
    it.push(paint((c) => { c.strokeStyle = 'rgba(120,90,50,0.45)'; c.lineWidth = 0.02; for (let k = -2; k <= 2; k++) { c.beginPath(); c.moveTo(x + k * 0.1, y + 0.22); c.lineTo(x + k * 0.1, y + (broken ? hgt * 0.56 : hgt - 0.04)); c.stroke(); } }));
    return it;
  };
  ENV.ancient = {
    light: '#ffd28a',
    back: (i) => (c) => {
      const r = K.rng(900 + i);
      sky(c, [[0, '#d98a45'], [0.55, '#f2c27a'], [1, '#fbe6b4']]);
      glow(c, 1.8 * (i % 2 ? -1 : 1), 8.3, 1.6, '#fff4cc', 0.5); disc(c, 1.8 * (i % 2 ? -1 : 1), 8.3, 0.6, '#fff8de');
      for (let k = 0; k < 3; k++) cloud(c, r, r.range(-2.6, 2.6), r.range(6, 9.6), r.range(1.4, 2.4), 'rgba(255,240,210,0.4)');
      birds(c, r, 4, -2.5, 2.5, 5.5, 7.5, 'rgba(90,50,20,0.6)');
      c.fillStyle = 'rgba(200,140,80,0.55)';
      for (const [x, w, hgt] of [[-2.2, 2.0, 1.4], [0.6, 2.8, 2.0], [2.8, 1.4, 1.0]]) { c.beginPath(); c.moveTo(x - w / 2, 1.2); c.lineTo(x, 1.2 + hgt); c.lineTo(x + w / 2, 1.2); c.fill(); }
      c.fillRect(L, 0, FW, 1.25);
    },
    far: (i) => {
      const s = i % 2 ? 1 : -1, it = [{ pts: rect(X0, 0, X1, 0.75), fill: '#d9a862', ink: 0.008 }];
      for (const [x, w, hgt] of [[-1.3 * s, 3.4, 2.6], [1.7 * s, 2.0, 1.6]]) {
        it.push({ pts: [[x - w / 2, 0.7], [x, 0.7 + hgt], [x + w / 2, 0.7]], fill: '#c98a45' });
        it.push({ pts: [[x, 0.7 + hgt], [x + w / 2, 0.7], [x + w * 0.1, 0.7]], fill: '#a86a32', cut: false, ink: 0 });
        it.push(paint((c) => { c.strokeStyle = 'rgba(90,50,20,0.3)'; c.lineWidth = 0.015; for (let k = 1; k < 9; k++) { const y = 0.7 + hgt * k / 9, hw = w / 2 * (1 - k / 9); c.beginPath(); c.moveTo(x - hw, y); c.lineTo(x + hw, y); c.stroke(); } }));
      }
      return it;
    },
    near: (i) => {
      const s = i % 2 ? 1 : -1, it = [ground((x) => 0.42 + 0.12 * Math.sin(x * 1.1 + i), '#e8c98a')];
      it.push(...column(3.05 * s, 0.35, 4.2, false), ...column(-3.1 * s, 0.35, 3.2, true));
      it.push({ pts: round(rect(-2.3 * s - 0.45, 0.35, -2.3 * s + 0.35, 0.7), 1), fill: '#e2cfa4' });
      return it;
    },
  };
  // ------------------------------------------------------------------ MOUNTAINS: blue sky, snowy peaks, snowy firs
  ENV.mountains = {
    light: '#bfe0ff',
    back: (i) => (c) => {
      const r = K.rng(1000 + i);
      sky(c, [[0, '#2a64ad'], [0.6, '#7fb6e6'], [1, '#dcefff']]);
      glow(c, -1.8 * (i % 2 ? -1 : 1), 8.6, 1.6, '#ffffff', 0.5); disc(c, -1.8 * (i % 2 ? -1 : 1), 8.6, 0.55, '#fffbe8');
      for (let k = 0; k < 5; k++) cloud(c, r, r.range(-2.8, 2.8), r.range(5.5, 9.8), r.range(1.2, 2.4), 'rgba(255,255,255,0.55)');
      silhouette(c, (x) => 2.4 + 1.1 * Math.abs(nz.n2(x * 0.55 + i * 1.9, 21)) + 0.6 * Math.abs(Math.sin(x * 1.2 + i)), 'rgba(140,175,210,0.8)');
    },
    far: (i) => {
      const r = K.rng(1010 + i), pts = [[X0, 0], [X0, 1.2]]; let x = X0;
      const peaks = [];
      while (x < X1) { const w = r.range(1.0, 1.8), hgt = r.range(2.6, 4.4); peaks.push([x + w / 2, hgt, w]); pts.push([x + w * 0.5, hgt], [x + w, r.range(1.3, 1.9)]); x += w; }
      pts.push([X1, 1.2], [X1, 0]);
      const it = [{ pts, fill: '#5c6f8c' }];
      for (const [px, hgt, w] of peaks) { const d = 0.75, k = d / (hgt - 1.6); it.push({ pts: [[px - w * 0.5 * k, hgt - d], [px, hgt], [px + w * 0.5 * k, hgt - d], [px + w * 0.15 * k, hgt - d * 0.75], [px - w * 0.1 * k, hgt - d * 0.9]], fill: '#f4f8ff', cut: false, ink: 0 }); }
      return it;
    },
    near: (i) => {
      const s = i % 2 ? 1 : -1, it = [ground((x) => 0.45 + 0.12 * nz.n2(x * 1.2 + i, 13), '#e8f0fa')];
      it.push(...pine(3.05 * s, 0.3, 1.5, 3.8, '#24503e', true), ...pine(-3.15 * s, 0.3, 1.1, 2.6, '#2b5d46', true));
      return it;
    },
  };

  // ------------------------------------------------------------------ which environment each scene gets
  // Older jobs carry no "env": take the scene's commonest beat topic icon (planet -> space, drop -> ocean, ...).
  const ICON_ENV = { planet: 'space', star: 'space', atom: 'lab', heart: 'lab', drop: 'ocean', wave: 'ocean', leaf: 'forest', mountain: 'mountains', clock: 'ancient', bolt: 'city', eye: 'city' };
  const iconsOf = (s) => [s.icon, ...(s.beats || []).map((b) => b.icon)].filter(Boolean);
  const top = (arr) => { const n = {}; arr.forEach((a) => (n[a] = (n[a] || 0) + 1)); return Object.keys(n).sort((a, b) => n[b] - n[a])[0]; };
  const videoEnv = top(SC.flatMap(iconsOf).map((ic) => ICON_ENV[ic]).filter(Boolean));
  const names = SC.map((s) => {
    if (s.env && (ENV[s.env] || s.env === 'stage')) return s.env;
    return top((s.beats || []).map((b) => ICON_ENV[b.icon]).filter(Boolean)) || ICON_ENV[s.icon] || videoEnv || 'stage';
  });
  return { names, of: (i) => (names[i] === 'stage' ? null : Object.assign({ name: names[i] }, ENV[names[i]])), list: Object.keys(ENV) };
};
