"""Language-model client used by every agent that needs reasoning or writing.

Default provider is Ollama (free, runs locally). Claude is an optional, paid
upgrade selected with LLM_PROVIDER=claude. Both return JSON that matches a
schema, and every response is cached in `llm_cache` keyed by a hash of the
provider, model, prompts and schema, so identical work is never redone.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import LlmCache
from app.orchestrator.base import BudgetExceeded, PermanentError, TransientError

log = logging.getLogger(__name__)

# USD per million tokens (input, output), Anthropic first-party prices, Nov 2026.
CLAUDE_PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
}


@dataclass
class LLMResult:
    data: dict[str, Any]
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal("0")
    cached: bool = False


def validate(data: Any, schema: dict[str, Any], path: str = "$") -> None:
    """Small JSON-schema subset check (type, required, properties, items, enum).

    Local models occasionally return JSON that parses but does not match the
    schema; this catches that so the call can be retried.
    """
    t = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}
    if t and not isinstance(data, types[t]) or (t in ("integer", "number") and isinstance(data, bool)):
        raise ValueError(f"{path}: expected {t}")
    if "enum" in schema and data not in schema["enum"]:
        raise ValueError(f"{path}: {data!r} not in {schema['enum']}")
    if t == "object":
        for key in schema.get("required", []):
            if key not in data:
                raise ValueError(f"{path}: missing '{key}'")
        for key, sub in schema.get("properties", {}).items():
            if key in data:
                validate(data[key], sub, f"{path}.{key}")
    if t == "array" and "items" in schema:
        for i, item in enumerate(data):
            validate(item, schema["items"], f"{path}[{i}]")


class LLMClient:
    provider = "base"

    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def model(self) -> str:
        raise NotImplementedError

    def _call(self, system: str, prompt: str, schema: dict) -> tuple[str, int, int]:
        """Return (raw_text, input_tokens, output_tokens)."""
        raise NotImplementedError

    def cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        return Decimal("0")

    def json(self, db: Session, system: str, prompt: str, schema: dict, *, use_cache: bool = True) -> LLMResult:
        key = hashlib.sha256(json.dumps([self.provider, self.model, system, prompt, schema], sort_keys=True).encode()).hexdigest()
        if use_cache and (hit := db.get(LlmCache, key)) is not None:
            return LLMResult(hit.response, self.provider, self.model, hit.input_tokens, hit.output_tokens, cached=True)

        self._check_daily_cap(db)
        last_err = ""
        tin = tout = 0
        for attempt in range(2):  # one retry for malformed output
            extra = "" if attempt == 0 else f"\n\nYour previous answer was invalid ({last_err}). Reply with JSON that matches the schema exactly."
            raw, i, o = self._call(system, prompt + extra, schema)
            tin, tout = tin + i, tout + o
            try:
                data = json.loads(raw)
                validate(data, schema)
                break
            except (ValueError, json.JSONDecodeError) as e:
                last_err = str(e)[:200]
                log.warning("LLM returned invalid JSON (%s), attempt %d", last_err, attempt + 1)
        else:
            raise TransientError(f"{self.provider} returned output that does not match the schema: {last_err}")

        db.merge(LlmCache(key=key, provider=self.provider, model=self.model, response=data,
                          input_tokens=tin, output_tokens=tout))
        return LLMResult(data, self.provider, self.model, tin, tout, self.cost(tin, tout))


    def _check_daily_cap(self, db: Session) -> None:
        from datetime import UTC, datetime

        from sqlalchemy import func, select

        from app import settings_service

        cap = settings_service.get(db, "max_llm_calls_per_day")
        start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        used = db.scalar(select(func.count()).select_from(LlmCache).where(LlmCache.created_at >= start)) or 0
        if used >= cap:
            raise BudgetExceeded(f"Daily model-call cap reached ({used}/{cap}). Raise it in Settings or wait until tomorrow.")


class OllamaClient(LLMClient):
    provider = "ollama"

    @property
    def model(self) -> str:
        return self.settings.ollama_model

    def _call(self, system: str, prompt: str, schema: dict) -> tuple[str, int, int]:
        url = self.settings.ollama_base_url.rstrip("/") + "/api/chat"
        body = {
            "model": self.model,
            "stream": False,
            "format": schema,  # Ollama constrains generation to this JSON schema
            "options": {"temperature": 0.4, "num_ctx": 8192},
            "keep_alive": "2m",  # unload the model soon after use so it doesn't hold RAM all day
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        try:
            r = httpx.post(url, json=body, timeout=600)
        except httpx.HTTPError as e:
            raise TransientError(f"Ollama not reachable at {self.settings.ollama_base_url}: {e}") from e
        if r.status_code == 404:
            raise PermanentError(f"Ollama model '{self.model}' is not installed. Run: ollama pull {self.model}")
        if r.status_code >= 400:
            raise TransientError(f"Ollama error {r.status_code}: {r.text[:200]}")
        d = r.json()
        return d.get("message", {}).get("content", ""), d.get("prompt_eval_count", 0), d.get("eval_count", 0)


class ClaudeClient(LLMClient):
    provider = "claude"

    @property
    def model(self) -> str:
        return self.settings.claude_model

    def cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        pin, pout = CLAUDE_PRICES.get(self.model, CLAUDE_PRICES["claude-opus-5-5"])
        return (pin * input_tokens + pout * output_tokens) / Decimal(1_000_000)

    def _call(self, system: str, prompt: str, schema: dict) -> tuple[str, int, int]:
        import anthropic  # imported lazily: only needed when Claude is enabled

        client = anthropic.Anthropic(api_key=self.settings.anthropic_api_key)
        strict_schema = _strict(schema)
        try:
            resp = client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"format": {"type": "json_schema", "schema": strict_schema}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # re-run on a fallback model if a safety classifier declines
            )
        except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError) as e:
            raise TransientError(f"Claude API temporarily unavailable: {e}") from e
        except anthropic.APIStatusError as e:
            raise PermanentError(f"Claude API error {e.status_code}: {e.message}") from e
        if resp.stop_reason == "refusal":
            raise PermanentError("Claude declined this request")
        text = next((b.text for b in resp.content if b.type == "text"), "")
        return text, resp.usage.input_tokens, resp.usage.output_tokens


class ClaudeCliClient(LLMClient):
    """Claude through the Claude Code CLI (`claude -p`), signed in with the owner's
    Claude plan. No API key and no per-token bill; usage counts against the plan."""

    provider = "claude_cli"

    @property
    def model(self) -> str:
        return self.settings.claude_cli_model

    def _call(self, system: str, prompt: str, schema: dict) -> tuple[str, int, int]:
        import shutil
        import subprocess

        exe = shutil.which(self.settings.claude_cli_path)
        if not exe:
            raise PermanentError(f"Claude Code CLI '{self.settings.claude_cli_path}' not found. Install it and run `claude` once to sign in.")
        full = (f"{prompt}\n\nReply with ONLY one JSON object (no markdown fences, no commentary) "
                f"that matches this JSON schema:\n{json.dumps(schema)}")
        cmd = [exe, "-p", "--output-format", "json", "--model", self.model,
               "--append-system-prompt", system, "--disallowedTools", "Bash,Edit,Write,WebFetch,WebSearch"]
        try:
            r = subprocess.run(cmd, input=full, capture_output=True, text=True, timeout=self.settings.claude_cli_timeout_seconds)
        except subprocess.TimeoutExpired as e:
            raise TransientError("Claude Code CLI timed out") from e
        if r.returncode != 0:
            raise TransientError(f"Claude Code CLI failed ({r.returncode}): {(r.stderr or r.stdout)[:300]}")
        try:
            env = json.loads(r.stdout)
        except json.JSONDecodeError as e:
            raise TransientError(f"Claude Code CLI gave unreadable output: {r.stdout[:200]}") from e
        if env.get("is_error"):
            raise TransientError(f"Claude Code CLI error: {str(env.get('result'))[:300]}")
        u = env.get("usage") or {}
        return _extract_json(str(env.get("result", ""))), u.get("input_tokens", 0), u.get("output_tokens", 0)


def _extract_json(text: str) -> str:
    """Pull the JSON object out of a reply that may be wrapped in fences or prose."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    a, b = t.find("{"), t.rfind("}")
    return t[a:b + 1] if a != -1 and b > a else t


