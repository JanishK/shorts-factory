"""Phase 2: sources, LLM client, and the four research agents.

External services are replaced with recorded-shape fixtures: no network and
no real model are needed to run these tests.
"""
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app import llm as llm_mod
from app import settings_service
from app.agents import research as research_mod
from app.agents import scriptwriter as script_mod
from app.agents import strategist as strat_mod
from app.agents import trend_discovery as td_mod
from app.models import AgentExecution, LlmCache, PipelineRun, ResearchRecord, Script, TrendingTopic, Video, VideoIdea
from app.orchestrator import engine
from app.orchestrator.base import TransientError
from app.sources import rss, wikipedia
from app.sources.common import Candidate, dedupe_key, similarity

# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #
SOURCE_A = ("Tardigrades can survive in the vacuum of space for 10 days. Scientists exposed tardigrades to open space "
            "in 2007 aboard the FOTON-M3 mission and many survived and later reproduced. " * 4)
SOURCE_B = ("The FOTON-M3 experiment showed that tardigrades can survive in the vacuum of space for 10 days. "
            "Tardigrades enter a dried state called a tun. Some researchers claim they could live on Mars. " * 4)


class FakeLLM:
    """Returns canned JSON per agent, chosen by the schema's keys."""

    provider, model = "fake", "fake-1"

    def __init__(self, responses=None):
        self.calls = 0
        self.responses = responses or {}

    def json(self, db, system, prompt, schema, use_cache=True):
        self.calls += 1
        keys = tuple(sorted(schema["properties"]))
        data = self.responses[keys]
        data = data(self.calls, prompt) if callable(data) else data
        return llm_mod.LLMResult(data, "fake", "fake-1")


RESEARCH_KEYS = tuple(sorted(research_mod.SCHEMA["properties"]))
STRAT_KEYS = tuple(sorted(strat_mod.SCHEMA["properties"]))
SCRIPT_KEYS = tuple(sorted(script_mod.SCHEMA["properties"]))

RESEARCH_REPLY = {
    "summary": "Tardigrades are tiny animals that survived exposure to space.",
    "best_angle": "An animal smaller than a grain of sand survived open space.",
    "claims": [
        {"claim": "Tardigrades can survive in the vacuum of space for 10 days.", "sources": [1, 2]},
        {"claim": "Tardigrades could live on Mars.", "sources": [2]},
        {"claim": "Tardigrades survived in space for 30 days.", "sources": [1]},
    ],
    "uncertain": ["Whether they could live on Mars"],
}
STRAT_REPLY = {"title": "The animal that survived open space", "angle": "Tiny but unkillable",
               "audience_curiosity": 18, "engagement": 12, "originality": 11, "visual_potential": 14,
               "needs_longer_format": False, "rationale": "Surprising and easy to animate."}
GOOD_SCRIPT = {"hook": "This animal survived open space.",
               "body": "Tardigrades lasted 10 days in the vacuum of space in 2007.",
               "payoff": "Then they woke up and had babies.", "alt_hook": "Space couldn't kill it.",
               "scenes": [{"narration": "This animal survived open space.", "visual": "Tardigrade floating past Earth"},
                          {"narration": "Tardigrades lasted 10 days in the vacuum of space in 2007.", "visual": "Day counter"},
                          {"narration": "Then they woke up and had babies.", "visual": "Tiny eggs hatch"}]}
LONG_SCRIPT = {**GOOD_SCRIPT, "body": " ".join(["Tardigrades lasted ten days in the vacuum of space"] * 5)}


def fake_llm(over=None):
    return FakeLLM({RESEARCH_KEYS: RESEARCH_REPLY, STRAT_KEYS: STRAT_REPLY,
                    SCRIPT_KEYS: {"candidates": [GOOD_SCRIPT, LONG_SCRIPT]}, **(over or {})})


