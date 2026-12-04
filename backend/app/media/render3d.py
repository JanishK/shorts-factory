"""Hand-off to the Three.js 3D renderer.

The pipeline writes a *job* (the storyboard plus the spoken words) into
`<media>/render3d/jobs/<key>.json`. A small worker that runs on the computer
that has Node (tools/threejs/render_worker.py, started nightly) renders it
with tools/threejs/render.mjs and writes `<media>/render3d/done/<key>.mp4`
(video only), or `<key>.error` if the render failed. Video Production then adds
the word-by-word captions here (Pillow, same look as the 2D renderer), mixes
the audio and carries on exactly as for a 2D render.

The key is a hash of everything that affects the picture, so a correction
that changes nothing visual reuses the finished clip.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path

from PIL import Image

from app.media import render
from app.media.beats import fill_icons, time_beats
from app.media.environments import pick_envs, scene_text
from app.media.identity import H, PALETTES, W

JOB_VERSION = 3  # v2: scenes carry timed beats (an action per spoken phrase); v3: an environment per scene
FPS_3D = 30
SCENE_KEYS = ("template", "emphasis", "number", "icon", "camera", "transition", "start_s", "end_s")
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS_3D)]


def dirs(media_root: str | Path) -> tuple[Path, Path]:
    base = Path(media_root) / "render3d"
    return base / "jobs", base / "done"


def build_job(style: str, scenes: list[dict], words: list[dict], duration_s: float) -> dict:
    p = PALETTES[style]
    hexc = lambda c: "#%02x%02x%02x" % c  # noqa: E731
    timed = [{**{k: s.get(k) for k in SCENE_KEYS}, "beats": time_beats(s, words)} for s in scenes]
    fill_icons(timed)
    envs = pick_envs([scene_text(s, words) for s in scenes])
    for t, s, env in zip(timed, scenes, envs):
        t["env"] = s.get("env") or env  # space, ocean, city, desert, forest, lab, ancient, mountains or stage
    return {
        "version": JOB_VERSION, "style": style, "fps": FPS_3D, "width": W, "height": H,
        "duration_s": round(max(duration_s, scenes[-1]["end_s"]), 2),
        "palette": {k: hexc(getattr(p, k)) for k in p.__dataclass_fields__},
        "scenes": timed,
        # only start/end matter to the renderer (mouth movement); the text is not needed there
        "words": [{"start": round(w["start"], 3), "end": round(w["end"], 3)} for w in words],
    }


def job_key(job: dict) -> str:
    return hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()[:24]


def clip_path(media_root, key: str) -> Path:
    return dirs(media_root)[1] / f"{key}.mp4"


def worker_error(media_root, key: str) -> str | None:
    f = dirs(media_root)[1] / f"{key}.error"
    return f.read_text(errors="replace").strip()[-300:] if f.exists() else None


def request(media_root, job: dict, key: str, video_id: int | None = None) -> Path:
    """Queue the job for the 3D worker (idempotent). `meta` only tells the dashboard which video it is."""
    jobs, done = dirs(media_root)
    jobs.mkdir(parents=True, exist_ok=True)
    done.mkdir(parents=True, exist_ok=True)
    path = jobs / f"{key}.json"
    if not path.exists():
        tmp = path.with_suffix(".part")
        tmp.write_text(json.dumps({**job, "meta": {"video_id": video_id}}))
        tmp.replace(path)
    return path


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def job_progress(media_root, key: str, now: float | None = None) -> dict:
    """How far a queued job is. state: queued | checking | rendering | stalled (no news for 10 minutes)."""
    now = now or time.time()
    jobs, done = dirs(media_root)
    pf = done / f"{key}.progress.json"
    meta = _read_json(jobs / f"{key}.json").get("meta") or {}
    out = {"key": key, "video_id": meta.get("video_id"), "state": "queued", "percent": 0, "frame": 0, "total": 0, "eta_s": None}
    if not pf.exists():
        return out
    p = _read_json(pf)
    total, frame = int(p.get("total") or 0), int(p.get("frames_done") or 0)
    out.update(state=p.get("phase", "rendering"), frame=frame, total=total)
    if p.get("phase") == "rendering" and total:
        out["percent"] = min(99, int(100 * frame / total))
        if frame >= 2 and p.get("first_at") and p.get("updated_at"):
            per = (p["updated_at"] - p["first_at"]) / (frame - 1)
            out["eta_s"] = max(0, int(per * (total - frame) - (now - p["updated_at"])))
    if now - float(p.get("updated_at") or 0) > 600:
        out["state"] = "stalled"
    return out


def progress(media_root, now: float | None = None) -> list[dict]:
    """Every job that is not finished yet, newest first (for the dashboard)."""
    jobs, done = dirs(media_root)
    if not jobs.exists():
        return []
    out = []
    for jf in sorted(jobs.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        if (done / f"{jf.stem}.mp4").exists() or (done / f"{jf.stem}.error").exists():
            continue
        out.append(job_progress(media_root, jf.stem, now))
    return out[:20]


def waiting_seconds(job_path: Path) -> float:
    return time.time() - job_path.stat().st_mtime


def add_captions(clip: Path, out: Path, words: list[dict], style: str, ffmpeg: str = "ffmpeg") -> Path:
    """Decode the 3D clip, draw the captions on every frame and re-encode."""
    accent = PALETTES[style].accent
    chunks = render.caption_chunks(words)
    dec = subprocess.Popen([ffmpeg, "-loglevel", "error", "-i", str(clip), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    tmp = out.with_suffix(".part.mp4")
    enc = subprocess.Popen([ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS_3D), "-i", "-", *X264, "-an", str(tmp)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    size, n = W * H * 3, 0
    try:
        while True:
            buf = dec.stdout.read(size)
            if len(buf) < size:
                break
            img = Image.frombytes("RGB", (W, H), buf)
            render.draw_captions(img, chunks, n / FPS_3D, accent)
            enc.stdin.write(img.tobytes())
            n += 1
        enc.stdin.close()
    except BrokenPipeError:
        pass
    dec.stdout.close()
    dec.wait()
    err = enc.stderr.read().decode(errors="replace")
    if enc.wait() != 0 or n == 0:
        raise RuntimeError(f"captioning the 3D clip failed ({n} frames): {err[-300:]}")
    tmp.replace(out)
    return out
