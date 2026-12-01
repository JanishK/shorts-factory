"""Agent 12: Continuous Improvement.

Runs the experiments in app/learning.py on real retention data and turns
results into recommendations: an experiment winner (applied to the defaults
only when you allow it) and small score adjustments per topic category for
the Strategist. Pure statistics, no model calls.
"""
from __future__ import annotations

from app import learning, settings_service
from app.orchestrator.base import BaseAgent, StageContext, StageResult


class ImprovementAgent(BaseAgent):
    key, name, phase = "improvement", "Continuous Improvement", 6
    description = "Runs controlled experiments on style, voice and hook length, concludes them only with enough evidence, and feeds results back into scoring and defaults."
    implemented = True

    def run(self, ctx: StageContext) -> StageResult:
        db, s = ctx.db, ctx.settings
        report = learning.evaluate(db, s)
        bonus = learning.category_bonus(db, s["experiment_min_samples"])
        prefs = {**(s.get("learned_preferences") or {}), "category_bonus": bonus}
        applied = []
        for r in report:
            if r["winner"]:
                ctx.log("info", f"experiment '{r['variable']}' concluded: {r['winner']} wins")
                exp = db.get(learning.Experiment, r["experiment_id"])
                if s["auto_apply_learnings"] and exp.variable in learning.ASSIGNABLE:
                    applied.append(learning.apply_winner(db, exp, "agent:improvement"))
            elif not r["ready"]:
                ctx.log("info", f"experiment '{r['variable']}': not enough videos yet")
        changes = {"learned_preferences": prefs}
        length = learning.adapt_length(db, s, prefs)
        if length:
            changes["video_duration_seconds"] = length["to_s"]
            ctx.log("info", f"target length {length['from_s']}s -> {length['to_s']}s "
                            f"(last {length['videos']} videos averaged {length['avg_pct_viewed']}% viewed)")
        settings_service.update(db, changes, "agent:improvement")
        return StageResult(output={"experiments": report, "category_bonus": bonus, "applied": applied,
                                   "length_change": length})