@pytest.fixture
def sources(monkeypatch):
    cands = [
        Candidate("Tardigrades survive the vacuum of space", "wikipedia", url="https://en.wikipedia.org/wiki/Tardigrade",
                  signal=70, growth_rate=1.2),
        Candidate("Tardigrades survive vacuum of space, study", "rss", url="https://news.example.com/tardigrades", signal=40),
        Candidate("Why bees dance", "rss", url="https://news.example.com/bees", signal=30),
        Candidate("Tardigrades survive the vacuum of space!!", "youtube", url="https://youtube.com/watch?v=x", signal=60),
        Candidate("Top 10 celebrity outfits", "youtube", url="https://youtube.com/watch?v=y", signal=90),
    ]
    monkeypatch.setattr(td_mod, "_sources", lambda s: {"wikipedia": lambda: cands[:1], "rss": lambda: cands[1:3],
                                                         "youtube": lambda: cands[3:]})

    def fake_get(url, **kw):
        return SimpleNamespace(text=f"<html><body><p>{SOURCE_A}</p></body></html>")

    monkeypatch.setattr(research_mod, "http_get", fake_get)
    monkeypatch.setattr(research_mod.wikipedia, "search", lambda q, limit=1: ["Tardigrade"])
    monkeypatch.setattr(research_mod.wikipedia, "external_links", lambda t: [])
    monkeypatch.setattr(research_mod.wikipedia, "article_text",
                        lambda t: (SOURCE_B, "https://en.wikipedia.org/wiki/Tardigrade"))
    return cands


def use_llm(monkeypatch, fake):
    for m in (research_mod, strat_mod, script_mod):
        monkeypatch.setattr(m, "get_client", lambda fake=fake: fake)
    return fake


def ready_registry(monkeypatch):
    """Real Phase 2 agents, with the LLM integration treated as ready."""
    from app.orchestrator import registry
    for a in registry.REGISTRY.values():
        if a.key in ("research", "strategist", "scriptwriter"):
            monkeypatch.setattr(a, "requires", ())
    return registry.REGISTRY


def drain(db, reg):
    for _ in range(40):
        ex = engine.claim_next(db, "w")
        if ex is None:
            return
        engine.execute(db, ex, reg)


# --------------------------------------------------------------------------- #
# Source parsing
# --------------------------------------------------------------------------- #
RSS_XML = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Sci</title>
<item><title>Octopus dreams decoded</title><link>https://a.example/octo</link><description>&lt;p&gt;Sleep study&lt;/p&gt;</description>
<pubDate>{fresh}</pubDate></item>
<item><title>Old news</title><link>https://a.example/old</link><pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_rss_parses_and_drops_stale_items(monkeypatch):
    fresh = (datetime.now(UTC) - timedelta(hours=3)).strftime("%a, %d %b %Y %H:%M:%S GMT").encode()
    monkeypatch.setattr(rss, "http_get", lambda url: SimpleNamespace(content=RSS_XML.replace(b"{fresh}", fresh)))
    items = rss.fetch_feed("https://a.example/feed")
    assert [i.title for i in items] == ["Octopus dreams decoded"]
    assert items[0].summary == "Sleep study" and 50 < items[0].signal <= 60


def test_wikipedia_most_read_filters_people_and_computes_growth(monkeypatch):
    feed = {"mostread": {"articles": [
        {"normalizedtitle": "Main Page", "views": 9e6, "view_history": []},
        {"normalizedtitle": "Some Actor", "description": "American actor (born 1980)", "views": 500000,
         "view_history": [{"views": 1000}, {"views": 500000}]},
        {"normalizedtitle": "Mantis shrimp", "description": "Order of crustaceans", "views": 60000,
         "view_history": [{"views": 20000}, {"views": 20000}, {"views": 60000}],
         "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Mantis_shrimp"}}, "extract": "Crustaceans."},
    ]}}
    monkeypatch.setattr(wikipedia, "http_get", lambda url, **k: SimpleNamespace(json=lambda: feed))
    items = wikipedia.most_read()
    assert [i.title for i in items] == ["Mantis shrimp"]
    assert items[0].growth_rate == 2.0 and items[0].signal == 100.0


def test_dedupe_key_and_similarity():
    assert dedupe_key("How Tardigrades Survive Space") == dedupe_key("tardigrades survive space!")
    assert similarity("Tardigrades survive the vacuum of space", "Tardigrades survive vacuum of space, study") >= 0.6
    assert similarity("Why bees dance", "Tardigrades survive space") == 0


def test_merge_groups_platforms_and_youtube_only_boosts(sources):
    groups = td_mod.merge(sources)
    titles = [g["title"] for g in groups]
    assert "Top 10 celebrity outfits" not in titles  # YouTube never creates topics
    tardi = next(g for g in groups if g["title"].startswith("Tardigrades"))
    assert tardi["platforms"] == {"wikipedia", "rss", "youtube"}
    assert tardi["score"] == 70 + 2 * td_mod.CROSS_PLATFORM_BONUS


