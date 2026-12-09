"""Load/save the calibration profile (numbers only)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from ..config import calibration_path
from ..detection.types import CalibrationProfile

log = logging.getLogger(__name__)


def load_profile(path: Optional[Path] = None) -> Optional[CalibrationProfile]:
    path = path or calibration_path()
    try:
        return CalibrationProfile.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("Calibration file is corrupt; recalibration required", exc_info=True)
        return None


def save_profile(profile: CalibrationProfile, path: Optional[Path] = None) -> None:
    path = path or calibration_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(profile.to_dict(), indent=2), encoding="utf-8")
    tmp.replace(path)


def delete_profile(path: Optional[Path] = None) -> None:
    path = path or calibration_path()
    path.unlink(missing_ok=True)
