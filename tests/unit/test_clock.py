from datetime import UTC, datetime, timedelta

from app.core.clock import FrozenClock, SystemClock


def test_system_clock_returns_aware_utc() -> None:
    now = SystemClock().now()
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)


def test_frozen_clock_is_deterministic_and_advances() -> None:
    t0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
    clock = FrozenClock(t0)
    assert clock.now() == t0
    clock.advance(timedelta(days=1))
    assert clock.now() == datetime(2026, 1, 2, 9, 0, tzinfo=UTC)
