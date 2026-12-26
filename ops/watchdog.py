"""Keeps the Shorts Factory running on a Windows laptop or a Mac without anyone watching.

Every few minutes it:
  1. Makes sure Docker Desktop is running (clearing its stale socket files first,
     which otherwise crash it after an unclean shutdown) and the stack is up.
  2. Checks the API and the dashboard, restarting whichever part is broken.
  3. Keeps videos coming: while fewer than TARGET videos await your approval,
     it approves the best proposed idea and produces it, or runs a topic search.
     It never approves publishing; that stays with you.
  4. Refreshes YouTube stats every hour, even with autopilot off.
  5. Writes ops/status.md (a short summary) and appends to ops/watchdog.log.

Standard library only. Run from the repo folder:
    python ops\\watchdog.py              run forever
    python ops\\watchdog.py --once       one check, then exit
    python ops/watchdog.py --install    also start it automatically at logon (Startup folder on
                                         Windows, a launchd agent on macOS that also keeps the Mac awake)
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from auth import cookie_header  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
OPS = REPO / "ops"
LOG = OPS / "watchdog.log"
STATUS = OPS / "status.md"
API = "http://localhost:8000/api"
WEB = "http://localhost:8080"
IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"
DOCKER_EXE = Path(r"C:\Program Files\Docker\Docker\Docker Desktop.exe")
DOCKER_APP = Path("/Applications/Docker.app")
LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", ""))
if IS_MAC:  # launchd starts us with a bare PATH; add where docker, ollama and node live
    os.environ["PATH"] = os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin",
                                          str(DOCKER_APP / "Contents/Resources/bin"), os.environ.get("PATH", "")])

TARGET = int(os.environ.get("WATCHDOG_TARGET", "4"))         # videos awaiting approval to keep ready
CHECK_EVERY_S = int(os.environ.get("WATCHDOG_INTERVAL", "300"))
DISCOVERY_EVERY_S = 30 * 60
ANALYTICS_EVERY_S = 60 * 60
ACTIVE = {"queued", "running", "retrying", "waiting"}

state = {"last_discovery": 0.0, "last_analytics": 0.0, "events": []}
STATE_FILE = OPS / "watchdog_state.json"
SAVED = ("last_discovery", "last_analytics")  # kept across restarts: every start would otherwise run a topic search and a stats refresh


def load_state():
    """A watchdog that keeps crashing and being restarted (launchd does that) must not start a run on every start."""
    try:
        saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        for key in SAVED:
            if 0 < float(saved.get(key, 0)) <= time.time():  # a time in the future is ignored
                state[key] = float(saved[key])
    except (OSError, ValueError, TypeError, AttributeError):
        pass


def save_state():
    try:
        STATE_FILE.write_text(json.dumps({k: state[k] for k in SAVED}), encoding="utf-8")
    except OSError:
        pass


def log(msg):
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    state["events"] = (state["events"] + [line])[-15:]
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    if LOG.stat().st_size > 2_000_000:  # keep the log small
        LOG.write_text("".join(LOG.read_text(encoding="utf-8").splitlines(True)[-2000:]), encoding="utf-8")


def run(*cmd, timeout=600):
    try:
        p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def compose_files():
    """Same files setup used: base, 3D render mount (if present), native-Ollama override (if present)."""
    files = ["docker-compose.yml"]
    for extra in ("docker-compose.render3d.yml", "docker-compose.override.yml"):
        if (REPO / extra).exists():
            files.append(extra)
    return [a for f in files for a in ("-f", f)]


def compose(*args, timeout=600):
    return run("docker", "compose", *compose_files(), *args, timeout=timeout)


def http(method, url, body=None, timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **cookie_header()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8-sig")
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, None
    except (urllib.error.URLError, OSError, ValueError):
        return 0, None


def items(x):
    return x.get("items", x) if isinstance(x, dict) else (x or [])


# ---------- Docker ----------

def docker_up():
    return run("docker", "info", timeout=30)[0] == 0


def clear_stale_docker_files():
    """Move aside socket folders an unclean shutdown leaves behind. Only when Docker is not running."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    for d in (LOCALAPPDATA / "Docker" / "run", LOCALAPPDATA / "docker-secrets-engine"):
        if d.exists() and any(d.iterdir()):
            try:
                d.rename(d.with_name(f"{d.name}.stale-{stamp}"))
                d.mkdir()
                log(f"moved stale Docker files aside: {d}")
            except OSError as e:
                log(f"could not move {d}: {e}")
    err = LOCALAPPDATA / "Docker" / "backend.error.json"
    if err.exists():
        try:
            err.rename(err.with_name(f"backend.error.{stamp}.json"))
        except OSError:
            pass


