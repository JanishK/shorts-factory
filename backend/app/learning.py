"""Controlled experiments and what the system learns from them.

Experiments compare variants of one variable (animation style, narrator
voice, hook length) on average percentage viewed (retention), the metric
Shorts are ranked on. A variant wins only when every variant has the
minimum number of videos and the gap between the best and the runner-up is
more than twice its standard error (roughly 95% confidence). Nothing is
changed because of one video.
"""
from __future__ import annotations

import math
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import settings_service
from app.media.identity import STYLES
from app.media.tts import PERSONALITIES
from app.models import Experiment, Script, Video, VideoAnalytics

METRIC = "avg_pct_viewed"
DEFAULTS = [
    {"name": "Animation style", "variable": "animation_style", "variants": list(STYLES),
     "hypothesis": "One of the three visual styles holds viewers longer than the others."},
    {"name": "Narrator voice", "variable": "voice_personality", "variants": list(PERSONALITIES),
     "hypothesis": "Some narrator personalities keep viewers watching longer."},
    {"name": "Hook length", "variable": "hook_length", "variants": ["short (≤6 words)", "long (7-12 words)"],
     "hypothesis": "Shorter hooks keep more viewers past the first seconds."},
]
# Variables the system can assign per video (the others are only observed).
ASSIGNABLE = {"animation_style", "voice_personality"}


def ensure_experiments(db: Session, min_samples: int) -> list[Experiment]:
    have = {e.variable: e for e in db.scalars(select(Experiment).where(Experiment.status.in_(("planned", "running"))))}
    concluded = {e.variable for e in db.scalars(select(Experiment).where(Experiment.status == "concluded"))}
    for d in DEFAULTS:
        if d["variable"] not in have and d["variable"] not in concluded:
            e = Experiment(name=d["name"], hypothesis=d["hypothesis"], variable=d["variable"], variants=d["variants"],
                           status="running", min_sample_size=min_samples, started_at=datetime.now(UTC))
            db.add(e)
            have[d["variable"]] = e
    db.flush()
    return list(have.values())


def running(db: Session, variable: str) -> Experiment | None:
    return db.scalar(select(Experiment).where(Experiment.variable == variable, Experiment.status == "running"))


def assign(db: Session, variable: str) -> str | None:
    """Variant for the next video: the one with the fewest videos so far (balanced rotation)."""
    exp = running(db, variable)
    if exp is None or variable not in ASSIGNABLE:
        return None
    col = Video.animation_style if variable == "animation_style" else Video.voice_personality
    counts = {v: 0 for v in exp.variants}
    for val in db.scalars(select(col).where(col.is_not(None), Video.created_at >= exp.started_at)):
        if val in counts:
            counts[val] += 1
    return min(exp.variants, key=lambda v: (counts[v], exp.variants.index(v)))


def feature(video: Video, script: Script | None, variable: str) -> str | None:
    if variable == "animation_style":
        return video.animation_style
    if variable == "voice_personality":
        return video.voice_personality
    if variable == "hook_length" and script:
        return "short (≤6 words)" if len(script.hook.split()) <= 6 else "long (7-12 words)"
    return None


def performance(db: Session) -> list[tuple[Video, Script | None, float]]:
    """(video, script, retention) using the 7-day snapshot, else the latest milestone."""
    best: dict[int, VideoAnalytics] = {}
    rank = {"7d": 3, "48h": 2, "24h": 1}
    for a in db.scalars(select(VideoAnalytics).where(VideoAnalytics.snapshot.in_(tuple(rank)))):
        if getattr(a, METRIC) is None:
            continue
        if a.video_id not in best or rank[a.snapshot] > rank[best[a.video_id].snapshot]:
            best[a.video_id] = a
    out = []
    for vid, a in best.items():
        v = db.get(Video, vid)
        out.append((v, db.get(Script, v.script_id) if v.script_id else None, float(getattr(a, METRIC))))
    return out


