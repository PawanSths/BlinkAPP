# Architecture

```
            ┌──────────────── worker thread (QThread) ────────────────┐
 webcam ──► │ camera/capture.py ─► detection/landmarks.py ─►          │
            │ detection/eye_metrics.py (FrameSample: numbers only) ─► │
            │ detection/classifier.py (temporal state machine)        │
            └───────────────┬──────────────────────────┬──────────────┘
                 FrameUpdate│ (queued Qt signals)      │BlinkEvent
            ┌───────────────▼──────────────────────────▼──────────────┐
 main  ───► │ monitoring/controller.py                                 │
 thread     │   stats/rate.py (rolling rates)  stats/history.py (SQLite)│
            │   calibration/calibrator.py      notifications/reminder.py│
            │   reacts to system/power_events.py (sleep/lock/unlock)    │
            └───────────────┬──────────────────────────────────────────┘
                            │ Snapshot (4 Hz)
                     ui/ (dashboard, calibration, history, settings, tray, debug)
```

| Package | Responsibility | Depends on Qt? |
|---|---|---|
| `camera/` | open/read/release the webcam; backend fallback; disconnect detection | no |
| `detection/landmarks.py` | MediaPipe Face Landmarker (VIDEO mode, CPU), pose extraction | no |
| `detection/eye_metrics.py` | per-eye aperture, eye width, inter-ocular distance, validity | no |
| `detection/classifier.py` | closure fractions, live baseline, event state machine, classification | no |
| `calibration/` | guided calibration logic + quality checks; JSON profile store | no |
| `stats/` | rolling rates normalised by tracked time; SQLite history | no |
| `notifications/reminder.py` | active-time reminder scheduler | no |
| `monitoring/worker.py` | the capture → inference → classify loop in a QThread | yes |
| `monitoring/controller.py` | orchestration, sessions, calibration flow, lock/sleep policy | yes |
| `system/` | Run-key start-up, Win32 power/session messages, single instance | partly |
| `ui/` | PySide6 widgets | yes |

Design rules:

- Pure logic (classifier, calibrator, rates, reminders, history) has no Qt dependency and is unit-tested
  with synthetic data.
- Timestamps are monotonic seconds taken when each frame is read; no fixed frame rate is assumed.
- Images never leave the worker thread except as an in-memory preview when the calibration page or
  debug window is visible. Nothing image-related is written to disk.
- The UI refreshes at 4 Hz from snapshots; it never blocks on the camera.
- When no face has been seen for 3 s, inference drops to 4 Hz. Pausing, locking or sleeping
  releases the camera entirely.
