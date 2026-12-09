"""Webcam capture with explicit error reporting and safe release.

No frame is ever written to disk by this module.
"""

from __future__ import annotations

import logging
import time
from typing import Callable, Optional

import numpy as np

log = logging.getLogger(__name__)

CAMERA_HELP = (
    "Check that no other app (Teams, Zoom, Camera) is using the webcam, and that camera access is "
    "allowed in Windows Settings › Privacy & security › Camera (\"Let desktop apps access your camera\")."
)


class CameraError(RuntimeError):
    """The camera could not be opened."""


class CameraDisconnected(RuntimeError):
    """The camera stopped delivering frames."""


def _default_factory(index: int, backend: int):
    import cv2

    return cv2.VideoCapture(index, backend)


def _default_backends() -> list[int]:
    import cv2

    # DirectShow opens quickly on most laptops; Media Foundation is the fallback.
    return [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]


class CameraSource:
    def __init__(
        self,
        index: int = 0,
        width: int = 640,
        height: int = 480,
        fps: int = 30,
        factory: Callable[[int, int], object] = _default_factory,
        backends: Optional[list[int]] = None,
        max_failures: int = 15,
        max_failure_s: float = 2.0,
    ):
        self.index = index
        self.width, self.height, self.fps = width, height, fps
        self._factory = factory
        self._backends = backends
        self._cap = None
        self._failures = 0
        self._first_failure: Optional[float] = None
        self.max_failures = max_failures
        self.max_failure_s = max_failure_s

    @property
    def is_open(self) -> bool:
        return self._cap is not None

    def open(self) -> None:
        self.release()
        backends = self._backends if self._backends is not None else _default_backends()
        last_exc: Optional[Exception] = None
        for backend in backends:
            cap = None
            try:
                cap = self._factory(self.index, backend)
                if cap is None or not cap.isOpened():
                    raise CameraError("not opened")
                self._configure(cap)
                ok, frame = cap.read()
                if not ok or frame is None:
                    raise CameraError("no frame")
                self._cap = cap
                self._failures = 0
                self._first_failure = None
                log.info("Camera %s opened (backend %s, %sx%s)", self.index, backend, frame.shape[1], frame.shape[0])
                return
            except Exception as exc:  # try next backend
                last_exc = exc
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
        raise CameraError(f"The webcam (#{self.index}) could not be opened. {CAMERA_HELP}") from last_exc

    def _configure(self, cap) -> None:
        import cv2

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # keep latency low

    def read(self) -> Optional[np.ndarray]:
        """Return a BGR frame, or None for a transient failure. Raises CameraDisconnected."""
        if self._cap is None:
            raise CameraDisconnected("Camera is not open")
        try:
            ok, frame = self._cap.read()
        except Exception:
            ok, frame = False, None
        if ok and frame is not None:
            self._failures = 0
            self._first_failure = None
            return frame
        now = time.monotonic()
        self._failures += 1
        if self._first_failure is None:
            self._first_failure = now
        if self._failures >= self.max_failures or now - self._first_failure >= self.max_failure_s:
            self.release()
            raise CameraDisconnected("The webcam stopped sending images (it may have been disconnected).")
        return None

    def release(self) -> None:
        cap, self._cap = self._cap, None
        if cap is not None:
            try:
                cap.release()
            except Exception:
                log.debug("camera release failed", exc_info=True)
