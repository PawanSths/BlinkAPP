"""Windows integration logic: power/session message dispatch, startup registry, lock/sleep handling."""

import types

import pytest

from blink_monitor.system import power_events as pe
from blink_monitor.system import startup


# ---------------------------------------------------------------- message dispatch
def test_power_and_session_messages_are_dispatched():
    calls = []
    f = pe.SystemEventFilter(
        on_suspend=lambda: calls.append("suspend"),
        on_resume=lambda user: calls.append(f"resume:{user}"),
        on_lock=lambda: calls.append("lock"),
        on_unlock=lambda: calls.append("unlock"),
    )
    f.handle_message(pe.WM_POWERBROADCAST, pe.PBT_APMSUSPEND)
    f.handle_message(pe.WM_POWERBROADCAST, pe.PBT_APMRESUMEAUTOMATIC)
    f.handle_message(pe.WM_POWERBROADCAST, pe.PBT_APMRESUMESUSPEND)
    f.handle_message(pe.WM_WTSSESSION_CHANGE, pe.WTS_SESSION_LOCK)
    f.handle_message(pe.WM_WTSSESSION_CHANGE, pe.WTS_SESSION_UNLOCK)
    f.handle_message(0x0010, 0)  # unrelated message
    assert calls == ["suspend", "resume:False", "resume:True", "lock", "unlock"]


def test_handler_exceptions_do_not_propagate():
    def boom():
        raise RuntimeError("x")

    f = pe.SystemEventFilter(boom, lambda u: None, boom, boom)
    f.handle_message(pe.WM_POWERBROADCAST, pe.PBT_APMSUSPEND)  # must not raise


# ---------------------------------------------------------------- startup registry (fake winreg)
class FakeKey:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_winreg():
    store = {}
    reg = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=1, KEY_SET_VALUE=2, REG_SZ=1)
    reg.store = store
    reg.OpenKey = lambda root, path, res, access: FakeKey(store)
    reg.CreateKeyEx = lambda root, path, res, access: FakeKey(store)

    def query(key, name):
        if name not in key.store:
            raise FileNotFoundError
        return key.store[name], 1

    def set_value(key, name, res, typ, value):
        key.store[name] = value

    def delete(key, name):
        if name not in key.store:
            raise FileNotFoundError
        del key.store[name]

    reg.QueryValueEx, reg.SetValueEx, reg.DeleteValue = query, set_value, delete
    return reg


def test_startup_enable_disable_round_trip():
    reg = fake_winreg()
    assert not startup.is_enabled(reg)
    startup.set_enabled(True, reg)
    cmd = startup.get_registered_command(reg)
    assert cmd.endswith(startup.STARTUP_FLAG) and "main.py" in cmd
    assert startup.is_enabled(reg)
    startup.set_enabled(False, reg)
    startup.set_enabled(False, reg)  # idempotent
    assert not startup.is_enabled(reg)


def test_frozen_launch_command(monkeypatch):
    monkeypatch.setattr(startup.sys, "frozen", True, raising=False)
    monkeypatch.setattr(startup.sys, "executable", r"C:\Apps\BlinkMonitor\BlinkMonitor.exe")
    assert startup.launch_command() == r'"C:\Apps\BlinkMonitor\BlinkMonitor.exe" --startup'


# ---------------------------------------------------------------- controller lock/sleep behaviour
@pytest.fixture
def controller(tmp_path, monkeypatch):
    monkeypatch.setenv("BLINK_MONITOR_DATA_DIR", str(tmp_path))
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.instance() or QCoreApplication([])
    from blink_monitor.config import Settings
    from blink_monitor.monitoring import controller as cmod
    from blink_monitor.stats.history import HistoryStore

    started = []

    def fake_start(self):
        started.append(True)
        self._thread = object()
        self._set_state(cmod.MonitorState.RUNNING, "Camera active")

    def fake_stop(self):
        self._thread = None
        self._worker = None

    monkeypatch.setattr(cmod.MonitorController, "_start_worker", fake_start)
    monkeypatch.setattr(cmod.MonitorController, "_stop_worker", fake_stop)
    c = cmod.MonitorController(Settings(camera_consent=True), HistoryStore(tmp_path / "h.db"))
    c.started = started
    yield c, cmod
    c.shutdown()


def test_no_camera_without_consent(controller):
    c, cmod = controller
    c.settings.camera_consent = False
    assert not c.start_monitoring()
    assert c.started == []


def test_lock_releases_camera_and_unlock_resumes(controller):
    c, cmod = controller
    c.start_monitoring()
    c.on_session_lock()
    assert not c.camera_active and c.state == cmod.MonitorState.SUSPENDED
    c.on_session_unlock()
    assert c._resume_timer.isActive()  # waits a few seconds after unlock
    c._resume_after_interruption()
    assert c.camera_active and len(c.started) == 2


def test_resume_without_user_does_not_open_camera(controller):
    c, cmod = controller
    c.start_monitoring()
    c.on_session_lock()
    c.on_system_suspend()
    c.on_system_resume(user_present=False)
    assert not c._resume_timer.isActive() and not c.camera_active
    c.on_system_resume(user_present=True)  # still locked -> wait for unlock
    assert not c._resume_timer.isActive()
    c.on_session_unlock()
    assert c._resume_timer.isActive()


def test_resume_from_sleep_without_lock_restarts_after_user_activity(controller):
    c, cmod = controller
    c.start_monitoring()
    c.on_system_suspend()
    assert not c.camera_active
    c.on_system_resume(user_present=True)
    assert c._resume_timer.isActive()


def test_user_pause_is_respected_across_lock(controller):
    c, cmod = controller
    c.start_monitoring()
    c.pause_monitoring()
    c.on_session_lock()
    c.on_session_unlock()
    assert not c._resume_timer.isActive()
    assert c.state == cmod.MonitorState.PAUSED


def test_unlock_does_not_start_camera_if_never_running_and_auto_off(controller):
    c, cmod = controller
    c.on_session_lock()
    c.on_session_unlock()
    assert not c._resume_timer.isActive() and c.started == []


def test_reminder_only_accrues_while_running_and_present(controller):
    c, cmod = controller
    c.reminders.set_interval(60)
    fired = []
    c.reminder_due.connect(lambda: fired.append(1))
    c.start_monitoring()
    import time as _t

    c._last_face_t = _t.monotonic()
    c.on_session_lock()  # suspended: no accrual
    for _ in range(5):
        c._on_tick()
    assert c.reminders.accumulated_s == 0.0 and fired == []
