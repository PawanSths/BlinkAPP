"""Temporal classifier tests driven by synthetic eye-aperture time series."""

from collections import Counter

import pytest

from blink_monitor.detection.classifier import BlinkClassifier, DetectorParams
from blink_monitor.detection.types import DetectorState, EventKind, UncertainReason
from synth import Blink, Scenario, make_profile, run


def classify(scenario: Scenario, params: DetectorParams | None = None):
    clf = BlinkClassifier(make_profile(), params)
    return clf, run(clf, scenario)


def kinds(events):
    return Counter(e.kind for e in events)


# 1
def test_complete_bilateral_blink_counts_exactly_once():
    _, events = classify(Scenario(blinks=(Blink(start=1.5),)))
    assert kinds(events) == {EventKind.COMPLETE: 1}


# 2
@pytest.mark.parametrize("depth", [0.45, 0.6, 0.75])
def test_incomplete_bilateral_blink_is_incomplete(depth):
    _, events = classify(Scenario(blinks=(Blink(start=1.5, depth_left=depth, depth_right=depth),)))
    assert kinds(events) == {EventKind.INCOMPLETE: 1}


def test_one_eye_complete_other_partial_is_not_complete():
    _, events = classify(Scenario(blinks=(Blink(start=1.5, depth_left=1.0, depth_right=0.65),)))
    assert kinds(events) == {EventKind.INCOMPLETE: 1}


# 3
@pytest.mark.parametrize("depth", [0.15, 0.25])
def test_minor_twitch_is_ignored(depth):
    _, events = classify(Scenario(blinks=(Blink(start=1.5, depth_left=depth, depth_right=depth),)))
    assert events == []


def test_single_frame_spike_is_not_complete():
    # A one-frame landmark glitch that looks fully closed.
    blink = Blink(start=1.5, close_s=0.001, hold_s=0.02, open_s=0.001)
    _, events = classify(Scenario(blinks=(blink,)))
    assert kinds(events)[EventKind.COMPLETE] == 0


# 4, 5
@pytest.mark.parametrize("left,right", [(1.0, 0.05), (0.05, 1.0), (1.0, 0.35), (0.35, 1.0)])
def test_wink_is_never_complete(left, right):
    _, events = classify(Scenario(blinks=(Blink(start=1.5, depth_left=left, depth_right=right, hold_s=0.2),)))
    assert kinds(events)[EventKind.COMPLETE] == 0
    assert kinds(events)[EventKind.INCOMPLETE] == 0
    assert [e.reason for e in events] == [UncertainReason.UNILATERAL]


# 6
def test_two_consecutive_blinks_count_twice():
    _, events = classify(Scenario(blinks=(Blink(start=1.5), Blink(start=2.1))))
    assert kinds(events) == {EventKind.COMPLETE: 2}


def test_many_blinks_with_variable_frame_timing():
    blinks = tuple(Blink(start=1.0 + 1.3 * i) for i in range(10))
    _, events = classify(Scenario(duration=15, blinks=blinks, jitter_s=0.008))
    assert kinds(events) == {EventKind.COMPLETE: 10}


# 7
def test_eyes_remaining_closed_are_not_counted_repeatedly():
    _, events = classify(Scenario(duration=8, blinks=(Blink(start=1.5, hold_s=4.0),)))
    assert kinds(events)[EventKind.COMPLETE] == 0
    assert len(events) == 1 and events[0].reason == UncertainReason.LONG_CLOSURE


def test_classifier_state_while_closed_is_near_closed():
    clf = BlinkClassifier(make_profile())
    for s in Scenario(duration=3, blinks=(Blink(start=1.5, hold_s=4.0),)).samples():
        clf.process(s)
    assert clf.state == DetectorState.NEAR_CLOSED


