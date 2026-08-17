"""Daily budget breaker — DECISIONS O6 / ADR-018. Spent-today is persisted
provenance (`agent_run`), so this is an integration test against the test DB.

Gate 4 criterion: the breaker flips after the threshold and refuses further paid
calls, while free-tier calls (cost $0) never trip it.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import select

from app.agents.gateway import (
    BudgetExceeded,
    Gateway,
    HttpLlmProvider,
    ModelConfig,
    RunMetadata,
)
from app.core.clock import FrozenClock
from app.core.config import Settings
from app.db.models import AgentRun
from tests.integration.conftest import requires_db

pytestmark = [requires_db, pytest.mark.integration]

NOW = FrozenClock(datetime(2026, 8, 18, 14, 0, tzinfo=UTC))


class TinySchema(BaseModel):
    answer: str
    confidence: float = 0.9


def _meta() -> RunMetadata:
    return RunMetadata(agent="test", entity_id=uuid.uuid4(), prompt_version="v1")


def _seed_run(amount: Decimal, *, created_at: datetime) -> AgentRun:
    return AgentRun(
        request_id=f"seed:{uuid.uuid4()}",
        agent="test",
        entity_id=uuid.uuid4(),
        input_snapshot_hash="0" * 64,
        output={"answer": "x"},
        output_schema_version="1",
        model_id="gpt-4o-mini",
        prompt_version="v1",
        tokens_in=10,
        tokens_out=5,
        cost_usd=amount,
        created_at=created_at,
    )


def _ok_reply() -> dict[str, object]:
    return {
        "choices": [{"message": {"content": '{"answer":"ok","confidence":0.9}'}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }


def _paid_gateway(client: httpx.AsyncClient, settings: Settings) -> Gateway:
    provider = HttpLlmProvider(
        name="openai",
        base_url="https://api.openai.com/v1",
        api_key="k",
        paid=True,
        client=client,
    )
    return Gateway(provider=provider, settings=settings, clock=NOW)


def _mock_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_reply()))
    )


async def test_budget_breaker_refuses_after_threshold(db) -> None:
    settings = Settings(env="dev", llm_mode="paid", llm_daily_budget_usd=0.05)
    gateway = _paid_gateway(_mock_client(), settings)

    # Seed spend past the $0.05 budget earlier today.
    earlier_today = NOW.now().astimezone(UTC).replace(hour=9)
    db.add(_seed_run(Decimal("0.09"), created_at=earlier_today))
    await db.commit()

    with pytest.raises(BudgetExceeded):
        await gateway.generate_structured(
            db,
            TinySchema,
            "hello",
            model_config=ModelConfig(model="gpt-4o-mini", paid=True),
            metadata=_meta(),
        )


async def test_budget_below_threshold_allows_paid_call(db) -> None:
    settings = Settings(env="dev", llm_mode="paid", llm_daily_budget_usd=2.0)
    gateway = _paid_gateway(_mock_client(), settings)
    # Seed a small spend earlier today — well under budget.
    earlier_today = NOW.now().astimezone(UTC).replace(hour=9)
    db.add(_seed_run(Decimal("0.001"), created_at=earlier_today))
    await db.commit()

    result = await gateway.generate_structured(
        db,
        TinySchema,
        "hello",
        model_config=ModelConfig(model="gpt-4o-mini", paid=True),
        metadata=_meta(),
    )
    assert result.output.answer == "ok"


async def test_free_tier_counts_tokens_but_not_dollars(db) -> None:
    settings = Settings(env="dev", llm_mode="free", llm_provider="ollama")
    provider = HttpLlmProvider(
        name="ollama",
        base_url="http://localhost:11434/v1",
        paid=False,
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_reply()))
        ),
    )
    gateway = Gateway(provider=provider, settings=settings, clock=NOW)

    result = await gateway.generate_structured(
        db,
        TinySchema,
        "hello",
        model_config=ModelConfig(model="llama3", paid=False),
        metadata=_meta(),
    )
    await db.commit()
    assert result.run.tokens_in == 10
    assert result.run.cost_usd == Decimal("0")


async def test_spent_ignores_yesterday(db) -> None:
    settings = Settings(env="dev", llm_mode="paid", llm_daily_budget_usd=0.05)
    gateway = _paid_gateway(
        httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_reply()))
        ),
        settings,
    )
    # Large spend, but yesterday — must not count against today's budget.
    yesterday = (NOW.now().astimezone(UTC) - timedelta(days=1)).replace(hour=9)
    db.add(_seed_run(Decimal("5.00"), created_at=yesterday))
    await db.commit()

    result = await gateway.generate_structured(
        db,
        TinySchema,
        "hello",
        model_config=ModelConfig(model="gpt-4o-mini", paid=True),
        metadata=_meta(),
    )
    assert result.output.answer == "ok"
    await db.commit()
    total = (await db.execute(select(AgentRun))).scalars().all()
    assert len(total) == 2  # yesterday's seed + today's call
