# Research Notes — Blink Monitor

This document records what was researched before building Blink Monitor, which sources were
consulted, which conclusions were drawn, and where the evidence is weak. Statements are tagged:

- **[verified]** — read in the primary source (full text or official documentation) during this project.
- **[secondary]** — taken from an abstract, a search-engine summary or a review, not from the full text.
- **[design decision]** — an engineering choice made for this application, with its reasoning.

Nothing here should be read as medical advice. The application produces *estimates*.

---

## 1. Blink physiology and definitions

### 1.1 Complete, incomplete and partial blinks

There is no single universal definition. A blink-terminology review notes that many papers do not
define what a blink is, and those that do use different definitions [secondary] (PMC11133197,
link below). In practice:

| Term | Working definition used in the literature | Notes |
|---|---|---|
| **Complete blink** | The upper eyelid descends far enough to meet the lower eyelid (full corneal coverage). | Clinically assessed with slit-lamp video, high-speed cameras or interferometers, not webcams. |
| **Incomplete blink** | The upper eyelid descends but does not meet the lower lid. Some studies operationalise this as covering less than a set fraction of the cornea (e.g. a "75 % of corneal coverage" criterion is attributed to Golebiowski et al. 2020). | Exact cut-offs differ between studies. |
| **Partial blink** | Generally used synonymously with incomplete blink. | Some annotation guides count a closure as a blink only once more than 50 % of the visible eyeball is occluded (UCD blink-annotation guide) [secondary]. |
| **Blink duration** | Time from the start of lid descent to the end of re-opening. Reviews put a full blink at roughly 100–400 ms (spontaneous blinks are the slowest type); the downward phase is faster than the upward phase (≈ 40–47 % faster in an optoelectronic study of spontaneous blinks). Full-closure time can be only 10–50 ms. | [secondary] — Frontiers in Systems Neuroscience 2023 review; PMC10466800; PubMed 18565090. |
| **Closure amplitude** | How far the lid travels relative to the open-eye position, usually expressed relative to a full closure. | Yin et al. (2022) normalise to each subject's own median complete-blink amplitude (see §3). |
| **Bilateral vs unilateral** | Spontaneous blinks are bilateral and near-simultaneous. A unilateral closure is a wink (voluntary) or an artefact. | Used here as a hard rule: a one-eyed closure is never counted as a blink. |

### 1.2 Incomplete blinking during computer / VDT use

| Study | Finding | Status |
|---|---|---|
| Argilés et al. 2015, *IOVS* 56:6679 "Blink rate and incomplete blinks in six different controlled hard-copy and electronic reading conditions" | Percentage of incomplete blinks varied with reading condition and was associated with symptoms. | [secondary] cited by Yin et al. |
| Chu, Rosenfield & Portello 2014, "Blink patterns: reading from a computer screen versus hard copy" (PubMed 24413278) | Blink rate did **not** differ significantly (14.9 vs 13.6 /min, p = 0.58), but incomplete blinks were a higher share on screen (7.02 % vs 4.33 %, p = 0.02). | [secondary — abstract] |
| Portello, Rosenfield & Chu 2013, *Optom Vis Sci* 90:482 "Blink rate, incomplete blinks and computer vision syndrome" | Associates incomplete blinks with computer vision syndrome symptoms. The exact operational definition was **not** verified here. | [secondary] |
| Cardona et al. 2011, *Curr Eye Res* 36:190 "Blink rate, blink amplitude, and tear film integrity during dynamic VDT tasks" (PubMed 21275516) | Blink rate, amplitude and tear-film stability were compromised during the most dynamic VDT task. | [secondary — abstract] |
| Golebiowski et al. 2020, *Curr Eye Res* 45:428 "Smartphone use and effects on tear film, blinking and binocular vision" | Source of the "75 % corneal coverage" incomplete-blink criterion as cited by Yin et al. | [secondary] |
| Acta Ophthalmologica 2022 review (PMC9790652) | Describes the hypothesised cycle: reduced blink rate + more incomplete blinks → tear-film instability → exposed ocular surface. | [secondary] |

**Take-away:** the evidence that incomplete blinks increase with screen use is consistent but comes
from small studies, and the causal link to symptoms is still a hypothesis. This is why the
application avoids "healthy/unhealthy" labels (§7).

---

## 2. Computer-vision methods compared

