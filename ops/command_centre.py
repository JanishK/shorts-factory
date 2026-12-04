"""Links this Shorts Factory to a business in your AI Business Command Centre.

Every minute it:
  1. Reads the factory's state from the local API (videos waiting for approval, ideas,
     recent runs, YouTube stats, watchdog alerts) and sends a short summary to the
     Command Centre over HTTPS.
  2. Collects anything you clicked on the business page there (approve or reject a video,
     make a video from an idea, find new topics, retry a run, ...) and runs it here.
  3. Reports each result back, so the business page shows what happened.

This computer always makes the call; the Command Centre never connects to it, so nothing
here is opened to the internet. The only secret is the sync token, kept in .env.
Only the actions listed in ACTIONS can run, whatever the server sends. File paths and
video files never leave this computer.

Setup (once): on the business page in the Command Centre click "Connect Shorts Factory",
put the two lines it shows in .env, then:
    python3 ops/command_centre.py --install     start at login (launchd on a Mac) and sync every minute
    python3 ops/command_centre.py --once        one sync now, printing what happened
    python3 ops/command_centre.py               run in this window until stopped

Standard library only.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from auth import cookie_header, env_value  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
OPS = REPO / "ops"
LOG = OPS / "command_centre.log"
STATE_FILE = OPS / "command_centre_state.json"
API = os.environ.get("SHORTS_API", "http://localhost:8000/api")
IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"
ACTOR_NOTE = "From Command Centre"
UA = "shorts-factory-sync/1"
_HOME = re.compile(r"(?:/Users/|/home/|[A-Za-z]:\\Users\\)[^/\\\s'\"]+")


def log(msg):
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        if LOG.stat().st_size > 1_000_000:  # keep the log small
            LOG.write_text(LOG.read_text(encoding="utf-8")[-200_000:], encoding="utf-8")
    except OSError:
        pass


def redact(text, limit=300):
    """Hide user names in home-directory paths and cap length before anything leaves this computer."""
    return _HOME.sub("~", str(text or ""))[:limit]


def setting(key):
    return os.environ.get(key) or env_value(key)


def config():
    url, token = setting("COMMAND_CENTRE_URL").strip(), setting("COMMAND_CENTRE_TOKEN").strip()
    if not url or not token:
        return None, None, "COMMAND_CENTRE_URL and COMMAND_CENTRE_TOKEN are not set in .env"
    u = urllib.parse.urlparse(url)
    local = u.hostname in ("localhost", "127.0.0.1")
    if u.scheme != "https" and not (local and u.scheme == "http"):
        return None, None, "COMMAND_CENTRE_URL must start with https:// (the token is never sent unencrypted)"
    return url, token, None


# ---------- local Shorts Factory API ----------

def local(method, path, body=None, timeout=30):
    """(status, json or None, error text). Never raises."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", **cookie_header()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8-sig")
            return r.status, (json.loads(raw) if raw else None), ""
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode() or "{}").get("detail")
        except (ValueError, AttributeError):
            detail = None
        return e.code, None, str(detail or f"HTTP {e.code}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        return 0, None, f"Shorts Factory API not reachable ({type(e).__name__})"


def items(x):
    return x.get("items", x) if isinstance(x, dict) else (x or [])


def recent_alerts():
    try:
        import alert_sync
        out = []
        for line in alert_sync.recent_alerts()[-20:]:
            m = re.match(r"- (\d{4}-\d\d-\d\d \d\d:\d\d) (.*)", line)
            if m:
                out.append({"at": m.group(1), "text": redact(m.group(2))})
        return out
    except Exception:
        return []


def num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def snapshot():
    """A small summary of the factory. Titles, scores and statuses only: no files, paths or keys."""
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    code, health, _ = local("GET", "/health", timeout=10)
    if code != 200:
        return {"version": 1, "generatedAt": now, "healthy": False, "alerts": recent_alerts()}
    _, d, _ = local("GET", "/dashboard")
    d = d or {}
    _, vids, _ = local("GET", "/videos?status=awaiting_approval&limit=20")
    _, ideas, _ = local("GET", "/ideas?status=proposed&limit=15")
    _, runs, _ = local("GET", "/pipeline-runs?limit=15")
    _, yt, _ = local("GET", "/integrations/youtube")
    _, an, _ = local("GET", "/analytics")
    an = an or {}
    channels = {c.get("id"): c.get("name") for c in (yt or {}).get("channels") or []}
    tavg = d.get("avg_pct_viewed")
    return {
        "version": 1,
        "generatedAt": now,
        "healthy": True,
        "stats": {"videosGenerated": num(d.get("videos_generated")), "videosPublished": num(d.get("videos_published")),
                  "awaitingApproval": num(d.get("awaiting_approval")), "ideasProposed": num(d.get("ideas_proposed")),
                  "totalViews": num(d.get("total_views")), "subscribersGained": num(d.get("subscribers_gained")),
                  "avgPctViewed": num(tavg)},
        "channels": [{"name": redact(c.get("name") or "YouTube channel", 120), "connected": True,
                      "uploadsLeftToday": num((yt or {}).get("uploads_left_today"))}
                     for c in ((yt or {}).get("channels") or [])[:10]],
        "awaiting": [{"id": v["id"], "title": redact(v.get("chosen_title") or v.get("idea_title") or f"Video {v['id']}"),
                      "description": redact(v.get("description"), 600) or None, "durationS": num(v.get("duration_s")),
                      "qcScore": num(v.get("qc_score")),
                      "channel": redact(channels.get(v.get("channel_id")), 120) or None,
                      "createdAt": str(v.get("created_at") or "")[:40] or None}
                     for v in items(vids)[:20]],
        "ideas": [{"id": i["id"], "title": redact(i.get("title")), "score": num(i.get("score_total")),
                   "angle": redact(i.get("angle"), 400) or None}
                  for i in items(ideas) if not i.get("needs_longer_format")][:15],
        "runs": [{"id": r["id"], "kind": redact(r.get("kind"), 30), "status": redact(r.get("status"), 30),
                  "stage": redact(r.get("current_stage"), 60) or None, "error": redact(r.get("error")) or None,
                  "createdAt": str(r.get("created_at") or "")[:40] or None}
                 for r in items(runs)[:15]],
        "alerts": recent_alerts(),
        "views": [{"date": b["date"], "views": int(b.get("views") or 0)} for b in (an.get("timeseries") or [])[-60:]],
        "topVideos": [{"id": t["video_id"], "title": redact(t.get("title")), "views": int(t.get("views") or 0)}
                      for t in (an.get("top_videos") or [])[:10]],
    }


# ---------- actions (the only things the Command Centre can make happen here) ----------

def _ok(code, err, done):
    return (True, done) if 200 <= code < 300 else (False, err)


def approve_video(p):
    code, _, err = local("POST", f"/videos/{int(p['id'])}/decision", {"decision": "approved", "note": ACTOR_NOTE})
    return _ok(code, err, "Approved; it publishes at your next publish slot")


def reject_video(p):
    note = f"{ACTOR_NOTE}: {p['note']}" if p.get("note") else ACTOR_NOTE
    code, _, err = local("POST", f"/videos/{int(p['id'])}/decision", {"decision": "rejected", "note": note[:300]})
    return _ok(code, err, "Rejected")


def produce_idea(p):
    iid = int(p["id"])
    code, _, err = local("POST", f"/ideas/{iid}/decision", {"decision": "approved", "note": ACTOR_NOTE})
    if not 200 <= code < 300:
        return False, err
    code, r, err = local("POST", "/pipeline-runs", {"kind": "production", "video_idea_id": iid})
    return _ok(code, err, f"Production started (run #{(r or {}).get('id')})")


def reject_idea(p):
    code, _, err = local("POST", f"/ideas/{int(p['id'])}/decision", {"decision": "rejected", "note": ACTOR_NOTE})
    return _ok(code, err, "Idea rejected")


def retry_run(p):
    code, r, err = local("GET", f"/pipeline-runs/{int(p['id'])}")
    if code != 200:
        return False, err
    stuck = [s for s in (r or {}).get("stages") or []
             if s.get("status") in ("failed", "not_implemented", "not_connected", "disabled", "budget_exceeded")]
    if not stuck:
        return False, "Nothing to retry: no failed or blocked stage in this run"
    code, _, err = local("POST", f"/executions/{stuck[0]['id']}/retry")
    return _ok(code, err, f"Retrying from {str(stuck[0].get('stage', '')).replace('_', ' ')}")


def cancel_run(p):
    code, _, err = local("POST", f"/pipeline-runs/{int(p['id'])}/cancel")
    return _ok(code, err, "Cancelled")


def start(kind, done):
    def go(_p):
        code, r, err = local("POST", "/pipeline-runs", {"kind": kind})
        return _ok(code, err, f"{done} (run #{(r or {}).get('id')})")
    return go


ACTIONS = {
    "approve_video": approve_video,
    "reject_video": reject_video,
    "produce_idea": produce_idea,
    "reject_idea": reject_idea,
    "retry_run": retry_run,
    "cancel_run": cancel_run,
    "run_discovery": start("discovery", "Topic search started"),
    "refresh_stats": start("analytics", "Stats refresh started"),
}


def run_command(cmd):
    fn = ACTIONS.get(cmd.get("action"))
    if fn is None:
        return False, "This action isn't supported by this version of Shorts Factory"
    try:
        ok, msg = fn(cmd.get("params") or {})
    except (KeyError, TypeError, ValueError):
        return False, "The action was missing its details"
    except Exception as e:  # one bad action never stops the loop
        return False, f"Crashed: {type(e).__name__}"
    return ok, redact(msg)


# ---------- talking to the Command Centre ----------

def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"results": []}


