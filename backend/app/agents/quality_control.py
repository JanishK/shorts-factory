"""Agent 8: Quality Control.

Scores the rendered video out of 100 from measurements, not opinions:
format, duration, audio/video sync, loudness, dead air and black frames,
caption accuracy, script accuracy against the verified research, licence
records and scene coverage. Below the threshold (default 85) the run goes
back to the earliest stage that can fix the failed checks, at most twice.
"""
from __future__ import annotations

import re
from pathlib import Path

from app.agents._common import current_video, video_script, video_storyboard, video_voiceover
from app.agents.scriptwriter import check as script_check
from app import learned
from app.config import get_settings
from app.media import probe
from app.media.identity import FPS, H, W
from app.models import ResearchRecord, VideoIdea
from app.orchestrator.base import BaseAgent, PermanentError, StageContext, StageResult
from app.orchestrator.pipelines import PIPELINES

NOT_CHECKED = ["grammar and tone (review the script in Video Studio)",
               "spoken audio vs script (narration is synthesised from the script text, so it matches by construction)"]


def _norm(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower())


def evaluate(*, info: dict, stats: dict, script, voiceover, scenes, assets: list, facts_text: str,
             target_s: int) -> list[dict]:
    checks: list[dict] = []

    def add(key, label, weight, passed, detail, fix):
        checks.append({"key": key, "label": label, "weight": weight, "passed": bool(passed), "detail": detail,
                       "fix_stage": fix})

    fmt_ok = (info["width"], info["height"]) == (W, H) and info["vcodec"] == "h264" and info["pix_fmt"] == "yuv420p" \
        and info["acodec"] == "aac" and any(abs((info["fps"] or 0) - f) < 0.5 for f in (FPS, 30))
    add("format", f"1080x1920 H.264 + AAC, {FPS} or 30 fps", 15, fmt_ok,
        f"{info['width']}x{info['height']} {info['vcodec']}/{info['pix_fmt']} {info['fps']} fps, audio {info['acodec']}",
        "video_production")

    lo, hi = round(target_s * 0.6, 1), min(180, target_s * 2 + 6)
    add("duration", "Duration fits the format", 10, lo <= info["duration"] <= hi,
        f"{info['duration']:.1f}s (allowed {lo}-{hi}s)", "scriptwriter")

    drift = abs(info["a_duration"] - info["v_duration"])
    add("sync", "Audio and video line up", 10, drift <= 0.15 and info["v_duration"] >= voiceover.duration_s - 0.2,
        f"audio {info['a_duration']:.2f}s, video {info['v_duration']:.2f}s, narration {voiceover.duration_s:.2f}s",
        "video_production")

    lufs, tp = stats["lufs"], stats["true_peak"]
    add("loudness", "Loudness -14 LUFS (±2), peak below -1 dB", 10,
        lufs is not None and -16 <= lufs <= -12 and tp is not None and tp <= -0.5,
        f"{lufs} LUFS, true peak {tp} dB", "video_production")

    long_silence = [s for s in stats["silences"] if s >= 1.0]
    frozen = stats.get("frozen", [])
    add("dead_air", "No dead air, black or frozen frames", 10, not long_silence and not stats["black"] and not frozen,
        f"{len(long_silence)} silence(s) over 1s, {len(stats['black'])} black and {len(frozen)} frozen stretch(es) (2s+)",
        "video_production")

    spoken = [_norm(w) for w in script.voiceover_text.split() if _norm(w)]
    shown = [_norm(w["word"]) for w in voiceover.word_timings if _norm(w["word"])]
    times_ok = all(w["start"] <= w["end"] for w in voiceover.word_timings) and \
        all(a["start"] <= b["start"] for a, b in zip(voiceover.word_timings, voiceover.word_timings[1:])) and \
        all(w["end"] <= info["duration"] + 0.05 for w in voiceover.word_timings)
    add("captions", "Captions match the script and stay in time", 15, spoken == shown and times_ok,
        "match" if spoken == shown else f"{len(shown)} caption words vs {len(spoken)} script words", "voiceover")

    cand = {"hook": script.hook, "body": script.body, "payoff": script.payoff, "scenes": script.scene_breakdown or []}
    problems = script_check(cand, facts_text, target_s)
    on_screen = " ".join(f"{s.direction.get('emphasis', '')} {s.direction.get('number', '')}" for s in scenes)
    from app.agents.research import numbers
    extra = numbers(on_screen) - numbers(script.voiceover_text)
    if extra:
        problems.append(f"on-screen numbers not in the narration: {', '.join(sorted(extra))}")
    add("accuracy", "Script and on-screen text match the verified facts", 15, not problems,
        "; ".join(problems) or "all numbers traceable, no filler", "scriptwriter")

    unlicensed = [a["kind"] for a in assets if not a.get("license")]
    add("licensing", "Every asset has a licence record", 10, assets and not unlicensed,
        f"missing: {', '.join(unlicensed)}" if unlicensed else f"{len(assets)} assets recorded", "video_production")

    ordered = sorted(scenes, key=lambda s: s.order)
    contiguous = ordered and abs(ordered[0].start_s) < 0.01 and \
        all(abs(a.end_s - b.start_s) < 0.01 for a, b in zip(ordered, ordered[1:])) and \
        abs(ordered[-1].end_s - voiceover.duration_s) < 0.05 and all(s.render_status == "rendered" for s in ordered)
    add("scenes", "Scenes cover the whole narration", 5, contiguous, f"{len(ordered)} scenes", "voiceover")
    return checks


