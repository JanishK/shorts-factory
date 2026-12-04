"""Agent 12: Continuous Improvement.

Runs the experiments in app/learning.py on real retention data and turns
results into recommendations: an experiment winner (applied to the defaults
only when you allow it) and small score adjustments per topic category for
the Strategist. Pure statistics, no model calls.
"""
from __future__ import annotations

from app import learned, learning, settings_service
from app.orchestrator.base import BaseAgent, StageContext, StageResult


class ImprovementAgent(BaseAgent):
    key, name, phase = "improvement", "Continuous Improvement", 6
    description = "Runs controlled experiments on style, voice and hook length, concludes them only with enough evidence, and feeds results back into scoring and defaults."
    implemented = True

    def run(self, ctx: StageContext) -> StageResult:
        db, s = ctx.db, ctx.settings
        report = learning.evaluate(db, s)
        bonus = learning.category_bonus(db, s["experiment_min_samples"])
        old = s.get("learned_preferences") or {}
        prefs = {**old, "category_bonus": bonus}
        prefs.update(learned.compute(db))
        if "duration_s" in old:
            prefs["duration_s"] = old["duration_s"]
        if s.get("auto_tune_length", True):
            step = learned.next_duration(s, prefs.get("duration_suggestion_s"))
            if step:
                prefs["duration_s"] = step
                ctx.log("info", f"viewers leave early: target length {learned.effective_duration(s)}s -> {step}s")
        if prefs.get("best_hook_style"):
            ctx.log("info", f"learned: '{prefs['best_hook_style']}' hooks hold viewers best")
        applied = []
        for r in report:
            if r["winner"]:
                ctx.log("info", f"experiment '{r['variable']}' concluded: {r['winner']} wins")
                exp = db.get(learning.Experiment, r["experiment_id"])
                if s["auto_apply_learnings"] and exp.variable in learning.ASSIGNABLE:
                    applied.append(learning.apply_winner(db, exp, "agent:improvement"))
            elif not r["ready"]:
                ctx.log("info", f"experiment '{r['variable']}': not enough videos yet")
        settings_service.update(db, {"learned_preferences": prefs}, "agent:improvement")
        return StageResult(output={"experiments": report, "category_bonus": bonus, "applied": applied,
                                   "learned": {k: prefs.get(k) for k in ("best_hook_style", "hook_styles", "title_features", "duration_s", "winners", "losers")}})
