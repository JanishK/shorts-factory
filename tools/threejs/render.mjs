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
  look: opt("look", process.env.SHORTS_3D_LOOK || "stage"), samples: Number(opt("samples", 4)),
  ffmpeg: opt("ffmpeg", process.env.FFMPEG_BIN || "ffmpeg"), quality: Number(opt("quality", 0.93)),
};
if (!args.job) { console.error("usage: render.mjs --job job.json --output out.mp4"); process.exit(2); }

const FONT_CANDIDATES = ["/System/Library/Fonts/Supplemental/Impact.ttf", "C:/Windows/Fonts/impact.ttf", path.join(HERE, "fonts/LiberationSans-Bold.ttf")];
const font = [...FONT_CANDIDATES].find((p) => fs.existsSync(p) && /\.(ttf|otf)$/i.test(p));
const roots = { "/three/": "node_modules/three/build/", "/opentype/": "node_modules/opentype.js/dist/", "/": "" };
const MIME = { ".js": "text/javascript", ".mjs": "text/javascript", ".html": "text/html", ".ttf": "font/ttf" };
const PAGE = `<!doctype html><meta charset=utf-8><canvas id=c></canvas><script type=importmap>{"imports":{"three":"/three/three.module.js","opentype":"/opentype/opentype.mjs"}}</script><script type=module src=/scene.js></script>`;

const FONTS = { "oswald-500.woff2": "node_modules/@fontsource/oswald/files/oswald-latin-500-normal.woff2", "oswald-700.woff2": "node_modules/@fontsource/oswald/files/oswald-latin-700-normal.woff2", "playfair-800.woff2": "node_modules/@fontsource/playfair-display/files/playfair-display-latin-800-normal.woff2" };
const STAGE_PAGE = `<!doctype html><meta charset=utf-8><style>@font-face{font-family:Oswald;font-weight:500;src:url(/fonts/oswald-500.woff2)}@font-face{font-family:Oswald;font-weight:700;src:url(/fonts/oswald-700.woff2)}@font-face{font-family:"Playfair Display";font-weight:800;src:url(/fonts/playfair-800.woff2)}</style><canvas id=c></canvas><script type=importmap>{"imports":{"three":"/three/three.module.js"}}</script><script type=module>
import * as THREE from "three"; window.THREE = THREE;
window.JOB = await (await fetch("/job.json")).json();
for (const s of ["/stage/stage.js", "/stage/envs.js", "/stage/camera.js", "/stage/spotlight.js"]) await new Promise((r, j) => { const e = document.createElement("script"); e.src = s; e.onload = r; e.onerror = j; document.body.appendChild(e); });
const c = document.getElementById("c"), q = new URLSearchParams(location.search);
window.S = await K.run(c, STYLES[0], { samples: +q.get("samples"), width: +q.get("w"), height: +q.get("h") });
window.seekJpeg = (t, quality) => { S.seek(t); return c.toDataURL("image/jpeg", quality).slice(23); };
window.seekPng = (t) => { S.seek(t); return c.toDataURL("image/png").slice(22); };
window.READY = true;
</script>`;
let JOB_TEXT = "{}";
const server = http.createServer((req, res) => {
  const u = decodeURIComponent(req.url.split("?")[0]);
  if (u === "/stage.html") { res.setHeader("content-type", "text/html"); return res.end(STAGE_PAGE); }
  if (u === "/job.json") { res.setHeader("content-type", "application/json"); return res.end(JOB_TEXT); }
  if (u.startsWith("/fonts/") && FONTS[u.slice(7)]) { res.setHeader("content-type", "font/woff2"); return res.end(fs.readFileSync(path.join(HERE, FONTS[u.slice(7)]))); }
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
  if (args.look === "stage") return mainStage(job, fps, total, duration);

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

async function mainStage(job, fps, total) {
  JOB_TEXT = JSON.stringify(job);
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_BIN || undefined, args: ["--use-angle=metal", "--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--no-sandbox", "--enable-unsafe-swiftshader"] });
  const page = await browser.newPage({ viewport: { width: 400, height: 400 } });
  page.on("pageerror", (e) => console.error("[page]", e.message));
  page.on("console", (m) => { if (m.type() === "error") console.error("[console]", m.text()); });
  await page.goto(`${base}/stage.html?samples=${args.samples}&w=${job.width}&h=${job.height}`);
  await page.waitForFunction(() => window.READY === true, null, { timeout: 120000 });
  console.log(`[stage] ${job.width}x${job.height} samples ${args.samples} frames ${total}`);
  const prog = { phase: "checking", started_at: Date.now() / 1000, first_at: null, frames_done: 0, total };
  const tick = () => { prog.updated_at = Date.now() / 1000; writeJson(args.progress, prog); };
  tick();
  const png = (t) => page.evaluate((t) => window.seekPng(t), t).then((b) => Buffer.from(b, "base64"));
  if (args.still != null && args.still !== true) { fs.writeFileSync(args.png || "frame.png", await png(Number(args.still))); await browser.close(); server.close(); return 0; }
  if (args.verify) {   // stills from four scenes; a black or empty picture fails the job so the Short is made in 2D
    const sc = job.scenes, picks = [0, 1, 2, 3].map((n) => sc[Math.min(sc.length - 1, Math.floor((n * sc.length) / 4))]);
    const issues = [], previews = [];
    if (args.previewDir) fs.mkdirSync(args.previewDir, { recursive: true });
    for (const [n, s] of picks.entries()) {
      const t = s.start_s + Math.min(1.6, (s.end_s - s.start_s) / 2), buf = await png(t);
      if (args.previewDir) { const f = path.join(args.previewDir, `scene${n + 1}.png`); fs.writeFileSync(f, buf); previews.push(f); }
      const lum = await page.evaluate(() => { const c = document.getElementById("c"), x = document.createElement("canvas"); x.width = 32; x.height = 56; const g = x.getContext("2d"); g.drawImage(c, 0, 0, 32, 56); const d = g.getImageData(0, 0, 32, 56).data; let m = 0; for (let i = 0; i < d.length; i += 4) m += d[i] + d[i + 1] + d[i + 2]; return m / (d.length / 4) / 3; });
      if (lum < 6) issues.push(`scene ${picks.indexOf(s) + 1} at ${t.toFixed(1)}s renders almost black (mean ${lum.toFixed(1)})`);
    }
    writeJson(args.report, { ok: issues.length === 0, issues, previews, renderer: "threejs-stage" });
    if (issues.length) { console.error("PREFLIGHT FAILED:\n" + issues.join("\n")); await browser.close(); server.close(); return 3; }
  }
  const ff = spawn(args.ffmpeg, ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(fps), "-c:v", "mjpeg", "-i", "-",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-r", String(fps), "-f", "mp4", args.output], { stdio: ["pipe", "inherit", "inherit"] });
  const ffDone = new Promise((r) => ff.on("close", r));
  prog.phase = "rendering"; tick();
  for (let n = 0; n < total; n++) {
    const jpg = await page.evaluate(([t, q]) => window.seekJpeg(t, q), [n / fps, args.quality]);
    if (!ff.stdin.write(Buffer.from(jpg, "base64"))) await new Promise((r) => ff.stdin.once("drain", r));
    prog.frames_done = n + 1; prog.first_at ||= Date.now() / 1000;
    if (n % 5 === 0 || n === total - 1) tick();
  }
  ff.stdin.end();
  const code = await ffDone;
  await browser.close(); server.close();
  return code;
}

main().then((c) => process.exit(c || 0), (e) => { console.error(e); process.exit(1); });
