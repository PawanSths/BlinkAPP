"""Rolling blink rates normalised by the time the eyes were actually tracked.

A rate is only reported when enough tracked time exists in the window; otherwise ``None`` is
returned so the UI shows "—" instead of an invented number.
"""

from __future__ import annotations

from collections import deque
from typing import Optional

from ..detection.types import EventKind


class RollingRates:
    def __init__(self, horizon_s: float = 300.0):
        self.horizon_s = horizon_s
        self._events: deque[tuple[float, EventKind]] = deque()
        self._tracked: deque[tuple[float, float]] = deque()  # (t, tracked seconds added)

    def add_event(self, t: float, kind: EventKind) -> None:
        self._events.append((t, kind))

    def add_tracked(self, t: float, seconds: float) -> None:
        if seconds > 0:
            self._tracked.append((t, seconds))

    def _prune(self, now: float) -> None:
        cutoff = now - self.horizon_s
        while self._events and self._events[0][0] < cutoff:
            self._events.popleft()
        while self._tracked and self._tracked[0][0] < cutoff:
            self._tracked.popleft()

    def tracked_seconds(self, now: float, window_s: float) -> float:
        self._prune(now)
        cutoff = now - window_s
        return sum(sec for t, sec in self._tracked if t >= cutoff)

    def count(self, now: float, window_s: float, kind: EventKind) -> int:
        self._prune(now)
        cutoff = now - window_s
        return sum(1 for t, k in self._events if t >= cutoff and k == kind)

    def per_minute(self, now: float, window_s: float, kind: EventKind, min_tracked_s: float) -> Optional[float]:
        tracked = self.tracked_seconds(now, window_s)
        if tracked < min_tracked_s:
            return None
        return self.count(now, window_s, kind) * 60.0 / tracked

    def clear(self) -> None:
        self._events.clear()
        self._tracked.clear()
