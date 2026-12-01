#!/usr/bin/env node
// Renders one 3D Short from a job file with Three.js in headless Chromium, frame by frame, into ffmpeg.
// Same job format and output as tools/blender/scene3d.py (video only; the pipeline adds captions and audio).
//
//   node render.mjs --job job.json --output out.mp4 [--progress p.json] [--verify --report r.json --preview-dir dir]
//   node render.mjs --job job.json --still 4.2 --png frame.png [--scale 40]      (one preview frame)
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const argv = process.argv.slice(2);
const opt = (n, d = null) => { const i = argv.indexOf(`--${n}`); return i < 0 ? d : (argv[i + 1]?.startsWith("--") || i + 1 >= argv.length ? true : argv[i + 1]); };
const args = {
  job: opt("job"), output: opt("output"), progress: opt("progress"), verify: argv.includes("--verify"), report: opt("report"),
  previewDir: opt("preview-dir"), still: opt("still"), png: opt("png"), scale: Number(opt("scale", 100)), frames: Number(opt("frames", 0)),
  ffmpeg: opt("ffmpeg", process.env.FFMPEG_BIN || "ffmpeg"), quality: Number(opt("quality", 0.93)),
};
if (!args.job) { console.error("usage: render.mjs --job job.json --output out.mp4"); process.exit(2); }

const FONT_CANDIDATES = ["/System/Library/Fonts/Supplemental/Impact.ttf", "C:/Windows/Fonts/impact.ttf", path.join(HERE, "fonts/LiberationSans-Bold.ttf")];
const font = [...FONT_CANDIDATES].find((p) => fs.existsSync(p) && /\.(ttf|otf)$/i.test(p));
const roots = { "/three/": "node_modules/three/build/", "/opentype/": "node_modules/opentype.js/dist/", "/": "" };
const MIME = { ".js": "text/javascript", ".mjs": "text/javascript", ".html": "text/html", ".ttf": "font/ttf" };
const PAGE = `<!doctype html><meta charset=utf-8><canvas id=c></canvas><script type=importmap>{"imports":{"three":"/three/three.module.js","opentype":"/opentype/opentype.mjs"}}</script><script type=module src=/scene.js></script>`;

const server = http.createServer((req, res) => {
  const u = decodeURIComponent(req.url.split("?")[0]);
  if (u === "/" || u === "/index.html") { res.setHeader("content-type", "text/html"); return res.end(PAGE); }
  if (u === "/font") { res.setHeader("content-type", "font/ttf"); return res.end(fs.readFileSync(font)); }
  const pre = Object.keys(roots).find((p) => u.startsWith(p) && p !== "/") || "/";
  const file = path.join(HERE, roots[pre], u.slice(pre.length));
  if (!file.startsWith(HERE) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.statusCode = 404; return res.end(); }
  res.setHeader("content-type", MIME[path.extname(file)] || "application/octet-stream"); res.end(fs.readFileSync(file));
});

const writeJson = (file, obj) => { if (!file) return; try { fs.writeFileSync(file + ".tmp", JSON.stringify(obj)); fs.renameSync(file + ".tmp", file); } catch {} };

async function main() {
  const job = JSON.parse(fs.readFileSync(args.job, "utf8"));
  const fps = job.fps || 30, scenes = job.scenes;
  const duration = Number(job.duration_s || scenes[scenes.length - 1].end_s);
  const total = args.frames || Math.ceil(duration * fps);
  const k = args.scale / 100;
  job.width = Math.round((job.width || 1080) * k); job.height = Math.round((job.height || 1920) * k);

  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_BIN || undefined, args: ["--use-angle=metal", "--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--no-sandbox", "--enable-unsafe-swiftshader"] });
  const page = await browser.newPage({ viewport: { width: 400, height: 400 } });
  page.on("pageerror", (e) => console.error("[page]", e.message));
  await page.goto(base + "/");
  await page.waitForFunction(() => true);
  const S = await page.evaluateHandle(() => import("/scene.js"));
  const info = await page.evaluate(async ([m, j, f]) => { return m.setup(j, f); }, [S, job, base + "/font"]);
  console.log(`[three] ${job.width}x${job.height} fov ${info.vfov.toFixed(1)} frames ${total}`);

  const prog = { phase: "checking", started_at: Date.now() / 1000, first_at: null, frames_done: 0, total };
  const tick = () => { prog.updated_at = Date.now() / 1000; writeJson(args.progress, prog); };
  tick();

  await page.evaluate((m) => m.fitScenes(), S);

  if (args.still != null && args.still !== true) {
    const png = await page.evaluate(([m, t]) => m.still(t, "camera"), [S, Number(args.still)]);
    fs.writeFileSync(args.png || "frame.png", Buffer.from(png, "base64"));
    await browser.close(); server.close(); return 0;
  }

  if (args.verify) {
    const { issues, previewTime } = await page.evaluate((m) => m.preflight(), S);
    const previews = [];
    if (args.previewDir) {
      fs.mkdirSync(args.previewDir, { recursive: true });
      for (const mode of ["camera", "front", "three_quarter", "side"]) {
        const f = path.join(args.previewDir, `${mode}.png`);
        fs.writeFileSync(f, Buffer.from(await page.evaluate(([m, t, md]) => m.still(t, md), [S, previewTime, mode]), "base64")); previews.push(f);
      }
    }
    writeJson(args.report, { ok: issues.length === 0, issues, previews, renderer: "threejs" });
    if (issues.length) { console.error("PREFLIGHT FAILED:\n" + issues.join("\n")); await browser.close(); server.close(); return 3; }
  }

  // render: JPEG frames piped straight into ffmpeg
  const part = args.output;
  const ff = spawn(args.ffmpeg, ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(fps), "-c:v", "mjpeg", "-i", "-",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-r", String(fps), "-f", "mp4", part], { stdio: ["pipe", "inherit", "inherit"] });
  const ffDone = new Promise((r) => ff.on("close", r));
  prog.phase = "rendering"; tick();
  for (let n = 0; n < total; n++) {
    const jpg = await page.evaluate(([m, t, q]) => m.frame(t, q), [S, n / fps, args.quality]);
    if (!ff.stdin.write(Buffer.from(jpg, "base64"))) await new Promise((r) => ff.stdin.once("drain", r));
    prog.frames_done = n + 1; prog.first_at ||= Date.now() / 1000;
    if (n % 10 === 0 || n === total - 1) tick();
  }
  ff.stdin.end();
  const code = await ffDone;
  await browser.close(); server.close();
  return code;
}

main().then((c) => process.exit(c || 0), (e) => { console.error(e); process.exit(1); });
