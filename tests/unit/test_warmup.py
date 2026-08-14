"""Warm-up ramp (DECISIONS D15): 5/day week 1, 10/day week 2, 20/day after,
hard ceiling 50, manual override honored."""

from datetime import UTC, datetime, timedelta

from app.domain.ratelimit import identity_daily_capacity

NOW = datetime(2026, 8, 14, 9, 0, tzinfo=UTC)


def test_never_sent_caps_at_5() -> None:
    assert identity_daily_capacity(first_send_at=None, override=None, now=NOW) == 5


def test_week_one_and_two() -> None:
    assert (
        identity_daily_capacity(first_send_at=NOW - timedelta(days=3), override=None, now=NOW) == 5
    )
    assert (
        identity_daily_capacity(first_send_at=NOW - timedelta(days=8), override=None, now=NOW) == 10
    )


def test_steady_state_20() -> None:
    assert (
        identity_daily_capacity(first_send_at=NOW - timedelta(days=30), override=None, now=NOW)
        == 20
    )


def test_override_respected_but_capped() -> None:
    assert identity_daily_capacity(first_send_at=None, override=3, now=NOW) == 3
    assert identity_daily_capacity(first_send_at=None, override=500, now=NOW) == 50