class QualityControlAgent(BaseAgent):
    key, name, phase = "quality_control", "Quality Control", 3
    description = "Measures format, duration, sync, loudness, dead air, captions, script accuracy, licences and scene coverage; scores 0-100 and sends work back below the threshold."
    requires, implemented = ("ffmpeg",), True

    def run(self, ctx: StageContext) -> StageResult:
        db, cfg = ctx.db, get_settings()
        video = current_video(ctx)
        if not video.file_path or not Path(video.file_path).exists():
            raise PermanentError("No rendered file to check")
        script, sb, vo = video_script(ctx, video), video_storyboard(ctx, video), video_voiceover(ctx, video)
        idea = db.get(VideoIdea, video.video_idea_id)
        rec = db.get(ResearchRecord, idea.research_record_id) if idea and idea.research_record_id else None
        facts = "\n".join(f["claim"] for f in (rec.verified_facts if rec else []))
        ffprobe = str(Path(cfg.ffmpeg_binary).with_name("ffprobe")) if "/" in cfg.ffmpeg_binary else "ffprobe"
        checks = evaluate(info=probe.probe(video.file_path, ffprobe), stats=probe.media_stats(video.file_path, cfg.ffmpeg_binary),
                          script=script, voiceover=vo, scenes=sb.scenes, assets=video.assets or [], facts_text=facts,
                          target_s=learned.effective_duration(ctx.settings))
        score = sum(c["weight"] for c in checks if c["passed"])
        threshold = ctx.settings["min_quality_score"]
        failed = [c for c in checks if not c["passed"]]
        video.qc_score = score
        video.qc_report = {"score": score, "threshold": threshold, "checks": checks, "not_checked": NOT_CHECKED,
                           "passed": score >= threshold}
        for c in failed:
            ctx.log("warn", f"QC: {c['label']}: {c['detail']}")
        ctx.log("info", f"QC score {score}/100 (threshold {threshold})")
        if score >= threshold:
            video.status = "qc_passed"
            return StageResult(output={"qc_score": score, "passed": True, "warnings": [c["key"] for c in failed]})

        video.status = "qc_failed"
        order = PIPELINES["production"]
        target = min((c["fix_stage"] for c in failed), key=order.index)
        reason = f"QC {score}/100: " + "; ".join(f"{c['label']} ({c['detail']})" for c in failed)
        if target == "scriptwriter" and script.edited_by_human:
            raise PermanentError(reason + ". The script was edited by hand, so it was not rewritten automatically.")
        return StageResult(output={"qc_score": score, "passed": False}, rework_stage=target, rework_reason=reason[:1000])