| Method | How it works | Strengths | Weaknesses for *completeness* classification |
|---|---|---|---|
| **EAR with a fixed threshold** (Soukupová & Čech 2016) | Six eye landmarks → `EAR = (‖p2−p6‖+‖p3−p5‖) / (2‖p1−p4‖)`; a blink when EAR < 0.2. | Simple, scale-invariant, real-time. | The authors themselves show single-frame thresholding is fragile (landmark noise, expressions, yawns) and propose a temporal SVM over ~13 frames. A fixed 0.2 cannot tell a deep partial blink from a complete one because open-eye EAR differs between people (eye shape, ptosis, glasses, camera angle). [verified via paper summary] |
| **EAR + temporal classifier (SVM/HMM/RNN)** | Classifies EAR time-windows. Fogelton & Benesova 2018 ("Eye blink completeness detection", *CVIU* 176:78) used a recurrent network and described it as the first method that detects completeness. | Learns blink shape. | Needs labelled training data that does not exist for this user/camera; accuracy figures not verified here. |
| **MediaPipe Face Landmarker blendshapes** (`eyeBlinkLeft/Right`) | A small model outputs 52 ARKit-style blendshape scores (0–1). | Easy to use. | Scores are trained for avatar animation, not calibrated to physical lid position; they are opaque and their mapping to closure fraction is undocumented. Left/right refer to the *subject's* face. [verified — official docs] |
| **Geometric eyelid aperture from dense landmarks** (this app) | Uses three upper/lower lid landmark pairs of the 478-point MediaPipe mesh, normalised by eye width (a 3-pair EAR). | Transparent, physically interpretable, per-eye, cheap. Works on an ordinary webcam. | Landmark model never sees "lid contact" directly; EAR does not reach 0 on closure; changes with pitch. Mitigated by per-user calibration, pose gating and temporal rules. |
| **Personalised calibration** | Measure each user's open baseline and complete-closure level. | Removes the between-person variance that defeats fixed thresholds. Yin et al. explicitly credit subject-specific parameters for "eliminating individual differences". [verified] | Calibration blinks are deliberate; spontaneous blinks may be faster. |

**Selected method [design decision]:** per-eye geometric aperture from MediaPipe Face Landmarker
landmarks, normalised into a **closure fraction** with a personal calibration, classified by a
**timestamp-based temporal state machine** with hysteresis, pose/motion gating and bilateral
coincidence rules. Blendshapes are not used for counting (opaque, not physically calibrated).
This is the most transparent option that runs on CPU and can be unit-tested with synthetic
signals.

---

## 3. Yin et al. (2022) — what the 75 % threshold actually is

Yin, Z. et al. "Evaluation of VDT-Induced Visual Fatigue by Automatic Detection of Blink
Features." *Sensors* 22(3):916. https://doi.org/10.3390/s22030916 — **full text read [verified]**.

- **Blink detection:** Dlib-style 68-point landmarks (Kazemi & Sullivan 2014); EAR per eye; a blink
  begins when EAR < 0.2 and ends when EAR > 0.2 again. Camera: 1920×1080 at **60 fps**, frames
  downsampled to 600×450.
- **Completeness measure is NOT EAR.** For each blink frame they segment the eye contour
  (single-scale retinex, interpolation, binarisation, adaptive threshold) and compute
  `Duc`, the distance between the upper-eyelid midpoint and the eye corner. The per-blink maximum
  is `maxDuc`.
- **Personal reference:** the first 10 minutes of each recording were **manually labelled**
  (~3000 blinks incl. ~500 incomplete across subjects). `mmDuc` = the **median** of `maxDuc` over
  that subject's labelled complete blinks.
- **The 75 % rule:** *"If the maxDuc value from a blink was less than 75 % of mmDuc (the threshold),
  then this blink was recognized as an incomplete blink, otherwise, it was a complete blink."*
  So 75 % is **75 % of the subject's own median complete-blink lid-travel amplitude** — not 75 %
  corneal coverage and not an EAR value.
- **No duration rules** beyond the EAR crossings. **No accuracy (precision/recall) figures** were
  reported for incomplete-blink detection; the authors list improving that accuracy as future work.

**How this informs the application [design decision]:**

1. We adopt the *structure*: a per-person reference equal to the **median** closure of verified
   complete blinks, and an amplitude ratio threshold relative to it.
