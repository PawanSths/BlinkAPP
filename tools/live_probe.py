"""Console diagnostic: open the webcam, run the face model for N seconds and print measurements.

Nothing is saved — no images, no video. Usage:
    python tools/live_probe.py [seconds] [camera_index]
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from blink_monitor.camera.capture import CameraSource  # noqa: E402
from blink_monitor.config import model_path  # noqa: E402
from blink_monitor.detection.eye_metrics import measure  # noqa: E402
from blink_monitor.detection.landmarks import FaceLandmarker  # noqa: E402


def main() -> None:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0
    index = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    cam = CameraSource(index)
    lm = FaceLandmarker(model_path())
    cam.open()
    samples, n, infer_ms = [], 0, []
    t_end = time.monotonic() + seconds
    try:
        while time.monotonic() < t_end:
            frame = cam.read()
            if frame is None:
                continue
            n += 1
            t = time.monotonic()
            import cv2

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            t0 = time.perf_counter()
            face = lm.detect(rgb, int(t * 1000))
            infer_ms.append((time.perf_counter() - t0) * 1000)
            h, w = frame.shape[:2]
            s = measure(t, face.points if face else None, (w, h), face.pose if face else None)
            samples.append(s)
    finally:
        cam.release()
        lm.close()

    valid = [s for s in samples if s.valid]
    print(f"frames={n} fps={n / seconds:.1f} frame={w}x{h} inference median={statistics.median(infer_ms):.1f} ms")
    print(f"valid={len(valid)}/{len(samples)}")
    reasons = {}
    for s in samples:
        if not s.valid:
            reasons[s.invalid_reason.value] = reasons.get(s.invalid_reason.value, 0) + 1
    print("invalid reasons:", reasons)
    if valid:
        for name in ("ear_left", "ear_right", "yaw", "pitch", "roll", "eye_width_px", "interocular_px"):
            vals = [getattr(s, name) for s in valid]
            print(f"{name:15s} median={statistics.median(vals):7.3f} min={min(vals):7.3f} max={max(vals):7.3f}")
        el = [s.ear_left for s in valid]
        er = [s.ear_right for s in valid]
        if len(valid) > 2:
            print(f"corr(left,right)={statistics.correlation(el, er):.2f}  (high values = eyes move together)")


if __name__ == "__main__":
    main()
