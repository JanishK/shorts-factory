# Remotion renderer (option)

Renders a Short with [Remotion](https://www.remotion.dev) instead of the standalone Three.js loop. It reads the **same job file** and
writes the **same files** (`done/<id>.mp4`, progress, report, preview stills), so the pipeline, QC and the 2D fallback are unchanged.
The picture is the same Spotlight Stage (beats that follow the voice, a camera shot per beat, a painted world per scene): the
composition (`src/StageScene.jsx`) loads the Three.js stage kit from `../threejs/stage` and asks it for exactly frame N, and Remotion
does the scheduling, parallel tabs and h264 encoding. Remotion's licence is free for individuals and companies of up to 3 people.

## Use
    python tools/threejs/render_worker.py --setup --backend remotion --media ./media     # once
    python tools/threejs/render_worker.py --media ./media --backend remotion              # or SHORTS_RENDER_BACKEND=remotion

If a Remotion render fails the worker retries the same job with the Three.js renderer (and writes `ops/alerts.md`), then the usual 2D fallback.
Install size on the Mac: about 100 MB (`tools/remotion/node_modules`). It reuses the Chromium Playwright already installed for
`tools/threejs` (found automatically; `CHROMIUM_BIN` overrides), so no second browser is downloaded.

Direct: `node tools/remotion/render.mjs --job job.json --output out.mp4 --samples 4 --concurrency 1`
(`REMOTION_GL=angle` is the default on macOS = Metal; use `--concurrency 2` only if the GPU has headroom; `--still 4.2 --png f.png --scale 40` for one frame).
