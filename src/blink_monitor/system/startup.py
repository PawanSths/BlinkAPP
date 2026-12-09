"""Start-with-Windows via the per-user Run registry key (no administrator rights needed).

Programs listed under HKCU\\...\\Run start after the user signs in — not at boot and not on the
lock screen — which is exactly when monitoring is allowed to begin.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional

from .. import APP_ID

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_FLAG = "--startup"


def launch_command() -> str:
    """Command line Windows should run at sign-in."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" {STARTUP_FLAG}'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else exe
    main = Path(__file__).resolve().parents[2] / "main.py"
    return f'"{interpreter}" "{main}" {STARTUP_FLAG}'


def _winreg():
    import winreg

    return winreg


def is_enabled(reg=None) -> bool:
    return get_registered_command(reg) is not None


def get_registered_command(reg=None) -> Optional[str]:
    reg = reg or _winreg()
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_READ) as key:
            value, _ = reg.QueryValueEx(key, APP_ID)
            return str(value)
    except FileNotFoundError:
        return None
    except OSError:
        log.warning("Could not read startup registration", exc_info=True)
        return None


def set_enabled(enabled: bool, reg=None) -> None:
    reg = reg or _winreg()
    with reg.CreateKeyEx(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE) as key:
        if enabled:
            reg.SetValueEx(key, APP_ID, 0, reg.REG_SZ, launch_command())
        else:
            try:
                reg.DeleteValue(key, APP_ID)
            except FileNotFoundError:
                pass
