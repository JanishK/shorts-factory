# 3D Shorts with Three.js (default 3D renderer)

Free and local. Same job files, same output and same fallbacks as the Blender renderer (`tools/blender/`), but the
scene is drawn by Three.js in headless Chromium and the frames go straight into ffmpeg. No Blender install, and it
uses the GPU (Metal on a Mac) so it is far faster than Blender's EEVEE.

## Setup (once)
Needs Node.js 20+ (`brew install node` on a Mac) and ffmpeg.

    python tools/blender/render_worker.py --setup --media ./media

installs the packages (`npm ci`) and Chromium (about 150 MB) here, then schedules the nightly run (`--at 03:30` to
change it). Then Dashboard > Settings > **Renderer** > `3d`. Render the queue now: `python tools/blender/render_worker.py --media ./media`
(add `--watch` to keep picking up jobs all day, which is sensible now that a Short takes minutes, not half an hour).
`--backend blender` still runs the old Blender path.

## Looks
- `stage` (default): **Spotlight Stage**, a toy theatre at night: velvet curtains, a timber stage, painted card cut-outs in layers,
  stage lamps with visible beams and haze, soft shadows, bloom, grain. Built from the job automatically: each scene is a painted
  backdrop and ground flats sliding in, its icon flown in on rods, the mascot pushed along a floor slot (it hops, blinks and
  talks with the narration), and an easel card carrying the scene's line (a counting number on big-number scenes). The
  lamp colour changes with each scene. Frames are averaged from several sub-renders (`--samples`, default 4: about 0.5 s/frame on the Mac mini, ~15 min for a 60 s Short; 6 is a little smoother and slower) for motion blur,
  depth of field and soft shadows. Source: `stage/stage.js` (the rendering kit) and `stage/spotlight.js` (the look).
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
