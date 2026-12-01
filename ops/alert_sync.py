"""Publish recent watchdog alerts to the `ops-alerts` branch so a scheduled Claude check can read them.

Called by watchdog.py after each check. Costs nothing when alerts.md has not changed.
Never touches the working tree or index (git plumbing only) and never raises. If the machine has
no GitHub login the push fails quietly and is retried the next time the alerts change.
Home-directory paths are replaced with "~" first, because the branch lives in the repository.
"""
import datetime as dt
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OPS = REPO / "ops"
BRANCH = "ops-alerts"
KEEP_HOURS = 48
_last_mtime = [0.0]
_last_body = [""]
_HOME = re.compile(r"(?:/Users/|/home/|[A-Za-z]:\\Users\\)[^/\\\s'\"]+")


def _git(*args, inp=None):
    return subprocess.run(["git", "-C", str(REPO), *args], input=inp, capture_output=True,
                          text=True, timeout=60, check=True).stdout.strip()


def redact(text):
    """Hide user names inside home-directory paths."""
    return _HOME.sub("~", text)


def recent_alerts():
    """Alert lines (start with '- YYYY-MM-DD HH:MM') from the last KEEP_HOURS, first line only."""
    f = OPS / "alerts.md"
    if not f.exists():
        return []
    cutoff = dt.datetime.now() - dt.timedelta(hours=KEEP_HOURS)
    out = []
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"- (\d{4}-\d\d-\d\d \d\d:\d\d) (.*)", line)
        if m and dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M") >= cutoff:
            out.append(f"- {m.group(1)} {redact(m.group(2))[:300]}")
    return out


def sync(healthy):
    try:
        f = OPS / "alerts.md"
        mtime = f.stat().st_mtime if f.exists() else 0.0
        body = "stack: " + ("healthy" if healthy else "UNHEALTHY") + "\n" + "\n".join(recent_alerts()) + "\n"
        if mtime == _last_mtime[0] and body == _last_body[0]:
            return
        blob = _git("hash-object", "-w", "--stdin", inp=body)
        tree = _git("mktree", inp=f"100644 blob {blob}\talerts.txt\n")
        msg = f"watchdog alerts {dt.datetime.now():%Y-%m-%d %H:%M}"
        commit = _git("commit-tree", tree, "-m", msg)
        _git("update-ref", f"refs/heads/{BRANCH}", commit)
        _git("push", "--force", "origin", f"{BRANCH}:{BRANCH}")
        _last_mtime[0], _last_body[0] = mtime, body
    except Exception as e:  # sync must never break the watchdog
        print(f"alert_sync failed: {e}")