def save_state(state):
    try:
        STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass


def post_sync(url, token, body):
    """(status, json). The free server can take up to a minute to wake, so the timeout is long."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}",
                                          "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, None
    except (urllib.error.URLError, OSError, ValueError) as e:
        log(f"could not reach the Command Centre ({type(e).__name__}); will try again")
        return 0, None


def sync_once(state):
    """One round. Returns seconds to wait before the next one."""
    url, token, problem = config()
    if problem:
        log(problem)
        return 600
    snap = snapshot()
    code, res = post_sync(url, token, {"snapshot": snap, "results": state["results"][:50]})
    if code == 401:
        log("the Command Centre rejected the sync token. Make a new one on the business page and update .env")
        return 600
    if code == 400:
        log("the Command Centre refused this update as invalid; sending a minimal one")
        code, res = post_sync(url, token, {"results": state["results"][:50]})
    if code != 200 or res is None:
        if code:
            log(f"Command Centre answered {code}; will try again")
        return 60 if code in (0, 502, 503, 504) else 300  # 0/5xx: server asleep or waking
    state["results"] = state["results"][50:]
    save_state(state)
    commands = [c for c in res.get("commands") or [] if isinstance(c, dict)][:10]
    for c in commands:
        ok, msg = run_command(c)
        log(f"{c.get('action')} {json.dumps(c.get('params') or {})}: {'ok' if ok else 'failed'} - {msg}")
        state["results"].append({"id": str(c.get("id"))[:40], "ok": ok, "message": msg})
    save_state(state)
    if commands:  # report results and the new state straight away, so the page updates quickly
        code, _ = post_sync(url, token, {"snapshot": snapshot(), "results": state["results"][:50]})
        if code == 200:
            state["results"] = state["results"][50:]
            save_state(state)
    try:
        return max(30, min(600, int(res.get("pollSeconds") or 60)))
    except (TypeError, ValueError):
        return 60


# ---------- start at login ----------

def install():
    script = Path(__file__).resolve()
    if IS_MAC:
        import plistlib
        import subprocess
        label = "com.shortsfactory.commandcentre"
        plist = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
        plist.parent.mkdir(parents=True, exist_ok=True)
        plist.write_bytes(plistlib.dumps({
            "Label": label, "ProgramArguments": [sys.executable, str(script)], "WorkingDirectory": str(REPO),
            "RunAtLoad": True, "KeepAlive": True,
            "StandardOutPath": str(OPS / "launchd.cc.out.log"), "StandardErrorPath": str(OPS / "launchd.cc.err.log")}))
        subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
        subprocess.run(["launchctl", "load", "-w", str(plist)], capture_output=True)
        print(f"Installed and started: syncs with the Command Centre every minute, from every login ({plist}).")
        print(f"Remove with: launchctl unload {plist}")
        return 0
    if IS_WIN:
        import subprocess
        exe = Path(sys.executable)
        exe = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
        startup = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        launcher = startup / "ShortsFactoryCommandCentre.cmd"
        launcher.write_text(f'@echo off\r\ncd /d "{REPO}"\r\nstart "" "{exe}" "{script}"\r\n', encoding="utf-8")
        subprocess.Popen(["cmd", "/c", str(launcher)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print(f"Installed and started: syncs every minute, from every logon ({launcher}).")
        return 0
    print("Automatic start is set up for macOS and Windows only. Run it with: python3 ops/command_centre.py")
    return 1


def main():
    ap = argparse.ArgumentParser(description="Sync Shorts Factory with the AI Business Command Centre")
    ap.add_argument("--once", action="store_true", help="one sync, then exit")
    ap.add_argument("--install", action="store_true", help="start automatically at login")
    a = ap.parse_args()
    if a.install:
        _, _, problem = config()
        if problem:
            print(f"Not installed: {problem}.")
            return 1
        return install()
    state = load_state()
    log("Command Centre sync started")
    while True:
        try:
            wait = sync_once(state)
        except Exception as e:  # never let one bad round stop the loop
            log(f"sync crashed: {type(e).__name__}: {redact(e)}")
            wait = 120
        if a.once:
            return 0
        time.sleep(wait)


if __name__ == "__main__":
    sys.exit(main())