# --------------------------------------------------------------------------- #
# Trend discovery
# --------------------------------------------------------------------------- #
def run_stage(db, kind, reg, **kw):
    run = engine.create_run(db, kind, **kw)
    db.commit()
    ex = engine.claim_next(db, "w")
    engine.execute(db, ex, reg)
    db.refresh(run)
    return run, ex


def test_trend_discovery_stores_dedupes_and_queues(db, sources, monkeypatch):
    reg = ready_registry(monkeypatch)
    run, ex = run_stage(db, "discovery", reg)
    assert ex.status == "succeeded", ex.error
    out = ex.output
    assert out["new_topics"] == 2 and out["by_source"] == {"wikipedia": 1, "rss": 2, "youtube": 2}
    assert "tiktok" in out["unavailable_sources"]
    top = db.get(TrendingTopic, out["selected_topic_ids"][0])
    assert top.title.startswith("Tardigrades") and top.research_status == "queued"

    engine.cancel_run(db, run.id, "test")
    db.commit()
    run2, ex2 = run_stage(db, "discovery", reg)
    assert ex2.output["new_topics"] == 0 and ex2.output["updated_topics"] == 2
    assert db.query(TrendingTopic).count() == 2
    assert db.get(TrendingTopic, top.id).times_seen == 2
    assert ex2.output["selected_topic_ids"] == [i for i in ex2.output["selected_topic_ids"] if i != top.id]


def test_trend_discovery_survives_one_failing_source(db, monkeypatch):
    def boom():
        raise TransientError("feed down")
    monkeypatch.setattr(td_mod, "_sources", lambda s: {"rss": boom, "wikipedia": lambda: [Candidate("Glass frogs", "wikipedia", signal=50)]})
    run, ex = run_stage(db, "discovery", ready_registry(monkeypatch))
    assert ex.status == "succeeded" and ex.output["failed_sources"] == {"rss": "feed down"}


def test_trend_discovery_retries_when_all_sources_fail(db, monkeypatch):
    def boom():
        raise TransientError("down")
    monkeypatch.setattr(td_mod, "_sources", lambda s: {"rss": boom, "wikipedia": boom})
    run, ex = run_stage(db, "discovery", ready_registry(monkeypatch))
    assert ex.status == "retrying"


def test_backlog_full_skips_research(db, sources, monkeypatch):
    t = TrendingTopic(title="x", dedupe_key="x", source_platform="rss")
    db.add(t)
    db.flush()
    for i in range(6):
        db.add(VideoIdea(topic_id=t.id, title=f"idea {i}", status="proposed"))
    db.commit()
    run, ex = run_stage(db, "discovery", ready_registry(monkeypatch))
    assert ex.output["selected_topic_ids"] == [] and ex.output["skipped_reason"] == "idea backlog full"


# --------------------------------------------------------------------------- #
# Research verification
# --------------------------------------------------------------------------- #
def test_supported_by_requires_terms_and_numbers():
    assert research_mod.supported_by("Tardigrades can survive in the vacuum of space for 10 days.", SOURCE_A)
    assert not research_mod.supported_by("Tardigrades survived in space for 30 days.", SOURCE_A)
    assert not research_mod.supported_by("Octopuses have three hearts.", SOURCE_A)


def test_full_discovery_pipeline_verifies_and_scores(db, sources, monkeypatch):
    fake = use_llm(monkeypatch, fake_llm())
    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, ready_registry(monkeypatch))
    db.refresh(run)
    assert run.status == "succeeded", [(e.stage, e.error) for e in run.executions]

    tid = run.context["outputs"]["trend_discovery"]["selected_topic_ids"][0]
    assert db.get(TrendingTopic, tid).title.startswith("Tardigrades")
    rec = db.query(ResearchRecord).filter(ResearchRecord.topic_id == tid).one()
    assert [f["claim"] for f in rec.verified_facts] == ["Tardigrades can survive in the vacuum of space for 10 days."]
    spec = {f["claim"] for f in rec.speculative_claims}
    assert "Tardigrades could live on Mars." in spec  # only one source says it
    assert "Tardigrades survived in space for 30 days." in spec  # number not in sources
    assert rec.status == "verified" and len(rec.sources) == 2
    assert any(f.startswith("uncertain") for f in rec.flags)

    idea = db.query(VideoIdea).filter(VideoIdea.research_record_id == rec.id).one()
    b = idea.score_breakdown
    assert b["audience_curiosity"] == 18 and b["competition"] == 10
    assert 0 <= b["trend_momentum"] <= 25
    assert idea.score_total == sum(b.values()) and idea.status == "proposed"
    assert fake.calls >= 2


