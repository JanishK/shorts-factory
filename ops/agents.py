"""Run and inspect the Shorts Factory agents from the command line.

The agents themselves are Python modules in backend/app/agents/ and run inside the
Docker worker. This script starts their pipelines and reads results through the API,
so it works from PowerShell on the laptop. Standard library only.

    python ops\\agents.py list                  the agents and the file each lives in
    python ops\\agents.py status                stack health, videos, recent runs
    python ops\\agents.py errors                failed or blocked stages, with the error
    python ops\\agents.py discover              trend discovery -> research -> strategist
    python ops\\agents.py produce [IDEA_ID]     script -> animation -> voice -> video -> QC -> SEO
                                                (best proposed idea if no id; stops at the approval gate)
    python ops\\agents.py analytics             fetch YouTube stats and run the improvement agent
    python ops\\agents.py run RUN_ID            one run, stage by stage
    python ops\\agents.py retry EXECUTION_ID    retry a failed stage
"""
import json
import sys
import urllib.error
import urllib.request

API = "http://localhost:8000/api"

AGENTS = [
    ("trend_discovery", "discovery", "Finds trending topics (RSS, YouTube, Wikipedia)"),
    ("research", "discovery", "Researches and fact-checks a topic against sources"),
    ("strategist", "discovery", "Scores topics and proposes video ideas"),
    ("scriptwriter", "production", "Writes the script (Claude if configured, else local model)"),
    ("animation_director", "production", "Plans scenes, icons and camera moves"),
    ("voiceover", "production", "Narrates with Kokoro (Piper fallback)"),
    ("video_production", "production", "Renders the 1080x1920 60 fps video"),
    ("quality_control", "production", "Checks format, duration, captions, audio"),
    ("seo", "production", "Writes title, description, tags"),
    ("marketing", "production", "Drafts the pinned comment and promotion notes"),
    ("publisher", "production", "Uploads to YouTube after your approval (stage 'publishing')"),
    ("analytics", "analytics", "Pulls YouTube stats for published videos"),
    ("improvement", "analytics", "Learns from stats and adjusts strategy"),
]


def http(method, path, body=None):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8-sig")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        sys.exit(f"API error {e.code}: {e.read().decode(errors='replace')[:300]}")
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"Cannot reach the API at {API} ({e}). Is Docker running? Try: python ops\\watchdog.py --once")


def items(x):
    return x.get("items", x) if isinstance(x, dict) else (x or [])


def start(kind, **extra):
    r = http("POST", "/pipeline-runs", {"kind": kind, **extra})
    print(f"started {kind} run {r['id']}. Follow it with: python ops\\agents.py run {r['id']}")


def show_run(run_id):
    r = http("GET", f"/pipeline-runs/{run_id}")
    print(f"run {r['id']} {r['kind']} {r['status']} video={r.get('video_id')} {r.get('error') or ''}")
    for e in r.get("stages", []):
        print(f"  [{e.get('id')}] {e['stage']:<20} {e['status']:<18} {str(e.get('error') or '')[:150]}")


def main(argv):
    cmd = argv[0] if argv else "help"
    if cmd == "list":
        for key, pipe, what in AGENTS:
            print(f"{key:<20} {pipe:<11} backend/app/agents/{key}.py  {what}")
    elif cmd == "status":
        print("API:", http("GET", "/health"))
        counts = {}
        for v in items(http("GET", "/videos")):
            counts[v["status"]] = counts.get(v["status"], 0) + 1
        print("videos:", counts)
        for r in items(http("GET", "/pipeline-runs"))[:10]:
            print(f"  {r['id']} {r['kind']:<10} {r['status']:<18} {r['created_at'][:16]} {str(r.get('error') or '')[:100]}")
    elif cmd == "errors":
        bad = [r for r in items(http("GET", "/pipeline-runs"))[:40] if r["status"] in ("failed", "blocked")]
        if not bad:
            print("no failed or blocked runs in the last 40")
        for r in bad:
            show_run(r["id"])
    elif cmd == "discover":
        start("discovery")
    elif cmd == "produce":
        if len(argv) > 1:
            idea = int(argv[1])
        else:
            ideas = [i for i in http("GET", "/ideas") if i["status"] == "proposed" and not i.get("needs_longer_format")]
            if not ideas:
                sys.exit("no proposed ideas; run: python ops\\agents.py discover")
            idea = max(ideas, key=lambda i: i.get("score_total") or 0)["id"]
        http("POST", f"/ideas/{idea}/decision", {"decision": "approved", "note": "Started from ops/agents.py"})
        start("production", video_idea_id=idea)
    elif cmd == "analytics":
        start("analytics")
    elif cmd == "run" and len(argv) > 1:
        show_run(int(argv[1]))
    elif cmd == "retry" and len(argv) > 1:
        http("POST", f"/executions/{int(argv[1])}/retry")
        print("retry queued")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