def start_docker_desktop():
    if IS_MAC:
        if run("pgrep", "-f", "Docker Desktop")[0] == 0:
            return True  # already starting
        if not DOCKER_APP.exists():
            log(f"Docker Desktop not found at {DOCKER_APP}")
            return False
        run("open", "-a", "Docker")
        return True
    if run("tasklist", "/FI", "IMAGENAME eq Docker Desktop.exe")[1].count("Docker Desktop.exe") == 0:
        clear_stale_docker_files()
        if not DOCKER_EXE.exists():
            log(f"Docker Desktop not found at {DOCKER_EXE}")
            return False
        subprocess.Popen([str(DOCKER_EXE)], cwd=str(DOCKER_EXE.parent))
    return True


def ensure_docker():
    if docker_up():
        return True
    log("Docker is not running; starting it")
    if not start_docker_desktop():
        return False
    for _ in range(36):  # up to 6 minutes
        time.sleep(10)
        if docker_up():
            log("Docker is up")
            return True
    log("Docker did not start within 6 minutes")
    return False


def env_value(key):
    try:
        for ln in (REPO / ".env").read_text(encoding="utf-8").splitlines():
            if ln.split("=", 1)[0].strip() == key:
                return ln.split("=", 1)[1].strip()
    except OSError:
        pass
    return os.environ.get(key, "")


def ensure_native_ollama():
    """Mac setup runs Ollama natively (it can use the GPU; Docker on a Mac cannot). Keep it running."""
    url = env_value("OLLAMA_BASE_URL")
    if env_value("LLM_PROVIDER") not in ("", "ollama") or not url:
        return
    if "host.docker.internal" not in url:
        return  # the Ollama container (or another host) is used; ensure_ollama_reachable() still checks it
    if http("GET", "http://localhost:11434/api/tags", timeout=5)[0] == 200:
        return
    log("native Ollama is not answering; starting it")
    if IS_MAC and (Path("/Applications/Ollama.app").exists()):
        run("open", "-a", "Ollama")
    else:
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(8)


def ensure_ollama_reachable():
    """Alert if the api container cannot reach Ollama (wrong OLLAMA_BASE_URL, Ollama stopped, or the model missing)."""
    if env_value("LLM_PROVIDER") not in ("", "ollama"):
        return
    code, out = compose("exec", "-T", "api", "python", "-c",
                        "import os,urllib.request as u;print(u.urlopen(os.environ['OLLAMA_BASE_URL']+'/api/tags',timeout=8).status)",
                        timeout=60)
    if code or "200" not in out:
        alert("the containers cannot reach Ollama (check OLLAMA_BASE_URL in .env and that Ollama is running): " + out[-120:])


def ensure_stack():
    code, out = compose("ps", "--format", "{{.Service}} {{.State}}")
    running = {l.split()[0] for l in out.splitlines() if l.endswith("running")}
    missing = {"db", "api", "worker", "web"} - running
    if missing:
        log(f"containers not running: {', '.join(sorted(missing))}; starting the stack")
        code, out = compose("up", "-d")
        if code:
            log(f"docker compose up failed: {out[-300:]}")
        time.sleep(20)


def ensure_render_worker():
    """Keep the native Three.js render worker running while Settings > Renderer is 3d (it falls back to 2D if not)."""
    _, s = http("GET", f"{API}/settings")
    if not s or (s.get("values", {}).get("renderer") or "2d") != "3d":
        return
    worker = REPO / "tools" / "threejs" / "render_worker.py"
    if not worker.exists() or subprocess.run(["pgrep", "-f", "render_worker.py.*--watch"],
                                              capture_output=True).returncode == 0:
        return
    log("3D render worker is not running; starting it")
    subprocess.Popen([sys.executable, str(worker), "--media", str(REPO / "media"), "--watch"],
                     cwd=REPO, stdout=(OPS / "render_worker.log").open("a"), stderr=subprocess.STDOUT)


UPDATE_EVERY_S = 600
AUTO_PATHS = ("frontend/", "docs/")  # changes under these are safe to apply while production runs


def git(*args, timeout=120):
    return run("git", *args, timeout=timeout)


