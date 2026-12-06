#!/usr/bin/env node
// Renders one Short with Remotion. Same job file, flags, progress/report files and output as ../threejs/render.mjs,
// so render_worker.py, QC and the 2D fallback work unchanged.
//
//   node render.mjs --job job.json --output out.mp4 [--progress p.json] [--verify --report r.json --preview-dir dir]
//   node render.mjs --job job.json --still 4.2 --png frame.png [--scale 40]
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const TJS = path.join(HERE, "..", "threejs");
const argv = process.argv.slice(2);
const opt = (n, d = null) => { const i = argv.indexOf(`--${n}`); return i < 0 ? d : (argv[i + 1] === undefined || argv[i + 1].startsWith("--") ? true : argv[i + 1]); };
const args = {
  job: opt("job"), output: opt("output"), progress: opt("progress"), verify: argv.includes("--verify"), report: opt("report"),
  previewDir: opt("preview-dir"), still: opt("still"), png: opt("png"), scale: Number(opt("scale", 100)), frames: Number(opt("frames", 0)),
  samples: Number(opt("samples", 4)), ffmpeg: opt("ffmpeg", process.env.FFMPEG_BIN || null), concurrency: Number(opt("concurrency", process.env.REMOTION_CONCURRENCY || 1)),
};
if (!args.job) { console.error("usage: render.mjs --job job.json --output out.mp4"); process.exit(2); }

const writeJson = (file, obj) => { if (!file) return; try { fs.writeFileSync(file + ".tmp", JSON.stringify(obj)); fs.renameSync(file + ".tmp", file); } catch {} };
const need = (p) => { if (!fs.existsSync(p)) { console.error(`missing ${p}: run "npm ci" in tools/threejs and tools/remotion`); process.exit(1); } return p; };

function makePublicDir() {
  const pub = fs.mkdtempSync(path.join(os.tmpdir(), "remotion-public-"));
  const cp = (from, to) => { fs.mkdirSync(path.dirname(path.join(pub, to)), { recursive: true }); fs.copyFileSync(need(from), path.join(pub, to)); };
  for (const f of ["stage.js", "envs.js", "camera.js", "spotlight.js"]) cp(path.join(TJS, "stage", f), `stage/${f}`);
  for (const f of ["three.module.js", "three.core.js"]) cp(path.join(TJS, "node_modules/three/build", f), `three/${f}`);
  const F = "node_modules/@fontsource";
  cp(path.join(TJS, F, "oswald/files/oswald-latin-500-normal.woff2"), "fonts/oswald-500.woff2");
  cp(path.join(TJS, F, "oswald/files/oswald-latin-700-normal.woff2"), "fonts/oswald-700.woff2");
  cp(path.join(TJS, F, "playfair-display/files/playfair-display-latin-800-normal.woff2"), "fonts/playfair-800.woff2");
  return pub;
}

async function main() {
  const { bundle } = await import("@remotion/bundler");
  const { selectComposition, renderMedia, renderStill } = await import("@remotion/renderer");
  const job = JSON.parse(fs.readFileSync(args.job, "utf8"));
  const fps = job.fps || 30;
  const k = args.scale / 100;
  job.width = Math.round((job.width || 1080) * k); job.height = Math.round((job.height || 1920) * k);
  const duration = Number(job.duration_s || job.scenes[job.scenes.length - 1].end_s);
  const total = args.frames || Math.ceil(duration * fps);

  const prog = { phase: "checking", started_at: Date.now() / 1000, first_at: null, frames_done: 0, total };
  const tick = () => { prog.updated_at = Date.now() / 1000; writeJson(args.progress, prog); };
  tick();

  const pub = makePublicDir();
  const serveUrl = await bundle({ entryPoint: path.join(HERE, "src/index.js"), publicDir: pub, onProgress: () => {} });
  const mac = process.platform === "darwin";
  const chromiumOptions = { gl: process.env.REMOTION_GL || (mac ? "angle" : "swangle"), disableWebSecurity: true };
  const common = {
    serveUrl, chromiumOptions, browserExecutable: process.env.CHROMIUM_BIN || null,
    inputProps: { job, samples: args.samples }, logLevel: "warn", timeoutInMilliseconds: 180000,
  };
  const comp = await selectComposition({ ...common, id: "Short" });
  console.log(`[remotion] ${comp.width}x${comp.height} @${comp.fps} samples ${args.samples} frames ${total}`);
  const still = (t, file) => renderStill({ ...common, composition: comp, frame: Math.min(comp.durationInFrames - 1, Math.round(t * fps)), output: file, imageFormat: "png" });

  try {
    if (args.still != null && args.still !== true) { await still(Number(args.still), args.png || "frame.png"); return 0; }

    if (args.verify) {   // stills from four scenes; a black picture fails the job so the Short is made in 2D
      const sc = job.scenes, picks = [0, 1, 2, 3].map((n) => sc[Math.min(sc.length - 1, Math.floor((n * sc.length) / 4))]);
      const issues = [], previews = [];
      const dir = args.previewDir || fs.mkdtempSync(path.join(os.tmpdir(), "remotion-prev-"));
      fs.mkdirSync(dir, { recursive: true });
      for (const [n, s] of picks.entries()) {
        const t = s.start_s + Math.min(1.6, (s.end_s - s.start_s) / 2), f = path.join(dir, `scene${n + 1}.png`);
        await still(t, f);
        if (args.previewDir) previews.push(f);
        const lum = await meanLuma(f);
        if (lum < 6) issues.push(`scene ${n + 1} at ${t.toFixed(1)}s renders almost black (mean ${lum.toFixed(1)})`);
      }
      writeJson(args.report, { ok: issues.length === 0, issues, previews, renderer: "remotion-stage" });
      if (issues.length) { console.error("PREFLIGHT FAILED:\n" + issues.join("\n")); return 3; }
    }

    prog.phase = "rendering"; tick();
    const part = args.output;
    await renderMedia({
      ...common, composition: comp, codec: "h264", crf: 17, pixelFormat: "yuv420p", outputLocation: part, muted: true,
      concurrency: args.concurrency, overwrite: true, frameRange: args.frames ? [0, args.frames - 1] : null,
      onProgress: ({ renderedFrames }) => { prog.frames_done = renderedFrames; prog.first_at ||= Date.now() / 1000; tick(); },
    });
    return 0;
  } finally {
    fs.rmSync(pub, { recursive: true, force: true });
  }
}

async function meanLuma(file) {   // PNG -> mean brightness, via ffmpeg (already required) on a 32x56 downscale
  const { spawnSync } = await import("node:child_process");
  const r = spawnSync(args.ffmpeg || "ffmpeg", ["-v", "error", "-i", file, "-vf", "scale=32:56,format=gray", "-f", "rawvideo", "-"], { maxBuffer: 1 << 20 });
  if (r.status !== 0 || !r.stdout.length) return 255;
  let s = 0; for (const b of r.stdout) s += b; return s / r.stdout.length;
}

main().then((c) => process.exit(c || 0), (e) => { console.error(e); process.exit(1); });
