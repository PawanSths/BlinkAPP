"""Thin wrapper around the MediaPipe Face Landmarker (Tasks API, VIDEO mode, CPU)."""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from .eye_metrics import euler_from_matrix

log = logging.getLogger(__name__)


class LandmarkerError(RuntimeError):
    pass


@dataclass
class FaceResult:
    points: np.ndarray  # (478, 2) pixel coordinates
    pose: Optional[tuple[float, float, float]]  # yaw, pitch, roll in degrees


class FaceLandmarker:
    def __init__(self, model_path: Path):
        # MediaPipe's package __init__ imports its audio helpers, which load the PortAudio library.
        # Blink Monitor never uses audio: blocking the import guarantees no audio/microphone code is
        # loaded (MediaPipe treats a failed import as "audio unavailable").
        sys.modules.setdefault("sounddevice", None)
        os.environ.setdefault("MPLBACKEND", "Agg")  # matplotlib is imported by MediaPipe; keep it headless
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision
        except Exception as exc:  # pragma: no cover - depends on installation
            raise LandmarkerError(f"MediaPipe could not be loaded: {exc}") from exc

        if not model_path.is_file():
            raise LandmarkerError(f"Face model not found: {model_path}")
        # Passing the model as a buffer avoids MediaPipe path issues with spaces/non-ASCII.
        options = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model_path.read_bytes()),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5,
            output_face_blendshapes=False,
            output_facial_transformation_matrixes=True,
        )
        try:
            self._landmarker = vision.FaceLandmarker.create_from_options(options)
        except Exception as exc:
            raise LandmarkerError(f"Could not initialise the face model: {exc}") from exc
        self._mp = mp
        self._last_ts_ms = -1

    def detect(self, rgb: np.ndarray, timestamp_ms: int) -> Optional[FaceResult]:
        # VIDEO mode requires strictly increasing timestamps.
        if timestamp_ms <= self._last_ts_ms:
            timestamp_ms = self._last_ts_ms + 1
        self._last_ts_ms = timestamp_ms
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        result = self._landmarker.detect_for_video(image, timestamp_ms)
        if not result.face_landmarks:
            return None
        h, w = rgb.shape[:2]
        lms = result.face_landmarks[0]
        points = np.array([(lm.x * w, lm.y * h) for lm in lms], dtype=np.float32)
        pose = None
        if result.facial_transformation_matrixes:
            pose = euler_from_matrix(np.asarray(result.facial_transformation_matrixes[0]))
        return FaceResult(points=points, pose=pose)

    def close(self) -> None:
        try:
            self._landmarker.close()
        except Exception:  # pragma: no cover
            log.debug("landmarker close failed", exc_info=True)
