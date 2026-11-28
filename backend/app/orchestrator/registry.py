"""The 12 agents plus the publishing stage.

"llm" in `requires` means "whichever language model provider is configured"
(LLM_PROVIDER: ollama by default = free/local, or claude = paid).

Implemented agents live in app/agents/. The rest raise NotImplementedYet,
which the engine records as `not_implemented` and shows in the dashboard.
Each later phase replaces a class body with real logic and sets
`implemented = True`.
"""
from app.agents.animation_director import AnimationDirectorAgent
from app.agents.quality_control import QualityControlAgent
from app.agents.research import ResearchAgent
from app.agents.scriptwriter import ScriptwriterAgent
from app.agents.strategist import StrategistAgent
from app.agents.trend_discovery import TrendDiscoveryAgent
from app.agents.video_production import VideoProductionAgent
from app.agents.voiceover import VoiceoverAgent
from app.orchestrator.base import BaseAgent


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
