"""How many Shorts can this machine make per day, running 24/7?

Produces N real videos one after another (default 2) through the normal pipeline, times every stage
(script, animation, voice, render, QC, SEO...), and projects videos per day. Nothing is published:
produced videos wait for your approval like any other. Works on Windows and macOS.

    python ops/benchmark.py            two videos
    python ops/benchmark.py -n 1       one video (faster)

Stop the watchdog first so it doesn't compete for the CPU:  (Mac) launchctl unload ~/Library/LaunchAgents/com.shortsfactory.watchdog.plist
Writes ops/benchmark.md. Standard library only.
"""
import argparse, datetime as dt, json, sys, time, urllib.error, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from auth import cookie_header  # noqa: E402

API = "http://localhost:8000/api"
OUT = Path(__file__).resolve().parent / "benchmark.md"
DONE = {"succeeded", "failed", "blocked", "cancelled", "awaiting_approval"}


def http(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **cookie_header()})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8-sig")
            return json.loads(raw) if raw else None
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"Cannot reach the API ({e}). Is the stack running? python ops/watchdog.py --once")


def items(x):
    return x.get("items", x) if isinstance(x, dict) else (x or [])


def wait(run_id, limit_s):
    t0 = time.time()
    while time.time() - t0 < limit_s:
        r = http("GET", f"/pipeline-runs/{run_id}")
        stages = r.get("stages", [])
        if r["status"] in DONE or (stages and all(s["status"] in ("succeeded", "waiting", "skipped") for s in stages)
                                   and any(s["status"] == "waiting" for s in stages)):
            return r
        time.sleep(10)
    sys.exit(f"run {run_id} did not finish within {limit_s // 60} minutes")


def ideas():
    return [i for i in items(http("GET", "/ideas")) if i["status"] == "proposed" and not i.get("needs_longer_format")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=2)
    n = ap.parse_args().n
    pool = ideas()
    if len(pool) < n:
        print("Not enough ideas yet; running topic discovery first (a few minutes)...")
        wait(http("POST", "/pipeline-runs", {"kind": "discovery"})["id"], 1800)
        pool = ideas()
    pool = sorted(pool, key=lambda i: i.get("score_total") or 0, reverse=True)[:n]
    if not pool:
        sys.exit("No ideas available. Check Trend Discovery in the dashboard.")
    results = []
    for k, idea in enumerate(pool, 1):
        http("POST", f"/ideas/{idea['id']}/decision", {"decision": "approved", "note": "benchmark"})
        t0 = time.time()
        print(f"[{k}/{len(pool)}] producing: {idea['title'][:70]}", flush=True)
        r = wait(http("POST", "/pipeline-runs", {"kind": "production", "video_idea_id": idea["id"]})["id"], 3 * 3600)
        wall = time.time() - t0
        stages = [(s["stage"], (s.get("duration_ms") or 0) / 1000, s["status"]) for s in r["stages"] if (s.get("duration_ms"))]
        ok = r["status"] != "failed" and not r.get("error")
        print(f"    {'ok' if ok else 'FAILED'} in {wall / 60:.1f} min", flush=True)
        results.append((idea["title"], wall, stages, ok))
    good = [r for r in results if r[3]]
    lines = [f"# Benchmark {dt.datetime.now():%Y-%m-%d %H:%M}", ""]
    for title, wall, stages, ok in results:
        lines += [f"## {title[:80]} ({'ok' if ok else 'FAILED'}, {wall / 60:.1f} min)"]
        lines += [f"- {s:<20} {d:6.0f} s  {st}" for s, d, st in stages] + [""]
    if good:
        avg = sum(r[1] for r in good) / len(good)
        per_day = 86400 / avg
        lines += ["## Projection", f"- Average {avg / 60:.1f} min per video (script to QC/SEO, one at a time)",
                  f"- **About {per_day:.0f} videos/day** if it runs 24/7 with nothing else on the machine",
                  f"- Realistic (about 80%, allowing topic search, stats and restarts): **{per_day * 0.8:.0f}/day**"]
    else:
        lines += ["No video finished successfully; see the dashboard's Agent Monitoring for the error."]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[-4:]) if good else lines[-1])
    print(f"Full report: {OUT}")


if __name__ == "__main__":
    main()