def compare(groups: dict[str, list[float]], min_n: int) -> dict:
    stats = {k: {"n": len(v), "mean": round(sum(v) / len(v), 2) if v else None,
                 "sd": round(_sd(v), 2) if len(v) > 1 else None} for k, v in groups.items()}
    ready = all(len(v) >= min_n for v in groups.values())
    result = {"metric": METRIC, "variants": stats, "ready": ready, "winner": None}
    if not ready:
        return result
    ranked = sorted(groups, key=lambda k: sum(groups[k]) / len(groups[k]), reverse=True)
    a, b = groups[ranked[0]], groups[ranked[1]]
    se = math.sqrt(_sd(a) ** 2 / len(a) + _sd(b) ** 2 / len(b))
    gap = sum(a) / len(a) - sum(b) / len(b)
    result.update(gap=round(gap, 2), se=round(se, 2))
    if gap > 2 * se and gap > 0:
        result["winner"] = ranked[0]
    return result


def _sd(v: list[float]) -> float:
    if len(v) < 2:
        return 0.0
    m = sum(v) / len(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


def evaluate(db: Session, settings: dict) -> list[dict]:
    """Update every running experiment; conclude the ones with enough evidence."""
    min_n = settings["experiment_min_samples"]
    data = performance(db)
    report = []
    for exp in ensure_experiments(db, min_n):
        groups = {v: [] for v in exp.variants}
        for video, script, ret in data:
            f = feature(video, script, exp.variable)
            if f in groups and (exp.started_at is None or video.created_at >= exp.started_at):
                groups[f].append(ret)
        res = compare(groups, max(min_n, exp.min_sample_size))
        exp.result = {**res, "updated_at": datetime.now(UTC).isoformat()}
        if res["winner"]:
            exp.status, exp.ended_at = "concluded", datetime.now(UTC)
            means = res["variants"]
            exp.conclusion = (f"{res['winner']} kept viewers longest: {means[res['winner']]['mean']}% viewed on average "
                              f"(n={means[res['winner']]['n']}), {res['gap']} points ahead of the next variant "
                              f"(± {res['se']}).")
        report.append({"experiment_id": exp.id, "variable": exp.variable, "winner": res["winner"], "ready": res["ready"]})
    db.flush()
    return report


def category_bonus(db: Session, min_n: int) -> dict[str, int]:
    """Points (-5..+5) per topic category from past retention, once a category has enough videos."""
    data = performance(db)
    if len(data) < min_n:
        return {}
    overall = sum(r for *_, r in data) / len(data)
    by: dict[str, list[float]] = {}
    for v, _, r in data:
        cat = (v.idea.topic.category if v.idea and v.idea.topic else None) or "general"
        by.setdefault(cat, []).append(r)
    return {c: max(-5, min(5, round((sum(rs) / len(rs) - overall) / 2))) for c, rs in by.items() if len(rs) >= min_n}


def apply_winner(db: Session, exp: Experiment, actor: str) -> dict:
    """Make a concluded experiment's winner the default (assignable variables only)."""
    if exp.status != "concluded" or not exp.result.get("winner") or exp.variable not in ASSIGNABLE:
        raise ValueError("Only a concluded style or voice experiment with a winner can be applied")
    change = {exp.variable: exp.result["winner"]}
    settings_service.update(db, change, actor)
    exp.result = {**exp.result, "applied": True}
    return change


# ---- Target length from retention ----
LENGTH_MIN_S, LENGTH_MAX_S = 20, 60
SHORTEN_BELOW, LENGTHEN_ABOVE = 50.0, 80.0  # average % viewed


def adapt_length(db: Session, settings: dict, prefs: dict) -> dict | None:
    """Shorten the target when viewers drop off, lengthen it when they watch to the end.

    Uses only videos made since the last change, and needs `experiment_min_samples`
    of them, so one change is judged before the next. Returns the change or None.
    """
    since = prefs.get("length_changed_after_video_id", 0)
    recent = sorted((p for p in performance(db) if p[0].id > since), key=lambda p: p[0].id)
    n = settings["experiment_min_samples"]
    if len(recent) < n:
        return None
    avg = sum(r for _, _, r in recent[-n:]) / n
    cur = settings["video_duration_seconds"]
    new = cur
    if avg < SHORTEN_BELOW:
        new = max(LENGTH_MIN_S, cur - 10)
    elif avg > LENGTHEN_ABOVE:
        new = min(LENGTH_MAX_S, cur + 5)
    if new == cur:
        return None
    prefs["length_changed_after_video_id"] = recent[-1][0].id
    return {"from_s": cur, "to_s": new, "avg_pct_viewed": round(avg, 1), "videos": n}
