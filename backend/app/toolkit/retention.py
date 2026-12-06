"""Find where viewers leave, from a retention curve [[time_ratio, watch_ratio], ...]."""
from __future__ import annotations


def analyze(curve: list, duration_s: float, words: list[dict] | None = None) -> dict:
    """Return hook leak, the biggest cliff and the spoken line at that moment.

    `words` is an optional list of {"word", "start"} (seconds) from the voiceover.
    """
    pts = sorted((float(a), float(b)) for a, b in curve if a is not None and b is not None)
    if len(pts) < 3 or duration_s <= 0:
        return {}
    def at(ratio: float) -> float:
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x0 <= ratio <= x1:
                return y0 if x1 == x0 else y0 + (y1 - y0) * (ratio - x0) / (x1 - x0)
        return pts[-1][1] if ratio > pts[-1][0] else pts[0][1]
    hook_ratio = min(3 / duration_s, 1.0)
    hook_leak = max(0.0, 1.0 - at(hook_ratio))   # share gone in the first 3 seconds
    cliff = max(((y0 - y1, x0, x1) for (x0, y0), (x1, y1) in zip(pts, pts[1:])), default=(0, 0, 0))
    drop, x0, x1 = cliff
    out = {"hook_leak": round(hook_leak, 3), "cliff_drop": round(max(drop, 0), 3),
           "cliff_at_s": round((x0 + x1) / 2 * duration_s, 1), "advice": []}
    if words:
        t = x1 * duration_s
        line = [w["word"] for w in words if t - 3 <= float(w["start"]) <= t]
        out["line_at_cliff"] = " ".join(line)
    if hook_leak > 0.35:
        out["advice"].append("lose over a third of viewers in the first 3s: rewrite the hook")
    if drop > 0.12:
        out["advice"].append(f"sharp drop around {out['cliff_at_s']}s: tighten or reorder that moment")
    return out
