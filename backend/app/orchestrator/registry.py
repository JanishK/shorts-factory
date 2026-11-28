"""The 12 agents plus the publishing stage.

"llm" in `requires` means "whichever language model provider is configured"
(LLM_PROVIDER: ollama by default = free/local, or claude = paid).

Implemented agents live in app/agents/. The rest raise NotImplementedYet,
which the engine records as `not_implemented` and shows in the dashboard.
Each later phase replaces a class body with real logic and sets
`implemented = True`.
"""
from app.agents.analytics import AnalyticsAgent
from app.agents.animation_director import AnimationDirectorAgent
from app.agents.improvement import ImprovementAgent
from app.agents.marketing import MarketingAgent
from app.agents.publisher import Publisher
from app.agents.quality_control import QualityControlAgent
from app.agents.research import ResearchAgent
from app.agents.scriptwriter import ScriptwriterAgent
from app.agents.seo import SeoAgent
from app.agents.strategist import StrategistAgent
from app.agents.trend_discovery import TrendDiscoveryAgent
from app.agents.video_production import VideoProductionAgent
from app.agents.voiceover import VoiceoverAgent
from app.orchestrator.base import BaseAgent

_ALL: tuple[type, ...] = (
    TrendDiscoveryAgent, ResearchAgent, StrategistAgent, ScriptwriterAgent, AnimationDirectorAgent,
    VoiceoverAgent, VideoProductionAgent, QualityControlAgent, SeoAgent, MarketingAgent,
    Publisher, AnalyticsAgent, ImprovementAgent,
)

REGISTRY: dict[str, BaseAgent] = {cls.key: cls() for cls in _ALL}
AGENTS: list[BaseAgent] = [a for a in REGISTRY.values() if a.is_agent]
assert len(AGENTS) == 12
