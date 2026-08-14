"""Clock abstraction — all time in the system flows through here (ARCH §13).

No module may call datetime.now() directly; scheduler/follow-up tests stay
deterministic via FrozenClock.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


@dataclass(frozen=True)
class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass
class FrozenClock:
    frozen: datetime

    def now(self) -> datetime:
        return self.frozen

    def advance(self, delta: timedelta) -> None:
        self.frozen += delta