def auto_update_dashboard():
    """Keep the dashboard current without anyone asking: when main has new frontend/docs changes,
    fast-forward to them and rebuild only the web container. Engine changes (backend, ops, tools)
    are never applied here; they wait for a manual update and are listed in status.md."""
    if time.time() - state.get("last_update_check", 0) < UPDATE_EVERY_S:
        return
    state["last_update_check"] = time.time()
    if not (REPO / ".git").exists():
        return
    if git("status", "--porcelain", "--untracked-files=no")[1]:
        state["update_note"] = "skipped: tracked files have local changes"
        return
    code, out = git("fetch", "origin", "main", timeout=60)
    if code:
        state["update_note"] = f"could not reach GitHub: {out[-80:]}"
        return
    if git("merge-base", "--is-ancestor", "HEAD", "origin/main")[0] != 0:
        state["update_note"] = "skipped: local commits are not on origin/main"
        return
    code, revs = git("rev-list", "--first-parent", "--reverse", "HEAD..origin/main")
    revs = revs.split()
    state["update_note"] = ""
    target, files = None, set()
    for c in revs:  # take the longest run of commits that only touch the dashboard
        names = git("diff", "--name-only", f"{c}^1", c)[1].split()
        if not all(n.startswith(AUTO_PATHS) for n in names):
            break
        target, files = c, files | set(names)
    waiting = len(revs) - (revs.index(target) + 1 if target else 0)
    if waiting:
        state["update_note"] = f"{waiting} engine change(s) on main wait for a manual update"
    if not target:
        return
    code, out = git("merge", "--ff-only", target)
    if code:
        state["update_note"] = f"could not fast-forward: {out[-80:]}"
        return
    log(f"auto-update: pulled {len(files)} dashboard file(s) from main")
    if any(f.startswith("frontend/") for f in files):
        code, out = compose("up", "-d", "--build", "web", timeout=1500)
        if code:
            alert("rebuilding the dashboard after an update failed: " + out[-150:])
        else:
            log("auto-update: dashboard rebuilt")


def ensure_healthy():
    code, _ = http("GET", f"{API}/health")
    if code != 200:
        log(f"API health check failed ({code}); restarting api")
        compose("restart", "api")
        time.sleep(20)
    # The dashboard proxies /api to the api container; after an api restart it can
    # keep the old address and answer 502 ("bad API"). Restarting web fixes it.
    code, _ = http("GET", f"{WEB}/api/settings")
    if code != 200:
        log(f"dashboard cannot reach the API ({code}); restarting web")
        compose("restart", "web")
        time.sleep(5)
    return http("GET", f"{API}/health")[0] == 200


# ---------- Production ----------

def runs_active(kind):
    return [r for r in items(http("GET", f"{API}/pipeline-runs")[1]) if r["kind"] == kind and r["status"] in ACTIVE]


def keep_videos_coming():
    _, s = http("GET", f"{API}/settings")
    vals = (s or {}).get("values", {})
    auto = bool(vals.get("auto_publish"))
    if auto and not vals.get("auto_review"):
        log("auto_publish is on but auto_review is off; not producing (videos would publish with no review at all)")
        return
    if runs_active("production"):
        return  # one at a time; the laptop has little RAM
    videos = items(http("GET", f"{API}/videos")[1])
    waiting = sum(v["status"] in ("awaiting_approval", "approved") for v in videos)
    if waiting >= TARGET:
        return
    code, yt = http("GET", f"{API}/integrations/youtube")
    if code == 200 and yt and yt.get("connected") and yt.get("uploads_left_today", 1) <= 0:
        return  # no YouTube quota left today: a new Short would finish and then sit blocked at publishing
    if auto:  # nobody reviews by hand, so the daily target is the brake (YouTube only takes ~6 uploads a day)
        today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        made = sum(r["kind"] == "production" and str(r.get("created_at", ""))[:10] == today
                   and (r.get("status") in ("succeeded", "queued", "running", "awaiting_approval")
                        # blocked at publishing by a budget: the video is finished and only waits for an upload retry
                        or (r.get("status") == "blocked" and any(
                            st.get("stage") == "publishing" and st.get("status") == "budget_exceeded"
                            for st in r.get("stages") or [])))
                   for r in items(http("GET", f"{API}/pipeline-runs")[1]))
        if made >= int(vals.get("daily_video_target") or 0):
            return
    ideas = [i for i in (http("GET", f"{API}/ideas")[1] or [])
             if i["status"] == "proposed" and not i.get("needs_longer_format")]
    if ideas:
        best = max(ideas, key=lambda i: i.get("score_total") or 0)
        http("POST", f"{API}/ideas/{best['id']}/decision",
             {"decision": "approved", "note": "Watchdog: produce for review (publishing still needs approval)"})
        code, r = http("POST", f"{API}/pipeline-runs", {"kind": "production", "video_idea_id": best["id"]})
        log(f"producing idea {best['id']} ({best['title'][:60]}) run {r and r.get('id')}" if code < 300
            else f"could not start production for idea {best['id']} ({code})")
        return
    if time.time() - state["last_discovery"] >= DISCOVERY_EVERY_S and not runs_active("discovery"):
        state["last_discovery"] = time.time()
        save_state()
        code, r = http("POST", f"{API}/pipeline-runs", {"kind": "discovery"})
        log(f"no ideas left; topic search started (run {r and r.get('id')})")


