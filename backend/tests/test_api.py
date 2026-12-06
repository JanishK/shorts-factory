from app.models import Script, TrendingTopic, Video, VideoIdea


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["database"] == "ok"


def test_agents_report_offline_with_reason(client):
    agents = client.get("/api/agents").json()
    real = [a for a in agents if a["is_agent"]]
    assert len(real) == 12
    assert all(a["state"] == "offline" for a in real)
    assert not any("Not built yet" in a["state_reason"] for a in real)  # all 12 are built by Phase 6
    by_key = {a["key"]: a for a in real}
    assert by_key["trend_discovery"]["state_reason"] == "No worker running"
    assert "Ollama" in by_key["scriptwriter"]["state_reason"]
    assert by_key["analytics"]["state_reason"].startswith("Needs:")
    assert all(a["success_rate"] is None for a in real)  # no fake stats


def test_settings_roundtrip_and_validation(client):
    r = client.get("/api/settings").json()
    assert r["values"]["auto_publish"] is False
    assert r["values"]["min_quality_score"] == 80
    assert client.patch("/api/settings", json={"daily_video_target": 5}).json()["values"]["daily_video_target"] == 5
    assert client.patch("/api/settings", json={"daily_video_target": 500}).status_code == 422
    assert client.patch("/api/settings", json={"animation_style": "anime"}).status_code == 422
    assert client.patch("/api/settings", json={"publishing_times": ["25:00"]}).status_code == 422
    assert client.patch("/api/settings", json={"nope": 1}).status_code == 422
    logs = client.get("/api/audit-logs").json()
    assert logs[0]["action"] == "settings.updated"


def test_integrations_never_claim_ready_when_unbuilt(client):
    items = {i["key"]: i for i in client.get("/api/integrations").json()}
    assert items["postgres"]["status"] == "ready"
    assert items["claude"]["status"] == "not_configured"
    assert items["ollama"]["status"] == "unreachable"
    assert items["renderer"]["status"] == "ready"
    assert items["whisper"]["status"] == "not_built"
    assert items["piper"]["status"] in ("model_missing", "missing_binary")  # no voice files in tests
    assert items["claude"]["cost_tier"] == "paid"
    assert items["youtube_data"]["cost_tier"] == "free_tier"
    assert "ANTHROPIC_API_KEY" in items["claude"]["missing_env_vars"]
    assert all("value" not in i for i in items.values())


def test_create_and_inspect_run(client):
    r = client.post("/api/pipeline-runs", json={"kind": "discovery"})
    assert r.status_code == 201
    run = r.json()
    assert [s["stage"] for s in run["stages"]] == ["trend_discovery", "research", "strategist"]
    detail = client.get(f"/api/pipeline-runs/{run['id']}").json()
    assert detail["stages"][0]["status"] == "pending"
    assert client.post(f"/api/pipeline-runs/{run['id']}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/pipeline-runs/{run['id']}/cancel").status_code == 409


def test_production_requires_approved_idea(client, db):
    assert client.post("/api/pipeline-runs", json={"kind": "production"}).status_code == 422
    t = TrendingTopic(title="T", dedupe_key="t", source_platform="rss")
    db.add(t)
    db.flush()
    idea = VideoIdea(topic_id=t.id, title="Idea", status="proposed")
    db.add(idea)
    db.commit()
    assert client.post("/api/pipeline-runs", json={"kind": "production", "video_idea_id": idea.id}).status_code == 422
    assert client.post(f"/api/ideas/{idea.id}/decision", json={"decision": "approved"}).status_code == 200
    r = client.post("/api/pipeline-runs", json={"kind": "production", "video_idea_id": idea.id})
    assert r.status_code == 201
    db.refresh(idea)
    assert idea.status == "in_production"


def test_topic_decision(client, db):
    t = TrendingTopic(title="T", dedupe_key="t", source_platform="rss")
    db.add(t)
    db.commit()
    assert client.post(f"/api/topics/{t.id}/decision", json={"decision": "rejected"}).json()["decision"] == "rejected"
    assert client.post(f"/api/topics/{t.id}/decision", json={"decision": "maybe"}).status_code == 422
    assert client.get("/api/topics?decision=rejected").json()[0]["id"] == t.id


def test_script_edit_creates_new_version(client, db):
    t = TrendingTopic(title="T", dedupe_key="t", source_platform="rss")
    db.add(t)
    db.flush()
    i = VideoIdea(topic_id=t.id, title="Idea")
    db.add(i)
    db.flush()
    s = Script(video_idea_id=i.id, hook="h", body="b", payoff="p", voiceover_text="h b p")
    db.add(s)
    db.commit()
    r = client.put(f"/api/scripts/{s.id}", json={"hook": "Octopuses have three hearts.",
                                                 "body": "Two pump blood to the gills, one to the body.",
                                                 "payoff": "And the body one stops when they swim."})
    new = r.json()
    assert new["version"] == 2 and new["edited_by_human"] and new["is_current"]
    assert new["word_count"] == 22 and new["est_duration_s"] == 8.8
    db.refresh(s)
    assert s.is_current is False


def test_video_approval_flow(client, db):
    t = TrendingTopic(title="T", dedupe_key="t", source_platform="rss")
    db.add(t)
    db.flush()
    i = VideoIdea(topic_id=t.id, title="Idea", status="produced")
    db.add(i)
    db.flush()
    v = Video(video_idea_id=i.id, status="draft")
    db.add(v)
    db.commit()
    assert client.post(f"/api/videos/{v.id}/decision", json={"decision": "approved"}).status_code == 409
    v.status = "awaiting_approval"
    db.commit()
    assert client.post(f"/api/videos/{v.id}/decision", json={"decision": "approved"}).json()["status"] == "approved"
    detail = client.get(f"/api/videos/{v.id}").json()
    assert detail["topic"]["title"] == "T" and detail["research"] is None


def test_dashboard_and_analytics_do_not_invent_numbers(client):
    d = client.get("/api/dashboard").json()
    assert d["total_views"] is None and d["subscribers_gained"] is None
    assert d["analytics_connected"] is False
    a = client.get("/api/analytics").json()
    assert a["has_data"] is False and a["timeseries"] == []


def test_calendar_marketing_experiments_budget(client):
    assert client.get("/api/calendar").json() == {"items": [], "tasks": []}
    assert client.get("/api/marketing").json()["promotions"] == []
    assert client.get("/api/experiments").json()["experiments"] == []
    b = client.get("/api/budget").json()
    assert b["spent_today_usd"] == 0 and b["daily_cap_usd"] == 0.0
    assert b["llm_provider"] == "ollama"


def test_tier1_default_uses_free_local_llm(client):
    agents = {a["key"]: a for a in client.get("/api/agents").json()}
    assert agents["scriptwriter"]["requires"] == ["ollama"]
    assert not any(a["uses_paid_api"] for a in agents.values())
    items = {i["key"]: i for i in client.get("/api/integrations").json()}
    assert items["ollama"]["cost_tier"] == "free" and items["ollama"]["active_llm_provider"] is True
    assert items["claude"]["active_llm_provider"] is False and items["claude"]["optional"] is True


def test_claude_provider_is_paid(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "llm_provider", "claude")
    agents = {a["key"]: a for a in client.get("/api/agents").json()}
    assert agents["scriptwriter"]["requires"] == ["claude"] and agents["scriptwriter"]["uses_paid_api"]


def test_agent_activity_buckets(client):
    r = client.get("/api/agents/scriptwriter/activity")
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"agent", "done", "working", "queued", "review"}
    assert client.get("/api/agents/nope/activity").status_code == 404
