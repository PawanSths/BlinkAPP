# Blink Monitor

A Windows desktop app that uses your laptop webcam to estimate how often you make **complete** blinks
and how often you make **incomplete** blinks while you work. It also reminds you every 20 minutes to do a
few gentle, complete blinks.

> **Not a medical device.** An ordinary webcam cannot confirm that your eyelids actually touched.
> "Complete blink" here means "both eyes closed to at least 80 % of your own calibrated full-closure
> level, together, quickly, with a steady head". The counts are estimates, and the app does not label
> your blink rate as healthy or unhealthy. See [RESEARCH.md](RESEARCH.md) for the scientific
> background and the known limitations.

## What it does

- **Personal calibration** (about 40 s) measures your own open-eye level and complete-closure level
  for each eye. Blinks are not classified until you have calibrated.
- **Three classes of event:** *complete*, *incomplete* and *uncertain*. Uncertain events (winks, head
  movement, lost tracking, dropped frames, eyes closed for more than 1 s) are recorded but never
  counted as blinks.
- **Dashboard:** estimated complete blinks per minute (rolling 60 s, based only on time your eyes were
  actually tracked), incomplete blinks per minute, a 5-minute average, session totals, last complete
  blink, camera / face / eye-tracking status, tracking quality, FPS and a 30-minute chart.
- **History:** daily summary, session list, per-minute chart for any day, and why events were marked
  uncertain. Minutes without enough tracking are shown as gaps, never filled in.
- **Reminders** after every 20 minutes of active monitoring (configurable). The timer pauses while
  monitoring is paused, while you are away from the screen, and while the PC is locked or asleep.
- **Runs in the background:** optional start with Windows, start minimised to the tray, automatic
  monitoring, and pause-on-lock/sleep with resume after unlock.
- **Privacy:** everything runs locally and offline. No video or photos are recorded, nothing is
  uploaded, and the microphone is never used (the audio library MediaPipe would normally load is
  blocked). Only numbers are stored, and you can delete them at any time.

## Installing (packaged app)

You need the built folder `dist\BlinkMonitor\` (see *Building* below).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1                 # install + Start-menu shortcut
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -EnableStartup  # ...and start with Windows
```

The app installs per user into `%LOCALAPPDATA%\Programs\BlinkMonitor`, so no administrator rights are needed.

### First run

1. Click **Allow camera** in the permission dialog. The camera is never opened before you agree.
2. Go to **Calibration** and follow the three steps: position yourself, keep your eyes open for
   5 s, then blink gently and completely about 10 times when the dot lights up. Don't squeeze your eyes.
3. Return to the **Dashboard**. The headline number appears after about 30 s of tracking.

Recalibrate whenever you change your seat position, glasses, camera or lighting. The dashboard warns
you if your measurements drift far from the calibration.

### Start with Windows / automatic monitoring

In **Settings → Start-up & background**:

- *Start Blink Monitor when I sign in to Windows* adds a per-user entry under
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. Windows runs it after you sign in, not at
  boot and not on the lock screen.
- *Start minimised in the system tray*
- *Start webcam monitoring automatically (at start-up and after unlocking)*

To **disable start-up**, untick the first option. You can also turn it off in Windows Settings →
Apps → Startup, or run `scripts\uninstall.ps1`.

### Camera indicator and controls

The tray icon shows a **red dot** whenever the camera is in use, and the sidebar shows **Camera ON**.
Windows also shows its own camera-in-use indicator. Pause or stop from the dashboard, the sidebar
button, or the tray menu. Pausing releases the camera immediately.

### Uninstalling

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1              # keeps your statistics
powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1 -RemoveData  # deletes everything
```

This stops the app and removes the start-up entry, the shortcuts and the program folder.
Your data lives in `%LOCALAPPDATA%\BlinkMonitor` (`settings.json`, `calibration.json`,
`history.sqlite3` and `logs\`).

## Running from source / development

Requires Windows 10/11 and Python 3.12.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_dev.ps1   # venv + dependencies + model download
.venv\Scripts\pythonw.exe src\main.py                            # run the app
.venv\Scripts\python.exe -m pytest tests -q                      # run the 85 automated tests
.venv\Scripts\python.exe tools\live_probe.py 10                  # 10 s camera diagnostic (prints numbers only)
```

The face model (`models/face_landmarker.task`, about 3.7 MB) is downloaded from Google's official
MediaPipe model storage by `scripts/download_model.py`, which also checks its SHA-256.

## Building the Windows executable

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

This runs the tests, renders the icon and runs PyInstaller with `blink_monitor.spec`. The output is
`dist\BlinkMonitor\BlinkMonitor.exe`, a one-folder build of about 350 MB. Most of that is OpenCV
(the contrib build that MediaPipe requires), Qt and MediaPipe's runtime. The build was tested on
2026-12-09: the exe ran at 30 fps with the webcam (see [docs/TESTING.md](docs/TESTING.md)).

## Settings worth knowing

| Setting | Default | Notes |
|---|---|---|
| Complete-blink threshold | Standard (80 %) | *Strict* (88 %) gives fewer false complete blinks and more misses. |
| Processing rate | 30 fps | 20 fps uses about 30 % less CPU. 15 fps saves the most battery, but some fast complete blinks will then count as incomplete. |
| Reminder interval | 20 min | Counts only minutes of active monitoring while you are present. |

On the test laptop, monitoring at 30 fps uses about one CPU core (about 25 % of a 4-thread CPU). The
face model costs about 30 ms per frame regardless of resolution, so frame rate is the only effective
way to reduce CPU use. When no face is visible, the model runs only 4 times per second.

## Troubleshooting

- **"The webcam could not be opened"**: close other apps that use the camera (Teams, Zoom, Camera),
  and check Windows Settings → Privacy & security → Camera → *Let desktop apps access your camera*.
  The app retries automatically.
- **Calibration fails**: improve front lighting, avoid a bright window behind you, keep your head
  still, and make sure glasses glare is not hiding your eyes. The failure message says which check
  failed.
- **Numbers look wrong**: open **Settings → Open live debug view** to see the eye landmarks, the
  aperture values, the closure curves against your thresholds, and every classified event.
- Logs (numbers and status only) are in `%LOCALAPPDATA%\BlinkMonitor\logs`.
