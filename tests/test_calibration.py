from blink_monitor.calibration.calibrator import Calibrator, Phase
from blink_monitor.calibration.store import load_profile, save_profile
from blink_monitor.detection.classifier import BlinkClassifier
from blink_monitor.detection.types import EventKind, FrameSample, InvalidReason
from synth import AMPLITUDE, BASE, CLOSED, Blink, Scenario, run


def feed(cal: Calibrator, scenario: Scenario):
    phase = cal.phase
    for s in scenario.samples():
        cal.add_sample(s)
        if cal.phase != phase:
            break


def calibrate(blinks, open_kw=None, blink_kw=None) -> Calibrator:
    cal = Calibrator()
    cal.start()
    feed(cal, Scenario(duration=5.2, **(open_kw or {})))
    assert cal.phase in (Phase.BLINKS, Phase.FAILED)
    if cal.phase == Phase.BLINKS:
        feed(cal, Scenario(duration=31, blinks=blinks, t0=2000.0, **(blink_kw or {})))
    return cal


def good_blinks(n=10, depth=1.0):
    # Slight natural variation in how deep each deliberate blink is measured.
    return tuple(Blink(start=1.0 + 2.2 * i, depth_left=depth - 0.02 * (i % 3), depth_right=depth - 0.02 * (i % 2),
                       close_s=0.12, hold_s=0.1, open_s=0.25) for i in range(n))


def test_good_calibration_produces_personal_profile():
    cal = calibrate(good_blinks())
    assert cal.phase == Phase.DONE, cal.result.errors
    prof = cal.result.profile
    assert abs(prof.left.open_baseline - BASE) < 0.01
    assert abs(prof.left.closed_reference - CLOSED) < 0.015
    assert prof.blink_count == 10
    assert prof.ref_yaw == 0.0 and prof.ref_pitch == 0.0


def test_calibration_profile_round_trip(tmp_path):
    cal = calibrate(good_blinks())
    path = tmp_path / "cal.json"
    save_profile(cal.result.profile, path)
    loaded = load_profile(path)
    assert loaded.to_dict() == cal.result.profile.to_dict()


def test_corrupt_calibration_file_returns_none(tmp_path):
    path = tmp_path / "cal.json"
    path.write_text("{not json")
    assert load_profile(path) is None


def test_too_few_blinks_fails():
    cal = calibrate(good_blinks(n=3))
    assert cal.phase == Phase.FAILED
    assert "clear blinks" in cal.result.errors[0]


def test_no_face_during_open_phase_fails():
    cal = Calibrator()
    cal.start()
    for i in range(160):
        cal.add_sample(FrameSample.invalid(1000 + i / 30, InvalidReason.NO_FACE))
    assert cal.phase == Phase.FAILED


def test_noisy_measurements_fail():
    cal = calibrate(good_blinks(), open_kw={"noise": 0.04})
    assert cal.phase == Phase.FAILED
    assert any("unstable" in e for e in cal.result.errors)


def test_low_frame_rate_fails():
    cal = calibrate(good_blinks(), open_kw={"fps": 8})
    assert cal.phase == Phase.FAILED
    assert any("frames per second" in e for e in cal.result.errors)


def test_unilateral_blinks_are_not_used_for_calibration():
    winks = tuple(Blink(start=1.0 + 2.2 * i, depth_left=1.0, depth_right=0.0) for i in range(10))
    cal = calibrate(winks)
    assert cal.phase == Phase.FAILED


def test_inconsistent_closure_depths_fail():
    blinks = tuple(Blink(start=1.0 + 2.2 * i, depth_left=d, depth_right=d, close_s=0.12, hold_s=0.1)
                   for i, d in enumerate([1.0, 0.6, 1.0, 0.55, 0.95, 0.6, 1.0, 0.58, 0.62, 1.0]))
    cal = calibrate(blinks)
    assert cal.phase == Phase.FAILED


def test_calibrated_profile_classifies_spontaneous_blinks():
    cal = calibrate(good_blinks())
    clf = BlinkClassifier(cal.result.profile)
    events = run(clf, Scenario(duration=6, t0=5000.0, blinks=(
        Blink(start=1.5), Blink(start=3.0, depth_left=0.55, depth_right=0.6), Blink(start=4.5, depth_right=0.0),
    )))
    assert [e.kind for e in events] == [EventKind.COMPLETE, EventKind.INCOMPLETE, EventKind.UNCERTAIN]


def test_amplitude_constant_is_consistent():
    assert abs(AMPLITUDE - (BASE - CLOSED)) < 1e-9
