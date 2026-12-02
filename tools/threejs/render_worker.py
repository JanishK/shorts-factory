"""Renders the pipeline's queued 3D Shorts with Three.js in headless Chromium (Spotlight Stage look). Standard library only.

    python tools/threejs/render_worker.py --media ./media            render everything queued, then exit
    python tools/threejs/render_worker.py --media ./media --watch    keep waiting for new jobs
    python tools/threejs/render_worker.py --setup --media ./media    install the packages and schedule a nightly run

Needs Node.js 20+ and ffmpeg. If a render fails the Short is made with the 2D renderer. No Blender, no Claude, no paid service.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASK = "ShortsFactory3D"
SYSTEM = platform.system()
ALERTS = HERE.parent.parent / "ops" / "alerts.md"


def alert(msg: str) -> None:
    """Add a line to ops/alerts.md (the same list the watchdog writes to)."""
    try:
        ALERTS.parent.mkdir(exist_ok=True)
        with ALERTS.open("a", encoding="utf-8") as f:
            f.write(f"- {time.strftime('%Y-%m-%d %H:%M')} {msg}\n")
    except OSError:
        pass


def find_node() -> str | None:
    return shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)


def find_ffmpeg() -> str | None:
    """launchd and cron start us with a bare PATH, so also look where Homebrew puts ffmpeg."""
    cands = [os.environ.get("FFMPEG_BIN"), shutil.which("ffmpeg"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"]
    return next((c for c in cands if c and Path(c).exists()), None)


def render_job(node: str, job: Path, done: Path, timeout: int, verify: bool, samples: int | None) -> bool:
    key = job.stem
    out, part, err = done / f"{key}.mp4", done / f"{key}.part.mp4", done / f"{key}.error"
    report, progress = done / f"{key}.report.json", done / f"{key}.progress.json"
    cmd = [node, str(HERE / "render.mjs"), "--job", str(job), "--output", str(part), "--progress", str(progress)]
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        cmd += ["--ffmpeg", ffmpeg]
    if samples:
        cmd += ["--samples", str(samples)]
    if verify:  # renders four preview stills first and fails the job if the picture is empty
        cmd += ["--verify", "--report", str(report), "--preview-dir", str(done / f"{key}_previews")]
    t0 = time.time()
    print(f"[3d] rendering {key} ...", flush=True)
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        log = (res.stdout or "") + (res.stderr or "")
        ok = res.returncode == 0 and part.exists() and part.stat().st_size > 0
    except subprocess.TimeoutExpired:
        ok, log = False, f"The renderer took longer than {timeout // 60} minutes"
    progress.unlink(missing_ok=True)
    if ok:
        part.replace(out)
        err.unlink(missing_ok=True)
        print(f"[3d] done {key} in {(time.time() - t0) / 60:.1f} min", flush=True)
        return True
    part.unlink(missing_ok=True)
    why = ""
    if report.exists():
        try:
            why = "Preflight check failed: " + "; ".join(json.loads(report.read_text()).get("issues", [])[:5])
        except ValueError:
            pass
    err.write_text(why or "\n".join(log.strip().splitlines()[-15:]) or "3D render failed")
    alert(f"3D render {key[:8]} failed, the Short will use the 2D renderer. {err.read_text()[:200]}")
    print(f"[3d] FAILED {key}; see {err}", flush=True)
    return False


def process(media: Path, node: str, timeout: int, verify: bool = True, samples: int | None = None) -> int:
    jobs, done = media / "render3d" / "jobs", media / "render3d" / "done"
    done.mkdir(parents=True, exist_ok=True)
    lock = media / "render3d" / ".lock"
    if lock.exists() and time.time() - lock.stat().st_mtime < 3 * 3600:
        print("[3d] another render run is active; exiting")
        return 0
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getpid()))
    n = 0
    try:
        for job in sorted(jobs.glob("*.json"), key=lambda p: p.stat().st_mtime):
            if (done / f"{job.stem}.mp4").exists() or (done / f"{job.stem}.error").exists():
                continue
            lock.touch()
            n += render_job(node, job, done, timeout, verify, samples)
    finally:
        lock.unlink(missing_ok=True)
    return n


def setup_packages() -> str | None:
    """Install the renderer's npm packages and its Chromium (free, about 150 MB). Returns the node path."""
    node = find_node()
    npm = (shutil.which("npm") or str(Path(node).with_name("npm"))) if node else None
    if not node or not npm or not Path(npm).exists():
        return None
    subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=HERE, check=True)
    subprocess.run([node, "node_modules/playwright/cli.js", "install", "chromium"], cwd=HERE, check=True)
    return node


