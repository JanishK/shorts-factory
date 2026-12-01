# 3D Shorts with Blender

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
