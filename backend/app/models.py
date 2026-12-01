"""Relational schema.

Traceability chain for every video:
    trending_topics -> research_records (+ research_sources)
    -> video_ideas -> scripts -> storyboards -> animation_scenes
    -> voiceovers -> videos -> publishing_records -> video_analytics

Every agent run is recorded in agent_executions (+ execution_logs), grouped by
pipeline_runs, so the production history of any video can be replayed.

Status columns are plain strings (validated in code) rather than DB enums so
that adding a status in a later phase does not need an enum migration.
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _now_col() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# --------------------------------------------------------------------------- #
# Accounts
# --------------------------------------------------------------------------- #
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20), default="owner")
    created_at: Mapped[datetime] = _now_col()


class Channel(Base):
    __tablename__ = "channels"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    platform: Mapped[str] = mapped_column(String(30), default="youtube")
    external_channel_id: Mapped[str | None] = mapped_column(String(100))
    niche: Mapped[str | None] = mapped_column(String(200))
    # OAuth tokens are stored encrypted (Phase 4). Never returned by the API.
    oauth_token_encrypted: Mapped[str | None] = mapped_column(Text)
    oauth_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Multi-channel: pause a channel, cap its uploads per day, give it its own publish slots.
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    daily_upload_cap: Mapped[int | None] = mapped_column(Integer)  # None = as many as it has slots
    publish_times: Mapped[list | None] = mapped_column(JSONB)  # None = the global publishing_times setting
    created_at: Mapped[datetime] = _now_col()


# --------------------------------------------------------------------------- #
# Agents & orchestration
# --------------------------------------------------------------------------- #
class Agent(Base):
    __tablename__ = "agents"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    phase: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _now_col()


class PipelineRun(Base):
    """One run of a workflow (discovery, production or analytics)."""

    __tablename__ = "pipeline_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    # queued | running | blocked | awaiting_approval | succeeded | failed | cancelled
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    trigger: Mapped[str] = mapped_column(String(20), default="manual")  # manual | schedule
    current_stage: Mapped[str | None] = mapped_column(String(50))
    video_idea_id: Mapped[int | None] = mapped_column(ForeignKey("video_ideas.id", ondelete="SET NULL"))
    video_id: Mapped[int | None] = mapped_column(ForeignKey("videos.id", ondelete="SET NULL"))
    context: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now_col()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    executions: Mapped[list["AgentExecution"]] = relationship(
        back_populates="run", order_by="AgentExecution.sequence", cascade="all, delete-orphan"
    )


class AgentExecution(Base):
    """One stage of a pipeline run, executed by one agent (with retries)."""

    __tablename__ = "agent_executions"
    id: Mapped[int] = mapped_column(primary_key=True)
    pipeline_run_id: Mapped[int] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="CASCADE"))
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"))
    stage: Mapped[str] = mapped_column(String(50))
    sequence: Mapped[int] = mapped_column(Integer)
    # waiting | pending | running | retrying | succeeded | failed | not_implemented
    # | not_connected | skipped | cancelled
    status: Mapped[str] = mapped_column(String(30), default="waiting")
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(100))
    input: Mapped[dict] = mapped_column(JSONB, default=dict)
    output: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _now_col()

    run: Mapped[PipelineRun] = relationship(back_populates="executions")
    agent: Mapped[Agent | None] = relationship()
    logs: Mapped[list["ExecutionLog"]] = relationship(
        back_populates="execution", order_by="ExecutionLog.id", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_exec_claim", "status", "next_attempt_at"),)


class ExecutionLog(Base):
    __tablename__ = "execution_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    execution_id: Mapped[int] = mapped_column(ForeignKey("agent_executions.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(10), default="info")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now_col()

    execution: Mapped[AgentExecution] = relationship(back_populates="logs")


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    worker_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    current_execution_id: Mapped[int | None] = mapped_column(Integer)
    info: Mapped[dict] = mapped_column(JSONB, default=dict)


# --------------------------------------------------------------------------- #
# Research
# --------------------------------------------------------------------------- #
class TrendingTopic(Base):
    __tablename__ = "trending_topics"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    # Normalised form used to avoid recommending the same subject repeatedly.
    dedupe_key: Mapped[str] = mapped_column(String(300), unique=True)
    source_platform: Mapped[str] = mapped_column(String(50))
    source_url: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(80))
    trend_score: Mapped[float | None] = mapped_column(Float)
    growth_rate: Mapped[float | None] = mapped_column(Float)
    platforms_seen: Mapped[list] = mapped_column(JSONB, default=list)
    raw: Mapped[dict] = mapped_column(JSONB, default=dict)
    # none | queued | researching | researched | failed
    research_status: Mapped[str] = mapped_column(String(20), default="none")
    decision: Mapped[str] = mapped_column(String(20), default="pending")  # pending | approved | rejected
    times_seen: Mapped[int] = mapped_column(Integer, default=1)
    discovered_at: Mapped[datetime] = _now_col()
    last_seen_at: Mapped[datetime] = _now_col()


class ResearchRecord(Base):
    """Internal research file for a topic. Required for every factual video."""

    __tablename__ = "research_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("trending_topics.id", ondelete="CASCADE"), index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    best_angle: Mapped[str | None] = mapped_column(Text)
    verified_facts: Mapped[list] = mapped_column(JSONB, default=list)  # [{claim, source_ids}]
    speculative_claims: Mapped[list] = mapped_column(JSONB, default=list)
    flags: Mapped[list] = mapped_column(JSONB, default=list)  # controversial / uncertain
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | verified | rejected
    created_at: Mapped[datetime] = _now_col()

    sources: Mapped[list["ResearchSource"]] = relationship(back_populates="record", cascade="all, delete-orphan")


class ResearchSource(Base):
    __tablename__ = "research_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    research_record_id: Mapped[int] = mapped_column(ForeignKey("research_records.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(String(200))
    reliability: Mapped[str] = mapped_column(String(20), default="unknown")  # high | medium | low | unknown
    excerpt: Mapped[str | None] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = _now_col()

    record: Mapped[ResearchRecord] = relationship(back_populates="sources")


class VideoIdea(Base):
    __tablename__ = "video_ideas"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("trending_topics.id", ondelete="CASCADE"), index=True)
    research_record_id: Mapped[int | None] = mapped_column(ForeignKey("research_records.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300))
    angle: Mapped[str | None] = mapped_column(Text)
    score_total: Mapped[float | None] = mapped_column(Float)
    # {trend_momentum: 0-25, audience_curiosity: 0-20, engagement: 0-15,
    #  originality: 0-15, visual_potential: 0-15, competition: 0-10}
    score_breakdown: Mapped[dict] = mapped_column(JSONB, default=dict)
    rationale: Mapped[str | None] = mapped_column(Text)
    oversaturated: Mapped[bool] = mapped_column(Boolean, default=False)
    needs_longer_format: Mapped[bool] = mapped_column(Boolean, default=False)
    # proposed | approved | rejected | in_production | produced
    status: Mapped[str] = mapped_column(String(20), default="proposed", index=True)
    created_at: Mapped[datetime] = _now_col()

    topic: Mapped[TrendingTopic] = relationship()


# --------------------------------------------------------------------------- #
# Production
# --------------------------------------------------------------------------- #
class Script(Base):
    __tablename__ = "scripts"
    id: Mapped[int] = mapped_column(primary_key=True)
    video_idea_id: Mapped[int] = mapped_column(ForeignKey("video_ideas.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    hook: Mapped[str] = mapped_column(Text)
    alt_hook: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    payoff: Mapped[str] = mapped_column(Text)
    voiceover_text: Mapped[str] = mapped_column(Text)
    scene_breakdown: Mapped[list] = mapped_column(JSONB, default=list)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    est_duration_s: Mapped[float] = mapped_column(Float, default=0)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    edited_by_human: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _now_col()


class Storyboard(Base):
    __tablename__ = "storyboards"
    id: Mapped[int] = mapped_column(primary_key=True)
    script_id: Mapped[int] = mapped_column(ForeignKey("scripts.id", ondelete="CASCADE"), index=True)
    animation_style: Mapped[str] = mapped_column(String(40))  # motion_graphics_2d | educational_3d | cinematic
    visual_identity: Mapped[dict] = mapped_column(JSONB, default=dict)  # palette, fonts, characters
    created_at: Mapped[datetime] = _now_col()

    scenes: Mapped[list["AnimationScene"]] = relationship(
        back_populates="storyboard", order_by="AnimationScene.order", cascade="all, delete-orphan"
    )


class AnimationScene(Base):
    __tablename__ = "animation_scenes"
    id: Mapped[int] = mapped_column(primary_key=True)
    storyboard_id: Mapped[int] = mapped_column(ForeignKey("storyboards.id", ondelete="CASCADE"), index=True)
    order: Mapped[int] = mapped_column(Integer)
    start_s: Mapped[float] = mapped_column(Float)
    end_s: Mapped[float] = mapped_column(Float)
    narration_segment: Mapped[str] = mapped_column(Text, default="")
    visual_description: Mapped[str] = mapped_column(Text, default="")
    # camera, transitions, character movement, lighting, colours
    direction: Mapped[dict] = mapped_column(JSONB, default=dict)
    render_status: Mapped[str] = mapped_column(String(20), default="pending")
    asset_path: Mapped[str | None] = mapped_column(Text)

    storyboard: Mapped[Storyboard] = relationship(back_populates="scenes")


class Voiceover(Base):
    __tablename__ = "voiceovers"
    id: Mapped[int] = mapped_column(primary_key=True)
    script_id: Mapped[int] = mapped_column(ForeignKey("scripts.id", ondelete="CASCADE"), index=True)
    voice_personality: Mapped[str] = mapped_column(String(60))
    voice_model: Mapped[str] = mapped_column(String(120))
    speed: Mapped[float] = mapped_column(Float, default=1.0)
    file_path: Mapped[str | None] = mapped_column(Text)
    duration_s: Mapped[float | None] = mapped_column(Float)
    word_timings: Mapped[list] = mapped_column(JSONB, default=list)  # for subtitle sync
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = _now_col()


class Video(Base):
    """A generated (rendered) video and its metadata."""

    __tablename__ = "videos"
    id: Mapped[int] = mapped_column(primary_key=True)
    video_idea_id: Mapped[int] = mapped_column(ForeignKey("video_ideas.id", ondelete="CASCADE"), index=True)
    script_id: Mapped[int | None] = mapped_column(ForeignKey("scripts.id", ondelete="SET NULL"))
    storyboard_id: Mapped[int | None] = mapped_column(ForeignKey("storyboards.id", ondelete="SET NULL"))
    voiceover_id: Mapped[int | None] = mapped_column(ForeignKey("voiceovers.id", ondelete="SET NULL"))
    # draft | rendering | rendered | qc_passed | qc_failed | awaiting_approval | approved
    # | rejected | scheduled | published | failed
    status: Mapped[str] = mapped_column(String(30), default="draft", index=True)
    file_path: Mapped[str | None] = mapped_column(Text)
    duration_s: Mapped[float | None] = mapped_column(Float)
    width: Mapped[int] = mapped_column(Integer, default=1080)
    height: Mapped[int] = mapped_column(Integer, default=1920)
    animation_style: Mapped[str | None] = mapped_column(String(40))
    voice_personality: Mapped[str | None] = mapped_column(String(60))
    qc_score: Mapped[float | None] = mapped_column(Float)
    qc_report: Mapped[dict] = mapped_column(JSONB, default=dict)
    titles: Mapped[list] = mapped_column(JSONB, default=list)
    chosen_title: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    hashtags: Mapped[list] = mapped_column(JSONB, default=list)
    keywords: Mapped[list] = mapped_column(JSONB, default=list)
    thumbnail_path: Mapped[str | None] = mapped_column(Text)
    assets: Mapped[list] = mapped_column(JSONB, default=list)  # every asset used, with its licence record
    synthetic_disclosure: Mapped[bool] = mapped_column(Boolean, default=False)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)  # why it was approved or rejected (automatic decisions)
    # Channel this video is published to; chosen when it is published if left empty. One video, one channel.
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = _now_col()

    idea: Mapped[VideoIdea] = relationship()


class PublishingRecord(Base):
    __tablename__ = "publishing_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="SET NULL"))
    platform: Mapped[str] = mapped_column(String(30), default="youtube")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | uploading | uploaded | failed
    external_id: Mapped[str | None] = mapped_column(String(100))
    url: Mapped[str | None] = mapped_column(Text)
    visibility: Mapped[str] = mapped_column(String(20), default="private")
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now_col()


class SocialPromotion(Base):
    __tablename__ = "social_promotions"
    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(30))
    community: Mapped[str | None] = mapped_column(String(200))
    caption: Mapped[str] = mapped_column(Text)
    suggested_post_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # draft | approved | posted (posting is done by the human or an official API)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    referral_url: Mapped[str | None] = mapped_column(Text)
    referral_clicks: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)          # community rules summary, posting advice
    asset_path: Mapped[str | None] = mapped_column(Text)     # cut-down file for this platform, if any
    created_at: Mapped[datetime] = _now_col()


class VideoAnalytics(Base):
    __tablename__ = "video_analytics"
    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    publishing_record_id: Mapped[int | None] = mapped_column(ForeignKey("publishing_records.id", ondelete="SET NULL"))
    snapshot: Mapped[str] = mapped_column(String(10))  # 24h | 48h | 7d | daily
    day: Mapped[date | None] = mapped_column(Date)  # the calendar day a "daily" row covers; last day for milestones
    captured_at: Mapped[datetime] = _now_col()
    views: Mapped[int] = mapped_column(Integer, default=0)
    engaged_views: Mapped[int | None] = mapped_column(Integer)
    avg_view_duration_s: Mapped[float | None] = mapped_column(Float)
    avg_pct_viewed: Mapped[float | None] = mapped_column(Float)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    subscribers_gained: Mapped[int] = mapped_column(Integer, default=0)
    ctr: Mapped[float | None] = mapped_column(Float)
    traffic_sources: Mapped[dict] = mapped_column(JSONB, default=dict)
    retention_curve: Mapped[list] = mapped_column(JSONB, default=list)

    __table_args__ = (UniqueConstraint("video_id", "snapshot", "day", name="uq_analytics_video_snapshot_day"),)


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    hypothesis: Mapped[str] = mapped_column(Text)
    variable: Mapped[str] = mapped_column(String(60))  # hook_style | animation_style | voice | topic_category
    variants: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="planned")  # planned | running | concluded
    min_sample_size: Mapped[int] = mapped_column(Integer, default=10)
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    conclusion: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now_col()


# --------------------------------------------------------------------------- #
# System
# --------------------------------------------------------------------------- #
class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by: Mapped[str | None] = mapped_column(String(120))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(120))  # "user:<email>" | "agent:<key>" | "system"
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str | None] = mapped_column(String(60))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _now_col()


class ApiUsage(Base):
    """Quota units spent per service per day (e.g. YouTube's 10,000/day)."""

    __tablename__ = "api_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    service: Mapped[str] = mapped_column(String(40), index=True)
    operation: Mapped[str] = mapped_column(String(60))
    units: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _now_col()


class LlmCache(Base):
    """Cached language-model responses, so identical prompts are never paid for or computed twice."""

    __tablename__ = "llm_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 of provider+model+prompt+schema
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    response: Mapped[dict] = mapped_column(JSONB)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _now_col()
