from datetime import date, datetime, timedelta

from blink_monitor.config import Settings
from blink_monitor.detection.types import BlinkEvent, EventKind, UncertainReason
from blink_monitor.notifications.reminder import REMINDER_TEXT, ReminderScheduler
from blink_monitor.stats.history import HistoryStore
from blink_monitor.stats.rate import RollingRates


# ---------------------------------------------------------------- rolling rates
def test_rate_normalised_by_tracked_time():
    r = RollingRates()
    for i in range(60):
        r.add_tracked(i, 1.0)
    for t in (5, 15, 25, 35, 45, 55):
        r.add_event(t, EventKind.COMPLETE)
    assert r.per_minute(60, 60, EventKind.COMPLETE, 30) == 6.0


def test_rate_unavailable_without_enough_tracking():
    r = RollingRates()
    for i in range(10):
        r.add_tracked(i, 1.0)
    r.add_event(5, EventKind.COMPLETE)
    assert r.per_minute(10, 60, EventKind.COMPLETE, 30) is None


def test_rate_uses_only_tracked_seconds():
    # 30 s tracked out of 60 with 5 blinks => 10 per minute of observed time, not 5.
    r = RollingRates()
    for i in range(30):
        r.add_tracked(i, 1.0)
    for t in range(0, 30, 6):
        r.add_event(t, EventKind.COMPLETE)
    assert r.per_minute(60, 60, EventKind.COMPLETE, 30) == 10.0


def test_old_events_leave_window():
    r = RollingRates()
    for i in range(200):
        r.add_tracked(i, 1.0)
    r.add_event(10, EventKind.COMPLETE)
    assert r.count(200, 60, EventKind.COMPLETE) == 0
    assert r.count(200, 300, EventKind.COMPLETE) == 1


# ---------------------------------------------------------------- reminders
def test_reminder_fires_after_interval_of_active_time():
    sch = ReminderScheduler(interval_s=60)
    fired = [t for t in range(0, 181) if sch.tick(float(t), active=True)]
    assert fired == [60, 120, 180]


def test_reminder_paused_time_is_not_counted():
    sch = ReminderScheduler(interval_s=60)
    fired = []
    for t in range(0, 300):
        active = not (30 <= t < 200)  # paused for 170 s
        if sch.tick(float(t), active=active):
            fired.append(t)
    assert fired == [231, 291]  # 30 s before the pause + 30 s after (first tick re-arms)


def test_sleep_gap_is_not_counted_and_no_burst_on_wake():
    sch = ReminderScheduler(interval_s=60)
    for t in range(0, 50):
        assert not sch.tick(float(t), True)
    # Machine sleeps for an hour; the next tick arrives with a huge gap.
    assert not sch.tick(3650.0, True)
    fired = [t for t in range(3651, 3700) if sch.tick(float(t), True)]
    assert len(fired) == 1 and fired[0] == 3661


def test_disabled_reminders_never_fire():
    sch = ReminderScheduler(interval_s=60, enabled=False)
    assert not any(sch.tick(float(t), True) for t in range(500))


def test_reminder_text_is_gentle():
    assert "gentle" in REMINDER_TEXT and "squeeze" not in REMINDER_TEXT.lower()


# ---------------------------------------------------------------- history
def _ev(kind, reason=None):
    return BlinkEvent(kind, 1.0, 1.25, 0.95, 0.9, reason)


def test_history_aggregates_per_minute_and_session(tmp_path):
    db = HistoryStore(tmp_path / "h.db")
    t0 = datetime(2026, 12, 9, 10, 0, 5)
    sid = db.start_session(t0)
    for i in range(120):
        db.add_tracked(sid, t0 + timedelta(seconds=i), 1.0)
    db.record_event(sid, t0 + timedelta(seconds=10), _ev(EventKind.COMPLETE))
    db.record_event(sid, t0 + timedelta(seconds=70), _ev(EventKind.COMPLETE))
    db.record_event(sid, t0 + timedelta(seconds=75), _ev(EventKind.INCOMPLETE))
    db.record_event(sid, t0 + timedelta(seconds=80), _ev(EventKind.UNCERTAIN, UncertainReason.UNILATERAL))
    db.end_session(sid, t0 + timedelta(seconds=120))

    minutes = db.minutes_for_day(date(2026, 12, 9))
    assert [m.minute for m in minutes] == ["2026-12-09 10:00", "2026-12-09 10:01", "2026-12-09 10:02"]
    assert sum(m.complete for m in minutes) == 2
    sess = db.sessions()[0]
    assert (sess.complete, sess.incomplete, sess.uncertain) == (2, 1, 1)
    assert abs(sess.tracked_s - 120) < 1e-6
    assert sess.complete_per_min == 1.0
    day = db.daily()[0]
    assert day.day == "2026-12-09" and day.complete == 2
    assert db.uncertain_reasons(date(2026, 12, 9)) == {"unilateral": 1}

    db.delete_all()
    assert db.sessions() == [] and db.daily() == []
    db.close()


def test_short_sessions_report_no_rate(tmp_path):
    db = HistoryStore(tmp_path / "h.db")
    sid = db.start_session(datetime(2026, 12, 9, 10))
    db.add_tracked(sid, datetime(2026, 12, 9, 10), 20)
    db.end_session(sid, datetime(2026, 12, 9, 10, 1))
    assert db.sessions()[0].complete_per_min is None
    db.close()


# ---------------------------------------------------------------- settings
def test_settings_defaults_are_privacy_safe(tmp_path):
    s = Settings.load(tmp_path / "missing.json")
    assert s.camera_consent is False and s.auto_monitor is False and s.start_with_windows is False
    assert s.reminder_minutes == 20


def test_settings_round_trip_and_sanitising(tmp_path):
    path = tmp_path / "s.json"
    s = Settings(reminder_minutes=25, strictness="strict", camera_consent=True)
    s.save(path)
    assert Settings.load(path) == s
    path.write_text('{"reminder_minutes": 0, "strictness": "bogus", "unknown_key": 1}')
    loaded = Settings.load(path)
    assert loaded.reminder_minutes == 1 and loaded.strictness == "standard"


def test_corrupt_settings_fall_back_to_defaults(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("garbage")
    assert Settings.load(path) == Settings()