BUDGET_RETRY_AFTER_S = 12 * 3600  # a run stopped by a budget is tried again this long after its latest refusal


def retry_budget_blocks():
    """A run stopped by a budget (YouTube's quota or upload limit, the paid-API cap) stays blocked until someone
    retries it, and its video keeps the factory from making new ones. Those limits lift on their own, so try the
    oldest blocked run again every 12 hours. One run at a time: if it is refused again the others would be too,
    and a refused YouTube upload can still use up quota."""
    blocked = []
    for r in items(http("GET", f"{API}/pipeline-runs?kind=production&status=blocked")[1]):
        ex = next((s for s in r.get("stages") or [] if s.get("status") == "budget_exceeded" and s.get("finished_at")), None)
        if ex:
            when = dt.datetime.fromisoformat(str(ex["finished_at"]))
            blocked.append((r["id"], ex["id"], when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)))
    if not blocked:
        return
    if dt.datetime.now(dt.timezone.utc) - max(t for _, _, t in blocked) < dt.timedelta(seconds=BUDGET_RETRY_AFTER_S):
        return  # the latest refusal is recent
    # A dead YouTube login (invalid_grant) fails every retry and turns blocked runs into failed ones: wait for a reconnect.
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=6)
    for r in items(http("GET", f"{API}/pipeline-runs?kind=production&status=failed")[1])[:30]:
        for st in r.get("stages") or []:
            if "invalid_grant" in str(st.get("error") or "") and st.get("finished_at"):
                when = dt.datetime.fromisoformat(str(st["finished_at"]))
                if (when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)) > cutoff:
                    log("YouTube login expired (invalid_grant); not retrying blocked runs until it is reconnected")
                    return
    run_id, exec_id, _ = min(blocked)
    code, _ = http("POST", f"{API}/executions/{exec_id}/retry")
    log(f"run {run_id} was stopped by a budget; trying it again" if code < 300
        else f"could not retry run {run_id} ({code})")


def refresh_stats():
    if time.time() - state["last_analytics"] < ANALYTICS_EVERY_S or runs_active("analytics"):
        return
    state["last_analytics"] = time.time()
    save_state()
    code, r = http("POST", f"{API}/pipeline-runs", {"kind": "analytics"})
    log(f"stats refresh started (run {r and r.get('id')})" if code < 300 else f"stats refresh failed to start ({code})")


# ---------- Status file ----------

def write_status(healthy):
    videos = items(http("GET", f"{API}/videos")[1]) if healthy else []
    runs = items(http("GET", f"{API}/pipeline-runs")[1])[:8] if healthy else []
    count = {}
    for v in videos:
        count[v["status"]] = count.get(v["status"], 0) + 1
    lines = [f"# Shorts Factory status, {dt.datetime.now():%Y-%m-%d %H:%M}", "",
             f"- Stack: {'healthy' if healthy else 'NOT HEALTHY'}",
             *([f"- Dashboard auto-update: {state['update_note']}"] if state.get("update_note") else []),
             f"- Videos: {', '.join(f'{k} {n}' for k, n in sorted(count.items())) or 'none'} (target awaiting approval: {TARGET})",
             "", "## Recent runs"]
    lines += [f"- {r['id']} {r['kind']} {r['status']} {r['created_at'][:16]}"
              + (f" ERROR: {str(r['error'])[:150]}" if r.get("error") else "") for r in runs]
    lines += ["", "## Recent watchdog events"] + [f"- {e}" for e in state["events"]]
    STATUS.write_text("\n".join(lines) + "\n", encoding="utf-8")


ALERTS = OPS / "alerts.md"


