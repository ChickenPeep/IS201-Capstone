"""The simulated clock (design §6.4): "today" and "now" come from the sample day, never from the computer."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta


class SimClock:
    """A clock that starts at the day's start time on its operating date and only moves when told to."""

    def __init__(self, operating_date: date, start: time) -> None:
        """Start the clock at `start` on `operating_date`."""
        self._now = datetime.combine(operating_date, start)

    def now(self) -> datetime:
        """Return the current simulated date and time."""
        return self._now

    @property
    def today(self) -> date:
        """Return the simulated date."""
        return self._now.date()

    def advance(self, minutes: int) -> None:
        """Move the clock forward by this many minutes."""
        self._now += timedelta(minutes=minutes)
