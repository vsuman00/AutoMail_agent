"""LLM gateway (ADR-018): one structured-output interface, swappable providers,
hard daily budget breaker, Pydantic validation with one repair retry.

Safety ordering (checked first, before any network I/O):
  llm_mode='off'  ⇒ LlmDisabledError — no provider call is ever constructed.
  paid call in llm_mode='free' ⇒ LlmDisabledError — free tier only.
  spent-today ≥ llm_daily_budget_usd ⇒ BudgetExceeded on paid calls
  (DECISIONS O6). Free-tier calls count tokens but $0, so they never trip it.

Callers (drafting, QA, classification) catch `LlmGatewayError` and fall back to
the deterministic path (ARCH §9.4). Failed outputs are NOT persisted — `agent_run`
only ever holds schema-validated provenance.
"""

import hashlib
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC
from decimal import Decimal
from typing import Any, Generic, Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.core.config import Settings
from app.db.models import AgentRun

T = TypeVar("T", bound=BaseModel)

# USD per 1M tokens (input, output) — estimates only, sufficient for the breaker.
_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "claude-3-haiku-20240307": (0.25, 1.25),
}
# Conservative overestimate for unpriced paid models — the breaker must never
# undercount spend.
_FALLBACK_PAID_PRICING = (1.00, 3.00)


class LlmGatewayError(RuntimeError):
    """Base — callers fall back to the deterministic path on any subclass."""


class LlmDisabledError(LlmGatewayError):
    pass


class ProviderNotConfigured(LlmGatewayError):
    pass


class BudgetExceeded(LlmGatewayError):
    pass


class LlmOutputError(LlmGatewayError):
    """Schema validation failed even after the single repair retry."""


@dataclass(frozen=True)
class ModelConfig:
    model: str
    paid: bool = True


@dataclass(frozen=True)
class ProviderResponse:
    model_id: str
    raw: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: Decimal = Decimal("0")


@dataclass(frozen=True)
class RunMetadata:
    agent: str
    entity_id: uuid.UUID
    prompt_version: str
    output_schema_version: str = "1"


@dataclass(frozen=True)
class AgentOutput(Generic[T]):  # noqa: UP046 — mypy-strict compatible generic form
    output: T
    run: AgentRun


class Provider(Protocol):
    name: str

    async def complete(self, prompt: str, *, model: str) -> ProviderResponse: ...


class OffProvider:
    """`llm_mode='off'` — raises unconditionally; no network I/O exists behind it."""

    name = "off"

    async def complete(self, prompt: str, *, model: str) -> ProviderResponse:
        raise LlmDisabledError("llm_mode='off' — deterministic path only")


def _pricing(model: str) -> tuple[float, float]:
    for key, price in _PRICING_USD_PER_1M.items():
        if key in model:
            return price
    return _FALLBACK_PAID_PRICING


def _cost(model: str, tokens_in: int, tokens_out: int, *, paid: bool) -> Decimal:
    if not paid:
        return Decimal("0")  # free tier / local — tokens are tracked, spend is $0
    pin, pout = _pricing(model)
    return Decimal(pin * tokens_in / 1_000_000 + pout * tokens_out / 1_000_000).quantize(
        Decimal("0.000001")
    )