def alert(msg):
    """Record a problem in ops/alerts.md and show a Windows notification (same message at most hourly)."""
    last = state.setdefault("last_alert", {})
    if time.time() - last.get(msg, 0) < 3600:
        return
    last[msg] = time.time()
    log(f"ALERT: {msg}")
    with ALERTS.open("a", encoding="utf-8") as f:
        f.write(f"- {dt.datetime.now():%Y-%m-%d %H:%M} {msg}\n")
    safe = msg.replace("'", "").replace('"', "").replace("\\", "")[:200]
    if not IS_WIN:
        if IS_MAC:
            run("osascript", "-e", f'display notification "{safe}" with title "Shorts Factory problem"', timeout=15)
        return
    ps = ("Add-Type -AssemblyName System.Windows.Forms;$n=New-Object System.Windows.Forms.NotifyIcon;"
          "$n.Icon=[System.Drawing.SystemIcons]::Warning;$n.Visible=$true;"
          f"$n.ShowBalloonTip(15000,'Shorts Factory problem','{safe}','Warning');Start-Sleep 16;$n.Dispose()")
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        pass


def check_failures():
    """Alert once for each run that newly failed or got blocked."""
    seen = state.setdefault("alerted", None)
    bad = {r["id"]: r for r in items(http("GET", f"{API}/pipeline-runs")[1])[:40]
           if r["status"] in ("failed", "blocked")}
    if seen is None:  # first check: don't alert for old failures
        state["alerted"] = set(bad)
        return
    for rid in sorted(set(bad) - seen):
        r = bad[rid]
        alert(f"{r['kind']} run {rid} {r['status']}: {str(r.get('error') or '')[:150]}"
              f" (details: python ops/agents.py run {rid})")
        seen.add(rid)


def check_once():
    healthy = False
    try:
        ensure_native_ollama()
        if ensure_docker():
            ensure_stack()
            healthy = ensure_healthy()
            if healthy:
                auto_update_dashboard()
                ensure_ollama_reachable()
                ensure_render_worker()
                check_failures()
                retry_budget_blocks()
                keep_videos_coming()
                refresh_stats()
            else:
                alert("the API is down and a restart did not fix it")
        else:
            alert("Docker is not running and could not be started")
    except Exception as e:  # never let one bad check kill the loop
        alert(f"watchdog check crashed: {type(e).__name__}: {e}")
    write_status(healthy)
    try:
        import alert_sync
        alert_sync.sync(healthy)
    except Exception as e:
        log(f"alert_sync error: {e}")


def install_mac():
    """launchd agent: start at login, restart if it dies, and keep the Mac awake while it runs."""
    import plistlib
    label = "com.shortsfactory.watchdog"
    plist = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
    plist.parent.mkdir(parents=True, exist_ok=True)
    data = {"Label": label,
            "ProgramArguments": ["/usr/bin/caffeinate", "-i", "-s", sys.executable, str(Path(__file__).resolve())],
            "WorkingDirectory": str(REPO), "RunAtLoad": True, "KeepAlive": True,
            "StandardOutPath": str(OPS / "launchd.out.log"), "StandardErrorPath": str(OPS / "launchd.err.log")}
    plist.write_bytes(plistlib.dumps(data))
    run("launchctl", "unload", str(plist))
    if not any(a == "--no-start" for a in sys.argv):
        code, out = run("launchctl", "load", "-w", str(plist))
        print(out or "Started it now as well. Status: ops/status.md")
    print(f"Installed: starts at every login and restarts if it stops ({plist}). Remove with: launchctl unload {plist}")
    print("Also set Docker Desktop > Settings > General > 'Start Docker Desktop when you sign in'.")
    return 0


def install():
    """Start at logon: launchd on a Mac, the user's Startup folder on Windows (no admin rights needed)."""
    if IS_MAC:
        return install_mac()
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    exe = pyw if pyw.exists() else exe
    startup = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    launcher = startup / "ShortsFactoryWatchdog.cmd"
    launcher.write_text(f'@echo off\r\ncd /d "{REPO}"\r\nstart "" "{exe}" "{Path(__file__).resolve()}"\r\n',
                        encoding="utf-8")
    print(f"Installed: the watchdog will start every time you log in ({launcher}).")
    if not any(a == "--no-start" for a in sys.argv):
        subprocess.Popen(["cmd", "/c", str(launcher)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print("Started it now as well. Status: ops/status.md")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--install", action="store_true")
    a = ap.parse_args()
    OPS.mkdir(exist_ok=True)
    if a.install:
        sys.exit(install())
    load_state()
    log(f"watchdog started (target {TARGET}, every {CHECK_EVERY_S}s)")
    while True:
        check_once()
        if a.once:
            break
        time.sleep(CHECK_EVERY_S)


if __name__ == "__main__":
    main()
