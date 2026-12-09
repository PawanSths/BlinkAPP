"""Reminder scheduling based on accumulated *active* monitoring time.

The scheduler is ticked with a monotonic clock. Time only accrues while monitoring is running,
the user is present, and the computer is not locked or asleep. A tick gap larger than
``max_tick_gap_s`` (e.g. the machine slept) is never counted, so a reminder can't fire
immediately on wake because of time spent asleep, and at most one reminder fires per interval.
"""

from __future__ import annotations

REMINDER_TITLE = "Time for a quick eye break!"
REMINDER_TEXT = (
    "Perform 5 gentle, complete blinks. Close your eyes comfortably, then relax and reopen them."
)


class ReminderScheduler:
    def __init__(self, interval_s: float = 20 * 60, enabled: bool = True, max_tick_gap_s: float = 5.0):
        self.interval_s = interval_s
        self.enabled = enabled
        self.max_tick_gap_s = max_tick_gap_s
        self.accumulated_s = 0.0
        self._last_tick: float | None = None

    def set_interval(self, interval_s: float) -> None:
        self.interval_s = max(60.0, interval_s)

    def reset(self) -> None:
        self.accumulated_s = 0.0
        self._last_tick = None

    def pause(self) -> None:
        """Stop accruing time (monitoring paused, lock, sleep). Accumulated time is kept."""
        self._last_tick = None

    def remaining_s(self) -> float:
        return max(0.0, self.interval_s - self.accumulated_s)

    def tick(self, now: float, active: bool) -> bool:
        """Advance the scheduler. Returns True exactly when a reminder should be shown."""
        if not active or not self.enabled:
            self._last_tick = None
            return False
        if self._last_tick is not None:
            dt = now - self._last_tick
            if 0 < dt <= self.max_tick_gap_s:
                self.accumulated_s += dt
        self._last_tick = now
        if self.accumulated_s >= self.interval_s:
            self.accumulated_s = 0.0
            return True
        return False