def test_research_follows_wikipedia_references_for_second_site(db, monkeypatch):
    t = TrendingTopic(title="Tardigrades", dedupe_key="t", source_platform="wikipedia",
                      source_url="https://en.wikipedia.org/wiki/Tardigrade", raw={})
    db.add(t)
    db.commit()
    monkeypatch.setattr(research_mod.wikipedia, "search", lambda q, limit=1: ["Tardigrade"])
    monkeypatch.setattr(research_mod.wikipedia, "article_text", lambda x: (SOURCE_B, "https://en.wikipedia.org/wiki/Tardigrade"))
    monkeypatch.setattr(research_mod.wikipedia, "external_links",
                        lambda x: ["https://blog.random.net/a", "https://www.nasa.gov/tardigrades"])
    monkeypatch.setattr(research_mod, "http_get", lambda url, **k: SimpleNamespace(text=SOURCE_A))
    ctx = SimpleNamespace(log=lambda *a: None)
    srcs = research_mod.gather_sources(t, ctx)
    assert [research_mod.domain(s["url"]) for s in srcs] == ["en.wikipedia.org", "nasa.gov"]


def test_research_skips_topics_without_two_sources(db, sources, monkeypatch):
    monkeypatch.setattr(research_mod.wikipedia, "search", lambda q, limit=1: [])
    use_llm(monkeypatch, fake_llm())
    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, ready_registry(monkeypatch))
    db.refresh(run)
    out = run.context["outputs"]["research"]
    assert out["research_record_ids"] == [] and out["skipped"]
    assert run.status == "succeeded"  # nothing to score is not an error

    # The failed topics wait a week, so the next run moves on to other topics.
    failed = {s["topic_id"] for s in out["skipped"]}
    assert all(db.get(TrendingTopic, t).raw.get("research_failed_at") for t in failed)
    run2 = engine.create_run(db, "discovery")
    db.commit()
    drain(db, ready_registry(monkeypatch))
    db.refresh(run2)
    assert not failed & set(run2.context["outputs"]["trend_discovery"]["selected_topic_ids"])


def test_strategist_archives_weak_and_saturated(db, monkeypatch):
    assert strat_mod.momentum(100, 2, 3) == 25 and strat_mod.momentum(0, None, 1) == 0
    assert strat_mod.competition("Tardigrades survive space", ["Tardigrades survive space travel"]) == (6, False)
    assert strat_mod.competition("Tardigrades survive space", ["Tardigrades survive space"] * 3)[1] is True

    t = TrendingTopic(title="Dull thing", dedupe_key="dull", source_platform="rss", trend_score=10)
    db.add(t)
    db.flush()
    rec = ResearchRecord(topic_id=t.id, summary="s", verified_facts=[{"claim": "c"}])
    db.add(rec)
    db.commit()
    weak = {**STRAT_REPLY, "audience_curiosity": 99, "engagement": 2, "originality": 2, "visual_potential": 2}
    use_llm(monkeypatch, fake_llm({STRAT_KEYS: weak}))
    run = engine.create_run(db, "discovery", context={"outputs": {"research": {"research_record_ids": [rec.id]}}})
    db.commit()
    for e in run.executions[:2]:
        e.status = "succeeded"
    run.executions[2].status = "pending"
    db.commit()
    drain(db, ready_registry(monkeypatch))
    idea = db.query(VideoIdea).one()
    assert idea.score_breakdown["audience_curiosity"] == 20  # clamped
    assert idea.status == "archived"


# --------------------------------------------------------------------------- #
# Scriptwriter
# --------------------------------------------------------------------------- #
FACTS = "- Tardigrades can survive in the vacuum of space for 10 days.\n- The experiment flew in 2007."


def test_script_rules():
    assert script_mod.word_limits(8) == (14, 25)
    assert script_mod.word_limits(30) == (51, 80)
    assert script_mod.check(GOOD_SCRIPT, FACTS, 8) == []
    assert any("too long" in p for p in script_mod.check(LONG_SCRIPT, FACTS, 8))
    bad = {**GOOD_SCRIPT, "hook": "Did you know this animal survived open space?", "body": "It lasted 12 days up there."}
    probs = script_mod.check(bad, FACTS, 8)
    assert any("did you know" in p for p in probs) and any("12" in p for p in probs)