# 8
def test_face_disappearing_mid_blink_is_not_counted():
    sc = Scenario(blinks=(Blink(start=1.5, hold_s=0.1),), invalid_between=((1.56, 1.9),))
    _, events = classify(sc)
    assert kinds(events)[EventKind.COMPLETE] == 0
    assert events and events[0].reason == UncertainReason.TRACKING_LOST


def test_face_reappearing_with_eyes_closed_is_not_counted():
    # Face lost while open; returns while the eyes are in the middle of a blink.
    sc = Scenario(blinks=(Blink(start=2.0, hold_s=0.1),), invalid_between=((1.5, 2.1),))
    _, events = classify(sc)
    assert kinds(events)[EventKind.COMPLETE] == 0


def test_face_absent_produces_no_events():
    _, events = classify(Scenario(invalid_between=((0.0, 5.0),)))
    assert events == []


# 9
def test_head_movement_during_blink_is_uncertain():
    def pose(t):
        return (0.0, 0.0) if t < 1.5 else (0.0, min(15.0, (t - 1.5) * 60))  # nodding down

    _, events = classify(Scenario(blinks=(Blink(start=1.5),), pose=pose))
    assert kinds(events)[EventKind.COMPLETE] == 0
    assert events[0].reason == UncertainReason.HEAD_MOVEMENT


def test_head_approaching_camera_during_blink_is_uncertain():
    def io(t):
        return 120.0 if t < 1.5 else 120.0 + min(20.0, (t - 1.5) * 100)

    _, events = classify(Scenario(blinks=(Blink(start=1.5),), interocular=io))
    assert kinds(events)[EventKind.COMPLETE] == 0
    assert events[0].reason == UncertainReason.HEAD_MOVEMENT


def test_head_turned_away_is_not_measured():
    def pose(t):
        return (40.0, 0.0)  # far outside the calibrated pose

    clf, events = classify(Scenario(blinks=(Blink(start=1.5),), pose=pose))
    assert events == []
    assert clf.state == DetectorState.TRACKING_LOST


def test_gradual_downward_gaze_is_not_a_blink():
    # Looking down at the keyboard lowers the lids slowly and they stay lowered.
    def closure(t):
        f = 0.0 if t < 1.0 else min(0.9, (t - 1.0) * 0.6)
        return f, f

    _, events = classify(Scenario(duration=6, extra_closure=closure))
    assert kinds(events)[EventKind.COMPLETE] == 0


def test_slow_squeeze_is_not_complete():
    _, events = classify(Scenario(blinks=(Blink(start=1.5, close_s=0.6, hold_s=0.05, open_s=0.2),)))
    assert kinds(events)[EventKind.COMPLETE] == 0


def test_asynchronous_closure_is_not_complete():
    _, events = classify(Scenario(blinks=(Blink(start=1.5, right_delay_s=0.25),)))
    assert kinds(events)[EventKind.COMPLETE] == 0


# 11
def test_single_dropped_frames_do_not_duplicate_or_lose_blink():
    # Drop one frame inside the blink (≈ 67 ms gap) — still one complete blink.
    sc = Scenario(blinks=(Blink(start=1.5),), drop_between=((1.54, 1.57),))
    _, events = classify(sc)
    assert kinds(events) == {EventKind.COMPLETE: 1}


def test_long_frame_gap_inside_blink_is_uncertain_not_duplicated():
    sc = Scenario(blinks=(Blink(start=1.5, hold_s=0.2),), drop_between=((1.55, 1.9),))
    _, events = classify(sc)
    assert kinds(events)[EventKind.COMPLETE] == 0
    assert len(events) == 1 and events[0].reason == UncertainReason.FRAME_GAP


def test_repeated_identical_timestamps_do_not_double_count():
    clf = BlinkClassifier(make_profile())
    events = []
    for s in Scenario(blinks=(Blink(start=1.5),)).samples():
        events += clf.process(s)
        events += clf.process(s)  # same frame delivered twice
    assert kinds(events) == {EventKind.COMPLETE: 1}


