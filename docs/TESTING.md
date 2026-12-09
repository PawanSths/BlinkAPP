# Testing record

Run the automated suite with:

```powershell
.venv\Scripts\python.exe -m pytest tests -q
```

Last run (2026-12-09, Python 3.12.10, Windows 11): **85 passed**.

## 1. Automated tests

The classifier is tested with **synthetic eye-aperture time series** (`tests/synth.py`): each eye's
closure fraction follows a close → hold → reopen trajectory with Gaussian measurement noise,
optional timestamp jitter, dropped frames, invalid (no-face) frames, head-pose and inter-ocular
distance changes, and baseline drift.

### Required scenarios

| # | Requirement | Test(s) | Result |
|---|---|---|---|
| 1 | Complete bilateral blink → exactly one complete | `test_complete_bilateral_blink_counts_exactly_once` | pass |
| 2 | Incomplete bilateral blink → one incomplete | `test_incomplete_bilateral_blink_is_incomplete[0.45/0.6/0.75]`, `test_one_eye_complete_other_partial_is_not_complete` | pass |
| 3 | Minor eyelid twitch → no complete | `test_minor_twitch_is_ignored[0.15/0.25]`, `test_single_frame_spike_is_not_complete` | pass |
| 4 | Left wink → no complete | `test_wink_is_never_complete[1.0-0.05]`, `[1.0-0.35]` | pass |
| 5 | Right wink → no complete | `test_wink_is_never_complete[0.05-1.0]`, `[0.35-1.0]` | pass |
| 6 | Two consecutive complete blinks → exactly two | `test_two_consecutive_blinks_count_twice`, `test_many_blinks_with_variable_frame_timing` (10 blinks, jittered timestamps) | pass |
| 7 | Eyes remain closed → no repeated counting | `test_eyes_remaining_closed_are_not_counted_repeatedly`, `test_classifier_state_while_closed_is_near_closed` | pass |
| 8 | Face temporarily disappears → no false complete | `test_face_disappearing_mid_blink_is_not_counted`, `test_face_reappearing_with_eyes_closed_is_not_counted`, `test_face_absent_produces_no_events` | pass |
| 9 | Significant head movement → no automatic classification | `test_head_movement_during_blink_is_uncertain` (pitch), `test_head_approaching_camera_during_blink_is_uncertain` (scale), `test_head_turned_away_is_not_measured` (yaw outside calibrated range), `test_gradual_downward_gaze_is_not_a_blink` | pass |
| 10 | Camera disconnection → graceful handling | `test_camera_open_failure_raises_helpful_error`, `test_camera_disconnect_raises_and_releases`, `test_camera_exception_during_read_is_handled`, `test_worker_survives_camera_disconnect_and_reconnects`, `test_worker_reports_camera_open_failure_and_retries`, `test_worker_reports_model_failure` | pass |
| 11 | Lost frames → no duplicate counting | `test_single_dropped_frames_do_not_duplicate_or_lose_blink`, `test_long_frame_gap_inside_blink_is_uncertain_not_duplicated`, `test_repeated_identical_timestamps_do_not_double_count` | pass |
| 12 | Tracking resumes → correct subsequent detection | `test_detection_resumes_after_tracking_loss` | pass |

### Additional automated coverage

- **Classifier robustness:** slow lid lowering, asynchronous eyes, strict vs standard threshold,
  slow baseline drift (15 %/min) followed, large drift flagged, posture step recovery, noisy signal
  with no blinks, gentle slow complete blinks, frame-rate behaviour at 20/30 fps (sampling phase
  varied) and at 15 fps (errors only towards *incomplete*).
- **Calibration** (`test_calibration.py`): good calibration recovers the synthetic baseline and
  closed level; failures for too few blinks, no face, noisy measurements, low frame rate,
  unilateral (wink) calibration blinks, inconsistent closure depths; profile save/load; corrupt file;
  calibrated profile used end-to-end.
- **Statistics/history/settings** (`test_stats_and_reminders.py`): rates normalised by tracked
  time, "no data" when tracking is insufficient, SQLite per-minute/session/day aggregation, delete,
  settings defaults (camera consent off, auto-monitor off) and sanitising.
- **Reminders:** fires every interval of *active* time only, pause does not accrue, a sleep gap is
  not counted and produces no burst of notifications on wake, disabled reminders never fire.
- **Windows integration** (`test_system.py`): `WM_POWERBROADCAST` / `WM_WTSSESSION_CHANGE`
  dispatch; Run-key enable/disable with a fake registry; controller behaviour — no camera without
  consent, lock releases camera, unlock resumes after a delay, resume without a user present does
  not open the camera, a user's manual pause survives lock/unlock.
- **Worker end-to-end with fakes:** scripted landmarks through the real worker loop produce
  exactly one complete blink; regression test that stopping the worker thread no longer blocks.

## 2. Manually / live evaluated (by the developer, 2026-12-09)

| Check | How | Outcome |
|---|---|---|
| Landmark indices measure real lid motion | `tools/live_probe.py` 10 s on the laptop webcam | 298/298 frames valid at 29.8 fps; open aperture ≈ 0.27, blink dips to ≈ 0.13–0.17; left/right correlation 0.98 |
| Head pose stays stable during blinks | same | yaw/pitch varied < 3.5° over the run, so the 8° motion rule does not reject ordinary blinks |
| Full pipeline (thread, camera, model, classifier) | scripted 25 s run with an *approximate* profile derived from live open-eye medians | blinks detected and classified (e.g. 9 complete / 4 incomplete at 30 fps); rate shown as "—" until 30 s tracked; shutdown 0.7 s |
| CPU use | same, measured with `time.process_time` | ≈ 111 % of one core at 30 fps, ≈ 77 % at 20 fps (4-thread laptop CPU); MediaPipe inference ≈ 30 ms/frame regardless of input resolution |
| Packaged `BlinkMonitor.exe` | launched with `--startup`, auto-monitoring | camera opened, log status line `fps=30.4 quality=100%`; second launch hands off to the running instance; 190 MB working set |
| Installer / uninstaller | `install.ps1 -EnableStartup -NoLaunch` then `uninstall.ps1` | files, Start-menu shortcut and Run entry created, then all removed |
| UI layout | pages rendered off-screen to PNG and inspected | layout issues found and fixed (font sizing, wrapped labels, dark-mode palette leak) |

## 3. Not yet evaluated — please check these yourself

1. **Guided calibration with your own blinks** (needs a person following the prompts).
2. **Classification accuracy on real blinks.** Use *Settings → Open live debug view*: blink
   deliberately and gently, then half-blink, then wink, and confirm the event list shows
   complete / incomplete / uncertain (unilateral) as expected. There is no ground-truth
   high-speed camera here, so no accuracy percentage can be claimed.
3. **Real sleep/resume and lock/unlock** on your laptop (the message handling is unit-tested,
   but actual delivery depends on your hardware's sleep mode — the app also has a timer-gap
   fallback for Modern Standby).
4. **Windows notification appearance** (Focus Assist / Do Not Disturb can hide it; the
   dashboard also shows the reminder as a banner).
5. **Start-up after a real sign-in.**
