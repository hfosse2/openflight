"""BallTracker aging contract: blank frames must still reach ByteTrack.

The lost-track buffer counts update() calls, so a tracker that skipped
frames without a detection would freeze aging and let stale tracks
resurface. supervision/trackers ship with the camera extra (CI installs
them); the module skips cleanly on base installs.
"""

import numpy as np
import pytest

pytest.importorskip("cv2")
pytest.importorskip("supervision")
pytest.importorskip("trackers")

import supervision as sv  # noqa: E402

from openflight.camera.capture import CapturedFrame  # noqa: E402
from openflight.camera.detector import DetectedBall  # noqa: E402
from openflight.camera.tracker import BallTracker, HybridBallTracker  # noqa: E402


def _frame(n: int) -> CapturedFrame:
    return CapturedFrame(
        data=np.zeros((48, 64, 3), dtype=np.uint8),
        timestamp=float(n),
        frame_number=n,
    )


def _detection(x: float = 32.0, y: float = 24.0) -> DetectedBall:
    return DetectedBall(x=x, y=y, radius=4.0, confidence=0.9, frame_number=0, timestamp=0.0)


class _RecordingByteTrack:
    """Stand-in for ByteTrackTracker that records every update() call."""

    def __init__(self):
        self.calls = []

    def update(self, detections):
        self.calls.append(detections)
        return sv.Detections(xyxy=np.empty((0, 4)))


class TestBlankFrameAging:
    def test_blank_frames_still_reach_bytetrack(self, monkeypatch):
        tracker = BallTracker()
        recorder = _RecordingByteTrack()
        monkeypatch.setattr(tracker, "_tracker", recorder)
        monkeypatch.setattr(tracker.detector, "detect", lambda _frame: None)

        for n in range(3):
            assert tracker.update(_frame(n)) == []

        assert len(recorder.calls) == 3
        assert all(call.xyxy.shape == (0, 4) for call in recorder.calls)

    def test_detection_frame_reaches_bytetrack_with_one_box(self, monkeypatch):
        tracker = BallTracker()
        recorder = _RecordingByteTrack()
        monkeypatch.setattr(tracker, "_tracker", recorder)
        monkeypatch.setattr(tracker.detector, "detect", lambda _frame: _detection())

        tracker.update(_frame(0))

        assert len(recorder.calls) == 1
        assert recorder.calls[0].xyxy.shape == (1, 4)

    def test_hybrid_tracker_ages_blank_frames_too(self, monkeypatch):
        tracker = HybridBallTracker(use_yolo=False)
        recorder = _RecordingByteTrack()
        monkeypatch.setattr(tracker, "_tracker", recorder)
        monkeypatch.setattr(tracker.detector, "detect", lambda _frame: None)

        tracker.update(_frame(0))

        assert len(recorder.calls) == 1
        assert recorder.calls[0].xyxy.shape == (0, 4)