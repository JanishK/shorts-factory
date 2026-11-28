"""The 12 agents plus the publishing stage.

"llm" in `requires` means "whichever language model provider is configured"
(LLM_PROVIDER: ollama by default = free/local, or claude = paid).

In Phase 1 none of them is implemented: each one raises NotImplementedYet,
which the engine records as `not_implemented` and shows in the dashboard.
Each later phase replaces a class body with real logic and sets
`implemented = True`.
"""
from app.orchestrator.base import BaseAgent


class TrendDiscoveryAgent(BaseAgent):
    key, name, phase = "trend_discovery", "Trend Discovery", 2
    description = "Scans permitted sources (YouTube, Reddit, RSS, Wikipedia pageviews) for rising subjects and stores de-duplicated topics."
    requires = ()  # RSS + Wikipedia need no credentials; other sources are used when configured


class ResearchAgent(BaseAgent):
    key, name, phase = "research", "Research & Fact-Checking", 2
    description = "Gathers multiple sources per topic, cross-checks claims, separates verified facts from speculation and flags uncertainty."
    requires, uses_llm = ("llm",), True


class StrategistAgent(BaseAgent):
    key, name, phase = "strategist", "Viral Content Strategist", 2
    description = "Scores topics 0-100 (momentum, curiosity, engagement, originality, visual potential, saturation) and explains each ranking."
    requires, uses_llm = ("llm",), True


class ScriptwriterAgent(BaseAgent):
    key, name, phase = "scriptwriter", "Scriptwriter", 2
    description = "Writes hook / fact / payoff scripts (10-25 words for 5-10s), an alternative hook, voiceover text and a scene breakdown."
    requires, uses_llm = ("llm",), True


class AnimationDirectorAgent(BaseAgent):
    key, name, phase = "animation_director", "Animation Director", 3
    description = "Turns the script into timed scenes with visuals, motion, camera, transitions, lighting and palette in the channel's visual identity."
    requires, uses_llm = ("llm",), True


class VoiceoverAgent(BaseAgent):
    key, name, phase = "voiceover", "Voiceover", 3
    description = "Generates narration locally with Piper, with per-personality voices, speed control and word timings."
    requires = ("piper",)


class VideoProductionAgent(BaseAgent):
    key, name, phase = "video_production", "Video Production", 3
    description = "Renders scenes (Remotion/SVG/Canvas), adds animated captions, licensed music and SFX, and encodes 1080x1920 H.264 MP4."
    requires = ("remotion", "ffmpeg")


class QualityControlAgent(BaseAgent):
    key, name, phase = "quality_control", "Quality Control", 3
    description = "Checks accuracy, grammar, audio, resolution, sync, captions, duration and licensing; scores 0-100 and rejects below the threshold."
    requires = ("ffmpeg",)


class SeoAgent(BaseAgent):
    key, name, phase = "seo", "SEO & Metadata", 4
    description = "Writes three accurate titles, a description, hashtags, keywords and a cover frame, with no clickbait or keyword stuffing."
    requires, uses_llm = ("llm",), True


class MarketingAgent(BaseAgent):
    key, name, phase = "marketing", "Organic Marketing", 5
    description = "Drafts platform-specific captions, finds relevant communities and proposes a posting schedule. Never posts or engages automatically."
    requires, uses_llm = ("llm",), True


class Publisher(BaseAgent):
    key, name, phase = "publishing", "YouTube Publisher", 4
    description = "Uploads approved videos through the official YouTube Data API with OAuth, respecting quota."
    is_agent = False
    requires = ("youtube_oauth",)


class AnalyticsAgent(BaseAgent):
    key, name, phase = "analytics", "Analytics", 6
    description = "Pulls private YouTube Analytics at 24h, 48h and 7d and identifies what holds or loses viewers."
    requires = ("youtube_analytics",)


class ImprovementAgent(BaseAgent):
    key, name, phase = "improvement", "Continuous Improvement", 6
    description = "Runs controlled experiments on topics, hooks, styles and voices and updates recommendations only on sufficient evidence."
    requires, uses_llm = ("llm",), True


_ALL: tuple[type[BaseAgent], ...] = (
    TrendDiscoveryAgent, ResearchAgent, StrategistAgent, ScriptwriterAgent, AnimationDirectorAgent,
    VoiceoverAgent, VideoProductionAgent, QualityControlAgent, SeoAgent, MarketingAgent,
    Publisher, AnalyticsAgent, ImprovementAgent,
)

REGISTRY: dict[str, BaseAgent] = {cls.key: cls() for cls in _ALL}
AGENTS: list[BaseAgent] = [a for a in REGISTRY.values() if a.is_agent]
assert len(AGENTS) == 12
