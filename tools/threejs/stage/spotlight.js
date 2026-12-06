// Spotlight Stage for the pipeline: the "toy theatre at night" look (stage kit + lamp/beam/curtain/cut-out code from the
// reference style), staging whatever the job contains. Content comes from window.JOB (the storyboard scenes, palette and
// word timings), so nothing is written per video. Portrait 1080x1920: the opening is narrow and tall.
(function () {
  const JOB = window.JOB, SC = JOB.scenes, WORDS = JOB.words || [], D = JOB.duration_s || SC[SC.length - 1].end_s;
  registerStyle({
    id: 'pipeline-stage', name: 'Spotlight Stage', duration: D,
    fonts: ['500 100px "Oswald"', '700 100px "Oswald"', '800 100px "Playfair Display"'],
    render: { samples: 8, shutter: 0.4, tone: 'filmic', exposure: 1.0, bloom: 0.3, bloomThreshold: 1.3, vignette: 0.4, grain: 0.014, fov: 40, background: '#010102' },
    build(S) {
      const { THREE, K, scene, camera } = S;
      const TAU = Math.PI * 2;
      const add = (geo, mat, pos, parent = scene, cast = true) => { const m = new THREE.Mesh(geo, mat); if (pos) m.position.set(pos[0], pos[1], pos[2]); m.castShadow = cast; m.receiveShadow = true; parent.add(m); return m; };
      // the stage (world units: the opening is 5.6 wide and tall, for a vertical picture)
      const CURTAIN_Z = 0.15, CURTAIN_TOP = 14, WING_X = 4.6, OPEN_X = 2.8, HEM_Y = 9.0, BACK_Z = -4.4;
      const Z = { sky: -3.0, far: -2.5, wind: -2.3, wall: -2.1, hang: -1.9, mid: -1.85, men: -1.6, actor: -0.5, frame: -1.45, bench: -1.3, flyer: -1.2, front: -0.8, easel: 0.75 };
      // ------------------------------------------------------------ two things every beam needs to know about the scene
      const HAZE_GAIN = 0.4;   // how thick the air is: one number for all beams
      const gateU = { value: new THREE.Vector3(CURTAIN_Z, OPEN_X, HEM_Y) };   // the proscenium: z of the curtain line, half width of the opening, height of the valance hem
      // Depth pre-pass: just before the beams are drawn, the solid scene is drawn once more into a depth texture from
      // the very same camera, so a beam can stop at the first surface in front of it instead of glowing through it.
      // (An invisible mesh that sorts ahead of the beams triggers it, the way three's Reflector renders its mirror.)
      const depthRT = new THREE.WebGLRenderTarget(S.W, S.H, { depthTexture: new THREE.DepthTexture(S.W, S.H), minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
      const pre = { tDepth: { value: depthRT.depthTexture }, uProjInv: { value: new THREE.Matrix4() }, uRes: { value: new THREE.Vector2(S.W, S.H) } };
      const depthOnly = new THREE.MeshBasicMaterial({ colorWrite: false, side: THREE.DoubleSide });
      const probe = new THREE.Mesh(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(9), 3)), new THREE.MeshBasicMaterial({ transparent: true, colorWrite: false, depthWrite: false, depthTest: false }));
      probe.frustumCulled = false; probe.renderOrder = 4; scene.add(probe);
      let inPre = false;
      probe.onBeforeRender = (renderer, sc, cam) => {
        if (inPre) return; inPre = true;
        const rt = renderer.getRenderTarget(), auto = renderer.shadowMap.autoUpdate, hide = [dust, probe, ...lamps.map((L) => L.beam)].filter((o) => o.visible);
        hide.forEach((o) => { o.visible = false; }); sc.overrideMaterial = depthOnly; renderer.shadowMap.autoUpdate = false;
        renderer.setRenderTarget(depthRT); renderer.clear(); renderer.render(sc, cam);
        sc.overrideMaterial = null; renderer.shadowMap.autoUpdate = auto; hide.forEach((o) => { o.visible = true; });
        renderer.setRenderTarget(rt); pre.uProjInv.value.copy(cam.projectionMatrix).invert();
        inPre = false;
      };

      // ------------------------------------------------------------ LAMPS: real light + visible beam, always in step
      // The beam is a cone mesh whose shader walks the camera ray through the cone and adds up the light scattered by
      // haze on the way. It uses the same apex, angle and soft edge as the THREE.SpotLight, so the lit pool on the
      // scenery is always exactly where the shaft ends.
      const BEAM_VS = 'varying vec3 vW; void main(){ vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }';
      const HAZE = `
        float h3(vec3 p){ p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
        float vn(vec3 x){ vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
          return mix(mix(mix(h3(i), h3(i + vec3(1,0,0)), f.x), mix(h3(i + vec3(0,1,0)), h3(i + vec3(1,1,0)), f.x), f.y),
                     mix(mix(h3(i + vec3(0,0,1)), h3(i + vec3(1,0,1)), f.x), mix(h3(i + vec3(0,1,1)), h3(i + vec3(1,1,1)), f.x), f.y), f.z); }
        // smoke that drifts slowly across the stage: thick and thin patches, never even
        float haze(vec3 p, float t){ return 0.45 + 0.85 * vn(p * 0.5 + vec3(0.11, -0.05, 0.07) * t) + 0.5 * vn(p * 1.5 + vec3(-0.16, 0.09, 0.12) * t); }
        // the proscenium stops light: a point on the far side of the curtain line from the lamp is lit only if the
        // straight line from the lamp to it passes through the opening (between the curtains, under the valance)
        uniform vec3 uGate;   // curtain z, half width of the opening, height of the valance hem
        float gate(vec3 p, vec3 apex){
          float a = apex.z - uGate.x, b = p.z - uGate.x; if (a * b >= 0.0) return 1.0;
          vec3 h = mix(apex, p, a / (a - b));
          return smoothstep(0.0, 0.2, uGate.y - abs(h.x)) * smoothstep(0.0, 0.2, uGate.z - h.y);
        }`;
      const BEAM_FS = `
        uniform vec3 uApex, uDir, uColor; uniform float uCosO, uCosI, uNear, uLen, uTime, uSeed, uWingX;
        uniform sampler2D tDepth; uniform mat4 uProjInv; uniform vec2 uRes;
        varying vec3 vW;
        ${HAZE}
        void main(){
          vec3 ro = cameraPosition, rd = normalize(vW - ro), co = ro - uApex;
          // where the view ray is inside the cone (apex uApex, axis uDir, half angle acos(uCosO))
          float dv = dot(rd, uDir), cv = dot(co, uDir), c2 = uCosO * uCosO;
          float a = dv * dv - c2, b = dv * cv - dot(rd, co) * c2, c = cv * cv - dot(co, co) * c2, disc = b * b - a * c;
          if (disc <= 0.0 || abs(a) < 1e-6) discard;
          float sq = sqrt(disc), tA = (-b - sq) / a, tB = (-b + sq) / a, t0, t1;
          if (a < 0.0) { t0 = tB; t1 = tA; if (cv + dv * 0.5 * (t0 + t1) < 0.0) discard; }   // crossing the cone: in through one side, out through the other
          else if (dv > 0.0) { t0 = max(tA, tB); t1 = 1e4; } else { t0 = -1e4; t1 = min(tA, tB); }   // looking along the cone: inside from one root onwards
          // the beam starts at the lens and ends at its length, the floor or the back wall
          float sN = (uNear - cv) / dv, sL = (uLen - cv) / dv;
          t0 = max(t0, min(sN, sL)); t1 = min(t1, max(sN, sL));
          float tf = (0.005 - ro.y) / rd.y; if (rd.y < 0.0) t1 = min(t1, tf); else t0 = max(t0, tf);
          // ...or at the first solid thing the camera sees along this ray (depth from the pre-pass above)
          vec2 suv = gl_FragCoord.xy / uRes;
          vec4 vp = uProjInv * vec4(suv * 2.0 - 1.0, texture2D(tDepth, suv).x * 2.0 - 1.0, 1.0);
          t1 = min(t1, length(vp.xyz / vp.w));
          t0 = max(t0, 0.0);
          if (t1 <= t0) discard;
          const int N = 26;
          float dt = (t1 - t0) / float(N), jit = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233)) + uSeed) * 43758.5453), sum = 0.0;
          for (int i = 0; i < N; i++) {
            vec3 p = ro + rd * (t0 + (float(i) + jit) * dt), q = p - uApex;
            float h = dot(q, uDir), ca = h / length(q);
            float edge = smoothstep(uCosO, uCosI, ca);                        // the same soft edge as the spot light
            float fall = pow(uNear / h, 1.5);                                 // light thins out as the cone widens
            float wing = (p.z < uGate.x && abs(p.x) > uWingX) ? 0.0 : 1.0;    // the wings swallow what leaves the stage
            sum += edge * fall * haze(p, uTime) * gate(p, uApex) * wing;
          }
          float fwd = 0.75 + 0.9 * pow(0.5 - 0.5 * dv, 2.0);                  // haze scatters more light forwards, towards a camera the lamp faces
          gl_FragColor = vec4(uColor * sum * dt * fwd, 1.0);
        }`;
      const unitCone = new THREE.ConeGeometry(1, 1, 56, 1, false); unitCone.translate(0, -0.5, 0); unitCone.rotateX(Math.PI);   // apex at the origin, opening along +Y
      const lamps = [], yAxis = new THREE.Vector3(0, 1, 0), dir = new THREE.Vector3(), tmp = new THREE.Vector3();

      // makeLamp({ pos, power (candela at full), angle, penumbra, lens (radius), haze (how strongly its beam shows),
      // dust, shadow, soft }) -> lamp.set(aim [x,y,z], level 0..1+, { color: [r,g,b] linear, angle, reach }) to be
      // called from update(t). reach: how far past the aim point the beam still shows (default: until it hits something).
      function makeLamp(o) {
        const L = { o, color: new THREE.Color('#ffffff'), level: 0, apex: new THREE.Vector3(), dir: new THREE.Vector3(0, -1, 0), cosO: 1, cosI: 1 };
        L.light = K.spot(S, { pos: o.pos, target: [0, 0, 0], power: 0, angle: o.angle, penumbra: o.penumbra, soft: o.soft == null ? 0.08 : o.soft, shadow: o.shadow !== false, mapSize: o.mapSize || 2048, near: 0.6, far: 40, bias: -0.0006 });
        L.uni = { uApex: { value: L.apex }, uDir: { value: L.dir }, uColor: { value: new THREE.Color() }, uCosO: { value: 1 }, uCosI: { value: 1 }, uNear: { value: 1 }, uLen: { value: 30 }, uTime: { value: 0 }, uSeed: { value: 0 }, uWingX: { value: WING_X + 0.4 }, uGate: gateU, tDepth: pre.tDepth, uProjInv: pre.uProjInv, uRes: pre.uRes };
        L.beam = new THREE.Mesh(unitCone, new THREE.ShaderMaterial({ vertexShader: BEAM_VS, fragmentShader: BEAM_FS, uniforms: L.uni, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false }));
        L.beam.frustumCulled = false; L.beam.renderOrder = 5; scene.add(L.beam);
        L.set = (aim, level, q = {}) => {
          const ang = q.angle == null ? o.angle : q.angle, lensR = o.lens || 0.14;
          if (q.color) L.color.setRGB(q.color[0], q.color[1], q.color[2]);
          dir.set(aim[0] - o.pos[0], aim[1] - o.pos[1], aim[2] - o.pos[2]).normalize();
          const near = lensR / Math.tan(ang);                                   // the cone's apex sits this far behind the lens
          L.apex.set(o.pos[0], o.pos[1], o.pos[2]).addScaledVector(dir, -near); L.dir.copy(dir); L.level = level;
          L.cosO = Math.cos(ang); L.cosI = Math.cos(ang * (1 - o.penumbra));
          L.light.position.copy(L.apex); L.light.target.position.set(aim[0], aim[1], aim[2]); L.light.angle = ang; L.light.color.copy(L.color); L.light.intensity = o.power * level;
          const u = L.uni; u.uCosO.value = L.cosO; u.uCosI.value = L.cosI; u.uNear.value = near;
          u.uColor.value.copy(L.color).multiplyScalar(level * (o.haze == null ? 1 : o.haze) * HAZE_GAIN);
          const len = q.reach == null ? 30 : tmp.set(aim[0], aim[1], aim[2]).sub(L.apex).length() + q.reach, r = len * Math.tan(ang) * 1.04;
          u.uLen.value = len;
          L.beam.position.copy(L.apex); L.beam.quaternion.setFromUnitVectors(yAxis, dir); L.beam.scale.set(r, len, r); L.beam.visible = level > 0.002;
        };
        lamps.push(L); return L;
      }
      // The rig: two follow spots and two washes out in the house, a top light over the stage, a special for the easel.
      const follow = makeLamp({ pos: [-5.5, 6.9, 12], power: 950, angle: 0.15, penumbra: 0.5, lens: 0.16, haze: 1.5, soft: 0.12 });
      const follow2 = makeLamp({ pos: [6, 6.6, 12], power: 1150, angle: 0.07, penumbra: 0.45, lens: 0.16, haze: 1.0, soft: 0.1 });
      const wash = [-1, 1].map((s) => makeLamp({ pos: [s * 5.6, 5.6, 10.5], power: 620, angle: 0.5, penumbra: 0.85, lens: 0.2, haze: 0.05, dust: 0.15, soft: 0.16, mapSize: 2048 }));
      const top = makeLamp({ pos: [0.3, 8.8, -0.35], power: 1300, angle: 0.17, penumbra: 0.6, lens: 0.14, haze: 2.4, soft: 0.06 });
      const cardLamp = makeLamp({ pos: [1.6, 6.4, 11], power: 760, angle: 0.15, penumbra: 0.45, lens: 0.14, haze: 0.1, dust: 0.3, soft: 0.1, mapSize: 1024 });
      // Horizon lights: a row of small lamps on the floor behind the last sand flat, shining up the sky cloth (a "ground row").
      const horizon = [-6, -3, 0, 3, 6].map((x) => { const l = new THREE.PointLight('#ffffff', 0, 8, 1.3); l.position.set(x, 0.9, Z.sky + 0.45); scene.add(l); return l; });

      // ------------------------------------------------------------ dust: specks that only show where a beam passes
      const NL = lamps.length, NDUST = 2400, dr = K.rng(7), dp = new Float32Array(NDUST * 3), ds = new Float32Array(NDUST * 4);
      for (let i = 0; i < NDUST; i++) { dp.set([dr.range(-6, 6), dr.range(0.1, 6.5), dr.range(-2.5, 6)], i * 3); ds.set([dr(), dr(), dr(), dr()], i * 4); }
      const dustGeo = new THREE.BufferGeometry(); dustGeo.setAttribute('position', new THREE.BufferAttribute(dp, 3)); dustGeo.setAttribute('aSeed', new THREE.BufferAttribute(ds, 4));
      const dustU = { uTime: { value: 0 }, uA: { value: lamps.map(() => new THREE.Vector3()) }, uD: { value: lamps.map(() => new THREE.Vector3()) }, uC: { value: lamps.map(() => new THREE.Color()) }, uK: { value: lamps.map(() => new THREE.Vector3()) }, uGate: gateU, uPx: { value: S.H / (2 * Math.tan(15 * Math.PI / 180)) } };
      const dust = new THREE.Points(dustGeo, new THREE.ShaderMaterial({
        uniforms: dustU, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false,
        vertexShader: `uniform float uTime, uPx; uniform vec3 uA[${NL}], uD[${NL}], uC[${NL}], uK[${NL}]; attribute vec4 aSeed; varying vec3 vC;
          ${HAZE}
          void main(){
            // slow drift, a little different for every speck
            vec3 p = position + vec3(sin(uTime * 0.31 + aSeed.x * 6.28) * 0.22 + uTime * 0.035, uTime * (0.02 + 0.03 * aSeed.y) + sin(uTime * 0.5 + aSeed.z * 6.28) * 0.06, cos(uTime * 0.27 + aSeed.w * 6.28) * 0.2);
            vec3 c = vec3(0.0);
            for (int i = 0; i < ${NL}; i++) { vec3 q = p - uA[i]; float h = dot(q, uD[i]); if (h > uK[i].z) c += uC[i] * smoothstep(uK[i].x, uK[i].y, h / length(q)) * pow(uK[i].z / h, 1.5) * gate(p, uA[i]); }
            float glint = 0.25 + 0.75 * pow(abs(sin(uTime * (0.8 + 2.4 * aSeed.y) + aSeed.x * 40.0)), 8.0);   // flakes turn and catch the light
            vC = c * glint;
            vec4 mv = viewMatrix * vec4(p, 1.0);
            gl_Position = projectionMatrix * mv; gl_PointSize = (0.011 + 0.01 * aSeed.z) * uPx / -mv.z;
          }`,
        fragmentShader: 'varying vec3 vC; void main(){ float d = length(gl_PointCoord - 0.5); gl_FragColor = vec4(vC * smoothstep(0.5, 0.15, d), 1.0); }',
      }));
      dust.frustumCulled = false; dust.renderOrder = 6; scene.add(dust);

      // ------------------------------------------------------------ the house curtain and its valance: the frame of the picture
      const velvetMap = K.canvasTex(512, 1024, (c, w, h) => {
        c.fillStyle = '#6a0812'; c.fillRect(0, 0, w, h);
        const r = K.rng(3);
        for (let i = 0; i < 900; i++) { c.fillStyle = `rgba(${r.chance(0.5) ? '40,0,6' : '190,40,50'},${r.range(0.02, 0.07)})`; c.fillRect(r.range(0, w), 0, r.range(1, 3), h); }   // the nap runs top to bottom
        const g = c.createLinearGradient(0, h * 0.925, 0, h * 0.965); g.addColorStop(0, '#6b4a12'); g.addColorStop(0.3, '#e0b04a'); g.addColorStop(0.7, '#c8962f'); g.addColorStop(1, '#5a3c0c');
        c.fillStyle = g; c.fillRect(0, h * 0.925, w, h * 0.04);                                                // gold braid above the hem
        for (let x = 0; x < w; x += 8) { c.fillStyle = r.chance(0.5) ? '#d39a2c' : '#a8701a'; c.fillRect(x, h * 0.966, 5, h * 0.034); }   // bullion fringe
      }, { repeat: [5, 1] });
      // Curtain warmers: the soft glow a house curtain is given so it never quite disappears. A real lamp would spill
      // onto the stage, so this light exists only inside the velvet's own shader: a dim key from the front plus the
      // pile catching light where a fold turns away.
      const warmU = { value: new THREE.Color('#ffb48a').multiplyScalar(0.2) };
      const velvetMat = (map) => {
        const m = new THREE.MeshPhysicalMaterial({ map, roughness: 0.92, sheen: 1, sheenColor: new THREE.Color('#e02a34'), sheenRoughness: 0.4, side: THREE.DoubleSide });
        m.onBeforeCompile = (sh) => {
          sh.uniforms.uWarm = warmU;
          sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform vec3 uWarm;').replace('#include <lights_fragment_end>', `#include <lights_fragment_end>
            { vec3 wl = normalize((viewMatrix * vec4(0.3, 0.5, 0.8, 0.0)).xyz); float rim = pow(1.0 - abs(dot(normal, normalize(vViewPosition))), 3.0);
              reflectedLight.directDiffuse += uWarm * material.diffuseColor * (max(dot(normal, wl), 0.0) + 2.5 * rim); }`);
        };
        return m;
      };
      const velvet = velvetMat(velvetMap);
      // Each half is a strip of cloth 1.45 times wider than the opening it would close, gathered at the side: the
      // same cloth in less width makes the deep folds. `lag` lets the hem trail and swing.
      const NF = 9, CLOTH = 1.45 * (WING_X + 0.12);
      function makeCurtain(side) {
        const NU = 162, NV = 26, geo = new THREE.PlaneGeometry(1, 1, NU, NV), pos = geo.attributes.position, uv = geo.attributes.uv, r = K.rng(side + 5);
        const foldAmp = Array.from({ length: NF + 2 }, () => r.range(0.75, 1.2)), foldPh = Array.from({ length: NF + 2 }, () => r.range(-0.5, 0.5));
        const mesh = add(geo, velvet, null); mesh.frustumCulled = false;
        let last = '';
        mesh.userData.set = (lead, lag) => {
          const key = lead.toFixed(4) + '|' + lag.toFixed(4); if (key === last) return; last = key;   // same pose as the last call: nothing to do
          const span = WING_X - lead, lam = span / NF;
          const amp = K.clamp(lam / (2 * Math.PI) * Math.sqrt(2 * Math.max(0, (CLOTH / span) ** 2 - 1)) * 0.7, 0.08, 0.2);   // keeps the cloth's width roughly constant
          for (let i = 0; i < pos.count; i++) {
            const u = uv.getX(i), v = uv.getY(i), cf = u * NF, k = Math.floor(cf), f = cf - k;
            const a = K.lerp(foldAmp[k], foldAmp[k + 1], f) * (0.8 + 0.35 * (1 - v)), ph = K.lerp(foldPh[k], foldPh[k + 1], f) * (1 - v) * 0.9;
            const s = 2 * Math.PI * (cf + ph * 0.25);
            const z = amp * a * (Math.sin(s) + 0.28 * Math.sin(2 * s + 1.1 + 2.2 * v));
            const hang = (1 - v) * (1 - v) * (0.25 + 0.75 * u);                                         // the hem trails behind the track, most at the leading edge
            pos.setXYZ(i, side * (WING_X - span * u - lag * hang), 0.02 + v * (CURTAIN_TOP - 0.02), CURTAIN_Z + z + (side > 0 ? 0.07 : 0));
          }
          pos.needsUpdate = true; geo.computeVertexNormals();
        };
        return mesh;
      }
      const curtains = [makeCurtain(-1), makeCurtain(1)];
      {   // the valance: a pleated strip of the same velvet across the top, braid and fringe along its hem
        const map = velvetMap.clone(); map.repeat.set(7, 1); map.needsUpdate = true;
        const geo = new THREE.PlaneGeometry(15, 2.6, 240, 8), p = geo.attributes.position;
        for (let i = 0; i < p.count; i++) { const x = p.getX(i), y = p.getY(i); p.setZ(i, 0.07 * Math.sin(x * 7.3) + 0.03 * Math.sin(x * 17 + 1.3)); p.setY(i, y + (y < -1.2 ? 0.05 * Math.cos(x * 7.3) : 0)); }
        geo.computeVertexNormals();
        add(geo, velvetMat(map), [0, HEM_Y + 1.3, CURTAIN_Z + 0.24]);
      }

      // ------------------------------------------------------------ the boards, the black drapes and the slots the scenery runs in
      const boards = K.canvasTex(1024, 1024, (c, w, h) => {
        const r = K.rng(21), NP = 14, pw = w / NP;
        for (let p = 0; p < NP; p++) {
          let y = -r.range(0, h * 0.6);
          while (y < h) {                                                    // boards of different lengths, butt-jointed
            const len = r.range(h * 0.45, h * 0.9), tone = r.range(0.75, 1.15);
            c.fillStyle = `rgb(${Math.round(64 * tone)},${Math.round(40 * tone)},${Math.round(24 * tone)})`; c.fillRect(p * pw, y, pw, len);
            for (let k = 0; k < 26; k++) { c.fillStyle = `rgba(${r.chance(0.5) ? '20,10,4' : '120,84,50'},${r.range(0.04, 0.12)})`; c.fillRect(p * pw + r.range(0, pw), y, r.range(0.6, 2), len); }   // grain
            c.fillStyle = 'rgba(8,5,3,0.9)'; c.fillRect(p * pw, y + len - 2, pw, 2.5);
            for (const nx of [0.22, 0.78]) { c.fillStyle = 'rgba(10,8,6,0.8)'; c.beginPath(); c.arc(p * pw + pw * nx, y + len - 12, 2.2, 0, 7); c.fill(); }   // nail heads
            y += len;
          }
          c.fillStyle = 'rgba(6,4,2,0.95)'; c.fillRect(p * pw - 1, 0, 2.2, h);
        }
        for (let k = 0; k < 420; k++) {                                       // scuffs from years of scenery
          const x = r.range(0, w), y = r.range(0, h), l = r.range(10, 90), a = r.range(-0.5, 0.5);
          c.strokeStyle = `rgba(150,110,70,${r.range(0.03, 0.12)})`; c.lineWidth = r.range(0.6, 3);
          c.beginPath(); c.moveTo(x, y); c.lineTo(x + Math.sin(a) * l, y + Math.cos(a) * l); c.stroke();
        }
      }, { repeat: [20, 20] });
      // a real reflection, blurred like satin varnish: this is what makes the boards "catch the light"
      K.mirrorFloor(S, { y: 0, color: '#ffffff', surfaceRoughness: 0.5, roughness: 0.3, strength: 0.55, fresnel: true, material: { map: boards } });
      const drape = new THREE.MeshBasicMaterial({ color: '#000000' });   // black velour: it is there to swallow light
      add(new THREE.PlaneGeometry(40, 14), drape, [0, 7, BACK_Z], scene, false);
      const wood = new THREE.MeshStandardMaterial({ color: '#7a5330', roughness: 0.7 }), steel = new THREE.MeshStandardMaterial({ color: '#8a8d93', roughness: 0.45, metalness: 0.6 });
      const groove = new THREE.MeshBasicMaterial({ color: '#070504' });
      for (const z of [Z.far, Z.wall, Z.mid, Z.men, Z.bench, Z.front, Z.actor]) { const m = add(new THREE.PlaneGeometry(16, 0.045).rotateX(-Math.PI / 2), groove, [0, 0.006, z], scene, false); m.receiveShadow = false; }

      // ------------------------------------------------------------ CUT-OUTS: everything on the stage is a painted card
      // A piece of art is a list of items in card units (y up, origin at the foot):
      //   { pts, fill, holes?, ink?, cut? }  a filled outline. It is painted AND sawn out of the card (cut: false = paint only)
      //   { line, w, color }                 a painted line
      //   { draw(ctx) }                      free painting
      // cutout() paints the list on a canvas and extrudes the same outlines into one thick card, so the silhouette
      // you see is real geometry: it throws real shadows on the layer behind and stops the beams.
      const INK = '#2a1c12', CARD = '#e6d9bb';
      const ell = (cx, cy, rx, ry = rx, n = 26, a0 = 0, a1 = TAU) => Array.from({ length: n }, (_, i) => { const a = a0 + (a1 - a0) * i / (a1 - a0 > TAU - 1e-6 ? n : n - 1); return [cx + Math.cos(a) * rx, cy + Math.sin(a) * ry]; });
      const rect = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
      const round = (pts, it = 3) => { for (let k = 0; k < it; k++) { const o = []; pts.forEach((p, i) => { const q = pts[(i + 1) % pts.length]; o.push([p[0] * 0.75 + q[0] * 0.25, p[1] * 0.75 + q[1] * 0.25], [p[0] * 0.25 + q[0] * 0.75, p[1] * 0.25 + q[1] * 0.75]); }); pts = o; } return pts; };   // corner cutting: a smooth blob from a rough polygon
      const strip = (line, w) => {   // a line given thickness (w: number, or a function of 0..1 along it)
        const Lf = [], Rt = [], n = line.length, wf = typeof w === 'function' ? w : () => w;
        line.forEach((p, i) => { const a = line[Math.max(0, i - 1)], b = line[Math.min(n - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1, h = wf(i / (n - 1)) / 2; Lf.push([p[0] - dy / l * h, p[1] + dx / l * h]); Rt.unshift([p[0] + dy / l * h, p[1] - dx / l * h]); });
        return Lf.concat(Rt);
      };
      const limb = (x1, y1, x2, y2, r1, r2 = r1) => { const a = Math.atan2(y2 - y1, x2 - x1); return ell(x2, y2, r2, r2, 9, a - Math.PI / 2, a + Math.PI / 2).concat(ell(x1, y1, r1, r1, 9, a + Math.PI / 2, a + Math.PI * 1.5)); };   // a tapered capsule
      const hull = (pts) => { pts = pts.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]); const cr = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]), lo = [], up = []; for (const p of pts) { while (lo.length > 1 && cr(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) lo.pop(); lo.push(p); } for (const p of pts.slice().reverse()) { while (up.length > 1 && cr(up[up.length - 2], up[up.length - 1], p) <= 0) up.pop(); up.push(p); } return lo.slice(0, -1).concat(up.slice(0, -1)); };
      const place = (items, s = 1, dx = 0, dy = 0, flip = 1) => items.map((it) => { const f = (a) => a.map(([x, y]) => [dx + flip * s * x, dy + s * y]), o = Object.assign({}, it); if (it.pts) o.pts = f(it.pts); if (it.holes) o.holes = it.holes.map(f); if (it.line) o.line = f(it.line); return o; });
      const label = (c, text, x, y, size, font, color, align = 'center') => { c.save(); c.translate(x, y); c.scale(size / 100, -size / 100); c.font = font; c.fillStyle = color; c.textAlign = align; c.textBaseline = 'middle'; c.fillText(text, 0, 0); c.restore(); };

      function cutout(items, o = {}) {
        const cut = items.filter((it) => it.pts && it.cut !== false), pad = 0.04;
        let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
        for (const it of cut) for (const p of it.pts) { x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]); y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]); }
        x0 -= pad; y0 -= pad; x1 += pad; y1 += pad;
        const w = x1 - x0, h = y1 - y0, res = Math.min(o.res || 280, 4000 / w, 4000 / h), T = o.thick || 0.045;
        const tex = K.canvasTex(Math.ceil(w * res), Math.ceil(h * res), (c, W, H) => {
          c.fillStyle = CARD; c.fillRect(0, 0, W, H);
          c.setTransform(res, 0, 0, -res, -x0 * res, y1 * res);     // card units, y up
          c.lineJoin = 'round'; c.lineCap = 'round';
          const trace = (pts) => { c.moveTo(pts[0][0], pts[0][1]); for (let i = 1; i < pts.length; i++) c.lineTo(pts[i][0], pts[i][1]); c.closePath(); };
          for (const it of items) {
            if (it.draw) { c.save(); it.draw(c); c.restore(); continue; }
            if (it.line) { c.beginPath(); it.line.forEach((p, i) => (i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1]))); c.strokeStyle = it.color || INK; c.lineWidth = it.w || 0.011; c.stroke(); continue; }
            if (!it.fill) continue;
            c.beginPath(); trace(it.pts); (it.holes || []).forEach(trace);
            c.fillStyle = it.fill; c.fill('evenodd');
            if (it.ink !== 0) { c.strokeStyle = INK; c.lineWidth = it.ink || 0.011; c.stroke(); }   // the printed ink line
          }
          c.setTransform(1, 0, 0, 1, 0, 0);                         // paper grain over the paint
          const r = K.rng(o.seed || 11), n = W * H / 260;
          for (let i = 0; i < n; i++) { c.fillStyle = r.chance(0.5) ? `rgba(255,244,220,${r.range(0.02, 0.07)})` : `rgba(40,25,10,${r.range(0.02, 0.07)})`; c.fillRect(r.range(0, W), r.range(0, H), r.range(1, 3.5), r.range(1, 3.5)); }
        });
        const v2 = (a) => a.map((p) => new THREE.Vector2(p[0], p[1]));
        const geo = new THREE.ExtrudeGeometry(cut.map((it) => { const s = new THREE.Shape(v2(it.pts)); (it.holes || []).forEach((hh) => s.holes.push(new THREE.Path(v2(hh)))); return s; }), { depth: T, bevelEnabled: false, curveSegments: 1 });
        geo.translate(0, 0, -T / 2);
        const uv = geo.attributes.uv, p = geo.attributes.position;
        for (let i = 0; i < p.count; i++) uv.setXY(i, (p.getX(i) - x0) / w, (p.getY(i) - y0) / h);                  // the faces take the painting
        for (const g of geo.groups) if (g.materialIndex === 1) for (let i = g.start; i < g.start + g.count; i++) uv.setXY(i, 0.4 * pad / w, 0.4 * pad / h);   // the sawn edges take the margin of the sheet
        geo.clearGroups();
        const mesh = add(geo, new THREE.MeshStandardMaterial({ map: tex, roughness: 0.92 }), null, o.parent || scene);
        mesh.userData.box = { x0, y0, x1, y1 };
        return mesh;
      }
      // Two ways a cut-out gets onto the stage.
      // hung(): flown from above on thin rods (pass the points on the card where the rods are fixed).
      const rodGeo = new THREE.CylinderGeometry(0.011, 0.011, 10, 6).translate(0, 5, 0), wireGeo = new THREE.CylinderGeometry(0.005, 0.005, 10, 5).translate(0, 5, 0);
      function hung(mesh, z, rods, geo = rodGeo) { const g = new THREE.Group(); g.position.z = z; scene.add(g); g.add(mesh); for (const r of rods) add(geo, steel, [r[0], r[1], -0.03], g, false); return g; }
      // onSlot(): standing on a wooden slider in a floor slot, pushed from a wing by a long wire.
      function onSlot(mesh, z, wing, baseW) { const g = new THREE.Group(); g.position.z = z; scene.add(g); mesh.position.y = 0.05; g.add(mesh); add(K.roundedBox(baseW, 0.05, 0.13, 0.012, 2), wood, [0, 0.03, 0], g); add(new THREE.CylinderGeometry(0.009, 0.009, 14, 6).rotateZ(Math.PI / 2), steel, [wing * (7 + baseW / 2), 0.035, 0], g, false); g.userData.card = mesh; return g; }


      // ------------------------------------------------------------ the job's colours
      const PAL = Object.fromEntries(Object.entries(JOB.palette).map(([k, v]) => [k, v]));
      const hx = (h) => new THREE.Color(h);
      const mixHex = (a, b, k) => '#' + hx(a).lerp(hx(b), k).getHexString();
      const lighten = (h, k) => mixHex(h, '#ffffff', k), darken = (h, k) => mixHex(h, '#000000', k);
      const TINT = (i) => [PAL.accent, PAL.secondary, mixHex(PAL.accent, PAL.secondary, 0.5)][i % 3];
      const E = K.ease, seg = K.seg, rgb = (h) => new THREE.Color(h).toArray();
      const mix3 = (a, b, k) => [K.lerp(a[0], b[0], k), K.lerp(a[1], b[1], k), K.lerp(a[2], b[2], k)];
      const nz = K.noise(5);

      // ------------------------------------------------------------ text layout on cards
      const meas = document.createElement('canvas').getContext('2d');
      function wrap(text, font, maxW, size) {   // lines that fit maxW (card units) at this size
        meas.font = font; const per = (s) => meas.measureText(s).width * size / 100, out = []; let cur = '';
        for (const w of text.split(/\s+/).filter(Boolean)) { const t = (cur + ' ' + w).trim(); if (per(t) <= maxW || !cur) cur = t; else { out.push(cur); cur = w; } }
        if (cur) out.push(cur); return out;
      }
      function fitLines(text, font, maxW, maxH, sizes, maxLines) {   // largest size whose wrapped lines fit the box
        for (const s of sizes) { const L = wrap(text, font, maxW, s); if (L.length <= maxLines && L.length * s * 1.1 <= maxH && L.every((l) => { meas.font = font; return meas.measureText(l).width * s / 100 <= maxW * 1.001; })) return { lines: L, size: s }; }
        const s = sizes[sizes.length - 1]; return { lines: wrap(text, font, maxW, s).slice(0, maxLines), size: s };
      }

      // ------------------------------------------------------------ ART: icons as painted card (about 2.4 across, centred on the origin)
      const ACC = PAL.accent, SEC = PAL.secondary, TXT = PAL.text, DK = '#15131c';
      const ringPts = (rx, ry, rot, n = 40) => ell(0, 0, rx, ry, n).map(([x, y]) => [x * Math.cos(rot) - y * Math.sin(rot), x * Math.sin(rot) + y * Math.cos(rot)]);
      function iconArt(name) {
        const it = [];
        if (name === 'planet') {
          it.push({ pts: ringPts(1.5, 0.45, 0.28), holes: [ringPts(1.18, 0.3, 0.28)], fill: SEC });
          it.push({ pts: ell(0, 0, 0.85, 0.85, 40), fill: ACC });
          it.push({ pts: ell(-0.3, 0.3, 0.2, 0.12, 14), fill: lighten(ACC, 0.35), cut: false, ink: 0 });
          it.push({ pts: ell(0, 0, 1.5, 0.45, 40, Math.PI * 1.04, Math.PI * 1.96).concat(ell(0, 0, 1.18, 0.3, 40, Math.PI * 1.96, Math.PI * 1.04)).map(([x, y]) => [x * Math.cos(0.28) - y * Math.sin(0.28), x * Math.sin(0.28) + y * Math.cos(0.28)]), fill: SEC, cut: false });
        } else if (name === 'star') {
          it.push({ pts: Array.from({ length: 10 }, (_, i) => { const r = i % 2 ? 0.5 : 1.15, a = Math.PI / 2 + i * Math.PI / 5; return [r * Math.cos(a), r * Math.sin(a)]; }), fill: ACC });
        } else if (name === 'atom') {
          for (const th of [0, 1.05, 2.1]) it.push({ pts: ringPts(1.35, 0.5, th), holes: [ringPts(1.27, 0.43, th)], fill: SEC });
          it.push({ pts: ell(0, 0, 0.3, 0.3, 24), fill: ACC });
          for (const [x, y] of [[1.3, 0.1], [-0.6, 0.95], [-0.7, -0.9]]) it.push({ pts: ell(x, y, 0.12, 0.12, 14), fill: TXT });
        } else if (name === 'drop') {
          it.push({ pts: hull([[0, 1.25], ...ell(0, -0.3, 0.8, 0.8, 36)]), fill: SEC });
          it.push({ pts: ell(-0.3, -0.35, 0.12, 0.28, 12), fill: lighten(SEC, 0.5), cut: false, ink: 0 });
        } else if (name === 'leaf') {
          const n = 24, up = [], dn = [], c = Math.cos(0.7), s = Math.sin(0.7);
          for (let i = 0; i <= n; i++) { const x = -1.15 + 2.3 * i / n, y = 0.55 * Math.sin(Math.PI * i / n); up.push([x, y]); dn.unshift([x, -y]); }
          it.push({ pts: up.concat(dn).map(([x, y]) => [x * c - y * s, x * s + y * c]), fill: ACC });
          it.push({ line: [[-0.9, -0.75], [0.8, 0.75]].map(([x, y]) => [x * 0.85, y * 0.85]), w: 0.04, color: darken(ACC, 0.4) });
        } else if (name === 'bolt') {
          it.push({ pts: [[0.3, 1.25], [-0.75, -0.05], [-0.1, -0.05], [-0.4, -1.25], [0.75, 0.25], [0.1, 0.25]], fill: ACC });
        } else if (name === 'clock') {
          it.push({ pts: ell(0, 0, 1.1, 1.1, 48), fill: TXT });
          it.push({ pts: ell(0, 0, 1.1, 1.1, 48), holes: [ell(0, 0, 0.92, 0.92, 44)], fill: ACC, cut: false });
          for (let k = 0; k < 12; k++) { const a = k * Math.PI / 6; it.push({ line: [[0.76 * Math.cos(a), 0.76 * Math.sin(a)], [0.86 * Math.cos(a), 0.86 * Math.sin(a)]], w: 0.04, color: DK }); }
          it.push({ line: [[0, 0], [0, 0.7]], w: 0.07, color: DK }, { line: [[0, 0], [0.45, 0.2]], w: 0.09, color: DK }, { pts: ell(0, 0, 0.09, 0.09, 12), fill: ACC, cut: false });
        } else if (name === 'heart') {
          it.push({ pts: Array.from({ length: 64 }, (_, i) => { const a = TAU * i / 64; return [1.2 * 16 * Math.sin(a) ** 3 / 17, 1.2 * (13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a)) / 17]; }), fill: SEC });
          it.push({ pts: ell(-0.5, 0.5, 0.16, 0.26, 12), fill: lighten(SEC, 0.5), cut: false, ink: 0 });
        } else if (name === 'eye') {
          const top = ell(0, -0.55, 1.3, 1.0, 30, 0.75, Math.PI - 0.75), bot = ell(0, 0.55, 1.3, 1.0, 30, Math.PI + 0.75, TAU - 0.75);
          it.push({ pts: top.concat(bot), fill: TXT });
          it.push({ pts: ell(0.1, 0, 0.5, 0.5, 28), fill: ACC, cut: false }, { pts: ell(0.1, 0, 0.24, 0.24, 20), fill: DK, cut: false });
        } else if (name === 'mountain') {
          it.push({ pts: [[-1.4, -0.7], [-0.55, 0.9], [0.4, -0.7]], fill: SEC }, { pts: [[-0.2, -0.7], [0.65, 0.5], [1.4, -0.7]], fill: ACC });
          it.push({ pts: [[-0.85, 0.2], [-0.55, 0.9], [-0.25, 0.2], [-0.45, 0.28], [-0.6, 0.15]], fill: TXT, cut: false });
        } else if (name === 'wave') {
          [0.7, 1.4, 1.0, 1.7, 0.9].forEach((h, i) => it.push({ pts: round(rect(-1.2 + 0.52 * i - 0.2, -0.8, -1.2 + 0.52 * i + 0.2, -0.8 + h), 2), fill: i % 2 ? ACC : SEC }));
        } else {   // question
          it.push({ pts: ell(0, 0, 1.05, 1.05, 40), fill: ACC });
          it.push({ draw: (c) => label(c, '?', 0, -0.05, 1.9, '800 100px "Playfair Display"', DK) });
        }
        return it;
      }

      // ------------------------------------------------------------ ART: the mascot, Dot (drawn at height ~1.9, feet at y=0)
      function dotArt() {
        const body = PAL.mascot, it = [];
        for (const s of [-1, 1]) it.push({ pts: limb(s * 0.86, 1.0, s * 1.1, 0.62, 0.13, 0.15), fill: body });               // arms
        it.push({ pts: hull([...ell(0, 0.95, 0.9, 0.88, 48)]), fill: body });
        it.push({ pts: ell(-0.4, 1.4, 0.22, 0.12, 14, 0, TAU), fill: lighten(body, 0.45), cut: false, ink: 0 });
        for (const s of [-1, 1]) it.push({ pts: ell(s * 0.62, 0.72, 0.15, 0.09, 12), fill: '#ff8fa3', cut: false, ink: 0 });
        it.push({ pts: rect(-0.02, 1.8, 0.02, 2.02), fill: DK }, { pts: ell(0, 2.07, 0.12, 0.12, 14), fill: ACC });         // antenna
        return it;
      }
      const eyeArt = () => [{ pts: ell(0, 0, 0.2, 0.26, 20), fill: '#ffffff' }, { pts: ell(0.02, -0.02, 0.1, 0.13, 14), fill: DK, cut: false, ink: 0 }];
      const mouthArt = () => [{ pts: ell(0, 0, 0.19, 0.17, 18), fill: '#5a1424', ink: 0.006 }];

      // ------------------------------------------------------------ the set: per scene a painted back flat and two ground flats
      const FW = 7.4, FH = 11;
      function paintBack(i, k) {
        const tint = TINT(i), top = darken(mixHex(PAL.bg_top, tint, 0.15), 0.25), bot = mixHex(PAL.bg_bottom, tint, 0.25);
        return (c) => {
          const g = c.createLinearGradient(0, FH, 0, 0); g.addColorStop(0, top); g.addColorStop(0.55, mixHex(top, bot, 0.6)); g.addColorStop(1, bot);
          c.fillStyle = g; c.fillRect(-FW / 2, 0, FW, FH);
          const r = K.rng(100 + i * 7 + k);
          for (let n = 0; n < 26; n++) { const x = r.range(-FW / 2, FW / 2), y = r.range(3, FH), s = r.range(0.04, 0.16); c.fillStyle = `rgba(255,244,214,${r.range(0.25, 0.7)})`; c.beginPath(); c.arc(x, y, s, 0, TAU); c.fill(); }   // painted stars
          for (let n = 0; n < 3; n++) { const cx = r.range(-2.6, 2.6), cy = r.range(5, 10.5); c.fillStyle = 'rgba(255,255,255,0.10)'; for (let m = 0; m < 5; m++) { c.beginPath(); c.ellipse(cx + r.range(-0.8, 0.8), cy + r.range(-0.15, 0.15), r.range(0.5, 1.1), r.range(0.14, 0.26), 0, 0, TAU); c.fill(); } }   // cloud strokes
        };
      }
      function hillArt(i, kind) {
        const base = kind === 'far' ? 1.5 : 0.55, amp = kind === 'far' ? 0.8 : 0.28, col = kind === 'far' ? darken(mixHex(PAL.bg_bottom, TINT(i), 0.5), 0.2) : darken(mixHex(PAL.bg_bottom, TINT(i), 0.3), 0.45);
        const top = (x) => base + amp * nz.n2(x * 0.45 + i * 3.1, kind === 'far' ? 1 : 7) + amp * 0.4 * Math.sin(x * 0.9 + i);
        const xs = Array.from({ length: 49 }, (_, n) => -FW / 2 - 0.4 + n * ((FW + 0.8) / 48)), edge = xs.map((x) => [x, top(x)]);
        return [{ pts: [[xs[0], 0], ...edge, [xs[48], 0]], fill: col, ink: kind === 'far' ? 0.006 : 0.011 }];
      }

      // ------------------------------------------------------------ the easel at the front, and the actor
      const easelG = new THREE.Group(); easelG.position.set(0, 0, Z.easel); easelG.rotation.x = EASEL_TILT(); scene.add(easelG);
      function EASEL_TILT() { return -0.08; }
      for (const sx of [-1, 1]) { const leg = add(K.roundedBox(0.08, 3.9, 0.05, 0.012, 2), wood, [sx * 2.1, 1.95, -0.08], easelG); leg.rotation.z = -sx * 0.04; }
      add(K.roundedBox(4.9, 0.06, 0.16, 0.012, 2), wood, [0, 2.8, 0.04], easelG);
      const dotCard = cutout(dotArt(), { res: 420, seed: 3, thick: 0.05 });
      const dotG = onSlot(dotCard, Z.actor, -1, 1.3);
      const eyes = [-1, 1].map((s) => { const e = cutout(eyeArt(), { res: 520, seed: 4, thick: 0.02, parent: dotCard }); e.position.set(s * 0.34, 1.12, 0.045); return e; });
      const mouth = cutout(mouthArt(), { res: 520, seed: 6, thick: 0.02, parent: dotCard }); mouth.position.set(0, 0.62, 0.045);
      // --- the cast of each scene
      const UP = (x) => x.replace(/[^\u0370-\u03ff]+/g, (m) => m.toUpperCase());   // capitals, but Greek letters stay as said (β, not Β)
      const EASEL = { w: 4.6, h: 1.9, y: 3.85, tilt: -0.08 }, CPX = 280;
      // each scene's world (space, ocean, city, desert, forest, lab, ancient, mountains, or the plain painted night)
      const ENVS = window.STAGE_ENVS({ K, THREE, ell, rect, round, hull, strip, label, mixHex, lighten, darken, FW, FH, TAU, nz, SC });
      const sceneObjs = SC.map((s, i) => {
        const tpl = s.template || 'icon', side = i % 2 ? -1 : 1, o = { s, i, tpl, side, all: [] }, env = ENVS.of(i); o.env = env;
        const back = cutout([{ draw: env ? env.back(i) : paintBack(i, 0) }, { pts: rect(-FW / 2, 0, FW / 2, FH) }], { res: 110, seed: 30 + i, thick: 0.04 }); back.position.z = Z.wall + (i % 2) * 0.03; o.back = back;
        const far = cutout(env ? env.far(i) : hillArt(i, 'far'), { res: 110, seed: 50 + i }); far.position.z = Z.mid; o.far = far;
        const near = cutout(env ? env.near(i) : hillArt(i, 'near'), { res: 120, seed: 70 + i }); near.position.z = Z.front; o.near = near;
        o.all.push(back, far, near);
        const big = tpl === 'big_number', mascot = tpl === 'mascot';
        if (!mascot) {
          const m = cutout(iconArt(s.icon || 'star'), { res: 120, seed: 90 + i, thick: 0.05 });
          o.iconScale = tpl === 'icon' ? 1.2 : big ? 0.8 : 1.05; m.scale.setScalar(o.iconScale);
          o.iconY = (big ? 6.9 : tpl === 'icon' ? 6.1 : 6.3) + 0.4;   // clear of the easel card
          o.icon = hung(m, Z.hang, [[-0.5, 1.3 * o.iconScale / 1.2 + 0.4], [0.5, 1.3 * o.iconScale / 1.2 + 0.4]]);
        } else {   // the speech card: a rounded card on rods with the line painted on it
          const emph = (s.emphasis || '').trim(), W = 4.6, H = 2.7, f = '500 100px "Oswald"';
          const t = fitLines(UP(emph), f, W - 0.7, H - 0.6, [0.62, 0.52, 0.44, 0.38, 0.32], 4);
          const items = [{ pts: round(rect(-W / 2, -H / 2, W / 2, H / 2), 3), fill: '#f4ecd6' }, { pts: round(rect(-W / 2 + 0.12, -H / 2 + 0.12, W / 2 - 0.12, H / 2 - 0.12), 2), fill: '#f4ecd6', cut: false, ink: 0.01 },
            { draw: (c) => t.lines.forEach((l, k) => label(c, l, 0, (t.lines.length - 1) / 2 * t.size * 1.1 - k * t.size * 1.1, t.size, f, '#14110e')) }];
          const m = cutout(items, { res: 170, seed: 95 + i, thick: 0.05 });
          o.bubble = hung(m, Z.hang, [[-1.4, H / 2], [1.4, H / 2]]); o.bubbleY = 5.9;
        }
        // the easel card (on mascot scenes the words are in the speech card, so the easel only comes up to show a number)
        {
          const emph = mascot ? '' : (s.emphasis || '').trim(), numStr = s.number; o.emph = emph;
          const tex = K.canvasTex(Math.round(EASEL.w * CPX), Math.round(EASEL.h * CPX), (c, Wd, Ht) => drawCard(c, Wd, Ht, emph, big ? numStr : null));
          const edgeMat = new THREE.MeshStandardMaterial({ color: '#d9cdb0', roughness: 0.9 }), backMat = new THREE.MeshStandardMaterial({ color: '#cbbd9c', roughness: 0.95 });
          const m = add(new THREE.BoxGeometry(EASEL.w, EASEL.h, 0.016), [edgeMat, edgeMat, edgeMat, edgeMat, new THREE.MeshStandardMaterial({ map: tex, roughness: 0.85 }), backMat], [0, EASEL.y, 0.04], easelG); m.userData.tex = tex; m.visible = false; o.card = m; o.cardTex = tex;
        }
        o.all.forEach((m) => (m.visible = false));
        return o;
      });
      function drawCard(c, W, H, text, number, shownNum) {
        c.fillStyle = '#e9dfc6'; c.fillRect(0, 0, W, H);
        const r = K.rng(77); for (let i = 0; i < 2400; i++) { c.fillStyle = r.chance(0.5) ? `rgba(255,250,235,${r.range(0.03, 0.08)})` : `rgba(60,40,15,${r.range(0.02, 0.06)})`; c.fillRect(r.range(0, W), r.range(0, H), r.range(1, 3), r.range(1, 3)); }
        c.strokeStyle = '#14110e'; c.lineWidth = 5; c.strokeRect(14, 14, W - 28, H - 28); c.lineWidth = 2; c.strokeRect(24, 24, W - 48, H - 48);
        c.textAlign = 'center'; c.textBaseline = 'alphabetic'; c.fillStyle = '#14110e';
        const px = W / EASEL.w;   // pixels per card unit
        if (number) {
          const f = '700 100px "Oswald"'; meas.font = f; const s = Math.min(1.25, (EASEL.w - 0.9) * 100 / meas.measureText(number).width);
          c.font = `700 ${s * px}px "Oswald"`; c.fillStyle = '#8f1d15'; c.fillText(shownNum == null ? number : shownNum, W / 2, H * (text ? 0.56 : 0.66));
          if (text) { const t = fitLines(UP(text), '500 100px "Oswald"', EASEL.w - 0.9, 0.5, [0.34, 0.3, 0.26, 0.22], 1); c.fillStyle = '#14110e'; c.font = `500 ${t.size * px}px "Oswald"`; c.fillText(t.lines[0] || '', W / 2, H * 0.84); }
        } else if (text) {
          const t = fitLines(UP(text), '500 100px "Oswald"', EASEL.w - 0.8, EASEL.h - 0.5, [0.7, 0.6, 0.52, 0.44, 0.38, 0.32, 0.27], 3); c.font = `500 ${t.size * px}px "Oswald"`;
          t.lines.forEach((l, k) => c.fillText(l, W / 2, H / 2 + (k - (t.lines.length - 1) / 2) * t.size * 1.1 * px + t.size * px * 0.34));
        }
      }
      void FH;

      // ------------------------------------------------------------ the prompt book: where everything is at time t
      const starts = WORDS.map((w) => w.start), ends = WORDS.map((w) => w.end);
      const speaking = (t) => { let lo = 0, hi = starts.length; while (lo < hi) { const m = (lo + hi) >> 1; if (starts[m] <= t) lo = m + 1; else hi = m; } const i = lo - 1; return i >= 0 && t < ends[i] + 0.05; };
      const posesOf = (tpl) => (tpl === 'mascot' ? [-0.2, 1.35] : [-1.55, 0.8]);   // [x, scale]
      const SCENE_TINT = (i) => (sceneObjs[i].env ? mixHex(TINT(i), sceneObjs[i].env.light, 0.6) : TINT(i));
      const tintKeys = [[0, rgb(SCENE_TINT(0))]], hlKeys = [[0, 0.75]];
      SC.forEach((s, i) => { if (i) { tintKeys.push([s.start_s - 0.3, rgb(SCENE_TINT(i - 1))], [s.start_s + 0.6, rgb(SCENE_TINT(i)), 'inOut']); } });
      const washTint = K.track(tintKeys);
      const sceneAt = (t) => { for (let i = 0; i < SC.length; i++) if (t < SC[i].end_s) return i; return SC.length - 1; };
      const mixHexRgb = (a, b, k) => mix3(rgb(a), rgb(b), k);
      const WARM = rgb('#ffe2bd');

      // ------------------------------------------------------------ BEATS: what is on stage follows what the voice says
      // Every scene comes cut into beats (a phrase each, about 2-4 s) with an action (walk, money, time, ...). Up in the
      // flies hangs the beat's prop (or the scene's own icon while the narrator just talks), Dot acts it out on the floor, small
      // things (coins, confetti, hearts, Zs...) fall or rise around it, and the lamps take the beat's mood.
      const BEATS = [];
      SC.forEach((s, i) => {
        const bs = s.beats && s.beats.length ? s.beats : [{ action: 'talk', number: '', start_s: s.start_s, end_s: s.end_s }];
        bs.forEach((b) => BEATS.push({ si: i, action: b.action || 'talk', number: b.number || '', icon: b.icon || '', numAt: b.number_s == null ? b.start_s : b.number_s, t0: b.start_s, t1: b.end_s }));
      });
      BEATS[0].t0 = 0; BEATS[BEATS.length - 1].t1 = Math.max(D, BEATS[BEATS.length - 1].t1);
      const beatAt = (t) => { for (let k = 0; k < BEATS.length; k++) if (t < BEATS[k].t1) return k; return BEATS.length - 1; };
      const GOLD = '#e8b730', GREEN = '#3bbf5a', RED = '#d8433b', PAPER = '#f4ecd6';
      const sub = (art, parent, o = {}) => { const m = cutout(art, Object.assign({ res: 220, seed: 9, thick: 0.04, parent }, o)); return m; };
      const quest = (sz, col) => [{ pts: ell(0, 0, sz * 0.62, sz * 0.62, 26), fill: col }, { draw: (c) => label(c, '?', 0, -sz * 0.04, sz * 1.05, '800 100px "Playfair Display"', DK) }];
      const bang = (sz, col) => [{ pts: ell(0, 0, sz * 0.62, sz * 0.62, 26), fill: col }, { draw: (c) => label(c, '!', 0, -sz * 0.02, sz * 1.05, '800 100px "Playfair Display"', DK) }];

      // ---- the props, one per action, built on first use and flown in on rods
      function makeProp(action) {
        const G = new THREE.Group(), P = { G, y: 6.75, rods: [[-0.6, 1.4], [0.6, 1.4]], animate: () => {} };
        if (action === 'money') {
          const bag = hull([...ell(0, -0.3, 1.0, 0.9, 40), [-0.62, 1.05], [0.62, 1.05], [-0.3, 0.62], [0.3, 0.62]]);
          const m = sub([{ pts: bag, fill: '#c39a5a' }, { line: [[-0.5, 0.55], [0.5, 0.55]], w: 0.09, color: '#6b4a22' },
            { draw: (c) => label(c, '$', 0, -0.32, 1.25, '800 100px "Playfair Display"', '#2f6d3a') },
            ...[-0.75, 0.0, 0.75].map((x) => ({ pts: ell(x, -1.18, 0.3, 0.16, 20), fill: GOLD }))], G, { seed: 41 });
          P.animate = (lt) => { const k = K.spring(lt - 0.25, 2.6, 0.35); m.scale.set(1 + 0.1 * (1 - k) * Math.sin(lt * 18), 1 + 0.12 * Math.sin(lt * 5) * Math.exp(-lt), 1); m.rotation.z = 0.06 * Math.sin(lt * 3); };
        } else if (action === 'walk') {   // a signpost: the arms swing as if pointing the way
          sub([{ pts: rect(-0.08, -1.25, 0.08, 1.1), fill: '#7a5330' }], G, { seed: 56 });
          const arms = [[0.55, 1], [0.05, -1], [-0.45, 1]].map(([y, d], k) => { const m = sub([{ pts: [[-0.75, -0.2], [0.55, -0.2], [0.85, 0], [0.55, 0.2], [-0.75, 0.2]], fill: [PAPER, ACC, SEC][k] }, { line: [[-0.55, 0], [0.4, 0]], w: 0.05, color: DK }], G, { seed: 57 + k }); m.position.set(d * 0.55, y, 0.05); m.scale.x = d; return m; });
          P.rods = [[-0.05, 1.1], [0.05, 1.1]];
          P.animate = (lt) => arms.forEach((m, k) => { m.rotation.z = 0.12 * Math.sin(lt * 2.2 + k * 1.7) * Math.exp(-lt * 0.4); });
        } else if (action === 'run') {   // a stopwatch whose hand races round
          sub([{ pts: ell(0, 0, 1.0, 1.0, 44), fill: TXT }, { pts: ell(0, 0, 1.0, 1.0, 44), holes: [ell(0, 0, 0.84, 0.84, 40)], fill: SEC, cut: false }, { pts: rect(-0.16, 0.98, 0.16, 1.25), fill: SEC }, { pts: round(rect(-0.3, 1.22, 0.3, 1.4), 1), fill: SEC }], G, { seed: 59 });
          const hand = sub([{ pts: rect(-0.035, -0.1, 0.035, 0.75), fill: RED, ink: 0 }], G, { seed: 60, thick: 0.03 }); hand.position.z = 0.05;
          P.rods = [[-0.3, 1.4], [0.3, 1.4]];
          P.animate = (lt) => { hand.rotation.z = -lt * 9; };
        } else if (action === 'grow' || action === 'shrink') {
          const up = action === 'grow';
          sub([{ pts: strip([[-1.25, 1.25], [-1.25, -1.05], [1.35, -1.05]], 0.09), fill: DK }], G, { seed: 42 });
          const bars = [0, 1, 2, 3].map((i) => { const b = sub([{ pts: rect(-0.21, 0, 0.21, 1), fill: i % 2 ? SEC : ACC }], G, { seed: 43 + i, res: 90 }); b.position.set(-0.8 + 0.6 * i, -1.0, 0.03); return b; });
          const arrow = sub([{ pts: [[0, 0.5], [0.4, 0.05], [0.15, 0.05], [0.15, -0.5], [-0.15, -0.5], [-0.15, 0.05], [-0.4, 0.05]], fill: up ? GREEN : RED }], G, { seed: 47 });
          arrow.position.z = 0.08; if (!up) arrow.rotation.z = Math.PI;
          const from = up ? [0.15, 0.15, 0.15, 0.15] : [2.05, 1.85, 1.95, 2.0], to = up ? [0.55, 0.95, 1.45, 2.05] : [1.6, 1.0, 0.5, 0.15];
          P.animate = (lt) => {
            bars.forEach((b, i) => { b.scale.y = K.lerp(from[i], to[i], seg(lt, 0.1 + 0.1 * i, 0.55 + 0.1 * i, up ? E.outBack : E.outBounce)); });
            const k = seg(lt, 0.1, 1.0, E.inOut); arrow.position.x = K.lerp(-0.7, 0.9, k); arrow.position.y = up ? K.lerp(-0.2, 1.25, k) : K.lerp(1.2, -0.2, k);
          };
        } else if (action === 'time') {
          sub([{ pts: ell(0, 0, 1.15, 1.15, 48), fill: TXT }, { pts: ell(0, 0, 1.15, 1.15, 48), holes: [ell(0, 0, 0.96, 0.96, 44)], fill: ACC, cut: false },
            ...Array.from({ length: 12 }, (_, k) => { const a = k * Math.PI / 6; return { line: [[0.78 * Math.cos(a), 0.78 * Math.sin(a)], [0.9 * Math.cos(a), 0.9 * Math.sin(a)]], w: 0.05, color: DK }; })], G, { seed: 48 });
          const hand = (len, w, seed) => { const m = sub([{ pts: round(rect(-w, -0.12, w, len), 1), fill: DK, ink: 0 }], G, { seed, thick: 0.03 }); m.position.z = 0.05; return m; };
          const mn = hand(0.8, 0.04, 49), hr = hand(0.52, 0.065, 50);
          const cap = sub([{ pts: ell(0, 0, 0.1, 0.1, 14), fill: ACC }], G, { seed: 51, thick: 0.03 }); cap.position.z = 0.08;
          P.animate = (lt) => { mn.rotation.z = -lt * 5.5; hr.rotation.z = -0.9 - lt * 0.46; };
        } else if (action === 'think') {
          const cloud = Array.from({ length: 90 }, (_, k) => { const a = TAU * k / 90, r = 1 + 0.09 * Math.abs(Math.sin(a * 4.5)); return [1.3 * r * Math.cos(a), 0.92 * r * Math.sin(a)]; });
          const m = sub([{ pts: cloud, fill: PAPER }, { pts: ell(-1.15, -1.05, 0.22, 0.18, 16), fill: PAPER }, { pts: ell(-1.5, -1.42, 0.12, 0.1, 12), fill: PAPER },
            { draw: (c) => label(c, '?', 0, -0.05, 1.5, '800 100px "Playfair Display"', DK) }], G, { seed: 52 });
          P.animate = (lt) => { m.scale.setScalar(1 + 0.04 * Math.sin(lt * 2.4)); m.rotation.z = 0.05 * Math.sin(lt * 1.3); };
        } else if (action === 'idea') {
          const glass = sub([{ pts: hull([...ell(0, 0.3, 0.85, 0.85, 40), [-0.36, -0.55], [0.36, -0.55]]), fill: '#fff1a8' },
            { line: [[-0.2, -0.5], [-0.2, 0.1], [-0.08, 0.3], [0.04, 0.1], [0.16, 0.3], [0.2, 0.1], [0.2, -0.5]], w: 0.035, color: '#8a6a1a' }], G, { seed: 53 });
          sub([{ pts: rect(-0.36, -1.05, 0.36, -0.55), fill: '#9a9ca3' }, { line: [[-0.36, -0.72], [0.36, -0.72]], w: 0.03, color: DK }, { line: [[-0.36, -0.88], [0.36, -0.88]], w: 0.03, color: DK }], G, { seed: 54 });
          const rays = sub(Array.from({ length: 9 }, (_, k) => { const a = Math.PI * (0.05 + 0.9 * k / 8); return { pts: strip([[1.05 * Math.cos(a), 0.3 + 1.05 * Math.sin(a)], [1.45 * Math.cos(a), 0.3 + 1.45 * Math.sin(a)]], 0.09), fill: GOLD }; }), G, { seed: 55 });
          glass.material.emissive = new THREE.Color('#ffd76a');
          P.animate = (lt) => { const on = seg(lt, 0.35, 0.5) * (lt < 0.8 ? (Math.sin(lt * 60) > 0 ? 1 : 0.4) : 1); glass.material.emissiveIntensity = 2.2 * on; rays.scale.setScalar(0.6 + 0.4 * on + 0.06 * Math.sin(lt * 7)); rays.visible = on > 0.1; };
        } else if (action === 'travel') {
          const tex = K.canvasTex(512, 256, (c, w, h) => { c.fillStyle = '#3a7bd5'; c.fillRect(0, 0, w, h); const r = K.rng(61);
            for (let n = 0; n < 9; n++) { const cx = r.range(0, w), cy = r.range(h * 0.2, h * 0.8); c.fillStyle = r.chance(0.3) ? '#d8c27a' : '#5cb85c'; for (let m = 0; m < 7; m++) { c.beginPath(); c.ellipse(cx + r.range(-40, 40), cy + r.range(-25, 25), r.range(12, 38), r.range(10, 26), 0, 0, TAU); c.fill(); } }
            c.fillStyle = '#f4f4f4'; c.fillRect(0, 0, w, 14); c.fillRect(0, h - 14, w, 14); });
          const globe = add(new THREE.SphereGeometry(0.95, 48, 32), new THREE.MeshStandardMaterial({ map: tex, roughness: 0.55 }), [0, 0, 0], G); globe.rotation.z = 0.35;
          const plane = sub([{ pts: [[0.42, 0], [0.2, 0.06], [-0.05, 0.32], [-0.14, 0.32], [-0.02, 0.06], [-0.3, 0.05], [-0.4, 0.17], [-0.46, 0.17], [-0.4, 0], [-0.46, -0.17], [-0.4, -0.17], [-0.3, -0.05], [-0.02, -0.06], [-0.14, -0.32], [-0.05, -0.32], [0.2, -0.06]], fill: '#ffffff' }], G, { seed: 62, thick: 0.03 });
          P.rods = [[-0.3, 0.9], [0.3, 0.9]];
          P.animate = (lt) => { globe.rotation.y = lt * 0.9; const a = lt * 1.9, x = 1.45 * Math.cos(a), y = 0.25 + 0.4 * Math.sin(a), z = 0.7 * Math.sin(a);
            plane.position.set(x, y, z); plane.rotation.z = Math.atan2(0.4 * Math.cos(a), -1.45 * Math.sin(a)); plane.scale.y = Math.cos(a) < 0 ? -1 : 1; };
        } else if (action === 'surprise') {
          const m = sub([{ pts: Array.from({ length: 28 }, (_, k) => { const r = k % 2 ? 0.78 : 1.3, a = Math.PI / 2 + k * Math.PI / 14; return [r * Math.cos(a), r * Math.sin(a)]; }), fill: ACC },
            { draw: (c) => label(c, '!', 0, 0, 1.5, '800 100px "Playfair Display"', DK) }], G, { seed: 63 });
          P.animate = (lt) => { m.scale.setScalar(0.4 + 0.6 * K.spring(lt - 0.1, 2.8, 0.3)); m.rotation.z = 0.12 * Math.sin(lt * 2); };
        } else if (action === 'celebrate') {
          const m = sub([{ pts: hull([[-0.9, 1.1], [0.9, 1.1], ...ell(0, 0.35, 0.82, 0.8, 30, Math.PI, TAU)]), fill: GOLD }, { pts: rect(-0.14, -0.75, 0.14, -0.4), fill: darken(GOLD, 0.15) },
            { pts: round(rect(-0.62, -1.1, 0.62, -0.72), 1), fill: '#6b4a22' },
            ...[-1, 1].map((s) => ({ pts: ell(s * 0.95, 0.7, 0.36, 0.32, 24), holes: [ell(s * 0.95, 0.7, 0.22, 0.18, 20)], fill: GOLD })),
            { pts: Array.from({ length: 10 }, (_, i) => { const r = i % 2 ? 0.14 : 0.32, a = Math.PI / 2 + i * Math.PI / 5; return [r * Math.cos(a), 0.45 + r * Math.sin(a)]; }), fill: '#fff6d0', cut: false }], G, { seed: 64 });
          m.material.emissive = new THREE.Color(GOLD);
          P.animate = (lt) => { m.material.emissiveIntensity = 0.25 + 0.25 * Math.max(0, Math.sin(lt * 4)); m.rotation.z = 0.05 * Math.sin(lt * 2.2); m.scale.setScalar(0.85 + 0.15 * K.spring(lt, 2.4, 0.35)); };
        } else if (action === 'danger') {
          const tri = [[0, 1.2], [1.25, -0.95], [-1.25, -0.95]];
          const m = sub([{ pts: round(tri, 1), fill: '#f2c230' }, { pts: round([[0, 0.88], [0.95, -0.78], [-0.95, -0.78]], 1), fill: '#f2c230', cut: false, ink: 0.05 },
            { draw: (c) => label(c, '!', 0, -0.12, 1.3, '800 100px "Playfair Display"', DK) }], G, { seed: 65 });
          P.animate = (lt) => { m.rotation.z = 0.08 * Math.sin(lt * 9) * Math.exp(-lt * 0.6); m.scale.setScalar(1 + 0.05 * Math.max(0, Math.sin(lt * 8))); };
        } else if (action === 'sleep') {
          const phi = Math.atan2(0.25, 0.5), outer = [], inner = [];
          for (let k = 0; k <= 120; k++) { const a = phi + TAU * k / 120, p = [Math.cos(a), Math.sin(a)]; if (Math.hypot(p[0] - 0.5, p[1] - 0.25) > 0.85) outer.push(p); }
          for (let k = 120; k >= 0; k--) { const a = phi + TAU * k / 120, p = [0.5 + 0.85 * Math.cos(a), 0.25 + 0.85 * Math.sin(a)]; if (Math.hypot(p[0], p[1]) < 1) inner.push(p); }
          const m = sub([{ pts: outer.concat(inner), fill: '#f3e6a1' }], G, { seed: 66 }); m.material.emissive = new THREE.Color('#f3e6a1'); m.material.emissiveIntensity = 0.35;
          P.animate = (lt) => { m.rotation.z = 0.15 + 0.06 * Math.sin(lt * 1.2); };
        } else if (action === 'build') {
          sub([{ pts: rect(-1.25, -1.17, 1.25, -1.07), fill: '#7a5330' }], G, { seed: 67 });
          const spots = [[-0.74, -0.88], [0, -0.88], [0.74, -0.88], [-0.37, -0.5], [0.37, -0.5], [0, -0.12]];
          const bricks = spots.map((p, k) => { const b = sub([{ pts: rect(-0.35, -0.18, 0.35, 0.18), fill: k % 2 ? '#b5523b' : '#a64a35' }, { line: [[-0.2, 0.06], [0.1, 0.06]], w: 0.02, color: '#7a2f20' }], G, { seed: 68 + k, res: 100 }); b.userData.p = p; return b; });
          P.rods = [[-1.15, -1.07], [1.15, -1.07]]; P.y = 7.3; G.scale.setScalar(1.25);
          P.animate = (lt) => bricks.forEach((b, k) => { const u = seg(lt, 0.15 + 0.3 * k, 0.65 + 0.3 * k, E.outBounce); b.visible = lt > 0.15 + 0.3 * k; b.position.set(b.userData.p[0], b.userData.p[1] + (1 - u) * 2.6, 0.02); });
        } else if (action === 'love') {
          const m = sub(iconArt('heart'), G, { seed: 70 });
          P.animate = (lt) => { const beat = Math.pow(Math.abs(Math.sin(lt * 3.2)), 8); m.scale.setScalar(1 + 0.12 * beat); };
        } else if (action === 'look') {
          const glass = add(new THREE.CircleGeometry(0.6, 40), new THREE.MeshStandardMaterial({ color: '#cfe8ff', transparent: true, opacity: 0.28, roughness: 0.1 }), [0, 0.25, 0], G, false);
          const m = sub([{ pts: ell(0, 0.25, 0.74, 0.74, 44), holes: [ell(0, 0.25, 0.58, 0.58, 40)], fill: '#3a3f4a' }, { pts: limb(0.48, -0.25, 1.15, -1.05, 0.12, 0.15), fill: '#7a5330' }], G, { seed: 71 });
          P.rods = [[-0.5, 1.0], [0.5, 1.0]];
          P.animate = (lt) => { const x = 1.0 * Math.sin(lt * 1.5); m.position.x = glass.position.x = x; m.rotation.z = glass.rotation.z = 0.12 * Math.sin(lt * 1.5 + 1); };
        } else return null;
        P.g = hung(G, Z.hang, P.rods); P.g.visible = false;
        return P;
      }
      const PROPS = {}, OWN = new Set(['talk']);
      const propFor = (a) => { if (OWN.has(a)) return null; if (!(a in PROPS)) PROPS[a] = makeProp(a); return PROPS[a]; };
      // what hangs up top during each beat: the action's prop, or the scene's own icon / speech card
      sceneObjs.forEach((o) => { o.hanger = o.icon ? { g: o.icon, y: o.iconY, kind: 'icon', o, slots: [] } : { g: o.bubble, y: o.bubbleY, kind: 'bubble', o, slots: [] }; });
      const HANGERS = sceneObjs.map((o) => o.hanger), SLOTS = [];
      // a talk beat about something else than the scene's icon shows that subject's icon (cells -> atom, blood -> heart...)
      const ICONH = {};
      const iconHanger = (name) => ICONH[name] ||= (() => { const m = cutout(iconArt(name), { res: 120, seed: 140 + name.length, thick: 0.05 }); m.scale.setScalar(1.1); const g = hung(m, Z.hang, [[-0.5, 1.6], [0.5, 1.6]]); g.visible = false; return { g, y: 6.75, kind: 'icon', slots: [] }; })();
      BEATS.forEach((b) => {
        const o = sceneObjs[b.si], p = propFor(b.action);
        let h = p ? (p.hanger ||= { g: p.g, y: p.y, kind: 'prop', p, slots: [] }) : o.hanger;
        if (!p && o.icon && b.icon && b.icon !== (SC[b.si].icon || 'star')) h = iconHanger(b.icon);
        if (!HANGERS.includes(h)) HANGERS.push(h);
        const last = SLOTS[SLOTS.length - 1];
        if (last && last.h === h) { last.t1 = b.t1; return; }
        const sl = { h, t0: b.t0, t1: b.t1 }; SLOTS.push(sl); h.slots.push(sl); b.slot = sl;
      });
      SLOTS[0].first = true; SLOTS[SLOTS.length - 1].last = true;
      HANGERS.forEach((h) => { h.g.visible = false; });


      // ---- neon line art: the beat's subject as a glowing outline, drawn on behind the prop (set "neon": false in the job to turn it off)
      const circ = (cx, cy, r, n = 40) => { const q = ell(cx, cy, r, r, n); q.push(q[0]); return q; };
      const box = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]];
      const heartPts = Array.from({ length: 65 }, (_, i) => { const a = TAU * i / 64; return [1.15 * 16 * Math.sin(a) ** 3 / 17, 1.15 * (13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a)) / 17 + 0.05]; });
      const spiky = Array.from({ length: 33 }, (_, i) => { const r = i % 2 ? 0.62 : 1.15, a = Math.PI / 2 + i * Math.PI / 16; return [r * Math.cos(a), r * Math.sin(a)]; });
      const NEON_ART = {
        walk: [circ(0.05, 0.95, 0.2, 20), [[0.05, 0.75], [0, 0.05]], [[-0.5, 0.45], [0.05, 0.6], [0.6, 0.3]], [[0, 0.05], [-0.45, -0.55], [-0.5, -1]], [[0, 0.05], [0.4, -0.5], [0.7, -0.95]]],
        run: [circ(0.4, 0.95, 0.2, 20), [[0.3, 0.72], [-0.1, 0]], [[0.9, 0.5], [0.35, 0.55], [-0.2, 0.3]], [[-0.1, 0], [0.45, -0.3], [0.2, -0.95]], [[-0.1, 0], [-0.6, -0.4], [-1.1, -0.2]], [[-1.2, 0.85], [-0.6, 0.85]], [[-1.3, 0.45], [-0.75, 0.45]]],
        money: [circ(0, 0, 1.0), circ(0, 0, 0.82), [[0.35, 0.4], [0.2, 0.5], [-0.2, 0.5], [-0.35, 0.3], [-0.2, 0.05], [0.2, -0.05], [0.35, -0.3], [0.2, -0.5], [-0.2, -0.5], [-0.35, -0.4]], [[0, 0.7], [0, -0.7]]],
        grow: [[[-1.1, 1.0], [-1.1, -1.0], [1.1, -1.0]], [[-0.9, -0.7], [-0.3, -0.2], [0.1, -0.45], [0.8, 0.5]], [[0.4, 0.5], [0.8, 0.5], [0.8, 0.1]]],
        shrink: [[[-1.1, 1.0], [-1.1, -1.0], [1.1, -1.0]], [[-0.9, 0.7], [-0.3, 0.2], [0.1, 0.45], [0.8, -0.5]], [[0.4, -0.5], [0.8, -0.5], [0.8, -0.1]]],
        time: [circ(0, 0, 1.0, 48), ...Array.from({ length: 12 }, (_, k) => { const a = k * Math.PI / 6; return [[0.82 * Math.cos(a), 0.82 * Math.sin(a)], [0.94 * Math.cos(a), 0.94 * Math.sin(a)]]; }), [[0, 0], [0, 0.62]], [[0, 0], [0.42, 0.2]]],
        think: [circ(-0.5, 0.45, 0.45, 28), circ(0.1, 0.7, 0.55, 32), circ(0.7, 0.4, 0.45, 28), circ(-0.55, -0.35, 0.15, 14), circ(-0.85, -0.75, 0.09, 10), ell(0.1, 0.8, 0.2, 0.2, 16, Math.PI * 0.9, -Math.PI * 0.5), [[0.1, 0.6], [0.1, 0.4]], circ(0.1, 0.26, 0.035, 8)],
        idea: [ell(0, 0.35, 0.62, 0.62, 34, -0.97, 4.11), [[0.28, -0.2], [0.28, -0.6]], [[-0.28, -0.2], [-0.28, -0.6]], [[-0.3, -0.65], [0.3, -0.65]], [[-0.25, -0.85], [0.25, -0.85]], [[-0.2, -0.2], [-0.1, 0.3], [0, 0.1], [0.1, 0.3], [0.2, -0.2]],
          ...[0, 0.6, 1.2, 1.94, 2.54, 3.14].map((a) => [[0.82 * Math.cos(a), 0.35 + 0.82 * Math.sin(a)], [1.08 * Math.cos(a), 0.35 + 1.08 * Math.sin(a)]])],
        travel: [circ(0, 0, 1.0, 48), ell(0, 0, 0.4, 1.0, 30).concat([[0.4, 0]]), [[-1, 0], [1, 0]], [[-0.87, 0.5], [0.87, 0.5]], [[-0.87, -0.5], [0.87, -0.5]]],
        surprise: [spiky, [[0, 0.5], [0, -0.05]], circ(0, -0.32, 0.05, 10)],
        celebrate: [[[-0.6, 0.9], [0.6, 0.9], [0.55, 0.2], [0.3, -0.15], [-0.3, -0.15], [-0.55, 0.2], [-0.6, 0.9]], ell(0.62, 0.55, 0.35, 0.3, 12, -Math.PI / 2, Math.PI / 2), ell(-0.62, 0.55, 0.35, 0.3, 12, Math.PI / 2, Math.PI * 1.5), [[0, -0.15], [0, -0.6]], box(-0.5, -0.95, 0.5, -0.6), [[1.0, 1.0], [1.0, 1.3]], [[0.85, 1.15], [1.15, 1.15]], [[-1.0, 0.95], [-1.0, 1.25]], [[-1.15, 1.1], [-0.85, 1.1]]],
        danger: [[[0, 1.05], [1.1, -0.85], [-1.1, -0.85], [0, 1.05]], [[0, 0.55], [0, -0.2]], circ(0, -0.55, 0.06, 10)],
        sleep: [ell(0, 0, 0.9, 0.9, 34, 0.9, 5.38).concat(ell(0.45, 0, 0.709, 0.709, 30, 4.87, 1.41)), [[1.0, 1.3], [1.3, 1.3], [1.0, 1.0], [1.3, 1.0]], [[0.6, 0.8], [0.9, 0.8], [0.6, 0.5], [0.9, 0.5]]],
        build: [box(-1.2, -1, -0.2, -0.4), box(-0.2, -1, 0.8, -0.4), box(0.8, -1, 1.2, -0.4), box(-1.2, -0.4, -0.7, 0.2), box(-0.7, -0.4, 0.3, 0.2), box(0.3, -0.4, 1.2, 0.2), box(-0.5, 0.2, 0.5, 0.8)],
        love: [heartPts],
        look: [circ(-0.2, 0.2, 0.7, 40), [[0.3, -0.3], [1.0, -1.0]], ell(-0.2, 0.2, 0.5, 0.5, 10, 1.8, 2.6)],
      };
      const NEON_COL = { money: '#ffd24a', danger: '#ff4455', love: '#ff5fa0', sleep: '#8196ff', idea: '#fff07a', celebrate: '#ffd24a', travel: '#6fd0ff', time: '#7ff0ff', grow: '#5dff9a', shrink: '#ff6a78', think: '#c9a0ff', surprise: '#ffe14d', look: '#7ff0ff', build: '#ffb066' };
      const NEONS = {};
      function makeNeon(action) {   // each path becomes three thin ribbons (core + two soft halos) that a draw-on reveals via drawRange
        const col = new THREE.Color(NEON_COL[action] || ACC), core = col.clone().lerp(new THREE.Color('#ffffff'), 0.5).multiplyScalar(2.4), g = new THREE.Group(), parts = [];
        const layers = [[0.05, core, 1], [0.13, col.clone().multiplyScalar(1.6), 0.38], [0.3, col.clone().multiplyScalar(1.1), 0.12]];
        for (const path of NEON_ART[action]) {
          if (path.length < 2) continue;
          for (const [w, c, op] of layers) {
            const P = [], I = [], n = path.length;
            path.forEach((q, i) => {
              const a = path[Math.max(0, i - 1)], b = path[Math.min(n - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1, h = w / 2;
              P.push(q[0] - dy / l * h, q[1] + dx / l * h, 0, q[0] + dy / l * h, q[1] - dx / l * h, 0);
              if (i) I.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i - 1, 2 * i + 1, 2 * i);
            });
            const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); geo.setIndex(I);
            const mat = new THREE.MeshBasicMaterial({ color: c, transparent: true, opacity: op, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide });
            const m = new THREE.Mesh(geo, mat); m.renderOrder = 5; g.add(m); parts.push({ m, quads: n - 1, op, path });
          }
        }
        g.visible = false; scene.add(g);
        return { g, parts };
      }
      const NEON_SLOTS = [];
      if (JOB.neon !== false) BEATS.forEach((b) => { if (!NEON_ART[b.action]) return; const l = NEON_SLOTS[NEON_SLOTS.length - 1]; if (l && l.action === b.action && b.t0 <= l.t1 + 0.05) l.t1 = b.t1; else NEON_SLOTS.push({ action: b.action, t0: b.t0, t1: b.t1 }); });
      function neonAt(t) {
        const sl = NEON_SLOTS.findLast((x) => t >= x.t0 && t < x.t1 + 0.25);
        for (const a in NEONS) if (!sl || sl.action !== a) NEONS[a].g.visible = false;
        if (!sl) return;
        const N = NEONS[sl.action] ||= makeNeon(sl.action), lt = t - sl.t0, draw = E.inOut(seg(lt, 0.05, 0.75)), out = 1 - seg(t, sl.t1 - 0.1, sl.t1 + 0.25);
        const flick = lt < 0.5 ? (Math.sin(lt * 90) > -0.2 || lt > 0.35 ? 1 : 0.35) : 1, hum = 0.94 + 0.06 * Math.sin(t * 7.3);
        N.g.visible = draw > 0 && out > 0;
        N.g.position.set(0, 6.3 + 0.05 * Math.sin(t * 1.1), Z.wall + 0.1); N.g.scale.setScalar(1.7 * (0.96 + 0.04 * E.out(seg(lt, 0, 0.5)))); N.g.rotation.z = 0.03 * Math.sin(t * 0.8);
        N.parts.forEach((p) => { p.m.geometry.setDrawRange(0, Math.ceil(p.quads * draw) * 6); p.m.material.opacity = p.op * flick * hum * out; });
      }

      // ---- small things around the actor: [count, art, seed]
      const crowd = (n, art, seed, o = {}) => { const base = cutout(art, { res: o.res || 110, seed, thick: o.thick || 0.03 }); base.visible = false;
        return Array.from({ length: n }, (_, k) => { const m = base.clone(); m.visible = false; scene.add(m); const r = K.rng(seed * 31 + k); return { m, a: r(), b: r(), c: r(), d: r() }; }); };
      const SWARM = {
        coin: crowd(16, [{ pts: ell(0, 0, 0.2, 0.2, 22), fill: GOLD }, { pts: ell(0, 0, 0.14, 0.14, 18), fill: lighten(GOLD, 0.25), cut: false, ink: 0.008 }, { draw: (c) => label(c, '$', 0, -0.01, 0.2, '800 100px "Playfair Display"', '#8a6410') }], 81, { thick: 0.04 }),
        heart: crowd(8, [{ pts: Array.from({ length: 40 }, (_, i) => { const a = TAU * i / 40; return [0.2 * 16 * Math.sin(a) ** 3 / 17, 0.2 * (13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a)) / 17]; }), fill: SEC }], 82),
        z: crowd(3, [{ draw: (c) => label(c, 'Z', 0, 0, 0.5, '800 100px "Playfair Display"', '#e8eefc') }, { pts: [[-0.17, 0.2], [0.17, 0.2], [0.17, 0.12], [-0.05, -0.12], [0.17, -0.12], [0.17, -0.2], [-0.17, -0.2], [-0.17, -0.12], [0.05, 0.12], [-0.17, 0.12]], fill: '#e8eefc' }], 83),
        q: crowd(3, quest(0.5, PAPER), 84), bang: crowd(2, bang(0.55, '#f2c230'), 85),
        puff: crowd(6, [{ pts: round(ell(0, 0, 0.22, 0.16, 10), 1), fill: '#d9cbb0', ink: 0 }], 86),
      };
      const confetti = Array.from({ length: 42 }, (_, k) => { const r = K.rng(900 + k), m = add(new THREE.PlaneGeometry(0.09, 0.15), new THREE.MeshStandardMaterial({ color: [ACC, SEC, GOLD, '#ffffff', RED][k % 5], roughness: 0.6, side: THREE.DoubleSide }), [0, 0, 0], scene, false); m.visible = false; return { m, a: r(), b: r(), c: r(), d: r() }; });
      const allSmall = [...Object.values(SWARM).flat(), ...confetti];
      // rain/rise helper: item i of a stream that keeps going during [t0, t1] (period P seconds, nothing new starts after t1)
      const life = (t, t0, t1, P, off) => { const ph = t - t0 - off * P; if (ph < 0) return -1; const n = Math.floor(ph / P); return t0 + off * P + n * P > t1 ? -1 : (ph % P) / P; };
      function smallThings(t, b, dot) {
        allSmall.forEach((s) => { s.m.visible = false; });
        // a stream keeps going until it has run its course, even into the next beat
        for (const k of [beatAt(t) - 1, beatAt(t)]) {
          const bb = BEATS[k]; if (!bb) continue;
          const { t0, t1, action } = bb;
          if (action === 'money') SWARM.coin.forEach((s, i) => { const u = life(t, t0, t1, 2.2, s.a); if (u < 0) return; s.m.visible = true; s.m.position.set(-2.5 + 5 * ((i + 0.5) / 16) + 0.3 * (s.b - 0.5), 10 - 10.5 * u, -1.2 + 1.6 * s.c); s.m.rotation.set(0, (t * (3 + 4 * s.d)) + s.a * 6, 0.3 * (s.b - 0.5)); });
          if (action === 'celebrate') confetti.forEach((s, i) => { const u = life(t, t0, t1, 3.2, s.a); if (u < 0) return; s.m.visible = true; s.m.position.set(-2.6 + 5.2 * ((i + 0.5) / 42) + 0.4 * Math.sin(t * 2 + s.b * 9), 10 - 10.5 * u, -1.3 + 1.8 * s.c); s.m.rotation.set(t * (2 + 3 * s.d), t * (1.5 + 2 * s.b), t * 2 * s.c); });
          if (action === 'love') SWARM.heart.forEach((s) => { const u = life(t, t0, t1, 2.0, s.a); if (u < 0) return; s.m.visible = true; s.m.position.set(dot.x + 1.4 * (s.b - 0.5) + 0.15 * Math.sin(t * 3 + s.c * 9), dot.top + 2.4 * u, Z.actor + 0.3); s.m.scale.setScalar(Math.sin(Math.PI * u) * (0.8 + 0.5 * s.d)); });
          if (action === 'sleep') SWARM.z.forEach((s, i) => { const u = life(t, t0, t1, 2.1, i / 3); if (u < 0) return; s.m.visible = true; s.m.position.set(dot.x + 0.3 + 0.9 * u, dot.top + 0.1 + 1.6 * u, Z.actor + 0.3); s.m.scale.setScalar(0.5 + 0.9 * u); s.m.rotation.z = 0.25 * Math.sin(t * 2 + i); });
        }
        if (b.action === 'think') SWARM.q.forEach((s, i) => { const lt = t - b.t0, k = seg(lt, 0.15 + 0.2 * i, 0.5 + 0.2 * i, E.outBack); if (k <= 0) return; s.m.visible = true; s.m.position.set(dot.x + (i - 1) * 0.55, dot.top + 0.35 + 0.15 * Math.sin(t * 2.5 + i * 2) + (i === 1 ? 0.25 : 0), Z.actor + 0.3); s.m.scale.setScalar(k * dot.sc); s.m.rotation.z = 0.2 * Math.sin(t * 1.7 + i); });
        if (b.action === 'surprise' || b.action === 'danger') SWARM.bang.forEach((s, i) => { const lt = t - b.t0, k = seg(lt, 0.05 + 0.12 * i, 0.4 + 0.12 * i, E.outBack); if (k <= 0) return; s.m.visible = true; s.m.position.set(dot.x + (i ? 0.45 : -0.45), dot.top + 0.4 + (i ? 0.15 : 0), Z.actor + 0.3); s.m.scale.setScalar(k * dot.sc * (1 + 0.08 * Math.sin(t * 14 + i))); s.m.rotation.z = (i ? -0.25 : 0.25); });
        if (b.action === 'run' && dot.moving) SWARM.puff.forEach((s, i) => { const u = ((t * 2.4 + i / 6) % 1); s.m.visible = true; s.m.position.set(dot.x - dot.dir * (0.4 + 1.0 * u), 0.15 + 0.35 * u, Z.actor + 0.15); s.m.scale.setScalar((1 - u) * (0.7 + 0.6 * s.a) * dot.sc + 0.01); });
      }

      // ---- the actor's blocking: where Dot goes in each beat (precomputed, so any frame can be drawn on its own)
      const HOME = (tpl) => posesOf(tpl);
      let atX = HOME(SC[0].template || 'icon')[0], talkSide = atX > 0 ? -1 : 1;
      const BLOCK = BEATS.map((b) => {
        const tpl = SC[b.si].template || 'icon', mas = tpl === 'mascot', home = HOME(tpl)[0], dur = b.t1 - b.t0, x0 = atX;
        let x1 = x0, move = Math.min(0.9, dur * 0.5);
        if (b.action === 'walk' || b.action === 'run') { x1 = (x0 > 0 ? -1 : 1) * (mas ? 1.7 : 2.0); move = b.action === 'run' ? Math.min(1.5, dur * 0.75) : Math.max(0.9, dur * 0.92); }
        else if (b.action === 'talk') { x1 = mas ? home + 0.5 * talkSide : 1.55 * talkSide; talkSide = -talkSide; }
        else x1 = mas ? home : (Math.abs(x0) < 0.9 ? -1.55 : Math.sign(x0) * 1.55);
        if (Math.abs(x1 - x0) < 0.05) move = 0;
        atX = x1; return { x0, x1, move };
      });
      const footArt = () => [{ pts: ell(0, 0, 0.3, 0.12, 16), fill: darken(PAL.mascot, 0.35) }];
      const feet = [-1, 1].map((sd) => { const f = cutout(footArt(), { res: 360, seed: 7, thick: 0.04, parent: dotG }); f.position.set(sd * 0.42, 0.11, 0.04); return f; });
      // when the easel is on stage: every non-mascot scene, and a mascot scene from a beat that says a number
      const EASEL_ON = [];
      SC.forEach((s) => { if ((s.template || 'icon') !== 'mascot') EASEL_ON.push([s.start_s, s.end_s]); });
      BEATS.forEach((b) => { if (b.number && (SC[b.si].template || 'icon') === 'mascot') EASEL_ON.push([b.t0, SC[b.si].end_s]); });
      EASEL_ON.sort((a, b) => a[0] - b[0]);
      const EON = []; EASEL_ON.forEach((iv) => { const l = EON[EON.length - 1]; if (l && iv[0] <= l[1] + 0.8) l[1] = Math.max(l[1], iv[1]); else EON.push(iv.slice()); });
      const easelUp = (t) => Math.max(0, ...EON.map(([a, b]) => (a <= 0.05 ? 1 : seg(t, a - 0.1, a + 0.45, E.out)) * (b >= D - 0.05 ? 1 : 1 - seg(t, b - 0.1, b + 0.45, E.in))));
      const CAM = JOB.camera_moves === false ? null : window.STAGE_SHOTS({ K, BEATS, SC, D, FPS: JOB.fps || 30, easelUp });
      const MOOD = { danger: ['#ff3a2a', 1.15], sleep: ['#3d55d6', 0.5], money: ['#ffc23a', 1.1], idea: ['#fff0b8', 1.2], celebrate: [null, 1.2], love: ['#ff6f9a', 1.0], travel: ['#7fc0ff', 1.0] };

      return {
        update(t) {
          const lag = 0.14 * Math.exp(-2.2 * t) * Math.sin(TAU * 0.85 * t + 0.6);
          curtains[0].userData.set(OPEN_X, lag); curtains[1].userData.set(OPEN_X, lag);
          const u = t / D;
          if (!CAM) {   // one slow move from the stalls: a little left to start, easing back and across, then in and up with the action
            K.look(camera, [0.55 - 1.0 * K.smooth(0, 0.6, u) + 0.35 * u, 3.5 + 1.1 * u, 14.6 - 1.7 * K.smooth(0.15, 1, u)], [0.05, 3.2 + 0.7 * u, -1.5], 40);
            K.focus(camera, [0, 3.2, -1.5], 0.01);
          }

          const iNow = sceneAt(t), sNow = SC[iNow], tplNow = sNow.template || 'icon';
          sceneObjs.forEach((o) => {
            const s = o.s, s0 = s.start_s, s1 = s.end_s, first = o.i === 0, last = o.i === SC.length - 1;
            const vis = t > s0 - 1.2 && t < s1 + 1.3; o.all.forEach((m) => (m.visible = vis)); if (o.card) o.card.visible = vis;
            if (!vis) return;
            const inK = first ? 1 : seg(t, s0 - 0.3, s0 + 0.7, E.outQuint), outK = last ? 0 : seg(t, s1 - 0.3, s1 + 0.7, E.in);
            const off = (1 - inK) * 9 * o.side - outK * 9 * o.side;
            o.back.position.x = off; o.far.position.x = off * 1.15; o.near.position.x = off * 1.3;
            if (o.card) {
              const pulled = last ? 0 : 6.5 * seg(t, s1 - 0.35, s1 + 0.1, E.in), come = first ? 1 : seg(t, s0 + 0.1, s0 + 0.55, E.out);
              o.card.position.x = pulled; o.card.position.y = EASEL.y + (1 - come) * -0.6; o.card.visible = vis && come > 0.01;
              // the number on the card: the latest beat of this scene that says one counts up from when it is said
              let num = null, from = s0, k0 = 0.5;
              if (s.number && o.tpl === 'big_number') num = s.number;
              for (const b of BEATS) if (b.si === o.i && b.number && b.numAt <= t) {   // nothing shows before it is said
                num = b.number; from = b.numAt; k0 = 0; }
              const key = num ? num + '|' + String(countUp(num, seg(t - from, k0, k0 + 1, E.out))) : '';
              if (o.cardKey !== key && (num || o.cardKey)) { o.cardKey = key; const shown = key.split('|')[1]; o.cardTex.redraw((c, W, H) => drawCard(c, W, H, o.emph, num, num ? shown : undefined)); }
            }
          });
          // up in the flies: the prop (or scene icon) of the beat being spoken, flown in and out on its rods
          const kB = beatAt(t), bNow = BEATS[kB], lt = t - bNow.t0;
          let aimY = 6.3;
          HANGERS.forEach((h) => {
            const sl = h.slots.find((x) => t > x.t0 - 0.8 && t < x.t1 + 0.3);
            if (!sl) { h.g.visible = false; return; }
            h.g.visible = true;
            const dropIn = sl.first ? 1 : seg(t, sl.t0 - 0.15, sl.t0 + 0.6, E.outBack), flyOut = sl.last ? 0 : seg(t, sl.t1 - 0.3, sl.t1 + 0.25, E.in);
            const lift = (1 - dropIn) * 7 + flyOut * 7, ph = h.o ? h.o.i : 2.5, sd = h.o ? h.o.side : 1;
            h.g.position.x = 0.05 * Math.sin(t * 0.9 + ph); h.g.position.y = h.y + lift + 0.08 * Math.sin(t * 1.7 + ph);
            h.g.rotation.z = (h.kind === 'bubble' ? 0.03 * Math.sin(t * 0.9 + ph) : 0.06 * Math.sin(t * 0.8 + ph)) + (1 - dropIn) * 0.15 * sd;
            if (h.p) h.p.animate(Math.max(0, t - sl.t0));
            else { const nb = BEATS.find((b) => b.t0 > sl.t0 + 0.1 && b.t0 <= t && t < b.t0 + 0.8); h.g.rotation.y = nb ? TAU * seg(t, nb.t0, nb.t0 + 0.7, E.inOut) : 0; }   // a new phrase on the same subject: the card turns round once
            if (t >= sl.t0 - 0.2 && t < sl.t1) aimY = h.y;
          });
          neonAt(t);
          // the actor: walks where the beat takes it, hops while it talks, and acts the beat out
          const tplPrev = iNow ? (SC[iNow - 1].template || 'icon') : tplNow, local = Math.max(0, t - sNow.start_s), e = E.outBack(K.clamp(local / 0.7));
          const sc = K.lerp(posesOf(tplPrev)[1], posesOf(tplNow)[1], e), blk = BLOCK[kB], act = bNow.action;
          const mv = blk.move ? K.clamp(lt / blk.move) : 1, moving = blk.move > 0 && lt < blk.move, run = act === 'run' && moving;
          const walking = (act === 'walk' || act === 'run') && moving, dir = Math.sign(blk.x1 - blk.x0) || 1;
          let x = K.lerp(blk.x0, blk.x1, walking ? 0.5 - 0.5 * Math.cos(Math.PI * mv) : E.inOut(mv)), y = 0, rot = 0.05 * Math.sin(t * 1.3), sq = 0, air = 0;
          const gait = lt * TAU * (run ? 2.6 : 1.6);
          if (moving) { air = (run ? 0.2 : 0.07) * Math.abs(Math.sin(gait)); y = air; rot = -dir * (run ? 0.2 : 0.08); }
          else {
            const hop = { talk: 0.6, money: 0.85, celebrate: 1.0, love: 0.4, idea: 0.5, surprise: 0.4 }[act] || 0, rate = act === 'celebrate' ? 0.5 : 0.72;
            const p = (t / rate) % 1; air = 4 * p * (1 - p); const near = Math.min(p, 1 - p); sq = hop ? Math.exp(-((near / 0.07) ** 2)) : 0;
            y = hop * air;
            if (act === 'surprise' && lt < 0.7) { y = 1.1 * Math.sin(Math.PI * K.clamp((lt - 0.05) / 0.6)); sq = 0; }
            if (act === 'think') rot = 0.12 * Math.sin(t * 1.6);
            if (act === 'sleep') rot = 0.2 + 0.02 * Math.sin(t * 1.4);
            if (act === 'danger') x += 0.035 * Math.sin(t * 57);
            if (['grow', 'shrink', 'time', 'travel', 'build', 'look'].includes(act)) rot = 0.1 * Math.sin(t * 0.9) - 0.06 * Math.sign(x);
          }
          const scE = tplNow === 'mascot' ? K.lerp(sc, 0.8, easelUp(t)) : sc;   // a big mascot steps back when the easel comes up
          dotG.position.x = x; dotG.position.y = y * scE; dotG.scale.setScalar(scE);
          const breath = act === 'sleep' && !moving ? 0.04 * Math.sin(t * 2) : 0;
          dotCard.scale.set(1 + 0.18 * sq - 0.05 * air + breath, 1 - 0.2 * sq + 0.07 * air + breath, 1); dotCard.rotation.z = rot;
          feet.forEach((f, i) => { const ph = gait + i * Math.PI; f.position.x = (i ? 1 : -1) * 0.42 + (moving ? (run ? 0.24 : 0.16) * Math.sin(ph) * dir : 0); f.position.y = 0.11 + (moving ? (run ? 0.22 : 0.13) * Math.max(0, Math.cos(ph)) : 0); f.rotation.z = moving ? -0.3 * Math.max(0, Math.cos(ph)) * dir : 0; });
          const blink = act === 'sleep' && !moving ? 0.1 : (t % 3.1) < 0.12 ? 0.1 : act === 'surprise' && lt < 1.2 ? 1.3 : 1; eyes.forEach((m) => { m.scale.y = blink; m.scale.x = blink > 1 ? 1.2 : 1; });
          const open = act === 'sleep' ? 0.05 : speaking(t) ? 0.35 + 0.65 * Math.abs(Math.sin(t * 22)) : 0.15; mouth.scale.set(1 - 0.25 * open, 0.3 + 0.9 * open, 1);
          smallThings(t, bNow, { x, top: (y + 2.05) * scE, sc: scE, moving: walking, dir });
          if (CAM) {   // the shot of this beat, cut on the beat and moving inside it
            const c = CAM.at(t, { dx: x, dy: y * scE, ds: scE, hy: aimY });
            K.look(camera, c.pos, c.at, c.fov, c.roll); K.focus(camera, c.at, 0.01);
          }

          // ---- the lighting plot
          let wl = 0.4 * (1 - 0.45 * Math.max(...SC.map((s, i) => (i ? Math.sin(Math.PI * seg(t, s.start_s - 0.3, s.start_s + 0.7)) : 0)))), wc = washTint(t);
          const mood = MOOD[act];
          if (mood) {   // the lamps take the beat's mood (red for danger, blue for sleep, gold for money...)
            const mk = Math.min(seg(lt, 0, 0.5), 1 - seg(t, bNow.t1 - 0.35, bNow.t1)) * (act === 'danger' ? 0.55 + 0.45 * Math.sin(t * 7) : 1);
            const col = mood[0] ? rgb(mood[0]) : rgb(TINT(Math.floor(t * 3)));
            wc = mix3(wc, col, 0.75 * mk); wl *= K.lerp(1, mood[1], mk);
          }
          const actor = [x, 1.0 * scE + 0.3, Z.actor];
          const up = easelUp(t);
          easelG.position.y = -6 * (1 - up); easelG.position.z = Z.easel;
          const iconAim = [0, aimY, Z.hang];
          follow.set(iconAim, 0.8, { color: WARM, angle: 0.15 });
          follow2.set(actor, 0.7, { color: WARM, angle: 0.085, reach: 1.2 });
          wash.forEach((L, i) => L.set([(i ? -1 : 1) * 1.2, 3.8, -1.8], wl, { color: wc }));
          top.set([0, 1.5, Z.hang], 0.5, { color: mixHexRgb('#ffffff', TINT(iNow), 0.3), angle: 0.2, reach: 6 });
          cardLamp.set([0, EASEL.y, Z.easel], 0.62 * up, { color: WARM });
          horizon.forEach((l) => { l.intensity = 0; });
          lamps.forEach((L, i) => {
            L.uni.uTime.value = t; L.uni.uSeed.value = (t * 977) % 61;
            dustU.uA.value[i].copy(L.apex); dustU.uD.value[i].copy(L.dir); dustU.uC.value[i].copy(L.color).multiplyScalar(L.level * (L.o.dust == null ? 1 : L.o.dust) * 5);
            dustU.uK.value[i].set(L.cosO, L.cosI, L.uni.uNear.value);
          });
          dustU.uTime.value = t;
        },
      };
    },
  });
  function countUp(number, k) { const m = /\d[\d,]*(?:\.\d+)?/.exec(number || ''); if (!m || k >= 1) return number; const raw = m[0].replace(/,/g, ''), dec = raw.includes('.') ? raw.split('.')[1].length : 0; let s = (parseFloat(raw) * K_.ease.out(k)).toFixed(dec); if (number.includes(',')) s = Number(s).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec }); return number.slice(0, m.index) + s + number.slice(m.index + m[0].length); }
  const K_ = window.K;
})();