def make_idea(db, verified=True):
    t = TrendingTopic(title="Tardigrades", dedupe_key="tardi", source_platform="rss")
    db.add(t)
    db.flush()
    rec = ResearchRecord(topic_id=t.id, summary="s", verified_facts=[
        {"claim": "Tardigrades can survive in the vacuum of space for 10 days."},
        {"claim": "The experiment flew in 2007."}] if verified else [])
    db.add(rec)
    db.flush()
    idea = VideoIdea(topic_id=t.id, research_record_id=rec.id, title="The animal that survived space", status="approved")
    db.add(idea)
    db.commit()
    return idea


def test_production_writes_script_then_waits_for_model(db, monkeypatch):
    use_llm(monkeypatch, fake_llm())
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, ready_registry(monkeypatch))
    db.refresh(run)
    assert run.executions[0].status == "succeeded", run.executions[0].error
    # the Animation Director needs the model, which is not running in tests
    assert run.executions[1].status == "not_connected" and run.status == "blocked"
    script = db.query(Script).one()
    assert script.word_count == 23 and script.est_duration_s == 9.2
    assert len(script.scene_breakdown) == 3 and script.scene_breakdown[-1]["end_s"] == pytest.approx(9.2, abs=0.05)
    video = db.get(Video, run.video_id)
    assert video.status == "draft" and video.script_id == script.id


def test_claude_script_failure_falls_back_to_local_model(db, monkeypatch):
    class BrokenClaude:
        model = "claude-test"

        def __init__(self, *_):
            pass

        def json(self, *a, **k):
            raise script_mod.PermanentError("Claude API error 401: invalid x-api-key")

    use_llm(monkeypatch, fake_llm())
    monkeypatch.setattr(script_mod, "claude_for_agent", lambda *a, **k: (True, ""))
    monkeypatch.setattr(script_mod, "ClaudeClient", BrokenClaude)
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, ready_registry(monkeypatch))
    db.refresh(run)
    assert run.executions[0].status == "succeeded", run.executions[0].error
    assert db.query(Script).count() == 1


def test_claude_for_agent_respects_key_and_budget(db):
    from app import llm, settings_service
    from app.config import Settings
    values = settings_service.get_all(db)
    s = Settings(claude_agents="scriptwriter", anthropic_api_key="")
    assert llm.claude_for_agent("scriptwriter", db, values, s) == (False, "no ANTHROPIC_API_KEY")
    s = Settings(claude_agents="scriptwriter", anthropic_api_key="test")
    assert llm.claude_for_agent("scriptwriter", db, values, s)[1] == "daily API budget reached"  # caps default to $0
    assert llm.claude_for_agent("research", db, values, s) == (False, "not configured for Claude")
    values = {**values, "max_daily_budget_usd": 1.0, "max_monthly_budget_usd": 5.0}
    assert llm.claude_for_agent("scriptwriter", db, values, s) == (True, "")


def test_script_retry_with_feedback_then_success(db, monkeypatch):
    replies = lambda n, prompt: {"candidates": [LONG_SCRIPT]} if n == 1 else (  # noqa: E731
        {"candidates": [GOOD_SCRIPT]} if "broke these rules" in prompt else {"candidates": [LONG_SCRIPT]})
    fake = use_llm(monkeypatch, fake_llm({SCRIPT_KEYS: replies}))
    idea = make_idea(db)
    engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, ready_registry(monkeypatch))
    assert db.query(Script).count() == 1 and fake.calls == 2


def test_short_script_is_expanded_before_failing(db, monkeypatch):
    short = {**GOOD_SCRIPT, "body": "Short."}
    replies = lambda n, prompt: {"candidates": [GOOD_SCRIPT]} if "spoken words; it must have" in prompt else {"candidates": [short]}  # noqa: E731
    fake = use_llm(monkeypatch, fake_llm({SCRIPT_KEYS: replies}))
    idea = make_idea(db)
    engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, ready_registry(monkeypatch))
    assert db.query(Script).count() == 1 and fake.calls == 2


