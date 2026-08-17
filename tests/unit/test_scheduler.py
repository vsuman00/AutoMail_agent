"""Business-day scheduling (ARCH §13): weekend skipping, timezone resolution, and
the next-business-window rescheduler used for overdue follow-ups (never burst)."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.domain.scheduler import add_business_days, next_business_hour, resolve_tz


def test_add_business_days_from_friday_skips_weekend() -> None:
    friday = datetime(2026, 8, 14, 15, 30, tzinfo=UTC)
    assert friday.weekday() == 4  # Friday — sanity check on the fixture date
    due = add_business_days(friday, 1, ZoneInfo("UTC"), 9)
    assert due.date().isoformat() == "2026-08-17"  # Monday, not Saturday
    assert due.weekday() == 0
    assert due.hour == 9 and due.minute == 0


def test_add_business_days_multi_day_only_counts_weekdays() -> None:
    friday = datetime(2026, 8, 14, 9, 0, tzinfo=UTC)
    due = add_business_days(friday, 3, ZoneInfo("UTC"), 9)
    assert due.date().isoformat() == "2026-08-19"  # Mon 17, Tue 18, Wed 19


def test_resolve_tz_region_fallback_and_default() -> None:
    assert resolve_tz(None, "US").key == "America/New_York"
    assert resolve_tz(None, None).key == "UTC"


def test_resolve_tz_contact_tz_wins_over_region() -> None:
    assert resolve_tz("Europe/Paris", "US").key == "Europe/Paris"


def test_next_business_hour_returns_future_instant_inside_window() -> None:
    saturday_noon = datetime(2026, 8, 15, 12, 0, tzinfo=UTC)
    nxt = next_business_hour(saturday_noon, ZoneInfo("UTC"), 9, 18)
    assert nxt > saturday_noon
    assert nxt.weekday() < 5  # a weekday…
    assert 9 <= nxt.hour < 18  # …inside business hours


def test_next_business_hour_same_day_when_before_window() -> None:
    monday_morning = datetime(2026, 8, 17, 8, 30, tzinfo=UTC)
    nxt = next_business_hour(monday_morning, ZoneInfo("UTC"), 9, 18)
    assert nxt.date() == monday_morning.date()
    assert nxt.hour == 9
