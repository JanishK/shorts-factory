# 3D Shorts with Blender (alternative renderer)

> The default 3D renderer is now Three.js (`tools/threejs/`, faster, no Blender needed). Use this one with `--backend blender`.

Optional, free, runs on your own computer (Mac, Windows or Linux). The pipeline queues a render job for each
Short; this worker renders it with Blender (EEVEE: Metal on a Mac) and the pipeline adds captions and audio.
If Blender is not ready within 20 hours the Short is made with the normal 2D renderer instead, so
production never stalls.

## One-time setup

1. `python tools/blender/render_worker.py --setup --media ./media`
   finds Blender (or installs it: `brew install --cask blender` on a Mac, a portable copy on Windows) and
   schedules a nightly run at 01:00 (`--at 03:30` to change it).
2. Keep the media folder on your computer so the worker can see the jobs:
   `docker compose -f docker-compose.yml -f docker-compose.render3d.yml up -d`
3. Dashboard > Settings > **Renderer** > `3d`.

Render now instead of waiting for the night: `python tools/blender/render_worker.py --media ./media`.
A different Blender location: `--blender /path/to/blender` or the `BLENDER_BIN` environment variable.

## What is in the video
A round mascot that hops, blinks and moves its mouth with the narration; 3D icons, extruded headline text,
floating particles, an orbiting camera with a punch-in on every scene change and a swoop-in opening hook.
All original, built from primitives (`scene3d.py`). Preview one frame without the pipeline:
`blender -b -P tools/blender/scene3d.py -- --job job.json --still 45 --png frame.png --scale 40`

## Motion spec and automatic checks
Each render is described by a job file (`media/render3d/jobs/<key>.json`: size, fps, total frames, palette, scenes
with template, icon, camera move and transition, and the word timings). All motion is computed from the time, with
exact timings, so the same job always gives the same video:

| What | Object names | Timing / easing |
|---|---|---|
| Scene appears | `scene0`, `scene1`, ... | pop: scale 0 to 1 with BACK overshoot over 0.45 s; fade: scale 0.7 to 1, EASE_OUT; slide_up: rises 4.5 units, EASE_OUT; cut: instant. Leaves with SMOOTHSTEP over 0.25 s |
| Mascot | `dot`, `dot_hop`, `dot_body`, `dot_eye_L/R`, `dot_pupil_L/R`, `dot_mouth`, `dot_arm_L/R`, `dot_antenna` | hop every 0.72 s (parabola) with squash on landing; blink 0.12 s every 3.1 s; mouth moves while a word is spoken; moves between its two poses with BACK easing over 0.55 s |
| Camera | `cam` looking at `target` | orbit of +-8 degrees per scene (SMOOTHSTEP), zoom_in/zoom_out/drift_up per storyboard, 7% punch-in on each cut, opening swoop in the first second |

Before the long render (`--verify`, on by default in the worker) Blender builds the scene at sample moments of every
scene and fails the job, so the Short is made in 2D and a line is added to `ops/alerts.md`, if it finds: content
outside the frame or in the caption area, anything sinking below the floor, the mascot's feet floating when it
lands, the mascot overlapping text or icons, or text turned the wrong way. It also saves four preview stills
(camera, front, three-quarter, side) next to the clip as `media/render3d/done/<key>_previews/`, and a
`<key>.report.json` with the object names, the frame-by-frame timeline and any issues.

## Progress
While a render runs, `scene3d.py --progress` writes frames done out of total to `media/render3d/done/<key>.progress.json`.
The dashboard shows it as a percentage with a progress bar and an estimated time left (Agents > Now working, and the
Studio video card). The API is `GET /api/render3d/progress`.

## Layout auto-fit
Before rendering, `scene3d.py` checks every scene at eight moments of its camera move and shrinks the scene (about 7% at a
time) until its content is inside the safe area and clear of the mascot. Big numbers also size themselves to their length.
The preflight check stays as the safety net.
