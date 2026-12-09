"""Local SQLite history: sessions, per-minute aggregates and individual events (numbers only)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from ..detection.types import BlinkEvent, EventKind

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    tracked_s REAL NOT NULL DEFAULT 0,
    complete INTEGER NOT NULL DEFAULT 0,
    incomplete INTEGER NOT NULL DEFAULT 0,
    uncertain INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS minutes (
    session_id INTEGER NOT NULL,
    minute TEXT NOT NULL,              -- local time, 'YYYY-MM-DD HH:MM'
    tracked_s REAL NOT NULL DEFAULT 0,
    complete INTEGER NOT NULL DEFAULT 0,
    incomplete INTEGER NOT NULL DEFAULT 0,
    uncertain INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (session_id, minute)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    reason TEXT,
    peak_left REAL,
    peak_right REAL,
    duration_ms INTEGER
);
CREATE INDEX IF NOT EXISTS idx_minutes_minute ON minutes(minute);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
"""


@dataclass
class Totals:
    tracked_s: float = 0.0
    complete: int = 0
    incomplete: int = 0
    uncertain: int = 0

    @property
    def complete_per_min(self) -> Optional[float]:
        return self.complete * 60 / self.tracked_s if self.tracked_s >= 60 else None

    @property
    def incomplete_per_min(self) -> Optional[float]:
        return self.incomplete * 60 / self.tracked_s if self.tracked_s >= 60 else None


@dataclass
class DayRow(Totals):
    day: str = ""


@dataclass
class SessionRow(Totals):
    id: int = 0
    started_at: str = ""
    ended_at: Optional[str] = None


@dataclass
class MinuteRow(Totals):
    minute: str = ""


def _minute_key(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%d %H:%M")


class HistoryStore:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._db = sqlite3.connect(self.path)
        self._db.executescript(SCHEMA)
        self._pending: dict[tuple[int, str], list[float]] = {}
        # Close sessions left open by a crash so they don't look like they are still running.
        self._db.execute("UPDATE sessions SET ended_at = started_at WHERE ended_at IS NULL")
        self._db.commit()

    # ------------------------------------------------------------------ writing
    def start_session(self, now: datetime) -> int:
        cur = self._db.execute("INSERT INTO sessions(started_at) VALUES (?)", (now.isoformat(timespec="seconds"),))
        self._db.commit()
        return int(cur.lastrowid)

    def _bucket(self, session_id: int, ts: datetime) -> list[float]:
        return self._pending.setdefault((session_id, _minute_key(ts)), [0.0, 0, 0, 0])

    def add_tracked(self, session_id: int, ts: datetime, seconds: float) -> None:
        if seconds > 0:
            self._bucket(session_id, ts)[0] += seconds

    def record_event(self, session_id: int, ts: datetime, ev: BlinkEvent) -> None:
        idx = {EventKind.COMPLETE: 1, EventKind.INCOMPLETE: 2, EventKind.UNCERTAIN: 3}[ev.kind]
        self._bucket(session_id, ts)[idx] += 1
        self._db.execute(
            "INSERT INTO events(session_id, ts, kind, reason, peak_left, peak_right, duration_ms) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                session_id,
                ts.isoformat(timespec="milliseconds"),
                ev.kind.value,
                ev.reason.value if ev.reason else None,
                round(ev.peak_left, 3),
                round(ev.peak_right, 3),
                int(ev.duration * 1000),
            ),
        )

    def flush(self) -> None:
        for (sid, minute), (tracked, c, i, u) in self._pending.items():
            self._db.execute(
                "INSERT INTO minutes(session_id, minute, tracked_s, complete, incomplete, uncertain) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(session_id, minute) DO UPDATE SET "
                "tracked_s = tracked_s + excluded.tracked_s, complete = complete + excluded.complete, "
                "incomplete = incomplete + excluded.incomplete, uncertain = uncertain + excluded.uncertain",
                (sid, minute, tracked, c, i, u),
            )
            self._db.execute(
                "UPDATE sessions SET tracked_s = tracked_s + ?, complete = complete + ?, "
                "incomplete = incomplete + ?, uncertain = uncertain + ? WHERE id = ?",
                (tracked, c, i, u, sid),
            )
        self._pending.clear()
        self._db.commit()

    def end_session(self, session_id: int, now: datetime) -> None:
        self.flush()
        self._db.execute(
            "UPDATE sessions SET ended_at = ? WHERE id = ?", (now.isoformat(timespec="seconds"), session_id)
        )
        self._db.commit()

    def delete_all(self) -> None:
        self._pending.clear()
        self._db.executescript("DELETE FROM events; DELETE FROM minutes; DELETE FROM sessions;")
        self._db.commit()
        self._db.execute("VACUUM")

    def close(self) -> None:
        self.flush()
        self._db.close()

    # ------------------------------------------------------------------ reading
    def daily(self, days: int = 30) -> list[DayRow]:
        rows = self._db.execute(
            "SELECT substr(minute, 1, 10) AS d, SUM(tracked_s), SUM(complete), SUM(incomplete), SUM(uncertain) "
            "FROM minutes GROUP BY d ORDER BY d DESC LIMIT ?",
            (days,),
        ).fetchall()
        return [DayRow(day=r[0], tracked_s=r[1] or 0, complete=r[2], incomplete=r[3], uncertain=r[4]) for r in rows]

    def sessions(self, limit: int = 100) -> list[SessionRow]:
        rows = self._db.execute(
            "SELECT id, started_at, ended_at, tracked_s, complete, incomplete, uncertain FROM sessions "
            "WHERE tracked_s > 0 OR ended_at IS NULL ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            SessionRow(id=r[0], started_at=r[1], ended_at=r[2], tracked_s=r[3], complete=r[4], incomplete=r[5],
                       uncertain=r[6])
            for r in rows
        ]

    def minutes_for_day(self, day: date) -> list[MinuteRow]:
        rows = self._db.execute(
            "SELECT minute, SUM(tracked_s), SUM(complete), SUM(incomplete), SUM(uncertain) FROM minutes "
            "WHERE minute LIKE ? GROUP BY minute ORDER BY minute",
            (day.isoformat() + "%",),
        ).fetchall()
        return [MinuteRow(minute=r[0], tracked_s=r[1], complete=r[2], incomplete=r[3], uncertain=r[4]) for r in rows]

    def uncertain_reasons(self, day: date) -> dict[str, int]:
        rows = self._db.execute(
            "SELECT reason, COUNT(*) FROM events WHERE kind = 'uncertain' AND ts LIKE ? GROUP BY reason",
            (day.isoformat() + "%",),
        ).fetchall()
        return {r[0] or "unknown": r[1] for r in rows}
