# 3D Shorts with Three.js (default 3D renderer)

Free and local. The only 3D renderer (Blender was removed; 2D is the fallback). The pipeline queues a job per Short, the scene is drawn by
Three.js in headless Chromium and the frames go straight into ffmpeg. It uses the GPU (Metal on a Mac).

## Setup (once)
Needs Node.js 20+ (`brew install node` on a Mac) and ffmpeg.

    python tools/threejs/render_worker.py --setup --media ./media

installs the packages (`npm ci`) and Chromium (about 150 MB) here, then schedules the nightly run (`--at 03:30` to
change it). Then Dashboard > Settings > **Renderer** > `3d`. Render the queue now: `python tools/threejs/render_worker.py --media ./media`
(add `--watch` to keep picking up jobs all day, which is sensible now that a Short takes minutes, not half an hour).

## Looks
- `stage` (default): **Spotlight Stage**, a toy theatre at night: velvet curtains, a timber stage, painted card cut-outs in layers,
  stage lamps with visible beams and haze, soft shadows, bloom, grain. Built from the job automatically: each scene is a painted
  backdrop and ground flats sliding in, its icon flown in on rods, the mascot pushed along a floor slot (it hops, blinks and
  talks with the narration), and an easel card carrying the scene's line (a counting number on big-number scenes). The
  lamp colour changes with each scene.
  **Beats:** each scene arrives cut into beats (a phrase each, about 2-4 s, timed from the voice's word timings) with an
  action picked by the Animation Director from what the voice says (`backend/app/media/beats.py`): talk, walk, run, money,
  grow, shrink, time, think, idea, travel, surprise, celebrate, danger, sleep, build, love, look. Every beat flies in its
  own prop (signpost, stopwatch, money bag, bar chart, clock, thought cloud, light bulb, globe with a plane, burst,
  trophy, warning sign, moon, bricks, heart, magnifying glass; the scene icon while the narrator just talks), Dot acts it
  out (walks or runs across the stage with stepping feet, jumps, sleeps, trembles...), coins / confetti / hearts / Zs
  fall or rise around it, a glowing neon line-art copy of the beat's subject draws itself on behind the prop (`"neon": false` in the job turns it off),
  fall or rise around it, the lamps take the beat's mood, and a number said in a beat counts up on the easel card. Frames are averaged from several sub-renders (`--samples`, default 4: about 0.5 s/frame on the Mac mini, ~15 min for a 60 s Short; 6 is a little smoother and slower) for motion blur,
  depth of field and soft shadows. Source: `stage/stage.js` (the rendering kit) and `stage/spotlight.js` (the look).
  **Camera:** a shot per beat, cut on the beat, always moving inside the shot (`stage/camera.js`, used by both the Three.js and
  Remotion renderers). Planned moves: **pull-back** reveal (opens the video, every new scene and the ending), **dolly zoom**
  (vertigo: Dot stays the same size while the set stretches, on surprise / danger / mystery beats), **crane up and land**
  (rises over the stage, lands low by Dot; scene openers and longer beats), plus wide push-in, orbit
  round the stage, straight-on card shot while a number counts, medium and close-up on Dot, a fast push with a tilted
  horizon for shocks and danger, low angle from the floor, high angle from the flies, a tilt up from Dot to the prop,
  a tall two-shot trucking sideways, and tracking when Dot walks or runs. A new scene always opens wide so the new set
  is seen. `"camera_moves": false` in the job brings back the single slow move.
  **Environments:** each scene is set in its own painted world (`stage/envs.js`): space, ocean, city, desert / gold
  rush, forest, lab, ancient world, snowy mountains, or the plain painted night. `backend/app/media/environments.py`
  picks it from the scene's spoken words (keywords, free, no model) and writes `"env"` on the scene (job version 3);
  older jobs pick one from the beats' topic icons. Every world has tall set pieces at the edges (rocket, lighthouse,
  street lamps, cacti, trees, giant flask, columns, snowy firs) so the moving camera shows depth between the layers.
- Optional renderer: `tools/remotion` (same look, rendered by Remotion; see its README).
- `classic`: the plain port of the Blender scene below (`SHORTS_3D_LOOK=classic` or `--look classic`).

## What is in the classic video
A port of `scene3d.py`: the same mascot (Dot), icons, extruded headline text, particles, camera moves, timings and
easing (all in Blender's coordinates, so the numbers match). Differences: lighting is Three's standard lights with
a soft shadow under the mascot only; the headline font is Impact when installed (macOS), otherwise the bundled
Liberation Sans Bold (SIL OFL).

## Automatic checks
Before the long render (`--verify`, on by default in the worker) the scene is checked at sample moments of every
scene: content outside the frame or in the caption area, anything sinking below the floor, the mascot's feet
floating when it lands, and the mascot overlapping content. Scenes that would leave the safe area are shrunk to fit.
Four preview stills (camera, front, 3/4, side) are saved next to the clip. A failure makes the Short use the 2D
renderer and adds a line to `ops/alerts.md`, exactly as before.

Preview one frame: `node tools/threejs/render.mjs --job job.json --still 4.2 --png frame.png --scale 40`.
If Chromium lives somewhere else, set `CHROMIUM_BIN`.
