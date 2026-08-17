"""LLM gateway unit tests (ADR-018): kill switch, provider gating, schema repair.

Covers plan Phase 4 §2.2: off mode never touches the network; free mode refuses
paid providers; one repair retry on schema failure; invalid output after the retry
raises so callers fall back to deterministic drafting.
"""

import json
import uuid
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import BaseModel

from app.agents.gateway import (
    Gateway,
    HttpLlmProvider,
    LlmDisabledError,
    LlmOutputError,
    ModelConfig,
    ProviderNotConfigured,
    RunMetadata,
    extract_json,
    provider_for,
)
from app.core.clock import FrozenClock
from app.core.config import Settings

CLOCK = FrozenClock(datetime(2026, 8, 18, 9, 0, tzinfo=UTC))


class TinySchema(BaseModel):
    answer: str
    confidence: float = 0.9


def _meta() -> RunMetadata:
    return RunMetadata(agent="test", entity_id=uuid.uuid4(), prompt_version="test-v1")


class _CountingTransport(httpx.MockTransport):
    def __init__(self) -> None:
        self.calls = 0

        def _handler(request: httpx.Request) -> httpx.Response:
            self.calls += 1
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": '{"answer": "x"}'}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                },
            )

        super().__init__(_handler)


async def test_off_provider_raises_without_network() -> None:
    transport = _CountingTransport()
    settings = Settings(env="dev", llm_mode="off")
    provider = HttpLlmProvider(
        name="gemini",
        base_url="https://example.invalid/v1",
        api_key="k",
        paid=False,
        client=httpx.AsyncClient(transport=transport),
    )
    gateway = Gateway(provider=provider, settings=settings, clock=CLOCK)
    session = None  # never reached — the gate check happens first
    with pytest.raises(LlmDisabledError):
        await gateway.generate_structured(
            session,  # type: ignore[arg-type]
            TinySchema,
            "hello",
            model_config=ModelConfig(model="gemini-2.0-flash", paid=False),
            metadata=_meta(),
        )
    assert transport.calls == 0  # no network I/O behind the kill switch


def test_provider_for_off_returns_off_provider() -> None:
    settings = Settings(env="dev", llm_mode="off")
    assert provider_for(settings).name == "off"


def test_gemini_requires_key() -> None:
    settings = Settings(env="dev", llm_mode="free")
    with pytest.raises(ProviderNotConfigured):
        provider_for(settings)  # default llm_provider=gemini, no key


async def test_free_mode_refuses_paid_providers() -> None:
    settings = Settings(env="dev", llm_mode="free", ollama_url="http://localhost:1")
    provider = provider_for(Settings(env="dev", llm_mode="free", llm_provider="ollama"))
    gateway = Gateway(provider=provider, settings=settings, clock=CLOCK)
    with pytest.raises(LlmDisabledError):
        await gateway.generate_structured(
            None,  # type: ignore[arg-type]
            TinySchema,
            "hello",
            model_config=ModelConfig(model="gpt-4o-mini", paid=True),
            metadata=_meta(),
        )


class _FakeSession:
    def add(self, obj: object) -> None: ...

    async def flush(self) -> None: ...


class _NeverPersistedSession:
    def add(self, obj: object) -> None:
        raise AssertionError("nothing must be persisted after a failed validation")

    async def flush(self) -> None:
        raise AssertionError("nothing must be persisted after a failed validation")


def _scripted_transport(
    responses: list[dict[str, object]],
) -> tuple[httpx.MockTransport, list[int]]:
    calls: list[int] = []
    iterator = iter(responses)

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(len(calls))
        payload = next(iterator)
        return httpx.Response(200, json=payload)

    return httpx.MockTransport(_handler), calls


def _reply(content: str) -> dict[str, object]:
    return {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 2},
    }


async def test_repair_retry_succeeds_on_second_attempt() -> None:
    good = json.dumps({"answer": "fixed", "confidence": 0.7})
    transport, calls = _scripted_transport([_reply("{not json"), _reply(f"```json\n{good}\n```")])
    provider = HttpLlmProvider(
        name="test",
        base_url="https://example.invalid/v1",
        paid=False,
        client=httpx.AsyncClient(transport=transport),
    )
    settings = Settings(env="dev", llm_mode="free")
    gateway = Gateway(provider=provider, settings=settings, clock=CLOCK)

    result = await gateway.generate_structured(
        _FakeSession(),  # type: ignore[arg-type]
        TinySchema,
        "hello",
        model_config=ModelConfig(model="any", paid=False),
        metadata=_meta(),
    )
    assert result.output.answer == "fixed"
    assert len(calls) == 2
    assert result.run.tokens_in == 3 and result.run.tokens_out == 2


async def test_invalid_output_after_retry_raises() -> None:
    transport, calls = _scripted_transport([_reply("nope"), _reply("still nope")])
    provider = HttpLlmProvider(
        name="test",
        base_url="https://example.invalid/v1",
        paid=False,
        client=httpx.AsyncClient(transport=transport),
    )
    settings = Settings(env="dev", llm_mode="free")
    gateway = Gateway(provider=provider, settings=settings, clock=CLOCK)
    with pytest.raises(LlmOutputError):
        await gateway.generate_structured(
            _NeverPersistedSession(),  # type: ignore[arg-type]
            TinySchema,
            "hello",
            model_config=ModelConfig(model="any", paid=False),
            metadata=_meta(),
        )
    assert len(calls) == 2  # exactly one repair retry, no more


def test_extract_json_strips_fences_and_prose() -> None:
    assert extract_json('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert extract_json('Sure! Here you go: {"a": 1} thanks') == '{"a": 1}'
    assert extract_json('{"a": {"b": 2}}') == '{"a": {"b": 2}}'


@pytest.mark.parametrize(
    ("mode", "provider_name", "key_field"),
    [("free", "gemini", "gemini_api_key"), ("paid", "openai", "openai_api_key")],
)
def test_provider_selection(mode: str, provider_name: str, key_field: str) -> None:
    settings = Settings(env="dev", llm_mode=mode, llm_provider=provider_name, **{key_field: "k"})
    provider = provider_for(settings)
    assert provider.name == provider_name