class HttpLlmProvider:
    """OpenAI-compatible chat-completions transport (Google AI Studio exposes an
    OpenAI-compatible endpoint; Ollama has one natively)."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str = "",
        paid: bool,
        headers: dict[str, str] | None = None,
        client: httpx.AsyncClient | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._paid = paid
        self._headers = headers or {}
        self._client = client
        self._timeout = timeout

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", **self._headers}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def complete(self, prompt: str, *, model: str) -> ProviderResponse:
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
        }
        if self._client is not None:
            client = self._client
            resp = await client.post(
                f"{self.base_url}/chat/completions", headers=self._auth_headers(), json=body
            )
        else:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions", headers=self._auth_headers(), json=body
                )
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        raw = data["choices"][0]["message"]["content"] or ""
        usage = data.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or 0)
        return ProviderResponse(
            model_id=model,
            raw=raw,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=_cost(model, tokens_in, tokens_out, paid=self._paid),
        )


def gemini_provider(
    settings: Settings, *, client: httpx.AsyncClient | None = None
) -> HttpLlmProvider:
    if not settings.gemini_api_key:
        raise ProviderNotConfigured("AUTOMAIL_GEMINI_API_KEY not set")
    return HttpLlmProvider(
        name="gemini",
        base_url=settings.gemini_url,
        api_key=settings.gemini_api_key,
        paid=False,  # Google AI Studio free tier
        client=client,
    )


def ollama_provider(
    settings: Settings, *, client: httpx.AsyncClient | None = None
) -> HttpLlmProvider:
    return HttpLlmProvider(
        name="ollama", base_url=settings.ollama_url + "/v1", paid=False, client=client
    )


def openai_provider(
    settings: Settings,
    *,
    client: httpx.AsyncClient | None = None,
    base_url: str = "https://api.openai.com/v1",
) -> HttpLlmProvider:
    if not settings.openai_api_key:
        raise ProviderNotConfigured("AUTOMAIL_OPENAI_API_KEY not set")
    return HttpLlmProvider(
        name="openai",
        base_url=base_url,
        api_key=settings.openai_api_key,
        paid=True,
        headers={"OpenAI-Beta": "assistants=v2"},
        client=client,
    )


def anthropic_provider(
    settings: Settings,
    *,
    client: httpx.AsyncClient | None = None,
    base_url: str = "https://api.anthropic.com/v1",
) -> HttpLlmProvider:
    if not settings.anthropic_api_key:
        raise ProviderNotConfigured("AUTOMAIL_ANTHROPIC_API_KEY not set")
    return HttpLlmProvider(
        name="anthropic",
        base_url=base_url,
        api_key=settings.anthropic_api_key,
        paid=True,
        headers={"anthropic-version": "2023-06-01"},
        client=client,
    )


def provider_for(settings: Settings) -> Provider:
    if settings.llm_mode == "off":
        return OffProvider()
    by_name = {
        "gemini": gemini_provider,
        "ollama": ollama_provider,
        "openai": openai_provider,
        "anthropic": anthropic_provider,
    }
    return by_name[settings.llm_provider](settings)


_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json(raw: str) -> str:
    """Models wrap JSON in code fences or surrounding prose — strip to the payload."""
    match = _CODE_FENCE_RE.search(raw)
    if match:
        return match.group(1).strip()
    start = raw.find("{")
    if start < 0:
        return raw.strip()
    depth = 0
    for i in range(start, len(raw)):
        if raw[i] == "{":
            depth += 1
        elif raw[i] == "}":
            depth -= 1
            if depth == 0:
                return raw[start : i + 1]
    return raw[start:]


async def spent_today_usd(session: AsyncSession, clock: Clock) -> Decimal:
    day_start = clock.now().astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    total = await session.scalar(
        select(func.coalesce(func.sum(AgentRun.cost_usd), 0)).where(
            AgentRun.created_at >= day_start
        )
    )
    return Decimal(str(total if total is not None else 0))


def build_prompt(
    schema_json: dict[str, Any], body: str, *, repair_errors: str | None = None
) -> str:
    parts = [
        "You are a component of an email-outreach platform. Respond with ONLY a "
        "single valid JSON object matching this JSON schema (no prose, no markdown, "
        "no code fences):",
        json.dumps(schema_json),
        "Task:",
        body,
    ]
    if repair_errors:
        parts.extend(
            [
                "Your previous response failed validation with these errors:",
                repair_errors,
                "Fix them and output ONLY the corrected JSON object.",
            ]
        )
    return "\n\n".join(parts)


@dataclass
class Gateway:
    """The single LLM entry point (ARCH §9.2 contract)."""

    provider: Provider
    settings: Settings
    clock: Clock
    max_repairs: int = field(default=1)

    def _check_gate(self, *, paid: bool) -> None:
        if self.settings.llm_mode == "off":
            raise LlmDisabledError("llm_mode='off' — deterministic path only")
        if paid and self.settings.llm_mode == "free":
            raise LlmDisabledError("llm_mode='free' refuses paid providers")

    async def generate_structured(
        self,
        session: AsyncSession,
        schema: type[T],
        prompt: str,
        *,
        model_config: ModelConfig,
        metadata: RunMetadata,
    ) -> AgentOutput[T]:
        self._check_gate(paid=model_config.paid)
        if model_config.paid:
            spent = await spent_today_usd(session, self.clock)
            budget = Decimal(str(self.settings.llm_daily_budget_usd))
            if spent >= budget:
                raise BudgetExceeded(f"daily LLM spend ${spent} >= budget ${budget}")

        schema_json = schema.model_json_schema()
        input_hash = hashlib.sha256(
            json.dumps({"schema": schema_json, "prompt": prompt}, sort_keys=True).encode()
        ).hexdigest()

        validated: tuple[T, ProviderResponse] | None = None
        prompt_with_errors: str | None = None
        for _attempt in range(self.max_repairs + 1):
            response = await self.provider.complete(
                build_prompt(schema_json, prompt, repair_errors=prompt_with_errors),
                model=model_config.model,
            )
            try:
                payload = json.loads(extract_json(response.raw))
                validated = (schema.model_validate(payload), response)
                break
            except (json.JSONDecodeError, ValidationError) as exc:
                prompt_with_errors = f"previous output failed schema validation: {exc}"
        if validated is None:
            raise LlmOutputError(
                f"{self.provider.name}:{model_config.model} output failed schema "
                f"validation after {self.max_repairs} repair attempt(s)"
            )
        output, response = validated

        run = AgentRun(
            request_id=f"llm:{uuid.uuid4()}",
            agent=metadata.agent,
            entity_id=metadata.entity_id,
            input_snapshot_hash=input_hash,
            output=output.model_dump(mode="json"),
            output_schema_version=metadata.output_schema_version,
            model_id=response.model_id,
            prompt_version=metadata.prompt_version,
            confidence=getattr(output, "confidence", None),
            warnings=getattr(output, "warnings", []) or [],
            evidence_refs=getattr(output, "evidence_refs", []) or [],
            tokens_in=response.tokens_in,
            tokens_out=response.tokens_out,
            cost_usd=response.cost_usd,
        )
        session.add(run)
        await session.flush()
        return AgentOutput(output=output, run=run)
