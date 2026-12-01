"""Contracts shared by every agent and the orchestration engine.

An agent is a plain Python class with a `run(ctx)` method. Agents never call
each other directly: they read their input from the pipeline context (outputs
of earlier stages + rows in the database) and return a StageResult. The engine
persists the result and decides what runs next. This keeps every hand-off
visible, logged and retryable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.models import AgentExecution, PipelineRun


class AgentError(Exception):
    """Base class for errors raised by agents."""


class TransientError(AgentError):
    """Temporary failure (timeout, rate limit, 5xx). The engine retries with backoff."""


class PermanentError(AgentError):
    """Failure that retrying will not fix (bad input, policy violation). No retry."""


class BudgetExceeded(AgentError):
    """A spend or usage cap was reached. Blocks the run until a cap is raised or the day rolls over."""


class WaitForExternal(AgentError):
    """Work is being done outside the worker (e.g. the Blender renderer). Check again later; this is not a failed attempt."""

    def __init__(self, message: str, retry_in: int = 1800):
        super().__init__(message)
        self.retry_in = retry_in


class NotImplementedYet(AgentError):
    """The agent's logic is not built in this release. Blocks the run honestly."""


@dataclass
class StageContext:
    db: "Session"
    run: "PipelineRun"
    execution: "AgentExecution"
    settings: dict[str, Any]
    log: Callable[[str, str], None]

    @property
    def upstream(self) -> dict[str, Any]:
        """Outputs of earlier stages in this run, keyed by stage name."""
        return dict(self.run.context.get("outputs", {}))


@dataclass
class StageResult:
    output: dict[str, Any] = field(default_factory=dict)
    cost_usd: Decimal = Decimal("0")
    # Send the run back to an earlier stage (e.g. QC rejects a render).
    rework_stage: str | None = None
    rework_reason: str | None = None


class BaseAgent:
    key: str = ""
    name: str = ""
    description: str = ""
    phase: int = 1
    is_agent: bool = True          # False for non-agent stages such as the publisher
    implemented: bool = False      # flip to True when the real logic lands
    requires: tuple[str, ...] = () # integration keys that must be "ready"
    uses_llm: bool = False         # calls the configured language model
    uses_paid_api: bool = False    # always calls a paid API (subject to the budget cap)

    def is_paid(self, llm_provider: str) -> bool:
        """True when this stage spends money with the current configuration."""
        return self.uses_paid_api or (self.uses_llm and llm_provider == "claude")

    def run(self, ctx: StageContext) -> StageResult:
        raise NotImplementedYet(f"{self.name} is planned for Phase {self.phase} and is not built yet.")
