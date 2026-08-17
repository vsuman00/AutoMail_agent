"""Business-day / timezone scheduling (ARCH §13; D15/D18). Pure, clock-injected.

Follow-ups are due at a target hour on the Nth business day in the recipient's
timezone. Overdue items (pause/resume) are rescheduled into the next allowed
window by the worker — never burst-sent.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

DEFAULT_TZ = "UTC"
DEFAULT_TARGET_HOUR = 9  # 09:00 recipient-local

# region → IANA tz fallback (contact.tz wins when set)
REGION_TZ: dict[str, str] = {
    "US": "America/New_York",
    "GB": "Europe/London",
    "EU": "Europe/Berlin",
    "CA": "America/Toronto",
    "IN": "Asia/Kolkata",
}


def resolve_tz(contact_tz: str | None, region: str | None) -> ZoneInfo:
    name = contact_tz or (REGION_TZ.get((region or "").upper(), DEFAULT_TZ))
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo(DEFAULT_TZ)


def add_business_days(now: datetime, days: int, tz: ZoneInfo, target_hour: int) -> datetime:
    """Next `target_hour` on the Nth business day strictly after `now`."""
    local = now.astimezone(tz)
    current_date = local.date()
    remaining = days
    while remaining > 0:
        current_date += timedelta(days=1)
        if current_date.weekday() < 5:  # Mon–Fri
            remaining -= 1
    return datetime(
        current_date.year,
        current_date.month,
        current_date.day,
        target_hour,
        0,
        tzinfo=tz,
    )


def next_business_hour(now: datetime, tz: ZoneInfo, start_hour: int, end_hour: int) -> datetime:
    """Next instant inside the [start_hour, end_hour) business window. Used to
    reschedule overdue follow-ups — never bursts."""
    local = now.astimezone(tz)
    candidate = local.replace(minute=0, second=0, microsecond=0)
    # walk forward one hour at a time until inside a business window
    for _ in range(24 * 8):  # up to 8 days ahead — always terminates
        if candidate.weekday() < 5 and start_hour <= candidate.hour < end_hour:
            if candidate > local:
                return candidate
        candidate += timedelta(hours=1)
    raise RuntimeError("no business window found within horizon")