2. We do **not** copy 0.75 blindly. Our signal (normalised aperture from a 30 fps webcam mesh) is
   different from their contour-based `Duc` at 60 fps, and our reference blinks come from a short
   guided calibration rather than 10 min of manual labels. To stay conservative the default
   complete threshold is **0.80** of the personal reference amplitude, with a "Strict" option of
   **0.88**. A blink also needs both eyes, synchronous peaks, plausible duration and stable head pose.
3. Because they reported no classification accuracy, there is no published accuracy figure we can
   claim either.

---

## 4. Landmark model and measurements

- **Model:** MediaPipe Face Landmarker (`face_landmarker.task`, float16, ~3.7 MB). Bundle =
  BlazeFace short-range detector + face-mesh landmarker (478 points incl. iris) + optional
  blendshapes. Runs on CPU via TFLite/XNNPACK. Official source:
  `https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task`
  (downloaded during this project; SHA-256 `64184e22…0bc9ff`).
- **Running mode:** `VIDEO` (tracks the face between frames instead of re-detecting it each frame,
  which is cheaper). Timestamps must be monotonically increasing milliseconds. [verified — official docs]
- **Eye landmark indices (canonical MediaPipe face mesh, subject's own left/right):**

  | Eye | Corners (p1, p4) | Upper lid | Lower lid |
  |---|---|---|---|
  | Subject's right | 33 (outer), 133 (inner) | 160, 159, 158 | 144, 145, 153 |
  | Subject's left | 362 (inner), 263 (outer) | 385, 386, 387 | 380, 374, 373 |

  Aperture = mean of the three vertical pair distances ÷ corner distance (a 3-pair EAR).
  These are the commonly used indices for this mesh; they are re-checked visually in the debug view.
- **Head pose:** `output_facial_transformation_matrixes=True` gives a 4×4 matrix from which yaw,
  pitch and roll are extracted. Frames with |yaw| > 25° or |pitch| > 20° are treated as
  untrustworthy, and pose changes (> 8°) or inter-ocular distance changes during an event make
  that event *uncertain*. Looking down lowers the upper lid and reduces EAR, which is a well-known
  false-blink source; pose gating plus the duration limit address it.

---

## 5. Classification rules adopted (summary)

Per-eye closure fraction `f = (baseline − aperture) / (baseline − closed_reference)`;
0 = open, 1 = typical complete closure for this user. The open baseline is re-estimated slowly
(rolling median of all valid frames outside blink events over 10 s, bounded to ±25 % of the calibrated value; a larger shift raises a "recalibration suggested" flag and blocks counting).

| Parameter | Default | Basis |
|---|---|---|
| Event onset (either eye) | f ≥ 0.30 *and* above 5× measured noise | Below this, landmark jitter dominates. Comparable in spirit to the >50 %-occlusion rule used by annotators for "any blink"; set lower so partial blinks are still observed. |
| Event release (both eyes) | f ≤ 0.15 | Hysteresis gap prevents chattering/double counts. |
| Complete threshold (each eye) | f ≥ 0.80 (Strict: 0.88) | Yin et al. structure (ratio to median complete amplitude), made stricter than 0.75 (§3). |
| Bilateral peak synchrony | ≤ 120 ms | Spontaneous blinks are synchronous; allows ~3 frames at 30 fps. |
| Max asymmetry | |f_L − f_R| ≤ 0.5 | A one-eye-dominant closure is a wink/artefact. |
| Onset (0.30) → complete level (0.80) | ≤ 250 ms | The whole lid closing phase is ~75–100 ms; this allows slow gentle blinks and frame jitter while rejecting slow lid lowering (drowsiness, downward gaze). |
| Incomplete blink minimum | both eyes f ≥ 0.40 | Smaller bilateral movements (gaze shifts, squints) are ignored rather than counted as incomplete blinks. |
| Event duration | ≤ 1.0 s | Blinks are ~100–400 ms; longer closures are reported as "long closure", not blinks. |
| Min samples above onset | 2 | Single-frame spikes are noise. |
| Max frame gap inside event | 250 ms | Gaps hide the peak; event becomes uncertain. |
| Re-arm after tracking loss | 300 ms of open, valid frames | Prevents counting a blink that started while unobserved. |
| Head motion during event | yaw or pitch change > 8° from the pre-event frame, or > 8 % inter-ocular distance change → uncertain | Head motion changes projected aperture. |

Outputs: **complete**, **incomplete**, **uncertain** (with a reason: tracking lost, frame gap, head
movement, unilateral/wink, asynchronous, long closure, too brief). Only complete blinks feed the
headline rate.

---

## 6. Technology stack and compatibility (Python 3.12, Windows 10/11)

| Component | Choice | Reason / compatibility |
|---|---|---|
| Language | Python 3.12 | Required; all chosen libraries ship Windows wheels for it. |
| Landmarks | `mediapipe` 1.3.0 (Tasks API) | Google's setup guide lists Python 3.9–3.14; Windows x86-64 wheels on PyPI; verified installing and running on Python 3.12.10. CPU-only, no GPU needed. Dlib was rejected: needs a C++ build on Windows and a 99 MB model, and its 6 eye points per eye are coarser. |
| Capture | `opencv-contrib-python` (`cv2.VideoCapture`, DirectShow backend, fallback MSMF) | The contrib build is what MediaPipe depends on (installing `opencv-python` alongside it breaks the shared `cv2` package). Buffer size 1 to avoid latency. |
| UI | `PySide6-Essentials` (Qt 6, official Qt for Python, LGPL) | Native Windows look, `QSystemTrayIcon`, `QThread`, native event filters for Win32 messages. Chosen over Tkinter (no tray support, dated look) and Electron (heavy). |
| Notifications | `QSystemTrayIcon.showMessage` | On Windows 10/11 rendered by the shell as a native notification; no extra dependency. Known caveat: Focus Assist / notification settings can suppress it, so the dashboard also shows an in-app banner. |
| Charts | Custom `QPainter` widgets | Avoids heavy plotting dependencies; full control over "no data" gaps. |
| Storage | `sqlite3` (stdlib) + JSON settings in `%LOCALAPPDATA%\BlinkMonitor` | Local only; numbers only. |
| Start-up | `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` value | Per-user, no admin, runs after the user signs in (not at boot, not on the lock screen). |
| Sleep/lock | `WM_POWERBROADCAST` + `WTSRegisterSessionNotification`/`WM_WTSSESSION_CHANGE` + wall-clock gap watchdog | See §6.1. |
| Packaging | PyInstaller (one-folder build) | Supports PySide6 and MediaPipe with data collection hooks. |

### 6.1 Windows events: lid, sleep, resume, sign-in, unlock are different things [verified — Microsoft docs]

- **Lid open/close** is a hardware event. By itself it does nothing to apps; Windows maps it to a
  power action (sleep, hibernate, nothing) according to power settings. It can be observed via
  `GUID_LIDSWITCH_STATE_CHANGE`, but the app does not need it.
- **Sleep/resume:** `WM_POWERBROADCAST` with `PBT_APMSUSPEND`, then `PBT_APMRESUMEAUTOMATIC` (sent on
  every resume, *does not indicate a user is present*) and `PBT_APMRESUMESUSPEND` (sent only if user
  activity is detected). On Modern-Standby laptops these broadcasts are not always delivered, so
  the app also runs a watchdog that detects a wall-clock jump (> 20 s) in its 1 s timer.
- **Lock/unlock:** `WM_WTSSESSION_CHANGE` with `WTS_SESSION_LOCK` / `WTS_SESSION_UNLOCK`, after the
  window opts in with `WTSRegisterSessionNotification`. Unlock is the reliable "the user is back and
  signed in" signal.
- **Sign-in** starts the user's Run-key programs; this is when the app launches.

**Behaviour [design decision]:** on suspend or lock → release the camera and freeze reminder
timers. On resume → *do not* open the camera yet. Wait for unlock (or for `PBT_APMRESUMESUSPEND`
when the session is not locked), then wait 3 s and restart monitoring if it was running before or
automatic monitoring is enabled. Camera open failures retry with back-off and show a clear message.

### 6.2 Measured performance and resource notes (this laptop, 2026-12-09)

- MediaPipe Face Landmarker inference ≈ **30 ms per frame on CPU**, the same at 640×480 and 320×240
  input (the cost is the face-mesh model on its internal crop, not the camera resolution).
- At 30 fps the process uses ≈ 1 CPU core (≈ 25 % of this 4-thread CPU); at 20 fps ≈ 0.75 core.
  Frame rate is therefore the only effective CPU lever. Synthetic tests show 20 and 30 fps classify
  short complete blinks correctly, while at 15 fps some fast complete blinks are sampled before full
  closure and fall into *incomplete* (the conservative direction). The default is 30 fps.
- With no face for 3 s, inference drops to 4 Hz. Pausing, lock and sleep release the camera.
- `import mediapipe` imports its audio helper, which loads `sounddevice`/PortAudio. MediaPipe handles
  an `ImportError` there, so the app blocks that import. As a result no audio library is loaded
  (verified: no PortAudio DLL in the process), and it is excluded from the executable.
  `matplotlib` is imported unconditionally by MediaPipe's drawing utilities, so it is kept but forced
  to the headless `Agg` backend.

---

## 7. Known limitations

1. **An RGB webcam cannot confirm lid contact.** "Complete" means "closure reached ≥ 80 % of this
   user's calibrated complete-closure amplitude in both eyes". Output is labelled *estimated*.
2. **Frame rate.** Lid closure may last only 10–50 ms, while a 30 fps camera samples every 33 ms. A
   fast complete blink can be sampled before full closure and classified as incomplete. This bias
   makes the app conservative, as requested, but it under-counts complete blinks and over-counts
   incomplete ones at low fps. The app shows actual fps.
3. **Glasses, reflections, low light, heavy make-up, strong ptosis** degrade landmarks.
   Calibration checks noise and amplitude and asks for recalibration when quality is poor.
4. **Calibration blinks are deliberate**, spontaneous blinks may differ. Recalibrate if the camera,
   seating position or glasses change.
5. **Looking down** at a keyboard lowers the lid. Pose gating and duration limits reduce but cannot
   eliminate this.
6. **No validated accuracy figure.** The detector has not been validated against high-speed
   ground truth. Automated tests verify the *logic* with synthetic signals; live behaviour has to be
   evaluated by the user (see `docs/TESTING.md`).
7. **No universal "normal" blink rate is used.** Reported resting rates vary widely between people
   and tasks (e.g. 14.9 vs 13.6 /min while reading in one study), so the app shows trends, not
   verdicts.

---

## 8. Sources

- Yin Z. et al. (2022) *Sensors* 22(3):916 — https://doi.org/10.3390/s22030916 (full text: https://www.mdpi.com/1424-8220/22/3/916)
- Soukupová T., Čech J. (2016) "Real-Time Eye Blink Detection using Facial Landmarks", CVWW 2016 — https://vision.fe.uni-lj.si/cvww2016/proceedings/papers/05.pdf
- Fogelton A., Benesova W. (2018) "Eye blink completeness detection", *Computer Vision and Image Understanding* 176:78–85 — https://doi.org/10.1016/j.cviu.2018.09.006
- Chu C.A., Rosenfield M., Portello J.K. (2014) "Blink patterns: reading from a computer screen versus hard copy" — https://pubmed.ncbi.nlm.nih.gov/24413278/
- Cardona G. et al. (2011) "Blink rate, blink amplitude, and tear film integrity during dynamic VDT tasks" — https://pubmed.ncbi.nlm.nih.gov/21275516/
- Portello J.K., Rosenfield M., Chu C.A. (2013) *Optom Vis Sci* 90(5):482–487 (not read in full)
- Argilés M. et al. (2015) *IOVS* 56:6679–6685 (not read in full)
- Golebiowski B. et al. (2020) *Curr Eye Res* 45:428–434 (not read in full)
- Review on VDT use and the ocular surface, *Acta Ophthalmologica* (2022) — https://pmc.ncbi.nlm.nih.gov/articles/PMC9790652
- Review of blink terminology — https://pmc.ncbi.nlm.nih.gov/articles/PMC11133197/
- Blink kinematics reviews — https://www.frontiersin.org/articles/10.3389/fnsys.2023.1242654 , https://pmc.ncbi.nlm.nih.gov/articles/PMC10466800 , https://pubmed.ncbi.nlm.nih.gov/18565090/
- UCD blink annotation guide — https://cspeech.ucd.ie/Blinking/incompleteblinks.php
- MediaPipe Face Landmarker (Python guide) — https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker/python
- MediaPipe setup guide (Python versions) — https://ai.google.dev/edge/mediapipe/solutions/setup_python
- Microsoft: WTSRegisterSessionNotification — https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/nf-wtsapi32-wtsregistersessionnotification
- Microsoft: WM_WTSSESSION_CHANGE — https://learn.microsoft.com/en-us/windows/win32/termserv/wm-wtssession-change
- Microsoft: PBT_APMRESUMEAUTOMATIC — https://learn.microsoft.com/en-us/windows/win32/power/pbt-apmresumeautomatic
- Qt for Python: QSystemTrayIcon — https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QSystemTrayIcon.html
