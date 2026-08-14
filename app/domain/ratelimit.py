"""DB-enforced daily rate limits (ADR-013; DECISIONS D15).

Buckets are keyed per UTC day (`…:day:YYYY-MM-DD`), so a fresh bucket appears each
day — no background refiller needed. Consumption happens *inside* the send-gate
transaction via an atomic conditional decrement; exhaustion fails the whole gate.
"""

import uuid
from collections.abc import Mapping
from datetime import date, datetime

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import RateLimitBucket

DOMAIN_DAILY_CAPACITY = 2  # never hammer one employer's domain in a day
ABSOLUTE_CEILING = 50  # D15 hard ceiling regardless of overrides


def identity_daily_capacity(
    *, first_send_at: datetime | None, override: int | None, now: datetime
) -> int:
    """Warm-up ramp (D15): week 1 → 5/day, week 2 → 10/day, week 3+ → 20/day."""
    if override is not None:
        return min(override, ABSOLUTE_CEILING)
    if first_send_at is None:
        return 5
    days = max(0, (now - first_send_at).days)
    if days < 7:
        return 5
    if days < 14:
        return 10
    return 20


def bucket_keys(
    *,
    identity_id: uuid.UUID,
    identity_capacity: int,
    campaign_id: uuid.UUID,
    campaign_cap: int,
    domain: str,
    day: date,
) -> dict[str, int]:
    d = day.isoformat()
    return {
        f"identity:{identity_id}:day:{d}": identity_capacity,
        f"campaign:{campaign_id}:day:{d}": campaign_cap,
        f"domain:{domain}:day:{d}": DOMAIN_DAILY_CAPACITY,
    }


async def consume_tokens(
    session: AsyncSession, buckets: Mapping[str, int]
) -> tuple[bool, dict[str, int]]:
    """Atomically consume one token per bucket. Any exhaustion => (False, ...) and
    the caller's transaction rollback undoes the partial decrements."""
    remaining: dict[str, int] = {}
    for key, capacity in buckets.items():
        await session.execute(
            pg_insert(RateLimitBucket)
            .values(key=key, tokens=capacity, capacity=capacity)
            .on_conflict_do_nothing(index_elements=["key"])
        )
        result = await session.execute(
            update(RateLimitBucket)
            .where(RateLimitBucket.key == key, RateLimitBucket.tokens >= 1)
            .values(tokens=RateLimitBucket.tokens - 1)
            .returning(RateLimitBucket.tokens)
        )
        left = result.scalar_one_or_none()
        if left is None:
            return False, remaining
        remaining[key] = left
    return True, remaining
