"""File locations and persisted user settings."""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from . import APP_ID

log = logging.getLogger(__name__)

MODEL_FILENAME = "face_landmarker.task"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)


def data_dir() -> Path:
    """Per-user data folder (%LOCALAPPDATA%\\BlinkMonitor). Override with BLINK_MONITOR_DATA_DIR."""
    override = os.environ.get("BLINK_MONITOR_DATA_DIR")
    if override:
        path = Path(override)
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(base) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_dir() -> Path:
    """Folder holding bundled read-only resources (models/, assets/)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]  # project root (contains models/, assets/)


def model_path() -> Path:
    bundled = resource_dir() / "models" / MODEL_FILENAME
    if bundled.is_file():
        return bundled
    return data_dir() / "models" / MODEL_FILENAME


def settings_path() -> Path:
    return data_dir() / "settings.json"


def calibration_path() -> Path:
    return data_dir() / "calibration.json"


def history_db_path() -> Path:
    return data_dir() / "history.sqlite3"


def log_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(exist_ok=True)
    return path


@dataclass
class Settings:
    camera_consent: bool = False  # the camera is never opened until the user agrees
    start_with_windows: bool = False
    start_minimized: bool = True
    auto_monitor: bool = False  # start monitoring automatically at launch / after unlock
    reminders_enabled: bool = True
    reminder_minutes: int = 20
    camera_index: int = 0
    strictness: str = "standard"  # "standard" (0.80) or "strict" (0.88)
    processing_fps: int = 30  # 30 (most accurate), 20, or 15 (battery saver)
    close_to_tray: bool = True
    first_close_hint_shown: bool = False

    @staticmethod
    def load(path: Path | None = None) -> "Settings":
        path = path or settings_path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Settings()
        except (OSError, ValueError):
            log.warning("Settings file unreadable; using defaults", exc_info=True)
            return Settings()
        known = {f.name for f in fields(Settings)}
        s = Settings(**{k: v for k, v in raw.items() if k in known})
        s.reminder_minutes = max(1, min(240, int(s.reminder_minutes)))
        if s.processing_fps not in (15, 20, 30):
            s.processing_fps = 30
        if s.strictness not in ("standard", "strict"):
            s.strictness = "standard"
        return s

    def save(self, path: Path | None = None) -> None:
        path = path or settings_path()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)
