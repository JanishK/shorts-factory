// Camera for the Spotlight Stage: a shot per beat, cut on the beat, and the camera moving inside every shot
// (dolly, orbit, push-in, tilt, tracking, low and high angles). Turn it off with "camera_moves": false in the job
// (the old single slow move from the stalls).
// window.STAGE_SHOTS(helpers) -> { shots, at(t, actor) -> { pos, at, fov, roll } }
//   actor: { dx, dy, ds, hy }  Dot's x, hop height and scale, and the height of what hangs in the flies right now.
window.STAGE_SHOTS = function (h) {
  const { K, BEATS, SC, D, FPS, easelUp } = h;
  const E = K.ease, seg = K.seg;
  // Which shots suit a beat. With the easel card up, the middle of the picture is the card: shots from low down or
  // from above would put the card in front of Dot, so they are only used while it is away.
  const HIT = new Set(['surprise', 'danger']), CLOSE = new Set(['think', 'sleep', 'love']), MOVE = new Set(['walk', 'run']);
  const PROP = new Set(['money', 'time', 'idea', 'build', 'grow', 'shrink', 'travel', 'celebrate', 'look']);
  const CYCLE = { easel: ['medium', 'tilt', 'orbit', 'close', 'two'], open: ['medium', 'low', 'high', 'tilt', 'close', 'two'] };
  const PROP_CYCLE = { easel: ['tilt', 'two', 'orbit'], open: ['tilt', 'low', 'two'] };
  const shots = [];
  let side = 1, n = 0;
  const add = (type, t0, t1, b) => {
    const prev = shots[shots.length - 1];
    if (prev && prev.type === type && !['card', 'track'].includes(type)) type = type === 'medium' ? 'two' : 'medium';   // never the same framing twice in a row
    side = -side; shots.push({ type, t0, t1, side, action: b.action, easel: easelUp(Math.min(t1, t0 + 0.6)) > 0.4 });
  };
  BEATS.forEach((b, k) => {
    const easel = easelUp(Math.min(b.t1, b.t0 + 0.6)) > 0.4 ? 'easel' : 'open';
    const newScene = k > 0 && BEATS[k - 1].si !== b.si;
    let type;
    if (k === 0) type = 'wide';
    else if (b.number) type = 'card';                                  // a number being said: the easel card must be readable
    else if (newScene) type = (b.si % 2 ? 'orbit' : 'wide');           // a new place: show the whole new set
    else if (MOVE.has(b.action)) type = 'track';
    else if (HIT.has(b.action)) type = 'hit';
    else if (CLOSE.has(b.action)) type = 'close';
    else if (PROP.has(b.action)) type = PROP_CYCLE[easel][n++ % PROP_CYCLE[easel].length];
    else type = CYCLE[easel][n++ % CYCLE[easel].length];
    const dur = b.t1 - b.t0;
    if (dur > 4.6 && !['card', 'track', 'hit'].includes(type)) {      // a long phrase gets a second angle half way
      const mid = b.t0 + dur / 2; add(type, b.t0, mid, b);
      add(CYCLE[easel][n++ % CYCLE[easel].length], mid, b.t1, b);
    } else add(type, b.t0, b.t1, b);
  });
  shots[0].t0 = 0; shots[shots.length - 1].t1 = Math.max(D, shots[shots.length - 1].t1) + 1;
  // the shot of a frame is picked from the frame's own time, so the motion-blur sub-frames of one frame never mix two shots
  const shotAt = (t) => { const tf = Math.round(t * FPS) / FPS + 1e-4; for (const s of shots) if (tf < s.t1) return s; return shots[shots.length - 1]; };
  const lerp3 = (a, b, k) => [K.lerp(a[0], b[0], k), K.lerp(a[1], b[1], k), K.lerp(a[2], b[2], k)];

  function at(t, a) {
    const s = shotAt(t), len = Math.max(0.6, s.t1 - s.t0), u = K.clamp((t - s.t0) / len), e = E.inOut(u), sd = s.side;
    const { dx, dy, ds, hy } = a;
    const hand = [0.025 * Math.sin(t * 0.83 + 1.3), 0.02 * Math.sin(t * 1.21), 0];   // a little life, as if hand-operated
    let pos, tgt, fov = 40, roll = 0;
    switch (s.type) {
      case 'wide':   // the whole stage from the stalls, slowly pushing in and drifting across
        pos = [sd * (0.6 - 1.1 * e), 3.7 + 0.3 * e, 14.9 - 1.4 * e]; tgt = [0.05, 3.7 + 0.15 * e, -1.5]; break;
      case 'orbit': { // round the stage on an arc
        const ang = sd * (0.24 - 0.42 * e), rad = 15.2 - 0.8 * e;
        pos = [Math.sin(ang) * rad, 4.1 - 0.3 * e, -1.5 + Math.cos(ang) * rad]; tgt = [0, 3.8, -1.5]; break;
      }
      case 'card':   // straight on to the easel card while the number counts up
        pos = [sd * 0.3 * (1 - e), 4.15, 13.6 - 1.0 * e]; tgt = [0, 4.1, -0.2]; break;
      case 'medium': // Dot and a slice of the set, dollying in
        if (s.easel) { pos = [dx + sd * (1.0 - 0.6 * e), 1.2 * ds + 0.35, -0.5 + (6.2 - 0.9 * e) * Math.max(0.85, ds)]; tgt = [dx + sd * 0.1, 1.0 * ds + 0.3 * dy, -0.5]; }   // tight enough to leave the card out
        else { pos = [dx * 0.8 + sd * (1.2 - 0.7 * e), 1.6 * ds + 0.6, -0.5 + (8.6 - 1.2 * e) * Math.max(0.85, ds)]; tgt = [dx * 0.85 + sd * 0.15, 1.45 * ds + 0.3 * dy, -0.7]; }
        fov = 38; break;
      case 'close':  // a slow push in on Dot's face
        pos = [dx + sd * (0.45 - 0.25 * e), 1.3 * ds + 0.25, -0.5 + (5.4 - 1.0 * e) * ds]; tgt = [dx, 1.05 * ds + 0.5 * dy, -0.5]; fov = 34; break;
      case 'hit': {  // a fast push in with a tilt of the horizon: something shocking was just said
        const k = seg(t - s.t0, 0, 0.45, E.outQuint);
        pos = [dx + sd * 0.3, 1.3 * ds + 0.2, -0.5 + K.lerp(8.5, 4.6, k) * ds - 0.3 * e]; tgt = [dx, 1.05 * ds + 0.5 * dy, -0.5]; fov = 34;
        roll = (s.action === 'danger' ? 0.09 : 0.05) * sd * k; break;
      }
      case 'low':    // from the floor looking up: Dot looks big, the prop hangs above
        pos = [dx + sd * 1.3, 0.38, 5.4 - 0.9 * e]; tgt = [dx * 0.5, 2.9 + 0.4 * e, -1.2]; fov = 46; break;
      case 'high':   // from the flies looking down on the boards
        pos = [sd * (1.9 - 1.3 * e), 9.2 - 0.7 * e, 9.6]; tgt = [dx * 0.6, 1.6, -0.9]; break;
      case 'tilt':   // starts on Dot and tilts up to what hangs in the flies
        pos = [sd * 0.6, 2.6 + 3.4 * e, 12.6 - 0.8 * e]; tgt = lerp3([dx, 1.3 * ds, -0.5], [0, hy, -1.9], e); fov = 38; break;
      case 'two':    // Dot below and the prop above in one tall frame, trucking sideways
        pos = [sd * (1.0 - 1.6 * e), 4.0, 12.6 - 0.6 * e]; tgt = [dx * 0.3, 4.0, -1.2]; break;
      case 'track':  // follows Dot across the stage
        pos = [dx * 0.85 + sd * 0.5, 1.3 * ds + 0.6, -0.5 + 8.0 * Math.max(0.85, ds)]; tgt = [dx, 1.35 * ds, -0.6]; fov = 40; break;
      default:
        pos = [0.5, 3.7, 14.6]; tgt = [0.05, 3.7, -1.5];
    }
    pos = [pos[0] + hand[0], Math.max(0.3, pos[1] + hand[1]), pos[2]];
    return { pos, at: tgt, fov, roll, shot: s };
  }
  return { shots, at, shotAt };
};
