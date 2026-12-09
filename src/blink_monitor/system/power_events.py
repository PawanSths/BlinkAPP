"""Win32 sleep/resume and lock/unlock notifications delivered through Qt's native event filter.

- WM_POWERBROADCAST is broadcast to top-level windows: PBT_APMSUSPEND before sleep,
  PBT_APMRESUMEAUTOMATIC on every resume (no user implied), PBT_APMRESUMESUSPEND when the
  resume was caused by / followed by user activity.
- WM_WTSSESSION_CHANGE is only sent after WTSRegisterSessionNotification(); WTS_SESSION_LOCK
  and WTS_SESSION_UNLOCK tell us when the user has left or signed back in.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter

log = logging.getLogger(__name__)

WM_POWERBROADCAST = 0x0218
PBT_APMSUSPEND = 0x0004
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
WM_WTSSESSION_CHANGE = 0x02B1
WTS_SESSION_LOCK = 0x7
WTS_SESSION_UNLOCK = 0x8
NOTIFY_FOR_THIS_SESSION = 0


class SystemEventFilter(QAbstractNativeEventFilter):
    def __init__(
        self,
        on_suspend: Callable[[], None],
        on_resume: Callable[[bool], None],
        on_lock: Callable[[], None],
        on_unlock: Callable[[], None],
    ):
        super().__init__()
        self.on_suspend = on_suspend
        self.on_resume = on_resume
        self.on_lock = on_lock
        self.on_unlock = on_unlock
        self._hwnd = None

    def register_session_notifications(self, hwnd: int) -> bool:
        if sys.platform != "win32":
            return False
        try:
            ok = ctypes.windll.wtsapi32.WTSRegisterSessionNotification(
                wintypes.HWND(hwnd), NOTIFY_FOR_THIS_SESSION
            )
        except OSError:
            log.warning("WTSRegisterSessionNotification unavailable", exc_info=True)
            return False
        if ok:
            self._hwnd = hwnd
        else:
            log.warning("WTSRegisterSessionNotification failed")
        return bool(ok)

    def unregister(self) -> None:
        if self._hwnd is not None:
            try:
                ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(wintypes.HWND(self._hwnd))
            except OSError:
                pass
            self._hwnd = None

    def handle_message(self, message: int, wparam: int) -> None:
        """Dispatch a Win32 message (separated from nativeEventFilter for testing)."""
        try:
            if message == WM_POWERBROADCAST:
                if wparam == PBT_APMSUSPEND:
                    self.on_suspend()
                elif wparam == PBT_APMRESUMEAUTOMATIC:
                    self.on_resume(False)
                elif wparam == PBT_APMRESUMESUSPEND:
                    self.on_resume(True)
            elif message == WM_WTSSESSION_CHANGE:
                if wparam == WTS_SESSION_LOCK:
                    self.on_lock()
                elif wparam == WTS_SESSION_UNLOCK:
                    self.on_unlock()
        except Exception:
            log.exception("system event handler failed")

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message in (WM_POWERBROADCAST, WM_WTSSESSION_CHANGE):
                self.handle_message(msg.message, int(msg.wParam))
        return False, 0