def _strict(schema: Any) -> Any:
    """Claude structured outputs need additionalProperties: false on every object."""
    if isinstance(schema, dict):
        out = {k: _strict(v) for k, v in schema.items()}
        if out.get("type") == "object":
            out.setdefault("additionalProperties", False)
            out.setdefault("required", list(out.get("properties", {})))
        return out
    if isinstance(schema, list):
        return [_strict(x) for x in schema]
    return schema


def get_client(settings: Settings | None = None) -> LLMClient:
    s = settings or get_settings()
    if s.llm_provider == "claude_cli":
        return ClaudeCliClient(s)
    return ClaudeClient(s) if s.llm_provider == "claude" else OllamaClient(s)


def claude_for_agent(agent_key: str, db: Session, values: dict, settings: Settings | None = None) -> tuple[bool, str]:
    """Whether a CLAUDE_AGENTS agent may use Claude for this run, and why not if it may not.
    The budget caps in Settings are checked here because the engine's own check only
    covers stages whose default provider is paid."""
    s = settings or get_settings()
    if agent_key not in {a.strip() for a in s.claude_agents.split(",") if a.strip()}:
        return False, "not configured for Claude"
    if not s.anthropic_api_key:
        return False, "no ANTHROPIC_API_KEY"
    from app.orchestrator.engine import spend_this_month, spend_today  # lazy: engine imports agents
    if spend_today(db) >= Decimal(str(values["max_daily_budget_usd"])):
        return False, "daily API budget reached"
    if spend_this_month(db) >= Decimal(str(values["max_monthly_budget_usd"])):
        return False, "monthly API budget reached"
    return True, ""


def client_for_agent(agent_key: str, db: Session, values: dict, settings: Settings | None = None) -> LLMClient:
    s = settings or get_settings()
    ok, _ = claude_for_agent(agent_key, db, values, s)
    return ClaudeClient(s) if ok else get_client(s)


# --------------------------------------------------------------------------- #
# Health probe for the integrations page (cached for 30 s)
# --------------------------------------------------------------------------- #
_probe_cache: dict[str, tuple[float, dict]] = {}


def probe_ollama(settings: Settings) -> dict:
    now = time.monotonic()
    cached = _probe_cache.get(settings.ollama_base_url)
    if cached and now - cached[0] < 30:
        return cached[1]
    try:
        r = httpx.get(settings.ollama_base_url.rstrip("/") + "/api/tags", timeout=2)
        names = {m.get("name", "") for m in r.json().get("models", [])}
        want = settings.ollama_model
        has = want in names or f"{want}:latest" in names
        result = {"reachable": True, "model_installed": has}
    except Exception:  # noqa: BLE001 - any failure means "not reachable"
        result = {"reachable": False, "model_installed": False}
    _probe_cache[settings.ollama_base_url] = (now, result)
    return result