def schedule(media: Path, at: str) -> str:
    hh, mm = at.split(":")
    cmd = [sys.executable, str(Path(__file__).resolve()), "--media", str(media)]
    if SYSTEM == "Windows":
        tr = " ".join(f'"{c}"' for c in cmd)
        subprocess.run(["schtasks", "/Create", "/F", "/SC", "DAILY", "/ST", at, "/TN", TASK, "/TR", tr], check=True)
        return f"Windows Task Scheduler task '{TASK}' at {at} daily"
    if SYSTEM == "Darwin":
        plist = Path.home() / "Library/LaunchAgents/com.shortsfactory.render3d.plist"
        args = "".join(f"<string>{c}</string>" for c in cmd)
        log = Path.home() / "Library/Logs/shorts-factory-3d.log"
        plist.write_text(
            '<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict>'
            "<key>Label</key><string>com.shortsfactory.render3d</string>"
            f"<key>ProgramArguments</key><array>{args}</array>"
            f"<key>StartCalendarInterval</key><dict><key>Hour</key><integer>{int(hh)}</integer><key>Minute</key><integer>{int(mm)}</integer></dict>"
            f"<key>StandardOutPath</key><string>{log}</string><key>StandardErrorPath</key><string>{log}</string>"
            "</dict></plist>")
        subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
        subprocess.run(["launchctl", "load", "-w", str(plist)], check=True)
        return f"launchd agent at {at} daily (the Mac must be on; it wakes for it only if you schedule a wake with: sudo pmset repeat wakeorpoweron MTWRFSU {int(hh):02d}:{int(mm) - 5 if int(mm) >= 5 else 0:02d}:00)"
    line = f"{int(mm)} {int(hh)} * * * " + " ".join(f"'{c}'" for c in cmd) + " >> $HOME/shorts-factory-3d.log 2>&1\n"
    cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    cur = "".join(l for l in cur.splitlines(True) if "render_worker.py" not in l)
    subprocess.run(["crontab", "-"], input=cur + line, text=True, check=True)
    return f"cron job at {at} daily"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--media", default=os.environ.get("MEDIA_DIR", "./media"), help="the pipeline's media folder")
    ap.add_argument("--samples", type=int, default=0, help="sub-renders per frame (default 4; more is smoother and slower)")
    ap.add_argument("--timeout-min", type=int, default=120, help="per-video limit")
    ap.add_argument("--no-verify", action="store_true", help="skip the preflight check and preview stills")
    ap.add_argument("--watch", action="store_true", help="keep running and pick up new jobs")
    ap.add_argument("--setup", action="store_true", help="install the packages and schedule a nightly run")
    ap.add_argument("--at", default="01:00", help="nightly run time for --setup (24h HH:MM)")
    # accepted and ignored so old schedules that still pass the Blender options keep working
    for legacy in ("--backend", "--blender", "--engine"):
        ap.add_argument(legacy, help=argparse.SUPPRESS)
    a = ap.parse_args()
    media = Path(a.media).resolve()
    if a.setup:
        node = setup_packages()
        if not node:
            print("Node.js was not found. Install it (macOS: brew install node; Windows: https://nodejs.org), then run this again.")
            return 1
        print(f"[setup] Three.js renderer ready (node: {node})")
        print(f"[setup] scheduled: {schedule(media, a.at)}")
        print(f"[setup] media folder: {media}\n[setup] next: in the dashboard, Settings > Renderer > 3d")
        return 0
    node = find_node()
    if not node or not (HERE / "node_modules").exists():
        print("The Three.js renderer is not set up. Run with --setup first.")
        return 1
    while True:
        process(media, node, a.timeout_min * 60, not a.no_verify, a.samples or None)
        if not a.watch:
            return 0
        time.sleep(60)


if __name__ == "__main__":
    sys.exit(main())