def test_script_too_long_flags_longer_format(db, monkeypatch):
    use_llm(monkeypatch, fake_llm({SCRIPT_KEYS: {"candidates": [LONG_SCRIPT]}}))
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, ready_registry(monkeypatch))
    db.refresh(run)
    assert run.status == "failed" and "longer format" in run.error
    db.expire_all()
    assert db.get(VideoIdea, idea.id).needs_longer_format is True


def test_script_requires_verified_research(db, monkeypatch):
    use_llm(monkeypatch, fake_llm())
    idea = make_idea(db, verified=False)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, ready_registry(monkeypatch))
    db.refresh(run)
    assert run.status == "failed" and "verified facts" in run.error


# --------------------------------------------------------------------------- #
# LLM client
# --------------------------------------------------------------------------- #
SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}


class Recorder(llm_mod.LLMClient):
    provider = "rec"

    def __init__(self, replies):
        super().__init__(None)
        self.replies, self.calls = list(replies), 0

    @property
    def model(self):
        return "rec-1"

    def _call(self, system, prompt, schema):
        self.calls += 1
        return self.replies.pop(0), 10, 5


def test_llm_cache_avoids_repeat_calls(db):
    c = Recorder(['{"n": 1}'])
    assert c.json(db, "s", "p", SCHEMA).data == {"n": 1}
    db.commit()
    again = c.json(db, "s", "p", SCHEMA)
    assert again.cached and c.calls == 1


def test_llm_retries_invalid_json_then_fails_transiently(db):
    c = Recorder(['{"n": "one"}', '{"n": 2}'])
    assert c.json(db, "s", "p", SCHEMA).data == {"n": 2} and c.calls == 2
    with pytest.raises(TransientError):
        Recorder(["not json", '{"x": 1}']).json(db, "s", "q", SCHEMA)


def test_daily_llm_cap_blocks_stage(db, monkeypatch):
    settings_service.update(db, {"max_llm_calls_per_day": 1}, "test")
    db.add(LlmCache(key="k" * 64, provider="ollama", model="m", response={}))
    db.commit()

    class CapAgent(script_mod.ScriptwriterAgent):
        requires = ()

        def run(self, ctx):
            Recorder(['{"n": 1}']).json(ctx.db, "s", "fresh", SCHEMA)

    reg = dict(ready_registry(monkeypatch), trend_discovery=CapAgent())
    run, ex = run_stage(db, "discovery", reg)
    assert ex.status == "budget_exceeded" and "cap" in ex.error and run.status == "blocked"


def test_ollama_request_shape_and_missing_model(monkeypatch):
    from app.config import Settings
    sent = {}

    def fake_post(url, json=None, timeout=None):
        sent.update(url=url, body=json)
        return httpx.Response(200, json={"message": {"content": '{"n": 3}'}, "prompt_eval_count": 7, "eval_count": 2})

    monkeypatch.setattr(llm_mod.httpx, "post", fake_post)
    c = llm_mod.OllamaClient(Settings(ollama_base_url="http://h:11434", ollama_model="m:7b"))
    assert c._call("sys", "hi", SCHEMA) == ('{"n": 3}', 7, 2)
    assert sent["url"] == "http://h:11434/api/chat" and sent["body"]["format"] == SCHEMA
    assert sent["body"]["stream"] is False and sent["body"]["model"] == "m:7b"

    monkeypatch.setattr(llm_mod.httpx, "post", lambda *a, **k: httpx.Response(404, text="model not found"))
    with pytest.raises(llm_mod.PermanentError, match="ollama pull"):
        c._call("sys", "hi", SCHEMA)


def test_claude_strict_schema_and_cost():
    s = llm_mod._strict({"type": "object", "properties": {"a": {"type": "object", "properties": {"b": {"type": "string"}}}}})
    assert s["additionalProperties"] is False and s["required"] == ["a"]
    assert s["properties"]["a"]["additionalProperties"] is False
    from app.config import Settings
    c = llm_mod.ClaudeClient(Settings(claude_model="claude-haiku-5-5"))
    assert float(c.cost(1_000_000, 1_000_000)) == 0.6


def test_validate_subset():
    llm_mod.validate({"a": [1, 2]}, {"type": "object", "properties": {"a": {"type": "array", "items": {"type": "integer"}}}})
    with pytest.raises(ValueError):
        llm_mod.validate({"a": [1, "x"]}, {"type": "object", "properties": {"a": {"type": "array", "items": {"type": "integer"}}}})
    with pytest.raises(ValueError):
        llm_mod.validate({"n": True}, SCHEMA)