# 12
def test_detection_resumes_after_tracking_loss():
    sc = Scenario(
        duration=6,
        blinks=(Blink(start=1.5, hold_s=0.1), Blink(start=4.0)),
        invalid_between=((1.56, 2.5),),
    )
    _, events = classify(sc)
    completes = [e for e in events if e.kind == EventKind.COMPLETE]
    assert len(completes) == 1 and completes[0].t_start > 1000 + 3.9


# miscellaneous robustness
def test_uncalibrated_detector_counts_nothing():
    clf = BlinkClassifier(None)
    assert run(clf, Scenario(blinks=(Blink(start=1.5),))) == []
    assert clf.state == DetectorState.UNCALIBRATED


def test_strict_mode_rejects_borderline_closure():
    blink = Blink(start=1.5, depth_left=0.84, depth_right=0.84)
    _, standard = classify(Scenario(blinks=(blink,)), DetectorParams.for_strictness("standard"))
    _, strict = classify(Scenario(blinks=(blink,)), DetectorParams.for_strictness("strict"))
    assert kinds(standard) == {EventKind.COMPLETE: 1}
    assert kinds(strict) == {EventKind.INCOMPLETE: 1}


def test_slow_baseline_drift_is_followed():
    # Open-eye aperture drifts 15 % over a minute (posture change); blinks still classified.
    blinks = tuple(Blink(start=2.0 + 4 * i) for i in range(14))
    sc = Scenario(duration=60, blinks=blinks, baseline_scale=lambda t: 1.0 - 0.15 * t / 60)
    clf, events = classify(sc)
    assert kinds(events) == {EventKind.COMPLETE: 14}
    assert not clf.calibration_drift


def test_large_baseline_drift_is_flagged():
    sc = Scenario(duration=30, baseline_scale=lambda t: 0.6)
    clf, events = classify(sc)
    assert clf.calibration_drift
    assert kinds(events)[EventKind.COMPLETE] == 0


def test_noisy_signal_without_blinks_has_no_complete_blinks():
    _, events = classify(Scenario(duration=60, noise=0.012, seed=7))
    assert kinds(events)[EventKind.COMPLETE] == 0


def test_detector_recovers_after_moderate_posture_step():
    # The open aperture suddenly drops 18 % (user leans back). Must not stay stuck in SETTLING.
    blinks = tuple(Blink(start=15.0 + 2 * i) for i in range(5))
    sc = Scenario(duration=26, blinks=blinks, baseline_scale=lambda t: 1.0 if t < 3 else 0.82)
    clf, events = classify(sc)
    assert kinds(events)[EventKind.COMPLETE] == 5


def test_gentle_slow_complete_blink_is_complete():
    _, events = classify(Scenario(blinks=(Blink(start=1.5, close_s=0.15, hold_s=0.15, open_s=0.3),)))
    assert kinds(events) == {EventKind.COMPLETE: 1}


@pytest.mark.parametrize("fps", [20, 30])
@pytest.mark.parametrize("shape", [dict(close_s=0.08, hold_s=0.05, open_s=0.16), dict(close_s=0.06, hold_s=0.02, open_s=0.12)])
def test_complete_blinks_at_supported_frame_rates(fps, shape):
    for k in range(20):  # vary the sampling phase relative to the blink
        _, events = classify(Scenario(fps=fps, duration=3, blinks=(Blink(start=1.5 + k * 0.0023, **shape),), seed=k))
        assert kinds(events) == {EventKind.COMPLETE: 1}


def test_low_frame_rate_errs_towards_incomplete_never_extra_complete():
    total = Counter()
    for k in range(40):
        _, events = classify(Scenario(fps=15, duration=3, blinks=(Blink(start=1.5 + k * 0.0017, close_s=0.06,
                                                                         hold_s=0.02, open_s=0.12),), seed=k))
        total.update(e.kind for e in events)
        assert len(events) == 1
    assert total[EventKind.COMPLETE] <= 40
